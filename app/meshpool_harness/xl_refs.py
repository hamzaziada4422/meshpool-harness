"""Moving rows, columns and sheets in a workbook opened with openpyxl, the way Excel does it.

openpyxl moves cells and nothing else: after ``ws.delete_rows`` a named total still pointed at the old row, so the
summary that read it showed 0, the chart kept drawing the old range, and merges, colours, drop-downs, the filter, the
print area and row heights all stayed where the rows used to be. Every place that holds a reference is walked here:

- ``each_formula(wb, fn)``: cell formulas, defined names, charts, conditional formats, drop-downs, tables, links
- ``shift(wb, ws, axis, at, n)``: insert (n > 0) or delete (n < 0) rows or columns, everything after them and every
  reference with them; ``shift_rows`` and ``shift_cols`` are this with one axis. ``Refused``, before anything changed,
  when Excel would not do it either
- ``look_like_before``: what went in looks like the row above it or the column on its left
- ``rename_sheet`` and ``remove_sheet``: the same for a sheet's name
- ``grow_ranges``: ranges that ended on a list's last row (or column) now end on the one added after it
- ``moves(wb)``: what was moved in this workbook, in order"""
from __future__ import annotations

import copy
import datetime as dt
import re
from functools import lru_cache
from typing import NamedTuple

from openpyxl.utils import column_index_from_string, get_column_letter
from openpyxl.utils.cell import range_boundaries

BROKEN = "#REF!"
LAST = {"row": 1048576, "col": 16384}                 # the last row and column a sheet has
NAMED = {"row": "row", "col": "column"}
# Text in quotes, a reference into another workbook, one through several sheets (Q1:Q4!B2) and a table's [column] are
# matched first and left as they are.
_REFS = re.compile(
    r'''(?P<skip>"(?:[^"]|"")*"|'[^'\[]*\[[^']*'![$\w:]+|\[[^\[\]]+\][^\s!()+\-*/,;=<>&^]*![$\w:]+'''
    r'''|(?P<through>'(?:[^']|'')*:(?:[^']|'')*'!|(?<![\w.!'"$])[^\W\d][\w.]*:[^\W\d][\w.]*!)[$\w:]+'''
    r'''|\[(?:[^\[\]]|\[[^\[\]]*\])*\])'''
    r'''|(?<![\w.!'"$])(?P<sheet>(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!)?'''
    r'''(?:(?P<c1>\$?[A-Za-z]{1,3})(?P<a1>\$?)(?P<r1>[1-9]\d{0,6})(?::(?P<c2>\$?[A-Za-z]{1,3})(?P<a2>\$?)(?P<r2>[1-9]\d{0,6}))?'''
    r'''|(?P<b1>\$?)(?P<w1>[1-9]\d{0,6}):(?P<b2>\$?)(?P<w2>[1-9]\d{0,6})|(?P<cols>\$?[A-Za-z]{1,3}:\$?[A-Za-z]{1,3}))'''
    r'''(?![\w(.!])''')


class Refused(ValueError):
    """It can't be done without harm. str(e) is the sentence for the person; nothing was changed yet."""


class Moved(NamedTuple):
    """n rows or columns went in before `at` (n < 0: -n went out from it)."""
    sheet: str
    axis: str                                         # "row" or "col"
    at: int
    n: int


def moves(wb) -> list:
    """What was moved in this workbook, in order: Moved, ("rename", old, new), ("sheet", title) for one added or taken out."""
    if not hasattr(wb, "_mh_moves"):
        wb._mh_moves = []
    return wb._mh_moves


@lru_cache(maxsize=40000)
def _number(letters: str) -> int:
    return column_index_from_string(letters.replace("$", "").upper())


def name_of(axis: str, k: int) -> str:
    """A row's number or a column's letter."""
    return str(k) if axis == "row" else get_column_letter(k)


def columns_of(step: dict) -> tuple[str, int, int]:
    """(sheet or "", first column, how many) that a step to insert or delete columns names: C, 3, C:D, ["C", "D"], or a cell
    in it as `cell` or `range`. Refused when it names no column."""
    key = next((k for k in ("column", "col", "columns", "cell", "range", "start", "idx") if step.get(k) not in (None, "", [])), "")
    asked = step.get(key)
    sheet, found = "", []
    for v in asked if isinstance(asked, list) else str(asked if key else "").split(","):
        home, _, v = str(v).rpartition("!")
        sheet = sheet or home.strip().strip("'")
        one = re.fullmatch(r"([A-Za-z]{1,3}|\d{1,5})(\d+)?(?::([A-Za-z]{1,3}|\d{1,5})(\d+)?)?", re.sub(r"[\s$]", "", v))
        if not one or (one[2] or one[4]) and (key not in ("cell", "range", "start") or one[1].isdigit()):
            found = []
            break
        a, b = (int(x) if x.isdigit() else _number(x) for x in (one[1], one[3] or one[1]))
        found += range(min(a, b), max(a, b) + 1)
    found = sorted(set(found))
    if not found or found[0] < 1 or found[-1] > LAST["col"]:
        raise Refused("it needs `column`: a letter like C, a number like 3, or C:D" + (f", and {str(asked)[:40]!r} is no column of a sheet" if key else ""))
    if found[-1] - found[0] + 1 != len(found):
        raise Refused(f"the columns {', '.join(name_of('col', x) for x in found[:8])} do not stand next to each other: give one step for each, the last one first")
    n = step.get("count") or step.get("amount") or 1
    if isinstance(n, bool) or not str(n).strip().isdigit() or not 1 <= int(n) <= LAST["col"]:
        raise Refused(f"`count` must be how many columns, and it was {str(n)[:20]!r}")
    return sheet, found[0], len(found) if len(found) > 1 else int(n)


def quoted(name: str) -> str:
    return "'" + str(name).replace("'", "''") + "'"


def _sheet_of(m) -> str | None:
    s = m.group("sheet")
    if not s:
        return None
    s = s[:-1]
    return s[1:-1].replace("''", "'") if s.startswith("'") else s


def _same(a, b) -> bool:
    return str(a).casefold() == str(b).casefold()


def refs(text: str):
    """(sheet or None, column letters, row, last column letters or None, last row or None, text) of each cell or range."""
    for m in _REFS.finditer(text or ""):
        if m.group("skip") or not m.group("r1"):
            continue
        yield (_sheet_of(m), m.group("c1").replace("$", "").upper(), int(m.group("r1")),
               (m.group("c2") or "").replace("$", "").upper() or None, int(m.group("r2")) if m.group("r2") else None,
               m.group(0))


class Ref:
    """One reference of a formula: a cell, a range, whole columns or whole rows."""
    __slots__ = ("c", "pre", "r", "sheet")

    def __init__(self, m, host):
        self.pre, self.sheet = m.group("sheet") or "", _sheet_of(m) or host or ""
        self.c, self.r = [], []                       # [[$ or "", number], ...]: one for a cell, two for a range, none for whole rows (columns)
        if m.group("cols"):
            self.c = [["$" * ("$" in x), _number(x)] for x in m.group("cols").split(":")]
        elif m.group("w1"):
            self.r = [[m.group("b1"), int(m.group("w1"))], [m.group("b2"), int(m.group("w2"))]]
        else:
            for c, a, r in (("c1", "a1", "r1"), ("c2", "a2", "r2")):
                if m.group(r):
                    self.c.append(["$" * m.group(c).startswith("$"), _number(m.group(c))])
                    self.r.append([m.group(a), int(m.group(r))])

    def ends(self, axis: str) -> list:
        return self.c if axis == "col" else self.r

    def copy(self) -> Ref:
        new = object.__new__(Ref)
        new.pre, new.sheet, new.c, new.r = self.pre, self.sheet, [list(x) for x in self.c], [list(x) for x in self.r]
        return new

    def __str__(self) -> str:
        n = max(len(self.c), len(self.r))
        return self.pre + ":".join((f"{self.c[k][0]}{name_of('col', self.c[k][1])}" if self.c else "") + (f"{self.r[k][0]}{self.r[k][1]}" if self.r else "") for k in range(n))


