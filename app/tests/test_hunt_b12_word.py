"""Rows put into the table of a Word quote, round 12 of the hunt."""
import docx
import pytest

from meshpool_harness.agent import office_mcp_server as O

HEAD, LINES = ["Item", "Qty", "Total"], [["Tray", "10", "6,200"], ["Box", "20", "1,200"]]
CLOSE = [["Subtotal", "", "7,400"], ["Discount 5%", "", "-370"], ["VAT 14%", "", "984"], ["Total due", "", "8,014"]]
NEW = ["Candle", "12", "1,620"]


def _add(*values, **more):
    return {"op": "add_row", "table": 1, "values": list(values or NEW), **more}


def _quote(tmp_path, rows, *steps, merge=False):
    """(what the tool says, the first words of each row after the edit)"""
    d = docx.Document()
    t = d.add_table(rows=0, cols=len(rows[0]))
    for r in rows:
        for c, v in zip(t.add_row().cells, r):
            c.text = v
        if merge and len(t.rows) > 3:
            t.rows[-1].cells[1].text = ""
            t.rows[-1].cells[0].merge(t.rows[-1].cells[1])
    d.save(tmp_path / "Quote.docx")
    said, _ = O.edit_office_file(path=str(tmp_path / "Quote.docx"), operations=list(steps), in_place=True)
    rows = [[c.text.strip() for c in r.cells] for r in docx.Document(tmp_path / "Quote.docx").tables[0].rows]
    return said, [next((x for x in r if x), "") for r in rows], rows


@pytest.mark.parametrize("close", [
    CLOSE, CLOSE[:1] + CLOSE[2:], [CLOSE[0], CLOSE[2], ["Amount due", "", "8,014"]], [["", r[0], r[2]] for r in CLOSE],
    [["المجموع الفرعي", "", "7400"], ["ضريبة 14%", "", "984"], ["الإجمالي المستحق", "", "8014"]]])
@pytest.mark.parametrize("more", [{}, {"after": 3}, {"after_row": 3}, {"row": 4}])
def test_a_new_item_goes_under_the_last_item(tmp_path, close, more):
    said, names, _ = _quote(tmp_path, [HEAD, *LINES, *close], _add(**more))
    assert names == ["Item", "Tray", "Box", "Candle", *[next(x for x in r if x) for r in close]] and "added row 4 to table 1" in said


@pytest.mark.parametrize("rows, step, merge, want", [
    ([HEAD, *LINES, *CLOSE], _add(), True, ["Tray", "Box", "Candle", "Subtotal"]),
    ([HEAD, LINES[0], ["", "", ""], *CLOSE], _add(["a", "1", "2"], ["b", "1", "2"]), False, ["Tray", "a", "b", "Subtotal"]),
    ([HEAD, *LINES, *CLOSE], _add(["a", "1", "2"], ["b", "1", "2"], row=3), False, ["Tray", "a", "b", "Box"])])
def test_merged_labels_blank_rows_and_several_at_once(tmp_path, rows, step, merge, want):
    assert _quote(tmp_path, rows, step, merge=merge)[1][1:5] == want


@pytest.mark.parametrize("rows, at, hint", [
    ([HEAD, *LINES, ["Total", "", "7,400"]], 4, False),
    ([HEAD, *LINES], 4, False),
    ([HEAD, *LINES, ["Delivery", "", "50"], ["Setup", "", "5"]], 6, False),          # lines with an empty cell, no total
    ([HEAD, *LINES, ["Delivery", "", "50"], ["Total", "", "7,450"]], 5, True),
    ([HEAD, *LINES, CLOSE[0], ["Phase 2", "", ""], ["Cup", "3", "4"], ["Total", "", "7,404"]], 7, False),
    ([HEAD, *LINES, CLOSE[0], ["Phase 2", "", ""], ["Cup", "", "4"], ["Total", "", "7,404"]], 7, True),
    ([HEAD, LINES[0], ["Total station rental", "1", "500"], ["Total", "", "6,700"]], 4, False),
    ([["Item", "Amount"], ["Tray", "5"], ["Subtotal", "5"], ["VAT", "1"], ["Total", "6"]], 5, True),      # cannot be told from a second list
    ([["Region", "Q1", "Q2"], ["North", "1", "2"], ["Total", "1", "2"], ["Target", "5", "7"]], 5, True),
])
def test_elsewhere_the_row_goes_where_it_went(tmp_path, rows, at, hint):
    said, names, _ = _quote(tmp_path, rows, _add(*NEW[:len(rows[0])]))
    assert names.index("Candle") == at - 1 and f"added row {at} " in said and ("delete it and add it with `row`" in said) == hint


@pytest.mark.parametrize("more", [{"position": 4}, {"find": "Box"}, {"before": "Subtotal"}, {"after": 0}, {"row": 1}, {"row": 9}])
def test_a_place_that_is_not_followed_is_said_and_no_figure_goes_into_a_wrong_row(tmp_path, more):
    said, _, rows = _quote(tmp_path, [HEAD, *LINES, *CLOSE], _add(**more), {"op": "set_table_cell", "table": 1, "row": 5, "column": 3, "text": "9,020"},
                           {"op": "set_table_cell", "table": 1, "find": "VAT 14%", "column": 3, "text": "1,200"})
    want = [r[:] for r in [HEAD, *LINES, *CLOSE]]
    want[5][2] = "1,200"
    assert rows == want and "give `row`" in said and "set_table_cell: not run" in said
