"""The two hooks scanned.build_dcf calls so the value is explained, not only computed.

pre_build: before the forecast, the value-driver research (value_drivers.record) and, when the drivers allow it, a
volume x price revenue build in place of one fading growth rate; otherwise the Cover says what was missing.

post_build: after the Summary, on every DCF the engine builds:
- market calibration (calibration.py): the ranked bridge of single assumptions that would close the gap to the price,
  written on the Market check tab as live formulas, and the sanity screen of the value's multiples;
- the tornado (tornado.py): value per share at each end of each driver's range, the top drivers on the Summary and the
  Value drivers tab;
- the Ratios tab (up to five historical years) and, when a deal is given (answers deal), the Returns tab;
- the substance gate (substance.py): its failures go first on the Cover and in the reply's first line.
"""
from __future__ import annotations

import re

from meshpool_harness.core.swallowed import swallowed


def _infl(market: dict, fin) -> float | None:
    from engines.sheets import market_check as MC
    ct = MC.country_ref(str(market.get("country") or ""), fin.currency or "")
    v = (ct or {}).get("inflation")
    return float(v) if isinstance(v, (int, float)) else None


def pre_build(fin, market: dict, answers: dict, company: str, brief: str, spec_fn) -> tuple:
    """(revenue build spec for scanned, the driver record, Cover notes)."""
    from engines.valuation import value_drivers as VD
    vd = answers.get("value_drivers")
    notes = []
    clean_vd = None
    if vd is not None:
        clean_vd, why = VD.clean(vd)
        if clean_vd is None or why:
            notes.append(f"Some value drivers were set aside: {why}.")
    texts = [("the request", brief)] if brief else []
    rec = VD.record(fin, {"value_drivers": clean_vd} if clean_vd else {}, None, texts,
                    str(market.get("industry") or answers.get("industry") or ""), company)
    spec, why = VD.revenue_build(rec, fin, _infl(market, fin))
    if spec:
        rb, bad = spec_fn(spec)
        if rb:
            rec.build = f"volume x price per unit ({rb['volume_label']} x {rb['price_label']})"
            return rb, rec, notes
        why = bad
    rec.build = "last year's revenue grown at one rate that fades to terminal growth"
    rec.missing = list(dict.fromkeys(([why] if why else []) + rec.missing))
    notes.append(VD.fallback_note(rec))
    return None, rec, notes


