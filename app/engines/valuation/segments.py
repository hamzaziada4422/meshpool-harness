"""Where the revenue is earned, read from the segment note of the annual report.

IFRS 8 (EAS 41 in Egypt) asks for revenue by geographic area; Egyptian exporters also split local and export sales.
The split weights the country risk premium (derive._weighted_crp). Same discipline as the guidance reader:

    1. only the passages around geographic and segment words, with numbers, are sent to the model;
    2. the model returns each region's revenue with the exact words (or table row) it came from;
    3. an amount is kept only when its quote is in the document word for word and the amount is in the quote;
       a total, when given, must also be in the document, and the parts are checked against it.

    got = from_file("annual report.pdf", client)     # {"mix": {region: share}, "year", "figures", "checks"} or None
"""
from __future__ import annotations

import datetime as dt
import re

from . import guidance as GD
from .records import Confidence, Figure, SourceRef

SEG = re.compile(r"(?i)geograph|segment|by region|regional|by market|export|local sales|domestic sales|revenue by|"
                 r"sales by|جغراف|القطاع|قطاعات|تصدير|صادرات|مبيعات محلية|المبيعات المحلية")
TOTAL = re.compile(r"(?i)\btotal\b|إجمالي|اجمالي|الإجمالي|المجموع")
WINDOW = 1200
MAX_CHARS = 10000
TOLERANCE = 0.03                  # the parts must add to the stated total within 3%

SYSTEM = """You read passages of a company's annual report for its revenue (sales) split by geography: countries,
regions, or local versus export sales. Take the most recent financial year only. Do not take assets, profit, volumes
or segment results, and do not list a total as an item. Items must not overlap (no region inside another listed one).
For each item give either the amount as printed or its share of TOTAL revenue (0.32 for 32%); a share of a sub-total
(say 20% of international revenue) is not a share of total revenue: leave it out. Give each region's name in English
and copy the exact words or table row it comes from. Return ONLY JSON:
{"year": 2025, "items": [{"region": "Egypt", "amount": number or null, "share": number or null,
                          "quote": "exact words with the number"}],
 "total": {"amount": number, "quote": "exact words"} or null}
Return {"items": []} when the passages hold no geographic revenue split."""
REGION_WORDS = re.compile(r"(?i)egypt|europe|america|\bus\b|usa|gulf|gcc|middle east|africa|asia|local|domestic|export|"
                          r"international|region|countr|مصر|أوروبا|أمريكا|الخليج|محلي|تصدير")


