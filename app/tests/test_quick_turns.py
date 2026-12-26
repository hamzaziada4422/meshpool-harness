"""Quick turns: what sounds like a quick question is reminded once to answer and loses nothing; the Pi reminder is a
model-only nudge that never reaches another turn. No network, no real model."""
import json
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import pace as PACE  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    core._REFUSED.clear()
    yield
    core._REFUSED.clear()


def _call(i, cmd="echo hi"):
    return {"role": "assistant", "content": "", "tool_calls": [
        {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


def _script(a, replies, on_call=None):
    seq, a.bodies = list(replies), []

    def fake(base, key, body, stream):
        a.bodies.append(json.loads(json.dumps(body)))
        if on_call:
            on_call(len(a.bodies))
        msg = seq.pop(0) if seq else {"role": "assistant", "content": "end"}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake


def _wrapped(a):
    return any(PACE.WRAP in str(m.get("content")) for b in a.bodies for m in b["messages"])


def _quick(tmp_path):
    (tmp_path / "proj").mkdir(exist_ok=True)          # not the folder the app keeps its own files in
    a = Agent(str(tmp_path / "proj"), mode="auto")
    a.pace_deadline = time.time() + PACE.QUICK_S
    return a


TASK = "Please create a report.docx with the full summary and the sources"


def test_task_added_to_quick_turn_gets_full_budget(tmp_path):
    a = _quick(tmp_path)
    _script(a, [_call(i, f"echo {i}") for i in range(5)] + [{"role": "assistant", "content": "all done"}],
            on_call=lambda n: a.steer(TASK) if n == 1 else None)
    assert a.send("what is the capital of France?") == "all done"
    assert not _wrapped(a) and all(b["tool_choice"] == "auto" for b in a.bodies)
    assert a.pace_deadline == 0


def test_task_added_after_the_reminder_is_done_with_every_tool(tmp_path):
    a = _quick(tmp_path)
    _script(a, [_call(i, f"echo {i}") for i in range(5)] + [{"role": "assistant", "content": "ok"}],
            on_call=lambda n: a.steer(TASK) if n == 4 else None)
    a.send("what is the capital of France?")
    assert len(a.bodies) == 6 and all(b["tool_choice"] == "auto" for b in a.bodies)


def test_task_sent_as_quick_turn_ends_gets_full_budget(tmp_path):
    a = _quick(tmp_path)
    _script(a, [{"role": "assistant", "content": "Paris."}])
    a.send("what is the capital of France?")
    a.pace_deadline = time.time() - 1                # the quick budget has run out
    a.steer(TASK)                                    # arrives just as the turn ended
    _script(a, [_call(i, f"echo {i}") for i in range(5)] + [{"role": "assistant", "content": "done it"}])
    assert a.resume_steers() == "done it"
    assert not _wrapped(a) and a.pace_deadline == 0


def test_quick_followup_keeps_quick_budget(tmp_path):
    a = _quick(tmp_path)
    _script(a, [{"role": "assistant", "content": "Paris."}])
    a.send("what is the capital of France?")
    a.pace_deadline = time.time() - 1
    a.steer("and what about Spain?")
    _script(a, [_call(i, f"echo {i}") for i in range(2)] + [{"role": "assistant", "content": "Madrid."}])
    assert a.resume_steers() == "Madrid."
    assert a.pace_deadline > time.time() + PACE.QUICK_S - 5      # a fresh quick budget, not the stale one
    _script(a, [_call(i, f"echo {i}") for i in range(5)] + [{"role": "assistant", "content": "Madrid."}])
    a.steer("and what about Italy?")
    a.pace_deadline = time.time() + PACE.QUICK_S
    a.resume_steers()
    assert _wrapped(a)                                           # it is still reminded to answer


def _reminders(a):
    return sum(PACE.WRAP in str(m.get("content")) for m in a.messages)


def test_a_long_search_is_reminded_once_and_keeps_its_tools(tmp_path):
    a = _quick(tmp_path)
    _script(a, [_call(i, f"echo {i}") for i in range(6)] + [{"role": "assistant", "content": "Paris."}])
    assert a.send("what is the capital of France?") == "Paris."
    assert _reminders(a) == 1 and PACE.WRAP in str(a.bodies[3]["messages"][-1]["content"])      # after three rounds, as before
    assert all(b["tool_choice"] == "auto" for b in a.bodies)
    assert not any("quick" in str(m["content"]) for m in a.messages if m["role"] == "tool")


def test_an_answer_that_is_ready_is_given_at_the_reminder(tmp_path):
    """A model that keeps looking until somebody asks for the answer: as many calls as when the tools were taken away."""
    a = _quick(tmp_path)
    a.bodies = []

    def fake(base, key, body, stream):
        a.bodies.append(body)
        told = PACE.WRAP in str(body["messages"][-1].get("content"))
        return {"choices": [{"message": {"role": "assistant", "content": "Paris."} if told else _call(len(a.bodies)), "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    assert a.send("what is the capital of France?") == "Paris." and len(a.bodies) == 4


@pytest.mark.parametrize("how", ["changed", "sheet"])
def test_work_is_not_reminded(tmp_path, monkeypatch, how):
    """A file was changed, or a model read the message as work: then it is no quick question."""
    a = _quick(tmp_path)
    if how == "sheet":
        from meshpool_harness.agent import intent as INT
        monkeypatch.setattr(INT, "sheet_of", lambda agent: {"files": []})
    _script(a, [_call(i, "echo 9 > multiple.txt" if how == "changed" and not i else f"echo {i}") for i in range(5)] + [{"role": "assistant", "content": "It is 9x now."}])
    a.send("Can you set the exit multiple to 9x?")
    assert _reminders(a) == 0


# ---------- Pi: the wrap is a nudge, not a chat message --------------------------------------------------------------

def _pi(tmp_path):
    from meshpool_harness.harnesses.pi_rpc import PiAgent
    p = PiAgent.__new__(PiAgent)
    p.events, p.plan, p._alive = [], False, True
    p.sent = []
    p._request = lambda cmd, timeout=30: p.sent.append(cmd) or {}
    p._emit = lambda ev: p.events.append(ev)
    return p


def test_pi_quick_wrap_is_not_a_user_message(tmp_path):
    p = _pi(tmp_path)
    p._turn_seq, p._turn_live = 1, True
    assert p.nudge(PACE.WRAP, p.turn_token()) is True
    assert p.sent == [{"type": "steer", "message": PACE.WRAP}]
    assert not [e for e in p.events if e.get("type") == "user"]          # nothing in the transcript


def test_pi_quick_wrap_never_reaches_next_turn(tmp_path):
    p = _pi(tmp_path)
    p._turn_seq, p._turn_live = 1, True
    tok = p.turn_token()
    p._turn_over()                                                       # the turn ended
    assert p.nudge(PACE.WRAP, tok) is False
    p._turn_seq, p._turn_live = 2, True                                  # a later turn started
    assert p.nudge(PACE.WRAP, tok) is False and p.sent == []


def _pi_session(p):
    from meshpool_harness.ui import agent_api as A
    s = A.Session.__new__(A.Session)
    s.state, s.t_turn, s.agent = "working", 1.0, p
    return s


def test_pi_wrap_thread_targets_the_turn_send_starts(tmp_path):
    """The wrap waits for send() to start its turn, then nudges that turn only."""
    p = _pi(tmp_path)
    s = _pi_session(p)
    tok0 = p.turn_token()
    threading.Timer(0.2, lambda: (setattr(p, "_turn_seq", tok0 + 1), setattr(p, "_turn_live", True))).start()
    assert s._pi_quick_wrap(p, 1.0, tok0, wait=0.6) is True
    assert p.sent == [{"type": "steer", "message": PACE.WRAP}]


def test_pi_wrap_cancelled_when_a_real_task_is_added(tmp_path):
    p = _pi(tmp_path)
    s = _pi_session(p)
    p._turn_seq, p._turn_live = 1, True
    s._quick_off = 1.0                     # Session.send set this when a non-quick message joined the turn
    assert s._pi_quick_wrap(p, 1.0, 0, wait=0.2) is False and p.sent == []


def test_session_send_marks_a_real_task_added_to_a_quick_turn(tmp_path):
    from meshpool_harness.ui import agent_api as A
    p = _pi(tmp_path)
    p.steer = lambda text, images=None: None
    s = A.Session.__new__(A.Session)
    s.state, s.t_turn, s.agent, s.harness, s.lock, s.queue = "working", 7.0, p, {"type": "pi"}, threading.RLock(), []
    s._body, s._brief_note = lambda text, images: text, lambda text, during=False: ""
    s.send("what time is it in Tokyo?")
    assert getattr(s, "_quick_off", None) is None          # a quick follow-up keeps the quick budget
    s.send("create a file report.md summarising the project and add tests")
    assert s._quick_off == 7.0
