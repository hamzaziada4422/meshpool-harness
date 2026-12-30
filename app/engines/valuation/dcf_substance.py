"""What an MD rejects a DCF on, as deterministic checks (M24-M31).

The mechanical rubric (M1-M23) asks whether a bridge, a WACC build and a grid exist.  An MD asks whether the numbers in
them are right: does the debt tie to the balance sheet, is the share count sourced, do the two terminal values agree, is
the exit multiple a named peer set, is the risk-free rate one number everywhere, did the model's own release gate block
it.  Every finding an MD review made on a real-app DCF (rounds 1-5, Autodesk, Deere, Oriental Weavers) is a check here,
so a workbook the MD would send back cannot score well on the rubric.
"""
from __future__ import annotations

import re

from openpyxl.utils import get_column_letter

from .dcf_md import _item, _label, _label_at, _num


def _rows(bk, sheet_rx):
    for ws in bk.v.worksheets:
        if re.search(sheet_rx, ws.title, re.I):
            for r in range(1, min(ws.max_row, 400) + 1):
                lab = _label(ws, r)                    # labels in column B or C too (0.0.36 gate)
                if lab:
                    yield ws, r, lab


def _cols(ws):
    """(source column, rationale column) from the sheet's header row; the assumption book's layout when none says."""
    src, why, note = 3, 4, None
    for r in range(1, min(ws.max_row, 12) + 1):
        for c in range(1, min(ws.max_column, 12) + 1):
            v = ws.cell(r, c).value
            if isinstance(v, str):
                t = v.strip().lower()
                if t.startswith("source"):
                    src = c
                elif t.startswith(("evidence", "rationale", "why")):
                    why = c
                elif t in ("note", "notes", "basis", "comment", "comments") and note is None:
                    note = c                     # "Item | Unit | Value | Note" (Eastern Company, 0.0.36)
    if note and src == 3:
        src, why = note, (why if why != 4 else note + 1)
    return src, why


def _inp(bk, label_rx):
    """(value, source, rationale, 'Sheet!Brow') of the first Inputs row whose label matches."""
    rx = re.compile(label_rx, re.I)
    for ws, r, lab in _rows(bk, r"^inputs?$"):
        if rx.search(lab):
            sc, wc = _cols(ws)
            lc = max(1, _label_at(ws, r)[0])
            col = next((c for c in range(lc + 1, lc + 4) if _num(ws.cell(r, c).value) is not None), lc + 1)
            if sc <= col:          # no header named a source column after the value: the text follows the value
                sc, wc = col + 1, col + 2      # (Apple, 0.0.36: label | unit | value | source read the value as the source)
            return (_num(ws.cell(r, col).value), str(ws.cell(r, sc).value or ""), str(ws.cell(r, wc).value or ""),
                    f"{ws.title}!{get_column_letter(col)}{r}")
    return None


def _comps_peers(bk) -> int:
    """Peers on a comps tab with an EV/EBITDA cell (a number or a formula) under an "EV/EBITDA" header."""
    for ws in bk.f.worksheets:
        if not re.search(r"comps|peers|multiples|comparables", ws.title, re.I):
            continue
        for r in range(1, min(ws.max_row, 40) + 1):
            col = next((c for c in range(1, min(ws.max_column, 20) + 1) if isinstance(ws.cell(r, c).value, str)
                        and re.fullmatch(r"\s*ev\s*/\s*ebitda.*", ws.cell(r, c).value, re.I)), None)
            if col:
                n = 0
                for rr in range(r + 1, min(ws.max_row, r + 30) + 1):
                    lab, v = ws.cell(rr, 1).value, ws.cell(rr, col).value
                    if isinstance(lab, str) and not re.search(r"average|median|mean|implied|note", lab, re.I) and (
                            _num(v) is not None or isinstance(v, str) and v.startswith("=")):
                        n += 1
                return n
    return 0


def _cell_text(bk, where: str) -> str:
    """The text in a cell named 'Sheet!C12' (a source typed in the value column itself)."""
    try:
        sh, ref = where.split("!")
        v = bk.f[sh][ref].value
        return v if isinstance(v, str) else ""
    except (ValueError, KeyError):
        return ""


def _hist(bk, label_rx):
    """The last year's number of the first Historicals row whose label matches."""
    rx = re.compile(label_rx, re.I)
    for ws, r, lab in _rows(bk, r"^historicals?$"):
        if rx.search(lab):
            lc = max(1, _label_at(ws, r)[0])
            vals = [_num(ws.cell(r, c).value) for c in range(lc + 1, lc + 7)]
            vals = [v for v in vals if v is not None]
            return vals[-1] if vals else None
    return None


def _sourced(src: str, why: str = "") -> bool:
    """A source an MD accepts: a dated filing note, a named table or peer set, written out (not 'Given by the user')."""
    t = f"{src} {why}"
    return bool(re.search(r"sourced:\s*\S.{25,}", t)) or bool(
        re.search(r"(10-?[KQ]|annual report|filing|note \d+|page \d+|damodaran|bloomberg|factset|capital iq|treasury)", t, re.I)
        and re.search(r"(19|20)\d\d", t))


def _scale(bk) -> float:
    u = _inp(bk, r"statement amounts to millions")
    return u[0] if u and u[0] else 1.0


