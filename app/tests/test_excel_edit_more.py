"""More everyday Excel edits (swarm item EXCEL): where a new row goes on less tidy sheets, what typed text becomes, rows
put in, sheets renamed, and formulas over an Excel table."""
import datetime as D

import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_edit as XE
from meshpool_harness import xl_refs as XR
from meshpool_harness import xl_values
from meshpool_harness.agent import office_mcp_server as OM


def book(tmp_path, rows, title="S", more=None):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = title
    for r in rows:
        ws.append(r)
    if more:
        more(wb, ws)
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return p


def edit(p, *ops):
    msg, err = OM.edit_office_file(str(p), list(ops), in_place=True)
    assert not err, msg
    return msg


def rows(p, sheet=None):
    wb = openpyxl.load_workbook(p)
    return [list(r) for r in (wb[sheet] if sheet else wb.active).iter_rows(values_only=True)]


# ---------------------------------------------------------------- where a row goes
HEAD = ["Date", "What", "Amount"]
D1, D2 = D.datetime(2026, 1, 1), D.datetime(2026, 1, 2)


def test_tax_and_grand_total_stay_under_the_list(tmp_path):
    p = book(tmp_path, [HEAD, [D1, "Taxi", 50], [D2, "Lunch", 30], [None, "Subtotal", "=SUM(C2:C3)"],
                        [None, "VAT", "=C4*0.14"], [None, "Total", "=C4+C5"]])
    edit(p, {"op": "add_row", "values": ["2026-01-03", "Hotel", 900]})
    assert rows(p)[3:] == [[D.datetime(2026, 1, 3), "Hotel", 900], [None, "Subtotal", "=SUM(C2:C4)"],
                           [None, "VAT", "=C5*0.14"], [None, "Total", "=C5+C6"]]


def test_a_running_balance_goes_on_and_is_no_total(tmp_path):
    p = book(tmp_path, [["What", "In", "Balance"], ["Opening", 100, "=B2"], ["Sale", 40, "=C2+B3"], ["Sale", 60, "=C3+B4"]])
    edit(p, {"op": "add_row", "values": ["Sale", 10]})
    assert rows(p)[3:] == [["Sale", 60, "=C3+B4"], ["Sale", 10, "=C4+B5"]]


def test_a_total_the_model_adds_goes_under_the_list(tmp_path):
    p = book(tmp_path, [HEAD, [D1, "Taxi", 50], [D2, "Lunch", 30]])
    edit(p, {"op": "add_row", "values": ["Total", None, "=SUM(C2:C3)"]})
    assert rows(p)[3] == ["Total", None, "=SUM(C2:C3)"]


def test_a_note_goes_under_the_total_and_a_short_item_joins_the_list(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["Cake", 40], ["Drinks", 30], ["Total", "=SUM(B2:B3)"]])
    edit(p, {"op": "add_row", "values": ["Note: prices are not final"]}, {"op": "add_row", "values": ["Candles"]})
    assert [r[0] for r in rows(p)] == ["Item", "Cake", "Drinks", "Candles", "Total", "Note: prices are not final"]
    assert rows(p)[4][1] == "=SUM(B2:B4)"


def test_the_formula_written_for_the_last_row_reads_the_row_it_lands_in(tmp_path):
    p = book(tmp_path, [["Item", "Qty", "Price", "Amount"], ["Desk", 1, 2, "=B2*C2"], ["Lamp", 3, 4, "=B3*C3"],
                        ["Total", None, None, "=SUM(D2:D3)"]])
    edit(p, {"op": "add_row", "values": ["Mug", 5, 6, "=B5*C5"]})               # the model counted 4 rows and wrote row 5
    assert rows(p)[3:] == [["Mug", 5, 6, "=B4*C4"], ["Total", None, None, "=SUM(D2:D4)"]]


def test_the_list_as_wide_as_the_row_is_the_one(tmp_path):
    p = book(tmp_path, [HEAD, [D1, "Taxi", 50], [D2, "Lunch", 30], [None], ["Prepared by", "Sara"], ["Checked by", "Omar"]])
    edit(p, {"op": "add_row", "values": ["2026-01-03", "Hotel", 900]})
    got = rows(p)
    assert got[3][1] == "Hotel" and got[4] == [None, None, None] and got[5][:2] == ["Prepared by", "Sara"]


