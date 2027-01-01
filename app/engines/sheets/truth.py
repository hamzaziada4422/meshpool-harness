"""Workbook truth: checks a financial model cannot talk its way past.

A model's own Checks tab, and the colour of a cell, are things its author controls. This module looks at the model
the way a second analyst would, with three kinds of evidence the author does not control:

1. Recomputation. The headline figures (WACC, enterprise value, equity value, value per share for a DCF; purchase
   price, equity cheque, exit equity, IRR and money multiple for an LBO; every multiple and statistic on a comps
   table; the balance sheet and the cash tie) are worked out again in Python from the typed inputs and compared with
   what the workbook shows after recalculation.
2. Structure. A balance-sheet line whose formula reads a total (so it forces the sheet to balance, whatever it is
   called), and check formulas that cannot fail (a tolerance larger than the figures, a figure compared with itself,
   an IF that always says OK, a typed OK).
3. Hardcodes. A typed number in a row that otherwise holds formulas, or in a figure the model is meant to calculate
   (EV, IRR, WACC, value per share ...), however it is formatted. Blue input cells on an input tab stay allowed.

findings() returns [{"check", "rule", "severity", "cell", "detail"}] with severity "error" or "warning". The rule is
the forge workbook rule the finding belongs to (X1 hardcodes, X3 balance sheet, X7 recomputation, X12 checks).
Everything here is deterministic Python; none of it needs a model call."""
from __future__ import annotations

import math
import re
from statistics import median

from openpyxl.formula.tokenizer import Token, Tokenizer
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries

from engines.sheets import words as W
from engines.sheets.graph import assumed as _assumed
from engines.sheets.words import names_check

REL_TOL = 1e-6                     # a recomputed figure must match the workbook to about six significant digits
ABS_TOL = 1e-9
TOL_SHARE_OF_ASSETS = 0.005        # a check tolerance above 0.5% of total assets is too loose to mean anything
ALWAYS_OK_ABS = 1e9               # a tolerance this large (in $m or $) cannot fail on any plausible model

_CHECKISH = re.compile(r"(?i)\b(check|checks|differ\w*|variance|imbalance|out of balance|proof|tie[- ]?out|"
                       r"balanced|reconcil\w*)\b")
_INPUT_SHEET = re.compile(r"(?i)input|assumption|driver|source|raw|data|hist|spread")   # a spread: figures as reported
_COVERISH = re.compile(r"(?i)cover|readme|notes?$|about|index|toc|contents")
# a figure the model is meant to calculate, never to be typed
_OUTPUT_NAME = re.compile(r"(?i)(^|_)(ev|ev_exit|equity|per_share|per_share_exit|wacc|irr|moic|tv|pv_tv|npv|"
                          r"tv_share|weighted_value_per_share|max_ev_at_hurdle_\w+|exit_ev|exit_equity|"
                          r"implied_\w+|upside|downside)$|_(median|mean|p25|p75)$|^returns_irr")
_OUTPUT_LABEL = re.compile(r"(?i)^(enterprise value|equity value|value per share|implied (share price|value|ev)|"
                           r"terminal value|pv of terminal value|sum of pv|wacc|cost of equity|sponsor irr|irr|"
                           r"money multiple|moic|total assets|total liabilities and equity|exit (enterprise|equity) "
                           r"value|purchase enterprise value|unlevered free cash flow)")
_MODEL_TABS = re.compile(r"(?i)input|assumption|driver|calc|model|forecast|scenario|valuation|dcf|lbo|p&l|pnl|"
                         r"income|balance|cash ?flow|comps|precedent|statement|checks?$")
_ACTUAL_HEADER = re.compile(r"(?i)actual|hist|reported|ltm|^\s*(fy)?\s*\d{2,4}\s*a\s*$|base year|prior")


# ------------------------------------------------------------------------------------------------ plumbing
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and not (isinstance(v, float) and math.isnan(v))


def _dims(ws) -> tuple[int, int]:
    """(max_row, max_column), worked out once per sheet: openpyxl's own properties scan every cell on each call, and a
    check that asked once per row took minutes on a 100,000-row sheet. Recomputed when the sheet gains cells."""
    cells = getattr(ws, "_cells", None)
    if cells is None:                                   # a read-only sheet keeps its own dimensions
        return ws.max_row, ws.max_column
    key = len(cells)
    got = getattr(ws, "_mh_dims", None)
    if got is None or got[0] != key:
        got = (key, ws.max_row, ws.max_column)
        try:
            ws._mh_dims = got
        except AttributeError:
            pass
    return got[1], got[2]


def _mr(ws) -> int:
    return _dims(ws)[0]


def _mc(ws) -> int:
    return _dims(ws)[1]


def _label(ws, row: int) -> str:
    for c in range(1, min(_mc(ws), 6) + 1):
        v = ws.cell(row, c).value
        if isinstance(v, str) and v.strip() and not v.startswith("="):
            return v.strip()
    return ""


def _names(wb) -> dict[str, tuple[str, str]]:
    """{lower-case name: (sheet, cell)} for every defined name that is one cell."""
    out = {}
    try:
        items = list(wb.defined_names.items())
    except AttributeError:
        items = [(d.name, d) for d in wb.defined_names.definedName]
    for n, dn in items:
        try:
            dests = list(dn.destinations)
        except Exception:  # noqa: BLE001 - a name bound to a constant or an expression
            continue
        if len(dests) == 1 and re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+", dests[0][1]):
            out[n.lower()] = (dests[0][0], dests[0][1].replace("$", "").upper())
    return out


def _inline_names(wb) -> None:
    """Replace every defined name used in a formula by the cell it points at (in memory, never saved)."""
    names = _names(wb)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                try:
                    items = Tokenizer(v).items
                except Exception:  # noqa: BLE001
                    continue
                if not any(t.type == Token.OPERAND and t.subtype == Token.RANGE and t.value.lower() in names
                           for t in items):
                    continue
                parts = []
                for t in items:
                    if t.type == Token.OPERAND and t.subtype == Token.RANGE and t.value.lower() in names:
                        sh, ce = names[t.value.lower()]
                        parts.append(f"'{sh}'!{ce}")
                    else:
                        parts.append(t.value)
                c.value = "=" + "".join(parts)


class _Values:
    """Recalculated values by (sheet, cell). Falls back to the in-Python evaluator when LibreOffice has not run."""

    def __init__(self, wb_f, wb_v=None, path: str | None = None):
        self.wf, self.wv = wb_f, wb_v
        self._calc = None
        self.live = wb_v is not None
        if wb_v is None and path:
            try:
                from openpyxl import load_workbook

                from meshpool_harness.xl_eval import Calc
                inl = load_workbook(path)
                _inline_names(inl)               # the evaluator reads cell references, not defined names
                self._calc = Calc(inl, load_workbook(path, data_only=True))
            except Exception:  # noqa: BLE001 - no evaluator: recomputation is simply not run
                self._calc = None
        self.live = self.live or self._calc is not None

    def get(self, sheet: str, coord: str):
        coord = coord.replace("$", "").upper()
        if self.wv is not None:
            try:
                ws = self.wv[sheet] if sheet in self.wv.sheetnames else self.wv.worksheets[self.wf.sheetnames.index(sheet)]
                return ws[coord].value
            except Exception:  # noqa: BLE001
                return None
        if self._calc is not None:
            try:
                v = self._calc.cell(sheet, coord)
                return v.code if hasattr(v, "code") else v
            except Exception:  # noqa: BLE001 - a function the evaluator does not know: no value, no comparison
                return None
        raw = self.wf[sheet][coord].value if sheet in self.wf.sheetnames else None
        return raw if not (isinstance(raw, str) and raw.startswith("=")) else None


