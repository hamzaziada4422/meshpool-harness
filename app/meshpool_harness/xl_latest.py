"""The latest value of a column in the total row of a list: Total | =SUM(C2:C4) | =E4, where column E is the running
balance or its words (a currency, a status). =E4 is no sum of the lines: when a line is added it shows the new one's, or stays."""
from __future__ import annotations

import datetime
import re

from openpyxl.utils import column_index_from_string

from meshpool_harness import xl_refs as R
from meshpool_harness.xl_edit import _SUMMARY, _letter, is_total_name

_MEAN = re.compile(r"(?i)average|mean|متوسط")
_NOW = re.compile(r"(?i)(?:(?:closing|ending|current|latest)(?:\s+\w+)?|(?:\w+\s+)?(?:now|to date|so far)"      # Closing balance, Stock now
                  r"|\w+\s+(?:ال)?(?:ختامي|حالي|نهائي)|\w+\s+الآن)\s*:?")


def _text(ws, r: int, c: int):
    v = getattr(ws._cells.get((r, c)), "value", None)
    return getattr(v, "text", v)


def is_words(v) -> bool:
    """A typed value that nobody adds up: a date, a code (007), or text, which + turns into #VALUE!."""
    return isinstance(v, datetime.date) or isinstance(v, str) and v != "" and not R._is_formula(v) and not re.fullmatch(r"(?!\s*0\d)\s*[-+]?[\d,]*\.?\d+\s*%?\s*", v)


def words_at(ws, r: int, c: int) -> bool:
    return is_words(_text(ws, r, c))


def is_number(ws, r: int, c: int) -> bool | None:
    """The cell holds a plain number, typed or worked out here (nothing is stored for a new formula yet). False: nobody
    adds it up (words, a code, TRUE, a date). None: not sure (a time, a rate, a VLOOKUP)."""
    from openpyxl.styles.numbers import is_date_format, is_datetime
    from meshpool_harness.xl_eval import Calc, deep
    v = raw = _text(ws, r, c)
    fmt = ws._cells[(r, c)].number_format if raw is not None else ""
    if "%" in fmt or is_date_format(fmt):
        return None if "%" in fmt or is_datetime(fmt) == "time" else False
    if R._is_formula(raw):
        wb = ws.parent
        before = {s.title: set(s._cells) for s in wb.worksheets}
        try:
            v = deep(lambda: Calc(wb, wb, fresh=True).cell(ws.title, f"{_letter(c)}{r}"))
        except Exception:  # noqa: BLE001 - a function it does not know
            return None
        finally:
            for s in wb.worksheets:                       # reading an empty cell makes one
                for k in set(s._cells) - before[s.title]:
                    del s._cells[k]
    if isinstance(v, bool) or is_words(v):
        return False
    if not isinstance(v, (int, float)):
        return None
    dated = raw is not v and v > 20000 and any(            # a date plus days, not shown as a date
        r2 is None and s is None and isinstance(_text(ws, r1, column_index_from_string(c1)), datetime.date) for s, c1, r1, _, r2, _ in R.refs(raw))
    return None if dated else True


def _runs(ws, r: int, c: int) -> bool:
    """The formula goes on from the lines above: =E3+C4-D4, or =SUM(B$2:B4)."""
    v = _text(ws, r, c)
    return R._is_formula(v) and any((s is None or R._same(s, ws.title)) and (r1 < r and c1 == _letter(c) or r2 is not None and r1 <= r <= r2 and "$" in t)
                                    for s, c1, r1, _, r2, t in R.refs(v))


def _of_its_line(v, r: int) -> bool:
    """=C2-D2 or =B2*C2: worked out from the cells of its own line alone, so the lines can be added up."""
    return R._is_formula(v) and all(r1 == r and r2 in (None, r) for _, _, r1, _, r2, _ in R.refs(v)) \
        and not re.search(r"(?<![A-Za-z$\d.])\d", v)


def _shows_now(row: dict, c: int) -> bool:
    """The name to the left of the cell says that it is the value at the end."""
    names = [v for k, v in sorted(row.items()) if k < c and isinstance(v, str) and v.strip() and not R._is_formula(v)]
    return bool(names and _NOW.fullmatch(names[-1].strip()))


def single_refs(ws, area, at: int, groups: set, around: dict, totals: set) -> tuple[list, list, list, list]:
    """The cells (row, column) around the list that are nothing but its last line's cell, =C3, by what becomes of them now
    that there is a line in row at. latest: they show the new line's. sums: Total | =B2 over the only line of the list,
    surely a number, is its sum. stay: it cannot be told. first: the only value so far may as well be meant as the first
    one (Opening balance, Original loan), so the cell is left as it is."""
    latest, sums, stay, first = [], [], [], []
    for r, row in around.items():
        for c, v in row.items():
            v = getattr(v, "text", v)
            m = re.fullmatch(rf"=\s*\+?\s*\$?{_letter(c)}\$?(\d+)\s*", v, re.I) if isinstance(v, str) else None
            n = int(m.group(1)) if m else 0
            if not area.first <= n <= area.last or any(_text(ws, k, c) not in (None, "") for k in range(n + 1, area.last + 1)):
                continue
            summed = any(_SUMMARY.search(str(getattr(x, "text", x))) for k, x in row.items() if k != c)      # where it means one
            several = n > max((g for g in groups if g <= n), default=n)
            alone = not several or all(_text(ws, k, c) in (None, "") for k in range(area.first, n))
            if alone and r not in totals and not _shows_now(row, c):
                first.append((r, c))
            elif _runs(ws, n, c) or _runs(ws, at, c) or r in totals and several:
                latest.append((r, c))
            elif r not in totals:
                continue
            elif (number := is_number(ws, n, c)) is False or summed and not _of_its_line(_text(ws, n, c), n):
                latest.append((r, c))
            elif number and area.first == area.last and is_total_name(row) and not _MEAN.search(str(row)):
                sums.append((r, c))
            else:                                         # also the only line of its group
                stay.append((r, c))
    return latest, sums, stay, first


def show_latest(ws, cells: list, at: int) -> list[str]:
    """Point those cells at the new line in row at. Returns what to say about it."""
    said = []
    for r, c in cells:
        L = _letter(c)
        n, new = int(re.search(r"\d+", _text(ws, r, c)).group()), _text(ws, at, c)
        words = isinstance(new, bool) or isinstance(new, str) and not R._is_formula(new)
        if new not in (None, "") and (not words or is_number(ws, n, c) is False):
            ws._cells[(r, c)].value = re.sub(r"\d+", str(at), _text(ws, r, c))
            said.append(f"cell {L}{r} that shows the latest value of column {L} now reads {L}{at}")
        else:
            said.append(f"cell {L}{r} that shows the latest value of column {L} still reads an earlier row, as the new one has none")
    return said