def _bridge_ties(bk):
    bad, ok = [], []
    scale = _scale(bk)
    for label, inp_rx, hist_rx in (("debt", r"^debt \(", r"total borrowings|total debt|^debt"),
                                   ("cash", r"^cash \(", r"^cash( and cash equivalents)?$")):
        a, h = _inp(bk, inp_rx), _hist(bk, hist_rx)
        if not a or a[0] is None or h is None:
            continue
        h_m = h * scale
        if abs(a[0] - h_m) <= 0.05 * max(abs(h_m), 1.0):
            ok.append(label)
        elif _sourced(a[1], a[2]):
            ok.append(f"{label} (replaced, sourced)")
        else:
            bad.append(f"{label} {a[0]:,.0f} in the bridge against {h_m:,.0f} in the statements, with no source ({a[3]})")
    if bad:
        return _item("bridge_ties", "fail", "; ".join(bad) + ": tie it to the balance sheet or source the difference",
                     re.search(r"\(([^()]*![A-Z]+\d+)\)", bad[0])[1])
    return _item("bridge_ties", "pass", "debt and cash tie to the statements" if ok else "no balance-sheet lines to tie")


# Without LibreOffice a formula cell has no value to read: the row is there, its value is unknown. That is a check that
# could not run (review), not a defect: a blocking fail sent the model to fix a model with nothing wrong in it, the same
# send-back that drove the rebuild loops in the stress runs. dcf_md M21 already says review for the same reason.
_NOT_RECALC = "(cached values; not recalculated here)"


def _recalculated(bk) -> bool:
    return bool(getattr(bk, "recalculated", True))


def _shares_sourced(bk):
    s = _inp(bk, r"^diluted shares|^shares \(|^(?:diluted |basic )?shares outstanding|^share count|^number of shares")
    if s and s[0] is None and not _recalculated(bk):
        return _item("shares_sourced", "review", "the share count is a formula and could not be read " + _NOT_RECALC)
    if not s or s[0] is None:
        return _item("shares_sourced", "fail", "no share count on the inputs tab")
    wa = _hist(bk, r"weighted average shares|diluted shares")
    published = re.search(r"s&p|refinitiv|lseg|bloomberg|factset|capital iq|tradingview|reuters|exchange|egx|tadawul|"
                          r"nasdaq|nyse|lse\b|marketscreener", f"{s[1]} {s[2]}", re.I) and \
        re.search(r"(19|20)\d\d", f"{s[1]} {s[2]}") and re.search(r"basic|diluted|dilution", f"{s[1]} {s[2]}", re.I)
    if _sourced(s[1], s[2]) or published or re.search(r"statements|issued capital|historicals", s[1], re.I):
        return _item("shares_sourced", "pass", f"{s[0]:,.1f}m, {s[1][:60]}", s[3])
    return _item("shares_sourced", "fail", f"{s[0]:,.1f}m shares is '{s[1][:50]}': source it (filing, date, basic plus "
                 "dilution) or tie it to the statements' count" + (f" ({wa:,.0f}m)" if wa else ""), s[3])


EXIT_RX = r"^exit (ev ?/ ?ebitda )?multiple(?!.*(?:grid|step|width|range|weight|sensitiv|source))"


def _terminal_reconcile(bk):
    imp = None
    h = bk.first(r"implied (exit )?(ev ?/ ?ebitda|multiple)", exclude=r"exit value|at the exit|growth")
    if h:
        imp = bk.value(h[0], h[1])
    em = _num(bk.name("exit_multiple"))
    if not em:                                    # "Exit EV/EBITDA multiple | x | 7" (Juhayna, 0.0.36)
        e_ = _inp(bk, EXIT_RX)
        em = e_[0] if e_ else None
    if (imp is None or not em) and h and not _recalculated(bk):
        return _item("terminal_reconcile", "review", "the implied multiple could not be read " + _NOT_RECALC)
    if not em and not _inp(bk, EXIT_RX):                     # 0.0.33: no exit method (only when the user asks for one)
        if imp is None and h:
            return _item("terminal_reconcile", "review", "the implied multiple could not be read")
        return _item("terminal_reconcile", "pass", "Gordon growth only (no exit-multiple method asked for)"
                     + (f"; it implies {imp:.1f}x EBITDA" if imp is not None else ""))
    if imp is None or not em:
        return _item("terminal_reconcile", "fail", "the Gordon value's implied multiple or the exit multiple is missing")
    gap = abs(imp - em) / em
    e_ = _inp(bk, EXIT_RX)
    why = f"{e_[1]} {e_[2]}" if e_ else ""
    # the rule allows one value chosen and the other rejected in writing (dcf_md M26); 0.0.36 client gate (Juhayna):
    # the exit multiple's row said it was a cross-check the DCF cannot reconcile, and the check still failed it
    if gap > 0.5 and len(why) >= 60 and re.search(r"(?i)cross[- ]?check|not (?:relied|used|the basis)|reject|"
                                                  r"rests on|reference only|for comparison", why):
        return _item("terminal_reconcile", "pass", f"Gordon implies {imp:.1f}x against a {em:.1f}x exit multiple "
                     f"({gap:.0%} apart); the exit multiple is kept as a cross-check, with the reason in writing")
    if gap > 0.5:
        return _item("terminal_reconcile", "fail", f"Gordon implies {imp:.1f}x against a {em:.1f}x exit multiple "
                     f"({gap:.0%} apart): reconcile them, or write on the exit multiple's row that it is a cross-check the "
                     "value does not rest on, and why", e_[3] if e_ else "")
    return _item("terminal_reconcile", "pass", f"Gordon implies {imp:.1f}x against {em:.1f}x ({gap:.0%} apart)")


