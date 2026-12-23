"""What management says it will do, and what brokers say the shares are worth: read from documents, never invented.

Guidance (management's own forward-looking numbers: growth, margin, capex, capacity) comes from the company's annual
report and investor presentations. Broker targets come from the press. Both go through the same discipline:

    1. only sentences that look forward and carry a number are sent to the model (cheap, and nothing else to invent
       from);
    2. the model returns each figure with the exact words it came from;
    3. a figure is kept only when that quote is found word for word in the document and the number is in the quote.

Guidance becomes evidence on the assumption it concerns (revenue growth, EBITDA margin, capex), with the quote, so the
analyst and the reviewer can cite it and the guard rails accept a forecast that follows it. It never sets a value by
itself: management's plan is a claim to weigh, not a fact. Broker targets are a cross-check only (the registry's rule:
consensus is given by the user or not used); they are reported beside the value and never enter the model.

    figs = guidance_from_text(text, client, source)           # [(assumption key or "", Figure)]
    attach(aset, figs)
    targets = broker_targets("Oriental Weavers", client)       # [{broker, target, currency, date, url, quote, rating}]
"""
from __future__ import annotations

import datetime as dt
import json
import re
import statistics

from .records import Confidence, Figure, Severity, SourceRef
from meshpool_harness.core import reply as RP

FORWARD = re.compile(r"(?i)\b(expects?|expected|expecting|targets?|targeting|plans?|planned|planning|guidance|outlook|"
                     r"forecasts?|aims?|intends?|budget(ed)?|capacity|expansion|will (reach|grow|increase|invest|add|"
                     r"rise)|going forward|next year|over the next|by 20\d\d)\b|نتوقع|يتوقع|نستهدف|"
                     r"المستهدف|خطة|توسع|الطاقة الإنتاجية|العام المقبل")
TARGET = re.compile(r"(?i)target price|price target|fair value|valuation of|upside|السعر المستهدف|القيمة العادلة")
NUMBER = re.compile(r"\d")
METRIC_KEYS = {"revenue_growth": "revenue_growth", "revenue": "revenue_growth", "ebitda_margin": "ebitda_margin",
               "capex_pct_revenue": "capex_pct_revenue", "capex": "", "volume_growth": "revenue_growth",
               "capacity": "", "other": ""}
MAX_CHARS = 9000

GUIDANCE_SYSTEM = """You read a company's own documents for management guidance: forward-looking numbers management
states for the coming years (revenue or volume growth, EBITDA or operating margin, capex, capacity additions). Ignore
historical results. For each, copy the exact words it comes from. Return ONLY JSON:
{"items": [{"metric": "revenue_growth" | "revenue" | "volume_growth" | "ebitda_margin" | "capex_pct_revenue" |
            "capex" | "capacity" | "other", "value": number (percentages as decimals, 0.15 for 15%; amounts in full
            currency units, 29000000000 for 29 billion), "unit": "pct" | "amount",
            "period": "FY2026" or "2026-2028" or "", "quote": "the exact words from the text"}]}
Use "revenue" for a revenue level and "revenue_growth" only for a growth rate. Return {"items": []} when there is
no guidance."""

TARGET_SYSTEM = """You read news articles for sell-side target prices or fair values for one company's shares. For each,
give the broker, the target per share, the currency, the date stated and the exact words it comes from. Ignore
targets for other companies and index levels. Return ONLY JSON:
{"items": [{"broker": str, "target": number, "currency": str, "date": "YYYY-MM-DD" or "", "quote": "exact words"}]}"""


SCALES = ((r"\b(bn|billion|مليار)", 1e9), (r"\b(mn|m|million|مليون)\b", 1e6), (r"\b(k|thousand|ألف)\b", 1e3))


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "")).strip().lower()


def candidates(text: str, pattern=FORWARD, limit: int = MAX_CHARS) -> str:
    """The sentences worth sending: forward-looking (or about a target) and carrying a number."""
    parts = re.split(r"(?<=[.!?؟])\s+|\n+", text or "")
    out, seen, size = [], set(), 0
    for p in parts:
        p = p.strip()
        if not 25 <= len(p) <= 500 or not NUMBER.search(p) or not pattern.search(p):
            continue
        k = _norm(p)
        if k in seen:
            continue
        seen.add(k)
        out.append(p)
        size += len(p) + 1
        if size >= limit:
            break
    return "\n".join(out)


def _numbers(s: str) -> list:
    return [float(x.replace(",", "")) for x in re.findall(r"\d[\d,]*\.?\d*", s or "") if x.replace(",", "")]


