"""Every field of a model's reply in the one shape the engine reads (0.0.52).

A model writing thousands of values gets a few of them wrong: a number where an object belongs, one object where a list
belongs, null for a list of rows. Each reader of a slide (30 checks, the drawing, the review) met those by itself, and
the first one that did not expect it ended the build. Here they are put right once, as the reply arrives. A value that
already has its shape is never touched, and one that cannot be read as its shape is left out, which every reader takes.
"""
from __future__ import annotations

import math

OBJECTS = frozenset({       # lists of objects: anything else in them is a slip of the pen
    "series", "parts", "slides", "calcs", "points", "phases", "deltas", "stages", "tiers", "branches", "cards", "quadrants",
    "panels", "spokes", "sets", "levels", "blocks", "metrics", "peers", "brackets", "stats",
    "arguments", "causes", "changes", "comparisons", "conflicts", "drivers", "edits", "risks", "scenarios", "surprises"})
LINES = frozenset({         # lists of lines, each a text or an object with one
    "bullets", "steps", "items", "milestones", "children", "insights", "cells", "footnotes", "descriptors", "criteria",
    "columns", "periods", "companies", "questions", "affects", "dashes", "must_answer", "next_steps", "objections",
    "unclear"})
CATEGORIES = "categories"
NUMBERS = frozenset({"values", "scores"})
IDS = frozenset({"prov", "title_prov", "subtitle_prov", "date_prov"})
LISTS = OBJECTS | LINES | NUMBERS | IDS | {CATEGORIES, "rows"}
TEXTS = frozenset({
    "title", "subtitle", "text", "label", "name", "heading", "section", "topic", "lead", "action", "detail", "archetype",
    "type", "kind", "icon", "unit", "owner", "timing", "notes", "layout", "formula", "decision", "so_what", "why",
    "caption", "title_right", "x_title", "attribution", "basis", "group", "style", "visual",
    "claim", "implication", "reasoning", "counter", "governing_thought", "needs", "issue", "fix", "point", "question",
    "reader", "reader_cares", "section_icon", "section_no", "structure", "success", "quantity", "conditions", "tells",
    "verdict", "geography", "passage", "audience", "already_knows", "tracker", "impacts_label"})
ONE_VALUE = frozenset({"value", "val", "change", "center", "date", "format", "axis", "use", "when", "category"})   # a word or a number
NAMES = frozenset({"id", "node", "n", "slide", "page", "form", "rank", "role"})      # one word or number that others look up by
LINE_OR_OBJECT = frozenset({"takeaway", "callout", "source"})
AXES = frozenset({"x_axis", "y_axis"})                   # the axis's name, or {"label", "low", "high"}
ONE_OBJECT = frozenset({"chart", "table", "exhibit", "benchmark", "heat_grid"})
_WORDS = ("text", "title", "label", "name", "heading", "lead", "value")


def settle_in_place(slides) -> None:
    """The same on a deck's own slide objects: a slide that needs nothing is left alone."""
    for s in slides or []:
        if isinstance(s, dict) and (t := settle(s)) != s:
            s.clear()
            s.update(t)


def settle(x):
    """x with each field in its shape. Unknown fields keep their value."""
    if isinstance(x, dict):
        out = {}
        for k, v in x.items():
            v = _field(k, v, x) if isinstance(k, str) else v
            if v is not None or x[k] is None and k not in LISTS | TEXTS | ONE_OBJECT:
                out[k] = settle(v)
        return out
    if isinstance(x, list):
        return [settle(e) for e in x]
    if isinstance(x, float) and not math.isfinite(x):
        return None
    return x


