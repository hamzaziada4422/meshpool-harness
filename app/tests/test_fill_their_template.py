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


# ------------------------------------------------------------------------------------- templates as people really have them
def _saved(path, rows, name="Report", **bold):
    wb = Workbook()
    ws = wb.active
    ws.title = name
    for r in rows:
        ws.append(list(r))
    wb.save(path)
    return str(path)


def test_a_plain_grid_without_any_mark_is_one_to_fill_and_words_go_into_its_remarks(tmp_path):
    from engines.sheets import fill_in as F
    src = _saved(tmp_path / "t.xlsx", [["Shop report, EGP"], ["Shop:"], ["Line", "Jan 2026", "Feb 2026", "Explanation"], ["Sales"], ["Returns"], ["Total", "=B4+B5", "=C4+C5"]])
    assert {x["cell"] for x in F.read(src)["fill"]} == {"Report!B2", "Report!B4", "Report!C4", "Report!B5", "Report!C5"}
    got = F.write(src, {"Report!B2": "Maadi", "Report!B4": "١٢٬٥٠٠", "Report!B5": "(1,250)", "Report!D4": "A new entrance", "Report!D5": 5}, str(tmp_path / "out.xlsx"))
    ws = load_workbook(tmp_path / "out.xlsx")["Report"]
    assert (ws["B2"].value, ws["B4"].value, ws["B5"].value, ws["D4"].value, ws["D5"].value) == ("Maadi", 12500, -1250, "A new entrance", None)
    assert [x["cell"] for x in got["not_placed"]] == ["Report!D5"] and "Explanation" in got["not_placed"][0]["why"] and got["blank"] == ["Report!C4", "Report!C5"]


def test_a_finished_model_has_no_blank_cell_to_fill(tmp_path):
    """The first year of a growth rate, a line of words under a table and the years beside a single rate stay empty for good."""
    from engines.sheets import fill_in as F
    wb = load_workbook(_saved(tmp_path / "t.xlsx", [["EGP m", 2026, 2027, 2028], ["Sales", 100, 110, 121], ["Growth", None, "=C2/B2-1", "=D2/C2-1"], ["Average growth", "=AVERAGE(B3:D3)"], ["Tax rate", 0.225],
                                                      ["Tax", "=B2*$B$5", "=C2*$B$5", "=D2*$B$5"], ["Growth is of the year before"]]))
    for c in "BCD":
        wb["Report"][f"{c}5"].font = Font(color="0000FF")
    wb.save(tmp_path / "t.xlsx")
    assert not [x["cell"] for x in F.read(str(tmp_path / "t.xlsx"))["fill"] if x.get("blank")]


@needs_office
def test_a_file_that_excel_worked_out_shows_no_old_result(tmp_path):
    """The stored results of formulas on every sheet are brought up to date: a preview shows them before Excel does."""
    from engines.sheets import fill_in as F
    from engines.sheets.qa import recalc
    src = template(tmp_path / "t.xlsx", filled=True)
    wb = load_workbook(src)
    wb["How to fill"]["B1"] = "=Plan!C9"
    wb.save(src)
    worked = recalc(src, str(tmp_path / "worked"))
    assert load_workbook(worked, data_only=True)["How to fill"]["B1"].value == pytest.approx(-22.5)
    F.write(str(worked), {"Plan!C4": 5000}, str(tmp_path / "out.xlsx"))
    now = load_workbook(tmp_path / "out.xlsx", data_only=True)
    assert now["Plan"]["C6"].value == 4500 and now["How to fill"]["B1"].value == pytest.approx(1012.5)
    F.write(str(worked), {"Plan!C4": 5000}, str(tmp_path / "quick.xlsx"), check=False)
    assert load_workbook(tmp_path / "quick.xlsx", data_only=True)["Plan"]["C6"].value is None


