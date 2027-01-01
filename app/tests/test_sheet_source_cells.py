"""A source that names a cell of the person's own file is compared with that cell (31 Dec 2026: a whole list of inputs named the cell one row off,
because the reader shows a sheet without its empty rows). save() names each input that its cell doesn't hold, and where the figure does stand. A right
source never raises a word, and what can't be compared is left alone.

Door: sheet.py of the skill excel-model, b.source(name, file=, cell=, page=) and what b.save() returns."""
import datetime as dt
import importlib.util
from pathlib import Path

import pytest
from openpyxl import Workbook

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)


@pytest.fixture
def folder(tmp_path):
    """Costs.xlsx: a title, an empty row, a heading, figures from row 4 on, another empty row among them. The same list as a csv, and a second sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Costs"
    for at, v in {"A1": "Costs of the shops", "A3": "Item", "B3": "EGP", "A4": "Rent", "B4": 1250, "A5": "Wages", "B5": 930, "A7": "Power", "B7": 415, "A8": "Share of rent", "B8": 0.2375,
                  "A9": "Signed on", "B9": dt.datetime(2026, 3, 4), "A10": "Total", "B10": "=SUM(B4:B7)", "A11": "Notice", "B11": "ninety days", "A12": "Loan", "B12": 2_450_000,
                  "A13": "Discount", "B13": -75, "A14": "Fee", "B14": "EGP 1,300 a month", "A15": "Twice", "B15": 930, "A17": "Offer", "C17": 640}.items():
        ws[at] = v
    ws.merge_cells("C17:D18")
    wb.create_sheet("More")["B4"] = 77
    wb.save(tmp_path / "Costs.xlsx")
    (tmp_path / "Costs.csv").write_text("Item;EGP\n\nRent;1.250,50\nWages;930\nPower;415\n", encoding="utf-8")
    return tmp_path


def _said(folder, items):
    """What save() says of inputs [(value, the arguments of its source)]."""
    b = K.Book()
    x = b.sheet("Inputs", "Inputs").inputs([(f"Item {n}", v, "", b.source("Cost list", **{"file": folder / "Costs.xlsx", **at})) for n, (v, at) in enumerate(items)])
    b.sheet("Plan", "Plan").table(["Line", "2027"], [[n, "=" + c] for n, c in x.items()])
    return [f for f in b.save(folder / "Plan.xlsx") if "under 1" not in f]


def test_a_list_that_is_a_row_off_is_named_cell_by_cell(folder):
    said = _said(folder, [(1250, dict(cell="Costs!B2")), (415, dict(cell="Costs!B6")), (0.2375, dict(cell="Costs!B7"))])
    assert len(said) == 3, said
    for text, name, right in zip(said, ("Item 0", "Item 1", "Item 2"), ("B4", "B7", "B8")):
        assert name in text and "Costs.xlsx" in text and f"stands in Costs!{right}" in text, text
    assert "415" in said[2]                                                                  # what the named cell does hold


def test_a_figure_in_two_cells_gets_no_place(folder):
    said = _said(folder, [(930, dict(cell="Costs!B4"))])
    assert len(said) == 1 and "1,250" in said[0] and "stands in" not in said[0], said


@pytest.mark.parametrize("value, at", [
    (1250, dict(cell="Costs!B4")), (1250, dict(cell="Costs!$B$4")), (1250, dict(cell="'Costs'!b4")), (1250, dict(cell="B4", page="Costs")), (1250, dict(cell="B4")), (77, dict(cell="B4")),
    (1.25, dict(cell="Costs!B4")), (1.3, dict(cell="Costs!B4")), (2450, dict(cell="Costs!B12")), (2.45, dict(cell="Costs!B12")), (0.2375, dict(cell="Costs!B8")), (23.75, dict(cell="Costs!B8")),
    (0.24, dict(cell="Costs!B8")), (75, dict(cell="Costs!B13")), (dt.date(2026, 3, 4), dict(cell="Costs!B9")), (1300, dict(cell="Costs!B14")), (2180, dict(cell="Costs!B4:B5")), (930, dict(cell="Costs!B4:B7")),
    (1250, dict(cell="row 4")), (640, dict(cell="Costs!D18")), (1250.5, dict(file="Costs.csv", cell="B3")), (930, dict(file="Costs.csv", cell="line 4")), (415, dict(file="Costs.csv", cell=5)), ("=1250*12", dict(cell="Costs!B4")),
], ids=str)
def test_a_right_source_raises_no_word(value, at, folder, monkeypatch):
    monkeypatch.chdir(folder)
    assert _said(folder, [(value, at)]) == []


@pytest.mark.parametrize("value, at", [
    (2595, dict(cell="Costs!B10")), (90, dict(cell="Costs!B11")), (3, dict(page=2)), (3, {}), (3, dict(cell="the second table")), (1100, dict(cell="Costs!B4:B7")), (3, dict(file="Lease.docx", cell="B4")), (3, dict(file="Broken.xlsx", cell="A1!B4")),
], ids=["a formula that was never calculated", "a figure in words", "a page", "no place", "words", "a range it was worked out of", "another kind of file", "a file that can't be read"])
def test_what_can_not_be_compared_is_left_alone(value, at, folder, monkeypatch):
    monkeypatch.chdir(folder)
    for n in ("Lease.docx", "Broken.xlsx"):
        (folder / n).write_bytes(b"nothing to read")
    assert _said(folder, [(value, at)]) == []


def test_a_csv_is_read_by_line_and_by_cell(folder, monkeypatch):
    monkeypatch.chdir(folder)
    said = _said(folder, [(930, dict(file="Costs.csv", cell="line 3")), (415, dict(file="Costs.csv", cell="B4"))])
    assert len(said) == 2 and "stands in B4" in said[0] and "stands in B5" in said[1], said


def test_a_sheet_that_is_not_there_is_named(folder):
    said = _said(folder, [(1250, dict(cell="Cost!B4"))])
    assert len(said) == 1 and "no sheet" in said[0] and "Cost" in said[0], said


def test_a_converted_figure_is_told_how_to_show_it(folder):
    """A yearly rent out of a monthly one: the cell holds something else, and the formula says how it came about."""
    said = _said(folder, [(15000, dict(cell="Costs!B4"))])
    assert len(said) == 1 and "formula" in said[0], said


def test_the_only_figure_of_a_row_in_a_table_is_compared_too(folder):
    b = K.Book()
    src = lambda at: b.source("Cost list", file=folder / "Costs.xlsx", cell=at)
    b.sheet("Costs", "Costs").table(["Item", "EGP", "Source"], [["Rent", 1250, src("Costs!B3")], ["Power", 415, src("Costs!B7")]])
    b.sheet("Ranks", "Ranks").table(["Rank", "Item", "EGP", "Source"], [[3, "Rent", 1250, src("Costs!B4")], [9, "Wages", None, src("Costs!B5")]])     # a rank is not what the cell holds
    said = b.save(folder / "Plan.xlsx")
    assert len(said) == 1 and "Rent" in said[0] and "Costs!B4" in said[0], said


def test_a_label_beside_the_figure_is_not_its_place(folder):
    said = _said(folder, [(1250, dict(cell="Costs!A4"))])
    assert len(said) == 1 and '"Rent"' in said[0] and "stands in Costs!B4" in said[0], said


def test_a_large_file_is_read_once(folder):
    import time
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Data")
    for r in range(1, 20001):
        ws.append([r, r * 7 + 0.5, "x", None, r * 3])
    wb.save(folder / "Large.xlsx")
    t = time.monotonic()
    said = _said(folder, [(r * 7 + 0.5, dict(file=folder / "Large.xlsx", cell=f"Data!B{r + r % 2}")) for r in range(100, 160)])
    assert len(said) == 30 and time.monotonic() - t < 20, len(said)


# ----------------------------------------------------------------------- one source for a whole row or column of figures
ROWS = {"Revenue": (12_400_000, 13_150_000, 14_020_000, 15_300_000, 16_810_000), "EBITDA": (2_310_000, 2_480_000, 2_755_000, 3_120_000, 3_490_000), "Depreciation": (-410_000, -432_000, -455_500, -470_000, -498_000),
        "Interest": (-120_000, -95_000, 0, -60_000, -42_000), "Tax": (-356_000, -390_600, -460_000, -518_000, -590_000), "Net income": (1_424_000, 1_562_400, 1_839_500, 2_072_000, 2_360_000)}


@pytest.fixture
def plan(tmp_path):
    """Plan.xlsx: a title, two empty rows, the years in row 4, six lines from row 5 on, a total by formula in row 11, shares in row 13, the years again as columns on another sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Projections"
    ws["A1"] = "Projections of Alder Mills"
    for c, y in enumerate(range(2026, 2031), 2):
        ws.cell(4, c, y)
        ws.cell(3, c, f"Year {c - 1}")
        ws.cell(11, c, f"=SUM({'ABCDEF'[c - 1]}5:{'ABCDEF'[c - 1]}10)")
        ws.cell(13, c, 0.05 + c / 1000)
        ws.cell(14, c, f"{ROWS['Revenue'][c - 2] + 137_000:,}")
        ws.cell(16, c, 5)
    for r, (name, vals) in enumerate(ROWS.items(), 5):
        for c, v in enumerate((name, *vals), 1):
            ws.cell(r, c, v)
    down = wb.create_sheet("Down")
    for c, (name, vals) in enumerate(ROWS.items(), 2):
        for r, v in enumerate((name, *vals), 4):
            down.cell(r, c, v)
    twice = wb.create_sheet("Twice")
    for r in (3, 9):
        for c, v in enumerate(ROWS["Revenue"], 2):
            twice.cell(r, c, v)
    wb.save(tmp_path / "Plan.xlsx")
    (tmp_path / "Plan.csv").write_text("Line;2026;2027;2028\n\nRevenue;1.240,50;1.315;1.402\nCosts;-930;-960;-1.010\n", encoding="utf-8")
    return tmp_path


