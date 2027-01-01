"""Formulas inside a list that look over all of it, when a line comes in behind its last one: a rank, a share of the largest or of the sum, doubles.

=RANK(B3,$B$2:$B$5) has to end on the new line, the running total =SUM($B$2:B5) in row 5 must not. Both may end on the last line. The running one goes along
with the line above it. Lines that read the same rows belong together, be it the whole list or a block at its end, such as a year: all of them are made
longer, or all of them are named and left. One formula alone in the list, such as the sum of a quarter in its first line, is named and left."""
from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from meshpool_harness import xl_refs as R


class Area(NamedTuple):
    first: int
    last: int
    fixed: bool                                       # $B$2
    runs: bool                                        # :B5, a row without $
    cols: tuple


def _text(ws, r: int, c: int) -> str:
    v = getattr(ws._cells.get((r, c)), "value", None)
    v = getattr(v, "text", v)
    return v if R._is_formula(v) else ""


@lru_cache(maxsize=8)                                 # a formula and the one above it, asked for more than once
def _areas(text: str, title: str) -> tuple[str, list]:
    """(the formula without its references, each range of rows in it; None for one on another sheet)"""
    out = []
    for m in R._REFS.finditer(text):
        if m["skip"] or not m["r2"]:
            continue
        here = R._same(R._sheet_of(m) or title, title)
        out.append(Area(int(m["r1"]), int(m["r2"]), bool(m["a1"]), not m["a2"], (R._number(m["c1"]), R._number(m["c2"]))) if here else None)
    return R._REFS.sub(lambda m: m[0] if m["skip"] else "#", text).replace(" ", ""), out


def _beside(ws, rows, r: int, c: int, text: str, at=(-1, 1)) -> list:
    """The ranges of the same formula in the line above, or else below."""
    shape = _areas(text, ws.title)[0]
    for k in at:
        if r + k in rows and ":" in (t := _text(ws, r + k, c)):
            other, areas = _areas(t, ws.title)
            if other == shape:
                return areas
    return []


def goes_along(ws, first: int, r: int, c: int) -> bool:
    """The formula in line r reads the lines so far, as the one above it does: =SUM($B$2:B5) under =SUM($B$2:B4)."""
    mine = _areas(text := _text(ws, r, c), ws.title)[1]
    beside = _beside(ws, range(first, r), r, c, text)
    return bool(beside) and all(a == b or a is not None and b is not None and a.last == r and b.last == r - 1 for a, b in zip(mine, beside, strict=False))


def _word(v) -> str:
    return "" if v is None or R._is_formula(getattr(v, "text", v)) else str(v).strip().casefold()


def _labels(ws, first: int, last: int, span) -> dict:
    """{column: what each line of the block first..last says there, and the lines above it don't}: 2026 under lines of 2025."""
    def val(r, c):
        return _word(getattr(ws._cells.get((r, c)), "value", None))
    out = {}
    for c in span:
        if (v := val(first, c)) and {val(r, c) for r in range(first, last + 1)} <= {v, ""} and next((x for r in range(first - 1, 0, -1) if (x := val(r, c))), "") != v:
            out[c] = v
    return out


CLOSED = "the new line too: that is wrong where they are about a closed period, such as one year"


def in_one_block(ws, first: int, last: int, span, values, coming) -> int:
    """How many of the lines to come go into the same block as the new line `values`, where the last line reads only its own block."""
    starts = {a.first for c in span for a in _areas(_text(ws, last, c), ws.title)[1] if a is not None and a.last == last and a.first > first}
    label = {c - span[0]: v for a in starts for c, v in _labels(ws, a, last, span).items()}
    label = {j: _word(values[j]) or v if j < len(values) else v for j, v in label.items()}
    return next((n for n, w in enumerate(coming) if any(j < len(w) and _word(w[j]) not in ("", v) for j, v in label.items())), len(coming))


