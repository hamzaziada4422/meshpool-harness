"""Review round 1 of the audit, by kind of slip: each case is a right workbook, in which nothing may be said, and the same one with one slip, which has to be
told at its cell with its repair. LibreOffice 24.2.7. All companies are invented."""
import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
Y, COLS = [2025, 2026, 2027, 2028, 2029], "BCDEF"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
M12 = "BCDEFGHIJKLM"


def row(label, formula, first=None, cols=COLS):
    """One line of a table: {c} is its own column, {p} the one before. `first` is typed in the first period."""
    return [label] + [first if i == 0 and first is not None else formula.format(c=c, p=cols[i - 1] if i else "") for i, c in enumerate(cols)]


def farm(months=6):
    """A plan by month: a rate that its unit names, a limit, and a summary that names a month and a half year."""
    cs = M12[:months]
    return book(Inputs=[["Input", "Value", "Unit"], ["Feed per animal", 31, "EUR a month"], ["Wages per person", 2100, "EUR a month"], ["Social charges", .2, "% of wages"], ["Training per person", 90, "EUR a month"],
                        ["Least margin wanted", .15, "% of sales"], [], ["Month", *MONTHS[:months]], ["Animals", *[120 + 2 * k for k in range(months)]], ["People", *[3 + k // 2 for k in range(months)]],
                        ["Sales", *[19000 + 700 * k for k in range(months)]]],
                Plan=[["EUR", *MONTHS[:months], "Total"], [*row("Sales", "=Inputs!{c}11", cols=cs), f"=SUM(B2:{cs[-1]}2)"], [*row("Feed", "=-Inputs!{c}9*Inputs!$B$2", cols=cs), f"=SUM(B3:{cs[-1]}3)"],
                      [*row("Wages", "=-Inputs!{c}10*Inputs!$B$3", cols=cs), f"=SUM(B4:{cs[-1]}4)"], [*row("Training", "=-Inputs!{c}10*Inputs!$B$5", cols=cs), f"=SUM(B5:{cs[-1]}5)"],
                      [*row("Social charges", "={c}4*Inputs!$B$4", cols=cs), f"=SUM(B6:{cs[-1]}6)"], [*row("Total people costs", "=SUM({c}4:{c}6)", cols=cs), f"=SUM(B7:{cs[-1]}7)"],
                      [*row("Result", "={c}2+{c}3+{c}7", cols=cs), f"=SUM(B8:{cs[-1]}8)"]],
                Summary=[["Result", "Value"], ["Margin", f"=Plan!{A.L(months + 2)}8/Plan!{A.L(months + 2)}2"], ["Margin is above the least wanted", '=IF(B2>Inputs!B6,"Yes","No")'], ["Sales in March", "=Plan!D2"],
                         ["Result, second quarter", "=SUM(Plan!E8:G8)"]])


def ferry():
    """Euros in the inputs, thousands in the plan."""
    return book(Inputs=[["Input", "Value"], ["Seats a month", 9000], ["Fare", 24], ["Crew per month", 61000], ["Kiosk per seat", 3]],
                Plan=[["EUR thousands", *MONTHS[:5]], ["Seats filled", .41, .44, .52, .6, .7], row("Fares", "=Inputs!$B$2*{c}2*Inputs!$B$3/1000"), row("Kiosk", "=Inputs!$B$2*{c}2*Inputs!$B$5/1000"),
                      row("Total income", "={c}3+{c}4"), row("Crew", "=-Inputs!$B$4/1000"), row("Result", "={c}5+{c}6")])


def valuation():
    return book(Inputs=[["Input", "Value"], ["Growth", .04], ["EBITDA margin", .3], ["Tax rate", .25], ["Discount rate", .09], ["Growth after 2029", .02], ["Net debt, USD m", 120], ["Shares, m", 40]],
                DCF=[["USD m", *Y], row("Sales", "={p}2*(1+Inputs!$B$2)", 400), row("EBITDA", "={c}2*Inputs!$B$3"), row("Depreciation", "=-{c}2*0.05"), row("EBIT", "={c}3+{c}4"), row("Tax", "=-{c}5*Inputs!$B$4"),
                     row("Capex", "=-{c}2*0.06"), row("Free cash flow", "={c}3+{c}6+{c}7"), ["Year count", 1, 2, 3, 4, 5], row("Discount factor", "=1/(1+Inputs!$B$5)^{c}9"), row("Present value", "={c}8*{c}10"), [],
                     ["Sum of present values", "=SUM(B11:F11)"], ["Terminal value", "=F8*(1+Inputs!B6)/(Inputs!B5-Inputs!B6)"], ["Present value of terminal value", "=B14*F10"], ["Enterprise value", "=B13+B15"],
                     ["Net debt", "=-Inputs!B7"], ["Equity value", "=B16+B17"], ["Value per share (USD)", "=B18/Inputs!B8"]])


def buyout():
    return book(Inputs=[["Input", "Value"], ["EBITDA 2025 (USD m)", 40], ["Growth", .06], ["Entry multiple", 8], ["Exit multiple", 8], ["Debt / EBITDA", 4.5], ["Interest rate", .09], ["Fees, % of price", .02]],
                LBO=[["USD m", *Y], row("EBITDA", "={p}2*(1+Inputs!$B$3)", "=Inputs!B2"), ["Interest", None, *[f"=-{p}5*Inputs!$B$7" for p in "BCDE"]], ["Repaid", None, *[f"=-({c}2+{c}3)*0.8" for c in "CDEF"]],
                     row("Debt", "={p}5+{c}4", "=B2*Inputs!B6")],
                Uses=[["USD m", "Amount"], ["Price", "=Inputs!B2*Inputs!B4"], ["Fees", "=B2*Inputs!B8"], ["Cash to the company", 15], ["Total uses", "=SUM(B2:B4)"]],
                Returns=[["USD m", "Amount"], ["Exit value", "=LBO!F2*Inputs!B5"], ["Debt at exit", "=LBO!F5"], ["Equity out", "=B2-B3"], ["Equity in", "=Uses!B5-LBO!B5"], ["Money multiple", "=B4/B5"]])


def cases():
    return book(Cases=[["Case picked", 1], [], ["Growth", 2026, 2027, 2028, 2029], ["Base", .05, .05, .045, .04], ["High", .07, .07, .06, .055], ["Low", .01, -.02, .02, .025], row("Live case", "=CHOOSE($B$1,{c}4,{c}5,{c}6)", cols="BCDE")],
                Model=[["USD m", 2026, 2027, 2028, 2029], row("Sales", "={p}2*(1+Cases!{c}7)", "=100*(1+Cases!B7)", cols="BCDE"), row("Costs", "=-{c}2*0.7", cols="BCDE"), row("Profit", "={c}2+{c}3", cols="BCDE")])


def rent(first=120):
    return book(Inputs=[["Input", "Value"], ["Rent review in 2028", .09]],
                Model=[["USD k", *Y], ["Rent", first, "=B2", "=C2", "=D2*(1+Inputs!$B$2)", "=E2"], row("Service charge", "={c}2*0.1"), row("Income", "={c}2+{c}3")])


def covenants():
    return book(Loan=[["USD m", 2026, 2027, 2028, 2029], ["EBITDA", 80, 86, 91, 97], ["Net debt", 310, 280, 240, 190], row("Net debt / EBITDA", "={c}3/{c}2", cols="BCDE"), ["Maximum allowed", 4.25, 4, 3.5, 3],
                      row("Within the limit?", '=IF({c}4<={c}5,"Yes","No")', cols="BCDE")])


def depots():
    return book(Depots=[["EUR", "Jan", "Feb", "Mar", "Apr", "Year"], *[[f"Depot {k}", *[4200 + 300 * k + 100 * m for m in range(4)], f"=SUM(B{k + 1}:E{k + 1})"] for k in (1, 2, 3)],
                        ["Total income", *[f"=SUM({c}2:{c}4)" for c in "BCDEF"]], ["Power", *[-800, -810, -820, -830], "=SUM(B6:E6)"], ["Staff", *[-2600] * 4, "=SUM(B7:E7)"], ["Result", *[f"=SUM({c}5:{c}7)" for c in "BCDEF"]]],
                Summary=[["EUR", "Jan", "Feb", "Mar", "Apr"], row("Income", "=Depots!{c}5", cols="BCDE"), row("Power", "=Depots!{c}6", cols="BCDE"), row("Staff", "=Depots!{c}7", cols="BCDE"), row("Result", "=SUM({c}2:{c}4)", cols="BCDE")])


def clinic():
    qs = "BCDEF"
    return book(Quarters=[["USD k", "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "FY 2026"], ["Sales", 10, 12, 11, 15, "=SUM(B2:E2)"], ["Costs", -7, -8, -8, -10, "=SUM(B3:E3)"], [*row("Profit", "={c}2+{c}3", cols=qs)],
                          ["Headcount (average)", 20, 21, 23, 24, "=AVERAGE(B5:E5)"], ["Cash, opening", 5, "=B7", "=C7", "=D7", "=B6"], ["Cash, closing", *[f"={c}6+{c}4" for c in qs]]],
                Summary=[["Position at 31 December 2026"], ["Cash still held", "=Quarters!E7"], ["Average closing cash", "=AVERAGE(Quarters!B7:E7)"]])


def twelve():
    return book(Model=[["USD m", "H1 2025", "FY 2025", "H1 2026", "LTM June 2026"], ["Revenue", 48, 100, 55, "=C2+D2-B2"], ["Costs", -30, -62, -33, "=C3+D3-B3"], row("EBITDA", "={c}2+{c}3", cols="BCDE")],
                Summary=[["LTM EBITDA", "=Model!E4"], ["LTM margin", "=Model!E4/Model!E2"]])


def loan_down(n=14):
    """A loan by instalment, numbered and without dates."""
    rows = [[k + 1, f"=F{k + 7}" if k else "=B1", "=$B$4", f"=B{k + 8}*$B$2/12", f"=C{k + 8}-D{k + 8}", f"=B{k + 8}-E{k + 8}"] for k in range(n)]
    return book(Loan=[["Loan amount", 250000], ["Annual rate", .06], ["Months", n], ["Payment", "=-PMT(B2/12,B3,B1)"], [], [], ["No.", "Opening balance", "Payment", "Interest", "Principal", "Closing balance"], *rows])


def schools():
    wb = book(Schools=[["School", "Pupils", "Teachers", "Pupils per teacher"], *[[n, 210 + 31 * k, 18 + 3 * k, f"=B{k + 2}/C{k + 2}"] for k, n in enumerate(("Ashby", "Brook", "Cole", "Dene", "Elm"))],
                       ["Jute", None, None, 2.1], ["Median", None, None, "=MEDIAN(D2:D6)"], ["Average", None, None, "=AVERAGE(D2:D6)"], ["Lowest", None, None, "=MIN(D2:D6)"]],
              Summary=[["Teachers needed", "=400/Schools!D8"]])
    wb["Schools"].row_dimensions[7].hidden = True
    return wb


def flows():
    return book(Flow=[["EUR k", *Y], ["Building", -900, None, None, None, None], ["Income", None, 310, 316, 322, 329], ["Costs", None, -170, -174, -177, -181], row("Free cash flow", "=SUM({c}2:{c}4)")],
                Result=[["Income over the life", "=SUM(Flow!C3:F3)"], ["Income less costs", "=SUM(Flow!C3:F4)"], ["Lowest free cash flow", "=MIN(Flow!B5:F5)"]])


def subscribers():
    return book(Inputs=[["Input", "Value"], ["Customers at the start", 1000], ["Monthly churn", .03], ["New per month", 50], ["Price rise per year", .04], ["Price", 20]],
                Plan=[["Customers", *MONTHS[:5]], row("Opening", "={p}5", "=Inputs!B2"), row("Lost", "=-{c}2*Inputs!$B$3"), row("New", "=Inputs!$B$4"), row("Closing", "=SUM({c}2:{c}4)")],
                Prices=[["USD", 1, 2, 3, 4], ["Price in year", *[f"=Inputs!$B$6*(1+Inputs!$B$5)^({c}1-1)" for c in "BCDE"]]])


def two_years():
    return book(Inputs=[["Input", "Value"], ["Growth", .05], ["Cost share", .6]], Model=[["USD m", 2026, 2027], ["Sales", 100, "=B2*(1+Inputs!B2)"], ["Costs", "=-B2*Inputs!$B$3", "=-C2*Inputs!$B$3"], ["Profit", "=B2+B3", "=C2+C3"]],
                Summary=[["Profit 2027", "=Model!C4"], ["Margin 2027", "=B1/Model!C2"]])


def debts():
    """Amounts in three currencies, converted line by line, and each one's share of the total."""
    rate = '=C{r}*IF(B{r}="EUR",$G$1,IF(B{r}="CHF",$G$2,1))'
    return book(Claims=[["Claim", "Currency", "Amount", "Amount in USD", "Share", "USD for one EUR", 1.08], ["T1", "USD", 120, rate.format(r=2), "=D2/D$7", "USD for one CHF", 1.14],
                        *[[f"T{r - 1}", cur, 100 + 9 * r, rate.format(r=r), f"=D{r}/D$7"] for r, cur in ((3, "EUR"), (4, "CHF"), (5, "USD"), (6, "EUR"))], ["Total", None, None, "=SUM(D2:D6)", "=SUM(E2:E6)"]])


SLIPS = {  # name: (the right file, [the slip], where it is told, the repair, "fault" or "question")
    "rate on another base than its unit names": (farm, [("Plan", c + "6", f"=({c}4+{c}5)*Inputs!$B$4") for c in M12[:6]], "Plan!B6", None, "fault"),
    "a month named, another one taken": (farm, [("Summary", "B4", "=Plan!E2")], "Summary!B4", "=Plan!D2", "fault"),
    "a quarter named, another one added up": (farm, [("Summary", "B5", "=SUM(Plan!B8:D8)")], "Summary!B5", None, "fault"),
    "a limit typed in the test": (farm, [("Summary", "B3", '=IF(B2>0.2,"Yes","No")')], "Summary!B3", '=IF(B2>Inputs!$B$6,"Yes","No")', "fault"),
    "an input that nothing reads": (farm, [("Inputs", "A7", "Share of stock lost"), ("Inputs", "B7", .04)], "Inputs!B7", None, "question"),
    "costs taken off twice": (farm, [("Plan", c + "8", f"={c}2-{c}3+{c}7") for c in M12[:6]], "Plan!B8", "=B2+B3+B7", "question"),
    "one line not in thousands": (ferry, [("Plan", c + "4", f"=Inputs!$B$2*{c}2*Inputs!$B$5") for c in COLS], "Plan!B4", None, "fault"),
    "terminal value not discounted": (valuation, [("DCF", "B15", "=B14")], "DCF!B15", "=B14*F10", "fault"),
    "a share of the enterprise value": (valuation, [("DCF", "B19", "=B16/Inputs!B8")], "DCF!B19", "=B18/Inputs!B8", "fault"),
    "capital expenditure left out": (valuation, [("DCF", c + "8", f"={c}3+{c}6") for c in COLS], "DCF!F8", None, "question"),
    "shares typed in thousands": (valuation, [("Inputs", "B8", 40000)], "Inputs!B8", 40.0, "question"),
    "debt of the year before the exit": (buyout, [("Returns", "B3", "=LBO!E5")], "Returns!B3", "=LBO!F5", "fault"),
    "uses skip the fees": (buyout, [("Uses", "B5", "=B2+B4")], "Uses!B5", None, "fault"),
    "cases in another order": (cases, [("Cases", "D7", "=CHOOSE($B$1,D5,D4,D6)")], "Cases!D7", "=CHOOSE($B$1,D4,D5,D6)", "fault"),
    "one case read twice": (cases, [("Cases", "D7", "=CHOOSE($B$1,D4,D5,D5)")], "Cases!D7", None, "fault"),
    "rent of two years before": (rent, [("Model", "F2", "=D2")], "Model!F2", "=E2", "fault"),
    "a limit compared the other way round": (covenants, [("Loan", "D6", '=IF(D4>=D5,"Yes","No")')], "Loan!D6", '=IF(D4<=D5,"Yes","No")', "fault"),
    "a total and its lines in the year column": (depots, [("Depots", "F8", "=SUM(F2:F5)+F6+F7")], "Depots!F8", None, "fault"),
    "one line of a summary turned round": (depots, [("Summary", c + "3", f"=-Depots!{c}6") for c in "BCDE"], "Summary!B3", "=Depots!B6", "fault"),
    "an average of three quarters": (clinic, [("Quarters", "F5", "=AVERAGE(B5:D5)")], "Quarters!F5", "=AVERAGE(B5:E5)", "fault"),
    "a balance averaged": (clinic, [("Summary", "B2", "=AVERAGE(Quarters!D7:E7)")], "Summary!B2", "=Quarters!E7", "fault"),
    "last twelve months add the old half year": (twelve, [("Model", "E2", "=C2+D2+B2")], "Model!E2", "=C2+D2-B2", "fault"),
    "an instalment opens one line too early": (loan_down, [("Loan", "B14", "=F12")], "Loan!B14", "=F13", "fault"),
    "a hidden line in the median": (schools, [("Schools", c, f"={fn}(D2:D7)") for c, fn in (("D8", "MEDIAN"), ("D9", "AVERAGE"), ("D10", "MIN"))], "Schools!D8", None, "question"),
    "income and costs under the name of income": (flows, [("Result", "B1", "=SUM(Flow!C3:F4)")], "Result!B1", "=SUM(Flow!C3:F3)", "fault"),
    "churn of 300%": (subscribers, [("Inputs", "B3", 3)], "Inputs!B3", .03, "fault"),
    "price rise of 400%": (subscribers, [("Inputs", "B5", 4)], "Inputs!B5", .04, "fault"),
    "last year's figure typed": (two_years, [("Model", "C3", -60)], "Model!C3", "=-C2*Inputs!$B$3", "question"),
}


@pytest.mark.parametrize("make", list(dict.fromkeys(make for make, *_ in SLIPS.values())) + [debts], ids=lambda f: f.__name__)
def test_the_right_file_raises_nothing(make, tmp_path):
    assert A.told(A.check(tmp_path, make())) == []


@pytest.mark.parametrize("name", SLIPS)
def test_the_slip_is_told_at_its_cell(name, tmp_path):
    make, slips, where, fix, level = SLIPS[name]
    found = A.check(tmp_path, A.plant(make(), *slips))
    hits = [f for f in found if f["where"] == where]
    assert hits and hits[0].get("level", "fault") == level, A.told(found)
    if fix is not None:
        got = hits[0].get("fix") or {}
        assert (got.get("formula") or got.get("value")) == fix, got
