"""A model rolls forward one month, quarter or year with one step: the new period on every sheet that shares the timeline, every range that ended on the last
one a period longer, typed figures carried and named, actuals in the place of forecasts (PR 3 part b). Results are compared with plain Python."""
import datetime as dt
from pathlib import Path

import openpyxl
import pytest
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Font, PatternFill

from meshpool_harness.agent import office_mcp_server as OM
from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import edit, formulas, make, names_cell, refused, shown, snapshot

APP = Path(__file__).resolve().parents[1]
ROLL = {"op": "roll_forward"}


def saved(tmp_path, wb, name="b.xlsx"):
    p = tmp_path / name
    wb.save(p)
    return EB.as_excel(p)


def near(a, b):
    return isinstance(a, (int, float)) and abs(a - b) < 1e-6 * max(1, abs(b))


def new_findings(tmp_path, was: Path, now: Path) -> list:
    """What the audit of part (a) says of the rolled file and did not say of the first, whatever the cell."""
    before = [f["rule"] for f in AB.check(tmp_path, openpyxl.load_workbook(was), "was.xlsx")]
    out = []
    for f in AB.check(tmp_path, openpyxl.load_workbook(now), "now.xlsx"):
        if f["rule"] in before:
            before.remove(f["rule"])
        else:
            out.append(f"{f['where']} [{f['rule']}] {f['message'][:120]}")
    return out


def appendix_by_hand(years, growth=.1, margin=.3, tax=.25, start=100, da=-5):
    rev = [start * (1 + growth) ** k for k in range(years)]
    ebitda = [r * margin for r in rev]
    ebit = [e + da for e in ebitda]
    return rev, ebitda, ebit, [-e * tax for e in ebit], [e * (1 - tax) for e in ebit]


# ---------------------------------------------------------------- Appendix B: add a year with a chart, a name, a colour rule and a drop-down in place
def test_a_year_is_added_to_the_small_model(tmp_path):
    p = make("appendix", tmp_path)
    msg = edit(p, ROLL)
    f, s = formulas(p), snapshot(p)
    assert [f["Model", f"E{r}"] for r in range(1, 8)] == [2028, "=D2*(1+Inputs!$B$2)", "=E2*Inputs!$B$3", -5, "=SUM(E3:E4)", "=-E5*Inputs!$B$4", "=E5+E6"]
    for r, line in zip((2, 3, 5, 6, 7), appendix_by_hand(4), strict=True):
        assert all(near(shown(p, "Model", f"{c}{r}"), v) for c, v in zip("BCDE", line, strict=True)), r
    assert f["Summary", "B2"] == "=SUM(Model!B7:E7)" and near(shown(p, "Summary", "B2"), sum(appendix_by_hand(4)[-1]))
    assert f["Summary", "B1"] == "=Model!D7" and names_cell(msg, "Summary", "B1")                                    # "Net 2027" keeps its year
    assert s["names"] == {"net": "Model!$B$7:$E$7"} and s["Model"]["colours"][0][0] == "B7:E7" and s["Model"]["print"].replace("$", "").endswith("A1:E7")
    assert sorted(r.replace("'", "").replace("$", "") for r in s["charts"]) == ["Model!A2", "Model!B1:E1", "Model!B2:E2"] and s["Inputs"]["lists"] == [("B5", '"Base,High,Low"')]
    assert names_cell(msg, "Model", "E4") and "-5" in msg                                                            # a typed figure is carried and named
    m = openpyxl.load_workbook(p)["Model"]
    assert m["E2"].number_format == "#,##0.0" and m["E4"].font.color.rgb == m["D4"].font.color.rgb and s["Model"]["panes"] == "B2"


