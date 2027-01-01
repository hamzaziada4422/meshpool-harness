"""Edits of a workbook that lost a row or left formulas out, round 12 of the hunt."""
import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as O

HEAD = ["Name", "From"]


def _row(*values, **more):
    return {"op": "add_row", "values": list(values), **more}


def _range(start, *rows, **more):
    return {"op": "set_range", "start": start, "values": [list(r) for r in rows], **more}


def _cell(ref, value, **more):
    return {"op": "set_cell", "cell": ref, "value": value, **more}


def _book(tmp_path, steps, rows=(), sheets=()):
    """(what the tool says, the rows of each sheet with something in it)"""
    path = tmp_path / "Rota.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Rota"
    for r in rows:
        wb.active.append(r)
    for name in sheets:
        wb.create_sheet(name)
    wb.save(path)
    said, bad = O.edit_office_file(path=str(path), operations=steps, in_place=True)
    assert not bad, said
    return said, {ws.title: got for ws in openpyxl.load_workbook(path) if (got := [[c.value for c in r] for r in ws.iter_rows()])}


@pytest.mark.parametrize("steps, want", [
    ([_row(*HEAD), _range("A2", ["Tom", 9])], [HEAD, ["Tom", 9]]),                    # the heading itself was lost
    ([_row(*HEAD), _row("Tom", 9), _row("Priti", 8), _range("A4", ["First", "=MIN(B2:B3)"])],
     [HEAD, ["Tom", 9], ["Priti", 8], ["First", "=MIN(B2:B3)"]]),
    ([_row(*HEAD), _row("Tom", 9), _cell("A3", "Last")], [HEAD, ["Tom", 9], ["Last", None]]),
    ([_row("Rota"), _row(), _row(*HEAD), _row("Tom", 9), _range("A5", ["Priti", 8]), _cell("B6", "=MIN(B4:B5)")],
     [["Rota", None], [None, None], HEAD, ["Tom", 9], ["Priti", 8], [None, "=MIN(B4:B5)"]]),
    ([_row(*HEAD), _row("Tom", 9), _row("Total", "=SUM(B2:B2)"), _row("VAT", "=B3*0.1"), _range("A5", ["Gross", "=B3+B4"])],
     [HEAD, ["Tom", 9], ["Total", "=SUM(B2:B2)"], ["VAT", "=B3*0.1"], ["Gross", "=B3+B4"]]),
    ([_row(*HEAD), _row("Tom", 9), {"op": "delete_rows", "row": 2}, _cell("A2", "Priti")], [HEAD, ["Priti", None]]),
])
def test_rows_added_to_an_empty_sheet_stay_where_they_are(tmp_path, steps, want):
    assert _book(tmp_path, steps)[1] == {"Rota": want}


def test_a_new_sheet_and_two_empty_ones(tmp_path):
    said, got = _book(tmp_path, [{"op": "add_sheet", "name": "New"}, _row("a", 1, sheet="New"), _row("b", 2, sheet="New"),
                                 _row("k", 4, sheet="Two"), _row(*HEAD), _range("A3", ["c", "=Two!B1"], sheet="New"),
                                 _range("A2", ["Tom", "=New!B2"]), _cell("A2", "l", sheet="Two")], sheets=["Two"])
    assert got == {"Rota": [HEAD, ["Tom", "=New!B2"]], "Two": [["k", 4], ["l", None]], "New": [["a", 1], ["b", 2], ["c", "=Two!B1"]]}


@pytest.mark.parametrize("rows, steps, want", [
    ((), [_row("Costs"), _range("A2", HEAD, ["a", 1], ["b", 2]), _row("Total", "=SUM(B3:B4)"), _cell("B3", 5), _cell("B6", "=SUM(B3:B5)")],
     [["Costs", None], HEAD, ["a", 5], ["b", 2], ["Total", "=SUM(B3:B4)"], [None, "=SUM(B3:B5)"]]),
    ((), [_row(*HEAD), _range("A3", ["Tom", 9]), _row("Priti", 8), _cell("A2", "Night")], [HEAD, ["Night", None], ["Tom", 9], ["Priti", 8]]),
    ([HEAD, ["Tom", 9], ["Total", "=SUM(B2:B2)"]], [_row("Priti", 8), _range("A5", ["Note", 5]), _row("Ann", 7), _cell("B5", 6), _cell("A3", "Sum")],
     [HEAD, ["Tom", 9], ["Priti", 8], ["Ann", 7], ["Sum", "=SUM(B2:B4)"], ["Note", 6]]),
])
def test_rows_that_other_steps_wrote_between_two_new_ones_keep_their_place(tmp_path, rows, steps, want):
    assert _book(tmp_path, steps, rows)[1] == {"Rota": want}
