"""What a reviewer asks when he reads the names beside the figures: "% of wages" that is taken on wages and training, "Sales in March" that links
February, a present value nobody discounted, a figure a thousand times those beside it. Part of logic.py.

Each of these says a fault only where the file itself proves it; the rest is a question."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, terms, walk
from engines.sheets.logic_meaning import _OTHER_TAX, _day
from engines.sheets.logic_parts import _COLOUR, _STATISTIC, address, copied, rebuilt, swapped


class Sense:
    def named_base(self) -> None:
        """A rate "% of wages" times another line than Wages. Any line that the table names counts, whether or not its name is a measure we know."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            by = defaultdict(list)
            for ln in t.lines:
                by[_plain(ln.label)].append(ln)
            for ln in t.lines:
                hits = []
                xs = [(i, ln.cells[i]) for i in t.order() if i in ln.cells and ln.cells[i].tree is not None and not b.is_ratio(ln.cells[i]) and self._shares(ln.cells[i])]
                for i, x in xs:
                    hits += [h for h in [self._line_named(by, ln, i, x)] if h]
                if not hits or len(hits) < len(xs) - 1 or any(x.where in told for _, x in xs):
                    continue
                x, said, of, base, right = hits[0]
                more = f", and so do {len(hits) - 1} more cells of the line up to {hits[-1][0].at}" if len(hits) > 1 else ""
                self.say("rate_base", x, f"{x.f[:60]} takes the rate on {', '.join(b.called(y) for y in base[:3])}{more}", f"{said}, and {of.label} stands in {right.at}", f"Take the rate on {right.at}",
                         level="fault", fix=self._rebased(x, right))

    def _line_named(self, by: dict, ln, i, x: Cell) -> tuple | None:
        b = self.b
        for _, rate, base in self._shares(x):
            src = b.source(rate)
            for text in dict.fromkeys((b.beside(src), b.name(src), b.name(rate))):
                m = _PERCENT_OF.search(" " + W.norm(text)[1:] if text else "")
                want = by.get(_plain(m[1]), []) if m else []
                if len(want) != 1 or want[0] is ln or i not in want[0].cells or not want[0].cells[i].num:
                    continue
                right = want[0].cells[i]
                cells = [y for n in walk(base) if n[0] == "r" for y in b.inside(n)[:12] if y.num and not b.is_ratio(y)]
                if not cells or right.key in {b.source(y).key for y in cells} | {y.key for y in cells} and len(cells) == 1:
                    return None
                parts = {y.key for y in b.reads(right)} if right.tree is not None else set()
                if {y.key for y in cells} == parts or any(b.place.get(y.key) is None or not any(l2.i != ln.i for _, l2, _ in b.place[y.key]) for y in cells):
                    return None                                    # the parts of that line, one by one, are that line
                got = [s * y.v for s, n in terms(base) if n[0] == "r" for y in b.inside(n) if y.num]
                if len(got) >= len(cells) and abs(abs(sum(got)) - abs(right.v)) <= 1e-6 * max(1.0, abs(right.v)):
                    return None
                return x, f"{src.where} says '{m[0].strip()}'", want[0], cells, right
        return None

    def _rebased(self, x: Cell, right: Cell) -> str | None:
        """The formula with that line in the place of the base it has now."""
        sides = [(n, base) for n, _, base in self._shares(x)]
        if len(sides) != 1 or right.sheet != x.sheet:
            return None
        return rebuilt(x, sides[0][1], ("r", right.sheet, right.r, right.c, right.r, right.c, (False,) * 4, False))

    # ---------------------------------------------------------------------------------------------- periods in a name
    def named_months(self) -> None:
        """"Sales in March" that links February, "Net profit, second half" that adds the second and the third quarter."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or self.b_period(x) or is_check(x):
                continue
            want = W.part_named(b.name(x))
            if want is None:
                continue
            parts = [(s, y) for s, n in terms(x.tree) for y in (b.inside(n) if n[0] == "r" else [None])] if x.tree[0] != "f" else [(1, y) for n in x.tree[2] if x.tree[1] == "SUM" and n[0] == "r" for y in b.inside(n)]
            ys = [y for _, y in parts]
            if not ys or None in ys or len(ys) > 40 or any(s < 0 for s, _ in parts):
                continue
            at = [next(((t, ln, i) for t, ln, i in b.place.get(y.key, ()) if t.of == "period" and t.heads[i].period), None) for y in ys]
            if None in at or len({(id(t), ln.i) for t, ln, _ in at}) != 1:
                continue
            t, ln, _ = at[0]
            has = {i: t.heads[i].period for _, _, i in at}
            step = {p[0] for p in has.values()}
            if len(step) != 1 or step == {"Y"} or step == {"D"}:
                continue
            step = step.pop()
            of = {i: _month_of(t.heads[i].period) for i in t.order() if i in ln.cells and t.heads[i].period and t.heads[i].period[0] == step}
            years = {of[i][0] for i in has if of.get(i)}
            named = set(W.years(b.name(x)))
            if len(years) != 1 or None in of.values() or named and named != years:
                continue                                           # the year is another rule's
            size = {"M": 1, "Q": 3}.get(step)
            if size is None or len(want) < size or len(want) == 1 and size != 1:
                continue
            right = [i for i in t.order() if i in of and of[i][0] in years and set(of[i][1]) <= want]
            if not right or {m for i in right for m in of[i][1]} != want or set(right) == set(has):
                continue
            if x.link is None and len(has) != len(right) and not {m for i in has for m in of[i][1]} - want:
                continue                                           # a part of them: the range rules look at that
            cells = [ln.cells[i] for i in right]
            self.say("wrong_link", x, f"{x.f[:60]} takes {_heads(t, has)}", f"Its name says {_heads(t, right)}", f"Take {' and '.join(y.at if y.sheet == x.sheet else y.where for y in cells[:4])}", kind="label says one thing and the cell holds another",
                     level="fault", fix="=" + "+".join(address(y, x.sheet) for y in cells) if x.tree[0] in "ro" and len(cells) <= 6 else None)

    def noted_dates(self) -> None:
        """A date of 4 January beside the note "Opens 1 April 2025"."""
        b = self.b
        for x in b.cells.values():
            d = _day(x.v)
            if d is None or x.f is not None:
                continue
            note = " | ".join(t for t in (b.beside(x), b.name(x), str(getattr(b.wb[x.sheet].cell(x.r, x.c).comment, "text", "") or "")) if t)
            days = _written_dates(note)
            if len(days) != 1:
                continue
            y, m, k = days[0]
            if (y, m) == (d.year, d.month) and k in (None, d.day):
                continue
            swapped_ = d.year == y and d.day == m and k in (None, d.month)
            if not swapped_:
                continue
            fix = f"=DATE({y},{m},{k or d.month})"
            self.say("date_swapped", x, f"{d.day} {_MONTH[d.month - 1]} {d.year} is typed", f"The words beside it say {f'{k} ' if k else ''}{_MONTH[m - 1]} {y}, which is this date with its day and month the other way round",
                     f"Write {fix}", level="fault" if k else "question", fix=fix)

    # ---------------------------------------------------------------------------------------------- what a value is made of
    def undiscounted(self) -> None:
        """"Present value of terminal value" that takes the terminal value as it stands, and "Value per share" that divides the enterprise value."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told:
                continue
            n = b.name(x)
            y = b.cells.get((x.link[1], x.link[2], x.link[3])) if x.link else None
            if y is not None and y.num and y.v and W._has(n, _PRESENT) and not W._has(b.name(y), _PRESENT) and W.kind(b.name(y)) in ("tv", "fcf", "cash_flow") and y.sheet == x.sheet and self.b.kind(y) != "tv_pv":
                last = self._last_factor(x)
                fix = f"={address(y, x.sheet)}*{address(last, x.sheet)}" if last is not None else None
                self.say("not_discounted", x, f"{x.f[:60]} is {b.called(y)} as it stands", "Its name says a present value, and nothing discounts it", f"Multiply it by the discount factor of the last year{f', {last.at}' if last is not None else ''}", level="fault", fix=fix)
                continue
            if x.tree[0] == "o" and x.tree[1] == "/" and x.tree[2][0] == x.tree[3][0] == "r" and b.kind(x) in ("per_share", "share_price", "price") and W._has(n, _A_SHARE) and not W._has(n, _WHOLE):
                top, low = (b.cells.get(m[1:4]) for m in x.tree[2:4])
                if top is None or low is None or b.kind(top) != "ev" or not (b.kind(low) == "shares" or W._has(b.name(low), _SHARES_OF)):
                    continue
                equity = [z for z in b.by_sheet[top.sheet].values() for z in z.values() if z.c == top.c and z.num and b.kind(z) == "equity_value" and z.key != x.key and not b.is_ratio(z) and top.key in self._behind(z, 4)]
                if len(equity) == 1 and equity[0].v != top.v:
                    z = equity[0]
                    self.say("wrong_link", x, f"{x.f[:60]} divides {b.called(top)}", f"What belongs to the shares is {b.called(z)} in {z.at}, after the debt", f"Divide {z.at}", level="fault", kind="reference slipped one cell",
                             fix=rebuilt(x, x.tree[2], ("r", z.sheet, z.r, z.c, z.r, z.c, x.tree[2][6], False)))

    def _last_factor(self, x: Cell) -> Cell | None:
        lines = [ln for t in self.b.tables if t.of == "period" and t.sheet == x.sheet for ln in t.lines if ln.kind == "discount_factor"]
        cells = lines[0].list() if len(lines) == 1 else []
        return cells[-1] if cells and cells[-1].num else None

    def missing_parts(self) -> None:
        """Tax on EBITDA where the table has an EBIT, free cash flow without the capital expenditure that stands in the same table, payables on sales."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            of = defaultdict(list)
            for ln in t.lines:
                of[ln.kind].append(ln)
            for ln in t.lines:
                xs = [(i, ln.cells[i]) for i in t.order() if i in ln.cells and ln.cells[i].tree is not None and ln.cells[i].num and ln.cells[i].v]
                if len(xs) < 2 or ln.kind not in ("tax", "fcf") and not W._has(ln.label, _PAYABLE) or any(x.where in told for _, x in xs):
                    continue
                if ln.kind == "tax":
                    self._tax_line(of, ln, xs)
                elif ln.kind == "fcf" and not W._has(ln.label, _SO_FAR) and len(of["capex"]) == 1:
                    y = of["capex"][0]
                    gone = [(x, y.cells[i]) for i, x in xs if i in y.cells and y.cells[i].num and y.cells[i].v and y.cells[i].key not in self._behind(x, 4)]
                    if len(gone) >= max(2, len([1 for i, _ in xs if i in y.cells]) - 1) and all(self._of_cells(x) for x, _ in gone):
                        x, z = gone[0]
                        fix = f"{x.f}{'-' if z.v > 0 else '+'}{z.at}" if x.tree[0] == "o" else None
                        self.say("left_out", x, f"{x.f[:60]} doesn't take off {b.called(z)} in {z.at}, and the {len(gone) - 1} cells after it don't either", "Free cash flow is what is left after capital expenditure",
                                 f"Take {z.at} into it, or say in the name that it is before capital expenditure", level="question", fix=fix)
                elif ln.kind not in ("revenue", "cost") and W._has(ln.label, _PAYABLE) and W._has(" ".join(l2.label for l2 in t.lines), _RECEIVABLE):
                    self._payables(of, ln, xs)

    def _of_cells(self, x: Cell) -> bool:
        return all(n[0] == "r" for _, n in terms(x.tree)) and len(self.b.reads(x)) >= 2

    def _tax_line(self, of: dict, ln, xs: list) -> None:
        b = self.b
        better = [ln for k in ("ebt", "ebit") for ln in of[k]]
        if len(better) != 1 or not of["da"]:
            return
        hits = []
        for i, x in xs:
            for _, rate, base in self._shares(x):
                ys = [(s, b.cells.get(n[1:4]), n) for s, n in terms(base) if n[0] == "r" and not n[7]]
                wrong = [(y, n) for s, y, n in ys if y is not None and s > 0 and b.kind(y) == "ebitda"]
                if self._base_named(f"{b.name(x)} | {ln.section} | {b.name(rate)} | {b.name(b.source(rate))} | {b.beside(b.source(rate))} | {b.beside(x)}", {"ebitda"}, "tax") or W._has(f"{ln.label} | {b.name(rate)}", _OTHER_TAX):
                    return
                if len(wrong) == 1 and i in better[0].cells and not any(y is not None and b.kind(y) == "da" for _, y, _ in ys):
                    hits.append((x, wrong[0], better[0].cells[i]))
                    break
        if len(hits) == len(xs):
            x, (y, n), z = hits[0]
            self.say("rate_base", x, f"{x.f[:60]} taxes {b.called(y)}, and so do the {len(hits) - 1} cells after it", f"The table has {b.called(z)} in {z.at}, after depreciation, which is what tax is worked out on", f"Take {z.at}, or say why depreciation isn't deducted",
                     level="question", fix=rebuilt(x, n, (*n[:2], z.r, z.c, z.r, z.c, *n[6:])))

    def _payables(self, of: dict, ln, xs: list) -> None:
        b = self.b
        costs = [m for m in of["cost"] if W._has(m.label, _BOUGHT)]
        hits = [(x, y) for i, x in xs for y in b.reads(x)[:8] if b.kind(y) == "revenue"]
        if len(costs) != 1 or len(hits) < len(xs) or any(W._has(f"{b.name(z)} {b.beside(z)} {b.name(b.source(z))} {b.beside(b.source(z))} {ln.label}", _ON_SALES) for z in b.reads(xs[0][1])[:8] if b.kind(z) != "revenue"):
            return
        x, y = hits[0]
        self.say("rate_base", x, f"{x.f[:60]} works the payables out on {b.called(y)}", f"What is owed to suppliers follows what is bought, and {costs[0].label} stands in row {costs[0].i}", f"Work them out on {costs[0].label}, or say that the days are days of sales", level="question")

    # ---------------------------------------------------------------------------------------------- figures out of scale
    def outliers(self) -> None:
        """One figure of a list a thousand times the others, or 60 among shares of 0.4 and 0.5."""
        b = self.b
        told = {f["where"] for f in self.out}
        for sh in b.sheets:
            cols = defaultdict(list)
            for r, row in b.by_sheet[sh].items():
                for c, x in row.items():
                    if x.r == r and x.c == c and x.typed and x.v and not W.period(x.v) and r not in b.head_rows[sh] and not W.total(b.name(x)):
                        cols[c].append(x)
            for xs in cols.values():
                if any(t.of == "period" and not t.down for x in xs[:2] for t, _, _ in b.place.get(x.key, ())):
                    continue
                for run in _runs(xs):
                    self._out_of_line(run, told)

    def _out_of_line(self, run: list, told: set) -> None:
        b = self.b
        same = len({(b.unit(x)[0], b.kind(x) if b.header(*x.key) is None else b.header(*x.key).text) for x in run}) == 1
        if len(run) < 4 or not same or b.header(*run[0].key) is None:
            return
        by = sorted(run, key=lambda y: abs(y.v))
        if abs(by[-1].v) > 4 * abs(by[-2].v):                      # only the largest can stand out
            x, rest, v = by[-1], [abs(y.v) for y in by[:-1]], abs(by[-1].v)
            if x.where in told or self._noted(x):
                return
            if rest[-1] <= 1.5 and v >= 2 and v <= 100 and v > 4 * rest[-1] and any(y.v != int(y.v) for y in run if y is not x) and rest[0] / 3 <= v / 100 <= 3 * rest[-1]:
                self.say("percent", x, f"{x.v:g} is typed where the other figures of the column lie between {rest[0]:g} and {rest[-1]:g}", f"The model reads it as {x.v * 100:,.0f}%", f"Type {x.v / 100:g}",
                         level="fault" if rest[-1] <= 1 else "question", fix=float(f"{x.v / 100:.12g}"))
            elif rest[-1] <= 40 * rest[0] and v >= 250 * rest[-1] and rest[0] / 4 <= v / 1000 <= rest[-1] * 4 and rest[0] >= 1:
                self.say("scale", x, f"{x.v:,.0f} stands in a column where the other figures lie between {rest[0]:,.10g} and {rest[-1]:,.10g}", "It is a thousand times too large if it is in the unit of the others", f"Write {x.v / 1000:,.10g}, or say that it is meant",
                         level="question", fix=float(f"{x.v / 1000:.12g}"))

    def share_counts(self) -> None:
        """112,500 million shares."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.cells.values():
            if x.typed and x.v >= 30_000 and x.where not in told and (b.kind(x) == "shares" or W._has(b.name(x), _SHARES_OF)):
                name = W.norm(f"{b.name(x)} {b.row_name(*x.key)[1]}")
                if not (" m " in name or " million " in name or " millions " in name or " مليون " in name):
                    continue
                users = [y for y in b.readers(x.key)[:6] if y.num and y.tree is not None and y.tree[0] == "o" and y.tree[1] == "/"]
                self.say("scale", x, f"{x.v:,.0f} million is {x.v / 1000:,.10g} billion shares", f"{f'{b.called(users[0])} comes out at {users[0].v:,.3g}. ' if users else ''}Few companies have that many".rstrip(), f"Write {x.v / 1000:,.10g} if the count was typed in thousands", level="question", fix=float(f"{x.v / 1000:.12g}"))

    def missing_thousand(self) -> None:
        """Three costs divided by 1,000 and a fourth that isn't, added up in one total."""
        b, told = self.b, {f["where"] for f in self.out}
        groups = defaultdict(list)
        for x in b.formulas:
            if x.tree is None or not x.num or is_check(x):
                continue
            ys = list({z.key: z for y in _summed(b, x) for z in (_summed(b, y) or [y])}.values())       # a total of subtotals is a total of their lines
            ys = [y for y in ys if y.tree is not None and y.num and y.v]
            if not 3 <= len(ys) <= 30:
                continue
            by = {y.key: _by_thousand(y.tree) for y in ys}
            odd = [y for y in ys if not by[y.key] and _multiplies(y.tree)]
            if len(odd) == 1 and sum(by.values()) >= 2 and len(odd) + sum(by.values()) >= len(ys) - 1:
                y, rest = odd[0], [abs(z.v) for z in ys if by[z.key]]
                if y.where not in told and abs(y.v) > 30 * max(rest):
                    groups[y.sheet, y.c if len({z.r for z in ys}) == 1 else ("r", y.r)].append((x, y, next(z for z in ys if by[z.key])))
        for hits in groups.values():
            x, y, z = hits[0]
            more = f", and so are {len(hits) - 1} more cells of the line up to {hits[-1][1].at}" if len(hits) > 1 else ""
            self.say("scale", y, f"{y.f[:60]} is not divided by 1,000{more}", f"{x.at} adds it to {z.at}, which is {z.f[:60]}", "Divide it by 1,000 like the others", level="fault", fix=rebuilt(y, y.tree, ("o", "/", y.tree, ("n", 1000.0))))

    # ---------------------------------------------------------------------------------------------- lists of links, cases and dates
    def link_rows(self) -> None:
        """Four multiples taken from the row of medians and one from the row of averages above it."""
        b, told = self.b, {f["where"] for f in self.out}
        for sh in b.sheets:
            for down in (True, False):
                lines = defaultdict(list)
                for x in (x for row in b.by_sheet[sh].values() for x in row.values()):
                    if x.link:
                        lines[x.c if down else x.r].append(x)
                for xs in lines.values():
                    xs.sort(key=lambda x: x.r if down else x.c)
                    for run in _runs(xs, 2, down):
                        for side in (2, 3):
                            at = Counter((x.link[1], x.link[side]) for x in run)
                            (top, n), = at.most_common(1)
                            odd = [x for x in run if (x.link[1], x.link[side]) != top]
                            across = {x.link[5 - side] for x in run}
                            if len(odd) != 1 or n < 2 or len(across) != len(run) or odd[0].link[1] != top[0] or odd[0].where in told or abs(odd[0].link[side] - top[1]) > 3:
                                continue
                            x, y = odd[0], next(z for z in run if z is not odd[0])
                            a, c = (b.cells.get((k.link[1], k.link[2], k.link[3])) for k in (x, y))
                            right = b.cells.get((top[0], top[1], x.link[3]) if side == 2 else (top[0], x.link[2], top[1]))
                            if a is None or c is None or right is None or not right.num or W._has(b.name(x), _STATISTIC) or b.row_name(*a.key)[0] == b.row_name(*c.key)[0] and side == 2:
                                continue
                            told.add(x.where)
                            self.say("odd_row", x, f"{x.f[:60]} takes {b.row_name(*a.key)[0] or a.at}", f"{y.at} beside it takes {b.row_name(*c.key)[0] or c.at} ({y.f[:60]})", f"Take {right.at}{'' if n >= 3 else ', or say why it differs'}", level="fault" if n >= 3 else "question",
                                     kind="reference slipped one cell", fix=f"={address(right, x.sheet)}")

    def same_choice(self) -> None:
        """=CHOOSE(case,C4,D4,D4): two cases read one cell, and the rows beside it read three."""
        b = self.b
        picks = [x for x in b.formulas if x.tree is not None and x.tree[0] == "f" and x.tree[1] == "CHOOSE" and len(x.tree[2]) >= 3 and all(n[0] == "r" and not n[7] for n in x.tree[2][1:])]
        for x in picks:
            of = [n[1:4] for n in x.tree[2][1:]]
            if len(set(of)) == len(of):
                continue
            like = [y for y in picks if y.sheet == x.sheet and y.tree[2][0][:4] == x.tree[2][0][:4] and len(y.tree[2]) == len(x.tree[2]) and len({n[1:4] for n in y.tree[2][1:]}) == len(of)]
            if not like or x.where in {f["where"] for f in self.out if f["level"] == "fault"}:
                continue
            twice = next(k for k in of if of.count(k) > 1)
            y = like[0]
            self.out[:] = [f for f in self.out if f["where"] != x.where]
            self.say("odd_row", x, f"{x.f[:60]} takes {b.cells[twice].at if twice in b.cells else 'one cell'} for two cases", f"{y.at} is {y.f[:60]}, one cell for each case", "Give each case its own cell", level="fault", kind="reference slipped one cell", fix=copied(x, y))

    def turned_order(self) -> None:
        """=CHOOSE(case,E22,E24,E23) in a row of =CHOOSE(case,D22,D23,D24)."""
        b, told = self.b, {f["where"] for f in self.out if f["level"] == "fault"}
        rows = defaultdict(list)
        for x in b.formulas:
            if x.tree is not None and x.tree[0] == "f" and x.tree[1] == "CHOOSE" and len(x.tree[2]) >= 3 and all(n[0] == "r" and not n[7] and n[1] == x.sheet for n in x.tree[2][1:]):
                far = tuple((n[2] - x.r, n[3] - x.c) for n in x.tree[2][1:])
                rows[x.sheet, "r", x.r].append((x, far))
                rows[x.sheet, "c", x.c].append((x, far))
        for hits in rows.values():
            (top, n), = Counter(far for _, far in hits).most_common(1)
            odd = [(x, far) for x, far in hits if far != top]
            if len(odd) == 1 and n >= 2 and sorted(odd[0][1]) == sorted(top) and odd[0][0].where not in told:
                x, y = odd[0][0], next(z for z, far in hits if far == top)
                told.add(x.where)
                self.out[:] = [f for f in self.out if f["where"] != x.where]
                self.say("odd_row", x, f"{x.f[:60]} takes the cases in another order", f"{y.at} is {y.f[:60]}, like the other {n - 1}", "Use the same order in the whole line", level="fault", kind="reference slipped one cell", fix=copied(x, y, None))

    def date_steps(self) -> None:
        """Weeks that end on 16, 23 October, 10 March and 6 November."""
        b = self.b
        for sh in b.sheets:
            lines = defaultdict(list)
            for x in (x for row in b.by_sheet[sh].values() for x in row.values()):
                d = _day(x.v)
                if d is not None and x.f is None:
                    lines["r", x.r].append((x.c, x, d))
                    lines["c", x.c].append((x.r, x, d))
            for xs in lines.values():
                xs.sort(key=lambda p: p[0])
                if len(xs) < 5 or any(q[0] - p[0] != 1 for p, q in zip(xs, xs[1:])) or {x.where for _, x, _ in xs} & {f["where"] for f in self.out}:
                    continue
                gaps = [(q[2] - p[2]).days for p, q in zip(xs, xs[1:])]
                (step, n), = Counter(gaps).most_common(1)
                off = [k for k, g in enumerate(gaps) if g != step]
                if step not in (1, 7, 14) or len(off) != 2 or off[1] != off[0] + 1 or gaps[off[0]] + gaps[off[1]] != 2 * step:
                    continue
                _, x, d = xs[off[1]]
                right = xs[off[0]][2] + dt.timedelta(days=step)
                self.say("date_swapped", x, f"{d.day} {_MONTH[d.month - 1]} {d.year} stands between {_said(xs[off[0]][2])} and {_said(xs[off[1] + 1][2])}", f"Every other date of the line is {step} day{'s' if step > 1 else ''} after the one before",
                         f"Write {_said(right)}", level="fault", kind="date out of its order", fix=f"=DATE({right.year},{right.month},{right.day})")

    def turned_signs(self) -> None:
        """Payroll of 410 among eleven weeks of -410."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            for ln in t.lines:
                vs = [c for c in ln.list() if c.typed and c.v]
                if len(vs) < 5 or len(vs) < 0.8 * len([c for c in ln.list() if c.num and c.v]) or W._has(ln.label, _SWINGS) or ln.kind in ("nwc", "nwc_change", "cash_flow", "growth", "net_income"):
                    continue
                up, low = [c for c in vs if c.v > 0], [c for c in vs if c.v < 0]
                odd, rest = (up, low) if len(up) < len(low) else (low, up)
                if len(odd) != 1 or odd[0].where in told or self._noted(odd[0]):
                    continue
                x, near = odd[0], sorted(abs(c.v) for c in rest)
                if not near[0] / 1.25 <= abs(x.v) <= near[-1] * 1.25:
                    continue
                self.say("sign", x, f"{x.v:,.10g} is typed where the other {len(rest)} figures of the row are {'negative' if x.v > 0 else 'positive'}", "It is as large as they are, with the other sign", f"Write {-x.v:,.10g}, or say why it goes the other way", level="question", fix=float(-x.v))

    def favourable(self) -> None:
        """"Positive is favourable" over costs whose variance is actual less budget."""
        b = self.b
        for sh in b.sheets:
            says = next((x for row in b.by_sheet[sh].values() for x in row.values() if isinstance(x.v, str) and x.f is None and W._has(x.v, _FAVOURABLE)), None)
            if says is None:
                continue
            hits = []
            for x in (x for row in b.by_sheet[sh].values() for x in row.values()):
                n = x.tree
                if n is None or n[0] != "o" or n[1] != "-" or n[2][0] != "r" or n[3][0] != "r" or n[2][7] or n[3][7]:
                    continue
                y, z = b.cells.get(n[2][1:4]), b.cells.get(n[3][1:4])
                if y is None or z is None or not y.num or not z.num or y.r != x.r or z.r != x.r or b.header(*y.key) is None or b.header(*z.key) is None:
                    continue
                real, plan = W.actual(b.header(*y.key).text), W.budget(b.header(*z.key).text)
                if real and plan and y.v > 0 and z.v > 0:
                    hits.append((x, W.kind(b.name(x)) in ("cost", "tax", "interest", "da", "capex", "rent") or W._has(b.name(x), _SPENT)))
            wrong = [x for x, cost in hits if cost]
            if wrong and wrong[0].where not in {f["where"] for f in self.out}:
                x, n = wrong[0], wrong[0].tree
                more = f", and so do {', '.join(y.at for y in wrong[1:6])}" if len(wrong) > 1 else ""
                self.say("sign", x, f"{x.f[:60]} counts a cost above budget as positive{more}", f"{says.at} says '{says.v.strip()[:60]}'", "Take the actual off the budget in the rows of costs", level="fault", kind="wrong sign",
                         fix=rebuilt(x, n, ("o", "-", n[3], n[2])))

    def swapped_functions(self) -> None:
        """A year of shares that adds up its quarters, where the years before it average them."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            for ln in t.lines:
                steps = defaultdict(list)
                for i in t.order():
                    x = ln.cells.get(i)
                    if x is not None and x.tree is not None and t.heads[i].period and x.tree[0] == "f" and x.tree[1] in ("SUM", "AVERAGE", "MIN", "MAX", "MEDIAN") and len(x.tree[2]) == 1 and x.tree[2][0][0] == "r":
                        steps[t.heads[i].period[0]].append((i, x))
                for xs in steps.values():
                    (fn, n), = Counter(x.tree[1] for _, x in xs).most_common(1) or [("", 0)]
                    odd = [(i, x) for i, x in xs if x.tree[1] != fn]
                    if len(odd) != 1 or n < 2 or odd[0][1].where in told:
                        continue
                    (i, x), like = odd[0], [x for _, x in xs if x.tree[1] == fn]
                    size = {(y.tree[2][0][4] - y.tree[2][0][2], y.tree[2][0][5] - y.tree[2][0][3]) for y in [x, *like]}
                    if len(size) != 1 or self._noted(x) not in ("", _COLOUR):
                        continue
                    self.say("odd_one", x, f"{x.f[:60]} takes the {_DONE[x.tree[1]]} of its periods", f"{like[-1].at} is {like[-1].f[:60]}, and so are the others of the row", f"Use {fn} here too", level="fault", kind="formula unlike the rest of its row", fix=f"={fn}({x.f.partition('(')[2]}")

    def empty_statistics(self) -> None:
        """=MIN(B14:G14) over a row that holds nothing."""
        b = self.b
        for x in b.formulas:
            n = x.tree
            if n is None or n[0] != "f" or n[1] not in ("MIN", "MAX", "AVERAGE", "MEDIAN", "SUM") or len(n[2]) != 1 or n[2][0][0] != "r" or not n[2][0][7] or n[2][0][1] not in b.by_sheet:
                continue
            m = n[2][0]
            if b.inside(m) or m[4] - m[2] > 400 or x.where in {f["where"] for f in self.out} or not b.name(x):
                continue
            if any(y is not None and y.tree is not None and _far(y) == _far(x) for d in (-1, 1) for y in (b.cells.get((x.sheet, x.r, x.c + d)), b.cells.get((x.sheet, x.r + d, x.c)))):
                continue                                           # the row runs on into months that are not filled yet
            words, right = W.tokens(b.name(x)), []
            for d in (-1, 1, -2, 2, -3, 3):
                k = ("r", m[1], m[2] + d, m[3], m[4] + d, m[5], m[6], True) if m[2] == m[4] else ("r", m[1], m[2], m[3] + d, m[4], m[5] + d, m[6], True)
                ys = [y for y in b.inside(k) if y.num] if min(k[2], k[3]) > 0 else []
                if len(ys) >= 2 and words & W.tokens(b.name(ys[0])):
                    right.append(k)
            if n[1] == "SUM" and not right:
                continue
            self.say("empty_input", x, f"{x.f[:60]} reads cells that are all empty", "The answer says nothing about the model", "Point it at the row its name speaks of", level="fault", fix=rebuilt(x, m, right[0]) if right else None)

    # ---------------------------------------------------------------------------------------------- one relation, seen in other lines
    def steps_back(self) -> None:
        """Rent of 2029 taken from 2027, while the other years take the year before."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            order = t.order()
            at = {i: k for k, i in enumerate(order)}
            for ln in t.lines:
                own = {c.key: i for i, c in ln.cells.items()}
                back = {}
                for i, x in ln.cells.items():
                    if x.tree is not None and i in at:
                        far = {at[i] - at[own[n[1:4]]] for n in walk(x.tree) if n[0] == "r" and not n[7] and n[1:4] in own and own[n[1:4]] in at}
                        if far:
                            back[i] = far
                odd = [i for i, far in back.items() if far != {1}]
                if len(odd) != 1 or len(back) < 4 or back[odd[0]] != {2} or ln.cells[odd[0]].where in told:
                    continue
                x, y, far = ln.cells[odd[0]], ln.cells.get(order[at[odd[0]] - 1]), ln.cells.get(order[at[odd[0]] - 2])
                if y is None or far is None or not y.num or not y.v or t.heads[order[at[odd[0]] - 1]].period is None or t.heads[order[at[odd[0]] - 1]].period[0] != (t.heads[odd[0]].period or ("",))[0]:
                    continue
                node = next(n for n in walk(x.tree) if n[0] == "r" and n[1:4] == far.key)
                self.say("wrong_period", x, f"{x.f[:60]} builds on {b.called(far)}", f"The other {len(back) - 1} cells of the line build on the one before them, here {y.at}", f"Take {y.at}", level="fault" if y.v != far.v else "question",
                         fix=rebuilt(x, node, ("r", y.sheet, y.r, y.c, y.r, y.c, node[6], False)))

    def total_columns(self) -> None:
        """The year's average of the first three quarters, while the sums beside it take all four."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            for i in t.heads:
                spans = {}
                for ln in t.lines:
                    x = ln.cells.get(i)
                    if x is not None and x.tree is not None and x.tree[0] == "f" and x.tree[1] in ("SUM", "AVERAGE", "MIN", "MAX") and len(x.tree[2]) == 1 and x.tree[2][0][0] == "r" and x.tree[2][0][7]:
                        n = x.tree[2][0]
                        if n[1] == x.sheet and (n[3] == n[5] == x.c if t.down else n[2] == n[4] == x.r):
                            spans[x.key] = (x, n, (n[2], n[4]) if t.down else (n[3], n[5]))
                if len(spans) < 3:
                    continue
                (top, k), = Counter(s for _, _, s in spans.values()).most_common(1)
                odd = [(x, n, s) for x, n, s in spans.values() if s != top]
                if len(odd) != 1 or odd[0][0].where in told or any(x.tree[1] == odd[0][0].tree[1] for x, _, s in spans.values() if s == top):
                    continue                                       # the same function beside it: the rule for totals looks at that
                x, n, s = odd[0]
                ln = next(ln for ln in t.lines if ln.cells.get(i) is x)
                gone = [y for q in range(top[0], top[1] + 1) if not s[0] <= q <= s[1] for y in [b.cells.get((x.sheet, q, x.c) if t.down else (x.sheet, x.r, q))]]
                if s[0] < top[0] or s[1] > top[1] or not gone or any(y is None or not y.num or not y.v for y in gone) or W.opening(ln.label) or W.closing(ln.label):
                    continue
                y = next(y for y, _, s2 in spans.values() if s2 == top)
                self.say("sum_period", x, f"{x.f[:60]} leaves out {b.called(gone[0])} ({gone[0].at}, {self.show(gone[0].v, gone[0])})", f"{y.at} is {y.f[:60]}, like the other {k - 1}", "Take the same cells", level="fault",
                         fix=swapped(x, n, *((top[0], n[3], top[1], n[5]) if t.down else (n[2], top[0], n[4], top[1]))))

    def second_year_typed(self) -> None:
        """A row of two years: a formula, and beside it the same figure typed, while the other lines of that year are worked out."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            order = [i for i in t.order() if t.heads[i].period]
            if t.of != "period" or len(order) != 2:
                continue
            for ln in t.lines:
                x, y = ln.cells.get(order[1]), ln.cells.get(order[0])
                if x is None or y is None or not x.typed or not x.v or y.tree is None or not y.refs or y.v != x.v or x.where in told or self._noted(x):
                    continue
                if not b.is_read(x.key) or sum(m.cells[order[1]].tree is not None for m in t.lines if order[1] in m.cells) < 2:
                    continue
                self.say("typed", x, f"{self.show(x.v, x)} is typed, and it is what {y.at} works out for {t.heads[order[0]].text}", f"{y.at} is {y.f[:60]}, and the other lines of {t.heads[order[1]].text} are worked out", "Put the formula in, or say why the figure stays",
                         level="question", fix=copied(x, y, None))

    def said_after_tax(self) -> None:
        """"Synergies after tax" without a tax rate, between other lines "after tax" that have one."""
        b, told = self.b, {f["where"] for f in self.out}
        rows: dict = defaultdict(list)
        for x in b.formulas:
            if x.tree is not None and x.num and x.v and W._has(b.name(x), _AFTER_TAX):
                rows[x.sheet, x.r].append(x)
        def taxed(x: Cell, depth: int = 3) -> bool:
            return any(b.kind(y) in ("tax_rate", "tax") or W._has(b.name(y), _AFTER_TAX) or depth and y.tree is not None and taxed(y, depth - 1) for y in b.reads(x)[:40])
        firsts = [xs[0] for xs in rows.values()]
        yes = [x for x in firsts if taxed(x)]
        for y in b.cells.values() if len(firsts) >= 2 and not yes else ():
            if y.typed and y.v and b.kind(y) == "tax_rate" and not b.is_read(y.key) and y.where not in told and y.sheet in {x.sheet for x in firsts}:
                self.say("dead_input", y, "no formula reads this rate", f"{len(firsts)} lines are named after tax, such as {b.called(firsts[0])} ({firsts[0].where}, {firsts[0].f[:50]}), and none takes tax off", "Take the tax off in them", level="fault")
                return
        odd = [x for x in firsts if x not in yes]
        if len(odd) != 1 or len([x for x in yes if x.sheet == odd[0].sheet]) < 2 or odd[0].where in told:
            return
        x = odd[0]
        rate = next((y for z in yes if z.sheet == x.sheet for y in b.reads(z) if b.kind(y) == "tax_rate"), None)
        if rate is not None and not any(y.v == 0 for y in b.reads(x)):
            put = f"=({x.f[1:]})*(1-{_fixed(rate, x.sheet)})"
            self.say("label_says", x, f"{x.f[:60]} takes no tax off", f"{b.called(yes[0])} beside it takes off the tax rate in {rate.where}", "Take the tax off, or name the line before tax", level="question", fix=put)

    def discount_too_high(self) -> None:
        """A discount rate of 84%, where 8.4% was meant."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.cells.values():
            if x.typed and isinstance(x.v, float) and 0.5 <= x.v < 1 and b.kind(x) == "discount" and x.where not in told and not self._noted(x) and any(
                    y.tree is not None and any(n[0] == "o" and n[1] == "+" and ("n", 1.0) in n[2:4] and any(m[0] == "r" and m[1:4] == x.key for m in n[2:4]) or n[0] == "f" and n[1] in ("NPV", "XNPV") for n in walk(y.tree))
                    for y in b.readers(x.key)):
                self.say("rate_size", x, f"a discount rate of {self.show(x.v, x)}", "At that rate nearly nothing after the second year counts, and few companies are valued with more than 30%",
                         f"Say whether {self.show(x.v / 10, x)} is meant", level="question", fix=round(x.v / 10, 6))

    def said_alone(self) -> None:
        """"Acquirer alone EPS" worked out with the combined shares."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or not x.num or x.where in told or not W._has(b.name(x), _ALONE) or W._has(b.name(x), _TOGETHER):
                continue
            y = next((y for y in b.reads(x)[:10] if W._has(b.name(y), _TOGETHER)), None)
            before = b.cells.get((x.sheet, x.r, x.c - 1))
            if y is not None and not (before is not None and before.tree is not None and _far(before) == _far(x)):
                self.say("label_says", x, f"{x.f[:60]} reads {b.called(y)} ({y.where})", f"The line is called '{b.name(x)[:50]}'", "Take the figure of that company alone, or correct the name", level="question")

    def year_end(self) -> None:
        """"ARR at year end" out of November, with December beside it."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or not x.num or x.where in told or self.b_period(x) or is_check(x) or not W._has(b.name(x), _YEAR_END):
                continue
            spots = [(y, t, ln, i) for y in b.reads(x)[:6] for t, ln, i in b.place.get(y.key, ()) if t.of == "period" and t.heads[i].period]
            if len({y.key for y, *_ in spots}) != 1 or any(n[0] == "r" and n[7] for n in walk(x.tree)):
                continue
            y, t, ln, i = spots[0]
            at = _year_and_day(t.heads[i].period)
            later = [j for j in ln.cells if t.heads[j].period and t.heads[j].period[0] == t.heads[i].period[0] and (w := _year_and_day(t.heads[j].period)) and at and w[0] == at[0] and w[1] > at[1]]
            named = set(W.years(b.name(x)))
            if not at or not later or named and named != {at[0]}:
                continue
            z = ln.cells[max(later, key=lambda j: t.heads[j].period[1])]
            node = next(n for n in walk(x.tree) if n[0] == "r" and n[1:4] == y.key)
            self.say("wrong_link", x, f"it takes {b.called(y)} from {y.where}", f"The last one of that year stands in {z.where}", f"Take {address(z, x.sheet)}", level="fault",
                     fix=rebuilt(x, node, ("r", z.sheet, z.r, z.c, z.r, z.c, node[6], False)))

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

    def copies_the_line_above(self) -> None:
        """=B6 in B7, in a list where every other line has a figure of its own."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.link is None or x.where in told or not x.num:
                continue
            col = b.by_sheet[x.sheet]
            y = next(iter(b.reads(x)), None)
            if y is None or (y.sheet, y.c) != (x.sheet, x.c) or y.r != x.r - 1:
                continue
            near = [col.get(r, {}).get(x.c) for r in range(max(1, x.r - 12), x.r + 13) if r != x.r]
            near = [z for z in near if z is not None and z.num]
            if len(near) < 5 or not all(z.typed for z in near) or not y.typed or any(t.of == "period" for t, _, _ in b.place.get(x.key, ())) or b.label(x) == b.label(y) or not b.label(x) or not b.label(y):
                continue
            if len({z.v for z in near}) < min(5, 0.6 * len(near)) or not (x.r + 1 in col and (w := col[x.r + 1].get(x.c)) is not None and w.typed):
                continue
            self.say("odd_one", x, f"{x.f} copies the line above, {b.label(y)[:40]}", "Every other line of the list has a figure of its own", f"Type the figure of {b.label(x)[:40]}, or say why the two are the same", level="question")

    def turned_tests(self) -> None:
        """=IF(D5>=D6,"Yes","No") in a row of =IF(C5<=C6,"Yes","No")."""
        b, told = self.b, {f["where"] for f in self.out}
        lines = defaultdict(list)
        for x in b.formulas:
            if x.tree is not None and any(n[0] == "o" and n[1] in _TESTS for n in walk(x.tree)):
                lines[x.sheet, "r", x.r].append(x)
                lines[x.sheet, "c", x.c].append(x)
        for fs in lines.values():
            like = defaultdict(list)                               # the same test but for the way it compares
            for x in fs if len(fs) >= 3 else ():
                like[tuple(_untested(x.tree, x))].append(x)
            for xs in like.values():
                ways = {x.key: tuple(n[1].replace("=", "") for n in walk(x.tree) if n[0] == "o" and n[1] in _TESTS) for x in xs}
                (top, n), = Counter(ways.values()).most_common(1)
                odd = [x for x in xs if ways[x.key] != top]
                if len(odd) != 1 or n < 2 or odd[0].where in told:
                    continue
                x, y = odd[0], min((z for z in xs if z is not odd[0]), key=lambda z: abs(z.c - odd[0].c) + abs(z.r - odd[0].r))
                told.add(x.where)
                self.say("verdict_turned", x, f"{x.f[:60]} compares the other way round", f"{y.at} is {y.f[:60]}, like the other {n - 1}", "Use the same comparison in the whole line", level="fault", fix=copied(x, y, None))

    def same_moment(self) -> None:
        """"Exit value" from the EBITDA of 2030 and "Debt at exit" from the balance of 2029."""
        b, told = self.b, {f["where"] for f in self.out}
        by = defaultdict(list)
        for x in b.formulas:
            if x.tree is None or not W._has(b.name(x), _EXIT) or W._has(b.name(x), _BEFORE) or b.header(*x.key) is not None and b.header(*x.key).period:
                continue
            of = {}
            for n in walk(x.tree):
                y = b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
                for t, ln, i in b.place.get(y.key, ()) if y is not None and y.sheet != x.sheet else ():
                    if t.of == "period" and t.heads[i].period and t.heads[i].period[0] == "Y":
                        of[y.key] = (t, ln, i, n)
            if len(of) == 1:
                (key, (t, ln, i, n)), = of.items()
                by[x.sheet, x.c, t.sheet].append((x, b.cells[key], t, ln, i, n))
        for hits in by.values():
            when = Counter(t.heads[i].period for _, _, t, _, i, _ in hits)
            if len(when) != 2:
                continue
            late, early = max(when), min(when)
            odd = [h for h in hits if h[2].heads[h[4]].period == early]
            x, y, t, ln, i, node = odd[0]
            right = next((ln.cells[j] for j in ln.cells if t.heads[j].period == late), None)
            last = t.order()[-1]
            if when[early] != 1 or late[1] - early[1] != 1 or right is None or not right.num or t.heads[last].period != late or x.where in told or W._has(b.name(x), _OPENS):
                continue
            z = next(h for h in hits if h[2].heads[h[4]].period == late)
            self.say("wrong_period", x, f"{x.f[:60]} takes {b.called(y)}", f"{b.name(z[0])[:40]} in {z[0].at} takes {late[1]}", f"Take {right.where}", level="fault", kind="wrong period",
                     fix=rebuilt(x, node, ("r", right.sheet, right.r, right.c, right.r, right.c, node[6], False)))

    def two_ways_of_costs(self) -> None:
        """=B3-B6+B11 with two lines of costs that are both negative: one lowers the result and the other raises it."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            for ln in t.lines:
                xs = [x for x in ln.list() if x.tree is not None and x.num and not b.is_ratio(x)]
                if len(xs) < 2 or any(x.where in told for x in xs):
                    continue
                hits = [h for x in xs for h in [self._cost_turned(x)] if h]
                if len(hits) < len(xs) - 1 or len(hits) < 2 or W._has(ln.label, _DIFFERENCE):
                    continue
                x, y, z, n = hits[0]
                sure = b.kind(y) == "cost" or W._has(b.name(y), _COSTS)
                self.say("sign", x, f"{x.f[:60]} takes off {b.called(y)} ({y.at}, {self.show(y.v, y)}), which is negative, so it raises {ln.label[:40]}", f"{b.called(z)} in {z.at} is negative too and is added", f"Add {y.at} too",
                         level="fault" if sure else "question", fix=_turned(x, n))
        self._links_turned(told)

    def _cost_turned(self, x: Cell) -> tuple | None:
        b = self.b
        ts = [(s, b.cells.get(n[1:4]), n) for s, n in terms(x.tree) if n[0] == "r" and not n[7]]
        if len(ts) != len(terms(x.tree)) or len(ts) < 3 or any(y is None or not y.num for _, y, _ in ts):
            return None
        costs = [(s, y, n) for s, y, n in ts if y.v < 0 and (b.kind(y) in ("cost", "rent", "tax", "interest", "capex", "da") or W._has(b.name(y), _COSTS))]
        off, on = [(s, y, n) for s, y, n in ts if s < 0 and y.v < 0 and (not b.kind(y) or any(y is c[1] for c in costs))], [c for c in costs if c[0] > 0]
        up = [y for s, y, _ in ts if s > 0 and y.v > 0]
        return (x, off[0][1], on[0][1], off[0][2]) if len(off) == 1 and on and up else None

    def _links_turned(self, told: set) -> None:
        """Four lines of a summary that are added up: three are links, and the fourth is a link with its sign turned, to a cost that is negative already."""
        b, seen = self.b, set()
        for x in b.formulas:
            ys = _summed(b, x) if x.tree is not None else []
            if not 3 <= len(ys) <= 30 or len({y.c for y in ys}) != 1:
                continue
            links = [y for y in ys if y.link and y.num and y.v]
            turned = [(y, b.cells.get(y.tree[2][1:4])) for y in ys if y.tree is not None and y.tree[0] == "u" and y.tree[1] == "-" and y.tree[2][0] == "r" and not y.tree[2][7]]
            turned = [(y, z) for y, z in turned if z is not None and z.num and z.v < 0 and z.sheet != y.sheet]
            if len(turned) != 1 or (turned[0][0].sheet, turned[0][0].r) in seen:
                continue
            (y, z), = turned
            like = [q for q in links if q.v < 0 and q.link[1] == z.sheet]
            if not like or len(like) + sum(q.v > 0 for q in links) != len(ys) - 1 or not any(q.v > 0 for q in links) or y.where in told or W.norm(b.name(y)) == W.norm(b.name(like[0])):
                continue
            seen.add((y.sheet, y.r))
            sure = b.kind(z) in ("cost", "rent", "tax", "interest", "capex", "da") or W._has(b.name(z), _COSTS)
            self.say("sign", y, f"{y.f[:60]} turns {b.called(z)}, {self.show(z.v, z)}, into an income", f"{like[0].at} takes {b.called(b.cells[like[0].link[1:4]] if like[0].link[1:4] in b.cells else like[0])} with the sign it has, and {x.at} adds both",
                     f"Take it as it stands: ={address(z, y.sheet)}", level="fault" if sure else "question", fix=f"={address(z, y.sheet)}")

    def last_twelve(self) -> None:
        """Full year plus the new half year plus the old one: the old one has to come off."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            for ln in t.lines:
                for i, x in ln.cells.items():
                    if x.tree is None or x.where in told or not W._has(t.heads[i].text, _LAST_TWELVE) and not W._has(ln.label, _LAST_TWELVE):
                        continue
                    ts = [(s, n, next((h for y in [b.cells.get(n[1:4])] if y is not None for u, _, j in b.place.get(y.key, ()) if u.of == "period" for h in [u.heads[j]] if h.period), None)) for s, n in terms(x.tree) if n[0] == "r" and not n[7]]
                    if len(ts) != 3 or len(terms(x.tree)) != 3 or any(h is None for _, _, h in ts) or any(s < 0 for s, _, _ in ts):
                        continue
                    part = sorted(((h.period, n) for _, n, h in ts if h.period[0] != "Y"), key=lambda p: p[0])
                    if len(part) != 2 or part[0][0][0] != part[1][0][0] or part[1][0][1] - part[0][0][1] != {"M": 12, "Q": 4}.get(part[0][0][0]):
                        continue
                    y = b.cells[part[0][1][1:4]]
                    self.say("sign", x, f"{x.f[:60]} adds {b.called(y)} in {y.at}", "The full year holds that part already, and twelve months are the full year plus the new part less the old one", f"Take {y.at} off", level="fault", fix=_turned(x, part[0][1]))

    def one_row_named(self) -> None:
        """"Income over the life" that adds up the row of income and the row of costs below it."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.tree[0] != "f" or x.tree[1] not in ("SUM", "AVERAGE", "MAX", "MIN") or len(x.tree[2]) != 1 or x.tree[2][0][0] != "r" or not x.tree[2][0][7] or x.where in told:
                continue
            n = x.tree[2][0]
            if not 1 <= n[4] - n[2] <= 5 or n[5] - n[3] < 2 or n[1] == x.sheet and n[3] <= x.c <= n[5]:
                continue
            rows = {}
            for t, ln, _ in (p for y in b.inside(n)[:200] for p in b.place.get(y.key, ())):
                if t.of == "period" and not t.down:
                    rows[ln.i] = ln
            name = W.tokens(b.name(x))
            said = [ln for ln in rows.values() if W.tokens(ln.label) and W.tokens(ln.label) <= name]
            if len(rows) != n[4] - n[2] + 1 or len(said) != 1 or any(W.tokens(ln.label) & name for ln in rows.values() if ln is not said[0]) or any(ln.section and W.tokens(ln.section) & name for ln in rows.values()):
                continue
            ln = said[0]
            other = next(m for m in rows.values() if m is not ln)
            self.say("sum_row", x, f"{x.f[:60]} takes in {other.label!r} in row {other.i} too", f"Its name says {ln.label!r}, which is row {ln.i}", f"Take row {ln.i} alone", level="fault", fix=swapped(x, n, ln.i, n[3], ln.i, n[5]))

    def balance_averaged(self) -> None:
        """"Cash still held" as the average of the last two closing balances."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.tree[:2] != ("f", "AVERAGE") or len(x.tree[2]) != 1 or x.tree[2][0][0] != "r" or not x.tree[2][0][7] or x.where in told or any(x.key in {c.key for c in ln.cells.values()} for t, ln, _ in b.place.get(x.key, ()) if t.of == "period"):
                continue
            ys = [y for y in b.inside(x.tree[2][0]) if y.num]
            at = [(t, ln, i) for y in ys[-1:] for t, ln, i in b.place.get(y.key, ()) if t.of == "period" and W.closing(ln.label)]
            title = " | ".join(str(y.v) for row in list(b.by_sheet[x.sheet].values())[:3] for y in row.values() if isinstance(y.v, str) and y.r < x.r)
            head = b.header(*x.key)
            if len(ys) < 2 or not at or W._has(f"{b.name(x)} | {b.beside(x)} | {title} | {head.text if head else ''}", _MEAN) or not W._has(f"{b.name(x)} | {title}", _HELD):
                continue
            y = ys[-1]
            self.say("average_basis", x, f"{x.f[:60]} averages {len(ys)} closing balances", "Its name speaks of what is there at one date", f"Take the last one, {y.where}", level="fault", fix=f"={address(y, x.sheet)}")


# ------------------------------------------------------------------------------------------------ words and small parts
_PERCENT_OF = re.compile(r"(?:%|percent|per cent) (?:of|on|du|de|des|de la|من) (?:the |la |le |les |l )?([^|(),;:]+?)(?= \||$| \(|,|;)")
_PRESENT = W._phrases("present value|discounted|pv of|pv|valeur actuelle|valeur actualisee|actualise|actualisee|القيمه الحاليه|القيمة الحالية|مخصوم|مخصومة")
_A_SHARE = W._phrases("per share|a share|par action|للسهم")
_TESTS = ("<", ">", "<=", ">=")
_EXIT = W._phrases("exit|at exit|on exit|sale|disposal|sortie|a la sortie|cession|التخارج|عند التخارج|البيع")
_BEFORE = W._phrases("before exit|before the exit|year before|avant|قبل")
_OPENS = W._phrases("entry|opening|at the start|entree|ouverture|بداية")
_DIFFERENCE = W._phrases("difference|variance|gap|change|ecart|variation|الفرق|التغير")
_COSTS = W._phrases("cost|costs|expense|expenses|wages|staff|rent|power|energy|materials|fees|cout|couts|charges|frais|salaires|loyer|تكلفة|تكاليف|مصاريف|اجور|رواتب|ايجار")
_LAST_TWELVE = W._phrases("ltm|ttm|last twelve months|trailing twelve months|last 12 months|trailing 12 months|douze derniers mois|12 derniers mois|اخر 12 شهرا|اخر اثني عشر شهرا")
_MEAN = W._phrases("average|avg|mean|moyenne|moyen|moy|متوسط|المتوسط")
_HELD = W._phrases("held|still held|in hand|on hand|position|left|at the end|at year end|closing|balance sheet|detenue|detenu|solde|en caisse|رصيد|المتبقي|في نهاية")
_SHARES_OF = W._phrases("shares|shares outstanding|share count|number of shares|diluted shares|nombre d'actions|actions|عدد الاسهم|الاسهم")
_WHOLE = W._phrases("ev|enterprise|firm value|entreprise|المنشاة")
_SO_FAR = W._phrases("before|pre|excluding|excl|avant|hors|قبل")
_PAYABLE = W._phrases("payables|trade payables|accounts payable|creditors|fournisseurs|dettes fournisseurs|الموردين|الدائنون|ذمم دائنة")
_RECEIVABLE = W._phrases("receivables|trade receivables|accounts receivable|debtors|creances|clients|المدينون|العملاء|ذمم مدينة")
_BOUGHT = W._phrases("cost of sales|cost of goods|cogs|cost of revenue|purchases|materials|cout des ventes|achats|تكلفة المبيعات|تكلفة البضاعة|المشتريات")
_ON_SALES = W._phrases("of sales|of revenue|on sales|on revenue|du ca|du chiffre d'affaires|من المبيعات|من الايرادات")
_SPENT = W._phrases("cost|costs|expense|expenses|spend|payroll|salaries|staff|marketing|hosting|rent|charges|depenses|frais|salaires|تكلفة|تكاليف|مصروفات|رواتب")
_SWINGS = W._phrases("net|change|movement|variation|difference|variance|adjustment|gain|loss|profit|result|fx|تغير|صافي|فرق|resultat|ecart")
_FAVOURABLE = W._phrases("positive is favourable|positive is favorable|positive favourable|positive favorable|positive means favourable|positive means favorable|positive good|positive is good|favourable is positive|favorable is positive|"
                         "positif favorable|positif est favorable|الموجب ايجابي|الموجب في صالح")
_DONE = {"SUM": "sum", "AVERAGE": "average", "MIN": "lowest", "MAX": "highest", "MEDIAN": "median"}
_MONTH = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_WORDY = re.compile(r"\b(?:(\d{1,2})(?:st|nd|rd|th|er)? )?([a-z\u0621-\u064a]{3,10}) (20\d\d)\b")
_ISO = re.compile(r"\b(20\d\d) (\d{1,2}) (\d{1,2})\b|\b(20\d\d)-(\d{1,2})-(\d{1,2})\b")


def _plain(text: str) -> frozenset:
    """The words of a label, without what says its unit."""
    return frozenset(W.norm(re.sub(r"\(.*?\)|,.*", " ", text or "")).split()) - {"the", "total", "of", "le", "la", "les", "du", "de", "اجمالي"}


def _said(d) -> str:
    return f"{d.day} {_MONTH[d.month - 1]} {d.year}"


def _written_dates(text: str) -> list:
    """[(year, month, day or None)] of the dates in a text, written with the name of the month or as 2025-04-01."""
    n = W.norm(text)
    out = [(int(m[3]), W._MONTHS[m[2]], int(m[1]) if m[1] else None) for m in _WORDY.finditer(n) if m[2] in W._MONTHS]
    out += [tuple(int(g) for g in m.groups() if g) for m in _ISO.finditer(text)]
    return sorted({d for d in out if 1 <= d[1] <= 12 and (d[2] is None or 1 <= d[2] <= 31)}, key=str)


def _month_of(p: tuple) -> tuple | None:
    """(year, its months) of a month or a quarter; None without a year."""
    k, n = p
    if k == "M":
        y, m = (n - 1) // 12, (n - 1) % 12 + 1
        return y, (m,)
    if k == "Q":
        y, q = (n - 1) // 4, (n - 1) % 4
        return y, (3 * q + 1, 3 * q + 2, 3 * q + 3)
    return None


def _heads(t, which) -> str:
    return " and ".join(t.heads[i].text for i in sorted(which))[:80]


def _runs(xs: list, least: int = 4, down: bool = True) -> list:
    out: list = []
    for x in sorted(xs, key=lambda x: x.r if down else x.c):
        if not out or (x.r - out[-1][-1].r if down else x.c - out[-1][-1].c) != 1:
            out.append([])
        out[-1].append(x)
    return [run for run in out if len(run) >= max(least, 3)]


def _fixed(y: Cell, sheet: str) -> str:
    """$C$11, or Inputs!$C$11 on another sheet."""
    return re.sub(r"([A-Z]+)(\d+)$", r"$\1$\2", address(y, sheet))


_AFTER_TAX = W._phrases("after tax|net of tax|post tax|apres impot|apres impots|net d impot|بعد الضريبة|بعد الضرائب")
_YEAR_END = W._phrases("at year end|at the year end|at the end of the year|year end|end of year|fin d annee|en fin d annee|a la cloture|نهاية السنة|نهاية العام|اخر السنة")
_ALONE = W._phrases("alone|standalone|stand alone|seul|seule|منفرد|منفردة|على حدة")
_TOGETHER = W._phrases("combined|pro forma|proforma|merged|enlarged|combine|combinee|مجمع|مجمعة|موحد")


def _shape_of(x: Cell) -> tuple:
    """The functions, operations and numbers of a formula, without its references and its signs."""
    return tuple(n[:2] for n in walk(x.tree) if n[0] not in "ru")


def _year_and_day(p: tuple) -> tuple | None:
    if p[0] == "D":
        d = dt.date.fromordinal(p[1])
        return d.year, d.timetuple().tm_yday
    got = _month_of(p)
    return (got[0], got[1][-1]) if got else None


def _untested(tree, x: Cell) -> list:
    """The parts of a formula with each reference by its distance, and "<" and ">" as one."""
    return ["?" if n[0] == "o" and n[1] in _TESTS else n[:2] if n[0] in "ofu" else (n[1], *(v if fixed else v - o for v, o, fixed in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6]))) if n[0] == "r" else n for n in walk(tree)]


def _turned(x: Cell, node: tuple) -> str | None:
    """The formula with the sign of one of its terms the other way round; None when the sign stands somewhere else than right before it."""
    for n in walk(x.tree):
        if n[0] == "o" and n[1] in "+-" and n[3] is node:
            return rebuilt(x, n, ("o", "+" if n[1] == "-" else "-", n[2], node))
    return None


def _summed(b, x: Cell) -> list:
    """The cells that a formula only adds up."""
    if x.tree is None:
        return []
    ts = [n for _, n in terms(x.tree)] if x.tree[0] == "o" and x.tree[1] in "+-" else x.tree[2] if x.tree[0] == "f" and x.tree[1] == "SUM" else []
    return [y for n in ts for y in b.inside(n)[:30]] if ts and all(n[0] == "r" for n in ts) else []


def _by_thousand(tree) -> bool:
    return any(n[0] == "o" and (n[1] == "/" and n[3] in (("n", 1000.0), ("n", 1000)) or n[1] == "*" and ("n", 0.001) in n[2:4]) for n in walk(tree))


def _multiplies(tree) -> bool:
    return any(n[0] == "o" and n[1] == "*" for n in walk(tree))
