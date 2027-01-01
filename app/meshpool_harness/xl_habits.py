"""What is typed into a workbook follows the way this workbook is kept, read from the workbook itself.

    put(ws, cell, value)        the value in the cell, with the look it has there. [Note]: what was read in another way than it was given, or is out of line with its row
    sentences(notes)            the same as text for the reply

    "growth 8"                  8% in a cell shown in percent; 8 where the formulas divide by 100, and there "8%" is 8, too
    "1.5m"                      1,500 on a sheet in thousands; not written when the sheet doesn't say what its figures are in
    2028 beside 2027E           2028E; ٢٠٢٨ beside ٢٠٢٧
    an empty cell               looks like the figures beside it in its row
    a figure over a formula     gets the colour of the inputs, and a formula over a figure loses it, where the workbook has such a colour

Whatever isn't certain is written as it was given and named. A sign is never turned: a cost typed against its row is written as asked and named."""
from __future__ import annotations

import datetime as _dt
import math
import re
from collections import Counter
from copy import copy
from typing import NamedTuple

from meshpool_harness import xl_refs as R


class Note(NamedTuple):
    kind: str                       # "read": read in another way than given; "look": worth a look; "left": not written
    where: str                      # Model!D4
    said: str                       # what follows the cell's name
    why: str = ""


class Unclear(ValueError):
    """What was typed can't be read without guessing; str(e) says why."""


def sentences(notes: list, most: int = 8) -> list[str]:
    """One sentence for each thing said, the cells that share it together."""
    out, by = [], {}
    for n in notes:
        by.setdefault((n.kind, n.why), []).append(n)
    for (_, why), ns in by.items():
        told = ", ".join(f"{n.where} {n.said}" for n in ns[:most]) + (f" and {len(ns) - most} more" if len(ns) > most else "")
        out.append(told + (f", {why}" if why else ""))
    return out


# ------------------------------------------------------------------------------------------------ what stands around a cell
def _num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _text(v):
    """The formula of an array as text, any other value as it is."""
    return v if isinstance(v, str) else getattr(v, "text", v)


def _formula(v) -> bool:
    return R._is_formula(_text(v)) or type(v).__name__ in ("ArrayFormula", "DataTableFormula")


def _figure(v) -> bool:
    return _num(v) or _formula(v) or isinstance(v, (_dt.date, _dt.datetime))


def _at(ws, r: int, c: int):
    return ws._cells.get((r, c))


def _val(ws, r: int, c: int):
    return getattr(_at(ws, r, c), "value", None)


def percent(fmt) -> bool:
    """The cell shows 0.08 as 8%. In 0"%" the sign is only a word."""
    from meshpool_harness.xl_edit import _bare
    return "%" in _bare(fmt)


def _dated(fmt) -> bool:
    from meshpool_harness.xl_edit import _is_date_format
    return _is_date_format(fmt)


def _line(ws, r: int, c: int, axis: str = "row", most: int = 40) -> list:
    """The figures of the run a cell stands in, the nearest first, without the cell itself. A blank of one cell doesn't end the run."""
    out = []
    for step in (-1, 1):
        gap = 0
        for k in range(1, most):
            at = (r, c + step * k) if axis == "row" else (r + step * k, c)
            if min(at) < 1:
                break
            x = ws._cells.get(at)
            v = getattr(x, "value", None)
            if v is None:
                gap += 1
                if gap > 1:
                    break
            elif _figure(v):
                gap = 0
                out.append((k, x))
            else:
                break
    return [x for _, x in sorted(out, key=lambda p: p[0])]


def _side(ws, r: int, c: int, axis: str = "row") -> list:
    """The two figures next to the cell on one side, or one on each side; [] where there aren't two."""
    d = (0, 1) if axis == "row" else (1, 0)

    def fig(k):
        at = (r + d[0] * k, c + d[1] * k)
        x = ws._cells.get(at) if min(at) > 0 else None
        return x if x is not None and _figure(x.value) else None
    return next(([a, b] for i, j in ((-1, -2), (-1, 1), (1, 2)) if (a := fig(i)) is not None and (b := fig(j)) is not None), [])


def _model(ws, cell) -> list:
    """The two figures an empty cell goes on from, the nearest first: those beside it, where its row is one thing in several periods or cases."""
    row = _side(ws, cell.row, cell.column)
    if not row or not any(x.has_style for x in row) or row[0].number_format != row[1].number_format or not _by_row(ws, cell, row):
        return []
    col = _side(ws, cell.row, cell.column, "col")
    return [] if col and row[0].number_format == "General" != col[0].number_format == col[1].number_format else row


def _by_row(ws, cell, row: list) -> bool:
    """The figures beside a cell are the same thing as the cell in other periods or cases, not other columns of a list: periods stand over them, or the two
    columns look alike line by line while the lines differ. In a list it is the columns that differ."""
    from meshpool_harness import xl_periods as P
    cols = [x.column for x in row]
    for r in range(cell.row - 1, max(0, cell.row - 200), -1):
        heads = [_val(ws, r, c) for c in cols]
        if all(isinstance(h, (str, _dt.date)) and not _formula(h) or isinstance(h, int) and 1900 <= h <= 2100 for h in heads):
            own = _val(ws, r, cell.column)
            if all(P.read(h) is not None for h in heads):
                return own is None or _formula(own) or P.read(own) is not None
            break
    a, b, looks = min(cols[:2]), max(cols[:2]), set()
    for r in range(max(1, cell.row - 15), cell.row + 16):
        x, y = _at(ws, r, a), _at(ws, r, b)
        if x is not None and y is not None and r != cell.row and _figure(x.value) and _figure(y.value):
            if x.number_format != y.number_format:
                return False
            looks.add(x.number_format)
    return len(looks) > 1


