"""One cell that is worked out unlike the cells beside it, where the sheet itself shows that they belong together. Part of logic.py.

What is compared is always the formula of a neighbour, copied into the place of the cell. No word of a label takes part in the proof. What can't be
shown to be a slip is asked, with the neighbour's formula beside it."""
from __future__ import annotations

import re
from collections import Counter
from copy import copy

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, letters, terms, walk
from engines.sheets.logic_parts import _COLOUR, copied, swapped, unsigned

_NEAR = 5                                                          # how far along a row or a column a neighbour is looked for
_ADDS = frozenset(("SUM", "SUMIF", "SUMIFS", "SUMPRODUCT", "COUNTIF", "COUNTIFS", "COUNT", "COUNTA"))
_OF_A_LIST = frozenset(("AVERAGE", "MEDIAN", "MIN", "MAX", "SUM", "STDEV", "QUARTILE", "COUNT"))


class Beside:
    def beside_unlike(self) -> None:
        """A formula, or a figure in the place of one, that differs from its neighbours: they agree with each other, and either the lines around them are
        worked out alike cell by cell, or this one leaves out a figure of its own line that each neighbour takes of its line."""
        b = self.b
        self._like: dict = {}
        told = {f["where"] for f in self.out}
        for sh in b.sheets:
            rows = b.by_sheet[sh]
            for r in sorted(rows):
                for c, x in sorted(rows[r].items()):
                    if x.r != r or x.c != c or r in b.head_rows[sh] or x.where in told or not (x.tree is not None and x.refs or x.f is None and x.v) or x.num and W.period(x.v):
                        continue
                    self._beside(x)

    # ---------------------------------------------------------------------------------------------- where the total row and the total column meet
    def corners(self) -> None:
        """The total of the year in the row of the totals: the formula of the lines above it and the formula of the months beside it give the same figure,
        and the one in the file is another. Either of the two would do, so nothing about the cell has to be guessed."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.where in told or x.tree is None or not x.num or x.tree[0] != "f" or x.tree[1] != "SUM":
                continue
            found = {}
            for down in (True, False):
                for y in self._stack(x):
                    if (y.c == x.c) == down and y.tree[0] == "f" and y.tree[1] == "SUM" and len(y.refs) == 1 and y.refs[0][7] and (y.refs[0][2] == y.refs[0][4] == y.r if down else y.refs[0][3] == y.refs[0][5] == y.c) and y.refs[0][1] == x.sheet:
                        fix = copied(x, y)
                        tree = self._parsed(fix, x) if fix else None
                        cells = b.inside(next(m for m in walk(tree) if m[0] == "r")) if tree is not None else []
                        if cells and all(z.num for z in cells) and x.key not in {z.key for z in cells}:
                            found.setdefault(down, (y, fix, sum(z.v for z in cells)))
            if len(found) < 2:
                continue
            (y, fix, a), (z, _, c) = found[True], found[False]
            near = 1e-6 * max(abs(a), abs(c), 1)
            if a and abs(a - c) <= near < abs(x.v - a):
                self.say("corner", x, f"{x.f[:70]} gives {self.show(x.v, x)}", f"Worked out like {y.at} it is {self.show(a, x)}, and worked out like {z.at} it is {self.show(a, x)} as well", f"Write {fix[:80]}", level="fault", fix=fix,
                         kind="total that counts twice" if abs(x.v) > abs(a) else "total that skips a line")

    # ---------------------------------------------------------------------------------------------- one year that takes a line more
    def _made(self, y: Cell):
        """How a formula is worked out, whatever its row and column (graph._far): asked many times for the same cell."""
        if self.b.cells.get(y.key) is not y:
            return _far(y)                                         # a formula that is only tried out in the cell
        got = self.__dict__.setdefault("_ways_of", {})
        if y.key not in got:
            got[y.key] = _far(y)
        return got[y.key]

    def one_year_adds_more(self) -> None:
        """Cash added to the capital of one year, while there is cash in every year. What only that year has (a sale, an inspection) stands empty in the others."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.where in told or x.tree is None or not x.num or x.link is not None or len(x.refs) < 2:
                continue
            row = [y for y in self._stack(x) if y.r == x.r and y.num]
            ways = Counter(self._made(y) for y in row)
            if len(row) < 2 or len(ways) != 1 or self._made(x) in ways or self._noted(x):
                continue
            y = min(row, key=lambda y: abs(y.c - x.c))
            fix = copied(x, y)
            tree = self._parsed(fix, x) if fix else None
            if tree is None:
                continue
            mine, theirs = list(terms(x.tree)), list(terms(tree))
            more = [m for m in mine if m not in theirs]
            if len(mine) != len(theirs) + 1 or any(m not in mine for m in theirs) or any(m[0] == "f" and m[1] in ("IRR", "XIRR", "NPV", "XNPV") for q in b.readers(x.key) if q.tree is not None for m in walk(q.tree)) or len(more) != 1 or more[0][1][0] != "r" or more[0][1][7]:
                continue
            sign, m = more[0]
            here = b.cells.get(m[1:4])
            others = [b.cells.get((m[1], m[2], m[3] + z.c - x.c)) for z in row]
            if here is None or not here.num or not here.v or not all(z is not None and z.num and z.v for z in others):
                continue
            self.say("adds_more", x, f"{x.f[:70]} {'adds' if sign > 0 else 'takes off'} {b.called(here)} in {here.at}, {self.show(here.v, here)}", f"{y.at} and the others of the row don't, though there is a figure for them too",
                     f"Write {fix[:80]}, or say why it is counted here alone", level="question", fix=fix, kind="formula unlike the rest of its row")

    def _answer_typed(self, x: Cell) -> None:
        """"yes" typed among formulas that answer yes or no."""
        for down in (True, False):
            g = self._peers(x, down)
            if g and len(g["peers"]) >= 3 and all(isinstance(y.v, str) and y.tree[0] == "f" and y.tree[1] == "IF" for y in g["peers"]) and x.v in {m[1] for m in walk(g["peers"][0].tree) if m[0] == "s"}:
                y, fix = g["peers"][0], copied(x, g["peers"][0])
                tree = self._parsed(fix, x) if fix else None
                if tree is not None and self._can_stand(tree, y):
                    note = self._noted(x)
                    self.say("typed", x, f"'{x.v}' is typed among answers that are worked out", f"{y.at} is {y.f[:60]}, so this one stays '{x.v}' whatever the figures say", f"Put the formula back: {fix[:80]}" if not note else "Say whether it is meant to stay",
                             level="question" if note else "fault", fix=fix)
                return

    def _beside(self, x: Cell) -> None:
        if x.f is None and isinstance(x.v, str):
            return self._answer_typed(x)
        if x.f is None and not x.num:
            return None
        got = [g for down in (True, False) if (g := self._peers(x, down))]
        if not got or x.tree is not None and any(g["like"] for g in got):
            return                                                 # it is worked out like the cells beside it in one direction: a total has its own row
        ideas = []
        for g in got:
            fix = copied(x, g["peers"][0])
            tree = self._parsed(fix, x) if fix else None
            if tree is None or self._drives(x, fix):
                continue
            ideas.append((g, fix, self._why_unlike(x, g, tree)))
        ideas = [i for i in ideas if i[2]]
        if not ideas:
            return
        g, fix, why = max(ideas, key=lambda i: (i[2] == "less", len(i[0]["peers"])))
        both = len({f.replace("$", "") for _, f, _ in ideas}) == 1 and len(ideas) == 2
        y, n = g["peers"][0], len(g["peers"])
        if why == "number":
            self.say("odd_row", x, f"{x.f[:70]} has another number in it than {y.at} and the others beside it", f"{y.at} is {y.f[:60]}", "Say which number is meant", level="question", kind="formula unlike the lines beside it")
            return
        said = self._noted(x) or self._said_apart(x, x)
        sure = not said and x.tree is not None and (both or why == "less" and n >= 3 and g["all"])
        names = " and ".join(p.at for p in g["peers"][:2])
        kind = "typed over a formula" if x.tree is None else "formula unlike the rest of its row" if not g["down"] else "formula unlike the lines beside it"
        self.say("odd_row", x, f"{x.f[:70]} is not worked out like {names} beside it" if x.tree is not None else f"{self.show(x.v, x)} is typed, and {names} beside it {'is' if n == 1 else 'are'} worked out",
                 f"{y.at} is {y.f[:60]}", f"Write {fix[:80]}" + ("" if sure else ", or say why this one differs"), level="fault" if sure else "question", fix=fix, kind=kind)

    # ---------------------------------------------------------------------------------------------- a share above one
    def shares_too_large(self) -> None:
        """45 typed for 45%, whatever the figure is called: it takes more off an amount than there is, or it stands among shares in its row and is worked
        with like them. The figure that belongs there is for the person to say."""
        b = self.b
        told = {f["where"] for f in self.out} | {(f["fix"] or {}).get("cell") for f in self.out}
        for x in b.cells.values():
            if not x.typed or x.where in told or not 1 < abs(x.v) <= 100 or W.period(x.v) or b.unit(x)[0] in ("x", "days", "money", "bps") or b.unit(x)[1]:
                continue
            why = next(filter(None, (self._among_shares(z) for z in (x, *[q for q in b.readers(x.key) if q.link is not None][:3]))), "") or self._more_than_all(x)
            if why:
                self.say("percent", x, f"{self.show(x.v)} is used as a share, {x.v * 100:,.6g}%", why, "Say which share is meant", level="question")

    def _among_shares(self, x: Cell) -> str:
        b = self.b
        for down in (False, True):
            line = [y for k in range(-12, 13) if k and (y := b.cells.get((x.sheet, x.r + k, x.c) if down else (x.sheet, x.r, x.c + k))) is not None and y.typed]
            if len(line) < 2 or not all(0 <= y.v <= 1 for y in line) or not any(0 < y.v < 1 for y in line) or len({y.v for y in line}) < 2 and len(line) < 3:
                continue
            least, most = min(y.v for y in line if y.v), max(y.v for y in line)
            if not least / 3 <= x.v / 100 <= most * 3 or re.search(r"\((?![^)]*%)[^()\d]{1,8}\)", f"{b.name(x)} {b.called(x)}"):      # "Weight (kg)": another unit is written there
                continue
            readers = [q for q in b.readers(x.key) if q.tree is not None and not q.link and self._raw(q, x)][:6]
            def alike(y, q):                                       # a copy of the formula takes it, or the same range
                return any(w.tree is not None and w.key != q.key and self._made(w) == self._made(q) for w in b.readers(y.key)) or any(m[7] and y.key in {k.key for k in b.inside(m)} and x.key in {k.key for k in b.inside(m)} for m in q.refs)
            if any(all(alike(y, q) for y in line) for q in readers):
                near = sorted(line, key=lambda y: abs(y.r - x.r) + abs(y.c - x.c))[:2]
                return f"{near[0].at} and {near[1].at} beside it are {self.show(near[0].v)} and {self.show(near[1].v)}, and the same formula works with all of them"
        return ""

    def _more_than_all(self, x: Cell) -> str:
        """Net income less dividends, where the dividends are net income times the figure: more goes out than there is. Or the result takes the place of
        its base in another formula: a ratio to the weighted assets beside the same ratio to the assets."""
        b = self.b
        for y, z in self._uses(x)[:12]:
            if not y.num or z.v != x.v or not self._raw(y, z):
                continue
            n = y.tree
            while n[0] == "u" and n[1] == "-":
                n = n[2]
            if n[0] != "o" or n[1] != "*":
                continue
            sides = []
            for m in n[2:4]:
                while m[0] == "u" and m[1] == "-":
                    m = m[2]
                sides.append(m)
            if any(m[0] != "r" or m[7] for m in sides) or z.key not in (sides[0][1:4], sides[1][1:4]):
                continue
            base = b.cells.get(sides[1][1:4] if sides[0][1:4] == z.key else sides[0][1:4])
            if base is None or not base.num or not base.v or not y.v or base.tree is None and b.unit(base)[0] == "count":
                continue
            of = {base.key: 1}                                     # what the base is made of counts for the base: the gain is what the assets are above the mark
            if base.tree is not None:
                of |= {q[1:4]: s for s, q in terms(base.tree if base.tree[0] != "f" or base.tree[1] != "MAX" else base.tree[2][-1]) if q[0] == "r" and not q[7]}
            for q in b.readers(y.key):
                if q.tree is None:
                    continue
                parts = {}
                for s, m in terms(q.tree):                         # B2*(1+B3) holds B2 as well
                    for k in ([m] if m[0] == "r" else [k for k in m[2:4] if k[0] == "r" and not k[7]] if m[0] == "o" and m[1] == "*" else []):
                        parts |= {c.key: s for c in b.inside(k)}
                goes = parts.get(y.key, 0) * y.v
                if goes and any(k in parts and parts[k] * s * b.cells[k].v > 0 > goes * (1 if base.v > 0 else 0) for k, s in of.items() if k in b.cells and b.cells[k].num):
                    return f"{b.called(y)} in {y.at} takes {self.show(abs(y.v), y)} off {self.show(base.v, base)}"
                for w in b.readers(base.key):
                    if w.key != q.key and w.sheet == q.sheet and w.tree is not None and w.tree[0] == "o" and w.tree[1] == "/" and [base.key if m[1:4] == y.key else m[1:4] for m in walk(q.tree) if m[0] == "r"] == [m[1:4] for m in walk(w.tree) if m[0] == "r"]:
                        return f"{b.called(y)} in {y.at} is {self.show(y.v, y)}, a part of {self.show(base.v, base)}"
        return ""

    # ---------------------------------------------------------------------------------------------- a point in the wrong place
    def points_slipped(self) -> None:
        """42.6 among 4.31, 4.29 and 4.24: ten or a hundred times figures that lie close together."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.cells.values():
            if not x.typed or not x.v or x.where in told or W.period(x.v) or self._noted(x) not in ("", _COLOUR) or x.r in b.head_rows[x.sheet]:
                continue
            for down in (True, False):
                line = [y for y in self._run_of(x, down) if y.typed and y.v]
                vs = sorted(abs(y.v) for y in line)
                if len(vs) < (3 if not down else 2) or len({y.v > 0 for y in (x, *line)}) != 1 or vs[-1] > (1.6 if len(vs) >= 3 else 1.2) * vs[0]:
                    continue
                if down and not all(b.header(y.sheet, y.r, y.c) is not None and b.header(y.sheet, y.r, y.c).period for y in (x, *line)):
                    continue                                       # across, only a row of periods is one kind of figure
                r = abs(x.v) / vs[len(vs) // 2]
                k = next((k for k in (10, 100, 1000) if vs[0] / 1.1 <= (abs(x.v) / k if r > 1 else abs(x.v) * k) <= vs[-1] * 1.1), 0)
                if k and {self._made(q) for q, _ in self._uses(x)} & {self._made(q) for y in line for q, _ in self._uses(y)}:
                    near = sorted(line, key=lambda y: abs(y.r - x.r) + abs(y.c - x.c))[:2]
                    self.say("scale", x, f"{self.show(x.v)} stands beside {self.show(near[0].v)} and {self.show(near[1].v)}", f"That is about {k:,} times {'as much' if r > 1 else 'less'}, and the others lie between {self.show(vs[0])} and {self.show(vs[-1])}",
                             "Check the figure against its source", level="question")
                    break

    def _run_of(self, x: Cell, down: bool) -> list:
        """The cells beside x in its row (down) or in its column, up to the first that holds no number."""
        out = []
        for step in (-1, 1):
            for k in range(1, 40):
                y = self.b.cells.get((x.sheet, x.r, x.c + step * k) if down else (x.sheet, x.r + step * k, x.c))
                if y is None or not y.num or y.r in self.b.head_rows[x.sheet]:
                    break
                out.append(y)
        return out

    # ---------------------------------------------------------------------------------------------- how far a range goes
    def ranges_beside(self) -> None:
        """An average over H5:H9 above a median over H4:H9; the total of one row that ends a column before the totals under it. The cells that are left out
        hold figures. One neighbour is enough when both take the same line; else two have to agree and none may differ."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or not x.num or len(x.refs) > 6:
                continue
            for n in dict.fromkeys(m for m in reversed(x.refs) if m[7] and (m[2] == m[4]) != (m[3] == m[5])):
                if self._ends_elsewhere(x, n) or self._takes_another_line(x, n):
                    break

    def _stack(self, x: Cell) -> list:
        """The formulas above and below x, and those beside it, up to one empty cell between them."""
        rows, out = self.b.by_sheet[x.sheet], []
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            gap = 0
            for k in range(1, _NEAR + 1):
                y = rows.get(x.r + dr * k, {}).get(x.c + dc * k)
                gap = 0 if y is not None and y.tree is not None else gap + 1
                if gap > 1:
                    break
                if y is not None and y.tree is not None and y.r == x.r + dr * k and y.c == x.c + dc * k and len(y.refs) <= 12:
                    out.append(y)
        return out

    def _ends_elsewhere(self, x: Cell, n: tuple) -> bool:
        b, across = self.b, n[2] == n[4]
        def ends(m):
            return (m[3], m[5]) if across else (m[2], m[4])
        lo, hi = ends(n)
        mine_too = {w[1] for w in walk(x.tree) if w[0] == "f"}
        if mine_too & {"NPV", "XNPV", "OFFSET", "INDEX"}:
            return False
        same, other = Counter(), Counter()
        peers: dict = {}
        for y in self._stack(x):
            here = {k for w in walk(y.tree) if w[0] == "f" for k in (w[1],)}
            got = {(ends(m), (m[2], m[4]) == (n[2], n[4]) if across else (m[3], m[5]) == (n[3], n[5])) for m in y.refs if m[7] and m[1] == n[1] and (ends(m)[0] < ends(m)[1] or (m[2] == m[4] if across else m[3] == m[5]) and m[2:4] == m[4:6])}
            for e, line in got:
                if line and here == mine_too and not here & {"SUMIF", "SUMIFS", "AVERAGEIF", "AVERAGEIFS", "COUNTIF", "COUNTIFS"}:
                    return False                                   # the same statistic twice, of three years and of all: the difference is the point
                if line or here & _ADDS and mine_too & _ADDS or here == mine_too:
                    (same if line else other)[e] += 1
                    peers.setdefault(e, []).append(y)
        if (lo, hi) in same or (lo, hi) in other:
            return False                                           # another one ends there too
        every = same or other                                      # what is taken of the same line says more than how far other lines go
        def behind(y, e):                                          # how far behind its own place a range ends
            return (y.c if across else y.r) - e[1]
        if 0 <= behind(x, (lo, hi)) <= 1 and all(behind(y, e) == behind(x, (lo, hi)) for e, ys in peers.items() for y in ys):
            return False                                           # a running total ends where it stands
        everywhere = [*same, *other]
        if any(e[0] == lo and e[1] < hi for e in everywhere) and any(e[0] == lo and e[1] > hi for e in everywhere) or any(e[1] == hi and e[0] > lo for e in everywhere) and any(e[1] == hi and e[0] < lo for e in everywhere):
            return False                                           # it grows from one column to the next
        every = {e: k for e, k in every.items() if e[0] < e[1]}
        wider = [e for e in every if e != (lo, hi) and (e[0] == lo and e[1] > hi or e[1] == hi and e[0] < lo)]
        if len(wider) != 1 or len(every) != 1 or not (same[wider[0]] or other[wider[0]] >= 2):
            return False
        a, z = wider[0]
        at = [k for k in range(a, z + 1) if not lo <= k <= hi]
        cells = [b.cells.get((n[1], n[2], k) if across else (n[1], k, n[3])) for k in at]
        mine = {q.key for q in b.inside(n)}
        if {(n[1], n[2], k) if across else (n[1], k, n[3]) for k in at} & {m[1:4] for m in x.refs if not m[7]}:
            return False                                           # =SUM(C9:G9)/-B9: what the range leaves out stands in the formula by itself
        left = [q for q in cells if q is not None and q.num and q.v]
        if len(left) != len(cells) or len(left) > max(2, (hi - lo + 1) // 2) or any(W.total(b.name(q)) and not W.total(b.name(x)) or q.key == x.key or {k.key for k in b.reads(q)} & mine for q in left):
            return False
        name = b.name(x)
        if self._said_apart(x, left[0]) or W.period(name) or W.years(name) or any(ch.isdigit() for ch in name) or b.beside(x):
            return False
        y, new, fix = peers[a, z][0], copy(x), None
        for m in dict.fromkeys(m for m in x.refs if m[7] and ends(m) == (lo, hi) and (m[2] == m[4]) == across):      # SUMIF: the names and the figures end together
            fix = swapped(new, m, m[2], a, m[4], z) if across else swapped(new, m, a, m[3], z, m[5])
            if fix is None:
                break
            new.f = fix
        sure = len(peers[a, z]) >= 3 and all(self._works(q) == self._works(x) for q in peers[a, z])
        self.say("ranges", x, f"{x.f[:70]} leaves out {b.called(left[0])} in {left[0].at}", f"{y.at} beside it is {y.f[:60]}, and {self.show(left[0].v, left[0])} is missing here",
                 f"Write {(fix or y.f)[:80]}" + ("" if sure else ", or say why it stays out"), level="fault" if sure else "question", fix=fix)
        return True

    def _takes_another_line(self, x: Cell, n: tuple) -> bool:
        """Average, highest and lowest under a column take that column, and the median among them takes another one."""
        if n[2] == n[4] or n[1] != x.sheet or n[3] == x.c or x.tree[0] != "f" or x.tree[1] not in _OF_A_LIST or len(x.refs) != 1:
            return False
        beside = [y for y in self._stack(x) if y.c == x.c and y.tree[0] == "f" and y.tree[1] in _OF_A_LIST and len(y.refs) == 1 and y.refs[0][7]]
        if len(beside) < 2 or any(y.refs[0][3] != x.c or y.refs[0][5] != x.c for y in beside):
            return False
        m = beside[0].refs[0]
        fix = swapped(x, n, m[2], x.c, m[4], x.c)
        self.say("ranges", x, f"{x.f[:70]} takes column {letters(n[3])}", f"{beside[0].at} and {beside[1].at} beside it take column {letters(x.c)}", f"Write {(fix or beside[0].f)[:80]}, or say why this one differs",
                 level="question", fix=fix, kind="formula unlike the lines beside it")
        return True

    def _line(self, x: Cell, down: bool) -> dict:
        """{place: cell} of the line of a list that x stands in: its row when the neighbours are above and below."""
        rows = self.b.by_sheet[x.sheet]
        if down:
            return {c: y for c, y in rows[x.r].items() if y.r == x.r and y.c == c and c != x.c}
        return {r: rows[r][x.c] for r in rows if x.c in rows[r] and r != x.r and rows[r][x.c].r == r and rows[r][x.c].c == x.c}

    def _peers(self, x: Cell, down: bool) -> dict | None:
        """The formulas next to x in its column (down) or in its row that are alike: {peers, all: no other formula stands among them, like: x is one of them}."""
        b, sh = self.b, x.sheet
        rows, near = b.by_sheet[sh], []
        for step in (-1, 1):
            for k in range(1, _NEAR + 1):
                r, c = (x.r + step * k, x.c) if down else (x.r, x.c + step * k)
                y = rows.get(r, {}).get(c)
                if y is None or y.r != r or y.c != c or down and r in b.head_rows[sh]:
                    break
                if y.tree is not None and y.refs:
                    near.append((k, y))
        if not down and len({self._made(y) for _, y in near}) > 1:
            near = [(k, y) for k, y in near if x.tree is not None and self._made(y) == self._made(x) or self._lines_alike(x, y, False) >= 2 or self._typed_alike(x, y)]      # the columns of a list that are copies of its own
        if not near:
            return None
        near.sort(key=lambda p: p[0])
        ways = Counter(self._made(y) for _, y in near)
        top, n = ways.most_common(1)[0]
        own = self._made(x) if x.tree is not None else None
        if own in ways and (ways[own] >= n or ways[own] >= 2):
            return {"like": True, "peers": [], "down": down, "all": False}
        if 2 * n < len(near) or n == 1 and len(near) > 1:
            return None
        return {"like": False, "peers": [y for _, y in near if self._made(y) == top], "down": down, "all": n == len(near)}

    def _why_unlike(self, x: Cell, g: dict, tree) -> str:
        """"less": it leaves out a figure of its own line that the others take of theirs. "twin": the lines around are alike, and only this cell differs.
        "number": the same cells and another number typed among them."""
        b, y, down, n = self.b, g["peers"][0], g["down"], len(g["peers"])
        if down and (W.total(b.name(x)) != W.total(b.name(y)) or is_check(x)) or isinstance(x.v, str) and x.v.startswith("#") or isinstance(y.v, str) and x.typed:
            return ""
        dated = not down and any((h := b.header(z.sheet, z.r, z.c)) is not None and h.period for z in (x, *g["peers"]))
        both_sides = len({(p.r, p.c) > (x.r, x.c) for p in g["peers"]}) == 2
        took: set = set()
        if x.tree is not None:
            mine, theirs = ([m[1:6] for m in walk(t) if m[0] == "r"] for t in (x.tree, tree))
            if unsigned(x.tree) == unsigned(y.tree) and Counter(mine) == Counter(theirs):
                return ""                                          # only a sign: turned_signs and the odd period of a row speak of that
            if down and self._works(x) != self._works(y):
                return ""                                          # a ceiling under a floor, an average under sums
            if mine == theirs and self._no_numbers(x.tree) == self._no_numbers(tree):
                return "number" if n >= 3 and both_sides and not dated else ""
            took = {z.key for m in x.refs for z in b.inside(m)}
        if x.tree is None and not (n >= 3 and both_sides) and (self._works(y) != ["SUM"] or self._lines_alike(x, y, down) < 2):
            return ""                                              # asked first: in a long list a range holds thousands of cells
        want = [z for m in walk(tree) if m[0] == "r" for z in b.inside(m)]
        if any(z.key == x.key for z in want) or not self._can_stand(tree, y):
            return ""
        def at_home(z):
            return z.sheet == x.sheet and (z.r == x.r if down else z.c == x.c)
        inside = all(map(at_home, want)) and len({z.key for z in want}) >= 2
        left = [z for z in want if at_home(z) and z.key not in took and z.num and z.v]
        if x.tree is None and n >= 3 and both_sides and self._line_agrees(x, tree, down):
            return "less"                                          # the lines above and below and the period before it all use this formula
        if x.tree is None:                                         # a subtotal typed in one of two columns
            return "twin" if inside and left and self._works(y) == ["SUM"] and self._lines_alike(x, y, down) >= 2 else ""
        if dated and not (inside if x.num else n >= 3):
            return ""                                              # a rent that steps up, the last instalment, the total of the year: odd_one knows the reasons of a period
        less = bool(left) and bool(took) and took < {z.key for z in want}
        if less and n >= 2 and not any(q.key != x.key and at_home(q) for z in left for q in b.readers(z.key)):
            return "less"
        crossed = inside and not all(at_home(z) for m in x.refs for z in b.inside(m))
        near = [abs(p.r - x.r) + abs(p.c - x.c) for p in g["peers"]]
        if dated and x.num or n < 2 and not less and not crossed or 1 not in near or n >= 2 and down and not (2 in near or near.count(1) == 2):
            return ""
        alike = self._lines_alike(x, y, down)
        if less and inside and alike < 2 and self._works(x)[:1] == self._works(y) == ["SUM"]:
            return "twin" if down and sum(k in (his := self._line(y, down)) and z.typed and his[k].typed for k, z in self._line(x, down).items()) >= 3 or self._typed_alike(x, y) else ""
        return "twin" if alike >= 2 or alike == 1 and n >= 2 else ""

    def _line_agrees(self, x: Cell, tree, down: bool) -> bool:
        """The formula of the neighbours in one direction is also that of the cell next to x in the other direction."""
        y = self.b.cells.get((x.sheet, x.r, x.c - 1) if down else (x.sheet, x.r - 1, x.c))
        fix = copied(x, y) if y is not None and y.tree is not None else None
        got = self._parsed(fix, x) if fix else None
        return got is not None and unsigned(got) == unsigned(tree)

    @staticmethod
    def _no_numbers(tree) -> list:
        return [m[0] if m[0] in "nr" else m[:2] if m[0] in "ou" else m[1] for m in walk(tree)]

    def _typed_alike(self, x: Cell, y: Cell) -> bool:
        """Budget and actual side by side, typed line by line, and one sum under each."""
        if x.tree is None or x.r != y.r or self._works(x)[:1] != ["SUM"] or self._works(y) != ["SUM"]:
            return False
        his = {z.r for z in self._run_of(y, False) if z.typed}
        return len(his & {z.r for z in self._run_of(x, False) if z.typed}) >= 3

    def _lines_alike(self, x: Cell, y: Cell, down: bool) -> int:
        """How many other cells of the two lines are worked out in the same way; 0 when more than a quarter of them are not."""
        cells, at = self.b.cells, x.c if down else x.r
        mine, his = ({k: q for k in range(at - 12, at + 13) if k != at and (q := cells.get((z.sheet, z.r, k) if down else (z.sheet, k, z.c))) is not None and q.key == ((z.sheet, z.r, k) if down else (z.sheet, k, z.c))} for z in (x, y))
        both = [k for k, z in mine.items() if z.tree is not None and z.refs and k in his and his[k].tree is not None and his[k].refs]
        alike = sum(self._made(mine[k]) == self._made(his[k]) for k in both)
        return alike if alike >= 0.75 * len(both) else 0

    def _can_stand(self, tree, y: Cell) -> bool:
        """The formula of the neighbour, copied into another cell, finds a figure wherever the neighbour finds one."""
        for m, k in zip((m for m in walk(tree) if m[0] == "r"), (m for m in walk(y.tree) if m[0] == "r")):
            got, had = self.b.inside(m), self.b.inside(k)
            if sum(z.num for z in had) > sum(z.num for z in got) or any(z.r in self.b.head_rows.get(z.sheet, ()) for z in got) and not any(z.r in self.b.head_rows.get(z.sheet, ()) for z in had):
                return False
        return True

    @staticmethod
    def _works(x: Cell) -> list:
        return [m[1] for m in walk(x.tree) if m[0] == "f" or m[0] == "o" and m[1] in ("<", ">", "<=", ">=", "=", "<>")]
