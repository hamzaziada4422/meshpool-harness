"""Fixed assets by asset class, from the property, plant and equipment note of the audited statements.

0.0.34, the owner's Edita review: the model rolled forward one PPE total, where an analyst's model carries the note's
movement table class by class (land, buildings, machinery, vehicles, projects under construction): opening net book
value, additions, transfers from projects under construction, disposals, depreciation, exchange differences, closing.
The history here is the note as printed (each number a blue input with its page); the forecast spreads the DCF's capex
over the classes by their share of past additions, moves projects under construction into the other classes at their
past pace, and depreciates each class at its own past rate on its opening book value. Nothing is typed in the forecast.

    movements(fin) -> {"classes": [...], "years": {year: {line: {class: value_m}}}, "src": {year: page}}
    add_ppe_classes(wb, fin, years, fyears, D)   # D(key, j) -> the DCF tab's cell; returns the tab's title or None
"""
from __future__ import annotations

import re

from engines.sheets import builder as B

_PPE = re.compile(r"(?i)property,?\s+plant|fixed assets|الأصول الثابتة|الاصول الثابتة")
_NOT_PPE = re.compile(r"(?i)right.of.use|intangible|investment propert|biological")
_YEAR = re.compile(r"(19|20)\d{2}")
_TOTAL = re.compile(r"(?i)^\s*total\b|الإجمالي|الاجمالي")
_PUC = re.compile(r"(?i)under construction|in progress|work.in.progress|capital work|\bcwip\b|تحت الإنشاء|تحت التنفيذ")
_LAND = re.compile(r"(?i)^\s*(freehold\s+)?land\b|أراض|اراض")
_UNIT_WORDS = re.compile(r"(?i)\b(egp|usd|sar|aed|kwd|qar|omr|bhd|jod|mad|eur|gbp|ngn|kes|zar|'000|000s?|thousands?|"
                         r"millions?|m)\b|\(.*?\)")

# the movement lines, in the order the tab shows them
LINES = (("opening", "Opening net book value"), ("additions", "Additions (capital expenditure)"),
         ("transfers", "Transfers from projects under construction"), ("acquisitions", "Acquired with businesses"),
         ("disposals", "Disposals (net book value)"), ("depreciation", "Depreciation charge"),
         ("fx", "Exchange differences"), ("other", "Other (impairment, restatement, reclassification)"),
         ("closing", "Closing net book value"))
_LINE_RX = (("opening", r"^opening net book|net book value at (the )?(beginning|start)|^opening (balance|nbv)"),
            ("closing", r"^closing net book|net book value at (the )?end|^closing (balance|nbv)"),
            ("depreciation", r"depreciation (charge|for the (year|period))|^charge for the (year|period)|^depreciation$"),
            ("disposals", r"dispos|written off|write.off|sold"),
            ("transfers", r"transfer"),
            ("acquisitions", r"acqui|business combination"),
            ("fx", r"translation|exchange|currency"),
            ("additions", r"^additions?\b|^capital expenditure"))


def _clean(name: str, units: str = "") -> str:
    n = _UNIT_WORDS.sub(" ", str(name or ""))
    for code in set(re.findall(r"\b[A-Z]{2,4}\b", units or "")):  # the page's own currency code, when the list lacks it
        n = re.sub(rf"\s+{code}\s*('?000)?\s*$", "", n.strip())
    return re.sub(r"\s+", " ", n).strip(" .:-") or str(name or "").strip()


def _num(pick, style=None):
    from meshpool_harness import numnorm as N
    if pick in (None, "", "-", "—", "–"):
        return 0.0 if pick in ("-", "—", "–") else None
    v = N.parse(str(pick), style)
    return None if v is None else float(v.value)


def _line_of(label: str) -> str:
    low = (label or "").strip().lower()
    for k, rx in _LINE_RX:
        if re.search(rx, low):
            return k
    return "other"