def test_a_dropdown_a_merged_box_a_date_and_a_file_with_prefixed_names(tmp_path):
    import datetime as dt
    from engines.sheets import fill_in as F
    wb = Workbook()
    ws = wb.active
    ws.title = "Form"
    for r, lab in enumerate(("Borrower", "Amount", "First payment", "Paid"), 1):
        ws.cell(r, 1, lab)
        ws.cell(r, 2).fill = PatternFill("solid", fgColor="FFF9DB")
    ws["B3"].number_format = "d mmm yyyy"
    ws.merge_cells("B1:D1")
    dv = DataValidation(type="list", formula1="Lists!$A$1:$A$2")
    ws.add_data_validation(dv)
    dv.add("B4")
    ls = wb.create_sheet("Lists")
    ls["A1"], ls["A2"] = "Quarterly", "Yearly"
    wb.template = True
    wb.save(tmp_path / "t.xltx")
    new = {n: b for n, b in parts(tmp_path / "t.xltx").items()}
    with zipfile.ZipFile(tmp_path / "x.xltx", "w") as z:                    # every name with "x:" before it, as some programs write it
        for n, b in new.items():
            if n.startswith("xl/worksheets/sheet") or n == "xl/workbook.xml":
                b = re.sub(rb"<(/?)(?=[a-zA-Z])", rb"<\1x:", b).replace(b'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"', b'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"')
            z.writestr(n, b)
    for src in ("t.xltx", "x.xltx"):
        got = F.write(str(tmp_path / src), {"Form!B1": "Nile & Sons", "Form!C1": "x", "Form!B2": 2_000_000, "Form!B3": dt.date(2027, 3, 31), "Form!B4": "monthly"}, str(tmp_path / "out.xlsx"))
        why = {x["cell"]: x["why"] for x in got["not_placed"]}
        assert "Quarterly, Yearly" in why["Form!B4"] and "B1" in why["Form!C1"], why
        ws = load_workbook(tmp_path / "out.xlsx")["Form"]                    # a workbook now, no template
        assert (ws["B1"].value, ws["B2"].value, ws["B3"].value) == ("Nile & Sons", 2_000_000, dt.datetime(2027, 3, 31)), src


def test_a_source_goes_into_the_templates_own_column_or_comes_back(tmp_path):
    from engines.sheets import fill_in as F
    src = _saved(tmp_path / "t.xlsx", [["Input", "Value", "Source"], ["Rent", 1200, None], ["Wages", 900, None], ["Result", "=B2+B3"]])
    got = F.write(src, {"Report!B2": 1300}, str(tmp_path / "a.xlsx"), sources={"Report!B2": "Offer of 4 December, page 2"})
    assert load_workbook(tmp_path / "a.xlsx")["Report"]["C2"].value == "Offer of 4 December, page 2" and got["sources"] == {}
    src = _saved(tmp_path / "y.xlsx", [["Input", "2026", "2027", "Source"], ["Rent", 1200, 1250, "Lease, page 7"], ["Result", "=B2", "=C2"]])
    got = F.write(src, {"Report!C2": 1300}, str(tmp_path / "c.xlsx"), sources={"Report!C2": "Addendum"})         # 2026 still comes from the lease
    assert load_workbook(tmp_path / "c.xlsx")["Report"]["D2"].value == "Lease, page 7; C2: Addendum" and got["sources"] == {}
    got = F.write(template(tmp_path / "p.xlsx"), {"Plan!C4": 5000}, str(tmp_path / "b.xlsx"), sources={"Plan!C4": "Till report"})
    assert got["sources"] == {"Plan!C4": "Till report"}


def test_a_first_line_that_rises_is_a_line_and_no_heading(tmp_path):
    """100, 110, 121 over a formula look like the axis of a table; they are the sales."""
    from engines.sheets import fill_in as F
    src = _saved(tmp_path / "t.xlsx", [["EGP m", 2026, 2027, 2028], ["Sales", 100, 110, 121], ["Costs", "=B2*0.6", "=C2*0.6", "=D2*0.6"]])
    assert [x["cell"] for x in F.read(src)["fill"]] == ["Report!B2", "Report!C2", "Report!D2"]
    F.write(src, {"Report!C2": 115}, str(tmp_path / "out.xlsx"))
    assert load_workbook(tmp_path / "out.xlsx")["Report"]["C2"].value == 115


