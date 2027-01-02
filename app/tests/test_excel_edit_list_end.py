"""Excel edits a reviewer broke (swarm item EXCEL, fourth review): the list ends at the total that adds it up, whatever the
lines under it are called; a table keeps its last line when its totals row is deleted; many rows at once; edits at once."""
import re
import threading

import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from meshpool_harness import xl_order
from meshpool_harness.agent import office_mcp_server as OM
from tests.test_excel_edit_below_total import worked_out
from tests.test_excel_edit_order import add, book, edit, rows

LIST = [["Item", "Cost"], ["Rent", 100], ["Food", 50]]
COSTS = [*LIST, ["Total", "=SUM(B2:B3)"]]

# the lines under the total, and what the last of them shows once Coffee, 30, is in the list
UNDER = {
    "income": ([["Income", 3000], ["Left over", "=B5-B4"]], 2820),
    "guests": ([["Guests", 4], ["Cost per guest", "=B4/B5"]], 45),
    "rate": ([["Exchange rate", 48], ["Total in EGP", "=B4*B5"]], 8640),
    "contingency": ([["Contingency", 20], ["Grand total", "=B4+B5"]], 200),
    "service, a range from the total": ([["Service charge", 20], ["To pay", "=SUM(B4:B5)"]], 200),
    "last month": ([["Last month", 120], ["Change", "=B4-B5"]], 60),
    "arabic": ([["الدخل", 3000], ["الباقي", "=B5-B4"]], 2820),
    "after an empty row": ([[], ["Income", 3000], ["Left over", "=B6-B4"]], 2820),
    "after an empty row, apart": ([[], ["Income", 3000], [], ["Left over", "=B6-B4"]], 2820),
    "under a title": ([[], ["Summary"], ["Income", 3000], ["Left over", "=B7-B4"]], 2820),
    "under a title, no empty row": ([["Summary"], ["Income", 3000], ["Left over", "=B6-B4"]], 2820),
}


@pytest.mark.parametrize("total", ["=SUM(B2:B3)", "=B2+B3", "=SUM(B1:B3)", "=SUBTOTAL(9,B2:B3)"])
@pytest.mark.parametrize("case", UNDER)
def test_a_new_line_is_in_the_total_whatever_stands_under_it(tmp_path, case, total):
    foot, want = UNDER[case]
    p = book(tmp_path, [*LIST, ["Total", total], *foot])
    assert "above its total" in add(p, ["Coffee", 30])
    assert rows(p)[3] == ["Coffee", 30]
    assert worked_out(p, "B5", f"B{5 + len(foot)}") == [180, want]


@pytest.mark.parametrize("total", ["=B2+B3", "=SUM(B2:B3)"])
def test_a_total_by_another_name(tmp_path, total):
    p = book(tmp_path, [*LIST, ["Spent so far", total], ["Income", 3000], ["Left over", "=B5-B4"]])
    add(p, ["Coffee", 30], ["Tea", 10])
    assert worked_out(p, "B6", "B8") == [190, 2810]


def test_a_total_over_the_only_line(tmp_path):
    p = book(tmp_path, [*LIST[:2], ["Total", "=B2"]])
    assert "does not count" not in add(p, ["Coffee", 30]) and worked_out(p, "B4") == [130]


def test_a_typed_total_ends_the_list_and_is_named(tmp_path):
    p = book(tmp_path, [*LIST, ["Total", 150], ["Income", 3000], ["Left over", "=B5-B4"]])
    msg = add(p, ["Coffee", 30])
    assert rows(p)[3] == ["Coffee", 30] and "the total in B5 is a typed number" in msg


def test_a_new_line_of_a_wage_list_gets_its_formula(tmp_path):
    p = book(tmp_path, [["Name", "Hours", "Rate", "Pay"], ["A", 1, 5, "=B2*C2"], ["B", 2, 5, "=B3*C3"],
                        ["Total", "=SUM(B2:B3)", None, "=SUM(D2:D3)"], ["Bonus pool", None, None, 500]])
    add(p, ["C", 3, "$5"])
    assert rows(p)[3] == ["C", 3, 5, "=B4*C4"] and worked_out(p, "B5", "D5") == [6, 30]


