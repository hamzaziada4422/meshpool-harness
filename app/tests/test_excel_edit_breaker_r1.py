"""Round 1 of the breaker on columns, roll_forward and add_like: right workbooks an ordinary person has, and what must become of them. Written without the
builders' notes. Figures are worked out by the small calculator of the app, so no LibreOffice is needed, and compared with sums made here in plain Python."""
from __future__ import annotations

import openpyxl
import pytest
from openpyxl.utils import get_column_letter as L

from meshpool_harness import xl_roll
from meshpool_harness.agent import office_mcp_server as O

ROLL = {"op": "roll_forward", "periods": 1}
GROW = [100, "=B2*1.1", "=C2*1.1", "=D2*1.1"]                   # 100, 110, 121, 133.1, and 146.41 when rolled


@pytest.fixture(autouse=True)
def _here(tmp_path, monkeypatch):
    from meshpool_harness import office_runtime
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(office_runtime, "find_soffice", lambda *a, **k: None)


def book(merge=(), **sheets):
    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    for title, rows in sheets.items():
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    for m in merge:
        wb.worksheets[0].merge_cells(m)
    wb.save("b.xlsx")


def model(*rows, summary=(), **more):
    book(Model=[["Line", 2025, 2026, 2027, 2028], *rows], Summary=list(summary) or [["Note"]], **more)


def edit(*steps):
    """(the reply, whether it was refused, {(sheet, cell): what is typed}, {(sheet, cell): result})"""
    msg, bad = O.edit_office_file("b.xlsx", list(steps), in_place=True)
    wb = openpyxl.load_workbook("b.xlsx")
    typed = {(ws.title, c.coordinate): c.value for ws in wb.worksheets for r in ws.iter_rows() for c in r if c.value is not None}
    got, _ = xl_roll.worked_out(wb)
    return msg, bad, typed, {**{k: v for k, v in typed.items() if not str(v).startswith("=")}, **{(t, f"{L(c)}{r}"): v for (t, r, c), v in got.items()}}


def words(msg):
    """The reply without the list of cells and without the line on results that LibreOffice has to work out."""
    return "\n".join(x for x in msg.split("Cells changed")[0].split("\n") if "left out, because" not in x)


def right_or_named(msg, value, want, cell):
    """The figure is right, or the reply says plainly that this cell has to be looked at: being listed as moved to the new end is no warning."""
    if value == pytest.approx(want):
        return True
    said = [s for s in words(msg).split(";") if cell in s and "moved on to the new end" not in s and "now end on the new one" not in s]
    return bool(said)


# ------------------------------------------------------------------------------------------------ roll_forward: headings
@pytest.mark.parametrize("years, heads, merge", [
    ([2026, None, None, None, 2027, None], ["Q1", "Q2", "Q3", "Q4", "Q1", "Q2"], ("B1:E1", "F1:G1")),
    (["FY26", None, None, None, "FY27", None], ["Q1", "Q2", "Q3", "Q4", "Q1", "Q2"], ()),
    ([2026, None, None, 2027, None, None], ["Oct", "Nov", "Dec", "Jan", "Feb", "Mar"], ("B1:D1", "E1:G1")),
    ([2026, None, None, None, 2027, None, None, None], ["Q1", "Q2", "Q3", "Q4"] * 2, ("B1:E1", "F1:I1")),
])
def test_quarters_under_a_year_that_is_written_once(years, heads, merge):
    n = len(heads)
    book(merge, M=[["", *years], ["", *heads], ["Sales", 10, *[f"={L(c)}3*1.1" for c in range(2, n + 1)]], ["Total to date", "=B3", *[f"={L(c)}4+{L(c + 1)}3" for c in range(2, n + 1)]]])
    msg, bad, _, v = edit(ROLL)
    assert not bad, msg
    assert v["M", f"{L(n + 2)}3"] == pytest.approx(10 * 1.1 ** n), msg
    assert v["M", f"{L(n + 2)}4"] == pytest.approx(sum(10 * 1.1 ** k for k in range(n + 1))), msg


def test_actual_and_budget_side_by_side():
    book(M=[["", "2025 Actual", "2025 Budget", "2026 Actual", "2026 Budget"], ["Sales", 100, 90, "=B2*1.1", "=C2*1.1"]])
    msg, bad, f, v = edit(ROLL)
    if not bad:                                                      # a refusal in a sentence is right, too
        assert [f["M", f"{L(c)}1"] for c in range(2, 6)] == ["2025 Actual", "2025 Budget", "2026 Actual", "2026 Budget"], msg
        new = next(k[1][0] for k, x in f.items() if x == "2027 Actual")
        assert v["M", f"{new}2"] == pytest.approx(121), msg


