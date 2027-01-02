"""Review round 2 of the audit: right workbooks that round 1's new rules call wrong, and plain slips that depend on a word in the label. Each case was
found by running it on 6991a02f3 with LibreOffice 24.2.7; main (3ed64b6c) calls only the KPI board and the names with a year wrong. All companies are
invented."""
import datetime as dt

import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice
from openpyxl.utils import get_column_letter as L

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
YEARS, COLS = [2025, 2026, 2027, 2028, 2029], "BCDEF"
MONTHS = [f"{m} {y}" for y, ms in ((2025, "Jul Aug Sep Oct Nov Dec"), (2026, "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec")) for m in ms.split()]


def row(label, formula, first=None, cols=COLS):
    """One line: {c} is its own column, {p} the one before. `first` is typed in the first period."""
    return [label] + [first if i == 0 and first is not None else formula.format(c=c, p=cols[i - 1] if i else "") for i, c in enumerate(cols)]


# ------------------------------------------------------------------------------------------------ right files
def covenants(cover="Interest cover, at least", yes="Yes", no="No"):
    """Two ceilings and a floor: the floor has to be compared the other way round."""
    test = '=IF(B{r}{o}C{r},"' + yes + '","' + no + '")'
    return book(Covenants=[["Covenant", "Actual", "Limit", "Met?"], ["Net debt / EBITDA, at most", 2.9, 3.5, test.format(r=2, o="<=")], ["Gearing, at most", .45, .6, test.format(r=3, o="<=")],
                           [cover, 4.1, 3, test.format(r=4, o=">=")], ["Headroom, leverage", "=C2-B2"], ["Headroom, gearing", "=C3-B3"], ["Headroom, cover", "=B4-C4"]])


def kpis():
    return book(KPIs=[["KPI", "Actual", "Target", "Reached"], ["Sales", 120, 110, '=IF(B2>=C2,"Yes","No")'], ["Margin", .31, .3, '=IF(B3>=C3,"Yes","No")'], ["Churn", .02, .03, '=IF(B4<=C4,"Yes","No")'],
                      ["New clients", 40, 45, '=IF(B5>=C5,"Yes","No")'], ["Gap in sales", "=B2-C2"], ["Gap in margin", "=B3-C3"], ["Gap in clients", "=B5-C5"]])


def cash_flow(back="Add back depreciation"):
    """Depreciation is a cost in the income statement and is added back in the cash flow."""
    pl = [["USD m", *YEARS], row("Revenue", "={p}2*1.05", 100), row("Operating costs", "=-{c}2*0.6"), row("Depreciation", "=-{c}2*0.05"), row("Net profit", "=SUM({c}2:{c}4)"), row("Capital expenditure", "=-{c}2*0.08")]
    return book(Model=pl, Cash=[["USD m", *YEARS], row("Net profit", "=Model!{c}5"), row(back, "=-Model!{c}4"), row("Capital expenditure", "=Model!{c}6"), row("Change in cash", "=SUM({c}2:{c}4)")])


def adjusted():
    m = [["USD m", *YEARS], row("EBITDA as reported", "={p}2*1.05", 30), row("Restructuring costs, in the figure above", "=-{c}2*0.05"), row("Rent of leased shops, not in it", "=-{c}2*0.1"), row("Adjusted EBITDA", "={c}2-{c}3+{c}4")]
    return book(Model=m, Summary=[["Adjusted EBITDA 2029", "=Model!F5"]])


def variance(*incomes):
    n = len(incomes)
    rows = [["USD k. Positive is favourable"], ["", "Actual", "Budget", "Variance"], *[[x, 520 - 40 * k, 500 - 40 * k, f"=B{k + 3}-C{k + 3}"] for k, x in enumerate(incomes)]]
    rows.append(["Total", f"=SUM(B3:B{n + 2})", f"=SUM(C3:C{n + 2})", f"=B{n + 3}-C{n + 3}"])
    return book(Variance=rows, Work=[["Item", "Units", "Price", "Amount"], *[[f"Item {k}", k, 10 + k, f"=B{k}*C{k}"] for k in range(2, 7)]])


def paydays():
    """Paid every Thursday, once on Wednesday because of a holiday."""
    days = [dt.date(2026, 3, 5) + dt.timedelta(7 * k) for k in range(10)]
    days[5] -= dt.timedelta(1)
    return book(Wages=[["Paid on", "Hours", "Rate", "Wages"], *[[d, 100 + k, 12, f"=B{k + 2}*C{k + 2}"] for k, d in enumerate(days)], ["Total", "=SUM(B2:B11)", None, "=SUM(D2:D11)"]])


