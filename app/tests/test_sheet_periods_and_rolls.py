"""The same column for the same period, what one period closes with the next one opens with, and checks that can fail (31 Dec 2026: nothing stopped
a typed opening balance, a year in two columns, or a check that says ok whatever happens).

Doors: sheet.py of the skill excel-model.
  b.periods([...])                          the periods of every tab, each in its own column from now on
  s.lines([(label, [a value or formula for each period])], title="")          rows over these periods
  s.roll(name, opening, [(label, [a value or formula for each period])])      opening, the moves, closing, and a check of its own
A formula given once as text ("=[Price]*[Units]") names other lines of the same tab and is written for each period; in a roll, [Opening] is the balance
that the period opens with."""
import importlib.util
from pathlib import Path

import pytest
from openpyxl import load_workbook

import build_desk as D
from engines.forge.common import find_soffice

FILE = Path(__file__).resolve().parents[1] / "defaults" / "skills" / "excel-model" / "sheet.py"
spec = importlib.util.spec_from_file_location("sheet", FILE)
K = importlib.util.module_from_spec(spec)
spec.loader.exec_module(K)
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
YEARS = [2026, 2027, 2028, 2029, 2030]


def _row(ws, text) -> list:
    """The five figures of the row whose label holds this text."""
    at = D.find(ws, text)
    assert at is not None, D.words_of(ws)
    return [c for c in ws[at.row] if c.column > at.column and c.value is not None and not (isinstance(c.value, str) and not c.value.startswith("="))][:5]


def _debt(more=()):
    b = K.Book()
    b.periods(YEARS)
    x = b.sheet("Inputs", "Inputs of the loan").inputs([("Opening loan", 1000, "#,##0", "Loan agreement, page 2")])
    s = b.sheet("Debt", "The loan is paid down by 2030", "EGP thousand")
    s.roll("Loan", "=" + x["Opening loan"], [("Drawn", [200, 0, 0, 0, 0]), ("Repaid", [0, -300, -300, -300, -300]), *more])
    return b


@needs_office
def test_a_balance_rolls_over_five_periods(tmp_path):
    b = _debt()
    assert not b.save(tmp_path / "a.xlsx")
    ws, live = D.worked(tmp_path / "a.xlsx")["Debt"], load_workbook(tmp_path / "a.xlsx")["Debt"]
    assert [c.value for c in _row(ws, "Closing")] == [1200, 900, 600, 300, 0] and [c.value for c in _row(ws, "Opening")] == [1000, 1200, 900, 600, 300]
    first, *later = [c.value for c in _row(live, "Opening")]
    assert "Inputs" in first and all(str(v).startswith("=") for v in later), [first, *later]           # no opening is typed again


@needs_office
def test_an_added_move_reaches_the_closing_balance(tmp_path):
    _debt([("Written off", [0, 0, -50, 0, 0])]).save(tmp_path / "a.xlsx")
    assert [c.value for c in _row(D.worked(tmp_path / "a.xlsx")["Debt"], "Closing")] == [1200, 900, 550, 250, -50]


@needs_office
def test_the_check_of_a_balance_can_fail(tmp_path):
    """Somebody types over the opening of 2028: the workbook says so by itself."""
    _debt().save(tmp_path / "a.xlsx")
    found = lambda p: [c.coordinate for c in D.cells(D.worked(p)) if str(c.value) == "check"]
    assert found(tmp_path / "a.xlsx") == []
    wb = load_workbook(tmp_path / "a.xlsx")
    _row(wb["Debt"], "Opening")[2].value = 777
    wb.save(tmp_path / "b.xlsx")
    assert found(tmp_path / "b.xlsx")


def test_a_period_has_one_column_on_every_tab(tmp_path):
    b = _debt()
    b.sheet("Sales", "Sales grow", "EGP thousand").lines([("Units", [10, 11, 12, 13, 14]), ("Price", [5, 5, 6, 6, 7]), ("Sales", "=[Units]*[Price]")], title="A title pushes nothing aside")
    b.save(tmp_path / "a.xlsx")
    wb = load_workbook(tmp_path / "a.xlsx")
    at = {n: {str(c.value): c.column for row in wb[n].iter_rows() for c in row if str(c.value) in map(str, YEARS)} for n in ("Debt", "Sales")}
    assert at["Debt"] == at["Sales"] and list(at["Debt"]) == list(map(str, YEARS)), at
    assert [c.column for c in _row(wb["Sales"], "Units")] == list(at["Sales"].values())


