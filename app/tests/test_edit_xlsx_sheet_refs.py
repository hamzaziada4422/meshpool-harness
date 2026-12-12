"""edit_office_file takes a sheet named inside a cell ("Inputs!B28"), and a bad reference is an error line for the
model, never a crash (EGX real-model run: ValueError logged as an unrecovered incident)."""
import os
import sys

import openpyxl

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from meshpool_harness.agent import office_mcp_server as S  # noqa: E402


def _book(tmp_path):
    p = tmp_path / "m.xlsx"
    wb = openpyxl.Workbook()
    wb.active.title = "Cover"
    wb.create_sheet("Inputs")
    wb.create_sheet("P&L")
    wb.save(p)
    return p


def test_a_sheet_named_in_the_cell_is_used(tmp_path):
    p = _book(tmp_path)
    text, err = S.edit_office_file(str(p), [{"op": "set_cell", "cell": "Inputs!B28", "value": 0.12},
                                            {"op": "set_cell", "cell": "'P&L'!$C$3", "value": 5}], in_place=True)
    assert not err, text
    wb = openpyxl.load_workbook(p)
    assert wb["Inputs"]["B28"].value == 0.12 and wb["P&L"]["C3"].value == 5 and wb["Cover"]["B28"].value is None


def test_a_bad_reference_is_an_error_line_not_a_crash(tmp_path):
    p = _book(tmp_path)
    text, err = S.edit_office_file(str(p), [{"op": "set_cell", "cell": "Inputs!Revenue", "value": 1}], in_place=True)
    assert "not a cell or range" in text


def test_two_different_sheets_named_is_an_error(tmp_path):
    p = _book(tmp_path)
    text, err = S.edit_office_file(str(p), [{"op": "set_cell", "sheet": "Cover", "cell": "Inputs!B2", "value": 1}],
                                   in_place=True)
    assert "give one" in text