def _raw(v):
    """The formula or the value of a cell, an array formula as its text."""
    return getattr(v, "text", v)


class Map:
    """Where each row or column goes: n of them added before `at`, or -n taken out from it."""

    def __init__(self, axis: str, at: int, n: int):
        self.axis, self.at, self.n = axis, at, n
        self.last = at - n - 1                       # the last one taken out (deleting only)
        self.end = LAST[axis]

    def one(self, r: int):
        """Where it is now, None when it is gone."""
        if r < self.at:
            return r
        if self.n < 0 and r <= self.last or r + self.n > self.end:
            return None
        return r + self.n

    def span(self, a: int, b: int):
        """(first, last) of a range now, None when all of it is gone. One that goes to the end of the sheet still does."""
        if a > b:
            a, b = b, a
        if self.n > 0:
            return (self.one(a), min(b + self.n if b >= self.at else b, self.end)) if self.one(a) else None
        if a >= self.at and b <= self.last:
            return None
        return (self.at if self.at <= a <= self.last else self.one(a),
                b if b == self.end else self.at - 1 if self.at <= b <= self.last else self.one(b))

    def cuts(self, a: int, b: int) -> bool:
        """The change goes through a..b: something goes in between, or a part of it goes out."""
        if self.n > 0:
            return a < self.at <= b
        return a <= self.last and b >= self.at and not (self.at <= a and b <= self.last)


def RowMap(at: int, n: int) -> Map:                   # noqa: N802 - it was a class of its own before columns could move
    return Map("row", at, n)


def _move(text: str, host: str | None, sheet: str, rows: Map, tops=None) -> str:
    """`text` with its references to `sheet` moved. tops: what tops() says of the area a colour rule or a drop-down covers
    on that sheet: its rows without a $ count from the first of them."""
    if not _same(host or "", sheet) and sheet.replace("'", "''").casefold() not in text.casefold():
        return text                                    # nothing in it can name that sheet: most formulas of a large workbook
    by_col, d = rows.axis == "col", (tops[1] - tops[0]) if tops else 0

    def ends(a: int, fixed_a, b: int, fixed_b):
        if tops and tops[2:] and not (fixed_a and fixed_b):
            same = _alike(rows, tops, a, fixed_a, b, fixed_b)
            if same is not False:
                return same
        if tops and not (fixed_a and fixed_b):
            got = [v + d if not fixed else (rows.one(v) or rows.at) for v, fixed in ((a, fixed_a), (b, fixed_b))]
            return got if all(1 <= v <= rows.end for v in got) else rows.span(a, b)       # off the sheet: as the first cell reads it
        return rows.span(a, b)

    def sub(m):
        if m.group("skip") or not _same(_sheet_of(m) or host or "", sheet):
            return m.group(0)
        pre, marks = m.group("sheet") or "", [bool(m.group(k)) and m.group(k).startswith("$") for k in ("c1", "c2")]
        if m.group("cols"):
            a, b = m.group("cols").split(":")
            if not by_col or max(_number(a), _number(b)) > rows.end:
                return m.group(0)
            got = ends(_number(a), "$" in a, _number(b), "$" in b)
            return pre + (f"{'$' * ('$' in a)}{get_column_letter(got[0])}:{'$' * ('$' in b)}{get_column_letter(got[1])}" if got else BROKEN)
        if m.group("w1"):
            if by_col:
                return m.group(0)
            got = ends(int(m.group("w1")), m.group("b1"), int(m.group("w2")), m.group("b2"))
            return pre + (f"{m.group('b1')}{got[0]}:{m.group('b2')}{got[1]}" if got else BROKEN)
        r1, r2 = int(m.group("r1")), int(m.group("r2") or 0)
        c1, c2 = _number(m.group("c1")), _number(m.group("c2")) if r2 else 0
        if max(c1, c2) > LAST["col"] or max(r1, r2) > LAST["row"]:                    # no cell: a name like VATX2026
            return m.group(0)
        if by_col:
            if r2:
                got = ends(c1, marks[0], c2, marks[1])
                return pre + (f"{'$' * marks[0]}{get_column_letter(got[0])}{m.group('a1')}{r1}:"
                              f"{'$' * marks[1]}{get_column_letter(got[1])}{m.group('a2')}{r2}" if got else BROKEN)
            c = (ends(c1, None, c1, None) or [None])[0] if tops and not marks[0] else rows.one(c1)
            return pre + (f"{'$' * marks[0]}{get_column_letter(c)}{m.group('a1')}{r1}" if c and 1 <= c <= rows.end else BROKEN)
        if r2:
            got = ends(r1, m.group("a1"), r2, m.group("a2"))
            return pre + (f"{m.group('c1')}{m.group('a1')}{got[0]}:{m.group('c2')}{m.group('a2')}{got[1]}" if got else BROKEN)
        r = (ends(r1, None, r1, None) or [None])[0] if tops and not m.group("a1") else rows.one(r1)
        return pre + (f"{m.group('c1')}{m.group('a1')}{r}" if r and 1 <= r <= rows.end else BROKEN)
    return _REFS.sub(sub, text)


def _alike(rows: Map, tops, a: int, fixed_a, b: int, fixed_b):
    """Where a..b goes, read from the first cell of an area, when it goes the same way for every cell of the area: each cell
    reads what it read before. None when all of them lose it, False when they disagree and no one text is right for all."""
    top, new, pieces = tops
    turns = [x for t in (rows.at, rows.last + 1) for x in (t - top, *(t - v for v in (a, b)))]
    got = set()
    for lo, hi in pieces:
        for k in {lo - top, hi - top, *(x for t in turns for x in (t - 1, t) if lo - top <= x <= hi - top)}:
            to = rows.one(top + k)
            if to is None:
                continue                                                             # this cell of the area went out
            x, y = a + (0 if fixed_a else k), b + (0 if fixed_b else k)
            if x > y:
                return False
            now = rows.span(x, y)
            got.add(now and (now[0] - (0 if fixed_a else to - new), now[1] - (0 if fixed_b else to - new)))
    one = got.pop() if len(got) == 1 else False
    return one if not one or all(1 <= v <= rows.end for v in one) else False


def _resheet(text: str, old: str, new: str | None, order=()) -> str:
    """`text` with references to sheet `old` renamed, or broken when new is None. order: the sheets with `old` still
    among them; one that ended a range of sheets (Q1:Q4!B2) hands over to the next one inside it, as in Excel."""
    order = [str(t) for t in order]

    def through(pre, ref):
        ends = [x.replace("''", "'") for x in (pre[1:-1] if pre.startswith("'") else pre).split(":")]
        if len(ends) != 2 or not any(_same(e, old) for e in ends):
            return pre + "!" + ref
        if new is None:
            at = [next((i for i, t in enumerate(order) if _same(t, e)), None) for e in ends]
            if None in at or at[0] == at[1]:
                return BROKEN
            k = 0 if _same(ends[0], old) else 1
            ends[k] = order[at[k] + (1 if at[1 - k] > at[k] else -1)]
        else:
            ends = [new if _same(e, old) else e for e in ends]
        if _same(*ends):
            return quoted(ends[0]) + "!" + ref
        plain = not pre.startswith("'") and all(re.fullmatch(r"[^\W\d][\w.]*", e) for e in ends)
        return (":".join(ends) if plain else quoted(":".join(ends))) + "!" + ref

    def sub(m):
        if m.group("through"):                                                       # Q1:Q4!B2 follows a new name of either end
            return through(m.group("through")[:-1], m.group(0)[len(m.group("through")):])
        if m.group("skip") or not m.group("sheet") or not _same(_sheet_of(m), old):
            return m.group(0)
        return BROKEN if new is None else quoted(new) + "!" + m.group(0)[len(m.group("sheet")):]
    return _REFS.sub(sub, text)