def _exit_peers(bk):
    e = _inp(bk, EXIT_RX)
    if not e:                                               # 0.0.33: the exit method is used only when asked for
        return _item("exit_peers", "pass", "no exit-multiple method: the terminal value is Gordon growth")
    t = f"{e[1]} {e[2]}"
    es = _inp(bk, r"^exit multiple source|^exit_multiple_source")      # the peer set is often on its own row
    if es:
        t += f" {es[1]} {es[2]} " + str(_cell_text(bk, es[3]))
    for ws, r, lab in _rows(bk, r"research"):          # the research tab carries the reason a peer set was given in
        if re.match(r"exit multiple", lab, re.I):
            t += " " + str(ws.cell(r, 4).value or "")
    named = re.findall(r"\b[A-Z][A-Za-z.&]{1,}\s*(?:\(\w+\)\s*)?[:=]?\s*\d{1,2}(?:\.\d{1,2})?\s?x\b", t)
    if len(named) >= 2 or re.search(r"peer (set|median|group)[^.]{0,80}\b[A-Z]{2,5}\b", t):
        return _item("exit_peers", "pass", f"{len(named)} peers named", e[3])
    comps = _comps_peers(bk)
    if comps >= 2 and re.search(r"peer|comps|median|average", t, re.I):
        return _item("exit_peers", "pass", f"{comps} peers with their EV/EBITDA on the comps tab", e[3])
    return _item("exit_peers", "fail", f"exit multiple '{e[1][:60]}' names no peer set: give each peer's EV/EBITDA and the "
                 "date (answer exit_multiple_source)", e[3])


def _rf_consistent(bk):
    rf = _inp(bk, r"^risk[- ]?free")
    if rf and rf[0] is None and not _recalculated(bk):
        return _item("rf_consistent", "review", "the risk-free rate could not be read " + _NOT_RECALC)
    if not rf or rf[0] is None:
        return _item("rf_consistent", "fail", "no risk-free rate on the inputs tab")
    seen, crp = set(), 0.0
    for ws, r, lab in _rows(bk, r"research"):
        if re.match(r"country risk premium", lab, re.I):
            m = re.match(r"\s*([\d.]+)\s*%", str(ws.cell(r, 2).value or ""))
            crp = float(m.group(1)) / 100 if m else crp
        if re.match(r"(terminal )?risk.?free", lab, re.I):
            m = re.match(r"\s*([\d.]+)\s*%", str(ws.cell(r, 2).value or ""))
            if m and not lab.lower().startswith("terminal"):
                seen.add(round(float(m.group(1)) / 100, 4))
    off = [v for v in seen if abs(v - rf[0]) > 0.0005 and f"{v * 100:.2f}" not in rf[2]
           and not (crp and abs(v + crp - rf[0]) <= 0.0006 and re.search(r"country risk premium", rf[2], re.I))]
    if off:
        return _item("rf_consistent", "fail", f"risk-free is {rf[0]:.2%} on Inputs but {off[0]:.2%} on the research tab: "
                     "one dated yield, referenced everywhere", rf[3])
    return _item("rf_consistent", "pass", f"risk-free {rf[0]:.2%} on every tab", rf[3])


def _research_sourced(bk):
    unsourced = []
    heads = r"^(risk free|beta unlevered|cost of debt|terminal growth|exit multiple|ebitda margin|da pct|capex pct|nwc pct)"
    for ws in bk.v.worksheets:
        if not re.search(r"research", ws.title, re.I):
            continue
        rows = list(ws.iter_rows(min_row=5, max_col=13, values_only=True))
        for i, row in enumerate(rows):
            lab = row[0] if isinstance(row[0], str) else ""
            if not re.match(heads, lab.lower().replace("_", " ")):
                continue
            kids = []
            for nxt in rows[i + 1:]:
                if nxt[0]:
                    break
                kids.append(nxt)
            have = bool(row[7]) or any(k[7] for k in kids)
            why = str(row[3] or "")
            if not have and not _sourced("", why) and (row[2] or "") not in ("derived",):
                unsourced.append(lab)
    if unsourced:
        return _item("research_sourced", "fail", "the research tab shows no source for: " + ", ".join(unsourced[:6]))
    return _item("research_sourced", "pass", "every headline assumption carries a source on the research tab")


def _own_gates(bk):
    blocks, reviews = [], 0
    for ws in bk.v.worksheets:
        if not re.search(r"research", ws.title, re.I):
            continue
        for row in ws.iter_rows(min_row=5, max_col=13, values_only=True):
            f = str(row[6] or "")
            if f.startswith("BLOCK"):
                blocks.append(f[:70])
            elif f.startswith("REVIEW"):
                reviews += 1
    if blocks:
        return _item("own_gates", "fail", f"the engine's own release gate blocked this model ({len(blocks)}): {blocks[0]}")
    return _item("own_gates", "pass", "no open release-gate block")


def _history_tie(bk):
    out = []
    da, dh = _inp(bk, r"^depreciation and amortisation / revenue$"), _inp(bk, r"^depreciation and amortisation / revenue, last")
    # the reason for a fade can sit on either row: the Juhayna model said why D&A rises on the last-year row ("as the
    # new assets are commissioned") and was failed for an unexplained fade (0.0.36 client gate)
    why_da = " ".join([da[1], da[2], dh[1], dh[2]]) if da and dh else ""
    if da and dh and da[0] and dh[0] and abs(da[0] - dh[0]) / dh[0] > 0.35 and not re.search(
            r"step.?down|because|as the|rolls? off|commission|asset base", why_da, re.I):
        out.append(f"D&A {da[0]:.1%} of revenue in the first forecast year against {dh[0]:.1%} in the last, "
                   f"unexplained ({da[3]})")
    ce, dd = _inp(bk, r"^capital expenditure / revenue, last forecast"), _inp(bk, r"^depreciation and amortisation / revenue$")
    ch = _inp(bk, r"^capital expenditure / revenue, last hist")
    split = _inp(bk, r"^terminal capex, growth part")
    if ce and dd and ce[0] and dd[0] and re.search(r"solve|plug|steady", ce[1], re.I) and not (
            split and re.search(r"maintenance", ce[1], re.I)) and (
            ce[0] > 1.75 * dd[0]):          # D&A plus what growth needs at the return on new capital; beyond it is a plug
        out.append(f"terminal capex {ce[0]:.1%} of revenue is {ce[0] / dd[0]:.1f}x D&A ({dd[0]:.1%})"
                   + (f" and {ce[0] / ch[0]:.0f}x the last actual {ch[0]:.1%}" if ch and ch[0] else "")
                   + f", set by a solve: show maintenance plus growth capex and why history does not carry ({ce[3]})")
    if out:
        return _item("history_tie", "fail", "; ".join(out) + ": show maintenance plus growth capex and tie D&A to the base",
                     re.findall(r"\(([^()]*![A-Z]+\d+)\)", out[0])[-1])
    return _item("history_tie", "pass", "D&A and capex tie to the historical base")


