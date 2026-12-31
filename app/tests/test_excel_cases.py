"""A main result comes with what it depends on most, a low and a high case with reasons, and the value an input needs for it to turn (31 Dec 2026: a
result left alone).

Door: the office tool excel_cases(path, cases, result=None, output=None, limit=0). cases: [{"input": "Inputs!B2", "low": 9, "high": 12,
"reason": "..."}]: in the low case every input has its low value, in the high case its high one. limit: the value of the result that the turning
points are for, nothing when it is left out. The answer is a copy with one sheet more; the person's own file is not touched."""
import datetime as dt
import re

import pytest
from openpyxl import Workbook, load_workbook

import build_desk as D
from engines.forge.common import find_soffice

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
CASES = [{"input": "Inputs!B2", "low": 9, "high": 12, "reason": "the two offers of November"}, {"input": "Inputs!B3", "low": 90, "high": 130, "reason": "the weakest and the best year since 2019"}]


def shop(price=10, units=100, cost=800):
    """Profit = price * units - cost, over a tab of its own: 200."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (["Input", "Value", "Source"], ["Price", price, "Price list"], ["Units", units, "Order book"], ["Fixed cost", cost, "Ledger"], ["Case", 1, "1 to 3"]):
        i.append(r)
    m = wb.create_sheet("Model")
    for r in (["Line", 2027], ["Sales", "=Inputs!B2*Inputs!B3"], ["Fixed cost", "=-Inputs!B4*CHOOSE(Inputs!B5,1,1.2,1.5)"], ["Profit", "=B2+B3"]):
        m.append(r)
    s = wb.create_sheet("Summary")
    s["A1"], s["B1"] = "Profit 2027", "=Model!B4"
    return wb


def _run(tmp_path, wb=None, **kw):
    """(what the tool said, failed, the workbook it made, the name of the new sheet)."""
    (wb or shop()).save(tmp_path / "shop.xlsx")
    before = (tmp_path / "shop.xlsx").read_bytes()
    text, bad = D.office("excel_cases", tmp_path, path="shop.xlsx", output="cases.xlsx", **{"cases": CASES, "result": "Summary!B1", **kw})
    assert (tmp_path / "shop.xlsx").read_bytes() == before, "their file was changed"
    out = tmp_path / "cases.xlsx"
    new = [n for n in load_workbook(out).sheetnames if n not in ("Inputs", "Model", "Summary")] if out.exists() else []
    return text, bad, out, new[0] if new else ""


def _rows(ws) -> list:
    return [[c.value for c in row if c.value is not None] for row in ws.iter_rows()]


def _set(path, out, **cells):
    wb = load_workbook(path)
    for at, v in cells.items():
        wb["Inputs"][at] = v
    wb.save(out)
    return D.worked(out)


def test_the_cases_are_what_a_full_recalculation_gives(tmp_path):
    text, bad, out, name = _run(tmp_path)
    assert not bad and name, text
    ws = D.worked(out)[name]
    low = _set(tmp_path / "shop.xlsx", tmp_path / "l.xlsx", B2=9, B3=90)["Summary"]["B1"].value
    high = _set(tmp_path / "shop.xlsx", tmp_path / "h.xlsx", B2=12, B3=130)["Summary"]["B1"].value
    assert (low, high) == (10, 760)
    assert any(all(any(isinstance(v, (int, float)) and abs(v - want) < 1e-6 for v in row) for want in (low, 200, high)) for row in _rows(ws)), _rows(ws)
    said = D.words_of(ws)
    assert "the two offers of November" in said and "the weakest and the best year since 2019" in said and "Profit 2027" in said


def test_the_inputs_that_move_it_most_come_first(tmp_path):
    """A tenth more on price or units moves profit by 100, on the fixed cost by 80."""
    _, _, out, name = _run(tmp_path)
    said = D.words_of(load_workbook(out)[name])
    assert "Fixed cost" in said and min(said.index("Price"), said.index("Units")) < said.index("Fixed cost")


@pytest.mark.parametrize("limit, turns", [(0, {"Price": 8, "Units": 80}), (500, {"Price": 13, "Units": 130})])
def test_the_turning_point_put_back_gives_the_limit(limit, turns, tmp_path):
    text, _, out, name = _run(tmp_path, **({"limit": limit} if limit else {}))
    rows = _rows(load_workbook(out)[name])
    for (label, want), cell in zip(turns.items(), ("B2", "B3")):
        got = [v for row in rows if any(label == str(x).strip() or str(x).startswith(label) for x in row) for v in row if isinstance(v, (int, float)) and abs(v - want) < 0.01]
        assert got, (label, rows, text)
        assert _set(tmp_path / "shop.xlsx", tmp_path / "t.xlsx", **{cell: got[0]})["Summary"]["B1"].value == pytest.approx(limit, abs=0.5)


def test_the_sheet_says_run_again_when_the_model_has_moved(tmp_path):
    _, _, out, name = _run(tmp_path)
    assert "run again" not in D.words_of(D.worked(out)[name]).lower()
    assert "run again" in D.words_of(_set(out, tmp_path / "moved.xlsx", B4=750)[name]).lower()


# ---------------------------------------------------------------------------------------------- what it does not make up
@pytest.mark.parametrize("reason", ["", "   ", None])
def test_a_case_without_a_reason_is_refused(reason, tmp_path):
    text, bad, out, _ = _run(tmp_path, cases=[CASES[0], {**CASES[1], "reason": reason}])
    assert bad and re.search(r"Units|Inputs!B3", text) and "reason" in text.lower() and not out.exists(), text


def test_a_result_that_never_reaches_the_limit_is_said_to(tmp_path):
    wb = shop()
    wb["Model"]["B4"] = "=B2*B2+800"
    text, bad, out, name = _run(tmp_path, wb, cases=CASES[:1])
    said = text + D.words_of(load_workbook(out)[name])
    assert not bad and re.search(r"(?i)no value|never|not reach|out of reach|does not get", said), said


def test_a_switch_is_not_moved_by_a_tenth(tmp_path):
    text, _, out, name = _run(tmp_path)
    said = text + D.words_of(load_workbook(out)[name])
    assert not re.search(r"(?<![\d.])1\.1(?!\d)", said), said


def test_an_input_that_can_not_be_followed_is_named(tmp_path):
    wb = shop()
    wb["Inputs"]["A6"], wb["Inputs"]["B6"] = "Region", 4
    wb["Model"]["B2"] = '=Inputs!B2*Inputs!B3+N(INFO("numfile"))*0+CELL("row",Inputs!B6)*0'
    text, bad, out, name = _run(tmp_path, wb, cases=[*CASES, {"input": "Inputs!B6", "low": 3, "high": 5, "reason": "two regions may close"}])
    said = text + (D.words_of(load_workbook(out)[name]) if name else "")
    assert re.search(r"Region|Inputs!B6", said), said


@pytest.mark.parametrize("cell", ["Model!B4", "Inputs!A2", "Nowhere!B2"])
def test_a_case_on_what_is_no_input_is_refused_by_name(cell, tmp_path):
    text, bad, out, _ = _run(tmp_path, cases=[{**CASES[0], "input": cell}])
    assert bad and cell in text and not out.exists(), text


def test_building_a_model_of_any_kind_has_a_route():
    from engines.office_kits import route
    for ask in ("build a weekly cash forecast in Excel", "unit economics workbook for a subscription business", "debt schedule with a low and a high case"):
        said, bad = route.office_find(ask)
        assert not bad and "excel_cases" in said, (ask, said)


# ------------------------------------------------------------------------------------------------- more ways a model is made
def _one(formula, *rows, name="Bob's plan, 2027", rtl=False):
    """Inputs on a sheet with an apostrophe and a comma in its name, and one result; $ stands for that sheet."""
    wb = Workbook()
    ws = wb.active
    ws.title = name
    for r in rows:
        ws.append(list(r))
    s = wb.create_sheet("Out")
    s["A1"], s["B1"] = "Result", formula.replace("$", "'" + name.replace("'", "''") + "'!")
    s.sheet_view.rightToLeft = rtl
    return wb


def _case(cell, low, high, reason="last year and the plan"):
    return {"input": "'Bob''s plan, 2027'!" + cell, "low": low, "high": high, "reason": reason}


def _run_one(tmp_path, wb, cases, **kw):
    wb.save(tmp_path / "m.xlsx")
    return D.office("excel_cases", tmp_path, path="m.xlsx", output="c.xlsx", **{"cases": cases, "result": "Out!B1", **kw})


def test_a_result_that_jumps_past_the_limit_is_not_given_a_value(tmp_path):
    text, bad = _run_one(tmp_path, _one("=IF($B1>100,900,-50)*$B2", ["Orders", 80], ["Fee", 5]), [_case("B1", 50, 120)])
    assert not bad and re.search(r"Orders[^\n]*jumps past it at about 100", text), text


def test_a_value_behind_an_error_is_found(tmp_path):
    """500/(heads-9) is -100 with 4 heads; on the way there it divides by nothing."""
    text, bad = _run_one(tmp_path, _one("=$B2/($B1-9)", ["Heads", 10], ["Sales", 500]), [_case("B1", 9, 12)], limit=-100)
    assert not bad and re.search(r"Heads[^\n]*: 4\n", text) and "low case has no figure" in text and "#DIV/0!" in text, text


def test_dates_and_shares_are_taken_as_a_person_writes_them(tmp_path):
    text, bad = _run_one(tmp_path, _one("=(13-MONTH($B1))*$B2*$B3", ["Opening", dt.date(2027, 3, 1)], ["Sales a month", 40], ["Share kept", 0.5]),
                         [_case("B1", "2027-05-01", "2027-01-01", "the builder's two dates"), _case("B3", "40%", "60%")])
    assert not bad and "128 in the low case and 288 in the high case" in text, text


def test_an_input_that_works_against_the_others_is_told(tmp_path):
    text, _ = _run_one(tmp_path, _one("=$B1-$B2", ["Income", 500], ["Rent", 300]), [_case("B1", 400, 600), _case("B2", 250, 330)])
    assert re.search(r"Rent: the low value moves the result the other way", text), text
    text, _ = _run_one(tmp_path, _one("=$B1-$B2", ["Income", 500], ["Rent", 300]), [_case("B1", 400, 600), _case("B2", 330, 250)])
    assert "other way" not in text and "70 in the low case and 350 in the high case" in text, text


def test_a_second_run_takes_the_place_of_the_first(tmp_path):
    _run(tmp_path)
    text, bad = D.office("excel_cases", tmp_path, path="cases.xlsx", cases=CASES, output="again.xlsx")
    assert not bad and "Profit 2027 (Summary!B1)" in text, text                                         # the sheet of the first run is not taken for the result
    assert load_workbook(tmp_path / "again.xlsx").sheetnames == ["Inputs", "Model", "Summary", "Cases"]


def test_the_audit_finds_nothing_on_the_new_sheet(tmp_path):
    from engines.sheets import audit
    _, _, out, name = _run(tmp_path)
    assert not [f for f in audit.report(str(out))["findings"] if str(f.get("where", "")).startswith(name)]


def test_a_sheet_that_reads_from_the_right_gets_its_words_in_arabic(tmp_path):
    wb = _one("=$B1-$B2", ["المبيعات", 500], ["الإيجار", 300], rtl=True)
    _run_one(tmp_path, wb, [_case("B1", 400, 600, "أضعف سنة وأقواها")])
    ws = load_workbook(tmp_path / "c.xlsx")["الحالات"]
    assert ws.sheet_view.rightToLeft and "أكثر ما تعتمد عليه" in D.words_of(ws) and "What it depends" not in D.words_of(ws)


def test_a_reason_from_a_document_is_never_a_formula(tmp_path):
    """31 Dec 2026: a reason that starts with "=" stood on the sheet as a live formula."""
    live = '=HYPERLINK("http://example.invalid","the two offers")'
    text, bad, out, name = _run(tmp_path, cases=[{**CASES[0], "reason": live}, CASES[1]])
    assert not bad and name, text
    ws = load_workbook(out)[name]
    formulas = [c for row in ws.iter_rows() for c in row if c.data_type == "f"]
    assert len(formulas) == 1 and "These figures fit" in formulas[0].value, [c.value for c in formulas]
    reason = D.find(ws, live, exact=True)
    assert reason is not None and reason.quotePrefix, _rows(ws)


def _base_year(heads=("2026A", "2027", "2028"), typed=400):
    """Net debt of the last closed year, carried forward: a plan can't move it any more."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["EGP thousand", *heads], ["Price", None, 10, 11], ["Units", None, 20, 21], ["Cash", None, "=C2*C3", "=D2*D3"], ["Loan", typed, None, None], ["Overdraft", 50, None, None],
              ["Net debt", "=SUM(B5:B6)", "=B7-C4", "=C7-D4"], ["Net debt at the end", "=D7"]):
        ws.append(r)
    return wb


