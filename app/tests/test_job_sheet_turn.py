"""A turn is not over while a file of the job sheet is missing, over its limit, or a decision is open: the agent is sent back once, then the person
is told in plain words. The same for meshpool's own agent and for an outside one, and also when no file was made at all."""
from __future__ import annotations

import json
import sys
import threading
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
    monkeypatch.setattr(J, "model", lambda: says(READ))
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
    a = own(tmp_path, monkeypatch, {"files": [], "work": False})
    seen = answers(a, "The bank has lent 4m.")
    assert a.send("fix this sentence: the bank have lent 4m") == "The bank has lent 4m." and len(seen) == 1 and not J.judges(J.load(a.dir))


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


def test_a_decision_the_file_gives_is_never_called_unanswered(tmp_path, monkeypatch):
    """Words were matched, and a memo in French or a decision given in the reply was "not answered"."""
    chat = tmp_path / "chat"
    msg = "A memo: which bid should we take for the plant, Northwind or Eastgate?"
    J.begin(chat, [msg], tmp_path, says({"files": [file("document", "memo", "A memo")], "decisions": [
        {"question": "Which bid for the plant do we take?", "options": ["Northwind", "Eastgate"], "quote": "which bid should we take", "source": "message"}]}))
    doc(tmp_path / "Memo.docx", "We take the Eastgate bid for the plant because it is cash.")
    asked = []
    ask = says({}, answered=[{"id": "d1", "answer": "Eastgate", "quote": "We take the Eastgate bid"}])
    monkeypatch.setattr(J, "model", lambda: ask)
    assert OF.run(tmp_path, time.time() - 5, asked.append, chat, request=msg, reply="It is in the memo.") == "" and not asked
    assert J.load(chat)["decisions"][0]["answer"] == "Eastgate" and len(ask.looked) == 1
    J.update(chat, lambda s: s["decisions"][0].update(answer=""))

    def away(system, user):
        raise TimeoutError
    for reader, back in ((says({}), 1), (away, 0), (None, 0)):                # the reader finds no answer; it is away: then nobody claims there is none
        asked.clear()
        monkeypatch.setattr(J, "model", lambda reader=reader: reader)
        note = OF.run(tmp_path, time.time() - 5, asked.append, chat, request=msg, reply="It is in the memo.")
        assert len(asked) == back and ("This is not answered" in note) == bool(back), (reader, note)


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
    ask, seen = says({"files": [file("deck", "pitchbook", "A pitchbook on Acme", (7, "slide", "seven at the very outside", "message"))]}), {}
    monkeypatch.setattr(J, "model", lambda: ask)
    J.begin("c1", [msg], tmp_path, ask)
    monkeypatch.setattr(S, "_engine", lambda kind, request, files, save_as=None: (seen.update(request=request) or "ok", False))
    monkeypatch.setattr(S._CALL, "chat", "c1", raising=False)
    monkeypatch.setattr(S._CALL, "asked", msg, raising=False)
    S.make_deck("Pitchbook on Acme for its owners: why sell now, what it may fetch and how the sale would run", slides=15, brief_ok=True)
    assert B.slide_count(seen["request"]) == 7
    monkeypatch.setenv("MH_CHAT_ID", "c1")
    assert B.of_sheet(None, msg).n == 7
    assert ".pptx" in TD.asked(["seven at the very outside", TD._sheet_of("c1")])[0]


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
    assert ask and time.time() - t0 < 2 and J.load(tmp_path / "chat")["from"] == "code" and "at most 2 slides" in note


# ---------------------------------------------------------------- with several files only the job sheet speaks
RATE = "Ruth wants 10% instead of 9% for the discount rate. Update whatever that touches."
NEW_RATE = {"files": [], "decisions": [], "tasks": [], "terms": [{"id": "k1", "what": "discount rate", "value": "10%", "quote": "10% instead of 9% for the discount rate", "source": "message"}], "work": True}
AT_NINE = {**READ, "terms": [{"what": "discount rate for the loan", "value": "9%", "quote": "at 9%", "source": "message"}]}


def last(a):
    return next(str(m["content"]) for m in reversed(a.messages) if m.get("role") == "user" and not str(m["content"]).startswith("[meshpool]"))


