"""The pre-build check: the assumptions held to the release gate's bands before the workbook is written, so the first
full build does not ship a finding the gate (or the MD) would only report afterwards.

    out = check(p, A, given=assumptions, statements={"debt": 812.0, "cash": 95.0})
    # {"fixes": [plain sentences], "findings": [{"code", "severity", "message"}], "codes": {...}}

It is deterministic (market_check.Params, the formulas the sheet and the gate use) and reads the bands from gate.py,
so the two can never disagree. What it does:

  fixes (only figures the user did not give):
    exit multiple outside the gate's hard band (2x to 25x)  -> moved to the edge of the sector band
  findings (flagged, never changed: each needs a judgement or an input):
    exit multiple input outside the review band (3x to 20x) or the sector band
    Gordon vs exit-multiple value per share: a gap over 20% (review) or 40% (block)
    implied exit multiple of the Gordon value outside the bands
    return on new capital in perpetuity under 1x or over 3x the terminal WACC
    terminal value outside 35% to 85% of EV
    one rate everywhere: terminal growth at or above the terminal risk-free rate, a cost of debt under the risk-free
      rate, a terminal risk-free above today's, a discount rate stepping down more than the gate allows
    the bridge: debt or cash given (or estimated) more than 15% away from the balance sheet read
"""
from __future__ import annotations

import copy
import math

BRIDGE_TIE = 0.15          # given or estimated debt / cash more than this far from the balance sheet: flagged


def _per_share_exit(p, em: float):
    from engines.sheets import market_check as MC
    w = p.wacc
    pv = sum(MC._fcf(p, p.g, p.m, t) * math.exp(-MC.disc_exp(p, t, w)) for t in range(1, p.n + 1))
    ebitda_n = MC._rev(p, p.g, p.n) * (p.m + p.dm)
    ev_x = pv + ebitda_n * em * math.exp(-MC.disc_exp(p, p.n, w, year_end=True))
    return MC.roll_equity(p, ev_x - p.debt + p.cash) / p.shares


