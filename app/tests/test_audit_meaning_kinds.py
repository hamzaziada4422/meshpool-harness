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
    scale_loan_in_dollars, scale_one_year_in_euros, scale_lakh_and_crore, currency_in_the_row_names, currency_in_a_unit_column, currency_in_the_number_format, currency_in_arabic,
    average_against_the_files_own_words, average_against_the_files_own_words_fr, average_against_the_other_loan, date_in_a_list, date_in_the_heading, date_by_quarter_fr, label_another_currency, label_another_unit)}
# only the words of a label show these: the rules that read them called right files wrong in two rounds, so nothing is stated of them
ONLY_WORDS = {f.__name__: f for f in (base_tax_on_ebitda, base_tax_on_gross_margin_fr, base_tax_on_revenue_ar, base_commission_on_costs, label_another_case, label_another_measure, label_another_measure_fr)}


@pytest.mark.parametrize("name", FAULTY)
def test_it_is_found_with_a_level_a_kind_and_a_reason(name, tmp_path):
    wb, sheet, cells = FAULTY[name]()
    found = A.check(tmp_path, wb)
    here = A.at(found, sheet, *cells)
    assert here, f"nothing is said of {sheet}!{', '.join(cells)}: {A.told(found)}"
    f = here[0]
    assert f.get("level") in ("fault", "question"), (f["message"], f.get("level"))
    assert f["kind"] in set(logic.KINDS.values()) and f["why"] and f["said"], f


@pytest.mark.parametrize("name", ONLY_WORDS)
def test_what_only_a_label_says_is_never_a_fault(name, tmp_path):
    wb, sheet, cells = ONLY_WORDS[name]()
    assert [f["message"] for f in A.at(A.check(tmp_path, wb), sheet, *cells) if f.get("level") == "fault"] == []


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


# ---------------------------------------------------------------------------------------------------- more files for each rule, of other trades and layouts
def _fmt(wb, sheet, **formats):
    for at, f in formats.items():
        wb[sheet][at].number_format = f
    return wb


def _sums(head, first, second, total, formula="=SUM({c}2:{c}3)", a=(120, 126, 131), b=(80, 84, 90), out="Total 2028", sheet="Sales"):
    """Two typed lines and what a formula makes of them, over three years."""
    return A.book(**{sheet: [(head, 2026, 2027, 2028), (first, *a), (second, *b), (total, *[formula.format(c=c) for c in "BCD"])]},
                  Inputs=[("Input", "Value"), ("Share kept", 0.4), ("Rate", 1.1)], Summary=[(out, f"={sheet}!D4"), ("Kept", "=B1*Inputs!B2"), ("Three years", f"=SUM({sheet}!B4:D4)")])


def _pnl(tax, lines=("Revenue", "Costs", "EBITDA", "Depreciation", "Interest", "Profit before tax", "Tax", "Net profit"), rate="Tax rate", unit="USD m", note=""):
    n = "BCDE"
    return A.book(Inputs=[("Input", "Value"), ("Growth", 0.05), ("Cost share", 0.6), (rate, 0.25), (note,)],
                  Model=[(unit, 2026, 2027, 2028, 2029), (lines[0], 500, *[f"={c}2*(1+Inputs!$B$2)" for c in "BCD"]), (lines[1], *[f"=-{c}2*Inputs!$B$3" for c in n]), (lines[2], *[f"={c}2+{c}3" for c in n]), (lines[3], -30, -31, -32, -33),
                         (lines[4], -12, -11, -10, -9), (lines[5], *[f"=SUM({c}4:{c}6)" for c in n]), (lines[6], *[f"=-{tax.format(c=c)}*Inputs!$B$4" for c in n]), (lines[7], *[f"={c}7+{c}8" for c in n])],
                  Summary=[(f"{lines[7]} 2029", "=Model!E9")])


FR_PNL = ("Chiffre d'affaires", "Charges", "EBITDA", "Amortissements", "Charges d'intérêts", "Résultat avant impôt", "Impôt sur les sociétés", "Résultat net")
AR_PNL = ("الإيرادات", "التكاليف", "الأرباح قبل الفوائد والضرائب والإهلاك", "الإهلاك", "مصروف الفوائد", "الربح قبل الضريبة", "الضريبة", "صافي الربح")