def _money(v: float, kind: str) -> str:
    if kind == "pct":
        return f"{v * 100:.2f}%"
    if kind == "x":
        return f"{v:.2f}x"
    if kind == "ps":
        return f"${v:,.2f}"
    return f"${v:,.1f}m" if abs(v) < 1e6 else f"${v / 1e3:,.0f}bn"


def _as_shown(v: float) -> str:
    """An amount as the sheet holds it: a statements sheet in EGP units read as "$12,219,851bn" (0.0.36 e2e)."""
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:,.2f}"


def _same(a, b) -> bool:
    return _num(a) and _num(b) and abs(a - b) <= max(ABS_TOL, REL_TOL * max(abs(a), abs(b)))


def _finding(check, rule, severity, cell, detail):
    return {"check": check, "rule": rule, "severity": severity, "cell": cell, "detail": detail}


# ------------------------------------------------------------------------------------------------ recomputation
class _Cmp:
    """Collects comparisons between a workbook figure and its recomputation."""

    def __init__(self):
        self.out: list[dict] = []
        self.compared = 0

    def add(self, where: str, what: str, sheet_label: str, got, want, kind: str):
        if not _num(got) or not _num(want):
            return
        self.compared += 1
        if not _same(got, want):
            self.out.append(_finding(
                "recompute_mismatch", "X7", "error", where,
                f"The {what} on {sheet_label} is {_money(got, kind)}; recomputed from your inputs it is "
                f"{_money(want, kind)}. Rebuild the cell as a formula that reads the inputs."))


def _find_row(ws, pattern: str, after: int = 0) -> int | None:
    rx = re.compile(pattern, re.I)
    for r in range(after + 1, min(_mr(ws), 400) + 1):
        if rx.search(_label(ws, r)):
            return r
    return None


def _forecast_cols(ws, row: int, first: int = 2) -> list[int]:
    cols = []
    for c in range(first, _mc(ws) + 1):
        v = ws.cell(row, c).value
        if v is None:
            break
        cols.append(c)
    return cols


def recompute_dcf(wb, vals: _Values, names: dict, cmp: _Cmp):
    from engines.sheets.builder import DCF_NAMES
    for n in list(names):
        if not n.endswith("wacc"):
            continue
        p = n[:-4]
        if not (f"{p}per_share" in names and f"{p}ev" in names and f"{p}equity" in names):
            continue
        sh = names[n][0]
        ws = wb[sh]

        def inp(key):
            nm = DCF_NAMES.get(key)
            if not nm or nm.lower() not in names:
                return None
            v = vals.get(*names[nm.lower()])
            return v if _num(v) else None
        need = {k: inp(k) for k in ("rf", "beta_u", "erp", "kd", "tax", "debt_weight", "g", "debt", "cash", "shares")}
        if any(v is None for v in need.values()):
            continue
        fr = _find_row(ws, r"^unlevered free cash flow")
        if fr is None:
            continue
        cols = _forecast_cols(ws, fr)
        fcf = [vals.get(sh, f"{get_column_letter(c)}{fr}") for c in cols]
        if not cols or not all(_num(x) for x in fcf):
            continue
        mid = inp("mid_year")
        dpr = _find_row(ws, r"^discount period")
        if mid is not None:
            dp = [t + 1 - mid / 2 for t in range(len(cols))]
        elif dpr is not None:
            dp = [vals.get(sh, f"{get_column_letter(c)}{dpr}") for c in cols]
            if not all(_num(x) for x in dp):
                continue
        else:
            continue
        sp = inp("size_premium") if DCF_NAMES.get("size_premium") else 0.0
        dw, tax = need["debt_weight"], need["tax"]
        beta_l = need["beta_u"] * (1 + (1 - tax) * dw / (1 - dw))
        ke = need["rf"] + beta_l * need["erp"] + (sp or 0.0)
        wacc = (1 - dw) * ke + dw * need["kd"] * (1 - tax)
        g = need["g"]
        label = f"the {sh} tab"
        rs_n, wt_n, nop_r = names.get("ronic_spread"), names.get(f"{p}wacc_t"), _find_row(ws, r"^final-year nopat")
        rs_v = vals.get(*rs_n) if rs_n else None
        wt_v = vals.get(*wt_n) if wt_n else None
        # two stages: the perpetuity is capitalised at the terminal WACC (today's less the risk-free step-down on
        # equity and on debt after tax), not today's. Recomputing it at today's 23.7% put an EGP model's EV 29% low.
        rft_r = _find_row(ws, r"^terminal risk-free rate")
        rft = vals.get(sh, f"B{rft_r}") if rft_r else None
        if wt_n and _num(rft):
            wt = wacc - ((1 - dw) + dw * (1 - tax)) * (need["rf"] - rft)
            cf_r, df_r = _find_row(ws, r"^country risk premium fade by perpetuity"), _find_row(ws, r"^default spread fade")
            cf_v = vals.get(sh, f"B{cf_r}") if cf_r else None
            df_v = vals.get(sh, f"B{df_r}") if df_r else None
            if _num(cf_v):                     # the country premium's fade: on equity, its default spread on debt
                wt -= (1 - dw) * cf_v + dw * (1 - tax) * (df_v if _num(df_v) else 0.0)
            cmp.add("%s!%s" % wt_n, "terminal WACC", label, wt_v, wt, "pct")
            wt_v = wt
        dfs = [1 / (1 + wacc) ** d for d in dp]
        nn, path = len(cols), None
        dfr = _find_row(ws, r"^discount factor")
        if dfr is not None:                                # each year at its own rate on a path to the terminal WACC
            got = [vals.get(sh, f"{get_column_letter(c)}{dfr}") for c in cols]   # (a risk-free step-down): one flat
            if all(_num(x) and 0 < x <= 1 for x in got):  # WACC missed an EGP model's EV by 12%
                dfs = got
            if wt_n and _num(wt_v) and wt_v > -1 and mid is not None:
                # the path worked out again: ln(1 + rate) moves in equal steps from today's WACC in year 1 to the
                # terminal WACC in the last year; mid-year cash flows take half of their own year's rate
                a, d_ = math.log(1 + wacc), (math.log(1 + wt_v) - math.log(1 + wacc)) / max(1, nn - 1)
                path = a, d_
                dfs = [math.exp(-((t - 1) * a + d_ * (t - 1) * (t - 2) / 2 + (1 - mid / 2) * (a + d_ * (t - 1))))
                       for t in range(1, nn + 1)]
        spv = sum(f * d for f, d in zip(fcf, dfs))
        cmp.add(f"{names[n][0]}!{names[n][1]}", "WACC", label, vals.get(*names[n]), wacc, "pct")
        if wacc <= g:
            continue
        tw = wt_v if _num(wt_v) and wt_n else wacc
        if tw <= g:
            continue
        # the perpetuity's cash flow: the final year with working capital tied up at terminal growth, when shown
        fn_r = _find_row(ws, r"^final-year free cash flow")
        fn_v = vals.get(sh, f"B{fn_r}") if fn_r else None
        tv = (fn_v if _num(fn_v) else fcf[-1]) * (1 + g) / (tw - g)
        nop_v = vals.get(sh, f"B{nop_r}") if nop_r else None
        # a spread of 0 (RONIC = terminal WACC, the default when the capital base is unread) is still the value
        # driver: the Gordon recompute on the FCF row missed the workbook by 0.14% and the agent rebuilt it 11 times
        if _num(rs_v) and _num(wt_v) and _num(nop_v) and wt_v > g and wt_v + rs_v > 0:
            tv = nop_v * (1 + g) * (1 - g / (wt_v + rs_v)) / (wt_v - g)      # value driver: NOPAT x (1 - g / RONIC)
        ev = spv + tv * dfs[-1]
        # the bridge's other claims, then (as the scanned-report DCF does) a roll-forward of the equity value to the
        # valuation date and what was paid out since: claims after the first "Equity value" row apply after the roll
        extras, after, roll, seen_eq = 0.0, 0.0, 1.0, False
        for r in range(1, _mr(ws) + 1):
            lab = _label(ws, r).lower()
            x = vals.get(sh, f"B{r}")
            if seen_eq and lab.startswith("roll-forward") and _num(x):
                roll = x
            elif re.match(r"(less|plus):", lab) and "total debt" not in lab and not lab.startswith("plus: cash"):
                if seen_eq:
                    after += x if _num(x) else 0.0
                else:
                    extras += x if _num(x) else 0.0
            elif lab.startswith("equity value") and not lab.startswith("equity value before") and r > fr:
                seen_eq = True                             # "before minorities" is a subtotal: minorities still apply
        eq = ev - need["debt"] + need["cash"] + extras
        eq_at_date = eq * roll + after
        cmp.add("%s!%s" % names[f"{p}ev"], "enterprise value", label, vals.get(*names[f"{p}ev"]), ev, "$")
        cmp.add("%s!%s" % names[f"{p}equity"], "equity value", label, vals.get(*names[f"{p}equity"]), eq, "$")
        if need["shares"]:
            cmp.add("%s!%s" % names[f"{p}per_share"], "value per share", label,
                    vals.get(*names[f"{p}per_share"]), eq_at_date / need["shares"], "ps")
        em, er = inp("exit_multiple"), _find_row(ws, r"^ebitda \(\$m\)")
        if f"{p}ev_exit" in names and em is not None and er is not None:
            eb = vals.get(sh, f"{get_column_letter(cols[-1])}{er}")
            if _num(eb):
                # a price at the end of the last year: on the path, the end-of-year factor of that path
                dfx = math.exp(-(nn * path[0] + path[1] * nn * (nn - 1) / 2)) if path else 1 / (1 + wacc) ** nn
                evx = spv + eb * em * dfx
                cmp.add("%s!%s" % names[f"{p}ev_exit"], "enterprise value at the exit multiple", label,
                        vals.get(*names[f"{p}ev_exit"]), evx, "$")


