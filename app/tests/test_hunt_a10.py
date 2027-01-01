"""Found in use, 1 January 2027, tenth round. Stand-ins, no network, no model."""
import pytest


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
])
def test_a_right_ledger_is_not_called_wrong(held, book, source):
    assert held(book, source) == []


@pytest.mark.parametrize("book, source, off", [
    (LEDGER + [LEDGER[2]], LEDGER, ["00418 is counted 2 times but appears 1 time"]),
    (LEDGER + [LEDGER[2]], BANK, ["00418 is counted 2 times but appears 1 time"]),
    (_with(1, Net=3060), LEDGER, ["00417 is 3,060.00 but 3,600.00"]),
    (_with(1, Gross=4230, Paid=None), _only("Gross"), ["00417 is 4,230.00 but 4,320.00"]),
    ([["Invoice", "Billed"], ["00417", 10140], ["00418", 4320], ["00419", 6048]], _only("Gross"), ["00417 is 10,140.00 but 4,320.00", "00418 is 4,320.00 but 10,140.00"]),
])
def test_an_invoice_counted_twice_or_with_anothers_amount_is_still_told(held, book, source, off):
    assert held(book, source) == off


# ---- a PDF made a moment before the workbook was changed ------------------------------------------------------------------------
ROWS = {"Plan": [["Item", "Jan"], ["Rent", 1200], ["Wages", 5300]]}


@pytest.fixture()
def made(tmp_path):
    """(the lines of the PDF, the file saved after it, seconds later) -> whether the PDF is called out of date."""
    import os

    from openpyxl import Workbook
    from reportlab.pdfgen import canvas
    from meshpool_harness import figures_match as F

    def go(lines, after, gap=1.2, fmt="#,##0"):
        pdf, src = tmp_path / "x.pdf", tmp_path / ("x.xlsx" if isinstance(after, dict) else "x.docx")
        c = canvas.Canvas(str(pdf))
        for i, x in enumerate(lines):
            c.drawString(60, 780 - 18 * i, x)
        c.save()
        if isinstance(after, dict):
            wb = Workbook()
            wb.remove(wb.active)
            for name, rows in after.items():
                ws = wb.create_sheet(name)
                for r in rows:
                    ws.append(r)
                for cell in (cell for r in ws.iter_rows() for cell in r if isinstance(cell.value, (int, float))):
                    cell.number_format = fmt
            wb.save(src)
        else:
            import docx
            d = docx.Document()
            d.add_paragraph(after)
            d.save(src)
        os.utime(pdf, (1e9, 1e9))
        os.utime(src, (1e9 + gap, 1e9 + gap))
        return [x for r in F.stale_pdfs([pdf, src]) for x in r["off"]]
    return go


SAID = ["Item Jan", "Rent 1,300", "Wages 5,300"]


@pytest.mark.parametrize("gap", [0.1, 1.9, 2.5, 60])
def test_an_old_figure_in_a_pdf_is_told_however_soon_the_workbook_was_changed(made, gap):
    assert made(SAID, ROWS, gap) == ["x.xlsx was saved after x.pdf was made. If its figures changed, make the PDF again."]


def test_an_old_figure_in_the_pdf_of_a_letter_is_told_as_soon(made):
    assert made(["Rent is 1,300 a month."], "Rent is 1,200 a month.") == ["x.docx was saved after x.pdf was made. If its figures changed, make the PDF again."]


@pytest.mark.parametrize("lines, after, gap, fmt", [
    (["Item Jan", "Rent 1,200", "Wages 5,300"], ROWS, 1.2, "#,##0"),                         # only saved again
    (SAID, ROWS, 0, "#,##0"), (SAID, ROWS, -5, "#,##0"),                                     # the same second on a coarse clock, and made after it
    (["Item Jan", "Rent ###", "Wages 5,300"], ROWS, 1.2, "#,##0"),                           # too narrow to print
    (["Item Jan", "Rent 1.2K", "Wages 5.3K"], ROWS, 1.2, '[>=1000]0.0,"K";0'),
    (["Item Jan", "Rent 1,200", "Wages 5,300"], {"Base": [["Item", "Jan"], ["Rent", 1100], ["Wages", 5100]], **ROWS}, 1.2, "#,##0"),     # one sheet of two was printed
    (["Item Jan", "Rent 1,200", "Wages 5,300"], {"Plan": [*ROWS["Plan"], ["Total", "=SUM(B2:B3)"]]}, 1.2, "#,##0"),      # not worked out yet
    ([], ROWS, 1.2, "#,##0"),                                                                # a picture of a page
    (["Rent: 1,200 a month"], "The rent comes to 1,200 each month.", 1.2, ""),               # both written by one script, in other words
])
def test_two_files_of_one_script_with_the_same_figures_raise_nothing(made, lines, after, gap, fmt):
    assert made(lines, after, gap, fmt) == []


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


def test_dates_side_by_side_are_read_together(sheet):
    from openpyxl import load_workbook
    sheet([{"op": "set_range", "start": "A1", "values": [["01/12/2026", "08/12/2026", "15/12/2026"]]}])
    assert [c.value.day for c in load_workbook("b.xlsx")["S"][1]] == [1, 8, 15]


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
