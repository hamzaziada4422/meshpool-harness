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
    assert [f.code for f in rf.flags] == ["short_tenor"]          # the longest fixed bond in the auction is 3 years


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
    assert len(found) == len(V.ASSUMPTION_KEYS)
    assert "Placeholder" not in text


# ---------------------------------------------------------------------------------------------- test 5, routing
def test_a_bank_is_refused_not_valued_as_a_company(tmp_path):
    with pytest.raises(ValueError, match="excess equity return"):
        SN.build_dcf(_egp(), tmp_path / "bank.xlsx", market={"country": "Egypt", "industry": "Banks (Regional)"})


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
