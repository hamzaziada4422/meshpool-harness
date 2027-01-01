"""The closing balance in a total row is the last line's balance, not a sum of balances (swarm item EXCEL, fifth review)."""
import openpyxl
import pytest
from openpyxl.worksheet.table import Table

from engines.forge import edits as E
from tests.test_excel_edit_order import add, book

HEAD = ["Date", "What", "In", "Out", "Balance"]


def worked_out(p, *refs):
    got = E.recalc_and_read(str(p), [f"S!{r}" for r in refs])["values"]
    return [v if isinstance(v := got[f"S!{r}"], str) else round(v, 2) for r in refs]


def cash(first=2):
    a = first
    return [["d1", "Open", 100, None, f"=C{a}-D{a}"], ["d2", "Rent", None, 40, f"=E{a}+C{a + 1}-D{a + 1}"],
            ["d3", "Pay", 50, None, f"=E{a + 1}+C{a + 2}-D{a + 2}"]]


SUMS = [None, "=SUM(C2:C4)", "=SUM(D2:D4)"]
FOOD = ["d4", "Food", None, 10]


@pytest.mark.parametrize("last", ["=E4", "=$E$4", "=+E4"])
@pytest.mark.parametrize("gap", [0, 1])
@pytest.mark.parametrize("label", ["Total", "Totals", "Balance", "Closing balance", "الإجمالي", "الرصيد"])
def test_the_closing_balance_is_that_of_the_new_line(tmp_path, label, gap, last):
    p = book(tmp_path, [HEAD, *cash(), *[[]] * gap, [label, *SUMS, last]])
    msg = add(p, FOOD)
    t = 6 + gap
    assert worked_out(p, "E5", f"C{t}", f"D{t}", f"E{t}") == [100, 150, 50, 100]
    assert "latest value of column E now reads E5" in msg and "2 ranges" in msg
    add(p, ["d5", "Tea", None, 5], ["d6", "Bus", None, 1])
    assert worked_out(p, f"E{t + 2}") == [94]
    assert openpyxl.load_workbook(p).active[f"E{t + 2}"].value == last.replace("4", "7")


@pytest.mark.parametrize("totals_row", [0, 1])
def test_the_closing_balance_of_a_table(tmp_path, totals_row):
    def table(wb, ws):
        ws.add_table(Table(displayName="T", ref=f"A1:E{4 + totals_row}", totalsRowCount=totals_row or None))
    p = book(tmp_path, [HEAD, *cash(), ["Total", *SUMS, "=E4"]], more=table)
    add(p, FOOD)
    assert worked_out(p, "C6", "E6") == [150, 100]


@pytest.mark.parametrize("top", [["Total", None, "=SUM(C4:C6)", "=SUM(D4:D6)", "=E6"], ["Balance now", None, None, None, "=E6"]])
def test_the_balance_on_top_of_the_list(tmp_path, top):
    p = book(tmp_path, [top, [], HEAD, *cash(4)])
    add(p, FOOD)
    assert worked_out(p, "E1") == [100]


def test_the_balance_apart_under_the_list(tmp_path):
    p = book(tmp_path, [HEAD, *cash(), [], ["Money in hand", None, None, None, "=E4"]])
    add(p, FOOD)
    assert worked_out(p, "E7") == [100]


OTHERS = {
    "loan": (["Month", "Paid", "Left"], [1, 100, 900], [2, 100, 800], [3, 100, 700], 700),
    "odometer": (["Day", "Km", "Odometer"], ["a", 10, 1010], ["b", 20, 1030], ["c", 30, 1060], 1060),
    "stock": (["Day", "Sold", "Stock left"], ["a", 3, "=20-B2"], ["b", 4, "=C2-B3"], ["c", 5], 8),
    "running sum": (["Month", "Sales", "So far"], ["a", 3, "=SUM(B$2:B2)"], ["b", 4, "=SUM(B$2:B3)"], ["c", 5], 12),
}