def test_a_heading_that_names_the_span_doesnt_stand_over_another_span():
    book(M=[["EGP m", 2024, 2025, 2026, 2027, "CAGR 24-27"], ["Sales", *GROW, "=(E2/B2)^(1/3)-1"]])
    msg, _, f, _ = edit(ROLL)
    kept, moved = f["M", "G1"] == "CAGR 24-27", "F2" in f["M", "G2"]
    assert not (kept and moved) or "24-27" in words(msg), f"{f['M', 'G2']} under 'CAGR 24-27': {msg}"


# ------------------------------------------------------------------------------------------------ roll_forward: results beside the model
def test_the_year_before_the_last_moves_with_the_last():
    model(["Sales", *GROW], summary=[["Latest year", "=Model!E2"], ["Prior year", "=Model!D2"], ["Growth", "=B1/B2-1"]])
    msg, _, _, v = edit(ROLL)
    assert right_or_named(msg, v["Summary", "B3"], .1, "Summary!B2"), f"growth {v['Summary', 'B3']}: {msg}"


def test_last_twelve_months_and_the_twelve_before():
    book(M=[["", "Q1 2025", "Q2 2025", "Q3 2025", "Q4 2025", "Q1 2026", "Q2 2026"], ["Sales", 10, 11, 12, 13, 14, 15]],
         S=[["Last four quarters", "=SUM(M!D2:G2)"], ["The four a quarter earlier", "=SUM(M!C2:F2)"], ["Change", "=B1-B2"]])
    msg, _, _, v = edit(ROLL)
    assert right_or_named(msg, v["S", "B3"], (13 + 14 + 15 + 15) - (12 + 13 + 14 + 15), "S!B2"), f"{v['S', 'B3']}: {msg}"


def test_the_growth_of_the_last_full_year_stays_one_year():
    book(M=[["", "Q1 26", "Q2 26", "Q3 26", "Q4 26", "FY26", "Q1 27", "Q2 27", "Q3 27", "Q4 27", "FY27"],
            ["Sales", 10, 10, 10, 10, "=SUM(B2:E2)", "=B2*1.1", "=C2*1.1", "=D2*1.1", "=E2*1.1", "=SUM(G2:J2)"]], S=[["Growth", "=M!K2/M!F2-1"]])
    msg, _, _, v = edit({**ROLL, "periods": 4})
    assert right_or_named(msg, v["S", "B1"], .1, "S!B1"), f"growth {v['S', 'B1']}: {msg}"


@pytest.mark.parametrize("formula, want", [
    ("=Model!E2/(1+B1)^B2", 146.41 / 1.1 ** 4),                      # the count is an input beside it
    ("=Model!E2/POWER(1+B1,3)", 146.41 / 1.1 ** 4),
    ("=PV(B1,3,0,-Model!E2)", 146.41 / 1.1 ** 4),
    ("=Model!E2/(1+B1)^2.5", 146.41 / 1.1 ** 3.5),                   # half-year convention
    ("=(Model!E2/Model!B2)^(1/(2028-2025))-1", .1),
    ("=(Model!E2/Model!B2)^(1/B2)-1", .1),
])
def test_a_count_of_the_periods_goes_on_or_is_named(formula, want):
    model(["Sales", *GROW], summary=[["Rate", .1], ["Years", 3], ["Value", formula]])
    msg, _, f, v = edit(ROLL)
    named = right_or_named(msg, v.get(("Summary", "B3")), want, "Summary!B3") or right_or_named(msg, None, want, "Summary!B2")
    assert named, f"{f['Summary', 'B3']} gives {v.get(('Summary', 'B3'))}, right is {want}: {msg}"


def test_an_average_that_divides_a_total_cell():
    book(M=[["USD", "Jan-26", "Feb-26", "Mar-26", "Total", "Average"], ["Sales", 10, 12, 14, "=SUM(B2:D2)", "=E2/3"]])
    msg, _, f, v = edit(ROLL)
    assert right_or_named(msg, v["M", "G2"], (10 + 12 + 14 + 14) / 4, "M!G2"), f"{f['M', 'G2']} gives {v['M', 'G2']}: {msg}"