def _names_of(ws, cell) -> list:
    """The words that name a cell: those of its row, the nearest first (the unit column among them), then the heading over its column."""
    out = [v for k in range(1, 12) for c in (cell.column - k, cell.column + k) if c > 0 for v in [_val(ws, cell.row, c)] if isinstance(v, str) and not _formula(v)]
    for r in range(cell.row - 1, max(0, cell.row - 200), -1):
        v = _val(ws, r, cell.column)
        if isinstance(v, str) and not _formula(v) and not v.strip().isdigit():
            return [*out, v]
    return out


# ------------------------------------------------------------------------------------------------ percent kept as 0.08 or as 8
_AFTER = re.compile(r"\s*(?:/\s*100(?![\d.])|%|\*\s*0?\.01(?!\d))")
_ONE_PLUS = re.compile(r"(?<![\d.\w])1\s*[+\-]\s*$")


def _readers(ws, cell) -> tuple[int, int, int]:
    """(formulas that divide this cell by 100, those that add it to 1 as a rate, all that read it). A cell that only repeats it is followed."""
    wb, todo, seen, counts = ws.parent, [(ws.title, cell.row, cell.column)], set(), [0, 0, 0]
    state, held = (len(R.moves(wb)), getattr(wb, "_typed", 0)), getattr(wb, "_texts", None)
    if held is None or held[0] != state:                            # a range of rates asks this for each of its cells
        held = wb._texts = state, [(s.title, (r, c), v) for s in wb.worksheets for (r, c), x in s._cells.items() for v in [_text(x.value)] if R._is_formula(v)]
    texts = held[1]
    names = {n.casefold(): str(d.attr_text or "").lstrip("=") for n, d in wb.defined_names.items()}
    while todo and len(seen) < 6:
        at = todo.pop()
        if at in seen:
            continue
        seen.add(at)
        sheet, row, col = at
        spot = f"{R.name_of('col', col)}{row}"
        called = [n for n, to in names.items() if to.replace("$", "").casefold() in (f"{sheet}!{spot}".casefold(), f"'{sheet}'!{spot}".casefold())]
        for title, key, text in texts:
            hits = []
            if spot in text.replace("$", ""):
                for m in R._REFS.finditer(text):
                    if m["skip"] or not m["r1"] or m["r2"] or not R._same(R._sheet_of(m) or title, sheet):
                        continue
                    if int(m["r1"]) == row and R._number(m["c1"]) == col:
                        hits.append(m)
            for n in called:
                hits += re.finditer(rf"(?i)(?<![\w.]){re.escape(n)}(?![\w.(])", text)
            for m in hits:
                if text[1:].strip() == m[0]:
                    todo.append((title, *key))
                    continue
                counts[2] += 1
                counts[0] += bool(_AFTER.match(text, m.end()))
                counts[1] += bool(_ONE_PLUS.search(text[:m.start()]))
    return tuple(counts)


def in_hundreds(ws, cell, like) -> bool:
    """A rate stands here as 8 and not as 0.08: every formula that reads the cell divides it by 100, or its name or unit says % over figures above 1."""
    fmt = cell.number_format or "General"
    if percent(fmt):
        return False
    if "%" in fmt:
        return True
    shown = cell.value if _num(cell.value) else getattr(like, "value", None)
    if not _num(shown) or abs(shown) < 1:
        return False
    if cell.value is not None:
        by_100, _, every = _readers(ws, cell)
        if every:
            return by_100 == every
    return any("%" in t or "٪" in t for t in _names_of(ws, cell))


def _as_rate(v, others: list):
    """v or v / 100, whichever is the rate meant in a cell that keeps 0.08 for 8%. Below 1 it is the rate itself. From 1 on it is a number of percent, as Excel takes it,
    unless the workbook has rates of over 100% there or v is near to them: then the nearer one."""
    if abs(v) < 1:
        return v
    seen = [abs(x) for x in others if _num(x) and x]
    if seen and (max(seen) >= 1 or abs(v) < 2):
        def far(x):
            return min(abs(math.log(abs(x) / s)) for s in seen)
        if far(v) < far(v / 100):
            return v
    return _tidy(v / 100)


def _no_rate(ws, v, up) -> bool:
    """A figure above 1 without a percent sign, under a rate: a price or a number of units, unless the column holds nothing but rates in a table with other
    figures beside them, where 12 is 12%. One of more than 100 is no rate there either."""
    from meshpool_harness import xl_edit as XE
    if up is None or "%" not in str(up.number_format) or isinstance(v, str) and "%" in _plain(v):
        return False
    n = v if _num(v) else (XE._as_number(_plain(v), "", True) or [None])[0] if isinstance(v, str) else None
    if n is None or abs(n) <= 1:
        return False
    two = [ws._cells.get((up.row - k, up.column)) for k in (0, 1)]
    rates = all(x is not None and _figure(x.value) and "%" in str(x.number_format) for x in two) and len([x for x in _line(ws, up.row, up.column) if _figure(x.value)]) > 0
    return abs(n) > 100 or not rates


def _only_rate(ws, cell, v, up) -> bool:
    """10% under 1,250: in the format of the amount it would be shown as 0."""
    from meshpool_harness import xl_edit as XE
    return up is not None and "%" in _plain(v) and _num(up.value) and "%" not in str(up.number_format) and XE.reads_as_figure(v) and not in_hundreds(ws, cell, up)


def _bracketed(v):
    """(500) as -500: where nothing beside it is a number, the brackets alone would leave it text."""
    from meshpool_harness import xl_edit as XE
    return XE._as_number(_plain(v), "", True)[0] if isinstance(v, str) and _plain(v).startswith("(") else v


def _tidy(v: float):
    v = float(f"{v:.12g}")
    return int(v) if v == int(v) and abs(v) < 1e15 else v


def shown(v) -> str:
    return f"{v:,.10g}" if _num(v) else str(v)


