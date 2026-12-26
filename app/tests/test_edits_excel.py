"""Follow-up edits of a workbook the person has: the value lands as a number, a new row goes above the total, what
stands below a deleted row moves with it, and the person's own later changes, formatting and file name are kept."""
from __future__ import annotations

import datetime

import openpyxl
import pytest
from openpyxl.cell.rich_text import CellRichText, TextBlock
from openpyxl.cell.text import InlineFont
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import PatternFill
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as O
from tests.edits_files import visible, workbook


@pytest.fixture()
def book(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    monkeypatch.setattr(xl_values, "_compute", lambda *a, **k: None)          # no LibreOffice needed
    return tmp_path / workbook(tmp_path)


def edit(book, *ops):
    msg, err = O.edit_office_file(book.name, list(ops))
    assert not err and "Not done" not in msg, msg
    assert visible(book.parent) == [book.name], msg
    return msg


def sheet(book, name="Sales", **kw):
    return openpyxl.load_workbook(book, **kw)[name]


def change(book, fn):
    """The person changes the workbook in Excel."""
    wb = openpyxl.load_workbook(book)
    fn(wb)
    wb.save(book)


# ---- a number given as text -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("given, want", [("150", 150), ("1,500", 1500), ("12.5", 12.5), ("-40", -40), ("12%", 0.12)])
@pytest.mark.parametrize("op", ["set_cell", "set_range"])
def test_a_number_in_quotes_is_a_number(book, op, given, want):
    """Weak models send "150". Stored as text, the total leaves it out and Excel shows a green corner."""
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": given} if op == "set_cell" else
         {"op": "set_range", "sheet": "Sales", "start": "B2", "values": [[given]]})
    assert sheet(book)["B2"].value == want


def test_a_number_in_quotes_in_a_new_row_is_a_number(book):
    edit(book, {"op": "add_row", "sheet": "Sales", "values": ["March", "300"]})
    assert next(r for r in sheet(book).iter_rows(values_only=True) if r[0] == "March")[1] == 300


def test_a_date_in_a_date_column_is_a_date(book):
    change(book, lambda wb: wb["Sales"].__setitem__("C2", datetime.date(2026, 1, 1)))
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "C2", "value": "2026-03-01"})
    assert sheet(book)["C2"].value == datetime.datetime(2026, 3, 1) and sheet(book)["C2"].is_date


def test_a_code_in_a_text_column_stays_text(book):
    change(book, lambda wb: wb["Sales"].__setitem__("C2", "00120"))
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "C2", "value": "00130"})
    assert sheet(book)["C2"].value == "00130"


# ---- the right place ------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("op", [{"op": "add_row", "values": ["March", 300]},
                                {"op": "insert_rows", "row": 4, "values": [["March", 300]]}],
                         ids=["add_row", "insert_rows"])
def test_a_new_month_goes_above_the_total_and_is_in_it(book, op):
    edit(book, {"sheet": "Sales", **op})
    ws = sheet(book)
    assert [ws[f"A{r}"].value for r in range(2, 6)] == ["January", "February", "March", "Total"]
    assert ws["B5"].value == "=SUM(B2:B4)" and sheet(book, "Summary")["B1"].value == "=Sales!B5"
    assert ws["B4"].number_format == "#,##0.00" and not ws["B4"].font.bold and ws["A5"].font.bold
    assert ws.row_dimensions[5].height == 40


def test_a_sheet_name_in_other_capitals_is_found(book):
    edit(book, {"op": "set_cell", "sheet": "sales", "cell": "B2", "value": 150})
    assert sheet(book)["B2"].value == 150


def test_no_sheet_named_and_two_sheets_says_which_one_was_changed_or_asks(book):
    """The person looked at Summary last, so the file opens there; "January is 150" with no sheet given landed there,
    in an empty cell, and the reply said it was done."""
    change(book, lambda wb: setattr(wb, "active", 1))
    msg, err = O.edit_office_file(book.name, [{"op": "set_cell", "cell": "B2", "value": 150}])
    assert sheet(book)["B2"].value == 150 or (err and "Sales" in msg), msg


