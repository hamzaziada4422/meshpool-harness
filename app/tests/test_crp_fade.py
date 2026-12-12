"""The country risk premium in perpetuity (owner, 11 Dec 2026, after the Edita run: a 9.71% Egypt premium held for
ever with a 19.2% terminal WACC against 8.5% growth, valued at 3.3x EBITDA). Each country's share of today's premium
moves to that country's own average across Damodaran's January editions since 2012, never above today's; the
discount rate moves to it by the last forecast year; the cost of debt falls only by the default spread's share. The
sheet, the Python shadow model and the rules compute one terminal WACC. Offline: bundled data, no network."""
from __future__ import annotations

import copy
import json
import statistics
from pathlib import Path

import pytest
from openpyxl import load_workbook

from engines.sheets import market_check as MC
from engines.sheets import scanned as SN
from engines.valuation import fetchers as F
from engines.valuation.engine import research_assumptions, to_dcf_inputs
from engines.valuation.rules import _wacc_terminal

FX = Path(__file__).parent / "fixtures"
ENV = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}


@pytest.fixture
def offline(monkeypatch, tmp_path):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _aset(country="Egypt", mix=None, **kw):
    return research_assumptions(company="Edita Food Industries", country=country, industry="Food Processing",
                                live=False, revenue_mix=mix, **kw)


# ---------------------------------------------------------------------------------------------- the data
def test_the_bundled_history_has_fifteen_january_editions_and_ends_on_todays_table():
    h = F.crp_history("Egypt")
    assert [y for y, _, _ in h["editions"]] == [str(y) for y in range(2012, 2027)]
    assert h["region"] == "Africa" and h["url"].startswith("https://pages.stern.nyu.edu/")
    today = F.damodaran()["countries"]["rows"]["Egypt"]["crp"]
    assert h["editions"][-1][1] == pytest.approx(today, abs=1e-4)      # the 2026 edition is today's table
    assert {r for _, _, r in h["editions"]} >= {"B2", "B3", "Caa1"}      # a full rating cycle


# ---------------------------------------------------------------------------------------------- the decision
def test_egypt_fades_to_its_own_average_with_the_evidence_and_the_debt_share(offline):
    a = _aset()
    c, t = a.get("country_risk_premium"), a.get("terminal_country_risk_premium")
    avg = statistics.fmean(v for _, v, _ in F.crp_history("Egypt")["editions"])
    assert t.method == "through_cycle_average" and t.at(0) == pytest.approx(avg, abs=1e-6) and t.at(0) < c.at(0)
    assert "Damodaran's January editions since 2012" in t.reason and t.high == pytest.approx(c.at(0))
    assert any("2012 to 2026" in e.note and "Caa1" in e.note for e in t.evidence)
    row = F.damodaran()["countries"]["rows"]["Egypt"]
    assert t._debt_share == pytest.approx(row["default_spread"] / row["crp"])
    d = to_dcf_inputs(a)
    assert d["crp_fade"] == pytest.approx(c.at(0) - t.at(0), abs=1e-6)
    assert d["ds_fade"] == pytest.approx(d["crp_fade"] * t._debt_share, abs=1e-6) and d["ds_fade"] < d["crp_fade"]


def test_each_country_of_the_revenue_split_fades_on_its_own(offline):
    a = _aset(mix={"Egypt": 85, "Morocco": 3, "Exports": 12})
    c, t = a.get("country_risk_premium"), a.get("terminal_country_risk_premium")
    eg = statistics.fmean(v for _, v, _ in F.crp_history("Egypt")["editions"])
    mo_today = F.damodaran()["countries"]["rows"]["Morocco"]["crp"]
    parts = {n: v for n, _, v in c._parts}
    want = 0.85 * eg + 0.03 * mo_today + 0.12 * parts["Exports"]      # Morocco is under its average; exports have no rating
    assert t.at(0) == pytest.approx(want, abs=1e-5) and t.at(0) < c.at(0)
    assert "Morocco" in t.reason and "Exports" in t.reason and "Kept at today's" in t.reason


@pytest.mark.parametrize("country", ["Argentina", "Morocco", "Saudi Arabia"])
def test_a_premium_at_or_below_its_own_record_is_never_raised_or_faded(offline, country):
    a = _aset(country=country)
    c, t = a.get("country_risk_premium"), a.get("terminal_country_risk_premium")
    assert t.method == "same_as_today" and t.at(0) == pytest.approx(c.at(0))
    assert "crp_fade" not in to_dcf_inputs(a)


def test_a_given_terminal_premium_wins_and_is_marked_the_users(offline):
    a = _aset(given={"terminal_country_risk_premium": 0.09, "_why": {"terminal_country_risk_premium": "IMF review"}})
    t = a.get("terminal_country_risk_premium")
    assert t.at(0) == 0.09 and t.method == "user"


