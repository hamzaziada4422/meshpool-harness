"""add_like on many shapes. The rule for all: adding C to the workbook of A and B gives, cell by cell, the workbook built with A, B and C, with C's typed cells
empty. And a case behind any kind of switch gives the figure worked out here, whichever case is picked."""
import openpyxl
import pytest
from openpyxl.formatting.rule import FormulaRule
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName
from openpyxl.worksheet.datavalidation import DataValidation
from openpyxl.worksheet.table import Table

from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import edit, formulas, names_cell, refused, shown, snapshot
from tests.test_excel_like import like, near, saved, segments

A, B, C = "Segment A", "Segment B", "Segment C"
D = "Segment D"
V = {A: (100, .1, 5), B: (50, .05, 7), C: (None, None, None)}                          # start, growth, price: the new one's are not known yet


# ---------------------------------------------------------------- shapes: a workbook for any list of items
def linked(it):
    """The model takes its names from the inputs, has a share of the total and a running total."""
    n = len(it)
    return AB.book(Inputs=[["Name", "Start", "Growth"], *[[x, V[x][0], V[x][1]] for x in it]],
                   Model=[["GBP", 2026, 2027, "Share", "Running"], *[[f"=Inputs!A{r}", f"=Inputs!B{r}", f"=B{r}*(1+Inputs!C{r})", f"=C{r}/C${n + 2}", f"=C{r}" if r == 2 else f"=E{r - 1}+C{r}"] for r in range(2, n + 2)],
                          ["Total", *[f"=SUM({c}2:{c}{n + 1})" for c in "BCD"]]])


def summed_on(it):
    """A running total written as a range from the first line to its own."""
    n = len(it)
    return AB.book(Model=[["GBP", "Sales", "So far"], *[[x, V[x][0], f"=SUM(B$2:B{r})"] for r, x in enumerate(it, 2)], ["Total", f"=SUM(B2:B{n + 1})"]])


def table(it):
    wb = AB.book(Data=[["Item", "Units", "Price", "Value"], *[[x, V[x][0], V[x][2], f"=B{r}*C{r}"] for r, x in enumerate(it, 2)]], Out=[["Total", "=SUM(Items[Value])"], ["Units", "=SUM(Items[Units])"]])
    wb["Data"].add_table(Table(displayName="Items", ref=f"A1:D{len(it) + 1}"))
    return wb


def waterfall(it):
    """Each facility is paid from what the one before it leaves."""
    rows = [["USD m", 2026, 2027], ["Cash available", 90, 95], []]
    for k, x in enumerate(it):
        o = 4 + k * 6
        rows += [[x], ["Cash before", *[f"={c}{2 if k == 0 else o - 2}" for c in "BC"]], ["Balance", V[x][0], f"=B{o + 2}-B{o + 3}"], ["Paid", *[f"=MIN({c}{o + 1},{c}{o + 2})" for c in "BC"]],
                 ["Cash after", *[f"={c}{o + 1}-{c}{o + 3}" for c in "BC"]], []]
    return AB.book(Debt=[*rows, ["Total paid", *["=" + "+".join(f"{c}{7 + 6 * k}" for k in range(len(it))) for c in "BC"]]])


def merged(it):
    """Two columns to each product under one merged heading."""
    n = len(it)
    wb = AB.book(Plan=[["Month", *[y for x in it for y in (x, None)], "Total"], [None, *["Units", "Price"] * n, "Income"],
                       *[[m, *[y for x in it for y in (V[x][0], V[x][2])], "=" + "+".join(f"{L(2 + 2 * k)}{r}*{L(3 + 2 * k)}{r}" for k in range(n))] for r, m in ((3, "Jan"), (4, "Feb"))]])
    for k in range(n):
        wb["Plan"].merge_cells(start_row=1, end_row=1, start_column=2 + 2 * k, end_column=3 + 2 * k)
    return wb


def repeated(it):
    """The name stands on every line of its block."""
    rows, n = [["Unit", "Line", 2026, 2027]], len(it)
    for k, x in enumerate(it):
        o = 2 + 3 * k
        rows += [[x, "Sales", V[x][0], f"=C{o}*1.1"], [x, "Costs", f"=-C{o}*0.5", f"=-D{o}*0.5"], [x, "Profit", f"=C{o}+C{o + 1}", f"=D{o}+D{o + 1}"]]
    return AB.book(Units=[*rows, ["Group", "Profit", *["=" + "+".join(f"{c}{4 + 3 * k}" for k in range(n)) for c in "CD"]],
                          ["Group", "Sales", *[f'=SUMIF($B$2:$B${1 + 3 * n},"Sales",{c}$2:{c}${1 + 3 * n})' for c in "CD"]]])


