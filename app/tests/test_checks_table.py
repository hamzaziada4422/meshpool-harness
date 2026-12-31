"""A table of checks: what was found, what it should be, the difference and the result. The file says itself whether a check holds; the two figures it
sets against each other are figures like any other (31 Dec 2026: "this check shows a difference of 1,100" was told of the Found side of a check whose own
difference is 0, in 12 of 24 right workbooks)."""
import openpyxl
import pytest

from engines.forge.common import find_soffice
from engines.sheets import audit

pytestmark = pytest.mark.skipif(not find_soffice(), reason="needs LibreOffice")

SIDES = [("Bank agrees with the ledger", "=Bank!B2+Bank!B3+Bank!B4", "=Ledger!B2+Ledger!B3"), ("Movement in the ledger is what was posted", "=Ledger!B4-Ledger!B2", "=Ledger!B3"),
         ("Bank less items on the way", "=Bank!B5-Bank!B3", "=Bank!B2+Bank!B4"), ("Ledger after posting", "=Ledger!B4", "=SUM(Ledger!B2:B3)"), ("Both movements", "=Ledger!B4-Ledger!B2", "=Bank!B5-Bank!B2-Bank!B3-Bank!B4+Ledger!B3")]
RESULTS = {"text": '=IF(D{r}=0,"ok","look")', "check": '=IF(ABS(D{r})<0.01,"ok","check")', "true": "=ABS(D{r})<0.01", "one": "=IF(ABS(D{r})<0.01,1,0)", "zero": "=IF(D{r}=0,0,1)", "none": None}


def book(result="text", posted=1100, difference=True, count=None, sides=SIDES):
    wb = openpyxl.Workbook()
    w = wb.active
    w.title = "Bank"
    for r in (["Item", "31 Dec 2026"], ["Balance at the bank", 83000], ["Money on its way in", 9400], ["Cheques not cashed", -1300], ["Bank, adjusted", "=SUM(B2:B4)"]):
        w.append(r)
    w = wb.create_sheet("Ledger")
    for r in (["Item", "31 Dec 2026"], ["Balance in the ledger", 90000], ["Entries to post", posted], ["Ledger after posting", "=SUM(B2:B3)"]):
        w.append(r)
    c = wb.create_sheet("Checks")
    c.append(["Check", "Found", "Should be", *(["Difference"] if difference else []), *(["Result"] if RESULTS[result] else [])])
    for r, (name, one, other) in enumerate(sides, 2):
        says = (RESULTS[result] or "").replace("{r}", str(r))
        c.append([name, one, other, *([f"=ROUND(B{r}-C{r},2)"] if difference else []), *([says if difference else says.replace(f"D{r}", f"ROUND(B{r}-C{r},2)")] if says else [])])
    if count:
        c.append(["All checks", None, None, None, count])
    return wb


def told(tmp_path, wb):
    p = tmp_path / "b.xlsx"
    wb.save(p)
    gate, whole = audit.points(str(p))[0], audit.report(str(p))["findings"]
    assert {f["where"] for f in gate} <= {f["where"] for f in whole}
    return [(f["where"], f["said"]) for f in whole if f["rule"] in ("check_fails", "limit_missed", "check_fixed", "x12")]


@pytest.mark.parametrize("difference", [True, False])
@pytest.mark.parametrize("result", ["text", "check", "true", "one", "zero"])
def test_a_table_of_checks_that_hold_raises_nothing(result, difference, tmp_path):
    assert told(tmp_path, book(result, difference=difference)) == []


@pytest.mark.parametrize("count", ['=COUNTIF(E2:E6,"look")', '=COUNTIF(E2:E6,"ok")', '=IF(COUNTIF(E2:E6,"ok")=5,"ok","look")'])
def test_a_count_of_the_checks_is_no_check_that_fails(count, tmp_path):
    assert told(tmp_path, book(count=count)) == []


def test_differences_without_a_result_and_a_sum_of_flags(tmp_path):
    assert told(tmp_path, book("none")) == []
    assert told(tmp_path, book("one", count="=SUM(E2:E6)")) == []
    assert told(tmp_path, book("zero", count="=SUM(E2:E6)")) == []


@pytest.mark.parametrize("result", ["text", "check", "true", "one", "zero", "none"])
def test_a_check_that_really_fails_is_told_at_its_own_cell(result, tmp_path):
    got = told(tmp_path, book(result, posted=700))
    assert [w for w, _ in got] == ["Checks!D2"], got                      # 91,100 against 90,700; the other checks hold
    assert "400" in got[0][1]


@pytest.mark.parametrize("result", ["check", "true", "one"])
def test_a_check_without_a_difference_that_fails_is_told_at_its_result(result, tmp_path):
    assert [w for w, _ in told(tmp_path, book(result, posted=700, difference=False))] == ["Checks!D2"]


def test_a_difference_in_one_year_is_told_although_the_year_before_ties(tmp_path):
    wb = openpyxl.Workbook()
    w = wb.active
    w.title = "Balance"
    for r in (["", 2025, 2026, 2027], ["Assets", 100, 120, 150], ["Debt", 60, 70, 80], ["Equity", 40, 50, 65], ["Debt and equity", "=B3+B4", "=C3+C4", "=D3+D4"], ["Check", "=B2-B5", "=C2-C5", "=D2-D5"]):
        w.append(r)
    assert [w for w, _ in told(tmp_path, wb)] == ["Balance!D6"]


def test_the_table_that_the_app_writes_itself(tmp_path):
    """The rows of checks() in excel-model/sheet.py."""
    wb = book()
    del wb["Checks"]
    c = wb.create_sheet("Checks")
    c.append(["Check", "Found", "Should be", "Difference", "Result"])
    rows = [*SIDES, ("Nothing is left over", "=Bank!B5-Ledger!B4", 0)]
    c.append(["All checks", None, None, None, f'=IF(COUNTIF(E3:E{len(rows) + 2},"ok")=ROWS(E3:E{len(rows) + 2}),"ok","check")'])
    for r, (name, one, other) in enumerate(rows, 3):
        c.append([name, one, other, f"=B{r}-C{r}", f'=IF(ISNUMBER(D{r}),IF(ABS(D{r})<0.01,"ok","check"),"check")'])
    assert told(tmp_path, wb) == []
