"""Market calibration: when the DCF and the market disagree, say by how much each single assumption would have to move
to close the gap, ranked by how small that move is, and screen the value for a method error before it is read as an
opportunity.

    rows = bridge(p, target=21.30, exit_multiple=7.5)     # growth, margin, WACC, terminal growth, exit multiple,
                                                          # share count, net debt: model value, value needed, moves
    s = sanity(p, fin, price=21.30, sector=10.7, peers=[...], history={...})   # implied multiples and ROIC
    explain(rows, s, dcf=5.39, price=21.30, cur="EGP")     # the sentence for the reply

A "move" is the change an assumption needs divided by a plausible swing for it (3 points of growth or margin, 2 of
WACC, 1 of terminal growth, a fifth of the exit multiple, a tenth of the share count, a tenth of enterprise value of net
debt): the assumption needing the fewest moves is the most likely single explanation of the gap. The sanity screen
puts the value's EV/EBITDA, P/E and EV / invested capital beside the market's, the sector's, named peers' and the
company's own history, and beside what a business with this return on capital is worth at this WACC. A value far below
all of them for a business that earns more than its cost of capital is flagged as a likely method error (discount
rate, units, share count, net debt) first.

Everything is computed with market_check's own functions, which the workbook's shadow DCF reproduces (Reverse DCF tab).
"""
from __future__ import annotations

import dataclasses
import math
import statistics

from engines.sheets import market_check as MC

SWING = {"g": 0.03, "m": 0.03, "w": 0.02, "gt": 0.01, "exit": 0.20, "shares": 0.10, "net_debt": 0.10}
LABEL = {"g": "Revenue growth, first forecast year", "m": "EBITDA margin", "w": "WACC", "gt": "Terminal growth",
         "exit": "Exit multiple (EV / EBITDA, exit-multiple value)", "shares": "Share count (millions)",
         "net_debt": "Net debt and other claims (millions)"}
FMT = {"g": "pct", "m": "pct", "w": "pct", "gt": "pct", "exit": "x", "shares": "num", "net_debt": "usd"}
METHOD_ERROR_FACTOR = 0.5         # the value's EV/EBITDA under half of every comparator ...
ROIC_OVER_WACC = 0.0              # ... for a business earning more than its cost of capital: check the method first
UNIT_FACTOR = 8.0                 # the value and the market capitalisation this many times apart: units or shares