# ------------------------------------------------------------------------------------------------ figures given as words
@pytest.mark.parametrize("said", ["1.250,50", "1.250", "12,5", "1.234.567", "1,234,56.7", "-1.250", "n/a", "-", float("nan"), float("inf")])
def test_a_figure_that_can_be_read_two_ways_is_asked_for_again(said, tmp_path):
    """31 Dec 2026: "1.250,50" went into the plan as 1.2505 and was counted as placed; a NaN left a file that Excel can't open."""
    from engines.sheets import fill_in as F
    got = F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": said, "Plan!D4": 5}, str(tmp_path / "out.xlsx"), check=False)
    assert got["placed"] == ["Plan!D4"] and got["not_placed"][0]["cell"] == "Plan!C4" and re.search("plain number|figure belongs", got["not_placed"][0]["why"]), got
    assert load_workbook(tmp_path / "out.xlsx")["Plan"]["C4"].value is None


@pytest.mark.parametrize("said, value", [("1250.50", 1250.5), ("1,250", 1250), ("1,250.5", 1250.5), ("(1,250)", -1250), ("0.125", 0.125), ("12.5", 12.5), ("1,234,567", 1234567), ("22.125%", 0.22125), ("١٬٢٥٠٫٥", 1250.5), (1.25, 1.25)])
def test_a_plain_figure_goes_in_as_it_is(said, value, tmp_path):
    from engines.sheets import fill_in as F
    got = F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": said}, str(tmp_path / "out.xlsx"), check=False)
    assert got["not_placed"] == [] and load_workbook(tmp_path / "out.xlsx")["Plan"]["C4"].value == value


def test_words_with_a_page_break_leave_a_file_that_opens(tmp_path):
    from engines.sheets import fill_in as F
    src = _saved(tmp_path / "t.xlsx", [["Input", "Value", "Source"], ["Rent", 1200, None], ["Result", "=B2"]])
    F.write(src, {"Report!B2": 1300}, str(tmp_path / "a.xlsx"), sources={"Report!B2": "Lease,\x0c page 2"}, check=False)
    assert load_workbook(tmp_path / "a.xlsx")["Report"]["C2"].value.replace(" ", "") == "Lease,page2"


@pytest.mark.parametrize("said, value", [("1.250,50", 100), ("12,5", 100), ("1,250", 1250), ("1,000 * 1.06", 1060), ("2400 * 1.060", 2544), ("12%", 0.12)])
def test_a_plan_for_an_example_reads_figures_the_same_way(said, value, tmp_path):
    from engines.sheets import follow as FO
    src = _saved(tmp_path / "t.xlsx", [["Input", "Value"], ["Rent", 100], ["Result", "=B2"]])
    got = FO.fill(src, {"inputs": {"Report!B2": said}}, str(tmp_path / "a.xlsx"))
    assert load_workbook(tmp_path / "a.xlsx")["Report"]["B2"].value == value and bool(got["unknown"]) == (value == 100), got


def test_a_figure_given_as_words_is_a_figure_where_a_formula_works_with_it(tmp_path):
    from engines.sheets import fill_in as F
    wb = load_workbook(_saved(tmp_path / "t.xlsx", [["Price", None], ["Units", 10], ["Sales", "=B1*B2"], ["Account number", None]]))
    for at in ("B1", "B4"):
        wb["Report"][at].fill = PatternFill("solid", fgColor="FFF9DB")
    wb.save(tmp_path / "t.xlsx")
    F.write(str(tmp_path / "t.xlsx"), {"Report!B1": "1,250", "Report!B4": "0012345"}, str(tmp_path / "a.xlsx"), check=False)
    ws = load_workbook(tmp_path / "a.xlsx")["Report"]
    assert ws["B1"].value == 1250 and ws["B4"].value == "0012345"