def _gap_explained(bk):
    """A value more than 25% from the market price is wrong until a written, quantified reason says otherwise."""
    flag = bk.name("mc_gap_flag")
    gap = _num(bk.name("mc_gap_worst"))
    if not (isinstance(flag, str) and flag.strip().upper().startswith("REVIEW")) and not (gap and gap > 0.25):
        return _item("gap_explained", "pass", "within 25% of the market, or no market price given")
    reason = ""
    for ws in bk.v.worksheets:
        if re.search(r"research", ws.title, re.I):
            for row in ws.iter_rows(min_row=5, max_col=13, values_only=True):
                t = str(row[3] or "")
                if "the reason given:" in t:
                    reason = t.split("the reason given:", 1)[1]
    if len(reason.strip()) >= 60 and re.search(r"\d", reason):
        return _item("gap_explained", "pass", "the gap to the market has a written, quantified reason")
    return _item("gap_explained", "fail", "the value is more than 25% from the market price with no written, quantified "
                 "reason: answer reason_market with the drivers in numbers (how much is growth, margin, WACC, share "
                 "count, net debt) and the evidence, or fix the inputs until the gap closes",
                 "{}!{}".format(*bk.names["mc_gap_worst"]) if "mc_gap_worst" in bk.names else "")


def _spread_filled(bk):
    """The historical spread must carry the core lines for every historical year: an MD opens it first."""
    core = {"revenue": r"^revenue|^net sales|^sales$", "operating profit": r"operating (profit|income)|^ebit\b|^ebitda",
            "D&A": r"depreciation|amortis|amortiz", "capex": r"capex|capital expenditure|purchase of property",
            "working capital": r"receivable|payable|inventor|working capital"}
    sheets = [ws for ws in bk.v.worksheets if re.search(r"^spread|historical", ws.title, re.I)]
    if not sheets:
        return _item("spread_filled", "review", "no Spread or Historicals tab: the DCF carries no history to check")
    missing = []
    for what, rx in core.items():
        ok = False
        for ws in sheets:
            for r in range(1, min(ws.max_row, 300) + 1):
                # any label in the first columns: a scanned spread prints the line as filed (Arabic) in A and the
                # standard line in B (0.0.36 gate, dcf-egp: "Revenue" in B with both years beside it read as empty)
                hit = [c for c in range(1, 4) if isinstance(ws.cell(r, c).value, str)
                       and re.search(rx, ws.cell(r, c).value.strip(), re.I)]
                if not hit:
                    continue
                lc = hit[0]
                vals = [ws.cell(r, c).value for c in range(lc + 1, min(ws.max_column, lc + 11) + 1)]
                nums = [v for v in vals if isinstance(v, (int, float)) and not isinstance(v, bool)]
                if len(nums) >= 2 and sum(1 for v in nums if v) >= 2:
                    ok = True
                    break
            if ok:
                break
        if not ok:
            missing.append(what)
    spread = next((ws for ws in sheets if re.search(r"^spread", ws.title, re.I)), None)
    if spread is not None:
        n = sum(1 for r in range(1, min(spread.max_row, 300) + 1)
                if any(isinstance(spread.cell(r, c).value, (int, float)) for c in range(3, 8)))
        if n < 4:
            missing.append(f"the Spread tab itself ({n} filled rows)")
    if missing:
        return _item("spread_filled", "fail", "the historical spread is empty or zero for: " + ", ".join(missing) +
                     ": every core line needs its filed figures for each historical year")
    return _item("spread_filled", "pass", "the spread carries revenue, operating profit, D&A, capex and working capital")


_MARKET_WORDS = r"(market (size|growth|forecast|cagr)|tam\b|industry report|consensus|guidance|bottom-up|penetration|population|third-party|analyst)"


