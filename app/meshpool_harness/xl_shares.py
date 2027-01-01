"""A number typed right behind a sum, when a line goes into what is added up: =SUM(B2:B4)/3 is an average until a fourth line stands there.

Excel makes the range longer and leaves the 3. `Shares` looks at every such formula before the lines go in (add_row, insert_rows, insert_columns, add_like) and
once more when all steps are done. The number is raised only where it was the number of the lines that hold a figure, and what it is called doesn't say
otherwise; that is said. Everywhere else the cell is named and the number stays: /2 over three lines may be a half, and /12 a month."""
from __future__ import annotations

import re

from engines.sheets import words as W
from meshpool_harness import xl_refs as R
from meshpool_harness.xl_counts import Counts
from meshpool_harness.xl_like import Node, _walk, tree

STEPS = frozenset(("add_row", "insert_rows", "insert_columns", "add_like"))
_MAY = re.compile(r"[/*]\s*\(?\s*\d|\d\s*%?\s*\*")
_UNITS = frozenset((7, 12, 24, 52, 60, 100, 360, 365, 366))                    # months, weeks, days: they don't count lines by themselves
_MEAN = re.compile(r"\b(?:average|avg|mean|per|each|durchschnitt\w*|mittel\w*|schnitt|je|pro|moyenne?s?|par|promedio|media|medio|por|cada)\b|متوسط|معدل|لكل")
_HALF = re.compile(r"\b(?:half|halves|halb\w*|halfte|hälfte|moitie|moitié|demi\w*|mitad|meta|metà|share|anteil|part)\b|نصف|حصة")


class Shares:
    def __init__(self, wb):
        self.wb, self.was = wb, {}
        for ws, c, text in _formulas(wb):
            if (got := self._read(ws, c, text)) is not None:
                self.was[id(c)] = (c, _shape(text), got, [[self._lines(x[2], axis) for axis in (0, 1)] for x in got])

    # ------------------------------------------------------------------ what stands there
    def _read(self, ws, c, text: str) -> list | None:
        """[(the operator, the typed number, the areas added up, whether they stand in the formula itself)]"""
        if not _MAY.search(text):
            return None
        node, out = tree(text), []
        for n in _walk(node) if node is not None else ():
            if n.kind != "op" or n.name != "3":
                continue
            kids, ops = n.parts[::2], ["*", *(str(x).strip() for x in n.parts[1::2])]
            sums = [(a, own) for k, op in zip(kids, ops) if op == "*" for a, own in [self._sum(k, ws, c)] if a]
            if len(sums) != 1:
                continue
            for k, op in zip(kids, ops):
                leaf = _typed(k)
                if leaf is not None:
                    out.append((op, float(str(leaf).strip().rstrip("%")) / (100 if "%" in str(leaf) else 1), *sums[0], leaf))
        return [(*x[:4], node, x[4]) for x in out] or None

    def _sum(self, k, ws, c, deep: int = 0) -> tuple:
        """(the areas that =SUM(B2:B4) adds up, True), or those of the one cell it names or of (SUM(B2:B4)+B7), and False."""
        while isinstance(k, Node) and k.kind in ("par", "un") and len(k.kids) == 1:
            k = k.kids[0]
        if not isinstance(k, Node):
            return [], False
        if k.kind == "call" and (k.name == "SUM" or k.name == "SUBTOTAL" and len(k.kids) > 1 and str(k.kids[0]).strip() in ("9", "109")):
            areas = [self._area(str(a), ws, c) for a in (k.kids if k.name == "SUM" else k.kids[1:])]
            return ([], False) if None in areas or not any(a[1] != a[3] or a[2] != a[4] for a in areas) else (areas, True)
        if k.kind == "add" and not deep:
            areas = [a for t in k.kids for a in self._sum(t, ws, c)[0] or [self._area(str(t), ws, c)] if a]
            return (areas, False) if any(a[1] != a[3] or a[2] != a[4] for a in areas) else ([], False)
        if k.kind == "leaf" and not deep and (at := self._area(str(k), ws, c)) is not None and at[1:3] == at[3:]:
            home = next((w for w in self.wb.worksheets if R._same(w.title, at[0])), None)
            cell = home._cells.get(at[1:3]) if home is not None else None
            text = _text(cell)
            node = tree(text) if text else None
            if node is not None and node.kids:
                return self._sum(node.kids[0], home, cell, 1)[0], False
        return [], False

    def _area(self, text: str, ws, c):
        """(sheet, first row, first column, last row, last column)"""
        a = Counts(self.wb, ws, R.Map("row", 1, 1))._area(text, ws.title, c) if text.strip() else None
        return (a[0], a[1], a[3], a[2], a[4]) if a else None

    def _lines(self, areas: list, axis: int) -> tuple:
        """(how many lines they have, how many of them hold a figure; None where the file is only read in part)"""
        long, full = 0, set()
        light = getattr(getattr(self.wb, "_light", None), "extra", None) or {}
        for sheet, r0, c0, r1, c1 in areas:
            ws = next((w for w in self.wb.worksheets if R._same(w.title, sheet)), None)
            long += (c1 - c0 if axis else r1 - r0) + 1
            if ws is None or ws.title in light:
                full = None
            if full is None:
                continue
            small = (r1 - r0 + 1) * (c1 - c0 + 1) <= len(ws._cells)
            for r, k in ((r, k) for r in range(r0, r1 + 1) for k in range(c0, c1 + 1)) if small else list(ws._cells):
                x = ws._cells.get((r, k))
                if r0 <= r <= r1 and c0 <= k <= c1 and _figure(x):
                    full.add((ws.title, k if axis else r))
        return long, None if full is None else len(full)

    # ------------------------------------------------------------------ once the lines are in
    def settle(self, told: str = "") -> list[str]:
        """Raises what counted the lines, and says what it did and what it left. told: the reply so far, which may name a cell already."""
        raised, asked, out = {}, {}, []
        for ws, c, text in _formulas(self.wb):
            old = self.was.get(id(c))
            if old is None or old[0] is not c or _shape(text) != old[1]:
                continue                                     # it isn't there any more, or the steps wrote another formula
            new = self._read(ws, c, text)
            if new is None or len(new) != len(old[2]):
                continue
            where, called = f"{ws.title}!{c.coordinate}", _called(ws, c)
            for (op, n, areas, own, node, leaf), had in zip(new, old[3]):
                grew = [(axis, was, now) for axis in (0, 1) for was, now in [(had[axis], self._lines(areas, axis))] if now[0] > was[0]]
                if len(grew) != 1:
                    continue
                _, (long0, full0), (long1, full1) = grew[0]
                mean, half = _MEAN.search(called), _HALF.search(called)
                num = str(leaf)
                if op == "/":
                    if n != int(n) or n < 2 or (n in _UNITS or n >= 1000) and n != (full0 or long0):
                        continue
                    sure = own and full0 == n and not half and (mean or n > 2 and n not in _UNITS)
                    if sure and full1 > full0:
                        leaf.parts[:] = [str(leaf.parts[0]).replace(num.strip(), str(full1), 1)]
                        c.value = _put(c, "=" + str(node))
                        raised.setdefault((int(n), full1), []).append(where)
                        continue
                    if not own and "typed" in told and re.search(rf"(?<!\w){re.escape(where)}(?!\d)", told):
                        continue
                    more = long1 - long0
                    gets = "one more line" if more == 1 else f"{more} more lines"
                    if full0 is not None and full0 == full1 == n:
                        t = f"by a typed {num.strip()}, and there is {gets} in its sum, with no figure yet: make it {full0 + more} once there is one, if it counts them"
                    elif (full0 or long0) == n:
                        t = f"by a typed {num.strip()}, and its sum has {gets} now: make it {full1 or long1} if it counts them"
                    else:
                        t = f"by a typed {num.strip()}, and its sum has {gets} now. It had {full0 or long0}, so that wasn't their number: does it have to change?"
                    asked.setdefault(t, []).append((where, op))
                elif 0 < n < 1 and abs(n * round(1 / n) - 1) < .02 and (n == .5 or mean or round(1 / n) == (full0 or long0)):
                    t = f"by a typed {num.strip()}, and its sum has more lines now than the {full0 or long0} it had: divide by their number instead if it is an average of them"
                    asked.setdefault(t, []).append((where, op))
        for (a, b), cells in raised.items():
            out.append(f"{_some(cells)} divided a sum of {a} lines by {a}, typed, and divide{'s' if len(cells) == 1 else ''} it by {b} now")
        for t, cells in asked.items():
            one = len(cells) == 1
            verb = ("divides" if one else "divide") if cells[0][1] == "/" else ("multiplies" if one else "multiply")
            out.append(f"{_some([w for w, _ in cells])} {verb} {t}")
        return out


