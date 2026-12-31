"""What an audit finds only when it knows what a row means (logic.py runs these): a rate on another base than the file names, interest on the average
balance where the file says the opening one, a date with day and month swapped, a result whose name says "minimum" over a formula that takes the average.

A label is a weak witness. A finding is a fault only when a second fact of the file says the same, such as its own words on the base; else it is
a question. A name that explains itself ("Minimum tax on revenue") raises nothing."""
from __future__ import annotations

import datetime as dt
import re
from collections import defaultdict
from functools import lru_cache

from engines.sheets import words as W
from engines.sheets.graph import Cell, Line, Table, is_check, terms, walk
from engines.sheets.logic_parts import address, rebuilt


class Meaning:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    # ---------------------------------------------------------------------------------------------- a rate and its base
    def bases(self) -> None:
        """A rate times another line than the one it is a share of, in the whole row."""
        b = self.b
        told = {f["where"] for f in self.out}
        for t in b.tables:
            for ln in t.lines:
                xs = [ln.cells[i] for i in t.order() if i in ln.cells and ln.cells[i].tree is not None and not is_check(ln.cells[i])]
                hits = [(x, h) for x in xs for h in [self._wrong_base(t, ln, x)] if h]
                if not hits or len(hits) < len(xs) - 1 or any(x.where in told for x in xs):
                    continue                                       # one period unlike the others is a slip in the row, and another rule's
                x, h = hits[0]
                more = f", and so do {len(hits) - 1} more cells of the line up to {hits[-1][0].at}" if len(hits) > 1 else ""
                self.say("rate_base", x, h["said"] + more, h["why"], h["should"], level=h["level"], fix=h["fix"] if len(hits) == 1 else None)

    def _shares(self, x: Cell) -> list:
        """[(the product, the rate, the side it is multiplied with)] of a formula."""
        b, out = self.b, []
        for n in walk(x.tree):
            if n[0] != "o" or n[1] != "*":
                continue
            for rate, base in ((n[2], n[3]), (n[3], n[2])):
                while base[0] == "u" and base[1] == "-":
                    base = base[2]
                while rate[0] == "u" and rate[1] == "-":
                    rate = rate[2]
                y = b.cells.get(rate[1:4]) if rate[0] == "r" and not rate[7] else None
                if y is not None and y.num and abs(y.v) <= 100 and b.kind(y) not in _NO_SHARE and (b.is_ratio(y) or 0 < abs(y.v) < 1):
                    out.append((n, y, base))
        return out

    def _wrong_base(self, t: Table, ln: Line, x: Cell) -> dict | None:
        b = self.b
        for _, rate, base in self._shares(x) if not b.is_ratio(x) else ():
            cells = [y for n in walk(base) if n[0] == "r" for y in b.inside(n)[:12] if y.num and not b.is_ratio(y)]
            kinds = {k for y in cells for k in (_family(b.kind(y)), _family(b.kind(b.source(y)))) if k}
            if not cells or not kinds or any(not b.kind(y) and not b.kind(b.source(y)) for y in cells):
                continue                                           # a base with a name of its own: "Taxable profit"
            src = b.source(rate)
            name = f"{b.name(x)} | {ln.section}"
            said = next(((k, words) for text in (b.name(rate), b.name(src), b.row_name(*src.key)[1], b.row_name(*rate.key)[1], b.beside(src), b.name(x)) for k, words in [_share_of(text)] if k), None)
            if said:
                if said[0] not in kinds and not self._from(cells, said[0]):
                    return self._other_base(t, ln, x, base, cells, said[0], f"{src.where} says '{said[1]}'" if W.norm(said[1]) not in W.norm(b.name(x)) else f"Its name says '{said[1]}'", "fault")
                continue
            if self._base_named(f"{name} | {b.name(rate)} | {b.name(src)} | {b.beside(src)} | {b.beside(x)}", kinds, ln.kind):
                continue
            hit = self._tax_base(t, ln, x, rate, base, cells, kinds) if ln.kind == "tax" else self._plain_base(ln, x, rate, src, base, cells, kinds)
            if hit:
                return hit
        return None

    def _from(self, cells: list, kind: str) -> bool:
        """The base is that line itself added up or with something taken off it: net sales out of sales less returns, or a year out of its quarters.
        A cost that is a share of sales is not sales."""
        for y in cells:
            if y.tree is None or any(n[0] == "o" and n[1] not in "+-" or n[0] == "f" and n[1] not in ("SUM", "ROUND", "IFERROR") for n in walk(y.tree)):
                return False
            if not any(_family(self.b.kind(z)) == kind for z in self.b.reads(y)[:20]):
                return False
        return bool(cells)

    def _base_named(self, text: str, kinds: set, own: str) -> bool:
        """The words beside a figure name the base it is worked out on: "Tax (on EBITDA, as agreed)", "Minimum tax on revenue"."""
        at = text, frozenset(kinds), own
        if not hasattr(self, "_named_bases"):
            self._named_bases: dict = {}                           # the cells of a row ask the same
        if at not in self._named_bases:
            self._named_bases[at] = self._base_said(*at)
        return self._named_bases[at]

    def _base_said(self, text: str, kinds: frozenset, own: str) -> bool:
        n, words = W.norm(text), _words_for(kinds, own)
        if any(p in n for p in words):
            return True
        if not hasattr(self, "_remarks"):                          # sentences of the file, wherever they stand
            self._remarks = [W.norm(y.v) for y in self.b.cells.values() if isinstance(y.v, str) and y.f is None and len(y.v.split()) >= 5]
        mine = [p for k, ps in W._KINDS if k == own for p in ps]
        based = [f"{on}{p}" for p in words for on in _ON]
        return any(any(p in r for p in mine) and any(p in r for p in based) for r in self._remarks)

    def _tax_base(self, t: Table, ln: Line, x: Cell, rate: Cell, base, cells: list, kinds: set) -> dict | None:
        """Tax on EBITDA, sales or the gross margin, while interest or depreciation stands between it and the profit before tax."""
        b = self.b
        text = f"{b.name(x)} | {ln.section} | {b.name(rate)} | {b.name(b.source(rate))}"
        if W._has(text, _OTHER_TAX) or not kinds <= {"ebitda", "revenue", "gross_profit", "cost", "ebit", "cash_flow"}:
            return None
        i = next((i for i, y in ln.cells.items() if y is x), None)
        behind = {y.key for y in cells} | {k for y in cells for k in self._behind(y, 6)}
        lines = [(m, m.cells[i]) for m in t.lines if i in m.cells and m is not ln and m.cells[i].v and not b.is_ratio(m.cells[i])]
        profit = next(((m, y) for m, y in lines if m.kind == "ebt" and y.key not in behind and x.key not in self._behind(y, 6)), None)
        if profit is not None and any(abs(profit[1].v - y.v) <= 1e-9 * abs(y.v) for y in cells):
            return None
        left = [(m, y) for m, y in lines if m.kind in ("interest", "da") and y.key not in behind and x.key not in self._behind(y, 6)]
        after = self._down(x, 2)                                   # what reads the tax also reads what the tax leaves out
        left = [(m, y) for m, y in left if any(y.key in self._behind(z, 3) for z in after)]
        if kinds == {"ebit"} and (profit is None or W._has(text + b.name(cells[0]), _UNLEVERED)):
            return None                                            # tax on EBIT is what a valuation before financing takes
        if profit is None and not left:
            return None
        if profit is not None:
            return self._other_base(t, ln, x, base, cells, "ebt", f"{b.called(profit[1])} stands in {profit[1].at} ({self.show(profit[1].v, profit[1])})", "question", profit[1])
        m, y = left[0]
        return {"said": f"{x.f[:60]} takes the tax off {b.called(cells[0])} ({cells[0].at}, {self.show(cells[0].v, cells[0])})", "why": f"{b.called(y)} of {self.show(y.v, y)} in {y.at} is not in that base, and tax is charged on the profit after it",
                "should": f"Take {y.at} into the base, or say why it stays out", "level": "question", "fix": self._with(x, base, y) if len(cells) == 1 and base[0] == "r" else None}

    def _with(self, x: Cell, base, y: Cell) -> str | None:
        return rebuilt(x, base, ("o", "+", base, ("r", y.sheet, y.r, y.c, y.r, y.c, (False,) * 4, False))) if y.v < 0 else None

    def _plain_base(self, ln: Line, x: Cell, rate: Cell, src: Cell, base, cells: list, kinds: set) -> dict | None:
        """A margin times a cost, an interest rate times sales."""
        b = self.b
        k = b.kind(src) or b.kind(rate)
        if k == "margin" and W._has(b.name(src), _OF_SALES) and kinds <= {"cost", "ebitda", "ebit", "ebt", "net_income", "interest", "tax", "da", "capex", "debt"}:
            why, should = "A margin is a share of revenue", "Take the revenue of the same period"
        elif k in ("rate", "base_rate") and ln.kind in ("interest", "interest_income") and kinds <= {"revenue", "ebitda", "gross_profit", "ebit", "ebt", "net_income", "cost", "capex", "da", "tax", "repayment"}:
            why, should = "Interest is charged on what is owed", "Take the balance of the loan"
        else:
            return None
        return {"said": f"{x.f[:60]} multiplies {b.called(src)} ({src.where}) with {b.called(cells[0])} ({cells[0].at})", "why": why, "should": should, "level": "question", "fix": None}

    def _other_base(self, t: Table, ln: Line, x: Cell, base, cells: list, kind: str, why: str, level: str, right: Cell | None = None) -> dict | None:
        """The finding, with the line that belongs there when the table holds one of that kind and no other."""
        b = self.b
        i = next((i for i, y in ln.cells.items() if y is x), None)
        of = [m for m in t.lines if m is not ln and i in m.cells and _family(m.kind) == kind and m.cells[i].num and not b.is_ratio(m.cells[i])]
        whole = [m for m in of if W.total(m.label)]
        of = whole if len(whole) == 1 else of
        if right is None:
            right = of[0].cells[i] if len(of) == 1 else None
        if right is None and level == "fault":
            level = "question"                                     # nothing in the table shows what the name asks for
        if right is not None and x.key in self._behind(right, 6):
            return None
        fix = None
        if right is not None and base[0] == "r" and not base[7]:
            node = ("r", right.sheet, right.r, right.c, right.r, right.c, base[6] if right.sheet == base[1] else (False,) * 4, False)
            fix = rebuilt(x, base, node if right.v * cells[0].v >= 0 else ("u", "-", node))
        return {"said": f"{x.f[:60]} is worked out on {b.called(cells[0])} ({cells[0].at}, {self.show(cells[0].v, cells[0])})", "why": why, "level": level, "fix": fix,
                "should": (f"Work it out on {right.at}" if right is not None else "Work it out on the base that the name gives") + (f": {fix}" if fix else "")}

    # ---------------------------------------------------------------------------------------------- the balance that interest is charged on
    def balance_basis(self) -> None:
        """Interest on the average balance while the file says opening, or while the other loans of the file are charged on another one."""
        b, found = self.b, []
        for t in self._tables("period"):
            for ln in t.lines:
                if ln.kind not in ("interest", "interest_income") or b.is_ratio(ln.list()[0]):
                    continue
                at = [(i, ln.cells[i]) for i in t.order() if i in ln.cells and t.heads[i].period and ln.cells[i].tree is not None and ln.cells[i].link is None]
                how = [w for i, x in at for w in [self._basis(t, x)] if w]
                if len(how) >= 2 and len(set(how[1:])) == 1:       # the first period can start in its own way
                    found.append((t, ln, at[-len(how)][1] if len(how) < len(at) else at[0][1], how[-1], len(how)))
        if not found:
            return
        named = [W.tokens(f"{ln.label} {ln.section}") for _, ln, *_ in found]
        shared = frozenset.intersection(*named)
        notes = [(y, basis) for y in b.cells.values() if isinstance(y.v, str) and y.f is None for basis in [_basis_said(y.v)] if basis]
        rows = {(ln.cells[i].sheet, ln.cells[i].r if not t.down else -1) for t, ln, *_ in found for i in ln.cells}
        told = set()
        for (t, ln, x, how, n), mine in zip(found, named):
            own = _basis_said(ln.label, True)
            say, where, level = own, "Its name says", "fault"
            if not own:
                about = [(y, basis) for y, basis in notes if (y.sheet, y.r) not in rows and (W.kind(y.v) == "interest_income") == (ln.kind == "interest_income")]
                other = frozenset().union(*named) - shared
                about = [(y, basis) for y, basis in about if not W.tokens(y.v) & other or W.tokens(y.v) & (mine - shared)]
                if len({basis for _, basis in about}) == 1:
                    say, where, level = about[0][1], f"{about[0][0].where} says '{' '.join(about[0][0].v.split())[:80]}':", "fault" if len(found) == 1 else "question"
            if say:
                told.add(id(ln))
                if say != how:
                    self._basis_hit(x, n, how, f"{where} {_BASES[say]}", say, level)
        if len(found) - len(told) < 1 or len(found) < 2:
            return
        alike = [(ln, x, how, n) for _, ln, x, how, n in found if ln.kind == "interest" and not W._has(f"{ln.label} {ln.section} {x.sheet}", _DRAWN_DAILY)]
        ways = defaultdict(list)
        for ln, x, how, n in alike:
            ways[how].append((ln, x, n))
        if len(ways) != 2:
            return
        few, many = sorted(ways, key=lambda w: (len(ways[w]), w != "average"))
        if len(ways[few]) == len(ways[many]) and "average" not in ways or len(ways[few]) > 1 and len(ways[few]) == len(ways[many]):
            return
        for ln, x, n in ways[few]:
            if id(ln) not in told:
                like = ways[many][0]
                self._basis_hit(x, n, few, f"{b.called(like[1])} ({like[1].where}) is charged on {_BASES[many]}" + (f", like {len(ways[many]) - 1} more" if len(ways[many]) > 1 else ""), many, "question")

    def _basis_hit(self, x: Cell, n: int, how: str, why: str, want: str, level: str) -> None:
        more = f", in all {n} periods" if n > 1 else ""
        self.say("average_basis", x, f"{x.f[:60]} charges interest on {_BASES[how]}{more}", why, f"Charge it on {_BASES[want]}, or correct the words", level=level)

    def _basis(self, t: Table, x: Cell) -> str:
        """"average", "opening" or "closing": the balance that a formula charges its rate on; "" when that can't be told."""
        b, own = self.b, self.b_period(x)
        ys = [y for y in dict.fromkeys(b.reads(x)) if y.num and not b.is_ratio(y) and b.kind(y) not in ("days", "rate", "fx", "time")]
        if not own or not ys or len(ys) > 3:
            return ""
        at = set()
        for y in ys:
            p = self.b_period(y)
            name = b.name(y)
            side = "opening" if W.opening(name) else "closing" if W.closing(name) else self._side(y) if b.kind(y) in _OWED or W._has(name, _BALANCE) else ""
            if W._has(name, _MEAN):
                at.add("average")
            elif not p or p[0] != own[0]:
                return ""
            elif side == "opening" and p == own or side == "closing" and p[1] == own[1] - 1:
                at.add("opening")
            elif side == "closing" and p == own:
                at.add("closing")
            else:
                return ""
        halves = any(n[0] == "f" and n[1] == "AVERAGE" or n[0] == "n" and n[1] in (2.0, 0.5) for n in walk(x.tree))
        if at == {"opening", "closing"}:
            return "average" if halves else ""
        return next(iter(at)) if len(at) == 1 and len(ys) == 1 else ""

    def _side(self, y: Cell) -> str:
        """"opening" or "closing" for a balance whose name doesn't say it: it opens when it takes over what stood there a period before, and closes when
        it is that and what moved in the period. "" for a balance that is typed or worked out in another way."""
        b, own = self.b, self.b_period(y)
        spot = next(((t, ln, i) for t, ln, i in b.place.get(y.key, ()) if t.of == "period"), None)
        if spot is None or not own:
            return ""
        t, ln, i = spot
        order = [j for j in t.order() if j in ln.cells and t.heads[j].period]
        if y.tree is None and len(order) > 1 and i == order[0]:    # the first one is typed: the next says what the line is
            y, own = ln.cells[order[1]], t.heads[order[1]].period
        if y.tree is None:
            return ""
        def before(z):
            p = self.b_period(z)
            return p is not None and p[0] == own[0] and p[1] == own[1] - 1
        parts = [z for _, n in terms(y.tree) if n[0] == "r" for z in b.inside(n)[:12] if z.num]
        if len(parts) == 1 and before(parts[0]):
            return "opening"
        if len(parts) >= 2 and any(before(z) or z.link is not None and z.link[1:4] in b.cells and before(b.cells[z.link[1:4]]) for z in parts):
            return "closing"
        return ""

    # ---------------------------------------------------------------------------------------------- dates
    def dates(self) -> None:
        """5 January, 5 February, 3 May, 5 April: a date read with its day and month the wrong way round."""
        for sh in self.b.sheets:
            lines: dict = defaultdict(list)
            for r, row in self.b.by_sheet[sh].items():
                for c, x in row.items():
                    d = _day(x.v) if x.c == c else None
                    if d is not None:
                        lines["c", c].append((r, x, d))
                        lines["r", r].append((c, x, d))
            half = self._half_read(sh)
            for at, xs in lines.items():
                if at in half:
                    continue
                xs.sort(key=lambda p: p[0])
                done: set = set()
                for alike, gap in ((True, 1), (False, 1), (False, 3)):     # the payments alone, then with the start date above them
                    for run in self._date_runs(xs, alike, gap):
                        if not done & {x.key for x, _ in run} and self._dates_in(run):
                            done |= {x.key for x, _ in run}

    def _date_runs(self, xs: list, alike: bool, gap: int) -> list:
        """The dates that stand next to each other, up to `gap` cells apart; `alike`: under one name, "Payment 1", "Payment 2"."""
        runs: list = []
        last = None
        for at, x, d in xs:
            name = W.norm(re.sub(r"\d+", " ", self.b.row_name(*x.key)[0])) if alike else ""
            if last is None or at - last[0] > gap or name != last[1]:
                runs.append([])
            runs[-1].append((x, d))
            last = at, name
        return runs

    def _half_read(self, sh: str) -> set:
        """A column brought in from a file with the day first: what could not be a month stayed text (19/01/2026), and every other date was read month
        first. Then no date of the column has a day over 12."""
        texts, dates = defaultdict(list), defaultdict(list)
        for r, row in self.b.by_sheet[sh].items():
            for c, x in row.items():
                m = _TEXT_DATE.fullmatch(x.v.strip()) if isinstance(x.v, str) and x.f is None and x.c == c else None
                if m and (int(m[1]) > 12) != (int(m[2]) > 12) and max(int(m[1]), int(m[2])) <= 31:
                    texts["c", c].append(x)
                elif x.c == c and x.f is None and _day(x.v):
                    dates["c", c].append((x, _day(x.v)))
        out = set()
        for at, ts in texts.items():
            first = {int(_TEXT_DATE.fullmatch(x.v.strip())[1]) > 12 for x in ts}
            ds = [(x, d) for x, d in dates.get(at, ()) if _swap(d)]
            if len(ts) < 2 or len(ds) < 2 or len(first) != 1 or any(d.day > 12 for _, d in dates[at]):
                continue
            out.add(at)
            x, d = ds[0]
            self.say("date_swapped", x, f"it holds {_said(d)}, and day and month look swapped, like the {len(ds) - 1} other dates of the column with a day up to 12",
                     f"{len(ts)} dates that can't be read the other way round stayed text, such as '{ts[0].v.strip()}' in {ts[0].at}", f"Bring the column in again with the {'day' if first == {True} else 'month'} first: this one is {_said(_swap(d))}",
                     level="question")
        return out

    def _dates_in(self, run: list) -> bool:
        """Tells the turned dates of a run. True: something was found, or the run keeps a rhythm as it stands, so nobody need look again."""
        if len(run) < 3 or not any(_swap(d) and x.f is None for x, d in run):
            return False
        days = [d for _, d in run]
        hits, why, level = _off_beat(days), "", "fault"
        if hits:
            steps, beat = hits
            why, hits = f"The dates beside it come {beat}", steps
            level = "fault" if len(days) - len(hits) >= 3 else "question"
        else:
            hits, why, level = self._by_month_name(run) or self._out_of_order(days) or ((), "", "")
        hits = [k for k in hits if run[k][0].f is None]
        for k in hits[:3]:
            x, d = run[k]
            s = _swap(d)
            more = f", like {len(hits) - 3} more dates here" if len(hits) > 3 and k == hits[2] else ""
            self.say("date_swapped", x, f"it holds {_said(d)}, and day and month look swapped{more}", why, f"Type {_said(s)}", level=level, fix=f"=DATE({s.year},{s.month},{s.day})")
        return bool(hits) or len(run) >= 4 and _keeps_beat(days)

    def _by_month_name(self, run: list) -> tuple | None:
        """The name of the row or the column says March, and the date is 3 May."""
        b, hits, right = self.b, [], 0
        for k, (x, d) in enumerate(run):
            head = b.header(*x.key)
            months = {m for text in (b.row_name(*x.key)[0], head.text if head is not None and head.cell is not x else "") for w in W.norm(text).split() for m in [W._MONTHS.get(w)] if m}
            if len(months) != 1:
                continue
            m = months.pop()
            right += d.month == m
            if d.month != m and _swap(d) and d.day == m:
                hits.append(k)
        return (hits, "The name beside it gives the other month", "fault" if right >= 2 else "question") if hits and right >= len(hits) else None

    @staticmethod
    def _out_of_order(days: list) -> tuple | None:
        """A list in the order of its dates, but for one that fits when its day and month change places."""
        drops = [k for k in range(len(days) - 1) if days[k] > days[k + 1]]
        if len(days) < 5 or not 1 <= len(drops) <= 2:              # in order as it stands, or no single date can mend it
            return None
        hits = []
        for k in sorted({k for drop in drops for k in (drop, drop + 1)}):
            d = days[k]
            s, rest = _swap(d), days[:k] + days[k + 1:]
            if s and all(a <= c for a, c in zip(rest, rest[1:])) and 0 < k < len(days) - 1 and rest[k - 1] <= s <= rest[k] and not rest[k - 1] <= d <= rest[k] and (rest[k] - rest[k - 1]).days <= 45:
                hits.append(k)
        return (hits, "The list runs in the order of its dates, and this one stands out of it", "question") if len(hits) == 1 else None

    # ---------------------------------------------------------------------------------------------- a name and its function
    def _full_name(self, x: Cell) -> str:
        head = self.b.named(x)[2] or self.b.header(*x.key)
        return f"{self.b.name(x)} | {head.text if head is not None and not head.period else ''}"

    def named_functions(self) -> None:
        """"Minimum DSCR" over the average of the row, "Peak debt" over its lowest figure."""
        b = self.b
        for x in b.formulas:
            f = x.tree
            if f is None or f[0] != "f" or f[1] not in _TAKES or len(f[2]) != 1 or f[2][0][0] != "r" or not f[2][0][7]:
                continue
            head = b.named(x)[2]
            text = f"{b.name(x)} | {head.text if head is not None and not head.period else ''}"
            says = {fn for fn, words in _TAKES.items() if W._has(text, words)}
            vs = [y.v for y in b.inside(f[2][0]) if y.num]
            if len(says) != 1 or f[1] in says or len(vs) < 3 or min(vs) < 0 or min(vs) == max(vs) or f[1] == "MEDIAN" and says == {"AVERAGE"}:
                continue
            want = says.pop()
            if {f[1], want} == {"MIN", "MAX"} and W._has(text, _LIMITS):
                continue
            sure = True
            if {f[1], want} == {"MIN", "MAX"}:                     # the smallest team that covers every shift is the highest need of them
                over = [y for y in b.inside(f[2][0]) if y.num][0]
                sure = bool(W.tokens(b.name(x)) & W.tokens(b.name(over)) or b.kind(x) and b.kind(x) == b.kind(over)) and not W._has(text, _COVERS)
                if not sure and W._has(text, _COVERS):
                    continue
            self.say("label_says", x, f"{x.f[:60]} takes the {_TOOK[f[1]]} of the {'column' if f[2][0][2] != f[2][0][4] else 'row'}", f"Its name says the {_TOOK[want]}", f"Take the {_TOOK[want]}, or correct the name",
                     level="fault" if sure else "question", fix=f"={want}({x.f.partition('(')[2]}")
        for x in b.formulas:                                       # "Median" that links the cell named "Mean"
            y = b.cells.get((x.link[1], x.link[2], x.link[3])) if x.link else None
            says, has = ({fn for fn, words in _TAKES.items() if W._has(self._full_name(z), words)} if z is not None else set() for z in (x, y))
            if len(says) != 1 or len(has) != 1 or says == has or not {*says, *has} <= {"AVERAGE", "MEDIAN"} and not W.tokens(b.name(x)) & W.tokens(b.name(y)) - {w for fn in _TAKES for p in _TAKES[fn] for w in p.split()}:
                continue
            if says == {"AVERAGE"} and has == {"MEDIAN"}:
                continue
            near = [z for d in (1, -1, 2, -2, 3, -3) for z in (b.cells.get((y.sheet, y.r + d, y.c)), b.cells.get((y.sheet, y.r, y.c + d))) if z is not None and z.num and W._has(self._full_name(z), _TAKES[min(says)])]
            self.say("label_says", x, f"{x.f[:60]} is {b.called(y)}", f"Its name says the {_TOOK[min(says)]}", f"Take it from {near[0].at}" if near else "Take the figure that the name says, or correct the name", level="fault",
                     fix=f"={address(near[0], x.sheet)}" if near else None)


