"""Right cells that were still told as faults in the second blind comparison (31 Dec 2026), rebuilt from their description: totals of two different
years, a difference the workbook reports and explains, a count per company beside its currency, a check that shows 0. Beside each stands the slip that
its check still has to find. LibreOffice 24.2.7. All companies are invented."""
import pytest
from openpyxl import Workbook

from engines.forge.common import find_soffice
from engines.sheets import audit

pytestmark = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _told(tmp_path, sheets, level=None) -> list:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for row in rows:
            ws.append(row)
    wb.save(tmp_path / "plan.xlsx")
    return [f for f in audit.report(tmp_path / "plan.xlsx")["findings"] if level in (None, f["level"])]


# ------------------------------------------------------------------------------------------------ two different years
OWED, OWNED = "Total liabilities and equity", "Total assets"
YEARS = {
    "two columns": {"Summary": [["EUR m", "FY2025", "FY2026"], ["Revenue", 100, "=B2*1.1"], [OWED, 170.4, None], [OWNED, None, "=SUM(Data!B2:B3)"], ["Margin", 10, "=C2*0.1"]],
                    "Data": [["Item", "FY2026"], ["Cash", 33.9], ["Fixed", 150]]},
    "two tables": {"BS": [["Balance sheet FY2025"], ["EUR m", "FY2025"], ["Cash", 20.4], ["Fixed assets", 150], [OWED, 170.4], [], ["Balance sheet FY2026"], ["EUR m", "FY2026"], ["Cash", 33.9],
                          ["Fixed assets", 150], [OWNED, "=SUM(B9:B10)"]]},
    "a long list": {"BS": [["Year", "Item", "EUR m"], ["FY2025", OWED, 170.4], ["FY2026", "Cash", 33.9], ["FY2026", "Fixed assets", 150], ["FY2026", OWNED, "=C3+C4"], ["", "Net", "=C5*1"], ["", "x", "=C6+1"]]},
    "the year in the name": {"BS": [["EUR m", "Amount"], [OWED + " FY2025", 170.4], ["Cash", 33.9], ["Fixed assets", 150], [OWNED + " FY2026", "=B3+B4"], ["Debt ratio", "=60/B5"], ["Double", "=B5*2"]]},
    "a check of the change": {"BS": [["EUR m", "FY2025", "FY2026"], ["Cash", 20.4, "=B2+13.5"], ["Fixed assets", 150, 150], [OWNED, "=SUM(B2:B3)", "=SUM(C2:C3)"]],
                              "Checks": [["Check", OWNED + " FY2026", OWNED + " FY2025", "Difference"], ["Change of the balance sheet total", "=BS!C4", "=BS!B4", "=B2-C2"]]},
}


@pytest.mark.parametrize("name", YEARS)
def test_totals_of_two_years_are_not_held_against_each_other(name, tmp_path):
    assert _told(tmp_path, YEARS[name], "fault") == []


@pytest.mark.parametrize("name", ["two columns", "two tables", "a long list", "the year in the name"])
def test_totals_of_one_year_still_are(name, tmp_path):
    one = {s: [[v.replace("FY2026", "FY2025") if isinstance(v, str) and (name != "two columns" or s == "Data") else v for v in row] for row in rows] for s, rows in YEARS[name].items()}
    if name == "two columns":
        one["Summary"][3] = [OWNED, "=SUM(Data!B2:B3)"]
    (f,) = [f for f in _told(tmp_path, one, "fault") if f["rule"] in ("not_equal", "balance")]
    assert ("13.5" in f["message"] or f["rule"] == "balance") and " 0 apart" not in f["message"], f


# ------------------------------------------------------------------------------------------------ a real difference that the workbook explains
def _rec(notes, off="=ROUND(B11-C11,2)"):
    rows = [["Model against the source"], ["Item", "Model", "Source", "Check"]] + [[f"Account {i - 2}", 100 + i, 100 + i, f"=ROUND(B{i}-C{i},2)"] for i in range(3, 11)] + [["Account 9", 1096, 1000, off]]
    return {"Data": [["Item", "EUR k"], ["Model", 1096], ["Source", 1000], ["Gap", "=B2-B3"]], "Checks": rows, "Notes": [[n] for n in notes]}