# ---- what stands below a deleted row moves with it ------------------------------------------------------------------
def _merge(wb):
    wb["Sales"]["A6"] = "Note"
    wb["Sales"].merge_cells("A6:B6")


def _link(wb):
    wb["Sales"]["A6"] = "Site"
    wb["Sales"]["A6"].hyperlink = "https://example.com/"


def _rule(wb):
    wb["Sales"].conditional_formatting.add("B3:B4", CellIsRule(operator="lessThan", formula=["0"],
                                                               fill=PatternFill("solid", bgColor="FFFF0000")))


def _list(wb):
    dv = DataValidation(type="list", formula1='"Yes,No"')
    dv.add("B4")
    wb["Sales"].add_data_validation(dv)


def _table(wb):
    s = wb["Summary"]
    for r in (("Name", "Value"), ("a", 1), ("b", 2), ("c", 3)):
        s.append(r)
    s.add_table(Table(displayName="T1", ref="A2:B5"))


@pytest.mark.parametrize("setup, where, got, want", [
    (lambda wb: None, "Sales", lambda ws: (ws.row_dimensions[3].height, ws.row_dimensions[4].height), (40, None)),
    (_merge, "Sales", lambda ws: [str(r) for r in ws.merged_cells.ranges], ["A5:B5"]),
    (_link, "Sales", lambda ws: ws["A5"].hyperlink and ws["A5"].hyperlink.ref, "A5"),
    (_rule, "Sales", lambda ws: [str(r.sqref) for r in ws.conditional_formatting], ["B2:B3"]),
    (_list, "Sales", lambda ws: [str(v.sqref) for v in ws.data_validations.dataValidation], ["B3"]),
    (_table, "Summary", lambda ws: ws.tables["T1"].ref, "A2:B4"),
], ids=["row-height", "merged-cells", "link", "colour-rule", "drop-down", "table"])
def test_deleting_a_row_moves_what_is_below_it(book, setup, where, got, want):
    change(book, setup)
    edit(book, {"op": "delete_rows", "sheet": where, "row": 2 if where == "Sales" else 3})
    assert got(sheet(book, where)) == want


# ---- kinds of change a person asks for, with no step for them today -------------------------------------------------
def test_replace_a_word_in_the_whole_workbook(book):
    edit(book, {"op": "replace_text", "find": "January", "replace": "Jan"})
    assert sheet(book)["A2"].value == "Jan" and sheet(book)["B4"].value == "=SUM(B2:B3)"


def test_rename_a_sheet_and_the_formulas_follow(book):
    edit(book, {"op": "rename_sheet", "sheet": "Sales", "name": "Revenue 2026"})
    assert sheet(book, "Summary")["B1"].value == "='Revenue 2026'!B4"


def test_make_the_column_bold_with_no_decimals(book):
    edit(book, {"op": "format", "sheet": "Sales", "range": "B2:B3", "bold": True, "number_format": "#,##0"})
    ws = sheet(book)
    assert ws["B2"].font.bold and ws["B2"].number_format == "#,##0" and ws["B4"].number_format == "#,##0.00"


def test_a_new_column_moves_the_formulas(book):
    edit(book, {"op": "insert_columns", "sheet": "Sales", "column": "B", "values": ["Units", 1, 2]})
    ws = sheet(book)
    assert ws["B1"].value == "Units" and ws["C4"].value == "=SUM(C2:C3)"
    assert sheet(book, "Summary")["B1"].value == "=Sales!C4"


def test_sort_the_rows_and_leave_the_total(book):
    edit(book, {"op": "sort", "sheet": "Sales", "range": "A2:B3", "column": "B", "descending": True})
    ws = sheet(book)
    assert [ws[f"A{r}"].value for r in (2, 3, 4)] == ["February", "January", "Total"]


