"""Corporate structure and events: subsidiaries and their ownership, associates and joint ventures, minority buyouts,
acquisitions and disposals, new facilities and material financing in the last 24 months, each dated and sourced, and
their effect on the value per share.

The Edita run (Dec 2026) missed that Edita had bought out the minorities of its Moroccan subsidiary (78.7% to 99.02%,
3 Dec 2026), consolidates its Iraqi snacks maker (51% since September 2025; an earlier
build valued it as a 49% associate) and took a USD 25 m IFC loan to double Iraq output. Events like these
change the equity bridge, not only the memo:

- a minority buyout removes that part of the minorities' claim and costs cash (or debt);
- a stake in an associate or joint venture is an investment line (equity-method carrying value or market value),
  never consolidated;
- new debt goes into net debt;
- an event after the balance-sheet date is a labelled bridge line on the Corporate events tab.
An event that cannot be quantified from what was found is an open DCF point, named.

    events, why = clean(answers["corporate_events"])          # the agent's research, each item dated and sourced
    events += read_text(press_release_text, source, date)     # or read from recorded press releases
    lines = effects(events, fin, A)                            # bridge lines, open points
    write_sheet(wb, lines, cur)                                # the tab, and the bridge names redirected through it
    apply_params(p, A)                                         # the same in the Python market check
"""
from __future__ import annotations

import datetime as dt
import re

TYPES = ("minority_buyout", "acquisition", "disposal", "associate", "joint_venture", "subsidiary", "financing",
         "facility", "buyback", "share_issue", "other")
MIN_SOURCE = 12
INHERIT = ("fx_rate", "fx_source", "nci_part", "value_m", "value_basis", "in_statements", "consideration_m")
WINDOW_DAYS = 730
QUERIES = ("{c} investor relations press release", "{c} acquisition stake", "{c} increases ownership subsidiary",
           "{c} associate joint venture stake", "{c} loan financing IFC EBRD bond", "{c} new plant factory production line",
           "{c} disposal sale of subsidiary")


def research_ask(company: str) -> str:
    """The open point when no corporate events were researched: what to search and how to pass it."""
    q = "; ".join(x.format(c=company or "the company") for x in QUERIES)
    return ("Corporate structure and events of the last 24 months were not researched: subsidiaries with ownership "
            "percentages, associates and joint ventures, minority buyouts, acquisitions, disposals, new facilities and "
            "material financing. Search the investor-relations press releases and news (" + q + "), check them "
            "against the latest filing's notes on subsidiaries and non-controlling interests, and pass them as answers "
            "corporate_events, each with its date and source; events after the balance-sheet date become bridge lines.")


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


def _share(v):
    x = _f(v)
    return x / 100 if x is not None and 1 < x <= 100 else x


def _date(v):
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except (TypeError, ValueError):
        return None


