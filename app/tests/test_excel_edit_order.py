"""Excel edits a reviewer broke (swarm item EXCEL): a report written line by line keeps its order, a new line is in the
total on less tidy sheets, amounts under a year kept as text add up, and a sheet's capitals can change."""
import datetime as D

import openpyxl
import pytest

from engines.forge import edits as E
from meshpool_harness import seen_files, xl_values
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
    seen_files._MEM.clear()                    # another workbook at the same place, not the one the chat edited before
    return p


def edit(p, *ops):
    msg, err = OM.edit_office_file(str(p), list(ops), in_place=True)
    assert not err and "Not done" not in msg, msg
    return msg


def add(p, *rows, sheet=None):
    return edit(p, *[{"op": "add_row", "values": v, **({"sheet": sheet} if sheet else {})} for v in rows])


def rows(p, sheet=None):
    wb = openpyxl.load_workbook(p)
    return [[v for v in r if v is not None] for r in (wb[sheet] if sheet else wb.active).iter_rows(values_only=True)]


def shown(p, sheet, ref):
    v = openpyxl.load_workbook(p, data_only=True)[sheet][ref].value
    return v if v is not None else (xl_values.values(p) or {}).get((sheet, ref))


# ---------------------------------------------------------------- a report written line by line
REPORT = [["Q1 report"], ["Item", "Cost"], ["Rent", 100], ["Food", 50], ["Total", "=SUM(B3:B4)"], [],
          ["By month", "Cost"], ["Jan", 70], ["Feb", 80], ["Total", "=SUM(B8:B9)"]]


@pytest.mark.parametrize("blank", [[], [""], [None, None]])
def test_a_report_keeps_the_order_it_was_written_in(tmp_path, blank):
    p = book(tmp_path, [["x"]])
    want = [blank if not r else r for r in REPORT]
    edit(p, {"op": "add_sheet", "name": "Rep"}, *[{"op": "add_row", "sheet": "Rep", "values": v} for v in want])
    assert rows(p, "Rep") == REPORT
    assert shown(p, "Rep", "B5") == 150 and shown(p, "Rep", "B10") == 150


def test_a_report_with_no_empty_rows_keeps_its_order(tmp_path):
    p = book(tmp_path, [["x"]])
    lines = [["Item", "Cost"], ["Rent", 100], ["Total", "=SUM(B2:B2)"], ["Tax rate", "14%"], ["Tax", "=B3*B4"]]
    edit(p, {"op": "add_sheet", "name": "R"}, *[{"op": "add_row", "sheet": "R", "values": v} for v in lines])
    assert [r[0] for r in rows(p, "R")] == ["Item", "Rent", "Total", "Tax rate", "Tax"] and shown(p, "R", "B5") == 14


def test_a_new_section_goes_under_a_list_that_was_there(tmp_path):
    old = [["Item", "Sales"], ["a", 1], ["b", 2], ["Total", "=SUM(B2:B3)"]]
    p = book(tmp_path, old)
    add(p, ["Region", "Sales"], ["North", 10], ["Total", "=SUM(B6:B6)"])
    assert rows(p) == [*old, ["Region", "Sales"], ["North", 10], ["Total", "=SUM(B6:B6)"]]
    p = book(tmp_path, old)
    add(p, [""], ["By region"], ["Region", "Sales"], ["North", 10])
    assert rows(p) == [*old, [], ["By region"], ["Region", "Sales"], ["North", 10]]


def test_a_line_with_no_figure_yet_is_no_new_section(tmp_path):
    for word in ("TBD", "not booked"):
        p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", "=SUM(B2:B3)"]])
        add(p, ["Hotel", word], ["Taxi", 30])
        assert rows(p)[3:] == [["Hotel", word], ["Taxi", 30], ["Total", "=SUM(B2:B5)"]]


