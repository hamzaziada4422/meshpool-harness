"""The MD rubric for a DCF, checked on the workbook (and the deck made from it) without a model.

A managing director signs off a DCF only when it is a proper banker DCF: a revenue build from drivers, margin, D&A,
capex and working-capital schedules, unlevered free cash flow, a WACC built up from sourced pieces, a terminal value
by Gordon growth and by an exit multiple with a cross-check, the mid-year convention, an EV to equity bridge, a value
per share on diluted shares, sensitivity tables, live formulas and no hard-codes, and a deck whose figures are the
workbook's. The written rubric is app/docs/dcf/MD_RUBRIC.md; this module checks every item of it that a program can
check, so the model fixes those before any reviewer reads the work, and the MD reviewer (engines/review/personas.py)
gets the result in its digest and spends its attention on judgement.

    res = grade("model.xlsx", deck="deck.pptx")      # {"items": [...], "score": 0-10, "passed": bool, "blocking": n}
    print(report(res))
    python -m engines.valuation.dcf_md model.xlsx [deck.pptx]

Each item: {"id": "M8", "key": "wacc_build", "title", "status": "pass" | "fail" | "review" | "n/a",
"severity": "blocking" | "major", "detail", "where"}. A workbook with no DCF in it grades as not applicable.
"""
from __future__ import annotations

import re
import sys

from openpyxl import load_workbook

ERRORS = ("#REF!", "#DIV/0!", "#VALUE!", "#NAME?", "#N/A", "#NUM!", "#NULL!", "Err:", "#SPILL!", "#CALC!", "#GETTING_DATA")
SKIP = re.compile(r"^(cover|checks?|alerts|readme|notes?)$", re.I)
INPUTS = re.compile(r"input|assumption|scenario|wacc input", re.I)
HISTORY = re.compile(r"histor|spread|actuals?\b|filings?|market check|comps|precedent", re.I)
YEAR = re.compile(r"^(?:FY\s?)?((?:19|20)\d\d)\s?[AEFBP]?$|^(?:19|20)\d\d[AEFBP]$", re.I)
REF = re.compile(r"(?:(?:'[^']+'|[A-Za-z_][\w .]*)!)?\$?([A-Z]{1,3})\$?(\d+)(?![\w(])")
LITERAL = re.compile(r"(?<![\w.$:])(\d+(?:\.\d+)?(?:E-?\d+)?)(?![\w(!:])", re.I)
OK_LITERALS = {0, 1, 2, 3, 4, 5, 0.5, 100, 365, 360, 12, 4, 1e-9, 1e-6, 1000, 1000000}

# id, key, title, severity: the written rubric (docs/dcf/MD_RUBRIC.md) in the order an MD reads a DCF
ITEMS = [
    ("M1", "revenue_build", "Revenue is built from operating drivers (volume x price, customers x ARPU, segments), "
     "not one growth rate", "blocking"),
    ("M2", "sources", "Every input carries a source, a rationale and a range; illustrative values are marked",
     "blocking"),
    ("M3", "margins", "Margin schedule: EBITDA (or gross and operating) margin by year, tied to history and peers",
     "blocking"),
    ("M4", "da", "D&A schedule by year (from the asset base or a sourced % of revenue / capex)", "blocking"),
    ("M5", "capex", "Capex schedule by year", "blocking"),
    ("M6", "nwc", "Working-capital schedule: the change in NWC by year", "blocking"),
    ("M7", "ufcf", "Unlevered free cash flow = EBITDA - tax on EBIT - capex - change in NWC (or NOPAT + D&A - capex "
     "- change in NWC), every year a live formula", "blocking"),
    ("M8", "wacc_build", "WACC build: risk-free, beta (unlevered, relevered), ERP, cost of equity (CAPM), pre-tax and "
     "after-tax cost of debt, capital structure weights", "blocking"),
    ("M9", "beta_source", "Beta and capital structure are sourced (peer set or published industry data, with date)",
     "major"),
    ("M10", "tv_gordon", "Terminal value by Gordon growth", "blocking"),
    ("M11", "tv_exit", "Terminal value by exit multiple, when the user asks for one", "blocking"),
    ("M12", "tv_crosscheck", "The two terminal values are cross-checked: implied exit multiple of the Gordon value "
     "and implied growth of the exit value, gap explained", "blocking"),
    ("M13", "mid_year", "Mid-year discounting convention (or year-end stated and justified)", "blocking"),
    ("M14", "bridge", "EV to equity bridge: debt, cash and other claims itemised", "blocking"),
    ("M15", "per_share", "Value per share on diluted shares", "blocking"),
    ("M16", "sens_wacc_g", "Sensitivity table: value per share by WACC x terminal growth", "blocking"),
    ("M17", "sens_wacc_exit", "Sensitivity table: value per share by WACC x exit multiple", "major"),
    ("M18", "live_formulas", "Live formulas: no typed numbers in forecast rows, no hard-coded constants inside "
     "formulas", "blocking"),
    ("M19", "sanity", "Sane outputs: growth below WACC and the risk-free rate, terminal value share and implied "
     "multiple reasonable, WACC in a sane range", "major"),
    ("M20", "scenarios", "Base / bull / bear cases behind one switch", "major"),
    ("M21", "errors", "No error cells after recalculation", "blocking"),
    ("M22", "deck_ties", "The deck's DCF figures (value per share, EV, WACC, growth, exit multiple, TV share) are "
     "the workbook's", "blocking"),
    ("M23", "units", "Units and scale: value per share is positive and enterprise value is a sane multiple of revenue "
     "(a statement read in the wrong unit is off by a million)", "blocking"),
    ("M24", "bridge_ties", "Bridge debt and cash tie to the balance sheet, or the difference is sourced", "blocking"),
    ("M25", "shares_sourced", "The diluted share count is sourced or ties to the statements", "blocking"),
    ("M26", "terminal_reconcile", "Gordon and exit-multiple terminal values agree within half, or one is chosen and "
     "the other rejected in writing", "blocking"),
    ("M27", "exit_peers", "The exit multiple is a named peer set with each peer's multiple and date", "blocking"),
    ("M28", "rf_consistent", "One dated risk-free rate, the same on every tab", "blocking"),
    ("M29", "research_sourced", "The research tab shows a source for every headline assumption", "blocking"),
    ("M30", "own_gates", "The model's own release gates are clear (no BLOCK, few open REVIEW)", "blocking"),
    ("M31", "history_tie", "D&A and capex tie to the historical base; the terminal year is not a solved plug",
     "blocking"),
    ("M32", "gap_explained", "A value more than 25% from the market price is explained in writing with numbers, or fixed",
     "blocking"),
    ("M33", "spread_filled", "The historical spread carries revenue, operating profit, D&A, capex and working capital for "
     "every historical year", "blocking"),
    ("M34", "market_driven", "Revenue growth starts from a sourced market view or a driver build, never from the company's "
     "own history alone", "blocking"),
    ("M35", "stale_data", "The latest actual year is recent (within about 15 months of the valuation date, today) and no year "
     "already past is labelled an estimate", "blocking"),
    ("M36", "structure", "The workbook has the tabs a sound model has: summary, inputs, history, DCF, reverse DCF, multiples or "
     "comps, and a weighted triangulation of the methods", "major"),
    ("M37", "primary_method", "The conclusion names a primary method and says why, not an unexplained average of methods", "major"),
    ("M38", "football_complete", "The football field covers the DCF, trading comps, precedents, the 52-week range and the broker "
     "target range", "major"),
    ("M39", "wacc_build", "The WACC build is arithmetically sound: after-tax cost of debt is the pre-tax rate times one minus the tax "
     "rate (tax counted once), the cost of debt sits above the risk-free rate, and the WACC lies between the cost of debt and the "
     "cost of equity", "blocking"),
    ("M40", "reference_depth", "Each sheet carries the blocks of its closest reference sheet (historicals, revenue build, DCF "
     "lines, WACC build, comps, precedents, summary), not a thinner version of it", "major"),
]
WEIGHT = {"blocking": 1.0, "major": 0.6}


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _label(ws, r: int, upto: int = 3) -> str:
    for c in range(1, upto + 1):
        v = ws.cell(row=r, column=c).value
        if isinstance(v, str) and v.strip() and not v.startswith("="):
            return v.strip()
    return ""