def clean(v) -> tuple[list | None, str]:
    """answers["corporate_events"]: a list of {type, date, entity, stake_before, stake_after, consideration_m,
    amount_m, currency, fx_rate, value_m, country, in_statements, source}. An item without a date or a source is set
    aside, with the reason."""
    items = v if isinstance(v, list) else [v] if isinstance(v, dict) else None
    if items is None:
        return None, "corporate_events must be a list of events, each with type, date, entity and source"
    out, bad = [], []
    flat = []
    for it in items:                                # a recorded press release: its text read here, its date and source
        if isinstance(it, dict) and it.get("text") and not it.get("type"):
            extra = {k: it[k] for k in INHERIT if it.get(k) is not None}
            got = read_text(str(it["text"]), str(it.get("source") or ""), str(it.get("date") or ""))
            if not got:
                bad.append(f"no event read in the text from {str(it.get('source') or 'an unnamed source')[:80]}")
            flat += [{**extra, **e} for e in got]
        else:
            flat.append(it)
    for it in flat:
        if not isinstance(it, dict):
            continue
        typ = str(it.get("type") or "other").strip().lower().replace(" ", "_")
        typ = typ if typ in TYPES else "other"
        ent = str(it.get("entity") or it.get("name") or "").strip()
        src = str(it.get("source") or "").strip()
        d = _date(it.get("date"))
        if not ent:
            bad.append("an event has no entity")
            continue
        if d is None or len(src) < MIN_SOURCE:
            bad.append(f"{ent}: needs a date (YYYY-MM-DD) and a source (press release or filing, with its date)")
            continue
        e = {"type": typ, "date": d.isoformat(), "entity": ent[:120], "source": src[:300]}
        for k in ("stake_before", "stake_after", "nci_part", "nci_bought"):
            if it.get(k) is not None:
                x = _share(it[k])
                if x is None or not 0 <= x <= 1:
                    bad.append(f"{ent}: {k} {it[k]!r} is not a share")
                else:
                    e[k] = x
        for k in ("consideration_m", "amount_m", "value_m", "fx_rate", "shares_m"):
            if it.get(k) is not None:
                x = _f(it[k])
                if x is None or x < 0:
                    bad.append(f"{ent}: {k} {it[k]!r} is not an amount")
                else:
                    e[k] = x
        for k in ("currency", "country", "lender", "counterparty", "note", "fx_source", "value_basis"):
            if it.get(k):
                e[k] = str(it[k]).strip()[:200]
        if isinstance(it.get("in_statements"), bool):
            e["in_statements"] = it["in_statements"]
        if typ in ("associate", "joint_venture") and (e.get("stake_after") or 0) >= 0.5:
            # 0.0.34 (the owner's Edita review): Iraq was valued as a 49% associate while Edita owns 51% and has
            # consolidated it since September 2025. Control is over half: a subsidiary, its revenue and debt already
            # in the group's statements, the other part a minority claim; never an investment line on top.
            e["type"] = "subsidiary"
            e["note"] = (f"Recorded as {typ.replace('_', ' ')}, but {e['stake_after']:.0%} is control: consolidated, "
                         "so its results are in the statements and the rest is non-controlling interest. "
                         + str(e.get("note") or "")).strip()
        out.append(e)
    return (out or None), "; ".join(bad)


# ------------------------------------------------------------------------------------------------ reading releases
_AMT = r"(?:us\$|\$|usd\s?)\s?(\d+(?:\.\d+)?)\s?(m|mn|million|bn|billion)\b"