def _rate(ws, cell, v, like, fmt: str) -> tuple:
    """(the number to store, a note or None) for a number typed into a cell that holds a rate."""
    old, near = cell.value, _line(ws, cell.row, cell.column) + _line(ws, cell.row, cell.column, "col", 8)
    where = f"{ws.title}!{cell.coordinate}"
    others = [old] if _num(old) and old else [x.value for x in near if _num(x.value) and percent(x.number_format)]
    if percent(fmt):
        got = _as_rate(v, others)
        if abs(v) >= 1:
            return got, Note("read", where, f"holds {shown(_tidy(got * 100))}%", f"since {'the cell shows' if percent(cell.number_format) else 'its row shows'} percentages (given: {shown(v)})"
                             + (f". If {shown(v) if got == v else shown(_tidy(v * 100))}% was meant, write it with the %" if abs(v) < 2 else ""))
        seen = [abs(x) for x in others if _num(x) and x]
        if v and seen and abs(v) > 3 * max(seen) and abs(v) / 100 < 3 * max(seen):
            return v, Note("look", where, f"holds {shown(_tidy(v * 100))}%", f"if {shown(v)}% was meant, write \"{shown(v)}%\"")
        return v, None
    if fmt == "General" or "%" not in fmt and not _dated(fmt):
        if _num(old) and 0 < abs(old) < 1 <= abs(v) and abs(v) >= 2:
            _, plus, every = _readers(ws, cell)
            if every and plus == every:
                got = _as_rate(v, others)
                return got, Note("read", where, f"holds {shown(got)}", f"since this workbook keeps {shown(_tidy(old * 100))}% as {shown(old)} (given: {shown(v)})")
            if abs(v) > 20 * abs(old) and abs(v) / 100 < 1.5 and every:
                return v, Note("look", where, f"was {shown(old)} and is {shown(v)} now", f"if {shown(v)}% was meant, write \"{shown(v)}%\"")
        if _num(old) and abs(old) >= 1 and 0 < abs(v) < 1 and in_hundreds(ws, cell, like):
            return v, Note("look", where, f"holds {shown(v)}, which is {shown(v)}% here", f"since the workbook keeps rates as whole numbers. For {shown(_tidy(v * 100))}% write {shown(_tidy(v * 100))}")
    return v, None


# ------------------------------------------------------------------------------------------------ "1.5m" on a sheet in thousands
_ALEF = str.maketrans("أإآ", "ااا")
_SCALED = re.compile(r"(?P<c1>[^\W\d]{3}|[$€£¥₹₺])?\s*(?P<n>\(?[-−]?\s*[\d.,]+)\s*(?P<s>[^\W\d][^\d()]*?)\s*(?P<z>\))?")


def _says(text: str) -> tuple | None:
    """The unit a text states, "USD in millions, prices at 30 Dec" too, where the scale stands apart from the currency."""
    from engines.sheets import words as W
    u = W.money_unit(text)
    if u and u[0] and u[1] == 1:
        apart = W.money_unit(W._UNIT.sub(" ", text.lower()))
        if apart and not apart[0]:
            return u[0], apart[1]
    return u


def _near(ws, cell) -> list:
    """The sizes of the figures beside a cell in its row, and of the one it holds."""
    return [abs(x.value) for x in ([cell] if _num(cell.value) else []) + _line(ws, cell.row, cell.column) if _num(x.value) and x.value]


def _fits(n: float, near: list, by: float = 30) -> bool:
    return bool(near) and min(near) / by <= abs(n) <= max(near) * by


_PRICED = re.compile(r"(?P<a>[(\-−+\s]*)(?P<c1>[^\W\d]{3}|(?:US)?[$€£¥₹₺])?\s*(?P<n>[-−]?[\d.,' ]*\d)\s*(?P<c2>[^\W\d]{3}|[$€£¥₹₺])?\s*(?P<z>\)?)")
_TIMES = re.compile(r"[x×]?\s*(?P<n>[-−]?\d[\d.,]*)\s*[x×]?", re.I)
_BPS = re.compile(r"(?P<n>[-−+]?\d[\d.,]*)\s*(?:bps?|basis points?)", re.I)
_LAKHS = re.compile(r"[(\-−+\s]*\d{1,2}(?:,\d{2})+,\d{3}(?:\.\d+)?\s*\)?")
_E = re.compile(r"[-−+]?\d+(?:\.\d+)?[eE][-+]?\d{1,2}")


def _money(ws, cell, text: str, like):
    """(number, note) of an amount with a currency and no k or m: "EGP 500", "USD 1,500,000". None when it is none, or when nothing says what the figures here
    are in. Unclear when they are in another currency, or when it fits neither as it stands nor in the unit of the sheet."""
    from engines.sheets import words as W
    from meshpool_harness.xl_edit import _as_number
    t = _plain(text)
    m = _PRICED.fullmatch(t)
    cur = m and W._CUR.get((m["c1"] or m["c2"] or "").lower().replace("us$", "$"))
    n = _as_number(_dots(m["a"].strip() + re.sub(r"[' ]", "", m["n"]) + m["z"], True), "", True) if cur else None
    unit = _unit_of(ws, cell, like) if n is not None else None
    if unit is None:
        return None
    if unit[0] and unit[0] != cur:
        raise Unclear(f"{text.strip()!r} is in {cur} and the figures here are in {unit[0]} ({unit[2]}): give the figure in {unit[0]}")
    if unit[1] == 1:
        return None
    v, near, where = n[0], _near(ws, cell), f"{ws.title}!{cell.coordinate}"
    got = _tidy(v / unit[1])
    a, b = _fits(v, near), _fits(got, near)
    if a and not b:
        return v, Note("read", where, f"holds {shown(v)}", f"read in \"{unit[2]}\", as the figures beside it are (given: {text.strip()})")
    if b and not a or not near and abs(v) >= unit[1]:
        return got, Note("read", where, f"holds {shown(got)}", f"since the figures there are in \"{unit[2]}\" (given: {text.strip()})")
    raise Unclear(f"{text.strip()!r} can be the full amount or a figure in \"{unit[2]}\": give the number the way it should stand there")


