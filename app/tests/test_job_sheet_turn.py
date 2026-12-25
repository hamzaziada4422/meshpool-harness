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
