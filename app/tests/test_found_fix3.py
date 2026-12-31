"""PR 6, repairs of the third review (reviews-pr6.md, "Round 3"): the figure check. What the breaker's tests in test_found_break3.py do not
hold. Rules, stand-ins and a scripted checking model only; no network, no model."""
import json
import os
import random
import re
import sys
import time
import zipfile

import pytest

from meshpool_harness.agent import honesty as H, long_tables as LT, turn_trace as TT
from tests.test_found_a1 import BOOK, memo
from tests.test_found_fix1 import RAFFLE
from tests.test_found_fix2 import SAID, _env, _ledger, bash, turn  # noqa: F401

CSV = "item,amount\nStart of year,2318.40\nHall hire,412.75\nMatch fees,1964.10\n"
MISSING = "not in your files"


def told(root, calls, late=None, **k):
    """The files that stand in the folder now are from before the turn; `late` writes those that reach it during the turn."""
    for p in root.rglob("*"):
        os.utime(p, (time.time() - 900,) * 2)
    TT.began(root)
    if late:
        late(root)
    return turn(root, calls, **k)["line"]


# ---------- places on a map ----------------------------------------------------------------------------------------------------------------------
def test_only_the_place_is_left_out_of_a_json_file():
    shape = {"type": "Polygon", "coordinates": [[[1.5, 2.5], [3.5, 4.5]]]}
    text = json.dumps({"geometry": shape, "sales": [7.25, 8.75], "coordinates": [9.5, 9.75], "more": [6.5, 5.5]})
    left = H._without_places(text, False)
    assert all(x in left for x in ("7.25, 8.75", "6.5, 5.5")) and not any(x in left for x in ("1.5", "4.5", "9.75"))
    t = time.process_time()
    H._without_places('{"coordinates": [1.5, 2.5], "sales": [1, 2]},' * 60_000, False)
    assert time.process_time() - t < 3


# ---------- numbers in other languages, and more totals --------------------------------------------------------------------------------------------
@pytest.mark.parametrize("written, read", [
    ("121 480,50 €", "121,480.50 €"), ("121\u202f480,50", "121,480.50"), ("121.480,50", "121,480.50"), ("١٢١٬٤٨٠٫٥٠", "121,480.50"), ("1'234.50", "1,234.50"),
    ("12,34,567.50", "1,234,567.50"), ("1.234.567", "1,234,567"), ("46,5 %", "46.5 %"), ("٢٫٥٪", "2.5%"), ("121,480.50", "121,480.50"), ("in 2026 450 came", "in 2026 450 came"),
    ("12.10.2026", "12.10.2026"), ("580,690,13900", "580,690,13900"), ("1,234 of 5,678", "1,234 of 5,678"), ("1.234", "1.234")])
def test_a_number_is_read_as_its_language_writes_it(written, read):
    assert LT.plain(written, LT.writes_comma(written)) == read


@pytest.mark.parametrize("lines, source", [(["Umsatz 1.234 Stück"], "1234 pieces"), (["Umsatz 1.234 Stück und 46,5 %"], "1.234 Stück, 46,5 %"), (["Ventes de 5,3 millions"], "5300000 euros"),
                                           (["Umsatz 5,3 Mio. €"], "Mio. € | 5,3"), (["Lille sold 1,234 pieces"], "1234 pieces"), (["المبيعات ١٢٫٥ مليون"], "12,500,000")])
def test_the_same_amount_in_another_form_is_found(tmp_path, lines, source):
    (tmp_path / "book.txt").write_text(source, encoding="utf-8")
    assert turn(tmp_path, lines=lines)["line"] == ""


def test_months_in_a_row_shares_and_several_files_are_added_up(tmp_path):
    rows = _ledger(6000)

    def total(f):
        return sum(x[3] for x in rows if f(x))
    lines = [f"January to November: {total(lambda x: x[0] < '2026-12'):,.2f}", f"Lille from April to September: {total(lambda x: x[1] == 'Lille' and '2026-04' <= x[0] < '2026-10'):,.2f}",
             f"The first half came to {total(lambda x: x[0] < '2026-07'):,.2f}", f"Lille made up {total(lambda x: x[1] == 'Lille') / total(bool) * 100:.1f}% of sales",
             f"The year came to {total(bool):,.2f}"]
    for m in range(1, 13):
        (tmp_path / f"{m:02}.csv").write_text("date,branch,paid,amount\n" + "\n".join(",".join(map(str, x)) for x in rows if x[0][5:7] == f"{m:02}"), encoding="utf-8")
    assert turn(tmp_path, lines=lines)["line"] == ""
    assert "47,350.18" in turn(tmp_path, lines=["Online orders added 47,350.18"])["line"]


@pytest.mark.parametrize("rows", [250, 1000, 3500])
def test_a_workbook_of_a_middle_size_is_added_up_too(tmp_path, rows):
    import openpyxl
    wb, data = openpyxl.Workbook(), _ledger(rows)
    for x in [("date", "branch", "paid", "amount"), *data]:
        wb.active.append(x)
    wb.save(tmp_path / "sales.xlsx")
    right = [f"{b} sold {sum(x[3] for x in data if x[1] == b):,.2f}" for b in ("Lille", "Lyon", "Nice")]
    assert turn(tmp_path, lines=right)["line"] == "" and "47,350.18" in turn(tmp_path, lines=["Online orders added 47,350.18"])["line"]


def test_two_tables_of_a_sheet_are_two_and_a_short_row_is_none():
    text = "date | branch | amount | note\n2026-01-05 | Lille | 10.5 | late\n2026-01-06 | Lyon | 20.25\n2026-01-07 | Lille | 30\nbranch | rent\nLille | 100.5\nLyon | 200\nLille | 5"
    first, second = LT._tables(text)
    assert [len(r) for r in first] == [4] * 4 and second[0] == ["branch", "rent"]
    assert LT.found(H._numbers("60.75")[0], LT.totals(text)) and LT.found(H._numbers("305.5")[0], LT.totals(text))


def test_an_average_or_a_share_is_not_found_by_chance():
    sums, r = LT.totals("\n".join(" | ".join(map(str, x)) for x in [("date", "branch", "paid", "amount"), *_ledger(6000)])), random.Random(9)
    for low, high, form in ((1, 90, "{:.1f}%"), (1, 9, "${:.2f} million"), (400, 550, "{:.1f}"), (1000, 900000, "{:,.0f}")):         # 25 and 34 in a hundred before
        assert sum(LT.found(H._numbers(form.format(r.uniform(low, high)))[0], sums) for _ in range(1000)) < 40, form