def _is_ppe_page(p) -> bool:
    from meshpool_harness.scanread import is_note_page
    if not is_note_page(p) or not getattr(p, "rows", None):
        return False
    heads = [getattr(p, "title", "") or ""] + [r.label or "" for r in p.rows[:3]]
    if not any(_PPE.search(h) for h in heads) or any(_NOT_PPE.search(h) for h in heads[:1]):
        return False
    cls = [c for c in (p.columns or []) if not _TOTAL.search(str(c)) and not _YEAR.fullmatch(_clean(c))]
    labels = " ".join((r.label or "").lower() for r in p.rows)
    return len(cls) >= 2 and "depreciation" in labels and ("addition" in labels or "net book" in labels)


def _page_movements(p) -> dict:
    """{year: {line: {class: value in the page's units}}} from one page of the note. Two layouts are read: the movement
    of net book value year by year (opening, additions, ..., closing), and the cost and accumulated depreciation
    roll-forwards (cost at the start, additions, disposals; depreciation at the start, charge, disposals; net book value
    at the end)."""
    cols = list(p.columns or [])
    idx = [i for i, c in enumerate(cols) if not _TOTAL.search(str(c))]
    names = {i: _clean(cols[i], getattr(p, "units", "") or "") for i in idx}
    out: dict = {}
    year, section = None, "balance"
    for r in p.rows:
        lab = (r.label or "").strip()
        low = lab.lower()
        vals = {names[i]: _num(getattr(c, "pick", None)) for i, c in enumerate(getattr(r, "cells", []) or []) if i in names}
        has = any(v not in (None, 0.0) for v in vals.values())
        ym = _YEAR.search(lab)
        if not has and (_NOT_PPE.search(lab) or (re.match(r"^\s*\d{1,2}(\.\d{1,2})?\.?\s+[^\W\d_]", lab)
                                                 and not _PPE.search(lab))):
            break                                          # the next note starts: right-of-use assets, intangibles
        if not has:
            if ym and re.search(r"(?i)year ended|period ended|for the year|movement", lab):
                year, section = int(ym.group(0)), "movement"
            elif re.search(r"(?i)^cost\b|gross carrying|^at cost", lab):
                section = "cost"
            elif re.search(r"(?i)accumulated depreciation|depreciation and impairment", lab):
                section = "accdep"
            elif ym and re.search(r"(?i)as at|^at\b|january|december|june|september|march|^\d", lab) \
                    and section not in ("cost", "accdep"):
                section = "balance"                        # the cost / depreciation / book value block of a date
            continue
        if ym and re.search(r"(?i)^(opening )?net book value (at|as)", low) and \
                re.search(r"(?i)january|1 jan|beginning|start|opening", low):
            year, section = int(ym.group(0)), "movement"      # "Net book value at 1 January 2025", then the movements
            out.setdefault(year, {}).setdefault("opening", {}).update({k: v for k, v in vals.items() if v is not None})
            continue
        if section == "balance":
            continue
        line = _line_of(low)
        y = year
        if ym and section in ("cost", "accdep") or (ym and re.search(r"(?i)net book value (at|as)", low)):
            # the roll-forward's balance lines carry their own dates: "At 1 January 2025", "At 31 December 2025"
            yy = int(ym.group(0))
            if re.search(r"(?i)january|1 jan|beginning|start|opening", low):
                y = yy
                year = yy
                continue                                   # an opening balance: the net book value gives it
            if re.search(r"(?i)net book value", low):
                out.setdefault(yy, {}).setdefault("closing", {}).update({k: v for k, v in vals.items() if v is not None})
                continue
            continue                                       # a closing cost or accumulated depreciation
        if y is None:
            continue
        d = out.setdefault(y, {}).setdefault(line, {})
        for k, v in vals.items():
            if v is None:
                continue
            if section == "accdep":
                if line == "depreciation" or line == "other" and re.search(r"(?i)charge|depreciation", low):
                    v, line_ = -abs(v), "depreciation"
                elif line == "disposals":
                    v, line_ = abs(v), "disposals"
                else:
                    v, line_ = -v, line
                out[y].setdefault(line_, {})
                out[y][line_][k] = out[y][line_].get(k, 0.0) + v
                continue
            if section == "cost" and line == "disposals":
                v = -abs(v)
            if line == "depreciation":
                v = -abs(v)
            d[k] = d.get(k, 0.0) + v
    return {y: m for y, m in out.items() if m}