def _some(cells: list) -> str:
    return ", ".join(cells[:6]) + (f" and {len(cells) - 6} more" if len(cells) > 6 else "")


def _typed(k):
    """The leaf of a number that is typed there, in brackets or not."""
    while isinstance(k, Node) and k.kind == "par" and len(k.kids) == 1:
        k = k.kids[0]
    return k if isinstance(k, Node) and (k.kind == "leaf" and k.name == "num" or k.kind == "op" and k.name == "%") and re.fullmatch(r"\s*\d+(?:\.\d*)?\s*%?\s*|\s*\.\d+\s*", str(k)) else None


def _text(c) -> str:
    v = getattr(c, "value", None)
    v = getattr(v, "text", v)
    return v if R._is_formula(v) else ""


def _put(c, text: str):
    """The value with the formula changed: an array formula stays one."""
    if isinstance(c.value, str):
        return text
    c.value.text = text
    return c.value


def _formulas(wb):
    for ws in wb.worksheets:
        for c in list(ws._cells.values()):
            if text := _text(c):
                yield ws, c, text


def _shape(text: str) -> str:
    """The formula without its references: the same before and after lines went in."""
    return re.sub(r"\s+", "", R._REFS.sub(lambda m: m[0] if m["skip"] else "#", text))


def _figure(x) -> bool:
    v = getattr(x, "value", None)
    return isinstance(v, (int, float)) and not isinstance(v, bool) or bool(_text(x))


def _called(ws, c) -> str:
    """The words on its left and above it."""
    out = []
    for dr, dc in ((0, -1), (-1, 0)):
        r, k = c.row + dr, c.column + dc
        while r > 0 and k > 0 and max(c.row - r, c.column - k) < 60:
            v = getattr(ws._cells.get((r, k)), "value", None)
            if isinstance(v, str) and not R._is_formula(v) and re.search(r"[^\W\d_]", v):
                out.append(W.norm(v) + " " + v.casefold())
                break
            r, k = r + dr, k + dc
    return " ".join(out[:1] or out)
