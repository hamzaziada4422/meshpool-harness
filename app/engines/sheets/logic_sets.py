"""Cells that belong together as a set: the parts of a list and their total, the choices of a case, the lines that each take one figure of a table. Part of
logic.py. What is compared is which cells are taken, how often, and which are left over. What can't be shown to be a slip is asked."""
from __future__ import annotations

from collections import Counter, defaultdict

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, terms, walk
from engines.sheets.logic_parts import _COLOUR, copied, swapped, written


def _alone(x: Cell) -> tuple | None:
    """The range of =SUM(A1:A9), when that is all the formula is."""
    t = x.tree
    return x.refs[0] if t is not None and t[0] == "f" and t[1] == "SUM" and len(t[2]) == 1 and t[2][0][0] == "r" and len(x.refs) == 1 and x.refs[0][7] else None


class Sets:
    # ---------------------------------------------------------------------------------------------- the parts of a list
    def parts_of_a_list(self) -> None:
        """Open orders are rows 2 to 6, shipped ones rows 8 to 13, and a total adds the two: row 7 is in neither. Or row 7 is in both."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or x.tree[0] != "o" or x.tree[1] != "+" or not 2 <= len(x.refs) <= 6 or any(n[7] or n[1] != x.sheet for n in x.refs):
                continue
            ys = [b.cells.get(n[1:4]) for n in x.refs]
            ns = [_alone(y) if y is not None else None for y in ys]
            if not all(ns) or len({(n[1], n[3], n[5]) for n in ns}) != 1 or ns[0][3] != ns[0][5] or ns[0][1] == x.sheet and ns[0][3] == x.c:
                continue
            line = sorted(zip(ns, ys), key=lambda p: p[0][2])
            for (m, y), (n, z) in zip(line, line[1:]):
                held = [q for r in range(min(m[4] + 1, n[2]), max(m[4], n[2] - 1) + 1) if (q := b.cells.get((m[1], r, m[3]))) is not None and q.num and q.v]
                if not held or len(held) > 2 or any(k.sheet == q.sheet and k.c == q.c for q in held for k in b.reads(q)):
                    continue
                at, what = " and ".join(q.where for q in held), " and ".join(self.show(q.v, q) for q in held)
                if m[4] >= n[2]:
                    self.say("sum_twice", x, f"{y.where} is {y.f} and {z.where} is {z.f}, and both are added here", f"{at}, {what}, is counted twice", "Say in which of the two it belongs", level="fault", kind="total that counts twice")
                else:
                    self.say("sum_row", x, f"{y.where} is {y.f} and {z.where} is {z.f}", f"{at}, {what}, stands between them and is in neither", "Say in which of the two it belongs, or why it is left out", level="question")

    def lines_in_one_sum(self) -> None:
        """=SUM(B4:I5) over the copies sold and the sales worked out from them: one row of the two is made of the other."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            n = _alone(x)
            if n is None or x.where in told or not 1 <= n[4] - n[2] <= 5 or n[5] - n[3] < 2:
                continue
            rows = defaultdict(list)
            for q in b.inside(n):
                if q.num:
                    rows[q.r].append(q)
            if len(rows) != n[4] - n[2] + 1:
                continue
            made = [(r, k) for r, qs in rows.items() for k in rows if k != r and all(q.tree is not None and any(p.r == k and p.c == q.c for p in b.reads(q)) for q in qs)]
            def whole(r, k):                                       # a result holds its costs; 3% of the sales on top of the sales is another line
                q = rows[r][0]
                return any(m[0] == "r" and m[1] == q.sheet and m[2] <= k <= m[4] for _, m in terms(q.tree)) or b.row_name(*q.key)[0] and all(abs(p.v) > abs(q2.v) for p, q2 in zip(rows[r], rows[k]) if q2.v)
            made = [m for m in made if whole(*m)]
            if not made:
                continue
            r, k = made[0]
            one, other = rows[r][0], rows[k][0]
            self.say("sum_twice", x, f"{x.f[:60]} adds up {b.called(one)} (row {r}) and {b.called(other)} (row {k}) together", f"Row {r} is worked out from row {k}: {one.at} is {one.f[:50]}",
                     "Say which of the two rows is meant", level="question", kind="total that counts twice")

    def last_left_out(self) -> None:
        """A sum on another sheet, or under the row, that takes every month of it but the last one."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            n = _alone(x)
            if n is None or x.where in told or n[1] == x.sheet and (x.r == n[2] or b.is_read((x.sheet, x.r, x.c)) and self.b_period(x) and len(b.by_sheet[x.sheet][x.r]) > 3) or n[1] not in b.by_sheet or n[2] != n[4] or n[5] - n[3] < 3 or any(ch.isdigit() for ch in b.name(x)) or b.beside(x) or self._said_apart(x, x):
                continue
            row, sh = b.by_sheet[n[1]].get(n[2], {}), n[1]
            head = lambda c: (h.period if (h := b.header(sh, n[2], c)) is not None else None)  # noqa: E731 - read four times in the next lines
            if head(n[3]) is None or head(n[3] - 1) is not None and row.get(n[3] - 1) is not None and row[n[3] - 1].num:
                continue
            after = [c for c in range(n[5] + 1, n[5] + 4) if c in row and row[c].num and row[c].v]
            if len(after) != 1 or after[0] != n[5] + 1 or head(after[0]) is None or head(n[5]) is None or head(after[0])[0] != head(n[5])[0] or head(n[5] - 1) is None \
                    or head(after[0])[1] - head(n[5])[1] != head(n[5])[1] - head(n[5] - 1)[1] or row[after[0]].tree is None or n[5] not in row or row[n[5]].tree is None \
                    or self._made(row[after[0]]) != self._made(row[n[5]]):
                continue
            q = row[after[0]]
            if sum(_alone(y) is not None and _alone(y)[1:4] == n[1:4] and _alone(y)[5] != n[5] for y in b.by_sheet[x.sheet][x.r].values() if y.tree is not None):
                continue                                           # a running total: its row ends one period further in every cell
            others = [_alone(y) for y in b.formulas if y.sheet == x.sheet and y.key != x.key and _alone(y) is not None and _alone(y)[1] == sh and _alone(y)[3] == n[3]]
            if any(m[5] == n[5] for m in others):
                continue                                           # the others on this sheet end there as well
            self.say("sum_period", x, f"{x.f[:60]} leaves out the last period of the row", f"{q.where}, {self.show(q.v, q)}, belongs to the same row and is worked out like the others", "Say whether it belongs in the sum", level="question", fix=swapped(x, n, n[2], n[3], n[4], after[0]))

    def total_without_its_line(self) -> None:
        """Each line divided by a total of the lines, and the last one is not in that total: the shares add up to more than all of it."""
        b, done = self.b, set()
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or not x.num:
                continue
            for m in walk(x.tree):
                if m[0] != "o" or m[1] != "/" or m[3][0] != "f" or m[3][1] != "SUM" or len(m[3][2]) != 1 or m[3][2][0][0] != "r" or not m[3][2][0][7]:
                    continue
                n = m[3][2][0]
                over = [k for k in walk(m[2]) if k[0] == "r" and not k[7] and k[1] == n[1] and (n[2] == n[4] == k[2] and k[3] in (n[5] + 1, n[3] - 1) or n[3] == n[5] == k[3] and k[2] in (n[4] + 1, n[2] - 1))]
                same = [y for y in b.formulas if y.sheet == x.sheet and y.key != x.key and n in y.refs and (y.r == x.r or y.c == x.c) and self._made(y) == self._made(x)] if over else []
                q = b.cells.get(over[0][1:4]) if over else None
                if len(same) >= 2 and q is not None and q.num and q.v and (n, over[0]) not in done:
                    done.add((n, over[0]))
                    self.say("ranges", x, f"{x.f[:70]} divides {q.where} by a total that doesn't hold it", f"The total takes {written(n, x.sheet)}, and {self.show(q.v, q)} in {q.at} stands beside it. The other {len(same)} lines are divided by the same total",
                             f"Take {q.at} into the total in every line, or say why it stays out", level="question")

    def uneven_ranges(self) -> None:
        """=SUM(D5:D7)/SUM(C5:C8) in a row where every other ratio takes as many lines above as below."""
        b = self.b
        told = {f["where"] for f in self.out}
        def sizes(x):
            t = x.tree
            if t is None or t[0] != "o" or t[1] != "/" or any(m[0] != "f" or m[1] != "SUM" or len(m[2]) != 1 or m[2][0][0] != "r" for m in t[2:4]):
                return None
            return [m[2][0][4] - m[2][0][2] + m[2][0][5] - m[2][0][3] for m in t[2:4]]
        for x in b.formulas:
            mine = sizes(x)
            if mine is None or mine[0] == mine[1] or x.where in told:
                continue
            near = [(y, sizes(y)) for y in self._stack(x)]
            near = [(y, n) for y, n in near if n]
            if len(near) >= 2 and all(n[0] == n[1] for _, n in near):
                self.say("ranges", x, f"{x.f[:70]} divides the sum of {mine[0] + 1} cells by the sum of {mine[1] + 1}", f"{near[0][0].at} and the others beside it take as many cells above as below: {near[0][0].f[:60]}",
                         "Give both sums the same lines, or say why they differ", level="question")

    def another_year_in_it(self) -> None:
        """"Profit 2026" over five quarters, one of them of 2025."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            n = _alone(x)
            if n is None or x.where in told or n[2] != n[4] and n[3] != n[5]:
                continue
            name = b.name(x)
            ys = W.years(name)
            if len(ys) != 1 or W.year_named(name)[1] != "own" or W.lagged(name) or self.b_period(x):
                continue
            place = next(((t, ln) for q in b.inside(n)[:1] for t, ln, _ in b.place.get(q.key, ()) if t.of == "period"), None)
            if place is None:
                continue
            t, ln = place
            per = {ln.cells[i].key: h.period for i, h in t.heads.items() if i in ln.cells and h.period and h.period[0] in "QM"}
            took = [per.get(q.key) for q in b.inside(n)]
            if not took or None in took or len({p[0] for p in took}) != 1:
                continue
            many = {"Q": 4, "M": 12}[took[0][0]]
            whole = {k: p for k, p in per.items() if p[0] == took[0][0] and (p[1] - 1) // many == ys[0]}
            if len(whole) != many or {k for q in b.inside(n) for k in (q.key,)} == set(whole):
                continue
            strange = [q for q in b.inside(n) if q.key not in whole]
            if strange and len(took) - len(strange) == many and all(b.header(q.sheet, q.r, q.c) is not None for q in strange):
                keys = sorted(whole)
                self.say("sum_period", x, f"{x.f[:60]} takes {len(took)} periods", f"Those of {ys[0]} are {b.cells[keys[0]].at} to {b.cells[keys[-1]].at}, and {self.show(strange[0].v, strange[0])} in {strange[0].at} is of another year", f"Take those of {ys[0]} alone, or say which periods the year has",
                         level="question", fix=None)

    # ---------------------------------------------------------------------------------------------- one figure for each line
    def same_choice_twice(self) -> None:
        """=CHOOSE(B1,C4,D4,D4), and E4 holds a figure that nothing reads."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or x.tree[0] != "f" or x.tree[1] != "CHOOSE" or len(x.tree[2]) < 3 or self._noted(x) not in ("", _COLOUR):
                continue
            took = [m[1:4] for m in x.tree[2][1:] if m[0] == "r" and not m[7]]
            twice = [k for k, n in Counter(took).items() if n > 1]
            if len(took) != len(x.tree[2]) - 1 or len(twice) != 1:
                continue
            sh, r, c = twice[0]
            across = len({k[1] for k in took}) == 1
            ends = sorted({k[2] if across else k[1] for k in took})
            free = [q for k in (ends[0] - 1, ends[-1] + 1) if (q := b.cells.get((sh, r, k) if across else (sh, k, c))) is not None and q.num and q.r not in b.head_rows[sh] and not W.period(q.v) and not b.is_read(q.key)]
            if len(free) == 1:
                self.say("same_case", x, f"{x.f[:70]} takes {b.cells[twice[0]].where} for two of the cases", f"{free[0].where} holds {self.show(free[0].v, free[0])}, and no formula reads it", "Say whether the two cases are meant to be the same",
                         level="question", kind="reference to another line or period")

    def links_beside(self) -> None:
        """Three links under each other to the lowest, the middle and the highest of a table: two of them take the same cell, or one takes another column."""
        b = self.b
        told = {f["where"] for f in self.out}
        for sh in b.sheets:
            by = defaultdict(list)
            for x in b.formulas:
                if x.sheet == sh and x.link is not None and x.num and len(x.refs) == 1 and x.refs[0][1] != sh:
                    by[x.c].append(x)
            for xs in by.values():
                xs.sort(key=lambda x: x.r)
                run: list = []
                for x in [*xs, None]:
                    if run and (x is None or x.r != run[-1].r + 1):
                        self._links_of(run, told)
                        run = []
                    if x is not None:
                        run.append(x)

    def _links_of(self, run: list, told: set) -> None:
        b = self.b
        if not 3 <= len(run) <= 6 or len({x.refs[0][1] for x in run}) != 1 or any(x.where in told or self._noted(x) not in ("", _COLOUR) for x in run):
            return
        at = [x.refs[0][1:4] for x in run]
        if any(b.cells.get(k) is None or b.cells[k].tree is None for k in at) or max(k[1] for k in at) - min(k[1] for k in at) > 4:
            return                                                 # figures that are worked out side by side: the statistics under a table
        cols, twice = Counter(k[2] for k in at), [k for k, n in Counter(at).items() if n > 1]
        if len(twice) == 1 and len(cols) == 1:
            two = [x for x, k in zip(run, at) if k == twice[0]]
            free = [q for r in range(min(k[1] for k in at) - 1, max(k[1] for k in at) + 2) if (q := b.cells.get((at[0][0], r, at[0][2]))) is not None and q.tree is not None and q.key not in at and not b.is_read(q.key) and q.num]
            if len(two) == 2 and free:
                self.say("wrong_link", two[0], f"{b.called(two[0])} and {b.called(two[1])} in {two[1].at} both take {b.cells[twice[0]].where}", f"{free[0].where} beside it holds {self.show(free[0].v, free[0])}, and nothing reads it",
                         "Say which of the two is meant to take it", level="question", kind="reference to another line or period")
        elif not twice and len(cols) == 2 and min(cols.values()) == 1 and max(cols.values()) >= 2:
            odd = next(x for x, k in zip(run, at) if cols[k[2]] == 1)
            k, col = odd.refs[0][1:4], cols.most_common(1)[0][0]
            right = b.cells.get((k[0], k[1], col))
            if right is not None and right.num and right.tree is not None and not b.is_read(right.key):
                self.say("wrong_link", odd, f"{odd.f} takes {b.called(b.cells[k])}", f"The links beside it take another column, where {right.where} holds {self.show(right.v, right)} and nothing reads it", "Say which of the two columns is meant",
                         level="question", kind="reference to another line or period")

    # ---------------------------------------------------------------------------------------------- one of two or three columns
    def like_the_first(self) -> None:
        """The first year has nothing before it, so its increase is the whole amount. A later year with the same formula has a year before it."""
        b = self.b
        told = {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period" or t.down or any(h.period and h.period[0] != "Y" for h in t.heads.values()):
                continue
            order = t.order()
            for ln in t.lines:
                fs = [(i, ln.cells[i]) for i in order if i in ln.cells]
                if len(fs) < 3 or any(x.tree is None or not x.refs for _, x in fs):
                    continue
                ways = [self._made(x) for _, x in fs]
                late = [k for k in range(2, len(fs)) if ways[k] == ways[0]]
                rest = {w for k, w in enumerate(ways) if k and k not in late}
                x = fs[late[0]][1] if len(late) == 1 else None
                if x is None or len(rest) != 1 or x.where in told or self._noted(x) not in ("", _COLOUR):
                    continue
                y = next(y for (_, y), w in zip(fs, ways) if w in rest)
                back = {n[3] - y.c for n in y.refs if n[1] == y.sheet}
                fix = copied(x, y)
                if len(back) >= 2 and min(back) == -1 and fix:
                    self.say("odd_row", x, f"{x.f[:70]} is worked out like the first year, {fs[0][1].at}", f"{y.at} takes off the year before: {y.f[:60]}", f"Write {fix[:80]}, or say why this year stands alone", level="question", fix=fix)

    # ---------------------------------------------------------------------------------------------- the inputs that nothing reads
    def unread(self) -> None:
        """A sheet of nothing but labelled figures: some of them drive the model, and others are read by no formula. One question names them all."""
        b = self.b
        told = {f["where"] for f in self.out}

        def explained(x):                                          # a limit to compare with, or a figure with its source beside it: there to be read
            row = b.by_sheet[x.sheet][x.r].values()
            return W.limit(b.name(x)) or any(isinstance(y.v, str) and y.v.strip() and (h := b.header(y.sheet, y.r, y.c)) is not None and W.names_source(h.text) for y in row)
        for sh in b.sheets:
            typed = [x for x in b.cells.values() if x.sheet == sh and x.num and not W.period(x.v)]
            if not 3 <= len(typed) <= 60 or any(x.tree is not None or x.f is not None for x in typed) or len({x.c for x in typed}) != 1:
                continue
            idle = [x for x in typed if x.v and not b.is_read(x.key) and b.name(x) and b.beside(x) and x.where not in told and not explained(x)]
            if not idle or len(idle) == len(typed):
                continue
            names = ", ".join(f"{b.called(x)} in {x.at}" for x in idle[:4]) + (f" and {len(idle) - 4} more" if len(idle) > 4 else "")
            self.say("dead_input", idle[0], f"no formula reads {names}", f"{'Another figure of the sheet drives' if len(typed) - len(idle) == 1 else f'The other {len(typed) - len(idle)} figures of the sheet drive'} the model, and changing {'this one' if len(idle) == 1 else 'these'} changes nothing", "Link them to what they should drive, or say that they are there to be read",
                     level="question")

    def takes_nothing(self) -> None:
        """A multiple that divides B20, an empty cell in an empty row between two blocks."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or len(x.refs) > 4 or x.tree[0] != "o" or x.tree[1] not in "*/":
                continue
            for n in x.refs:
                rows = b.by_sheet.get(n[1], {})
                if n[7] or n[1] not in b.sheets or rows.get(n[2]) or not rows.get(n[2] - 1) or not any(r > n[2] for r in rows):
                    continue
                y = rows[n[2] - 1].get(n[3])
                self.say("wrong_link", x, f"{x.f[:70]} takes {written(n, x.sheet)}, an empty cell in an empty row", f"{b.called(y)} stands above it in {y.where}, {self.show(y.v, y)}" if y is not None and y.num else "So the result is worked out from nothing",
                         "Say which figure is meant", level="question", kind="reference to another line or period")
                break

    # ---------------------------------------------------------------------------------------------- a result that shows the slip of an input
    def ratio_apart(self) -> None:
        """EV over EBITDA of 0.007 in a column of 8 to 14: one of the two figures of that line is typed in another unit."""
        b = self.b
        told = {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or not x.num or not x.v or x.tree[0] != "o" or x.tree[1] != "/" or len(x.refs) != 2 or any(n[7] or n[1] != x.sheet or n[2] != x.r for n in x.refs):
                continue
            line = [y for y in self._run_of(x, False) if y.tree is not None and self._made(y) == self._made(x) and y.v]
            vs = sorted(y.v for y in line)
            if len(vs) < 3 or vs[0] <= 0 or vs[-1] > 4 * vs[0] or x.v < 0 or not (x.v * 100 < vs[0] or x.v > 100 * vs[-1]):
                continue
            parts = [z for z in b.reads(x) if z.typed and z.v]
            if not parts or any(z.where in told for z in parts):
                continue
            def off(z):
                rest = sorted(abs(k.v) for k in self._run_of(z, False) if k.v)
                return max(abs(z.v) / rest[len(rest) // 2], rest[len(rest) // 2] / abs(z.v)) if rest else 0
            z = max(parts, key=off)
            told.add(z.where)
            self.say("scale", z, f"{self.show(z.v)} makes {b.called(x)} in {x.at} {self.show(x.v)}", f"The other lines of that column lie between {self.show(vs[0])} and {self.show(vs[-1])}", "Check the figure and its unit against the source", level="question")
