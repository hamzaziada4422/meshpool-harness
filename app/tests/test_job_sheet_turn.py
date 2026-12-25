"""A turn is not over while a file of the job sheet is missing, over its limit, or a decision is open: the agent is sent back once, then the person
is told in plain words. The same for meshpool's own agent and for an outside one, and also when no file was made at all."""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
from engines.review import job as J  # noqa: E402
from meshpool_harness import office_finish as OF  # noqa: E402
from test_job_sheet import deck, doc, file, says  # noqa: E402

ASK = "Prepare a credit memo, a deck of 2 slides and a model on Acme. Should we lend to Acme?"
READ = {"files": [file("document", "credit memo", "a credit memo"), file("deck", "deck", "a deck", (2, "slide", "2 slides", "message")), file("workbook", "model", "a model")],
        "decisions": [{"question": "Lend to Acme?", "options": ["lend", "decline"], "quote": "Should we lend to Acme?", "source": "message"}], "tasks": [], "terms": [], "work": True}


@pytest.fixture(autouse=True)
def gate_on(monkeypatch):
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setenv("MH_LOOK_REVIEWER", "0")


def own(tmp_path, monkeypatch, reader=READ):
    from meshpool_harness.agent import core
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setattr(J, "model", lambda: says(reader))
    (tmp_path / "proj").mkdir()
    a = core.Agent(str(tmp_path / "proj"), mode="auto", profile="work")
    a.emit = lambda e: None
    return a