def _by_hand(folder, lines, file="Plan.xlsx"):
    """What save() says of a sheet made by hand: rows of typed figures with their source beside them, [(name, figures, the cell that the source names)]."""
    b = K.Book()
    ws = b.wb.create_sheet("Inputs")
    for r, (name, vals, at) in enumerate(lines, 5):
        for c, v in enumerate((name, *vals), 1):
            ws.cell(r, c, v)
        b.cite(ws.cell(r, len(vals) + 3), b.source("Plan of the board", file=folder / file, cell=at))
    return b.save(folder / "Out.xlsx")


def _by_table(folder, lines, file="Plan.xlsx"):
    b = K.Book()
    b.sheet("Inputs", "Inputs").table(["Line", *(str(2026 + k) for k in range(len(lines[0][1]))), "Source"], [[n, *vals, b.source("Plan of the board", file=folder / file, cell=at)] for n, vals, at in lines])
    return [f for f in b.save(folder / "Out.xlsx") if "under 1" not in f]


@pytest.mark.parametrize("make", [_by_hand, _by_table])
def test_rows_whose_ranges_are_a_row_too_high_are_named_one_by_one(make, plan):
    said = make(plan, [(n, vals, f"Projections!B{r}:F{r}") for r, (n, vals) in enumerate(ROWS.items(), 4)])
    assert len(said) == 6, said
    for r, (text, name) in enumerate(zip(said, ROWS), 5):
        assert name in text and "Plan.xlsx" in text and f"Projections!B{r - 1}:F{r - 1}" in text and f"stand in Projections!B{r}:F{r}" in text, text