@pytest.mark.parametrize("step", [{**ROLL, "periods": 2}, {**ROLL, "to": "2029"}, {**ROLL, "to": 2029}, {"op": "roll_model", "periods": 2}, {"op": "roll", "to": "2029"}, {"op": "add_periods", "periods": 2}, {"op": "add_period", "to": "2029"}], ids=str)
def test_two_years_at_once_are_as_right_as_one_after_the_other(tmp_path, step):
    p = make("appendix", tmp_path)
    edit(p, step)
    once = snapshot(p)
    p = make("appendix", tmp_path)
    edit(p, ROLL)
    edit(p, ROLL)
    assert snapshot(p) == once and near(shown(p, "Summary", "B2"), sum(appendix_by_hand(5)[-1]))


# ---------------------------------------------------------------- other timelines
def test_quarters_go_on_in_the_next_year(tmp_path):
    p = make("quarterly", tmp_path)
    msg = edit(p, ROLL)
    f = formulas(p)
    assert [f["Model", f"F{r}"] for r in range(1, 7)] == ["Q1 27E", "=E2*(1+Inputs!$B$2)", "=F2*Inputs!$B$3", "=Inputs!$B$4", "=F3+F4", "=E6+F5"]
    flows = [40 * 1.03 ** k * .25 - 2 for k in range(5)]
    assert near(shown(p, "Summary", "B2"), sum(flows)) and f["Summary", "B2"] == "=SUM(Model!B5:F5)"
    assert f["Summary", "B1"] == "=Model!F6" and near(shown(p, "Summary", "B1"), 100 + sum(flows)) and names_cell(msg, "Summary", "B1")         # the closing balance is the end


def test_months_that_are_dates(tmp_path):
    p = make("monthly", tmp_path)
    msg = edit(p, ROLL)
    f, ws = formulas(p), openpyxl.load_workbook(p)["Months"]
    assert ws["N1"].value == dt.datetime(2027, 1, 1) and ws["N1"].number_format == ws["M1"].number_format
    assert f["Months", "N2"] == "=M2*(1+Inputs!$B$2)" and f["Months", "N4"] == -12 and names_cell(msg, "Months", "N4") and f["Summary", "B1"] == "=SUM(Months!B5:N5)"


def test_periods_down_the_side(tmp_path):
    p = make("down", tmp_path)
    msg = edit(p, ROLL)
    f = formulas(p)
    assert [f["Plan", f"{c}6"] for c in "ABCDE"] == [2030, "=B5*(1+Inputs!$B$2)", "=B6*Inputs!$B$3", -4, "=C6+D6"]
    assert f["Summary", "B1"] == "=SUM(Plan!E2:E6)" and f["Summary", "B2"] == "=Plan!E5" and names_cell(msg, "Plan", "D6") and names_cell(msg, "Summary", "B2")
    assert near(shown(p, "Summary", "B1"), sum(60 * 1.08 ** k * .4 - 4 for k in range(5)))


def test_arabic_and_french_headings_go_on_in_their_own_form(tmp_path):
    p = make("arabic", tmp_path)
    edit(p, ROLL)
    f = formulas(p)
    assert f["النموذج", "E1"] == "٢٠٢٨" and f["الملخص", "B1"] == "=SUM(النموذج!B3:E3)" and f["الملخص", "B2"] == "=النموذج!D3"
    assert near(shown(p, "الملخص", "B1"), sum(900 * 1.1 ** k * .35 for k in range(4))) and openpyxl.load_workbook(p)["النموذج"].sheet_view.rightToLeft
    p = make("french", tmp_path)
    edit(p, {**ROLL, "to": "T4 2026"})
    f = formulas(p)
    assert [f["Résultat", f"{c}1"] for c in "BCDE"] == ["T1 2026", "T2 2026", "T3 2026", "T4 2026"] and f["Synthèse", "B1"] == "=SUM(Résultat!B4:E4)"
    assert near(shown(p, "Synthèse", "B1"), sum(820 * 1.02 ** k * .3 for k in range(4)))


