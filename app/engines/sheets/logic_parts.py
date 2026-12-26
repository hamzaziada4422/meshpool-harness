"""More of what a finance model has to get right, one check each (logic.py runs them): a line nothing counts, two cases that work differently, a tax
or a growth taken the wrong way, weights on the wrong cost, ranges that don't line up, an empty cell read as a figure, a yearly growth over the
wrong number of years, an average of ratios, a loan sized on the higher limit, a year missing from the headings."""
from __future__ import annotations

import math
from collections import Counter

from engines.sheets import words as W
from engines.sheets.graph import Cell, _far, is_check, terms, walk

_SPENT = ("cost", "tax", "interest", "da", "capex", "repayment", "drawdown", "nwc_change", "rent", "revenue", "outflow", "inflow")
_MOVE = W._phrases("dividend|distribution|loss|provision|closure|توزيعات|dividende|perte")
_ASIDE = W._phrases("of which|memo|check|control|cumulative|per share|average|note|for information|exclude|excluded|not included|non cash|versus|v|change|dont|منها|للعلم|pro forma|if")
_GROSS = W._phrases("vat|gross|gross up|grossed|before tax|pre tax|sales tax|inflation|tva|brut|avant impot|relevered|unlevered|levered|beta|القيمة المضافة|بيتا|قبل الضريبة")
_DEBT, _EQUITY = W._phrases("debt|borrowing|loan|dette|emprunt|الدين|القرض"), W._phrases("equity|share capital|capitaux propres|fonds propres|حقوق الملكية|راس المال")
_LOAN = W._phrases("loan amount|debt capacity|maximum loan|max loan|loan size|sized loan|borrowing base|capacite d'endettement|montant du pret|مبلغ القرض|الحد الاقصى للقرض|القدرة على الاقتراض")
_WHOLE = W._phrases("total|portfolio|group|book|overall|ensemble|portefeuille|الاجمالي|اجمالي|المحفظة")
_SAVED = W._phrases("saving|discount|reduction|decline|decrease|fall|down|loss|attrition|baisse|تخفيض|انخفاض")
_GAIN = W._phrases("profit|gain|plus value|benefice|ربح|الربح|مكسب")
_PUT_IN = W._phrases("invested|investment|capital called|called capital|paid in|contributed|contributions|purchase price|cost basis|investi|prix d'achat|المستثمر|سعر الشراء")


