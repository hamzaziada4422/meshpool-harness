"""0.0.37: the workbook checker read the DCF's judgement flags (FALSE by design, explained on the Cover) as checks. It
said "Master flag Checks!B14 is True but the AND of 10 checks is False" on a workbook whose master =AND(B5:B12) and all
eight checks held, and reported the WACC-range flag as a check that "does not tie"."""
from pathlib import Path

from openpyxl import Workbook

from engines.forge import validate_xlsx as V
from engines.sheets import qa


def _wb():
    wb = Workbook()
    ws = wb.active
    ws.title = "Checks"
    ws["A4"] = "Check"
    for r in range(5, 13):
        ws[f"A{r}"], ws[f"B{r}"] = f"check {r}", True
    ws["A14"], ws["B14"] = "Master check", "=AND(B5:B12)"
    ws["A16"] = "Judgement flags (not in the master check: explain each FALSE one)"
    ws["A17"], ws["B17"] = "WACC is within the usual range", False
    ws["A18"], ws["B18"] = "Value per share is within range", True
    return wb, ws


def test_judgement_rows_are_the_rows_under_the_heading():
    _, ws = _wb()
    rows = qa.judgement_rows(ws)
    assert 17 in rows and 18 in rows and 14 not in rows and 5 not in rows


def test_master_cells_are_what_its_formula_reads():
    wb, _ = _wb()
    cells = V._master_cells(wb, ("Checks", "B14"))
    assert ("Checks", "B5") in cells and ("Checks", "B12") in cells
    assert ("Checks", "B17") not in cells and ("Checks", "B14") not in cells


def test_a_cover_master_that_mirrors_the_checks_one_reads_its_cells(tmp_path: Path):
    wb, _ = _wb()
    cov = wb.create_sheet("Cover")
    cov["B3"] = "=Checks!B14"
    cells = V._master_cells(wb, ("Cover", "B3"))
    assert ("Checks", "B5") in cells and ("Checks", "B12") in cells and ("Checks", "B17") not in cells


def test_a_cover_master_over_a_range_on_the_checks_sheet():
    wb, _ = _wb()
    cov = wb.create_sheet("Cover")
    cov["B2"] = "=AND(Checks!B5:B6)"
    assert V._master_cells(wb, ("Cover", "B2")) == {("Checks", "B5"), ("Checks", "B6")}


def test_a_typed_master_reads_no_cells():
    wb, _ = _wb()
    wb["Checks"]["B14"] = True
    assert V._master_cells(wb, ("Checks", "B14")) == set()


# ---- merged history on one unit: a misread unit header no longer leaves two years 1,000x the rest -------------------
import pytest
from engines.sheets import scanned as SN


def _fin(path, data, scale=1.0, words=""):
    years = sorted({y for row in data.values() for y in row})
    cells = {k: {y: SN.FCell(k, y, v, "agree", "scanned p.1", page=1, label=k) for y, v in row.items()}
             for k, row in data.items()}
    return SN.Financials(path=path, years=years, cells=cells, scale=scale, unit_words=words, currency="EGP")


def test_newest_report_read_as_thousands_but_printed_in_full():
    new = _fin("FY2025.pdf", {"revenue": {2024: 16_146_545_699, 2025: 20_915_072_432},
                              "total_assets": {2024: 14_000_000_000, 2025: 17_000_000_000},
                              "eps": {2024: 1.02, 2025: 1.31}}, scale=1e3, words="thousands")
    old = _fin("FY2023.pdf", {"revenue": {2022: 7_671_100_000, 2023: 12_125_997_000},
                              "total_assets": {2022: 9_000_000_000, 2023: 11_500_000_000},
                              "eps": {2022: 0.42, 2023: 0.63}}, scale=1.0)
    m = SN.merge_financials(new, [old])
    assert m.scale == 1.0 and m.unit_words == ""
    assert m.value("revenue", 2023) == 12_125_997_000 and m.value("revenue", 2024) == 16_146_545_699
    assert m.value("eps", 2022) == 0.42                       # a per-share amount is never put on the amounts' unit
    assert any("read as smaller units" in n for n in m.notes)


def test_older_report_unit_misread():
    new = _fin("FY2025.pdf", {"revenue": {2024: 16_146_545, 2025: 20_915_072}}, scale=1.0)
    old = _fin("FY2023.pdf", {"revenue": {2023: 12_125.997}}, scale=1.0)       # printed in thousands, read as units
    m = SN.merge_financials(new, [old])
    assert m.value("revenue", 2023) == pytest.approx(12_125_997)


def test_real_growth_is_left_alone():
    new = _fin("a.pdf", {"revenue": {2024: 16_146.5}}, scale=1e6, words="millions")
    old = _fin("b.pdf", {"revenue": {2023: 4_000_000.0}}, scale=1e3, words="thousands")       # 4x growth, not a slip
    m = SN.merge_financials(new, [old])
    assert m.scale == 1e6 and m.value("revenue", 2023) == pytest.approx(4_000.0)


# ---- P14: the market price a chart is measured against is not a figure the chart must plot ----------------------------
def test_market_price_beside_a_valuation_chart_is_not_unplotted():
    from engines.forge.validate_pptx import know, unplotted
    files = know({}, [{"id": "F1", "text": "Market price EGP 21.20"}, {"id": "F2", "text": "DCF EGP 41.13, peers EGP 37.85, deals EGP 40.57"}])["pptx"]["agreement"]
    charts = [{"series": [{"values": [41.13, 37.85, 40.57]}], "categories": ["DCF", "Peers", "Deals"], "formats": ['"EGP "0.00']}]
    texts = ["Every method and every sensitivity point sits above the EGP 21.20 market price", "21.20 EGP",
             "Revenue reached EGP 55.10 a share"]
    got = unplotted(charts, texts, files)
    assert "21.20" not in " ".join(got) and any("55.1" in r for r in got)
