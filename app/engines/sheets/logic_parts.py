"""More of what a finance model has to get right, one check each (logic.py runs them): two cases that work differently, ranges that don't line
up, an empty cell read as a figure, a yearly growth over the wrong number of years, a year missing from the headings."""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from openpyxl.formula.tokenizer import Token, Tokenizer, TokenizerError
from openpyxl.formula.translate import Translator, TranslatorError

from engines.sheets import words as W
from engines.sheets.graph import Cell, Line, Table, _far, _neat, _Parser, is_check, letters, ref, terms, walk
from meshpool_harness.xl_eval import Unsupported


class Rows:
    """One figure of a row along time that is not worked out like the others of its row. A long row says by itself which cell is the odd one. In a
    row of two or three formulas a second fact has to: the year that each reference points at, a sign that turns while the figure behind it
    does not, a line that the total beside it does take."""

    def _refs_of(self, x: Cell) -> list:
        return [n for n in walk(x.tree) if n[0] == "r"]

    def _same_way(self, a: list, c: list) -> bool:
        """The references of two formulas, as _slots gives them, move along with their year or stay where they are."""
        return len(a) == len(c) and all(any(p is not None and p == q for p, q in zip(u, v)) for u, v in zip(a, c))

    def _matches(self, x: Cell, i: int, y: Cell, j: int, down: bool) -> bool:
        (form, a), (other, c) = self._way(x, i, down), self._way(y, j, down)
        return form == other and self._same_way(a, c)

    def _way(self, x: Cell, i: int, down: bool) -> tuple:
        """(what a formula does, where its references point); worked out once for each cell of a table."""
        if x.key not in self._ways:
            self._ways[x.key] = self._form_of(x), self._slots(x, i, down)
        return self._ways[x.key]

    def _forecast(self, fs: list, down: bool) -> list:
        """The formulas of a row without the block of actuals it begins with, where those are taken from another place."""
        if len(fs) < 4:
            return fs
        i, x = fs[0]
        k = next((k for k, (j, y) in enumerate(fs) if not self._matches(x, i, y, j, down)), len(fs))
        return fs[k:] if k >= 2 and len(fs) - k >= 2 and not any(self._matches(x, i, y, j, down) for j, y in fs[k:]) else fs

    def _one_out(self, fs: list, down: bool) -> int | None:
        """The place of the one formula that differs while all the others are alike."""
        for i, x in fs[:2]:
            odd = [k for k, (j, y) in enumerate(fs) if not self._matches(x, i, y, j, down)]
            if len(odd) <= 1:
                return odd[0] if odd else None
        return None if len(fs) < 3 or any(not self._matches(fs[1][1], fs[1][0], y, j, down) for j, y in fs[2:]) else 0

    def _slip_in_row(self, ln: Line, fs: list, down: bool) -> list:
        """A sign turned around, or a line left out, in one period."""
        k = self._one_out(fs, down)
        if k is None:
            return []
        i, x = fs[k]
        rest = [fs[q] for q in sorted((q for q in range(len(fs)) if q != k), key=lambda q: (abs(q - k), q > k))]
        return self._turned(x, i, rest, down) or self._dropped(x, i, rest)

    def _turned(self, x: Cell, i: int, rest: list, down: bool) -> list:
        j, y = rest[0]
        if unsigned(x.tree) != unsigned(y.tree) or not self._same_way(self._slots(x, i, down), self._slots(y, j, down)):
            return []
        a, c = signed(x.tree), signed(y.tree)
        flips = [q for q, (u, v) in enumerate(zip(a, c)) if u[0] != v[0]]
        if len(a) != len(c) or not flips:
            return []
        level = "fault"
        for q in flips:                                            # the figure behind it changed its sign too: the formula may follow it
            z = self.b.cells.get(a[q][1][1:4]) if a[q][1][0] == "r" else None
            others = [self.b.cells.get(s[q][1][1:4]) for s in (signed(w.tree) for _, w in rest) if s[q][1][0] == "r"]
            vs = [w.v for w in others if w is not None and w.num and w.v]
            if z is not None and z.num and z.v and z.key not in self._wrong and vs and all(v * z.v < 0 for v in vs):
                level = "question"
        why = f"{y.at} is {_neat(y.f)}" + ("" if level == "fault" else ", and the figure behind it changes its sign in this period as well")
        return [{"x": x, "i": i, "of": "sign", "said": f"{_neat(x.f)} has the opposite sign of the other periods", "why": why, "should": "Use the same sign in every period",
                 "fix": copied(x, y, rest[1][1] if len(rest) > 1 else None), "level": level, "kind": "wrong sign"}]

    def _dropped(self, x: Cell, i: int, rest: list) -> list:
        """The total of this period takes a line less than the totals beside it."""
        y = rest[0][1]
        want = copied(x, y, rest[1][1] if len(rest) > 1 else None)
        full = self._parsed(want, x)
        if full is None:
            return []
        a, c = self._added(x.tree), self._added(full)
        left = [self.b.cells[k] for k in c if k not in a] if a and c else []
        left = [z for z in left if z.num and z.v and not self._moved_on(x, z, [y])]
        if not left or len(c) < 2 or any(c.get(k) != s for k, s in a.items()):
            return []
        sure = len(rest) >= 2
        z = left[0]
        return [{"x": x, "i": i, "of": "line", "said": f"{_neat(x.f)} leaves out {self.b.called(z)} in {z.at}", "why": f"{y.at} is {_neat(y.f)} and takes that line, so {self.show(z.v, z)} is missing here",
                 "should": f"Write {want}", "fix": want, "level": "fault" if sure else "question", "kind": "total that skips a line"}]

    # ---------------------------------------------------------------------------------------------- like formulas next to each other
    def lists(self) -> None:
        """One line of a list, or one column of a table without periods, that is typed or worked out unlike the cells on both sides of it."""
        b = self.b
        for down in (True, False):
            self._ways = {}
            along = {c.key for t in b.tables if t.of == "period" and t.down == down for ln in t.lines if sum(c.tree is not None for c in ln.cells.values()) >= 3 for c in ln.cells.values()}
            for sh in b.sheets:
                lines: dict = defaultdict(list)
                for r, row in b.by_sheet[sh].items():
                    for c, x in row.items():
                        if x.r == r and x.c == c and r not in b.head_rows[sh]:
                            lines[c if down else r].append((r if down else c, x))
                for at in sorted(lines):
                    line = sorted(lines[at], key=lambda p: p[0])
                    if sum(x.tree is not None for _, x in line) < 3 or all(x.key in along for _, x in line if x.tree is not None):
                        continue
                    line = [(i, x) for k, (i, x) in enumerate(line) if not self._of_its_own(x, down) or any(y.tree is not None and _far(y) == _far(x) for _, y in line[max(0, k - 1):k] + line[k + 1:k + 2])]
                    for run in _touching(line, 2):
                        for h in self._doubtful(self._in_between(run, down, "line" if down else "column")) + self._at_the_end(run, down):
                            if h["x"].key not in along:
                                self.say("typed" if h["of"] == "typed" else "odd_one", h["x"], h["said"], h["why"], h["should"], h["level"], h["fix"], h["kind"])
        self._ways = {}

    def _doubtful(self, hits: list) -> list:
        """Two cells next to each other, each of them odd beside the other: C8-B8 between B7-C7 and B9-C9, and B9-C9 between C8-B8 and C10-B10. One of
        the two is the slip, and the list doesn't say which."""
        out: list = []
        for h in hits:
            if out and h["of"] == "formula" == out[-1]["of"] and h["i"] == out[-1]["i"] + 1 and out[-1]["x"].tree is not None:
                x, y = out.pop()["x"], h["x"]
                h = h | {"said": f"{_neat(y.f)} and {_neat(x.f)} in {x.at} beside it are not worked out alike", "why": "Each of them differs from the cells on both sides of it", "fix": None, "level": "question",
                         "should": f"Say which way each of the two counts: one of {x.at} and {y.at} looks turned round"}
            out.append(h)
        return out

    def _of_its_own(self, x: Cell, down: bool) -> bool:
        """The formula is the one of its neighbours in the other direction: a subtotal that runs across a list."""
        near = [self.b.cells.get((x.sheet, x.r, x.c + d) if down else (x.sheet, x.r + d, x.c)) for d in (-1, 1)] if x.tree is not None else []
        return any(y is not None and y.tree is not None and _far(y) == _far(x) for y in near)

    def _in_between(self, run: list, down: bool, what: str) -> list:
        """The hits of a run of cells: one cell, or two next to each other, between formulas that are alike."""
        out, k = [], 1
        way = {id(p): _far(p[1]) for p in run if p[1].tree is not None}
        most, held = Counter(way.values()).most_common(1)[0] if way else ("", 0)
        while k < len(run) - 1:
            a, step = run[k - 1], 1
            moves = down and held >= 4 and held >= 0.6 * len(run) and way.get(id(a)) == most       # C28 =G27, C29 =G28, C30 =G28: the same cell twice, where every line moves on
            unlike = lambda x: not self._alike_cells(x, a, down) or self._further_back(x, a, down)  # noqa: E731 - asked of each cell beside this one
            if moves and k + 1 < len(run) and way.get(id(run[k])) not in (None, most) and way.get(id(run[k + 1])) == most and self._form_of(run[k][1]) == self._form_of(a[1]) and not unlike(run[k]):
                hit = self._between_hit(run[k:k + 1], a, run[k + 1], held, down, what, True, run)
                out += [hit] if hit else []
                k += 1
                continue
            if a[1].tree is None or not unlike(run[k]) or not down and run[k][1].tree is not None and a[1].key in {z.key for z in self.b.reads(run[k][1])[:20]}:       # a column worked out from the one beside it is a column of its own
                k += 1
                continue
            for n in (1, 2):
                odd, c = run[k:k + n], run[k + n] if k + n < len(run) else None
                if c is None or not all(unlike(x) for x in odd):
                    break
                if not unlike(c):
                    like = sum(not unlike(p) for p in run)
                    back = all(self._further_back(x, a, down) for x in odd)
                    if what == "line" and not (k >= 2 and not unlike(run[k - 2]) or k + n + 1 < len(run) and not unlike(run[k + n + 1])):
                        break                                      # the lines of a statement: two sums with the tax between them
                    if like >= (2 if back else 3) and like >= n:
                        hit = self._between_hit(odd, a, c, like, down, what, back, run)
                        out += [hit] if hit else []
                    step = n
                    break
            k += step
        return out

    def _alike_cells(self, p: tuple, q: tuple, down: bool) -> bool:
        return p[1].tree is not None and q[1].tree is not None and self._matches(p[1], p[0], q[1], q[0], down)

    def _further_back(self, x: tuple, a: tuple, down: bool) -> bool:
        """The formulas beside it build on the cell before them, and this one on the cell before that."""
        def back(p):
            i, y = p
            return [(n[2] if down else n[3]) - i for n in walk(y.tree) if n[0] == "r" and not n[7] and n[1] == y.sheet and (n[3] == y.c if down else n[2] == y.r)] if y.tree is not None else []
        p, q = back(x), back(a)
        return bool(p) and q == [-1] * len(q) and len(p) == len(q) and all(v < -1 for v in p) and self._form_of(x[1]) == self._form_of(a[1])

    def _between_hit(self, odd: list, a: tuple, c: tuple, like: int, down: bool, what: str, back: bool, run: list = ()) -> dict | None:
        i, x = odd[0]
        others = [y for _, y in odd[1:]]
        if any(y.tree is None and not (y.typed and y.v and not W.period(y.v)) for _, y in odd) or is_check(x) or W.total(self.b.name(x)) != W.total(self.b.name(a[1])):
            return None
        if any(isinstance(y.v, str) and y.v.startswith("#") for _, y in odd):
            return None                                            # an error is told at the cell that causes it
        if what != "period" and not self._same_grid(odd[0], a, down):
            return None
        fix, more = copied(x, a[1], c[1]), f", and so is {others[0].at}" if others else ""
        if fix is None or self._drives(x, fix) and x.tree is None or x.tree is None and self._take_turns(run, x):
            return None
        sides = f"{a[1].at} and {c[1].at}"
        if x.tree is None:
            note = self._noted(x)
            why = f"{a[1].at} is {_neat(a[1].f)}, so this {what} no longer follows its own figures"
            return {"x": x, "i": i, "of": "typed", "said": f"{self.show(x.v, x)} is typed between formulas that are alike, {sides}{more}", "fix": fix, "kind": None,
                    "why": f"{'A note says' if note != _COLOUR else 'It has'} {note}. {why}" if note else why, "should": "Say whether it is meant to stay" if note else f"Put the formula back: {fix}",
                    "level": "question" if note or others or like < 4 and what != "period" or self._carries(a[1]) or self._two_kinds(a[1], run, odd, down) else "fault"}
        if others and what != "period":
            return None                                            # two lines next to each other that are worked out alike are a group of their own: costs under sales
        flips = unsigned(x.tree) == unsigned(a[1].tree) and [s for s, _ in signed(x.tree)] != [s for s, _ in signed(a[1].tree)]
        same = self._form_of(x) == self._form_of(a[1])
        kind = "wrong sign" if flips else "wrong period" if back and what == "period" else None if same else "figure typed into the formula" if _plugged(x, a[1]) else "formula unlike the rest of its row"
        sure = (back or flips or same) and like >= 3 * len(odd) and not self._noted(x)
        return {"x": x, "i": i, "of": "formula", "said": f"{_neat(x.f)} is not worked out like {sides} on both sides of it{more}", "why": f"{a[1].at} is {_neat(a[1].f)}" + (", so the reference slipped" if same and not flips else ""),
                "should": f"Write {fix}" + (f", and the same in {others[0].at}" if others else "") + ("" if sure else ", or say why it differs"), "fix": fix, "level": None if sure else "question", "kind": kind}

    @staticmethod
    def _take_turns(run: list, x: Cell) -> bool:
        """Jan | Jan to date | Feb | Feb to date: every second cell (or third, fourth) is typed and all the others are worked out, so the typed ones took no formula's place."""
        at = next((k for k, p in enumerate(run) if p[1] is x), 0)
        for n in (2, 3, 4):
            own = {k for k in range(at % n, len(run), n)}
            if len(own) > 1 and all((run[k][1].tree is None) == (k in own) for k in range(len(run))):
                return True
        return False

    def _same_grid(self, x: tuple, a: tuple, down: bool) -> bool:
        """Two lines of one list: their other columns are worked out alike, or both hold the figures that the formula takes from its own line.
        The total under a list, or a rate beside two sums, is no line of it."""
        def line(p):
            i, y = p
            rows = self.b.by_sheet[y.sheet]
            cells = rows.get(i, {}).values() if down else [rows[r][i] for r in rows if i in rows[r]]
            return {(z.c if down else z.r): z for z in cells if z.key != y.key and (z.r if down else z.c) == i}
        one, two = line(x), line(a)
        worked = [q for q, z in two.items() if z.tree is not None and not z.link and q in one and one[q].tree is not None]
        if worked:
            return any(self._alike_cells((x[0], one[q]), (a[0], two[q]), down) for q in worked)
        reads = [q for n in walk(a[1].tree) if n[0] == "r" and n[1] == a[1].sheet for q in (range(n[3], n[5] + 1) if down else range(n[2], n[4] + 1)) if (n[2] if down else n[3]) == a[0] == (n[4] if down else n[5])]
        if x[1].tree is not None and (x[1].link or self._form_of(x[1]) != self._form_of(a[1]) and not _plugged(x[1], a[1])):
            return False                                           # another formula, and nothing else in the file says that the two are alike: a rate beside two sums
        return bool(reads) and all(q in one and one[q].num for q in reads[:20])

    @staticmethod
    def _stock_at_end(x: Cell, tree: tuple) -> bool:
        """The year column of members, joiners, leavers: the year opens with the first month and closes with the last, beside lines that are added up."""
        n = next((m for m in walk(tree) if m[0] == "r" and m[7]), None)
        return n is not None and x.tree is not None and x.tree[0] == "r" and x.tree[1:4] in ((n[1], n[2], n[3]), (n[1], n[4], n[5]))

    def _at_the_end(self, run: list, down: bool) -> list:
        """The first or the last line of a list, when its other columns are worked out like those of the lines beside it."""
        out = []
        for run_ in (run, run[::-1]):
            if len(run_) < 4 or not all(self._alike_cells(run_[q], run_[1], down) for q in (2, 3)) or self._alike_cells(run_[0], run_[1], down):
                continue
            (i, x), a, c = run_[0], run_[1], run_[2]
            step = a[0] - i
            if x.tree is None and not (x.typed and x.v and not W.period(x.v)) or isinstance(x.v, str) and x.v.startswith("#") or is_check(x) or W.total(self.b.name(x)) or W._has(self.b.name(x), _STATISTIC) or self.b.kind(x) in _RESULTS or self._noted(x):
                continue
            fix = copied(x, a[1], c[1])
            tree = self._parsed(fix, x)
            if tree is None or any(n[0] == "r" and n[1] == x.sheet and not (n[6][0] if down else n[6][1]) and (n[2] if down else n[3]) != i for n in walk(tree)):
                continue                                           # it builds on the line before, and the first one starts it
            rows = self.b.by_sheet[x.sheet]
            def beside(k):
                return {z.c if down else z.r: z for z in (rows[k].values() if down else [rows[r][k] for r in rows if k in rows[r]]) if (z.r if down else z.c) == k and z.key != (x.sheet, k, x.c)[:3]}
            one, two = beside(i), beside(a[0])
            kept = [q for q, z in two.items() if q != (x.c if down else x.r) and z.tree is not None and q in one and self._alike_cells((i, one[q]), (a[0], z), down)]
            fed = [z for n in walk(tree) if n[0] == "r" for z in self.b.inside(n)[:6]]
            if any(n[0] == "r" and not self.b.inside(n) for n in walk(tree)):
                continue                                           # nothing stands where it would read: the line starts here
            if not kept or not fed or not all(z.num for z in fed) or x.tree is None and self._drives(x, fix) or self._stock_at_end(x, tree):
                continue
            if x.tree is None:
                out.append({"x": x, "i": i, "of": "typed", "said": f"{self.show(x.v, x)} is typed where the lines beside it have a formula", "why": f"{a[1].at} is {_neat(a[1].f)}, and the rest of this line is worked out like that one",
                            "should": f"Put the formula back: {fix}", "fix": fix, "level": "question" if len(run) < 5 else "fault", "kind": None})
            elif abs(step) == 1:
                same = self._form_of(x) == self._form_of(a[1])
                out.append({"x": x, "i": i, "of": "formula", "said": f"{_neat(x.f)} is not worked out like {a[1].at} beside it", "why": f"{a[1].at} is {_neat(a[1].f)}, and the rest of this line is worked out like that one",
                            "should": f"Write {fix}, or say why it differs", "fix": fix, "level": "question", "kind": None if same else "figure typed into the formula" if _plugged(x, a[1]) else "formula unlike the rest of its row"})
        return out

    def _parsed(self, f: str | None, x: Cell):
        """The tree of a formula as it would stand in x."""
        try:
            return _Parser(f[1:], x.sheet, self.b.names).whole() if f else None
        except (Unsupported, RecursionError, ValueError, IndexError):
            return None

    def _cells_of(self, f: str | None, x: Cell) -> list:
        """The cells that a formula would read in the place of x, filled or not."""
        tree = self._parsed(f, x)
        out = []
        for n in walk(tree) if tree is not None else ():
            if n[0] == "r" and (n[4] - n[2] + 1) * (n[5] - n[3] + 1) <= 2000:
                out += [(n[1], r, c) for r in range(n[2], n[4] + 1) for c in range(n[3], n[5] + 1)]
        return out

    def _drives(self, x: Cell, f: str | None) -> bool:
        """A typed 16% under margins that are worked out, and the profit beside it is sales times that 16%: the figure is an assumption, and
        the formula of its row would run in a circle."""
        tree = self._parsed(f, x)
        return tree is not None and any(y.key == x.key or x.key in self._behind(y, 6) for n in walk(tree) if n[0] == "r" for y in self.b.inside(n)[:60])

    def _added(self, tree) -> dict:
        """{cell: sign} of a formula that only adds and takes off cells and ranges; {} when it does anything else."""
        out: dict = {}
        for s, n in terms(tree):
            if n[0] != "r":
                return {}
            for y in self.b.inside(n):
                if y.key in out:
                    return {}
                out[y.key] = s
        return out

    def _pair(self, t: Table, ln: Line, fs: list, order: list) -> list:
        """A row of two formulas that differ: which one is right shows in the rest of the table, or it is a question, or nothing is said."""
        (i, x), (j, y) = fs
        if order.index(j) != order.index(i) + 1:
            return []                                              # drawn in the first year, repaid in the last
        turned = self._turned(y, j, [(i, x)], t.down)
        if turned:
            hit, vs = turned[0], [c.v for c in ln.cells.values() if c.typed and c.v]
            side = 1 if vs and all(v > 0 for v in vs) else -1 if vs and all(v < 0 for v in vs) else 0
            if side and x.num and y.num and x.v * y.v < 0 and hit["level"] == "fault":
                return turned if y.v * side < 0 else self._turned(x, i, [(j, y)], t.down)
            return [{**hit, "level": "question", "why": f"{x.at} is {_neat(x.f)}, so one of the two is wrong"}]
        dropped = self._dropped(y, j, [(i, x)]) or self._dropped(x, i, [(j, y)])
        if dropped or self._form_of(x) != self._form_of(y) or x.link or y.link:
            return dropped
        at = {q: k for k, q in enumerate(order)}
        a, c = self._slots(x, i, t.down), self._slots(y, j, t.down)
        fast = [n[6][0 if t.down else 1] for n in self._refs_of(y)]
        def stuck(k):                                              # =B2*(1+Inputs!$B$2) in both years: what has to stay has its $ sign
            return a[k][0] != c[k][0] and a[k][1] == c[k][1] and not fast[k] and c[k][1][0] == x.sheet
        odd = [k for k in range(len(a)) if stuck(k) or not self._same_way([a[k]], [c[k]])]
        if len(odd) != 1:
            return []
        k = odd[0]
        (s1, cross1, p1), (s2, cross2, p2) = a[k][1], c[k][1]
        if s1 != s2 or s1 != x.sheet or cross1 != cross2 or cross1[0] != cross1[1] or p1[0] != p1[1] or p2[0] != p2[1] or p1[0] not in at or p2[0] not in at:
            return []
        lag1, lag2 = at[i] - at[p1[0]], at[j] - at[p2[0]]
        def hit(z, q, other, level):
            return [{"x": z, "i": q, "of": "period", "said": f"{_neat(z.f)} takes the figure of another period than {other.at}", "why": f"{other.at} is {_neat(other.f)}",
                     "should": "Take the figure of the period that the rest of the row takes" if level == "fault" else "Work both out in the same way", "fix": copied(z, other), "level": level, "kind": "wrong period"}]
        if cross1[0] == ln.i:                                      # a row that builds on itself builds on the period before
            if lag1 == 1 and lag2 != 1 and lag2 != 0:
                return hit(y, j, x, "fault" if not stuck(k) or any(fast) else "question")
            return []
        if (lag1 == 0) == (lag2 == 0) or W.lagged(ln.label):
            return []
        now = late = 0
        for m in t.lines:
            for q in (i, j):
                z = m.cells.get(q)
                if m is not ln and z is not None and z.tree is not None:
                    ps = [r[1][2][0] for r in self._slots(z, q, t.down) if r[1][0] == x.sheet and r[1][1][0] != m.i and r[1][2][0] in at]
                    now, late = now + (bool(ps) and all(p == q for p in ps)), late + any(p != q for p in ps)
        z, q, other = (y, j, x) if lag2 else (x, i, y)
        return hit(z, q, other, "fault" if z is y and now >= 6 and not late else "question")

    # ---------------------------------------------------------------------------------------------- typed over a formula
    def _typed(self, t: Table, ln: Line, order: list) -> list:
        """A number typed where the formula of its row belongs. Nothing is said of actuals before a forecast, nor of a period in which half of the
        table is typed; what a note, a comment or a colour of its own marks as meant is a question."""
        cells = [(i, ln.cells[i]) for i in order if i in ln.cells]
        fs = [(i, x) for i, x in cells if x.tree is not None]
        if len(fs) < 2:
            return self._typed_beside(t, ln, order, cells, fs[0]) if fs else []
        first, out = fs[0][0], []
        at = {i: k for k, i in enumerate(order)}
        inner = [(i, x) for i, x in cells if x.typed and x.v and at[i] > at[first]]
        if 2 * len(inner) > len(fs):
            return self._typed_first(t, ln, order, cells, fs)
        for i, x in inner:
            k = at[i]
            before = [(j, y) for j, y in fs if at[j] < k][-2:]
            after = next(((j, y) for j, y in fs if at[j] > k), None)
            a, c = before[-1], after or (before[0] if len(before) == 2 else None)
            if c is None or not self._matches(a[1], a[0], c[1], c[0], t.down) or W.actual(t.heads[i].text) or not after and (W.terminal(t.heads[i].text) or W.budget(t.heads[i].text)):
                continue
            if self._drives(x, copied(x, a[1], c[1])):
                continue
            others = [m.cells[i] for m in t.lines if m is not ln and i in m.cells and a[0] in m.cells and m.cells[a[0]].tree is not None]
            by_hand = sum(y.typed and bool(y.v) for y in others)
            if by_hand and by_hand >= len(others) / 2:
                continue                                           # the whole period was typed
            alone = sum(1 for q, y in inner if abs(at[q] - k) == 1)
            steps = self._carries(a[1])
            if steps and self._noted_step(x):
                continue
            sure = not alone and not steps and not self._two_kinds(a[1], cells, [(i, x)], t.down) and (after or len(others) > by_hand)
            out.append(self._typed_hit(x, i, a[1], c[1], "between formulas" if after else "at the end of a row of formulas", "fault" if sure else "question"))
        return out + self._typed_first(t, ln, order, cells, fs)

    @staticmethod
    def _carries(y: Cell) -> bool:
        """=F2 in every month: the figure is carried on, and a new price is typed in the month it begins."""
        return y.tree[0] == "r" and y.tree[1] == y.sheet and (y.tree[2] == y.r and y.tree[3] == y.c - 1 or y.tree[3] == y.c and y.tree[2] == y.r - 1)

    def _two_kinds(self, y: Cell, run: list, odd: list, down: bool) -> bool:
        """A figure that is typed on some lines and worked out on others, as the lines are of two kinds: in a stock ledger a sale takes the average cost of the
        line before (=G6), and a purchase has the price that was paid. Another figure typed among the formulas of the column shows such a list, or a formula that
        takes another figure of the line before. Nothing proves then that a typed one took the place of a formula. An opening balance that is the closing one
        of the line before, and is in it, runs on from line to line, and one typed in between breaks it."""
        first = next((k for k, p in enumerate(run) if p[1].tree is not None), len(run))
        if down and any(x.typed and x.v and all(x is not q for _, q in odd) for _, x in run[first:]):
            return True
        own, line, fixed = (y.c, y.r, 0) if down else (y.r, y.c, 1)
        for n in walk(y.tree):
            if n[0] == "r" and not n[7] and n[1] == y.sheet and not n[6][fixed] and (n[2] if down else n[3]) == line - 1 and (n[3] if down else n[2]) != own:
                z = self.b.cells.get(n[1:4])
                before = (y.sheet, line - 1, own) if down else (y.sheet, own, line - 1)
                if z is None or z.tree is None or not any(m[0] == "r" and before in {q.key for q in self.b.inside(m)} for _, m in terms(z.tree)):
                    return True
        return False

    def _typed_beside(self, t: Table, ln: Line, order: list, cells: list, one: tuple) -> list:
        """A forecast of two years: one formula and one typed figure where the other lines have two formulas."""
        j, y = one
        beside = [(i, x) for i, x in cells if abs(order.index(i) - order.index(j)) == 1 and x.typed and x.v]
        rest = [m for m in t.lines if m is not ln and sum(c.tree is not None for c in m.cells.values()) >= 2]
        for i, x in beside:
            begins = min(order.index(i), order.index(j))
            pair = [m for m in rest if [order.index(q) for q in order if q in m.cells and m.cells[q].tree is not None] == [begins, begins + 1]]
            if len(pair) >= 2 and not self._drives(x, copied(x, y)) and begins + 2 == len(order) and begins >= 1 and not W.actual(t.heads[i].text) and x.key not in {c.key for c in self.b.reads(y)} \
                    and all(c.typed for q, c in cells if order.index(q) < begins):
                return [self._typed_hit(x, i, y, y, "beside a formula, in a period that the other lines work out", "question")]
        return []

    def _typed_first(self, t: Table, ln: Line, order: list, cells: list, fs: list) -> list:
        """The first year of the forecast typed, while the other lines work theirs out."""
        lead = [(i, x) for i, x in cells if order.index(i) < order.index(fs[0][0])]
        if len(lead) < 2 or not lead[-1][1].typed or not lead[-1][1].v or not all(x.typed for _, x in lead):
            return []
        (i, x), (j, y), (q, z) = lead[-1], fs[0], fs[1]
        if order.index(j) != order.index(i) + 1 or W.actual(t.heads[i].text) or not self._matches(y, j, z, q, t.down) or x.key in {c.key for _, f in fs for c in self.b.reads(f)}:
            return []
        if self._drives(x, copied(x, y, z)):
            return []
        rest = [m for m in t.lines if m is not ln and sum(c.tree is not None for c in m.cells.values()) >= 2 and i in m.cells and lead[-2][0] in m.cells]
        begun = [m for m in rest if m.cells[i].tree is not None and m.cells[lead[-2][0]].typed]
        if len(begun) < 2 or any(m.cells[i].typed for m in rest):
            return []
        return [self._typed_hit(x, i, y, z, "in the first period that the other lines work out", "question")]

    def _typed_hit(self, x: Cell, i: int, a: Cell, c: Cell, place: str, level: str) -> dict:
        note = self._noted(x)
        fix = copied(x, a, c)
        why = f"{a.at} is {_neat(a.f)}, so this period no longer follows the inputs"
        if note:
            why = f"{'A note says' if note != _COLOUR else 'It has'} {note}. {why}"
        return {"x": x, "i": i, "of": "typed", "said": f"{self.show(x.v, x)} is typed {place}", "why": why, "should": "Say whether it is meant to stay" if note else "Put the formula back" + (f": {fix}" if fix else ""),
                "fix": fix, "level": "question" if note else level, "kind": None}

    def _noted(self, x: Cell) -> str:
        """What the file says about a figure that was typed on purpose: a comment, words beside it or in a note that names it, a colour of its own."""
        if not hasattr(self, "_said_of"):
            self._said_of, self._remarks = {}, {}
            self._notes = [(y, W.norm(y.v), set(re.findall(r"[A-Z]{1,3}[1-9]\d*", y.v))) for y in self.b.cells.values() if isinstance(y.v, str) and y.f is None and W._has(y.v, _ON_PURPOSE)]
        if x.key not in self._said_of:
            self._said_of[x.key] = self._note_of(x)
        return self._said_of[x.key]

    def _note_of(self, x: Cell) -> str:
        cell = self.b.wb[x.sheet].cell(x.r, x.c)
        beside = self._remark(x)
        if beside:
            return f"'{' '.join(beside.split())[:80]}'"
        if cell.comment is not None and str(cell.comment.text or "").strip():
            return f"'{' '.join(str(cell.comment.text).split())[:80]}'"
        name, head = W.tokens(self.b.name(x)), self.b.named(x)[2]
        period = head.period if head is not None else None
        worked = any(2 * sum(z.tree is not None for z in ln.cells.values()) > len(ln.cells) - 1 for _, ln, _ in self.b.place.get(x.key, ()))
        for y, said, at in self._notes:
            if worked and self.b.name(x) == y.v.strip() and x.at not in at and not W.years(y.v):
                continue                                           # 'Actual contribution' names a line of formulas, it doesn't explain one typed figure in it
            years = {("Y", v) for v in W.years(y.v)}
            here = y.sheet == x.sheet and (y.r == x.r or y.c == x.c and self.b.name(x) == y.v.strip())
            if x.at in at or here and (not years or period in years or period is None or period[0] != "Y") or period in years and name and name <= W.tokens(y.v):
                return f"'{' '.join(y.v.split())[:80]}'"
        def colours(c):
            f, g = c.font.color if c.font is not None else None, c.fill
            return (str(f.rgb if f.type == "rgb" else (f.type, f.theme, f.indexed)) if f is not None else "", str(g.fgColor.rgb) if g is not None and g.fill_type else "")
        near = [self.b.cells.get((x.sheet, x.r + d, x.c + e)) for d, e in ((0, -1), (0, 1), (-1, 0), (1, 0))]
        near = [colours(self.b.wb[y.sheet].cell(y.r, y.c)) for y in near if y is not None and y.tree is not None]
        own = colours(cell)
        return _COLOUR if near and own not in near and own[0].upper() not in ("", "FF000000", "00000000") + tuple(n[0].upper() for n in near) or near and own[1] and all(own[1] != n[1] for n in near) else ""


    def _remark(self, x: Cell) -> str:
        """What stands in the row under a heading like "Note", where most of the other rows have nothing."""
        b = self.b
        if x.sheet not in self._remarks:
            found = []
            for r in b.head_rows[x.sheet]:
                for c, h in b.by_sheet[x.sheet].get(r, {}).items():
                    if isinstance(h.v, str) and len(h.v.split()) <= 3 and W._has(h.v, _REMARKS):
                        says = {q: row[c].v for q, row in b.by_sheet[x.sheet].items() if q > r and c in row and isinstance(row[c].v, str) and row[c].f is None}
                        lines = sum(1 for q, row in b.by_sheet[x.sheet].items() if q > r and len(row) >= 3)
                        found += [says] if 2 * len(says) <= max(lines, 2) else []
            self._remarks[x.sheet] = found
        return next((says[x.r] for says in self._remarks[x.sheet] if x.r in says), "")


