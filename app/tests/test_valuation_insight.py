"""The value explained, not only computed: value drivers and a volume x price build, market calibration (the ranked
bridge and the sanity screen), the driver tornado, the Returns and Ratios tabs, the substance gate, falsifiable checks
and dcf_from_scanned's reading of the user's words. Offline: no network, no model call. The fixture is Edita Food
Industries (EGX: EFID) rebuilt from the owner's own spreading (tests/fixtures/edita_spec.json); figures in the value
drivers are test data in the shape of the company's results presentation. The corporate events (Moroccan minority
buyout, the Iraqi associate, the IFC loan) are recorded excerpts of the public releases (tests/fixtures/edita_events.json)."""
import copy
import json
import math
import sys
from pathlib import Path

import pytest
from openpyxl import Workbook, load_workbook

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.sheets import falsify as FA, market_check as MC, qa, returns as RT, scanned as SN  # noqa: E402
from engines.valuation import calibration as CAL, corporate_events as CE, substance as SU, tornado as TO  # noqa: E402
from engines.valuation import value_drivers as VD  # noqa: E402
from engines.valuation.answers import clean_answers  # noqa: E402
from meshpool_harness.agent import dcf_call as DC  # noqa: E402

SPEC = json.loads((Path(__file__).parent / "fixtures" / "edita_spec.json").read_text())
MARKET = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30}
SRC = "Edita FY2025 results presentation, volumes and pricing slides (test data)"
DRIVERS = {"revenue": [
    {"name": "Packs sold", "kind": "volume", "unit": "m packs", "source": SRC,
     "history": {"2021": 2897.3, "2022": 3537, "2023": 3993, "2024": 3840, "2025": 3800}},
    {"name": "Average price per pack", "kind": "price", "unit": "EGP", "source": SRC,
     "history": {"2021": 1.81, "2022": 2.17, "2023": 3.04, "2024": 4.2, "2025": 5.52}}],
    "cost": [{"name": "Wheat flour", "kind": "input", "share": 0.25, "source": "Edita annual report FY2025, cost note (test data)"},
             {"name": "Imported materials", "kind": "fx", "share": 0.40, "source": "Edita annual report FY2025, FX note (test data)"}]}
DEAL = {"stake_pct": 0.10, "holding_years": 5, "currency": "USD", "fx_spot": 48.5,
        "fx_source": "CBE official rate, 10 Dec 2026 (test data)"}
ENV = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0",
       "MH_ALLOW_SYSTEM_SOFFICE": "1", "MH_DOC_CACHE": "0", "MESHPOOL_API_KEY": "x"}


def _build(tmp, name, answers=None, assumptions=None):
    fin, probs = SN.financials_from_spec(copy.deepcopy(SPEC), tmp / f"{name}.json")
    assert fin, probs
    m = dict(MARKET, answers={"shares_outstanding_m": 2094.5, **(answers or {})})
    return SN.build_dcf(fin, tmp / f"{name}.xlsx", company="Edita", market=m, assumptions=assumptions)


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    with pytest.MonkeyPatch.context() as mp:
        tmp = tmp_path_factory.mktemp("insight")
        mp.setenv("MESHPOOL_HOME", str(tmp / "home"))
        for k, v in ENV.items():
            mp.setenv(k, v)
        # the market price here is set for a gap over 25% at today's full country premium; the premium's fade
        # narrows it, and has its own tests (test_crp_fade, a full Edita build among them)
        mp.setenv("MH_CRP_FADE", "0")
        mp.setenv("MH_RF_POLICY", "damodaran")         # calibrated on the old rate build (0.0.34 default: local yield)
        mp.setenv("MH_EG_PROFIT_SHARE_TAX", "1")
        full = _build(tmp, "EditaFull", {"value_drivers": DRIVERS, "deal": DEAL})
        plain = _build(tmp, "EditaPlain")
        owner = _build(tmp, "EditaOwner", assumptions={"risk_free": 0.295, "risk_free_terminal": 0.295,
                                                       "terminal_growth": 0.09, "beta_unlevered": 0.8})
        vals = qa.recalc_values(full["path"])
        yield {"full": full, "plain": plain, "owner": owner, "vals": vals, "mp": mp}


