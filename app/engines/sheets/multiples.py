"""Multiples and Precedents tabs for a DCF workbook, and the weighted triangulation on the Summary.

The peers and transactions are researched and passed as answers (peer_multiples, precedents, method_weights); every figure
shows its source and date. The implied value reads the DCF's own bridge (net claims = EV - equity, shares = equity / value
per share), so the three methods are on the same basis and a gap between them is a finding, not a unit slip."""
from __future__ import annotations

from engines.sheets import builder as B

DEFAULT_WEIGHTS = {"dcf": 0.6, "multiples": 0.3, "precedents": 0.1}


def _names(wb) -> set:
    return {k.lower() for k in wb.defined_names.keys()}


def _method_tab(wb, title: str, heading: str, rows: list, prefix: str, label_col: str) -> bool:
    nm = _names(wb)
    ebitda_margin = "ebitda_margin_hist" if "ebitda_margin_hist" in nm else "ebitda_margin" if "ebitda_margin" in nm else None
    if not rows or not {"revenue_base", "dcf_ev", "dcf_equity", "dcf_per_share"} <= nm or ebitda_margin is None:
        return False
    ws = wb.create_sheet(title)
    B.title(ws, heading, 1)
    B.section(ws, 3, f"{heading}: each figure with its source and date", 5)
    B.header(ws, 4, [label_col, "EV / EBITDA (x)", "EV / revenue (x)", "P/E (x)", "Source and date"])
    r = 5
    for p in rows:
        ws.cell(row=r, column=1, value=str(p.get("name") or p.get("target") or ""))
        B.input_cell(ws, f"B{r}", float(p["ev_ebitda"]), "x")
        for col, key in (("C", "ev_revenue"), ("D", "pe")):
            if isinstance(p.get(key), (int, float)):
                B.input_cell(ws, f"{col}{r}", float(p[key]), "x")
        ws.cell(row=r, column=5, value=str(p.get("source") or ""))
        r += 1
    first, last = 5, r - 1
    r += 1
    B.section(ws, r, "Implied value per share on the DCF's own bridge", 5)
    r += 1
    out = [("Median EV / EBITDA (x)", f"=MEDIAN(B{first}:B{last})", "x", f"{prefix}_median"),
           ("Lowest EV / EBITDA (x)", f"=MIN(B{first}:B{last})", "x", f"{prefix}_min"),
           ("Highest EV / EBITDA (x)", f"=MAX(B{first}:B{last})", "x", f"{prefix}_max"),
           ("Latest actual EBITDA (m): last historical revenue x EBITDA margin", f"=revenue_base*{ebitda_margin}", "int", f"{prefix}_ebitda"),
           ("Implied enterprise value at the median (m)", None, "int", f"{prefix}_ev"),
           ("Net claims from the DCF bridge (m): EV less equity value", "=dcf_ev-dcf_equity", "int", f"{prefix}_claims"),
           ("Implied equity value (m)", None, "int", f"{prefix}_equity"),
           ("Shares (m): the DCF's equity value / value per share", "=dcf_equity/dcf_per_share", "num", f"{prefix}_shares"),
           ("Implied value per share", None, "usd2", f"{prefix}_per_share"),
           ("Implied value per share at the lowest multiple", None, "usd2", f"{prefix}_low"),
           ("Implied value per share at the highest multiple", None, "usd2", f"{prefix}_high")]
    pos = {}
    for lab, f, fmt, name in out:
        pos[name] = r
        ws.cell(row=r, column=1, value=lab)
        if f:
            B._f(ws, f"B{r}", f, fmt)
        B.define_name(wb, name, f"{B._q(ws.title)}!$B${r}")
        r += 1
    B._f(ws, f"B{pos[prefix + '_ev']}", f"={prefix}_median*{prefix}_ebitda", "int")
    B._f(ws, f"B{pos[prefix + '_equity']}", f"={prefix}_ev-{prefix}_claims", "int")
    B._f(ws, f"B{pos[prefix + '_per_share']}", f"={prefix}_equity/{prefix}_shares", "usd2")
    B._f(ws, f"B{pos[prefix + '_low']}", f"=({prefix}_min*{prefix}_ebitda-{prefix}_claims)/{prefix}_shares", "usd2")
    B._f(ws, f"B{pos[prefix + '_high']}", f"=({prefix}_max*{prefix}_ebitda-{prefix}_claims)/{prefix}_shares", "usd2")
    ws.cell(row=r + 1, column=1, value="Verdict against the DCF")
    ws.cell(row=r + 1, column=2, value=f'=IF({prefix}_per_share>dcf_per_share,"Peers value the share above the DCF: the DCF reads cautious",'
                                       f'"Peers value the share below the DCF: the DCF reads rich")')
    if "mc_price" in _names(wb):
        ws.cell(row=r + 2, column=1, value="Verdict against the market price")
        ws.cell(row=r + 2, column=2, value=f'=IF(mc_price>0,IF({prefix}_per_share>mc_price,"Undervalued on these multiples","Overvalued on these multiples"),"No market price was given")')
    ws.column_dimensions["A"].width = 58
    for c in "BCD":
        ws.column_dimensions[c].width = 16
    ws.column_dimensions["E"].width = 60
    return True


