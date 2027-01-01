"""Found in use, 1 January 2027, tenth round. Stand-ins, no network, no model."""
import sys
from pathlib import Path

import pytest

from meshpool_harness import assistant as AS
from meshpool_harness import chats
from meshpool_harness import project_store as PS
from meshpool_harness.ui import agent_api as A

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_hunt_a5 import office  # noqa: E402,F401


# ---- "one word file each" is no length of one word, "one slide deck" no deck of one slide -----------------------------------
@pytest.mark.parametrize("text, want", [
    ("a statement for each customer who still owes, one word file each, in a folder Statements Jan", []),
    ("put it all in one Word document", []),
    ("two word documents please: the letter and the statement", []),
    ("one word cover letter per client", []),
    ("the memo: one word version and one pdf", []),
    ("3 word reports, 2 pages each", ["2 pages"]),
    ("make one slide deck out of these", []),
    ("two slide decks: one for the bank, one for staff", []),
    ("2 slide decks", []),
    ("one slide deck of 10 slides", ["10 slides"]),
    # a length, as before
    ("write a 300 word summary", ["300 words"]),
    ("a 300-word letter", ["300 words"]),
    ("a 500 word document", ["500 words"]),
    ("two 500 word essays", ["500 words"]),
    ("write 300 word summaries of each report", ["300 words"]),
    ("a 10-slide deck", ["10 slides"]),
    ("a 12 slide presentation", ["12 slides"]),
    ("a 5 slide deck and one word memo", ["5 slides"]),
    ("a one slide deck", ["1 slide"]),
    ("1-slide deck", ["1 slide"]),
    ("two-slide decks for each client", ["2 slides"]),
    ("three 10 slide decks", ["10 slides"]),
    ("one slide for the board", ["1 slide"]),
    ("one slide summary", ["1 slide"]),
    ("one page letter to the council", ["1 page"]),
    ("a one page word letter", ["1 page"]),
])
def test_a_number_in_front_of_a_word_file_or_slide_deck_counts_the_files(text, want):
    from engines.review import asks
    assert [a.words() for a in asks.read(text)] == want


def test_the_engine_makes_no_deck_of_two_slides_of_two_slide_decks():
    from engines.forge import brief
    assert [brief.slide_count(x) for x in ("2 slide decks for the bank", "one slide deck out of these", "a 5 slide deck", "three 10 slide decks")] == [None, None, 5, 10]


# ---- a ledger's net is not held against what came in at the bank -----------------------------------------------------------------
LEDGER = [["Invoice", "Customer", "Net", "VAT", "Gross", "Paid"], ["00417", "School", 3600, 720, 4320, 4320], ["00418", "Barns", 8450, 1690, 10140, 10140],
          ["00419", "Hollis", 5040, 1008, 6048, None], ["00420", "Council", 1600, 320, 1920, 1920]]


@pytest.fixture()
def held(tmp_path):
    """(a workbook's rows, a source's rows) -> what is called wrong."""
    import csv

    from openpyxl import Workbook
    from meshpool_harness import figures_match as F

    def go(book, source):
        wb = Workbook()
        for r in book:
            wb.active.append(r)
        wb.save(tmp_path / "book.xlsx")
        with open(tmp_path / "source.csv", "w", newline="") as f:
            csv.writer(f).writerows(source)
        return [x.replace(" in book.xlsx (Sheet)", "").replace(" in source.csv", "") for r in F.reconcile([tmp_path / "book.xlsx"], [tmp_path / "source.csv"]) for x in r["off"]]
    return go


def _with(row, **new):
    return [r[:1] + [new.get(h, v) for h, v in zip(LEDGER[0][1:], r[1:])] if i == row else r for i, r in enumerate(LEDGER)]


def _only(*heads):
    at = [0, *(LEDGER[0].index(h) for h in heads)]
    return [[r[i] for i in at] for r in LEDGER]


BANK = [["*Date", "*Amount", "Reference"], ["01/12/2026", "4320.00", "00417"], ["03/12/2026", "10140.00", "00418"], ["09/12/2026", "6048.00", "00419"],
        ["21/12/2026", "960.00", "00420"], ["22/12/2026", "-8.50", ""]]


