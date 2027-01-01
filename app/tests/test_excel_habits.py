"""A change follows the workbook's own habits: percent kept as 0.08 or as 8, colours of inputs, the look of a row, the sign of costs. Before, "change growth to 8"
typed 8 into a cell shown as a percentage: 800% growth, and nothing was said (PR 3 part b)."""
import subprocess
import sys
from pathlib import Path

import openpyxl
import pytest
from openpyxl.styles import Font

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import edit, formulas, make, names_cell, shown

ROOT = Path(__file__).resolve().parents[2]


def put(sheet, cell, value, **more):
    return {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value, **more}


def colour(p, sheet, cell):
    c = openpyxl.load_workbook(p)[sheet][cell].font.color
    return c.rgb if c is not None and isinstance(c.rgb, str) else None


# ---------------------------------------------------------------- 8 is 8% where the workbook says so
@pytest.mark.parametrize(("typed", "want"), [(8, .08), ("8", .08), ("8%", .08), ("8.5", .085), (12, .12), ("٨", .08), ("٨٪", .08), ("8,5%", .085), ("8,5", .085), ("٪٨", .08), (.08, .08), ("0.08", .08), (0, 0), (-3, -.03)])
def test_a_rate_in_a_percent_cell(tmp_path, typed, want):
    p = make("appendix", tmp_path)
    msg = edit(p, put("Inputs", "B2", typed))
    assert formulas(p)["Inputs", "B2"] == pytest.approx(want)
    if isinstance(typed, int) and typed:                                # read as a percentage, and that is said
        assert f"{typed}%" in msg
    assert shown(p, "Model", "C2") == pytest.approx(100 * (1 + want))


def test_a_rate_in_a_workbook_that_keeps_whole_numbers(tmp_path):
    p = make("macros", tmp_path)                                        # growth stands there as 6, and each formula divides by 100
    edit(p, put("Inputs", "B2", 8))
    assert formulas(p)["Inputs", "B2"] == 8 and shown(p, "Model", "C2") == pytest.approx(540)
    edit(p, put("Inputs", "B3", "33%"))
    assert formulas(p)["Inputs", "B3"] == pytest.approx(33)


def test_rates_in_a_range_and_a_new_row(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, {"op": "set_range", "sheet": "Inputs", "start": "B2", "values": [[8], [35], [.2]]})
    assert [formulas(p)["Inputs", f"B{r}"] for r in (2, 3, 4)] == pytest.approx([.08, .35, .2])


RIGHT = {   # what may not be touched: (book, sheet, cell, what is typed, what must stand there)
    "a multiple": (lambda: AB.book(S=[("Exit multiple", 8.5)]), "S", "B1", 9, 9),
    "a year": (lambda: AB.book(S=[("First year", 2026)]), "S", "B1", 2027, 2027),
    "units": (lambda: AB.book(S=[("Units", 100)]), "S", "B1", 8, 8),
    "a cost typed as a cost": (lambda: AB.small(), "Model", "D4", -6, -6),
    "text": (lambda: AB.small(), "Inputs", "B5", "High", "High"),
}


@pytest.mark.parametrize("case", RIGHT)
def test_a_workbook_without_that_habit_is_left_alone(tmp_path, case):
    build, sheet, cell, value, want = RIGHT[case]
    p = tmp_path / "b.xlsx"
    build().save(p)
    before = openpyxl.load_workbook(p)[sheet][cell]
    edit(p, put(sheet, cell, value))
    after = openpyxl.load_workbook(p)[sheet][cell]
    assert after.value == want and after.number_format == before.number_format and after.font.color == before.font.color


def test_a_growth_above_all_others_typed_as_a_fraction_stays(tmp_path):
    wb = AB.fast_growth()                                               # 250% growth in a start-up, kept as 2.5
    for r in range(2, 6):
        wb["Inputs"][f"B{r}"].number_format = "0%"
    p = tmp_path / "b.xlsx"
    wb.save(p)
    edit(p, put("Inputs", "B2", 2.2))
    assert formulas(p)["Inputs", "B2"] == 2.2


# ---------------------------------------------------------------- looks
def test_an_empty_cell_takes_the_look_of_its_row(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, put("Model", "E2", 133.1), put("Model", "E4", -5))
    m = openpyxl.load_workbook(p)["Model"]
    assert m["E2"].number_format == "#,##0.0" and colour(p, "Model", "E4") == "000000FF" == colour(p, "Model", "D4")


def test_a_figure_typed_over_a_formula_gets_the_input_colour(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, put("Model", "D2", 130, replace_formula=True))
    m = openpyxl.load_workbook(p)["Model"]
    assert m["D2"].value == 130 and colour(p, "Model", "D2") == "000000FF" and m["D2"].number_format == "#,##0.0"
    p = tmp_path / "plain.xlsx"                                         # no colours in this one, so none is brought in
    AB.small().save(p)
    edit(p, put("Model", "D2", 130, replace_formula=True))
    assert colour(p, "Model", "D2") in (None, "FF000000")


def test_a_formula_put_over_an_input_loses_the_input_colour(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, put("Model", "D4", "=C4*1.1"))
    assert colour(p, "Model", "D4") != "000000FF"


def test_a_colour_of_the_persons_own_stays(tmp_path):
    p = make("appendix", tmp_path)
    wb = openpyxl.load_workbook(p)
    wb["Model"]["D3"].font = Font(color="FFC00000", bold=True)
    wb.save(p)
    edit(p, put("Model", "D3", "=D2*Inputs!$B$3+1"))
    assert colour(p, "Model", "D3") == "FFC00000"


# ---------------------------------------------------------------- signs
def test_a_cost_against_the_sign_of_its_row_is_written_and_named(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, put("Model", "D4", 6)).replace(str(p), "")             # the row holds -5, -5, -5
    assert formulas(p)["Model", "D4"] == 6 and names_cell(msg, "Model", "D4") and "sign" in msg.lower()
    p = make("appendix", tmp_path)
    assert "sign" not in edit(p, put("Model", "D4", -6)).replace(str(p), "").lower()
    p = make("merged", tmp_path)                                        # a row with both signs has no habit
    edit(p, put("Plan", "C5", -3))
    assert "sign" not in edit(p, put("Plan", "D5", -4)).replace(str(p), "").lower()


# ---------------------------------------------------------------- the edit exam (measure 3)
EXAM = ROOT / "testkit" / "edit_exam.py"


def test_the_edit_exam_says_how_its_cases_are_written():
    got = subprocess.run([sys.executable, str(EXAM), "--help"], capture_output=True, text=True, timeout=60)
    assert got.returncode == 0 and "cases.json" in got.stdout and "operations" in got.stdout and "Exit code" in got.stdout


def test_a_file_that_is_no_exam_is_refused(tmp_path):
    (tmp_path / "cases.json").write_text("{not json")
    got = subprocess.run([sys.executable, str(EXAM), str(tmp_path)], capture_output=True, text=True, timeout=60)
    assert got.returncode == 2 and "Traceback" not in got.stderr and "cases.json" in got.stdout + got.stderr


def test_the_twenty_books_differ_and_open(tmp_path):
    assert len(EB.BOOKS) == 20
    for name in EB.BOOKS:
        p = make(name, tmp_path)
        assert None not in EB.stored(p).values(), name                  # Excel stores every result
        assert EB.parts(p)["docProps/app.xml"].count(b"Microsoft Excel") == 1