def _market_driven(bk):
    """Revenue growth must come from the market (size and growth, consensus, guidance) or a driver build (customers x
    price, volume x price, population x penetration), with history only as a sanity check. 'The median of the last
    reported years' as the only source is the extrapolation an MD rejects."""
    drv = _inp(bk, r": growth, first forecast year") if _inp(bk, r"\(1 \+ volume growth\)") else None
    g = _inp(bk, r"revenue growth, first forecast year|revenue growth, each forecast year") or _inp(bk, r"revenue growth|^growth")
    if drv is not None and (_sourced(drv[1], drv[2]) or re.search(_MARKET_WORDS, f"{drv[1]} {drv[2]}", re.I)):
        return _item("market_driven", "pass", "revenue is built from sourced business drivers (" + drv[3] + ")")
    if g is None:
        return _item("market_driven", "review", "no revenue growth input found to test")
    txt = f"{g[1]} {g[2]}"
    if re.search(_MARKET_WORDS, txt, re.I) and _sourced(g[1], g[2]):
        return _item("market_driven", "pass", "revenue growth starts from a sourced market view (" + g[3] + ")")
    mk = _inp(bk, r"^market (cagr|growth)|^blended market|^market_cagr")     # the market view the growth is set against
    src = _inp(bk, r"^market (cagr |growth )?source|^market_cagr_source")
    tri = _inp(bk, r"^market triangulation|^market_triangulation")
    if mk and (src or tri) and re.search(_MARKET_WORDS + r"|weight|blend|imf|industry|research", " ".join(
            x for t in (mk, src, tri) if t for x in (t[1], t[2])), re.I):
        return _item("market_driven", "pass", "revenue growth is set against a blended market view (" + mk[3] + ")")
    return _item("market_driven", "fail", f"revenue growth at {g[3]} comes from the company's own history, not a sourced "
                 "market view: give market_cagr (blended third-party market growth, consensus and guidance, weights shown) "
                 "with market_cagr_source, revenue_method (why this build for this business) and market_triangulation, "
                 "or build revenue from drivers")


VAL_DATE = re.compile(r"^(valuation|value) date\s*(\([^)]*\))?\s*:?$", re.I)


def _date_of(v):
    """A cell value as a date: a date cell, an ISO date, or a written one ("31 Dec 2026", "14 December 2026")."""
    import datetime as dt
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    if not isinstance(v, str) or not re.search(r"\d", v):
        return None
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", v)
    if m:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    if not re.search(r"[A-Za-z]{3}", v) or not re.search(r"\b(19|20)\d\d\b", v):
        return None                                   # "2026" or "30/09" alone is not a whole date
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", re.sub(r"[,\s]+", " ", v.strip()))
    for fmt in ("%d %b %Y", "%d %B %Y", "%b %d %Y", "%B %d %Y", "%d-%b-%Y"):
        try:
            return dt.datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    return None


def _valuation_dates(bk):
    """Every cell labelled as the valuation date, on any tab: [(where, date)]. The value is the first cell after
    the label in its row."""
    out = []
    for ws in bk.v.worksheets:
        for row in ws.iter_rows(max_row=min(ws.max_row, 400), max_col=min(ws.max_column, 8)):
            for i, c in enumerate(row[:3]):
                if isinstance(c.value, str) and VAL_DATE.match(c.value.strip()):
                    nxt = next((x for x in row[i + 1:i + 5] if x.value not in (None, "")), None)
                    d = _date_of(nxt.value) if nxt is not None else None
                    if d is not None:
                        out.append((f"{ws.title}!{nxt.coordinate}", d))
                    break
    return out


def _one_date(bk):
    """0.0.35 live DCF: the Cover said 31 Dec 2026 (typed) while the Valuation tab discounted from 14 Dec 2026."""
    found = _valuation_dates(bk)
    if not found:
        return _item("one_date", "n/a", "no cell is labelled valuation date")
    dates = sorted({d for _w, d in found})
    if len(dates) == 1:
        return _item("one_date", "pass", f"valuation date {dates[0]:%d %b %Y} in {len(found)} place(s)")
    said = ", ".join(f"{w} {d:%d %b %Y}" for w, d in found[:6])
    return _item("one_date", "fail", f"the valuation date differs between tabs ({said}): keep one valuation date "
                 "cell (name it valuation_date) and make every other one a formula that links to it",
                 where=found[0][0])


def _stale_data(bk):
    """The valuation date is today; the last actual year must be recent, and no year already past may be labelled E.
    Dec 2026: an Edita model showed 2025E because its sources stopped at FY2024."""
    vd, at = None, ""
    for ws in bk.v.worksheets:
        if ws.title.lower() != "cover":
            continue
        for row in ws.iter_rows(max_row=30, max_col=4):
            cells = [c for c in row if c.value not in (None, "")]
            if len(cells) >= 2 and isinstance(cells[0].value, str) and cells[0].value.strip().lower() in ("date", "valuation date") and _date_of(cells[1].value):
                vd, at = _date_of(cells[1].value), f"{ws.title}!{cells[1].coordinate}"
    last = None
    for ws in bk.v.worksheets:
        if not re.match(r"^(historicals?|spread)$", ws.title, re.I):
            continue
        for row in ws.iter_rows(max_row=8, values_only=True):
            ys = [int(m[1]) for c in row if isinstance(c, str) and (m := re.match(r"^FY\s?(\d{4})A?$", c.strip()))]
            if ys:
                last = max(last or 0, max(ys))
    if vd is None or last is None:
        return _item("stale_data", "review", "no valuation date or last actual year could be read")
    months = (vd.year - last) * 12 + vd.month - 12
    past_e = []
    for ws in bk.v.worksheets:
        if ws.title.upper() != "DCF":
            continue
        for row in ws.iter_rows(max_row=6, values_only=True):
            past_e += [c for c in row if isinstance(c, str) and (m := re.match(r"^(\d{4})E$", c.strip())) and int(m[1]) < vd.year]
    if months > 15 or past_e:
        return _item("stale_data", "fail", f"the last actual year is FY{last} and the valuation date is {vd}: "
                     + (f"{', '.join(past_e)} is already past but labelled as an estimate. " if past_e else "")
                     + "research the latest annual results and the latest interim or LTM results before building", at)
    return _item("stale_data", "pass", f"last actual FY{last}, valuation date {vd}")


_ROLES = (("a summary or output tab", r"summary|dashboard|output"), ("an inputs or assumptions tab", r"inputs?|assumptions?"),
          ("a historicals or spread tab", r"historicals?|spread"), ("a DCF tab", r"\bdcf\b"),
          ("a sensitivities or reverse DCF tab", r"reverse|sens"), ("a multiples or comps tab", r"multiples?|comps?|precedent"))