# ------------------------------------------------------------------------------------------- formulas, and forms of labels
@needs_office
def test_a_formula_goes_into_a_cell_that_waits_for_a_figure(tmp_path):
    """31 Dec 2026: two read figures added, and a ratio of two cells of the template, were refused."""
    from engines.sheets import fill_in as F
    out = tmp_path / "out.xlsx"
    got = F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": "=5120+430", "Plan!C5": "=C4*0.6", "Plan!D4": "=SUM(C4:C5)", "Plan!D5": 100}, str(out))
    assert got["not_placed"] == [] and len(got["placed"]) == 4 and not got["errors"], got
    ws, now = load_workbook(out)["Plan"], load_workbook(out, data_only=True)["Plan"]
    assert (ws["C4"].value, ws["C5"].value) == ("=5120+430", "=C4*0.6") and [now[c].value for c in ("C4", "C5", "D4")] == [5550, 3330, 8880]
    assert D.worked(out)["Plan"]["C6"].value == 2220
    assert ws["C4"].number_format == "#,##0"


@pytest.mark.parametrize("values, why", [({"Plan!C4": "=C6*2"}, "circle"), ({"Plan!C4": "=C4+1"}, "circle"), ({"Plan!C4": "=D4+1", "Plan!D4": "=C4+1"}, "circle"), ({"Plan!C4": "=Costs!B2"}, "Costs"),
                                         ({"Plan!C4": '=HYPERLINK("http://x","y")'}, "SUM"), ({"Plan!C4": "=A4*2"}, "words"), ({"Plan!C4": "=5120+"}, "formula"), ({"Plan!C4": '="a"&"b"'}, "SUM"), ({"Plan!C6": "=1+1"}, "a formula stands there")])
def test_a_formula_that_would_not_work_is_refused(values, why, tmp_path):
    from engines.sheets import fill_in as F
    got = F.write(template(tmp_path / "t.xlsx"), {**values, "Plan!E5": 5}, str(tmp_path / "out.xlsx"), check=False)
    assert got["not_placed"][-1]["cell"] == list(values)[-1] and why in got["not_placed"][-1]["why"], got["not_placed"]


@needs_office
def test_a_formula_that_ends_in_an_error_is_told(tmp_path):
    from engines.sheets import fill_in as F
    got = F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": 10, "Plan!C5": 0, "Plan!D4": "=C4/C5", "Plan!D5": 1}, str(tmp_path / "out.xlsx"))
    assert any(e.startswith("Plan!D4") for e in got["errors"]), got


def _form(path, bold=()):
    src = _saved(path, [["Borrower"], ["Unit"], ["Year end"], [], ["Line", 2026, 2027], ["Sales", None, None], ["Costs", None, None], ["Profit", "=B6-B7", "=C6-C7"]])
    wb = load_workbook(src)
    for at in bold:
        wb["Report"][at].font = Font(bold=True)
    wb.save(src)
    return src


def test_the_head_of_a_form_is_filled_beside_its_labels(tmp_path):
    """31 Dec 2026: "Borrower:" was taken and "Borrower" was not."""
    from engines.sheets import fill_in as F
    got = F.write(_form(tmp_path / "t.xlsx"), {"Report!B1": "Nile Mills", "Report!B2": "EGP thousand", "Report!B3": "31 December", "Report!B6": 5}, str(tmp_path / "a.xlsx"), check=False)
    assert got["not_placed"] == [] and load_workbook(tmp_path / "a.xlsx")["Report"]["B2"].value == "EGP thousand", got


@pytest.mark.parametrize("cell", ["Report!C1", "Report!F2", "Report!B4", "Report!B9", "Report!D6", "Report!B1"])
def test_a_cell_beside_no_label_of_a_form_stays_empty(cell, tmp_path):
    from engines.sheets import fill_in as F
    got = F.write(_form(tmp_path / "t.xlsx", bold=["A1"]), {cell: 98765, "Report!B6": 5}, str(tmp_path / "a.xlsx"), check=False)
    assert [x["cell"] for x in got["not_placed"]] == [cell], got


