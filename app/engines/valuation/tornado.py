"""Tornado: the value per share at each end of a plausible range for each driver, others held, ranked by the swing.

    rows = drivers(p, rec=..., rbuild=True)        # Python: [{key, label, low, high, swing, range_text, ...}] ranked
    write_sheet(wb, rows, price_expr)              # the Driver tornado tab, each value a live formula (the shadow DCF on the
                                                   # Reverse DCF tab with one input moved), ranked with RANK()

The ranges: revenue growth (or volume and price when revenue is built from them) +/- 2 points in the first year, EBITDA
margin +/- 2 points, WACC +/- 1 point, terminal growth +/- 0.5 points, capex +/- 1 point of revenue, working capital
+/- 5 points of revenue, tax +/- 3 points, and for each sourced input cost a 10% move in its price (its share of cost
of sales x cost of sales / revenue, off the margin) and, when costs are priced in foreign currency, a 20% devaluation
on that share. The top three to five are the drivers the Summary names.
"""
from __future__ import annotations

import dataclasses
import math
import re

from engines.sheets import market_check as MC

TOP = 5
SHEET = "Driver tornado"     # an input tab: its steps are typed assumptions, each with its source


def _flex(p, key: str, d: float) -> float:
    """Value per share with one input moved by d."""
    if key in ("g", "m", "w", "gt"):
        base = {"g": p.g, "m": p.m, "w": p.wacc, "gt": p.gt}[key]
        return MC.price_of(p, **{key: base + d})
    if key == "capex":
        return MC.price_of(dataclasses.replace(p, capex=p.capex + d))
    if key == "nwc":
        q = dataclasses.replace(p, nwc=p.nwc + d, nwc_end=None if p.nwc_end is None else p.nwc_end + d)
        return MC.price_of(q)
    if key == "tax":
        tsh = p.tax if p.tsh is None else p.tsh       # the tax shield in the WACC stays where it was
        return MC.price_of(dataclasses.replace(p, tax=p.tax + d, tax0=None if p.tax0 is None else p.tax0 + d,
                                               tsh=tsh))
    raise KeyError(key)


# key, label, the sheet's substitution, the step
BASE = (("g", "Revenue growth, first forecast year", "g", 0.02, "pct"),
        ("m", "EBITDA margin", "m", 0.02, "pct"),
        ("w", "WACC", "w", 0.01, "pct"),
        ("gt", "Terminal growth", "gt", 0.005, "pct"),
        ("capex", "Capex / revenue", "rd_cx", 0.01, "pct"),
        ("nwc", "Working capital / revenue", "rd_nw", 0.05, "pct"),
        ("tax", "Tax rate", "rd_tax", 0.03, "pct"))


def drivers(p, rec=None, rbuild: bool = False, cogs_rev: float | None = None) -> list:
    """Each driver's value per share at the low and high end of its range, ranked by the swing (largest first)."""
    out = []
    for key, label, sub, step, fmt in BASE:
        if key == "g" and rbuild:
            label = "Revenue growth (volume x price), first forecast year"
        lo, hi = _flex(p, key, -step), _flex(p, key, step)
        out.append({"key": key, "label": label, "sub": sub, "step": step, "dm": None, "low": lo, "high": hi,
                    "range_text": f"{'+/-'} {step * 100:.1f} points"})
    if rec is not None and cogs_rev:
        for d in rec.of("cost", ("input",)):
            if d.share is None or not 0 < d.share <= 1:
                continue
            dm = round(0.10 * d.share * cogs_rev, 6)      # the sheet's step, as typed there
            out.append({"key": f"cost_{len(out)}", "label": f"{d.name} price", "sub": "m", "step": dm, "dm": -1,
                        "low": _flex(p, "m", -dm), "high": _flex(p, "m", dm),
                        "range_text": f"+/- 10% price ({d.share:.0%} of cost of sales: {dm * 100:.1f} margin points)"})
        for d in rec.of("cost", ("fx",)):
            if d.share is None or not 0 < d.share <= 1:
                continue
            dm = round(0.20 * d.share * cogs_rev, 6)
            out.append({"key": f"fx_{len(out)}", "label": "Devaluation on foreign-currency costs", "sub": "m",
                        "step": dm, "dm": -1, "low": _flex(p, "m", -dm), "high": _flex(p, "m", dm),
                        "range_text": f"+/- 20% on {d.share:.0%} of cost of sales ({dm * 100:.1f} margin points)"})
    for x in out:
        lo, hi = x["low"], x["high"]
        x["swing"] = abs(hi - lo) if all(isinstance(v, float) and math.isfinite(v) for v in (lo, hi)) else 0.0
    out.sort(key=lambda x: -x["swing"])
    for i, x in enumerate(out, 1):
        x["rank"] = i
    return out