def _structure(bk):
    """Tab roles a sound workbook has (structure_reference.md): summary, inputs, history, DCF, reverse DCF, multiples or
    comps, and a weighted triangulation of the methods on the summary."""
    titles = [ws.title for ws in bk.v.worksheets]
    missing = [name for name, rx in _ROLES if not any(re.search(rx, t, re.I) for t in titles)]
    tri = False
    for ws in bk.v.worksheets:
        if re.search(r"summary|dashboard", ws.title, re.I):
            for row in ws.iter_rows(max_row=120, max_col=8, values_only=True):
                if any(isinstance(c, str) and re.search(r"weight", c, re.I) for c in row):
                    tri = True
    if not tri:
        missing.append("a weighted triangulation of DCF, multiples and precedents on the summary")
    if missing:
        return _item("structure", "fail", "the workbook lacks " + "; ".join(missing))
    return _item("structure", "pass", "the tab structure covers summary, inputs, history, DCF, reverse DCF, comps and the weighted triangulation")


def _primary_method(bk):
    """Phase 17: pick a primary method and say why; an unexplained average of methods is not a conclusion."""
    for ws in bk.v.worksheets:
        if re.search(r"summary|dashboard|output", ws.title, re.I):
            for row in ws.iter_rows(max_row=150, max_col=4, values_only=True):
                if isinstance(row[0], str) and re.search(r"primary method", row[0], re.I) and len(str(row[1] or "")) >= 30:
                    return _item("primary_method", "pass", "the summary names the primary method and why")
    return _item("primary_method", "fail", "the summary does not name a primary method with its reason")


def _football_complete(bk):
    """Phase 17: one bar per method (DCF, trading comps, precedents, 52-week range, broker targets) and the price line."""
    labels = []
    for ws in bk.v.worksheets:
        if re.search(r"summary|dashboard|output", ws.title, re.I):
            for row in ws.iter_rows(max_row=200, max_col=2, values_only=True):
                if isinstance(row[0], str):
                    labels.append(row[0].lower())
    text = " | ".join(labels)
    need = [("DCF", r"dcf"), ("trading comps", r"trading multiples|trading comps"), ("precedents", r"precedent"),
            ("the 52-week range", r"52-week"), ("the broker target range", r"broker target")]
    missing = [n for n, rx in need if not re.search(rx, text)]
    if missing:
        return _item("football_complete", "fail", "the football field lacks " + ", ".join(missing))
    return _item("football_complete", "pass", "the football field covers every method and the market ranges")


def _wacc_build(bk):
    """The arithmetic of the discount rate, wherever the workbook keeps it. Edita, Dec 2026: a free-built model counted tax
    twice in the cost of debt (87.8% after tax), used the 22% risk-free rate as the cost of debt, and showed a 38% WACC."""
    want = {"rf": r"^risk[- ]?free( rate)?\b", "kd": r"^(pre[- ]?tax cost of debt|cost of debt( \(pre[- ]?tax\))?|pre[- ]?tax kd)$",
            "kd_at": r"^(after|post)[- ]?tax cost of debt|^cost of debt \((after|post)[- ]?tax\)|^(after|post)[- ]?tax kd",
            "tax": r"^(effective |marginal |statutory )?tax rate\b", "ke": r"^cost of equity\b",
            "wacc": r"^(wacc|weighted average cost of capital)$"}
    got: dict = {}
    taxes: list = []                       # every tax rate the workbook shows: the cost of debt uses the marginal one
    for ws in bk.v.worksheets:
        for r in range(1, min(ws.max_row, 400) + 1):
            lc, lab = _label_at(ws, r)                     # labels in column B or C too (0.0.36 gate)
            if not lab:
                continue
            lc = max(lc, 1)
            if re.search(want["tax"], lab.strip(), re.I) and not re.search(r"\bon\b.*\bebit\b|\bmay differ\b", lab, re.I):
                tv = next((x for x in (_num(ws.cell(r, c).value) for c in range(lc + 1, lc + 4)) if x is not None), None)
                if tv is not None and 0 < (tv / 100 if abs(tv) > 1.5 else tv) < 1:
                    taxes.append(tv / 100 if abs(tv) > 1.5 else tv)
            name = re.sub(r"\s*\((?:%|x|m|usd|eur|egp|[a-z]{3}(?: m)?|pct|percent)\)\s*:?\s*$", "", lab.strip(), flags=re.I).strip(" :")
            for k, rx in want.items():
                if k in got or not re.search(rx, name, re.I):
                    continue
                for c in range(lc + 1, lc + 5):
                    v = _num(ws.cell(r, c).value)
                    if v is not None:
                        got[k] = (v / 100 if abs(v) > 1.5 else v, f"{ws.title}!{get_column_letter(c)}{r}")
                        break
    g = {k: v[0] for k, v in got.items()}
    bad = []
    kd, at, t, rf, ke, w = (g.get(k) for k in ("kd", "kd_at", "tax", "rf", "ke", "wacc"))
    if kd is not None and at is not None:
        if at > kd + 1e-6:
            bad.append(f"after-tax cost of debt {at:.1%} is above the pre-tax {kd:.1%}")
        elif t is not None and 0 < t < 1 and abs(at - kd * (1 - t) ** 2) < abs(at - kd * (1 - t)) and \
                abs(at - kd * (1 - t) ** 2) <= 0.03 * max(at, 1e-9):
            bad.append(f"tax is counted twice in the cost of debt ({kd:.1%} pre-tax, {at:.1%} after tax at a {t:.0%} rate)")
        elif t is not None and 0 <= t < 1 and abs(at - kd * (1 - t)) > 0.002 + 0.02 * kd and not any(
                abs(at - kd * (1 - x)) <= 0.002 + 0.02 * kd for x in taxes):
            bad.append(f"after-tax cost of debt {at:.1%} is not {kd:.1%} x (1 - {t:.0%})")
    if kd is not None and rf is not None and kd <= rf + 0.0005:
        bad.append(f"the cost of debt {kd:.1%} is not above the risk-free rate {rf:.1%} (no credit spread)")
    lo = [x for x in (at, kd) if x is not None]
    if w is not None and ke is not None and lo and not (min(lo) - 0.002 <= w <= max(ke, max(lo)) + 0.002):
        bad.append(f"the WACC {w:.1%} is outside the cost of debt {min(lo):.1%} and the cost of equity {ke:.1%}")
    where = next((got[k][1] for k in ("kd_at", "kd", "wacc") if k in got), "")
    if bad:
        return _item("wacc_build", "fail", "; ".join(bad), where)
    if not (kd is not None or at is not None or w is not None):
        return _item("wacc_build", "pass", "no WACC build found to test (the structure check covers its absence)")
    return _item("wacc_build", "pass", "tax counted once, the cost of debt above the risk-free rate, the WACC between its parts", where)


