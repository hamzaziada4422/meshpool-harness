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


def test_the_sheets_job_writes_its_office_counters_into_qa_json(mac_mode, tmp_path, monkeypatch):
    """The job's own LibreOffice counters land in .run/qa.json (never delivered), under "office"; an outer job id
    (office_jobs) is kept, and the environment is put back afterwards."""
    import json
    import os
    from engines.sheets import engine as E
    from engines.sheets import qa as Q
    from meshpool_harness.core.client import MockClient, tool_call
    monkeypatch.delenv("MH_OFFICE_JOB", raising=False)
    monkeypatch.setenv("MH_DOSSIER", "0")
    for w in ("w", "w2"):
        (tmp_path / w).mkdir()
        shutil.copy(BANKER, tmp_path / w / "model.xlsx")
    book = tmp_path / "w" / "model.xlsx"
    seen = []

    def finish(*a, **k):
        seen.append(os.environ.get("MH_OFFICE_JOB"))
        Q.recalc_values(str(book))
    monkeypatch.setattr(E, "finish_check", finish)
    c = MockClient([tool_call("bash", {"command": "echo hi"}),
                    tool_call("finish", {"answer": "done", "artifacts": ["model.xlsx"], "evidence": ["checked"]})])
    E.solve("Build a model", workdir=str(tmp_path / "w"), task_id="t", max_turns=4, client=c, model="mock",
            review=False)
    qa = json.loads((tmp_path / "w" / ".run" / "qa.json").read_text())
    assert seen and seen[0].startswith("sheets-") and "MH_OFFICE_JOB" not in os.environ
    assert qa["office"]["conversions"] == 1 and qa["office"]["launches"] == 1
    monkeypatch.setenv("MH_OFFICE_JOB", "outer-job")
    seen.clear()
    c = MockClient([tool_call("finish", {"answer": "done", "artifacts": ["model.xlsx"], "evidence": ["checked"]})])
    E.solve("Build a model", workdir=str(tmp_path / "w2"), task_id="t", max_turns=4, client=c, model="mock",
            review=False)
    qa = json.loads((tmp_path / "w2" / ".run" / "qa.json").read_text())
    assert seen == ["outer-job"] and os.environ["MH_OFFICE_JOB"] == "outer-job"
    assert qa["office"]["conversions"] == 0 and qa["office"]["cache_hits"] == 1       # the same workbook: cached