def _plugged(x: Cell, y: Cell) -> bool:
    """A figure typed into the formula of x where the formula of y has none, and no more cells read for it."""
    (n, r), (m, q) = ([sum(p[0] == k for p in walk(z.tree)) for k in "nr"] for z in (x, y))
    return n > m and r <= q


def _touching(line: list, gap: int = 1) -> list:
    """The runs of cells without a gap between them, or with one of fewer than `gap` cells."""
    out: list = []
    for i, x in line:
        if not out or i - out[-1][-1][0] > gap:
            out.append([])
        out[-1].append((i, x))
    return [run for run in out if len(run) >= 3]


_RESULTS = frozenset(("ebitda", "ebit", "ebt", "gross_profit", "net_income", "cash_flow", "fcf", "cfads", "ev", "equity_value", "npv"))
_STATISTIC = W._phrases("average|mean|median|minimum|maximum|min|max|lowest|highest|high|low|quartile|std|count|moyenne|moyen|mediane|متوسط|الوسيط|الادنى|الاقصى")
_COLOUR = "a colour of its own"
_REMARKS = W._phrases("note|notes|comment|comments|remark|remarks|remarque|remarques|commentaire|commentaires|observation|observations|ملاحظة|ملاحظات|تعليق")
_ON_PURPOSE = W._phrases("override|overridden|overwritten|manual|manually|actual|restated|restatement|contract|contracted|signed|agreed|guidance|one off|one time|confirmed|invoiced|as reported|hard coded|hardcoded|"
                         "reel|reelle|retraite|retraitee|contrat|signe|convenu|saisi|saisie|manuel|فعلي|فعلية|يدوي|يدويا|عقد|العقد|متفق عليه|معاد|مؤكد")


