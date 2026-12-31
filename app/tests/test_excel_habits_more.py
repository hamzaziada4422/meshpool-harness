"""The workbook's own habits beyond the first examples (test_excel_habits.py): units and scales, headings, fills, links, lists, actuals, and what stays as it was typed."""
import datetime as dt

import openpyxl
import pytest
from openpyxl.styles import Font, PatternFill

from meshpool_harness.agent import office_mcp_server as OM
from tests import audit_books as AB
from tests.edit_books import BLUE, edit, formulas, make, names_cell

GREEN, YELLOW = Font(color="00B050"), PatternFill("solid", fgColor="FFFFCC")


def put(sheet, cell, value, **more):
    return {"op": "set_cell", "sheet": sheet, "cell": cell, "value": value, **more}


def saved(wb, tmp_path, name="b.xlsx"):
    p = tmp_path / name
    wb.save(p)
    return p


def said(p, *steps) -> str:
    """The reply without the path, which can hold any word."""
    return edit(p, *steps).replace(str(p), "")


# ---------------------------------------------------------------- rates
def rates(**formats):
    """Growth is added to 1, the share multiplies, the days are neither."""
    wb = AB.book(Inputs=[("Input", "Value"), ("Growth", .1), ("Share", .3), ("Days", 45)], Model=[("EUR m", 2026, 2027), ("Sales", 100, "=B2*(1+Inputs!$B$2)"), ("Costs", "=-B2*Inputs!$B$3", "=-C2*Inputs!$B$3"),
                                                                                                 ("Debtors", "=B2*Inputs!$B$4/365", "=C2*Inputs!$B$4/365")])
    for cell, fmt in formats.items():
        wb["Inputs"][cell].number_format = fmt
    return wb


def test_a_rate_without_a_percent_format_is_known_by_what_reads_it(tmp_path):
    p = saved(rates(), tmp_path)
    msg = said(p, put("Inputs", "B2", 8))                               # =...(1+B2): 8 would be 800%
    assert formulas(p)["Inputs", "B2"] == .08 and "0.08" in msg and "0.1" in msg


def test_a_share_that_only_multiplies_is_written_and_named(tmp_path):
    p = saved(rates(), tmp_path)
    msg = said(p, put("Inputs", "B3", 35))                              # nothing proves that 35 is a rate
    assert formulas(p)["Inputs", "B3"] == 35 and names_cell(msg, "Inputs", "B3") and '"35%"' in msg
    msg = said(p, put("Inputs", "B4", 60))                              # the reply may tell by how many % a result moved
    assert "was meant" not in msg and '"60%"' not in msg and formulas(p)["Inputs", "B4"] == 60


@pytest.mark.parametrize(("old", "typed", "want"), [(.9, 1.2, 1.2), (.02, 1.5, .015), (.8, 1, 1), (.03, 1, .01), (2.5, 3, 3), (2.5, 250, 2.5), (.1, "1,5", .015), (.1, "250%", 2.5), (.1, 100, 1)])
def test_a_rate_of_over_100_percent_is_told_from_a_number_of_percent(tmp_path, old, typed, want):
    wb = rates(B2="0.0%")
    wb["Inputs"]["B2"] = old
    p = saved(wb, tmp_path)
    edit(p, put("Inputs", "B2", typed))
    assert formulas(p)["Inputs", "B2"] == pytest.approx(want)


def test_a_small_number_that_may_be_a_percentage_is_named(tmp_path):
    wb = rates(B2="0.00%")
    wb["Inputs"]["B2"] = .005
    p = saved(wb, tmp_path)
    msg = said(p, put("Inputs", "B2", .5))
    assert formulas(p)["Inputs", "B2"] == .5 and "50%" in msg and '"0.5%"' in msg


