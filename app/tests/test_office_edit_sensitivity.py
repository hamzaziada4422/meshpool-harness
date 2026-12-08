"""edit_office_file add_sensitivity (audit M51): a WACC x growth grid built from a DCF already in the workbook."""
import os
import shutil
from pathlib import Path

import pytest
from openpyxl import load_workbook

from meshpool_harness.agent import office_mcp_server as OM

SAMPLE = Path(__file__).resolve().parents[2] / "audit_samples" / "dcf" / "three_statement_model.xlsx"


def test_the_grid_is_live_and_centred_on_the_dcf_value(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "m.xlsx"
    shutil.copy(SAMPLE, p)
    msg, failed = OM.edit_office_file(str(p), [{"op": "add_sensitivity", "name": "Sensitivity grid"}])
    assert failed is False and "Sensitivity grid" in msg
    ws = load_workbook(p)["Sensitivity grid"]
    assert ws["D9"].value.startswith("=IF($A9<=D$6") and "SUMPRODUCT(" in ws["D9"].value
    assert all(str(ws.cell(row=r, column=c).value).startswith("=") for r in range(7, 12) for c in range(2, 7))
    assert "#REF" not in "".join(str(c.value) for row in ws.iter_rows() for c in row)


@pytest.mark.skipif(not (shutil.which("soffice") or os.environ.get("MH_SOFFICE")), reason="needs LibreOffice")
def test_the_centre_equals_dcf_per_share_after_recalculation(tmp_path, monkeypatch):
    from engines.sheets import qa
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "m.xlsx"
    shutil.copy(SAMPLE, p)
    OM.edit_office_file(str(p), [{"op": "add_sensitivity", "name": "Sensitivity grid"}])
    vals = qa.recalc_values(str(p))
    wb = vals if hasattr(vals, "sheetnames") else None
    if wb is None:
        pytest.skip("recalculation unavailable")
    centre = wb["Sensitivity grid"]["D9"].value
    assert centre == pytest.approx(wb["DCF"]["B54"].value, rel=1e-9)


def test_a_workbook_without_a_dcf_is_told_what_is_missing(tmp_path, monkeypatch):
    from openpyxl import Workbook
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "x.xlsx"
    wb = Workbook()
    wb.active["A1"] = 1
    wb.save(p)
    msg, failed = OM.edit_office_file(str(p), [{"op": "add_sensitivity"}])
    assert failed is True and "dcf_wacc" in msg