def _plain_number(ws, cell, text: str, like, fmt: str):
    """The number in "8.5x", "25 bps", "12,34,567" or "1e3", in a cell that holds figures of that kind; None when it is none of these."""
    from meshpool_harness.xl_edit import _as_number
    t = _plain(text)
    if _LAKHS.fullmatch(t):
        n = _as_number(t.replace(",", ""), "", True)
        return n and n[0]
    if _E.fullmatch(t):
        return _tidy(float(t.replace("−", "-")))
    m = _BPS.fullmatch(t)
    if m and (n := _as_number(_dots(m["n"], True), "", True)):
        rate = percent(fmt) or _num(cell.value) and 0 < abs(cell.value) < 1
        return _tidy(n[0] / (1e4 if rate else 100)) if rate or in_hundreds(ws, cell, like) else None
    m = _TIMES.fullmatch(t)
    if m and re.search("[x×]", t, re.I) and (n := _as_number(_dots(m["n"], True), "", True)):
        if re.search(r'(?i)(?<![a-z])[x×](?![a-z])', fmt) or _fits(n[0], _near(ws, cell), 20):
            return n[0]
    return None


def _unit_of(ws, cell, like) -> tuple | None:
    """(currency, scale, the words that say it) of the figures around a cell: its row, its headings, the corner and the title over them, the nearest first."""
    from engines.sheets import words as W
    own = W.format_unit(cell.number_format if cell.number_format != "General" or like is None else like.number_format)
    if own[0] and own[0][1] > 1:
        return (*own[0], cell.number_format)
    plain, row = None, {v for k in range(1, 12) for c in (cell.column - k, cell.column + k) if c > 0 for v in [_val(ws, cell.row, c)] if isinstance(v, str)}
    first = next((c for c in range(1, cell.column) if isinstance(_val(ws, cell.row, c), str)), 1)
    over = [v for r in range(cell.row - 1, max(0, cell.row - 200), -1) for c in dict.fromkeys((cell.column, first)) for v in [_val(ws, r, c)]]
    top = [_val(ws, r, c) for r in range(1, 7) for c in range(1, 13)]
    for t in [*_names_of(ws, cell), *over, *top]:
        u = _says(t.translate(_ALEF)) if isinstance(t, str) and not _formula(t) and len(t) < 200 else None
        if u and u[1] > 1:
            return plain if plain and plain[3] and plain[0] and u[0] not in (None, "", plain[0]) else (*u, " ".join(t.split())[:60])      # a salary in EGP on a sheet in USD k
        plain = plain or (u and (*u, " ".join(t.split())[:60], t in row))
    return plain or None


def _amount(ws, cell, text: str, like):
    """(number, note) of "1.5m", "12 lakh" in the unit this place keeps, None when the text is no such amount. Unclear when that unit can't be told."""
    from engines.sheets import words as W
    from meshpool_harness.xl_edit import _DIGITS, _as_number
    t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", text).strip().translate(_DIGITS)
    m = _SCALED.fullmatch(t)
    if not m:
        return None
    word, cur = m["s"].strip(" .").lower(), W._CUR.get((m["c1"] or "").lower())
    if m["c1"] and not cur:
        return None
    if word not in W._SCALE:
        u = W.money_unit(m["s"])                                    # "1.5m USD", "2 bn €"
        if not u or u[1] == 1:
            return None
        cur, scale = u[0] or cur, u[1]
    else:
        scale = W._SCALE[word]
    n = _as_number(_dots(m["n"].replace(" ", ""), True) + (m["z"] or ""), "", True)
    if n is None:
        return None
    v, where, unit = n[0], f"{ws.title}!{cell.coordinate}", _unit_of(ws, cell, like)
    if unit and cur and unit[0] and unit[0] != cur:
        raise Unclear(f"{text.strip()!r} is in {cur} and the figures here are in {unit[0]} ({unit[2]}): give the figure in {unit[0]}")
    near = _near(ws, cell)
    if unit and unit[1] > 1 and not cur and _fits(v * scale, near) and not _fits(v * scale / unit[1], near):       # 150k pieces on a sheet in $000
        return _tidy(v * scale), Note("read", where, f"holds {shown(_tidy(v * scale))}", f"the way the figures beside it are written (given: {text.strip()})")
    plain = unit and unit[1] == 1 and (not near or min(near) / 300 < abs(v * scale) < 300 * max(near))      # "EGP" over figures that are in thousands says nothing
    if unit and (unit[1] > 1 or plain):
        got = _tidy(v * scale / unit[1])
        return got, Note("read", where, f"holds {shown(got)}", f"since the figures there are in \"{unit[2]}\" (given: {text.strip()})")
    fits = [s for s in (1, 1e3, 1e5, 1e6, 1e7, 1e9) if near and min(near) / 10 <= abs(v * scale / s) <= max(near) * 10]
    if len(fits) == 1:
        got = _tidy(v * scale / fits[0])
        return got, Note("read", where, f"holds {shown(got)}", f"read by the figures beside it, as the sheet doesn't say they are in thousands or millions (given: {text.strip()})")
    raise Unclear(f"{text.strip()!r} has a unit, and the sheet doesn't say what its figures are in: give the number the way it should stand there")


def _dots(t: str, sure: bool) -> str:
    """8,5 and 1 250,50 with a point: the comma can only be a decimal one there. "%8" as "8%". Anything else as it is."""
    m = re.fullmatch(r"%\s*(\(?[-−]?[\d.,]+\)?)", t)
    t = f"{m[1]}%" if m else t
    m = re.fullmatch(r"(?P<a>[(\-−+\s]*)(?P<n>\d{1,3}(?: \d{3})+|\d+)(?:,(?P<d>\d+))?(?P<z>\s*%?\s*\)?)", t)
    if not m or not (sure or "%" in m["z"]):
        return t
    n, d = m["n"].replace(" ", ""), m["d"]
    if d is None:
        return f"{m['a']}{n}{m['z']}" if " " in m["n"] else t
    if len(d) == 3 and " " not in m["n"] and n != "0" and len(n) <= 3:
        return t                                                    # 1,250 is a thousand and more
    return f"{m['a']}{n}.{d}{m['z']}"


