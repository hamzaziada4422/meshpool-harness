"""Right workbooks that a reviewer's round 2 showed to be called wrong. Nothing in them may be stated as a fault, and where nothing in the file is
unusual nothing may be asked either. The slip beside a right book shows that its check still works. LibreOffice 24.2.7. All companies are invented."""
import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice
from openpyxl.utils import get_column_letter as L

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
Y5 = [2026, 2027, 2028, 2029, 2030]


def line(label, formula, first=None, n=5, start=2):
    """{c} is its own column, {p} the one before."""
    return [label] + [first if k == 0 and first is not None else formula.format(c=L(start + k), p=L(start + k - 1)) for k in range(n)]


def staff_and_money():
    """The year of a head count is an average, the year of a cost a sum."""
    m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    return book(Plan=[["EUR k", *m, "Half year"], ["Wages", 30, 31, 31, 33, 34, 34, "=SUM(B2:G2)"], ["Rent", 8, 8, 8, 8, 8, 8, "=SUM(B3:G3)"], ["People", 10, 11, 11, 12, 13, 13, "=AVERAGE(B4:G4)"],
                      ["Travel", 2, 3, 2, 1, 2, 3, "=SUM(B5:G5)"], ["Energy", 4, 4, 3, 3, 2, 2, "=SUM(B6:G6)"]])


def covered_years():
    """A running total that answers in words."""
    return book(Payback=[["EUR k", *Y5], ["Money back", 20, 25, 30, 35, 40], ["Spent", 90], ["Covered?", *[f'=IF(SUM($B2:{c}2)>=$B$3,"yes","no")' for c in "BCDEF"]], ["Left to earn", *[f"=MAX(0,$B$3-SUM($B2:{c}2))" for c in "BCDEF"]]])


def shops():
    """Shops that open are no opening balance."""
    return book(Shops=[["", *Y5], ["Openings", 4, 5, 3, 6, 2], ["Closures", 1, 1, 2, 0, 1], ["Shops at the end of the year", 40, *[f"={p}4+{c}2-{c}3" for p, c in zip("BCDE", "CDEF")]], line("Average shops", "=AVERAGE({p}4:{c}4)", "=B4")])


def prior_year_beside():
    """The budget year, and beside it the year before for comparison."""
    return book(Cash=[["EUR k", "FY 2027", "FY 2026"], ["Opening cash", 120, 95], ["Received", 410, 380], ["Paid", -380, -355], ["Closing cash", "=SUM(B2:B4)", "=SUM(C2:C4)"]])


def risk_weights():
    return book(Capital=[["USD m", "Exposure", "Risk weight", "Weighted"], *[[n, e, w, f"=B{k}*C{k}"] for k, (n, e, w) in enumerate([("Governments", 300, 0), ("Banks", 120, .2), ("Homes", 500, .35), ("Firms", 260, 1)], 2)],
                         ["Total", "=SUM(B2:B5)", None, "=SUM(D2:D5)"], ["Capital", 52], ["Capital ratio", "=B7/D6"]])


def total_without_one_line():
    return book(Assets=[["USD m", *Y5], line("Plant", "={p}2*1.02", 80), line("Stock", "={p}3*1.01", 25), line("Receivables", "={p}4*1.03", 30), line("Goodwill", "={p}5", 40), line("Assets excluding goodwill", "=SUM({c}2:{c}4)")])


def visitors():
    """People above money: nobody adds them."""
    m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    return book(Park=[["", *m], ["Visitors", 900, 1000, 1200, 1500, 1700, 2100], line("Tickets", "={c}2*14", n=6), line("Food", "={c}2*3.5", n=6), line("Parking", "={c}2*0.8", n=6), line("Total takings", "=SUM({c}3:{c}5)", n=6)])


def answers_under_a_heading():
    return book(Loan=[["Test", "Now", "Limit", "Met?"], ["Net debt to EBITDA, at most", 2.6, 3.5, '=IF(B2<=C2,"Yes","No")'], ["Interest cover, at least", 5.2, 4, '=IF(B3>=C3,"Yes","No")'], ["Cash, at least", 14, 10, '=IF(B4>=C4,"Yes","No")'],
                      ["Capex, at most", 9, 12, '=IF(B5<=C5,"Yes","No")'], ["Gearing, at most", .4, .6, '=IF(B6<=C6,"Yes","No")']])


def paid_in_advance():
    """A rent paid on 1 January is not what a balance opens with."""
    return book(Lease=[["USD k", *Y5], line("Lease at the start", "={p}5", 400), ["Payment on 1 January", *[-95] * 5], line("Interest", "=({c}2+{c}3)*0.06"), line("Lease at the end", "=SUM({c}2:{c}4)")])


