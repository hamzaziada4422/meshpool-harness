"""A "make me an X DCF and investment memorandum" turn ends with the files: the not-ready reply sends the model on to
the memo, one background build per company with a hard limit, one instruction when no filing is found, and a job
another process holds is waited for instead of answered "wait" at once. Stubs only: no build, no model, no network."""
from __future__ import annotations

import threading
import time
from pathlib import Path

import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def chat(tmp_path, monkeypatch):
    area = tmp_path / "jobs"
    area.mkdir()
    monkeypatch.setattr(O.OJ, "scratch_root", lambda *a: area)
    monkeypatch.setattr(O, "_DCF_BUILDS", {})
    monkeypatch.setattr(O, "_DCF_ASKED", {})
    monkeypatch.setattr(O, "_DCF_COMPANY", {})
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    return tmp_path


def _res(path, company="Juhayna Food Industries"):
    return {"path": str(path), "gate": {"passed": False, "status": "blocked", "review": [],
                                        "block": [{"code": "review", "message": "Revenue has no volume driver."}]},
            "assumptions": {}, "note": "", "market": {"text": ""}, "_company": company}


# ------------------------------------------------------------------------------------------- 1. the not-ready reply
def test_with_a_memo_asked_the_not_ready_workbook_is_delivered_as_it_stands(chat, monkeypatch):
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    monkeypatch.setattr(O._CALL, "asked", "make me a Juhayna DCF and investment memorandum", raising=False)
    out = O._dcf_summary(_res(chat / "Juhayna_DCF.xlsx"), Path("x"), "", None)[0]
    assert "NOT READY TO SEND" in out and O.AS_IS in out and "First fix what you can" not in out


def test_the_build_count_is_kept_per_company_whatever_the_filename(chat, monkeypatch):
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    monkeypatch.setenv("MH_DCF_REBUILDS", "2")
    O._dcf_summary(_res(chat / "Juhayna_DCF.xlsx", "Juhayna Food Industries S.A.E."), Path("x"), "", None)
    out = O._dcf_summary(_res(chat / "juhayna valuation.xlsx", "juhayna food"), Path("x"), "", None)[0]
    assert "build 2 of this workbook" in out and O.AS_IS in out
    third = chat / "JUFO model.xlsx"
    third.write_bytes(b"x")
    assert O._dcf_refusal(third, "Juhayna Food").startswith("Not rebuilt")


def test_the_md_pass_with_a_memo_asked_goes_on_to_the_memo(chat, monkeypatch):
    monkeypatch.setenv("MH_DCF_MD_REVIEW", "1")   # off by default since 0.0.33; this test drives it
    from engines.review import engagement, memory, personas
    from engines.sheets import review_digest, scanned
    monkeypatch.delenv("MH_NO_INTERNET", raising=False)
    monkeypatch.setattr(scanned, "_review_client", lambda: object())
    monkeypatch.setattr(scanned, "cover_not_ready", lambda *a, **k: None)
    monkeypatch.setattr(review_digest, "digest", lambda *a, **k: "digest")
    monkeypatch.setattr(memory, "learn", lambda *a, **k: None)
    monkeypatch.setattr(engagement, "note", lambda *a, **k: None)
    monkeypatch.setattr(personas, "review", lambda *a, **k: {
        "status": "ok", "overall": 5, "verdict": "revise", "headline": "thin",
        "issues": [{"severity": "blocking", "issue": "Revenue grows at one rate", "fix": "volume and price"}]})
    monkeypatch.setattr(O._CALL, "asked", "DCF and an investment memo for Juhayna", raising=False)
    out = O._dcf_md_pass(str(chat / "Juhayna_DCF.xlsx"))
    assert O.AS_IS in out and "Fix these now" not in out and "at most" not in out


