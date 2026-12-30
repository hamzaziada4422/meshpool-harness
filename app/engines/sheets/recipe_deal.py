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
from engines.sheets import given as G
from meshpool_harness.core import reply as RP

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

# Optional deal structure: every one is zero (off) unless the request or the user sets it on the Inputs tab.
# name, label, number format, value when off, why it exists
STRUCTURE = [
    ("min_cash", "Minimum cash kept in the business ($m)", "usd", 0.0, "Cash the buyer leaves in the company at close and "
     "keeps there"),
    ("revolver_limit", "Revolver size ($m, 0 for none)", "usd", 0.0, "Borrowed when cash would fall below the minimum, "
     "repaid first"),
    ("revolver_rate", "Revolver interest rate", "pct", 0.08, "Only used when a revolver is set"),
    ("pik_x", "PIK notes: amount (x LTM EBITDA, 0 for none)", "x", 0.0, "Notes whose interest is added to the balance "
     "instead of paid"),
    ("pik_rate", "PIK notes: interest added to the balance each year", "pct", 0.12, "Only used when PIK notes are set"),
    ("mgmt_rollover", "Management rollover (share of the equity cheque)", "pct", 0.0, "Management reinvests this share "
     "of the equity next to the sponsor"),
    ("recap_year", "Dividend recap: year it happens (0 for none)", "int", 0, "New debt raised in that year and paid out "
     "to the equity holders"),
    ("recap_amount", "Dividend recap: debt raised and paid out ($m)", "usd", 0.0, "Added to the senior loan that year"),
]
STEPS = [
    ("lev_step", "Step between rows, debt / EBITDA (x)", "x", 0.5, "Used by the leverage table on the Returns tab"),
    ("growth_step", "Step between rows, revenue growth (percentage points)", "pct", 0.01, "Used by the growth and "
     "margin table"),
    ("margin_step", "Step between columns, EBITDA margin (percentage points)", "pct", 0.01, "Used by the growth and "
     "margin table"),
]
OPTION_NAMES = {"min_cash": "min_cash", "revolver_limit": "revolver_limit", "revolver_rate": "revolver_rate",
                "rollover": "mgmt_rollover", "recap_year": "recap_year", "recap_amount": "recap_amount"}
RECAP_ON = "AND(recap_year>0,recap_amount>0)"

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
- Years: the hold in years, 5 unless the request says otherwise; 7 when it asks how the return changes with the exit year.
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


from engines.sheets import peers as PEERS            # noqa: E402  (peer figures from filings: engines/sheets/peers.py)


def prepared_by() -> str:
    """The name on the cover: the one in the user's profile, else meshpool. Never an error."""
    try:
        from meshpool_harness.ui import account_api
        return account_api.profile().get("name") or "meshpool"
    except Exception:  # noqa: BLE001  the cover is a courtesy: never the reason nothing is built
        return "meshpool"


PEER_NOTE = ("Share prices are not in SEC filings. We pulled the last close from a free public feed (Yahoo Finance, "
             "unofficial, may be delayed). Replace with your terminal's prices before relying on the multiples.")


def peer_data(names: list[str], fetch_facts=None, fetch_price=None, tickers: dict | None = None,
              labels: dict | None = None, **kw) -> tuple[list, list]:
    """Comps rows from filings and market prices, never from the model (see engines/sheets/peers.py). Returns
    (rows, names that could not be built); the second is a list that also carries .reasons[name] = {"code", "text"}
    in plain words, and each row carries its own notes."""
    return PEERS.peer_data(names, fetch_facts=fetch_facts, fetch_price=fetch_price, tickers=tickers, labels=labels, **kw)


def applies(task: str) -> bool:
    t = task or ""
    return bool(DEAL.search(t)) and not re.search(r"(?i)accreti|dilut|merger model|\bcredit (memo|analysis)\b|"
                                                   r"\bdscr\b|borrower", t)


PEER = RP.item(name=RP.LINE, ticker=RP.LINE, source=RP.LINE, price=RP.NUM, shares=RP.NUM, debt=RP.NUM, cash=RP.NUM,
               revenue=RP.NUM, ebitda=RP.NUM)
DEAL_SHAPE = {"company": RP.LINE, "title": RP.LINE, "first_year": RP.NUM, "years": RP.NUM,
              "inputs": {"*": RP.item(value=RP.NUM, source=RP.LINE, rationale=RP.LINE)},
              "tranches": [{"label": RP.LINE, "multiple": RP.NUM, "rate": RP.NUM, "amort": RP.NUM, "sweep": RP.FLAG,
                            "source": RP.LINE, "rationale": RP.LINE}],
              "anchors": {"ebitda_ltm": RP.NUM, "entry_basis": RP.TEXT, "entry_rev_multiple": RP.NUM,
                          "exit_basis": RP.TEXT, "exit_rev_multiple": RP.NUM},
              "structure": {"*": RP.NUM}, "peers": [PEER]}
# what clean() reads of a spec, and what the steps after it add (given.py names every other line)
READS = G.names(
    "company", "title", "first_year", "years", inputs={n: G.ITEM for n, *_ in INPUTS},
    tranches=[G.names("label", "multiple", "rate", "amort", "sweep", "source", "rationale")],
    anchors=G.names(*DEAL_SHAPE["anchors"]), structure=G.names(*[k for k, *_ in STRUCTURE + STEPS]),
    peers=[G.names("name", "ticker", "named", "source", "illustrative", "price", "shares", "debt", "cash", "revenue",
                   "ebitda")])
CLEANED = dict(READS, peers=None, anchors=None, **G.names(
    "cleaned", "unused", "peer_names", "peer_labels", "peers_bare", "peers_given", "peers_failed", "peers_reasons",
    "peers_dropped", "peers_short", "peers_full", "peers_too_big"))
READ_LABELS = {n: lab.split(" (")[0].split(",")[0] for n, lab, *_ in INPUTS}
READ_ALIASES = {"sales": "revenue_ltm", "revenue": "revenue_ltm", "ebitda": "ebitda_ltm", "hold": "years",
                "hold_years": "years", "holding_period": "years", "management_rollover": "mgmt_rollover",
                "minimum_cash": "min_cash", "coupon": "rate", "interest_rate": "rate", "amortisation": "amort",
                "amortization": "amort", "pik": ("pik_x", "pik_rate")}
NOT_NEEDED = ("total_debt", "cash", "diluted_shares", "sens_step")     # clean() has a stated default for each
PEERS_SHAPE = {"title": RP.LINE, "target": RP.LINE, "peers": [PEER]}