class _Book:
    def __init__(self, path: str, values=None):
        self.path = path
        self.f = load_workbook(path)
        if values is None:
            try:
                from engines.sheets.qa import recalc_values
                values = recalc_values(path)
                self.recalculated = True
            except Exception:                                      # noqa: BLE001 - no LibreOffice: cached values
                values = load_workbook(path, data_only=True)
                self.recalculated = False
        else:
            self.recalculated = True
        self.v = values
        self.names = {}
        for k, dn in self.f.defined_names.items():
            dest = str(dn.attr_text)
            if "!" in dest and ":" not in dest:
                sh, _, cell = dest.rpartition("!")
                self.names[k.lower()] = (sh.strip("'"), cell.replace("$", ""))
        self.model_sheets = [ws for ws in self.f.worksheets if not SKIP.match(ws.title.strip())
                             and not INPUTS.search(ws.title) and not HISTORY.search(ws.title)]
        self.rows = []          # (sheet, row, label) of every labelled row on a model sheet (history tabs left out:
        # a schedule must be a forecast, and the filed history has every line without being one)
        for ws in self.model_sheets:
            for r in range(1, min(ws.max_row, 3000) + 1):
                lab = _label(ws, r)
                if lab:
                    self.rows.append((ws, r, lab))

    def name(self, n):
        loc = self.names.get(n.lower())
        if not loc or loc[0] not in self.v.sheetnames:
            return None
        return self.v[loc[0]][loc[1]].value

    def find(self, pattern, sheets=None, exclude=None):
        rx = re.compile(pattern, re.I)
        ex = re.compile(exclude, re.I) if exclude else None
        for ws, r, lab in self.rows:
            if sheets and ws.title not in sheets:
                continue
            if rx.search(lab) and not (ex and ex.search(lab)):
                yield ws, r, lab

    def first(self, pattern, sheets=None, exclude=None, series=False):
        """The first labelled row matching; series=True prefers a row with formulas across the years (a section
        heading that names the same thing comes before the row itself)."""
        hits = list(self.find(pattern, sheets, exclude))
        if series:
            return next((h for h in hits if len(self.formulas(h[0], h[1])) >= 2), hits[0] if hits else None)
        return hits[0] if hits else None

    def formulas(self, ws, r):
        """The formula cells of a row after its label, as (column, formula)."""
        out = []
        for c in range(2, min(ws.max_column, 60) + 1):
            v = ws.cell(row=r, column=c).value
            if isinstance(v, str) and v.startswith("="):
                out.append((c, v))
        return out

    def typed(self, ws, r):
        """Typed numbers in a row after its label (column, value)."""
        out = []
        for c in range(2, min(ws.max_column, 60) + 1):
            v = ws.cell(row=r, column=c).value
            if _num(v) is not None:
                out.append((c, v))
        return out

    def value(self, ws, r, col=2):
        return _num(self.v[ws.title].cell(row=r, column=col).value)

    def series_row(self, hit):
        """True when the row runs across several year columns (a schedule), with formulas in them."""
        if not hit:
            return False
        ws, r, _ = hit
        return len(self.formulas(ws, r)) >= 2


def is_dcf(path: str) -> bool:
    """A workbook carrying a DCF: a DCF tab, or the sheets engine's dcf_ names."""
    try:
        wb = load_workbook(path, read_only=True)
    except Exception:                                              # noqa: BLE001
        return False
    try:
        names = {k.lower() for k in wb.defined_names.keys()}
        if any(re.search(r"\bdcf\b|discounted cash", s, re.I) for s in wb.sheetnames) or \
                any(n.startswith("dcf_") for n in names):
            return True
        # by content: Deere in the app (Dec 2026) had Inputs, Model, Bridge and no DCF tab, so nothing was graded
        seen = set()
        for ws in wb.worksheets:
            for row in ws.iter_rows(min_col=1, max_col=2, max_row=300, values_only=True):
                for v in row:
                    if isinstance(v, str):
                        t = v.lower()
                        seen |= {k for k, pat in (("tv", "terminal value"), ("wacc", "wacc"),
                                                  ("fcf", "free cash flow"), ("disc", "discount")) if pat in t}
            if {"tv", "fcf"} <= seen and seen & {"wacc", "disc"}:
                return True
        return False
    finally:
        wb.close()


def _item(key, status, detail="", where=""):
    i = next(x for x in ITEMS if x[1] == key)
    return {"id": i[0], "key": key, "title": i[2], "severity": i[3], "status": status, "detail": detail,
            "where": where}


def _where(hit):
    return f"{hit[0].title}!A{hit[1]}" if hit else ""


def _refs(formula: str) -> set[tuple[str, int]]:
    return {(m.group(1), int(m.group(2))) for m in REF.finditer(formula or "")}


DRIVERS = re.compile(r"units?|volume|price|customer|subscriber|users?|arpu|capacity|utili[sz]ation|mw\b|stores?|"
                     r"seats?|shipments?|tonnes?|barrels?|occupancy|rooms?|per (unit|mw|user|store|customer|"
                     r"subscriber|seat)|same-store|backlog|bookings|loans|deposits|premiums?|headcount|orders?|"
                     r"transactions?|take rate|gmv|volume", re.I)


_XSHEET = re.compile(r"(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?")
_LINK = re.compile(r"=\s*'?([^'!]+?)'?!\$?[A-Z]{1,3}\$?(\d+)")


