"""The classic slips of a finance model, in a small workbook and in a large one: each is found, with its cell, how sure the app is, its kind and the
repair (Appendix B of the brief for part (a) of the Excel work, 30 Dec 2026). On main four of the six were lost where a row holds two or three
formulas, and a growth of 250% was called a mistake for 2.5%."""
import subprocess
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font

import audit_books as A
from engines.forge.common import find_soffice
from engines.sheets import logic, shake
from engines.sheets.graph import Book

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _one(found, slip):
    """The finding that names the cell of this slip, and brings the repair."""
    sheet, cell, _, repair = slip
    here = A.at(found, sheet, cell)
    assert here, f"nothing is said of {sheet}!{cell}: {A.told(found)}"
    fixed = [f for f in here if A.same_formula(A.repaired(f), repair)]
    assert fixed, ("found, but without the repair", [(f["message"], f.get("fix")) for f in here])
    f = fixed[0]
    assert f["level"] == "fault", f
    assert f["kind"] in set(logic.KINDS.values()), f
    assert str((f["fix"] or {})["cell"]).replace("'", "") == f"{sheet}!{cell}", f["fix"]
    return f


@pytest.mark.parametrize("name", A.SLIPS)
def test_each_slip_in_the_small_model_is_found_with_its_repair(name, tmp_path):
    _one(A.check(tmp_path, A.plant(A.small(), A.SLIPS[name])), A.SLIPS[name])


@pytest.mark.parametrize("name", A.BIG_SLIPS)
def test_each_slip_in_a_large_model_is_found_wherever_it_stands(name, tmp_path):
    """8 units, 24 years: in the middle, in the last year and in the first forecast year."""
    found = A.check(tmp_path, A.plant(A.big(), *A.BIG_SLIPS[name]))
    for slip in A.BIG_SLIPS[name]:
        _one(found, slip)


@pytest.mark.parametrize("trade", A.TRADES)
@pytest.mark.parametrize("what", ["typed", "year", "sign", "skip", "percent", "label"])
def test_the_same_slips_in_other_trades_languages_and_layouts(what, trade, tmp_path):
    p = A.TRADES[trade]()
    slip = p.slip(what)
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


@pytest.mark.parametrize("trade", ["subscriptions", "clinic"])
def test_a_number_typed_over_a_formula_in_the_middle_of_a_row(trade, tmp_path):
    p = A.TRADES[trade]()
    slip = p.slip("typed", 1)
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


def test_a_flipped_sign_in_the_last_quarter_of_a_french_plan_without_percent_formats(tmp_path):
    p = A.Plan({**A.FR, "item": "k€ par trimestre"}, years=4, first=1, start=420, growth=.02, margin=.3, fixed=-60)
    for k in range(4):
        p.m[p._at(0, k)] = f"T{k + 1} 2027"
    p.s["A1"] = "Résultat net T4 2027"
    slip = p.slip("sign")
    _one(A.check(tmp_path, A.plant(p.wb, slip)), slip)


def test_all_six_slips_at_once_give_six_findings(tmp_path):
    found = A.check(tmp_path, A.plant(A.small(), *A.SLIPS.values()))
    lost = [n for n, s in A.SLIPS.items() if not A.at(found, *s[:2])]
    assert not lost, (lost, A.told(found))
    for slip in A.SLIPS.values():                                  # the tax turned its sign although only the slip above it makes the profit negative
        _one(found, slip)


@pytest.mark.parametrize("name", A.SOUND)
def test_a_right_workbook_raises_nothing(name, tmp_path):
    assert A.told(A.check(tmp_path, A.SOUND[name]())) == []


def test_the_large_right_model_raises_nothing(tmp_path):
    assert A.told(A.check(tmp_path, A.big())) == []


@pytest.mark.parametrize("name", A.NOTED)
def test_an_override_that_is_written_down_and_a_row_that_could_go_either_way_are_no_fault(name, tmp_path):
    assert [f for f in A.check(tmp_path, A.NOTED[name]()) if f.get("level", "fault") == "fault"] == []