def ask_inputs(task: str, client, model: str, task_id: str) -> dict:
    spec = "\n".join(f'- "{n}": {lab} ({unit})' for n, lab, _, unit in INPUTS)
    try:
        return RP.ask_figures(
            client, DEAL_SHAPE, [n for n, *_ in INPUTS], NOT_NEEDED, _num, (6000, 12000), model=model,
            messages=[{"role": "system", "content": PROMPT + spec}, {"role": "user", "content": task[:30000]}],
            temperature=0.0, task_id=f"{task_id}-deal-inputs", extra={"response_format": {"type": "json_object"}})
    except RuntimeError as e:
        raise RuntimeError(f"the model did not return the deal inputs: {e}") from None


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
    inputs, missing, lost = {}, [], []
    for name, label, fmt, _ in INPUTS:
        it = raw.get(name) if isinstance(raw.get(name), dict) else {"value": raw.get(name)}
        v = _rate(it.get("value")) if fmt == "pct" else _num(it.get("value"))
        if v is None:
            if name in NOT_NEEDED[:3]:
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
            lost += _lost_tranche(t, "It needs an amount as a multiple of EBITDA and a rate.")
            continue
        tranches.append({"label": str(t.get("label") or f"Tranche {i + 1}")[:40],
                         "multiple": _num(t["multiple"]), "rate": _rate(t["rate"]),
                         "amort": _rate(t.get("amort")) or 0.0, "sweep": bool(t.get("sweep")),
                         "source": str(t.get("source") or "assumption"), "rationale": str(t.get("rationale") or "")})
    if not tranches:
        raise RuntimeError("the model gave no debt tranches")
    for t in tranches[4:]:
        lost += _lost_tranche(t, "The model holds four tranches.")
    tranches = tranches[:4]
    if not any(t["sweep"] for t in tranches):
        tranches[0]["sweep"] = True                     # free cash flow pays debt down, senior first
    peers, bare = [], []
    for p in spec.get("peers") or []:
        if not isinstance(p, dict) or not str(p.get("name") or "").strip():
            continue
        vals = {k: _num(p.get(k)) for k in ("price", "shares", "debt", "cash", "revenue", "ebitda")}
        if any(not vals[k] or vals[k] <= 0 for k in ("price", "shares", "revenue")):
            bare.append(str(p["name"]).strip()[:40])
            continue                                    # a placeholder zero is not a peer
        vals = {k: (0.0 if v is None else v) for k, v in vals.items()}
        ill = bool(p.get("illustrative")) or not re.search(r"\bF\d+\b|10-[KQ]|20-F|filing|annual report",
                                                            str(p.get("source") or ""), re.I)
        peers.append({"name": str(p["name"]).strip()[:40], **vals,
                      "source": ("Illustrative, not market data" if ill else str(p.get("source"))[:120]),
                      "illustrative": ill})
    first = RP.year(_num(spec.get("first_year")), time.gmtime().tm_year + 1)
    if _num(spec.get("first_year")) not in (None, 0.0, float(first)):
        lost.append(f"Not used: first_year ({spec['first_year']}) is no calendar year. The forecast starts in {first}.")
    years = max(3, min(10, int(_num(spec.get("years")) or 5)))
    if _num(spec.get("years")) and int(_num(spec["years"])) != years:
        lost.append(f"Not used: years ({spec['years']}). The model runs 3 to 10 years and is built with {years}.")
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
    st_in = spec.get("structure") if isinstance(spec.get("structure"), dict) else {}
    structure = {}
    for k, _, fmt, _, _ in STRUCTURE + STEPS:
        v = _rate(st_in.get(k)) if fmt == "pct" else _num(st_in.get(k))
        if v is not None and v >= 0:
            structure[k] = v
        elif not G._empty(st_in.get(k)):
            lost.append(f"Not used: {k} in structure ({G._shown(st_in[k])}). It takes a number of zero or more.")
    for side in ("entry", "exit"):
        x = _num(an.get(f"{side}_rev_multiple"))
        if x and not anchors[f"{side}_rev"]:
            lost.append(f"Not used: {side}_rev_multiple in anchors ({x:g}). It counts only when {side}_basis is \"revenue\"; "
                        f"the model uses lbo_{side}_multiple, {inputs[f'lbo_{side}_multiple']['value']:g}x EBITDA.")
    lost = G.not_used(spec, READS, READ_LABELS, READ_ALIASES) + lost
    return {"cleaned": True, "unused": lost, "peers_bare": bare, "anchors": anchors, "structure": structure, "peer_names": wanted[:10], "peer_labels": labels, "company": company, "title": str(spec.get("title") or f"{company} LBO model")[:90],
            "first_year": first, "years": years, "inputs": inputs, "tranches": tranches, "peers": peers[:12]}


def _lost_tranche(t, why: str) -> list:
    """A tranche the model leaves out, as an open point; none for a row that holds no figure."""
    if not isinstance(t, dict):
        return [] if G._empty(t) else [f"Not used: {G._shown(t)} in tranches. {why}"]
    figures = {k: t[k] for k in t if k not in ("label", "sweep", "source", "rationale") and not G._empty(t[k])}
    return [f"Not used: {t.get('label') or 'a tranche'} in tranches ({G._shown(figures)}). {why}"] if figures else []


def left_over(s: dict) -> list:
    """Every line a cleaned spec carries that build_from takes up nowhere: what clean() found, what was added after it,
    and peers that came without figures and were not looked up."""
    out = list(s.get("unused") or []) + G.not_used(s, CLEANED, READ_LABELS, READ_ALIASES)
    if s.get("peers_bare") and s.get("peer_names") and "peers_dropped" not in s:
        out.append("Not used: " + ", ".join(s["peers_bare"]) + " in peers. A peer needs a price, a share count and "
                   "revenue.")
    return list(dict.fromkeys(out))