# ---------------------------------------------------------------- what typed text becomes
@pytest.mark.parametrize("text,fmt,want", [
    ("(1,240.50)", "General", -1240.5), ("EGP 1,200", "General", 1200), ("1.240,50 €", "General", 1240.5), ("-15%", "General", -.15),
    ("٤٥٠", "General", 450), ("31/12/2026", "General", D.datetime(2026, 12, 31)), ("05/03/2026", "dd/mm/yyyy", D.datetime(2026, 3, 5)),
    ("05/03/2026", "mm/dd/yyyy", D.datetime(2026, 5, 3)), ("5 Mar 2026", "d mmm yyyy", D.datetime(2026, 3, 5)),
    ("75%", '0"%"', 75),
    # and what stays as it was typed
    ("05/03/2026", "General", None), ("00123", "General", None), ("+20 100 123 4567", "General", None), ("(1)", "General", None),
    ("4111111111111111", "General", None), ("10-12", "General", None), ("2026-13-45", "General", None), ("Q1 2026", "General", None),
    ("450", "@", None), ("1.2.3", "General", None), ("'450", "General", "450"), ("3 desks", "General", None)])
def test_typed_text(text, fmt, want):
    ws = openpyxl.Workbook().active
    ws["A1"].number_format = fmt
    XE.put(ws, ws["A1"], text)
    assert ws["A1"].value == (text if want is None else want)


def test_a_code_under_its_heading_stays_text_and_a_date_gets_room(tmp_path):
    p = book(tmp_path, [["ZIP code", "Due"], ["94110", D1]])
    edit(p, {"op": "set_cell", "cell": "A3", "value": "94107"}, {"op": "set_cell", "cell": "B3", "value": "2026-02-03"})
    ws = openpyxl.load_workbook(p).active
    assert ws["A3"].value == "94107" and ws["B3"].value == D.datetime(2026, 2, 3)
    assert ws.column_dimensions["B"].width >= 10, "the date shows as ####"


# ---------------------------------------------------------------- rows put in, sheets renamed, formats
def test_rows_are_put_in_and_everything_follows(tmp_path):
    def more(wb, ws):
        s = wb.create_sheet("Sum")
        s["A1"] = "='S'!C4"
        ws.merge_cells("A5:C5")
    p = book(tmp_path, [HEAD, [D1, "Taxi", 50], [D2, "Lunch", 30], ["Total", None, "=SUM(C2:C3)"], ["Thanks"]], more=more)
    edit(p, {"op": "insert_rows", "row": 3, "count": 2})
    wb = openpyxl.load_workbook(p)
    assert wb["S"]["C6"].value == "=SUM(C2:C5)" and wb["Sum"]["A1"].value == "='S'!C6"
    assert [str(m) for m in wb["S"].merged_cells.ranges] == ["A7:C7"]


def test_a_renamed_sheet_keeps_its_formulas(tmp_path):
    def more(wb, ws):
        wb.create_sheet("ملخص")["A1"] = "=SUM(بيانات!A1:A2)+[1]بيانات!A1"
    p = book(tmp_path, [[1], [2]], title="بيانات", more=more)
    edit(p, {"op": "rename_sheet", "sheet": "بيانات", "name": "January data"})
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames[0] == "January data" and wb["ملخص"]["A1"].value == "=SUM('January data'!A1:A2)+[1]بيانات!A1"


def test_a_number_format_is_set_on_a_range(tmp_path):
    p = book(tmp_path, [["Rate"], [.5], [.25]])
    edit(p, {"op": "set_format", "range": "A2:A3", "format": "pct"})
    assert openpyxl.load_workbook(p).active["A3"].number_format == "0.0%"


def test_references_that_only_look_like_cells_are_left_alone():
    rows_ = XR.RowMap(2, -1)
    for text in ('="A5 is text"', "=[Book2.xlsx]S!A5", "='C:\\x\\[B.xlsx]S'!A5", "=SalesT[Q1]", "=LOG10(3)", "=Other!A5", "=TAX_A5"):
        assert XR._move(text, "S", "S", rows_) == text
    assert XR._move("=SUM(A3:A9)+$B$5+C:C+SUM(4:6)", "S", "S", rows_) == "=SUM(A2:A8)+$B$4+C:C+SUM(3:5)"


# ---------------------------------------------------------------- formulas over an Excel table
def test_table_formulas_as_typed_are_worked_out(tmp_path):
    """"=[@Qty]*[@Price]" is what Excel shows; a file with that text in it does not calculate."""
    p = book(tmp_path, [["Item", "Qty", "Price", "Amount"], ["Desk", 3, 220, None], ["Lamp", 2, 30, None]],
             more=lambda wb, ws: ws.add_table(Table(displayName="SalesT", ref="A1:D3")))
    edit(p, {"op": "set_cell", "cell": "D2", "value": "=[@Qty]*[@Price]"}, {"op": "set_cell", "cell": "D3", "value": "=[@Qty]*[@Price]"},
         {"op": "set_cell", "cell": "F1", "value": "=SUM(SalesT[Amount])"}, {"op": "set_cell", "cell": "B1", "value": "Quantity"})
    ws = openpyxl.load_workbook(p).active
    assert ws["D2"].value == "=SalesT[[#This Row],[Quantity]]*SalesT[[#This Row],[Price]]"
    v = openpyxl.load_workbook(p, data_only=True).active["F1"].value
    assert (v if v is not None else (xl_values.values(p) or {}).get(("S", "F1"))) == 720


