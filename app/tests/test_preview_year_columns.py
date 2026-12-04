"""The workbook preview tells years from amounts by their column or row, not by the value (Q2-011), and SUM skips text
cells given by reference (Q2-008)."""
import pytest

openpyxl = pytest.importorskip("openpyxl")
from meshpool_harness.ui import previews as P  # noqa: E402


def _rows(tmp_path, data):
    wb = openpyxl.Workbook()
    ws = wb.active
    for r in data:
        ws.append(r)
    p = tmp_path / "m.xlsx"
    wb.save(p)
    return P._xlsx_sheets(p)[0]["rows"]


def test_amounts_in_a_column_share_one_format(tmp_path):
    rows = _rows(tmp_path, [["Item", "Revenue"], ["A", 1500], ["B", 1950], ["C", 2000], ["D", 2150]])
    assert [r[1] for r in rows[1:]] == ["1,500", "1,950", "2,000", "2,150"]


def test_a_column_with_a_year_header_stays_plain(tmp_path):
    rows = _rows(tmp_path, [["Year", "Revenue"], [2023, 1500], [2024, 1950]])
    assert [r[0] for r in rows[1:]] == ["2023", "2024"] and rows[2][1] == "1,950"


def test_a_row_of_years_stays_plain(tmp_path):
    rows = _rows(tmp_path, [["", 2022, 2023, 2024], ["Sales", 1500, 1950, 2000]])
    assert rows[0][1:] == ["2022", "2023", "2024"] and rows[1][1:] == ["1,500", "1,950", "2,000"]


def test_sum_of_refs_skips_text(tmp_path):
    from meshpool_harness import xl_eval as X
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "S"
    ws["A1"], ws["A3"], ws["B1"], ws["B2"] = 10, "n/a", "=SUM(A1,A3)", '=SUM(A1,"x")'
    p = tmp_path / "t.xlsx"
    wb.save(p)
    out = X.compute(p, {("S", "B1"): "", ("S", "B2"): ""})
    assert out[("S", "B1")] == 10.0 and out[("S", "B2")] == "#VALUE!"