def _levers(tmp_path, wb, cases):
    wb.save(tmp_path / "m.xlsx")
    text, bad = D.office("excel_cases", tmp_path, path="m.xlsx", output="c.xlsx", cases=cases, result="Plan!B8")
    assert not bad, text
    return text.split("It reaches")[1].split("Not moved")[0], text.split("It depends most on")[1].split("\n")[0], text


PRICE = [{"input": "Plan!C2", "low": 9, "high": 11, "reason": "two offers"}]


def test_a_figure_of_a_closed_year_is_no_lever(tmp_path):
    turns, moves, text = _levers(tmp_path, _base_year(), PRICE)
    assert "Plan!B5" not in turns + moves and "Plan!B6" not in turns + moves and "Plan!C2" in turns + moves, text
    assert "Not moved" in text and "Plan!B5" in text.split("Not moved")[1], "it is said, not hidden"


def test_a_value_of_the_years_beside_it_does_not_open_the_closed_year(tmp_path):
    """The result stands in the first column, under 2026A, and is worked out from the years after it."""
    wb = _base_year()
    wb["Plan"]["B8"] = "=B7-SUM(C4:D4)/1.1"
    turns, moves, text = _levers(tmp_path, wb, PRICE)
    assert "Plan!B5" not in turns + moves and "Plan!B5" in text.split("Not moved")[1], text