@pytest.mark.parametrize("book, source", [
    (LEDGER, BANK),                                                                       # 00420 was paid in two parts
    (LEDGER, _only("Gross")), (_only("Gross"), _only("Net")), (LEDGER, LEDGER), (_only("Gross"), LEDGER),
    ([["Invoice", "Amount", "VAT", "Total"], *(r[:1] + r[2:5] for r in LEDGER[1:])], BANK),         # "Amount" is the net here
    ([LEDGER[0], *(r[:1] + [r[1], r[2] / 2, r[3] / 2, r[4] / 2, None] for r in LEDGER[1:] for _ in "12")], LEDGER),          # two lines for each invoice
    (LEDGER + [["00417", "School", -600, -120, -720, None]], LEDGER),                       # with a credit note, in either file
    (LEDGER, LEDGER + [["00417", "School", -600, -120, -720, None]]),
    (_only("Paid"), [["Invoice", "Paid"], ["00417", 2000], ["00418", 10140], ["00420", 900]]),       # paid since
    ([["Invoice", "Amount"], ["00417", 1864.2], ["00418", 2911.68]], [["Reference", "Amount"], ["00417", "-1864.20"], ["00418", "-2911.68"]]),
    *[([["Invoice", "Days overdue", "Amount"], *([r[0], d + 15, r[2]] for r, d in zip(LEDGER[1:], (5, 12, 30, 41)))],            # the list of debtors, 15 days on
       [["Invoice", *heads], *([r[0], *((d, r[2])[::way])] for r, d in zip(LEDGER[1:], (5, 12, 30, 41)))])
      for heads, way in ((("Days overdue", "Amount"), 1), (("Amount", "Days overdue"), -1))],
    *[([["Invoice", h], *([r[0], r[2] - 100 * (i < n)] for i, r in enumerate(LEDGER[1:]))], [["Invoice", h], *([r[0], r[2]] for r in LEDGER[1:])])       # paid in part
      for h in ("Amount due", "Open amount", "Outstanding amount") for n in (1, 4)],
    ([["Invoice", "Amount"], *([r[0], r[2] / 1000] for r in LEDGER[1:])], [["Invoice", "Amount"], *([r[0], r[2]] for r in LEDGER[1:])]),        # in thousands
    ([["Invoice", "Amount"], ["00417", 1864], ["00418", 2912], ["00419", 40]], [["Invoice", "Amount"], ["00417", 1864.2], ["00418", 2911.68], ["00419", 40]]),
])
def test_a_right_ledger_is_not_called_wrong(held, book, source):
    assert held(book, source) == []


@pytest.mark.parametrize("book, source, off", [
    (LEDGER + [LEDGER[2]], LEDGER, ["00418 is counted 2 times but appears 1 time"]),
    (LEDGER + [LEDGER[2]], BANK, ["00418 is counted 2 times but appears 1 time"]),
    (_with(1, Net=3060), LEDGER, ["00417 is 3,060.00 but 3,600.00"]),
    (_with(1, Gross=4230, Paid=None), _only("Gross"), ["00417 is 4,230.00 but 4,320.00"]),
    ([["Invoice", "Days overdue", "Amount"], *([r[0], 20 + i, r[2] + 90 * (i == 1)] for i, r in enumerate(LEDGER[1:]))],
     [["Invoice", "Days overdue", "Amount"], *([r[0], 5 + i, r[2]] for i, r in enumerate(LEDGER[1:]))], ["00418 is 8,540.00 but 8,450.00"]),
    (_with(1, Net=8450)[:2] + _with(2, Net=3600)[2:3] + LEDGER[3:4], LEDGER[:4], ["00417 is 8,450.00 but 3,600.00", "00418 is 3,600.00 but 8,450.00"]),
    ([["Invoice", "Billed"], ["00417", 10140], ["00418", 4320], ["00419", 6048]], _only("Gross"), ["00417 is 10,140.00 but 4,320.00", "00418 is 4,320.00 but 10,140.00"]),
])
def test_an_invoice_counted_twice_or_with_anothers_amount_is_still_told(held, book, source, off):
    assert held(book, source) == off


