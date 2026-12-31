"""One more scenario, segment, facility or product line goes in everywhere the named one stands: its rows, columns or sheet, its term in the totals, its option
in the drop-down, its branch in the switch, its series in the chart (PR 3 part b, "everywhere it belongs, not only where it was named")."""
import openpyxl
import pytest
from openpyxl.worksheet.datavalidation import DataValidation

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import edit, formulas, names_cell, refused, shown, snapshot


def like(like_, name, *inputs):
    return {"op": "add_like", "like": like_, "name": name, **({"inputs": [dict(zip(("sheet", "cell", "value"), i, strict=True)) for i in inputs]} if inputs else {})}


def saved(tmp_path, wb):
    p = tmp_path / "b.xlsx"
    wb.save(p)
    return EB.as_excel(p)


def near(a, b):
    return isinstance(a, (int, float)) and abs(a - b) < 1e-6 * max(1, abs(b))


def where(p, sheet, label):
    """The rows (sheet's column A) that hold this label."""
    return [r for r in range(1, 60) if openpyxl.load_workbook(p)[sheet].cell(r, 1).value == label]


def no_errors(p):
    assert not [k for k, v in EB.worked_out(p).items() if str(v).startswith("#")]


# ---------------------------------------------------------------- a segment in rows
def segments(a="Segment A", b="Segment B", total="Total sales", sheets=("Inputs", "Model", "Summary")):
    """Each segment has its growth among the inputs, its line, its costs, its line on the summary; the total is a chain, the costs' total a range."""
    i, m, s = sheets
    wb = AB.book(**{i: [("Growth", "Value"), (a, .1), (b, .05), ("Cost share", .6)],
                    m: [["USD m", 2025, 2026, 2027], [a, 100, f"=B2*(1+{i}!$B$2)", f"=C2*(1+{i}!$B$2)"], [b, 50, f"=B3*(1+{i}!$B$3)", f"=C3*(1+{i}!$B$3)"], [total, *[f"={c}2+{c}3" for c in "BCD"]],
                        ["Costs"], [a, *[f"=-{c}2*{i}!$B$4" for c in "BCD"]], [b, *[f"=-{c}3*{i}!$B$4" for c in "BCD"]], ["Total costs", *[f"=SUM({c}6:{c}7)" for c in "BCD"]], ["Net", *[f"={c}4+{c}8" for c in "BCD"]]],
                    s: [("Sales 2027", None), (a, f"={m}!D2"), (b, f"={m}!D3"), ("Net 2027", f"={m}!D9")]})
    EB.chart(wb[m], "G2", rows=2, cols=(2, 4))
    ch = wb[m]._charts[0]
    from openpyxl.chart import Reference
    ch.add_data(Reference(wb[m], min_col=1, max_col=4, min_row=3), from_rows=True, titles_from_data=True)
    return wb


@pytest.mark.parametrize("words", [{}, {"a": "قطاع أ", "b": "قطاع ب", "total": "إجمالي المبيعات", "sheets": ("المدخلات", "النموذج", "الملخص")}, {"a": "Secteur A", "b": "Secteur B", "total": "Total des ventes", "sheets": ("Hypothèses", "Modèle", "Synthèse")}],
                         ids=["english", "arabic", "french"])
def test_a_segment_in_rows(tmp_path, words):
    p, (i, m, s) = saved(tmp_path, segments(**words)), words.get("sheets", ("Inputs", "Model", "Summary"))
    b, c = words.get("b", "Segment B"), {"Segment B": "Segment C", "قطاع ب": "قطاع ج", "Secteur B": "Secteur C"}[words.get("b", "Segment B")]
    was = shown(p, m, "D9")
    msg = edit(p, like(b, c))
    f = formulas(p)
    assert where(p, i, c) == [4] and where(p, m, c) == [4, 9] and where(p, s, c) == [4]
    assert f[m, "C4"] == f"=B4*(1+{i}!$B$4)" and f[m, "C5"] == "=C2+C3+C4" and f[m, "C9"] == f"=-C4*{i}!$B$5" and f[m, "C10"] == "=SUM(C7:C9)" and f[s, "B4"] == f"={m}!D4"
    assert (i, "B4") not in f and (m, "B4") not in f and names_cell(msg, i, "B4") and names_cell(msg, m, "B4")                    # its typed inputs stay empty and are listed
    assert near(shown(p, m, "D11"), was) and any("$4" in r for r in snapshot(p)["charts"])                                       # nothing moved yet, and the chart has it
    edit(p, {"op": "set_cell", "sheet": i, "cell": "B4", "value": .2}, {"op": "set_cell", "sheet": m, "cell": "B4", "value": 30})
    sales = 100 * 1.1 ** 2 + 50 * 1.05 ** 2 + 30 * 1.2 ** 2
    assert near(shown(p, m, "D5"), sales) and near(shown(p, m, "D11"), sales * .4) and near(shown(p, s, "B4"), 30 * 1.2 ** 2)
    no_errors(p)


