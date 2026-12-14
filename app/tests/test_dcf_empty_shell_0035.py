"""The owner's Edita DCF (14 Dec): the agent asked the general workbook builder for a twelve-tab DCF; it ran out of
turns with nothing written but a cover and a checks header, the empty shell was reported as a built file, and every
repair (the builder again, the DCF builder, a script, reading it back) was then refused. Now: a shell of empty tabs is
said to be one and built again, it never locks the chat, and it is never also called a file to deliver. No engines, no model."""
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.agent import office_jobs as OJ  # noqa: E402

TABS = ["Cover", "Assumptions", "Historical financials", "Revenue build", "P&L forecast", "Fixed asset schedule",
        "Debt schedule", "Working capital", "DCF", "Sensitivities", "Summary", "Checks"]
ASK = "Build a DCF for Edita, five years back and five forward, with fixed asset and debt schedules"


def _shell(p: Path, formula=False, filled=False):
    wb = openpyxl.Workbook()
    wb.active.title = TABS[0]
    wb.active["B2"] = "Company DCF valuation model"
    for t in TABS[1:]:
        ws = wb.create_sheet(t)
        if filled:
            ws["A1"], ws["B1"] = "Revenue", 100
    wb["Checks"]["A1"] = "Checks"
    if formula:
        wb["DCF"]["B2"] = "=1+1"
    wb.save(p)
    return p


def test_a_shell_of_empty_tabs_is_told_apart_from_a_model(tmp_path):
    assert OJ.hollow_workbook(_shell(tmp_path / "a.xlsx")) == (10, 12)
    assert OJ.hollow_workbook(_shell(tmp_path / "b.xlsx", formula=True)) is None
    assert OJ.hollow_workbook(_shell(tmp_path / "c.xlsx", filled=True)) is None      # values in every tab: data
    (tmp_path / "d.xlsx").write_bytes(b"not a workbook")
    assert OJ.hollow_workbook(tmp_path / "d.xlsx") is None
    assert OJ.hollow_workbook(tmp_path / "e.docx") is None


FAKE = ("import json, openpyxl; wb = openpyxl.Workbook(); wb.active.title = 'Cover'; wb.active['B2'] = 'DCF'; "
        "[wb.create_sheet(t) for t in ('Assumptions', 'DCF', 'Debt schedule', 'Checks')]; wb.save('Model.xlsx'); "
        "print(json.dumps({'ok': False, 'reason': 'turn cap 50 reached', "
        "'steps': [{'ok': False, 'reason': 'turn cap 50 reached', 'answer': 'Built the tabs.', "
        "'artifacts': ['Model.xlsx']}]}))")


@pytest.fixture
def fake(monkeypatch):
    monkeypatch.setattr("engines.forge.tools.qa_summary", lambda files: "")
    saved = dict(OJ.JOBS)
    OJ.JOBS.clear()
    real = OJ.new_job
    starts = []

    def new_job(*a, **k):
        jid = real(*a, **k)
        OJ.JOBS[jid]["cmd"] = [sys.executable, "-c", FAKE]
        starts.append(jid)
        return jid
    monkeypatch.setattr(OJ, "new_job", new_job)
    yield starts
    OJ.JOBS.clear()
    OJ.JOBS.update(saved)


def _build(root, request):
    jid, how = OJ.start("sheets", request, [], root, scope="chat-E")
    if not how:
        OJ.run(jid, timeout=60)
    return jid, how, OJ.report(jid, reused=how)[0]


def test_an_empty_shell_is_reported_as_one_and_built_again_when_asked(tmp_path, fake):
    jid, how, text = _build(tmp_path, ASK)
    assert "EMPTY SHELL, NOT A MODEL" in text and "dcf_from_scanned" not in text and "Deliver this file" not in text
    assert "stopped before it wrote the model" in text
    jid2, how2, _ = _build(tmp_path, ASK)                   # the same request again: a new build, never "done"
    assert how2 == "" and jid2 != jid and len(fake) == 2
