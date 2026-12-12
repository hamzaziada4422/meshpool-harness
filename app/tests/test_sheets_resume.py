"""Sheets engine: the recipe pipeline is resumable, and the open sheets / DCF failure modes of 0.0.32 (X6-X14) are fixed.
No model and no network: builds, reviews and the SEC are stubs."""
import json
import os
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from openpyxl import Workbook

from engines.sheets import engine as E
from engines.sheets import pipeline as PL
from meshpool_harness import checkpoint as CP

TASK = "Build a capital allocation model for Acme: can it fund the buyback?"


def _ws(tmp_path):
    return E.SheetsWorkspace(str(tmp_path), str(tmp_path / ".run"))


def _xlsx(path: Path, mark: str = "") -> None:
    wb = Workbook()
    wb.active.title = "Cover"
    wb.active["A1"] = mark
    wb.save(path)


class _Builds:
    """PL.build stand-in: writes a workbook, records what each round was asked."""

    def __init__(self, ws):
        self.ws, self.calls = ws, []

    def __call__(self, task, ws, client, model, task_id="sheets", recipe=None, pin=None, files=None):
        self.calls.append({"task": task, "recipe": recipe, "pin": dict(pin or {})})
        p = Path(ws.root) / "Acme_capital_allocation_model.xlsx"
        _xlsx(p, f"build {len(self.calls)}")
        return {"path": str(p), "inputs": {}, "missing": [], "notes": [f"note {len(self.calls)}"],
                "company": "Acme" if len(self.calls) == 1 else "Other Co", "recipe": recipe}


class _Review:
    """WorkbookReview stand-in: never signs off, scores each round higher; `die_at` ends the process mid-review."""

    def __init__(self, ws, die_at=None):
        self.ws, self.die_at, self.rounds, self.ran, self.models, self.stopped = ws, die_at, [], [], ["m"], ""

    def run_round(self, path, report, final=False):
        import shutil
        k = len(self.rounds) + 1
        if k == self.die_at:
            raise KeyboardInterrupt("the computer stopped the engine")      # not an Exception: nothing catches it
        box = Path(self.ws.run_dir) / "review" / f"round{k}"
        box.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, box / Path(path).name)
        rnd = {"round": k, "signed_off": False, "score": (0, 0, float(k)), "copy": str(box / Path(path).name),
               "sha256": E._sha(path), "reviews": [], "workbook": Path(path).name,
               "issues": [{"severity": "major", "persona": "md", "where": "Inputs!B3",
                           "issue": "The LBO-style leverage case and uses of cash are thin", "fix": "anchor it"}]}
        self.rounds.append(rnd)
        self.ran.append((k, E._sha(path)))
        return rnd

    def restore(self, rnd):
        self.rounds.append(rnd)
        return rnd

    def best(self):
        return max(self.rounds, key=lambda r: tuple(r["score"])) if self.rounds else None

    def report(self, delivered):
        return f"review report, delivered round {delivered}"


@pytest.fixture(autouse=True)
def engine_job(monkeypatch):
    monkeypatch.setenv("MH_ENGINE_JOB", "1")             # the journal is kept in an engine job (office_jobs) only


@pytest.fixture
def quiet(monkeypatch):
    monkeypatch.setattr(E, "finish_check", lambda answer, artifacts, ws, report=None: None)
    from engines.review import memory
    monkeypatch.setattr(memory, "learn", lambda *a, **k: None)
    monkeypatch.setenv("MH_REVIEW_ROUNDS", "3")