def _driver_rows(bk, ws, r, f):
    """The other rows a formula reads on its own sheet (row numbers), and whether it is the row's own last year
    grown at one rate (prev x (1 + g))."""
    own = _XSHEET.sub(" ", f or "")                 # a reference into another tab is not a row of this one
    other = {row for col, row in _refs(own) if row != r}
    own_prev = any(row == r for _, row in _refs(own))
    return other, own_prev


def _built(bk, ws, r, depth=0) -> tuple[bool, str]:
    """(True, how) when the revenue row in ws!r is a product or sum of operating drivers or segment lines, followed
    through a row that only links another ("Revenue = Revenue (driver)"); (False, why) when it is one line grown at a
    rate."""
    fs = bk.formulas(ws, r)
    if len(fs) < 2 or depth > 4:
        return False, "revenue is typed, not a formula across the forecast years"
    f = fs[min(2, len(fs) - 1)][1]                                  # a later year: the first one is often a link
    link = _LINK.fullmatch((f or "").strip())
    if link and link.group(1) in bk.f.sheetnames and bk.f[link.group(1)] is not ws:
        # 0.0.34: a three-statement tab's revenue only links the DCF's; grade the row it links to
        return _built(bk, bk.f[link.group(1)], int(link.group(2)), depth + 1)
    other, own_prev = _driver_rows(bk, ws, r, f)
    labs = {row: _label(ws, row) for row in other}
    if "SUM(" in f.upper() and len(other) >= 1 or len(other) >= 2 and not own_prev:
        rev_lines = [row for row, lb in labs.items() if re.search(r"revenue|sales", lb or "", re.I)
                     and not re.search(r"growth|%", lb or "", re.I)]
        if rev_lines and len(rev_lines) >= 2:
            return True, f"{len(rev_lines)} revenue lines: " + "; ".join(labs[x][:30] for x in rev_lines[:4])
        drivers = [lb for lb in labs.values() if DRIVERS.search(lb or "")]
        if drivers or len(other) >= 2 and not any(re.search(r"growth|%", lb or "", re.I) for lb in labs.values()):
            return True, " x ".join(sorted({lb[:30] for lb in labs.values() if lb}))
    if len(other) == 1 and not own_prev:
        row = next(iter(other))
        return _built(bk, ws, row, depth + 1)
    if own_prev:
        g = [lb for lb in labs.values() if re.search(r"growth|%", lb or "", re.I)] or ["a growth rate"]
        if not any(DRIVERS.search(lb or "") for lb in labs.values()):
            return False, f"revenue is last year's grown at {g[0][:40]}: one rate, no operating drivers"
    return False, "revenue does not read operating drivers"


def _revenue_build(bk: _Book):
    hits = [h for h in bk.find(r"^(total )?(net )?revenues?\b|^(total )?sales\b|^turnover",
                               exclude=r"growth|%|margin|per |driver")
            if len(bk.formulas(h[0], h[1])) >= 2]
    if not hits:
        return _item("revenue_build", "fail", "no revenue row with a formula in every forecast year on a model tab")
    why = ""
    for hit in hits:
        ok, how = _built(bk, hit[0], hit[1])
        if ok:
            return _item("revenue_build", "pass", "revenue = " + how[:160], _where(hit))
        why = why or how
    return _item("revenue_build", "fail", why + ". Build it from operating drivers (volume x price, customers x "
                 "ARPU, capacity x utilisation x price) or from the reported segments, each driver sourced",
                 _where(hits[0]))


def _sources(bk: _Book):
    try:
        from engines.sheets.qa import missing_sources
        gaps = missing_sources(bk.path)
    except Exception:                                              # noqa: BLE001
        gaps = []
    if gaps:
        return _item("sources", "fail", f"{len(gaps)} inputs have no source: " + "; ".join(gaps[:8]))
    weak, total = 0, 0
    for ws in bk.f.worksheets:
        if not INPUTS.search(ws.title):
            continue
        src_col = None
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 400)):
            for c in row:
                if isinstance(c.value, str) and c.value.strip().lower().startswith("source"):
                    src_col = c.column
            if src_col and isinstance(row[0].value, str) and any(_num(c.value) is not None for c in row[1:src_col - 1]):
                s = ws.cell(row=row[0].row, column=src_col).value
                total += 1
                if not s or re.search(r"^\s*(assumption|illustrative|placeholder|tbd|n/?a|estimate)\s*$", str(s), re.I):
                    weak += 1
    if total and weak / total > 0.4:
        return _item("sources", "review", f"{weak} of {total} inputs rest on a bare 'assumption' or "
                     "'illustrative' source: give the document, page and date, or the reasoning, for each")
    return _item("sources", "pass", f"{total} inputs sourced" if total else "sources present")


def _schedule(bk, key, pattern, exclude=None, what=""):
    hit = bk.first(pattern, exclude=exclude, series=True)
    if not hit:
        return _item(key, "fail", f"no {what} row on a model tab")
    if not bk.series_row(hit):
        return _item(key, "fail", f"{what} is not a formula across the forecast years", _where(hit))
    return _item(key, "pass", hit[2][:80], _where(hit))


def _ufcf(bk):
    hit = bk.first(r"unlevered free cash flow|free cash flow to (the )?firm|\bufcf\b|^free cash flow\b",
                   exclude=r"pv|present|discount|%|margin|yield|per share|terminal|final", series=True)
    if not hit:
        return _item("ufcf", "fail", "no unlevered free cash flow row")
    ws, r, _ = hit
    fs = bk.formulas(ws, r)
    if len(fs) < 2:
        return _item("ufcf", "fail", "unlevered free cash flow is not a formula across the forecast years",
                     _where(hit))
    parts = {row for _, row in _refs(fs[-1][1]) if row != r}
    labs = " | ".join(_label(ws, p) for p in parts).lower()
    need = {"tax": r"tax|nopat", "capex": r"capex|capital expend", "nwc": r"working capital|nwc"}
    miss = [k for k, rx in need.items() if not re.search(rx, labs)]
    if len(parts) < 3 or miss:
        return _item("ufcf", "fail", "unlevered free cash flow does not add up from its parts on the tab "
                     f"(missing {', '.join(miss) or 'components'}): EBITDA - tax on EBIT - capex - change in NWC",
                     _where(hit))
    return _item("ufcf", "pass", "from " + labs[:150], _where(hit))


WACC_PARTS = {"risk-free rate": r"risk[- ]free", "beta": r"\bbeta\b", "equity risk premium": r"equity risk premium|\berp\b",
              "cost of equity": r"cost of equity|\bke\b", "pre-tax cost of debt": r"(pre-tax )?cost of debt|\bkd\b",
              "after-tax cost of debt": r"after[- ]tax cost of debt|cost of debt.*after tax",
              "capital structure weight": r"debt / (total )?capital|d\s*/\s*\(d\s*\+\s*e\)|debt weight|weight of debt|"
                                          r"debt to (total )?capital|equity weight|weight of equity|target debt",
              "WACC": r"^wacc\b|weighted average cost of capital|^wacc \("}


