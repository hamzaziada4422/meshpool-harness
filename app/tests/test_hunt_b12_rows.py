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


LIST, PEN = [["Item", "Sum"], ["Tray", 5], ["Box", 7]], _row("Pen", 1)


@pytest.mark.parametrize("steps, want", [
    ([_range("A4", ["Total", "=SUM(B2:B3)"]), PEN, _range("A6", ["VAT", "=B5*0.14"])],                     # the total, not the new row
     [*LIST, ["Pen", 1], ["Total", "=SUM(B2:B4)"], ["VAT", "=B5*0.14"]]),
    ([_range("A6", ["Notes"], ["n1"]), PEN, _cell("A8", "n2")], [*LIST, ["Pen", 1], [None, None], ["Notes", None], ["n1", None], ["n2", None]]),
    ([_cell("A6", "Notes"), PEN, _cell("A7", "n1")], [*LIST, ["Pen", 1], [None, None], ["Notes", None], ["n1", None]]),
    ([_range("A6", ["Sum", "=SUM(B2:B4)"]), PEN, _cell("B7", "=B4*2")], [*LIST, ["Pen", 1], [None, None], ["Sum", "=SUM(B2:B4)"], [None, "=B4*2"]]),
    ([_range("E1", ["x"], [1], [2], [3], [4]), PEN, _cell("E6", 5)],                                      # a column beside the list
     [[*r, None, None, x] for r, x in zip([*LIST, ["Pen", 1], [None] * 2, [None] * 2], ["x", 1, 2, 3, 4, 5])]),
])
def test_what_a_step_wrote_under_a_list_before_the_new_row_is_where_it_says(tmp_path, steps, want):
    assert _book(tmp_path, steps, LIST)[1] == {"Rota": want}


STOCK = [["Item", "In", "Out", "Balance"], *([x, 9, 1, f"=B{i}-C{i}"] for i, x in enumerate("abcd", 2)), ["Total", "=SUM(B2:B5)", "=SUM(C2:C5)", "=SUM(D2:D5)"]]
RUNNING = [["Day", "In", "Share", "Balance"], ["Mon", 5, "=B2/SUM($B$2:$B$5)", "=B2"], *([x, 5, f"=B{i}/SUM($B$2:$B$5)", f"=D{i - 1}+B{i}"] for i, x in enumerate("abc", 3))]


def _between(row, *lines):
    return [{"op": "insert_rows", "row": row, "count": len(lines)}, _range(f"A{row}", *lines)]


@pytest.mark.parametrize("rows, steps, told", [
    (STOCK, _between(4, ["new", 5, 1]), ["D4 on Rota is empty; rows 3 and 5 have a formula there"]),
    (STOCK, _between(4, ["new", 5, 1], ["two", 5, 1]), ["D4 on Rota is empty; rows 3 and 6", "D5 on Rota is empty; rows 3 and 6"]),
    (RUNNING, _between(5, ["new", 5]), ["C5, D5 on Rota are empty; rows 4 and 6"]),             # a balance that reads the line above
    (STOCK, [_row("end", 1, 1), *_between(3, ["new", 5, 1])], ["D3 on Rota is empty"]),
])
def test_formulas_left_out_of_a_line_put_in_between_are_named(tmp_path, rows, steps, told):
    said, got = _book(tmp_path, steps, rows)
    assert all(t in said for t in told) and said.count("have a formula there") == len(told)
    assert [None] in [r[3:] for r in got["Rota"]]                                               # said, not filled


@pytest.mark.parametrize("steps", [
    _between(4, ["new", 5, 1, "=B4-C4"]), _between(4, ["new", 5, 1, 4]),                         # filled
    _between(4, []), _between(4, ["Group 2"]), _between(4, ["Subtotal", "=SUM(B2:B3)", "=SUM(C2:C3)"]),
    _between(6, ["new", 5, 1]), _between(2, ["new", 5, 1]),                                      # no line on one side of it
    [*_between(4, ["new", 5, 1]), {"op": "delete_rows", "row": 4}], [_row("new", 5, 1)],
])
def test_nothing_is_named_where_no_formula_is_missing(tmp_path, steps):
    assert "have a formula there" not in _book(tmp_path, steps, STOCK)[0]


@pytest.mark.parametrize("rows, steps, told", [
    (RUNNING, _between(5, ["new", 5]), "D6 on Rota still reads row 4, the row above the new one: if the sum goes on through row 5, set_cell it"),
    (RUNNING, _between(5, ["new", 5], ["two", 5]), "D7 on Rota still reads row 4, the row above the new ones: if the sum goes on through row 6, set_cell it"),
    (RUNNING, _between(5, ["new", 5, 0.2, "=D4+B5"]), "D6 on Rota still reads row 4"),             # its own balance is there, the next one leaves it out
    (RUNNING, [*_between(5, ["new", 5, 0.2, "=D4+B5"]), _cell("D6", "=D5+B6")], ""), (RUNNING, _between(5, ["May"]), ""), (STOCK, _between(4, ["new", 5, 1]), ""),
    ([["Day", "In", "Index"], *([x, 5, f"=B{i}/$B$2"] for i, x in enumerate("abcd", 2))], _between(3, ["new", 5]), ""),      # the first line is the base of all
])
def test_a_balance_that_goes_on_past_the_new_line_is_named(tmp_path, rows, steps, told):
    said = _book(tmp_path, steps, rows)[0]
    assert told in said and ("still read" in said) == bool(told)


def test_lines_that_are_not_alike_ask_for_nothing(tmp_path):
    rows = [["Item", "Cost", "Price"], ["a", 1, "=B2*2"], ["b", 1, "=B3*3"], ["c", 1, "=B4*4"]]
    assert "have a formula there" not in _book(tmp_path, _between(3, ["new", 5]), rows)[0]
