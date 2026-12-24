"""Lines that belong under a total (swarm item EXCEL, second review): tax, shipping, a budget, a second list with its own
total go under the one on the sheet, a total of an Excel table does not become one of its lines, and the formulas of
these lines read what they were written for."""
import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from engines.forge import edits as E
from tests.test_excel_edit_order import add, book, edit, rows

COSTS = [["Item", "Cost"], ["Rent", 100], ["Food", 50], ["Total", "=SUM(B2:B3)"]]


def worked_out(p, *refs):
    got = E.recalc_and_read(str(p), [f"S!{r}" for r in refs])["values"]
    return [round(got[f"S!{r}"], 2) for r in refs]


# old rows, new rows, {cell: value}: each new row goes under the total, in the order given
UNDER = {
    "typed tax": (COSTS, [["VAT", 21], ["Grand total", "=B4+B5"]], [150, 21, 171]),
    "tax": (COSTS, [["VAT 14%", "=B4*0.14"], ["Grand total", "=B4+B5"]], [150, 21, 171]),
    "tax alone": (COSTS, [["VAT (14%)", "=B4*14%"]], [150, 21]),
    "arabic": ([["البند", "المبلغ"], ["إيجار", 100], ["طعام", 50], ["الإجمالي", "=SUM(B2:B3)"]],
               [["ضريبة القيمة المضافة", "=B4*0.14"], ["الإجمالي مع الضريبة", "=B4+B5"]], [150, 21, 171]),
    "arabic typed": ([["البند", "المبلغ"], ["إيجار", 100], ["طعام", 50], ["الإجمالي", "=SUM(B2:B3)"]],
                     [["ضريبة القيمة المضافة", 21], ["الإجمالي مع الضريبة", "=B4+B5"]], [150, 21, 171]),
    "per person": (COSTS, [["Per person", "=B4/4"]], [150, 37.5]),
    "budget": (COSTS, [["Budget", 500], ["Remaining", "=B5-B4"]], [150, 500, 350]),
    "a rate": (COSTS, [["Exchange rate", 50], ["In USD", "=B4/B5"]], [150, 50, 3]),
    "shipping": ([["Item", "Amount"], ["a", 10], ["b", 20], ["Subtotal", "=SUM(B2:B3)"]], [["Shipping", 5], ["Total", "=B4+B5"]], [30, 5, 35]),
    "shipping, a range": (COSTS, [["Shipping", 5], ["Grand total", "=SUM(B4:B5)"]], [150, 5, 155]),
    "a second list": ([["Item", "Amount"], ["Salary", 5000], ["Bonus", 100], ["Total income", "=SUM(B2:B3)"]],
                      [["Rent", 1000], ["Food", 500], ["Total expenses", "=SUM(B5:B6)"], ["Net", "=B4-B7"]], [5100, 1000, 500, 1500, 3600]),
    "a second list by hand": ([["Item", "Amount"], ["Salary", 5000], ["Bonus", 100], ["Total income", "=SUM(B2:B3)"]],
                              [["Rent", 1000], ["Food", 500], ["Total expenses", "=B5+B6"], ["Net", "=B4-B7"]], [5100, 1000, 500, 1500, 3600]),
}


@pytest.mark.parametrize("case", UNDER)
def test_what_belongs_under_the_total_goes_there(tmp_path, case):
    old, new, want = UNDER[case]
    p = book(tmp_path, old)
    add(p, *new)
    assert rows(p) == [*old, *new]
    assert worked_out(p, *[f"B{4 + i}" for i in range(len(want))]) == want


def test_an_invoice_with_its_tax(tmp_path):
    old = [["Item", "Qty", "Price", "Amount"], ["Pen", 2, 5, "=B2*C2"], ["Pad", 1, 8, "=B3*C3"], ["Subtotal", None, None, "=SUM(D2:D3)"]]
    p = book(tmp_path, old)
    add(p, ["VAT", "", "", "=D4*0.14"], ["Total due", "", "", "=D4+D5"])
    assert rows(p)[3:] == [["Subtotal", "=SUM(D2:D3)"], ["VAT", "=D4*0.14"], ["Total due", "=D4+D5"]] and worked_out(p, "D4", "D5", "D6") == [18, 2.52, 20.52]