HEADS = {"FY25": ("FY26", "FY27"), "2026E": ("2027E", "2028E"), "Mar-26": ("Jun-26", "Sep-26"), "Q3 2026": ("Q4 2026", "Q1 2027"), "Dec 2026": ("Jan 2027", "Feb 2027"), "2025/26": ("2026/27", "2027/28"),
         "H1 2026": ("H2 2026", "H1 2027"), "3Q26": ("4Q26", "1Q27"), "mars 2026": ("avr. 2026", "mai 2026"), "يناير ٢٠٢٦": ("فبراير ٢٠٢٦", "مارس ٢٠٢٦")}


@pytest.mark.parametrize("first", HEADS)
def test_a_heading_goes_on_as_it_is_written(tmp_path, first):
    second, third = HEADS[first]
    p = saved(tmp_path, AB.book(M=[["", first, second], ["Sales", 10, "=B2*1.1"], ["Costs", -4, "=B3*1.05"], ["Net", "=B2+B3", "=C2+C3"]]))
    edit(p, ROLL)
    assert [formulas(p)["M", f"D{r}"] for r in range(1, 5)] == [third, "=C2*1.1", "=C3*1.05", "=D2+D3"]


def test_the_new_period_goes_before_a_total_and_a_terminal_column(tmp_path):
    m = [["USD m", "Jan 2026", "Feb 2026", "Mar 2026", "Total"], ["Sales", 5, "=B2*1.1", "=C2*1.1", "=SUM(B2:D2)"], ["Rent", -1, -1, -1, "=SUM(B3:D3)"], ["Net", *[f"={c}2+{c}3" for c in "BCDE"]]]
    p = saved(tmp_path, AB.book(M=m))
    edit(p, ROLL)
    f = formulas(p)
    assert f["M", "E1"] == "Apr 2026" and f["M", "F1"] == "Total" and f["M", "F2"] == "=SUM(B2:E2)" and f["M", "E2"] == "=D2*1.1" and f["M", "F4"] == "=F2+F3"
    v = [["USD m", 2026, 2027, 2028, "Terminal"], ["Cash flow", 10, "=B2*(1+I!$B$1)", "=C2*(1+I!$B$1)", "=D2*(1+I!$B$1)/(I!$B$2-I!$B$1)"], ["Factor", *[f"=1/(1+I!$B$2)^({c}1-2025)" for c in "BCD"], "=D3"],
         ["Present value", *[f"={c}2*{c}3" for c in "BCDE"]]]
    p = saved(tmp_path, AB.book(I=[("Growth", .02), ("Rate", .1)], V=v, S=[("Value", "=SUM(V!B4:E4)"), ("Net present value of the flows", "=NPV(I!B2,V!B2:D2)")]))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["V", "E1"] == 2029 and f["V", "F1"] == "Terminal" and f["V", "F2"] == "=E2*(1+I!$B$1)/(I!$B$2-I!$B$1)" and f["V", "F3"] == "=E3" and names_cell(msg, "V", "F2")
    flows = [10 * 1.02 ** k for k in range(4)]
    want = sum(x / 1.1 ** (k + 1) for k, x in enumerate(flows))
    assert near(shown(p, "S", "B2"), want) and near(shown(p, "S", "B1"), want + flows[-1] * 1.02 / .08 / 1.1 ** 4)


def test_months_and_quarters_and_a_half_year_on_one_tab(tmp_path):
    p = make("mixed", tmp_path)
    was = p.read_bytes()
    msg, err = OM.edit_office_file(str(p), [{**ROLL, "to": "Q3 2026"}], in_place=True)
    if err:                                                                                                       # a sentence is as good, half a roll isn't
        assert p.read_bytes() == was and "unknown op" not in msg and "whole number" not in msg
        return
    f, m = formulas(p), openpyxl.load_workbook(p)["Months"]
    heads = [c.value for c in m[1]][1:]
    assert [h for h in heads if h != "H1 2026"] == ["Jan 2026", "Feb 2026", "Mar 2026", "Q1 2026", "Apr 2026", "May 2026", "Jun 2026", "Q2 2026", "Jul 2026", "Aug 2026", "Sep 2026", "Q3 2026"]
    at = {h: EB.L(k) for k, h in enumerate(heads, 2)}
    assert f["Months", at["Q3 2026"] + "2"] == f"=SUM({at['Jul 2026']}2:{at['Sep 2026']}2)" and near(shown(p, "Months", at["H1 2026"] + "2"), sum(500 * 1.02 ** k for k in range(6)))
    assert near(shown(p, "Months", at["Sep 2026"] + "2"), 500 * 1.02 ** 8)


