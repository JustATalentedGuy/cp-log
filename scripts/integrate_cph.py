"""Add one explicit CP Log handoff to the installed CPH submit function.

The button and keyboard route both already use storeSubmitProblem. This small
version/shape-checked patch sends only the source path, URL and click boundary.
It never awaits CP Log, changes CPH's submit data or transmits source itself.
One original 260-KiB bundle is retained beside it for rollback. Re-run explicitly
after a CPH upgrade; there is no startup patcher, watcher or dependency install.
"""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess


MARKER = "/*cp-log:submit-handoff:v1*/"
ANCHOR = 'globalThis.logger.log("Stored savedResponse",S)},t.setupCompanionServer='
PATCH = ('globalThis.logger.log("Stored savedResponse",S);' + MARKER +
         'try{l.extensions.getExtension("cp-log-local.cp-log")&&'
         'l.commands.executeCommand("cpLog.captureSubmission",'
         '{filePath:e.srcPath,problemUrl:e.url,startedAt:Math.floor(Date.now()/1000)})'
         '.then(void 0,()=>{})}catch{}}' + ',t.setupCompanionServer=')


def patched_source(original):
    if MARKER in original:
        if original.count(MARKER) != 1 or PATCH not in original:
            raise ValueError("An unfamiliar CP Log patch exists; no changes made")
        return original
    if original.count(ANCHOR) != 1 or 't.storeSubmitProblem=e=>{const t=e.srcPath,' not in original:
        raise ValueError("This CPH bundle changed; integration needs review before patching")
    return original.replace(ANCHOR, PATCH, 1)


def integrate(extension_directory):
    directory = Path(extension_directory).resolve(strict=True)
    manifest = json.loads((directory / "package.json").read_text(encoding="utf-8"))
    if manifest.get("name") != "competitive-programming-helper" or manifest.get("main") != "dist/extension.js":
        raise ValueError("Not the expected CPH installation")
    target = directory / "dist" / "extension.js"
    if target.is_symlink() or target.resolve().parent != directory / "dist":
        raise ValueError("Refusing a redirected CPH bundle")
    content = target.read_bytes()
    replacement = patched_source(content.decode("utf-8")).encode("utf-8")
    if replacement == content:
        return {"status": "already integrated", "version": manifest["version"]}
    # Parse the complete candidate bundle before replacing executable code.
    check = subprocess.run(["node", "--check", "-"], input=replacement, capture_output=True)
    if check.returncode:
        raise ValueError("Patched CPH bundle did not pass JavaScript syntax validation")
    backup = target.with_name("extension.js.cp-log-original")
    if backup.exists() and backup.read_bytes() != content:
        raise ValueError("Original backup differs; refusing to replace it")
    if not backup.exists():
        backup.write_bytes(content)
    candidate = target.with_name("extension.js.cp-log-pending")
    candidate.write_bytes(replacement)
    candidate.replace(target)
    assert target.read_bytes() == replacement
    return {"status": "integrated", "cph_version": manifest["version"],
            "bundle": str(target), "backup": str(backup),
            "original_sha256": hashlib.sha256(content).hexdigest(),
            "patched_sha256": hashlib.sha256(replacement).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("extension_directory", type=Path)
    print(json.dumps(integrate(parser.parse_args().extension_directory), indent=2))