def _nm(wb, n):
    t, c = next(iter(wb.defined_names[n].destinations))
    c = c.replace("$", "")
    return [x.value for row in wb[t][c] for x in row] if ":" in c else wb[t][c].value


# ------------------------------------------------------------------------------------------------ 1. value drivers
def test_value_drivers_clean_sets_aside_unsourced():
    got, why = VD.clean({"revenue": [{"name": "Packs", "history": {"2025": 3800}, "source": "x"},
                                     {"name": "Price", "growth": 0.2, "source": SRC}]})
    assert [d["name"] for d in got["revenue"]] == ["Price"] and "needs a source" in got["_set_aside"][0]
    assert VD.clean({"revenue": [{"name": "Packs", "source": SRC}]})[0] is None        # no figure: nothing kept
    out, issues = clean_answers({"value_drivers": DRIVERS, "deal": DEAL})
    assert "value_drivers" in out and out["deal"]["currency"] == "USD" and not issues


def test_driver_sentences_read_with_the_figure_that_belongs_to_each():
    t = ("Edita sold 3.8 billion packs in 2025 and raised prices by 31%. Exports were 12% of revenue. Wheat flour is "
         "about 25% of cost of sales, and 40% of raw materials are imported. Volumes fell 1% in 2025.")
    got = {(d.kind, d.value, d.share, d.growth) for d in VD.read_text(t, "FY2025 results call, 3 Mar 2026")}
    assert ("price", 0.31, None, 0.31) in got and ("volume", 3800.0, None, None) in got
    assert ("export", 0.12, 0.12, None) in got and ("input", 0.25, 0.25, None) in got
    assert ("fx", 0.40, 0.40, None) in got and ("volume", 0.01, None, -0.01) in got


def test_revenue_build_from_volume_and_price(tmp_path):
    fin, _ = SN.financials_from_spec(copy.deepcopy(SPEC), tmp_path / "e.json")
    rec = VD.record(fin, {"value_drivers": VD.clean(DRIVERS)[0]}, None, (), "Food Processing", "Edita")
    spec, why = VD.revenue_build(rec, fin, 0.054)
    assert spec and not why
    assert spec["volume"] == pytest.approx(3800) and spec["price_growth_end"] == pytest.approx(0.054)
    assert spec["volume_growth"] == pytest.approx(-0.0104, abs=1e-3)       # median of the last three years' volume
    p_hist = {2024: 16146.5 / 3840, 2025: 20915.1 / 3800}                  # revenue / volume, ties to the statements
    assert spec["price_growth"] == pytest.approx(p_hist[2025] / p_hist[2024] - 1, abs=1e-6)


def test_build_uses_drivers_and_fades_price_to_inflation(built):
    full, plain, vals = built["full"], built["plain"], built["vals"]
    assert full["revenue_build"]["used"] and not plain["revenue_build"]["used"]
    wb = load_workbook(full["path"])
    assert "price_growth_end" in wb.defined_names and "Value drivers" in wb.sheetnames
    # the forecast revenue is volume x price, both fading, and the market check's shadow DCF still ties
    assert _nm(vals, "mc_shadow_base") == pytest.approx(_nm(vals, "dcf_per_share"), rel=1e-9)
    d = vals["DCF"]
    labels = {str(d.cell(r, 1).value): r for r in range(1, 30)}
    row = labels[next(k for k in labels if "growth (%)" in k and "price" in k.lower())]
    gp = [d[f"{c}{row}"].value for c in full["names"]["cols"]]
    assert gp[0] > gp[-1] and gp[-1] == pytest.approx(_nm(vals, "price_growth_end"), rel=1e-6)
    # with no drivers, the Cover says what was missing
    status, pts = SN.cover_status(plain["path"])
    assert any("Revenue is last year's grown at one rate" in p for p in pts)
    assert full["value_drivers"]["revenue_build"]["_from"] == "value_drivers"


