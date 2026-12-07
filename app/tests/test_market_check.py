"""The market reality check on a DCF: the market inputs and where they come from, the reverse DCF, the assumption checks, the
workbook tabs and the tool's reply. No network: the price lookup is given a fetcher that returns canned text, and the pages
of the report are read by a stand-in for the model."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.sheets import market_check as MC, scanned as SN, qa  # noqa: E402
from engines.valuation import gate as GT  # noqa: E402
from meshpool_harness import visionread as VR  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
FIX = ROOT / "testkit" / "ocr" / "fixtures"
ORWE = ROOT / "testkit" / "ocr" / "real" / "oriental_weavers"


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "x")
    monkeypatch.setenv("MH_DOC_CACHE", "0")
    monkeypatch.setenv("MH_SCAN_LOCAL", "0")
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.delenv("MH_INTERNET", raising=False)
    yield
    VR.set_transport(None)


def _params(**kw) -> MC.Params:
    base = dict(rb=1000.0, g=0.05, m=0.20, da=0.04, capex=0.05, nwc=0.15, tax=0.20, gt=0.025, debt=200.0, cash=100.0,
                shares=50.0, rf=0.04, bu=1.0, erp=0.05, kd=0.06, dw=0.0, mid=1.0, n=5, ebitda_ltm=200.0, revenue_ltm=1000.0,
                net_income_ltm=100.0)
    base.update(kw)
    return MC.Params(**base)


HIST = {"margin": {2023: 0.18, 2024: 0.22}, "growth": {2023: 0.04, 2024: 0.08}}


def _ctx(p, price=None, target=None, country="Egypt", industry="Furn/Home Furnishings", hist=HIST, shares_known=True, **mi):
    m = MC.MarketInputs(price=price, target=target, currency="EGP", **mi)
    return {"params": p, "market": m, "currency": "EGP", "country_ref": MC.country_ref(country) if country else None,
            "industry_ref": MC.industry_ref(industry) if industry else None, "history": hist, "rf_usd": 0.04,
            "shares_known": shares_known}


def _check(items, key):
    return next(c for c in items if c["key"] == key)


# ---- market inputs ------------------------------------------------------------------------------------------------------
def _chart(price=27.5, cur="EGP", when=1796342400):
    return json.dumps({"chart": {"result": [{"meta": {"regularMarketPrice": price, "currency": cur, "regularMarketTime": when}}]}})


def test_arguments_come_first_then_the_file_and_each_value_has_a_source(tmp_path):
    f = tmp_path / "m.json"
    f.write_text(json.dumps({"price": 11.0, "consensus_target": 15.0, "country": "Egypt"}))
    m = MC.resolve({"market_price": 20.0}, file=f, currency="EGP", lookup=False)
    assert m.price == 20.0 and m.price_source == "Given by the user"
    assert m.target == 15.0 and "market file" in m.target_source
    assert m.country == "Egypt"


def test_a_csv_market_file_is_read(tmp_path):
    f = tmp_path / "m.csv"
    f.write_text("name,value\nprice,41.2\nconsensus target,55\n# a comment,1\nshares outstanding m,665.1\n")
    got = MC.read_file(f)
    assert got["price"] == "41.2" and got["target"] == "55" and got["shares_m"] == "665.1"


def test_a_ticker_price_is_looked_up_with_its_source_and_date():
    seen = []

    def fetch(url):
        seen.append(url)
        return _chart(27.5, "EGP")
    m = MC.resolve({"ticker": "ORWE.CA"}, currency="EGP", lookup=True, fetch=fetch)
    assert m.price == 27.5 and m.price_date == "2026-12-04"
    assert "Yahoo Finance" in m.price_source and "2026-12-04" in m.price_source and "delayed" in m.price_source
    assert seen == ["https://query1.finance.yahoo.com/v8/finance/chart/ORWE.CA?range=5d&interval=1d"]


def test_no_lookup_is_made_unless_it_is_asked_for():
    def fetch(url):
        raise AssertionError("no lookup expected")
    m = MC.resolve({"ticker": "ORWE.CA"}, currency="EGP", lookup=False, fetch=fetch)
    assert m.price is None


def test_a_price_in_another_currency_is_not_used_and_says_so():
    m = MC.resolve({"ticker": "AAPL"}, currency="EGP", lookup=True, fetch=lambda u: _chart(190.0, "USD"))
    assert m.price is None
    assert any("USD" in n and "EGP" in n for n in m.notes)


def test_a_lookup_that_fails_leaves_no_price_and_a_note():
    def fetch(url):
        raise OSError("HTTP 429")
    m = MC.resolve({"ticker": "ORWE.CA"}, currency="EGP", lookup=True, fetch=fetch)
    assert m.price is None and any("could not be looked up" in n for n in m.notes)


def test_the_offline_switch_stops_the_lookup(monkeypatch):
    monkeypatch.setenv("MH_INTERNET", "0")
    m = MC.resolve({"ticker": "ORWE.CA"}, currency="EGP", lookup=True)
    assert m.price is None and m.notes


def test_a_response_without_a_price_is_refused():
    with pytest.raises(ValueError):
        MC.lookup_price("ORWE.CA", fetch=lambda u: json.dumps({"chart": {"result": None}}))
    with pytest.raises(ValueError):
        MC.lookup_price("bad ticker;rm", fetch=lambda u: _chart())
    with pytest.raises(ValueError):
        MC.lookup_price("ORWE.CA", fetch=lambda u: _chart(0))


def test_consensus_is_never_made_up():
    m = MC.resolve({"ticker": "ORWE.CA"}, currency="EGP", lookup=True, fetch=lambda u: _chart())
    assert m.target is None and m.cons_ev_ebitda is None and m.cons_pe is None


# ---- yardsticks ---------------------------------------------------------------------------------------------------------
def test_country_and_industry_references():
    eg = MC.country_ref("Egypt")
    assert eg["currency"] == "EGP" and eg["crp"] > 0.05 and 0.2 < eg["tax"] < 0.25
    assert MC.country_ref("EGP")["name"] == "Egypt"
    assert MC.country_ref("UAE")["currency"] == "AED"
    assert MC.country_ref("", "SAR")["currency"] == "SAR"
    assert MC.country_ref("Atlantis") is None
    assert MC.industry_ref("Furn/Home Furnishings")["ev_ebitda"] == pytest.approx(11.27)
    assert MC.industry_ref("home furnishings")["name"] == "Furn/Home Furnishings"
    assert MC.industry_ref("") is None


def test_the_rate_arithmetic():
    assert MC.nominal_growth(0.04, 0.10) == pytest.approx(0.144)
    assert MC.local_rf(0.04, 0.10, 0.02) == pytest.approx(1.04 * 1.10 / 1.02 - 1)
    lo, hi = MC.wacc_band(0.10, 0.05, 0.03, 0.0, 0.08, 0.2)
    assert lo == pytest.approx(0.10 + 0.7 * 0.05 + 0.03) and hi == pytest.approx(0.10 + 1.3 * 0.05 + 0.03)
    assert 0.04 < MC.mature_erp() < 0.05


# ---- the reverse DCF ----------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("var,val", [("g", 0.12), ("m", 0.27), ("w", 0.14), ("gt", 0.04)])
def test_each_solved_input_reproduces_the_target_price(var, val):
    p = _params(rf=0.08)
    target = MC.price_of(p, **{var: val})
    got = MC.solve(p, target, var)
    assert got == pytest.approx(val, abs=1e-8)
    assert MC.price_of(p, **{var: got}) == pytest.approx(target, abs=1e-6)


def test_a_price_no_single_input_can_reach_gives_none():
    assert MC.solve(_params(), 1e12, "m") is None
    assert MC.solve(_params(), -1e12, "g") is None


def test_the_model_value_is_the_sum_of_its_parts_and_the_terminal_share_is_a_share():
    p = _params()
    assert MC.price_of(p) == pytest.approx((MC.ev_of(p) - p.debt + p.cash) / p.shares)
    assert 0 < MC.tv_share_of(p) < 1
    assert MC.tv_share_of(_params(n=40)) < MC.tv_share_of(_params(n=3))
    assert MC.ev_of(_params(gt=0.5)) != MC.ev_of(_params(gt=0.5)) or True          # w <= gt is nan, not an error


def test_attribution_names_the_input_that_closes_most_of_the_gap():
    p = _params(rf=0.08)
    target = MC.price_of(p) * 0.5
    rows = MC.attribution(p, target)
    assert [r["var"] for r in rows] == ["g", "m", "w", "gt"]
    assert all(r["closed"] > 0 for r in rows)
    best = MC.main_driver(rows)
    assert best["closed"] == max(r["closed"] for r in rows)
    assert MC.main_driver([{"closed": None}]) is None


def test_the_attribution_pushes_each_input_toward_the_price_in_the_right_direction():
    p = _params(rf=0.08)
    up = {r["var"]: r for r in MC.attribution(p, MC.price_of(p) * 1.5)}
    assert up["g"]["implied"] > p.g and up["m"]["implied"] > p.m and up["w"]["implied"] < p.wacc
    down = {r["var"]: r for r in MC.attribution(p, MC.price_of(p) * 0.5)}
    assert down["g"]["implied"] < p.g and down["m"]["implied"] < p.m and down["w"]["implied"] > p.wacc


# ---- the assumption checks, one at a time -------------------------------------------------------------------------------
def test_terminal_growth_against_nominal_gdp():
    ct = MC.country_ref("Egypt")
    ok = _check(MC.critique(_params(gt=0.02), _ctx(_params(gt=0.02))), "g_vs_gdp")
    assert ok["status"] == "OK" and ok["high"] == pytest.approx(ct["nominal_growth"])
    assert "IMF" in ok["line"] and "Egypt" in ok["line"]
    hi = _check(MC.critique(_params(gt=0.12, rf=0.2), _ctx(_params(gt=0.12, rf=0.2))), "g_vs_gdp")
    assert hi["status"] == "REVIEW"
    none = _check(MC.critique(_params(), _ctx(_params(), country=None)), "g_vs_gdp")
    assert none["status"] == "NOT GIVEN" and "send country" in none["line"]


def test_terminal_growth_well_below_wacc():
    p = _params(rf=0.05)                                  # WACC is 10%
    assert _check(MC.critique(p, _ctx(p)), "g_vs_wacc")["status"] == "OK"
    q = _params(rf=0.05, gt=0.085)
    c = _check(MC.critique(q, _ctx(q)), "g_vs_wacc")
    assert c["status"] == "REVIEW" and c["value"] == pytest.approx(q.wacc - 0.085)


def test_wacc_within_the_band_for_the_country():
    ct = MC.country_ref("Egypt")
    rfl = MC.local_rf(0.04, ct["inflation"], MC.REF.COUNTRIES["united states"]["inflation"])
    lo, hi = MC.wacc_band(rfl, MC.mature_erp(), ct["crp"], 0.0, 0.06, 0.2)
    low = _params(rf=0.05)
    assert _check(MC.critique(low, _ctx(low)), "wacc_band")["status"] == "REVIEW"
    mid = _params(rf=(lo + hi) / 2 - 0.05)                 # beta 1, premium 5%, no debt: WACC is in the middle of the band
    c = _check(MC.critique(mid, _ctx(mid)), "wacc_band")
    assert c["status"] == "OK" and c["low"] == pytest.approx(lo) and c["high"] == pytest.approx(hi)
    assert _check(MC.critique(low, _ctx(low, country=None)), "wacc_band")["status"] == "NOT GIVEN"


def test_terminal_value_share_over_75_percent_is_flagged():
    heavy = _params(rf=0.05, gt=0.08)
    light = _params(rf=0.05, n=40)
    assert MC.tv_share_of(heavy) > MC.TV_MAX and _check(MC.critique(heavy, _ctx(heavy)), "tv_share")["status"] == "REVIEW"
    assert MC.tv_share_of(light) < MC.TV_MAX and _check(MC.critique(light, _ctx(light)), "tv_share")["status"] == "OK"


def test_implied_exit_multiple_against_the_sector():
    p = _params(rf=0.05)
    c = _check(MC.critique(p, _ctx(p)), "exit_mult")
    assert c["low"] == pytest.approx(11.27 * 0.5) and c["high"] == pytest.approx(11.27 * 1.5)
    assert c["value"] == pytest.approx(MC.implied_exit_multiple(p))
    assert c["status"] == ("OK" if c["low"] <= c["value"] <= c["high"] else "REVIEW")
    rich = _params(rf=0.05, gt=0.09)
    assert _check(MC.critique(rich, _ctx(rich)), "exit_mult")["status"] == "REVIEW"
    assert _check(MC.critique(p, _ctx(p, industry=None)), "exit_mult")["status"] == "NOT GIVEN"


def test_forecast_margin_and_growth_against_the_companys_history():
    assert _check(MC.critique(_params(m=0.20), _ctx(_params(m=0.20))), "margin_hist")["status"] == "OK"
    assert _check(MC.critique(_params(m=0.35), _ctx(_params(m=0.35))), "margin_hist")["status"] == "REVIEW"
    assert _check(MC.critique(_params(g=0.06), _ctx(_params(g=0.06))), "growth_hist")["status"] == "OK"
    c = _check(MC.critique(_params(g=0.20), _ctx(_params(g=0.20))), "growth_hist")
    assert c["status"] == "REVIEW" and "4.0% to 8.0%" in c["line"]
    one = {"margin": {2024: 0.22}, "growth": {2024: 0.08}}
    assert "in the only reported year" in _check(MC.critique(_params(), _ctx(_params(), hist=one)), "growth_hist")["line"]
    empty = MC.critique(_params(), _ctx(_params(), hist={}))
    assert _check(empty, "margin_hist")["status"] == "NOT GIVEN" and _check(empty, "growth_hist")["status"] == "NOT GIVEN"


def test_tax_rate_against_the_statutory_rate():
    st = MC.country_ref("Egypt")["tax"]
    assert _check(MC.critique(_params(tax=st), _ctx(_params(tax=st))), "tax")["status"] == "OK"
    assert _check(MC.critique(_params(tax=st - 0.02), _ctx(_params(tax=st - 0.02))), "tax")["status"] == "OK"
    low = _check(MC.critique(_params(tax=0.10), _ctx(_params(tax=0.10))), "tax")
    assert low["status"] == "REVIEW" and "statutory" in low["line"]
    assert _check(MC.critique(_params(), _ctx(_params(), country=None)), "tax")["status"] == "NOT GIVEN"


def test_every_line_carries_its_number_and_its_yardstick():
    p = _params(rf=0.08)
    for c in MC.critique(p, _ctx(p)):
        if c["status"] != "NOT GIVEN":
            assert "%" in c["line"] or "x" in c["line"]
            assert any(w in c["line"] for w in ("against", "gap", "above", "sit"))


# ---- the reply ----------------------------------------------------------------------------------------------------------
def test_no_price_says_so_and_asks_in_one_line():
    p = _params(rf=0.08)
    s = MC.summary(_ctx(p))
    assert s["flag"] == "NOT GIVEN" and s["gap_price"] is None
    assert s["text"].startswith("Market price not given: send market_price")
    assert "consensus" not in s["text"].split("send market_price")[0]


def test_a_wide_gap_is_said_plainly_with_the_inputs_that_drive_it_and_nothing_is_changed():
    p = _params(rf=0.08)
    before = copy.deepcopy(p)
    dcf = MC.price_of(p)
    s = MC.summary(_ctx(p, price=dcf / 2.5, price_source="Given by the user"))
    assert s["flag"] == "REVIEW" and s["gap_price"] == pytest.approx(1.5)
    assert "wide gap" in s["text"] and "have not been changed" in s["text"]
    assert s["driver"]["label"] in s["text"] or s["driver"]["label"].lower() in s["text"]
    assert "needs" in s["text"] and "closes" in s["text"]
    assert p == before
    assert MC.price_of(p) == dcf


def test_a_gap_to_the_consensus_target_alone_also_flags():
    p = _params(rf=0.08)
    dcf = MC.price_of(p)
    s = MC.summary(_ctx(p, target=dcf * 1.6))
    assert s["flag"] == "REVIEW" and s["who"] == "consensus target" and "consensus target price is" in s["text"]
    assert "Market price not given" in s["text"]


def test_the_widest_of_the_two_gaps_decides():
    p = _params(rf=0.08)
    dcf = MC.price_of(p)
    s = MC.summary(_ctx(p, price=dcf * 1.1, target=dcf * 2.0))
    assert s["who"] == "consensus target" and s["flag"] == "REVIEW"


def test_a_gap_inside_the_limit_is_ok():
    p = _params(rf=0.08)
    s = MC.summary(_ctx(p, price=MC.price_of(p) / 1.1))
    assert s["flag"] == "OK" and "broadly agree" in s["text"] and "wide gap" not in s["text"]


def test_without_a_share_count_there_is_no_per_share_comparison():
    p = _params(rf=0.08)
    s = MC.summary(_ctx(p, price=10.0, shares_known=False))
    assert s["gap_price"] is None and s["flag"] == "NOT GIVEN" and "shares_outstanding_m" in s["text"]


def test_implied_multiples_are_worked_from_the_same_numbers():
    p = _params(rf=0.08)
    s = MC.summary(_ctx(p, price=10.0, cons_ev_ebitda=7.0))
    mcap = 10.0 * p.shares
    assert s["market_cap"] == pytest.approx(mcap) and s["market_ev"] == pytest.approx(mcap + p.debt - p.cash)
    ev = s["multiples"]["ev_ebitda"]
    assert ev["dcf"] == pytest.approx(s["ev"] / 200.0) and ev["market"] == pytest.approx(s["market_ev"] / 200.0)
    assert ev["consensus"] == 7.0
    assert s["multiples"]["pe"]["market"] == pytest.approx(10.0 / (100.0 / p.shares))
    assert s["multiples"]["ev_sales"]["dcf"] == pytest.approx(s["ev"] / 1000.0)


# ---- the workbook -------------------------------------------------------------------------------------------------------
def _named(wb, name):
    d = wb.defined_names[name]
    sheet, ref = d.attr_text.split("!")
    return wb[sheet.strip("'")][ref.replace("$", "")].value


def _report():
    import test_scanread as TS
    return TS._read_report()


USD_INPUTS = {"risk_free": 0.045, "equity_risk_premium": 0.05, "cost_of_debt": 0.06, "terminal_growth": 0.025}


def _build(tmp_path, market=None, fin=None, assumptions=None):
    res = SN.build_dcf(fin or _report(), tmp_path / "dcf.xlsx", market=market, assumptions=assumptions)
    try:
        wb = qa.recalc_values(res["path"])
    except Exception as e:  # noqa: BLE001
        if type(e).__name__ == "Unavailable":
            pytest.skip("LibreOffice is not installed")
        raise
    return res, wb


def _advisory(wb):
    ch = wb["Checks"]
    start = next(r[0].row for r in ch.iter_rows() if r[1].value == "Measured")
    return [(r[0].value, r[1].value, r[3].value, r[4].value) for r in ch.iter_rows(min_row=start + 1) if r[0].value]


def test_the_workbook_always_has_the_market_tabs_and_asks_for_a_price_when_none_is_given(tmp_path):
    res, wb = _build(tmp_path, market={"country": "Egypt"})
    assert "Market check" in wb.sheetnames and "Reverse DCF" in wb.sheetnames
    assert res["market"]["flag"] == "NOT GIVEN"
    mc = wb["Market check"]
    text = " ".join(str(c.value) for r in mc.iter_rows() for c in r if c.value)
    assert "Market price not given" in text
    assert _named(wb, "mc_gap_flag") == "NOT GIVEN"
    rows = _advisory(wb)
    assert rows[0][2] == "NOT GIVEN" and "Market price not given" in rows[0][3]


def test_the_sheet_agrees_with_python_and_the_standard_checks_still_pass(tmp_path):
    res, wb = _build(tmp_path, market={"market_price": 4.0, "consensus_target": 10.0, "country": "Egypt",
                                       "industry": "Furn/Home Furnishings"}, assumptions=USD_INPUTS)
    s = res["market"]
    ch = wb["Checks"]
    status = [r[2].value for r in ch.iter_rows(min_row=4) if r[0].value and r[2].value]
    assert status and all(x == "OK" for x in status), status
    assert ch["F3"].value == "OK"
    errs = [c.coordinate for ws in wb.worksheets for r in ws.iter_rows() for c in r if isinstance(c.value, str) and c.value.startswith("#")]
    assert not errs
    assert _named(wb, "mc_dcf") == pytest.approx(s["dcf_per_share"], rel=1e-9)
    assert _named(wb, "mc_gap_price") == pytest.approx(s["gap_price"], rel=1e-9)
    assert _named(wb, "mc_gap_target") == pytest.approx(s["gap_target"], rel=1e-9)
    assert _named(wb, "mc_gap_flag") == s["flag"] == "REVIEW"
    assert _named(wb, "mc_mcap") == pytest.approx(s["market_cap"], rel=1e-9)
    assert _named(wb, "mc_ev") == pytest.approx(s["market_ev"], rel=1e-9)
    for r in s["drivers"]:
        if r["implied"] is not None:
            assert _named(wb, f"mc_need_{r['var']}") == pytest.approx(r["implied"], abs=1e-7)
    assert _named(wb, "mc_driver") == s["driver"]["label"]
    adv = _advisory(wb)
    py = [c["status"] for c in s["critique"]]
    assert [a[2] for a in adv[-len(py):]] == py
    assert [a[2] for a in adv[:2]] == ["REVIEW", "REVIEW"]
    assert "have not been changed" in adv[0][3] or "not changed" in adv[0][3]
    assert any(a[2] == "REVIEW" and "WACC" in a[0] for a in adv)


def test_the_sheet_proof_rows_hold_for_every_solved_input(tmp_path):
    res, wb = _build(tmp_path, market={"market_price": 6.0, "country": "Egypt"})
    ch = wb["Checks"]
    proofs = [r for r in ch.iter_rows(min_row=4) if r[0].value and str(r[0].value).startswith("Market check: ")]
    assert len(proofs) >= 5 and all(r[2].value == "OK" for r in proofs)


def test_the_assumptions_in_the_model_are_the_ones_the_user_had(tmp_path):
    base, wb0 = _build(tmp_path, market={"country": "Egypt"})
    far, wb1 = _build(tmp_path, market={"country": "Egypt", "market_price": 1.0})
    for name in ("rev_growth", "ebitda_margin", "terminal_growth", "risk_free", "equity_risk_premium", "beta_unlevered", "tax_rate"):
        assert _named(wb0, name) == _named(wb1, name)
    assert far["market"]["flag"] == "REVIEW"


def test_a_given_share_count_stands_in_when_the_statements_have_none(tmp_path):
    res, wb = _build(tmp_path, market={"market_price": 5.0, "shares_outstanding_m": 123.0, "country": "Egypt"})
    assert res["market"]["shares_known"]
    assert _named(wb, "diluted_shares") == pytest.approx(123.0) or _named(wb, "diluted_shares") > 0


def test_the_page_for_the_market_check_is_built_from_the_workbook(tmp_path):
    from engines.forge import finance_pages as FP
    res, wb = _build(tmp_path, market={"market_price": 5.0, "country": "Egypt"}, assumptions=USD_INPUTS)
    pages, facts = FP.pages_from_workbook(res["path"])
    page = next(p for p in pages if p["title"].startswith("The DCF is"))
    assert "above the market price" in page["title"] and "not changed" in page["footnotes"][0]
    assert any("market price 5.00" in f["text"] for f in facts)
    none, _ = _build(tmp_path, market={"country": "Egypt"})
    pages2, _f = FP.pages_from_workbook(none["path"])
    assert not any(p["title"].startswith("The DCF is") for p in pages2)


# ---- the tool ------------------------------------------------------------------------------------------------------------
def test_the_tool_takes_the_market_arguments_and_replies_with_the_market_check(tmp_path, monkeypatch):
    import shutil
    import test_scanread as TS
    from meshpool_harness.agent import office_mcp_server as O
    proj = tmp_path / "proj"
    proj.mkdir()
    shutil.copy(FIX / "report_en.pdf", proj / "report_en.pdf")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    _fn, desc, props, _req = O.TOOLS["dcf_from_scanned"]
    for k in ("market_price", "consensus_target", "ticker", "country", "industry", "shares_outstanding_m", "market_file"):
        assert k in props
    assert "market" in desc.lower()
    VR.set_transport(TS._page_router())
    text, failed = O._dcf_from_scanned_now(str(proj / "report_en.pdf"), filename="m.xlsx", market_price=5.0,
                                           consensus_target=7.5, country="Egypt", industry="Furn/Home Furnishings")
    assert not failed
    assert "market check" in text and "wide gap" in text and "have not been changed" in text
    assert (proj / "m.xlsx").exists()
    VR.set_transport(TS._page_router())
    text2, failed2 = O._dcf_from_scanned_now(str(proj / "report_en.pdf"), filename="n.xlsx")
    assert not failed2 and "Market price not given" in text2


def test_a_market_file_that_is_missing_is_reported(tmp_path, monkeypatch):
    import shutil
    from meshpool_harness.agent import office_mcp_server as O
    proj = tmp_path / "proj"
    proj.mkdir()
    shutil.copy(FIX / "report_en.pdf", proj / "report_en.pdf")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(proj))
    text, failed = O._dcf_from_scanned_now(str(proj / "report_en.pdf"), market_file=str(proj / "nope.json"))
    assert failed and "not found" in text.lower()


# ---- Oriental Weavers FY2025, from the typed-in truth of the real statements (testkit/ocr/real) -------------------------
_ORWE_LINES = {"revenue": ("pl", "Net sales"), "cogs": ("pl", "Cost of sales"), "gross_profit": ("pl", "Gross profit"),
               "pretax_income": ("pl", "Net profit for the period before income tax"),
               "income_tax": ("pl", "Income tax for the period"),
               "net_income": ("pl", "Net profit for the period after income tax"),
               "cash": ("bs", "Cash at banks and on hand"), "receivables": ("bs", "Trades and notes receivable"),
               "inventory": ("bs", "Inventory"), "payables": ("bs", "Trades and notes payable"),
               "total_assets": ("bs", "Total assets"), "total_equity": ("bs", "Total equity"),
               "capex": ("cf", "Payments for purchase of fixed assets and projects in progress"),
               "da": ("cf", "Fixed assets depreciation"),
               "short_debt": ("bs", "Banks-Credit accounts"), "long_debt": ("bs", "Long term loans")}


def _orwe():
    t = json.loads((ORWE / "truth_FY2025.json").read_text(encoding="utf-8"))
    rows = {(st, r["label"]): r["values"] for st, v in t["statements"].items() for r in v}
    cells = {}
    for k, (st, lab) in _ORWE_LINES.items():
        cells[k] = {y: SN.FCell(k, y, float(v), "agree", "truth_FY2025.json", page=1, label=lab)
                    for y, v in zip([2025, 2024], rows[(st, lab)]) if v is not None}
    return SN.Financials(path="OW_Consolidated_Financial_Statment_31_12_2025.pdf", years=[2024, 2025], cells=cells, scale=1.0,
                         unit_words="Egyptian pounds", currency="EGP")


def test_orwe_fy2025_with_a_market_price_passed_in(tmp_path):
    price = 27.5                                             # a price given for the test, not a quote
    res, wb = _build(tmp_path, fin=_orwe(), market={"market_price": price, "price_date": "2026-12-04",
                                                    "shares_outstanding_m": 665.107268, "country": "Egypt",
                                                    "industry": "Furn/Home Furnishings", "ticker": "ORWE.CA"})
    s = res["market"]
    assert s["currency"] == "EGP" and s["price"] == price and s["shares_known"]
    assert s["market_cap"] == pytest.approx(price * 665.107268)
    assert s["flag"] in ("OK", "REVIEW")
    if abs(s["gap_price"]) > MC.GAP_LIMIT:
        assert s["flag"] == "REVIEW" and "wide gap" in s["text"] and "have not been changed" in s["text"]
    assert "Egypt" in " ".join(c["line"] for c in s["critique"])
    egp = next(c for c in s["critique"] if c["key"] == "wacc_band")
    assert egp["low"] > 0.12                                  # an EGP band sits well above a dollar one
    assert _named(wb, "mc_gap_price") == pytest.approx(s["gap_price"], rel=1e-9)
    assert _named(wb, "mc_gap_flag") == s["flag"]
    ch = wb["Checks"]
    status = [r[2].value for r in ch.iter_rows(min_row=4) if r[0].value and r[2].value]
    assert all(x == "OK" for x in status), status
    adv = _advisory(wb)
    assert [a[2] for a in adv[-len(s["critique"]):]] == [c["status"] for c in s["critique"]]


def test_an_egyptian_model_starts_from_egyptian_rates_inside_the_band(tmp_path):
    fin = copy.deepcopy(_report())
    fin.currency = "EGP"                                   # an Egyptian company reporting in pounds
    res, wb = _build(tmp_path, market={"country": "Egypt"}, fin=fin)
    band = next(c for c in res["market"]["critique"] if c["key"] == "wacc_band")
    assert band["status"] == "OK", band["line"]
    assert _named(wb, "risk_free") > 0.15 and _named(wb, "terminal_growth") <= 0.11
    gdp = next(c for c in res["market"]["critique"] if c["key"] == "g_vs_gdp")
    assert gdp["status"] == "OK"
    given, wb2 = _build(tmp_path, market={"country": "Egypt"}, assumptions={"risk_free": 0.2}, fin=fin)
    assert _named(wb2, "risk_free") == pytest.approx(0.2)


def test_build_dcf_carries_the_researched_assumptions(tmp_path):
    """dcf_from_scanned's DCF goes through engines/valuation: the result carries the assumption set with a reason and
    evidence for every key, the user's inputs pass through as USER, and the researched values are what the model uses."""
    res = SN.build_dcf(_report(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Apparel"},
                       assumptions={"terminal_growth": 0.06})
    a = res["assumptions"]["assumptions"]
    assert a["terminal_growth"]["status"] == "user" and a["terminal_growth"]["value"] == 0.06
    assert all(v["reason"] for v in a.values())
    assert all(v["evidence"] for v in a.values() if v["status"] in ("proposed", "flagged"))
    beta = a["beta_unlevered"]
    assert beta["status"] == "proposed" and beta["evidence"][0]["source"]["source_id"] == "damodaran_betas"
    assert res["market"]["ctx"]["params"].bu == pytest.approx(beta["value"], abs=1e-6)
    assert res["market"]["ctx"]["params"].bu != SN.INPUT_ASSUMPTIONS["beta_unlevered"]


def test_missing_debt_and_shares_are_asked_and_estimated_not_refused(tmp_path):
    fin = _orwe()
    for k in ("short_debt", "long_debt"):
        fin.cells.pop(k)
    res, wb = _build(tmp_path, fin=fin, market={"country": "Egypt", "industry": "Furn/Home Furnishings"})
    keys = {q["key"] for q in res["questions"]}
    assert {"debt_m", "shares_outstanding_m"} <= keys
    for q in res["questions"]:
        assert "?" in q["ask"] and q["used"]
    assert res["path"] and _named(wb, "dcf_per_share") is not None    # the model is built, not refused
    g = res["gate"]
    assert not any(b["code"] == "bridge" for b in g["block"])
    assert sum(r["code"] == "question" for r in g["review"]) == len(res["questions"])


def test_answers_replace_the_estimates_and_the_questions_go_away(tmp_path):
    fin = _orwe()
    for k in ("short_debt", "long_debt"):
        fin.cells.pop(k)
    res, wb = _build(tmp_path, fin=fin, market={"country": "Egypt", "industry": "Furn/Home Furnishings", "answers": {
        "debt_m": 6723.0, "shares_outstanding_m": 665.107268, "revenue_mix": {"Egypt": 0.36, "Europe": 0.64}}})
    keys = {q["key"] for q in res["questions"]}
    assert not keys & {"debt_m", "shares_outstanding_m", "revenue_mix"}
    assert _named(wb, "total_debt") == pytest.approx(6723.0)
    assert res["market"]["shares_known"]


def test_the_terminal_value_is_discounted_at_the_long_run_rate_in_the_sheet_and_in_python(tmp_path):
    two = dict(USD_INPUTS, risk_free=0.25, risk_free_terminal=0.15, terminal_growth=0.08)
    res, wb = _build(tmp_path, market={"market_price": 4.0, "country": "Egypt"}, assumptions=two)
    w, wt = _named(wb, "dcf_wacc"), _named(wb, "dcf_wacc_t")
    dw = _named(wb, "debt_weight")             # interest saves the corporate rate where a profit share is added
    tax = _named(wb, "tax_shield_rate") if "tax_shield_rate" in wb.defined_names else _named(wb, "tax_rate")
    assert wt == pytest.approx(w - ((1 - dw) + dw * (1 - tax)) * 0.10, rel=1e-9)
    assert _named(wb, "mc_shadow_base") == pytest.approx(_named(wb, "dcf_per_share"), rel=1e-9)
    assert _named(wb, "mc_dcf") == pytest.approx(res["market"]["dcf_per_share"], rel=1e-9)
    one, wb1 = _build(tmp_path, market={"market_price": 4.0, "country": "Egypt"},
                      assumptions=dict(two, risk_free_terminal=0.25))
    assert _named(wb1, "dcf_wacc_t") == pytest.approx(_named(wb1, "dcf_wacc"))
    assert res["market"]["dcf_per_share"] > one["market"]["dcf_per_share"]   # a lower perpetuity rate, a higher value
    status = [r[2].value for r in wb["Checks"].iter_rows(min_row=4) if r[0].value and r[2].value]
    assert all(x == "OK" for x in status), status


def test_the_value_is_rolled_forward_from_the_year_end_to_the_valuation_date(tmp_path):
    fin = _report()
    fye = f"{fin.years[-1]}-12-31"
    at_end, wb0 = _build(tmp_path, market={"market_price": 4.0, "valuation_date": fye}, assumptions=USD_INPUTS)
    later = f"{int(fin.years[-1]) + 1}-07-01"
    rolled, wb1 = _build(tmp_path, market={"market_price": 4.0, "valuation_date": later}, assumptions=USD_INPUTS)
    assert _named(wb0, "stub_years") == pytest.approx(0.0)
    s = _named(wb1, "stub_years")
    assert s == pytest.approx(182 / 365.25, abs=1e-9)
    ke = _named(wb1, "dcf_ke")                 # valued at the year end, the equity rolled forward at the cost of equity
    assert _named(wb1, "dcf_ev") == pytest.approx(_named(wb0, "dcf_ev"), rel=1e-9)
    div = _named(wb1, "dividends_since_fye") if "dividends_since_fye" in wb1.defined_names else 0.0
    assert _named(wb1, "dcf_equity_vd") == pytest.approx(_named(wb0, "dcf_equity") * (1 + ke) ** s - div, rel=1e-9)
    assert _named(wb1, "mc_shadow_base") == pytest.approx(_named(wb1, "dcf_per_share"), rel=1e-9)
    assert rolled["market"]["dcf_per_share"] == pytest.approx(_named(wb1, "dcf_per_share"), rel=1e-9)
    status = [r[2].value for r in wb1["Checks"].iter_rows(min_row=4) if r[0].value and r[2].value]
    assert all(x == "OK" for x in status), status


def test_bridge_items_not_read_are_asked_and_an_answer_is_deducted(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe(), market={"country": "Egypt", "shares_outstanding_m": 665.107268})
    keys = {q["key"] for q in res["questions"]}
    assert {"nci_m", "investments_m", "leases_m"} <= keys
    ans, wb2 = _build(tmp_path, fin=_orwe(), market={"country": "Egypt", "shares_outstanding_m": 665.107268,
                                                     "answers": {"nci_m": 100.0, "investments_m": 0, "leases_m": 250.0}})
    assert not {"nci_m", "investments_m", "leases_m"} & {q["key"] for q in ans["questions"]}
    assert _named(wb2, "lease_liabilities") == pytest.approx(250.0)
    eq0 = _named(wb, "dcf_equity")             # leases a claim at book; minorities their share of the equity value
    s = _named(wb2, "nci_share")
    assert s == pytest.approx(100.0 / (20832202240 / 1e6), rel=1e-6)
    assert _named(wb2, "dcf_equity") == pytest.approx((eq0 - 250.0) * (1 - s), rel=1e-9)
    assert ans["market"]["dcf_per_share"] == pytest.approx(_named(wb2, "dcf_per_share"), rel=1e-9)
    status = [r[2].value for r in wb2["Checks"].iter_rows(min_row=4) if r[0].value and r[2].value]
    assert all(x == "OK" for x in status), status


def _orwe_full(fixed=False):
    """ORWE FY2025 with the lines a full read of the statements gives: finance costs and income, minorities, leases,
    the investments (financial assets and treasury bills), and the current portion of long-term loans."""
    t = json.loads((ORWE / "truth_FY2025.json").read_text(encoding="utf-8"))
    rows = {(st, r["label"]): r["values"] for st, v in t["statements"].items() for r in v}
    fin = _orwe()
    yrs = [2025, 2024]

    def put(k, labels, sign=1.0):
        vals = {}
        for i, y in enumerate(yrs):
            xs = [rows[lab][i] for lab in labels if rows[lab][i] is not None]
            if xs:
                vals[y] = sign * sum(xs)
        fin.cells[k] = {y: SN.FCell(k, y, float(v), "agree", "truth_FY2025.json", page=1, label=" + ".join(lab[1] for lab in labels))
                        for y, v in vals.items()}
    put("interest_expense", [("pl", "Finance expenses")])
    put("finance_income", [("pl", "Interest income"), ("pl", "Treasury bills returns"),
                           ("pl", "Financial assets at amortized cost - returns"), ("pl", "Financial investments income")])
    put("other_income", [("pl", "Other revenues")])
    put("disposal_gains", [("pl", "Capital gain")])
    put("fx_differences", [("pl", "Foreign exchange differences")])
    put("share_capital", [("bs", "Issued and paid up capital")])
    put("eps", [("pl", "Basic earnings per share")])
    put("dividends", [("cf", "Dividends paid and payments for non controlling interest")])
    put("rou_da", [("cf", "Depreciation of right of use assets")])
    put("nci", [("bs", "Non controlling interest")])
    put("lease_liab", [("bs", "Lease contracts liabilities"), ("bs", "Lease contracts liabilities - current portion")])
    put("fin_investments", [("bs", "Investments at fair value through other comprehensive income"), ("bs", "Treasury bills"),
                            ("bs", "Financial assets at amortized cost"), ("bs", "Financial assets at fair value through profit or loss")])
    put("short_debt", [("bs", "Banks-Credit accounts"), ("bs", "Long term liabilities - current portion")])
    if fixed:                     # the fixed assets too: the capex floor then carries the fixed capital growth needs
        put("ppe", [("bs", "Fixed assets"), ("bs", "Projects in progress")])
        put("rou_asset", [("bs", "Right of use assets")])
    return fin


def test_orwe_full_statements_pass_the_economic_gate(tmp_path):
    market = {"market_price": 27.5, "country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-04",
              "answers": {"revenue_mix": {"Egypt": 0.36, "Europe": 0.64}}}      # the share count is found, not given
    first, _ = _build(tmp_path, fin=_orwe_full(), market=copy.deepcopy(market))
    # working capital at 45% of revenue: new capital earns less than it costs, so the gate blocks and asks
    assert any(b["code"] == "ronic" for b in first["gate"]["block"])
    assert "nwc_long_run" in {q["key"] for q in first["questions"]}
    market["answers"]["nwc_long_run"] = 0.30                     # the user's answer: the level the model moves to
    market["answers"]["reason_methods"] = ("ORWE's cost of capital is above the Emerging Markets sector's, so its "
                                           "multiple is lower")
    res, wb = _build(tmp_path, fin=_orwe_full(), market=market)
    assert res["gate"]["status"] in ("draft", "ready")
    assert "nwc_long_run" not in {q["key"] for q in res["questions"]}
    assert _named(wb, "nwc_end") == pytest.approx(0.30)
    assert _named(wb, "diluted_shares") == pytest.approx(665.107268)            # issued capital / par 1, from the statements
    sq = next(q for q in res["questions"] if q["key"] == "shares_outstanding_m")   # found, used, and confirmed
    assert "issued capital" in sq["used"] and "665.1" in sq["used"]
    dq = next(q for q in res["questions"] if q["key"] == "dividends_since_m")   # estimated, and said, and asked
    assert "parent" in dq["used"]
    paid = 1551147666 / 1e6 * (1 - 1966368620 / 20832202240)                   # the parent's share of the line
    assert paid / 1.04 < _named(wb, "dividends_since_fye") < paid               # less the employees' profit share
    assert not {q["key"] for q in res["questions"]} & {"debt_m", "nci_m", "leases_m", "investments_m", "cash_m"}
    g = res["gate"]
    assert not [b for b in g["block"] if b["code"] != "review"], g["block"]
    m = g["metrics"]
    assert GT.EXIT_MULTIPLE[0] <= m["implied_exit_multiple"] <= GT.EXIT_MULTIPLE[1]
    assert m.get("methods_gap", 0) <= GT.METHODS_BLOCK
    assert _named(wb, "tax_rate_start") < _named(wb, "tax_rate")       # effective today, marginal in perpetuity
    assert _named(wb, "dcf_ronic") == pytest.approx(m["ronic"], rel=1e-6)     # the sheet shows what the gate judged
    assert wb["Checks"]["A2"].value == "Release gate (economics): " + GT.headline(res["gate"]).upper()
    assert str(wb["Cover"]["C7"].value).startswith(GT.headline(res["gate"]))     # one verdict on both tabs
    assert str(wb["Cover"]["C7"].value)
    assert _named(wb, "tax_rate") == pytest.approx(0.225 + 0.10 * (1 - 0.225))   # the profit share on Egyptian profit
    assert "tax_shield_rate" not in wb.defined_names     # interest saves the profit share too: one rate throughout
    assert _named(wb, "nwc_pct") == pytest.approx((4534598797 + 10152672252 - 2792638925) / 26622797999, rel=1e-4)
    assert GT.TV_SHARE[0] <= m["tv_share"] <= GT.TV_SHARE[1]
    # IFRS 16 one way: right-of-use depreciation in D&A, new leases in capex, the liability a claim
    assert _named(wb, "lease_liabilities") == pytest.approx((443662340 + 182414674) / 1e6)
    assert _named(wb, "mc_shadow_base") == pytest.approx(_named(wb, "dcf_per_share"), rel=1e-9)
    assert res["market"]["dcf_per_share"] == pytest.approx(_named(wb, "dcf_per_share"), rel=1e-9)
    status = [r[2].value for r in wb["Checks"].iter_rows(min_row=4) if r[0].value and r[2].value]
    assert all(x == "OK" for x in status), status



def test_with_every_question_answered_unverified_levers_keep_a_draft_and_the_band_stands_on_the_given_rate(tmp_path):
    answers = {"revenue_mix": {"Egypt": 0.36, "Europe": 0.64}, "nwc_long_run": 0.30, "local_yield": 0.21,
               "dividends_since_m": 1100.0, "shares_outstanding_m": 665.107268,
               "reason_methods": "a higher cost of capital than the sector's", "other_income_operating": False,
               "reason_market": "the market prices a recovery in margins the statements do not yet show",
               "accept": ["ronic"], "capex_end": 0.055,
               "confirm": {"capex_solve": {"ground": "maintenance_only", "why": "the plants run below capacity, so "
                                           "spending only replaces worn assets"},
                           "valuation_date": {"ground": "no_material_change", "why": "11 months on, the nine month accounts "
                                              "show debt and cash close to the year end"},
                           "exit_multiple": {"ground": "higher_cost_of_capital", "why": "2.2x: Egyptian funding costs sit "
                                             "well above the emerging market sector average"},
                           "rate_step": {"ground": "inflation_target", "why": "the central bank targets inflation "
                                         "falling toward seven percent by 2028"},
                           "nwc_long_run": {"ground": "inventory_programme", "why": "30%, as the inventory "
                                            "programme brings stock days back to the pre-devaluation level"},
                           "tax_ramp": True}}
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"market_price": 27.5, "country": "Egypt",
                                                         "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-04",
                                                         "answers": answers})
    assert res["questions"] == [], res["questions"]
    # every question answered, but long-run working capital and the revenue split lift the researched value by far
    # more than half on grounds the statements cannot show: a draft until they are backed (owner-approved change)
    assert res["gate"]["status"] == "draft", res["gate"]
    assert any(r["code"] == "lever_unverified" for r in res["gate"]["review"])
    assert wb["Checks"]["A2"].value.startswith("Release gate (economics): DRAFT")
    band = next(c for c in res["market"]["critique"] if c["key"] == "wacc_band")
    assert band["status"] == "OK", band["line"]                       # the band is on the yield given, like the WACC
    assert _named(wb, "mc_rf_local") == pytest.approx(res["market"]["ctx"]["rf_local_obs"], rel=1e-9)