def worded(it):
    """Its name is only ever part of a label."""
    n = len(it)
    return AB.book(Drivers=[["Driver", "Value"], *[[f"{x} growth", V[x][1]] for x in it], *[[f"{x} margin", V[x][1]] for x in it]],
                   Model=[["USD", 2026, 2027], *[[f"{x} revenue", V[x][0], f"=B{r}*(1+Drivers!$B${r})"] for r, x in enumerate(it, 2)], ["Revenue", *[f"=SUM({c}2:{c}{n + 1})" for c in "BC"]],
                          *[[f"{x} profit", *[f"={c}{2 + k}*Drivers!$B${2 + n + k}" for c in "BC"]] for k, x in enumerate(it)], ["Profit", *["=" + "+".join(f"{c}{n + 3 + k}" for k in range(n)) for c in "BC"]]])


def named(it):
    n = len(it)
    wb = AB.book(Inputs=[["Growth", "Value"], *[[x, V[x][1]] for x in it]],
                 Model=[["USD", 2026, 2027], *[[x, V[x][0], f"=B{r}*(1+Growth_{x[-1]})"] for r, x in enumerate(it, 2)], ["Total", *[f"=SUM({c}2:{c}{n + 1})" for c in "BC"]]])
    for r, x in enumerate(it, 2):
        wb.defined_names[f"Growth_{x[-1]}"] = DefinedName(f"Growth_{x[-1]}", attr_text=f"Inputs!$B${r}")
    return wb


def titled(it):
    """A heading, its lines and its own total, and the sum of those totals."""
    rows = [["USD", 2026, 2027], []]
    for k, x in enumerate(it):
        o = 3 + 5 * k
        rows += [[x], ["Sales", V[x][0], f"=B{o + 1}*1.1"], ["Costs", *[f"=-{c}{o + 1}*Rate!$B$1" for c in "BC"]], [f"{x} total", *[f"=SUM({c}{o + 1}:{c}{o + 2})" for c in "BC"]], []]
    return AB.book(P=[*rows, ["All", *["=" + "+".join(f"{c}{6 + 5 * k}" for k in range(len(it))) for c in "BC"]]], Rate=[["Rate", .4]])


def years(it):
    """Three years to each under one merged heading, and the total of each year."""
    n, at = len(it), lambda k, j: L(2 + 3 * k + j)
    wb = AB.book(P=[["USD", *[y for x in it for y in (x, None, None)], "All", None, None], ["Line", *[2026, 2027, 2028] * (n + 1)],
                    ["Sales", *[y for k, x in enumerate(it) for y in (V[x][0], f"={at(k, 0)}3*1.1", f"={at(k, 1)}3*1.1")], *["=" + "+".join(f"{at(k, j)}3" for k in range(n)) for j in range(3)]],
                    ["Costs", *[f"=-{L(2 + j)}3*0.4" for j in range(3 * n)], *["=" + "+".join(f"{at(k, j)}4" for k in range(n)) for j in range(3)]]])
    for k in range(n + 1):
        wb["P"].merge_cells(start_row=1, end_row=1, start_column=2 + 3 * k, end_column=4 + 3 * k)
    return wb


def best(it):
    """Cells that show its name since it sold most: they are no line of its own."""
    n = len(it)
    return AB.book(P=[["Name", "Sales", "Price", "Value"], *[[x, V[x][0], V[x][2], f"=B{r}*C{r}"] for r, x in enumerate(it, 2)], ["Total", f"=SUM(B2:B{n + 1})", f"=D{n + 2}/B{n + 2}", f"=SUM(D2:D{n + 1})"],
                      ["Most", f"=MAX(B2:B{n + 1})"], ["Who", f"=INDEX(A2:A{n + 1},MATCH(B{n + 3},B2:B{n + 1},0))"]], Front=[["Who sold most", f"=P!B{n + 4}"], ["Sales", f"=P!B{n + 2}"]])


