"""The Returns tab: what a private-equity or PIPE investor makes buying a stake at a price and selling it after a
holding period, from the DCF's own forecast.

    deal, why = clean(answers["deal"])      # entry_price, stake_pct or cheque_m, holding_years, exit_multiple and its
                                            # source, payout_ratio, currency (the fund's), fx_spot and its source
    info = write_sheet(wb, fin, out, deal, cur=..., price=21.30)

Every cash flow sits in its year: the cheque at year 0, the stake's dividends in the years they are paid, the exit
equity at the end of the holding period. The IRR is the IRR of those dated flows (never the money multiple
annualised, which ignores when the dividends arrive). Two exits: at an EV / EBITDA multiple (sourced), and at the DCF
value rolled forward at the cost of equity less the dividends paid out. A grid gives the IRR for entry price x exit
multiple. When the fund measures returns in another currency, an exchange-rate path (the spot rate moved by the
inflation differential, or a sourced path) turns the flows into that currency and the returns are shown in both.
"""
from __future__ import annotations

import math

MIN_SOURCE = 8
DEFAULT_YEARS = 5


def _f(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        s = str(v).replace(",", "").strip()
        pct = s.endswith("%")
        x = float(s.rstrip("%").strip())
        return x / 100 if pct else x
    except (TypeError, ValueError):
        return None


def clean(v) -> tuple[dict | None, str]:
    """answers["deal"] checked: ({...}, why) or (None, why); a figure that does not read is left out, with the reason."""
    if not isinstance(v, dict):
        return None, ('deal must be an object, e.g. {"entry_price": 21.3, "stake_pct": 0.1, "holding_years": 5, '
                      '"exit_multiple": 9, "exit_multiple_source": "peer median, ..."}')
    out, bad = {}, []
    for k, lo, hi in (("entry_price", 0, 1e9), ("cheque_m", 0, 1e9), ("fx_spot", 0, 1e9), ("exit_multiple", 0.5, 60),
                      ("infl_fund", -0.05, 0.5), ("infl_local", -0.05, 2.0)):
        if k in v:
            x = _f(v[k])
            if x is None or not lo < x < hi:
                bad.append(f"{k} {v[k]!r} is not a usable figure")
            else:
                out[k] = x
    for k in ("stake_pct", "payout_ratio"):
        if k in v:
            x = _f(v[k])
            x = x / 100 if x is not None and 1 < x <= 100 else x
            if x is None or not 0 <= x <= 1:
                bad.append(f"{k} {v[k]!r} is not a share between 0 and 1")
            else:
                out[k] = x
    if "holding_years" in v:
        x = _f(v["holding_years"])
        if x is None or not 1 <= x <= 10:
            bad.append(f"holding_years {v['holding_years']!r} is not 1 to 10 years")
        else:
            out["holding_years"] = int(round(x))
    if v.get("currency"):
        c = str(v["currency"]).strip().upper()
        if len(c) == 3 and c.isalpha():
            out["currency"] = c
        else:
            bad.append(f"currency {v['currency']!r} is not a three-letter code")
    if isinstance(v.get("fx_path"), (list, tuple)):
        path = [_f(x) for x in v["fx_path"]]
        if path and all(x and x > 0 for x in path):
            out["fx_path"] = path
        else:
            bad.append("fx_path must be a list of exchange rates, one per year from entry")
    for k in ("exit_multiple_source", "fx_source", "entry_source", "payout_source"):
        s = str(v.get(k) or "").strip()
        if s:
            out[k] = s[:300]
    if "exit_multiple" in out and len(out.get("exit_multiple_source", "")) < MIN_SOURCE:
        bad.append("exit_multiple needs exit_multiple_source (the peer set or the history it comes from)")
        out.pop("exit_multiple")
    if ("fx_spot" in out or "fx_path" in out) and len(out.get("fx_source", "")) < MIN_SOURCE:
        bad.append("fx_spot / fx_path needs fx_source (where the rate is from, and its date)")
        out.pop("fx_spot", None)
        out.pop("fx_path", None)
    return out, "; ".join(bad)


def payout_history(fin) -> tuple[float | None, str]:
    """Dividends / net income, the median of the years the statements show both."""
    rs = []
    for y in fin.years:
        d, ni = fin.value("dividends", y), fin.value("net_income", y)
        if d is not None and ni and ni > 0:
            rs.append(min(1.0, abs(d) / ni))
    if not rs:
        return None, ""
    rs.sort()
    return rs[len(rs) // 2], f"median dividends / net income, FY{fin.years[0]} to FY{fin.years[-1]} (Historicals)"


def irr(flows: list) -> float | None:
    """The period IRR of yearly flows (the Python mirror of the sheet's IRR)."""
    def npv(r):
        return sum(f / (1 + r) ** t for t, f in enumerate(flows))
    lo, hi = -0.99, 10.0
    if npv(lo) * npv(hi) > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        if npv(lo) * npv(mid) <= 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


def python_returns(flows: list) -> dict:
    """IRR and money multiple of yearly flows (the first negative)."""
    paid = -sum(f for f in flows if f < 0)
    got = sum(f for f in flows if f > 0)
    return {"irr": irr(flows), "moic": got / paid if paid else math.nan}


def write_sheet(wb, fin, out: dict, deal: dict | None = None, cur: str = "", price: float | None = None,
                infl_local: float | None = None, infl_fund: float | None = None) -> dict:
    """The Returns tab (see the module text). Returns the names of its results and whether it has an FX path."""
    from openpyxl.styles import Alignment, Font
    from engines.sheets import builder as B
    deal = dict(deal or {})
    names = set(wb.defined_names.keys())
    if "Returns" in wb.sheetnames:
        return {}
    ws = wb.create_sheet("Returns", wb.sheetnames.index("DCF") + 1 if "DCF" in wb.sheetnames else len(wb.sheetnames))
    rows, cols = out["rows"], out["cols"]
    dq = "'" + out.get("sheet_name", "DCF") + "'"
    n_fc = len(cols)
    H = max(1, min(int(deal.get("holding_years") or DEFAULT_YEARS), n_fc))
    local = fin.currency or ""
    cur = cur or local or "local currency"
    fund = deal.get("currency") or ""
    B.title(ws, f"Returns: a {H}-year investment at the entry price, from the DCF's forecast ({cur} m unless stated)", 7)
    ws["A2"] = ("Each cash flow sits in its year: the cheque at year 0, the stake's dividends when paid, the exit equity "
                "at the end. IRR is the IRR of these dated flows, not the money multiple annualised. Blue cells are "
                "inputs; change them to test the deal.")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B4"
    r = 4
    B.header(ws, r, ["Input", "Value", "", "Source"])
    r += 1
    inp = {}

    def put_in(key, label, value, fmt, source, formula=None):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        if formula:
            B._f(ws, f"B{r}", formula, fmt)
        else:
            B.input_cell(ws, f"B{r}", value, fmt)
        B.define_name(wb, f"ret_{key}", f"'Returns'!$B${r}")
        ws.cell(row=r, column=4, value=source)
        inp[key] = f"ret_{key}"
        r += 1

    if deal.get("entry_price"):
        put_in("entry", f"Entry price per share ({cur})", deal["entry_price"], "usd2",
               deal.get("entry_source") or "Given by the user (deal)")
    elif "mc_px" in names and price:
        put_in("entry", f"Entry price per share ({cur})", None, "usd2", "The market price (Market check tab)", "=mc_px")
    else:
        put_in("entry", f"Entry price per share ({cur})", None, "usd2", "No price given: the DCF value per share",
               "=dcf_per_share")
    if deal.get("cheque_m"):
        put_in("cheque", f"Cheque ({cur} m)", deal["cheque_m"], "usd", "Given by the user (deal)")
        put_in("stake", "Stake bought (% of shares)", None, "pct", "Computed: cheque / (entry price x shares)",
               "=ret_cheque/(ret_entry*diluted_shares)")
    else:
        put_in("stake", "Stake bought (% of shares)", deal.get("stake_pct", 0.10), "pct",
               "Given by the user (deal)" if "stake_pct" in deal else "Placeholder: a 10% minority stake")
        put_in("cheque", f"Cheque ({cur} m)", None, "usd", "Computed: stake x entry price x shares",
               "=ret_stake*ret_entry*diluted_shares")
    put_in("years", "Holding period (years, within the forecast)", H, "int",
           "Given by the user (deal)" if "holding_years" in deal else "Default: five years")
    if deal.get("exit_multiple"):
        put_in("mult", "Exit multiple (EV / EBITDA, x)", deal["exit_multiple"], "x", deal["exit_multiple_source"])
    elif "exit_multiple" in {n.lower() for n in wb.defined_names.keys()}:
        put_in("mult", "Exit multiple (EV / EBITDA, x)", None, "x",
               "The model's exit multiple (its source is on the Inputs tab)", "=exit_multiple")
    else:                      # no exit-multiple method in this model: the stake is sold at what the DCF says it is
        put_in("mult", "Exit at the DCF value (EV / EBITDA the Gordon value implies, x)", None, "x",
               "The DCF's own value at exit: the multiple of final-year EBITDA the Gordon terminal value implies "
               "(DCF tab), so the return is earned on the cash flows, not on a market multiple",
               '=IFERROR(N(dcf_impl_mult),0)')
    if deal.get("payout_ratio") is not None:
        po, po_src = deal["payout_ratio"], deal.get("payout_source") or "Given by the user (deal)"
    else:
        po, po_src = payout_history(fin)
    put_in("payout", "Dividend payout (dividends / net income)", 0.0 if po is None else round(po, 6), "pct",
           po_src or "Not read from the statements: no dividends assumed")
    ly = fin.years[-1]
    put_in("ni0", f"Net income, FY{ly} ({cur} m)", None, "usd", "Historicals",
           f"=h_net_income_{ly}*h_to_m" if f"h_net_income_{ly}" in names else "=0")
    fx = bool(fund and fund != local and (deal.get("fx_spot") or deal.get("fx_path")))
    if fx and deal.get("fx_spot") and not deal.get("fx_path"):
        put_in("fx0", f"{cur} per {fund}, at entry", deal["fx_spot"], "num2", deal["fx_source"])
        put_in("infl_l", f"Long-run inflation, {cur}", deal.get("infl_local", infl_local or 0.0), "pct",
               "Deal input" if "infl_local" in deal else "The model's long-run inflation (terminal risk-free rate)")
        put_in("infl_f", f"Long-run inflation, {fund}", deal.get("infl_fund", 0.02 if infl_fund is None else infl_fund),
               "pct", "Deal input" if "infl_fund" in deal else "Country reference (market_check), long-run inflation")
    r += 1
    B.section(ws, r, "Year by year (from the DCF tab)", 2 + n_fc)
    r += 1
    B.header(ws, r, ["Line", "Entry"] + [f"Year {i}" for i in range(1, n_fc + 1)])
    r += 1
    yc = [B.get_column_letter(3 + i) for i in range(n_fc)]   # C.. for years 1..n

    def line(label, exprs, fmt, first=None):
        nonlocal r
        ws.cell(row=r, column=1, value=label)
        if first is not None:
            B._f(ws, f"B{r}", first, fmt)
        for c, e in zip(yc, exprs):
            B._f(ws, f"{c}{r}", e, fmt)
        r += 1
        return r - 1

    rt = line("Year", [f"=B{r}+1" if i == 0 else f"={yc[i - 1]}{r}+1" for i in range(n_fc)], "int", first="=0")
    rin = line("In the holding period (1 = yes)", [f"=IF({c}{rt}<=ret_years,1,0)" for c in yc], "int")
    re_ = line(f"EBITDA ({cur} m)", [f"={dq}!{c}{rows['ebitda']}" for c in cols], "usd")
    rf_ = line(f"Unlevered free cash flow ({cur} m)", [f"={dq}!{c}{rows['fcf']}" for c in cols], "usd")
    e0 = f"h_ebitda_{ly}*h_to_m" if f"h_ebitda_{ly}" in names else f"{yc[0]}{re_}"
    rni = line(f"Net income ({cur} m): last year's, moving with EBITDA",
               [f"=IF({e0}>0,ret_ni0*{c}{re_}/({e0}),0)" for c in yc], "usd")
    rdv = line(f"Dividends paid, all shareholders ({cur} m)", [f"=MAX(0,{c}{rni})*ret_payout" for c in yc], "usd")
    rint = r
    rnd = r + 1
    line(f"Interest after tax on opening net debt ({cur} m, negative)",
         [f"=-MAX(0,{'B' if i == 0 else yc[i - 1]}{rnd})*cost_of_debt*(1-tax_rate)" for i in range(n_fc)], "usd")
    line(f"Net debt and other claims at the year end ({cur} m): less free cash flow, plus interest and dividends",
         [f"={'B' if i == 0 else yc[i - 1]}{rnd}-{c}{rf_}-{c}{rint}+{c}{rdv}" for i, c in enumerate(yc)], "usd",
         first="=total_debt+nci_claims+lease_liabilities-cash-non_op_investments")
    rdps = line(f"Dividend per share ({cur})", [f"={c}{rdv}/diluted_shares" for c in yc], "usd2")
    rk = line(f"Exit equity per share at the multiple ({cur}): EBITDA x multiple less net debt",
              [f"=({c}{re_}*ret_mult-{c}{rnd})/diluted_shares" for c in yc], "usd2")
    rdcf = line(f"Exit equity per share at the DCF value ({cur}): rolled forward at the cost of equity less the "
                "dividends paid out",
                [f"=dcf_per_share*(1+dcf_ke)^{c}{rt}-SUMPRODUCT($C${rdps}:{c}{rdps}*(1+dcf_ke)^({c}{rt}-$C${rt}:{c}{rt}))"
                 for c in yc], "usd2")
    r += 1
    B.section(ws, r, f"The investor's dated cash flows ({cur} m, the stake's share)", 2 + n_fc)
    r += 1
    cf_m = line("Exit at the multiple: cheque, dividends, exit equity",
                [f"=IF({c}{rin}=1,ret_stake*diluted_shares*({c}{rdps}+IF({c}{rt}=ret_years,{c}{rk},0)),0)" for c in yc],
                "usd", first="=-ret_cheque")
    cf_d = line("Exit at the DCF value: cheque, dividends, exit equity",
                [f"=IF({c}{rin}=1,ret_stake*diluted_shares*({c}{rdps}+IF({c}{rt}=ret_years,{c}{rdcf},0)),0)" for c in yc],
                "usd", first="=-ret_cheque")

    def rng(rr):
        return f"$B${rr}:${yc[-1]}${rr}"
    r += 1
    B.section(ws, r, "Returns", 4)
    r += 1
    B.header(ws, r, ["Measure", "Exit at the multiple", "Exit at the DCF value", "How"])
    r += 1
    res = {"irr": "returns_irr", "moic": "returns_moic", "irr_dcf": "returns_irr_dcf", "fx": fx, "inputs": inp,
           "holding_years": H, "fund_currency": fund or local, "irr_fund": None, "fx_missing": bool(fund and fund != local
                                                                                                  and not fx)}
    for lab, fm, fd, fmt, nm, how in (
            ("IRR", f"=IRR({rng(cf_m)})", f"=IRR({rng(cf_d)})", "pct", "returns_irr",
             "IRR of the dated yearly flows above, dividends in their years"),
            ("Money multiple (MOIC, x)", f'=SUMIF({rng(cf_m)},">0")/ret_cheque',
             f'=SUMIF({rng(cf_d)},">0")/ret_cheque', "x", "returns_moic", "Everything received / the cheque"),
            (f"Profit ({cur} m)", f"=SUM({rng(cf_m)})", f"=SUM({rng(cf_d)})", "usd", "returns_profit",
             "Received less paid")):
        ws.cell(row=r, column=1, value=lab)
        B._f(ws, f"B{r}", fm, fmt)
        B._f(ws, f"C{r}", fd, fmt)
        B.define_name(wb, nm, f"'Returns'!$B${r}")
        B.define_name(wb, nm + "_dcf", f"'Returns'!$C${r}")
        ws.cell(row=r, column=4, value=how)
        r += 1
    if fx:
        r += 1
        B.section(ws, r, f"In {fund}: the fund's currency", 2 + n_fc)
        r += 1
        if deal.get("fx_path"):
            path = list(deal["fx_path"]) + [deal["fx_path"][-1]] * (n_fc + 1)
            rfx = r
            ws.cell(row=r, column=1, value=f"{cur} per {fund}, sourced path")
            B.input_cell(ws, f"B{r}", path[0], "num2")
            for i, c in enumerate(yc):
                B.input_cell(ws, f"{c}{r}", path[i + 1], "num2")
            ws.cell(row=r - 1, column=2 + n_fc + 1, value="Source")
            ws.cell(row=r, column=2 + n_fc + 1, value=deal["fx_source"])
            r += 1
        else:
            rfx = line(f"{cur} per {fund}: the spot rate moved by the inflation differential each year",
                       [f"=ret_fx0*((1+ret_infl_l)/(1+ret_infl_f))^{c}{rt}" for c in yc], "num2", first="=ret_fx0")
        rows_fx = []
        for lab, src in (("Exit at the multiple", cf_m), ("Exit at the DCF value", cf_d)):
            ws.cell(row=r, column=1, value=f"{lab} ({fund} m)")
            for c in ["B"] + yc:
                B._f(ws, f"{c}{r}", f"={c}{src}/{c}{rfx}", "usd")
            rows_fx.append(r)
            r += 1
        for lab, fm, fd, fmt, nm in (
                (f"IRR in {fund}", f"=IRR({rng(rows_fx[0])})", f"=IRR({rng(rows_fx[1])})", "pct", "returns_irr_fund"),
                (f"Money multiple in {fund} (x)", f'=SUMIF({rng(rows_fx[0])},">0")/-B{rows_fx[0]}',
                 f'=SUMIF({rng(rows_fx[1])},">0")/-B{rows_fx[1]}', "x", "returns_moic_fund")):
            ws.cell(row=r, column=1, value=lab)
            B._f(ws, f"B{r}", fm, fmt)
            B._f(ws, f"C{r}", fd, fmt)
            B.define_name(wb, nm, f"'Returns'!$B${r}")
            r += 1
        res["irr_fund"] = "returns_irr_fund"
    # the IRR grid: entry price (rows) x exit multiple (columns), each cell the IRR of its own dated flows below
    r += 1
    B.section(ws, r, "IRR, exit at the multiple: entry price (rows) x exit multiple (columns)", 7)
    r += 1
    gh = r
    ws.cell(row=gh, column=1, value="Entry price \\ exit multiple").font = Font(name=B.FONT, bold=True)
    gc = ["B", "C", "D", "E", "F"]
    for j, c in enumerate(gc):
        B._f(ws, f"{c}{gh}", f"=ret_mult*{0.6 + 0.2 * j:.1f}", "x")
    hr = gh + 8
    ws.cell(row=hr - 1, column=1, value=f"Cash flows behind each grid cell ({cur} m, year 0 to year {n_fc})")
    for i in range(5):
        rr = gh + 1 + i
        B._f(ws, f"A{rr}", f"=ret_entry*{0.8 + 0.1 * i:.1f}", "usd2")
        for c in gc:
            ws.cell(row=hr, column=1, value=f"Entry price in A{rr}, exit multiple in {c}{gh}")
            B._f(ws, f"B{hr}", f"=-ret_stake*diluted_shares*$A${rr}", "usd")
            for yy in yc:
                B._f(ws, f"{yy}{hr}", f"=IF({yy}${rin}=1,ret_stake*({yy}${rdv}+IF({yy}${rt}=ret_years,"
                                      f"{yy}${re_}*${c}${gh}-{yy}${rnd},0)),0)", "usd")
            B._f(ws, f"{c}{rr}", f"=IRR($B${hr}:${yc[-1]}${hr})", "pct")
            hr += 1
    ws.column_dimensions["A"].width = 60
    ws.column_dimensions["D"].width = max(ws.column_dimensions["D"].width or 0, 16)
    for c in ["B"] + yc:
        ws.column_dimensions[c].width = max(ws.column_dimensions[c].width or 0, 13)
    B.add_check(wb, "Returns: the IRR grid's centre equals the IRR at the entry price and exit multiple",
                f"='Returns'!D{gh + 3}-returns_irr")
    res["grid_centre"] = f"'Returns'!D{gh + 3}"
    res["grid_axes"] = {"rows": f"'Returns'!A{gh + 1}:A{gh + 5}", "cols": f"'Returns'!B{gh}:F{gh}"}
    return res
