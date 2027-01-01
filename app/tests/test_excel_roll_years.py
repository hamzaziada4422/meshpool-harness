"""Which year a new period goes into when the sheet has totals of years: closed ones in front of the months, years that end in March or June, totals that stand
before what they add up. Where that year has no column yet the roll is refused with the reason. Figures by the app's small calculator."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.utils import get_column_letter as L
from tests.test_excel_edit_breaker_r1 import ROLL, _here, book, edit  # noqa: F401 (the fixture shuts LibreOffice off)

JAN = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def sheet(heads):
    """The headings and a row of sales: 1, 2, 4, 8 ... for the periods, and the formula or figure given with a total."""
    row, n = ["Sales"], 0
    for h in heads:
        row.append(h[1] if isinstance(h, tuple) else 2 ** n)
        n += not isinstance(h, tuple)
    return [["", *(h[0] if isinstance(h, tuple) else h for h in heads)], row]


def roll(heads, results=(), n=1, rows=()):
    """(reply, refused, headings afterwards, {cell: formula}, {cell: result})"""
    book(M=[*sheet(heads), *rows], S=[["Note"]] if not results else [list(r) for r in results])
    msg, bad, f, v = edit({**ROLL, "periods": n})
    return msg, bad, [c.value for c in openpyxl.load_workbook("b.xlsx")["M"][1][1:]], f, v


# ------------------------------------------------------------------------------------------------ the new month goes into its year
@pytest.mark.parametrize("heads, new", [
    ([("FY25", 500), "Jan-26", "Feb-26", "Mar-26", ("FY26", "=SUM(C2:E2)")], "Apr-26"),
    ([("FY24", 400), ("FY25", 500), "Jan-26", "Feb-26", "Mar-26", ("FY26", "=SUM(D2:F2)")], "Apr-26"),
    ([("FY25", 500), "Q1 26", "Q2 26", ("FY26", "=SUM(C2:D2)")], "Q3 26"),
    ([(2025, 500), "Jan-26", "Feb-26", "Mar-26", (2026, "=SUM(C2:E2)")], "Apr-26"),
    ([("FY25", 500), "Jan-26", ("FY26", "=SUM(C2:C2)")], "Feb-26"),
    (["Q1 25", "Q2 25", "Q3 25", "Q4 25", ("FY25", "=SUM(B2:E2)"), "Q1 26", "Q2 26", ("FY26", "=SUM(G2:H2)")], "Q3 26"),
    ([("FY26", 500), "Apr-26", "May-26", "Jun-26", ("FY27", "=SUM(C2:E2)")], "Jul-26"),                                 # a year to March
    ([("2026", 500), "Oktober 2026", "November 2026", ("2027", "=SUM(C2:D2)")], "Dezember 2026"),                       # and to September
    ([("FY24", 400), ("FY25", 500), "Jul-25", "Aug-25", "Sep-25", ("FY26", "=SUM(D2:F2)")], "Oct-25"),                  # and to June
    ([*[f"{m}-24" for m in JAN[6:]], *[f"{m}-25" for m in JAN[:6]], ("FY25", "=SUM(B2:M2)"), "Jul-25", "Aug-25", ("FY26", "=SUM(O2:P2)")], "Sep-25"),
    ([("FY25", 500), *[f"{m}-25" for m in JAN[3:]], *[f"{m}-26" for m in JAN[:3]], ("FY26", "=SUM(C2:N2)"), "Apr-26", ("FY27", "=SUM(P2:P2)")], "May-26"),
    ([("2025", 500), "يناير 2026", "فبراير 2026", "مارس 2026", ("2026", "=SUM(C2:E2)")], "أبريل 2026"),
    ([("السنة المالية 2026", 500), "يوليو 2026", "أغسطس 2026", ("السنة المالية 2027", "=SUM(C2:D2)")], "سبتمبر 2026"),
    ([("GJ 2025", 500), "Jan 2026", "Feb 2026", "März 2026", ("GJ 2026", "=SUM(C2:E2)")], "April 2026"),
    ([("FY25", 500), "Jan-26", "Feb-26", ("Q1 26", "=SUM(C2:D2)"), ("FY26", "=SUM(C2:D2)")], "Mar-26"),
])
def test_a_closed_year_in_front_leaves_the_new_period_in_its_own(heads, new):
    msg, bad, now, f, v = roll(heads)
    k = now.index(heads[-1][0])
    assert not bad and now[-1] == heads[-1][0] and new in now[:k], f"{now}: {msg}"
    own = [x for h, x in zip(heads, sheet(heads)[1][1:]) if not isinstance(h, tuple)]
    first = next(i for i, h in reversed(list(enumerate(heads[:-1]))) if isinstance(h, tuple) and h[0] != "Q1 26") if "Q1 26" != heads[0] else 4
    inside = [x for h, x in zip(heads[first + 1:], sheet(heads)[1][first + 2:]) if not isinstance(h, tuple)]
    assert v["M", f"{L(k + 2)}2"] == sum(inside) + own[-1], f"{f['M', L(k + 2) + '2']}: {msg}"


def test_years_go_on_after_the_one_that_was_running():
    """Twelve months on from June 2026: the year to March closes, and April 2027 stands behind it."""
    _, _, now, f, v = roll([("FY26", 500), "Apr-26", "May-26", "Jun-26", ("FY27", "=SUM(C2:E2)")], n=12)
    assert now[-5:] == ["Mar-27", "FY27", "Apr-27", "May-27", "Jun-27"] and v["M", "O2"] == 7 + 9 * 4, f"{now}"


@pytest.mark.parametrize("total", ["GJ 2026", "Total 2026", "Summe 2026", "إجمالي 2026"])
def test_a_total_with_words_before_its_year_closes_with_it(total):
    _, bad, now, _, v = roll(["Oct 2026", "Nov 2026", (total, "=SUM(B2:C2)")], n=2)
    assert not bad and now[2:] == ["Dec 2026", total, "Jan 2027"] and v["M", "E2"] == 5, now


# ------------------------------------------------------------------------------------------------ totals in front of their periods
@pytest.mark.parametrize("heads, at, want", [
    ([("FY26", "=SUM(C2:D2)"), "Q1 26", "Q2 26"], "B2", 5), ([("FY25", 500), ("FY26", "=SUM(D2:E2)"), "Jan-26", "Feb-26"], "C2", 5),
    ([("FY26", "=SUM(C2:F2)"), "Q1 26", "Q2 26", "Q3 26", "Q4 26", ("FY27", "=SUM(H2:I2)"), "Q1 27", "Q2 27"], "G2", 80),
    ([("FY26", 500), ("FY27", "=SUM(D2:E2)"), "Jul-26", "Aug-26"], "C2", 5), ([("FY25", 500), ("FY26", 900), "Jan-26", "Feb-26"], "C2", 900),
])
def test_a_total_in_front_takes_the_new_period(heads, at, want):
    msg, bad, now, f, v = roll(heads)
    assert not bad and len(now) == len(heads) + 1 and v["M", at] == want, f"{now}, {f['M', at]}: {msg}"


def test_a_year_without_its_total_in_front_is_refused():
    for n, heads in ((1, [("FY26", "=SUM(C2:F2)"), "Q1 26", "Q2 26", "Q3 26", "Q4 26"]), (3, [("FY26", "=SUM(C2:D2)"), "Q1 26", "Q2 26"])):
        msg, bad, now, _, _ = roll(heads, n=n)
        assert bad and "insert_columns" in msg and len(now) == len(heads), msg