def test_whole_number_rates_by_name_by_link_and_by_the_unit(tmp_path):
    from openpyxl.workbook.defined_name import DefinedName
    wb = AB.book(Inputs=[("Input", "Value"), ("Growth", 6), ("Margin", 32), ("Discount, %", 5), ("Price", 35)],
                 Model=[("k", 1, 2), ("Growth used", "=Inputs!B2"), ("Sales", 100, "=B3*(1+B2/100)"), ("Profit", "=B3*margin%", "=C3*margin%")])
    wb.defined_names["margin"] = DefinedName("margin", attr_text="Inputs!$B$3")
    p = saved(wb, tmp_path)
    edit(p, *[put("Inputs", f"B{r}", v) for r, v in ((2, "8%"), (3, "33,5%"), (4, "7 %"))])
    got = formulas(p)
    assert [got["Inputs", f"B{r}"] for r in (2, 3, 4)] == [8, 33.5, 7]
    msg = said(p, put("Inputs", "B2", .08))
    assert formulas(p)["Inputs", "B2"] == .08 and "0.08%" in msg and "write 8" in msg


def test_rates_in_a_new_line_of_a_list(tmp_path):
    wb = AB.book(Deals=[("Client", "Discount", "Fee, %", "Units"), ("A", .1, 5, 10), ("B", .15, 7, 20), ("C", .2, 6, 30)])
    for r in (2, 3, 4):
        wb["Deals"][f"B{r}"].number_format = "0%"
    p = saved(wb, tmp_path)
    msg = said(p, {"op": "add_row", "sheet": "Deals", "values": ["D", 12, "8%", 40]})
    got = openpyxl.load_workbook(p)["Deals"]
    assert [c.value for c in got[5]] == ["D", .12, 8, 40] and got["B5"].number_format == "0%" and "12%" in msg
    assert got["C5"].number_format == "General"


def test_a_table_written_cell_by_cell_takes_nothing_from_the_column_beside(tmp_path):
    p = saved(AB.book(S=[("Client", "Growth", "Margin", "Units")]), tmp_path)
    edit(p, {"op": "set_range", "sheet": "S", "start": "A2", "values": [["A", "8%", "30%", 5], ["B", "9%", "31%", 6]]})
    got = openpyxl.load_workbook(p)["S"]
    assert [c.value for c in got[2]] == ["A", .08, .3, 5] and got["D2"].number_format == got["D3"].number_format == "General" and got["D3"].value == 6


def test_an_empty_cell_under_a_rate_is_no_rate(tmp_path):
    wb = rates(B2="0%", B3="0%", B4="0%")
    wb["Inputs"]["A5"] = "Price"
    p = saved(wb, tmp_path)
    edit(p, put("Inputs", "B5", 20))
    assert formulas(p)["Inputs", "B5"] == 20


# ---------------------------------------------------------------- D6: units, decimal commas, Arabic digits
UNITS = [("USD 000", "1.5m", 1500), ("USD 000", "$2.25 million", 2250), ("USD 000", "900k", 900), ("INR lakh", "2 crore", 200), ("INR lakh", "12 lakh", 12), ("EUR m", "1,5 Mio", 1.5), ("EUR m", "2bn", 2000),
         ("ألف جنيه", "١٫٥ مليون", 1500), ("ألف جنيه", "2 مليون", 2000), ("USD 000", "(1.5m)", -1500), ("USD 000", "1 250,5", 1250.5), ("USD 000", "١٬٢٥٠", 1250), ("USD 000", "1,250", 1250), ("USD 000", "0,125", .125)]


@pytest.mark.parametrize(("unit", "typed", "want"), UNITS)
def test_an_amount_is_written_in_the_unit_of_its_sheet(tmp_path, unit, typed, want):
    p = saved(AB.book(S=[(unit, 2025, 2026, 2027), ("Sales", 1100, 1200, 1300)]), tmp_path)
    msg = said(p, put("S", "D2", typed))
    assert formulas(p)["S", "D2"] == pytest.approx(want)
    if any(c.isalpha() for c in typed):
        assert names_cell(msg, "S", "D2") and unit in msg                # what it was read as, and why


def test_an_amount_whose_unit_cant_be_told_is_not_written(tmp_path):
    from meshpool_harness.agent import office_mcp_server as OM
    p = saved(AB.book(S=[("", 2025, 2026, 2027), ("Sales", 3, 4000, 2000000)]), tmp_path)
    was = p.read_bytes()
    msg, err = OM.edit_office_file(str(p), [put("S", "D2", "1.5m")], in_place=True)
    assert err and p.read_bytes() == was and names_cell(msg, "S", "D2")
    p = saved(AB.book(S=[("USD 000", 2025, 2026), ("Sales", 1100, 1200)]), tmp_path)
    msg, err = OM.edit_office_file(str(p), [put("S", "C2", "€1.5m")], in_place=True)
    assert err and "EUR" in msg and "USD" in msg


