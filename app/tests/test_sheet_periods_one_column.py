"""One column for one period on every sheet that sheet.py makes (31 Dec 2026: lines with a unit started one column later than a table by year, so 2027
stood in C on one tab and in D on another).

Doors: sheet.py of the skill excel-model, b.periods, s.lines and s.table with the periods as its headings, and what b.save() returns."""
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
YEARS = [2026, 2027, 2028]
HEAD = ["Line", *map(str, YEARS)]


def _at(path) -> dict:
    """{sheet: the column of 2026}"""
    return {ws.title: c.column_letter for ws in load_workbook(path).worksheets for row in ws.iter_rows() for c in row if str(c.value) == "2026"}


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_a_table_by_period_stands_under_the_same_columns_as_the_lines(tmp_path):
    b = K.Book()
    b.periods(YEARS, units=True)
    s = b.sheet("Model", "Model")
    s.lines([("Units", [10, 11, 12], "#,##0", "pcs"), ("Price", [5, 6, 7])])
    t = b.sheet("Summary", "Summary").table([*HEAD, "Change"], [["Sales", "=[2027]-1", 80, "=[2027]*2", "=[2028]/[2026]-1"], ["Costs", 1, 2, 3, "=[2028]/[2026]-1"]], total="Total", formats={"Change": "0.0%"})
    b.sheet("Front", "Front").table(["What", "Now"], [["Sales 2027", "=" + t.at("2027", "Sales")], ["All of 2028", f"=SUM({t.at('2028')})"]])
    assert b.save(tmp_path / "a.xlsx") == []
    assert _at(tmp_path / "a.xlsx") == {"Model": "C", "Summary": "C"}
    wb = D.worked(tmp_path / "a.xlsx")
    assert [c.value for c in wb["Summary"][5]] == ["Sales", None, 79, 80, 160, pytest.approx(160 / 79 - 1)] or [c.value for c in wb["Summary"][4]] == ["Sales", None, 79, 80, 160, pytest.approx(160 / 79 - 1)]
    assert [D.find(wb["Front"], n).offset(0, 1).value for n in ("Sales 2027", "All of 2028")] == [80, 163]
    total = D.find(wb["Summary"], "Total", exact=True).row
    assert [wb["Summary"].cell(total, c).value for c in (2, 3, 4, 5)] == [None, 80, 82, 163]


def test_a_table_whose_formulas_name_its_own_cells_stays_and_is_named(tmp_path):
    """A column more would turn B4 into another figure: nothing moves, and save() says so."""
    b = K.Book()
    b.periods(YEARS, units=True)
    b.sheet("Model", "Model").lines([("Units", [10, 11, 12])])
    b.sheet("Summary", "Summary").table(HEAD, [["Sales", 70, "=B4*2", "=C4*2"]])
    said = b.save(tmp_path / "a.xlsx")
    assert load_workbook(tmp_path / "a.xlsx")["Summary"]["C4"].value == "=B4*2"
    assert len(said) == 1 and "Summary" in said[0] and "Model" in said[0] and "2026" in said[0], said


def test_a_formula_elsewhere_that_names_a_moved_cell_by_hand_is_named(tmp_path):
    b = K.Book()
    b.periods(YEARS, units=True)
    b.sheet("Model", "Model").lines([("Units", [10, 11, 12])])
    b.sheet("Summary", "Summary").table(HEAD, [["Sales", 70, 80, 90]])
    ws = b.wb.create_sheet("By hand")
    ws["A1"], ws["B1"] = "Sales", "=Summary!B4"
    said = "\n".join(b.save(tmp_path / "a.xlsx"))
    assert "By hand!B1" in said and "Summary" in said, said


def test_units_that_would_not_be_seen_are_named(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    b.sheet("Model", "Model").lines([("Units", [10, 11, 12], "#,##0", "pcs")])
    said = b.save(tmp_path / "a.xlsx")
    assert len(said) == 1 and "units=True" in said[0] and "Units" in said[0], said


def test_tables_by_year_without_periods_are_compared(tmp_path):
    b = K.Book()
    b.sheet("Sales", "Sales").table(HEAD, [["Home", 1, 2, 3]])
    b.sheet("Costs", "Costs").table(["Line", "Unit", *HEAD[1:]], [["Rent", "EGP", 1, 2, 3]])
    said = b.save(tmp_path / "a.xlsx")
    assert len(said) == 1 and "Sales" in said[0] and "Costs" in said[0] and "b.periods" in said[0], said


@pytest.mark.parametrize("one, two", [
    (["Line", "Low", "Now", "High"], ["Line", "Why", "Low", "Now", "High"]), (HEAD, HEAD), (["Line", "2026", "2027"], ["Line", "Unit", "2026", "2027"]),
    (["Line", "Q1", "Q2", "Q3"], ["Line", "2026", "2027", "2028"])], ids=["no periods", "the same columns", "two years compared", "other periods"])
def test_right_tables_raise_no_word(one, two, tmp_path):
    b = K.Book()
    for n, h in (("One", one), ("Two", two)):
        b.sheet(n, n).table(h, [["Home", *([1] * (len(h) - 1))]])
    assert b.save(tmp_path / "a.xlsx") == []


def test_a_script_without_units_is_as_it_was(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    b.sheet("Model", "Model").lines([("Units", [10, 11, 12])])
    b.sheet("Summary", "Summary").table(HEAD, [["Sales", 70, "=B4*2", "=C4*2"]])
    b.sheet("Two years", "Two years").table(["Line", "2027", "2028"], [["Sales", 1, 2]])
    assert b.save(tmp_path / "a.xlsx") == [] and _at(tmp_path / "a.xlsx") == {"Model": "B", "Summary": "B"}