def three_files(proj, rate=9):
    from openpyxl import Workbook
    doc(proj / "Credit memo.docx", f"Decline the loan to Acme: debt is 6.1 times profit at a rate of {rate}%.")
    deck(proj / "Acme deck.pptx", f"Decline the loan to Acme at {rate}%", "Debt is 6.1 times profit")
    wb = Workbook()
    wb.active["A1"], wb.active["B1"] = "Rate", rate / 100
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
    assert "Call make_deck at once" not in said and CHAT.NOTE not in said
    how = said.split("How to work from it")[1]
    assert 0 < how.index("The model first") < how.index("settle each decision") < how.index("Then the pages")
    assert said.index("model (workbook)") < said.index("credit memo (document)") < said.index("deck (deck)")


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
        assert final.count("still has an old value (discount rate for the loan: 9%)") == 3, final       # it used to end there without a word


def test_files_brought_up_to_date_need_no_word(tmp_path, monkeypatch):
    a, proj = made_at_nine(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda: says(NEW_RATE))
    answers(a, "It is all at 10% now.", makes=lambda n: n == 1 and three_files(proj, 10))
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
    assert J.HEAD in said and DS.HEAD not in said and "You can make the file" not in said and "call make_deck straight away" not in said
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


# ---------------------------------------------------------------- the reader works beside the turn, and every message goes through the same door
def slow_reader(answer, seconds):
    def ask(system, user):
        time.sleep(seconds)
        return json.dumps(answer)
    return ask


def test_the_agent_does_not_wait_for_the_reader_and_hears_from_it_at_its_next_step(tmp_path, monkeypatch):
    a, seen = own(tmp_path, monkeypatch), []
    monkeypatch.setattr(J, "model", lambda: slow_reader({**READ, "decisions": []}, 8))
    t0 = time.time()

    def fake(base, key, body, stream):
        seen.append((time.time() - t0, json.dumps(body["messages"], ensure_ascii=False)))
        if len(seen) == 1:
            return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "bash", "arguments": json.dumps({"command": "sleep 9"})}}]}, "finish_reason": "tool_calls"}], "usage": {}}, False
        return {"choices": [{"message": {"role": "assistant", "content": "Here it is."}, "finish_reason": "stop"}], "usage": {}}, False
    a._post = fake
    final = a.send(ASK)
    assert seen[0][0] < 7 and "Code read it, so it may be incomplete" in seen[0][1] and "model (workbook)" not in seen[0][1]
    assert "model (workbook)" in seen[1][1] and "takes the place of any earlier note" in seen[1][1]
    assert len(nudges(a)) == 1 and "Not finished:" in final


