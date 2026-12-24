"""Banker pages straight from a finished workbook: the numbers on the slide are the workbook's computed outputs, never
retyped by a model. Reads the sheets engine's named outputs and tables (comps, precedents, DCF, three statements,
scenarios, method weighting, football field) after a LibreOffice recalculation, and returns slide specs for the forge
renderer plus facts (W1..) the narrative slides cite, each pointing at its sheet and cell.

    pages, facts = pages_from_workbook("model.xlsx")
    build(brief, out_dir, slides_wanted, fixed_pages=pages, extra_facts=facts)
"""
from __future__ import annotations

import re
from pathlib import Path

from openpyxl import load_workbook

from .render import fmt_value

FIRM_SRC = "Meshpool model"


def _recalc(path: str):
    """(values, formulas) of the model. Without a LibreOffice, or when it could not recalculate the model, the pages
    use the values saved in the file (may be empty) and that is recorded as not checked."""
    from engines.sheets.qa import values_or_why
    v, why = values_or_why(path)
    if v is None:
        try:
            from meshpool_harness import checks
            checks.not_checked("model_values", "a fresh recalculation of the model behind the valuation pages "
                               "(the values saved in the file were used)", why, Path(path).name)
        except Exception:  # noqa: BLE001, S110 - the record never stops the pages
            pass
        v = _python_values(path)
    return v, load_workbook(path)


def _python_values(path: str):
    """The saved values, with every formula that has no stored result worked out by meshpool's own calculator
    (meshpool_harness/xl_eval.py). A model saved by a script (openpyxl) stores no results: read as is, every page drew
    "NM" and "Calculated" in place of the WACC and the cash flows (0.0.39 bench, a workbook with 1,255 uncached
    formulas on the terminal install, which has no LibreOffice). A cell the calculator cannot work out stays blank."""
    v = load_workbook(path, data_only=True)
    try:
        f = load_workbook(path)
        need = {(ws.title, c.coordinate): c.value for ws in f.worksheets for row in ws.iter_rows() for c in row
                if isinstance(c.value, str) and c.value.startswith("=") and v[ws.title][c.coordinate].value is None}
        f.close()
        if need:
            from meshpool_harness import xl_eval
            for (sheet, addr), val in xl_eval.compute(path, need).items():
                v[sheet][addr].value = val
    except Exception:  # noqa: BLE001, S110 - the saved values stand when the calculator cannot read the file
        pass
    return v


def _names(wb) -> dict[str, tuple[str, str]]:
    out = {}
    for k, dn in wb.defined_names.items():
        dest = str(dn.attr_text)
        if "!" in dest and ":" not in dest:
            sh, _, cell = dest.rpartition("!")
            out[k.lower()] = (sh.strip("'"), cell.replace("$", ""))
    return out


class Book:
    def __init__(self, path: str):
        self.path = path
        # the source line names the model, not an internal file name (MD review: no working-file names in a
        # client footer); the facts keep the file and cell for the audit trail
        self.file = Path(path).name
        self.v, self.f = _recalc(path)
        self.src = "Transaction model" if "LBO" in self.f.sheetnames or "DCF" in self.f.sheetnames else "Comps model"
        self.names = _names(self.f)
        self.facts: list[dict] = []

    def name(self, n: str):
        loc = self.names.get(n.lower())
        if not loc or loc[0] not in self.v.sheetnames:
            return None
        return self.v[loc[0]][loc[1]].value

    def fact(self, text: str, where: str) -> str:
        fid = f"W{len(self.facts) + 1}"
        self.facts.append({"id": fid, "text": text, "source": f"{self.file}, {where}"})
        return fid

    def find(self, text: str, exact: bool = True):
        """(sheet, row, col) of the first cell whose value equals (or starts with) text."""
        for ws in self.v.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and (c.value.strip() == text if exact else c.value.startswith(text)):
                        return ws, c.row, c.column
        return None

    def sources(self, ws, header_row: int) -> str:
        """Distinct texts of a table's Source column (for the slide's source line)."""
        hdr = [c.value for c in ws[header_row]]
        if "Source" not in hdr:
            return ""
        col = hdr.index("Source") + 1
        seen = []
        r = header_row + 1
        while ws.cell(row=r, column=1).value not in (None, "Mean"):
            s = ws.cell(row=r, column=col).value
            if s and s not in seen:
                seen.append(str(s))
            r += 1
        return "; ".join(seen)[:220]


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _x(v):
    return fmt_value(_num(v), "x") if _num(v) is not None else "NM"


def _pct(v):
    return fmt_value(_num(v) * 100, "%") if _num(v) is not None else "NM"


def _a(word: str) -> str:
    """'a' or 'an' before a number as it is read aloud: an 8.8% WACC, an 11.0% WACC, a 9.5% WACC."""
    return "an" if re.match(r"(8|11|18)(?!\d)|8\d", word) else "a"


def _usd(v, d=0):
    v = _num(v)
    return "NM" if v is None else (f"({abs(v):,.{d}f})" if v < 0 else f"{v:,.{d}f}")


def _table_rows(ws, hdr_row: int, stop=("Mean",)) -> list[int]:
    rows, r = [], hdr_row + 1
    while ws.cell(row=r, column=1).value not in (None, *stop):
        rows.append(r)
        r += 1
    return rows


def _col(ws, hdr_row: int, label_start: str) -> int | None:
    for c in ws[hdr_row]:
        if isinstance(c.value, str) and c.value.startswith(label_start):
            return c.column
    return None


# ------------------------------------------------------------------------------------------------ pages
def football_field(bk: Book) -> dict | None:
    hit = bk.find("Low: ", exact=False)
    if not hit:
        return None
    ws, hr, _ = hit
    ev_mode = "enterprise value" in str(ws.cell(row=hr, column=2).value or "").lower()
    money = (lambda v: f"${v:,.0f}m") if ev_mode else (lambda v: fmt_value(v, "$"))  # noqa: E731
    rows = _table_rows(ws, hr, stop=())
    cats = [str(ws.cell(row=r, column=1).value) for r in rows]
    lows = [_num(ws.cell(row=r, column=2).value) for r in rows]
    highs = [_num(ws.cell(row=r, column=3).value) for r in rows]
    last_row = rows[-1] if rows else 0
    dropped = [c for c, lo_ in zip(cats, lows) if lo_ is not None and lo_ <= 0]
    if dropped:                                      # a method floored at $0 (its value went negative) is not a range:
        keep = [i for i, lo_ in enumerate(lows) if not (lo_ is not None and lo_ <= 0)]   # left out and footnoted
        rows, cats = [rows[i] for i in keep], [cats[i] for i in keep]
        lows, highs = [lows[i] for i in keep], [highs[i] for i in keep]
    if len(cats) < 2 or any(v is None for v in lows + highs):    # one bar is not a football field (review: a
        return None                                              # "Methods put ..." page with a single LBO bar)
    mk_row = last_row + 2
    mk_lab, mk_val = ws.cell(row=mk_row, column=1).value, _num(ws.cell(row=mk_row, column=2).value)
    marker = {"label": re.sub(r"\s*\(\$m\)$", ", $m", re.sub(r"\s*\((?!\$m\)).*\)$", "", str(mk_lab))),
              "value": mk_val} if mk_lab and mk_val is not None else None
    prov = [bk.fact(f"{c}: {money(lo)} to {money(hi)}" + ("" if ev_mode else " per share"), f"{ws.title}!B{r}:C{r}")
            for c, lo, hi, r in zip(cats, lows, highs, rows)]
    lo, hi = min(lows), max(highs)
    wv = bk.name("weighted_value_per_share")
    if ev_mode:
        title = f"Methods put enterprise value at {money(lo)}-{money(hi)}"
        if marker:
            title += f"; the purchase price is {money(marker['value'])}"
    elif _num(wv) is not None:
        title = f"Methods put the shares at {fmt_value(lo, '$')}-{fmt_value(hi, '$')}; the weighted value is " \
                f"{fmt_value(wv, '$')}"
        prov.append(bk.fact(f"Weighted value per share: {fmt_value(wv, '$')}", "weighted_value_per_share"))
    else:
        title = f"Valuation methods bracket the shares at {fmt_value(lo, '$')} to {fmt_value(hi, '$')}"
    bullets = []
    if marker:
        prov.append(bk.fact(f"{marker['label']}: {fmt_value(marker['value'], '$')}", f"{ws.title}!B{mk_row}"))
        short = lambda c: re.sub(r"\s*\(.*?\)", "", c).strip()  # noqa: E731
        _low = lambda t: re.sub(r"[A-Za-z][\w'-]*", lambda m: m.group(0) if m.group(0).isupper() and len(m.group(0)) > 1 else m.group(0).lower(), t)  # noqa: E731  LBO stays LBO
        above = [short(c) for c, l_ in zip(cats, lows) if l_ > marker["value"]]
        below = [short(c) for c, h_ in zip(cats, highs) if h_ < marker["value"]]
        mlab, mval = marker["label"].lower(), money(marker["value"])
        mlab = re.sub(r"\s+at the entry multiple$", "", mlab)
        if len(above) == len(cats):
            bullets.append({"text": f"Every method sits above the {mlab} of {mval}"})
        elif len(below) == len(cats):
            bullets.append({"text": f"Every method sits below the {mlab} of {mval}"})
        else:
            if above:
                bullets.append({"text": f"Above the {mlab}: {_low(', '.join(above))}"})
            if below:
                bullets.append({"text": f"Below the {mlab}: {_low(', '.join(below))}"})
    widest = max(zip(cats, lows, highs), key=lambda t: t[2] - t[1])
    bullets.append({"text": f"Widest range: {widest[0]} ({money(widest[1])}-{money(widest[2])})"})
    basis = ("ranges are 25th-75th percentiles of the peers' multiples applied to the target's LTM figures, and the LBO price at the "
             "sponsor's hurdle IRRs; enterprise value, $m") if ev_mode else \
        "ranges are 25th-75th percentiles for multiples and the Gordon / exit-multiple pair for the DCF"
    return {"archetype": "football_field", "fixed": True, "title": title, "title_prov": prov[-1:],
            "chart": {"kind": "range", "categories": cats, "unit": "$", "decimals": 0 if ev_mode else 2,
                      "series": [{"name": "Low", "values": lows}, {"name": "High", "values": highs}],
                      "marker": marker, "highlight_categories": [c for c in cats if c.lower().startswith("weighted")]},
            "takeaway": {"text": ("Enterprise value by method, $m, low to high" if ev_mode else
                                  "Value per share by method, low to high")}, "bullets": bullets[:4],
            "source": {"text": f"{bk.src} ({ws.title} tab); {basis}", "prov": prov},
            **({"footnotes": [f"Not shown: {', '.join(dropped)}: the model's low case is zero or negative per share, "
                              "so it gives no range"]} if dropped else {})}