# ---------------------------------------------------------------------------------------------- one terminal WACC
def test_the_shadow_model_steps_down_by_the_rate_and_the_fade_and_the_gate_sees_only_the_rate():
    base = dict(rb=100, g=0.1, m=0.2, da=0.03, capex=0.05, nwc=0.1, tax=0.225, gt=0.08, debt=10, cash=5, shares=10,
                rf=0.28, bu=0.75, erp=0.0446, kd=0.26, dw=0.2, mid=1.0, n=7, rft=0.18)
    p0, p1 = MC.Params(**base), MC.Params(**base, crpf=0.0105, dsf=0.0069)
    assert p1.dwt_rf == pytest.approx(p0.dwt) == pytest.approx(((0.8) + 0.2 * 0.775) * 0.10)
    assert p1.wacc_t == pytest.approx(p0.wacc_t - 0.8 * 0.0105 - 0.2 * 0.775 * 0.0069)


def test_the_rules_terminal_wacc_includes_the_fade(offline):
    from engines.valuation import rules as RU
    a = _aset()
    t = a.get("terminal_country_risk_premium")
    assert t is not None and t.value < a["country_risk_premium"].value
    w = 0.25
    orig = RU._wacc
    RU._wacc = lambda _a: w                           # the rules' WACC needs live inputs; pin it to test the fade alone
    try:
        dw = a["debt_weight"].at(0) if a.get("debt_weight") else 0.0
        a.assumptions.pop("terminal_country_risk_premium")
        without = _wacc_terminal(a)
        a.assumptions["terminal_country_risk_premium"] = t
        with_fade = _wacc_terminal(a)
    finally:
        RU._wacc = orig
    f = a["country_risk_premium"].value - t.value
    assert without - with_fade >= (1 - dw) * f - 1e-9 and with_fade < without


def test_a_typed_rate_is_used_throughout_with_no_fade_on_top():
    A = {"risk_free": 0.25, "crp_fade": 0.01, "ds_fade": 0.007}
    SN._terminal_rate(A, {}, {"risk_free": 0.25})
    assert "crp_fade" not in A and "ds_fade" not in A and A["risk_free_terminal"] == 0.25


def _evaluate(path, name):
    """The value of a defined name, the workbook's formulas evaluated (no LibreOffice)."""
    import formulas
    xl = formulas.ExcelModel().loads(str(path)).finish()
    sol = xl.calculate()
    wb = load_workbook(path)
    dn = wb.defined_names[name]
    sheet, ref = next(iter(dn.destinations))
    key = next(k for k in sol if k.upper().endswith(f"{sheet.upper()}'!{ref.replace('$', '').upper()}"))
    return float(sol[key].value[0][0])


def test_the_edita_workbook_carries_the_fade_on_inputs_and_in_its_terminal_wacc(tmp_path, offline):
    spec = json.loads((FX / "edita_spec.json").read_text())
    fin, probs = SN.financials_from_spec(copy.deepcopy(spec), tmp_path / "e.json")
    assert fin, probs
    res = SN.build_dcf(fin, tmp_path / "Edita.xlsx", company="Edita",
                       market={"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
                               "answers": {"shares_outstanding_m": 2094.5}})
    wb = load_workbook(res["path"])
    rows = {r[0]: r for r in wb["Inputs"].iter_rows(values_only=True) if r and isinstance(r[0], str)}
    cf = rows["Country risk premium fade by perpetuity, on equity (today's less terminal)"]
    df = next(v for k, v in rows.items() if k.startswith("Sovereign default spread fade by perpetuity"))
    assert cf[1] > 0 and 0 < df[1] < cf[1]
    assert "own average premium across Damodaran's January editions since 2012" in " ".join(str(x) for x in cf if x)
    dcf = wb["DCF"]
    f = next(r[1] for r in dcf.iter_rows() if r[0].value and str(r[0].value).startswith("Terminal WACC"))
    assert "crp_f" not in str(f.value) and f.value.count("-") >= 3          # wacc less the rate step less both fades
    p = res.get("params") or res.get("_params")
    w_t = _evaluate(res["path"], "dcf_wacc_t")
    w = _evaluate(res["path"], "dcf_wacc")
    assert w - w_t > 0
    if p is not None:
        assert w_t == pytest.approx(p.wacc_t, abs=1e-6)


def test_every_integrity_check_still_fails_when_tampered_with_the_fade_on(tmp_path, offline, monkeypatch):
    """The fade adds Inputs and DCF rows: each integrity check on the Checks tab must still trip when what it reads
    is tampered with (none ties by construction)."""
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets import falsify as FA
    from meshpool_harness.office_runtime import Unavailable
    spec = json.loads((FX / "edita_spec.json").read_text())
    fin, probs = SN.financials_from_spec(copy.deepcopy(spec), tmp_path / "e.json")
    res = SN.build_dcf(fin, tmp_path / "Edita.xlsx", company="Edita",
                       market={"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
                               "answers": {"shares_outstanding_m": 2094.5}})
    try:
        rows = FA.falsify(res["path"])
    except Unavailable:
        pytest.skip("no LibreOffice to recalculate with")
    assert rows and all(r["fails"] for r in rows), [(r["label"], r["why"]) for r in rows if not r["fails"]]
