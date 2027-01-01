"""Right workbooks that were still told of a fault on 31 December 2026, and beside each the real slip of its kind, which has to be found."""
import openpyxl
import pytest
from openpyxl.comments import Comment

from engines.forge.common import find_soffice
from engines.sheets import audit
from meshpool_harness import office_finish

pytestmark = pytest.mark.skipif(not find_soffice(), reason="needs LibreOffice")


def book(**sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for name, cells in sheets.items():
        ws = wb.create_sheet(name.replace("_", " "))
        for k, v in cells.items():
            ws[k] = v
    return wb


def rows(first, *lines):
    return {f"{openpyxl.utils.get_column_letter(c)}{r}": v for r, line in enumerate(lines, first) for c, v in enumerate(line, 1) if v is not None}


def told(tmp_path, wb):
    """[(rule, cell, level, fix)] of the audit; the gate at the end of the turn may say no more faults than it."""
    p = tmp_path / "b.xlsx"
    wb.save(p)
    got = [(f["rule"], f["where"], f["level"], f["fix"]) for f in audit.report(str(p))["findings"]]
    gate = office_finish.check_file(tmp_path, p.name, request="a workbook")
    assert not gate["error"], gate["error"]
    fails = {x["rule"] for x in gate["fails"] if x["rule"].startswith(("logic:", "X3")) and x["rule"] != "logic:not_moved"}       # no finding: a formula that can't be worked out here
    assert fails <= {"X3"} | {f"logic:{r}" for r, _, level, _ in got if level == "fault"} and ("X3" not in fails or any(r in ("balance", "not_equal") for r, *_ in got)), gate["fails"]
    return got


def faults(got):
    return [(r, w) for r, w, level, _ in got if level == "fault"]


# ---------------------------------------------------------------- a part of a list that takes another figure
def parts_of_a_group(slip=None):
    names = ("Pumps", "Valves", "Cables", "Smart meters", "Central costs")
    i = rows(4, ("Part", "Revenue", "EBITDA", "Multiple"), *zip(names, (320, 140, 210, 46, 12), (48.2, 19.5, 31.4, -5.1, -6.2), (8.5, 8, 7.5, 1.4, 7)))
    lines = [(n, f"=Inputs!$C${r}", "Revenue" if r == 8 else "EBITDA", "=Inputs!$B$8" if r == 8 else f"=B{r}", f"=Inputs!$D${r}", f"=D{r}*E{r}") for r, n in enumerate(names, 5)]
    s = rows(4, ("Part", "Group EBITDA", "Valued on", "Amount valued", "Multiple", "Enterprise value"), *lines, ("Enterprise value", None, None, None, None, "=SUM(F5:F9)"))
    return book(Inputs=i, SOTP=s | (slip or {}))


def test_a_part_valued_on_another_figure_is_no_slipped_reference(tmp_path):
    got = told(tmp_path, parts_of_a_group())
    assert faults(got) == [] and all(fix is None for *_, fix in got), got


@pytest.mark.parametrize("cell, slip", [("D6", {"D6": "=B7", "D8": "=B8"}), ("F6", {"F6": "=D6*E5"})])
def test_a_reference_one_cell_away_is_still_found(cell, slip, tmp_path):
    got = told(tmp_path, parts_of_a_group(slip))
    assert ("odd_one", f"SOTP!{cell}") in faults(got) or ("odd_row", f"SOTP!{cell}") in faults(got), got


# ---------------------------------------------------------------- a unit cell that the row works with
GIVEN = [("Media", 612, "GBP thousand"), ("Agency", 455, "GBP thousand"), ("Tools", 290, "GBP thousand"), ("Content", 84, "GBP thousand"), ("Events", 168100, "GBP"), ("Staff", 148200, "GBP")]


def costs(total):
    lines = [(n, v, u, f'=IF(C{r}="GBP thousand",B{r}*1000,B{r})', f"=D{r}/D$11") for r, (n, v, u) in enumerate(GIVEN, 5)]
    return book(CAC=rows(4, ("Line", "Amount as given", "Unit as given", "All, GBP", "Share"), *lines, ("Total", None, None, total)))


def test_a_formula_that_reads_the_unit_beside_it_is_in_the_unit_of_its_column(tmp_path):
    assert faults(told(tmp_path, costs("=SUM(D5:D10)"))) == []


def test_the_figures_as_given_are_still_in_two_units(tmp_path):
    assert ("scale", "CAC!D11") in faults(told(tmp_path, costs("=SUM(B5:B10)")))


# ---------------------------------------------------------------- a subtraction on a sheet called a check
def targets(change="Change in EV", result=None):
    w = rows(4, ("Target", "Currency", "As reported", "Database", "Synergies in the database figure"), ("Alder", "EUR", 34.2, 34.2, "=D5-C5"), ("Birch", "EUR", 18.6, 18.6, "=D6-C6"), ("Cedar", "USD", 21, 26.4, "=D7-C7"))
    w |= rows(14, ("Target", "Multiple", "Price", "Implied EV used", "Implied EV on database", change, "Result" if result else None),
              *[(n, m, 250, f"=C{q}*B{r}", f"=D{q}*B{r}-{less}" if less else f"=D{r}", f"=E{r}-D{r}", result and result.format(r=r)) for r, (n, q, m, less) in enumerate((("Alder", 5, 8.1, 1.38), ("Birch", 6, 7.4, 12.3), ("Cedar", 7, 7.9, 0)), 15)])
    return book(EBITDA_check=w)


def test_a_difference_is_no_check_because_the_sheet_is_called_one(tmp_path):
    assert faults(told(tmp_path, targets())) == []


@pytest.mark.parametrize("change, result", [("Check", None), ("Change in EV", '=IF(F{r}=0,"ok","look")'), ("Change in EV", '=IF(ABS(F{r})<0.01,"ok","look")')])
def test_a_difference_that_the_sheet_wants_to_be_nil_is_a_check(change, result, tmp_path):
    assert {("check_fails", "EBITDA check!F15"), ("check_fails", "EBITDA check!F16")} <= set(faults(told(tmp_path, targets(change, result))))


def test_a_figure_inside_a_check_or_a_guard_is_no_check(tmp_path):
    lines = [("Income", 100, 110, 121), ("Costs", 60, 62, 66), ("Free cash", "=B2-B3", "=C2-C3", "=D2-D3"), ("Share of income", "=IF(B4=0,0,B4/B2)", "=IF(C4=0,0,C4/C2)", "=IF(D4=0,0,D4/D2)")]
    wb = book(Plan=rows(1, ("EUR", 2026, 2027, 2028), *lines), Checks=rows(1, ("Check", "Result"), ("Free cash adds up", "=ABS(SUM(Plan!B4:D4)-(SUM(Plan!B2:D2)-SUM(Plan!B3:D3)))<0.01"),
              ("The last year", '=IF(ABS(Plan!D4-(Plan!D2-Plan!D3))<0.01,"ok","look")')))
    assert faults(told(tmp_path, wb)) == []


# ---------------------------------------------------------------- a check that fails and that the workbook speaks of
def reconciliation(note=None, comment=False):
    lines = [("Bank", 100, 100), ("Stock", 250, 262), ("Customers", 80, 80)]
    w = rows(1, ("Check", "Ledger", "Count", "Difference", "Result"), *[(n, a, c, f"=B{r}-C{r}", f'=IF(ABS(D{r})<0.01,"ok","look")') for r, (n, a, c) in enumerate(lines, 2)])
    wb = book(Checks=w | (note or {}))
    if comment:
        wb["Checks"]["D3"].comment = Comment("Twelve items were found on 3 January and are booked then.", "A. Clerk")
    return wb


@pytest.mark.parametrize("how", [{"note": {"F3": "Twelve items were found on 3 January"}}, {"comment": True}])
def test_a_failing_check_that_the_file_explains_is_told_as_it_is(how, tmp_path):
    p = tmp_path / "b.xlsx"
    reconciliation(**how).save(p)
    got = [f for f in audit.report(str(p))["findings"] if f["rule"] == "check_fails"]
    assert [(f["where"], f["level"]) for f in got] == [("Checks!D3", "question")], got
    assert "12" in got[0]["message"] and "Twelve items were found" in got[0]["message"] and "Find the figure" not in got[0]["message"], got


@pytest.mark.parametrize("note", [{}, {f"F{r}": "What the ledger says against what was counted" for r in (2, 3, 4)}])
def test_a_failing_check_that_nothing_explains_is_a_fault(note, tmp_path):
    assert ("check_fails", "Checks!D3") in faults(told(tmp_path, reconciliation(note)))


# ---------------------------------------------------------------- a number under a heading that is no amount
def contents():
    return book(Contents=rows(1, ("Contents", "Page"), ("Income statement", 3), ("Total assets", 4), ("Total liabilities", 5), ("Total equity", 6), ("Total liabilities and equity", 8)),
                Balance=balance()["Balance"])


def balance(head=None, numbers=(None,) * 4, liabilities=4440, change=False):
    lines = [("EUR k", head, 2026, 2025), ("Fixed assets", None, 7300, 7400), ("Cash", None, 640, 410), ("Total assets", numbers[0], "=C2+C3", "=D2+D3"),
             ("Total liabilities", numbers[1], liabilities, 4610), ("Total equity", numbers[2], 3500, 3200), ("Total liabilities and equity", numbers[3], "=C5+C6", "=D5+D6")]
    return {"Balance": rows(1, *[(*x, ("Change" if r == 1 else f"=C{r}/D{r}-1") if change else None) for r, x in enumerate(lines, 1)])}


@pytest.mark.parametrize("make", [contents, lambda: book(**balance("Note", (9, 14, 16, 17))), lambda: book(**balance("Anhang", (4, 5, 6, 8))), lambda: book(**balance(None, (4, 5, 6, 8))), lambda: book(**balance(change=True))],
                         ids=["contents", "notes", "notes in German", "no heading", "change"])
def test_numbers_that_are_no_amounts_need_not_balance(make, tmp_path):
    assert told(tmp_path, make()) == []


def test_a_balance_that_is_off_is_still_told_beside_note_numbers(tmp_path):
    assert faults(told(tmp_path, book(**balance("Note", (9, 14, 16, 17), liabilities=4400)))) != []


# ---------------------------------------------------------------- the tolerance of a check
def with_tolerance(limit, inputs=()):
    i = rows(1, ("Input", "Value", "Source"), ("Growth", .08, "Board plan"), ("Cost share", .62, "Board plan"), ("Tax rate", .25, "Tax law"), ("Price per unit", 14.5, "Price list"), ("Units, first year", 12000, "Order book"), *inputs)
    m = rows(1, ("EUR", 2026, 2027, 2028), ("Units", "=Inputs!B6", "=B2*(1+Inputs!$B$2)", "=C2*(1+Inputs!$B$2)"), *[(n, *[f.format(c=c) for c in "BCD"]) for n, f in (
        ("Revenue", "={c}2*Inputs!$B$5"), ("Costs", "={c}3*Inputs!$B$3"), ("Profit before tax", "={c}3-{c}4"), ("Tax", "={c}5*Inputs!$B$4"), ("Net profit", "={c}5-{c}6"), ("Messages", "={c}2*Prices!$B$2"))])
    c = rows(1, ("Check", "Found", "Should be", "Difference", "Status"), *[(n, a, b, f"=B{r}-C{r}", f'=IF(ABS(D{r})<{limit},"ok","look")') for r, (n, a, b) in enumerate((
        ("Net profit, first year", "=Model!B7", "=Model!B3-Model!B4-Model!B6"), ("Tax is a share of profit", "=Model!C6", "=Model!C5*Inputs!B4"), ("Costs", "=Model!D3-Model!D5", "=Model!D4")), 2)])
    return book(Inputs=i, Model=m, Prices=rows(1, ("Item", "EUR", "Source"), ("Price per message", .01, "Price list")), Checks=c)


def test_a_tolerance_has_nothing_to_do_with_a_price_of_the_same_size(tmp_path):
    assert told(tmp_path, with_tolerance("0.01")) == []


def test_a_tolerance_kept_as_an_input_makes_nothing_fit(tmp_path):
    assert told(tmp_path, with_tolerance("Inputs!$B$7", [("Tolerance of the checks", .01, "Rounding")])) == []


# ---------------------------------------------------------------- an input that says it is there to be read
@pytest.mark.parametrize("note", ["Club list (for information)", "Liste des clubs (pour information)"])
def test_an_input_for_information_is_not_asked_about(note, tmp_path):
    assert told(tmp_path, with_tolerance("0.01", [("Clubs", 14, note)])) == []


def test_an_input_that_nothing_uses_is_still_asked_about(tmp_path):
    assert [(r, w, level) for r, w, level, _ in told(tmp_path, with_tolerance("0.01", [("Clubs", 14, "Club list")]))] == [("dead_input", "Inputs!B7", "question")]


# ---------------------------------------------------------------- a check that shows which formula is wrong
ROLLS = "=ABS(Model!D3-Model!C3*(1+Model!D2))<0.01"


def grown(factor="", check=ROLLS):
    m = rows(1, ("EUR", 2026, 2027, 2028, 2029, 2030), ("Growth", None, .05, .05, .05, .05), ("Revenue", 1000, "=B3*(1+C2)", f"=C3*(1+D2){factor}", "=D3*(1+E2)", "=E3*(1+F2)"),
             ("Costs", *[f"={c}3*0.6" for c in "BCDEF"]), ("Profit", *[f"={c}3-{c}4" for c in "BCDEF"]))
    return book(Model=m, Checks=rows(1, ("Check", "Holds"), ("Revenue 2028 is that of 2027 with its growth", check)))


def test_a_check_that_holds_without_the_odd_formula_proves_it_wrong(tmp_path):
    assert told(tmp_path, grown("*1.02")) == [("odd_one", "Model!D3", "fault", {"cell": "Model!D3", "formula": "=C3*(1+D2)"})]


def test_an_odd_formula_that_does_not_explain_the_check_stays_a_question(tmp_path):
    got = told(tmp_path, grown("*1.02", ROLLS.replace("D2", "D2+0.01")))
    assert [(r, w, level, fix) for r, w, level, fix in got if r == "odd_one"] == [("odd_one", "Model!D3", "question", None)] and ("check_fails", "Checks!B2") in faults(got), got


def test_a_check_of_the_last_year_does_not_prove_that_a_step_before_it_was_not_meant(tmp_path):
    got = told(tmp_path, grown("*1.02", "=ABS(Model!F3-Model!B3*(1+Model!C2)*(1+Model!D2)*(1+Model!E2)*(1+Model!F2))<0.01"))
    assert ("check_fails", "Checks!B2") in faults(got) and ("odd_one", "Model!D3", "question", None) in got, got


def test_an_odd_formula_that_no_check_speaks_against_stays_a_question(tmp_path):
    assert [(r, w, level, fix) for r, w, level, fix in told(tmp_path, grown("*1.02", "=ABS(SUM(Model!B5:F5)-(SUM(Model!B3:F3)-SUM(Model!B4:F4)))<0.01"))] == [("odd_one", "Model!D3", "question", None)]


# ---------------------------------------------------------------- error values, and what this LibreOffice doesn't know
SALES = rows(1, ("Region", "Sales"), ("North", 10), ("South", 20), ("North", 35), ("East", 5))
LOOK = '=_xlfn.XLOOKUP("South",Data!A2:A5,Data!B2:B5)'


def at_the_end(tmp_path, *lines):
    """What the audit and the gate say of errors in a new workbook: [(cell, message)], [message], and what was not checked."""
    p = tmp_path / "new.xlsx"
    book(Data=SALES, Model=rows(1, ("Measure", "Value"), *lines)).save(p)
    got = audit.report(str(p))
    gate = office_finish.check_file(tmp_path, p.name, request="Build a model in Excel", new=True)
    assert not gate["error"], gate["error"]
    return [(f["where"], f["message"]) for f in got["findings"] if f["rule"] == "error_value"], [x["message"] for x in gate["fails"] if x["rule"] in ("X5", "logic:error_value")], " ".join([*gate["unchecked"], *(q["what"] for q in got["not_checked"])])


def test_a_circle_hides_no_other_error(tmp_path):
    found, gate, _ = at_the_end(tmp_path, ("Total", "=SUM(Data!B2:B5)"), ("Loop", "=B4+1"), ("Loop back", "=B3*2"), ("Lost", "=#REF!*2"), ("After the loop", "=B4+B2"), ("Average", "=B2/Data!C9"))
    assert sorted(w for w, _ in found) == ["Model!B5", "Model!B7"], found
    assert len(gate) == 2 and any("Model!B5" in m and "#REF!" in m for m in gate) and any("Model!B7" in m and "#DIV/0!" in m for m in gate), gate


@pytest.mark.parametrize("bare, right", [
    ('=MAXIFS(Data!B2:B5,Data!A2:A5,"North")', '=_xlfn.MAXIFS(Data!B2:B5,Data!A2:A5,"North")'), ('=XLOOKUP("South",Data!A2:A5,Data!B2:B5)', LOOK),
    ("=SUM(FILTER(Data!B2:B5,Data!B2:B5>9))", "=SUM(_xlfn._xlws.FILTER(Data!B2:B5,Data!B2:B5>9))"), ("=LET(x,2,x+1)", "_xlfn.LET(...)")])
def test_a_function_without_its_prefix_is_an_error(bare, right, tmp_path):
    found, gate, no = at_the_end(tmp_path, ("Total", "=SUM(Data!B2:B5)"), ("Measured", bare), ("Share", "=B3/B2"), ("Rest", "=B2-B3"))
    assert [w for w, _ in found] == ["Model!B3"] and right in found[0][1] and "doesn't know" not in no, (found, no)
    assert len(gate) == 1 and right in gate[0], gate


def test_a_function_that_only_this_libreoffice_lacks_is_no_fault(tmp_path):
    found, gate, no = at_the_end(tmp_path, ("Total", "=SUM(Data!B2:B5)"), ("Look up", LOOK), ("Share", "=B3/B2"), ("Rest", "=B2-B3"))
    if "XLOOKUP" in no:                                            # a LibreOffice from 24.8 on works it out
        assert "doesn't know XLOOKUP" in no
    assert found == [] and gate == [], (found, gate)


def test_a_function_that_excel_does_not_have_is_told_in_a_new_workbook(tmp_path):
    _, gate, _ = at_the_end(tmp_path, ("Total", "=SUM(Data!B2:B5)"), ("Price", '=BDP("x")'), ("Share", "=B3/B2"), ("Rest", "=B2-B3"))
    assert len(gate) == 1 and "#NAME?" in gate[0], gate


# ---------------------------------------------------------------- the list of the second machine, 31 December 2026
YEARS = (2026, 2027, 2028, 2029)


def across(f, columns="BCDE"):
    return [f.replace("#", c) for c in columns]


def loans(*lines, total="=#2+#3", at=5):
    return book(Returns=rows(1, ("USD thousand", *YEARS), ("Senior loan", 800, 700, 600, 500), ("Second loan", 200, 180, 160, 140), *lines, ("Total borrowings", *across(total)),
                             ("Business value", 1500, 1600, 1700, 1800), ("Equity value", *across(f"=#{at + 1}-#{at}"))))


@pytest.mark.parametrize("wb", [
    loans(("Interest paid", 60, 55, 48, 40)),
    loans(("Repaid in the year", 100, 120, 120, 120)),
    loans(("Undrawn facility", 300, 300, 250, 250)),
    loans(("Arrangement fee", *across("=#2*0.02"))),
    book(Plan=rows(1, ("EUR", *YEARS), ("Rent", 40, 41, 42, 43), ("Bad debts, shown under other income", 5, 6, 5, 7), ("Wages", 90, 92, 95, 97), ("Total running costs", *across("=#2+#4")))),
    book(North=rows(1, ("EUR", *YEARS), ("Sales", 10, 11, 12, 13), ("Costs", 6, 7, 7, 8)), South=rows(1, ("EUR", *YEARS), ("Sales", 20, 21, 22, 23), ("Costs", 12, 13, 14, 15)),
         West=rows(1, ("EUR", *YEARS), ("Sales", 5, 6, 6, 7), ("Costs", 4, 4, 4, 5)), Group=rows(1, ("EUR", *YEARS), ("Sales", *across("=North!#2+South!#2")), ("Costs", *across("=North!#3+South!#3"))))],
    ids=["interest", "repaid", "undrawn", "a fee on a loan", "a line of another kind", "a company that is not consolidated"])
def test_a_line_that_a_total_leaves_out_is_no_fault(wb, tmp_path):
    got = told(tmp_path, wb)
    assert faults(got) == [] and all(fix is None for *_, fix in got), got


def cash(label="Cash at the start of the year", end="Cash at the end of the year", first=100):
    return book(Balance=rows(1, ("EUR thousand", *YEARS), ("Sales", 900, 950, 990, 1000), ("Cash", *across("=Flow!#5"))),
                Flow=rows(1, ("EUR thousand", *YEARS), ("Sales", *across("=Balance!#2")), ("Costs", -720, -760, -792, -800), (label, first, *across("=Balance!#3", "BCD")), (end, *across("=SUM(#2:#4)"))))


def paid_later(label, source):
    return book(Income=rows(1, ("EUR thousand", *YEARS), (source, 50, 55, 60, 66), ("Interest", 5, 5, 4, 4)),
                Flow=rows(1, ("EUR thousand", *YEARS), ("Receipts", 300, 320, 340, 360), (label, 40, *across("=Income!#2", "BCD")), ("Left", *across("=#2-#3"))))


@pytest.mark.parametrize("wb", [cash(), cash("Bank and cash carried in", "Bank and cash carried out"), paid_later("Tax paid", "Tax charge"), paid_later("Dividends", "Net income")],
                         ids=["cash at the start", "carried in", "tax paid a year later", "dividends of the year before"])
def test_a_figure_of_the_year_before_is_no_wrong_period_where_it_has_to_be_that_one(wb, tmp_path):
    assert faults(told(tmp_path, wb)) == []


def test_a_row_that_takes_the_year_after_is_still_found(tmp_path):
    wb = paid_later("Tax", "Tax charge")
    for c, d in zip("BCD", "CDE"):
        wb["Flow"][f"{c}3"] = f"=Income!{d}2"
    wb["Flow"]["E3"] = 66
    assert ("wrong_period", "Flow!B3") in faults(told(tmp_path, wb))


@pytest.mark.parametrize("wb", [
    book(Plan=rows(1, ("Case", 1), ("Growth", "=OFFSET(B2,$B$1,0)", "=OFFSET(C2,$B$1,0)"), ("Base", .03, .04), ("Low", .01, .02), ("Sales", "=100*(1+B2)", "=B5*(1+C2)"))),
    book(Costs=rows(1, ("Cost", "EUR"), ("Rent", 40), ("Wages", 90), ("Power", 12), ("Total", "=SUM(B2:OFFSET(B5,-1,0))"))),
    book(List=rows(1, ("Line", "Item", "EUR"), ("=ROW(A2)-1", "Rent", 40), ("=ROW(A3)-1", "Wages", 90), ("=ROW(A4)-1", "Power", 12), ("Total", None, "=SUM(C2:C4)"))),
    book(Plan=rows(1, ("Month", "=COLUMNS($B$1:B1)", "=COLUMNS($B$1:C1)", "=COLUMNS($B$1:D1)"), ("Sales", 5, 6, 7), ("So far", "=SUM($B2:B2)", "=SUM($B2:C2)", "=SUM($B2:D2)")))],
    ids=["a case chosen by its distance", "a total that grows with its list", "a line number", "a month number"])
def test_a_formula_that_names_its_own_cell_for_the_place_is_no_circle(wb, tmp_path):
    assert faults(told(tmp_path, wb)) == []


def test_a_formula_that_takes_its_own_figure_is_still_a_circle(tmp_path):
    got = told(tmp_path, book(Costs=rows(1, ("Cost", "EUR"), ("Rent", 40), ("Wages", 90), ("Power", 12), ("Total", "=SUM(B2:OFFSET(B5,0,0))+B5"))))
    assert [r for r, _ in faults(got)] in (["circle"], ["circular"]), got


def prices(first=5, *more, typed="#N/A"):
    return rows(1, ("Day", "Price", "Average", *[h for h, _ in more]), *[(n - 1, 9 + n, typed, *[f.replace("#", str(n)) for _, f in more]) for n in range(2, 2 + first - 1)],
                *[(n - 1, 9 + n, f"=AVERAGE(B{n - 3}:B{n})", *[f.replace("#", str(n)) for _, f in more]) for n in range(1 + first, 13)])


@pytest.mark.parametrize("wb", [
    book(Prices=prices()), book(Prices=prices(5, ("Above", "=B#-C#"))), book(Prices=prices(5, ("Above", "=B#-C#"), ("In per cent", "=D#/C#"))),
    book(Rates=rows(1, ("Month", "Jan", "Feb", "Mar", "Apr", "May"), ("Visitors", 40, 44, 41, 47, 52), ("Average of three", "#N/A", "#N/A", "=AVERAGE(B2:D2)", "=AVERAGE(C2:E2)", "=AVERAGE(D2:F2)")))],
    ids=["a list", "a column that reads it", "two columns that read it", "along a row"])
def test_na_typed_where_there_is_no_figure_yet_is_no_error(wb, tmp_path):
    assert faults(told(tmp_path, wb)) == []
    assert not [x for x in office_finish.check_file(tmp_path, "b.xlsx", light=True)["fails"] if "error" in x["rule"] or x["rule"] == "X5"]


def test_an_error_that_is_typed_and_reaches_a_total_is_still_found(tmp_path):
    cells = prices()
    cells |= {"E1": "Highest average", "E14": "=MAX(C2:C12)"}
    assert ("error_value", "Prices!C2") in faults(told(tmp_path, book(Prices=cells)))
    assert ("error_value", "Prices!C2") in faults(told(tmp_path, book(Prices=prices(typed="#DIV/0!"))))


PLAN = rows(1, ("EUR", 2026, 2027), ("Sales", 100, 110), ("Costs", 60, 66), ("Profit", "=B2-B3", "=C2-C3"))


@pytest.mark.parametrize("lines", [
    (("Cell", "What was wrong", "Now"), ("Plan!B4", "#DIV/0! in the low case", "corrected"), ("Plan!C3", "#REF! after a row was deleted", "a formula again")),
    (("By", "Cell", "What"), ("Sara", "Plan!B4", "cost corrected"), ("Omar", "Plan!C3", "typed over")),
    (("Figure", "Amount", "Taken from"), ("Sales", 100, "Plan!B2"), ("Costs", 60, "Plan!B3")),
    ((1, "Plan!B4", "#N/A where the price was missing"), (2, "Plan!C4", "as above"))],
    ids=["what was wrong", "who changed it", "where it comes from", "numbered"])
def test_a_list_of_cells_and_of_their_errors_is_no_error(lines, tmp_path):
    from meshpool_harness.xl_values import link_text_refs
    assert faults(told(tmp_path, book(Plan=PLAN, Changes=rows(1, *lines)))) == []
    assert link_text_refs(tmp_path / "b.xlsx") == []                                   # and nobody turns it into formulas


def test_a_reference_typed_where_the_figure_belongs_is_still_found(tmp_path):
    got = told(tmp_path, book(Plan=PLAN, Summary=rows(1, ("EUR", 2026, "Remark"), ("Sales", "=Plan!B2", "as planned"), ("Profit", "Plan!B4", "before tax"))))
    assert [w for _, w in faults(got)] == ["Summary!B3"], got


@pytest.mark.parametrize("form, value", [("hh:mm", 0), ("hh:mm", .25), ("[h]:mm", 1.5), ("h:mm AM/PM", 0)])
def test_a_workbook_with_times_of_day_can_be_read(form, value, tmp_path):
    wb = book(Shifts=rows(1, ("Shift", "Start", "Hours"), ("Early", value, 8), ("Late", .5, 8), ("Total", None, "=SUM(C2:C3)")), Heads=rows(1, ("Item", value, .5), ("Staff", 4, 5)))
    for ws, cell in (("Shifts", "B2"), ("Shifts", "B3"), ("Heads", "B1"), ("Heads", "C1")):
        wb[ws][cell].number_format = form
    assert faults(told(tmp_path, wb)) == []
    assert audit.report(str(tmp_path / "b.xlsx"))["opened"]


def interest(rate=("Rate", .08), tax=("Tax rate", .21), line="Interest", debt=(100, 90, 80, 70)):
    return book(Plan=rows(1, ("USD", *YEARS), ("Debt", *debt), (line, *across("=#2*#5")), ("After interest", 50, 52, 54, 56), rate, tax, ("Tax", *across("=#4*#6"))))


def test_a_rate_that_the_copies_of_a_formula_lost_is_found(tmp_path):
    got = told(tmp_path, interest())
    assert faults(got) == [("empty_input", f"Plan!{c}{r}") for r in (3, 7) for c in "CDE"] or sorted(faults(got)) == sorted(("empty_input", f"Plan!{c}{r}") for r in (3, 7) for c in "CDE"), got
    assert ("empty_input", "Plan!C3", "fault", {"cell": "Plan!C3", "formula": "=C2*$B$5"}) in got and ("empty_input", "Plan!D7", "fault", {"cell": "Plan!D7", "formula": "=D4*$B$6"}) in got


@pytest.mark.parametrize("wb", [
    interest(("Rate", .08, .08, .08, .08), ("Tax rate", .21, .21, .21, .21)), interest(("Rate", .08, 0, 0, 0), ("Tax rate", .21, .21, 0, 0)),
    interest(("Discount given", .1), ("Tax rate", .21, .21, .21, .21), "Discount"), interest(("Rate", .08), ("Tax rate", .21, .21, .21, .21), debt=(100, 0, 0, 0)),
    *[book(Plan=rows(1, ("USD", *YEARS), ("Gain on the sale", gain), ("Tax rate", .21, .21, .21, .21), ("Tax on the gain", *across("=#2*#3")), ("Left", *across("=300-#4")))) for gain in (100, .5)]],
    ids=["a rate in every year", "nought is typed", "a discount in one year", "a loan that is paid back", "a gain taxed once", "a small gain taxed once"])
def test_a_blank_that_means_none_is_no_fault(wb, tmp_path):
    assert [f for f in told(tmp_path, wb) if f[0] == "empty_input"] == faults(told(tmp_path, wb)) == []


@pytest.mark.parametrize("wb, asked", [
    (book(Value=rows(1, ("USD m", "Amount"), ("Firm value", 1000), ("Net debt", "=-(300+50-40)"), ("Equity value", "=B2+B3"), ("Shares", 100), ("Per share", "=B4/B5"))), []),
    (book(Value=rows(1, ("USD m", "Amount"), ("Firm value", 1000), ("Net debt", "=300+50-40"), ("Equity value", "=B2+B3"), ("Shares", 100), ("Per share", "=B4/B5"))), ["Value!B4"]),
    (book(Inputs=rows(1, ("Item", "Value"), ("Sales", 500), ("Growth", .03), ("Costs share", .6)),
          Summary=rows(1, ("USD k", 2027), ("Sales", "=Inputs!B2*(1+Inputs!B3)"), ("Costs", "=B2*Inputs!B4"), ("Profit", "=B2-B3"), ("Margin", "=B4/B2"))), []),
    (book(Inputs=rows(1, ("Item", "Value"), ("Sales", 500), ("Growth", .03), ("Costs share", .6)),
          Summary=rows(1, ("USD k", 2027), ("Sales", "=Inputs!B2*(1+Inputs!B3)"), ("Costs", "=B2*Inputs!B4"), ("Profit", "=B2-B3"), ("Margin", "=B4/B2"), ("Best year", 2027))), ["Summary!B6"])],
    ids=["a net debt worked out as a deduction", "a net debt that is added", "a year over one column", "a year that is a result"])
def test_what_is_asked_about_a_net_debt_and_a_single_year(wb, asked, tmp_path):
    assert [w for r, w, _, _ in told(tmp_path, wb) if r in ("sign", "output_typed")] == asked


def test_a_formula_that_could_not_be_worked_out_is_named(tmp_path):
    book(Plan=rows(1, ("Case", 1), ("Growth", "=OFFSET(B2,$B$1,0)", "=OFFSET(C2,$B$1,0)"), ("Base", .03, .04), ("Low", .01, .02), ("Sales", "=100*(1+B2)", "=B5*(1+C2)"))).save(tmp_path / "b.xlsx")
    left = [x["why"] for x in audit.report(str(tmp_path / "b.xlsx"))["not_checked"] if x["what"] == "part of the logic"]
    assert len(left) == 1 and "2 of 4 formulas could not be worked out" in left[0] and left[0].endswith("Plan!B2:C2"), left


# ---------------------------------------------------------------- a result that stands under a check line
TO_LEDGER = '=IF(B2=Ledger!B2,"OK","ERROR")'
LEDGER = rows(1, (None, "EUR"), ("Cash", 900))


@pytest.mark.parametrize("lines", [
    (("EUR", 2026), ("Cash", 900), ("Loan", 610), (), ("Check: cash against the bank", TO_LEDGER), ("Cash less loan", "=B2-B3")),
    (("EUR", 2026), ("Cash", 900), ("Loan", 610), (), ("Check: cash against the bank", TO_LEDGER), (), ("Open amount after expected loss", "=B2-B3")),
    (("EUR", "Total"), ("Cash", 900), ("Loan", 610), (), ("Check", TO_LEDGER), ("Likely to be collected", "=B2-B3")),
    (("EUR", 2026), ("Cash", 900), ("Costs", 610), ("Checks",), ("Cash against the bank", TO_LEDGER), (), ("Results",), ("Profit after tax", "=B2-B3"))],
    ids=["right under it", "a blank row between", "the word alone", "a block of checks"])
def test_a_result_under_a_check_line_is_no_check(lines, tmp_path):
    assert told(tmp_path, book(Plan=rows(1, *lines), Ledger=LEDGER)) == []


def test_a_difference_named_a_check_still_fails(tmp_path):
    got = told(tmp_path, book(Plan=rows(1, ("EUR", 2026), ("Cash", 900), ("Loan", 610), (), ("Check: cash against the bank", "=B2-Ledger!B2"), ("Cash less loan", "=B2-B3")), Ledger=LEDGER | {"B2": 880}))
    assert faults(got) == [("check_fails", "Plan!B5")], got


CHECKED = ("Cash", "=Plan!B2", "=Ledger!B2", "=B2-C2"), ("Loan", "=Plan!B3", "=Ledger!B3", "=B3-C3")


def checked(*heads, book_says=610):
    return book(Plan=rows(1, ("EUR", 2026), ("Cash", 900), ("Loan", 610)), Ledger=LEDGER | {"A3": "Loan", "B3": book_says}, Agreed=rows(1, heads, *CHECKED))


def test_a_difference_in_a_table_of_checks_has_to_be_0(tmp_path):
    assert faults(told(tmp_path, checked("Check", "Found", "Should be", "Difference", book_says=590))) == [("check_fails", "Agreed!D3")]


@pytest.mark.parametrize("heads", [("Check", "Actual", "Budget", "Difference"), ("Item", "Found", "Should be", "Difference"), ("Check", "Found", "Should be", "Still to pay")])
def test_a_difference_that_need_not_be_0_is_no_check(heads, tmp_path):
    assert faults(told(tmp_path, checked(*heads, book_says=590))) == []


# ---------------------------------------------------------------- a 0 on a sheet named Check
SALES = rows(1, ("USD", 2026, 2027), ("Sales", 900, 950), ("Costs", -300, -320), ("Net", "=B2+B3", "=C2+C3"))


@pytest.mark.parametrize("name, lines", [
    ("Check", (("Check", 2026, 2027), ("Units sold without a price", 3, 0), ("Sales lost", "=B2*12", "=C2*12"))),
    ("Check", (("Check", 2026, 2027), ("Shop A, open items", 2, 0), ("Shop B, open items", 1, 0), ("All open items", "=B2+B3", "=C2+C3"), ("Cost of them", "=B4*30", "=C4*30"))),
    ("Summary", (("USD", 2026), ("Sales", "=Plan!B2"), ("Costs", "=-Plan!B2"), ("Overall result", "=B2+B3")))], ids=["sales lost", "a cost", "an overall result"])
def test_a_figure_that_is_0_is_no_check_that_fails(name, lines, tmp_path):
    assert faults(told(tmp_path, book(**{name: rows(1, *lines)}, Plan=SALES))) == []


def test_all_checks_that_say_0_still_fail(tmp_path):
    got = told(tmp_path, book(Checks=rows(1, ("Check", None, "Result"), ("Net is there", None, "=IF(Plan!B4>0,1,0)"), ("All checks", None, "=C2*(Plan!B4=5)")), Plan=SALES))
    assert ("check_fails", "Checks!C3") in faults(got), got


# ---------------------------------------------------------------- results typed as references
VALUATION = rows(1, ("USD m", 2026), ("EBITDA", 120), ("Multiple", 8), ("Enterprise value", "=B2*B3"), ("Debt", -200), ("Equity value", "=B4+B5"), ("Shares", 50), ("Value per share", "=B6/B7"))
OUT = ("Equity value", "Valuation!$B$6"), ("Value per share", "Valuation!$B$8")


@pytest.mark.parametrize("head", [("Result", "Value"), ("Result", "Value (USD m)"), ("Result", "USD m"), ("USD m", 2026), ("USD m", "2026"), ("البند", "القيمة"), ("Résultat", "Valeur")])
def test_the_results_of_a_cover_typed_as_references_are_linked_again(head, tmp_path):
    from meshpool_harness.xl_values import link_text_refs
    wb = book(Cover=rows(1, head, *OUT), Valuation=VALUATION)
    assert [w for _, w in faults(told(tmp_path, wb))] == ["Cover!B2"]                      # and B3 with it, before the turn links them
    assert link_text_refs(tmp_path / "b.xlsx") == ["Cover!B2", "Cover!B3"]
    assert openpyxl.load_workbook(tmp_path / "b.xlsx")["Cover"]["B3"].value == "=Valuation!$B$8"


@pytest.mark.parametrize("lines", [(("Output", "Result"), *OUT), (("Output", "Goes to"), *OUT), (("Where each figure stands",), ("Line", 2026), *OUT)], ids=["results", "a list", "a title that says where"])
@pytest.mark.parametrize("model", [VALUATION, {k: 9 if str(v).startswith("=") else v for k, v in VALUATION.items()}], ids=["formulas", "no formulas"])
def test_references_that_may_be_a_list_or_results_stay_and_are_asked_about(lines, model, tmp_path):
    from meshpool_harness.xl_values import link_text_refs
    wb = book(Cover=rows(1, *lines), Valuation=model)
    wb.save(tmp_path / "b.xlsx")
    assert link_text_refs(tmp_path / "b.xlsx") == []
    got = told(tmp_path, wb)
    assert [(r, level, fix) for r, _, level, fix in got] == [("text_reference", "question", None)], got
    asked = office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")
    assert any("Valuation!$B$6" in str(v) for k, v in asked.items() if k != "fails"), asked


@pytest.mark.parametrize("lines, name", [((("Output", "Cell"), *OUT), "Guide"), ((("Output", "Where it stands"), *OUT), "Guide"), ((("Output", "Goes to"), *OUT), "Map")])
def test_a_list_that_says_it_names_cells_is_not_asked_about(lines, name, tmp_path):
    assert told(tmp_path, book(**{name: rows(1, *lines)}, Valuation=VALUATION)) == []


# ---------------------------------------------------------------- a purchase among the sales of a stock ledger
def stock(moves, cost="=G{p}", amount=False):
    w = rows(1, ("Date", "What", "Units", "Amount" if amount else "Cost per unit", "Units after", "Value after", "Average cost"))
    for k, (day, what, units, price) in enumerate(moves, 2):
        p = k - 1
        d = price * units if amount and price else price or (f"=C{k}*G{p}" if amount else cost.format(p=p))
        v = f"D{k}" if amount else f"C{k}*D{k}"
        w |= rows(k, (day, what, units, d, f"=C{k}" if k == 2 else f"=E{p}+C{k}", f"={v}" if k == 2 else f"=F{p}+{v}", f"=F{k}/E{k}"))
    return book(Stock=w)


DAYS = [f"2025-{m:02d}-28" for m in range(1, 13)]
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
MANY = [400, 300, -260, 240, -310, -120, 360, -330, -50]
ONCE = [400, -30, -30, -30, 240, -30, -30, -30, -30]


@pytest.mark.parametrize("days", [DAYS, [f"{m} 2025" for m in MONTHS]], ids=["days", "months"])
@pytest.mark.parametrize("units", [MANY, ONCE], ids=["many purchases", "one purchase"])
@pytest.mark.parametrize("more", [{}, {"cost": "=F{p}/E{p}"}, {"amount": True}], ids=["the average before", "value over units", "the amount"])
def test_a_price_paid_in_a_stock_ledger_is_no_fault(days, units, more, tmp_path):
    got = told(tmp_path, stock([(d, "Bought" if u > 0 else "Sold", u, 7 + k / 10 if u > 0 else None) for k, (d, u) in enumerate(zip(days, units))], **more))
    assert faults(got) == [] and all(fix is None for *_, fix in got), got


@pytest.mark.parametrize("cells, at", [
    (rows(1, ("Item", "Units", "Price", "Amount"), *[(f"Item {k}", k + 1, 9 + k, f"=B{k}*C{k}") for k in range(2, 11)]), "D6"),
    (rows(1, ("Entry", "In", "Out", "Balance"), *[(f"Entry {k}", 100 + k, 40 + k, f"=B{k}-C{k}" if k == 2 else f"=D{k - 1}+B{k}-C{k}") for k in range(2, 11)]), "D6"),
    (rows(1, ("Month", "Opening", "In", "Out", "Closing"), *[(f"{m} 2026", 50 if k == 2 else f"=E{k - 1}", 100 + k, 40 + k, f"=B{k}+C{k}-D{k}") for k, m in enumerate(MONTHS, 2)]), "B6")],
    ids=["an invoice", "a running balance", "an opening balance"])
def test_a_figure_typed_over_the_formula_of_its_list_is_still_a_fault(cells, at, tmp_path):
    got = told(tmp_path, book(List=cells | {at: 5000}))
    assert ("typed", f"List!{at}") in faults(got), got


# ---------------------------------------------------------------- a typed balance sheet and a column that shows a part of it
ALL = (1055, 475, 580, 1055)
DUE = (300, 425, 0, 425), (250, 50, 0, 50), (505, 0, 580, 580)


def sheet(heads, *cols, k=1, both="Total liabilities and equity"):
    names = ("Total assets", "Total liabilities", "Total equity", both)
    return book(Balance=rows(1, *([heads] if isinstance(heads[0], str) else heads), *[(n, *(c[i] and c[i] * k for c in cols)) for i, n in enumerate(names)]))


@pytest.mark.parametrize("k, both", [(1, "Total liabilities and equity"), (1000, "Total liabilities and equity"), (1, "Total equity and liabilities")])
@pytest.mark.parametrize("heads, cols", [
    (("EUR thousand", "31 December", "Of which in dollars"), (ALL, (350, 200, 0, 200))), (("EUR thousand", 2026, "Due within a year"), (ALL, (445, 385, 0, 385))), (("EUR thousand", 2026, "Members' share"), (ALL, (520, 400, 90, 490))),
    (("EUR thousand", "31.12.2026", "Of which in yen (m)"), (ALL, (47900, 21300, 0, 21300))), (((None, "Total", None, "Pledged"), ("EUR thousand", 2026, 2025, 2026, 2025)), (ALL, (1000, 450, 550, 1000), (350, 0, 0, 0), (330, 0, 0, 0))),
    (("EUR thousand", 2027, 2028, 2029, "Total"), (*DUE, ALL)), (("EUR thousand", 2027, 2028, 2029), DUE), (("Thousand", "EUR", "USD", "Total"), ((750, 350, 450, 800), (305, 125, 130, 255), ALL)),
    (("EUR thousand", "Exposure in dollars"), ((350, 200, 0, 200),)), (("USD", "Opening", "Closing"), ((610, 250, 360, 610), (635, 262, 373, 635)))],
    ids=["in dollars", "within a year", "a share", "in yen", "pledged, two years", "by year due", "by year due, no total", "by currency", "in dollars alone", "opening and closing"])
def test_a_column_that_shows_a_part_of_the_balance_sheet_need_not_balance(heads, cols, k, both, tmp_path):
    sheet(heads, *cols, k=k, both=both).save(tmp_path / "b.xlsx")
    assert office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["fails"] == []


@pytest.mark.parametrize("heads, cols", [
    (("EUR thousand", 2026, 2025), ((1055, 475, 560, 1035), (1000, 450, 550, 1000))), (("EUR thousand", 2026, 2025, "Of which in dollars"), ((1055, 475, 560, 1035), (1000, 450, 550, 1000), (350, 200, 0, 200))),
    ((("EUR thousand", "31.12.2026", "31.12.2025"), (None, "Actual", "Actual")), ((1055, 475, 560, 1035), (1000, 450, 550, 1000))), (("EUR thousand", "Closing"), ((1055, 475, 560, 1035),))],
    ids=["years", "beside a part", "dates", "one column"])
def test_a_typed_balance_sheet_that_is_off_is_still_told(heads, cols, tmp_path):
    sheet(heads, *cols).save(tmp_path / "b.xlsx")
    said = [x["message"] for x in office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["fails"]]
    assert len(said) == 1 and "1,055" in said[0] and "1,035" in said[0], said


@pytest.mark.parametrize("both", ["Total equity and liabilities", "TOTAL EQUITY & LIABILITIES (EUR)", "Total shareholders' equity and liabilities"])
def test_a_typed_balance_sheet_that_ends_in_equity_and_liabilities_is_checked_too(both, tmp_path):
    """Assets of 350 against 330 passed without a word, because the last line names the equity first (1 Jan 2027)."""
    lines = [("EUR", 2026, 2027), ("Cash", 100, 140), ("Stock", 200, 210), ("Total assets", 300, 350), ("Equity", 180, 200)]
    for end, off in ((350, 0), (330, 1)):
        book(Plan=rows(1, *lines, ("Loan", 120, end - 200), (both, 300, end))).save(tmp_path / "b.xlsx")
        said = [x["message"] for x in office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["fails"]]
        assert len(said) == off and all("total assets are 350" in x and "330" in x for x in said), said


def sides(tmp_path, *lines):
    """What is said about the two sides of a balance sheet, as a fault or a question."""
    from meshpool_harness import xl_values
    book(Plan=rows(1, *lines)).save(tmp_path / "b.xlsx")
    xl_values.fill(tmp_path / "b.xlsx")
    got = office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")
    return [x["message"] for x in [*got["fails"], *got["tell"]] if "balance" in x["message"] or "plus equity" in x["message"]]


@pytest.mark.parametrize("last", ["Total equity and liabilities", "Total liabilities and equity", None], ids=["equity first", "liabilities first", "no last line"])
@pytest.mark.parametrize("assets, equity, debts, told", [
    ((1512, 378), 1000, 891, 0), ((15.1, 3.8), 10.0, 8.8, 0), ((1512, 378), 1000, 888, 1), ((15.1, 3.8), 10.0, 8.7, 1), ((1512.25, 377.75), 1000.5, 890.5, 1), ((1512.25, 377.75), 1000.5, 889.51, 0), ((0.3, 0.3), 0.3, 0.2, 0),
    ((1.5e9, 3.9e8), 1e9, 890000001, 0)],
    ids=["one thousand", "a tenth of a million", "two thousand", "two tenths", "one, with cents", "one cent", "a tenth of little", "one of billions"])
def test_a_balance_sheet_apart_by_one_unit_of_its_last_place_is_rounded(assets, equity, debts, told, last, tmp_path):
    """Total assets 1,890 and the other side 1,891, in thousands: each side is rounded by itself, and it was sent to be repaired (1 Jan 2027)."""
    both = [(last, 90, round(equity + debts, 4))] if last else []
    said = sides(tmp_path, ("EUR", 2025, 2026), ("Property", 60, assets[0]), ("Cash", 30, assets[1]), ("Total assets", 90, round(sum(assets), 4)), ("Total equity", 50, equity), ("Total liabilities", 40, debts), *both)
    assert bool(said) == bool(told), said


@pytest.mark.parametrize("above", [("Equity ratio", 0.476, 0.529), ("USD rate", 0.91, 0.94), ("Share price", 38.2, 41.35)], ids=["ratio", "rate", "price"])
@pytest.mark.parametrize("last", ["Total equity and liabilities", None], ids=["last line", "no last line"])
def test_a_ratio_or_a_rate_over_a_balance_sheet_says_nothing_of_its_rounding(above, last, tmp_path):
    """Its decimals made the last place a thousandth, and 1,890 against 1,891 was a fault again (1 Jan 2027)."""
    def sheet_of(debts):
        return (("EUR k", 2025, 2026), above, ("Property", 60, 1512), ("Cash", 30, 378), ("Total assets", 90, 1890), ("Total equity", 50, 1000), ("Total liabilities", 40, debts),
                *([(last, 90, 1000 + debts)] if last else []))
    assert sides(tmp_path, *sheet_of(891)) == []
    assert sides(tmp_path, *sheet_of(893))


@pytest.mark.parametrize("assets, debts, told", [((1512.2, 378.2), 890, 0), ((1512, 378), 890.4, 0), ((1512.2, 378.2), 888, 1), ((1512.2, 378.2), 889.3, 1)],
                         ids=["assets finer", "debts finer", "two apart", "both fine, one apart"])
def test_a_balance_sheet_with_decimals_on_one_side_is_held_to_the_coarser_side(assets, debts, told, tmp_path):
    said = sides(tmp_path, ("EUR k", 2025, 2026), ("Property", 60, assets[0]), ("Cash", 30, assets[1]), ("Total assets", 90, round(sum(assets), 4)), ("Total equity", 50, 1000), ("Total liabilities", 40, debts))
    assert bool(said) == bool(told), said


@pytest.mark.parametrize("lines, told", [
    ([("Total assets", 5000), ("Total liabilities", -9000), ("Net assets", -4000), ("Total equity", -4000)], 0),
    ([("Total assets", 5000), ("Total liabilities", -9000), ("Net assets", -4000), ("Total equity", -3000)], 1),
    ([("Total assets", 60000), ("Total equity", -35000), ("Total liabilities", -25000), ("Total equity and liabilities", -60000)], 0),
    ([("Total assets", 60000), ("Total equity", -35000), ("Total liabilities", -25000)], 0),
    ([("Total assets", 60000), ("Total equity", -35000), ("Total liabilities", -23000), ("Total equity and liabilities", -58000)], 1)],
    ids=["more debts than assets", "the same, wrong", "a ledger's signs", "no last line", "a ledger's signs, wrong"])
def test_negative_debts_with_negative_equity_balance_too(lines, told, tmp_path):
    said = sides(tmp_path, ("GBP", 2026), *lines)
    assert bool(said) == bool(told), said


@pytest.mark.parametrize("form, assets, debts, told", [
    ("#,##0.00", (16212, 1000), 7211, 1), ("#,##0.00", (16211.57, 1000), 7211, 1), ("0.0", (13, 5), 9, 1), ("0.0", (13.1, 5), 9, 1), ("#,##0", (16212, 1000), 7211, 0), ("General", (16212, 1000), 7211, 0),
    ("0.0,,", (16212000, 1000000), 7211999, 0), ('#,##0 "k. d."', (16212, 1000), 7211, 0)],
    ids=["cents", "cents on one", "tenths of a million", "nine tenths", "whole", "no format", "millions by format", "a point in words"])
def test_decimals_that_are_shown_count_as_given(form, assets, debts, told, tmp_path):
    """17,212.00 against 17,211.00 is no rounding: 19.00 is stored as 19, and the gap passed (1 Jan 2027)."""
    from meshpool_harness import xl_values
    equity = 10000 if debts > 100 and debts < 1e6 else 10 if debts < 100 else 10000000
    wb = book(Plan=rows(1, ("EUR", 2025, 2026), ("Property", 1, assets[0]), ("Cash", 1, assets[1]), ("Total assets", 2, sum(assets)), ("Total equity", 1, equity), ("Total liabilities", 1, debts)))
    for r in wb["Plan"].iter_rows(min_row=2, min_col=2):
        for x in r:
            x.number_format = form
    wb.save(tmp_path / "b.xlsx")
    xl_values.fill(tmp_path / "b.xlsx")
    got = office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")
    said = [x["message"] for x in [*got["fails"], *got["tell"]] if "does not balance" in x["message"]]
    assert bool(said) == bool(told), said


def test_a_sum_is_not_turned_round_when_one_of_its_parts_is_positive(tmp_path):
    """Assets of 5,000 against equity of -6,000 and debts of 1,000 don't balance: -5,000 is no ledger's sign here (1 Jan 2027)."""
    for last in ([], [("Total equity and liabilities", -5000)]):
        assert sides(tmp_path, ("GBP", 2026), ("Total assets", 5000), ("Total equity", -6000), ("Total liabilities", 1000), *last)


def test_one_large_figure_with_decimals_on_each_side_is_no_part_of_a_whole_sheet(tmp_path):
    said = sides(tmp_path, ("EUR k", 2025, 2026), ("Headcount", 1100, 1250.5), ("Property", 60, 1512), ("Cash", 30, 378), ("Total assets", 90, 1890), ("Total equity", 50, 1000),
                 ("Shares (thousand)", 400, 412.5), ("Total liabilities", 40, 891))
    assert said == []


@pytest.mark.parametrize("formulas", [False, True], ids=["typed", "formulas"])
def test_liabilities_shown_as_a_negative_balance_against_equity(formulas, tmp_path):
    """Assets 60,000, liabilities -25,000, net assets and equity 35,000: "liabilities plus equity are 10,000" was said of it (1 Jan 2027)."""
    def sheet_of(reserves, debt=-20000):
        f = lambda formula, v: formula if formulas else v  # noqa: E731
        return (("GBP", 2026), ("Fixed", 50000), ("Current", 10000), ("Total assets", f("=B2+B3", 60000)), ("Loan", debt), ("Payables", -5000), ("Total liabilities", f("=B5+B6", debt - 5000)),
                ("Net assets", f("=B4+B7", 55000 + debt)), ("Capital", 1000), ("Reserves", reserves), ("Total equity", f("=B9+B10", 1000 + reserves)))
    assert sides(tmp_path, *sheet_of(34000)) == []
    said = sides(tmp_path, *sheet_of(32000))
    assert any("total assets are 60,000 and liabilities plus equity are 58,000" in x for x in said), said


@pytest.mark.parametrize("wb", [sheet(("EUR", "Amount", "Page"), ALL, (3, 4, 5, 6)), sheet(("USD", "USD", "Note"), ALL, (12, 14, 15, 16)), sheet(("Contents", "Page"), (112, 114, 115, 116))], ids=["pages", "notes", "high page numbers"])
def test_pages_and_notes_beside_a_typed_balance_sheet_need_not_balance(wb, tmp_path):
    wb.save(tmp_path / "b.xlsx")
    assert office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["fails"] == []


# ---------------------------------------------------------------- typed totals under a heading in numbers
def asked(tmp_path, wb):
    """The questions about typed figures, the same at the end of a turn and in the audit. None of them is a fault."""
    wb.save(tmp_path / "b.xlsx")
    gate, got = office_finish.check_file(tmp_path, "b.xlsx", request="a workbook"), audit.report(str(tmp_path / "b.xlsx"))
    assert gate["fails"] == [] and not gate["error"] and not faults([(f["rule"], f["where"], f["level"], None) for f in got["findings"]])
    both = [sorted(x["message"] for x in xs if x["rule"].removeprefix("logic:") in ("sum_typed", "sides_not_equal")) for xs in (gate["tell"], got["findings"])]
    assert both[0] == both[1] and not any("Put in" in x or "Write" in x for x in both[0]), both
    assert ("question" in audit.words(got)) == bool(got["findings"])
    return both[0]


def totals(tmp_path, *lines):
    wb = book(Plan=rows(1, *lines))
    wb["Plan"].freeze_panes = "B2" if len(lines) > 30 else None
    return asked(tmp_path, wb)


NORTH, SOUTH, TOTAL = ("North", 100, 110, 120), ("South", 80, 85, 90), ("Total", 180, 195, 210)


@pytest.mark.parametrize("lines", [
    (("USD", 2026, 2027, 2028), NORTH, SOUTH, TOTAL), (("EUR", 2028, 2027, 2026), NORTH, SOUTH, TOTAL), (("Plan for the board",), (None, 2026, 2027, 2028), NORTH, SOUTH, ("الإجمالي", 180, 195, 210)),
    (("USD", 2026), NORTH[:2], SOUTH[:2], TOTAL[:2]), ((None, "Actual", "Actual", "Budget"), ("USD", 2026, 2027, 2028), NORTH, SOUTH, TOTAL), (("Month", 1, 2, 3), NORTH, SOUTH, TOTAL),
    (("EUR", "Note", 2025, 2026), ("North", 4, 100, 110), ("South", 5, 80, 85), ("Total", None, 180, 195)),
    (("Price", 12), ("Units", 100), ("Total", 1200)), (("EUR", 2026, 2027), ("Staff", 4, 5), ("Cost of one", 100, 110), ("Total", 400, 550)), (("Sales", 100), ("Costs", 80), ("Total", 20)),
    (("Grade", "Tonnes", "Price", "Sales"), ("Armour", 1200, 31, 37200), ("Gravel", 8800, 11.5, 101200), ("Sand", 15100, 7.2, 108720), ("Total", 25100, 9.84, 247120)),
    (("Team", "People", "Monthly wage"), ("Kitchen", 6, 2100), ("Floor", 11, 1850), ("Office", 2, 2900), ("Total", 19, 2039.47)), (("Product", "Sales", "Margin %"), ("Tea", 1200, 35), ("Coffee", 5400, 62), ("Cake", 900, 20), ("Total", 7500, 52.6)),
    (("GBP", 2026), ("Tickets", 800), ("Shop", 200), ("Total", 1000), ("Staff", -600), ("Hall", -150), ("Total costs", -750)), (("EUR", "2026"), ("Rent", 900), ("Service", 120), ("Total", 1020), ("Repairs", 300), ("Insurance", 80), ("Total", 380)),
    (("Item", "Amount"), ("Timber", 400), ("Nails", 50), ("Subtotal", 450), ("Labour", 700), ("Transport", 90), ("Subtotal", 790), ("VAT 20%", 248), ("Total", 1488)), (("Item", "EUR"), ("Rent", 400), ("Power", 100), ("Subtotal", 500), ("Total (two sites)", 1000)),
    (("Month", "In", "Stock at the end"), ("Jan", 50, 130), ("Feb", 40, 110), ("Mar", 70, 150), ("Total", 160, 150)),
    (("EUR m", 2026), ("North", 14), ("South", 24), ("East", 34), ("West", 44), ("Total", 118)), (("EUR m", 2026), ("North", 1.4), ("South", 2.4), ("East", 3.4), ("West", 4.4), ("Total", 12)),
    (("Site", "Highest load"), ("North", 40), ("South", 75), ("East", 60), ("Total", 75)), (("Item", "EUR"), ("Rent", 100), ("Power", "n/a"), ("Fuel", 50), ("Total", 150)),
    (("EUR", 2026), ("Opening", 1000), ("Drawn", 200), ("Repaid", 300), ("Total", 900)), (("EUR", 2026), ("Sales", 1000), ("Cost of sales", 400), ("Gross profit", 600), ("Wages", 250), ("Rent", 50), ("Total", 300)),
    (("Item", "EUR"), ("Rent", 100), ("Power", "=B2*2"), ("Fuel", 50), ("Water", 20), ("Total", 370))],
    ids=["years", "the last one first", "a title", "one year", "words over the years", "months", "a column of notes", "price and units", "staff and cost", "what is left",
         "an average price", "an average wage", "a margin", "a second total", "two totals", "subtotals", "two sites", "stock at the end", "rounded", "a rounded total", "the largest", "a line without a figure", "a loan", "costs without a sign", "a formula among the lines"])
def test_a_typed_total_that_the_figures_explain_is_not_asked_about(lines, tmp_path):
    assert totals(tmp_path, *lines) == []


@pytest.mark.parametrize("head", ["Amount", 2026])
def test_a_typed_total_that_counts_a_subtotal_twice_is_told(head, tmp_path):
    said = totals(tmp_path, ("EUR", head), ("Timber", 400), ("Nails", 50), ("Subtotal", 450), ("Labour", 700), ("Total", 1600))
    assert len(said) == 1 and "Plan!B6, 'Total': it says 1,600" in said[0] and "add up to 1,150, a difference of 450" in said[0]


@pytest.mark.parametrize("lines, cell, total, run, gap", [
    ((("USD", "Actual", "Budget"), (None, 2026, 2026), NORTH[:3], SOUTH[:3], ("Total", 180, 205)), "C5", "205", "195", "10"),
    ((("Item", "EUR"), ("Rent", 1200), ("Wages", 5300), ("Power", 410), ("Insurance", 290), ("Total", 7900)), "B6", "7,900", "7,200", "700"), ((("EUR", 2026), ("Rent", 1200), ("Wages", 5300), ("Total", 7900)), "B4", "7,900", "6,500", "1,400"),
    ((("Course", "Members"), ("Swimming", 80), ("Yoga", 45), ("Chess", 20), ("Total", 112)), "B5", "112", "145", "33"), ((("USD", 2026, 2027, 2028), NORTH, SOUTH, ("Total", 180, 205, 210)), "C4", "205", "195", "10"),
    ((("Item", "EUR"), ("Rent", 100), ("Power", "-"), ("Fuel", 50), ("Water", 20), ("Total", 200)), "B6", "200", "170", "30"), ((("Item", "EUR"), ("Pens", 2.5), ("Ink", 3.25), ("Total", 7.75)), "B4", "7.75", "5.75", "2")],
    ids=["years without a name", "a list", "under a year", "members counted once", "one year of three", "a line without a figure", "cents"])
def test_a_typed_total_unlike_its_lines_is_a_question_to_the_person(lines, cell, total, run, gap, tmp_path):
    said = totals(tmp_path, *lines)
    assert len(said) == 1 and said[0].startswith(f"Plan!{cell}, 'Total': it says {total}, and the lines above it add up to {run}, a difference of {gap}."), said


def test_the_person_reads_the_question_and_no_repair(tmp_path):
    from meshpool_harness import filereply
    book(Costs=rows(1, ("Item", "EUR"), ("Rent", 1200), ("Wages", 5300), ("Total", 7900))).save(tmp_path / "b.xlsx")
    tell = office_finish.check_file(tmp_path, "b.xlsx", request="a workbook")["tell"]
    for lang in ("en", "ar", "fr"):
        (got,), _ = filereply.questions([("b.xlsx", tell)], lang)
        assert got["n"] == 1 and "Costs!B4" in got["lines"][0] and (lang != "en" or "it says 7,900, and the lines above it add up to 6,500, a difference of 1,400" in got["lines"][0]), got


@pytest.mark.parametrize("lang, total, more, sides", [
    ("ar", "المجموع لا يساوي حاصل جمع البنود التي فوقه، فالمكتوب 1,234.56 وحاصل الجمع 1,200.5، والفرق 34.06", "؛ وفي C4 المكتوب 205 وحاصل جمع بنوده 195",
     "جانبا الميزانية العمومية غير متساويين، فإجمالي الأصول 655 والالتزامات مع حقوق الملكية 635، والفرق 20"),
    ("fr", "le total n'est pas la somme des lignes au-dessus, il indique 1\u202f234,56 et elles donnent 1\u202f200,5, soit un écart de 34,06", " ; C4 indique 205, ses lignes 195",
     "les deux côtés du bilan ne sont pas égaux, l'actif est de 655, le passif et les capitaux propres de 635, soit un écart de 20")])
def test_the_question_has_its_figures_in_every_language(lang, total, more, sides, tmp_path):
    """"The total leaves out a line or takes in one too many" stood there in Arabic and French, without a figure (1 Jan 2027)."""
    from meshpool_harness import filereply

    def said(name, wb):
        wb.save(tmp_path / name)
        (got,), _ = filereply.questions([(name, office_finish.check_file(tmp_path, name, request="a workbook")["tell"])], lang)
        return " ".join([*got["lines"], *got["points"]])
    assert total in said("a.xlsx", book(Costs=rows(1, ("Item", "EUR"), ("Rent", 1000.25), ("Wages", 200.25), ("Total", 1234.56))))
    assert more in said("b.xlsx", book(Plan=rows(1, ("USD", 2026, 2027), NORTH[:3], SOUTH[:3], ("Total", 190, 205))))
    assert sides in said("c.xlsx", sheet(("USD", "Opening", "Closing"), (610, 250, 360, 610), (655, 262, 373, 635)))


def ledger(seed, parts=40, lines=6, total="Total", then=(), carried=None, blank=False, month=0, columns=2, sided=False):
    """A right ledger: a typed total behind the lines of every week or customer, and what stands at its end."""
    import random
    some, out, al, since = random.Random(seed), [("Day", *[f"Till {i + 1}" for i in range(columns)])], [0] * columns, [0] * columns
    add = lambda a, b: [x + (y or 0) for x, y in zip(a, b)]  # noqa: E731
    for w in range(1, parts + 1):
        acc = [0] * columns
        if carried and w > 1:
            out.append((carried, *al))
            acc = al
        for d in range(lines):
            v = [some.randint(200, 1900) for _ in range(columns)]
            if sided:
                v = [x if i == some.randrange(columns) else None for i, x in enumerate(v)]
            acc, al, since = add(acc, v), add(al, v), add(since, v)
            out.append((f"Day {d + 1}, week {w}", *v))
            if blank and d == 2:
                out.append(("Rain all day",))
        out.append((total.format(w), *acc))
        if month and w % month == 0:
            out.append((total, *since))
            since = [0] * columns
        if blank:
            out.append(())
    return [*out, *[(name, *al) for name in then]]


@pytest.mark.parametrize("seed", range(4))
@pytest.mark.parametrize("how", [
    {}, {"then": ["Grand total"]}, {"then": ["Total"]}, {"blank": True, "then": ["Grand total"]}, {"month": 4, "then": ["Grand total"]}, {"carried": "Brought forward"}, {"sided": True, "then": ["Total"]}, {"lines": 1, "then": ["Grand total"]},
    {"total": "المجموع", "then": ["الإجمالي"]}, {"total": "Summe KW {}", "then": ["Total"]}, {"total": "Total week {}", "then": ["Total"]}],
    ids=["weeks", "and all", "and all by the same name", "notes and blank lines", "months", "carried on", "debit and credit", "one line each", "Arabic", "German", "numbered"])
def test_a_right_ledger_with_a_total_for_every_week_is_not_asked_about(how, seed, tmp_path):
    """"The lines above it add up to 202,714" was asked about a week of 5,533: the lines of all weeks (1 Jan 2027)."""
    assert totals(tmp_path, *ledger(seed, **how)) == []


@pytest.mark.parametrize("how", [{}, {"then": ["Grand total"]}, {"blank": True}, {"carried": "Brought forward"}, {"month": 4}, {"parts": 400}], ids=["weeks", "and all", "notes and blank lines", "carried on", "months", "2,801 rows"])
def test_a_wrong_week_in_a_ledger_is_held_against_its_own_lines(how, tmp_path):
    lines = ledger(7, **how)
    r = [i for i, x in enumerate(lines) if x and x[0] == "Total"][20]
    was = lines[r][1]
    lines[r] = ("Total", was + 5000, *lines[r][2:])
    said = totals(tmp_path, *lines)
    assert len(said) == 1 and said[0].startswith(f"Plan!B{r + 1}, 'Total': it says {was + 5000:,}, and the lines above it add up to {was:,}, a difference of 5,000."), said


def test_a_ledger_of_twice_the_length_takes_twice_the_time(monkeypatch):
    """365 rows took 26 seconds at the end of a turn, 729 more than 60 (1 Jan 2027). Counted in calls, not seconds. Past a bound nothing is said, and nothing guessed."""
    import sys

    from engines.sheets import typed_totals

    def work(parts, off=0):
        lines, calls = ledger(3, parts=parts, then=["Grand total"]), 0
        wb = book(Plan=rows(1, *[(x[0], x[1] + off, *x[2:]) if off and i % 21 == 7 else x for i, x in enumerate(lines)]))

        def count(frame, event, arg):
            nonlocal calls
            calls += event in ("call", "c_call")
        sys.setprofile(count)
        try:
            got = typed_totals.unexplained(wb)
        finally:
            sys.setprofile(None)
        return calls, got
    assert work(80)[0] < 2.5 * work(40)[0] and work(80, 5000)[0] < 2.5 * work(40, 5000)[0]
    assert work(40, 5000)[1]
    monkeypatch.setattr(typed_totals, "MOST_READ", 0)
    assert work(40, 5000)[1] == {}


def test_a_sheet_gets_one_question_about_its_typed_totals(tmp_path):
    wrong = (("USD", 2026, 2027, 2028), NORTH, SOUTH, ("Total", 190, 205, 220))
    said = asked(tmp_path, book(Plan=rows(1, *wrong), Budget=rows(1, *wrong)))
    assert len(said) == 2 and all(f"{c}4 says" in x for x in said for c in "CD"), said


@pytest.mark.parametrize("k", [1, 1000])
def test_a_closing_balance_that_is_off_is_a_question(k, tmp_path):
    said = asked(tmp_path, sheet(("USD", "Opening", "Closing"), (610, 250, 360, 610), (655, 262, 373, 635), k=k))
    assert len(said) == 1 and said[0].startswith("Balance!C2, 'Total assets': it says 655") and "are 635" in said[0] and "a difference of 20" in said[0], said


@pytest.mark.parametrize("across", [False, True], ids=["down a column", "along a row"])
def test_a_long_list_of_references_costs_no_more_a_line_than_a_short_one(across):
    """3,000 lines "Field | Goes to" took 27 seconds to look at and 8 to link after a small edit (1 Jan 2027). Counted in calls, not seconds."""
    import sys

    from meshpool_harness.xl_cells import text_ref_cells

    def work(n):
        cells, calls = {(1, 1): "Field", (1, 2): "Goes to"}, 0
        for i in range(2, n + 2):
            cells |= {(2, 1): "Field", (2, i): f"Plan!B{i}"} if across else {(i, 1): f"Field {i}", (i, 2): f"Plan!B{i}"}

        def count(frame, event, arg):
            nonlocal calls
            calls += event in ("call", "c_call")
        sys.setprofile(count)
        try:
            text_ref_cells(cells, ["Fields", "Plan"], {})
        finally:
            sys.setprofile(None)
        return calls
    assert work(400) < 2.5 * work(200)


DAIRY = {"Guide": rows(1, ("Dairy plan, how to read it",), (), ("Figure", "Value"), ("Milk cheque", "Plan!B4"), ("Profit", "Plan!B6")),
         "Plan": rows(1, (None, 2027, 2028), ("Cows", 120, 130), ("Cheque per cow", 3100, 3150), ("Milk cheque", "=B2*B3", "=C2*C3"), ("Feed", -140000, -151000), ("Profit", "=B4+B5", "=C4+C5"))}


@pytest.mark.parametrize("theirs", [True, False], ids=["the person's workbook", "one of this turn"])
def test_the_app_changes_no_text_of_the_person_and_says_what_is_true(theirs, tmp_path, monkeypatch):
    """Asked for a bold heading: "I left it as it is" stood in the answer, and the app then made formulas of Guide!B4 and B5."""
    import time
    import types

    from openpyxl.styles import Font

    from meshpool_harness import checkpoints, xl_values
    from meshpool_harness.ui.agent_api import Session
    p, cp, since = tmp_path / "w" / "dairy.xlsx", checkpoints.Checkpoints(tmp_path / "w", tmp_path / "turns"), time.time() - 1
    p.parent.mkdir()
    wb = book(**DAIRY)
    if theirs:
        wb.save(p)
        xl_values.fill(p)
    old = p.read_bytes() if theirs else b""
    cp.begin_turn("Make the heading bold in dairy.xlsx", 0)
    wb["Guide"]["A1"].font = Font(bold=True)
    wb["Guide"]["A7"], wb["Guide"]["B7"] = "Feed", "Plan!B5"                      # this one the turn wrote
    wb.save(p)
    gate = office_finish.Gate(p.parent, since, request="Make the heading bold in dairy.xlsx", before={"dairy.xlsx"} if theirs else set(), render=False, was=lambda f: old)
    sent = gate.step("The heading is bold.")
    wb["Guide"]["B7"] = "=Plan!B5" if theirs else "Plan!B5"                         # the model puts its own right
    wb.save(p)
    while gate.step("The heading is bold."):
        pass
    said = gate.note
    Session._finish_values(types.SimpleNamespace(cp=cp, agent=types.SimpleNamespace(), emit=lambda e: None, attachments_dir=lambda: tmp_path / "sent"))
    now = openpyxl.load_workbook(p)["Guide"]
    assert [now[c].value for c in ("B4", "B5", "B7")] == (["Plan!B4", "Plan!B6", "=Plan!B5"] if theirs else ["=Plan!B4", "=Plan!B6", "=Plan!B5"])
    if theirs:
        assert "Guide!B4, 'Milk cheque'" in said and "it and 1 more hold the name of a cell as text, 'Plan!B4'" in said and "B7" not in said, said
        assert "Guide!B7: it holds the name of a cell as text, 'Plan!B5'" in sent, sent       # and that one goes back, without theirs


def test_text_of_the_person_stays_when_nobody_knows_what_stood_there(tmp_path):
    from meshpool_harness.xl_values import link_text_refs
    book(**DAIRY).save(tmp_path / "a.xlsx")
    was = (tmp_path / "a.xlsx").read_bytes()
    assert link_text_refs(tmp_path / "a.xlsx", None) == [] == link_text_refs(tmp_path / "a.xlsx", was)
    wb = book(**{"How to read": DAIRY["Guide"], "Plan": DAIRY["Plan"]})              # the sheet under a new name
    wb.save(tmp_path / "b.xlsx")
    assert link_text_refs(tmp_path / "b.xlsx", was) == [] and link_text_refs(tmp_path / "b.xlsx") == ["How to read!B4", "How to read!B5"]
    wb.save(tmp_path / "c.xlsx")                                                     # a new workbook, asked against the person's other ones
    assert link_text_refs(tmp_path / "c.xlsx", lambda: None) == [] == link_text_refs(tmp_path / "c.xlsx", lambda: {"Plan!B4", "Plan!B6"})
    assert link_text_refs(tmp_path / "c.xlsx", lambda: {"Plan!B6"}) == ["How to read!B4"]


@pytest.mark.parametrize("lang, words", [("en", "holds the name of a cell as text"), ("ar", "اسم خلية مكتوب كنص"), ("fr", "le nom d'une cellule")])
def test_a_reference_as_text_in_the_persons_workbook_is_told_in_plain_words(lang, words, tmp_path):
    from meshpool_harness.filereply import points
    book(**{"My guide": {k: v for k, v in DAIRY["Guide"].items() if not k.endswith("5")}, "Plan": DAIRY["Plan"]}).save(tmp_path / "dairy.xlsx")
    got = [f for f in audit.points(str(tmp_path / "dairy.xlsx"))[0] if f["rule"] == "text_reference"]
    assert [(f["where"], f["level"], f["said"]) for f in got] == [("My guide!B4", "fault", "it holds the name of a cell as text, 'Plan!B4'")]
    said = points([("dairy.xlsx", [{**got[0], "keep": True, "before": True}])], lang)[0]
    assert words in said and "formula(s)" not in said and "رقم محفوظ" not in said and "un nombre" not in said, said


def test_what_the_app_mends_itself_is_mended_before_anything_is_said_of_it(tmp_path):
    from meshpool_harness import checkpoints
    from meshpool_harness.agent.core import _cache_formula_values
    (tmp_path / "w").mkdir()
    p, cp = tmp_path / "w" / "dairy.xlsx", checkpoints.Checkpoints(tmp_path / "w", tmp_path / "turns")
    cp.begin_turn("Build me a dairy plan as dairy.xlsx", 0)
    book(**DAIRY).save(p)
    _cache_formula_values(p.parent, 0, cp)
    assert openpyxl.load_workbook(p)["Guide"]["B4"].value == "=Plan!B4"
    assert not [x for x in office_finish.check_file(p.parent, "dairy.xlsx", render=False)["fails"] if "as text" in x["message"]]
