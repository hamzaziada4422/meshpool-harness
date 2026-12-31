"""Right workbooks that the last check of round 2 and the blind comparison of 31 December 2026 showed to be called wrong, by kind. None of them may be told
as a fault, and a question brings no repair and no figure. Beside them the slips that have to stay faults. LibreOffice 24.2.7. All companies are invented."""
from datetime import datetime

import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice
from openpyxl.utils import get_column_letter as L

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
Y5 = [2025, 2026, 2027, 2028, 2029]
MONTHS = [datetime(2026, k, 1) for k in range(1, 13)]


def row(label, formula, first=None, n=5, start=2, step=None):
    """{c} is its own column, {p} the one before; step: {place: the formula there}."""
    at = {**(step or {}), **({0: first} if first is not None else {})}
    return [label] + [str(at.get(k, formula)).format(c=L(start + k), p=L(start + k - 1)) if isinstance(at.get(k, formula), str) else at[k] for k in range(n)]


# ------------------------------------------------------------------------------------------------ a figure above 1 that multiplies a quantity
def buyout(one, two):
    return book(Inputs=[["Input", "Value", "Source"], ["EBITDA, USD m", 50, "Accounts FY25"], ["Entry multiple", 9, "Offer letter"], [one, 4, "Term sheet"], [two, 1.5, "Term sheet"], ["Fees, USD m", 6, "Adviser's quote"]],
                Deal=[["Sources and uses", "USD m"], ["Senior debt", "=Inputs!B2*Inputs!B4"], ["Mezzanine", "=Inputs!B2*Inputs!B5"], ["Equity", "=Inputs!B2*Inputs!B3+Inputs!B6-B2-B3"], ["Total sources", "=SUM(B2:B4)"],
                      ["Purchase price", "=Inputs!B2*Inputs!B3"], ["Fees", "=Inputs!B6"], ["Total uses", "=B6+B7"], ["Difference", "=B5-B8"]])


def contribution(cost, price="Price"):
    return book(Inputs=[["Input", "Value", "Source"], ["Units sold, first year", 1000, "Sales plan"], ["Growth", .1, "Sales plan"], [price, 20, "Price list"], [cost, 12, "Supplier contract"], ["Fixed costs", 5000, "Budget"]],
                Model=[["Line", *Y5], row("Units sold", "={p}2*(1+Inputs!$B$3)", "=Inputs!B2"), row("Variable costs", "={c}2*Inputs!$B$5"), row("Contribution", "={c}2*Inputs!$B$4-{c}3"), row("Profit", "={c}4-Inputs!$B$6")])


def agency():
    return book(Inputs=[["Input", "Value", "Source"], ["Hours in January", 800, "Timesheets"], ["Growth a month", .02, "Plan"], ["Charge-out rate", 90, "Price list"], ["Pay rate", 38, "Payroll"]],
                Model=[["Line", "Jan", "Feb", "Mar", "Apr", "May"], row("Hours", "={p}2*(1+Inputs!$B$3)", "=Inputs!B2"), row("Pay", "=-{c}2*Inputs!$B$5"), row("Margin", "={c}2*Inputs!$B$4+{c}3")])


def freight():
    return book(Trade=[["Line", 2026, 2027, 2028], row("Tonnes", "={p}2*1.05", "=1200*1.05", 3), ["Sale price", 95, 97, 99], ["Purchase price", 61, 62, 63], ["Freight", 14, 14, 15], row("Cost of goods", "={c}2*{c}4", n=3),
                       row("Freight cost", "={c}2*{c}5", n=3), row("Margin", "={c}2*{c}3-{c}6-{c}7", n=3)])


def property_bought():
    return book(Inputs=[["Input", "Value", "Source"], ["Net operating income", 4.2, "Rent roll"], ["Purchase multiple of income", 16, "Offer"], ["Loan, times income", 9, "Bank"], ["Costs", 1.1, "Quote"]],
                Deal=[["USD m", "Value"], ["Loan", "=Inputs!B2*Inputs!B4"], ["Equity needed", "=Inputs!B2*Inputs!B3-B2+Inputs!B5"], ["Return", "=(Inputs!B2-B2*0.05)/B3"]])


