"""A formula that gives a date is shown as one. Excel sets the format by itself when =A2+7 or =EDATE(A2,1) is typed; openpyxl leaves it
General, so the cell showed 46335. Only a formula whose every part is understood gets a format: that of the date it reads."""
from __future__ import annotations

import datetime as _dt
import re

_SHEET = r"(?:(?P<s>'(?:[^']|'')+'|[^\W\d][\w.]*)!)?"
_CELL = re.compile(_SHEET + r"\$?(?P<c>[A-Za-z]{1,3})\$?(?P<r>\d+)(?::\$?(?P<c2>[A-Za-z]{1,3})\$?(?P<r2>\d+))?")
_CALL = re.compile(r"(?:_xlfn\.)?([A-Za-z.]+)\((.*)\)", re.S)
_NUMBER = re.compile(r"\d+(?:\.\d+)?")
NONE, NUMBER = None, ""                                   # what a part gives besides a date's format: not known, a number


def _parts(t: str, at: str) -> list[tuple[str, str]]:
    """[(the sign before it, part)] of t, cut at the signs in `at` that stand outside brackets and quotes."""
    out, depth, quote, now, sign = [], 0, "", "", ""
    for ch in t:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "({":
            depth += 1
        elif ch in ")}":
            depth -= 1
        elif ch in at and not depth:
            if now.strip() or sign or ch == ",":
                out.append((sign, now.strip()))
            now, sign = "", ch
            continue
        now += ch
    return [*out, (sign, now.strip())]


def is_day_format(fmt) -> bool:
    """A number format that shows a day, a month or a year, not a time alone."""
    from meshpool_harness import xl_edit as XE
    bare = XE._bare(fmt).lower()
    return XE._is_date_format(fmt) and ("d" in bare or "y" in bare or "m" in bare and "h" not in bare and "s" not in bare)


def _read(m, ws, wait: dict):
    """The format of the dates in the cells that m names, NUMBER when they hold none, NONE when it can't be told.
    wait: the formulas of this edit that are not known yet, by their cells' ids; under "seen" the ranges read before."""
    from openpyxl.utils import column_index_from_string as N
    wb, name = ws.parent, (m["s"] or "").strip("'").replace("''", "'")
    there = next((w for w in wb.worksheets if w.title.casefold() == name.casefold()), None) if name else ws
    if there is None:
        return NONE
    r1, r2, c1, c2 = int(m["r"]), int(m["r2"] or m["r"]), N(m["c"].upper()), N((m["c2"] or m["c"]).upper())
    if (abs(r2 - r1) + 1) * (abs(c2 - c1) + 1) > 20000:
        return NONE
    key, got = (there.title, r1, c1, r2, c2), []
    if key in wait["seen"]:
        return wait["seen"][key]
    wait["seen"][key] = NONE                  # while its own formulas are read: one may come back to it
    for r in range(min(r1, r2), max(r1, r2) + 1):
        for c in range(min(c1, c2), max(c1, c2) + 1):
            cell = there._cells.get((r, c))
            v = getattr(cell, "value", None)
            if v is None and m["c2"]:
                continue
            if id(cell) in wait or isinstance(v, (str, bool)) and not str(v).startswith("="):
                if id(cell) in wait:
                    del wait["seen"][key]
                return NONE                               # not known yet, or words
            kind = cell.number_format if cell is not None and is_day_format(cell.number_format) else NUMBER
            if kind == NUMBER and cell is not None and cell.number_format == "General" and (isinstance(v, str) or hasattr(v, "ref")):
                kind = _old(v, there, wait)               # =TODAY() without a format is no number of days
            got.append(kind)
            if kind is NONE or bool(kind) != bool(got[0]):
                return NONE
    wait["seen"][key] = got[0] if got else NONE
    return wait["seen"][key]


def _old(v, ws, wait: dict):
    """The same for a formula that stood there before, in a cell without a format. A long chain of them isn't followed to its end."""
    if not isinstance(v, str) or wait.get("deep", 0) > 20:
        return NONE
    wait["deep"] = wait.get("deep", 0) + 1
    try:
        return gives(v[1:], ws, wait)
    finally:
        wait["deep"] -= 1


def gives(t: str, ws, wait: dict):
    """The date format of what the formula text t gives, NUMBER or NONE."""
    terms = _parts(t, "+-")
    if len(terms) > 1:
        kinds = [(sign, gives(part, ws, wait)) for sign, part in terms]
        days = [(sign, k) for sign, k in kinds if k]
        if any(k is NONE for _, k in kinds):
            return NONE
        if len(days) == 1 and days[0][0] != "-":
            return days[0][1]
        return NUMBER if not days or sorted(sign == "-" for sign, _ in days) == [False, True] else NONE       # a date less a date is days
    t = t.strip()
    if _NUMBER.fullmatch(t):
        return NUMBER
    if m := _CELL.fullmatch(t):
        return NONE if m["c2"] else _read(m, ws, wait)
    if len(by := _parts(t, "*/")) > 1:
        return NUMBER if all(gives(p, ws, wait) == NUMBER for _, p in by) else NONE
    if t[:1] == "(" and t[-1:] == ")":
        return gives(t[1:-1], ws, wait)
    m = _CALL.fullmatch(t)
    if not m:
        return NONE
    name, args = m[1].upper(), [a for _, a in _parts(m[2], ",")]
    if name in ("EDATE", "EOMONTH", "WORKDAY", "WORKDAY.INTL"):
        return gives(args[0], ws, wait) or NONE
    if name in ("MIN", "MAX"):
        kinds = [_read(c, ws, wait) if (c := _CELL.fullmatch(a)) else gives(a, ws, wait) for a in args]
    elif name in ("IF", "IFERROR"):
        kinds = [gives(a, ws, wait) for a in args[name == "IF":] if a not in ('""', "")]
    else:
        return NONE
    return kinds[0] if kinds and all(kinds) else NONE


def show_dates(wb) -> None:
    """Give every formula this edit wrote into a cell without a format the one of the date it reads."""
    from meshpool_harness import xl_edit as XE
    from meshpool_harness import xl_refs as R
    wait: dict = {"seen": {}}
    for ws in wb.worksheets:
        for c in ws.__dict__.pop("_formulas", {}).values():
            if ws._cells.get((c.row, c.column)) is c and c.number_format == "General" and isinstance(c.value, str) and R._is_formula(c.value):
                wait[id(c)] = c
    for _ in range(20):                                   # one may read another that stands further on
        before = len(wait)
        wait["seen"] = {k: v for k, v in wait["seen"].items() if v is not NONE}      # what wasn't known may be by now
        for k, c in [x for x in wait.items() if isinstance(x[0], int)]:
            fmt = gives(c.value[1:], c.parent, wait)
            if fmt is NONE:
                continue
            del wait[k]
            if fmt:
                c.number_format = fmt
                XE.make_room(c.parent, c, _dt.datetime(2026, 9, 30, 20, 50))       # its value isn't known yet: a long one
        if len(wait) == before:
            break
