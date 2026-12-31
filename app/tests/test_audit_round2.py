"""Round 2 of the review: each kind of slip that was passed over, beside the same book without it, in which nothing may be said. Small books of invented
companies, two or more shapes to a rule, so a rule isn't written for one file. LibreOffice 24.2.7."""
import re

import pytest

import audit_books as A
from audit_books import book
from engines.forge.common import find_soffice
from openpyxl.utils import get_column_letter as L

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
Y5 = [2026, 2027, 2028, 2029, 2030]


def saved(tmp_path, wb, name="model.xlsx"):
    wb.save(tmp_path / name)
    return tmp_path / name


def values(tmp_path, wb):
    from engines.sheets import qa
    return qa.recalc_values(str(saved(tmp_path, wb, "values.xlsx")))


def check(tmp_path, wb):
    """What the end of a turn, the audit and the workbook check read."""
    from engines.sheets import audit
    return audit.points(str(saved(tmp_path, wb)))[0]


def line(label, formula, first=None, n=5, start=2):
    """{c} is its own column, {p} the one before."""
    return [label] + [first if k == 0 and first is not None else formula.format(c=L(start + k), p=L(start + k - 1)) for k in range(n)]


def regions():
    """Total row and total column meet in one cell."""
    rows = [("North", 40, 42, 45, 47), ("South", 31, 30, 33, 35), ("East", 22, 25, 24, 28), ("West", 18, 17, 19, 21)]
    return book(Sales=[["USD k", "Q1", "Q2", "Q3", "Q4", "Year"], *[[n, *v, f"=SUM(B{k}:E{k})"] for k, (n, *v) in enumerate(rows, 2)], ["Total", *[f"=SUM({c}2:{c}5)" for c in "BCDEF"]]])


def returns():
    """Profit over the money put in, worked out alike in every year; cash is there in every year."""
    return book(Return=[["USD m", *Y5], ["Profit", 12, 13, 15, 16, 18], ["Equity", 60, 66, 71, 77, 83], ["Debt", 40, 38, 35, 31, 30], ["Cash", 9, 11, 12, 14, 17],
                        line("Capital", "={c}3+{c}4"), line("Return on capital", "={c}2/{c}6")])


def orders():
    """A list cut in two sums that are added up."""
    rows = [[f"PO-{k}", ["Oak desks", "Lamps", "Chairs", "Shelves", "Screens", "Carpets", "Blinds", "Safes", "Plants", "Bins"][k], 100 + 35 * k] for k in range(10)]
    return book(Orders=[["Order", "Goods", "USD"], *rows], Summary=[["", "USD"], ["First part", "=SUM(Orders!C2:C6)"], ["Second part", "=SUM(Orders!C7:C11)"], ["All orders", "=B2+B3"]])


def loans():
    """An advance on each kind of stock: rates typed as shares of one."""
    rows = [("Fabric", 420, .5), ("Thread", 95, .5), ("Coats", 610, .6), ("Boots", 380, .55), ("Hats", 77, .5)]
    return book(Advance=[["Stock", "USD k", "Advance rate", "Can be borrowed"], *[[n, v, r, f"=B{k}*C{k}"] for k, (n, v, r) in enumerate(rows, 2)], ["Total", "=SUM(B2:B6)", None, "=SUM(D2:D6)"]])


def peers():
    rows = [("Alder", 610, 4100, 88), ("Birch", 322, 2300, 41), ("Cedar", 488, 3350, 60), ("Damson", 275, 1910, 33), ("Elm", 910, 6500, 120)]
    return book(Peers=[["Company", "EBITDA", "Enterprise value", "Net income", "EV / EBITDA", "Price / earnings"], *[[n, e, v, i, f"=C{k}/B{k}", f"=C{k}/D{k}"] for k, (n, e, v, i) in enumerate(rows, 2)],
                       ["Median", None, None, None, "=MEDIAN(E2:E6)", "=MEDIAN(F2:F6)"], ["Lowest", None, None, None, "=MIN(E2:E6)", "=MIN(F2:F6)"], ["Highest", None, None, None, "=MAX(E2:E6)", "=MAX(F2:F6)"]])


