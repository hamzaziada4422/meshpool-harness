"""A lost internet connection never makes a task start over: the failed call is resent when the line is back, a chat
carries on from the last finished step, and Try again after an outage continues instead of rewinding. No network."""
import threading
import time

import pytest

from meshpool_harness.core import client as C
from meshpool_harness.ui import agent_api as A

CUT = "meshpool HTTP 0: <urlopen error [Errno -3] Temporary failure in name resolution>"
OK = {"choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop"}], "usage": {}}


def _client(monkeypatch, fails, msg=CUT, phase="phase_2_build"):
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    import time as _t; monkeypatch.setattr(_t, "sleep", lambda s: None)
    cl = C.LiveClient(phase)
    calls = []

    def chat(**kw):
        calls.append(1)
        if len(calls) <= fails:
            raise RuntimeError(msg)
        return OK
    cl.ledger.chat = chat
    told = []
    cl.notify = told.append
    return cl, calls, told


def test_a_main_call_waits_out_a_cut_connection_far_beyond_25_tries(monkeypatch):
    cl, calls, told = _client(monkeypatch, 60)
    r = cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert r is OK and len(calls) == 61
    assert told[0].startswith("Connection lost") and told[-1].startswith("Connection is back")
    assert len(told) == 2                                           # said once going down, once coming back


def test_the_wait_has_an_end(monkeypatch):
    cl, calls, told = _client(monkeypatch, 10**6)
    monkeypatch.setattr(C, "OFFLINE_BUDGET_S", 0.0)
    with pytest.raises(RuntimeError):
        cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert len(calls) == 1


def test_a_refused_port_is_not_a_cut_line(monkeypatch):
    assert not C.is_connection_loss("meshpool HTTP 0: [Errno 111] Connection refused")
    assert C.is_connection_loss(CUT) and C.is_connection_loss("HTTP 0: the stream ended before the reply was complete")


def test_a_side_call_still_fails_fast(monkeypatch):
    cl, calls, told = _client(monkeypatch, 10**6, phase="compact")
    with pytest.raises(RuntimeError):
        cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert len(calls) <= 3


def _session():
    s = A.Session.__new__(A.Session)
    s.events, s.lock, s.goal, s.id, s.queue, s._stop_req = [], threading.Lock(), "", "t-conn", [], False
    s.emit = lambda ev: s.events.append(ev)
    s.agent = type("Ag", (), {"_stop": False, "messages": [{"role": "user", "content": "x"}]})()
    s.scheduled = None
    s.harness = {"type": "builtin"}
    return s


LOST = {"type": "error", "text": "Can't reach api.example.com. It did not answer for 3 min.", "again": True}


def test_a_chat_someone_is_in_resumes_after_a_lost_connection(monkeypatch):
    monkeypatch.setattr(A, "RESUME_CONN_WAIT_S", 0.01)
    s = _session()
    s.events += [{"type": "user", "text": "go"}, {"type": "tool_end"}, LOST, {"type": "turn_end"}]
    assert s._resume_next(0) == (A.RESUME_NEXT, [])
    assert "Connection lost. Resuming where it stopped" in s.events[-1]["text"]
    s._resume_n = A.RESUME_CONN_TRIES
    assert s._resume_next(0) is None
    assert getattr(s, "_resume_n", 0) == 0                          # gave up with a note, count starts again
    assert "Try again" in s.events[-1]["text"] or "again" in s.events[-1]["text"]


def test_try_again_after_an_outage_continues_instead_of_rewinding(monkeypatch):
    s = _session()
    s.state = "idle"
    s.events += [{"type": "user", "text": "build the deck"}, {"type": "tool_end"}, LOST, {"type": "turn_end"}]
    assert s._ended_on_outage(0)
    started = []
    s._claim_turn = lambda: 7
    s._start_turn = lambda text, images, token, cont=False: started.append((text, cont))
    monkeypatch.setattr(s, "_retry_from", lambda pos: pytest.fail("rewound: the work would start over"))
    assert s.retry()["resumed"] is True
    assert started == [(A.RESUME_NEXT, True)]


@pytest.mark.parametrize("text", ["The endpoint rejected the API key.", "Out of credits (HTTP 402).",
                                  "The model is busy right now (rate limited). (HTTP 429)"])
def test_try_again_after_any_error_continues_the_work(text):
    s = _session()
    s.events += [{"type": "user", "text": "hi"}, {"type": "tool_end"}, {"type": "error", "text": text}]
    assert s._ended_on_outage(0)


def test_stop_is_not_resumed():
    s = _session()
    s.events += [{"type": "user", "text": "hi"}, {"type": "error", "text": "x"}, {"type": "interrupted", "text": "Stopped."}]
    assert not s._ended_on_outage(0)


def test_an_engine_job_waits_out_a_503_for_its_whole_budget(monkeypatch):
    """A live deck build hit "503 service unavailable" for over two minutes; the 120 s budget of a chat turn failed the
    deck. Inside an engine job a 5xx is waited out for MH_ENGINE_CALL_WAIT_S (300 s)."""
    clock = [1000.0]
    import time as _t
    monkeypatch.setattr(_t, "time", lambda: clock[0])
    monkeypatch.setenv("MH_ENGINE_JOB", "1")
    cl, calls, told = _client(monkeypatch, 9, msg="meshpool HTTP 503: service unavailable", phase="forge_build")
    monkeypatch.setattr(_t, "sleep", lambda s: clock.__setitem__(0, clock[0] + s))
    r = cl.chat(model="m", messages=[{"role": "user", "content": "x"}])
    assert r is OK and clock[0] - 1000.0 > 120                     # past a chat turn's budget, and it went through
    assert "300 s" in told[0]