def test_every_sheet_that_shares_the_timeline_gets_it_and_one_kept_out_is_said(tmp_path):
    def two():
        wb = AB.small()
        b = wb.create_sheet("Balance")
        for r in (["USD m", 2025, 2026, 2027], ["Cash", "=Model!B7", "=B2+Model!C7", "=C2+Model!D7"]):
            b.append(r)
        return wb
    p = saved(tmp_path, two())
    edit(p, ROLL)
    f = formulas(p)
    assert f["Balance", "E1"] == 2028 and f["Balance", "E2"] == "=D2+Model!E7" and near(shown(p, "Balance", "E2"), sum(appendix_by_hand(4)[-1]))
    p = saved(tmp_path, two())
    msg = edit(p, {**ROLL, "sheet": "Model"})
    assert ("Balance", "E1") not in formulas(p) and formulas(p)["Model", "E1"] == 2028 and "Balance" in msg


def test_a_second_block_on_the_tab_isnt_cut(tmp_path):
    wb = AB.small()
    m = wb["Model"]
    for r in (["Room", "Single", "Double", "Suite", "Family", "Studio"], ["Beds", 11, 22, 33, 44, 55]):
        m.append(r)
    m["H9"] = "=SUM(B9:F9)"
    p = saved(tmp_path, wb)
    was = p.read_bytes()
    msg, err = OM.edit_office_file(str(p), [ROLL], in_place=True)
    if err:
        assert p.read_bytes() == was and "unknown op" not in msg
        return
    row = [c.value for c in openpyxl.load_workbook(p)["Model"][9]]
    got = [v for v in row if isinstance(v, int)]
    k = row.index(11)
    assert got == [11, 22, 33, 44, 55] and row[k:k + 5] == got


def test_colours_and_forms_that_mean_something_stay(tmp_path):
    wb = EB.quarterly()
    m = wb["Model"]
    for c, colour in (("B", "C6E0B4"), ("C", "FFF2CC"), ("D", "FFF2CC"), ("E", "FFF2CC")):
        m[f"{c}1"].fill = PatternFill("solid", fgColor=colour)
    m["B2"].font = Font(color="0000FF")
    m.conditional_formatting.add("B5:E5", CellIsRule(operator="lessThan", formula=["0"], fill=PatternFill("solid", bgColor="FF0000")))
    p = saved(tmp_path, wb)
    edit(p, ROLL)
    m = openpyxl.load_workbook(p)["Model"]
    assert m["F1"].fill.fgColor.rgb == m["E1"].fill.fgColor.rgb and m["B1"].fill.fgColor.rgb != m["F1"].fill.fgColor.rgb and snapshot(p)["Model"]["colours"][0][0] == "B5:F5"


# ---------------------------------------------------------------- actuals
def test_a_quarter_becomes_an_actual(tmp_path):
    p = make("quarterly", tmp_path)
    msg = edit(p, {**ROLL, "periods": 0, "actual": "Q2 26E", "actuals": [{"sheet": "Model", "cell": "C2", "value": 43, "source": "Management accounts, June 2026"}]})
    f = formulas(p)
    assert f["Model", "C1"] == "Q2 26A" and f["Model", "C2"] == 43 and f["Model", "C3"] == "=C2*Inputs!$B$3" and f["Model", "D2"] == "=C2*(1+Inputs!$B$2)" and f["Model", "E1"] == "Q4 26E"
    assert ("Model", "F1") not in f and near(shown(p, "Model", "E2"), 43 * 1.03 ** 2) and names_cell(msg, "Model", "C2")
    p = make("quarterly", tmp_path)                                                                               # and rolled in the same step
    edit(p, {**ROLL, "actual": "Q2 26E", "actuals": [{"sheet": "Model", "cell": "C2", "value": 43}]})
    f = formulas(p)
    assert f["Model", "C2"] == 43 and f["Model", "F1"] == "Q1 27E" and near(shown(p, "Model", "F2"), 43 * 1.03 ** 3)


