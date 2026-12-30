"""What an audit finds only when it knows what a row means: two currencies or scales in one sum, a rate on the wrong base, an average where the file says
opening balance, a date with day and month swapped, a name that says one thing over a cell that holds another (30 Dec 2026).

A label is a weak witness, so a question is enough; what the file itself proves may be a fault. A right file with the same words raises nothing."""
import datetime as dt

import pytest

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import logic

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
D = dt.date


def _loan(note, basis, words=("Opening balance", "Repayment", "Closing balance", "Interest"), sheet="Loan", unit="USD m"):
    """One loan over four years; `basis` is the balance its interest is worked out on."""
    return A.book(Inputs=[("Input", "Value"), ("Loan", 600), ("Repayment a year", 100), ("Interest rate", 0.07), (note,)],
                  **{sheet: [(unit, 2026, 2027, 2028, 2029), (words[0], "=Inputs!$B$2", "=B4", "=C4", "=D4"), (words[1], *["=-Inputs!$B$3"] * 4), (words[2], *[f"={c}2+{c}3" for c in "BCDE"]),
                             (words[3], *[f"={basis.format(c=c)}*Inputs!$B$4" for c in "BCDE"])]}, Summary=[("Total interest", f"=SUM({sheet}!B5:E5)"), ("Loan at the end of 2029", f"={sheet}!E4")])


def _two_loans(second="AVERAGE({c}6,{c}8)"):
    rows = [("GBP m", 2026, 2027, 2028, 2029)]
    for name, first, r, basis in (("Term loan", 300, 2, "{c}2"), ("Mortgage", 150, 6, second)):
        rows += [(f"{name}, opening", f"=Inputs!$B${2 if r == 2 else 3}", *[f"={p}{r + 2}" for p in "BCD"]), (f"{name}, repayment", *["=-Inputs!$B$4"] * 4), (f"{name}, closing", *[f"={c}{r}+{c}{r + 1}" for c in "BCDE"]),
                 (f"{name}, interest", *[f"={basis.format(c=c)}*Inputs!$B$5" for c in "BCDE"])]
    return A.book(Inputs=[("Input", "Value"), ("Term loan", 300), ("Mortgage", 150), ("Repayment a year", 20), ("Interest rate", 0.06)],
                  Debt=[*rows, ("Total interest", *[f"={c}5+{c}9" for c in "BCDE"])], Summary=[("Interest over the plan", "=SUM(Debt!B10:E10)")])


def _payments(days, label="Payment", sheet="Payments"):
    return A.book(**{sheet: [("Payment", "Date", "Amount (USD m)"), *[(f"{label} {k}", d, "=Inputs!$B$2") for k, d in enumerate(days, 1)], ("Total", None, f"=SUM(C2:C{len(days) + 1})")]},
                  Inputs=[("Input", "Value"), ("Amount of a payment", 12)])


def _months(days):
    n = "BCDEFG"[:len(days)]
    return A.book(Inputs=[("Input", "Value"), ("Growth a month", 0.01), ("Cost share", 0.6)],
                  Months=[("EUR 000", *days), ("Sales", 500, *[f"={p}2*(1+Inputs!$B$2)" for p in n[:-1]]), ("Costs", *[f"=-{c}2*Inputs!$B$3" for c in n]), ("Margin", *[f"={c}2+{c}3" for c in n])],
                  Summary=[("Margin of the period", f"=SUM(Months!B4:{n[-1]}4)")])


def _cases(link_down="=Cases!C4", names=("Base case", "Downside case"), labels=("Net profit, base case", "Net profit, downside case"), measures=("Revenue", "Costs", "Net profit")):
    return A.book(Inputs=[("Input", "Value"), ("Revenue", 420), ("Cost share", 0.7), ("Fall in revenue, downside", 0.2)],
                  Cases=[("USD m", *names), (measures[0], "=Inputs!B2", "=Inputs!B2*(1-Inputs!B4)"), (measures[1], "=-B2*Inputs!$B$3", "=-C2*Inputs!$B$3"), (measures[2], "=B2+B3", "=C2+C3")],
                  Results=[("Result", "Value"), (labels[0], "=Cases!B4"), (labels[1], link_down)])


# ---------------------------------------------------------------------------------------------------- the faulty files: (workbook, sheet, cells)
def _labels(wb, sheet, **cells):
    for at, text in cells.items():
        wb[sheet][at] = text
    return wb