def comps(bk: Book, prefix: str = "comps_", kind: str = "Trading comparables", style: str = "benchmark",
          logos: dict | None = None) -> dict | None:
    med = bk.names.get(f"{prefix}ev_ebitda_median")
    if not med:
        return None
    ws = bk.v[med[0]]
    hit = None
    for r in range(1, ws.max_row + 1):
        if ws.cell(row=r, column=1).value in ("Company", "Announced"):
            hit = r
            break
    if hit is None:
        return None
    hr = hit
    rows = _table_rows(ws, hr)
    is_prec = prefix.startswith("prec")
    want = ([("Target", "Target"), ("Acquirer", "Acquirer"), ("Announced", "Date")] if is_prec else
            [("Company", "Company")])
    want += [("Enterprise value", "EV ($m)"), ("EV / Revenue", "EV / Revenue"), ("EV / EBITDA", "EV / EBITDA")]
    want += [("Premium", "Premium")] if is_prec else [("EBITDA margin", "EBITDA margin")]
    cols = [(lab, _col(ws, hr, key) or (1 if key == "Company" else None)) for key, lab in want]
    cols = [(lab, c) for lab, c in cols if c]
    fmt = lambda lab, v: (_x(v) if "EV /" in lab else _pct(v) if lab in ("EBITDA margin", "Premium") else  # noqa: E731
                          _usd(v) if lab.startswith("EV (") else str(v or ""))
    table_rows = [[fmt(lab, ws.cell(row=r, column=c).value) for lab, c in cols] for r in rows]
    stats = []
    for sk, sl in (("median", "Median"), ("p25", "25th percentile"), ("p75", "75th percentile")):
        row = [sl] + [""] * (len(cols) - 1)
        for i, (lab, c) in enumerate(cols):
            key = {"EV / Revenue": "ev_rev", "EV / EBITDA": "ev_ebitda", "EBITDA margin": "margin",
                   "Premium": "premium"}.get(lab)
            if key and i > 0:
                row[i] = fmt(lab, bk.name(f"{prefix}{key}_{sk}"))
        stats.append(row)
    m, p25, p75 = (bk.name(f"{prefix}ev_ebitda_{k}") for k in ("median", "p25", "p75"))
    if any(_num(v) is None for v in (m, p25, p75)):     # not recalculated: no statistics to show, no page
        return None
    what = "Precedent deals paid" if is_prec else "Peers are valued at"
    title = f"{what} a median {_x(m)} EV/EBITDA, with the middle half at {_x(p25)}-{_x(p75)}"
    prov = [bk.fact(f"{kind} EV/EBITDA median {_x(m)}, 25th percentile {_x(p25)}, 75th percentile {_x(p75)}",
                    f"{prefix}ev_ebitda_median / p25 / p75")]
    ev_i = next((i for i, (lab, _) in enumerate(cols) if lab == "EV / EBITDA"), None)
    bullets = []
    if ev_i is not None:
        pts = [(r[0], ws.cell(row=rr, column=cols[ev_i][1]).value) for r, rr in zip(table_rows, rows)]
        pts = [(nme, v) for nme, v in pts if _num(v) is not None]
        if len(pts) >= 2:
            hi_, lo_ = max(pts, key=lambda t: t[1]), min(pts, key=lambda t: t[1])
            bullets.append({"text": f"Highest: {hi_[0]} at {_x(hi_[1])}; lowest: {lo_[0]} at {_x(lo_[1])}"})
        bullets.append({"text": f"The 25th-75th percentile range ({_x(p25)}-{_x(p75)}) sets the valuation range"})
        mr, mm = bk.name(f"{prefix}ev_rev_median"), bk.name(f"{prefix}{'premium' if is_prec else 'margin'}_median")
        if _num(mr) is not None and _num(mm) is not None:
            bullets.append({"text": f"Median EV / Revenue of {_x(mr)}; median "
                                    f"{'premium to the unaffected price' if is_prec else 'EBITDA margin'} of {_pct(mm)}"})
    nm = sum(1 for r in table_rows for v in r if v == "NM")
    if nm:
        bullets.append({"text": "Loss-making rows show NM and drop out of the statistics"})
    notes = ["NM: not meaningful (negative or zero denominator, or above 100x); excluded from the statistics"] if nm else []
    first = len(table_rows)
    if style == "benchmark":                            # peers lined up, one panel per multiple, median lines
        def raw(lab):
            c = dict(cols).get(lab)
            return [(_num(ws.cell(row=r, column=c).value) if c else None) for r in rows]
        if is_prec:
            yr = dict(cols).get("Date")
            tg = [ws.cell(row=r, column=dict(cols)['Target']).value for r in rows]
            aq = [ws.cell(row=r, column=dict(cols)['Acquirer']).value for r in rows]
            names = [f"{t} ({str(ws.cell(row=r, column=yr).value)[:4]})" if yr else str(t) for t, r in zip(tg, rows)]
            # "Target (Acquirer, year)" ran to three lines in the label column; the buyers go in a footnote
            acq_note = "Acquirers: " + "; ".join(f"{t}: {a}" for t, a in zip(tg, aq))
            spec = [("EV / EBITDA", "ev_ebitda", "x"), ("EV / Revenue", "ev_rev", "x"), ("Premium", "premium", "%")]
        else:
            names = [str(ws.cell(row=r, column=1).value) for r in rows]
            spec = [("EV / EBITDA", "ev_ebitda", "x"), ("EV / Revenue", "ev_rev", "x"), ("EBITDA margin", "margin", "%")]
        panels = []
        for lab, key, unit in spec:
            vals = raw(lab)
            k_ = 100.0 if unit == "%" else 1.0
            st = {q: _num(bk.name(f"{prefix}{key}_{q}")) for q in ("median", "p25", "p75")}
            panels.append({"title": {"Premium": "Premium paid (%)", "EBITDA margin": "EBITDA margin (%)"}.get(
                lab, f"{lab} (x)"), "unit": unit, "decimals": 1,
                "values": [None if v is None else v * k_ for v in vals],
                **{q: (None if v is None else v * k_) for q, v in st.items()}})
        bullets = [b for b in bullets if not b["text"].startswith("Loss-making")]
        if nm:
            bullets.append({"text": "NM: not meaningful (negative, or above 100x); the company drops out of that median"})
        src_txt = bk.sources(ws, hr)
        if "SEC XBRL" in src_txt:                       # filed figures: one line for the method, the rows in the model
            day = sorted({d for r in rows for d in re.findall(r"close (\d{4}-\d{2}-\d{2})",
                                                               str(ws.cell(row=r, column=ws.max_column).value or ""))}
                         or set(re.findall(r"close (\d{4}-\d{2}-\d{2})", src_txt)))[-1:]
            src_txt = ("Company filings (SEC XBRL): revenue and adj. EBITDA (operating income + D&A + stock comp) for the "
                       "last twelve months where the 10-Qs give it, else the latest fiscal year; debt, cash and "
                       "short-term investments at the latest balance sheet; share "
                       "prices at close" + (f" on {day[0]}" if day else "")
                       + f"; {bk.src} ({ws.title} tab, source by row)")
        ill = ["Peer figures are illustrative placeholders, not market data: replace them from filings and current "
               "prices before this page is shared"] if "illustrative" in src_txt.lower() else []
        return {"archetype": "benchmark", "fixed": True, "title": title, "title_prov": prov,
                "benchmark": {"companies": names, "panels": panels, "logos": logos or {}},
                **({"footnotes": ([acq_note] if is_prec else []) + ill} if is_prec or ill else {}),
                "takeaway": {"text": "Dashed line: median; dotted lines: 25th and 75th percentiles"},
                "bullets": bullets[:4], "source": {"text": src_txt or f"{bk.src} ({ws.title} tab)",
                                                   "prov": prov}}
    return {"archetype": "table_focus", "fixed": True, "title": title, "title_prov": prov,
            "bullets": bullets,
            "table": {"columns": [lab for lab, _ in cols], "rows": table_rows + stats,
                      "highlight_rows": [first], "italic_rows": [first + 1, first + 2]},
            "source": {"text": bk.sources(ws, hr) or f"{bk.src} ({ws.title} tab)", "prov": prov},
            "footnotes": notes}


def dcf_outputs(bk: Book, prefix: str = "dcf_") -> dict | None:
    ps = bk.name(f"{prefix}per_share")
    if _num(ps) is None:
        return None
    g = {k: bk.name(f"{prefix}{k}") for k in ("wacc", "ev", "ev_exit", "tv_share", "equity", "per_share_exit")}
    loc = bk.names.get(f"{prefix}per_share")
    ws = bk.v[loc[0]]
    lab = {}
    raw = {}
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=1).value
        if isinstance(v, str) and v not in raw:
            raw[v] = _num(ws.cell(row=r, column=2).value)
    canon = ["Sum of PV of free cash flow ($m)", "PV of terminal value ($m)", "Enterprise value ($m)",
             "Less: total debt ($m)", "Plus: cash ($m)", "Less: minorities and preferred ($m)", "Equity value ($m)",
             "Diluted shares (m)", "Value per share ($)", "Value per share, exit multiple ($)",
             "Implied exit multiple from Gordon value (x)"]
    stem = lambda s: re.sub(r"\s*\(.*$|,.*$", "", s).strip().lower()  # noqa: E731  labels carry years, units, notes
    for c in canon:                                  # "Sum of PV of free cash flow, 2027E-2031E ($m)" is the same row
        hit = next((k for k in raw if k == c), None) or next((k for k in raw if stem(k) == stem(c)), None)
        if hit is not None:
            lab[c] = raw[hit]
    lab.update({k: v for k, v in raw.items() if k not in lab})
    for c, nm in (("Sum of PV of free cash flow ($m)", "sum_pv"), ("PV of terminal value ($m)", "pv_tv")):
        if lab.get(c) is None and _num(bk.name(f"{prefix}{nm}")) is not None:
            lab[c] = _num(bk.name(f"{prefix}{nm}"))   # the named output when the label differs
    steps = [("Sum of PV of free cash flow ($m)", "PV of free cash flow"), ("PV of terminal value ($m)",
             "PV of terminal value"), ("Less: total debt ($m)", "Debt"), ("Plus: cash ($m)", "Cash")]
    steps += [(k, re.sub(r"\s*\([^()]*\)\s*$", "", k.split(": ", 1)[1]).capitalize()) for k in lab
              if k.startswith(("Less: minorit", "Less: preferred", "Less: lease", "Less: unfunded", "Less: other non-current", "Plus: equity inv"))
              and abs(_num(lab.get(k)) or 0) > 1e-9]          # a zero claim is a "+0" bar a reader asks about
    cats = [c_ for k, c_ in steps if lab.get(k) is not None] + ["Equity value"]
    vals = [lab[k] for k, _ in steps if lab.get(k) is not None] + [lab.get("Equity value ($m)")]
    wacc = f"{_a(_pct(g['wacc']))} {_pct(g['wacc'])} WACC"
    prov = [bk.fact(f"DCF value per share {fmt_value(ps, '$')} (Gordon growth) and "
                    f"{fmt_value(_num(g['per_share_exit']), '$')} (exit multiple) at {wacc}; "
                    f"terminal value {_pct(g['tv_share'])} of EV", f"{prefix}per_share, {prefix}per_share_exit")]
    if None in vals:
        return None
    if abs(sum(vals[:-1]) - vals[-1]) > max(1.0, 0.01 * abs(vals[-1])):
        return None                                  # a bridge that does not add up is never drawn
    return {"archetype": "waterfall_bridge", "fixed": True,
            "title": f"The DCF puts the shares at {fmt_value(ps, '$')} at {wacc}",
            "title_prov": prov,
            "chart": {"kind": "waterfall", "categories": cats, "unit": "", "decimals": 0,
                      "series": [{"name": "$m", "values": vals}]},
            "subtitle": "From discounted cash flows to equity value, $m",
            "takeaway": {"text": f"{fmt_value(ps, '$')} per share on {_usd(lab.get('Diluted shares (m)'), 1)}m diluted shares"},
            "bullets": [{"text": f"Terminal value is {_pct(g['tv_share'])} of enterprise value"},
                        {"text": f"Exit-multiple cross-check: {fmt_value(_num(g['per_share_exit']), '$')} per share"},
                        {"text": f"WACC {_pct(g['wacc'])}; free cash flow from the integrated statements"}],
            "source": {"text": f"{bk.src} (DCF tab)", "prov": prov}}


