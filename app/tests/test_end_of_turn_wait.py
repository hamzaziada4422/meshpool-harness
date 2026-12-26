"""At the end of a turn the app may wait up to 8 s for a reader. The reply is there by then: the chat looks finished, the next message is taken at once,
and closing the app in that time leaves a finished answer behind. A real chat with meshpool's own agent; the model and the reader are written down."""
from __future__ import annotations

import json
import threading
import time

import pytest

from engines.review import job as J
from test_job_sheet import file
from test_ws09_turns import A, wait_for  # noqa: F401

ASK = "draft a two-line reply to Anna saying Tuesday works, and keep it warm and short please"
NOTHING = {"files": [], "decisions": [], "tasks": [], "terms": [], "work": False}


@pytest.fixture(autouse=True)
def gate_on(monkeypatch):
    for k, v in (("MH_OFFICE_FINISH_GATE", "1"), ("MH_OFFICE_GATE_RENDER", "0"), ("MH_LOOK_REVIEWER", "0"), ("MH_LEAN_WORK", "0")):
        monkeypatch.setenv(k, v)


def chat(A, monkeypatch, *replies, says=NOTHING, after=30.0):  # noqa: F811
    """(the chat, the calls of its model). The reader answers after so many seconds."""
    def reader(system, user):
        time.sleep(after)
        return json.dumps({"answers": [], "files": [], "waits": ""} if system == J.ANSWERED else says)
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    monkeypatch.setattr(J, "model", lambda: reader)
    s, calls = A.Session(workdir=str(A.PROJ), mode="auto", harness="meshpool-work", kind="cowork", no_mcp=True), []

    def fake(base, key, body, stream):
        calls.append(json.dumps(body["messages"], ensure_ascii=False))
        return {"choices": [{"message": {"role": "assistant", "content": replies[min(len(calls), len(replies)) - 1]}, "finish_reason": "stop"}], "usage": {}}, False
    s.agent._post = fake
    return s, calls


def replied(s, text):
    wait_for(lambda: any(e.get("type") == "assistant" and e.get("text") == text for e in s.events), 60, "the reply")


def test_the_chat_looks_finished_while_only_a_reader_is_waited_for(A, monkeypatch):  # noqa: F811
    s, calls = chat(A, monkeypatch, "Tuesday works, Anna.", after=3.0)
    s.send(ASK)
    replied(s, "Tuesday works, Anna.")
    wait_for(lambda: s.state == "working" and s.agent.settling, 5, "the wait")
    v = s.view(0)
    assert s.shown() == "idle" and v["state"] == "idle" and any(e.get("text") == "Tuesday works, Anna." for e in v["events"])
    wait_for(lambda: s.state == "idle", 20, "the end")
    assert s.shown() == "idle" and len(calls) == 1


@pytest.mark.parametrize("kw", [{}, {"interrupt": True}])
def test_a_message_typed_in_that_time_is_the_next_one_at_once(A, monkeypatch, kw):  # noqa: F811
    s, calls = chat(A, monkeypatch, "Tuesday works, Anna.", "Asia: the same.")
    s.send(ASK)
    replied(s, "Tuesday works, Anna.")
    wait_for(lambda: s.agent.settling, 5, "the wait")
    t = time.time()
    s.send("And in Asia, does that hold as well for the team there?", **kw)
    wait_for(lambda: len(calls) == 2, 20, "the next message")
    assert time.time() - t < 2.5 and "Tuesday works, Anna." in calls[1]
    assert not any(e.get("type") in ("interrupted", "queued") and e.get("text") for e in s.events)
    s.agent.hurry = True
    wait_for(lambda: s.state == "idle", 20, "the end")


