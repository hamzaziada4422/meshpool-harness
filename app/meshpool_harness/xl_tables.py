"""What-if tables (Data > What-If Analysis > Data Table) in a copy that LibreOffice calculated.

    out = right(source, made)

LibreOffice gives every cell of such a table one and the same figure when it only opens and saves the file. Here each case is worked out: the table's input cells
get the figures of its edges, and the formula at its corner is worked out again with them (xl_eval). It counts only when the same way gives the formula the result
LibreOffice has for it as the workbook stands. The formulas that read a table are worked out after it. What can't be worked out so has no result in the copy, never
a wrong one."""
from __future__ import annotations

import re
import time
import warnings
from datetime import date, datetime, timedelta
from datetime import time as clock
from pathlib import Path

from meshpool_harness import xl_package as PK
from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.xl_eval import Unsupported, XlError

SECONDS = 20                            # for all the tables of a workbook
_FAILS = (XlError, Unsupported, RecursionError, ValueError, TypeError, IndexError, KeyError, ZeroDivisionError, OverflowError, AttributeError)


def right(source, made) -> dict:
    """{sheet: {(row, column)}} of the cells that have no result in `made` now: what-if tables of the workbook at `source` that can't be worked out here, and
    what reads them. `made` is the copy LibreOffice calculated; its tables get the figures they have in Excel."""
    from meshpool_harness import fsio, xl_eval
    from meshpool_harness.xl_cut import Sheet, _written
    k = PK.Package(Path(source).read_bytes())
    if not any(s["kind"] == "worksheet" and re.search(r"""\st=["']dataTable["']""", k.text(s["part"])) for s in k.sheets()):
        return {}
    vals, out = xl_eval.deep(lambda: _all(source, made))
    k = PK.Package(Path(made).read_bytes())
    for s in k.sheets():
        t = s["name"]
        if s["kind"] != "worksheet" or not (vals.get(t) or out.get(t)):
            continue
        x = Sheet(t, s["part"], k.text(s["part"]))
        if out.get(t):
            x.xml = _without(x, out[t])
        k.write(s["part"], _written(x, vals[t], {}) if vals.get(t) else x.xml)
    if k.changed():
        fsio.atomic_write_bytes(Path(made), k.bytes())
    return {t: them for t, them in out.items() if them}


def _without(x, places: set) -> str:
    from meshpool_harness.xl_cut import _REF, _at
    value = re.compile(rf"<{re.escape(x.p)}v(?:\s[^<>]*)?(?:/>|>[^<]*</{re.escape(x.p)}v>)")

    def sub(m):
        ref = _REF.search(m[1] or "")
        return value.sub("", m[0]) if ref and _at(ref[1]) in places else m[0]
    return x.cell.sub(sub, x.xml)


def _all(source, made) -> tuple[dict, dict]:
    """({sheet: {(row, column): result}}, {sheet: {(row, column)}} of those that have none)."""
    import openpyxl
    from openpyxl.worksheet.formula import DataTableFormula

    from meshpool_harness import xl_carry, xl_eval
    from meshpool_harness.xl_cut import _box
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        wb, wv = openpyxl.load_workbook(source), openpyxl.load_workbook(made, data_only=True)
    tables, own = [], {}
    for ws in wb.worksheets:
        for at, c in list(ws._cells.items()):
            if isinstance(v := c.value, DataTableFormula) and v.ref:
                c0, r0, c1, r1 = _box(v.ref)
                tables.append((ws.title, v, r0, c0, r1, c1))
                own.setdefault(ws.title, set()).update((r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1))
    after = xl_carry.rests_on(wb, own, set(), alone=True)            # what could read one: worked out again, and a cell of a table that has no figure stops it
    vals, out, ends = {}, {}, time.monotonic() + SECONDS
    known: dict = {}
    for title, v, r0, c0, r1, c1 in tables:
        places = {(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)}
        try:
            got = _one(wb, wv, title, v, (r0, c0, r1, c1), (after, own, known), ends)
            vals.setdefault(title, {}).update(got)
            known |= {(title, _name(r, c)): x for (r, c), x in got.items()}
        except _FAILS as e:
            swallowed(e, "xl_tables.right")
            out.setdefault(title, set()).update(places)
    rest = [(t, at) for t, them in after.items() for at in them if at not in own.get(t, ())]
    for t, at in rest:
        _put(wv, t, at, None)
    calc = _case(wb, wv, own, known)
    for t, at in rest:
        try:
            if time.monotonic() > ends:
                raise xl_eval.Unsupported("time")
            vals.setdefault(t, {})[at] = _value(calc, t, _name(*at))
        except _FAILS as e:
            swallowed(e, "xl_tables.rest")
            out.setdefault(t, set()).add(at)
    return vals, out