def _sens_takeaway(vals, axis: str) -> dict:
    """The so-what of a 5x5 value grid (WACC down, the other driver across, base case in the centre): which driver
    moves the value more, in $ a share. The heat map's legend is a footnote, never the takeaway."""
    try:
        col = [r[2] for r in vals if r[2] is not None]
        row = [x for x in vals[2] if x is not None]
        w, o = max(col) - min(col), max(row) - min(row)
    except (IndexError, TypeError, ValueError):
        return {"text": "Value per share around the base case"}
    (lead, big), (other, small) = sorted((("WACC", w), (axis, o)), key=lambda t: -t[1])
    only = " only" if small < 0.5 * big else ""
    return {"text": f"{lead[:1].upper() + lead[1:]} moves the value {fmt_value(big, '$')} a share across the grid; "
                    f"{other}{only} {fmt_value(small, '$')}"}


_HEAT_NOTE = "Heat map around the base case (boxed): blue is above it, grey below, darker is further from it"


def dcf_sensitivity(bk: Book, prefix: str = "dcf_") -> dict | None:
    """The DCF sensitivity: value per share across WACC and terminal growth, and across WACC and the exit multiple
    when the model has that grid too. Two grids sit side by side under their own headings, each with its axis named
    over its columns (a banker's sensitivity page), never one stacked under the other as one table."""
    hit = bk.find("WACC (%) \\ terminal growth (%)")
    ps = bk.name(f"{prefix}per_share")
    if not hit or _num(ps) is None:
        return None
    ws, gr, _ = hit
    cols = ["WACC"] + [_pct(ws.cell(row=gr, column=c).value) for c in range(2, 7)]
    vals = [[_num(ws.cell(row=r, column=c).value) for c in range(2, 7)] for r in range(gr + 1, gr + 6)]
    rows = [[_pct(ws.cell(row=gr + 1 + i, column=1).value)] + [fmt_value(v, "$") if v is not None else "NM"
                                                                for v in vals[i]] for i in range(5)]
    flat = [v for row in vals for v in row if v is not None]
    lo, hi = min(flat), max(flat)
    prov = [bk.fact(f"DCF sensitivity: {fmt_value(lo, '$')} to {fmt_value(hi, '$')} per share across WACC and "
                    "terminal growth", f"{ws.title}!B{gr + 1}:F{gr + 5}")]
    grow = {"columns": cols, "rows": rows, "keep_table": True, "groups": [{"label": "Terminal growth rate", "span": 5}],
            "heat_grid": [{"rows": list(range(5)), "center": ps, "base": [2, 3]}]}
    page = {"fixed": True, "title": f"Value per share runs {fmt_value(lo, '$')}-{fmt_value(hi, '$')} across WACC and growth",
            "title_prov": prov,
            "takeaway": _sens_takeaway(vals, "terminal growth"), "footnotes": [_HEAT_NOTE],
            "bullets": [{"text": f"Base case in the centre: {fmt_value(vals[2][2], '$')}"},
                        {"text": f"Highest WACC and lowest growth: {fmt_value(vals[4][0], '$')}"},
                        {"text": f"Lowest WACC and highest growth: {fmt_value(vals[0][4], '$')}"}],
            "source": {"text": f"{bk.src} (DCF tab sensitivity grid)", "prov": prov}}
    xh = bk.find("WACC (%) \\ exit multiple (x)")
    if not xh:
        return {"archetype": "table_focus", "table": grow, **page}
    wx, xr, _ = xh
    xrows = [[_pct(wx.cell(row=r, column=1).value)] +
             [fmt_value(_num(wx.cell(row=r, column=c).value), "$") if _num(wx.cell(row=r, column=c).value)
              is not None else "NM" for c in range(2, 7)] for r in range(xr + 1, xr + 6)]
    exit_ = {"columns": ["WACC"] + [_x(wx.cell(row=xr, column=c).value) for c in range(2, 7)], "rows": xrows,
             "keep_table": True, "groups": [{"label": "Exit EV / EBITDA multiple", "span": 5}],
             "heat_grid": [{"rows": list(range(5)), "center": _num(bk.name(f"{prefix}per_share_exit")), "base": [2, 3]}]}
    return {"archetype": "grid", "layout": "halves", "look": "editorial",
            "parts": [{"type": "table", "heading": "Perpetuity growth method, $ per share", "table": grow},
                      {"type": "table", "heading": "Exit multiple method, $ per share", "table": exit_}], **page}


# ---- the DCF the way a banker shows it (MD rubric J5): the UFCF build, the WACC build, terminal value both ways ----
def _stem(s: str) -> str:
    """A label without its trailing unit notes: "Tax on EBIT ($m, negative; none on losses)" -> "tax on ebit",
    "(Increase) / decrease in working capital ($m)" -> "(increase) / decrease in working capital"."""
    t = str(s).strip()
    while True:
        u = re.sub(r"\s*\([^()]*\)\s*$", "", t)
        if u == t:
            break
        t = u
    return t.lower()


def _dcf_rows(bk: Book, prefix: str = "dcf_"):
    """(values sheet, formula sheet, {label stem: row}, header row, currency) of the DCF tab, or None."""
    loc = bk.names.get(f"{prefix}per_share")
    if not loc or loc[0] not in bk.v.sheetnames:
        return None
    ws, wf = bk.v[loc[0]], bk.f[loc[0]]
    rows, hdr, cur = {}, None, "$"
    for r in range(1, ws.max_row + 1):
        lab = ws.cell(row=r, column=1).value
        if not isinstance(lab, str):
            continue
        if lab == "Line item" and hdr is None:
            hdr = r
        m = re.search(r"\(([A-Z]{3}) m\b", lab)
        if m:
            cur = "$" if m.group(1) == "USD" else m.group(1)
        rows.setdefault(_stem(lab), r)
    return (ws, wf, rows, hdr, cur) if hdr else None


def _row(rows: dict, key: str):
    """The row whose label stem is key, or starts with it followed by a unit or a colon ("terminal wacc (%): ...")."""
    if key in rows:
        return rows[key]
    return next((r for st, r in rows.items() if st.startswith((key + " (", key + ":", key + ","))), None)


def _money(v, cur: str, d: int = 0) -> str:
    cur = "$" if cur in ("USD", "US$") else cur
    v = _num(v)
    if v is None:
        return "NM"
    body = f"{abs(v):,.{d}f}"
    body = ("$" + body) if cur == "$" else f"{cur} {body}"
    return f"({body})" if v < 0 else body


def _per_share(v, cur):
    return _money(v, cur, 2)


def dcf_fcf_build(bk: Book, prefix: str = "dcf_") -> dict | list | None:
    """The forecast an MD reads first: revenue (and its drivers) to unlevered free cash flow, year by year."""
    got = _dcf_rows(bk, prefix)
    if not got:
        return None
    ws, wf, rows, hdr, cur = got
    years = []
    for c in range(2, ws.max_column + 1):
        y = ws.cell(row=hdr, column=c).value
        if y in (None, "") or not re.search(r"(19|20)\d\d", str(y)):
            if years:
                break
            continue
        years.append((c, str(y)))
    if len(years) < 2:
        return None
    unit = "$m" if cur == "$" else f"{cur} m"   # noqa: F841 - also the subtitle
    want = []
    rev_r = rows.get("revenue")
    for st, r in sorted(rows.items(), key=lambda kv: kv[1]):      # the drivers above revenue, in their order
        if rev_r and hdr < r < rev_r and st not in ("period", "forecast year", "revenue growth") and \
                not st.startswith(("revenue growth", "period")):
            lab = ws.cell(row=r, column=1).value
            want.append((st, r, "pct" if "growth" in st else "num",
                         re.sub(r"\s*\((?:%|x)\)$", "", re.sub(r"\s*\([^()]*\)(?=:)", "", lab)).strip()))
    for st, short, kind in (("revenue", "Revenue", "m"), ("revenue growth", "Growth", "pct"),
                            ("revenue growth (%)", "Growth", "pct"), ("ebitda", "EBITDA", "m"),
                            ("ebitda margin", "EBITDA margin", "pct"),
                            ("depreciation and amortisation", "D&A", "m"), ("tax on ebit", "Tax on EBIT", "m"),
                            ("capex", "Capex", "m"), ("capital expenditure", "Capex", "m"),
                            ("investment in working capital", "Change in working capital", "m"),
                            ("(increase) / decrease in working capital", "Change in working capital", "m"),
                            ("unlevered free cash flow", "Unlevered free cash flow", "m"),
                            ("discount factor", "Discount factor", "df"),
                            ("pv of free cash flow", "PV of free cash flow", "m")):
        r_ = rows.get(st) or (_row(rows, st) if st not in ("revenue", "ebitda") else None)
        if r_ and all(r_ != w[1] for w in want) and all(short != w[3] for w in want):
            want.append((st, r_, kind, short))
    if not any(w[3] == "Unlevered free cash flow" for w in want):
        return None
    table = []
    for st, r, kind, short in want:
        vals = [ws.cell(row=r, column=c).value for c, _ in years]
        fmtd = [_pct(v) if kind == "pct" else (f"{_num(v):.3f}" if kind == "df" and _num(v) is not None else
                ("" if _num(v) is None else (_usd(v) if kind == "m" else f"{_num(v):,.2f}"))) for v in vals]
        table.append([short] + fmtd)
    fr = rows["unlevered free cash flow"]
    f0, f1 = _num(ws.cell(row=fr, column=years[0][0]).value), _num(ws.cell(row=fr, column=years[-1][0]).value)
    mr = rows.get("ebitda margin")
    m0 = _num(ws.cell(row=mr, column=years[0][0]).value) if mr else None
    m1 = _num(ws.cell(row=mr, column=years[-1][0]).value) if mr else None
    title = (f"Unlevered free cash flow rises from {_money(f0, cur)}m to {_money(f1, cur)}m by {years[-1][1]}"
             if f0 is not None and f1 is not None and f1 > f0 else
             f"Unlevered free cash flow of {_money(f0, cur)}m to {_money(f1, cur)}m a year over the forecast")
    if m0 is not None and m1 is not None and abs(m1 - m0) >= 0.005:
        title += f" as the EBITDA margin moves from {_pct(m0)} to {_pct(m1)}"
    prov = [bk.fact(f"Unlevered free cash flow {_money(f0, cur)}m in {years[0][1]} and {_money(f1, cur)}m in "
                    f"{years[-1][1]}", f"{ws.title}!A{fr}")]
    src = {"text": f"{bk.src} ({ws.title} tab); historical base from company filings", "prov": prov}
    formula = "UFCF = EBITDA - tax on EBIT - capex - change in working capital; mid-year discounting"
    fcf = [_num(ws.cell(row=fr, column=c).value) for c, _ in years]
    mar = [_num(ws.cell(row=mr, column=c).value) for c, _ in years] if mr else []
    ylab = [y for _, y in years]
    if None not in fcf and mar and None not in mar and len(years) >= 3:
        # 0.0.40: the title is a trend, so the exhibit draws it: free cash flow and the margin behind it, each with
        # its change from the first year to the last; the drivers in words under them (the full build was a 16-row
        # table that hid the point)
        notes = [formula]
        rv = rows.get("revenue")
        cx = rows.get("capex") or rows.get("capital expenditure")
        r0, r1 = ((_num(ws.cell(row=rv, column=years[0][0]).value), _num(ws.cell(row=rv, column=years[-1][0]).value))
                  if rv else (None, None))
        c0, c1 = ((_num(ws.cell(row=cx, column=years[0][0]).value), _num(ws.cell(row=cx, column=years[-1][0]).value))
                  if cx else (None, None))
        drv = []
        if r0 is not None and r1 is not None:
            drv.append(f"revenue {_money(r0, cur)}m to {_money(r1, cur)}m")
        if c0 is not None and c1 is not None:
            drv.append(f"capex {_money(abs(c0), cur)}m to {_money(abs(c1), cur)}m")
        if drv:
            notes.insert(0, f"{ylab[0]} to {ylab[-1]}: " + "; ".join(drv))
        parts = [{"type": "chart", "heading": f"Unlevered free cash flow, {unit}",
                  "chart": {"kind": "column", "categories": ylab, "unit": "", "decimals": 0,
                            "series": [{"name": "Unlevered free cash flow", "values": [round(v) for v in fcf]}],
                            "delta": {"from": ylab[0], "to": ylab[-1], "format": "pct",
                                      "label": f"{(fcf[-1] / fcf[0] - 1) * 100:+.0f}%".replace("-", "\u2212")
                                      if fcf[0] else ""},
                            "highlight_categories": [ylab[-1]]}},
                 {"type": "chart", "heading": "EBITDA margin, %",
                  "chart": {"kind": "line", "categories": ylab, "unit": "%", "decimals": 1,
                            "series": [{"name": "EBITDA margin", "values": [round(v * 100, 1) for v in mar]}]}}]
        chart_page = {"archetype": "grid", "fixed": True, "layout": "halves", "title": title, "title_prov": prov,
                      "parts": parts, "footnotes": notes, "source": src}
    else:
        chart_page = None
    build = {"archetype": "table_focus", "fixed": True, "title": title, "title_prov": prov,
            "subtitle": f"Revenue build to unlevered free cash flow, {unit}",
            "table": {"columns": [unit] + [y for _, y in years], "rows": table,
                      "highlight_rows": [i for i, w in enumerate(want) if w[3] == "Unlevered free cash flow"]},
            "takeaway": {"text": formula}, "source": src}
    if chart_page:                                   # the trend on its own page, the full build behind it: the
        build["title"] = "The free cash flow build, from revenue to unlevered free cash flow"   # committee checks
        return [chart_page, build]                   # each line of the build (the test of a DCF deck)
    return build