def test_a_plain_currency_over_figures_of_another_size(tmp_path):
    p = saved(AB.book(S=[("EGP", 2025, 2026), ("Sales", 1100000, 1200000), ("Tax", 1100, 1200)]), tmp_path)
    assert "EGP" in said(p, put("S", "C2", "1.5m")) and formulas(p)["S", "C2"] == 1500000
    msg = said(p, put("S", "C3", "1.5m"))                                # EGP is written over it, the figures beside it are thousands
    assert formulas(p)["S", "C3"] == 1500 and "beside" in msg


def test_an_amount_beside_figures_of_its_size_is_read_by_them(tmp_path):
    p = saved(AB.book(S=[("", 2025, 2026), ("Sales", 1450000, 1600000)]), tmp_path)
    assert "1,700,000" in said(p, put("S", "C2", "1.7m")) and formulas(p)["S", "C2"] == 1700000


def test_a_figure_of_another_size_is_written_and_named(tmp_path):
    p = saved(AB.book(S=[("USD 000", 2025, 2026, 2027), ("Sales", 1100, 1200, 1300), ("Tax", 2, 300, 4000)]), tmp_path)
    msg = said(p, put("S", "D2", 1500000))
    assert formulas(p)["S", "D2"] == 1500000 and names_cell(msg, "S", "D2") and "unit" in msg
    assert "unit" not in said(p, put("S", "D3", 100000)) and "unit" not in said(p, put("S", "D2", 9000))     # no size of its own; no other size


def test_words_with_a_number_in_a_text_cell_stay_words(tmp_path):
    p = saved(AB.book(S=[("Race", "Distance"), ("Spring", "10 km"), ("Autumn", "5k")]), tmp_path)
    edit(p, put("S", "B3", "8k"), put("S", "B2", "12 m"))
    assert formulas(p)["S", "B3"] == "8k" and formulas(p)["S", "B2"] == "12 m"


# ---------------------------------------------------------------- headings
@pytest.mark.parametrize(("heads", "typed", "want"), [(["2026E", "2027E"], 2028, "2028E"), (["2026E", "2027E"], "2028", "2028E"), (["٢٠٢٦", "٢٠٢٧"], 2028, "٢٠٢٨"), (["Q1 26E", "Q2 26E"], "Q3 2026", "Q3 26E"),
                                                      (["T1 2026", "T2 2026"], "Q3 2026", "T3 2026"), (["2026E", "2027E"], "2028A", "2028A"), (["2026E", "2027E"], "Total", "Total"), ([2026, 2027], "2028", 2028),
                                                      (["FY26", "FY27"], 2028, "FY28"), (["2026E", "2027E"], 5, 5)])
def test_a_new_heading_is_written_like_those_beside_it(tmp_path, heads, typed, want):
    wb = AB.book(S=[("EUR m", *heads), ("Sales", 10, 12)])
    for c in "BC":
        wb["S"][f"{c}1"].font = Font(bold=True)
    p = saved(wb, tmp_path)
    edit(p, put("S", "D1", typed))
    d = openpyxl.load_workbook(p)["S"]["D1"]
    assert d.value == want and (d.font.bold or want == typed or want == 2028)


def test_a_month_beside_month_ends_is_a_month_end(tmp_path):
    wb = AB.book(S=[("EUR m", dt.date(2026, 1, 31), dt.date(2026, 2, 28)), ("Sales", 10, 12)])
    for c in "BC":
        wb["S"][f"{c}1"].number_format = "mmm yy"
    p = saved(wb, tmp_path)
    edit(p, put("S", "D1", "Mar 2026"))
    d = openpyxl.load_workbook(p)["S"]["D1"]
    assert d.value == dt.datetime(2026, 3, 31) and d.number_format == "mmm yy"


