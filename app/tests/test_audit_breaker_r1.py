"""Review round 1 of the audit: right workbooks it calls wrong, and slips it stays silent on. Each case was found by running it on d4a2d12c4 with
LibreOffice 24.2.7. All companies are invented."""
import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
YEARS, COLS = [2025, 2026, 2027, 2028, 2029], "BCDEF"


def row(label, formula, first=None):
    """One line of five years: {c} is its own column, {p} the one before. `first` is typed in the first year."""
    return [label] + [first if i == 0 and first is not None else formula.format(c=c, p=COLS[i - 1] if i else "") for i, c in enumerate(COLS)]


# ------------------------------------------------------------------------------------------------ right files
def cash(label, cell="=Model!D5"):
    """The cash a year opens with is what the year before closed with."""
    m = [["USD m", *YEARS], row("Opening cash", "={p}5", 10), row("Cash in", "=Inputs!$B$2"), row("Cash out", "=-Inputs!$B$3"), row("Closing cash", "=SUM({c}2:{c}4)")]
    return book(Inputs=[["Input", "Value"], ["Receipts a year", 20], ["Payments a year", 15]], Model=m, Summary=[[label, cell]])


def sales(label, cell):
    m = [["USD m", *YEARS], row("Sales", "={p}2*(1+Inputs!$B$2)", 100), row("Running total", "={p}3+{c}2", "=B2"), row("Costs", "=-{c}2*0.6"), row("Profit", "={c}2+{c}4")]
    return book(Inputs=[["Input", "Value"], ["Growth", .06]], Model=m, Summary=[[label, cell]])


def loan_paid_off(repaid="Repayment"):
    """The last instalment is what is left."""
    m = [["USD m", *YEARS], row("Opening balance", "={p}4", 100), row(repaid, "=-Inputs!$B$2"), row("Closing balance", "={c}2+{c}3"), row("Interest", "=-{c}2*Inputs!$B$3")]
    m[2][5] = "=-F2"
    return book(Inputs=[["Input", "Value"], ["Yearly repayment", 10], ["Interest rate", .08]], Model=m, Summary=[["Loan left at the end of 2029", "=Model!F4"]])


def rent_review():
    m = [["USD k", *YEARS], row("Rent", "={p}2", 120), row("Service charge", "={c}2*0.1"), row("Income", "={c}2+{c}3")]
    m[1][4] = "=D2*(1+Inputs!$B$2)"
    return book(Inputs=[["Input", "Value"], ["Rent review in 2028", .09]], Model=m, Summary=[["Income 2029", "=Model!F4"]])


def refund_named():
    m = [["USD m", *YEARS], row("Profit before tax", "={p}2*1.05", 20), row("Tax (2027: refund of an old claim)", "=-{c}2*0.25"), row("Net profit", "={c}2+{c}3")]
    m[2][3] = "=D2*0.05"
    return book(Model=m, Summary=[["Net profit 2029", "=Model!F4"]])


def losses_first(start=-15, step=6):
    """A young company: EBITDA below nought in most years, every sign right."""
    m = [["USD m", *YEARS], row("EBITDA", f"={{p}}2+{step}", start), ["D&A", *[-3] * 5], row("EBIT", "={c}2+{c}3")]
    return book(Model=m, Summary=[["EBIT 2029", "=Model!F4"]])


def opening_interest(opening, closing):
    m = [["USD m", *YEARS], row(opening, "={p}4", 100), ["Drawn", *[10] * 5], row(closing, "={c}2+{c}3"), row("Interest on the opening balance", "={c}2*Inputs!$B$2")]
    return book(Inputs=[["Input", "Value"], ["Interest rate", .08]], Model=m, Summary=[["Interest, all years", "=SUM(Model!B5:F5)"]])


def users_tenfold():
    m = [["EGP m", *YEARS], row("Users (000)", "={p}2*(1+Inputs!{c}2)", 2), row("Sales", "={c}2*0.4")]
    return book(Inputs=[["Input", *YEARS], ["User growth", None, 12, 5, 2, .8]], Model=m, Summary=[["Sales 2029", "=Model!F3"]])