class Parts(Rows):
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
                if {x.where, y.where} & {f["where"] for f in self.out}:
                    continue                                       # one of the two is told already, and nothing is copied from a cell that is wrong
                if one is None or two is None or one.v == two.v or W.shock(t.heads[j].text) or W.shock(t.heads[i].text):
                    continue
                others = [z for z in b.by_sheet[x.sheet][x.r].values() if z.r == x.r and z.key not in (x.key, y.key) and z.tree is not None]
                like_x, like_y = (sum(_far(z) == _far(q) for z in others) for q in (x, y))
                if like_y > like_x:
                    x, y, one, two = y, x, two, one                # the columns beside them show which of the two is the odd one
                sure = like_x != like_y and not (t.heads[i].case or t.heads[j].case)
                self.say("odd_row", y, f"{_neat(y.f)} reads {b.called(two)} ({two.where}), and {x.at} beside it reads {b.called(one)} ({one.where})",
                         "Every other row of the two columns is worked out in the same way", "Use the same formula in both" + ("" if sure else f". Nothing here says which of {x.at} and {y.at} is right"),
                         level="fault" if sure else "question", fix=copied(y, x) if sure else None)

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
                        self.say("ranges", x, f"{_neat(x.f)} pairs rows {a[0]} to {a[1]} with rows {c[0]} to {c[1]}" if tall else f"{_neat(x.f)} pairs two ranges that start or end in different columns",
                                 "Each figure is matched with the one of another line", "Give both ranges the same first and last cell")
                        break

    def empty_reads(self) -> None:
        """A copied formula that walked off its input: it multiplies by a cell of a line that holds nothing at all, while its neighbour reads the figure
        before it. A blank inside a list means none: a day off, an item that wasn't ordered."""
        b = self.b
        self._lost_inputs()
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
                        if z is not None and z.num and z.v and self._outside(m, dr, dc):
                            self.say("empty_input", x, f"{_neat(x.f)} reads {m[1]}!{_at(m)}, which is empty", f"{y.at} reads {z.where} ({b.called(z)}), so the reference moved when the formula was copied",
                                     "Fix the reference with $ signs", fix=swapped(x, m, z.r, z.c, z.r, z.c))
                            return

    def _lost_inputs(self) -> None:
        """Interest and tax that take their rate from under their own year, where only the first year has one: =B2*B5, =C2*C5 with C5 empty is nothing on a
        balance. For any other line a blank means none: a discount given in one year, the hours of somebody who left, a gain that is taxed once."""
        b = self.b
        for t in self._tables("period"):
            if t.down:
                continue
            for ln in t.lines:
                xs = [x for _, x in sorted(ln.cells.items()) if x.tree is not None]
                if len(xs) < 3 or len({_far(x) for x in xs}) != 1 or xs[0].tree[0] != "o" or xs[0].tree[1] != "*" or any(q.c != xs[0].c + k for k, q in enumerate(xs)):
                    continue
                first, rest = xs[0], xs[1:]
                for m, other in ((first.tree[2], 3), (first.tree[3], 2)):
                    z = b.cells.get(m[1:4]) if m[0] == "r" and not m[7] and not m[6][1] else None
                    if z is None or not z.num or not z.v or z.tree is not None or any(c > z.c and y.v is not None for c, y in b.by_sheet[m[1]].get(m[2], {}).items()):
                        continue
                    base = [x.tree[other] for x in rest]
                    if not all(n[0] == "r" and any(y.num and abs(y.v) >= 1 for y in b.inside(n)) for n in base) or abs(z.v) >= 1:
                        continue                                   # the empty one is the share, and what it is taken of is an amount
                    if b.kind(first) not in ("interest", "tax") and b.kind(z) not in ("rate", "base_rate", "tax_rate"):
                        continue
                    for x in rest:
                        n = x.tree[5 - other]
                        fix = swapped(x, (*n[:6], (True,) * 4, n[7]), z.r, z.c, z.r, z.c)
                        self.say("empty_input", x, f"{_neat(x.f)} reads {_at(n) if n[1] == x.sheet else f'{n[1]}!{_at(n)}'}, which is empty", f"{first.at} reads {z.where} ({b.called(z)}), the only one of its row, and the formula was copied without a $",
                                 f"Write {fix}" if fix else f"Point it at {z.where}", fix=fix)
                    break

    def _outside(self, m: tuple, dr: int, dc: int) -> bool:
        """The empty cell stands beyond the inputs: nothing names its line, nothing else stands in it, and no figure follows after it."""
        rows, heads = self.b.by_sheet[m[1]], self.b.head_rows[m[1]]
        line = rows.get(m[2], {}).values() if dr else [row[m[3]] for r, row in rows.items() if m[3] in row]
        if any(y.v is not None for y in line) or any(m[3] in hs for hs in heads.values()) and dc:
            return False
        return not any((y := self.b.cells.get((m[1], m[2] - dr * k, m[3] - dc * k))) is not None and y.num for k in range(1, 4))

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
                self.say("years", x, f"{_neat(x.f)} spreads the change over {num:g} years", f"{b.called(c)} to {b.called(a)} is {p[1] - q[1]} years", f"Use {p[1] - q[1]}",
                         fix=x.f.replace(f"1/{num:g}", f"1/{p[1] - q[1]}") if e[3][0] == "n" and len(re.findall(rf"1/{num:g}(?![\d.])", x.f)) == 1 else None)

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