@pytest.mark.parametrize("case", OTHERS)
def test_other_columns_that_show_the_latest_value(tmp_path, case):
    head, one, two, new, want = OTHERS[case]
    p = book(tmp_path, [head, one, two, ["Total", "=SUM(B2:B3)", "=C3"]])
    add(p, new)
    assert worked_out(p, "C5") == [want]


def test_one_line_with_a_typed_balance(tmp_path):
    p = book(tmp_path, [["Month", "Paid", "Left"], [1, 100, 900], ["Total", "=SUM(B2:B2)", "=C2"]])
    add(p, [2, 100, 800])
    assert worked_out(p, "B4", "C4") == [200, 800]


def test_one_line_that_the_next_goes_on_from(tmp_path):
    p = book(tmp_path, [HEAD, cash()[0], ["Total", None, "=SUM(C2:C2)", "=SUM(D2:D2)", "=E2"]])
    add(p, ["d2", "Rent", None, 40, "=E2+C3-D3"])
    assert worked_out(p, "E4") == [60]


def test_the_only_line_of_a_list_is_summed_and_that_of_a_group_is_left_alone(tmp_path):
    p = book(tmp_path, [["Name", "Hours", "Rate", "Pay"], ["A", 1, 5, "=B2*C2"], ["Total", None, None, "=D2"]])
    add(p, ["B", 2, 5])
    assert worked_out(p, "D4") == [15]
    p = book(tmp_path, [["Item", "Cost"], ["Rent", 100], ["Fees", 5], ["Home", "=SUM(B2:B3)"], ["Food", 50], ["Total", "=B5"]])
    msg = add(p, ["Coffee", 30])                              # the total of a group, or the last line? left as it was, and said
    assert worked_out(p, "B7") == [50] and "B7 (=B5) does not count the new row" in msg


def test_a_new_line_without_the_value_is_said(tmp_path):
    p = book(tmp_path, [["Day", "Qty", "Unit price"], ["a", 3, 10], ["b", 4, 11], ["Total", "=SUM(B2:B3)", "=C3"]])
    assert "still reads an earlier row" in add(p, ["c", 5])
    add(p, ["d", 5, 12])
    assert worked_out(p, "B6", "C6") == [17, 12]


WORDS = {
    "currency": (["Item", "Amount", "Currency"], ["USD", "USD"], "USD"),
    "status": (["Date", "In", "Status"], ["ok", "late"], "paid"),
    "Arabic": (["البند", "المبلغ", "الحالة"], ["مدفوع", "متأخر"], "مدفوع"),
    "one line": (["Item", "Amount", "Currency"], ["USD"], "EUR"),
}


@pytest.mark.parametrize("place", ["under", "table", "on top"])
@pytest.mark.parametrize("case", WORDS)
def test_the_last_words_of_a_column_are_never_added_up(tmp_path, case, place):
    head, words, new = WORDS[case]
    a = 4 if place == "on top" else 2
    z = a + len(words) - 1
    total = ["الإجمالي" if case == "Arabic" else "Total", f"=SUM(B{a}:B{z})", f"=C{z}"]
    lines = [[f"x{i}", 10, w] for i, w in enumerate(words)]
    rows = [total, [], head, *lines] if place == "on top" else [head, *lines, total]
    more = (lambda wb, ws: ws.add_table(Table(displayName="T", ref=f"A1:C{z}"))) if place == "table" else None
    p = book(tmp_path, rows, more=more)
    msg = add(p, ["y", 7, new])
    t = 1 if place == "on top" else z + 2
    assert worked_out(p, f"B{t}", f"C{t}") == [10 * len(words) + 7, new]
    assert f"latest value of column C now reads C{z + 1}" in msg and "#VALUE" not in msg
    add(p, ["y", 1, "a"], ["y", 1, "b"])
    t = 1 if place == "on top" else t + 2
    assert worked_out(p, f"B{t}", f"C{t}") == [10 * len(words) + 9, "b"]