# ---------------------------------------------------------------- colours and fills
def coloured():
    """Inputs blue on yellow, formulas black, links to another sheet green."""
    wb = AB.small()
    i, m = wb["Inputs"], wb["Model"]
    for r in (2, 3, 4):
        i[f"B{r}"].font, i[f"B{r}"].fill = BLUE, YELLOW
    for c in "BCD":
        m[f"{c}4"].font, m[f"{c}4"].fill = BLUE, YELLOW
        m[f"{c}3"].font = m[f"{c}6"].font = GREEN
    m["C2"].font = m["D2"].font = GREEN
    return wb


def ink(p, sheet, cell):
    from meshpool_harness import xl_habits as H
    c = openpyxl.load_workbook(p)[sheet][cell]
    return H._ink(c), H._paint(c)


def test_each_kind_of_cell_gets_the_colour_of_its_kind(tmp_path):
    p = saved(coloured(), tmp_path)
    edit(p, put("Model", "D5", 12, replace_formula=True), put("Model", "D4", "=C4"), put("Model", "C4", "=-Inputs!B2*50"), put("Model", "C3", "=C2*.3"))
    assert ink(p, "Model", "D5") == ("0000FF", "FFFFCC")                # a formula became an input
    assert ink(p, "Model", "D4") == ("", "")                            # an input became a formula
    assert ink(p, "Model", "C4") == ("00B050", "")                      # an input became a link
    assert ink(p, "Model", "C3") == ("", "")                            # a link became a formula
    assert ink(p, "Model", "B4") == ("0000FF", "FFFFCC") and ink(p, "Model", "D6") == ("00B050", "")


def test_the_colour_of_one_row_is_enough(tmp_path):
    p = make("monthly", tmp_path)                                       # six months of sales typed in blue, the plan in black; the typed rent is black, too
    edit(p, put("Months", "H2", 240, replace_formula=True), put("Months", "G2", "=F2*1.01"), put("Months", "H3", -130, replace_formula=True), put("Months", "D4", -13))
    assert [ink(p, "Months", c)[0] for c in ("H2", "G2", "H3", "D4")] == ["0000FF", "", "", ""]


def test_red_for_one_overdue_figure_is_no_habit(tmp_path):
    wb = AB.small()
    wb["Model"]["B4"].font = Font(color="FF0000")
    p = saved(wb, tmp_path)
    edit(p, put("Model", "D3", 40, replace_formula=True), put("Model", "D4", "=C4"))
    assert ink(p, "Model", "D3") == ink(p, "Model", "D4") == ("", "")


def test_a_cell_that_has_a_look_of_its_own_keeps_it(tmp_path):
    p = make("appendix", tmp_path)
    wb = openpyxl.load_workbook(p)
    wb["Model"]["E2"].number_format, wb["Model"]["E2"].fill = '0.00"x"', YELLOW
    wb.save(p)
    edit(p, put("Model", "E2", 1.5))
    e = openpyxl.load_workbook(p)["Model"]["E2"]
    assert e.number_format == '0.00"x"' and ink(p, "Model", "E2") == ("", "FFFFCC") and e.value == 1.5


# ---------------------------------------------------------------- signs
def test_what_may_change_its_sign_is_not_named(tmp_path):
    wb = AB.book(S=[("EUR m", 2025, 2026, 2027), ("Growth", .1, .12, .08), ("Change in stock", 4, -3, 5), ("Rent", -5, -5, -6)], L=[("Item", "In", "Out"), ("Desk", 5, -4), ("Lamp", 6, -2)], I=[("Fee", -2), ("Cash", 40)])
    for c in "BCD":
        wb["S"][f"{c}2"].number_format = "0%"
    p = saved(wb, tmp_path)
    assert "sign" not in said(p, put("S", "D2", "-3%"), put("S", "D3", -5), put("L", "C3", -8), put("L", "B3", 7), put("I", "B2", -10), put("S", "D4", -7))
    msg = said(p, put("I", "B1", 3))                                    # the only figure of its row: it was -2
    assert names_cell(msg, "I", "B1") and "-2" in msg and "sign" in msg


