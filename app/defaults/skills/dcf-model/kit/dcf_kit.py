"""DCF starter kit: one inputs file in, a complete, live DCF workbook out.

    python dcf_kit.py init  "<Company> financials.xlsx"  inputs.json   # history and default drivers from the statements
    python dcf_kit.py build inputs.json  "<Company> DCF.xlsx"           # the whole model, every forecast cell a formula

With no statements workbook, `init history.json inputs.json` takes {"company", "currency", "unit", "years": [2021, ...],
"history": {"revenue": [...], "ebitda": [...], ...}} (keys as in HIST_LINES), and `init - inputs.json` starts empty.

`init` reads the h_<line>_<year> names of a meshpool financials workbook (fetch_financials) and writes inputs.json: the
history, drivers set from it, and every market input (risk-free rate, beta, peers, price, shares...) as a placeholder
whose source starts "TO RESEARCH". Replace those with researched, sourced values, then `build`. A placeholder left in
is listed on the Cover under "Open points" and flagged on Checks, so a model is never passed off as finished.
A line of inputs.json the model has no place for ("tax" where the kit reads "income_tax") is named there too, with its
value, and never guessed at.

Tabs: Cover, Summary (football field, weighted triangulation, primary method), Inputs (value, source, rationale on every
row; scenario switch), Historicals, Revenue build (volume x price per segment), Operating model (EBITDA margin, D&A,
capex, working capital), WACC, DCF (mid-year and stub discounting, Gordon and exit terminal values cross-checked, EV to
equity bridge, value per share on diluted shares), Sensitivity (WACC x growth, WACC x exit multiple, live formulas),
Reverse DCF, Comps, Precedents, Checks (master check), Sources.

House look: white, inputs blue, formulas black, links to other tabs green, thin lines only, no fills. Only openpyxl.
No company data lives in this file. Edit the build to add what a company needs (more segments go in inputs.json).
"""
from __future__ import annotations

import datetime as dt
from copy import copy
import difflib
import json
import re
import sys
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.utils import get_column_letter as L
from openpyxl.workbook.defined_name import DefinedName

TODO = "TO RESEARCH"
BLUE, BLACK, GREEN, RED = "FF0000FF", "FF000000", "FF008000", "FFC00000"
FONT = "Arial"
THIN = Side(style="thin", color="FF000000")
F_NUM = '#,##0;(#,##0);"-"'
F_NUM1 = '#,##0.0;(#,##0.0);"-"'
F_NUM2 = '#,##0.00;(#,##0.00);"-"'
F_PCT = '0.0%;(0.0%);"-"'
F_X = '0.0"x"'
F_DATE = "d mmm yyyy"
F_YEAR = "0"

# ------------------------------------------------------------------------------------------------------------------ init
HIST_LINES = [  # key in inputs.json history, label on Historicals, h_ name keys tried in order
    ("revenue", "Revenue", ["revenue"]),
    ("cogs", "Cost of sales", ["cogs"]),
    ("gross_profit", "Gross profit", ["gross_profit"]),
    ("sga", "Selling, general and administrative", ["sga"]),
    ("ebitda", "EBITDA", ["ebitda"]),
    ("da", "Depreciation and amortisation", ["da"]),
    ("operating_income", "Operating profit", ["operating_income"]),
    ("pretax_income", "Profit before tax", ["pretax_income"]),
    ("income_tax", "Income tax", ["income_tax"]),
    ("net_income", "Net income", ["net_income"]),
    ("capex", "Capital expenditure", ["capex"]),
    ("receivables", "Trade receivables", ["receivables"]),
    ("inventory", "Inventory", ["inventory"]),
    ("payables", "Trade payables", ["payables"]),
    ("cash", "Cash", ["cash", "cash_end"]),
    ("total_debt", "Total debt", ["total_debt"]),
    ("lease_liab", "Lease liabilities", ["lease_liab"]),
    ("nci", "Non-controlling interests", ["nci"]),
    ("ppe", "Property, plant and equipment", ["ppe"]),
]


def _names(wb) -> dict:
    out = {}
    for k, dn in wb.defined_names.items():
        dest = str(dn.attr_text)
        if "!" in dest and ":" not in dest:
            sh, _, cell = dest.rpartition("!")
            out[k.lower()] = (sh.strip("'"), cell.replace("$", ""))
    return out


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def read_financials(path: str) -> dict:
    """{history: {key: [values by year]}, years: [...], company, currency, unit} from a meshpool financials workbook."""
    fw = load_workbook(path, data_only=True)
    names = _names(fw)
    years = sorted({int(m.group(2)) for n in names if (m := re.fullmatch(r"h_(\w+?)_((?:19|20)\d\d)", n))})
    hist = {}
    for key, _lab, keys in HIST_LINES:
        for k in keys:
            vals = []
            for y in years:
                loc = names.get(f"h_{k}_{y}")
                vals.append(_num(fw[loc[0]][loc[1]].value) if loc and loc[0] in fw.sheetnames else None)
            if any(v is not None for v in vals):
                hist[key] = vals
                break
    if "total_debt" not in hist:
        parts = []
        for k in ("short_debt", "long_debt"):
            vals = []
            for y in years:
                loc = names.get(f"h_{k}_{y}")
                vals.append(_num(fw[loc[0]][loc[1]].value) if loc and loc[0] in fw.sheetnames else None)
            parts.append(vals)
        if any(v is not None for p in parts for v in p):
            hist["total_debt"] = [sum(x or 0 for x in col) for col in zip(*parts)]
    warnings = _unit_outliers(hist, years)
    company, currency, unit = "", "", ""
    if "Cover" in fw.sheetnames:
        for row in fw["Cover"].iter_rows(max_row=40, max_col=4, values_only=True):
            lab = str(row[0] or "").strip().lower()
            val = next((x for x in row[1:] if x not in (None, "")), None)
            if lab in ("company", "company name") and val:
                company = str(val)
            elif lab.startswith("currency") and val:
                currency = str(val)
            elif lab.startswith("unit") and val:
                unit = str(val)
            elif not company and isinstance(row[0], str) and row[0].strip() and lab not in ("", "source"):
                pass
    if not unit or not currency:            # fetch_financials: "Historical financial statements ... (amounts in EGP
        for sh in ("Historicals", "Spread"):  # thousands)" on the first rows
            if sh not in fw.sheetnames:
                continue
            for cell in ("A1", "A2"):
                mm = re.search(r"amounts in\s+([A-Z]{3})?\s*([A-Za-z ]+?)\)", str(fw[sh][cell].value or ""))
                if mm:
                    currency = currency or (mm.group(1) or "")
                    unit = unit or mm.group(2).strip()
                    break
            if unit:
                break
    m = re.search(r"\b([A-Z]{3})\b", currency)
    return {"history": hist, "years": years, "company": company or Path(path).stem.replace(" financials", ""),
            "currency": m.group(1) if m else currency, "unit": unit, "warnings": warnings, "path": str(path)}