# ------------------------------------------------------------------------------------------------ words
_FAMILY = {"rent": "revenue", "inflow": "revenue", "outflow": "cost", "cost_price": "cost", "net_debt": "debt", "fcf": "cash_flow", "cfads": "cash_flow", "nwc_change": "nwc", "drawdown": "debt",
           "nopat": "ebit", "collateral": "value", "entry_price": "value", "ev": "value"}
_NO_SHARE = frozenset(("fx", "probability", "weight", "discount_factor", "price", "cost_price", "days", "time", "multiple", "exit_multiple", "entry_multiple", "leverage", "volume", "shares", "ownership", "moic", "irr"))
_SHARE = W._phrases("% of|share of|in % of|as a % of|percent of|percentage of|per cent of|% on|% du|% de|% des|part du|part de|part des|en % du|en % de|en % des|% من|نسبة من|حصة من")
_OTHER_TAX = W._phrases("vat|sales tax|turnover tax|revenue tax|business tax|gross receipt|withholding|excise|custom|duty|duties|property tax|real estate tax|payroll tax|social|royalty|tonnage|minimum tax|alternative minimum|"
                        "zakat|levy|digital service|trade tax|deferred tax|tva|retenue|cotisation|taxe fonciere|cvae|cfe|taxe professionnelle|ضريبة القيمة المضافة|ضريبة الاستقطاع|ضريبة المبيعات|الزكاة|زكاة|رسوم")