# ---------------------------------------------------------------------------------------------- the bridge on the sheet
def _bridge_sheet(wb, rows: list, cur: str) -> None:
    """The ranked bridge as live formulas below the Market check tab's content."""
    from engines.sheets import builder as B
    from engines.valuation import calibration as CAL
    if "Market check" not in wb.sheetnames:
        return
    names = set(wb.defined_names.keys())
    need = {"rd_target", "rd_sh", "rd_roll", "rd_ncis", "rd_inv", "rd_div", "rd_debt", "rd_cash", "dcf_ev",
            "dcf_per_share", "dcf_tv_share"}
    if not need <= names:
        return
    if not {"dcf_per_share_exit", "dcf_ev_exit", "exit_multiple"} <= names:    # no exit-multiple method in this model
        rows = [x for x in rows if x["var"] != "exit"]
    if not rows:
        return
    ws = wb["Market check"]
    r = ws.max_row + 2
    B.section(ws, r, "Calibration: the single assumption that closes the gap to the price, ranked (fewest standard "
                     "moves first)", 7)
    r += 1
    B.header(ws, r, ["Assumption", "Model", "Needed for the price", "Standard move", "Moves needed", "Rank", "Source"])
    r += 1
    first = r
    v0 = ("(dcf_per_share_exit-(dcf_ev_exit-dcf_ev*(1-dcf_tv_share))*(1-rd_ncis)*rd_roll/rd_sh)")
    model = {"g": "=rd_g", "m": "=rd_m", "w": "=rd_w", "gt": "=rd_gt", "exit": "=exit_multiple", "shares": "=rd_sh",
             "net_debt": "=rd_debt-rd_cash"}
    needed = {v: f"=mc_need_{v}" for v in ("g", "m", "w", "gt")}
    needed["exit"] = f"=IFERROR(exit_multiple*(rd_target-{v0})/(dcf_per_share_exit-{v0}),\"n/a\")"
    needed["shares"] = "=IFERROR(rd_sh*dcf_per_share/rd_target,\"n/a\")"
    needed["net_debt"] = "=IFERROR(dcf_ev-((rd_target*rd_sh+rd_div)/rd_roll-rd_inv*rd_ncis)/(1-rd_ncis),\"n/a\")"
    order = [x["var"] for x in rows]
    last = first + len(order) - 1
    for v in order:
        ws.cell(row=r, column=1, value=CAL.LABEL[v])
        fmt = CAL.FMT[v]
        B._f(ws, f"B{r}", model[v], fmt)
        B._f(ws, f"C{r}", needed[v], fmt)
        B.input_cell(ws, f"D{r}", CAL.SWING[v], "pct")
        if v in ("g", "m", "w", "gt"):
            mv = f"=IF(ISNUMBER(C{r}),ABS(C{r}-B{r})/D{r},\"n/a\")"
        elif v == "net_debt":
            mv = f"=IF(ISNUMBER(C{r}),ABS(C{r}-B{r})/(D{r}*ABS(dcf_ev)),\"n/a\")"
        else:
            mv = f"=IF(AND(ISNUMBER(C{r}),N(C{r})>0),ABS(C{r}/B{r}-1)/D{r},\"n/a\")"
        B._f(ws, f"E{r}", mv, "num2")
        # RANK compares the numbers; COUNTIF("<"&E) compared them as 15-digit text, which can round a value up past
        # itself and rank the smallest row second (Edita fixture, 11 Dec 2026)
        B._f(ws, f"F{r}", f"=IF(ISNUMBER(E{r}),RANK(E{r},$E${first}:$E${last},1),\"n/a\")", "int")
        ws.cell(row=r, column=7, value="Standard move: convention (engines/valuation/calibration.py SWING); a "
                                       "growth, margin or rate move is in points, a multiple or share count in % of "
                                       "the model's, net debt in % of enterprise value")
        r += 1
    for nm, col in (("cal_moves", "E"), ("cal_rank", "F")):
        B.define_name(wb, nm, f"'Market check'!${col}${first}:${col}${last}")


def _sanity_sheet(wb, san: dict) -> None:
    """The sanity screen on the Market check tab, every figure a live link (peers and history are in the reply)."""
    from engines.sheets import builder as B
    if "Market check" not in wb.sheetnames or not san.get("rows"):
        return
    names = set(wb.defined_names.keys())
    ws = wb["Market check"]
    r = ws.max_row + 2
    B.section(ws, r, "Sanity screen: what the value implies, against the market and the sector", 5)
    r += 1
    B.header(ws, r, ["Measure", "The DCF", "Market", "Sector", "Justified by return on capital"])
    r += 1
    rows = [("EV / EBITDA, last actual year (x)", "mc_ev_ebitda_dcf", "mc_ev_ebitda_mkt", "mc_sector_mult", None, "x"),
            ("P / E, last actual year (x)", "mc_pe_dcf", "mc_pe_mkt", None, None, "x")]
    ly = max((int(n.rsplit("_", 1)[1]) for n in names if n.startswith("h_revenue_") and n.rsplit("_", 1)[1].isdigit()),
             default=None)
    need = [f"h_{k}_{ly}" for k in ("operating_income", "total_equity", "total_debt", "cash")]
    if ly and all(n in names for n in need) and "dcf_wacc_t" in names:
        ic = f"((h_total_equity_{ly}+h_total_debt_{ly}-h_cash_{ly})*h_to_m)"
        ws.cell(row=r, column=1, value="Return on invested capital, after tax (equity + debt - cash)")
        B._f(ws, f"B{r}", f"=IFERROR(h_operating_income_{ly}*h_to_m*(1-tax_rate)/{ic},\"n/a\")", "pct")
        roic = f"B{r}"
        r += 1
        rows.append(("EV / invested capital (x)", f"dcf_ev/{ic}", f"mc_ev/{ic}" if "mc_ev" in names else None, None,
                     f"IF(AND(ISNUMBER({roic}),{roic}>terminal_growth),({roic}-terminal_growth)/"
                     f"(dcf_wacc_t-terminal_growth),\"n/a\")", "x"))
    for lab, d, m, sct, just, fmt in rows:
        if d.split("/")[0] not in names:
            continue
        ws.cell(row=r, column=1, value=lab)
        for col, e in (("B", d), ("C", m), ("D", sct), ("E", just)):
            if e and (e.split("/")[0] in names or col == "E"):
                B._f(ws, f"{col}{r}", f"=IFERROR({e},\"n/a\")", fmt)
        r += 1
    for c in san.get("checks") or []:
        ws.cell(row=r, column=1, value="Check first: " + c["text"])
        r += 1


