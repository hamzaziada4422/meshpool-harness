"""The Excel kit's recalc.py recalculates without opening a document window (Dec 2026, M4 Mac).

The xlsx skill's Basic macro opened the copy in a full document window (calculateAll, store, close). On macOS the
bundled LibreOffice has no window-less mode, and closing that window let Calc's input timer
(ScInputHandler::DelayTimer) fire on a freed editor: SIGABRT on 291 of 291 recalculations of a PE DCF. The script now
converts the copy with --convert-to from a profile that recalculates on load, as the app's own recalculation does."""
import importlib.util
import subprocess
import sys
from pathlib import Path

XLSX = Path(__file__).resolve().parents[1] / "engines" / "office_kits" / "excel" / "third_party" / "xlsx"


def _load():
    # The docx and pptx skills ship their own `office` package; one imported earlier in this run would shadow this one's.
    saved = {k: sys.modules.pop(k) for k in list(sys.modules) if k == "office" or k.startswith("office.")}
    sys.path.insert(0, str(XLSX))
    try:
        spec = importlib.util.spec_from_file_location("kit_recalc_under_test", XLSX / "recalc.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    finally:
        sys.path.remove(str(XLSX))
        for k in [k for k in sys.modules if k == "office" or k.startswith("office.")]:
            del sys.modules[k]
        sys.modules.update(saved)


def test_no_macro_and_a_recalculate_on_load_profile(tmp_path):
    src = (XLSX / "recalc.py").read_text()
    assert "vnd.sun.star.script" not in src and "RecalculateAndSave" not in src
    R = _load()
    url, err = R.setup_recalc_profile(tmp_path / "profile")
    assert err is None and url.startswith("file:")
    xcu = (tmp_path / "profile" / "user" / "registrymodifications.xcu").read_text()
    for name in ("OOXMLRecalcMode", "ODFRecalcMode"):
        assert f'oor:name="{name}" oor:op="fuse"><value>0</value>' in xcu      # 0 = always recalculate on load
    assert 'oor:name="UseDocumentOOoLockFile" oor:op="fuse"><value>false</value>' in xcu


def test_the_run_is_a_headless_convert_and_reads_the_written_copy(tmp_path, monkeypatch):
    R = _load()
    work = tmp_path / "work"
    (work / "copy").mkdir(parents=True)
    copy = work / "copy" / "model.xlsx"
    copy.write_bytes(b"x")
    seen = {}

    def fake_run(cmd, **kw):
        seen["cmd"] = cmd
        out = Path(cmd[cmd.index("--outdir") + 1])
        (out / "model.xlsx").write_bytes(b"recalculated")
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(R, "run_watched", fake_run)      # LibreOffice is started through run_watched
    monkeypatch.setattr(R, "has_gtimeout", lambda: False)
    monkeypatch.setattr(R, "_write_values", lambda dest, made: seen.setdefault("made", made) and {})
    monkeypatch.setattr(R, "_report", lambda name, found: {"status": "success"})
    assert R._recalc_with_profile("model.xlsx", str(tmp_path / "model.xlsx"), str(copy), 30, work / "profile") == {
        "status": "success"}
    cmd = [c for c in seen["cmd"] if c not in ("timeout", "30")]
    assert cmd[:3] == ["soffice", "--headless", "--norestore"]
    assert cmd[cmd.index("--convert-to") + 1] == "xlsx:Calc MS Excel 2007 XML"
    assert not any("vnd.sun.star.script" in c for c in cmd)
    assert seen["made"] == str(work / "out" / "model.xlsx")


def test_no_written_copy_is_an_error_not_a_success(tmp_path, monkeypatch):
    R = _load()
    (tmp_path / "copy").mkdir()
    copy = tmp_path / "copy" / "m.xlsx"
    copy.write_bytes(b"x")
    monkeypatch.setattr(R, "run_watched", lambda cmd, **kw: subprocess.CompletedProcess(cmd, 0, "", ""))
    monkeypatch.setattr(R, "has_gtimeout", lambda: False)
    got = R._recalc_with_profile("m.xlsx", str(tmp_path / "m.xlsx"), str(copy), 30, tmp_path / "profile")
    assert "wrote no recalculated copy" in got["error"]