def sheet_and_inputs(it):
    """A sheet of its own that reads its line among the inputs, and two lines on the group's sheet."""
    n = len(it)

    def unit(x, r):
        return [[x], ["Line", 2026, 2027], ["Sales", V[x][0], f"=B3*(1+Inputs!$B${r})"], ["Tax", *[f"=-{c}3*Inputs!$B${n + 2}" for c in "BC"]], ["Net", *[f"={c}3+{c}4" for c in "BC"]]]
    return AB.book(Inputs=[["Growth", "Value"], *[[x, V[x][1]] for x in it], ["Tax rate", .2]], **{x: unit(x, r) for r, x in enumerate(it, 2)},
                   Group=[["USD", 2026, 2027], *[[x, *[f"='{x}'!{c}5" for c in "BC"]] for x in it], ["Net", *[f"=SUM({c}2:{c}{n + 1})" for c in "BC"]], ["Sales", *["=" + "+".join(f"'{x}'!{c}3" for x in it) for c in "BC"]]])


def through_sheets(it):
    """A sheet for each, summed through them all."""
    def unit(x):
        return [["USD", 2026], ["Sales", V[x][0]], ["Costs", "=-B2*0.4"], ["Profit", "=B2+B3"]]
    return AB.book(**{x: unit(x) for x in it}, Group=[["USD", 2026], ["Profit", f"=SUM('{it[0]}:{it[-1]}'!B4)"], ["Sales", f"=SUM('{it[0]}:{it[-1]}'!B2)"]])


def across(it):
    """Columns, and a check of its own below them."""
    n, last = len(it), L(len(it) + 1)
    return AB.book(Mix=[["Product", *it, "Total"], ["Units", *[V[x][0] for x in it], f"=SUM(B2:{last}2)"], ["Price", *[V[x][2] for x in it]], ["Income", *[f"={L(k)}2*{L(k)}3" for k in range(2, n + 2)], f"=SUM(B4:{last}4)"], [],
                        ["Check", f"=SUMPRODUCT(B2:{last}2,B3:{last}3)-{L(n + 2)}4"]])


SHAPES = {f.__name__: f for f in (linked, summed_on, table, waterfall, merged, repeated, worded, named, titled, years, best, sheet_and_inputs, through_sheets, across)}
LAST = {"linked", "waterfall"}                                                        # each goes on from the one before, so the new one comes last


def cells(p) -> dict:
    return {(ws.title, c.coordinate): c.value for ws in openpyxl.load_workbook(p) for row in ws.iter_rows() for c in row if c.value is not None}


def test_the_heading_that_repeats_the_case_is_no_place_for_it(tmp_path):
    wb = pick(side('=IF($B$1="High",D{r},C{r})', "High"), '"Base,High"')
    wb["Model"]["A5"], wb["Model"]["B5"] = "Case shown", "=Inputs!B1"
    wb.create_sheet("Front").append(["=Inputs!B1", "=Model!C3"])
    p = saved(tmp_path, wb)
    was = {k: v for k, v in cells(p).items() if k[0] != "Inputs"}
    edit(p, like("High", "Low"))
    assert {k: v for k, v in cells(p).items() if k[0] != "Inputs"} == was


@pytest.mark.parametrize("shape", SHAPES)
def test_the_same_as_built_with_it(tmp_path, shape):
    p = saved(tmp_path, SHAPES[shape]([A, B]))
    edit(p, like(B, C))
    SHAPES[shape]([A, B, C]).save(tmp_path / "want.xlsx")
    assert cells(p) == cells(tmp_path / "want.xlsx")


@pytest.mark.parametrize("shape", SHAPES)
def test_the_same_when_the_first_one_is_named(tmp_path, shape):
    p = saved(tmp_path, SHAPES[shape]([A, B]))
    edit(p, like(A, C))
    SHAPES[shape]([A, B, C] if shape in LAST else [A, C, B]).save(tmp_path / "want.xlsx")
    assert cells(p) == cells(tmp_path / "want.xlsx")


@pytest.mark.parametrize("shape", [k for k in SHAPES if k not in ("named", "best")])
def test_the_same_twice(tmp_path, shape):
    """Two more, one after the other: the second time there are three to learn from."""
    V[D], order = (None, None, None), [A, B, C, D]
    p = saved(tmp_path, SHAPES[shape]([A, B]))
    edit(p, like(B, C))
    edit(p, like(C, D))
    SHAPES[shape](order).save(tmp_path / "want.xlsx")
    assert cells(p) == cells(tmp_path / "want.xlsx")


