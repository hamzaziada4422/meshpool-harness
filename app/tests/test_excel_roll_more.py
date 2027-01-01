"""Rolling a model forward: the larger samples against plain Python, models of many shapes against the same model built one period longer, and what stays,
moves, is named or refused in cases nobody had in mind when the step was written."""
import datetime as dt
from pathlib import Path

import openpyxl
import pytest

from meshpool_harness.agent import office_mcp_server as OM
from tests import audit_books as AB
from tests import edit_books as EB
from tests.edit_books import L, edit, formulas, make, names_cell, refused, shown, snapshot
from tests.test_excel_roll import APP, ROLL, near, new_findings, saved


# ---------------------------------------------------------------- the larger samples in plain Python
def test_the_buyout_a_year_later_in_plain_python(tmp_path):
    p = tmp_path / "lbo.xlsx"
    p.write_bytes((APP / "engines/office_kits/excel/examples/Example_LBO.xlsx").read_bytes())
    msg = edit(p, ROLL)
    i = openpyxl.load_workbook(p)["Inputs"]
    v = {r: i.cell(r, 2).value for r in range(5, 14)}
    revenue, nwc, cash = v[5], v[7], v[10]
    loans = [[v[6] * i.cell(r, 2).value, i.cell(r, 3).value, i.cell(r, 4).value, i.cell(r, 5).value] for r in (17, 18)]
    first = [x[0] for x in loans]
    equity = v[6] * v[8] * (1 + v[9]) + v[10] - sum(first)
    years = [c for c in "DEFGHI" if i[f"{c}21"].value]
    assert len(years) == 6 and i["I21"].value == "2031E"
    for c in years:
        g, m, da, capex, w = (i[f"{c}{r}"].value for r in range(22, 27))
        revenue *= 1 + g
        ebitda = revenue * m
        interest = sum(x[0] * x[1] for x in loans)
        pbt = ebitda - revenue * da - interest + cash * v[13]
        free = pbt - max(pbt, 0) * v[12] + revenue * da - revenue * capex - (revenue * w - nwc)
        nwc = revenue * w
        due = [min(x[0], f * x[2]) for x, f in zip(loans, first, strict=True)]
        spare = max(cash + free - v[10] - sum(due), 0)
        cash += free - sum(due)
        for x, d in zip(loans, due, strict=True):
            x[0] -= d
            sweep = min(x[0], spare) if x[3] == 1 else 0
            x[0] -= sweep
            spare -= sweep
            cash -= sweep
    exit_equity = ebitda * v[11] - sum(x[0] for x in loans) + cash
    for cell, want in (("B4", ebitda), ("B9", exit_equity), ("B11", exit_equity / equity), ("B12", (exit_equity / equity) ** (1 / 6) - 1), ("B17", (exit_equity / equity) ** (1 / 6) - 1), ("E24", (exit_equity / equity) ** (1 / 6) - 1)):
        assert near(shown(p, "Returns", cell), want) or cell in ("E24",) and abs(shown(p, "Returns", cell) - want) < 1e-6, (cell, shown(p, "Returns", cell), want)
    assert all(shown(p, "Checks", f"C{r}") == 1 for r in (*range(5, 13), 14))
    assert names_cell(msg, "Returns", "B4") and names_cell(msg, "Returns", "B12") and names_cell(msg, "Returns", "G26")


def test_the_three_statements_a_year_later_in_plain_python(tmp_path):
    p = tmp_path / "3s.xlsx"
    p.write_bytes((APP / "../audit_samples/dcf/three_statement_model.xlsx").read_bytes())
    msg = edit(p, ROLL)
    wb = openpyxl.load_workbook(p)
    i = {n: wb["Inputs"][wb.defined_names[n].attr_text.rsplit("!", 1)[1].replace("$", "")].value for n in wb.defined_names if n.endswith("_base") and wb.defined_names[n].attr_text.startswith("'Inputs'")}
    i = {k[:-5]: v for k, v in i.items()}
    n = 6
    units, price, cost, subs, arpu = i["units_start"], i["price_start"], i["unit_cost_start"], i["subs_start"], i["arpu_start"]
    ar, inv, ap, ppe, cash, term, rev_debt = i["ar_open"], i["inv_open"], i["ap_open"], i["ppe_open"], i["cash_open"], i["term_debt_open"], i["revolver_open"]
    added, flows, out = [], [], []
    for y in range(1, n + 1):
        before = units
        units, price, cost = units * (1 + i["units_growth"]), price * (1 + i["price_growth"]), cost * (1 + i["unit_cost_growth"])
        subs *= 1 + i["subs_g_start"] + (i["subs_g_end"] - i["subs_g_start"]) * (y - 1) / (n - 1)
        arpu += i["arpu_step"]
        sales = units * price + subs * arpu
        cogs = units * cost + subs * arpu * (1 - i["subs_gross_margin"])
        ebitda = sales - cogs - sales * (i["sga_pct"] + i["rnd_pct"])
        capex = sales * i["capex_pct"] + max(0, units - before) * i["capex_per_unit"]
        added.append(capex)
        old = i["ppe_open"] / i["remaining_life_existing"]
        dep = min(old, max(0, i["ppe_open"] - old * (y - 1))) + sum(min(a / i["useful_life_new"], max(0, a - a / i["useful_life_new"] * (y - 1 - k))) for k, a in enumerate(added))
        pbt = ebitda - dep - term * i["term_rate"] - rev_debt * i["revolver_rate"] + cash * i["cash_rate"]
        net = pbt - max(0, pbt) * i["tax_rate"]
        ar1, inv1, ap1 = sales * i["dso"] / 365, cogs * i["dio"] / 365, cogs * i["dpo"] / 365
        wc = ar - ar1 + inv - inv1 + ap1 - ap
        ar, inv, ap, ppe = ar1, inv1, ap1, ppe + capex - dep
        repaid = min(term + i["term_draw"], i["term_amort"])
        there = cash + net + dep + wc - capex + i["term_draw"] - repaid - max(0, net) * i["payout_ratio"] - i["buyback"]
        drawn = max(-rev_debt, min(i["revolver_capacity"] - rev_debt, i["min_cash"] - there))
        cash, term, rev_debt = there + drawn, term + i["term_draw"] - repaid, rev_debt + drawn
        flows.append(ebitda - max(0, ebitda - dep) * i["tax_rate"] - capex + wc)
        out.append((sales, dep, net, ppe, cash))
    m = wb["Model"]
    rows = {str(m.cell(r, 1).value): r for r in range(1, m.max_row + 1)}
    assert m["H4"].value == "2031E" and rows["Depreciation of 2031E additions ($m)"] == rows["Depreciation of 2030E additions ($m)"] + 1
    for name, k in (("Revenue ($m)", 0), ("Depreciation, total ($m)", 1), ("PP&E at end of year ($m)", 3), ("Cash ($m)", 4)):
        for col, line in zip("CDEFGH", out, strict=True):
            assert near(shown(p, "Model", f"{col}{rows[name]}"), line[k]), (name, col)
    ke = i["risk_free"] + i["beta_unlevered"] * (1 + (1 - i["tax_rate"]) * i["debt_weight"] / (1 - i["debt_weight"])) * i["equity_risk_premium"]
    wacc = (1 - i["debt_weight"]) * ke + i["debt_weight"] * i["cost_of_debt"] * (1 - i["tax_rate"])
    ev = sum(f / (1 + wacc) ** (y - .5) for y, f in enumerate(flows, 1)) + flows[-1] * (1 + i["terminal_growth"]) / (wacc - i["terminal_growth"]) / (1 + wacc) ** (n - .5)
    assert near(shown(p, "DCF", "B37"), ev)
    assert shown(p, "Checks", "F3") == "OK" and all(abs(shown(p, "Model", f"{c}{rows['Check: assets minus liabilities and equity ($m)']}")) < 1e-6 for c in "BCDEFGH")
    assert names_cell(msg, "DCF", "B31") and "2031E additions" in msg and names_cell(msg, "Model", "D13")                      # the path of the subscribers is longer: it is said