def told(points: list) -> list:
    """The open points as the reply says them: one sentence, or none."""
    return ["Open points, also on the Cover. No result includes these: " + " ".join(points)] if points else []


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
    middle = ("Inputs", "Model", "LBO", "Returns", "Scenarios") + (("Comps",) if s["peers"] else ()) + ("Valuation", "Outputs")
    wb = B.banker_workbook(s["title"], "What a financial sponsor earns, and the most it could pay, on stated terms",
                           author=prepared_by(), date=time.strftime("%Y-%m-%d"), middle=middle)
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
        k = k if k[0].isalpha() else f"debt_{k}"        # "3.5x senior": a name in Excel cannot start with a digit
        while f"{k}_x" in {x["multiple"] for x in tr_names}:
            k += "_b"
        book.add(f"{t['label']}: amount (x LTM EBITDA)", t["multiple"], "x", name=f"{k}_x", source=t["source"],
                 rationale=t["rationale"])
        book.add(f"{t['label']}: all-in cash interest rate", t["rate"], "pct", name=f"{k}_rate", source=t["source"])
        book.add(f"{t['label']}: scheduled repayment / original amount, per year", t["amort"], "pct",
                 name=f"{k}_amort", source=t["source"])
        tr_names.append({"label": t["label"], "multiple": f"{k}_x", "rate": f"{k}_rate", "amort": f"{k}_amort",
                         "sweep": t["sweep"]})
    st = s.get("structure") or {}
    book.section("Optional deal structure (leave at zero to keep it off)")
    for nm, label, fmt, off, why in STRUCTURE:
        book.add(label, st.get(nm, off), fmt, name=nm, source="user request" if nm in st else "assumption: off",
                 rationale=why)
    book.section("Steps in the Returns tables")
    for nm, label, fmt, dflt, why in STEPS:
        book.add(label, st.get(nm, dflt), fmt, name=nm, source="user request" if nm in st else "assumption",
                 rationale=why)
    tr_names = tr_names + [{"label": "PIK notes", "multiple": "pik_x", "rate": "pik_rate", "amort": None,
                            "sweep": False, "pik": True}]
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
    lbo = B.lbo(lw, 3, model, tr_names, title_text="LBO", options=OPTION_NAMES)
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
                 f'=IF({RECAP_ON},"n/a",IFERROR((({c}$4*{exit_base}-LBO!${LL}${lr["total_debt"]}+LBO!${LL}${lr["cash"]})/'
                 f'($A{rr}*{entry_base}*(1+lbo_fees_pct)+min_cash-{debt0}))^(1/LBO!$B${lr["years"]})-1,"NM"))', "pct")
    B.define_name(wb, "returns_irr_base", "Returns!$D$7")
    rw["A11"] = "Money multiple (MOIC) by entry and exit multiple"
    rw["A11"].font = B.Font(name=B.FONT, bold=True)
    for j, c in enumerate(gc):
        B._f(rw, f"{c}11", f"={c}4", "x")
    for k, rr in enumerate(range(12, 17)):
        B._f(rw, f"A{rr}", f"=A{5 + k}", "x")
        for c in gc:
            B._f(rw, f"{c}{rr}",
                 f'=IF({RECAP_ON},"n/a",IFERROR(({c}$11*{exit_base}-LBO!${LL}${lr["total_debt"]}+LBO!${LL}${lr["cash"]})/'
                 f'($A{rr}*{entry_base}*(1+lbo_fees_pct)+min_cash-{debt0}),"NM"))', "x")
    B.widths(rw, default=12, first=44)
    B.add_check(wb, "Returns grid: the centre cell equals the LBO's IRR",
                f"=IF({RECAP_ON},0,IFERROR(returns_irr_base-lbo_irr,1))", sheet="Checks")
    write_sensitivities(wb, rw, wb["Scenarios"], model, tr_names, lr, an, n, rows, LC, LL, lbo["header_row"])
    wb["Scenarios"].print_area = "A1:G40"      # working: one page shows how a run is built, not 70 pages of the rest

    # ---- Comps
    methods = []
    if s["peers"]:
        write_comps_tab(wb, wb["Comps"], s["peers"], s.get("peers_reasons") or [])
        if any(p["illustrative"] for p in s["peers"]):
            cw = wb["Comps"]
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
                    "low": "=lbo_max_ev_at_hurdle_high", "high": "=lbo_max_ev_at_hurdle_low"})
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
         'TEXT(lbo_irr_low,"0%")&" it could pay up to $"&TEXT(lbo_max_ev_at_hurdle_low,"#,##0")&"m of enterprise value; to earn "&'
         'TEXT(lbo_irr_high,"0%")&", up to $"&TEXT(lbo_max_ev_at_hurdle_high,"#,##0")&"m."')
    out["B3"].alignment = out["B4"].alignment = B.Alignment(wrap_text=False, vertical="top")
    B.header(out, 6, ["Measure", "Value"])
    measures = [("Purchase enterprise value ($m)", f"=LBO!B{lr['ev']}", "usd"),
                ("Sponsor equity ($m)", f"=LBO!B{lr['sponsor_eq']}", "usd"),
                ("Sponsor equity share of sources (%)", f"=LBO!B{lr['eq_share']}", "pct"),
                ("Total debt / LTM EBITDA at entry (x)", f"=LBO!B{lr['lev']}", "x"),
                (f"Revenue, {labels[-1]} ($m)", f"=Model!{LC}{rows['revenue']}", "usd"),
                (f"EBITDA, {labels[-1]} ($m)", f"=Model!{LC}{rows['ebitda']}", "usd"),
                ("Exit enterprise value ($m)", f"=LBO!B{lr['exit_ev']}", "usd"),
                ("Exit equity value ($m)", f"=LBO!B{lr['exit_eq']}", "usd"),
                ("Sponsor IRR (%)", "=lbo_irr", "pct"),
                ("Money multiple (x)", "=lbo_moic", "x"),
                ("Total debt / EBITDA at exit (x)", f"=LBO!{LL}{lr['lev_t']}", "x"),
                ("Most a sponsor could pay, higher hurdle ($m EV)", "=lbo_max_ev_at_hurdle_high", "usd"),
                ("Most a sponsor could pay, lower hurdle ($m EV)", "=lbo_max_ev_at_hurdle_low", "usd")]
    for i, (lab, expr, fmt) in enumerate(measures, start=7):
        out.cell(row=i, column=1, value=lab)
        B._f(out, f"B{i}", expr, fmt)
    B.define_name(wb, "deal_exit_ev", f"LBO!$B${lr['exit_ev']}")
    write_bridge(wb, out, lr, LL, 22)
    describe(wb, {"Model": "Operating forecast: revenue, EBITDA, D&A, capex and working capital by year.",
                  "LBO": "Sources and uses, debt schedule with the cash sweep, exit, IRR and MOIC.",
                  "Returns": "IRR and MOIC by entry and exit multiple, by debt, by exit year, by growth and margin.",
                  "Scenarios": "Working for the Returns tables (the model run again for each row). Nothing to change.",
                  "Comps": "Peers' multiples from their latest 10-K and the last close, source by row.",
                  "Valuation": "Football field: enterprise value by method against the purchase price.",
                  "Outputs": "The answer: returns, the price, leverage. Start here."})
    B.widths(out, {"A": 50, "B": 18})
    points = left_over(s)
    G.tell(wb, points)
    safe = re.sub(r"[^\w]+", "_", company).strip("_")[:50] or "Target"
    path = Path(root) / (name or f"{safe}_LBO_model.xlsx")
    wb.save(path)
    ill = [p["name"] for p in s["peers"] if p["illustrative"]]
    notes = plain_notes(dict(s, open_points=points), path, tr_names, labels)
    return {"path": str(path), "inputs": s["inputs"], "missing": [], "notes": notes, "years": years,
            "illustrative_peers": ill, "company": company, "open_points": points}