# -------------------------------------------------------------------------------------- 2. one build per company
def test_a_recall_with_changed_arguments_waits_on_the_build_already_running(chat, monkeypatch):
    monkeypatch.setattr(O, "WAIT", 0.05)
    monkeypatch.setattr(O, "_SLOW", {})
    go, calls = threading.Event(), []

    def build(path, **kw):
        calls.append(kw)
        go.wait(10)
        return "built", False
    try:
        a = O._slow("dcf_from_scanned", build, "", company="Acme Holdings", answers={"x": 1})
        b = O._slow("dcf_from_scanned", build, "", company="ACME holdings plc", answers={"x": 2})
        assert a[0].startswith(O.STILL_READING) and b[0].startswith(O.STILL_READING)
        assert "first call's arguments" in b[0]
        time.sleep(0.1)
        assert len(calls) == 1                         # never a second build next to the first
        monkeypatch.setattr(O, "SLOW_POLLS", 2)
        c = O._slow("dcf_from_scanned", build, "", company="Acme Holdings")
        assert c[0].startswith("Stop polling") and "nothing has been saved" in c[0]
    finally:
        go.set()
    time.sleep(0.1)
    assert O._slow("dcf_from_scanned", build, "", company="Acme Holdings") == ("built", False)


def test_past_the_hard_limit_the_last_saved_workbook_is_returned(chat, monkeypatch):
    monkeypatch.setattr(O, "WAIT", 0.05)
    monkeypatch.setattr(O, "_SLOW", {})
    monkeypatch.setenv("MH_SLOW_MAX_S", "1")
    saved = chat / "Beta_DCF.xlsx"
    saved.write_bytes(b"x")
    monkeypatch.setitem(O._ENGINE_OUT, (str(chat), "beta co"), str(saved))
    go = threading.Event()
    try:
        O._slow("dcf_from_scanned", lambda path, **kw: go.wait(10) and ("built", False), "", company="Beta Co")
        time.sleep(1.1)
        out = O._slow("dcf_from_scanned", lambda path, **kw: ("other", False), "", company="Beta Co")[0]
        assert out.startswith("Stop polling") and str(saved) in out and "limit" in out
    finally:
        go.set()


# ----------------------------------------------------------------------------------------- 3. no filing found
def test_no_filing_found_is_one_instruction(chat, monkeypatch):
    monkeypatch.setattr(O, "_pack_handoff", lambda *a: {})
    out = O._no_filing("Edita Food", "EFID.CA", "Egypt", "Could not find Edita Food's financial statements.")
    assert "research_pack" in out and f"at most {O.RESEARCH_CAP}" in out and "attach" in out
    assert out.count("call dcf_from_scanned") == 1
    folder = chat / ".meshpool" / "research" / "EFID.CA"
    folder.mkdir(parents=True)
    out2 = O._no_filing("Edita Food", "EFID.CA", "Egypt", "Could not find Edita Food's financial statements.")
    assert out2.count("Build now") == 1 and "attach" not in out2


def test_the_held_research_step_and_the_strikes_survive_a_server_restart(chat, monkeypatch):
    assert O._seen_once("pack_held", set(), ("p", "edita")) is False
    assert O._seen_once("pack_held", set(), ("p", "edita")) is True      # a new process: read from the job area
    monkeypatch.setattr(O, "_STRIKES", {})
    O._strike("Edita", "EFID.CA")
    monkeypatch.setattr(O, "_STRIKES", {})                              # restarted
    assert O._strike("Edita", "EFID.CA") == 2


# ------------------------------------------------------------------------------- 4. a job another process holds
def test_a_job_held_by_another_process_is_waited_for_before_the_reply(chat, monkeypatch):
    seen = []

    def disk_job(scope, jid=None, **kw):
        seen.append(time.time())
        if len(seen) < 2:
            return "running", {"id": jid, "started": time.time() - 60}
        return "finished", {"id": jid, "delivered": ["Edita_DCF.xlsx"]}
    monkeypatch.setattr(O.OJ, "disk_job", disk_job)
    monkeypatch.setattr(O.OJ, "_rec_alive", lambda rec, who: True)
    monkeypatch.setattr(O, "WAIT", 5.0)
    out, err = O.office_job_status("job-zz")
    assert "finished" in out and "Edita_DCF.xlsx" in out and not err and len(seen) >= 2