def test_a_closed_year_that_is_asked_for_is_moved(tmp_path):
    turns, _, text = _levers(tmp_path, _base_year(), [{"input": "Plan!B5", "low": 380, "high": 420, "reason": "the auditor's two readings"}])
    assert "Plan!B5" in turns, text


def test_the_first_year_of_a_plan_is_a_lever(tmp_path):
    """2027 is typed and 2028 grows from it: price times units is worked out in 2027, so it is a year of the plan."""
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["EGP", 2027, 2028], ["Price", 10, "=B2*1.05"], ["Units", 100, "=B3*1.1"], ["Sales", "=B2*B3", "=C2*C3"], ["Rent", 300, 320], ["Profit", "=B4-B5", "=C4-C5"], [], ["Profit of both years", "=B6+C6"]):
        ws.append(r)
    turns, moves, text = _levers(tmp_path, wb, [{"input": "Plan!C5", "low": 310, "high": 330, "reason": "two offers"}])
    assert "Plan!B2" in moves and "Plan!B3" in moves and "Not moved" not in text, text


def test_a_first_year_without_a_mark_stays_a_lever(tmp_path):
    turns, moves, text = _levers(tmp_path, _base_year(heads=("Dec 2026", "Jan 2027", "Feb 2027")), PRICE)
    assert "Plan!B5" in turns + moves and "Not moved" not in text, text