# ------------------------------------------------------------------------------------------------ 2. calibration
def _p(**kw):
    base = dict(rb=1000.0, g=0.05, m=0.20, da=0.04, capex=0.05, nwc=0.15, tax=0.20, gt=0.025, debt=200.0, cash=100.0,
                shares=50.0, rf=0.04, bu=1.0, erp=0.05, kd=0.06, dw=0.0, n=5, ebitda_ltm=200.0, revenue_ltm=1000.0,
                net_income_ltm=100.0)
    base.update(kw)
    return MC.Params(**base)


def test_bridge_each_assumption_reaches_the_price():
    p = _p()
    target = MC.price_of(p) * 1.4
    rows = CAL.bridge(p, target, exit_multiple=8.0)
    assert {r["var"] for r in rows} == {"g", "m", "w", "gt", "exit", "shares", "net_debt"}
    moves = [r["moves"] for r in rows if r["moves"] is not None]
    assert moves == sorted(moves)
    by = {r["var"]: r for r in rows}
    for v in ("g", "m", "gt"):
        assert MC.price_of(p, **{v: by[v]["needed"]}) == pytest.approx(target, rel=1e-6)
    assert MC.price_of(p, w=by["w"]["needed"]) == pytest.approx(target, rel=1e-6)
    assert CAL.exit_value(p, by["exit"]["needed"]) == pytest.approx(target, rel=1e-9)
    assert MC.price_of(MC.Params(**{**p.__dict__, "shares": by["shares"]["needed"]})) == pytest.approx(target, rel=1e-9)
    nd = by["net_debt"]["needed"]
    assert MC.price_of(MC.Params(**{**p.__dict__, "debt": nd + p.cash})) == pytest.approx(target, rel=1e-9)


def test_bridge_on_the_sheet_matches_python(built):
    vals, res = built["vals"], built["full"]
    rows = res["calibration"]["bridge"]
    sheet = _nm(vals, "cal_moves")
    assert sheet == pytest.approx([r["moves"] for r in rows], rel=1e-4)
    assert _nm(vals, "cal_rank") == list(range(1, len(rows) + 1))
    assert res["market"]["text"].startswith("Why the value is")


def test_owner_case_is_a_method_error_with_the_discount_rate_first(built):
    o = built["owner"]
    san = o["calibration"]["sanity"]
    assert san["method_error"] and san["roic"] > o["market"]["wacc"]
    assert san["checks"][0]["code"] == "discount_rate"
    assert o["market"]["text"].startswith("Check the method before reading this as an opportunity")
    fails = {t["code"] for t in o["substance"]["failures"]}
    assert {"implied_multiple", "terminal_growth"} <= fails
    status, pts = SN.cover_status(o["path"])
    assert pts[0].startswith("Check the method") or "substance" in pts[0].lower() or "Check the method" in pts[0]


# ------------------------------------------------------------------------------------------------ 3. tornado
def test_tornado_sheet_matches_python_and_feeds_the_summary(built):
    vals, res = built["vals"], built["full"]
    ws = vals[TO.SHEET]
    rows = res["tornado"]
    for i, x in enumerate(rows):
        r = 5 + i
        assert ws.cell(r, 1).value == x["label"]
        assert ws.cell(r, 3).value == pytest.approx(x["low"], rel=1e-6)
        assert ws.cell(r, 4).value == pytest.approx(x["high"], rel=1e-6)
        assert ws.cell(r, 6).value == i + 1
    assert any("Wheat flour" in x["label"] for x in rows)        # a cost driver from the research is on it
    assert res["top_drivers"] == [x["label"] for x in rows[:5]]
    s = vals["Summary"]
    text = [str(c.value) for row in s.iter_rows() for c in row if c.value]
    assert "The drivers that move the value most (Driver tornado tab)" in text