def test_the_figures_can_come_with_it(tmp_path):
    p = saved(tmp_path, segments())
    edit(p, like("Segment B", "Segment C", ("Inputs", "B3", .2), ("Model", "B3", 30)))                                            # cells of the named one
    f = formulas(p)
    assert f["Inputs", "B4"] == .2 and f["Inputs", "B3"] == .05 and f["Model", "B4"] == 30 and near(shown(p, "Model", "D5"), 100 * 1.1 ** 2 + 50 * 1.05 ** 2 + 30 * 1.2 ** 2)


# ---------------------------------------------------------------- a segment on its own sheet
def test_a_segment_on_its_own_sheet(tmp_path):
    def unit(growth, start):
        return [["GBP m", 2026, 2027], ["Growth", growth], ["Sales", start, "=B3*(1+$B$2)"], ["Costs", *[f"=-{c}3*0.7" for c in "BC"]], ["Profit", *[f"={c}3+{c}4" for c in "BC"]]]
    wb = AB.book(North=unit(.1, 80), South=unit(.04, 60), Group=[["GBP m", 2026, 2027], ["North", "=North!B5", "=North!C5"], ["South", "=South!B5", "=South!C5"], ["Group profit", "=B2+B3", "=C2+C3"]])
    p = saved(tmp_path, wb)
    was = shown(p, "Group", "C4")
    msg = edit(p, like("South", "West"))
    f = formulas(p)
    assert openpyxl.load_workbook(p).sheetnames == ["North", "South", "West", "Group"] and f["West", "C3"] == "=B3*(1+$B$2)" and ("West", "B3") not in f and ("West", "B2") not in f
    assert f["Group", "A4"] == "West" and f["Group", "C4"] == "=West!C5" and f["Group", "C5"] == "=C2+C3+C4" and near(shown(p, "Group", "C5"), was) and names_cell(msg, "West", "B3")
    edit(p, {"op": "set_cell", "sheet": "West", "cell": "B2", "value": .5}, {"op": "set_cell", "sheet": "West", "cell": "B3", "value": 10})
    assert near(shown(p, "Group", "C5"), (80 * 1.1 + 60 * 1.04 + 15) * .3)


# ---------------------------------------------------------------- a facility: a block of rows
def test_a_facility_in_a_debt_schedule(tmp_path):
    def block(name, at, amount, rate, pay):
        return [[name], ["Opening", amount, f"=B{at + 3}"], ["Repayment", -pay, -pay], ["Closing", *[f"={c}{at + 1}+{c}{at + 2}" for c in "BC"]], ["Rate", rate, f"=B{at + 4}"], ["Interest", *[f"=-{c}{at + 1}*{c}{at + 4}" for c in "BC"]], []]
    wb = AB.book(Debt=[["USD m", 2026, 2027], *block("Term loan A", 2, 400, .07, 40), *block("Term loan B", 9, 200, .09, 10), ["Total debt", *[f"={c}5+{c}12" for c in "BC"]], ["Total interest", *[f"={c}7+{c}14" for c in "BC"]]],
                 Summary=[("Debt at the end", "=Debt!C16"), ("Term loan B", "=Debt!C12")])
    p = saved(tmp_path, wb)
    was = shown(p, "Summary", "B1")
    edit(p, like("Term loan B", "Revolver"))
    f = formulas(p)
    assert where(p, "Debt", "Revolver") == [16] and f["Debt", "C17"] == "=B19" and f["Debt", "C21"] == "=-C17*C20" and f["Debt", "C23"] == "=C5+C12+C19" and f["Debt", "C24"] == "=C7+C14+C21"
    assert f["Summary", "B1"] == "=Debt!C23" and near(shown(p, "Summary", "B1"), was) and where(p, "Summary", "Revolver") == [3] and f["Summary", "B3"] == "=Debt!C19"
    edit(p, {"op": "set_range", "sheet": "Debt", "start": "B17", "values": [[50]]}, {"op": "set_range", "sheet": "Debt", "start": "B18", "values": [[-5, -5]]}, {"op": "set_cell", "sheet": "Debt", "cell": "B20", "value": .06})
    assert near(shown(p, "Summary", "B1"), 400 - 80 + 200 - 20 + 40) and near(shown(p, "Debt", "C24"), -(360 * .07 + 190 * .09 + 45 * .06))


