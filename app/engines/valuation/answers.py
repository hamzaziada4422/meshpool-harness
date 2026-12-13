"""Answers to the build's questions, cleaned before they touch the model. A person types "21%" or 21 for a rate,
665107268 for a share count asked in millions, 31/12/2026 for a date; a model can send a negative amount. Each answer
is parsed to what the key means, units are read the way a person writes them, and an answer that cannot be right is
set aside with the reason, so the question is asked again instead of a wrong number reaching the file or the build
stopping.

    clean, issues = clean_answers(answers, fin)     # issues: [{"key", "given", "why"}]
"""
from __future__ import annotations

import datetime as dt
import re

RATES = ("local_yield", "nwc_long_run", "capex_end", "fixed_long_run", "ebitda_margin_end", "terminal_growth")
AMOUNTS = ("debt_m", "cash_m", "nci_m", "investments_m", "leases_m", "dividends_since_m", "year1_revenue_m",
           "staff_obligations_m", "ytd_revenue_m", "ytd_revenue_prior_m")
DATES = ("valuation_date",)
READ = set(RATES) | set(AMOUNTS) | set(DATES) | {"shares_outstanding_m", "other_income_operating", "listed",
                                                 "market_price", "revenue_mix", "reason_market", "reason_methods", "industry",
                                                 "confirm", "accept", "value_drivers", "deal",
                                                 "corporate_events", "growth_checklist",
                                                 # 0.0.34: the months reported this year anchor the first forecast year
                                                 "ytd_months", "ytd_year", "ytd_source"}
KNOWN = READ