def cases(energy="=CHOOSE($B$2,E5,D5,C5)", low=40, note=None):
    """The downside case takes the high energy price."""
    i = [["Input", "Used", "Low", "Base", "High", "Note"], ["Case (1 downside, 2 base, 3 upside)", 2], ["Sales growth", "=CHOOSE($B$2,C3,D3,E3)", .01, .04, .08], ["Margin", "=CHOOSE($B$2,C4,D4,E4)", .1, .15, .2],
         ["Energy price", energy, low, 55, 90, note]]
    m = [["USD m", *YEARS], row("Sales", "={p}2*(1+Inputs!$B$3)", 100), row("Profit before energy", "={c}2*Inputs!$B$4"), row("Energy", "=-Inputs!$B$5*0.1"), row("Profit", "={c}3+{c}4")]
    return book(Inputs=i, Model=m, Summary=[["Profit 2029", "=Model!F5"]])


def forward_exit():
    m = [["USD m", *YEARS], row("EBITDA", "={p}2*1.08", 50), row("Net debt at year end", "={p}3-8", 90), row("Cash flow", "={c}2*0.4")]
    return book(Inputs=[["Input", "Value"], ["Exit multiple", 9]], Model=m,
                Returns=[["Sale at the end of 2028"], ["Exit value (multiple of next year's EBITDA)", "=Model!F2*Inputs!B2"], ["Net debt at exit", "=-Model!E3"], ["Equity at exit", "=B2+B3"]])


def shut_year():
    m = [["USD m", 2019, 2020, *range(2021, 2026)], ["Sales", 100, 20, "=B2*Inputs!$B$2", *[f"={c}2*(1+Inputs!$B$3)" for c in "DEFG"]], row("Costs", "=-{c}2*0.7", cols="BCDEFGH"), row("Profit", "={c}2+{c}3", cols="BCDEFGH")]
    return book(Inputs=[["Input", "Value"], ["Sales of 2021 as a share of 2019 (2020 was shut)", .9], ["Growth after that", .05]], Model=m, Summary=[["Profit 2025", "=Model!H4"]])


def empty_actuals():
    """A tracker for a year that hasn't begun."""
    m = [["EUR k", *[f"{x} 2027" for x in "Jan Feb Mar Apr May Jun".split()], "Year to date"], ["Budget sales", *range(10, 16), "=SUM(B2:G2)"], ["Actual sales", *[None] * 6, "=SUM(B3:G3)"],
         ["Difference", *[f"={c}3-{c}2" for c in "BCDEFGH"]], ["Highest month so far", "=MAX(B3:G3)"], ["Lowest month so far", "=MIN(B3:G3)"]]
    return book(Tracker=m)


def months(*summary):
    cs = [L(k + 2) for k in range(len(MONTHS))]
    return book(Model=[["EUR k", *MONTHS], row("Sales", "={p}2*1.02", 100, cs), row("Costs", "=-{c}2*0.6", None, cs), row("Net profit", "={c}2+{c}3", None, cs), row("Opening cash", "={p}6", 50, cs), row("Closing cash", "={c}5+{c}4", None, cs)],
                Summary=[["Financial year from July to June"], *summary])


def value_today():
    """The terminal value is worked out and discounted in one cell."""
    m = [["USD m", *YEARS], row("Free cash flow", "={p}2*1.04", 10), ["Discount factor", *[f"=1/(1+Inputs!$B$2)^{k}" for k in range(1, 6)]], row("Present value", "={c}2*{c}3"),
         ["Terminal value", None, None, None, None, "=F2*(1+Inputs!B3)/(Inputs!B2-Inputs!B3)*F3"], ["Present value of the plan", "=SUM(B4:F4)"], ["Present value of the terminal value", "=F5"], ["Enterprise value", "=B6+B7"]]
    return book(Inputs=[["Input", "Value"], ["Discount rate", .1], ["Growth for ever", .02]], DCF=m)


def peers():
    p = [("Alba", .04, 120), ("Brio", .07, 140), ("Cedar", .12, 180), ("Delta", .09, 150), ("Echo (launched last year)", 2.5, 400)]
    return book(Peers=[["Company", "Growth", "EV", "EBITDA", "EV/EBITDA"], *[[n, g, v, 10, f"=C{k}/D{k}"] for k, (n, g, v) in enumerate(p, 2)], ["Median", "=MEDIAN(B2:B6)", None, None, "=MEDIAN(E2:E6)"], ["Highest", "=MAX(B2:B6)", None, None, "=MAX(E2:E6)"]])


def thousands():
    """Thousands of tonnes times USD are thousands of USD already."""
    m = [["USD k", *YEARS], ["Tonnes (000)", 40, 42, 44, 46, 48], ["Price a tonne, USD", 300, 305, 310, 315, 320], ["Staff", 50, 52, 54, 56, 58], row("Materials", "={c}2*{c}3"), row("Wages", "={c}4*2400/1000"), row("Insurance", "={c}4*300/1000"),
         row("Phones", "={c}4*90/1000"), row("Total costs", "=SUM({c}5:{c}8)")]
    return book(Model=m, Summary=[["Costs 2029, USD k", "=Model!F9"]])