def _scenario_block(sc, r, label, model, tr_names, lr_main, rows_main, g_ref=None, m_ref=None, scale_ref=None):
    """One re-run of the whole deal on the Scenarios tab: the same debt schedule and exit as the LBO tab, with the
    debt scaled (leverage table) or the growth and margin shifted (growth and margin table). Returns the LBO rows."""
    from engines.sheets import builder as B
    cols = model["cols"]
    mdl = model
    if g_ref is not None:
        B.section(sc, r, f"{label}: operating forecast with the shifts", len(cols) + 2)
        sc.cell(row=r + 1, column=1, value="Revenue growth shift (percentage points)")
        B._f(sc, f"B{r + 1}", g_ref, "pct")
        sc.cell(row=r + 2, column=1, value="EBITDA margin shift (percentage points)")
        B._f(sc, f"B{r + 2}", m_ref, "pct")
        hdr = r + 3
        B.header(sc, hdr, ["Line item", "LTM"] + model["labels"])
        k = {n: hdr + 1 + i for i, n in enumerate(("growth", "revenue", "margin", "ebitda", "dep", "additions", "cf_nwc"))}
        for n, lab in (("growth", "Revenue growth (%)"), ("revenue", "Revenue ($m)"), ("margin", "EBITDA margin (%)"),
                       ("ebitda", "EBITDA ($m)"), ("dep", "Depreciation and amortisation ($m)"),
                       ("additions", "Capital expenditure ($m)"), ("cf_nwc", "(Increase) / decrease in working capital ($m)")):
            sc.cell(row=k[n], column=1, value=lab)
        B._f(sc, f"B{k['revenue']}", f"=Model!B{rows_main['revenue']}", "usd")
        for i, c in enumerate(cols):
            pv = "B" if i == 0 else cols[i - 1]
            B._f(sc, f"{c}{k['growth']}", f"=Model!{c}{rows_main['growth']}+$B${r + 1}", "pct")
            B._f(sc, f"{c}{k['revenue']}", f"={pv}{k['revenue']}*(1+{c}{k['growth']})", "usd")
            B._f(sc, f"{c}{k['margin']}", f"=Model!{c}{rows_main['margin']}+$B${r + 2}", "pct")
            B._f(sc, f"{c}{k['ebitda']}", f"={c}{k['revenue']}*{c}{k['margin']}", "usd")
            B._f(sc, f"{c}{k['dep']}", f"={c}{k['revenue']}*da_pct", "usd")
            B._f(sc, f"{c}{k['additions']}", f"={c}{k['revenue']}*capex_pct", "usd")
            B._f(sc, f"{c}{k['cf_nwc']}", f"=-({c}{k['revenue']}-{pv}{k['revenue']})*nwc_pct", "usd")
        mdl = {"sheet": "Scenarios", "rows": k, "cols": cols, "labels": model["labels"]}
        r = hdr + 8
    elif scale_ref is not None:
        sc.cell(row=r, column=1, value=f"{label}: factor applied to every debt amount")
        B._f(sc, f"B{r}", scale_ref, "num2")
        scale = f"$B${r}"
        r += 2
    out = B.lbo(sc, r, mdl, tr_names, title_text=label, options=OPTION_NAMES,
                debt_scale=scale if scale_ref is not None else None, support=True)
    return out


