"""Sanity rules on an assumption set: each one flags an assumption that is out of range or contradicts the evidence.
A rule never changes a value; it adds a Flag (REVIEW for a person to look, BLOCK when the value cannot be used).

    flags = check(aset, Yardsticks(nominal_gdp=0.105, rf_local=0.21, statutory_tax=0.225, history=history_evidence(st)))

The thresholds match engines/sheets/market_check.py (the test suite asserts it), so the research engine and the
workbook's market check judge the same way.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .inputs import summary
from .records import AssumptionSet, Flag, Severity, Status

MIN_SPREAD = 0.03        # WACC minus terminal growth (market_check.MIN_SPREAD)
TAX_TOL = 0.03           # tax rate against statutory (market_check.TAX_TOL)
BETA_RANGE = (0.3, 2.5)  # unlevered betas outside this are almost always a data error
GROWTH_FADE_GAP = 0.02   # last forecast year growth may sit this far above terminal growth before it is flagged
HIST_PAD = 0.02          # a ratio may sit this far outside the company's own historical range before it is flagged


@dataclass
class Yardsticks:
    nominal_gdp: float | None = None      # long-run nominal GDP growth in the cash-flow currency
    rf_local: float | None = None         # risk-free rate in the cash-flow currency
    statutory_tax: float | None = None
    history: dict = field(default_factory=dict)     # inputs.history_evidence()
    peer_margin: tuple | None = None      # (low, high), e.g. the peer interquartile range


def _pc(x: float) -> str:
    return f"{x * 100:.1f}%"


def _wacc(a: AssumptionSet) -> float | None:
    """WACC from the set's building blocks, as dcf_block computes it (relevered beta, CAPM, after-tax debt)."""
    need = ("risk_free", "equity_risk_premium", "beta_unlevered", "cost_of_debt", "debt_weight", "tax_rate")
    if any(a.get(k) is None or a[k].status == Status.MISSING for k in need):
        if a.get("wacc") is not None and a["wacc"].status != Status.MISSING:
            return a["wacc"].at(0)
        eq = ("risk_free", "equity_risk_premium", "beta_levered")     # a bank or insurer: the cost of equity
        if all(a.get(k) is not None and a[k].status != Status.MISSING for k in eq):
            crp = a.get("country_risk_premium")
            return (a["risk_free"].at(0) + a["beta_levered"].at(0) * a["equity_risk_premium"].at(0)
                    + (crp.at(0) if crp is not None and crp.status != Status.MISSING else 0.0))
        return None
    rf, erp, bu, kd, dw, t = (a[k].at(0) for k in need)
    if dw >= 1:
        return None
    crp = a["country_risk_premium"].at(0) if a.get("country_risk_premium") and a["country_risk_premium"].status != Status.MISSING else 0.0
    bl = bu * (1 + (1 - t) * dw / (1 - dw))
    return (1 - dw) * (rf + bl * erp + crp) + dw * kd * (1 - t)


def _wacc_terminal(a: AssumptionSet) -> float | None:
    """The terminal WACC, as the sheet computes it: WACC less the step from today's risk-free rate to the long-run one,
    on equity and on debt after tax, less the country risk premium's fade (equity) and its default spread's (debt).
    Equals the WACC when there is neither."""
    w = _wacc(a)
    if w is None:
        return w
    rt, rf = a.get("terminal_risk_free"), a.get("risk_free")
    dw = a["debt_weight"].at(0) if a.get("debt_weight") and a["debt_weight"].status != Status.MISSING else 0.0
    t = a["tax_rate"].at(0) if a.get("tax_rate") and a["tax_rate"].status != Status.MISSING else 0.0
    out = w
    if rt is not None and rf is not None and Status.MISSING not in (rt.status, rf.status):
        out -= ((1 - dw) + dw * (1 - t)) * (rf.at(0) - min(rt.at(0), rf.at(0)))
    c, ct = a.get("country_risk_premium"), a.get("terminal_country_risk_premium")
    if c is not None and ct is not None and Status.MISSING not in (c.status, ct.status) \
            and isinstance(c.at(0), (int, float)) and isinstance(ct.at(0), (int, float)) and ct.at(0) < c.at(0):
        f = c.at(0) - ct.at(0)                   # the premium's fade: on equity, and its default spread on debt
        out -= (1 - dw) * f + dw * (1 - t) * f * float(getattr(ct, "_debt_share", 0.0) or 0.0)
    return out


RULE_CODES = {"tg_above_gdp", "tg_above_rf", "wacc_below_tg", "wacc_tg_spread", "growth_not_faded", "capex_below_da",
              "tax_vs_statutory", "beta_range"}