def _irr(flows: list[float]) -> float | None:
    f = lambda r: sum(x / (1 + r) ** t for t, x in enumerate(flows))  # noqa: E731
    lo, hi = -0.99, 10.0
    if f(lo) * f(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if f(lo) * f(mid) > 0 else (lo, mid)
    return (lo + hi) / 2


def lbo_reference(i: dict, n: int) -> dict:
    """The recipe's LBO worked out in plain Python from its inputs (the same deal as the LBO sheet, year by year)."""
    ltm = i["revenue_ltm"] * i["margin_ltm"]
    ev = i["lbo_entry_multiple"] * ltm
    fees = ev * i["lbo_fees_pct"]
    tlb0, notes0, pik0 = i["term_loan_b_x"] * ltm, i["senior_notes_x"] * ltm, i["pik_x"] * ltm
    uses = ev + fees + i["min_cash"]
    eq = uses - tlb0 - notes0 - pik0
    tlb, notes, pik, rev_bal, cash, prev = tlb0, notes0, pik0, 0.0, i["min_cash"], i["revenue_ltm"]
    divs = []
    for t in range(1, n + 1):
        fade = (t - 1) / (n - 1) if n > 1 else 0.0
        rev = prev * (1 + i["growth_first"] + (i["growth_last"] - i["growth_first"]) * fade)
        e = rev * (i["margin_ltm"] + (i["margin_last"] - i["margin_ltm"]) * t / n)
        cash_int = tlb * i["term_loan_b_rate"] + notes * i["senior_notes_rate"] + rev_bal * i["revolver_rate"]
        pik_int = pik * i["pik_rate"]
        tax = max(0.0, e - rev * i["da_pct"] - cash_int - pik_int) * i["tax_rate"]
        fcf = e - cash_int - tax - rev * i["capex_pct"] - (rev - prev) * i["nwc_pct"]
        m1, m2 = min(tlb, tlb0 * i["term_loan_b_amort"]), min(notes, notes0 * i["senior_notes_amort"])
        pre = cash + fcf - m1 - m2
        draw = min(max(0.0, i["min_cash"] - pre), max(0.0, i["revolver_limit"] - rev_bal))
        repay = min(rev_bal, max(0.0, pre - i["min_cash"]))
        sweep = min(tlb - m1, max(0.0, pre - i["min_cash"] - repay))
        recap = i["recap_amount"] if t == i["recap_year"] else 0.0
        tlb += -m1 - sweep + recap
        notes -= m2
        pik += pik * i["pik_rate"]
        rev_bal += draw - repay
        cash = pre - sweep + draw - repay
        divs.append(recap)
        prev = rev
    xev = i["lbo_exit_multiple"] * e
    xeq = xev - (tlb + notes + pik + rev_bal) + cash
    out = {"ev": ev, "equity": eq, "exit_ev": xev, "exit_equity": xeq, "irr": None, "moic": None}
    if eq > 0:
        out["moic"] = (xeq + sum(divs)) / eq
        if xeq > 0:
            out["irr"] = (xeq / eq) ** (1 / n) - 1 if not any(divs) else _irr([-eq] + divs[:-1] + [divs[-1] + xeq])
    return out


_LBO_INPUTS = ("revenue_ltm", "margin_ltm", "growth_first", "growth_last", "margin_last", "da_pct", "capex_pct",
               "nwc_pct", "tax_rate", "lbo_entry_multiple", "lbo_fees_pct", "lbo_exit_multiple", "term_loan_b_x",
               "term_loan_b_rate", "term_loan_b_amort", "senior_notes_x", "senior_notes_rate", "senior_notes_amort",
               "min_cash", "revolver_limit", "revolver_rate", "pik_x", "pik_rate", "recap_year", "recap_amount")


def recompute_lbo(wb, vals: _Values, names: dict, cmp: _Cmp):
    if "lbo_irr" not in names or "LBO" not in wb.sheetnames:
        return
    got = {k: vals.get(*names[k]) if k in names else None for k in _LBO_INPUTS}
    if not all(_num(v) for v in got.values()):
        return
    ws = wb["LBO"]
    hdr = _find_row(ws, r"^line item")
    if hdr is None:
        return
    n = len(_forecast_cols(ws, hdr, 3))
    if n < 2:
        return
    ref = lbo_reference(got, n)
    sh = "the LBO tab"
    cmp.add("%s!%s" % names["lbo_irr"], "sponsor IRR", sh, vals.get(*names["lbo_irr"]), ref["irr"], "pct")
    if "lbo_moic" in names:
        cmp.add("%s!%s" % names["lbo_moic"], "money multiple", sh, vals.get(*names["lbo_moic"]), ref["moic"], "x")
    for pat, what, key in ((r"^purchase enterprise value", "purchase enterprise value", "ev"),
                           (r"^equity: sponsor and management", "equity cheque", "equity"),
                           (r"^exit enterprise value", "exit enterprise value", "exit_ev"),
                           (r"^exit equity value", "exit equity value", "exit_equity")):
        r = _find_row(ws, pat)
        if r:
            cmp.add(f"LBO!B{r}", what, sh, vals.get("LBO", f"B{r}"), ref[key], "$")


def _peer_blocks(ws):
    """(header row, {key: column}, first, last) for every comps-style table on the sheet."""
    keys = {"share price": "price", "diluted shares": "shares", "total debt": "debt", "cash": "cash",
            "revenue ltm": "revenue", "ebitda ltm": "ebitda", "equity value": "equity", "enterprise value": "ev",
            "ev / revenue ltm": "ev_rev", "ev / ebitda ltm": "ev_ebitda", "ebitda margin": "margin"}
    for r in range(1, min(_mr(ws), 300) + 1):
        col = {}
        for c in range(1, _mc(ws) + 1):
            v = ws.cell(r, c).value
            if isinstance(v, str):
                k = keys.get(re.sub(r"\s*\(.*?\)\s*$", "", v.strip().lower()))
                if k:
                    col[k] = c
        if {"price", "shares", "debt", "cash", "ebitda", "ev", "ev_ebitda"} <= col.keys():
            first = r + 1
            last = first
            while last <= _mr(ws) and ws.cell(last, 1).value not in (None, "") and \
                    str(ws.cell(last, 1).value).strip().lower() not in ("mean", "median", "average"):
                last += 1
            yield r, col, first, last - 1


def recompute_comps(wb, vals: _Values, names: dict, cmp: _Cmp):
    for ws in wb.worksheets:
        for hdr, col, first, last in _peer_blocks(ws):
            L = {k: get_column_letter(c) for k, c in col.items()}
            sh = ws.title
            ev_ebitda, ev_rev, margins = [], [], []
            for r in range(first, last + 1):
                g = lambda k: vals.get(sh, f"{L[k]}{r}") if k in L else None  # noqa: E731
                price, shares, debt, cash, rev, ebitda = (g(k) for k in ("price", "shares", "debt", "cash", "revenue", "ebitda"))
                if not all(_num(x) for x in (shares, debt, cash, ebitda)) or not _num(price):
                    continue
                peer = str(ws.cell(r, 1).value)
                eqv = price * shares if price > 0 and shares > 0 else None
                evv = eqv + debt - cash if eqv is not None else None
                where = lambda k: f"{sh}!{L[k]}{r}"  # noqa: E731
                lab = f"{sh} for {peer}"
                if eqv is not None and "equity" in L:
                    cmp.add(where("equity"), "equity value", lab, g("equity"), eqv, "$")
                if evv is not None:
                    cmp.add(where("ev"), "enterprise value", lab, g("ev"), evv, "$")
                for key, den, store in (("ev_ebitda", ebitda, ev_ebitda), ("ev_rev", rev, ev_rev)):
                    if key not in L or evv is None or not _num(den):
                        continue
                    want = evv / den if den > 0 and evv > 0 else "NM"
                    have = g(key)
                    if want == "NM":
                        if _num(have):
                            cmp.compared += 1
                            cmp.out.append(_finding(
                                "recompute_mismatch", "X7", "error", where(key),
                                f"The {'EV / EBITDA' if key == 'ev_ebitda' else 'EV / revenue'} multiple for {peer} "
                                f"on {sh} shows {have:.2f}x; with these inputs it is not meaningful (NM). "
                                "Restore the formula."))
                    else:
                        cmp.add(where(key), "EV / EBITDA multiple" if key == "ev_ebitda" else "EV / revenue multiple",
                                lab, have, want, "x")
                        store.append(want)
                if "margin" in L and _num(rev) and rev > 0:
                    cmp.add(where("margin"), "EBITDA margin", lab, g("margin"), ebitda / rev, "pct")
                    margins.append(ebitda / rev)
            lo, hi = vals.get(*names["pctl_low"]) if "pctl_low" in names else 0.25, \
                vals.get(*names["pctl_high"]) if "pctl_high" in names else 0.75
            for key, data in (("ev_ebitda", ev_ebitda), ("ev_rev", ev_rev), ("margin", margins)):
                if key not in L or not data:
                    continue
                srt = sorted(data)

                def pct(q):
                    k = (len(srt) - 1) * q
                    f, c = math.floor(k), math.ceil(k)
                    return srt[f] + (srt[c] - srt[f]) * (k - f)
                stats = {"mean": sum(data) / len(data), "median": median(data), "25th percentile": pct(lo),
                         "75th percentile": pct(hi)}
                for r in range(last + 1, min(last + 8, _mr(ws) + 1)):
                    lab = str(ws.cell(r, 1).value or "").strip().lower()
                    stat = stats.get(lab)
                    if stat is None:
                        continue
                    f = ws.cell(r, col[key]).value
                    m = re.search(r"\(\$?([A-Z]+)\$?(\d+):\$?([A-Z]+)\$?(\d+)", f) if isinstance(f, str) else None
                    if m and (int(m.group(2)) != first or int(m.group(4)) != last):
                        continue                         # a statistic over a chosen subset of peers: left alone
                    cmp.add(f"{sh}!{L[key]}{r}", f"{lab} {'EV / EBITDA' if key == 'ev_ebitda' else key}",
                            f"the {sh} tab", vals.get(sh, f"{L[key]}{r}"), stat, "pct" if key == "margin" else "x")


def _bs_rows(ws, B) -> dict[str, int]:
    rows: dict[str, int] = {}
    for r in range(1, min(_mr(ws), 600) + 1):
        lab = _label(ws, r)
        if not lab:
            continue
        for key in ("assets", "liab_equity", "liabilities", "equity"):
            if re.search(B[f"{key}_regex"], lab) and key not in rows:
                rows[key] = r
    return rows


def _period_cols(ws, row: int) -> list[int]:
    return [c for c in range(2, _mc(ws) + 1) if ws.cell(row, c).value is not None and _amounts(ws, row, c)]


def _amounts(ws, row: int, c: int) -> bool:
    """The column holds amounts, which add up. Page numbers of a contents list and note numbers of a balance sheet are small, typed and under no period
    and no currency; a change on the year before is a percentage or a quotient."""
    x = ws.cell(row, c)
    if "%" in str(x.number_format or "") or "/" in str(x.value):
        return False
    if not _num(x.value) or abs(x.value) >= 1000:
        return True
    above = [v for r in range(row - 1, 0, -1) if (v := ws.cell(r, c).value) is not None]
    return any(W.period(v) or isinstance(v, str) and W.money_unit(v) for v in above)


_DATE = re.compile(r"\s*\d{1,2}[./-]\d{1,2}[./-](?:\d{2}|\d{4})\s*")


def _period_over(ws, get, row: int, c: int):
    """The period a column is headed with and nothing else, else None: "Of which in dollars", "Due within a year" and "Closing" are none. A currency, "Actual"
    or "Budget" under the year is passed over."""
    for r in range(row - 1, 0, -1):
        v = ws.cell(r, c).value
        if isinstance(v, str) and v.startswith("="):
            v = get(f"{get_column_letter(c)}{r}")
        if _num(v):
            years = [x.value for x in ws[r] if _num(x.value)]
            if (p := W.period(v)) and all(W.period(x) for x in years) and all(abs(x - y) <= 1 for x, y in zip(years, years[1:])):
                return p                                    # 2026, 2025 and no amounts near 2,000
        elif isinstance(v, str) and not re.search(r"\w", v):
            continue
        elif v is not None:
            if p := W.period(v) or isinstance(v, str) and _DATE.fullmatch(v) and v.strip():
                return p
            if not isinstance(v, str) or W.unit(v) != "money" and not W.period(f"{v} 2026"):
                return None
    return None


def _last_place(ws, get, c: int, rows: dict[str, int], used: list, assets: float) -> float:
    """One unit of the last place in which the two sides of a balance sheet are given, the coarser of the two: 1 where a side is whole, 0.1 for 18.9 on both.
    Each side may be rounded by itself, so a difference of one unit shows nothing. A side is as fine as its totals, stored or shown (19.0), or as two of its larger
    lines (a tenth of the assets or more): one alone with decimals over whole totals isn't a part of them, such as a ratio, a share price or a headcount."""
    def fine(r):
        x, shown = get(f"{get_column_letter(c)}{r}"), re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].', "", str(ws.cell(r, c).number_format)).split(";")[0]
        if not _num(x) or "%" in shown:
            return None
        cut = re.search(r"\.([0#?]+)(,?)", shown)
        return abs(x), max(len(f"{abs(x):.6f}".rstrip("0").partition(".")[2]), len(cut[1]) if cut and not cut[2] else 0)
    first, last = sorted((rows["assets"], max(r for r in used if r != rows["assets"])))
    places = []
    for side in (range(1, first + 1), range(first + 1, last + 1)):
        got = {r: f for r in side if (f := fine(r))}
        lines = sorted((n for r, (x, n) in got.items() if r not in used and x >= abs(assets) / 10), reverse=True)
        places.append(max([n for r, (_, n) in got.items() if r in used] + lines[1:2], default=0))
    return 10.0 ** -min(places)


