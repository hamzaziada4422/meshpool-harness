"""Excel edits a reviewer broke (swarm item EXCEL, third review): a budget, shipping or tax line does not become a line of
an Excel table that has no total yet, and the steps after an add_row still reach the cells they name."""
import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from tests.test_excel_edit_below_total import worked_out
from tests.test_excel_edit_order import add, book, edit, rows

LIST = [["Item", "Cost"], ["Rent", 100], ["Food", 50]]
COSTS = [*LIST, ["Total", "=SUM(B2:B3)"]]
BUDGET = [*COSTS, ["Budget", 500], ["Remaining", "=B5-B4"]]


def table(tmp_path, old=LIST, f1="=SUM(Costs[Cost])", last=3):
    def more(wb, ws):
        ws.add_table(Table(displayName="Costs", ref=f"A1:B{last}"))
        ws["F1"] = f1
    return book(tmp_path, old, more=more)


def ref(p):
    return openpyxl.load_workbook(p).active.tables["Costs"].ref


def row(*values):
    return {"op": "add_row", "values": list(values)}


def cell(ref_, value, **more):
    return {"op": "set_cell", "cell": ref_, "value": value, **more}


# ---------------------------------------------------------------- a table with no total yet
NOT_LINES = {
    "shipping": ([["Shipping", 5], ["Total", "=SUM(Costs[Cost])+B4"]], [5, 155]),
    "budget and spent": ([["Budget", 500], ["Spent", "=SUM(Costs[Cost])"], ["Remaining", "=B4-B5"]], [500, 150, 350]),
    "tax": ([["VAT", 10], ["Grand total", "=SUM(Costs[Cost])+B4"]], [10, 160]),
    "reads the total elsewhere": ([["Budget", 500], ["Remaining", "=B4-F1"]], [500, 350]),
    "other words, total elsewhere": ([["Limit", 500], ["Left to spend", "=B4-F1"]], [500, 350]),
    "arabic": ([["الميزانية", 500], ["المتبقي", "=B4-SUM(Costs[Cost])"]], [500, 350]),
    "per person": ([["People", 4], ["Per person", "=SUM(Costs[Cost])/B4"]], [4, 37.5]),
    "per person, a range": ([["People", 4], ["Per person", "=SUM(B2:B3)/B4"]], [4, 37.5]),
}


@pytest.mark.parametrize("case", NOT_LINES)
def test_a_line_that_is_no_cost_stays_out_of_the_table(tmp_path, case):
    new, want = NOT_LINES[case]
    p = table(tmp_path)
    add(p, *new)
    assert ref(p) == "A1:B3" and rows(p)[3:] == new
    assert worked_out(p, "F1", *[f"B{4 + i}" for i in range(len(want))]) == [150, *want]


def test_the_same_one_call_at_a_time(tmp_path):
    p = table(tmp_path)
    assert "under the table, so what adds that up does not count it" in add(p, ["Budget", 500])
    add(p, ["Left to spend", "=B4-F1"])
    assert ref(p) == "A1:B3" and worked_out(p, "F1", "B5") == [150, 350]
    assert "in the table Costs" in add(p, ["Gym", 50])                  # and a cost still becomes one of its lines
    assert ref(p) == "A1:B4" and worked_out(p, "F1", "B6") == [200, 300]


def test_a_cost_and_then_the_budget(tmp_path):
    p = table(tmp_path)
    add(p, ["Gym", 50], ["Budget", 500], ["Remaining", "=B5-SUM(Costs[Cost])"])
    assert ref(p) == "A1:B4" and worked_out(p, "F1", "B6") == [200, 300]


