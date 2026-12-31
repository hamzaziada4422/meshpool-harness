"""Two printed lines that belong to one standard line (31 Dec 2026: "Selling expenses" 900 and "Administrative expenses" 700 reached the Historicals
tab as 900). The print itself is the proof: both stand under the same printed total and it adds up only with both."""
import pytest

import build_desk as D
import report_pages as P
from engines.forge.common import find_soffice
from engines.sheets import scanned as SN


def _balance(*lines):
    """A balance sheet made of these lines and totals that add up."""
    return P.report(pl=None, bs=[(lab, v, v) for lab, v in lines])


def test_selling_and_administrative_expenses_are_one_sum():
    fin = P.report()
    assert (fin.value("sga", 2025), fin.value("sga", 2024)) == (-1600, -1500)
    c = fin.cell("sga", 2025)
    assert "Selling expenses" in c.label and "Administrative expenses" in c.label and c.page == 14
    assert not [u for u in fin.unmapped if u["label"] == "Administrative expenses"]


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_the_sum_is_a_formula_over_both_printed_lines(tmp_path):
    from openpyxl import load_workbook
    p = SN.build_spread(P.report(), tmp_path / "s.xlsx")["path"]
    live, ws = load_workbook(p)["Historicals"], D.worked(p)["Historicals"]
    r = D.find(ws, "Selling, general and administrative expenses", exact=True).row
    assert [ws.cell(r, c).value for c in (2, 3)] == [-1500, -1600]
    assert str(live.cell(r, 3).value).count("Spread") == 2, live.cell(r, 3).value


def test_a_printed_total_takes_the_place_of_its_first_part():
    pl = [("Net sales", 9000, 8800), ("Revenue from contracts", 2500, 2500), ("Total revenue", 11500, 11300), ("Cost of sales", -7200, -6900), ("Gross profit", 4300, 4400)]
    assert P.report(pl=pl, bs=None).value("revenue", 2025) == 11500


def test_the_same_words_under_current_liabilities_are_short_term():
    fin = _balance(("Borrowings", 1600), ("Total non-current liabilities", 1600), ("Borrowings", 400), ("Trade payables", 1600), ("Total current liabilities", 2000), ("Total liabilities", 3600))
    assert (fin.value("long_debt", 2025), fin.value("short_debt", 2025)) == (1600, 400)


def test_a_line_counts_in_every_year_when_one_year_proves_it():
    """A misread digit in one column must not leave 900 beside 1,500."""
    fin = P.report(pl=P.change(P.PL, **{"Operating profit": (2100, 2900)}), bs=None)
    assert (fin.value("sga", 2025), fin.value("sga", 2024)) == (-1600, -1500)


# ---------------------------------------------------------------------------------------- right files, and what the print doesn't prove
def test_a_line_that_no_total_proves_is_not_added_and_is_told_at_the_line(tmp_path):
    """"of which" lines: the total adds up without the second one."""
    pl = [("Net sales", 11500, 11300), ("Cost of sales", -7200, -6900), ("Gross profit", 4300, 4400), ("Selling and administrative expenses", -1600, -1500), ("Operating profit", 2700, 2900),
          ("Selling expenses to related parties", -300, -200)]
    fin = P.report(pl=pl, bs=None)
    assert fin.value("sga", 2025) == -1600
    SN.build_spread(fin, tmp_path / "s.xlsx")
    from openpyxl import load_workbook
    ws = load_workbook(tmp_path / "s.xlsx")["Historicals"]
    r = D.find(ws, "Selling, general and administrative expenses", exact=True).row
    assert "Selling expenses to related parties" in str(ws.cell(r, 4).value), ws.cell(r, 4).value


@pytest.mark.parametrize("key, lines", [("share_capital", [("Share capital", 3000), ("Paid under a share capital increase", 500)]), ("receivables", [("Trade receivables", 1800), ("Notes receivable from staff, trade and other receivables", 90)])])
def test_a_standard_line_that_means_one_thing_keeps_the_first(key, lines):
    fin = _balance(*lines, ("Total assets", sum(v for _, v in lines)))
    assert fin.value(key, 2025) == lines[0][1] and [u["label"] for u in fin.unmapped] == [lines[1][0]]


def test_a_statement_with_one_line_of_each_kind_is_as_before():
    fin = P.report(pl=[(("Selling, general and administrative expenses" if lab == "Selling expenses" else lab), a - 700 * (lab == "Selling expenses"), b - 650 * (lab == "Selling expenses")) for lab, a, b in P.PL if lab != "Administrative expenses"])
    assert fin.value("sga", 2025) == -1600 and fin.cell("sga", 2025).label == "Selling, general and administrative expenses" and not fin.unmapped
