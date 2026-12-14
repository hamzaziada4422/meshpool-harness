"""The valuation research engine end to end, offline: the Egyptian risk-free rate from the CBE auction page, sources that
fail are recorded and the next one is used, and the five tests of the DCF Engine Build Brief (section 9):
1 reconciliation (FCFF against excess return), 2 terminal value share, 3 spread discipline, 4 no invented inputs,
5 edge-case routing (bank, loss-making, distressed)."""
import copy
import datetime as dt
import math
import sys
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import engines.valuation as V  # noqa: E402
from engines.sheets import market_check as MC, scanned as SN  # noqa: E402
from engines.valuation import fetchers as F  # noqa: E402
from engines.valuation.records import Status  # noqa: E402

TODAY = dt.date(2026, 12, 5)
CBE_PAGE = (APP / "tests" / "fixtures" / "valuation" / "cbe_tbonds_fixed_2026-11-30.md").read_text(encoding="utf-8")
REG = V.load_registry()
TRUSTED = set(REG.sources) | {"statements", "derived", "user"}


def _report():
    import test_scanread as TS
    return TS._read_report()


def _egp():
    fin = copy.deepcopy(_report())
    fin.currency = "EGP"
    return fin


def _offline(extra=()):
    return list(extra) + F.default_fetchers(live=False)


# ---------------------------------------------------------------------------------------------- Egypt
def test_cbe_page_parses_the_accepted_yields_not_the_bids():
    res = F.parse_cbe_fixed(CBE_PAGE)
    assert res == [{"tenor": 1.5, "yield": 0.24429, "date": "2026-11-30"},
                   {"tenor": 3.0, "yield": 0.24739, "date": "2026-11-30"}]


def test_egyptian_risk_free_is_the_cbe_yield_less_the_default_spread():
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=_offline([F.CBELive(text=CBE_PAGE)]), today=TODAY)
    rf = a["risk_free"]
    assert rf.method == "local_bond_less_default_spread"
    assert rf.value == pytest.approx(0.24739 - 0.0637, abs=1e-9)
    srcs = {e.source.source_id for e in rf.evidence}
    assert {"cbe", "damodaran_ctryprem", "derived"} <= srcs
    cbe = next(e for e in rf.evidence if e.source.source_id == "cbe")
    assert cbe.source.url.startswith("https://www.cbe.org.eg/") and cbe.source.as_of == "2026-11-30"
    # today's EGP rate less default risk (18.4%) sits far above long-run inflation (5.4%): flagged for review;
    # and the longest fixed bond in the auction is 3 years
    assert [f.code for f in rf.flags] == ["rate_inflation_gap", "short_tenor"]
    assert "imf_weo" in srcs or any(e.source.source_id == "imf_weo" for e in rf.evidence)


def test_a_blocked_cbe_page_is_recorded_and_the_fallback_is_flagged():
    class Blocked(F.CBELive):
        def fetch(self, req):
            if req.input_key == "risk_free_local":
                raise F.Unavailable("https://www.cbe.org.eg refused the automated request")
            return []
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=_offline([Blocked()]), today=TODAY)
    assert ["risk_free_local", "cbe", "https://www.cbe.org.eg refused the automated request"] in a.unavailable
    rf = a["risk_free"]
    assert rf.method == "inflation_differential" and "rf_fallback" in [f.code for f in rf.flags]
    assert rf.status == Status.FLAGGED


def test_egyptian_model_end_to_end_is_sourced_and_sane(tmp_path):
    fin = _egp()
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    a = res["assumptions"]
    p = res["market"]["ctx"]["params"]
    assert a["route"]["path"] == "fcff"
    # test 1: the excess return route lands on the FCFF value
    assert a["checks"]["fcff_vs_excess_return"]["gap"] < 1e-9
    # test 3: spread discipline, growth within the economy
    gdp = next(c for c in res["market"]["critique"] if c["key"] == "g_vs_gdp")
    assert gdp["status"] == "OK"
    assert p.wacc - p.gt >= MC.MIN_SPREAD
    # the forecast fades to a steady state and capex ends at or above D&A
    g = a["assumptions"]["revenue_growth"]["value"]
    assert g[-1] == pytest.approx(a["assumptions"]["terminal_growth"]["value"], abs=1e-6)
    cx = a["assumptions"]["capex_pct_revenue"]["value"]
    assert cx[-1] >= a["assumptions"]["da_pct_revenue"]["value"]
    from openpyxl import load_workbook
    wb = load_workbook(res["path"])
    assert "Assumption research" in wb.sheetnames
    rows = [[c.value for c in r] for r in wb["Assumption research"].iter_rows(min_row=5)]
    assert any(r[0] == "risk free" for r in rows) and any(r[0] == "(cross-check)" for r in rows)


