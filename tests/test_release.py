"""Release consistency and Windows startup registration, without registry access."""
from pathlib import Path
import sys
from types import SimpleNamespace
from contextlib import nullcontext

import src
from src.config import set_windows_autostart

root = Path(__file__).resolve().parents[1]


def test_setup_and_notes_use_current_version():
    from runpy import run_path
    config = run_path(str(root / "build/windows.py"))
    version = src.__version__
    assert config["version"] == version
    assert config["name"] == f"DesktopPetAI-v{version}-Setup-x64.exe"
    for file in (f"RELEASE-NOTES-v{version}.md", "README.md", "START-HERE.md"):
        assert config["name"] in (root / file).read_text(encoding="utf-8")


def test_exe_autostart_does_not_require_python(monkeypatch):
    exe = str(root / "Example Folder" / "DesktopPetAI.exe")
    values = {}
    monkeypatch.setattr(sys, "executable", exe)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "winreg", SimpleNamespace(
        HKEY_CURRENT_USER=0, KEY_SET_VALUE=2, REG_SZ=1,
        CreateKeyEx=lambda *args: nullcontext(None),
        SetValueEx=lambda key, name, res, typ, val: values.__setitem__(name, val),
    ))
    assert set_windows_autostart(True)
    assert values[src.__app_name__] == f'"{exe}"'


def test_release_voice_dependencies_match():
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
    lock = (root / "build/windows.lock").read_text().splitlines()
    versions = {canonicalize_name(n): v for n, v in (line.split("==") for line in lock)}
    for raw in (root / "requirements.txt").read_text().splitlines():
        if raw.strip() and not raw.lstrip().startswith("#"):
            req = Requirement(raw)
            name = canonicalize_name(req.name)
            if name == "pyside6":
                name = "pyside6-essentials"
            assert versions[name] in req.specifier