def users():
    return book(Model=[["Line", "Value"], ["Average users", "=1500*1.2"], ["Income per user", 45], ["Hosting per user", 6], ["Support per user", 9], ["Hosting", "=B2*B4"], ["Support", "=B2*B5"], ["Gross profit", "=B2*B3-B6-B7"], ["Gross margin", "=B8/(B2*B3)"]])


def term_loan():
    """The buyout with a term loan of so many times EBITDA."""
    return buyout("Term loan x EBITDA", "Mezzanine x EBITDA")


def buyout_turns():
    return buyout("Senior debt, turns of EBITDA", "Mezzanine, turns of EBITDA")


def buyout_leverage():
    return buyout("Senior leverage", "Mezzanine leverage")


def buyout_debt_to_ebitda():
    return buyout("Senior debt / EBITDA", "Mezzanine debt / EBITDA")


def buyout_multiple():
    return buyout("Senior debt multiple", "Mezzanine multiple")


def variable_cost():
    return contribution("Variable cost per unit")


def material():
    return contribution("Material and labour")


def food():
    return contribution("Food cost per meal", "Price per meal")


# ------------------------------------------------------------------------------------------------ a blank means none
def timesheet():
    return book(Week=[["Day", "Hours", "Rate, USD", "Pay, USD"], *[[d, h, 32, f"=B{k}*C{k}"] for k, (d, h) in enumerate([("Mon", 8), ("Tue", 7.5), ("Wed", None), ("Thu", 8), ("Fri", None)], 2)], ["Total", "=SUM(B2:B6)", None, "=SUM(D2:D6)"]])


def contractors():
    return book(Costs=[["Line", "Q1", "Q2", "Q3", "Q4"], ["Contractor days", 20, 15, None, 18], ["Day rate, USD", 600, 600, 600, 600], row("Contractors, USD", "={c}2*{c}3", n=4), ["Office, USD", 4000, 4000, 4100, 4100], row("Total, USD", "={c}4+{c}5", n=4)])


def discounts():
    return book(Deals=[["Deal", "Value, USD", "Commission", "Discount", "Discount, USD", "Commission, USD"], *[[n, v, .05, d, f"=B{k}*D{k}", f"=(B{k}-E{k})*C{k}"] for k, (n, v, d) in enumerate([("Alder", 42000, .1), ("Birch", 18500, None), ("Cedar", 27000, .05), ("Elm", 9000, None)], 2)],
                       ["Total", "=SUM(B2:B5)", None, None, "=SUM(E2:E5)", "=SUM(F2:F5)"]])


def ledger():
    return book(Stock=[["Item", "In, units", "Price, GBP", "Out, units", "Balance, units", "Bought for, GBP"], ["Mar", 500, 4.1, None, "=B2", "=B2*C2"], ["Apr", None, 4.1, 220, "=E2+B3-D3", "=B3*C3"], ["May", 300, 4.3, None, "=E3+B4-D4", "=B4*C4"], ["Jun", None, 4.3, 410, "=E4+B5-D5", "=B5*C5"]])


def hours_on_another_sheet():
    """The last person of the list has no hours in the last month, and nobody stands below."""
    names = [("Ann", 30), ("Ben", 28), ("Cara", 25)]
    return book(Hours=[["Person", "Jan", "Feb", "Mar"], ["Ann", 160, 150, 155], ["Ben", 120, 130, None], ["Cara", 80, None, None]],
                Pay=[["Person", "Rate", "Jan", "Feb", "Mar"], *[[n, r, *[f"=$B{k}*Hours!{c}{k}" for c in "BCD"]] for k, (n, r) in enumerate(names, 2)], ["Total", None, *[f"=SUM({c}2:{c}4)" for c in "CDE"]]])


# ------------------------------------------------------------------------------------------------ columns of different things before the years
def roll(heads, rows):
    k = len(heads) + 2
    return book(Roll=[["Tenant", *heads, 2026, 2027, 2028], *[[*r, f"=B{i}*C{i}", f"={L(k)}{i}*1.03", f"={L(k + 1)}{i}*1.03"] for i, r in enumerate(rows, 2)], ["Total", *[None] * len(heads), *[f"=SUM({L(k + j)}2:{L(k + j)}{len(rows) + 1})" for j in range(3)]]])