_ON = (" on", " on the", " of", " of the", " from", " sur", " sur le", " sur la", " sur l", " du", " de la", " على", " من")
_BALANCE = W._phrases("balance|outstanding|principal|solde|encours|capital restant|رصيد|الرصيد")
_UNLEVERED = W._phrases("unlevered|notional|nopat|before financing|on ebit|on operating profit|theorique|operationnel")
_OF_SALES = W._phrases("ebitda margin|gross margin|net margin|operating margin|profit margin|ebit margin|contribution margin|taux de marge|marge brute|هامش الربح|هامش")
_OWED = frozenset(("debt", "net_debt", "cash", "net_cash"))
_MEAN = W._phrases("average|avg|mean|moyen|moyenne|متوسط")
_DRAWN_DAILY = W._phrases("revolver|revolving|rcf|overdraft|credit line|working capital facility|commitment|construction|decouvert|ligne de credit|سحب على المكشوف|تسهيل متجدد")
_LIMITS = W._phrases("drawdown|need|requirement|shortfall|gap|deficit|besoin|floor|cap|العجز")
_TEXT_DATE = re.compile(r"(\d{1,2})[/.-](\d{1,2})[/.-](?:19|20)\d\d")
_BASES = {"average": "the average balance", "opening": "the opening balance", "closing": "the closing balance"}
_SAYS = {"average": W._phrases("average balance|average debt|average loan|average cash|average outstanding|average principal|on average|on the average|mean balance|solde moyen|encours moyen|dette moyenne|sur la moyenne|متوسط"),
         "opening": W._phrases("opening balance|opening debt|opening loan|opening cash|opening principal|beginning balance|beginning of the|start of the|balance brought forward|solde d'ouverture|solde initial|encours d'ouverture|"
                               "debut de|رصيد اول|الرصيد الافتتاحي|رصيد افتتاحي|اول المدة|بداية"),
         "closing": W._phrases("closing balance|closing debt|closing loan|closing cash|closing principal|ending balance|end of the|year end balance|solde de cloture|solde final|encours de cloture|fin de|الرصيد الختامي|رصيد اخر|اخر المدة|نهاية")}