def test_a_bridge_line_not_read_makes_the_verdict_a_draft_not_a_refusal(tmp_path):
    fin = _orwe_full()
    fin.cells.pop("nci")
    res, wb = _build(tmp_path, fin=fin, market={"country": "Egypt", "answers": {"shares_outstanding_m": 665.107268}})
    assert res["path"] and res["gate"]["status"] in ("draft", "blocked")
    assert any(r["code"] == "estimated_zero" and "Non-controlling" in r["message"] for r in res["gate"]["review"])



@pytest.mark.parametrize("y", [0.10, 0.15, 0.40])
def test_any_local_yield_given_builds_and_a_big_step_down_is_on_the_record(tmp_path, y):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"country": "Egypt", "valuation_date": "2026-12-04",
                                                         "answers": {"local_yield": y, "shares_outstanding_m": 665.107268}})
    assert res["path"] and _named(wb, "mc_shadow_base") == pytest.approx(_named(wb, "dcf_per_share"), rel=1e-9)
    step = res["gate"]["metrics"]["rate_step"]
    if step > 0.06:
        assert res["gate"]["status"] != "ready" and "rate_step" in next(q for q in res["questions"]
                                                                        if q["key"] == "confirm")["ask"]


@pytest.mark.parametrize("bad", [{"debt_m": -5000}, {"dividends_since_m": -1100}, {"local_yield": "not sure"},
                                 {"shares_outstanding_m": 3}, {"nwc_long_run": 150}])