def _input_source(bk: Book, name: str) -> str:
    loc = bk.names.get(name.lower())
    if not loc or loc[0] not in bk.f.sheetnames:
        return ""
    ws = bk.f[loc[0]]
    r = int(re.sub(r"\D", "", loc[1]) or 0)
    col = None
    for hr in range(r - 1, 0, -1):                            # the table's own Source column (assumption book: C;
        for c in range(1, min(ws.max_column, 12) + 1):        # scenario book: after the cases)
            v = ws.cell(row=hr, column=c).value
            if isinstance(v, str) and v.strip().lower().startswith("source"):
                col = c
                break
        if col:
            break
    v = ws.cell(row=r, column=col or 3).value
    return v.strip()[:70] if isinstance(v, str) and v.strip() and not v.startswith("=") else ""


def dcf_wacc_build(bk: Book, prefix: str = "dcf_") -> dict | None:
    got = _dcf_rows(bk, prefix)
    if not got:
        return None
    ws, wf, rows, hdr, cur = got
    spec = [("risk-free rate", "Risk-free rate", "pct", "risk_free"),
            ("unlevered beta", "Unlevered beta", "x2", "beta_unlevered"),
            ("target debt / total capital", "Debt / total capital", "pct", "debt_weight"),
            ("relevered beta", "Relevered beta", "x2", ""),
            ("equity risk premium", "Equity risk premium", "pct", "equity_risk_premium"),
            ("size premium", "Size premium", "pct", "size_premium"),
            ("cost of equity", "Cost of equity (CAPM)", "pct", ""),
            ("pre-tax cost of debt", "Pre-tax cost of debt", "pct", "cost_of_debt"),
            ("after-tax cost of debt", "After-tax cost of debt", "pct", ""),
            ("wacc", "WACC", "pct", ""),
            ("terminal wacc", "Terminal WACC", "pct", "")]
    table, hl = [], []
    for st, short, kind, nm in spec:
        r = _row(rows, st)
        if r is None:
            continue
        v = _num(ws.cell(row=r, column=2).value)
        src = _input_source(bk, nm) if nm else "Calculated"
        table.append([short, _pct(v) if kind == "pct" else (f"{v:.2f}" if v is not None else "NM"), src])
        if short == "WACC":
            hl.append(len(table) - 1)
    if len(table) < 6 or not hl:
        return None
    w = bk.name(f"{prefix}wacc")
    ke, bl = (_num(ws.cell(row=_row(rows, k), column=2).value) if _row(rows, k) else None
              for k in ("cost of equity", "relevered beta"))
    title = f"{_a(_pct(w)).capitalize()} {_pct(w)} WACC: {_pct(ke)} cost of equity on a relevered beta of " \
            f"{bl:.2f}" if ke is not None and bl is not None else f"The DCF discounts at {_a(_pct(w))} {_pct(w)} WACC"
    prov = [bk.fact(f"WACC {_pct(w)}, cost of equity {_pct(ke)}", f"{ws.title}!B{_row(rows, 'wacc')}")]
    rf = _num(ws.cell(row=_row(rows, "risk-free rate"), column=2).value) if _row(rows, "risk-free rate") else None
    kd = _num(ws.cell(row=_row(rows, "after-tax cost of debt"), column=2).value) \
        if _row(rows, "after-tax cost of debt") else None
    dw = _num(ws.cell(row=_row(rows, "target debt / total capital"), column=2).value) \
        if _row(rows, "target debt / total capital") else None
    parts = []
    if None not in (rf, ke, kd, dw, w):
        # cost of equity built up, then the blend with debt: each step in percentage points, summing to the WACC
        cats = ["Risk-free", "Beta x ERP", "Cost of equity", "Debt blend", "WACC"]
        vals = [round(rf * 100, 2), round((ke - rf) * 100, 2), None, round((w - ke) * 100, 2), None]
        parts.append({"type": "chart", "heading": "From the risk-free rate to the WACC, %",
                      "chart": {"kind": "waterfall", "categories": cats, "unit": "%", "decimals": 1,
                                "series": [{"name": "%", "values": [vals[0], vals[1], round(ke * 100, 2), vals[3],
                                                                    round(w * 100, 2)]}]}})
    parts.append({"type": "table", "heading": "WACC build-up and sources",
                  "table": {"columns": ["Component", "Value", "Source"], "rows": table, "highlight_rows": hl}})
    return {"archetype": "grid", "fixed": True, "layout": "halves" if len(parts) == 2 else "full",
            "title": title, "title_prov": prov, "parts": parts,
            "footnotes": ["Beta relevered at the target capital structure; cost of debt after tax"],
            "source": {"text": f"{bk.src} ({ws.title} tab, WACC build-up; sources as listed)", "prov": prov}}


def dcf_terminal(bk: Book, prefix: str = "dcf_") -> dict | None:
    got = _dcf_rows(bk, prefix)
    if not got:
        return None
    ws, wf, rows, hdr, cur = got
    val = lambda st: _num(ws.cell(row=_row(rows, st), column=2).value) if _row(rows, st) else None  # noqa: E731
    tv_g = next((val(st) for st in rows if st.startswith("terminal value") and ("gordon" in st or "value driver" in st)),
                None)
    tv_x = next((val(st) for st in rows if st.startswith("terminal value") and "exit" in st), None)
    ev, evx = _num(bk.name(f"{prefix}ev")), _num(bk.name(f"{prefix}ev_exit"))
    ps, psx = _num(bk.name(f"{prefix}per_share")), _num(bk.name(f"{prefix}per_share_exit"))
    if None in (ev, evx, ps, psx):
        return None
    im, ig, g = val("implied exit multiple from gordon value"), val("implied growth from exit-multiple value"), \
        val("terminal growth rate")
    em = val("exit multiple")
    rr_ = _row(rows, "reading the gap between the two terminal values")
    read = ws.cell(row=rr_, column=2).value if rr_ else ""
    tvs = _num(bk.name(f"{prefix}tv_share"))
    table = [["Terminal value", _usd(tv_g), _usd(tv_x)],
             ["Enterprise value", _usd(ev), _usd(evx)],
             [f"Value per share", _per_share(ps, cur), _per_share(psx, cur)],
             ["Key input", f"{_pct(g)} growth", f"{_x(em)} EV / EBITDA"],
             ["Cross-check", f"implies {_x(im)} EBITDA", f"implies {_pct(ig)} growth"]]
    spv = val("sum of pv of free cash flow")
    if tvs is not None and spv is not None and evx:
        table.append(["Terminal value share of EV", _pct(tvs), _pct((evx - spv) / evx)])
    gap = evx / ev - 1 if ev else 0
    title = (f"Both terminal values put the shares at {_per_share(min(ps, psx), cur)}-{_per_share(max(ps, psx), cur)}"
             if abs(gap) <= 0.25 else
             f"The exit multiple values the business {abs(gap):.0%} {'above' if gap > 0 else 'below'} the "
             f"Gordon growth method")
    prov = [bk.fact(f"Gordon growth {_per_share(ps, cur)} vs exit multiple {_per_share(psx, cur)} per share; "
                    f"implied multiple {_x(im)}, implied growth {_pct(ig)}", f"{ws.title} terminal value rows")]
    return {"archetype": "table_focus", "fixed": True, "title": title, "title_prov": prov,
            "subtitle": f"Terminal value by both methods, {'$m' if cur == '$' else cur + ' m'} unless stated",
            "table": {"columns": ["", "Gordon growth", "Exit multiple"], "rows": table, "highlight_rows": [2]},
            "takeaway": {"text": str(read)[:200] if isinstance(read, str) and read else
                         "Each method cross-checked by what it implies for the other"},
            "source": {"text": f"{bk.src} ({ws.title} tab, terminal value and cross-check)", "prov": prov}}


SUMMARY_LINES = [("Revenue ($m)", "Revenue", "usd"), ("Revenue growth (%)", "Growth", "pct"),
                 ("Gross margin (%)", "Gross margin", "pct"), ("EBITDA ($m)", "EBITDA", "usd"),
                 ("EBITDA margin (%)", "EBITDA margin", "pct"), ("Net income ($m)", "Net income", "usd"),
                 ("Cash from operating activities ($m)", "Operating cash flow", "usd"),
                 ("Capital expenditure ($m, negative)", "Capex", "usd"), ("Dividends paid ($m, negative)", "Dividends",
                                                                           "usd"),
                 ("Cash ($m)", "Cash", "usd"), ("Term debt ($m)", "Term debt", "usd"),
                 ("Total assets", "Total assets", "usd"), ("Total equity", "Total equity", "usd")]