def test_rows_with_no_figure_given_are_listed_and_keep_the_forecast(tmp_path):
    p = make("monthly", tmp_path)
    msg = edit(p, {**ROLL, "periods": 0, "actual": "Jul 2026", "actuals": [{"sheet": "Months", "cell": "H2", "value": 240}]})
    f, m = formulas(p), openpyxl.load_workbook(p)["Months"]
    assert f["Months", "H2"] == 240 and m["H2"].font.color is not None and m["H2"].font.color.rgb == m["G2"].font.color.rgb and f["Months", "I2"] == "=H2*(1+Inputs!$B$2)"
    assert f["Months", "H4"] == -12 and names_cell(msg, "Months", "H4") and f["Months", "H3"] == "=-H2*Inputs!$B$3"


def test_a_figure_goes_where_the_workbook_types_it(tmp_path):
    wb = AB.book(Actuals=[["USD m", "2025A", "2026E", "2027E"], ["Sales", 100, None, None]],
                 Model=[["USD m", "2025A", "2026E", "2027E"], ["Sales", "=Actuals!B2", "=B2*1.1", "=C2*1.1"], ["Costs", -60, "=-C2*0.6", "=-D2*0.6"], ["Net", "=B2+B3", "=C2+C3", "=D2+D3"]])
    p = saved(tmp_path, wb)
    edit(p, {**ROLL, "periods": 0, "actual": "2026E", "actuals": [{"sheet": "Model", "cell": "C2", "value": 111}, {"sheet": "Model", "cell": "C3", "value": -65}]})
    f = formulas(p)
    assert f["Actuals", "C2"] == 111 and f["Model", "C2"] == "=Actuals!C2" and f["Model", "C3"] == -65 and f["Model", "C1"] == "2026A" and near(shown(p, "Model", "D2"), 111 * 1.1)


def test_actuals_that_dont_add_up_are_said_and_not_forced(tmp_path):
    wb = AB.book(M=[["EUR m", "2025A", "2026E"], ["Bread", 50, "=B2*1.1"], ["Cake", 40, "=B3*1.1"], ["Total sales", "=B2+B3", "=C2+C3"]])
    p = saved(tmp_path, wb)
    msg = edit(p, {**ROLL, "periods": 0, "actual": "2026E", "actuals": [{"sheet": "M", "cell": "C2", "value": 56}, {"sheet": "M", "cell": "C3", "value": 41}, {"sheet": "M", "cell": "C4", "value": 100}]})
    f = formulas(p)
    assert f["M", "C4"] == "=C2+C3" and f["M", "C2"] == 56 and names_cell(msg, "M", "C4") and "97" in msg and "100" in msg
    p = saved(tmp_path, wb)                                                                                       # a total that ties is no matter
    edit(p, {**ROLL, "periods": 0, "actual": "2026E", "actuals": [{"sheet": "M", "cell": "C2", "value": 56}, {"sheet": "M", "cell": "C3", "value": 44}, {"sheet": "M", "cell": "C4", "value": 100}]})
    assert formulas(p)["M", "C4"] == "=C2+C3" and shown(p, "M", "C4") == 100


