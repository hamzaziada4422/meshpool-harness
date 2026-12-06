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

RATES = ("local_yield", "nwc_long_run")
AMOUNTS = ("debt_m", "cash_m", "nci_m", "investments_m", "leases_m", "dividends_since_m")
DATES = ("valuation_date",)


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


def implied_shares_m(fin):
    """Profit / basic EPS in millions: what a share count should be near (the weighted average, after appropriations)."""
    last = fin.years[-1]
    ni, eps = fin.value("net_income", last), fin.value("eps", last)
    if ni and eps and eps > 0 and ni > 0:
        return ni * fin.scale / eps / 1e6
    return None


def clean_answers(answers: dict | None, fin=None, year_end: dt.date | None = None) -> tuple:
    a = dict(answers or {})
    out, issues = {}, []

    def drop(k, why):
        issues.append({"key": k, "given": a.get(k), "why": why})

    for k, v in a.items():
        if k.startswith("_") or k in ("confirm", "accept", "revenue_mix") or k.startswith("reason_") \
                or k == "other_income_operating":
            out[k] = v
            continue
        if k in RATES:
            r = _rate(v)
            if r is None:
                drop(k, "not a rate")
            elif not (0.0 < r < 0.8 if k == "local_yield" else 0.0 <= r <= 1.0):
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
            if imp and not 0.2 <= x / imp <= 5:
                drop(k, f"{x:,.1f} m is far from profit / EPS ({imp:,.1f} m): check the units")
                continue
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
        out[k] = v
    return out, issues