def _case(wb, wv, own: dict, known: dict):
    """A calculator that takes a cell of a what-if table only when its figure is known, never the one LibreOffice wrote there."""
    from meshpool_harness import xl_eval

    class Case(xl_eval.Calc):
        def cell(self, sheet, addr):
            if (sheet, addr) in known:
                return known[sheet, addr]
            if sheet in own and _place(addr) in own[sheet]:
                raise xl_eval.Unsupported("a what-if table without a figure")
            return super().cell(sheet, addr)
    return Case(wb, wv)


def _place(ref: str) -> tuple:
    from openpyxl.utils.cell import coordinate_to_tuple
    return coordinate_to_tuple(ref)


def _name(r: int, c: int) -> str:
    from openpyxl.utils import get_column_letter
    return f"{get_column_letter(c)}{r}"


def _put(wv, title: str, at: tuple, value) -> None:
    c = wv[title]._cells.get(at)
    if c is not None and type(c).__name__ != "MergedCell":
        c._value = value


def _value(calc, title: str, ref: str):
    """What the cell shows; Unsupported when it isn't known."""
    import math

    from meshpool_harness import xl_eval
    try:
        v = calc.cell(title, ref)
    except xl_eval.XlError as e:
        v = e
    if isinstance(v, xl_eval.XlError):
        return v.code
    if v is None:
        return 0
    if isinstance(v, (int, float)) and not isinstance(v, bool) and not math.isfinite(v):
        return "#NUM!"
    if not isinstance(v, (bool, int, float, str, datetime, date, clock, timedelta)):
        raise xl_eval.Unsupported("no single result")
    return v


def _one(wb, wv, title: str, table, box: tuple, others: tuple, ends: float) -> dict:
    """{(row, column): result} of one table. A row input cell takes the figures above it, a column input cell those on its left."""
    from meshpool_harness import xl_carry, xl_eval
    r0, c0, r1, c1 = box
    yes = lambda x: str(x).lower() in ("1", "true")
    two, across = yes(table.dt2D), yes(table.dtr)
    if min(r0, c0) < 2 or yes(table.del1) or yes(table.del2) or not table.r1 or two and not table.r2:
        raise xl_eval.Unsupported("a table without its input cell")
    after, own, known = others
    inputs = [x.replace("$", "") for x in ((table.r1, table.r2) if two else (table.r1,))]
    live = xl_carry.rests_on(wb, {title: {_place(x) for x in inputs}}, set(), alone=True)
    top, left = [(r0 - 1, c) for c in range(c0, c1 + 1)], [(r, c0 - 1) for r in range(r0, r1 + 1)]
    corners = [(r0 - 1, c0 - 1)] if two else left if across else top
    edges = top + left if two else top if across else left
    given = {at: wv[title].cell(*at).value for at in edges}
    shown = {at: wv[title].cell(*at).value for at in corners}
    again = {(t, at) for them_ in (live, after) for t, them in them_.items() for at in them}
    kept = [(t, at, c._value) for t, at in again if (c := wv[t]._cells.get(at)) is not None]
    for t, at, _ in kept:
        _put(wv, t, at, None)
    try:
        calc = _case(wb, wv, own, known)
        if any(not _same(_value(calc, title, _name(*at)), given[at]) for at in edges if given[at] is not None):
            raise xl_eval.Unsupported("not the edge LibreOffice has")
        for at in corners:
            if not _same(_value(calc, title, _name(*at)), shown[at]):
                raise xl_eval.Unsupported("not the result LibreOffice has")
        out = {}
        for case in ([(a, b) for a in top for b in left] if two else [(a,) for a in edges]):
            if time.monotonic() > ends:
                raise xl_eval.Unsupported("time")
            calc.reset()
            for ref, at in zip(inputs, case, strict=True):
                calc.set(title, ref, given[at])
            if two:
                out[case[1][0], case[0][1]] = _value(calc, title, _name(*corners[0]))
            else:
                for at in corners:
                    out[(at[0], case[0][1]) if across else (case[0][0], at[1])] = _value(calc, title, _name(*at))
        return out
    finally:
        for t, at, v in kept:
            _put(wv, t, at, v)


def _same(a, b) -> bool:
    if isinstance(a, bool) or isinstance(b, bool) or not (isinstance(a, (int, float)) and isinstance(b, (int, float))):
        return a == b or {a, b} <= {None, "", 0}
    return abs(a - b) <= 1e-7 * max(1.0, abs(a), abs(b))
