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


@pytest.mark.parametrize("rows, step, want, hint", [
    ([HEAD, *LINES, CLOSE[0], ["Total", "", "7,400"]], _add("VAT 14%", "", "1,036"), 5, False),          # VAT is no item: between the two
    ([HEAD, *LINES, CLOSE[0], *CLOSE[2:]], _add("Discount 5%", "", "-370"), 6, True),
    ([["الصنف", "الكمية", "الإجمالي"], ["صينية", "10", "6200"], ["المجموع", "", "6200"], ["الإجمالي المستحق", "", "6200"]], _add("خصم ٥٪", "", "-310"), 4, False),
    ([HEAD, *LINES, ["Total", "", "7,400"], ["Balance due", "", "7,400"]], _add("Paid", "", "-400"), 5, False),
    ([["Cost", "People", "Amount"], ["Analyst", "2", "100"], ["Total staff", "", "100"], ["Travel", "", "50"], ["Software", "", "20"], ["Total", "", "170"]],
     _add("Hotel", "", "30"), 6, True),
    ([HEAD, *LINES, *CLOSE], _add("Candle", "", ""), 4, False),                                          # a name alone, to be filled in
])
def test_a_row_that_is_no_item_goes_above_the_last_total(tmp_path, rows, step, want, hint):
    said, names, _ = _quote(tmp_path, rows, step)
    assert names.index(step["values"][0]) == want - 1 and ("delete it and add it with `row`" in said) == hint


def test_an_item_and_what_closes_the_quote_in_one_call(tmp_path):
    names = _quote(tmp_path, [HEAD, *LINES, CLOSE[0], CLOSE[3]], _add(), _add(*CLOSE[1]), _add(*CLOSE[2]))[1]
    assert names == ["Item", "Tray", "Box", "Candle", "Subtotal", "Discount 5%", "VAT 14%", "Total due"]


@pytest.mark.parametrize("steps, want", [
    ([_add("a", after=2), _add("b", after=2), _add("c", after=2)], ["Tray", "a", "b", "c", "Box"]),
    ([_add("a", after=3), _add("b", after=3)], ["Tray", "Box", "a", "b"]),
    ([_add("a", after=2), _add("b", after=3)], ["Tray", "a", "b", "Box"]),                              # counted with the first in it
    ([_add("a", after=2), {"op": "delete_rows", "table": 1, "row": 3}, _add("b", after=2)], ["Tray", "b", "Box"]),
    ([_add("a", position="end")], ["Tray", "Box", "a"]), ([_add("a", row=6)], ["Tray", "Box", "a"]), ([_add("a", after=9), _add("b", after=10)], ["Tray", "Box", "a", "b"]),
])
def test_lines_after_the_same_row_keep_their_order_and_past_the_end_is_the_end(tmp_path, steps, want):
    assert _quote(tmp_path, [HEAD, *LINES], *steps)[1][1:] == want


COSTS = [["Cost", "Days", "EUR"], ["Ana", "2", "100"], ["Bo", "3", "150"]]


@pytest.mark.parametrize("close", [
    [["Total staff", "", "250"], ["Hall", "", "50"], ["Insurance", "", "20"], ["Total", "", "320"]],
    [["Subtotal", "", "250"], ["Breakfast", "", "50"], ["Parking", "", "20"], ["Total", "", "320"]],
    [["Total staff", "", "250"], ["Delivery", "", "50"], ["Tax advisor", "", "20"], ["Total", "", "320"]],
    [["Total staff", "", "250"], ["Hall", "", ""], ["Insurance", "", ""], ["Total", "", ""]],                # not priced yet
    [["إجمالي الموظفين", "", "250"], ["القاعة", "", "50"], ["التأمين", "", "20"], ["الإجمالي", "", "320"]],
    [["Total staff", "", "250"], ["Hall", "", "50"], ["Insurance", "", "20"]],                                # no total of it all
])
def test_an_item_does_not_go_into_the_group_before_the_last(tmp_path, close):
    said, names, _ = _quote(tmp_path, [*COSTS, *close], _add("Tent", "2", "80"))
    assert names.index("Tent") == 6 and "rows that close it" not in said and "delete it and add it with `row`" in said


@pytest.mark.parametrize("close", [
    [["Subtotal", "", "250"], ["VAT", "", "35"], ["Net payable", "", "285"]],                                  # the sum of those over it
    [["Total HT", "", "250"], ["TVA 20%", "", "50"], ["Net à payer", "", "300"]],
    [["Subtotal", "", "250"], ["Loyalty discount", "", "-20"], ["Service charge 12%", "", "28"], ["Total", "", "258"]],
    [["Total", "", "250"], ["Paid", "", "-50"], ["Balance due", "", "200"]],
    [["Total", "", "250"], ["Amount in words", "Two hundred and fifty", ""]],
    [["Subtotal", "", "250"], ["VAT", "", "35"], ["Total due", "", "285"], ["Prices hold for 30 days", "", ""]],
])
def test_rows_known_to_close_a_table_stay_under_a_new_item(tmp_path, close):
    said, names, _ = _quote(tmp_path, [*COSTS, *close], _add("Tent", "2", "80"))
    assert names.index("Tent") == 3 and f"the {len(close)} rows that close it" in said