def write_sensitivities(wb, rw, sc, model, tr_names, lr, an, n, rows, LC, LL, hdr_row):
    """The tables a PE associate looks for after the entry / exit grid: IRR by leverage and exit multiple, by exit
    year and exit multiple, and by growth and margin. Live formulas: the leverage and growth / margin cells read a
    full re-run of the deal on the Scenarios tab; the exit-year cells read the LBO tab's own years."""
    from engines.sheets import builder as B
    from openpyxl.utils import get_column_letter as L
    ex_rev = bool(an.get("exit_rev"))
    gc = [L(2 + j) for j in range(5)]
    sc["A1"] = "Working for the tables on the Returns tab: the deal run again for each row. Nothing to change here."
    sc["A1"].font = B.Font(name=B.FONT, bold=True)
    bold = lambda ref: setattr(rw[ref], "font", B.Font(name=B.FONT, bold=True))  # noqa: E731

    # ---- IRR by leverage and exit multiple
    r0 = 19
    rw[f"A{r0}"] = "IRR by total debt / EBITDA at entry (rows) \\ exit multiple (columns)"
    bold(f"A{r0}")
    for c in gc:
        B._f(rw, f"{c}{r0 + 1}", f"={c}$4", "x")
    rw[f"A{r0 + 1}"] = "Debt / EBITDA"
    B._f(rw, f"A{r0 + 4}", f"=LBO!$B${lr['lev']}", "x")
    B._f(rw, f"A{r0 + 3}", f"=MAX(0,A{r0 + 4}-lev_step)", "x")
    B._f(rw, f"A{r0 + 2}", f"=MAX(0,A{r0 + 3}-lev_step)", "x")
    B._f(rw, f"A{r0 + 5}", f"=A{r0 + 4}+lev_step", "x")
    B._f(rw, f"A{r0 + 6}", f"=A{r0 + 5}+lev_step", "x")
    sr = 3
    lev_rows = {}
    for k in range(5):
        ar = r0 + 2 + k
        out = _scenario_block(sc, sr, f"Debt at row {k + 1} of the leverage table", model, tr_names, lr, rows,
                              scale_ref=f"=IFERROR(Returns!$A${ar}/LBO!$B${lr['lev']},1)")
        lev_rows[k] = out["rows"]
        sr = out["next_row"] + 2
        br = out["rows"]
        base = f"Model!${LC}${rows['revenue']}" if ex_rev else f"Scenarios!${L(2 + n)}${br['ebitda']}"
        for c in gc:
            B._f(rw, f"{c}{ar}",
                 f'=IF({RECAP_ON},"n/a",IFERROR((({c}${r0 + 1}*{base}-Scenarios!${L(2 + n)}${br["total_debt"]}'
                 f'+Scenarios!${L(2 + n)}${br["cash"]})/Scenarios!$B${br["equity"]})^(1/Scenarios!$B${br["years"]})-1,"NM"))',
                 "pct")
    # ---- IRR by exit year and exit multiple
    r1 = r0 + 9
    yrs = list(range(3, min(7, n) + 1))
    rw[f"A{r1}"] = "IRR by exit year (rows) \\ exit multiple (columns)"
    bold(f"A{r1}")
    rw[f"A{r1 + 1}"] = "Exit year"
    for c in gc:
        B._f(rw, f"{c}{r1 + 1}", f"={c}$4", "x")
    year_row = {}
    for i, yv in enumerate(yrs):
        rr = r1 + 2 + i
        year_row[yv] = rr
        col = L(2 + yv)
        B._f(rw, f"A{rr}", f"=COLUMNS(LBO!$C${hdr_row}:${col}${hdr_row})", "int")
        base = f"Model!${col}${rows['revenue']}" if ex_rev else f"LBO!${col}${lr['ebitda']}"
        for c in gc:
            B._f(rw, f"{c}{rr}",
                 f'=IF({RECAP_ON},"n/a",IFERROR((({c}${r1 + 1}*{base}-LBO!${col}${lr["total_debt"]}'
                 f'+LBO!${col}${lr["cash"]})/LBO!$B${lr["equity"]})^(1/$A{rr})-1,"NM"))', "pct")
    if n < 7:
        rw[f"A{r1 + 2 + len(yrs)}"] = (f"The forecast runs {n} years, so later exit years are not shown; ask for a 7-year "
                                       "model to see them.")
    # ---- IRR by growth and margin
    r2 = r1 + 4 + len(yrs)
    rw[f"A{r2}"] = "IRR by revenue growth shift (rows) \\ EBITDA margin shift (columns), at the exit multiple above"
    bold(f"A{r2}")
    rw[f"A{r2 + 1}"] = "Growth shift / margin shift"
    for j, c in enumerate(gc):
        B._f(rw, f"{c}{r2 + 1}", f"={j - 2}*margin_step", "pct")
    gm_rows = {}
    for i in range(5):
        ar = r2 + 2 + i
        B._f(rw, f"A{ar}", f"={i - 2}*growth_step", "pct")
        for j, c in enumerate(gc):
            out = _scenario_block(sc, sr, f"Growth and margin case {i * 5 + j + 1}", model, tr_names, lr, rows,
                                  g_ref=f"=Returns!$A${ar}", m_ref=f"=Returns!${c}${r2 + 1}")
            sr = out["next_row"] + 2
            B._f(rw, f"{c}{ar}", f"=Scenarios!$B${out['rows']['irr']}", "pct")
            gm_rows[(i, j)] = ar
    B.widths(rw, default=12, first=44)
    for sh in (sc,):
        sh.column_dimensions["A"].width = 56
    # ---- the middle of each table is the LBO
    B.add_check(wb, "Returns: the leverage table's centre equals the LBO's IRR",
                f"=IF({RECAP_ON},0,IFERROR(Returns!D{r0 + 4}-lbo_irr,1))")
    if n in year_row:
        B.add_check(wb, "Returns: the exit-year table's final year equals the LBO's IRR",
                    f"=IF({RECAP_ON},0,IFERROR(Returns!D{year_row[n]}-lbo_irr,1))")
    B.add_check(wb, "Returns: the growth and margin table's centre equals the LBO's IRR",
                f"=IFERROR(Returns!D{r2 + 4}-lbo_irr,1)")


def write_bridge(wb, out, lr, LL, r0):
    """Where the sponsor's gain comes from: higher EBITDA, a different multiple, debt paid down, less the fees, plus
    any dividends. Formulas, a waterfall chart and a check that the parts add up to the gain."""
    from engines.sheets import builder as B
    from openpyxl.chart import BarChart, Reference
    from openpyxl.chart.shapes import GraphicalProperties
    from openpyxl.drawing.line import LineProperties
    B.section(out, r0, "Where the return comes from: the sponsor's equity from entry to exit ($m)", 4)
    B.header(out, r0 + 1, ["Step", "Amount ($m)", "Running total ($m)"])
    for i, lab in enumerate(("Chart: hidden base", "Chart: total", "Chart: increase", "Chart: decrease")):
        c = out.cell(row=r0 + 1, column=5 + i, value=lab)
        c.font = B.Font(name=B.FONT, italic=True, color="8A93A3")
    share = f"IFERROR(LBO!$B${lr['sponsor_eq']}/LBO!$B${lr['equity']},1)"
    debt0 = "(" + "+".join(f"LBO!$B${lr[k]}" for k in lr if re.fullmatch(r"src_\d+", k)) + ")"
    steps = [
        ("Sponsor equity put in at entry", f"=LBO!$B${lr['sponsor_eq']}", "total"),
        ("Higher EBITDA, valued at the entry multiple",
         f"={share}*(LBO!${LL}${lr['ebitda']}-lbo_ltm_ebitda)*lbo_entry_multiple", "delta"),
        ("Exit multiple above (or below) the entry multiple",
         f"={share}*(lbo_exit_multiple-lbo_entry_multiple)*LBO!${LL}${lr['ebitda']}", "delta"),
        ("Debt paid down and cash built",
         f"={share}*(({debt0}-LBO!$B${lr['min_cash_use']})-(LBO!${LL}${lr['total_debt']}-LBO!${LL}${lr['cash']}))",
         "delta"),
        ("Fees and costs paid at entry", f"=-{share}*LBO!$B${lr['fees']}", "delta"),
        ("Dividends paid out during the hold", f"={share}*SUM(LBO!$C${lr['div']}:${LL}${lr['div']})", "delta"),
    ]
    first = r0 + 2
    r = first
    for lab, expr, kind in steps:
        out.cell(row=r, column=1, value=lab)
        B._f(out, f"B{r}", expr, "usd")
        if kind == "total":
            B._f(out, f"C{r}", f"=B{r}", "usd")
            B._f(out, f"E{r}", "=0", "usd")
            B._f(out, f"F{r}", f"=B{r}", "usd")
            B._f(out, f"G{r}", "=0", "usd")
            B._f(out, f"H{r}", "=0", "usd")
        else:
            B._f(out, f"C{r}", f"=SUM(B${first}:B{r})", "usd")
            B._f(out, f"E{r}", f"=MIN(C{r - 1},C{r})", "usd")
            B._f(out, f"F{r}", "=0", "usd")
            B._f(out, f"G{r}", f"=MAX(B{r},0)", "usd")
            B._f(out, f"H{r}", f"=MAX(-B{r},0)", "usd")
        r += 1
    last_step = r - 1
    out.cell(row=r, column=1, value="Sponsor equity at exit, with any dividends")
    B._f(out, f"B{r}", f"=SUM(B{first}:B{last_step})", "usd", total=True)
    B._f(out, f"C{r}", f"=C{last_step}", "usd", total=True)
    B._f(out, f"E{r}", "=0", "usd")
    B._f(out, f"F{r}", f"=B{r}", "usd")
    B._f(out, f"G{r}", "=0", "usd")
    B._f(out, f"H{r}", "=0", "usd")
    end = r
    B.add_check(wb, "Outputs: the bridge adds up to the sponsor's equity at exit plus dividends",
                f"=Outputs!B{end}-{share}*(LBO!$B${lr['exit_eq']}+SUM(LBO!$C${lr['div']}:${LL}${lr['div']}))")
    B.add_check(wb, "Outputs: the bridge's gain equals the money multiple less one, times the cheque",
                f"=IFERROR((Outputs!B{end}-Outputs!B{first})-(lbo_moic-1)*LBO!$B${lr['sponsor_eq']},1)")
    ch = BarChart()
    ch.type, ch.grouping, ch.overlap, ch.gapWidth = "col", "stacked", 100, 50
    ch.title = "Where the return comes from ($m)"
    ch.height, ch.width = 8, 18
    for col in (5, 6, 7, 8):
        ch.add_data(Reference(out, min_col=col, min_row=r0 + 1, max_row=end), titles_from_data=True)
    ch.set_categories(Reference(out, min_col=1, min_row=first, max_row=end))
    ch.series[0].graphicalProperties = GraphicalProperties(noFill=True, ln=LineProperties(noFill=True))
    for sr_, colr in zip(ch.series[1:], ("2557D6", "157347", "C0392B")):
        sr_.graphicalProperties = GraphicalProperties(solidFill=colr)
    ch.legend = None
    ch.y_axis.numFmt = B.fmt_code("usd")
    out.add_chart(ch, f"A{end + 2}")