def marks():
    """Rows that aren't periods, though their names could be weeks."""
    v = [(7, 8, 6, 9, 5), (6, 6, 8, 7, 9), (9, 8, 8, 6, 7), (5, 7, 9, 8, 8), (8, 9, 7, 7, 6), (6, 5, 8, 9, 9)]
    return book(Marks=[["Student", "Test 1", "Test 2", "Test 3", "Test 4", "Test 5", "Best four"], *[[f"S{k - 1}", *r, f"=(SUM(B{k}:F{k})-MIN(B{k}:F{k}))/4"] for k, r in enumerate(v, 2)]])


def rec():
    """A bank reconciliation: seven lines, and the difference is nil."""
    return book(Rec=[["Harbour account", "USD"], ["Balance in the books", 52100], ["Fees not booked", -40], ["Books, corrected", "=SUM(B2:B3)"], ["Balance at the bank", 53360], ["Cheques not cashed", -1300],
                     ["Bank, corrected", "=SUM(B5:B6)"], ["Difference", "=ROUND(B4-B7,2)"]])


def months():
    m = ["Jan", "Feb", "Mar", "Apr", "May", "Jun"]
    return book(Plan=[["EUR k", *m], ["Sales", 30, 32, 35, 37, 38, 41], line("Costs", "=-{c}2*0.7", n=6), line("Profit", "={c}2+{c}3", n=6)],
                Summary=[["", "EUR k"], ["Sales in March", "=Plan!D2"], ["May sales", "=Plan!F2"], ["Profit, half year", "=SUM(Plan!B4:G4)"]])


RIGHT = [regions, returns, orders, loans, peers, marks, rec, months]


@pytest.mark.parametrize("make", RIGHT, ids=lambda f: f.__name__)
def test_the_book_without_the_slip_gets_no_word(tmp_path, make):
    assert A.told(check(tmp_path, make())) == []


SLIPS = [  # the book, the slip, the cells at which it may be told, the level, the repair
    (regions, ("Sales", "F6", "=SUM(F2:F4)"), ("Sales!F6",), "fault", "=SUM(F2:F5)"),
    (returns, ("Return", "D6", "=D3+D4+D5"), ("Return!D6",), "question", None),
    (loans, ("Advance", "C3", 5), ("Advance!C3",), None, None),
    (marks, ("Marks", "G5", "=(SUM(B5:F5)-MIN(B5:F5))/5"), ("Marks!G5",), "question", None),
    (rec, ("Rec", "B6", -1390), ("Rec!B8",), "question", None),
    (months, ("Summary", "B2", "=Plan!C2"), ("Summary!B2",), "question", None),
    (months, ("Summary", "B3", "=Plan!E2"), ("Summary!B3",), "question", None),
]
# one range against one or two others: the rules for these found one to five slips each in 586 files and are out
TAKEN_OUT = [
    (regions, ("Sales", "F6", "=SUM(B6:D6)"), ("Sales!F6",), "fault", None),
    (orders, ("Summary", "B3", "=SUM(Orders!C6:C11)"), ("Summary!B3", "Summary!B4"), "fault", None),
    (orders, ("Summary", "B3", "=SUM(Orders!C8:C11)"), ("Summary!B3", "Summary!B4"), "question", None),
    (peers, ("Peers", "F7", "=MEDIAN(E2:E6)"), ("Peers!F7",), None, "=MEDIAN(F2:F6)"),
]