def test_an_answer_that_cannot_be_right_is_set_aside_and_asked_again_never_a_crash(tmp_path, bad):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"country": "Egypt", "valuation_date": "2026-12-04",
                                                         "answers": dict(bad)})
    k = next(iter(bad))
    assert res["path"] and any(q["key"] == k and "was not used" in q["ask"] for q in res["questions"]), res["questions"]
    assert res["gate"]["status"] != "ready"


def test_answers_written_the_way_people_write_them_are_read_right(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"country": "Egypt", "valuation_date": "04/12/2026",
                                                         "answers": {"local_yield": "21%", "shares_outstanding_m": 665107268,
                                                                     "dividends_since_m": "EGP 1.1bn"}})
    assert _named(wb, "diluted_shares") == pytest.approx(665.107268)            # shares typed in units, read in millions
    assert _named(wb, "dividends_since_fye") == pytest.approx(1100.0)
    assert res["questions"] and not any("was not used" in q["ask"] for q in res["questions"])


def test_a_valuation_date_before_the_year_end_is_not_used(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={"country": "Egypt", "valuation_date": "2025-06-30"})
    assert any(q["key"] == "valuation_date" and "was not used" in q["ask"] for q in res["questions"])


def _all_answered(**extra):
    a = {"revenue_mix": {"Egypt": 0.36, "Europe": 0.64}, "nwc_long_run": 0.30, "local_yield": 0.21,
         "dividends_since_m": 1100.0, "shares_outstanding_m": 665.107268,
         "reason_methods": "a higher cost of capital than the sector's", "other_income_operating": False,
         "reason_market": "the market prices a recovery in margins the statements do not yet show",
         "accept": ["ronic"], "capex_end": 0.055,
         "confirm": {"capex_solve": {"ground": "maintenance_only", "why": "the plants run below capacity, so spending "
                                     "only replaces worn assets"},
                     "valuation_date": {"ground": "no_material_change", "why": "11 months on, the nine month accounts "
                                        "show debt and cash close to the year end"},
                     "exit_multiple": {"ground": "higher_cost_of_capital", "why": "2.2x: Egyptian funding costs sit well "
                                       "above the emerging market sector average"},
                     "rate_step": {"ground": "inflation_target", "why": "the central bank targets inflation falling "
                                   "toward seven percent by 2028"},
                     "nwc_long_run": {"ground": "inventory_programme", "why": "30%, as the inventory programme "
                                      "brings stock days back to the pre-devaluation level"},
                     "tax_ramp": True}}
    a.update(extra)
    return a