def _reference_depth(bk):
    """Each sheet read against the closest reference sheet (reference_index): what a strong model's sheet carries and this
    one does not. Advisory: a missing block is a REVIEW line for the builder and the MD, not a failed gate."""
    from . import reference_index as RI
    gaps = RI.gaps(bk.v)
    if not gaps:
        return _item("reference_depth", "pass", "every sheet carries the blocks of its closest reference sheet")
    return _item("reference_depth", "review", "; ".join(f"{t} ({role}) lacks {', '.join(m)}" for t, role, m in gaps[:6]))


CUR = re.compile(r"^(?:model |reporting |valuation |presentation )?currency\b", re.I)


def _model_currency(bk) -> str:
    """The model currency's ISO code: the cell named dcf_currency, else an Inputs or Cover row labelled currency."""
    v = bk.name("dcf_currency")
    if isinstance(v, str) and re.fullmatch(r"\s*[A-Za-z]{3}\s*", v):
        return v.strip().upper()
    for ws in bk.v.worksheets:
        if not re.search(r"^(inputs?|cover)$", ws.title, re.I):
            continue
        for row in ws.iter_rows(max_row=min(ws.max_row, 120), max_col=min(ws.max_column, 6)):
            for i, c in enumerate(row[:3]):
                if isinstance(c.value, str) and CUR.match(c.value.strip()):
                    for x in row[i + 1:i + 5]:
                        m = re.search(r"\b([A-Z]{3})\b", str(x.value or ""))
                        if m:
                            return m.group(1)
    return _currency_in_labels(bk)


_CODES = ("USD", "EUR", "GBP", "JPY", "CHF", "CAD", "AUD", "EGP", "SAR", "AED", "KWD", "QAR", "NGN", "KES", "MAD", "ZAR",
          "INR", "CNY", "BRL", "MXN", "TRY", "IDR", "PKR")


def _currency_in_labels(bk) -> str:
    """No currency cell: the one currency the labels speak of ("EGP m", "Revenue (USD bn)", "Value per share ($)"),
    when exactly one does. Two (a USD model of an Egyptian company quoting EGP prices) is no answer."""
    seen = set()
    for ws in bk.v.worksheets[:12]:
        for row in ws.iter_rows(max_row=min(ws.max_row, 150), max_col=min(ws.max_column, 8)):
            for c in row:
                if isinstance(c.value, str) and len(c.value) < 120:
                    seen.update(re.findall(r"\b(" + "|".join(_CODES) + r")\b", c.value))
                    if re.search(r"\(\$\)|\$ ?(?:m|bn|mn|millions?|billions?)\b|US\$", c.value):
                        seen.add("USD")
    return seen.pop() if len(seen) == 1 else ""


_TG = re.compile(r"^\s*(?:terminal|perpetu\w*|long[- ]term) growth(?: rate)?(?: \(g\))?\s*$", re.I)


def _labelled_growth(bk):
    """No cell named dcf_g: the value beside a row labelled "Terminal growth rate" on the Inputs (or DCF) tab."""
    tabs = sorted(bk.v.worksheets, key=lambda ws: 0 if re.match(r"inputs?\b", ws.title, re.I) else 1)
    for ws in tabs:
        for row in ws.iter_rows(max_row=min(ws.max_row, 200), max_col=min(ws.max_column, 8)):
            for i, c in enumerate(row[:3]):
                if isinstance(c.value, str) and _TG.match(c.value):
                    for x in row[i + 1:i + 5]:
                        v = _num(x.value)
                        if v is not None and 0 <= v < 0.2:
                            return v
    return None


def _states_growth(row) -> bool:
    """A Cover row that gives terminal growth with its reason, in one cell or across the row ("Terminal growth (g)" |
    5.0% | "Egypt's long-run inflation near 7% plus 3% real growth"): the growth named and six words or more of text."""
    text = " ".join(str(c.value) for c in row if isinstance(c.value, str))
    return bool(re.search(r"terminal growth|perpetu\w* growth|long[- ]term growth", text, re.I)) and len(text.split()) >= 6


GROWTH_GRID = r"wacc.*(\\|x|by|vs|against).*(terminal )?growth|growth.*(\\|x|by|vs|against).*wacc"
REF_GAP = 0.015             # a rate this far from meshpool's reference is flagged so the Cover says why