# ---- a month of dates: the column says which number is the day ---------------------------------------------------------------------
@pytest.fixture()
def sheet(tmp_path, monkeypatch):
    """(operations, rows there before, their date format) -> (what the tool says, the first column: dates as ISO, text as it is)."""
    import datetime as dt

    from openpyxl import Workbook, load_workbook
    from meshpool_harness.agent import office_mcp_server as M
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.chdir(tmp_path)
    f = tmp_path / "b.xlsx"

    def go(ops, before=(), fmt="dd/mm/yyyy"):
        if not f.exists() or before:
            wb = Workbook()
            wb.active.title = "S"
            for r in before:
                wb.active.append(r)
            for c in wb.active["A"]:
                if isinstance(c.value, dt.datetime):
                    c.number_format = fmt
            wb.save(f)
        said = str(M.edit_office_file("b.xlsx", [{"sheet": "S", **o} for o in ops])[0])
        return said, [c.value.date().isoformat() if isinstance(c.value, dt.datetime) else c.value for c in load_workbook(f)["S"]["A"]]
    return go


def _down(*values, at="A1"):
    return [{"op": "set_range", "start": at, "values": [[v] for v in values]}]


DEC = ["Date", "01/12/2026", "11/12/2026", "12/12/2026", "13/12/2026", "31/12/2026"]
AS_DATES = ["Date", "2026-12-01", "2026-12-11", "2026-12-12", "2026-12-13", "2026-12-31"]


@pytest.mark.parametrize("values, want", [
    (DEC, AS_DATES),
    ([DEC[0], *DEC[:0:-1]], [AS_DATES[0], *AS_DATES[:0:-1]]),
    (["Date", "01/12/2026", "12/31/2026", "02/03/2026"], ["Date", "2026-01-12", "2026-12-31", "2026-02-03"]),       # the month first
    (["Datum", "01.12.2026", "24.12.2026"], ["Datum", "2026-12-01", "2026-12-24"]),
    (["التاريخ", "٠١/١٢/٢٠٢٦", "١٣/١٢/٢٠٢٦"], ["التاريخ", "2026-12-01", "2026-12-13"]),
    (["Date", "01/12/2026", None, "Total", "13/12/2026", "05/12/2026"], ["Date", "2026-12-01", None, "Total", "2026-12-13", "2026-12-05"]),
    (["Code", "B-17", "3/4/2026", "'13/4/2026"], ["Code", "B-17", "3/4/2026", "13/4/2026"]),
    (["Date", "12/12/2026"], ["Date", "2026-12-12"]),
])
def test_a_column_of_dates_is_read_as_one(sheet, values, want):
    assert sheet(_down(*values))[1] == want


@pytest.mark.parametrize("values, why", [
    (["Date", "01/12/2026", "12/12/2026", "02/12/2026"], "nothing says which number is the day"),
    (["Date", "01/12/2026", "13/12/2026", "12/14/2026"], "some of them have the day first and others the month"),
])
def test_dates_that_could_be_read_two_ways_stay_text_and_that_is_said(sheet, values, why):
    said, got = sheet(_down(*values))
    assert got == values and f"S: the dates in A2, A3, A4 are kept as text, because {why}" in said


def test_dates_written_in_several_steps(sheet):
    one = [{"op": "add_row", "values": [v, 1]} for v in DEC]
    assert sheet(one)[1] == AS_DATES
    said, got = sheet(_down("05/01/2027", at="A7"))                                       # below real dates: as they are
    assert got[-1] == "2027-01-05" and "kept as text" not in said


def test_dates_left_as_text_by_an_earlier_step_are_named(sheet):
    assert "kept as text" in sheet(_down(*DEC[:3]))[0]
    said, got = sheet(_down("13/12/2026", "02/12/2026", at="A4"))
    assert got == [*DEC[:3], "2026-12-13", "2026-12-02"] and "S: A2, A3 above hold dates as text from before" in said