# ---------------------------------------------------------------- a case behind any kind of switch
G = {"Base": (.05, .3), "High": (.1, .35), "Low": (.01, .2)}
NAMES, NUMBERS = {k: k for k in G}, {"Base": 1, "High": 2, "Low": 3}


def pick(wb, formula1, **k):
    dv = DataValidation(**{"type": "list", "formula1": formula1, **k})
    dv.add("B1")
    wb["Inputs"].add_data_validation(dv)
    return wb


MODEL = [["EUR m", 2026, 2027], ["Sales", 100, "=B2*(1+Growth)"], ["Profit", "=B2*Margin", "=C2*Margin"]]


def cased(rows, growth, margin, **sheets):
    wb = AB.book(Inputs=rows, **sheets, Model=[[v.replace("Growth", f"Inputs!{growth}").replace("Margin", f"Inputs!{margin}") if isinstance(v, str) and v[0] == "=" else v for v in r] for r in MODEL])
    return wb


def side(live, now):
    return cased([["Case", now], ["Driver", "Live", "Base", "High"], ["Growth", live.format(r=3), .05, .1], ["Margin", live.format(r=4), .3, .35]], "$B$3", "$B$4")


def down(live, now):
    return cased([["Case", now], ["Live", live.format(c="B"), live.format(c="C")], [], ["Name", "Growth", "Margin"], ["Base", .05, .3], ["High", .1, .35]], "$B$2", "$C$2")


def by_a_name():
    wb = cased([["Case", "Base"], ["Number", "=MATCH(B1,Lists!$A$2:$A$3,0)"], ["Driver", "Live", "Base", "High"], ["Growth", "=CHOOSE($B$2,C4,D4)", .05, .1], ["Margin", "=CHOOSE($B$2,C5,D5)", .3, .35]], "$B$4", "$B$5",
               Lists=[["Cases"], ["Base"], ["High"]])
    wb.defined_names["Cases"] = DefinedName("Cases", attr_text="Lists!$A$2:$A$3")
    return pick(wb, "=Cases")


def a_sheet_each():
    one = {x: [["Driver", "Value"], ["Growth", G[x][0]], ["Margin", G[x][1]]] for x in ("Base", "High")}
    return pick(cased([["Case", 1], ["Growth", "=CHOOSE($B$1,Base!B2,High!B2)"], ["Margin", "=CHOOSE($B$1,Base!B3,High!B3)"]], "$B$2", "$B$3", **one), '"1,2"')


SWITCHES = {
    "switch": (lambda: pick(side('=_xlfn.SWITCH($B$1,"Base",C{r},"High",D{r})', "Base"), '"Base,High"'), NAMES),
    "switch, the named one is what comes else": (lambda: pick(side('=_xlfn.SWITCH($B$1,"Base",C{r},D{r})', "Base"), '"Base,High"'), NAMES),
    "switch by numbers": (lambda: pick(side("=_xlfn.SWITCH($B$1,1,C{r},2,D{r})", 1), '"1,2"'), NUMBERS),
    "if by a number between limits": (lambda: pick(side("=IF($B$1=1,C{r},D{r})", 1), "1", type="whole", operator="between", formula2="2"), NUMBERS),
    "if in if by the cells of the names": (lambda: pick(side("=IF($B$1=$C$2,C{r},IF($B$1=$D$2,D{r},0))", "Base"), "$C$2:$D$2"), NAMES),
    "if with the base for all else": (lambda: pick(side("=IF($B$1=2,D{r},C{r})", 1), '"1,2"'), NUMBERS),
    "ifs": (lambda: pick(side('=_xlfn.IFS($B$1="Base",C{r},$B$1="High",D{r})', "High"), '"Base,High"'), NAMES),
    "index by a number": (lambda: pick(side("=INDEX(C{r}:D{r},1,$B$1)", 2), '"1,2"'), NUMBERS),
    "hlookup": (lambda: pick(side("=HLOOKUP($B$1,$C$2:$D$4,ROW()-1,0)", "High"), "$C$2:$D$2"), NAMES),
    "sumproduct": (lambda: pick(side("=SUMPRODUCT(($C$2:$D$2=$B$1)*C{r}:D{r})", "High"), '"Base,High"'), NAMES),
    "each case times its flag": (lambda: pick(side("=($B$1=1)*C{r}+($B$1=2)*D{r}", 1), '"1,2"'), NUMBERS),
    "vlookup": (lambda: pick(down("=VLOOKUP($B$1,$A$5:$C$6,COLUMN({c}1),0)", "Base"), "$A$5:$A$6"), NAMES),
    "index and match down": (lambda: pick(down("=INDEX({c}$5:{c}$6,MATCH($B$1,$A$5:$A$6,0))", "Base"), "=$A$5:$A$6"), NAMES),
    "choose down": (lambda: pick(down("=CHOOSE($B$1,{c}5,{c}6)", 1), '"1,2"'), NUMBERS),
    "a list with a name on its own sheet": (by_a_name, NAMES),
    "a sheet for each case": (a_sheet_each, NUMBERS),
}