def test_a_pipeline_killed_in_review_round_2_resumes_there_with_the_job_pinned(tmp_path, monkeypatch, quiet):
    """Round 1 built and reviewed, round 2 built, then the engine is killed in round 2's review. The resume reviews the
    kept round-2 workbook (restored from its copy, not the half-written file) and builds round 3 only; no round is
    built twice. Every round builds the same recipe and company, whatever the reviewers' notes say (X11)."""
    monkeypatch.delenv("MH_RESUME", raising=False)
    ws = _ws(tmp_path)
    builds = _Builds(ws)
    monkeypatch.setattr(PL, "build", builds)
    with pytest.raises(KeyboardInterrupt):
        E._pipeline(TASK, ws, None, "m", "t", _Review(ws, die_at=2), cp=E._checkpoint(str(tmp_path), TASK))
    assert len(builds.calls) == 2
    kept = CP.Checkpoint(tmp_path, read=True).steps()
    assert {"pin", "spec:1", "xlsx:1", "review:1", "spec:2", "xlsx:2"} <= set(kept) and "review:2" not in kept
    book = tmp_path / "Acme_capital_allocation_model.xlsx"
    round2 = E._sha(book)
    book.write_bytes(b"half written by the killed round")

    monkeypatch.setenv("MH_RESUME", "1")
    rv = _Review(ws)
    out = E._pipeline(TASK, ws, None, "m", "t", rv, cp=E._checkpoint(str(tmp_path), TASK))
    assert len(builds.calls) == 3, "round 3 only: rounds 1 and 2 were kept"
    assert rv.ran[0] == (2, round2), "round 2 is reviewed from its kept copy"
    assert [r["round"] for r in rv.rounds] == [1, 2, 3]
    assert out["ok"] and out["artifacts"] == [str(book)] and "Built Acme_capital_allocation_model.xlsx: note 1" in out["answer"]
    assert all(c["recipe"] == "capital_allocation" for c in builds.calls)
    assert builds.calls[1]["pin"]["company"] == "Acme" and builds.calls[2]["pin"]["company"] == "Acme"
    assert "LBO" in builds.calls[2]["task"]          # the reviewers' words reached the rebuild, the recipe did not move


def test_a_resume_after_the_last_round_delivers_without_building_or_reviewing(tmp_path, monkeypatch, quiet):
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.setenv("MH_REVIEW_ROUNDS", "2")
    ws = _ws(tmp_path)
    builds = _Builds(ws)
    monkeypatch.setattr(PL, "build", builds)
    E._pipeline(TASK, ws, None, "m", "t", _Review(ws), cp=E._checkpoint(str(tmp_path), TASK))
    assert len(builds.calls) == 2
    monkeypatch.setenv("MH_RESUME", "1")
    rv = _Review(ws)
    out = E._pipeline(TASK, ws, None, "m", "t", rv, cp=E._checkpoint(str(tmp_path), TASK))
    assert len(builds.calls) == 2 and rv.ran == [] and out["ok"]
    assert "delivered round 2" in out["answer"]