def interest_added_to_the_loan():
    return book(Debt=[["USD m", *Y5], line("Loan at the start", "={p}5", 100), line("Interest added to the loan", "={c}2*0.08"), ["Repaid", *[0] * 5], line("Loan at the end", "=SUM({c}2:{c}4)")])


def debt_service_below_nought():
    return book(Loan=[["USD m", *Y5], ["Cash from trading", 40, 42, 44, 46, 48], ["Interest", -9, -8, -7, -6, -5], ["Repayment", -15] + [-15] * 4, line("Debt service", "={c}3+{c}4"), line("Cover", "=-{c}2/{c}5")])


def quarters_out_of_filings():
    """Filings give the year to date; the first quarter of each year stands as it is."""
    q = [f"Q{k} {y}" for y in (2024, 2025) for k in (1, 2, 3, 4)]
    return book(Filed=[["USD m, year to date", *q], ["Sales", 50, 104, 161, 220, 58, 119, 183, 251], ["Costs", 40, 82, 127, 172, 44, 91, 140, 191]],
                Quarters=[["USD m", *q], *[[n, *[f"=Filed!{L(k)}{r}" if k in (2, 6) else f"=Filed!{L(k)}{r}-Filed!{L(k - 1)}{r}" for k in range(2, 10)]] for n, r in (("Sales", 2), ("Costs", 3))], line("Profit", "={c}2-{c}3", n=8)])


def beside_estimates():
    """A change on a loss is measured on its size."""
    rows = [("Sales", 120, 116), ("Costs", 90, 88), ("Operating profit", 30, 28), ("Net income", -4, -6), ("Tax", 3, 2), ("Interest", 9, 9)]
    return book(Beat=[["USD m", "Reported", "Expected", "Beat"], *[[n, a, e, f"=B{k}/ABS(C{k})-C{k}/ABS(C{k})" if e < 0 else f"=B{k}/C{k}-1"] for k, (n, a, e) in enumerate(rows, 2)]])


def a_title_above_a_table():
    return book(Exit=[["Sale at the end of 2029, on next year's profit"], ["USD m", *Y5], line("Profit", "={p}3*1.05", 20), line("Debt", "={p}4-3", 40), ["Price", "=F3*8"], ["Debt then", "=-E4"], ["For the owners", "=B5+B6"]])


def switch(at=0):
    """Interest on the average balance is a circle, and a switch at 0 opens it."""
    return book(Inputs=[["Input", "Value"], ["Interest on the average balance (1 yes, 0 no)", at], ["Rate", .07], ["Growth", .04]],
                Model=[["USD m", *Y5], line("Cash from trading", "={p}2*(1+Inputs!$B$4)", 30), line("Loan at the start", "={p}6", 150), line("Interest", "=IF(Inputs!$B$2=1,AVERAGE({c}3,{c}6),{c}3)*Inputs!$B$3"), line("Paid back", "={c}2-{c}4"),
                       line("Loan at the end", "={c}3-{c}5")], Summary=[["Loan in 2030", "=Model!F6"]])


SILENT = [staff_and_money, covered_years, shops, prior_year_beside, risk_weights, total_without_one_line, visitors, answers_under_a_heading, paid_in_advance, interest_added_to_the_loan, debt_service_below_nought,
          quarters_out_of_filings, beside_estimates, a_title_above_a_table, switch]


@pytest.mark.parametrize("make", SILENT, ids=lambda f: f.__name__)
def test_nothing_is_said_about_a_right_book(tmp_path, make):
    assert A.told(A.check(tmp_path, make())) == []


@pytest.mark.parametrize("make, slip, where, fix", [
    (staff_and_money, ("Plan", "H5", "=SUM(B5:F5)"), "Plan!H5", "=SUM(B5:G5)"),
    (shops, ("Shops", "E4", "=C4+E2-E3"), "Shops!E4", "=D4+E2-E3"),
    (paid_in_advance, ("Lease", "D2", "=B5"), "Lease!D2", "=C5"),
    (visitors, ("Park", "E6", "=SUM(E3:E4)"), "Park!E6", "=SUM(E3:E5)"),
    (quarters_out_of_filings, ("Quarters", "D2", "=Filed!D2"), "Quarters!D2", None),
    (switch, ("Model", "D5", "=D2-C4"), "Model!D5", "=D2-D4")], ids=lambda v: getattr(v, "__name__", None))
def test_the_check_still_finds_the_slip(tmp_path, make, slip, where, fix):
    hits = [f for f in A.check(tmp_path, A.plant(make(), slip)) if f["where"] == where]
    assert hits
    assert fix is None or A.same_formula((hits[0]["fix"] or {}).get("formula"), fix), hits


def test_a_circle_that_the_switch_closes_is_told(tmp_path):
    assert [f for f in A.check(tmp_path, switch(1)) if f["rule"] == "circular"]