def parking():
    return roll(["Area, m2", "Rent per m2, SAR", "Parking spaces", "Let since"], [["Pharmacy", 180, 1450, 2, 2025], ["Cafe", 120, 1800, 4, 2026], ["Books", 260, 980, 3, 2024], ["Gym", 900, 620, 12, 2026]])


def floors():
    return roll(["Area, m2", "Rent per m2, EUR", "Floor", "Service charge, EUR"], [["Pharmacy", 180, 450, 1, 540], ["Cafe", 120, 480, 1, 360], ["Law firm", 260, 390, 4, 420], ["Dentist", 150, 420, 4, 450]])


# ------------------------------------------------------------------------------------------------ steps that somebody explains, and cohorts
def noted_price():
    return book(Sales=[["USD", *MONTHS, "Note"], [*row("Price", "={p}2", 20, 12, step={6: "={p}2*1.05"}), "5% rise from July, agreed with customers"], ["Units", *range(500, 620, 10)], row("Sales", "={c}2*{c}3", n=12)])


def noted_month():
    """The words of the note are none that a list of ours holds."""
    return book(Pay=[["USD", *MONTHS, "Remark"], [*row("Pay", "={c}3*20", n=12, step={11: "={c}3*20*2"}), "Thirteenth month paid in December"], ["Hours", *range(300, 312)], row("Social cost", "={c}2*0.2", n=12)])


def price_carried_on():
    return book(Sales=[["USD", *MONTHS], row("Price", "={p}2", 20, 12, step={6: "={p}2*1.05"}), ["Units", *range(500, 620, 10)], row("Sales", "={c}2*{c}3", n=12)])


def cohorts(last):
    made = [[f"2026-{k:02}", *[round((400 + 25 * k) * .8 ** j) if j < 7 - k else None for j in range(6)]] for k in range(1, 7)]
    return book(Cohorts=[["Cohort", *[f"Month {j}" for j in range(6)]], *made, ["Kept", *[last[0].format(c=L(2 + j), end=7 - j) for j in range(5)], last[1]]])


def cohort_average():
    return cohorts(("=AVERAGE({c}2:{c}{end})", "=G2"))


def cohort_share():
    return cohorts(("=SUM({c}2:{c}{end})/SUM($B$2:$B${end})", "=G2/$B$2"))


# ------------------------------------------------------------------------------------------------ page numbers, notes, converted amounts, counts, names with a year
def balance(numbers=False):
    return book(Balance=[["EUR k", "Note", 2026, 2025], ["Land and buildings", 4, 5200, 5100], ["Machines", 5, 2100, 2300], ["Stock", 7, 900, 850], ["Cash", 8, 640, 410], ["Total assets", 9 if numbers else None, "=SUM(C2:C5)", "=SUM(D2:D5)"],
                         ["Loans", 12, 4100, 4300], ["Trade payables", 13, 1240, 1160], ["Total liabilities", 14 if numbers else None, "=SUM(C7:C8)", "=SUM(D7:D8)"], ["Equity", 15, 3500, 3200], ["Total liabilities and equity", 16 if numbers else None, "=C9+C10", "=D9+D10"]])


def note_numbers():
    return balance()


def note_numbers_on_totals():
    return balance(True)


def page_numbers():
    return book(Contents=[["Contents", "Page"], ["Income statement", 3], ["Total assets", 4], ["Total liabilities", 5], ["Equity", 6], ["Cash flow", 7], ["Total liabilities and equity", 8]],
                Balance=[["EUR k", 2026, 2025], ["Fixed assets", 7300, 7400], ["Cash", 640, 410], ["Total assets", "=B2+B3", "=C2+C3"], ["Total liabilities", 4440, 4610], ["Equity", 3500, 3200], ["Total liabilities and equity", "=B5+B6", "=C5+C6"]])


