"""One cell that is worked out unlike the cells beside it, where the sheet itself shows that they belong together. Part of logic.py.

What is compared is always the formula of a neighbour, copied into the place of the cell. What can't be shown to be a slip is asked, with the
neighbour's formula beside it. Only names_another_period reads a label."""
from __future__ import annotations

import re
from collections import Counter

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, terms, walk
from engines.sheets.logic_parts import _COLOUR, address, copied, unsigned

_NEAR = 5                                                          # how far along a row or a column a neighbour is looked for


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

    def _beside(self, x: Cell) -> None:
        if x.f is None and not x.num:
            return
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
        """Net income less dividends, where the dividends are net income times the figure: more goes out than there is."""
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
            near = [(k, y) for k, y in near if x.tree is not None and self._made(y) == self._made(x) or self._lines_alike(x, y, False) >= 2]      # the columns of a list that are copies of its own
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
        """"less": it leaves out a figure of its own line that the others take of theirs. "twin": the lines around are alike, and only this cell differs."""
        b, y, down, n = self.b, g["peers"][0], g["down"], len(g["peers"])
        if down and (W.total(b.name(x)) != W.total(b.name(y)) or is_check(x)) or isinstance(x.v, str) and x.v.startswith("#") or isinstance(y.v, str) and x.typed:
            return ""
        dated = not down and any((h := b.header(z.sheet, z.r, z.c)) is not None and h.period for z in (x, *g["peers"]))
        both_sides = len({(p.r, p.c) > (x.r, x.c) for p in g["peers"]}) == 2
        took: set = set()
        if x.tree is not None:
            mine, theirs = ([m[1:6] for m in walk(t) if m[0] == "r"] for t in (x.tree, tree))
            if Counter(mine) == Counter(theirs) and (unsigned(x.tree) == unsigned(y.tree) or [n for n in _shape_of(x) if n[0] != "n"] == [n for n in _shape_of(y) if n[0] != "n"]):
                return ""                                          # only a sign or a number: the odd period of a row speaks of that
            if down and self._works(x) != self._works(y):
                return ""                                          # a ceiling under a floor, an average under sums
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
        return "twin" if alike >= 2 or alike == 1 and n >= 2 else ""

    def _line_agrees(self, x: Cell, tree, down: bool) -> bool:
        """The formula of the neighbours in one direction is also that of the cell next to x in the other direction."""
        y = self.b.cells.get((x.sheet, x.r, x.c - 1) if down else (x.sheet, x.r - 1, x.c))
        fix = copied(x, y) if y is not None and y.tree is not None else None
        got = self._parsed(fix, x) if fix else None
        return got is not None and unsigned(got) == unsigned(tree)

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

    # ---------------------------------------------------------------------------------------------- along the periods
    def names_another_period(self) -> None:
        """"Sales in March" that links the February figure of the row Sales, "EBITDA 2026" that links the one of 2025. Nothing is said when the label holds more
        than the name of the line ("VAT due in March", "Cash on 1 March"), or when the line has no figure for the period that is named. A fault only when the
        label is the whole name of the line with another year."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            z = b.cells.get(x.link[1:4]) if x.link is not None and x.num and x.where not in told and not self.b_period(x) else None
            label = b.name(x)
            month, years = _one_month(label), W.years(label)
            if z is None or month is None and len(years) != 1 or W.lagged(label) or W.opening(label):
                continue
            kind = "M" if month else "Y"
            t, ln, i = next(((t, ln, i) for t, ln, i in b.place.get(z.key, ()) if t.of == "period" and t.heads[i].period and t.heads[i].period[0] == kind), (None, None, None))
            if t is None or not self._same_item(re.sub(r"\([^)]*\)", "", label), ln.label):
                continue
            has = t.heads[i].period[1]
            want = (has - 1) // 12 * 12 + month if kind == "M" else years[0]
            right = next((ln.cells[j] for j, h in t.heads.items() if h.period == (kind, want) and j in ln.cells), None)
            if has == want or right is None or right.v == z.v:
                continue
            sure = not month and [w for w in W.norm(label).split() if not W.years(w)] == W.norm(ln.label).split()      # "Net income 2027" is the line and the year, and nothing else
            self.say("wrong_link", x, f"{x.f[:60]} takes {t.heads[i].text} ({b.called(z)}, {z.where})", f"Its name says {_MONTH[month - 1] if month else want}, which stands in {right.where}",
                     f"Link it to {right.where}" if sure else "Say which of the two is meant", level="fault" if sure else "question", fix=f"={address(right, x.sheet)}" if sure else None)

    def same_slip_in_a_run(self) -> None:
        """Three or more periods in a row with a turned sign, a reference one period back or typed figures, and the formula of the line on both sides."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            for ln in t.lines if t.of == "period" else ():
                xs = [ln.cells[i] for i in t.order() if i in ln.cells and t.heads[i].period]
                fs = [x for x in xs if x.tree is not None]
                if len(xs) < 5 or len(fs) < 2 or any(x.where in told for x in xs):
                    continue
                ways = Counter(map(_far, fs))
                for top, n in ways.most_common(2):
                    mine = [k for k, x in enumerate(xs) if x.tree is not None and _far(x) == top]
                    run = [k for k in range(mine[0], mine[-1]) if k not in mine]
                    if len(run) < 3 or run[-1] - run[0] + 1 != len(run) or n < 2:
                        continue
                    odd, y = [xs[k] for k in run], xs[run[0] - 1]
                    typed = all(x.typed and x.v for x in odd)
                    if not typed and (n <= len(run) or len({_far(x) for x in odd}) != 1 or odd[0].tree is None or _shape_of(odd[0]) != _shape_of(y) or not self._same_places(odd[0], y)):
                        continue
                    if typed and (any(self._noted(x) for x in odd) or not y.refs or any(z.key in {w.key for w in xs} for z in b.reads(y)) or len({t.heads[i].text[-1:] for i, x in ln.cells.items() if x in odd} | {"A"}) == 1):
                        continue                                   # 2024A: what happened is typed; quarters between the sums of their years are too
                    x = odd[0]
                    said = f"{', '.join(z.at for z in odd)} are typed" if typed else f"{x.f[:60]}, and the same up to {odd[-1].at}, is not worked out like the periods on both sides"
                    self.say("typed" if typed else "odd_one", x, said, f"{y.at} is {y.f[:60]}, and so is {xs[run[-1] + 1].at}", "Use that formula in these periods too, or say why they differ", level="question", fix=copied(x, y, None))
                    break

    @staticmethod
    def _same_places(x: Cell, y: Cell) -> bool:
        """The two formulas read the same line and typed figures, whatever the sign or the period."""
        across, down = ([[(n[1], n[k], n[6][k - 2]) for n in walk(z.tree) if n[0] == "r"] for z in (x, y)] for k in (2, 3))
        return across[0] == across[1] or down[0] == down[1]


_MONTH = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")


def _one_month(label: str) -> int | None:
    """The month a label names, when it names one and no day of it: 3 for "Sales in March" and "Ventes de mars", None for "Cash on 1 March"."""
    ws = W.norm(label).split()
    found = {W._MONTHS[w] for k, w in enumerate(ws) if w in W._MONTHS and (w not in W._NO_MONTH or k and f" {ws[k - 1]} " in W._IN_MONTH) and (len(w) > 3 or w == "may" or k and f" {ws[k - 1]} " in W._IN_MONTH)}
    return found.pop() if len(found) == 1 and not any(w.isdigit() and len(w) < 3 for w in ws) else None


def _shape_of(x: Cell) -> tuple:
    """The functions, operations and numbers of a formula, without its references and its signs."""
    return tuple(n[:2] for n in walk(x.tree) if n[0] not in "ru")