def check(p, A: dict, given=None, statements: dict | None = None, aset=None, market_price=None) -> dict:
    """p: market_check.Params of the inputs about to be written; A: the input dict (fixes are made on it in place);
    given: the user's own figures (never changed); statements: {"debt": m, "cash": m} as read from the balance sheet."""
    from engines.sheets import market_check as MC
    from engines.valuation import gate as GT
    given = set(given or ())
    fixes, out = [], []

    def F(code, sev, msg):
        out.append({"code": code, "severity": sev, "message": msg})

    band = GT.sector_band(A.get("_ind_mult"))
    em = A.get("exit_multiple")
    if isinstance(em, (int, float)) and em > 0:
        lo, hi = GT.EXIT_MULTIPLE
        if not (lo <= em <= hi) and "exit_multiple" not in given:
            new = round(min(max(em, band[0]), band[1]), 2)
            A["exit_multiple"] = new
            fixes.append(f"The exit multiple of {em:.1f}x EBITDA was outside {lo:g}x to {hi:g}x, which no buyer pays "
                         f"for a steady-state business; it was set to {new:.1f}x, the edge of {band[2]}.")
            em = new
        elif not (lo <= em <= hi):
            F("exit_input", "block", f"Your exit multiple of {em:.1f}x EBITDA is outside {lo:g}x to {hi:g}x: say why "
                                     "or change it.")
        elif not (GT.EXIT_REVIEW[0] <= em <= GT.EXIT_REVIEW[1]) or not (band[0] <= em <= band[1]):
            F("exit_input", "review", f"The exit multiple of {em:.1f}x EBITDA is outside {band[0]:.1f}x to "
                                      f"{band[1]:.1f}x ({band[2]}): name the peers it comes from.")
    if p.wacc_t <= p.gt:
        F("wacc_vs_g", "block", f"The terminal WACC {p.wacc_t:.1%} is not above terminal growth {p.gt:.1%}: the "
                                "Gordon value is undefined.")
        return _done(fixes, out)
    ps = px = None
    if p.shares:
        try:
            ps = MC.price_of(p)
            if isinstance(em, (int, float)) and em > 0 and p.wacc > p.gt:
                px = _per_share_exit(p, float(em))
        except (ArithmeticError, ValueError, TypeError):
            ps = px = None
    q = copy.copy(p)
    gap = (ps / market_price - 1) if ps and isinstance(market_price, (int, float)) and market_price > 0 else None
    g = GT.evaluate(q, aset, None, {"per_share": ps, "per_share_exit": px, "sector_multiple": A.get("_ind_mult"),
                                     "market_gap": gap,     # market_extreme: a value 75% or more from the price
                                     "reasons": {"methods": (A.get("_answers") or {}).get("reason_methods")},
                                     "confirmed": list((A.get("_answers") or {}).get("confirm") or {}),
                                     "accepted": list((A.get("_answers") or {}).get("accept") or [])})
    keep = {"exit_multiple", "methods", "methods_reasoned", "ronic", "reinvestment", "terminal_fcf", "tv_share",
            "ev_vs_cash", "rate_step", "rate_step_far", "wacc_vs_g", "market_extreme", "wacc_build"}
    for sev, rows in (("block", g["block"]), ("review", g["review"])):
        for r in rows:
            if r["code"] in keep:
                F(r["code"], sev, r["message"])
    rf, rft = A.get("risk_free"), A.get("risk_free_terminal", A.get("risk_free"))
    kd, gt = A.get("cost_of_debt"), A.get("terminal_growth")
    if isinstance(gt, float) and isinstance(rft, float) and gt >= rft:
        F("one_rate", "block", f"Terminal growth {gt:.1%} is at or above the terminal risk-free rate {rft:.1%}: the "
                               "perpetuity outgrows the economy.")
    if isinstance(kd, float) and isinstance(rf, float) and kd < rf:
        F("one_rate", "review", f"The cost of debt {kd:.1%} is under the risk-free rate {rf:.1%}: no borrower pays "
                                "less than the government.")
    if isinstance(rft, float) and isinstance(rf, float) and rft > rf + 1e-9:
        F("one_rate", "review", f"The terminal risk-free rate {rft:.1%} is above today's {rf:.1%}: one rate, or a "
                                "sourced reason for the curve.")
    st = statements or {}
    for k, lab, mine in (("debt", "Debt", A.get("_debt_m")), ("cash", "Cash", A.get("_cash_m"))):
        read = st.get(k)
        if isinstance(mine, (int, float)) and isinstance(read, (int, float)) and read > 0 \
                and abs(mine / read - 1) > BRIDGE_TIE:
            F("bridge_ties", "review", f"{lab} in the bridge ({mine:,.0f} m) is {mine / read - 1:+.0%} from the balance "
                                       f"sheet ({read:,.0f} m): source the difference or use the statement figure.")
    return _done(fixes, out, g.get("metrics"))


def _done(fixes, out, metrics=None) -> dict:
    seen, rows = set(), []
    for r in out:                                         # one line per finding
        k = (r["code"], r["message"])
        if k not in seen:
            seen.add(k)
            rows.append(r)
    return {"fixes": fixes, "findings": rows, "codes": sorted({r["code"] for r in rows}),
            "blocks": sum(r["severity"] == "block" for r in rows), "metrics": dict(metrics or {})}


def summary(res: dict) -> str:
    """One paragraph for the reply: what was fixed and what is flagged before the build."""
    if not res or (not res.get("fixes") and not res.get("findings")):
        return ""
    parts = []
    if res.get("fixes"):
        parts.append("Fixed before the build: " + " ".join(res["fixes"]))
    if res.get("findings"):
        b = [r for r in res["findings"] if r["severity"] == "block"]
        parts.append(f"Found before the build ({len(b)} blocking, {len(res['findings']) - len(b)} to review): "
                     + " ".join(r["message"] for r in res["findings"][:6]))
    return " ".join(parts)