def answers(a, *replies, makes=lambda n: None):
    seen = []

    def fake(base, key, body, stream):
        seen.append(body)
        makes(len(seen))
        return {"choices": [{"message": {"role": "assistant", "content": replies[min(len(seen), len(replies)) - 1]}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    return seen


def nudges(a):
    return [m["content"] for m in a.messages if m.get("role") == "user" and str(m.get("content", "")).startswith("[meshpool] Before you finish")]


def test_one_of_three_files_is_not_the_end(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    answers(a, "All done, the memo is ready.", makes=lambda n: n == 1 and doc(tmp_path / "proj" / "Credit memo.docx", "Acme makes pumps."))
    final = a.send(ASK)
    first = next(str(m["content"]) for m in a.messages if m.get("role") == "user")
    assert "deck (deck), at most 2 slides" in first and "d1: Lend to Acme?" in first and J.TOOL in first
    assert len(nudges(a)) == 1 and "The deck is not made yet" in nudges(a)[0] and "d1 is not settled" in nudges(a)[0]
    assert "Not finished:" in final and "Deck was not made." in final and "Model was not made." in final and "Lend to Acme?" in final and "Credit memo" not in final.split("Not finished:")[1]
    gate = json.loads((a.dir / "qa.json").read_text())["office_gate"]
    assert gate["passed"] is False and len(gate["missing"]) == 3


def test_no_file_at_all_is_not_the_end_either(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    seen = answers(a, "Here is my view: lend.")
    final = a.send(ASK)
    assert len(seen) == 2 and len(nudges(a)) == 1 and "Credit memo was not made." in final


def test_what_is_made_on_the_second_try_needs_no_word(tmp_path, monkeypatch):
    from openpyxl import Workbook
    a, proj = own(tmp_path, monkeypatch), tmp_path / "proj"

    def make(n):
        if n == 1:
            doc(proj / "Credit memo.docx", "Decline the loan to Acme: debt is 6.1 times profit.")
        if n == 2:
            J.answer(a.dir, "d1", "Decline the loan")
            deck(proj / "Acme deck.pptx", "Decline the loan to Acme", "Debt is 6.1 times profit")
            wb = Workbook()
            wb.active["A1"] = "Debt"
            wb.save(proj / "Acme model.xlsx")
    answers(a, "The files are ready.", makes=make)
    final = a.send(ASK)
    assert "Not finished" not in final and "was not made" not in final
    assert {f["state"] for f in J.load(a.dir)["files"]} == {"made"}


def test_a_small_request_is_left_alone(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    seen = answers(a, "The bank has lent 4m.")
    assert a.send("fix this sentence: the bank have lent 4m") == "The bank has lent 4m." and len(seen) == 1 and J.load(a.dir) is None


def test_a_thank_you_after_unfinished_work_is_not_sent_back(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    seen = answers(a, "Lend.")
    a.send(ASK)
    n = len(seen)
    assert a.send("thanks") == "Lend." and len(seen) == n + 1


@pytest.mark.parametrize("makes_a_file", [True, False])
def test_an_outside_agent_is_held_to_it_too(tmp_path, makes_a_file):
    chat, proj, asked = tmp_path / "chat", tmp_path / "proj", []
    proj.mkdir()
    t0 = time.time() - 1
    J.begin(chat, [ASK], proj, says(READ))
    if makes_a_file:
        doc(proj / "Credit memo.docx", "Acme makes pumps.")
    note = OF.run(proj, t0, asked.append, chat, request=ASK)
    assert len(asked) == 1 and asked[0].startswith("[meshpool] Before you finish") and "The deck is not made yet" in asked[0]
    assert note.count("was not made") == (2 if makes_a_file else 3)


def test_a_deck_that_is_too_long_is_told_once_with_its_number(tmp_path):
    chat, proj, asked = tmp_path / "chat", tmp_path / "proj", []
    proj.mkdir()
    J.begin(chat, ["A deck of 2 slides on Acme"], proj, says({"files": [READ["files"][1]]}))
    deck(proj / "Acme.pptx", *"Pumps Prices Peers".split())
    note = OF.run(proj, time.time() - 5, asked.append, chat, request="A deck of 2 slides on Acme")
    assert sum(m.count("has 3 slides") for m in asked) == 1 and note.count("Acme.pptx") == 1 and "3 slides" in note


@pytest.mark.parametrize("read", [
    {"files": [{"kind": "email", "what": "email to the landlord", "quote": "email to the landlord", "source": "message", "limits": []}]},
    {"files": [], "decisions": READ["decisions"]},
    {"files": [{"kind": "document", "what": "paragraph", "quote": "a paragraph", "source": "message", "limits": [], "optional": True}]},
])
def test_what_the_reply_itself_may_give_is_not_missing(tmp_path, read):
    chat, asked = tmp_path / "chat", []
    msg = "Draft the email to the landlord with a paragraph on it. Should we lend to Acme?"
    J.begin(chat, [msg], tmp_path, says(read))
    assert J.load(chat) and OF.run(tmp_path, time.time() - 1, asked.append, chat, request=msg) == "" and not asked


def test_a_decision_the_file_gives_is_never_called_unanswered(tmp_path):
    chat = tmp_path / "chat"
    msg = "A memo: which bid should we take for the plant, Northwind or Eastgate?"
    J.begin(chat, [msg], tmp_path, says({"files": [file("document", "memo", "A memo")], "decisions": [
        {"question": "Which bid for the plant do we take?", "options": ["Northwind", "Eastgate"], "quote": "which bid should we take", "source": "message"}]}))
    doc(tmp_path / "Memo.docx", "We take the Eastgate bid for the plant because it is cash.")
    asked = []
    assert OF.run(tmp_path, time.time() - 5, asked.append, chat, request=msg) == ""
    assert len(asked) == 1 and "d1 is not settled" in asked[0]


# ---------------------------------------------------------------- the tool that settles a decision
def test_the_agent_settles_a_decision_with_a_tool(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(S._CALL, "chat", "c1", raising=False)
    J.begin("c1", [ASK], tmp_path, says(READ))
    text, failed = S.settle_decision("d1", "Lend 30m, not 40m", ["Cash covers interest 1.6 times"], "Loses 12m", ["Security over the site"])
    assert not failed and "Lend 30m" in text and J.load("c1")["decisions"][0]["worst"] == "Loses 12m"
    text, failed = S.settle_decision("d9", "Lend")
    assert failed and "d1: Lend to Acme?" in text
    monkeypatch.setattr(S._CALL, "chat", "c2", raising=False)
    assert S.settle_decision("d1", "Lend")[1]


def test_the_tool_is_there_for_outside_agents_and_listed_for_meshpools_own_when_it_is_needed():
    from meshpool_harness.agent import office_mcp_server as S
    from meshpool_harness.agent import toolset as TS
    assert J.TOOL in S.tools()

    class A:
        _tools_for = {"make_document"}
    a, s = A(), {**J._new(), "files": [{"kind": "deck", "what": "deck", "state": "asked"}], "decisions": [{"id": "d1"}]}
    TS.for_sheet(a, s)
    assert {"make_document", "make_deck", J.TOOL} <= a._tools_for
    b = A()
    TS.for_sheet(b, {**s, "now": False})
    assert b._tools_for == {"make_document"}


# ---------------------------------------------------------------- every place that used to guess reads the sheet
def test_a_limit_only_a_reader_understands_reaches_the_deck_tool_and_its_engine(tmp_path, monkeypatch):
    from engines.forge import brief as B
    from meshpool_harness import config as C
    from meshpool_harness.agent import office_mcp_server as S
    from meshpool_harness.agent import tidy as TD
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    msg = "A pitchbook on Acme, seven at the very outside"
    J.begin("c1", [msg], tmp_path, says({"files": [file("deck", "pitchbook", "A pitchbook on Acme", (7, "slide", "seven at the very outside", "message"))]}))
    seen = {}
    monkeypatch.setattr(S, "_engine", lambda kind, request, files, save_as=None: (seen.update(request=request) or "ok", False))
    monkeypatch.setattr(S._CALL, "chat", "c1", raising=False)
    monkeypatch.setattr(S._CALL, "asked", msg, raising=False)
    S.make_deck("Pitchbook on Acme for its owners: why sell now, what it may fetch and how the sale would run", slides=15, brief_ok=True)
    assert B.slide_count(seen["request"]) == 7
    monkeypatch.setenv("MH_CHAT_ID", "c1")
    assert B.of_sheet(None, msg).n == 7
    assert ".pptx" in TD.asked(["seven at the very outside", *TD.on_sheet("c1")])[0]


def test_an_outside_agent_gets_the_same_note_with_its_message(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness.ui.agent_api import Session
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(J, "model", lambda: says(READ))

    class S:
        id, workdir, plan, harness, kind = "c1", str(tmp_path), False, {"type": "acp"}, "work"
        events = [{"type": "user", "text": "Hello"}, {"type": "user", "text": ASK}]

        def _goal_mode(self):
            return "chat"
    note = Session._brief_note(S(), ASK)
    assert note == J.note(J.load("c1")) and "d1: Lend to Acme?" in note
    S.harness = {"type": "meshpool"}                                   # its own agent gets it in core.Agent.send, once
    assert Session._brief_note(S(), ASK) == ""


def test_a_model_that_is_away_holds_nobody_up(tmp_path):
    """The reader's call was one that waits for an outage to end: 90 s for a call nobody needs. The address here is a dead one."""
    ask, t0 = J.live_model(), time.time()
    note = J.begin(tmp_path / "chat", [ASK], tmp_path, ask)
    assert ask and time.time() - t0 < 10 and J.load(tmp_path / "chat")["from"] == "code" and "at most 2 slides" in note


# ---------------------------------------------------------------- with several files only the job sheet speaks
RATE = "Ruth wants 10% instead of 9% for the discount rate. Update whatever that touches."
NEW_RATE = {"files": [], "decisions": [], "tasks": [], "terms": [{"id": "k1", "what": "discount rate", "value": "10%", "quote": "10% instead of 9% for the discount rate", "source": "message"}], "work": True}
AT_NINE = {**READ, "terms": [{"what": "discount rate for the loan", "value": "9%", "quote": "at 9%", "source": "message"}]}


def last(a):
    return next(str(m["content"]) for m in reversed(a.messages) if m.get("role") == "user" and not str(m["content"]).startswith("[meshpool]"))


def three_files(proj):
    from openpyxl import Workbook
    doc(proj / "Credit memo.docx", "Decline the loan to Acme: debt is 6.1 times profit.")
    deck(proj / "Acme deck.pptx", "Decline the loan to Acme", "Debt is 6.1 times profit")
    wb = Workbook()
    wb.active["A1"] = "Debt"
    wb.save(proj / "Acme model.xlsx")


def made_at_nine(tmp_path, monkeypatch):
    """A chat whose three files are there, worked out at 9%."""
    from meshpool_harness.agent import core
    a, proj = own(tmp_path, monkeypatch, AT_NINE), tmp_path / "proj"
    monkeypatch.setattr(core.Agent, "deck_in_chat", lambda self: str(proj / "Acme deck.pptx") if (proj / "Acme deck.pptx").is_file() else "")

    def make(n):
        if n == 1:
            three_files(proj)
            J.answer(a.dir, "d1", "Decline the loan")
    answers(a, "The files are ready.", makes=make)
    a.send(ASK.replace("on Acme.", "on Acme at 9%."))
    assert {f["state"] for f in J.load(a.dir)["files"]} == {"made"}
    return a, proj


def test_with_several_files_no_other_note_says_how_to_begin(tmp_path, monkeypatch):
    from meshpool_harness import chat_text as CHAT
    note = CHAT.file_note(["presentation", "document", "spreadsheet"], ASK)
    assert "Call make_deck at once" in note
    a = own(tmp_path, monkeypatch)
    answers(a, "Done.")
    a.send(ASK + note)
    said = last(a)
    assert "Call make_deck at once" not in said and "This message asks for" not in said
    how = said.split("How to work from it")[1]
    assert 0 < how.index("The model first") < how.index("settle each decision") < how.index("Then the pages")
    assert said.index("- model (workbook)") < said.index("- credit memo (document)") < said.index("- deck (deck)")


def test_with_one_file_the_note_of_its_kind_stays(tmp_path, monkeypatch):
    from meshpool_harness import chat_text as CHAT
    a = own(tmp_path, monkeypatch, {"files": [READ["files"][1]]})
    answers(a, "Done.")
    a.send("A deck of 2 slides on Acme" + CHAT.file_note(["presentation"], "A deck of 2 slides on Acme"))
    assert "Call make_deck at once" in last(a)


@pytest.mark.parametrize("reader", [True, False])
def test_a_new_rate_goes_to_the_workbook_first_and_then_to_every_file(tmp_path, monkeypatch, reader):
    from meshpool_harness import deck_state as DS
    a, _ = made_at_nine(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda: says(NEW_RATE) if reader else None)
    answers(a, "I noted the new rate.")
    final = a.send(RATE)
    said = last(a)
    assert DS.HINT not in said and DS.HEAD not in said
    assert said.index("workbook first") < said.index("each decision again") < said.index("every other file")
    assert all(x in said for x in ("Acme model.xlsx", "Credit memo.docx", "Acme deck.pptx"))
    if reader:
        assert "discount rate: 10%" in said and "says 10%" in said and [t["value"] for t in J.load(a.dir)["terms"]] == ["10%"]
        assert len(nudges(a)) == 1 and nudges(a)[0].index("Acme model.xlsx") < nudges(a)[0].index("Credit memo.docx")
        assert final.count("was not updated to your last change") == 3


def test_files_brought_up_to_date_need_no_word(tmp_path, monkeypatch):
    a, proj = made_at_nine(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda: says(NEW_RATE))
    answers(a, "It is all at 10% now.", makes=lambda n: n == 1 and three_files(proj))
    assert "not updated" not in a.send(RATE) and not nudges(a)
    assert {f["state"] for f in J.load(a.dir)["files"]} == {"made"}


def test_a_message_about_the_slides_alone_keeps_the_note_of_the_deck(tmp_path, monkeypatch):
    from meshpool_harness import deck_state as DS
    a, _ = made_at_nine(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda: says({"files": [{**file("deck", "deck", "the second slide"), "id": "f2"}]}))
    answers(a, "Done.")
    a.send("Make the second slide less busy")
    assert DS.HEAD in last(a) and J.HEAD not in last(a) and not nudges(a)


def test_an_outside_agent_hears_only_the_job_sheet_too(tmp_path, monkeypatch):
    from meshpool_harness import capabilities as CAP
    from meshpool_harness import config as C
    from meshpool_harness import deck_state as DS
    from meshpool_harness.ui.agent_api import Session
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    monkeypatch.setattr(J, "model", lambda: says(READ))

    class S:
        id, workdir, plan, harness, kind = "c1", str(tmp_path), False, {"type": "acp", "id": "x"}, "work"
        events = [{"type": "user", "text": ASK}]
        _brief_note, _file_notes = Session._brief_note, Session._file_notes

        def _goal_mode(self):
            return "chat"

        def _deck_followup(self, text):
            return DS.note(str(tmp_path / "Acme deck.pptx"), tmp_path, text)
    said = S()._file_notes(ASK, ["presentation", "document", "spreadsheet"], False, ASK)
    assert J.HEAD in said and DS.HEAD not in said and "The user asks for" not in said and "call make_deck straight away" not in said
    assert "Never search the disk" in said and not DS.says_change(J.note(J.load("c1"), again=True))      # the rules for working stay; the sheet does not lift the slide guard
    monkeypatch.setattr(J, "model", lambda: says({"files": [READ["files"][1]]}))
    J.home("c1").joinpath("job.json").unlink()
    said = S()._file_notes("A deck of 2 slides", ["presentation"], False, "A deck of 2 slides")
    assert DS.HEAD in said and CAP.note(["presentation"], S.harness, asked="A deck of 2 slides") in said and "call make_deck straight away" in said


def test_what_is_missing_and_what_is_wrong_are_one_message_that_agrees_with_itself(tmp_path):
    """A run of the whole app: "change nothing else ... then write your answer" came first, and "the memo is not made yet" after it."""
    chat, proj, asked = tmp_path / "chat", tmp_path / "proj", []
    proj.mkdir()
    J.begin(chat, [ASK], proj, says(READ))
    deck(proj / "Acme.pptx", *"Pumps Prices Peers".split())
    wb = __import__("openpyxl").Workbook()
    wb.active["A1"], wb.active["B1"] = "Debt", "=1/0"
    wb.save(proj / "Acme model.xlsx")
    OF.run(proj, time.time() - 5, asked.append, chat, request=ASK)
    m = asked[0]
    assert len(asked) == 1 and m.startswith("[meshpool] Before you finish") and m.count("Before you finish") == 1
    assert 0 < m.index("The credit memo is not made yet") < m.index("Acme model.xlsx:") < m.index("Then write your whole answer again")
    assert "Change nothing else in these files." in m