def read_text(text: str, source: str, date: str = "") -> list:
    """Events read from a press release or news text, word for word (the quote kept in note)."""
    out = []
    sents = [" ".join(x.split()) for x in re.split(r"(?<=[.!?])\s+|\n+", text or "")]
    for i, s in enumerate(sents):
        low = s.lower()
        if not s:
            continue
        start = len(out)
        m = re.search(r"(?:increas\w*|rais\w*|tak\w*)\s+(?:its\s+)?(?:ownership|stake|shareholding|holding)\s+in\s+(.+?)"
                      r"\s+to\s+(\d+(?:\.\d+)?)\s?%", s, re.I)
        if m:
            e = {"type": "minority_buyout", "entity": m.group(1).strip(" ,"), "stake_after": float(m.group(2)) / 100}
            cp = re.search(r"(?:acquir\w*|bought|purchas\w*)\s+(.+?)'s\s+(\d+(?:\.\d+)?)\s?%", s, re.I)
            if cp:
                e["counterparty"] = cp.group(1).strip()
            fb = re.search(r"from\s+(?:about\s+|around\s+|approximately\s+)?(\d+(?:\.\d+)?)\s?%", s, re.I)
            if fb:
                e["stake_before"] = float(fb.group(1)) / 100
            out.append(e | {"note": s[:300]})
            continue
        m = re.search(r"(?:acquir\w*|bought|buy\w*|purchas\w*)\s+(.+?)'s\s+(\d+(?:\.\d+)?)\s?%\s+(?:stake\s+)?(?:in|of)\s+"
                      r"(.+?)(?:\s+through|\s+via|,|\.|$)", s, re.I)
        if m:
            out.append({"type": "minority_buyout", "entity": m.group(3).strip(), "counterparty": m.group(1).strip(),
                        "nci_bought": float(m.group(2)) / 100, "note": s[:300]})
            continue
        m = re.search(r"(?:holds?|owns?|has)\s+(?:a\s+)?(\d+(?:\.\d+)?)\s?%\s+(?:stake\s+)?(?:in|of)\s+(.+?)(?:,|\.|;|$)",
                      s, re.I)
        if m:
            pct = float(m.group(1)) / 100
            out.append({"type": "associate" if pct < 0.5 else "subsidiary", "entity": m.group(2).strip(),
                        "stake_after": pct, "note": s[:300]})
        a = re.search(_AMT + r"[^.]{0,40}?\bloan\b|\bloan\b[^.]{0,30}?" + _AMT, low)
        if a:
            g = [x for x in a.groups() if x is not None]
            amt = float(g[0]) * (1000 if g[1] in ("bn", "billion") else 1)
            lender = re.search(r"\b(IFC|EBRD|EIB|AfDB|World Bank|[A-Z][A-Za-z]+ Bank)\b", s)
            out.append({"type": "financing", "entity": (lender.group(1) if lender else "loan"), "amount_m": amt,
                        "currency": "USD", "note": s[:300]})
        sh = re.search(r"(?:buy\s?back|repurchas\w*|cancel\w*)\s+(?:of\s+)?(?:up to\s+)?(\d+(?:\.\d+)?)\s?(million|m|mn)\s+"
                       r"(?:of\s+(?:its|the company's)\s+)?(treasury\s+)?shares|(?:issu\w*|offer\w*|allot\w*)\s+(\d+(?:\.\d+)?)\s?"
                       r"(million|m|mn)\s+new\s+shares", s, re.I)
        if sh:
            if sh.group(1):
                out.append({"type": "buyback", "entity": "treasury shares cancelled" if sh.group(3) else "share buyback",
                            "shares_m": float(sh.group(1)), "note": s[:300]})
            else:
                out.append({"type": "share_issue", "entity": "new shares", "shares_m": float(sh.group(4)), "note": s[:300]})
        if re.search(r"production (?:started|began|commenced)|inaugurat\w+|new (?:plant|factory|production line|facility)"
                     r"|doubl\w+ (?:its |the )?(?:output|capacity)", low):
            from . import event_reader as ER
            name = ER.facility_name(s)
            if name:                                  # a heading or a fragment with no subject is not an event
                out.append({"type": "facility", "entity": name, "note": s[:300]})
        # the country by its name or adjective ("Iraqi", "Moroccan"), in the event's sentence or the two after it
        # ("... Tuama Jebur Abbas, based in Baghdad. Local cake production started in Iraq ...")
        from . import markets as MK
        c = MK.country_in(s) or MK.country_in(" ".join(sents[i + 1:i + 3]))
        for e in out[start:]:
            if c and "country" not in e:
                e["country"] = c
    from . import markets as MK
    for e in out:
        c = MK.country_in(e.get("note", ""))          # an event read before the context step: its own sentence
        if c and "country" not in e:
            e["country"] = c
        e.setdefault("date", date)
        e.setdefault("source", source)
    return out


def merge(events: list) -> list:
    """One item per (type, entity): the newest kept, figures from the others filled in."""
    by = {}
    for e in sorted(events, key=lambda x: str(x.get("date") or ""), reverse=True):
        k = (e["type"], re.sub(r"\W+", " ", str(e.get("entity", "")).lower()).strip()[:40])
        if k in by:
            for kk, vv in e.items():
                by[k].setdefault(kk, vv)
        else:
            by[k] = dict(e)
    return list(by.values())