@pytest.mark.parametrize("fmt, first", [("dd/mm/yyyy", "2026-12-05"), ("mm/dd/yyyy", "2026-05-12")])
def test_a_column_that_has_dates_says_how_to_read_the_next(sheet, fmt, first):
    import datetime as dt
    said, got = sheet([{"op": "add_row", "values": ["05/12/2026", 2]}], [["Date", "Amount"], [dt.datetime(2026, 11, 30), 1]], fmt)
    assert got[-1] == first and "kept as text" not in said


@pytest.mark.parametrize("by_row", [True, False])
@pytest.mark.parametrize("fmt, want, why", [
    ("dd/mm/yyyy", ["2026-12-05", "2026-12-06", "2026-12-15"], "S: the dates in A3, A4 are read with the day first, as the column shows its dates"),
    ("yyyy-mm-dd", ["2026-05-12", "2026-06-12", "2026-12-15"], "S: the dates in A3, A4 are read with the month first, because another date"),
    ("mm/dd/yyyy", ["2026-05-12", "2026-06-12", "2026-12-15"], ""),
])
def test_a_new_date_that_speaks_against_the_column_is_said(sheet, fmt, want, why, by_row):
    """12/15/2026 turned 05/12 in a dd/mm column into 12 May, without a word."""
    import datetime as dt
    new = ("05/12/2026", "06/12/2026", "12/15/2026")
    said, got = sheet([{"op": "add_row", "values": [v]} for v in new] if by_row else _down(*new, at="A3"), [["Date"], [dt.datetime(2026, 11, 30)]], fmt)
    assert got[2:] == want and why in said and ("first" in said) == bool(why), said


def test_dates_side_by_side_are_read_together(sheet):
    from openpyxl import load_workbook
    sheet([{"op": "set_range", "start": "A1", "values": [["01/12/2026", "08/12/2026", "15/12/2026"]]}])
    assert [c.value.day for c in load_workbook("b.xlsx")["S"][1]] == [1, 8, 15]


def _row(n=1):
    import datetime as dt

    from openpyxl import load_workbook
    return [c.value.date().isoformat() if isinstance(c.value, dt.datetime) else c.value for c in load_workbook("b.xlsx")["S"][n]]


def test_a_heading_row_of_months_is_one_list(sheet):
    months = [f"01/{m:02d}/2026" for m in range(1, 13)]
    said, _ = sheet([{"op": "set_range", "start": "A1", "values": [["Item", *months]]}])
    assert _row() == ["Item", *months]                                                     # 01/01 too
    assert said.count("kept as text") == 1 and "S: the dates in B1 to M1 are kept as text, because nothing says" in said
    sheet([{"op": "set_range", "start": "A1", "values": [["Item", "01/01/2026", "31/01/2026", "01/02/2026"]]}])
    assert _row()[:4] == ["Item", "2026-01-01", "2026-01-31", "2026-02-01"]


def test_a_date_alone_in_its_column_is_read_with_its_row(sheet):
    sheet([{"op": "set_range", "start": "A1", "values": [["Start", "End"], ["13/11/2026", None], ["14/12/2026", "03/12/2026"]]}])
    assert _row(3) == ["2026-12-14", "2026-12-03"]


@pytest.mark.parametrize("by_cell", [False, True])
@pytest.mark.parametrize("first, then, want", [
    (["13/12/2026", "14/12/2026"], ["2026-12-20"], ["2026-12-20", "2026-12-14"]),
    (["14/12/2026", "13/12/2026"], ["2027-01-14", "2027-01-13"], ["2027-01-14", "2027-01-13"]),
    (["01/12/2026", "03/12/2026"], ["2026-12-01", "2026-12-03"], ["2026-12-01", "2026-12-03"]),
    (["13/12/2026", "14/12/2026"], ["20 December 2026"], ["2026-12-20", "2026-12-14"]),
    (["13/12/2026", "14/12/2026"], ["2026-12-13"], ["2026-12-13", "2026-12-14"]),
    (["01/12/2026", "14/12/2026"], ["open"], ["open", "2026-12-14"]),
    (["13/12/2026", "14/12/2026"], ["20/12/2026"], ["2026-12-20", "2026-12-14"]),
    (["13/12/2026", "14/12/2026"], ["=A3-1"], ["=A3-1", "2026-12-14"]),
])
def test_what_is_written_last_to_a_date_cell_stays(sheet, first, then, want, by_cell):
    more = [{"op": "set_cell", "cell": f"A{i}", "value": v} for i, v in enumerate(then, 2)] if by_cell else _down(*then, at="A2")
    assert sheet([*_down("Date", *first), *more])[1] == ["Date", *want]