def _summary_top(wb, top: list, line: str) -> None:
    from openpyxl.styles import Alignment
    from engines.sheets import builder as B
    if "Summary" not in wb.sheetnames or not top:
        return
    ws = wb["Summary"]
    r = ws.max_row + 2
    B.section(ws, r, "The drivers that move the value most (Driver tornado tab)", 5)
    r += 1
    B.header(ws, r, ["Driver", "Range tried", "Value per share, input low", "Value per share, input high", "Swing"])
    r += 1
    for t in top:
        ws.cell(row=r, column=1, value=t["label"])
        ws.cell(row=r, column=2, value=t["range_text"])
        for col, key in (("C", "low_ref"), ("D", "high_ref"), ("E", "swing_ref")):
            if t.get(key):
                B._f(ws, f"{col}{r}", f"={t[key]}", "usd2")
        r += 1
    if line:
        ws.cell(row=r, column=1, value=line).alignment = Alignment(wrap_text=True, vertical="top")


def _cover(wb, gate: dict, first: list, notes: list, cover_points) -> None:
    """The Cover's points again: the substance failures first, the gate's, then the value-driver notes."""
    c = wb["Cover"] if "Cover" in wb.sheetnames else None
    ck = [{"code": "growth_checklist", "message": m} for m in [str(gate.get("_checklist_point") or "")] if m]
    if c is None or str(c["B7"].value or "") != "Status" or not (first or notes or ck):
        return
    r = 8
    while c.cell(r, 3).fill is not None and str(c.cell(r, 3).fill.fgColor.rgb or "").endswith("FCE4E4"):
        r += 1
    if r > 8:
        c.delete_rows(8, r - 8)
    fm = [x for x in gate.get("review") or [] if x.get("code") == "financial_method"]
    g2 = dict(gate)
    g2["block"] = (fm + [{"code": "substance", "message": m} for m in first]
                   + [{"code": "value_drivers", "message": m} for m in notes] + list(gate.get("block") or []))
    # the unmodelled growth drivers ahead of the estimates still to be answered (the Cover keeps ten points)
    g2["review"] = ck + [x for x in gate.get("review") or [] if x.get("code") != "financial_method"]
    cover_points(c, g2)


# ---------------------------------------------------------------------------------------------- corporate events
def events_pre(wb, fin, A: dict, answers: dict, company: str = "") -> None:
    """Corporate events (corporate_events.py) as bridge lines, written before the gate and the market check so both,
    and the DCF's equity bridge, use the claims after them. Their open points join the Cover's."""
    from engines.valuation import corporate_events as CE
    try:
        prep = CE.prepare(answers, fin, A, fin.currency or "")
        A["_events"] = prep
        if prep["lines"]:
            A["_event_lines"] = prep["lines"]
            CE.write_sheet(wb, prep["lines"], fin.currency or "")
            opens = [x["open"] for x in prep["lines"] if x.get("open")]
            if opens:
                A["_value_notes"] = list(A.get("_value_notes") or []) + opens
        else:
            prep["ask"] = CE.research_ask(company)
    except Exception as e:  # noqa: BLE001 - the DCF stands on the statements without the events
        A.pop("_event_lines", None)
        swallowed(e, "engines.valuation.insight.events")
    checklist_pre(wb, A, answers)