def test_lines_and_then_a_total_added_to_a_list(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["a", 1]])
    msg = add(p, ["b", 2], ["Total", "=SUM(B2:B3)"], ["c", 3])
    assert rows(p)[2:] == [["b", 2], ["Total", "=SUM(B2:B3)"], ["c", 3]]
    assert "below the total in row 4, which does not count it" in msg


def test_a_step_with_no_values_is_still_refused(tmp_path):
    msg, err = OM.edit_office_file(str(book(tmp_path, [["x"]])), [{"op": "add_row"}], in_place=True)
    assert err and "add_row needs values" in msg


# ---------------------------------------------------------------- the new line is in the total
GROUPED = [["Household budget"], ["Item", "Amount"], ["Housing"], ["Rent", 1000], ["Power", 80], ["Housing total", "=SUM(B4:B5)"],
           ["Food"], ["Groceries", 400], ["Eating out", 120], ["Food total", "=SUM(B8:B9)"], ["Grand total", "=B6+B10"]]


def test_the_last_group_of_a_budget_counts_its_new_line(tmp_path):
    p = book(tmp_path, GROUPED)
    add(p, ["Coffee", 30])
    assert rows(p)[9:] == [["Coffee", 30], ["Food total", "=SUM(B8:B10)"], ["Grand total", "=B6+B11"]]
    assert shown(p, "S", "B12") == 1630


def test_a_header_of_two_rows(tmp_path):
    p = book(tmp_path, [["Region", "Q1", None], [None, "Plan", "Actual"], ["N", 1, 2], ["S", 3, 4], ["Total", "=SUM(B3:B4)", "=SUM(C3:C4)"]],
             more=lambda wb, ws: wb.create_sheet("Sum").append(["=SUM(S!B3:B4)"]))
    add(p, ["E", 5, 6])
    assert rows(p)[5] == ["Total", "=SUM(B3:B5)", "=SUM(C3:C5)"] and rows(p, "Sum") == [["=SUM(S!B3:B5)"]]


def test_a_total_that_leaves_the_opening_balance_out(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["Opening", 100], ["a", 1], ["b", 2], ["Total sales", "=SUM(B3:B4)"], ["Closing", "=B2+B5"]])
    add(p, ["c", 3])
    assert rows(p)[4:] == [["c", 3], ["Total sales", "=SUM(B3:B5)"], ["Closing", "=B2+B6"]]


def test_a_foot_with_an_average_and_a_count(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", "=SUBTOTAL(9,B2:B3)"], ["Avg", "=AVERAGE(B2:B3)"], ["Count", "=COUNTA(A2:A3)"]])
    add(p, ["c", 3])
    assert rows(p)[3:] == [["c", 3], ["Total", "=SUBTOTAL(9,B2:B4)"], ["Avg", "=AVERAGE(B2:B4)"], ["Count", "=COUNTA(A2:A4)"]]


def test_a_total_added_up_by_hand(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", "=B2+B3"]])
    add(p, ["c", 3], ["d", 4])
    assert rows(p)[5] == ["Total", "=B2+B3+B4+B5"]


def test_what_cannot_follow_is_said(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", 3]])
    assert "the total in B5 is a typed number" in add(p, ["c", 3])
    p = book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], ["Total", "=ROUND(B2+B3,0)"]])
    assert "does not count the new row" in add(p, ["c", 3])
    p = book(tmp_path, [["Month", "Cost"], *[[f"M{i}", i] for i in range(1, 7)], ["Total", "=SUM(B2:B7)"], ["Last 3 months", "=AVERAGE(B5:B7)"]])
    msg = add(p, ["M7", 7])
    assert rows(p)[8:] == [["Total", "=SUM(B2:B8)"], ["Last 3 months", "=AVERAGE(B5:B7)"]] and "S!B10 (=AVERAGE(B5:B7)) does not include it" in msg