# ------------------------------------------------------------------------------------------------ 4. returns, ratios
def test_returns_irr_is_the_irr_of_dated_flows(built):
    vals = built["vals"]
    ws = vals["Returns"]
    flows = None
    for r in range(1, ws.max_row + 1):
        if str(ws.cell(r, 1).value or "").startswith("Exit at the multiple: cheque"):
            flows = [ws.cell(r, c).value for c in range(2, 8)]
            break
    assert flows and flows[0] < 0 and all(f >= 0 for f in flows[1:])
    py = RT.python_returns(flows)
    assert _nm(vals, "returns_irr") == pytest.approx(py["irr"], abs=1e-6)
    assert _nm(vals, "returns_moic") == pytest.approx(py["moic"], rel=1e-9)
    # the dividends' timing counts: the money multiple annualised is a different (wrong) number here
    assert abs(py["moic"] ** (1 / 5) - 1 - py["irr"]) > 1e-4
    assert isinstance(_nm(vals, "returns_irr_fund"), float) and _nm(vals, "returns_irr_fund") < _nm(vals, "returns_irr")
    assert vals["Checks"]["F3"].value == "OK"


def test_returns_clean():
    d, why = RT.clean({"stake_pct": "10%", "exit_multiple": 9, "fx_spot": 48})
    assert d["stake_pct"] == pytest.approx(0.10) and "exit_multiple" not in d and "fx_spot" not in d
    assert "exit_multiple_source" in why and "fx_source" in why


def test_ratios_tab_covers_five_years(built):
    vals = built["vals"]
    em = _nm(vals, "ratio_ebitda_margin")
    assert len(em) == 5 and em[-1] == pytest.approx(4011.1 / 20915.1, rel=1e-6)
    assert len(_nm(vals, "ratio_dso")) == 5


# ------------------------------------------------------------------------------------------------ 5. substance gate
def test_terminal_growth_test():
    owner = _p(rf=0.295, bu=0.8, erp=0.0, gt=0.09)
    t = SU.terminal_growth(owner, 0.054, "EGP")
    assert t["status"] == "fail" and "real" in t["message"]
    assert SU.terminal_growth(_p(gt=0.01), 0.03)["status"] == "fail"           # growth below inflation
    assert SU.terminal_growth(_p(), 0.02)["status"] == "pass"


def test_grid_test_on_values_owner_run():
    bad = SU.grid_values([0.14, 0.165, 0.19, 0.215, 0.24], [0.08, 0.085, 0.09, 0.095, 0.10], 0.289, 0.09)
    assert bad["status"] == "fail" and "outside" in bad["message"]
    ok = SU.grid_values([0.25, 0.27, 0.289, 0.31, 0.33], [0.08, 0.085, 0.09, 0.095, 0.10], 0.289, 0.09, 5.39, 5.39)
    assert ok["status"] == "pass"
    assert SU.grid_values([0.25, 0.27, 0.289], [0.09], 0.289, 0.09, 5.0, 5.39)["status"] == "fail"


def test_returns_test_catches_annualised_money_multiple():
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["B1"] = "MOIC", 1.5
    ws["A2"], ws["B2"] = "IRR", "=B1^(1/5)-1"
    assert SU.returns_irr(wb)["status"] == "fail"
    ws["B2"] = "=IRR(C5:H5)"
    assert SU.returns_irr(wb)["status"] == "pass"


def test_currency_test():
    assert SU.currency({"fund_currency": "USD", "fx": False}, "EGP")["status"] == "fail"
    assert SU.currency({"fund_currency": "USD", "fx": True}, "EGP")["status"] == "pass"
    assert SU.currency(None, "EGP")["status"] == "n/a"