# ---------------------------------------------------------------------------------------------- test 1, reconciliation
@pytest.mark.parametrize("fade,dm,dcx", [(0, 0, 0), (1, -0.04, 0.01), (1, 0.03, -0.005)])
def test_reconciliation_fcff_equals_excess_return(fade, dm, dcx):
    p = MC.Params(rb=1000, g=0.18, m=0.22, da=0.04, capex=0.07, nwc=0.2, tax=0.225, gt=0.08, debt=300, cash=100,
                  shares=50, rf=0.18, bu=0.9, erp=0.045, kd=0.24, dw=0.2, n=6, fade=fade, gtf=0.08, dm=dm, dcx=dcx)
    for ic0 in (0.0, 750.0):
        assert MC.ev_excess_return(p, ic0) == pytest.approx(MC.ev_fcff_year_end(p), rel=1e-12)


def test_fade_matches_the_closed_form_the_sheet_uses():
    p = MC.Params(rb=1000, g=0.3, m=0.2, da=0.04, capex=0.06, nwc=0.1, tax=0.2, gt=0.1, debt=0, cash=0, shares=1,
                  rf=0.2, bu=1, erp=0.05, kd=0.2, dw=0.2, n=5, fade=1, gtf=0.1)
    from engines.valuation.derive import _fade
    path = _fade(0.3, 0.1, 5)
    rev = 1000.0
    for t, g in enumerate(path, 1):
        rev *= 1 + g
        assert MC._rev(p, 0.3, t) == pytest.approx(rev, rel=1e-5)
    assert path[0] == pytest.approx(0.3) and path[-1] == pytest.approx(0.1)


# ---------------------------------------------------------------------------------------------- test 2 and 3
def test_terminal_value_share_is_reported_and_judged():
    p = MC.Params(rb=1000, g=0.05, m=0.2, da=0.04, capex=0.05, nwc=0.1, tax=0.2, gt=0.07, debt=0, cash=0, shares=1,
                  rf=0.05, bu=0.8, erp=0.045, kd=0.06, dw=0.2, n=5)
    crit = {c["key"]: c for c in MC.critique(p, {"history": {}})}
    assert crit["tv_share"]["status"] == ("REVIEW" if MC.tv_share_of(p) > MC.TV_MAX else "OK")
    assert crit["g_vs_wacc"]["status"] == ("OK" if p.wacc - p.gt >= MC.MIN_SPREAD else "REVIEW")


def test_terminal_growth_never_exceeds_gdp_or_the_risk_free_rate():
    for country, cur in (("Egypt", "EGP"), ("Saudi Arabia", "SAR"), ("United States", "USD")):
        fin = copy.deepcopy(_report())
        fin.currency = cur
        a = V.research_assumptions(fin, company="X", country=country, industry="Apparel", fetchers=_offline(),
                                   today=TODAY)
        tg, rf = a["terminal_growth"], a["risk_free"]
        assert tg.value <= tg._nominal_gdp + 1e-12 and tg.value <= rf.value + 1e-12, country
        assert not [f for f in tg.flags if f.code in ("tg_above_gdp", "tg_above_rf")]


# ---------------------------------------------------------------------------------------------- test 4, no invented inputs
def test_no_invented_inputs():
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel",
                               fetchers=_offline([F.CBELive(text=CBE_PAGE)]), today=TODAY)
    for k, x in a.assumptions.items():
        if x.status == Status.MISSING:
            continue
        assert x.reason and x.evidence, k
        for e in x.evidence:
            assert e.source.source_id in TRUSTED, (k, e.source.source_id)
            assert e.source.source_id in ("statements", "derived") or e.source.as_of, (k, "undated evidence")
            assert not REG.is_blocked(e.source.url), (k, e.source.url)
            for i in e.inputs:
                assert i.source.source_id in TRUSTED