# ------------------------------------------------------------------------------------------------ effects
def effects(events: list, fin, A: dict, cur: str = "") -> list:
    """The bridge line for each event: {label, date, source, after_fye, d_debt, d_cash, d_inv, nci_frac,
    consideration (None: estimated in the sheet at the model's value of the stake), quantified, open, note}."""
    fye = _fye(fin)
    lines = []
    has_nci = bool(A.get("_nci_share")) or bool(fin.value("nci", fin.years[-1]))
    for e in sorted(events, key=lambda x: str(x.get("date") or "")):
        d = _date(e.get("date"))
        after = bool(d and fye and d > fye) and not e.get("in_statements")
        if d and fye and (fye - d).days > WINDOW_DAYS:
            continue
        ln = {"type": e["type"], "entity": e["entity"], "date": e.get("date"), "source": e.get("source", ""),
              "after_fye": after, "d_debt": 0.0, "d_cash": 0.0, "d_inv": 0.0, "nci_frac": 0.0, "d_shares": 0.0,
              "consideration": 0.0,
              "quantified": True, "open": "", "note": e.get("note", "")}
        fx = e.get("fx_rate") if (e.get("currency") and e.get("currency") != (fin.currency or cur)) else 1.0
        when = f" ({e.get('date')})"
        if e["type"] == "minority_buyout":
            sb, sa = e.get("stake_before"), e.get("stake_after")
            if sb is None and sa is not None and e.get("nci_bought"):
                sb = sa - e["nci_bought"]
            frac = (sa - sb) / (1 - sb) if sb is not None and sa is not None and sb < 1 else None
            part = e.get("nci_part", 1.0)                   # that subsidiary's part of the group's minorities
            ln["label"] = (f"Minority buyout: {e['entity']}{when}, " + (f"{sb:.1%} to {sa:.2%}" if frac is not None
                                                                         else "stake not given"))
            if not after:
                ln["label"] += ": in the statements"
            elif frac is None or not has_nci:
                ln["quantified"] = False
                ln["open"] = (f"{ln['label']}: " + ("the stake before and after is needed" if frac is None else
                              "the statements read show no non-controlling interests to reduce") + ".")
            else:
                ln["nci_frac"] = frac * part
                if e.get("consideration_m") is not None:
                    ln["consideration"] = e["consideration_m"] * (fx or 0)
                    ln["d_debt"] = ln["consideration"]          # cash paid, or debt raised: net debt up
                else:
                    ln["consideration"] = None                  # estimated in the sheet: the model's value of the stake
                    ln["quantified"] = False
                    ln["open"] = (f"{ln['label']}: the price paid was not disclosed; the bridge assumes the model's "
                                  "value of the stake bought (no gain or loss). Find the consideration.")
                if "nci_part" not in e:
                    ln["note"] = ("Assumed: this subsidiary carries all of the group's minorities (check the filing's "
                                  "note on non-controlling interests). ") + ln["note"]
        elif e["type"] in ("associate", "joint_venture"):
            ln["label"] = f"{'Associate' if e['type'] == 'associate' else 'Joint venture'}: " \
                          f"{e.get('stake_after', 0):.0%} of {e['entity']}{when}, equity-accounted, not consolidated"
            if e.get("in_statements"):
                ln["label"] += ": in the statements' investments"
            elif e.get("value_m") is not None and fx:
                ln["d_inv"] = e["value_m"] * fx
                ln["note"] = (f"At {e.get('value_basis') or 'equity-method carrying value'}. ") + ln["note"]
            else:
                ln["quantified"] = False
                ln["open"] = (f"{ln['label']}: its value is not in the model (the statements read show "
                              f"{'no' if not fin.value('associates', fin.years[-1]) else 'an'} associates line). Give "
                              "its carrying value or a market value (value_m)" + (
                                  f"; its {e['country']} country and currency risk sits in that value, not in the WACC"
                                  if e.get("country") else "") + ".")
        elif e["type"] == "financing":
            amt = e.get("amount_m")
            ln["label"] = f"New debt: {e['entity']} {e.get('currency', '')} {amt or '?'} m{when}"
            if not after:
                ln["label"] += ": in the statements"
            elif amt is None or not fx:
                ln["quantified"] = False
                ln["open"] = (f"{ln['label']}: " + ("the amount" if amt is None else
                              f"the {e.get('currency')}/{fin.currency or cur} rate (fx_rate, with its source)")
                              + " is needed to add it to net debt.")
            else:
                ln["d_debt"] = amt * fx
                ln["note"] = ("Added to net debt: the proceeds fund growth the forecast does not carry unless the value "
                              "drivers include it. ") + ln["note"]
        elif e["type"] in ("buyback", "share_issue"):
            n_, amt = e.get("shares_m"), e.get("amount_m")
            buy = e["type"] == "buyback"
            treasury = bool(re.search(r"(?i)treasury", f"{e['entity']} {e.get('note', '')}"))
            ln["label"] = (f"{'Share buyback' if buy else 'Share issue'}: {e['entity']} "
                           f"{'' if n_ is None else f'{n_:,.2f} m shares'}{when}").replace("  ", " ")
            if not after:
                ln["label"] += ": in the statements"
            elif buy and treasury and amt is None:
                ln["label"] += ": treasury shares, already outside the shares outstanding"
            elif n_ is None:
                ln["quantified"] = False
                ln["open"] = f"{ln['label']}: the number of shares is needed to change the share count."
            else:
                ln["d_shares"] = -n_ if buy else n_
                if amt is not None and fx:
                    ln["d_debt"] = (amt if buy else -amt) * fx      # cash paid out, or raised
                elif amt is not None:
                    ln["quantified"] = False
                    ln["open"] = (f"{ln['label']}: the share count is changed; the {e.get('currency')}/"
                                  f"{fin.currency or cur} rate is needed to put its cash in net debt.")
                else:
                    ln["quantified"] = False
                    ln["open"] = (f"{ln['label']}: the share count is changed; the cash "
                                  f"{'paid' if buy else 'raised'} is needed for net debt.")
        elif e["type"] == "facility":
            ln["label"] = f"New capacity: {e['entity'][:80]}{when}"
            ln["quantified"] = False
            ln["open"] = (f"{ln['label']}: in the value only if the volume drivers carry it; check the revenue build.")
        else:
            ln["label"] = f"{e['type'].replace('_', ' ').capitalize()}: {e['entity']}{when}"
            if after and e.get("consideration_m") is not None and e["type"] in ("acquisition", "disposal") and fx:
                sign = 1 if e["type"] == "acquisition" else -1
                ln["d_debt"] = sign * e["consideration_m"] * fx
                ln["quantified"] = False
                ln["open"] = (f"{ln['label']}: the price is in net debt; the business "
                              f"{'bought is not' if sign > 0 else 'sold is still'} in the forecast.")
            elif after:
                ln["quantified"] = False
                ln["open"] = f"{ln['label']}: effect on value not quantified."
        for k in ("d_debt", "d_cash", "d_inv", "nci_frac", "d_shares"):   # as typed on the sheet: Python and sheet agree
            ln[k] = round(float(ln[k]), 6)
        if ln["consideration"] is not None:
            ln["consideration"] = round(float(ln["consideration"]), 6)
        lines.append(ln)
    return lines


