"""What the research engine is given about a company: its profile and its historical statements, plus the evidence
the statements alone provide (growth, margins, reinvestment, working capital, tax), each as a sourced Figure.

    st = HistoricalStatements.from_financials(fin)       # fin: engines.sheets.scanned.Financials (duck-typed)
    ev = history_evidence(st)                            # {"revenue_growth": [Figure, ...], "nwc_pct_revenue": [...], ...}

The adapter reads only fin.years, fin.value(), fin.cell(), fin.scale, fin.currency and fin.path, so the valuation
package does not import the sheets engine and either can change without the other.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from .records import Confidence, Figure, SourceRef

LINE_KEYS = ("revenue", "cogs", "gross_profit", "operating_income", "interest_expense", "pretax_income", "income_tax",
             "net_income", "shares", "cash", "receivables", "inventory", "payables", "ppe", "total_assets",
             "short_debt", "long_debt", "lease_liab", "total_equity", "da", "capex", "cfo", "dividends", "nci",
             "total_liabilities", "finance_income", "other_income", "fx_differences", "associates_income", "rou_da", "disposal_gains")


@dataclass
class HistoricalStatements:
    """Statement lines by fiscal year, in the units the statements use (scale converts to currency units)."""
    years: list
    lines: dict = field(default_factory=dict)        # key -> {year: value}
    currency: str = ""
    scale: float = 1.0
    source: str = ""                                 # the file or filing the lines were read from
    url: str = ""                                    # where the filing was downloaded from, when it was
    unsure: set = field(default_factory=set)         # {(key, year)} cells the reader was not sure of
    pages: dict = field(default_factory=dict)        # (key, year) -> page number

    def value(self, key: str, year: int):
        return (self.lines.get(key) or {}).get(year)

    @classmethod
    def from_rows(cls, years: list, lines: dict, currency: str = "", scale: float = 1.0, source: str = "",
                  unsure=(), url: str = "") -> "HistoricalStatements":
        """From any reader: a digital filing (XBRL, a spreadsheet), an OCR engine, or numbers the user typed. lines is
        {key: {year: value}} with the keys in LINE_KEYS; unsure is the (key, year) cells the reader doubts. The OCR
        path (scanned.read_financials) is one reader among others, never assumed."""
        return cls(years=list(years), lines={k: dict(v) for k, v in lines.items()}, currency=currency, scale=scale,
                   source=source, unsure=set(unsure), url=url)

    @classmethod
    def from_financials(cls, fin) -> "HistoricalStatements":
        lines, unsure, pages = {}, set(), {}
        for k in LINE_KEYS:
            for y in fin.years:
                v = fin.value(k, y)
                if v is None:
                    continue
                lines.setdefault(k, {})[y] = v
                c = fin.cell(k, y)
                if c is not None and getattr(c, "unsure", False):
                    unsure.add((k, y))
                if c is not None and getattr(c, "page", 0):
                    pages[(k, y)] = c.page
        return cls(years=list(fin.years), lines=lines, currency=getattr(fin, "currency", "") or "",
                   scale=float(getattr(fin, "scale", 1.0) or 1.0), source=str(getattr(fin, "path", "")),
                   unsure=unsure, pages=pages)


def _fig(st: HistoricalStatements, value: float, unit: str, note: str, keys: list, year: int) -> Figure:
    unsure = any((k, y) in st.unsure for k, y in keys)
    pg = sorted({st.pages[(k, y)] for k, y in keys if (k, y) in st.pages})
    return Figure(value=round(value, 6), unit=unit,
                  source=SourceRef("statements", title=st.source, url=st.url, as_of=f"{year}-12-31",
                                   page=",".join(f"p.{p}" for p in pg), tier=1),
                  confidence=Confidence.LOW if unsure else Confidence.HIGH,
                  note=note + (" (a cell was hard to read; check it)" if unsure else ""))


def ebit(st: HistoricalStatements, y: int) -> tuple:
    """(EBIT, the cells it uses, how) for year y. The operating profit line when the statements have one; many Egyptian
    income statements do not, so then pre-tax profit plus finance costs (approximate: it keeps other income and
    investment returns in), said so in the note."""
    oi = st.value("operating_income", y)
    if oi is not None:
        return oi, [("operating_income", y)], ""
    pt, ie, fi = st.value("pretax_income", y), st.value("interest_expense", y), st.value("finance_income", y)
    if pt is None:
        return None, [], ""
    nonop = [(k, st.value(k, y)) for k in ("other_income", "fx_differences", "associates_income", "disposal_gains")
             if st.value(k, y) is not None]          # not operating: taken out as reported, gains positive
    if ie is not None and fi is not None:
        return pt + abs(ie) - abs(fi) - sum(v for _, v in nonop), \
            [("pretax_income", y), ("interest_expense", y), ("finance_income", y)] + [(k, y) for k, _ in nonop], \
            " (no operating profit line: pre-tax profit plus finance costs less finance income" + \
            ("".join(f" less {k.replace('_', ' ')}" for k, _ in nonop)) + ")"
    if ie is not None:
        return pt + abs(ie), [("pretax_income", y), ("interest_expense", y)], \
            " (no operating profit line: pre-tax profit plus finance costs; finance income not read, so included)"
    return pt, [("pretax_income", y)], " (no operating profit or finance cost line: pre-tax profit, understates EBIT)"


def history_evidence(st: HistoricalStatements) -> dict:
    """Ratios from the statements, one Figure per year, keyed by the evidence name the derivers use:
    revenue_growth, ebitda_margin, da_pct_revenue, capex_pct_revenue, capex_to_da, nwc_pct_revenue (the level of
    receivables + inventory - payables over revenue, not the year-on-year change), effective_tax.
    The as_of date is the fiscal year (31 December is assumed until the profile gives the year end)."""
    v = st.value
    out: dict = {k: [] for k in ("revenue_growth", "ebitda_margin", "da_pct_revenue", "capex_pct_revenue", "capex_to_da",
                                 "nwc_pct_revenue", "effective_tax")}
    for i, y in enumerate(st.years):
        rev = v("revenue", y)
        if not rev:
            continue
        prev = st.years[i - 1] if i else None
        if prev is not None and v("revenue", prev):
            out["revenue_growth"].append(_fig(st, rev / v("revenue", prev) - 1, "pct", f"revenue growth FY{y}",
                                              [("revenue", y), ("revenue", prev)], y))
        da, cap = v("da", y), v("capex", y)
        rou = v("rou_da", y)      # IFRS 16: right-of-use depreciation is D&A, and new leases are capex at that rate
        if rou is not None and da is not None:
            da = abs(da) + abs(rou)
            cap = abs(cap) + abs(rou) if cap is not None else None
        oi, oi_keys, oi_how = ebit(st, y)
        if oi is not None and da is not None:
            f = _fig(st, (oi + abs(da)) / rev, "pct", f"EBITDA margin FY{y}{oi_how}", oi_keys + [("da", y), ("revenue", y)], y)
            if oi_how:
                f.confidence = min(f.confidence, Confidence.MEDIUM, key=lambda c: c.rank)
            out["ebitda_margin"].append(f)
        if da is not None:
            out["da_pct_revenue"].append(_fig(st, abs(da) / rev, "pct", f"D&A / revenue FY{y}", [("da", y), ("revenue", y)], y))
        if cap is not None:
            out["capex_pct_revenue"].append(_fig(st, abs(cap) / rev, "pct", f"capex / revenue FY{y}",
                                                 [("capex", y), ("revenue", y)], y))
        if cap is not None and da:
            out["capex_to_da"].append(_fig(st, abs(cap) / abs(da), "ratio", f"capex / D&A FY{y}", [("capex", y), ("da", y)], y))
        parts = [v(k, y) for k in ("receivables", "inventory", "payables")]
        if all(p is not None for p in parts):
            out["nwc_pct_revenue"].append(_fig(st, (parts[0] + parts[1] - parts[2]) / rev, "pct",
                                               f"trade working capital / revenue FY{y}",
                                               [("receivables", y), ("inventory", y), ("payables", y), ("revenue", y)], y))
        pt, tx = v("pretax_income", y), v("income_tax", y)
        if pt and pt > 0 and tx is not None:
            out["effective_tax"].append(_fig(st, abs(tx) / pt, "pct", f"effective tax rate FY{y}",
                                             [("income_tax", y), ("pretax_income", y)], y))
    return out


def summary(figs: list) -> dict:
    """median, low, high, n of the numeric figures (empty dict when there are none)."""
    xs = [f.value for f in figs if isinstance(f.value, (int, float))]
    if not xs:
        return {}
    return {"median": statistics.median(xs), "low": min(xs), "high": max(xs), "n": len(xs)}
