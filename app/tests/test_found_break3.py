"""PR 6, breaker, round 3: cases the scenario table did not have (rows K24 to K30 of scenarios-pr6.md). What fails here is a finding of
the review, not a broken test. Rules, stand-ins, a scripted checking model and Chromium only; no network, no model."""
import json
import os
import random
import time

import pytest

from meshpool_harness import capabilities as CAP
from meshpool_harness.agent import honesty as H, turn_trace as TT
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
    monkeypatch.setattr(TT, "_BEGAN", {})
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
    """New on this branch, through the agent's own end of a turn: any file newer than the turn counts as the agent's once a script ran, also
    one that the script only read. Main says nothing."""
    a, _ = agent(tmp_path)
    root = a.root
    old(root / "register.txt", "Paid-up capital 1,200,000")
    if how == "saved again by the person":
        old(root / "bank.csv", BANK)
    t0 = time.time()
    TT.began(root)
    calls = [("write_file", {"path": "mk.py", "content": MAKE}, "ok"), bash("python3 mk.py")] if how == "a saved script" else [bash(f"python3 - <<'E'\n{MAKE}E")]
    if how == "a connector saved it":
        calls.insert(0, ("mcp__mail__fetch_file", {"id": "77"}, "Saved to bank.csv"))
    (root / "bank.csv").write_text(BANK, encoding="utf-8")
    memo(root / "Memo.docx", LINES)
    a.messages = messages(calls)
    assert a._claims_gate({"msg0": 0, "t0": t0}, "Here is the memo.") == "Here is the memo."


# ---------- K25: other ways the app itself lets the agent read ---------------------------------------------------------------------
@pytest.mark.parametrize("call", [
    ("run_code", {"code": "from mail import get_message\nprint(get_message(id='77'))"}, "\n".join(LINES)),
    ("delegate_task", {"tasks": [{"title": "Bank", "prompt": "Read ~/Downloads/bank.csv and give me its rows"}]}, "\n".join(LINES))],
    ids=["run_code", "delegate_task"])
def test_figures_from_a_connector_through_code_or_from_a_helper_are_not_accused(tmp_path, call):
    """The same on main. run_code is there in every chat with a connector; the same mail read with mcp__mail__get_message is quiet."""
    old(tmp_path / "register.txt", "Paid-up capital 1,200,000")
    assert told(tmp_path, [call]) == ""


def test_the_script_of_yesterday_run_again_names_its_files_too(tmp_path):
    """The same on main. A script this turn wrote is read for the files it names; one that lies in the folder already is not."""
    root = tmp_path / "chat"
    root.mkdir()
    old(tmp_path / "bank.csv", BANK)
    old(root / "make_memo.py", MAKE.replace("bank.csv", str(tmp_path / "bank.csv")))
    old(root / "register.txt", "Paid-up capital 1,200,000")
    TT.began(root)
    assert told(root, [bash("python3 make_memo.py")]) == ""


# ---------- K26: pairs of numbers beside a place ------------------------------------------------------------------------------------
def test_two_figures_beside_a_place_are_still_figures(tmp_path):
    """New on this branch: in a JSON file with "coordinates" every list of two or three numbers is thrown away as a place. Main is quiet."""
    old(tmp_path / "shops.json", json.dumps([{"name": "Lille", "coordinates": [50.63, 3.06], "half_years": [121480.5, 98310.25]}]))
    assert told(tmp_path, lines=["Lille sold 121,480.50 in the first half and 98,310.25 in the second"]) == ""


# ---------- K27: right totals of a long table ---------------------------------------------------------------------------------------
def _sales():
    r = random.Random(3)
    return [(f"2026-{1 + i % 12:02}-{1 + i % 28:02}", ("Lille", "Lyon", "Nice")[i * 7 % 3], round(r.uniform(50, 900), 2)) for i in range(6000)]


def _sum(rows, **by):
    return sum(x for d, b, x in rows if by.get("branch", b) == b and (int(d[5:7]) - 1) // 3 == by.get("quarter", (int(d[5:7]) - 1) // 3))


def test_a_column_that_is_filled_here_and_there_does_not_spoil_the_totals(tmp_path):
    """An Excel sheet leaves empty cells at the end of a row out, so the rows are of two lengths and the table falls into pieces."""
    import openpyxl
    rows, wb = _sales(), openpyxl.Workbook()
    wb.active.append(["date", "branch", "amount", "note"])
    for i, x in enumerate(rows):
        wb.active.append([*x, "late" if i % 4 == 0 else None])
    wb.save(tmp_path / "ledger.xlsx")
    assert told(tmp_path, lines=[f"{b} sold {_sum(rows, branch=b):,.2f}" for b in ("Lille", "Lyon", "Nice")]) == ""


@pytest.mark.parametrize("form", ["French", "German", "Arabic"])
def test_the_total_of_a_branch_written_as_the_memo_s_language_does(tmp_path, form):
    rows = _sales()
    old(tmp_path / "ledger.csv", "date,branch,amount\n" + "\n".join(f"{a},{b},{c}" for a, b, c in rows))
    signs = {"French": {",": "\u202f", ".": ","}, "German": {",": ".", ".": ","}, "Arabic": dict(zip("0123456789,.", "٠١٢٣٤٥٦٧٨٩٬٫"))}[form]
    assert told(tmp_path, lines=[f"{b}: {f'{_sum(rows, branch=b):,.2f}'.translate(str.maketrans(signs))} €" for b in ("Lille", "Lyon", "Nice")]) == ""


def test_the_totals_of_the_quarters_of_a_long_table(tmp_path):
    rows = _sales()
    old(tmp_path / "ledger.csv", "date,branch,amount\n" + "\n".join(f"{a},{b},{c}" for a, b, c in rows))
    assert told(tmp_path, lines=[f"Q{q + 1} sales came to {_sum(rows, quarter=q):,.2f}" for q in range(4)]) == ""


def test_an_invented_total_of_a_long_table_is_still_told(tmp_path):
    rows = _sales()
    old(tmp_path / "ledger.csv", "date,branch,amount\n" + "\n".join(f"{a},{b},{c}" for a, b, c in rows))
    assert "1,047,350.20" in told(tmp_path, lines=["Lille sold 1,047,350.20"])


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