class Parts:
    """The checks; the book, say() and the helpers come from logic.Logic."""

    def unread_lines(self) -> None:
        """A cost, an income or a movement that is worked out in a statement and counted in no total of it."""
        b = self.b
        for t in b.tables:
            if t.of == "text" and len(t.lines) > 60 or W._has(t.sheet, W.CHECK):
                continue
            for k, ln in enumerate(t.lines):
                own = [x for x in ln.list() if x.f and x.v]
                if not own or ln.kind not in _SPENT and not W._has(ln.label, _MOVE) or ln.kind in W.RATIOS or W.total(ln.label) or W._has(f"{ln.label} {ln.section}", _ASIDE + W.CHECK):
                    continue
                if any(b.is_ratio(x) or b.readers(x.key) for x in ln.list()):
                    continue
                for m in t.lines[k + 1:k + 12]:                    # the first line below that adds up lines above both
                    y = m.cells.get(max(ln.cells))
                    if y is None or y.tree is None or y.sheet != own[0].sheet or b.is_ratio(y) or is_check(y):
                        continue
                    parts = [z for _, z in self._parts(y)]
                    if t.down or not parts or any(z.c != y.c for z in parts if z.sheet == y.sheet):
                        continue
                    rows = sorted(z.r for z in parts if z.sheet == y.sheet)
                    near = rows and rows[0] - 1 <= ln.i <= rows[-1] + 1
                    if ln.kind == "revenue" and m.kind != "revenue":
                        continue                                   # shown beside a result that starts further down
                    if near and not W.opening(m.label) and not {z.key for z in b.reads(ln.cells[max(ln.cells)])} & {y.key}:
                        self.say("left_out", y, f"{y.f[:60]} never reads {b.called(ln.cells[max(ln.cells)])} in {ln.cells[max(ln.cells)].at}, and no other formula does",
                                 f"{self.show(ln.cells[max(ln.cells)].v)} of {ln.label[:40]} is counted nowhere", f"Take {ln.cells[max(ln.cells)].at} into it")
                        break
                else:
                    self._unpaid(t, ln)

    def _unpaid(self, t, ln) -> None:
        """Dividends under the equity they are paid from: the balance rolls on its own row and never reads them."""
        b = self.b
        if not W._has(ln.label, _MOVE) or t.down:
            return
        i = max(ln.cells)
        for m in t.lines:
            x = m.cells.get(i)
            if m.kind not in ("equity", "cash") or x is None or x.tree is None:
                continue
            reads = b.reads(x)
            before = [y for y in reads if y.r == x.r and y.c < x.c]
            if before and any(b.kind(y) in ("net_income", "cash_flow", "fcf") for y in reads):
                self.say("roll_misses", x, f"{x.f[:60]} leaves out {b.called(ln.cells[i])} in {ln.cells[i].at}", f"{self.show(ln.cells[i].v)} of movement never reaches the balance",
                         f"Take {ln.cells[i].at} into it")
                return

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

    def turned_rates(self) -> None:
        """(1 + tax rate) on an amount after tax, (1 - growth rate) on a figure that grows."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or is_check(x):
                continue
            for n in walk(x.tree):
                if n[0] != "o" or n[1] not in "*/" or W._has(b.name(x), _GROSS):
                    continue
                for m in (n[2], n[3]):
                    if m[0] != "o" or m[1] not in "+-" or m[2] != ("n", 1.0) or m[3][0] != "r" or m[3][7]:
                        continue
                    y = b.cells.get(m[3][1:4])
                    if y is None or not y.num or not 0 < y.v < 1:
                        continue
                    k, lab = b.kind(y), b.name(y)
                    if k in ("tax_rate", "vacancy", "haircut", "churn") and m[1] == "+" and n[1] == "*" and not W._has(lab, _GROSS):
                        self.say("rate_turned", x, f"{x.f[:60]} multiplies by one plus {b.called(y)} ({y.where}, {self.show(y.v, y)})", f"{lab[:40]} takes off, it doesn't add",
                                 "Multiply by one less the rate")
                    elif k == "growth" and m[1] == "-" and n[1] == "*" and not W._has(f"{lab} {b.name(x)}", _SAVED):
                        self.say("rate_turned", x, f"{x.f[:60]} multiplies by one less {b.called(y)} ({y.where}, {self.show(y.v, y)})", "A growth rate adds", "Multiply by one plus the rate")

    def cost_of_capital(self) -> None:
        """The share of the debt on the cost of the equity, and the other way round."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or b.kind(x) != "discount":
                continue
            for _, n in terms(x.tree):
                cells = [y for m in walk(n) if m[0] == "r" and not m[7] for y in [b.cells.get(m[1:4])] if y is not None and y.num]
                if any(m[0] == "o" and m[1] == "-" and m[2] == ("n", 1.0) and m[3][0] == "r" and b.cells.get(m[3][1:4]) is not None and b.kind(b.cells[m[3][1:4]]) != "tax_rate"
                       for m in walk(n)):
                    continue                                       # one less the debt share is the equity share
                cost = [y for y in cells if b.kind(y) in ("discount", "rate")]
                share = [y for y in cells if y not in cost and b.kind(y) != "tax_rate" and b.kind(y) != "beta"]
                if len(cost) != 1 or len(share) != 1:
                    continue
                c, s = b.name(cost[0]), b.name(share[0])
                def side(text):
                    d, e = bool(W._has(text, _DEBT)), bool(W._has(text, _EQUITY))
                    return "debt" if d and not e else "equity" if e and not d else ""
                if side(c) and side(s) and side(c) != side(s):
                    self.say("wrong_weight", x, f"{x.f[:60]} multiplies {b.called(share[0])} ({share[0].where}) by {b.called(cost[0])} ({cost[0].where})",
                             "Each source of money is weighed with its own cost", "Swap the two weights")
                    return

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

    def mean_ratios(self) -> None:
        """The ratio of a whole as the plain average, or the sum, of the ratios of its parts."""
        b = self.b
        for x in b.formulas:
            t = x.tree
            if t is None or t[0] != "f" or t[1] not in ("AVERAGE", "SUM") or len(t[2]) != 1 or t[2][0][0] != "r" or not t[2][0][7] or not W._has(b.name(x), _WHOLE):
                continue
            if W._has(b.name(x), W._phrases("average|mean|median|moyenne|متوسط")) and t[1] == "AVERAGE":
                continue
            cs = [y for y in b.inside(t[2][0]) if y.num]
            qs = [self._quotient(y) if y.tree is not None else None for y in cs]
            if len(cs) < 2 or any(y.c != x.c for y in cs) or not all(q and q[0][0] == q[1][0] == "r" and not q[0][7] and not q[1][7] for q in qs):
                continue
            top, low = {q[0][3] for q in qs}, {q[1][3] for q in qs}
            if len(top) != 1 or len(low) != 1 or any(q[0][2] != y.r or q[1][2] != y.r for q, y in zip(qs, cs)):
                continue                                           # shares of one total add up; ratios of two columns don't
            u, v = (b.cells.get((x.sheet, x.r, next(iter(c)))) for c in (top, low))
            if u is None or v is None or not u.num or not v.num or not v.v or math.isclose(u.v / v.v, x.v, rel_tol=5e-3):
                continue
            self.say("mean_ratio", x, f"{x.f[:60]} is {self.show(x.v, x)}, the {'average' if t[1] == 'AVERAGE' else 'sum'} of the ratios of the parts",
                     f"{u.at} over {v.at} gives {self.show(u.v / v.v, x)}", f"Use ={u.at}/{v.at}")

    def multiple_as_sum(self) -> None:
        """A multiple or a cover that adds two amounts where it should divide them."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or b.kind(x) not in ("moic", "dscr", "icr", "leverage", "multiple") or x.tree[0] != "o" or x.tree[1] not in "+-":
                continue
            ps = self._parts(x)
            if len(ps) == 2 and all(y.num and abs(y.v) > (1 if b.kind(y) else 30) and not b.is_ratio(y) and b.kind(y) not in W.RATIOS for _, y in ps):
                self.say("ratio_as_sum", x, f"{x.f[:60]} adds {b.called(ps[0][1])} and {b.called(ps[1][1])}", f"{b.name(x)[:40]} is one amount over another", f"Use ={ps[0][1].at}/{ps[1][1].at}")

    def loan_size(self) -> None:
        """A loan sized on the higher of its limits."""
        b = self.b
        for x in b.formulas:
            t = x.tree
            if t is None or t[0] != "f" or t[1] != "MAX" or not W._has(b.name(x), _LOAN):
                continue
            cs = [y for a in t[2] if a[0] == "r" for y in b.inside(a) if y.num and y.v]
            if len(cs) >= 2 and all(W._has(b.name(y), _DEBT) or b.kind(y) == "debt" for y in cs):
                self.say("loan_size", x, f"{x.f[:60]} takes the highest of {', '.join(b.called(y) for y in cs[:3])}", "A loan has to pass every limit, so the lowest one counts", "Use MIN")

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

    def earns_less_spends(self) -> None:
        """A result that adds what is spent to what is earned."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or b.kind(x) in ("revenue", "cost", "volume") or W.total(b.name(x)) or W._has(b.name(x), _ASIDE) or is_check(x) or b.is_ratio(x):
                continue
            ps = self._parts(x)
            if not 2 <= len(ps) <= 8:
                continue
            up = [y for s, y in ps if s > 0 and y.v > 0 and b.kind(y) in ("revenue", "inflow")]
            down = [y for s, y in ps if s > 0 and y.v > 0 and b.kind(y) in ("cost", "outflow")]
            if up and down and len(up) + len(down) == len(ps) and not any(f["where"] == x.where for f in self.out):
                self.say("sign", x, f"{x.f[:60]} adds {b.called(down[0])} ({down[0].at}, {self.show(down[0].v, down[0])}) to {b.called(up[0])}", "What is spent lowers the result", "Take it off")

    def gain_on_cost(self) -> None:
        """A profit on an investment that adds the money put in."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or not W._has(b.name(x), _GAIN) or b.is_ratio(x):
                continue
            ps = self._parts(x)
            put = [y for s, y in ps if s > 0 and y.v > 0 and W._has(self._said(y), _PUT_IN)]
            if len(ps) == 2 and len(put) == 1 and all(s > 0 and y.v > 0 for s, y in ps):
                self.say("sign", x, f"{x.f[:60]} adds {put[0].where} ({self._said(put[0]).strip()[:40]}, {self.show(put[0].v, put[0])})", "A profit is what came back less what was put in", "Take it off")

    def _said(self, y: Cell) -> str:
        h = self.b.header(y.sheet, y.r, y.c)
        return f"{self.b.name(y)} {h.text if h else ''}"

    def one_date(self) -> None:
        """The value of a company from the profit of one year less the debt of another."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or b.kind(x) != "equity_value" or not self._parts(x):
                continue
            at: dict = {}
            for _, y in self._parts(x):
                k = b.kind(y)
                y = b.source(y)
                if k == "ev" and y.tree is not None:
                    at.update({("ebitda", self.b_period(b.source(z))): b.source(z) for z in b.reads(y) if b.kind(z) == "ebitda" and self.b_period(b.source(z))})
                elif k in ("debt", "net_debt"):
                    at.update({("debt", self.b_period(z)): z for z in [y] if self.b_period(z)})
            e, d = ([(p, z) for (k, p), z in at.items() if k == want] for want in ("ebitda", "debt"))
            if len(e) == len(d) == 1 and e[0][0][0] == d[0][0][0] and e[0][0][1] < d[0][0][1] and not self.b_period(x) and not W.opening(b.name(d[0][1])):
                self.say("two_dates", x, f"{x.f[:60]} takes the value from {b.called(e[0][1])} ({e[0][1].where}) and the debt from {b.called(d[0][1])} ({d[0][1].where})",
                         "The two are of different years", "Take both at the same date")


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
