"""Faults the logic check found in workbooks of the valuation engine itself: a line linked to another line, and pounds shown as dollars."""
import json
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

from engines.sheets import scanned as SN

SPEC = Path(__file__).parent / "fixtures" / "dcf_spec_example.json"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    for k in ("LIVE", "ANALYST", "AUTOPILOT", "REVIEW", "GUIDANCE", "TARGETS"):
        monkeypatch.setenv(f"MH_VALUATION_{k}", "0")
    monkeypatch.setenv("MH_NO_INTERNET", "1")


def _fin(tmp_path):
    fin, _ = SN.financials_from_spec(json.loads(SPEC.read_text()), tmp_path / "s.json")
    return fin


def _shown(wb, cell):
    """The figure a chain of plain links ends in."""
    v = cell.value
    while isinstance(v, str) and v.startswith("="):
        sheet, _, at = v[1:].rpartition("!")
        cell = wb[sheet.strip("'")][at]
        v = cell.value
    return v


def _tabs(fin):
    wb = Workbook()
    spread = SN.write_spread(wb.active, fin, 3)
    wb.active.title = spread["sheet"]
    ws = wb.create_sheet("Historicals")
    SN.write_historicals(ws, fin, 3, spread)
    return wb, {ws.cell(r, 1).value: r for r in range(4, ws.max_row + 1)}


def test_each_line_of_researched_statements_links_to_its_own_row(tmp_path):
    """No page and no printed label: the total equity of a bank linked to its minorities, and its book value less minorities was nothing."""
    fin = _fin(tmp_path)
    for cells in fin.cells.values():
        for c in cells.values():
            c.page, c.label = 0, ""
    wb, rows = _tabs(fin)
    ws, y = wb["Historicals"], len(fin.years) + 1
    for key, label, _ in SN.LINES:
        want = fin.value(key, fin.years[-1]) if key in fin.cells else None
        if want is not None:
            assert _shown(wb, ws.cell(rows[label], y)) == pytest.approx(want), label


def test_two_lines_printed_with_the_same_words_keep_their_own_figures(tmp_path):
    """'Borrowings' stands under non-current and under current liabilities of one page."""
    from meshpool_harness import scanread as SR
    fin = _fin(tmp_path)
    last = fin.years[-1]
    long, short = fin.cell("long_debt", last), fin.cell("short_debt", last)
    page = SR.PageData(index=0, kind="bs", title="Balance sheet", columns=[f"FY{last}"], rows=[
        SR.RowData(label="Borrowings", cells=[SR.Cell(reads={"local": str(int(c.value))}, status="agree", pick=str(int(c.value)))]) for c in (long, short)])
    fin.pages = [page]
    for c in (long, short):
        c.page, c.label = 1, "Borrowings"
    wb, rows = _tabs(fin)
    ws, y = wb["Historicals"], len(fin.years) + 1
    assert _shown(wb, ws.cell(rows["Long-term borrowings"], y)) == long.value
    assert _shown(wb, ws.cell(rows["Short-term borrowings"], y)) == short.value


@pytest.mark.parametrize("industry", ["Food Processing", "Diversified financial services (investment banking + non-bank lending)"])
def test_a_model_in_pounds_shows_no_dollar_sign(tmp_path, industry):
    fin = _fin(tmp_path)
    fin.currency = "EGP"
    out = tmp_path / "kiyan.xlsx"
    SN.build_dcf(fin, out, company="Kiyan", market={"country": "Egypt", "industry": industry, "price": 20.8, "price_date": "2026-12-01"})
    bad = [f"{ws.title}!{c.coordinate}" for ws in load_workbook(out) for row in ws.iter_rows() for c in row
           if c.value is not None and ("$" in str(c.number_format) or isinstance(c.value, str) and "($" in c.value and not c.value.startswith("="))]
    assert bad == []
