"""The saved side of "one answer under each question" (UXREPLY, 23 Dec 2026): what Session.emit keeps and sends on when an
answer is corrected, replaced or stopped half way, what a check that was asked for says, and what counts as a finding."""
from __future__ import annotations

import inspect
import io
import json
import re
import threading
import types

import pytest

from meshpool_harness import office_finish as OF
from meshpool_harness.agent import core
from meshpool_harness.agent import review_loop as RL
from meshpool_harness.agent import sendback as SB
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
                                  {"role": "user", "content": core.FAILED_STEPS_NUDGE},
                                  {"role": "assistant", "content": "It did not work."}])
    assert [e["type"] for e in evs] == ["user", "assistant", "reply_superseded", "assistant"] and evs[2]["kind"] == "again"
    evs = A.events_from_messages([{"role": "user", "content": "go"}, {"role": "assistant", "content": "Rome and the senate"},
                                  {"role": "user", "content": SB.CUT_NOTE}, {"role": "assistant", "content": "led the city."}])
    assert [e["type"] for e in evs] == ["user", "assistant", "reply_continues", "assistant"]
    assert evs[3]["text"] == "Rome and the senate led the city." and evs[3]["whole"]
    evs = A.events_from_messages([{"role": "user", "content": "go"}, {"role": "assistant", "content": "All of it."},
                                  {"role": "user", "content": core.AUTO_GO}, {"role": "assistant", "content": "And\n\n" + core.STOPPED_MARK}])
    assert evs[2]["kind"] == "more" and evs[3]["partial"]


@pytest.mark.parametrize("asked", [
    "[Independent review] These are not done:\n- It names a source\n\nFix them, check your fixes yourself, then finish.",   # chats saved before
    "These points are not done:\n- It names a source\n\nFix them, check the result, then finish."])
def test_what_the_person_asked_after_a_check_is_in_a_rebuilt_chat(asked):
    """A fork is built from the messages: the message sent by "Ask for these to be fixed" was missing in it."""
    from meshpool_harness.agent import grader as GR
    msgs = [{"role": "user", "content": "make a small table"}, {"role": "assistant", "content": "Cairo 22"},
            {"role": "user", "content": asked}, {"role": "assistant", "content": "I added the source."},
            {"role": "user", "content": SB.joined([GR.INJECT.format(items="- x", again="")])}, {"role": "assistant", "content": "Now it has two."}]
    assert [(e["type"], e.get("text") or e.get("kind")) for e in A.events_from_messages(msgs)] == [
        ("user", "make a small table"), ("assistant", "Cairo 22"), ("user", asked), ("assistant", "I added the source."),
        ("reply_superseded", "again"), ("assistant", "Now it has two.")]
    assert GR.requests(msgs, 2) == ["Earlier in this chat: make a small table", asked]     # and the next check knows it was asked


# ------------------------------------------------------------------------------------------------ what a send-back asks for
def _run(tmp_path, replies, finish=None):
    """One turn of the real agent on written replies: the events it sends."""
    a, ev = core.Agent(str(tmp_path), mode="auto"), []
    a.emit = ev.append
    seq, fins = list(replies), list(finish or [])

    def fake(base, key, body, stream):
        r = seq.pop(0)
        if isinstance(r, Exception):
            raise r
        return {"choices": [{"message": {"role": "assistant", "content": r}, "finish_reason": fins.pop(0) if fins else "stop"}],
                "usage": {}}, False
    a._post, a._sleep = fake, lambda s: None
    return a, ev


def _flow(ev):
    return [(e["type"], e.get("text") or e.get("kind")) for e in ev
            if e["type"] in ("assistant", "reply_trim", "reply_superseded", "reply_continues")]


def test_a_long_reply_is_one_answer(tmp_path):
    a, ev = _run(tmp_path, ["Rome, and the senate", "led the city", "until Augustus."], ["length", "length", "stop"])
    whole = "Rome, and the senate led the city until Augustus."
    assert a.send("Tell me the history of Rome") == whole
    assert _flow(ev) == [("assistant", "Rome, and the senate"), ("reply_continues", None),
                         ("assistant", "Rome, and the senate led the city"), ("reply_continues", None), ("assistant", whole)]
    assert [bool(e.get("whole")) for e in ev if e["type"] == "assistant"] == [False, True, True]