@pytest.mark.parametrize("more, want", [
    ([{"op": "clear_cell", "cell": "A2"}], ["Date", None, "2026-12-13"]),
    ([{"op": "insert_rows", "row": 2}, {"op": "set_cell", "cell": "A2", "value": "2026-11-30"}], ["Date", "2026-11-30", "2026-12-01", "2026-12-13"]),
])
def test_a_date_cell_cleared_or_moved_after_it_was_written(sheet, more, want):
    assert sheet([*_down("Date", "01/12/2026", "13/12/2026"), *more])[1] == want


@pytest.mark.parametrize("how", [{"role": "label"}, {"format": "@"}])
def test_a_date_written_again_as_text_stays_text(tmp_path, how):
    from engines.forge.edits import write_cells
    from openpyxl import Workbook, load_workbook
    wb = Workbook()
    wb.save(tmp_path / "b.xlsx")
    write_cells(str(tmp_path / "b.xlsx"), "Sheet", [{"ref": "A1", "value": "01/12/2026"}, {"ref": "A2", "value": "13/12/2026"}, {"ref": "A1", "value": "01/12/2026", **how}])
    assert [c.value if isinstance(c.value, str) else c.value.day for c in load_workbook(tmp_path / "b.xlsx")["Sheet"]["A"]] == ["01/12/2026", 13]


# ---- the sheet kit: a column of dates has no sum ------------------------------------------------------------------------------------
def _kit():
    import importlib.util
    from pathlib import Path
    spec = importlib.util.spec_from_file_location("sheet_a10", Path(__file__).resolve().parents[1] / "defaults/skills/excel-model/sheet.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.mark.parametrize("cells, fmt, added", [
    (["d", "d"], "dd/mm/yyyy", False), (["d", None], None, False), (["t", "t"], "dd/mm/yyyy hh:mm", False),
    (["=EDATE(A2,1)", "=A3+30"], "[$-409]d mmm yyyy", False), (["=A2+30", None], "mmm yy", False), (["01.12.2026", "24.12.2026"], None, False),
    ([7.5 / 24, 8 / 24], "[h]:mm", True), ([7.5 / 24, 8 / 24], "h:mm", True), ([7.5 / 24, 8 / 24], "[mm]", True), ([10.5, 20], '"USD" #,##0.00', True), ([10.5, 20], "[$AED] #,##0.00", True),
    ([10.5, 20], '#,##0.00" paid"', True), ([3, 4], '0 "days"', True), ([10, 20], None, True), (["=B2*2", 3], "[Red]#,##0", True),
])
def test_the_kits_total_adds_up_amounts_and_hours_but_no_dates(tmp_path, cells, fmt, added):
    import datetime as dt
    kit = _kit()
    days = {"d": dt.date(2026, 12, 1), "t": dt.datetime(2026, 12, 1, 9, 30)}
    b = kit.Book()
    t = b.sheet("S", "List").table(["Name", "X", "Owed"], [[n, days.get(v, v), 5] for n, v in zip("ab", cells)], total="Total", formats={"X": fmt} if fmt else None)
    last = [c.value for c in t.sheet.ws[t.last + 1]]
    assert last[0] == "Total" and last[2].startswith("=SUM(C") and bool(last[1]) is added


def test_a_formula_on_the_total_of_a_date_column_is_told(tmp_path):
    import datetime as dt
    b = _kit().Book()
    t = b.sheet("S", "List").table(["Name", "Due", "Owed"], [["a", dt.date(2026, 12, 1), 5], ["b", dt.date(2026, 12, 2), 6]], total="Total")
    b.sheet("T", "Sum").table(["What", "Value"], [["Owed", "=" + t.at("Owed", "Total")], ["Due", "=" + t.at("Due", "Total")], ["First", "=" + t.at("Due", 0)]])
    assert b.save(tmp_path / "a.xlsx") == ['S: a formula reads the total of "Due", a column that has none']


