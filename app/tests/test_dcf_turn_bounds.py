"""A "make me an X DCF and investment memorandum" turn ends with the files: the not-ready reply sends the model on to
the memo, one background build per company with a hard limit, one instruction when no filing is found, and a job
another process holds is waited for instead of answered "wait" at once. Stubs only: no build, no model, no network."""
from __future__ import annotations

import threading
import time

import pytest

from meshpool_harness.agent import office_mcp_server as O


@pytest.fixture
def chat(tmp_path, monkeypatch):
    area = tmp_path / "jobs"
    area.mkdir()
    monkeypatch.setattr(O.OJ, "scratch_root", lambda *a: area)
    monkeypatch.setattr(O, "_DCF_BUILDS", {}, raising=False)
    monkeypatch.setattr(O, "_DCF_ASKED", {}, raising=False)
    monkeypatch.setattr(O, "_DCF_COMPANY", {}, raising=False)
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(O._CALL, "asked", "", raising=False)
    return tmp_path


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