def movements(fin) -> dict | None:
    """The note's movement table across every report read, by year (the latest report wins a year two reports carry,
    unless only the other's closing total agrees with the balance sheet)."""
    from engines.sheets import statement_checks as SC
    pages = [p for p in (getattr(fin, "pages", None) or []) if _is_ppe_page(p)]
    if not pages:
        return None
    years: dict = {}
    src: dict = {}
    classes: list = []
    for p in pages:
        scale = SC.detect_units(getattr(p, "units", "") or "")[0]
        for y, m in _page_movements(p).items():
            mm = {ln: {k: v * scale / 1e6 for k, v in d.items()} for ln, d in m.items()}
            if "closing" not in mm and "additions" not in mm:
                continue
            bs = fin.value("ppe", y) if hasattr(fin, "value") else None
            tot = sum(mm.get("closing", {}).values())
            ok = bs is not None and tot and abs(tot - bs * getattr(fin, "scale", 1.0) / 1e6) <= 0.02 * abs(tot)
            if y in years and not ok and years[y].get("_ok"):
                continue
            prev = years.get(y, {})
            if y in years and len(mm) < len([k for k in prev if not k.startswith("_")]) and not ok:
                continue
            years[y] = dict(mm, _ok=ok)
            src[y] = (getattr(p, "index", 0) + 1, getattr(p, "title", "") or "")
            for d in mm.values():
                for k in d:
                    if k not in classes:
                        classes.append(k)
    for y in years:
        years[y].pop("_ok", None)
    if not years or len(classes) < 2:
        return None
    # the opening of a year is the closing before it where the note printed none
    for y in sorted(years):
        m = years[y]
        if "opening" not in m and y - 1 in years and "closing" in years[y - 1]:
            m["opening"] = dict(years[y - 1]["closing"])
        if "closing" not in m and "opening" in m:
            m["closing"] = {k: sum(m.get(ln, {}).get(k, 0.0) for ln, _ in LINES if ln != "closing") for k in classes}
    return {"classes": classes, "years": years, "src": src}