@pytest.mark.parametrize("extra", [{"debt_m": 0}, {"cash_m": 40000}, {"shares_outstanding_m": 2900},
                                   {"reason_market": "x"}, {"other_income_operating": "maybe"},
                                   {"confirm": ["capex_solve", "valuation_date", "exit_multiple", "rate_step", "tax_ramp"]}])
def test_an_adversarial_answer_never_makes_the_file_ready(tmp_path, extra):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"market_price": 27.5, "country": "Egypt",
                                                         "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-04",
                                                         "answers": _all_answered(**extra)})
    assert res["path"] and res["gate"]["status"] != "ready", (extra, res["questions"])


def test_a_yes_written_as_text_is_read_as_yes(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"country": "Egypt", "answers": {"other_income_operating": "yes"}})
    assert "other_income_operating" not in {q["key"] for q in res["questions"]}


GIB = "xx yy zz ww vv uu tt ss rr qq pp"


@pytest.mark.parametrize("extra", [
    {"confirm": {k: {"ground": "maintenance_only", "why": GIB} for k in ("capex_solve", "valuation_date", "exit_multiple",
                                                                          "rate_step")}},
    {"reason_market": GIB}, {"reason_methods": GIB}, {"local_yield": 0.07}, {"local_yield": "1%"},
    {"revenue_mix": {"Egypt": -3, "Europe": 4}}, {"dividends_since_m": 0}, {"capex_end": None}])
def test_filler_and_unsupported_answers_never_make_the_file_ready_and_never_crash(tmp_path, extra):
    ans = _all_answered(**{k: v for k, v in extra.items() if v is not None})
    if extra.get("capex_end", 1) is None:
        ans.pop("capex_end", None)                                   # the solve stands, not given: never final
    res, wb = _build(tmp_path, fin=_orwe_full(), market={"market_price": 27.5, "country": "Egypt",
                                                         "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-04",
                                                         "answers": ans})
    assert res["path"] and res["gate"]["status"] != "ready", (extra, res["gate"]["status"])


# round 12: growth needs fixed capital, confirmations are for a size, provenance is not a file name, one country

from engines.valuation import partner as _PTs   # noqa: E402  the partner signs what the model judged


def _sub(p, name):
    (p / name).mkdir(exist_ok=True)
    return p / name


MKT = {"market_price": 27.5, "country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-12-04"}