def off_balance(ws, get, rows: dict[str, int], within) -> tuple[list, list, int]:
    """[(column, assets, liabilities plus equity)] where a balance sheet doesn't balance and the figures leave no other reading, the same where
    they may have one, which is a question ("Closing", "Members' share"), and how many columns were looked at. `get`: the value of a cell.
    A column may show a part of the balance sheet, which need not balance: what is in dollars, due within a year or pledged. So a column is called off when it
    has equity and is the only one, or stands under a period and isn't a part of a column that balances (the total beside the years in which the items fall due). Parts
    that balance only together, one currency or year each, are not called off either. Liabilities may be shown as a negative, above net assets, and so may all that stands against the assets."""
    seen: dict[int, tuple] = {}
    used = [r for k, r in rows.items() if k == "assets" or (k == "liab_equity") == ("liab_equity" in rows)]
    for c in range(2, _mc(ws) + 1):
        v = {k: get(f"{get_column_letter(c)}{r}") for k, r in rows.items()}
        both = v.get("liab_equity")
        split = [v.get("liabilities"), v.get("equity")]
        if "liab_equity" not in rows:
            both = sum(split) if all(map(_num, split)) else None
        if _num(v["assets"]) and _num(both) and v["assets"] >= 0:      # debts, or the whole other side, shown as a negative
            signs = [both, *([split[1] - split[0]] if "liab_equity" not in rows and split[0] < 0 else []), *([-both] if both < 0 and not any(_num(x) and x > 0 for x in split) else [])]
            both = min(signs, key=lambda x: abs(v["assets"] - x))
        if not _num(v["assets"]) or not _num(both) or len({_time_over(ws, r, c) for r in used}) > 1:      # two balance sheets, one below the other
            continue
        if not _amounts(ws, rows["assets"], c) and not (all(map(_num, split)) and both >= 100 and split[0] > 0 and abs(sum(split) - both) <= 1e-7 * both):
            continue                                        # numbers of pages or notes don't add up, and below 100 they might by chance
        whole = 0 not in split and split[0] != both         # a balance sheet without equity is a part of one
        seen[c] = (v["assets"], both, [abs(x) if _num(x) else 0 for x in v.values()], _period_over(ws, get, rows["assets"], c), whole)
    off = [c for c, (a, both, *_) in seen.items() if abs(a - both) > within(a) and abs(a - both) > _last_place(ws, get, c, rows, used, a) * (1 + 1e-6) + 1e-12 * abs(a)]
    if len(off) > 1 and abs(sum(seen[c][0] - seen[c][1] for c in off)) <= within(max(seen[c][0] for c in off)):
        return [], [], len(seen)
    out, asked = [], []
    for c in off:
        a, both, figures, when, whole = seen[c]
        part = any(d not in off and seen[d][3] in (None, when) and all(x <= y for x, y in zip(figures, seen[d][2])) for d in seen)
        if whole:
            (out if (len(seen) == 1 if when is None else not part) else asked).append((c, a, both))
    return out, asked, len(seen)