# ------------------------------------------------------------------------------------------------ the repair of a cell
def flat(f) -> str:
    """A formula without the marks that don't change what it reads."""
    return re.sub(r"[\s$']", "", str(f)).upper()


def copied(x: Cell, y: Cell, z: Cell | None = None) -> str | None:
    """What stands in x when the formula of y is copied there. z, a third cell of the pattern, shows which references move along and which stay: a
    script often writes them without $ signs. None when that can't be told, or when x holds it already."""
    if y.f is None or not x.sheet == y.sheet == (z or y).sheet:
        return None
    try:
        out = _moved(y.f, y, x)
        if z is not None and flat(_moved(y.f, y, z)) != flat(z.f):
            a, c = Tokenizer(y.f).items, Tokenizer(z.f).items
            if len(a) != len(c):
                return None
            parts = []
            for p, q in zip(a, c):
                stays = flat(p.value) == flat(q.value)
                if not stays and (p.subtype != Token.RANGE or flat(_moved("=" + p.value, y, z)) != flat("=" + q.value)):
                    return None
                parts.append(p.value if stays else _moved("=" + p.value, y, x)[1:])
            out = "=" + "".join(parts)
    except (TranslatorError, TokenizerError, ValueError):
        return None
    return None if "#REF" in out or flat(out) == flat(x.f or "") else out


