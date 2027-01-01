"""Found in use, 1 January 2027, eighth round: a file sent along from an editor. Stand-ins, no network."""
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_finish_recovery import _env  # noqa: E402,F401


@pytest.fixture
def editor(tmp_path, monkeypatch, _env):  # noqa: F811
    """Sends one message as an editor does. Gives the times the model was asked, what it was sent, and what the editor shows."""
    import threading

    from test_finish_recovery import _agent, _say

    from meshpool_harness.agent import acp_server as ACP

    def ask(words, answers, text="def total(x): return sum(x) + 1", name="till.py"):
        a, seen, _, root = _agent(tmp_path, [_say(t) for t in answers])
        (root / name).write_text("def total(x): return sum(x) + 1")
        srv, out, done = ACP.Server.__new__(ACP.Server), [], threading.Event()
        srv.sessions = {"s": {"id": "s", "agent": a, "calls": {}}}
        srv.send = lambda m: (out.append(m), done.set() if "id" in m else None)
        a.emit = lambda ev: srv.on_event("s", ev)
        uri = (root / name).as_uri()
        srv.prompt({"sessionId": "s", "prompt": [{"type": "text", "text": words}, {"type": "resource", "resource": {"uri": uri, "text": text}} if text
                                                 else {"type": "resource_link", "uri": uri}]}, 1)
        assert done.wait(60)
        shown = "".join(m["params"]["update"]["content"]["text"] for m in out if m.get("method") == "session/update"
                        and m["params"]["update"]["sessionUpdate"] == "agent_message_chunk")
        return len(seen), next(str(m["content"]) for m in a.messages if m["role"] == "user"), shown
    return ask


SAID = "Because of the +1 at the end."
UNCHANGED = {False: "No file was changed for this answer.", True: "لم يُغيَّر أي ملف من أجل هذه الإجابة."}


@pytest.mark.parametrize("words", ["why does total add one in", "Is total right?", "لماذا يزيد المجموع واحدًا؟", "Was macht total?",
                                   # a request put as a question: no list of verbs knows them all, so the line stands under each
                                   "Can you take care of the off-by-one in total?", "Könntest du total reparieren?", "Peux-tu corriger total ?",
                                   "هل يمكنك تصحيح المجموع؟", "why does it add one, and could you sort it out?"])
def test_a_question_about_a_file_sent_along_is_answered_once_and_says_nothing_changed(editor, words):
    asked, _, shown = editor(words, [SAID] * 3)
    assert asked == 1 and shown == f"{SAID}\n\n{UNCHANGED[words[-1] == chr(0x61f)]}"


def test_no_line_when_the_answer_asks_back(editor):
    asked, _, shown = editor("Can you sort total out?", ["Shall I take the +1 away?"] * 3)
    assert asked == 1 and shown == "Shall I take the +1 away?"


@pytest.mark.parametrize("words", ["fix total", "why does total add one? Fix it.", "can you remove the +1?", "صحّح المجموع"])
def test_a_change_to_a_file_sent_along_still_needs_a_step(editor, words):
    asked, _, shown = editor(words, ["Done."] * 3)
    assert asked == 2
    first, second, line = shown.split("\n\n")                        # each in a paragraph of its own
    assert first == second == "Done." and len(line) > 10


@pytest.mark.parametrize("name", ["till.py", "Kasse März 100%.py"])
def test_a_file_that_is_only_linked_is_named_by_its_path_and_was_not_read(editor, name):
    asked, sent, _ = editor("why does total add one in", [SAID] * 3, text="", name=name)
    assert asked == 2 and f"/{name})" in sent and "file://" not in sent and "%20" not in sent


@pytest.mark.parametrize("events, want", [
    (["a", "A", "superseded", "b", "B"], "a\n\nb"),
    (["a", "A", "continues", "b", "B"], "ab"),                       # cut off at the model's limit: one sentence
    (["a", "reset", "b", "B"], "a\n\nb"),
    (["a", "A", "line"], "a\n\nA line below."),
    (["line"], "A line below."),
    (["a", "b", "B", "error"], "ab\n\nNo credit.\n")])
def test_what_an_editor_shows_of_two_answers(events, want):
    from meshpool_harness.agent import acp_server as ACP
    srv, out = ACP.Server.__new__(ACP.Server), []
    srv.sessions, srv.send = {"s": {}}, out.append
    for e in events:
        srv.on_event("s", {"superseded": {"type": "reply_superseded"}, "continues": {"type": "reply_continues"}, "reset": {"type": "stream_reset"},
                           "line": {"type": "assistant", "text": "A line below.", "streamed": False, "has_tools": False},
                           "error": {"type": "error", "text": "No credit."}}.get(e) or
                     ({"type": "assistant", "text": e, "streamed": True, "has_tools": False} if e.isupper() else {"type": "text_delta", "text": e}))
    assert "".join(m["params"]["update"]["content"]["text"] for m in out) == want