def _wacc(bk):
    miss, where = [], ""
    for part, rx in WACC_PARTS.items():
        h = bk.first(rx)
        if not h:
            miss.append(part)
        elif part == "WACC":
            where = _where(h)
    relev = bk.first(r"relevered beta|levered beta")
    if not relev and "beta" not in miss:
        miss.append("relevered beta")
    if miss:
        return _item("wacc_build", "fail", "the WACC build lacks: " + ", ".join(miss), where)
    return _item("wacc_build", "pass", "risk-free, beta (relevered), ERP, cost of equity, cost of debt pre and after "
                 "tax, weights", where)


def _beta_source(bk):
    for ws in bk.f.worksheets:
        if not INPUTS.search(ws.title):
            continue
        src_col = None
        for row in ws.iter_rows(min_row=1, max_row=min(ws.max_row, 400)):
            for c in row:
                if isinstance(c.value, str) and c.value.strip().lower().startswith("source"):
                    src_col = c.column
            lab = row[0].value
            if src_col and isinstance(lab, str) and re.search(r"\bbeta\b", lab, re.I):
                s = str(ws.cell(row=row[0].row, column=src_col).value or "") + " " + str(
                    ws.cell(row=row[0].row, column=src_col + 1).value or "")      # the source, and the reasoning beside it
                if re.search(r"peer|damodaran|bloomberg|capital iq|factset|refinitiv|regression|barra|industry|"
                             r"yahoo|median", s, re.I):
                    return _item("beta_source", "pass", s[:120], f"{ws.title}!A{row[0].row}")
                return _item("beta_source", "fail", f"beta source does not name a peer set or published data: "
                             f"'{s[:80]}'", f"{ws.title}!A{row[0].row}")
    return _item("beta_source", "fail", "no sourced beta input on an inputs tab")


def _tv(bk):
    out = []
    g = bk.first(r"terminal value.*(gordon|perpetu|growth)|gordon|perpetuity growth (method|value)",
                 exclude=r"pv|present|discount period|share|implied")
    out.append(_item("tv_gordon", "pass" if g else "fail", g[2][:80] if g else "no Gordon growth terminal value",
                     _where(g)))
    x = bk.first(r"terminal value.*(exit|multiple)|exit multiple.*terminal|ev.*exit multiple",
                 exclude=r"pv|present|discount period|share|implied|grid|\\")
    im = bk.first(r"implied (exit )?(ev ?/ ?ebitda )?multiple")
    ig = bk.first(r"implied (perpetu\w+ |terminal )?growth")
    if not x and g:                    # 0.0.33: the exit method is used only when the user asks for it; a Gordon value
        out.append(_item("tv_exit", "pass", "Gordon growth only (no exit-multiple method asked for)", _where(g)))
        out.append(_item("tv_crosscheck", "pass" if im else "fail",
                         "the Gordon value's implied EV/EBITDA multiple is shown" if im else
                         "show the EV/EBITDA multiple the Gordon value implies, as its sanity check", _where(im or g)))
        return out
    out.append(_item("tv_exit", "pass" if x else "fail", x[2][:80] if x else "no exit-multiple terminal value",
                     _where(x)))
    ps, px = _num(bk.name("dcf_per_share")), _num(bk.name("dcf_per_share_exit"))
    if not (im or ig):
        out.append(_item("tv_crosscheck", "fail", "no cross-check between the two terminal values: show the implied "
                         "exit multiple of the Gordon value and the implied growth of the exit value"))
    elif ps and px and abs(ps - px) / max(abs(ps), 1e-9) > 0.25 and not bk.first(r"gap|reconcil|difference between"):
        out.append(_item("tv_crosscheck", "review", f"Gordon {ps:,.2f} vs exit {px:,.2f} per share differ by "
                         f"{abs(ps - px) / abs(ps):.0%}: explain the gap (growth or multiple out of line) on the tab "
                         "and in the answer", _where(im or ig)))
    else:
        out.append(_item("tv_crosscheck", "pass", "implied multiple / implied growth shown", _where(im or ig)))
    return out


def _mid_year(bk):
    h = bk.first(r"mid[- ]year")
    if h:
        return _item("mid_year", "pass", h[2][:80], _where(h))
    dp = bk.first(r"discount period")
    if dp:
        ws, r, _ = dp
        vals = [bk.value(ws, r, c) for c, _ in bk.formulas(ws, r)]
        if any(v is not None and abs(v - round(v) - 0.5) < 1e-6 or (v is not None and abs(v - round(v) + 0.5) < 1e-6)
               for v in vals):
            return _item("mid_year", "pass", "discount periods at half years", _where(dp))
    if bk.first(r"year[- ]end (convention|discount)"):
        return _item("mid_year", "review", "year-end discounting: state why (cash arrives at year end) or switch to "
                     "mid-year")
    return _item("mid_year", "fail", "no mid-year convention (discount periods 0.5, 1.5, ...)", _where(dp))


def _bridge(bk):
    need = {"enterprise value": r"^enterprise value|^ev\b", "debt": r"debt|borrowings", "cash": r"cash",
            "equity value": r"^equity value|implied equity value"}
    miss = [k for k, rx in need.items() if not bk.first(rx, exclude=r"cost of|weight|rate|/ ")]
    eq = bk.first(r"^equity value|implied equity value")
    if miss:
        return _item("bridge", "fail", "the EV to equity bridge lacks: " + ", ".join(miss), _where(eq))
    return _item("bridge", "pass", "EV - debt + cash (- other claims) = equity value", _where(eq))


def _per_share(bk):
    ps = bk.first(r"(value|price) per share|per[- ]share value", exclude=r"\\|grid|sensitivity")
    sh = bk.first(r"diluted shares|shares outstanding.*diluted|fully diluted")
    if not ps:
        return _item("per_share", "fail", "no value per share")
    if not sh:
        return _item("per_share", "fail", "value per share is not on diluted shares (no diluted share count row)",
                     _where(ps))
    return _item("per_share", "pass", f"{ps[2][:50]} on {sh[2][:40]}", _where(ps))


def _grids(bk):
    g = bk.first(r"wacc.*(\\|x|by|vs).*(terminal )?growth|growth.*(\\|x|by|vs).*wacc")
    x = bk.first(r"wacc.*(\\|x|by|vs).*exit|exit.*(\\|x|by|vs).*wacc")
    out = []
    for key, hit, what in (("sens_wacc_g", g, "WACC x terminal growth"), ("sens_wacc_exit", x, "WACC x exit multiple")):
        if not hit:
            out.append(_item(key, "fail", f"no {what} sensitivity table"))
            continue
        ws, r, _ = hit
        cells = [bk.f[ws.title].cell(row=r + i, column=c).value for i in range(1, 6) for c in range(2, 7)]
        live = sum(1 for v in cells if isinstance(v, str) and v.startswith("="))
        if live < 15:
            out.append(_item(key, "fail", f"the {what} table is typed numbers or a data table that does not "
                             "recalculate here: make every cell a live formula", _where(hit)))
        else:
            out.append(_item(key, "pass", f"{what}, {live} live cells", _where(hit)))
    return out