@pytest.mark.parametrize("switch", SWITCHES)
def test_every_kind_of_switch(tmp_path, switch):
    make, picks = SWITCHES[switch]
    p = saved(tmp_path, make())
    was = shown(p, "Model", "C3")
    msg = edit(p, like("High", "Low"))
    assert "copy of High" in msg and near(shown(p, "Model", "C3"), was)
    p = saved(tmp_path, make())
    given = [(s, c, G["Low"][G["High"].index(v)]) for (s, c), v in cells(p).items() if v in G["High"] and s != "Model"]
    edit(p, like("High", "Low", *given))
    for case, says in picks.items():
        edit(p, {"op": "set_cell", "sheet": "Inputs", "cell": "B1", "value": says})
        assert near(shown(p, "Model", "C3"), 100 * (1 + G[case][0]) * G[case][1]), case
    dv = openpyxl.load_workbook(p)["Inputs"].data_validations.dataValidation[0]
    assert "Low" in dv.formula1 or "3" in dv.formula1 or dv.formula2 == "3" or dv.formula1.endswith(("$E$2", "$A$7", "Cases"))


@pytest.mark.parametrize(("live", "now", "listed", "picks"), [("=OFFSET($C{r},0,$B$1-1)", 1, '"1,2"', NUMBERS), ('=CHOOSE(MATCH($B$1,{{"Base","High"}},0),C{r},D{r})', "Base", '"Base,High"', NAMES)],
                         ids=["offset", "names typed in the match"])
def test_switches_the_small_calculator_leaves_to_libreoffice(live, now, listed, picks):
    from meshpool_harness import xl_like, xl_values
    wb = pick(side(live, now), listed)
    xl_like.add(wb, {"like": "High", "name": "Low", "inputs": [{"sheet": "Inputs", "cell": "D3", "value": .01}, {"sheet": "Inputs", "cell": "D4", "value": .2}]})
    for case, says in picks.items():
        wb["Inputs"]["B1"] = says
        got, left = xl_values.worked_out(wb)
        assert not left and near(got["Model", 3, 3], 100 * (1 + G[case][0]) * G[case][1]), case


# ---------------------------------------------------------------- the look, the lists and the rules around it
def test_it_looks_like_the_named_one(tmp_path):
    wb = segments()
    ws = wb["Model"]
    for c in ws[3]:
        c.font, c.fill, c.number_format = Font(italic=True, color="0000FF"), PatternFill("solid", fgColor="DDEBF7"), '#,##0.0'
    ws.row_dimensions[3].height = 24
    ws.conditional_formatting.add("B2:D3", FormulaRule(formula=["B2<0"], font=Font(color="FF0000")))
    ws.print_area = "A1:D9"
    dv = DataValidation(type="decimal", operator="between", formula1="0", formula2="1")
    dv.add("B2:B3")
    wb["Inputs"].add_data_validation(dv)
    p = saved(tmp_path, wb)
    edit(p, like(B, C))
    ws = openpyxl.load_workbook(p)["Model"]
    assert all(ws.cell(4, k).font.i and ws.cell(4, k).fill.fgColor.rgb[-6:] == "DDEBF7" and ws.cell(4, k).number_format == "#,##0.0" for k in range(1, 5)) and ws.row_dimensions[4].height == 24
    assert [str(x.sqref) for x in ws.conditional_formatting] == ["B2:D4"] and ws.print_area.replace("$", "").endswith("A1:D11")
    assert str(openpyxl.load_workbook(p)["Inputs"].data_validations.dataValidation[0].sqref) == "B2:B4"