def test_an_override_with_a_note_that_is_a_hundred_times_too_large_is_asked_about(tmp_path):
    wb = A.override_with_a_comment()
    wb["Model"]["E6"] = -70000
    found = A.at(A.check(tmp_path, wb), "Model", "E6")
    assert found and {f.get("level") for f in found} == {"question"}, A.told(found)


def test_what_rests_on_a_label_is_a_question_and_is_returned(tmp_path):
    """These rules (logic.ASKED) went to a list that no person and no agent ever saw."""
    F = A.kit("finance_models")
    name = next(n for n in F.FAULTS if n in A.kit_asked())
    found = A.check(tmp_path, F.plant(name))
    asked = [f for f in found if f["rule"] in logic.ASKED]
    assert asked and {f.get("level") for f in asked} == {"question"}, (name, A.told(found))


def test_every_rule_has_a_level_and_a_kind():
    import inspect
    import re

    from engines.sheets import logic_parts, shake
    rules = set(re.findall(r'\.say\("(\w+)"', "".join(inspect.getsource(m) for m in (logic, logic_parts, shake))))
    assert rules, "no rule was read from the source"
    assert {r for r in rules if logic.LEVELS.get(r, "fault") not in ("fault", "question")} == set()
    assert rules - set(logic.KINDS) == set()
    assert {r for r in logic.ASKED if logic.LEVELS.get(r) != "question"} == set()


# ------------------------------------------------------------------------------------------------ the same slips where a row says less
# Each workbook is small and right. A change (cell, what is typed there) plants a slip; None for the repair means a right workbook that must stay
# quiet. The fifth part is the level where it isn't "fault".
INPUTS = [["Growth", .1], ["EBITDA margin", .3], ["Tax rate", .25], ["Base revenue", 900], ["Capex share", .05]]
MONTHS = [f"{m} 2026" for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()]


def _rows(label, formula, cols):
    """A row with the same formula in each column: {c} is the column, {p} the one before it."""
    return [label, *(formula.format(c=c, p=chr(ord(c) - 1)) for c in cols)]


def shop():
    """Three years of actuals, two of forecast."""
    return A.book(Model=[["EUR k", "2023A", "2024A", "2025A", "2026F", "2027F"], ["Revenue", 800, 850, 910, "=D2*(1+Inputs!$B$1)", "=E2*(1+Inputs!$B$1)"],
                         ["Costs", -500, -540, -590, "=-E2*(1-Inputs!$B$2)", "=-F2*(1-Inputs!$B$2)"], ["Rent", -60, -61, -63, -65, -66], _rows("EBITDA", "=SUM({c}2:{c}4)", "BCDEF"),
                         ["Tax", -60, -62, -64, "=-E5*Inputs!$B$3", "=-F5*Inputs!$B$3"], _rows("Net result", "={c}5+{c}6", "BCDEF")], Inputs=INPUTS)


def two_years():
    """A first year that starts from the inputs and one that follows it: every row holds two formulas, and some of them differ for a reason."""
    return A.book(Plan=[["", 2026, 2027], ["Sales", "=Inputs!$B$4*(1+Inputs!$B$1)", "=B2*(1+Inputs!$B$1)"], ["Margin", "=B2*Inputs!$B$2", "=C2*Inputs!$B$2"], ["Tax", "=-B3*Inputs!$B$3", "=-C3*Inputs!$B$3"],
                        ["Capex", "=-B2*Inputs!$B$5", "=-C2*Inputs!$B$5"], ["Free cash flow", "=SUM(B3:B5)", "=SUM(C3:C5)"], ["Cumulative cash", "=B6", "=B7+C6"]], Inputs=INPUTS)


