"""Review round 1 of the audit, by kind of slip: each case is a right workbook, in which nothing may be said, and the same one with one slip, which has to be
told at its cell with its repair. LibreOffice 24.2.7. All companies are invented."""
import re

import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
Y, COLS = [2025, 2026, 2027, 2028, 2029], "BCDEF"
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
M12 = "BCDEFGHIJKLM"


@pytest.fixture(autouse=True)
def _no_check_stumbles(monkeypatch):
    """A check that throws is left out of the list without a word, so a slip in the check looks like a workbook without one."""
    from meshpool_harness.core import swallowed as S
    stumbled = []
    monkeypatch.setattr(S, "swallowed", lambda e, where="", *a, **k: stumbled.append((where, repr(e))) if str(where).startswith("sheets.") else None)
    yield
    assert stumbled == []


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
                Summary=[["Position at 31 December 2026"], ["Cash still held", "=Quarters!E7"], ["Average closing cash", "=AVERAGE(Quarters!B7:E7)"],
                         ["Costs in all", "=SUM(Quarters!B3:E3)"], ["Lowest cash", "=MIN(Quarters!B7:E7)"], ["Average cash, last two quarters", "=AVERAGE(Quarters!D7:E7)"]])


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


def plan(n=8):
    """A plan by year with checks, taxes and a rate of return."""
    cs, ys = M12[:n], list(range(2025, 2025 + n))
    return book(Inputs=[["Input", "Value"], ["Growth", .05], ["Cost share of sales", .6], ["Tax rate", .22], ["Paid at the start", 300]],
                Model=[["USD m", *ys], row("Sales", "={p}2*(1+Inputs!$B$2)", 200, cs), row("Costs", "=-{c}2*Inputs!$B$3", cols=cs), row("Profit before tax", "={c}2+{c}3", cols=cs), row("Tax", "=-{c}4*Inputs!$B$4", cols=cs),
                       row("Net profit", "={c}4+{c}5", cols=cs), row("Cash", "={p}7+{c}6", "=B6", cs), row("Equity", "={p}8+{c}6", "=B6", cs), row("Balance check", "=ROUND({c}7-{c}8,2)", cols=cs)],
                Flows=[["USD m", 2024, *ys[:5]], ["Cash flow", "=-Inputs!B5", *[f"=Model!{c}6" for c in "BCDEF"]]],
                Summary=[["Net profit, last year", f"=Model!{cs[-1]}6"], ["Return (IRR)", "=IRR(Flows!B2:G2)"], ["Sales at the end of the year 2032", f"=Model!{cs[-1]}2"]])


def subscribers_year():
    return book(Inputs=[["Input", "Value"], ["New a month", 40], ["Fee", 20], ["Start", 900]], Monthly=[["", *[f"{m} 2026" for m in MONTHS]], row("Subscribers", "={p}2+Inputs!$B$2", "=Inputs!B4", M12), row("Fee", "=Inputs!$B$3", cols=M12),
                row("Revenue", "={c}2*{c}3", cols=M12)], Summary=[["Yearly revenue at year end", "=Monthly!M4*12"], ["Revenue 2026", "=SUM(Monthly!B4:M4)"]])


def merger():
    return book(Deal=[["Input", "Value"], ["Interest on new debt", 40], ["Amortisation", 25], ["Synergies", 30], ["Tax rate", .25], ["Net income of the buyer", 400], [],
                      ["Interest after tax", "=-B2*(1-B5)"], ["Amortisation after tax", "=-B3*(1-B5)"], ["Synergies after tax", "=B4*(1-B5)"], ["Combined net income", "=B6+SUM(B8:B10)"], ["Shares", 100], ["Earnings per share", "=B11/B12"], ["Before the deal", "=B6/B12"], ["Change", "=B13/B14-1"]])