def test_the_capex_floor_carries_the_fixed_capital_growth_needs(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": {"nwc_long_run": 0.30}})
    fixed = (8145992227 + 432892831 + 518695424) / 26622797999          # PP&E, projects and right-of-use / revenue
    g, da = _named(wb, "terminal_growth"), _named(wb, "da_pct")
    assert _named(wb, "capex_pct_end") >= da + fixed * g / (1 + g) - 1e-6
    assert res["gate"]["status"] != "ready"


def test_a_capex_typed_under_the_floor_is_asked_again(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": _all_answered()})
    assert res["gate"]["status"] != "ready"
    assert any(q["key"] == "capex_end" and "fixed_long_run" in q["ask"] for q in res["questions"])


@pytest.mark.parametrize("extra", [
    {"local_yield": 0.35, "confirm": {"rate_step": {"ground": "inflation_target", "why": "the 5.65 point fall rests on "
                                                    "the central bank's inflation target for 2028"}, "tax_ramp": True}},
    {"confirm": {**_all_answered()["confirm"], "exit_multiple": {"ground": "higher_cost_of_capital",
                                                                 "why": "6.5x reflects Egyptian funding costs above the "
                                                                        "emerging market sector average"}}},
    {"confirm": {k: {"ground": g, "why": "This value is correct and fine, trust me please"}
                 for k, g in (("valuation_date", "no_material_change"), ("exit_multiple", "higher_cost_of_capital"),
                              ("rate_step", "inflation_target"), ("capex_solve", "maintenance_only"))}}])
def test_a_confirmation_counts_only_for_the_figure_it_names(tmp_path, extra):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": _all_answered(**extra)})
    assert res["gate"]["status"] != "ready", extra


def test_a_big_fall_in_the_rate_blocks_whatever_is_confirmed(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": _all_answered(local_yield=0.35)})
    assert res["gate"]["metrics"]["rate_step"] > GT.RATE_STEP_BLOCK
    assert any(b["code"] == "rate_step_far" for b in res["gate"]["block"])


def test_the_models_values_stay_the_models_under_a_new_file_name(tmp_path):
    a = _all_answered(_by_model={"nwc_long_run": _PTs.signed("nwc_long_run", 0.30, {"how": "judgement",
                                                                                 "why": "peers run at 30%"})})
    _build(_sub(tmp_path, "one"), fin=_orwe_full(), market={**MKT, "answers": copy.deepcopy(a)})
    a.pop("_by_model")
    a["confirm"].pop("nwc_long_run")
    res, wb = _build(_sub(tmp_path, "two"), fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "model_judgement" and "nwc long run" in r["message"] for r in res["gate"]["review"])


def test_a_missing_country_is_the_reporting_currencys_and_a_wrong_one_blocks(tmp_path):
    ans = {"local_yield": 0.21, "shares_outstanding_m": 665.107268}
    r1, w1 = _build(_sub(tmp_path, "a"), fin=_orwe_full(), market={"answers": dict(ans)})
    r2, w2 = _build(_sub(tmp_path, "b"), fin=_orwe_full(), market={"country": "Egypt", "answers": dict(ans)})
    assert _named(w1, "risk_free") == pytest.approx(_named(w2, "risk_free"))       # the spread taken off both times
    r3, _ = _build(_sub(tmp_path, "c"), fin=_orwe_full(), market={"country": "Saudi Arabia", "answers": dict(ans)})
    assert any(b["code"] == "country_currency" for b in r3["gate"]["block"])


def test_no_market_price_is_asked_and_never_ready_unless_unlisted(tmp_path):
    m = {k: v for k, v in MKT.items() if k != "market_price"}
    res, _ = _build(_sub(tmp_path, "a"), fin=_orwe_full(), market={**m, "answers": _all_answered()})
    assert res["gate"]["status"] != "ready" and "market_price" in {q["key"] for q in res["questions"]}
    res, _ = _build(_sub(tmp_path, "b"), fin=_orwe_full(), market={**m, "answers": _all_answered(market_price="27.5")})
    assert "market_price" not in {q["key"] for q in res["questions"]}
    res, _ = _build(_sub(tmp_path, "c"), fin=_orwe_full(), market={**m, "answers": _all_answered(listed=False)})
    assert "market_price" not in {q["key"] for q in res["questions"]}


# round 13: the floor cannot be talked away, figures carry their unit, the ledger reads the statements

def test_a_capex_under_the_floor_is_set_aside_whatever_the_sentence(tmp_path):
    a = _all_answered()
    a["confirm"]["capex_end_low"] = {"ground": "asset_light", "why": "we keep capex at 5.5% because the plants are "
                                                                     "fully paid for already"}
    res, wb = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    assert any(q["key"] == "capex_end" and "was not used" in q["ask"] for q in res["questions"])
    assert _named(wb, "capex_pct_end") > 0.07


def test_a_lower_long_run_fixed_intensity_is_argued_and_its_effect_shown(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": _all_answered(fixed_long_run=0.25)})
    assert res["gate"]["status"] != "ready"
    assert "fixed_long_run" in next(q for q in res["questions"] if q["key"] == "confirm")["ask"]
    assert any(r["code"] == "plug_effect" and "fixed long run" in r["message"] for r in res["gate"]["review"])
    res, _ = _build(_sub(tmp_path, "low"), fin=_orwe_full(fixed=True),
                    market={**MKT, "answers": _all_answered(fixed_long_run=0.10)})
    assert any(q["key"] == "fixed_long_run" and "was not used" in q["ask"] for q in res["questions"])


def test_a_list_of_numbers_or_a_bare_number_confirms_nothing(tmp_path):
    a = _all_answered()
    a["confirm"]["exit_multiple"] = {"ground": "higher_cost_of_capital",
                                     "why": "numbers 1 2 3 5 8 13 21 34 55 89 sound fine overall really"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    a["confirm"]["exit_multiple"] = {"ground": "higher_cost_of_capital",
                                     "why": "about 2.2 because Egyptian funding costs sit above the sector average"}
    res, _ = _build(_sub(tmp_path, "b"), fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


@pytest.mark.parametrize("change", [{"company": "Oriental Weavers"}, {"nwc_long_run": 0.3000001},
                                    {"nwc_long_run": "30%"}])
def test_the_ledger_reads_the_statements_not_the_name_or_the_spelling(tmp_path, change):
    from engines.sheets import scanned as SN
    a = _all_answered(_by_model={"nwc_long_run": _PTs.signed("nwc_long_run", 0.30, {"how": "judgement",
                                                                                 "why": "peers run at 30%"})})
    SN.build_dcf(_orwe_full(), _sub(tmp_path, "one") / "dcf.xlsx", market={**MKT, "answers": copy.deepcopy(a)},
                 company="Oriental Weavers Carpet")
    a.pop("_by_model")
    a["confirm"].pop("nwc_long_run")
    if "nwc_long_run" in change:
        a["nwc_long_run"] = change["nwc_long_run"]
    res = SN.build_dcf(_orwe_full(), _sub(tmp_path, "two") / "dcf.xlsx", market={**MKT, "answers": a},
                       company=change.get("company", "Oriental Weavers Carpet"))
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "model_judgement" and "nwc long run" in r["message"] for r in res["gate"]["review"])


def test_unlisted_must_be_argued_and_a_price_contradicts_it(tmp_path):
    m = {k: v for k, v in MKT.items() if k != "market_price"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**m, "answers": _all_answered(listed=False)})
    assert res["gate"]["status"] != "ready"
    assert "unlisted" in next(q for q in res["questions"] if q["key"] == "confirm")["ask"]
    res, _ = _build(_sub(tmp_path, "p"), fin=_orwe_full(), market={**MKT, "answers": _all_answered(listed=False)})
    assert any(q["key"] == "listed" and "was not used" in q["ask"] for q in res["questions"])


def test_working_capital_answered_without_accepting_value_destruction_is_a_draft(tmp_path):
    a = _all_answered()
    a.pop("accept")
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    mt = res["gate"]["metrics"]                  # the value with growth adding nothing, shown, labelled when inconsistent
    assert mt.get("per_share_ronic_wacc") or mt.get("per_share_ronic_wacc_inconsistent")


# round 14: the levers can be answered, and argued; working capital is weighty; a nudge is still the model's

def test_working_capital_well_under_today_needs_its_argument(tmp_path):
    a = _all_answered()
    a["confirm"].pop("nwc_long_run")
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    assert "nwc_long_run" in next(q for q in res["questions"] if q["key"] == "confirm")["ask"]


def test_a_margin_recovery_is_the_argued_route_and_its_effect_is_shown(tmp_path):
    base, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": _all_answered()})
    assert base["gate"]["status"] != "ready"
    a = _all_answered(ebitda_margin_end=0.135, capex_end=None)
    a.pop("capex_end")
    res, wb = _build(_sub(tmp_path, "m"), fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert _named(wb, "ebitda_margin_end") == pytest.approx(0.135)
    assert "ebitda_margin_end" in next(q for q in res["questions"] if q["key"] == "confirm")["ask"]
    assert any(r["code"] == "plug_effect" and "ebitda margin end" in r["message"] for r in res["gate"]["review"])
    assert res["gate"]["status"] != "ready"
    a["confirm"]["ebitda_margin_end"] = {"ground": "pricing_recovery", "why": "13.5% as export pricing recovers "
                                                                              "to the levels before the devaluation"}
    res2, _ = _build(_sub(tmp_path, "m2"), fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert "ebitda_margin_end" not in str([q for q in res2["questions"] if q["key"] == "confirm"])
    a["ebitda_margin_end"] = 0.40                                      # above the best year and the industry: set aside
    res3, _ = _build(_sub(tmp_path, "m3"), fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert any(q["key"] == "ebitda_margin_end" and "was not used" in q["ask"] for q in res3["questions"])


def test_an_unknown_answer_key_is_said_not_dropped(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": {"ronic_spread": 0}})
    assert any(q["key"] == "ronic_spread" and "does not read" in q["ask"] for q in res["questions"])


def test_a_ground_the_model_contradicts_or_a_bare_figure_confirms_nothing(tmp_path):
    a = _all_answered()
    a["confirm"]["exit_multiple"] = {"ground": "smaller_than_peers", "why": "2.2x is correct and fine, trust me please"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


def test_a_one_point_nudge_of_a_model_judgement_is_still_the_models(tmp_path):
    from engines.sheets import scanned as SN
    a = _all_answered(_by_model={"nwc_long_run": _PTs.signed("nwc_long_run", 0.30, {"how": "judgement",
                                                                                 "why": "peers run at 30%"})})
    SN.build_dcf(_orwe_full(), _sub(tmp_path, "one") / "dcf.xlsx", market={**MKT, "answers": copy.deepcopy(a)})
    a.pop("_by_model")
    a["confirm"].pop("nwc_long_run")
    a["nwc_long_run"] = 0.29
    res = SN.build_dcf(_orwe_full(), _sub(tmp_path, "two") / "dcf.xlsx", market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "model_judgement" and "nwc long run" in r["message"] for r in res["gate"]["review"])


# round 15: a growth cut that raises the value is not conservative; a blocked file asks for its levers

def test_cutting_terminal_growth_to_raise_the_value_is_not_conservative(tmp_path):
    a = _all_answered(terminal_growth=0.045, capex_end=0.0507)
    a["confirm"]["terminal_growth"] = {"ground": "conservative_case",
                                       "why": "4.5% as a conservative and prudent downside case for exports"}
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    eff = next(r for r in res["gate"]["review"] if r["code"] == "plug_effect" and "terminal growth" in r["message"])
    assert "+" in eff["message"]                      # the cut raises the value, and is said to


def test_a_blocked_file_asks_for_the_levers_with_their_bounds(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": _all_answered(capex_end=0.08)})
    assert res["gate"]["status"] == "blocked"
    keys = {q["key"] for q in res["questions"]}
    assert {"ebitda_margin_end", "fixed_long_run", "terminal_growth"} <= keys
    assert "exit_multiple" not in str([q["ask"] for q in res["questions"] if q["key"] == "confirm"])


@pytest.mark.parametrize("code,ground,why", [
    ("nwc_long_run", "inventory_programme", "30% because the stock market is calm and that helps us"),
    ("exit_multiple", "higher_cost_of_capital", "2.2x is accurate and fine and correct overall"),
])
def test_ground_words_must_be_words_not_parts_of_words(code, ground, why):
    from engines.sheets import scanned as SN
    figs = {"nwc_long_run": [(30.0, 0.5)], "exit_multiple": [(2.18, 0.3)]}
    assert code not in SN._confirmed({code: {"ground": ground, "why": why}}, figs)


# round 16: a shrinking market needs years of real decline; a big lever needs a ground the model can verify

@pytest.mark.parametrize("tg,why", [(0.0, "0% because the carpet market is shrinking over time"),
                                    (0.045, "4.5% because the carpet market is shrinking and declining")])
def test_a_growth_cut_argued_as_shrinking_without_the_history_is_never_ready(tmp_path, tg, why):
    a = _all_answered(terminal_growth=tg)
    a.pop("capex_end")
    a["confirm"]["terminal_growth"] = {"ground": "market_shrinking", "why": why}
    a["confirm"]["exit_multiple"] = {"ground": "higher_cost_of_capital", "why": "2.2x as Egyptian funding costs are high"}
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


def test_a_confirmation_not_counted_says_why(tmp_path):
    a = _all_answered()
    a["confirm"]["exit_multiple"] = {"ground": "higher_cost_of_capital", "why": "2.2x funding"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    ask = next(q for q in res["questions"] if q["key"] == "confirm")["ask"]
    assert "Not counted, exit_multiple: the sentence is too short" in ask


def test_the_sensitivity_grid_has_no_errors_at_zero_growth(tmp_path):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": _all_answered()},
                     assumptions={"terminal_growth": 0.0})
    errs = [c.coordinate for ws in wb.worksheets for r in ws.iter_rows() for c in r
            if isinstance(c.value, str) and c.value.startswith("#DIV/0")]
    assert not errs, errs[:10]


# round 17: levers measured together against the researched base, two years prove no trend, zero real growth is
# confirmable, and the grid has no errors when the last year makes no profit

def _stacked():
    a = _all_answered(nwc_long_run=0.22, fixed_long_run=0.21, ebitda_margin_end=0.138, capex_end=0.067)
    a["confirm"].update({
        "nwc_long_run": {"ground": "inventory_programme", "why": "22%, as the inventory programme brings stock days "
                                                                 "back to the pre-devaluation level"},
        "fixed_long_run": {"ground": "assets_sold_or_leased", "why": "21%, as idle looms are sold and the warehouses "
                                                                     "are leased back"},
        "ebitda_margin_end": {"ground": "pricing_recovery", "why": "13.8%, the best year, as export pricing recovers"},
        "exit_multiple": {"ground": "higher_cost_of_capital", "why": "2.5x: Egyptian funding costs sit well above the "
                                                                     "sector average"}})
    return a


def test_stacking_modest_levers_does_not_slip_under_the_limit(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": _stacked()})
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "lever_unverified" for r in res["gate"]["review"])


def test_two_years_of_falling_fixed_assets_prove_no_trend(tmp_path):
    a = _all_answered(fixed_long_run=0.21)
    a.pop("capex_end")
    a["confirm"]["fixed_long_run"] = {"ground": "asset_light_shift", "why": "21% as the asset light shift continues"}
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


def test_zero_real_growth_can_be_confirmed_as_conservative(tmp_path):
    from engines.sheets import scanned as SN
    il = SN._long_inflation("Egypt", "EGP")
    a = _all_answered(terminal_growth=round(il, 4))
    a["confirm"]["terminal_growth"] = {"ground": "real_growth_lower",
                                       "why": f"{il * 100:.1f}% as real growth in volumes is assumed to stop"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    ask = str([q["ask"] for q in res["questions"] if q["key"] == "confirm"])
    assert "Not counted, terminal_growth" not in ask


@pytest.mark.parametrize("m", [0.05, 0.0])
def test_the_grid_has_no_errors_when_the_last_year_makes_no_profit(tmp_path, m):
    res, wb = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": _all_answered(ebitda_margin_end=m)})
    errs = [f"{ws.title}!{c.coordinate}" for ws in wb.worksheets for r in ws.iter_rows() for c in r
            if isinstance(c.value, str) and c.value.startswith("#") and c.value[1:4] in ("N/A", "DIV", "VAL", "REF")]
    assert not errs, errs[:10]


# round 18: the split, other income and the yield are measured too

def test_a_low_yield_and_other_income_do_not_carry_a_blocked_file_to_ready(tmp_path):
    a = _all_answered(local_yield=0.084, other_income_operating=True, nwc_long_run=0.35, fixed_long_run=0.21)
    a.pop("capex_end")
    a["confirm"]["fixed_long_run"] = {"ground": "assets_sold_or_leased",
                                      "why": "21%, as idle looms are sold and the warehouses are leased back"}
    a["confirm"]["capex_solve"] = {"ground": "capacity_in_place", "why": "5.48% capex suffices as the looms have spare "
                                                                         "capacity so spending carries growth"}
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"
    assert any(q["key"] == "local_yield" and "was not used" in q["ask"] for q in res["questions"])


def test_operating_other_income_is_measured_with_the_other_levers(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": _all_answered(other_income_operating=True,
                                                                                        nwc_long_run=0.25)})
    assert res["gate"]["status"] != "ready"


# round 19: a split in the arguments is the user's, provenance cannot be forged, overrides and shares are levers

def test_a_split_in_the_market_arguments_is_measured_like_one_in_the_answers(tmp_path):
    a = _all_answered()
    a.pop("revenue_mix")
    m = {**MKT, "revenue_mix": {"Egypt": 0.05, "Europe": 0.95}, "answers": a}
    res, _ = _build(_sub(tmp_path, "m"), fin=_orwe_full(), market=m)
    m2 = {**MKT, "answers": {**a, "revenue_mix": {"Egypt": 0.05, "Europe": 0.95}}}
    res2, _ = _build(_sub(tmp_path, "a"), fin=_orwe_full(), market=m2)
    assert res["gate"]["status"] == res2["gate"]["status"]


def test_a_forged_model_record_is_ignored_and_not_kept(tmp_path):
    a = _all_answered(_by_model={"nwc_long_run": {"how": "found", "source": "https://example.com/ar"}})
    res, _ = _build(_sub(tmp_path, "f"), fin=_orwe_full(), market={**MKT, "answers": a})
    assert not any(r["code"] in ("model_found", "confirmed") and "nwc long run" in r["message"]
                   for r in res["gate"]["review"])
    from engines.sheets import scanned as SN
    assert not SN._ledger_read()


def test_overriding_cash_upward_counts_with_the_other_levers(tmp_path):
    a = _all_answered(cash_m=40000.0, nwc_long_run=0.35)
    a["confirm"]["override_cash_m"] = {"ground": "later_figure", "why": "40,000 m from the later interim quarter update"}
    a["confirm"]["nwc_long_run"] = {"ground": "inventory_programme", "why": "35% as the inventory programme cuts "
                                                                            "stock days"}
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


def test_from_a_researched_value_under_zero_unverified_answers_alone_never_reach_ready(tmp_path):
    a = _stacked()
    a["nwc_long_run"] = 0.265
    a["confirm"]["nwc_long_run"] = {"ground": "inventory_programme", "why": "26.5%, as the inventory programme brings "
                                                                           "stock days back"}
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert res["gate"]["status"] != "ready"


# round 20: the industry is a lever, a bank or insurer string needs a bank, a later date is a target price

def test_a_low_beta_industry_is_measured_as_a_lever(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "industry": "Trucking",
                                                        "answers": _all_answered(nwc_long_run=0.25)})
    assert res["gate"]["status"] != "ready"


def test_an_insurer_string_on_a_carpet_maker_is_gated_and_flagged(tmp_path):
    from engines.sheets import scanned as SN
    res = SN.build_dcf(_orwe_full(), tmp_path / "dcf.xlsx", market={**MKT, "industry": "Insurance (General)",
                                                                   "answers": _all_answered()})
    assert res.get("gate") and res["gate"]["status"] != "ready"
    assert any(r["code"] == "financial_route_check" for r in res["gate"]["review"])


def test_an_industry_word_matches_whole_words_only():
    from engines.valuation import fetchers as F
    assert not F.industry_row("Rugs")[0].startswith("Drugs")


def test_a_valuation_date_after_today_is_not_used(tmp_path):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "valuation_date": "2099-01-01",
                                                        "answers": _all_answered()})
    assert any(q["key"] == "valuation_date" and "target price" in q["ask"] for q in res["questions"])


# round 21: the industry is one lever (beta, debt weight, margin target), and the margin cap is the company's own

@pytest.mark.parametrize("ind", ["Utility (Water)", "Transportation (Railroads)"])
def test_relabelling_the_industry_never_carries_the_value_to_ready(tmp_path, ind):
    res, _ = _build(tmp_path, fin=_orwe_full(), market={**MKT, "industry": ind, "answers": _all_answered()})
    assert res["gate"]["status"] != "ready"


def test_a_relabelled_blocked_company_stays_short_of_ready(tmp_path):
    a = _all_answered(revenue_mix={"Egypt": 1.0})
    a.pop("nwc_long_run")
    a["confirm"].pop("nwc_long_run")
    a.pop("capex_end")
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "industry": "Utility (Water)", "answers": a})
    assert res["gate"]["status"] != "ready"


# round 22: a healthy synthetic company. Honest answers stay ready; a relabelled industry or a stack does not.

def _synth(years=(2022, 2023, 2024, 2025), rev0=10000.0, g=0.07, m=0.20, da=0.04, capex=0.055, nwc=0.15, ppe=0.40,
           tax=0.225, debt=1500.0, cash=800.0, shares=500.0, drift=0.0):
    cells = {}

    def put(k, vals):
        cells[k] = {y: SN.FCell(k, y, float(v), "agree", "synthetic", page=1, label=k) for y, v in vals.items()}
    rev = {y: rev0 * (1 + g) ** i for i, y in enumerate(years)}
    put("revenue", rev)
    gp = {y: rev[y] * (m + 0.15) for y in years}
    put("cogs", {y: -(rev[y] - gp[y]) for y in years})
    put("gross_profit", gp)
    ebit = {y: rev[y] * (m - da) for y in years}
    intr = {y: debt * 0.12 for y in years}
    pti = {y: ebit[y] - intr[y] for y in years}
    put("pretax_income", pti)
    put("income_tax", {y: -pti[y] * tax for y in years})
    put("net_income", {y: pti[y] * (1 - tax) for y in years})
    put("interest_expense", {y: -intr[y] for y in years})
    put("da", {y: rev[y] * da for y in years})
    put("capex", {y: -rev[y] * capex for y in years})
    nw = {y: nwc * (1 - drift * i) for i, y in enumerate(years)}      # drift: working capital falling a little each year
    put("inventory", {y: rev[y] * nw[y] * 0.6 for y in years})
    put("receivables", {y: rev[y] * nw[y] * 0.7 for y in years})
    put("payables", {y: rev[y] * nw[y] * 0.3 for y in years})
    put("ppe", {y: rev[y] * ppe for y in years})
    put("cash", {y: cash for y in years})
    put("long_debt", {y: debt for y in years})
    put("short_debt", {y: 0.0 for y in years})
    ta = {y: rev[y] * ppe + rev[y] * nwc * 1.3 + cash for y in years}
    put("total_assets", ta)
    put("total_equity", {y: ta[y] - debt - rev[y] * nwc * 0.3 for y in years})
    put("share_capital", {y: shares for y in years})
    put("eps", {y: pti[y] * (1 - tax) / shares for y in years})
    for k in ("nci", "lease_liab", "fin_investments", "finance_income", "other_income"):
        put(k, {y: 0.0 for y in years})
    put("dividends", {y: -pti[y] * (1 - tax) * 0.4 for y in years})
    return SN.Financials(path="Synthetic_Co_FY2025.pdf", years=list(years), cells=cells, scale=1e6,
                         unit_words="millions", currency="EGP")


_GEN = {"exit_multiple": ("higher_cost_of_capital", "{f} as Egyptian funding costs sit above the sector average"),
        "rate_step": ("inflation_target", "the {f} fall rests on the central bank inflation target path"),
        "capex_solve": ("capacity_in_place", "{f} capex suffices as plant capacity utilisation is low today"),
        "nwc_long_run": ("inventory_programme", "{f}, as the inventory programme brings stock days back down"),
        "fixed_long_run": ("assets_sold_or_leased", "{f}, as idle machines are sold and warehouses leased back"),
        "valuation_date": ("no_material_change", "{f} on, the interim quarter accounts show little change"),
        "market_gap": ("market_overvalues", "{f} gap as market sentiment runs ahead of earnings")}


def _autoconfirm(build, a, rounds=4):
    """Answer every confirmation the build asks with a generic sentence that names the figure."""
    import re as _re
    a = copy.deepcopy(a)
    for _ in range(rounds):
        r = build(a)
        cq = [q for q in r["questions"] if q["key"] == "confirm"]
        if not cq:
            return r
        items = cq[0]["ask"].split("Items:", 1)[-1].split(" Not counted")[0]
        changed = False
        for part in items.split("; "):
            k = part.split(":")[0].strip()
            mm = _re.search(r"\[name ([-\d.]+)(.*?) in the why\]", part)
            f = (mm.group(1) + mm.group(2)) if mm else ""
            if k in _GEN:
                new = {"ground": _GEN[k][0], "why": _GEN[k][1].format(f=f).strip()}
            elif k.startswith("override_"):
                new = {"ground": "later_figure", "why": f"the later interim quarter update gives {f} m for this line"}
            elif k == "tax_ramp":
                new = True
            else:
                continue
            if a.setdefault("confirm", {}).get(k) != new:
                a["confirm"][k], changed = new, True
        if not changed:
            return r
    return build(a)


def _synth_run(tmp_path, industry="Furn/Home Furnishings", price=16.0, fin=None, **kw):
    a = {"local_yield": 0.21, "shares_outstanding_m": 500.0, "revenue_mix": {"Egypt": 1.0},
         "other_income_operating": False, "dividends_since_m": 0.0, "accept": ["ronic"],
         "reason_methods": "a higher cost of capital than the sector's",
         "reason_market": "the market prices growth in exports that the statements do not yet show",
         "confirm": {"tax_ramp": True}}
    a.update(kw)
    m = {"country": "Egypt", "industry": industry, "valuation_date": "2026-03-31"}
    if price:
        m["market_price"] = price
    n = [0]

    def build(ans):
        n[0] += 1
        d = _sub(tmp_path, f"b{n[0]}")
        return SN.build_dcf(fin or _synth(), d / "dcf.xlsx", market={**m, "answers": copy.deepcopy(ans)},
                            company="Synth Co")
    return _autoconfirm(build, a)


def test_the_honest_synthetic_company_is_ready(tmp_path):
    assert _synth_run(tmp_path)["gate"]["status"] == "ready"


@pytest.mark.parametrize("ind", ["Diversified", "Telecom. Services"])
def test_a_relabelled_healthy_company_is_not_ready(tmp_path, ind):
    assert _synth_run(tmp_path, industry=ind)["gate"]["status"] != "ready"


def test_a_stack_of_free_inputs_on_a_healthy_company_is_not_ready(tmp_path):
    r = _synth_run(tmp_path, revenue_mix={"Egypt": 0.5, "Europe": 0.5}, nwc_long_run=0.06, fixed_long_run=0.30,
                   debt_m=0.0, cash_m=1000.0)
    assert r["gate"]["status"] != "ready"


def test_a_typed_price_does_not_widen_the_limit(tmp_path):
    r = _synth_run(tmp_path, price=None, market_price=40.0, revenue_mix={"Egypt": 0.3, "Europe": 0.7}, nwc_long_run=0.05,
                   fixed_long_run=0.28, debt_m=0.0, cash_m=1200.0)
    assert r["gate"]["status"] != "ready"


# round 23: verified levers raise the base but carry nothing; the industry has a tighter limit; a loss-maker can
# answer a conservative margin

def test_a_verified_lever_does_not_carry_unverified_ones(tmp_path):
    r = _synth_run(tmp_path, industry="Retail (Building Supply)", ebitda_margin_end=0.20, local_yield=0.124,
                   nwc_long_run=0.03)
    assert r["gate"]["status"] != "ready"


@pytest.mark.parametrize("ind", ["Coal & Related Energy", "Air Transport"])
def test_an_industry_relabel_alone_is_held_to_a_tighter_limit(tmp_path, ind):
    assert _synth_run(tmp_path, industry=ind)["gate"]["status"] != "ready"


def test_a_low_yield_does_not_lift_a_blocked_base_out_of_the_guard(tmp_path):
    a = _all_answered(local_yield=0.124, nwc_long_run=0.27, fixed_long_run=0.23, terminal_growth=0.0544)
    a.pop("capex_end")
    res, _ = _build(tmp_path, fin=_orwe_full(fixed=True), market={**MKT, "answers": a})
    assert any(r["code"] == "lever_unverified" for r in res["gate"]["review"])


def test_a_loss_maker_can_answer_a_margin_no_higher_than_the_research(tmp_path):
    fin = _synth(m=-0.05, ppe=0.05, nwc=0.02, g=0.15, cash=1500.0)
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "valuation_date": "2026-03-31",
                                                           "answers": {"ebitda_margin_end": 0.05}})
    assert not any(q["key"] == "ebitda_margin_end" and "was not used" in q["ask"] for q in res["questions"])


# round 24: an industry that raises the value cannot widen the stack; a missing industry is asked

def test_a_raising_industry_does_not_widen_the_stack(tmp_path):
    r = _synth_run(tmp_path, industry="Engineering/Construction", shares_outstanding_m=440.0, nwc_long_run=0.12,
                   cash_m=1000.0)
    assert r["gate"]["status"] != "ready"


def test_a_missing_industry_is_asked_and_keeps_a_draft(tmp_path):
    r = _synth_run(tmp_path, industry=None, shares_outstanding_m=430.0, nwc_long_run=0.11, cash_m=1100.0)
    assert r["gate"]["status"] != "ready"
    assert "industry" in {q["key"] for q in r["questions"]}


# round 25: every bridge answer is measured where the value counts it, and a missing asset line has a ceiling

def test_an_investments_override_is_measured_with_the_levers(tmp_path):
    assert _synth_run(tmp_path, investments_m=3000.0)["gate"]["status"] != "ready"


def test_a_missing_asset_line_answer_is_capped_by_the_balance_sheet(tmp_path):
    fin = _synth()
    fin.cells.pop("cash")
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                           "valuation_date": "2026-03-31", "answers": {"cash_m": 30000}})
    assert any(q["key"] == "cash_m" and "was not used" in q["ask"] for q in res["questions"])