def _fye(fin):
    try:
        from engines.sheets.scanned import _valuation_dates
        return _valuation_dates(fin, {})[1]
    except Exception:  # noqa: BLE001 - a year number is enough
        return dt.date(int(fin.years[-1]), 12, 31)


# ------------------------------------------------------------------------------------------------ the sheet
def write_sheet(wb, lines: list, cur: str = "") -> dict:
    """The Corporate events tab: one bridge line per event (blue inputs with their source), and the bridge names
    (total_debt, cash, non_op_investments, nci_share / nci_claims) redirected through it so the DCF, the market
    check and the reverse DCF all use the values after the events."""
    from engines.sheets import builder as B
    if "Corporate events" in wb.sheetnames or not lines:
        return {}
    idx = wb.sheetnames.index("Inputs") + 1 if "Inputs" in wb.sheetnames else len(wb.sheetnames)
    ws = wb.create_sheet("Corporate events", idx)
    B.title(ws, "Corporate events: structure, deals and financing, and the equity bridge after them", 8)
    ws["A2"] = ("Each event is dated and sourced. Events after the balance-sheet date are bridge lines: they change net "
                "debt, investments and the minorities' claim the DCF subtracts. Events in the statements are listed "
                "for the record only.")
    r = 4
    B.header(ws, r, ["Event", "Date", "Net debt change (m)", "Investments added (m)", "Share of the minorities bought",
                     "Price paid (m)", "Source", "Note", "Shares change (m)"])
    r += 1
    ws.freeze_panes = f"B{r}"
    first = r
    names = set(wb.defined_names.keys())
    nci_mode = "nci_share" in names
    # the minorities' claim as the DCF's bridge measures it: (equity before minorities - investments) x their share
    eq_pre = ("(dcf_ev-total_debt_fs" + ("-lease_liabilities" if "lease_liabilities" in names else "")
              + ("+cash_fs" if "cash" in names else "") + ")")
    for ln in lines:
        ws.cell(row=r, column=1, value=ln["label"])
        ws.cell(row=r, column=2, value=ln.get("date"))
        for col, key, fmt in (("C", "d_debt", "usd"), ("D", "d_inv", "usd"), ("E", "nci_frac", "pct")):
            B.input_cell(ws, f"{col}{r}", round(float(ln[key]), 6), fmt)
        if ln["consideration"] is None:              # not disclosed: the model's value of the stake bought
            claim = (f"E{r}*nci_share_fs*{eq_pre}" if nci_mode else f"E{r}*nci_claims_fs")
            B._f(ws, f"F{r}", "=" + claim, "usd")
            B._f(ws, f"C{r}", f"=F{r}", "usd")
        else:
            B.input_cell(ws, f"F{r}", round(float(ln["consideration"]), 6), "usd")
        ws.cell(row=r, column=7, value=ln.get("source"))
        ws.cell(row=r, column=8, value=(ln.get("open") or ln.get("note") or "")[:400])
        B.input_cell(ws, f"I{r}", round(float(ln.get("d_shares") or 0.0), 6), "num")
        r += 1
    last = r - 1
    r += 1
    B.section(ws, r, "The equity bridge after the events (the names the DCF uses)", 8)
    r += 1
    out = {}

    def redirect(name, label, expr, fmt):
        nonlocal r
        if name not in names:
            return
        dest = next(iter(wb.defined_names[name].destinations))
        B.define_name(wb, name + "_fs", f"'{dest[0]}'!{dest[1]}")       # the figure before the events
        ws.cell(row=r, column=1, value=label)
        B._f(ws, f"C{r}", expr.format(n=name + "_fs"), fmt)
        B.define_name(wb, name, f"'Corporate events'!$C${r}")
        out[name] = f"'Corporate events'!C{r}"
        r += 1

    rng = lambda c: f"${c}${first}:${c}${last}"  # noqa: E731
    for nm in ("total_debt", "cash", "non_op_investments", "nci_share", "nci_claims", "diluted_shares"):
        if nm in names:
            dest = next(iter(wb.defined_names[nm].destinations))
            B.define_name(wb, nm + "_fs", f"'{dest[0]}'!{dest[1]}")
    redirect("total_debt", f"Debt after the events ({cur} m): before, plus the net debt changes",
             f"={{n}}+SUM({rng('C')})", "usd")
    redirect("non_op_investments", f"Investments after the events ({cur} m)", f"={{n}}+SUM({rng('D')})", "usd")
    if nci_mode:
        redirect("nci_share", "Minorities' share of the equity value after the buyouts",
                 f"={{n}}*(1-MIN(1,SUM({rng('E')})))", "pct")
    else:
        redirect("nci_claims", f"Minorities at book after the buyouts ({cur} m)",
                 f"={{n}}*(1-MIN(1,SUM({rng('E')})))", "usd")
    if any(ln.get("d_shares") for ln in lines):          # a buyback or an issue after the balance sheet
        redirect("diluted_shares", "Shares after the buybacks and issues (m)", f"={{n}}+SUM({rng('I')})", "num")
    ws.column_dimensions["A"].width = 70
    ws.column_dimensions["G"].width = 50
    ws.column_dimensions["H"].width = 70
    return out


