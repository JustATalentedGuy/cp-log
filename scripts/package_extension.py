"""Create one small local VSIX using only the standard library. No build copies."""

import json
from pathlib import Path
import zipfile


def package(root):
    root = Path(root).resolve()
    manifest = json.loads((root / "package.json").read_text(encoding="utf-8"))
    version = manifest["version"]
    vsix_manifest = f'''<?xml version="1.0" encoding="utf-8"?>
<PackageManifest Version="2.0.0" xmlns="http://schemas.microsoft.com/developer/vsx-schema/2011">
<Metadata><Identity Language="en-US" Id="cp-log" Version="{version}" Publisher="cp-log-local"/>
<DisplayName>CP Log</DisplayName><Description xml:space="preserve">Local problem log with optional reviews</Description>
<Tags>competitive-programming</Tags><Categories>Other</Categories><GalleryFlags>Public</GalleryFlags>
<Properties><Property Id="Microsoft.VisualStudio.Code.Engine" Value="^1.105.0"/></Properties></Metadata>
<Installation><InstallationTarget Id="Microsoft.VisualStudio.Code"/></Installation><Dependencies/>
<Assets><Asset Type="Microsoft.VisualStudio.Code.Manifest" Path="extension/package.json" Addressable="true"/></Assets>
</PackageManifest>'''
    extensions = {"json": "application/json", "vsixmanifest": "text/xml", "js": "application/javascript",
                  "css": "text/css", "html": "text/html", "py": "text/plain", "md": "text/markdown",
                  "png": "image/png"}
    content_types = ('<?xml version="1.0" encoding="utf-8"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">' +
        ''.join(f'<Default Extension="{extension}" ContentType="{content_type}"/>'
                for extension, content_type in extensions.items()) + '</Types>')
    files = [root / name for name in ("package.json", "README.md")]
    for directory in ("cp_log", "extension", "web"):
        files.extend(path for path in (root / directory).rglob("*")
                     if path.is_file() and path.suffix in (".py", ".js", ".css", ".html"))
    files.extend(path for path in (root / "screenshots").glob("*.png") if path.is_file())
    output = root / "dist" / "cp-log.vsix"
    output.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("extension.vsixmanifest", vsix_manifest)
        archive.writestr("[Content_Types].xml", content_types)
        for path in sorted(files):
            archive.write(path, "extension/" + path.relative_to(root).as_posix())
    with zipfile.ZipFile(output) as archive:
        assert archive.testzip() is None
        assert not any("node_modules" in name or "__pycache__" in name for name in archive.namelist())
    print(json.dumps({"package": str(output), "bytes": output.stat().st_size, "source_files": len(files)}))
    return output


if __name__ == "__main__":
    package(Path(__file__).resolve().parent.parent)