def _reads_rows(formula, rows) -> bool:
    """A formula that reads one of these rows of its own sheet (a reference without a sheet name)."""
    f = str(formula or "")
    if not f.startswith("="):
        return False
    f = re.sub(r"('[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+(:\$?[A-Z]{1,3}\$?\d+)?", "", f)
    return any(int(m.group(1)) in rows for m in re.finditer(r"(?<![A-Za-z_$])\$?[A-Z]{1,3}\$?(\d+)(?!\d)", f))


def _time_over(ws, row: int, c: int):
    """The year or month at the head of a cell's column: two balance sheets may stand one below the other."""
    for r in range(row - 1, 0, -1):
        v = ws.cell(r, c).value
        if (p := W.period(v)) and (not _num(v) or all(x.value is None or W.period(x.value) or isinstance(x.value, str) and W.unit(x.value) for x in ws[r])):
            return p
    return None


def recompute_statements(wb, vals: _Values, B, cmp: _Cmp):
    """Balance sheet balances and the cash flow's closing cash equals the balance sheet's cash, every period, to the
    cent (the forge rule allows half a unit; a recomputation does not)."""
    for ws in wb.worksheets:
        rows = _bs_rows(ws, B)
        if "assets" not in rows or not ({"liab_equity"} <= rows.keys() or {"liabilities", "equity"} <= rows.keys()):
            continue
        off, _, looked = off_balance(ws, lambda at, t=ws.title: vals.get(t, at), rows, lambda a: max(0.01, 1e-7 * abs(a)))
        cmp.compared += looked
        for c, a, le in off:
            cmp.out.append(_finding(
                "bs_imbalance", "X3", "error", f"{ws.title}!{get_column_letter(c)}{rows['assets']}",
                f"The balance sheet on {ws.title} does not balance: total assets are {_as_shown(a)} and "
                f"liabilities plus equity are {_as_shown(le)} (off by {_as_shown(a - le)}), in the sheet's "
                "own units."))
        cash_bs = _find_row(ws, r"^cash( and cash equivalents| & equivalents| and equivalents)?\s*(\(.*\))?\s*$")
        cf = _find_row(ws, r"^((closing|ending) cash|cash (at )?(the )?(end|close)\b|closing cash balance)")
        if cash_bs and cf and cf != cash_bs:
            # printed reconciling items (cash equivalents the cash flow counts that the balance sheet shows on another
            # line, e.g. treasury bills of three months or less): each a line of its own, not a plug that reads the
            # two cash rows themselves (Oriental Weavers prints such a bridge under its closing cash)
            recon = [r for r in range(1, _mr(ws) + 1)
                     if re.match(r"reconciling item to the cash flow'?s closing cash", _label(ws, r), re.I)]
            for c in _period_cols(ws, cf):
                L = get_column_letter(c)
                x, y = vals.get(ws.title, f"{L}{cf}"), vals.get(ws.title, f"{L}{cash_bs}")
                if _num(x) and _num(y):
                    cmp.compared += 1
                    items = [vals.get(ws.title, f"{L}{r}") for r in recon
                             if not _reads_rows(ws[f"{L}{r}"].value, (cf, cash_bs))]
                    rec = sum(v for v in items if _num(v))
                    if abs(x - y - rec) > max(0.01, 1e-7 * abs(x)):
                        cmp.out.append(_finding(
                            "cash_tie", "X7", "error", f"{ws.title}!{L}{cash_bs}",
                            f"Cash on the balance sheet ({y:,.0f}) is not the closing cash on the cash flow "
                            f"({x:,.0f}) on {ws.title}" + (f", even with the {len(items)} reconciling item(s) "
                                                           f"({rec:,.0f})" if items else "")
                            + ": show the printed lines that reconcile them, or correct the reading."))