RIGHT = {
    "cash at the start of 2028": lambda: cash("Cash at the start of 2028"),
    "cash on 1 January 2028": lambda: cash("Cash on 1 January 2028"),
    "cash before 2028 starts": lambda: cash("Cash before 2028 starts"),
    "cash at the start of 2028, fr": lambda: cash("Trésorerie au début de 2028"),
    "cash at the start of 2028, ar": lambda: cash("النقد في بداية 2028"),
    "sales since 2025": lambda: sales("Sales since 2025", "=Model!F3"),
    "sales since 2025, fr": lambda: sales("Ventes cumulées depuis 2025", "=Model!F3"),
    "plan approved in 2025": lambda: sales("Profit, plan approved in 2025", "=Model!F5"),
    "last instalment": loan_paid_off,
    "last instalment, fr": lambda: loan_paid_off("Remboursement"),
    "rent review in a year the input names": rent_review,
    "refund named in the label": refund_named,
    "losses in three years of five": losses_first,
    "losses in every year": lambda: losses_first(-30, 3),
    "loan at the start": lambda: opening_interest("Loan at the start", "Loan at the end"),
    "balance on 1 January": lambda: opening_interest("Balance on 1 January", "Balance on 31 December"),
    "users that grow twelvefold": users_tenfold,
    # right today: these stay as guards
    "cash at the beginning of 2028": lambda: cash("Cash at the beginning of 2028"),
    "opening cash 2027": lambda: cash("Opening cash 2027", "=Model!C5"),
    "losses in two years of five": lambda: losses_first(-15, 9),
    "opening loan": lambda: opening_interest("Opening loan", "Closing loan"),
}


@pytest.mark.parametrize("name", RIGHT)
def test_a_right_workbook_raises_no_fault_and_no_false_statement(tmp_path, name):
    assert not A.told(A.check(tmp_path, RIGHT[name]()))


# ------------------------------------------------------------------------------------------------ slips
def plan(cost="Cost of sales, % of sales", rate=.6):
    m = [["USD m", *YEARS], row("Sales", "={p}2*(1+Inputs!$B$2)", 100), row("Costs", "=-{c}2*Inputs!$B$3"), row("Overheads", "={p}4*1.03", -9), row("Profit before tax", "=SUM({c}2:{c}4)"),
         row("Tax", "=-{c}5*Inputs!$B$4"), row("Net profit", "={c}5+{c}6")]
    return book(Inputs=[["Input", "Value"], ["Growth", .05], [cost, rate], ["Tax rate", .22]], Model=m, Summary=[["Net profit 2029", "=Model!F7"]])


TWICE = {"sign turned": {"D6": "=D5*Inputs!$B$4", "E6": "=E5*Inputs!$B$4"}, "typed over": {"D3": -66, "E3": -69}, "growth from two years back": {"D2": "=B2*(1+Inputs!$B$2)", "E2": "=C2*(1+Inputs!$B$2)"}}


@pytest.mark.parametrize("slip", TWICE)
def test_the_same_slip_in_two_neighbouring_years_is_told(tmp_path, slip):
    wb = plan()
    for at, v in TWICE[slip].items():
        wb["Model"][at] = v
    assert A.at(A.check(tmp_path, wb), "Model", *TWICE[slip])


def test_a_share_typed_as_a_whole_number_is_told_where_its_name_says_percent(tmp_path):
    assert A.at(A.check(tmp_path, plan("Cost of sales, % of sales", 55)), "Inputs", "B3")


@pytest.mark.parametrize("name", ["Cost of sales, share of sales", "Cost ratio", "Payout ratio", "Part des coûts", "نسبة التكلفة"])
def test_a_figure_above_one_is_not_taken_for_a_share_by_what_it_takes_off(tmp_path, name):
    """More goes out than comes in with a cost of 12 a unit and with debt of 4 times EBITDA too: 12 right workbooks were asked about it on 31 December 2026. So 55 for 55% is missed here."""
    assert A.told(A.at(A.check(tmp_path, plan(name, 55)), "Inputs", "B3")) == []


@pytest.mark.parametrize("total", ["=SUM(B2:B6)", "=SUM(B3:B7)", "=B2+B3+B4+B6+B7"])
def test_a_total_in_a_list_without_years_that_skips_a_line_is_told(tmp_path, total):
    names = ["Price", "Refinanced debt", "Fees", "Stamp duty", "Cash left in", "Advisers"]          # 15 formulas: under 6 nothing is tested, and that is said
    wb = book(Inputs=[["Input", "Value"], *[[x, 10 + 3 * k] for k, x in enumerate(names)], [None], ["Scale", 1.5]],
              Costs=[["Uses", "USD m"], *[[x, f"=Inputs!B{k}*Inputs!$B$9"] for k, x in enumerate(names, 2)], ["Total", total]],
              Summary=[["Total uses", "=Costs!B8"], ["Uses a share", "=Costs!B8/100"], *[[f"{x}, share of the total", f"=Costs!B{k}/Costs!$B$8"] for k, x in enumerate(names, 2)]])
    assert A.at(A.check(tmp_path, wb), "Costs", "B8")
