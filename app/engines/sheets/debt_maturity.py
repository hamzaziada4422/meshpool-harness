"""The repayment profile of a company's borrowings, from the liquidity-risk maturity table of its audited statements.

0.0.34, the owner's Edita review: the debt schedule held borrowings flat, where an analyst amortises them. IFRS 7 makes
nearly every company print its borrowings' contractual cash flows by time band (less than 6 months, 6 to 12 months,
1 to 5 years, more than 5 years). Spread over the forecast years, the bands give the share of today's borrowings
repaid in each year; overdrafts, printed on their own row, are taken as rolled over.

    profile(fin, last_year, n_years) -> {"shares": [..n], "beyond": x, "overdraft_m": x or None, "page": n} or None
"""
from __future__ import annotations

import re

_BORROW = re.compile(r"(?i)^(interest.bearing\s+)?(borrowings?|bank (borrowings|loans)|(term |long.term |bank )?loans?"
                     r"( and borrowings)?|notes payable|bonds|debentures)\b")
_OVERDRAFT = re.compile(r"(?i)overdraft|credit facilit|revolving|short.term (bank )?facilit")
_NOT_DEBT = re.compile(r"(?i)lease|payable|creditors|derivative|guarantee")
_TOTAL = re.compile(r"(?i)^\s*total\b|carrying")
_YEAR = re.compile(r"(19|20)\d{2}")


def _band(header: str) -> tuple | None:
    """(from, to) in years for a maturity column header; None when the header is not a time band."""
    for part in reversed([p.strip() for p in str(header or "").split("/")]):
        h = part.lower()
        if _TOTAL.search(h) or not re.search(r"year|month|demand|within|less|more|over|between|up to|after", h):
            continue
        nums = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", h)]
        m = [n / 12 if re.search(rf"{int(n) if n.is_integer() else n}\s*months?", h) else n for n in nums]
        if re.search(r"on demand", h):
            return (0.0, 0.25)
        if re.search(r"(more|over|after|later|greater|beyond)", h) and m:
            return (m[-1], m[-1] + 5.0)
        if len(m) >= 2:
            return (m[0], m[1])
        if len(m) == 1 and re.search(r"(less|within|up to|under|not later|no later)", h):
            return (0.0, m[0])
        if len(m) == 1 and re.search(r"month", h):
            return (0.0, m[0])
    return None


def _num(pick):
    from meshpool_harness import numnorm as N
    if pick in (None, "", "-", "—", "–"):
        return 0.0 if pick in ("-", "—", "–") else None
    v = N.parse(str(pick).replace(" ", ""), None)
    return None if v is None else abs(float(v.value))


def _rows_for_year(p, year: int):
    """The rows of a maturity page that belong to the year-end block of `year` (all rows when no block is dated)."""
    rows, cur, dated = [], None, False
    for r in p.rows:
        lab = (r.label or "").strip()
        vals = [getattr(c, "pick", None) for c in getattr(r, "cells", []) or []]
        ym = _YEAR.search(lab)
        if ym and not any(_num(v) for v in vals):
            cur, dated = int(ym.group(0)), True
            continue
        rows.append((cur, r))
    return [r for y, r in rows if not dated or y == year]


def profile(fin, last_year: int, n_years: int) -> dict | None:
    from engines.sheets import statement_checks as SC
    from meshpool_harness.scanread import is_note_page
    best = None
    for p in getattr(fin, "pages", None) or []:
        if not (is_note_page(p) and getattr(p, "rows", None) and getattr(p, "columns", None)):
            continue
        bands = {i: _band(c) for i, c in enumerate(p.columns)}
        bands = {i: b for i, b in bands.items() if b}
        if len(bands) < 2:
            continue
        rows = _rows_for_year(p, last_year)
        debt = [r for r in rows if _BORROW.search((r.label or "").strip()) and not _NOT_DEBT.search(r.label or "")]
        if not debt:
            continue
        scale = SC.detect_units(getattr(p, "units", "") or "")[0] or 1.0

        def amounts(r):
            cells = getattr(r, "cells", []) or []
            return {i: _num(getattr(cells[i], "pick", None)) or 0.0 for i in bands if i < len(cells)}
        per_year = [0.0] * n_years
        beyond = 0.0
        tot = 0.0
        for r in debt:
            for i, a in amounts(r).items():
                lo, hi = bands[i]
                tot += a
                for k in range(n_years):
                    ov = max(0.0, min(hi, k + 1) - max(lo, k))
                    per_year[k] += a * ov / (hi - lo) if hi > lo else 0.0
                beyond += a * max(0.0, hi - max(lo, n_years)) / (hi - lo) if hi > lo else 0.0
        if tot <= 0:
            continue
        od = [r for r in rows if _OVERDRAFT.search(r.label or "")]
        od_m = sum(sum(amounts(r).values()) for r in od) * scale / 1e6 if od else None
        out = {"shares": [x / tot for x in per_year], "beyond": beyond / tot, "overdraft_m": od_m,
               "page": getattr(p, "index", 0) + 1, "bands": [p.columns[i] for i in sorted(bands)]}
        if best is None:
            best = out
    return best