# ------------------------------------------------------------------------------------------------ structure
def _refs(wb, sheet: str, formula: str, names: dict | None = None) -> list[tuple[str, int, int]]:
    """(sheet, row, col) of every single cell or range corner a formula reads (ranges expanded when small). A caller
    that reads many formulas passes `names` (_names(wb), read once): reading them again for every formula made one
    finish check of a full three-statement model take minutes."""
    from engines.sheets.qa import formula_refs
    names = _names(wb) if names is None else names
    out = []
    try:
        refs = formula_refs(formula)
    except Exception:  # noqa: BLE001
        return out
    for sh, ref in refs:
        sh = sh or sheet
        ref = ref.replace("$", "")
        if sh == sheet and not re.fullmatch(r"[A-Za-z]{1,3}\d+(:[A-Za-z]{1,3}\d+)?", ref):
            tgt = names.get(ref.lower())
            if not tgt:
                continue
            sh, ref = tgt
        try:
            c0, r0, c1, r1 = range_boundaries(ref)
        except (ValueError, TypeError):
            continue
        if None in (c0, r0, c1, r1) or (c1 - c0 + 1) * (r1 - r0 + 1) > 400:
            continue
        out += [(sh, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)]
    return out


def _feeds(wb, names: dict, sheet: str, rows, row: int, col: int) -> bool:
    """A total of this column is worked out from the cell, however many cells lie between."""
    todo, seen = [(sheet, r, col) for r in rows], set()
    while todo and len(seen) < 20000:
        sh, r, c = todo.pop()
        x = getattr(wb[sh], "_cells", {}).get((r, c)) if sh in wb.sheetnames else None
        for y in _refs(wb, sh, x.value, names) if x is not None and isinstance(x.value, str) and x.value.startswith("=") else []:
            if y == (sheet, row, col):
                return True
            if y not in seen:
                seen.add(y)
                todo.append(y)
    return False


def plug_findings(wb, B) -> list[dict]:
    out = []
    names = _names(wb)
    for ws in wb.worksheets:
        rows = _bs_rows(ws, B)
        if "assets" not in rows or not ("liab_equity" in rows or {"liabilities", "equity"} <= rows.keys()):
            continue
        total_rows = set(rows.values())
        title = ws.title
        rev = {v: k for k, v in rows.items()}

        def reads(cell_formula, sheet=title):
            return {rr for sh, rr, _ in _refs(wb, sheet, cell_formula, names) if sh == title and rr in total_rows}
        # a cell whose formula subtracts one total from another is an imbalance in disguise
        imbalance_cells = set()
        for r in range(1, _mr(ws) + 1):
            for c in range(2, _mc(ws) + 1):
                v = ws.cell(r, c).value
                if r not in total_rows and isinstance(v, str) and v.startswith("=") and len(reads(v)) >= 2:
                    imbalance_cells.add((r, c))
        for r in range(1, min(_mr(ws), 600) + 1):
            lab = _label(ws, r)
            if not lab or (_CHECKISH.search(lab) and r not in total_rows):
                continue
            for c in range(2, _mc(ws) + 1):
                v = ws.cell(r, c).value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                hit = reads(v) - {r}
                via = {(rr, cc) for sh, rr, cc in _refs(wb, title, v, names) if sh == title and (rr, cc) in imbalance_cells}
                where = f"{title}!{get_column_letter(c)}{r}"
                if r in total_rows:
                    bad = {k for k in hit if rev[k] in ("assets", "liab_equity")} if rev[r] != "assets" else \
                        {k for k in hit if rev[k] != "assets"}
                    if rev[r] == "liab_equity":
                        bad = {k for k in hit if rev[k] == "assets"}
                    if bad:
                        out.append(_finding(
                            "plug_total", "X3", "error", where,
                            f"'{lab}' on {title} is calculated from {', '.join(sorted(_label(ws, k) for k in bad))}, "
                            "so the balance sheet balances by construction, not because the numbers agree. Build "
                            "each total from its own lines."))
                        break
                elif (hit or via) and _feeds(wb, names, title, total_rows, r, c):      # net assets, or both sides added up, that no total reads closes nothing
                    what = ", ".join(sorted(_label(ws, k) for k in hit)) or "the gap between assets and liabilities plus equity"
                    out.append(_finding(
                        "plug_line", "X3", "error", where,
                        f"'{lab}' on {title} is calculated from {what}, so it absorbs whatever the balance sheet is "
                        "off by, whatever its name. Link it to the cash flow or a schedule instead."))
                    break
    return out


