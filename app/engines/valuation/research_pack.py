"""The research pack: everything an analyst reads before touching a DCF, gathered once, every fact with its source and date.

A banker does not open Excel first. They read the last filings, the last earnings release and call, what the street
says (ratings, targets, consensus) and what has happened to the company in the last months. This module does that
reading and returns it as one structured, cited pack that the DCF stages consume:

    guidance anchors     -> stage 2: year 1 revenue / margin / free cash flow sit inside management's range or say why not
    consensus            -> stage 8: the projections are checked against the street (revenue, EBITDA, EPS)
    analyst targets      -> stage 8: low / median / high go on the football field
    news, events, risks  -> stage 9: the conclusion names what moved the stock and what could break the case
    filings, releases    -> stage 1: the statements the history is read from, with form, period and link

    pack = build("Autodesk", ticker="ADSK", country="US")
    pack.save("research/")                       # research_pack.json + research_pack.md
    pack.guidance_anchors(); pack.analyst_targets(); pack.consensus(); pack.risks()
    pack.check_projection({"revenue": 7120, "ebitda_margin": 0.37}, year=2027)     # findings against guidance / street

Free sources only by default (keyless): SEC EDGAR for US names, the company's own investor pages and the exchange for
others (filings.locate), Google News for headlines, the keyless search chain for broker notes and call transcripts.
Licensed vendors (market-data connectors) are read first when a `vendor` callable is given and answer; the free
sources fill what they leave. No model is needed: figures are read by patterns and each one is kept only when its quote
is found word for word in the page and the number sits in the quote. A model client, when given, adds a second reader
for guidance (guidance.guidance_from_text) under the same quote rule.

Nothing is invented and nothing is labelled "user provided" here: a fact is either read from a page (url, date, quote)
or it is missing, and a missing section is listed in `gaps` with the reason, so the analyst sees the hole.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import statistics
import threading
import time
import urllib.parse
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import markets as MK

SCHEMA = 1
SECTIONS = ("financials", "market", "filings", "earnings_releases", "transcripts", "guidance", "analyst_ratings", "price_targets", "consensus",
            "news", "events", "risks", "corporate_events", "value_drivers")
# what a pack must hold before the DCF may start (gate), each with the plain reason a reviewer reads
REQUIRED = {"filings": 1, "news": 3, "price_targets": 1, "guidance": 1}
TIER = {"filing": 1, "issuer": 1, "exchange": 1, "vendor": 1, "press": 2, "aggregator": 3, "search": 3}

BROKERS = ("Goldman Sachs", "Morgan Stanley", "JPMorgan", "J.P. Morgan", "Citi", "Citigroup", "Bank of America", "BofA",
           "Barclays", "UBS", "Deutsche Bank", "Wells Fargo", "Jefferies", "RBC", "Piper Sandler", "Needham", "Mizuho",
           "Wedbush", "Evercore", "Bernstein", "Raymond James", "Stifel", "KeyBanc", "Truist", "BMO", "Oppenheimer",
           "Cantor Fitzgerald", "Macquarie", "Nomura", "HSBC", "Credit Suisse", "Baird", "Loop Capital", "Morningstar",
           "Argus", "CFRA", "Susquehanna", "DA Davidson", "Rosenblatt", "Canaccord", "Guggenheim", "Wolfe Research",
           "EFG Hermes", "HC Securities", "Naeem", "Al Ahly Pharos", "Beltone", "CI Capital", "Arqaam", "Prime",
           "Mubasher", "Al Rajhi Capital", "Jadwa", "SNB Capital", "Goldman")
RATING = r"(strong buy|buy|outperform|overweight|accumulate|add|neutral|hold|market perform|equal[- ]weight|sector perform|" \
         r"underperform|underweight|reduce|sell)"
MONEY = r"(?:US\$|\$|USD|EGP|E£|SAR|AED|EUR|€|£|GBP)?\s?"
NUM = r"(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
TARGET_RE = re.compile(r"(?i)(?:price[- ]target|target price|PT|fair value|target)[^.\n]{0,60}?(?:to|of|at|is|:|=|→|->)\s*"
                       + MONEY + NUM + r"(?![\d,]*\s?%)")
TARGET_BROKER_RE = re.compile(r"(?i)(" + "|".join(re.escape(b) for b in BROKERS) + r")")
UNIT_WORD = {"billion": 1000.0, "bn": 1000.0, "b": 1000.0, "million": 1.0, "mn": 1.0, "m": 1.0}
METRIC_WORDS = {
    "revenue": r"(?:total |net |full[- ]year |fiscal[- ]year |fy\d{2,4} )?(?:revenue|sales)",
    "gaap_operating_margin": r"(?<!non-)(?<!non )gaap operating margin",
    "operating_margin": r"(?:non-gaap )?operating margin",
    "ebitda_margin": r"(?:adjusted )?ebitda margin",
    "free_cash_flow": r"free cash flow",
    "eps": r"(?:non-gaap |gaap |diluted )*(?:eps|earnings per share)",
    "capex": r"(?:capital expenditures?|capex)",
    "revenue_growth": r"(?:revenue|sales) growth",
    "ebitda": r"(?:adjusted |underlying )?ebitda(?:al)?(?! margin)(?! growth)",
    "operating_profit_growth": r"(?:organic |adjusted |underlying )?(?:operating profit|operating income|ebit|ebitda(?:al)?) growth",
}
EVENT_WORDS = {
    "m&a": r"acqui(?:re|res|red|sition)|merger|takeover|divest|spin[- ]?off|buyout|stake in",
    "guidance": r"guidance|outlook|forecast|raises? (?:its )?(?:target|view)|cuts? (?:its )?(?:target|view)|warns?",
    "management": r"\b(?:ceo|cfo|chairman|chief executive|chief financial|steps? down|resign|appoint|names? new)\b",
    "capital": r"dividend|buyback|repurchase|share offering|bond (?:issue|offering)|debt offering|convertible|rights issue|capital increase",
    "legal": r"lawsuit|sues?|sued|investigation|probe|fine[sd]?\b|settle(?:s|ment)|antitrust|sec charges|class action|regulator",
    "restructuring": r"layoffs?|job cuts|restructuring|reorgani[sz]|plant clos|write[- ]?down|impairment",
    "analyst": r"upgrade[sd]?|downgrade[sd]?|price target|initiates? coverage|reiterate[sd]?",
    "results": r"quarterly results|earnings|first[- ]quarter|second[- ]quarter|third[- ]quarter|fourth[- ]quarter|q[1-4]\b",
}
RISK_WORDS = r"(?i)\b(?:risk|warn|cuts? (?:its )?(?:forecast|guidance|outlook)|miss(?:es|ed)?|probe|investigation|lawsuit|" \
             r"downgrad\w+|plunge[sd]?|slump|tumble[sd]?|shortfall|recall|breach|fine[sd]?|delay\w*|impairment|layoffs?)"
ITEM_MEANING = {"1.01": "entered a material agreement", "1.02": "ended a material agreement", "2.01": "completed an acquisition or disposal",
                "2.02": "reported results of operations", "2.03": "took on a direct financial obligation",
                "2.05": "announced exit or restructuring costs", "2.06": "booked a material impairment",
                "3.02": "sold unregistered equity", "4.02": "said prior financials should not be relied on",
                "5.02": "changed a director or senior officer", "5.07": "reported a shareholder vote",
                "7.01": "made a Regulation FD disclosure", "8.01": "reported another event"}
MATERIAL_ITEMS = ("1.01", "1.02", "2.01", "2.03", "2.05", "2.06", "3.02", "4.02", "5.02")


# --------------------------------------------------------------------------------------------------------- records
@dataclass
class Fact:
    """One sourced fact. `quote` is the exact words on the page (empty only for structured feeds such as EDGAR)."""
    section: str
    text: str                       # one plain sentence a reviewer can read
    date: str = ""                  # ISO date the fact describes or was published
    url: str = ""
    publisher: str = ""
    kind: str = ""                  # filing form, event type, metric key, rating ...
    value: float | None = None
    low: float | None = None
    high: float | None = None
    unit: str = ""                  # "m" (currency millions), "pct", "per_share", "x", "text"
    currency: str = ""
    period: str = ""                # "FY2027", "Q3 FY26" ...
    broker: str = ""
    quote: str = ""
    tier: int = 3
    via: str = ""                   # which collector found it
    country: str = ""               # an event's country when the page names it beside the sentence (title, next lines)


_ADD_LOCK = threading.RLock()


@dataclass
class Pack:
    company: str
    ticker: str = ""
    country: str = ""
    currency: str = ""
    built: str = ""
    industry: str = ""
    sections: dict = field(default_factory=lambda: {s: [] for s in SECTIONS})
    gaps: list = field(default_factory=list)            # [{"section", "reason"}]: what could not be found and why
    tried: list = field(default_factory=list)           # [(collector, detail, outcome)]
    corp_docs: list = field(default_factory=list)       # annual reports the corporate search found (not saved)
    checklist: dict = field(default_factory=dict)       # the growth-driver checklist (growth_checklist.build)
    pages: dict = field(default_factory=dict)           # url -> {text, date, tier, via}: pages read (not saved)
    website: str = ""                                   # the company's own site, when the investor pages found it
    issuer_hosts: set = field(default_factory=set)      # hosts that are the company's own (not saved)
    short_names: tuple = ()                             # the name its own site goes by ("aramco"), learnt per run
    schema: int = SCHEMA

    @property
    def search_name(self) -> str:
        """The name searches quote: without its legal form (markets.search_name)."""
        return MK.search_name(self.company)

    # ---- building
    def add(self, f: Fact) -> bool:
        with _ADD_LOCK:                                # the collectors run side by side
            rows = self.sections.setdefault(f.section, [])
            key = (f.section, f.kind, f.url, f.text[:80], f.value, f.period)
            if any((r.section, r.kind, r.url, r.text[:80], r.value, r.period) == key for r in rows):
                return False
            rows.append(f)
            return True

    def keep_page(self, url: str, text: str, date: str = "", tier: int = 3, via: str = "", publisher: str = "",
                  period: str = ""):
        """A page read, kept for the growth-driver checklist to read every sentence of (never saved)."""
        if url and text:
            with _ADD_LOCK:
                self.pages.setdefault(url, {"text": text[:300_000], "date": date, "tier": tier, "via": via,
                                            "publisher": publisher or _host(url), "period": period})

    def gap(self, section: str, reason: str):
        if not any(g["section"] == section and g["reason"] == reason for g in self.gaps):
            self.gaps.append({"section": section, "reason": reason})

    def get(self, section: str) -> list:
        return list(self.sections.get(section, []))

    # ---- what the DCF stages read
    def guidance_anchors(self) -> list:
        """Management's own forward figures: {metric, low, high, mid, unit, period, quote, url, date}."""
        out = []
        for f in self.get("guidance"):
            lo, hi = f.low if f.low is not None else f.value, f.high if f.high is not None else f.value
            if lo is None:
                continue
            out.append({"metric": f.kind, "low": lo, "high": hi, "mid": round((lo + hi) / 2, 6), "unit": f.unit,
                        "period": f.period, "quote": f.quote, "url": f.url, "date": f.date, "publisher": f.publisher})
        out.sort(key=lambda a: (a["metric"], a["date"]), reverse=False)
        latest: dict = {}
        for a in out:                                  # newest statement per metric and period wins
            k = (a["metric"], a["period"])
            if k not in latest or a["date"] >= latest[k]["date"]:
                latest[k] = a
        return list(latest.values())

    def analyst_targets(self) -> dict:
        """{n, low, median, high, currency, rows, newest}: the football-field row, from dated, quoted broker targets."""
        rows = [f for f in self.get("price_targets") if f.value and f.date and f.broker and not crowd_page(f.url)]
        if not rows:
            return {"n": 0, "low": None, "median": None, "high": None, "currency": self.currency, "rows": [], "newest": ""}
        xs = [f.value for f in rows]
        cur = next((f.currency for f in rows if f.currency), self.currency)
        return {"n": len(xs), "low": min(xs), "median": statistics.median(xs), "high": max(xs), "currency": cur,
                "newest": max((f.date for f in rows), default=""),
                "rows": [{"broker": f.broker or "unnamed", "target": f.value, "rating": f.kind, "date": f.date,
                          "url": f.url, "quote": f.quote} for f in rows]}

    def ratings(self) -> dict:
        c: dict = {}
        for f in self.get("analyst_ratings"):
            k = _rating_bucket(f.kind)
            c[k] = c.get(k, 0) + 1
        return c

    def consensus(self) -> list:
        return [{"metric": f.kind, "period": f.period, "value": f.value, "unit": f.unit, "date": f.date, "url": f.url,
                 "publisher": f.publisher, "quote": f.quote} for f in self.get("consensus")]

    def base_revenue(self) -> tuple[float, str] | None:
        """(latest fiscal-year revenue in currency millions, its period) from the filings' XBRL facts, when read."""
        rows = [f for f in self.get("financials") if f.kind == "revenue" and f.value]
        if not rows:
            return None
        f = max(rows, key=lambda f: f.period)
        return f.value, f.period

    def market_view(self, base_revenue: float | None = None) -> dict:
        """The three views of forward growth the DCF's M34 gate wants, each with its source:
        top-down (third-party market CAGR), consensus (street revenue against last year's), guidance (management's range
        against last year's). Weights 40/35/25 renormalised over the views found. Nothing is filled when fewer than two
        views exist: the answer is then None and the reasons are listed."""
        br = base_revenue or (self.base_revenue() or (None,))[0]
        views, why = [], []
        cag = [f for f in self.get("market") if f.kind == "cagr"]
        if cag:
            v = statistics.median([f.value for f in cag])
            views.append({"name": "top-down market growth", "value": v, "w": 0.40, "n": len(cag),
                          "src": "; ".join(f"{f.publisher} {f.value:.1%} ({f.date or 'undated'})" for f in cag[:3])})
        else:
            why.append("no third-party market CAGR read from a free page")
        cons = [c for c in self.consensus() if c["metric"] == "revenue" and c["value"]]
        cg = [c for c in self.consensus() if c["metric"] == "revenue_growth" and c["value"] is not None]
        if cons and br:
            c = max(cons, key=lambda c: c["date"])
            views.append({"name": "consensus revenue growth", "value": c["value"] / br - 1, "w": 0.35, "n": 1,
                          "src": f"{c['publisher']} revenue {c['value']:g} against {br:g} last year ({c['date']})"})
        elif cg:
            views.append({"name": "consensus revenue growth", "value": cg[0]["value"], "w": 0.35, "n": 1,
                          "src": f"{cg[0]['publisher']} ({cg[0]['date']})"})
        else:
            why.append("no consensus revenue found" + ("" if br else " and no last-year revenue to turn it into growth"))
        g = [a for a in self.guidance_anchors() if a["metric"] in ("revenue", "revenue_growth")]
        if g:
            a = sorted(g, key=lambda a: a["date"])[-1]
            if a["metric"] == "revenue_growth":
                val = a["mid"]
            elif br:
                val = a["mid"] / br - 1
            else:
                val = None
            if val is not None:
                views.append({"name": "management guidance", "value": val, "w": 0.25, "n": 1,
                              "src": f"{a['publisher']} {a['metric']} {a['low']:g}-{a['high']:g} ({a['date']})"})
        if not g or (g and not any(v["name"] == "management guidance" for v in views)):
            why.append("no usable management revenue guidance")
        if len(views) < 2:
            return {"answers": None, "views": views, "why": why or ["fewer than two growth views found"]}
        tot = sum(v["w"] for v in views)
        for v in views:
            v["w"] = v["w"] / tot
        cagr = sum(v["value"] * v["w"] for v in views)
        lo, hi = min(v["value"] for v in views), max(v["value"] for v in views)
        tri = "; ".join(f"{v['name']} {v['value']:.1%}" for v in views) + (
            f". Spread {hi - lo:.1%} points" + ("; the views agree within 2 points." if hi - lo <= 0.02 else
                                                 "; the widest gap is between " + max(views, key=lambda v: v["value"])["name"] +
                                                 " and " + min(views, key=lambda v: v["value"])["name"] + ", explain it on the Summary."))
        tri += " Bottom-up from the company's own drivers is built on the Revenue tab and compared there."
        src = "Blend " + ", ".join(f"{v['name']} {v['value']:.1%} ({v['w']:.0%}: {v['src']})" for v in views) + f"; as of {self.built}"
        return {"answers": {"market_cagr": round(cagr, 5), "market_cagr_source": src,
                            "revenue_method": method_for(self.industry, self.company) + (f" ({self.industry})" if self.industry else ""),
                            "market_triangulation": tri},
                "views": views, "why": why}

    def risks(self) -> list:
        return [{"text": f.text, "date": f.date, "url": f.url, "publisher": f.publisher, "kind": f.kind}
                for f in self.get("risks")]

    def check_projection(self, proj: dict, year: int | None = None, tolerance: float = 0.05) -> list:
        """Compare year-1 projections with guidance and consensus. proj keys: revenue, ebitda, ebitda_margin,
        operating_margin, free_cash_flow, eps, capex (same units as the pack). Returns findings
        {metric, status: inside | outside | no_anchor, projected, anchor, message, url}."""
        out = []
        anchors = self.guidance_anchors()
        street = self.consensus()
        for metric, val in proj.items():
            if val is None:
                continue
            hit = [a for a in anchors if a["metric"] == metric and _period_ok(a["period"], year)]
            if hit:
                a = hit[0]
                lo, hi = a["low"] * (1 - tolerance), a["high"] * (1 + tolerance)
                ok = lo <= val <= hi
                out.append({"metric": metric, "status": "inside" if ok else "outside", "projected": val,
                            "anchor": f"{a['low']:g}-{a['high']:g}", "url": a["url"],
                            "message": (f"{metric} {val:g} is {'inside' if ok else 'OUTSIDE'} management's range "
                                        f"{a['low']:g}-{a['high']:g} ({a['period'] or 'period n/a'}, {a['date']}); "
                                        + ("" if ok else "explain the gap on the Summary or move the forecast."))})
            cs = [c for c in street if c["metric"] == metric and c["value"] and _period_ok(c["period"], year)]
            if cs:
                c = cs[0]
                gap = val / c["value"] - 1
                bad = abs(gap) > max(tolerance * 2, 0.10)
                out.append({"metric": metric, "status": "outside" if bad else "inside", "projected": val,
                            "anchor": f"consensus {c['value']:g}", "url": c["url"],
                            "message": f"{metric} {val:g} is {gap:+.1%} against consensus {c['value']:g} ({c['date']})"
                                       + ("; more than 10% away needs a reason on the Summary." if bad else ".")})
            if not hit and not cs:
                out.append({"metric": metric, "status": "no_anchor", "projected": val, "anchor": "", "url": "",
                            "message": f"no guidance or consensus found for {metric}; say so beside the forecast."})
        return out

    def football_rows(self) -> list:
        """Rows for the football field: analyst target range (low, median, high) with the dates."""
        t = self.analyst_targets()
        if not t["n"]:
            return []
        return [{"label": f"Analyst targets (n={t['n']}, newest {t['newest']})", "low": t["low"], "mid": t["median"],
                 "high": t["high"], "currency": t["currency"],
                 "sources": [r["url"] for r in t["rows"] if r["url"]][:6]}]

    # ---- quality
    def freshness(self, today: dt.date | None = None) -> dict:
        return freshness(self, today or (dt.date.fromisoformat(self.built) if self.built else None))

    def coverage(self) -> dict:
        fr = self.freshness()
        have = {s: len(self.sections.get(s, [])) for s in SECTIONS}
        missing = {s: n for s, n in REQUIRED.items() if have.get(s, 0) < n}
        undated = sum(1 for s in SECTIONS for f in self.sections.get(s, []) if not f.date)
        unsourced = sum(1 for s in SECTIONS for f in self.sections.get(s, []) if not f.url and f.tier > 1)
        return {"counts": have, "missing_required": missing, "undated": undated, "unsourced": unsourced,
                "stale": bool(fr["stale"] or fr["annual_behind"]), "latest_actuals": fr["labels"],
                "passes": not missing and not unsourced and not (fr["stale"] or fr["annual_behind"])}

    def gate_message(self) -> str:
        c = self.coverage()
        if c["passes"]:
            return "Research pack passes: filings, news, targets and guidance are present and sourced."
        bits = [f"{s}: {c['counts'].get(s, 0)} of {n} needed" for s, n in c["missing_required"].items()]
        if c["stale"]:
            bits.append(self.freshness()["message"])
        why = [f"{g['section']}: {g['reason']}" for g in self.gaps][:4]
        return "Research pack is thin (" + "; ".join(bits) + ")." + (" Why: " + " | ".join(why) if why else "")

    # ---- output
    def to_dict(self) -> dict:
        d = {"schema": self.schema, "industry": self.industry, "company": self.company, "ticker": self.ticker, "country": self.country,
             "currency": self.currency, "built": self.built, "gaps": self.gaps,
             "tried": [list(t) for t in self.tried],
             "sections": {s: [asdict(f) for f in rows] for s, rows in self.sections.items()},
             "coverage": self.coverage(), "freshness": self.freshness(), "guidance_anchors": self.guidance_anchors(),
             "analyst_targets": self.analyst_targets(), "ratings": self.ratings(), "consensus": self.consensus(),
             "checklist": self.checklist}
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Pack":
        p = cls(d.get("company", ""), d.get("ticker", ""), d.get("country", ""), d.get("currency", ""), d.get("built", ""),
                d.get("industry", ""))
        for s, rows in (d.get("sections") or {}).items():
            p.sections[s] = [Fact(**{k: v for k, v in r.items() if k in Fact.__dataclass_fields__}) for r in rows]
        p.gaps = list(d.get("gaps") or [])
        p.tried = [tuple(t) for t in d.get("tried") or []]
        p.checklist = dict(d.get("checklist") or {})
        return p

    def to_markdown(self, limit: int = 12) -> str:
        t = self.analyst_targets()
        L = [f"# Research pack: {self.company}{' (' + self.ticker + ')' if self.ticker else ''}",
             f"Built {self.built}. {self.gate_message()}", ""]
        a = self.guidance_anchors()
        L += ["## Guidance (management)"] + ([f"- {x['metric']} {x['period']}: {x['low']:g} to {x['high']:g} {x['unit']} "
                                             f"({x['date'] or 'undated'}, {x['url']}) \"{x['quote'][:160]}\"" for x in a[:limit]]
                                            or ["- none found"])
        L += ["", "## Analyst coverage"]
        if t["n"]:
            L.append(f"- Targets: low {t['low']:g}, median {t['median']:g}, high {t['high']:g} {t['currency']} from {t['n']} "
                     f"brokers, newest {t['newest']}")
            L += [f"  - {r['broker']}: {r['target']:g} ({r['rating'] or 'rating n/a'}, {r['date'] or 'undated'}) {r['url']}"
                  for r in t["rows"][:limit]]
        else:
            L.append("- no broker targets found")
        if self.ratings():
            L.append("- Ratings seen: " + ", ".join(f"{k} {v}" for k, v in self.ratings().items()))
        for c in self.consensus()[:limit]:
            L.append(f"- Consensus {c['metric']} {c['period']}: {c['value']:g} {c['unit']} ({c['date']}, {c['url']})")
        for title, sec in (("Earnings releases", "earnings_releases"), ("Earnings call transcripts", "transcripts"),
                           ("Filings", "filings"), ("Material events", "events"),
                           ("Corporate structure and events (last 24 months)", "corporate_events"),
                           ("Value drivers quoted", "value_drivers"), ("Risks in the news", "risks"),
                           ("Recent news", "news")):
            rows = sorted(self.get(sec), key=lambda f: f.date, reverse=True)
            L += ["", f"## {title}"] + ([f"- {f.date or 'undated'} {f.text} ({f.publisher}) {f.url}" for f in rows[:limit]]
                                        or ["- none found"])
        from . import growth_checklist as GC
        L += GC.markdown(self.checklist)
        if self.gaps:
            L += ["", "## Gaps (not found)"] + [f"- {g['section']}: {g['reason']}" for g in self.gaps]
        return "\n".join(L) + "\n"

    def save(self, directory: str) -> dict:
        d = Path(directory)
        d.mkdir(parents=True, exist_ok=True)
        j, m = d / "research_pack.json", d / "research_pack.md"
        j.write_text(json.dumps(self.to_dict(), indent=1, ensure_ascii=False), encoding="utf-8")
        m.write_text(self.to_markdown(), encoding="utf-8")
        return {"json": str(j), "markdown": str(m)}

    @classmethod
    def load(cls, path: str) -> "Pack":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def brief(self, limit: int = 6) -> str:
        """A short block for the builder's prompt: the anchors it must use and the checks it will be held to."""
        t = self.analyst_targets()
        L = [f"RESEARCH PACK for {self.company} ({self.built}); read it before stage 1. {self.gate_message()}",
             "- " + self.freshness()["message"]]
        for a in self.guidance_anchors()[:limit]:
            L.append(f"- Guidance {a['metric']} {a['period']}: {a['low']:g}-{a['high']:g} {a['unit']} ({a['date']}, {a['url']})")
        if t["n"]:
            L.append(f"- Street targets: low {t['low']:g} / median {t['median']:g} / high {t['high']:g} {t['currency']}, n={t['n']}; "
                     f"put on the football field with the broker names")
        for c in self.consensus()[:limit]:
            L.append(f"- Consensus {c['metric']} {c['period']}: {c['value']:g} ({c['date']})")
        mv = self.market_view()
        if mv["answers"]:
            L.append(f"- Market view (answers for M34): growth {mv['answers']['market_cagr']:.1%}; {mv['answers']['revenue_method']}")
        else:
            L.append("- Market view NOT BUILT: " + "; ".join(mv["why"]))
        for r in self.risks()[:3]:
            L.append(f"- Risk in the news: {r['text'][:140]} ({r['date']})")
        for g in self.gaps[:4]:
            L.append(f"- NOT FOUND {g['section']}: {g['reason']}; say so on the Summary, never fill it by guess")
        return "\n".join(L)


