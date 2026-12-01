"""Deal recipe: an LBO / take-private model built in code, with the model supplying only the inputs.

Owner, Dec 2026, on a live run: the agentic sheets engine took 50 model calls and 860k tokens on "build an LBO for a
vertical SaaS take-private" and saved a workbook that failed 10 of its own checks (numbers typed into formulas, rows
that changed formula part way, a broken sensitivity grid). MBABench (arXiv 2605.22664) finds the same: agents fall
apart beyond a few chained calculations, so the arithmetic stays in code and the model proposes assumptions.

One model call returns the inputs (each with its source or "assumption" and a one-line rationale), then code writes:
Inputs (assumption book), Model (operating forecast with a linear fade of growth and margin), LBO (sources and uses,
debt schedule with mandatory repayment and a cash sweep, exit, IRR and MOIC, the most a sponsor could pay), Returns
(IRR by entry and exit multiple, exact, closed form on the same debt schedule), Comps (when peers are given or named)
and Valuation (football field in enterprise value). Every number outside Inputs is a formula.

    spec = ask_inputs(task, client, model, task_id)
    res = build_from(spec, out_dir)            # {"path", "inputs", "notes", ...}; no model call
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

DEAL = re.compile(r"(?i)\blbos?\b|leveraged[- ]buy[- ]?outs?|take[- ]privates?|sponsor returns?|buy[- ]?out model|"
                  r"\bpe returns?\b|private equity returns?|"
                  # said plainly: "what returns we'd get buying a company at 10x EBITDA with 5x debt"
                  r"\b(?:buy|buying|acquir\w*|purchas\w*)\b[^.?!]{0,80}\b(?:debt|leverage[d]?|levered)\b|"
                  r"\b(?:debt|leverage[d]?|levered)\b[^.?!]{0,80}\b(?:irr|moic|returns?)\b|"
                  r"\b(?:irr|moic)\b[^.?!]{0,80}\b(?:buy|acqui\w*|entry|exit)\b")

# name, label, number format, what the model must give
INPUTS = [
    ("revenue_ltm", "Revenue, last twelve months ($m)", "usd", "$ millions"),
    ("growth_first", "Revenue growth, first forecast year", "pct", "decimal, 0.25 for 25%"),
    ("growth_last", "Revenue growth, final forecast year", "pct", "decimal; growth fades in a straight line to it"),
    ("margin_ltm", "EBITDA margin, last twelve months", "pct", "decimal"),
    ("margin_last", "EBITDA margin, final forecast year", "pct", "decimal; the margin moves in a straight line to it"),
    ("da_pct", "Depreciation and amortisation / revenue", "pct", "decimal"),
    ("capex_pct", "Capital expenditure / revenue", "pct", "decimal"),
    ("nwc_pct", "Net working capital / change in revenue", "pct", "decimal; negative for a business paid in advance "
                "(subscription software often is)"),
    ("tax_rate", "Cash tax rate", "pct", "decimal"),
    ("lbo_entry_multiple", "Entry multiple, EV / LTM EBITDA (x)", "x", "times; when the request gives EV / revenue, "
                           "divide it by the EBITDA margin and say so in the rationale"),
    ("lbo_fees_pct", "Transaction and financing fees / EV", "pct", "decimal, usually 0.02-0.03"),
    ("lbo_exit_multiple", "Exit multiple, EV / EBITDA (x)", "x", "times; equal to entry unless the request says otherwise"),
    ("lbo_irr_low", "Sponsor hurdle IRR, low", "pct", "decimal, e.g. 0.20"),
    ("lbo_irr_high", "Sponsor hurdle IRR, high", "pct", "decimal, e.g. 0.25"),
    ("total_debt", "Target's existing debt, refinanced at close ($m)", "usd", "$ millions; 0 when unknown"),
    ("cash", "Target's balance-sheet cash ($m)", "usd", "$ millions; 0 when unknown"),
    ("diluted_shares", "Target's diluted shares (m)", "num", "millions; 0 for a private company"),
    ("sens_step", "Sensitivity step, entry and exit multiple (x)", "x", "times between grid columns, e.g. 1.0 "
                  "(2.0 or more when the entry multiple is above 20x)"),
]

PROMPT = """You fill the inputs of a leveraged-buyout model for an investment banker. The model's arithmetic is done
in code; you supply only the inputs. Rules:
- Take every number the request states exactly as stated (revenue, growth path, margins, multiples, leverage, hold).
  Never change a number the user gave. If the request gives EV / revenue, convert it to EV / EBITDA with the stated
  margin and show the arithmetic in the rationale.
- A value the request does not give is a labelled assumption with a one-line rationale a VP would accept
  (software D&A and capex are usually 2-5% of revenue; say why).
- Growth: a growth rate the request gives without a path is the first forecast year's rate, and growth fades in a
  straight line to a mature rate by the final year (say which and why; about 10% for software, never above the
  first year's rate). A margin the request gives without a path stays flat unless it says it expands. When the
  request gives no growth at all, hold revenue growth at 0% in every year and the margin flat: the headline must
  not rest on growth nobody stated.
- Each input's "source" is "user request" ONLY for a number the request states in words or figures (a final-year
  growth or margin you chose is an "assumption", even when it equals a stated figure), a fact id (e.g. "F3") or
  "assumption". A take-private target is a listed company: when its share count is not given, say "share count not
  given", never "private company".
