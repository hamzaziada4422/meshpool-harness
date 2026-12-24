"""A cell on the only line of a list may be meant as its first value (Opening balance, Original loan), and a closing row
right under the lines is no worked-out line to copy (swarm item EXCEL, eighth review)."""
import openpyxl
import pytest

from tests.test_excel_edit_latest import HEAD, worked_out
from tests.test_excel_edit_order import add, book

OPEN = ["1 Jan", "Cash in hand", None, None, 100]


def sale(n):
    return [f"{n} Jan", "Sale", 50, None, f"=E{n - 1}+C{n}-D{n}"]


FIRST = {
    "opening": (["Opening balance", None, None, None, "=E4"], HEAD, OPEN, sale(5), "E1", 100),
    "loan": (["Original loan", None, "=C4"], ["Month", "Paid", "Owed"], ["Jan", 0, 12000], ["Feb", 1000, "=C4-B5"], "C1", 12000),
    "weight": (["Start weight", "=B4"], ["Day", "Weight"], ["Mon", 80], ["Tue", "=B4-1"], "B1", 80),
    "Arabic stock": (["المخزون الأول", None, None, "=D4"], ["التاريخ", "وارد", "منصرف", "المخزون"], ["1 يناير", 10, None, 10],
                     ["2 يناير", 5, 2, "=D4+B5-C5"], "D1", 10),
}


@pytest.mark.parametrize("case", FIRST)
def test_the_first_value_stays_when_a_second_line_comes(tmp_path, case):
    top, head, line, new, cell, want = FIRST[case]
    p = book(tmp_path, [top, [], head, line])
    msg = add(p, new)
    assert worked_out(p, cell) == [want]
    assert f"{cell} ({top[-1]}) still shows the earlier line" in msg


@pytest.mark.parametrize("names", [("Opening balance", "Closing balance"), ("الرصيد الافتتاحي", "الرصيد الختامي")])
def test_opening_stays_and_closing_follows(tmp_path, names):
    p = book(tmp_path, [*[[n, None, None, None, "=E5"] for n in names], [], HEAD, OPEN])
    msg = add(p, sale(6))
    assert worked_out(p, "E1", "E2") == [100, 150]
    assert "cell E2 that shows the latest value of column E now reads E6" in msg
    add(p, sale(7))
    assert worked_out(p, "E1", "E2") == [100, 200]


def test_the_opening_balance_under_the_total(tmp_path):
    p = book(tmp_path, [HEAD, OPEN, ["Total", None, "=SUM(C2:C2)", "=SUM(D2:D2)"], ["Opening balance", None, None, None, "=E2"],
                        ["Closing balance", None, None, None, "=E2"]])
    add(p, sale(3))
    assert worked_out(p, "C4", "E5", "E6") == [50, 100, 150]


def test_several_lines_in_one_call_leave_the_first_value(tmp_path):
    p = book(tmp_path, [FIRST["opening"][0], [], HEAD, OPEN])
    add(p, sale(5), sale(6), sale(7))
    assert worked_out(p, "E1", "E7") == [100, 250]


@pytest.mark.parametrize("foot", ["=C4", "=$C$4", "=C4-C2"])
@pytest.mark.parametrize("label", ["Closing balance", "Current stock", "الرصيد الختامي"])
def test_a_closing_row_right_under_the_lines_is_not_filled_down(tmp_path, label, foot):
    p = book(tmp_path, [["Date", "In", "Bal"], ["a", 10, "=B2"], ["b", 5, "=C2+B3"], ["c", 7, "=C3+B4"], [label, None, foot]])
    msg = add(p, ["d", 3], ["e", 4])
    ws = openpyxl.load_workbook(p).active
    assert [ws["C6"].value, ws["C7"].value] == [None, None] and ws["C5"].value == foot
    assert f"C6 is left empty, as C5 ({foot}) only reads earlier rows" in msg


def test_worked_out_columns_still_go_down(tmp_path):
    p = book(tmp_path, [["Day", "In", "Bal", "Price", "Rate"], ["a", 10, "=B2", "=5*2", "=$H$1"], ["b", 5, "=C2+B3", "=D2*2", "=$H$1"],
                        ["c", 7, "=C3+B4", "=D3*2", "=$H$1"]], more=lambda wb, ws: ws.__setitem__("H1", 9))
    msg = add(p, ["d", 3])
    assert worked_out(p, "C5", "D5", "E5") == [25, 80, 9] and "left empty" not in msg


def test_a_column_that_repeats_the_line_above_goes_down(tmp_path):
    p = book(tmp_path, [["Year", "Loss of value", "Worth"], ["one", 100, "=1000-B2"], ["two", "=B2", "=C2-B3"], ["three", "=B3", "=C3-B4"]])
    msg = add(p, ["four"], ["five", 50])
    assert worked_out(p, "B5", "C5", "C6") == [100, 600, 550] and "left empty" not in msg