# ------------------------------------------------------------------------------------------------ roll_forward: rows of the model
@pytest.mark.parametrize("flag, inputs", [
    ("=IF({c}1=MAX($B$1:$E$1),1,0)", [["Note"]]),
    ("=IF({c}1=Inputs!$B$1,1,0)", [["Exit year", "=MAX(Model!B1:E1)"]]),
])
def test_a_flag_for_the_last_year_is_no_check(flag, inputs):
    model(["Sales", *GROW], ["Exit flag", *[flag.format(c=c) for c in "BCDE"]], ["Exit value", *[f"={c}2*10*{c}3" for c in "BCDE"]], summary=[["All exits", "=SUM(Model!B4:E4)"]], Inputs=inputs)
    msg, bad, _, v = edit(ROLL)
    assert not bad, msg
    assert v["Summary", "B1"] == pytest.approx(1464.1)


def test_a_sale_at_the_end_happens_once():
    model(["Sales", *GROW], ["Exit value", None, None, None, "=E2*10"], ["Equity flow", -500, 0, 0, "=E3-100"], summary=[["Money back", "=SUM(Model!C4:E4)"]])
    msg, bad, f, v = edit(ROLL)
    assert bad or right_or_named(msg, v["Summary", "B1"], 1364.1, "Model!E4"), f"money back {v['Summary', 'B1']}, right 1364.1: {msg}"


def test_what_is_left_until_the_end_starts_in_its_own_year():
    model(["Sales", *GROW], ["Still to come", *[f"=SUM({c}2:$E2)" for c in "BCDE"]])
    msg, _, f, v = edit(ROLL)
    assert v["Model", "F3"] == pytest.approx(146.41), f"{f['Model', 'F3']} gives {v['Model', 'F3']}: {msg}"


def test_depreciation_by_year_of_purchase_goes_on():
    model(["Capex", 100, 110, 120, 130], ["Bought in 2025", *["=$B$2/4"] * 4], ["Bought in 2026", None, *["=$C$2/4"] * 3], ["Bought in 2027", None, None, *["=$D$2/4"] * 2],
          ["Bought in 2028", None, None, None, "=$E$2/4"], ["Depreciation", *[f"=SUM({c}3:{c}6)" for c in "BCDE"]])
    msg, bad, f, v = edit(ROLL)
    row = next(int(k[1][1:]) for k, x in f.items() if x == "Depreciation")
    want = (100 + 110 + 120 + 130 + 130) / 4                         # the purchases of 2028 and 2029, too (the first ones: no end of life in this model)
    assert bad or right_or_named(msg, v["Model", f"F{row}"], want, "Model!F6"), f"depreciation 2029 {v['Model', f'F{row}']}, right {want}: {msg}"


def test_a_growth_row_goes_on_when_there_are_two_periods():
    book(M=[["", 2025, 2026], ["Sales", 100, "=B2*1.2"], ["Growth", None, "=C2/B2-1"]])
    msg, _, f, v = edit(ROLL)
    assert v.get(("M", "D3")) == pytest.approx(.2) or "M!D3" in msg, f"{f}: {msg}"


# ------------------------------------------------------------------------------------------------ add_like
@pytest.mark.parametrize("like", ["Retail", "Wholesale"])
def test_one_more_segment_beside_one_with_its_own_growth_rate(like):
    book(In=[["Segment", "Growth"], ["Retail", .1], ["Wholesale", .05]],
         M=[["USD", 2025, 2026], ["Retail", 100, "=B2*(1+In!$B$2)"], ["Wholesale", 50, "=B3*(1+In!$B$3)"], ["Total sales", "=B2+B3", "=C2+C3"]])
    msg, bad, f, v = edit({"op": "add_like", "like": like, "name": "Online"})
    assert not bad, msg                                              # it says that =B3*(1+In!$B$3) holds the figure of Retail as a typed number
    assert v["M", "C5"] == pytest.approx(162.5)


