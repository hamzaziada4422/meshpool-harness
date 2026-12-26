"""The unit of each figure in the text of a workbook that a deck is written from, found by the figure book (engines/sheets/book.py).

A unit belongs to a cell: a sheet in thousands also counts staff, days and pence a share, and its second table may be in millions. The text of an
attached workbook (docread: "## Sheet: Plan", then its rows) is laid out as a sheet again and read by the same reader as the workbook itself.

    of(rows, sheet) -> {row: [figure]}       a figure has "value", "unit", "format" and, for a number of things, "counted"
    proves(text, figures) -> the figures of `text` that one of `figures` proves, by the number as written"""
from __future__ import annotations

import re
from collections import defaultdict

from engines.sheets import book as B, said as S, units as U
from meshpool_harness.core.swallowed import swallowed

_CELL = re.compile(r"(-?\d+(?:\.\d+)?(?:e[-+]?\d+)?)(?: \[=.*\])?")
KEEP = ("name", "case", "date", "sheet", "value", "unit", "format", "counted")


def _value(cell: str):
    m = _CELL.fullmatch(cell)
    return float(m.group(1)) if m else cell or None


def _tables(rows: list[list]) -> list[list[tuple[int, list]]]:
    """The rows in runs that have one unit line at most: "Millions of euros" alone in a row begins a table of its own."""
    out: list = [[]]
    for i, r in enumerate(rows):
        alone = [c for c in r if c is not None]
        if len(alone) == 1 and isinstance(alone[0], str) and U.money(U.parse_unit(alone[0])):
            out.append([])
        out[-1].append((i, r))
    return [t for t in out if t]


def of(rows: list[list[str]], sheet: str = "") -> dict[int, list[dict]]:
    out: dict = defaultdict(list)
    try:
        from openpyxl import Workbook
        for table in _tables([[_value(c) for c in r] for r in rows]):
            wb = Workbook()
            wb.active.title = re.sub(r"[\\/*?:\[\]]", " ", sheet)[:31].strip() or "Sheet"
            for _, r in table:
                wb.active.append(r)
            for f in B._figures(wb, {}, ""):
                if len(f"{f['value']:.12g}".partition(".")[2]) > 2 and (size := U.size(f["unit"])) > 1:       # the text gives the stored value: shown it is short
                    f["format"] = "0" if size == 1e3 or abs(f["value"]) >= 100 else "0.0"
                out[table[int(re.sub(r"\D", "", f["cell"])) - 1][0]].append({k: f[k] for k in KEEP if k in f})
    except Exception as e:  # noqa: BLE001 - without units a figure counts as it is written
        swallowed(e, "engines.forge.cell_units.of")
    return out


def _is(s: S.Said, f: dict, kind: str) -> bool:
    """A figure the book says is of this size may still be of another kind: a number of staff is no money, and an amount in thousands is written out
    with its currency (412,000 staff is not \u00a3412 thousand)."""
    if s.kind == "money":
        return not f.get("counted")
    return s.kind != "num" or kind != "money" or U.size(f["unit"]) == 1 or abs(abs(f["value"]) - s.n) <= s.half + 1e-9 * s.n


def proves(text: str, figures: list[dict]) -> list[float]:
    idx = S.Index(figures)
    return [s.n for s in S.mentions(text) if any(_is(s, idx.figs[i], idx.kind[i]) for i in idx.fits(s))]


# ---- what a slide shows ------------------------------------------------------------------------------------------------------
QUIET = {"title", "title_prov", "notes", "calcs", "source", "prov", "id", "node", "archetype", "layout", "look", "icon"}


def _fig(v: float, unit: str, points: bool = True) -> dict:
    places = len(f"{v:.12g}".partition(".")[2])
    return {"name": "", "case": "", "value": v / 100 if unit == "%" and points else v, "unit": unit, "format": "0." + "0" * places if places else "0"}