# ---------------------------------------------------------------- the file as a whole
def test_the_preview_sorts_dates_as_dates(tmp_path):
    from meshpool_harness.ui import previews as P

    def more(wb, ws):
        ws["A2"].number_format = ws["A3"].number_format = "d mmm yyyy"
    p = book(tmp_path, [["Due"], [D.datetime(2026, 2, 1)], [D.datetime(2026, 1, 15)]], more=more)
    s = P._xlsx_sheets(p)[0]
    assert [r[0] for r in s["rows"][1:]] == ["1 Feb 2026", "15 Jan 2026"] and s["days"]["1:0"] > s["days"]["2:0"]


def test_only_a_financial_model_is_checked_as_one():
    from engines.forge import validate_xlsx as V
    for tab in ("Income statement", "Balance sheet", "Cash flow", "DCF"):
        assert V._MODEL_TABS.search(tab), tab
    for tab in ("Household budget", "Income", "Bank statement", "Balance"):
        assert not V._MODEL_TABS.search(tab), tab


def test_macros_stay_in_a_macro_workbook(tmp_path):
    import zipfile
    p = book(tmp_path, [["Item", "Qty"], ["Desk", 1]])
    m = tmp_path / "m.xlsm"
    with zipfile.ZipFile(p) as a, zipfile.ZipFile(m, "w") as b:
        for n in a.namelist():
            t = a.read(n)
            if n == "[Content_Types].xml":
                t = t.replace(b"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml",
                              b"application/vnd.ms-excel.sheet.macroEnabled.main+xml").replace(
                    b"</Types>", b'<Override PartName="/xl/vbaProject.bin" ContentType="application/vnd.ms-office.vbaProject"/></Types>')
            b.writestr(n, t)
        b.writestr("xl/vbaProject.bin", b"macro")
    edit(m, {"op": "set_cell", "cell": "B2", "value": "2"})
    with zipfile.ZipFile(m) as z:
        assert z.read("xl/vbaProject.bin") == b"macro"
    assert openpyxl.load_workbook(m).active["B2"].value == 2
    msg, err = OM.edit_office_file(str(m), [{"op": "set_cell", "cell": "B2", "value": 3}], output=str(tmp_path / "plain.xlsx"))
    assert not err and "no macros" in msg
    with zipfile.ZipFile(tmp_path / "plain.xlsx") as z:
        assert "xl/vbaProject.bin" not in z.namelist() and b"macroEnabled" not in z.read("[Content_Types].xml")


def test_set_format_sets_the_look_it_was_asked_for_or_says_it_cannot(tmp_path):
    """{"wrap": true} beside a number format was dropped in silence and reported as done: the comment box of a bank's form stayed on one cut line."""
    from meshpool_harness.agent import office_mcp_server as O
    p = tmp_path / "form.xlsx"
    wb = openpyxl.Workbook()
    ws = wb.active
    ws["A1"], ws["A2"] = "one\ntwo", "x"
    ws["A1"].font = openpyxl.styles.Font(name="Arial", size=10, bold=True)
    ws.merge_cells("A1:C1")
    wb.save(p)
    said, bad = O.edit_office_file(str(p), [
        {"op": "set_format", "range": "A1:C1", "format": "General", "wrap": True, "vertical": "top"},
        {"op": "set_row_height", "row": 1, "height": 32},
        {"op": "set_format", "range": "A2", "format": {"font": "Arial", "size": 10}, "color": "#1F4E79"}], in_place=True)
    assert not bad, said
    ws = openpyxl.load_workbook(p).active
    assert ws["A1"].alignment.wrap_text and ws["A1"].alignment.vertical == "top" and ws.row_dimensions[1].height == 32
    assert (ws["A1"].font.name, ws["A1"].font.bold) == ("Arial", True)          # what was not named stays
    assert (ws["A2"].font.name, ws["A2"].font.size, ws["A2"].font.color.rgb) == ("Arial", 10, "FF1F4E79")
    said, _ = O.edit_office_file(str(p), [{"op": "set_format", "range": "A2", "format": "pct", "rotate": 90}], in_place=True)
    assert "can't set rotate" in str(said)
    assert openpyxl.load_workbook(p).active["A2"].number_format == "General"