def test_the_search_for_garbage_is_on_again_afterwards(tmp_path, monkeypatch):
    """It is off while a workbook is held, which took a third of the time with a million cells."""
    import gc
    from engines.sheets import fill_in as F
    seen, real = [], F.Template
    monkeypatch.setattr(F, "Template", lambda p: seen.append(gc.isenabled()) or real(p))
    F.write(template(tmp_path / "t.xlsx"), {"Plan!C4": 5000}, str(tmp_path / "out.xlsx"), check=False)
    assert gc.isenabled()
    with pytest.raises(ValueError):
        F.read(tmp_path / "t.txt")
    assert gc.isenabled()
    assert seen == [False, False]


def _weeks(path, tinted, over="", rows=()):
    """Cash over three weeks: what one week closes with opens the next, and the first opening balance is empty."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Cash"
    for r in (["EGP thousand", "Week 1", "Week 2", "Week 3"], ["Opening cash", None, "=B5", "=C5"], ["Receipts"], ["Payments"], ["Closing cash", "=B2+B3-B4", "=C2+C3-C4", "=D2+D3-D4"], *rows):
        ws.append(r)
    for at in tinted:
        ws[at].fill = PatternFill("solid", fgColor="FFF2CC")
    wb.save(path)
    return str(path)


FLOWS = [f"{c}{r}" for r in (3, 4) for c in "BCD"]


def test_an_opening_balance_that_formulas_read_is_listed_and_filled(tmp_path):
    from engines.sheets import fill_in as F
    src, out = _weeks(tmp_path / "t.xlsx", ["B2", *FLOWS]), tmp_path / "out.xlsx"
    assert [p["cell"] for p in F.read(src)["fill"]] == ["Cash!B2", *(f"Cash!{at}" for at in FLOWS)]
    flows = {f"Cash!{at}": 10 if at[1] == "3" else 4 for at in FLOWS}
    assert F.write(src, flows, str(out), check=False)["blank"] == ["Cash!B2"]
    got = F.write(src, {"Cash!B2": 100, **flows}, str(out), check=False)
    assert not got["not_placed"] and not got["blank"] and load_workbook(out)["Cash"]["B2"].value == 100


def test_an_empty_first_cell_that_no_input_mark_names_is_not_asked_for(tmp_path):
    """The first year of a growth rate is empty for good: also with a tint, when only an average passes over it, and when its row has that tint."""
    from engines.sheets import fill_in as F
    growth = ["Growth", None, "=C3/B3-1", "=D3/C3-1"]
    src = _weeks(tmp_path / "t.xlsx", ["B2", "B6", *FLOWS], rows=[growth, ["Average growth", "=AVERAGE(B6:D6)"]])
    assert "Cash!B6" not in [p["cell"] for p in F.read(src)["fill"]]
    src = _weeks(tmp_path / "u.xlsx", ["B6", "C6", "D6"], rows=[growth, ["Twice", "=B6*2", "=C6*2", "=D6*2"]])
    assert "Cash!B6" not in [p["cell"] for p in F.read(src)["fill"]]


def test_the_reason_for_an_empty_cell_that_formulas_read_is_true(tmp_path):
    from engines.sheets import fill_in as F
    src = _weeks(tmp_path / "t.xlsx", FLOWS)
    why = F.write(src, {"Cash!B2": 100}, str(tmp_path / "out.xlsx"), check=False)["not_placed"][0]["why"]
    assert why.startswith("formulas read it") and "no formula reads" not in why, why


def _with_newer_parts(path):
    """What Excel writes and openpyxl can't read: a chart of a newer kind, and a data table with its results stored."""
    from openpyxl.worksheet.formula import DataTableFormula
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["Price", 10], ["Units", 5], ["Cost", 20], ["Result", "=B1*B2-B3"]):
        ws.append(r)
    ws["E1"] = "=B4"
    for k, price in enumerate((9, 10, 11), 2):
        ws[f"D{k}"], ws[f"E{k}"] = price, price * 5 - 20
    ws["E2"] = DataTableFormula("E2:E4", dt2D=False, dtr=False, r1="B1")
    wb.save(path)
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    xml, n = re.subn(r'(<c r="E2"[^>]*><f[^>]*?(?:/>|></f>))<v\s*/?>(?:</v>)?', r"\g<1><v>25</v>", parts["xl/worksheets/sheet1.xml"].decode())
    assert n == 1
    parts["xl/worksheets/sheet1.xml"] = xml.encode()
    parts["xl/charts/chartEx1.xml"] = b'<cx:chartSpace xmlns:cx="http://schemas.microsoft.com/office/drawing/2014/chartex"/>'
    parts["[Content_Types].xml"] = parts["[Content_Types].xml"].replace(b"</Types>", b'<Override PartName="/xl/charts/chartEx1.xml" ContentType="application/vnd.ms-office.chartex+xml"/></Types>')
    with zipfile.ZipFile(path, "w") as z:
        for name, data in parts.items():
            z.writestr(name, data)
    return str(path)