def _field(k: str, v, owner: dict):
    if k == "series" and CATEGORIES in owner:
        return _series(v)
    if k == "series" and isinstance(v, (str, int)) and not isinstance(v, bool):       # an arrow on a chart names its series
        return v
    if k in LISTS:
        return _list(k, v)
    if k in NAMES and isinstance(v, (list, dict)):
        return next((e for e in v if isinstance(e, (str, int, float))), None) if isinstance(v, list) else _words(v)
    if k == "evidence" and not isinstance(v, (list, dict)):          # one id, or a number that names none
        return [v] if isinstance(v, str) and v.strip() else []
    if k == "from" and "formula" in owner:
        return _list("prov", v)
    if k == "text" and "slot" in owner and isinstance(v, list):      # a rewrite of a place with several paragraphs: one text each
        return [_words(e) or "" for e in v]
    if k in AXES and isinstance(v, dict) and isinstance(v.get("label"), str):   # its ends are named too ("Hard", "Easy")
        return {e: v[e] for e in ("label", "low", "high") if isinstance(v.get(e), str)}
    if k in TEXTS | AXES:
        return v if isinstance(v, str) else _words(v)
    if k in ONE_VALUE and isinstance(v, (list, dict)):
        return next((e for e in v if isinstance(e, (str, int, float))), None) if isinstance(v, list) else _words(v)
    if k in LINE_OR_OBJECT and not isinstance(v, (str, dict)):
        if isinstance(v, list):
            return next((e for e in v if isinstance(e, dict)), None) or _words(v)
        return _words(v)
    if k in ONE_OBJECT and not isinstance(v, dict):
        return next((e for e in v if isinstance(e, dict)), None) if isinstance(v, list) else None
    return v


def _list(k: str, v):
    if isinstance(v, dict) and k in NUMBERS | {CATEGORIES}:
        v = list(v.values())
    if v is None or isinstance(v, bool) or v == "" or v == {}:
        return None
    if not isinstance(v, list):
        v = [v]
    if k in IDS:
        return _ids(v)
    if k == "slides" and not any(isinstance(e, dict) for e in v):      # slide numbers
        return v
    if k in OBJECTS:
        return [e for e in v if isinstance(e, dict)]
    if k in NUMBERS:
        return [e if isinstance(e, (int, float, str)) and not isinstance(e, bool) else None for e in v]
    if k == CATEGORIES:
        return [_words(e) or "" for e in v]
    if k == "rows":
        return [e for e in v if isinstance(e, (dict, list, str))]
    if k == "cells" and any(isinstance(e, list) for e in v):          # a 3x3's zone names: rows of words, not one line a row
        return [[w if isinstance(w, (dict, str)) else _words(w) or "" for w in e] if isinstance(e, list) else e
                for e in v if isinstance(e, (dict, list, str))]
    return [e if isinstance(e, (dict, str)) else _words(e) or "" for e in v if e is not None and not isinstance(e, bool)]


def _series(v):
    """A chart's series: a list of {"name", "values"}. Models also write one object, name to numbers, or the bare numbers."""
    if isinstance(v, dict):
        if isinstance(v.get("values"), list):
            return [v]
        return [{"name": str(n), "values": e} for n, e in v.items() if isinstance(e, list)]
    if not isinstance(v, list):
        return None
    if any(isinstance(e, dict) for e in v):
        return [e for e in v if isinstance(e, dict)]
    if v and all(isinstance(e, list) for e in v):
        return [{"name": "", "values": e} for e in v]
    if any(isinstance(e, (int, float)) and not isinstance(e, bool) for e in v):
        return [{"name": "", "values": v}]
    return []


def _ids(v) -> list:
    out = []
    for e in v:
        out += _ids(e) if isinstance(e, list) else [w] if (w := _words(e)) else []
    return out


def _words(v) -> str | None:
    """A value as text, or None when it says nothing."""
    if isinstance(v, str):
        return v
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and not math.isfinite(v) else f"{v:g}" if abs(v) < 1e6 else str(v)
    if isinstance(v, dict):
        return next((w for k in _WORDS if (w := _words(v.get(k)))), None)
    if isinstance(v, list):
        return " ".join(w for e in v if (w := _words(e))) or None
    return None