def _live(bk):
    typed, literal = [], []
    for ws in bk.model_sheets:
        if not re.search(r"dcf|model|valuation|forecast|calc|statement|p&l|fcf", ws.title, re.I):
            continue
        for r in range(1, min(ws.max_row, 3000) + 1):
            fs = bk.formulas(ws, r)
            if len(fs) >= 2:
                for c, v in bk.typed(ws, r):
                    if c > fs[0][0]:                       # a typed number among the forecast formulas
                        typed.append(f"{ws.title}!{ws.cell(row=r, column=c).coordinate}")
            for c, f in fs:
                body = re.sub(r'"[^"]*"', "", f)
                body = re.sub(r"(?:'[^']+'|[A-Za-z_][\w.]*)!\$?[A-Z]{1,3}\$?\d+|\$?[A-Z]{1,3}\$?\d+", "", body)
                for m in LITERAL.finditer(body):
                    try:
                        x = float(m.group(1))
                    except ValueError:
                        continue
                    if x not in OK_LITERALS:
                        literal.append(f"{ws.title}!{ws.cell(row=r, column=c).coordinate} ({m.group(1)})")
                        break
    if typed or literal:
        d = []
        if typed:
            d.append(f"{len(typed)} typed numbers in forecast rows ({', '.join(typed[:5])})")
        if literal:
            d.append(f"{len(literal)} formulas with a hard-coded constant ({', '.join(literal[:5])})")
        return _item("live_formulas", "fail", "; ".join(d) + ": move each to a labelled, sourced input and link it")
    return _item("live_formulas", "pass", "every forecast and valuation cell is a live formula")


def _units(bk):
    ps = _num(bk.name("dcf_per_share")) or _num(bk.name("dcf_per_share_exit"))
    if ps is None:
        h = bk.first(r"(value|price) per share|per[- ]share value", exclude=r"\\|grid|sensitivity|market|current|target")
        ps = bk.value(h[0], h[1]) if h else None
    px = _num(bk.name("mc_price"))
    if ps and px and px > 0 and not 0.01 <= abs(ps) / px <= 100:
        return _item("units", "fail", f"value per share {ps:,.4g} against a market price of {px:,.4g}: a scale factor is "
                     "wrong (statements read in the wrong unit, or a conversion applied twice)")
    ev = bk.first(r"^(implied |base )?enterprise value", exclude=r"pv|present|/|multiple|per share")
    evv = _num(bk.value(ev[0], ev[1])) if ev else None
    rvv = _num(bk.name("revenue_base"))
    if ps is not None and ps <= 0:
        return _item("units", "fail", f"value per share is {ps:,.4g}: not positive; check the statement unit and the bridge",
                     _where(ev))
    if evv and rvv and not 0.02 <= abs(evv / rvv) <= 400:
        return _item("units", "fail", f"enterprise value {evv:,.4g} is {abs(evv / rvv):.3g}x revenue {rvv:,.4g}: the "
                     "statements are in the wrong unit, or a scale factor is applied twice", _where(ev))
    return _item("units", "pass" if evv and rvv else "review",
                 "enterprise value and revenue are on one scale" if evv and rvv else "could not compare EV with revenue")


def _sanity(bk):
    w, g = _num(bk.name("dcf_wacc")), _num(bk.name("dcf_g")) or _num(bk.name("terminal_growth"))
    rf = _num(bk.name("risk_free")) or _num(bk.name("dcf_rf"))
    tvs, imp, em = _num(bk.name("dcf_tv_share")), None, _num(bk.name("exit_multiple"))
    h = bk.first(r"implied exit multiple|implied (ev ?/ ?ebitda )?multiple")
    if h:
        imp = bk.value(h[0], h[1])
    if w is None:
        h = bk.first(r"^wacc\b|weighted average cost of capital")
        w = bk.value(h[0], h[1]) if h else None
    if g is None:
        h = bk.first(r"^terminal growth|perpetu\w+ growth rate|long[- ]term growth")
        g = bk.value(h[0], h[1]) if h else None
    issues = []
    hi = 0.16 if rf is None or rf < 0.08 else rf + 0.12        # a high-rate currency (EGP, TRY) has its own range
    if w is not None and not 0.05 <= w <= hi:
        issues.append(f"WACC {w:.1%} is outside 5-{hi:.0%}: check the build")
    if w is not None and g is not None and g >= w:
        issues.append(f"terminal growth {g:.1%} is not below WACC {w:.1%}")
    if g is not None and rf is not None and g > rf + 0.005:
        issues.append(f"terminal growth {g:.1%} is above the risk-free rate {rf:.1%}: argue it or lower it")
    if tvs is not None and tvs > 0.85:
        issues.append(f"terminal value is {tvs:.0%} of EV: extend the forecast to a steady state or say why")
    gap = False
    if imp is not None and em:
        if abs(imp - em) / em > 0.5:
            gap = True
            issues.append(f"the Gordon value implies {imp:.1f}x EBITDA against a {em:.1f}x exit multiple: the two terminal "
                          "values disagree by more than half; source the exit multiple from a named peer set "
                          "(answers exit_multiple and exit_multiple_source) or move terminal growth, and say which is right")
    if issues:
        return _item("sanity", "fail" if gap else "review", "; ".join(issues))
    if w is None:
        return _item("sanity", "review", "no WACC value could be read")
    return _item("sanity", "pass", f"WACC {w:.1%}" + (f", g {g:.1%}" if g is not None else "") +
                 (f", TV {tvs:.0%} of EV" if tvs is not None else ""))


def _scenarios(bk):
    names = set(bk.names)
    if any(n.endswith("_bull") for n in names) and any(n.endswith("_bear") for n in names):
        return _item("scenarios", "pass", "base / bull / bear behind the scenario switch")
    if bk.first(r"\bbull\b") and bk.first(r"\bbear\b"):
        return _item("scenarios", "pass", "bull and bear cases shown")
    return _item("scenarios", "fail", "no base / bull / bear cases")


def _errors(bk):
    bad = []
    for ws in bk.v.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 3000)):
            for c in row:
                if isinstance(c.value, str) and c.value.startswith(ERRORS):
                    lab = _label(ws, c.row) if ws.title in bk.f.sheetnames else ""
                    if c.value.startswith("#N/A") and re.search(r"#N/A unless|NA\(\)", lab):
                        continue
                    bad.append(f"{ws.title}!{c.coordinate} {c.value}")
    if bad:
        return _item("errors", "fail", f"{len(bad)} error cells: " + ", ".join(bad[:6]))
    return _item("errors", "pass" if bk.recalculated else "review",
                 "no error cells" + ("" if bk.recalculated else " (cached values; not recalculated here)"))


