"""B8 stall class: office tools blocked ~280 s before answering "still working", so the app said "No activity for 3 min"
six times while the deck job ran, and the model revised a deck it had just built (1.6 builds for one deck)."""
from __future__ import annotations

import time

import pytest

from meshpool_harness import checks as CK
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.agent import office_mcp_server as O
from tests.test_office_jobs_land import fake_engine, project  # noqa: F401


def test_a_long_job_answers_within_the_job_wait_with_a_progress_line(project, fake_engine, monkeypatch):  # noqa: F811
    monkeypatch.setenv("FAKE_SLEEP", "6")
    monkeypatch.setattr(O, "_project", lambda: project)
    monkeypatch.setattr(O, "JOB_WAIT", 1.0)
    monkeypatch.setattr(O, "WAIT", 280.0)                      # the app's own client setting (acp.office_extra)
    CK.begin("run-fast")
    try:
        t0 = time.time()
        text, failed = O.make_spreadsheet("Build region_summary.xlsx from the cleaned sales file with order counts")
        assert time.time() - t0 < 5 and not failed, text
        assert text.startswith("Still working") and "Progress:" in text and "elapsed" in text, text
        jid = text.split("Job id: ")[1].split(".")[0]
        t0 = time.time()
        text, _ = O.office_job_status(jid)            # waits up to the call budget: here the job ends first (6 s)
        assert time.time() - t0 < 10
        assert any(r.get("kind") == "stage" and "still building" in r["label"] for r in CK._rows("run-fast"))
    finally:
        CK.end("run-fast")
        for j in list(OJ.JOBS.values()):
            j["event"].wait(30)


def test_a_stage_line_counts_as_activity_for_the_stall_watch(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A

    class Fake:
        _last_ev_at = 0.0
    s = A.Session.__new__(A.Session)
    s.agent = Fake()
    s.emit = lambda e: None
    monkeypatch.setattr(CK, "events_for", lambda run, since=0: [{"type": "job_stage", "text": "Deck: writing"}])
    s._ck_n = 0
    s._emit_checks("r")
    assert s.agent._last_ev_at > time.time() - 5


def _deck_job(project, asked, revise=False):
    jid = "j1"
    OJ.JOBS[jid] = {"engine": "slides", "scope": O._scope(), "asked": asked, "done": True, "result": {"ok": True},
                    "request": ("[revise deck: x.pptx] fix" if revise else "Build a deck"), "started": time.time()}
    return jid


def test_a_deck_built_for_this_message_is_not_revised_unasked(project, fake_engine, monkeypatch):  # noqa: F811
    monkeypatch.setattr(O, "_project", lambda: project)
    O._CALL.asked = "Build a 6 slide deck on MADS events"
    try:
        _deck_job(project, O._CALL.asked)
        text, failed = O.revise_slides("deck.pptx", "tighten it")
        assert text.startswith("Not revised") and not failed
        O._CALL.asked = "Now fix the funnel slide"                   # a later message: the engine may revise
        called = []
        monkeypatch.setattr(O, "_engine", lambda *a, **k: called.append(a) or ("ok", False))
        O.revise_slides("deck.pptx", "fix the funnel")
        assert called
    finally:
        O._CALL.asked = None
        OJ.JOBS.pop("j1", None)
