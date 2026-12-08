"""The MD supervises the maker (engines/review/maker_md.py): brief, build, gate, review, fix, until it passes, offline."""
import json

import pytest
from openpyxl import Workbook
from openpyxl.styles import Font

from engines.review import maker_md as M
from meshpool_harness.core.client import MockClient


def reply(d):
    return {"role": "assistant", "content": json.dumps(d)}


def workbook(path, sourced):
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws.append(["Item", "Amount", "Source"])
    ws.append(["Rent", 1200, "Lease, Jan 2026" if sourced else None])
    ws["B2"].font = Font(color="0000FF")
    ws.append(["Total", "=SUM(B2:B2)", None])
    wb.save(str(path))
    return str(path)


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")


def test_a_budget_goes_brief_build_gate_review_fix_and_passes(tmp_path):
    client = MockClient([
        reply({"brief": "1. Tabs: Summary, Assumptions, Detail, Checks. 2. Every rate has a Source and a date.",
               "assumptions": ["monthly"], "ask_user": ["Which currency?"]}),
        reply({"accept": False, "objections": [{"where": "Budget!B2", "issue": "Rent has no source", "fix": "Cite the lease", "blocking": True}]}),
        reply({"accept": True, "objections": []}),
    ])
    prompts = []

    def maker(prompt):
        prompts.append(prompt)
        return workbook(tmp_path / "budget.xlsx", sourced=len(prompts) > 1)

    out = M.run("make a monthly budget for a small office", maker, client, "m", "excel", project=tmp_path, rounds=3)
    assert out["accepted"] and out["rounds"] == 2 and out["kind"] == "budget"
    assert "MD BUILD BRIEF" in prompts[0] and "Which currency?" in prompts[0]      # the maker builds to the MD's brief
    assert prompts[1].startswith("The MD sent this back") and "Rent has no source" in prompts[1]
    assert "source_missing" in prompts[1]                                           # the deterministic gate spoke too
    assert [h["node"] for h in out["history"]] == ["brief", "build", "gate", "review", "build", "gate", "review"]
    first = client.requests[0]["messages"]
    assert "budget" in first[1]["content"].lower() and "Assumptions" in first[1]["content"]   # framework reached the MD


def test_the_round_limit_stops_the_loop_and_reports_what_is_open(tmp_path):
    bad = reply({"accept": False, "objections": [{"where": "x", "issue": "still wrong", "fix": "fix", "blocking": True}]})
    client = MockClient([reply({"brief": "b", "assumptions": [], "ask_user": []}), bad, bad])
    out = M.run("budget", lambda p: workbook(tmp_path / "b.xlsx", True), client, "m", "excel", project=tmp_path, rounds=2)
    assert not out["accepted"] and out["rounds"] == 2 and out["open"][0]["issue"] == "still wrong"


def test_no_model_means_the_gates_alone(tmp_path):
    out = M.run("budget", lambda p: workbook(tmp_path / "c.xlsx", True), None, "", "excel", project=tmp_path)
    assert out["accepted"] and out["rounds"] == 1 and out["history"][0]["status"] == "not_run"


def test_switch_off(monkeypatch):
    monkeypatch.setenv("MH_MD_SUPERVISE", "0")
    assert M.plan(object(), "m", "a memo")["status"] == "not_run"


def test_with_brief_leaves_the_request_alone_when_there_is_none():
    assert M.with_brief("x", {"status": "not_run"}) == "x"


def test_ask_md_brief_returns_the_build_brief_for_a_word_request(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_md_plan", lambda req, off, kind=None: {"status": "ok", "brief": f"1. Open with the ask for {req}", "ask_user": []})
    monkeypatch.setattr("engines.sheets.scanned._review_client", lambda: object())
    ans, err = O.ask_md("Brief for: a memo to the board on the warehouse", "word")
    assert not err and "Open with the ask for a memo to the board" in ans