def test_the_guide_names_what_a_script_loses_and_the_way_that_keeps_it(tmp_path):
    """openpyxl drops a waterfall and the first result of a data table without a word; excel_template keeps both."""
    from pathlib import Path

    from engines.sheets import fill_in as F
    src, by_script, filled = _with_newer_parts(tmp_path / "t.xlsx"), tmp_path / "script.xlsx", tmp_path / "filled.xlsx"
    stored = lambda p: load_workbook(p, data_only=True)["Plan"]["E2"].value
    has_chart = lambda p: "xl/charts/chartEx1.xml" in zipfile.ZipFile(p).namelist()
    assert stored(src) == 25 and has_chart(src)
    wb = load_workbook(src)
    wb["Plan"]["B3"] = 21
    wb.save(by_script)
    assert stored(by_script) is None and not has_chart(by_script), "openpyxl keeps them now: the sentence in the guide can go"
    F.write(src, {"Plan!B3": 21}, str(filled), check=False)
    assert stored(filled) == 25 and has_chart(filled)
    D_ = Path(F.__file__).parents[2] / "defaults" / "skills" / "excel-model-edit" / "SKILL.md"
    said = next((x for x in D_.read_text(encoding="utf-8").splitlines() if "data table" in x), "")
    assert "openpyxl" in said and "charts" in said and "excel_template" in said, said


@needs_office
def test_a_data_table_keeps_its_figures_and_that_is_told(tmp_path):
    """LibreOffice gives today's result for every line of the table: 40 stood under a price of 9, where 34 belongs."""
    from engines.sheets import fill_in as F
    out = tmp_path / "out.xlsx"
    got = F.write(_with_newer_parts(tmp_path / "t.xlsx"), {"Plan!B2": 6}, str(out))
    ws = load_workbook(out, data_only=True)["Plan"]
    assert [ws[f"E{k}"].value for k in (2, 3, 4)] == [25, 30, 35] and "Plan!E2:E4 shows the figures from before" in got["why"], got
    got = F.write(template(tmp_path / "p.xlsx"), {"Plan!C4": 6}, str(tmp_path / "o.xlsx"))
    assert got["why"] == ""


