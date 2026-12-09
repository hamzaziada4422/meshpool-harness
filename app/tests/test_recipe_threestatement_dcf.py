"""The three-statement recipe with a DCF on top (finance libraries wired into the product): statements from filings,
market inputs from dated sources, the model supplies only terminal growth and the exit multiple. No Python from a model."""
import shutil
from pathlib import Path
from unittest import mock

import pytest
from openpyxl import load_workbook

import test_sheets_statements as TS
from engines.sheets import market as MK
from engines.sheets import pipeline as PL
from engines.sheets import recipe_threestatement as R
from engines.sheets import sec_financials as SF
from engines.sheets import spreading as S

lo = pytest.mark.skipif(not (shutil.which("soffice") or shutil.which("libreoffice")), reason="LibreOffice needed")
FIX = Path(__file__).parent / "fixtures" / "market"
PICKS = {"industry": "Aerospace/Defense",
         "terminal_growth": {"value": 0.025, "source": "assumption", "rationale": "Below the risk-free rate"},
         "exit_multiple": {"value": 14.0, "source": "assumption", "rationale": "Large-cap hardware peers"}}


def _market():
    rf = MK.treasury_yield(text=(FIX / "treasury_2026_tail.xml").read_text(), year=2026)
    erp = MK.damodaran_erp(text=(FIX / "damodaran_home_snippet.html").read_text())
    beta = MK.damodaran_beta("Aerospace/Defense", text=(FIX / "damodaran_betas_snippet.html").read_text())
    return rf, erp, beta


def _build(tmp_path, picks=PICKS):
    rf, erp, beta = _market()
    sp = S.spread(S.load_companyfacts(TS.AAPL), 3)
    with mock.patch.object(SF, "sec_spread", return_value=(sp, "")), \
            mock.patch.object(MK, "treasury_yield", return_value=rf), mock.patch.object(MK, "damodaran_erp", return_value=erp), \
            mock.patch.object(MK, "damodaran_beta", return_value=beta):
        return R.build("Apple", "AAPL", str(tmp_path / "apple.xlsx"), dcf=picks)


def test_which_requests_ask_for_a_valuation():
    assert R.wants_dcf("Build a three-statement model and DCF for ACME including share buybacks")
    assert not R.wants_dcf("Build a three-statement model for a US industrial company")


@lo
def test_the_dcf_reads_the_statements_and_the_checks_pass(tmp_path):
    res = _build(tmp_path)
    assert res["checks_ok"] is True and not res.get("question")
    wb = load_workbook(res["path"])
    assert "DCF" in wb.sheetnames and "Alerts" in wb.sheetnames and "Base case" in wb.sheetnames
    names = set(wb.defined_names)
    for n in ("risk_free", "beta_unlevered", "equity_risk_premium", "cost_of_debt", "debt_weight", "terminal_growth",
              "exit_multiple", "diluted_shares", "dcf_per_share", "dcf_wacc"):
        assert n in names, n
    inputs = "\n".join(str(c.value) for row in wb["Inputs"].iter_rows() for c in row if c.value is not None)
    assert "Damodaran" in inputs and "Treasury" in inputs and "user provided" not in inputs.lower()


def test_an_out_of_range_driver_is_one_question(tmp_path):
    bad = dict(PICKS, terminal_growth={"value": 0.09, "source": "assumption", "rationale": "x"})
    res = _build(tmp_path, bad)
    assert "question" in res and "terminal growth" in res["question"]


def test_the_pipeline_takes_three_statement_requests_before_the_agent():
    for t in ("build a 3-statement model", "Build a three-statement model and DCF for ACME including share buybacks",
              "Build a three-statement model for a US industrial company"):
        assert PL.applies(t) == "three_statement", t
    assert PL.applies("LBO model with a three-statement build for Acme") == "lbo"
    assert PL.applies("capital allocation model for Acme") == "capital_allocation"
    assert PL.applies("build a DCF of Autodesk") is None


class _Client:
    def __init__(self, reply):
        self.reply, self.calls = reply, []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": self.reply}}]}


def test_the_model_only_names_the_company_and_two_drivers(tmp_path):
    import json
    reply = json.dumps({"company": "Apple", "ticker": "AAPL", "industry": "Aerospace/Defense", **{
        k: PICKS[k] for k in ("terminal_growth", "exit_multiple")}})
    seen = {}

    def fake(company, ticker, out, years=5, cache_dir=None, dcf=None):
        seen.update(company=company, ticker=ticker, dcf=dcf)
        Path(out).write_bytes(b"x")
        return {"path": out, "notes": ["n"], "checks_ok": True}
    ws = mock.Mock(root=str(tmp_path))
    with mock.patch.object(R, "build", fake):
        res = PL.build("Build a three-statement model and DCF for a US hardware company", ws, _Client(reply), "m", "t")
    assert seen["ticker"] == "AAPL" and seen["dcf"]["industry"] == "Aerospace/Defense"
    assert res["path"].endswith(".xlsx")
    with mock.patch.object(R, "build", lambda *a, **k: {"question": "Which exchange is Acme on?"}):
        with pytest.raises(PL.Ask) as e:
            PL.build("a three-statement model for Acme", ws, _Client(json.dumps({"company": "Acme", "ticker": ""})), "m", "t")
    assert "Which exchange" in str(e.value)


def test_a_model_with_no_recipe_and_no_key_gets_one_plain_sentence(tmp_path, monkeypatch):
    from meshpool_harness import cli
    from meshpool_harness.agent import office_mcp_server as OM
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(cli, "_endpoint_ready", lambda: False)
    monkeypatch.setattr(OM, "_engine", lambda *a, **k: pytest.fail("no model: nothing may be started"))
    text, failed = OM.make_spreadsheet("Build a merger accretion dilution model for Acme buying Beta")
    assert failed is True and "yet" in text and "config" not in text.lower() and "/" not in text.replace("and/or", "")
    assert text.count(".") <= 3 and "—" not in text


def test_a_recipe_question_reaches_the_agent_as_a_question_not_a_failure():
    from meshpool_harness.agent import office_jobs as J
    J.JOBS["t-ask"] = {"done": True, "out": Path("/tmp/t-ask-out"), "delivered": [], "engine": "sheets", "files": [],
                       "result": {"ok": False, "steps": [{"ok": False, "reason": "needs an answer",
                                                          "answer": "Which exchange is Acme on?"}]}}
    try:
        text, failed = J.report("t-ask")
    finally:
        J.JOBS.pop("t-ask", None)
    assert failed is False and "Which exchange is Acme on?" in text and "ask_user" in text
