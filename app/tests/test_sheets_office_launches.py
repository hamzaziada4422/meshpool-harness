"""One run of the sheets checker recalculates the workbook once (office audit, Dec 2026: every
`python -m engines.sheets.check` made 2 LibreOffice launches, workbook QA and the forge workbook rules recalculating the
same bytes under different cache keys). The review digest of the same workbook is served from the runtime's cache."""
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from meshpool_harness import lo_session as LS  # noqa: E402
from meshpool_harness import office_runtime as OR  # noqa: E402

BANKER = ROOT / "engines" / "sheets" / "examples" / "banker.xlsx"


def _reset():
    OR.shutdown()
    OR._LOCAL_JOBS.clear()
    OR._BROKER_DOWN_UNTIL[0] = 0.0


@pytest.fixture
def mac_mode(monkeypatch, tmp_path):
    """Real LibreOffice through the one-off driver, as on a Mac and on Windows, with the content cache on."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_BROKER", "0")
    monkeypatch.setenv("MH_LO_RESIDENT", "0")
    monkeypatch.setenv("MH_OFFICE_JOB", "sheets-test")
    monkeypatch.delenv("MH_CONVERT_CACHE", raising=False)
    monkeypatch.delenv("MH_SHEETS_JOB", raising=False)
    exe = OR.find_soffice()
    if not exe or not LS.real_office(exe):
        pytest.skip("LibreOffice is not installed here")
    _reset()
    yield exe
    _reset()


def test_one_check_run_recalculates_the_workbook_once(mac_mode, tmp_path, capsys):
    from engines.sheets import check as CLI
    from engines.sheets.review_digest import digest
    p = tmp_path / "model.xlsx"
    shutil.copy(BANKER, p)
    CLI.main([str(p)])
    st = OR.job_stats()
    assert st["conversions"] == 1 and st["launches"] == 1 and st["cache_hits"] >= 1, st   # was 2 and 2
    assert "recalculation failed" not in digest(str(p))
    assert OR.job_stats()["conversions"] == 1                                            # the digest: from the cache
    CLI.main([str(p)])                                                                   # the agent checks again
    assert OR.job_stats()["conversions"] == 1


def test_the_checker_prints_the_stats_of_its_one_check(tmp_path, monkeypatch, capsys):
    """PASS: the stats come from finish_check's own workbook QA, not from a second check of the workbook."""
    from engines.sheets import check as CLI
    from engines.sheets import engine as E
    from engines.sheets import qa as Q

    def finish(answer, artifacts, ws, report=None):
        report["stats"] = {"formulas": 3, "sheets": ["Data"], "named_ranges": [], "recalculated": True}
    monkeypatch.setattr(E, "finish_check", finish)
    monkeypatch.setattr(Q, "check", lambda *a, **k: pytest.fail("checked a second time"))
    assert CLI.main([str(tmp_path / "x.xlsx")]) == 0
    assert capsys.readouterr().out.startswith("PASS: 3 formulas")


def test_no_recalc_scratch_folder_is_left(mac_mode, tmp_path, monkeypatch):
    """qa.recalc used to put a copy made without out_dir in a recalc_* folder removed only at exit (the app runs for
    days); validate_xlsx removed its own only on the normal path. Every scratch copy now lives in a with-block."""
    import tempfile
    from engines.forge.validate_xlsx import validate
    from engines.sheets import check as CLI
    from engines.sheets import qa as Q
    scratch = tmp_path / "tmp"
    scratch.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(scratch))
    p = tmp_path / "model.xlsx"
    shutil.copy(BANKER, p)
    CLI.main([str(p)])
    assert Q.recalc_values(str(p)).sheetnames
    monkeypatch.setattr(OR, "convert", lambda *a, **k: (_ for _ in ()).throw(OR.ConvertFailed("crashed twice")))
    assert any(f["rule"] == "X5" and f["status"] == "not_run" for f in validate(str(p))["failures"])
    assert "recalc_failed" in {i["check"] for i in Q.check(str(p))["issues"]}
    import inspect
    assert inspect.signature(Q.recalc).parameters["out_dir"].default is inspect.Parameter.empty   # the caller's
    OR.shutdown()                                  # the runtime's own runner profile (meshpool-lo-*) is its to remove
    assert list(scratch.iterdir()) == []