# --------------------------------------------------------------------------------------------------------- dates
def _dated_form(path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Form"
    ws["A1"] = "Loan request"
    for r, (name, fmt, v) in enumerate((("Amount", "#,##0", 500), ("First payment", "dd/mm/yyyy", None), ("Last payment", "dd/mm/yyyy", None)), 3):
        ws.cell(r, 1, name)
        c = ws.cell(r, 2, v)
        c.number_format, c.fill = fmt, PatternFill("solid", fgColor="FFF9DB")
    ws["A7"], ws["B7"] = "Days", "=B5-B4"
    wb.save(path)
    return str(path)


@pytest.mark.parametrize("said", ["2027-03-31", "31/03/2027", "31-03-2027", "31.3.2027", "31 March 2027", "March 31, 2027", "٣١ مارس ٢٠٢٧", "٣١/٠٣/٢٠٢٧", 46477, "46477",
                                  "31. März 2027", "31 mars 2027", "31-Mar-2027", "31/3/27", "2027/03/31", "2027-03-31T00:00:00", "31st March 2027", "Wednesday, 31 March 2027", "Mittwoch, 31. März 2027"])
def test_a_date_goes_into_a_cell_for_dates_however_it_is_written(said, tmp_path):
    """Review of 1 Jan 2027: only 46477 was taken."""
    from engines.sheets import fill_in as F
    got = F.write(_dated_form(tmp_path / "t.xlsx"), {"Form!B4": said}, tmp_path / "o.xlsx", check=False)
    assert not got["not_placed"], got
    c = load_workbook(tmp_path / "o.xlsx")["Form"]["B4"]
    assert str(c.value)[:10] == "2027-03-31" and c.number_format == "dd/mm/yyyy"


@pytest.mark.parametrize("said, asks", [("03/04/2027", "3 April 2027"), ("03-04-2027", "2027-03-04"), ("31/02/2027", "a date belongs there"), ("soon", "a date belongs there"), ("2027", "a date belongs there"), (1200, "a date belongs there"), ("1200", "a date belongs there"), (2027, "a date belongs there")])
def test_a_date_with_two_readings_or_none_is_asked_about(said, asks, tmp_path):
    from engines.sheets import fill_in as F
    got = F.write(_dated_form(tmp_path / "t.xlsx"), {"Form!B4": said}, tmp_path / "o.xlsx", check=False)
    assert not got["placed"] and asks in got["not_placed"][0]["why"], got


def test_the_same_day_and_month_has_one_reading(tmp_path):
    from engines.sheets import fill_in as F
    assert [str(d) for d in F.days("04/04/2027")] == ["2027-04-04"] and len(F.days("03/04/2027")) == 2


@pytest.mark.parametrize("value, stored, why", [("31/03/2027", "2027-03-31", ""), ("31 March 2027", "2027-03-31", ""), ("03/04/2027", None, "3 April 2027"), ("2027", None, "a date belongs there"), (1200, None, "a date belongs there"), ("27 or 28 March", None, "a date belongs there"), ("to be agreed", "to be agre", "")])
def test_a_date_beside_a_label_that_no_formula_reads_is_a_date_too(value, stored, why, tmp_path):
    from engines.sheets import fill_in as F
    wb = Workbook()
    ws = wb.active
    for r, name in enumerate(("Borrower", "Signing date", "First payment"), 1):
        ws.cell(r, 1, name)
    ws["B2"].number_format = ws["B3"].number_format = "dd/mm/yyyy"
    ws["A6"], ws["B6"], ws["A7"], ws["B7"] = "Amount", 500, "Twice", "=B6*2"
    wb.save(tmp_path / "f.xlsx")
    got = F.write(tmp_path / "f.xlsx", {"Sheet!B2": value, "Sheet!B1": "Harbour 2027"}, tmp_path / "o.xlsx", check=False)
    at = load_workbook(tmp_path / "o.xlsx")["Sheet"]
    assert str(at["B2"].value)[:10] == str(stored) and at["B1"].value == "Harbour 2027", got
    assert why in " ".join(x["why"] for x in got["not_placed"]), got


def test_a_cell_that_shows_months_takes_a_month():
    from engines.sheets import fill_in as F
    assert [str(d) for t in ("Mar-27", "March 2027") for d in F.days(t, True)] == ["2027-03-01"] * 2 and F.days("March 2027") == []


def test_a_time_of_day_and_a_year_of_two_digits_are_not_guessed_at():
    from engines.sheets import fill_in as F
    assert F.days("2027-03-31 14:30") == [] and [str(d) for d in F.days("31/12/99")] == ["1999-12-31", "2099-12-31"] and [str(d) for d in F.days("31/12/27")] == ["2027-12-31"]
