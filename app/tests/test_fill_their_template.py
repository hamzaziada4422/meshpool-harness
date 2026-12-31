"""The person's own template, filled exactly (31 Dec 2026: an empty template listed no cells to fill, a value for a stray cell was written and
counted, and a part of the file was lost on the way).

Doors: engines.sheets.fill_in.read(path) and fill_in.write(path, values, out), values as {"Plan!C4": 1250}. How the results are kept is free: the
tests read what is in them (build_desk.said and record)."""
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.comments import Comment
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill, Protection
from openpyxl.worksheet.datavalidation import DataValidation

import build_desk as D
from engines.forge.common import find_soffice

needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
BLANK = [f"Plan!{c}{r}" for r in (4, 5) for c in "CDE"]


def template(path, filled=False):
    """A plan of three years: two lines to fill in, a total, a rate that a formula reads, a column of remarks, and what makes a file somebody's own."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    ws["A1"] = "Plan of the shops"
    ws.append([])
    ws.append(["Line", "Unit", 2026, 2027, 2028, "Remarks"])
    ws.append(["Sales", "EGP thousand"])
    ws.append(["Wages", "EGP thousand"])
    ws.append(["Profit", "EGP thousand", "=C4-C5", "=D4-D5", "=E4-E5"])
    ws["A8"], ws["B8"], ws["C8"] = "Tax rate", "%", 0.225
    ws.append(["Tax", "EGP thousand", "=C6*$C$8", "=D6*$C$8", "=E6*$C$8"])
    blue = PatternFill("solid", fgColor="FFF9DB")
    for r in (4, 5):
        for c in "CDE":
            ws[f"{c}{r}"].fill, ws[f"{c}{r}"].protection, ws[f"{c}{r}"].number_format = blue, Protection(locked=False), "#,##0"
            if filled:
                ws[f"{c}{r}"] = 100 * r
    ws["C8"].fill, ws["C8"].font, ws["C8"].number_format, ws["C8"].protection = blue, Font(color="0000FF"), "0.0%", Protection(locked=False)
    ws["A4"].comment = Comment("Without VAT", "Mona")
    ws.protection.sheet = True
    dv = DataValidation(type="list", formula1='"Low,Base,High"')
    ws.add_data_validation(dv)
    dv.add("H1")
    ws["G1"], ws["H1"] = "Case", "Base"
    ws.conditional_formatting.add("C6:E6", CellIsRule(operator="lessThan", formula=["0"], font=Font(color="B3261E")))
    chart = BarChart()
    chart.add_data(Reference(ws, min_col=3, max_col=5, min_row=6), from_rows=True)
    ws.add_chart(chart, "G4")
    notes = wb.create_sheet("How to fill")
    notes["A1"] = "Fill in the yellow cells."
    wb.save(path)
    with zipfile.ZipFile(path, "a") as z:                                      # a part that a program writes for itself: openpyxl drops it
        z.writestr("customXml/item1.xml", '<?xml version="1.0" encoding="UTF-8"?><plan xmlns="urn:example:plan"><owner>Finance</owner></plan>')
        z.writestr("customXml/_rels/item1.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>')
    return str(path)


def parts(path) -> dict:
    with zipfile.ZipFile(path) as z:
        return {n: z.read(n) for n in z.namelist()}


# ----------------------------------------------------------------------------------------------- what there is to fill
def test_the_blank_cells_of_an_empty_template_are_listed_with_what_they_are(tmp_path):
    from engines.sheets import fill_in as F
    got = F.read(template(tmp_path / "t.xlsx"))
    for cell in BLANK:
        assert D.record(got, cell) is not None, (cell, D.said(got))
    one = D.said(D.record(got, "Plan!D5"))
    assert "Wages" in one and "2027" in one and "EGP thousand" in one and "#,##0" in one, one
    rate = D.said(D.record(got, "Plan!C8"))
    assert "Tax rate" in rate and "0.225" in rate, rate


def test_a_formula_a_heading_and_a_column_of_remarks_are_nothing_to_fill(tmp_path):
    from engines.sheets import fill_in as F
    got = F.read(template(tmp_path / "t.xlsx"))
    for cell in ("Plan!C6", "Plan!E9", "Plan!C3", "Plan!F4", "Plan!F5", "Plan!A4", "Plan!B4", "How to fill!A1"):
        assert D.record(got, cell) is None, (cell, D.said(got))


# --------------------------------------------------------------------------------------------------------- filling it
def test_what_is_written_is_there_and_every_other_part_of_the_file_is_the_same(tmp_path):
    from engines.sheets import fill_in as F
    src, out = template(tmp_path / "t.xlsx"), tmp_path / "out.xlsx"
    before = parts(src)
    F.write(src, {"Plan!C4": 5000, "Plan!C5": 3200.5, "Plan!C8": 0.25}, str(out))
    now = parts(out)
    assert parts(src) == before
    assert set(now) >= set(before), sorted(set(before) - set(now))
    changed = {n for n in before if now[n] != before[n]}
    ws, was = load_workbook(out)["Plan"], load_workbook(src)["Plan"]
    assert (ws["C4"].value, ws["C5"].value, ws["C8"].value) == (5000, 3200.5, 0.25) and ws["C6"].value == "=C4-C5"
    sheet = "xl/worksheets/sheet1.xml"
    assert sheet in changed and changed <= {sheet, "xl/workbook.xml"}, changed
    rest = lambda b: re.sub(rb"<v ?/>|<v></v>", b"", re.sub(rb'<c r="C[458]"[^>]*?(?:/>|>.*?</c>)', b"", b))
    assert rest(now[sheet]) == rest(before[sheet])
    assert ws["C4"].style_id == was["C4"].style_id and ws["C4"].number_format == "#,##0"


@needs_office
def test_the_filled_template_opens_and_works_itself_out(tmp_path):
    from engines.sheets import fill_in as F
    out = tmp_path / "out.xlsx"
    F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": 5000, "Plan!C5": 3000, "Plan!C8": 0.25}, str(out))
    ws = D.worked(out)["Plan"]
    assert ws["C6"].value == 2000 and ws["C9"].value == 500
    assert b"fullCalcOnLoad=\"1\"" in parts(out)["xl/workbook.xml"]


@pytest.mark.parametrize("cell, why", [("Plan!K40", "a stray cell"), ("Plan!C6", "a formula"), ("Plan!A4", "a label"), ("Budget!C4", "no such sheet")])
def test_a_value_that_found_no_cell_is_refused_and_named(cell, why, tmp_path):
    from engines.sheets import fill_in as F
    src, out = template(tmp_path / "t.xlsx"), tmp_path / "out.xlsx"
    got = D.said(F.write(src, {cell: 98765, "Plan!C4": 5000}, str(out)))
    assert cell in got, got
    wb, was = load_workbook(out), load_workbook(src)
    assert not [c.coordinate for c in D.cells(wb) if c.value == 98765]
    assert wb["Plan"]["C4"].value == 5000
    if cell.startswith("Plan!"):
        assert wb["Plan"][cell[5:]].value == was["Plan"][cell[5:]].value


def test_what_is_still_blank_is_named(tmp_path):
    from engines.sheets import fill_in as F
    got = D.said(F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": 5000}, str(tmp_path / "out.xlsx")))
    assert "Plan!D4" in got and "Plan!E5" in got, got


@needs_office
def test_an_error_after_filling_is_told_and_a_clean_file_has_none(tmp_path):
    from engines.sheets import fill_in as F
    src = template(tmp_path / "t.xlsx")
    wb = load_workbook(src)
    wb["Plan"]["C10"], wb["Plan"]["A10"] = "=C5/C4", "Wages of sales"
    wb.save(src)
    assert "#DIV/0!" in D.said(F.write(src, {"Plan!C4": 0, "Plan!C5": 3000}, str(tmp_path / "a.xlsx")))
    assert "#DIV/0!" not in D.said(F.write(src, {"Plan!C4": 5000, "Plan!C5": 3000}, str(tmp_path / "b.xlsx")))


# ------------------------------------------------------------------------------------------- what makes it theirs stays
def test_macros_stay(tmp_path):
    from engines.sheets import fill_in as F
    src = tmp_path / "t.xlsm"
    template(src)
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("xl/vbaProject.bin", b"\xd0\xcf\x11\xe0 not a real project")
    F.write(str(src), {"Plan!C4": 5000}, str(tmp_path / "out.xlsm"))
    assert parts(tmp_path / "out.xlsm")["xl/vbaProject.bin"] == parts(src)["xl/vbaProject.bin"]




def test_following_a_filled_example_loses_no_part_of_it(tmp_path):
    from engines.sheets import follow
    src, out = template(tmp_path / "t.xlsx", filled=True), tmp_path / "new.xlsx"
    got = follow.fill(src, {"inputs": {"Plan!C4": "2400 * 1.5", "Plan!C6": 1}, "labels": {"Plan!A1": "Plan of Acme & sons"}}, str(out))
    ws = load_workbook(out)["Plan"]
    assert ws["C4"].value == 3600 and ws["A1"].value == "Plan of Acme & sons" and ws["C6"].value == "=C4-C5"
    assert got["unknown"] == ["Plan!C6"] and got["inputs"] == 1 and got["labels"] == 1
    lost = set(parts(src)) - set(parts(out))
    assert not lost, lost


@pytest.mark.parametrize("cell", ["Plan!K40", "Plan!F4"])
def test_following_an_example_does_not_count_a_value_for_a_stray_cell(cell, tmp_path):
    """K40 and the remark beside a line: a figure there is read by nothing, and it was counted as an input that was filled."""
    from engines.sheets import follow
    src, out = template(tmp_path / "t.xlsx", filled=True), tmp_path / "new.xlsx"
    got = follow.fill(src, {"inputs": {cell: 98765, "Plan!C4": 5000}}, str(out))
    assert got["inputs"] == 1 and got["unknown"] == [cell], got
    assert not [c for c in D.cells(load_workbook(out)) if c.value == 98765]