def checklist_pre(wb, A: dict, answers: dict) -> None:
    """The research's growth-driver checklist (answers.growth_checklist) beside what the build carries: the Growth
    drivers tab, one Cover point naming every item the value does not carry, and the same in the memo."""
    from engines.valuation import growth_checklist as GC
    raw = (answers or {}).get("growth_checklist")
    if not raw:
        return
    try:
        ck, _why = GC.clean(raw)
        if not ck:
            return
        rows = GC.in_model(ck, answers, A.get("_event_lines") or [])
        GC.write_sheet(wb, rows)
        A["_checklist"] = {"rows": rows, "cover": GC.cover_point(rows), "memo": GC.memo(rows)}
    except Exception as e:  # noqa: BLE001 - the model stands without the checklist tab
        swallowed(e, "engines.valuation.insight.checklist")


def _events_post(wb, fin, A: dict, mc: dict) -> dict | None:
    """Each event's effect on the value per share, in the reply and on the Summary."""
    from openpyxl.styles import Alignment
    from engines.sheets import builder as B
    from engines.sheets import market_check as MC
    from engines.valuation import corporate_events as CE
    prep = A.get("_events")
    if not prep:
        return None
    out = {"researched": prep["researched"], "events": prep["events"], "set_aside": prep.get("set_aside") or "",
           "ask": prep.get("ask") or ""}
    lines = prep["lines"]
    ctx = mc.get("ctx") or {}
    if not lines or ctx.get("params") is None:
        return out
    p = ctx["params"]
    p0 = MC.params_from_scanned(fin, ctx["hist"]["names"], {**A, "_event_lines": None}, p.n)
    p0.shares = p.shares
    each, total, base = CE.value_effects(p0, lines)
    cur = fin.currency or ""
    out.update({"lines": [{k: v for k, v in ln.items() if k != "note"} | {"per_share": d} for ln, d in zip(lines, each)],
                "per_share_total": total, "per_share_before": base, "text": CE.memo(lines, each, total, base, cur)})
    mc["text"] = (mc.get("text") or "").rstrip() + " " + out["text"]
    if "Summary" in wb.sheetnames:
        ws = wb["Summary"]
        r = ws.max_row + 2
        B.section(ws, r, "Corporate events since the last balance sheet (Corporate events tab)", 5)
        r += 1
        B.header(ws, r, ["Event", "Date", f"Effect on the value per share ({cur})", "Quantified", "Source"])
        r += 1
        for ln, d in zip(lines, each):
            ws.cell(row=r, column=1, value=ln["label"]).alignment = Alignment(wrap_text=True, vertical="top")
            ws.cell(row=r, column=2, value=ln.get("date"))
            ws.cell(row=r, column=3, value=f"{d:+,.2f}" if ln["after_fye"] else "in the statements")
            ws.cell(row=r, column=4, value="yes" if ln["quantified"] else "open point")
            ws.cell(row=r, column=5, value=ln.get("source"))
            r += 1
    return out