def test_the_title_shows_the_result_as_the_workbook_does(tmp_path):
    wb = shop(price=10.123456)
    wb["Summary"]["B1"].number_format = "#,##0.0"
    _, _, out, name = _run(tmp_path, wb)
    ws = load_workbook(out)[name]
    assert "212.3 today, 10.0 in the low case and 760.0 in the high case" in ws["A1"].value, ws["A1"].value
    wb = shop(price=10, units=100, cost=999.99)
    wb["Summary"]["B1"].number_format = "#,##0"
    (tmp_path / "next").mkdir()
    _, _, out, name = _run(tmp_path / "next", wb, cases=[{**CASES[0], "low": 10, "high": 10.004}])
    said = load_workbook(out)[name]["A1"].value
    assert "0.01 today" in said and "0.41 in the high case" in said, said


def test_inputs_of_one_name_are_told_apart(tmp_path):
    """Three lines "Paid social, Share counted", and only the cell told which was which."""
    wb = Workbook()
    i = wb.active
    i.title = "Inputs"
    for r in (("Item", "Channel", "Amount", "Share counted"), ("Adverts", "Paid social", 200, 0.9), ("Creators", "Paid social", 90, 0.8), ("First box", "Paid social", 40, 0.7), ("Adverts", "Search", 60, 0.5)):
        i.append(r)
    a = wb.create_sheet("Summary")
    a["A1"], a["B1"] = "Cost of a new customer", "=(Inputs!C2*Inputs!D2+Inputs!C3*Inputs!D3+Inputs!C4*Inputs!D4+Inputs!C5*Inputs!D5)/12"
    text, bad, out, name = _run(tmp_path, wb, result="Summary!B1", cases=[{"input": "Inputs!C2", "low": 150, "high": 260, "reason": "last two years"}])
    assert not bad, text
    ws = load_workbook(out)[name]
    by = {}
    for row in ws.iter_rows(values_only=True):
        if isinstance(row[1], str) and row[1].startswith("Inputs, "):
            by.setdefault(row[1], set()).add(row[0])
    assert len(by) == 8 and all(len(v) == 1 for v in by.values()), by
    said = [next(iter(v)) for v in by.values()]
    assert len(set(said)) == 8 and any("Creators" in t and "Share counted" in t for t in said), by


def test_inputs_of_one_name_in_two_blocks_carry_the_name_of_the_block(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws.title = "Plan"
    for r in (["North"], ["Units", 100], ["Price", 5], ["South"], ["Units", 300], ["Price", 7], [], ["Sales", "=B2*B3+B5*B6"]):
        ws.append(r)
    text, bad, out, name = _run(tmp_path, wb, result="Plan!B8", cases=[{"input": "Plan!B2", "low": 90, "high": 110, "reason": "two years"}])
    assert not bad and "South, Units" in text and "North, Units" in text and "Units, North" not in text, text
    text, bad, *_ = _run(tmp_path, shop())
    assert "- Price (Inputs!B2)" in text and "- Units (Inputs!B3)" in text, "a name that nothing else has stays as it is"