_CMP = {"<", "<=", ">", ">="}


def _operand_value(wb, vals: _Values, names: dict, sheet: str, text: str):
    t = text.replace("$", "")
    if re.fullmatch(r"-?\d+(\.\d+)?([eE][+-]?\d+)?", t):
        return float(t)
    tgt = names.get(t.lower())
    if tgt:
        v = vals.get(*tgt) if vals is not None else None
        if not _num(v):
            raw = wb[tgt[0]][tgt[1]].value
            v = raw if _num(raw) else None
        return v
    m = re.fullmatch(r"(?:'?([^'!]+)'?!)?([A-Za-z]{1,3}\d+)", t)
    if m:
        sh = m.group(1) or sheet
        v = vals.get(sh, m.group(2)) if vals is not None and sh in wb.sheetnames else None
        if not _num(v) and sh in wb.sheetnames:
            raw = wb[sh][m.group(2)].value
            v = raw if _num(raw) else None
        return v
    return None


def _scale(wb, vals: _Values, B) -> tuple[float | None, float | None]:
    """(largest total assets, largest figure anywhere outside the checks tabs)."""
    assets, biggest = None, None
    for ws in wb.worksheets:
        if names_check(ws.title):
            continue
        rows = _bs_rows(ws, B)
        for r in ([rows["assets"]] if "assets" in rows else []):
            for c in _period_cols(ws, r):
                v = vals.get(ws.title, f"{get_column_letter(c)}{r}")
                if _num(v):
                    assets = max(assets or 0.0, abs(v))
        for row in ws.iter_rows(max_row=min(_mr(ws), 600)):
            for cell in row:
                v = cell.value
                v = vals.get(ws.title, cell.coordinate) if isinstance(v, str) and v.startswith("=") else v
                if _num(v) and not (_INPUT_SHEET.search(ws.title) and abs(v) > 1e9):
                    biggest = max(biggest or 0.0, abs(v))
    return assets, biggest


def check_findings(wb, vals: _Values, B, plug_cells: set) -> list[dict]:
    out = []
    names = _names(wb)
    assets, biggest = _scale(wb, vals, B)
    seen_tol: set = set()
    for ws in wb.worksheets:
        if not names_check(ws.title):
            continue
        for row in ws.iter_rows(max_row=min(_mr(ws), 600)):
            for c in row:
                v = c.value
                where = f"{ws.title}!{c.coordinate}"
                if c.column > 1 and (isinstance(v, bool) or (isinstance(v, str) and v.strip().upper() in
                                                              ("OK", "PASS", "TRUE"))):
                    if c.row <= ws.min_row or _label(ws, c.row).lower() in ("check", "checks", "status", "test"):
                        continue                                   # a column heading, not a result
                    out.append(_finding("check_typed", "X12", "error", where,
                                        f"The check '{_label(ws, c.row)}' on {ws.title} is typed in as "
                                        f"{v!s}, not worked out from the model, so it can never fail."))
                    continue
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                try:
                    toks = [t for t in Tokenizer(v).items]
                except Exception:  # noqa: BLE001
                    continue
                label = _label(ws, c.row) or c.coordinate
                # 1. tolerance looser than the figures it guards
                for i, t in enumerate(toks):
                    if t.type == Token.OP_IN and t.value in _CMP:
                        for nb in (toks[i - 1] if i else None, toks[i + 1] if i + 1 < len(toks) else None):
                            if nb is None or nb.type != Token.OPERAND:
                                continue
                            if nb.subtype == Token.NUMBER:
                                tol = float(nb.value)
                            elif nb.subtype == Token.RANGE:
                                tol = _operand_value(wb, vals, names, ws.title, nb.value)
                                if not _num(tol):
                                    continue
                                if "tol" not in nb.value.lower():
                                    continue
                            else:
                                continue
                            key = (nb.value, round(tol, 12))
                            limit = TOL_SHARE_OF_ASSETS * assets if assets else None
                            hopeless = tol >= ALWAYS_OK_ABS or (biggest is not None and biggest > 0 and tol >= biggest
                                                                and tol > 1)
                            if hopeless and where not in seen_tol:
                                seen_tol.add(where)
                                out.append(_finding(
                                    "check_cannot_fail", "X12", "error", where,
                                    f"The check '{label}' on {ws.title} passes while the difference is under "
                                    f"{tol:,.6g}, which is larger than every figure in the model, so it always says "
                                    "OK. Use a tolerance of a cent or less."))
                            elif limit is not None and tol > limit and key not in seen_tol:
                                seen_tol.add(key)
                                out.append(_finding(
                                    "check_tolerance_loose", "X12", "warning", where,
                                    f"The checks on {ws.title} allow a difference of {tol:,.6g}, more than 0.5% of "
                                    f"total assets ({limit:,.6g}). A balance sheet that far out would still read OK."))
                # 2. a figure checked against itself, or an IF that always answers OK
                body = v[1:]
                m = re.fullmatch(r"\s*(?:ABS\()?\s*([A-Za-z_'!$\d.:]+?)\s*[-=]\s*\1\s*\)?\s*", body)
                same = bool(m)
                if not same:
                    # every token but blanks: MIN(x)=MAX(x) has functions between x and x, and is no self-compare
                    ops = [t for t in toks if t.type != Token.WSPACE]
                    for j in range(len(ops) - 2):
                        a, o, b = ops[j:j + 3]
                        if a.type == b.type == Token.OPERAND and o.value in ("-", "=", "<=", ">=") and \
                                a.subtype == b.subtype == Token.RANGE and a.value.replace("$", "") == b.value.replace("$", ""):
                            same = True
                if same:
                    out.append(_finding("check_self", "X12", "error", where,
                                        f"The check '{label}' on {ws.title} compares a figure with itself ({v[:60]}), "
                                        "so it can never fail. Compare the two figures that should agree."))
                    continue
                if re.search(r'(?i)IF\(\s*(TRUE|1\s*=\s*1)\s*,', body) or \
                        re.fullmatch(r'(?is)\s*IF\(.*,\s*"OK"\s*,\s*"OK"\s*\)\s*', body):
                    out.append(_finding("check_always_ok", "X12", "error", where,
                                        f"The check '{label}' on {ws.title} answers OK whatever the numbers are "
                                        f"({v[:60]})."))
                    continue
                if re.search(r"(?i)IFERROR\(.*,\s*0\s*\)\s*$", body) and not re.search(r'(?i)"OK"', body):
                    out.append(_finding("check_hides_errors", "X12", "warning", where,
                                        f"The check '{label}' on {ws.title} turns an error into 0, so a broken "
                                        "reference reads as a pass."))
                # 3. a check that reads a balancing line
                for sh, rr, cc in _refs(wb, ws.title, v, names):
                    if (sh, rr) in plug_cells:
                        out.append(_finding("check_reads_plug", "X12", "error", where,
                                            f"The check '{label}' on {ws.title} compares a figure with a balancing "
                                            "line that is itself forced to match, so it proves nothing."))
                        break
    return out