def test_a_direct_run_keeps_no_journal(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_ENGINE_JOB", raising=False)
    monkeypatch.delenv("MH_LOOP_CHECKPOINT", raising=False)
    assert E._checkpoint(str(tmp_path), TASK) is None


def test_another_request_in_the_same_folder_starts_fresh(tmp_path, monkeypatch, quiet):
    monkeypatch.setenv("MH_RESUME", "1")
    ws = _ws(tmp_path)
    builds = _Builds(ws)
    monkeypatch.setattr(PL, "build", builds)
    E._pipeline(TASK, ws, None, "m", "t", None, cp=E._checkpoint(str(tmp_path), TASK))
    E._pipeline(TASK, ws, None, "m", "t", None, cp=E._checkpoint(str(tmp_path), TASK + " with a special dividend"))
    assert len(builds.calls) == 2


def test_the_dossier_is_researched_once_across_a_resume(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(E, "dossier_brief", lambda *a, **k: calls.append(1) or "\n\nResearch dossier: F1 found")
    seen = []
    monkeypatch.setattr(E, "_pipeline", lambda task, *a, **k: seen.append(task) or {"ok": True, "answer": "a",
                                                                                    "artifacts": []})
    for resume in ("", "1"):
        monkeypatch.setenv("MH_RESUME", resume)
        E._solve(TASK, str(tmp_path), _ws(tmp_path), None, "m", "t", {}, 10, None, None, False, None, None)
    assert calls == [1] and all("F1 found" in t for t in seen) and seen[0] == seen[1]


# ------------------------------------------------------------------------------------------------ X10, recipe failure
def test_a_failing_recipe_is_an_incident_and_the_agent_is_told_why(tmp_path, monkeypatch):
    from meshpool_harness import incidents
    rec = []
    monkeypatch.setattr(incidents, "record", lambda *a, **k: rec.append((a, k)))
    monkeypatch.setattr(E, "dossier_brief", lambda *a, **k: "")

    def boom(*a, **k):
        raise RuntimeError("the model left these inputs out: buyback")
    monkeypatch.setattr(PL, "build", boom)
    got = {}

    def loop(task, **kw):
        got["task"] = task
        return SimpleNamespace(ok=True, answer="built by the agent", artifacts=[], evidence=[], turns=3, reason=None,
                               usage={})
    monkeypatch.setattr(E, "run", loop)
    monkeypatch.delenv("MH_RESUME", raising=False)
    out = E._solve(TASK, str(tmp_path), _ws(tmp_path), None, "m", "t", {}, 10, None, None, False, None, None)
    assert rec and rec[0][0][:3] == ("sheets", "recipe_failed", "capital_allocation")
    assert "capital_allocation recipe" in got["task"] and "buyback" in got["task"]
    assert "could not build it" in out["answer"]
    assert CP.Checkpoint(tmp_path, read=True).get("recipe_failed")["recipe"] == "capital_allocation"
    monkeypatch.setenv("MH_RESUME", "1")                 # a resume goes straight to the agent with the same reason
    monkeypatch.setattr(PL, "build", lambda *a, **k: pytest.fail("the recipe is not tried again on a resume"))
    E._solve(TASK, str(tmp_path), _ws(tmp_path), None, "m", "t", {}, 10, None, None, False, None, None)
    assert "buyback" in got["task"]


# ------------------------------------------------------------------------------------------------ X11, pinned recipe
class _Client:
    def __init__(self, reply):
        self.reply = reply

    def chat(self, **kw):
        return {"choices": [{"message": {"content": self.reply}}]}


def test_a_revision_keeps_the_recipe_and_the_company(tmp_path, monkeypatch):
    from engines.review import memory
    monkeypatch.setattr(memory, "load", lambda *a, **k: "")
    vals = {"revenue_base": 1000, "rev_growth": 0.05, "ocf_margin": 0.2, "capex_base": 50, "capex_growth": 0.03,
            "cash": 300, "min_cash": 100, "shares": 100, "share_price": 20, "dps": 0.5, "dps_growth": 0.02,
            "special_dps": 0, "buyback": 40, "cash_yield": 0.04, "down_growth": -0.02, "down_margin_cut": 0.02,
            "capex_overrun": 0.15}
    reply = json.dumps({"company": "Globex", "first_year": 2027, "years": 5,
                        "inputs": {k: {"value": v, "low": v, "high": v, "source": "assumption", "rationale": "r"}
                                   for k, v in vals.items()}})
    revised = TASK + "\n\nThe partner and MD reviewed it: the LBO case and the three-statement links are thin."
    assert PL.applies(revised) == "capital_allocation"          # the request's own words...
    assert PL.applies("an LBO model for Globex") == "lbo"        # ...but a note like this alone would move it
    ws = SimpleNamespace(root=str(tmp_path))
    res = PL.build("an LBO model for Globex", ws, _Client(reply), "m", "t", recipe="capital_allocation",
                   pin={"company": "Acme"})
    assert res["recipe"] == "capital_allocation" and res["company"] == "Acme"
    assert Path(res["path"]).name == "Acme_capital_allocation_model.xlsx"


# ------------------------------------------------------------------------------------------------ X12, SEC cache
def test_the_sec_filings_are_fetched_once_and_shared(tmp_path, monkeypatch):
    from engines.sheets import sec_financials as SF
    from engines.sheets import spreading as S
    import test_sheets_statements as TSS
    facts = TSS.AAPL.read_bytes()
    gets = []

    def fake_get(url, ua, timeout=30.0):
        gets.append(url)
        if url == S.TICKERS:
            return json.dumps({"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}).encode()
        return facts
    monkeypatch.setattr(S, "_get", fake_get)
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    job, shared = tmp_path / "job" / ".sec", tmp_path / "chat" / "sec"
    for _ in range(3):                                        # round 1, a revision round, a resumed build
        sp, q = SF.sec_spread("Apple Inc.", "", cache_dir=[str(job), str(shared)])
        assert sp is not None and not q
    assert len(gets) == 2 and (job / "CIK0000320193.json").is_file()
    shared.mkdir(parents=True)                                # a DCF in the same chat already downloaded them
    (job / "CIK0000320193.json").replace(shared / "CIK0000320193.json")
    SF.sec_spread("Apple", "AAPL", cache_dir=[str(tmp_path / "job2"), str(shared), str(job)])
    assert len(gets) == 2


def test_the_pipeline_caches_sec_data_in_the_job_folder(tmp_path, monkeypatch):
    from engines.sheets import recipe_threestatement as R
    seen = {}

    def fake(company, ticker, out, years=5, cache_dir=None, dcf=None):
        seen["cache"] = cache_dir
        _xlsx(Path(out))
        return {"path": out, "notes": [], "checks_ok": True}
    monkeypatch.setattr(R, "build", fake)
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(tmp_path / "chat"))
    PL.build("Build a three-statement model for Apple (AAPL)", SimpleNamespace(root=str(tmp_path)),
             _Client(json.dumps({"company": "Apple", "ticker": "AAPL"})), "m", "t")
    assert seen["cache"] == [str(tmp_path / ".sec"), str(tmp_path / "chat" / "sec")]


# ------------------------------------------------------------------------------------------------ X9, attached statements
def _statements(tmp_path, currency="EUR") -> Path:
    years = {}
    for y, g in ((2023, 1.0), (2024, 1.08)):
        rev = 1000 * g
        years[str(y)] = {
            "revenue": rev, "cogs": 600 * g, "gross_profit": 400 * g, "sga": 200 * g, "operating_income": 150 * g,
            "interest_expense": 10, "pretax_income": 140 * g, "income_tax": 30 * g, "net_income": 110 * g,
            "shares": 50, "da": 40 * g, "capex": 55 * g, "cfo": 160 * g, "cfi": -55 * g, "cff": -60, "dividends": 30,
            "net_change_cash": 45 * g, "cash_begin": 200, "cash_end": 200 + 45 * g,
            "cash": 200 + 45 * g, "receivables": 120 * g, "inventory": 90 * g, "total_current_assets": 470 * g,
            "ppe": 500 * g, "total_assets": 1100 * g, "payables": 80 * g, "short_debt": 20,
            "total_current_liabilities": 180 * g, "long_debt": 200, "total_liabilities": 500 * g,
            "total_equity": 600 * g, "total_liab_equity": 1100 * g}
    f = tmp_path / "Nordic_Widgets_annual_report_2024.json"
    f.write_text(json.dumps({"currency": currency, "unit": "m", "years": years,
                             "source": "Nordic Widgets AB annual report 2024 (IFRS), pages 60-66"}))
    return f


def test_a_three_statement_model_is_built_from_the_attached_statements(tmp_path, monkeypatch):
    from engines.sheets import qa
    from engines.sheets import sec_financials as SF
    from openpyxl import load_workbook
    monkeypatch.setattr(SF, "sec_spread", lambda *a, **k: pytest.fail("attached statements: the SEC is not asked"))
    monkeypatch.setattr(qa, "recalc", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no LibreOffice in this test")))
    f = _statements(tmp_path)
    ws = SimpleNamespace(root=str(tmp_path))
    res = PL.build("Build a three-statement model for Nordic Widgets from the attached annual report", ws,
                   _Client(json.dumps({"company": "Nordic Widgets", "ticker": ""})), "m", "t", files=[str(f)])
    assert res["company"] == "Nordic Widgets" and Path(res["path"]).is_file()
    assert any("attached file" in n for n in res["notes"]) and any("EUR millions" in n for n in res["notes"])
    wb = load_workbook(res["path"])
    hist = "\n".join(str(c.value) for row in wb["Historicals"].iter_rows() for c in row if c.value is not None)
    assert "read from Nordic_Widgets_annual_report_2024.json" in hist and "SEC" not in hist.split("Gaps")[0]
    assert "Model" in wb.sheetnames and "Checks" in wb.sheetnames


def test_an_unreadable_attachment_says_why_and_falls_back_to_the_sec(tmp_path, monkeypatch):
    from engines.sheets import recipe_threestatement as R
    bad = tmp_path / "statements.json"
    bad.write_text(json.dumps({"years": {}}))
    monkeypatch.setattr(R, "build", lambda company, ticker, out, years=5, cache_dir=None, dcf=None: (
        _xlsx(Path(out)), {"path": out, "notes": [], "checks_ok": True})[1])
    res = PL.build("Build a three-statement model for Apple (AAPL)", SimpleNamespace(root=str(tmp_path)),
                   _Client(json.dumps({"company": "Apple", "ticker": "AAPL"})), "m", "t", files=[str(bad)])
    assert "could not be read as statements" in res["notes"][0] and "statements.json" in res["notes"][0]


# ------------------------------------------------------------------------------------------------ X7, LibreOffice crash
def test_a_libreoffice_crash_after_its_retry_is_a_warning_not_a_block(tmp_path, monkeypatch):
    from engines.forge import validate_xlsx
    from engines.sheets import qa
    from engines.valuation import dcf_md
    from meshpool_harness.lo_run import RunFailed
    p = tmp_path / "model.xlsx"
    wb = Workbook()
    wb.active.title = "Cover"
    wb.create_sheet("Model")["B2"] = "=1+1"
    wb.save(p)

    def crash(path):
        raise RunFailed(subprocess.CompletedProcess(["soffice"], -11, "", "Fatal exception: Signal 11"), "soffice")
    monkeypatch.setattr(qa, "recalc_values", crash)
    monkeypatch.setattr(validate_xlsx, "validate", lambda p, **k: {"rules": {}, "failures": []})
    monkeypatch.setattr(qa, "missing_sources", lambda p: [])
    monkeypatch.setattr(qa, "model_gaps", lambda p: [])
    monkeypatch.setattr(dcf_md, "grade", lambda p: {"items": []})
    monkeypatch.setenv("MH_SHEETS_JOB", "build")
    assert any(i["check"] == "recalc_failed" for i in qa.check(str(p))["issues"])     # the office gate's "unchecked"
    ws, rep = _ws(tmp_path), {}
    assert E.finish_check("", [str(p)], ws, report=rep) is None
    assert any(w.startswith(E.UNRECALC) for w in rep["warnings"])
    assert "Values not recalculated or checked" in E._passed_sentence(ws)
    flat = tmp_path / "table.xlsx"                          # a plain table goes through the same rule
    wb = Workbook()
    wb.active.title = "Data"
    wb.active.append(["Year", "Sales", "Growth"])
    wb.active.append([2024, 100, None])
    wb.active.append([2025, 110, "=B3/B2-1"])
    wb.save(flat)
    monkeypatch.setenv("MH_SHEETS_JOB", "table")
    ws2, rep2 = _ws(tmp_path), {}
    assert E.finish_check("", [str(flat)], ws2, report=rep2) is None
    assert ws2.recalc_note.startswith(E.UNRECALC)


# ------------------------------------------------------------------------------------------------ X8, big models
def test_a_model_too_big_to_calculate_is_said_not_skipped(tmp_path, monkeypatch):
    from meshpool_harness import xl_values as XV
    p = tmp_path / "big.xlsx"
    wb = Workbook()
    for i in range(1, 8):
        wb.active[f"A{i}"] = f"={i}+1"
    wb.save(p)
    monkeypatch.setattr(XV, "MAX_FORMULAS", 5)
    monkeypatch.setattr(XV, "_TOO_MANY", {})
    note = XV.pending_note(p)
    assert "did not calculate or check" in note and "more than 5 formulas" in note
    assert XV.missing_after_fill(p) and "more than 5 formulas" in XV.blank_reason(p)
    monkeypatch.setattr(XV, "MAX_FORMULAS", 5000)
    monkeypatch.setattr(XV, "_TOO_MANY", {})                 # the cap is remembered per version of the file
    monkeypatch.setattr(XV, "MAX_BYTES", 100)
    assert "did not calculate or check" in XV.pending_note(p) and "MB" in XV.pending_note(p)
    assert XV.missing_after_fill(p) and "MB" in XV.skipped_reason(p)
    monkeypatch.setattr(XV, "MAX_BYTES", 25 * 1024 * 1024)
    assert XV.skipped_reason(p) == ""


# ------------------------------------------------------------------------------------------------ X6, one rebuild cap on disk
def _res(tmp_path):
    return {"path": str(tmp_path / "Apple_DCF.xlsx"), "gate": {"passed": False, "status": "blocked", "review": [],
            "block": [{"code": "review", "message": "Revenue has no volume driver."}]},
            "assumptions": {}, "note": "", "market": {"text": ""}}


def test_the_rebuild_cap_is_one_number_kept_on_disk_across_a_restart(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("MH_CHAT_ID", "chat-cap")
    monkeypatch.setenv("MH_DCF_REBUILDS", "3")
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    O._dcf_summary(_res(tmp_path), Path("x"), "", None)
    O._dcf_summary(_res(tmp_path), Path("x"), "", None)
    store = tmp_path / "runs" / "sessions" / "chat-cap" / "office-jobs" / "dcf_builds.json"
    assert store.is_file()
    monkeypatch.setattr(O, "_DCF_BUILDS", {})                  # a restarted server: nothing in memory
    assert "do not call dcf_from_scanned again" in O._dcf_summary(_res(tmp_path), Path("x"), "", None)[0]


def test_the_md_review_counts_against_the_same_cap(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_DCF_MD_REVIEW", "1")   # off by default since 0.0.33; this test drives it
    from engines.review import engagement, memory, personas
    from engines.sheets import review_digest, scanned
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("MH_CHAT_ID", "chat-md")
    monkeypatch.setenv("MH_DCF_REBUILDS", "3")
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(scanned, "_review_client", lambda: object())
    monkeypatch.setattr(scanned, "cover_not_ready", lambda *a, **k: None)
    monkeypatch.setattr(review_digest, "digest", lambda *a, **k: "digest")
    monkeypatch.setattr(memory, "learn", lambda *a, **k: None)
    monkeypatch.setattr(engagement, "note", lambda *a, **k: None)
    monkeypatch.setattr(personas, "review", lambda *a, **k: {
        "status": "ok", "overall": 5, "headline": "thin",
        "issues": [{"severity": "blocking", "issue": "Revenue grows at one rate", "fix": "volume and price"}]})
    path = str(tmp_path / "Apple_DCF.xlsx")
    O._dcf_build_count(path)
    assert "at most 2 more times" in O._dcf_md_pass(path)
    O._dcf_build_count(path)
    O._dcf_build_count(path)
    out = O._dcf_md_pass(path)
    assert "do not call dcf_from_scanned again" in out and "at most" not in out


# ------------------------------------------------------------------------------------------------ X13, scaffold time
def test_the_three_statement_scaffold_answers_within_its_wait(tmp_path, monkeypatch):
    from engines.sheets import recipe_threestatement as R
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.delenv("MH_DCF_SCAFFOLD", raising=False)
    monkeypatch.setattr(O, "WAIT", 0.3)
    done, builds = threading.Event(), []

    def slow(company, ticker, out, years=5, cache_dir=None, dcf=None):
        builds.append(company)
        time.sleep(1.0)
        _xlsx(Path(out))
        done.set()
        return {"path": out, "notes": ["n"], "checks_ok": True}
    monkeypatch.setattr(R, "build", slow)
    ask = "Build a three-statement model for Apple (AAPL)"
    t0 = time.time()
    first = O._three_statement_scaffold(ask, None)
    assert time.time() - t0 < 0.9 and "Still building the three-statement model for Apple" in first[0]
    assert "make_spreadsheet again" in first[0] and first[1] is False
    assert done.wait(5)
    again = O._three_statement_scaffold(ask, None)
    assert again[0].startswith("Built ") and builds == ["Apple"]


# ------------------------------------------------------------------------------------------------ X14, retry knobs
def test_the_safe_retry_turns_research_off_for_its_own_build_only(monkeypatch):
    from engines.valuation import analyst, knobs, partner, review
    from meshpool_harness.agent import office_mcp_server as O
    for k in knobs.SAFE:
        monkeypatch.delenv(k, raising=False)
    assert not hasattr(O, "_SAFE_RETRY")
    inside, other, go, seen = threading.Event(), threading.Event(), threading.Event(), {}

    def retry():
        with knobs.off(*O._SAFE_KNOBS):
            seen["retry"] = (knobs.on("MH_VALUATION_LIVE"), partner.enabled(), analyst.enabled(), review.enabled(),
                             knobs.overridden())
            inside.set()
            other.wait(5)
        seen["after"] = knobs.on("MH_VALUATION_LIVE")

    def another_chat():
        inside.wait(5)
        seen["other"] = (knobs.on("MH_VALUATION_LIVE"), partner.enabled(), knobs.overridden())
        seen["env"] = {k: os.environ.get(k) for k in knobs.SAFE}
        other.set()
    ts = [threading.Thread(target=retry), threading.Thread(target=another_chat)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(10)
    go.set()
    assert seen["retry"] == (False, False, False, False, True)
    assert seen["other"] == (True, True, False) and seen["after"] is True
    assert all(v is None for v in seen["env"].values())
    monkeypatch.setenv("MH_VALUATION_LIVE", "0")
    assert knobs.on("MH_VALUATION_LIVE") is False
