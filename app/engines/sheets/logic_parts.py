"""More of what a finance model has to get right, one check each (logic.py runs them): two cases that work differently, ranges that don't line
up, an empty cell read as a figure, a yearly growth over the wrong number of years, a year missing from the headings."""
from __future__ import annotations

import math
from collections import Counter

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, terms, walk



class Parts:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    def twins(self) -> None:
        """Two cases side by side whose rows are copies of each other, but for one that reads another cell."""
        b = self.b
        for t in b.tables:
            if t.of == "period" or t.down:
                continue
            for i, j in zip(t.order(), t.order()[1:]):
                rows = [(ln, ln.cells[i], ln.cells[j]) for ln in t.lines if i in ln.cells and j in ln.cells and ln.cells[i].tree is not None and ln.cells[j].tree is not None
                        and not ln.cells[i].link]
                if len(rows) < 4 or t.heads[i].period or t.heads[j].period:
                    continue
                odd = [(ln, x, y) for ln, x, y in rows if _far(x) != _far(y)]
                if len(odd) != 1:
                    continue
                ln, x, y = odd[0]
                a, c = _refs(x), _refs(y)
                if _form(x) != _form(y) or len(a) != len(c) or sum(p != q for p, q in zip(a, c)) != 1:
                    continue
                p, q = next((p, q) for p, q in zip(a, c) if p != q)
                one, two = (b.cells.get((n[1], n[2], n[3])) for n in _single(x, y, a.index(p) if a.count(p) == 1 else None))
                if one is None or two is None or one.v == two.v or W.shock(t.heads[j].text) or W.shock(t.heads[i].text):
                    continue
                self.say("odd_row", y, f"{y.f[:60]} reads {b.called(two)} ({two.where}), and {x.at} beside it reads {b.called(one)} ({one.where})",
                         "Every other row of the two columns is worked out in the same way", "Use the same formula in both")

    def ranges(self) -> None:
        """Two ranges multiplied or matched row by row that don't start or end on the same row."""
        b = self.b
        for x in b.formulas:
            if x.tree is None:
                continue
            for n in walk(x.tree):
                if n[0] != "f" or n[1] not in ("SUMPRODUCT", "SUMIF", "SUMIFS", "AVERAGEIF", "AVERAGEIFS", "XNPV", "XIRR"):
                    continue
                rs = [a for a in n[2] if a[0] == "r" and a[7]]      # inside an argument a range set back by one is last year's
                for p, q in zip(rs, rs[1:]):
                    tall = p[3] == p[5] and q[3] == q[5] and p[2] != p[4] and q[2] != q[4]
                    wide = p[2] == p[4] and q[2] == q[4] and p[3] != p[5] and q[3] != q[5]
                    if not (tall or wide) or p[1] != q[1]:
                        continue
                    a, c = ((p[2], p[4]), (q[2], q[4])) if tall else ((p[3], p[5]), (q[3], q[5]))
                    if a != c and max(a[0], c[0]) <= min(a[1], c[1]) and max(a[1], c[1]) < 1_000_000:
                        self.say("ranges", x, f"{x.f[:70]} pairs rows {a[0]} to {a[1]} with rows {c[0]} to {c[1]}" if tall else f"{x.f[:70]} pairs two ranges that start or end in different columns",
                                 "Each figure is matched with the one of another line", "Give both ranges the same first and last cell")
                        break

    def empty_reads(self) -> None:
        """A copied formula that walked off its input: it multiplies by an empty cell while its neighbour reads a figure."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or is_check(x) or any(n == ("s", "") or n[0] == "f" and n[1] in ("ISBLANK", "ISNUMBER", "N", "COUNT", "COUNTA") for n in walk(x.tree)):
                continue                                           # the formula expects an empty cell
            for n in walk(x.tree):
                if n[0] != "o" or n[1] not in "*/" or x.v not in (0, None) and x.num:
                    continue
                for m in (n[2], n[3]):
                    if m[0] != "r" or m[7] or m[1:4] in b.cells or m[1] not in b.by_sheet:
                        continue
                    for dr, dc in ((-1, 0), (0, -1)):
                        y = b.cells.get((x.sheet, x.r + dr, x.c + dc))
                        z = b.cells.get((m[1], m[2] + dr, m[3] + dc)) if y is not None and y.tree is not None and _far(y) == _far(x) else None
                        if z is not None and z.num and z.v:
                            self.say("empty_input", x, f"{x.f[:60]} reads {m[1]}!{_at(m)}, which is empty", f"{y.at} reads {z.where} ({b.called(z)}), so the reference moved when the formula was copied",
                                     "Fix the reference with $ signs")
                            return

    def compound(self) -> None:
        """A yearly growth or return over the wrong number of years: (F2/B2)^(1/5)-1 where F2 is four years after B2."""
        b = self.b
        for x in b.formulas:
            if x.tree is None:
                continue
            for n in walk(x.tree):
                if n[0] != "o" or n[1] != "^" or n[2][0] != "o" or n[2][1] != "/" or n[2][2][0] != "r" or n[2][3][0] != "r":
                    continue
                e = n[3]
                if e[0] != "o" or e[1] != "/" or e[2] != ("n", 1.0):
                    continue
                num = e[3][1] if e[3][0] == "n" else (b.cells.get(e[3][1:4]) or x).v if e[3][0] == "r" and not e[3][7] else None
                a, c = b.cells.get(n[2][2][1:4]), b.cells.get(n[2][3][1:4])
                if a is None or c is None or not isinstance(num, (int, float)):
                    continue
                line = next((u for _, u, _ in b.place.get(a.key, ()) for _, v, _ in b.place.get(c.key, ()) if u is v), None)
                p, q = self.b_period(a), self.b_period(c)
                if line is None or not p or not q or p[0] != q[0] or p[0] not in "YN" or p[1] - q[1] <= 0 or p[1] - q[1] == num:
                    continue
                self.say("years", x, f"{x.f[:60]} spreads the change over {num:g} years", f"{b.called(c)} to {b.called(a)} is {p[1] - q[1]} years", f"Use {p[1] - q[1]}")

    def headings(self) -> None:
        """A year that stands twice in the headings, or is missing between its neighbours."""
        b = self.b
        for sh in b.sheets:
            for r, row in b.by_sheet[sh].items():
                ps = [(c, x, W.period(x.v)) for c, x in sorted(row.items()) if x.r == r and x.c == c]
                ps = [(c, x, p) for c, x, p in ps if p and p[0] in "YQM"]
                if len(ps) < 4 or len({p[0] for _, _, p in ps}) != 1 or ps[-1][0] - ps[0][0] != len(ps) - 1 or any(W.actual(str(x.v)) != W.actual(str(ps[0][1].v)) for _, x, _ in ps[:0]):
                    continue
                if any(x.num and not W.period(x.v) for x in row.values()) or len({str(x.v) for _, x, _ in ps}) != len(ps) and any(isinstance(x.v, str) and W.budget(x.v) for _, x, _ in ps):
                    continue
                steps = [q[2][1] - p[2][1] for p, q in zip(ps, ps[1:])]
                top, n = Counter(steps).most_common(1)[0]
                odd = [k for k, s in enumerate(steps) if s != top]
                if top <= 0 or n < 3 or not odd or len(odd) > 2 or len(odd) == 2 and (odd[1] - odd[0] != 1 or steps[odd[0]] + steps[odd[1]] != 2 * top):
                    continue
                if len(odd) == 1 and steps[odd[0]] != 0:
                    continue                                       # a jump to a later year can be meant
                x, y = ps[odd[0] + 1][1], ps[odd[0]][1]
                self.say("headings", x, f"the heading {x.v} follows {y.v}", "The other periods of this row are one step apart", "Correct the heading")

def _refs(x: Cell) -> list:
    return [(n[1], tuple(v if fix else v - o for v, o, fix in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6]))) for n in walk(x.tree) if n[0] == "r"]


def _form(x: Cell) -> str:
    return " ".join("R" if n[0] == "r" else str(n[1]) for n in walk(x.tree))


def _single(x: Cell, y: Cell, k) -> tuple:
    a, c = ([n for n in walk(z.tree) if n[0] == "r"] for z in (x, y))
    k = next(i for i, (p, q) in enumerate(zip(_refs(x), _refs(y))) if p != q)
    return a[k], c[k]


def _at(n) -> str:
    from engines.sheets.graph import letters
    return f"{letters(n[3])}{n[2]}"