@pytest.mark.parametrize("vals, at, right", [
    (ROWS["Revenue"], "Down!C5:C9", "Down!B5:B9"), (ROWS["Revenue"], "Projections!B3:F3", "Projections!B5:F5"), (ROWS["Revenue"], "Projections!C5:G5", "Projections!B5:F5"),
    ([12.4, 13.15, 14.02, 15.3, 16.81], "Projections!B4:F4", "Projections!B5:F5"), ([12.4, 13.2, 14, 15.3, 16.8], "Projections!B4:F4", "Projections!B5:F5"),
    ([410, 432, 455.5, 470, 498], "Projections!B8:F8", "Projections!B7:F7"), ([12_537_000, 13_287_000, 14_157_000, 15_437_000, 16_947_000], "Projections!B13:F13", "Projections!B14:F14"),
    ([5] * 5, "Projections!B15:F15", "Projections!B16:F16"),
], ids=["a column off", "words of the headings", "one column to the right", "in millions", "in millions, rounded", "without its sign", "figures written as text", "one figure all along"])
def test_the_row_or_column_that_holds_them_all_is_named(vals, at, right, plan):
    said = _by_hand(plan, [("Line", vals, at)])
    assert len(said) == 1 and f"stand in {right}" in said[0], said


def test_figures_that_stand_in_two_rows_get_no_place(plan):
    said = _by_hand(plan, [("Revenue", ROWS["Revenue"], "Twice!B4:F4")])
    assert len(said) == 1 and "stand in" not in said[0] and "Twice!B4:F4" in said[0], said


