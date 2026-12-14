"""macOS Dock: nothing meshpool starts in the background may get a Dock icon of its own (0.0.29, owner's Mac)."""
import importlib.util
import plistlib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _build_all():
    spec = importlib.util.spec_from_file_location("mp_build_all_dock", ROOT / "packaging" / "build_all.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_bundled_libreoffice_is_a_ui_element(tmp_path, monkeypatch):
    plist = tmp_path / "LibreOffice.app" / "Contents" / "Info.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.libreoffice.script"}))
    b = _build_all()
    monkeypatch.setattr(b.shutil, "which", lambda name: None)         # a Mac would run its real codesign on a fake bundle
    assert b.hide_lo_from_dock(tmp_path)
    d = plistlib.loads(plist.read_bytes())
    assert d["LSUIElement"] is True and d["CFBundleIdentifier"] == "org.libreoffice.script"


def test_the_changed_plist_is_signed_again_so_macos_lets_soffice_start(tmp_path, monkeypatch):
    """The executable's signature covers Info.plist: editing it unsigned made macOS kill soffice at launch (the 0.0.29
    Intel Mac build stopped at its LibreOffice check with SIGKILL on every conversion)."""
    plist = tmp_path / "LibreOffice.app" / "Contents" / "Info.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.libreoffice.script"}))
    b = _build_all()
    calls = []

    class R:
        returncode, stdout, stderr = 0, "", ""
    monkeypatch.setattr(b.shutil, "which", lambda name: "/usr/bin/codesign")
    monkeypatch.setattr(b.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or R())
    assert b.hide_lo_from_dock(tmp_path)
    assert calls == [["/usr/bin/codesign", "--force", "--deep", "--sign", "-", str(tmp_path / "LibreOffice.app")]]
    assert plistlib.loads(plist.read_bytes())["LSUIElement"] is True      # edited before it was signed
    R.returncode, R.stderr = 1, "boom"
    with pytest.raises(SystemExit):
        b.hide_lo_from_dock(tmp_path)


def test_missing_libreoffice_plist_fails_the_build(tmp_path):
    with pytest.raises(SystemExit):
        _build_all().hide_lo_from_dock(tmp_path)


def test_mac_relaunch_uses_the_launcher_not_bare_python(tmp_path, monkeypatch):
    from meshpool_harness import updater
    mac = tmp_path / "Meshpool.app" / "Contents"
    (mac / "MacOS").mkdir(parents=True)
    (mac / "MacOS" / "Meshpool").write_text("x")
    py = mac / "Resources" / "python" / "bin" / "python3"
    py.parent.mkdir(parents=True)
    py.write_text("x")
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.sys, "argv", ["meshpool", "app"])
    monkeypatch.setenv("MESHPOOL_PYTHON", str(py))
    assert updater._relaunch_cmd() == [str((mac / "MacOS" / "Meshpool").resolve())]


def test_mac_relaunch_outside_a_bundle_keeps_python(monkeypatch):
    from meshpool_harness import updater
    monkeypatch.setattr(updater.sys, "platform", "darwin")
    monkeypatch.setattr(updater.sys, "argv", ["meshpool", "app"])
    monkeypatch.delenv("MESHPOOL_PYTHON", raising=False)
    monkeypatch.setattr(updater.sys, "executable", "/usr/bin/python3")
    assert updater._relaunch_cmd()[0] == "/usr/bin/python3"


def test_the_release_stops_when_libreoffice_would_show_in_the_dock():
    """LSUIElement is set before signing; the signed app is checked for it before the disk image is made."""
    sh = (Path(__file__).resolve().parents[2] / "packaging" / "mac" / "repack.sh").read_text()
    i = sh.index("Print :LSUIElement")
    assert sh.index("codesign --verify --deep --strict") < i < sh.index("hdiutil create") and "exit 1" in sh[i:i + 300]