# ---------------------------------------------------------------- formulas
@pytest.mark.parametrize(("typed", "want"), [("=SUM(B2;C2)*1,5", "=SUM(B2,C2)*1.5"), ('=IF(B2>1,5;"a;b";2)', '=IF(B2>1.5,"a;b",2)'), ("=SUM({1;2})", "=SUM({1;2})"), ("=SUM(B2,C2)", "=SUM(B2,C2)"), ("=ROUND(B2;1)", "=ROUND(B2,1)")])
def test_separators_of_another_country(tmp_path, typed, want):
    p = saved(AB.small(), tmp_path)
    edit(p, put("Model", "F2", typed))
    assert formulas(p)["Model", "F2"] == want


# ---------------------------------------------------------------- actuals and one more of a kind
def test_an_actual_rate_and_amount_in_a_roll(tmp_path):
    wb = AB.book(Model=[("USD 000", "2025A", "2026E", "2027E"), ("Sales", 1000, "=B2*(1+C3)", "=C2*(1+D3)"), ("Growth", .1, .1, .1)])
    for c in "BCD":
        wb["Model"][f"{c}3"].number_format = "0.0%"
    p = saved(wb, tmp_path)
    msg = said(p, {"op": "roll_forward", "periods": 0, "actual": "2026E", "actuals": [{"sheet": "Model", "cell": "C2", "value": "1.2m"}, {"sheet": "Model", "cell": "C3", "value": 20}]})
    got = formulas(p)
    assert got["Model", "C2"] == 1200 and got["Model", "C3"] == .2 and "20%" in msg


def test_a_rate_given_for_a_new_segment(tmp_path):
    wb = AB.book(Inputs=[("Input", "Value"), ("Segment A growth", .1), ("Segment B growth", .2)],
                 Model=[("EUR m", 2026, 2027), ("Segment A", 10, "=B2*(1+Inputs!$B$2)"), ("Segment B", 20, "=B3*(1+Inputs!$B$3)"), ("Total", "=SUM(B2:B3)", "=SUM(C2:C3)")])
    for r in (2, 3):
        wb["Inputs"][f"B{r}"].number_format = "0%"
    p = saved(wb, tmp_path)
    msg = said(p, {"op": "add_like", "like": "Segment B", "name": "Segment C", "inputs": [{"sheet": "Inputs", "cell": "B3", "value": 15}, {"sheet": "Model", "cell": "B3", "value": 30}]})
    assert formulas(p)["Inputs", "B4"] == .15 and formulas(p)["Model", "B4"] == 30 and "15%" in msg


# ---------------------------------------------------------------- figures with a decimal comma, written in one go
def prices(tmp_path, values, head="Preis"):
    wb = openpyxl.Workbook()
    wb.active.title = "P"
    wb.active.append(["Ware", head])
    p = tmp_path / "p.xlsx"
    wb.save(p)
    msg, err = OM.edit_office_file(str(p), [{"op": "set_range", "sheet": "P", "start": "B2", "values": [[v] for v in values]}], in_place=True)
    assert not err, msg
    ws = openpyxl.load_workbook(p)["P"]
    return [ws.cell(r, 2).value for r in range(2, 2 + len(values))], msg


@pytest.mark.parametrize(("values", "want"), [
    (["1.234,50", "3,50", "0,5", "-12,40"], [1234.5, 3.5, .5, -12.4]),
    (["-12,40", "3,50", "2.450,00"], [-12.4, 3.5, 2450]),                          # the one that decides comes last
    (["3,50 €", "0,5", "1.250.000"], [3.5, .5, 1250000]),
    (["1 234,50 €", "17,90"], [1234.5, 17.9]),                                     # French, with its narrow space
    (["1.234,50", "1.250"], [1234.5, 1250]),
    (["(1.234,50)", "3,50"], [-1234.5, 3.5]),
    (["١٬٢٥٠٫٥", "300"], [1250.5, 300]),
])
def test_one_figure_with_a_decimal_comma_decides_for_those_beside_it(tmp_path, values, want):
    assert prices(tmp_path, values)[0] == want


@pytest.mark.parametrize(("values", "want"), [
    (["1,234.50", "3.50", "1,250"], [1234.5, 3.5, 1250]),
    (["1,234.50", "3,50"], [1234.5, 3.5]),                                         # under a figure 3,50 can only be one
    (["3,50", "1,234.50"], ["3,50", 1234.5]),                                      # both ways in one column: nothing is guessed, and it is named
    (["1,250", "12,500"], [1250, 12500]),
    (["Kap. 3,50", "siehe 1.234,50"], ["Kap. 3,50", "siehe 1.234,50"]),
    (["1,2", "see note 3"], ["1,2", "see note 3"]),
    (["31.12.2026"], None),
])
def test_other_ways_of_writing_stay_as_they_were(tmp_path, values, want):
    got, _ = prices(tmp_path, values)
    assert want is None or got == want


