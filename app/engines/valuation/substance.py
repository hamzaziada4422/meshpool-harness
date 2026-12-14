"""The substance gate: tests on what the valuation says, run on every DCF the engine builds, before any summary. A
failed test goes first on the Cover and in the first line of the reply; the model is not changed to pass it.

    s = run(wb, p, fin, mc=..., cal=..., returns=..., infl_long=..., extra=[...])
    s["tests"]       # [{code, label, status: pass | fail | n/a, message}]
    s["first_line"]  # "" when every test passed

Tests (the owner's Edita run plan, phase 3):
- implied multiple: the value's EV / EBITDA against the market's (and the company's history, the sector's); a gap of
  more than half needs the quantified explanation the calibration gives (the single assumption that closes it, and
  by how much), and a value under half of every comparator for a business earning above its cost of capital is a
  likely method error to check first;
- terminal growth: in nominal local currency, against long-run inflation (growth below inflation shrinks the business
  in real terms for ever) and below the terminal discount rate with a sane spread (a real terminal discount rate
  above 15% or a spread above 15 points says the rate and the growth carry different inflation);
- grid: the base case sits on every sensitivity grid (the base WACC and growth on the axes, at the centre) and the
  grid's base cell equals the DCF output (a check row on the Checks tab, falsifiable);
- returns: the IRR is the IRR of dated cash flows, never the money multiple annualised;
- currency: when the investor measures returns in another currency, an exchange-rate path is in the model;
- discount rate: built one way only. That test is built in the WACC path; its result is passed in (extra).
"""
from __future__ import annotations

import math
import re

GAP_FAIL = 0.5                   # the value's EV / EBITDA more than 50% away from the market's
REAL_G_FLOOR = -0.005            # terminal growth below long-run inflation by more than half a point
REAL_RATE_CAP = 0.15             # a real terminal discount rate above 15%
SPREAD_CAP = 0.15                # terminal discount rate less terminal growth above 15 points
_ANNUALISED = re.compile(r"\^\s*\(?\s*1\s*/", re.I)


def _t(code, label, status, message="") -> dict:
    return {"code": code, "label": label, "status": status, "message": message}


def implied_multiple(p, mc: dict, cal: dict | None) -> dict:
    lab = "Implied multiple: the value's EV / EBITDA against the market's and the company's history"
    san = (cal or {}).get("sanity") or {}
    m = (mc.get("multiples") or {}).get("ev_ebitda") or {}
    dcf, mkt = m.get("dcf"), m.get("market")
    if san.get("method_error"):
        return _t("implied_multiple", lab, "fail", (cal or {}).get("text") or "")
    if not (isinstance(dcf, (int, float)) and isinstance(mkt, (int, float)) and mkt > 0):
        return _t("implied_multiple", lab, "n/a", "No market price, so no market multiple to test against.")
    gap = dcf / mkt - 1
    if abs(gap) <= GAP_FAIL:
        return _t("implied_multiple", lab, "pass", f"{dcf:.1f}x against the market's {mkt:.1f}x.")
    why = (cal or {}).get("text") or ""
    return _t("implied_multiple", lab, "fail",
              f"The value implies {dcf:.1f}x EBITDA against the market's {mkt:.1f}x ({gap:+.0%}). " + why)


def terminal_growth(p, infl_long: float | None, currency: str = "") -> dict:
    lab = "Terminal growth: nominal, against long-run inflation and the terminal discount rate"
    wt, gt = p.wacc_t, p.gt
    bits = []
    if gt >= wt - 0.01:
        bits.append(f"terminal growth {gt:.1%} is within a point of the terminal discount rate {wt:.1%}")
    if infl_long is not None:
        real_g = (1 + gt) / (1 + infl_long) - 1
        real_w = (1 + wt) / (1 + infl_long) - 1
        if real_g < REAL_G_FLOOR:
            bits.append(f"terminal growth {gt:.1%} is below long-run {currency or 'local'} inflation of "
                        f"{infl_long:.1%}: the business shrinks {-real_g:.1%} a year in real terms for ever")
        if real_w > REAL_RATE_CAP:
            bits.append(f"the terminal discount rate {wt:.1%} is {real_w:.1%} real against {infl_long:.1%} "
                        "inflation: the rate and the growth do not carry the same inflation")
    if wt - gt > SPREAD_CAP:
        bits.append(f"the terminal discount rate {wt:.1%} less growth {gt:.1%} is {wt - gt:.1%} points: the terminal "
                    "value is cut to a fraction of a steady-state business's")
    if bits:
        return _t("terminal_growth", lab, "fail", "Terminal growth test: " + "; ".join(bits) + ".")
    note = f" against {infl_long:.1%} long-run inflation" if infl_long is not None else " (long-run inflation unknown)"
    return _t("terminal_growth", lab, "pass", f"{gt:.1%} nominal{note}, terminal rate {wt:.1%}.")