# a number the way much of Europe writes it: 1.234,50 or 1 234,50 €
_COMMA = re.compile(r"(?P<a>[(\-−+\s]*(?:(?:[€$£¥₹]|[A-Z]{3})\s?)?[\-−+]?)(?P<n>\d{1,3}(?:(?P<by>[. '’])\d{3})(?:(?P=by)\d{3})*|\d+)(?:,(?P<d>\d+))?(?P<z>\s*(?:[€$£¥₹]|[A-Z]{3}|%)?\s*\)?)")
_POINT = re.compile(r"\d{1,3}(?:,\d{3})+\.\d+|\d{1,3}(?:,\d{3}){2,}|\d+\.(?:\d{1,2}|\d{4,})")


def _plain(v) -> str:
    from meshpool_harness import xl_edit as XE
    return re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", v).strip().translate(XE._DIGITS) if isinstance(v, str) else ""


def _comma(t: str) -> str:
    """"sure" when the comma can only be a decimal one (1.234,50, 3,50 €), "may" when it most likely is (3,50), "" otherwise."""
    m = _COMMA.fullmatch(t)
    if not m or not m["d"] or len(m["d"]) == 3 and not m["by"]:
        return ""
    return "sure" if m["by"] or re.search(r"[^\s()\-−+]", m["a"] + m["z"]) else "may"


def _pointed(t: str) -> str:
    m = _COMMA.fullmatch(t)
    return f"{m['a']}{re.sub(r'[^0-9]', '', m['n'])}{'.' + m['d'] if m['d'] else ''}{m['z']}" if m else t


def block(rows: list) -> list:
    """Values written in one go, read alike: when one of them can only be a number with a decimal comma (1.234,50) and none has a decimal point,
    3,50 and 1.250 beside it are numbers of that kind as well. Left as they are, they would be text, which a total passes over."""
    texts = [t for r in rows for v in (r if isinstance(r, list) else [r]) if (t := _plain(v))]
    if not any(_comma(t) == "sure" for t in texts) or any(_POINT.fullmatch(re.sub(r"^[^\d]*|[^\d]*$", "", t)) for t in texts):
        return rows
    from meshpool_harness import xl_edit as XE

    def one(v):
        t = _plain(v)
        m = _COMMA.fullmatch(t)
        if not m or not (m["d"] or m["by"]):
            return v
        new = _pointed(t)
        return new if XE._as_number(new, "", True) else v
    return [[one(v) for v in r] if isinstance(r, list) else one(r) for r in rows]


def left_as_text(ws, cells: list) -> list:
    """[Note] on 3,50 written into a column of numbers where nothing says what its comma is: it stays text, and a total passes over it."""
    columns: dict = {}
    for c in cells:
        columns.setdefault(c.column, []).append(c)
    out = []
    for some in columns.values():
        doubt = [c for c in some if _comma(_plain(c.value)) == "may" and c.number_format != "@"]
        if doubt and all(_figure(c.value) for c in some[1:] if c not in doubt and c.value not in (None, "")):       # the first may be the heading
            out.append(Note("look", f"{ws.title}!{doubt[0].coordinate}" + (f" and {len(doubt) - 1} more" if doubt[1:] else ""), f"holds the text {doubt[0].value}",
                            "no total counts it. Write it with a point if it is a number"))
    return out


# ------------------------------------------------------------------------------------------------ headings
def _heading(ws, cell, value, like=None):
    """The period written the way the headings beside it, over it or in its own cell are written. None when there is nothing to change."""
    from engines.sheets import words as W
    from meshpool_harness import xl_periods as P
    if isinstance(value, bool) or not isinstance(value, (int, str)) or _formula(value) or isinstance(value, str) and (not re.search(r"\d", value) or len(value) > 30):
        return None
    b, old = P.read(value), cell.value
    if b is None or b.kind != "cal" or not b.year:
        return None
    if old is not None:
        beside = [old] if isinstance(old, (str, _dt.date)) and not _formula(old) else []
    else:
        beside = next((two for d in ((0, -1), (0, 1), (-1, 0)) if (two := _two_periods(ws, cell, d, P))), [])
    if _DAY.search(_plain(value)) or isinstance(value, str) and P._months_in(value) and len(re.findall(r"\d+", value)) >= 2:
        up = next((v for v in (*beside[:1], getattr(like, "value", None), _val(ws, cell.row - 1, cell.column) if cell.row > 1 else None) if v is not None), None) if old is None else old
        return _day_as(ws, cell, _plain(value), up) if isinstance(up, str) else None                        # a day is a day and never stands for its month
    a = P.read(beside[0]) if beside else None
    if a is None or a.kind != "cal" or not a.year or a.span != b.span:
        return None
    if not isinstance(beside[0], str):                              # dates that stand for months: "Jan 2027" is the same day of that month
        named = isinstance(value, str) and P._months_in(value) and len(re.findall(r"\d+", value)) == 1
        days = {"end" if x.day == P._last(x.year, x.month) else x.day for x in beside}
        return P.date_on(beside[0], months=b.end - a.end) if named and len(days) == 1 else None
    if isinstance(value, str) and (old is not None and a.end == b.end or W.actual(value) or W.budget(value) or re.search(r"\d\s*[A-Za-z]$", value.strip())):
        return None                                                 # it says itself how it wants to be written
    new = beside[0] if a.end == b.end else P.text_on(beside[0], a, b, [v for v in beside if isinstance(v, str)])
    return new if new is not None and new != value else None


_DAY = re.compile(r"(\d{1,4})([/.\-])(\d{1,2})\2(\d{1,4})")


