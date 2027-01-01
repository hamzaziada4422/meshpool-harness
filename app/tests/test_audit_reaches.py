"""A figure that reaches a total through another summand is not left out of it (1 January 2027: a right group pack in pounds, with the euros of one company in
the column before its pounds, had five proven faults). Each layout stands beside the same one that really lacks a figure. All companies are invented."""
import pytest
from openpyxl import Workbook

from engines.sheets import audit
from engines.sheets.graph import letters

LACKS = ("sum_row", "sum_column", "sum_period", "group_part", "left_out", "roll_misses", "odd_one", "odd_row", "beside")
LINES = [("Sales", 4186500, 1042600, 1574900), ("Cost of sales", -2511900, -625500, -944900), ("Other income", 41000, 12000, 18500), ("Overheads", -1105000, -301000, -402000)]


def _told(tmp_path, sheets) -> list:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(tmp_path / "pack.xlsx")
    return audit.report(tmp_path / "pack.xlsx")["findings"]


# what stands before the company's figure in the group's terms, and how that one comes out of it
PAIRS = {
    "currency": ("Kilsheen €", "Kilsheen £", "={0}/Workings!$B$1", 1.17),
    "thousands": ("Kilsheen £", "Kilsheen £000", "={0}/Workings!$B$1", 1000),
    "share": ("Kilsheen in full", "Kilsheen, our share", "={0}*Workings!$B$1", 0.6),
    "gross and net": ("Kilsheen gross", "Kilsheen net", "={0}*(1-Workings!$B$1)", 0.2),
    "local and group": ("Kilsheen local", "Kilsheen group", "=ROUND({0}*Workings!$B$1,0)", 0.85),
}


def _columns(pair, total, two_sheets=False, lines=LINES):
    """Foods B, Merrow C, Kilsheen twice D and E, Between F, Group G."""
    first, then, how, rate = PAIRS[pair]
    rows, more = [["", "Foods", "Merrow", first, then, "Between companies", "Group total"]], [["Rate", rate], ["Line", first, "Worked out"]]
    for r, (name, *v) in enumerate(lines, 2):
        more.append([name, f"=Pack!D{r}", how.format(f"B{r + 1}").replace("Workings!", "")])
        rows.append([name, *v, f"=Workings!C{r + 1}" if two_sheets else how.format(f"D{r}"), -120000 if r == 2 else 0, total.replace("#", str(r))])
    return {"Pack": rows, "Workings": more if two_sheets else more[:1]}


def _turned(sheets):
    """The same with the companies in the rows and the lines in the columns."""
    import re
    def turn(f):
        return re.sub(r"(?<![A-Za-z!$])([A-G])(\d+)", lambda m: f"{letters(int(m[2]))}{ord(m[1]) - 64}", f) if isinstance(f, str) and f.startswith("=") else f
    return {"Pack": [[turn(v) for v in row] for row in zip(*sheets["Pack"])], "Workings": sheets["Workings"]}


RIGHT = ["=SUM(B#:C#,E#:F#)", "=B#+C#+E#+F#", "=SUM(B#:C#)+E#+F#"]


@pytest.mark.parametrize("total", RIGHT)
@pytest.mark.parametrize("down, two_sheets", [(False, False), (False, True), (True, False)], ids=["columns", "over two sheets", "rows"])
@pytest.mark.parametrize("pair", PAIRS)
def test_what_reaches_the_total_through_another_figure_is_not_left_out(pair, down, two_sheets, total, tmp_path):
    sheets = _columns(pair, total, two_sheets)
    assert [f["message"] for f in _told(tmp_path, _turned(sheets) if down else sheets) if f["rule"] in LACKS] == []


@pytest.mark.parametrize("down, two_sheets", [(False, False), (False, True), (True, False)], ids=["columns", "over two sheets", "rows"])
@pytest.mark.parametrize("pair", PAIRS)
def test_the_figure_that_is_really_missing_is_still_found(pair, down, two_sheets, tmp_path):
    sheets = _columns(pair, "=B#+C#+F#", two_sheets)
    got = [f for f in _told(tmp_path, _turned(sheets) if down else sheets) if f["rule"] in LACKS]
    assert got and all(("E5" if down else "E") in f["message"] or "Kilsheen" in f["message"] for f in got), got
    assert all(PAIRS[pair][1] in f["message"] for f in got), [f["message"] for f in got]
    assert not any(f["fix"] and "D" in f["fix"]["formula"] and not down for f in got), got