@pytest.mark.parametrize("make, slip, where, level, fix", SLIPS, ids=[f"{m.__name__}-{s[1]}-{s[2]}" for m, s, *_ in SLIPS])
def test_the_slip_is_told(tmp_path, make, slip, where, level, fix):
    found = check(tmp_path, A.plant(make(), slip))
    hits = [f for f in found if f["where"] in where]
    assert hits, found
    assert level != "question" or not hits[0]["fix"], hits             # a question brings no repair
    assert level is None or hits[0]["level"] == level, hits
    assert fix is None or A.same_formula((hits[0]["fix"] or {}).get("formula"), fix), hits


@pytest.mark.parametrize("make, slip, where", [t[:3] for t in TAKEN_OUT], ids=[f"{m.__name__}-{s[1]}-{s[2]}" for m, s, *_ in TAKEN_OUT])
def test_what_one_neighbour_shows_is_not_called_wrong(tmp_path, make, slip, where):
    assert [f["message"] for f in check(tmp_path, A.plant(make(), slip)) if f["level"] == "fault"] == []


def test_a_rate_of_another_size_gets_no_figure_from_us(tmp_path):
    """5 beside 0.5: meant is 0.5 or 5%, and nothing in the file says which. "Write 0.05" was wrong."""
    hit = next(f for f in check(tmp_path, A.plant(loans(), ("Advance", "C3", 5))) if f["where"] == "Advance!C3")
    assert (hit["fix"] or {}).get("value") != .05 and "0.05" not in hit["message"], hit


def test_students_are_not_called_weeks(tmp_path):
    hit = next(f for f in check(tmp_path, A.plant(marks(), ("Marks", "G5", "=(SUM(B5:F5)-MIN(B5:F5))/5"))) if f["where"] == "Marks!G5")
    assert "week" not in hit["message"], hit


def test_a_repair_that_breaks_a_check_of_the_file_is_asked_about(tmp_path):
    """The liability ends at nil with the figure in the file. Whoever says the formula is wrong has to answer to that check."""
    from engines.sheets import effect, graph
    from openpyxl import Workbook
    from engines.sheets.shake import Machine
    wb = Workbook()
    ws = wb.active
    ws.title = "Lease"
    for r in [["", *Y5[:3]], ["Opening", 100, "=B4", "=C4"], ["Paid", -40, -40, -20], ["Closing", "=B2+B3", "=C2+C3", "=D2+D3"], ["Check: ends at nil", '=IF(ABS(D4)<0.01,"OK","ERROR")']]:
        ws.append(r)
    b = graph.Book(wb, values(tmp_path, wb))
    say = {"rule": "odd_one", "kind": "", "level": "fault", "where": "Lease!C4", "said": "x", "should": "Use C2-C3", "why": "y", "message": "Lease!C4: x. y. Use C2-C3."}
    out = effect.veto(b, [{**say, "fix": {"cell": "Lease!C4", "formula": "=C2-C3"}}, {**say, "where": "Lease!C2", "fix": {"cell": "Lease!C2", "formula": "=D4"}}], Machine(b))
    assert [f["where"] for f in out] == ["Lease!C4"] and out[0]["level"] == "question" and not out[0]["fix"] and "Lease!B5" in out[0]["message"], out


def test_a_row_of_a_list_goes_by_its_own_name(tmp_path):
    """Holdings were called by their sector, companies by the month their year ends in."""
    from engines.sheets import graph
    rows = [("Alder Bank", "Banks", "Dec", 40, 9), ("Birch Tools", "Industry", "Mar", 22, 7), ("Cedar Bank", "Banks", "Jun", 31, 8), ("Damson Health", "Health", "Sep", 18, 6)]
    wb = book(List=[["Name", "Sector", "Year end", "Shares", "Price", "Market value"], *[[*r, f"=D{k}*E{k}"] for k, r in enumerate(rows, 2)]])
    b = graph.Book(wb, values(tmp_path, wb))
    assert [b.called(b.cells["List", r, 6]) for r in range(2, 6)] == [f"'{n}, Market value'" for n, *_ in rows]