def _moved(f: str, y: Cell, x: Cell) -> str:
    return Translator(f, origin=y.at).translate_formula(x.at)


def address(y: Cell, here: str) -> str:
    """A cell as a formula on the sheet `here` names it."""
    return y.at if y.sheet == here else f"{_sheet(y.sheet)}!{y.at}"


def _sheet(name: str) -> str:
    return name if re.fullmatch(r"[A-Za-z_][A-Za-z_]*", name) else "'" + name.replace("'", "''") + "'"


def swapped(x: Cell, n: tuple, r1: int, c1: int, r2: int, c2: int) -> str | None:
    """The formula of x with its reference n on other cells; its $ signs and everything else stay as they are written."""
    try:
        items = Tokenizer(x.f).items
    except (TokenizerError, ValueError):
        return None
    out, hits = [], 0
    for t in items:
        v = t.value
        if t.type == Token.OPERAND and t.subtype == Token.RANGE and re.fullmatch(r"(?:.*!)?\$?[A-Za-z]{1,3}\$?\d+(?::\$?[A-Za-z]{1,3}\$?\d+)?", v) and ref(v, x.sheet)[1:6] == n[1:6]:
            hits += 1
            row1, col1, row2, col2 = ("$" if m else "" for m in n[6])
            first, last = f"{col1}{letters(c1)}{row1}{r1}", f"{col2}{letters(c2)}{row2}{r2}"
            v = v.rpartition("!")[0] + ("!" if "!" in v else "") + (first if not n[7] and (r1, c1) == (r2, c2) else f"{first}:{last}")
        out.append(v)
    return "=" + "".join(out) if hits == 1 else None