def test_two_currencies_in_the_headings_prove_nothing(tmp_path):
    rows = [["", "Foods £", "Merrow £", "Kilsheen €", "Group total £"]] + [[n, *v, f"=B{r}+C{r}"] for r, (n, *v) in enumerate(LINES, 2)]
    got = _told(tmp_path, {"Pack": rows})
    assert got and {f["level"] for f in got if f["rule"] in LACKS} == {"question"} and not any(f["level"] == "fault" for f in got), got


def test_one_company_typed_twice_is_no_proven_fault(tmp_path):
    rows = [["", "Foods", "Merrow", "Kilsheen local", "Kilsheen group", "Group total"]] + [[n, *v, round(v[2] * 0.85), f"=B{r}+C{r}+E{r}"] for r, (n, *v) in enumerate(LINES, 2)]
    assert not [f for f in _told(tmp_path, {"Pack": rows}) if f["level"] == "fault"]


def test_a_column_that_one_total_lacks_is_a_proven_fault(tmp_path):
    rows = [["", "Foods £", "Merrow £", "Kilsheen £", "Group total £"]] + [[n, *v, f"=B{r}+C{r}" + ("" if r == 3 else f"+D{r}")] for r, (n, *v) in enumerate(LINES, 2)]
    (f,) = [f for f in _told(tmp_path, {"Pack": rows}) if f["level"] == "fault"]
    assert f["where"] == "Pack!E3" and f["fix"]["formula"] == "=B3+C3+D3", f


# ------------------------------------------------------------------------------------------------ the other rules
def _sheets(total):
    def company(k, rate=""):
        return [["GBP k", "Amount"]] + [[n, f"='Kilsheen EUR'!B{r}/1.17" if rate else 1000 * k + r] for r, n in enumerate(("Sales", "Costs", "Overheads", "Tax"), 2)]
    return {"Foods": company(4), "Merrow": company(2), "Kilsheen EUR": company(3), "Kilsheen GBP": company(0, "r"),
            "All": [["GBP k", "Amount"]] + [[n, total.replace("#", str(r))] for r, n in enumerate(("Sales", "Costs", "Overheads", "Tax"), 2)]}


def test_a_company_with_a_sheet_in_each_currency(tmp_path):
    assert [f for f in _told(tmp_path, _sheets("=Foods!B#+Merrow!B#+'Kilsheen GBP'!B#")) if f["rule"] in LACKS] == []
    got = [f for f in _told(tmp_path, _sheets("=Foods!B#+Merrow!B#")) if f["rule"] in LACKS]
    assert got and all(f["rule"] == "group_part" and "leaves out Kilsheen GBP" in f["message"] for f in got), got


def _statement(ebitda):
    rows = [["EUR k", 2024, 2025, 2026], ["Revenue", 900, 950, 990], ["Operating costs $", -400, -420, -440], ["Operating costs", "=B3*0.92", "=C3*0.92", "=D3*0.92"]]
    return {"Plan": rows + [["EBITDA"] + [ebitda.replace("#", c) for c in "BCD"]]}


def test_a_line_of_the_statement_in_another_currency(tmp_path):
    assert [f for f in _told(tmp_path, _statement("=#2+#4")) if f["rule"] in LACKS] == []
    assert not any("$" in f["said"] and f["rule"] in LACKS for f in _told(tmp_path, _statement("=#2*1")))


def _loan(close):
    rows = [["GBP k", 2025, 2026, 2027], ["Opening loan", 900, "=B5", "=C5"], ["Drawdown €", 117, 234, 351], ["Drawdown £", "=B3/1.17", "=C3/1.17", "=D3/1.17"]]
    return {"Loan": rows + [["Closing loan"] + [close.replace("#", c) for c in "BCD"]]}


def test_a_movement_of_a_loan_in_another_currency(tmp_path):
    assert [f for f in _told(tmp_path, _loan("=#2+#4")) if f["rule"] in LACKS] == []
    got = [f for f in _told(tmp_path, _loan("=#2*1")) if f["rule"] in LACKS]
    assert all("Drawdown £" in f["said"] for f in got), got