# ---- the deck against the workbook ---------------------------------------------------------------------------------
_DECK_FIGS = [
    ("per_share", r"(?:\$|US\$|[A-Z]{3}\s?)?\s?(\d[\d,]*\.?\d*)\s*(?:per share|/\s?share|a share)", ("dcf_per_share",
                                                                                               "dcf_per_share_exit")),
    ("wacc", r"(\d+(?:\.\d+)?)[ \t]?%[ \t]*WACC|WACC(?: of| at|:|=)?[ \t]*(\d+(?:\.\d+)?)[ \t]?%", ("dcf_wacc", "dcf_wacc_t")),
    ("growth", r"terminal growth(?: rate)?(?: of| at|:|=)?\s*(\d+(?:\.\d+)?)\s?%|(\d+(?:\.\d+)?)\s?% terminal growth",
     ("dcf_g", "terminal_growth")),
    ("tv_share", r"terminal value (?:is |at |makes up |accounts for )?(\d+(?:\.\d+)?)\s?% of (?:enterprise value|EV)",
     ("dcf_tv_share",)),
    ("exit_multiple", r"(\d+(?:\.\d+)?)\s?x (?:exit|EV\s?/\s?EBITDA exit)|exit multiple(?: of| at|:|=)?\s*(\d+(?:\.\d+)?)\s?x",
     ("exit_multiple", "dcf_exit_mult")),
]


def deck_text(path: str) -> list[tuple[int, str]]:
    """(slide number, text) for every text run, table cell and note of a deck."""
    from pptx import Presentation
    out = []
    prs = Presentation(path)
    for i, sl in enumerate(prs.slides, 1):
        parts = []
        for sh in sl.shapes:
            if sh.has_text_frame:
                parts.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                for row in sh.table.rows:
                    parts.append(" | ".join(c.text for c in row.cells))
        out.append((i, "\n".join(parts)))
    return out


def _grid_values(bk) -> set[float]:
    out = set()
    for ws in bk.v.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 3000)):
            for c in row:
                if _num(c.value) is not None:
                    out.add(round(float(c.value), 2))
    return out


def _deck(bk, deck):
    if not deck:
        return _item("deck_ties", "n/a", "no deck given")
    try:
        slides = deck_text(deck)
    except Exception as e:                                         # noqa: BLE001
        return _item("deck_ties", "review", f"the deck could not be read: {e}")
    allv = _grid_values(bk)
    bad, seen = [], 0
    for key, rx, names in _DECK_FIGS:
        truth = [v for v in (_num(bk.name(n)) for n in names) if v is not None]
        if not truth:
            continue
        pct = key in ("wacc", "growth", "tv_share")
        for no, text in slides:
            for m in re.finditer(rx, text, re.I):
                raw = next(gr for gr in m.groups() if gr)
                try:
                    val = float(raw.replace(",", ""))
                except ValueError:
                    continue
                seen += 1
                cand = [t * 100 for t in truth] if pct else truth
                dec = len(raw.split(".")[1]) if "." in raw else 0
                tol = 0.5 * 10 ** -dec + 1e-9
                if any(abs(val - t) <= tol for t in cand):
                    continue
                if key == "per_share" and any(abs(val - t) <= tol for t in allv):
                    continue                     # a sensitivity cell, a comps value or a football-field end
                bad.append(f"slide {no}: '{m.group(0).strip()}' vs workbook "
                           + ", ".join(f"{t:.2f}" + ("%" if pct else "") for t in cand))
    if bad:
        return _item("deck_ties", "fail", "; ".join(bad[:6]))
    return _item("deck_ties", "pass" if seen else "n/a", f"{seen} DCF figures in the deck match the workbook"
                 if seen else "the deck states no DCF figure")


def grade(path: str, deck: str | None = None, values=None) -> dict:
    """The rubric result for a workbook (and optionally the deck made from it). values: an already recalculated
    data_only workbook, when the caller has one."""
    path = str(path)
    if not is_dcf(path):
        return {"applicable": False, "items": [], "score": None, "passed": None, "blocking": 0}
    bk = _Book(path, values)
    items = [_revenue_build(bk), _sources(bk),
             _schedule(bk, "margins", r"ebitda margin|operating margin|ebit margin|gross margin", what="margin"),
             _schedule(bk, "da", r"depreciation|amortis|amortiz|\bd&a\b", exclude=r"%|/ revenue|life|rate",
                       what="D&A"),
             _schedule(bk, "capex", r"capex|capital expenditure", exclude=r"/ revenue|%|per ", what="capex"),
             _schedule(bk, "nwc", r"working capital|\bnwc\b", exclude=r"/ revenue|%|days", what="working capital"),
             _ufcf(bk), _wacc(bk), _beta_source(bk), *_tv(bk), _mid_year(bk), _bridge(bk), _per_share(bk),
             *_grids(bk), _live(bk), _sanity(bk), _scenarios(bk), _errors(bk), _deck(bk, deck), _units(bk)]
    from .dcf_substance import CHECKS as _SUBSTANCE
    for fn in _SUBSTANCE:
        try:
            items.append(fn(bk))
        except Exception as e:                    # noqa: BLE001 - a check that cannot read the file says so, never passes
            items.append(_item(fn.__name__.lstrip("_"), "review", f"could not be checked: {e}"[:160]))
    order = {i[0]: n for n, i in enumerate(ITEMS)}
    items.sort(key=lambda x: order[x["id"]])
    got = tot = 0.0
    for it in items:
        if it["status"] == "n/a":
            continue
        w = WEIGHT[it["severity"]]
        tot += w
        got += w * {"pass": 1.0, "review": 0.5, "fail": 0.0}[it["status"]]
    blocking = sum(1 for it in items if it["status"] == "fail" and it["severity"] == "blocking")
    score = round(10 * got / tot, 1) if tot else None
    if score is not None and blocking:           # an MD does not average: a blocking miss caps the score at 7.5 less 0.2 for each one
        score = round(min(score, 7.5 - 0.2 * blocking), 1)
        score = max(score, 0.0)
    # two terminal values more than half apart is the reviewer's first objection (M19): never a pass (audit M47: 9.2 and 9.7
    # passed while the cover said "Not ready to send")
    split = any(it["key"] == "sanity" and it["status"] == "fail" for it in items)
    return {"applicable": True, "items": items, "score": score, "blocking": blocking, "terminal_split": split,
            "passed": blocking == 0 and (score or 0) >= 8.5 and not split, "recalculated": bk.recalculated}


