"""The pre-build check (engines/valuation/prebuild.py): the assumptions held to the release gate's bands before the
workbook is written. Unit cases, then a measurement over the scanned-statement DCF fixtures: how many of the economic
findings the gate reports after the build the check had already caught before it (printed with -s)."""
from __future__ import annotations

import copy

import pytest

from engines.sheets import market_check as MC
from engines.sheets import scanned as SN
from engines.valuation import gate as GT
from engines.valuation import prebuild as PB


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _p(**kw):
    base = dict(rb=1000.0, g=0.06, m=0.25, da=0.04, capex=0.05, nwc=0.10, tax=0.25, gt=0.03, debt=300.0, cash=100.0,
                shares=100.0, rf=0.045, bu=0.9, erp=0.05, kd=0.06, dw=0.2, mid=1.0, n=5)
    base.update(kw)
    return MC.Params(**base)


def test_an_exit_multiple_no_buyer_pays_is_fixed_when_not_given_and_flagged_when_given():
    A = {"exit_multiple": 40.0, "_ind_mult": 9.0, "risk_free": 0.045, "terminal_growth": 0.03}
    res = PB.check(_p(), A)
    lo, hi, _ = GT.sector_band(9.0)
    assert A["exit_multiple"] == pytest.approx(hi)
    assert res["fixes"] and "40.0x" in res["fixes"][0]
    A2 = {"exit_multiple": 40.0, "_ind_mult": 9.0}
    res2 = PB.check(_p(), A2, given={"exit_multiple": 40.0})
    assert A2["exit_multiple"] == 40.0                  # the user's figure is never changed
    assert any(f["code"] == "exit_input" and f["severity"] == "block" for f in res2["findings"])


def test_one_rate_everywhere_and_the_bridge_are_flagged():
    A = {"risk_free": 0.04, "risk_free_terminal": 0.05, "cost_of_debt": 0.03, "terminal_growth": 0.05,
         "_debt_m": 600.0}
    res = PB.check(_p(gt=0.03), A, statements={"debt": 300.0, "cash": 100.0})
    msgs = " ".join(f["message"] for f in res["findings"])
    assert "terminal risk-free" in msgs and "cost of debt" in msgs and "at or above" in msgs
    assert any(f["code"] == "bridge_ties" for f in res["findings"])
    assert "Found before the build" in PB.summary(res)


def test_growth_at_the_discount_rate_is_a_block_not_a_crash():
    res = PB.check(_p(gt=0.20), {"risk_free": 0.045})
    assert res["codes"] == ["wacc_vs_g"] and res["blocks"] == 1


def test_the_gate_and_the_check_agree_on_a_sound_model():
    res = PB.check(_p(), {"exit_multiple": 9.0, "_ind_mult": 9.0, "risk_free": 0.045, "cost_of_debt": 0.06,
                          "terminal_growth": 0.03})
    assert not res["fixes"]
    assert res["blocks"] == 0


ECON = {"exit_multiple", "methods", "ronic", "reinvestment", "terminal_fcf", "tv_share", "ev_vs_cash", "rate_step",
        "rate_step_far", "wacc_vs_g", "market_extreme"}


def _cases():
    import test_market_check as TM
    mkt = dict(TM.MKT)
    synth_ans = {"local_yield": 0.21, "shares_outstanding_m": 500.0, "revenue_mix": {"Egypt": 1.0},
                 "dividends_since_m": 0.0}
    synth_mkt = {"country": "Egypt", "industry": "Furn/Home Furnishings", "valuation_date": "2026-03-31",
                 "market_price": 16.0}
    return [
        ("ORWE, first build", TM._orwe_full, {**mkt, "answers": {}}),
        ("ORWE, working capital answered", TM._orwe_full,
         {**mkt, "answers": {"nwc_long_run": 0.30, "reason_methods": "a higher cost of capital than the sector's"}}),
        ("ORWE, fixed assets read", lambda: TM._orwe_full(fixed=True), {**mkt, "answers": {"nwc_long_run": 0.30}}),
        ("Synthetic, base", TM._synth, {**synth_mkt, "answers": dict(synth_ans)}),
        ("Synthetic, fast growth", lambda: TM._synth(g=0.15, m=0.30), {**synth_mkt, "answers": dict(synth_ans)}),
        ("Synthetic, thin margin", lambda: TM._synth(m=0.08, capex=0.07), {**synth_mkt, "answers": dict(synth_ans)}),
        ("Synthetic, heavy working capital", lambda: TM._synth(nwc=0.45), {**synth_mkt, "answers": dict(synth_ans)}),
        ("Synthetic, no market price", TM._synth, {**{k: v for k, v in synth_mkt.items() if k != "market_price"},
                                                   "answers": dict(synth_ans)}),
    ]


def test_measure_the_pre_build_check_on_the_dcf_fixtures(tmp_path):
    """Runs the full build on each fixture and counts the gate's economic findings (block and review) that the
    pre-build check had already reported before the workbook was written. The check must catch every block the gate
    raises on these fixtures and most of its economic reviews."""
    rows, caught, total, b_caught, b_total = [], 0, 0, 0, 0
    for i, (name, fin, market) in enumerate(_cases()):
        d = tmp_path / f"c{i}"
        d.mkdir()
        res = SN.build_dcf(fin(), d / "dcf.xlsx", market=copy.deepcopy(market), company="Fixture Co")
        pre = res.get("prebuild") or {}
        pre_codes = set(pre.get("codes") or [])
        g = res["gate"]
        gb = {b["code"] for b in g["block"]} & ECON
        gr = {r["code"] for r in g["review"]} & ECON
        hit_b, hit_r = gb & pre_codes, gr & pre_codes
        caught += len(hit_b) + len(hit_r)
        total += len(gb) + len(gr)
        b_caught += len(hit_b)
        b_total += len(gb)
        rows.append(f"{name}: gate blocks {sorted(gb)} reviews {sorted(gr)}; caught before the build "
                    f"{sorted(hit_b | hit_r)}; fixes {len(pre.get('fixes') or [])}; pre-build-only "
                    f"{sorted(pre_codes - gb - gr)}")
    report = "\n".join(rows) + (f"\nPre-build check caught {caught} of {total} gate economic findings "
                                f"({b_caught} of {b_total} blocks) on {len(rows)} fixtures.")
    print(report)
    assert b_caught == b_total, report
    assert total == 0 or caught / total >= 0.75, report