def _axes(bk, ws, r):
    """The two axes of the grid titled on row r: the numbers across one header row and down one label column (rates
    as fractions), [] for each it cannot find."""
    v = bk.v[ws.title]

    def rate(x):
        x = _num(x)
        return None if x is None else (x / 100 if 1 < abs(x) < 60 else x)
    across, down = [], []
    for rr in range(r + 1, r + 5):
        row = [rate(v.cell(row=rr, column=c).value) for c in range(2, 13)]
        row = [x for x in row if x is not None and -0.05 < x < 0.6]
        if len(row) >= 3:
            across = row
            for cc in range(1, 4):
                col = [rate(v.cell(row=k, column=cc).value) for k in range(rr + 1, rr + 12)]
                col = [x for x in col if x is not None and -0.05 < x < 0.6]
                if len(col) >= 3:
                    down = col
                    break
            break
    return across, down


def _terminal_growth(bk):
    """Owner, 15 Dec 2026: terminal growth is the modeller's judgement, argued and shown with its sensitivity (WACC x
    terminal growth around the base rate). meshpool's reference for the currency (terminal_rule) is a benchmark: a rate
    far from it is flagged for the Cover to explain, never replaced."""
    from . import terminal_rule as TR
    g = _num(bk.name("dcf_g"))
    if g is None:
        g = _num(bk.name("terminal_growth"))
    if g is None:
        g = _labelled_growth(bk)                  # a DCF built by hand: the labelled row (0.0.36 gate runs)
    if g is None:
        return _item("terminal_growth", "fail", "no terminal growth could be read: name the Inputs cell dcf_g")
    g = g / 100 if abs(g) > 1 else g
    w = _num(bk.name("dcf_wacc_t")) or _num(bk.name("dcf_wacc"))
    where = "{}!{}".format(*bk.names["dcf_g"]) if "dcf_g" in bk.names else ""
    if w is not None and g >= w:
        return _item("terminal_growth", "fail", f"terminal growth {g:.1%} is not below the {w:.1%} WACC", where)
    inp = _inp(bk, r"^(terminal|long[- ]term|perpetu\w*) growth")
    reason = " ".join(x for x in (inp[1], inp[2]) if x and x != "None").strip() if inp else ""
    covers = [ws for ws in bk.v.worksheets if re.search(r"^(cover|summary)\b", ws.title.strip(), re.I)]
    said = [row for ws in covers for row in ws.iter_rows(max_row=min(ws.max_row, 150), max_col=min(ws.max_column, 12))
            if _states_growth(row)]
    if len(reason) < 15 and not said:
        return _item("terminal_growth", "fail", f"terminal growth {g:.1%} has no reason: write the argument (long-run "
                     "inflation and real growth in the model's currency) beside dcf_g and on the Cover", where)
    note = "" if said or not covers else "; the Cover does not give the rate and why yet"
    hits = list(bk.find(GROWTH_GRID))[:20]
    axis = None
    for ws, r, _lab in hits:
        across, down = _axes(bk, ws, r)
        cand = [x for x in (across, down) if x]
        if not cand:
            continue
        no_w = [x for x in cand if w is None or not any(abs(y - w) < 0.0006 for y in x)]
        axis = min(no_w or cand, key=lambda x: sum(x) / len(x))     # growth sits below the WACC
        break
    if axis is not None and not (min(axis) - 0.0005 <= g <= max(axis) + 0.0005):
        return _item("terminal_growth", "fail", f"the WACC x terminal growth grid runs {min(axis):.1%} to {max(axis):.1%} "
                     f"and does not bracket the base {g:.1%}: centre it on dcf_g", where)
    grid = f", the grid runs {min(axis):.1%} to {max(axis):.1%}" if axis else ""
    cur = _model_currency(bk)
    if cur:
        r = TR.rule(cur, "", w)
        if abs(g - r["value"]) > REF_GAP:
            return _item("terminal_growth", "review", f"terminal growth {g:.1%} is a judgement{grid}; meshpool's reference "
                         f"for {cur} is {r['value']:.1%} ({r['reason']}) The Cover should say why the rate differs by "
                         f"{abs(g - r['value']) * 100:.1f} points" + note, where)
        if note:
            return _item("terminal_growth", "review", f"terminal growth {g:.1%}, argued{grid}" + note, where)
        return _item("terminal_growth", "pass", f"terminal growth {g:.1%}, argued{grid}; near meshpool's {cur} reference "
                     f"of {r['value']:.1%}", where)
    return _item("terminal_growth", "review" if note else "pass", f"terminal growth {g:.1%}, argued{grid} (no "
                 "dcf_currency, so no reference to compare)" + note, where)


def _text_reference(bk):
    """0.0.35 live DCF: the Cover's "Value per share (exit multiple)" held the text 'Valuation!$B$58' and showed no number.
    meshpool now turns such a cell into its formula at the end of the turn (xl_values.link_text_refs); this catches a
    workbook that never went through that step."""
    from meshpool_harness import xl_cells as XC
    hits = XC.text_refs(bk.f)
    if hits:
        return _item("text_reference", "fail", "; ".join(f"{s}!{c} reads '{t}'" for s, c, t, _f in hits[:5]) +
                     f": make each a formula ({hits[0][3]}) so the cell shows the number", f"{hits[0][0]}!{hits[0][1]}")
    return _item("text_reference", "pass", "every linked cell is a formula")

CHECKS = (_bridge_ties, _shares_sourced, _terminal_reconcile, _exit_peers, _rf_consistent, _research_sourced, _own_gates,
          _history_tie, _gap_explained, _spread_filled, _market_driven, _stale_data, _structure, _primary_method, _football_complete, _wacc_build, _reference_depth, _one_date,
          _terminal_growth, _text_reference)
