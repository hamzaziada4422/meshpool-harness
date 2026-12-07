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


def test_bundled_libreoffice_is_a_ui_element(tmp_path):
    plist = tmp_path / "LibreOffice.app" / "Contents" / "Info.plist"
    plist.parent.mkdir(parents=True)
    plist.write_bytes(plistlib.dumps({"CFBundleIdentifier": "org.libreoffice.script"}))
    assert _build_all().hide_lo_from_dock(tmp_path)
    d = plistlib.loads(plist.read_bytes())
    assert d["LSUIElement"] is True and d["CFBundleIdentifier"] == "org.libreoffice.script"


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