def _unit_outliers(hist: dict, years: list) -> list:
    """A year read in raw units while the others are in thousands (0.0.35, a live run: operating profit for two years
    was in raw EGP, a thousand times the rest). Such a value is divided by 1000 and said, never passed on silently."""
    out = []
    for key, vals in hist.items():
        for i, v in enumerate(vals):
            others = sorted(abs(x) for j, x in enumerate(vals) if j != i and x)
            if not v or len(others) < 2:
                continue
            med = others[len(others) // 2]
            if med and 300 <= abs(v) / med <= 3000:
                vals[i] = v / 1000
                lab = next((lb for k, lb, _ in HIST_LINES if k == key), key)
                out.append(f"{lab} FY{years[i]} read as {v:,.0f}, about a thousand times the other years: divided by "
                           "1000; check it against the report")
    return out


def blank_financials(company: str = "", currency: str = "", unit: str = "", years: list | None = None) -> dict:
    """No statements workbook: the model is still built, with the history as an open point to fill."""
    y = dt.date.today().year
    return {"history": {}, "years": list(years or range(y - 5, y)), "company": company or "Company",
            "currency": currency, "unit": unit,
            "warnings": [f"{TODO}: the history: the statements were not read; type each line on Historicals or "
                         "fill history in inputs.json and build again"]}


def _ratio(hist, a, b, i):
    x, y = (hist.get(a) or [None] * (i + 1))[i], (hist.get(b) or [None] * (i + 1))[i]
    return abs(x) / y if x is not None and y not in (None, 0) else None


def _avg(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else None


def _multiplier(unit: str) -> int:
    u = str(unit or "").lower()
    return 1_000_000_000 if "billion" in u or u.strip() in ("bn", "b") else 1_000_000 if "million" in u or u.strip() in ("m", "mn") \
        else 1000 if "thousand" in u or u.strip() in ("k", "000", "'000") else 1


def defaults_from(fin: dict, valuation_date: str | None = None) -> dict:
    """inputs.json from the statements: drivers from history, market inputs as TO RESEARCH placeholders."""
    h, years = fin["history"], fin["years"]
    n = len(years)
    last = n - 1
    hs = f"{fin['company']} financials workbook (fetch_financials), FY{years[0]}-FY{years[-1]}" if years else "statements"
    if "ebitda" not in h and "operating_income" in h and "da" in h:
        h["ebitda"] = [(o or 0) + abs(d or 0) if o is not None else None for o, d in zip(h["operating_income"], h["da"])]
    rev = h.get("revenue") or [None] * n

    def last_and_avg(num, den="revenue", k=3):
        rs = [_ratio(h, num, den, i) for i in range(n)]
        lv = rs[last] if rs else None
        av = _avg(rs[-k:])
        return (lv if lv is not None else av), (av if av is not None else lv)

    em1, em2 = last_and_avg("ebitda")
    da1, da2 = last_and_avg("da")
    cx1, cx2 = last_and_avg("capex")
    days = {}
    for k in ("receivables", "inventory", "payables"):
        r = _ratio(h, k, "revenue", last)
        days[k] = round(r * 365, 1) if r is not None else None
    taxes = [_ratio(h, "income_tax", "pretax_income", i) for i in range(n)]
    tax = _avg([t for t in taxes[-3:] if t is not None and 0 < t < 0.6])
    g_hist = [(rev[i] / rev[i - 1] - 1) for i in range(1, n) if rev[i] and rev[i - 1]]
    g3 = _avg(g_hist[-3:])
    cur = fin.get("currency") or "USD"
    ref = {"USD": 0.025, "EUR": 0.02, "GBP": 0.025, "EGP": 0.05}.get(cur.upper(), 0.03)
    vd = valuation_date or dt.date.today().isoformat()

    def inp(v, src, why=""):
        return {"value": v, "source": src, "rationale": why}
    if not years:
        raise ValueError("no years of history")
    hsrc = f"{hs}: FY{years[-1]} ratio, fading to the three-year average" if years else TODO
    cfg = {
        "company": fin["company"], "ticker": "", "country": "", "currency": cur,
        "unit": fin.get("unit") or "thousands", "unit_multiplier": _multiplier(fin.get("unit") or "thousands"),
        "valuation_date": vd, "fiscal_year_end": f"{years[-1]}-12-31" if years else f"{dt.date.today().year - 1}-12-31",
        "forecast_years": 5, "scenario": 1,
        "hist_years": years, "history": h, "history_source": hs, "history_warnings": list(fin.get("warnings") or []),
        "statements_workbook": fin.get("path", ""),
        "segments": [{
            "name": "Products", "volume_label": "Volume (units)",
            "volume_last": inp(None, f"{TODO}: units sold in FY{years[-1] if years else ''}, with the document and page"),
            "revenue_last": inp(rev[last] if rev else None, hs),
            "volume_growth_first": inp(round(g3 * 0.6, 4) if g3 is not None else 0.04,
                                       f"{TODO}: volume growth for the first forecast year, with its source and date",
                                       "placeholder set from history"),
            "volume_growth_last": inp(0.03, f"{TODO}: volume growth for the last forecast year"),
            "price_growth_first": inp(round(g3 * 0.4, 4) if g3 is not None else 0.03,
                                      f"{TODO}: price growth for the first forecast year, with its source and date"),
            "price_growth_last": inp(ref, f"{TODO}: price growth for the last forecast year"),
        }],
        "market_cagr": inp(None, f"{TODO}: growth of the company's market, with its sources and weights"),
        "drivers": {
            "ebitda_margin_first": inp(em1, hsrc), "ebitda_margin_last": inp(em2, hsrc),
            "da_pct_first": inp(da1, hsrc), "da_pct_last": inp(da2, hsrc),
            "capex_pct_first": inp(cx1, hsrc), "capex_pct_last": inp(cx2, hsrc),
            "receivable_days": inp(days["receivables"], f"{hs}: FY{years[-1] if years else ''} receivables / revenue x 365"),
            "inventory_days": inp(days["inventory"], f"{hs}: FY{years[-1] if years else ''} inventory / revenue x 365"),
            "payable_days": inp(days["payables"], f"{hs}: FY{years[-1] if years else ''} payables / revenue x 365"),
            "tax_rate": inp(round(tax, 4) if tax else 0.25, f"{hs}: income tax / profit before tax, three-year average"
                            if tax else f"{TODO}: statutory tax rate"),
        },
        "scenarios": {"volume_growth_adj_bull": inp(0.02, "Bull case: market share gains", "two points more volume growth a year"),
                      "volume_growth_adj_bear": inp(-0.03, "Bear case: volumes under pressure", "three points less volume growth a year"),
                      "ebitda_margin_adj_bull": inp(0.01, "Bull case: operating leverage", "one point more EBITDA margin"),
                      "ebitda_margin_adj_bear": inp(-0.02, "Bear case: input-cost squeeze", "two points less EBITDA margin")},
        "wacc": {
            "risk_free": inp(None, f"{TODO}: 10-year government bond yield in {cur}, with its date"),
            "country_risk_premium": inp(0.0, f"{TODO}: country risk premium, 0 when the yield already carries it"),
            "equity_risk_premium": inp(0.055, f"{TODO}: mature-market equity risk premium, with its source and date"),
            "beta_unlevered": inp(1.0, f"{TODO}: unlevered beta, with its source and date"),
            "target_debt_weight": inp(0.2, f"{TODO}: target debt / (debt + equity), with its basis"),
            "pre_tax_cost_of_debt": inp(None, f"{TODO}: the company's pre-tax borrowing rate"),
            "size_premium": inp(0.0, "No size premium", "large listed company"),
        },
        "terminal": {
            "growth": inp(ref, f"{TODO}: argue it from long-run inflation and real growth in {cur}",
                          f"meshpool's reference for {cur} is {ref:.1%}; below the WACC"),
            "growth_reason": f"Long-run inflation plus real growth in {cur}; below the WACC; to be argued",
            "exit_multiple": inp(None, "Peer median EV/EBITDA on the Comps tab", "the trading multiple of the named peers"),
            "sens_wacc_step": inp(0.01, "Grid step", "one point of WACC per column"),
            "sens_g_step": inp(0.005, "Grid step", "half a point of growth per row"),
            "sens_exit_step": inp(1.0, "Grid step", "one turn of EBITDA per row"),
        },
        "market": {
            "price": inp(None, f"{TODO}: closing share price and its date"),
            "diluted_shares_m": inp(None, f"{TODO}: diluted shares in millions and their date"),
            "week52_low": inp(None, f"{TODO}: 52-week low and its date"),
            "week52_high": inp(None, f"{TODO}: 52-week high and its date"),
            "broker_target_low": inp(None, f"{TODO}: lowest broker target and its date"),
            "broker_target_high": inp(None, f"{TODO}: highest broker target and its date"),
            "gap_reason": "",
        },
        "peers": [{"name": f"Peer {i}", "ticker": "", "ev_ebitda": None, "pe": None, "date": "", "source": f"{TODO}"}
                  for i in (1, 2, 3)],
        "precedents": [{"target": f"Deal {i}", "acquirer": "", "date": "", "ev_ebitda": None, "source": f"{TODO}"}
                       for i in (1, 2)],
        "weights": {"dcf": 0.6, "comps": 0.25, "precedents": 0.15},
        "primary_method": "DCF: the business has a long, forecastable cash-flow record; comps and precedents are the cross-check",
    }
    taken = dict.fromkeys(("company", "currency", "unit", "years", "history", "warnings", "path"))
    for _w, k, v, _who in _left(fin, taken):     # a line of the history file beside the history: it goes along, and the
        if k in cfg:                             # build names it unless it is a line of inputs.json that has its own value
            cfg["history_warnings"].append(f"Not used: {k} in the history file ({_shown(v)}). Type it in inputs.json, which "
                                           "has its own line for it.")
        else:
            cfg[k] = v
    return cfg


# ------------------------------------------------------------------------------------------------ inputs nobody reads
# 30 Dec 2026: a litigation provision of 61 and minority interests of 517 were in inputs.json, the model had no line for
# them, and the build ended with "No open points." engines/sheets/given.py does the same for the recipes: this file also
# runs where the app's own modules can't be imported.
ALIASES = {"tax": "income_tax", "taxes": "income_tax", "debt": "total_debt", "borrowings": "total_debt",
           "ebit": "operating_income", "sales": "revenue", "turnover": "revenue", "depreciation": "da",
           "capital_expenditures": "capex", "ebt": "pretax_income", "pbt": "pretax_income", "net_profit": "net_income",
           "minorities": "nci", "minority_interest": "nci", "minority_interests": "nci", "leases": "lease_liab",
           "accounts_receivable": "receivables", "accounts_payable": "payables", "inventories": "inventory",
           "fixed_assets": "ppe", "cost_of_debt": "pre_tax_cost_of_debt", "erp": "equity_risk_premium",
           "crp": "country_risk_premium", "shares": "diluted_shares_m", "share_price": "price",
           "nwc": ("receivables", "inventory", "payables"), "working_capital": ("receivables", "inventory", "payables")}
_NOTE = {"note", "notes", "comment", "comments", "source", "sources", "rationale", "reason", "why", "remark", "remarks",
         "description", "url", "link", "quote", "explanation"}          # the last word of a name that explains a figure
_BESIDE = {"date", "as_of", "page", "pages", "file", "cell", "unit", "units", "label", "name", "currency", "country",
           "sector", "industry", "exchange", "basis", "confidence", "status", "retrieved", "accessed", "document",
           "period", "id", "type", "method", "ticker"}                  # beside one figure, or in a row of a list
_ABOUT = {"ticker", "country", "exchange", "sector", "industry", "isin", "author", "analyst", "prepared_by", "client",
          "website", "language", "version"}                             # text about the company, at the top


def _norm(name) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


def _tree(cfg):
    """The names a filled inputs file has, read off the one init writes: a figure with its source, a group or a list."""
    if isinstance(cfg, dict):
        return {k: _tree(v) for k, v in cfg.items()}
    return [_tree(cfg[0])] if isinstance(cfg, list) and cfg and isinstance(cfg[0], dict) else None


def _is_note(name, v, tree, where, row) -> bool:
    n = _norm(name)
    if str(name).startswith("_") or n.rpartition("_")[2] in _NOTE:
        return True
    if "value" in tree or row:
        return n in _BESIDE
    return isinstance(v, str) and n in (_ABOUT if not where else {"date", "as_of"})


def _left(given, tree, where=(), who="", row=False):
    """(where, name, value, whose) of every line of `given` that `tree` has no place for."""
    if isinstance(tree, list):
        for i, r in enumerate(given if isinstance(given, list) else [], 1):
            if isinstance(r, dict):
                whose = next((str(r[k]) for k in ("name", "label", "target") if r.get(k)), f"no. {i}")
                yield from _left(r, tree[0], where, whose, True)
    elif isinstance(given, dict) and isinstance(tree, dict):
        for k, v in given.items():
            if k in tree:
                yield from _left(v, tree[k], (*where, k), who)
            elif not (_empty(v) or _is_note(k, v, tree, where, row)):
                yield where, str(k), v, who


def _empty(v) -> bool:
    if isinstance(v, dict):
        return _empty(v["value"]) if "value" in v else all(_empty(x) for x in v.values())
    return all(_empty(x) for x in v) if isinstance(v, (list, tuple)) else v is None or v is False or v == ""


def _shown(v) -> str:
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, (int, float)):
        return f"{v:,.15g}"
    if isinstance(v, dict):
        return _shown(v["value"]) if "value" in v else ", ".join(f"{k} {_shown(x)}" for k, x in v.items()
                                                                 if not _empty(x))[:200]
    if isinstance(v, (list, tuple)):
        return ", ".join(_shown(x) for x in v[:12]) + (f" and {len(v) - 12} more" if len(v) > 12 else "")
    return "none" if v is None else str(v)[:80]


def _places(tree, where=()):
    tree = tree[0] if isinstance(tree, list) else tree
    if isinstance(tree, dict) and "value" not in tree:
        for k, t in tree.items():
            yield where, k
            yield from _places(t, (*where, k))


def _meant(name, where, tree, labels, aliases) -> str:
    """The line that was probably meant: the same place first, then the others. "" when none is near."""
    n, every = _norm(name), list(_places(tree))
    if not n:                                                   # a name in another script: nothing to compare
        return ""
    also = aliases.get(n) or next((k for a, k in aliases.items() if "_" in a and n.startswith(a + "_")), ())
    also = (also,) if isinstance(also, str) else also
    at = tree
    for k in where:
        at = at[0] if isinstance(at, list) else at
        at = at[k]
    if isinstance(at, dict) and "value" in at:                  # beside one figure: "amount" for its value, nothing else
        return "value" if n in ("amount", "val", "figure", "number") else ""
    tests = ((lambda k: n in (_norm(k), _norm(labels.get(k, ""))), 2, 2), (lambda k: k in also, 3, 3),
             (lambda k: set(n.split("_")) <= set(k.split("_")), 2, 1))
    for test, most_here, most_there in tests:
        for here, most in ((True, most_here), (False, most_there)):
            hits = [(w, k) for w, k in every if (w == where) is here and test(k)]
            if 0 < len(hits) <= most:
                said = [k + (f" in {w[-1]}" if w and not here else "") for w, k in hits]
                return ", ".join(said[:-1]) + (" or " if len(said) > 1 else "") + said[-1]
    return next(iter(difflib.get_close_matches(n, [k for w, k in every if w == where], 1, 0.85)), "")


def not_used(given, tree, labels, aliases) -> list:
    """One sentence for every line of `given` that `tree` has no place for: its name, where it stood, its value (one line
    for the same name in every row of a list) and the name that was probably meant, which is never applied."""
    lines, out = {}, []
    for where, name, v, who in _left(given, tree):
        lines.setdefault((where, name), []).append(_shown(v) + (f" for {who}" if who else ""))
    for (where, name), vals in lines.items():
        near = _meant(name, where, tree, labels, aliases)
        name = name if re.fullmatch(r"[\w.-]+", name) else f'"{name}"'
        out.append(f"Not used: {name}{' in ' + ', '.join(where) if where else ''} ({'; '.join(vals)}). The model has no "
                   "line of that name." + (f" Did you mean {near}?" if near else ""))
    return out


def unused_inputs(cfg: dict) -> list:
    """One sentence for every line of inputs.json that the model takes up nowhere, with its value and the name that was
    probably meant. Nothing is applied: a wrong guess would change the value per share in silence."""
    tree = _tree(defaults_from(blank_financials(years=[2000])))
    tree["history"] = {k: None for k, _, _ in HIST_LINES}
    labels = {k: lab for k, lab, _ in HIST_LINES}
    out = not_used(cfg, tree, labels, ALIASES)
    n = len(cfg.get("hist_years") or [])
    for k, vals in (cfg.get("history") or {}).items():
        if k in labels and isinstance(vals, list) and not _empty(vals) and len(vals) != n:
            out.append(f"{labels[k]} in history has {len(vals)} values for {n} years: "
                       + (f"{_shown(vals[n:])} is not used, and the others may stand in the wrong year" if len(vals) > n
                          else "the last years show as zero") + ". Give one value for each year.")
    for group, who, keys in (("peers", "name", ("ev_ebitda", "pe")), ("precedents", "target", ("ev_ebitda",))):
        for r in cfg.get(group) or []:
            for k in keys if isinstance(r, dict) else ():
                if _num(r.get(k)) is None and not _empty(r.get(k)):
                    out.append(f"Not used: {k} of {r.get(who) or 'a row'} in {group} ({_shown(r[k])}). Type it as a plain "
                               "number.")
    return out


# ------------------------------------------------------------------------------------------------------------ hard checks
WACC_LOW, WACC_HIGH = 0.08, 0.25          # outside: a judgement to explain, never a block
PRICE_LOW, PRICE_HIGH = 0.2, 5.0          # value per share against the market price: outside, a judgement to explain


class _NoEstimate(Exception):
    pass


def _v(item):
    """An input's number as the workbook takes it (blank is zero); a formula or text cannot be estimated here."""
    v = item.get("value") if isinstance(item, dict) else item
    if v is None:
        return 0.0
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise _NoEstimate(str(v)[:40])
    return float(v)


def _edate(d: dt.date, months: int) -> dt.date:
    y, m = divmod(d.month - 1 + months, 12)
    y, m = d.year + y, m + 1
    nxt = dt.date(y + (m == 12), m % 12 + 1, 1)
    return dt.date(y, m, min(d.day, (nxt - dt.timedelta(days=1)).day))


def estimate(cfg: dict) -> dict | None:
    """The model's WACC, Gordon terminal value and value per share worked out in Python from inputs.json, with the same
    arithmetic as the workbook's formulas (so the build can say what is wrong before anyone opens the file). None when
    an input is a formula or text."""
    try:
        n = int(cfg.get("forecast_years") or 5)
        hy = list(cfg["hist_years"])
        h = cfg.get("history") or {}
        last = lambda k: float((h.get(k) or [None] * len(hy))[len(hy) - 1] or 0)  # noqa: E731
        sc = int(cfg.get("scenario", 1) or 1)
        S = cfg.get("scenarios") or {}
        vadj = (0.0, _v(S.get("volume_growth_adj_bull")), _v(S.get("volume_growth_adj_bear")))[sc - 1]
        madj = (0.0, _v(S.get("ebitda_margin_adj_bull")), _v(S.get("ebitda_margin_adj_bear")))[sc - 1]
        fw = [1.0 if n <= 1 else t / (n - 1) for t in range(n)]
        rev = [0.0] * n
        for s in cfg["segments"]:
            vol, rv = _v(s["volume_last"]), _v(s["revenue_last"])
            price = rv / vol if vol else 0.0
            vg1, vg2 = _v(s["volume_growth_first"]), _v(s["volume_growth_last"])
            pg1, pg2 = _v(s["price_growth_first"]), _v(s["price_growth_last"])
            for t in range(n):
                vol *= 1 + vg1 + (vg2 - vg1) * fw[t] + vadj
                price *= 1 + pg1 + (pg2 - pg1) * fw[t]
                rev[t] += vol * price
        d = {k: _v(x) for k, x in (cfg.get("drivers") or {}).items()}
        fade = lambda a, b, t: d[a] + (d[b] - d[a]) * fw[t]  # noqa: E731
        nwc0 = last("receivables") + last("inventory") - last("payables")
        ufcf, ebitda = [], []
        for t in range(n):
            e = rev[t] * (fade("ebitda_margin_first", "ebitda_margin_last", t) + madj)
            ebit = e - rev[t] * fade("da_pct_first", "da_pct_last", t)
            nwc = rev[t] * (d["receivable_days"] + d["inventory_days"] - d["payable_days"]) / 365
            ufcf.append(e - max(0.0, ebit * d["tax_rate"]) - rev[t] * fade("capex_pct_first", "capex_pct_last", t)
                        - (nwc - nwc0))
            ebitda.append(e)
            nwc0 = nwc
        w = cfg["wacc"]
        rf, tax = _v(w["risk_free"]), d["tax_rate"]
        kd = w["pre_tax_cost_of_debt"]
        kd = rf + 0.02 if (kd.get("value") if isinstance(kd, dict) else kd) is None and \
            _num((w["risk_free"] or {}).get("value")) is not None else _v(kd)
        dw = _v(w["target_debt_weight"])
        ew = 1 - dw
        beta = _v(w["beta_unlevered"]) * (1 + (1 - tax) * (dw / ew if ew else 0))
        ke = rf + beta * _v(w["equity_risk_premium"]) + _v(w["country_risk_premium"]) + _v(w["size_premium"])
        wacc = ew * ke + dw * kd * (1 - tax)
        g = _v(cfg["terminal"]["growth"])
        vd = dt.date.fromisoformat(str(cfg["valuation_date"])[:10])
        fye = dt.date.fromisoformat(str(cfg["fiscal_year_end"])[:10])
        frac = [max(0.0, min(1.0, (_edate(fye, 12 * (t + 1)) - vd).days / 365)) for t in range(n)]
        per = []
        for t in range(n):
            per.append(frac[0] / 2 if t == 0 else per[-1] + (frac[t - 1] + frac[t]) / 2)
        tv = ufcf[-1] * (1 + g) / (wacc - g) if wacc != g else float("-inf")
        pv = sum(u * f / (1 + wacc) ** p for u, f, p in zip(ufcf, frac, per)) if wacc > -1 else 0.0
        ev = pv + (tv / (1 + wacc) ** (per[-1] + frac[-1] / 2) if wacc > -1 and tv != float("-inf") else 0.0)
        eq = ev - last("total_debt") - last("lease_liab") - last("nci") + last("cash")
        m = cfg.get("market") or {}
        sh = _v(m.get("diluted_shares_m"))
        ps = eq * float(cfg.get("unit_multiplier", 1000) or 1) / (sh * 1e6) if sh else None
        return {"wacc": wacc, "g": g, "tv": tv, "ev": ev, "per_share": ps, "price": _v(m.get("price"))}
    except (_NoEstimate, KeyError, TypeError, ValueError, IndexError, ZeroDivisionError, OverflowError):
        return None


def hard_checks(cfg: dict) -> tuple[list, list]:
    """(errors, warnings) the build prints and writes into the workbook. Error: a negative terminal value. Warnings
    (judgements to explain, never a block): a WACC outside 8% to 25%; a value per share more than 5x or under 0.2x the
    market price; none on an input still marked TO RESEARCH. Terminal growth is the modeller's judgement and is never
    capped here."""
    e = estimate(cfg)
    if e is None:
        return [], []
    errors, warnings = [], []
    if e["wacc"] <= e["g"] or e["tv"] < 0:
        errors.append(f"Terminal value is negative ({e['tv']:,.0f}): the last forecast year's free cash flow is "
                      f"negative or terminal growth ({e['g']:.1%}) is not below the WACC ({e['wacc']:.1%}); fix the "
                      "forecast or the inputs, never the formula" if e["tv"] != float("-inf") else
                      f"Terminal value cannot be computed: terminal growth ({e['g']:.1%}) is not below the WACC "
                      f"({e['wacc']:.1%})")
    todo = lambda *items: any(isinstance(i, dict) and str(i.get("source", "")).upper().startswith(TODO)  # noqa: E731
                              for i in items)
    w, m = cfg.get("wacc") or {}, cfg.get("market") or {}
    # a warning on a placeholder says nothing: the open point for that input is already on the Cover
    if not WACC_LOW <= e["wacc"] <= WACC_HIGH and not todo(*w.values()):
        warnings.append(f"WACC {e['wacc']:.1%} is outside {WACC_LOW:.0%} to {WACC_HIGH:.0%}: a judgement to explain on "
                        "the Cover and in the reply (the risk-free rate, beta and premia behind it), not an error")
    ps, px = e["per_share"], e["price"]
    if ps is not None and px and px > 0 and not PRICE_LOW <= ps / px <= PRICE_HIGH and \
            not todo(m.get("price"), m.get("diluted_shares_m")):
        warnings.append(f"Value per share {ps:,.2f} is {ps / px:.2f}x the market price {px:,.2f} (outside "
                        f"{PRICE_LOW:g}x to {PRICE_HIGH:g}x): check the units, the share count and the bridge, then "
                        "explain the gap in the reply")
    return errors, warnings


def missing_refs(wb, tabs=("Cover",)) -> list:
    """Every sheet a formula on `tabs` names that the workbook does not have, and every defined name it uses that is
    missing or points at a missing sheet, as "Cover!B7: =..." lines. Excel shows these as #NAME? or #REF!."""
    sheets = set(wb.sheetnames)
    names = {}
    for k, dn in wb.defined_names.items():
        names[k.lower()] = str(dn.attr_text).rpartition("!")[0].strip("'") if "!" in str(dn.attr_text) else ""
    out = []
    for ws in [wb[t] for t in tabs if t in sheets]:
        for row in ws.iter_rows():
            for c in row:
                f = c.value
                if not (isinstance(f, str) and f.startswith("=")):
                    continue
                body = re.sub(r'"[^"]*"', '""', f)
                bad = [q or u for q, u in re.findall(r"'((?:[^']|'')+)'!|([A-Za-z_][\w.]*)!", body)
                       if (q or u).replace("''", "'") not in sheets]
                rest = re.sub(r"'(?:[^']|'')+'!|[A-Za-z_][\w.]*!", "", body)
                for tok in re.findall(r"(?<![\w.$])([A-Za-z_][\w.]*)(?![\w.(!$])", rest):
                    if re.fullmatch(r"\$?[A-Za-z]{1,3}\$?\d+", tok) or tok.upper() in ("TRUE", "FALSE"):
                        continue
                    if tok.lower() not in names:
                        bad.append(f"name {tok}")
                    elif names[tok.lower()] not in sheets:
                        bad.append(f"name {tok} on sheet {names[tok.lower()]!r}")
                if bad:
                    out.append(f"{ws.title}!{c.coordinate}: {f[:60]} (missing: {', '.join(dict.fromkeys(bad))})")
    return out


# ------------------------------------------------------------------------------------------------------------------ build
class Tab:
    def __init__(self, wb, title, widths=(46, 12)):
        self.ws = wb.create_sheet(title)
        self.ws.sheet_view.showGridLines = False
        self.title = title
        self.r = 1
        for i, w in enumerate(widths, 1):
            self.ws.column_dimensions[L(i)].width = w

    def ref(self, col, row, absolute=True, sheet=True):
        a = f"${L(col)}${row}" if absolute else f"{L(col)}{row}"
        return f"'{self.title}'!{a}" if sheet else a

    def put(self, row, col, v, fmt=None, color=BLACK, bold=False, italic=False, size=10, wrap=False, border=None,
            align=None):
        c = self.ws.cell(row=row, column=col, value=v)
        c.font = Font(name=FONT, size=size, bold=bold, italic=italic, color=color)
        if fmt:
            c.number_format = fmt
        if wrap or align:
            c.alignment = Alignment(wrap_text=wrap, vertical="top", horizontal=align)
        if border == "bottom":
            c.border = Border(bottom=THIN)
        elif border == "top":
            c.border = Border(top=THIN)
        return c

    def title_block(self, text, sub=""):
        self.put(1, 1, text, bold=True, size=14)
        if sub:
            self.put(2, 1, sub, size=9)
        self.r = 4


class Model:
    def __init__(self, cfg: dict):
        self.c = cfg
        self.wb = Workbook()
        self.wb.remove(self.wb.active)
        self.names = {}
        self.open_points = [str(w) for w in cfg.get("history_warnings") or []]
        self.errors, self.warnings = hard_checks(cfg)
        self.open_points += [f"Error: {e}" for e in self.errors]
        self.unused = unused_inputs(cfg)
        self.open_points += self.unused
        self.n = int(cfg.get("forecast_years") or 5)
        self.hy = list(cfg["hist_years"])
        self.fy = [self.hy[-1] + i for i in range(1, self.n + 1)]
        self.cur = cfg.get("currency") or ""
        self.unit = cfg.get("unit") or ""
        self.u = f"{self.cur} {self.unit}".strip()

    def name(self, nm, tab: Tab, col, row):
        self.wb.defined_names[nm] = DefinedName(nm, attr_text=f"'{tab.title}'!${L(col)}${row}")
        self.names[nm] = f"'{tab.title}'!${L(col)}${row}"
        return nm

    # ---------------------------------------------------------------------------------------------------- Inputs
    def inputs(self):
        t = self.tI = Tab(self.wb, "Inputs", (52, 14, 14, 60, 60))
        t.title_block("Inputs", f"Blue cells are inputs. Every input carries a source and a rationale. {self.u} unless "
                                "a row says otherwise.")
        hdr = 4
        for i, h in enumerate(("Input", "Unit", "Value", "Source", "Rationale"), 1):
            t.put(hdr, i, h, bold=True, border="bottom")
        t.r = hdr + 1
        self.rows = {}

        def row(key, label, unit, item, fmt=F_NUM2, name=None, text=False):
            v, src, why = (item.get("value"), item.get("source", ""), item.get("rationale", "")) if isinstance(item, dict) \
                else (item, "", "")
            r = t.r
            t.put(r, 1, label)
            t.put(r, 2, unit, size=9)
            if isinstance(v, str) and v.startswith("="):
                t.put(r, 3, v, fmt=fmt, color=GREEN if "!" in v else BLACK)
            else:
                if v is None and not text:
                    v = 0
                    if not str(src).upper().startswith(TODO):
                        src = f"{TODO}: no value given"
                t.put(r, 3, v, fmt=fmt, color=BLUE)
            t.put(r, 4, src or "", size=9)
            t.put(r, 5, why or "", size=9)
            if str(src).upper().startswith(TODO):
                self.open_points.append(f"{label}: {str(src)[len(TODO):].lstrip(': ') or 'to research'}")
            self.rows[key] = r
            if name:
                self.name(name, t, 3, r)
            t.r += 1
            return f"'Inputs'!$C${r}"

        def sect(txt):
            t.r += 1
            t.put(t.r, 1, txt, bold=True)
            t.r += 1
        c = self.c
        sect("General")
        vd = dt.date.fromisoformat(str(c["valuation_date"])[:10])
        fye = dt.date.fromisoformat(str(c["fiscal_year_end"])[:10])
        self.r_vd = row("valuation_date", "Valuation date", "date", {"value": vd, "source": "Today: the date of this "
                        "valuation", "rationale": "Every tab links to this one cell"}, fmt=F_DATE, name="valuation_date")
        row("fye", "Last fiscal year end", "date", {"value": fye, "source": c.get("history_source", ""),
            "rationale": "Forecast years end on this date each year"}, fmt=F_DATE, name="last_fye")
        row("currency", "Currency", "code", {"value": self.cur, "source": "Reporting currency of the statements",
            "rationale": "The model's one currency"}, fmt="@", name="dcf_currency", text=True)
        row("unit_mult", "Statement unit multiplier", "x", {"value": c.get("unit_multiplier", 1000),
            "source": f"The statements are in {self.u}", "rationale": "Turns statement amounts into currency units for "
            "the value per share"}, fmt=F_NUM, name="unit_mult")
        row("n_fc", "Forecast years", "years", {"value": self.n, "source": "Model design", "rationale": "Long enough for "
            "growth and margins to reach a steady state"}, fmt=F_NUM, name="n_fc")
        row("scenario", "Scenario switch (1 base, 2 bull, 3 bear)", "1-3", {"value": int(c.get("scenario", 1)),
            "source": "Model design", "rationale": "One switch moves volume growth and EBITDA margin"}, fmt="0",
            name="scenario")

        sect("Revenue build (volume x price for each segment)")
        row("method", "Revenue method: volume x (1 + volume growth) x price x (1 + price growth)", "", {"value": None,
            "source": "Model design", "rationale": "Revenue from the drivers the company reports, not one growth rate"},
            text=True)
        self.seg_rows = []
        for s in c["segments"]:
            nm = s["name"]
            d = {"volume_last": row(None, f"{nm} volume, last actual year", s.get("volume_label", "units"), s["volume_last"]),
                 "revenue_last": row(None, f"{nm} revenue, last actual year", self.u, s["revenue_last"], fmt=F_NUM),
                 "vg1": row(None, f"{nm} volume: growth, first forecast year", "%", s["volume_growth_first"], fmt=F_PCT),
                 "vg2": row(None, f"{nm} volume: growth, last forecast year", "%", s["volume_growth_last"], fmt=F_PCT),
                 "pg1": row(None, f"{nm} price: growth, first forecast year", "%", s["price_growth_first"], fmt=F_PCT),
                 "pg2": row(None, f"{nm} price: growth, last forecast year", "%", s["price_growth_last"], fmt=F_PCT),
                 "name": nm, "volume_label": s.get("volume_label", "units")}
            self.seg_rows.append(d)
        mc = c.get("market_cagr") or {}
        row("market_cagr", "Market growth (CAGR)", "%", mc, fmt=F_PCT)
        row("market_tri", "Market triangulation", "", {"value": None, "source": mc.get("source", ""),
            "rationale": "Volume and price growth start from the market view above; history is the sanity check"}, text=True)

        sect("Operating drivers (fade from the first to the last forecast year)")
        dr = c["drivers"]
        self.d = {k: row(k, lab, u, dr[k], fmt=f) for k, lab, u, f in (
            ("ebitda_margin_first", "EBITDA margin, first forecast year", "%", F_PCT),
            ("ebitda_margin_last", "EBITDA margin, last forecast year", "%", F_PCT),
            ("da_pct_first", "Depreciation and amortisation / revenue", "%", F_PCT),
            ("da_pct_last", "Depreciation and amortisation / revenue, last forecast year", "%", F_PCT),
            ("capex_pct_first", "Capital expenditure / revenue, first forecast year", "%", F_PCT),
            ("capex_pct_last", "Capital expenditure / revenue, last forecast year", "%", F_PCT),
            ("receivable_days", "Receivables, days of revenue", "days", F_NUM1),
            ("inventory_days", "Inventory, days of revenue", "days", F_NUM1),
            ("payable_days", "Payables, days of revenue", "days", F_NUM1),
            ("tax_rate", "Tax rate", "%", F_PCT))}

        sect("Scenarios (added to the base case)")
        sc = c["scenarios"]
        self.s = {k: row(k, lab, u, sc[k], fmt=F_PCT, name=k) for k, lab, u in (
            ("volume_growth_adj_bull", "Volume growth adjustment, bull", "pts"),
            ("volume_growth_adj_bear", "Volume growth adjustment, bear", "pts"),
            ("ebitda_margin_adj_bull", "EBITDA margin adjustment, bull", "pts"),
            ("ebitda_margin_adj_bear", "EBITDA margin adjustment, bear", "pts"))}

        sect("Discount rate")
        w = c["wacc"]
        self.w = {}
        self.w["rf"] = row("rf", "Risk-free rate", "%", w["risk_free"], fmt=F_PCT, name="dcf_rf")
        self.w["crp"] = row("crp", "Country risk premium", "%", w["country_risk_premium"], fmt=F_PCT)
        self.w["erp"] = row("erp", "Equity risk premium", "%", w["equity_risk_premium"], fmt=F_PCT)
        self.w["bu"] = row("bu", "Beta (unlevered)", "x", w["beta_unlevered"], fmt=F_NUM2)
        self.w["dw"] = row("dw", "Target debt / (debt + equity)", "%", w["target_debt_weight"], fmt=F_PCT)
        kd = dict(w["pre_tax_cost_of_debt"])
        if kd.get("value") is None and _num((w["risk_free"] or {}).get("value")) is not None:
            kd["value"] = round(float(w["risk_free"]["value"]) + 0.02, 4)
            kd["source"] = f"{TODO}: risk-free plus a 2-point placeholder spread"
        self.w["kd"] = row("kd", "Cost of debt input (pre-tax)", "%", kd, fmt=F_PCT)
        self.w["sp"] = row("sp", "Size premium", "%", w["size_premium"], fmt=F_PCT)

        sect("Terminal value")
        te = c["terminal"]
        self.t_g = row("g", "Terminal growth", "%", te["growth"], fmt=F_PCT, name="dcf_g")
        ex = dict(te["exit_multiple"])
        if ex.get("value") is None:
            ex["value"] = "=Comps!$D$%d" % self._comps_median_row()
        self.t_x = row("exit", "Exit EV/EBITDA multiple", "x", ex, fmt=F_X, name="exit_multiple")
        self.t_ws = row("ws", "WACC grid step", "pts", te["sens_wacc_step"], fmt=F_PCT, name="sens_wacc_step")
        self.t_gs = row("gs", "Growth grid step", "pts", te["sens_g_step"], fmt=F_PCT, name="sens_g_step")
        self.t_xs = row("xs", "Exit multiple grid step", "x", te["sens_exit_step"], fmt=F_X, name="sens_exit_step")
        row("qlo", "Low end of the multiples range", "quartile", {"value": 1, "source": "Convention", "rationale":
            "First quartile of the peers; 0 would use the lowest"}, fmt='"Q"0', name="range_q_low")
        row("qhi", "High end of the multiples range", "quartile", {"value": 3, "source": "Convention", "rationale":
            "Third quartile of the peers; 4 would use the highest"}, fmt='"Q"0', name="range_q_high")

        sect("Market and claims")
        m = c["market"]
        self.m = {}
        self.m["price"] = row("price", "Share price", self.cur, m["price"], fmt=F_NUM2, name="mc_price")
        self.m["shares"] = row("shares", "Diluted shares (millions)", "m", m["diluted_shares_m"], fmt=F_NUM2,
                               name="diluted_shares")
        li = len(self.hy) + 1
        self.m["debt"] = row("debt", f"Debt ({self.u})", self.u, {"value": f"=Historicals!${L(li)}${self.hrow['total_debt']}",
                             "source": f"Historicals, FY{self.hy[-1]} balance sheet", "rationale": "Borrowings at the last "
                             "balance sheet date"}, fmt=F_NUM)
        self.m["leases"] = row("leases", f"Lease liabilities ({self.u})", self.u,
                               {"value": f"=Historicals!${L(li)}${self.hrow['lease_liab']}",
                                "source": f"Historicals, FY{self.hy[-1]} balance sheet", "rationale": "A debt-like claim"},
                               fmt=F_NUM)
        self.m["nci"] = row("nci", f"Non-controlling interests ({self.u})", self.u,
                            {"value": f"=Historicals!${L(li)}${self.hrow['nci']}",
                             "source": f"Historicals, FY{self.hy[-1]} balance sheet", "rationale": "Minorities' share of "
                             "the enterprise value, at book value"}, fmt=F_NUM)
        self.m["cash"] = row("cash", f"Cash ({self.u})", self.u, {"value": f"=Historicals!${L(li)}${self.hrow['cash']}",
                             "source": f"Historicals, FY{self.hy[-1]} balance sheet", "rationale": "Cash and equivalents"},
                             fmt=F_NUM)
        for k, lab in (("week52_low", "52-week low"), ("week52_high", "52-week high"),
                       ("broker_target_low", "Broker target, low"), ("broker_target_high", "Broker target, high")):
            self.m[k] = row(k, lab, self.cur, m[k], fmt=F_NUM2)
        wt = c["weights"]
        sect("Triangulation weights")
        self.wt = {k: row(k, f"Weight: {lab}", "%", {"value": wt[k], "source": "Judgement", "rationale": why},
                          fmt=F_PCT) for k, lab, why in (
            ("dcf", "DCF", "the primary method"), ("comps", "Trading multiples", "the market's view of peers today"),
            ("precedents", "Precedent transactions", "control prices paid in the sector"))}

    def _comps_median_row(self):
        return 6 + max(2, len(self.c.get("peers") or []))

    # ---------------------------------------------------------------------------------------------------- Historicals
    def historicals(self):
        t = self.tH = Tab(self.wb, "Historicals", (40,) + (13,) * len(self.hy) + (50,))
        t.title_block("Historicals", f"{self.u}. As filed.")
        hdr = 3
        t.put(hdr, 1, "Line item", bold=True, border="bottom")
        for i, y in enumerate(self.hy):
            t.put(hdr, 2 + i, f"FY{y}A", bold=True, border="bottom", align="right")
        sc = 2 + len(self.hy)
        t.put(hdr, sc, "Source", bold=True, border="bottom")
        self.hrow = {}
        r = hdr + 2
        h = self.c["history"]
        for key, lab, _k in HIST_LINES:
            vals = h.get(key)
            t.put(r, 1, lab)
            for i in range(len(self.hy)):
                v = vals[i] if vals and i < len(vals) else None
                t.put(r, 2 + i, v if v is not None else 0, fmt=F_NUM, color=BLUE)
            t.put(r, sc, self.c.get("history_source", "") if vals else "Not reported: shown as zero", size=9)
            self.hrow[key] = r
            r += 1
        r += 1
        t.put(r, 1, "Net working capital")
        for i in range(len(self.hy)):
            col = L(2 + i)
            t.put(r, 2 + i, f"={col}{self.hrow['receivables']}+{col}{self.hrow['inventory']}-{col}{self.hrow['payables']}",
                  fmt=F_NUM)
        self.hrow["nwc"] = r
        r += 1
        t.put(r, 1, "Revenue growth")
        for i in range(1, len(self.hy)):
            a, b = L(2 + i), L(1 + i)
            t.put(r, 2 + i, f"=IF({b}{self.hrow['revenue']}=0,0,{a}{self.hrow['revenue']}/{b}{self.hrow['revenue']}-1)",
                  fmt=F_PCT)
        r += 1
        t.put(r, 1, "EBITDA margin")
        for i in range(len(self.hy)):
            a = L(2 + i)
            t.put(r, 2 + i, f"=IF({a}{self.hrow['revenue']}=0,0,{a}{self.hrow['ebitda']}/{a}{self.hrow['revenue']})",
                  fmt=F_PCT)
        self.name("revenue_base", t, 1 + len(self.hy), self.hrow["revenue"])

    # ---------------------------------------------------------------------------------------------------- model tabs
    def _years_header(self, t, row, first_label="", hist_col=True):
        t.put(row, 1, first_label, bold=True, border="bottom")
        t.put(row, 2, "", border="bottom")
        t.put(row, 3, f"{self.hy[-1]}A", bold=True, border="bottom", align="right")
        for i, y in enumerate(self.fy):
            t.put(row, 4 + i, f"{y}E", bold=True, border="bottom", align="right")
        for c in range(3, 4 + self.n):
            t.ws.column_dimensions[L(c)].width = 12

    def _fc(self):
        return range(4, 4 + self.n)

    def _hist_last(self, key):
        return f"=Historicals!${L(1 + len(self.hy))}${self.hrow[key]}"

    def revenue_build(self):
        t = self.tR = Tab(self.wb, "Revenue build", (46, 12))
        t.title_block("Revenue build", f"{self.u}. Volume x price for each segment; growth fades from the first to the "
                                       "last forecast year; the scenario switch moves volume growth.")
        self._years_header(t, 4, "Year")
        t.put(5, 1, "Forecast year number (#)")
        for c in self._fc():
            t.put(5, c, "=1" if c == 4 else f"={L(c - 1)}5+1", fmt="0;(0)")
        t.put(6, 1, "Fade weight (ratio)")
        for c in self._fc():
            t.put(6, c, f"=IF(n_fc<=1,1,({L(c)}5-1)/(n_fc-1))", fmt=F_NUM2)
        t.put(7, 1, "Volume growth, scenario adjustment")
        t.put(7, 2, "pts", size=9)
        for c in self._fc():
            t.put(7, c, "=CHOOSE(scenario,0,volume_growth_adj_bull,volume_growth_adj_bear)", fmt=F_PCT)
        r = 9
        seg_rev = []
        for s in self.seg_rows:
            t.put(r, 1, s["name"], bold=True)
            r += 1
            vr, vgr, pr, pgr, rr = r, r + 1, r + 2, r + 3, r + 4
            t.put(vr, 1, f"{s['name']} volume ({s['volume_label']})")
            t.put(vr, 3, f"={s['volume_last']}", fmt=F_NUM1, color=GREEN)
            t.put(vgr, 1, f"{s['name']} volume growth")
            t.put(pr, 1, f"{s['name']} price (revenue per volume unit)")
            t.put(pr, 3, f"=IF(C{vr}=0,0,C{rr}/C{vr})", fmt=F_NUM2)
            t.put(pgr, 1, f"{s['name']} price growth")
            t.put(rr, 1, f"{s['name']} revenue")
            t.put(rr, 3, f"={s['revenue_last']}", fmt=F_NUM, color=GREEN)
            for c in self._fc():
                p = L(c - 1)
                cl = L(c)
                t.put(vgr, c, f"={s['vg1']}+({s['vg2']}-{s['vg1']})*{cl}$6+{cl}$7", fmt=F_PCT)
                t.put(vr, c, f"={p}{vr}*(1+{cl}{vgr})", fmt=F_NUM1)
                t.put(pgr, c, f"={s['pg1']}+({s['pg2']}-{s['pg1']})*{cl}$6", fmt=F_PCT)
                t.put(pr, c, f"={p}{pr}*(1+{cl}{pgr})", fmt=F_NUM2)
                t.put(rr, c, f"={cl}{vr}*{cl}{pr}", fmt=F_NUM)
            seg_rev.append(rr)
            r = rr + 2
        self.r_rev = r
        t.put(r, 1, "Total revenue", bold=True, border="top")
        for c in [3] + list(self._fc()):
            cl = L(c)
            f = "=" + "+".join(f"{cl}{x}" for x in seg_rev)
            t.put(r, c, f, fmt=F_NUM, bold=True, border="top")
        t.put(r + 1, 1, "Revenue growth")
        for c in self._fc():
            t.put(r + 1, c, f"=IF({L(c - 1)}{r}=0,0,{L(c)}{r}/{L(c - 1)}{r}-1)", fmt=F_PCT)
        t.put(r + 2, 1, "Reported revenue, last actual year (check)")
        t.put(r + 2, 3, self._hist_last("revenue"), fmt=F_NUM, color=GREEN)
        self.r_rev_check = r + 2

    def operating(self):
        t = self.tO = Tab(self.wb, "Operating model", (46, 12))
        t.title_block("Operating model", f"{self.u}. EBITDA margin, D&A, capex and working capital by year.")
        self._years_header(t, 4, "Year")
        R = {}
        lines = ["revenue", "growth", "margin_adj", "ebitda_margin", "ebitda", "da_pct", "da", "ebit", "tax_rate", "tax",
                 "nopat", "", "capex_pct", "capex", "", "rec_days", "inv_days", "pay_days", "receivables", "inventory",
                 "payables", "nwc", "dnwc"]
        r = 6
        for k in lines:
            if k:
                R[k] = r
            r += 1
        self.O = R
        lab = {"revenue": "Revenue", "growth": "Revenue growth", "margin_adj": "EBITDA margin, scenario adjustment",
               "ebitda_margin": "EBITDA margin", "ebitda": "EBITDA", "da_pct": "D&A / revenue",
               "da": "Depreciation and amortisation", "ebit": "EBIT", "tax_rate": "Tax rate", "tax": "Tax on EBIT",
               "nopat": "NOPAT", "capex_pct": "Capex / revenue", "capex": "Capital expenditure",
               "rec_days": "Receivable days", "inv_days": "Inventory days", "pay_days": "Payable days",
               "receivables": "Trade receivables", "inventory": "Inventory", "payables": "Trade payables",
               "nwc": "Net working capital", "dnwc": "Change in net working capital"}
        fmt = {"growth": F_PCT, "margin_adj": F_PCT, "ebitda_margin": F_PCT, "da_pct": F_PCT, "tax_rate": F_PCT,
               "capex_pct": F_PCT, "rec_days": F_NUM1, "inv_days": F_NUM1, "pay_days": F_NUM1}
        for k, rr in R.items():
            t.put(rr, 1, lab[k], bold=k in ("ebitda", "nopat", "nwc"))
        d = self.d
        rb = f"'Revenue build'!"
        # last actual column
        t.put(R["revenue"], 3, self._hist_last("revenue"), fmt=F_NUM, color=GREEN)
        t.put(R["ebitda"], 3, self._hist_last("ebitda"), fmt=F_NUM, color=GREEN)
        t.put(R["ebitda_margin"], 3, f"=IF(C{R['revenue']}=0,0,C{R['ebitda']}/C{R['revenue']})", fmt=F_PCT)
        t.put(R["da"], 3, self._hist_last("da").replace("=", "=ABS(", 1) + ")", fmt=F_NUM, color=GREEN)
        t.put(R["capex"], 3, self._hist_last("capex").replace("=", "=ABS(", 1) + ")", fmt=F_NUM, color=GREEN)
        for k in ("receivables", "inventory", "payables"):
            t.put(R[k], 3, self._hist_last(k), fmt=F_NUM, color=GREEN)
        t.put(R["nwc"], 3, f"=C{R['receivables']}+C{R['inventory']}-C{R['payables']}", fmt=F_NUM)
        for c in self._fc():
            cl, p = L(c), L(c - 1)
            fw = f"{rb}{cl}$6"
            t.put(R["revenue"], c, f"={rb}{cl}{self.r_rev}", fmt=F_NUM, color=GREEN)
            t.put(R["growth"], c, f"=IF({p}{R['revenue']}=0,0,{cl}{R['revenue']}/{p}{R['revenue']}-1)", fmt=F_PCT)
            t.put(R["margin_adj"], c, "=CHOOSE(scenario,0,ebitda_margin_adj_bull,ebitda_margin_adj_bear)", fmt=F_PCT)
            t.put(R["ebitda_margin"], c, f"={d['ebitda_margin_first']}+({d['ebitda_margin_last']}-{d['ebitda_margin_first']})"
                  f"*{fw}+{cl}{R['margin_adj']}", fmt=F_PCT)
            t.put(R["ebitda"], c, f"={cl}{R['revenue']}*{cl}{R['ebitda_margin']}", fmt=F_NUM, bold=True)
            t.put(R["da_pct"], c, f"={d['da_pct_first']}+({d['da_pct_last']}-{d['da_pct_first']})*{fw}", fmt=F_PCT)
            t.put(R["da"], c, f"={cl}{R['revenue']}*{cl}{R['da_pct']}", fmt=F_NUM)
            t.put(R["ebit"], c, f"={cl}{R['ebitda']}-{cl}{R['da']}", fmt=F_NUM)
            t.put(R["tax_rate"], c, f"={d['tax_rate']}", fmt=F_PCT, color=GREEN)
            t.put(R["tax"], c, f"=MAX(0,{cl}{R['ebit']}*{cl}{R['tax_rate']})", fmt=F_NUM)
            t.put(R["nopat"], c, f"={cl}{R['ebit']}-{cl}{R['tax']}", fmt=F_NUM, bold=True)
            t.put(R["capex_pct"], c, f"={d['capex_pct_first']}+({d['capex_pct_last']}-{d['capex_pct_first']})*{fw}",
                  fmt=F_PCT)
            t.put(R["capex"], c, f"={cl}{R['revenue']}*{cl}{R['capex_pct']}", fmt=F_NUM)
            t.put(R["rec_days"], c, f"={d['receivable_days']}", fmt=F_NUM1, color=GREEN)
            t.put(R["inv_days"], c, f"={d['inventory_days']}", fmt=F_NUM1, color=GREEN)
            t.put(R["pay_days"], c, f"={d['payable_days']}", fmt=F_NUM1, color=GREEN)
            t.put(R["receivables"], c, f"={cl}{R['revenue']}*{cl}{R['rec_days']}/365", fmt=F_NUM)
            t.put(R["inventory"], c, f"={cl}{R['revenue']}*{cl}{R['inv_days']}/365", fmt=F_NUM)
            t.put(R["payables"], c, f"={cl}{R['revenue']}*{cl}{R['pay_days']}/365", fmt=F_NUM)
            t.put(R["nwc"], c, f"={cl}{R['receivables']}+{cl}{R['inventory']}-{cl}{R['payables']}", fmt=F_NUM, bold=True)
            t.put(R["dnwc"], c, f"={cl}{R['nwc']}-{p}{R['nwc']}", fmt=F_NUM)
        for k, f in fmt.items():
            t.ws.cell(R[k], 3).number_format = f

    def wacc(self):
        t = self.tW = Tab(self.wb, "WACC", (46, 12, 14, 60))
        t.title_block("WACC", "Cost of equity by CAPM, cost of debt after tax, weighted at the target capital structure.")
        w = self.w
        rows = [("Risk-free rate", f"={w['rf']}", F_PCT, GREEN),
                ("Country risk premium", f"={w['crp']}", F_PCT, GREEN),
                ("Equity risk premium", f"={w['erp']}", F_PCT, GREEN),
                ("Size premium", f"={w['sp']}", F_PCT, GREEN),
                ("Unlevered beta", f"={w['bu']}", F_NUM2, GREEN),
                ("Target debt weight", f"={w['dw']}", F_PCT, GREEN),
                ("Equity weight", "=1-C10", F_PCT, BLACK),
                ("Debt / equity", "=IF(C11=0,0,C10/C11)", F_NUM2, BLACK),
                ("Marginal tax", f"={self.d['tax_rate']}", F_PCT, GREEN),
                ("Relevered beta", "=C9*(1+(1-C13)*C12)", F_NUM2, BLACK),
                ("Cost of equity", "=C5+C14*C7+C6+C8", F_PCT, BLACK),
                ("Pre-tax cost of debt", f"={w['kd']}", F_PCT, GREEN),
                ("After-tax cost of debt", "=C16*(1-C13)", F_PCT, BLACK),
                ("WACC", "=C11*C15+C10*C17", F_PCT, BLACK)]
        t.put(4, 1, "Component", bold=True, border="bottom")
        t.put(4, 3, "Value", bold=True, border="bottom", align="right")
        for i, (lab, f, fm, col) in enumerate(rows):
            t.put(5 + i, 1, lab, bold=lab == "WACC")
            t.put(5 + i, 3, f, fmt=fm, color=col, bold=lab == "WACC")
        self.name("dcf_wacc", t, 3, 18)
        t.put(20, 1, "Cost of equity = risk-free + relevered beta x equity risk premium + country and size premia. "
                     "Relevered beta = unlevered x (1 + (1 - tax) x debt / equity).", size=9)

    def dcf(self):
        t = self.tD = Tab(self.wb, "DCF", (50, 12))
        t.title_block("DCF", f"{self.u}. Unlevered free cash flow, mid-year discounting from the valuation date (the "
                             "first year counts only the part after it).")
        self._years_header(t, 4, "Year")
        O, op = self.O, "'Operating model'!"
        R = {}
        order = ["fy_end", "frac", "", "revenue", "ebitda", "da", "ebit", "", "tax", "capex", "dnwc", "ufcf", "ufcf_counted", "", "period", "df", "pv",
                 "", "sum_pv", "", "tv_g", "pv_tv_g", "ev_g", "implied_x", "", "tv_x", "pv_tv_x", "ev_x", "implied_g", "",
                 "gap", "", "b_ev", "b_debt", "b_leases", "b_nci", "b_cash", "b_eq", "b_sh", "b_ps", "", "b_eq_x",
                 "b_ps_x", "", "tv_share"]
        r = 5
        for k in order:
            if k:
                R[k] = r
            r += 1
        self.D = R
        lab = {"fy_end": "Fiscal year end (date)", "frac": "Share of the year after the valuation date (ratio)", "ebitda": "EBITDA",
               "revenue": "Revenue", "da": "Depreciation and amortisation (memo)", "ebit": "EBIT (memo)",
               "tax": "Less: tax on EBIT", "capex": "Less: capital expenditure",
               "dnwc": "Less: change in net working capital", "ufcf": "Unlevered free cash flow",
               "ufcf_counted": "Unlevered free cash flow after the valuation date",
               "period": "Discount period (mid-year)", "df": "Discount factor", "pv": "Present value of free cash flow",
               "sum_pv": "Sum of present values", "tv_g": "Terminal value (Gordon growth)",
               "pv_tv_g": "Present value of the Gordon terminal value", "ev_g": "Enterprise value (Gordon growth)",
               "implied_x": "Implied exit multiple of the Gordon value (EV/EBITDA)",
               "tv_x": "Terminal value (exit multiple)", "pv_tv_x": "Present value of the exit terminal value",
               "ev_x": "Enterprise value (exit multiple)", "implied_g": "Implied perpetuity growth of the exit value",
               "gap": "Gap between the two terminal values (exit / Gordon - 1)", "b_ev": "Enterprise value",
               "b_debt": "Less: debt", "b_leases": "Less: lease liabilities", "b_nci": "Less: non-controlling interests",
               "b_cash": "Plus: cash", "b_eq": "Equity value", "b_sh": "Diluted shares (millions)",
               "b_ps": "Value per share (Gordon growth)", "b_eq_x": "Equity value (exit multiple)",
               "b_ps_x": "Value per share (exit multiple)", "tv_share": "Terminal value share of enterprise value"}
        for k, rr in R.items():
            t.put(rr, 1, lab[k], bold=k in ("ufcf", "ev_g", "ev_x", "b_eq", "b_ps", "b_ps_x"))
        first, lastc = L(4), L(3 + self.n)
        for c in self._fc():
            cl, p = L(c), L(c - 1)
            t.put(R["fy_end"], c, f"=EDATE(last_fye,12*'Revenue build'!{cl}$5)", fmt=F_DATE, color=GREEN)
            t.put(R["frac"], c, f"=MAX(0,MIN(1,({cl}{R['fy_end']}-valuation_date)/365))", fmt=F_NUM2)
            t.put(R["revenue"], c, f"={op}{cl}{O['revenue']}", fmt=F_NUM, color=GREEN)
            t.put(R["ebitda"], c, f"={op}{cl}{O['ebitda']}", fmt=F_NUM, color=GREEN)
            t.put(R["da"], c, f"={op}{cl}{O['da']}", fmt=F_NUM, color=GREEN)
            t.put(R["ebit"], c, f"={op}{cl}{O['ebit']}", fmt=F_NUM, color=GREEN)
            t.put(R["tax"], c, f"=-{op}{cl}{O['tax']}", fmt=F_NUM, color=GREEN)
            t.put(R["capex"], c, f"=-{op}{cl}{O['capex']}", fmt=F_NUM, color=GREEN)
            t.put(R["dnwc"], c, f"=-{op}{cl}{O['dnwc']}", fmt=F_NUM, color=GREEN)
            t.put(R["ufcf"], c, f"={cl}{R['ebitda']}+{cl}{R['tax']}+{cl}{R['capex']}+{cl}{R['dnwc']}", fmt=F_NUM,
                  bold=True)
            t.put(R["ufcf_counted"], c, f"={cl}{R['ufcf']}*{cl}{R['frac']}", fmt=F_NUM)
            if c == 4:
                t.put(R["period"], c, f"={cl}{R['frac']}/2", fmt=F_NUM2)
            else:
                t.put(R["period"], c, f"={p}{R['period']}+({p}{R['frac']}+{cl}{R['frac']})/2", fmt=F_NUM2)
            t.put(R["df"], c, f"=1/(1+dcf_wacc)^{cl}{R['period']}", fmt="0.000;(0.000)")
            t.put(R["pv"], c, f"={cl}{R['ufcf_counted']}*{cl}{R['df']}", fmt=F_NUM)
        C = "B"
        t.ws.column_dimensions["B"].width = 16
        end_p = f"({lastc}{R['period']}+{lastc}{R['frac']}/2)"
        put = lambda k, f, fm=F_NUM, **kw: t.put(R[k], 2, f, fmt=fm, **kw)  # noqa: E731
        put("sum_pv", f"=SUM({first}{R['pv']}:{lastc}{R['pv']})")
        put("tv_g", f"={lastc}{R['ufcf']}*(1+dcf_g)/(dcf_wacc-dcf_g)")
        put("pv_tv_g", f"={C}{R['tv_g']}/(1+dcf_wacc)^{end_p}")
        put("ev_g", f"={C}{R['sum_pv']}+{C}{R['pv_tv_g']}", bold=True)
        put("implied_x", f"=IF({lastc}{R['ebitda']}=0,0,{C}{R['tv_g']}/{lastc}{R['ebitda']})", F_X)
        put("tv_x", f"={lastc}{R['ebitda']}*exit_multiple")
        put("pv_tv_x", f"={C}{R['tv_x']}/(1+dcf_wacc)^{end_p}")
        put("ev_x", f"={C}{R['sum_pv']}+{C}{R['pv_tv_x']}", bold=True)
        put("implied_g", f"=IF({C}{R['tv_x']}+{lastc}{R['ufcf']}=0,0,({C}{R['tv_x']}*dcf_wacc-{lastc}{R['ufcf']})"
                         f"/({C}{R['tv_x']}+{lastc}{R['ufcf']}))", F_PCT)
        put("gap", f"=IF({C}{R['tv_g']}=0,0,{C}{R['tv_x']}/{C}{R['tv_g']}-1)", F_PCT)
        m = self.m
        put("b_ev", f"={C}{R['ev_g']}")
        put("b_debt", f"=-{m['debt']}", color=GREEN)
        put("b_leases", f"=-{m['leases']}", color=GREEN)
        put("b_nci", f"=-{m['nci']}", color=GREEN)
        put("b_cash", f"={m['cash']}", color=GREEN)
        put("b_eq", f"=SUM({C}{R['b_ev']}:{C}{R['b_cash']})", bold=True)
        put("b_sh", f"={m['shares']}", F_NUM2, color=GREEN)
        put("b_ps", f"=IF({C}{R['b_sh']}=0,0,{C}{R['b_eq']}*unit_mult/({C}{R['b_sh']}*1000000))", F_NUM2, bold=True)
        put("b_eq_x", f"={C}{R['ev_x']}+SUM({C}{R['b_debt']}:{C}{R['b_cash']})")
        put("b_ps_x", f"=IF({C}{R['b_sh']}=0,0,{C}{R['b_eq_x']}*unit_mult/({C}{R['b_sh']}*1000000))", F_NUM2, bold=True)
        put("tv_share", f"=IF({C}{R['ev_g']}=0,0,{C}{R['pv_tv_g']}/{C}{R['ev_g']})", F_PCT)
        self.name("dcf_per_share", t, 2, R["b_ps"])
        self.name("dcf_per_share_exit", t, 2, R["b_ps_x"])
        self.name("dcf_tv_share", t, 2, R["tv_share"])
        self.name("dcf_ev", t, 2, R["ev_g"])
        nd = R["tv_share"] + 2
        t.put(nd, 1, "Net claims on the enterprise value (debt + leases + minorities - cash)")
        t.put(nd, 2, f"=-SUM(B{R['b_debt']}:B{R['b_cash']})", fmt=F_NUM)
        self.name("net_claims", t, 2, nd)
        self.r_dcf_nd = nd

    def _ps_formula(self, w, g=None, x=None):
        """Value per share at WACC w and terminal growth g (or exit multiple x), from the DCF rows: one live formula."""
        D, n = self.D, self.n
        rng = lambda k: f"DCF!$D${D[k]}:${L(3 + n)}${D[k]}"  # noqa: E731
        last = lambda k: f"DCF!${L(3 + n)}${D[k]}"  # noqa: E731
        pv = f"SUMPRODUCT({rng('ufcf_counted')},1/(1+{w})^{rng('period')})"
        endp = f"({last('period')}+{last('frac')}/2)"
        tv = f"{last('ufcf')}*(1+{g})/({w}-{g})" if x is None else f"{last('ebitda')}*{x}"
        ev = f"({pv}+{tv}/(1+{w})^{endp})"
        body = f"({ev}-net_claims)*unit_mult/(diluted_shares*1000000)"
        if x is None:
            return f'=IF(OR(diluted_shares=0,{w}<={g}),"n/m",{body})'
        return f'=IF(diluted_shares=0,"n/m",{body})'

    def sensitivity(self):
        t = self.tS = Tab(self.wb, "Sensitivity", (34, 12, 12, 12, 12, 12, 12))
        t.title_block("Sensitivity", f"Value per share ({self.cur}). Every cell is a live formula around the base case.")
        k = (-2, -1, 0, 1, 2)
        r = 4
        t.put(r, 1, "Value per share: WACC x terminal growth", bold=True)
        t.put(r + 1, 2, "WACC \\ growth", size=9, border="bottom")
        for j, dj in enumerate(k):
            t.put(r + 1, 3 + j, f"=dcf_g+({dj})*sens_g_step", fmt=F_PCT, bold=True, border="bottom")
        for i, di in enumerate(k):
            rr = r + 2 + i
            t.put(rr, 2, f"=dcf_wacc+({di})*sens_wacc_step", fmt=F_PCT, bold=True)
            for j in range(5):
                w, g = f"$B{rr}", f"{L(3 + j)}${r + 1}"
                t.put(rr, 3 + j, self._ps_formula(w, g=g), fmt=F_NUM2, bold=(i == 2 and j == 2))
        self.sens_g = (r + 2, r + 6)
        r = 13
        t.put(r, 1, "Value per share: WACC x exit multiple", bold=True)
        t.put(r + 1, 2, "WACC \\ multiple", size=9, border="bottom")
        for j, dj in enumerate(k):
            t.put(r + 1, 3 + j, f"=exit_multiple+({dj})*sens_exit_step", fmt=F_X, bold=True, border="bottom")
        for i, di in enumerate(k):
            rr = r + 2 + i
            t.put(rr, 2, f"=dcf_wacc+({di})*sens_wacc_step", fmt=F_PCT, bold=True)
            for j in range(5):
                t.put(rr, 3 + j, self._ps_formula(f"$B{rr}", x=f"{L(3 + j)}${r + 1}"), fmt=F_NUM2,
                      bold=(i == 2 and j == 2))
        self.sens_x = (r + 2, r + 6)

    def reverse(self):
        t = Tab(self.wb, "Reverse DCF", (60, 14))
        t.title_block("Reverse DCF", "What the market price implies, holding the forecast and the WACC.")
        D, n = self.D, self.n
        lastc = L(3 + n)
        rows = [("Market capitalisation", "=mc_price*diluted_shares*1000000/unit_mult", F_NUM),
                ("Plus: net claims", "=net_claims", F_NUM),
                ("Market enterprise value", "=C4+C5", F_NUM),
                ("Less: present value of the forecast cash flows", f"=-DCF!$B${D['sum_pv']}", F_NUM),
                ("Terminal value the market implies, at the end of the forecast",
                 f"=(C6+C7)*(1+dcf_wacc)^(DCF!${lastc}${D['period']}+DCF!${lastc}${D['frac']}/2)", F_NUM),
                ("Implied terminal growth at the market price",
                 f"=IF(C8+DCF!${lastc}${D['ufcf']}=0,0,(C8*dcf_wacc-DCF!${lastc}${D['ufcf']})/(C8+DCF!${lastc}${D['ufcf']}))",
                 F_PCT),
                ("Implied exit multiple at the market price",
                 f"=IF(DCF!${lastc}${D['ebitda']}=0,0,C8/DCF!${lastc}${D['ebitda']})", F_X),
                ("Our terminal growth", "=dcf_g", F_PCT), ("Our exit multiple", "=exit_multiple", F_X)]
        for i, (lab, f, fm) in enumerate(rows):
            t.put(4 + i, 1, lab)
            t.put(4 + i, 3, f, fmt=fm)
        t.ws.column_dimensions["C"].width = 16

    def comps(self):
        t = Tab(self.wb, "Comps", (34, 12, 4, 12, 10, 16, 50))
        t.title_block("Comps", "Trading multiples of the named peers.")
        for i, h in enumerate(("Company", "Ticker", "", "EV/EBITDA", "P/E", "Date", "Source"), 1):
            t.put(4, i, h, bold=True, border="bottom")
        peers = self.c.get("peers") or []
        r = 5
        for p in peers:
            t.put(r, 1, p.get("name", ""))
            t.put(r, 2, p.get("ticker", ""))
            ev = _num(p.get("ev_ebitda"))
            if ev is None:
                self.open_points.append(f"Peer {p.get('name', '')}: EV/EBITDA {TODO}")
            t.put(r, 4, ev, fmt=F_X, color=BLUE)
            pe = _num(p.get("pe"))
            if pe is not None:
                t.put(r, 5, pe, fmt=F_X, color=BLUE)
            t.put(r, 6, p.get("date", ""))
            t.put(r, 7, p.get("source", ""), size=9)
            r += 1
        mr = self._comps_median_row()
        t.put(mr, 1, "Median", bold=True, border="top")
        t.put(mr, 4, f"=IFERROR(MEDIAN(D5:D{max(5, r - 1)}),0)", fmt=F_X, bold=True, border="top")
        for k, (lab, q) in enumerate((("Low end of the range", "range_q_low"), ("High end of the range", "range_q_high")), 1):
            t.put(mr + k, 1, lab)
            t.put(mr + k, 4, f"=IFERROR(QUARTILE(D5:D{max(5, r - 1)},{q}),0)", fmt=F_X)
        self.comps_rows = (mr, mr + 1, mr + 2)
        self._implied(t, mr + 4, f"D{mr}", "median trading multiple")

    def _implied(self, t, r, mult, what):
        """Implied enterprise value and value per share at a multiple of the first forecast year's EBITDA."""
        fwd = f"DCF!$D${self.D['ebitda']}"
        t.put(r, 1, f"Implied enterprise value ({what} x forward EBITDA)")
        t.put(r, 4, f"={mult}*{fwd}", fmt=F_NUM)
        t.put(r + 1, 1, f"Implied value per share ({what})", bold=True)
        t.put(r + 1, 4, f"=IF(diluted_shares=0,0,(D{r}-net_claims)*unit_mult/(diluted_shares*1000000))", fmt=F_NUM2,
              bold=True)

    def precedents(self):
        t = Tab(self.wb, "Precedents", (30, 26, 14, 12, 50))
        t.title_block("Precedents", "Control transactions in the sector.")
        for i, h in enumerate(("Target", "Acquirer", "Date", "EV/EBITDA", "Source"), 1):
            t.put(4, i, h, bold=True, border="bottom")
        deals = self.c.get("precedents") or []
        r = 5
        for d in deals:
            t.put(r, 1, d.get("target", ""))
            t.put(r, 2, d.get("acquirer", ""))
            t.put(r, 3, d.get("date", ""))
            ev = _num(d.get("ev_ebitda"))
            if ev is None:
                self.open_points.append(f"Precedent {d.get('target', '')}: EV/EBITDA {TODO}")
            t.put(r, 4, ev, fmt=F_X, color=BLUE)
            t.put(r, 5, d.get("source", ""), size=9)
            r += 1
        mr = max(r, 7) + 1
        t.put(mr, 1, "Median EV/EBITDA", bold=True, border="top")
        t.put(mr, 4, f"=IFERROR(MEDIAN(D5:D{max(5, r - 1)}),0)", fmt=F_X, bold=True, border="top")
        t.put(mr + 1, 1, "Low")
        t.put(mr + 1, 4, f"=IFERROR(MIN(D5:D{max(5, r - 1)}),0)", fmt=F_X)
        t.put(mr + 2, 1, "High")
        t.put(mr + 2, 4, f"=IFERROR(MAX(D5:D{max(5, r - 1)}),0)", fmt=F_X)
        self.prec_rows = (mr, mr + 1, mr + 2)
        self._implied(t, mr + 4, f"D{mr}", "median transaction multiple")

    def summary(self):
        t = Tab(self.wb, "Summary", (40, 14, 14, 14, 12, 14))
        t.title_block("Summary", f"Value per share ({self.cur}) by method, the weighted triangulation and the market ranges.")
        D, lastc = self.D, L(3 + self.n)
        fwd = f"DCF!$D${D['ebitda']}"            # first forecast year EBITDA
        per = lambda mult: f"(({mult})*{fwd}-net_claims)*unit_mult/(diluted_shares*1000000)"  # noqa: E731
        cm, cq1, cq3 = self.comps_rows
        pm, plo, phi = self.prec_rows
        g0, g1 = self.sens_g
        grid = f"Sensitivity!$D${g0 + 1}:$F${g1 - 1}"
        for i, h in enumerate(("Football field", "Low", "High", "Mid", "Weight"), 1):
            t.put(4, i, h, bold=True, border="bottom")
        rows = [("DCF (WACC and growth range)", f"=MIN({grid})", f"=MAX({grid})", "=dcf_per_share", f"={self.wt['dcf']}"),
                ("Trading multiples (EV/EBITDA, forward)", f"=IF(diluted_shares=0,0,{per(f'Comps!$D${cq1}')})",
                 f"=IF(diluted_shares=0,0,{per(f'Comps!$D${cq3}')})", f"=IF(diluted_shares=0,0,{per(f'Comps!$D${cm}')})",
                 f"={self.wt['comps']}"),
                ("Precedent transactions (EV/EBITDA)", f"=IF(diluted_shares=0,0,{per(f'Precedents!$D${plo}')})",
                 f"=IF(diluted_shares=0,0,{per(f'Precedents!$D${phi}')})",
                 f"=IF(diluted_shares=0,0,{per(f'Precedents!$D${pm}')})", f"={self.wt['precedents']}"),
                ("52-week range", f"={self.m['week52_low']}", f"={self.m['week52_high']}", "", ""),
                ("Broker target range", f"={self.m['broker_target_low']}", f"={self.m['broker_target_high']}", "", "")]
        for i, (lab, lo, hi, mid, w) in enumerate(rows):
            r = 5 + i
            t.put(r, 1, lab)
            t.put(r, 2, lo, fmt=F_NUM2)
            t.put(r, 3, hi, fmt=F_NUM2)
            if mid:
                t.put(r, 4, mid, fmt=F_NUM2)
            if w:
                t.put(r, 5, w, fmt=F_PCT, color=GREEN)
        t.put(10, 1, "Weighted value per share", bold=True, border="top")
        t.put(10, 4, "=SUMPRODUCT(D5:D7,E5:E7)/MAX(SUM(E5:E7),0.000001)", fmt=F_NUM2, bold=True, border="top")
        t.put(10, 5, "=SUM(E5:E7)", fmt=F_PCT, border="top")
        self.name("weighted_per_share", t, 4, 10)
        t.put(11, 1, "Market price")
        t.put(11, 4, "=mc_price", fmt=F_NUM2)
        t.put(12, 1, "Upside to the market price (weighted)")
        t.put(12, 4, "=IF(mc_price=0,0,D10/mc_price-1)", fmt=F_PCT)
        t.put(14, 1, "Primary method", bold=True)
        t.put(14, 2, self.c.get("primary_method", ""), wrap=False)

    def checks(self):
        t = Tab(self.wb, "Checks", (64, 12, 12))
        t.title_block("Checks", "Each check is TRUE when it holds. The master check is TRUE when all do.")
        D = self.D
        rb = "'Revenue build'"
        rows = [("Segment revenue ties to reported revenue (last actual year, share of revenue)",
                 f"=ABS({rb}!C{self.r_rev}-{rb}!C{self.r_rev_check})<=C{{r}}*MAX(1,ABS({rb}!C{self.r_rev_check}))",
                 0.005, F_PCT),
                ("Terminal growth is below the WACC", "=dcf_g<dcf_wacc", None, None),
                ("Terminal value (Gordon growth) is not negative", f"=DCF!B{D['tv_g']}>=0", None, None),
                ("Terminal value share of enterprise value is at most the limit", "=dcf_tv_share<=C{r}", 0.85, F_PCT),
                ("The two terminal values are within the limit of each other (share)",
                 f"=ABS(DCF!B{D['gap']})<=C{{r}}", 0.5, F_PCT),
                ("Value per share is positive", "=dcf_per_share>0", None, None),
                ("Triangulation weights add to 100%", "=ABS(Summary!E10-1)<=C{r}", 0.000001, "0.000000"),
                ("Every input is researched (open points on the Cover)", "=open_point_count=0", None, None)]
        t.put(4, 1, "Check", bold=True, border="bottom")
        t.put(4, 2, "Holds", bold=True, border="bottom", align="right")
        t.put(4, 3, "Limit", bold=True, border="bottom", align="right")
        for i, (lab, f, lim, lf) in enumerate(rows):
            r = 5 + i
            t.put(r, 1, lab)
            t.put(r, 2, f.replace("{r}", str(r)), color=GREEN, align="right")
            if lim is not None:
                t.put(r, 3, lim, fmt=lf, color=BLUE)
        last = 5 + len(rows) - 1
        t.put(last + 2, 1, "Master check", bold=True, border="top")
        t.put(last + 2, 2, f"=AND(B5:B{last})", bold=True, border="top", align="right")
        self.name("master_check", t, 2, last + 2)
        # judgements, outside the master check: each FALSE one is explained on the Cover and in the reply
        j = last + 4
        t.put(j, 1, "Judgement flags (not in the master check: explain each FALSE one)", bold=True, border="bottom")
        t.put(j, 3, "Low", bold=True, border="bottom", align="right")
        t.put(j, 4, "High", bold=True, border="bottom", align="right")
        t.ws.column_dimensions["D"].width = 12
        for k, (lab, f, lo, hi, lf) in enumerate((
                ("WACC is within the usual range", "=AND(dcf_wacc>=C{r},dcf_wacc<=D{r})", WACC_LOW, WACC_HIGH, F_PCT),
                ("Value per share is within the range of the market price (x the price)",
                 "=OR(mc_price<=0,AND(dcf_per_share>=C{r}*mc_price,dcf_per_share<=D{r}*mc_price))", PRICE_LOW,
                 PRICE_HIGH, F_X)), 1):
            r = j + k
            t.put(r, 1, lab)
            t.put(r, 2, f.replace("{r}", str(r)), color=GREEN, align="right")
            t.put(r, 3, lo, fmt=lf, color=BLUE)
            t.put(r, 4, hi, fmt=lf, color=BLUE)

    def sources(self):
        t = Tab(self.wb, "Sources", (60, 90))
        t.title_block("Sources", "Where each input comes from.")
        t.put(4, 1, "Input", bold=True, border="bottom")
        t.put(4, 2, "Source", bold=True, border="bottom")
        r = 5
        ws = self.tI.ws
        for rr in range(5, ws.max_row + 1):
            lab, src = ws.cell(rr, 1).value, ws.cell(rr, 4).value
            if lab and src:
                t.put(r, 1, lab)
                t.put(r, 2, src, size=9)
                r += 1

    def cover(self):
        t = Tab(self.wb, "Cover", (40, 18, 80))
        self.wb.move_sheet("Cover", offset=-len(self.wb.sheetnames) + 1)
        c = self.c
        t.put(1, 1, f"{c.get('company', '')} discounted cash flow valuation", bold=True, size=16)
        t.put(2, 1, f"{self.u}; value per share in {self.cur}.", size=9)
        rows = [("Valuation date", "=valuation_date", F_DATE, ""),
                ("Currency", "=dcf_currency", "@", ""),
                ("Scenario", '=CHOOSE(scenario,"Base","Bull","Bear")', "@", ""),
                ("Value per share (Gordon growth)", "=dcf_per_share", F_NUM2, "The DCF's base value"),
                ("Value per share (exit multiple)", "=dcf_per_share_exit", F_NUM2, "Cross-check"),
                ("Weighted value per share", "=weighted_per_share", F_NUM2, "DCF, trading multiples and precedents, "
                                                                            "weighted on the Summary"),
                ("Market price", "=mc_price", F_NUM2, ""),
                ("WACC", "=dcf_wacc", F_PCT, ""),
                ("Terminal growth", "=dcf_g", F_PCT, c["terminal"].get("growth_reason", "")),
                ("Exit EV/EBITDA multiple", "=exit_multiple", F_X, "Peer median on the Comps tab"),
                ("Terminal value share of EV", "=dcf_tv_share", F_PCT, ""),
                ("Primary method", "", "@", c.get("primary_method", "")),
                ("Master check (TRUE when every check holds)", "=master_check", "General", "")]
        for i, (lab, f, fm, note) in enumerate(rows):
            r = 4 + i
            t.put(r, 1, lab, bold=lab.startswith("Value per share (Gordon"))
            if f:
                t.put(r, 2, f, fmt=fm, color=GREEN, align="right")
            if note:
                t.put(r, 3, note, size=9)
        gr = (c.get("market") or {}).get("gap_reason", "")
        r = 4 + len(rows) + 1
        if gr:
            t.put(r, 1, "Gap to the market price", bold=True)
            t.put(r, 3, gr, size=9)
            r += 2
        t.put(r, 1, "Open points", bold=True)
        none = "None: every input is researched and sourced."
        last = r + max(1, len(self.open_points))     # a count of the list below, not a typed number: the audit read a
        t.put(r, 2, f'=COUNTIF(A{r + 1}:A{last},"<>{none}")', fmt="0",       # typed 36 as an input not in blue
              color=RED if self.open_points else BLACK, align="right")
        self.name("open_point_count", t, 2, r)
        r += 1
        if not self.open_points:
            t.put(r, 1, none, size=9)
            r += 1
        for p in self.open_points:
            t.put(r, 1, p, size=9, color=RED)
            r += 1
        if self.warnings:                       # judgements, not open points: they do not fail the master check
            r += 1
            t.put(r, 1, "Judgements to explain (not errors)", bold=True)
            for w in self.warnings:
                r += 1
                t.put(r, 1, w, size=9, color=RED)

    def spreads(self) -> list:
        """The statements workbook's Spread tabs (every line as printed, with its source page), copied in after
        Historicals. A formula that reads another tab of that workbook keeps its value."""
        src = self.c.get("statements_workbook") or ""
        if not src or not Path(src).is_file():
            return []
        try:
            fw, fv = load_workbook(src), load_workbook(src, data_only=True)
        except Exception:  # noqa: BLE001 - the model is built without them
            return []
        done = []
        for name in fw.sheetnames:
            if not name.lower().startswith("spread") or name in self.wb.sheetnames:
                continue
            a, b = fw[name], fv[name]
            ws = self.wb.create_sheet(name[:31])
            ws.sheet_view.showGridLines = False
            for col, dim in a.column_dimensions.items():
                ws.column_dimensions[col].width = dim.width
            for row in a.iter_rows():
                for c in row:
                    v = c.value
                    if v is None:
                        continue
                    formula = isinstance(v, str) and v.startswith("=")
                    if formula and "!" in v:
                        v, formula = b[c.coordinate].value, False
                    d = ws.cell(row=c.row, column=c.column, value=v)
                    d.number_format = c.number_format
                    num = isinstance(v, (int, float)) and not isinstance(v, bool)
                    d.font = Font(name=FONT, size=10, bold=bool(c.font and c.font.bold),
                                  color=BLUE if num and not formula else BLACK)
            ws.freeze_panes = "B4"
            done.append(ws.title)
        return done

    def _finish(self, order):
        _finish_tabs(self, order)

    def build(self, out: str) -> str:
        self.historicals()
        self.inputs()
        self.revenue_build()
        self.operating()
        self.wacc()
        self.dcf()
        self.sensitivity()
        self.reverse()
        self.comps()
        self.precedents()
        self.summary()
        self.checks()
        self.sources()
        self.cover()
        sp = self.spreads()
        order = ["Cover", "Summary", "Inputs", "Historicals", *sp, "Revenue build", "Operating model", "WACC", "DCF",
                 "Sensitivity", "Reverse DCF", "Comps", "Precedents", "Checks", "Sources"]
        broken = [f"sheet {n} is not built" for n in order if n not in self.wb.sheetnames] + missing_refs(self.wb)
        if broken:                              # never a workbook that opens on #NAME? (a tab the Cover reads is gone)
            raise ValueError("Not written: the workbook would show #NAME? or #REF!, because a formula names a sheet "
                             "or name that is not there. " + "; ".join(broken[:8]) + (" ..." if len(broken) > 8 else "")
                             + ". Build every tab the Cover and the other tabs read, or take the reference out.")
        self.wb._sheets = [self.wb[n] for n in order]
        self._finish(order)
        self.wb.active = 0
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(out)
        return out


_UNIT_RX = re.compile(r"(?i)\$|€|£|%|\bk\b|\bm\b|\bmm\b|\bbn\b|thousand|million|billion|\bx\b|units|days|years|"
                      r"months|\(.*\)|#|count|ratio|per ")
_MONEY_TABS = ("Historicals", "Revenue build", "Operating model", "DCF")


def _finish_tabs(model, order):
    """House style the checker asks for: frozen headers, cross-sheet links in green, a unit on every money row."""
    wb = model.wb
    name_sheet = {n.lower(): ref.rpartition("!")[0].strip("'") for n, ref in model.names.items()}
    for title in order:
        ws = wb[title]
        if title not in ("Cover", "Summary", "Checks", "Sources"):
            ws.freeze_panes = "B5"
        ws.page_setup.orientation = "landscape"
        ws.sheet_properties.pageSetUpPr.fitToPage = True
        ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
        for row in ws.iter_rows():
            for c in row:
                v = c.value
                if not (isinstance(v, str) and v.startswith("=")):
                    continue
                body = re.sub(r'"[^"]*"', "", v)
                cross = "!" in body or any(name_sheet.get(w.lower(), title) != title
                                           for w in re.findall(r"[A-Za-z_][A-Za-z0-9_.]*", body))
                if cross and c.font.color is not None and c.font.color.rgb == BLACK:
                    f = copy(c.font)
                    f.color = GREEN
                    c.font = f
        if title in _MONEY_TABS and model.u:
            for r in range(5, ws.max_row + 1):
                lab = ws.cell(r, 1).value
                fmts = {ws.cell(r, k).number_format for k in range(2, ws.max_column + 1)
                        if isinstance(ws.cell(r, k).value, (int, float)) and not isinstance(ws.cell(r, k).value, bool)
                        or str(ws.cell(r, k).value or "").startswith("=")}
                if isinstance(lab, str) and lab.strip() and fmts and fmts <= {F_NUM, F_NUM1} \
                        and not _UNIT_RX.search(lab):
                    ws.cell(r, 1).value = f"{lab} ({model.u})"


def build(cfg: dict, out: str) -> dict:
    m = Model(cfg)
    m.build(out)
    return {"path": out, "open_points": m.open_points, "errors": m.errors, "warnings": m.warnings,
            "unused": m.unused}


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if len(a) >= 3 and a[0] == "init":
        if a[1] == "-":                      # no statements workbook: an empty history to fill
            fin = blank_financials()
        elif a[1].lower().endswith(".json"):  # history typed by hand: {"company", "currency", "unit", "years", "history"}
            fin = {"warnings": [], **json.loads(Path(a[1]).read_text(encoding="utf-8"))}
        else:
            fin = read_financials(a[1])
        cfg = defaults_from(fin, a[3] if len(a) > 3 else None)
        Path(a[2]).write_text(json.dumps(cfg, indent=1, default=str), encoding="utf-8")
        todo = sum(json.dumps(cfg).count(TODO) for _ in [0])
        print(f"Wrote {a[2]}: {len(fin['years'])} years of history ({', '.join(map(str, fin['years']))}), "
              f"{len(fin['history'])} lines; {todo} inputs marked {TODO} to research and fill.")
        lost = [w for w in cfg["history_warnings"] if w.startswith("Not used")] + unused_inputs(cfg)
        if lost:
            print("NOT USED (rename each line in inputs.json, or leave it out and say so):\n  " + "\n  ".join(lost))
        return 0
    if len(a) >= 3 and a[0] == "build":
        cfg = json.loads(Path(a[1]).read_text(encoding="utf-8"))
        try:
            res = build(cfg, a[2])
        except ValueError as e:
            print(str(e))
            return 1
        if res["errors"]:                    # the workbook is written; its Checks and Cover carry these too
            print("ERRORS (fix them in the inputs and build again; report any left in your reply): "
                  + "; ".join(res["errors"]))
        if res["warnings"]:
            print("WARNINGS (judgements: report each in your reply, with why): " + "; ".join(res["warnings"]))
        if res["unused"]:                    # all of them: one left out of what is printed is lost again
            print("NOT USED (lines of the inputs file the model does not hold: rename each one, model it on a tab of its "
                  "own, or say in your reply that it is left out):\n  " + "\n  ".join(res["unused"]))
        first = [p for p in res["open_points"] if p not in res["unused"]][:8] or ["the lines not used, above"]
        said = f"Built {res['path']}." + (f" {len(res['open_points'])} open points (listed on the Cover): "
                                          + "; ".join(first) if res["open_points"] else
                                          " No open points.")
        if res["errors"] or res["warnings"]:
            said = (said.rstrip(".") + f". {len(res['errors'])} error(s) and {len(res['warnings'])} warning(s) "
                    "printed above: report them.")
        print(said)
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
