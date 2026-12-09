'use strict';
const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const crypto = require('node:crypto');
const {readContext, problemId} = require('../extension/context');
const {Backend} = require('../extension/backend');

function fixture(t, suffix = '.py') {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'cp-log-ext space-'));
  t.after(() => fs.rmSync(root, {recursive: true, force: true}));
  const file = path.join(root, 'Solution' + suffix);
  fs.writeFileSync(file, 'solution');
  fs.mkdirSync(path.join(root, '.cph'));
  const metadata = path.join(root, '.cph', `.Solution${suffix}_${crypto.createHash('md5').update(file).digest('hex')}.prob`);
  fs.writeFileSync(metadata, JSON.stringify({name: 'A. Halloumi Boxes', srcPath: file,
    url: 'https://codeforces.com/contest/1903/problem/A'}));
  return {root, file, metadata};
}

function mockExtension(t, suffix = '.py', handle = 'example_user') {
  const fixtureData = fixture(t, suffix);
  const {root, file} = fixtureData;
  const callbacks = new Map(), events = [], panels = [];
  const row = {problem_id: 'codeforces:1903:A', name: 'Halloumi Boxes', tags: ['sortings'],
    rating: 800, submission_count: 1, outcome: '', failure_mode: '', key_insight: ''};
  class FakeBackend {
    request(action, fields, onEvent) {
      events.push({action, fields});
      let result;
      if (action === 'state') result = {handle, problems: [row], outcomes: ['Unsolved'], failure_modes: ['misread']};
      else if (action === 'watch') result = {status: 'confirmed', code_linked: true};
      else if (action === 'sync') result = {status: 'synced', stats: {problems: 2, recorded_submissions: 3}};
      else result = {status: 'saved'};
      onEvent?.(result);
      return {promise: Promise.resolve(result), cancel() {}};
    }
    dispose() {}
  }
  const folder = {uri: {fsPath: root}};
  const vscode = {
    workspace: {isTrusted: true, workspaceFolders: [folder], getWorkspaceFolder: () => folder,
      getConfiguration: () => ({get: (key, fallback) => fallback})},
    commands: {registerCommand(id, callback) { callbacks.set(id, callback); return {dispose() {}}; },
      async executeCommand(id) {events.push({action: id});}},
    Uri: {file: fsPath => ({scheme: 'file', fsPath})}, StatusBarAlignment: {Left: 1}, ViewColumn: {Beside: 2},
    window: {
      activeTextEditor: {document: {uri: {scheme: 'file', fsPath: file}}},
      createStatusBarItem: () => ({show() {}, dispose() {}}),
      showInputBox: async () => {events.push({action: 'input'}); return undefined;},
      showQuickPick: async () => { throw new Error('Review must never show a logged-problem picker.'); },
      showErrorMessage: message => events.push({action: 'error', message}),
      showInformationMessage() {},
      createWebviewPanel() {
        const panel = {webview: {cspSource: 'https://test.example', postMessage: value => events.push({action: 'post', value}),
          asWebviewUri: uri => ({toString: () => 'https://test.example/' + path.basename(uri.fsPath)}),
          onDidReceiveMessage(callback) {panel.receive = callback; return {dispose() {}};}}, onDidDispose() {}};
        panels.push(panel);
        return panel;
      },
    },
  };
  const module = {exports: {}};
  const sandbox = {module, exports: module.exports, process, console, URL,
    require: name => name === 'vscode' ? vscode : name === './backend' ? {Backend: FakeBackend} :
      name === './context' ? require('../extension/context') : require(name)};
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../extension/extension.js'), 'utf8'), sandbox);
  module.exports.activate({subscriptions: [], extensionPath: path.resolve(__dirname, '..'),
    globalStorageUri: {fsPath: path.join(root, 'storage')}});
  t.after(() => module.exports.deactivate());
  return {...fixtureData, callbacks, events, panels, vscode, row};
}

test('activation registers commands without launching a backend or asking for input', t => {
  const {callbacks, events, panels} = mockExtension(t);
  assert.equal(callbacks.has('cpLog.openLog'), true);
  assert.equal(callbacks.has('cpLog.logCodeChef'), true);
  assert.equal(callbacks.has('cpLog.export'), true);
  assert.equal(events.length, 0);
  assert.equal(panels.length, 0);
  const manifest = require('../package.json');
  assert.deepEqual(manifest.activationEvents, ['onCommand:cpLog.captureSubmission']);
  assert.equal(callbacks.has('cpLog.reviewLogged'), false);
  assert.equal(manifest.contributes.commands.some(item => item.command === 'cpLog.reviewLogged'), false);
  assert.equal(manifest.contributes.menus['editor/title'].some(item => item.command === 'cpLog.logCodeChef'), true);
  assert.equal(manifest.contributes.menus['editor/title'].some(item => item.command === 'cpLog.reviewCurrent'), true);
  assert.equal(manifest.contributes.menus['view/title'].some(item => item.command === 'cpLog.logCodeChef'), true);
  assert.equal(manifest.contributes.menus['view/title'].some(item => item.command === 'cpLog.reviewCurrent'), true);
  assert.equal(manifest.contributes.menus['editor/context'].some(item => item.command === 'cpLog.logCodeChef'), true);
  assert.equal(manifest.dependencies, undefined);
});