def test_what_is_a_line_of_the_table_stays_one(tmp_path):
    p = table(tmp_path)
    add(p, ["Gym", 50], ["Share of gym", "=B4/SUM(Costs[Cost])"])
    assert ref(p) == "A1:B4" and worked_out(p, "F1", "B5") == [200, .25]
    p = table(tmp_path)
    add(p, ["Gym", 50], ["Pool", 20], ["Total", "=B2+B3+B4+B5"])
    assert ref(p) == "A1:B5" and worked_out(p, "F1", "B6") == [220, 220]
    p = table(tmp_path, [["Item", "Cost"], ["Rent", 100], ["Tax", 50]])
    add(p, ["Shipping", 5], ["Budget", 500])                            # this table has such costs, but no budget is one
    assert ref(p) == "A1:B4" and worked_out(p, "F1") == [155]


def test_a_plain_list_added_up_elsewhere(tmp_path):
    for new, want in ((["Budget", 500], 150), (["Gym", 50], 200)):
        p = book(tmp_path, LIST, more=lambda wb, ws: ws.__setitem__("F1", "=SUM(B2:B3)"))
        msg = add(p, new)
        assert worked_out(p, "F1") == [want] and ("does not count it" in msg) == (want == 150)


# ---------------------------------------------------------------- steps after a new line
def test_the_total_is_renamed_and_not_the_new_line(tmp_path):
    p = book(tmp_path, COSTS)
    msg = edit(p, row("Coffee", 30), cell("A4", "Total spent"))
    assert rows(p)[3:] == [["Coffee", 30], ["Total spent", "=SUM(B2:B4)"]] and "S!A5 set" in msg and "(A4 before the new row)" in msg


def test_the_total_is_deleted_and_not_the_new_line(tmp_path):
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 4})
    assert rows(p) == [*LIST, ["Coffee", 30]]
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 4}, row("Total", "=SUM(B2:B4)"))
    assert rows(p) == [*LIST, ["Coffee", 30], ["Total", "=SUM(B2:B4)"]]


@pytest.mark.parametrize("total", ["=SUM(B2:B3)+B5", "=SUM(B2:B5)", "=B2+B3+B5", "=SUM(B2:B3)"])
def test_a_total_written_again_counts_each_line_once(tmp_path, total):
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), cell("B4", total))
    assert rows(p)[3] == ["Coffee", 30] and worked_out(p, "B5") == [180]
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "set_range", "start": "A4", "values": [["All of it", total]]})
    assert rows(p)[3] == ["Coffee", 30] and rows(p)[4][0] == "All of it" and worked_out(p, "B5") == [180]


def test_a_row_that_reads_the_list_and_its_new_line_counts_it_once(tmp_path):
    p = book(tmp_path, COSTS)
    add(p, ["Coffee", 30], ["All in", "=SUM(B2:B3)+B5"])
    assert worked_out(p, "B5", "B6") == [180, 180]


def test_clearing_notes_and_formats_reach_the_cell_that_was_named(tmp_path):
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "clear_cell", "cell": "A4"}, {"op": "add_comment", "cell": "B4", "text": "all"},
         {"op": "set_format", "range": "B4", "format": "$#,##0"})
    ws = openpyxl.load_workbook(p).active
    assert ws["A4"].value == "Coffee" and ws["A5"].value is None
    assert ws["B4"].comment is None and ws["B5"].comment.text == "all"
    assert ws["B4"].number_format == "General" and ws["B5"].number_format == "$#,##0"
    p = book(tmp_path, BUDGET)
    edit(p, row("Coffee", 30), {"op": "clear_cell", "range": "A3:B4", "replace_formula": True})
    assert rows(p)[2:5] == [[], ["Coffee", 30], []]


def test_a_cell_under_the_total(tmp_path):
    p = book(tmp_path, BUDGET)
    edit(p, row("Coffee", 30), cell("B5", 600))
    assert rows(p)[4:] == [["Total", "=SUM(B2:B4)"], ["Budget", 600], ["Remaining", "=B6-B5"]] and worked_out(p, "B7") == [420]


def test_the_new_line_itself_is_reached(tmp_path):
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), cell("C5", "note"), cell("B5", 35))      # it was thought to land in row 5
    assert rows(p)[3:] == [["Coffee", 35, "note"], ["Total", "=SUM(B2:B4)"]]