def passages(text: str, limit: int = MAX_CHARS) -> str:
    """The windows around geographic and segment words, richest first (numbers and region words), at most `limit`
    characters, put back in document order."""
    spans = []
    for m in SEG.finditer(text or ""):
        a, b = max(0, m.start() - WINDOW // 3), min(len(text), m.end() + WINDOW)
        if spans and a <= spans[-1][1]:
            spans[-1] = (spans[-1][0], max(spans[-1][1], b))
        else:
            spans.append((a, b))
    scored = []
    for a, b in spans:
        w = text[a:b]
        nums = len(re.findall(r"\d[\d,.]*\s*%|\d[\d,]{2,}", w))
        if nums >= 2:
            scored.append((nums + 2 * len(REGION_WORDS.findall(w)), a, b))
    keep, size = [], 0
    for _, a, b in sorted(scored, reverse=True):
        if size >= limit:
            break
        keep.append((a, b))
        size += b - a
    return "\n...\n".join(text[a:b].strip() for a, b in sorted(keep))[:limit]


def from_text(text: str, client, source: SourceRef, revenue: float | None = None, models=None) -> dict | None:
    """The verified split, or None when there is none to trust. revenue: the statements' revenue for the year, in the
    same units as the report, to check the parts against."""
    cand = passages(text)
    if not cand:
        return None
    total, year = None, None
    d = GD._ask_json(client, SYSTEM, cand, "valuation-segments", models)
    got = (d or {}).get("items") if d is not None else GD._ask_split(client, SYSTEM, cand, "valuation-segments",
                                                                      models)  # refused: the passages in halves
    t = (d or {}).get("total")
    if isinstance(t, dict) and GD.verified({"value": t.get("amount"), "quote": t.get("quote", ""), "unit": "amount"},
                                           cand, pct=False):
        total = float(t["amount"])
    if isinstance((d or {}).get("year"), int):
        year = d["year"]
    amounts, shares = [], []
    for it in got or []:
        if not isinstance(it, dict) or TOTAL.search(str(it.get("region", ""))):
            continue
        name, q = str(it.get("region") or "").strip(), str(it.get("quote") or "")
        am, sh = it.get("amount"), it.get("share")
        if isinstance(am, (int, float)) and am > 0 and GD.verified({"value": am, "quote": q, "unit": "amount"}, cand,
                                                                   pct=False):
            amounts.append((name, float(am), q.strip()))
        elif isinstance(sh, (int, float)) and 0 < sh < 1 and GD.verified({"value": sh, "quote": q, "unit": "pct"},
                                                                         cand):
            shares.append((name, float(sh), q.strip()))
    base = total or (sum(v for _, v, _ in amounts) if amounts and not shares else None)
    parts = [(n, v / base, f"{v:,.0f} of {base:,.0f}", q) for n, v, q in amounts] if base else []
    parts += [(n, v, f"{v:.0%} of revenue", q) for n, v, q in shares]
    if not parts or (len(parts) < 2 and not total and not shares):
        return None
    s = sum(x for _, x, _, _ in parts)
    checks = {"parts_share": round(s, 6), "parts_sum": sum(v for _, v, _ in amounts) if amounts else None}
    if total:
        checks["total"] = total
    if s > 1 + TOLERANCE:
        return None                              # the parts overshoot: overlapping regions, or two years mixed
    if s < 1 - TOLERANCE:
        from .fetchers import region_of
        if all(region_of(n) == "Global" for n, _, _, _ in parts):   # only exports given: the rest is sold at home
            parts.append(("Local", 1 - s, "the rest of revenue, sold at home (the note gives only exports)", ""))
        else:
            parts.append(("Unallocated", 1 - s, "the rest of revenue, not split by the note", ""))
    if revenue and revenue > 0 and (total or checks["parts_sum"]):
        checks["revenue"] = revenue
        checks["gap_to_revenue"] = abs((total or checks["parts_sum"]) - revenue) / revenue
    figs, mix = [], {}
    for name, x, how, q in parts:
        mix[name] = mix.get(name, 0.0) + x
        figs.append(Figure(value=round(x, 6), unit="pct", source=source, confidence=Confidence.MEDIUM,
                           retrieved=dt.date.today().isoformat(),
                           note=f"share of revenue earned in {name}: {how}" + (f" (segment note: \u201c{q}\u201d)" if q
                                                                             else "")))
    return {"mix": mix, "year": year, "figures": figs, "checks": checks, "total": total}


def pages_text(pages) -> str:
    """The text of pages the statement reader already read (scanread.PageData: scanned statements and up to twenty
    notes pages), tables as one line per row: 'label value value'."""
    out = []
    for pg in sorted(pages or [], key=lambda x: getattr(x, "index", 0)):
        lines = [f"[page {getattr(pg, 'index', 0) + 1}] {getattr(pg, 'title', '') or ''}".strip()]
        if getattr(pg, "text", ""):
            lines.append(pg.text)
        for r in getattr(pg, "rows", []) or []:
            vals = [getattr(c, "pick", "") or "" for c in getattr(r, "cells", [])]
            lines.append(" ".join([getattr(r, "label", "") or ""] + [v for v in vals if v]).strip())
        out.append("\n".join(x for x in lines if x))
    return "\n".join(out)


def from_file(path: str, client, source: SourceRef, revenue: float | None = None, models=None,
              pages=None) -> dict | None:
    """The verified split from the document: its text layer (no new OCR pass) and the pages the statement reader
    already read, scanned notes included, so a scanned report is covered without reading it twice."""
    from meshpool_harness import docread
    try:
        text = docread.extract(str(path), max_chars=600_000, ocr="never")
    except Exception:  # noqa: BLE001 - no text layer: the read pages may still hold the note
        text = ""
    text = (text if isinstance(text, str) else str(text)) + "\n" + pages_text(pages)
    return from_text(text, client, source, revenue, models)