def _rating_bucket(r: str) -> str:
    r = (r or "").lower()
    if any(w in r for w in ("buy", "outperform", "overweight", "accumulate", "add")):
        return "buy"
    if any(w in r for w in ("sell", "underperform", "underweight", "reduce")):
        return "sell"
    return "hold"


def _period_ok(period: str, year: int | None) -> bool:
    if not year or not period:
        return True
    m = re.findall(r"(20\d\d|\d\d)\b", period)
    ys = {int(x) + 2000 if int(x) < 100 else int(x) for x in m}
    return not ys or year in ys


# ------------------------------------------------------------------------------------------------- text readers
def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").replace(" ", " ")).strip()


def _sentences(text: str):
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\"“(])|\n{2,}|\s*[•▪●]\s*", text or ""):     # bullets end a point too
        s = _norm(s)
        if 25 <= len(s) <= 600:
            yield s


def _amount(num: str, word: str = "") -> float:
    v = float(num.replace(",", ""))
    return v * UNIT_WORD.get((word or "").lower().strip(". "), 1.0) if word else v


def _quoted(quote: str, text: str) -> bool:
    return _norm(quote) in _norm(text)


def read_targets(text: str, url: str = "", publisher: str = "", date: str = "", currency: str = "") -> list:
    """Price targets and ratings stated in a page, each with the sentence it came from. A target is kept only when the
    sentence names a broker, or the page is itself a broker note (then 'unnamed')."""
    out = []
    for s in _sentences(text):
        for m in TARGET_RE.finditer(s):
            try:
                v = float(m.group(1).replace(",", ""))
            except ValueError:
                continue
            if v <= 0 or (1900 <= v <= 2100 and "." not in m.group(1)):
                continue
            b = TARGET_BROKER_RE.search(s)
            r = re.search(r"(?i)\b" + RATING + r"\b", s)
            cur = currency or _currency_of(s)
            out.append(Fact("price_targets", f"{b.group(1) if b else 'A broker'} price target {v:g}"
                            + (f" {cur}" if cur else "") + (f", rating {r.group(1).lower()}" if r else ""),
                            date=date, url=url, publisher=publisher, kind=(r.group(1).lower() if r else ""), value=v,
                            unit="per_share", currency=cur, broker=b.group(1) if b else "", quote=s[:400], tier=2,
                            via="targets"))
    return out


_ROW_DATE = re.compile(r"(?<!\d)(\d{1,2})/(\d{1,2})/(\d{2,4})(?!\d)")


def read_table_targets(text: str, url: str = "", publisher: str = "", currency: str = "") -> list:
    """Broker tables (TipRanks, MarketBeat style): '| analyst | Firm | buy | $355→$325 | +36% | Reiterated | 11/27/26 |'.
    The target is the last figure of an arrow (the new one); the row's own date is used."""
    out = []
    for ln in (text or "").splitlines():
        if ln.count("|") < 4:
            continue
        b = TARGET_BROKER_RE.search(ln)
        t = re.search(r"\$\s?" + NUM + r"(?:\s?(?:\u2192|->|to)\s?\$?\s?" + NUM + r")?", ln)
        if not (b and t):
            continue
        r = re.search(r"(?i)\b" + RATING + r"\b", ln)
        d = _ROW_DATE.search(ln)
        when = ""
        if d:
            mm, dd, yy = int(d.group(1)), int(d.group(2)), int(d.group(3))
            yy += 2000 if yy < 100 else 0
            try:
                when = dt.date(yy, mm, dd).isoformat()
            except ValueError:
                when = ""
        v = float((t.group(2) or t.group(1)).replace(",", ""))
        cur = currency or "USD"
        out.append(Fact("price_targets", f"{b.group(1)} price target {v:g} {cur}" + (f", rating {r.group(1).lower()}" if r else ""),
                        date=when, url=url, publisher=publisher, kind=(r.group(1).lower() if r else ""), value=v,
                        unit="per_share", currency=cur, broker=b.group(1), quote=_norm(ln)[:300], tier=2, via="targets_table"))
    return out


def _currency_of(s: str) -> str:
    for sym, code in (("US$", "USD"), ("$", "USD"), ("USD", "USD"), ("EGP", "EGP"), ("E£", "EGP"), ("SAR", "SAR"),
                      ("AED", "AED"), ("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"), ("GBP", "GBP")):
        if sym in s:
            return code
    return ""


def read_ratings(text: str, url: str = "", publisher: str = "", date: str = "") -> list:
    out = []
    for s in _sentences(text):
        if not re.search(r"(?i)upgrad|downgrad|initiat|reiterat|rating|rated|maintains|coverage", s):
            continue
        b = TARGET_BROKER_RE.search(s)
        r = re.search(r"(?i)\b" + RATING + r"\b", s)
        if b and r:
            out.append(Fact("analyst_ratings", f"{b.group(1)} rates {r.group(1).lower()}", date=date, url=url,
                            publisher=publisher, kind=r.group(1).lower(), broker=b.group(1), quote=s[:400], tier=2,
                            via="ratings"))
    return out


_RANGE = (r"(?:between|of|in the range of|in a range of|to be|at|from|~|approximately|about)?\s*" + MONEY + NUM +
          r"\s*(billion|million|bn|mn|b|m|%|percent)?\s*(?:to|and|-|–|—)\s*" + MONEY + NUM +
          r"\s*(billion|million|bn|mn|b|m|%|percent)?")
