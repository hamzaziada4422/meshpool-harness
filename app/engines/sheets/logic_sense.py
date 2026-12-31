"""Slips that show in the structure of a sheet and not in one formula: the same slip in several periods in a row, a line that copies the one above it, a
figure typed again, one figure with the other sign. Part of logic.py.

A name beside a figure proves nothing by itself: "Cash on 1 March" is what February closed with, and a list of limits holds floors and ceilings. So
what rests on a name is a question here. It says what the name says and what the cell takes, and offers no figure to put in."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter, defaultdict

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, terms, walk
from engines.sheets.logic_meaning import _OTHER_TAX, _day
from engines.sheets.logic_parts import _COLOUR, _STATISTIC, address, copied, rebuilt, swapped


class Sense:
    # ---------------------------------------------------------------------------------------------- periods in a name
    def names_another_period(self) -> None:
        """"Sales in March" over the February figure of the row Sales, "EV / EBITDA 2026" over the EBITDA of 2025. Nothing is said when the label holds more than
        the name of the line ("VAT due in March", "Cash on 1 March"), or when the line has no figure for the period that is named."""
        b, told = self.b, {f["where"] for f in self.out}
        for x in b.formulas:
            if x.tree is None or x.where in told or not x.num or self.b_period(x) or is_check(x):
                continue
            label = b.name(x)
            month, years = _one_month(label), W.years(label)
            if month is None and len(years) != 1:
                continue
            kind, ys = ("M" if month else "Y"), [z for n in x.refs if not n[7] for z in b.inside(n)]
            at = [p for p in (next(((z, t, ln, i) for t, ln, i in b.place.get(z.key, ()) if t.of == "period" and t.heads[i].period and t.heads[i].period[0] == kind), None) for z in ys) if p]
            if not at or len({p[1].heads[p[3]].period for p in at}) != 1 or any(n[7] for n in x.refs) or W.lagged(label):
                continue
            z, t, ln, i = at[0]
            has = t.heads[i].period[1]
            want = (has - 1) // 12 * 12 + month if kind == "M" else years[0]
            right = next((ln.cells[j] for j, h in t.heads.items() if h.period == (kind, want) and j in ln.cells), None)
            if has == want or right is None or right.v == z.v or kind == "M" and (x.link is None or not self._same_item(re.sub(r"\([^)]*\)", "", label), ln.label)):
                continue
            if kind == "Y" and (x.link is not None or not W.tokens(ln.label) or W.year_named(label)[1] != "own"):
                continue                                           # a plain link is links' to say
            self.say("wrong_link", x, f"{x.f[:60]} takes {t.heads[i].text} ({b.called(z)}, {z.where})", f"Its name says {_MONTH[month - 1] if month else want}, which stands in {right.where}", "Say which of the two is meant", level="question")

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
                     f"Write {fix}", level="question", fix=fix)

    # ---------------------------------------------------------------------------------------------- what a value is made of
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

    # ---------------------------------------------------------------------------------------------- lists of links, cases and dates
    def turned_signs(self) -> None:
        """Payroll of 410 among eleven weeks of -410."""
        b, told = self.b, {f["where"] for f in self.out}
        for t in b.tables:
            if t.of != "period":
                continue
            swings = [ln for ln in t.lines if len({c.v > 0 for c in ln.list() if c.typed and c.v}) == 2]
            for ln in t.lines:
                vs = [c for c in ln.list() if c.typed and c.v]
                if len(vs) < (3 if len(swings) == 1 and len(t.lines) >= 4 else 5) or len(vs) < 0.8 * len([c for c in ln.list() if c.num and c.v]) or W._has(ln.label, _SWINGS) or b.is_ratio(vs[0]) or all(abs(c.v) < 1 for c in vs) or ln.kind in ("nwc", "nwc_change", "cash_flow", "growth", "net_income"):
                    continue
                up, low = [c for c in vs if c.v > 0], [c for c in vs if c.v < 0]
                odd, rest = (up, low) if len(up) < len(low) else (low, up)
                if len(odd) != 1 or odd[0].where in told or self._noted(odd[0]) not in ("", _COLOUR):
                    continue
                x, near = odd[0], sorted(abs(c.v) for c in rest)
                if not near[0] / 1.25 <= abs(x.v) <= near[-1] * 1.25:
                    continue
                if len(vs) < 5 and abs(x.v) < 0.01 * max((abs(c.v) for other in t.lines for c in other.list() if c.num and not isinstance(c.v, bool)), default=0):
                    continue                                       # a rounding of 1 among thousands goes either way
                self.say("sign", x, f"{x.v:,.10g} is typed where the other {len(rest)} figures of the row are {'negative' if x.v > 0 else 'positive'}", "It is as large as they are, with the other sign", f"Write {-x.v:,.10g}, or say why it goes the other way", level="question", fix=float(-x.v))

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

    # ---------------------------------------------------------------------------------------------- one relation, seen in other lines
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

_SO_FAR = W._phrases("before|pre|excluding|excl|avant|hors|قبل")
_PAYABLE = W._phrases("payables|trade payables|accounts payable|creditors|fournisseurs|dettes fournisseurs|الموردين|الدائنون|ذمم دائنة")
_RECEIVABLE = W._phrases("receivables|trade receivables|accounts receivable|debtors|creances|clients|المدينون|العملاء|ذمم مدينة")
_BOUGHT = W._phrases("cost of sales|cost of goods|cogs|cost of revenue|purchases|materials|cout des ventes|achats|تكلفة المبيعات|تكلفة البضاعة|المشتريات")
_ON_SALES = W._phrases("of sales|of revenue|on sales|on revenue|du ca|du chiffre d'affaires|من المبيعات|من الايرادات")
_SWINGS = W._phrases("net|change|movement|variation|difference|variance|adjustment|gain|loss|profit|result|fx|تغير|صافي|فرق|resultat|ecart")
_DONE = {"SUM": "sum", "AVERAGE": "average", "MIN": "lowest", "MAX": "highest", "MEDIAN": "median"}
_MONTH = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_WORDY = re.compile(r"\b(?:(\d{1,2})(?:st|nd|rd|th|er)? )?([a-z\u0621-\u064a]{3,10}) (20\d\d)\b")
_ISO = re.compile(r"\b(20\d\d) (\d{1,2}) (\d{1,2})\b|\b(20\d\d)-(\d{1,2})-(\d{1,2})\b")


def _written_dates(text: str) -> list:
    """[(year, month, day or None)] of the dates in a text, written with the name of the month or as 2025-04-01."""
    n = W.norm(text)
    out = [(int(m[3]), W._MONTHS[m[2]], int(m[1]) if m[1] else None) for m in _WORDY.finditer(n) if m[2] in W._MONTHS]
    out += [tuple(int(g) for g in m.groups() if g) for m in _ISO.finditer(text)]
    return sorted({d for d in out if 1 <= d[1] <= 12 and (d[2] is None or 1 <= d[2] <= 31)}, key=str)


def _one_month(label: str) -> int | None:
    """The month a label names, when it names one and no day of it: 3 for "Sales in March" and "Ventes de mars", None for "Cash on 1 March"."""
    ws = W.norm(label).split()
    found = {W._MONTHS[w] for k, w in enumerate(ws) if w in W._MONTHS and (w not in W._NO_MONTH or k and f" {ws[k - 1]} " in W._IN_MONTH) and (len(w) > 3 or w == "may" or k and f" {ws[k - 1]} " in W._IN_MONTH)}
    return found.pop() if len(found) == 1 and not any(w.isdigit() and len(w) < 3 for w in ws) else None


def _shape_of(x: Cell) -> tuple:
    """The functions, operations and numbers of a formula, without its references and its signs."""
    return tuple(n[:2] for n in walk(x.tree) if n[0] not in "ru")

