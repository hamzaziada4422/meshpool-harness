"""add_row with `after`: the list that holds that line gets the new one, above its own total. Where it can't go there, the reply says so."""
from __future__ import annotations

import pytest
from tests.test_excel_edit_breaker_r1 import _here, book, edit, words  # noqa: F401 (the fixture shuts LibreOffice off)

PL = [["P&L"], ["Line", "2027"], ["Sales", 900], ["Fees", 100], ["Total income", "=SUM(B3:B4)"], ["Rent", 200], ["Travel", 80], ["Total costs", "=SUM(B6:B7)"],
      ["Profit", "=B5-B8"], ["Brought forward", 50], ["Cumulative", "=B9+B10"]]
SHEET = [["Assets", "2027"], ["Cash", 10], ["Stock", 20], ["Total assets", "=SUM(B2:B3)"], [None], ["Liabilities", "2027"], ["Loans", 15], ["Equity", 15],
         ["Total liabilities", "=SUM(B7:B8)"], ["Check", "=B4-B9"]]


def row(after, name="Airport", v=30):
    return {"op": "add_row", "sheet": "M", "values": [name, v], "after": after}


@pytest.mark.parametrize("rows,after,at,total", [(PL, 7, 8, "=SUM(B6:B8)"), (PL, 4, 5, "=SUM(B3:B5)"), (SHEET, 3, 4, "=SUM(B2:B4)"), (SHEET, 8, 9, "=SUM(B7:B9)")])
def test_it_goes_right_after_the_last_line_of_any_list(rows, after, at, total):
    book(M=rows)
    msg, bad, f, _ = edit(row(after))
    assert not bad and (f["M", f"A{at}"], f["M", f"B{at + 1}"]) == ("Airport", total), msg
    assert "not right after" not in words(msg) and "does not count" not in words(msg), msg


@pytest.mark.parametrize("rows,after,at", [(PL, 6, 8), (PL, 9, 11), (SHEET, 2, 4)])
def test_after_a_line_in_the_middle_it_goes_to_the_end_of_that_list_and_says_so(rows, after, at):
    book(M=rows)
    msg, _, f, _ = edit(row(after))
    assert f["M", f"A{at}"] == "Airport" and f"not right after row {after}: a new line goes to the end of that list" in words(msg), msg


@pytest.mark.parametrize("after", [1, 2, 5, 8, 11, 40])
def test_after_a_heading_or_a_total_the_reply_says_that_it_went_elsewhere(after):
    book(M=PL)
    msg, _, f, _ = edit(row(after))
    at = next(int(c[1:]) for (_, c), v in f.items() if v == "Airport")
    assert at == after + 1 or f"not right after row {after}: that row is no line of a list" in words(msg), msg


def test_two_lines_and_a_later_step_count_from_the_sheet_as_it_was_read():
    book(M=PL)
    msg, _, f, v = edit(row(4, "Grants", 10), row(7), {"op": "set_cell", "sheet": "M", "cell": "B7", "value": 81})
    assert [f["M", f"A{r}"] for r in (5, 9)] == ["Grants", "Airport"] and f["M", "B8"] == 81 and v["M", "B11"] == 1010 - 311, msg


def test_on_a_sheet_that_these_steps_fill_it_is_said_too():
    book(M=PL)
    sheet, rows = {"op": "add_sheet", "name": "New"}, [["Item", "Cost"], ["Rent", 5], ["Tea", 2]]
    lines = [{"op": "add_row", "sheet": "New", "values": r, "after": n} for n, r in enumerate(rows)]
    msg, _, f, _ = edit(sheet, *lines)
    assert f["New", "A3"] == "Tea" and "not right after" not in words(msg), msg
    book(M=PL)
    msg, _, f, _ = edit(sheet, *lines, {"op": "add_row", "sheet": "New", "values": ["Milk", 1], "after": 1})
    assert f["New", "A4"] == "Milk" and "not right after row 1" in words(msg), msg