def test_words_the_total_row_shows_stay_when_the_new_line_has_none(tmp_path):
    p = book(tmp_path, [["Item", "Amount", "Currency"], ["a", 10, "USD"], ["b", 5, "USD"], ["Total", "=SUM(B2:B3)", "=C3"]])
    assert "still reads an earlier row" in add(p, ["c", 7])
    assert worked_out(p, "B5", "C5") == [22, "USD"]
    p = book(tmp_path, [["Item", "Amount", "Currency"], ["a", 10, "USD"], ["b", 5, "EUR"], ["Total", "=SUM(B2:B3)", "=C2"]])
    add(p, ["c", 7, "SAR"])
    assert worked_out(p, "B5", "C5") == [22, "USD"]           # the first line's words, on purpose


@pytest.mark.parametrize("together", [True, False])
def test_a_new_line_with_words_for_its_amount_is_not_added_with_plus(tmp_path, together):
    p = book(tmp_path, [["Item", "Amount"], ["a", 10], ["b", 5], ["Total", "=B2+B3"]])
    new = [["c", 7], ["d", "to be set"], ["e", 1]]
    for lines in [new] if together else [[n] for n in new]:
        add(p, *lines)
    assert worked_out(p, "B7") == [23]
    p = book(tmp_path, [["Item", "Amount"], ["a", 10], ["b", 5], ["Total", "=B2+B3"]])
    new = [["c", "to be set"], ["d", 7]]
    for lines in [new] if together else [[n] for n in new]:
        add(p, *lines)
    assert worked_out(p, "B6") == [22]


LEVEL = '=IF(B{0}>6,"high","low")'


@pytest.mark.parametrize("plain", [True, False])
@pytest.mark.parametrize("n", [1, 2])
def test_words_from_a_formula_are_never_added_up(tmp_path, n, plain):
    lines = [["a", 10, LEVEL.format(2)], ["b", 5, LEVEL.format(3)]][:n]
    p = book(tmp_path, [["Item", "Points", "Level"], *lines, ["Total", f"=B{n + 1}" if plain and n == 1 else f"=SUM(B2:B{n + 1})", f"=C{n + 1}"]])
    add(p, ["c", 7])
    assert worked_out(p, f"B{n + 3}", f"C{n + 3}") == [22 if n == 2 else 17, "high"]
    add(p, ["d", 1, "none"])
    assert worked_out(p, f"C{n + 4}") == ["none"]


def test_the_date_of_the_only_line_is_not_added_to_the_next(tmp_path):
    from datetime import datetime
    p = book(tmp_path, [["Item", "Amount", "Paid on"], ["a", 10, datetime(2026, 1, 1)], ["Total", "=B2", "=C2"]])
    add(p, ["b", 7, "2026-01-03"])
    ws = openpyxl.load_workbook(p).active
    assert (ws["B4"].value, ws["C4"].value) == ("=B2+B3", "=C3")


def test_a_lookup_in_the_only_line_is_read_as_text_and_one_that_cannot_be_read_is_left_alone(tmp_path):
    # a look-up can be read now, and INDIRECT with an address like B2, so C4 follows the list as it does for a typed currency; INDIRECT with R2C2 still cannot
    def codes(wb, ws):
        for row in (["a", "USD"], ["b", "EUR"]):
            (wb["Codes"] if "Codes" in wb.sheetnames else wb.create_sheet("Codes")).append(row)
    p = book(tmp_path, [["Item", "Amount", "Currency"], ["a", 10, "=VLOOKUP(A2,Codes!A$1:B$9,2,FALSE)"], ["Total", "=B2", "=C2"]], more=codes)
    msg = add(p, ["b", 7])
    assert worked_out(p, "B4", "C4") == [17, "EUR"] and "latest value of column C now reads C3" in msg
    p = book(tmp_path, [["Item", "Amount", "Currency"], ["a", 10, '=INDIRECT("Codes!B"&ROW()-1)'], ["Total", "=B2", "=C2"]], more=codes)
    add(p, ["b", 7])
    assert worked_out(p, "B4", "C4") == [17, "EUR"]
    p = book(tmp_path, [["Item", "Amount", "Currency"], ["a", 10, '=INDIRECT("Codes!R"&ROW()-1&"C2",FALSE)'], ["Total", "=B2", "=C2"]], more=codes)
    msg = add(p, ["b", 7])
    assert worked_out(p, "B4", "C4") == [17, "USD"]
    assert "C4 (=C2) does not count the new row" in msg and "#VALUE" not in msg