def test_a_table_beside_it_is_not_torn(tmp_path):
    wb = AB.book(Data=[["Segment", "Sales", None, "Office", "Staff"], [A, 100, None, "Cairo", 4], [B, 50, None, "Lyon", 6], [None, None, None, "Leeds", 9], [None, None, None, "Oslo", 2], ["Total", "=SUM(B2:B3)", None, "All", "=SUM(E2:E5)"]])
    p = saved(tmp_path, wb)
    edit(p, like(B, C))
    f = formulas(p)
    assert f["Data", "A4"] == C and f["Data", "D4"] == "Leeds" and f["Data", "E6"] == "=SUM(E2:E5)" and f["Data", "B6"] == "=SUM(B2:B4)"      # its line was free, so nothing had to move


def test_a_number_of_its_own_in_a_formula_is_named(tmp_path):
    wb = AB.book(Model=[["USD", 2026, 2027], [A, 100, "=B2*1.1"], [B, 50, "=B3*1.05"], ["Total", "=B2+B3", "=C2+C3"]])
    p = saved(tmp_path, wb)
    msg = edit(p, like(B, C))
    assert formulas(p)["Model", "C4"] == "=B4*1.05" and names_cell(msg.split("own in them")[1], "Model", "C4")


def test_the_only_one_of_its_kind(tmp_path):
    wb = AB.book(Debt=[["USD m", 2026, 2027], ["Term loan"], ["Opening", 200, "=B5"], ["Repayment", -10, -10], ["Closing", "=B3+B4", "=C3+C4"], ["Interest", "=-B3*0.05", "=-C3*0.05"], [], ["Net debt", "=B5", "=C5"]])
    p = saved(tmp_path, wb)
    msg = edit(p, like("Term loan", "Revolver"))
    f = formulas(p)
    assert f["Debt", "A8"] == "Revolver" and f["Debt", "C9"] == "=B11" and f["Debt", "B11"] == "=B9+B10" and names_cell(msg, "Debt", "B9")
    assert "alone" in msg and names_cell(msg.split("alone")[1], "Debt", "B14")                                                  # =B5: nothing shows that it is a sum, so it is named


# ---------------------------------------------------------------- what must raise nothing, and what is left and named
def test_other_things_with_its_name_are_left_and_named(tmp_path):
    wb = segments()
    wb["Summary"]["A6"] = "Segment B was bought in 2024."
    wb.create_sheet("Orders")
    for row in (["Date", "Segment", "Amount"], ["2 Jan", B, 5], ["3 Jan", A, 6], ["4 Jan", B, 7], ["5 Jan", A, 3], ["6 Jan", B, 9]):
        wb["Orders"].append(row)
    p = saved(tmp_path, wb)
    before = {k: v for k, v in cells(p).items() if k[0] == "Orders"}
    msg = edit(p, like(B, C))
    f = cells(p)
    assert f["Summary", "A7"] == "Segment B was bought in 2024." and {k: v for k, v in f.items() if k[0] == "Orders"} == before and "Orders" in msg and names_cell(msg, "Summary", "A7")


@pytest.mark.parametrize("extra", [["Overhead", 7], ["Headcount", 150.4], ["Target", "=B4*1.2"]])
def test_a_typed_figure_that_is_no_total(tmp_path, extra):
    p = saved(tmp_path, AB.book(Model=[["USD", 2026], [A, 100], [B, 50], ["Total", "=SUM(B2:B3)"], extra]))
    edit(p, like(B, C))
    assert formulas(p)["Model", "B5"] == "=SUM(B2:B4)"


# ---------------------------------------------------------------- refused, the file untouched to the byte
def _two_lists():
    return AB.book(Model=[["USD", 2026], [A, 100], [B, 50], ["Total", "=B2+B3"]], Office=[["Where", "Staff"], ["Cairo", 4], [B, 12]])