_POINT = r"(?:of|at|to be|around|approximately|about|~|:)\s*" + MONEY + NUM + r"\s*(billion|million|bn|mn|b|m|%|percent)?"
_OTHER = re.compile(r"(?i)\b(growth|billings|bookings|cash flow|margin|capex|capital expenditures?|earnings per share|eps|ebitda|"
                    r"backlog|arr|rpo|retention)\b")
_FWD = re.compile(r"(?i)\b(expects?|expected|guid\w+|outlook|forecasts?|targets?|anticipates?|projects?|plans?|planned|budgeted|"
                  r"on track|full[- ]year|fiscal[- ]year|fy\s?\d{2,4}|next year|for 20\d\d)\b")


_PLANNED = re.compile(r"(?i)" + MONEY + NUM + r"\s*(billion|million|bn|mn|b|m)\b\s+(?:is\s+|are\s+|of\s+\w+\s+)?"
                      r"(?:planned|budgeted|earmarked|allocated|guided)\s+(?:for\s+)?(FY\s?'?\d{2,4}|20\d\d)")


def _crosses(key: str, gap: str) -> bool:
    """True when the words between the metric and its number name a different metric (billings, cash flow, growth ...)."""
    own = key.replace("_", " ")
    for m in _OTHER.finditer(gap):
        w = m.group(1).lower()
        if w not in own and not (w == "margin" and "margin" in own) and not (w in ("cash flow",) and "cash" in own):
            return True
    return False


_SCOPE_STOP = {"we", "our", "the", "for", "fiscal", "year", "full", "total", "net", "company", "q1", "q2", "q3", "q4", "fy", "gaap",
               "non", "now", "also", "and", "to", "in", "of", "on", "this", "next", "current", "expect", "expects", "outlook", "guidance",
               "management", "overall", "consolidated", "group", "global", "annual", "adjusted", "underlying", "reported", "first", "second",
               "third", "fourth", "quarter", "half", "operating", "gross", "free", "cash", "flow", "if", "with", "as", "a", "an", "is"}


def _scope(sentence: str, pos: int) -> str:
    """A segment or division named just before the metric ('Production & Precision Ag net sales'): such a figure is not the
    company's total and is kept with that scope in its kind, so it never anchors the group forecast."""
    pre = sentence[max(0, pos - 45):pos + 1]
    words = re.findall(r"[A-Z][A-Za-z&]+", pre)
    words = [w for w in words if w.lower() not in _SCOPE_STOP and not re.fullmatch(r"(?:FY|Q\d)\w*", w)]
    return " ".join(words[-3:]) if words and pos > 12 else ""


def read_guidance(text: str, url: str = "", publisher: str = "", date: str = "", currency: str = "") -> list:
    """Management's own forward figures: forward-looking sentences that carry a metric and a range or a point, each
    kept with the exact sentence. Pure patterns, no model."""
    out = []
    for s in _sentences(text):
        if not _FWD.search(s):
            continue
        per = _period_of(s)
        for key, words in METRIC_WORDS.items():
            m = re.search(r"(?i)(?:" + words + r")([^.%]{0,60}?)(?:" + _RANGE + r")", s)
            lo = hi = None
            unit = ""
            if m and not _crosses(key, m.group(1)):
                a, w1, b, w2 = m.group(2), m.group(3), m.group(4), m.group(5)
                w = w2 or w1
                lo, hi = _amount(a, w if w not in ("%", "percent") else ""), _amount(b, w if w not in ("%", "percent") else "")
                unit = "pct" if (w in ("%", "percent") or key.endswith(("margin", "growth"))) else ("per_share" if key == "eps" else "m")
            else:
                p = re.search(r"(?i)(?:" + words + r")([^.%]{0,50}?)" + _POINT, s)
                if p and not _crosses(key, p.group(1)):
                    w = p.group(3)
                    lo = hi = _amount(p.group(2), w if w not in ("%", "percent") else "")
                    unit = "pct" if (w in ("%", "percent") or key.endswith(("margin", "growth"))) else ("per_share" if key == "eps" else "m")
            if lo is None:
                continue
            if lo > hi:
                lo, hi = hi, lo
            if unit == "pct" and (hi > 100 or lo < -100):
                continue
            if unit == "pct":
                lo, hi = lo / 100, hi / 100
            if key == "ebitda" and unit == "pct":
                continue                          # a growth rate or margin, read under its own key
            k2 = "revenue_growth" if (key == "revenue" and unit == "pct") else key      # "net sales to increase 5%-15%"
            scope = _scope(s, (m or p).start() if (m or p) else 0)
            out.append(Fact("guidance", f"Management guides {k2.replace('_', ' ')} {per or ''}".strip() + (f" ({scope} only)" if scope else ""),
                            date=date, url=url,
                            publisher=publisher, kind=(k2 if not scope else k2 + ":" + scope.lower().replace(" ", "_")[:30]), low=lo, high=hi, unit=unit,
                            currency="" if unit == "pct" else currency, period=per, quote=s[:400], tier=1, via="guidance"))
    for s in _sentences(text):                   # "EGP 1.2B planned for FY 2026" (the amount before the verb)
        for m in _PLANNED.finditer(s):
            head = s[:m.start()]
            key = next((k for k in ("capex", "free_cash_flow") if re.search(r"(?i)" + METRIC_WORDS[k], head[-160:])), None)
            if key is None or any(f.kind == key and f.quote == s[:400] for f in out):
                continue
            v = _amount(m.group(1), m.group(2))
            per = _period_of(m.group(3)) or _period_of(s)
            out.append(Fact("guidance", f"Management guides {key.replace('_', ' ')} {per}".strip(), date=date, url=url,
                            publisher=publisher, kind=key, low=v, high=v, unit="m", currency=currency, period=per,
                            quote=s[:400], tier=1, via="guidance"))
    pers = [f.period for f in out if f.period]
    if pers:                                     # the page's own fiscal year, for sentences that do not repeat it
        modal = max(set(pers), key=pers.count)
        for f in out:
            if not f.period:
                f.period = modal
    return out


def _period_of(s: str) -> str:
    m = re.search(r"(?i)\b(fy\s?'?(\d{2,4})|fiscal(?: year)?\s?(20\d\d)|full[- ]year\s?(20\d\d)|(?:q[1-4])\s?(?:fy)?\s?'?(\d{2,4})|"
                  r"for (20\d\d)|in (20\d\d))\b", s)
    if not m:
        return ""
    y = next((g for g in m.groups()[1:] if g), "")
    q = re.search(r"(?i)\bq([1-4])\b", s)
    y = ("20" + y) if y and len(y) == 2 else y
    return (f"Q{q.group(1)} " if q else "FY") + y if y else ""


def read_consensus(text: str, url: str = "", publisher: str = "", date: str = "", currency: str = "") -> list:
    out = []
    for s in _sentences(text):
        if not re.search(r"(?i)consensus|analysts? (?:expect|forecast|polled|estimate)|street (?:expects|estimates)|"
                         r"LSEG|refinitiv|factset|visible alpha", s):
            continue
        per = _period_of(s)
        for key, words in METRIC_WORDS.items():
            p = re.search(r"(?i)(?:" + words + r")([^.%]{0,50}?)" + _POINT, s)
            if not p or _crosses(key, p.group(1)):
                continue
            w = p.group(3)
            v = _amount(p.group(2), w if w not in ("%", "percent") else "")
            unit = "pct" if (w in ("%", "percent") or key.endswith(("margin", "growth"))) else ("per_share" if key == "eps" else "m")
            if unit == "pct":
                v /= 100
            out.append(Fact("consensus", f"Street expects {key.replace('_', ' ')} {per}".strip(), date=date, url=url,
                            publisher=publisher, kind=key, value=v, unit=unit, currency="" if unit == "pct" else currency,
                            period=per, quote=s[:400], tier=2, via="consensus"))
    return out


def read_kpis(text: str, url: str = "", publisher: str = "", date: str = "") -> list:
    """Operating KPIs management quotes on the call (net revenue retention, ARR, backlog, subscribers, same-store sales...)."""
    out = []
    pat = re.compile(r"(?i)(net revenue retention|net retention|nrr|annual recurring revenue|arr|remaining performance obligation|"
                     r"rpo|backlog|billings|subscribers?|same[- ]store sales|churn|gross margin|book[- ]to[- ]bill|order intake)"
                     r"[^.%]{0,60}?(?:of|at|was|were|to|grew|increased|rose|up|down)?\s*(?:about|approximately|around)?\s*"
                     + MONEY + NUM + r"\s*(%|percent|billion|million|bn|mn)?")
    for s in _sentences(text):
        m = pat.search(s)
        if m:
            w = m.group(3) or ""
            v = _amount(m.group(2), "" if w in ("%", "percent", "") else w)
            out.append(Fact("transcripts", f"KPI {m.group(1).lower()}: {m.group(2)}{w}", date=date, url=url,
                            publisher=publisher, kind="kpi:" + m.group(1).lower(), value=v / (100 if w in ("%", "percent") else 1),
                            unit="pct" if w in ("%", "percent") else "m", period=_period_of(s), quote=s[:400], tier=2,
                            via="kpis"))
    return out


_CAGR = re.compile(r"(?i)(?:cagr|compound annual growth(?: rate)?|grow(?:s|ing|th)?(?: at)?(?: an?)?(?: annual| yearly)?(?: rate)?(?: of)?|expand(?:s|ed)?)"
                   r"[^.%]{0,60}?(\d{1,2}(?:\.\d+)?)\s?(?:%|percent)")
_SIZE = re.compile(r"(?i)(?:market|industry|sector)[^.]{0,80}?(?:valued at|worth|size of|reached|estimated at|was|is)\s*(?:about|approximately|around)?\s*"
                   + MONEY + NUM + r"\s*(billion|million|trillion|bn|mn)")
_YEARS = re.compile(r"(20\d\d)\s?(?:-|to|\u2013|through)\s?(20\d\d)")


def read_market(text: str, url: str = "", publisher: str = "", date: str = "", industry: str = "") -> list:
    """Market growth (CAGR) and size statements from industry pages: the sentence must name a market, industry or
    sector word and carry a growth percentage; the sentence is kept as the quote."""
    out = []
    for s in _sentences(text):
        if not re.search(r"(?i)\b(market|industry|sector|demand|spending)\b", s):
            continue
        m = _CAGR.search(s)
        if m and re.search(r"(?i)cagr|compound|annual|per year|forecast|expected|projected|through|by 20\d\d|20\d\d", s):
            v = float(m.group(1)) / 100
            if 0 < v < 0.5:
                y = _YEARS.search(s)
                seg = re.search(r"(?i)\b(segment|channel|end[- ]use|by (?:type|product|application|region|distribution|material|technology)|"
                                r"held|share|captured|expanded|fastest|online|residential|commercial|asia|europe|north america)\b", s)
                out.append(Fact("market", f"{industry or 'Market'} growth {v:.1%} a year" + (f" ({y.group(0)})" if y else "")
                                + (" [sub-segment]" if seg else ""),
                                date=date, url=url, publisher=publisher, kind="cagr_segment" if seg else "cagr", value=v, unit="pct",
                                period=y.group(0) if y else "", quote=s[:400], tier=2, via="market"))
        z = _SIZE.search(s)
        if z:
            w = z.group(2).lower()
            mult = {"trillion": 1e6, "billion": 1e3, "bn": 1e3, "million": 1.0, "mn": 1.0}[w]
            out.append(Fact("market", f"{industry or 'Market'} size {z.group(1)} {w}", date=date, url=url, publisher=publisher,
                            kind="size", value=float(z.group(1).replace(",", "")) * mult, unit="m",
                            currency=_currency_of(s), quote=s[:400], tier=2, via="market"))
    return out


METHODS = (
    (r"(?i)software|saas|cloud|subscription|internet|information technology|computer", "SaaS: customers x ARPU x net revenue retention"),
    (r"(?i)telecom|wireless|mobile|broadband|cable", "Telecom: population x penetration x ARPU"),
    (r"(?i)bank|insurance|credit|finance|lending|mortgage", "Financials: loans x yield (valued on excess return)"),
    (r"(?i)retail|restaurant|stores|grocery|apparel|e-?commerce", "Retail: stores (or orders) x sales per store (or order value)"),
    (r"(?i)electric|utilit|power|water|gas|pipeline|plant|cement|steel|mining|oil", "Plants: capacity x utilisation x price"),
    (r"(?i)pharma|biotech|drug|medical|health|hospital", "Healthcare: patients or units x price, plus pipeline risk-adjusted"),
    (r"(?i)machinery|equipment|industrial|manufactur|textile|carpet|rug|furnish|chemical|auto|aerospace|semiconductor|consumer|food|beverage|tobacco", "Industrial or consumer: volume x price, with end-market growth"),
)


def method_for(industry: str, name: str = "") -> str:
    for rx, m in METHODS:
        if re.search(rx, industry or "") or (not industry and re.search(rx, name or "")):
            return m
    return "Volume x price by the segments the company reports, with end-market growth as the cross-check"


def classify_headline(title: str) -> list:
    return [k for k, rx in EVENT_WORDS.items() if re.search(r"(?i)(?:" + rx + r")", title or "")]


def _iso_date(s: str) -> str:
    s = (s or "").strip()
    if not s:
        return ""
    m = re.search(r"(20\d\d)-(\d\d)-(\d\d)", s)
    if m:
        return m.group(0)
    for fmt in ("%a, %d %b %Y", "%d %b %Y", "%b %d, %Y", "%B %d, %Y", "%d/%m/%Y"):
        for cut in (len(s), 16, 12):
            try:
                return dt.datetime.strptime(s[:cut].strip(), fmt).date().isoformat()
            except ValueError:
                continue
    m = re.search(r"(\d{1,2}) (\w{3}) (20\d\d)", s)
    if m:
        try:
            return dt.datetime.strptime(" ".join(m.groups()), "%d %b %Y").date().isoformat()
        except ValueError:
            return ""
    return ""


MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _eom(y: int, m: int) -> dt.date:
    return (dt.date(y + (m == 12), m % 12 + 1, 1) - dt.timedelta(days=1))


def period_end(text: str) -> str:
    """The period a statement covers, as an ISO end date, read from a title or file name: '31-12-2025', '30 Sep 2026',
    '9M 2026', 'Q3 2026', '3Q-2026', 'H1 2026', 'FY2025', 'Annual Report 2025'. Quarters are calendar quarters; '' if none."""
    t = urllib.parse.unquote(text or "")
    # a publication date is not the period ("2Q 2026 Earnings Release Published 11 Aug 2026" covers June, not August)
    t = re.sub(r"(?i)(?:published|posted|uploaded|issued|released|dated)\b[:\s]*(?:on\s+)?(?:\d{1,2}[\s/.-]*[a-z]{3,9}"
               r"[\s,/.-]*20\d\d|[a-z]{3,9}\s+\d{1,2},?\s+20\d\d|\d{1,2}[/.-]\d{1,2}[/.-]20\d\d)", " ", t)
    best = ""
    for m in re.finditer(r"(?<!\d)(\d{1,2})[-_/. ](\d{1,2})[-_/. ](20[12]\d)(?!\d)", t):
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if mo > 12 and d <= 12:
            d, mo = mo, d
        if 1 <= mo <= 12 and d in (28, 29, 30, 31):
            best = max(best, _eom(y, mo).isoformat())
    for m in re.finditer(r"(?i)(?<!\d)(\d{1,2})[-_ ]*(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*[-_,. ]*(20[12]\d)", t):
        best = max(best, _eom(int(m.group(3)), MONTHS[m.group(2).lower()]).isoformat())
    for m in re.finditer(r"(?i)(?:(?<![0-9])([1-4])[-_ ]?Q[-_ ]?(20[12]\d)|(?<![A-Za-z0-9])Q([1-4])[-_ ]?(?:FY)?[-_ ]?(20[12]\d)|(?<![A-Za-z0-9])([369]|12)M[-_ ]?(?:FY)?(20[12]\d)|(?<![A-Za-z0-9])H([12])[-_ ]?(20[12]\d))", t):
        g = m.groups()
        if g[0]:
            q, y = int(g[0]), int(g[1])
        elif g[2]:
            q, y = int(g[2]), int(g[3])
        elif g[4]:
            q, y = int(g[4]) // 3, int(g[5])
        else:
            q, y = int(g[6]) * 2, int(g[7])
        best = max(best, _eom(y, q * 3).isoformat())
    if not best:
        m = re.search(r"(?i)(?:\bFY[-_ ]?|annual[-_ ]report[-_ ]*|year[-_ ]ended[^0-9]{0,20})(20[12]\d)|(20[12]\d)[-_ ]annual", t)
        if m:
            best = dt.date(int(m.group(1) or m.group(2)), 12, 31).isoformat()
    return best