# ---------------------------------------------------------------- a product line in columns
def test_a_product_line_in_columns(tmp_path):
    wb = AB.book(Sales=[["Month", "Bread", "Cake", "Total"], *[[m, a, b, f"=SUM(B{r}:C{r})"] for r, (m, a, b) in enumerate((("Jan", 5, 7), ("Feb", 6, 8)), 2)], ["All", "=SUM(B2:B3)", "=SUM(C2:C3)", "=SUM(D2:D3)"]],
                 Price=[("Product", "Price"), ("Bread", 2), ("Cake", 3)], Front=[("Income", "=Sales!B4*Price!B2+Sales!C4*Price!B3")])
    p = saved(tmp_path, wb)
    was = shown(p, "Front", "B1")
    edit(p, like("Cake", "Pie"))
    f = formulas(p)
    assert f["Sales", "D1"] == "Pie" and f["Sales", "E2"] == "=SUM(B2:D2)" and f["Sales", "D4"] == "=SUM(D2:D3)" and ("Sales", "D2") not in f and f["Price", "A4"] == "Pie"
    assert f["Front", "B1"] == "=Sales!B4*Price!B2+Sales!C4*Price!B3+Sales!D4*Price!B4" and near(shown(p, "Front", "B1"), was)
    edit(p, {"op": "set_range", "sheet": "Sales", "start": "D2", "values": [[1], [2]]}, {"op": "set_cell", "sheet": "Price", "cell": "B4", "value": 10})
    assert near(shown(p, "Front", "B1"), 11 * 2 + 15 * 3 + 30)


# ---------------------------------------------------------------- a scenario
def scenarios(live, options, listed):
    """Two cases side by side (C and D), the live one in B picked by the switch in B1."""
    wb = AB.book(Inputs=[["Case", options[0]], ["Driver", "Live", "Base", "High"], ["Growth", live.format(r=3), .05, .1], ["Margin", live.format(r=4), .3, .35]],
                 Model=[["EUR m", 2026, 2027], ["Sales", 100, "=B2*(1+Inputs!$B$3)"], ["Profit", "=B2*Inputs!$B$4", "=C2*Inputs!$B$4"]], Summary=[("Profit 2027", "=Model!C3")])
    dv = DataValidation(type="list", formula1=listed)
    dv.add("B1")
    wb["Inputs"].add_data_validation(dv)
    return wb


SWITCHES = {   # the live cell, the options, the drop-down, then: the live cell and the drop-down afterwards, how the new case is picked
    "choose and a typed list": ("=CHOOSE($B$1,C{r},D{r})", (1, 2), '"1,2"', "=CHOOSE($B$1,C3,D3,E3)", '"1,2,3"', 3),
    "index and a list of cells": ("=INDEX(C{r}:D{r},MATCH($B$1,$C$2:$D$2,0))", ("Base", "High"), "$C$2:$D$2", "=INDEX(C3:E3,MATCH($B$1,$C$2:$E$2,0))", "$C$2:$E$2", "Low"),
    "if and names": ('=IF($B$1="High",D{r},C{r})', ("Base", "High"), '"Base,High"', None, '"Base,High,Low"', "Low"),
}