def runs():
    """Quarters typed, with the formula of their year on both sides; and a sum that is no slip."""
    return book(Debt=[["USD m", "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "FY 2026", "Q1 2027", "Q2 2027", "Q3 2027", "Q4 2027", "FY 2027"],
                      ["Drawn", 5, 6, 7, 8, "=SUM(B2:E2)", 9, 6, 5, 4, "=SUM(G2:J2)"], ["Repaid", 2, 2, 3, 3, "=SUM(B3:E3)", 4, 4, 5, 5, "=SUM(G3:J3)"], ["Net", *[f"={c}2-{c}3" for c in "BCDEFGHIJK"]]])


SLIPS = {  # name: (the right file, [the slip], where it is told, the repair, "fault" or "question")
    "an input that nothing reads": (farm, [("Inputs", "A7", "Share of stock lost"), ("Inputs", "B7", .04)], "Inputs!B7", None, "question"),
    "capital expenditure left out": (valuation, [("DCF", c + "8", f"={c}3+{c}6") for c in COLS], "DCF!F8", None, "question"),
    "uses skip the fees": (buyout, [("Uses", "B5", "=B2+B4")], "Uses!B5", None, "fault"),
    "a total and its lines in the year column": (depots, [("Depots", "F8", "=SUM(F2:F5)+F6+F7")], "Depots!F8", None, "fault"),
    "an instalment opens one line too early": (loan_down, [("Loan", "B14", "=F12")], "Loan!B14", "=F13", "fault"),
    "a hidden line in the median": (schools, [("Schools", c, f"={fn}(D2:D7)") for c, fn in (("D8", "MEDIAN"), ("D9", "AVERAGE"), ("D10", "MIN"))], "Schools!D8", None, "question"),
    "churn of 300%": (subscribers, [("Inputs", "B3", 3)], "Inputs!B3", .03, "fault"),
    "price rise of 400%": (subscribers, [("Inputs", "B5", 4)], "Inputs!B5", .04, "fault"),
    "a check typed in one year": (plan, [("Model", "E9", 0)], "Model!E9", "=ROUND(E7-E8,2)", "fault"),
    "a check that lets everything pass": (plan, [("Model", c + "9", f'=IF(ABS({c}7-{c}8)<100000,"OK","ERROR")') for c in M12[:8]], "Model!B9", None, None),
    "a check that reads one cell twice": (plan, [("Model", c + "9", f"=ROUND({c}7-{c}7,2)") for c in M12[:8]], "Model!B9", None, None),
    "three years with the sign turned": (plan, [("Model", c + "5", f"={c}4*Inputs!$B$4") for c in "EFG"], "Model!E5", None, "question"),
    "a factor typed into one year": (plan, [("Model", "E2", "=D2*(1+Inputs!$B$2)*1.02")], "Model!E2", None, "question"),
    "three years typed": (plan, [("Model", c + "3", -130 - k) for k, c in enumerate("EFG")], "Model!E3", None, "question"),
    "no line takes the tax off": (merger, [("Deal", "B8", "=-B2"), ("Deal", "B9", "=-B3"), ("Deal", "B10", "=B4")], "Deal!B5", None, "fault"),
}

# These rest on what a label or a unit says and on nothing else in the file. Review round 2 found right workbooks with the same words for each of them, so
# none is stated as proved any more. The audit may ask, and it may miss them. The rules for the first three found one or two slips in 586 files and are out.
ONLY_A_LABEL_SAYS_SO = {
    "a limit typed in the test": (farm, [("Summary", "B3", '=IF(B2>0.2,"Yes","No")')], "Summary!B3", '=IF(B2>Inputs!$B$6,"Yes","No")', "fault"),
    "one case read twice": (cases, [("Cases", "D7", "=CHOOSE($B$1,D4,D5,D5)")], "Cases!D7", None, "question"),
    "last year's figure typed": (two_years, [("Model", "C3", -60)], "Model!C3", "=-C2*Inputs!$B$3", "question"),
    "rate on another base than its unit names": (farm, [("Plan", c + "6", f"=({c}4+{c}5)*Inputs!$B$4") for c in M12[:6]], "Plan!B6", None, "fault"),
    "a month named, another one taken": (farm, [("Summary", "B4", "=Plan!E2")], "Summary!B4", "=Plan!D2", "fault"),
    "a quarter named, another one added up": (farm, [("Summary", "B5", "=SUM(Plan!B8:D8)")], "Summary!B5", None, "fault"),
    "costs taken off twice": (farm, [("Plan", c + "8", f"={c}2-{c}3+{c}7") for c in M12[:6]], "Plan!B8", "=B2+B3+B7", "question"),
    "one line not in thousands": (ferry, [("Plan", c + "4", f"=Inputs!$B$2*{c}2*Inputs!$B$5") for c in COLS], "Plan!B4", None, "fault"),
    "terminal value not discounted": (valuation, [("DCF", "B15", "=B14")], "DCF!B15", "=B14*F10", "fault"),
    "a share of the enterprise value": (valuation, [("DCF", "B19", "=B16/Inputs!B8")], "DCF!B19", "=B18/Inputs!B8", "fault"),
    "shares typed in thousands": (valuation, [("Inputs", "B8", 40000)], "Inputs!B8", 40.0, "question"),
    "debt of the year before the exit": (buyout, [("Returns", "B3", "=LBO!E5")], "Returns!B3", "=LBO!F5", "fault"),
    "cases in another order": (cases, [("Cases", "D7", "=CHOOSE($B$1,D5,D4,D6)")], "Cases!D7", "=CHOOSE($B$1,D4,D5,D6)", "fault"),
    "rent of two years before": (rent, [("Model", "F2", "=D2")], "Model!F2", "=E2", "fault"),
    "a limit compared the other way round": (covenants, [("Loan", "D6", '=IF(D4>=D5,"Yes","No")')], "Loan!D6", '=IF(D4<=D5,"Yes","No")', "fault"),
    "one line of a summary turned round": (depots, [("Summary", c + "3", f"=-Depots!{c}6") for c in "BCDE"], "Summary!B3", "=Depots!B6", "fault"),
    "an average of three quarters": (clinic, [("Quarters", "F5", "=AVERAGE(B5:D5)")], "Quarters!F5", "=AVERAGE(B5:E5)", "fault"),
    "a balance averaged": (clinic, [("Summary", "B2", "=AVERAGE(Quarters!D7:E7)")], "Summary!B2", "=Quarters!E7", "fault"),
    "last twelve months add the old half year": (twelve, [("Model", "E2", "=C2+D2+B2")], "Model!E2", "=C2+D2-B2", "fault"),
    "income and costs under the name of income": (flows, [("Result", "B1", "=SUM(Flow!C3:F4)")], "Result!B1", "=SUM(Flow!C3:F3)", "fault"),
    "one line after tax without the tax": (merger, [("Deal", "B9", "=-B3")], "Deal!B9", None, None),
    "the year end out of November": (subscribers_year, [("Summary", "B1", "=Monthly!L4*12")], "Summary!B1", "=Monthly!M4*12", "fault"),
}


@pytest.mark.parametrize("make", list(dict.fromkeys(make for make, *_ in [*SLIPS.values(), *ONLY_A_LABEL_SAYS_SO.values()])) + [debts, runs], ids=lambda f: f.__name__)
def test_the_right_file_raises_nothing(make, tmp_path):
    assert A.told(A.check(tmp_path, make())) == []


@pytest.mark.parametrize("name", SLIPS)
def test_the_slip_is_told_at_its_cell(name, tmp_path):
    make, slips, where, fix, level = SLIPS[name]
    found = A.check(tmp_path, A.plant(make(), *slips))
    hits = [f for f in found if f["where"] == where]
    assert hits and level in (None, hits[0].get("level", "fault")), A.told(found)
    if fix is not None:
        got = hits[0].get("fix") or {}
        assert (got.get("formula") or got.get("value")) == fix, got
    if level == "question":                                        # it names the cell and what is unusual, and nothing to write there
        assert not hits[0].get("fix") and "Write " not in hits[0]["message"] and "Put the formula back" not in hits[0]["message"], hits[0]


@pytest.mark.parametrize("name", ONLY_A_LABEL_SAYS_SO)
def test_what_only_a_label_says_is_never_stated_as_proved(name, tmp_path):
    make, slips, where, *_ = ONLY_A_LABEL_SAYS_SO[name]
    assert A.told([f for f in A.check(tmp_path, A.plant(make(), *slips)) if f["where"] == where and f["level"] == "fault"]) == []


# ------------------------------------------------------------------------------------------------ what the audit says around a finding
def _report(tmp_path, wb):
    from engines.sheets import audit
    p = tmp_path / "Model.xlsx"
    wb.save(p)
    got = audit.report(str(p))
    return got, audit.words(got)


def test_a_check_that_fails_is_told_with_its_amount(tmp_path):
    """A check that shows a difference, and not a word such as ERROR, was read as a figure like any other."""
    got, text = _report(tmp_path, A.plant(plan(), ("Model", "B8", "=B6+12")))
    fails = [f for f in got["findings"] if f["where"].startswith("Model!") and f["level"] == "fault"]
    assert fails and "12" in text and "Balance check" in text, text
    assert text.count("shows a difference") == 1 and "Model!C9" in text, text


def test_a_circle_names_the_cell_that_closes_it_with_its_repair(tmp_path):
    got, text = _report(tmp_path, A.plant(plan(), ("Model", "E2", "=D2*(1+Inputs!$B$2)+E6*0.01")))
    found = [f for f in got["findings"] if f["level"] == "fault"]
    assert [f["where"] for f in found] == ["Model!E2"] and found[0]["fix"]["formula"] == "=D2*(1+Inputs!$B$2)", text
    assert "with the repair" in text, text


def test_a_circle_closed_in_the_first_year_gets_no_repair_that_reads_the_name_of_the_line(tmp_path):
    """The formula of 2026 copied back into 2025 reads column A."""
    got, text = _report(tmp_path, A.plant(plan(), ("Model", "B2", "=B6+50")))
    found = [f for f in got["findings"] if f["rule"] == "circular"]
    assert len(found) == 1 and "A2" not in str(found[0].get("fix")), text


def test_a_growth_rate_on_a_checks_tab_is_no_difference_to_be_nought(tmp_path):
    wb = plan()
    ws = wb.create_sheet("Checks")
    ws.append(["Growth in the last year", "=Model!I2/Model!H2-1"])
    got, text = _report(tmp_path, wb)
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text


def test_a_rate_of_return_that_finds_none_says_what_it_needs(tmp_path):
    got, text = _report(tmp_path, A.plant(plan(), ("Flows", "B2", "=Inputs!B5")))
    assert [f for f in got["findings"] if f["where"] in ("Summary!B2", "Flows!B2")] and "money going out" in text, text


def test_the_main_answer_comes_first_and_a_rate_is_shown_as_a_rate(tmp_path):
    wb = A.plant(plan(), ("Model", "E3", "=-E2*Inputs!$B$2"))
    wb["Summary"]["B2"].number_format = "0.0%"
    got, text = _report(tmp_path, wb)
    line = next(x for x in text.splitlines() if "Return" in x and "Summary!B2" in x)
    assert "%" in line and "points" in line, text


def test_the_gate_and_the_audit_say_the_same_of_a_file(tmp_path):
    """Two lists for one file, with other levels and other cells."""
    from engines.sheets import audit
    from meshpool_harness import office_finish as OF
    for k, (make, slips, *_) in enumerate(SLIPS[n] for n in ("a check typed in one year", "three years typed", "a factor typed into one year")):
        p = tmp_path / f"m{k}.xlsx"
        A.plant(make(), *slips).save(p)
        got = OF.check_file(tmp_path, p.name)
        gate = {(i.get("where") or i["cell"], i.get("level", "question" if part == "tell" else "fault")) for part in ("fails", "tell") for i in got.get(part, []) if str(i.get("rule")).startswith("logic:")}
        told = {(f["where"], f["level"]) for f in audit.report(str(p))["findings"]}
        assert told == gate and told, (told, gate)


@pytest.mark.parametrize("formula, want", [('=IF(C9="",1,2)', 1), ("=IF(C9=0,1,2)", 1), ("=IF(ISODD(3),1,2)", 1), ("=IF(ISEVEN(3),1,2)", 2)])
def test_an_empty_cell_and_odd_numbers_are_worked_out_like_in_excel(formula, want, tmp_path):
    from meshpool_harness.xl_eval import Calc
    wb = book(S=[["Line", 1, 2], ["Result", formula, "=B2*2"]])
    assert Calc(wb, wb, fresh=True).cell("S", "B2") == want


# ---- what a cell is called, and what is said once
def weeks():
    import datetime as dt
    cs = "BCDEFGHI"
    return book(Cash=[["Week ending", *[dt.datetime(2026, 1, 4) + dt.timedelta(days=7 * k) for k in range(8)]], row("Opening cash", "={p}6", 140, cs), ["Receipts", 60, 45, 70, 52, 66, 49, 71, 58],
                      ["Suppliers", -30, -35, -28, -41, -33, -30, -38, -29], ["Payroll", 0, 0, 0, -88, 0, 0, 0, -88], row("Closing cash", "=SUM({c}2:{c}5)", cols=cs)])


def covenant():
    return book(Covenants=[["USD m", *Y], ["Net debt", 80, 76, 71, 60, 52], ["EBITDA", 20, 21, 23, 24, 26], row("Net debt / EBITDA", "={c}2/{c}3"), ["Highest allowed", 4.5, 4.25, 4, 3.75, 3.5],
                           row("Within the limit?", '=IF({c}4<={c}5,"Yes","No")')])


def fund():
    cs = "BCDEFG"
    return book(Fund=[["USD m", *range(2024, 2030), "Total"], ["Calls", -20, -30, -25, -10, 0, 0, "=SUM(B2:G2)"], ["Fees", -2, -2, -2, -2, -1, -1, "=SUM(B3:G3)"], ["Costs", -1, -1, -1, -1, -1, -1, "=SUM(B4:G4)"],
                      ["Proceeds", 0, 0, 12, 40, 55, 61, "=SUM(B5:G5)"], [*row("Net flow", "=SUM({c}2:{c}5)", cols=cs), "=SUM(B6:G6)"], ["Return", "=IRR(B6:G6)"]])


def cases():
    return book(Inputs=[["Input", "Value"], ["Case (1 base, 2 upside, 3 downside)", 1], ["Sales 2025 (USD m)", 200], [], ["Sales growth", *Y[1:]], ["Base", .05, .05, .04, .04], ["Upside", .08, .08, .07, .07],
                        ["Downside", .01, .0, .02, .02], ["Live case", *[f"=CHOOSE($B$2,{c}6,{c}7,{c}8)" for c in "BCDE"]], [], ["EBITDA margin"], ["Base", .2, .21, .22, .22], ["Upside", .22, .23, .24, .25],
                        ["Downside", .18, .17, .17, .18], ["Live case", *[f"=CHOOSE($B$2,{c}12,{c}13,{c}14)" for c in "BCDE"]]],
                Model=[["USD m", *Y], ["Sales", "=Inputs!B3", *[f"={p}2*(1+Inputs!{p}9)" for p in "BCDE"]], ["EBITDA", None, *[f"={c}2*Inputs!{p}15" for p, c in zip("BCDE", "CDEF")]], [],
                       ["Sum of EBITDA", "=SUM(C3:F3)"], ["Value at 8x", "=F3*8"]])


@pytest.mark.parametrize("make, slip, words, never", [
    (weeks, ("Cash", "F2", "=D6"), ("'Opening cash' (1 Feb 2026)", "the weeks around it"), ("year",)),
    (covenant, ("Covenants", "D6", '=IF(D4>=D5,"Yes","No")'), ("'Within the limit?' (2027)",), ("'Yes'",)),
    (fund, ("Fund", "H5", "=SUM(B5:H5)"), ("Circular reference, =SUM(B5:H5) reads its own cell", "circular reference"), ("slipped one cell",))], ids=["weeks", "covenant", "fund"])
def test_a_finding_calls_the_cell_and_the_slip_by_their_name(tmp_path, make, slip, words, never):
    from meshpool_harness import office_finish as OF
    got, text = _report(tmp_path, make())
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text
    p = tmp_path / "slip.xlsx"
    A.plant(make(), slip).save(p)
    from engines.sheets import audit
    text = audit.words(audit.report(str(p))).split("\nChecked")[0]
    assert all(w in text for w in words) and not any(w in text for w in never), text
    out = OF.check_file(tmp_path, p.name)
    points = [x["rule"] for x in [*out["fails"], *out["tell"]] if x["scope"] == "content"]      # a limit read the other way round is a question since round 2
    assert len(points) == 1 and points[0].startswith("logic:"), points


def test_a_row_of_a_case_table_and_a_result_below_the_years_have_their_own_names(tmp_path):
    from engines.sheets import audit, shake
    p = tmp_path / "m.xlsx"
    cases().save(p)
    b = shake.examine(str(p)).book
    said = lambda s, r, c: b.called(b.cells[s, r, c])  # noqa: E731
    assert (said("Inputs", 6, 2), said("Inputs", 13, 3), said("Model", 6, 2), said("Model", 3, 4)) == ("'Sales growth, Base' (2026)", "'EBITDA margin, Upside' (2027)", "'Value at 8x'", "'EBITDA' (2027)")
    assert "inputs name no source" in audit.words(audit.report(str(p)))


def test_a_test_that_waits_for_its_figure_can_fail(tmp_path):
    """B3 is empty today. Once it is filled in, the answer depends on it."""
    wb = covenant()
    wb["Covenants"]["A8"], wb["Covenants"]["B8"] = "Cash is above the least, or not filled in yet", '=IF(OR(B9="",B9>=C2),"OK","ERROR")'
    got, text = _report(tmp_path, wb)
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text


@pytest.mark.parametrize("months", ["Jan|Feb|Mar|Apr|Mei|Jun", "Oca|Feb|Mar|Nis|May|Jun"])
def test_a_month_in_another_language_between_two_that_are_known_is_a_month(tmp_path, months):
    def plan_():
        cs = "BCDEFG"
        return book(P=[["EUR", *months.split("|")], ["Tours", 40, 42, 45, 44, 47, 50], row("Sales", "={c}2*31", cols=cs), row("Wages", "={c}2*-9", cols=cs), ["Rent", *[-300] * 6], row("Result", "=SUM({c}3:{c}5)", cols=cs)])
    got, text = _report(tmp_path, plan_())
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text
    got, text = _report(tmp_path, A.plant(plan_(), ("P", "E6", "=SUM(E3:E4)")))
    assert [f["where"] for f in got["findings"] if f["level"] == "fault"] == ["P!E6"], text


def test_a_price_like_the_one_above_is_no_fault(tmp_path):
    prices = [34.6, 41.9, 49.2, 56.5, 20, 27.3, 34.6, 41.9, 49.2, 56.5, 20, 27.3]
    def comps():  # noqa: E306
        return book(Comps=[["Company", "Price (USD)", "Shares (m)", "Market cap"], *[[f"Peer {chr(65 + k)}", v, 100 + 31 * (k % 7), f"=B{k + 2}*C{k + 2}"] for k, v in enumerate(prices)], ["Median", None, None, "=MEDIAN(D2:D13)"]])
    got, text = _report(tmp_path, comps())
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text
    got, text = _report(tmp_path, A.plant(comps(), ("Comps", "B7", "=B6")))
    assert [f["where"] for f in got["findings"] if f["level"] == "fault"] == [], text


@pytest.mark.parametrize("table", [True, False], ids=["table", "plain"])
def test_a_total_on_another_sheet_that_leaves_out_one_line_of_the_list_is_no_fault(tmp_path, table):
    """"Amount without N8" is right, and only its name says so. The question about the total beside it found two slips in 586 files and is out."""
    from openpyxl.worksheet.table import Table
    amount = "=Orders[[#This Row],[Boxes]]*Orders[[#This Row],[Price]]" if table else "=B{r}*C{r}"
    def orders():  # noqa: E306
        wb = book(Orders=[["Order", "Boxes", "Price", "Amount"], *[[f"N{k}", 10 + k, 5 + k % 3, amount.format(r=k + 1)] for k in range(1, 9)]],
                  Sum=[["Item", "Value"], ["Boxes", "=SUM(Orders[Boxes])" if table else "=SUM(Orders!B2:B9)"], ["Amount", "=SUM(Orders!D2:D9)"], ["Price for each box", "=B3/B2"],
                       ["Amount without N8", "=SUM(Orders!D2:D8)"], ["First four orders", "=SUM(Orders!D2:D5)"]])
        if table:
            wb["Orders"].add_table(Table(displayName="Orders", ref="A1:D9"))
        return wb
    got, text = _report(tmp_path, orders())
    assert [f for f in got["findings"] if f["level"] != "style"] == [], text
    got, text = _report(tmp_path, A.plant(orders(), ("Sum", "B3", "=SUM(Orders!D2:D8)")))
    assert [f["where"] for f in got["findings"] if f["level"] == "fault"] == [], text


def test_a_share_worth_less_than_nothing_is_never_called_nothing_wrong(tmp_path):
    from engines.sheets import audit
    got, text = _report(tmp_path, valuation())
    assert text.startswith("Nothing wrong found"), text
    got, text = _report(tmp_path, A.plant(valuation(), ("Inputs", "B7", 9000)))
    assert "Nothing wrong found" not in text and "Value per share" in text.splitlines()[0] and re.search(r"\), -[\d.,]+, is below nought", text.splitlines()[0]), text
    got["outputs"] = [{"cell": "S!B2", "label": "Change in price per share", "value": -1.2}, {"cell": "S!B3", "label": "Net income", "value": -4.0}]
    assert "below nought" not in audit.words(got)
