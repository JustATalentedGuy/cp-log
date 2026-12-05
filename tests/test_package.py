import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
import zipfile

from scripts.package_extension import package


class PackagePrivacyTests(unittest.TestCase):
    def test_package_contains_only_application_files_and_public_readme(self):
        with tempfile.TemporaryDirectory(prefix="cp-log-package-") as directory:
            root = Path(directory)
            (root / "package.json").write_text(json.dumps({"version": "0.3.3"}), encoding="utf-8")
            (root / "README.md").write_text("Public setup guide", encoding="utf-8")
            for name in ("GOAL.md", ".env", "log.sqlite", "tracker.xlsx", "solution.cpp", "solution.py"):
                (root / name).write_text("PRIVATE: do not package", encoding="utf-8")
            for name, filename in (("cp_log", "__init__.py"), ("extension", "extension.js"), ("web", "index.html")):
                (root / name).mkdir()
                (root / name / filename).write_text("application fixture", encoding="utf-8")
                (root / name / "log.sqlite").write_text("PRIVATE: do not package", encoding="utf-8")
            (root / "screenshots").mkdir()
            (root / "screenshots" / "example.png").write_bytes(b"documentation image fixture")
            (root / "screenshots" / "log.sqlite").write_text("PRIVATE: do not package", encoding="utf-8")
            with contextlib.redirect_stdout(io.StringIO()):
                output = package(root)
            with zipfile.ZipFile(output) as archive:
                self.assertEqual(set(archive.namelist()), {
                    "extension.vsixmanifest", "[Content_Types].xml",
                    "extension/package.json", "extension/README.md",
                    "extension/cp_log/__init__.py", "extension/extension/extension.js",
                    "extension/web/index.html",
                    "extension/screenshots/example.png",
                })
                self.assertFalse(any(b"PRIVATE: do not package" in archive.read(name) for name in archive.namelist()))