def financial_summary(bk: Book, sheet: str = "Model") -> dict | None:
    if sheet not in bk.v.sheetnames:
        return None
    ws = bk.v[sheet]
    hdr = next((r for r in range(1, 12) if ws.cell(row=r, column=1).value == "Line item"), None)
    if hdr is None:
        return None
    years = [ws.cell(row=hdr, column=c).value for c in range(2, ws.max_column + 1)]
    years = [y for y in years if y]
    where = {}
    for r in range(hdr + 1, ws.max_row + 1):
        lab = ws.cell(row=r, column=1).value
        if isinstance(lab, str) and lab not in where:
            where[lab] = r
    rows = []
    for lab, short, kind in SUMMARY_LINES:
        r = where.get(lab)
        if r is None:
            continue
        vals = [ws.cell(row=r, column=c).value for c in range(2, 2 + len(years))]
        rows.append([short] + [("n/a" if _num(v) is None else _pct(v) if kind == "pct" else _usd(v)) for v in vals])
    if len(rows) < 3:
        return None
    rr, er = where.get("Revenue ($m)"), where.get("EBITDA ($m)")
    first_f = 3                                                # column C: first forecast year
    last = 1 + len(years)
    r0, r1 = _num(ws.cell(row=rr, column=2).value), _num(ws.cell(row=rr, column=last).value)
    n = len(years) - 1
    cagr = (r1 / r0) ** (1 / n) - 1 if r0 and r1 and r0 > 0 and n > 0 else None
    _m0, _m1 = _num(ws.cell(row=er, column=first_f).value), _num(ws.cell(row=er, column=last).value)
    prov = [bk.fact(f"Revenue grows from ${_usd(r0)}m ({years[0]}) to ${_usd(r1)}m ({years[-1]}), "
                    f"{_pct(cagr)} a year", f"{sheet} revenue row")]
    title = f"Revenue compounds {_pct(cagr)} a year to ${_usd(r1)}m by {years[-1]}" if cagr is not None else \
        "The integrated model in summary"
    bullets = [{"text": f"Revenue reaches ${_usd(r1)}m in {years[-1]}, from ${_usd(r0)}m in {years[0]}"}]
    mr = where.get("EBITDA margin (%)")
    if mr:
        a, b = _num(ws.cell(row=mr, column=first_f).value), _num(ws.cell(row=mr, column=last).value)
        if a is not None and b is not None:
            bullets.append({"text": f"EBITDA margin held at {_pct(a)}" if _pct(a) == _pct(b) else
                            f"EBITDA margin moves from {_pct(a)} to {_pct(b)}"})
    for lab, txt in (("Cash ($m)", "Cash"), ("Term debt ($m)", "Term debt")):
        r = where.get(lab)
        if r:
            a, b = _num(ws.cell(row=r, column=2).value), _num(ws.cell(row=r, column=last).value)
            if a is not None and b is not None:
                bullets.append({"text": f"{txt} goes from ${_usd(a)}m to ${_usd(b)}m"})
    keyl = ("Revenue", "Growth", "EBITDA", "EBITDA margin", "Net income", "Operating cash flow")
    rev = [_num(ws.cell(row=where["Revenue ($m)"], column=c).value) for c in range(2, 2 + len(years))]
    ebd = [_num(ws.cell(row=where["EBITDA ($m)"], column=c).value) for c in range(2, 2 + len(years))] \
        if "EBITDA ($m)" in where else []
    yrs, rv, eb = zip(*[(str(y), a, b) for y, a, b in zip(years, rev, ebd or [None] * len(years))
                        if a is not None and b is not None]) if ebd else ([], [], [])
    parts = []
    if len(yrs) >= 3:
        parts.append({"type": "chart", "heading": "Revenue and EBITDA, $m",
                      "chart": {"kind": "column", "categories": list(yrs), "unit": "", "decimals": 0,
                                "series": [{"name": "Revenue", "values": [round(v) for v in rv]},
                                           {"name": "EBITDA", "values": [round(v) for v in eb]}]}})
    parts.append({"type": "table", "heading": "Key lines, $m",
                  "table": {"columns": ["$m"] + [str(y) for y in years], "rows": [r_ for r_ in rows if r_[0] in keyl]}})
    return {"archetype": "grid", "fixed": True, "layout": "halves_v" if len(parts) == 2 else "full",
            "title": title, "title_prov": prov, "parts": parts,
            "footnotes": [b["text"] for b in bullets],
            "source": {"text": (f"{bk.src} ({sheet} tab: integrated income statement, balance sheet and cash flow); "
                                "historical year from company filings") if "Net income ($m)" in where else
                       f"{bk.src} ({sheet} tab: operating forecast); LTM column from the stated inputs",
                       "prov": prov}}


def scenario_chart(bk: Book) -> dict | None:
    hit = bk.find("Case")
    if not hit:
        return None
    ws, hr, _ = hit
    rows = _table_rows(ws, hr, stop=("Selected case in the live model",))
    vals = {ws.cell(row=r, column=1).value: _num(ws.cell(row=r, column=6).value) for r in rows}
    b, u, d = vals.get("Base case"), vals.get("Bull case"), vals.get("Bear case")
    if None in (b, u, d):
        return None
    prov = [bk.fact(f"Value per share: bear {fmt_value(d, '$')}, base {fmt_value(b, '$')}, bull {fmt_value(u, '$')}",
                    f"{ws.title} scenario table")]
    return {"archetype": "bar_takeaway", "fixed": True,
            "title": f"Cases span {fmt_value(d, '$')} to {fmt_value(u, '$')} per share around a "
                     f"{fmt_value(b, '$')} base", "title_prov": prov,
            "chart": {"kind": "column", "categories": ["Bear case", "Base case", "Bull case"], "unit": "",
                      "decimals": 2, "series": [{"name": "Value per share ($)", "values": [d, b, u]}],
                      "highlight_categories": ["Base case"]},
            "takeaway": {"text": "DCF value per share by case ($)"},
            "bullets": [{"text": f"The bull case adds {fmt_value(u - b, '$')} per share to the base"},
                        {"text": f"The bear case takes {fmt_value(b - d, '$')} off it"},
                        {"text": "Each case moves every driver to the end of its evidenced range"}],
            "source": {"text": f"{bk.src} (pinned Base / Bull / Bear case tabs)", "prov": prov}}


def weighting_table(bk: Book) -> dict | None:
    hit = bk.find("Weight used (%)")
    if not hit:
        return None
    ws, hr, _ = hit
    rows = _table_rows(ws, hr, stop=("Total",))
    out = []
    for r in rows:
        out.append([str(ws.cell(row=r, column=1).value), fmt_value(_num(ws.cell(row=r, column=2).value), "$"),
                    fmt_value(_num(ws.cell(row=r, column=3).value), "$"), _pct(ws.cell(row=r, column=11).value),
                    _pct(ws.cell(row=r, column=12).value)])
    wv = bk.name("weighted_value_per_share")
    if _num(wv) is None or len(out) < 2:
        return None
    lead = max(rows, key=lambda r: _num(ws.cell(row=r, column=12).value) or 0)
    prov = [bk.fact(f"Weighted value per share {fmt_value(wv, '$')}", "weighted_value_per_share")]
    short = lambda r: str(ws.cell(row=r, column=1).value).split(" (")[0]  # noqa: E731
    harvey = [{"label": short(r), "scores": [round((_num(ws.cell(row=r, column=c).value) or 0) * 4, 2)
                                             for c in range(5, 10)]} for r in rows]
    weights = [round((_num(ws.cell(row=r, column=12).value) or 0) * 100, 1) for r in rows]
    return {"archetype": "grid", "fixed": True, "layout": "halves",
            "title": f"Weighting the methods gives {fmt_value(wv, '$')} per share, led by {short(lead).lower()}",
            "title_prov": prov,
            "parts": [{"type": "harvey", "heading": "How well each method fits (full ball = strong)",
                       "criteria": ["Data quality", "Peer fit", "Terminal value", "Stage", "Deal context"],
                       "rows": harvey},
                      {"type": "chart", "heading": "Weight used (%)",
                       "chart": {"kind": "bar", "categories": [short(r) for r in rows], "unit": "%", "decimals": 0,
                                 "series": [{"name": "Weight used (%)", "values": weights}],
                                 "highlight_categories": [short(lead)]}}],
            "footnotes": ["Scores 0-1 per factor (quarter balls); weight = normalised product, rounded to 5%; "
                          "the reason for each score is in the model"] + [x["text"] for x in _not_used(ws, hr)],
            "source": {"text": f"{bk.src} ({ws.title} tab)", "prov": prov}}


def _not_used(ws, weight_hdr: int) -> list[dict]:
    """One bullet naming the methods the rules excluded (from the selection table above the weights)."""
    names = []
    for r in range(1, weight_hdr):
        if ws.cell(row=r, column=2).value == "No":
            names.append(str(ws.cell(row=r, column=1).value).split(" (")[0].split(" / ")[0].lower())
    return [{"text": "Not used, as they do not fit this company: " + ", ".join(names[:5])}] if names else []


def _why(bk: Book, ws, row: int) -> str:
    """The method's fit rationale from the selection table, without clauses carrying numbers the slide lacks."""
    name = str(ws.cell(row=row, column=1).value)
    for r in range(1, row):
        if ws.cell(row=r, column=1).value == name and isinstance(ws.cell(row=r, column=4).value, str):
            parts = [p.strip() for p in re.split(r"[;.]", ws.cell(row=r, column=4).value) if p.strip()]
            keep = [p for p in parts if not re.search(r"\d", p)]
            return (keep[0][0].lower() + keep[0][1:]) if keep else ""
    return ""


def _max_ev(bk: Book):
    """(most to pay at the higher hurdle, most to pay at the lower hurdle); older workbooks used lbo_max_ev_low/high."""
    hi = bk.name("lbo_max_ev_at_hurdle_high")
    lo = bk.name("lbo_max_ev_at_hurdle_low")
    if hi is None and lo is None:
        hi, lo = bk.name("lbo_max_ev_low"), bk.name("lbo_max_ev_high")
    return _num(hi), _num(lo)


