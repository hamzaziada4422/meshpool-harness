"""A customer's office, round 11: times written into a workbook as text. "9:05" stayed text, so "last out" was 0 and a count was 0."""
import datetime as dt

import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as O

T = dt.time


def _edit(tmp_path, *steps, rows=(), more=None):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(list(r))
    if more:
        more(wb.active)
    wb.save(tmp_path / "rota.xlsx")
    said, bad = O.edit_office_file(str(tmp_path / "rota.xlsx"), [dict(s) for s in steps], output=str(tmp_path / "out.xlsx"))
    assert not bad and "Not done" not in said, said
    return openpyxl.load_workbook(tmp_path / "out.xlsx").active


def _put(start, *rows):
    return {"op": "set_range", "start": start, "values": [list(r) for r in rows]}


@pytest.mark.parametrize("text,value,shape", [
    ("9:05", T(9, 5), "h:mm"), ("09:05", T(9, 5), "hh:mm"), ("9:05:30", T(9, 5, 30), "h:mm:ss"), ("\u0669:\u0660\u0665", T(9, 5), "h:mm"),
    ("9:05 am", T(9, 5), "h:mm AM/PM"), ("9:05 PM", T(21, 5), "h:mm AM/PM"), ("12:05 am", T(0, 5), "h:mm AM/PM"),
    ("24:00", dt.timedelta(hours=24), "[h]:mm"), ("25:10", dt.timedelta(hours=25, minutes=10), "[h]:mm"),
    *[(x, x, "General") for x in ("16:9", "3:1", "13:05 pm", "9:75", "gate 9:05", "9:05-17:30")], ("'9:05", "9:05", "General"),
])
def test_a_time_is_stored_as_one_and_shows_as_it_was_typed(tmp_path, text, value, shape):
    ws = _edit(tmp_path, {"op": "set_cell", "cell": "B2", "value": text}, _put("D2", [text]))
    assert [(c.value, c.number_format) for c in (ws["B2"], ws["D2"])] == [(value, shape)] * 2


def test_a_rota_counts_and_its_totals_show_as_times(tmp_path):
    ws = _edit(tmp_path, _put("A1", ["Name", "From", "To"], ["Tom", "9:05", "17:30"], ["Priti", "closed", "12:00"],
                              ["Last", "=MIN(B2:B3)", "=MAX(C2:C3)"], ["Sum", "=COUNT(B2:B3)", "=SUM(C2:C3)"]))
    assert [c.value for c in ws[2]] == ["Tom", T(9, 5), T(17, 30)] and ws["B3"].value == "closed"
    assert [ws[x].number_format for x in ("B4", "C4", "B5", "C5")] == ["h:mm", "h:mm", "General", "[h]:mm"]


def test_text_cells_columns_of_text_and_table_heads_stay_words(tmp_path):
    def table(ws):
        from openpyxl.worksheet.table import Table
        ws.add_table(Table(displayName="T1", ref="A1:B3"))
    texts = [("Name", "8:00"), ("a", "9:05"), ("b", "9:10")]
    ws = _edit(tmp_path, {"op": "add_row", "values": ["c", "9:20"]}, rows=texts)
    assert ws["B4"].value == "9:20"                                         # like the rest of its column
    assert _edit(tmp_path, _put("B2", ["9:05"], ["9:10"]), rows=texts)["B3"].value == T(9, 10)           # written anew: put right
    assert _edit(tmp_path, {"op": "set_cell", "cell": "B1", "value": "10:00"}, rows=texts, more=table)["B1"].value == "10:00"
    ws = _edit(tmp_path, {"op": "set_cell", "cell": "B2", "value": "9:05"}, more=lambda ws: setattr(ws["B2"], "number_format", "@"))
    assert (ws["B2"].value, ws["B2"].number_format) == ("9:05", "@")
    ws = _edit(tmp_path, {"op": "set_cell", "cell": "B2", "value": "9:05"}, more=lambda ws: setattr(ws["B2"], "number_format", "[White]0.00"))
    assert ws["B2"].value == "9:05"                                         # a format of its own that is none of a time


def test_a_total_added_under_times_does_not_start_again_at_24_hours(tmp_path):
    rows = [("Day", "Hours"), ("a", T(13, 0)), ("b", T(12, 0))]
    ws = _edit(tmp_path, {"op": "add_row", "values": ["c", "1:30"]}, {"op": "add_row", "values": ["Total", "=SUM(B2:B4)"]}, rows=rows)
    assert ws["B4"].value == T(1, 30) and ws["B5"].value == "=SUM(B2:B4)" and ws["B5"].number_format == "[h]:mm"