def test_inputs_tab_has_no_placeholder_where_research_found_a_value(tmp_path):
    res = SN.build_dcf(_egp(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    from openpyxl import load_workbook
    ws = load_workbook(res["path"])["Inputs"]
    text = " ".join(str(c.value) for r in ws.iter_rows() for c in r if c.value)
    found = [k for k, v in res["assumptions"]["assumptions"].items() if v["status"] != "missing"]
    assert len(found) == len(V.engine.PATH_KEYS["fcff"])
    assert "Placeholder" not in text


# ---------------------------------------------------------------------------------------------- test 5, routing
def test_a_bank_is_valued_on_excess_returns_not_as_a_company(tmp_path):
    res = SN.build_dcf(_egp(), tmp_path / "bank.xlsx", market={"country": "Egypt", "industry": "Banks (Regional)"})
    assert res["model"] == "excess_return"
    keys = set(res["assumptions"]["assumptions"])
    assert {"return_on_equity", "payout_ratio", "beta_levered"} <= keys
    assert not keys & {"ebitda_margin", "capex_pct_revenue", "debt_weight", "cost_of_debt", "beta_unlevered"}
    chk = res["assumptions"]["checks"]["excess_return_vs_ddm"]
    assert chk["gap"] < 1e-6 * abs(chk["ddm"])


class _Fin:
    """A minimal statements stand-in (the attributes scanned.Financials exposes)."""
    def __init__(self, data, years=(2022, 2023, 2024), currency="EGP"):
        self.years, self.data, self.currency, self.scale, self.path = list(years), data, currency, 1e6, "co.pdf"

    def value(self, k, y):
        v = self.data.get(k)
        return None if v is None else v[self.years.index(y)]

    def cell(self, k, y):
        return None


def test_a_loss_making_company_moves_to_the_industry_margin():
    fin = _Fin({"revenue": [800, 900, 1000], "operating_income": [-20, -40, -60], "da": [-30, -32, -35],
                "interest_expense": [-10, -10, -10], "capex": [-60, -60, -60], "ppe": [400, 420, 440]})
    a = V.research_assumptions(fin, company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    assert "loss_making" in [f.code for f in a.flags]
    _, row = F.industry_row("Apparel")
    assert a["ebitda_margin"].path[-1] == pytest.approx(row["ebitda_margin"])
    assert a["ebitda_margin"].path[0] < 0


def test_a_distressed_company_is_flagged():
    fin = _Fin({"revenue": [800, 900, 1000], "operating_income": [60, 55, 50], "da": [-30, -32, -35],
                "interest_expense": [-70, -75, -80], "capex": [-60, -60, -60], "ppe": [400, 420, 440]})
    a = V.research_assumptions(fin, company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    assert "distress" in [f.code for f in a.flags]
    spread = next(e for e in a["cost_of_debt"].evidence if e.source.source_id == "damodaran_ratings")
    assert spread.value >= 0.0509 and "C2/C" in spread.note       # coverage 50/80 = 0.62x: C2/C, 16% spread


def test_damodaran_snapshot_is_dated_and_complete():
    d = F.damodaran()
    assert d["countries"]["as_of"] == "2026-01-05" and d["countries"]["rows"]["Egypt"]["crp"] == 0.0971
    assert len(d["ratings"]["large_nonfinancial"]) == 15
    assert all(math.isfinite(r["bu_cash"]) for r in d["em_industries"]["rows"].values() if r.get("bu_cash") is not None)


# ---------------------------------------------------------------------------------------------- finding the filings
from engines.valuation import filings as FL  # noqa: E402

OW_S3 = "https://ow-ecommerce-media-prod-945253721254.s3.us-east-1.amazonaws.com"
EGX_OW = ("https://www.egx.com.eg/downloads/News/%D8%A7%D9%84%D9%86%D8%B3%D8%A7%D8%AC%D9%88%D9%86%20%D9%85%D8%AC"
          "%D9%85%D8%B9%20%D8%A7%D9%86%D8%AC%D9%84%D9%8A%D8%B2%D9%89%2027-02-2026.pdf")     # "النساجون مجمع انجليزى"


def _search(results):
    def s(q, n=8):
        for key, rows in results.items():
            if key in q:
                return rows
        return []
    return s


def _ow_world():
    """The pages and search results seen for Oriental Weavers on 2026-12-05, cut down."""
    results = {
        '"Oriental Weavers" investor relations': [
            {"url": "https://orientalweavers.com/en/investors", "title": "Investor Relations"},
            {"url": "https://en.wikipedia.org/wiki/Oriental_Weavers", "title": "Oriental Weavers - Wikipedia"},
            {"url": "https://www.marketscreener.com/quote/stock/ORIENTAL-WEAVERS/", "title": "Oriental Weavers"}],
        "site:egx.com.eg/downloads": [
            {"url": EGX_OW, "title": "Oriental Weavers Carpets consolidated financial statements 31 December 2025",
             "description": "Consolidated financial statements for the year ended December 31, 2025"},
            {"url": "https://www.egx.com.eg/downloads/News/111_222.pdf", "title": "Emaar Misr financial statements"}],
    }
    pages = {"https://orientalweavers.com/en/investors": {"links": [
        ("FY-2025-Investor-Presentation.pdf", f"{OW_S3}/FY_2025_Investor_Presentation_4841445f5f.pdf"),
        ("Annual Report 2023", f"{OW_S3}/OW_report_2023_029f52db15.pdf"),
        ("Disclosure book", "https://www.egx.com.eg/pdf/disclosure_book.pdf"),
        ("Careers", "https://orientalweavers.com/en/careers")]}}

    def fetch(u):
        if u not in pages:
            raise RuntimeError("HTTP 404")
        return pages[u]
    return _search(results), fetch


def test_locate_tries_the_company_site_then_the_exchange_and_ranks_the_filed_annual_first():
    search, fetch = _ow_world()
    res = FL.locate("Oriental Weavers", ticker="ORWE", country="EG", year=2025, search=search, fetch=fetch)
    assert res.ir_pages == ["https://orientalweavers.com/en/investors"]
    best = res.best()
    assert best.url == EGX_OW and best.kind == "annual" and best.year == 2025
    assert best.source_id == "egx_disclosures" and best.language == "en" and best.scope == "consolidated"
    urls = [f.url for f in res.filings]
    assert f"{OW_S3}/OW_report_2023_029f52db15.pdf" in urls              # the company's own storage counts as the issuer
    assert not any("wikipedia" in u for u in urls) and not any("Emaar" in f.title for f in res.filings)
    assert any("marketscreener" in u for u in res.cross_check)
    assert not any("disclosure_book" in u for u in urls)
    pres = next(f for f in res.filings if "Presentation" in f.url)
    assert pres.kind == "presentation" and pres.source_id == "issuer_ir"
    steps = [t[0] for t in res.tried]
    assert steps.index("read") < max(i for i, s in enumerate(steps) if s == "search")   # the IR page is read before EGX


def test_elsewedy_results_center_links_are_found():
    base = "https://ir.elsewedyelectric.com/api/documents/file/"
    search = _search({'"Elsewedy Electric" investor relations': [
        {"url": "https://ir.elsewedyelectric.com/en/results-center", "title": "Results Center"}]})
    page = {"links": [("Financial Statements, consolidated",
                       base + "record_lists-15310-EE-Consolidation-FS-EN-30-9-2026.pdf?prefix=documents%2Fswdy2"),
                      ("Financial Statements, standalone",
                       base + "record_lists-15309-EE-Separate-FS-30-September-2026-English.pdf?prefix=documents%2Fswdy2"),
                      ("Earnings Presentation", base + "record_lists-15307-EE-Earnings-Presentation-Q3-2026.pdf")]}
    res = FL.locate("Elsewedy Electric", ticker="SWDY", country="EG", search=search, fetch=lambda u: page)
    top = res.filings[0]
    assert "Consolidation-FS-EN" in top.url and top.kind == "interim" and top.scope == "consolidated"
    assert top.source_id == "issuer_ir" and top.year == 2026


def test_the_dcf_tool_finds_the_statements_when_only_a_company_is_named(tmp_path, monkeypatch):
    import shutil
    import test_scanread as TS
    from meshpool_harness import visionread as VR
    from meshpool_harness.agent import office_mcp_server as O
    proj = tmp_path / "proj"
    proj.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    fix = Path(TS.FIX) / "report_en.pdf"

    class Found:
        filings = [FL.Filing(url="https://www.egx.com.eg/downloads/News/x.pdf", kind="annual", year=2024,
                             source_id="egx_disclosures", tier=1)]
        ir_pages = []

    def fake_download(url, d, name=None):
        out = Path(d) / (name or "x.pdf")
        shutil.copy(fix, out)
        return out
    monkeypatch.setattr(FL, "locate", lambda *a, **k: Found())
    monkeypatch.setattr(FL, "download", fake_download)
    monkeypatch.setitem(VR._TRANSPORT, "fn", TS._page_router())     # undone with the test: a later test on this worker has no stand-in model
    text, failed = O._dcf_from_scanned_now(None, company="Test Co", country="Egypt", industry="Apparel",
                                           filename="t.xlsx")
    assert not failed, text
    assert "downloaded from https://www.egx.com.eg/downloads/News/x.pdf" in text
    assert "Assumption research" in text and (proj / "t.xlsx").exists()
    text2, failed2 = O._dcf_from_scanned_now(None)
    assert failed2 and "company" in text2


def test_statements_without_an_operating_profit_line_still_give_margins_and_a_cost_of_debt():
    """Many Egyptian income statements show no operating profit: EBIT comes from pre-tax profit plus finance costs,
    and missing finance costs with borrowings on the balance sheet are flagged, never read as no interest."""
    fin = _Fin({"revenue": [800, 900, 1000], "pretax_income": [80, 90, 100], "interest_expense": [-20, -20, -20],
                "da": [-30, -32, -35], "capex": [-40, -45, -50], "ppe": [400, 420, 440], "short_debt": [100, 100, 100]})
    a = V.research_assumptions(fin, company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    assert a["ebitda_margin"].path[0] == pytest.approx((100 + 20 + 35) / 1000, abs=0.02)
    assert "ebit_approximate" in [f.code for f in a["ebitda_margin"].flags]
    assert a["cost_of_debt"].method == "synthetic_rating"
    fin.data.pop("interest_expense")
    b = V.research_assumptions(fin, company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    assert b["cost_of_debt"].method == "convention" and "coverage_unknown" in [f.code for f in b["cost_of_debt"].flags]


# ---------------------------------------------------------------------------------------------- the reference review
import json as _json  # noqa: E402

from engines.valuation import refs as RF, review as RV  # noqa: E402
from meshpool_harness.core.client import MockClient  # noqa: E402


def _set():
    return V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel",
                                  fetchers=_offline([F.CBELive(text=CBE_PAGE)]), today=TODAY)


def _eid(aset, key, source_id):
    _, ev = RV.material(aset)
    return next(e for e, (k, f) in ev.items() if k == key and f.source.source_id == source_id)


def test_the_reviewer_sees_the_standard_and_numbered_evidence():
    a = _set()
    reply = {"overall": 8, "headline": "Argued like the reference.", "issues": []}
    client = MockClient([{"role": "assistant", "content": _json.dumps(reply)}])
    rv = RV.review(a, {"wacc": 0.28}, client, models=["m"])
    assert rv["status"] == "ok" and rv["overall"] == 8
    sent = client.requests[0]["messages"][1]["content"]
    assert "THE STANDARD" in sent and "built-in exemplar" in sent          # no user reference: the synthetic exemplar
    assert "[risk_free]" in sent and "E1:" in sent and '"wacc": 0.28' in sent


def test_rework_applies_only_values_the_cited_evidence_supports():
    a = _set()
    old = a["equity_risk_premium"].value
    erp_e = _eid(a, "equity_risk_premium", "damodaran_ctryprem")
    _, ev = RV.material(a)
    ok_val = ev[erp_e][1].value
    rv = {"status": "ok", "overall": 6, "issues": [
        {"key": "equity_risk_premium", "severity": "review", "problem": "use the January figure", "fix": "use E",
         "value": ok_val, "evidence": [erp_e]},
        {"key": "beta_unlevered", "severity": "review", "problem": "beta too low", "fix": "raise to 1.5",
         "value": 1.5, "evidence": [_eid(a, "beta_unlevered", "damodaran_betas")]},       # outside its evidence
        {"key": "terminal_growth", "severity": "block", "problem": "argue the cap", "fix": "state why",
         "value": None, "evidence": []}]}
    changed = RV.rework(a, rv)
    if ok_val != old:
        assert changed == ["equity_risk_premium"] and a["equity_risk_premium"].value == pytest.approx(ok_val)
        assert "Revised in review" in a["equity_risk_premium"].reason
    assert a["beta_unlevered"].value != 1.5 and "reviewer" in [f.code for f in a["beta_unlevered"].flags]
    assert a["terminal_growth"].status == Status.FLAGGED


def test_review_loop_stops_at_the_pass_score_and_is_recorded():
    a = _set()
    client = MockClient([{"role": "assistant", "content": _json.dumps({"overall": 9, "headline": "fine", "issues": []})}])
    rounds = RV.review_loop(a, lambda s: {"wacc": 0.3}, client, models=["m"])
    assert len(rounds) == 1 and a.checks["review"][0]["overall"] == 9
    assert RV.review(a, None, None)["status"] == "not_run"


def test_user_references_are_kept_on_the_device_and_used(tmp_path, monkeypatch):
    monkeypatch.setattr(RF, "root", lambda: tmp_path / "refs")
    memo = tmp_path / "our_style.md"
    memo.write_text("Risk-free: the 10-year bond less the default spread, with the T-bill curve as the cross-check.")
    rid = RF.add_reference(memo, label="house style")
    assert [r["label"] for r in RF.references()] == ["house style"]
    assert RF.texts()[0][0] == "user reference: house style" and "T-bill curve" in RF.texts()[0][1]
    assert RF.remove_reference(rid) and RF.texts()[0][0].startswith("built-in")


def test_statements_from_any_reader():
    st = V.HistoricalStatements.from_rows([2024, 2025], {"revenue": {2024: 100.0, 2025: 110.0}}, currency="EGP")
    assert V.history_evidence(st)["revenue_growth"][0].value == pytest.approx(0.1)


def test_build_dcf_runs_the_review_before_the_workbook(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_VALUATION_REVIEW", "1")
    reply = {"overall": 6, "headline": "Growth is not argued against EGP inflation.", "issues": [
        {"key": "revenue_growth", "severity": "review", "problem": "growth ignores today's inflation",
         "fix": "argue near-term price growth", "value": None, "evidence": []}]}
    client = MockClient([{"role": "assistant", "content": _json.dumps(reply)}])
    monkeypatch.setattr(SN, "_review_client", lambda: client)
    res = SN.build_dcf(_egp(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    a = res["assumptions"]
    assert a["checks"]["review"][0]["overall"] == 6
    assert "reviewer" in [f["code"] for f in a["assumptions"]["revenue_growth"]["flags"]]
    sent = client.requests[0]["messages"][1]["content"]
    assert "terminal_value_share_of_ev" in sent and "wacc" in sent
    from openpyxl import load_workbook
    rows = [[c.value for c in r] for r in load_workbook(res["path"])["Assumption research"].iter_rows(min_row=5)]
    assert any(r[0] == "(review round 1)" for r in rows)


# ---------------------------------------------------------------------------------------------- playbook: bridge and Egypt
def _orwe_with_claims():
    import test_market_check as T
    fin = T._orwe()
    for k, lab, vals in (("nci", "Non controlling interest", (1966368620.0, 2134004061.0)),
                         ("fin_investments", "Investments at fair value through other comprehensive income",
                          (1010593966.0, 1061481664.0))):
        fin.cells[k] = {y: SN.FCell(k, y, v, "agree", "truth_FY2025.json", page=1, label=lab)
                        for y, v in zip([2025, 2024], vals)}
    return fin


def test_the_bridge_subtracts_minorities_and_adds_investments(tmp_path):
    from engines.sheets import qa
    from engines.sheets import statement_checks as SC
    assert SC.role_of("Non controlling interest") == "nci" and SC.role_of("الحقوق غير المسيطرة") == "nci"
    assert SC.role_of("Investments at fair value through other comprehensive income") == "fin_investments"
    assert SC.role_of("Investments in associates") == "associates"
    res = SN.build_dcf(_orwe_with_claims(), tmp_path / "o.xlsx",
                       market={"market_price": 27.5, "shares_outstanding_m": 665.107268, "country": "Egypt",
                               "industry": "Furn/Home Furnishings"})
    p = res["market"]["ctx"]["params"]
    base = SN.build_dcf(T_orwe(), tmp_path / "b.xlsx", market={"market_price": 27.5, "shares_outstanding_m": 665.107268,
                                                               "country": "Egypt", "industry": "Furn/Home Furnishings"})
    q = base["market"]["ctx"]["params"]
    # minorities: their book share of total equity, applied to the DCF's equity (owner's decision), book kept on record
    assert p.nci_b == pytest.approx(1966.368620) and p.nci_s == pytest.approx(1966.368620 / 20832.202240, rel=1e-6)
    assert p.debt == pytest.approx(q.debt) and p.cash - q.cash == pytest.approx(1010.593966)
    try:
        wb = qa.recalc_values(res["path"])
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Unavailable":
            pytest.skip("LibreOffice is not installed")
        raise

    def nv(n):
        d = wb.defined_names[n]
        sh, ref = d.attr_text.split("!")
        return wb[sh.strip("'")][ref.replace("$", "")].value
    assert nv("nci_claims") == pytest.approx(1966.368620) and nv("non_op_investments") == pytest.approx(1010.593966)
    assert nv("dcf_per_share") == pytest.approx(res["market"]["dcf_per_share"], rel=1e-9)
    assert nv("mc_shadow_base") == pytest.approx(nv("dcf_per_share"), rel=1e-9)


def T_orwe():
    import test_market_check as T
    return T._orwe()


def test_egyptian_tax_includes_the_employee_profit_share(monkeypatch):
    monkeypatch.setenv("MH_EG_PROFIT_SHARE_TAX", "1")      # 0.0.34: off by default (an expense under IFRS)
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    t = a["tax_rate"]
    assert t.value == pytest.approx(0.225 + 0.10 * (1 - 0.225))
    assert t.method == "statutory_plus_profit_share" and {"damodaran_ctryprem", "egypt_rules"} <= {
        e.source.source_id for e in t.evidence}
    assert not [f for f in t.flags if f.code == "tax_vs_statutory"]
    sa = V.research_assumptions(copy.deepcopy(_report()), company="X", country="Saudi Arabia", industry="Apparel",
                                fetchers=_offline(), today=TODAY)
    assert sa["tax_rate"].value == pytest.approx(0.20)
    og = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Oil/Gas (Production and Exploration)",
                                fetchers=_offline(), today=TODAY)
    assert og["tax_rate"].value == pytest.approx(0.4055 + 0.10 * (1 - 0.4055))


# ---------------------------------------------------------------------------------------------- the model library
from engines.valuation import library as LIB  # noqa: E402


@pytest.mark.parametrize("industry,flags,want", [
    ("Banks (Regional)", [], "bank"), ("Insurance (General)", [], "insurance"), ("R.E.I.T.", [], "reit"),
    ("Oil/Gas (Production and Exploration)", [], "upstream_oil_gas"), ("Metals & Mining", [], "mining"),
    ("Drugs (Biotechnology)", [], "biotech"), ("Green & Renewable Energy", [], "project_finance"),
    ("Utility (General)", [], "utility"), ("Apparel", [("loss_making", "")], "high_growth"), ("Apparel", [], "corporate")])
def test_the_router_picks_the_model_type(industry, flags, want):
    assert LIB.model_type(industry, flags) == want


def test_the_library_is_complete():
    lib = LIB.library()
    assert len(lib["patterns"]) == 13
    for k, t in lib["types"].items():
        assert t["benchmarks"] and all(b["url"].startswith("https://") for b in t["benchmarks"]), k
        for f in ("name", "cash_flow", "rate", "terminal", "drivers", "sensitivities"):
            assert t.get(f), (k, f)


def test_the_reviewer_studies_the_library_and_the_cached_benchmark(tmp_path, monkeypatch):
    monkeypatch.setattr(RF, "root", lambda: tmp_path / "refs")
    d = tmp_path / "refs" / "benchmarks"
    d.mkdir(parents=True)
    (d / "107-25-Walmart-DCF-Model.xlsx.md").write_text("Sheet DCF | Discount Rate (WACC) [=WACC] | Terminal Value")
    got = dict(RF.texts(model_type="corporate"))
    lib = next(v for k, v in got.items() if k.startswith("model library"))
    assert "Corporate unlevered DCF" in lib and "Drive revenue from operating units" in lib
    bench = next(v for k, v in got.items() if k.startswith("benchmark workbook: Walmart"))
    assert "[=WACC]" in bench
    assert any(k.startswith("built-in exemplar") for k in got)            # no user reference yet
    a = _set()
    assert a.route["model_type"] == "corporate"
    client = MockClient([{"role": "assistant", "content": _json.dumps({"overall": 8, "issues": []})}])
    RV.review(a, None, client, models=["m"])
    sent = client.requests[0]["messages"][1]["content"]
    assert "model library: Corporate unlevered DCF" in sent and "[=WACC]" in sent


def test_a_resource_company_is_routed_to_its_model_and_says_so():
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Metals & Mining", fetchers=_offline(),
                               today=TODAY)
    assert a.route["model_type"] == "mining"
    assert "model_mining" in [f.code for f in a.flags]


# ---------------------------------------------------------------------------------------------- the analyst
from engines.valuation import analyst as AN  # noqa: E402


def _decision(**ch):
    return {"status": "ok", "headline": "A capacity-bound exporter.", "choices": ch}


def test_the_analyst_decides_the_forecast_within_the_guard_rails():
    a = _set()
    gt = a["terminal_growth"].at(0)
    da = a["da_pct_revenue"].at(0)
    hist_m = [e.value for e in a["ebitda_margin"].evidence if e.source.source_id == "statements"]
    res = AN.apply(a, _decision(
        growth_y1={"value": 0.15, "reason": "Export volumes are capacity-bound until the new line opens."},
        margin_start={"value": hist_m[-1], "reason": "Energy costs stay high next year."},
        margin_end={"value": hist_m[-1] + 0.01, "reason": "The cost shock unwinds."},
        capex_start={"value": da + 0.02, "reason": "New line under construction."},
        capex_end={"value": da + 0.005, "reason": "Maintenance plus modest growth."},
        nwc={"value": a["nwc_pct_revenue"].value, "reason": "Inventory days hold."},
        years={"value": 7, "reason": "Two years to reach a steady state after the new line."}), 5)
    assert res["years"] == 7
    g = a["revenue_growth"]
    assert len(g.path) == 7 and g.path[0] == pytest.approx(0.15) and g.path[-1] == pytest.approx(gt)
    assert g.method == "analyst" and "capacity-bound" in g.reason
    assert len(a["ebitda_margin"].path) == 7 and a["ebitda_margin"].method == "analyst"
    assert a["capex_pct_revenue"].path[-1] >= da
    assert a.checks["analyst"]["headline"] == "A capacity-bound exporter."


def test_the_analyst_cannot_break_the_rails():
    a = _set()
    base_m = list(a["ebitda_margin"].path)
    da = a["da_pct_revenue"].at(0)
    AN.apply(a, _decision(
        growth_y1={"value": 0.9, "reason": "big"},                       # far above twice GDP, nothing cited
        margin_start={"value": 0.6, "reason": "optimism"}, margin_end={"value": 0.6, "reason": "optimism"},
        capex_start={"value": da, "reason": "x"}, capex_end={"value": da / 2, "reason": "below D&A"}), 5)
    assert a["revenue_growth"].method != "analyst"
    assert a["ebitda_margin"].path == pytest.approx(base_m, abs=1e-5)
    assert a["capex_pct_revenue"].path[-1] >= da
    refused = [n for n, _ in a.checks["analyst"]["refused"]]
    assert {"first-year growth", "margin path", "capex path"} <= set(refused)
    assert "The analyst weighed" in a["ebitda_margin"].reason


def test_the_analyst_reads_the_ask_and_the_business(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_VALUATION_ANALYST", "1")
    reply = {"headline": "A lender's downside view.", "choices": {"years": {"value": 6, "reason": "lender horizon"}}}
    client = MockClient([{"role": "assistant", "content": _json.dumps(reply)}])
    monkeypatch.setattr(SN, "_review_client", lambda: client)
    res = SN.build_dcf(_egp(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Apparel"},
                       brief="Value it for a bank weighing a five-year loan; I want the downside.")
    sent = client.requests[0]["messages"][1]["content"]
    assert "five-year loan" in sent and "FY2024" in sent and "not a template" in sent
    assert client.requests[0]["temperature"] == AN.TEMPERATURE
    assert len(res["assumptions"]["assumptions"]["revenue_growth"]["value"]) == 6
    assert res["market"]["ctx"]["params"].n == 6


def test_a_plain_valuation_ask_reaches_the_dcf_tool():
    from meshpool_harness.office_intent import statements_job, valuation_job
    for ask in ("Value Oriental Weavers", "build a DCF of Elsewedy Electric", "what is CIB worth?",
                "I need a fair value for ORWE for an IC memo", "قيم شركة السويدي",
                "Build a proper DCF valuation of Autodesk (ADSK) in Excel, then make a 6-8 slide deck that presents it", "تقييم شركة النساجون الشرقيون"):
        assert statements_job(ask), ask
    for ask in ("sort the values in column B of budget.xlsx", "update the DCF in model.xlsx",
                "make a 10 slide pitch deck on valuation trends", "make a 10 slide pitch deck"):
        assert not valuation_job(ask), ask


def test_an_analyst_forecast_with_no_positive_cash_flow_is_reverted(tmp_path, monkeypatch):
    reply = {"headline": "Severe downside.", "choices": {
        "margin_start": {"value": 0.0, "reason": "collapse", "evidence": ["E1"]},
        "margin_end": {"value": 0.0, "reason": "collapse", "evidence": ["E1"]},
        "nwc": {"value": 1.2, "reason": "stress", "evidence": ["E1"]}}}
    client = MockClient([{"role": "assistant", "content": _json.dumps(reply)}])
    monkeypatch.setattr(SN, "_review_client", lambda: client)
    base = SN.build_dcf(_egp(), tmp_path / "b.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    monkeypatch.setenv("MH_VALUATION_ANALYST", "1")
    res = SN.build_dcf(_egp(), tmp_path / "a.xlsx", market={"country": "Egypt", "industry": "Apparel"})
    a = res["assumptions"]
    assert a["checks"]["analyst"]["reverted"] is True
    assert "analyst_reverted" in [f["code"] for f in a["assumptions"]["ebitda_margin"]["flags"]]
    assert res["market"]["dcf_per_share"] == pytest.approx(base["market"]["dcf_per_share"], rel=1e-9)


def test_egyptian_tax_is_the_statutory_rate_by_default(monkeypatch):
    monkeypatch.delenv("MH_EG_PROFIT_SHARE_TAX", raising=False)
    a = V.research_assumptions(_egp(), company="X", country="Egypt", industry="Apparel", fetchers=_offline(), today=TODAY)
    assert a["tax_rate"].value == pytest.approx(0.225)