def test_what_nothing_decides_is_named_and_words_are_not(tmp_path):
    got, msg = prices(tmp_path, ["3,50", "0,75", 12])
    assert got == ["3,50", "0,75", 12] and "P!B2 and 1 more holds the text 3,50" in msg and "no total counts it" in msg
    assert "holds the text" not in prices(tmp_path, ["1,2", "see note 3", "3,4"], "Kapitel")[1]
    assert "holds the text" not in prices(tmp_path, ["1.234,50", "3,50"])[1]


def test_a_new_line_is_read_in_one_way(tmp_path):
    wb = openpyxl.Workbook()
    wb.active.title = "P"
    wb.active.append(["Ware", "Preis", "Rabatt"])
    p = tmp_path / "p.xlsx"
    wb.save(p)
    OM.edit_office_file(str(p), [{"op": "add_row", "sheet": "P", "values": ["Brot", "1.234,50", "3,50"]}, {"op": "set_cell", "sheet": "P", "cell": "D2", "value": "3,50 €"}], in_place=True)
    assert [c.value for c in openpyxl.load_workbook(p)["P"][2]] == ["Brot", 1234.5, 3.5, 3.5]


# ---------------------------------------------------------------- a price under a rate
def under_a_rate(tmp_path, *steps, above=(("Growth", .1),), fmt="0%"):
    wb = AB.book(P=[("Input", "Value"), *above])
    for r in range(2, 2 + len(above)):
        wb["P"][f"B{r}"].number_format = fmt
    p = saved(wb, tmp_path)
    msg = said(p, *steps)
    return [(c.value, c.number_format) for c in openpyxl.load_workbook(p)["P"]["B"]][1 + len(above):], msg


@pytest.mark.parametrize("value", [1250, "1250", "1,250", "1.250,00 ", 300, 40, "(500)"])
@pytest.mark.parametrize("op", ["add_row", "set_cell", "set_range"])
def test_a_figure_under_a_rate_is_no_rate(tmp_path, op, value):
    step = {"add_row": {"op": "add_row", "sheet": "P", "values": ["Price", value]}, "set_cell": put("P", "B3", value),
            "set_range": {"op": "set_range", "sheet": "P", "start": "A3", "values": [["Price", value]]}}[op]
    [(got, fmt)], msg = under_a_rate(tmp_path, step)
    assert got == {300: 300, 40: 40, "(500)": -500}.get(value, 1250) and "%" not in fmt and "%" not in msg


def test_below_two_rates_of_an_input_list_40_is_40(tmp_path):
    got, _ = under_a_rate(tmp_path, {"op": "add_row", "sheet": "P", "values": ["Customers", 40]}, above=(("Growth", .1), ("Margin", .3)))
    assert got == [(40, "General")]


@pytest.mark.parametrize(("value", "want"), [(.14, .14), ("0.14", .14), ("9%", .09), (1, 1), (0, 0)])
def test_what_can_be_a_rate_keeps_the_format_of_the_rate_above(tmp_path, value, want):
    got, _ = under_a_rate(tmp_path, {"op": "add_row", "sheet": "P", "values": ["South", value]}, fmt="0.0%")
    assert got == [(want, "0.0%")] or value == 1 and got[0][1] == "0.0%"


@pytest.mark.parametrize("op", ["add_row", "set_cell", "set_range"])
def test_a_rate_under_an_amount_is_shown_as_a_rate(tmp_path, op):
    step = {"add_row": {"op": "add_row", "sheet": "P", "values": ["Growth", "10%"]}, "set_cell": put("P", "B3", "10%"), "set_range": {"op": "set_range", "sheet": "P", "start": "B3", "values": [["10%"]]}}[op]
    assert under_a_rate(tmp_path, step, above=(("Price", 1250),), fmt="#,##0")[0] == [(.1, "0%")]