# ---------------------------------------------------------------------------------------------- after the build
def post_build(wb, fin, A: dict, out: dict, mc: dict, gate: dict, rbuild_used: bool, answers: dict,
               cover_points=None) -> dict:
    from engines.sheets import market_check as MC
    from engines.valuation import calibration as CAL
    from engines.valuation import substance as SU
    from engines.valuation import tornado as TO
    from engines.valuation import value_drivers as VD
    ctx = mc.get("ctx") or {}
    p = ctx.get("params")
    if p is None:
        return {}
    cur = fin.currency or ""
    mi = ctx.get("market")
    price = getattr(mi, "price", None)
    res: dict = {}
    ct = ctx.get("country_ref") or {}            # long-run inflation of the currency (the growth's inflation)
    infl = float(ct["inflation"]) if isinstance(ct.get("inflation"), (int, float)) else None
    # 1. calibration
    cal = {"bridge": [], "sanity": {}, "text": ""}
    try:
        ind = ctx.get("industry_ref") or {}
        hist_mult = {}
        san = CAL.with_wacc(CAL.sanity(p, fin, price=price, sector=ind.get("ev_ebitda"),
                                       peers=(answers.get("peers") if isinstance(answers.get("peers"), list) else None),
                                       history=hist_mult or None, infl_long=infl), p)
        cal["sanity"] = san
        if price and p.shares:
            rows = CAL.bridge(p, price, A.get("exit_multiple") if A.get("_exit_method") else None)
            cal["bridge"] = rows
            dcf = MC.price_of(p)
            cal["text"] = CAL.explain(rows, san, dcf, price, cur, limit=MC.GAP_LIMIT)
            _bridge_sheet(wb, rows, cur)
        elif san.get("method_error"):
            cal["text"] = CAL.explain([], san, MC.price_of(p), MC.price_of(p), cur)
        _sanity_sheet(wb, san)
        if cal["text"]:                  # the ranked bridge replaces the older single-swing sentence
            old = re.sub(r"The input that closes most of it.*?(?=Assumptions to look at|$)", "", mc.get("text") or "",
                         flags=re.S)
            mc["text"] = cal["text"] + " " + old.strip()
    except Exception as e:  # noqa: BLE001 - the calibration explains the value; the model stands without it
        swallowed(e, "engines.valuation.insight.calibration")
    res["calibration"] = {"bridge": cal["bridge"], "text": cal["text"],
                          "sanity": {k: v for k, v in (cal["sanity"] or {}).items() if not k.startswith("_")}}
    try:
        res["corporate_events"] = _events_post(wb, fin, A, mc)
    except Exception as e:  # noqa: BLE001 - the bridge lines stand on the sheet; the memo explains them
        swallowed(e, "engines.valuation.insight.events_post")
    ck = A.get("_checklist")
    if ck:
        if ck["memo"]:
            mc["text"] = (mc.get("text") or "").rstrip() + " " + ck["memo"]
        res["growth_checklist"] = {"open_points": [r["open"] for r in ck["rows"] if r["open"]], "text": ck["memo"],
                                   "modelled": {r["key"]: r["modelled"] for r in ck["rows"] if r["modelled"]}}
    # 2. tornado and the value drivers
    rec = A.get("_vrec")
    top = []
    try:
        y = fin.years[-1]
        cogs, rev = fin.value("cogs", y), fin.value("revenue", y)
        cr = abs(cogs) / rev if cogs is not None and rev else None
        rows = TO.drivers(p, rec, rbuild_used, cr)
        rows = TO.write_sheet(wb, rows, (ctx.get("sheets") or {}).get("price_expr"), cur)
        top = [x for x in rows if x["swing"] > 0][:TO.TOP]
        line = TO.summary_line(rows, cur)
        _summary_top(wb, top, line)
        res["tornado"] = [{k: v for k, v in x.items() if not k.endswith("_ref") and k != "sub"} for x in rows]
        res["top_drivers"] = [x["label"] for x in top]
    except Exception as e:  # noqa: BLE001
        swallowed(e, "engines.valuation.insight.tornado")
    if rec is not None:
        try:
            VD.write_sheet(wb, rec, cur, top)
            res["value_drivers"] = rec.to_dict()
        except Exception as e:  # noqa: BLE001
            swallowed(e, "engines.valuation.insight.value_drivers")
    # 3. ratios, returns
    try:
        from engines.sheets import ratios as RA
        res["ratios"] = RA.write_sheet(wb, fin)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "engines.valuation.insight.ratios")
    ret = None
    if isinstance(answers.get("deal"), dict):
        try:
            from engines.sheets import returns as RT
            deal, why = RT.clean(answers["deal"])
            if deal is not None:
                fund = deal.get("currency") or ""
                infl_f = (MC.country_ref("", fund) or {}).get("inflation") if fund else None
                ret = RT.write_sheet(wb, fin, out, deal, cur, price, infl_local=infl, infl_fund=infl_f)
                if why:
                    ret["set_aside"] = why
        except Exception as e:  # noqa: BLE001
            swallowed(e, "engines.valuation.insight.returns")
    res["returns"] = ret
    # 4. the substance gate: first on the Cover and in the reply
    extra = [A["_discount_rate_test"]] if isinstance(A.get("_discount_rate_test"), dict) else []
    s = SU.run(wb, p, fin, mc, cal, ret, infl_long=infl, extra=extra)
    res["substance"] = s
    if cover_points is not None:
        try:
            _cover(wb, {**gate, "_checklist_point": (A.get("_checklist") or {}).get("cover", "")},
                   [t["message"] for t in s["failures"]], list(A.get("_value_notes") or []), cover_points)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "engines.valuation.insight.cover")
    return res