def test_a_job_still_held_after_the_wait_says_how_long_it_waited(chat, monkeypatch):
    monkeypatch.setattr(O.OJ, "disk_job", lambda scope, jid=None, **kw: ("running", {"id": jid, "started": time.time()}))
    monkeypatch.setattr(O.OJ, "_rec_alive", lambda rec, who: True)
    monkeypatch.setattr(O, "WAIT", 0.3)
    t0 = time.time()
    out, _ = O.office_job_status("job-yy")
    assert time.time() - t0 >= 0.25 and "still being built by another office process" in out and "waited" in out


# ------------------------------------------------------------------- 5. one call answers within its wait, whatever
def _cpu_build(seconds):
    """A stub build that keeps the interpreter busy (pure Python, no sleep) the way the real build does."""
    def build(path, **kw):
        end, n = time.time() + seconds, 0
        while time.time() < end:
            n += sum(i * i for i in range(2000))
        return "Saved the DCF workbook: stub.xlsx", False
    return build


def test_a_dcf_call_answers_within_its_wait_even_when_the_server_wait_is_long(chat, monkeypatch):
    # Meshpool Work starts the server with OFFICE_WAIT_S=280: the live run's calls came back after 150-200 s.
    monkeypatch.setattr(O, "WAIT", 280.0)
    monkeypatch.setenv("MH_SLOW_WAIT_S", "1.5")
    monkeypatch.setattr(O, "SLOW_SLICE", 0.5)
    monkeypatch.setattr(O, "_SLOW", {})
    monkeypatch.setattr(O, "_dcf_from_scanned_now", _cpu_build(6.0))
    stages = []
    from meshpool_harness import checks
    monkeypatch.setattr(checks, "stage", lambda text: stages.append(text) or True)
    t0 = time.time()
    out = O.tools()["dcf_from_scanned"].fn(company="Autodesk", ticker="ADSK", country="United States")
    took = time.time() - t0
    text = out[0] if isinstance(out, tuple) else str(out)
    assert O.STILL_READING in text and took < 1.5 + 3.0, took
    assert stages and all(s.startswith("DCF: ") for s in stages)      # the chat's working line moved meanwhile
    deadline = time.time() + 30
    while time.time() < deadline:
        out = O.tools()["dcf_from_scanned"].fn(company="Autodesk", ticker="ADSK", country="United States")
        text = out[0] if isinstance(out, tuple) else str(out)
        if O.STILL_READING not in text:
            break
    assert "Saved the DCF workbook" in text


def test_a_path_that_cannot_be_resolved_still_builds_in_the_background(chat, monkeypatch):
    monkeypatch.setattr(O, "WAIT", 0.3)
    monkeypatch.setattr(O, "_SLOW", {})

    def bad(path):
        raise ValueError("outside the project")
    monkeypatch.setattr(O, "_resolve", bad)
    go = threading.Event()
    t0 = time.time()
    try:
        out = O._slow("read_financials", lambda path, **kw: go.wait(10) and ("read", False), "../x.pdf", pages=None)
        assert out[0].startswith(O.STILL_READING) and time.time() - t0 < 3
    finally:
        go.set()


def test_object_arguments_sent_as_json_text_are_read_as_objects(monkeypatch):
    """0.0.32 live run (CI Capital, DeepSeek): answers and financials came as JSON strings and dict() on them raised."""
    from meshpool_harness.agent import office_mcp_server as O
    seen = {}
    monkeypatch.setattr(O, "_slow", lambda tool, fn, path, **kw: seen.update(kw) or ("ok", False))
    O.dcf_from_scanned(company="CI Capital", answers='{"local_yield": 0.225, "local_yield_source": "CBE"}',
                       financials='{"currency": "EGP", "years": {"2025": {"revenue": 10200}}}',
                       revenue_build="Segment build off the lending book")
    assert seen["answers"] == {"local_yield": 0.225, "local_yield_source": "CBE"}
    assert seen["financials"]["years"]["2025"]["revenue"] == 10200
    assert seen["revenue_build"] == "Segment build off the lending book"       # prose stays prose
    assert O._json_arg("{not json") == "{not json"