def _day_as(ws, cell, text: str, like: str):
    """The date a text gives, 31/12/2026, written as the dates of its column are, 2026-12-31. None when one of the two can't be told."""
    def order(t, others=()):
        """Which number is the year, the month, the day: "ymd", "dmy", "mdy"; "" when 05/03 can be both."""
        for m in (_DAY.fullmatch(x) for x in (t, *others)):
            if m and len(m[1]) == 4:
                return "ymd"
            if m and (int(m[1]) > 12) != (int(m[3]) > 12):
                return "dmy" if int(m[1]) > 12 else "mdy"
        return ""
    a, b = _DAY.fullmatch(text), _DAY.fullmatch(_plain(like))
    if a is None or b is None:
        return None
    column = [t for x in _column(ws, cell) for t in [_plain(x)] if _DAY.fullmatch(t)]
    to = order(_plain(like), column)
    frm = order(text) or to
    if not frm or not to or len(a[4 if frm != "ymd" else 1]) != 4:
        return None
    got = dict(zip(frm, (a[1], a[3], a[4]), strict=True))
    wide = dict(zip(to, (b[1], b[3], b[4]), strict=True))
    try:
        day = _dt.date(int(got["y"]), int(got["m"]), int(got["d"]))
    except ValueError:
        return None
    full = all(len(m[k]) == 2 for t in column for m in [_DAY.fullmatch(t)] for k in (3, 4 if to == "ymd" else 1))
    part = {"y": str(day.year)[-len(wide["y"]):], "m": f"{day.month:02d}" if full else str(day.month), "d": f"{day.day:02d}" if full else str(day.day)}
    return b[2].join(part[k] for k in to)


def _column(ws, cell) -> list:
    """The texts of the cells over and under a cell, and of itself."""
    return [v for r in range(max(1, cell.row - 200), cell.row + 200) for v in [_val(ws, r, cell.column)] if isinstance(v, str)]


def _two_periods(ws, cell, d: tuple, P) -> list:
    """The two headings next to a cell in one direction, when they are periods of one length that follow each other."""
    two = [_val(ws, cell.row + d[0] * k, cell.column + d[1] * k) if cell.row + d[0] * k > 0 < cell.column + d[1] * k else None for k in (1, 2)]
    if not all(isinstance(v, (str, _dt.date)) and not _formula(v) for v in two):
        return []
    a, b = (P.read(v) for v in two)
    return two if a and b and a.kind == b.kind == "cal" and a.span == b.span and abs(a.end - b.end) == a.span else []


# ------------------------------------------------------------------------------------------------ colours
def _key(color) -> str:
    """A colour as text; "" for the black that a cell has when nobody chose one."""
    if color is None:
        return ""
    kind = getattr(color, "type", "")
    if kind == "rgb":
        k = str(color.rgb or "")[-6:].upper()
        return "" if k == "000000" else k
    if kind == "theme":
        return "" if color.theme == 1 and not color.tint else f"theme{color.theme}{color.tint or 0:+.2f}"
    return "" if getattr(color, "indexed", 64) in (0, 8, 64) else f"indexed{color.indexed}"


def _ink(cell) -> str:
    return _key(cell.font.color if cell.font is not None else None)


def _paint(cell) -> str:
    f = cell.fill
    return (_key(f.fgColor) or "black") if f is not None and f.fill_type == "solid" else ""


def _role(v, title: str = "") -> str:
    """input, link (it reads another sheet), formula or text."""
    if _formula(v):
        t = str(_text(v))
        return "link" if any(s is not None and not R._same(s, title) for s, *_ in R.refs(t)) else "formula"
    return "input" if _num(v) and not (isinstance(v, int) and 1900 <= v <= 2100) else "text"


class Colours:
    """The colour each kind of cell has in this workbook: {role: (key, a cell that has it)}; a role is missing when there is no clear habit."""

    def __init__(self, wb):
        self.ink, self.paint = {}, {}
        inks, paints, some = {}, {}, {}
        for ws in wb.worksheets:
            for n, x in enumerate(list(ws._cells.values())):
                if n > 20000:
                    break
                role = _role(getattr(x, "value", None), ws.title) if getattr(x, "value", None) is not None else "text"
                if role == "text":
                    continue
                for counts, key in ((inks, _ink(x)), (paints, _paint(x))):
                    counts.setdefault(role, Counter())[key] += 1
                    some.setdefault((role, counts is inks, key), x)
        for counts, out, ink in ((inks, self.ink, True), (paints, self.paint, False)):
            for role, seen in counts.items():
                key, n = seen.most_common(1)[0]
                if role == "input" and key:
                    worked = counts.get("formula", Counter()) + counts.get("link", Counter())
                    if n < 3 or n < .6 * sum(seen.values()) or worked[key] > .15 * sum(worked.values()):
                        continue
                elif role == "input" or n < .5 * sum(seen.values()) or role == "link" and n < 3:
                    continue
                out[role] = key, some[role, ink, key]


def colours(wb) -> Colours:
    got = getattr(wb, "_colours", None)
    if got is None:
        got = wb._colours = Colours(wb)
    return got


def recolour(ws, cell, was: str, now: str) -> None:
    """The cell held a `was` and holds a `now`: a colour that said so is changed for that of the new kind. A colour of somebody's own stays."""
    if was == now or "text" in (was, now):
        return
    has = colours(ws.parent)
    inks = {**has.ink, **_row_ink(ws, cell)}
    if "input" not in inks and "input" not in has.paint and "link" not in inks:
        return
    ink = _ink(cell)
    if now in inks or inks.get(was, ("",))[0]:
        usual = {inks[was][0]} if was in inks else set()
        if ink in usual or not ink and was != "input":
            _dye(cell, inks.get(now, ("", None))[1] if inks.get(now, ("",))[0] else None)
    if "input" in has.paint:
        own, mine = _paint(cell), has.paint["input"][0]
        if now == "input" and not own:
            cell.fill = copy(has.paint["input"][1].fill)
        elif was == "input" and own == mine:
            from openpyxl.styles import PatternFill
            cell.fill = PatternFill()


def _row_ink(ws, cell) -> dict:
    """The colour of the typed figures of this one row, where all of them have it and no formula does: six actual months in blue, the plan in black."""
    row = [(x, _role(x.value, ws.title)) for x in _line(ws, cell.row, cell.column)]
    typed = {_ink(x) for x, role in row if role == "input"}
    if len(typed) != 1 or "" in typed or sum(role == "input" for _, role in row) < 2 or any(_ink(x) in typed for x, role in row if role != "input"):
        return {}
    return {"input": (*typed, next(x for x, role in row if role == "input"))}


