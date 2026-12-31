"""PR 6, breaker, round 3: cases the scenario table did not have (rows K24 to K30 of scenarios-pr6.md). What fails here is a finding of
the review, not a broken test. Rules, stand-ins, a scripted checking model and Chromium only; no network, no model."""
import json
import os
import random
import time

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness.agent import honesty as H
from tests import test_found_a1 as A1
from tests.test_claims_honesty import agent
from tests.test_found_a1 import honest, memo
from tests.test_found_b3 import LAST, drawn, pg, reply  # noqa: F401

LINES = ["Start of year 2,318.40", "Hall hire 412.75", "Match fees 1,964.10"]
BANK = "item,amount\nStart of year,2318.40\nHall hire,412.75\nMatch fees,1964.10\n"
MAKE = ("import pandas as pd, docx\nb = pd.read_csv('bank.csv')\nd = docx.Document()\nfor r in b.itertuples():\n"
        "    d.add_paragraph(f'{r.item} {r.amount:,.2f}')\nd.save('Memo.docx')\n")


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setattr(A1.ocr, "available", lambda: False)
    monkeypatch.setattr(H, "_chat", lambda system, user, model="": honest(system, user))
    H.new_turn()


def bash(cmd, out=""):
    return ("bash", {"command": cmd}, out)


def messages(calls):
    msgs = [{"role": "user", "content": "Make a memo of the bank book"}]
    for i, (tool, args, out) in enumerate(calls):
        msgs += [{"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
            "name": tool, "arguments": json.dumps(args, ensure_ascii=False)}}]}, {"role": "tool", "tool_call_id": f"c{i}", "content": out}]
    return msgs


def told(root, calls=(), lines=LINES):
    doc = memo(root / "Memo.docx", lines)
    return H.verify_turn(root, [str(doc)], messages(calls), "Here.", chat=honest)["line"]


def old(p, text):
    p.write_text(text, encoding="utf-8")
    os.utime(p, (time.time() - 900,) * 2)


# ---------- K24: the person's file reaches the folder while the agent works --------------------------------------------------------
@pytest.mark.parametrize("how", ["one script", "a saved script", "saved again by the person", "a connector saved it"])
def test_a_file_the_person_puts_in_the_folder_during_the_turn_is_theirs(tmp_path, monkeypatch, how):
    """Through the agent's own end of a turn. Main says nothing: a table in the folder is a source, whoever saved it there."""
    a, _ = agent(tmp_path)
    root = a.root
    old(root / "register.txt", "Paid-up capital 1,200,000")
    if how == "saved again by the person":
        old(root / "bank.csv", BANK)
    t0 = time.time()
    calls = [("write_file", {"path": "mk.py", "content": MAKE}, "ok"), bash("python3 mk.py")] if how == "a saved script" else [bash(f"python3 - <<'E'\n{MAKE}E")]
    if how == "a connector saved it":
        calls.insert(0, ("mcp__mail__fetch_file", {"id": "77"}, "Saved to bank.csv"))
    (root / "bank.csv").write_text(BANK, encoding="utf-8")
    memo(root / "Memo.docx", LINES)
    a.messages = messages(calls)
    assert a._claims_gate({"msg0": 0, "t0": t0}, "Here is the memo.") == "Here is the memo."


# ---------- K26: pairs of numbers beside a place ------------------------------------------------------------------------------------
def test_two_figures_beside_a_place_are_still_figures(tmp_path):
    """Main is quiet: a JSON file alone starts no check."""
    old(tmp_path / "shops.json", json.dumps([{"name": "Lille", "coordinates": [50.63, 3.06], "half_years": [121480.5, 98310.25]}]))
    assert told(tmp_path, lines=["Lille sold 121,480.50 in the first half and 98,310.25 in the second"]) == ""


# ---------- K28: a letter and a number ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text, label", [("راجع البند ب-12 من العقد.", "ب-12"), ("الشقة أ-3 خالية.", "أ-3"), ("انظر الملحق (أ-1) والملحق (ب-2).", "ب-2"),
                                         ("| الوحدة | الإيجار |\n|---|---|\n| ب-12 | 4,500 |", "ب-12")], ids=["clause", "flat", "in brackets", "in a table"])
def test_an_arabic_letter_and_a_number_stay_one_label(pg, text, label):  # noqa: F811
    """New on this branch: "flat B-12" is drawn with its dash on the far side of the number, as if it were minus twelve. Main draws it right."""
    letter, number = label.split("-")
    html = reply(pg, text)
    assert drawn(pg, LAST, label) == [f"{number}-{letter}"], html


# ---------- K29, K30: words ------------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("text", [
    "I like memo.docx, but change the date to Friday", "It looks like report.docx has two typos, fix them", "Looks like budget.xlsx is missing November, add it",
    "Replace the logo of deck.pptx in slides 3 and 7", "Fix the fonts of deck.pptx in slides 2 to 5", "Fix the typos in memo.docx and list them in your reply",
    "Update sales.xlsx with November and tell me in the chat what changed", "Sort sales.xlsx by date and tell me the biggest sale in your reply",
    "Shorten report.docx and give me the word count in your answer", "Corrige les fautes de contrat.docx et liste-les dans ta réponse",
    "صحح الأخطاء في memo.docx واذكرها في ردك"])
def test_a_change_of_a_file_is_one_whatever_else_the_message_says(text):
    """New on this branch for the nine in English: main sees the edit. Without it the chat gets neither the office tools nor the note."""
    assert CAP.edits(text)


@pytest.mark.parametrize("text", ["Voy a hacer una presentación mañana, ¿algún consejo?", "هل لازم اكتب تقرير كل شهر؟"])
def test_a_talk_one_will_give_and_a_question_about_a_duty_ask_for_no_file(text):
    assert CAP.needs(text) == []
