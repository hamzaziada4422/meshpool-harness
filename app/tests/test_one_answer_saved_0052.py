"""The saved side of "one answer under each question" (UXREPLY, 23 Dec 2026): what Session.emit keeps and sends on when an
answer is corrected, replaced or stopped half way, what a check that was asked for says, and what counts as a finding."""
from __future__ import annotations

import json
import threading
import types

import pytest

from meshpool_harness import office_finish as OF
from meshpool_harness.agent import core
from meshpool_harness.agent import review_loop as RL
from meshpool_harness.ui import agent_api as A
from test_grader import Model, agent, item, reviews, say, verdict


@pytest.fixture()
def sess(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "SESSIONS", tmp_path / "chats")
    s = A.Session.__new__(A.Session)
    s.workdir, s.id, s.lock = str(tmp_path), "20261223-000000-one", threading.RLock()
    s.changed, s.listeners, s.events, s.queue = threading.Condition(s.lock), [], [], []
    s.agent, s.harness, s.state = types.SimpleNamespace(messages=[]), {"type": "builtin"}, "idle"
    for k, v in dict(_open_deltas=False, _open_thoughts=False, _retry_open=False, _interrupting=None, _turn_id=0,
                     _turn_open=False, _stop_req=False).items():
        setattr(s, k, v)
    monkeypatch.setattr(A.Session, "_deliver_files", lambda self: None)
    monkeypatch.setattr(A.Session, "_persist_soon", lambda self: None)
    return s


def _said(s):
    return [(e["type"], e.get("text")) for e in s.events if e["type"] in ("assistant", "reply_trim", "interrupted", "reply_superseded")]


def _disk(s):
    s._persist()
    return [json.loads(x) for x in (A.SESSIONS / s.id / "transcript.jsonl").read_text().splitlines() if x.strip()]


def test_a_corrected_answer_is_changed_in_place_and_the_page_is_told(sess):
    sess.emit({"type": "user", "text": "make a deck"})
    sess.emit({"type": "assistant", "text": "Ready. Next I will do more.", "has_tools": False})
    sess._persist()                                                          # written before the correction came
    sess.agent.last_look = {"line": "Checked as a shopper: found nothing to fix."}
    sess.emit({"type": "reply_trim", "text": "Ready.\n\nChecked as a shopper: found nothing to fix.\n\nOne figure is open."})
    want = "Ready.\n\nOne figure is open."
    assert _said(sess) == [("assistant", want), ("reply_trim", want)]        # the look's line is in the footer, not here
    assert ("reply_trim", want) in [(e["type"], e.get("text")) for e in _disk(sess)]
    n = len(sess.events)
    sess.emit({"type": "reply_trim", "text": want})
    assert len(sess.events) == n                                             # nothing changed: nothing is sent


def test_a_correction_never_reaches_an_earlier_answer(sess):
    sess.emit({"type": "user", "text": "one"})
    sess.emit({"type": "assistant", "text": "First.", "has_tools": False})
    sess.emit({"type": "turn_end"})
    sess.emit({"type": "user", "text": "two"})
    sess.emit({"type": "reply_trim", "text": "Second."})
    assert _said(sess) == [("assistant", "First.")]


def test_a_stop_half_way_saves_what_was_written(sess):
    sess.emit({"type": "user", "text": "lakes"})
    for w in ("Lakes ", "are ", "still."):
        sess.emit({"type": "text_delta", "text": w})
    sess.emit({"type": "interrupted", "text": "Stopped."})
    sess.emit({"type": "turn_end"})
    assert _said(sess) == [("assistant", "Lakes are still."), ("interrupted", "Stopped.")]
    assert [e["type"] for e in _disk(sess)] == ["user", "assistant", "interrupted", "turn_end"]


def test_a_stop_after_a_failed_try_saves_the_longer_one(sess):
    sess.emit({"type": "user", "text": "lakes"})
    sess.emit({"type": "text_delta", "text": "Lakes are still water."})
    sess.emit({"type": "stream_reset"})
    sess.emit({"type": "text_delta", "text": "Lakes"})
    sess.emit({"type": "interrupted", "text": "Stopped."})
    assert _said(sess)[0] == ("assistant", "Lakes are still water.")


def test_the_words_of_a_turn_that_ended_with_no_answer_event_are_on_disk(sess):
    sess.emit({"type": "user", "text": "lakes"})
    sess.emit({"type": "text_delta", "text": "Lakes "})
    sess._persist()
    sess.emit({"type": "text_delta", "text": "are still."})
    sess.emit({"type": "error", "text": "The model service had a problem."})
    sess.emit({"type": "turn_end"})
    got = _disk(sess)
    assert [e["type"] for e in got] == ["user", "text_delta", "error", "turn_end"] and got[1]["text"] == "Lakes are still."


def test_an_answer_before_an_added_message_is_not_replaced(sess):
    sess.emit({"type": "user", "text": "one"})
    sess.emit({"type": "assistant", "text": "First.", "has_tools": False})
    sess.emit({"type": "steer_read", "n": 1})
    sess.emit({"type": "reply_superseded"})
    assert _said(sess) == [("assistant", "First.")]
    sess.emit({"type": "assistant", "text": "Second.", "has_tools": False})
    sess.emit({"type": "reply_superseded"})
    assert _said(sess)[-1][0] == "reply_superseded"