def _host(u: str) -> str:
    return urllib.parse.urlparse(u).netloc.lower().removeprefix("www.")


_CROWD = re.compile(r"(?i)simplywall\.st/(?:community|narratives?)|/community/|/narratives?/|stocktwits\.com|reddit\.com|"
                    r"tradingview\.com/(?:ideas|chart)|investing\.com/.*(?:comments|/analysis/)|seekingalpha\.com/(?:article|instablog)|"
                    r"twitter\.com|x\.com/|facebook\.com|youtube\.com|quora\.com|medium\.com|substack\.com|/forum|/blog/")


def crowd_page(url: str) -> bool:
    """A page written by users or a community (Simply Wall St narratives, forums, social posts): a 'target' there is a
    reader's own estimate, never a broker's, even when it names a bank."""
    return bool(_CROWD.search(url or ""))


# ---------------------------------------------------------------------------------------- exchange-qualified tickers
# exchange -> the Yahoo suffix; a country -> its main exchange. A bare ticker is a US symbol on every aggregator: CI
# Capital's "CI" fetched Cigna's targets (325-390) from stockanalysis.com/stocks/ci for an EGP 10 stock.
_SUFFIX = {"EGX": "CA", "TADAWUL": "SR", "ADX": "AD", "DFM": "DU", "BOURSA KUWAIT": "KW", "QSE": "QA", "LSE": "L",
           "BSE": "BO", "NSE": "NS", "JSE": "JO", "TSX": "TO", "ASX": "AX", "HKEX": "HK"}
_EXCHANGE_OF = {"EG": "EGX", "EGYPT": "EGX", "SA": "TADAWUL", "SAUDI ARABIA": "TADAWUL", "KSA": "TADAWUL",
                "KW": "BOURSA KUWAIT", "KUWAIT": "BOURSA KUWAIT", "QA": "QSE", "QATAR": "QSE", "GB": "LSE", "UK": "LSE",
                "UNITED KINGDOM": "LSE", "ZA": "JSE", "SOUTH AFRICA": "JSE", "CA": "TSX", "CANADA": "TSX",
                "AU": "ASX", "AUSTRALIA": "ASX", "HK": "HKEX", "HONG KONG": "HKEX"}


def _fill_markets():
    """Every market markets.py knows, beside the entries above (which win: BSE and DFM are second exchanges there)."""
    for k, (ex, suf, _p, _l) in MK.MARKETS.items():
        if not ex or ex == "US":
            continue
        if suf and ex not in _SUFFIX and suf not in _SUFFIX.values():
            _SUFFIX[ex] = suf
        _EXCHANGE_OF.setdefault(k, ex)
    for a, k in MK.ALIASES.items():
        if a and k in _EXCHANGE_OF and len(a) <= 3:
            _EXCHANGE_OF.setdefault(a, _EXCHANGE_OF[k])


_fill_markets()
_US = ("", "US", "USA", "UNITED STATES", "UNITED STATES OF AMERICA")


def listing(ticker: str, country: str = "") -> tuple[str, str, list]:
    """(base symbol, exchange, the forms to search by) of a ticker: "EGX:CICH", "CICH.CA" or "CICH" with Egypt all give
    ("CICH", "EGX", ["EGX:CICH", "CICH.CA"]). A US name keeps its bare ticker; a non-US one is never searched bare."""
    t = str(ticker or "").strip().upper()
    if not t:
        return "", "", []
    ex = ""
    if ":" in t:
        ex, t = (x.strip() for x in t.split(":", 1))
    if "." in t:
        t, suf = t.rsplit(".", 1)
        ex = ex or next((e for e, s_ in _SUFFIX.items() if s_ == suf), "")
    cu = str(country or "").strip().upper()      # a country, or the exchange itself
    ex = ex or _EXCHANGE_OF.get(cu, cu if cu in _SUFFIX or cu in ("NYSE", "NASDAQ", "AMEX", "NYSEARCA") else "")
    if ex in ("NYSE", "NASDAQ", "AMEX", "NYSEARCA") or (not ex and str(country or "").strip().upper() in _US):
        return t, ex or "US", [f"{ex}:{t}" if ex else t]
    if not ex:                                   # a non-US country with no known exchange: the name searches carry it
        return t, "", []
    return t, ex, [f"{ex}:{t}"] + ([f"{t}.{_SUFFIX[ex]}"] if ex in _SUFFIX else [])


# an aggregator's page for one listing: /stocks/ci/forecast/, /quote/egx/cich/, /stocks/NYSE/CI/, /quote/CICH.CA/
_LISTING_SEG = {"stocks", "stock", "quote", "quotes", "symbol", "symbols", "equities", "equity"}
_EXCHANGES = {"nyse", "nasdaq", "amex", "nysearca", "otc", "egx", "tadawul", "adx", "dfm", "lse", "tsx", "asx", "hkex",
              "jse", "nse", "bse", "qse", "kse", "bk", "xcai", "xnys", "xnas"} | {e.lower() for e in _SUFFIX if " " not in e} \
    | {m[2] for m in MK.MARKETS.values() if m[2]}


def other_listing(url: str, ticker: str, country: str = "") -> bool:
    """A page about another listing than the company's: a ticker in the URL path that is not its own symbol, or its
    bare symbol on a page for a US listing when the company is listed elsewhere."""
    base, ex, forms = listing(ticker, country)
    if not base:
        return False
    segs = [x for x in (urllib.parse.urlparse(url or "").path or "").split("/") if x]
    i = next((k for k, x in enumerate(segs) if x.lower() in _LISTING_SEG), None)
    if i is None or i + 1 >= len(segs):
        return False
    page_ex, t = "", segs[i + 1]
    if i + 2 < len(segs) and (t.lower() in _EXCHANGES or (len(t) == 2 and t.upper() in _EXCHANGE_OF)):
        page_ex, t = _EXCHANGE_OF.get(t.upper(), t.upper()), segs[i + 2]       # /equities/eg/cich: a market code
    if not re.fullmatch(r"[A-Za-z0-9\-]{1,12}(\.[A-Za-z]{1,3})?", t):
        return False
    sym, _, suf = t.upper().partition(".")
    if ":" in sym:
        page_ex, sym = sym.split(":", 1)
    if sym != base:
        return True
    if ex in ("", "US", "NYSE", "NASDAQ", "AMEX", "NYSEARCA"):
        return bool(suf) or page_ex not in ("", "NYSE", "NASDAQ", "AMEX", "NYSEARCA", "OTC", "XNYS", "XNAS")
    return not (suf and suf == _SUFFIX.get(ex)) and not (page_ex and page_ex == ex)


# ------------------------------------------------------------------------------------------------- collectors
_REFUSED: dict = {}                 # host -> (when, why): hosts that refused automated reading in this session
REFUSAL_TTL_S = 1800.0
_REFUSAL = re.compile(r"(?i)\bHTTP (?:401|403|429)\b|blocks automated reading")


class RefusedHost(RuntimeError):
    """A page skipped because its host refused automated reading earlier in this session."""


class Sources:
    """Everything the collectors reach out to, injectable so tests and offline runs need no network."""

    def __init__(self, search=None, fetch=None, news=None, sec_json=None, locate=None, vendor=None, client=None, models=None):
        from meshpool_harness import web
        self.search = search or (lambda q, n=8: web.search(q, n=n))
        self._fetch = fetch or web.fetch
        self.sec_json = sec_json or web._sec_json
        self._news = news
        self._locate = locate
        self.vendor = vendor            # callable(kind, ticker) -> marketdata.Result-like or None
        self.client, self.models = client, models

    def fetch(self, url: str, *a, **k):
        """Read one page. A host that refused automated reading (401/403/429, after the browser and the archive were tried)
        is remembered for this session, and later pages on it are skipped at once instead of paying those fallbacks again."""
        host = _host(url)
        hit = _REFUSED.get(host)
        if hit and time.time() - hit[0] < REFUSAL_TTL_S:
            raise RefusedHost(f"skipped: {host} refused automated reading earlier this session ({hit[1][:80]})")
        try:
            return self._fetch(url, *a, **k)
        except Exception as e:
            if host and _REFUSAL.search(str(e)):
                _REFUSED[host] = (time.time(), str(e)[:160])
            raise

    def news(self, q: str, n: int = 12) -> list:
        if self._news:
            return self._news(q, n)
        from meshpool_harness import open_data
        return open_data.news(q, n)

    def locate(self, company: str, ticker: str, country: str, year: int | None):
        if self._locate:
            return self._locate(company, ticker=ticker, country=country, year=year)
        from . import filings
        return filings.locate(company, ticker=ticker, country=country, year=year,
                              search=self.search, fetch=self.fetch)


_FULL_YEAR_DOC = re.compile(r"(?i)(?<![a-z0-9])(?:4Q|Q4|FY|12M)(?![a-z])|full[- ]year|4[\s_-]*Q[\s_-]*20\d\d")
_PART_YEAR_DOC = re.compile(r"(?i)(?<![a-z0-9])(?:[1-3]Q|Q[1-3]|9M|6M|3M|H1|1H|H2|2H)(?![a-z])")


def _kind_class(f: Fact) -> str:
    k = (f.kind or "").lower()
    if k in ("10-k", "20-f", "40-f", "annual") or re.search(r"(?i)annual report|audited", f.text or ""):
        return "annual"
    blob = f"{f.text or ''} {urllib.parse.unquote(f.url or '')}"
    if _FULL_YEAR_DOC.search(blob) and not _PART_YEAR_DOC.search(f.text or ""):
        return "annual"            # a 4Q / full-year results release reports the year's actuals (Oriental Weavers FY2025)
    if k in ("10-q", "interim", "presentation", "6-k", "8-k") or f.section == "earnings_releases":
        return "interim"
    return "other"


def freshness(pack: "Pack", today: dt.date | None = None, max_months: int = 15) -> dict:
    """What the newest actuals are, so a model never labels a reported year an estimate. Reads the period ends of the
    filings and releases: the latest annual, the latest interim after it (with how many months it covers), and the
    newest actual of any kind. `stale` when that newest actual is more than `max_months` before today; `annual_behind`
    when the latest annual is that old (a full year or more of reported results the model would wrongly forecast)."""
    today = today or dt.date.today()
    ann = inter = newest = None
    for sec in ("filings", "earnings_releases"):
        for f in pack.get(sec):
            pe = f.period if re.fullmatch(r"20\d\d-\d\d-\d\d", f.period or "") else ""
            if not pe or pe > today.isoformat():
                continue
            c = _kind_class(f)
            row = {"end": pe, "url": f.url, "form": f.kind, "title": f.text[:90], "tier": f.tier}
            if newest is None or (pe, -f.tier) > (newest["end"], -newest["tier"]):      # same period: the primary document wins
                newest = row
            if c == "annual" and (ann is None or (pe, -f.tier) > (ann["end"], -ann["tier"])):
                ann = row
    if ann:
        for sec in ("filings", "earnings_releases"):
            for f in pack.get(sec):
                pe = f.period if re.fullmatch(r"20\d\d-\d\d-\d\d", f.period or "") else ""
                if pe and ann["end"] < pe <= today.isoformat() and (inter is None or (pe, -f.tier) > (inter["end"], -inter["tier"])):
                    inter = {"end": pe, "url": f.url, "form": f.kind, "title": f.text[:90], "tier": f.tier}
    out = {"today": today.isoformat(), "latest_annual": None, "latest_interim": None, "newest_actual": newest,
           "months_old": None, "stale": True, "annual_behind": True, "labels": {}, "message": ""}
    cut = (today - dt.timedelta(days=int(max_months * 30.44))).isoformat()
    if ann:
        ae = dt.date.fromisoformat(ann["end"])
        out["latest_annual"] = {**ann, "label": f"FY{ae.year}"}
        out["labels"]["annual"] = f"FY{ae.year} (year ended {ann['end']})"
        out["annual_behind"] = ann["end"] < cut
        if inter:
            ie = dt.date.fromisoformat(inter["end"])
            # months into the interim's own fiscal year (3Q 2026 after a FY2024 annual is 9 months, not 12)
            n = ((ie.month - ae.month) % 12) or 12
            n = max(3, round(n / 3) * 3)
            fy = ie.year if ie.month <= ae.month else ie.year + 1
            lab = f"{n}M FY{fy}" if n < 12 else f"FY{fy}"
            out["latest_interim"] = {**inter, "label": lab, "months": n}
            out["labels"]["interim"] = f"{lab} (period ended {inter['end']}, {n} months)"
    if newest:
        ne = dt.date.fromisoformat(newest["end"])
        out["months_old"] = round((today - ne).days / 30.44, 1)
        out["stale"] = newest["end"] < cut
    if not newest:
        out["message"] = ("No reported period could be dated from the filings found: treat every actual as unknown and do not "
                          "label any year an estimate until the latest annual and interim results are found.")
    elif out["annual_behind"] and not out["stale"]:
        out["message"] = (f"ANNUAL BEHIND: the newest actual found ends {newest['end']} ({out['months_old']} months before "
                          f"{today}), but the latest full year found is {ann['end'] if ann else 'not found'}. Find the "
                          "newer full-year results (annual report, 4Q or full-year release) before forecasting; never call "
                          "a past year an estimate.")
    elif out["stale"]:
        out["message"] = (f"STALE: the newest actual found ends {newest['end']} ({out['months_old']} months before {today}); "
                          f"latest annual {ann['end'] if ann else 'not found'}. More recent results almost certainly exist: "
                          "find them (company IR page, exchange disclosures) before forecasting; never call a past year an estimate.")
    else:
        out["message"] = (f"Latest actuals: {out['labels'].get('annual', 'annual n/a')}"
                          + (f"; {out['labels']['interim']}" if inter else "; no interim after it found")
                          + f". Forecast starts after {newest['end']}; anything before it is actual, never an estimate.")
    return out


def _try(pack: Pack, name: str, fn, *a, **k):
    """Run one step under a guard, recording it in pack.tried with its time (and the page, for a read)."""
    t0 = time.time()
    what = a[0] if a and isinstance(a[0], str) and a[0].startswith(("http://", "https://")) else ""
    try:
        r = fn(*a, **k)
        pack.tried.append((name, what, f"ok {time.time() - t0:.1f}s"))
        return r
    except Exception as e:  # noqa: BLE001 - one source failing never stops the pack; the gap is recorded
        pack.tried.append((name, what, f"failed after {time.time() - t0:.1f}s: {type(e).__name__}: {str(e)[:140]}"))
        return None


_CIK: dict = {}