def test_a_total_over_years(tmp_path):
    p = book(tmp_path, [["Item", 2024, 2025], ["Rent", 100, 110], ["Food", 50, 60], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"],
                        ["Income", 900, 1000], ["Left", "=B5-B4", "=C5-C4"]])
    add(p, ["Coffee", 30, 40])
    assert worked_out(p, "B5", "C5", "C7") == [180, 210, 790]


def test_a_later_total_takes_the_list_further(tmp_path):
    p = book(tmp_path, [*COSTS, ["Taxi", 20], ["Bus", 10], ["Subtotal", "=SUM(B5:B6)"], ["Grand total", "=B4+B7"]])
    msg = add(p, ["Metro", 5])
    assert rows(p)[6] == ["Metro", 5] and worked_out(p, "B8", "B9") == [35, 185]
    assert "does not count" not in msg


def test_a_line_that_reads_the_first_rows_is_no_end(tmp_path):
    p = book(tmp_path, [*LIST, ["Fees", "=SUM(B2:B3)*10%"], ["Taxi", 20], ["Total", "=SUM(B2:B5)"], ["Income", 3000]])
    add(p, ["Coffee", 30])
    assert rows(p)[5] == ["Coffee", 30] and worked_out(p, "B7") == [215]


def test_which_total_when_there_are_two_lists(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["Pay", 900], ["Gift", 100], ["Total in", "=SUM(B2:B3)"], ["Rent", 100], ["Food", 50],
                        ["Total out", "=SUM(B5:B6)"], ["Left", "=B4-B7"]])
    msg = add(p, ["Coffee", 30])
    assert worked_out(p, "B8", "B9") == [180, 820]
    assert "above its total in row 8" in msg and "the total in row 4 does not count it" in msg


def test_lines_added_under_the_lines_under_the_total(tmp_path):
    p = book(tmp_path, [*COSTS, ["Income", 3000], ["Left over", "=B5-B4"]])
    add(p, ["Coffee", 30], ["Savings", 500], ["To spend", "=B6-B8"])
    assert [r[0] for r in rows(p)[3:]] == ["Coffee", "Total", "Income", "Left over", "Savings", "To spend"]
    assert worked_out(p, "B9") == [2320]


@pytest.mark.parametrize("foot", [
    [[], ["Income", "Amount"], ["Salary", 3000], ["Left", "=B7-B4"]],         # a list of its own, under its own heading
    [["Variable"], ["Taxi", 20], ["Bus", 10]],                                 # the next group, no total yet
    [[], ["Taxi", 20], ["Bus", 10]],                                           # loose lines after an empty row
    [["Taxi", 20], ["Bus", 10]],                                               # the same with none
    [["By month", "Amount"]],                                                  # only its heading yet
])
def test_a_total_that_does_not_count_the_new_line_is_named(tmp_path, foot):
    p = book(tmp_path, [*COSTS, *foot])
    msg = add(p, ["Coffee", 30])
    assert rows(p)[4 + len(foot)] == ["Coffee", 30] and "the total in row 4 does not count it" in msg


# ---------------------------------------------------------------- the totals row of a table
def costs_table(wb, ws):
    t = Table(displayName="Costs", ref="A1:B4", totalsRowCount=1)
    t._initialise_columns()
    for col, name in zip(t.tableColumns, ("Item", "Cost")):
        col.name = name
    t.tableColumns[0].totalsRowLabel, t.tableColumns[1].totalsRowFunction = "Total", "sum"
    t.autoFilter.ref = "A1:B3"
    ws.add_table(t)
    ws["F1"] = "=SUM(Costs[Cost])"


