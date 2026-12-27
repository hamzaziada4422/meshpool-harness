"""Circles and boxes that rate the rows of the user's table are held to the table.

A rating is a statement: two sites that are both "In talks" cannot have a full circle and a half one. The words of a slide were checked
and its circles were not (the first live deck of 25 Dec 2026). Where a rating agrees with the column it speaks of, it stays. Where it does
not, or no column of the table is about it, the figures themselves take its place.

    right_grades(slides, tables) -> [edit]          # slides are edited in place
"""
from __future__ import annotations

import re

from . import data_claims as D

_COST = re.compile(r"(?i)\b(?:rent|price|cost|fee|rate|spend|expense)|\u0625\u064a\u062c\u0627\u0631|\u0633\u0639\u0631|\u062a\u0643\u0644\u0641")
_LOW = re.compile(r"(?i)\b(?:lower|less|fewer|shorter|earlier|cheaper|low|cheap)\b|\u0627\u0644\u0623\u0642\u0644|\u0627\u0644\u0623\u062f\u0646\u0649|\u0627\u0644\u0623\u0631\u062e\u0635")
_RATED = re.compile(r"(?i)\b(?:scor|rat(?:ed|ing)|rank|circle|ball|strong|weak)|\u062a\u0642\u064a\u064a\u0645|\u062f\u0631\u062c")
_SAME = (("size", "area", "metre", "meter"), ("cost", "price", "rent"), ("timing", "open", "date", "start"), ("status", "stage", "progress"), ("demand", "homes", "households"))
MOST = 5                                                    # columns of figures beside the names


def _words(t: str) -> set[str]:
    return {w[:5] for w in re.findall(r"[^\W\d_]{3,}", str(t).lower()) if w not in ("per", "the", "and", "for", "within", "with", "sqm", "from", "better", "lower", "higher")}


def _own(t: list[dict]) -> list[str]:
    """The columns the user wrote, without the names and what was worked out from them."""
    label = D._label(t, list(t[0]))
    return [c for c in t[0] if c not in label and c != D.ALIAS and " in total (" not in c and not c.startswith("that total for each")]


def _column(name: str, t: list[dict], used: set) -> str:
    said, cols = _words(name), [c for c in _own(t) if c not in used]
    best = max(cols, key=lambda c: len(said & _words(c)), default="")
    if best and said & _words(best):
        return best
    for same in _SAME:
        if said & {w[:5] for w in same} and (hit := next((c for c in cols if _words(c) & {w[:5] for w in same}), "")):
            return hit
    return ""


def _row(label, t: list[dict]) -> dict | None:
    got = D._named(str(label), t, D._label(t, list(t[0])))
    return got[0] if len(got) == 1 else None


def _of(labels: list, tables: list) -> tuple[list[dict], list[dict]] | None:
    """The table whose rows these are, and the rows."""
    for t in tables:
        rows = [_row(x, t) for x in labels]
        if len(rows) >= 2 and all(rows) and len({id(r) for r in rows}) == len(rows):
            return t, rows
    return None


def _number(rows: list[dict], c: str) -> list | None:
    vals = [D._num(r.get(c, "")) for r in rows]
    return vals if all(v is not None for v in vals) else None


def _agree(marks: list, rows: list[dict], c: str, name: str) -> bool:
    """The same cell has the same mark, and a better figure never the lower one."""
    vals = _number(rows, c)
    down = bool(_COST.search(c) or _LOW.search(name))
    for i, a in enumerate(rows):
        for j, b in enumerate(rows):
            if a.get(c) == b.get(c) and marks[i] != marks[j]:
                return False
            if vals and (vals[i] < vals[j] if not down else vals[i] > vals[j]) and marks[i] > marks[j]:
                return False
    return True