def lbo_page(bk: Book) -> dict | None:
    irr, moic = bk.name("lbo_irr"), bk.name("lbo_moic")
    lo, hi = bk.name("lbo_floor_low"), bk.name("lbo_floor_high")
    hit = bk.find("Purchase enterprise value ($m)")
    if _num(irr) is None or not hit:
        return None
    ws, r0, _ = hit
    rows = []
    r = r0
    while ws.cell(row=r, column=1).value and not str(ws.cell(row=r, column=1).value).startswith("Total debt /"):
        lab, v = str(ws.cell(row=r, column=1).value), _num(ws.cell(row=r, column=2).value)
        rows.append([lab.replace(" ($m)", ""), _usd(v)])
        r += 1
    lev = _num(ws.cell(row=r, column=2).value)
    rows.append(["Total debt / LTM EBITDA", _x(lev)])
    rows.append(["IRR / money multiple", f"{_pct(irr)} / {_x(moic)}"])
    rows.append(["Price a sponsor could pay ($ per share)", f"{fmt_value(_num(lo), '$')}-{fmt_value(_num(hi), '$')}"])
    prov = [bk.fact(f"LBO: IRR {_pct(irr)}, money multiple {_x(moic)}; a sponsor could pay "
                    f"{fmt_value(_num(lo), '$')}-{fmt_value(_num(hi), '$')} per share", "lbo_irr, lbo_floor_low/high")]
    h_lo, h_hi = _num(bk.name("lbo_irr_low")), _num(bk.name("lbo_irr_high"))
    mx_lo, mx_hi = _max_ev(bk)
    if None not in (h_lo, h_hi, mx_lo, mx_hi):      # a live cover put the 20% price next to the 25% hurdle
        prov.append(bk.fact(f"Most a sponsor could pay: ${mx_hi:,.0f}m of enterprise value at a {_pct(h_lo)} hurdle "
                            f"IRR, ${mx_lo:,.0f}m at a {_pct(h_hi)} hurdle", "lbo_max_ev_at_hurdle_low (lower hurdle), "
                            "lbo_max_ev_at_hurdle_high (higher hurdle)"))
    hdr = next((rr for rr in range(r, ws.max_row + 1) if ws.cell(row=rr, column=2).value == "Entry"), None)
    series = []
    if hdr:
        years = ["Entry"] + [str(ws.cell(row=hdr, column=c).value) for c in range(3, ws.max_column + 1)
                             if ws.cell(row=hdr, column=c).value]
        for rr in range(hdr + 1, ws.max_row + 1):
            lab = ws.cell(row=rr, column=1).value
            if isinstance(lab, str) and lab.endswith(": closing balance ($m)"):
                tr = lab.split(":")[0]
                entry = next((_num(ws.cell(row=q, column=2).value) for q in range(r0, hdr)
                              if ws.cell(row=q, column=1).value == f"{tr} ($m)"), None)
                vals = [entry] + [_num(ws.cell(row=rr, column=c).value) for c in range(3, 3 + len(years) - 1)]
                if None not in vals and any(abs(x) > 1e-9 for x in vals):      # a tranche switched off is not drawn
                    series.append({"name": tr, "values": [round(v, 1) for v in vals]})
    ev_lo, ev_hi = _max_ev(bk)
    private = not _num(bk.name("diluted_shares")) and ev_lo is not None and ev_hi is not None
    if private:                                     # no shares: what a sponsor could pay is enterprise value
        rows = [r_ for r_ in rows if not r_[0].startswith("Price a sponsor could pay")]
        rows.append(["Most a sponsor could pay, EV ($m)", f"{_usd(ev_lo)}-{_usd(ev_hi)}"])
    uses = [x for x in rows if x[0] in ("Purchase enterprise value", "Transaction and financing fees", "Total uses")]
    srcs = [x for x in rows if x not in uses and x[0] not in ("Total sources",)]
    tiles = [{"value": _pct(irr), "label": "Sponsor IRR"}, {"value": _x(moic), "label": "Money multiple"},
             {"value": _x(lev), "label": "Entry debt / LTM EBITDA"},
             ({"value": f"${ev_lo:,.0f}-{ev_hi:,.0f}m", "label": "Sponsor's maximum EV"} if private else
              {"value": f"${_num(lo):,.0f}-{_num(hi):,.0f}", "label": "Price a sponsor could pay ($)"})]
    parts = []
    if len(series) >= 1 and len(series[0]["values"]) >= 3:
        parts.append({"type": "chart", "heading": "Debt by tranche, $m: paid down from cash flow",
                      "chart": {"kind": "stacked_column", "categories": years, "unit": "", "decimals": 0,
                                "series": series}})
    parts.append({"type": "stats", "heading": "Returns and the most a sponsor could pay", "items": tiles})
    parts.append({"type": "table", "heading": "Sources and uses, $m",
                  "table": {"columns": ["Item", "$m"], "rows": [[a.replace("Purchase enterprise value", "Purchase EV")
                                                                .replace("Transaction and financing fees", "Fees"), b]
                                                               for a, b in uses + srcs]}})
    return {"archetype": "grid", "fixed": True, "layout": "main_stack" if len(parts) == 3 else "halves",
            "title": (f"A sponsor earns {_pct(irr)} IRR and {_x(moic)} at this price, and could pay up to "
                      f"${ev_hi:,.0f}m of enterprise value" if private else
                      f"A sponsor earns {_pct(irr)} at this price and could pay up to {fmt_value(_num(hi), '$')} per share"),
            "title_prov": prov, "parts": parts,
            "source": {"text": f"{bk.src} (LBO tab, operating forecast from the "
                               f"{'Model tab' if private else 'integrated statements'})", "prov": prov}}


def returns_grid(bk: Book) -> dict | None:
    """IRR by entry and exit multiple (the LBO recipe's Returns tab), as a heat grid with the base case boxed."""
    hit = bk.find("Entry EV / ", exact=False)
    base = _num(bk.name("lbo_irr"))
    if not hit or base is None:
        return None
    ws, hr, _ = hit
    cols = ["Entry \\ exit"] + [_x(ws.cell(row=hr, column=c).value) for c in range(2, 7)]
    grid = [[_num(ws.cell(row=r, column=c).value) for c in range(2, 7)] for r in range(hr + 1, hr + 6)]
    if any(v is None for row in grid for v in row):
        return None
    rows = [[_x(ws.cell(row=r, column=1).value)] + [_pct(v) for v in row] for r, row in zip(range(hr + 1, hr + 6), grid)]
    flat = [v for row in grid for v in row]
    hurdle = _num(bk.name("lbo_irr_low"))
    lo_r, hi_r = rows[0][0], rows[-1][0]
    prov = [bk.fact(f"Sponsor IRR: {_pct(max(flat))} buying at the lowest entry ({lo_r}) and selling at the highest "
                    f"exit ({cols[-1]}); {_pct(min(flat))} buying at the highest entry ({hi_r}) and selling at the "
                    f"lowest exit ({cols[1]}); base case {_pct(base)}", f"{ws.title}!B{hr + 1}:F{hr + 5}")]
    under = sum(1 for v in flat if hurdle is not None and v < hurdle)
    basis = "revenue" if "revenue (rows)" in str(ws.cell(row=hr, column=1).value or "") else "EBITDA"
    title = (f"IRR stays between {_pct(min(flat))} and {_pct(max(flat))} for entry and exit multiples of "
             f"{rows[0][0]}-{rows[-1][0]} {basis}")
    bullets = [{"text": f"Base case: {_pct(base)} at {_x(bk.name('lbo_entry_multiple'))} in and out"}]
    if hurdle is not None:
        bullets.append({"text": (f"{under} of 25 cases fall below the {_pct(hurdle)} hurdle" if under else
                                 f"Every case clears the {_pct(hurdle)} hurdle")})
    return {"archetype": "table_focus", "fixed": True, "title": title, "title_prov": prov, "bullets": bullets,
            "table": {"columns": cols, "rows": rows, "keep_table": True,
                      "heat_grid": {"center": 100 * (hurdle if hurdle is not None else base), "base": [2, 3]}},
            "footnotes": [str(ws.cell(row=hr, column=1).value).replace(" (rows)", " in rows;").replace(
                " (columns)", " in columns") + ". Debt is sized on LTM EBITDA, so the debt schedule is the same in "
                "every cell"],
            "source": {"text": f"{bk.src} ({ws.title} tab, on the LBO tab's debt schedule)", "prov": prov}}


def merger_page(bk: Book) -> dict | None:
    acc, pf, sa = bk.name("ma_accretion"), bk.name("ma_pf_eps"), bk.name("ma_standalone_eps")
    be, own, con = bk.name("ma_breakeven_synergies"), bk.name("ma_pf_ownership"), bk.name("ma_ni_contribution")
    hit = bk.find("Premium (%) \\ stock (%)")
    if _num(acc) is None or not hit:
        return None
    ws, gh, _ = hit
    cols = ["Premium \\ stock"] + [_pct(ws.cell(row=gh, column=c).value) for c in range(2, 7)]
    rows = [[_pct(ws.cell(row=r, column=1).value)] + [_pct(ws.cell(row=r, column=c).value) for c in range(2, 7)]
            for r in range(gh + 1, gh + 6)]
    word = "accretive" if acc >= 0 else "dilutive"
    prov = [bk.fact(f"Year-one EPS {word} by {_pct(abs(acc))}; breakeven synergies ${_usd(be)}m; acquirer "
                    f"ownership {_pct(own)}", "ma_accretion, ma_breakeven_synergies, ma_pf_ownership")]
    tiles = [{"value": _pct(acc), "label": "Year-one EPS accretion / (dilution)"},
             {"value": f"${_num(pf):,.2f}", "label": f"Pro forma EPS (standalone ${_num(sa):,.2f})"},
             {"value": f"${_usd(be)}m", "label": "Pre-tax synergies to break even"},
             {"value": _pct(own), "label": f"Acquirer ownership (contributes {_pct(con)} of earnings)"}]
    return {"archetype": "grid", "fixed": True, "layout": "halves_v",
            "title": f"The deal is {word} by {_pct(abs(acc))} in year one; breakeven needs ${_usd(be)}m of synergies",
            "title_prov": prov,
            "parts": [{"type": "table", "heading": "EPS accretion (%) by premium and share paid in stock",
                       "table": {"columns": cols, "rows": rows, "keep_table": True,
                                 "heat_grid": {"center": 0.0, "base": [2, 3]}}},
                      {"type": "stats", "heading": "Base case", "items": tiles}],
            "footnotes": ["Heat map: blue accretive, grey dilutive, boxed cell = the proposed terms"],
            "source": {"text": f"{bk.src} ({ws.title} tab)", "prov": prov}}