PLAIN = {n: lab for n, lab, _, _ in INPUTS}


def _shown(v, fmt: str) -> str:
    return (f"{v:.1%}" if fmt == "pct" else f"{v:.1f}x" if fmt == "x" else f"${v:,.0f}m" if fmt == "usd"
            else f"{v:,.1f}")


def headline(path: str, exit_assumed: bool = False) -> str:
    """The answer in one sentence, read from the recalculated workbook's Outputs (without a LibreOffice, or when it
    could not recalculate the workbook, a sentence that says the returns were not calculated, and why). When
    the exit multiple was assumed, the IRR at the lowest exit on the grid follows it (MD review: a 30x exit on a
    business growing 5% carried the headline)."""
    try:
        from engines.sheets.qa import values_or_why
        v, why = values_or_why(path)
        if v is None:                                 # said, never left out: the IRR was not calculated here
            return (f"The returns were not calculated here ({why.rstrip('.')}); they show when the file is opened "
                    "in Excel.")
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
        # the user's own figure stands in for it (below); a name the model has no line for is an open point, never "used"
        if k == "sens_step" or replaced.get(k) or k not in PLAIN:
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
    out += told(s.get("open_points") or [])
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
    st = s.get("structure") or {}
    on = [lab for k, lab in (("revolver_limit", "a revolver"), ("pik_x", "PIK notes"), ("min_cash", "a minimum cash balance"),
                             ("mgmt_rollover", "a management rollover"), ("recap_amount", "a dividend recap"))
          if st.get(k)]
    out.append("Simplifications to know: interest is charged on opening debt balances, cash earns nothing, and "
               "there is no cap on interest deductibility. " +
               ("Your structure includes " + ", ".join(on) + "." if on else
                "A revolver, minimum cash, PIK notes, a management rollover and a dividend recap are in the model "
                "but switched off; set them in the Optional deal structure block on the Inputs tab."))
    if s.get("peers"):
        out.append("Peer figures come from each company's filings (the last twelve months where its quarterly reports "
                   "give them, else the last annual report), with EBITDA adjusted for stock compensation and cash "
                   "including short-term investments; each row names its source and period on the Comps tab. "
                   + PEER_NOTE)
    if s.get("peers") and not s.get("peers_given"):
        out.append("Peers I chose (tell me if you want others): " + ", ".join(p["name"] for p in s["peers"]) + ".")
    if s.get("peers_reasons"):
        out.append("About the peers: " + " ".join(s["peers_reasons"]))
    elif s.get("peers_failed"):
        out.append("Left out of the comps (no annual report in the last 18 months: acquired, delisted or not a US "
                   "filer): " + ", ".join(s["peers_failed"]) + ".")
    if s.get("peers_too_big"):
        out.append("Left out as far larger than the target (revenue over nine times its): "
                   + ", ".join(s["peers_too_big"]) + ".")
    if s.get("peer_names") and not s.get("peers") and s.get("peers_dropped") is not None:
        out.append("No comps: none of the peers could be sourced (filings or a quote), and I did not make figures up.")
    elif s.get("peers_short"):
        out.append(f"Only {s.get('peers_full', 0)} of the peers have full data (price, shares, debt, cash, revenue and "
                   "EBITDA), so the comps show what is sourced and their median rests on few names; the blank cells "
                   "are what each peer lacks, said above. Attach their annual reports to complete them.")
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
                  if p.get("price") and p.get("ebitda", 0) > 0
                  and 0 < (p["price"] * p["shares"] + p["debt"] - p["cash"]) / p["ebitda"] <= 100)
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
    given = peers_given(task or "")
    if given:                                                # confirmed by the user: theirs, not the model's
        names = given[:PEERS_MOST]
        spec = dict(spec, peer_names=names, peer_labels={}, peers_given=True,
                    unused=list(spec.get("unused") or []) + peers_over(given))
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
    priced = [r for r in rows if r.get("price", True)]    # a peer with no price in its own currency has no multiple yet
    full = [r for r in priced if not r.get("lacks")]
    if len(full) >= 3:
        spec = anchor_entry(dict(spec, peers=rows))
    # fewer than three with full data: the comps are still built with what is sourced (never invented), and the reply
    # says which peers lack what; the entry price is not anchored on so thin a set
    spec = dict(spec, peers=rows, peers_failed=failed,
                peers_reasons=PEERS.user_sentences(rows, failed) if (failed or rows) else [],
                peers_dropped=[], peers_short=len(full) < 3 and bool(rows), peers_full=len(full))
    return spec