def verified(item: dict, text: str, pct: bool = True) -> bool:
    """The quote is in the document word for word, and the value is one of the numbers in the quote."""
    q = _norm(item.get("quote", ""))
    v = item.get("value", item.get("target"))
    if len(q) < 12 or not isinstance(v, (int, float)) or isinstance(v, bool) or q not in _norm(text):
        return False
    if pct and item.get("unit", "pct") == "pct":
        want = [v, v * 100]
    else:                                          # an amount may be written with its scale: "EGP29 billion"
        want = [v] + [v / m for w_, m in SCALES if re.search(w_, q)]
    return any(abs(n - w) <= max(0.05, abs(w) * 0.005) for n in _numbers(item["quote"]) for w in want)


def _ask_json(client, system: str, user: str, task: str, models=None):
    """The model's JSON reply as a dict, or None when every model refused or failed."""
    if client is None or not user.strip():
        return {}
    from .review import _models
    for m in models or _models():
        try:
            r = client.chat(model=m, messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
                            max_tokens=1500, temperature=0.0, task_id=task,
                            extra={"response_format": {"type": "json_object"}})
            d = RP.read(r, {"items": [{"quote": RP.TEXT, "metric": RP.TEXT, "period": RP.TEXT, "region": RP.TEXT}],
                            "total": {"quote": RP.TEXT}})
            if d is not None:
                return d
        except Exception:  # noqa: BLE001 - the next model, then None
            continue
    return None


def _ask(client, system: str, user: str, task: str, models=None):
    """The model's items, [] when it found none, None when every model refused or failed (so the caller can split)."""
    d = _ask_json(client, system, user, task, models)
    if d is None:
        return None
    return [i for i in d.get("items") or [] if isinstance(i, dict)]


MAX_CALLS = 12
PEOPLE = re.compile(r"(?i),[^,]{0,120}\b(chaired|founded|led|owned|run|controlled) by\b[^,]{0,80},|"
                    r",[^,]{0,60}\b(chairman|chairwoman|chair|chief executive|ceo|founder|tycoon|billionaire)\b[^,]{0,80},")


def _ask_split(client, system: str, text: str, task: str, models=None, prefix: str = "") -> list:
    """Ask once; when the request is refused (a gateway can reject one sentence, for instance one naming a person),
    ask again in smaller chunks so only the refused sentences are lost. At most MAX_CALLS calls."""
    calls = [0]

    def go(lines):
        if not lines or calls[0] >= MAX_CALLS:
            return []
        calls[0] += 1
        got = _ask(client, system, prefix + "\n".join(lines), task, models)
        if got is not None:
            return got
        if len(lines) == 1:                        # last try: without clauses that name people
            bare = PEOPLE.sub(",", lines[0])
            if bare != lines[0] and calls[0] < MAX_CALLS:
                calls[0] += 1
                return _ask(client, system, prefix + bare, task, models) or []
            return []
        mid = len(lines) // 2
        return go(lines[:mid]) + go(lines[mid:])
    return go([x for x in text.split("\n") if x.strip()])


def guidance_from_text(text: str, client, source: SourceRef, models=None) -> list:
    """[(assumption key or '', Figure)] for each verified guidance figure in the document's text."""
    cand = candidates(text)
    out = []
    for it in _ask_split(client, GUIDANCE_SYSTEM, cand, "valuation-guidance", models):
        if not verified(it, cand):
            continue
        metric = str(it.get("metric") or "other")
        unit = "pct" if it.get("unit", "pct") == "pct" else "num"
        per = f" ({it['period']})" if it.get("period") else ""
        out.append((METRIC_KEYS.get(metric, ""),
                    Figure(value=float(it["value"]), unit=unit, source=source, confidence=Confidence.MEDIUM,
                           retrieved=dt.date.today().isoformat(),
                           note=f"management guidance, {metric.replace('_', ' ')}{per}: “{it['quote'].strip()}”")))
    return out


def guidance_from_file(path: str, client, source: SourceRef, models=None) -> list:
    from meshpool_harness import docread
    try:
        text = docread.extract(str(path), max_chars=400_000)
    except Exception:  # noqa: BLE001 - an unreadable document gives no guidance
        return []
    return guidance_from_text(text if isinstance(text, str) else str(text), client, source, models)