for (const suffix of ['.py', '.cpp']) {
  test(`CPH's submission event logs ${suffix} without resubmitting or opening review`, async t => {
    const fixtureData = mockExtension(t, suffix);
    const {callbacks, events, panels, file, root} = fixtureData;
    assert.equal(readContext(root, file).problem_id, 'codeforces:1903:A');
    await callbacks.get('cpLog.captureSubmission')({filePath: file,
      problemUrl: 'https://codeforces.com/contest/1903/problem/A', startedAt: 1700000000});
    assert.deepEqual(events.map(event => event.action), ['state', 'watch']);
    assert.equal(events[1].fields.code_path, file);
    assert.equal(events[1].fields.problem_id, 'codeforces:1903:A');
    assert.equal(events[1].fields.started_at, 1700000000);
    assert.equal(panels.length, 0);
  });
}

test('missing setup never blocks CPH submission or opens a setup/review form', async t => {
  const {callbacks, events, panels, file} = mockExtension(t, '.cpp', '');
  await callbacks.get('cpLog.captureSubmission')({filePath: file,
    problemUrl: 'https://codeforces.com/contest/1903/problem/A', startedAt: 1700000000});
  assert.deepEqual(events.map(event => event.action), ['state']);
  assert.equal(panels.length, 0);
});

test('setting the public handle automatically starts the full history import', async t => {
  const {callbacks, events, panels, vscode} = mockExtension(t, '.py', '');
  vscode.window.showInputBox = async () => 'example_user';
  await callbacks.get('cpLog.configure')();
  assert.deepEqual(events.map(event => event.action), ['state', 'configure', 'sync']);
  assert.equal(events[1].fields.handle, 'example_user');
  assert.equal(events[2].fields.full, true);
  assert.equal(panels.length, 0);
});

test('Sync Account explicitly rechecks full history without asking for review details', async t => {
  const {callbacks, events, panels} = mockExtension(t);
  const result = await callbacks.get('cpLog.sync')();
  assert.deepEqual(events.map(event => event.action), ['sync']);
  assert.equal(events[0].fields.full, true);
  assert.equal(result.stats.recorded_submissions, 3);
  assert.equal(panels.length, 0);
});

test('a later review exposes only three optional fields and sends partial edits', async t => {
  const {callbacks, events, panels} = mockExtension(t);
  await callbacks.get('cpLog.reviewCurrent')();
  assert.equal(panels.length, 1);
  const panel = panels[0];
  assert.equal((panel.webview.html.match(/<select /g) || []).length, 2);
  assert.equal((panel.webview.html.match(/<textarea /g) || []).length, 1);
  assert.doesNotMatch(panel.webview.html, /\brequired(?:\s|=|>)/);
  await panel.receive({type: 'save', fields: {key_insight: 'Filled in later'}});
  const save = events.find(event => event.action === 'review');
  assert.equal(save.fields.problem_id, 'codeforces:1903:A');
  assert.deepEqual(save.fields.fields, {key_insight: 'Filled in later'});
});

test('legacy submit alias invokes CPH once and does not start a second capture', async t => {
  const {callbacks, events} = mockExtension(t);
  await callbacks.get('cpLog.submit')();
  assert.deepEqual(events.map(event => event.action), ['cph.submitToCodeForces']);
});

test('review requires an open problem and never offers closed log entries', async t => {
  const {callbacks, events, panels, vscode, file} = mockExtension(t);
  vscode.window.activeTextEditor = undefined;
  await callbacks.get('cpLog.reviewCurrent')();
  await callbacks.get('cpLog.reviewCurrent')({scheme: 'file', fsPath: file});
  assert.equal(panels.length, 0);
  assert.equal(events.filter(event => event.action === 'state').length, 0);
  assert.equal(events.filter(event => event.action === 'error').length, 2);
});

test('review title button keeps the clicked open file when another editor has focus', async t => {
  const {callbacks, panels, vscode, file} = mockExtension(t);
  const editor = vscode.window.activeTextEditor;
  vscode.window.visibleTextEditors = [editor];
  vscode.window.activeTextEditor = undefined;
  await callbacks.get('cpLog.reviewCurrent')({scheme: 'file', fsPath: file});
  assert.equal(panels.length, 1);
});

test('CPH event uses its own problem file even after the active editor changed', async t => {
  const {callbacks, events, vscode, file} = mockExtension(t);
  vscode.window.activeTextEditor = undefined;
  await callbacks.get('cpLog.captureSubmission')({filePath: file,
    problemUrl: 'https://codeforces.com/contest/1903/problem/A', startedAt: 1700000000});
  assert.deepEqual(events.map(event => event.action), ['state', 'watch']);
});

test('stale CPH URL cannot create an incorrect file association', async t => {
  const {callbacks, events, file} = mockExtension(t);
  await callbacks.get('cpLog.captureSubmission')({filePath: file,
    problemUrl: 'https://codeforces.com/contest/1904/problem/A', startedAt: 1700000000});
  assert.equal(events.length, 0); // Submit-time errors stay in the status bar.
});