def grid_structure(wb, base_names=("dcf_wacc",), growth_names=("terminal_growth", "exit_multiple")) -> dict:
    """Every engine grid on the DCF tab: its row axis is built off the base WACC and its centre column is the base
    growth or multiple, and a check row ties the centre to the DCF output."""
    lab = "Grid: the base case sits at the centre of every sensitivity grid, and the centre equals the DCF output"
    if "DCF" not in wb.sheetnames:
        return _t("grid", lab, "n/a", "No DCF tab.")
    ws = wb["DCF"]
    bad, n = [], 0
    for row in ws.iter_rows(min_col=1, max_col=1):
        c = row[0]
        if not (isinstance(c.value, str) and "\\" in c.value and "WACC" in c.value):
            continue
        n += 1
        ax, col0 = ws.cell(c.row + 1, 1).value, ws.cell(c.row, 2).value     # each axis: base less two steps first
        if not (isinstance(ax, str) and any(b in ax for b in base_names) and "-2*" in ax):
            bad.append(f"the grid at row {c.row} is not centred on the base WACC")
        if not (isinstance(col0, str) and any(g in col0 for g in growth_names) and "-2*" in col0):
            bad.append(f"the grid at row {c.row} is not centred on the base growth or multiple")
    labels = [str(x.value or "") for x in wb["Checks"]["A"]] if "Checks" in wb.sheetnames else []
    if n and not any("centre equals" in s for s in labels):
        bad.append("no check ties a grid's centre to the DCF output")
    if not n:
        return _t("grid", lab, "n/a", "No sensitivity grid.")
    if bad:
        return _t("grid", lab, "fail", "Grid test: " + "; ".join(bad) + ".")
    return _t("grid", lab, "pass", f"{n} grid(s) built off the base case; their centres are tied on the Checks tab.")


def grid_values(axis_rows: list, axis_cols: list, base_row: float, base_col: float, centre: float | None = None,
                output: float | None = None, tol: float = 1e-6) -> dict:
    """The grid test on values (any workbook, hand-built ones included): the base inside both axes, on them, and the
    base cell equal to the output. The owner's run: WACC 14% to 24% against a base of 28.9% fails here."""
    lab = "Grid: the base case sits on the grid and the base cell equals the DCF output"
    bits = []
    for name, ax, b in (("WACC", axis_rows, base_row), ("growth / multiple", axis_cols, base_col)):
        if not ax:
            continue
        if not min(ax) - tol <= b <= max(ax) + tol:
            bits.append(f"the base {name} {b:.4g} is outside the grid's {min(ax):.4g} to {max(ax):.4g}")
        elif not any(abs(a - b) <= max(tol, abs(b) * 1e-6) for a in ax):
            bits.append(f"the base {name} {b:.4g} is not on the grid's axis")
    if centre is not None and output is not None and abs(centre - output) > max(0.01, abs(output) * 1e-4):
        bits.append(f"the base cell {centre:,.2f} does not equal the DCF output {output:,.2f}")
    return _t("grid", lab, "fail" if bits else "pass", ("Grid test: " + "; ".join(bits) + ".") if bits else "")


def returns_irr(wb) -> dict:
    """The IRR is computed from dated cash flows: every cell labelled IRR uses IRR or XIRR on a range, never a money
    multiple raised to one over the years."""
    lab = "Returns: IRR from dated cash flows, dividends in their years"
    found, bad = 0, []
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            lab_cell = row[0].value if row else None
            if not (isinstance(lab_cell, str) and re.search(r"\bIRR\b", lab_cell)):
                continue
            for c in row[1:4]:
                v = c.value
                if isinstance(v, str) and v.startswith("="):
                    found += 1
                    if _ANNUALISED.search(v) and not re.search(r"\bX?IRR\(", v, re.I):
                        bad.append(f"{ws.title}!{c.coordinate} annualises a money multiple ({v[:60]})")
    if not found:
        return _t("returns", lab, "n/a", "No returns page.")
    if bad:
        return _t("returns", lab, "fail", "Returns test: " + "; ".join(bad[:3]) + ": the dividends' timing is lost; "
                  "use IRR on the dated flows.")
    return _t("returns", lab, "pass", "IRR of the dated yearly flows.")


def currency(ret: dict | None, local: str) -> dict:
    lab = "Currency: returns in the investor's currency carry an exchange-rate path"
    if not ret:
        return _t("currency", lab, "n/a", "No returns page.")
    fund = ret.get("fund_currency") or local
    if not fund or fund == local:
        return _t("currency", lab, "pass", f"Returns measured in {local or 'the reporting currency'}.")
    if ret.get("fx"):
        return _t("currency", lab, "pass", f"Returns shown in {local} and {fund}, through an exchange-rate path.")
    return _t("currency", lab, "fail",
              f"Currency test: the investor measures returns in {fund} but the model has no {local}/{fund} path: give "
              f"deal fx_spot with fx_source (the path then follows the inflation differential) or a sourced fx_path.")


def run(wb, p, fin, mc: dict, cal: dict | None = None, ret: dict | None = None, infl_long: float | None = None,
        extra=()) -> dict:
    tests = [implied_multiple(p, mc, cal), terminal_growth(p, infl_long, fin.currency or ""), grid_structure(wb),
             returns_irr(wb), currency(ret, fin.currency or "")]
    for x in extra or ():
        if isinstance(x, dict) and x.get("status") in ("pass", "fail", "n/a"):
            tests.append(_t(x.get("code") or "discount_rate", x.get("label") or "Discount rate built one way",
                            x["status"], x.get("message") or ""))
    fails = [t for t in tests if t["status"] == "fail"]
    first = ""
    if fails:
        first = (f"The valuation fails {len(fails)} substance test{'s' if len(fails) > 1 else ''}: "
                 + " ".join(t["message"].strip() for t in fails))
    return {"tests": tests, "failures": fails, "first_line": first, "passed": not fails}


def finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
