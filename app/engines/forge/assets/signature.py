"""One key for filing and for lookup: job|count|density|visual|data|scope|slots|aspect.

The first six fields are the key slide_index.py has always used (job, item count, density, visual, data slot, scope),
so `prefix()` of a signature is a legacy slide_index key and old callers keep working. `slots` lists the anchors a
slide needs beyond plain text (for example "icon,number"), sorted; `aspect` is the target box's width over height,
rounded to a band (tall, square, wide, xwide).

`of_slide(s)` builds the signature of a Forge slide dict; registry.py builds the signature of an asset with
`make(...)`, so both sides of a lookup use the same function.
"""
from __future__ import annotations

import re

ASPECT_BANDS = (("tall", 0.0, 0.85), ("square", 0.85, 1.35), ("wide", 1.35, 2.2), ("xwide", 2.2, 99.0))
DENSITIES = ("empty", "light", "medium", "dense")
# what a Forge slide kind looks like by default (the visual the library files it under)
VISUAL_OF = {"cycle": "loop", "process": "chevrons", "timeline": "chevrons", "funnel": "plain", "pyramid": "plain",
             "venn": "venn", "matrix": "plain", "agenda": "plain", "text": "plain", "chart": "bars", "table": "plain",
             "kpi": "plain", "icons": "icons", "hub": "loop", "tree": "plain", "org": "plain", "gantt": "bars"}
# a slide kind to the library job it is filed under
JOB_OF = {"funnel": "pyramid", "pyramid": "pyramid", "cycle": "cycle", "process": "process", "timeline": "timeline",
          "matrix": "matrix", "venn": "venn", "agenda": "agenda", "text": "text", "chart": "chart", "table": "table",
          "kpi": "kpi", "icons": "text", "hub": "cycle", "tree": "tree", "org": "org", "gantt": "gantt",
          "quote": "text", "team": "text"}
CHART_ARCH = {"bar_takeaway", "column_trend", "line_trend", "waterfall_bridge", "stacked_composition", "football_field",
              "chart_takeaway", "exhibit_argument", "benchmark"}
DIAGRAM_ARCH = {"risk_matrix": "matrix", "matrix_3x3": "matrix", "cycle": "cycle", "hub_spoke": "hub",
                "pyramid": "pyramid", "funnel": "funnel", "issue_tree": "tree", "org_chart": "org", "gantt": "gantt", "swot": "matrix",
                "value_chain": "process",
                "gantt_plan": "gantt", "market_sizing": "funnel", "tam_sam_som": "funnel", "venn": "venn",
                "cases": "text", "agenda": "agenda", "challenge_matrix": "matrix", "table_focus": "table",
                "table_highlight": "table", "executive_summary": "text", "argument_only": "text", "closing": "process",
                "next_steps": "process"}
PART_KIND = {"process": "process", "timeline": "timeline", "matrix2x2": "matrix", "harvey": "table", "stats": "kpi",
             "chart": "chart", "table": "table", "text": "text", "callout": "text", "quote": "quote",
             "shift": "process", "evidence": "text"}


def density(chars_per_unit: float) -> str:
    c = chars_per_unit
    return "empty" if c < 8 else "light" if c < 25 else "medium" if c < 60 else "dense"


def aspect_band(ratio: float) -> str:
    for name, lo, hi in ASPECT_BANDS:
        if lo <= ratio < hi:
            return name
    return "wide"


def make(job: str, count: int = 0, dens: str = "light", visual: str = "plain", data: str = "nodata",
         scope: str = "full", slots=(), aspect: str = "wide") -> str:
    sl = ",".join(sorted({str(x) for x in slots if x})) or "-"
    return f"{job}|{int(count or 0)}|{dens}|{visual}|{data}|{scope}|{sl}|{aspect}"


def parse(sig: str) -> dict:
    p = (sig.split("|") + [""] * 8)[:8]
    return {"job": p[0], "count": int(p[1] or 0), "density": p[2], "visual": p[3], "data": p[4], "scope": p[5],
            "slots": [] if p[6] in ("", "-") else p[6].split(","), "aspect": p[7] or "wide"}