def test_stop_ends_a_turn_whose_request_is_still_read(tmp_path, monkeypatch):
    import threading
    a = own(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda: slow_reader(READ, 6))
    monkeypatch.setattr(a, "_post", lambda *x: (time.sleep(0.1), {"choices": [{"message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}], "usage": {}}, False)[1:])
    th = threading.Thread(target=lambda: a.send(ASK), daemon=True)
    t0 = time.time()
    th.start()
    time.sleep(1)
    a.stop()
    th.join(5)
    assert not th.is_alive() and time.time() - t0 < 4 and not J.load(a.dir)["reading"]


def test_what_is_said_while_the_agent_works_reaches_the_sheet(tmp_path, monkeypatch):
    from openpyxl import Workbook
    a, proj = own(tmp_path, monkeypatch), tmp_path / "proj"
    ask = says({**READ, "decisions": []}, {"files": [{"id": "f2", "drop": True, "quote": "skip the deck", "source": "message"}]})
    monkeypatch.setattr(J, "model", lambda: ask)

    def make(n):
        if n == 1:
            a.steer("Actually skip the deck, I don't need it")
            doc(proj / "Credit memo.docx", "Acme makes pumps.")
            Workbook().save(proj / "Acme model.xlsx")
    answers(a, "Working on it.", "The memo and the model are ready, no deck as you said.", makes=make)
    final = a.send(ASK.split(" Should")[0])
    assert len(ask.seen) == 2 and [f["state"] for f in J.load(a.dir)["files"]] == ["made", "dropped", "made"] and not nudges(a) and "Not finished" not in final and "was not made" not in final


def test_a_thank_you_in_the_middle_does_not_end_the_work(tmp_path):
    chat = tmp_path / "chat"
    J.begin(chat, [ASK], tmp_path, says(READ))
    J.begin(chat, [ASK, "thanks"], tmp_path, says(READ), during=True)
    assert J.judges(J.load(chat))
    J.begin(chat, [ASK, "thanks", "thanks"], tmp_path, says(READ))
    assert not J.judges(J.load(chat))


@pytest.mark.parametrize("msg", ["stop", "thanks, that's all for today", "skip the deck", "What does DSCR mean?", "Laisse tomber la pr\u00e9sentation", "\u062a\u0648\u0642\u0641"])
def test_without_a_reader_no_message_holds_a_turn_open(tmp_path, msg):
    chat, asked = tmp_path / "chat", []
    J.begin(chat, [ASK], tmp_path, says(READ))
    J.begin(chat, [ASK, msg], tmp_path, None)
    assert OF.run(tmp_path, time.time() - 1, asked.append, chat, request=msg, reply="Fine.") == "" and not asked


def test_an_agent_that_asks_the_person_first_ends_with_its_question(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    monkeypatch.setattr(J, "model", lambda ask=says(READ, waits="Which Acme do you mean, Acme Pumps or Acme Foods?"): ask)
    seen = answers(a, "Which Acme do you mean, Acme Pumps or Acme Foods?")
    assert a.send(ASK) == "Which Acme do you mean, Acme Pumps or Acme Foods?" and len(seen) == 1


def test_a_reader_that_hangs_at_the_end_holds_the_whole_turn_once(tmp_path, monkeypatch):
    a = own(tmp_path, monkeypatch)
    calls, gate = [], []

    def ask(system, user):
        if system == J.ANSWERED:
            calls.append(1)
            time.sleep(30)
        return json.dumps(READ)
    monkeypatch.setattr(J, "model", lambda: ask)
    monkeypatch.setattr(J, "LOOK_S", 0.6)
    monkeypatch.setattr(J, "missing", lambda *a, _=J.missing, **k: gate.append(a[4]) or _(*a, **k))
    answers(a, "The memo is ready.", makes=lambda n: n == 1 and doc(tmp_path / "proj" / "Credit memo.docx", "Acme"))
    final = a.send(ASK)
    assert gate[0] == 0.6 and gate[1] < 0.1 and len(calls) == 1              # both looks of one turn share the time
    assert "Deck was not made." in final and "Lend to Acme" not in final


def test_a_short_request_that_leads_to_a_file_is_held_to_its_length(tmp_path, monkeypatch):
    from test_job_sheet import pages
    a, msg = own(tmp_path, monkeypatch), "Une note sur Acme, une page"
    ask = says({"lang": "fr", "files": [file("document", "note", "Une note sur Acme", (1, "page", "une page", "message"))]})
    monkeypatch.setattr(J, "model", lambda: ask)
    seen = answers(a, "La note est faite.", makes=lambda n: n == 1 and pages(tmp_path / "proj" / "Note Acme.docx", 3))
    final = a.send(msg)
    assert len(ask.seen) == 1 and len(seen) == 2 and "une page" not in final and "3 pages" in final and "Note Acme.docx" in final


def test_the_tool_that_closes_a_line_is_there_when_the_agent_is_sent_back(tmp_path, monkeypatch):
    a, got = own(tmp_path, monkeypatch), json.dumps({"files": [file("document", "memo on Acme", "Write a memo on Acme")]})
    monkeypatch.setattr(J, "model", lambda: lambda system, user: time.sleep(0.8) or ("{}" if system == J.ANSWERED else got))       # it comes after the first step has its tools
    seen = answers(a, "Here is my view.", makes=lambda n: time.sleep(1.5 * (n == 1)))
    assert "Memo on Acme was not made." in a.send("Write a memo on Acme")
    assert len(seen) == 2 and "why_not" in nudges(a)[0] and "settle_decision" in {*(a._tools_for or ()), *a._tools_found}


@pytest.mark.parametrize("msg,lines,want", [
    ("Write a note on Acme", [file("document", "note on Acme", "Write a note on Acme")], ["Note on Acme was not made."]),
    ("Pr\u00e9pare la note de cr\u00e9dit et le classeur sur Acme", [file("document", "note de cr\u00e9dit", "la note de cr\u00e9dit"), file("workbook", "classeur", "le classeur sur Acme")], ["Pas termin\u00e9 :", "Pas encore fait : Note de cr\u00e9dit.", "Pas encore fait : Classeur."])])
@pytest.mark.parametrize("slow", [0, 1.5])
def test_an_agent_that_only_answers_does_not_end_as_if_the_file_were_made(tmp_path, monkeypatch, msg, lines, want, slow):
    a = own(tmp_path, monkeypatch)
    ask = says({"lang": "fr" if "la note" in msg else "en", "files": lines})
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    monkeypatch.setattr(J, "model", lambda: lambda s, u: time.sleep(slow) or ask(s, u))
    seen = answers(a, "Acme makes pumps and is doing well.")
    final = a.send(msg)
    assert len(seen) == 2 and len(ask.seen) == 1 and all(x in final for x in want), final      # also when the agent is done before the reader


def test_the_first_word_on_a_haiku_comes_as_fast_as_without_a_reader(tmp_path, monkeypatch):
    first, done = {}, []
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    monkeypatch.setattr(J, "LOOK_S", 0.7)
    for i, reader in enumerate([None, None, "hangs", None, "hangs", None, "hangs"]):
        (tmp_path / str(i)).mkdir()
        a, at = own(tmp_path / str(i), monkeypatch), []
        monkeypatch.setattr(J, "model", lambda: (lambda s, u: time.sleep(20)) if reader else None)
        seen = answers(a, "Fine, here it is.", makes=lambda n: at.append(time.monotonic()))
        t = time.monotonic()
        assert a.send("write a haiku about audits") == "Fine, here it is." and len(seen) == 1
        if i:                                                       # the first one loads the program
            first.setdefault(reader, []).append(at[0] - t)
        done.append(time.monotonic() - at[0])
    assert min(first["hangs"]) < min(first[None]) + 0.2, first
    assert done[2] < 0.7 + done[1] + 1                              # the ending waits its seconds, once


def test_the_person_is_told_in_the_language_of_the_request(tmp_path):
    chat, msg = tmp_path / "chat", "Une note de cr\u00e9dit sur Valmont"
    J.begin(chat, [msg], tmp_path, says({"lang": "fr", "files": [file("document", "note de cr\u00e9dit", "Une note de cr\u00e9dit")]}))
    assert OF.run(tmp_path, time.time() - 1, lambda m: "Voici mon avis.", chat, request=msg, reply="Voici.") == "Pas encore fait : Note de cr\u00e9dit."


def test_an_outside_agent_hears_what_was_read_with_its_next_tool_result(tmp_path, monkeypatch):
    from meshpool_harness import config as C
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(C, "runs_dir", lambda: tmp_path)
    J.begin("c1", [ASK], tmp_path, slow_reader(READ, 0.8))
    call = S._as_mcp(lambda: ("Read.", False), {})
    monkeypatch.setenv("MESHPOOL_ASKED_FILE", str(tmp_path / "asked.txt"))
    assert call(_chat="c1") == "Read."
    time.sleep(1.2)
    late = call(_chat="c1")
    assert late.startswith("Read.") and "deck (deck), at most 2 slides" in late and call(_chat="c1") == "Read."


# ---- a line is closed with a reason -------------------------------------------------------------------------------------------
def tool(a, *args, **kw):
    """The tool as an agent calls it in this chat."""
    from meshpool_harness.agent import office_mcp_server as S
    was, S._scope = S._scope, lambda: a.dir
    try:
        return S.settle_decision(*args, **kw)
    finally:
        S._scope = was


def test_a_file_a_limit_and_a_decision_are_closed_with_a_reason_the_person_reads(tmp_path, monkeypatch):
    a, proj = own(tmp_path, monkeypatch), tmp_path / "proj"
    got = []

    def make(n):
        if n == 1:
            doc(proj / "Credit memo.docx", "Acme makes pumps.")
            deck(proj / "Acme deck.pptx", *"abcd")
        if n == 2:
            got.append(tool(a, "f3", why_not="There are no accounts to build it from."))
            got.append(tool(a, "f2", why_not="The four covenants need a slide each."))
            got.append(tool(a, "d1", why_not="The price is not known yet."))
    answers(a, "All done.", "The memo is ready.", makes=make)
    final = a.send(ASK)
    assert [bad for _, bad in got] == [False] * 3 and len(nudges(a)) == 1 and "why_not" in nudges(a)[0] and "f3" in nudges(a)[0]
    assert "There are no accounts to build it from." in final and "4 slides" in final and "a slide each." in final and "The price is not known yet." in final
    assert "Not finished" not in final
    s = J.load(a.dir)
    assert s["files"][2]["closed"]["file"]["why"] == "There are no accounts to build it from." and s["files"][1]["closed"]["length"]["n"] == 4
    assert json.loads((a.dir / "qa.json").read_text())["office_gate"].get("missing", []) == []


def test_a_file_that_stays_as_it_is_is_closed_too(tmp_path, monkeypatch):
    a, _ = made_at_nine(tmp_path, monkeypatch)
    model = next(f for f in J.load(a.dir)["files"] if f["kind"] == "workbook")
    monkeypatch.setattr(J, "model", lambda: says({"files": [{"id": model["id"], "quote": "Check the interest formula", "source": "message"}], "work": True}))
    got = []
    answers(a, "I checked it.", makes=lambda n: n == 1 and got.append(tool(a, model["id"], why_not="The formula is right as it is, so the model stays.")))
    final = a.send("Check the interest formula in the model, correct it where it is wrong, and tell me what was wrong with it")
    assert not got[0][1], got
    assert "The formula is right as it is, so the model stays." in final and "Not finished" not in final


def test_a_file_closed_with_its_old_value_is_looked_at_once_more_and_the_person_knows(tmp_path, monkeypatch):
    a, _ = made_at_nine(tmp_path, monkeypatch)
    memo = next(f for f in J.load(a.dir)["files"] if f["kind"] == "document")
    monkeypatch.setattr(J, "model", lambda: says(NEW_RATE))
    got = []
    answers(a, "The rate is 10% in the model.", makes=lambda n: n == 1 and got.append(tool(a, memo["id"], why_not="I did not have the time to change it.")))
    final = a.send(RATE)
    assert "still has the old value" in got[0][0] and not got[0][1]
    assert len(nudges(a)) == 1 and "Credit memo.docx" in nudges(a)[0]
    assert "Credit memo.docx still has an old value (discount rate for the loan: 9%). Reason: I did not have the time to change it." in final


@pytest.mark.parametrize("reply", ["Everything else is ready. There was no time for a chart in the memo.", "Done."])
def test_a_closed_line_is_always_told(tmp_path, monkeypatch, reply):
    """It was left out when the letters of the reason stood anywhere in the reply, for something else too."""
    a = own(tmp_path, monkeypatch, {"files": READ["files"][:1]})
    answers(a, reply, makes=lambda n: n == 1 and tool(a, "f1", why_not="There was no time."))
    assert "was not made. Reason: There was no time." in a.send(ASK)


@pytest.mark.parametrize("why", [".", "-", "done", "ready", "Not needed.", "See the reply"])
def test_a_reason_is_a_sentence(tmp_path, monkeypatch, why):
    a = own(tmp_path, monkeypatch, {"files": READ["files"][:1]})
    got = []
    answers(a, "Everything is done.", makes=lambda n: n == 1 and got.append(tool(a, "f1", why_not=why)))
    assert "was not made" in a.send(ASK) and got[0][1] and "one full sentence" in got[0][0]


@pytest.mark.parametrize("said,asked,back", [("Left open", True, 1), ("Approve the loan", True, 0), ("Lend 30m, not 40m", False, 0), ("Declining is right", False, 0)])
def test_the_agents_word_stands_and_the_reader_says_whether_it_is_an_answer(tmp_path, monkeypatch, said, asked, back):
    """The tool refused every answer that named none of the options in their own words, "Approve the loan" for lend or decline too. It takes them now. One
    that names no option is shown to the reader at the end of the turn. A reader errs too: it wiped "Approve the loan" and the person read that nothing
    was answered. So the answer stands, and the doubt is a question beside it, once to the agent and then to the person."""
    want = {"files": READ["files"][:1], "decisions": READ["decisions"]}
    a = own(tmp_path, monkeypatch, want)
    read = says(want, answered=[] if said == "Left open" else [{"id": "d1", "answer": "lend", "quote": said}])
    monkeypatch.setattr(J, "model", lambda: read)
    took = []

    def work(n):
        if n == 1:
            took.append(tool(a, "d1", said))
            doc(a.root / "Credit memo.docx", "Acme makes pumps.")
    seen = answers(a, "Everything is in the folder.", makes=work)
    final = a.send(ASK)
    assert not took[0][1] and len(seen) == 1 + back and any("the agent's answers" in x for x in read.looked) == asked
    assert J.load(a.dir)["decisions"][0]["answer"] == said and "not answered" not in final and (f"\u201c{said}\u201d" in final) == bool(back)


def test_an_answer_given_before_the_reading_is_filed_only_by_the_reader(tmp_path):
    """Two questions in one sentence: "Lend 30m" stood under "Fixed or floating rate?" because code had guessed one question where the reader found two."""
    chat, msg = tmp_path / "chat", "Prepare a memo on Acme. Should we lend or decline, and at a fixed or a floating rate?"
    two = {"files": [file("document", "memo", "a memo on Acme")], "decisions": [{"question": q, "options": o, "quote": msg[24:], "source": "message"} for q, o in
                                                                       (("Fixed or floating rate?", ["fixed", "floating"]), ("Lend to Acme?", ["lend", "decline"]))]}
    J.begin(chat, [msg], tmp_path, slow_reader(two, 0.8))
    guess = J.load(chat)["decisions"]
    assert guess and J.answer(chat, guess[0]["id"], "Lend 30m")["answer"] == "Lend 30m"
    time.sleep(1.2)
    sheet = J.load(chat)
    assert [d["answer"] for d in sheet["decisions"]] == ["", ""] and [x["answer"] for x in sheet["loose"]] == ["Lend 30m"]
    doc(tmp_path / "Memo.docx", "Acme makes pumps.")
    miss = J.missing(J.load(chat), tmp_path, "Done.")                      # no reader for the end: it was answered, only nobody knows which one
    assert not [m for m in miss if m["rule"] == "asked:decision" and m["sure"]]
    sheet = J.load(chat)
    J.missing(sheet, tmp_path, "Done.", says(two, answered=[{"id": sheet["decisions"][1]["id"], "answer": "lend 30m", "quote": "Lend 30m"}]))
    assert [d["answer"] for d in sheet["decisions"]] == ["", "lend 30m"] and sheet["loose"] == []


def test_a_chinese_sentence_is_not_one_word():
    assert not J.small("\u51c6\u5907\u4e00\u4efd\u5173\u4e8eAcme\u7684\u5907\u5fd8\u5f55") and J.small("\u4f60\u597d")


def test_the_app_stops_waiting_when_the_turn_made_nothing(tmp_path, monkeypatch):
    """ "hi" was answered, and the chat stayed busy until the reader was through: 4 s, or 8 s with one that hangs."""
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    slow, done = says({"files": [], "decisions": [], "tasks": [], "terms": [], "work": False}), []

    def ask(system, user):
        time.sleep(1.5)
        done.append(1)
        return slow(system, user)
    (tmp_path / "proj").mkdir()
    J.begin(tmp_path / "chat", ["hi"], tmp_path / "proj", ask)
    t = time.monotonic()
    assert OF.run(tmp_path / "proj", time.time() - 1, lambda m: "never", tmp_path / "chat", request="hi", reply="Hello.") == "" and time.monotonic() - t < 1 and not done
    assert J.wait_for(tmp_path / "chat", 8)["read"] and done          # it went on behind the turn, for the next message


@pytest.mark.parametrize("quote", ["Should we lend or decline?", "the loan"])
def test_what_the_agent_settled_before_the_reader_was_there_stays_settled(tmp_path, monkeypatch, quote):
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    words, go = "Write a memo on the loan. Should we lend or decline?", threading.Event()
    read = says({"files": [], "decisions": [{"question": "Lend?", "options": ["lend", "decline"], "quote": quote, "source": "message"}], "tasks": [], "terms": []})

    def ask(system, user):
        go.wait(5)
        return read(system, user)
    J.begin(tmp_path / "chat", [words], tmp_path, ask)
    d = J.load(tmp_path / "chat")["decisions"][0]
    J.answer(tmp_path / "chat", d["id"], "Lend, with a cap", ["covered 2.1x"])
    go.set()
    s = J.wait_for(tmp_path / "chat", 5)
    assert s["from"] == "model" and [(x["id"], x["question"], x["answer"], x["reasons"]) for x in s["decisions"]] == [(d["id"], "Lend?", "Lend, with a cap", ["covered 2.1x"])]


def test_a_deleted_chat_stays_deleted_while_the_reader_is_at_work(tmp_path, monkeypatch):
    import shutil
    monkeypatch.setattr(J, "READER_AT_ONCE", 0.0)
    read = says(READ)
    J.begin(tmp_path / "chat", [ASK], tmp_path, lambda s, u: time.sleep(0.5) or read(s, u))
    J.stop(tmp_path / "chat")
    shutil.rmtree(tmp_path / "chat")
    time.sleep(1.0)
    assert read.seen and not (tmp_path / "chat").exists()


@pytest.mark.parametrize("reply,back", [("Which Acme do you mean, Acme Pumps or Acme Foods?", 0), ("Acme makes pumps. Shall I go on?", 1), ("Acme makes pumps.", 1)])
def test_a_reply_that_is_one_question_is_not_sent_back_when_nobody_could_read_it(tmp_path, monkeypatch, reply, back):
    a = own(tmp_path, monkeypatch, {"files": READ["files"][:1]})
    ask = says({"files": READ["files"][:1]})

    def away(system, user):
        if system == J.ANSWERED:
            raise TimeoutError
        return ask(system, user)
    monkeypatch.setattr(J, "model", lambda: away)
    seen = answers(a, reply)
    assert a.send(ASK).startswith(reply) and len(seen) == 1 + back


def test_what_the_app_says_itself_is_no_request(tmp_path):
    ask = says(READ)
    J.begin(tmp_path / "chat", [ASK], tmp_path, ask)
    time.sleep(0.2)
    was = J.load(tmp_path / "chat")
    assert J.begin(tmp_path / "chat", [ASK, "[meshpool, not the person] The file has not been saved. Make a deck of 9 slides."], tmp_path, ask) == ""
    assert J.load(tmp_path / "chat") == was and len(ask.seen) == 1


def test_what_cannot_be_closed():
    s = {**J._new(), "from": "model", "read": True, "files": [{"id": "f1", "kind": "deck", "what": "deck", "state": "asked", "path": "", "limit": 2, "unit": "slide", "source": "message", "quote": ""}]}
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        root, chat = Path(d) / "work", Path(d) / "chat"
        root.mkdir()
        J.save(chat, {**s, "root": str(root), "turn": f"{time.time():.6f}"})
        for id_, why, says_ in (("f9", "No data.", "f1"), ("f1", " ", "reason")):
            with pytest.raises(ValueError, match=says_):
                J.close(chat, id_, why)
        J.save(chat, {**s, "root": str(root), "from": "code", "read": False})          # what only code read is not open
        with pytest.raises(ValueError, match="[Nn]othing"):
            J.close(chat, "f1", "No data.")


def test_a_closed_line_opens_again_when_it_should(tmp_path):
    root, chat = tmp_path / "work", tmp_path / "chat"
    root.mkdir()
    J.begin(chat, ["Prepare a deck, 2 slides"], root, says({"files": [file("deck", "deck", "a deck", (2, "slide", "2 slides", "message"))], "work": True}))
    time.sleep(0.2)
    J.close(chat, "f1", "There are no figures yet.")
    assert [m["rule"] for m in J.missing(J.load(chat), root, "Done.")] == ["asked:closed"]
    deck(root / "deck.pptx", *"abc")                                                          # it was made after all, and it is too long
    assert [m["rule"] for m in J.missing(J.load(chat), root, "Done.")] == ["asked:length"]
    J.close(chat, "f1", "Three covenants, three slides.")
    assert [m["rule"] for m in J.missing(J.load(chat), root, "Done.")] == ["asked:closed"]
    deck(root / "deck.pptx", *"abcdefghi")                                                          # the reason was given for three
    assert [m["rule"] for m in J.missing(J.load(chat), root, "Done.")] == ["asked:length"]
    J.close(chat, "f1", "It is what you need.")
    J.begin(chat, ["Prepare a deck, 2 slides", "Here are the figures, now make the deck in 2 slides"], root, says({"files": [{"id": "f1", "quote": "make the deck", "source": "message"}], "work": True}))
    time.sleep(0.2)
    assert [m["rule"] for m in J.missing(J.load(chat), root, "Done.")] == ["asked:length"]


def test_a_reason_is_told_in_its_turn_and_in_the_persons_language(tmp_path):
    root, chat = tmp_path / "work", tmp_path / "chat"
    root.mkdir()
    first = "Pr\u00e9pare une note et une pr\u00e9sentation sur Acme"
    J.begin(chat, [first], root, says({"lang": "fr", "files": [file("document", "note", "une note"), file("deck", "pr\u00e9sentation", "une pr\u00e9sentation")], "work": True}))
    time.sleep(0.2)
    J.close(chat, "f2", "Aucun chiffre n'est disponible.")
    doc(root / "note.docx", "Acme fabrique des pompes.")
    said = J.told(J.missing(J.load(chat), root, "Voici la note."), "fr")
    assert said == "Pas encore fait : Pr\u00e9sentation. Raison : Aucun chiffre n'est disponible."
    assert J.told(J.missing(J.load(chat), root, "Voici la note. Aucun chiffre n'est disponible."), "fr") == said     # whatever the reply says: the same words may be about something else
    J.begin(chat, [first, "Ajoute un paragraphe sur la dette dans la note"], root, says({"lang": "fr", "files": [{"id": "f1", "quote": "la note", "source": "message"}], "work": True}))
    time.sleep(0.2)
    s = J.load(chat)
    assert J.told(J.missing(s, root, "C'est fait."), "fr") == "" and "Aucun chiffre" in J.note(s, True)


# ---- a message added while Pi works -------------------------------------------------------------------------------------------
def test_a_message_added_while_pi_works_reaches_the_sheet_and_pi(tmp_path, monkeypatch):
    """Through the chat itself (Session.send while Pi's turn runs), with a stand-in for Pi's program."""
    from test_ws17_acp import FAKE_PI
    from meshpool_harness.harnesses import pi_rpc
    from meshpool_harness.ui import agent_api as A
    (tmp_path / "proj").mkdir()
    script, log = tmp_path / "fake_pi.py", tmp_path / "pi.jsonl"
    script.write_text(FAKE_PI)
    monkeypatch.setenv("FAKE_PI_LOG", str(log))
    monkeypatch.setattr(pi_rpc, "node_exe", lambda: sys.executable)
    monkeypatch.setattr(pi_rpc, "pi_cli", lambda: script)
    monkeypatch.setattr(J, "model", lambda: ask)
    ask = says({**READ, "decisions": []}, {"files": [{"id": "f2", "drop": True, "quote": "skip the deck", "source": "message"}], "work": True})
    s = A.Session(workdir=str(tmp_path / "proj"), harness="pi", kind="cowork", mode="auto")
    try:
        s.send(ASK + " STREAM")
        for _ in range(200):
            if any(e["type"] == "text_delta" for e in list(s.events)) and (J.load(s.id) or {}).get("read"):
                break
            time.sleep(0.05)
        assert s.send("Actually skip the deck, I don't need it") == {"queued": False, "added": True}
        for _ in range(200):
            if s.state not in A._BUSY and J.load(s.id)["read"]:
                break
            time.sleep(0.05)
        sheet = J.load(s.id)
        assert [f["kind"] for f in J._open(sheet)] == ["document", "workbook"] and sheet["now"]
        assert "f2: deck" in ask.seen[1][0] and len(ask.seen) == 2
        sent = [json.loads(x) for x in log.read_text().splitlines()]
        assert any("skip the deck" in str(x) and "steer" in str(x) for x in sent)
        assert "deck was not made" not in " ".join(str(e.get("text")) for e in s.events).lower()
    finally:
        s.close()