def test_a_heading_goes_with_its_list(tmp_path):
    old = [["Income"], ["Salary", 5000], ["Total income", "=SUM(B2:B2)"]]
    new = [["Expenses"], ["Rent", 1000], ["Food", 500], ["Total expenses", "=SUM(B5:B6)"], ["Net", "=B3-B7"]]
    p = book(tmp_path, old)
    add(p, *new)
    assert rows(p) == [*old, *new] and worked_out(p, "B3", "B7", "B8") == [5000, 1500, 3500]


def test_a_second_list_added_line_by_line(tmp_path):
    p = book(tmp_path, COSTS)
    new = [["By month", "Cost"], ["Jan", 70], ["Total", "=SUM(B6:B6)"]]
    for r in new:
        add(p, r)
    assert rows(p) == [*COSTS, *new]


@pytest.mark.parametrize("tax,grand", [("=B4*0.1", "=B4+B6"), ("=B5*0.1", "=B5+B6")], ids=["as at the end", "as it ends up"])
def test_a_line_for_the_list_and_then_its_tax(tmp_path, tax, grand):
    p = book(tmp_path, COSTS)
    add(p, ["Coffee", 30], ["VAT", tax], ["Grand total", grand])
    assert rows(p)[3:] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"], ["VAT", "=B5*0.1"], ["Grand total", "=B5+B6"]]
    assert worked_out(p, "B5", "B6", "B7") == [180, 18, 198]


def test_an_average_after_a_new_line_counts_it(tmp_path):
    for last in (3, 4):
        p = book(tmp_path, COSTS)
        add(p, ["Coffee", 30], ["Average", f"=AVERAGE(B2:B{last})"])
        assert rows(p)[3:] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"], ["Average", "=AVERAGE(B2:B4)"]]


def test_tax_goes_right_under_the_total_and_not_under_the_signatures(tmp_path):
    for row in (5, 8):                                      # counted from the total, or from the end of the sheet
        p = book(tmp_path, [*COSTS, [], ["Prepared by", "Sam"], ["Approved by", "Kim"]])
        add(p, ["Shipping", 5], ["Grand total", f"=B4+B{row}"])
        assert rows(p) == [*COSTS, ["Shipping", 5], ["Grand total", "=B4+B5"], [], ["Prepared by", "Sam"], ["Approved by", "Kim"]]


