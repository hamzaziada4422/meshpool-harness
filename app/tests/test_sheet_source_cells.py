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