test('exact CPH identity handles Windows path casing and refuses ambiguous URLs', t => {
  const {root, file, metadata} = fixture(t, '.cpp');
  const duplicate = path.join(root, '.cph', '.Solution.cpp_other.prob');
  const data = JSON.parse(fs.readFileSync(metadata, 'utf8'));
  if (process.platform === 'win32') data.srcPath = data.srcPath.toUpperCase();
  fs.writeFileSync(metadata, JSON.stringify(data));
  assert.equal(readContext(root, file).problem_id, 'codeforces:1903:A');
  fs.writeFileSync(duplicate, JSON.stringify({...data, url: 'https://codeforces.com/problemset/problem/1904/A'}));
  assert.throws(() => readContext(root, file), /Multiple CPH/);
  assert.throws(() => problemId('https://codeforces.com.evil.test/contest/1903/problem/A'), /not Codeforces or CodeChef/);
  assert.equal(problemId('https://www.codechef.com/problems/EXAM_RESULT'), 'codechef:EXAM_RESULT');
  assert.throws(() => problemId('https://codechef.com.evil.test/problems/EXAM_RESULT'), /is not Codeforces or CodeChef/);
});

test('CodeChef result is logged only after manual verdict selection for the open CPH solution', async t => {
  const data = mockExtension(t);
  const metadata = JSON.parse(fs.readFileSync(data.metadata, 'utf8'));
  metadata.name = 'Exam Result';
  metadata.url = 'https://www.codechef.com/problems/EXAM_RESULT';
  fs.writeFileSync(data.metadata, JSON.stringify(metadata));
  data.vscode.window.showQuickPick = async entries => entries.find(entry => entry.value === 'OK');
  const capture = readContext(data.root, data.file);
  assert.deepEqual({...capture}, {problem_id:'codechef:EXAM_RESULT', url:'https://www.codechef.com/problems/EXAM_RESULT',
    name:'Exam Result', code_path:data.file});
  await data.callbacks.get('cpLog.logCodeChef')();
  assert.deepEqual(data.events.map(event => event.action), ['manual_codechef']);
  assert.equal(data.events[0].fields.verdict, 'OK');
  assert.equal(data.events[0].fields.code.problem_id, 'codechef:EXAM_RESULT');
  assert.equal(data.events[0].fields.code.code_path, data.file);
});

test('Review Current Problem works for a logged CodeChef problem and explains an unlogged one', async t => {
  const data = mockExtension(t);
  const metadata = JSON.parse(fs.readFileSync(data.metadata, 'utf8'));
  metadata.name = 'Exam Result';
  metadata.url = 'https://www.codechef.com/problems/EXAM_RESULT';
  fs.writeFileSync(data.metadata, JSON.stringify(metadata));
  data.row.problem_id = 'codechef:EXAM_RESULT';
  data.row.name = 'Exam Result';
  await data.callbacks.get('cpLog.reviewCurrent')();
  assert.equal(data.panels.length, 1);
  assert.match(data.panels[0].webview.html, /Problem review/);

  data.row.problem_id = 'codechef:OTHER';
  await data.callbacks.get('cpLog.reviewCurrent')();
  assert.equal(data.events.at(-1).action, 'error');
  assert.match(data.events.at(-1).message, /Log CodeChef Submission first/);
});

test('the actual Node/Python bridge handles paths with spaces and exits after each command', async t => {
  const {root} = fixture(t);
  const python = process.env.CP_LOG_PYTHON || 'python';
  const backend = new Backend(python, path.resolve(__dirname, '..'), root, path.join(root, 'log data'));
  t.after(() => backend.dispose());
  assert.equal((await backend.request('configure', {handle: 'example_user'}).promise).status, 'configured');
  const state = await backend.request('state').promise;
  assert.equal(state.handle, 'example_user');
  assert.equal(state.stats.recorded_submissions, 0);
  assert.equal(backend.children.size, 0);
  assert.deepEqual(fs.readdirSync(path.join(root, 'log data')).sort(), ['config.json', 'log.sqlite']);
});

test('the real local page is reused, authenticated and stopped with its owner', async t => {
  const {root} = fixture(t);
  const python = process.env.CP_LOG_PYTHON || 'python';
  const backend = new Backend(python, path.resolve(__dirname, '..'), root, path.join(root, 'log data'));
  t.after(() => backend.dispose());
  const url = new URL(await backend.openPage());
  assert.equal(await backend.openPage(), url.href);
  const headers = {Authorization: 'Bearer ' + url.hash.slice(1)};
  const response = await fetch(url.origin + '/api/log', {headers});
  assert.equal(response.status, 200);
  assert.equal((await response.json()).stats.problems, 0);
  assert.equal((await fetch(url.origin + '/api/log')).status, 403);
  const child = backend.page.child;
  const closed = new Promise(resolve => child.once('close', resolve));
  child.stdin.end(); // A closed/crashed VS Code window releases the owner pipe.
  await closed;
  assert.equal(backend.children.size, 0);
  assert.equal(backend.page, undefined);
});
