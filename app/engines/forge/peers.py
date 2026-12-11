"""The comparison data a deck argues from: peers and their multiples, computed in code.

Root cause found 8 Dec 2026 (docs: /mnt/project-files/deck-diagnosis/diagnosis.md): research gathered the subject's own
filing and price only, so the synthesis had nothing to compare it with and every verdict was "own it, the cash is
fine". The hand-written synthesis-v4 deck that beat it argued "24x FCF against 36-37x for peers": a peer comparison.

peer_facts() proposes 4-5 listed peers (one model call; every ticker is then checked against the SEC ticker file, so an
invented one is dropped), pulls each peer's filed figures and market price with the same functions as the subject,
and computes per company price / free cash flow, free-cash-flow yield, operating margin and revenue growth, then the
peer median and the subject's discount or premium to it. Every number is arithmetic on cited facts and says how; a
model never writes one.
"""
from __future__ import annotations

import datetime as _dt
import re
import statistics
from typing import Callable

PROMPT = """Name the 4 or 5 closest listed competitors or comparables of {subject} for a valuation comparison: same
business model and end market, {listing}, similar size where possible. Return JSON only:
{{"peers": [{{"name": str, "ticker": str, "why": str}}]}}"""
US_LISTING = "US-listed (a ticker the SEC knows)"
LOCAL_LISTING = ("listed on its home exchange or the region's (EGX, Tadawul, ADX, DFM, Boursa Kuwait, QSE and the like) "
                 "or in the US; give each ticker as Yahoo Finance writes it, with its exchange suffix (.CA, .SR, .AD, .AE, "
                 ".KW, .QA; none for a US listing)")


def local_subject(market: str = "", ticker: str = "") -> bool:
    """The subject is listed outside the US: its peers are asked for on its own and its region's exchanges too."""
    m = str(market or "").strip().lower()
    if ticker and "." in ticker and ticker.rsplit(".", 1)[1].upper() in {"CA", "SR", "AD", "AE", "DU", "KW", "QA", "BH", "OM"}:
        return True
    return bool(m) and not re.search(r"\b(us|u\.s\.|usa|united states|nyse|nasdaq|amex)\b", m)


def propose(subject: str, ask: Callable[[str, str], dict], market: str = "", local: bool | None = None) -> list[dict]:
    local = local_subject(market) if local is None else local
    try:
        got = ask("You are an equity research associate choosing a comparable-company set.",
                  PROMPT.format(subject=subject, listing=LOCAL_LISTING if local else US_LISTING)
                  + (f"\nMarket: {market}" if market else ""))
    except Exception:  # noqa: BLE001 - no peers is a smaller deck, never a failed one
        return []
    out = []
    for p in (got.get("peers") if isinstance(got, dict) else None) or []:
        if isinstance(p, dict) and str(p.get("ticker") or "").strip():
            out.append({"name": str(p.get("name") or "").strip(), "ticker": str(p["ticker"]).strip().upper(),
                        "why": str(p.get("why") or "")[:160]})
    return out[:5]


def _by_company(facts: list[dict]) -> dict:
    by: dict[str, dict] = {}
    for f in facts:
        if f.get("company") and f.get("label") and isinstance(f.get("value"), (int, float)):
            slot = by.setdefault(f["company"], {})
            if f["label"] not in slot or (f.get("annual") and not slot[f["label"]].get("annual")):
                slot[f["label"]] = f
    return by


_PER = re.compile(r"for the period (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)")


def _flow(f: dict | None) -> tuple[float, bool] | None:
    """A flow's yearly value: as filed when it covers a year, else the filed period scaled to 365 days (True = scaled).
    Nine months of a seasonal business is an estimate, so a scaled figure is said to be scaled."""
    if not f or not isinstance(f.get("value"), (int, float)):
        return None
    if f.get("annual", True):
        return float(f["value"]), False
    m = _PER.search(f.get("text", ""))
    if not m:
        return None
    try:
        days = (_dt.date.fromisoformat(m.group(2)) - _dt.date.fromisoformat(m.group(1))).days
    except ValueError:
        return None
    return (float(f["value"]) * 365 / days, True) if days >= 60 else None