def converted():
    return book(Rates=[["Rate", 2026], ["EUR per USD", .92], ["EUR per GBP", 1.17]], Local=[["Local currency k", "Amount"], ["Rent, USD", 130], ["Staff, GBP", 290]],
                Costs=[["EUR k", "2026"], ["Rent, USD", "=Local!B2*Rates!$B$2"], ["Staff, GBP", "=Local!B3*Rates!$B$3"], ["Licences, EUR", 40], ["Total, EUR", "=SUM(B2:B4)"]])


def accounts_by_currency():
    return book(Book=[["", "USD accounts", "EUR accounts", "GBP accounts", "All"], ["Customers", 120, 80, 40, "=SUM(B2:D2)"], ["New", 12, 9, 3, "=SUM(B3:D3)"], ["Closed", 4, 2, 1, "=SUM(B4:D4)"], ["At the end", "=B2+B3-B4", "=C2+C3-C4", "=D2+D3-D4", "=SUM(B5:D5)"]])


def invoices_by_currency():
    return book(Plan=[["USD k", 2026, 2027, 2028], ["Invoices in EUR", 310, 330, 350], ["Invoices in USD", 900, 950, 990], row("Invoices sent", "={c}2+{c}3", n=3), ["Minutes per invoice", 12, 11, 10], row("Hours", "={c}4*{c}5/60", n=3)])


def bonds():
    return book(Debt=[["USD m", *Y5], ["Bond 2026", 100, "=B2-100", "=C2", "=D2", "=E2"], ["Bond 2028", 200, "=B3", "=C3", "=D3-200", "=E3"], ["Bond 2031", 300, "=B4", "=C4", "=D4", "=E4"], row("Bonds", "=SUM({c}2:{c}4)")],
                Summary=[["USD m", "Now"], ["Bond 2028", "=Debt!B3"], ["Bond 2031", "=Debt!B4"], ["Bonds", "=Debt!B5"]])


def plan(**more):
    return book(Plan=[["USD m", *Y5], row("Sales", "={p}2*1.06", 100), row("Cost", "={p}3*1.03", 60), row("Profit", "={c}2-{c}3")], **more)


def year_against_the_year_before():
    return plan(Bridge=[["USD m", "Prior year", "Change", "This year"], ["Sales 2026", "=Plan!B2", "=D2-B2", "=Plan!C2"], ["Profit 2026", "=Plan!B4", "=D3-B3", "=Plan!C4"]])


def room_of_a_check():
    return book(Bank=[["Item", "USD"], ["Balance at the bank", 83000], ["Payments on the way", -1300], ["Adjusted", "=B2+B3"]], Ledger=[["Item", "USD"], ["Balance in the ledger", 80600], ["Entries to post", 1100], ["Adjusted", "=B2+B3"], ["Difference allowed per invoice", 25]],
                Checks=[["Check", "Difference", "Result"], ["Bank agrees with the ledger", "=Bank!B4-Ledger!B4", '=IF(ABS(B2)<0.01,"ok","look")'], ["Movement in the ledger", "=Ledger!B4-Ledger!B2-Ledger!B3", '=IF(ABS(B3)<0.01,"ok","look")'], ["Difference allowed", "=Ledger!B5"]])


def cases():
    """Low takes the spread off, base leaves it, high adds it."""
    def three(n, low, high):
        return [f"=Inputs!$B${n}*(1{low}Inputs!$B$5)", f"=Inputs!$B${n}", f"=Inputs!$B${n}*(1{high}Inputs!$B$5)"]
    return book(Inputs=[["Input", "Value"], ["Price", 40], ["Volume", 1200], ["Cost each", 22], ["Spread", .1], ["Fixed cost", 9000]],
                Cases=[["USD", "Low", "Base", "High"], ["Price", *three(2, "-", "+")], ["Volume", *three(3, "-", "+")], ["Cost each", *three(4, "+", "-")], row("Sales", "={c}2*{c}3", n=3), row("Cost", "={c}3*{c}4", n=3), row("Profit", "={c}5-{c}6-Inputs!$B$6", n=3)])


