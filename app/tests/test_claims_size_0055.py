"""The facts and the proof on files as large as real ones: a workbook of five sheets in two versions, a Word file, a PDF (engines/review/claims.py).
What the reader needs has to be in the 12,000 characters, and an old version is not the new one. The company is invented."""
import random
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(APP))

openpyxl = pytest.importorskip("openpyxl")
docx = pytest.importorskip("docx")

from engines.review import claims as C  # noqa: E402
from engines.review import together as T  # noqa: E402

YEARS = ["2023A", "2024A", "2025E", "2026E"]
SHEETS = {"Income": ["Passenger revenue", "Freight revenue", "Onboard sales", "Total revenue", "Fuel", "Crew cost", "Port dues", "EBITDA", "Depreciation", "Operating profit"],
          "Balance": ["Vessels", "Terminals", "Inventories", "Receivables", "Cash", "Borrowings", "Payables", "Provisions", "Equity"],
          "Cash flow": ["Operating cash flow", "Tax paid", "Vessel purchases", "Interest paid", "Dividends", "New borrowings"],
          "Fares": ["Oban Head", "Skerry Sound", "Lorn Bay", "Fair Holm", "Mull Point", "Tarbet Ness"], "Staff": ["Deck", "Engine", "Catering", "Shore", "Office"]}
PAPER = ["The board met on 14 October 2025 and approved two vessels at a price of £46.5 million each.", "The pension deficit was £11.2 million at the last valuation, on 31 March 2025.",
         "The company employs 1,240 people.", *(f"Item {i}: the committee discussed berth access, staffing and the winter timetable without a decision." for i in range(40))]
SHEET = ["Term sheet, senior facilities.", "Interest cover has to stay above 2.75x.", "Tranche 1 pays 245 basis points. Tranche 2 pays 310 basis points."]


def _book(path, changes=(), seed=3):
    rng, wb = random.Random(seed), openpyxl.Workbook()
    wb.remove(wb.active)
    for name, lines in SHEETS.items():
        ws = wb.create_sheet(name)
        ws.append([f"Corrie Ferries plc, {name.lower()}, GBP million"])
        ws.append(["Line", *YEARS])
        for x in lines:
            ws.append([x, *(round(rng.uniform(20, 300), 1) for _ in YEARS)])
    for sheet, cell, v in changes:
        wb[sheet][cell] = v
    wb.save(path)


def _word(path, lines):
    d = docx.Document()
    for x in lines:
        d.add_paragraph(x)
    d.save(path)


@pytest.fixture
def folder(tmp_path):
    _book(tmp_path / "Corrie model v3.xlsx", [("Income", "D10", 88.4), ("Balance", "D7", 41.7)])
    _book(tmp_path / "Corrie model v2.xlsx", [("Income", "D10", 81.9), ("Balance", "D7", 41.7)])
    _word(tmp_path / "Board paper.docx", PAPER)
    _word(tmp_path / "Term sheet.docx", SHEET)
    return tmp_path


REPLY = ("EBITDA reaches £81.9 million in 2025 and cash stands at £41.7 million. The pension deficit was £12.1 million at the last valuation. "
         "Interest cover has to stay above 2.25x. Tranche 2 pays 245 basis points. The company runs 43 ferries.")


def _job(folder, reply=REPLY, lang="en"):
    return T.Job([], "How is Corrie Ferries doing?", folder, None, reply, lang)


def _id(job, file, sheet):
    return next(t.id for t in C.given(job).tables if file in t.file and t.sheet == sheet)


def test_the_sentences_of_a_word_file_reach_the_reader(folder):
    facts = C.for_reader(_job(folder)).facts
    for x in ("The pension deficit was £11.2 million at the last valuation, on 31 March 2025.", "Interest cover has to stay above 2.75x.", "Tranche 2 pays 310 basis points."):
        assert x in facts, x
    first, others = facts.split("[texts], the others")
    assert first.count("the committee discussed berth access") < 25 and "Interest cover" not in others       # what says nothing on the reply comes last


