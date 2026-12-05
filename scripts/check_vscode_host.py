"""Use the installed VS Code in a disposable profile. No downloads or user data."""

import hashlib
import json
import os
from contextlib import contextmanager
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from cp_log.store import Store


@contextmanager
def temporary_profile():
    root = Path(tempfile.mkdtemp(prefix="cp-log-native-test-")).resolve()
    try:
        yield root
    finally:
        assert root.parent == Path(tempfile.gettempdir()).resolve()
        assert root.name.startswith("cp-log-native-test-") and not root.is_junction()
        # Chromium children may close inherited log/GPU handles just after the
        # main test process exits. Never retain a profile or kill another window.
        for attempt in range(20):
            try:
                shutil.rmtree(root)
                break
            except PermissionError:
                if attempt == 19:
                    raise
                time.sleep(.25)


def main():
    app = Path(__file__).resolve().parent.parent
    if os.name != "nt":
        raise RuntimeError("This optional native VS Code check currently supports Windows only")
    executable = Path(os.environ.get("CP_LOG_VSCODE",
        str(Path.home() / "AppData/Local/Programs/Microsoft VS Code/Code.exe")))
    if not executable.is_file():
        raise RuntimeError("Set CP_LOG_VSCODE to your Code.exe path for this optional check")
    with temporary_profile() as directory:
        temporary = Path(directory).resolve(strict=True)
        workspace = temporary / "workspace"
        workspace.mkdir()
        profile = temporary / "profile"
        settings = workspace / ".vscode"
        settings.mkdir()
        python = sys.executable
        (settings / "settings.json").write_text(json.dumps({"cpLog.pythonPath": str(python)}), encoding="utf-8")
        metadata = workspace / ".cph"
        metadata.mkdir()
        for suffix, source in ((".py", "print(42)\n"), (".cpp", "int main() { return 0; }\n")):
            file = workspace / ("solution" + suffix)
            file.write_text(source, encoding="utf-8")
            digest = hashlib.md5(str(file).encode()).hexdigest()
            (metadata / f".{file.name}_{digest}.prob").write_text(json.dumps({"srcPath": str(file),
                "name": "Host Test", "url": "https://codeforces.com/contest/1903/problem/A"}), encoding="utf-8")
        identity = str(workspace).lower() if os.name == "nt" else str(workspace)
        data = profile / "User/globalStorage/cp-log-local.cp-log" / hashlib.sha256(identity.encode()).hexdigest()[:16]
        assert data.resolve().is_relative_to(temporary)
        store = Store(data / "log.sqlite", workspace)
        store.record_submissions([{"id": 1, "creationTimeSeconds": 1700000001,
            "verdict": "OK", "problem": {"contestId": 1903, "index": "A",
                "name": "Host Test", "tags": [], "rating": 800}}])
        (data / "config.json").write_text(json.dumps({}), encoding="utf-8")
        env = os.environ.copy()
        env.pop("ELECTRON_RUN_AS_NODE", None)
        env["CP_LOG_HOST_TEST_REPORT"] = str(temporary / "result.json")
        startup = subprocess.STARTUPINFO()
        startup.dwFlags |= subprocess.STARTF_USESHOWWINDOW
        startup.wShowWindow = 0
        command = [str(executable), str(workspace), "--new-window", "--skip-welcome",
            "--skip-release-notes", "--disable-workspace-trust", "--disable-extensions",
            "--user-data-dir", str(profile), "--extensions-dir", str(temporary / "extensions"),
            "--extensionDevelopmentPath", str(app), "--extensionTestsPath", str(app / "tests/vscode_host.cjs")]
        with (temporary / "host.log").open("wb") as output:
            process = subprocess.Popen(command, stdout=output, stderr=output, env=env, startupinfo=startup)
            try:
                status = process.wait(timeout=60)
            except subprocess.TimeoutExpired:
                # Only the process tree started by this test, never the user's VS Code.
                if process.poll() is None:
                    subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"], capture_output=True)
                process.wait(timeout=10)
                report = temporary / "result.json"
                detail = report.read_text(encoding="utf-8") if report.exists() else 'test runner did not start'
                log = (temporary / "host.log").read_text(encoding="utf-8", errors="replace")[-2500:]
                raise RuntimeError(f"Isolated VS Code host timed out: {detail}\n{log}")
        report = temporary / "result.json"
        if status or not report.is_file():
            raise RuntimeError((temporary / "host.log").read_text(encoding="utf-8", errors="replace")[-4000:])
        print(report.read_text(encoding="utf-8"))


if __name__ == "__main__":
    main()