def _share(label, base, first="Sales", second="Costs", own="Bonus", unit="EUR 000"):
    """A share of the first or the second line, over four quarters."""
    n = "BCDE"
    return A.book(Inputs=[("Input", "Value"), ("Growth", 0.02), ("Unit cost share", 0.55), (label, 0.08)],
                  Shop=[(unit, "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026"), (first, 700, *[f"={c}2*(1+Inputs!$B$2)" for c in "BCD"]), (second, *[f"={c}2*Inputs!$B$3" for c in n]), (own, *[f"={c}{base}*Inputs!$B$4" for c in n]),
                        ("-", *[f"={c}2-{c}3-{c}4" for c in n])], Summary=[("2026", "=SUM(Shop!B5:E5)")])


def _down(days, heads=("Month", "Paid (USD 000)", "Fee (USD 000)")):
    """Dates down the side, with a formula beside each."""
    return A.book(Paid=[heads, *[(d, 40 + 3 * k, f"=B{k + 2}*Inputs!$B$2") for k, d in enumerate(days)]], Inputs=[("Input", "Value"), ("Fee", 0.02)], Summary=[("Fees", f"=SUM(Paid!C2:C{len(days) + 1})")])


def _cover(name, fn, row="DSCR", values=(1.45, 1.38, 1.52, 1.61)):
    return A.book(Inputs=[("Input", "Value"), ("Debt service", 40), ("Growth", 0.03)], Cover=[("USD m", 2026, 2027, 2028, 2029), ("Cash flow", *[round(v * 40, 1) for v in values]), ("Debt service", *["=Inputs!$B$2"] * 4), (row, *[f"={c}2/{c}3" for c in "BCDE"])],
                  Summary=[(name, f"={fn}(Cover!B4:E4)")])


def _by_sheet(link):
    side = lambda fall: [("GBP m", 2026, 2027), ("Revenue", f"=Inputs!$B$2*(1-{fall})", "=B2*(1+Inputs!$B$3)"), ("Costs", "=-B2*Inputs!$B$4", "=-C2*Inputs!$B$4"), ("Net profit", "=B2+B3", "=C2+C3")]
    return A.book(Inputs=[("Input", "Value"), ("Revenue", 300), ("Growth", 0.04), ("Cost share", 0.7), ("Fall", 0.15)], Base=side(0), Downside=side("Inputs!$B$5"), Results=[("Result", "Value"), ("Base: net profit 2027", "=Base!C4"), ("Downside: net profit 2027", link)])


def _terms(days, gap=1, first="Start date", name="Payment"):
    """The dates of a contract among its other terms, and what is paid on them."""
    rows = [("Term", "Value"), ("Amount (USD 000)", 480), ("Rate a year", 0.06), (first, D(2025, 1, 1)), *[("Fee share", 0.05)] * gap, *[(f"{name} {k}", d) for k, d in enumerate(days, 1)]]
    return A.book(Terms=rows, Plan=[("USD 000", *range(2025, 2029)), ("Owed", "=Terms!B2", "=B4", "=C4", "=D4"), ("Repaid", *["=-Terms!$B$2/4"] * 4), ("Left", *[f"={c}2+{c}3" for c in "BCDE"]), ("Interest", *[f"={c}2*Terms!$B$3" for c in "BCDE"])],
                  Summary=[("Interest in all", "=SUM(Plan!B5:E5)")])


MONTHS = [D(2026, m, 3) for m in range(1, 8)]
WEEKS = [D(2026, 2, 2) + dt.timedelta(days=7 * k) for k in range(8)]


def _turned(days, *at):
    return [D(d.year, d.day, d.month) if k in at else d for k, d in enumerate(days)]