def test_a_chat_rebuilt_from_its_messages_has_no_notes_of_meshpool():
    evs = A.events_from_messages([{"role": "user", "content": "go"}, {"role": "assistant", "content": "Done."},
                                  {"role": "user", "content": "[meshpool] Every tool call failed."},
                                  {"role": "assistant", "content": "It did not work."}])
    assert [e["type"] for e in evs] == ["user", "assistant", "reply_superseded", "assistant"]


# ------------------------------------------------------------------------------------------------ findings
LOOK = ("[meshpool] Before you call this done, look at what you made. meshpool opened CFO deck.pptx as pictures of pages 1 "
        "and 2 of 8.\n\nThe user's request:\n\na deck")


def test_instructions_to_the_model_are_not_findings(tmp_path):
    assert RL.finding_lines(LOOK) == [] and RL.finding_lines("Look:\n- no title\n* no date") == ["no title", "no date"]
    a = core.Agent(str(tmp_path), mode="auto")
    g = {"review": {"fails": {}, "polish": 1, "held": []}}
    n0 = len(a.messages)
    a.messages.append({"role": "user", "content": LOOK})
    assert a._held_back(g, "presentation", n0) and g["review"]["held"] == []
    assert a._review_closing(g, "Your deck is ready.") == "Your deck is ready."       # no list, no question


def test_a_send_back_without_a_list_still_has_its_stage():
    text = "[meshpool] The total does not tie to the source file. Fix the formula."
    assert RL.stage_of_message(text, "hygiene") == RL.stage_of("", "The total does not tie to the source file.", "hygiene")


def test_the_office_line_is_one_short_line():
    fail = {"rule": "P5", "scope": "content", "message": "Slide 1: after rendering, text runs past its box: Revenue 2025 and a very long t "
            "(Title 1); over many lines (Title 1). Shorten it."}
    rep = {"files": [{"file": "CFO deck.pptx", "tool": "check_deck", "fails": [fail, fail], "unchecked": [], "error": ""}]}
    assert OF.answer_note(rep) == ("Office checks: CFO deck.pptx still fails 2 of meshpool's checks, for example: Slide 1: "
                                   "text runs past its box.")


# ------------------------------------------------------------------------------------------------ check this
def test_a_check_that_was_asked_for_runs_in_a_plain_chat(tmp_path, monkeypatch):
    m = Model(monkeypatch, [say("Hello.")], [verdict([item("said hello", "met", "reply says Hello")])])
    a, ev = agent(tmp_path)
    a.send("say hello")
    monkeypatch.setattr(type(a), "_lean", lambda self: True)
    monkeypatch.setattr(type(a), "_bare_codex", lambda self: True)
    monkeypatch.setattr(type(a), "_local_check_passed", lambda self: True)
    g = {"msg0": 0}
    assert a._grade_gate(g, {}, "Hello.") == (False, "Hello.") and m.grader_calls == 0       # on its own: still none
    r = a.grade_now()
    assert m.grader_calls == 1 and r["verdict"] == "pass" and len(reviews(ev)) == 1
    assert not [e for e in ev if e.get("type") == "status" and "Independent check" in str(e.get("text"))]


def test_a_check_that_fails_says_why(tmp_path, monkeypatch):
    Model(monkeypatch, [say("Hello.")], [RuntimeError("HTTP 500 upstream")] * 4)
    a, ev = agent(tmp_path)
    a.send("say hello")
    r = a.grade_now()
    assert r["verdict"] == "error" and r["why_not"] == "model" and len(reviews(ev)) == 1


def test_an_earlier_answer_is_checked_on_its_own_words(tmp_path, monkeypatch):
    m = Model(monkeypatch, [say("Lakes are still."), say("Oceans are salt.")], [verdict([item("says still")])])
    a, _ = agent(tmp_path)
    a.send("tell me about lakes")
    a.send("tell me about oceans")
    first = next(i for i, x in enumerate(a.messages) if x["role"] == "user")
    a.grade_now(first)
    asked = str(m.grader_bodies[0]["messages"][1]["content"])
    assert "Lakes are still." in asked and "Oceans are salt." not in asked


def test_every_way_out_of_a_check_ends_in_one_result(sess, monkeypatch):
    monkeypatch.setattr(A.Session, "_claim_turn", lambda self: 0)
    monkeypatch.setattr(A.Session, "_end_turn", lambda self, *a, **k: None)
    sess.emit({"type": "user", "text": "one"})
    sess.emit({"type": "assistant", "text": "First.", "has_tools": False})
    ask = sess.events[0]["t"]

    def stopped(*a):
        raise core.Interrupted()

    def broke(*a):
        raise ValueError("no space left on this computer")
    for run, why, error in ((None, "agent", "reviewer"), (stopped, "stopped", "stopped"), (broke, "", "no space left")):
        sess.agent = types.SimpleNamespace(**({"grade_now": run} if run else {}))
        n = len(sess.events)
        assert sess.grade(ask) == {"started": True}
        for t in threading.enumerate():
            if t.name == "meshpool-grade":
                t.join(5)
        start, end = sess.events[n:]
        assert start["type"] == "review_start" and end["type"] == "review" and start["ask"] == end["ask"] == ask
        assert end["verdict"] == "error" and end["why_not"] == why and error in end["error"]
    assert "review_start" not in [e["type"] for e in _disk(sess)]            # "Checking..." is never left in a saved chat