def prefix(sig: str) -> str:
    """The legacy six-field slide_index key of a signature."""
    return "|".join(sig.split("|")[:6])


def _t(v) -> str:
    if isinstance(v, dict):
        v = v.get("text") or v.get("title") or v.get("label") or ""
    return re.sub(r"\s+", " ", str(v or "")).strip()


def _units_text(units: list) -> float:
    if not units:
        return 0.0
    return sum(len(_t(u.get("head"))) + len(_t(u.get("body"))) + len(_t(u.get("value"))) for u in units) / len(units)


def describe(s: dict) -> dict:
    """What a slide needs, as fields: {"kind", "job", "count", "density", "visual", "data", "scope", "slots",
    "aspect", "units"}. kind is the Forge structure ("process", "chart", "grid:process+text", ...)."""
    from .. import library_pick as LP
    a = s.get("archetype") or ""
    got = None
    try:
        got = LP.units_of(s)
    except Exception:                                      # noqa: BLE001 - a malformed slide is described plainly
        got = None
    slots, data = set(), "nodata"
    units: list = []
    side = False
    if got:
        kind, units, sd = got
        side = bool(_t(sd.get("takeaway")) or sd.get("bullets"))
    elif a in CHART_ARCH or (isinstance(s.get("chart"), dict) and a not in ("grid",)):
        kind, data = "chart", "data"
        c = s.get("chart") or {}
        units = [{"head": str(x)} for x in c.get("categories") or []]
        side = bool(s.get("bullets") or _t(s.get("takeaway")) or s.get("blocks"))
    elif a == "grid":
        types = [p.get("type") for p in s.get("parts") or [] if isinstance(p, dict)]
        kinds = [PART_KIND.get(t or "", t or "other") for t in types]
        kind = "grid:" + "+".join(kinds)
        main = next((p for p in s.get("parts") or [] if isinstance(p, dict)), {})
        for key in ("steps", "milestones", "items", "rows", "quadrants", "cells", "bullets"):
            if isinstance(main.get(key), list):
                units = [x if isinstance(x, dict) else {"head": str(x)} for x in main[key]]
                break
        if any(k in ("chart", "table", "kpi") for k in kinds):
            data = "data"
        side = len(kinds) > 1
    elif a in DIAGRAM_ARCH:
        kind = DIAGRAM_ARCH[a]
        for key in ("steps", "levels", "stages", "sets", "sections", "rows", "points", "tiers", "nodes", "phases",
                    "cases", "spokes", "items"):
            if isinstance(s.get(key), list):
                units = [x if isinstance(x, dict) else {"head": str(x)} for x in s[key]]
                break
        data = "data" if kind == "table" else "nodata"
        side = bool(s.get("bullets") or _t(s.get("takeaway")))
    else:
        kind = a or "other"
    base = kind.split(":")[-1].split("+")[0] if kind.startswith("grid:") else kind
    job = JOB_OF.get(base, base)
    for u in units:
        if not isinstance(u, dict):
            continue
        if _t(u.get("value")):
            slots.add("number")
        if u.get("icon"):
            slots.add("icon")
        if u.get("image") or u.get("picture"):
            slots.add("picture")
    if s.get("icons") or any(isinstance(p, dict) and p.get("icons") for p in s.get("parts") or []):
        slots.add("icon")
    if s.get("image") or s.get("picture"):
        slots.add("picture")
    scope = "part" if side else "full"
    aspect = "square" if side else "wide"
    return {"kind": kind, "job": job, "count": len(units), "density": density(_units_text(units)),
            "visual": VISUAL_OF.get(base, "plain"), "data": data, "scope": scope, "slots": sorted(slots),
            "aspect": aspect, "units": units}


def of_slide(s: dict) -> str:
    d = describe(s)
    return make(d["job"], d["count"], d["density"], d["visual"], d["data"], d["scope"], d["slots"], d["aspect"])