def metrics(facts: list[dict]) -> dict[str, dict]:
    """Per company: price / FCF, FCF yield, operating margin, revenue growth, each with the facts it came from."""
    out: dict[str, dict] = {}
    for co, c in _by_company(facts).items():
        fl = {k: _flow(c.get(k)) for k in ("operating cash flow", "capital expenditure", "revenue", "operating income")}
        g = lambda k: fl[k][0] if fl[k] else None   # noqa: E731
        sc = lambda *ks: " (nine-month figures scaled to a year)" if any(fl[k] and fl[k][1] for k in ks) else ""   # noqa: E731
        price, shares = c.get("share price", {}).get("value"), c.get("shares outstanding", {}).get("value")
        ocf, capex, rev, oi = g("operating cash flow"), g("capital expenditure"), g("revenue"), g("operating income")
        m: dict = {}
        if price and shares and ocf is not None and capex is not None and ocf - capex > 0:
            fcf, cap = ocf - capex, price * shares
            m["price / FCF"] = (cap / fcf, "x", f"market cap {cap / 1e9:,.1f}B / free cash flow {fcf / 1e9:,.2f}B"
                                + sc("operating cash flow", "capital expenditure"),
                                [c["share price"], c["shares outstanding"], c["operating cash flow"], c["capital expenditure"]])
            m["FCF yield"] = (fcf / cap * 100, "%", f"free cash flow {fcf / 1e9:,.2f}B / market cap {cap / 1e9:,.1f}B"
                              + sc("operating cash flow", "capital expenditure"), m["price / FCF"][3])
        if rev and oi is not None and rev > 0:
            m["operating margin"] = (oi / rev * 100, "%", f"operating income {oi / 1e9:,.2f}B / revenue {rev / 1e9:,.2f}B" + sc("operating income", "revenue"),
                                     [c["operating income"], c["revenue"]])
        gk = c.get("revenue 3-year growth")
        if gk:
            m["revenue growth"] = (gk["value"] * 100, "%", "3-year revenue CAGR, SEC XBRL", [gk])
        if m:
            out[co] = m
    return out


def comparison_facts(subject: str, facts: list[dict], no: int) -> list[dict]:
    """Derived facts: each peer's metrics, the peer median, and the subject's gap to it. Needs the subject and >= 2 peers."""
    mt = metrics(facts)
    subj = next((c for c in mt if subject and c.lower().startswith(subject.lower().split()[0])), None)
    if subj is None:
        return []
    peers = [c for c in mt if c != subj]
    out: list[dict] = []

    def add(co, label, text, srcs, value):
        out.append({"id": f"F{no + len(out)}", "research": True, "derived": True, "company": co, "label": label,
                    "value": value, "annual": True,
                    "text": f"{text} (computed: " + "; ".join(sorted({s['id'] for s in srcs if s.get('id')})) + ")"})
    for name in ("price / FCF", "FCF yield", "operating margin", "revenue growth"):
        vals = {c: mt[c][name] for c in [subj] + peers if name in mt[c]}
        for c, (v, unit, how, srcs) in vals.items():
            fmt = f"{v:.1f}x" if unit == "x" else f"{v:.1f}%"
            add(c, name, f"{c} {name} {fmt} = {how}", srcs, v)
        pv = [vals[c][0] for c in peers if c in vals]
        if subj in vals and len(pv) >= 2:
            med = statistics.median(pv)
            sv = vals[subj][0]
            rel = (sv / med - 1) * 100 if unit == "x" and med else sv - med
            word = "premium" if rel > 0 else "discount"
            amt = f"{abs(rel):.0f}%" if unit == "x" else f"{abs(rel):.1f} points"
            pf = f"{med:.1f}x" if unit == "x" else f"{med:.1f}%"
            add(subj, f"{name} vs peer median",
                f"{subj} {name} {sv:.1f}{'x' if unit == 'x' else '%'} against a peer median of {pf} "
                f"({len(pv)} peers: {', '.join(p for p in peers if p in vals)}): a {amt} {word}",
                [s for c in [subj] + peers if c in vals for s in vals[c][3]], rel)
            if len(pv) >= 4:                               # the median with the highest and lowest peer left out: a
                core = sorted(pv)[1:-1]                    # conclusion that only holds with an outlier is not one
                cm = statistics.median(core)
                crel = (sv / cm - 1) * 100 if unit == "x" and cm else sv - cm
                cpf = f"{cm:.1f}x" if unit == "x" else f"{cm:.1f}%"
                camt = f"{abs(crel):.0f}%" if unit == "x" else f"{abs(crel):.1f} points"
                add(subj, f"{name} vs peer median without outliers",
                    f"{subj} {name} {sv:.1f}{'x' if unit == 'x' else '%'} against a peer median of {cpf} with the highest "
                    f"({max(pv):.1f}) and lowest ({min(pv):.1f}) peer left out: a {camt} "
                    f"{'premium' if crel > 0 else 'discount'}; the call holds only if it has the same sign as the full median",
                    [s for c in [subj] + peers if c in vals for s in vals[c][3]], crel)
    return out