# ---------------------------------------------------------------- a model rolled is the model built one period longer
YEARS = [str(2024 + k) + ("A" if k < 1 else "E") for k in range(12)]
QUARTERS = [f"Q{k % 4 + 1} {2026 + k // 4}" for k in range(16)]
MONTHS = [dt.datetime(2026 + k // 12, k % 12 + 1, 1) for k in range(30)]


def built(n: int, heads: list, down: bool = False, total: bool = False, start: int = 0):
    """A plan of n periods. Rows: headings, share of the year (an input for each), sales, costs, net, running total, change on the period before, average of
    this period and the last, share of the whole, the count of the period."""
    wb = openpyxl.Workbook()
    a, m, s = wb.active, wb.create_sheet("Plan"), wb.create_sheet("Results")
    a.title = "Assumptions"

    def at(row, k):                                    # the cell of a row in period k
        return f"{L(row)}{k + 2 + start}" if down else f"{L(k + 2 + start)}{row}"

    def put(ws, row, k, v):
        ws[at(row, k)] = v

    def line(ws, row, name):
        ws[f"{L(row)}{1}" if down else f"A{row}"] = name
    for ws in (a, m):
        for k in range(n):
            put(ws, 1, k, heads[k] if ws is a else f"=Assumptions!{at(1, k)}" if not isinstance(heads[k], dt.datetime) else heads[k])
            if isinstance(heads[k], dt.datetime):
                ws[at(1, k)].number_format = "mmm-yy"
    line(a, 2, "Growth")
    line(a, 3, "Cost share")
    for k in range(n):
        put(a, 2, k, .05)
        put(a, 3, k, .6)
    for row, name in enumerate(("Sales", "Costs", "Net", "Running total", "Change", "Average", "Share", "Number"), 2):
        line(m, row, name)
    first, last = at(2, 0), at(2, n - 1)

    def whole(row):
        x, y = at(row, 0), at(row, n - 1)
        return "$" + ":$".join(c[0] + "$" + c[1:] for c in (x, y))
    for k in range(n):
        put(m, 2, k, 100 if not k else f"={at(2, k - 1)}*(1+Assumptions!{at(2, k)})")
        put(m, 3, k, f"=-{at(2, k)}*Assumptions!{at(3, k)}")
        put(m, 4, k, f"={at(2, k)}+{at(3, k)}")
        put(m, 5, k, f"=SUM(${at(4, 0)[0]}${at(4, 0)[1:]}:{at(4, k)})")
        if k:
            put(m, 6, k, f"={at(2, k)}/{at(2, k - 1)}-1")
            put(m, 7, k, f"=AVERAGE({at(2, k - 1)}:{at(2, k)})")
        put(m, 8, k, f"={at(2, k)}/SUM({whole(2)})")
        put(m, 9, k, k + 1)
    if total:
        put(m, 1, n, "Total")
        for row in (2, 3, 4):
            put(m, row, n, f"=SUM({at(row, 0)}:{at(row, n - 1)})")
    ends = [at(4, k) for k in range(n)]
    for r, (name, f) in enumerate((
            ("Net, all periods", f"=SUM(Plan!{at(4, 0)}:{at(4, n - 1)})"),
            ("Closing running total", f"=Plan!{at(5, n - 1)}"),
            ("Present value", f"=NPV(0.1,Plan!{at(4, 0)}:{at(4, n - 1)})"),
            ("Value at the end", f"=Plan!{at(4, n - 1)}*1.02/(0.1-0.02)/1.1^COUNT(Plan!{at(9, 0)}:{at(9, n - 1)})"),
            ("Best period", f"=INDEX(Plan!{at(1, 0)}:{at(1, n - 1)},MATCH(MAX(Plan!{at(4, 0)}:{at(4, n - 1)}),Plan!{at(4, 0)}:{at(4, n - 1)},0))"),
            ("Mean", f"=SUM(Plan!{at(4, 0)}:{at(4, n - 1)})/{n}"),
            ("Added up by hand", "=" + "+".join(f"Plan!{e}" for e in ends)),
            ("Growth a period", f"=(Plan!{last}/Plan!{first})^(1/{n - 1})-1"),
            ("Last growth", f"=Plan!{last}/Plan!{at(2, n - 2)}-1"),
            ("First sales", f"=Plan!{first}"),
            ("Check", f'=IF(ABS(SUM(Plan!{at(4, 0)}:{at(4, n - 1)})-Plan!{at(5, n - 1)})<0.01,"OK","ERROR")')), 1):
        s[f"A{r}"], s[f"B{r}"] = name, f
    return wb


SHAPES = {"years": (5, YEARS, {}), "quarters": (6, QUARTERS, {}), "months as dates": (14, MONTHS, {}), "down": (5, YEARS, {"down": True}), "months down": (13, MONTHS, {"down": True}),
          "with a total": (4, YEARS, {"total": True}), "down with a total": (6, QUARTERS, {"down": True, "total": True}), "three columns in": (4, YEARS, {"start": 3}), "two years": (3, YEARS, {})}


@pytest.mark.parametrize("by", [1, 3])
@pytest.mark.parametrize("shape", SHAPES)
def test_a_rolled_model_is_the_same_model_built_longer(tmp_path, shape, by):
    n, heads, kw = SHAPES[shape]
    p = saved(tmp_path, built(n, heads, **kw))
    was = tmp_path / "was.xlsx"
    was.write_bytes(p.read_bytes())
    msg = edit(p, {**ROLL, "periods": by})
    want = tmp_path / "want.xlsx"
    built(n + by, heads, **kw).save(want)
    a, z = formulas(want), formulas(p)
    assert {k: (z.get(k), v) for k, v in a.items() if z.get(k) != v} == {} and set(z) == set(a), msg
    assert not new_findings(tmp_path, was, p)


# ---------------------------------------------------------------- what stands for a period and what for the end
def small(results: list, n: int = 3, heads=None):
    c = [L(k + 2) for k in range(n)]
    heads = heads or [2025 + k for k in range(n)]
    return AB.book(M=[["USD m", *heads], ["Sales", 10, *[f"={x}2*1.1" for x in c[:-1]]], ["Debt", 50, *[f"={x}3-5" for x in c[:-1]]]], S=results)


@pytest.mark.parametrize("label", ["Sales 2027", "FY27 sales", "Sales, financial year 2027", "Sales (2027)", "Ventes 2027", "المبيعات ٢٠٢٧", "sales_2027"])
def test_a_result_named_after_its_year_keeps_it(tmp_path, label):
    p = saved(tmp_path, small([(label, "=M!D2")]))
    msg = edit(p, ROLL)
    assert formulas(p)["S", "B1"] == "=M!D2" and names_cell(msg, "S", "B1")


@pytest.mark.parametrize("label", ["Exit sales", "Final year sales", "Debt at the end of the plan", "Sales, 5-year view", "Dette finale", "الدين في نهاية الخطة", "Sales in 2024 prices"])
def test_a_result_that_stands_for_the_end_moves_on(tmp_path, label):
    p = saved(tmp_path, small([(label, "=M!D2"), ("Total sales", "=SUM(M!B2:D2)")]))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["S", "B1"] == "=M!E2" and f["S", "B2"] == "=SUM(M!B2:E2)" and names_cell(msg, "S", "B1")


def test_names_go_by_what_they_are_called(tmp_path):
    from openpyxl.workbook.defined_name import DefinedName
    wb = small([("a", "=exit_sales+sales_2027+all_sales")])
    for name, ref in (("exit_sales", "M!$D$2"), ("sales_2027", "M!$D$2"), ("all_sales", "M!$B$2:$D$2"), ("opening", "M!$B$2")):
        wb.defined_names[name] = DefinedName(name, attr_text=ref)
    p = saved(tmp_path, wb)
    msg = edit(p, ROLL)
    assert snapshot(p)["names"] == {"exit_sales": "M!$E$2", "sales_2027": "M!$D$2", "all_sales": "M!$B$2:$E$2", "opening": "M!$B$2"}
    assert "sales_2027" in msg and "opening" not in msg


def test_the_last_twelve_months_go_along(tmp_path):
    m = [["USD m", *[f"Q{k % 4 + 1} {2025 + k // 4}" for k in range(6)]], ["Sales", 5, *[f"={L(k + 2)}2*1.02" for k in range(5)]]]
    p = saved(tmp_path, AB.book(M=m, S=[("Sales, last twelve months", "=SUM(M!D2:G2)"), ("Sales, all", "=SUM(M!B2:G2)"), ("Added up", "=M!D2+M!E2+M!F2+M!G2")]))
    edit(p, ROLL)
    f = formulas(p)
    assert f["S", "B1"] == "=SUM(M!E2:H2)" and f["S", "B2"] == "=SUM(M!B2:H2)" and f["S", "B3"] == "=M!E2+M!F2+M!G2+M!H2"


@pytest.mark.parametrize("heads,labels", [(["2025", "2026", "2027"], [f"Depreciation of {y} additions" for y in (2025, 2026, 2027)]),
                                          (["FY25", "FY26", "FY27"], [f"FY{y} spend" for y in (25, 26, 27)]),
                                          (["Q2 2026", "Q3 2026", "Q4 2026"], [f"Kosten aus Q{q} 2026" for q in (2, 3, 4)])])
def test_a_row_for_each_period_gets_the_new_one(tmp_path, heads, labels):
    m = [["", *heads], ["Spend", 90, 99, 108], *[[t, *[f"=IF(COLUMN({c}$2)<COLUMN(${x}$2),0,${x}$2/3)" for c in "BCD"]] for t, x in zip(labels, "BCD", strict=True)],
         ["Depreciation", *[f"=SUM({c}3:{c}5)" for c in "BCD"]], ["By hand", *[f"={c}3+{c}4+{c}5" for c in "BCD"]]]
    p = saved(tmp_path, AB.book(M=m))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["M", "E6"] == "=IF(COLUMN(E$2)<COLUMN($E$2),0,$E$2/3)" and f["M", "B6"] == "=IF(COLUMN(B$2)<COLUMN($E$2),0,$E$2/3)" and f["M", "A6"] != f["M", "A5"]
    assert f["M", "E7"] == "=SUM(E3:E6)" and f["M", "B8"] == "=B3+B4+B5+B6" and f["M", "A6"] in msg
    assert near(shown(p, "M", "E7"), 135) and near(shown(p, "M", "E8"), 135)


@pytest.mark.parametrize("first,f,last", [(dt.datetime(2026, 1, 31), "=EOMONTH({}1,1)", dt.datetime(2026, 5, 31)), (dt.datetime(2026, 3, 1), "=EDATE({}1,3)", dt.datetime(2027, 3, 1)),
                                          (dt.datetime(2026, 12, 31), "=DATE(YEAR({}1)+1,12,31)", dt.datetime(2030, 12, 31))])
def test_headings_worked_out_as_dates_go_on(tmp_path, first, f, last):
    wb = small([("Sum", "=SUM(M!B2:D2)")], 3, [first, f.format("B"), f.format("C")])
    for c in wb["M"][1][1:]:
        c.number_format = "mmm-yy"
    p = saved(tmp_path, wb)
    edit(p, {**ROLL, "periods": 2})
    assert formulas(p)["M", "F1"] == f.format("E") and shown(p, "M", "F1") == last and formulas(p)["S", "B1"] == "=SUM(M!B2:F2)"


@pytest.mark.parametrize("f,far", [("=OFFSET(M!A2,0,3)", True), ('=INDIRECT("M!D2")', True), ("=SUM(OFFSET(M!B2,0,0,1,3))", True), ("=INDEX(M!B2:D2,3)", False), ("=HLOOKUP(MAX(M!B1:D1),M!B1:D3,2,FALSE)", False)])
def test_a_formula_that_counts_its_way_to_a_cell_is_named(tmp_path, f, far):
    p = saved(tmp_path, small([("At the end", f)]))
    msg = edit(p, ROLL)
    assert ("OFFSET or INDIRECT" in msg) == far and (not far or names_cell(msg, "S", "B1"))


def test_a_dividend_every_fourth_quarter_comes_every_fourth_quarter(tmp_path):
    q = [f"Q{k % 4 + 1} {2025 + k // 4}" for k in range(8)]
    c = [L(k + 2) for k in range(8)]
    m = [["", *q], ["Sales", 5, *[f"={x}2*1.02" for x in c[:-1]]], ["Dividend", *[f"=-SUM({c[k - 3]}2:{c[k]}2)*0.1" if k % 4 == 3 else None for k in range(8)]], ["Cash", "=B2+B3", *[f"={a}4+{b}2+{b}3" for a, b in zip(c, c[1:])]]]
    p = saved(tmp_path, AB.book(M=m))
    edit(p, {**ROLL, "periods": 4})
    f = formulas(p)
    assert [f.get(("M", f"{x}3")) for x in "JKLM"] == [None, None, None, "=-SUM(J2:M2)*0.1"] and f["M", "M4"] == "=L4+M2+M3"


def faded(inputs: list, count: str = "Inputs!$B$3", check: bool = True, n: int = 4):
    """Growth goes from one figure to another over the periods, and a second sheet without headings adds the forecast up again."""
    c = [L(k + 2) for k in range(n)]
    m = [["USD m", *[f"{2027 + k}E" for k in range(n)]], ["Number", *[f"=COLUMNS($B$1:{x}$1)" for x in c]], ["Growth", *[f"=Inputs!$B$1+(Inputs!$B$2-Inputs!$B$1)*({x}2-1)/({count}-1)" for x in c]],
         ["Sales", "=100*(1+B3)", *[f"={a}4*(1+{b}3)" for a, b in zip(c, c[1:])]]]
    e = c[-1]
    s = [["Number", *["=COLUMN()-COLUMN($A$1)"] * n], ["Growth", *[f"=Inputs!$B$1+(Inputs!$B$2-Inputs!$B$1)*({x}1-1)/(MAX($B$1:${e}$1)-1)" for x in c]], ["Sales", "=100*(1+B2)", *[f"={a}3*(1+{b}2)" for a, b in zip(c, c[1:])]]]
    return AB.book(Inputs=inputs, M=m, Shadow=s, S=[("Sales, all years", f"=SUM(M!B4:{e}4)"), *([("Shadow", f"=SUM(Shadow!B3:{e}3)"), ("Check", '=IF(ABS(B1-B2)<0.001,"OK","ERROR")')] if check else [])])


FADE = [("Growth, first year", .08), ("Growth, last year", .02)]


def test_a_sheet_that_numbers_the_periods_and_a_typed_count_go_along_when_a_check_proves_it(tmp_path):
    p = saved(tmp_path, faded([*FADE, ("Forecast years", 4)]))
    msg = edit(p, {**ROLL, "periods": 2})
    f, total, level = formulas(p), 0, 100
    for k in range(6):
        level *= 1 + .08 + (.02 - .08) * k / 5
        total += level
    assert f["Inputs", "B3"] == 6 and f["Shadow", "G1"] == "=COLUMN()-COLUMN($A$1)" and f["Shadow", "G3"] == "=F3*(1+G2)" and f["S", "B2"] == "=SUM(Shadow!B3:G3)"
    assert near(shown(p, "S", "B1"), total) and near(shown(p, "S", "B2"), total) and shown(p, "S", "B3") == "OK" and names_cell(msg, "Inputs", "B3")


def test_a_typed_count_that_no_check_proves_is_asked_about_and_left(tmp_path):
    p = saved(tmp_path, faded([*FADE, ("Forecast years", 4)], check=False))
    msg = edit(p, ROLL)
    assert formulas(p)["Inputs", "B3"] == 4 and names_cell(msg, "Inputs", "B3") and "make it 5 if it counts the periods" in msg


@pytest.mark.parametrize("name,v", [("Years the growth takes to settle", 9), ("Useful life, years", 4), ("Workers", 4)])
def test_a_typed_figure_that_counts_something_else_is_not_mentioned(tmp_path, name, v):
    wb = faded([*FADE, (name, v)], count="COUNT($B$2:$E$2)")
    wb["M"].append(["Spend", *[f"={x}4/Inputs!$B$3" for x in "BCDE"]])
    p = saved(tmp_path, wb)
    msg = edit(p, ROLL)
    assert formulas(p)["Inputs", "B3"] == v and not names_cell(msg, "Inputs", "B3") and formulas(p)["M", "F3"].endswith("COUNT($B$2:$F$2)-1)")


@pytest.mark.parametrize("row", [["Case", 1, 2, 3, 4], ["Tranche", "=B9+1", "=B1+1", "=C1+1"], ["Step", "=COLUMN()-1", "=COLUMN()-1", "=COLUMN()-1", "=COLUMN()-1", "=COLUMN()-1"]])
def test_a_table_that_numbers_something_else_stays_as_it_is(tmp_path, row):
    wb = faded([*FADE, ("Forecast years", 4)], count="COUNT($B$2:$E$2)", check=False)
    wb.create_sheet("T").append(row)
    p = saved(tmp_path, wb)
    edit(p, ROLL)
    assert [c.value for c in openpyxl.load_workbook(p)["T"][1]] == row


# ---------------------------------------------------------------- what stands beside the timeline
def test_a_what_if_grid_under_the_periods_is_left_whole(tmp_path):
    wb = small([("Exit", "=M!D2")])
    m = wb["M"]
    for r in ([], ["What if", 1, 2, 3, 4], [.1, "=$D$2*B$5*$A6", "=$D$2*C$5*$A6", "=$D$2*D$5*$A6", "=$D$2*E$5*$A6"], [.2, "=$D$2*B$5*$A7", "=$D$2*C$5*$A7", "=$D$2*D$5*$A7", "=$D$2*E$5*$A7"],
              [.3, "=$D$2*B$5*$A8", "=$D$2*C$5*$A8", "=$D$2*D$5*$A8", "=$D$2*E$5*$A8"]):
        m.append(r)
    p = saved(tmp_path, wb)
    edit(p, ROLL)
    row = [c.value for c in openpyxl.load_workbook(p)["M"][6]]
    got = [v for v in row if v is not None]
    assert len(got) == 5 and row[:5] == got and all("$E$2" in v for v in got[1:]) and shown(p, "M", "E1") == 2028


def test_a_note_beside_the_periods_moves_and_stays_whole(tmp_path):
    wb = small([])
    wb["M"]["F2"], wb["M"]["F1"] = "grows with the market", "Note"
    p = saved(tmp_path, wb)
    edit(p, ROLL)
    f = formulas(p)
    assert f["M", "E1"] == 2028 and f["M", "E2"] == "=D2*1.1" and f["M", "G2"] == "grows with the market" and f["M", "G1"] == "Note"


def test_twice_is_as_right_as_once(tmp_path):
    for name in ("quarterly", "monthly", "down", "arabic", "french", "mixed"):
        p = make(name, tmp_path)
        edit(p, {**ROLL, "periods": 2})
        once = snapshot(p)
        p = make(name, tmp_path)
        edit(p, ROLL)
        edit(p, ROLL)
        assert snapshot(p) == once, name


def test_a_plain_roll_has_nothing_to_warn_of(tmp_path):
    c = "BCD"
    p = saved(tmp_path, AB.book(M=[["USD m", 2025, 2026, 2027], ["Sales", 10, "=B2*1.1", "=C2*1.1"], ["Costs", *[f"=-{x}2*0.6" for x in c]], ["Net", *[f"={x}2+{x}3" for x in c]]], S=[("Net, all years", "=SUM(M!B4:D4)")]))
    msg = edit(p, ROLL)
    assert not [w for w in ("check", "typed", "still read", "could not", "not rolled", "changed, because") if w in msg.split("Undo", 1)[-1]], msg


# ---------------------------------------------------------------- actuals
def actual_book():
    return AB.book(M=[["EUR m", "FY25A", "FY26E", "FY27E"], ["Sales", 100, "=B2*1.05", "=C2*1.05"], ["Costs", -60, "=-C2*0.6", "=-D2*0.6"], ["Result", "=B2+B3", "=C2+C3", "=D2+D3"], ["Margin", "=B4/B2", "=C4/C2", "=D4/D2"],
                      ["Headcount", 40, 42, 44]])


def test_the_year_is_an_actual_in_this_workbooks_way(tmp_path):
    p = saved(tmp_path, actual_book())
    msg = edit(p, {**ROLL, "periods": 0, "actual": "FY26", "actuals": [{"sheet": "M", "cell": "C2", "value": "104.5", "source": "Annual report, page 12"}, {"cell": "M!C3", "value": "(61)"}]})
    f = formulas(p)
    assert [f["M", f"C{r}"] for r in range(1, 7)] == ["FY26A", 104.5, -61, "=C2+C3", "=C4/C2", 42] and names_cell(msg, "M", "C6")
    assert "Annual report" in openpyxl.load_workbook(p)["M"]["C2"].comment.text and f["M", "D2"] == "=C2*1.05"


def test_a_figure_with_the_wrong_sign_or_unit_is_said(tmp_path):
    for value, sign in ((61, True), (-61000, True), (-61, False)):
        p = saved(tmp_path, actual_book())
        msg = edit(p, {**ROLL, "periods": 0, "actual": "FY26E", "actuals": [{"sheet": "M", "cell": "C3", "value": value}]})
        assert ("check the sign and the unit" in msg) == sign and formulas(p)["M", "C3"] == value


def test_a_link_with_no_figure_given_stays_a_forecast(tmp_path):
    wb = AB.book(Actuals=[["", "2025A", "2026E", "2027E"], ["Sales", 100, None, None], ["Costs", -60, -63, None]],
                 Model=[["", "2025A", "2026E", "2027E"], ["Sales", "=Actuals!B2", "=B2*1.1", "=C2*1.1"], ["Costs", "=Actuals!B3", "=-C2*0.6", "=-D2*0.6"], ["Net", "=B2+B3", "=C2+C3", "=D2+D3"]])
    p = saved(tmp_path, wb)
    msg = edit(p, {**ROLL, "periods": 0, "actual": "2026E"})
    f = formulas(p)
    assert f["Model", "C2"] == "=B2*1.1" and names_cell(msg, "Model", "C2") and f["Model", "C3"] == "=Actuals!C3" and f["Model", "C1"] == "2026A"         # the costs are there already


@pytest.mark.parametrize("link", ["=Start!$B$1", "=Start!B$1", "=Start!$B1"])
def test_the_figure_the_plan_starts_from_is_not_the_next_actual(tmp_path, link):
    def book():
        return AB.book(Start=[("Sales, 2025", 100), ("Costs, 2025", -60)], M=[["", "2025A", "2026E", "2027E"], ["Sales", link, "=B2*1.1", "=C2*1.1"], ["Costs", link.replace("1", "2"), "=-C2*0.6", "=-D2*0.6"], ["Net", "=B2+B3", "=C2+C3", "=D2+D3"]])
    if link == "=Start!B$1":                          # this one moves with the periods: nothing stands in C1 yet, so nothing is linked to it
        p = saved(tmp_path, book())
        edit(p, {**ROLL, "periods": 0, "actual": "2026E"})
        assert formulas(p)["M", "C2"] == "=B2*1.1"
        return
    p = saved(tmp_path, book())
    msg = edit(p, {**ROLL, "periods": 0, "actual": "2026E"})
    f = formulas(p)
    assert f["M", "C2"] == "=B2*1.1" and f["M", "C3"] == "=-C2*0.6" and names_cell(msg, "M", "C2") and f["Start", "B1"] == 100
    p = saved(tmp_path, book())
    edit(p, {**ROLL, "periods": 0, "actual": "2026E", "actuals": [{"sheet": "M", "cell": "C2", "value": 104}]})
    f = formulas(p)
    assert f["M", "C2"] == 104 and f["Start", "B1"] == 100 and f["M", "D2"] == "=C2*1.1" and f["M", "C1"] == "2026A" and f["M", "C4"] == "=C2+C3"


def test_an_actual_year_of_the_buyout_leaves_the_year_it_started_from(tmp_path):
    p = tmp_path / "lbo.xlsx"
    p.write_bytes((APP / "engines/office_kits/excel/examples/Example_LBO.xlsx").read_bytes())
    was = formulas(p)
    edit(p, {**ROLL, "actual": "2026E", "actuals": [{"sheet": "Operating", "cell": "D6", "value": 131}, {"sheet": "Operating", "cell": "D8", "value": 28.5}]})
    f = formulas(p)
    assert f["Operating", "D6"] == 131 and f["Operating", "D8"] == 28.5 and f["Operating", "D18"] == was["Operating", "D18"] and f["Operating", "C6"] == "=Inputs!$B$5"
    assert [f["Inputs", f"B{r}"] for r in range(5, 14)] == [was["Inputs", f"B{r}"] for r in range(5, 14)] and near(shown(p, "Operating", "E6"), 131 * 1.09)


def test_actual_and_forecast_over_the_years_move_by_one(tmp_path):
    wb = AB.book(M=[["", "Actual", None, "Forecast", None], ["EUR m", 2024, 2025, 2026, 2027], ["Sales", 90, 100, "=C3*1.05", "=D3*1.05"]])
    wb["M"].merge_cells("B1:C1")
    wb["M"].merge_cells("D1:E1")
    p = saved(tmp_path, wb)
    edit(p, {**ROLL, "actual": 2026, "actuals": [{"sheet": "M", "cell": "D3", "value": 103}]})
    f, s = formulas(p), snapshot(p)
    assert f["M", "D3"] == 103 and f["M", "F2"] == 2028 and f["M", "F3"] == "=E3*1.05" and f["M", "B1"] == "Actual" and f["M", "E1"] == "Forecast"
    assert sorted(str(m) for m in openpyxl.load_workbook(p)["M"].merged_cells.ranges) == ["B1:D1", "E1:F1"], s


BAD = {"text for a number": {"periods": "two"}, "fewer than none": {"periods": -1}, "hundreds": {"periods": 500}, "a year in words": {"to": "next year"}, "far away": {"to": 2400}, "a word as a figure": {"actual": "FY26E", "actuals": [{"cell": "C2", "value": "about 40"}]},
       "no value": {"actual": "FY26E", "actuals": [{"cell": "C2"}]}, "not a list of cells": {"actual": "FY26E", "actuals": ["C2=43"]}, "a label": {"actuals": [{"cell": "A2", "value": 3}]}, "a heading": {"actuals": [{"cell": "C1", "value": 3}]},
       "two periods at once": {"actuals": [{"cell": "C2", "value": 3}, {"cell": "D2", "value": 3}]}, "no such sheet": {"actuals": [{"sheet": "Nowhere", "cell": "C2", "value": 3}]}, "a sheet with no periods": {"sheet": "S"}}


@pytest.mark.parametrize("case", BAD)
def test_a_step_that_makes_no_sense_changes_nothing(tmp_path, case):
    wb = actual_book()
    wb.create_sheet("S")["A1"] = "Notes"
    refused(saved(tmp_path, wb), {**ROLL, **BAD[case]})


@pytest.mark.parametrize("heads,new", [(["Jan-Jun 2026", "Jul-Dec 2026"], "Jan-Jun 2027"), (["Apr-Jun 2026", "Jul-Sep 2026", "Oct-Dec 2026"], "Jan-Mar 2027"), (["Apr 25 - Mar 26", "Apr 26 - Mar 27"], "Apr 27 - Mar 28"),
                                       (["janv.-juin 2026", "juil.-déc. 2026"], "janv.-juin 2027")])
def test_a_heading_from_one_month_to_another_goes_on(tmp_path, heads, new):
    p = saved(tmp_path, small([], len(heads), heads))
    edit(p, ROLL)
    assert formulas(p)["M", f"{L(len(heads) + 2)}1"] == new


@pytest.mark.parametrize("heads", [["Oct", "Nov", "Dec"], ["Apr-Jun", "Jul-Sep", "Oct-Dec"], ["Q1", "Q2", "Q3", "Q4"]])
def test_headings_that_would_start_again_without_a_year_are_refused(tmp_path, heads):
    msg = refused(saved(tmp_path, small([], len(heads), heads)), ROLL)
    assert "year" in msg


def test_the_pattern_of_the_periods_before_wins_over_one_odd_cell(tmp_path):
    m = [["USD m", 2025, 2026, 2027, 2028], ["Rate", .2, .21, .22, .23], ["Sales", 100, 110, 121, 133], ["Tax", "=-B3*B2", "=-C3*C2", "=-D3*D2", "=-E3*C2"], ["Cost", "=-B3/2", "=-C3/2", "=-D3/2", "=-SUM(B3:E3)/2"]]
    p = saved(tmp_path, AB.book(M=m))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["M", "F4"] == "=-F3*F2" and f["M", "E4"] == "=-E3*C2" and names_cell(msg, "M", "E4")


def test_actuals_that_would_bring_an_error_are_refused(tmp_path):
    p = saved(tmp_path, actual_book())
    refused(p, {**ROLL, "periods": 0, "actual": "FY26E", "actuals": [{"cell": "C2", "value": 0}]})


def test_a_check_that_would_break_is_named_and_the_file_untouched(tmp_path):
    p = saved(tmp_path, small([("Plan agreed with the board", 33.1), ("Check", '=IF(ABS(SUM(M!B2:D2)-B1)<0.01,"OK","ERROR")')]))
    msg = refused(p, ROLL)
    assert names_cell(msg, "S", "B2") and "check" in msg


def test_a_workbook_with_no_figures_stored_is_rolled(tmp_path):
    p = Path(tmp_path) / "raw.xlsx"
    small([("Total", "=SUM(M!B2:D2)")]).save(p)                                    # as a program writes it: no results in it
    msg, err = OM.edit_office_file(str(p), [ROLL], in_place=True)
    assert not err and formulas(p)["S", "B1"] == "=SUM(M!B2:E2)", msg


def test_steps_after_the_roll_name_cells_where_they_are_then(tmp_path):
    p = make("appendix", tmp_path)
    edit(p, ROLL, {"op": "set_cell", "sheet": "Model", "cell": "E4", "value": -6})
    assert formulas(p)["Model", "E4"] == -6 and near(shown(p, "Model", "E5"), 133.1 * .3 - 6) and EB.names_cell("Model!E4", "Model", "E4")


# ---------------------------------------------------------------- assumptions listed one under the other
def listed(names=("Growth 2026", "Growth 2027", "Growth 2028"), after="Tax rate", ref=lambda k: f"In!$B${k}", named=False):
    """Assumptions in a list, one row for each year, that a model across reads one after the other."""
    from openpyxl.workbook.defined_name import DefinedName
    rows = [["Assumption", "Value", "Source"], *[[n, v, f"Board paper {2025 + k}"] for k, (n, v) in enumerate(zip(names, (.08, .07, .06)))], [after, .25, "Law"], ["Mean growth", "=AVERAGE(B2:B4)", None]]
    c = "BCDE"
    m = [["USD m", "2025A", "2026E", "2027E", "2028E"], ["Sales", 100, *[f"={c[k]}2*(1+{ref(k + 2)})" for k in range(3)]], ["Tax", *[f"=-{x}2*0.2*In!$B$5" for x in c]]]
    wb = AB.book(In=rows, M=m)
    for k in range(3) if named else ():
        wb.defined_names[f"growth_{2026 + k}"] = DefinedName(f"growth_{2026 + k}", attr_text=f"In!$B${k + 2}")
    return wb


@pytest.mark.parametrize("names,new", [(("Growth 2026", "Growth 2027", "Growth 2028"), "Growth 2029"), (("g_fy2026", "g_fy2027", "g_fy2028"), "g_fy2029"), (("Year 1", "Year 2", "Year 3"), "Year 4"),
                                       (("نمو ٢٠٢٦", "نمو ٢٠٢٧", "نمو ٢٠٢٨"), "نمو ٢٠٢٩"), (("Croissance FY26E", "Croissance FY27E", "Croissance FY28E"), "Croissance FY29E")])
def test_a_list_with_a_row_for_each_year_gets_the_new_year(tmp_path, names, new):
    p = saved(tmp_path, listed(names))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["In", "A5"] == new and f["In", "B5"] == .06 and ("In", "C5") not in f and f["In", "A6"] == "Tax rate" and f["In", "B7"] == "=AVERAGE(B2:B5)"
    assert f["M", "F2"] == "=E2*(1+In!$B$5)" and f["M", "F3"] == "=-F2*0.2*In!$B$6" and f["M", "B3"] == "=-B2*0.2*In!$B$6"
    assert near(shown(p, "M", "F2"), 100 * 1.08 * 1.07 * 1.06 * 1.06) and names_cell(msg, "In", "B5")
    edit(p, ROLL)
    assert formulas(p)["M", "G2"] == "=F2*(1+In!$B$6)" and formulas(p)["In", "A7"] == "Tax rate"


def test_a_name_for_each_year_gets_the_new_year(tmp_path):
    p = saved(tmp_path, listed(ref=lambda k: f"growth_{2024 + k}", named=True))
    msg = edit(p, {**ROLL, "periods": 2})
    f = formulas(p)
    assert f["M", "F2"] == "=E2*(1+growth_2029)" and f["M", "G2"] == "=F2*(1+growth_2030)" and snapshot(p)["names"]["growth_2030"].replace("$", "") == "In!B6" and "growth_2030" in msg
    assert near(shown(p, "M", "G2"), 100 * 1.08 * 1.07 * 1.06 ** 3)


def test_a_list_that_goes_further_than_the_model_is_read_on(tmp_path):
    p = saved(tmp_path, listed(after="Growth 2029"))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["M", "F2"] == "=E2*(1+In!$B$5)" and f["In", "A5"] == "Growth 2029" and f["In", "B5"] == .25 and f["In", "A6"] == "Mean growth" and "row of its own" not in msg


@pytest.mark.parametrize("names", [("Growth, first year", "Growth, next year", "Growth, then"), ("Shops", "Web", "Wholesale")])
def test_the_new_period_never_reads_the_next_thing_in_a_list(tmp_path, names):
    p = saved(tmp_path, listed(names))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["M", "F2"] == "=E2*(1+In!$B$4)" and f["In", "A5"] == "Tax rate" and "the last there is" in msg


# ---------------------------------------------------------------- a terminal value and its typed power
@pytest.mark.parametrize("power,new", [("^3", "^4"), ("^(3)", "^(4)"), ("^(3-0.5)", "^(4-0.5)")])
def test_a_terminal_value_is_brought_back_from_the_new_end(tmp_path, power, new):
    c = "BCD"
    m = [["", 2026, 2027, 2028, "Terminal"], ["Cash flow", 10, "=B2*1.1", "=C2*1.1", "=D2*1.02"], ["Value", *[f"={x}2/1.08{power.replace('3', str(k))}" for k, x in enumerate(c, 1)], f"=E2/(0.08-0.02)/1.08{power}"]]
    p = saved(tmp_path, AB.book(M=m, S=[("Terminal value today", f"=M!D2*1.02/(0.08-0.02)/1.08{power}"), ("Cube", "=2^3"), ("Value", "=SUM(M!B3:E3)")]))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["M", "E3"] == f"=E2/1.08{new}" and f["M", "F3"] == f"=F2/(0.08-0.02)/1.08{new}" and f["S", "B1"] == f"=M!E2*1.02/(0.08-0.02)/1.08{new}" and f["S", "B2"] == "=2^3" and names_cell(msg, "M", "F3")
    back = eval(new.replace("^", ""))  # noqa: S307 - the power as typed above
    flows = [10 * 1.1 ** k for k in range(4)]
    whole = sum(v / 1.08 ** (back - 3 + k) for k, v in enumerate(flows)) + flows[-1] * 1.02 / .06 / 1.08 ** back
    assert near(shown(p, "S", "B3"), whole)
    edit(p, ROLL)
    assert formulas(p)["S", "B1"].endswith(power.replace("3", "5")) and formulas(p)["M", "G3"].endswith(power.replace("3", "5"))


@pytest.mark.parametrize("n,heads,f", [(12, MONTHS, "=(1+M!M2/M!L2-1)^12-1"), (4, QUARTERS, "=(M!E2/M!D2)^4-1"), (5, YEARS, "=M!F2^2")])
def test_a_power_that_isnt_a_count_of_the_periods_stays(tmp_path, n, heads, f):
    wb = small([("A year at this pace", f)], n, heads[:n])
    for c in wb["M"][1][1:]:
        c.number_format = "mmm-yy"
    p = saved(tmp_path, wb)
    edit(p, ROLL)
    assert formulas(p)["S", "B1"].partition("^")[2] == f.partition("^")[2] and L(n + 2) + "2" in formulas(p)["S", "B1"]


def test_a_result_named_after_the_old_end_goes_along_with_what_it_meets(tmp_path):
    """Until now B1 stayed on 2027 and was named in the reply, with a value of one year's cash flow and another year's factor beside it."""
    s = [("Cash flow 2027", "=M!D2"), ("Factor at the end", "=1/1.08^COUNT(M!B2:D2)"), ("Closing debt", "=M!D3"), ("Value", "=B1*B2/0.06"), ("Equity", "=B4-B3")]
    p = saved(tmp_path, small(s))
    msg = edit(p, ROLL)
    f = formulas(p)
    assert f["S", "B1"] == "=M!E2" and f["S", "A1"] == "Cash flow 2028" and f["S", "B3"] == "=M!E3" and "'Cash flow 2027' is 'Cash flow 2028' now" in msg
    p = saved(tmp_path, small([("Cash flow 2027", "=M!D2"), ("Closing debt", "=M!D3"), ("Twice", "=B1*2"), ("Net", "=-B2")]))
    msg = edit(p, ROLL)
    assert "went along" not in msg and formulas(p)["S", "B1"] == "=M!D2"                                     # each stands for itself