def _dye(cell, like) -> None:
    f = copy(cell.font)
    f.color = copy(like.font.color) if like is not None else None
    cell.font = f


def _dress(ws, cell, beside: list) -> bool:
    """An empty cell looks like the figures beside it: all of it where those two look the same, else what isn't a border or a fill. False when it has a look of its own."""
    a, b = beside
    if cell.has_style and (cell.number_format != "General" or _ink(cell) or _paint(cell)):
        if cell.number_format == "General":
            cell.number_format = a.number_format
        return False
    if (_paint(a), a.border) == (_paint(b), b.border):
        R.copy_style(a, cell)
        return True
    for k in ("font", "alignment", "protection"):
        setattr(cell, k, copy(getattr(a, k)))
    cell.number_format = a.number_format
    return True


# ------------------------------------------------------------------------------------------------ out of line with the row
def _signs(ws, cell, v, old) -> Note | None:
    """A figure whose sign is not that of the rest of its row, or not that of the figure it replaces. Rates and changes go both ways."""
    if not _num(v) or not v or percent(cell.number_format):
        return None
    where = f"{ws.title}!{cell.coordinate}"
    row = [x for x in _line(ws, cell.row, cell.column) if _num(x.value) and x.value and not percent(x.number_format)]
    if row:
        if all(x.value * v < 0 for x in row) and (len(row) > 1 or _num(old) and old * v < 0) and _by_row(ws, cell, row):
            word, other = ("negative", "positive") if row[0].value < 0 else ("positive", "negative")
            return Note("look", where, f"is {other}", f"and the other figures of its row are {word} ({', '.join(f'{x.coordinate} {shown(x.value)}' for x in row[:3])}): check the sign. It was written as given")
        return None
    if _num(old) and old < 0 < v:
        return Note("look", where, f"was {shown(old)} and is {shown(v)} now", "so its sign changed: check that this is meant. It was written as given")
    return None


def _size(ws, cell, v, old=None) -> Note | None:
    """A figure of quite another size than all others of its row: thousands typed as units."""
    if not _num(v) or not v or percent(cell.number_format):
        return None
    near, unit = [abs(x) for x in (old, *(x.value for x in _line(ws, cell.row, cell.column))) if _num(x) and x], None
    if near and not _fits(v, near, 300) and abs(v) > max(near):
        unit = _unit_of(ws, cell, None)
    if unit and unit[1] > 1 and _fits(v / unit[1], near) and max(near) < 30 * min(near):           # 1,500,000 into a row of 1,200 in USD k
        return Note("look", f"{ws.title}!{cell.coordinate}", f"is {shown(v)}", f"and the figures there are in \"{unit[2]}\": check the unit, for the full amount would be {shown(_tidy(v / unit[1]))} there. It was written as given")
    row = [x for x in _line(ws, cell.row, cell.column) if _num(x.value) and x.value and not percent(x.number_format)]
    sizes = [abs(x.value) for x in row]
    if len(sizes) < 2 or max(sizes) > 30 * min(sizes) or min(sizes) / 300 < abs(v) < 300 * max(sizes) or not _by_row(ws, cell, row):
        return None
    return Note("look", f"{ws.title}!{cell.coordinate}", f"is {shown(v)}", f"and the other figures of its row lie between {shown(min(sizes))} and {shown(max(sizes))}: check the unit. It was written as given")


# ------------------------------------------------------------------------------------------------ formulas
def separators(text: str) -> str:
    """=SUM(A1;B1) with the commas a workbook is stored with, and 1,5 in it as 1.5. A ; between { } parts the rows of an array and stays."""
    if ";" not in text:
        return text
    out, quote, curly, deep, found = [], "", 0, 0, False
    for ch in text:
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "{}":
            curly += 1 if ch == "{" else -1
        elif ch in "()":
            deep += 1 if ch == "(" else -1
        elif ch == ";" and not curly and deep:
            found = True
            ch = "\0"
        out.append(ch if quote or ch != "," or curly else "\1")
    if not found:
        return text
    s = "".join(out)
    if re.search("\1(?!\\d)|(?<!\\d)\1", s):                          # commas that part arguments as well: neither way of writing
        return text
    return s.replace("\1", ".").replace("\0", ",")