def test_the_kit_never_names_a_sheet_longer_than_excel_takes(tmp_path):
    from openpyxl import load_workbook
    b = _kit().Book()
    names = ["Brackley Town Council: Parks and Gardens Depot"] * 12 + ["brackley town council: parks AND gardens", "O'Dell", "'quoted'", "o'dell", "مجلس مدينة براكلي: قسم الحدائق والمتنزهات", "مجلس مدينة براكلي: قسم الحدائق والأشجار", "?"]
    tables = [b.sheet(n, n).table(["Invoice", "Owed"], [["00417", i], ["00418", 20]], total="Total") for i, n in enumerate(names)]
    b.sheet("All", "All").table(["Who", "Owed"], [[str(i), "=" + t.at("Owed", "Total")] for i, t in enumerate(tables)])
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    got = wb.sheetnames
    assert max(map(len, got)) <= 31 and len({x.casefold() for x in got}) == len(names) + 1 and not any(x[0] == "'" or x[-1] == "'" for x in got)
    assert got[0] == "Brackley Town Council  Parks an" and got[1] == "Brackley Town Council  Parks a1" and got[13] == "O'Dell"
    for i, x in enumerate(got[:-1]):
        assert ("'" + x.replace("'", "''") + "'!") in next(r[1].value for r in wb["All"].iter_rows() if r[0].value == str(i))


# ---- the instructions of a project, in the chats already begun -------------------------------------------------------------------------
CHANGED, NO_MORE = "The user changed the instructions of this chat's project.", "no longer hold."
ASKS = iter(f"read page {i} of the minutes please, all of it" for i in range(1, 999))


def _told(office, s) -> str:
    """What the next message of the chat brings about a project."""
    got = office.say(s, next(ASKS))
    return got if CHANGED in got or NO_MORE in got or "This chat is in the project" in got else ""


def _back(s, n):
    s.rewind([i for i, e in enumerate(s.events) if e["type"] == "user"][n])


@pytest.mark.parametrize("linked", [True, False], ids=["a linked folder", "a private folder"])
@pytest.mark.parametrize("how", ["changed", "emptied", "switched off"])
def test_changed_instructions_reach_a_chat_already_begun_once(office, linked, how):  # noqa: F811
    pid = office.project(linked)
    PS.update(pid, instructions="Answer in French.")
    s = office.chat(pid)
    assert "Answer in French." in _told(office, s) and _told(office, s) == ""
    PS.update(pid, instructions="Answer in French.", description="Nothing new in the instructions")
    assert _told(office, s) == ""
    PS.update(pid, instructions="Answer in Dutch.")
    PS.update(pid, instructions="Answer in French.")                                   # changed and back before the next message
    assert _told(office, s) == ""
    if how == "switched off":
        AS.save_settings(instructions_on=False)
    else:
        PS.update(pid, instructions="Answer in Italian." if how == "changed" else "")
    got = _told(office, s)
    assert (CHANGED in got and "Answer in Italian." in got and NO_MORE not in got) if how == "changed" else (NO_MORE in got and CHANGED not in got)
    assert s.events and [e["text"] for e in s.events if e["type"] == "user"][-1].endswith("all of it")       # hidden from the person
    assert "Italian" not in str(A.read_meta(s.id)) and _told(office, s) == ""          # said once; the record holds no text
    _back(s, 3)
    assert _told(office, s).split("\u200b")[1:] == got.split("\u200b")[1:] and _told(office, s) == ""      # Try again says it again
    if how == "switched off":
        AS.save_settings(instructions_on=True)
        assert "Answer in French." in _told(office, s)