# ---------------------------------------------------------------- refused: one sentence, the file untouched
def refusals():
    yield "a list has no periods", AB.tracker(), ROLL
    yield "no labels", AB.book(M=[[None, None, None], [None, 5, "=B2*2"]]), ROLL
    yield "a gap", AB.book(M=[["", 2025, 2026, 2028], ["Sales", 1, "=B2*2", "=C2*2"]]), ROLL
    yield "backwards", AB.small(), {**ROLL, "to": "2026"}
    yield "the last period already", AB.small(), {**ROLL, "to": "2027"}
    yield "another kind of period", AB.small(), {**ROLL, "to": "Q3 2028"}
    yield "no such period", AB.small(), {**ROLL, "periods": 0, "actual": "2031", "actuals": [{"sheet": "Model", "cell": "C2", "value": 1}]}
    yield "nothing asked", AB.small(), {**ROLL, "periods": 0}
    yield "a new error", AB.book(M=[["", 2025, 2026, 2027], ["Years left", "=2028-B1", "=2028-C1", "=2028-D1"], ["A year", "=90/B2", "=90/C2", "=90/D2"]]), ROLL
    yield "a figure for another period", AB.small(), {**ROLL, "periods": 0, "actual": "2026", "actuals": [{"sheet": "Model", "cell": "D2", "value": 1}]}


@pytest.mark.parametrize("case", [c for c, _, _ in refusals()])
def test_what_cant_be_rolled_is_refused(tmp_path, case):
    _, wb, step = next(x for x in refusals() if x[0] == case)
    p = saved(tmp_path, wb)
    refused(p, {"op": "add_sheet", "name": "Notes"}, step)


def test_a_check_that_held_still_holds_or_the_roll_is_refused(tmp_path):
    p = make("hidden", tmp_path)                                                                                  # its check counts six repayments, typed
    was = p.read_bytes()
    msg, err = OM.edit_office_file(str(p), [ROLL], in_place=True)
    assert "unknown op" not in msg and (p.read_bytes() == was if err else shown(p, "Checks", "B2") == "OK" and formulas(p)["Model", "H1"] == 2031)


# ---------------------------------------------------------------- right files stay right
@pytest.mark.parametrize("name", ["appendix", "quarterly", "monthly", "down", "arabic", "french"])
def test_the_audit_says_nothing_new_of_a_rolled_model(tmp_path, name):
    p = make(name, tmp_path)
    was = tmp_path / "first.xlsx"
    was.write_bytes(p.read_bytes())
    edit(p, ROLL)
    assert not new_findings(tmp_path, was, p)
    assert not [k for k, v in EB.worked_out(p).items() if str(v).startswith("#")]


@pytest.mark.parametrize("sample", ["engines/office_kits/excel/examples/Example_LBO.xlsx", "../audit_samples/dcf/three_statement_model.xlsx"])
def test_the_larger_samples_roll_a_year(tmp_path, sample):
    def heads(b):
        return {s: max(sum(1 for h in hs.values() if h.period) for hs in rows.values()) for s, rows in b.head_rows.items() if rows}
    from engines.sheets.graph import Book
    p = tmp_path / "model.xlsx"
    p.write_bytes((APP / sample).read_bytes())
    was = Book(openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True))
    bad = {k for k, v in EB.stored(p).items() if str(v).startswith("#")}
    edit(p, ROLL)
    now = Book(openpyxl.load_workbook(p), openpyxl.load_workbook(p, data_only=True))
    a, b = heads(was), heads(now)
    assert {s for s, n in a.items() if n >= 4} and all(b[s] == n + 1 for s, n in a.items() if n >= 4), (a, b)
    assert {k for k, v in EB.stored(p).items() if str(v).startswith("#")} <= bad and not [k for k, v in EB.stored(p).items() if v is None]


def test_a_roll_and_its_step_back_give_the_first_workbook(tmp_path):
    p = make("appendix", tmp_path)
    was = snapshot(p)
    edit(p, ROLL)
    edit(p, {"op": "delete_columns", "sheet": "Model", "column": "E"})
    assert snapshot(p) == was


def test_the_approval_card_of_a_roll(tmp_path):
    from meshpool_harness.agent import core
    p = make("appendix", tmp_path)
    said = " ".join(core._xlsx_changes(str(p), [{**ROLL, "to": "2029"}])[0])
    assert "roll" in said and "2029" in said and "roll_forward" not in said