@needs_office
def test_a_line_built_from_other_lines_is_live_in_each_period(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    b.sheet("Sales", "Sales grow", "EGP thousand").lines([("Units", [10, 11, 12, 13, 14]), ("Price", [5, 5, 6, 6, 7]), ("Turnover", "=[Units]*[Price]")])
    b.save(tmp_path / "a.xlsx")
    assert [c.value for c in _row(D.worked(tmp_path / "a.xlsx")["Sales"], "Turnover")] == [50, 55, 72, 78, 98]
    assert all(str(c.value).startswith("=") for c in _row(load_workbook(tmp_path / "a.xlsx")["Sales"], "Turnover"))


@pytest.mark.parametrize("values", [[1, 2, 3], [1, 2, 3, 4, 5, 6]], ids=["too few", "too many"])
def test_a_line_that_does_not_fit_the_periods_is_refused(values):
    b = K.Book()
    b.periods(YEARS)
    with pytest.raises(ValueError, match="Units"):
        b.sheet("Sales", "Sales").lines([("Units", values)])


# --------------------------------------------------------------------------------------------- a check that can't fail
def _checked(tmp_path, a, b_):
    b = K.Book()
    t = b.sheet("Costs", "Costs of the shops", "EGP").table(["Line", "2027"], [["Rent", 1200], ["Wages", 900]], total="Total")
    cell = "=" + t.at("2027", "Total")
    b.sheet("Checks", "Checks").checks([("Costs are complete", {"cell": cell}.get(a, a), {"cell": cell}.get(b_, b_))])
    return "\n".join(b.save(tmp_path / "a.xlsx"))


@pytest.mark.parametrize("a, b", [(505, 505), ("cell", "cell"), ("=505", "=500+5")], ids=["typed on both sides", "the same cell twice", "typed inside formulas"])
def test_a_check_that_can_not_fail_is_named(a, b, tmp_path):
    assert "Costs are complete" in _checked(tmp_path, a, b)


@pytest.mark.parametrize("a, b", [("cell", 2100), (2100, "cell"), ("cell", "=SUM(Costs!B5:B6)")], ids=["a typed ledger figure", "the ledger first", "another way to add"])
def test_a_check_that_can_fail_gets_no_word(a, b, tmp_path):
    assert _checked(tmp_path, a, b) == ""


# ------------------------------------------------------------------------------- three kinds of model, and the audit is quiet
def weekly_cash():
    b = K.Book()
    b.periods([f"Week {n}" for n in range(1, 6)])
    x = b.sheet("Inputs", "Inputs").inputs([("Cash today", 300, "#,##0", "Bank statement of 28 December")])
    b.sheet("Cash", "Cash stays above zero for five weeks", "EGP thousand").roll("Cash", "=" + x["Cash today"], [("Received", [90, 120, 80, 150, 110]), ("Paid", [-140, -100, -130, -90, -120])])
    return b, [250, 270, 220, 280, 270]


def subscriptions():
    b = K.Book()
    b.periods(YEARS)
    x = b.sheet("Inputs", "Inputs").inputs([("Subscribers at the start", 1000, "#,##0", "Billing system, 31 December"), ("Leave each year", 0.1, "0.0%", b.assumption("the rate of the last two years") if hasattr(b, "assumption") else "Assumption")])
    b.sheet("Subscribers", "Subscribers grow", "number").roll("Subscribers", "=" + x["Subscribers at the start"], [("Joined", [300, 300, 300, 300, 300]), ("Left", "=-[Opening]*" + x["Leave each year"])])
    return b, [1200, 1380, 1542, 1687.8, 1819.02]


def loan():
    return _debt(), [1200, 900, 600, 300, 0]


@needs_office
@pytest.mark.parametrize("make", [weekly_cash, subscriptions, loan])
def test_the_audit_finds_nothing_in_a_book_made_this_way(make, tmp_path):
    from engines.sheets import audit
    b, want = make()
    assert not b.save(tmp_path / "a.xlsx")
    wb = D.worked(tmp_path / "a.xlsx")
    assert [c.value for c in _row(wb.worksheets[1], "Closing")] == pytest.approx(want)
    got = audit.report(str(tmp_path / "a.xlsx"))
    assert got["opened"] and not [f for f in got["findings"] if f.get("where")], got["findings"]


# ------------------------------------------------------------------------------------------------ the other ways to write a line
def _plan():
    """Three tabs that read each other, one of them before it is written; a unit beside each line."""
    b = K.Book()
    b.periods(YEARS, units=True)
    x = b.sheet("Inputs", "Inputs").inputs([("Loan", 1000, "#,##0", "Agreement"), ("Rate", 0.1, "0.0%", "Agreement"), ("Growth", 0.05, "0.0%", "Plan")])
    b.sheet("Results", "Profit", "EGP thousand").lines([("Sales", [500, "=[Sales -1]*(1+" + x["Growth"] + ")"], "#,##0"), ("Interest", "=-[Debt!Loan, opening]*" + x["Rate"], "#,##0"), ("Margin", "=1+[Interest]/[Sales]", "0.0%", "%")])
    b.sheet("Debt", "The loan", "EGP thousand").roll("Loan", "=" + x["Loan"], [("Repaid", "=-MIN([Opening],200)")])
    return b


@needs_office
def test_lines_read_the_period_before_and_a_tab_that_comes_later(tmp_path):
    assert not _plan().save(tmp_path / "a.xlsx")
    ws = D.worked(tmp_path / "a.xlsx")["Results"]
    assert [c.value for c in _row(ws, "Sales")] == pytest.approx([500, 525, 551.25, 578.8125, 607.753125]) and [c.value for c in _row(ws, "Interest")] == [-100, -80, -60, -40, -20]
    assert ws["B4"].value == "Unit" and ws["B7"].value == "%" and ws["C7"].number_format == "0.0%"
    wb = load_workbook(tmp_path / "a.xlsx")
    assert wb["Debt"]["B4"].value in (None, "") and wb["Debt"]["C4"].value == "2026"                    # no unit given: no heading for one, the same columns


@pytest.mark.parametrize("line, why", [("=[Prize]*2", "Prize"), ("=[Units -1]*2", "none before"), ("=[Nowhere!Units]", "Nowhere")])
def test_a_name_that_leads_nowhere_is_refused(line, why, tmp_path):
    b = K.Book()
    b.periods(YEARS)
    with pytest.raises((KeyError, ValueError), match=why):
        b.sheet("Sales", "Sales").lines([("Units", [1, 2, 3, 4, 5]), ("Twice", line)])
        b.save(tmp_path / "a.xlsx")


def test_the_first_line_of_the_checks_speaks_for_balances_written_after_it(tmp_path):
    b = K.Book()
    b.periods(YEARS)
    s = b.sheet("Debt", "Loans")
    s.roll("Loan", 100, [("Repaid", [-20] * 5)])
    b.sheet("Checks", "Checks").checks([("Loan is paid", "=" + s.tables[0].at("2030", "Loan, closing"))])
    b.sheet("Cash", "Cash").roll("Cash", 50, [("Paid", [-10] * 5)])
    b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Checks"]
    assert ws["E4"].value == '=IF(AND(COUNTIF(E5:E6,"ok")=ROWS(E5:E6),$E$9="ok"),"ok","check")' and ws["A10"].value.startswith("Cash")


def test_many_weeks_are_no_fault_and_print_with_the_names_of_the_lines(tmp_path):
    b = K.Book()
    b.periods([f"Week {n}" for n in range(1, 53)])
    b.sheet("Cash", "Cash by week").roll("Cash", 900, [("Paid", [-1] * 52)])
    assert not b.save(tmp_path / "a.xlsx")
    ws = load_workbook(tmp_path / "a.xlsx")["Cash"]
    assert ws.page_setup.fitToWidth > 1 and ws.print_title_cols and ws.freeze_panes == "B4"


def test_a_check_through_a_link_to_the_same_cell_is_named(tmp_path):
    b = K.Book()
    t = b.sheet("Costs", "Costs").table(["Line", "2027"], [["Rent", 1200], ["Wages", 900]], total="Total")
    u = b.sheet("Summary", "Summary").table(["Line", "2027"], [["Costs", "=" + t.at("2027", "Total")]])
    b.sheet("Checks", "Checks").checks([("Summary ties", "=" + u.at("2027", "Costs"), "=" + t.at("2027", "Total")), ("Read today", "=TODAY()", 46000)])
    said = "\n".join(b.save(tmp_path / "a.xlsx"))
    assert "Summary ties" in said and "Read today" not in said, said


# ----------------------------------------------------------------------------------- a line over the periods, named in an ordinary table
def _answer(tmp_path, head, *rows, units=False, first=False):
    """What save() says of a table on the sheet Answer beside a model with lines and a balance. first: "sheet" when it stands before the model, "table"
    when it is written before the lines are there too."""
    b = K.Book(small=True)
    b.periods([2026, 2027, 2028], units=units)
    s = b.sheet("Answer", "The answer") if first else None
    s and first == "table" and s.table(head, list(rows))
    m = b.sheet("Model", "The model")
    m.lines([("Units", [10, 11, 12]), ("Price", [5, 6, 7]), ("Sales", "=[Units]*[Price]")])
    m.roll("Loan", 100, [("Repaid", [-10, -10, -10])])
    if first != "table":
        (s or b.sheet("Answer", "The answer")).table(head, list(rows))
    return b.save(tmp_path / "a.xlsx")


@needs_office
@pytest.mark.parametrize("units", [False, True], ids=["plain", "units"])
@pytest.mark.parametrize("first", [False, "sheet", "table"], ids=["behind", "in front", "before the lines"])
def test_a_line_of_another_sheet_can_be_named_in_a_table(first, units, tmp_path):
    """It went into the file as it was, gave #NAME?, and save() was content (31 Dec 2026)."""
    said = _answer(tmp_path, ["Line", "2026", "2027", "2028"], ["Sales", *["=[Model!Sales]"] * 3], ["Twice", "=[2027]*0+[Model!Loan, closing]*2", "=[Model!Sales]-[Model!Sales -1]", "=IF([2027]>0,[Model!Units],0)"], units=units, first=first)
    assert said == []
    ws = D.worked(tmp_path / "a.xlsx")["Answer"]
    assert [c.value for c in _row(ws, "Sales")] == [50, 66, 84] and [c.value for c in _row(ws, "Twice")] == [180, 16, 12]


@needs_office
def test_the_heading_says_the_period_and_not_the_place_of_the_column(tmp_path):
    said = _answer(tmp_path, ["Line", "2028", "2026"], ["Sales", "=[Model!Sales]", "=[Model!Sales]"])
    assert [c.value for c in _row(D.worked(tmp_path / "a.xlsx")["Answer"], "Sales")] == [84, 50] and not [x for x in said if "found" in x]


@pytest.mark.parametrize("head, formula, why", [("2027", "=[Model!Profit]", "no line 'Profit' on Model"), ("2027", "=[Mode!Sales]", "no sheet 'Mode'"), ("Now", "=[Model!Sales]", "is no period"),
                                                ("2026", "=[Model!Sales -1]", "first period"), ("2027", "=[Sales]", "no line 'Sales' on Answer")])
def test_a_name_that_leads_nowhere_is_said(head, formula, why, tmp_path):
    said = _answer(tmp_path, ["Line", head], ["Sales", formula])
    assert len(said) == 1 and "Answer!B4" in said[0] and why in said[0], said


@pytest.mark.parametrize("formula", ["=SUM(Deals[Amount])", "=SUM(Deals[[#All],[Amount]])", "=[Rates.xlsx]Sheet1!A1", "=[1]Sheet1!A1", "='[Rates 2026.xlsx]Sheet 1'!A1", '=IF(A4="[Model!Nothing]",1,2)', "=SUM(Deals[[Paid]:[Amount]])"])
def test_brackets_that_excel_knows_itself_stay(formula, tmp_path):
    said = _answer(tmp_path, ["Line", "2027"], ["Sales", formula])
    assert not [x for x in said if "found" in x] and load_workbook(tmp_path / "a.xlsx")["Answer"]["B4"].value == formula