def test_the_one_figure_that_differs_is_named_with_its_cell(plan):
    said = _by_hand(plan, [("Revenue", (12_400_000, 13_150_000, 14_200_000, 15_300_000, 16_810_000), "Projections!B5:F5")])
    assert len(said) == 1 and "14,200,000" in said[0] and "D5" in said[0] and "14,020,000" in said[0], said


def test_a_column_of_figures_with_its_source_under_it_is_compared_too(plan):
    b = K.Book()
    ws = b.wb.create_sheet("Inputs")
    for r, v in enumerate(ROWS["EBITDA"], 5):
        ws.cell(r, 1, f"FY{2021 + r}")
        ws.cell(r, 2, v)
    ws["B4"] = "EBITDA"
    b.cite(ws["B11"], b.source("Plan of the board", file=plan / "Plan.xlsx", cell="Projections!B5:F5"))
    said = b.save(plan / "Out.xlsx")
    assert len(said) == 1 and "EBITDA" in said[0] and "stand in Projections!B6:F6" in said[0], said


def test_a_row_of_a_csv_and_a_sheet_that_is_not_there(plan):
    said = _by_hand(plan, [("Revenue", (1240.5, 1315, 1402), "B4:D4")], "Plan.csv")
    assert len(said) == 1 and "stand in B3:D3" in said[0], said
    said = _by_hand(plan, [("Revenue", ROWS["Revenue"], "Projection!B5:F5")])
    assert len(said) == 1 and "no sheet" in said[0], said


@pytest.mark.parametrize("make", [_by_hand, _by_table])
@pytest.mark.parametrize("vals, at", [
    (ROWS["Revenue"], "Projections!B5:F5"), (ROWS["Revenue"], "'Projections'!$B$5:$F$5"), (ROWS["Interest"], "Projections!B8:F8"), (ROWS["Revenue"], "Down!B5:B9"), (ROWS["Revenue"], "Twice!B9:F9"),
    ([12.4, 13.15, 14.02, 15.3, 16.81], "Projections!B5:F5"), ([12.4, 13.2, 14, 15.3, 16.8], "Projections!B5:F5"), ([410, 432, 455.5, 470, 498], "Projections!B7:F7"),
    ([12_537_000, 13_287_000, 14_157_000, 15_437_000, 16_947_000], "Projections!B14:F14"), ([5.2, 5.3, 5.4, 5.5, 5.6], "Projections!B13:F13"),
    (ROWS["Revenue"], "Projections!B11:F11"), (ROWS["Revenue"], "Projections!B4:E4"), (ROWS["Revenue"], "Projections!A4:F4"), (ROWS["Revenue"], "row 4"), (ROWS["Revenue"], "Projections!B4:F5"), (ROWS["Revenue"], "B4:F4"),
    ([1.1, 1.2, 1.3, 1.4, 1.5], "Projections!B5:F5"), ([5, 5, 5, 5, 5], "Projections!B13:F13"), ([3, 71_680_000, 9, 8, 7], "Projections!B5:F5"),
], ids=["the row", "with dollars", "with a nought", "a column of theirs", "one of two rows", "in millions", "rounded", "without the sign", "text", "as percent", "a sum never calculated", "fewer cells", "more cells",
        "a line", "two rows", "no sheet named", "worked out of them", "a round figure for each year", "their sum among other figures"])
def test_a_right_row_or_one_that_can_not_be_compared_raises_no_word(make, vals, at, plan):
    assert make(plan, [("Line", vals, at)]) == []


def test_two_sources_of_one_row_raise_no_word(plan):
    """The second one is there for comparison: the figures are those of the first."""
    b = K.Book()
    ws = b.wb.create_sheet("Inputs")
    for c, v in enumerate(("Revenue", *ROWS["Revenue"]), 1):
        ws.cell(5, c, v)
    for c, r in ((8, 5), (9, 6)):
        b.cite(ws.cell(5, c), b.source("Plan of the board", file=plan / "Plan.xlsx", cell=f"Projections!B{r}:F{r}"))
    assert b.save(plan / "Out.xlsx") == []


def test_cells_joined_in_their_file_hold_what_the_first_one_shows(plan):
    wb = Workbook()
    ws = wb.active
    ws["B4"], ws["D4"], ws["E4"] = 120, 150, 160
    ws.merge_cells("B4:C4")
    ws["B6"], ws["C6"], ws["D6"], ws["E6"] = 120, 120, 150, 160
    wb.save(plan / "Joined.xlsx")
    assert _by_hand(plan, [("Rent", (120, 120, 150, 160), "B4:E4")], "Joined.xlsx") == []