_INTEREST = tuple(p for k, ps in W._KINDS if k in ("interest", "interest_income") for p in ps if p != " charge ")
_NOT = W._phrases("not|no longer|instead of|rather than|unlike|changed from|ne pas|pas|non|au lieu|et non|ليس|بدلا|لا")
_TAKES = {"MIN": W._phrases("minimum|min|lowest|smallest|trough|minimal|minimale|plus bas|plus faible|الادنى|ادنى|الحد الادنى|اقل"),
          "MAX": W._phrases("maximum|max|highest|largest|peak|maximal|maximale|plus haut|plus eleve|الاقصى|اقصى|الحد الاقصى|اعلى|ذروة"),
          "AVERAGE": W._phrases("average|avg|mean|moyen|moyenne|متوسط|المتوسط"), "MEDIAN": W._phrases("median|mediane|الوسيط")}
_COVERS = W._phrases("cover|covers|covering|enough|size|facility|team|crew|staff|staffing|headcount|stock|inventory|capacity|fleet|to hold|to order|to charge|needed|required|break even|breakeven|effectif|equipe|taille|couvre|couvrir|capacite|"
                     "حجم|فريق|يغطي|تغطي|مخزون|طاقة")
_TOOK = {"MIN": "lowest figure", "MAX": "highest figure", "AVERAGE": "average", "MEDIAN": "median"}