def test_the_effect_leads_with_the_result_that_moves(tmp_path):
    from engines.sheets import audit
    wb = book(Field=[["USD m", *Y5], ["Sales", 50, 60, 55, 40, 30], line("Costs", "=-{c}2*0.4"), line("Free cash flow", "={c}2+{c}3"), ["Discount factor"] + [f"=1/1.1^{k}" for k in range(1, 6)],
                     line("Present value", "={c}4*{c}5"), ["Total net asset value", "=SUM(B6:E6)"], ["Barrels (m)", 31], ["Value per barrel (USD)", "=B7/B8"]])
    text = audit.words(audit.report(saved(tmp_path, wb)))
    lead = next(x for x in text.splitlines() if x.strip().startswith("Effect:"))
    assert re.match(r"\s*Effect: (Value per barrel|Total net asset value)", lead) and "stays" not in lead.split(";")[0], text


def test_the_workbook_check_and_the_audit_read_one_list(tmp_path):
    """"Nothing to put right" stood in the one over a fault that the other had proved."""
    from engines.forge import tools
    good, bad = saved(tmp_path, regions(), "good.xlsx"), saved(tmp_path, A.plant(regions(), ("Sales", "F6", "=SUM(F2:F4)")), "bad.xlsx")
    assert "in the formulas" not in tools.check_workbook(str(good))[0]
    said = tools.check_workbook(str(bad))[0]
    assert "Sales!F6" in said and "to put right in the formulas" in said and "Nothing to put right." not in said, said


def test_a_book_too_large_for_the_time_says_what_was_not_compared(tmp_path, monkeypatch):
    from engines.sheets import audit, logic
    monkeypatch.setattr(logic, "SECONDS", -1)
    found, note, _ = audit.points(str(saved(tmp_path, regions())))
    assert not found and "comparisons were not made" in note, note


def test_no_tool_gives_a_year_to_a_result_below_the_years(tmp_path):
    """"Value per barrel / 2026": the cell stands under the first year by chance."""
    from engines.office_kits import tools
    rows = [["USD m", *Y5], ["Sales", 50, 60, 55, 40, 30], line("Costs", "=-{c}2*0.4"), line("Free cash flow", "={c}2+{c}3"), ["All years together", "=SUM(B4:F4)"]]
    one, two = saved(tmp_path, book(Field=rows), "one.xlsx"), saved(tmp_path, A.plant(book(Field=rows), ("Field", "D2", 58)), "two.xlsx")
    said = tools.excel_diff(str(one), str(two))[0]
    assert "All years together" in said and "All years together / 2026" not in said and "Free cash flow / 2028" in said, said


def bonds(coupon=.0475):
    rows = [("Alder 2030", 4, .0425, 99.1), ("Birch 2031", 5, .051, 101.4), ("Cedar 2033", 7, .036, 93.8), ("Dogwood 2034", 8, coupon, 98.6), ("Elm 2032", 6, .0525, 102.2)]
    return book(Bonds=[["Bond", "Years", "Coupon", "Price", "Yield"], *[[n, y, c, p, f"=RATE(B{k},C{k}*100,-D{k},100)"] for k, (n, y, c, p) in enumerate(rows, 2)], ["Average yield", None, None, None, "=AVERAGE(E2:E6)"]])


def test_a_typed_percentage_behind_an_error_is_the_one_fault(tmp_path):
    """4.75 for 4.75%: the yield is an error, and the advice was to look at signs that were right."""
    assert check(tmp_path, bonds()) == []
    found = check(tmp_path, bonds(4.75))
    assert [(f["where"], f["level"], f["fix"]["value"]) for f in found] == [("Bonds!C5", "fault", .0475)], found
    from engines.sheets import audit
    text = audit.words(audit.report(saved(tmp_path, bonds(4.75))))
    assert "check the signs" not in text and "is above 0" not in text and "Gone with these repairs" in text, text


