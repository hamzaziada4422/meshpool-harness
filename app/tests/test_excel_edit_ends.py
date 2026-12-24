"""Excel edits a reviewer broke (swarm item EXCEL, fifth review): the total stands after an empty row or on top of the
list, and a cash book goes on under its last balance."""
import pytest

from tests.test_excel_edit_below_total import worked_out
from tests.test_excel_edit_order import add, book, rows

LIST = [["Item", "Cost"], ["Rent", 100], ["Food", 50]]

# what stands after the empty row under Rent and Food (row 4); the row of the total and what the last line shows with Coffee, 30
FEET = {
    "income": ([["Total", "=SUM(B2:B3)"], ["Income", 3000], ["Left over", "=B6-B5"]], 6, 2820),
    "by hand": ([["All together", "=B2+B3"], ["Income", 3000], ["Left over", "=B6-B5"]], 6, 2820),
    "goal": ([["Total", "=SUM(B2:B3)"], ["Goal", 400]], 6, 400),
    "guests": ([["Total", "=SUM(B2:B3)"], ["Guests", 4], ["Each", "=B5/B6"]], 6, 45),
    "hours": ([["Total hours", "=SUM(B2:B3)"], ["Pay rate", 20], ["Pay", "=B5*B6"]], 6, 3600),
    "range over the empty row": ([["Total", "=SUM(B2:B4)"], ["Income", 3000], ["Left over", "=B6-B5"]], 6, 2820),
    "arabic": ([["الإجمالي", "=SUM(B2:B3)"], ["الراتب", 3000], ["الفائض", "=B6-B5"]], 6, 2820),
    "summary": ([["Summary"], ["Total", "=SUM(B2:B3)"], ["Income", 3000], ["Left", "=B7-B6"]], 7, 2820),
    "summary with two headings": ([["Summary", "Amount"], ["All", "=SUM(B2:B3)"], ["Goal", 400]], 7, 400),
    "income first": ([["Income", 3000], ["Total", "=SUM(B2:B3)"], ["Left", "=B5-B6"]], 7, 2820),
    "empty rows on both sides": ([["Total", "=SUM(B2:B3)"], [], ["Income", 3000], ["Left", "=B7-B5"]], 6, 2820),
}


@pytest.mark.parametrize("case", FEET)
def test_a_total_after_an_empty_row_counts_the_new_line(tmp_path, case):
    foot, at, want = FEET[case]
    p = book(tmp_path, [*LIST, [], *foot])
    assert f"above its total in row {at}" in add(p, ["Coffee", 30])
    assert rows(p)[3] == ["Coffee", 30]
    assert worked_out(p, f"B{at}", f"B{5 + len(foot)}") == [180, want]


def test_a_filter_on_the_list_does_not_hide_its_total(tmp_path):
    def filtered(wb, ws):
        ws.auto_filter.ref = "A1:B3"
    p = book(tmp_path, [*LIST, [], ["All together", "=B2+B3"], ["Income", 3000]], more=filtered)
    add(p, ["Coffee", 30])
    assert worked_out(p, "B6") == [180]


def test_lines_added_under_a_total_after_an_empty_row(tmp_path):
    p = book(tmp_path, [*LIST, [], ["Total", "=SUM(B2:B3)"]])
    add(p, ["Coffee", 30], ["Income", 3000], ["Left over", "=B7-B5"])
    assert [r[0] for r in rows(p) if r] == ["Item", "Rent", "Food", "Coffee", "Total", "Income", "Left over"]
    assert worked_out(p, "B6", "B8") == [180, 2820]


@pytest.mark.parametrize("gap", [[], [[]]])
def test_a_new_list_under_that_total_stays_a_list(tmp_path, gap):
    p = book(tmp_path, [*LIST, [], ["Total", "=SUM(B2:B3)"], *gap, ["Income", "Amount"], ["Pay", 900], ["Gift", 10]])
    add(p, ["Bonus", 7])
    assert rows(p)[-1] == ["Bonus", 7] and worked_out(p, "B5") == [150]


def test_a_second_list_that_also_shows_the_first_total(tmp_path):
    p = book(tmp_path, [*LIST, [], ["Item", "Cost"], ["Taxi", 20], ["Bus", 10], ["This list", "=SUM(B6:B7)"], ["First list", "=SUM(B2:B3)"]])
    add(p, ["Metro", 5])
    assert worked_out(p, "B9", "B10") == [35, 150]