def test_a_line_of_the_list_stays_one(tmp_path):
    for new in (["Tax advisor", 40], ["Paid ads", 40], ["Delivery van", 40]):
        p = book(tmp_path, COSTS)
        add(p, new)
        assert rows(p)[3:] == [new, ["Total", "=SUM(B2:B4)"]]
    p = book(tmp_path, [["Item", "Cost"], ["Rent", 100], ["Tax", 50], ["Total", "=SUM(B2:B3)"]])
    add(p, ["Shipping", 5])                                 # this list has such lines
    assert rows(p)[3:] == [["Shipping", 5], ["Total", "=SUM(B2:B4)"]]
    p = book(tmp_path, [["Item", "Cost", "Share"], ["a", 1, "=B2/$B$4"], ["b", 3, "=B3/$B$4"], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"]])
    add(p, ["c", 4], ["d", 2, "=B5/$B$4"])
    assert [r[0] for r in rows(p)] == ["Item", "a", "b", "c", "d", "Total"] and worked_out(p, "B6") == [10]


def test_a_later_line_still_joins_the_list(tmp_path):
    p = book(tmp_path, COSTS)
    add(p, ["Budget", 500], ["Remaining", "=B5-B4"])
    add(p, ["Coffee", 30])
    assert rows(p)[3:] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"], ["Budget", 500], ["Remaining", "=B6-B5"]]


def test_a_typed_amount_that_nothing_counts_is_said(tmp_path):
    assert "under the total, which does not count it" in add(book(tmp_path, COSTS), ["Shipping", 5])
    assert "does not count" not in add(book(tmp_path, COSTS), ["Shipping", 5], ["Grand total", "=B4+B5"])


# ---------------------------------------------------------------- Excel tables
def table(tmp_path, more=(), last=3):
    def make(wb, ws):
        ws.add_table(Table(displayName="Costs", ref=f"A1:B{last}"))
        ws["D1"] = "=SUM(Costs[Cost])"
    return book(tmp_path, [["Item", "Cost"], ["a", 1], ["b", 2], *more], more=make)


def ref(p):
    return openpyxl.load_workbook(p).active.tables["Costs"].ref


@pytest.mark.parametrize("name", ["Total", "All of it"])
@pytest.mark.parametrize("total", ["=SUM(Costs[Cost])", "=SUM(B2:B3)", "=SUBTOTAL(109,Costs[Cost])"])
def test_a_total_under_a_table_is_not_one_of_its_lines(tmp_path, total, name):
    p = table(tmp_path)
    add(p, [name, total], ["Tax", "=B4*0.1"])
    assert ref(p) == "A1:B3" and rows(p)[3:] == [[name, total], ["Tax", "=B4*0.1"]]
    assert worked_out(p, "B4", "B5", "D1") == [3, .3, 3]
    add(p, ["c", 3])                                        # and a new line goes into the table, above it
    assert ref(p) == "A1:B4" and worked_out(p, "B5", "B6", "D1") == [6, .6, 6]


def test_a_note_first_changes_nothing(tmp_path):
    p = table(tmp_path)
    add(p, ["Note: not final"], ["c", 3])
    assert ref(p) == "A1:B4" and [r[0] for r in rows(p)] == ["Item", "a", "b", "c", "Note: not final"]
    p = book(tmp_path, COSTS)
    add(p, ["Note: not final"], ["Coffee", 30], ["Average", "=AVERAGE(B2:B3)"])
    assert rows(p)[3:] == [["Coffee", 30], ["Total", "=SUM(B2:B4)"], ["Note: not final"], ["Average", "=AVERAGE(B2:B4)"]]


def test_tax_under_the_total_of_a_table(tmp_path):
    p = table(tmp_path, [["c", 3], ["Total", "=SUM(B2:B4)"]], last=4)
    add(p, ["Tax", "=B5*0.1"])
    assert ref(p) == "A1:B4" and rows(p)[4:] == [["Total", "=SUM(B2:B4)"], ["Tax", "=B5*0.1"]]
    assert worked_out(p, "B5", "B6", "D1") == [6, .6, 6]


def test_lines_and_then_the_total_of_a_table(tmp_path):
    p = table(tmp_path)
    add(p, ["c", 3], ["Total", "=SUM(Costs[Cost])"], ["Tax", "=B5*0.1"])
    assert ref(p) == "A1:B4" and worked_out(p, "B5", "B6", "D1") == [6, .6, 6]


def test_a_table_s_own_totals_row(tmp_path):
    p = table(tmp_path, [["Total", "=SUBTOTAL(109,Costs[Cost])"]], last=4)
    wb = openpyxl.load_workbook(p)
    t = wb.active.tables["Costs"]
    t.totalsRowCount, t.tableColumns[0].totalsRowLabel, t.tableColumns[1].totalsRowFunction = 1, "Total", "sum"
    wb.save(p)
    add(p, ["Tax", "=B4*0.1"])
    assert ref(p) == "A1:B4" and worked_out(p, "B4", "B5") == [3, .3]
    add(p, ["c", 3])
    assert ref(p) == "A1:B5" and worked_out(p, "B5", "B6") == [6, .6]


def test_a_worked_out_column_of_a_table_is_no_total(tmp_path):
    p = book(tmp_path, [["Item", "Cost", "So far"], ["a", 1, "=SUM(B$2:B2)"], ["b", 2, "=SUM(B$2:B3)"]],
             more=lambda wb, ws: ws.add_table(Table(displayName="Costs", ref="A1:C3")))
    add(p, ["c", 3, "=SUM(B$2:B4)"])
    assert ref(p) == "A1:C4" and worked_out(p, "C4") == [6]


def test_the_look_of_the_lines_under_a_total(tmp_path):
    def money(wb, ws):
        for r in (2, 3, 4):
            ws.cell(r, 2).number_format = "$#,##0.00"
    p = book(tmp_path, COSTS, more=money)
    edit(p, *[{"op": "add_row", "values": v} for v in (["VAT", "=B4*0.14"], ["Tax rate", "14%"], ["Grand total", "=B4+B5"])])
    ws = openpyxl.load_workbook(p).active
    assert [ws.cell(r, 2).number_format for r in (5, 7)] == ["$#,##0.00"] * 2 and ws["B6"].value == .14 and "%" in ws["B6"].number_format
    assert ws["A7"].font.b and not ws["A5"].font.b