def peer_facts(subject: str, facts: list[dict], ask: Callable[[str, str], dict], no: int, *, market: str = "",
               xbrl=None, mkt=None, ticker_map: dict | None = None,
               local: bool | None = None) -> tuple[list[dict], list[dict]]:
    """(new facts, the peers used). xbrl/mkt default to the research module's functions (tests inject stubs). A subject
    listed outside the US (local) is compared with its home and regional listings too: a peer with an exchange suffix
    and no SEC filings is kept with its quote only (its price is a cited fact; nothing else is made up) and marked so."""
    from engines.forge import research as RS
    from engines.sheets.peers import regional_exchange
    xbrl = xbrl or RS.xbrl_facts
    mkt = mkt or RS.market_facts
    local = local_subject(market) if local is None else local
    new: list[dict] = []
    used: list[dict] = []
    for p in propose(subject, ask, market, local=local):
        if subject.lower() in (p["name"].lower(), p["ticker"].lower()):
            continue
        kw = {"ticker_map": ticker_map} if ticker_map else {}
        got = [] if regional_exchange(p["ticker"]) else xbrl([p["ticker"]], no + len(new), **kw)
        if not got and local and regional_exchange(p["ticker"]):
            quote = mkt([(p["name"], p["ticker"])], no + len(new), rates=False)
            if quote:                                    # a listed regional peer: its quote, no invented figures
                new += quote
                used.append(dict(p, company=p["name"], quote_only=True, exchange=regional_exchange(p["ticker"])))
            continue
        if not got:                                      # not an SEC filer, or an invented ticker: not a peer
            continue
        new += got
        co = got[0].get("company") or p["name"]
        new += mkt([(co, p["ticker"])], no + len(new), rates=False)
        used.append(dict(p, company=co))
    for i, f in enumerate(new):
        f["id"] = f"F{no + i}"
    allf = facts + new
    new += comparison_facts(subject, allf, no + len(new))
    return new, used


LABELS = {"per_share": "DCF value per share", "wacc": "DCF WACC", "terminal_growth": "DCF terminal growth",
          "exit_multiple": "DCF exit multiple", "ev": "DCF enterprise value", "equity": "DCF equity value",
          "tv_share": "DCF terminal value share of EV", "price": "DCF reference share price"}


def workbook_facts(path: str, no: int, dcf_facts=None) -> list[dict]:
    """Every headline DCF figure as a fact read from the workbook's named cells (engines/valuation/facts.py), so a
    slide quotes the model, never a number the writer typed (a deck showed WACC 58.8% against the model's 9.57%).
    The writer and the consistency checks see them as ordinary derived facts with ids."""
    if dcf_facts is None:
        try:
            from engines.valuation.facts import dcf_facts
        except ImportError:                                  # the DCF facts module is not in this build
            return []
    try:
        got = dcf_facts(path)
    except Exception:  # noqa: BLE001
        return []
    out = []
    for key, label in LABELS.items():
        f = got.get(key)
        if f:
            out.append({"id": f"F{no + len(out)}", "research": True, "derived": True, "company": "DCF model",
                        "label": label, "value": f["value"],
                        "text": f"{label} {f['text']} (read from the workbook's named cell {f['cell']}; quote it as written)"})
    return out