@pytest.mark.parametrize("hello", ["hi", "\U0001F44B", "\U0001F44D\U0001F44D", "\u3053\u3093\u306b\u3061\u306f", "\uc548\ub155\ud558\uc138\uc694", "\u0633\u0644\u0627\u0645", "\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35\u0e04\u0e23\u0e31\u0e1a", "Bonjour !"])
def test_a_greeting_never_shows_working_after_the_reply(A, monkeypatch, hello):  # noqa: F811
    s, calls = chat(A, monkeypatch, "Hello.")
    states = []
    emit = s.agent.emit

    def seen(ev):
        emit(ev)
        if ev.get("type") == "assistant":
            threading.Thread(target=lambda: [states.append(s.shown()) or time.sleep(0.05) for _ in range(30)], daemon=True).start()
    s.agent.emit = seen
    s.send(hello)
    replied(s, "Hello.")
    time.sleep(1.8)
    assert "idle" in states[:20] and "working" not in states[states.index("idle"):], states     # the turn puts its things away in a moment, and nothing looks busy again
    s.agent.hurry = True
    wait_for(lambda: s.state == "idle", 20, "the end")
    assert len(calls) == 1


def test_closing_the_app_in_that_time_leaves_a_finished_answer(A, monkeypatch):  # noqa: F811
    """The answer was complete, and the reopened chat said "meshpool closed while this was running, press Continue"."""
    s, calls = chat(A, monkeypatch, "Tuesday works, Anna.")
    s.send(ASK)
    replied(s, "Tuesday works, Anna.")
    wait_for(lambda: s.agent.settling, 5, "the wait")
    s.quitting()
    s.close()
    A.LIVE.pop(s.id, None)
    again = A.get(s.id)
    said = " ".join(str(e.get("text") or "") for e in again.events if e.get("type") != "user")
    assert "Tuesday works, Anna." in said and "closed while" not in said and "Stopped" not in said and "Continue" not in said
    assert [e.get("type") for e in again.events if e.get("type") in ("assistant", "turn_end", "interrupted")] == ["assistant", "turn_end"]


def test_a_reading_that_wants_a_file_still_sends_the_agent_back_when_nobody_is_in_a_hurry(A, monkeypatch):  # noqa: F811
    memo = {**NOTHING, "files": [file("document", "memo", "a credit memo on Acme")], "work": True}
    s, calls = chat(A, monkeypatch, "The memo is ready.", says=memo, after=1.5)
    s.send("Write a credit memo on Acme with the covenant package in it")
    wait_for(lambda: len(calls) >= 2, 30, "the agent to be sent back")
    wait_for(lambda: s.state == "idle", 40, "the end")
    assert "memo is not made yet" in calls[1]


def test_a_short_request_that_is_never_done_is_told(A, monkeypatch):  # noqa: F811
    """Thai: one word for code. The turn ends with "I will prepare it", the reading comes after it, the agent is sent back, and when it makes nothing the person reads that."""
    ask = "\u0e0a\u0e48\u0e27\u0e22\u0e40\u0e02\u0e35\u0e22\u0e19\u0e1a\u0e31\u0e19\u0e17\u0e36\u0e01"
    s, calls = chat(A, monkeypatch, "I will prepare it.", says={**NOTHING, "files": [file("document", "memo", ask)], "work": True}, after=1.0)
    s.send(ask)
    wait_for(lambda: "Memo was not made" in " ".join(str(e.get("text") or "") for e in s.events), 60, "the person to be told")
    wait_for(lambda: s.state == "idle", 40, "the end")
    assert len(calls) >= 2


def test_stop_waits_a_second_at_most_for_a_lock_another_program_holds(tmp_path):
    from meshpool_harness import fsio
    c = tmp_path / "chat"
    J.save(c, {**J._new(), "turn": "1.0", "reading": time.time(), "reader": J._ME})
    held, go = threading.Event(), threading.Event()

    def other():
        with fsio.file_lock(J.home(c) / "job.json"):
            held.set()
            go.wait(10)
    threading.Thread(target=other, daemon=True).start()
    assert held.wait(5)
    t = time.monotonic()
    try:
        J.stop(c)
    except TimeoutError:
        pass
    took = time.monotonic() - t
    go.set()
    assert took < 1.6 and "1.0" in J._GONE