REFUSED = {
    "a typed total": (lambda: AB.book(Model=[["USD", 2026], [A, 100], [B, 50], ["Total", 150], ["Tax", "=B4*0.2"]]), like(B, C), "B4"),
    "the same word for an office": (_two_lists, like(B, C), "Office!A3"),
    "an average that would move": (lambda: AB.book(Model=[["USD", "Sales", "Tax"], [A, 100, "=B2*0.2"], [B, 50, "=B3*0.2"], ["Average tax", None, "=AVERAGE(C2:C3)"]]), like(B, C), "C5"),
    "something behind the cases to choose from": (lambda: pick(side("=CHOOSE($B$1,C{r},D{r},0)", 1), '"1,2"'), like("High", "Low"), "B3"),
    "a figure for a cell that is worked out": (segments, like(B, C, ("Model", "C3", 9)), "C3"),
    "a figure for a cell of another one": (segments, like(B, C, ("Model", "B2", 9)), "B2"),
    "a name no sheet can have": (lambda: through_sheets([A, B]), like(B, "Segment C/D"), "Segment C/D"),
    "a drop-down that grows too long": (lambda: pick(side('=IF($B$1="High",D{r},C{r})', "Base"), '"Base,High,' + ",".join(f"Case number {k:03d}" for k in range(15)) + '"'), like("High", "Low and slow for years"), "255"),
}


@pytest.mark.parametrize("why", REFUSED)
def test_refused_in_one_sentence(tmp_path, why):
    make, step, says = REFUSED[why]
    assert says in refused(saved(tmp_path, make()), step)


def test_a_line_without_a_figure_of_its_own_is_refused_and_why(tmp_path):
    """Costs are a share of the sales: a copy of them would count the same costs twice."""
    p = EB.make("french", tmp_path)
    msg = refused(p, like("Charges", "Loyers"))
    assert names_cell(msg, "Synthèse", "B1") and "twice" in msg


def test_the_sheet_says_which_one_is_meant(tmp_path):
    p = saved(tmp_path, _two_lists())
    msg = edit(p, {**like(B, C), "sheet": "Model"})
    f = formulas(p)
    assert f["Model", "B5"] == "=B2+B3+B4" and ("Office", "A4") not in f and names_cell(msg, "Office", "A3")
    assert "Notes" in refused(saved(tmp_path, _two_lists()), {**like(B, C), "sheet": "Notes"})


@pytest.mark.parametrize(("book", "old", "new", "says"), [("hidden", "Asia", "Africa", {("Model", "A4"): "Revenue: Africa", ("Model", "D6"): "=SUM(D2:D5)", ("Model", "E14"): "=E12+E13"}),
                                                          ("tracker", "Fuel", "Parking", {("By type", "A4"): "Parking", ("By type", "C4"): "=B4/$B$6", ("By type", "B6"): "=SUM(B2:B5)"}),
                                                          ("linked", "Costs", "Rent", {("Model", "A4"): "Rent", ("Model", "C5"): "=C2+C3+C4"}),
                                                          ("down", "Capex", "Leases", {("Plan", "E1"): "Leases", ("Plan", "F3"): "=C3+D3+E3", ("Summary", "B2"): "=Plan!F5"}),
                                                          ("names", "Tax", "Levy", {("Inputs", "A5"): "Levy", ("Model", "C7"): "=-C5*Inputs!$B$5", ("Model", "C8"): "=C5+C6+C7"})])
def test_in_workbooks_of_other_tests(tmp_path, book, old, new, says):
    p = EB.make(book, tmp_path)
    edit(p, like(old, new))
    f = formulas(p)
    assert {k: f.get(k) for k in says} == says


def test_the_figures_can_be_what_keeps_an_average_whole(tmp_path):
    p = saved(tmp_path, REFUSED["an average that would move"][0]())
    edit(p, like(B, C, ("Model", "B3", 30)))
    assert near(shown(p, "Model", "C5"), (20 + 10 + 6) / 3)


@pytest.mark.parametrize("shape", ["linked", "waterfall", "repeated", "across"])
def test_the_audit_finds_nothing_new_once_the_figures_are_in(tmp_path, shape):
    p = saved(tmp_path, SHAPES[shape]([A, B]))
    was = [f["rule"] for f in AB.check(tmp_path, openpyxl.load_workbook(p), "was.xlsx")]
    given = [(s, c, 20 if v > 1 else .02) for (s, c), v in cells(p).items() if v in V[B] and not isinstance(v, str)]
    edit(p, like(B, C, *given))
    assert [f["rule"] for f in AB.check(tmp_path, openpyxl.load_workbook(p), "now.xlsx")] == was


def test_a_series_for_it_keeps_the_others(tmp_path):
    p = saved(tmp_path, segments())
    edit(p, like(B, C))
    refs = " ".join(snapshot(p)["charts"])
    assert all(f"$D${k}" in refs for k in (2, 3, 4)) and EB.shown(p, "Model", "D3") is not None