- Anchors: the figures the user states are the model's inputs on the user's own basis. If the user states EBITDA
  (not revenue), put it in "anchors.ebitda_ltm" and give revenue_ltm and margin_ltm as assumptions that multiply to
  it. If the entry or exit multiple is stated on revenue ("6.0x revenue"), set "entry_basis" / "exit_basis" to
  "revenue" and give the revenue multiple in "entry_rev_multiple" / "exit_rev_multiple" ("exit at the entry multiple"
  keeps the entry's basis). Otherwise the basis is "ebitda".
- Never assume a sector, product or company the request does not name: call it "Target" and keep sector-specific
  assumptions out of the rationale unless the request gives the sector.
- When the request gives no entry price, give your best entry multiple as an assumption; it is re-anchored on the
  sourced peer median when peers are found.
- Debt: give the tranches the request describes. When it gives only total leverage (e.g. 5.5x), split it into a
  term loan B and senior notes the way the request says, or 4.0x term loan B (SOFR + spread as one all-in rate,
  1% a year scheduled repayment, cash sweep) and the rest unsecured notes (fixed coupon, no repayment, no sweep).
- Peers: ONLY when the request asks for comps, peers, a football field or a valuation range. List the peers it
  names, or real US-listed peers a banker would use: the same business model (vertical vs horizontal software,
  subscription vs licence), a similar size (revenue within about a third to five times the target's; never
  mega-caps for a mid-cap target) and growth, still listed today (not acquired or delisted), with their tickers, four
  more than the request asks for (10 when it gives no number), best first: the extras stand in for any without filed
  data. Give no market data: it is fetched from SEC filings and market prices in code.
Units: money in $ millions, rates and margins as decimals, multiples in times, shares in millions.
Return ONLY JSON:
{"company": "short name", "title": "workbook title", "first_year": 2027, "years": 5,
 "inputs": {"<name>": {"value": number, "source": "...", "rationale": "one line"}},
 "tranches": [{"label": "Term Loan B", "multiple": 4.0, "rate": 0.085, "amort": 0.01, "sweep": true,
               "source": "...", "rationale": "..."}],
 "anchors": {"ebitda_ltm": null, "entry_basis": "ebitda", "entry_rev_multiple": null, "exit_basis": "ebitda",
             "exit_rev_multiple": null},
 "peers": [{"name": "Veeva Systems", "ticker": "VEEV"}]}
with exactly these input names:
"""


# filed figures for a peer, latest fiscal year (10-K), first tag that has data
PEER_TAGS = {
    "revenue": [("us-gaap", "Revenues"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                ("us-gaap", "SalesRevenueNet")],
    "op_income": [("us-gaap", "OperatingIncomeLoss")],
    "da": [("us-gaap", "DepreciationDepletionAndAmortization"), ("us-gaap", "DepreciationAndAmortization"),
           ("us-gaap", "DepreciationAmortizationAndAccretionNet"), ("us-gaap", "OtherDepreciationAndAmortization"),
           ("us-gaap", "DepreciationAmortizationAndOther")],
    "sbc": [("us-gaap", "ShareBasedCompensation"), ("us-gaap", "AllocatedShareBasedCompensationExpense")],
    "sti": [("us-gaap", "ShortTermInvestments"), ("us-gaap", "MarketableSecuritiesCurrent"),
            ("us-gaap", "AvailableForSaleSecuritiesDebtSecuritiesCurrent")],
    "cash": [("us-gaap", "CashAndCashEquivalentsAtCarryingValue"),
             ("us-gaap", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents")],
    "shares": [("dei", "EntityCommonStockSharesOutstanding")],
}
# D&A in parts, one of each group at most: depreciation, then amortisation of intangibles (expensed and in cost of
# sales). Veeva files one total under OtherDepreciationAndAmortization; Bentley files only the parts.
DA_PARTS = [[("us-gaap", "Depreciation"), ("us-gaap", "DepreciationNonproduction")],
            [("us-gaap", "AmortizationOfIntangibleAssets")],
            [("us-gaap", "CostOfGoodsAndServicesSoldAmortization")]]
# Debt: a total tag (current portion included), or the non-current and current tags added on the same date. Mixing
# them double-counted Tyler's convertible ($600m in LongTermDebt and again in DebtCurrent).
DEBT_TOTAL = [("us-gaap", "LongTermDebt"), ("us-gaap", "DebtLongtermAndShorttermCombinedAmount"),
              ("us-gaap", "ConvertibleNotesPayable"), ("us-gaap", "SeniorNotes")]
DEBT_NONCURRENT = [("us-gaap", "LongTermDebtNoncurrent"), ("us-gaap", "ConvertibleNotesPayableNoncurrent"),
                   ("us-gaap", "ConvertibleDebtNoncurrent"), ("us-gaap", "SeniorLongTermNotes"),
                   ("us-gaap", "LongTermNotesPayable")]
DEBT_CURRENT = [("us-gaap", "DebtCurrent"), ("us-gaap", "LongTermDebtCurrent"), ("us-gaap", "SeniorNotesCurrent"),
                ("us-gaap", "ConvertibleNotesPayableCurrent")]


def _debt(facts: dict) -> tuple[float, str, str]:
    """(total debt, as-of date, how) at the latest balance sheet that reports it."""
    def top(tags):
        pts = _points(facts, tags, "USD", False)
        u = _latest(pts)
        return max((x for x in pts if x.get("end") == u["end"]), key=lambda x: float(x["val"])) if u else None
    tot = top(DEBT_TOTAL)
    nc = top(DEBT_NONCURRENT)
    end = max([u["end"] for u in (tot, nc) if u] or [""])
    if not end:
        return 0.0, "", "no debt tagged"
    if tot and tot["end"] == end:
        return float(tot["val"]), end, tot["tag"]
    cur = _latest(_points(facts, DEBT_CURRENT, "USD", False), end)
    return float(nc["val"]) + (float(cur["val"]) if cur else 0.0), end, \
        nc["tag"] + (f" + {cur['tag']}" if cur else "")


# two share classes report the cover count per class, which companyfacts drops: diluted weighted shares instead
SHARES_FALLBACK = [("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding")]


def _days(a: str, b: str) -> int:
    try:
        return int((time.mktime(time.strptime(b, "%Y-%m-%d")) - time.mktime(time.strptime(a, "%Y-%m-%d"))) / 86400)
    except (TypeError, ValueError):
        return 0


def _points(facts: dict, tags, unit: str, annual: bool) -> list[dict]:
    """Every filed value across the tags (companies move between revenue tags over the years: taking the first tag
    with any data gave Veeva's FY2020 revenue in a FY2026 comps table). Annual: full fiscal years only."""
    out = []
    for ns, tag in tags:
        for u in (((facts.get("facts") or {}).get(ns) or {}).get(tag) or {}).get("units", {}).get(unit) or []:
            if "val" not in u or u.get("form") not in ("10-K", "10-K/A", "10-Q", "10-Q/A", "20-F", "40-F"):
                continue
            if annual and not (u.get("start") and 330 <= _days(u["start"], u.get("end", "")) <= 380):
                continue
            out.append(dict(u, tag=tag))
    return out


def _latest(pts: list[dict], end: str | None = None) -> dict | None:
    """The latest value (the latest filing of it), or the one for the given period end."""
    if end:
        pts = [u for u in pts if u.get("end") == end]
    return max(pts, key=lambda u: (u.get("end", ""), u.get("filed", ""))) if pts else None


def _display(title: str) -> str:
    """SEC titles are upper case ("PTC INC.", "VEEVA SYSTEMS INC"): the company's name as a banker writes it."""
    t = re.sub(r"(?i)[,.]?\s+(inc|corp|corporation|co|ltd|plc|llc|holdings|group|n\.v|s\.a)\.?$", "", title.strip())
    words = t.split()
    return " ".join(w if (len(w) <= 4 and w.isupper() and not w.isalpha()) or (len(w) <= 3 and w.isupper())
                    else w.capitalize() for w in words) or title


def _ltm(facts: dict, tags, fy: dict | None) -> tuple[float | None, str]:
    """Last twelve months = the fiscal year + this year's year-to-date - last year's year-to-date (10-Q), the way a
    banker builds LTM. Returns (value, period end) or (None, "") when the 10-Qs do not give both year-to-dates."""
    if not fy or not fy.get("end"):
        return None, ""
    pts = [u for u in _points(facts, tags, "USD", False) if u.get("start") and u.get("form") in ("10-Q", "10-Q/A")]
    ytd = [u for u in pts if 0 < _days(fy["end"], u["start"]) <= 5 and _days(fy["end"], u["end"]) > 60]
    if not ytd:
        return None, ""
    cur = max(ytd, key=lambda u: (u["end"], u.get("filed", "")))
    span = _days(cur["start"], cur["end"])
    prior = [u for u in pts if abs(_days(u["end"], cur["end"]) - 365) <= 8 and abs(_days(u["start"], u["end"]) - span) <= 8]
    if not prior:
        return None, ""
    pr = max(prior, key=lambda u: u.get("filed", ""))
    return float(fy["val"]) + float(cur["val"]) - float(pr["val"]), cur["end"]


def peer_data(names: list[str], fetch_facts=None, fetch_price=None, tickers: dict | None = None,
              labels: dict | None = None) -> tuple[list, list]:
    """Comps rows from filings and market prices, never from the model: for each peer its latest fiscal-year revenue
    and EBITDA (operating income + D&A, SEC XBRL), debt and cash at the latest balance sheet, shares outstanding (cover
    of the latest filing) and the last close. Returns (rows, [names that could not be sourced])."""
    from engines.forge import research as RS
    from engines.sheets import spreading as SP
    got, failed = [], []
    try:
        tick = tickers if tickers is not None else json.loads(SP._get(SP.TICKERS, SP.default_user_agent()))
    except Exception:  # noqa: BLE001
        return [], list(names)
    rows = list(tick.values()) if isinstance(tick, dict) else tick
    for name in dict.fromkeys(n.strip() for n in names if n and n.strip()):
        low = name.lower()
        hit = next((r for r in rows if str(r.get("ticker", "")).lower() == low), None) or next(
            (r for r in rows if re.match(re.escape(low) + r"(?![\w])", str(r.get("title", "")).lower())), None)
        if not hit:
            failed.append(name)
            continue
        cik, tic = str(hit["cik_str"]).zfill(10), str(hit["ticker"])
        try:
            facts = fetch_facts(cik) if fetch_facts else SP.fetch_companyfacts(cik)
            vals, srcs = {}, {}
            rev = _latest(_points(facts, PEER_TAGS["revenue"], "USD", True))
            fy = rev.get("end") if rev else None
            for key, tags in PEER_TAGS.items():
                annual = key in ("revenue", "op_income", "da", "sbc")
                pts = _points(facts, tags, "shares" if key == "shares" else "USD", annual)
                u = _latest(pts, fy if annual else None)            # the P&L lines on the same fiscal year
                if u and not annual and fy and _days(fy, u.get("end", "")) < -200:
                    u = None                                        # a balance sheet older than the fiscal year
                if not u and key == "shares":
                    u = _latest(_points(facts, SHARES_FALLBACK, "shares", False))
                if u:
                    vals[key], srcs[key] = float(u["val"]), u
            if "sti" in vals and "cash" in vals and srcs["sti"].get("end") != srcs["cash"].get("end"):
                vals.pop("sti")                                     # investments at another date: left out
            if "da" not in vals and fy:                         # D&A filed only in parts (Bentley): depreciation
                parts = [_latest(_points(facts, tags, "USD", True), fy) for tags in DA_PARTS]   # + amortisation
                if any(parts):
                    vals["da"] = sum(float(u["val"]) for u in parts if u)
            debt, d_end, d_how = _debt(facts)
            if fy and d_end and _days(fy, d_end) < -200:
                debt, d_how = 0.0, "no current debt tagged"     # a debt tag the company stopped using
            ltm_end = ""
            if fy and os.environ.get("MH_PEER_LTM", "1") != "0":   # LTM when the 10-Qs give it, every line or none
                got_ltm = {}
                for key in ("revenue", "op_income", "da", "sbc"):
                    if key in vals:
                        fyp = _latest(_points(facts, PEER_TAGS[key], "USD", True), fy)
                        v, e = _ltm(facts, PEER_TAGS[key], fyp)
                        if v is None:
                            break
                        got_ltm[key], ltm_end = v, e
                else:
                    if got_ltm and all(k in got_ltm for k in ("revenue", "op_income")):
                        vals.update(got_ltm)
                    else:
                        ltm_end = ""
                if len(got_ltm) < len([k for k in ("revenue", "op_income", "da", "sbc") if k in vals]):
                    ltm_end = ""
            if fy and _days(fy, time.strftime("%Y-%m-%d")) > 550:
                vals.pop("revenue", None)                           # stale: no 10-K in the last 18 months
            if fetch_price:
                price, day = fetch_price(tic)
            else:
                dy = RS._yahoo(tic, "5d", "1d")
                cl = [(t, c) for t, c in zip(dy.get("timestamp") or [], dy["indicators"]["quote"][0].get("close") or [])
                      if c]
                price, day = float(cl[-1][1]), time.strftime("%Y-%m-%d", time.gmtime(int(cl[-1][0])))
        except Exception:  # noqa: BLE001
            failed.append(name)
            continue
        if not all(k in vals for k in ("revenue", "op_income", "shares")) or not price:
            failed.append(name)
            continue
        rev = srcs["revenue"]
        got.append({"name": ((labels or {}).get(name) or _display(str(hit["title"])))[:40],
                    "ticker": tic, "price": price, "shares": vals["shares"] / 1e6,
                    "debt": debt / 1e6, "cash": (vals.get("cash", 0) + vals.get("sti", 0)) / 1e6,
                    "revenue": vals["revenue"] / 1e6,
                    "ebitda": (vals["op_income"] + vals.get("da", 0) + vals.get("sbc", 0)) / 1e6,
                    "source": (f"{tic}: P&L LTM to {ltm_end} (FY to {rev.get('end')} + year to date, 10-Q)" if ltm_end
                               else f"{tic}: P&L {rev.get('form')} FY to {rev.get('end')}") + "; balance sheet "
                              f"{(srcs.get('cash') or {}).get('form', '')} at {(srcs.get('cash') or {}).get('end', '')}"
                              f" (SEC XBRL; adj. EBITDA = operating income "
                              f"+ D&A + stock comp{'' if 'da' in vals else ', D&A not tagged'}{'' if 'sbc' in vals else ', stock comp not tagged'}"
                              f"; cash incl. short-term investments; debt {d_how}); price close {day}",
                    "illustrative": False})
    return got, failed


def applies(task: str) -> bool:
    t = task or ""
    return bool(DEAL.search(t)) and not re.search(r"(?i)accreti|dilut|merger model|\bcredit (memo|analysis)\b|"
                                                   r"\bdscr\b|borrower", t)


def ask_inputs(task: str, client, model: str, task_id: str) -> dict:
    spec = "\n".join(f'- "{n}": {lab} ({unit})' for n, lab, _, unit in INPUTS)
    last = ""
    for budget in (6000, 12000):
        try:
            r = client.chat(model=model, messages=[{"role": "system", "content": PROMPT + spec},
                                                   {"role": "user", "content": task[:30000]}],
                            max_tokens=budget, temperature=0.0, task_id=f"{task_id}-deal-inputs",
                            extra={"response_format": {"type": "json_object"}})
            txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
            if "{" in txt:
                return json.loads(txt[txt.find("{"): txt.rfind("}") + 1])
            last = "no JSON in the reply"
        except Exception as e:  # noqa: BLE001
            last = f"{type(e).__name__}: {e}"
    raise RuntimeError(f"the model did not return the deal inputs: {last}")


def _num(v):
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", str(v or ""))
    return float(m.group(0).replace(",", "")) if m else None


def _rate(v):
    """6 meant 6%; 0.06 stays."""
    v = _num(v)
    return None if v is None else v / 100.0 if abs(v) > 1.5 else v


def clean(spec: dict) -> dict:
    """The model's reply checked and normalised: every input present, rates as decimals, tranches and peers usable.
    Raises with the missing names."""
    raw = spec.get("inputs") or {}
    inputs, missing = {}, []
    for name, label, fmt, _ in INPUTS:
        it = raw.get(name) if isinstance(raw.get(name), dict) else {"value": raw.get(name)}
        v = _rate(it.get("value")) if fmt == "pct" else _num(it.get("value"))
        if v is None:
            if name in ("total_debt", "cash", "diluted_shares"):
                v, it = 0.0, {"source": "assumption", "rationale": "not given; a private target is modelled debt and "
                                                                    "cash free"}
            elif name == "sens_step":
                v, it = 1.0, {"source": "assumption", "rationale": "one turn of EBITDA between grid columns"}
            else:
                missing.append(name)
                continue
        inputs[name] = {"value": v, "source": str(it.get("source") or "assumption"),
                        "rationale": str(it.get("rationale") or "")}
    if missing:
        raise RuntimeError("the model left these inputs out: " + ", ".join(missing))
    em = inputs["lbo_entry_multiple"]["value"]
    if em <= 0:
        raise RuntimeError("the entry multiple must be positive")
    if inputs["sens_step"]["value"] <= 0:
        inputs["sens_step"]["value"] = max(1.0, round(em / 10))
    tranches = []
    for i, t in enumerate(spec.get("tranches") or []):
        if not isinstance(t, dict) or _num(t.get("multiple")) is None or _rate(t.get("rate")) is None:
            continue
        tranches.append({"label": str(t.get("label") or f"Tranche {i + 1}")[:40],
                         "multiple": _num(t["multiple"]), "rate": _rate(t["rate"]),
                         "amort": _rate(t.get("amort")) or 0.0, "sweep": bool(t.get("sweep")),
                         "source": str(t.get("source") or "assumption"), "rationale": str(t.get("rationale") or "")})
    if not tranches:
        raise RuntimeError("the model gave no debt tranches")
    tranches = tranches[:4]
    if not any(t["sweep"] for t in tranches):
        tranches[0]["sweep"] = True                     # free cash flow pays debt down, senior first
    peers = []
    for p in spec.get("peers") or []:
        if not isinstance(p, dict) or not str(p.get("name") or "").strip():
            continue
        vals = {k: _num(p.get(k)) for k in ("price", "shares", "debt", "cash", "revenue", "ebitda")}
        if any(not vals[k] or vals[k] <= 0 for k in ("price", "shares", "revenue")):
            continue                                    # a placeholder zero is not a peer
        vals = {k: (0.0 if v is None else v) for k, v in vals.items()}
        ill = bool(p.get("illustrative")) or not re.search(r"\bF\d+\b|10-[KQ]|20-F|filing|annual report",
                                                            str(p.get("source") or ""), re.I)
        peers.append({"name": str(p["name"]).strip()[:40], **vals,
                      "source": ("Illustrative, not market data" if ill else str(p.get("source"))[:120]),
                      "illustrative": ill})
    first = int(_num(spec.get("first_year")) or time.gmtime().tm_year + 1)
    years = max(3, min(10, int(_num(spec.get("years")) or 5)))
    company = re.sub(r"\s+", " ", str(spec.get("company") or "Target")).strip()[:60] or "Target"
    wanted = [str(p.get("ticker") or p.get("name") or "").strip() for p in spec.get("peers") or []
              if isinstance(p, dict) and (p.get("ticker") or p.get("name"))]
    labels = {str(p.get("ticker")).strip(): str(p.get("name")).strip()[:40] for p in spec.get("peers") or []
              if isinstance(p, dict) and p.get("ticker") and p.get("name")}
    an = spec.get("anchors") if isinstance(spec.get("anchors"), dict) else {}
    anchors = {"ebitda_ltm": _num(an.get("ebitda_ltm")) if (_num(an.get("ebitda_ltm")) or 0) > 0 else None,
               "entry_rev": _num(an.get("entry_rev_multiple")) if str(an.get("entry_basis")).lower() == "revenue"
               and (_num(an.get("entry_rev_multiple")) or 0) > 0 else None,
               "exit_rev": _num(an.get("exit_rev_multiple")) if str(an.get("exit_basis")).lower() == "revenue"
               and (_num(an.get("exit_rev_multiple")) or 0) > 0 else None}
    return {"cleaned": True, "anchors": anchors, "peer_names": wanted[:10], "peer_labels": labels, "company": company, "title": str(spec.get("title") or f"{company} LBO model")[:90],
            "first_year": first, "years": years, "inputs": inputs, "tranches": tranches, "peers": peers[:12]}


def describe(wb, desc: dict) -> None:
    """Fill the cover's tab descriptions and open the workbook on Outputs (reviewers looked for the returns on tab 8)."""
    c = wb["Cover"]
    for r in range(9, 30):
        tab = c.cell(row=r, column=2).value
        if tab in desc and not c.cell(row=r, column=3).value:
            c.cell(row=r, column=3, value=desc[tab])
    if "Outputs" in wb.sheetnames:
        wb.active = wb.sheetnames.index("Outputs")
        for ws in wb.worksheets:
            ws.sheet_view.tabSelected = ws.title == "Outputs"


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text).strip("_")[:24] or "t"


def build_from(spec: dict, root, name: str | None = None) -> dict:
    """Write the workbook from a cleaned (or raw) spec into root. No model call."""
    from openpyxl.utils import get_column_letter as L
    from engines.sheets import builder as B
    s = spec if spec.get("cleaned") else clean(spec)
    company, n, first = s["company"], s["years"], s["first_year"]
    years = list(range(first, first + n))
    labels = [f"FY{y}E" for y in years]
    middle = ("Inputs", "Model", "LBO", "Returns") + (("Comps",) if s["peers"] else ()) + ("Valuation", "Outputs")
    wb = B.banker_workbook(s["title"], "What a financial sponsor earns, and the most it could pay, on stated terms",
                           author="", date=time.strftime("%Y-%m-%d"), middle=middle)
    an = s.get("anchors") or {}

    # ---- Inputs
    inp = wb["Inputs"]
    B.title(inp, "Inputs: every assumption with its source (blue cells are the only cells to change)")
    book = B.assumption_book(inp)
    sections = {"revenue_ltm": "Operating case", "lbo_entry_multiple": "Transaction",
                "total_debt": "Target balance sheet", "sens_step": "Sensitivity"}
    for nm, label, fmt, _ in INPUTS:
        if nm in sections:
            book.section(sections[nm])
        it = s["inputs"][nm]
        if nm == "margin_ltm" and an.get("ebitda_ltm"):        # the user's EBITDA is the input; the margin follows
            book.add("EBITDA, last twelve months ($m)", an["ebitda_ltm"], "usd", name="ebitda_ltm_in",
                     source="user request", rationale="As stated")
            book.link(label, "=ebitda_ltm_in/revenue_ltm", fmt, name=nm, source="EBITDA / revenue above",
                      rationale="Follows from the stated EBITDA and the assumed revenue")
            continue
        if nm == "margin_last" and an.get("ebitda_ltm"):        # review: a typed final margin made a higher stated
            ml = s["inputs"].get("margin_ltm", {}).get("value") or 0     # EBITDA lower the IRR
            book.add("EBITDA margin change by the final year (percentage points)", round(it["value"] - ml, 4), "pct",
                     name="margin_change", source=it["source"], rationale=it["rationale"] or "Flat unless given")
            book.link(label, "=margin_ltm+margin_change", fmt, name=nm, source="Today's margin plus the change")
            continue
        if nm == "lbo_entry_multiple" and str(it.get("source")) == "peer median":   # moves with the comps
            book.link(label, "=comps_ev_ebitda_median", fmt, name=nm, source="Comps tab median",
                      rationale=it["rationale"])
            continue
        if nm == "lbo_exit_multiple" and str(it.get("source")) == "peer median":
            book.link(label, "=lbo_entry_multiple", fmt, name=nm, source="Equal to entry",
                      rationale=it["rationale"])
            continue
        if nm == "sens_step" and an.get("entry_rev"):          # a revenue-multiple grid moves in half turns
            book.add(label, 0.5, fmt, name=nm, source="assumption",
                     rationale="Half a turn of revenue between grid rows and columns")
            continue
        if nm == "lbo_entry_multiple" and an.get("entry_rev"):  # "entry at 6.0x revenue": the revenue multiple is
            book.add("Entry multiple, EV / LTM revenue (x)", an["entry_rev"], "x", name="entry_ev_rev",   # the input
                     source="user request", rationale="As stated")
            book.link(label, "=entry_ev_rev/margin_ltm", fmt, name=nm, source="Revenue multiple / margin",
                      rationale="The same price on EBITDA")
            continue
        if nm == "lbo_exit_multiple" and an.get("exit_rev"):
            book.add("Exit multiple, EV / revenue (x)", an["exit_rev"], "x", name="exit_ev_rev",
                     source=it["source"], rationale=it["rationale"] or "As stated")
            book.link(label, "=exit_ev_rev/margin_last", fmt, name=nm, source="Revenue multiple / final margin",
                      rationale="The same exit price on final-year EBITDA")
            continue
        book.add(label, it["value"], fmt, name=nm, source=it["source"], rationale=it["rationale"])
    book.section("Debt financing (multiples of LTM EBITDA)")
    tr_names = []
    for t in s["tranches"]:
        k = _slug(t["label"]).lower()
        while f"{k}_x" in {x["multiple"] for x in tr_names}:
            k += "_b"
        book.add(f"{t['label']}: amount (x LTM EBITDA)", t["multiple"], "x", name=f"{k}_x", source=t["source"],
                 rationale=t["rationale"])
        book.add(f"{t['label']}: all-in cash interest rate", t["rate"], "pct", name=f"{k}_rate", source=t["source"])
        book.add(f"{t['label']}: scheduled repayment / original amount, per year", t["amort"], "pct",
                 name=f"{k}_amort", source=t["source"])
        tr_names.append({"label": t["label"], "multiple": f"{k}_x", "rate": f"{k}_rate", "amort": f"{k}_amort",
                         "sweep": t["sweep"]})
    book.section("Derived")
    book.link("LTM EBITDA ($m)", "=ebitda_ltm_in" if an.get("ebitda_ltm") else "=revenue_ltm*margin_ltm", "usd",
              name="lbo_ltm_ebitda", source="Stated above" if an.get("ebitda_ltm") else "Revenue x margin above")

    # ---- Model: operating forecast, years in columns C.. (B is LTM), the LBO links to these rows by key
    m = wb["Model"]
    B.title(m, f"{company}: operating forecast ($m)")
    cols = [L(3 + i) for i in range(n)]
    F0, LC = cols[0], cols[-1]
    B.header(m, 3, ["Line item", "LTM"] + labels)
    rows = {}
    r = 4

    def row(key, label, ltm, fn, fmt="usd", total=False):
        nonlocal r
        rows[key] = r
        m.cell(row=r, column=1, value=label)
        if ltm:
            B._f(m, f"B{r}", ltm, fmt, total=total)
        for i, c in enumerate(cols):
            B._f(m, f"{c}{r}", fn(c, L(2 + i)), fmt, total=total)
        r += 1
    row("idx", "Forecast year number", None, lambda c, p: f"=COLUMNS(${F0}$3:{c}3)", "int")
    row("fade", "Share of the way to the final year (fade)", None,
        lambda c, p: f"=({c}{rows['idx']}-${F0}${rows['idx']})/(${LC}${rows['idx']}-${F0}${rows['idx']})", "pct")
    row("growth", "Revenue growth (%)", None,
        lambda c, p: f"=growth_first+(growth_last-growth_first)*{c}{rows['fade']}", "pct")
    row("revenue", "Revenue ($m)", "=revenue_ltm", lambda c, p: f"={p}{rows['revenue']}*(1+{c}{rows['growth']})",
        total=True)
    row("margin", "EBITDA margin (%)", "=margin_ltm",
        lambda c, p: f"=margin_ltm+(margin_last-margin_ltm)*{c}{rows['idx']}/${LC}${rows['idx']}", "pct")
    row("ebitda", "EBITDA ($m)", f"=B{rows['revenue']}*B{rows['margin']}",
        lambda c, p: f"={c}{rows['revenue']}*{c}{rows['margin']}", total=True)
    row("dep", "Depreciation and amortisation ($m)", None, lambda c, p: f"={c}{rows['revenue']}*da_pct")
    row("ebit", "EBIT ($m)", None, lambda c, p: f"={c}{rows['ebitda']}-{c}{rows['dep']}")
    row("additions", "Capital expenditure ($m)", None, lambda c, p: f"={c}{rows['revenue']}*capex_pct")
    row("cf_nwc", "(Increase) / decrease in net working capital ($m)", None,
        lambda c, p: f"=-({c}{rows['revenue']}-{p}{rows['revenue']})*nwc_pct")
    row("ufcf", "Unlevered free cash flow before tax ($m)", None,
        lambda c, p: f"={c}{rows['ebitda']}-{c}{rows['additions']}+{c}{rows['cf_nwc']}", total=True)
    B.widths(m, default=13, first=48)
    model = {"sheet": "Model", "rows": rows, "cols": cols, "labels": labels}

    # ---- LBO
    lw = wb["LBO"]
    B.title(lw, f"{company}: leveraged buyout ($m)")
    lbo = B.lbo(lw, 3, model, tr_names, title_text="LBO")
    lr = lbo["rows"]
    B.widths(lw, default=13, first=56)

    # ---- Returns: IRR by entry and exit multiple on the same debt schedule (debt is sized on LTM EBITDA, so the
    # schedule does not move with the price; equity = EV x (1 + fees) - debt; exit equity = multiple x final EBITDA
    # - final debt + cash built). Exact, no data table.
    rw = wb["Returns"]
    B.title(rw, "Sponsor IRR by entry and exit multiple")
    debt0 = "(" + "+".join(f"LBO!$B${lr[f'src_{i}']}" for i in range(len(tr_names))) + ")"
    gc = [L(2 + j) for j in range(5)]
    ent_rev, ex_rev = bool(an.get("entry_rev")), bool(an.get("exit_rev"))
    rw["A4"] = (f"Entry EV / {'LTM revenue' if ent_rev else 'LTM EBITDA'} (rows) \\ exit EV / "
                f"{'revenue' if ex_rev else 'EBITDA'} (columns)")
    rw["A4"].font = B.Font(name=B.FONT, bold=True)
    B._f(rw, "D4", "=exit_ev_rev" if ex_rev else "=lbo_exit_multiple", "x")
    B._f(rw, "C4", "=D4-sens_step", "x")
    B._f(rw, "B4", "=C4-sens_step", "x")
    B._f(rw, "E4", "=D4+sens_step", "x")
    B._f(rw, "F4", "=E4+sens_step", "x")
    B._f(rw, "A7", "=entry_ev_rev" if ent_rev else "=lbo_entry_multiple", "x")
    B._f(rw, "A6", "=A7-sens_step", "x")
    B._f(rw, "A5", "=A6-sens_step", "x")
    B._f(rw, "A8", "=A7+sens_step", "x")
    B._f(rw, "A9", "=A8+sens_step", "x")
    LL = L(2 + n)                                   # the LBO's final-year column
    entry_base = "revenue_ltm" if ent_rev else "lbo_ltm_ebitda"
    exit_base = f"Model!${LC}${rows['revenue']}" if ex_rev else f"LBO!${LL}${lr['ebitda']}"
    for rr in range(5, 10):
        for c in gc:
            B._f(rw, f"{c}{rr}",
                 f'=IFERROR((({c}$4*{exit_base}-LBO!${LL}${lr["total_debt"]}+LBO!${LL}${lr["cash"]})/'
                 f'($A{rr}*{entry_base}*(1+lbo_fees_pct)-{debt0}))^(1/LBO!$B${lr["years"]})-1,"NM")', "pct")
    B.define_name(wb, "returns_irr_base", "Returns!$D$7")
    rw["A11"] = "Money multiple (MOIC) by entry and exit multiple"
    rw["A11"].font = B.Font(name=B.FONT, bold=True)
    for j, c in enumerate(gc):
        B._f(rw, f"{c}11", f"={c}4", "x")
    for k, rr in enumerate(range(12, 17)):
        B._f(rw, f"A{rr}", f"=A{5 + k}", "x")
        for c in gc:
            B._f(rw, f"{c}{rr}",
                 f'=IFERROR(({c}$11*{exit_base}-LBO!${LL}${lr["total_debt"]}+LBO!${LL}${lr["cash"]})/'
                 f'($A{rr}*{entry_base}*(1+lbo_fees_pct)-{debt0}),"NM")', "x")
    B.widths(rw, default=12, first=44)
    B.add_check(wb, "Returns grid: the centre cell equals the LBO's IRR", "=IFERROR(returns_irr_base-lbo_irr,1)",
                sheet="Checks")

    # ---- Comps
    methods = []
    if s["peers"]:
        cw = wb["Comps"]
        B.title(cw, "Trading comparables ($m, except per share)")
        B.comps_table(cw, 3, s["peers"], inputs=PEER_INPUTS, calcs=nm_calcs(wb))
        if any(p["illustrative"] for p in s["peers"]):
            cw.cell(row=cw.max_row + 2, column=1,
                    value="Rows sourced 'Illustrative, not market data' are placeholders: replace them with the "
                          "latest filings and prices before this is shared.")
        methods += [{"label": "Trading comps, EV / adj. EBITDA (25th-75th percentile)",
                     "low": "=IFERROR(comps_ev_ebitda_p25*lbo_ltm_ebitda,0)",
                     "high": "=IFERROR(comps_ev_ebitda_p75*lbo_ltm_ebitda,0)"},
                    {"label": "Trading comps, EV / revenue (25th-75th percentile)",
                     "low": "=IFERROR(comps_ev_rev_p25*revenue_ltm,0)",
                     "high": "=IFERROR(comps_ev_rev_p75*revenue_ltm,0)"}]
    methods.append({"label": "LBO: most a sponsor could pay (hurdle IRR range)",
                    "low": "=lbo_max_ev_low", "high": "=lbo_max_ev_high"})
    vw = wb["Valuation"]
    B.title(vw, "Valuation summary: enterprise value by method ($m)")
    B.football_field(vw, 3, methods, fmt="usd", unit="Enterprise value ($m)",
                     marker={"label": "Purchase enterprise value at the entry multiple ($m)",
                             "value": f"=LBO!B{lr['ev']}"})

    # ---- Outputs
    out = wb["Outputs"]
    B.title(out, "Outputs: the answer first")
    out["A3"], out["A4"] = "Question", "Answer"
    for ref in ("A3", "A4"):
        out[ref].font = B.Font(name=B.FONT, bold=True)
    out["B3"] = (f"What does a sponsor earn buying {company} at the entry multiple, and what is the most it could pay?")
    ent_txt = ('TEXT(entry_ev_rev,"0.0x")&" LTM revenue' if an.get("entry_rev") else
               'TEXT(lbo_entry_multiple,"0.0x")&" LTM EBITDA')
    ex_txt = 'TEXT(exit_ev_rev,"0.0x")&" revenue' if an.get("exit_rev") else 'TEXT(lbo_exit_multiple,"0.0x")&"'
    B._f(out, "B4", '="At "&' + ent_txt + ' ($"&TEXT(LBO!B' + str(lr["ev"]) +
         ',"#,##0")&"m EV) with "&TEXT(LBO!B' + str(lr["lev"]) + ',"0.0x")&" leverage, the sponsor earns "&'
         'IFERROR(TEXT(lbo_irr,"0.0%"),"NM")&" IRR and "&IFERROR(TEXT(lbo_moic,"0.00x"),"NM")&" over "&'
         'TEXT(LBO!B' + str(lr["years"]) + ',"0")&" years, exiting at "&' + ex_txt + '. To earn "&'
         'TEXT(lbo_irr_low,"0%")&" it could pay up to $"&TEXT(lbo_max_ev_high,"#,##0")&"m of enterprise value; to earn "&'
         'TEXT(lbo_irr_high,"0%")&", up to $"&TEXT(lbo_max_ev_low,"#,##0")&"m."')
    out["B3"].alignment = out["B4"].alignment = B.Alignment(wrap_text=False, vertical="top")
    B.header(out, 6, ["Measure", "Value"])
    measures = [("Purchase enterprise value ($m)", f"=LBO!B{lr['ev']}", "usd"),
                ("Sponsor equity ($m)", f"=LBO!B{lr['equity']}", "usd"),
                ("Sponsor equity share of sources (%)", f"=LBO!B{lr['eq_share']}", "pct"),
                ("Total debt / LTM EBITDA at entry (x)", f"=LBO!B{lr['lev']}", "x"),
                (f"Revenue, {labels[-1]} ($m)", f"=Model!{LC}{rows['revenue']}", "usd"),
                (f"EBITDA, {labels[-1]} ($m)", f"=Model!{LC}{rows['ebitda']}", "usd"),
                ("Exit enterprise value ($m)", f"=LBO!B{lr['exit_ev']}", "usd"),
                ("Exit equity value ($m)", f"=LBO!B{lr['exit_eq']}", "usd"),
                ("Sponsor IRR (%)", "=lbo_irr", "pct"),
                ("Money multiple (x)", "=lbo_moic", "x"),
                ("Total debt / EBITDA at exit (x)", f"=LBO!{LL}{lr['lev_t']}", "x"),
                ("Most a sponsor could pay, higher hurdle ($m EV)", "=lbo_max_ev_low", "usd"),
                ("Most a sponsor could pay, lower hurdle ($m EV)", "=lbo_max_ev_high", "usd")]
    for i, (lab, expr, fmt) in enumerate(measures, start=7):
        out.cell(row=i, column=1, value=lab)
        B._f(out, f"B{i}", expr, fmt)
    B.define_name(wb, "deal_exit_ev", f"LBO!$B${lr['exit_ev']}")
    describe(wb, {"Model": "Operating forecast: revenue, EBITDA, D&A, capex and working capital by year.",
                  "LBO": "Sources and uses, debt schedule with the cash sweep, exit, IRR and MOIC.",
                  "Returns": "IRR and MOIC by entry and exit multiple.",
                  "Comps": "Peers' multiples from their latest 10-K and the last close, source by row.",
                  "Valuation": "Football field: enterprise value by method against the purchase price.",
                  "Outputs": "The answer: returns, the price, leverage. Start here."})
    B.widths(out, {"A": 50, "B": 18})
    safe = re.sub(r"[^\w]+", "_", company).strip("_")[:50] or "Target"
    path = Path(root) / (name or f"{safe}_LBO_model.xlsx")
    wb.save(path)
    ill = [p["name"] for p in s["peers"] if p["illustrative"]]
    notes = plain_notes(s, path, tr_names, labels)
    return {"path": str(path), "inputs": s["inputs"], "missing": [], "notes": notes, "years": years,
            "illustrative_peers": ill}


PLAIN = {n: lab for n, lab, _, _ in INPUTS}


def _shown(v, fmt: str) -> str:
    return (f"{v:.1%}" if fmt == "pct" else f"{v:.1f}x" if fmt == "x" else f"${v:,.0f}m" if fmt == "usd"
            else f"{v:,.1f}")


def headline(path: str, exit_assumed: bool = False) -> str:
    """The answer in one sentence, read from the recalculated workbook's Outputs (empty without LibreOffice). When
    the exit multiple was assumed, the IRR at the lowest exit on the grid follows it (MD review: a 30x exit on a
    business growing 5% carried the headline)."""
    try:
        from engines.sheets.qa import recalc_values
        v = recalc_values(path)
        out = str(v["Outputs"]["B4"].value or "").strip() if "Outputs" in v.sheetnames else ""
        if "Outputs" in v.sheetnames:                 # the equity cheque, said (review: 78-82% never mentioned)
            meas = {str(v["Outputs"].cell(row=r, column=1).value or ""): v["Outputs"].cell(row=r, column=2).value
                    for r in range(5, 25)}
            eq = meas.get("Sponsor equity share of sources (%)")
            if isinstance(eq, (int, float)):
                out += f" Sponsor equity is {eq:.0%} of the funding" + (
                    ", high for an LBO because the debt is sized on EBITDA, not on the price." if eq > 0.6 else ".")
        if exit_assumed and "Returns" in v.sheetnames:
            low_x, irr = v["Returns"]["B4"].value, v["Returns"]["B7"].value
            if isinstance(low_x, (int, float)) and isinstance(irr, (int, float)):
                out += (f" The exit multiple is my assumption: exiting at {low_x:.1f}x instead, the IRR is "
                        f"{irr:.1%} (Returns tab).")
        return out
    except Exception:  # noqa: BLE001
        return ""


def plain_notes(s: dict, path, tr_names, labels) -> list[str]:
    """What the chat says about the model, in words an analyst who has never used an AI tool reads at a glance:
    the answer first, the numbers they gave, the assumptions made for them and where to change them (reviewers:
    "Built by the LBO recipe in code" and names like da_pct were unreadable, and the IRR was never stated)."""
    fmts = {n: f for n, _, f, _ in INPUTS}
    an = s.get("anchors") or {}
    given, assumed = [], []
    replaced = {"margin_ltm": an.get("ebitda_ltm"), "lbo_entry_multiple": an.get("entry_rev"),
                "lbo_exit_multiple": an.get("exit_rev")}
    for k, it in s["inputs"].items():
        if k == "sens_step" or replaced.get(k):          # the user's own figure stands in for it (below)
            continue
        lab = PLAIN.get(k, k).split(" (")[0].replace(", last twelve months", "")
        lab = lab[0].lower() + lab[1:] if lab[:2] != lab[:2].upper() else lab     # "EBITDA" and "EV" keep case
        txt = f"{lab} {_shown(it['value'], fmts.get(k, 'num'))}"
        (assumed if it["source"].lower().startswith(("assum", "peer")) else given).append(txt)
    if an.get("ebitda_ltm"):
        given.insert(0, f"EBITDA ${an['ebitda_ltm']:,.0f}m")
    if an.get("entry_rev"):
        given.append(f"entry at {an['entry_rev']:.1f}x revenue")
    if an.get("exit_rev"):
        given.append(f"exit at {an['exit_rev']:.1f}x revenue")
    lev = sum(t["multiple"] for t in s.get("tranches") or [])
    if lev and any(str(t.get("source", "")).lower().startswith("user") for t in s.get("tranches") or []):
        given.append(f"debt {lev:.1f}x EBITDA")
    out = []
    h = headline(str(path), exit_assumed=str((s["inputs"].get("lbo_exit_multiple") or {}).get("source", "")).lower()
                 .startswith(("assum", "peer")) and not an.get("exit_rev"))
    if h:
        out.append(h)
    out.append(f"The model covers {labels[0]}-{labels[-1]}: operating forecast, sources and uses, a debt schedule "
               f"that pays debt down from cash flow, IRR and money-multiple tables by entry and exit multiple"
               + (", trading comps" if s.get("peers") else "") + " and a valuation summary. Every number outside "
               "the Inputs tab is a formula, so changing a blue input updates the whole file.")
    if given:
        out.append("Your numbers, used as given: " + "; ".join(given) + ".")
    terms = [f"{t['label']} {t['multiple']:.1f}x EBITDA at {t['rate']:.1%}"
             + (f", {t['amort']:.0%} a year repaid" if t.get("amort") else "")
             + (", cash sweep" if t.get("sweep") else "") for t in s.get("tranches") or []]
    if terms:
        out.append("Debt: " + "; ".join(terms) + ".")
    if assumed:
        out.append("Assumptions I made because the request did not give them (check these first, on the Inputs "
                   "tab): " + "; ".join(assumed) + ".")
    guessed = [w for k, w in (("growth_first", "growth"), ("margin_last", "margin"), ("lbo_exit_multiple", "exit multiple"))
               if str((s["inputs"].get(k) or {}).get("source", "")).lower().startswith("assum") and not replaced.get(k)]
    if len(guessed) >= 2:                               # the same prompt gave 9.9% and 28.6% on two runs
        out.append("The returns depend mostly on the " + ", ".join(guessed[:-1]) + " and " + guessed[-1]
                   + " I assumed; tell me yours and I will rebuild it.")
    out.append("Simplifications to know: interest is charged on opening debt balances, cash earns nothing, and "
               "there is no revolver, minimum cash or cap on interest deductibility.")
    if s.get("peers"):
        out.append("Peer figures come from each company's filings (the last twelve months where its quarterly reports "
                   "give them, else the last annual report) and last closing share price, with EBITDA adjusted for "
                   "stock compensation and cash including short-term investments; each row names its source and "
                   "period on the Comps tab.")
    if s.get("peers_failed"):
        out.append("Left out of the comps (no annual report in the last 18 months: acquired, delisted or not a US "
                   "filer): " + ", ".join(s["peers_failed"]) + ".")
    if s.get("peers_too_big"):
        out.append("Left out as far larger than the target (revenue over nine times its): "
                   + ", ".join(s["peers_too_big"]) + ".")
    if s.get("peer_names") and not s.get("peers") and s.get("peers_dropped") is not None:
        out.append("No comps: fewer than three of the peers could be found in filings, and I did not make figures up.")
    return out


def peers_wanted(task: str) -> int | None:
    """The number of peers the request asks for ("vs 6 named public peers"), or None."""
    m = re.search(r"(?i)\b(\d{1,2})\s+(?:\w+\s+){0,3}?(?:peers|comparables|comps|companies)\b", task or "")
    return int(m.group(1)) if m and 2 <= int(m.group(1)) <= 20 else None


ASKS_PEERS = re.compile(r"(?i)\bcomps\b|comparable|peers?\b|football[- ]field|valuation (?:range|summary)|"
                        r"trading multiples|what (?:is it|it's) worth")


def anchor_entry(spec: dict) -> dict:
    """An entry price the request does not give is set at the sourced peers' median EV / EBITDA (a live deck priced a
    25% grower at 15x against a 40x peer median and called it a 62% discount); the exit follows when it was also an
    assumption. A price the user gave is never touched."""
    ins = spec.get("inputs") or {}
    ent, ex = ins.get("lbo_entry_multiple") or {}, ins.get("lbo_exit_multiple") or {}
    an = spec.get("anchors") or {}
    vals = sorted((p["price"] * p["shares"] + p["debt"] - p["cash"]) / p["ebitda"] for p in spec.get("peers") or []
                  if p.get("ebitda", 0) > 0 and 0 < (p["price"] * p["shares"] + p["debt"] - p["cash"]) / p["ebitda"] <= 100)
    if len(vals) < 3 or an.get("entry_rev") or not str(ent.get("source", "")).lower().startswith("assum"):
        return spec
    med = vals[len(vals) // 2] if len(vals) % 2 else (vals[len(vals) // 2 - 1] + vals[len(vals) // 2]) / 2
    med = round(med, 1)
    ins = dict(ins, lbo_entry_multiple={"value": med, "source": "peer median",
                                        "rationale": f"No price given: the peers' median EV / adj. EBITDA (Comps tab, "
                                                     f"{med:.1f}x when built); it moves with the comps"})
    if str(ex.get("source", "")).lower().startswith("assum") and not an.get("exit_rev"):
        ins["lbo_exit_multiple"] = {"value": med, "source": "peer median",
                                    "rationale": "Exit at the entry multiple: no multiple expansion assumed"}
    step = max(1.0, round(med / 10))
    ins["sens_step"] = {"value": step, "source": "assumption",
                        "rationale": f"{step:.0f} turn{'s' if step != 1 else ''} of EBITDA between grid rows and columns "
                                     f"(about a tenth of the {med:.1f}x entry)"}
    return dict(spec, inputs=ins)


def source_peers(spec: dict, want: int | None = None, task: str | None = None, **kw) -> dict:
    """Replace the model's peer list with filed and market figures (peer_data). Peers that cannot be sourced are
    dropped and named; with fewer than three sourced, the comps are left out rather than invented."""
    names = spec.get("peer_names") or []
    if task is not None and not ASKS_PEERS.search(task):     # comps nobody asked for are left out
        return dict(spec, peers=[], peer_names=[])
    if not names or os.environ.get("MH_PEER_DATA", "1") == "0":
        return spec
    rows, failed = peer_data(names, labels=spec.get("peer_labels"), **kw)
    rev = ((spec.get("inputs") or {}).get("revenue_ltm") or {}).get("value") or 0
    if rev > 0:                                     # review: $85bn chip-design names priced a $400m SaaS target
        big = [r for r in rows if r.get("revenue", 0) > 9 * rev]
        if big and len(rows) - len(big) >= 3:
            rows = [r for r in rows if r not in big]
            spec = dict(spec, peers_too_big=[r["name"] for r in big])
    if want and len(rows) > want:                   # the stand-ins are not needed: the request's count, best first
        rows = rows[:want]
    if len(rows) >= 3:
        spec = anchor_entry(dict(spec, peers=rows))
    spec = dict(spec, peers=rows if len(rows) >= 3 else [], peers_failed=failed,
                peers_dropped=[r["name"] for r in rows] if len(rows) < 3 else [])
    return spec


def build(task: str, ws, client, model: str, task_id: str = "sheets") -> dict:
    spec = source_peers(clean(ask_inputs(task, client, model, task_id)), want=peers_wanted(task), task=task)
    return build_from(spec, ws.root)


# ---------------------------------------------------------------------------------------------- comps on their own
COMPS = re.compile(r"(?i)\bcomps\b|comparable compan|trading comparables|peer (?:multiples|trading|set)|"
                   r"trading multiples")

PEERS_PROMPT = """List the listed companies whose trading multiples the request asks for: the ones it names (as US
tickers), or, when it names a sector or a target, 5-8 US-listed peers a banker would use. Give no figures: they are
fetched from SEC filings and market prices in code. Return ONLY JSON:
{"title": "short workbook title", "target": "the company the comps are for, or empty",
 "peers": [{"name": "Veeva Systems", "ticker": "VEEV"}]}"""


PEER_INPUTS = [("price", "Share price ($)", "usd2"), ("shares", "Shares outstanding, basic (m)", "num"),
               ("debt", "Total debt ($m)", "usd"), ("cash", "Cash and short-term investments ($m)", "usd"),
               ("revenue", "Revenue, LTM ($m)", "usd"),
               ("ebitda", "Adj. EBITDA, LTM ($m)", "usd")]


def nm_calcs(wb) -> list:
    """The comps formulas with the convention bankers use: a multiple above the cap (100x, a named input) or on a
    negative figure is NM and drops out of the statistics (a live table showed Datadog at 12,962.5x EV / EBITDA)."""
    from engines.sheets import builder as B
    B.model_constant(wb, "comps_nm_cap", "Multiples above this are NM (x)", 100, "x")
    out = []
    for k, lab, expr, fmt in B.COMPS_CALCS:
        if fmt == "x":
            expr = f'IF(ISNUMBER({expr}),IF({expr}>comps_nm_cap,"NM",{expr}),"NM")'
        out.append((k, lab.replace(" LTM", ""), expr, fmt))
    return out


def applies_comps(task: str) -> bool:
    return bool(COMPS.search(task or "")) and not applies(task)


def ask_peers(task: str, client, model: str, task_id: str) -> dict:
    r = client.chat(model=model, messages=[{"role": "system", "content": PEERS_PROMPT},
                                           {"role": "user", "content": task[:20000]}],
                    max_tokens=3000, temperature=0.0, task_id=f"{task_id}-peers",
                    extra={"response_format": {"type": "json_object"}})
    txt = (((r or {}).get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    if "{" not in txt:
        raise RuntimeError("the model did not name the peers")
    return json.loads(txt[txt.find("{"): txt.rfind("}") + 1])


def build_comps(spec: dict, root, name: str | None = None, **kw) -> dict:
    """A comps workbook from filed and market figures: Comps (inputs per peer, multiples as formulas, mean, median and
    quartiles) and Outputs. Raises when fewer than three peers can be sourced."""
    from engines.sheets import builder as B
    names = [str(p.get("ticker") or p.get("name") or "").strip() for p in spec.get("peers") or [] if isinstance(p, dict)]
    labels = {str(p.get("ticker")).strip(): str(p.get("name")).strip()[:40] for p in spec.get("peers") or []
              if isinstance(p, dict) and p.get("ticker") and p.get("name")}
    rows, failed = peer_data([n for n in names if n], labels=labels, **kw)
    if len(rows) < 3:
        raise RuntimeError("fewer than three peers could be sourced from filings: " + ", ".join(failed or names))
    title = str(spec.get("title") or "Trading comparables")[:90]
    wb = B.banker_workbook(title, "Peers' trading multiples from their latest 10-K and the last market close",
                           author="", date=time.strftime("%Y-%m-%d"), middle=("Comps", "Outputs"))
    cw = wb["Comps"]
    B.title(cw, "Trading comparables ($m, except per share)")
    t = B.comps_table(cw, 3, rows, inputs=PEER_INPUTS, calcs=nm_calcs(wb))
    rng = lambda k: f"Comps!{t['cols'][k]}{t['first_row']}:{t['cols'][k]}{t['last_row']}"   # noqa: E731
    B.add_check(wb, "Every peer has revenue and a share price above zero",
                f"=COUNTIF({rng('revenue')},\"<=0\")+COUNTIF({rng('price')},\"<=0\")", sheet="Checks")
    out = wb["Outputs"]
    B.title(out, "Outputs: the answer first")
    B.header(out, 3, ["Measure", "Value"])
    for i, (lab, nm, fmt) in enumerate([("EV / EBITDA, median (x)", "comps_ev_ebitda_median", "x"),
                                        ("EV / EBITDA, 25th percentile (x)", "comps_ev_ebitda_p25", "x"),
                                        ("EV / EBITDA, 75th percentile (x)", "comps_ev_ebitda_p75", "x"),
                                        ("EV / Revenue, median (x)", "comps_ev_rev_median", "x"),
                                        ("EBITDA margin, median (%)", "comps_margin_median", "pct")], start=4):
        out.cell(row=i, column=1, value=lab)
        B._f(out, f"B{i}", f"={nm}", fmt)
    B.widths(out, {"A": 40, "B": 16})
    describe(wb, {"Comps": "Peers' multiples from their latest 10-K and the last close, source by row.",
                  "Outputs": "Median and quartile multiples. Start here."})
    safe = re.sub(r"[^\w]+", "_", title).strip("_")[:50] or "Comps"
    path = Path(root) / (name or f"{safe}.xlsx")
    wb.save(path)
    notes = [f"{len(rows)} peers from their filings (the last twelve months where the quarterly reports give them, "
             "else the last annual report) and the last closing share price; equity value, EV and the multiples are "
             "formulas, and each row names its source and period on the Comps tab. Share counts are basic (the "
             "filing's cover), so equity values are slightly understated against diluted counts."]
    if failed:
        notes.append("Left out (no annual report in the last 18 months: acquired, delisted or not a US filer): "
                     + ", ".join(failed) + ".")
    return {"path": str(path), "notes": notes, "peers": [r["name"] for r in rows], "table": t}