def test_a_note_that_names_it_is_no_column_heading():
    book(M=[["USD m", 2025, 2026], ["US", 100, 110], ["EU", 50, 60], ["Total", "=B2+B3", "=C2+C3"]], S=[["Total", "=M!C4"], ["US share", "=M!C2/M!C4"], ["Main market", "US"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "US", "name": "Asia"})
    assert not bad, msg
    assert not {k: x for k, x in f.items() if k[0] == "S" and k[1][0] > "B"}, "a second column of results went in beside the summary: " + msg


def test_a_list_of_sales_gets_no_line_of_another_product():
    book(Data=[["Product", "Month", "Amount"], ["Tea", "Jan", 5], ["Coffee", "Jan", 7], ["Tea", "Feb", 6]], R=[["Product", "Sales"], ["Tea", "=SUMIF(Data!A:A,A2,Data!C:C)"], ["Coffee", "=SUMIF(Data!A:A,A3,Data!C:C)"], ["Total", "=SUM(B2:B3)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Coffee", "name": "Juice"})
    assert not bad, msg
    assert [x for k, x in sorted(f.items()) if k[0] == "Data" and k[1][0] == "A"].count("Tea") == 2, f"a line of Tea was made: {msg}"


def test_results_under_the_first_case_are_not_written_again_under_the_new_one():
    book(In=[["Case", 1, "Base", "Upside", "Downside"], ["Growth", "=CHOOSE(B1,C2,D2,E2)", .1, .15, .02]],
         S=[["Case", "Base", "Upside", "Downside"], ["Growth", "=In!C2", "=In!D2", "=In!E2"], ["Worst", "=MIN(B2:D2)"], ["Weights", .5, .25, .25], ["Weighted", "=SUMPRODUCT(B2:D2,B4:D4)"]])
    msg, bad, f, _ = edit({"op": "add_like", "like": "Base", "name": "Severe"})
    assert not bad, msg
    assert ("S", "E3") not in f and ("S", "E5") not in f, f"{f}: {msg}"


# ------------------------------------------------------------------------------------------------ what was asked and isn't done
@pytest.mark.parametrize("step, lost", [
    ({"op": "insert_columns", "column": "B", "values": ["Budget", 7]}, "values"),
    ({"op": "insert_columns", "column": "B", "header": "Budget"}, "header"),
    ({"op": "insert_columns", "column": "B", "position": "after"}, "position"),
])
def test_an_argument_that_isnt_read_is_named(step, lost):
    book(M=[["Line", "Actual"], ["Sales", 5]])
    msg, bad, f, _ = edit({**step, "sheet": "M"})
    done = f.get(("M", "B1")) == ("Actual" if lost == "position" else "Budget")
    assert bad or lost in msg or done, msg


def test_a_period_becomes_actual_only_when_figures_came():
    book(M=[["USD", "2025A", "2026E", "2027E"], ["Sales", 100, "=B2*1.1", "=C2*1.1"]])
    msg, bad, f, _ = edit({"op": "roll_forward", "periods": 0, "actual": "2026"})
    assert bad or f["M", "C1"] == "2026E", f"{f['M', 'C1']} stands over {f['M', 'C2']}: {msg}"


def test_an_amount_in_another_currency_is_not_taken_as_it_stands():
    book(I=[["USD k", "Value"], ["Sales", 1200], ["Costs", 700]], O=[["Profit", "=I!B2-I!B3"]])
    msg, bad, f, _ = edit({"op": "set_cell", "sheet": "I", "cell": "B2", "value": "EGP 500"})
    assert f["I", "B2"] == 1200 or "EGP" in words(msg), f"{f['I', 'B2']}: {msg}"        # "EGP 1.5m" is refused with the reason


# ------------------------------------------------------------------------------------------------ right already, and to stay so
def test_numbers_that_only_look_like_a_count_stay():
    model(["Capex", 50, 50, 50, 50], ["Depreciation", *[f"={c}2/4" for c in "BCDE"]], summary=[["Machine life", 4], ["Loan payment", "=-PMT(5%,4,1000)"], ["At 5% for 4 years", "=1000*1.05^4"], ["Charge", "=Model!E2/4"]])
    msg, bad, f, _ = edit(ROLL)
    assert not bad and [f["Summary", f"B{r}"] for r in range(1, 5)] == [4, "=-PMT(5%,4,1000)", "=1000*1.05^4", "=Model!F2/4"], msg


def test_a_name_inside_another_name_is_another_one():
    book(M=[["", 2025, 2026], ["North", 100, 110], ["North Africa", 50, 60], ["South", 20, 30], ["Total", "=SUM(B2:B4)", "=SUM(C2:C4)"]])
    msg, bad, f, v = edit({"op": "add_like", "like": "North", "name": "East"})
    assert not bad and [f["M", f"A{r}"] for r in range(2, 7)] == ["North", "East", "North Africa", "South", "Total"] and v["M", "C6"] == 200, msg