SILENT = [term_loan, buyout_turns, buyout_leverage, buyout_debt_to_ebitda, buyout_multiple, variable_cost, material, food, agency, freight, property_bought, users, timesheet, contractors, discounts, ledger, hours_on_another_sheet, parking, floors, noted_price,
          noted_month, price_carried_on, cohort_average, cohort_share, note_numbers, note_numbers_on_totals, page_numbers, converted, accounts_by_currency, invoices_by_currency, bonds, year_against_the_year_before, room_of_a_check, cases]


@pytest.mark.parametrize("make", SILENT, ids=lambda f: f.__name__)
def test_nothing_is_said_about_a_right_book(tmp_path, make):
    assert A.told(A.check(tmp_path, make())) == []


# ------------------------------------------------------------------------------------------------ unusual, and right as often as not
def final_dividend():
    return book(Div=[["USD m", *Y5], ["Net income", 50, 55, 60, 66, 70], ["Payout", *[.4] * 5], row("Dividend", "={c}2*{c}3", step={4: "={c}2*{c}3+25"}), row("Retained", "={c}2-{c}4")]), "Div!F4"


def december_peak():
    return book(Sales=[["USD", *MONTHS], row("Sales", "={p}2*1.01", 900, 12, step={11: "={p}2*1.35"}), row("Cost", "={c}2*0.6", n=12), row("Profit", "={c}2-{c}3", n=12)]), "Sales!M2"


def pay_deal():
    return book(Pay=[["USD k", *Y5], ["People", 10, 11, 12, 12, 13], row("Pay a head", "={p}3*1.03", 50, step={3: "={p}3*1.045"}), row("Pay", "={c}2*{c}3")]), "Pay!E3"


def new_price_typed():
    return book(Sales=[["USD", *MONTHS], row("Price", "={p}2", 20, 12, step={6: 21.5}), ["Units", *range(500, 620, 10)], row("Sales", "={c}2*{c}3", n=12)]), "Sales!H2"


def large_repair():
    return book(Plan=[["USD", *MONTHS[:6]], ["Subscriptions", 5200, 5350, 5500, 5600, 5800, 5900], ["Repairs", 400, 380, 41000, 420, 390, 410], row("Left", "={c}2-{c}3", n=6)]), "Plan!D3"


def one_more_in_the_high_case():
    return book(Value=[["USD m", "Low", "Mid", "High"], ["EBITDA", 40, 40, 40], ["Multiple", 7, 8, 9.5], row("Enterprise value", "={c}2*{c}3", n=3), ["Net debt", -90, -90, -90], ["Earn-out", None, None, 15], ["Equity value", "=B4+B5", "=C4+C5", "=D4+D5+D6"]]), "Value!D7"


def rent_of_a_freehold():
    """One shop pays its rent by the year and the others by the month."""
    shops = [("North", 41, 12), ("South", 38, 12), ("Harbour", 260, None), ("Mill", 29, 12), ("Station", 55, 12), ("Park", 33, 12)]
    return book(Shops=[["Shop", "Rent, USD k", "Payments", "Rent a year, USD k"], *[[n, r, m, f"=B{k}*C{k}" if m else f"=B{k}"] for k, (n, r, m) in enumerate(shops, 2)], ["Total", None, None, "=SUM(D2:D7)"]]), "Shops!D4"


def costs_paid_by_the_tenant():
    """One tenant pays the service costs himself; they are listed for the record."""
    return book(Let=[["Unit", "Rent, USD k", "Service costs, USD k", "Income, USD k"], *[[n, r, c, f"=B{k}-C{k}" if n != "Dentist" else f"=B{k}"] for k, (n, r, c) in enumerate([("Cafe", 90, 11), ("Books", 120, 14), ("Dentist", 75, 8), ("Gym", 210, 32), ("Bank", 160, 19), ("Baker", 66, 7)], 2)],
                     ["Total", None, None, "=SUM(D2:D7)"]]), "Let!D4"


@pytest.mark.parametrize("make", [final_dividend, december_peak, pay_deal, new_price_typed, large_repair, one_more_in_the_high_case, rent_of_a_freehold, costs_paid_by_the_tenant], ids=lambda f: f.__name__)
def test_what_is_unusual_is_a_question_without_a_repair(tmp_path, make):
    wb, where = make()
    found = A.check(tmp_path, wb)
    assert all(f["where"] == where and f["level"] == "question" and not f["fix"] for f in found) and len(found) <= 1, A.told(found)
    assert not any(w in f["message"] for f in found for w in ("Write ", "Type ", "Put the formula back", "would be", "Use the same")), found