def _num(v):
    """A number from 21, "21", "21%", "1,404.5", "EGP 1.4bn" (bn and m read as millions); None when there is none."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if not isinstance(v, str):
        return None
    s = v.strip().lower().replace(",", "")
    m = re.search(r"-?\d+(\.\d+)?", s)
    if not m:
        return None
    x = float(m.group(0))
    if re.search(r"(?<![a-z])(bn|billion)\b|مليار", s):
        x *= 1000
    elif re.search(r"(?<![a-z])(thousand|k)\b|ألف|الف", s):
        x /= 1000
    return x


def _rate(v):
    x = _num(v)
    if x is None:
        return None
    pct = isinstance(v, str) and "%" in v
    if not pct and x == 1:
        return None                      # 1 could be 100% or 1%: asked again
    return x / 100 if pct or x > 1 else x


def _date(v):
    if isinstance(v, dt.date):
        return v
    s = str(v or "").strip()
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y/%m/%d", "%d %B %Y", "%d %b %Y", "%B %d, %Y"):
        try:
            return dt.datetime.strptime(s[:20], f).date()
        except ValueError:
            continue
    return None


WORD = re.compile(r"[A-Za-z\u0600-\u06FF]{4,}")


def substantive(v) -> bool:
    """A sentence that says something: 30 characters or more, and at least four different words of four letters or
    more (filler such as "xx yy zz" or a word repeated does not count)."""
    if not isinstance(v, str) or len(v.strip()) < 30:
        return False
    words = {w.lower() for w in WORD.findall(v)}
    return len(words) >= 4


def _bool(v):
    if isinstance(v, bool):
        return v
    t = str(v).strip().lower()
    return True if t in ("true", "yes", "y", "1", "نعم") else False if t in ("false", "no", "n", "0", "لا") else None


def _ni_m(fin):
    v = fin.value("net_income", fin.years[-1])
    return abs(v) * fin.scale / 1e6 if v else None


def implied_shares_m(fin):
    """Profit / basic EPS in millions: what a share count should be near (the weighted average, after appropriations)."""
    last = fin.years[-1]
    ni, eps = fin.value("net_income", last), fin.value("eps", last)
    if ni and eps and eps > 0 and ni > 0:
        return ni * fin.scale / eps / 1e6
    return None


# near-names a model writes for a key the build reads (Oriental Weavers, 11 Dec 2026: capex_pct_revenue 0.035 was
# dropped as "not read" and a 5% placeholder shipped); each is read as its key, with its source, when the key is absent
ALIASES = {"capex_pct_revenue": "capex_end", "capex_pct": "capex_end", "capex_to_revenue": "capex_end",
           "capex_revenue": "capex_end", "capex_pct_of_revenue": "capex_end", "capex_percent_revenue": "capex_end",
           "capex_to_sales": "capex_end", "capex_pct_sales": "capex_end", "capex_intensity": "capex_end",
           "capex_pct_end": "capex_end", "capex_end_pct": "capex_end",
           "nwc_pct_revenue": "nwc_long_run", "nwc_to_revenue": "nwc_long_run", "working_capital_pct_revenue": "nwc_long_run",
           "ebitda_margin_long_run": "ebitda_margin_end",
           "terminal_ebitda_margin": "ebitda_margin_end", "long_run_ebitda_margin": "ebitda_margin_end",
           "fixed_assets_pct_revenue": "fixed_long_run", "fixed_to_revenue": "fixed_long_run",
           "industry_detail": "industry", "industry_name": "industry", "damodaran_industry": "industry"}


def _aliased(a: dict) -> dict:
    out = dict(a)
    for k, v in a.items():
        base, src = (k[:-7], True) if k.endswith("_source") else (k, False)
        to = ALIASES.get(base)
        if not to:
            continue
        key = to + ("_source" if src else "")
        if key not in out and (src or to not in a):
            out[key] = v
        out.pop(k, None)
    return out


def _capex_from_history(a: dict, fin) -> None:
    """0.0.33: capex given by year ({"2023": 670, "2024": 3100}, Oriental Weavers rm12) becomes capex_end, the share
    of revenue the build reads: the mean of capex over that year's revenue (both in millions), when the statements
    hold the revenue and the share is a plausible 0-50%. The history itself is then consumed, not reported as unread."""
    h = a.get("capex_history")
    if not isinstance(h, dict) or "capex_end" in a or fin is None:
        return
    shares = []
    for y, c in h.items():
        m = re.search(r"(19|20)\d\d", str(y))
        cv = _num(c)
        if not m or cv is None:
            continue
        try:
            rv = fin.value("revenue", int(m.group(0)))
        except Exception:                                  # noqa: BLE001 - a year the statements do not hold
            rv = None
        if rv:
            rm = abs(rv) * fin.scale / 1e6
            if rm > 0:
                shares.append(abs(cv) / rm)
    if shares and 0 < sum(shares) / len(shares) <= 0.5:
        a["capex_end"] = round(sum(shares) / len(shares), 4)
        a.setdefault("capex_end_source", a.get("capex_history_source") or "the capex history given, over reported revenue")
        a.pop("capex_history", None)
        a.pop("capex_history_source", None)


def clean_answers(answers: dict | None, fin=None, year_end: dt.date | None = None) -> tuple:
    a = _aliased(dict(answers or {}))
    _capex_from_history(a, fin)
    out, issues = {}, []

    def drop(k, why):
        issues.append({"key": k, "given": a.get(k), "why": why})

    for k, v in a.items():
        if k in ("value_drivers", "deal", "corporate_events", "growth_checklist"):   # checked by their own modules
            from engines.valuation import corporate_events as _CE
            from engines.valuation import growth_checklist as _GC
            from engines.valuation import value_drivers as _VD
            from engines.sheets import returns as _RT
            got, why = {"value_drivers": _VD.clean, "deal": _RT.clean, "corporate_events": _CE.clean,
                        "growth_checklist": _GC.clean}[k](v)
            if got is None:
                drop(k, why)
            else:
                out[k] = got
                if why:
                    issues.append({"key": k, "given": "(some items)", "why": why})
            continue
        if k == "industry":
            if isinstance(v, str) and v.strip():
                out[k] = v.strip()
            else:
                drop(k, "not an industry name")
            continue
        if k == "market_price":
            x = _num(v)
            if x is None or x <= 0:
                drop(k, "not a share price")
            else:
                out[k] = x
            continue
        if k in ("other_income_operating", "listed"):
            b = _bool(v)
            if b is None:
                drop(k, "not a yes or no")
            else:
                out[k] = b
            continue
        if k.startswith("reason_"):
            if not substantive(v):
                drop(k, "a reason needs a sentence that says why (several real words, 30 characters or more)")
            else:
                out[k] = v.strip()
            continue
        if k == "revenue_mix":
            if not isinstance(v, dict):
                drop(k, "not a split by country or region")
                continue
            try:
                vals = {str(n): float(w) for n, w in v.items()}
            except (TypeError, ValueError):
                drop(k, "the shares are not numbers")
                continue
            if any(w < 0 for w in vals.values()) or sum(vals.values()) <= 0:
                drop(k, "shares cannot be negative and must add to more than zero")
                continue
            tot = sum(vals.values())
            out[k] = {n: w / tot for n, w in vals.items() if w > 0}
            continue
        if k == "accept":                         # names of findings the caller accepts, e.g. ["ronic"]
            if isinstance(v, str) and v.strip():
                out[k] = [v.strip()]
            elif isinstance(v, (list, tuple)) and all(isinstance(x, str) for x in v):
                out[k] = [x.strip() for x in v if x.strip()]
            elif v not in (None, [], ""):          # seen: accept=true. A yes with no name accepts nothing
                drop(k, 'accept takes the names of what you accept, for example ["ronic"]')
            continue
        if k == "_by_model" or k == "confirm":    # the model's record is checked by its signature; no other
            out[k] = v                            # underscore key is the caller's to set
            continue
        if k == "_build_gaps" and isinstance(v, list):     # the call's own record of inputs left out (the engine sets it)
            out[k] = [str(x)[:300] for x in v][:12]
            continue
        if k.startswith("_"):
            continue
        if k.endswith("_source") and isinstance(v, str):      # where a figure came from: shown beside it on Inputs
            out[k] = v.strip()
            continue
        if k in ("peer_multiples", "precedents") and isinstance(v, list):
            good = []                    # researched peers or deals: each needs a name, a multiple and a source with a date
            for d in v:
                x = d if isinstance(d, dict) else {}
                m = _num(x.get("ev_ebitda"))
                nmx = str(x.get("name") or x.get("target") or "").strip()
                if m is None or not 0.5 <= m <= 80 or not nmx or len(str(x.get("source") or "").strip()) < 12:
                    drop(k, "each entry needs a name, ev_ebitda between 0.5 and 80, and a source with a date")
                    continue
                good.append({**x, "ev_ebitda": m})
            if good:
                out[k] = good
            continue
        if k in ("price_range_52w", "broker_targets") and isinstance(v, dict):
            lo, hi = _num(v.get("low")), _num(v.get("high"))
            if lo is None or hi is None or lo <= 0 or hi < lo or len(str(v.get("source") or "").strip()) < 12:
                drop(k, "give low and high (low at most high) and a source with a date")
            else:
                med = _num(v.get("median"))
                out[k] = {"low": lo, "high": hi, **({"median": med} if med else {}), "source": str(v["source"]).strip()}
            continue
        if k == "method_weights" and isinstance(v, dict):
            out[k] = {a: float(b) for a, b in v.items() if a in ("dcf", "multiples", "precedents") and _num(b) is not None and 0 <= _num(b) <= 1}
            continue
        if k in ("revenue_method", "market_triangulation", "primary_method", "primary_method_reason") and isinstance(v, str):
            out[k] = v.strip()          # why this build for this business; top-down vs bottom-up vs consensus, in words
            continue
        if k == "market_cagr":
            r = _rate(v)
            if r is None or not -0.10 <= r <= 0.6:
                drop(k, "the blended market growth rate must be between -10% and 60% a year")
            else:
                out[k] = r
            continue
        if k == "ronic":
            r = _rate(v)
            if r is None or not 0.02 <= r <= 0.6:
                drop(k, "return on new capital must be between 2% and 60%")
            else:
                out[k] = r
            continue
        if k in RATES:
            r = _rate(v)
            if r is None:
                drop(k, "not a rate")
            elif not (0.0 < r < 0.8 if k == "local_yield" else -0.10 <= r <= 0.5 if k == "terminal_growth"
                      else 0.0 <= r <= 1.0):
                drop(k, f"{r:.1%} is outside what this rate can be")
            else:
                out[k] = r
            continue
        if k in AMOUNTS:
            x = _num(v)
            if x is None:
                drop(k, "not an amount")
            elif x < 0:
                drop(k, "an amount cannot be negative here (give its size)")
            elif k == "dividends_since_m" and fin is not None and _ni_m(fin) and x > 1.5 * _ni_m(fin):
                drop(k, f"{x:,.0f} m is more than one and a half times last year's profit ({_ni_m(fin):,.0f} m)")
            else:
                out[k] = x
            continue
        if k == "shares_outstanding_m":
            x = _num(v)
            if x is None or x <= 0:
                drop(k, "not a share count")
                continue
            imp = implied_shares_m(fin) if fin is not None else None
            if x > 1e5 and (imp is None or abs(x / 1e6 / imp - 1) < abs(x / imp - 1)):
                x = x / 1e6                       # typed in shares, asked in millions
            if imp and not 0.5 <= x / imp <= 2:
                drop(k, f"{x:,.1f} m is far from profit / EPS ({imp:,.1f} m): check the units")
                continue
            if imp and not 0.85 <= x / imp <= 1.15:
                out["_shares_check"] = (x, imp)       # close enough to use, far enough to confirm with a reason
            out[k] = x
            continue
        if k in DATES:
            d = _date(v)
            if d is None:
                drop(k, "not a date (use YYYY-MM-DD)")
            elif year_end and d < year_end:
                drop(k, f"{d} is before the last year end ({year_end}): the value cannot be dated earlier")
            else:
                out[k] = d.isoformat()
            continue
        if k in KNOWN:
            out[k] = v
        else:
            drop(k, f"this build does not read {k} (it reads: {', '.join(sorted(READ))})")
    return out, issues
