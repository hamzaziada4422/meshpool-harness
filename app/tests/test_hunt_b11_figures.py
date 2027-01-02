"""A customer's office, round 11: two right workbooks were called wrong against the list they were built from (figures_match.reconcile)."""
import csv

import pytest
from openpyxl import Workbook

from meshpool_harness.figures_match import reconcile

IDS = [f"INV-{1001 + i}" for i in range(6)]
AMOUNTS = [1200.5, 980, 455.25, 7600, 310, 2210]
LIST = list(zip(IDS, AMOUNTS))
ONE, SOURCE = IDS[0], [["Invoice", "Amount"], *LIST]


def _off(tmp_path, book, source=SOURCE):
    wb = Workbook()
    for r in book:
        wb.active.append(list(r))
    wb.save(tmp_path / "book.xlsx")
    with open(tmp_path / "src.csv", "w", newline="") as f:
        csv.writer(f).writerows(source)
    return [x for a in reconcile([tmp_path / "book.xlsx"], [tmp_path / "src.csv"]) for x in a["off"]]


HEAD = ["Invoice", "Item", "Invoice total"]
LINES = [(i, x, a) for i, a in LIST for x in "ab"]


@pytest.mark.parametrize("book,source", [
    ([HEAD, *LINES], [["Invoice", "Invoice total"], *LIST]),                             # the total on each line
    ([HEAD, *LINES, (ONE, "a", 1200.5)], [["Invoice", "Invoice total"], *LIST]),         # and two of the lines are equal
    ([HEAD, *LINES[:2], *LINES[2::2]], [["Invoice", "Invoice total"], *LIST]),         # one invoice only has two lines
    (SOURCE, [*SOURCE, LIST[0]]), (SOURCE, [*SOURCE, LIST[0], LIST[0]]),                 # a copy in the source, left out
    ([*SOURCE, LIST[0]], [*SOURCE, LIST[0], LIST[0]]),
    (SOURCE, [*SOURCE, (ONE, 1100)]),                                                    # the older amount, left out
    ([["Invoice", "Item", "Amount"], *[(i, x, a / 2) for i, a in LIST for x in ("visit", "visit")]], SOURCE),      # two equal lines
    ([["Invoice", "Due date", "Amount"], *[(i, x, a / 2) for i, a in LIST for x in ("1 May", "1 June")]], SOURCE),
    ([*SOURCE, (ONE, -200)], SOURCE),                                                    # a credit note of its own
])
def test_a_right_workbook_is_not_called_wrong(tmp_path, book, source):
    assert _off(tmp_path, book, source) == []


@pytest.mark.parametrize("book,source,told", [
    ([*SOURCE, LIST[0]], SOURCE, "INV-1001 is counted 2 times"),
    ([*SOURCE, *LIST], SOURCE, "INV-1006 is counted 2 times"),                           # the whole list in twice
    ([["Invoice", "Amount"], (ONE, 1290.5), *LIST[1:]], SOURCE, "INV-1001 is 1,290.50"),
    ([["Invoice", "Amount"], (ONE, 0), *LIST[1:]], SOURCE, "INV-1001 is 0.00"),
    ([["Invoice", "Amount"], (ONE, 1290.5), *LIST[1:]], [*SOURCE, LIST[0]], "INV-1001 is 1,290.50"),               # neither of the two
    ([["Invoice", "Amount"], (ONE, 100), (ONE, 200), *LIST[1:]], [["Invoice", "Amount"], (ONE, 100), (ONE, 200), (ONE, 400), *LIST[1:]],
     "INV-1001 is 300.00 in book.xlsx (Sheet) but 700.00"),                              # a line left out,
    ([["Invoice", "Item", "Amount"], (ONE, "a", 1200.5), (ONE, "b", 1200.5), *[(i, "a", a) for i, a in LIST[1:]], (IDS[2], "a", 455.25)], SOURCE,
     "INV-1003 is counted 2 times"),                                                     # one invoice has its total on two lines, another is there twice
    ([HEAD, *LINES[:-2], (IDS[5], "a", 2300), (IDS[5], "b", 2300)], [["Invoice", "Invoice total"], *LIST],
     "INV-1006 is 2,300.00 in book.xlsx (Sheet) but 2,210.00"),                          # a wrong total on each line
])
def test_a_wrong_one_is_still_told(tmp_path, book, source, told):
    off = _off(tmp_path, book, source)
    assert told in " ".join(off) and len(off) == (6 if book[1:] == [*LIST, *LIST] else 1)
