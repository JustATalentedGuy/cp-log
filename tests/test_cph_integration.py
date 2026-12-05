import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from scripts.integrate_cph import ANCHOR, MARKER, integrate, patched_source


def example_bundle():
    return ('const t={};t.storeSubmitProblem=e=>{const t=e.srcPath,n="A",r="code",i="compiler";'
            'let S={empty:false};' + ANCHOR + '()=>{};')


class CPHIntegrationTests(unittest.TestCase):
    def test_patch_is_small_idempotent_and_only_touches_the_shared_handoff(self):
        original = example_bundle()
        patched = patched_source(original)
        self.assertEqual(patched.count(MARKER), 1)
        self.assertEqual(patched_source(patched), patched)
        self.assertIn('cpLog.captureSubmission', patched)
        self.assertNotIn('sourceCode:', patched)
        self.assertLess(len(patched) - len(original), 400)

    def test_unfamiliar_or_modified_bundle_is_rejected(self):
        for text in ('unfamiliar code', example_bundle() + example_bundle(),
                     example_bundle() + MARKER):
            with self.subTest(text=text), self.assertRaises(ValueError):
                patched_source(text)

    def test_install_preserves_original_bytes_and_does_not_accumulate_backups(self):
        with tempfile.TemporaryDirectory(prefix="cp-log-cph-test-") as directory:
            root = Path(directory)
            (root / "dist").mkdir()
            (root / "package.json").write_text(json.dumps({"name": "competitive-programming-helper",
                "main": "dist/extension.js", "version": "test"}), encoding="utf-8")
            target = root / "dist" / "extension.js"
            original = example_bundle().encode()
            target.write_bytes(original)
            result = integrate(root)
            self.assertEqual(result["status"], "integrated")
            self.assertEqual(target.with_name("extension.js.cp-log-original").read_bytes(), original)
            self.assertEqual(integrate(root)["status"], "already integrated")
            self.assertEqual(len(list((root / "dist").iterdir())), 2)

    @unittest.skipUnless(os.environ.get("CP_LOG_TEST_CPH_BUNDLE"), "Requires the installed CPH bundle")
    def test_actual_shared_button_and_shortcut_function_preserves_cph_and_never_waits_for_logger(self):
        source = Path(os.environ["CP_LOG_TEST_CPH_BUNDLE"]).read_text(encoding="utf-8")
        self.assertIn('case"submitCf":case"submitCSES":(0,u.storeSubmitProblem)(e.problem)', source)
        self.assertIn('(0,c.storeSubmitProblem)(r)', source)
        patched = patched_source(source)
        start = patched.index('t.storeSubmitProblem=e=>')
        end = patched.index(',t.setupCompanionServer=', start)
        function = patched[start:end]
        program = '''
const vm=require('node:vm'),assert=require('node:assert/strict');
const code=JSON.parse(process.argv[1]);
(async()=>{
for(const suffix of ['.py','.cpp'])for(const failure of ['none','missing','throw','reject','unresolved']){
 const calls=[];
 const box={t:{},S:{empty:true},Date,Math,
  f:{readFileSync:()=>Buffer.from('fixture source')},
  v:{getProblemName:()=> '1903A'},p:{getLanguageId:()=>suffix==='.py'?'PyPy 3':'GNU G++17'},
  reporter:{sendTelemetryEvent(){}},logger:{log(){}},y:{default:{SUBMIT_TO_CODEFORCES:'submit'}},
  l:{extensions:{getExtension:()=>failure==='missing'?undefined:{}},commands:{executeCommand(...args){
   if(failure==='throw')throw new Error('logger unavailable');
   calls.push(args);
   if(failure==='reject')return Promise.reject(new Error('logger unavailable'));
   return failure==='unresolved'?new Promise(()=>{}):Promise.resolve();
  }}}};
 vm.runInNewContext(code,box);
 assert.doesNotThrow(()=>box.t.storeSubmitProblem({srcPath:'fixture'+suffix,url:'https://codeforces.com/contest/1903/problem/A'}));
 assert.equal(box.S.sourceCode,'fixture source');
 assert.equal(box.S.languageId,suffix==='.py'?'PyPy 3':'GNU G++17');
 assert.equal(box.S.empty,false);
 assert.equal(calls.length,['missing','throw'].includes(failure)?0:1);
 if(calls.length){assert.equal(calls[0][0],'cpLog.captureSubmission');
  assert.equal(calls[0][1].filePath,'fixture'+suffix);
  assert.deepEqual(Object.keys(calls[0][1]).sort(),['filePath','problemUrl','startedAt']);}
}
await new Promise(resolve=>setImmediate(resolve));
console.log('Actual CPH button/shortcut shared function: Python/C++, one event, no source payload, nonblocking and failure-safe');
})();
'''
        result = subprocess.run(["node", "-e", program, json.dumps(function)], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