def sec_cik(ticker: str, src: Sources) -> tuple[int, str] | None:
    key = ticker.upper()
    if key in _CIK:
        return _CIK[key]
    data = src.sec_json("https://www.sec.gov/files/company_tickers.json")
    for row in (data or {}).values():
        if str(row.get("ticker", "")).upper() == key:
            _CIK[key] = (int(row["cik_str"]), str(row.get("title", "")))
            return _CIK[key]
    return None


def _fetch_all(pack: Pack, src: Sources, urls: list, name: str, workers: int = 4) -> list:
    """Fetch pages in parallel (each host is still paced by web); results come back in the order of `urls`, None for a
    page that failed (recorded in pack.tried)."""
    from concurrent.futures import ThreadPoolExecutor
    if not urls:
        return []
    with ThreadPoolExecutor(max_workers=min(workers, len(urls))) as ex:
        return list(ex.map(lambda u: _try(pack, name, src.fetch, u), urls))


def collect_sec(pack: Pack, src: Sources, days: int, today: dt.date):
    """US names: the filings feed (10-K, 10-Q, 8-K, 20-F, 6-K) with 8-K item codes read as material events, earnings 8-Ks
    (item 2.02) as earnings releases, whose press release exhibit is read for guidance."""
    hit = sec_cik(pack.ticker, src) if pack.ticker else None
    if not hit:
        pack.gap("filings", f"{pack.ticker or pack.company} is not in SEC's company list (not a US filer); using the issuer and exchange pages")
        return False
    cik, title = hit
    sub = src.sec_json(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    if not pack.industry and sub.get("sicDescription"):
        pack.industry = str(sub["sicDescription"])
    _try(pack, "sec:revenue", _sec_revenue, pack, src, cik)
    recent = (sub.get("filings") or {}).get("recent") or {}
    cols = {k: recent.get(k, []) for k in ("form", "accessionNumber", "primaryDocument", "filingDate", "reportDate", "items",
                                           "primaryDocDescription")}
    n = len(cols["form"])
    cutoff = (today - dt.timedelta(days=days)).isoformat()
    k10 = k10q = 0
    pulled = 0
    for i in range(n):
        form, adsh = cols["form"][i], cols["accessionNumber"][i]
        doc = cols["primaryDocument"][i] if i < len(cols["primaryDocument"]) else ""
        day = cols["filingDate"][i] if i < len(cols["filingDate"]) else ""
        rep = cols["reportDate"][i] if i < len(cols["reportDate"]) else ""
        items = (cols["items"][i] if i < len(cols["items"]) else "") or ""
        base = f"https://www.sec.gov/Archives/edgar/data/{cik}/{adsh.replace('-', '')}"
        url = f"{base}/{doc}" if doc else base
        if form in ("10-K", "20-F", "40-F") and k10 < 3:
            k10 += 1
            pack.add(Fact("filings", f"{title} {form} for period ended {rep or 'n/a'}, filed {day}", date=day, url=url,
                          publisher="SEC EDGAR", kind=form, period=rep, tier=1, via="sec"))
        elif form in ("10-Q",) and k10q < 4:
            k10q += 1
            pack.add(Fact("filings", f"{title} {form} for period ended {rep or 'n/a'}, filed {day}", date=day, url=url,
                          publisher="SEC EDGAR", kind=form, period=rep, tier=1, via="sec"))
        elif form in ("8-K", "6-K") and day >= cutoff:
            codes = [c.strip() for c in items.split(",") if c.strip()]
            if "2.02" in codes or (form == "6-K" and re.search(r"(?i)result|earnings", cols["primaryDocDescription"][i] if i < len(cols["primaryDocDescription"]) else "")):
                pack.add(Fact("earnings_releases", f"{title} reported results (8-K item 2.02), filed {day}", date=day, url=url,
                              publisher="SEC EDGAR", kind=form, period="", tier=1, via="sec"))   # an 8-K's report date is the event, not a period end
                if pulled < 3:
                    pulled += 1
                    _try(pack, "sec:release", _read_release, pack, src, base, url, day)
            for c in codes:
                if c in MATERIAL_ITEMS:
                    pack.add(Fact("events", f"{title} {ITEM_MEANING.get(c, 'filed an event')} (8-K item {c}), filed {day}",
                                  date=day, url=url, publisher="SEC EDGAR", kind=f"8-K {c}", tier=1, via="sec"))
    if not pack.get("filings"):
        pack.gap("filings", "SEC's feed listed no annual or quarterly report for this ticker")
    return True


REVENUE_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues", "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax")


def _sec_revenue(pack: Pack, src: Sources, cik: int):
    """Last fiscal years' revenue from SEC's XBRL facts (annual 10-K values): the base the growth views are measured on."""
    for tag in REVENUE_TAGS:
        try:
            d = src.sec_json(f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{tag}.json")
        except Exception:  # noqa: BLE001
            continue
        rows = [r for r in ((d.get("units") or {}).get("USD") or []) if r.get("form") in ("10-K", "10-K/A") and r.get("fp") == "FY"
                and r.get("start") and r.get("end")]
        rows = [r for r in rows if 330 <= (dt.date.fromisoformat(r["end"]) - dt.date.fromisoformat(r["start"])).days <= 380]
        by_end = {}
        for r in rows:
            by_end[r["end"]] = r
        for end in sorted(by_end)[-3:]:
            r = by_end[end]
            pack.add(Fact("financials", f"Revenue {r['val'] / 1e6:,.0f}m USD for fiscal year ended {end} (XBRL {tag})", date=r.get("filed", ""),
                          url=f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/us-gaap/{tag}.json", publisher="SEC EDGAR (XBRL)",
                          kind="revenue", value=r["val"] / 1e6, unit="m", currency="USD", period=end, tier=1, via="sec"))
        if by_end:
            return


def _read_release(pack: Pack, src: Sources, base: str, main_url: str, day: str):
    """The press release behind an earnings 8-K: its exhibit 99 (from the filing index) carries guidance and consensus
    language. Falls back to the 8-K body itself."""
    urls = []
    try:
        idx = src.sec_json(base + "/index.json")
        for it in (idx.get("directory") or {}).get("item", []):
            nm = it.get("name", "")
            if re.search(r"(?i)(ex[-_]?99|exhibit99|press|release)", nm) and nm.lower().endswith((".htm", ".html", ".txt")):
                urls.append(f"{base}/{nm}")
    except Exception as e:  # noqa: BLE001 - the filing index is optional: fall back to the 8-K body, and say why
        pack.tried.append(("sec:index", base, f"no exhibit list ({type(e).__name__}); reading the 8-K itself"))
    for u in (urls[:2] or [main_url]):
        d = src.fetch(u)
        text = d.get("text", "") if isinstance(d, dict) else str(d)
        for f in read_guidance(text, u, "SEC EDGAR (company press release)", day, pack.currency) + \
                read_consensus(text, u, "SEC EDGAR (company press release)", day, pack.currency) + \
                read_kpis(text, u, "SEC EDGAR (company press release)", day):
            pack.add(f)


def collect_issuer(pack: Pack, src: Sources, year: int | None, today: dt.date | None = None):
    """Any country: the company's investor pages and the exchange's disclosures (filings.locate). Annual and interim
    statements go to filings, presentations and releases to earnings_releases; their text is read for guidance. When the
    newest actual found is stale (see freshness), the locator is asked again for the last two fiscal years."""
    today = today or dt.date.today()
    seen: set = {f.url for s_ in ("filings", "earnings_releases") for f in pack.get(s_)}
    read = [0]

    def take(res):
        items = res if isinstance(res, list) else (getattr(res, "filings", None) or (res.get("filings") if isinstance(res, dict) else []) or [])
        for f in items[:16]:
            def g(k, d=""):
                return f.get(k, d) if isinstance(f, dict) else getattr(f, k, d)
            url, title, kind = g("url") or "", g("title") or "", g("kind") or ""
            if not url or url in seen:
                continue
            seen.add(url)
            pe = g("period") or period_end(title) or period_end(url) or (dt.date(int(g("year")), 12, 31).isoformat() if g("year") and kind == "annual" else "")
            when = _iso_date(title) or _iso_date(urllib.parse.unquote(url)) or ""
            pres = kind == "presentation" or re.search(r"(?i)presentation|earnings|release|عرض|نتائج", title + " " + url)
            sec = "earnings_releases" if pres and kind != "annual" else "filings"
            pack.add(Fact(sec, title or url.rsplit("/", 1)[-1], date=when, url=url, publisher=_host(url) or "issuer",
                          kind=str(kind or sec), period=pe or str(g("year") or ""), tier=1, via="issuer"))
            if sec == "earnings_releases" and read[0] < 3:
                read[0] += 1
                d = _try(pack, "issuer:read", src.fetch, url)
                text = d.get("text", "") if isinstance(d, dict) else str(d or "")
                pack.keep_page(url, text, when or pe or "", 1, "the company's results release", _host(url), pe or "")
                for fact in read_guidance(text, url, _host(url), when, pack.currency) + read_consensus(text, url, _host(url), when, pack.currency) + read_kpis(text, url, _host(url), when):
                    pack.add(fact)
        return bool(items)

    ir_got = _try(pack, "ir_pages", read_ir_pages, pack, src, today, take) or False
    got = ir_got
    fr = freshness(pack, today)
    if not ir_got or fr["stale"] or fr["annual_behind"] or not fr["latest_interim"]:
        got = take(_try(pack, "locate", src.locate, pack.company, pack.ticker, pack.country, year) or {}) or got
        fr = freshness(pack, today)
    if fr["stale"] or fr["annual_behind"] or not fr["latest_interim"]:
        for y in (today.year - 1, today.year):
            if year == y:
                continue
            got = take(_try(pack, f"issuer:locate{y}", src.locate, pack.company, pack.ticker, pack.country, y) or {}) or got
    fr = freshness(pack, today)
    if fr["stale"] or fr["annual_behind"] or not fr["latest_interim"]:
        chase_latest(pack, src, today, seen)
    if not got and not pack.get("filings") and not pack.get("earnings_releases"):
        pack.gap("filings", "no investor-relations or exchange documents found by the locator")


def _link_pairs(d) -> list:
    out = []
    for ln in (d.get("links") if isinstance(d, dict) else None) or []:
        if isinstance(ln, dict):
            out.append((ln.get("text", ""), ln.get("url", "")))
        elif isinstance(ln, (tuple, list)) and len(ln) == 2:
            out.append((str(ln[0]), str(ln[1])))
        elif isinstance(ln, str):
            out.append(("", ln))
    return out


def ir_documents(company: str, ticker: str = "", country: str = "", src: Sources | None = None,
                 today: dt.date | None = None) -> list:
    """Every dated document on the company's own results page (ir_pages.parse_links dicts: url, title, period, kind,
    scope, basis, lang), newest first; [] when no results page is found. One read of the page, no model call."""
    pack = Pack(company=company, ticker=ticker or "", country=country or "")
    try:
        read_ir_pages(pack, src or Sources(), today or dt.date.today(), lambda docs: None)
    except Exception:  # noqa: BLE001 - no results page: the caller falls back to the filings finder
        return []
    return list(getattr(pack, "ir_docs", []) or [])


def read_ir_pages(pack: Pack, src: Sources, today: dt.date, take, website: str = "") -> bool:
    """The company's own results page, read directly. Start from the page remembered for this listing from an earlier
    run (ir_pages.remembered); otherwise ticker -> website (the market's profile page, or a search for the company's
    investor relations when the market has none) -> investor sub-domain, usual paths and the homepage's own investor
    links -> the results page it leads to (two hops at most). A page counts when it lists dated documents; each
    document gets its period and how that was read (title, file, upload month, page heading). The page found is
    remembered for the next run."""
    from . import ir_pages
    visited: set = set()
    fetched = [0]

    def read(u):
        if u in visited or fetched[0] >= 14:
            return None, []
        visited.add(u)
        fetched[0] += 1
        d = None
        for _ in range(2):
            d = _try(pack, f"ir:{_host(u)}", src.fetch, u)
            if d and _link_pairs(d):
                break
        if not d:
            return None, []
        pairs = ir_pages.label_by_sequence(d.get("text", "") if isinstance(d, dict) else "", _link_pairs(d))
        return pairs, ir_pages.parse_links(pairs, today, base=u)

    def accept(u, docs, how):
        ir_pages.remember(pack.ticker, u)
        keep = []
        pack.ir_docs = list(docs)             # every dated document, for the DCF's audited history (0.0.34)
        # six annual reports, not three: five years back need FY-1, FY-3 and FY-5 at least (each carries comparatives)
        for kind, n in (("annual", 6), ("interim", 6), ("release", 6)):
            keep += [x for x in docs if x["kind"] == kind and x["scope"] == "consolidated" and x["lang"] == "en"][:n]
        take([{"url": x["url"], "title": x["title"] + ("" if x["period_how"] == "title" else f" [period from {x['period_how']}]"),
               "kind": "presentation" if x["kind"] == "release" else x["kind"], "period": x["period"]} for x in keep])
        pack.tried.append(("ir:found", u, f"{len(docs)} dated documents via {how}"))

    for u in ir_pages.seed_urls(pack.ticker):
        _, docs = read(u)
        if docs:
            accept(u, docs, "verified address")
            return True
    web = website
    prof = ir_pages.profile_url(pack.ticker, pack.country) if pack.ticker else ""
    if not web and prof:
        d = _try(pack, "ir:profile", src.fetch, prof)
        web = ir_pages.website_from_profile(d.get("text", "") if isinstance(d, dict) else "")
        if web:
            pack.tried.append(("ir:website", prof, web))
    if not web:                                   # a market with no profile pages: the company's site by search
        q = f"{pack.search_name} investor relations"
        web = ir_pages.website_from_search(_try(pack, f"ir:search:{q[:30]}", src.search, q, 8) or [], pack.search_name)
        if web:
            pack.tried.append(("ir:website", "search: " + q, web))
    pack.website = web
    if not web:
        pack.gap("filings", "company website unknown (no profile page for the ticker and no search result on its own "
                            "site); results-page discovery skipped")
        return False
    queue = ir_pages.candidate_pages(web)
    home = f"https://{urllib.parse.urlparse(web if '://' in web else 'https://' + web).netloc}/"
    hp, _ = read(home)
    if hp:
        queue = ir_pages.ir_links(hp, home) + queue
    found = annual = False
    for hop in range(2):
        nxt = []
        for u in list(dict.fromkeys(queue)):
            if annual:
                break
            pairs, docs = read(u)
            if docs:
                accept(u, docs, f"{web} -> {'results page' if hop else 'investor page'}")
                found = True
                annual = annual or any(x["kind"] == "annual" and x["scope"] == "consolidated" for x in docs)
            elif pairs:
                nxt += ir_pages.ir_links(pairs, u, words=ir_pages.RESULT_WORDS)
        queue = nxt
        if not queue or annual:
            break
    if found:
        return True
    pack.gap("filings", f"no results page with dated documents found from {web} (tried {fetched[0]} pages)")
    return False


def chase_latest(pack: Pack, src: Sources, today: dt.date, seen: set):
    """Targeted searches for the newest results when the locator stopped early: the last two fiscal years' earnings
    releases, annual results and the interim periods since (9M, H1, Q1-Q3 of this year). A hit counts only when its title,
    snippet or file name names the company and a period end after what the pack already holds."""
    name = pack.search_name
    toks = [t for t in re.findall(r"[a-z0-9]{4,}", name.lower()) if t not in ("food", "foods", "industries", "company", "group", "holding")] or \
        re.findall(r"[a-z0-9]{3,}", name.lower())[:1]
    y = today.year
    qs = [f"{name} FY{y - 1} earnings release", f"{name} {y - 1} annual results", f"{name} 9M {y} results", f"{name} Q3 {y} results",
          f"{name} H1 {y} results", f"{name} 1H {y} earnings release", f"{name} FY{y - 1} financial statements"]
    for f_ in listing(pack.ticker, pack.country)[2][:1]:      # exchange-qualified, never a bare (US) symbol
        qs.append(f'"{f_}" {y} results press release')
    best = freshness(pack, today)["newest_actual"]
    floor = best["end"] if best else ""
    found = 0
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=4) as ex:
        results = list(ex.map(lambda q: _try(pack, f"chase:{q[:34]}", src.search, q, 8) or [], qs))
    for q, rows in zip(qs, results):
        for r in rows:
            u, title, desc = r.get("url", ""), r.get("title", ""), r.get("description", "") or r.get("snippet", "")
            blob = f"{title} {desc} {urllib.parse.unquote(u)}"
            who = f"{title} {urllib.parse.unquote(u)}".lower()
            if u in seen or not any(re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", who) for t in toks):
                continue
            if not re.search(r"(?i)results|earnings|release|financial|annual report|statements?|presentation|quarter", blob) or \
                    re.search(r"(?i)wikipedia\.org|wikimedia", u):
                continue
            pe = period_end(title) or period_end(urllib.parse.unquote(u))      # not the snippet: its dates are publication dates
            if not pe or pe <= floor or pe > today.isoformat():
                continue
            seen.add(u)
            annual = bool(re.search(r"(?i)annual|full[- ]year|\bFY|12M|year ended", blob)) and pe[5:7] == "12" and not re.search(r"(?i)\b(9M|6M|H[12]|[1-4]Q|Q[1-4])\b", title)
            sec = "earnings_releases" if re.search(r"(?i)release|presentation|results|earnings", blob) and not (annual and re.search(r"(?i)statements?", blob)) else "filings"
            pack.add(Fact(sec, _norm(title) or u.rsplit("/", 1)[-1], date=_iso_date(desc) or "", url=u, publisher=_host(u), kind="annual" if annual else "interim",
                          period=pe, tier=2, via="chase"))
            found += 1
    return found


def collect_news(pack: Pack, src: Sources, days: int, today: dt.date, limit: int = 40):
    name = pack.search_name
    qs = [f'"{name}"', f"{name} earnings guidance", f"{name} analyst price target", f"{name} lawsuit OR investigation OR downgrade"]
    forms = listing(pack.ticker, pack.country)[2]
    for f_ in forms[:1]:
        qs.append(f'"{f_}" stock news')
    seen = set()
    cutoff = (today - dt.timedelta(days=days)).isoformat()
    toks = [t for t in re.findall(r"[a-z0-9]{3,}", name.lower()) if t not in ("the", "inc", "corp", "company", "group", "plc", "ltd", "for")]
    for q in qs:
        rows = _try(pack, f"news:{q[:30]}", src.news, q, 12) or []
        for r in rows:
            title = _norm(r.get("title", ""))
            url = r.get("url", "")
            when = _iso_date(r.get("date", "") or r.get("snippet", ""))
            key = re.sub(r"\W+", "", title.lower())[:70]
            if not title or key in seen or (when and when < cutoff):
                continue
            if toks and not any(t in title.lower() for t in toks) and \
                    not any(re.search(rf"(?<![\w.:]){re.escape(f_)}(?![\w.])", title, re.I) for f_ in forms):
                continue
            seen.add(key)
            pub = _norm(re.sub(r",?\s*\w{3}, \d.*$", "", r.get("snippet", ""))) or _host(url)
            kinds = classify_headline(title)
            pack.add(Fact("news", title, date=when, url=url, publisher=pub, kind=kinds[0] if kinds else "news", tier=2, via="news"))
            if set(kinds) - {"results", "analyst"}:
                pack.add(Fact("events", title, date=when, url=url, publisher=pub, kind=",".join(kinds), tier=2, via="news"))
            if re.search(RISK_WORDS, title):
                pack.add(Fact("risks", title, date=when, url=url, publisher=pub, kind="headline", tier=2, via="news"))
            if len(pack.get("news")) >= limit:
                return
    if len(pack.get("news")) < 3:
        pack.gap("news", "Google News feed returned fewer than 3 recent headlines for this name")


def collect_analysts(pack: Pack, src: Sources, today: dt.date, max_pages: int = 8, max_age_days: int = 270):
    name = pack.search_name
    qs = [f"{name} price target analyst", f"{name} analysts rating upgrade downgrade",
          f"{name} consensus estimates revenue EPS"]
    forms = listing(pack.ticker, pack.country)[2]
    if forms:                                    # exchange-qualified (EGX:CICH, CICH.CA): a bare "CI" is Cigna
        qs += [f'"{forms[0]}" price target consensus', f'"{forms[-1]}" analyst ratings']
    for lang in MK.market(pack.country)["langs"]:     # the local press writes targets in its own language
        qs.append(f"{name} {MK.words(lang, 'target')}")
    urls, snippets = [], []
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(max_workers=min(4, len(qs))) as ex:       # the searches are independent: run them together
        found = list(ex.map(lambda q: _try(pack, f"search:{q[:30]}", src.search, q, 8) or [], qs))
    for got in found:
        for r in got:
            u = r.get("url", "")
            if u and u not in urls:
                urls.append(u)
            if r.get("description") or r.get("snippet"):
                snippets.append((r.get("description") or r.get("snippet") or "", u, r.get("title", "")))
    # snippets already carry many "Goldman raises PT to $X" lines: read them before spending a fetch
    foreign = [u for u in urls if other_listing(u, pack.ticker, pack.country)]
    for u in foreign:
        pack.tried.append(("analyst:rejected", u, f"a page for another listing than {pack.ticker or pack.company}"))
    urls = [u for u in urls if u not in foreign]
    snippets = [x for x in snippets if x[1] not in foreign]
    for text, u, title in snippets:
        when = _iso_date(text) or ""
        for f in read_targets(f"{title}. {text}", u, _host(u), when, pack.currency) + read_ratings(f"{title}. {text}", u, _host(u), when):
            if (f.broker or f.section == "analyst_ratings") and not crowd_page(u):
                pack.add(f)
    urls = urls[:max_pages]
    for u, d in zip(urls, _fetch_all(pack, src, urls, "analyst:read")):
        if not d:
            continue
        text = d.get("text", "") if isinstance(d, dict) else str(d)
        when = _iso_date(d.get("date", "") if isinstance(d, dict) else "") or _iso_date(text[:400]) or ""
        pub = _host(u)
        for f in read_table_targets(text, u, pub, pack.currency) + read_targets(text, u, pub, when, pack.currency) + \
                read_ratings(text, u, pub, when) + read_consensus(text, u, pub, when, pack.currency):
            if f.section == "price_targets" and not f.broker:
                continue                              # a target with no broker named is not evidence
            if f.section in ("price_targets", "analyst_ratings") and crowd_page(u):
                pack.tried.append(("analyst:rejected", u, "a community or user-written page, not a broker's note"))
                continue
            pack.add(f)
    cutoff = (today - dt.timedelta(days=max_age_days)).isoformat()
    for f in pack.sections["price_targets"]:
        if not f.date:
            pack.tried.append(("analyst:rejected", f.url, f"undated target {f.value:g} ({f.broker or 'no broker'}): "
                                                         "a target with no date cannot be placed against today's price"))
    pack.sections["price_targets"] = [f for f in pack.sections["price_targets"] if f.date and f.date >= cutoff]
    # one target per broker: the newest
    best: dict = {}
    for f in pack.sections["price_targets"]:
        k = (f.broker or f.url).lower()
        if k not in best or f.date > best[k].date:
            best[k] = f
    pack.sections["price_targets"] = list(best.values())
    if not pack.sections["price_targets"]:
        pack.gap("price_targets", "no dated broker target with a named broker found on free pages; a licensed connector would fill this")
    if not pack.sections["consensus"]:
        pack.gap("consensus", "no consensus estimate stated on a free page; do not invent one, say the street check was not possible")


def collect_transcripts(pack: Pack, src: Sources, today: dt.date, max_pages: int = 3):
    name = pack.search_name
    y = today.year
    qs = [f"{name} earnings call transcript {y}", f"{name} earnings call transcript {y - 1}"]
    for f_ in listing(pack.ticker, pack.country)[2][:1]:
        qs.append(f'"{f_}" earnings call transcript Q')
    urls = []
    for q in qs:
        for r in _try(pack, f"search:{q[:30]}", src.search, q, 8) or []:
            u, t = r.get("url", ""), r.get("title", "")
            if re.search(r"(?i)transcript|earnings call|conference call", t + " " + u) and u not in [x[0] for x in urls]:
                urls.append((u, t, r.get("description", "")))
    got = 0
    urls = urls[:max_pages + 2]
    for (u, t, desc), d in zip(urls, _fetch_all(pack, src, [x[0] for x in urls], "transcript:read")):
        if got >= max_pages:
            break
        text = d.get("text", "") if isinstance(d, dict) else str(d or "")
        if len(text) < 1500:
            continue
        when = _iso_date(d.get("date", "") if isinstance(d, dict) else "") or _iso_date(text[:600]) or _iso_date(t) or ""
        got += 1
        pub = _host(u)
        per = _period_of(t + " " + text[:400])
        pack.keep_page(u, text, when, 2, "call transcript", pub, per)
        pack.add(Fact("transcripts", t or "Earnings call transcript", date=when, url=u, publisher=pub, kind="transcript",
                      period=per, tier=2, via="transcript"))
        for f in read_guidance(text, u, pub + " (call)", when, pack.currency) + read_kpis(text, u, pub + " (call)", when):
            pack.add(f)
        for s in _sentences(text):                          # management commentary: forward sentences, the first dozen
            if re.search(r"(?i)we (?:expect|anticipate|are (?:confident|on track|seeing|raising|lowering|reiterating))|"
                         r"going forward|headwinds?|tailwinds?|demand|pipeline|visibility", s) and len(pack.get("transcripts")) < 40:
                pack.add(Fact("transcripts", "Management says: " + s[:220], date=when, url=u, publisher=pub, kind="commentary",
                              period=per, quote=s[:400], tier=2, via="transcript"))
                if sum(1 for f in pack.get("transcripts") if f.url == u and f.kind == "commentary") >= 8:
                    break
    if not got:
        pack.gap("transcripts", "no transcript page readable on free sources (Seeking Alpha, Motley Fool, Investing.com often block scripts); "
                                "read the company's own call webcast page or use a licensed connector")


# ------------------------------------------------------------------------- corporate structure and events
# A company's recent corporate actions change the equity bridge (a minority buyout, a new associate, new debt), and the
# research used not to look for them. This collector searches for them for any company and market, dates and sources
# each, and passes them to the DCF (answers.corporate_events, read by corporate_events.py) with the value drivers
# quoted on the same pages (answers.value_drivers). No company, country or source is named in the rules; coverage is
# measured on recorded cases across markets by testkit/research_bench (python3 testkit/research_bench/run.py).
CORP_QUERIES = ('"{c}" acquisition OR acquire OR stake', '"{c}" increases ownership OR minority stake OR buyout',
                '"{c}" joint venture OR associate OR merger', '"{c}" sale of OR disposal OR divest OR demerger',
                '"{c}" bond OR notes OR loan OR sukuk financing', '"{c}" share buyback OR repurchase OR rights issue',
                '"{c}" new plant OR factory OR production line OR new market',
                '"{c}" price increase OR regulator OR tax OR price control',
                '"{c}" currency OR devaluation OR exchange rate impact',
                '"{c}" results outlook guidance', '"{c}" press release OR investor relations OR news release')
CORP_FILING_QUERY = '"{c}" annual report subsidiaries ownership non-controlling interests'
CORP_WINDOW_DAYS = 730
# wire services and data desks that republish company releases worldwide; anything else ranks by corroboration
GLOBAL_WIRES = ("reuters.com", "bloomberg.com", "ft.com", "wsj.com", "apnews.com", "businesswire.com", "prnewswire.com",
                "globenewswire.com", "marketscreener.com")
_CORP_WORDS = re.compile(r"(?i)\b(acqui\w+|buy-?outs?|bought|stake|ownership|shareholding|subsidiar\w+|joint venture|"
                         r"associate|divest\w*|dispos\w+|sale of|sold|demerger|spin-?off|merger|plant|factory|production|"
                         r"facility|loan|bonds?|notes|sukuk|financing|holds?|owns?|buy-?backs?|repurchas\w+|rights issue|"
                         r"offering|placement|capital increase|opened|inaugurat\w+)\b")
_FILING_DOC = re.compile(r"(?i)annual report|integrated report|financial statements|10-K|20-F|form 20|consolidated accounts")
_LISTING_PAGE = re.compile(r"(?i)/(?:news|press|media|newsroom|announcements?|releases?|investors?|ir)(?:[/-]|$)")
_MONTH_DATE = re.compile(r"(?i)\b(\d{1,2})\s+(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?,?\s+(20\d\d)\b"
                         r"|\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2}),?\s+(20\d\d)\b")


def _date_in(text: str) -> str:
    """The first date written in a text: ISO, "3 December 2026" or "Dec 7, 2026"."""
    d = _iso_date(text or "")
    if d:
        return d
    m = _MONTH_DATE.search(text or "")
    if not m:
        return ""
    day, mon, yr = (m.group(1), m.group(2), m.group(3)) if m.group(1) else (m.group(5), m.group(4), m.group(6))
    try:
        return dt.date(int(yr), MONTHS[mon.lower()[:3]], int(day)).isoformat()
    except ValueError:
        return ""


def _url_date(url: str) -> str:
    """A date in a page's address, when unambiguous: /2024/06-18-2024-..., /2025-05-31-..., /2024/05/31/."""
    p = urllib.parse.unquote(urllib.parse.urlparse(url or "").path)
    # the digits end where the date ends: "/uploads/2025/11/1637757709_..." is an upload month, not 16 Nov 2025
    for rx, order in ((r"(20\d\d)[-/](\d\d)[-/](\d\d)(?!\d)", "ymd"), (r"(?<!\d)(\d\d)-(\d\d)-(20\d\d)", "mdy?")):
        for m in re.finditer(rx, p):
            a, b, c = (int(x) for x in m.groups())
            try:
                if order == "ymd":
                    return dt.date(a, b, c).isoformat()
                if a > 12 >= b:
                    return dt.date(c, b, a).isoformat()
                if b > 12 >= a or a == b:
                    return dt.date(c, a, b).isoformat()
            except ValueError:
                continue
    return ""


def _issuer_host(url: str, company: str, known: set) -> bool:
    """The company's own site: a host label that starts with its distinctive name, spells its name or short form, or
    a host its investor pages were already read from."""
    from . import event_reader as ER
    h = _host(url)
    if not h:
        return False
    if any(h == k or h.endswith("." + k) for k in known):
        return True
    labels = h.split(".")[:-1]
    toks = ER.name_tokens(company)
    squash = "".join(toks)
    return any((toks and lab.startswith(toks[0]) and len(toks[0]) >= 4) or (squash and lab.startswith(squash))
               or lab in ER.acronyms(company) for lab in labels)


def _corp_tier(url: str, company: str, known: set, corroborated: int = 0) -> int:
    """1 the company's own release or filing, 2 a global wire or a report two independent sites agree on, 3 other."""
    if _issuer_host(url, company, known):
        return 1
    h = _host(url)
    return 2 if any(h == w or h.endswith("." + w) for w in GLOBAL_WIRES) or corroborated >= 2 else 3


def _known_issuer_hosts(pack: Pack) -> set:
    return {_host(f.url) for sec in ("filings", "earnings_releases") for f in pack.get(sec)
            if f.url.startswith("http") and f.tier == 1}


def _page_text(d) -> str:
    return (d.get("text", "") if isinstance(d, dict) else str(d or "")) or ""


def _page_links(d) -> list:
    out = []
    for x in (d.get("links") if isinstance(d, dict) else None) or []:
        if isinstance(x, dict):
            out.append((str(x.get("text") or x.get("title") or ""), str(x.get("url") or x.get("href") or "")))
        elif isinstance(x, (list, tuple)) and len(x) >= 2:
            out.append((str(x[0] or ""), str(x[1] or "")))
    return [(t, u) for t, u in out if u.startswith("http")]


def collect_corporate(pack: Pack, src: Sources, today: dt.date, max_pages: int = 10, max_follow: int = 10,
                      window_days: int = CORP_WINDOW_DAYS):
    """Acquisitions, stake changes and minority buyouts, disposals and demergers, joint ventures and associates, new
    plants and markets, new debt, equity raises and buybacks of the last 24 months, with the value drivers (volume,
    price, input costs, regulation, currency) quoted on the same pages and management's guidance on its own releases.

    Searched by the company's name and its exchange-qualified ticker; the company's investor or newsroom pages found are
    followed to the releases they list. A page counts only when it names the company (every distinctive word of its
    name, its short form or its ticker) and is not about a namesake; community pages, another listing's pages and
    undated or out-of-window pages are set aside and named in pack.tried. The latest annual report found is kept for the
    ownership cross-check."""
    from concurrent.futures import ThreadPoolExecutor

    from . import event_reader as ER
    from . import value_drivers as VD
    name = pack.search_name
    forms = listing(pack.ticker, pack.country)[2]
    known = _known_issuer_hosts(pack)
    qs = [q.format(c=name) for q in CORP_QUERIES] + [f'"{f_}" acquisition OR stake OR bond OR buyback' for f_ in forms[:1]] \
        + [CORP_FILING_QUERY.format(c=name)]
    with ThreadPoolExecutor(max_workers=min(6, len(qs))) as ex:
        found = list(ex.map(lambda q: _try(pack, f"corporate:search:{q[:34]}", src.search, q, 8) or [], qs))
    # the name the company's own site goes by: a host label equal to a word of its name, on a result of the
    # investor-relations search that is an investor, news or media page ("aramco.com" for "Saudi Aramco")
    toks = ER.name_tokens(name)
    short: set = set()
    ir_i = next(i for i, q in enumerate(CORP_QUERIES) if "investor relations" in q)
    for r in found[ir_i]:
        u = str(r.get("url") or "") if isinstance(r, dict) else ""
        labels = _host(u).split(".")[:-1]
        hit = next((t for t in toks if t in labels and len(t) >= 4), None)
        if hit and _LISTING_PAGE.search(urllib.parse.urlparse(u).path + "/"):
            short.add(hit)
            known.add(_host(u))
    news = _try(pack, "corporate:news", src.news, f'"{name}" acquisition OR stake OR bond OR buyback OR plant', 12) or []
    cutoff, until = (today - dt.timedelta(days=window_days)).isoformat(), (today + dt.timedelta(days=1)).isoformat()
    cands: dict = {}
    hosts_of: dict = {}                                   # a headline's words -> the sites that carry it (corroboration)

    def admit(u: str, r: dict, why_prefix: str = "corporate:rejected") -> bool:
        blob = " ".join(str(r.get(k) or "") for k in ("title", "description", "snippet")) + " " + u
        if crowd_page(u):
            pack.tried.append((why_prefix, u, "a community or user-written page"))
            return False
        if other_listing(u, pack.ticker, pack.country):
            pack.tried.append((why_prefix, u, f"a page for another listing than {pack.ticker or name}"))
            return False
        if not (ER.mentions(blob, name, forms, tuple(short)) or _issuer_host(u, name, known)):
            return False
        d_ = _url_date(u)
        if d_ and not cutoff <= d_ <= until:
            pack.tried.append((why_prefix, u, f"dated {d_} by its address, outside the last {window_days // 365} years"))
            return False
        return True
    looked: set = set()
    for r in [x for got in found for x in got] + list(news):
        u = r.get("url", "") if isinstance(r, dict) else ""
        if not u or u in looked:
            continue
        looked.add(u)
        if admit(u, r):
            cands[u] = r
            hosts_of.setdefault(re.sub(r"\W+", " ", fold_title(str(r.get("title") or "")))[:60], set()).add(_host(u))
    filing_c = [u for u, r in cands.items() if _FILING_DOC.search(f"{r.get('title', '')} {u}")]
    urls = sorted((u for u in cands if u not in filing_c), key=lambda u: (_corp_tier(u, name, known), u))[:max_pages]
    pages = dict(zip(urls, _fetch_all(pack, src, urls, "corporate:read")))
    pack.issuer_hosts |= known
    pack.short_names = tuple(sorted(short))
    # the company's newsroom: its own site's news, media or press pages, read directly (the search engines rank a
    # company's old releases first; Edita's 2026 buyout was on its newsroom's first page, its 2017 plant on the search's)
    lists = newsroom(pack, src, known, skip=set(pages))
    known |= {_host(u) for u in lists}
    # the company's newsroom or investor pages: follow the releases they list (dated in the window by their address
    # or title when they carry one); a listing page is read for its links only, never dated as one release
    follow = []
    for u, d in list(pages.items()) + list(lists.items()):
        if not d or not _issuer_host(u, name, known):
            continue
        for title, lu in _page_links(d):
            if lu in pages or lu in follow or not _issuer_host(lu, name, known):
                continue
            ld = _url_date(lu) or _date_in(title)
            if ld and not cutoff <= ld <= until:
                pack.tried.append(("corporate:rejected", lu, f"listed release dated {ld}, outside the window"))
                continue
            if _CORP_WORDS.search(title) or re.search(r"(?i)results|outlook|guidance|trading update|announce", title):
                follow.append(lu)
                cands.setdefault(lu, {"url": lu, "title": title})
    follow = follow[:max_follow]
    pages.update(zip(follow, _fetch_all(pack, src, follow, "corporate:follow")))
    pack.corp_docs = []
    for u in filing_c[:2]:                                # kept for the ownership cross-check
        r = cands[u]
        pack.corp_docs.append({"url": u, "title": str(r.get("title") or ""),
                               "date": _date_in(str(r.get("description") or "")) or _url_date(u)})
    for u, d in pages.items():
        r = cands.get(u) or {}
        text = _page_text(d) or str(r.get("description") or "")
        if _page_links(d) and len(text) < 200:
            continue                                      # a listing page: its releases were followed
        ns = ER.namesake(f"{r.get('title', '')}. {text}", name)
        if ns and not _issuer_host(u, name, known):
            pack.tried.append(("corporate:rejected", u, f"about {ns}, not {name}"))
            continue
        when = (_date_in(d.get("date", "") if isinstance(d, dict) else "") or _date_in(text[:300]) or _url_date(u)
                or _date_in(str(r.get("date") or "")) or _date_in(str(r.get("description") or r.get("snippet") or "")))
        if not when:
            pack.tried.append(("corporate:rejected", u, "undated: an event with no date cannot be placed before or "
                                                       "after the balance sheet"))
            continue
        when = ER.page_date(text, when)                   # an old annual report or history page: the year it reports
        if not cutoff <= when <= until:
            pack.tried.append(("corporate:rejected", u, f"dated {when}, outside the last {window_days // 365} years"))
            continue
        heard = len(hosts_of.get(re.sub(r"\W+", " ", fold_title(str(r.get("title") or "")))[:60], ()))
        tier, pub = _corp_tier(u, name, known, heard), _host(u)
        label = f"{pub}, {when}: {u}"
        pack.keep_page(u, text, when, tier, "company release" if tier == 1 else "press", pub)
        if tier == 1:
            for g in read_guidance(text, u, pub, when, pack.currency):
                g.tier, g.via = 1, "corporate"
                pack.add(g)
        near = -9
        sents = list(_sentences(text))
        for i, sent in enumerate(sents):
            if ER.mentions(sent, name, forms, tuple(short)) or re.search(r"(?i)\b(the company|the group|the bank)\b", sent):
                near = i
            if (tier > 1 and i - near > 2) or (ns and fold_title(sent).startswith(fold_title(ns))):
                continue                                  # about someone else on that page
            sd = ER.event_date(sent, when)                # "inaugurated in 2009" on a 2026 page happened in 2009
            if not cutoff <= sd <= until:
                if _CORP_WORDS.search(sent):
                    pack.tried.append(("corporate:background", u, f"dated {sd} by its own words, before the window: "
                                                                 f"{sent[:120]}"))
                continue
            if _CORP_WORDS.search(sent):
                for e in ER.read_events(sent, name, label, sd):
                    # a sentence that names no country ("a 49% stake in X, based in <city>"): the country the page's
                    # title or the next sentences name, other than the company's home country
                    ctry = "" if e.get("country") else MK.country_in(
                        f"{r.get('title', '')}. " + " ".join(sents[i:i + 3]), pack.country)
                    pack.add(Fact("corporate_events", sent[:400], date=sd, url=u, publisher=pub, kind=e["type"],
                                  value=e.get("stake_after") or e.get("nci_bought") or e.get("amount_m")
                                  or e.get("consideration_m"), quote=sent[:400], tier=tier, via="corporate",
                                  country=ctry))
            drv = [d_.to_dict() for d_ in VD.read_text(sent, label)] + ER.read_drivers(sent)
            for x in drv:
                if all(x.get(k) is None for k in ("value", "share", "growth")):
                    continue
                pack.add(Fact("value_drivers", sent[:400], date=sd, url=u, publisher=pub,
                              kind=f"{x['group']}:{x['kind']}:{x['name']}", value=x.get("value", x.get("growth")),
                              unit=x.get("unit") or "", quote=sent[:400], tier=tier, via="corporate"))
    if not pack.get("corporate_events"):
        pack.gap("corporate_events", "no dated acquisition, stake change, disposal, joint venture, new plant, new debt, "
                                     "equity raise or buyback of the last 24 months found on the company's releases or "
                                     "the press")


_NEWS_LINK = re.compile(r"(?i)\b(news|newsroom|press|media|announcements?|releases?|disclosures?|stories)\b|"
                        r"/(?:news|newsroom|press|media|announcements?|press-releases?|media-cent(?:er|re))(?:[/-]|$)")


def newsroom(pack: Pack, src: Sources, known: set, skip: set = frozenset(), max_lists: int = 2) -> dict:
    """The company's own news, press or media pages: from its website's home page, the links whose words or address
    say news (same site), read directly; the listing pages are returned for their release links to be followed."""
    from . import ir_pages
    web = pack.website or (f"https://{sorted(known, key=len)[0]}/" if known else "")
    if not web:
        return {}
    home = f"https://{urllib.parse.urlparse(web if '://' in web else 'https://' + web).netloc}/"
    d = _try(pack, "corporate:newsroom", src.fetch, home)
    if not d:
        return {}
    dom = ir_pages.registrable(_host(home))
    cands = []
    for title, u in [(t, urllib.parse.urljoin(home, x)) for t, x in _link_pairs(d)]:
        pu = urllib.parse.urlparse(u)
        if not pu.scheme.startswith("http") or ir_pages.registrable(pu.netloc) != dom or u in skip or u in cands:
            continue
        if re.search(r"(?i)/ar/|arabic|\.pdf$", u):
            continue
        if _NEWS_LINK.search(f"{title} {urllib.parse.unquote(pu.path)}") and len(pu.path.strip("/").split("/")) <= 3:
            cands.append(u)
    out = {home: d}
    lists = cands[:max_lists]
    for u, dd in zip(lists, _fetch_all(pack, src, lists, "corporate:newsroom")):
        if dd:
            out[u] = dd
    return out


def fold_title(s: str) -> str:
    from . import event_reader as ER
    return ER.fold(s).strip()


def crosscheck_filing(pack: Pack, src: Sources, max_chars: int = 400_000):
    """The latest annual filing's notes on subsidiaries, associates and non-controlling interests set against the events
    found: each entity it names with an ownership percentage is recorded beside the event, and a stake that matches
    neither the stake before nor after is a gap the analyst checks. The filing is the pack's latest annual report, or
    the one the corporate search found."""
    from . import event_reader as ER
    evs = [f for f in pack.get("corporate_events") if f.kind != "filing_note"]
    docs = [{"url": f.url, "date": f.date or f.period, "annual": bool(re.search(r"(?i)10-K|20-F|annual|FY|full[- ]year",
                                                                               f"{f.kind} {f.period} {f.text}"))}
            for f in pack.get("filings") + pack.get("earnings_releases") if f.url.startswith(("http://", "https://"))]
    docs += [{"url": d["url"], "date": d["date"], "annual": True} for d in getattr(pack, "corp_docs", []) or []]
    if not evs or not docs:
        return
    doc = max(docs, key=lambda d: (d["annual"], d["date"] or ""))
    d = _try(pack, "corporate:filing", src.fetch, doc["url"])
    text = _page_text(d)[:max_chars]
    if not text:
        return
    seen = set()
    for f in sorted(evs, key=lambda f: -len(f.quote)):
        for e in ER.read_events(f.quote, pack.company, f.url, f.date):
            ent = str(e.get("entity") or "")
            if not ent or e["type"] in ("facility", "financing", "other") or ent.lower() in seen:
                continue
            seen.add(ent.lower())
            m = re.search(re.escape(ent[:40]) + r"[^%\n]{0,160}?(\d{1,3}(?:\.\d+)?)\s?%", text, re.I)
            if not m:
                continue
            pct = float(m.group(1)) / 100
            pack.add(Fact("corporate_events", f"The latest filing lists {ent} at {pct:.2%} ownership", date=doc["date"],
                          url=doc["url"], publisher=_host(doc["url"]), kind="filing_note", value=pct,
                          quote=text[max(0, m.start() - 40):m.end() + 40], tier=1, via="filing"))
            stakes = [e[k] for k in ("stake_before", "stake_after") if e.get(k) is not None]
            if stakes and all(abs(x - pct) > 0.005 for x in stakes):
                pack.gap("corporate_events", f"{ent}: the latest filing ({doc['date']}) shows {pct:.2%}, which matches "
                                             "neither the stake before nor after the event found; check the note")


def _year_key(date) -> int:
    """Newest year first; an undated finding (date "" or None) last. A bare `f.date and -int(...)` gave "" for an
    undated one, and comparing "" with an int crashed the whole research pack (Edita real-model run, Dec 2026)."""
    d = str(date or "")[:4]
    return -int(d) if d.isdigit() else 0


def corporate_answers(pack: Pack) -> dict:
    """What the research found, in the shape dcf_from_scanned's answers take:

    - corporate_events: one item per event (type and entity) as corporate_events.clean reads it, figures merged from
      every sentence that states it, dated by the first report, sourced to the best page (the company's own release,
      then a wire or a corroborated report) with the others named and the filing's ownership figure when found;
    - value_drivers: one item per driver, the company's own words first, each checked by value_drivers.clean."""
    from . import event_reader as ER
    from . import value_drivers as VD
    out: dict = {}
    groups_: list = []                                  # [[(event, fact)]]: one list per event, every report of it
    for f in sorted(pack.get("corporate_events"), key=lambda f: (f.tier, f.date)):
        if f.kind == "filing_note" or not f.date or not f.url:
            continue
        for e in ER.read_events(f.quote, pack.company, f.url, f.date):
            if f.country and not e.get("country") and e["type"] in ("associate", "joint_venture", "subsidiary",
                                                                     "acquisition", "facility"):
                e["country"] = f.country
            g = next((g for g in groups_ if any(ER.same_entity(e, x) for x, _ in g)), None)
            if g is None:
                groups_.append([(e, f)])
            else:
                g.append((e, f))
    notes = {ER.fold(f.text.removeprefix("The latest filing lists ").rsplit(" at ", 1)[0]): f
             for f in pack.get("corporate_events") if f.kind == "filing_note"}
    events = []
    for hits in groups_:
        ent = ER.fold(hits[0][0]["entity"])[:40]
        best = min((f for _, f in hits), key=lambda f: (f.tier, str(f.date or "")))
        first = min(str(f.date or "") for _, f in hits)
        item: dict = {}
        for e, f in sorted(hits, key=lambda h: (h[1].url != best.url, h[1].tier, str(h[1].date or ""))):
            for k, v in e.items():
                if k not in ("source", "date") and v not in (None, "") and k not in item:
                    item[k] = v
        others = list(dict.fromkeys(f"{f.publisher} {f.date}" for _, f in hits if f.url != best.url))[:3]
        filed = next((n for k, n in notes.items() if ent and ent in k), None)
        src = (f"{best.publisher} ({best.url}), {best.date}" + (f"; also reported by {', '.join(others)}" if others else "")
               + (f"; the latest filing{f' ({filed.date})' if filed.date else ''} lists {item['entity']} at "
                  f"{filed.value:.2%}" if filed else ""))
        item.update(date=first if best.tier > 1 else best.date, source=src[:300])
        events.append(item)
    if events:
        out["corporate_events"] = sorted(events, key=lambda e: str(e.get("date") or ""))
    groups: dict = {}
    seen = set()
    pool = [f for sec in ("value_drivers", "guidance", "earnings_releases", "transcripts", "news")
            for f in pack.get(sec) if f.quote and f.url]
    for f in sorted(pool, key=lambda f: (f.tier, "" if f.section == "value_drivers" else "~", _year_key(f.date))):
        label = f"{f.publisher or _host(f.url)}, {f.date}: {f.url}"
        for x in [d_.to_dict() for d_ in VD.read_text(f.quote, label)] + ER.read_drivers(f.quote):
            key = (x["group"], x["kind"], x["name"])
            if key in seen or all(x.get(k) is None for k in ("value", "share", "growth")):
                continue
            item = {"name": x["name"], "kind": x["kind"], "unit": x.get("unit") or "", "source": label[:300],
                    "quote": f.quote[:400]}
            for k_ in ("value", "share", "growth", "fx_linked"):
                if x.get(k_) is not None:
                    item[k_] = x[k_]
            ok, _why = VD.clean({x["group"]: [item]})
            if ok:
                seen.add(key)
                groups.setdefault(x["group"], []).append(item)
    if groups:
        out["value_drivers"] = groups
    return out


def collect_market(pack: Pack, src: Sources, today: dt.date, max_pages: int = 6):
    """Third-party market size and growth for the company's industry (the top-down view of the DCF's market gate)."""
    ind = pack.industry
    if not ind:
        pack.gap("market", "industry unknown: pass industry, or the SEC industry description was not read")
        return
    ind_q = re.sub(r"^(Services|Retail|Wholesale)-", "", ind)
    qs = [f"{ind_q} market size CAGR forecast {today.year}-{today.year + 5}", f"{ind_q} industry growth forecast {today.year + 1}",
          f"{pack.search_name} {ind_q} market growth rate"]
    urls = []
    for q in qs:
        for r in _try(pack, f"search:{q[:30]}", src.search, q, 8) or []:
            u = r.get("url", "")
            if u and u not in urls:
                urls.append(u)
            for f in read_market(f"{r.get('title', '')}. {r.get('description', '')}", u, _host(u), _iso_date(r.get("description", "")), ind_q):
                pack.add(f)
    urls = urls[:max_pages]
    for u, d in zip(urls, _fetch_all(pack, src, urls, "market:read")):
        if not d:
            continue
        text = d.get("text", "") if isinstance(d, dict) else str(d)
        when = _iso_date(d.get("date", "") if isinstance(d, dict) else "") or _iso_date(text[:400])
        for f in read_market(text, u, _host(u), when, ind_q)[:4]:
            pack.add(f)
    if not [f for f in pack.get("market") if f.kind == "cagr"]:
        pack.gap("market", f"no market growth rate for '{ind_q}' read on free pages; the DCF's top-down view is then missing, say so")


def collect_vendor(pack: Pack, src: Sources):
    """Licensed data first when a connector answers: estimates (consensus, targets) as rows with the vendor's own label."""
    if not src.vendor or not pack.ticker:
        return False
    ok = False
    for kind in ("estimates",):
        res = _try(pack, f"vendor:{kind}", src.vendor, kind, pack.ticker)
        if not res:
            continue
        label = getattr(res, "source", "") or "vendor"
        when = getattr(res, "retrieved", "") or ""
        for d in getattr(res, "rows", []) or []:
            name = str(getattr(d, "name", "")).lower()
            v = getattr(d, "value", None)
            if not isinstance(v, (int, float)):
                continue
            per, as_of = getattr(d, "period", ""), getattr(d, "as_of", "") or when
            if "target" in name:
                sect, kd = "price_targets", ("low" if "low" in name else "high" if "high" in name else "mean" if "mean" in name or "avg" in name else "median")
                f = Fact(sect, f"{label}: {name}", date=as_of, url="vendor:" + label, publisher=label, kind=kd, value=float(v),
                         unit="per_share", currency=pack.currency, broker=f"consensus ({kd})", tier=1, via="vendor", quote=f"{name}={v}")
            else:
                key = next((k for k in METRIC_WORDS if k.replace("_", " ") in name or k in name), "")
                if not key:
                    continue
                f = Fact("consensus", f"{label}: {name} {per}", date=as_of, url="vendor:" + label, publisher=label, kind=key,
                         value=float(v), unit=getattr(d, "unit", "") or "m", period=per, tier=1, via="vendor", quote=f"{name}={v}")
            ok = pack.add(f) or ok
        txt = getattr(res, "text", "")
        if txt and not getattr(res, "rows", None):
            for f in read_consensus(txt, "vendor:" + label, label, when, pack.currency):
                f.tier = 1
                ok = pack.add(f) or ok
    return ok


def collect_model_guidance(pack: Pack, src: Sources):
    """Second reader for guidance under the same quote rule: the model reads the earnings text the patterns left."""
    if not src.client:
        return
    from . import guidance as G
    from .records import SourceRef
    for f in (pack.get("earnings_releases")[:2]):
        if not f.url or f.url.startswith("vendor:"):
            continue
        d = _try(pack, "model:read", src.fetch, f.url)
        text = d.get("text", "") if isinstance(d, dict) else str(d or "")
        figs = _try(pack, "model:guidance", G.guidance_from_text, text, src.client,
                    SourceRef("issuer_ir", url=f.url, as_of=f.date or dt.date.today().isoformat()), src.models) or []
        for key, fig in figs:
            v = fig.value
            if not isinstance(v, (int, float)):
                continue
            pack.add(Fact("guidance", fig.note[:200], date=f.date, url=f.url, publisher=_host(f.url), kind=key or "other",
                          value=float(v), unit=fig.unit, quote=fig.note[:300], tier=1, via="model"))


# ------------------------------------------------------------------------------------- growth-driver checklist
def _ck_model(pack: Pack, src: Sources):
    """The model the checklist may ask (the local names, the English gloss): its own when the caller gave one, so that
    asking it never also switches on the model's reading of the releases."""
    own = getattr(pack, "_ck_model", None)
    return own if own and own[0] else (src.client, src.models)


def collect_checklist(pack: Pack, src: Sources, today: dt.date, max_pages: int = 8):
    """The checklist's own searches (growth_checklist.plan: every item, in English and the market's languages), run
    beside the other collectors, and the best pages they find read for their sentences. The checklist itself is built
    by finish_checklist once every collector has kept what it found."""
    from . import growth_checklist as GC
    langs = MK.market(pack.country)["langs"]
    local = {}
    client, models = _ck_model(pack, src)
    if client and langs:
        local = GC.confirm_local(pack, src, GC.local_names(pack, client, models, langs))
    queries = GC.plan(pack, local)
    raw = GC.search(pack, src, queries)
    pack.tried.append(("checklist", "", f"{len(queries)} queries, {len(raw)} results"))
    # the pages worth reading: on the company's own site first, then a page several items' results point to
    score: dict = {}
    for r in raw:
        u = str(r.get("url") or "")
        if not u or u in pack.pages or crowd_page(u) or other_listing(u, pack.ticker, pack.country) or \
                re.search(r"(?i)news\.google\.com|\.pdf$|facebook\.com|linkedin\.com|x\.com/|twitter\.com", u):
            continue
        blob = f"{r.get('title', '')} {r.get('description', '')}"
        if not GC.items_of(blob, r.get("_lang") or "en"):
            continue
        score[u] = score.get(u, 0) + 1 + 2 * _issuer_host(u, pack.search_name, pack.issuer_hosts | _known_issuer_hosts(pack))
    urls = sorted(score, key=lambda u: -score[u])[:max_pages]
    for u, d in zip(urls, _fetch_all(pack, src, urls, "checklist:read")):
        if d:
            text = _page_text(d)
            pack.keep_page(u, text, _date_in(d.get("date", "") if isinstance(d, dict) else "") or _date_in(text[:300])
                           or _url_date(u), 1 if _issuer_host(u, pack.search_name, pack.issuer_hosts) else 3,
                           "checklist search", _host(u))
    pack._ck = {"queries": queries, "raw": raw, "local": local}


def finish_checklist(pack: Pack, src: Sources, today: dt.date, more: bool = True):
    """The checklist from everything kept, then a second wave by the names of the subsidiaries and partners it found
    (when time is left), then English for the local-language findings when a model is given."""
    from . import growth_checklist as GC
    ck0 = getattr(pack, "_ck", None) or {"queries": GC.plan(pack), "raw": [], "local": {}}
    queries, raw, local = ck0["queries"], list(ck0["raw"]), ck0["local"]
    ck = GC.build(pack, raw, today, pages=pack.pages, queries=queries, local_names=local)
    ents = GC.entities(pack, [f for it in ck["items"] if it["key"] in ("ownership", "ventures", "financing")
                              for f in it["findings"]])
    if ents and more:
        q2 = [q for q in GC.plan(pack, local, ents) if q not in queries]
        raw += GC.search(pack, src, q2)
        queries = queries + q2
    ck = GC.build(pack, raw, today, pages=pack.pages, queries=queries, entities=ents, local_names=local)
    client, models = _ck_model(pack, src)
    if client:
        _try(pack, "checklist:gloss", GC.gloss, pack, ck, client, models)
    pack.checklist = ck
    missing = [it["label"] for it in ck["items"] if not it["findings"]]
    if missing:
        pack.gap("checklist", "searched, not found: " + "; ".join(missing))


# ------------------------------------------------------------------------------------------------------- build
def build(company: str, ticker: str = "", country: str = "", currency: str = "", *, industry: str = "", days: int = 270, year: int | None = None,
          sources: Sources | None = None, today: dt.date | None = None, deadline_s: float = 150.0, vendor=None,
          client=None, models=None, checklist_client=None, checklist_models=None) -> Pack:
    """Collect the whole pack. Every collector runs under its own guard; a source that fails becomes a gap, never an
    exception. Order: licensed vendor, SEC (US), then issuer and exchange pages, news, analysts, transcripts and market
    reports side by side, then the model's reading of the releases."""
    today = today or dt.date.today()
    src = sources or Sources(vendor=vendor, client=client, models=models)
    pack = Pack(company=company, ticker=ticker, country=country, currency=currency, built=today.isoformat(), industry=industry)
    pack._ck_model = (checklist_client, checklist_models)
    t0 = time.time()
    try:                                       # never past the turn's research budget (MH_RESEARCH_TURN_S)
        deadline_s = min(deadline_s, max(10.0, float(os.environ.get("MH_RESEARCH_TURN_S") or 1e9) - 15.0))
    except ValueError:
        pass

    def left() -> bool:
        return time.time() - t0 < deadline_s

    us = (country or "US").upper() in ("US", "USA", "UNITED STATES", "")
    _try(pack, "vendor", collect_vendor, pack, src)
    if us and ticker:
        _try(pack, "sec", collect_sec, pack, src, days, today)
    # the issuer's pages, news, brokers, calls and market reports do not depend on each other: read them side by side
    # (Oriental Weavers, Dec 2026: 42.6 s + 47.5 s + ... one after another came to ~92 s)
    jobs = []
    if not us or not pack.get("filings"):
        jobs.append(("issuer", collect_issuer, (pack, src, year, today)))
    jobs += [("news", collect_news, (pack, src, days, today)), ("analysts", collect_analysts, (pack, src, today)),
             ("transcripts", collect_transcripts, (pack, src, today)), ("market", collect_market, (pack, src, today)),
             ("corporate", collect_corporate, (pack, src, today)), ("checklist", collect_checklist, (pack, src, today))]
    if left():
        from concurrent.futures import ThreadPoolExecutor, wait
        ex = ThreadPoolExecutor(max_workers=len(jobs))
        futs = {ex.submit(_try, pack, n, fn, *a): n for n, fn, a in jobs}
        _done, late = wait(futs, timeout=max(1.0, deadline_s - (time.time() - t0)))
        for f in late:
            pack.tried.append((futs[f], "", f"still running at the {deadline_s:g} s deadline; its findings so far are kept"))
        ex.shutdown(wait=False, cancel_futures=True)
    if left():
        _try(pack, "corporate_filing", crosscheck_filing, pack, src)
    if left():
        _try(pack, "model_guidance", collect_model_guidance, pack, src)
    # always built (its reading is fast); the second search wave by the names found only when time is left
    _try(pack, "checklist:build", finish_checklist, pack, src, today, deadline_s - (time.time() - t0) > 12)
    if not pack.get("guidance"):
        pack.gap("guidance", "no management guidance read from the latest releases, presentations or calls; "
                             "the year-1 anchor is then history plus the stated drivers, and the Summary must say so")
    for s in ("earnings_releases",):
        if not pack.get(s):
            pack.gap(s, "no earnings release found on SEC, the issuer's investor pages or the exchange")
    return pack


def run(company: str, ticker: str = "", country: str = "", out_dir: str = "", **kw) -> dict:
    """The tool's body: build, save, and return what the builder needs (paths, gate, anchors, ready-made DCF arguments)."""
    pack = build(company, ticker=ticker, country=country, **kw)
    paths = pack.save(out_dir) if out_dir else {}
    t = pack.analyst_targets()
    args = {}
    if t["n"]:
        args = {"consensus_target": t["median"], "consensus_date": t["newest"],
                "consensus_source": f"median of {t['n']} broker targets in the research pack (low {t['low']:g}, high {t['high']:g})"}
    from . import terminal_rule as TR               # a reference for the modeller's terminal growth (owner, 15 Dec 2026)
    tg = TR.rule(kw.get("currency") or "", country)
    args.update({"terminal_growth_reference": tg["value"], "terminal_growth_market": tg["market"],
                 "terminal_growth_reference_basis": tg["reason"]})
    mv = pack.market_view()
    answers = {**(mv["answers"] or {}), **corporate_answers(pack)}
    if (pack.checklist or {}).get("items"):              # the build lays it beside the model (Growth drivers tab)
        from . import growth_checklist as GC
        answers["growth_checklist"] = GC.compact(pack.checklist)
    return {"paths": paths, "gate": pack.gate_message(), "coverage": pack.coverage(), "brief": pack.brief(),
            "checklist": pack.checklist,
            "dcf_args": args, "answers": answers or None, "market_views": mv["views"], "market_why": mv["why"], "football_rows": pack.football_rows(), "gaps": pack.gaps}