# ------------------------------------------------------------------------------------------------ and the slips beside them
def share_typed_as_a_whole_number():
    return book(Terms=[["Asset", "Cost, USD", "Profit share"], ["Van", 40000, .04], ["Press", 90000, 4], ["Oven", 25000, .05]], Rent=[["USD", *Y5], *[row(n, f"=Terms!$B${k}*Terms!$C${k}") for k, n in enumerate(("Van", "Press", "Oven"), 2)], row("Total", "=SUM({c}2:{c}4)")])


def test_one_cell_never_gets_two_repairs(tmp_path):
    found = [f for f in A.check(tmp_path, share_typed_as_a_whole_number()) if f["where"] == "Terms!C3"]
    assert len({str(f["fix"]) for f in found if f["fix"]}) <= 1 and not any("4,000" in f["message"] or (f["fix"] or {}).get("value") == 4000 for f in found), found


def walked_off():
    """The growth stands alone in its row, and the formula was copied down without a $ sign."""
    return book(Inputs=[["Input", "Value"], ["Growth", .1]], Plan=[["Shop", "Sales 2025", "Rise"], ["North", 100, "=B2*Inputs!B2"], ["South", 80, "=B3*Inputs!B3"], ["Total", "=SUM(B2:B3)", "=SUM(C2:C3)"]])


def test_a_reference_that_walked_off_the_inputs_is_a_fault(tmp_path):
    found = [f for f in A.check(tmp_path, walked_off()) if f["rule"] == "empty_input"]
    assert [(f["where"], f["level"], f["fix"]["formula"]) for f in found] == [("Plan!C3", "fault", "=B3*Inputs!B2")]


@pytest.mark.parametrize("make, slip, fix", [
    (december_peak, ("Sales", "G4", "=F2-G3"), "=G2-G3"),
    (freight, ("Trade", "C6", "=C2*B4"), None),
    (lambda: (plan(Board=[["USD m", "Value"], ["Sales 2027", "=Plan!C2"]]), ""), ("Plan", "E4", "=D2-E3"), "=E2-E3")], ids=["month before", "price of the year before", "year before"])
def test_a_reference_that_slipped_in_a_row_of_one_shape_stays_a_fault(tmp_path, make, slip, fix):
    wb = make()
    wb = wb[0] if isinstance(wb, tuple) else wb
    hits = [f for f in A.check(tmp_path, A.plant(wb, slip)) if f["where"] == f"{slip[0]}!{slip[1]}"]
    assert hits and (fix is None or hits[0]["level"] == "fault" and A.same_formula(A.repaired(hits[0]), fix)), hits


@pytest.mark.parametrize("debt, level, fix", [(150_000_000, "fault", 150), (310_000, "question", None)])
def test_an_amount_in_a_model_that_says_millions(tmp_path, debt, level, fix):
    """Nothing else is above 640. 150 trillion is a slip of the unit that the label names; 310,000 may be right, and no figure is given."""
    wb = book(Inputs=[["Input", "USD m"], ["Sales", 640], ["Costs", 410], ["Debt", debt], ["Cash", 45]], Model=[["USD m", *Y5], row("Sales", "={p}2*1.05", "=Inputs!B2"), row("Costs", "={p}3*1.05", "=Inputs!B3"), row("Profit", "={c}2-{c}3"), row("Debt", "={p}5-{c}4", "=Inputs!B4")])
    assert [(f["level"], (f["fix"] or {}).get("value")) for f in A.check(tmp_path, wb) if f["where"] == "Inputs!B4"] == [(level, fix)]


def test_a_name_with_a_year_over_another_year_stays_a_fault(tmp_path):
    found = A.check(tmp_path, plan(Board=[["USD m", "Value"], ["Sales 2027", "=Plan!C2"]]))
    assert [(f["where"], f["level"], f["fix"]["formula"]) for f in found] == [("Board!B2", "fault", "=Plan!D2")]