@pytest.mark.parametrize("ops, ref, want", [
    ([], "A1:B3", 150),
    ([{"op": "add_row", "values": ["Coffee", 30]}], "A1:B4", 180),
])
def test_deleting_a_tables_totals_row_keeps_its_last_line(tmp_path, ops, ref, want):
    p = book(tmp_path, [*LIST, ["Total", "=SUBTOTAL(109,Costs[Cost])"]], more=costs_table)
    edit(p, {"op": "delete_rows", "row": 4}, *ops)
    t = openpyxl.load_workbook(p).active.tables["Costs"]
    assert (t.ref, t.autoFilter.ref, t.totalsRowCount or 0) == (ref, ref, 0)
    assert not any(c.totalsRowLabel or c.totalsRowFunction for c in t.tableColumns)
    assert worked_out(p, "F1") == [want]


def test_deleting_a_line_keeps_the_totals_row(tmp_path):
    p = book(tmp_path, [*LIST, ["Total", "=SUBTOTAL(109,Costs[Cost])"]], more=costs_table)
    edit(p, {"op": "delete_rows", "row": 3})
    t = openpyxl.load_workbook(p).active.tables["Costs"]
    assert (t.ref, t.autoFilter.ref, t.totalsRowCount) == ("A1:B3", "A1:B2", 1)


# ---------------------------------------------------------------- many rows, and edits at the same moment
MANY = {
    "total": (COSTS, None),
    "income under it": ([*COSTS, ["Income", 3000], ["Left", "=B5-B4"]], None),
    "no total": (LIST, None),
    "added by hand": ([*LIST, ["Total", "=B2+B3"]], None),
    "one empty row before the next": ([*LIST, [], ["Notes"]], None),
    "table with a totals row": ([*LIST, ["Total", "=SUBTOTAL(109,Costs[Cost])"]], costs_table),
    "the latest, not the sum": ([*LIST, ["Total", "=B3"]], None),
}
NEW = [["a", 1], ["b", "$2.50"], ["c", 3], ["VAT", "=B4*0.1"], ["d", 4], ["e"], ["f", 6], ["g", 7]]


@pytest.mark.parametrize("case", MANY)
def test_rows_added_together_come_out_as_one_by_one(tmp_path, monkeypatch, case):
    old, more = MANY[case]
    monkeypatch.setattr(OM._CALL, "project", str(tmp_path), raising=False)      # the chat's folder: outside it the answer names the file
    got = []
    for fast in (True, False):
        if not fast:
            monkeypatch.setattr(xl_order.Rows, "_following", lambda *a: [])
        d = tmp_path / str(fast)
        d.mkdir()
        p = book(d, old, more=more)
        ops = [{"op": "add_row", "values": v} for v in NEW]
        msg = edit(p, *ops[:3], {"op": "set_cell", "cell": "A2", "value": "Flat"}, *ops[3:])
        ws = openpyxl.load_workbook(p).active
        got.append((rows(p), [t.ref for t in ws.tables.values()], [c.number_format for c in ws["B"]],
                    re.sub(r"(total in row|cell B)\s?\d+", r"\1", msg.split("needed. ")[-1])))
    assert got[0] == got[1]


def test_many_rows_move_the_sheet_once(tmp_path, monkeypatch):
    from meshpool_harness import xl_refs
    calls, real = [], xl_refs.shift_rows
    monkeypatch.setattr(xl_refs, "shift_rows", lambda *a: calls.append(a[3]) or real(*a))
    p = book(tmp_path, COSTS)
    add(p, *[[f"line {i}", i] for i in range(1, 101)])
    assert calls == [100] and worked_out(p, "B104") == [150 + 5050]


def test_edits_of_one_workbook_at_the_same_moment_all_stay(tmp_path):
    p = book(tmp_path, COSTS)
    done = []
    ts = [threading.Thread(target=lambda i=i: done.append(OM.edit_office_file(
        str(p), [{"op": "add_row", "values": [f"x{i}", 1]}], in_place=True)[1])) for i in range(6)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert done == [False] * 6
    assert sorted(r[0] for r in rows(p)[3:9]) == [f"x{i}" for i in range(6)] and worked_out(p, "B10") == [156]