@pytest.mark.parametrize("steps", [[cell("B5", "=SUM(B2:B4)"), cell("A5", "All of it")], [cell("A5", "All of it")],
                                   [{"op": "set_range", "start": "A5", "values": [["All of it", "=SUM(B2:B4)"]]}]])
def test_steps_that_already_count_the_new_line_above_the_total(tmp_path, steps):
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), *steps)
    assert rows(p)[3:] == [["Coffee", 30], ["All of it", "=SUM(B2:B4)"]]
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 5})
    assert rows(p)[3:] == [["Coffee", 30]]


def test_rows_put_in_and_taken_out_between_new_lines(tmp_path):
    p = book(tmp_path, BUDGET)
    edit(p, row("Coffee", 30), {"op": "insert_rows", "row": 5}, cell("A5", "Plan"), row("Tea", 1), cell("B6", 800))
    assert rows(p)[3:] == [["Coffee", 30], ["Tea", 1], ["Total", "=SUM(B2:B5)"], ["Plan"], ["Budget", 800], ["Remaining", "=B8-B6"]]
    p = book(tmp_path, COSTS)
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 2}, row("VAT", "=B3*0.1"))
    assert rows(p)[1:] == [["Food", 50], ["Coffee", 30], ["Total", "=SUM(B2:B3)"], ["VAT", "=B4*0.1"]]


def test_formulas_on_another_sheet(tmp_path):
    p = book(tmp_path, COSTS, more=lambda wb, ws: wb.create_sheet("Sum").append(["Total", "=S!B4"]))
    edit(p, row("Coffee", 30), {"op": "set_cell", "sheet": "Sum", "cell": "B2", "value": "=S!B4*2"},
         {"op": "add_row", "sheet": "Sum", "values": ["Each", "=S!B4/3"]}, {"op": "set_cell", "cell": "S!A4", "value": "All"})
    assert rows(p, "Sum") == [["Total", "=S!B5"], ["=S!B5*2"], ["Each", "=S!B5/3"]] and rows(p)[4][0] == "All"


def test_an_empty_row_that_the_new_line_took_is_not_deleted_with_it(tmp_path):
    p = book(tmp_path, [*LIST, [], ["Total", "=SUM(B2:B3)"]])
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 4})
    assert [r for r in rows(p) if r][3] == ["Coffee", 30] and len([r for r in rows(p) if r]) == 5


def test_an_empty_row_inside_the_list_does_not_leave_the_new_line_out(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["Rent", 100], ["Food", 50], [], ["Gym", 20], ["Pool", 10], ["Total", "=SUM(B2:B6)"]])
    msg = add(p, ["Coffee", 30])
    assert "does not include it" not in msg and rows(p)[6:] == [["Coffee", 30], ["Total", "=SUM(B2:B7)"]] and worked_out(p, "B8") == [210]


def test_a_budget_after_an_empty_row_is_not_the_list(tmp_path):
    p = book(tmp_path, [*COSTS, [], ["Budget", 500], ["Remaining", "=B6-B4"]])
    edit(p, row("Coffee", 30), cell("B6", 600))
    assert rows(p)[3:] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"], [], ["Budget", 600], ["Remaining", "=B7-B5"]]
    p = book(tmp_path, [*LIST, [], ["Total", "=SUM(B2:B3)"], ["Budget", 500], ["Remaining", "=B6-B5"]])
    add(p, ["Coffee", 30])
    assert [r for r in rows(p) if r][3:5] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"]]


def test_rows_taken_out_twice_and_more_lines(tmp_path):
    p = book(tmp_path, [*LIST, ["Gym", 7], ["Total", "=SUM(B2:B4)"]])
    edit(p, row("Coffee", 30), {"op": "delete_rows", "row": 2}, {"op": "delete_rows", "row": 2}, row("Tea", 12), cell("B2", 9), row("Pool", 5))
    assert rows(p) == [["Item", "Cost"], ["Gym", 9], ["Coffee", 30], ["Tea", 12], ["Pool", 5], ["Total", "=SUM(B2:B5)"]]