# ---------------------------------------------------------------- a cash book
def cash(sums: bool, gap: bool, name="Closing"):
    a, b, c = ("=SUM(B2:B3)", "=SUM(B4:B5)", "=SUM(B6:B7)") if sums else ("=B2+B3", "=B4+B5", "=B6+B7")
    old = [["", "Amt"], ["Opening", 100], ["In", 20], [f"{name} Jan", a], ["In Feb", 30], [f"{name} Feb", b]]
    if gap:
        old.insert(4, [])
        b, c = ("=SUM(B4:B6)", "=SUM(B7:B8)") if sums else ("=B4+B6", "=B7+B8")
        old[-1][1] = b
    return old, [["In Mar", 5], [f"{name} Mar", c]]


@pytest.mark.parametrize("name", ["Closing", "Balance", "رصيد"])
@pytest.mark.parametrize("gap", [False, True])
@pytest.mark.parametrize("sums", [False, True])
def test_the_next_month_of_a_cash_book_goes_under_the_last(tmp_path, sums, gap, name):
    old, new = cash(sums, gap, name)
    p = book(tmp_path, old)
    add(p, *new)
    n = len(old)
    assert [r[0] for r in rows(p)[-3:]] == [f"{name} Feb", "In Mar", f"{name} Mar"]
    assert worked_out(p, "B4", f"B{n}", f"B{n + 2}") == [120, 150, 155]


def test_money_out_in_a_cash_book(tmp_path):
    p = book(tmp_path, [["", "Amt"], ["Opening", 100], ["In", 20], ["Closing Jan", "=B2+B3"], ["In", 30], ["Out", 7], ["Closing Feb", "=B4+B5-B6"]])
    add(p, ["In", 5], ["Out", 1], ["Closing Mar", "=B7+B8-B9"])
    assert worked_out(p, "B4", "B7", "B10") == [120, 143, 147]


def test_a_line_alone_names_the_balance_that_leaves_it_out(tmp_path):
    p = book(tmp_path, cash(False, False)[0])
    assert "the total in row 6 does not count it" in add(p, ["In Mar", 5])
    assert worked_out(p, "B4", "B6") == [120, 150]


def test_the_first_carried_month(tmp_path):
    p = book(tmp_path, cash(False, False)[0][:4])
    add(p, ["In Feb", 30], ["Closing Feb", "=B4+B5"])
    assert worked_out(p, "B4", "B6") == [120, 150]


# ---------------------------------------------------------------- a total on top
TOPS = {
    "total": ([["Total", "=SUM(B3:B4)"]], 1),
    "by hand": ([["Total", "=B3+B4"]], 1),
    "under a title": ([["My budget"], ["Total", "=SUM(B4:B5)"]], 2),
    "income, spent, left": ([["Income", 3000], ["Spent", "=SUM(B5:B6)"], ["Left", "=B1-B2"]], 2),
    "by hand, an empty row": ([["Total", "=B4+B5"], []], 1),
}


@pytest.mark.parametrize("bottom", [False, True])
@pytest.mark.parametrize("case", TOPS)
def test_a_total_on_top_of_the_list_counts_the_new_lines(tmp_path, case, bottom):
    top, at = TOPS[case]
    first = len(top) + 2
    p = book(tmp_path, [*top, *LIST, *([["Total", f"=SUM(B{first}:B{first + 1})"]] if bottom else [])])
    add(p, ["Coffee", 30], ["Tea", 10])
    assert worked_out(p, f"B{at}", *([f"B{first + 4}"] if bottom else [])) == [190] * (1 + bottom)
    if case.startswith("income"):
        assert worked_out(p, "B3") == [2810]


def test_a_total_in_the_heading(tmp_path):
    p = book(tmp_path, [["Item", "=SUM(B2:B3)"], *LIST[1:]])
    add(p, ["Coffee", 30])
    assert worked_out(p, "B1") == [180]


def test_groups_with_their_sum_on_top(tmp_path):
    p = book(tmp_path, [["Item", "Cost"], ["Home", "=SUM(B3:B4)"], ["Rent", 100], ["Power", 5], ["Food", "=SUM(B6:B7)"], ["Bread", 5],
                        ["Milk", 3], ["Total", "=B2+B5"]])
    add(p, ["Eggs", 2])
    assert worked_out(p, "B2", "B5", "B9") == [105, 10, 115]


@pytest.mark.parametrize("old, said", [
    ([["Total", 150], *LIST], "the total in B1 is a typed number"),
    ([*LIST[:2], ["All together", "=B2"], ["Goal", 500]], "B3 (=B2) reads only the line above it"),
    ([*LIST[:2], [], ["All together", "=B2"]], "B5 (=B2) reads only the line above it"),
])
def test_what_may_be_the_total_and_leaves_the_line_out_is_named(tmp_path, old, said):
    assert said in add(book(tmp_path, old), ["Coffee", 30])