@pytest.mark.parametrize("case", SWITCHES)
def test_a_scenario_behind_its_switch(tmp_path, case):
    live, options, listed, now, list_now, pick = SWITCHES[case]
    p = saved(tmp_path, scenarios(live, options, listed))
    was = shown(p, "Summary", "B1")
    msg = edit(p, like("High", "Low"))
    f = formulas(p)
    assert [f["Inputs", f"E{r}"] for r in (2, 3, 4)] == ["Low", .1, .35] and names_cell(msg, "Inputs", "E3") and "copy" in msg.lower()     # a copy until it is changed, and that is said
    assert (now is None or f["Inputs", "B3"] == now) and snapshot(p)["Inputs"]["lists"] == [("B1", list_now)] and near(shown(p, "Summary", "B1"), was)
    edit(p, {"op": "set_range", "sheet": "Inputs", "start": "E3", "values": [[.01], [.2]]}, {"op": "set_cell", "sheet": "Inputs", "cell": "B1", "value": pick})
    assert near(shown(p, "Summary", "B1"), 101 * .2)
    edit(p, {"op": "set_cell", "sheet": "Inputs", "cell": "B1", "value": options[1]})
    assert near(shown(p, "Summary", "B1"), 110 * .35)                                                                             # and the others still work


def test_a_roll_and_then_a_segment(tmp_path):
    p = saved(tmp_path, segments())
    edit(p, {"op": "roll_forward"})
    edit(p, like("Segment B", "Segment C"))
    f = formulas(p)
    assert f["Model", "E4"] == "=D4*(1+Inputs!$B$4)" and f["Model", "E5"] == "=E2+E3+E4"
    first = snapshot(p)
    p = saved(tmp_path, segments())
    edit(p, like("Segment B", "Segment C"))
    edit(p, {"op": "roll_forward"})
    assert snapshot(p)["cells"] == first["cells"]                                                                                 # the order makes no difference


# ---------------------------------------------------------------- refused, the file untouched
def refusals():
    yield "not there", segments(), like("Segment Z", "Segment C"), "Segment Z"
    yield "there already", segments(), like("Segment B", "Segment A"), "Segment A"
    yield "no name", segments(), {"op": "add_like", "like": "Segment B"}, "name"
    two = segments()
    two["Model"]["A12"], two["Model"]["A13"], two["Model"]["B13"] = "Staff by office", "Segment B", 12                              # the label is an office here, not the segment
    two["Model"]["A14"], two["Model"]["B14"] = "Average", "=AVERAGE(B13:B13)"
    yield "a label that stands for two things", two, like("Segment B", "Segment C"), "A13"
    typed = segments()
    typed["Model"]["D4"] = "=D2+55.125"                                                                                            # the total holds the segment as a typed number
    yield "a total that holds it as a typed number", typed, like("Segment B", "Segment C"), "D4"


@pytest.mark.parametrize("case", [c for c, *_ in refusals()])
def test_what_cant_be_told_apart_is_refused(tmp_path, case):
    _, wb, step, named = next(x for x in refusals() if x[0] == case)
    p = saved(tmp_path, wb)
    assert named in refused(p, {"op": "set_cell", "sheet": "Model", "cell": "B2", "value": 101}, step)


def test_the_audit_says_nothing_new_but_the_empty_inputs(tmp_path):
    p = saved(tmp_path, segments())
    was = [f["rule"] for f in AB.check(tmp_path, openpyxl.load_workbook(p), "was.xlsx")]
    edit(p, like("Segment B", "Segment C", ("Inputs", "B3", .2), ("Model", "B3", 30)))
    assert [f["rule"] for f in AB.check(tmp_path, openpyxl.load_workbook(p), "now.xlsx")] == was


def test_the_approval_card_of_one_more(tmp_path):
    from meshpool_harness.agent import core
    p = saved(tmp_path, segments())
    said = " ".join(core._xlsx_changes(str(p), [like("Segment B", "Segment C")])[0])
    assert "Segment C" in said and "Segment B" in said and "add_like" not in said