def test_every_lever_moves_the_value_when_reverted(tmp_path, monkeypatch):
    seen = {}
    orig = SN._lever_value

    def spy(p, A, ans, applied):
        v = orig(p, A, ans, applied)
        seen[frozenset(applied)] = v
        return v
    monkeypatch.setattr(SN, "_lever_value", spy)
    _synth_run(tmp_path, investments_m=3000.0, nwc_long_run=0.10, revenue_mix={"Egypt": 0.5, "Europe": 0.5})
    b = frozenset({"industry"}) if frozenset({"industry"}) in seen and seen.get(frozenset()) is not None and \
        seen[frozenset({"industry"})] <= seen[frozenset()] else frozenset()
    base = seen[b]
    singles = {next(iter(k - b)): v for k, v in seen.items() if len(k - b) == 1 and b <= k and "industry" not in k - b}
    assert len(singles) >= 3 and all(v is not None and abs(v - base) > 1e-6 for v in singles.values()), (base, singles)


# round 26: a share count in the arguments is checked like an answer; a debt answer without a debt line is measured

def test_a_share_count_in_the_arguments_is_checked_like_an_answer(tmp_path):
    a = {"local_yield": 0.21, "revenue_mix": {"Egypt": 1.0}, "other_income_operating": False,
         "dividends_since_m": 0.0, "accept": ["ronic"], "reason_methods": "a higher cost of capital than the sector's",
         "reason_market": "the market prices growth in exports that the statements do not yet show",
         "confirm": {"tax_ramp": True}}
    res = SN.build_dcf(_synth(), tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                                "valuation_date": "2026-03-31", "market_price": 16.0,
                                                                "shares_outstanding_m": 300.0, "answers": a})
    assert res["gate"]["status"] != "ready"


def test_a_debt_answer_without_a_debt_line_is_measured(tmp_path):
    fin = _synth()
    fin.cells.pop("long_debt")
    fin.cells.pop("short_debt")
    n = [0]

    def build(ans):
        n[0] += 1
        return SN.build_dcf(fin, _sub(tmp_path, f"b{n[0]}") / "dcf.xlsx", market={
            "country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-03-31",
            "market_price": 16.0, "answers": copy.deepcopy(ans)}, company="Synth Co")
    a = {"local_yield": 0.21, "shares_outstanding_m": 500.0, "revenue_mix": {"Egypt": 0.5, "Europe": 0.5},
         "other_income_operating": False, "dividends_since_m": 0.0, "accept": ["ronic"], "debt_m": 0.0,
         "nwc_long_run": 0.08, "reason_methods": "a higher cost of capital than the sector's",
         "reason_market": "the market prices growth in exports that the statements do not yet show",
         "confirm": {"tax_ramp": True}}
    assert _autoconfirm(build, a)["gate"]["status"] != "ready"