def machine():
    """Three years whose first one starts the row in its own way: an opening balance, half a year of depreciation."""
    return A.book(Plan=[["", 2026, 2027, 2028], ["Revenue", "=Inputs!$B$4", "=B2*(1+Inputs!$B$1)", "=C2*(1+Inputs!$B$1)"], _rows("Receivables", "={c}2*30/365", "BCD"),
                        ["Change in receivables", "=-(B3-Inputs!$B$6)", "=-(C3-B3)", "=-(D3-C3)"], ["Depreciation", "=-Inputs!$B$7/5/2", "=-Inputs!$B$7/5", "=-Inputs!$B$7/5"],
                        _rows("EBITDA", "={c}2*Inputs!$B$2", "BCD"), _rows("Fees", "=Inputs!$B$5", "BCD"), _rows("Cash flow", "={c}4+{c}6-{c}7", "BCD")],
                  Inputs=[*[[f"{r[0]} (for information)" if r[0] == "Tax rate" else r[0], *r[1:]] for r in INPUTS[:4]], ["Fees", 12], ["Opening receivables", 70], ["Machine", 500]])


def quarters():
    return A.book(Plan=[["", "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "FY 2026"], ["Sales", 100, "=B2*(1+Inputs!$B$1)", "=C2*(1+Inputs!$B$1)", "=D2*(1+Inputs!$B$1)", "=SUM(B2:E2)"],
                        [*_rows("Costs", "=-{c}2*(1-Inputs!$B$2)", "BCDE"), "=SUM(B3:E3)"], ["Rent", -5, -5, -5, -5, "=SUM(B4:E4)"], _rows("Result", "=SUM({c}2:{c}4)", "BCDEF")],
                  Inputs=[["Growth per quarter", .02], ["Margin", .4]])


def quarters_down():
    return A.book(Plan=[["Quarter", "Sales", "Costs", "Rent", "Result"], ["Q1 2026", 100, "=-B2*Inputs!$B$1", -5, "=SUM(B2:D2)"],
                        *([f"Q{k} 2026", f"=B{k}*(1+Inputs!$B$2)", f"=-B{k + 1}*Inputs!$B$1", -5, f"=SUM(B{k + 1}:D{k + 1})"] for k in (2, 3, 4)), _rows("FY 2026", "=SUM({c}2:{c}5)", "BCDE")],
                  Inputs=[["Cost ratio", .6], ["Growth", .02]])


def months_and_year():
    cols = "BCDEFGHIJKLM"
    return A.book(Plan=[["", *MONTHS, "2026"], ["Sales", 100, *_rows("", "={p}2*1.01", cols[1:])[1:], "=SUM(B2:M2)"], [*_rows("Costs", "=-{c}2*.6", cols), "=SUM(B3:M3)"], _rows("Profit", "={c}2+{c}3", cols + "N")])


def pounds():
    """High inflation and a dear loan, typed as shares."""
    return A.book(Plan=[["EGP m", 2025, 2026, 2027, 2028], ["Revenue", 100, *_rows("", "={p}2*(1+Assumptions!$B$1)", "CDE")[1:]], ["Costs", -70, *_rows("", "={p}3*(1+Assumptions!$B$1)", "CDE")[1:]],
                        ["Loan", 50, 50, 50, 50], _rows("Interest", "=-{c}4*Assumptions!$B$2", "BCDE"), _rows("Profit", "=SUM({c}2:{c}3)+{c}5", "BCDE")],
                  Assumptions=[["Inflation", .6], ["Interest rate", .28], ["Discount rate", .33]])


def start_up():
    return A.book(Plan=[["", 2025, 2026, 2027, 2028], ["Growth", None, 2.5, 1.2, .6], ["Revenue", 100, *_rows("", "={p}3*(1+{c}2)", "CDE")[1:]], ["Costs", -300, "=-C3*0.9", "=-D3*0.8", "=-E3*0.7"], _rows("Result", "={c}3+{c}4", "BCDE")])


def bank():
    return A.book(Plan=[["", 2025, 2026, 2027], ["Fees", 100, 110, 120], ["Trading", 50, 55, 56], ["Other income", 5, 6, 7], _rows("Income", "={c}2+{c}3+{c}4", "BCD"), ["Staff", -60, -62, -64], ["Loss provisions", -9, -9, -10],
                        _rows("Profit", "={c}5+{c}6+{c}7", "BCD")])


def plan():
    return A.book(Plan=[["", 2025, 2026, 2027, 2028], ["Revenue", 100, *_rows("", "={p}2*(1+Inputs!$B$1)", "CDE")[1:]], _rows("Costs", "=-{c}2*(1-Inputs!$B$2)", "BCDE"), ["Rent", -5, -5, -5, -5], _rows("Result", "=SUM({c}2:{c}4)", "BCDE")],
                  Inputs=INPUTS)


def cases():
    return A.book(Plan=[["", 2025, 2026, 2027], ["Revenue", 100, "=B2*(1+Inputs!$B$5)", "=C2*(1+Inputs!$B$5)"], _rows("EBITDA", "={c}2*0.3", "BCD")],
                  Inputs=[["Case", 1], ["Growth, base", .05], ["Growth, high", .08], ["Growth, low", .01], ["Growth used", "=CHOOSE(B1,B2,B3,B4)"]])


def over_a_hundred():
    """Rates kept as whole numbers and divided in the formula, in the row that uses them, or one step later."""
    return A.book(Plan=[["EUR k", 2025, 2026, 2027], ["Revenue", 100, "=B2*(1+Inputs!$B$1/100)", "=C2*(1+Inputs!$B$1/100)"], _rows("EBITDA", "={c}2*Inputs!$B$2/100", "BCD"), _rows("Tax", "=-{c}3*Inputs!$B$3%", "BCD"), ["Loan", 100, 100, 100],
                        _rows("Interest in cents", "={c}5*Inputs!$B$4", "BCD"), _rows("Interest", "={c}6/100", "BCD")], Inputs=[["Growth (%)", 10], ["EBITDA margin", 30], ["Tax rate", 25], ["Interest rate", 6]])


def rolling():
    """Three months of actuals, then the forecast."""
    return A.book(Forecast=[["", *MONTHS[:6]], ["Orders", 100, 104, 103, *_rows("", "={p}2*1.02", "EFG")[1:]], ["Cost of goods", -60, -61, -63, *_rows("", "=-{c}2*0.6", "EFG")[1:]], ["Wages", -20, -20, -21, *_rows("", "={p}4*1.01", "EFG")[1:]],
                            _rows("Profit", "=SUM({c}2:{c}4)", "BCDEFG")])


def margins():
    """Margins worked out for the actuals and assumed for the forecast: the 16% drives the profit, so no formula belongs there."""
    return A.book(Plan=[["", "H1 2025", "H2 2025", "H1 2026", "H2 2026e", "H1 2027"], ["Sales", 100, 110, 120, 130, 140], ["Profit", 15, 17, 19, "=E2*E4", 22], ["Margin", "=B3/B2", "=C3/C2", "=D3/D2", .16, "=F3/F2"]])


def loan():
    """Drawn in the first year, repaid later; no tax in the first two years."""
    return A.book(Plan=[["", 2026, 2027, 2028, 2029], ["Loan drawn", "=Inputs!$B$1", 0, 0, 0], ["Repayment", 0, *["=-Inputs!$B$1/3"] * 3], ["Closing loan", "=B2+B3", *_rows("", "={p}4+{c}2+{c}3", "CDE")[1:]],
                        ["Interest", "=-Inputs!$B$1*Inputs!$B$2", *_rows("", "=-{p}4*Inputs!$B$2", "CDE")[1:]], ["Profit before tax", 50, 55, 60, 65], ["Tax", 0, 0, "=-D6*Inputs!$B$3", "=-E6*Inputs!$B$3"]], Inputs=[["Loan", 300], ["Interest rate", .06], ["Tax rate", .2]])


def losses():
    """Losses in the first two years, and a tax credit on them."""
    return A.book(Plan=[["", 2025, 2026, 2027, 2028], ["EBIT", -40, -10, 25, 60], _rows("Interest", "=-Inputs!$B$1*Inputs!$B$2", "BCDE"), _rows("Profit before tax", "={c}2+{c}3", "BCDE"), _rows("Tax", "=-{c}4*Inputs!$B$3", "BCDE"),
                        _rows("Net income", "={c}4+{c}5", "BCDE")], Inputs=[["Loan", 100], ["Interest rate", .05], ["Tax rate", .25]])


def one_offs():
    """Rows that change their formula for a reason that stands in the file."""
    return A.book(Shops=[["", 2025, 2026, 2027], ["Shop A", 100, 105, 110], ["Shop B", 50, 52, 55], ["Shop C (opens 2027)", 0, 0, 30], ["Sales", "=B2+B3", "=C2+C3", "=D2+D3+D4"], ["Cash received (one year later)", 90, "=B5*0.95", "=C5*0.95"]],
                  Debt=[["", 2026, 2027, 2028], ["Net debt", 50, 10, -20], ["Interest", "=-B2*0.05", "=-C2*0.05", "=-D2*0.02"], ["EBITDA", 40, 41, 42], ["Closure costs in the above", 6, 2, 1], _rows("Adjusted EBITDA", "={c}4+{c}5", "BCD")])


def grid():
    """A table of a price against a multiple of 8 to 10, and a growth that fades over 9 periods."""
    return A.book(Model=[["", 2026, 2027, 2028], ["EBITDA", 100, 110, 120], ["Implied value per share, WACC against exit EV/EBITDA multiple"], [None, 8, 9, 10], *([w, *_rows("", "=$D$2*{c}$4/(1+$A%d)^3" % r, "BCD")[1:]] for r, w in ((5, .08), (6, .09)))],
                  Path=[["", 2026, 2027, 2028], ["Growth", "=Inputs!$B$2", "=B2-(Inputs!$B$2-Inputs!$B$3)/Inputs!$B$1", "=C2-(Inputs!$B$2-Inputs!$B$3)/Inputs!$B$1"], ["Sales", 100, "=B3*(1+C2)", "=C3*(1+D2)"]],
                  Inputs=[["Fade length of the growth path (periods)", 9], ["Growth", .08], ["Growth at the end", .03]])


def _comment(sheet, cell, text):
    return lambda wb: setattr(wb[sheet][cell], "comment", Comment(text, "Finance"))


def _blue(wb):
    wb["Plan"]["D3"].font = Font(color="FF0000FF")


_COSTS = "=-D2*(1-Inputs!$B$2)"
MORE = {  # name: (workbook, [(sheet, cell, typed)], the formula that belongs in the first of them or None, level, what else is done to it)
    "shop: first forecast year typed": (shop, [("Model", "E6", -70)], "=-E5*Inputs!$B$3", "question"),
    "shop: last forecast year typed": (shop, [("Model", "F6", -70)], "=-F5*Inputs!$B$3", "question"),
    "shop: sign turned": (shop, [("Model", "F6", "=F5*Inputs!$B$3")], "=-F5*Inputs!$B$3"),
    "shop: total starts a row late in the first year": (shop, [("Model", "E5", "=SUM(E3:E4)")], "=SUM(E2:E4)"),
    "shop: growth on the year before last": (shop, [("Model", "F2", "=D2*(1+Inputs!$B$1)")], "=E2*(1+Inputs!$B$1)"),
    "shop: tax of 25": (shop, [("Inputs", "B3", 25)], .25),
    "shop: margin of 30": (shop, [("Inputs", "B2", 30)], .3),
    "two years: total leaves out a line": (two_years, [("Plan", "C6", "=SUM(C4:C5)")], "=SUM(C3:C5)", "question"),
    "machine: receivables of the year before": (machine, [("Plan", "D3", "=C2*30/365")], "=D2*30/365"),
    "machine: growth on the first year twice": (machine, [("Plan", "D2", "=B2*(1+Inputs!$B$1)")], "=C2*(1+Inputs!$B$1)"),
    "machine: one of two signs is wrong": (machine, [("Plan", "D5", "=Inputs!$B$7/5")], "=-Inputs!$B$7/5", "question"),
    "quarters: typed in the middle": (quarters, [("Plan", "D3", -70)], _COSTS),
    "quarters: typed in the last quarter": (quarters, [("Plan", "E3", -70)], "=-E2*(1-Inputs!$B$2)"),
    "quarters: the year misses a quarter": (quarters, [("Plan", "F2", "=SUM(B2:D2)")], "=SUM(B2:E2)"),
    "quarters: total leaves out the rent": (quarters, [("Plan", "C5", "=SUM(C2:C3)")], "=SUM(C2:C4)"),
    "quarters down: the year misses a quarter": (quarters_down, [("Plan", "B6", "=SUM(B2:B4)")], "=SUM(B2:B5)"),
    "quarters down: sign turned in the last": (quarters_down, [("Plan", "C5", "=B5*Inputs!$B$1")], "=-B5*Inputs!$B$1"),
    "quarters down: total leaves out the rent": (quarters_down, [("Plan", "E3", "=SUM(B3:C3)")], "=SUM(B3:D3)"),
    "quarters down: typed in the last": (quarters_down, [("Plan", "B5", 110)], "=B4*(1+Inputs!$B$2)"),
    "months: the year misses December": (months_and_year, [("Plan", "N3", "=SUM(B3:L3)")], "=SUM(B3:M3)"),
    "pounds: interest of 28": (pounds, [("Assumptions", "B2", 28)], .28),
    "pounds: inflation of 60": (pounds, [("Assumptions", "B1", 60)], .6),
    "start-up: one year of growth typed as 11": (start_up, [("Plan", "D2", 11), ("Plan", "C2", .12), ("Plan", "E2", .1)], .11),
    "bank: total leaves out a line in the first year": (bank, [("Plan", "B8", "=B5+B6")], "=B5+B6+B7"),
    "bank: total leaves out a line in the last year": (bank, [("Plan", "D5", "=D2+D3")], "=D2+D3+D4"),
    "bank: staff added in one year": (bank, [("Plan", "C8", "=C5-C6+C7")], "=C5+C6+C7"),
    "cases: growth of 8 in a case that isn't chosen": (cases, [("Inputs", "B3", 8)], .08),
    "plan: typed in the last year": (plan, [("Plan", "E3", -80)], "=-E2*(1-Inputs!$B$2)"),
    "plan: growth typed over": (plan, [("Plan", "D2", 125)], "=C2*(1+Inputs!$B$1)"),
    "plan: the comment is about another line": (plan, [("Plan", "D3", -80)], _COSTS, "fault", _comment("Plan", "D4", "Signed lease")),
    "plan: a comment explains it": (plan, [("Plan", "D3", -80)], _COSTS, "question", _comment("Plan", "D3", "Signed supplier contract")),
    "plan: a note beside it": (plan, [("Plan", "D3", -80), ("Plan", "G3", "2027 costs overridden, signed contract")], _COSTS, "question"),
    "plan: a note on the inputs": (plan, [("Plan", "D3", -80), ("Inputs", "A9", "Costs 2027: manual override, contract")], _COSTS, "question"),
    "plan: blue like an input": (plan, [("Plan", "D3", -80)], _COSTS, "question", _blue),
}
RIGHT = {**{f.__name__: (f, []) for f in (shop, two_years, machine, quarters, quarters_down, months_and_year, pounds, start_up, bank, plan, cases, over_a_hundred, rolling, margins, loan, losses, one_offs, grid)},
         "one more month of actuals": (rolling, [("Forecast", "E2", 108), ("Forecast", "E3", -66), ("Forecast", "E4", -21)]),
         "the sales of a month are booked first": (rolling, [("Forecast", "E2", 108)]),
         "inflation of 120%": (pounds, [("Assumptions", "B1", 1.2)])}


@pytest.fixture(scope="module")
def checked(tmp_path_factory):
    """{name: findings} of all these workbooks: LibreOffice works them out in one go."""
    root = tmp_path_factory.mktemp("more")
    (root / "out").mkdir()
    names = {}
    for k, (name, (make, changes, *more)) in enumerate([*MORE.items(), *RIGHT.items()]):
        wb: Workbook = make()
        for sheet, cell, v in changes:
            wb[sheet][cell] = v
        if len(more) > 2:
            more[2](wb)
        wb.save(root / f"{k}.xlsx")
        names[name] = f"{k}.xlsx"
    subprocess.run([find_soffice(), f"-env:UserInstallation=file://{root}/profile", "--headless", "--convert-to", "xlsx:Calc MS Excel 2007 XML", "--outdir", str(root / "out"), *(str(root / f) for f in names.values())],
                   capture_output=True, check=True, timeout=240)
    out = {}
    for name, f in names.items():
        wb, vals = load_workbook(root / f), load_workbook(root / "out" / f, data_only=True)
        b = Book(wb, vals)
        found = logic.findings(wb, vals, b)
        out[name] = found + shake.findings(b, found)[0]
    return out


@pytest.mark.parametrize("name", MORE)
def test_a_slip_is_found_where_the_row_alone_does_not_show_it(name, checked):
    _, ((sheet, cell, _), *_), repair, *more = MORE[name]
    level = more[0] if more else "fault"
    here = [f for f in A.at(checked[name], sheet, cell) if A.same_formula(A.repaired(f), repair if level == "fault" else None)]      # a question brings no repair
    assert here, A.told(checked[name])
    assert {f["level"] for f in here} == {level}, here


@pytest.mark.parametrize("name", RIGHT)
def test_a_row_that_differs_for_a_reason_raises_nothing(name, checked):
    assert A.told(checked[name]) == []


@pytest.mark.parametrize("name", [n for n, (make, *_) in MORE.items() if make is plan])
def test_the_older_rule_on_typed_numbers_leaves_what_a_note_explains(name):
    """X1 (truth.hardcode_findings) called an override wrong although the file says why it is there."""
    from engines.sheets import truth
    make, changes, _, *more = MORE[name]
    wb = make()
    for sheet, cell, v in changes:
        wb[sheet][cell] = v
    if len(more) > 1:
        more[1](wb)
    assert bool(truth.hardcode_findings(wb, {})) == (not more or more[0] == "fault")


def test_the_older_rule_leaves_an_opening_balance():
    from engines.sheets import truth
    assert truth.hardcode_findings(A.loop_on_purpose(), {}) == []


# ------------------------------------------------------------------------------------------------ one slip, one finding
@pytest.mark.parametrize("trade", list(A.TRADES))
@pytest.mark.parametrize("k", [1, -1])
def test_a_flipped_sign_is_told_once(tmp_path, trade, k):
    plan = A.TRADES[trade]()
    sheet, cell, value, back = plan.slip("sign", k % plan.n)
    found = A.at(A.check(tmp_path, A.plant(plan.wb, (sheet, cell, value))), sheet, cell)
    assert len(found) == 1 and found[0]["fix"]["formula"] == back, A.told(found)


@pytest.mark.parametrize("cells", [("H26",), ("P15",)])
def test_a_figure_typed_over_a_formula_gets_its_formula_back_whatever_its_size(tmp_path, cells):
    wb = A.big(2, 24, 20)
    want = {}
    for n, c in enumerate(cells):
        want[c] = wb["Unit 2"][c].value
        wb["Unit 2"][c] = 12345 + n
    found = A.at(A.check(tmp_path, wb), "Unit 2", *cells)
    assert {f["fix"]["cell"].rpartition("!")[2]: f["fix"].get("formula") for f in found} == want and len(found) == len(cells), A.told(found)


def test_two_months_typed_side_by_side_are_asked_about_without_a_repair(tmp_path):
    wb = A.big(2, 24, 20)
    wb["Unit 2"]["H26"], wb["Unit 2"]["I26"] = 12345, 12346
    found = A.at(A.check(tmp_path, wb), "Unit 2", "H26", "I26")
    assert [(f["level"], f["fix"]) for f in found] and {(f["level"], f["fix"]) for f in found} == {("question", None)}, A.told(found)


def _months(first=(2026, 1), n=12, down=False, per_year=12, miss=False) -> Workbook:
    """Months written as real dates, each year behind its own as a number, and the year as the sum of its months."""
    import datetime as dt
    heads, cols = ["USD m"], []
    for k in range(n):
        y, m = first[0] + (first[1] - 1 + k) // 12, (first[1] - 1 + k) % 12 + 1
        cols.append(len(heads) + 1)
        heads.append(dt.datetime(y, m, 28))
        if m == 12 or k == n - 1:
            heads.append((y, cols))
            cols = []
    at = (lambda r, c: f"{A.L(r)}{c}") if down else (lambda r, c: f"{A.L(c)}{r}")
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for c, h in enumerate(heads, 1):
        ws[at(1, c)] = h[0] if isinstance(h, tuple) else h
    for r, name, start in ((2, "Revenue", 100), (3, "Costs", -60)):
        ws[at(r, 1)] = name
        for c, h in enumerate(heads[1:], 2):
            ws[at(r, c)] = f"=SUM({at(r, h[1][0])}:{at(r, h[1][-1] - (miss and r == 3))})" if isinstance(h, tuple) else start * (1 + c / 100)
    ws[at(4, 1)] = "Profit"
    for c in range(2, len(heads) + 1):
        ws[at(4, c)] = f"={at(2, c)}+{at(3, c)}"
    return wb


@pytest.mark.parametrize("down", [False, True])
@pytest.mark.parametrize("first, n", [((2026, 1), 12), ((2026, 7), 18)])
def test_months_as_real_dates_with_their_year_behind_them(tmp_path, first, n, down):
    assert not A.check(tmp_path, _months(first, n, down)), "a sound plan"
    found = [f for f in A.check(tmp_path, _months(first, n, down, miss=True), "slip.xlsx") if f["level"] == "fault"]
    assert found and all("SUM(" in f["message"] for f in found), A.told(found)


def test_no_rule_calls_a_method_that_is_gone():
    """A rule that breaks is passed over without a word, so the books above don't show it."""
    import ast

    from engines.sheets.logic import Logic
    here = Path(__file__).resolve().parents[1] / "engines" / "sheets"
    nodes = [n for f in here.glob("logic*.py") for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))) if isinstance(n, ast.Attribute)]
    own = [n for n in nodes if isinstance(n.value, ast.Name) and n.value.id == "self"]
    kept = {n.attr for n in own if isinstance(n.ctx, ast.Store)}
    assert {n.attr for n in own if n.attr not in kept and not hasattr(Logic, n.attr)} == set()


def test_a_link_named_after_part_of_its_line_and_another_year_is_asked_about(tmp_path):
    """"FY 2026E EPS" over the 2025 figure of "Diluted EPS (USD)": the name isn't the whole name of the line, so it is a question."""
    wb = A.book(Model=[["USD m", "FY 2025A", "FY 2026E", "FY 2027E"], ["Net income", 40, 46, 53], ["Shares (m)", 20, 20, 20], ["Diluted EPS (USD)", "=B2/B3", "=C2/C3", "=D2/D3"]],
                Valuation=[["FY 2026E EPS", "=Model!B4"], ["Multiple (x)", 20], ["Price (USD)", "=B1*B2"]])
    assert [(f["where"], f["level"]) for f in A.check(tmp_path, wb) if f["where"] == "Valuation!B1"] == [("Valuation!B1", "question")]