def test_substance_failures_lead_the_reply_and_cover(built, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as S
    o = dict(built["owner"])
    assert o["substance"]["first_line"].startswith("The valuation fails")
    out, failed = S._dcf_summary({**o, "note": "", "assumptions": {}}, Path(o["path"]), "", None)
    assert out.startswith("The first line of your reply must say this, plainly: The valuation fails")


def test_full_build_passes_the_gate_tests_it_can(built):
    t = {x["code"]: x["status"] for x in built["full"]["substance"]["tests"]}
    assert t["grid"] == "pass" and t["returns"] == "pass" and t["currency"] == "pass"


# ------------------------------------------------------------------------------------------------ 6. falsifiable checks
def test_every_integrity_check_can_fail(built):
    rows = FA.falsify(built["full"]["path"])
    assert rows and all(r["fails"] for r in rows), [(r["label"], r["why"]) for r in rows if not r["fails"]]


def test_falsify_finds_a_check_that_ties_by_construction(tmp_path):
    wb = Workbook()
    wb.active.title = "Model"
    wb["Model"]["B1"] = 5
    wb["Model"]["B2"] = "=Model!B1"
    wb.create_sheet("Checks")
    from engines.sheets import builder as B
    B.add_check(wb, "B2 equals B1", "=Model!B2-Model!B1")
    B.add_check(wb, "a constant", "=0")
    p = tmp_path / "c.xlsx"
    wb.save(p)
    w = load_workbook(p)
    assert "defined as the other" in FA.by_construction(w, "=Model!B2-Model!B1")
    assert "constant" in FA.by_construction(w, "=0")


# ------------------------------------------------------------------------------------------------ 7. the tool call
def test_owner_call_is_read_as_meant():
    asked = "I want to invest in Edita, the Egyptian F&B company. A PE view, 5 years forward, for our USD fund."
    kw, notes = DC.normalize({"path": "Edita_PE_DCF.xlsx", "filename": None, "company": None, "country": None,
                              "brief": None, "answers": None, "financials": None}, asked=asked, exists=lambda p: False)
    assert kw["path"] is None and kw["filename"] == "Edita_PE_DCF.xlsx"
    assert kw["company"] == "Edita" and kw["country"] == "Egypt"
    assert kw["answers"]["deal"] == {"currency": "USD", "holding_years": 5}
    assert len(notes) == 4
    kw2, _ = DC.normalize({"filename": "Juhayna_DCF_v2.xlsx"}, asked="")
    assert kw2["company"] == "Juhayna" and "answers" not in kw2


def test_owner_call_reaches_the_research_step(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from meshpool_harness.agent import office_mcp_server as S
    monkeypatch.setattr(S._CALL, "asked", "invest in Edita, the Egyptian F&B company", raising=False)
    msg, failed = S._dcf_from_scanned_core(None, filename="Edita_PE_DCF.xlsx")
    assert failed and "Give the report's path" not in msg and "Edita" in msg
    assert not math.isnan(0.0)


# ------------------------------------------------------------------------------------------------ 8. corporate events
EVENTS = json.loads((Path(__file__).parent / "fixtures" / "edita_events.json").read_text())


def test_corporate_events_are_read_from_the_recorded_releases():
    got, why = CE.clean(EVENTS["releases"])
    ev = {e["type"]: e for e in CE.merge(got)}
    for typ, want in EVENTS["expected"].items():
        for k, v in want.items():
            assert ev[typ][k] == (pytest.approx(v) if isinstance(v, float) else v), (typ, k, ev[typ])
    assert ev["minority_buyout"]["date"] == "2026-12-03" and "edita.com.eg" in ev["minority_buyout"]["source"]
    assert ev["financing"]["fx_rate"] == 48.5 and "facility" in ev
    assert CE.clean([{"type": "financing", "entity": "IFC", "amount_m": 25}])[0] is None     # undated, unsourced: out


def test_corporate_events_change_the_model_not_only_the_memo(tmp_path, monkeypatch):
    """Regression (Edita, Dec 2026): the build ignored the Moroccan buyout, the Iraqi associate and the IFC loan."""
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    spec = copy.deepcopy(SPEC)
    spec["years"]["2025"]["nci"] = 85.0                  # minorities in equity (test data)
    fin, probs = SN.financials_from_spec(spec, tmp_path / "e.json")
    assert fin, probs
    m = dict(MARKET, answers={"shares_outstanding_m": 2094.5, "corporate_events": EVENTS["releases"]})
    res = SN.build_dcf(fin, tmp_path / "EditaEvents.xlsx", company="Edita", market=m)
    ce = res["corporate_events"]
    by = {x["type"]: x for x in ce["lines"]}
    # the minority buyout: 95.4% of the minorities' claim bought, at the model's value (price not disclosed)
    frac = round((0.9902 - 0.787) / (1 - 0.787), 6)
    assert by["minority_buyout"]["nci_frac"] == frac and by["minority_buyout"]["consideration"] is None
    # the IFC loan into net debt at the sourced rate; the associate and the new capacity are open points
    assert by["financing"]["d_debt"] == pytest.approx(25 * 48.5)
    assert not by["associate"]["quantified"] and "Tuama Jebur Abbas" in by["associate"]["open"]
    assert "Iraq" in by["associate"]["open"] and not by["facility"]["quantified"]
    # the value per share falls by the loan, rolled to the valuation date; the buyout at fair value moves nothing
    assert by["financing"]["per_share"] < -0.5 and abs(by["minority_buyout"]["per_share"]) < 0.01
    assert ce["per_share_total"] == pytest.approx(res["market"]["dcf_per_share"] - ce["per_share_before"], abs=1e-6)
    # the sheet agrees: recalculated, the DCF uses the bridge after the events and the checks still pass
    vals = qa.recalc_values(res["path"])
    assert "Corporate events" in vals.sheetnames
    assert _nm(vals, "dcf_per_share") == pytest.approx(res["market"]["dcf_per_share"], rel=1e-6)
    paid = frac * _nm(vals, "nci_share_fs") * (_nm(vals, "dcf_ev") - _nm(vals, "total_debt_fs")
                                               - _nm(vals, "lease_liabilities") + _nm(vals, "cash_fs"))
    assert _nm(vals, "total_debt") == pytest.approx(_nm(vals, "total_debt_fs") + 25 * 48.5 + paid, rel=1e-9)
    assert _nm(vals, "nci_share") == pytest.approx(_nm(vals, "nci_share_fs") * (1 - frac), rel=1e-9)
    assert _nm(vals, "mc_shadow_base") == pytest.approx(_nm(vals, "dcf_per_share"), rel=1e-9)
    assert vals["Checks"]["F3"].value == "OK"
    # the memo names each event and its effect on the value per share; the open points lead the Cover with the rest
    text = res["market"]["text"]
    for w in ("Edita Food Industries Morocco", "Tuama Jebur Abbas", "IFC", "a share", "Open DCF points"):
        assert w in text, w
    _, pts = SN.cover_status(res["path"])
    assert any("Tuama Jebur Abbas" in x for x in pts) and any("price paid was not disclosed" in x for x in pts)


def test_without_research_the_reply_asks_for_it(built):
    ce = built["plain"]["corporate_events"]
    assert ce["researched"] is False and "investor-relations press releases" in ce["ask"]
    assert "Corporate events" not in load_workbook(built["plain"]["path"]).sheetnames


@pytest.fixture(autouse=True)
def _old_rate_policy(monkeypatch):
    """These cases were calibrated on the yield-less-spread-plus-premium build; 0.0.34 made the published local yield
    the default (tests/test_dcf_review_0034.py covers it). They keep checking the old build behind its switch."""
    monkeypatch.setenv("MH_RF_POLICY", "damodaran")
    monkeypatch.setenv("MH_EG_PROFIT_SHARE_TAX", "1")      # and the profit share folded into tax, as then