def add_ppe_classes(wb, fin, years: list, fyears: list, D) -> str | None:
    """The 'Fixed assets by class' tab, or None when no movement table by class was read."""
    mv = movements(fin)
    if not mv:
        return None
    from engines.sheets.schedules import _cols
    classes = mv["classes"]
    hy = [y for y in years if y in mv["years"]] or sorted(mv["years"])[-2:]
    ws = wb.create_sheet("Fixed assets by class")
    hc, fc = _cols(len(hy)), _cols(len(fyears), 2 + len(hy))
    how = _cols(1, 2 + len(hy) + len(fyears))[0]
    B.title(ws, "Fixed assets by asset class: the property, plant and equipment note, rolled forward", 1)
    ws.cell(row=2, column=1, value="History: the note as printed (blue, with its page). Forecast: the DCF's capex "
                                   "spread by past additions, projects under construction moved at their past pace, "
                                   "each class depreciated at its own past rate.")
    B.header(ws, 3, ["Line (millions)"] + [f"FY{y}A" for y in hy] + [f"FY{y}E" for y in fyears] + ["Source / how"])
    ws.column_dimensions["A"].width = 46
    for c in hc + fc:
        ws.column_dimensions[c].width = 12
    ws.column_dimensions[how].width = 70
    from openpyxl.comments import Comment
    src_name = __import__("pathlib").Path(str(getattr(fin, "path", "") or "")).name
    puc = next((k for k in classes if _PUC.search(k)), None)
    others = [k for k in classes if k != puc]
    r = 5
    row: dict = {}                                  # (line, class or "total") -> row

    def put_hist(ln, k, rr):
        for y, c in zip(hy, hc):
            v = mv["years"].get(y, {}).get(ln, {}).get(k)
            if v is None:
                continue
            B.input_cell(ws, f"{c}{rr}", round(v, 3), "int")
            pg = mv["src"].get(y, ("?", ""))[0]
            ws[f"{c}{rr}"].comment = Comment(f"{src_name}, page {pg}: the property, plant and equipment note", "meshpool")

    # the forecast's drivers first: each class's share of additions, transfer pace, depreciation rate
    B.section(ws, r, "Drivers (edit by year; the defaults come from the note)", 2 + len(hy) + len(fyears))
    r += 1
    plan_rows = {}
    first_block = r + 2 * len(classes) + (1 if puc else 0) + 1             # the drivers' rows, then a gap
    for i, (ln, _lab) in enumerate(LINES):
        plan_rows[ln] = first_block + i * (len(classes) + 3)
    def R(ln, k):
        base = plan_rows[ln] + 1
        return base + (classes.index(k) if k != "total" else len(classes))

    tot_add = lambda c: f"SUM({c}{R('additions', classes[0])}:{c}{R('additions', classes[-1])})"  # noqa: E731
    mix0 = {}
    hist_add = {k: sum(mv["years"].get(y, {}).get("additions", {}).get(k, 0.0) for y in hy) for k in classes}
    tot = sum(hist_add.values()) or 1.0
    for k in classes:
        ws.cell(row=r, column=1, value=f"Share of capex: {k} (%)")
        hsum = "+".join(f"N({c}{R('additions', k)})" for c in hc)
        htot = "+".join(tot_add(c) for c in hc)
        for j, c in enumerate(fc):
            f = (f"=IFERROR(({hsum})/({htot}),{round(1 / len(classes), 4)})" if j == 0 else f"={fc[j - 1]}{r}")
            B._f(ws, f"{c}{r}", f, "pct")
        ws.cell(row=r, column=1 + 1 + len(hy) + len(fyears),
                value=f"Its share of the additions the note printed ({hist_add[k] / tot:.0%} over the years read)")
        mix0[k] = r
        r += 1
    trf = None
    if puc:
        ws.cell(row=r, column=1, value=f"{puc}: share of the opening balance completed in the year (%)")
        out_ = "+".join(f"-MIN(0,N({c}{R('transfers', puc)}))" for c in hc)
        base_ = "+".join(f"(N({c}{R('opening', puc)})+N({c}{R('additions', puc)}))" for c in hc)
        for j, c in enumerate(fc):
            B._f(ws, f"{c}{r}", f"=IFERROR(MIN(1,({out_})/({base_})),0.5)" if j == 0 else f"={fc[j - 1]}{r}", "pct")
        ws.cell(row=r, column=1 + 1 + len(hy) + len(fyears),
                value="Transfers out over opening balance plus additions, in the years read (50% when none)")
        trf = r
        r += 1
    dep_rate = {}
    for k in classes:
        ws.cell(row=r, column=1, value=f"Depreciation rate: {k} (% of opening book value)")
        dsum = "+".join(f"-N({c}{R('depreciation', k)})" for c in hc[-2:])
        osum = "+".join(f"N({c}{R('opening', k)})" for c in hc[-2:])
        for j, c in enumerate(fc):
            B._f(ws, f"{c}{r}", f"=IFERROR(MAX(0,({dsum})/({osum})),0)" if j == 0 else f"={fc[j - 1]}{r}", "pct")
        ws.cell(row=r, column=1 + 1 + len(hy) + len(fyears),
                value="The charge over the opening book value, the last two years read (land is not depreciated)")
        dep_rate[k] = r
        r += 1
    # transfers in: each class takes completed projects by its share of the transfers the note printed
    tin = {k: sum(max(0.0, mv["years"].get(y, {}).get("transfers", {}).get(k, 0.0)) for y in hy) for k in others}
    tin_tot = sum(tin.values())
    tshare = {k: (tin[k] / tin_tot if tin_tot else (hist_add[k] / (sum(hist_add[o] for o in others) or 1.0)))
              for k in others}

    for ln, lab in LINES:
        r = plan_rows[ln]
        B.section(ws, r, lab, 2 + len(hy) + len(fyears))
        for k in classes + ["total"]:
            rr = R(ln, k)
            ws.cell(row=rr, column=1, value=(k if k != "total" else f"Total {lab[0].lower() + lab[1:]}"))
            if k == "total":
                for c in hc + fc:
                    B._f(ws, f"{c}{rr}", f"=SUM({c}{R(ln, classes[0])}:{c}{R(ln, classes[-1])})", "int")
                continue
            put_hist(ln, k, rr)
            pages = sorted({mv["src"][y][0] for y in hy if y in mv["src"]})
            ws.cell(row=rr, column=1 + 1 + len(hy) + len(fyears),
                    value=f"History: {src_name}, the PPE note (page {', '.join(map(str, pages))})")
            for j, c in enumerate(fc):
                prev = hc[-1] if j == 0 else fc[j - 1]
                if ln == "opening":
                    f = f"={prev}{R('closing', k)}"
                elif ln == "additions":
                    f = f"=ABS({D('capex', j)})*{c}{mix0[k]}"
                elif ln == "transfers" and puc:
                    done = f"{c}{trf}*({c}{R('opening', puc)}+{c}{R('additions', puc)})"
                    f = f"=-{done}" if k == puc else f"={done}*{tshare[k]:.6f}"
                elif ln == "depreciation":
                    f = f"=-{c}{dep_rate[k]}*{c}{R('opening', k)}" + ("*0" if _LAND.search(k) else "")
                elif ln == "closing":
                    f = "=" + "+".join(f"{c}{R(x, k)}" for x, _ in LINES if x not in ("opening", "closing")) + \
                        f"+{c}{R('opening', k)}"
                else:
                    f = "=0"
                B._f(ws, f"{c}{rr}", f, "int")
        ws.cell(row=plan_rows[ln], column=1 + 1 + len(hy) + len(fyears),
                value={"additions": "Forecast: the DCF's capex times each class's share",
                       "transfers": "Forecast: completed projects leave projects under construction for the classes",
                       "depreciation": "Forecast: each class's rate on its opening book value",
                       "disposals": "Forecast: none assumed", "fx": "Forecast: none assumed (held at today's rate)",
                       "other": "Forecast: none assumed"}.get(ln, ""))
    r = R("closing", "total") + 2
    B.section(ws, r, "Checks and reconciliation", 2 + len(hy) + len(fyears))
    r += 1
    ws.cell(row=r, column=1, value="History: the note's movements add up to its closing book value (0 = ties)")
    for c in hc:
        B._f(ws, f"{c}{r}", "=ROUND(" + "+".join(f"{c}{R(x, 'total')}" for x, _ in LINES if x != "closing") +
             f"-{c}{R('closing', 'total')},1)", "int")
    tie = r
    r += 1
    if any(f"h_ppe_{y}".lower() in {n.lower() for n in wb.defined_names.keys()} for y in hy):
        ws.cell(row=r, column=1, value="History: the note's closing book value less the balance sheet's PPE (millions)")
        for y, c in zip(hy, hc):
            nm = f"h_ppe_{y}"
            if nm.lower() in {n.lower() for n in wb.defined_names.keys()}:
                B._f(ws, f"{c}{r}", f"={c}{R('closing', 'total')}-ABS(N({nm}))*h_to_m", "int")
        r += 1
    ws.cell(row=r, column=1, value="Forecast: PPE depreciation against the DCF's D&A (the rest is right-of-use assets "
                                   "and intangibles; %)")
    for j, c in enumerate(fc):
        B._f(ws, f"{c}{r}", f"=IFERROR(-{c}{R('depreciation', 'total')}/ABS({D('da', j)}),0)", "pct")
    try:
        B.add_check(wb, "Fixed assets by class: the note's movements add up to its closing book value",
                    f"=MAX(ABS(MIN('{ws.title}'!{hc[0]}{tie}:{hc[-1]}{tie})),ABS(MAX('{ws.title}'!{hc[0]}{tie}:{hc[-1]}{tie})))",
                    tol=1.0)
    except Exception as e:  # noqa: BLE001 - the tab stands without its line on the Checks tab
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "engines.sheets.ppe_classes.check")
    ws.freeze_panes = "B4"
    return ws.title