def test_a_signature_block_is_not_the_list(tmp_path):
    p = book(tmp_path, [["Date", "Item", "Cost"], [D.datetime(2026, 1, 1), "a", 1], [D.datetime(2026, 1, 2), "b", 2], ["Total", None, "=SUM(C2:C3)"],
                        [], ["Prepared by", "Sam", "Finance"], ["Approved by", "Kim", "CEO"]])
    add(p, ["2026-01-03", "c", 3])
    assert rows(p)[3:5] == [[D.datetime(2026, 1, 3), "c", 3], ["Total", "=SUM(C2:C4)"]]


# ---------------------------------------------------------------- amounts under a year kept as text
def cells(*lines):
    return [{"ref": f"{'ABCDE'[j]}{i}", "value": v} for i, line in enumerate(lines, 1) for j, v in enumerate(line) if v is not None]


def test_amounts_under_year_headings_add_up(tmp_path):
    p = tmp_path / "y.xlsx"
    E.write_cells(str(p), "Budget", cells(["Item", "2025", "2026"], ["Rent", "$1,200", "2000"], ["Food", "$400", "$450"], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"]))
    ws = openpyxl.load_workbook(p).active
    assert [c.value for c in ws[1]] == ["Item", "2025", "2026"] and [c.value for c in ws[2]] == ["Rent", 1200, 2000]
    assert shown(p, "Budget", "B4") == 1600 and shown(p, "Budget", "C4") == 2450


def test_years_stay_labels(tmp_path):
    p = tmp_path / "y.xlsx"
    E.write_cells(str(p), "Y", cells([None, "Plan", None], ["Item", "2025", "2026"], ["Rent", "5", "6"]))
    assert rows(p)[1:] == [["Item", "2025", "2026"], ["Rent", 5, 6]]
    E.write_cells(str(p), "Z", cells(["Year", "Sales"], ["2024", "10"], ["2025", "20"]))
    assert rows(p, "Z") == [["Year", "Sales"], ["2024", 10], ["2025", 20]]


@pytest.mark.parametrize("typed,want", [("$1,200", 1200), ("1300", 1300), ("8.3%", .083), ("2026-03-05", D.datetime(2026, 3, 5))])
def test_a_figure_under_a_year_in_a_workbook_that_was_there(tmp_path, typed, want):
    p = book(tmp_path, [["Item", "2025"], ["Rent"], ["Food"]])
    edit(p, {"op": "set_cell", "cell": "B2", "value": typed}, {"op": "set_cell", "cell": "B3", "value": "450"})
    ws = openpyxl.load_workbook(p).active
    assert ws["B2"].value == want and ws["B1"].value == "2025"
    assert ws["B3"].value == 450 or isinstance(want, D.datetime)


def test_codes_stay_codes_and_what_is_no_code_does_not(tmp_path):
    p = book(tmp_path, [["Ref", "Phone"], ["94110", "01001234567"], ["94107"]])
    edit(p, {"op": "set_cell", "cell": "A4", "value": "94102"}, {"op": "set_cell", "cell": "A5", "value": "9410"},
         {"op": "set_cell", "cell": "B3", "value": "2026-03-05"})
    ws = openpyxl.load_workbook(p).active
    assert ws["A4"].value == "94102" and ws["A5"].value == "9410" and ws["B3"].value == D.datetime(2026, 3, 5)


# ---------------------------------------------------------------- a sheet's name
def test_only_the_capitals_of_a_sheet_s_name_change(tmp_path):
    p = book(tmp_path, [[1], [2]], title="sales", more=lambda wb, ws: wb.create_sheet("Sum").append(["=SUM(sales!A1:A2)"]))
    msg = edit(p, {"op": "rename_sheet", "sheet": "sales", "name": "Sales"})
    wb = openpyxl.load_workbook(p)
    assert wb.sheetnames == ["Sales", "Sum"] and wb["Sum"]["A1"].value == "=SUM('Sales'!A1:A2)" and "to 'Sales'" in msg
