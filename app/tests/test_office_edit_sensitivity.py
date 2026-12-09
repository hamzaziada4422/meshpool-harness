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


def _plain_dcf(path):
    """A DCF written by hand: no defined names, labels in column A, values in column B and the years across."""
    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "Valuation"
    ws.append(["Item", "Base", "Y1", "Y2", "Y3", "Y4"])
    ws.append(["Free cash flow ($m)", None, 100, 110, 120, 130])
    ws.append(["Discount period (years)", None, 1, 2, 3, 4])
    ws.append(["WACC", 0.09])
    ws.append(["Terminal growth", 0.02])
    ws.append(["Enterprise value ($m)", "=SUMPRODUCT(C2:F2/(1+B4)^C3:F3)+F2*(1+B5)/(B4-B5)/(1+B4)^F3"])
    ws.append(["Net debt ($m)", 200])
    ws.append(["Equity value ($m)", "=B6-B7"])
    ws.append(["Diluted shares (m)", 50])
    ws.append(["Value per share ($)", "=B8/B9"])
    wb.save(path)


def test_the_grid_finds_a_plain_dcf_by_its_labels(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "plain.xlsx"
    _plain_dcf(p)
    msg, failed = OM.edit_office_file(str(p), [{"op": "add_sensitivity", "name": "Grid"}])
    assert failed is False, msg
    g = load_workbook(p)["Grid"]
    assert "'Valuation'!$B$4" in g["A9"].value and "'Valuation'!$B$5" in g["D6"].value
    assert "'Valuation'!$B$9" in g["D9"].value and "SUMPRODUCT(" in g["D9"].value
    if not (shutil.which("soffice") or os.environ.get("MH_SOFFICE")):
        return
    from engines.sheets import qa
    wb = qa.recalc_values(str(p))
    assert wb["Grid"]["D9"].value == pytest.approx(wb["Valuation"]["B10"].value, rel=1e-9)
    assert wb["Grid"]["B13"].value == 0
    assert wb["Grid"]["D7"].value > wb["Grid"]["D11"].value            # a lower WACC is worth more


def test_make_spreadsheet_adds_the_grid_without_the_engine(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    p = tmp_path / "model.xlsx"
    _plain_dcf(p)
    monkeypatch.setattr(OM, "_engine", lambda *a, **k: pytest.fail("the sheets engine must not run"))
    msg, failed = OM.make_spreadsheet("add a sensitivity table on WACC and terminal growth", files=[str(p)])
    assert failed is False and "Sensitivity" in load_workbook(p).sheetnames
