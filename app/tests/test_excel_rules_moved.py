"""A colour rule or a drop-down whose cells read others beside them still reads the same ones after a column or a row went in or out. What is wanted here
is LibreOffice 24.2.7's own answer for the same step, apart from the last test: there no one text is right for every cell of the rule."""
import openpyxl
import pytest
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.datavalidation import DataValidation

from meshpool_harness import xl_refs as XR


def moved(area, formula, axis, at, n):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.conditional_formatting.add(area, FormulaRule(formula=[formula], fill=PatternFill(bgColor="FF0000", fill_type="solid")))
    d = DataValidation(type="custom", formula1=f"={formula}")
    for piece in area.split():
        d.add(piece)
    ws.add_data_validation(d)
    XR.shift(wb, ws, axis, at, n)
    rules = [(str(c.sqref), f) for c in ws.conditional_formatting for r in c.rules for f in r.formula]
    lists = [(str(v.sqref), v.formula1.lstrip("=")) for v in ws.data_validations.dataValidation]
    assert rules == lists
    return rules


@pytest.mark.parametrize(("area", "formula", "axis", "at", "n", "want"), [
    ("B2:B9", "B2>C2", "col", 3, 1, ("B2:B9", "B2>D2")),                          # the column beside it moves away
    ("E5:E12", "E5>H5", "col", 6, 2, ("E5:E12", "E5>J5")),
    ("E5:E12", "E5>H5", "col", 6, -1, ("E5:E12", "E5>G5")),                       # and comes nearer
    ("E5:E12", "E5>C5", "col", 5, 1, ("F5:F12", "F5>C5")),                        # what it reads stays, the rule moves
    ("E5:E12", "SUM(C5:G5)>1", "col", 6, 1, ("E5:E12", "SUM(C5:H5)>1")),          # a range grows
    ("E5:E12", "E5>SUM($C5:E5)", "col", 4, 1, ("F5:F12", "F5>SUM($C5:F5)")),
    ("E5:H5", "E5>E7", "row", 6, 1, ("E5:H5", "E5>E8")),                          # rows, under a rule in one row
    ("E5:H5", "E5>E4", "row", 5, 1, ("E6:H6", "E6>E4")),
    ("E5:G12", "E5>I5", "col", 8, 1, ("E5:G12", "E5>J5")),                        # several columns that all read beyond the new one
    ("E5:G12", "E5>A5", "col", 4, 1, ("F5:H12", "F5>A5")),
])
def test_it_reads_the_same_cells_as_before(area, formula, axis, at, n, want):
    assert moved(area, formula, axis, at, n) == [want]


@pytest.mark.parametrize(("area", "formula", "axis", "at", "n", "want"), [
    ("B2:B9", "B2>C2", "col", 7, 1, ("B2:B9", "B2>C2")),                          # beyond everything
    ("B2:B9", "B2>C2", "row", 5, 1, ("B2:B10", "B2>C2")),                         # inside the rule: each row reads its own
    ("B2:B9", "B2>C2", "col", 1, 1, ("C2:C9", "C2>D2")),
    ("B2:B9", "B2>$F$1", "col", 4, 1, ("B2:B9", "B2>$G$1")),
])
def test_what_was_right_stays_right(area, formula, axis, at, n, want):
    assert moved(area, formula, axis, at, n) == [want]


def test_a_rule_most_of_whose_cells_still_read_something_is_kept():
    """E, F and G read A, B and C, and C goes: two of the three still read what they did."""
    assert moved("E5:G12", "E5>A5", "col", 3, -1) == [("D5:F12", "D5>A5")]