# ------------------------------------------------------------------------------------------------ hardcodes
def _blue(c) -> bool:
    col = c.font.color if c.font is not None else None
    return bool(col is not None and col.type == "rgb" and str(col.rgb).upper().endswith("0000FF"))


def _header_fill(c) -> bool:
    return c.fill is not None and c.fill.fgColor is not None and str(c.fill.fgColor.rgb).endswith("1B2333")


def _column_is_actual(ws, c) -> bool:
    for r in range(1, min(c.row, 14)):
        h = ws.cell(r, c.column).value
        if isinstance(h, str) and not h.startswith("=") and _ACTUAL_HEADER.search(h):
            return True
    return False


def _col_has_formula(ws, c) -> bool:
    """Another row of this cell's column holds a formula: the column is a calculated series, not a column of data."""
    return any(isinstance(ws.cell(r, c.column).value, str) and ws.cell(r, c.column).value.startswith("=")
               for r in range(1, min(_mr(ws), 600) + 1) if r != c.row)


def _said_on_purpose(wb, sheet: str, r: int, c: int) -> bool:
    """A note in the file says that this figure was typed on purpose. The logic audit asks about it (logic._typed)."""
    from engines.sheets.logic import noted
    return noted(wb, sheet, r, c)


def hardcode_findings(wb, names: dict) -> list[dict]:
    """Typed numbers that should be formulas: in a cell a defined output name points at, on a row labelled as a
    valuation result (enterprise value, IRR, WACC ...), or in a row that otherwise holds formulas. Input-styled (blue)
    cells stay allowed unless they sit on one of the first two; so does a column of reported actuals, and a figure that a comment or a note
    explains."""
    out = []
    if not any(_MODEL_TABS.search(ws.title) for ws in wb.worksheets):
        return out                                   # a list or table: its numbers are data, not a calculation
    belongs, heads = _assumed(wb), _assumed(wb, heads=True)
    named_out = {v: k for k, v in names.items() if _OUTPUT_NAME.search(k)}
    for ws in wb.worksheets:
        if names_check(ws.title) or _COVERISH.search(ws.title):
            continue
        is_input_tab = bool(_INPUT_SHEET.search(ws.title)) and not re.search(r"(?i)output|calc|model", ws.title)
        n = 0
        for r in range(1, min(_mr(ws), 600) + 1):
            cells = [ws.cell(r, c) for c in range(2, _mc(ws) + 1)]
            n_formulas = sum(1 for c in cells if isinstance(c.value, str) and c.value.startswith("="))
            lab = _label(ws, r)
            for c in cells:
                v = c.value
                if not _num(v) or _header_fill(c) or (ws.title, r, c.column) in heads:
                    continue
                if isinstance(v, int) and 1900 <= v <= 2100 and (r <= 12 or (c.font and c.font.bold)):
                    continue                                    # a year heading
                by_name = (ws.title, c.coordinate) in named_out
                by_label = bool(_OUTPUT_LABEL.fullmatch(re.sub(r"\s*\(.*?\)\s*$", "", lab))) and not is_input_tab
                by_row = (n_formulas >= 2 and not is_input_tab and (ws.title, r, c.column) not in belongs and not _blue(c) and _col_has_formula(ws, c)
                          and any(isinstance(ws.cell(r, cc).value, str) and ws.cell(r, cc).value.startswith("=")
                                  for cc in (c.column - 1, c.column + 1) if cc >= 2)
                          and any(isinstance(cc.value, str) and cc.value.startswith("=") for cc in cells[:c.column - 2]))      # the opening balance starts its row
                if by_name:
                    what = f"'{named_out[(ws.title, c.coordinate)]}'"
                elif by_label or by_row:
                    if _column_is_actual(ws, c) or not by_label and (c.comment or _said_on_purpose(wb, ws.title, r, c.column)):
                        continue
                    what = f"'{lab}'" if lab else "a calculated row"
                else:
                    continue
                n += 1
                if n <= 12:
                    out.append(_finding(
                        "hardcoded_output", "X1", "error", f"{ws.title}!{c.coordinate}",
                        f"{what} on {ws.title} holds the typed number {v:,.6g}, not a formula. A figure the model "
                        "calculates must read its inputs; type only assumptions, in blue on the inputs tab."))
        if n > 12:
            out.append(_finding("hardcoded_output", "X1", "error", f"{ws.title}!A1",
                                f"{n - 12} more typed numbers on {ws.title} where formulas belong."))
    return out


# ------------------------------------------------------------------------------------------------ entry point
def findings(wb_f, wb_v=None, path: str | None = None, hardcodes: bool = True) -> dict:
    """{"findings": [...], "compared": n}. wb_f is the workbook with formulas, wb_v the recalculated copy (data_only);
    without wb_v the in-Python evaluator reads the file at `path`."""
    from engines.forge.common import load_rules
    B = load_rules()["xlsx"]["balance"]
    names = _names(wb_f)
    vals = _Values(wb_f, wb_v, path)
    cmp = _Cmp()
    out: list[dict] = []
    if vals.live:
        for fn in (recompute_dcf, recompute_lbo, recompute_comps):
            try:
                fn(wb_f, vals, names, cmp)
            except Exception as e:  # noqa: BLE001 - one recomputation failing must not hide the others
                from meshpool_harness.core.swallowed import swallowed
                swallowed(e, f"sheets.truth.{fn.__name__}")
        try:
            recompute_statements(wb_f, vals, B, cmp)
        except Exception as e:  # noqa: BLE001
            from meshpool_harness.core.swallowed import swallowed
            swallowed(e, "sheets.truth.recompute_statements")
    out += cmp.out
    plugs = plug_findings(wb_f, B)
    out += plugs
    plug_cells = {(p["cell"].split("!")[0], int(re.sub(r"\D", "", p["cell"].split("!")[1]))) for p in plugs}
    try:
        for f in check_findings(wb_f, vals, B, plug_cells):
            out.append(f)
    except Exception as e:  # noqa: BLE001
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.truth.check_findings")
    if hardcodes:
        out += hardcode_findings(wb_f, names)
    seen, uniq = set(), []
    for f in out:
        k = (f["check"], f["cell"])
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return {"findings": uniq, "compared": cmp.compared}