def build(task: str, ws, client, model: str, task_id: str = "sheets", company: str | None = None) -> dict:
    """company: the job's own target after its first build, so a revision round never moves it to another company."""
    raw = ask_inputs(task, client, model, task_id)
    if company:
        raw["company"] = company
    spec = source_peers(clean(raw), want=peers_wanted(task), task=task)
    return build_from(spec, ws.root)


# ---------------------------------------------------------------------------------------------- comps on their own
COMPS = re.compile(r"(?i)\bcomps\b|comparable compan|trading comparables|peer (?:multiples|trading|set)|"
                   r"trading multiples")

PEERS_PROMPT = """List the listed companies whose trading multiples the request asks for: the ones it names (as US
tickers), or, when it names a sector or a target, 5-8 US-listed peers a banker would use. Give no figures: they are
fetched from SEC filings and market prices in code. Set "named" to true for a company the request itself names, false
for one you chose. Return ONLY JSON:
{"title": "short workbook title", "target": "the company the comps are for, or empty",
 "peers": [{"name": "Veeva Systems", "ticker": "VEEV", "named": false}]}"""

# The user's confirmed peer list rides on the request as a last line: "Peers: VEEV, BSY, PTC".
PEERS_LINE = re.compile(r"(?im)^[ \t]*peers?[ \t]*:[ \t]*(.+?)[ \t]*$")


def peers_given(task: str) -> list[str]:
    """The peers the user confirmed or typed ("Peers: VEEV, BSY, PTC" on a line of its own), or []."""
    ms = PEERS_LINE.findall(task or "")
    if not ms:
        return []
    return [x.strip() for x in re.split(r"\s*[,;]\s*|\s+and\s+", ms[-1]) if x.strip()]


PEERS_MOST = 12


def peers_over(names: list) -> list:
    """The open point for confirmed peers beyond the number the comps take."""
    over = names[PEERS_MOST:]
    return [f"Not used: {', '.join(over)} in peers. The comps take {PEERS_MOST} companies, the first ones listed."] if over \
        else []


def propose_peers(task: str, client=None, model: str | None = None, task_id: str = "peers") -> list[dict]:
    """The peers the model would use, [{"name", "ticker", "named"}], so the user can confirm them before the build."""
    if client is None:
        from meshpool_harness.core.client import LiveClient
        from meshpool_harness.providers import configured_model
        client, model = LiveClient("forge_model"), configured_model(model)
    got = ask_peers(task, client, model, task_id).get("peers") or []
    return [{"name": str(p.get("name") or p.get("ticker")).strip(), "ticker": str(p.get("ticker") or "").strip(),
             "named": bool(p.get("named"))} for p in got if isinstance(p, dict) and (p.get("name") or p.get("ticker"))]


def peers_needed_text(peers: list[dict], tool: str = "make_spreadsheet") -> str:
    """The tool answer that asks the user to confirm the peers (like the deck brief: the agent asks with ask_user)."""
    shown = ", ".join(f"{p['name']} ({p['ticker']})" if p.get("ticker") and p["ticker"] != p["name"] else p["name"]
                      for p in peers)
    tickers = ", ".join(p.get("ticker") or p["name"] for p in peers)
    qs = [{"header": "Peers", "question": f"I would compare against these companies: {shown}. Build with these?",
           "options": [{"label": "Build with these", "description": "Use this list as it is", "recommended": True},
                       {"label": "Change the list", "description": "Choose Other and type the companies you want, "
                                                                    "by name or ticker", "recommended": False}]}]
    return "\n".join([
        "PEERS NEEDED: nothing was built yet. The model compares a company with its peers, and the user has not seen "
        "which ones. Ask the user (Meshpool agents: one ask_user call with this question; if you were told not to "
        "check in, skip the question and build with the list below, then name the peers in your reply). Then call "
        f"{tool} again with the same request and one more line at the end: Peers: <the confirmed tickers, comma "
        "separated>.", "",
        f"Proposed peers: {shown}", f"To build with them: add the line  Peers: {tickers}", "",
        "questions_json: " + json.dumps(qs, ensure_ascii=False)])


def peers_needed(task: str, tool: str = "make_spreadsheet", propose=None) -> str | None:
    """None when the build can go ahead; else the PEERS NEEDED text. A comps or deal model with comps is not built on
    peers the user has not seen: asked once, then the confirmed list rides on the request. Not asked when the request
    already gives the peers or says to use defaults, when every peer is one the request names, or when no list can
    be proposed (then the build goes ahead and its reply lists the peers)."""
    t = task or ""
    if os.environ.get("MH_PEER_DATA", "1") == "0" or os.environ.get("MH_ASK_AUTO") == "1" or peers_given(t):
        return None
    if not ((applies(t) or applies_comps(t)) and ASKS_PEERS.search(t)):
        return None
    if re.search(r"(?i)\buse (?:the )?defaults\b|\bbrief[_ ]ok\b|\byour (?:call|choice)\b|\bdon'?t ask\b|\bno questions\b", t):
        return None
    try:
        peers = (propose or propose_peers)(t)
    except Exception:  # noqa: BLE001 - never block a build on the proposal itself
        return None
    if not peers or all(p.get("named") for p in peers):
        return None
    return peers_needed_text(peers, tool)


PEER_TEXT = [("name", "Company"), ("ccy", "Reports in")]


def peer_inputs(rows: list | None = None) -> list:
    """The Comps input columns. The price comes first with its date and source beside it: a banker pastes the
    terminal's price over it and every multiple updates. Peers in other currencies: no dollar signs in the headings."""
    usd = all(str(r.get("ccy") or "USD").upper() == "USD" for r in rows or [])
    m = "($m)" if usd else "(m)"
    return [("price", "Share price ($)" if usd else "Share price", "usd2"), ("price_date", "Price date", "text"),
            ("price_src", "Price source", "text"),
            ("shares", "Shares outstanding, basic (m)", "num"),
            ("debt", f"Total debt {m}", "usd"), ("cash", f"Cash and short-term investments {m}", "usd"),
            ("revenue", f"Revenue, LTM {m}", "usd"), ("ebitda", f"Adj. EBITDA, LTM {m}", "usd")]