def report(res: dict) -> str:
    if not res.get("applicable"):
        return "DCF MD rubric: no DCF in this workbook."
    lines = [f"DCF MD rubric: {res['score']}/10, {res['blocking']} blocking, "
             f"{'PASS' if res['passed'] else 'NOT YET'} (docs/dcf/MD_RUBRIC.md)"]
    for it in res["items"]:
        mark = {"pass": "ok", "fail": "FAIL", "review": "REVIEW", "n/a": "n/a"}[it["status"]]
        lines.append(f"- {it['id']} {mark} [{it['severity']}] {it['key']}: {it['detail']}"
                     + (f" ({it['where']})" if it["where"] else ""))
    return "\n".join(lines)


def issues(res: dict) -> list[str]:
    """One line per failed item, for the engine's finish gate (fails) and the reviewers (fails and reviews)."""
    return [f"{it['id']} {it['key']}: {it['detail']}" + (f" ({it['where']})" if it["where"] else "")
            for it in res.get("items", []) if it["status"] == "fail"]


SCANNED_FIX = {
    "bridge_ties": "read the debt and cash lines of the latest balance sheet (borrowings, bonds, overdrafts; cash and "
                   "equivalents) and call dcf_from_scanned again with answers debt_m / cash_m equal to them, or keep your "
                   "figure and add debt_m_source / cash_m_source naming the filing note, page and date.",
    "shares_sourced": "call dcf_from_scanned again with answers shares_outstanding_m and shares_outstanding_m_source: the "
                      "filing, its date, basic shares plus the dilution (options, RSUs, converts) you added.",
    "terminal_reconcile": "one terminal method is wrong: re-source the exit multiple from named peers, or revisit terminal "
                          "growth and reinvestment, then call dcf_from_scanned again; say which method the value rests on.",
    "exit_peers": "research 4 to 6 listed peers' EV/EBITDA (web search, the peers' filings or a market data page), take "
                  "the median, and call dcf_from_scanned again with answers exit_multiple and exit_multiple_source "
                  "(\"Peer median EV/EBITDA NTM, Adobe 22.0x, Intuit 21.0x ..., Nov 2026, <where>\").",
    "rf_consistent": "use one dated 10-year yield: pass answers local_yield (the 10-year yield, with its date in the reply) once; the engine uses it everywhere.",
    "research_sourced": "give each missing assumption a named source through its *_source answer (beta_unlevered, "
                        "exit_multiple, cost_of_debt) and a filing page for the operating ones.",
    "own_gates": "the engine's own release gate blocked the model: read the BLOCK line on the Assumption research tab "
                 "and fix what it names before anything else.",
    "history_tie": "tie D&A and capex to the last actual year, or explain the step in the model; do not leave a "
                   "terminal-year capex that is a multiple of history.",
    "spread_filled": "the statements you pass must carry every core line for every historical year (revenue, operating "
                     "income, da, capex, receivables, payables, inventory): research the missing years and call again.",
    "market_driven": "research the market (size, growth, consensus, guidance) and call again with market_cagr + "
                     "market_cagr_source (blended, weights shown), revenue_method (why this build for this business: "
                     "customers x ARPU, population x penetration x ARPU, volume x price, loans x yield, stores x sales) "
                     "and market_triangulation (top-down vs bottom-up vs consensus); history only sanity-checks it.",
    "stale_data": "the valuation date is today. Research the latest annual results and the latest interim or LTM results "
                  "(company site, exchange filings, earnings releases), put them in the financials, and call again: the "
                  "forecast starts from the current year with a stub.",
    "reference_depth": "the review line names each sheet and the blocks its reference sheet carries that it lacks (for example "
                       "the DCF lacks discount factor and present value rows): add them from research, then call again.",
    "wacc_build": "rebuild the WACC: after-tax cost of debt = pre-tax x (1 - tax rate) once, a pre-tax cost of debt above the "
                  "risk-free rate (risk-free plus a credit spread, never the risk-free rate itself), and a WACC between the cost of "
                  "debt and the cost of equity",
    "football_complete": "add the missing football-field rows: peers and precedents (peer_multiples, precedents), the 52-week "
                         "range (price_range_52w: low, high, source) and broker targets (broker_targets: low, median, high, "
                         "source); research_pack supplies the broker range.",
    "primary_method": "state on the Summary which method is primary and why (answers primary_method and "
                      "primary_method_reason): for example DCF primary because the company is mid-expansion and multiples "
                      "do not capture the new capacity.",
    "structure": "add the missing tabs (see the playbook's workbook structure): a multiples tab and a precedent comps tab "
                 "applied to latest actual EBITDA, and on the summary the weights you give DCF, multiples and precedents "
                 "with the weighted intrinsic value against the market price.",
    "gap_explained": "a value more than 25% from the market price is wrong until explained: look first for the cause in "
                     "your inputs (margin below the company's own guidance, growth faded too fast for a compounder, "
                     "a terminal capex that is a plug, an unsourced exit multiple), fix it, and only then answer "
                     "reason_market in numbers.",
    "sanity": "the Gordon and exit-multiple terminal values disagree by more than half: call dcf_from_scanned again with "
              "answers exit_multiple and exit_multiple_source (a named peer set, its date and each peer's multiple), or "
              "change terminal growth, and say in the reply which value you stand behind and why.",
    "units": "Statements are read in one unit (millions, thousands, billions or units) and every value in the model uses it once: pass the financials with their unit, and check that value per share is near the market price before you tell anyone.",
    "revenue_build": ("revenue grows at one rate, which an MD sends back: find the volume the company reports (units "
                      "sold, customers, subscribers, stores, tonnes) and its price or mix trend in the filing or "
                      "investor presentation, then call dcf_from_scanned again with the same arguments and "
                      "revenue_build={\"segments\": [{\"name\": ..., \"revenue_m\": <last actual>, \"volume_growth\": 0.05, \"price_growth\": 0.03, "
                      "\"source\": \"<note, page, date>\"}, ...] (the reported segments, adding up to total revenue) or {\"volume_label\": \"Subscribers (m)\", \"volume\": <last actual>, "
                      "\"volume_growth\": 0.06, \"price_label\": \"Revenue per subscriber\", \"price_growth\": "
                      "0.03, \"source\": \"<document, page, date>\", \"rationale\": \"<why these rates>\"}"),
}


def tool_note(res: dict, fixes: dict | None = None) -> str:
    """One paragraph for a tool reply: the rubric score and what to do about each failed item."""
    if not res.get("applicable"):
        return ""
    bad = [it for it in res["items"] if it["status"] in ("fail", "review")]
    head = (f"MD rubric for the DCF: {res['score']}/10, "
            + ("passes." if res.get("passed") else
               (f"{res['blocking']} blocking item(s) to fix before it goes out." if res["blocking"] else
                "does not pass yet: the two terminal values disagree by more than half, so there is no single answer.")))
    if not bad:
        return head
    parts = []
    for it in bad[:10]:
        fx = (fixes or {}).get(it["key"])
        parts.append(f"{it['id']} {it['key']}: {it['detail']}" + (f" Fix: {fx}" if fx and fx != it["detail"] else ""))
    return head + " " + " ".join(p.rstrip(".") + "." for p in parts)


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    if not argv:
        print("usage: python -m engines.valuation.dcf_md model.xlsx [deck.pptx]")
        return 2
    res = grade(argv[0], argv[1] if len(argv) > 1 else None)
    print(report(res))
    return 0 if res.get("passed") or not res.get("applicable") else 1