def _ok(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


# ------------------------------------------------------------------------------------------------ exit-multiple value
def exit_value(p, em: float) -> float | None:
    """Value per share by the exit-multiple method (the DCF tab's dcf_per_share_exit), Python side."""
    if not p.shares or p.wacc <= p.gt:
        return None
    w = p.wacc
    pv = sum(MC._fcf(p, p.g, p.m, t) * math.exp(-MC.disc_exp(p, t, w)) for t in range(1, p.n + 1))
    ebitda_n = MC._rev(p, p.g, p.n) * (p.m + p.dm)
    ev = pv + ebitda_n * em * math.exp(-MC.disc_exp(p, p.n, w, year_end=True))
    return MC.roll_equity(p, ev - p.debt + p.cash) / p.shares


def exit_needed(p, em: float, target: float) -> float | None:
    """The exit multiple at which the exit-multiple value per share equals target (the value is linear in it)."""
    v1, v0 = exit_value(p, em), exit_value(p, 0.0)
    if v1 is None or v0 is None or abs(v1 - v0) < 1e-12:
        return None
    m = em * (target - v0) / (v1 - v0)
    return m if m > 0 else None


def net_debt_needed(p, target: float) -> float | None:
    """Net debt (debt and claims less cash and investments) at which the value per share equals target."""
    ev = MC.ev_of(p)
    if not _ok(ev) or not p.shares or p.nci_s >= 1:
        return None
    eq_roll = target * p.shares + p.div
    eq_parent = eq_roll / (1 + p.ke) ** p.stub if p.stub else eq_roll
    eq = (eq_parent - p.inv * p.nci_s) / (1 - p.nci_s)
    return ev - eq


# ------------------------------------------------------------------------------------------------ the bridge
def bridge(p, target: float, exit_multiple: float | None = None) -> list:
    """Each single assumption that could close the gap to target, others held: {var, label, model, needed, moves,
    fmt}, ranked by moves (fewest first; an assumption that cannot reach the target last)."""
    base = MC.price_of(p)
    out = []
    cur = {"g": p.g, "m": p.m, "w": p.wacc, "gt": p.gt}
    for v in ("g", "m", "w", "gt"):
        need = MC.solve(p, target, v)
        out.append({"var": v, "model": cur[v], "needed": need,
                    "moves": abs(need - cur[v]) / SWING[v] if need is not None else None})
    if exit_multiple and exit_multiple > 0:
        need = exit_needed(p, exit_multiple, target)
        out.append({"var": "exit", "model": exit_multiple, "needed": need,
                    "moves": abs(need / exit_multiple - 1) / SWING["exit"] if need is not None else None})
    if p.shares and base and target:
        need = p.shares * base / target if base > 0 else None
        out.append({"var": "shares", "model": p.shares, "needed": need,
                    "moves": abs(need / p.shares - 1) / SWING["shares"] if need else None})
    nd = net_debt_needed(p, target)
    ev = MC.ev_of(p)
    nd0 = p.debt - p.cash
    out.append({"var": "net_debt", "model": nd0, "needed": nd,
                "moves": abs(nd - nd0) / (SWING["net_debt"] * abs(ev)) if nd is not None and _ok(ev) and ev else None})
    for r in out:
        r["label"], r["fmt"] = LABEL[r["var"]], FMT[r["var"]]
    out.sort(key=lambda r: (r["moves"] is None, r["moves"] if r["moves"] is not None else 0))
    for i, r in enumerate(out, 1):
        r["rank"] = i if r["moves"] is not None else None
    return out


# ------------------------------------------------------------------------------------------------ the sanity screen
def invested_capital(fin) -> tuple[float | None, str]:
    """Operating invested capital at the last year end (millions): fixed assets and intangibles plus trade working
    capital; else equity plus debt less cash."""
    y = fin.years[-1]
    m = fin.scale / 1e6
    v = lambda k: fin.value(k, y)  # noqa: E731
    if v("ppe") is not None and all(v(k) is not None for k in ("receivables", "inventory", "payables")):
        ic = (abs(v("ppe")) + abs(v("intangibles") or 0) + abs(v("receivables")) + abs(v("inventory"))
              - abs(v("payables"))) * m
        return ic, "fixed assets, intangibles and trade working capital"
    if v("total_equity") is not None:
        debt = sum(abs(v(k) or 0) for k in ("short_debt", "long_debt", "lease_liab"))
        ic = (v("total_equity") + debt - abs(v("cash") or 0)) * m
        return ic, "equity plus debt less cash"
    return None, ""


def roic(fin, tax: float) -> float | None:
    """After-tax operating return on the year's invested capital."""
    from engines.sheets.scanned import ebitda_of
    y = fin.years[-1]
    m = fin.scale / 1e6
    ebit = fin.value("operating_income", y)
    if ebit is None:
        e, da = ebitda_of(fin, y), fin.value("da", y)
        ebit = e - abs(da) if e is not None and da is not None else None
    ic, _ = invested_capital(fin)
    if ebit is None or not ic or ic <= 0:
        return None
    return ebit * m * (1 - tax) / ic


def justified_ev_ebitda(p, r: float | None) -> float | None:
    """What a business with return on capital r, growing at terminal growth, is worth per unit of EBITDA at this WACC
    (the value driver formula: NOPAT x (1 - g / ROIC) / (WACC - g), on next year's NOPAT)."""
    wt, g = p.wacc_t, p.gt
    if r is None or r <= g or wt <= g or not p.m:
        return None
    nopat_share = (p.m + p.dm - p.da) * (1 - p.tax) / (p.m + p.dm) if p.m + p.dm > 0 else None
    if nopat_share is None or nopat_share <= 0:
        return None
    return nopat_share * (1 + g) * (1 - g / r) / (wt - g)


def wacc_for_multiple(p, multiple: float) -> float | None:
    """The WACC at which the DCF's EV / EBITDA (last actual year) equals multiple, other inputs held."""
    if not p.ebitda_ltm or p.ebitda_ltm <= 0:
        return None
    target_ev = multiple * p.ebitda_ltm
    lo, hi = p.gt + p.dwt + 0.005, 1.0
    f = lambda w: MC.ev_of(p, w=w) - target_ev  # noqa: E731
    flo, fhi = f(lo), f(hi)
    if not (_ok(flo) and _ok(fhi)) or flo * fhi > 0:
        return None
    for _ in range(60):
        mid = (lo + hi) / 2
        if f(mid) * flo > 0:
            lo, flo = mid, f(mid)
        else:
            hi = mid
    return (lo + hi) / 2


def sanity(p, fin, price: float | None = None, sector: float | None = None, peers=None, history: dict | None = None,
           shares_implied: float | None = None, infl_long: float | None = None, wacc_band: tuple | None = None) -> dict:
    """The value's multiples beside the comparators, the return on capital, and the method checks to run first."""
    ev = MC.ev_of(p)
    dcf_ps = MC.price_of(p) if p.shares else None
    out = {"rows": [], "checks": [], "method_error": False, "roic": None, "comparators": {}}
    e_ltm = p.ebitda_ltm if p.ebitda_ltm and p.ebitda_ltm > 0 else None
    mult = ev / e_ltm if e_ltm and _ok(ev) else None
    out["ev_ebitda"] = mult
    comps = {}
    if price and p.shares and e_ltm:
        mcap = price * p.shares
        comps["market"] = (mcap + p.debt + (p.nci_b if p.nci_s else 0.0) - p.cash) / e_ltm
    if sector:
        comps["sector"] = float(sector)
    pm = [float(x["ev_ebitda"]) for x in (peers or []) if isinstance(x, dict) and _ok(x.get("ev_ebitda"))]
    if pm:
        comps["peers"] = statistics.median(pm)
    hm = [float(v) for v in ((history or {}).get("ev_ebitda") or {}).values() if _ok(v)]
    if hm:
        comps["history"] = statistics.median(hm)
    comps = {k: v for k, v in comps.items() if v and v > 0}
    out["comparators"] = comps
    out["rows"].append({"key": "ev_ebitda", "label": "EV / EBITDA, last actual year", "dcf": mult, **comps})
    ni = p.net_income_ltm
    if ni and ni > 0 and p.shares:
        eps = ni / p.shares
        row = {"key": "pe", "label": "P / E, last actual year", "dcf": dcf_ps / eps if dcf_ps else None}
        if price:
            row["market"] = price / eps
        hp = [float(v) for v in ((history or {}).get("pe") or {}).values() if _ok(v)]
        if hp:
            row["history"] = statistics.median(hp)
        out["rows"].append(row)
    ic, ic_how = invested_capital(fin)
    r = roic(fin, p.tax)
    out["roic"], out["ic"], out["ic_how"] = r, ic, ic_how
    jm = justified_ev_ebitda(p, min(r, 0.6) if r else None)
    out["justified_ev_ebitda"] = jm
    if ic and ic > 0 and _ok(ev):
        row = {"key": "ev_ic", "label": "EV / invested capital", "dcf": ev / ic}
        if price and p.shares:
            row["market"] = (price * p.shares + p.debt - p.cash) / ic
        if r and r > p.gt and p.wacc_t > p.gt:
            row["justified"] = (min(r, 0.6) - p.gt) / (p.wacc_t - p.gt)
        out["rows"].append(row)
    low_vs = [k for k, v in comps.items() if mult is not None and mult < METHOD_ERROR_FACTOR * v]
    earns = r is not None and r > p.wacc + ROIC_OVER_WACC
    if mult is not None and comps and len(low_vs) == len(comps) and (earns or r is None):
        out["method_error"] = True
    # the checks, in the order to run them
    checks = []
    w_need = wacc_for_multiple(p, statistics.median(list(comps.values()))) if comps else None
    real_w = (1 + p.wacc) / (1 + infl_long) - 1 if infl_long is not None else None
    band_hi = wacc_band[1] if wacc_band else None
    if w_need is not None and (p.wacc - w_need) > 0.02 or (band_hi is not None and p.wacc > band_hi) \
            or (real_w is not None and real_w > 0.12):
        checks.append({"code": "discount_rate", "text": (
            f"the discount rate: WACC {p.wacc:.1%}"
            + (f" ({real_w:.1%} real against {infl_long:.1%} long-run inflation)" if real_w is not None else "")
            + (f", above the {band_hi:.1%} top of its band" if band_hi is not None and p.wacc > band_hi else "")
            + (f"; the comparators' {statistics.median(list(comps.values())):.1f}x EBITDA needs {w_need:.1%}"
               if w_need is not None else "")
            + ". A local-currency rate that already carries country risk must not add the country premium again")})
    if price and p.shares and dcf_ps and dcf_ps > 0:
        fac = max(dcf_ps / price, price / dcf_ps)
        if fac >= UNIT_FACTOR:
            p10 = 10 ** round(math.log10(fac))
            checks.append({"code": "units", "text": (
                f"the units: the value per share and the price are {fac:,.0f} times apart"
                + (f", close to {p10:,.0f}: statements in thousands read as millions, or a share count in units "
                   "instead of millions" if p10 >= 100 else ""))})
    if shares_implied and p.shares and not 0.8 <= p.shares / shares_implied <= 1.25:
        checks.append({"code": "shares", "text": (
            f"the share count: {p.shares:,.1f} m used against {shares_implied:,.1f} m implied by profit / EPS")})
    if _ok(ev) and ev > 0 and (p.debt - p.cash) > 0.8 * ev:
        checks.append({"code": "net_debt", "text": (
            f"net debt and claims of {p.debt - p.cash:,.0f} m against an enterprise value of {ev:,.0f} m: check "
            "that leases, minorities and short-term debt are not counted twice")})
    if jm is not None and mult is not None and mult < 0.6 * jm:
        checks.append({"code": "forecast", "text": (
            f"the forecast: a business earning {r:.0%} on its capital and growing at {p.gt:.1%} is worth about "
            f"{jm:.1f}x EBITDA at this WACC, the forecast gives {mult:.1f}x: margins or reinvestment in the forecast "
            "fall away from today's")})
    out["checks"] = checks
    out["wacc_for_comparators"] = w_need
    return out


# ------------------------------------------------------------------------------------------------ in words
def _lc(s: str) -> str:
    return s[0].lower() + s[1:] if len(s) > 1 and s[1].islower() else s


def _fmt(fmt: str, x) -> str:
    if x is None:
        return "not reachable"
    return {"pct": f"{x:.1%}", "x": f"{x:.1f}x", "num": f"{x:,.1f} m", "usd": f"{x:,.0f} m"}.get(fmt, f"{x:,.2f}")


def explain(rows: list, san: dict | None, dcf: float, price: float, cur: str = "", limit: float = 0.25) -> str:
    """The calibration for the reply: the method screen first when it fails, then the ranked single explanations."""
    if not price or not dcf:
        return ""
    gap = dcf / price - 1
    parts = []
    if san and san.get("method_error"):
        comps = san.get("comparators") or {}
        cmp_txt = ", ".join(f"{k} {v:.1f}x" for k, v in comps.items())
        parts.append(
            f"Check the method before reading this as an opportunity: the value implies {san['ev_ebitda']:.1f}x EBITDA"
            + (f" for a business earning {san['roic']:.0%} on its capital against a {dataclasses_wacc(san):.1%} WACC"
               if san.get("roic") is not None and dataclasses_wacc(san) else "")
            + f", under half of every comparator ({cmp_txt}). First check "
            + ("; ".join(c["text"] for c in san.get("checks") or []) or "the discount rate, the units and the share count")
            + ".")
    if abs(gap) <= limit:
        return " ".join(parts)
    ok = [r for r in rows if r.get("moves") is not None]
    if ok:
        top = ok[0]
        line = (f"Why the value is {abs(gap):.0%} {'below' if gap < 0 else 'above'} the market price: the single "
                f"assumption that closes the gap with the smallest move is {_lc(top['label'])}"
                f" ({_fmt(top['fmt'], top['model'])} in the model; the price of {price:,.2f} {cur} needs "
                f"{_fmt(top['fmt'], top['needed'])}, {top['moves']:.1f} standard moves).")
        rest = [f"{_lc(r['label'])} {_fmt(r['fmt'], r['needed'])} (model "
                f"{_fmt(r['fmt'], r['model'])}, {r['moves']:.1f} moves)" for r in ok[1:4]]
        if rest:
            line += " Next: " + "; ".join(rest) + "."
        parts.append(line)
    return " ".join(parts)


def dataclasses_wacc(san: dict):
    return san.get("_wacc")


def with_wacc(san: dict, p) -> dict:
    san["_wacc"] = p.wacc
    return san


def flexed(p, **kw):
    """A copy of the parameters with some replaced (a helper for the tornado and the tests)."""
    return dataclasses.replace(p, **kw)