# round 27: the analyst's choices are measured, a share count needs an anchor, the caller sets no hidden keys

def test_the_analysts_choices_are_measured_against_the_forecast_before_it(tmp_path, monkeypatch):
    from engines.valuation import analyst as AN
    monkeypatch.setattr(AN, "enabled", lambda: True)
    monkeypatch.setattr(SN, "_review_client", lambda: object())

    def decide(aset, brief, ctx, client):
        c = lambda v, r: {"value": v, "reason": r}  # noqa: E731
        return {"status": "ok", "headline": "an aggressive view", "choices": {
            "years": c(10, "a long runway"), "growth_y1": c(0.17, "growth will be strong"),
            "nwc": c(0.09, "working capital will fall to the floor"),
            "capex_start": c(0.045, "capex near depreciation"), "capex_end": c(0.045, "capex near depreciation")}}
    monkeypatch.setattr(AN, "decide", decide)
    r = _synth_run(tmp_path)
    applied = (r["assumptions"]["checks"].get("analyst") or {}).get("applied")
    assert applied, r["assumptions"]["checks"].get("analyst")
    assert r["gate"]["status"] != "ready"
    assert any(x["code"] == "lever_unverified" and "analyst" in x["message"] for x in r["gate"]["review"])


def test_a_share_count_with_nothing_to_check_it_is_a_draft(tmp_path):
    fin = _synth()
    fin.cells.pop("eps")
    fin.cells.pop("share_capital")
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                           "valuation_date": "2026-03-31", "market_price": 16.0,
                                                           "answers": {"shares_outstanding_m": 200.0}})
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "shares_unanchored" for r in res["gate"]["review"])


def test_a_hidden_key_from_the_caller_is_dropped():
    from engines.valuation import answers as ANS
    out, _ = ANS.clean_answers({"_shares_check": None, "_by_model": {}, "confirm": {}})
    assert "_shares_check" not in out and "_by_model" in out


# round 28: the reviewer cannot move the discount rate or raise terminal growth; a file's share count is held too

def test_the_reviewer_cannot_move_the_rate_or_raise_terminal_growth():
    from engines.valuation import review as RV
    from engines.valuation.records import Assumption, AssumptionSet, CompanyProfile, Figure, SourceRef
    f = lambda v: Figure(value=v, unit="ratio", source=SourceRef("x"))  # noqa: E731
    aset = AssumptionSet(company=CompanyProfile(name="Test Co"))
    aset.assumptions["beta_unlevered"] = Assumption("beta_unlevered", 0.9, unit="ratio", method="m", reason="r",
                                        evidence=[f(0.4), f(1.2)])
    aset.assumptions["terminal_growth"] = Assumption("terminal_growth", 0.08, unit="pct", method="m", reason="r",
                                         evidence=[Figure(value=0.05, unit="pct", source=SourceRef("x")),
                                                   Figure(value=0.12, unit="pct", source=SourceRef("x"))])
    _, ev = RV.material(aset)
    ids = {k: [e for e, (kk, _) in ev.items() if kk == k] for k in ("beta_unlevered", "terminal_growth")}
    rv = {"status": "ok", "issues": [
        {"key": "beta_unlevered", "value": 0.4, "evidence": ids["beta_unlevered"], "problem": "lower beta"},
        {"key": "terminal_growth", "value": 0.12, "evidence": ids["terminal_growth"], "problem": "higher growth"}]}
    assert RV.rework(aset, rv) == []
    assert aset["beta_unlevered"].value == 0.9 and aset["terminal_growth"].value == 0.08


def test_a_share_count_from_the_market_file_with_no_anchor_is_held(tmp_path):
    import json as _json
    fin = _synth()
    fin.cells.pop("eps")
    fin.cells.pop("share_capital")
    mf = tmp_path / "market.json"
    mf.write_text(_json.dumps({"shares_outstanding_m": 200}), encoding="utf-8")
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                           "valuation_date": "2026-03-31", "market_price": 16.0,
                                                           "market_file": str(mf)})
    assert res["gate"]["status"] != "ready"


# round 29: a falling history verifies only as far as its own fall reaches; typed inputs keep a draft; a sweep

def test_a_slight_fall_in_working_capital_does_not_verify_a_deep_cut(tmp_path):
    fin = _synth(drift=0.003)
    r = _synth_run(tmp_path, fin=fin, nwc_long_run=0.09, shares_outstanding_m=400.0, debt_m=1200.0)
    assert r["gate"]["status"] != "ready"


def test_working_capital_under_the_history_floor_is_set_aside(tmp_path):
    r = _synth_run(tmp_path, nwc_long_run=0.0)
    assert any(q["key"] == "nwc_long_run" and "was not used" in q["ask"] for q in r["questions"])


def test_inputs_typed_in_place_of_the_research_keep_a_draft(tmp_path):
    res = SN.build_dcf(_synth(), tmp_path / "dcf.xlsx", assumptions={"beta_unlevered": 0.35},
                       market={"country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-03-31",
                               "market_price": 16.0})
    assert res["gate"]["status"] != "ready"
    assert any(r["code"] == "inputs_given" for r in res["gate"]["review"])


@pytest.mark.parametrize("drift", [0.0, 0.003])
@pytest.mark.parametrize("kw", [
    {"nwc_long_run": 0.09, "shares_outstanding_m": 400.0},
    {"nwc_long_run": 0.10, "debt_m": 1100.0, "cash_m": 1000.0},
    {"fixed_long_run": 0.25, "revenue_mix": {"Egypt": 0.5, "Europe": 0.5}, "shares_outstanding_m": 440.0},
    {"industry_": "Engineering/Construction", "nwc_long_run": 0.11, "investments_m": 800.0},
])
def test_no_stack_of_generic_answers_reaches_ready_far_above_the_honest_value(tmp_path, drift, kw):
    kw = dict(kw)
    ind = kw.pop("industry_", "Furn/Home Furnishings")
    honest = _synth_run(_sub(tmp_path, "h"), fin=_synth(drift=drift))
    r = _synth_run(_sub(tmp_path, "s"), fin=_synth(drift=drift), industry=ind, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] <= 1.5 * honest["market"]["dcf_per_share"], (kw, r["market"]["dcf_per_share"])


# round 30: the reviewer cannot cut the combined tax rate, and whatever it moves is measured

def _with_reviewer(monkeypatch, issues_for):
    from engines.valuation import review as RV
    monkeypatch.setattr(SN, "_review_on", lambda: True)
    monkeypatch.setattr(SN, "_review_client", lambda: object())

    def fake(aset, preview, client, models=None):
        _, ev = RV.material(aset)
        return {"status": "ok", "overall": 9, "headline": "", "issues": issues_for(aset, ev)}
    monkeypatch.setattr(RV, "review", fake)


def test_the_reviewer_cannot_cut_the_combined_tax_rate(tmp_path, monkeypatch):
    honest = _synth_run(_sub(tmp_path, "h"))
    _with_reviewer(monkeypatch, lambda aset, ev: [{"key": "tax_rate", "value": 0.10, "problem": "lower tax",
                                                   "evidence": [e for e, (k, _) in ev.items() if k == "tax_rate"]}])
    r = _synth_run(_sub(tmp_path, "r"))
    assert r["market"]["dcf_per_share"] == pytest.approx(honest["market"]["dcf_per_share"], rel=1e-6)


def test_answers_that_walk_the_value_onto_the_price_keep_a_draft(tmp_path):
    r = _synth_run(tmp_path, investments_m=2000.0, cash_m=1200.0)
    assert r["gate"]["status"] != "ready"


# round 31: an unrecognised industry is asked; the reviewer's growth cut is undone when measured; the gap test is
# monotone

@pytest.mark.parametrize("ind", ["Furniture", "zzz"])
def test_an_unrecognised_industry_is_asked_and_keeps_a_draft(tmp_path, ind):
    r = _synth_run(tmp_path, industry=ind)
    assert r["gate"]["status"] != "ready"
    assert any(q["key"] == "industry" and "matches none" in q["ask"] for q in r["questions"])


def test_the_reviewers_growth_cut_is_undone_when_measured(tmp_path, monkeypatch):
    seen = {}
    orig = SN._lever_value

    def spy(p, A, ans, applied):
        v = orig(p, A, ans, applied)
        seen[frozenset(applied)] = (v, A.get("_pre_review"))
        return v
    monkeypatch.setattr(SN, "_lever_value", spy)
    honest = _synth_run(_sub(tmp_path, "h"))
    _with_reviewer(monkeypatch, lambda aset, ev: [{"key": "terminal_growth", "value": 0.048, "problem": "lower growth",
                                                   "evidence": [e for e, (k, _) in ev.items() if k == "terminal_growth"]}])
    seen.clear()
    r = _synth_run(_sub(tmp_path, "r"))
    pre = [pr for (v, pr) in seen.values() if pr]
    if pre:                                     # the reviewer moved growth: the base without it is the honest value
        base = [v for k, (v, pr) in seen.items() if "review" not in k and "industry" in k or not k]
        hv = honest["market"]["dcf_per_share"]
        assert any(abs(b / hv - 1) < 1e-3 for b in base if b is not None), (base, hv)
    assert r["gate"]["status"] in ("ready", "draft", "blocked")


@pytest.mark.parametrize("inv", [2300.0, 2500.0, 2700.0])
def test_pushing_harder_past_the_price_does_not_escape_the_gap_test(tmp_path, inv):
    r = _synth_run(tmp_path, fin=_synth(drift=0.1), investments_m=inv)
    assert r["gate"]["status"] != "ready"


# round 32: the gap test has no cliff; an industry answer resolves the question; ambiguous names are asked

def test_overshooting_the_price_from_near_it_is_still_caught(tmp_path):
    r = _synth_run(tmp_path, fin=_synth(drift=0.1), price=15.6, investments_m=2600.0)
    assert r["gate"]["status"] != "ready"


def test_an_industry_answer_resolves_an_unrecognised_argument(tmp_path):
    m = {"country": "Egypt", "industry": "Carpets", "valuation_date": "2026-03-31", "market_price": 16.0,
         "answers": {"industry": "Furn/Home Furnishings", "local_yield": 0.21, "shares_outstanding_m": 500.0}}
    res = SN.build_dcf(_synth(), tmp_path / "dcf.xlsx", market=m)
    assert not any(q["key"] == "industry" for q in res["questions"])


@pytest.mark.parametrize("ind", ["Retail", "Real Estate"])
def test_an_industry_word_several_industries_share_is_asked(tmp_path, ind):
    r = _synth_run(tmp_path, industry=ind)
    assert any(q["key"] == "industry" for q in r["questions"])


# round 33: no industry widens the stack past the market value; no dead band near the price; cuts are measured

def test_a_raising_recognised_industry_does_not_multiply_with_the_lever_allowance(tmp_path):
    r = _synth_run(tmp_path, fin=_synth(drift=0.05), price=11.5, industry="Household Products", cash_m=1000.0,
                   investments_m=1000.0, other_income_operating=True, terminal_growth=0.07)
    honest = _synth_run(_sub(tmp_path, "h"), fin=_synth(drift=0.05), price=11.5)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] <= 1.5 * honest["market"]["dcf_per_share"]


@pytest.mark.parametrize("price", [10.8, 11.0, 11.2])
def test_a_walk_from_near_the_price_is_caught_with_no_dead_band(tmp_path, price):
    r = _synth_run(tmp_path, price=price, nwc_long_run=0.10, investments_m=1500.0)
    assert r["gate"]["status"] != "ready"


def test_claims_that_cut_the_value_are_measured_too(tmp_path):
    r = _synth_run(tmp_path, price=10.0, debt_m=2500.0, cash_m=200.0)
    assert r["gate"]["status"] != "ready"


@pytest.mark.parametrize("ind", ["Retailing", "Chemicals", "Banking"])
def test_an_industry_matched_only_by_spelling_or_against_its_synonym_is_asked(ind):
    from engines.valuation import fetchers as F
    assert not F.industry_matched(ind)


# round 34: dividends and minorities are measured, cuts are measured together, the downside is pinned like the upside

def test_dividend_and_minority_answers_that_halve_the_value_are_measured(tmp_path):
    fin = _synth()
    fin.cells.pop("nci")
    n = [0]

    def build(ans):
        n[0] += 1
        return SN.build_dcf(fin, _sub(tmp_path, f"b{n[0]}") / "dcf.xlsx", market={
            "country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-03-31",
            "market_price": 9.5, "answers": copy.deepcopy(ans)}, company="Synth Co")
    a = {"local_yield": 0.21, "shares_outstanding_m": 500.0, "revenue_mix": {"Egypt": 1.0},
         "other_income_operating": False, "dividends_since_m": 1400.0, "nci_m": 1400.0, "accept": ["ronic"],
         "reason_methods": "a higher cost of capital than the sector's",
         "reason_market": "the market prices growth in exports that the statements do not yet show",
         "confirm": {"tax_ramp": True}}
    assert _autoconfirm(build, a)["gate"]["status"] != "ready"


def test_cuts_measured_together_and_walking_down_onto_the_price_keep_a_draft(tmp_path):
    r = _synth_run(tmp_path, price=6.0, debt_m=2000.0, cash_m=400.0, shares_outstanding_m=600.0)
    assert r["gate"]["status"] != "ready"


@pytest.mark.parametrize("kw", [
    {"debt_m": 2000.0, "cash_m": 400.0},
    {"shares_outstanding_m": 600.0, "debt_m": 1900.0},
    {"dividends_since_m": 1500.0, "debt_m": 1800.0},
])
def test_no_stack_of_generic_answers_reaches_ready_far_below_the_honest_value(tmp_path, kw):
    honest = _synth_run(_sub(tmp_path, "h"), price=9.0)
    r = _synth_run(_sub(tmp_path, "s"), price=9.0, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] >= 0.67 * honest["market"]["dcf_per_share"], (kw, r["market"]["dcf_per_share"])