# ---- peer sets by industry (a rule, not the writer's memory; added 8 Dec 2026)
INDUSTRIES: dict[str, dict] = {
    "tyres": {"words": r"\b(tyres?|tires?|pirelli|michelin|bridgestone|continental ag)\b",
              "peers": ["Michelin", "Bridgestone", "Continental", "Goodyear", "Sumitomo Rubber", "Yokohama", "Hankook", "Pirelli",
                        "Nokian", "Toyo", "Cooper Tire"]},
    "luxury autos": {"words": r"\b(ferrari|lamborghini|porsche|aston martin|supercar|luxury car)\b",
                     "peers": ["Ferrari", "Porsche", "Aston Martin", "Lamborghini", "McLaren", "Bentley", "Rolls-Royce", "Mercedes",
                               "BMW", "Hermes", "LVMH"]},
    "mass autos": {"words": r"\b(volkswagen|toyota|ford motor|general motors|stellantis|automaker|car maker)\b",
                   "peers": ["Volkswagen", "Toyota", "Stellantis", "General Motors", "Ford", "Honda", "Hyundai", "Renault", "Nissan",
                             "BMW", "Mercedes"]},
    "recreational vehicles": {"words": r"\b(harley|polaris|winnebago|thor industries|motorcycle maker)\b",
                              "peers": ["Harley-Davidson", "Polaris", "Winnebago", "Thor", "BRP", "Yamaha"]},
    "semiconductors": {"words": r"\b(semiconductors?|chipmaker|nvidia|tsmc|asml)\b",
                       "peers": ["Nvidia", "AMD", "Intel", "TSMC", "Broadcom", "Qualcomm", "Micron", "ASML", "Texas Instruments"]},
}
_COMP_PAGE = re.compile(r"(?i)\b(peers?|comps?|comparable|trading multiples?|precedent|benchmark)\b")


def _industry(text: str) -> str | None:
    best, n = None, 0
    for name, d in INDUSTRIES.items():
        k = len(re.findall(d["words"], text, re.I))
        if k > n:
            best, n = name, k
    return best


def peer_findings(slides: list[dict], brief: str) -> dict[int, list[str]]:
    """{slide: [message]} for comparable-company pages whose peers are not the subject's industry. slides: dicts with
    'title' and 'text' (the page's words). Silent when the subject's industry is not in the table."""
    hit = [n for n, d in INDUSTRIES.items() if re.search(d["words"], brief or "", re.I)]
    if not hit:
        return {}
    subject = " / ".join(hit)                       # a deal names two industries: peers of either are fine
    ok = [p for n in hit for p in INDUSTRIES[n]["peers"]]
    out: dict[int, list[str]] = {}
    for i, s in enumerate(slides, 1):
        text = " ".join(str(s.get(k, "")) for k in ("title", "text"))
        if i == 1 or not _COMP_PAGE.search(str(s.get("title", ""))):
            continue
        other = [(n, d) for n, d in INDUSTRIES.items() if n not in hit]
        wrong = sorted({p for n, d in other for p in d["peers"] if re.search(r"\b" + re.escape(p) + r"\b", text)
                        and not any(re.search(r"\b" + re.escape(q) + r"\b", p) for q in ok)})
        right = [p for p in ok if re.search(r"\b" + re.escape(p) + r"\b", text)]
        if wrong and len(right) < 2:
            out[i] = [f"peer set is wrong for a {subject} subject: {', '.join(wrong[:4])} are not {subject} companies; "
                      f"compare with {', '.join(ok[:6])}"]
        elif not right and re.search(r"(?i)\b(peers?|comps?|multiples?)\b", text):
            out[i] = [f"no {subject} peer appears on the comparable-company page: use {', '.join(ok[:6])}"]
    return out


