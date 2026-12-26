"""The words and figures of a deck, page by page, for a reviewer that reads across the pages: fact_sheet(). Whether a claim agrees with its own
page or with another one is the reader's to say (engines/review/together.py), not that of a list of words."""
from __future__ import annotations

import re

NUM = re.compile(r"(?<![\w.])(\()?([−\-+])?\$?(\d{1,3}(?:,\d{3})+|\d+)(?:\.(\d+))?\)?\s?(%|x|bn|m|k)?(?![\w])")


def _plain(t) -> str:
    return re.sub(r"\*\*|\^[\w,]+", "", "" if t is None else str(t))


def num(v):
    """(value, unit, decimals) of a cell or phrase ("(18.3%)" -> (-18.3, "%", 1)); None when it holds no number."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v), "", (len(str(v).split(".")[1]) if "." in str(v) else 0)
    m = NUM.search(_plain(v).replace("−", "-"))
    if not m:
        return None
    paren, sign, whole, dec, unit = m.groups()
    x = float(whole.replace(",", "") + ("." + dec if dec else ""))
    neg = bool(paren and _plain(v).strip().endswith(")")) or sign in ("-", "−")
    unit = (unit or "").lower()
    if "$" in m.group(0) and unit not in ("%", "x"):
        unit = "$" + unit
    return (-x if neg else x), unit, len(dec or "")


def _texts(s: dict) -> list[str]:
    """Every sentence a reader sees on the slide: title, subtitle, bullets, points, takeaway, callouts, parts' text."""
    out = []

    def walk(o, key=""):
        if isinstance(o, str):
            if key in ("title", "subtitle", "text", "lead", "heading", "takeaway", "decision", "label", "body",
                       "claim", "action", "bullets", "points", "items", "callout", "so_what"):
                out.append(_plain(o))
        elif isinstance(o, dict):
            for k, v in o.items():
                if k in ("table", "chart", "series", "categories", "rows", "columns", "prov", "notes", "source",
                         "footnotes", "markers", "annotations", "_qa"):
                    continue
                walk(v, k)
        elif isinstance(o, list):
            for v in o:
                walk(v, key)
    walk(s)
    return [t for t in out if t.strip()]


def _tables(s: dict):
    for o in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        if isinstance(o.get("table"), dict):
            yield o["table"]


def _charts(s: dict):
    for o in [s] + [p for p in s.get("parts") or [] if isinstance(p, dict)]:
        c = o.get("chart") if isinstance(o.get("chart"), dict) else (o if o.get("type") == "chart" else None)
        if isinstance(c, dict) and c.get("categories") and c.get("series"):
            yield c
        for c2 in o.get("charts") or []:
            if isinstance(c2, dict) and c2.get("categories") and c2.get("series"):
                yield c2


def facts(s: dict) -> list[dict]:
    """The slide's figures as {entity, metric, value, unit}: table rows by column, chart points by
    series. A range chart (football field) gives none: its bars are ranges, not one company's figure."""
    out = []
    for t in _tables(s):
        cols = [_plain(c) for c in t.get("columns") or []]
        for r in t.get("rows") or []:
            if not isinstance(r, (list, tuple)) or not r:
                continue
            ent = _plain(r[0]).strip()
            for j, cell in enumerate(r[1:], 1):
                n = num(cell)
                if n and j < len(cols) and ent:
                    out.append({"entity": ent, "metric": cols[j], "value": n[0], "unit": n[1] or _unit_of(cols[j])})
    for c in _charts(s):
        if str(c.get("kind") or "").lower() in ("range", "football", "waterfall", "pie", "donut"):
            continue
        cats = [_plain(x) for x in c.get("categories") or []]
        u = _unit_of(str(c.get("unit") or ""))
        for se in c.get("series") or []:
            if not isinstance(se, dict):
                continue
            metric = _plain(se.get("name") or c.get("title") or "")
            for cat, v in zip(cats, se.get("values") or []):
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    out.append({"entity": cat, "metric": metric, "value": float(v), "unit": u})
    return out


def _unit_of(t: str) -> str:
    t = t.lower()
    if "%" in t or "margin" in t or "percent" in t:
        return "%"
    if re.search(r"(^|[^a-z])x($|[^a-z])|multiple", t):
        return "x"
    if "$" in t:
        return "$"
    return ""


def _fmt(v: float) -> str:
    return f"{v:,.1f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.0f}"


def fact_sheet(slides: list[dict], per_slide: int = 700) -> str:
    """Every page's words and figures in one block, for the reviewers' cross-page read."""
    lines = []
    for i, s in enumerate(slides or [], 1):
        if not isinstance(s, dict):
            continue
        words = " | ".join(dict.fromkeys(_texts(s)))
        figs = "; ".join(f'{f["entity"]} {f["metric"]} {_fmt(f["value"])}{f["unit"]}' for f in facts(s)[:40])
        body = words + (f" || figures: {figs}" if figs else "")
        lines.append(f"{i}. [{s.get('archetype', '?')}] " + (body[:per_slide] + ("..." if len(body) > per_slide else "")))
    return "\n".join(lines)