def totals(lines: list) -> dict:
    return {"d_debt": sum(x["d_debt"] for x in lines if x["consideration"] is not None),
            "d_shares": sum(x.get("d_shares") or 0.0 for x in lines),
            "d_inv": sum(x["d_inv"] for x in lines), "nci_frac": min(1.0, sum(x["nci_frac"] for x in lines)),
            "est": [x for x in lines if x["consideration"] is None and x["nci_frac"]]}


def apply_params(p, A: dict):
    """The Python market check's parameters after the events (the sheet's redirected names, in numbers)."""
    lines = A.get("_event_lines") or []
    if not lines:
        return p
    from engines.sheets import market_check as MC
    t = totals(lines)
    nci_s0 = p.nci_s
    if p.nci_s:                                     # cash holds the investments here: they are taken out again
        eq_pre = MC.ev_of(p) - p.debt + p.cash - p.inv
        est = sum(x["nci_frac"] * nci_s0 * eq_pre for x in t["est"])
        p.nci_s = nci_s0 * (1 - t["nci_frac"])
    else:
        nci_b = p.nci_b
        est = sum(x["nci_frac"] * nci_b for x in t["est"])
        p.debt -= nci_b * t["nci_frac"]
    p.debt += t["d_debt"] + est
    p.cash += t["d_inv"]                            # investments sit with cash in the shadow DCF (rd_cash)
    p.inv += t["d_inv"]
    if t["d_shares"] and p.shares:
        p.shares = max(p.shares + t["d_shares"], 1e-9)
    return p