def test_a_code_is_not_a_number_and_a_total_that_stops_short_is_said(tmp_path):
    p = book(tmp_path, [["Item", "Amount", "Code"], ["a", 10, "007"], ["Total", "=B2", "=C2"]])
    add(p, ["b", 7, "008"])
    assert worked_out(p, "B4", "C4") == [17, "008"]
    p = book(tmp_path, [["Item", "Amount"], ["a", 10], ["b", "to be set"], ["Total", "=B2"]])
    assert "B5 (=B2) does not count the new row" in add(p, ["c", 7])


def shown_as(fmt, *cells):
    def more(wb, ws):
        for c in cells:
            ws[c].number_format = fmt
    return more


@pytest.mark.parametrize("label", ["Total", "الإجمالي"])
@pytest.mark.parametrize("n", [1, 2])
@pytest.mark.parametrize("place", ["under", "table", "on top"])
def test_yes_and_no_are_never_added_up(tmp_path, place, n, label):
    a = 4 if place == "on top" else 2
    z = a + n - 1
    total, lines = [label, f"=SUM(B{a}:B{z})", f"=C{z}"], [["a", 10, True], ["b", 5, False]][:n]
    head = ["Item", "Amount", "Paid"]
    more = (lambda wb, ws: ws.add_table(Table(displayName="T", ref=f"A1:C{z}"))) if place == "table" else None
    p = book(tmp_path, [total, [], head, *lines] if place == "on top" else [head, *lines, total], more=more)
    add(p, ["c", 7, False], ["d", 1, True])
    t = 1 if place == "on top" else z + 3
    ws = openpyxl.load_workbook(p).active
    assert ws[f"C{t}"].value == f"=C{z + 2}" and ws[f"C{z + 2}"].value is True


ONE = {                                                       # the only line, how it is shown, the new one, what the total row reads then
    "yes": (True, "General", False, "=B3"),
    "yes, worked out": ("=1>0", "General", "=1>2", "=B3"),
    "date, worked out": ("=DATE(2026,1,1)+30", "yyyy-mm-dd", "2026-02-03", "=B3"),
    "today": ("=TODAY()", "yyyy-mm-dd", "2026-02-03", "=B3"),
    "hours": (0.4, "[h]:mm", 0.3, "=B2"),
    "rate": (0.1, "0%", 0.2, "=B2"),
    "text": ("12", "General", 7, "=B2"),
    "error": ("=1/0", "General", 7, "=B2"),
    "amount": (10, "General", 7, "=B2+B3"),
    "money, worked out": ("=2*5", '"EGP" #,##0.00', 7, "=B2+B3"),
}


@pytest.mark.parametrize("case", ONE)
def test_a_single_reference_is_a_sum_only_over_one_plain_number(tmp_path, case):
    value, fmt, new, want = ONE[case]
    p = book(tmp_path, [["Item", "Value"], ["a", value], ["Total", "=B2"]], more=shown_as(fmt, "B2"))
    msg = add(p, ["b", new])
    assert openpyxl.load_workbook(p).active["B4"].value == want
    assert ("does not count the new row" in msg) == (want == "=B2") and ("now reads B3" in msg) == (want == "=B3")


def test_a_due_date_worked_out_in_the_only_line(tmp_path):
    from datetime import datetime
    rows = [["Inv", "Date", "Days", "Due", "Amount"], ["a", datetime(2026, 1, 1), 30, "=B2+C2", 9], ["Total", None, None, "=D2", "=E2"]]
    for fmt, want in (("yyyy-mm-dd", "=D3"), ("General", "=D2")):
        p = book(tmp_path, rows, more=shown_as(fmt, "D2"))
        add(p, ["b", "2026-02-01", 30, None, 5])
        ws = openpyxl.load_workbook(p).active
        assert (ws["D4"].value, ws["E4"].value) == (want, "=E2+E3")