def recheck(a: AssumptionSet, y: Yardsticks) -> list:
    """Clear the rule flags and run the rules again (after a value changed in review)."""
    for x in a.assumptions.values():
        x.flags = [f for f in x.flags if f.code not in RULE_CODES and not f.code.endswith("_vs_history")]
        if x.status == Status.FLAGGED and not any(f.severity in (Severity.REVIEW, Severity.BLOCK) for f in x.flags):
            x.status = Status.PROPOSED
    return check(a, y)


def check(a: AssumptionSet, y: Yardsticks) -> list:
    """Run every rule; flags are attached to the assumption they concern (and returned)."""
    out: list = []

    def has(k):
        return a.get(k) is not None and a[k].status != Status.MISSING

    def flag(k, code, sev, msg):
        out.append(a[k].flag(code, sev, msg) if k in a.assumptions else _set_flag(a, code, sev, msg))

    if has("terminal_growth"):
        g = a["terminal_growth"].at(0)
        if y.nominal_gdp is not None and g > y.nominal_gdp + 1e-12:
            flag("terminal_growth", "tg_above_gdp", Severity.REVIEW,
                 f"Terminal growth {_pc(g)} is above long-run nominal GDP growth of {_pc(y.nominal_gdp)}.")
        if y.rf_local is not None and g > y.rf_local + 1e-12:
            flag("terminal_growth", "tg_above_rf", Severity.REVIEW,
                 f"Terminal growth {_pc(g)} is above the {_pc(y.rf_local)} risk-free rate; Damodaran caps it there.")
        w = _wacc(a)
        if w is not None:
            if w <= g:
                flag("terminal_growth", "wacc_below_tg", Severity.BLOCK,
                     f"WACC {_pc(w)} is not above terminal growth {_pc(g)}; the terminal value is undefined.")
            elif w - g < MIN_SPREAD:
                flag("terminal_growth", "wacc_tg_spread", Severity.REVIEW,
                     f"WACC {_pc(w)} is only {_pc(w - g)} above terminal growth; keep at least {_pc(MIN_SPREAD)}.")
        if has("revenue_growth"):
            last = a["revenue_growth"].path[-1]
            if last > g + GROWTH_FADE_GAP:
                flag("revenue_growth", "growth_not_faded", Severity.REVIEW,
                     f"Revenue growth in the last forecast year is {_pc(last)} against {_pc(g)} terminal growth; "
                     "fade it so the terminal year is a steady state.")
    if has("capex_pct_revenue") and has("da_pct_revenue"):
        cap, da = a["capex_pct_revenue"].path[-1], a["da_pct_revenue"].path[-1]
        if cap < da - 1e-12:
            flag("capex_pct_revenue", "capex_below_da", Severity.REVIEW,
                 f"Capex {_pc(cap)} of revenue is below D&A {_pc(da)} in the terminal year; a growing company "
                 "cannot keep its asset base by spending less than it depreciates.")
    if has("tax_rate") and y.statutory_tax is not None:
        t = a["tax_rate"].at(0)
        if abs(t - y.statutory_tax) > TAX_TOL + 1e-12:
            flag("tax_rate", "tax_vs_statutory", Severity.REVIEW,
                 f"The tax rate {_pc(t)} is more than {TAX_TOL * 100:g} points from the {_pc(y.statutory_tax)} "
                 "statutory rate; in the terminal value the statutory (marginal) rate applies.")
    if has("beta_unlevered"):
        b = a["beta_unlevered"].at(0)
        if not BETA_RANGE[0] <= b <= BETA_RANGE[1]:
            flag("beta_unlevered", "beta_range", Severity.REVIEW,
                 f"An unlevered beta of {b:.2f} is outside {BETA_RANGE[0]} to {BETA_RANGE[1]}; check the peers and the data.")
    for key, ev in (("ebitda_margin", "ebitda_margin"), ("nwc_pct_revenue", "nwc_pct_revenue"),
                    ("da_pct_revenue", "da_pct_revenue")):
        s = summary(y.history.get(ev) or [])
        if has(key) and s:
            lo, hi = s["low"] - HIST_PAD, s["high"] + HIST_PAD
            for i, x in enumerate(a[key].path):
                if not lo <= x <= hi:
                    peer_ok = key == "ebitda_margin" and y.peer_margin and y.peer_margin[0] <= x <= y.peer_margin[1]
                    flag(key, f"{key}_vs_history", Severity.INFO if peer_ok else Severity.REVIEW,
                         f"{key.replace('_', ' ').capitalize()} {_pc(x)} (forecast year {i + 1}) is outside the "
                         f"company's {_pc(s['low'])} to {_pc(s['high'])} over {s['n']} reported year(s)"
                         + ("; it is within the peer range." if peer_ok else "; say why it changes."))
                    break
    return out


def _set_flag(a: AssumptionSet, code, sev, msg) -> Flag:
    f = Flag(code, sev, msg)
    a.flags.append(f)
    return f