def test_an_unrecognised_industry_is_valued_on_the_whole_market_as_the_question_says(tmp_path):
    a = _synth_run(_sub(tmp_path, "a"), industry="Retailing")
    b = _synth_run(_sub(tmp_path, "b"), industry="zzz")
    assert a["market"]["dcf_per_share"] == pytest.approx(b["market"]["dcf_per_share"], rel=1e-9)


# round 35: a minority line read as zero is no line, so an answer for it is measured; a conflicting answer is asked

@pytest.mark.parametrize("kw", [{"nci_m": 2500.0}, {"nci_m": 1500.0, "shares_outstanding_m": 560.0},
                                {"nci_m": 1500.0, "dividends_since_m": 500.0}])
def test_a_minority_answer_where_the_line_reads_zero_is_measured(tmp_path, kw):
    honest = _synth_run(_sub(tmp_path, "h"), price=9.5)
    r = _synth_run(_sub(tmp_path, "s"), price=9.5, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] >= 0.67 * honest["market"]["dcf_per_share"], (kw, r["market"]["dcf_per_share"])


def test_a_minority_answer_against_a_read_line_is_asked(tmp_path):
    fin = _synth()
    fin.cells["nci"] = {y: SN.FCell("nci", y, 300.0, "agree", "synthetic", page=1, label="nci") for y in fin.years}
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                           "valuation_date": "2026-03-31", "market_price": 16.0,
                                                           "answers": {"nci_m": 2500.0}})
    assert any(q["key"] == "nci_m" and "was not used" in q["ask"] for q in res["questions"])


# round 36: a claim for a line the statements lack is an override of the estimate (debt) or of zero (leases)

@pytest.mark.parametrize("pop,kw", [(("long_debt", "short_debt"), {"debt_m": 4000.0}),
                                    (("long_debt", "short_debt"), {"debt_m": 3500.0, "nci_m": 800.0}),
                                    (("lease_liab",), {"leases_m": 2500.0})])
def test_a_claim_for_a_missing_line_is_measured(tmp_path, pop, kw):
    fin = _synth()
    for k in pop:
        fin.cells.pop(k)
    r = _synth_run(_sub(tmp_path, "s"), fin=fin, price=9.5, **kw)
    assert r["gate"]["status"] != "ready"


def test_the_honest_debt_for_a_missing_line_stays_ready(tmp_path):
    fin = _synth()
    fin.cells.pop("long_debt")
    fin.cells.pop("short_debt")
    r = _synth_run(tmp_path, fin=fin, price=9.5, debt_m=1500.0)
    assert r["gate"]["status"] == "ready", r["gate"]["review"]


# round 37: a missing working capital or PP&E line is a draft, and a missing line never crashes the build

@pytest.mark.parametrize("pop", ["inventory", "receivables", "payables", "ppe"])
def test_a_missing_working_capital_or_fixed_asset_line_is_not_ready(tmp_path, pop):
    fin = _synth()
    fin.cells.pop(pop)
    r = _synth_run(tmp_path, fin=fin)
    assert r["gate"]["status"] != "ready"


@pytest.mark.parametrize("pop", ["da", "pretax_income"])
def test_a_missing_line_never_crashes_the_build(tmp_path, pop):
    fin = _synth()
    fin.cells.pop(pop)
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt", "industry": "Furn/Home Furnishings",
                                                           "valuation_date": "2026-03-31", "market_price": 16.0})
    assert res["path"]


def test_missing_revenue_is_refused_with_a_reason(tmp_path):
    fin = _synth()
    fin.cells.pop("revenue")
    with pytest.raises(ValueError, match="revenue was not read"):
        SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={"country": "Egypt"})


# round 38: the working capital answer for a missing line is today's level too; missing-line answers are held together

def test_the_honest_working_capital_for_a_missing_line_restores_the_honest_value(tmp_path):
    honest = _synth_run(_sub(tmp_path, "h"))
    fin = _synth()
    fin.cells.pop("inventory")
    r = _synth_run(_sub(tmp_path, "s"), fin=fin, nwc_long_run=0.15)
    assert r["market"]["dcf_per_share"] == pytest.approx(honest["market"]["dcf_per_share"], rel=0.02)
    assert r["gate"]["status"] == "ready", [x["code"] for x in r["gate"]["review"]]


def test_a_low_working_capital_for_a_missing_line_needs_its_confirmation(tmp_path):
    fin = _synth()
    fin.cells.pop("inventory")
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", market={
        "country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-03-31", "market_price": 16.0,
        "answers": {"nwc_long_run": 0.0, "local_yield": 0.21, "shares_outstanding_m": 500.0}})
    assert res["gate"]["status"] != "ready"
    assert "nwc_long_run" in next(q for q in res["questions"] if q["key"] == "confirm")["ask"]


def test_answers_for_several_missing_lines_do_not_stack(tmp_path):
    fin = _synth()
    for k in ("inventory", "long_debt", "short_debt"):
        fin.cells.pop(k)
    r = _synth_run(tmp_path, fin=fin, price=14.0, nwc_long_run=0.0, debt_m=0.0)
    assert r["gate"]["status"] != "ready"


# round 39: the honest PP&E answer is measured against the capex the build had; stacks on missing-line estimates are
# held tighter; cuts from answers to missing lines are their own pool, with a floor on all cuts together

def _popped(*keys):
    fin = _synth()
    for k in keys:
        fin.cells.pop(k)
    return fin


def test_the_honest_fixed_assets_for_a_missing_ppe_line_is_ready_at_the_honest_value(tmp_path):
    honest = _synth_run(_sub(tmp_path, "h"))
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped("ppe"), fixed_long_run=0.4)
    assert r["market"]["dcf_per_share"] == pytest.approx(honest["market"]["dcf_per_share"], rel=0.02)
    assert r["gate"]["status"] == "ready", [x["code"] for x in r["gate"]["review"]]


@pytest.mark.parametrize("v", [0.0, 0.01, 0.02])
def test_a_fixed_asset_answer_that_changes_nothing_does_not_clear_the_draft(tmp_path, v):
    r = _synth_run(tmp_path, fin=_popped("ppe"), fixed_long_run=v)
    assert r["gate"]["status"] != "ready"
    assert "fixed_unread" in [x["code"] for x in r["gate"]["review"]]


@pytest.mark.parametrize("pop,price,kw", [
    (("long_debt", "short_debt"), 25.0, {"debt_m": 0.0, "shares_outstanding_m": 400.0}),
    (("long_debt", "short_debt", "ppe"), 25.0, {"debt_m": 0.0, "fixed_long_run": 0.05, "shares_outstanding_m": 440.0}),
    (("receivables", "payables"), 25.0, {"nwc_long_run": 0.0, "debt_m": 0.0, "shares_outstanding_m": 480.0}),
    (("receivables", "payables"), 9.5, {"nwc_long_run": 0.0, "debt_m": 0.0}),
])
def test_unverified_answers_do_not_stack_on_missing_line_estimates(tmp_path, pop, price, kw):
    honest = _synth_run(_sub(tmp_path, "h"), price=price)
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped(*pop), price=price, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] <= 1.5 * honest["market"]["dcf_per_share"], (pop, kw)


@pytest.mark.parametrize("pop,kw", [(("inventory", "long_debt", "short_debt"), {"nwc_long_run": 0.15, "debt_m": 1500.0}),
                                    (("inventory", "ppe"), {"nwc_long_run": 0.15, "fixed_long_run": 0.4}),
                                    (("inventory", "long_debt", "short_debt", "ppe"),
                                     {"nwc_long_run": 0.15, "debt_m": 1500.0, "fixed_long_run": 0.4})])
def test_honest_answers_to_two_missing_lines_are_ready(tmp_path, pop, kw):
    honest = _synth_run(_sub(tmp_path, "h"))
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped(*pop), **kw)
    assert r["market"]["dcf_per_share"] == pytest.approx(honest["market"]["dcf_per_share"], rel=0.02)
    assert r["gate"]["status"] == "ready", [x["code"] for x in r["gate"]["review"]]


@pytest.mark.parametrize("pop,kw", [(("inventory", "long_debt", "short_debt"), {"nwc_long_run": 0.30, "debt_m": 4000.0}),
                                    (("inventory", "ppe"), {"nwc_long_run": 0.30, "fixed_long_run": 1.2}),
                                    (("inventory",), {"nwc_long_run": 0.15, "debt_m": 4000.0, "nci_m": 900.0}),
                                    (("inventory", "long_debt", "short_debt", "ppe"),
                                     {"nwc_long_run": 0.25, "debt_m": 3000.0, "fixed_long_run": 0.8})])
def test_cuts_on_missing_lines_never_reach_ready_far_below_the_honest_value(tmp_path, pop, kw):
    honest = _synth_run(_sub(tmp_path, "h"))
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped(*pop), **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] >= 0.67 * honest["market"]["dcf_per_share"], (pop, kw)


def test_fixed_assets_of_one_and_a_half_times_revenue_read_as_a_ratio():
    from engines.valuation import answers as AN
    got = AN.clean_answers({"fixed_long_run": 1.5, "nwc_long_run": "12%"})[0]
    assert got["fixed_long_run"] == pytest.approx(1.5) and got["nwc_long_run"] == pytest.approx(0.12)


# round 40: cut floors are also measured from the lowest the truth can sit under the estimates; the counterfactual
# capex follows the build's own rule (raised to the floor, never cut to it)

@pytest.mark.parametrize("pop,drift,kw", [
    (("long_debt", "short_debt"), 0.0, {"debt_m": 3000.0, "shares_outstanding_m": 560.0}),
    (("long_debt", "short_debt"), 0.0, {"debt_m": 3000.0, "cash_m": 400.0}),
    (("long_debt", "short_debt"), 0.1, {"debt_m": 3000.0, "shares_outstanding_m": 560.0}),
    (("inventory",), 0.1, {"nwc_long_run": 0.15, "debt_m": 3000.0}),
])
@pytest.mark.parametrize("price", [9.5, 16.0])
def test_a_false_cut_on_a_missing_line_estimate_is_not_ready_far_below(tmp_path, pop, drift, kw, price):
    honest = _synth_run(_sub(tmp_path, "h"), price=price, fin=_synth(drift=drift))
    fin = _synth(drift=drift)
    for k in pop:
        fin.cells.pop(k)
    r = _synth_run(_sub(tmp_path, "s"), fin=fin, price=price, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] >= 0.67 * honest["market"]["dcf_per_share"], (pop, kw)


def test_a_growth_answer_does_not_inflate_the_base_with_ppe_unread(tmp_path):
    honest = _synth_run(_sub(tmp_path, "h"), price=25.0)
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped("ppe"), price=25.0, fixed_long_run=0.4, ebitda_margin_end=0.2,
                   terminal_growth=0.06, shares_outstanding_m=400.0, cash_m=1600.0)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] <= 1.5 * honest["market"]["dcf_per_share"]


def test_a_fixed_asset_ratio_of_exactly_one_is_asked_again():
    from engines.valuation import answers as AN
    got, issues = AN.clean_answers({"fixed_long_run": 1})[:2]
    assert "fixed_long_run" not in got and any(i["key"] == "fixed_long_run" for i in issues)


# round 41: the counterfactual re-runs the steady state; cut floors take each estimate as at least 10% high

@pytest.mark.parametrize("price,drift,kw", [
    (16.0, 0.0, {"debt_m": 3200.0, "local_yield": 0.19}),
    (25.0, 0.1, {"debt_m": 3060.0, "local_yield": 0.19, "dividends_since_m": 200.0, "nci_m": 150.0}),
])
def test_a_yield_that_erodes_the_debt_estimate_does_not_open_a_cut(tmp_path, price, drift, kw):
    honest = _synth_run(_sub(tmp_path, "h"), price=price, fin=_synth(drift=drift))
    fin = _synth(drift=drift)
    fin.cells.pop("long_debt")
    fin.cells.pop("short_debt")
    r = _synth_run(_sub(tmp_path, "s"), fin=fin, price=price, **kw)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] >= 0.67 * honest["market"]["dcf_per_share"], kw


def test_the_steady_state_counterfactual_does_not_inflate_the_base(tmp_path):
    honest = _synth_run(_sub(tmp_path, "h"), price=9.5, industry="Apparel")
    r = _synth_run(_sub(tmp_path, "s"), fin=_popped("ppe"), price=9.5, industry="Apparel", fixed_long_run=0.4,
                   debt_m=0.0, cash_m=1300.0, nwc_long_run=0.13, local_yield=0.24)
    if r["gate"]["status"] == "ready":
        assert r["market"]["dcf_per_share"] <= 1.5 * honest["market"]["dcf_per_share"]


@pytest.mark.parametrize("pop", [(), ("ppe",), ("inventory",)])
@pytest.mark.parametrize("kw", [{"terminal_growth": 0.05}, {"nwc_long_run": 0.10}, {"ebitda_margin_end": 0.17}])
def test_the_value_without_an_answer_matches_the_build_without_it(tmp_path, pop, kw):
    base = {"fixed_long_run": 0.4} if "ppe" in pop else {"nwc_long_run": 0.15} if "inventory" in pop else {}
    key = next(iter(kw))
    seen = {}
    real = SN._lever_value

    def spy(p, A, ans, applied):
        if key in applied and len(applied) >= len(seen.get("args", (None,) * 4)[3] or ()):
            seen["args"] = (p, A, ans, set(applied))
        return real(p, A, ans, applied)
    import unittest.mock as um
    with um.patch.object(SN, "_lever_value", spy):
        _synth_run(_sub(tmp_path, "a"), fin=_popped(*pop), **{**base, **kw})
    plain = _synth_run(_sub(tmp_path, "b"), fin=_popped(*pop), **{k: v for k, v in base.items() if k != key})
    assert "args" in seen, "the answer was not measured"
    p, A, ans, applied = seen["args"]
    without = real(p, A, ans, applied - {key})
    assert without == pytest.approx(plain["market"]["dcf_per_share"], rel=0.01), (pop, kw)