MORE = {
    "currency: pounds and dirhams under Arabic names": lambda: (_sums("المبيعات", "مبيعات مصر (مليون جنيه)", "مبيعات دبي (مليون درهم)", "إجمالي المبيعات", sheet="المبيعات"), "المبيعات", ("B4",)),
    "currency: a column for each city": lambda: (A.book(Sales=[("Month", "Paris (EUR 000)", "London (GBP 000)", "Group (EUR 000)"), *[(D(2026, m, 1), 40 + m, 50 + m, f"=B{m + 1}+C{m + 1}") for m in range(1, 7)]], Summary=[("Half year", "=SUM(Sales!D2:D7)")]), "Sales", ("D2",)),
    "currency: euro and pound formats": lambda: (_fmt(_sums("Shops", "Lyon", "Leeds", "All shops", "={c}2+{c}3"), "Sales", **{f"{c}2": "#,##0 [$€-40C]" for c in "BCD"}, **{f"{c}3": "[$£-809]#,##0" for c in "BCD"}), "Sales", ("B4",)),
    "scale: k€ and M€": lambda: (_sums("Ventes", "Ventes Lyon (k€)", "Ventes Paris (M€)", "Total des ventes (k€)", a=(4200, 4300, 4450), b=(6.1, 6.3, 6.6), sheet="Ventes"), "Ventes", ("B4",)),
    "scale: billions beside millions": lambda: (_sums("Loans", "Retail loans (USD bn)", "Corporate loans (USD m)", "All loans (USD m)", a=(1.2, 1.3, 1.4), b=(640, 655, 670)), "Sales", ("B4",)),
    "scale: millions taken over as thousands": lambda: (A.plant(_labels(A.lender_case(), "Summary", A1="Net income 2030 (USD 000)")), "Summary", ("B1",)),
    "scale: the last year in single units": lambda: (_sums("k€", "Loyers", "Salaires", "Charges", a=(310, 322, 335000), b=(410, 420, 431), sheet="Charges"), "Charges", ("D2",)),
    "average: against an Arabic note": lambda: (_loan("تحتسب الفائدة على الرصيد الافتتاحي للقرض", "AVERAGE({c}2,{c}4)", ("الرصيد الافتتاحي", "السداد", "الرصيد الختامي", "الفائدة"), "القرض", "مليون ريال"), "القرض", ("B5", "C5", "D5", "E5")),
    "average: halves typed out": lambda: (_loan("Interest is calculated on the opening balance", "({c}2+{c}4)/2"), "Loan", ("B5", "C5", "D5", "E5")),
    "average: opening although the file says average": lambda: (_loan("Interest is charged on the average balance of the year", "{c}2"), "Loan", ("B5", "C5", "D5", "E5")),
    "date: a month in the row": lambda: (_down(_turned(MONTHS, 4)), "Paid", ("A6",)),
    "date: a start date two rows above the payments": lambda: (_terms([D(2025, 1, 5), D(2025, 2, 5), D(2025, 5, 3), D(2025, 4, 5)]), "Terms", ("B8",)),
    "date: a start date right above the payments": lambda: (_terms([D(2025, 1, 5), D(2025, 2, 5), D(2025, 5, 3), D(2025, 4, 5)], 0), "Terms", ("B7",)),
    "date: French instalments under a signing date": lambda: (_terms([D(2025, 3, 10), D(2025, 10, 6), D(2025, 9, 10), D(2025, 12, 10)], 1, "Signature", "Échéance"), "Terms", ("B7",)),
    "date: weeks": lambda: (_down(_turned(WEEKS, 5), ("Semaine", "Payé (k€)", "Frais (k€)")), "Paid", ("A7",)),
    "date: an Arabic list of quarters": lambda: (_down(_turned([D(2026, 2, 10), D(2026, 5, 10), D(2026, 8, 10), D(2026, 11, 10), D(2027, 2, 10), D(2027, 5, 10)], 2), ("تاريخ الدفع", "المدفوع (ألف ريال)", "الرسوم (ألف ريال)")), "Paid", ("A4",)),
    "name: a minimum that is an average": lambda: (_cover("Minimum DSCR", "AVERAGE"), "Summary", ("B1",)),
    "name: a French maximum that is a minimum": lambda: (_cover("Couverture maximale", "MIN", "Couverture du service de la dette"), "Summary", ("B1",)),
    "name: an Arabic average that is a maximum": lambda: (_cover("متوسط نسبة التغطية", "MAX", "نسبة تغطية خدمة الدين"), "Summary", ("B1",)),
}
MORE_ONLY_WORDS = {
    "base: tax on sales, French": lambda: (_pnl("{c}2", FR_PNL, "Taux d'impôt", "k€"), "Model", tuple("BCDE"[k] + "8" for k in range(4))),
    "base: tax on EBITDA, Arabic": lambda: (_pnl("{c}4", AR_PNL, "معدل الضريبة", "مليون ريال"), "Model", tuple("BCDE"[k] + "8" for k in range(4))),
    "base: a bonus on sales instead of costs": lambda: (_share("Bonus, % of costs", 2), "Shop", ("B4", "C4", "D4", "E4")),
    "base: a commission on costs, French": lambda: (_share("Commission, en % du chiffre d'affaires", 3, "Chiffre d'affaires", "Charges", "Commission", "k€"), "Shop", ("B4", "C4", "D4", "E4")),
    "base: a commission on costs, Arabic": lambda: (_share("العمولة، نسبة من المبيعات", 3, "المبيعات", "التكاليف", "العمولة", "ألف ريال"), "Shop", ("B4", "C4", "D4", "E4")),
    "date: what could not be read stayed text": lambda: (_down([D(2026, 5, 1), "19/01/2026", D(2026, 3, 2), "17/02/2026", D(2026, 9, 3), "23/03/2026"]), "Paid", ("A2",)),
    "row: an opening loan that takes the sales": lambda: (A.plant(A.lender_case(), ("Model", "B11", "=Inputs!$B$2")), "Model", ("B11",)),
    "row: a net profit that takes a share": lambda: (A.plant(_pnl("{c}7"), ("Summary", "B1", "=Inputs!B3")), "Summary", ("B1",)),
    "row: French sales that take the taxes": lambda: (A.plant(_pnl("{c}7", FR_PNL, "Taux d'impôt", "k€"), ("Summary", "A1", "Chiffre d'affaires 2029"), ("Summary", "B1", "=Model!E8")), "Summary", ("B1",)),
    "case: the sheet of the other case": lambda: (_by_sheet("=Base!C4"), "Results", ("B3",)),
    "case: French names": lambda: (_cases("=Cases!B4", ("Scénario central", "Scénario pessimiste"), ("Résultat net, scénario central", "Résultat net, scénario pessimiste"), ("Chiffre d'affaires", "Charges", "Résultat net")), "Results", ("B3",)),
    "case: Arabic names": lambda: (_cases("=Cases!B4", ("السيناريو الأساسي", "السيناريو المتشائم"), ("صافي الربح، السيناريو الأساسي", "صافي الربح، السيناريو المتشائم"), ("الإيرادات", "التكاليف", "صافي الربح")), "Results", ("B3",)),
}
RIGHT = {
    "currency: one currency under two spellings": lambda: _sums("Sales", "Lyon (EUR 000)", "Paris (k€)", "Total (EUR 000)"),
    "currency: pounds turned into euros": lambda: _sums("Sales", "Lyon (EUR 000)", "Leeds (GBP 000)", "Total (EUR 000)", "={c}2+{c}3*Inputs!$B$3"),
    "currency: converted lines added up": lambda: _sums("Sales", "Lyon (EUR 000)", "Leeds, GBP sales converted to EUR 000", "Total (EUR 000)"),
    "currency: the dollar rate effect of a pound result": lambda: _sums("EGP m", "Result before the dollar rate", "Dollar rate effect", "Result (EGP m)"),
    "scale: k€ and M€, converted": lambda: _sums("Ventes", "Ventes Lyon (k€)", "Ventes Paris (M€)", "Total des ventes (k€)", "={c}2+{c}3*1000", (4200, 4300, 4450), (6.1, 6.3, 6.6)),
    "scale: single units shown in thousands": lambda: _fmt(_sums("USD", "Rent", "Wages", "Costs", a=(310_000, 322_000, 335_000), b=(410_000, 420_000, 431_000)), "Sales", **{f"{c}{r}": "#,##0," for c in "BCD" for r in (2, 3, 4)}),
    "scale: millions taken over into thousands": lambda: A.plant(_labels(A.lender_case(), "Summary", A1="Net income 2030 (USD 000)"), ("Summary", "B1", "=Model!G10*1000")),
    "scale: a year that really grew": lambda: _sums("k€", "Loyers", "Salaires", "Charges", a=(310, 322, 980), b=(410, 420, 431)),
    "base: tax on the profit before tax, French": lambda: _pnl("{c}7", FR_PNL, "Taux d'impôt", "k€"),
    "base: tax on the profit before tax, Arabic": lambda: _pnl("{c}7", AR_PNL, "معدل الضريبة", "مليون ريال"),
    "base: a minimum tax on revenue": lambda: _pnl("{c}2", ("Revenue", "Costs", "EBITDA", "Depreciation", "Interest", "Profit before tax", "Minimum tax on revenue", "Net profit"), "Minimum tax rate"),
    "base: zakat on a base of its own": lambda: _pnl("{c}4", ("Revenue", "Costs", "EBITDA", "Depreciation", "Interest", "Profit before zakat", "Zakat", "Net profit"), "Zakat rate", "SAR m"),
    "base: zakat on a base of its own, Arabic": lambda: _pnl("{c}4", (*AR_PNL[:5], "الربح قبل الزكاة", "الزكاة", "صافي الربح"), "معدل الزكاة", "مليون ريال"),
    "base: a tonnage tax": lambda: _pnl("{c}2", ("Freight", "Costs", "EBITDA", "Depreciation", "Interest", "Profit before income taxes", "Tonnage tax", "Net profit"), "Tonnage tax rate"),
    "base: the file says why the tax is on EBITDA": lambda: _pnl("{c}4", note="By agreement with the tax office the tax is charged on EBITDA until 2029"),
    "base: a bonus on costs": lambda: _share("Bonus, % of costs", 3),
    "base: a commission on sales, Arabic": lambda: _share("العمولة، نسبة من المبيعات", 2, "المبيعات", "التكاليف", "العمولة", "ألف ريال"),
    "average: the file says average, Arabic": lambda: _loan("تحتسب الفائدة على متوسط رصيد القرض", "AVERAGE({c}2,{c}4)", ("الرصيد الافتتاحي", "السداد", "الرصيد الختامي", "الفائدة"), "القرض", "مليون ريال"),
    "average: the file says nothing": lambda: _loan("Figures are management's own", "AVERAGE({c}2,{c}4)"),
    "average: not on the opening balance": lambda: _loan("Interest is not charged on the opening balance but on the mean of the year", "AVERAGE({c}2,{c}4)"),
    "date: the third of each month": lambda: _down(MONTHS),
    "date: weeks": lambda: _down(WEEKS),
    "date: a start date above the payments": lambda: _terms([D(2025, 1, 5), D(2025, 2, 5), D(2025, 3, 5), D(2025, 4, 5)]),
    "date: a signing date, a first and a last one": lambda: A.plant(_terms([D(2025, 2, 3), D(2025, 6, 9)]), ("Terms", "A8", "Handed over"), ("Terms", "B8", D(2025, 11, 4)), ("Terms", "A9", "Guarantee ends"), ("Terms", "B9", D(2027, 11, 4))),
    "date: payments that came late, under a start date": lambda: _terms([D(2025, 1, 5), D(2025, 2, 7), D(2025, 3, 4), D(2025, 4, 11)]),
    "date: days as they came": lambda: _down([D(2026, 1, 9), D(2026, 2, 3), D(2026, 2, 27), D(2026, 4, 1), D(2026, 4, 11), D(2026, 6, 2)]),
    "date: a list in no order": lambda: _down([D(2026, 6, 9), D(2026, 2, 3), D(2026, 11, 7), D(2026, 4, 1), D(2026, 1, 11)]),
    "name: a minimum": lambda: _cover("Minimum DSCR", "MIN"),
    "name: the average of the row": lambda: _cover("متوسط نسبة التغطية", "AVERAGE", "نسبة تغطية خدمة الدين"),
    "name: the largest shortfall as the lowest figure": lambda: _cover("Peak funding need", "MIN"),
    "row: a tax rate under the name Tax": lambda: A.plant(_pnl("{c}7"), ("Summary", "A2", "Tax"), ("Summary", "B2", "=Inputs!B4")),
    "row: an opening balance out of the closing one of last year": lambda: A.book(Old=[("USD m", 2028), ("Loan, opening", 340), ("Loan, repaid", -30), ("Loan, closing", "=B2+B3")], New=[("USD m", 2029), ("Loan, opening", "=Old!B4"), ("Loan, repaid", "=Old!B3"), ("Loan, closing", "=B2+B3")],
                                                                                 Summary=[("Loan at the end of 2029", "=New!B4"), ("Repaid in 2028 and 2029", "=-(Old!B3+New!B3)")]),
    "row: sales under another word": lambda: A.plant(_pnl("{c}7", ("Turnover", "Costs", "EBITDA", "Depreciation", "Interest", "Profit before tax", "Tax", "Net profit")), ("Summary", "A1", "Sales 2029"), ("Summary", "B1", "=Model!E2")),
    "case: each sheet under its own name": lambda: _by_sheet("=Downside!C4"),
    "case: French names": lambda: _cases("=Cases!C4", ("Scénario central", "Scénario pessimiste"), ("Résultat net, scénario central", "Résultat net, scénario pessimiste"), ("Chiffre d'affaires", "Charges", "Résultat net")),
    "case: the low end of a range out of the chosen case": lambda: A.book(
        Inputs=[("Input", "Selected case", "Base", "Bull", "Bear"), ("Case", 1, None, None, None), ("Low value a share", "=CHOOSE($B$2,C3,D3,E3)", 30, 34, 25), ("High value a share", "=CHOOSE($B$2,C4,D4,E4)", 45, 52, 36)],
        Range=[("Method", "Low", "High", "Middle"), ("Comparables", "=Inputs!B3", "=Inputs!B4", "=AVERAGE(B2:C2)")], Summary=[("Low end", "=Range!B2"), ("High end", "=Range!C2"), ("Middle", "=Range!D2")]),
    "case: what a solver found beside what the model holds": lambda: A.book(
        Solver=[("Input", "Value"), ("WACC", 0.09), ("Cash flow", 40), (None,), ("Solver: the WACC that gives the market price",), ("Price paid", 520), ("Result", "=B3/B6"), ("Gap", "=B7-B2")],
        Market=[("Input", "Model", "Market needs", "Change"), ("WACC", "=Solver!B2", "=Solver!B7", "=C2-B2")], Summary=[("Change in the WACC", "=Market!D2"), ("Value at the model's WACC", "=Solver!B3/Market!B2")]),
    "base: a long note beside the rate": lambda: A.plant(_share("Bonus", 3), ("Inputs", "C4", "Set as a share of sales in 2019; since the new contract of 2024 it follows the costs of the shop")),
    "case: a result with no case in its name": lambda: _cases(labels=("Net profit", "Net profit if it goes badly")),
}