def _family(k: str) -> str:
    return _FAMILY.get(k, k)


@lru_cache(maxsize=2000)
def _words_for(kinds: frozenset, own: str) -> tuple:
    """The names of these measures, without those that also name the measure `own`."""
    return tuple(p for k, ps in W._KINDS if _family(k) in kinds and k != own and _family(k) != _family(own) for p in ps if len(p) > 4)


@lru_cache(maxsize=20000)
def _share_of(text: str) -> tuple:
    """(the measure, the words) of a rate that says what it is a share of: "Commission, share of sales", "% of revenue"."""
    n = W.norm(text or "")
    if len(n.split()) > 9:                                         # a sentence beside the figure is about more than its base
        return "", ""
    for p in _SHARE:
        k = n.find(p)
        if k >= 0:
            words = n[k:].split(" | ")[0].strip()
            rest = " ".join(words.split()[len(p.split()):][:4])
            kind = _family(W.kind(rest))
            if kind in _BASE_KINDS:
                return kind, words[:60]
    return "", ""


_BASE_KINDS = frozenset(("revenue", "cost", "ebitda", "ebit", "ebt", "net_income", "gross_profit", "debt", "capex", "equity", "interest", "asset", "nwc", "tax", "value"))


def _basis_said(text: str, own: bool = False) -> str:
    """"average", "opening" or "closing" when a text says which balance interest is charged on, and names one alone. The name of a line of interest
    needs no word for interest."""
    if len(text) > 300 or not own and len(text.split()) < 4:
        return ""
    n = W.norm(text)
    if not own and not any(p in n for p in _INTEREST) or any(p in n for p in _NOT):
        return ""
    says = [b for b, words in _SAYS.items() if any(p in n for p in words)]
    return says[0] if len(says) == 1 else ""