def named(label):
    m = [["USD m", *YEARS], row("Sales", "={p}2*(1+Inputs!$B$2)", 100), row("Costs", "=-{c}2*Inputs!$B$3"), row("Profit", "={c}2+{c}3")]
    return book(Inputs=[["Input", "Value"], ["Growth", .05], ["Cost share", .6]], Model=m, Summary=[[label, "=Model!F4"], ["Profit, all years", "=SUM(Model!B4:F4)"]])


RIGHT = {
    "covenants: two ceilings and a floor": covenants,
    "covenants, ar": lambda: covenants("تغطية الفوائد، حد أدنى", "نعم", "لا"),
    "targets where less is better": kpis,
    "depreciation added back": cash_flow,
    "depreciation added back, fr": lambda: cash_flow("Reprise des amortissements"),
    "costs in reported EBITDA added back": adjusted,
    "a landlord's rent above budget": lambda: variance("Rent", "Service charge income", "Parking fees earned"),
    "a hosting company's sales above budget": lambda: variance("Hosting revenue", "Consulting", "Cost savings"),
    "payday moved for a holiday": paydays,
    "the downside takes the high price": cases,
    "two cases share a figure, and a note says so": lambda: cases("=CHOOSE($B$2,D5,D5,E5)", None, "The downside keeps the base price"),
    "exit on next year's EBITDA": forward_exit,
    "2021 built on 2019, as the input says": shut_year,
    "actuals still to come": empty_actuals,
    "cash at year end, year to June": lambda: months(["Cash at year end", "=Model!M6"], ["Sales of the year", "=SUM(Model!B2:M2)"]),
    "cash at year end, 30 June 2026": lambda: months(["Cash at year end, 30 June 2026", "=Model!M6"]),
    "halves of a year from July": lambda: months(["Net profit, first half", "=SUM(Model!B4:G4)"], ["Net profit, second half", "=SUM(Model!H4:M4)"]),
    "third quarter of a year from July": lambda: months(["Sales, Q2", "=SUM(Model!E2:G2)"], ["Sales, Q3", "=SUM(Model!H2:J2)"]),
    "terminal value discounted where it is worked out": value_today,
    "a peer that grew 250%": peers,
    "tonnes counted in thousands": thousands,
    "profit under the 2026 tax law": lambda: named("Profit under the 2026 tax law, final year"),
    "last year of the 2026 budget, fr": lambda: named("Résultat de la dernière année, budget 2026"),
    # right today: these stay as guards
    "profit in 2025 prices": lambda: named("Profit 2029, in 2025 prices"),
    "a landlord's income by another name": lambda: variance("Lettings", "Parking"),
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_right_workbook_is_not_called_wrong(tmp_path, name):
    """A question may be right to ask in some of them. A fault goes back to be repaired, and here the repair does the damage."""
    assert not A.told([f for f in A.check(tmp_path, RIGHT[name]()) if f["level"] == "fault"])


# ------------------------------------------------------------------------------------------------ slips
def payroll(label, total):
    rows = [["Name", "Hours", "Rate", "Pay"], *[[f"Person {k}", 100 + 7 * k, 10 + k % 5, f"=B{k}*C{k}"] for k in range(2, 14)], [label, None, None, total]]
    return book(Payroll=rows)


@pytest.mark.parametrize("label", ["Total pay", "All", "Wages in June"])
def test_a_total_that_starts_below_its_first_line_is_told_whatever_its_name(tmp_path, label):
    assert A.at(A.check(tmp_path, payroll(label, "=SUM(D3:D13)")), "Payroll", "D14")


def test_a_number_that_differs_in_one_formula_of_a_list_is_no_fault(tmp_path):
    """Twelve marks weighted 0.3, 0.3 and 0.4, and one weighted 0.3, 0.3 and 0.5. The question about it found two slips in 586 files and is out."""
    wb = book(Marks=[["Student", "Test 1", "Test 2", "Project", "Mark"], *[[f"Student {k}", 50 + 3 * k, 60 + 2 * k, 70 + k, f"=B{k}*0.3+C{k}*0.3+D{k}*0.4"] for k in range(2, 14)], ["Average", *[f"=AVERAGE({c}2:{c}13)" for c in "BCDE"]]])
    wb["Marks"]["E6"] = "=B6*0.3+C6*0.3+D6*0.5"
    assert [f["message"] for f in A.at(A.check(tmp_path, wb), "Marks", "E6") if f["level"] == "fault"] == []


def test_a_year_that_takes_a_quarter_of_the_year_before_is_no_fault(tmp_path):
    """Only the year in the name shows it. The question about it found two slips in 586 files and is out."""
    cs, q = "BCDEFGHI", [f"Q{k} {y}" for y in (2025, 2026) for k in (1, 2, 3, 4)]
    wb = book(Model=[["USD m", *q], row("Sales", "={p}2*1.02", 100, cs), row("Costs", "=-{c}2*0.7", None, cs), row("Profit", "={c}2+{c}3", None, cs)], Summary=[["Profit 2026", "=SUM(Model!E4:I4)"]])
    assert [f["message"] for f in A.at(A.check(tmp_path, wb), "Summary", "B1") if f["level"] == "fault"] == []