@pytest.mark.parametrize("how", ["removed", "deleted", "moved"])
def test_a_chat_that_left_its_project_is_told_its_rules_hold_no_more(office, how):  # noqa: F811
    pid, other, plain = office.project(linked=False), office.project(linked=False), office.project(linked=False)
    PS.update(pid, instructions="Answer in French.")
    PS.update(other, instructions="Answer in Welsh.")
    s, quiet, private = office.chat(pid), office.chat(plain), office.chat(pid, incognito=True)
    chats_ = [s, quiet, private]
    assert ["Answer in French." in _told(office, x) for x in chats_] == [True, False, True]
    for x, home in zip(chats_, (pid, plain, pid)):
        if how == "deleted":
            PS.get_meta(home) and PS.delete(home)
        else:
            A.thread_action(x.id, {"action": "move", "project_id": other if how == "moved" else ""})
    for x, had in zip(chats_, (True, False, True)):
        got = _told(office, x)
        assert (NO_MORE in got) is had and ("Answer in Welsh." in got) is (how == "moved") and CHANGED not in got
        assert got.count("Answer in Welsh.") == (how == "moved") and _told(office, x) == ""


def test_a_chat_from_before_this_was_kept_hears_of_no_change_that_was_none(office):  # noqa: F811
    pid = office.project(linked=False)
    PS.update(pid, instructions="Answer in French.")
    s = office.chat(pid)
    _told(office, s)
    A.write_meta(s.id, project_rules=None)
    assert _told(office, s) == ""
    PS.update(pid, instructions="Answer in Italian.")
    assert "Answer in Italian." in _told(office, s)


def test_what_was_told_in_a_message_that_was_lost_is_told_again(office, monkeypatch):  # noqa: F811
    pid = office.project(linked=False)
    PS.update(pid, instructions="Answer in French.")
    s = office.chat(pid)
    _told(office, s)
    PS.update(pid, instructions="Answer in Italian.")
    real = s.agent.send

    def broken(*a, **k):
        raise RuntimeError("no room on the disk")
    monkeypatch.setattr(s.agent, "send", broken)
    office.say(s, next(ASKS))
    monkeypatch.setattr(s.agent, "send", real)
    assert "Answer in Italian." in _told(office, s) and _told(office, s) == ""
    _back(s, 0)                                                                        # the message that brought the project is asked again
    assert _told(office, s).count("Answer in Italian.") == 1 and _told(office, s) == ""
    f = chats.get(s.fork([i for i, e in enumerate(s.events) if e["type"] == "user"][0]), no_mcp=True)
    assert CHANGED not in _told(office, f) and _told(office, f) == ""
    PS.update(pid, instructions="")
    assert NO_MORE in _told(office, f)


# ---- a long attached table asks for a command --------------------------------------------------------------------------------------------
HEAD = "Date,What,Amount,Note\n"


def _lines(n, what="Shell"):
    return "".join(f"2026-01-{i % 28 + 1:02d},{what},{i},x\n" for i in range(n))


@pytest.mark.parametrize("name, data, long", [
    ("bank.csv", (HEAD + _lines(1073)).encode(), True),
    ("bank.csv", (HEAD + _lines(5000)).encode(), True),                                        # named only, not in the message
    ("bank.csv", (HEAD + _lines(60)).replace(",", ";").encode(), True),
    ("bank.tsv", (HEAD + _lines(60)).replace(",", "\t").encode(), True),
    ("bank.csv", ("Nile Trading,,,\nAccount 1234,,,\n,,,\n" + HEAD + _lines(60) + "Total,,1000,\n").encode(), True),
    ("bank.csv", (HEAD + _lines(60, "Café £")).encode("cp1252"), True),
    ("bank.csv", (HEAD + _lines(60)).encode("utf-16"), True),
    ("bank.csv", (HEAD + _lines(30) + '2026-01-01,"abc,5,x\n' + _lines(30)).encode(), True),
    ("bank.csv", (HEAD + _lines(20, '"Shell\nLondon, 2\n"')).encode(), False),                 # 61 lines, 21 rows
    ("bank.csv", (HEAD + _lines(20)).encode(), False),
    ("bank.csv", b" \n" * 90, False),
    ("notes.txt", (HEAD + _lines(90)).encode(), False),
    ("notes.md", b"a line\n" * 20000, False),
    ("list.json", b"[1, 2,\n" * 90, False),
])
def test_the_note_of_a_long_attached_table_asks_for_a_command(name, data, long):
    from meshpool_harness import attach_notes as AN
    note = AN.note(name, f"/x/{name}", data).split("\n```")[0]
    assert note.startswith(f"[The user sent a text file: '{name}'") and f"saved at: /x/{name}" in note and note.endswith("]")
    assert (f"It is a long table. {AN.BY_COMMAND}" in note) is long and ("sums" in note) is long and " rows" not in note