def test_rate_is_worked_out_as_libreoffice_does(tmp_path):
    from meshpool_harness.xl_eval import XlError, _rate
    ways = [(3, 475, -98.6, 100, 0), (4, 4.25, -99.1, 100, 0), (30, -500, 90000, 0, 0), (12, -90, 1000, 0, 1), (7, 0, -50, 100, 0)]
    vals = values(tmp_path, book(Rates=[["Rate"], *[[f"=RATE({n},{a},{p},{f},{d})"] for n, a, p, f, d in ways]]))["Rates"]
    assert [round(_rate(*w), 9) for w in ways] == [round(vals.cell(k, 1).value, 9) for k in range(2, 7)]
    with pytest.raises(XlError):
        _rate(8, 475, -98.6, 100)


def test_a_figure_added_to_a_formula_is_called_that_and_a_cell_is_named_once(tmp_path):
    hits = [f for f in check(tmp_path, A.plant(returns(), ("Return", "D6", "=D3+D4+5"))) if f["where"] == "Return!D6"]
    assert len(hits) == 1 and hits[0]["kind"] == "figure typed into the formula", hits


def loss_levels():
    """Low and High say how large the losses are, not which case is better; every row is typed to go with them."""
    return book(Loss=[["USD m", "Low", "Base", "High"], ["Default rate", .01, .02, .04], ["Recovery", .6, .5, .4], ["Loans", 900, 900, 900], ["Expected loss", *[f"={c}4*{c}2*(1-{c}3)" for c in "BCD"]], ["Capital", 60, 60, 60], ["Left after losses", *[f"={c}6-{c}5" for c in "BCD"]]])


def numbered():
    """The last number of the list is also how many there are."""
    return book(Visits=[["Mean score", "=AVERAGE(C5:C16)"], ["Share seen", "=COUNT(C5:C16)/12"], [], ["No", "Shop", "Score"], *[[k, f"Shop {k}", 6 + k % 4] for k in range(1, 13)]])


def falling_due():
    return book(Debt=[["USD m", "Total", *range(2026, 2031)], ["Bank debt", "=SUM(C2:G2)", 91, 88, 583, 679, 22], ["Leases", "=SUM(C3:G3)", 20, 19, 18, 17, 16], ["Falling due", *[f"=SUM({c}2:{c}3)" for c in "BCDEFG"]],
                      ["Cash and undrawn lines", 920], ["Falling due so far", None, *[f"=SUM($C$4:{c}4)" for c in "CDEFG"]]])


def members(order=(0, 1, 2, 3)):
    """The half year opens with January and closes with June; what comes and goes is added up."""
    c, at = "BCDEFG", {k: n for n, k in enumerate(order, 2)}
    rows = [["Members, opening", 1200, *[f"={p}{at[3]}" for p in c[:5]], f"=B{at[0]}"], ["Joined", 90, 85, 97, 88, 91, 79, f"=SUM(B{at[1]}:G{at[1]})"],
            ["Left", *[f"=-{k}{at[0]}*0.04" for k in c], f"=SUM(B{at[2]}:G{at[2]})"], ["Members, closing", *[f"={k}{at[0]}+{k}{at[1]}+{k}{at[2]}" for k in c], f"=G{at[3]}"]]
    return book(Months=[["People", "Jan 2026", "Feb 2026", "Mar 2026", "Apr 2026", "May 2026", "Jun 2026", "Half year"], *[rows[k] for k in order]])


def members_closing_first():
    return members((3, 0, 1, 2))


def equity():
    """The money multiple divides by the first year, so its sum starts in the second."""
    return book(Cash=[["USD k", *range(2025, 2031)], ["Equity cash flow", -21000, 1200, 1400, 1500, 1700, 34000]], Returns=[["IRR", "=IRR(Cash!B2:G2)"], ["Equity multiple", "=SUM(Cash!C2:G2)/-Cash!B2"], ["Profit", "=SUM(Cash!B2:G2)"]])


@pytest.mark.parametrize("make", [equity, loss_levels, numbered, falling_due, members, members_closing_first], ids=lambda f: f.__name__)
def test_no_needless_question(tmp_path, make):
    assert A.told(check(tmp_path, make())) == []