def value_effects(p0, lines: list, A: dict) -> list:
    """Each event's effect on the value per share: the value with the events up to it less the value before it."""
    import copy
    from engines.sheets import market_check as MC
    out, prev = [], MC.price_of(p0)
    acc = []
    for ln in lines:
        acc.append(ln)
        q = apply_params(copy.deepcopy(p0), {"_event_lines": list(acc)})
        v = MC.price_of(q)
        out.append({"label": ln["label"], "effect": v - prev, "quantified": ln["quantified"], "open": ln["open"]})
        prev = v
    return out


# ------------------------------------------------------------------------------------------------ the memo
def fill_fx(events: list, cur: str, lookup=None) -> None:
    """An amount in another currency (a USD loan of an EGP reporter) is converted at the rate of its own date, with
    that rate's source, when the research gave none; the rate a release states always wins. Without the internet the
    rate stays missing and the event an open point that names it."""
    if not cur:
        return
    if lookup is None:
        from engines.sheets import market_check as MC
        lookup = MC.lookup_fx_on
    for e in events:
        ccy = str(e.get("currency") or "").upper()
        if not ccy or ccy == cur.upper() or e.get("fx_rate") is not None or not any(
                e.get(k) is not None for k in ("amount_m", "consideration_m", "value_m")):
            continue
        try:
            got = lookup(ccy, cur.upper(), e.get("date") or "")
        except Exception as x:  # noqa: BLE001 - no rate: the event stays an open point naming it
            e.setdefault("note", "")
            e["note"] = (e["note"] + f" No {ccy}/{cur} rate for {e.get('date')} could be read ({str(x)[:60]}).").strip()
            continue
        if got and got.get("rate"):
            e["fx_rate"], e["fx_source"] = float(got["rate"]), got.get("source") or ""


def prepare(answers: dict, fin, A: dict, cur: str = "") -> dict:
    """The researched events (answers["corporate_events"]: items, or press-release texts with date and source),
    merged, and their bridge lines."""
    raw = (answers or {}).get("corporate_events")
    ev, why = clean(raw) if raw else (None, "")
    events = merge(ev or [])
    fill_fx(events, fin.currency or cur, A.get("_fx_lookup"))
    lines = effects(events, fin, A, cur) if events else []
    return {"events": events, "lines": lines, "set_aside": why, "researched": bool(ev)}


def value_effects(p0, lines: list) -> tuple:
    """Each event's effect on the value per share (the market check's DCF, that event alone), and all together."""
    import copy
    from engines.sheets import market_check as MC
    base = MC.price_of(p0)
    each = [MC.price_of(apply_params(copy.deepcopy(p0), {"_event_lines": [ln]})) - base for ln in lines]
    return each, MC.price_of(apply_params(copy.deepcopy(p0), {"_event_lines": lines})) - base, base


def memo(lines: list, each: list, total: float, base: float, cur: str = "") -> str:
    """One sentence per event with its effect on the value per share; the open points named."""
    if not lines:
        return ""
    parts = []
    for ln, d in zip(lines, each):
        if not ln["after_fye"]:
            parts.append(f"{ln['label']} (already in the balance sheet)")
            continue
        how = ("price not disclosed, so taken at the model's value of the stake: no gain or loss until it is found"
               if ln["consideration"] is None and ln["nci_frac"] else
               "" if ln["quantified"] or abs(d) >= 1e-9 else None)
        parts.append(f"{ln['label']}: not in the value yet (open point below)" if how is None else
                     f"{ln['label']}: {d:+,.2f} {cur} a share" + (f" ({how})" if how else ""))
    out = ("Corporate events since the last balance sheet (Corporate events tab, each dated and sourced): "
           + "; ".join(parts) + f". Together {total:+,.2f} {cur} a share ({base:,.2f} before them, "
           f"{base + total:,.2f} after).")
    opens = [ln["open"] for ln in lines if ln.get("open")]
    if opens:
        out += " Open DCF points: " + " ".join(opens)
    return out
