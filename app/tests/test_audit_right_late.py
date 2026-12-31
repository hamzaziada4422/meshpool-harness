"""Right workbooks that were still told of a fault on 31 December 2026, and beside each the real slip of its kind, which has to be found."""
import openpyxl
import pytest
from openpyxl.comments import Comment

from engines.forge.common import find_soffice
from engines.sheets import audit
from meshpool_harness import office_finish

pytestmark = pytest.mark.skipif(not find_soffice(), reason="needs LibreOffice")


def book(**sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, cells in sheets.items():
        ws = wb.create_sheet(name.replace("_", " "))
        for k, v in cells.items():
            ws[k] = v
    return wb


def rows(first, *lines):
    return {f"{openpyxl.utils.get_column_letter(c)}{r}": v for r, line in enumerate(lines, first) for c, v in enumerate(line, 1) if v is not None}


def told(tmp_path, wb):
    """[(rule, cell, level, fix)] of the audit; the gate at the end of the turn may say no more faults than it."""
    p = tmp_path / "b.xlsx"
    wb.save(p)
    got = [(f["rule"], f["where"], f["level"], f["fix"]) for f in audit.report(str(p))["findings"]]
    gate = office_finish.check_file(tmp_path, p.name, request="a workbook")
    assert not gate["error"], gate["error"]
    fails = {x["rule"] for x in gate["fails"] if x["rule"].startswith(("logic:", "X3"))}
    assert fails <= {"X3"} | {f"logic:{r}" for r, _, level, _ in got if level == "fault"} and ("X3" not in fails or any(r in ("balance", "not_equal") for r, *_ in got)), gate["fails"]
    return got


def faults(got):
    return [(r, w) for r, w, level, _ in got if level == "fault"]


# ---------------------------------------------------------------- a part of a list that takes another figure
def parts_of_a_group(slip=None):
    names = ("Pumps", "Valves", "Cables", "Smart meters", "Central costs")
    i = rows(4, ("Part", "Revenue", "EBITDA", "Multiple"), *zip(names, (320, 140, 210, 46, 12), (48.2, 19.5, 31.4, -5.1, -6.2), (8.5, 8, 7.5, 1.4, 7)))
    lines = [(n, f"=Inputs!$C${r}", "Revenue" if r == 8 else "EBITDA", "=Inputs!$B$8" if r == 8 else f"=B{r}", f"=Inputs!$D${r}", f"=D{r}*E{r}") for r, n in enumerate(names, 5)]
    s = rows(4, ("Part", "Group EBITDA", "Valued on", "Amount valued", "Multiple", "Enterprise value"), *lines, ("Enterprise value", None, None, None, None, "=SUM(F5:F9)"))
    return book(Inputs=i, SOTP=s | (slip or {}))


def test_a_part_valued_on_another_figure_is_no_slipped_reference(tmp_path):
    got = told(tmp_path, parts_of_a_group())
    assert faults(got) == [] and all(fix is None for *_, fix in got), got


@pytest.mark.parametrize("cell, slip", [("D6", {"D6": "=B7", "D8": "=B8"}), ("F6", {"F6": "=D6*E5"})])
def test_a_reference_one_cell_away_is_still_found(cell, slip, tmp_path):
    got = told(tmp_path, parts_of_a_group(slip))
    assert ("odd_one", f"SOTP!{cell}") in faults(got) or ("odd_row", f"SOTP!{cell}") in faults(got), got


# ---------------------------------------------------------------- a unit cell that the row works with
GIVEN = [("Media", 612, "GBP thousand"), ("Agency", 455, "GBP thousand"), ("Tools", 290, "GBP thousand"), ("Content", 84, "GBP thousand"), ("Events", 168100, "GBP"), ("Staff", 148200, "GBP")]


def costs(total):
    lines = [(n, v, u, f'=IF(C{r}="GBP thousand",B{r}*1000,B{r})', f"=D{r}/D$11") for r, (n, v, u) in enumerate(GIVEN, 5)]
    return book(CAC=rows(4, ("Line", "Amount as given", "Unit as given", "All, GBP", "Share"), *lines, ("Total", None, None, total)))


def test_a_formula_that_reads_the_unit_beside_it_is_in_the_unit_of_its_column(tmp_path):
    assert faults(told(tmp_path, costs("=SUM(D5:D10)"))) == []


def test_the_figures_as_given_are_still_in_two_units(tmp_path):
    assert ("scale", "CAC!D11") in faults(told(tmp_path, costs("=SUM(B5:B10)")))