@pytest.mark.parametrize("tools, command", [(["bash", "read_file"], True), (["mcp__meshpool__run_code"], True), (["read_file", "read_document"], False)])
def test_a_chat_without_a_command_tool_is_not_told_to_use_one(office, tools, command):  # noqa: F811
    from meshpool_harness import attach_notes as AN
    s = office.chat(office.project(linked=False))
    s.agent.tool_schemas = lambda *a, **k: [{"function": {"name": n}} for n in tools]
    got = s.agent.fit_notes("sum it\n\n\u200b" + AN.note("bank.csv", "/x/bank.csv", (HEAD + _lines(90)).encode()))
    assert "It is a long table." in got and (AN.BY_COMMAND in got) is command and (AN.NO_COMMAND in got) is not command


# ---- add_row with a row number -----------------------------------------------------------------------------------------------------------
@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "home" / "runs"))
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    return tmp_path


SHOP, PLAIN = [["Item", "EUR"], ["Bread", 10], ["Milk", 20], ["Eggs", 30], ["Total", "=SUM(B2:B4)"]], [["Item", "EUR"], ["Milk", 1], ["Eggs", 3], ["Rye", 5]]


def _add(folder, rows, *steps):
    import openpyxl

    from meshpool_harness.agent import office_mcp_server as S
    wb = openpyxl.Workbook()
    wb.active.title = "S"
    for r in rows:
        wb.active.append(r)
    wb.save(folder / "b.xlsx")
    said, bad = S.edit_office_file(str(folder / "b.xlsx"), [x if "op" in x else {"op": "add_row", "sheet": "S", "values": ["Oats", 7], **x} for x in steps])[:2]
    return said, bad, [[c.value for c in ws["A"]] for ws in openpyxl.load_workbook(folder / "b.xlsx").worksheets]


@pytest.mark.parametrize("rows, row", [(PLAIN, 3), (PLAIN, "3"), (PLAIN, 1), (PLAIN, 2), (SHOP, 3), (SHOP, 4)])
def test_a_row_number_add_row_would_not_keep_is_refused_with_the_way_to_it(folder, rows, row):
    """"row": 3 was left out without a word: "row 5 added to S"."""
    said, bad, names = _add(folder, rows, {"row": row})
    assert bad and f"not in row {row}" in said and f"insert_rows{{row: {row}}}, then set_range{{start: \"A{row}\"}}" in said and "`row` out" in said
    assert names == [[r[0] for r in rows]]


@pytest.mark.parametrize("rows, steps, names, note", [
    (PLAIN, [{"row": 5}], ["Oats"], ""), (PLAIN, [{"row": 5}, {"row": 6}], ["Oats", "Oats"], ""), (PLAIN, [{"row": 30}], ["Oats"], "not row 30"),
    (PLAIN, [{}], ["Oats"], ""), (PLAIN, [{"row": 0}], ["Oats"], ""), (PLAIN, [{"row": None}], ["Oats"], ""), (PLAIN, [{"row": 3, "after": 4}], ["Oats"], ""),
    (SHOP, [{"row": 5}], ["Oats", "Total"], ""), (SHOP, [{"row": 5}, {"row": 6}], ["Oats", "Oats", "Total"], ""), (SHOP, [{"row": 6}], ["Oats", "Total"], "not row 6"),
])
def test_a_row_number_at_the_end_of_the_list_is_kept_or_the_answer_says_where(folder, rows, steps, names, note):
    said, bad, got = _add(folder, rows, *steps)
    assert not bad and got == [[r[0] for r in rows[:4]] + names] and (note in said if note else "(not row" not in said)


def test_row_numbers_on_a_sheet_made_in_the_same_call(folder):
    said, bad, got = _add(folder, PLAIN, {"op": "add_sheet", "name": "N"}, *[{"sheet": "N", "row": i, "values": [n, i]} for i, n in enumerate("abc", 1)])
    assert not bad and got[1] == ["a", "b", "c"] and "(not row" not in said