def attach(aset, figs: list, base_revenue: float | None = None) -> list:
    """Put each guidance figure on the assumption it concerns (as evidence the analyst and reviewer can cite), and the
    rest in the set's checks. A revenue target (a level) becomes the growth it implies over base_revenue, the last
    reported revenue in full currency units. Returns what was attached, for the audit trail."""
    from dataclasses import replace as _rep
    rows = []
    out = []
    for key, f in figs:
        if key == "revenue_growth" and f.unit == "num":
            if not base_revenue or base_revenue <= 0:
                out.append(("", f))
                continue
            g = f.value / base_revenue - 1
            f = _rep(f, value=round(g, 6), unit="pct",
                     note=f"{f.note}; implied growth {g:.1%} over the last reported revenue ({base_revenue:,.0f})")
        out.append((key, f))
    for key, f in out:
        a = aset.get(key) if key else None
        if a is not None and a.status.value != "missing":
            if f not in a.evidence:
                a.evidence.append(f)
            first = a.path[0] if a.path else None
            if isinstance(first, (int, float)) and f.unit == "pct":
                a.flag("guidance", Severity.INFO, f"Management guides {f.value:.1%} ({f.note.split(':', 1)[0]}); "
                                                  f"the forecast starts at {first:.1%}.")
        rows.append({"key": key, "value": f.value, "unit": f.unit, "note": f.note, "url": f.source.url})
    if rows:
        aset.checks["guidance"] = rows
    return rows


# ---------------------------------------------------------------------------------------------- broker targets
def broker_targets(company: str, client, ticker: str = "", search=None, fetch=None, today: dt.date | None = None,
                   max_pages: int = 6, max_age_days: int = 180, models=None, country: str = "") -> list:
    """Target prices for the company from the press, each verified against the article and rated (rating.py). The
    ticker is searched exchange-qualified (EGX:CICH, CICH.CA), and a page for another listing is never read: CI
    Capital's bare "CI" brought Cigna's 325-390 targets for an EGP 10 stock."""
    from . import registry as _reg
    from .fetchers import page_date
    from .research_pack import listing, other_listing
    reg = _reg.load()
    today = today or dt.date.today()
    if search is None or fetch is None:
        from meshpool_harness import web
        search = search or (lambda q, n=8: web.search(q, n=n))
        fetch = fetch or web.fetch
    forms = listing(ticker, country)[2]
    qs = [f"{company} target price", f"{company} fair value per share broker"] + \
        [f'"{f_}" target price' for f_ in forms[:2]] + [f"{company} السعر المستهدف"]
    urls = []
    for q in qs:
        try:
            for r in search(q, n=8):
                u = r.get("url") if isinstance(r, dict) else str(r)
                if u and u not in urls and not reg.is_blocked(u) and not other_listing(u, ticker, country):
                    urls.append(u)
        except Exception:  # noqa: BLE001
            continue
    out, seen = [], set()
    for u in urls[: max_pages * 2]:
        try:
            d = fetch(u)
        except Exception:  # noqa: BLE001
            continue
        text = d.get("text") if isinstance(d, dict) else str(d)
        cand = candidates(text or "", TARGET)
        if not cand:
            continue
        rating = reg.rate(u, text=text or "")
        if rating.max_confidence == Confidence.NONE:
            continue
        when = page_date(text or "", d.get("date", "") if isinstance(d, dict) else "")
        who = company + (f" ({', '.join(forms)})" if forms else "")
        for it in _ask_split(client, TARGET_SYSTEM, cand, "valuation-targets", models, prefix=f"Company: {who}\n\n"):
            if not verified(it, cand, pct=False):
                continue
            date = it.get("date") or when
            try:
                age = (today - dt.date.fromisoformat(date)).days if date else None
            except ValueError:
                age = None
            if age is not None and age > max_age_days:
                continue
            k = (_norm(str(it.get("broker"))), round(float(it["target"]), 2))
            if k in seen:
                continue
            seen.add(k)
            out.append({"broker": str(it.get("broker") or "unnamed"), "target": float(it["target"]),
                        "currency": str(it.get("currency") or ""), "date": date or "", "url": u,
                        "quote": it["quote"].strip(), "rating": rating.summary()})
        if len(out) >= 8:
            break
    return out


def targets_summary(targets: list, cur: str = "") -> str:
    if not targets:
        return ""
    xs = [t["target"] for t in targets]
    med = statistics.median(xs)
    names = ", ".join(f"{t['broker']} {t['target']:,.2f}" + (f" ({t['date']})" if t["date"] else "") for t in targets[:4])
    return (f"Broker targets found in the press (a cross-check, not used in the model): median {med:,.2f} {cur} from "
            f"{len(xs)} ({names}).")
