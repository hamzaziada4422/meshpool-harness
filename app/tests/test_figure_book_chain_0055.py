"""One quantity, one value: a workbook, a memo and a two-slide deck made in a chat, then one input changed, once by message and once in the file as Excel
would. Every figure that hangs on it follows in the memo, the slides and the reply, nothing else moves, and one line lists what changed.

The chat's model and the slides engine's writer are scripts; the tools, the engine and the end of the turn are the real ones."""
import json
import re
import sys
from pathlib import Path

import openpyxl
import pytest
from docx import Document
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.sheets import book as B  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from tests.test_figure_book_wired_0055 import MEMO, NINE, model  # noqa: E402
from tests.test_phase2_routes import OfficeMCP, chat, offline  # noqa: E402, F401

BUILD = "Build a loan model for Harrow Quay, a two-page credit memo and a two-slide deck for the credit committee"
DECK = ("Two slides for the credit committee on the Harrow Quay loan.\nSlide 1: cover by case. DSCR is {{DSCR | Base}} in the base case and {{DSCR | Rents fall 30%}} if rents fall 30%.\n"
        "Slide 2: the loan. Loan amount {{Inputs!B3}}, interest rate {{Interest rate}}, yearly interest {{Scenarios!B4}}, debt service {{Scenarios!B5}}.")


class Slides:
    """The engine's writer: it takes the figures of the request it is given, as a model does."""

    def __init__(self):
        self.asked = ""

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        said = "\n".join(str(m["content"]) for m in messages)
        if "DSCR is" in said:
            self.asked = said
        x = re.search(r"DSCR is ([\d.]+)x in the base case and ([\d.]+)x", self.asked).groups()
        loan = re.search(r"Loan amount (\S+), interest rate (\S+), yearly interest (\S+), debt service (\$[\d.]+m)", self.asked).groups()
        one = {"node": "1", "title": f"Cash flow covers debt service {x[0]}x, but only {x[1]}x if rents fall 30%", "archetype": "chart_takeaway",
               "chart": {"kind": "column", "categories": ["Base", "Rents fall 30%"], "series": [{"name": "DSCR, x", "values": [float(v) for v in x]}], "unit": "x"},
               "takeaway": {"text": f"A 30% fall in rents leaves cover at {x[1]}x, so the loan needs a reserve"}, "source": {"text": "Harrow Quay loan model"}}
        two = {"node": "2", "title": f"At {loan[1]} the {loan[0]} loan costs {loan[2]} a year in interest", "archetype": "table_highlight",
               "table": {"columns": ["Term", "Value"], "rows": [["Loan amount", loan[0]], ["Interest rate", loan[1]], ["Yearly interest", loan[2]], ["Debt service", loan[3]]]},
               "source": {"text": "Harrow Quay loan model"}}
        if "engagement manager" in sys_:
            body = {"governing_thought": one["title"], "structure": "SCR", "slides": [{k: s[k] for k in ("node", "title", "archetype")} for s in (one, two)]}
        elif "ONE consulting slide" in sys_:
            body = two if two["title"] in user else one
        else:
            body = {"edits": []}
        return {"choices": [{"message": {"content": json.dumps(body)}, "finish_reason": "stop"}]}


def words(path) -> list[str]:
    """Every text of a memo or a deck, tables and charts too, in order."""
    if path.suffix == ".docx":
        return [p.text for p in Document(str(path)).paragraphs]
    out = []
    for sl in Presentation(str(path)).slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                out.append(sh.text_frame.text)
            elif getattr(sh, "has_table", False) and sh.has_table:
                out += [c.text for r in sh.table.rows for c in r.cells]
            elif getattr(sh, "has_chart", False) and sh.has_chart:
                out += [str(v) for s in sh.chart.plots[0].series for v in s.values]
    return out


