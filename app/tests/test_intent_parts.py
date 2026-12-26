"""The parts behind tests/test_intent_weak_models.py, one by one: a sloppy call read for what it means (core/callfix.py),
the last change taken back by the model (agent/undo_tool.py), and
the reply's language (replytext.py)."""
import json

import pytest

from meshpool_harness.agent import core, undo_tool
from meshpool_harness.core import callfix as CF
from meshpool_harness.replytext import wrong_language

TOOLS = CF.params_of([{"type": "function", "function": {"name": "exec_command", "parameters": {"type": "object", "properties": {
    "cmd": {"type": "string"}, "timeout_ms": {"type": "integer"}, "login": {"type": "boolean"}}, "required": ["cmd"]}}},
    {"type": "function", "function": {"name": "read_file", "parameters": {"type": "object", "properties": {
        "path": {"type": "string"}, "limit": {"type": "integer"}}, "required": ["path"]}}}])


@pytest.mark.parametrize("name,raw,want", [
    ("bash", '{"command": "ls"}', ("exec_command", {"cmd": "ls"})),
    ("exec_command", "{'cmd': 'ls', 'login': True,}", ("exec_command", {"cmd": "ls", "login": True})),
    ("exec_command", '```json\n{"cmd": "ls"}\n```', ("exec_command", {"cmd": "ls"})),
    ("ReadFile", '{"file_path": "a.txt", "limit": 5}', ("read_file", {"path": "a.txt", "limit": 5})),
])
def test_a_sloppy_call_is_the_call_it_means(name, raw, want):
    got = CF.understand(name, raw, TOOLS)
    assert (got[0], json.loads(got[1])) == want


def test_a_right_call_is_left_as_it_is_and_an_unknown_one_names_the_tools():
    raw = '{"cmd": "echo \'{a: 1,}\'"}'
    assert CF.understand("exec_command", raw, TOOLS) == ("exec_command", raw)
    assert CF.understand("send_fax", "{}", TOOLS)[0] == "send_fax"
    assert "exec_command" in CF.unknown_tool("send_fax", TOOLS)


# ---------- the last change taken back --------------------------------------------------------------------------------------
@pytest.fixture
def agent(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    from meshpool_harness.checkpoints import Checkpoints
    root = tmp_path / "proj"
    root.mkdir()
    (root / "plan.md").write_text("one\n")

    def make(replies, mode="edits", approve=None):
        a = core.Agent(str(root), mode=mode, approve=approve or (lambda name, *x, **k: a.asked_for.append(name) or ("yes", "")))
        a.asked_for = []
        a.checkpoint = Checkpoints(str(root), tmp_path / "store", mode="journal")
        a.seen = []

        def post(base, key, body, stream):
            a.seen.append([t["function"]["name"] for t in body.get("tools") or []])
            return {"choices": [{"message": replies.pop(0), "finish_reason": "stop"}], "usage": {}}, False
        a._post = post
        return a, root
    return make


def _turn(a, text):
    a.checkpoint.begin_turn(text)
    out = a.send(text)
    a.checkpoint.end_turn()
    return out


def _do(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"id": "c", "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}]}


OK = {"role": "assistant", "content": "Done, it is as you asked."}


def _change(a):
    return [_do("write_file", path="new.txt", content="n"), _do("bash", command="echo two > plan.md"), OK]


def test_undo_is_offered_after_a_change_and_puts_every_file_back(agent):
    say = _change(None) + [_do(undo_tool.NAME), OK]
    a, root = agent(say)
    _turn(a, "write new.txt and change plan.md")
    assert undo_tool.NAME not in a.seen[0] and (root / "plan.md").read_text() == "two\n"
    _turn(a, "undo that")
    assert undo_tool.NAME in a.seen[-1]
    assert (root / "plan.md").read_text() == "one\n" and not (root / "new.txt").exists()
    assert [m["content"] for m in a.messages if m["role"] == "tool"][-1].count("\n- ") == 2
    assert undo_tool.NAME not in a.asked_for                  # Accept edits: a write in the folder that can be undone


def test_undo_leaves_what_the_person_changed_since(agent):
    a, root = agent(_change(None) + [_do(undo_tool.NAME), OK])
    _turn(a, "write new.txt and change plan.md")
    (root / "plan.md").write_text("mine\n")
    _turn(a, "undo that")
    assert (root / "plan.md").read_text() == "mine\n" and not (root / "new.txt").exists()


def test_undo_twice_goes_back_two_changes(agent):
    a, root = agent([_do("bash", command="echo two > plan.md"), OK, _do("bash", command="echo three > plan.md"), OK,
                     _do(undo_tool.NAME), OK, _do(undo_tool.NAME), OK])
    for t, want in (("set plan.md to two", "two\n"), ("set plan.md to three", "three\n"), ("undo that", "two\n"),
                    ("undo the one before too", "one\n")):
        _turn(a, t)
        assert (root / "plan.md").read_text() == want, t


def test_undo_is_asked_about_where_writes_are(agent, monkeypatch):
    """Ask mode without the sandbox asks before a write, and so before this."""
    asked = []
    monkeypatch.setattr(core, "_sandbox_auto_on", lambda: False)
    a, root = agent(_change(None) + [_do(undo_tool.NAME), OK], mode="ask",
                    approve=lambda *x, **k: (asked.append((x, k)), ("no", "") if "Take back" in str(x) else ("yes", ""))[1])
    _turn(a, "write new.txt and change plan.md")
    n = len(asked)
    _turn(a, "undo that")
    assert len(asked) == n + 1 and "Take back the last change" in str(asked[-1])
    assert (root / "plan.md").read_text() == "two\n"          # the answer was no


# ---------- the reply's language ----------------------------------------------------------------------------------------------
ES = "He añadido la fila del total a la hoja y también he revisado que los números de las ventas son correctos."
EN = "I have added the total row to the sheet, and I checked that the numbers of the sales are right."


@pytest.mark.parametrize("asked,reply,wrong", [
    (["Please add a total row to the sheet that I sent to you"], ES, True),
    (["Bitte füge eine Summenzeile in die Tabelle ein, die ich dir für den Bericht geschickt habe"], EN, True),
    (["Please add a total row to the sheet that I sent to you"], EN, False),
    (["Translate the letter that I sent to you into the language of the client"], ES, False),
    (["Write the letter for the bank in Spanish, and keep it to a page"], ES, False),
    (["add a total"], ES, False),
])
def test_a_reply_in_another_language_of_the_same_letters_is_noticed(asked, reply, wrong):
    assert bool(wrong_language(asked, reply)) is wrong