def test_a_circle_under_iferror_is_told_and_one_a_switch_keeps_open_is_not(tmp_path):
    """The workbook check drops a circle that shows figures, for the switch at 0. IFERROR shows figures over a circle as well, and that one is real."""
    from engines.forge.validate_xlsx import validate
    from engines.sheets import audit

    def rules(make):
        p = saved(tmp_path, make)
        return "Circular reference" in str(validate(str(p))), [f["where"] for f in audit.report(str(p))["findings"] if f["level"] == "fault"]

    def loan(interest):
        return book(Loan=[["USD", "Year"], ["Switch", 0], ["Debt", 100], ["Interest", interest], ["Cash", "=IFERROR(B3-B4,0)"], ["Average", "=IFERROR((B3+B5)/2,0)"], ["Twice", "=B6*2"]])
    assert rules(loan("=IFERROR(B6*0.05,0)")) == (True, ["Loan!B4"])
    assert rules(loan("=IF(B2=1,B6,B3)*0.05")) == (False, [])


def test_a_title_over_the_results_is_not_taken_for_one(tmp_path):
    def summary(first):
        return book(Model=[["USD", 2026, 2027], ["Sales", 100, "=B2*1.1"], ["Net", "=B2*0.2", "=C2*0.2"]], Summary=[[first, None], ["Sales 2027", "=Model!C2"], ["Net 2026", "=Model!B3"]])
    assert [check(tmp_path, summary(t)) for t in ("Net 2027", "Net over two years", "Sold at the end of 2027, on the sales of the year after")] == [[], [], []]


def test_an_input_with_its_source_or_a_limit_is_there_to_be_read(tmp_path):
    def inputs(last, source):
        return book(Inputs=[["Item", "Value", "Unit", "Source"], ["Sales", 100, "USD k", "Accounts"], ["Growth", .05, "a year", "Order book"], ["Margin", .3, "of sales", "Accounts"], [last, .04, "of sales", source]],
                    Model=[["USD k", 2026, 2027, 2028], ["Sales", "=Inputs!B2", "=B2*(1+Inputs!$B$3)", "=C2*(1+Inputs!$B$3)"], ["Profit", *[f"={c}2*Inputs!$B$4" for c in "BCD"]]])
    where = [[f["where"] for f in check(tmp_path, inputs(*a))] for a in (("Risk-free rate", "Treasury"), ("Minimum margin", None), ("Stock lost", None))]
    assert where == [[], [], []]                                   # three figures that are read are too few to say that the fourth should be


def test_a_line_that_every_total_leaves_out_and_nothing_reads_is_asked_about(tmp_path):
    def plan(name, *more):
        c = "BCDE"
        return book(Plan=[["USD k", 2026, 2027, 2028, 2029], ["Operating profit", 50, 60, 70, 80], ["Tax", *[f"=-{k}2*0.25" for k in c]], ["Sale of the site", 0, 0, 0, 300], [name, *[f"=SUM({k}2:{k}3)" for k in c]], *more])
    assert [(f["where"], f["level"], f["fix"]) for f in check(tmp_path, plan("Cash flow"))] == [("Plan!E5", "question", None)]
    assert check(tmp_path, plan("Cash flow excluding the sale of the site")) == []
    fees = book(Assets=[["USD m", 2024, 2025, 2026], ["Bonds", 50, 60, 70], ["Shares", 80, 85, 95], ["Money market, no fee", 9, 8, 11], ["Assets that earn a fee", *[f"=SUM({k}2:{k}3)" for k in "BCD"]], ["Fee", *[f"={k}5*0.01" for k in "BCD"]]])
    assert check(tmp_path, fees) == []
    assert check(tmp_path, plan("Cash flow", ["Cash with the sale", *[f"={k}5+{k}4" for k in "BCDE"]])) == []