class Inside:
    """What the formulas of lines first..last, and of the new ones after them, mean by a range that ends on the last line. Asked before any range is changed.
    whole: {(row, column): {which of its ranges is made longer}}; open: [(row, column)] that nobody can tell."""

    def __init__(self, ws, first: int, last: int, span, starts, new):
        self.ws, self.whole, self.open = ws, {}, []
        rows = range(first, last + 1)
        runs: dict = {}
        for c in span:
            same: dict = {}                           # {(first row, columns): {line: which of its ranges}}
            for r in rows:
                if ":" in (t := _text(ws, r, c)) and str(last) in t:
                    self._look(r, c, _areas(t, ws.title)[1], _beside(ws, rows, r, c, t, (-1,)), last, span, runs, same)
            for (a, _), lines in same.items():
                # a block takes in a line that says 2026 as the others do, or says nothing there, not one that says 2027
                fits = a <= min(lines) and all(_word(getattr(ws._cells.get((new[0], k)), "value", None)) in ("", v) for k, v in _labels(ws, a, last, span).items())
                whole = len(lines) > 1 and (a in starts or fits)     # one formula alone may be the sum of a quarter: nobody can tell
                for r, which in lines.items():
                    if whole:
                        self.whole.setdefault((r, c), set()).update(which)
                    elif (r, c) not in self.open:
                        self.open.append((r, c))
            for r in new:
                if ":" not in (t := _text(ws, r, c)):
                    continue
                shape, mine = _areas(t, ws.title)
                up = next((k for k in (last, last - 1) if k in rows and ":" in _text(ws, k, c) and _areas(_text(ws, k, c), ws.title)[0] == shape), 0)
                for i, a in enumerate(mine):
                    if a is None or not last <= a.last < r or a.cols[0] <= c <= a.cols[1] or not span[0] <= a.cols[0] <= a.cols[1] <= span[-1]:
                        continue                      # it has its end, or adds up what is over it in its own column
                    if i in self.whole.get((up, c), ()):
                        self.whole.setdefault((r, c), set()).add(i)
                    elif i not in runs.get((up, c), ()) and (r, c) not in self.open:
                        self.open.append((r, c))

    def _look(self, r: int, c: int, mine: list, above: list, last: int, span, runs: dict, same: dict) -> None:
        for i, a in enumerate(mine):
            if a is None or a.last != last or not span[0] <= a.cols[0] <= a.cols[1] <= span[-1]:
                continue
            b = above[i] if i < len(above) else None
            if b is not None and b.last == last - 1 and (b.first == a.first or b.first == a.first - 1 and not a.fixed) or (
                    r == last and a.fixed and a.runs and (b is None or b.last != last)):
                runs.setdefault((r, c), set()).add(i)         # it goes along with its line: the lines so far, the last three
            else:
                same.setdefault((a.first, a.cols), {}).setdefault(r, set()).add(i)

    def said(self, last: int, new: int) -> list[str]:
        """The cells that were left because nobody can tell, a column at a time, and the columns whose lines take the new one in."""
        out, by = [], {}
        longer = sorted({c for r, c in self.whole if r <= last})
        if longer:
            at = {c: [r for r, k in self.whole if k == c and r <= last] for c in longer}
            out.append(", ".join(f"{L}{min(at[c])}:{L}{max(at[c])}" for c in longer[:4] if (L := R.name_of("col", c)))
                       + (f" and {len(longer) - 4} more columns" if len(longer) > 4 else "") + f" now read {CLOSED}")
        for r, c in sorted(self.open, key=lambda k: (k[1], k[0])):
            runs = by.setdefault(c, [])
            if runs and runs[-1][1] == r - 1:
                runs[-1][1] = r
            else:
                runs.append([r, r])
        for c, runs in by.items():
            L = R.name_of("col", c)
            where = ", ".join(f"{L}{a}" + (f":{L}{b}" if b > a else "") for a, b in runs[:4])
            one = len(runs) == 1 and runs[0][0] == runs[0][1]
            out.append(f"{where} ({_text(self.ws, runs[0][0], c)[:60]}) still end{'s' if one else ''} on row {last}, as it can't be told whether "
                       f"{'it means' if one else 'they mean'} the new line too: make {'it' if one else 'them'} end on row {new} if so")
        return out


def filled_down(ws, first: int, src: int, c: int, to: str) -> str:
    """The formula of line src for the cell `to`. A range that the line above or below src reads just the same, with or without $, stays as it is."""
    from openpyxl.formula.translate import Translator
    text = _text(ws, src, c)
    new = Translator(text, f"{R.name_of('col', c)}{src}").translate_formula(to)
    beside = [_beside(ws, range(first, src + 2), src, c, text, (k,)) for k in (-1, 1)] if ":" in text else []
    same = [a is not None and not (a.fixed and not a.runs) and any(i < len(b) and b[i] is not None and (a.first, a.last) == (b[i].first, b[i].last) for b in beside)
            for i, a in enumerate(_areas(text, ws.title)[1])]
    if not any(same):
        return new
    was, n = [m[0] for m in R._REFS.finditer(text) if not m["skip"] and m["r2"]], [-1]

    def sub(m):
        if m["skip"] or not m["r2"]:
            return m[0]
        n[0] += 1
        return was[n[0]] if same[n[0]] else m[0]
    return R._REFS.sub(sub, new)