# ------------------------------------------------------------------------------------------------ every reference
def _all_charts(wb):
    """(sheet, chart on it, each chart drawn inside it) of the workbook."""
    for ws in list(wb.worksheets) + list(getattr(wb, "chartsheets", [])):
        for ch in list(getattr(ws, "_charts", [])):
            for part in list(getattr(ch, "_charts", None) or [ch]):
                yield ws, ch, part


def _chart_refs(part):
    """The objects of a chart whose `f` is a reference: values, categories, series names, titles."""
    def of(o, *kinds):
        return [x for x in (getattr(o, k, None) for k in kinds) if x is not None and getattr(x, "f", None)]
    out = []
    for s in getattr(part, "series", None) or []:
        for k in ("val", "yVal", "xVal", "cat", "bubbleSize"):
            out += of(getattr(s, k, None), "numRef", "strRef", "multiLvlStrRef")
        out += of(getattr(s, "tx", None), "strRef")
    for t in (part, getattr(part, "x_axis", None), getattr(part, "y_axis", None)):
        out += of(getattr(getattr(t, "title", None), "tx", None), "strRef")
    return out


def _is_formula(v) -> bool:
    return isinstance(v, str) and len(v) > 1 and v.startswith("=")


def each_formula(wb, fn) -> int:
    """Pass every text of the workbook that can hold a reference through fn(text, sheet name or None, cell or None,
    sqref or None); returns how many cell formulas changed."""
    changed = 0
    for ws in wb.worksheets:
        t = ws.title
        for c in list(ws._cells.values()):
            v = getattr(c, "value", None)
            if _is_formula(v):
                new = fn(v, t, c, None)
                if new != v:
                    c.value = new
                    changed += 1
            elif v is not None and _is_formula(getattr(v, "text", None)):           # an array formula
                new = fn(v.text, t, c, None)
                changed += new != v.text
                v.text = new
            link = getattr(c, "hyperlink", None)
            if link is not None and link.location:
                link.location = fn(link.location, t, None, None)
            elif link is not None and str(link.target or "").startswith("#"):        # a place in this workbook, too
                link.target = "#" + fn(link.target[1:], t, None, None)
        for cf in ws.conditional_formatting:
            for rule in cf.rules:
                rule.formula = [fn(f, t, None, cf.sqref) if isinstance(f, str) else f for f in rule.formula or []]
                for scale in (rule.colorScale, rule.dataBar, rule.iconSet):
                    for v in getattr(scale, "cfvo", None) or []:
                        if v.type == "formula" and isinstance(v.val, str):
                            v.val = fn(v.val, t, None, cf.sqref)
        for dv in ws.data_validations.dataValidation:
            for k in ("formula1", "formula2"):
                if isinstance(getattr(dv, k), str):
                    setattr(dv, k, fn(getattr(dv, k), t, None, dv.sqref))
        for tab in ws.tables.values():
            for col in tab.tableColumns or []:
                for k in ("calculatedColumnFormula", "totalsRowFormula"):
                    f = getattr(col, k, None)
                    if f is not None and isinstance(f.attr_text, str):
                        f.attr_text = fn(f.attr_text, t, None, None)
        for dn in ws.defined_names.values():
            if isinstance(dn.attr_text, str):
                dn.attr_text = fn(dn.attr_text, None, None, None)
    for dn in wb.defined_names.values():
        if isinstance(dn.attr_text, str):
            dn.attr_text = fn(dn.attr_text, None, None, None)
    for _ws, _ch, part in _all_charts(wb):
        for ref in _chart_refs(part):
            new = fn(ref.f, None, None, None)
            if new != ref.f:
                ref.f = new
                for k in ("numCache", "strCache", "multiLvlStrCache"):               # the figures of the old range
                    if getattr(ref, k, None) is not None:
                        setattr(ref, k, None)
    return changed


def _dead(wb) -> set:
    """What reads a place that was gone already before this change: it is left as it was."""
    out = {id(s) for _, _, part in _all_charts(wb) for s in getattr(part, "series", None) or []
           for k in ("val", "yVal") for r in [getattr(getattr(s, k, None), "numRef", None)] if r is not None and BROKEN in str(r.f)}
    for ws in wb.worksheets:
        out |= {id(d) for d in ws.data_validations.dataValidation if BROKEN in f"{d.formula1}{d.formula2}"}
        out |= {id(r) for cf in ws.conditional_formatting for r in cf.rules if any(BROKEN in str(f) for f in r.formula or [])}
    return out


def _drop_broken(wb, dead=frozenset()) -> list[str]:
    """Take out what cannot show anything any more: chart series with no values, charts with no series, and colour
    rules and drop-downs that read a place that is gone. dead: what was so before. Says what went."""
    said, gone, series = [], 0, 0
    for ws in list(wb.worksheets) + list(getattr(wb, "chartsheets", [])):
        keep = []
        for ch in getattr(ws, "_charts", []):
            parts, left, cut = list(getattr(ch, "_charts", None) or [ch]), 0, 0
            for part in parts:
                had = list(getattr(part, "series", None) or [])
                live = [s for s in had if id(s) in dead or not any(BROKEN in r.f for k in ("val", "yVal")
                                                  for r in [getattr(getattr(s, k, None), "numRef", None)] if r is not None)]
                if len(live) != len(had):
                    part.series = live
                    cut += len(had) - len(live)
                for ref in _chart_refs(part):
                    if BROKEN in ref.f:                                              # a name or a label row that is gone
                        for s in live:
                            for k in ("tx", "cat", "xVal"):
                                if ref in [getattr(getattr(s, k, None), n, None) for n in ("numRef", "strRef", "multiLvlStrRef")]:
                                    setattr(s, k, None)
                left += len(live)
            if cut and not left:
                gone += 1
            else:
                keep.append(ch)
                series += cut
        if len(keep) != len(getattr(ws, "_charts", [])):
            ws._charts = keep
        if not hasattr(ws, "data_validations"):
            continue
        dvs = ws.data_validations.dataValidation
        ws.data_validations.dataValidation = [d for d in dvs if id(d) in dead or BROKEN not in f"{d.formula1}{d.formula2}"]
        if len(ws.data_validations.dataValidation) != len(dvs):
            said.append(f"a drop-down on {ws.title} that read it was removed")
        cfs = [(cf, r) for cf in ws.conditional_formatting for r in cf.rules]
        if any(BROKEN in str(f) for _, r in cfs if id(r) not in dead for f in r.formula or []):
            _set_colours(ws, [(str(cf.sqref), r) for cf, r in cfs if id(r) in dead or not any(BROKEN in str(f) for f in r.formula or [])])
            said.append(f"a colour rule on {ws.title} that read it was removed")
    if series:
        said.append(f"{series} chart series that read it {'was' if series == 1 else 'were'} removed")
    if gone:
        said.append(f"{gone} chart{'' if gone == 1 else 's'} that showed only it {'was' if gone == 1 else 'were'} removed")
    return said


def _set_colours(ws, rules) -> None:
    from openpyxl.formatting.formatting import ConditionalFormattingList
    ws.conditional_formatting = ConditionalFormattingList()
    for sqref, rule in rules:
        ws.conditional_formatting.add(sqref, rule)


# ------------------------------------------------------------------------------------------------ rows and columns
def _box(ref: str) -> tuple:
    """(first column, first row, last column, last row), the open ends of whole rows or columns filled in."""
    c0, r0, c1, r1 = range_boundaries(str(ref).replace("$", ""))
    return c0 or 1, r0 or 1, c1 or LAST["col"], r1 or LAST["row"]