@pytest.fixture()
def done(chat, monkeypatch):  # noqa: F811
    """The chat after its first turn: model, memo and deck are there."""
    from tests.test_look_review import Model, agent, call, journal
    chat["writer"].chat = Slides().chat
    monkeypatch.setenv("MH_LOOK_REVIEW", "0")
    proj = chat["proj"]
    tool = "mcp__meshpool_office__"
    m = Model(monkeypatch, [
        call(tool + "make_document", {"markdown": MEMO, "filename": "Memo.docx"}, "d1"),
        call(tool + "make_deck", {"request": DECK, "slides": 2, "brief_ok": True, "save_as": "Harrow Quay credit.pptx"}, "d2"),
        "The model, the memo and the deck are ready. DSCR is {{DSCR | Base}} in the base case."])
    model(proj / "Model.xlsx")
    a, ev = agent(proj, session_id=chat["chat"])
    a.mcp = OfficeMCP(proj, chat["chat"])
    journal(a, proj)
    turn = a.checkpoint.seq
    first = a.send(BUILD)
    a.checkpoint.end_turn()
    core.GW.reset()                                            # side calls of the first turn found no endpoint: the next turn starts afresh
    memo, deck = proj / "Memo.docx", proj / "Harrow Quay credit.pptx"
    tools = [str(x.get("content")) for x in a.messages if x.get("role") == "tool"]
    assert memo.is_file() and deck.is_file(), "\n".join(tools)
    said = " ".join(words(deck))
    assert len(Presentation(str(deck)).slides) == 2 and "$12.0m" in said and "0.92x" in said, said
    assert "DSCR is 1.31x in the base case" in first and "changed:" not in first, "figures that settle while the files are made are no news"
    return {"a": a, "m": m, "ev": ev, "memo": memo, "deck": deck, "proj": proj, "call": call, "tool": tool, "chat": chat["chat"], "turn": turn}


SWAP = {"8.0%": "9.0%", "1.31": "1.21", "0.92": "0.85", "$12.0m": "$13.5m", "$18.0m": "$19.5m", "0.39": "0.36"}


def follow(t: str) -> str:
    return re.sub("|".join(re.escape(k) for k in SWAP), lambda m: SWAP[m.group(0)], t)


def held(done, reply, was):
    now = {k: words(done[k]) for k in ("memo", "deck")}
    for k in now:
        assert now[k] == [follow(t) for t in was[k]], f"{k}: every figure that hangs on the rate follows, and nothing else moves"
        assert now[k] != was[k]
    line = [x for x in reply.splitlines() if "changed:" in x]
    assert len(line) == 1, reply
    assert "Interest rate 8.0% to 9.0%" in line[0] and "Memo.docx" in line[0] and "Harrow Quay credit.pptx" in line[0]
    assert "DSCR" in line[0] and "Out of date" not in line[0]
    assert B.stale(done["chat"]) == []


def test_one_input_changed_by_message(done, monkeypatch):
    was = {k: words(done[k]) for k in ("memo", "deck")}
    done["a"].checkpoint.begin_turn("Use 9% interest")
    say = "I set the interest rate to {{Interest rate}}. Cover is now {{DSCR | Base}}, and {{DSCR | Rents fall 30%}} if rents fall 30%."
    done["m"].replies[:] = [done["call"](done["tool"] + "edit_office_file", {"path": "Model.xlsx", "operations": NINE}, "e1"), say, say, say]
    reply = done["a"].send("Use 9% interest")
    assert "I set the interest rate to 9.0%. Cover is now 1.21x, and 0.85x if rents fall 30%." in reply
    held(done, reply, was)
    done["a"].checkpoint.end_turn()


def test_one_input_changed_in_the_file_as_excel_would(done, monkeypatch):
    from meshpool_harness import xl_values
    was = {k: words(done[k]) for k in ("memo", "deck")}
    book = done["proj"] / "Model.xlsx"
    wb = openpyxl.load_workbook(book)
    wb["Inputs"]["B4"].value = .09
    wb.save(book)
    xl_values.fill(book)                                       # Excel stores the results
    mine = book.read_bytes()
    done["a"].checkpoint.begin_turn("I changed the rate in the model, what is the cover now?")
    done["m"].replies[:] = ["Cover is {{DSCR | Base}} in the base case."] * 3
    reply = done["a"].send("I changed the rate in the model, what is the cover now?")
    assert "Cover is 1.21x in the base case." in reply
    held(done, reply, was)
    assert book.read_bytes() == mine, "the person's own save is only read"
    done["a"].checkpoint.end_turn()
    done["a"].checkpoint.begin_turn("Thanks")
    done["m"].replies[:] = ["You are welcome."] * 3
    assert "changed:" not in done["a"].send("Thanks"), "told once"


def test_undo_puts_the_memo_and_the_deck_back_with_the_model(done):
    a = done["a"]
    was = {k: done[k].read_bytes() for k in ("memo", "deck")}
    a.checkpoint.begin_turn("Use 9% interest")
    done["m"].replies[:] = [done["call"](done["tool"] + "edit_office_file", {"path": "Model.xlsx", "operations": NINE}, "e1"), "Done."]
    a.send("Use 9% interest")
    a.checkpoint.end_turn()
    assert done["memo"].read_bytes() != was["memo"]
    a.checkpoint.revert_to_before(done['turn'] + 1)
    assert {k: done[k].read_bytes() for k in was} == was
