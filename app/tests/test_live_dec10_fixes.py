"""Regressions from the live staging runs of 10 Dec: each failure fixed where it first showed up."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import openpyxl
from openpyxl.styles import Font

APP = Path(__file__).resolve().parents[1]


def _audit(path) -> str:
    import subprocess, sys
    tool = APP / "engines/office_kits/excel/tools/modelaudit.py"
    r = subprocess.run([sys.executable, str(tool), str(path), "--no-recalc"], capture_output=True, text=True,
                       cwd=str(tool.parent), timeout=120)
    return r.stdout + r.stderr


def test_audit_passes_the_builders_green_links_and_unit_scales(tmp_path):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Inputs"
    ws["B5"] = 10
    s = wb.create_sheet("Summary")
    s["B2"] = "=Inputs!B5"
    s["B2"].font = Font(color="007A33")             # the builder's link green (engines/sheets/builder.py LINK_FONT)
    s["B3"] = "=Inputs!B5*1000000/1000000+(Inputs!B5-Inputs!B5)/365.25"
    s["B4"] = "=Inputs!B5"
    s["B4"].font = Font(color="0000FF")             # blue is still wrong for a link
    p = tmp_path / "b.xlsx"
    wb.save(p)
    out = _audit(p)
    assert "Summary!B2" not in out and "typed inside" not in out
    assert "Summary!B4" in out


def test_digest_counts_review_rows_apart_from_failures():
    from engines.sheets import review_digest as RD
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Checks"
    ws["E3"], ws["F3"] = "All checks (arithmetic)", "OK"
    ws["A4"], ws["B4"], ws["C4"] = "Balance sheet balances", 0, "OK"
    ws["A5"], ws["B5"], ws["C5"] = "Value against the consensus target", -0.6, "REVIEW"
    out = RD.checks_section(wb, wb)
    head = out[0]
    assert "0 failing" in head and "1 to review" in head and "not OK" not in head


def test_a_rebuild_naming_its_own_workbook_is_not_read_as_statements(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text(json.dumps({"tool": "dcf_from_scanned"}))
    monkeypatch.setattr(S, "_resolve", lambda p: Path(p) if Path(p).is_absolute() else tmp_path / p)
    assert S._own_dcf_book(str(book), None)
    assert S._own_dcf_book("Apple_DCF.xlsx", "Apple_DCF.xlsx")
    other = tmp_path / "statements.xlsx"
    openpyxl.Workbook().save(other)
    assert not S._own_dcf_book(str(other), "Apple_DCF.xlsx")
    msg, err = S._dcf_from_scanned_now(path=str(book), filename="Apple_DCF.xlsx")
    assert err and "not the company's statements" in msg


def test_mixed_currency_sizing_gets_one_currency():
    from engines.forge.brief import one_currency_sizing as f
    r = "TAM = US$58.4bn (sourced); SAM = €20.4bn, 35% of TAM; SOM = €204m, 1% of SAM"
    out = f(r)
    assert "the sourced TAM's (USD)" in out and out.startswith(r)
    assert f(out) == out                                    # said once
    same = "TAM $5bn, SAM $2bn, SOM $0.1bn"
    assert f(same) == same
    assert f("Revenue US$5bn and €3bn") == "Revenue US$5bn and €3bn"   # not a sizing


def test_company_dcf_route_comes_before_the_inputs_json_kit():
    from engines.office_kits.route import office_find
    text = office_find("Value Apple with a DCF in Excel")[0]
    first = next(l for l in text.splitlines() if l.startswith("## "))
    assert "[dcf-company]" in first and "dcf_from_scanned" in text


def test_a_spilled_output_is_found_by_name_or_mistyped_path(tmp_path):
    from meshpool_harness.core.tools import Workspace
    (tmp_path / "proj").mkdir()
    w = Workspace(str(tmp_path / "proj"), str(tmp_path / "run"))
    w.max_tool_chars = 500
    note = w._cap("x" * 5000, "mcp")
    assert "read_file path=out_001_mcp.txt" in note
    assert "lines 1-1 of 1" in w.read_file("out_001_mcp.txt")
    assert "lines 1-1 of 1" in w.read_file("/tmp/not/the/real/folder/out_001_mcp.txt")


def test_a_built_dcf_has_no_formula_left_blank_after_fill(tmp_path, monkeypatch):
    """Checks!G3 returned "" with nothing to review; "" reads back as an uncalculated formula and the app told the
    user LibreOffice could not calculate the workbook (live run, 10 Dec)."""
    import pytest
    from meshpool_harness import office_runtime, xl_values
    if not office_runtime.find_soffice():
        pytest.skip("LibreOffice is not installed")
    import test_market_check as TM
    from engines.sheets import scanned as SN
    res = SN.build_dcf(TM._orwe_full(), tmp_path / "dcf.xlsx", market=dict(TM.MKT))
    xl_values.fill(res["path"])
    assert not xl_values.missing_after_fill(res["path"]), xl_values._uncached(res["path"])


def test_a_fresh_dcf_build_is_not_sent_back_by_the_office_gate(tmp_path):
    """The valuation engine's own gate and MD rubric ran on it; the office gate sending it back made the agent
    rebuild the Apple DCF seven times in one turn."""
    import time as _t
    from meshpool_harness import office_finish as OF
    since = _t.time() - 5
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    assert not OF._dcf_built(tmp_path, "Apple_DCF.xlsx", since)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text("{}")
    assert OF._dcf_built(tmp_path, "Apple_DCF.xlsx", since)
    assert not OF._dcf_built(tmp_path, "Apple_DCF.xlsx", _t.time() + 60)      # built in an earlier turn


def test_a_workbook_never_reaches_pdfium_as_a_report(tmp_path, monkeypatch):
    """Live Apple run: read_financials on Apple_DCF.xlsx crashed in PDFium ("Data format error")."""
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    book = tmp_path / "Apple_DCF.xlsx"
    openpyxl.Workbook().save(book)
    (tmp_path / "Apple_DCF.xlsx.provenance.json").write_text("{}")
    other = tmp_path / "sales.xlsx"
    openpyxl.Workbook().save(other)
    assert S._not_a_report(book).startswith("Apple_DCF.xlsx is the DCF workbook")
    assert "spreadsheet" in S._not_a_report(other)
    (tmp_path / "r.pdf").write_bytes(b"%PDF-1.4\n")
    assert S._not_a_report(tmp_path / "r.pdf") == ""
    (tmp_path / "notes.docx").write_bytes(b"PK\x03\x04")
    assert "not a PDF" in S._not_a_report(tmp_path / "notes.docx")
    out, err = S._read_financials_now(str(other))
    assert err and "spreadsheet" in out and "Pdfium" not in out