def _side(ref: str, axis: str) -> tuple:
    """(first, last) of a range along the axis."""
    box = _box(ref)
    return (box[1], box[3]) if axis == "row" else (box[0], box[2])


def _area(ref: str, rows: Map):
    """A1:D11 (or B9, or several with spaces between) moved; None when all of it is gone."""
    out = []
    for piece in str(ref).replace("$", "").split():
        c0, r0, c1, r1 = range_boundaries(piece)
        lo, hi = (r0, r1) if rows.axis == "row" else (c0, c1)
        if lo is None:                                                               # whole columns, and rows move
            out.append(piece)
            continue
        got = rows.span(lo, hi)
        if got:
            (r0, r1), (c0, c1) = (got, (c0, c1)) if rows.axis == "row" else ((r0, r1), got)
            a, b = (f"{get_column_letter(c) if c else ''}{r or ''}" for c, r in ((c0, r0), (c1, r1)))
            out.append(a if a == b and ":" not in piece else f"{a}:{b}")
    return " ".join(out) or None


def _top(sqref, axis: str = "row") -> int:
    return min((_side(p, axis)[0] for p in str(sqref).split()), default=1)


def tops(sqref, rows: Map) -> tuple:
    """(its first row or column, the same after the move, [(first, last) of each piece]) of the area of a colour rule or a drop-down."""
    old, new = _top(sqref, rows.axis), _area(str(sqref), rows)
    return old, _top(new, rows.axis) if new else old, [_side(p, rows.axis) for p in str(sqref).split()]


def shift_rows(wb, ws, at: int, n: int) -> tuple[int, list[str]]:
    """Insert n empty rows before row `at` (n > 0), or delete -n rows from it: `shift` with rows."""
    return shift(wb, ws, "row", at, n)


def shift_cols(wb, ws, at: int, n: int) -> tuple[int, list[str]]:
    """Insert n empty columns before column `at` (a number; n > 0), or delete -n columns from it: `shift` with columns."""
    return shift(wb, ws, "col", at, n)


