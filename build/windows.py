"""Build the x64 Windows distribution on Linux with uv, MinGW-w64 and NSIS."""
from hashlib import sha256
from pathlib import Path
from runpy import run_path
import os
import shutil
import subprocess
import sys
import zipfile

root = Path(__file__).resolve().parents[1]
build = root / "build"
version = run_path(str(root / "src/__init__.py"))["__version__"]
dist = root / "dist"
stage = dist / "DesktopPetAI"
embed = "https://www.python.org/ftp/python/3.11.9/python-3.11.9-embed-amd64.zip"
digest = "009d6bf7e3b2ddca3d784fa09f90fe54336d5b60f0e0f305c37f400bf83cfd3b"
name = f"DesktopPetAI-v{version}-Setup-x64.exe"


def run(*args):
    subprocess.run(args, check=True, cwd=root)


def dependencies():
    cache = dist / "python.zip"
    if not cache.exists():
        run("curl", "-fsSL", "--retry", "3", embed, "-o", cache)
    if sha256(cache.read_bytes()).hexdigest() != digest:
        raise ValueError("Unexpected CPython download")
    with zipfile.ZipFile(cache) as z:
        for entry in z.namelist():
            if not entry.endswith(".exe"):
                z.extract(entry, stage)
    (stage / "python311._pth").write_text(
        "python311.zip\n.\nlib\nlib/win32\nlib/win32/lib\nlib/pythonwin\n")
    site = dist / "site"
    if "--cached" not in sys.argv:
        if site.exists():
            raise RuntimeError("Use a clean dist directory or pass --cached for a local rebuild")
        run("uv", "pip", "install", "--python-version", "3.11",
            "--python-platform", "x86_64-pc-windows-msvc", "--only-binary", ":all:",
            "--target", site, "-r", build / "windows.lock")
    for file in site.rglob("*"):
        if not file.is_file():
            continue
        rel = file.relative_to(site)
        if set(rel.parts) & {"tests", "__pycache__", "demos", "examples", "benchmarks", "Scripts", "bin"}:
            continue
        if rel.suffix.lower() in {".chm", ".pyc", ".pyi", ".dylib", ".exe", ".lib"}:
            continue
        if rel.parts[0] == "PySide6":
            if rel.parts[1] == "plugins":
                if rel.parts[2] not in {"imageformats", "platforms", "styles", "tls", "iconengines"} or file.name == "qpdf.dll":
                    continue
            elif file.name not in {
                "__init__.py", "_config.py", "_git_pyside_version.py", "pyside6.abi3.dll",
                "Qt6Core.dll", "Qt6Gui.dll", "Qt6Widgets.dll", "Qt6Network.dll", "Qt6Svg.dll",
                "QtCore.pyd", "QtGui.pyd", "QtWidgets.pyd", "QtNetwork.pyd", "QtSvg.pyd"
            }:
                continue
        dest = stage / "lib" / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(file, dest)
    for pattern in ("msvcp*.dll", "vcruntime*.dll", "concrt*.dll"):
        for dll in (site / "shiboken6").glob(pattern):
            shutil.copyfile(dll, stage / dll.name)
    for file in ("lib/PySide6/plugins/platforms/qwindows.dll", "lib/PySide6/plugins/imageformats/qwebp.dll",
                 "lib/livekit/rtc/resources/livekit_ffi.dll", "lib/silero_vad_lite/data/silero_vad_lite.dll",
                 "lib/silero_vad_lite/data/silero_vad.onnx", "lib/_sounddevice_data/portaudio-binaries/libportaudio64bit.dll",
                 "lib/win32/lib/pywin32_bootstrap.py", "msvcp140.dll", "python311.dll"):
        if not (stage / file).is_file():
            raise FileNotFoundError(file)


def launcher():
    rc = dist / "app.rc"
    rc.write_text(f'''1 ICON "assets/icon.ico"
1 VERSIONINFO
FILEVERSION {version.replace(".", ",")},0
PRODUCTVERSION {version.replace(".", ",")},0
FILEOS 0x40004
FILETYPE 1
BEGIN
 BLOCK "StringFileInfo"
 BEGIN
  BLOCK "040904B0"
  BEGIN
   VALUE "FileDescription", "Desktop AI Pet"
   VALUE "FileVersion", "{version}.0"
   VALUE "ProductName", "DesktopPetAI"
   VALUE "ProductVersion", "{version}"
   VALUE "OriginalFilename", "DesktopPetAI.exe"
  END
 END
 BLOCK "VarFileInfo"
 BEGIN
  VALUE "Translation", 0x409, 1200
 END
END
''')
    cc = shutil.which("x86_64-w64-mingw32-gcc-posix") or "x86_64-w64-mingw32-gcc"
    run("x86_64-w64-mingw32-windres", "--preprocessor="+cc, "--preprocessor-arg=-E", "--preprocessor-arg=-xc",
        rc, "-O", "coff", "-o", dist / "icon.o")
    run(cc, "-Os", "-municode", "-mwindows", "-static", "-s", build / "launcher.c",
        dist / "icon.o", "-o", stage / "DesktopPetAI.exe", "-lshell32")


def bundle():
    stage.mkdir(parents=True)
    launcher()
    dependencies()
    shutil.copytree(root / "assets", stage / "assets", ignore=shutil.ignore_patterns("whisper_models"))
    (stage / "src").mkdir()
    for file in (root / "src").glob("*.py"):
        shutil.copyfile(file, stage / "src" / file.name)
    shutil.copyfile(build / "run_pet.py", stage / "run_pet.py")
    # Delete only files we shipped. Leave private settings and unrelated files intact.
    with (dist / "remove.nsh").open("w", encoding="utf-8") as script:
        for f in sorted(stage.rglob("*"), reverse=True):
            suffix = str(f.relative_to(stage)).replace("/", "\\").replace("$", "$$")
            command = "Delete" if f.is_file() else "RMDir"
            print(f'{command} "$INSTDIR\\{suffix}"', file=script)


def setup():
    run("makensis", "-V2", "-DVERSION="+version, "-DOUTPUT="+name, build / "setup.nsi")
    path = dist / name
    with path.open("rb") as handle:
        digest = __import__("hashlib").file_digest(handle, "sha256").hexdigest()
    (dist / (name+".sha256")).write_text(f"{digest}  {name}\n")
    print(path, path.stat().st_size, digest)


if __name__ == "__main__":
    if "--setup-only" not in sys.argv:
        bundle()
    if "--stage-only" not in sys.argv:
        setup()