@pytest.mark.parametrize("notes, level", [
    (["The difference of 96 on Account 9 is the March invoice, which the source leaves out."], "question"),
    (["The team has 96 people in four offices of the group."], "fault"), (["Account 9 is checked against the source once a month."], "fault"), ([], "fault")],
    ids=["explained", "the figure alone", "the row alone", "nothing said"])
def test_a_difference_that_a_note_explains_is_no_fault(notes, level, tmp_path):
    (f,) = [f for f in _told(tmp_path, _rec(notes)) if f["rule"] == "check_fails"]
    assert f["level"] == level and ("March invoice" in f["message"]) is (level == "question"), f


# ------------------------------------------------------------------------------------------------ a count has no currency
def _portfolio(head, total="=SUM(F6:F11)"):
    names = [("Alder", "GBP"), ("Birch", "USD"), ("Cedar", "GBP"), ("Dune", "USD"), ("Elm", "GBP"), ("Fern", "USD")]
    return {"Portfolio": [["Portfolio"], [], [], ["Company", "Currency", "Revenue", "EBITDA", "Margin", head], ["", "", "m", "m", "%", ""]]
            + [[n, c, 100 + i, 20 + i, f"=D{6 + i}/C{6 + i}", 3 + i] for i, (n, c) in enumerate(names)] + [["Total", "", "", "", "", total]]}


@pytest.mark.parametrize("head", ["Employees", "Number of filings", "Trades", "Peers", "Quarters in the data", "Rows checked"])
def test_a_count_for_each_company_has_no_currency(head, tmp_path):
    assert [f for f in _told(tmp_path, _portfolio(head)) if f["rule"] == "currency"] == []


@pytest.mark.parametrize("head", ["Net debt", "Amount", "Loans"])
def test_amounts_in_two_currencies_are_still_asked_about(head, tmp_path):
    wb = _portfolio(head)
    assert [f["where"] for f in _told(tmp_path, wb) if f["rule"] == "currency"] == ["Portfolio!F12"]


# ------------------------------------------------------------------------------------------------ nil is a pass
def _tie(label, sheet, more=(), off=0):
    rows = [["EUR k", "", "FY2026"]] + [[f"Line {i}", "", 10 + i] for i in range(2, 44)]
    return {sheet: rows + [["Total by line", "", "=SUM(C2:C43)"], ["Total by region", "", 1365 + off], [label, "", "=ROUND(C44-C45,2)"], *more]}


@pytest.mark.parametrize("label, sheet, more", [("Check", "Budget", ()), ("Difference", "Checks", ()), ("Check: by line less by region", "Checks", ()), ("Checks", "Reconciliation", ()),
                                                ("Check", "Checks", [["All checks", "", "=C46=0"]]), ("Check", "Checks", [["Status", "", '=IF(C46=0,"OK","ERROR")']])])
def test_a_check_that_shows_nil_has_passed(label, sheet, more, tmp_path):
    assert _told(tmp_path, _tie(label, sheet, more)) == []


@pytest.mark.parametrize("over", [{"Checks": [["Check", "Result"], ["Totals agree", "=Budget!C46"], ["All pass", "=B2=0"]]},
                                  {"Checks": [["Check", "Result"], ["Totals agree", "=Budget!C46"], ["Again", "=ROUND(Budget!C44-Budget!C45,2)"], ["Overall", "=AND(B2=0,B3=0)"]]}], ids=["linked", "twice"])
def test_a_tab_that_reads_a_nil_has_passed(over, tmp_path):
    assert _told(tmp_path, {**_tie("Check", "Budget"), **over}) == []


def test_a_check_that_shows_a_difference_is_still_a_fault(tmp_path):
    (f,) = _told(tmp_path, _tie("Check", "Checks", off=7), "fault")
    assert f["rule"] == "check_fails" and "7" in f["message"], f