# ------------------------------------------------------------------------------------------------ all of it
def read(ws, cell, value, like=None, same: bool = False) -> tuple:
    """(what to store, a number format or None, [Note]). like: the cell it goes on from; same: that one is the same thing in another period, so an empty cell is a
    rate where that one is. Unclear when it can't be told what was meant."""
    from meshpool_harness import xl_edit as XE
    if _formula(value):
        new = separators(value) if isinstance(value, str) else value
        return new, None, [] if new == value else [Note("read", f"{ws.title}!{cell.coordinate}", f"holds {new}", "as a workbook is stored with commas between arguments")]
    head = _heading(ws, cell, value, like)
    if head is not None:
        return head, None, [] if head == value else [Note("read", f"{ws.title}!{cell.coordinate}", f"says {head if isinstance(head, str) else head.strftime('%Y-%m-%d')}", "the way the headings beside it are written" if _DAY.fullmatch(str(head)) is None else "the way the dates of its column are written")]
    fmt = cell.number_format or "General"
    if fmt == "General" and cell.value is None and like is not None and (same or not percent(like.number_format)):
        fmt = like.number_format or "General"
    kind = cell.value if cell.value is not None else getattr(like, "value", None)
    figure = _num(kind) or _formula(kind) or fmt not in ("General", "@") and not _dated(fmt)
    code, notes = None, []
    if isinstance(value, str) and value.strip()[:1] == "'":            # '450: text, on purpose
        value, code = XE.typed(value, cell, like)
    elif isinstance(value, str):
        if figure and not XE._is_code(cell.value):
            point = re.fullmatch(r"(\D*\d{1,3})\.(\d{3})(\D*)", _plain(value))
            n, near = XE._as_number(re.sub(r"[^\d.]", "", _plain(value)), "", True) if point else None, _near(ws, cell)
            if n and not percent(fmt) and not _fits(n[0], near) and _fits(n[0] * 1000, near, 10):       # 1.500 among figures like 1,200: the point parts the thousands
                got = read(ws, cell, point[1] + point[2] + point[3], like, same)
                return got[0], got[1], [*got[2], Note("read", f"{ws.title}!{cell.coordinate}", f"holds {shown(got[0])}", f"its point read as the one between thousands, by the figures beside it (given: {value.strip()})")][-1:]
            got = _amount(ws, cell, value, like) or _money(ws, cell, value, like)
            if got:
                return got[0], None, [got[1]]
            n = _plain_number(ws, cell, value, like, fmt) if fmt != "@" and not _dated(fmt) else None
            if n is not None:
                return n, None, [Note("read", f"{ws.title}!{cell.coordinate}", "holds " + (f"{shown(_tidy(n * 100))}%" if percent(fmt) else shown(n)), f"100 bps being 1% (given: {value.strip()})")] if _BPS.fullmatch(_plain(value)) else []
        t = re.sub(r"[\u200e\u200f\u061c\u00a0\u202f]", " ", value).strip().translate(XE._DIGITS)
        sure = t.rstrip(" )").endswith("%") or t.startswith("%")
        plain = _pointed(t) if _comma(t) == "sure" and "%" not in t else _dots(t, figure and not XE._is_code(cell.value))
        if sure and plain.rstrip(" )").endswith("%") and in_hundreds(ws, cell, like):
            n = XE._as_number(plain.replace("%", ""), "", True)
            if n:
                return n[0], None, []
        value, code = XE.typed(plain if plain != t else value, cell, like)
        if sure:
            return value, code, []
    if _num(value) and figure and fmt != "@" and not _dated(fmt):
        value, note = _rate(ws, cell, value, like, fmt)
        notes = [note] if note else []
    return value, code, notes


def into_list(ws, cell, value, up) -> list:
    """A value in a new line of a list, whose cell has the look of the line above it already (`up`). [Note]"""
    from meshpool_harness import xl_edit as XE
    if _no_rate(ws, value, up) and cell.number_format == up.number_format:
        cell.number_format, up, value = "General", None, _bracketed(value)                    # its format is only that of the line above
    elif cell.number_format == "General" and _only_rate(ws, cell, value, up):
        up = None
    try:
        cell.value, fmt, notes = read(ws, cell, value, up)
    except Unclear as e:
        cell.value, fmt, notes = value, None, [Note("look", f"{ws.title}!{cell.coordinate}", "holds words, not a number", str(e))]
    if fmt:
        cell.number_format = fmt
    if up is not None and _formula(up.value):
        recolour(ws, cell, _role(up.value, ws.title), _role(cell.value, ws.title))
    XE.make_room(ws, cell)
    return notes


def _word_over_figure(ws, cell, v: str) -> bool:
    """A text with digits in it over a number that formulas read: they would show an error or leave it out. n/a says itself what it is, and 2026E is a heading."""
    from meshpool_harness import xl_periods as P
    return bool(re.search(r"\d", _plain(v))) and v.strip()[:1] != "'" and cell.number_format != "@" and P.read(v) is None and _readers(ws, cell)[2] > 0


def put(ws, cell, value) -> list:
    """The value typed into the cell the way this workbook is kept. [Note]"""
    from meshpool_harness import xl_edit as XE
    old, was = cell.value, _role(cell.value, ws.title)
    beside = _model(ws, cell) if old is None and value not in (None, "") else []
    up = XE.above(ws, cell)
    if old is None and not beside and cell.number_format == "General" and up is not None:
        if _no_rate(ws, value, up):
            up, value = None, _bracketed(value)
        elif _only_rate(ws, cell, value, up):
            up = None
    try:
        v, fmt, notes = read(ws, cell, value, beside[0] if beside else up, bool(beside))
    except Unclear as e:
        if old is not None:
            return [Note("left", f"{ws.title}!{cell.coordinate}", "was not written", str(e))]
        v, fmt, notes = value, None, [Note("look", f"{ws.title}!{cell.coordinate}", "holds words, not a number", str(e))]
    if beside and _figure(v) and not isinstance(v, (_dt.date, _dt.datetime)):
        if _dress(ws, cell, beside):
            was = _role(beside[0].value, ws.title)
        fmt = None if cell.number_format != "General" else fmt
    elif old is None and _num(v) and not cell.has_style:
        over = _side(ws, cell.row, cell.column, "col")              # one more input under the others
        if over and all(_role(x.value) == "input" for x in over) and _ink(over[0]) == _ink(over[1]) == colours(ws.parent).ink.get("input", (None,))[0]:
            _dye(cell, over[0])
    elif old is None and isinstance(v, (str, _dt.date, _dt.datetime)) and notes and notes[0].said.startswith("says ") and not cell.has_style:
        side = next((x for k in (-1, 1) if cell.column + k > 0 for x in [_at(ws, cell.row, cell.column + k)] if x is not None and x.value is not None), None)
        if side is not None:
            R.copy_style(side, cell)
    if _num(old) and isinstance(v, str) and not _formula(v) and v.strip() and _word_over_figure(ws, cell, v):
        return [Note("left", f"{ws.title}!{cell.coordinate}", "was not written", f"{v.strip()[:40]!r} is text and not a number, and formulas read the {shown(old)} that stands there: give the number alone")]
    cell.value = v
    if _formula(old) or _formula(v):
        ws.parent._typed = getattr(ws.parent, "_typed", 0) + 1
    if fmt:
        cell.number_format = fmt
    if (now := _role(v, ws.title)) != was:
        recolour(ws, cell, was, now)
    if not any(n.kind == "read" for n in notes) or _num(v):
        new = any(n.kind == "read" for n in notes)
        notes += [n._replace(why=n.why.removesuffix(". It was written as given")) if new else n for n in (_signs(ws, cell, v, old), _size(ws, cell, v, old)) if n][:1]
    XE.make_room(ws, cell)
    return notes