@pytest.mark.parametrize("name", MORE)
def test_other_files_with_the_same_fault_are_found(name, tmp_path):
    test = MORE[name]()
    found = A.check(tmp_path, test[0])
    here = A.at(found, test[1], *test[2])
    assert here, f"nothing is said of {test[1]}!{', '.join(test[2])}: {A.told(found)}"
    assert here[0]["kind"] in set(logic.KINDS.values()) and here[0]["why"], here[0]


@pytest.mark.parametrize("name", MORE_ONLY_WORDS)
def test_other_files_where_only_a_label_says_so_are_not_called_faulty(name, tmp_path):
    wb, sheet, cells = MORE_ONLY_WORDS[name]()
    assert [f["message"] for f in A.at(A.check(tmp_path, wb), sheet, *cells) if f.get("level") == "fault"] == []


@pytest.mark.parametrize("name", RIGHT)
def test_other_right_files_raise_nothing(name, tmp_path):
    assert A.told(A.check(tmp_path, RIGHT[name]())) == []


@pytest.mark.parametrize("days, at", [([D(2026, 1, 10), D(2026, 10, 4), D(2026, 7, 10), D(2026, 10, 10)], ["B3"]), ([D(2026, 2, 3), D(2026, 3, 3), D(2026, 3, 4), D(2026, 5, 3)], ["B4"]),
                                      ([D(2026, 1, 10), D(2026, 4, 10), D(2026, 7, 10)], []), ([D(2026, 1, 9), D(2026, 2, 3), D(2026, 2, 27)], [])])
def test_the_dates_of_a_list_with_few_formulas(days, at):
    """A list of payments is no model, and its dates can be turned round all the same."""
    assert [f["where"].partition("!")[2] for f in logic.in_a_list(_payments(days))] == at


def test_the_kinds_of_the_brief_all_have_a_rule():
    """Section 9: at least these kinds. `logic.KINDS` holds the rules and what each finds, in the words of the brief. A rate on the wrong base is told only where a
    cell differs from its neighbours, so it has no kind of its own."""
    kinds = " | ".join(sorted(set(logic.KINDS.values()))).lower()
    want = ("typed over a formula", "too short or too long", "slipped", "wrong period", "wrong sign", "unit or scale", "whole number", "mixed currencies", "skips a line", "double count", "circular", "never fail", "hidden", "another file",
            "stale", "input nothing uses", "output nothing feeds", "average", "text that looks like a number", "date", "label")
    assert [w for w in want if w not in kinds] == []