def market_check_page(bk: Book) -> dict | None:
    """The DCF against the market price and the consensus target, with the reverse DCF (what the market price needs)."""
    dcf, gp, gt = _num(bk.name("mc_dcf")), _num(bk.name("mc_gap_price")), _num(bk.name("mc_gap_target"))
    hit = bk.find("Market check: the DCF against what the market and analysts think", exact=False)
    if dcf is None or (gp is None and gt is None) or not hit:
        return None
    ws = hit[0]
    m = re.search(r"\(([A-Za-z ]+) per share\)", str(ws.cell(row=hit[1], column=hit[2]).value))
    cur = (m.group(1) if m else "").strip()
    price, target = _num(bk.name("mc_price")), _num(bk.name("mc_target"))
    num = lambda v: f"{v:,.2f}"  # noqa: E731
    rows = [[f"DCF value per share ({cur})", num(dcf)]]
    if price is not None:
        rows += [["Market price", num(price)], ["DCF against the market price", _pct(gp)]]
    if target is not None:
        rows += [["Consensus target price", num(target)], ["DCF against the consensus target", _pct(gt)]]
    for key, lab in (("ev_ebitda", "EV / EBITDA, last reported year"), ("ev_sales", "EV / Sales, last reported year"),
                     ("pe", "P/E, last reported year")):
        a, b = _num(bk.name(f"mc_{key}_dcf")), _num(bk.name(f"mc_{key}_mkt"))
        if a is not None and b is not None:
            rows.append([f"{lab}: DCF-implied / market", f"{_x(a)} / {_x(b)}"])
    need = [("g", "Revenue growth"), ("m", "EBITDA margin"), ("w", "WACC"), ("gt", "Terminal growth")]
    base = {"g": "rev_growth", "m": "ebitda_margin", "w": "dcf_wacc", "gt": "terminal_growth"}
    impl = [[lab, _pct(bk.name(base[k])), _pct(bk.name(f"mc_need_{k}"))] for k, lab in need
            if _num(bk.name(f"mc_need_{k}")) is not None and _num(bk.name(base[k])) is not None]
    lead = gp if gp is not None else gt
    who = "market price" if gp is not None else "consensus target"
    wide = abs(lead) > (_num(bk.name("mc_gap_limit")) or 0.25)
    driver = bk.name("mc_driver")
    word = "above" if lead > 0 else "below"
    # 0.0.40: the workbook's driver is the input whose plausible swing closes the largest share of the gap. Say how
    # much it closes: "explains most of the gap" overstated a move that closes 49%, and the committee's point is
    # whether any one plausible change gets the model to the price.
    closed = [(lab, _num(bk.name(f"mc_closed_{k}")), _num(bk.name(f"mc_swing_{k}")), k) for k, lab in need
              if _num(bk.name(f"mc_closed_{k}")) is not None]
    top = max((c_[1] for c_ in closed), default=None)
    has_driver = wide and isinstance(driver, str) and driver != "n/a"
    if has_driver and top is not None and top < 1:
        tail = f", and no single input closes the gap: {driver}, the closest, closes {top * 100:.0f}%"
    elif has_driver:
        tail = f", and a plausible move in {driver} alone closes the gap"
    else:
        tail = ", so the model and the market broadly agree" if not wide else ""
    title = f"The DCF is {_pct(abs(lead))} {word} the {who}" + tail
    prov = [bk.fact(f"DCF value per share {num(dcf)} {cur}; "
                    + (f"market price {num(price)}, gap {_pct(gp)}; " if price is not None else "")
                    + (f"consensus target {num(target)}, gap {_pct(gt)}" if target is not None else ""),
                    "mc_dcf, mc_price, mc_gap_price, mc_target, mc_gap_target")]
    # 0.0.40: the title is a gap, so the exhibit draws it: the DCF value against the price (and the consensus
    # target) with the gap marked, and what each input would have to be for the price to hold, model against market
    bars = [("DCF value", dcf)] + ([("Market price", price)] if price is not None else []) + (
        [("Consensus target", target)] if target is not None else [])
    feet = [r_[0].replace(": DCF-implied / market", "") + f": DCF-implied / market {r_[1]}" for r_ in rows
            if ": DCF-implied / market" in r_[0]]
    feet.insert(0, "The model's assumptions were not changed to match the market; both views are shown")
    if dcf is not None and len(bars) >= 2:
        parts = [{"type": "chart", "heading": f"Value per share, {cur}",
                  "chart": {"kind": "column", "categories": [b_[0] for b_ in bars], "unit": "", "decimals": 2,
                            "series": [{"name": f"Value per share ({cur})", "values": [round(b_[1], 2) for b_ in bars]}],
                            "delta": {"from": bars[1][0], "to": "DCF value", "format": "pct",
                                      "label": ("\u2212" if dcf < bars[1][1] else "+")
                                      + f"{abs(dcf / bars[1][1] - 1) * 100:.1f}%" if bars[1][1] else ""},
                            "highlight_categories": ["DCF value"]}}]
        if len(closed) >= 2 and has_driver:
            # the exhibit proves the title: the share of the gap each input's plausible move closes, against the
            # whole gap (100%), with the closest input marked; what the price needs of each input goes underneath
            rank = sorted(closed, key=lambda c_: -c_[1])
            cats = [f"{c_[0]} \u00b1{c_[2] * 100:.1f} pts" if c_[2] is not None else c_[0] for c_ in rank]
            parts.append({"type": "chart", "heading": "Share of the gap closed by a plausible move in each input, %",
                          "chart": {"kind": "bar", "categories": cats, "unit": "%", "decimals": 0,
                                    "series": [{"name": "Share of the gap closed",
                                                "values": [round(c_[1] * 100) for c_ in rank]}],
                                    "highlight_categories": [cats[0]]}})
            need_ = ["What the price needs, one input at a time: " + "; ".join(   # model first, then the need:
                f"{r_[0] if r_[0].split()[0].isupper() else r_[0].lower()}: model {r_[1]}, price needs {r_[2]}"
                for r_ in impl)]                 # "WACC 5.7%" alone reads as the model's WACC
            feet = feet[:1] + need_ + feet[1:]
        elif impl:
            nums = [(lab, _num(bk.name(base[k])), _num(bk.name(f"mc_need_{k}"))) for k, lab in need
                    if _num(bk.name(f"mc_need_{k}")) is not None and _num(bk.name(base[k])) is not None]
            parts.append({"type": "chart", "heading": "What the price needs, one input at a time, %",
                          "chart": {"kind": "bar", "categories": [n_[0] for n_ in nums], "unit": "%", "decimals": 1,
                                    "series": [{"name": "Model", "values": [round(n_[1] * 100, 1) for n_ in nums]},
                                               {"name": "Market needs", "values": [round(n_[2] * 100, 1) for n_ in nums]}]}})
    else:
        parts = [{"type": "table", "heading": "DCF against the market",
                  "table": {"columns": ["Measure", "Value"], "rows": rows}}]
        if impl:
            parts.append({"type": "table", "heading": "What the market price needs, one input at a time",
                          "table": {"columns": ["Input", "Model", "Market needs"], "rows": impl}})
        feet = feet[:1]
    return {"archetype": "grid", "fixed": True, "layout": "halves" if len(parts) == 2 else "main_stack",
            "title": title, "title_prov": prov, "parts": parts,
            "footnotes": feet,
            "source": {"text": f"{bk.src} (Market check tab); price and consensus as given, dated in the workbook", "prov": prov}}


def _currency_of(bk: Book) -> str:
    got = None
    try:
        got = _dcf_rows(bk)
    except Exception:                                          # noqa: BLE001
        got = None
    return got[4] if got else "$"


def _recurrency(obj, cur: str):
    """Every "$" amount in a page written in the model's own currency (EGP 12.30, EGP 1,178m), so an Egyptian
    company's deck never shows dollars (MD review: a currency the company does not report in)."""
    if isinstance(obj, str):
        t = re.sub(r"\$\s?(?=[\d(])", f"{cur} ", obj)
        t = re.sub(r"\$m\b", f"{cur} m", t)
        t = re.sub(r"\$(?=\s?(per|/)\s?share)", cur, t)
        return t.replace("($ per share)", f"({cur} per share)").replace("$ per share", f"{cur} per share")
    if isinstance(obj, list):
        return [_recurrency(x, cur) for x in obj]
    if isinstance(obj, dict):
        return {k: (_recurrency(v, cur) if k not in ("archetype", "kind", "layout", "look", "node") else v)
                for k, v in obj.items()}
    return obj


_LABELLED = (("revenue", r"^(total\s+)?(net\s+)?(revenues?|sales)\b", "Revenue"),
             ("wacc", r"\bwacc\b|weighted average cost of capital|discount rate", "WACC"),
             ("per_share", r"(value|price)\s+(per|/)\s*share|per[- ]share\s+value|intrinsic value per share",
              "Value per share"))


def labelled_dcf(path: str) -> tuple[dict, list[str]]:
    """({key: (value, sheet, cell)}, [labels not found]) for a workbook whose DCF is ordinary cells: a text label with
    a number to its right (Revenue, WACC, Value per share). Saved values only; no model, no recalculation."""
    wb = load_workbook(path, data_only=True, read_only=False)
    got: dict = {}
    for ws in wb.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 2000), max_col=min(ws.max_column, 40)):
            for i, c in enumerate(row):
                if not isinstance(c.value, str) or len(c.value) > 80:
                    continue
                for key, rx, _lab in _LABELLED:
                    if key in got or not re.search(rx, c.value.strip(), re.I):
                        continue
                    val = next((x.value for x in row[i + 1:i + 6] if _num(x.value) is not None), None)
                    if val is not None:
                        got[key] = (val, ws.title, c.coordinate)
    return got, [lab for key, _rx, lab in _LABELLED if key not in got]


def labelled_dcf_page(path: str) -> tuple[list[dict], list[dict], str]:
    """(pages, facts, why): one slide with the three figures read from labelled cells, or no page and a one-line
    reason naming what is missing. Never calls a model."""
    got, missing = labelled_dcf(path)
    if missing:
        return [], [], ("This workbook has no named DCF outputs and no labelled " + ", ".join(missing)
                        + " cell with a number beside it, so no valuation page was drawn.")
    file = Path(path).name
    facts = [{"id": f"W{i}", "text": f"{lab} {v}", "source": f"{file}, {sh}!{cell}"}
             for i, (key, _rx, lab) in enumerate(_LABELLED, 1) for v, sh, cell in [got[key]]]
    rev, wacc, ps = got["revenue"][0], got["wacc"][0], got["per_share"][0]
    wacc_txt = fmt_value(wacc * 100 if wacc < 1 else wacc, "%")
    rows = [["Revenue", fmt_value(rev, "")], ["WACC", wacc_txt], ["Value per share", fmt_value(ps, "", 2)]]
    page = {"archetype": "grid", "fixed": True, "layout": "main_stack", "node": "W1", "section": "Valuation", "rank": 1,
            "title": f"The model values the shares at {fmt_value(ps, '', 2)} on {_a(wacc_txt)} {wacc_txt} WACC",
            "title_prov": ["W3", "W2"],
            "parts": [{"type": "table", "heading": "DCF outputs as saved in the workbook",
                       "table": {"columns": ["Measure", "Value"], "rows": rows}}],
            "footnotes": ["Read from labelled cells; the workbook was not recalculated"],
            "source": {"text": f"{file}, as saved", "prov": ["W1", "W2", "W3"]}}
    return [page], facts, ""


def _row_of(ws, label_rx: str, col: int = 1):
    """(row, value in column B) of the first row whose column-A label matches, or (None, None)."""
    rx = re.compile(label_rx, re.I)
    for r in range(1, ws.max_row + 1):
        v = ws.cell(row=r, column=col).value
        if isinstance(v, str) and rx.search(v.strip()):
            return r, _num(ws.cell(row=r, column=col + 1).value)
    return None, None


def _skip(e: Exception, what: str) -> None:
    try:
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, f"forge.finance_pages.agent_dcf.{what}")
    except Exception:  # noqa: BLE001, S110 - a log line never breaks the pages
        pass