_RANK = {"=": 0, "<>": 0, "<": 0, ">": 0, "<=": 0, ">=": 0, "&": 1, "+": 2, "-": 2, "*": 3, "/": 3, "^": 4}


def written(n, here: str, over: int = 0) -> str:
    """A formula tree as text."""
    t = n[0]
    if t == "n":
        return f"{n[1]:.15g}"
    if t == "s":
        return '"' + n[1].replace('"', '""') + '"'
    if t == "b":
        return str(n[1]).upper()
    if t == "x":
        return ""
    if t == "r":
        ends = [f"{'$' if n[6][k + 1] else ''}{letters(n[k + 3])}{'$' if n[6][k] else ''}{n[k + 2]}" for k in (0, 2)]
        return ("" if n[1] == here else _sheet(n[1]) + "!") + (":".join(ends) if n[7] else ends[0])
    if t == "u":
        return f"-{written(n[2], here, 5)}" if n[1] == "-" else f"{written(n[2], here, 5)}%"
    if t == "f":
        return f"{n[1]}({','.join(written(a, here) for a in n[2])})"
    k = _RANK[n[1]]
    said = f"{written(n[2], here, k)}{n[1]}{written(n[3], here, k + 1)}"
    return f"({said})" if k < over else said


def rebuilt(x: Cell, old, new) -> str | None:
    """The formula of x with one part of its tree in place of another; None when the tree doesn't give the formula back as it is written."""
    def put(n):
        if n is old:
            return new
        if n[0] == "o":
            return (*n[:2], put(n[2]), put(n[3]))
        if n[0] == "u":
            return (*n[:2], put(n[2]))
        return (*n[:2], [put(a) for a in n[2]]) if n[0] == "f" else n
    if x.tree is None or flat("=" + written(x.tree, x.sheet)) != flat(x.f):
        return None
    out = "=" + written(put(x.tree), x.sheet)
    return None if flat(out) == flat(x.f) else out