def scale_loan_in_dollars():
    return A.plant(A.lender_case(), ("Inputs", "B6", 400_000_000)), "Inputs", ("B6",)


def scale_one_year_in_euros():
    return A.plant(A.bakery().wb, ("Modèle", "D4", -310_000)), "Modèle", ("D4",)


def scale_lakh_and_crore():
    return A.book(Inputs=[("Input", "Value"), ("Growth", 0.07)], Sales=[("Unit", 2026, 2027, 2028), ("Mumbai (INR crore)", 42, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"),
                                                                        ("Pune (INR lakh)", 1800, "=B3*(1+Inputs!$B$2)", "=C3*(1+Inputs!$B$2)"), ("Total (INR crore)", *[f"={c}2+{c}3" for c in "BCD"])],
                  Summary=[("Sales 2028 (INR crore)", "=Sales!D4")]), "Sales", ("B4", "C4", "D4")


def currency_in_the_row_names():
    wb = _labels(A.lender_case(), "Model", A2="Revenue: Europe (USD m)", A3="Revenue: Asia (EUR m)", A4="Revenue: Americas (USD m)")
    return wb, "Model", [f"{c}{r}" for c in "BCDEFG" for r in (3, 5)]


def currency_in_a_unit_column():
    wb = A.book(Inputs=[("Input", "Value"), ("Growth", 0.04)], Sales=[("Shop", "Currency", 2026, 2027, 2028), ("Leeds", "GBP 000", 610, "=C2*(1+Inputs!$B$2)", "=D2*(1+Inputs!$B$2)"),
                                                                     ("Lyon", "EUR 000", 480, "=C3*(1+Inputs!$B$2)", "=D3*(1+Inputs!$B$2)"), ("All shops", "GBP 000", "=SUM(C2:C3)", "=SUM(D2:D3)", "=SUM(E2:E3)")],
                Summary=[("Sales 2028 (GBP 000)", "=Sales!E4")])
    return wb, "Sales", ("C4", "D4", "E4", "C3", "D3", "E3")


def currency_in_the_number_format():
    wb = A.book(Inputs=[("Input", "Value"), ("Growth", 0.04)], Sales=[("Branch", 2026, 2027, 2028), ("Berlin", 90, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"), ("Tokyo", 1400, "=B3*(1+Inputs!$B$2)", "=C3*(1+Inputs!$B$2)"),
                                                                     ("Total", *[f"=SUM({c}2:{c}3)" for c in "BCD"])], Summary=[("Sales 2028", "=Sales!D4")])
    for c in "BCD":
        wb["Sales"][f"{c}2"].number_format = wb["Sales"][f"{c}4"].number_format = "[$€-407] #,##0"
        wb["Sales"][f"{c}3"].number_format = "[$¥-411] #,##0"
    return wb, "Sales", ("B4", "C4", "D4", "B3", "C3", "D3")


def currency_in_arabic():
    wb = A.book(المدخلات=[("البند", "القيمة"), ("النمو", 0.05)], المبيعات=[("الفرع", 2026, 2027, 2028), ("الرياض (مليون ريال)", 70, "=B2*(1+'المدخلات'!$B$2)", "=C2*(1+'المدخلات'!$B$2)"),
                                                                          ("هيوستن (مليون دولار)", 25, "=B3*(1+'المدخلات'!$B$2)", "=C3*(1+'المدخلات'!$B$2)"), ("الإجمالي (مليون ريال)", *[f"={c}2+{c}3" for c in "BCD"])],
                الملخص=[("المبيعات 2028 (مليون ريال)", "='المبيعات'!D4")])
    return wb, "المبيعات", ("B4", "C4", "D4", "B3", "C3", "D3")


def base_tax_on_ebitda():
    return A.every(A.lender_case(), 9, "=-{c}7*Inputs!$B$4"), "Model", [f"{c}9" for c in "BCDEFG"]


def base_tax_on_gross_margin_fr():
    p = A.bakery()
    for k in range(p.n):
        p.m[p.cell("tax", k)] = p.formula("tax", k).replace(p.cell("total", k), p.cell("result", k))
    return p.wb, "Modèle", [p.cell("tax", k) for k in range(p.n)]


def base_tax_on_revenue_ar():
    p = A.clinic()
    for k in range(p.n):
        p.m[p.cell("tax", k)] = p.formula("tax", k).replace(p.cell("total", k), p.cell("revenue", k))
    return p.wb, "النموذج", [p.cell("tax", k) for k in range(p.n)]


def base_commission_on_costs():
    wb = A.book(Inputs=[("Input", "Value"), ("Growth", 0.05), ("Costs, share of sales", 0.55), ("Agent's commission, share of sales", 0.08)],
                Shop=[("EUR 000", 2026, 2027, 2028), ("Sales", 700, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"), ("Costs", *[f"=-{c}2*Inputs!$B$3" for c in "BCD"]), ("Agent's commission", *[f"={c}3*Inputs!$B$4" for c in "BCD"]),
                      ("Left", *[f"=SUM({c}2:{c}4)" for c in "BCD"])], Summary=[("Left in 2028", "=Shop!D5")])
    return wb, "Shop", ("B4", "C4", "D4")


def average_against_the_files_own_words():
    return _loan("Interest is charged on the opening balance of the year", "AVERAGE({c}2,{c}4)"), "Loan", ("B5", "C5", "D5", "E5")


def average_against_the_files_own_words_fr():
    return _loan("Les intérêts sont calculés sur le solde d'ouverture", "AVERAGE({c}2,{c}4)", ("Solde d'ouverture", "Remboursement", "Solde de clôture", "Intérêts"), "Emprunt", "k€"), "Emprunt", ("B5", "C5", "D5", "E5")


def average_against_the_other_loan():
    return _two_loans(), "Debt", ("B9", "C9", "D9", "E9")


def date_in_a_list():
    return _payments([D(2026, 1, 5), D(2026, 2, 5), D(2026, 5, 3), D(2026, 4, 5), D(2026, 5, 5)]), "Payments", ("B4",)


def date_in_the_heading():
    return _months([D(2026, 1, 1), D(2026, 2, 1), D(2026, 1, 3), D(2026, 4, 1), D(2026, 5, 1), D(2026, 6, 1)]), "Months", ("D1",)


def date_by_quarter_fr():
    return _payments([D(2026, 1, 10), D(2026, 10, 4), D(2026, 7, 10), D(2026, 10, 10)], "Échéance", "Échéancier"), "Échéancier", ("B3",)


def label_another_case():
    return _cases("=Cases!B4"), "Results", ("B3",)


def label_another_measure():
    return _labels(A.lender_case(), "Summary", A1="EBITDA 2030"), "Summary", ("B1",)


def label_another_measure_fr():
    p = A.bakery()
    p.s["B1"] = f"='Modèle'!{p.cell('result', 2)}"
    return p.wb, "Synthèse", ("B1",)


def label_another_currency():
    return _labels(A.lender_case(), "Summary", A1="Net income 2030 (EUR m)"), "Summary", ("B1",)


def label_another_unit():
    wb = A.scales_named()
    wb["Summary"]["B1"] = "=Hotel!D4"
    return wb, "Summary", ("B1",)


FAULTY = {f.__name__: f for f in (
    scale_loan_in_dollars, scale_one_year_in_euros, scale_lakh_and_crore, currency_in_the_row_names, currency_in_a_unit_column, currency_in_the_number_format, currency_in_arabic, base_tax_on_ebitda,
    base_tax_on_gross_margin_fr, base_tax_on_revenue_ar, base_commission_on_costs, average_against_the_files_own_words, average_against_the_files_own_words_fr, average_against_the_other_loan, date_in_a_list,
    date_in_the_heading, date_by_quarter_fr, label_another_case, label_another_measure, label_another_measure_fr, label_another_currency, label_another_unit)}


@pytest.mark.parametrize("name", FAULTY)
def test_it_is_found_with_a_level_a_kind_and_a_reason(name, tmp_path):
    wb, sheet, cells = FAULTY[name]()
    found = A.check(tmp_path, wb)
    here = A.at(found, sheet, *cells)
    assert here, f"nothing is said of {sheet}!{', '.join(cells)}: {A.told(found)}"
    f = here[0]
    assert f.get("level") in ("fault", "question"), (f["message"], f.get("level"))
    assert f["kind"] in set(logic.KINDS.values()) and f["why"] and f["said"], f


# ---------------------------------------------------------------------------------------------------- right files with the same words
def _dates(*days):
    return lambda: _payments(list(days))


ALIKE = {
    "interest on the opening balance, as the file says": lambda: _loan("Interest is charged on the opening balance of the year", "{c}2"),
    "interest on the average, as the file says": lambda: _loan("Interest is charged on the average balance", "AVERAGE({c}2,{c}4)"),
    "two loans on the opening balance": lambda: _two_loans("{c}6"),
    "a mortgage named as charged on its average": lambda: _labels(_two_loans(), "Debt", A9="Mortgage, interest on the average balance", A5="Term loan, interest on the opening balance"),
    "tax on the taxable profit": lambda: A.book(Inputs=[("Input", "Value"), ("Tax rate", 0.25), ("Allowance", 20)], Tax=[("USD m", 2026, 2027, 2028), ("EBITDA", 90, 95, 99), ("Depreciation", -15, -15, -15), ("Profit before tax", *[f"={c}2+{c}3" for c in "BCD"]),
                                                ("Taxable profit", *[f"={c}4-Inputs!$B$3" for c in "BCD"]), ("Tax", *[f"=-{c}5*Inputs!$B$2" for c in "BCD"]), ("Net profit", *[f"={c}4+{c}6" for c in "BCD"])], Summary=[("Net profit 2028", "=Tax!D7")]),
    "a commission on sales": lambda: A.every(base_commission_on_costs()[0], 4, "=-{c}2*Inputs!$B$4", "Shop", "BCD"),
    "VAT on the costs, named": lambda: A.book(Inputs=[("Input", "Value"), ("VAT rate", 0.2), ("Growth", 0.03)], Shop=[("GBP 000", 2026, 2027, 2028), ("Costs before VAT", 300, "=B2*(1+Inputs!$B$3)", "=C2*(1+Inputs!$B$3)"),
                                                      ("VAT on costs", *[f"={c}2*Inputs!$B$2" for c in "BCD"]), ("Costs with VAT", *[f"={c}2+{c}3" for c in "BCD"])], Summary=[("Costs with VAT 2028", "=Shop!D4")]),
    "the fifth of each month": _dates(D(2026, 1, 5), D(2026, 2, 5), D(2026, 3, 5), D(2026, 4, 5), D(2026, 5, 5)),
    "the end of each month": _dates(D(2026, 1, 31), D(2026, 2, 28), D(2026, 3, 31), D(2026, 4, 30)),
    "days in a row across a month": _dates(D(2026, 1, 30), D(2026, 1, 31), D(2026, 2, 1), D(2026, 2, 2), D(2026, 2, 3)),
    "one payment that came late": _dates(D(2026, 1, 5), D(2026, 2, 5), D(2026, 3, 19), D(2026, 4, 5)),
    "currencies side by side and never added": lambda: A.book(Inputs=[("Input", "Value"), ("Growth", 0.04)], Sales=[("Price list", 2026, 2027, 2028), ("Price (EUR)", 40, "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"),
                                                              ("Price (USD)", 45, "=B3*(1+Inputs!$B$2)", "=C3*(1+Inputs!$B$2)"), ("Dollar price over euro price", *[f"={c}3/{c}2" for c in "BCD"])], Summary=[("Price 2028 (EUR)", "=Sales!D2")]),
    "crore and lakh, converted": lambda: A.every(scale_lakh_and_crore()[0], 4, "={c}2+{c}3/100", "Sales", "BCD"),
    "each case under its own name": _cases,
    "a case under another word for it": lambda: _cases(names=("Management plan", "Low case"), labels=("Net profit, management plan", "Net profit if sales fall")),
    "a profit under another word for it": lambda: _labels(A.lender_case(), "Summary", A1="Profit for the year 2030"),
    "a euro result, converted": lambda: A.plant(_labels(A.lender_case(), "Summary", A1="Net income 2030 (EUR m)"), ("Inputs", "A9", "EUR per USD"), ("Inputs", "B9", 0.92), ("Summary", "B1", "=Model!G10*Inputs!B9")),
}


@pytest.mark.parametrize("name", ALIKE)
def test_a_right_file_with_the_same_words_raises_nothing(name, tmp_path):
    assert A.told(A.check(tmp_path, ALIKE[name]())) == []


def test_the_kinds_of_the_brief_all_have_a_rule():
    """Section 9: at least these kinds. `logic.KINDS` holds the rules and what each finds, in the words of the brief."""
    kinds = " | ".join(sorted(set(logic.KINDS.values()))).lower()
    want = ("typed over a formula", "too short or too long", "slipped", "wrong period", "wrong sign", "unit or scale", "whole number", "mixed currencies", "skips a line", "double count", "circular", "never fail", "hidden", "another file",
            "stale", "input nothing uses", "output nothing feeds", "wrong base", "average", "text that looks like a number", "date", "label")
    assert [w for w in want if w not in kinds] == []