@pytest.mark.parametrize("label", ["Average", "Spent so far", "متوسط"])
def test_only_a_row_named_a_total_is_made_a_sum(tmp_path, label):
    p = book(tmp_path, [["Item", "Cost"], ["a", 10], [label, "=B2"]])
    assert "count the new row" in add(p, ["b", 7])
    assert "=B2" in [c.value for c in openpyxl.load_workbook(p).active["B"]]


def test_yes_in_a_column_of_amounts_is_not_added_with_plus(tmp_path):
    p = book(tmp_path, [["Item", "Amount"], ["a", 10], ["b", 5], ["Total", "=B2+B3"]])
    add(p, ["c", True], ["d", 7])
    assert worked_out(p, "B6") == [22]
    p = book(tmp_path, [["Item", "Paid"], ["a", True], ["b", True], ["Total", "=B2+B3"]])      # counted on purpose
    add(p, ["c", True])
    assert worked_out(p, "B5") == [3]


TABLE = {
    "balance": (["Date", "In", "Bal"], [["a", 10, "=B2"], ["b", 5, "=C2+B3"]], [["c", 7, "=C3+B4"]], [["Total", "=SUM(T[In])", "=C4"]]),
    "currency": (["Item", "In", "Cur"], [["a", 10, "USD"], ["b", 5, "USD"]], [["c", 7, "EUR"]], [["Total", "=SUM(T[In])", "=C4"]]),
    "two lines": (["Item", "In", "Cur"], [["a", 10, "USD"], ["b", 5, "USD"]], [["c", 3, "EUR"], ["d", 4, "EUR"]], [["Total", "=SUM(T[In])", "=C5"]]),
    "a row apart": (["Item", "In"], [["a", 10], ["b", 5]], [["c", 7]], [["Total", "=SUM(T[In])"], ["Last cost", "=B4"]]),
    "Arabic": (["البند", "In", "الرصيد"], [["أ", 10, "=B2"], ["ب", 5, "=C2+B3"]], [["ج", 7, "=C3+B4"]], [["الإجمالي", "=SUM(T[In])", "=C4"]]),
}


@pytest.mark.parametrize("case", TABLE)
def test_a_line_and_the_total_that_shows_it_in_one_call(tmp_path, case):
    head, lines, new, total = TABLE[case]
    p = book(tmp_path, [head, *lines], more=lambda wb, ws: ws.add_table(Table(displayName="T", ref=f"A1:{'ABC'[len(head) - 1]}3")))
    add(p, *new, *total)
    at = 4 + len(new)
    assert worked_out(p, f"B{at}") == [22]
    assert openpyxl.load_workbook(p).active.tables["T"].ref.endswith(str(at - 1))


def test_a_line_left_out_of_a_table_is_said_and_a_goal_stays_out(tmp_path):
    def table(wb, ws):
        ws.add_table(Table(displayName="T", ref="A1:B3"))
    rows = [["Item", "Cost"], ["a", 10], ["b", 5]]
    p = book(tmp_path, rows, more=table)
    assert "does not count it" in add(p, ["c", 7], ["Total", "=SUM(T[Cost])"], ["Newest", "=B4"])
    p = book(tmp_path, rows, more=table)
    assert "does not count it" not in add(p, ["Target", 300], ["Spent", "=SUM(T[Cost])"], ["Left", "=B4-B5"])
    assert worked_out(p, "B5", "B6") == [15, 285]


@pytest.mark.parametrize("label, want", [("Total", 90), ("Closing balance", 100)])
def test_one_line_worked_out_from_its_own_cells_beside_a_sum(tmp_path, label, want):
    p = book(tmp_path, [HEAD, cash()[0], [label, None, "=SUM(C2:C2)", "=SUM(D2:D2)", "=E2"]])
    msg = add(p, ["d2", "Rent", None, 10])
    assert worked_out(p, "D4", "E4") == [10, want]
    assert want == 90 or "E4 (=E2) does not count the new row" in msg