def _quarters(total):
    rows = [["GBP k", "Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "Q4 2026", "FY 2026"]]
    return {"Plan": rows + [[n, v, v + 1, v + 2, v + 5, f"=E{r}/1.17", total.replace("#", str(r))] for r, (n, v) in enumerate((("Sales", 400), ("Rent", 50), ("Wages", 90)), 2)]}


def test_a_quarter_that_stands_there_in_two_currencies(tmp_path):
    assert [f for f in _told(tmp_path, _quarters("=SUM(B#:D#)+F#")) if f["rule"] in LACKS] == []


def test_sales_that_grow_out_of_the_year_before_are_left_out_all_the_same(tmp_path):
    rows = [["EUR k", 2024, 2025, 2026, 2027, "Total 2024 to 2027"]] + [[n, v, *(f"={c}{r}*1.05" for c in "BCD"), f"=SUM({a}{r}:E{r})"] for r, (n, v, a) in enumerate((("Sales", 400, "C"), ("Rent", 50, "B"), ("Wages", 90, "B")), 2)]
    got = [f for f in _told(tmp_path, {"Plan": rows}) if f["rule"] in (*LACKS, "sum_period")]
    assert [f["where"] for f in got] == ["Plan!F2"], got


def test_an_extra_line_that_one_year_lacks_is_found_although_it_reaches_the_total(tmp_path):
    """Depreciation is in the profit and added back: the other years take it both ways, so the year without it is wrong."""
    rows = [["EUR k", 2024, 2025, 2026, 2027], ["Depreciation", -40, -42, -45, -47], ["Operating profit"] + [f"=300+{c}2" for c in "BCDE"],
            ["Add back"] + [f"=-{c}2" for c in "BCDE"], ["Cash flow"] + [f"={c}3-{c}2" for c in "BC"] + ["=D3", "=E3-E2"]]
    assert any(f["where"] == "Plan!D5" for f in _told(tmp_path, {"Plan": rows}))


def test_the_last_line_of_a_list_is_still_missed_by_its_total(tmp_path):
    rows = [["EUR", "2025", "2026", "2027"]] + [[m, 400 + 7 * k, 420 + 9 * k, 450 + 4 * k] for k, m in enumerate(("Kiosk", "Harbour", "Station", "Market", "Airport"))]
    rows.append(["Total", "=SUM(B2:B5)", "=SUM(C2:C6)", "=SUM(D2:D6)"])
    rows.append(["Change on the year before", None, "=C7/B7-1", "=D7/C7-1"])
    found = [f for f in _told(tmp_path, {"Takings": rows}) if f["rule"] in LACKS]
    assert [(f["where"], f["level"], f["fix"]["formula"]) for f in found] == [("Takings!B7", "fault", "=SUM(B2:B6)")]



# East stands in no total, but something worked out from it does: that isn't East itself
TOUCHED = {"two per cent of it": "=D#*2%", "a condition": "=IF(D#>1000,50,20)", "the largest": "=MAX(B#:D#)*0.01", "a share of them all": "=SUM(B#:D#)*1%", "which is the best": "=IF(MAX(B#:D#)=B#,50,10)"}


def _regions(extra, total, head=("North", "South", "East", "Transport"), lines=LINES):
    return {"Pack": [["GBP", *head, "Total"]] + [[n, *v, extra.replace("#", str(r)), (total(r) if callable(total) else total).replace("#", str(r))] for r, (n, *v) in enumerate(lines, 2)]}


@pytest.mark.parametrize("extra", TOUCHED.values(), ids=TOUCHED)
def test_a_region_that_is_only_looked_at_is_missing_from_every_total(extra, tmp_path):
    got = [f for f in _told(tmp_path, _regions(extra, "=B#+C#+E#")) if f["rule"] == "sum_column"]
    assert [(f["level"], f["where"], f["fix"]["formula"]) for f in sorted(got, key=lambda f: f["where"])] == [("fault", f"Pack!F{r}", f"=B{r}+C{r}+E{r}+D{r}") for r in range(2, 6)]


@pytest.mark.parametrize("extra", ["=D#*2%", "=D#*0.2"])
@pytest.mark.parametrize("whole, less", [("=B#+C#+D#+E#", "=B#+C#+E#"), ("=SUM(B#:E#)", "=SUM(B#:C#)+E#")])
def test_the_one_total_that_lacks_what_the_others_take_is_a_fault_with_its_repair(extra, whole, less, tmp_path):
    got = [f for f in _told(tmp_path, _regions(extra, lambda r: less if r == 3 else whole)) if f["rule"] in LACKS]
    assert [(f["rule"], f["level"], f["where"], f["fix"]["formula"]) for f in got] == [("sum_column", "fault", "Pack!F3", less.replace("#", "3") + "+D3")], got


def test_a_list_whose_rounding_reads_the_line_that_is_missing(tmp_path):
    rows = [["GBP", 2025, 2026], ["Kiosk", 400, 410], ["Harbour", 500, 510], ["Airport", 904, 917], ["Rounding", *(f"=ROUND(SUM({c}2:{c}4),-1)-SUM({c}2:{c}4)" for c in "BC")], ["Total", "=B2+B3+B5", "=C2+C3+C5"]]
    got = [f for f in _told(tmp_path, {"P": rows}) if f["rule"] in LACKS]
    assert got and all("Airport" in f["message"] and f["level"] == "question" for f in got), got


def _company(*v):
    return [["GBP", "Amount"], *([n, x] for n, x in zip(("Sales", "Costs", "Fee"), v))]


def test_a_company_that_the_group_lacks_although_another_one_takes_a_fee_from_it(tmp_path):
    sheets = {"Home": _company(400, -200, 9), "Merrow": _company("=200+Oslo!B2*0.01", -90, 3), "Oslo": _company(700, -500, 4), "Group": _company(*(f"=Home!B{r}+Merrow!B{r}" for r in (2, 3, 4)))}
    got = [f for f in _told(tmp_path, sheets) if f["rule"] == "group_part"]
    assert {f["where"] for f in got} == {"Group!B2", "Group!B3", "Group!B4"} and all("Oslo" in f["message"] for f in got), got


PAY = [("Ash", 400, 50, 9000), ("Birch", 420, 0, 7000), ("Cedar", 390, 20, 8000), ("Elm", 500, 10, 11000)]
SOUND = {
    "pay with a commission on sales": _regions("=D#*2%", "=B#+C#+E#", ("Basic pay", "Overtime", "Sales", "Commission"), PAY),
    "pay with a bonus for good sales": _regions("=IF(D#>8000,50,20)", "=B#+C#+E#", ("Basic pay", "Overtime", "Sales", "Bonus"), PAY),
    "a small share of a joint venture": _regions("=D#*5%", "=B#+C#+E#", ("Home", "Merrow", "Joint venture 100%", "Joint venture 5% share")),
    "yen, said by no heading": _regions("=ROUND(D#*0.0053,0)", "=B#+C#+E#", ("Home", "Merrow", "Tokyo local", "Tokyo group"), [(n, a, b, c * 190) for n, a, b, c in LINES]),
    "a fee from a hotel of someone else": {"Pack": [["GBP", "Home", "Merrow", "Managed hotel", "Fee from it", "Total"], ["Sales", 5200, 1800, 2400, "=D2*3%", "=B2+C2+E2"],
                                                   *([n, a, b, c, 0, f"=B{r}+C{r}+E{r}"] for r, (n, a, b, c) in enumerate((("Cost of sales", -3100, -990, -1500), ("Overheads", -900, -310, -420), ("Payroll", -300, -100, -90)), 3))]},
    "the group in euros, by way of another sheet": {"Pack": [["GBP k", "Home", "Merrow", "UK group", "UK group in €", "Lyon", "Group total"], *([n, a, b, f"=B{r}+C{r}", f"=V!B{r}", c, f"=D{r}+F{r}"] for r, (n, a, b, c) in enumerate(LINES, 2))],
                                                    "V": [["Line", "€"], *([n, f"=Pack!D{r}*1.17"] for r, (n, *_) in enumerate(LINES, 2))]},
    "a commission among the costs": {"P": [["GBP k", 2025, 2026], ["Rent", 50, 51], ["Sales", 900, 950], ["Commission on sales", "=B3*2%", "=C3*2%"], ["Payroll", 300, 310], ["Total costs", "=B2+B4+B5", "=C2+C4+C5"]]},
}


@pytest.mark.parametrize("sheets", SOUND.values(), ids=SOUND)
def test_a_figure_of_another_kind_behind_a_right_total_is_no_fault(sheets, tmp_path):
    got = [f for f in _told(tmp_path, sheets) if f["rule"] in LACKS]
    assert not any(f["level"] == "fault" for f in got), got
    assert got == [] or "Managed hotel" in got[0]["message"], got
