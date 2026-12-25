"""The parts behind tests/test_intent_weak_models.py, one by one: a sloppy call read for what it means (core/callfix.py),
the list of things a message asks for (agent/asked.py), the last change taken back by the model (agent/undo_tool.py), and
the reply's language (replytext.py)."""
import json

import pytest

from meshpool_harness.agent import asked as A
from meshpool_harness.agent import core, intent, undo_tool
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


@pytest.mark.parametrize("text,n", [
    ("Write a letter to the bank, a budget and a checklist for the move, as text files", 3),
    ("I need 3 files: letter, budget, checklist", 3),
    ("1. Copy notes.txt to backup.txt\n2. Write a summary of the notes", 2),
    ("محتاج خطاب للبنك وميزانية وقائمة مهام", 3),
    ("Plan a trip to Luxor: itinerary, packing list and costs", 3),
    ("make a report about cats and dogs", 0),
    ("make it short, clear and friendly", 0),
    ("make a table. Columns: name, age and city", 0),
    ("Page one answers: acquire, partner or walk away, and why", 0),
    ("what is the difference between a letter, a memo and a note?", 0),
    ("put sales.xlsx and costs.xlsx in one workbook", 0),
    ("I went to the shop, the bank and the school", 0),
])
def test_only_a_list_of_things_is_a_list(text, n):
    assert len(A.split(text)) == n, A.split(text)


def test_the_list_ticks_what_is_there_and_opens_again_when_it_is_taken_back(tmp_path):
    a = A.Asked()
    a.hear("Write a letter to the bank, a budget and a checklist", 1)
    (tmp_path / "budget.txt").write_text("x")
    a.saw(["budget.txt"])
    assert [i["done"] for i in a.public()] == [False, True, False]
    a = A.Asked.load(json.loads(json.dumps(a.dump())))
    assert "Done: a budget" in a.hear("go on", 5) and len(a.open()) == 2
    a.heard("I left the letter out because I do not know which bank. Checklist done.", asked_again=True)
    assert [i["why"] for i in a.open()] == [True, True]          # both have an answer, and a word is no checklist
    (tmp_path / "budget.txt").unlink()
    a.undone(tmp_path)
    assert not a.public()[1]["done"]
    a.undone(tmp_path, 1)
    assert a.public() == []


def test_a_list_that_is_all_there_makes_room_at_the_next_message():
    a = A.Asked()
    a.hear("Write a letter to the bank and a budget", 1)
    a.saw(["letter.txt", "budget.txt"])
    assert [i["done"] for i in a.public()] == [True, True]
    assert a.hear("thanks, make the letter shorter", 5) == "" and a.public() == []


@pytest.mark.parametrize("text,yes", [
    ("Sure! I'll add the total row now.", True), ("Working on it.", True), ("Give me a minute.", True),
    ("سأضيف الصف الآن.", True), ("Let me know if you want more.", False), ("The total is 45.", False),
    ("I'll need the bank's name. Which one is it?", False), ("هذا هو المجموع.", False),
    ("I can make it if you send the file.", False), ("هعمل الجدول حالا.", True), ("Running this now:", True),
    ("تحتاج المهمة ساعة واحدة في سنة كاملة.", False), ("هدف الشركة هو النمو.", False), ("سألت العميل عن السعر.", False),
    ("And so she knew: I will always remember the sea.", False), ("Hi mum, I'll be late tonight.", False),
])
def test_a_promise_is_told_from_an_answer(text, yes):
    assert intent.says_it_will(text) is yes


def _tried(root, asked, calls):
    """The note for a turn that changed report.xlsx, in a folder that has the other files too."""
    class Ag:
        messages = [{"role": "user", "content": asked}] + [{"role": "assistant", "tool_calls": [
            {"function": {"name": "bash", "arguments": json.dumps({"command": c})}}]} for c in calls]
    Ag.root = str(root)
    return intent._other_file(Ag(), {"msg0": 0}, asked, ["report.xlsx"], [])


def test_only_a_file_of_the_same_kind_that_was_never_touched_is_the_wrong_file(tmp_path):
    for f in ("report.xlsx", "costs.xlsx", "notes.txt"):
        (tmp_path / f).write_text("x")
    assert "names costs.xlsx" in _tried(tmp_path, "add a total row to costs.xlsx", ["edit report.xlsx"])
    assert not _tried(tmp_path, "put the numbers of costs.xlsx in the summary", ["read costs.xlsx", "edit report.xlsx"])
    assert not _tried(tmp_path, "use notes.txt for the workbook", ["edit report.xlsx"])
    assert not _tried(tmp_path, "add a total row to the report", ["edit report.xlsx"])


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
