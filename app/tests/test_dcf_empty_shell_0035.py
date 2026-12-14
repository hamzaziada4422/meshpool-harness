"""The owner's Edita DCF (14 Dec): the agent asked the general workbook builder for a twelve-tab DCF; it ran out of
turns with nothing written but a cover and a checks header, the empty shell was reported as a built file, and every
repair (the builder again, the DCF builder, a script, reading it back) was then refused. Now: a shell of empty tabs is
said to be one and built again, it never locks the chat, and a DCF goes to dcf_from_scanned. No engines, no model."""
import json
import sys
from pathlib import Path

import openpyxl
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from meshpool_harness.agent import office_jobs as OJ  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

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
    assert "EMPTY SHELL, NOT A MODEL" in text and "dcf_from_scanned" in text
    assert "stopped before it wrote the model" in text
    jid2, how2, _ = _build(tmp_path, ASK)                   # the same request again: a new build, never "done"
    assert how2 == "" and jid2 != jid and len(fake) == 2


class _Mcp:
    def __init__(self, names):
        self.names = names

    def schemas(self):
        return [{"function": {"name": f"mcp__meshpool-office__{n}"}} for n in self.names]


def _agent(msgs=(ASK,), tools=("dcf_from_scanned", "make_spreadsheet")):
    me = Agent.__new__(Agent)
    me.messages = [{"role": "user", "content": m} for m in msgs]
    me.mcp = _Mcp(tools)
    return me


def _call(name, request):
    return {"function": {"name": f"mcp__meshpool-office__{name}", "arguments": json.dumps({"request": request})}}


def test_a_dcf_goes_to_the_dcf_builder_not_the_general_one():
    why = _agent()._dcf_builder_guard("make_spreadsheet", _call("make_spreadsheet", ASK), {})
    assert why.startswith("Not run") and "dcf_from_scanned" in why
    assert _agent()._dcf_builder_guard("make_spreadsheet", _call("make_spreadsheet", "A budget for the team"), {}) == ""
    assert _agent()._dcf_builder_guard("make_spreadsheet", _call("make_spreadsheet", ASK), {"dcf_ok": True}) == ""
    assert _agent()._dcf_builder_guard("make_spreadsheet", _call("make_spreadsheet", ASK), {"dcf_fail": 3}) == ""
    assert _agent(tools=("make_spreadsheet",))._dcf_builder_guard(
        "make_spreadsheet", _call("make_spreadsheet", ASK), {}) == ""


def test_an_unfinished_file_never_locks_the_chat(monkeypatch):
    """After a delivered file, a couple more calls run and then the agent must answer; an empty shell or a draft is
    not delivered, so the rebuild and the DCF builder still run."""
    me = _agent()
    for name in ("_office_wait_guard", "_late_guard", "_helper_write_guard", "_scope_guard", "_dcf_hand_guard",
                 "_dcf_builder_guard", "_office_look_guard"):
        monkeypatch.setattr(me, name, lambda *a, **k: "", raising=False)
    monkeypatch.setattr(me, "_check_ran", lambda short, c, g, out: out, raising=False)
    for name in ("_scratch_rewrite_note", "_shape_run_note", "_cycle_note", "_office_verify_note"):
        monkeypatch.setattr(me, name, lambda *a, **k: "", raising=False)
    me.root, me.ws = Path("."), type("W", (), {"edits": 0})()
    shell = ("The sheets engine stopped before it wrote the model.\nFiles:\n- Edita DCF Model.xlsx\n"
             "EMPTY SHELL, NOT A MODEL: Edita DCF Model.xlsx has 10 of 12 tabs empty and no formulas at all.")
    monkeypatch.setattr(me, "_guarded_tool_inner", lambda c, g, cut=False: shell, raising=False)
    g = {}
    me._guarded_tool(_call("make_spreadsheet", ASK), g)
    assert "office_done" not in g
    done = "The sheets engine finished; its quality checks passed.\nFiles:\n- Budget.xlsx"
    monkeypatch.setattr(me, "_guarded_tool_inner", lambda c, g, cut=False: done, raising=False)
    me._guarded_tool(_call("make_spreadsheet", "A budget"), g)
    assert g.get("office_done") == 0                         # a delivered file still ends the turn soon after