if __name__ == "__main__":
    sys.exit(main())


BRIEF = ("What the MD signs off (docs/dcf/MD_RUBRIC.md): revenue built from drivers with a source for each; margin, D&A, "
         "capex and working-capital schedules by year; WACC built from CAPM with a sourced beta and cost of debt; terminal "
         "value by Gordon growth and by exit multiple, cross-checked; mid-year discounting; EV to equity bridge; "
         "bull / base / bear that differ in the drivers; every figure a live formula. Unsure of an assumption or the structure? Ask the MD with ask_md before you commit. The engine's industry data are Emerging Markets averages: answers keys the engine reads: local_yield, debt_m, cash_m, leases_m, nci_m, shares_outstanding_m (each needs <key>_source), beta_unlevered, exit_multiple, cost_of_debt, terminal_growth, capex_end, ebitda_margin_end (others are ignored). For a US or other developed-market company pass answers={\"beta_unlevered\": x, \"beta_unlevered_source\": \"peer set or table, with date\", \"exit_multiple\": y, \"exit_multiple_source\": \"named peers and their multiples, with date\"}.")


HOUSE_RULES = (
    "House rules an MD applies: (1) the unlevered beta comes from developed-market peers for a developed-market company, "
    "relevered at the target debt weight, never an emerging-market figure; (2) revenue drivers are the ones the company "
    "reports (subscriptions and net revenue retention, units and price, capacity and utilisation), each sourced; "
    "(3) growth fades to the terminal rate by the last forecast year and terminal growth stays below the risk-free rate; "
    "(4) show Gordon and exit-multiple values side by side with the implied multiple and implied growth, never their "
    "average as one answer; (5) bull, base and bear differ in the drivers, and bull is above base is above bear; "
    "(6) stock-based pay is a cash-like cost, not added back, for software and similar; (7) terminal value above about "
    "75% of enterprise value is said out loud and tested; (8) the bridge to equity shows debt, leases, cash, minorities "
    "and the share count (diluted), each sourced.")


def is_greenfield(ask: str) -> bool:
    """A new project, field, plant or asset (construction before cash flow) rather than a listed company."""
    import re
    return bool(re.search(r"(?i)\b(greenfield|project finance|new (project|plant|field|asset|mine|refinery|terminal)|"
                          r"development of (a|the) (field|plant|mine|asset)|dsra|dscr|llcr|exploration|concession|psc)\b", ask or ""))


def masterclass(ask: str = "") -> str:
    """The MD's masterclass for an analyst (masterclass_dcf.md) and the sheet-by-sheet spec for the kind of valuation asked:
    a listed company (structure_reference.md) or a greenfield project (structure_greenfield.md)."""
    try:
        from pathlib import Path
        here = Path(__file__).parent
        spec = "structure_greenfield.md" if is_greenfield(ask) else "structure_reference.md"
        book = here.parents[1] / "docs" / "dcf" / "MD_PLAYBOOK.md"      # what every review so far demanded, ranked
        pb = ("\n\n" + book.read_text(encoding="utf-8")) if book.exists() else ""
        return (here / "masterclass_dcf.md").read_text(encoding="utf-8") + pb + "\n\n" + (here / spec).read_text(encoding="utf-8")
    except OSError:
        return ""


def brief() -> str:
    """What the builder is told before it starts: the rubric in one paragraph, plus the lessons earlier reviews left."""
    try:
        from engines.review.memory import lessons_block
        les = lessons_block("excel")
    except Exception:  # noqa: BLE001
        les = ""
    return BRIEF + " " + HOUSE_RULES + (" Lessons from earlier reviews: " + " ".join(x.lstrip("- ") for x in les.splitlines()[-8:]) if les else "")


BUILDER_ITEMS = ("M23", "M35", "M36", "M40")     # rubric items first builds miss most (units, stale data, structure, depth)
PLAYBOOK_TOP = 5                                 # the MD playbook's most frequent demands


def _playbook_top(n: int = PLAYBOOK_TOP) -> list[str]:
    """The first n numbered rules of docs/dcf/MD_PLAYBOOK.md (ranked by how often reviews raised them), first sentence."""
    import re
    from pathlib import Path
    book = Path(__file__).parents[2] / "docs" / "dcf" / "MD_PLAYBOOK.md"
    try:
        text = book.read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for m in re.finditer(r"(?m)^\d+\.\s+(.+?)(?:\s+\(raised in [^)]*\))?$", text):
        first = re.split(r"(?<=[.;])\s", m.group(1).strip(), maxsplit=1)[0].rstrip(";")
        out.append(first if first.endswith(".") else first + ".")
        if len(out) >= n:
            break
    return out


def builder_brief() -> str:
    """The short brief every DCF builder gets on its first dcf_from_scanned call, whatever that call returns: the MD
    playbook's top rules, the release gate's bands (read from gate.py, so the brief and the gate never disagree) and the
    rubric items first builds miss most. The engine also checks the assumptions against the same bands before it writes
    the workbook (engines/valuation/prebuild.py)."""
    from engines.valuation import gate as GT
    rules = _playbook_top()
    items = {k: what for k, _, what, _ in ITEMS if k in BUILDER_ITEMS}
    bands = (f"the multiple the Gordon value implies within {GT.EXIT_MULTIPLE[0]:g}x to "
             f"{GT.EXIT_MULTIPLE[1]:g}x EBITDA (outside {GT.EXIT_REVIEW[0]:g}x to {GT.EXIT_REVIEW[1]:g}x, or half to one "
             f"and a half times the sector's, needs a written reason); an exit-multiple value only when the user asks "
             f"for one, then within {GT.METHODS_REVIEW:.0%} of the Gordon value; return on new capital in perpetuity "
             f"{GT.RONIC[0]:g}x to {GT.RONIC[1]:g}x the terminal WACC; terminal value {GT.TV_SHARE[0]:.0%} to "
             f"{GT.TV_SHARE[1]:.0%} of EV; terminal growth below the terminal risk-free rate and the cost of debt above "
             "the risk-free rate, one value of each rate on every tab; debt and cash in the bridge tie to the latest "
             "balance sheet")
    return ("BUILDER BRIEF (read before the first build). The MD's top demands: "
            + " ".join(f"({i}) {r}" for i, r in enumerate(rules, 1))
            + f" The release gate's bands: {bands}."
            + " Rubric points first builds miss: " + " ".join(f"{k}: {v}." for k, v in items.items()))