PEER_INPUTS = peer_inputs()


def write_comps_tab(wb, cw, rows: list, reasons: list | None = None) -> dict:
    """The Comps tab: a note on where prices come from, the table (price, its date and source as blue input cells; a
    figure's derivation in its cell comment) and, under it, what to know about the peers in plain words."""
    from engines.sheets import builder as B
    usd = all(str(r.get("ccy") or "USD").upper() == "USD" for r in rows)
    B.title(cw, "Trading comparables ($m, except per share)" if usd else "Trading comparables (millions of each "
                                                                           "company's reporting currency)")
    cw.cell(row=2, column=1, value=PEER_NOTE).font = B.Font(name=B.FONT, italic=True)
    calcs = nm_calcs(wb)
    if not usd:
        calcs = [(k, lab.replace("($m)", "(m)"), e, f) for k, lab, e, f in calcs]
    t = B.comps_table(cw, 3, rows, inputs=peer_inputs(rows), calcs=calcs, text=PEER_TEXT)
    for k in ("price_date", "price_src"):
        cw.column_dimensions[t["cols"][k]].width = 14 if k == "price_date" else 34
    cw.column_dimensions[t["cols"]["ccy"]].width = 11
    notes = list(dict.fromkeys(list(reasons or []) + [n["text"] for r in rows for n in r.get("notes") or []]))
    r = t["next_row"]
    if notes:
        cw.cell(row=r, column=1, value="About these peers").font = B.Font(name=B.FONT, bold=True)
        for i, n in enumerate(notes, start=1):
            cw.cell(row=r + i, column=1, value=n)
    return t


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
    given = peers_given(task)
    if given:                                        # the user's confirmed list: no model call for it
        return {"title": "Trading comparables", "target": "", "unused": peers_over(given),
                "peers": [{"name": g, "named": True} for g in given[:PEERS_MOST]]}
    try:
        return RP.ask(client, PEERS_SHAPE, (3000, 6000), model=model,
                      messages=[{"role": "system", "content": PEERS_PROMPT}, {"role": "user", "content": task[:20000]}],
                      temperature=0.0, task_id=f"{task_id}-peers", extra={"response_format": {"type": "json_object"}})
    except RuntimeError as e:
        raise RuntimeError(f"the model did not name the peers: {e}") from None


READS_FIGURES = G.names("revenue", "ebitda", "debt", "cash", "shares", "currency", "source", "period")
READS_COMPS = G.names("title", "target", "unused", peers=[G.names("name", "ticker", "named", figures=READS_FIGURES)])


def build_comps(spec: dict, root, name: str | None = None, **kw) -> dict:
    """A comps workbook from filed and market figures: Comps (inputs per peer, multiples as formulas, mean, median and
    quartiles) and Outputs. Peers listed outside the US come from their regional quote and their own filings (or the
    figures a peer carries from a file the user attached). Fewer than three with full data still builds, with what
    is sourced and the gaps said; raises only when no peer at all can be sourced."""
    from engines.sheets import builder as B
    names = [str(p.get("ticker") or p.get("name") or "").strip() for p in spec.get("peers") or [] if isinstance(p, dict)]
    labels = {str(p.get("ticker")).strip(): str(p.get("name")).strip()[:40] for p in spec.get("peers") or []
              if isinstance(p, dict) and p.get("ticker") and p.get("name")}
    given = {str(p.get("ticker") or p.get("name") or "").strip(): p["figures"] for p in spec.get("peers") or []
             if isinstance(p, dict) and isinstance(p.get("figures"), dict)}      # figures from a file the user attached
    if given and "figures_given" not in kw:
        kw["figures_given"] = given
    rows, failed = peer_data([n for n in names if n], labels=labels, **kw)
    points = list(spec.get("unused") or []) + G.not_used(spec, READS_COMPS, {}, {})
    filed = {str(r.get(k) or "").strip().upper() for r in rows if not r.get("regional") for k in ("ticker", "name")}
    points += [f"Not used: the figures given for {n} ({G._shown({k: v for k, v in f.items() if k in READS_FIGURES})}). Its "
               "own filings are used instead." for n, f in given.items() if not G._empty(f) and n.upper() in filed]
    if not rows:
        raise RuntimeError("no peer could be sourced from filings or a quote: "
                           + (" ".join(PEERS.user_sentences(rows, failed)) or ", ".join(failed or names)))
    short = sum(1 for r in rows if not r.get("lacks") and r.get("price")) < 3
    title = str(spec.get("title") or "Trading comparables")[:90]
    wb = B.banker_workbook(title, "Peers' trading multiples from their latest 10-K and the last market close",
                           author=prepared_by(), date=time.strftime("%Y-%m-%d"), middle=("Comps", "Outputs"))
    cw = wb["Comps"]
    t = write_comps_tab(wb, cw, rows, failed.sentences() if hasattr(failed, "sentences") else [])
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
    G.tell(wb, points)
    safe = re.sub(r"[^\w]+", "_", title).strip("_")[:50] or "Comps"
    path = Path(root) / (name or f"{safe}.xlsx")
    wb.save(path)
    unpriced = [r["name"] for r in rows if not r.get("price")]
    notes = [f"{len(rows)} peers from their filings (the last twelve months where the quarterly reports give them, "
             "else the last annual report); equity value, EV and the multiples are formulas, and each row names its "
             "source and period on the Comps tab. Share counts are basic (the filing's cover), so equity values are "
             "slightly understated against diluted counts.", *told(points),
             PEER_NOTE + " The price column is yours to overwrite: every multiple updates."]
    if unpriced:
        notes.append("Enter a price for " + ", ".join(unpriced) + " (the multiples show NM until you do).")
    if short:
        notes.append(f"Fewer than three peers have full data ({sum(1 for r in rows if not r.get('lacks') and r.get('price'))}"
                     f" of {len(rows)}): the comps are built with what is sourced, so the median and quartiles rest on "
                     "few names. Each peer's gaps are said below; attach its annual report to fill them.")
    notes += [x for x in PEERS.user_sentences(rows, failed) if not x.startswith("No price for")] \
        if (failed or any(r.get("notes") for r in rows)) else []
    if failed and not hasattr(failed, "sentences"):
        notes.append("Left out (no annual report in the last 18 months: acquired, delisted or not a US filer): "
                     + ", ".join(failed) + ".")
    return {"path": str(path), "notes": notes, "peers": [r["name"] for r in rows], "table": t, "open_points": points,
            "peers_failed": list(failed), "peer_reasons": getattr(failed, "reasons", {})}