def _moved(price_expr, sub: str, d: str) -> str:
    """The shadow DCF's expression with one input moved by d (an expression)."""
    if sub in ("g", "m", "w", "gt"):
        return price_expr(**{sub: f"rd_{sub}+({d})"})
    base = price_expr()
    pat = {"rd_cx": r"\brd_cx\b", "rd_nw": r"\brd_nw\b", "rd_tax": r"\brd_tax\b"}[sub]
    out = re.sub(pat, f"({sub}+({d}))", base)
    if sub == "rd_tax":                             # the first year's rate moves with it
        out = re.sub(r"\brd_tax0\b", f"(rd_tax0+({d}))", out)
    return out


def write_sheet(wb, rows: list, price_expr, cur: str = "") -> list:
    """The Driver tornado tab; returns the rows with the cell references of their low, high and swing (for the Summary and
    the Value drivers tab)."""
    from openpyxl.styles import Alignment
    from engines.sheets import builder as B
    if SHEET in wb.sheetnames or price_expr is None:
        return rows
    idx = wb.sheetnames.index("Reverse DCF") + 1 if "Reverse DCF" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet(SHEET, idx)
    B.title(ws, "Tornado: value per share at each end of each driver's range, others held", 7)
    ws["A2"] = ("Each value is the shadow DCF (Reverse DCF tab, which reproduces the model's value per share) with one "
                "input moved by the step shown. The step is an input: change it to widen or narrow the range. Ranked "
                "by the swing, largest first.")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    r = 4
    B.header(ws, r, ["Driver", "Step (+/-)", f"Value per share, input low ({cur})",
                     f"Value per share, input high ({cur})",
                     "Swing", "Rank", "Source"])
    r += 1
    ws.freeze_panes = f"B{r}"
    first = r
    last = r + len(rows) - 1
    for x in rows:
        ws.cell(row=r, column=1, value=x["label"])
        B.input_cell(ws, f"B{r}", round(x["step"], 6), "pct")
        ws.cell(row=r, column=7, value="Convention: a plausible range for this driver (engines/valuation/tornado.py)"
                if x["dm"] is None else "The cost driver's share (Value drivers tab) x cost of sales / revenue")
        lo = _moved(price_expr, x["sub"], f"-B{r}")     # the input at the low end (a cost: the margin it takes)
        hi = _moved(price_expr, x["sub"], f"+B{r}")
        B._f(ws, f"C{r}", "=" + lo, "usd2")
        B._f(ws, f"D{r}", "=" + hi, "usd2")
        B._f(ws, f"E{r}", f"=ABS(D{r}-C{r})", "usd2")
        B._f(ws, f"F{r}", f"=RANK(E{r},$E${first}:$E${last})", "int")
        x["low_ref"], x["high_ref"], x["swing_ref"] = f"'{SHEET}'!C{r}", f"'{SHEET}'!D{r}", f"'{SHEET}'!E{r}"
        r += 1
    B.define_name(wb, "tornado_swings", f"'{SHEET}'!$E${first}:$E${last}")
    ws.column_dimensions["A"].width = 52
    ws.column_dimensions["G"].width = 60
    for c in "BCDEF":
        ws.column_dimensions[c].width = 16
    return rows


def summary_line(rows: list, cur: str = "", n: int = 3) -> str:
    top = [x for x in rows if x["swing"] > 0][:n]
    if not top:
        return ""
    return "The drivers that move the value most: " + "; ".join(
        f"{x['label'][0].lower() + x['label'][1:]} ({x['range_text']}: {x['low']:,.2f} to {x['high']:,.2f} {cur})"
        for x in top) + "."