def _bars(chart: dict, unit: str) -> list[dict]:
    """The bars, and what they show between them: the change, the multiple, the gap ("grew 20%" over two bars is shown), the total and what a
    bar or the largest few are of it. Over time a change runs forward only, and may be told for one period ("12% a year")."""
    out = []
    names = [str(c) for c in chart.get("categories") or []]
    over_time = len(names) > 1 and all(map(U.period, names))
    unit = U.parse_unit(chart.get("unit") or "", loose=True) or unit
    for s in chart.get("series") or []:
        if not isinstance(s, dict):
            continue
        own = U.label_unit(s.get("name") or "")[1] or unit
        vals = [(i, float(v), U.label_unit(names[i])[1] if i < len(names) else "") for i, v in enumerate(s.get("values") or [])
                if isinstance(v, (int, float)) and not isinstance(v, bool) and v]
        out += [_fig(v, u or own) for _, v, u in vals]
        for i, a, x in vals:
            for j, b, y in vals:
                if a != b and x == y and (i < j or not over_time):
                    out += [_fig(b - a, x or own), _fig(b / a - 1, "%", points=False), _fig(b / a, "x")]
                    if over_time and j > i + 1 and b / a > 0:
                        out.append(_fig((b / a) ** (1 / (j - i)) - 1, "%", points=False))
        if len(vals) > 1 and len({u for *_, u in vals}) == 1 and all(v > 0 for _, v, _ in vals) and (vals[0][2] or own) not in ("%", "x", "bps"):
            whole, first = sum(v for _, v, _ in vals), sorted((v for _, v, _ in vals), reverse=True)
            tops = [sum(first[:k]) for k in range(2, len(first))]
            out += [_fig(whole, vals[0][2] or own)] + [_fig(x, vals[0][2] or own) for x in tops if not over_time]
            out += [_fig(x / whole, "%", points=False) for x in (first + tops if not over_time else [])]
    return out


def shown(node, unit: str = "") -> tuple[list[dict], list[S.Said]]:
    """What a part of a slide shows: (its bars and bare cells, each with its unit; the figures its sentences write)."""
    figs, said = [], []
    if isinstance(node, dict):
        unit = next((u for x in ((node.get("exhibit") or {}).get("unit") if isinstance(node.get("exhibit"), dict) else "", node.get("unit"), node.get("subtitle"))
                     if (u := U.parse_unit(x if isinstance(x, str) else "", loose=True))), unit)
        heads = [U.label_unit(c.get("text") if isinstance(c, dict) else c)[1] for c in node.get("columns") or []]
        if node.get("series"):
            figs += _bars(node, unit)
        parts = [(v, unit) for k, v in node.items() if k not in QUIET and k != "series"]
        parts += [(c, heads[i] if i < len(heads) and heads[i] else unit) for r in node.get("rows") or [] if isinstance(r, list) for i, c in enumerate(r)]
    elif isinstance(node, list):
        parts = [(v, unit) for v in node]
    else:
        parts = []
        text = node if isinstance(node, str) else f"{node:g}" if isinstance(node, (int, float)) and not isinstance(node, bool) else ""
        for s in S.mentions(text):
            if s.kind == "num" and not text[:s.start].strip() and not text[s.end:].strip():        # a cell or a tile: its unit stands elsewhere
                figs += [_fig(s.n, u) for u in {"", unit}]
            else:
                said.append(s)
    for v, u in parts:
        a, b = shown(v, u)
        figs, said = figs + a, said + b
    return figs, said


def _same(a: S.Said, b: S.Said) -> bool:
    """Two written figures are one: 47 days are not \u00a347 million."""
    if a.kind != b.kind and "num" not in (a.kind, b.kind) or a.kind != b.kind and max(a.scale, b.scale) > 1 or a.other_money(b.cur) and b.other_money(a.cur):
        return False
    x, y = (a.value, b.value) if a.kind == b.kind else (a.n, b.n)
    return abs(x - y) <= (max(a.half, b.half) if a.kind == b.kind else 0.505 * 10 ** -a.places) + 1e-9 * abs(y)


def not_shown(title: str, slide: dict) -> list[float]:
    """The figures of a title that its slide does not show, as numbers."""
    figs, said = shown(slide)
    idx = S.Index(figs)
    return [s.n for s in S.mentions(title) if not idx.fits(s) and not any(_same(s, x) for x in said)]