def agent_dcf_pages(bk: Book) -> list[dict]:
    """meshpool's own DCF workbook (dcf_agent: Summary, DCF and Sensitivity tabs, dcf_* names): the valuation pages a
    banker shows, read from the model, never written by a model. 0.0.37: the Edita deck built from this workbook drew
    valuation by method and the net debt as number tiles because no page was read from it."""
    if not {"Summary", "DCF", "Sensitivity"} <= set(bk.v.sheetnames) or _num(bk.name("dcf_per_share")) is None:
        return []
    pages: list[dict] = []
    ps, mkt = _num(bk.name("dcf_per_share")), _num(bk.name("mc_price"))
    # 1. the football field: value per share by method, against the market price
    try:
        ws = bk.v["Summary"]
        hr, _ = _row_of(ws, r"^football field$")
        if hr:
            cats, lows, highs, rows = [], [], [], []
            r = hr + 1
            while r <= ws.max_row and isinstance(ws.cell(row=r, column=1).value, str):
                lab = ws.cell(row=r, column=1).value.strip()
                lo, hi = _num(ws.cell(row=r, column=2).value), _num(ws.cell(row=r, column=3).value)
                wt = ws.cell(row=r, column=5).value
                if lo is not None and hi is not None and lo > 0 and hi >= lo and not (_num(wt) == 0):
                    cats.append(lab), lows.append(lo), highs.append(hi), rows.append(r)   # a method the model gave no
                r += 1                                                                   # weight (not sourced) is left out
            if len(cats) >= 2:
                mrow, mval = _row_of(ws, r"^market price$")
                mval = _num(ws.cell(row=mrow, column=4).value) if mrow else None
                mval = mval if mval is not None else mkt
                prov = [bk.fact(f"{c}: {fmt_value(lo, '$')} to {fmt_value(hi, '$')} per share", f"Summary!B{r_}:C{r_}")
                        for c, lo, hi, r_ in zip(cats, lows, highs, rows)]
                marker = {"label": "Market price", "value": mval} if mval is not None else None
                bullets = []
                if marker:
                    prov.append(bk.fact(f"Market price: {fmt_value(mval, '$')} per share", "mc_price"))
                    above = [c for c, lo in zip(cats, lows) if lo > mval]
                    if len(above) == len(cats):
                        bullets.append({"text": f"Every range sits above the market price of {fmt_value(mval, '$')}"})
                    elif above:
                        bullets.append({"text": "Above the market price: " + ", ".join(above)})
                if ps is not None:
                    bullets.append({"text": f"DCF base case: {fmt_value(ps, '$')} per share"})
                lo, hi = min(lows), max(highs)
                d = next((i for i, c in enumerate(cats) if c.lower().startswith("dcf")), None)
                if d is not None:
                    title = f"The DCF values the shares at {fmt_value(lows[d], '$')}-{highs[d]:,.2f}" + (
                        f", against a market price of {fmt_value(mval, '$')}" if mval is not None else "")
                else:
                    title = f"Valuation methods put the shares at {fmt_value(lo, '$')}-{hi:,.2f}" + (
                        f", against a market price of {fmt_value(mval, '$')}" if mval is not None else "")
                pages.append({"archetype": "football_field", "fixed": True, "title": title, "title_prov": prov[-1:],
                              "chart": {"kind": "range", "categories": cats, "unit": "$", "decimals": 2,
                                        "series": [{"name": "Low", "values": lows}, {"name": "High", "values": highs}],
                                        "marker": marker},
                              "takeaway": {"text": "Value per share by method, low to high"}, "bullets": bullets[:3],
                              "source": {"text": "DCF model (Summary tab)", "prov": prov}, "rank": 1})
    except Exception as _e:  # noqa: BLE001 - a page that cannot be read is left out
        _skip(_e, "football")
    # 2. enterprise value to equity value, as a bridge
    try:
        ws = bk.v["DCF"]
        r_ev, ev = _row_of(ws, r"^enterprise value \((?:[A-Z]{3} )?(thousands|millions)\)")
        if r_ev and ev:
            div = 1000.0 if "thousands" in str(ws.cell(row=r_ev, column=1).value).lower() else 1.0
            cats, vals, refs = ["Enterprise value"], [ev / div], [f"DCF!B{r_ev}"]
            r = r_ev + 1
            while r <= ws.max_row:
                lab = str(ws.cell(row=r, column=1).value or "").strip()
                v = _num(ws.cell(row=r, column=2).value)
                if lab.lower().startswith("equity value"):
                    cats.append("Equity value"), vals.append((v or 0) / div), refs.append(f"DCF!B{r}")
                    break
                m = re.match(r"(?i)^(less|plus):\s*(.+?)\s*\(", lab)
                if m and v is not None and abs(v) > 1e-9:
                    cats.append(m.group(2)[:1].upper() + m.group(2)[1:]), vals.append(v / div), refs.append(f"DCF!B{r}")
                r += 1
            if len(cats) >= 3 and cats[-1] == "Equity value" and \
                    abs(sum(vals[:-1]) - vals[-1]) <= max(1.0, 0.01 * abs(vals[-1])):
                mm = lambda v: f"${v:,.0f}m"  # noqa: E731
                prov = [bk.fact(f"Enterprise value {mm(vals[0])}; equity value {mm(vals[-1])}", ", ".join(refs))]
                sh = _num(bk.name("diluted_shares"))
                pages.append({"archetype": "waterfall_bridge", "fixed": True,
                              "title": f"Net claims take the {mm(vals[0])} enterprise value to {mm(vals[-1])} of equity",
                              "title_prov": prov,
                              "chart": {"kind": "waterfall", "categories": cats, "unit": "", "decimals": 0,
                                        "series": [{"name": "$m", "values": [round(v, 1) for v in vals]}]},
                              "subtitle": "From enterprise value to equity value, $m",
                              "takeaway": {"text": (f"{fmt_value(ps, '$')} per share on {sh:,.1f}m diluted shares"
                                                    if ps is not None and sh else "Equity value after net claims")},
                              "source": {"text": "DCF model (DCF tab)", "prov": prov}, "rank": 2})
    except Exception as _e:  # noqa: BLE001 - a page that cannot be read is left out
        _skip(_e, "bridge")
    # 3. the sensitivity grids, around the base case
    try:
        ws = bk.v["Sensitivity"]
        grids = []
        for r in range(1, ws.max_row + 1):
            v = ws.cell(row=r, column=2).value
            if isinstance(v, str) and v.lower().startswith("wacc \\"):
                axis = v.split("\\", 1)[1].strip()
                heads = [_num(ws.cell(row=r, column=c).value) for c in range(3, 8)]
                body = [[_num(ws.cell(row=rr, column=c).value) for c in range(2, 8)] for rr in range(r + 1, r + 6)]
                if None in heads or any(row[0] is None for row in body):
                    continue
                grids.append((axis, heads, body, r))
        parts, flat = [], []
        for axis, heads, body, r in grids[:2]:
            is_g = axis.lower().startswith("growth")
            cols = ["WACC"] + [(_pct(h) if is_g else _x(h)) for h in heads]
            rows = [[_pct(row[0])] + [f"{x:,.2f}" if x is not None else "NM" for x in row[1:]] for row in body]
            centre = body[2][3]
            flat += [x for row in body for x in row[1:] if x is not None and is_g]
            parts.append({"type": "table", "heading": ("Perpetuity growth method" if is_g else "Exit multiple method")
                          + ", $ per share",
                          "table": {"columns": cols, "rows": rows, "keep_table": True,
                                    "groups": [{"label": "Terminal growth rate" if is_g else "Exit EV / EBITDA multiple",
                                                "span": 5}],
                                    "heat_grid": [{"rows": list(range(5)), "center": centre, "base": [2, 3]}]}})
        if parts and flat:
            lo, hi = min(flat), max(flat)
            prov = [bk.fact(f"DCF sensitivity: {fmt_value(lo, '$')} to {fmt_value(hi, '$')} per share across WACC and "
                            "terminal growth", f"Sensitivity!C{grids[0][3] + 1}:G{grids[0][3] + 5}")]
            page = {"fixed": True, "rank": 3,
                    "title": f"Value per share runs {fmt_value(lo, '$')}-{fmt_value(hi, '$')} across WACC and terminal "
                             "growth",
                    "title_prov": prov,
                    "takeaway": _sens_takeaway([row[1:] for row in grids[0][2]],
                                               "terminal growth" if grids[0][0].lower().startswith("growth")
                                               else "the exit multiple"),
                    "footnotes": [_HEAT_NOTE],
                    "source": {"text": "DCF model (Sensitivity tab)", "prov": prov}}
            if len(parts) == 1:
                pages.append({"archetype": "table_focus", "table": parts[0]["table"], **page})
            else:
                pages.append({"archetype": "grid", "layout": "halves", "look": "editorial", "parts": parts, **page})
    except Exception as _e:  # noqa: BLE001 - a page that cannot be read is left out
        _skip(_e, "sensitivity")
    for i, p in enumerate(pages, 1):
        p.setdefault("node", f"W{i}")
        p.setdefault("section", "Valuation")
    return pages


def pages_from_workbook(path: str) -> tuple[list[dict], list[dict]]:
    """Banker pages in deck order (financial summary, football field, weighting, DCF outputs, DCF sensitivity,
    scenarios, comps, precedents)
    and the facts behind them. Pages whose inputs are not in the workbook are skipped."""
    bk = Book(path)
    pages = []
    # rank: which pages stay when the deck is too short for all of them (1 = keep first)
    for rank, fn in ((4, financial_summary), (1, football_field), (13, dcf_fcf_build), (14, dcf_wacc_build),
                     (15, dcf_terminal), (2, dcf_outputs), (7, weighting_table),
                     (5, dcf_sensitivity), (8, scenario_chart), (3, comps),
                     (6, lambda b: comps(b, "prec_", "Precedent transactions")), (9, lbo_page), (10, returns_grid),
                     (11, merger_page), (12, market_check_page)):
        try:
            got = fn(bk)
        except Exception:                                      # noqa: BLE001 - one unreadable table skips its page
            got = None
        many = isinstance(got, list)                           # a page and its backup: the backup keeps the rank,
        for k, p in enumerate(got if many else [got]):         # the page before it ranks just ahead
            if not p:
                continue
            p["rank"] = rank - 0.5 if many and k < len(got) - 1 else rank
            p.setdefault("node", f"W{len(pages) + 1}")
            p.setdefault("section", "Valuation")
            pages.append(p)
    if not pages:                                              # meshpool's own DCF workbook (dcf_agent)
        pages = agent_dcf_pages(bk)
        if pages:
            cur = str(bk.name("dcf_currency") or "").strip().upper()
            if re.fullmatch(r"[A-Z]{3}", cur) and cur != "USD":
                pages = [_recurrency(p, cur) for p in pages]
                for p in pages:                                 # the axis unit too: never a $ on an EGP chart
                    if isinstance(p.get("chart"), dict) and p["chart"].get("unit") == "$":
                        p["chart"]["unit"] = cur
                bk.facts[:] = [_recurrency(f, cur) for f in bk.facts]
            return pages, bk.facts
    if not pages:                                              # an ordinary workbook: Revenue, WACC, value per share
        lp, lf, _why = labelled_dcf_page(path)
        if lp:
            return lp, lf
    cur = _currency_of(bk)
    if cur != "$":
        pages = [_recurrency(p, cur) for p in pages]
        bk.facts[:] = [_recurrency(f, cur) for f in bk.facts]
    return pages, bk.facts


def finance_workbook(paths: list[str]) -> str | None:
    """The first workbook that carries the sheets engine's valuation or model outputs."""
    for p in paths:
        if not str(p).lower().endswith((".xlsx", ".xlsm")) or not Path(p).exists():
            continue
        try:
            wb = load_workbook(p, read_only=True)
            try:
                names = {k.lower() for k in wb.defined_names.keys()}
            finally:
                wb.close()
        except Exception:                                      # noqa: BLE001
            continue
        if names & {"dcf_per_share", "comps_ev_ebitda_median", "weighted_value_per_share", "ts_revenue_final",
                    "lbo_irr", "ma_accretion"}:
            return str(p)
        try:
            if not labelled_dcf(str(p))[1]:                    # Revenue, WACC and value per share as plain labels
                return str(p)
        except Exception:                                      # noqa: BLE001
            continue
    return None