# ---------------------------------------------------------------- general rule: industry of every company, by classification
DAMODARAN = (
    "Advertising;Aerospace/Defense;Air Transport;Apparel;Auto & Truck;Auto Parts;Bank (Money Center);Banks (Regional);Beverage "
    "(Alcoholic);Beverage (Soft);Broadcasting;Brokerage & Investment Banking;Building Materials;Business & Consumer Services;"
    "Cable TV;Chemical (Basic);Chemical (Diversified);Chemical (Specialty);Coal & Related Energy;Computer Services;Computers/"
    "Peripherals;Construction Supplies;Diversified;Drugs (Biotechnology);Drugs (Pharmaceutical);Education;Electrical Equipment;"
    "Electronics (Consumer & Office);Electronics (General);Engineering/Construction;Entertainment;Environmental & Waste "
    "Services;Farming/Agriculture;Financial Svcs. (Non-bank & Insurance);Food Processing;Food Wholesalers;Furn/Home Furnishings;"
    "Green & Renewable Energy;Healthcare Products;Healthcare Support Services;Healthcare Information and Technology;Homebuilding;"
    "Hospitals/Healthcare Facilities;Hotel/Gaming;Household Products;Information Services;Insurance (General);Insurance (Life);"
    "Insurance (Prop/Cas.);Investments & Asset Management;Machinery;Metals & Mining;Office Equipment & Services;Oil/Gas "
    "(Integrated);Oil/Gas (Production and Exploration);Oil/Gas Distribution;Oilfield Svcs/Equip.;Packaging & Container;Paper/"
    "Forest Products;Power;Precious Metals;Publshing & Newspapers;R.E.I.T.;Real Estate (Development);Real Estate (General/"
    "Diversified);Real Estate (Operations & Services);Recreation;Reinsurance;Restaurant/Dining;Retail (Automotive);Retail "
    "(Building Supply);Retail (Distributors);Retail (General);Retail (Grocery and Food);Retail (REITs);Retail (Special Lines);"
    "Rubber& Tires;Semiconductor;Semiconductor Equip;Shipbuilding & Marine;Shoe;Software (Entertainment);Software (Internet);"
    "Software (System & Application);Steel;Telecom (Wireless);Telecom. Equipment;Telecom. Services;Tobacco;Transportation;"
    "Transportation (Railroads);Trucking;Utility (General);Utility (Water);Total Market").split(";")

CLASSIFY = ("You classify companies by industry using Damodaran's industry list (US January dataset). Given a deck's request and "
            "ONE comparable-company page, name the SUBJECT's industry (the company the page benchmarks, or the target of the "
            "deal) and the industry of every company the page uses as a peer. Use exactly names from this list: "
            + "; ".join(DAMODARAN) + '. Reply JSON {"subject":"<company>","subject_industry":"<industry>","peers":'
            '[{"name":"<company>","industry":"<industry>"}],"rationale_on_page":true|false} where rationale_on_page is true only when '
            "the page itself says why a peer from another industry is still comparable.")


def _json(text: str) -> dict:
    import json
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def industry_findings(pages: list[dict], brief: str, chat) -> dict[int, list[str]]:
    """The general peer rule. chat(system, user, max_tokens) -> str. For each comparable-company page, a peer whose
    Damodaran industry differs from the subject's is a finding unless the page says why. {} when it cannot classify."""
    out: dict[int, list[str]] = {}
    for i, s in enumerate(pages, 1):
        if i == 1 or not _COMP_PAGE.search(str(s.get("title", ""))):
            continue
        try:
            got = _json(chat(CLASSIFY, f"REQUEST:\n{brief[:1500]}\n\nPAGE {i}:\n{str(s.get('title'))}\n{str(s.get('text'))[:3000]}", 1500))
        except Exception:  # noqa: BLE001
            continue
        subj = str(got.get("subject_industry") or "").strip()
        peers = [p for p in got.get("peers") or [] if isinstance(p, dict) and p.get("name") and p.get("industry")]
        if not subj or got.get("rationale_on_page") or not peers:
            continue
        wrong = [p for p in peers if str(p["industry"]).strip().lower() != subj.lower()]
        if wrong and len(wrong) * 2 > len(peers) or (wrong and len(peers) <= 2):
            out[i] = [f"peers from a different industry than {got.get('subject') or 'the subject'} ({subj}): "
                      + ", ".join(f"{p['name']} ({p['industry']})" for p in wrong[:5])
                      + f". Use {subj} companies, or say on the page why these are comparable."]
    return out