# ------------------------------------------------------------------------------------------------ dates
def _day(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date() if not (v.hour or v.minute) and 1950 <= v.year <= 2150 else None
    return v if isinstance(v, dt.date) and 1950 <= v.year <= 2150 else None


def _swap(d: dt.date) -> dt.date | None:
    return dt.date(d.year, d.day, d.month) if d.day <= 12 and d.day != d.month else None


def _said(d: dt.date) -> str:
    return f"{d.day} {d:%B %Y}"


def _month(d: dt.date) -> int:
    return d.year * 12 + d.month - 1


def _off_beat(days: list) -> tuple | None:
    """(the places of the swapped dates, the rhythm in words) when all dates keep one rhythm once those few are turned round, and don't as they stand."""
    n, best = len(days), None
    fixed = [(k, d) for k, d in enumerate(days)]
    for a in range(n):
        for c in range(a + 1, min(n, a + 4)):
            for beat in _beats(fixed[a], fixed[c]):
                off = []
                for k, d in fixed:
                    want = beat[0](k)
                    if want is None or d != want:
                        if want is None or _swap(d) != want:
                            break
                        off.append(k)
                else:
                    if not off:
                        return None                                # it keeps a rhythm as it stands
                    if best is None or len(off) < len(best[0]):
                        best = off, beat[1]
    return best if best and n - len(best[0]) >= max(2, len(best[0]) + 1) else None


def _keeps_beat(days: list) -> bool:
    return any(all(beat[0](k) == d for k, d in enumerate(days)) for beat in _beats((0, days[0]), (1, days[1])))


def _beats(p: tuple, q: tuple) -> list:
    """The rhythms two dates of a row can stand in: a number of months on the same day or on the last day, or a number of days."""
    (i, a), (j, c) = p, q
    gap, out = j - i, []
    months, days = _month(c) - _month(a), (c - a).days
    if months > 0 and months % gap == 0:
        step = months // gap
        last = [(x + dt.timedelta(days=1)).day == 1 for x in (a, c)]
        name = {1: "a month apart", 3: "a quarter apart", 12: "a year apart"}.get(step, f"{step} months apart")
        if a.day == c.day:
            out.append((lambda k: _at(_month(a) + (k - i) * step, a.day), name + f", on day {a.day} of the month"))
        if all(last):
            out.append((lambda k: _at(_month(a) + (k - i) * step, 31), name + ", at the end of the month"))
    if days > 0 and days % gap == 0 and days // gap <= 28:
        step = days // gap
        out.append((lambda k: a + dt.timedelta(days=(k - i) * step), {1: "a day apart", 7: "a week apart", 14: "two weeks apart"}.get(step, f"{step} days apart")))
    return out


def _at(month: int, day: int) -> dt.date | None:
    y, m = divmod(month, 12)
    if not 1900 <= y <= 2200:
        return None
    end = (dt.date(y + (m == 11), (m + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
    return dt.date(y, m + 1, min(day, end))