def _table(part: dict, labels: list, rows: list[dict], t: list[dict], cols: list[str]) -> None:
    for c in _own(t):                                       # too few of its criteria are in the table: its own first columns
        if len(cols) >= 3:
            break
        if c not in cols:
            cols.append(c)
    cols = cols[:MOST]
    cell = lambda r, c: f"{v:,.0f}" if (v := D._num(r.get(c, ""))) is not None and v >= 1000 and float(v).is_integer() and not re.fullmatch(r"(?:19|20)\d\d", str(r[c]).strip()) else str(r.get(c, ""))  # noqa: E731
    head = str(part.get("heading") or "")
    arabic = bool(re.search(r"[\u0600-\u06ff]", head + str(labels[0])))
    for k in ("criteria", "quadrants", "x_axis", "y_axis", "x", "y", "highlight", "subtitle", "legend", "scale", "note"):
        part.pop(k, None)
    part.update(type="table", columns=[D._label(t, list(t[0]))[0], *cols], rows=[[str(x), *(cell(r, c) for c in cols)] for x, r in zip(labels, rows)])
    if _RATED.search(head):
        part["heading"] = "\u0627\u0644\u0623\u0631\u0642\u0627\u0645 \u062c\u0646\u0628\u064b\u0627 \u0625\u0644\u0649 \u062c\u0646\u0628" if arabic else "The figures side by side"


def _circles(part: dict, tables: list) -> str:
    rows = [r if isinstance(r, dict) else {"label": r[0], "scores": list(r[1:])} for r in part.get("rows") or [] if isinstance(r, dict) or isinstance(r, list) and r]
    names = [str(c.get("label") or c.get("text") or "") if isinstance(c, dict) else str(c) for c in part.get("criteria") or part.get("columns") or []]
    labels = [str(r.get("label") or r.get("name") or "") for r in rows]
    found = _of(labels, tables)
    if not found:
        return ""
    t, mine = found
    cols: list[str] = []
    why = ""
    for j, name in enumerate(names):
        c = _column(name, t, set(cols))
        if not c:
            why = why or f"no column of the table is about \"{name}\""
            continue
        cols.append(c)
        marks = [(r.get("scores") or [])[j] if j < len(r.get("scores") or []) else None for r in rows]
        marks = [D._num(str(m)) if m is not None else None for m in marks]
        if any(m is None for m in marks) or not _agree(marks, mine, c, name):
            why = why or f"the ratings do not follow the table's {c}"
    if not why and names:
        return ""
    _table(part, labels, mine, t, cols)
    return why or "ratings of nothing"


def _boxes(part: dict, tables: list) -> str:
    """Four boxes: top left, top right, bottom left, bottom right."""
    from .parts import _axis
    at, labels = [], []
    for k, q in enumerate((part.get("quadrants") or [])[:4]):
        for x in (q.get("items") or [] if isinstance(q, dict) else []):
            labels.append(str(x.get("label") or x.get("text") or "") if isinstance(x, dict) else str(x))
            at.append((k % 2, 1 - k // 2))
    found = _of(labels, tables)
    if not found:
        return ""
    t, mine = found
    cols: list[str] = []
    why = ""
    for side, key in enumerate(("x", "y")):
        name, low, high = _axis(part.get(key + "_axis") or part.get(key) or "")
        c = _column(name, t, set(cols))
        if not c:
            why = why or f"no column of the table is about \"{name}\""
            continue
        cols.append(c)
        vals, turned = _number(mine, c), bool(_LOW.search(high))
        for i in range(len(mine)):
            for j in range(len(mine)):
                if vals and at[i][side] > at[j][side] and (vals[i] < vals[j] if not turned else vals[i] > vals[j]):
                    why = why or f"the boxes do not follow the table's {c}"
    if not why:
        return ""
    _table(part, labels, mine, t, cols)
    return why


def right_grades(slides: list[dict], tables: list) -> list[dict]:
    edits: list[dict] = []

    def go(n, x):
        if isinstance(x, list):
            for y in x:
                go(n, y)
        elif isinstance(x, dict):
            kind = x.get("type")
            why = _circles(x, tables) if kind == "harvey" else _boxes(x, tables) if kind == "matrix2x2" else ""
            if why:
                edits.append({"id": f"s{n}", "old": "ratings of " + ", ".join(r[0] for r in x["rows"]), "new": "the figures of the table", "issue": why})
            for k, y in x.items():
                if not str(k).startswith("_") and k != "alternatives":
                    go(n, y)
    for i, s in enumerate(slides, 1):
        if tables and isinstance(s, dict) and not s.get("fixed"):
            go(i, s)
    return edits
