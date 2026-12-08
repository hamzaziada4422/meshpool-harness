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


def test_the_router_loads_the_right_skills_and_the_md_sees_them(tmp_path, monkeypatch):
    from engines.review import doc_kinds as K
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    dcf = K.skills_for("build a DCF valuation of Acme", "model")
    assert {"finance-dcf-valuation", "excel-model", "anthropic-xlsx"} <= set(dcf) and "dcf-community-quick" not in dcf
    assert "anthropic-docx" in K.skills_for("a memo to the board", "memo")
    assert "finance-trading-comps" in K.skills_for("comps for the peer set", "comps")
    client = MockClient([reply({"brief": "1. do it", "assumptions": [], "ask_user": []})])
    res = M.plan(client, "m", "build a DCF valuation of Acme", "excel")
    assert "finance-dcf-valuation" in res["skills"] and "use_skill" in M.with_brief("x", res)
    assert "Meshpool overrides" in client.requests[0]["messages"][1]["content"]       # the MD read the reconciled skill text


def test_bundled_skills_keep_their_licences_and_defer_to_the_engines():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "defaults" / "skills"
    for n in ("docx", "xlsx", "pptx", "pdf"):
        d = root / f"anthropic-{n}"
        assert (d / "LICENSE.txt").exists() and (d / "NOTICE.md").exists()
        assert "Meshpool overrides" in (d / "SKILL.md").read_text(encoding="utf-8")
    assert not (root / "anthropic-xlsx" / "scripts" / "recalc.py").exists()          # it started its own LibreOffice
    assert "start" not in (root / "anthropic-pptx" / "scripts" / "office" / "soffice.py").read_text().lower().split("def run_soffice")[1][:200]
    dcf = (root / "dcf-community-quick" / "SKILL.md").read_text(encoding="utf-8")
    assert "disable-model-invocation: true" in dcf and (root / "dcf-community-quick" / "LICENSE").exists()
    assert "dense reading documents" in (root / "anthropic-pptx" / "SKILL.md").read_text(encoding="utf-8")


def test_the_brief_goes_to_the_engine_process_not_into_the_jobs_own_request(monkeypatch):
    """Reuse and rebuild limits compare the job's request: the MD's brief must not change it (test_office_jobs_land)."""
    from engines.sheets import scanned as SN
    from meshpool_harness.agent import office_jobs as OJ
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setattr(SN, "_review_client", lambda: object())
    monkeypatch.setattr(M, "plan", lambda *a, **k: {"status": "ok", "brief": "1. Tabs", "ask_user": [], "skills": []})
    j = {"engine": "sheets", "request": "a budget", "cmd": ["py", "-m", "x", "run", "a budget", "--engine", "sheets"], "root": None}
    OJ._with_md_brief(j)
    assert j["request"] == "a budget" and "MD BUILD BRIEF" in j["cmd"][4]
    monkeypatch.setenv("MH_MD_SUPERVISE", "0")
    j2 = {"engine": "sheets", "request": "b", "cmd": ["py", "run", "b"], "root": None}
    OJ._with_md_brief(j2)
    assert j2["cmd"][2] == "b"