def test_a_reply_that_stays_cut_says_so_in_the_answer(tmp_path):
    a, ev = _run(tmp_path, [f"part{i} " for i in range(4)], ["length"] * 4)
    out = a.send("go")
    assert [t for t, _ in _flow(ev)][-2:] == ["assistant", "reply_trim"] and _flow(ev)[-1][1] == out
    assert [e["note"] for e in ev if e["type"] == "reply_trim"][0].strip().startswith("(This reply was cut off")


def test_a_note_about_a_missing_file_is_part_of_the_answer(tmp_path, sess):
    said = "The budget is ready: I saved notes-final.docx."
    a, ev = _run(tmp_path, [said] * 6)
    out = a.send("prepare the holiday budget")
    assert out.startswith(said) and "could not confirm that notes-final.docx exists" in out
    assert a.messages[-1]["content"] == out
    sess.emit({"type": "user", "text": "prepare the holiday budget"})
    for e in ev:
        sess.emit(dict(e))
    said_ = [e for e in sess.events if e["type"] == "assistant"]
    assert [e["text"] for e in said_] == [said, said, out] and not any(e.get("append") for e in said_)
    assert [e["kind"] for e in sess.events if e["type"] == "reply_superseded"] == ["again", "again"]


def test_the_connection_lost_in_the_second_try_is_marked_as_a_piece(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FILE_CLAIM_CHECK", "1")
    said = "The budget is ready: I saved notes-final.docx."
    a, ev = _run(tmp_path, [said])
    real = a._post

    def post(*x):
        if any(e["type"] == "reply_superseded" for e in ev):
            a._keep_partial(["I am looking"])
            raise RuntimeError("HTTP 401: no")
        return real(*x)
    a._post = post
    a.send("prepare the holiday budget")
    last = [e for e in ev if e["type"] == "assistant"][-1]
    assert last["partial"] and last["text"].startswith("I am looking\n\n(This reply was cut off")


def test_a_stop_in_the_rest_of_a_long_answer_saves_all_of_it(sess):
    for e in ({"type": "user", "text": "rome"}, {"type": "assistant", "text": "Rome, and the senate", "has_tools": False},
              {"type": "reply_continues"}, {"type": "text_delta", "text": "led the"}, {"type": "interrupted", "text": "Stopped."}):
        sess.emit(e)
    last = [e for e in sess.events if e["type"] == "assistant"][-1]
    assert last["text"] == "Rome, and the senate led the" and last["whole"] and last["partial"]
    assert "reply_continues" in [e["type"] for e in _disk(sess)]


def test_only_a_note_that_asks_for_the_answer_again_takes_it_away(tmp_path):
    """By default an answer stays (it was the other way round, and a note missing from a list cost the person the answer)."""
    from meshpool_harness import replytext as RT
    from meshpool_harness.agent import claims as CL, critic as CR, grader as GR, keyfigures as KF, look as LK
    from meshpool_harness.core import review as RV, textcalls as TC
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    ran = [{"cmd": "pytest -q", "code": 0, "after_edit": 1}]
    step = [core.AUTO_GO, core.SKIP_GO, core.ACT_NUDGE, core.FILE_NUDGE.format(tools="make_deck"), core.OFFER_NUDGE.format(said="x"),
            core.CAP_NUDGE, core.tools_nudge(["shell"]), RV.INJECT + "1. x", CR.REPRO_NOTE, "[meshpool] a note nobody listed",
            CR.verdict("Fix the total", ["a.py"], ran, 2, lambda c: True), CR.verdict("Fix the total", [], [], 0, lambda c: True),
            CR.unchecked_verdict(["a.py"], [], 1, lambda c: True, tmp_path), CR.repro_verdict(["a.py"], ran, 1, lambda c: True, "Fixed.")]
    assert all(step), [bool(x) for x in step]
    assert [SB.kind(n) for n in step] == ["more"] * len(step)
    target = {"label": "a.pptx", "files": ["a.pptx"]}
    look = LK.message("doc", target, {"findings": []}, "make a deck", True)
    again = [core.FAILED_STEPS_NUDGE, core.UNCHECKED_NUDGE.format(what="x", items="y"), core.IGNORE_NUDGE.format(what="x", items="y"),
             TC.MALFORMED_NUDGE, RT.language_nudge("English", "Chinese"), RT.language_nudge("the language of their messages", "Chinese"),
             KF.sendback([], [], []), CL.nudge([("x", "y")]), CL.deck_nudge([("x", "y")]), GR.INJECT.format(items="- x", again=""), look["content"], LK.not_looked_message(target, "did not open"),
             LK.message("web", target, {"findings": []}, "make a page", True)["content"],
             OF.fix_message({"files": [{"file": "a.xlsx", "tool": "check_workbook", "fails": [
                 {"rule": "X1", "message": "B3 is an error", "scope": "content"}]}]})]
    # every point goes in the one message of the turn; that message asks for the lines that change and the merged answer takes the first one's place
    assert all(again) and [SB.kind(SB.joined([n])) for n in again] == ["again"] * len(again)
    assert SB.kind([{"type": "text", "text": SB.joined([look["content"]])}]) == "again"
    assert SB.kind(SB.CUT_NOTE) == "goes_on" and SB.kind("Now write your whole answer again") == "more"      # the user's own words


def _calls(tmp_path, replies, asked):
    """One Code turn of the real agent: a reply is words, or (tool, arguments)."""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_p.py").write_text("def test_x():\n    assert True\n")
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    (tmp_path / "price.py").write_text("def total(a):\n    return sum(a)\n")
    a, ev = _run(tmp_path, [])
    a.profile, seq = "code", list(replies)

    def fake(base, key, body, stream):
        r = seq.pop(0) if len(seq) > 1 else seq[0]
        msg = {"role": "assistant", "content": r} if isinstance(r, str) else {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{len(seq)}", "type": "function", "function": {"name": r[0], "arguments": json.dumps(r[1])}}]}
        return {"choices": [{"message": msg, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    a.send(asked)
    return a, ev


@pytest.mark.parametrize("asked,tests,last,note", [
    ("Fix the rounding in price.py, the total is wrong", "", "The tests pass.", "have not run anything that checks them"),
    ("Change price.py and mind the failing check", "tests/nope.py", "That failure is expected.", "The last check after your change failed")])
def test_a_check_asked_for_after_the_answer_does_not_cost_the_answer(tmp_path, monkeypatch, asked, tests, last, note):
    monkeypatch.setenv("MH_VERIFY_FINISH", "1")
    full = "I changed two things: price.py now rounds the total once, and the discount is taken before the tax, not after."
    write = ("write_file", {"path": "price.py", "content": "def total(a):\n    return round(sum(a), 2)\n"})
    run = ("bash", {"command": "python3 -m pytest -q " + (tests or "tests")})
    a, ev = _calls(tmp_path, [write, run, full, last] if tests else [write, full, run, last], asked)
    assert any(note in str(m.get("content")) for m in a.messages if m["role"] == "user"), a.messages[1:]
    said = [x for x in _flow(ev) if x[1]]
    assert said[:3] == [("assistant", full), ("reply_superseded", "more"), ("assistant", last)], said
    saved = [(e["type"], e.get("text") or e.get("kind")) for e in A.events_from_messages(a.messages) if e["type"] in ("assistant", "reply_superseded")]
    assert saved == said


def test_the_terminal_writes_a_long_answer_once(tmp_path):
    from meshpool_harness.agent.tui import Terminal
    out = io.StringIO()
    t = Terminal(print_mode=True, out=out, err=io.StringIO(), interactive=False)
    for e in ({"type": "assistant", "text": "Rome, and the senate", "has_tools": False}, {"type": "reply_continues"},
              {"type": "assistant", "text": "Rome, and the senate led.", "has_tools": False, "whole": True},
              {"type": "reply_trim", "text": "Rome, and the senate led. Note.", "note": " Note."}, {"type": "turn_end"}):
        t.emit(e)
    t.flush_held()
    assert out.getvalue().strip() == "Rome, and the senate led. Note."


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
    assert OF.answer_note(rep) == "Some text on the slides of CFO deck.pptx runs past its box."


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