def test_everything_the_reply_speaks_of_comes_before_the_place_where_facts_are_cut(folder):
    facts = C.for_reader(_job(folder)).facts
    assert len(facts) < 12000
    first = facts[:T.FACTS // 2]                                                      # beside another part it may be half
    for x in ("A EBITDA | B", "A Cash | B", "£11.2 million", "2.75x", "310 basis points", "81.9"):
        assert x in first, x


def test_an_older_version_is_named_and_only_its_other_rows_are_shown(folder):
    job = _job(folder)
    facts, old, new = C.for_reader(job).facts, _id(job, "v2", "Income"), _id(job, "v3", "Income")
    assert facts.index(f"{new} = ") < facts.index(f"{old} = ")
    assert f"{old} = Corrie model v2.xlsx, Income: an older version of {new}" in facts
    assert facts.count("A EBITDA | B") == 2 and facts.count("A Fuel | B") == 1
    line = next(x for x in facts.splitlines() if x.startswith("£81.9 million"))
    assert "older version" in line
    assert next(x for x in facts.splitlines() if x.startswith("£41.7 million")).count("Cash") == 1


@pytest.mark.parametrize("names, order", [(("Plan 2025-09.xlsx", "Plan 2025-11.xlsx"), True), (("Plan.xlsx", "Plan (copy).xlsx"), False)])
def test_which_version_is_newer_is_said_only_when_something_tells(tmp_path, names, order):
    _book(tmp_path / names[0], [("Income", "D10", 81.9)])
    _book(tmp_path / names[1], [("Income", "D10", 88.4)])
    facts = C.for_reader(_job(tmp_path)).facts
    assert ("an older version of" in facts) is order and ("another version of" in facts) is not order


def test_a_value_of_the_older_version_is_wrong_and_one_of_the_newer_is_not(folder):
    job = _job(folder)
    old, new = _id(job, "v2", "Income"), _id(job, "v3", "Income")
    p = {"quote": "EBITDA reaches £81.9 million in 2025", "figure": "£81.9 million", "right": "£88.4 million"}
    assert "£88.4m, not £81.9 million" in C.holds(dict(p, at=f"{new}!D10"), job)
    got = C.holds(dict(p, at="nowhere"), job)               # the reader names no place, and the agent reads where the figure stands: in the older version
    assert isinstance(got, C.Ask) and "Corrie model v2.xlsx" in got.reader
    right = _job(folder, "EBITDA reaches £88.4 million in 2025.")
    q = {"quote": "EBITDA reaches £88.4 million in 2025", "figure": "£88.4 million", "right": "£81.9 million"}
    assert C.holds(dict(q, at=f"{old}!D10"), right) is False and C.holds(dict(q, calc=f"{old}!D10*1"), right) is False


def test_between_two_versions_that_nothing_orders_code_asks(tmp_path):
    _book(tmp_path / "Plan.xlsx", [("Income", "D10", 81.9)])
    _book(tmp_path / "Plan (copy).xlsx", [("Income", "D10", 88.4)])
    job = _job(tmp_path)
    got = C.holds({"quote": "EBITDA reaches £81.9 million in 2025", "figure": "£81.9 million", "at": _id(job, "copy", "Income") + "!D10", "right": "£88.4 million"}, job)
    assert isinstance(got, C.Ask) and "£88.4m" in got.reader and "Plan.xlsx" in got.reader


def test_an_invented_count_is_told(folder):
    job = _job(folder)
    line = next(x for x in C.for_reader(job).facts.splitlines() if x.startswith("43"))
    assert "ferries" in line and "stands nowhere" in line
    assert "43 stores" in C.ASK and "say nothing about" not in C.ASK                     # the question and its exceptions do not contradict each other
    p = {"quote": "The company runs 43 ferries.", "figure": "43", "at": "nowhere"}
    got = C.holds(p, job)
    assert isinstance(got, C.Ask) and "43 is in none of the files" in got.reader
    ok = _job(folder, "The company employs 1,240 people.")
    assert C.holds({"quote": "The company employs 1,240 people.", "figure": "1,240", "at": "nowhere"}, ok) is False


def test_a_count_that_is_written_nowhere_is_asked_about(folder):
    """It may be counted from the rows of a table: the agent can say so."""
    got = C.holds({"quote": "The company serves 6 routes.", "figure": "6", "at": "nowhere"}, _job(folder, "The company serves 6 routes."))
    assert isinstance(got, C.Ask) and got.reader


# ---- a reason that nobody gave ------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("line, reason, given", [
    ("Freight fell because of a gearbox failure on the Skerry.", "because of a gearbox failure on the Skerry", False),
    ("Fuel costs less because the new vessels save fuel.", "because the new vessels save fuel", True),
    ("Crew cost rose after the pay round of the unions.", "after the pay round of the unions", True)])
def test_a_reason_that_no_file_and_no_message_gives_is_open(folder, line, reason, given):
    _word(folder / "Notes.docx", ["The new vessels save much fuel.", "The unions had a pay round in May."])
    got = C.holds({"kind": "cause", "quote": line, "figure": reason, "at": "nowhere"}, _job(folder, line + " EBITDA was £88.4 million."))
    if given:
        assert got is False
    else:
        assert isinstance(got, C.Ask)


def test_a_reason_in_files_of_another_language_is_open_and_not_dropped(folder):
    """Code can't compare it with an English file, and that decides nothing."""
    p = {"kind": "cause", "quote": "انخفض الشحن بسبب عطل في علبة التروس", "figure": "عطل في علبة التروس", "at": "nowhere"}
    assert isinstance(C.holds(p, _job(folder, "انخفض الشحن بسبب عطل في علبة التروس. 12")), C.Ask)


def test_the_sentences_of_a_file_in_another_language_reach_the_reader_too(folder):
    facts = C.for_reader(_job(folder, "بلغ عجز صندوق التقاعد 12.1 مليون جنيه.", "ar")).facts
    assert "The pension deficit was £11.2 million at the last valuation" in facts