# ------------------------------------------------------------------------------------------------ signs
def unsigned(n) -> str:
    """What a formula does, whatever its signs and addresses are: =-B5*Inputs!$B$4 and =D5*Inputs!$B$4 are the same."""
    t = n[0]
    if t == "o":
        if n[1] == "*" and ("n", 1.0) in _ones(n):
            return unsigned(n[3] if _one(n[2]) else n[2])
        return f"({unsigned(n[2])}{'±' if n[1] in '+-' else n[1]}{unsigned(n[3])})"
    if t == "u":
        return unsigned(n[2]) + ("%" if n[1] == "%" else "")
    if t == "f":
        return f"{n[1]}({','.join(unsigned(a) for a in n[2])})"
    return ("A" if n[7] else "R") if t == "r" else f"{abs(n[1]):g}" if t == "n" else "T"


def _one(n) -> bool:
    return n[0] == "n" and abs(n[1]) == 1


def _ones(n) -> tuple:
    return tuple(("n", 1.0) for m in n[2:4] if _one(m))


def signed(n, s: int = 1) -> list:
    """[(sign, part)] of a formula from left to right: with which sign each figure ends up in the result."""
    t = n[0]
    if t == "u":
        return signed(n[2], -s if n[1] == "-" else s)
    if t == "n":
        return [(s if n[1] >= 0 else -s, ("n", abs(n[1])))]
    if t == "o" and n[1] in "+-":
        return signed(n[2], s) + signed(n[3], s if n[1] == "+" else -s)
    if t == "o" and n[1] in "*/":
        if n[1] == "*" and (_one(n[2]) or _one(n[3])):
            one, other = (n[2], n[3]) if _one(n[2]) else (n[3], n[2])
            return signed(other, s if one[1] > 0 else -s)
        sides = []
        for m in n[2:4]:
            got = signed(m)
            if all(k < 0 for k, _ in got):
                got, s = [(1, p) for _, p in got], -s
            sides.append(got)
        return [(k * s, p) for k, p in sides[0]] + sides[1]
    if t == "f" and n[1] == "SUM":
        return [p for a in n[2] for p in signed(a, s)]
    if t == "f":
        return [(s, ("f", n[1])), *(p for a in n[2] for p in signed(a))]
    if t == "o":
        return signed(n[2], s if n[1] == "^" else 1) + signed(n[3])
    return [(s, n)]
