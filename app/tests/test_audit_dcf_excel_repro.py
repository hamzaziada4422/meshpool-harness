"""Repros for AUDIT_RESULTS_DCF_EXCEL.md. These fail on the tree that was audited.

They do not need a model key or LibreOffice. Each one is the behaviour a user was
promised, measured against what the code does today.
"""
import os
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
ROOT = APP.parent
sys.path.insert(0, str(APP))

ADSK = ROOT / "testkit/dcf_runs/r5/adsk/Autodesk_DCF_Valuation.xlsx"
HARBOR = ROOT / "audit_samples/dcf/Harbor_Tools_DCF.xlsx"


def test_a_company_with_no_country_is_not_looked_up_on_the_egyptian_exchange():
    """'Build a DCF for Microsoft' with no country must not search the Egyptian exchange."""
    from engines.valuation import filings as FL

    queries = []

    def search(q, n=8):
        queries.append(q)
        return []

    FL.locate("Microsoft", ticker="MSFT", country="", search=search,
              fetch=lambda url: {"url": url, "text": "", "links": []})
    egypt = [q for q in queries if "egx.com.eg" in q or "mubasher" in q]
    assert egypt == [], f"searched Egypt for Microsoft: {egypt}"


def test_us_public_company_dcf_either_builds_or_asks_the_user_a_short_question(tmp_path, monkeypatch):
    """One request for a US DCF should return a workbook, or one short question for the user.

    Today it returns a multi-thousand-character note telling the model not to build the file.
    """
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MH_NO_INTERNET", "1")
    monkeypatch.setenv("MH_DCF_MD_CONSULT", "0")
    monkeypatch.setenv("MH_DCF_MD_REVIEW", "0")
    monkeypatch.setenv("MH_VALUATION_LIVE", "0")
    from meshpool_harness.agent import office_mcp_server as OM

    text, failed = OM._dcf_from_scanned_now(
        company="Microsoft Corporation", ticker="MSFT", country="United States",
        industry="Software (System & Application)")
    built = list(tmp_path.glob("*.xlsx"))
    if built:
        assert failed is False
        return
    # No file (offline): the model is told to research the statements and call the tool again, never to ask the user
    # (0.0.33: "this should be agnostic", the Edita run stopped on a question), and never to build it by hand.
    assert failed and "research" in text and "dcf_from_scanned again" in text and "Do not build" in text, (
        f"no workbook (failed={failed}); the reply is {len(text)} characters of instructions to the "
        f"model, starting: {text[:240]!r}")


def test_three_statement_actual_year_shows_the_income_statement(tmp_path):
    """Column B is labelled as the last actual year. Costs and profit for that year must be filled in."""
    import test_sheets_statements as TS
    from openpyxl import load_workbook

    p = tmp_path / "model.xlsx"
    TS.build_model(p)
    ws = load_workbook(p)["Model"]
    header = next(r for r in range(1, 15) if ws.cell(row=r, column=1).value == "Line item")
    assert "A" in str(ws.cell(row=header, column=2).value)
    blank = []
    for r in range(header + 1, ws.max_row + 1):
        lab = ws.cell(row=r, column=1).value
        if not isinstance(lab, str):
            continue
        if lab in ("Cost of revenue ($m, negative)", "Gross profit ($m)", "EBITDA ($m)",
                   "EBIT ($m)", "Net income ($m)"):
            if ws.cell(row=r, column=2).value in (None, ""):
                blank.append(lab)
    assert blank == [], f"last-actual column is blank for {blank}"


def test_three_statement_equity_bridge_includes_other_non_current_liabilities(tmp_path):
    """Other non-current liabilities sit on the balance sheet, so the equity bridge has to name them."""
    import test_sheets_statements as TS
    from openpyxl import load_workbook

    p = tmp_path / "model.xlsx"
    TS.build_model(p)
    ws = load_workbook(p)["DCF"]
    formulas = []
    for r in range(1, ws.max_row + 1):
        lab = str(ws.cell(row=r, column=1).value or "")
        if lab.startswith("Less:") or lab.startswith("Plus:") or "Equity value" in lab:
            formulas.append(f"{lab} {ws.cell(row=r, column=2).value}")
    text = "\n".join(formulas)
    assert "other_ncl" in text or "Other non-current" in text, text


def test_deleting_a_row_a_formula_uses_is_reported(tmp_path, monkeypatch):
    """Deleting a row that a formula points at must say the formula broke. It must not just say the row was deleted."""
    from openpyxl import Workbook, load_workbook
    from meshpool_harness.agent import office_mcp_server as OM

    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    src = tmp_path / "budget.xlsx"
    wb = Workbook()
    ws = wb.active
    ws.title = "Budget"
    ws["A1"], ws["B1"] = "Item", "Amount"
    ws["A2"], ws["B2"] = "Revenue", 100
    ws["A3"], ws["B3"] = "Cost", 40
    ws["A4"], ws["B4"] = "Profit", "=B2-B3"
    wb.save(src)
    msg, failed = OM.edit_office_file(str(src), [{"op": "delete_rows", "sheet": "Budget", "row": 3, "count": 1}])
    assert failed is False
    profit = load_workbook(src)["Budget"]["B3"].value
    broken = isinstance(profit, str) and ("#REF" in profit or profit == "=B2-B3")
    assert broken, profit
    assert any(w in msg.lower() for w in ("#ref", "#value", "circular", "broken formula", "formula broke")), msg


def test_a_dcf_whose_terminal_values_differ_by_more_than_half_does_not_pass_the_rubric():
    """The shipped Autodesk model and the audit's Harbor model both fail the sanity item and still pass overall."""
    from engines.valuation.dcf_md import grade

    for path in (ADSK, HARBOR):
        res = grade(str(path))
        sanity = next(i for i in res["items"] if i["id"] == "M19")
        assert sanity["status"] == "fail", path.name
        assert res["passed"] is False, f"{path.name} scored {res['score']} and passed with {sanity['detail'][:160]}"