def write_multiples_tabs(wb, answers: dict) -> dict:
    """Multiples and Precedents tabs when researched peers or transactions were given. Returns which were written."""
    done = {"multiples": False, "precedents": False}
    try:
        done["multiples"] = _method_tab(wb, "Multiples", "Trading multiples of named peers", list(answers.get("peer_multiples") or []),
                                        "mv", "Peer")
        done["precedents"] = _method_tab(wb, "Precedents", "Precedent transactions", list(answers.get("precedents") or []),
                                         "pt", "Target")
    except (ValueError, KeyError, TypeError):
        return done
    return done


def write_triangulation(ws, wb, r: int, answers: dict) -> int:
    """The weighted value of the methods on the Summary at row r; returns the next free row."""
    nm = _names(wb)
    if "dcf_per_share" not in nm:
        return r
    w = dict(DEFAULT_WEIGHTS)
    w.update({k: float(v) for k, v in (answers.get("method_weights") or {}).items() if k in w and isinstance(v, (int, float))})
    if answers.get("primary_method") and len(str(answers.get("primary_method_reason") or "")) >= 30:
        ws.cell(row=r, column=1, value="Primary method")
        ws.cell(row=r, column=2, value=f"{answers['primary_method']}: {answers['primary_method_reason']}")
        r += 2
    B.section(ws, r, "Triangulation: the methods and the weights assigned to them (judgement, change them here)", 5)
    r += 1
    B.header(ws, r, ["Method", "Value per share", "Weight", "Weighted", "Source"])
    r += 1
    first = r
    present = [(lab, name, key) for lab, name, key in (
        ("DCF (Gordon growth)", "dcf_per_share", "dcf"), ("Trading multiples of named peers", "mv_per_share", "multiples"),
        ("Precedent transactions", "pt_per_share", "precedents")) if name in nm]
    # the weights of the methods the model has, scaled to 100%: with only the DCF built, its 60% default stood alone,
    # and the sheet's own "Weights add to 100%" read FALSE on every such model (Edita DCF, Dec 2026)
    tot = sum(w[k] for _l, _n, k in present)
    for lab, name, key in present:
        ws.cell(row=r, column=1, value=lab)
        B._f(ws, f"B{r}", f"={name}", "usd2")
        B.input_cell(ws, f"C{r}", round(w[key] / tot, 4) if tot > 0 else round(1 / len(present), 4), "pct")
        B._f(ws, f"D{r}", f"=B{r}*C{r}", "usd2")
        ws.cell(row=r, column=5, value="Judgement of the analyst (answers method_weights), not a researched figure; change it here"
                if answers.get("method_weights") else "Default weights, a judgement: change them here and say why")
        r += 1
    last = r - 1
    ws.cell(row=r, column=1, value="Weighted intrinsic value per share")
    B._f(ws, f"B{r}", f"=SUM(D{first}:D{last})/SUM(C{first}:C{last})", "usd2", total=True)
    B.define_name(wb, "weighted_value", f"{B._q(ws.title)}!$B${r}")
    ws.cell(row=r + 1, column=1, value="Weights add to 100% (checked)")
    B._f(ws, f"B{r + 1}", f"=ROUND(SUM(C{first}:C{last}),2)=1", None)
    if "mc_price" in nm:
        ws.cell(row=r + 2, column=1, value="Weighted value against the market price")
        B._f(ws, f"B{r + 2}", f'=IF(mc_price>0,B{r}/mc_price-1,"no price given")', "pct")
        r += 1
    return r + 3


def write_market_reference(ws, wb, r: int, answers: dict) -> int:
    """The 52-week trading range and the broker target range as sourced inputs on the Summary, named for the football field."""
    rows = [(k, lab) for k, lab in (("price_range_52w", "52-week trading range"), ("broker_targets", "Broker target price range"))
            if isinstance(answers.get(k), dict)]
    if not rows:
        return r
    B.section(ws, r, "Market reference ranges (sourced inputs for the football field)", 4)
    r += 1
    B.header(ws, r, ["Reference", "Low", "High", "Source and date"])
    r += 1
    for k, lab in rows:
        d = answers[k]
        pre = "p52" if k == "price_range_52w" else "bt"
        ws.cell(row=r, column=1, value=lab)
        B.input_cell(ws, f"B{r}", d["low"], "usd2", name=f"{pre}_low")
        B.input_cell(ws, f"C{r}", d["high"], "usd2", name=f"{pre}_high")
        ws.cell(row=r, column=4, value=d["source"])
        r += 1
    return r + 1