def shift(wb, ws, axis: str, at: int, n: int) -> tuple[int, list[str]]:
    """Insert n empty rows or columns before `at` (n > 0), or delete -n of them from it. Returns (cell formulas
    re-pointed, what else the person should hear). Refused, before anything changed, where Excel refuses it."""
    from meshpool_harness import xl_counts
    rows, title = Map(axis, at, n), ws.title
    _may(ws, rows)
    plans = {t.displayName: _table_plan(ws, t, rows) for t in ws.tables.values()}
    said = [p.said for p in plans.values() if p.said]
    cut, dead = _Columns(ws, plans, rows), _dead(wb)
    counts = xl_counts.Counts(wb, ws, rows)

    def fn(text, host, cell, sqref):
        text = counts.fix(text, host, cell)
        return _move(cut.fix(text, host, cell), host, title, rows, tops(sqref, rows) if sqref is not None and _same(host, title) else None)
    held = {(w and w.title, k): d for w in (None, *wb.worksheets) for k, d in (w or wb).defined_names.items() if BROKEN not in str(d.attr_text)}
    changed = each_formula(wb, fn)
    lost = [k for (_, k), d in held.items() if BROKEN in str(d.attr_text)]
    if lost:
        said.append("the name" + ("s " if len(lost) > 1 else " ") + ", ".join(lost[:5]) + f" pointed at a deleted {NAMED[axis]} and "
                    f"now show{'' if len(lost) > 1 else 's'} #REF!")

    said += _move_cells(ws, rows)
    _move_sizes(ws, rows)
    _move_merges(ws, rows)
    _set_colours(ws, [(new, r) for cf in ws.conditional_formatting for new in [_area(str(cf.sqref), rows)] if new
                      for r in cf.rules])
    from openpyxl.worksheet.cell_range import MultiCellRange
    keep = []
    for dv in ws.data_validations.dataValidation:
        new = _area(str(dv.sqref), rows)
        if new:
            dv.sqref = MultiCellRange(new)
            keep.append(dv)
    ws.data_validations.dataValidation = keep

    if ws.auto_filter.ref:
        _move_filter(ws.auto_filter, rows)
    area = str(ws.print_area or "")
    if area:
        parts = [_area(p.rpartition("!")[2], rows) for p in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", area)]
        ws.print_area = [p for p in parts if p] or None
    titles = {"row": "print_title_rows", "col": "print_title_cols"}[axis]
    if getattr(ws, titles):
        new = _area(getattr(ws, titles), rows)
        if new:
            setattr(ws, titles, new)
        else:
            setattr(ws, {"row": "_print_rows", "col": "_print_cols"}[axis], None)
    _move_pane(ws, rows)
    for tab in list(ws.tables.values()):
        said += _move_table(ws, tab, rows, plans[tab.displayName])
    breaks = ws.row_breaks if axis == "row" else ws.col_breaks
    for b in list(getattr(breaks, "brk", None) or []):
        to = rows.one(b.id)
        if to:
            b.id = to
        else:
            breaks.brk.remove(b)
    for d in list(ws._charts) + list(ws._images):
        _move_drawing(d, rows)
    for case in getattr(ws.scenarios, "scenario", None) or []:                       # Excel's own what-if cases
        case.inputCells = [c for c in case.inputCells or [] if (new := _area(c.r, rows)) and not setattr(c, "r", new)]
    said += _move_pivots(wb, ws, rows)
    moves(wb).append(Moved(title, axis, at, n))
    return changed, said + counts.said() + (_drop_broken(wb, dead) if n < 0 else [])


def _period_columns(ws, wb) -> dict:
    """{period: column} of the first row of headings on a sheet that names three periods or more; a heading that links to another cell is that one."""
    from meshpool_harness import xl_periods as P
    rows: dict = {}
    for (r, c), x in ws._cells.items():
        v, hops = x.value, 0                                        # an array or a what-if table is no heading
        while isinstance(v, str) and hops < 5 and (m := re.fullmatch(r"=\+?(?:('(?:[^']|'')+'|[^\W\d][\w.]*)!)?\$?([A-Z]{1,3})\$?(\d+)", v)):
            home = (m[1] or "").strip("'").replace("''", "'") or ws.title
            at = wb[home]._cells.get((int(m[3]), _number(m[2]))) if home in wb.sheetnames and hasattr(wb[home], "_cells") else None
            v, hops = at.value if at is not None else None, hops + 1
        if isinstance(v, (str, int, dt.date)) and not isinstance(v, bool) and not _is_formula(v) and (not isinstance(v, int) or 1900 < v < 2200) and (got := P.read(v)) is not None:
            rows.setdefault(r, {}).setdefault(got, c)
    return next((rows[r] for r in sorted(rows) if len(rows[r]) > 2), {})


def in_step(wb, ws, at: int) -> list[str]:
    """The other sheets whose periods stand in the same columns as those of `ws`, from column `at` on: they won't any more when columns go in or out there."""
    own = _period_columns(ws, wb)
    if not own or max(own.values()) < at:
        return []
    out = []
    for w in wb.worksheets:
        them = _period_columns(w, wb) if w is not ws else {}
        both = [p for p in them if p in own]
        if len(both) > 2 and all(them[p] == own[p] for p in both) and max(them[p] for p in both) >= at:
            out.append(w.title)
    return out[:4]


def _arrays(ws):
    """(cell, its array formula or data table, the range that holds it) of the sheet."""
    from openpyxl.worksheet.formula import ArrayFormula, DataTableFormula
    for c in ws._cells.values():
        v = getattr(c, "value", None)
        if isinstance(v, (ArrayFormula, DataTableFormula)) and v.ref:
            yield c, v, v.ref


def _pivot_side(p, axis: str) -> tuple:
    """(first, last) row or column of a pivot table, with the filters that stand above it."""
    at, box = p.location, _box(p.location.ref)
    if axis == "col":
        return box[0], max(box[2], box[0] + 3 * int(at.colPageCount or 0) - 2)
    return max(1, box[1] - (int(at.rowPageCount) + 1 if at.rowPageCount else 0)), box[3]


def _may(ws, rows: Map) -> None:
    """Refused when the change would cut what holds together, or push something off the sheet."""
    what = NAMED[rows.axis]
    one = f"{what} {name_of(rows.axis, rows.at)}"
    gone = one if rows.last <= rows.at else f"{what}s {name_of(rows.axis, rows.at)} to {name_of(rows.axis, rows.last)}"
    if not 1 <= rows.at <= rows.end or abs(rows.n) > rows.end:
        raise Refused(f"A sheet has {what}s {name_of(rows.axis, 1)} to {name_of(rows.axis, rows.end)}, so there is no such place on {ws.title}")

    def refuse(ref, thing):
        a, b = _side(ref, rows.axis)
        if rows.n > 0:
            raise Refused(f"{thing}, and a new {what} before {one} would cut it in two, which Excel doesn't allow either. "
                          f"It can go in before {what} {name_of(rows.axis, a)}" + (f" or after {what} {name_of(rows.axis, b)}" if b < rows.end else ""))
        raise Refused(f"{thing}, and deleting {gone} would take out only a part of it, which Excel doesn't allow either. "
                      f"Take out all of it, or change {what}s outside it")
    from openpyxl.worksheet.formula import ArrayFormula
    for _c, v, ref in _arrays(ws):
        if rows.cuts(*_side(ref, rows.axis)):
            refuse(ref, f"{ref} on {ws.title} is " + ("one array formula" if isinstance(v, ArrayFormula) else "a what-if data table"))
    for p in getattr(ws, "_pivots", None) or []:
        if p.location is not None and p.location.ref and rows.cuts(*_pivot_side(p, rows.axis)):
            refuse(p.location.ref, f"{p.location.ref} on {ws.title} is the pivot table {p.name}")
    if rows.n > 0:
        k = 0 if rows.axis == "row" else 1
        for key in ws._cells:
            if key[k] > rows.end - rows.n and key[k] >= rows.at and getattr(ws._cells[key], "value", None) not in (None, ""):
                raise Refused(f"{ws._cells[key].coordinate} on {ws.title} holds something, and "
                              + (f"a new {what}" if rows.n == 1 else f"{rows.n} new {what}s") + " would push it off the end of the sheet")


def _move_cells(ws, rows: Map) -> list[str]:
    """The cells themselves, with their styles, notes and links."""
    from openpyxl.worksheet.formula import DataTableFormula
    cells, said, by_row = {}, [], rows.axis == "row"
    for (r, c), cell in sorted(ws._cells.items()):
        to = rows.one(r if by_row else c)
        if to is None:
            continue
        if by_row:
            cell.row = r = to
        else:
            cell.column = c = to
        cells[(r, c)] = cell
        if getattr(cell, "hyperlink", None) is not None:
            cell.hyperlink.ref = cell.coordinate
        arr = getattr(cell, "value", None)
        if arr is not None and not isinstance(arr, str) and isinstance(getattr(arr, "ref", None), str):
            lo, hi = _side(arr.ref, rows.axis)
            arr.ref = _area(arr.ref, rows) or arr.ref
            # the file says only which cells a data table fills: its values and its formula are those of the line before
            if isinstance(arr, DataTableFormula) and (rows.n > 0 and rows.at == lo or rows.n < 0 and rows.last + 1 == lo):
                what = NAMED[rows.axis]
                said.append(f"the what-if data table {arr.ref} on {ws.title} reads its values from the {what} right before it, and "
                            + (f"that is a new, empty {what} now: put them there, or take the {what} out again" if rows.n > 0 else
                               f"that {what} went: its figures are wrong until the values stand there again"))
        if isinstance(arr, DataTableFormula):                                        # the cells it puts its values into
            for k, off in (("r1", "del1"), ("r2", "del2")):
                if getattr(arr, k) and not getattr(arr, off):
                    new = _area(getattr(arr, k), rows)
                    setattr(arr, k, new)
                    if not new:
                        setattr(arr, off, True)
                        said.append(f"the what-if data table {arr.ref} on {ws.title} lost its input cell, so it can't work its figures out any more")
    ws._cells = cells
    ws._current_row = max((r for r, _ in cells), default=0)
    return said


def _move_merges(ws, rows: Map) -> None:
    from openpyxl.cell.cell import Cell, MergedCell
    by_row, merged = rows.axis == "row", list(ws.merged_cells.ranges)
    heads = {(m.min_row, m.min_col): m.start_cell for m in merged}
    ws.merged_cells.ranges.clear()
    for m in merged:
        first = heads[(m.min_row, m.min_col)]
        got = rows.span(*((m.min_row, m.max_row) if by_row else (m.min_col, m.max_col)))
        if not got:
            continue
        if by_row:
            m.min_row, m.max_row = got
        else:
            m.min_col, m.max_col = got
        if (m.min_row, m.min_col) != (m.max_row, m.max_col):
            ws.merged_cells.ranges.add(m)
        key = m.min_row, m.min_col
        if isinstance(ws._cells.get(key), MergedCell):                               # its first cell, with the text, went: the next is it now
            new = ws._cells[key] = Cell(ws, row=key[0], column=key[1])
            new.value, new._style = getattr(first, "value", None), copy.copy(getattr(first, "_style", new._style))


# ------------------------------------------------------------------ heights, widths, hidden and folded ones
def never_set(d) -> bool:
    """Nobody gave this column a width: openpyxl makes an entry of 13 for a column somebody only asks about. One that is stated, 13 too, has its place."""
    return d.min is None and d.width == 13 and not (d.hidden or d.outlineLevel or d.collapsed or d.bestFit or d.has_style)


def _columns(ws) -> list:
    """[(first, last, dimension)] of the columns that have a width or a look of their own."""
    out = []
    for d in ws.column_dimensions.values():
        if never_set(d):
            continue
        d.reindex()
        out.append((d.min, d.max, d))
    return sorted(out, key=lambda x: x[0])


def _column_like(ws, d, first: int, last: int, **other):
    from openpyxl.worksheet.dimensions import ColumnDimension
    new = ColumnDimension(ws, index=get_column_letter(first), min=first, max=last,
                          **{k: getattr(d, k) for k in ("width", "bestFit", "hidden", "outlineLevel", "collapsed")} | other)
    new._style = copy.copy(d._style)
    return new


def _set_columns(ws, columns: list) -> None:
    """[(first, last, dimension)], neighbours that are the same as one."""
    out: list = []
    for a, b, d in sorted(columns, key=lambda x: x[0]):
        look = ({k: v for k, v in d if k not in ("min", "max")}, d._style)
        if out and out[-1][1] == a - 1 and out[-1][3] == look:
            out[-1][1] = b
        else:
            out.append([a, b, d, look])
    ws.column_dimensions.clear()
    for a, b, d, _ in out:
        ws.column_dimensions[get_column_letter(a)] = _column_like(ws, d, a, b)


def _move_sizes(ws, rows: Map) -> None:
    if rows.axis == "row":
        dims = {r: d for r, d in sorted(ws.row_dimensions.items())}
        ws.row_dimensions.clear()
        for r, d in dims.items():
            to = rows.one(r)
            if to is not None:
                d.index = to
                ws.row_dimensions[to] = d
        return
    out = []
    for a, b, d in _columns(ws):
        pieces = [(a, rows.at - 1), (rows.at, b)] if rows.n > 0 and a < rows.at <= b else [(a, b)]
        out += [(*got, d) for x, y in pieces for got in [rows.span(x, y)] if got]
    if out or ws.column_dimensions:
        _set_columns(ws, out)


def look_like_before(ws, axis: str, at: int, n: int) -> None:
    """The n rows or columns that went in before `at` look like the row above them or the column on their left, as in
    Excel: styles, a column's width, and folded with a group they are inside of. What is new is never hidden."""
    if at < 2:
        return
    if axis == "row":
        for c in range(1, ws.max_column + 1):
            up = ws._cells.get((at - 1, c))
            for k in range(at, at + n) if up is not None and up.has_style else ():
                copy_style(up, ws.cell(k, c))
        a, b = (ws.row_dimensions[r].outlineLevel or 0 if r in ws.row_dimensions else 0 for r in (at - 1, at + n))
        for k in range(at, at + n) if min(a, b) else ():
            ws.row_dimensions[k].outlineLevel = min(a, b)
        return
    for r, left in [(r, x) for (r, c), x in ws._cells.items() if c == at - 1 and x.has_style]:
        for k in range(at, at + n):
            copy_style(left, ws.cell(r, k))
    columns = _columns(ws)
    left, right = (next((d for a, b, d in columns if a <= k <= b), None) for k in (at - 1, at + n))
    if left is not None:
        level = min(left.outlineLevel or 0, (right.outlineLevel or 0) if right is not None else 0)
        _set_columns(ws, [*columns, (at, at + n - 1, _column_like(ws, left, at, at + n - 1, hidden=False, collapsed=False, outlineLevel=level))])


def _first_shown(ws, axis: str) -> int:
    m = re.search(r"\d+" if axis == "row" else r"[A-Z]+", ws.sheet_view.topLeftCell or "")
    return (int(m.group()) if axis == "row" else _number(m.group())) if m else 1


def _move_pane(ws, rows: Map) -> None:
    """Frozen rows or columns: the line stays under (or right of) what it was under."""
    pane, split = ws.sheet_view.pane, {"row": "ySplit", "col": "xSplit"}[rows.axis]
    if pane is None or pane.state not in ("frozen", "frozenSplit") or not getattr(pane, split):
        return
    top = _first_shown(ws, rows.axis)
    end = top + int(getattr(pane, split)) - 1
    if rows.at > end:
        return
    head = rows.span(top, end)
    if head is None:
        return
    first = top if top == 1 or rows.at > top else head[0]
    if first != top:
        m = re.fullmatch(r"([A-Z]+)(\d+)", ws.sheet_view.topLeftCell)
        ws.sheet_view.topLeftCell = f"{m[1]}{first}" if rows.axis == "row" else f"{get_column_letter(first)}{m[2]}"
    setattr(pane, split, head[1] - first + 1)
    m = re.fullmatch(r"([A-Z]*)(\d*)", pane.topLeftCell or "A1")
    pane.topLeftCell = f"{m[1] or 'A'}{head[1] + 1}" if rows.axis == "row" else f"{get_column_letter(head[1] + 1)}{m[2] or 1}"


def _sort_state(f, rows: Map) -> None:
    s = getattr(f, "sortState", None)
    if s is None:
        return
    new = _area(s.ref, rows) if s.ref else None
    if not new:
        f.sortState = None
        return
    s.ref = new
    for c in list(s.sortCondition or []):
        to = _area(c.ref, rows)
        if to:
            c.ref = to
        else:
            s.sortCondition.remove(c)


def _move_filter(f, rows: Map) -> None:
    """A filter over a list: its area, and which of its columns it looks at."""
    was, f.ref = _box(f.ref)[0], _area(f.ref, rows)
    if rows.axis == "col":
        first, keep = _box(f.ref)[0] if f.ref else 0, []
        for col in f.filterColumn or [] if f.ref else ():
            to = rows.one(was + int(col.colId or 0))
            if to:
                col.colId = to - first
                keep.append(col)
        f.filterColumn = keep
    _sort_state(f, rows)


# ------------------------------------------------------------------ tables
class _Plan(NamedTuple):
    """What becomes of a table: its new area (None: it is a table no more), what is said of that, whether its cells stay."""
    ref: str | None
    said: str = ""
    plain: bool = False


def _table_plan(ws, tab, rows: Map) -> _Plan:
    """Decided before anything moves."""
    c0, r0, c1, r1 = range_boundaries(tab.ref)
    new, name = _area(tab.ref, rows), tab.displayName
    if new is None:
        if rows.axis == "col" and c0 == c1:
            raise Refused(f"{tab.ref} on {ws.title} is the table {name}, and column {get_column_letter(c0)} is the only column it has, "
                          "so taking it out would take the whole table. Delete the table's cells first if it should go")
        return _Plan(None, f"the table {name} went with {'them' if rows.last > rows.at else 'it'}")
    if rows.axis == "col":
        return _Plan(new)
    head, foot = int(1 if tab.headerRowCount is None else tab.headerRowCount), int(tab.totalsRowCount or 0)
    if head and rows.one(r0) is None:
        return _Plan(None, f"the table {name} lost its header row, so its cells are plain cells now", True)
    a, b = range_boundaries(new)[1::2]
    if foot and rows.one(r1) is None:                                                # its totals row went: the last line is a line
        foot = 0
    if b - a < head + foot:                                                          # Excel keeps one empty row in a table
        under = max(r1, rows.last) + 1 if rows.n < 0 else r1 + 1
        if any(getattr(ws._cells.get((under, c)), "value", None) is not None for c in range(c0, c1 + 1)):
            return _Plan(None, f"the table {name} has no rows left, so its header is plain cells now", True)
        b += 1
    return _Plan(f"{get_column_letter(c0)}{a}:{get_column_letter(c1)}{b}")


_NAMED = r"(?<![\w.'\"!\]])(?P<t>{})(?![\w.!(])(?:\[(?P<in>(?:'.|[^\[\]']|\[(?:'.|[^\[\]'])*\])*)\])?"
_TOKEN = re.compile(r"\[((?:'.|[^\[\]'])*)\]")


class _Columns:
    """Formulas that read a table by name (Orders[Amount]) when columns go out of it, or when it is a table no more."""

    def __init__(self, ws, plans: dict, rows: Map):
        self.ws, self.rows, self.tabs = ws, rows, {}
        for t in ws.tables.values():
            p, (c0, _, c1, _) = plans[t.displayName], range_boundaries(t.ref)
            if p.ref is None or rows.axis == "col" and rows.n < 0 and c0 <= rows.last and c1 >= rows.at:
                self.tabs[t.displayName.casefold()] = (t, p, [str(c.name) for c in t.tableColumns or []])
        self.rx = re.compile(_NAMED.format("|".join(re.escape(t.displayName) for t, _, _ in self.tabs.values())), re.I) if self.tabs else None

    def fix(self, text: str, host, cell) -> str:
        if self.rx is None:
            return text
        parts = re.split(r'("(?:[^"]|"")*")', text)
        return "".join(x if i % 2 else self.rx.sub(lambda m: self._one(m, host, cell), x) for i, x in enumerate(parts))

    def _one(self, m, host, cell) -> str:
        tab, plan, names = self.tabs[m.group("t").casefold()]
        c0 = range_boundaries(tab.ref)[0]
        inner = m.group("in") or ""
        if plan.ref is None:
            if not plan.plain:
                return BROKEN
            box = structured(tab, inner, cell.row if cell is not None and _same(host, self.ws.title) else 0)
            if box is None:
                return BROKEN
            (a, b, c, d), pre = box, "" if cell is not None and _same(host, self.ws.title) else quoted(self.ws.title) + "!"
            fixed = "" if re.match(r"\s*(@|\[#This Row\])", inner, re.I) else "$"
            one, two = (f"${get_column_letter(x)}{fixed}{y}" for x, y in ((a, b), (c, d)))
            return pre + (one if one == two else f"{one}:{two}")
        spots = [k for k in _TOKEN.finditer(inner) if not k.group(1).startswith("#")] if _nested(inner) else []
        found = [_plain(k.group(1)) for k in spots] or ([_plain(inner.lstrip("@"))] if inner.strip("@ ") and not inner.startswith("#") else [])
        at = [next((i for i, n in enumerate(names) if _same(n, f)), None) for f in found]
        if not at or None in at:
            return m.group(0)
        left = [i for i in range(min(at), max(at) + 1) if self.rows.one(c0 + i) is not None]
        if not left:
            return BROKEN
        if len(at) < 2 or left[0] == min(at) and left[-1] == max(at):
            return m.group(0)
        new = [names[left[0]], names[left[-1]]] if at[0] <= at[1] else [names[left[-1]], names[left[0]]]
        for k, n in reversed(list(zip(spots, new, strict=False))):
            inner = inner[:k.start(1)] + _spelled(n) + inner[k.end(1):]
        return f"{m.group('t')}[{inner}]"


def _nested(inner: str) -> bool:
    """[[#All],[Units]] holds brackets of its own; [Price '[USD']] is one name with brackets in it."""
    return "[" in re.sub(r"'.", "", inner)


def _plain(name: str) -> str:
    return re.sub(r"'(.)", r"\1", name).strip()


def _spelled(name: str) -> str:
    return re.sub(r"(['\[\]#])", r"'\1", name)


def structured(tab, inner: str, row: int = 0):
    """(first column, first row, last column, last row) that Table[inner] reads, None when that can't be told. row: the
    row of the formula, for [#This Row]."""
    c0, r0, c1, r1 = range_boundaries(tab.ref)
    names = [str(c.name) for c in tab.tableColumns or []]
    head, foot = int(1 if tab.headerRowCount is None else tab.headerRowCount), int(tab.totalsRowCount or 0)
    inner = inner.strip()
    here = inner.startswith("@")
    tokens = [k.group(1) for k in _TOKEN.finditer(inner)] if _nested(inner) else [inner.lstrip("@")] if inner.strip("@") else []
    items, found = {t.casefold() for t in tokens if t.startswith("#")}, [_plain(t) for t in tokens if not t.startswith("#")]
    at = [next((i for i, n in enumerate(names) if _same(n, f)), None) for f in found]
    if None in at or len(at) > 2:
        return None
    a, b = (c0 + min(at), c0 + max(at)) if at else (c0, c1)
    if here or "#this row" in items:
        return (a, row, b, row) if row else None
    top = {"#all": r0, "#headers": r0, "#totals": r1, "#data": r0 + head}
    end = {"#all": r1, "#headers": r0 + head - 1, "#totals": r1, "#data": r1 - foot}
    items = items or {"#data"}
    if not items <= set(top) or "#headers" in items and not head or "#totals" in items and not foot:
        return None
    return a, min(top[i] for i in items), b, max(end[i] for i in items)


def _move_table(ws, tab, rows: Map, plan: _Plan) -> list[str]:
    if plan.ref is None:
        del ws.tables[tab.displayName]
        return []
    if rows.axis == "col":
        return _move_table_columns(ws, tab, rows, plan.ref)
    if tab.totalsRowCount and rows.one(range_boundaries(tab.ref)[3]) is None:
        tab.totalsRowCount, tab.totalsRowShown = None, False
        for col in tab.tableColumns or []:
            col.totalsRowLabel = col.totalsRowFunction = col.totalsRowFormula = None
    set_table_rows(tab, *range_boundaries(plan.ref)[1::2])
    return []


def _move_table_columns(ws, tab, rows: Map, ref: str) -> list[str]:
    """A new column inside a table is a column of it, with a heading of its own; one that goes takes its heading along."""
    from openpyxl.worksheet.table import TableColumn
    c0, r0, c1, _ = range_boundaries(tab.ref)
    columns, said = list(tab.tableColumns or []), []
    tab.ref = ref
    if tab.autoFilter is not None and tab.autoFilter.ref:
        _move_filter(tab.autoFilter, rows)
    _sort_state(tab, rows)
    if rows.n < 0:
        tab.tableColumns = [c for i, c in enumerate(columns) if rows.one(c0 + i) is not None]
        return []
    if not c0 < rows.at <= c1:
        return []
    taken, k = {str(c.name).casefold() for c in columns}, 1
    last = max((int(c.id) for c in columns), default=0)
    for i in range(rows.n):
        while f"column{k}" in taken:
            k += 1
        name = f"Column{k}"
        taken.add(name.casefold())
        columns.insert(rows.at - c0 + i, TableColumn(id=last + 1 + i, name=name))
        if tab.headerRowCount != 0:
            ws.cell(r0, rows.at + i).value = name
        said.append(name)
    tab.tableColumns = columns
    return [f"{'it is a column' if rows.n == 1 else 'they are columns'} of the table {tab.displayName} now, which needs a heading over each: "
            f"{', '.join(said[:6])}{' and more' if len(said) > 6 else ''} (in {get_column_letter(rows.at)}{r0}). Write the real one there"]


def set_table_rows(tab, first: int, last: int) -> None:
    c0, _, c1, _ = range_boundaries(tab.ref)
    tab.ref = f"{get_column_letter(c0)}{first}:{get_column_letter(c1)}{last}"
    if tab.autoFilter is not None and tab.autoFilter.ref:
        f0, _, f1, _ = range_boundaries(tab.autoFilter.ref)
        tab.autoFilter.ref = f"{get_column_letter(f0)}{first}:{get_column_letter(f1)}{last - int(tab.totalsRowCount or 0)}"
        tab.autoFilter.sortState = None
    tab.sortState = None


# ------------------------------------------------------------------ charts, pictures and pivot tables
def _move_drawing(d, rows: Map) -> None:
    """A chart or a picture moves with the cells under it. One that is set to stretch with them, as Excel sets it by itself, gets wider or narrower when a line goes
    in or out inside it; when every cell under it goes it keeps its size, so that it can still be seen."""
    a, k = d.anchor, rows.axis
    if isinstance(a, str):
        m = re.fullmatch(r"\$?([A-Za-z]+)\$?(\d+)", a)
        if m:
            old = int(m.group(2)) if k == "row" else _number(m.group(1))
            new = rows.one(old) or min(rows.at, rows.end)
            d.anchor = f"{m.group(1)}{new}" if k == "row" else f"{get_column_letter(new)}{m.group(2)}"
        return
    start = getattr(a, "_from", None)
    if start is None or getattr(a, "editAs", None) == "absolute":
        return
    was = getattr(start, k)
    to = (rows.one(was + 1) or min(rows.at, rows.end)) - 1
    end = getattr(a, "to", None)
    if end is not None:
        last = getattr(end, k)
        new = (rows.one(last + 1) or min(rows.at, rows.end)) - 1
        stretch = getattr(a, "editAs", None) in (None, "twoCell") and (new > to or last == was)
        setattr(end, k, new if stretch else last + to - was)
    setattr(start, k, to)


def _move_pivots(wb, ws, rows: Map) -> list[str]:
    done, said = set(), []
    for p in list(getattr(ws, "_pivots", None) or []):
        if p.location is not None and p.location.ref:
            new = _area(p.location.ref, rows)
            if new:
                p.location.ref = new
            else:
                ws._pivots.remove(p)
                said.append(f"the pivot table {p.name} went with {'them' if rows.last > rows.at else 'it'}")
    for w in wb.worksheets:
        for p in getattr(w, "_pivots", None) or []:
            src = getattr(getattr(getattr(p, "cache", None), "cacheSource", None), "worksheetSource", None)
            if src is None or id(src) in done or not src.ref or not _same(src.sheet, ws.title):
                continue
            done.add(id(src))
            was, new = _side(src.ref, rows.axis), _area(src.ref, rows)
            if new is None:
                said.append(f"the pivot table {p.name} on {w.title} has lost its data")
            elif rows.axis == "col" and rows.n > 0 and rows.cuts(*was):
                said.append(f"the pivot table {p.name} on {w.title} reads across it and can be refreshed only when the new "
                            f"column{'' if rows.n == 1 else 's'} ha{'s a heading' if rows.n == 1 else 've headings'}")
            elif rows.axis == "col" and rows.n < 0 and was[0] <= rows.last and was[1] >= rows.at:
                said.append(f"the pivot table {p.name} on {w.title} read it and shows its old figures until it is refreshed")
            src.ref = new or src.ref
    return said


def grow_ranges(wb, ws, last: int, starts, cols, skip_rows, by: int = 1, axis: str = "row", inside=None) -> tuple[int, list]:
    """Ranges over a list that ended on its last row, `last`, end `by` rows lower: the totals under it, names, charts,
    colours, drop-downs, the filter and the print area. starts: the rows such a range may begin on. cols: (first, last)
    column of the list. A formula inside the list itself (rows skip_rows) is left alone: a running total stays one.
    inside: {(row, column): which of its ranges} of those in there that look over the whole list (xl_whole.Inside).
    axis "col": the same for a list that grew to the right, with last, starts and skip_rows as columns and cols as its
    rows. Returns (ranges made longer, [(cell, its formula)] that end on that row but begin elsewhere and so were left)."""
    count, left, by_row = [0], {}, axis == "row"

    def fn(text, host, cell, sqref):
        if sqref is not None:
            return text
        which, n = None, [-1]
        if cell is not None and _same(host, ws.title):
            along, across = (cell.row, cell.column) if by_row else (cell.column, cell.row)
            if along in skip_rows and cols[0] <= across <= cols[1]:
                which = (inside or {}).get((cell.row, cell.column))
                if which is None:
                    return text

        def sub(m):
            if m.group("skip") or not m.group("r2"):
                return m.group(0)
            n[0] += 1
            if which is not None and n[0] not in which or not _same(_sheet_of(m) or host or "", ws.title):
                return m.group(0)
            r1, r2, c1, c2 = int(m.group("r1")), int(m.group("r2")), _number(m.group("c1")), _number(m.group("c2"))
            (a, b), (x, y) = ((r1, r2), (c1, c2)) if by_row else ((c1, c2), (r1, r2))
            if not last <= b < last + by or not (cols[0] <= x and y <= cols[1]):
                return m.group(0)
            if a not in starts and which is None:
                if cell is not None:
                    left[f"{host}!{cell.coordinate}"] = text
                return m.group(0)
            count[0] += 1
            if by_row:
                return f"{m.group(0)[:-len(m.group('r2'))]}{last + by}"
            tail = f"{m.group('c2')}{m.group('a2')}{m.group('r2')}"
            return f"{m.group(0)[:-len(tail)]}{'$' * m.group('c2').startswith('$')}{get_column_letter(last + by)}{m.group('a2')}{m.group('r2')}"
        return _REFS.sub(sub, text)
    each_formula(wb, fn)

    def longer(ref, least=2):
        out = []
        for piece in str(ref).replace("$", "").split():
            c0, r0, c1, r1 = range_boundaries(piece)
            (a, b), (x, y) = ((r0, r1), (c0, c1)) if by_row else ((c0, c1), (r0, r1))
            if b and last <= b < last + by and b - a + 1 >= least and x and x <= cols[1] and y >= cols[0]:
                piece = (f"{get_column_letter(c0)}{r0}:{get_column_letter(c1)}{last + by}" if by_row else
                         f"{get_column_letter(c0)}{r0}:{get_column_letter(last + by)}{r1}")
            out.append(piece)
        return " ".join(out)
    least = 1 if len(skip_rows) <= 1 else 2
    _set_colours(ws, [(longer(cf.sqref, least), r) for cf in ws.conditional_formatting for r in cf.rules])
    from openpyxl.worksheet.cell_range import MultiCellRange
    for dv in ws.data_validations.dataValidation:
        dv.sqref = MultiCellRange(longer(dv.sqref, least))
    if ws.auto_filter.ref:
        ws.auto_filter.ref = longer(ws.auto_filter.ref)
    if ws.print_area:
        parts = [p.rpartition("!")[2] for p in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", str(ws.print_area))]
        ws.print_area = [longer(p) for p in parts]
    return count[0], list(left.items())


# ------------------------------------------------------------------------------------------------ sheets
def rename_sheet(wb, ws, new: str) -> int:
    old = ws.title
    ws.title = next(t for t in (f"~{i}" for i in range(len(wb.sheetnames) + 1)) if t not in wb.sheetnames)
    ws.title = new                                       # openpyxl counts the sheet's own old name as taken: sales, Sales1
    n = each_formula(wb, lambda text, *_: _resheet(text, old, ws.title))
    for w in wb.worksheets:
        for p in getattr(w, "_pivots", None) or []:
            src = getattr(getattr(getattr(p, "cache", None), "cacheSource", None), "worksheetSource", None)
            if src is not None and src.sheet and _same(src.sheet, old):
                src.sheet = ws.title
    moves(wb).append(("rename", old, ws.title))
    return n


def remove_sheet(wb, ws) -> tuple[int, list[str]]:
    """Take a sheet out as Excel does: formulas that read it show #REF!, never a sheet that is not there."""
    title, tables = ws.title, [t.displayName for t in ws.tables.values()]
    active, order = wb.active, list(wb.sheetnames)
    wb.remove(ws)
    wb.active = wb.worksheets.index(active) if active in wb.worksheets else next(
        (i for i, w in enumerate(wb.worksheets) if w.sheet_state == "visible"), 0)
    rx = re.compile(_NAMED.format("|".join(map(re.escape, tables))), re.I) if tables else None

    def fn(text, host, cell, _sqref):
        text = _resheet(text, title, None, order)
        if rx is not None and (cell is not None or host is None):
            parts = re.split(r'("(?:[^"]|"")*")', text)
            text = "".join(x if i % 2 else rx.sub(BROKEN, x) for i, x in enumerate(parts))
        return text
    for w in wb.worksheets:                                     # a link to the sheet goes nowhere now
        for c in list(w._cells.values()):
            link = getattr(c, "hyperlink", None)
            if link is not None and any(_same(s, title) for s, *_ in refs((link.location or link.target or "").lstrip("#"))):
                c.hyperlink = None
    dead = _dead(wb)
    n = each_formula(wb, fn)
    said = _drop_broken(wb, dead)
    texts = " ".join(str(getattr(c.value, "text", c.value)) for w in wb.worksheets for c in w._cells.values()
                     if _is_formula(getattr(getattr(c, "value", None), "text", getattr(c, "value", None))))
    dead = [k for k, d in wb.defined_names.items() if BROKEN in str(d.attr_text)]
    used = [k for k in dead if re.search(rf"(?<![\w.]){re.escape(k)}(?![\w.(])", texts, re.I)]
    for k in dead:
        if k not in used:                                       # one that a formula still reads stays, as #REF!
            del wb.defined_names[k]
    if used:
        said.append("formulas still use the name" + ("s " if len(used) > 1 else " ") + ", ".join(used[:5])
                    + ", which pointed at it and now shows #REF!")
    for w in wb.worksheets:
        for k in [k for k, d in w.defined_names.items() if BROKEN in str(d.attr_text)]:
            del w.defined_names[k]
    moves(wb).append(("sheet", title))
    return n, said


def copy_style(src, dst) -> None:
    dst._style = copy.copy(src._style)