# ---- the person's own work ------------------------------------------------------------------------------------------
def test_words_in_bold_inside_a_cell_stay_bold(book):
    change(book, lambda wb: wb["Sales"].__setitem__("D1", CellRichText("Note: ", TextBlock(InlineFont(b=True), "urgent"))))
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": 150})
    assert isinstance(sheet(book, rich_text=True)["D1"].value, CellRichText)


def test_a_workbook_with_sparklines_is_changed_itself(book):
    """"b (edited).xlsx" beside the file, without its sparklines, is not the change that was asked for."""
    import zipfile
    with zipfile.ZipFile(book) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    ext = (b'<extLst><ext xmlns:x14="http://schemas.microsoft.com/office/spreadsheetml/2009/9/main" '
           b'uri="{05C60535-1F16-4FD2-B633-F4F36F0B64E0}"><x14:sparklineGroups/></ext></extLst></worksheet>')
    parts["xl/worksheets/sheet1.xml"] = parts["xl/worksheets/sheet1.xml"].replace(b"</worksheet>", ext)
    with zipfile.ZipFile(book, "w") as z:
        for n, b in parts.items():
            z.writestr(n, b)
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": 150})
    with zipfile.ZipFile(book) as z:
        assert b"sparklineGroups" in z.read("xl/worksheets/sheet1.xml")
    assert sheet(book)["B2"].value == 150


def test_a_macro_workbook_is_edited_and_keeps_its_macros(book):
    import zipfile
    m = book.with_suffix(".xlsm")
    with zipfile.ZipFile(book) as z, zipfile.ZipFile(m, "w") as out:
        for n in z.namelist():
            b = z.read(n)
            if n == "[Content_Types].xml":
                b = b.replace(b"spreadsheetml.sheet.main+xml", b"MAIN").replace(
                    b"application/vnd.openxmlformats-officedocument.MAIN",
                    b"application/vnd.ms-excel.sheet.macroEnabled.main+xml").replace(
                    b"</Types>", b'<Override PartName="/xl/vbaProject.bin" '
                                 b'ContentType="application/vnd.ms-office.vbaProject"/></Types>')
            if n == "xl/_rels/workbook.xml.rels":
                b = b.replace(b"</Relationships>", b'<Relationship Id="rId99" Type="http://schemas.microsoft.com/office/'
                              b'2006/relationships/vbaProject" Target="vbaProject.bin"/></Relationships>')
            out.writestr(n, b)
        out.writestr("xl/vbaProject.bin", b"macros")
    book.unlink()
    edit(m, {"op": "set_cell", "sheet": "Sales", "cell": "B2", "value": 150})
    with zipfile.ZipFile(m) as z:
        assert z.read("xl/vbaProject.bin") == b"macros"
    assert sheet(m)["B2"].value == 150


def test_a_price_the_person_changed_by_hand_is_not_put_back(book):
    """The model read 100 and 200, the person then typed 120 for January in Excel and asked "February is 250": the
    model writes the whole column again from what it read."""
    text, err = O.read_document(book.name)
    assert not err and "100" in text
    change(book, lambda wb: wb["Sales"].__setitem__("B2", 120))
    msg, err = O.edit_office_file(book.name, [{"op": "set_range", "sheet": "Sales", "start": "B2", "values": [[100], [250]]}])
    assert sheet(book)["B2"].value == 120, msg
    assert sheet(book)["B3"].value == 250 or err, msg


# ---- true today, and to stay true -----------------------------------------------------------------------------------
def test_the_total_is_wrong_gets_a_formula_and_keeps_its_look(book):
    change(book, lambda wb: wb["Sales"].__setitem__("B4", 250))
    edit(book, {"op": "set_cell", "sheet": "Sales", "cell": "B4", "value": "=SUM(B2:B3)"})
    c = sheet(book)["B4"]
    assert c.value == "=SUM(B2:B3)" and c.font.bold and c.number_format == "#,##0.00"
    assert sheet(book)["B2"].value == 100 and sheet(book)["B3"].value == 200