@pytest.mark.parametrize("none", ["-", "n/a", "\u2013", None])
def test_a_nought_is_what_a_dash_stands_for(none, plan):
    wb = Workbook()
    wb.active.append(["Grants", 120, none, 150, 160])
    wb.save(plan / "Grants.xlsx")
    assert _by_hand(plan, [("Grants", (120, 0, 150, 160), "B1:E1")], "Grants.xlsx") == []


def test_rows_of_a_large_file_are_found_in_a_short_time(plan):
    import time
    wb = Workbook(write_only=True)
    ws = wb.create_sheet("Data")
    for r in range(1, 20001):
        ws.append([r, r * 7 + 0.5, "x", r * 11 + 0.25, r * 3, r * 13 + 0.5])
    wb.save(plan / "Large.xlsx")
    t = time.monotonic()
    said = _by_hand(plan, [(f"Line {r}", (r * 11 + 0.25, r * 3, r * 13 + 0.5), f"Data!D{r - 1}:F{r - 1}") for r in range(1001, 1061)], "Large.xlsx")
    assert len(said) == 60 and all(f"stand in Data!D{r}:F{r}" in x for r, x in enumerate(said, 1001)) and time.monotonic() - t < 30, (time.monotonic() - t, said[:2])


# ------------------------------------------------------------------------------------- a figure and the words quoted for it
def _quoted(tmp_path, value, quote, name="Net debt", small=True):
    b = K.Book(small=small)
    x = b.sheet("Inputs", "Inputs", "EUR million").inputs([(name, value, "0.0##", b.source("Annual report", page=7, quote=quote))])
    b.sheet("Plan", "Plan").table(["Line", "2027"], [["Twice", f"={x[name]}*2"]])
    return " ".join(f for f in b.save(tmp_path / "Plan.xlsx") if "words quoted" in f), tmp_path / "Plan.xlsx"


@pytest.mark.parametrize("small", [True, False])
def test_a_figure_that_its_own_words_contradict_is_asked_about(small, tmp_path):
    """Review of 1 Jan 2027: 7.9 beside "Net debt was EUR 7.4 million" passed save(), the audit and the trace."""
    from openpyxl import load_workbook

    from engines.office_kits import tools as T
    from engines.sheets import audit, graph, sourced
    said, path = _quoted(tmp_path, 7.9, "Net debt was EUR 7.4 million at the year end", small=small)
    assert "Net debt" in said and "7.9" in said and "EUR 7.4 million" in said and "Which is right?" in said
    b = graph.Book(load_workbook(path))
    x = next(x for x in b.cells.values() if x.num and x.v == 7.9)
    assert sourced.unlike_its_words(b, x)[0] == "EUR 7.4 million" and "its words say EUR 7.4 million" in T.excel_trace(str(path), x.where)[0]
    found = [f for f in audit.report(str(path))["findings"] if f["rule"] == "unlike_its_words"]
    assert len(found) == 1 and found[0]["level"] == "question" and "7.4" in found[0]["said"], found


@pytest.mark.parametrize("value, quote, name", [
    (7.4, "Net debt was EUR 7.4 million", "Net debt"), (7400, "Net debt was EUR 7.4 million", "Net debt"), (-7.4, "Net debt was EUR 7.4 million", "Net debt"), (7.4, "Net debt was EUR 7,412 thousand", "Net debt"),
    (0.075, "The interest rate is 7.5% a year", "Interest rate"), (24, "The rent is EGP 12,000 for a term of two years", "Term"), (36, "Rent of EGP 12,000 for 36 months", "Rent"),
    (7.9, "Net debt was EUR 7.4 million, EUR 7.9 million with leases", "Net debt"), (7.9, "Net debt rose from EUR 7.4 million to EUR 8.2 million", "Net debt"), (7.9, "Net debt: see note 12 and clause 7.4", "Net debt"),
    (5, "Borrowings were EUR 7.4 million", "Net debt"), (45, "Staff of 45 in 2026", "Staff"), (0.3, "", "Net debt")])
def test_words_that_say_the_figure_or_can_not_tell_raise_nothing(value, quote, name, tmp_path):
    assert _quoted(tmp_path, value, quote, name)[0] == ""
