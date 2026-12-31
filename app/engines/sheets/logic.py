"""Does a finance model say what it means? The structure of a workbook, read as a graph (graph.py): sums that miss a year or a row, links that
go to another case or year, balances that don't roll, interest that ignores the repayment, a ratio taken off an amount, amounts in two scales,
a case that isn't the case it is named after, averages that can't be averaged.

Each finding rests on formulas and values; a label only says what a row is called (words.py). When the evidence can be read two ways nothing
is said: a false alarm costs as much trust as a miss.

    findings(wb_f, wb_v) -> [{"rule", "kind", "level", "where", "said", "should", "why", "message", "fix"}]

"level" is "fault" (the file itself proves it) or "question" (unusual, or it rests on what a label usually means). "fix" is the repair of one
cell, {"cell", "formula"} or {"cell", "value"}, and None where the file doesn't say which repair is right."""
from __future__ import annotations

import math
import re
import time
from collections import Counter, defaultdict
from collections.abc import Iterator
from datetime import date
from functools import lru_cache
from itertools import islice

from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, Line, Table, _far, is_check, letters, terms, walk
from engines.sheets.logic_beside import Beside
from engines.sheets.logic_meaning import Meaning, _family
from engines.sheets.logic_more import More
from engines.sheets.logic_sense import Sense
from engines.sheets.logic_sets import Sets
from engines.sheets.logic_parts import _COLOUR, _STATISTIC, Parts, _plugged, address, copied, rebuilt, signed, swapped, unsigned

FLOWS = frozenset(("revenue", "cost", "gross_profit", "ebitda", "ebit", "ebt", "net_income", "tax", "capex", "da", "fcf", "cfads", "nopat", "interest",
                   "repayment", "drawdown", "debt_service", "cash_flow", "rent"))
DRIVEN = {**{k: ((k,), ("revenue",), ("gross_profit", "ebitda", "cfads", "cash_flow", "fcf", "ebit")) for k in ("price", "rent", "volume", "occupancy", "revenue")},
          "vacancy": (("vacancy",),), "rate": (("rate", "base_rate"), ("interest",), ("debt_service",)), "base_rate": (("rate", "base_rate"), ("interest",)),
          "cost": (("cost", "cost_price"),), "cost_price": (("cost_price",), ("cost",)), "margin": (("margin",), ("ebitda",)),
          "growth": (("growth",), ("revenue",)), "capex": (("capex",),), "collateral": (("collateral", "value"),), "value": (("value", "collateral", "ev"),),
          "multiple": (("multiple", "exit_multiple"), ("ev",)), "exit_multiple": (("multiple", "exit_multiple"), ("ev",)), "ebitda": (("ebitda",),),
          "recovery": (("recovery",),), "fx": (("fx",),)}
_PAID = W._phrases("balloon|bullet|repaid|repayment|instalment|installment|payment|remboursement|echeance|سداد|دفعة")
_PERIODS = {"Y": "year", "Q": "quarter", "M": "month", "W": "week"}
_RISES = W._phrases("rise|increase|growth|inflation|escalation|indexation|hausse|augmentation|croissance|زيادة|ارتفاع|نمو|تصاعد")
_FEES = W._phrases("fee|fees|stamp duty|commission|transaction cost|closing cost|frais|honoraires|droits d'enregistrement|رسوم|اتعاب|عمولة")
_PICKS = frozenset(("IF", "IFS", "SWITCH", "VLOOKUP", "XLOOKUP", "HLOOKUP", "LOOKUP", "INDEX", "SUMIF", "SUMIFS", "CHOOSE", "AVERAGEIF", "AVERAGEIFS"))
_SO_FAR = W._phrases("before|pre|avant|قبل")
_EVENT = W._phrases("default|insolvency|loss of|lost|lose|termination|terminated|failure|breach|defaut|perte|resiliation|تعثر|فقدان|خسارة|انهاء")
_MEMO = W._phrases("gap|v|versus|of which|in the above|included above|dont|memo|check|control|difference|variance|per share|منها|للعلم")
_ROLL_UP = {"debt": ("drawdown",), "asset": ("capex", "invested"), "cash": ("drawdown", "revenue", "cash_flow", "fcf", "inflow"), "equity": ("net_income",)}
_ROLL_DOWN = {"debt": ("repayment",), "asset": ("da",), "cash": ("repayment", "capex", "tax", "interest", "cost", "rent", "outflow"), "equity": ()}


def _same(a, b, tol=1e-9) -> bool:
    return abs(a - b) <= max(1e-9, tol * max(abs(a), abs(b)))


def show(v, cell: Cell | None = None) -> str:
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return str(v)
    if cell is not None and "%" in str(cell.fmt or ""):
        return f"{v * 100:.4g}%"
    return f"{v:,.0f}" if abs(v) >= 1000 else f"{v:.4g}"


SECONDS = 90                                       # a book of 140,000 formulas takes 30 to 50 on a free machine; what is left then is named as not compared
# what the formulas can't prove: it rests on what a label usually means (a cost is taken off, a downside is worse). It is told as a question.
ASKED = frozenset(("sign", "left_out", "roll_sign", "roll_misses", "roll_below_zero", "case_direction", "case_size", "case_better", "case_worse", "order",
                   "ratio_turned", "ratio_base", "rate_base", "average_basis", "ratio_part", "yearly_rate", "verdict_turned", "hidden_sum"))
LEVELS = dict.fromkeys(ASKED, "question")       # every other rule is a fault, unless the finding says otherwise
# what each rule finds, in the words an auditor uses; one finding of a rule can name a closer kind
KINDS = {
    "typed": "typed over a formula",
    **dict.fromkeys(("sum_period", "ranges"), "range too short or too long"),
    **dict.fromkeys(("sum_row", "sum_column", "group_part", "left_out"), "total that skips a line"),
    "sum_twice": "double count",
    **dict.fromkeys(("odd_one", "odd_row", "empty_input"), "reference slipped one cell"),
    **dict.fromkeys(("wrong_period", "ratio_period", "growth_turned", "headings", "years"), "wrong period"),
    **dict.fromkeys(("sign", "roll_sign"), "wrong sign"),
    **dict.fromkeys(("scale", "yearly_rate"), "wrong unit or scale"),
    "percent": "percentage typed as a whole number",
    "currency": "mixed currencies",
    **dict.fromkeys(("interest_flat", "rate_base", "ratio_base", "ratio_part", "ratio_turned"), "rate applied to the wrong base"),
    "average_basis": "average instead of end or opening balance",
    "text_number": "text that looks like a number",
    "date_swapped": "date read the wrong way round",
    **dict.fromkeys(("wrong_link", "case_size", "label_says"), "label says one thing and the cell holds another"),
    "dead_input": "input nothing uses",
    "output_typed": "output typed in place of its formula",
    **dict.fromkeys(("output_empty", "output_unfed"), "output nothing feeds"),
    "hidden_sum": "hidden row or column in a sum",
    "other_file": "link to another file",
    "stale": "stale stored value",
    "circular": "circular reference",
    **dict.fromkeys(("check_fixed", "check_itself", "check_copy", "check_loose", "check_missed"), "check that can never fail"),
    "verdict_turned": "limit compared the wrong way round",
    **dict.fromkeys(("roll_open", "roll_misses", "roll_below_zero"), "balance that doesn't roll forward"),
    **dict.fromkeys(("case_unchanged", "case_direction", "case_better", "case_worse", "order"), "case that goes against its name"),
    **dict.fromkeys(("irr_average", "weights_sum", "stock_sum", "ratio_in_sum"), "figures that can't be added or averaged"),
    **dict.fromkeys(("terminal", "discounting"), "value worked out the wrong way"),
    "not_equal": "totals that have to be equal", "solved": "input solved from the answer"}


class Logic(Parts, More, Meaning, Sense, Beside, Sets):
    show = staticmethod(show)

    def __init__(self, book: Book):
        self.b, self.out, self._seen, self._based = book, [], set(), set()

    @property
    def asked(self) -> list:
        """The findings that are questions."""
        return [f for f in self.out if f["level"] == "question"]

    def say(self, rule: str, x, said: str, why: str, should: str, level: str | None = None, fix=None, kind: str | None = None) -> None:
        """Note a finding. `fix`: the formula ("=...") or the value that belongs in the cell x, or a whole fix for another cell."""
        where = x.where if isinstance(x, Cell) else str(x)
        if rule in ("odd_one", "odd_row") and any(n[1] == x.sheet and n[2] <= x.r <= n[4] and n[3] <= x.c <= n[5] for n in x.refs):
            rule, kind, said = "circular", None, f"Circular reference, {x.f[:60]} reads its own cell"      # a total that takes itself in is no slip of one cell to the reader
        if (rule, where) in self._seen:
            return
        self._seen.add((rule, where))
        name = self.b.called(x) if isinstance(x, Cell) else ""
        head = f"{where}, {name}" if name and name != where else where
        if fix is not None and not isinstance(fix, dict):
            fix = {"cell": where, "formula" if isinstance(fix, str) else "value": fix}
        self.out.append({"rule": rule, "kind": kind or KINDS.get(rule, ""), "level": level or LEVELS.get(rule, "fault"), "where": where, "said": said, "should": should, "why": why,
                         "message": f"{head}: {said}. {why}. {should}.", "fix": fix})

    def run(self) -> list:
        began, self.left = time.monotonic(), 0
        for fn in (self.odd_one, self.lists, self.wrong_period, self.sums, self.stock_sums, self.rolls, self.interest, self.cases, self.weights, self.order,
                   self.sizes, self.scales, self.signs, self.ratios, self.valuation, self.short_periods,
                   self.links, self.groups, self.pairs, self.text_numbers, self.variances, self.solved, self.dead, self.unread,
                   self.twins, self.ranges, self.empty_reads, self.compound, self.headings,
                   self.bases, self.balance_basis, self.dates, self.named_functions, self.noted_dates, self.missing_parts,
                   self.turned_signs, self.swapped_functions, self.same_slip_in_a_run, self.copies_the_line_above, self.second_year_typed, self.corners, self.one_year_adds_more, self.beside_unlike, self.ranges_beside, self.shares_too_large, self.points_slipped, self.parts_of_a_list, self.lines_in_one_sum, self.last_left_out,
                   self.total_without_its_line, self.uneven_ranges, self.another_year_in_it, self.same_choice_twice, self.links_beside, self.like_the_first, self.takes_nothing, self.ratio_apart, self.names_another_period,
                   self.hidden_sums, self.other_files, self.circles, self.stale, self.results):
            if time.monotonic() - began > SECONDS:                 # said by examine(): what was not compared is named, never passed over
                self.left += 1
                continue
            n = len(self.out)
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - one check that stumbles never hides the others
                from meshpool_harness.core.swallowed import swallowed
                swallowed(e, f"sheets.logic.{fn.__name__}")
                del self.out[n:]
        self._once()
        return self.out

    def _once(self) -> None:
        """One slip, one finding: a flipped sign is also "not worked out like the cells beside it", with the same repair in the same cell; and a figure
        typed over a formula needs its formula back, whatever unit it was typed in."""
        back = {f["where"] for f in self.out if f["rule"] == "typed" and (f["fix"] or {}).get("formula")}
        told, keep = set(), set()
        for f in sorted(self.out, key=lambda f: f["level"] == "question"):           # what is proved stands before what is asked
            same = (f["where"], repr(sorted(f["fix"].items()))) if f["fix"] else id(f)
            if same not in told and not (f["rule"] == "scale" and f["where"] in back):
                told.add(same)
                keep.add(id(f))
        idle, fed = {f["where"] for f in self.out if f["rule"] == "dead_input"}, set()
        if idle and len(self.out) > 1:                             # an input that the repair of another cell reads again is not a second slip
            at = {x.where: x for x in self.b.cells.values()}
            for f in self.out:
                x, new = at.get((f["fix"] or {}).get("cell")), (f["fix"] or {}).get("formula")
                if f["rule"] != "dead_input" and x is not None and new:
                    fed |= {self.b.cells[k].where for k in self._cells_of(new, x) if k in self.b.cells}
        wrong = {f["where"] for f in self.out if f["level"] != "question"}      # a cell that is proved wrong is not asked about as well
        self.out[:] = [f for f in self.out if id(f) in keep and not (f["rule"] == "dead_input" and f["where"] in fed) and not (f["level"] == "question" and f["where"] in wrong)]

    # ---------------------------------------------------------------------------------------------- rows along time
    def _tables(self, *of) -> list:
        return [t for t in self.b.tables if t.of in of]

    def _slots(self, x: Cell, along: int, down: bool) -> list:
        """Where each reference of a formula points, seen from its own year: by offset, by fixed cell, and by the target's own period."""
        out, own = [], self.b_period(x)
        for n in walk(x.tree):
            if n[0] != "r":
                continue
            a = (n[2], n[4]) if down else (n[3], n[5])
            cross = (n[3], n[5]) if down else (n[2], n[4])
            per = None
            y = self.b.cells.get(n[1:4]) if not n[7] else None
            if y is not None:
                p = self.b_period(y)
                per = p[1] - own[1] if p and own and p[0] == own[0] else None
            out.append(((n[1], cross, a[0] - along, a[1] - along), (n[1], cross, a), (n[1], cross, per) if per is not None else None,
                        (n[1], cross, a[0], a[1] - along), (n[1], cross, a[0] - along, a[1])))
        return out

    def b_period(self, x: Cell):
        for t, _, i in self.b.place.get(x.key, ()):
            if t.of == "period":
                return t.heads[i].period
        return None

    def _per_name(self, x: Cell) -> str:
        """What the row goes by: year, quarter, month, week or period."""
        for t, _, i in self.b.place.get(x.key, ()):
            if t.of == "period" and t.heads[i].period and t.heads[i].period[0] == "D":
                at = [h.period[1] for _, h in sorted(t.heads.items()) if h.period and h.period[0] == "D"]
                return {7: "week", 1: "day"}.get(min((b - a for a, b in zip(at, at[1:])), default=0), "period")
            if t.of == "period" and all(re.fullmatch(r"(?i)[sy] ?\d{1,2}", h.text or "") for h in t.heads.values() if h.period):
                return "row" if t.down else "column"               # S1, S2, S3: weeks to one, students to another
        return _PERIODS.get((self.b_period(x) or ("",))[0], "period")

    def odd_one(self) -> None:
        """One year of a row worked out in another way than the years around it, or typed over."""
        for t in self._tables("period"):
            self._ways: dict = {}
            steps = defaultdict(list)                              # four quarters and the year they add up to are two rows in one
            for i in t.order():
                if t.heads[i].period:
                    steps[t.heads[i].period[0]].append(i)
            for order in steps.values():
                self._odd_in(t, order)

    def _odd_in(self, t: Table, order: list) -> None:
        hits: list = []
        self._wrong: set = set()
        for ln in t.lines:
            self._wrong |= {h["x"].key for h in hits}
            fs = [(i, ln.cells[i]) for i in order if i in ln.cells and ln.cells[i].tree is not None]
            hits += self._row_slips(t, ln, self._forecast(fs, t.down), order) + self._typed(t, ln, order)
        tail = {i: t.heads[i].text.strip().rstrip("0123456789")[-1:] == t.heads[i].text.strip()[-1:] and t.heads[i].text.strip()[-1:] for i in order}
        if len(order) > 1 and tail[order[-1]] and not tail[order[-2]]:      # "Q3 FY27", then "Q4 FY27E": the forecast begins there
            hits = [h for h in hits if h["i"] != order[-1]]
        hits = [h for h in hits if h["of"] == "typed" or self._own_kind(t, h, order)]
        where = Counter((h["i"], h["of"]) for h in hits)
        for h in hits:
            if h["of"] == "typed" or where[h["i"], h["of"]] < max(3, len(t.lines) / 2):                # the whole table changes there: a new block, not a slip
                self.say("typed" if h["of"] == "typed" else "odd_one", h["x"], h["said"], h["why"], h["should"], h["level"], h["fix"], h["kind"])

    def _own_kind(self, t: Table, h: dict, order: list) -> bool:
        """False for a period that is worked out in its own way for a reason the sheet shows; a question where another line does the same in this period."""
        x, i = h["x"], h["i"]
        ln = next(ln for ln in t.lines if ln.cells.get(i) is x)
        way, at = _far(x), {j: k for k, j in enumerate(order)}
        again = [at[j] for j, y in ln.cells.items() if j in at and y.tree is not None and _far(y) == way]
        if len(again) >= 2 and min(q - p for p, q in zip(sorted(again), sorted(again)[1:])) >= 3 and len({q - p for p, q in zip(sorted(again), sorted(again)[1:])}) == 1:
            return False                                           # the first quarter of every year
        beside = [ln.cells[j] for j in order if j in ln.cells and j != i and ln.cells[j].tree is not None]
        def typed_in(z):
            return sum(n[0] == "n" for n in walk(z.tree))
        if beside and all(typed_in(x) < typed_in(y) and len(x.refs) > len(y.refs) for y in beside[:4]):
            return False                                           # an input with a name of its own stands where the other periods have a number in the formula
        if any(m is not ln and (y := m.cells.get(i)) is not None and y.tree is not None and _far(y) == way and any(z.tree is not None and _far(z) != way for j, z in m.cells.items() if j in at) for m in t.lines):
            h |= {"level": "question", "should": h["should"] + ("" if ", or say why" in h["should"] else ", or say why this period differs")}
        own = {y.key for y in ln.cells.values()}
        if x.refs and all(n[7] for n in x.refs) and {y.key for y in self.b.reads(x)} <= own:
            h |= {"level": "question", "fix": None, "should": "Say what is let go here"}     # =-SUM(B3:E3): what the row has built up
        return True

    def _row_slips(self, t: Table, ln: Line, fs: list, order: list) -> list:
        hits = [h for h in self._row_hits(t, ln, fs, order) if h["of"] == "typed" or not self._meant(ln, h["x"], order)]
        if hits:
            return hits
        run = [(i, ln.cells[i]) for i in order if i in ln.cells]
        before = {x.key: y for (_, y), (_, x) in zip(run, run[1:])}
        alone = lambda x: (y := before.get(x.key)) is not None and y.tree is not None and (not y.refs or x.tree is not None and self._adds(x, y))  # noqa: E731 - the one inspection of 2029 in a row of =0
        return [h for h in self._in_between(run, t.down, "period") if h["x"].key not in self._wrong and not alone(h["x"]) and not self._meant(ln, h["x"], order)]

    def _meant(self, ln: Line, x: Cell, order: list) -> bool:
        """The file itself says why this period differs: the name of the line or of an input that the formula reads names the period ("Rent review in 2028"),
        or the formula takes what is left, so that the balance ends at nought."""
        b, own = self.b, self.b_period(x)
        if own and own[0] == "Y" and any(own[1] in W.years(text) for text in (ln.label, *(b.name(y) for y in b.reads(x)[:12] if y.typed))):
            return True
        if x.tree is None or not x.num:
            return False
        parts = [z for z in b.reads(x)[:4] if z.num]
        if len(parts) == 1 and _same(abs(x.v), abs(parts[0].v)) and x.v:
            for z in b.readers(x.key):
                line = next((u for t, u, _ in b.place.get(z.key, ()) if t.of == "period"), None)
                if line is not None and z.num and abs(z.v) <= 1e-9 * abs(x.v) and parts[0].key in {q.key for q in b.reads(z)}:
                    later = [c for c in line.cells.values() if (self.b_period(c) or (0, 0)) > own] if own else []
                    if all(abs(c.v or 0) <= 1e-9 * abs(x.v) for c in later if c.num):
                        return True
        return False

    def _row_hits(self, t: Table, ln: Line, fs: list, order: list) -> list:
        if len(fs) == 2:
            return self._pair(t, ln, fs, order)
        hits = self._slip_in_row(ln, fs, t.down) or self._odd(ln, fs, order, t.down) if len(fs) > 2 else []
        if hits or len(fs) < 3 or self._one_out(fs, t.down) or self._matches(fs[0][1], fs[0][0], fs[1][1], fs[1][0], t.down):
            return hits
        return self._pair(t, ln, fs[1:], order) if len(fs) == 3 else self._slip_in_row(ln, fs[1:], t.down) or (self._odd(ln, fs[1:], order, t.down) if len(fs) > 4 else [])      # the first period starts the row in its own way

    def _form_of(self, x: Cell) -> str:
        return _shape(x.tree)

    def _adds(self, x: Cell, y: Cell | None) -> bool:
        """The formula of the year before, and something more that comes from cells: an item of that year, not a typed plug."""
        if y is None or y.tree is None:
            return False
        a, c = terms(x.tree), terms(y.tree)
        if sum(n[0] == "n" for _, n in a) > sum(n[0] == "n" for _, n in c):
            return False
        return len(a) > len(c) and Counter(_shape(n) + str(s) for s, n in c) <= Counter(_shape(n) + str(s) for s, n in a)

    def _odd(self, ln: Line, fs: list, order: list, down: bool) -> list:
        shapes = {i: self._way(x, i, down)[0] for i, x in fs}
        top, n = Counter(shapes.values()).most_common(1)[0]
        odd = [(i, x) for i, x in fs if shapes[i] != top]
        near = {i: (order[k - 1] if k else None, order[k + 1] if k + 1 < len(order) else None) for k, i in enumerate(order)}
        out = []
        if len(odd) == 1 and n >= 2:
            i, x = odd[0]
            a, b = near[i]
            before = ln.cells.get(a)
            if self._adds(x, before) or before is not None and before.tree is not None and not before.refs:
                return out                                         # the sale at the end, or the one inspection of 2029 in a row of =0
            if a in shapes and shapes[a] == top and ((b in shapes and shapes[b] == top) or (b is None and (n >= 3 or {m[1] for m in walk(x.tree) if m[0] == "f"} != {m[1] for m in walk(ln.cells[a].tree) if m[0] == "f"}))):
                y = ln.cells[a]
                plug = _plugged(x, y)
                per = self._per_name(x)
                hit = _hit(x, i, y, f"Use the same formula in every {per}, or show the one-off on a line of its own", copied(x, y, _third(fs, x, y, shapes)), "figure typed into the formula" if plug else "formula unlike the rest of its row", per=per)
                if b is None and n == 2:
                    hit["level"] = "question"                      # two years are few to say what the row does
                if b is None and x.v == 0 and y.v and ln.kind in ("nwc", "debt", "asset", "") and any(m == ("n", 0.0) for m in walk(x.tree)):
                    hit |= {"level": "question", "kind": "formula unlike the rest of its row", "should": f"Say that it is let go in the last {per}, or use the same formula as before"}
                out.append(hit)
            return out
        if odd or n < 3:
            return out
        slots = {i: self._way(x, i, down)[1] for i, x in fs}
        for k in range(min(map(len, slots.values()))):
            best = None
            for mode in range(5):
                c = Counter(s[k][mode] for s in slots.values() if s[k][mode] is not None)
                if c and (best is None or c.most_common(1)[0][1] > best[1]):
                    best = (mode, c.most_common(1)[0][1], c.most_common(1)[0][0])
            off = [i for i in slots if slots[i][k][best[0]] != best[2]]
            if len(off) == 1 and best[1] == len(fs) - 1:
                i, first = off[0], off[0] == fs[0][0]
                a = near[i][1 if first else 0]
                if a not in slots or first and not (len(fs) >= 4 and self._longer(ln.cells[i], ln.cells[a], down)):
                    continue
                x, y = ln.cells[i], ln.cells[a]
                p, q = slots[i][k][1], slots[a][k][1]
                kind = "range too short or too long" if p[1][0] != p[1][1] or q[1][0] != q[1][1] or p[2][0] != p[2][1] or q[2][0] != q[2][1] else "wrong period" if p[:2] == q[:2] else None
                per = self._per_name(x)
                out.append(_hit(x, i, y, f"Copy the formula of the {per} {'after it back' if first else 'before across'}", copied(x, y, _third(fs, x, y, shapes)), kind, ", so the reference slipped", per))
                break
        return out

    def _longer(self, x: Cell, y: Cell, down: bool) -> bool:
        """The first cell of the row adds up the range of the next one and more lines above or below it."""
        p, q = ([n for _, n in self._spans(z)] for z in (x, y))
        if len(p) != 1 or len(q) != 1 or p[0][1] != q[0][1]:
            return False
        k, off = (3, y.c - x.c) if not down else (2, y.r - x.r)    # along the periods both must move by one cell
        a, c = (p[0][2], p[0][4]) if not down else (p[0][3], p[0][5]), (q[0][2], q[0][4]) if not down else (q[0][3], q[0][5])
        return p[0][k] + off == q[0][k] and p[0][k + 2] + off == q[0][k + 2] and a != c and a[0] <= c[0] and a[1] >= c[1]

    def wrong_period(self) -> None:
        """A row whose figures come from another year than its own heading."""
        for t in self._tables("period"):
            for ln in t.lines:
                if W.lagged(ln.label) or W.lagged(ln.section):
                    continue
                shift, first = [], None
                for i in t.order():
                    x, h = ln.cells.get(i), t.heads[i]
                    if x is None or x.tree is None or h.period is None:
                        continue
                    ds = set()
                    for y in (y for n in x.refs if not n[7] for y in self.b.inside(n) if y.sheet != x.sheet or x.link):
                        for u, _, j in self.b.place.get(y.key, ()):
                            p = u.heads[j].period
                            if u.of == "period" and p and p[0] == h.period[0] and u is not t:
                                if h.period in {v.period for v in u.heads.values()} or p[1] == h.period[1]:
                                    ds.add(p[1] - h.period[1])
                    if len(ds) == 1:
                        shift.append(ds.pop())
                        first = first or (x if shift[-1] else None)
                if len(shift) >= 2 and len(set(shift)) == 1 and shift[0] and first is not None and (first.link or ln.kind in FLOWS - {"interest"}):
                    src = self.b.reads(first)[0]
                    self.say("wrong_period", first, f"it reads {src.where}, the figure of {self.b.named(src)[2].text if self.b.named(src)[2] else 'another period'}",
                             f"Every figure of this row is {abs(shift[0])} period(s) {'late' if shift[0] < 0 else 'early'} against its heading",
                             "Link each column to the same period")

    # ---------------------------------------------------------------------------------------------- sums
    def _spans(self, x: Cell) -> list:
        """(function, range) for the ranges a formula adds up, averages or discounts."""
        out = []
        for n in walk(x.tree):
            if n[0] == "f" and n[1] in ("SUM", "AVERAGE", "MIN", "MAX", "NPV", "IRR", "MEDIAN"):
                out += [(n[1], a) for a in n[2] if a[0] == "r" and a[7]]
        return out

    def sums(self) -> None:
        b = self.b
        self._partial: dict = Counter()
        todo = []
        for x in b.formulas:
            if x.tree is None:
                continue
            self._added_twice(x)
            for fn, n in self._spans(x):
                if n[2] == n[4] or n[3] == n[5]:
                    todo.append((x, fn, n))
                    self._partial[n[1:6]] += 1
                if n[2] != n[4] and n[3] == n[5] == x.c and n[1] == x.sheet and fn == "SUM":
                    self._rows_missed(x, n)
        spans = defaultdict(lambda: defaultdict(Counter))          # (sheet, across) -> the row or column it runs along -> (its first, its last cell) -> how many
        for x, _, n in todo:
            across = n[2] == n[4]
            spans[n[1], across][n[2] if across else n[3]][(n[3], n[5]) if across else (n[2], n[4])] += 1
        self._ends_of: dict = {}
        for x, fn, n in todo:
            self._years_missed(x, fn, n, spans)
        for t in self._tables("text", "case", "period"):
            self._columns_missed(t)
        for t in self._tables("period"):
            self._quarters_missed(t)
        self._rows_not_added()
        self._lists_missed(todo)

    def _added_twice(self, x: Cell) -> None:
        """=D2+D3+D4+D3, or a range and a cell of it."""
        ts = [(s, n) for s, n in terms(x.tree) if n[0] == "r" or n[0] == "f" and n[1] == "SUM"]
        if len(ts) < 2 or len(ts) != len(terms(x.tree)):
            return
        seen: dict = {}
        for s, n in ts:
            for a in [n] if n[0] == "r" else [a for a in n[2] if a[0] == "r"]:
                for y in self.b.inside(a):
                    if (y.key, s) in seen and y.v and len(ts) + len(seen) >= 4:
                        last = next((m for m in walk(x.tree) if m[0] == "o" and m[1] in "+-" and m[3] is n), None)
                        self.say("sum_twice", x, f"{x.f[:60]} counts {self.b.called(y)} in {y.at} twice", f"{show(y.v, y)} is in the sum two times", "Count it once",
                                 fix=rebuilt(x, last, last[2]) if last is not None and n[0] == "r" and not n[7] else None)
                        return
                    seen[y.key, s] = a

    def _belongs(self, y: Cell, x: Cell, like: list) -> str:
        """Why a figure beside the lines of a total is one of them: "share" when the file gives it as a share of that total, "read" when nothing reads it
        that doesn't read the other lines in the same way, "" when something else is done with it, as with the sales above a list of costs."""
        b = self.b
        def readers(z):
            return [q for q in b.readers(z.key) if q.key != x.key and q.tree is not None]
        for q in readers(y):
            for n in walk(q.tree):
                if n[0] == "o" and n[1] == "/" and n[2][0] == n[3][0] == "r" and n[2][1:4] == y.key and n[3][1:4] == x.key:
                    return "share"
        def ways(z):
            return {(q.sheet, q.c if q.sheet != x.sheet or q.c != z.c else (q.r if q.r > x.r else "in"), _shape(q.tree)) for q in readers(z)}
        return "read" if ways(y) <= set().union(*(ways(z) for z in like)) else ""

    def _lists_missed(self, todo: list) -> None:
        """The average, the median, the lowest or the highest of a list, or its total on another sheet, that leaves out a line."""
        b = self.b
        down = [(x, fn, n) for x, fn, n in todo if n[2] != n[4] and n[3] == n[5]]
        by = defaultdict(list)
        for x, fn, n in down:
            by[n[1], x.sheet].append((x, fn, n))
        told = {f["where"] for f in self.out}
        for xs in by.values():
            for x, fn, n in xs:
                away = fn == "SUM" and n[1] != x.sheet and n[4] - n[2] >= 3      # a total on another sheet than its list
                if not (fn in _STATS or away) or x.where in told or W._has(b.name(x), _SOME + _WITHOUT) or any(t.of == "period" and t.down for y in b.inside(n)[:1] for t, _, _ in b.place.get(y.key, ())):
                    continue
                own = n[2], n[4]
                near = Counter((m[2], m[4]) for z, g, m in xs if z is not x and (z.c == x.c and m[3] == n[3] and abs(z.r - x.r) <= 8 or z.r == x.r and m[3] - z.c == n[3] - x.c) and max(m[2], n[2]) <= min(m[4], n[4]))
                (best, k) = near.most_common(1)[0] if near else (own, 0)
                rows = b.by_sheet[n[1]]
                def cell(r):
                    y = rows.get(r, {}).get(n[3])
                    return y if y is not None and y.num and not is_check(y) and y.key != x.key else None
                if away:
                    k = 0
                if k and own != best and near[own] < k and best[0] <= own[0] and own[1] <= best[1]:
                    left = [y for r in range(best[0], best[1] + 1) if not own[0] <= r <= own[1] for y in [cell(r)] if y is not None]
                    if left:
                        self.say("sum_period", x, f"{x.f[:60]} leaves out {b.called(left[0])} in {left[0].at}", f"The figures beside it take rows {best[0]} to {best[1]}", f"Take rows {best[0]} to {best[1]}",
                                 level=None if k >= 2 else "question", fix=swapped(x, n, best[0], n[3], best[1], n[3]))
                    continue
                if k:
                    continue
                first, last = cell(n[2]), cell(n[4])
                for r, edge, span in ((n[4] + 1, last, (n[2], n[4] + 1)), (n[2] - 1, first, (n[2] - 1, n[4]))):
                    y = cell(r)
                    if y is None or edge is None or r in b.head_rows[n[1]] or i_kind(y) != i_kind(edge) or not y.v or W.total(b.name(y)) or W._has(b.name(y), _STATISTIC) or not b.name(y) or cell(r + (1 if r > n[4] else -1)) is not None:
                        continue
                    a, c = ({q for q, z in rows[k_].items() if z.num and z.r == k_} for k_ in (r, edge.r))
                    if a == c and b.unit(y) == b.unit(edge) and b.kind(y) == b.kind(edge) and self._belongs(y, x, [edge]):
                        self.say("sum_period", x, f"{x.f[:60]} stops at row {n[4]}" if r > n[4] else f"{x.f[:60]} starts at row {n[2]}", f"{b.called(y)} in {y.at} stands in the same list and is left out",
                                 f"Take rows {span[0]} to {span[1]}, or say in the label why it stays out", level="question", fix=swapped(x, n, span[0], n[3], span[1], n[3]))
                        break

    def _quarters_missed(self, t: Table) -> None:
        """A year beside its quarters or months that doesn't add up all of them."""
        for i, h in t.heads.items():
            if not h.period or h.period[0] != "Y":
                continue
            inside = [j for j, g in t.heads.items() if g.period and h.period[1] == {"Q": lambda n: (n - 1) // 4, "M": lambda n: (n - 1) // 12, "D": _year_of}.get(g.period[0], lambda n: None)(g.period[1])]
            took = {}
            for ln in t.lines:
                x = ln.cells.get(i)
                spans = [n for _, n in terms(x.tree) if n[0] == "r" and n[7]] if x is not None and x.tree is not None and x.tree[0] == "f" and x.tree[1] == "SUM" else []
                if len(spans) == 1 and {y.key for y in self.b.inside(spans[0])} <= {ln.cells[j].key for j in inside if j in ln.cells}:
                    took[ln.i] = ln, x, spans[0], {j for j in inside if j in ln.cells and spans[0][2] <= ln.cells[j].r <= spans[0][4] and spans[0][3] <= ln.cells[j].c <= spans[0][5]}
            whole = sum(len(js) == len(inside) for *_, js in took.values())
            for ln, x, n, js in took.values():
                left = [j for j in inside if j not in js and j in ln.cells and ln.cells[j].v]
                if left and len(js) >= 2 and (whole or len(inside) == 4 and len(took) == 1):
                    a, c = min(inside), max(inside)
                    self.say("sum_period", x, f"{x.f[:60]} leaves out {t.heads[left[0]].text}", f"It stands under {h.text}, and {show(ln.cells[left[0]].v)} is missing",
                             f"Take {_span(ln, sorted(inside))}", fix=swapped(x, n, a, n[3], c, n[5]) if t.down else swapped(x, n, n[2], a, n[4], c))

    def _years_missed(self, x: Cell, fn: str, n: tuple, spans: dict) -> None:
        b = self.b
        cells = list(islice((y for y in b.inside(n) if y.num), 2))
        if len(cells) < 2:
            return
        across = n[2] == n[4]
        for t, ln, _ in b.place.get(cells[0].key, ()):
            if t.of != "period" or t.down == across:
                continue
            order = [i for i in t.order() if t.heads[i].period and i in ln.cells]
            lo, hi = (n[3], n[5]) if across else (n[2], n[4])
            def over(first, last):
                return swapped(x, n, n[2], first, n[4], last) if across else swapped(x, n, first, n[3], last, n[5])
            used, left = [i for i in order if lo <= i <= hi], [i for i in order if not lo <= i <= hi]
            if not left or len(used) < 2 or x.key in {c.key for c in ln.cells.values()}:
                return
            label = b.name(x) + " " + (b.named(x)[2].text if b.named(x)[2] is not None and not b.named(x)[2].period else "")
            ys = [y for y in W.years(label)]
            if len(ys) >= 2 and t.heads[order[0]].period[0] == "Y":
                want = [i for i in order if min(ys) <= t.heads[i].period[1] <= max(ys)]
                if want and want != used:
                    miss = [t.heads[i].text for i in want if i not in used]
                    self.say("sum_period", x, f"{x.f[:60]} covers {t.heads[used[0]].text} to {t.heads[used[-1]].text}",
                             f"Its name says {min(ys)} to {max(ys)}" + (f", so {', '.join(miss)} is left out" if miss else ""), f"Take {_span(ln, want)}", fix=over(want[0], want[-1]))
                return
            if any(ch.isdigit() for ch in label) or any(p in W.norm(label) for p in _SOME):
                return
            apart = {y.key for m in x.refs if m != n for y in b.inside(m)[:60]}
            if any(ln.cells[i].key in apart for i in left) or fn == "AVERAGE" and (W.closing(label) or W.closing(ln.label)):
                return                                             # =B7+NPV(r,C7:L7): the first one is taken by itself; an average of balances is balance_averaged's to say
            if self._moves_along(x, n) or any(u.of == "period" and sum(1 for c in l2.cells.values() if c.tree is not None and _shape(c.tree) == _shape(x.tree)) >= 2 for u, l2, _ in b.place.get(x.key, ())):
                return                                             # a running total, the last twelve months, each year of its own months
            after = [i for i in left if i > hi]
            before = [i for i in left if i < lo]
            ends = self._other_ends(t, ln, across, spans[n[1], across], (n[2] if across else n[3], (lo, hi)))
            if after and i_kind(ln.cells[after[0]]) == i_kind(ln.cells[used[-1]]) and W.actual(t.heads[used[-1]].text) == W.actual(t.heads[after[0]].text) \
                    and W.budget(t.heads[used[-1]].text) == W.budget(t.heads[after[0]].text):
                wider, equal = sum(k for e, k in ends.items() if e[1] >= after[-1]), sum(k for e, k in ends.items() if e[1] == hi)
                if equal >= max(1, wider) and not (fn in ("IRR", "NPV") and len(after) == 1 and ln.cells[after[0]].v) or not (wider or (len(after) == 1 and len(used) >= 2 and (W.total(label) or fn in ("NPV", "IRR") or W.kind(label) == ln.kind or fn in _STATS and W.tokens(label) & W.tokens(ln.label)) or fn in _STATS and self._speaks_of(label, ln) or fn in ("IRR", "NPV") and len(after) == 1)):
                    return
                self.say("sum_period", x, f"{x.f[:60]} stops at {t.heads[used[-1]].text}", f"The row runs to {t.heads[after[-1]].text} ({show(ln.cells[after[0]].v)} left out)",
                         f"Take {_span(ln, [i for i in order if i >= lo])}", fix=over(lo, after[-1]))
            elif before and fn in _STATS and self._speaks_of(label, ln) and not any(e[0] == lo for e in ends) and all(ln.cells[i].num and (ln.cells[i].tree is not None) == (ln.cells[lo].tree is not None) and ln.cells[i].v for i in before) \
                    and i_kind(ln.cells[before[0]]) == i_kind(ln.cells[lo]):
                self.say("sum_period", x, f"{x.f[:60]} starts at {t.heads[used[0]].text}", f"The row starts at {t.heads[before[0]].text} ({show(ln.cells[before[0]].v, ln.cells[before[0]])} left out), and the name doesn't say so",
                         f"Take {_span(ln, [i for i in order if i <= hi])}", level="question", fix=over(before[0], hi))
            elif before and sum(k for e, k in ends.items() if e[0] <= before[0]) >= 2 and not any(e[0] == lo for e in ends):
                self.say("sum_period", x, f"{x.f[:60]} starts at {t.heads[used[0]].text}", f"The other totals of this table start at {t.heads[before[0]].text}",
                         f"Take {_span(ln, [i for i in order if i <= hi])}", fix=over(before[0], hi))
            return

    def _moves_along(self, x: Cell, n: tuple) -> bool:
        """A cell next to it takes another part of the same line: SUM($C$4:D4), then SUM($C$4:E4), whatever the formula makes of it."""
        for dr, dc in ((0, 1), (0, -1), (1, 0), (-1, 0)):
            y = self.b.cells.get((x.sheet, x.r + dr, x.c + dc))
            for m in y.refs if y is not None and y.tree is not None else ():
                if m[7] and m[1] == n[1] and (n[2] == n[4] == m[2] == m[4] and m[5] != n[5] or n[3] == n[5] == m[3] == m[5] and m[4] != n[4]):
                    return True
        return False

    def _speaks_of(self, label: str, ln: Line) -> bool:
        """"Lowest closing cash" speaks of the whole row Closing cash."""
        return bool(W.tokens(ln.label)) and W.tokens(ln.label) <= W.tokens(label)

    def _other_ends(self, t: Table, ln: Line, across: bool, spans: dict, own: tuple) -> dict:
        """{(first, last cell): how many} of the other ranges that run along a line of this table and touch the periods of the line."""
        key = id(t), across, frozenset(ln.cells)                   # most lines of a table fill the same periods
        if key not in self._ends_of:
            self._ends_of[key] = sum((Counter({e: k for e, k in spans[at].items() if e[0] in ln.cells or e[1] in ln.cells}) for at in {m.i for m in t.lines} if at in spans), Counter())
        at, e = own
        ends = self._ends_of[key]
        if e in ends and any(m.i == at for m in t.lines):          # without the range itself
            ends = Counter(ends)
            ends[e] -= 1
            ends = +ends
        return ends

    def _plain(self, y: Cell) -> bool:
        """An amount that can stand in a sum. "Price" in a list of uses is one; "Price per unit" is not."""
        k = self.b.kind(y)
        return y.num and not self.b.is_ratio(y) and k not in ("days", "volume", "shares", "fx") and not (k == "price" and W._has(self.b.name(y), _EACH)) and self.b.unit(y)[0] not in ("days", "count") and not any(p in W.norm(self.b.name(y)) for p in _MEMO)

    def _fee(self, y: Cell) -> bool:
        """A line that is a share of another one, that costs money by its name, and that nothing reads: "Fees" =C5*2% in a list of uses."""
        return not self.b.is_read(y.key) and W._has(self.b.name(y), _FEES) and not W._has(self.b.name(y), _WITHOUT) and y.tree is not None and any(n[0] == "o" and n[1] == "*" for n in walk(y.tree))

    def _rows_missed(self, x: Cell, n: tuple) -> None:
        """A total whose range stops short of a row, or that counts a subtotal and its parts."""
        b, sh, c = self.b, x.sheet, x.c
        rows = b.by_sheet[sh]
        inside = [rows[r][c] for r in range(n[2], n[4] + 1) if r in rows and c in rows[r] and rows[r][c].num]
        if len(inside) < 2 or x.key in {y.key for y in inside}:
            return
        keys = {y.key for y in inside}
        def fits(y):                                               # a line that is worked out by the formula of all the others is one of them, whatever its unit says
            return self._plain(y) or y.tree is not None and not b.is_ratio(y) and all(z.tree is not None and _far(z) == _far(y) for z in inside if z is not y)
        pure = x.tree[0] == "f" and x.tree[1] == "SUM"
        if pure or all(s > 0 and (m[0] == "r" or m[0] == "f" and m[1] == "SUM") for s, m in terms(x.tree)):
            for y in inside:
                if y.tree is not None and not any(m[0] == "f" and m[1] == "SUBTOTAL" for m in walk(y.tree)):
                    parts = [z for s, m in terms(y.tree) if s > 0 and m[0] == "r" for z in b.inside(m)]
                    if not pure and parts and len({z.r for z in parts}) == 1 and parts[0].r == y.r and parts[0].tree is not None and W.total(b.name(y)):
                        parts = [b.cells[z.sheet, z.r, c] for s, m in terms(parts[0].tree) if s > 0 and m[0] == "r" for z in b.inside(m) if (z.sheet, z.r, c) in b.cells]      # the year adds its months, and each month adds the lines
                    if len(parts) >= 2 and all(z.key in keys for z in parts) and any(z.num and z.v for z in parts):
                        self.say("sum_twice", x, f"{x.f[:60]} adds {b.called(y)} in {y.at} and also the rows that make it up", f"{show(y.v, y)} is counted twice",
                                 "Add either the parts or the subtotals")
                        return
        read = {z.key for z in b.reads(x)}
        if x.r > n[4] and x.r - n[4] <= 4:
            gap = [rows[r][c] for r in range(n[4] + 1, x.r) if r in rows and c in rows[r] and rows[r][c].num]
            if gap and gap[0].r == n[4] + 1 and all(fits(y) and y.key not in read and (not ({z.key for z in b.reads(y)} & keys) or self._fee(y)) for y in gap) \
                    and all(fits(y) for y in inside):
                y = gap[0]
                others = sum(1 for z in b.readers(y.key) if z.sheet == sh and z.c == c and z.r > x.r and x.key in {q.key for q in b.reads(z)})
                like, unlike = self._totals_beside(x, n, 4, y.r)
                named = {w for w in W.tokens(b.name(x)) if not W.total(w)}
                # a sale or a closure with a figure in one period and noughts in the others, which stand there to be added up, and no formula reads the line
                line = [z for z in rows[y.r].values() if z.r == y.r and z.num]
                lost = unlike and named and not like and pure and sum(z.v == 0 for z in line) >= 2 and sum(z.v != 0 for z in line) == 1 and not any(b.is_read(z.key) for z in line)
                if not others and y.v and (W.total(b.name(x)) or pure) and not self._said_apart(x, y) and (like or lost or not (unlike and named)):
                    # the totals beside it take the line, or it is the plain total of one list; else the name may say why the line stays out
                    sure = not b.beside(x) and (like > unlike or not like and not unlike and not named and not {z.key for z in b.reads(y)} & keys)
                    self.say("sum_row", x, f"{x.f[:60]} stops above {b.called(y)} in {y.at}", f"The totals beside it take it, and {show(y.v, y)} is missing here" if like > unlike else f"{show(y.v, y)} is left out of the total",
                             f"Take the range down to {gap[-1].at}" + ("" if sure else ", or say why it stays out"), level="fault" if sure else "question", fix=swapped(x, n, n[2], c, gap[-1].r, c))
                    return
        y = rows.get(n[2] - 1, {}).get(c)
        if x.r <= n[4] or x.r - n[4] > 4 or y is None or y.key in read or not y.v or not all(fits(z) for z in (y, *inside)) or i_kind(y) != i_kind(inside[0]) or W.total(b.name(y)) or W.opening(b.name(y)) \
                or W.period(y.v) or not b.row_name(*y.key)[0] or not pure or self._said_apart(x, y) or {z.key for z in b.reads(y)} & keys:
            return
        like, unlike = self._totals_beside(x, n, 2, y.r)
        dated = any(t.of == "period" and not t.down for t, _, _ in b.place.get(x.key, ()))
        first = n[2] - 2 in b.head_rows[sh] or not any(q.num or q.tree is not None for q in rows.get(n[2] - 2, {}).values())
        if like > unlike:
            why, level = f"The totals beside it start at row {y.r}, and {show(y.v, y)} is missing here", "fault" if like >= 2 else "question"
        elif not like and self._belongs(y, x, inside) == "share":
            why, level = f"{show(y.v, y)} is left out, and the file gives it as a share of this total", "fault"
        elif not like and not dated and first and len(inside) >= 2 and all(z.typed == y.typed and z.v * y.v >= 0 for z in inside):
            why, level = f"{y.at} is the first line of the list, and {show(y.v, y)} is left out", "question" if {w for w in W.tokens(b.name(x)) if not W.total(w)} or not W.total(b.name(x)) else "fault"
        else:
            return                                                 # every period starts there: visitors above the takings are no part of them
        self.say("sum_row", x, f"{x.f[:60]} starts below {b.called(y)} in {y.at}", why, f"Start the range at {y.at}" + ("" if level == "fault" else ", or say why it stays out"), level=level, fix=swapped(x, n, y.r, c, n[4], c))

    def _totals_beside(self, x: Cell, n: tuple, end: int, row: int) -> tuple:
        """(how many sums in the row of a total reach as far as `row`, how many stop where it does); `end` 2: at the top, 4: at the bottom."""
        got = [m[end] for q in self.b.by_sheet[x.sheet].get(x.r, {}).values() if q.tree is not None and q.key != x.key for fn, m in self._spans(q) if fn == "SUM" and m[1] == x.sheet and m[3] == m[5] == q.c and m[6 - end] == n[6 - end]]
        return sum(k <= row if end == 2 else k >= row for k in got), sum(k == n[end] for k in got)

    def _said_apart(self, x: Cell, y: Cell) -> bool:
        """The name of a total, or a note beside it, says that something stays out."""
        return bool(W._has(f"{self.b.name(x)} | {self.b.beside(x)} | {self.b.beside(y)}", _WITHOUT))

    def _columns_missed(self, t: Table) -> None:
        """A total across entities, segments or loans that stops before the last of them."""
        if t.down:
            return
        for ln in t.lines:
            for i, x in ln.cells.items():
                h = t.heads[i]
                if x.tree is None or h.period or not (W.total(h.text) or any(p in W.norm(h.text) for p in _GROUP)):
                    continue
                parts = [n for s, n in terms(x.tree) if s > 0 and n[0] == "r" and n[1] == x.sheet and n[2] == n[4] == x.r]
                if not parts or len(parts) != len(terms(x.tree)):
                    continue
                cols = {c for n in parts for c in range(n[3], n[5] + 1)}
                if len(cols) < 2 or x.c in cols or max(cols) > x.c:
                    continue
                left = [c for c in range(min(cols), x.c) if c not in cols and c in ln.cells and c in t.heads]
                left = [c for c in left if not W.total(t.heads[c].text) and not any(p in W.norm(t.heads[c].text) for p in _MEMO + _GROUP) and self._plain(ln.cells[c])
                        and ln.cells[c].v and bool(t.heads[c].period) == any(t.heads[k].period for k in cols if k in t.heads) and not W.unit(t.heads[c].text)]
                if len(left) == 1 and not (set(k for k in cols) & {y.c for y in self.b.reads(ln.cells[left[0]]) if y.r == x.r}):
                    self.say("sum_column", x, f"{x.f[:60]} leaves out {t.heads[left[0]].text} in {ln.cells[left[0]].at}",
                             f"{show(ln.cells[left[0]].v)} is missing from the total", "Add every column of the group", fix=f"{x.f}+{ln.cells[left[0]].at}")

    def _rows_not_added(self) -> None:
        """A total written as =B3+B4+B6 that skips B5, which nothing else reads."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or not W.total(b.name(x)):
                continue
            ts = terms(x.tree)
            rows = [n[2] for s, n in ts if n[0] == "r" and not n[7] and n[1] == x.sheet and n[3] == x.c]
            if len(ts) < 2 or len(rows) != len(ts) or len({s for s, _ in ts}) != 1 or x.r <= max(rows):
                continue
            for r in range(min(rows) + 1, x.r):
                y = b.by_sheet[x.sheet].get(r, {}).get(x.c)
                if r in rows or y is None or not self._plain(y) or not y.v or W.total(b.name(y)):
                    continue
                of = self._belongs(y, x, [z for q in rows for z in [b.by_sheet[x.sheet].get(q, {}).get(x.c)] if z is not None]) if b.is_read(y.key) else "alone"
                if not of:
                    continue
                if (not {z.key for z in b.reads(y)} & {(x.sheet, q, x.c) for q in rows} or self._fee(y)) and sorted(rows + [r]) == list(range(min(rows), max(rows + [r]) + 1)) and x.r - max(rows + [r]) <= 1:
                    self.say("sum_row", x, f"{x.f[:60]} skips {b.called(y)} in {y.at}", f"{show(y.v, y)} is in no total", f"Add {y.at}, or say why it stays out", level="question" if of == "read" else None, fix=f"{x.f}{'+' if ts[0][0] > 0 else '-'}{y.at}")
                    break

    def stock_sums(self) -> None:
        """Balances or ratios of several periods added up."""
        for x in self.b.formulas:
            t = x.tree
            if t is None or t[0] != "f" or t[1] != "SUM" or len(t[2]) != 1 or t[2][0][0] != "r":
                continue
            cells = self.b.inside(t[2][0])
            spot = next(((u, ln) for u, ln, _ in self.b.place.get(cells[0].key, ()) if u.of == "period"), None) if len(cells) >= 3 else None
            if spot is None or not all(c.key in {k.key for k in spot[1].cells.values()} for c in cells) or is_check(x):
                continue
            ln = spot[1]
            ratio = ln.kind in ("dscr", "icr", "leverage", "ltv", "margin", "growth", "irr", "moic", "rate", "multiple", "tax_rate") and all(map(self.b.is_ratio, cells))
            if ratio or (ln.kind not in FLOWS and ln.kind != "interest_income" and (W.opening(ln.label) or W.closing(ln.label)) and not W.total(ln.label) and self._balance(ln)):
                self.say("stock_sum", x, f"{x.f[:60]} adds up {'a ratio' if ratio else 'a balance'} over {len(cells)} periods",
                         f"{ln.label[:40]} is {'a rate, not an amount' if ratio else 'what stands at one date'}, so the sum means nothing",
                         "Work it out from the totals" if ratio else "Show the first opening or the last closing balance")

    def _balance(self, ln: Line) -> bool:
        """What stands at one date: an amount called a balance, or a line that takes over what stood there a period before. Closing days, opening hours and
        shops opened are counts of a period."""
        return ln.kind in _STANDS or bool(W._has(ln.label, _BALANCES)) or any(self._side(y) for y in ln.list()[:2])

    # ---------------------------------------------------------------------------------------------- balances
    def _rolls(self) -> list:
        """(table, subject, opening line, lines between, closing line) for each opening, movement and closing block."""
        if hasattr(self, "_roll"):
            return self._roll
        out = []
        for t in self._tables("period"):
            for k, o in enumerate(t.lines):
                if not W.opening(o.label) or self.b.is_ratio(o.list()[0]) or o.kind in FLOWS or o.kind in ("interest_income", "invested"):
                    continue
                for m in range(k + 1, min(k + 16, len(t.lines))):
                    c = t.lines[m]
                    if W.opening(c.label):
                        break
                    if W.closing(c.label) and not (W._has(c.label, _PAID) and m + 1 < len(t.lines) and any(W.closing(q.label) for q in t.lines[m + 1:m + 4])) and not self._strangers(o.label, c.label) and not self.b.is_ratio(c.list()[0]) and (not o.kind or not c.kind or o.kind == c.kind):
                        mid = t.lines[k + 1:m]
                        what = o.kind or c.kind or W.kind(o.section) or W.kind(o.label + " " + t.sheet)
                        if what not in _ROLL_UP:
                            ks = {ln.kind for ln in mid}
                            what = "debt" if ks & {"repayment", "drawdown"} and not ks & {"revenue", "cost"} else "asset" if "da" in ks else ""
                        out.append((t, what, o, mid, c))
                        break
        self._roll = out
        return out

    @staticmethod
    def _strangers(a: str, c: str) -> bool:
        """Opening shares and closing cash: two balances of different things."""
        plain = {w for p in W._OPENING + W._CLOSING for w in p.split()} | {"balance", "position", "period", "رصيد", "المدة", "solde"}
        u, v = W.tokens(a) - plain, W.tokens(c) - plain
        return bool(u and v) and not u & v and not (W.kind(a) and W.kind(a) == W.kind(c))

    def rolls(self) -> None:
        b = self.b
        for t, what, o, mid, c in self._rolls():
            order = [i for i in t.order() if t.heads[i].period]
            steps = defaultdict(list)                              # a year beside its months opens where its first month opened: each is compared with its own kind
            for i in order:
                steps[t.heads[i].period[0]].append(i)
            pairs = [(i, j) for some in steps.values() for i, j in zip(some, some[1:]) if i in c.cells and j in o.cells and t.heads[j].period[1] == t.heads[i].period[1] + 1]
            gaps = [(i, j) for i, j in pairs if not _same(c.cells[i].v, o.cells[j].v, 5e-3 if o.cells[j].typed else 1e-4)]
            chained = any(o.cells[j].link is not None and o.cells[j].link[1:4] == c.cells[i].key for i, j in pairs)      # else a line called "Openings" can count shops
            if gaps and chained and len(gaps) < len(pairs) and all(o.cells[j].key in {y.key for y in b.reads(c.cells[j])} for _, j in gaps if j in c.cells):
                i, j = gaps[0]
                x, y = o.cells[j], c.cells[i]
                if x.tree is None or x.link is None or x.link[1:4] != y.key:
                    self.say("roll_open", x, f"it is {show(x.v, x)} while the closing balance before it, {y.at}, is {show(y.v, y)}", "A period opens where the last one closed",
                             f"Link it to {y.at}", fix=f"={address(y, x.sheet)}" if x.typed or x.link else None)
            self._moves(t, what, o, mid, c, order)
            low = next((c.cells[i] for i in order if i in c.cells and c.cells[i].v < -max(0.01, 1e-4 * max(abs(q.v) for q in c.cells.values()))), None)
            if low is not None and what in ("debt", "asset") and all(q.v >= 0 for q in o.list()[:1]):
                self.say("roll_below_zero", low, f"the balance goes below zero ({show(low.v, low)})", "More is taken off than is there" if what == "asset" else
                         "More is repaid than is owed", "Limit the movement to the opening balance")

    def _moves(self, t, what, o, mid, c, order) -> None:
        b = self.b
        for m in mid:
            for i in order:
                x, y = c.cells.get(i), m.cells.get(i)
                if x is None or y is None or x.tree is None or not y.v or b.is_ratio(y) or b.kind(y) in ("per_share", "eps", "price", "fx", "days", "share_price"):
                    continue
                seen = self._behind(x, 4, stop=o.cells.get(i))
                if o.cells.get(i) is None or o.cells[i].key not in seen:
                    continue                                       # a balance that is stated, not rolled forward
                if W._has(m.label, _SO_FAR) and not W._has(m.label, ("repaid", "paid")):
                    continue                                       # "Cash before repayments" is a subtotal on the way, no repayment
                if "share" in W.tokens(o.label) and "share" not in W.tokens(W._bare(m.label)):
                    continue                                       # a count of shares doesn't move by an amount of money
                known = m.kind in _ROLL_UP.get(what, ()) + _ROLL_DOWN.get(what, ()) or any(p in W.norm(m.label) for p in _MOVES)
                if y.key not in seen:
                    if (known or not b.is_read(y.key)) and m.kind not in ("interest", "interest_income") and not W.total(m.label) and not (
                            {z.key for z in b.reads(y)} & seen and not known) and not any(z.key in seen for z in self._down(y, 2)):
                        self.say("roll_misses", x, f"{x.f[:60]} leaves out {b.called(y)} in {y.at}", f"{show(y.v, y)} of movement never reaches the closing balance",
                                 f"Take {y.at} into the closing balance")
                        break
                    continue
                sign = next((s for s, n in terms(x.tree) if n[0] == "r" and any(z.key == y.key for z in b.inside(n))), 0)
                want = 1 if m.kind in _ROLL_UP.get(what, ()) else -1 if m.kind in _ROLL_DOWN.get(what, ()) else 0
                if sign and want and m.kind not in ("interest", "interest_income") and sign * (1 if m.kind in ("cash_flow", "fcf", "net_income") else y.v) * want < 0 and not (m.kind in ("da",) and "accumulated" in o.label.lower()):
                    self.say("roll_sign", x, f"{x.f[:60]} {'adds' if sign > 0 else 'takes off'} {b.called(y)}{'' if y.v > 0 else ', a negative figure'}",
                             f"It {'raises' if want > 0 else 'lowers'} the balance of {what or 'the account'}", f"Turn the sign of {y.at} around")
                    break

    def _behind(self, x: Cell, depth: int, stop: Cell | None = None) -> set:
        """The cells a formula reads, and those that they read, a few steps back."""
        seen, todo = set(), [(x, 0)]
        while todo and len(seen) < 3000:
            y, d = todo.pop()
            for z in self.b.reads(y):
                if z.key not in seen:
                    seen.add(z.key)
                    if d + 1 < depth and z.f and (stop is None or z.key != stop.key):
                        todo.append((z, d + 1))
        return seen

    def _down(self, x: Cell, depth: int) -> list:
        out, todo = [], [(x, 0)]
        while todo and len(out) < 200:
            y, d = todo.pop()
            for z in self.b.readers(y.key):
                out.append(z)
                if d + 1 < depth:
                    todo.append((z, d + 1))
        return out

    def interest(self) -> None:
        """Interest for every year on one balance while the loan is repaid."""
        b = self.b
        for t in self._tables("period"):
            for ln in t.lines:
                order = [i for i in t.order() if i in ln.cells and t.heads[i].period and ln.cells[i].tree is not None]
                if ln.kind != "interest" or len(order) < 2 or b.is_ratio(ln.cells[order[0]]):
                    continue
                reads = [{b.source(y).key: y for y in b.reads(ln.cells[i]) if y.num and not b.is_ratio(y) and b.kind(y) not in ("days", "rate")} for i in order]
                shared = set(reads[0]).intersection(*reads[1:])
                moving = [set(r) - shared for r in reads]
                if len(shared) != 1 or any(moving):
                    continue
                y = b.cells[next(iter(shared))]
                if b.unit(y)[0] in ("count", "days") or abs(y.v or 0) <= 1:
                    continue
                for u in self._tables("period"):
                    for d in u.lines:
                        at = [i for i in u.order() if i in d.cells]
                        if d is ln or len(at) < 2 or W.kind(d.label) not in ("time",) and W._has(d.label, _DRAWN) or any(d.cells[i].v < 0 for i in at) or not (d.kind in ("debt", "net_debt") or W.opening(d.label) or W.closing(d.label)):
                            continue
                        first = d.cells[at[0]]
                        root = b.source(first).key
                        if root != y.key and not (root == first.key and y.key in {z.key for z in b.reads(first)}):
                            continue
                        last = d.cells[at[-1]]
                        if abs(last.v - first.v) > 0.005 * abs(first.v or 1):
                            x = ln.cells[order[1]]
                            self.say("interest_flat", x, f"Interest is charged on {y.where} ({show(y.v)}) in every period",
                                     f"The balance moves to {show(last.v)} by {u.heads[at[-1]].text} ({last.where})", "Work the interest out on the balance of its own period")
                            break
                    else:
                        continue
                    break

    # ---------------------------------------------------------------------------------------------- cases
    def _case_tables(self) -> list:
        """Tables that set cases side by side, and sheets that are each one case with the same rows."""
        out = list(self._tables("case"))
        by = [(s, W.case(s)) for s in self.b.sheets]
        if any(c == "base" for _, c in by) and sum(bool(c) for _, c in by) >= 2:
            from engines.sheets.graph import Head
            sheets = [s for s, c in by if c]
            base = next(s for s, c in by if c == "base")
            lines = []
            for t in (t for t in self.b.tables if t.sheet == base):
                for ln in t.lines:
                    i = max(ln.cells)
                    at = (i, ln.i) if t.down else (ln.i, i)
                    cells = {k: self.b.cells.get((s, *at)) for k, s in enumerate(sheets)}
                    cells = {k: x for k, x in cells.items() if x is not None and x.num and self.b.name(x) == self.b.name(ln.cells[i])}
                    if len(cells) == len(sheets):
                        lines.append(Line(ln.i, ln.label, ln.kind, cells))
            if len(lines) >= 3:
                out.append(Table(base, False, "case", {k: Head(k, s, None, W.case(s)) for k, s in enumerate(sheets)}, lines))
        return out

    def cases(self) -> None:
        self._differs = {n for t in self._case_tables() for i, h in t.heads.items() for ln in t.lines for n in ((h.text, h.case) if h.case in ("down", "up") else (h.text,))
                         if h.case and i in ln.cells and any(not _same(c.v, ln.cells[i].v) for j, c in ln.cells.items() if j != i and t.heads[j].case and t.heads[j].case != "named")
                         and any(t.heads[j].case == "base" and not _same(c.v, ln.cells[i].v) for j, c in ln.cells.items())}
        for t in self._case_tables():
            heads = [t.heads[i] for i in t.order()]
            base = next((h for h in heads if h.case == "base"), None)
            if base is None:
                rest = [h for h in heads if not h.period and not W.unit(h.text) and h.text]
                if len(rest) >= 2 and not rest[0].case and all(h.case in ("shock", "down", "up") for h in rest[1:]):
                    base = rest[0]
                elif len(rest) >= 2 and rest[0].case == "named" and all(h.case in ("shock", "down", "up") for h in rest[1:]):
                    base = rest[0]
            if base is None:
                continue
            lines = [ln for ln in t.lines if base.i in ln.cells and ln.kind not in ("probability", "weight") and not W.limit(ln.label)]
            for h in heads:
                if h is not base and h.case in ("shock", "down", "up"):
                    self._case(t, base, h, [ln for ln in lines if h.i in ln.cells])

    def _case(self, t: Table, base, h, lines: list) -> None:
        if not lines:
            return
        if all(ln.cells[h.i].tree is not None and ln.cells[h.i].tree[0] == "f" and ln.cells[h.i].tree[1] in ("MIN", "MAX") for ln in lines):
            return                                                 # the lowest and highest of the row, not a case
        flat = [ln for ln in lines if _same(ln.cells[base.i].v, ln.cells[h.i].v)]
        name = h.text[:40]
        s = W.shock(h.text) if h.case == "shock" else None
        group: list = []
        for kinds in DRIVEN.get(s["driver"], ()) if s else ():
            group = [ln for ln in lines if ln.kind in kinds and ln.cells[base.i].v]
            if group:
                break
        if group:
            if all(ln in flat for ln in group):
                x = group[-1].cells[h.i]
                self.say("case_unchanged", x, f"the case '{name}' has {group[-1].label[:40]} of {show(x.v, x)}, the same as {base.text[:20]}",
                         "What the case is named after does not change in it", f"Work the change into {x.f[:40] if x.f else 'the figure'}")
                return
            sign = s["sign"] if group[0].kind != "vacancy" else s["sign"]
            wrong = [ln for ln in group if ln not in flat and (abs(ln.cells[h.i].v) - abs(ln.cells[base.i].v)) * sign < 0]
            if wrong and len(wrong) == len([ln for ln in group if ln not in flat]):
                x = wrong[-1].cells[h.i]
                self.say("case_direction", x, f"the case '{name}' moves {wrong[-1].label[:40]} from {show(wrong[-1].cells[base.i].v, x)} to {show(x.v, x)}",
                         f"That is a {'rise' if sign < 0 else 'fall'}, against its name", "Turn the change around")
                return
            self._case_size(s, group, base, h, name)
        elif len(lines) >= 2 and len(flat) == len(lines) and not {h.text, h.case} & self._differs:
            x = lines[-1].cells[h.i]
            self.say("case_unchanged", x, f"every figure of the case '{name}' is the same as {base.text[:20]}", "The case changes nothing", "Link its own assumptions into its column")
            return
        worse = -1 if h.case == "down" else 1 if h.case == "up" else W.WORSE.get(s["driver"], 0) * s["sign"] * -1 if s else 0
        for ln in lines if worse else ():
            x, y = ln.cells[h.i], ln.cells[base.i]
            g = W.GOOD.get(ln.kind, 0)
            if ln.kind in ("price", "volume", "occupancy", "growth", "exit_multiple") and h.case in ("down", "up") and not W.kind(ln.label) == "cost":
                g = 1
            if W._has(ln.label, _MEMO) or ln.kind == "growth" and "cost" in W.norm(ln.label):
                continue
            if ln.kind in W.RATIOS and not self.b.is_ratio(x) or ln.kind == "growth" and W._has(ln.label, _IMPLIED):
                continue
            if x.f is None and _LEVEL.search(h.text):
                continue                                           # Low, Base, High of losses: the level of the case, and a figure typed to go with it
            if g and x.num and y.num and abs(x.v - y.v) > 1e-6 * max(1, abs(y.v)) and (x.v - y.v) * g * worse < 0:
                self.say("case_better" if worse < 0 else "case_worse", x, f"{ln.label[:40]} is {show(x.v, x)} in '{name}' and {show(y.v, y)} in {base.text[:20]}",
                         f"The {'worse' if worse < 0 else 'better'} case can't give the {'better' if worse < 0 else 'worse'} result", "Look for a link to the wrong case or a turned sign")
                return

    def _case_size(self, s: dict, group: list, base, h, name: str) -> None:
        """'Rents fall 30%' that uses 20%."""
        if s["size"] is None or s["unit"] == "time":
            return
        for ln in group:
            x, y = ln.cells[h.i], ln.cells[base.i]
            if x.tree is None or ln.kind not in (s["driver"], "revenue", "interest", "rate", "cost"):
                continue
            def leaves(c):
                return {z.key: z for z in ([*self.b.reads(c)] + [q for r in self.b.reads(c) if r.link for q in [self.b.source(r)]]) if z.typed}
            own = {k: z for k, z in leaves(x).items() if k not in leaves(y)}
            used = [(z.v, z) for z in own.values() if 0 < abs(z.v) <= 1 or W.kind(self.b.name(z)) in ("rate",)]
            if y.f and y.tree is not None:
                lits = [n[1] for n in walk(x.tree) if n[0] == "n" and n[1] not in [m[1] for m in walk(y.tree) if m[0] == "n"] and 0 < abs(n[1]) < 2 and n[1] != 1]
                used += [(v, x) for v in lits]
            if len(used) != 1:
                continue
            v, z = used[0]
            n = s["size"]
            if any(math.isclose(abs(v), w, rel_tol=1e-6, abs_tol=1e-9) for w in (n, 1 - n, 1 + n, n * 100, n * 1e4)):
                return
            if W.kind(self.b.name(z)) in ("rate", "growth", "margin") and s["driver"] not in ("rate", "base_rate"):
                continue
            if s["unit"] == "pt" and y.num and math.isclose(abs(v - (y.v if self.b.is_ratio(y) else 0)), n, rel_tol=1e-3):
                return
            if s["driver"] in ("rate", "base_rate") and abs(v) > 3 * n:
                return                                             # the whole rate of the case, not the change
            self.say("case_size", x, f"the case '{name}' uses {show(v * 100)}% ({z.where})", f"Its name says {show(n * 100)}{'%' if s['unit'] == '%' else ' points'}",
                     "Make the name and the change agree")
            return

    # ---------------------------------------------------------------------------------------------- weights and averages
    def _products(self, x: Cell) -> list:
        """[(a cells, b cells)] that a formula weighs against each other: SUMPRODUCT(a, b), or =a1*b1+a2*b2."""
        out = []
        for n in walk(x.tree):
            if n[0] == "f" and n[1] == "SUMPRODUCT" and len(n[2]) in (1, 2):
                a = n[2] if len(n[2]) == 2 else (list(n[2][0][2:4]) if n[2][0][0] == "o" and n[2][0][1] == "*" else [])
                if len(a) == 2 and all(k[0] == "r" for k in a):
                    out.append((self.b.inside(a[0]), self.b.inside(a[1])))
        ts = terms(x.tree)
        if len(ts) >= 2 and all(s > 0 and n[0] == "o" and n[1] == "*" and n[2][0] == n[3][0] == "r" and not n[2][7] and not n[3][7] for s, n in ts):
            pairs = [(self.b.inside(n[2]), self.b.inside(n[3])) for _, n in ts]
            if all(p and q for p, q in pairs):
                out.append(([p[0] for p, _ in pairs], [q[0] for _, q in pairs]))
        return out

    def weights(self) -> None:
        b = self.b
        told = set()
        for x in b.formulas:
            if x.tree is None:
                continue
            for u, v in self._products(x):
                for p, q in ((u, v), (v, u)):
                    p = [c for c in p if c.num]
                    kinds = Counter(b.kind(c) for c in p)
                    if len(p) < 2 or not kinds or kinds.most_common(1)[0][0] not in ("probability", "weight", "ownership"):
                        continue
                    what = kinds.most_common(1)[0][0]
                    q = [c for c in q if c.num]
                    if len(q) >= 2 and all(b.kind(c) == "irr" for c in q) and (what == "probability" or self._by_case(p + q)):
                        self.say("irr_average", x, f"{x.f[:60]} is a weighted average of IRRs", "An IRR is not an amount, so its average is the return of nothing",
                                 "Weight the cash flows of the cases and take the IRR of those")
                    if x.tree[0] == "o" and x.tree[1] == "/":
                        continue                                       # divided by the sum of its weights
                    s = sum(c.v for c in p)
                    scale = 100 if s > 5 else 1
                    if what == "probability" and not self._by_case(p + q) or p[0].key in told:
                        continue
                    if what != "probability" and not (len(q) == len(p) and all(b.is_ratio(c) for c in q) and b.is_ratio(x)):
                        continue                                       # amounts under risk weights: a sum of its own, and no average that needs 100%
                    if abs(s / scale - 1) > 1e-4 and (what == "probability" or 0.5 < s / scale < 1.5):
                        told.add(p[0].key)
                        src = [b.source(c).where for c in p]
                        self.say("weights_sum", b.source(p[-1]), f"the {'probabilities' if what == 'probability' else 'weights'} {', '.join(src[:5])} add up to {s / scale * 100:.4g}%",
                                 f"{x.where} weighs the results with them, so it is {'too high' if s / scale > 1 else 'too low'}", "Make them add up to 100%")
            for n in walk(x.tree):
                if n[0] == "f" and n[1] == "AVERAGE" and len(n[2]) == 1 and n[2][0][0] == "r":
                    cs = [c for c in b.inside(n[2][0]) if c.num]
                    if len(cs) >= 2 and all(b.kind(c) == "irr" for c in cs) and self._by_case(cs):
                        self.say("irr_average", x, f"{x.f[:60]} averages the IRRs of different cases", "An IRR is not an amount, so its average is the return of nothing",
                                 "Average the cash flows of the cases and take the IRR of those")

    def _by_case(self, cells: list) -> bool:
        for c in cells:
            lab, _, head = self.b.named(c)
            if (head is not None and head.case) or any(t.of == "case" for t, _, _ in self.b.place.get(c.key, ())):
                return True
            own = self.b.name(c)
            if W.case(own) or W._has(own, W._BASE + W._DOWN + W._UP + W._CASE):
                return True
        return False

    def order(self) -> None:
        """The same figure for an earlier and a later event, a small and a large shock, a short and a long delay."""
        b = self.b
        for t in b.tables:
            groups = defaultdict(list)
            for ln in t.lines:
                for i, x in ln.cells.items():
                    h = t.heads[i]
                    for text, other in ((ln.label, h.text), (h.text, ln.label)):
                        e = _event(text)
                        if e:
                            k = W.kind(text) if e[0] == "event" else ""
                            k = k if k in W.GOOD else ln.kind if ln.kind in W.GOOD else b.kind(x)
                            if k in W.GOOD:
                                groups[e[0], e[1], k, other if other is not text else ""].append((e[2], x))
                            break
            for (what, _, k, _), xs in groups.items():
                xs = sorted({(n, x.key): (n, x) for n, x in xs}.values(), key=lambda p: p[0])
                for (n1, x), (n2, y) in zip(xs, xs[1:]):
                    if n1 == n2 or not (x.num and y.num):
                        continue
                    up = 1 if what in ("event", "gain") else -1                  # later is better; a larger shock or a longer delay is worse
                    if what == "event" and k not in ("recovery", "lgd"):
                        continue
                    if (y.v - x.v) * W.GOOD[k] * up < -1e-6 * max(1, abs(x.v)):
                        first = f"{b.called(x)} gives {show(x.v, x)} and {b.called(y)} gives {show(y.v, y)} ({y.where})"
                        self.say("order", x, first, "An earlier event can't leave more than a later one on the same terms" if what == "event" else
                                 f"The {'longer delay' if what == 'delay' else 'larger shock' if what == 'shock' else 'smaller gain'} can't give the better result", "Work both out with the same steps and look at what differs")
                        break

    # ---------------------------------------------------------------------------------------------- amounts, ratios, units
    def _class(self, n) -> str:
        """'money', 'ratio', 'number' or '' for a part of a formula."""
        if n[0] == "n":
            return "number"
        if n[0] == "r" and not n[7]:
            x = self.b.cells.get(n[1:4])
            return "" if x is None or not x.num else "ratio" if self.b.is_ratio(x) else "money" if self.b.is_money(x) else ""
        if n[0] == "u":
            return "ratio" if n[1] == "%" else self._class(n[2])
        if n[0] == "o" and n[1] in "*/":
            a, b_ = self._class(n[2]), self._class(n[3])
            if n[1] == "/" and a == b_ == "money":
                return "ratio"
            return "money" if a == "money" and b_ in ("ratio", "number") or n[1] == "*" and b_ == "money" and a in ("ratio", "number") else "ratio" if a == b_ == "ratio" else ""
        return ""

    def sizes(self) -> None:
        """A ratio added to or taken off an amount."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or is_check(x) or self._closes(x):
                continue
            inner = {id(m) for n in walk(x.tree) if n[0] == "o" and n[1] in "+-" for m in n[2:4]}
            for n in walk(x.tree):
                if n[0] != "o" or n[1] not in "+-" or id(n) in inner:  # a part of a longer sum was looked at with the whole
                    continue
                ts = terms(n)
                money = [m for _, m in ts if self._class(m) == "money"]
                if not money or max((abs(y.v) for m in money for y, _ in self._kinds(m)), default=0) < 5:
                    continue
                for s, m in ts:
                    y = b.cells.get(m[1:4]) if m[0] == "r" and not m[7] else None
                    if y is None or self._class(m) != "ratio" or b.kind(y) not in W.RATIOS or abs(y.v) > 100 and "%" not in str(y.fmt):
                        continue
                    if not (y.typed or y.tree is not None and self._derived_ratio(y)):
                        continue
                    self.say("ratio_in_sum", x, f"{x.f[:60]} {'adds' if s > 0 else 'subtracts'} {b.called(y)} ({y.where}, {show(y.v, y)}) {'to' if s > 0 else 'from'} an amount",
                             f"{b.name(y)[:40] or 'It'} is a ratio, not an amount", "Link the amount that belongs there")
                    break

    def _thousands(self, n) -> bool:
        """A cell that holds 1,000, 1,000,000 or 1,000,000,000: it changes the unit of what it divides."""
        z = self.b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
        return z is not None and z.num and self.b.source(z).typed and z.v in (1e3, 1e6, 1e9)

    def _closes(self, x: Cell) -> bool:
        """Three parts or more that come to nothing: "budget and effects less actual" at zero proves that they are in one unit."""
        vs = [abs(y.v) for _, n in terms(x.tree) if n[0] == "r" and not n[7] for y in [self.b.cells.get(n[1:4])] if y is not None and y.num and y.v]
        return len(vs) >= 3 and x.num and abs(x.v) <= 1e-9 * max(vs)

    def _derived_ratio(self, y: Cell, depth: int = 3) -> bool:
        y = self.b.source(y)
        if y.typed:
            return True
        # divided by 1,000 is an amount in another unit, not a ratio, also when the 1,000 stands in a cell
        return y.tree is not None and any((n[0] == "o" and n[1] in "/^" and not (n[1] == "/" and (n[3][0] == "n" or self._thousands(n[3])))) or (n[0] == "f" and n[1] in ("IRR", "XIRR", "RATE")) for n in walk(y.tree)) or \
            depth > 0 and y.tree is not None and bool(self.b.reads(y)) and all(self.b.is_ratio(z) and self._derived_ratio(z, depth - 1) for z in self.b.reads(y))

    def scales(self) -> None:
        b = self.b
        typed = defaultdict(list)
        for x in b.cells.values():
            if x.typed and x.v and not W.period(x.v):
                own, cur = b.unit(x)
                cur = (b.money(x) or (cur,))[0] if cur else cur        # a format that hides thousands: the figure is held in single units
                if own in ("money", "") and (cur and cur[1] >= 1e3 or not cur and b.is_money(x)):
                    typed[(cur[1] if cur else 0, "" if cur else x.sheet)].append(x)
        for (scale, _), xs in typed.items():
            xs.sort(key=lambda x: abs(x.v))
            if len(xs) < (2 if scale else 3):
                continue
            top, nxt = xs[-1], abs(xs[-2].v)
            step = next((s for s in (1e6, 1e3) if abs(top.v) >= (200 if scale else 1e5) * nxt and abs(top.v) / s <= 20 * nxt and abs(top.v) / s >= 0.001 * nxt), None)
            if step:
                unit = "in " + _SCALES.get(scale, f"units of {scale:,.0f}") if scale else "like the other amounts"
                self.say("scale", top, f"{show(top.v)} stands in a model kept {unit}", f"The next largest amount is {show(nxt)}, so this one is in another unit",
                         f"Write {top.v / step:,.6g}", level="question" if self._noted(top) else None, fix=float(f"{top.v / step:.12g}"))
        for t in self._tables("period"):
            for ln in t.lines:
                cs = [ln.cells[i] for i in t.order() if i in ln.cells and ln.cells[i].v]
                for a, x, c in zip(cs, cs[1:], cs[2:] + [None]):
                    if x.typed and a.v and (c is None or 0.2 < abs(c.v / a.v) < 5):
                        r = abs(x.v / a.v)
                        k = next((k for k, w in ((100, 1.5), (1e3, 3), (1e6, 3)) if k / w < r < k * w or k / w < 1 / r < k * w), None)
                        if c is not None and k:
                            self.say("scale", x, f"{show(x.v)} stands between {show(a.v)} and {show(c.v)}", "One period is in another scale than the rest of its row",
                                     "Put the whole row in one unit", level="question" if self._noted(x) else None, fix=float(f"{x.v / k if r > 1 else x.v * k:.12g}"))
                self._ends(t, [c for c in cs if not b.is_ratio(c)])
        for x in b.cells.values():
            if x.typed:
                self._percent(x)
        self._mixed_units()

    def _ends(self, t: Table, cs: list) -> None:
        """The first or the last period of a row, a thousand times the figures beside it: 310,000 in a row of 310."""
        if len(cs) < 3 or len(cs) != len({c.key for c in cs}):
            return
        for x, near in ((cs[-1], cs[-2:-4:-1]), (cs[0], cs[1:3])):
            a, c = (abs(y.v) for y in near)
            k = next((k for k in (1e3, 1e6) if k / 2 < abs(x.v) / a < k * 2 or k / 2 < a / abs(x.v) < k * 2), None)
            if not x.typed or k is None or not 0.5 < a / c < 2:
                continue
            large = abs(x.v) > a
            rest = max((abs(y.v) for ln in t.lines for y in ln.cells.values() if y.num and not self.b.is_ratio(y) and (y.typed and y.key != x.key or y.tree is not None and x.key not in self._behind(y, 6))), default=0)
            sure = large and rest and abs(x.v) >= 20 * rest
            self.say("scale", x, f"{show(x.v)} stands beside {show(near[0].v)} and {show(near[1].v)}", "One period is in another scale than the rest of its row" + (f", and no other amount of the table is above {show(rest)}" if sure else ""),
                     "Put the whole row in one unit", level="fault" if sure and not self._noted(x) else "question", fix=float(f"{x.v / k if large else x.v * k:.12g}"))

    def _percent(self, x: Cell) -> None:
        """8 typed where the model reads 0.08, or basis points used as they stand."""
        b = self.b
        own, _ = b.unit(x)
        k = b.kind(x)
        if own == "bps":
            for y in b.readers(x.key):
                if y.tree is not None and abs(x.v) >= 5 and not any(n[0] == "n" and n[1] in (1e4, 1e-4, 100, 0.01) for n in walk(y.tree)) \
                        and any(n[0] == "o" and n[1] == "*" for n in walk(y.tree)) and not any(b.unit(z)[0] == "bps" for z in b.reads(y) if z.key != x.key):
                    self.say("percent", y, f"{y.f[:60]} uses {show(x.v)} basis points ({x.where}) as a plain number", "A basis point is 0.0001", "Divide it by 10,000",
                             fix=next((rebuilt(y, m, ("o", "/", m, ("n", 1e4))) for m in walk(y.tree) if m[0] == "r" and m[1:4] == x.key), None))
                    return
            return
        v = abs(x.v)
        if not 2 <= v <= 100 or not b.name(x).strip() or W.tokens(b.name(x)) & _SPAN or own in ("x", "days", "count", "money") or b.unit(x)[1]:
            return
        uses = self._uses(x)
        if not uses or not all(self._raw(y, z) for y, z in uses):
            return
        if (own == "pct" or not own and W._has(b.name(x), _RISES)) and k in ("price", "cost_price", "volume") and any(_grows_by(y, z) for y, z in uses):
            k, own = "growth", "pct"                                          # "Price rise per year" is named after the price and works as a growth
        said = k in _SHARES or own == "pct" and k not in _TIMES
        of = "" if said or k in _TIMES else self._share_by_use(x, uses)
        if not said and not of:
            return
        level = self._too_large(x, k, own, v, uses)
        if of == "unnamed" and level:
            level = "question"                                     # only what it does says that it is a share
        if level and f"{x.v * 100:g}%" not in f"{self._noted(x)} {b.beside(x)} {b.name(x)}".replace(" %", "%"):
            y = uses[0][0]
            line = [abs(z.v) for down in (True, False) for z in self._line(x, down).values() if z.typed and z.v and abs(z.v) < 1 and {_far(q) for q, _ in self._uses(z)} & {_far(q) for q, _ in uses}]
            if len(line) >= 2 and not min(line) / 3 <= v / 100 <= max(line) * 3:      # 5 among shares of 0.5: whether 0.5 or 0.05 was meant is for the person to say
                self.say("percent", x, f"{show(x.v)} is used as {x.v * 100:,.0f}%", f"The figures beside it are {show(min(line))}" + (f" to {show(max(line))}" if max(line) > min(line) else ""), "Say which share is meant", level=level)
                return
            self.say("percent", x, f"{show(x.v)} is typed for {show(x.v)}%", f"{y.where} uses it as {x.v * 100:,.0f}%", f"Type {x.v / 100:g}", level=level, fix=float(f"{x.v / 100:.12g}"))

    def _share_by_use(self, x: Cell, uses: list) -> str:
        """"named" or "unnamed" when a typed figure is a share by what the model does with it: sales times it is a cost, a tax or a dividend, and that
        comes out larger than the sales. "named": its name says ratio, share or part."""
        b = self.b
        for y, z in uses:
            for n in walk(y.tree):
                if n[0] != "o" or n[1] != "*":
                    continue
                for rate, base in ((n[2], n[3]), (n[3], n[2])):
                    while base[0] == "u" and base[1] == "-":
                        base = base[2]
                    while rate[0] == "u" and rate[1] == "-":
                        rate = rate[2]
                    to = b.cells.get(base[1:4]) if base[0] == "r" and not base[7] else None
                    if rate[0] != "r" or rate[1:4] != z.key or to is None or not to.num or b.kind(to) not in _SHARED or b.kind(y) == b.kind(to) or abs(y.v or 0) < 1.5 * abs(to.v or 0):
                        continue
                    if W._has(b.name(x), _PART):
                        return "named"
                    if b.kind(y) in ("cost", "tax", "interest", "da", "capex", "net_income", "ebitda", "gross_profit", "ebit", "nwc", "rent"):
                        return "unnamed"
        return ""

    def _uses(self, x: Cell, depth: int = 4) -> list:
        """[(formula, the cell it takes the figure from)] where a typed figure is worked with, looking through links and through a choice between cases."""
        out = []
        for y in self.b.readers(x.key):
            if y.tree is None:
                continue
            if y.link is not None or y.tree[0] == "f" and y.tree[1] in ("CHOOSE", "INDEX", "OFFSET", "HLOOKUP", "VLOOKUP", "XLOOKUP"):
                out += self._uses(y, depth - 1) if depth else []
            else:
                out.append((y, x))
        return out

    def _raw(self, y: Cell, z: Cell) -> bool:
        """The formula y multiplies with the figure in z as it stands: neither it nor what reads it divides by 100."""
        def hundred(tree):
            return any(n[0] == "n" and n[1] in (100, 0.01) or n[0] == "u" and n[1] == "%" for n in walk(tree))
        if hundred(y.tree) or not any(n[0] == "o" and n[1] in "*/^" or n[0] == "f" and n[1] == "SUMPRODUCT" for n in walk(y.tree)):
            return False
        return not any(r.tree is not None and r.tree[0] == "o" and r.tree[1] in "*/" and r.tree[2][0] == "r" and r.tree[2][1:4] == y.key and hundred(r.tree) for r in self.b.readers(y.key))

    def _too_large(self, x: Cell, k: str, own: str, v: float, uses: list) -> str:
        """"fault", "question" or "": can a rate that the model uses as v hundred per cent be meant? A tax or an interest rate can't. A growth can,
        in one year or in a young company; year after year it can't. Any other share is judged by how the other rates of the file are typed."""
        b = self.b
        if not hasattr(self, "_rates"):
            self._rates = [(y, b.kind(y)) for y in b.cells.values() if y.typed and y.v and not W.period(y.v) and (b.unit(y)[0] == "pct" or not b.unit(y)[0] and b.kind(y) in _SHARES)]
        near = [(abs(y.v), kk) for y, kk in self._rates if y.key != x.key]
        if k == "growth":
            row = [abs(y.v) for y, kk in self._rates if kk == k and y.key != x.key and y.sheet == x.sheet and (y.r == x.r or y.c == x.c and b.name(y) == b.name(x))]
            if len(row) >= 2 and all(w < 0.5 for w in row) and 0.1 <= v / 100 / (sum(row) / len(row)) <= 10:
                return "fault"                                     # the other years of the same line
            if v <= 10 and any(0.25 <= w <= 10 and kk == k for w, kk in near) or any(w >= 1 and v <= 10 * w for w in row):
                return ""                                          # it stands among growth rates of a young company
            line = Counter((y.sheet, "r", y.r) for y, z in uses if _grows_by(y, z)) + Counter((y.sheet, "c", y.c) for y, z in uses if _grows_by(y, z))
            again = max(line.values(), default=0)
            if v >= 5 and again:
                return "fault" if again >= 2 or v > 10 else "question"
            return "" if again < 2 else "fault" if v == int(v) else "question"
        if k in ("rate", "base_rate", "tax_rate", "discount") or k in _OF_A_WHOLE and own != "x":
            return "fault"
        small = sum(w < 1.5 for w, _ in near)
        return "fault" if len(near) >= 2 and small >= 0.7 * len(near) else ""

    def _scale(self, y: Cell) -> tuple | None:
        """((currency, scale), who says so) of an amount as graph.money gives it. A difference of two amounts in one currency is in that currency,
        whatever its name says: "Dollar rate effect", in EGP. A product of two cells that both name one currency, dollars times the dollar rate, is
        in another one. An amount that is worked out with an exchange rate, or said to be converted, may stand in either: nothing is known."""
        b = self.b
        if y.key not in self._units_of:
            self._units_of[y.key] = None
            self._units_of[y.key] = self._scale_of(y)
        return self._units_of[y.key]

    def _scale_of(self, y: Cell) -> tuple | None:
        b = self.b
        parts = [b.cells.get(n[1:4]) for _, n in terms(y.tree) if n[0] == "r" and not n[7]] if y.tree is not None else []
        if y.tree is not None and self._part_of(y):
            return None                                            # a share of a total has no currency, whatever the row is in
        if y.tree is not None and self._by_code(y):
            head = b.named(y)[2]
            return (W.money_unit(head.text), "cell") if head is not None and W.money_unit(head.text) else None
        of = {self.b.money(z) for z in parts if z is not None and z.num} if len(parts) >= 2 else set()
        if len({m and m[0] for m in of}) == 1 and None not in of:
            return min(of, key=lambda m: m[1])
        own = b.money(y)
        if own is None:
            return None
        head = b.named(y)[2]
        said = "".join(W.norm(t).rstrip() for t in (b.name(y), b.section(*y.key), b.beside(y), head.text if head is not None else ""))
        if any(p in f"{said} " for p in W.CONVERTED):
            return None
        if y.tree is not None:
            if any(b.kind(z) == "fx" for z in b.reads(y)[:40]):
                return None
            for n in walk(y.tree) if own[0][0] else ():
                if n[0] == "o" and n[1] == "*" and all(self._names(side, own[0][0]) for side in n[2:4]):
                    return None
        return own

    def _part_of(self, y: Cell) -> bool:
        """=F2/$F$6 where F6 adds up F2 and the others."""
        for n in walk(y.tree):
            if n[0] == "o" and n[1] == "/" and n[2][0] == n[3][0] == "r" and not n[3][7]:
                whole = self.b.cells.get(n[3][1:4])
                if whole is not None and n[2][1:4] in {z.key for z in self.b.reads(whole)[:400]}:
                    return True
        return False

    def _by_code(self, y: Cell) -> bool:
        """An amount times a rate that is picked by the code of its currency: IF(E4="EUR",...), VLOOKUP(E4,Rates,2)."""
        for n in walk(y.tree):
            if n[0] == "o" and n[1] in "*/" and any(m[0] == "f" and m[1] in _PICKS and any(z.f is None and isinstance(z.v, str) and re.fullmatch("[A-Z]{3}", z.v.strip()) for p in walk(m) if p[0] == "r" and not p[7] for z in self.b.inside(p))
                                                    for side in n[2:4] for m in walk(side)):
                return True
        return False

    def _names(self, n, currency: str) -> bool:
        """A cell in this part of a formula is called an amount, or a rate, of that currency."""
        cells = (self.b.cells.get(m[1:4]) for m in walk(n) if m[0] == "r" and not m[7])
        return any((self.b.scale(z) or ("",))[0] == currency for z in cells if z is not None and z.num)

    def _mixed_units(self) -> None:
        """Amounts in two currencies or scales added up, divided by each other or taken over as they stand."""
        b = self.b
        self._units_of: dict = {}
        told: Counter = Counter()
        lines: dict = {}
        for x in b.formulas:
            if x.tree is None or is_check(x):
                continue
            hit = self._clash(x)
            if hit is None:
                continue
            row = x.sheet, ("c", x.c) if any(t.down for t, _, _ in b.place.get(x.key, ())) else ("r", x.r), hit["rule"]
            if row in lines:
                lines[row][1].append(x)
            elif told[x.sheet, hit["y"].sheet] < 3:
                told[x.sheet, hit["y"].sheet] += 1
                lines[row] = hit, [x]
        for hit, xs in lines.values():                             # the same total in every year is one finding
            more = f", and so do {len(xs) - 1} more cells of its {'column' if xs[-1].c == xs[0].c else 'row'} up to {xs[-1].at}" if len(xs) > 1 else ""
            self.say(hit["rule"], xs[0], hit["said"] + more, hit["why"], hit["should"], level=hit["level"], fix=hit.get("fix") if len(xs) == 1 else None, kind=hit.get("kind"))

    def _clash(self, x: Cell) -> dict | None:
        """The two amounts of a formula that are not in one unit, or None."""
        b = self.b
        inner, times, y = self._taken(x)
        if y is not None:                                          # it takes over one amount, as it stands or in another unit
            return self._clash_taken(x, y, times)
        if self._closes(x):
            return None
        ratio = self._clash_ratio(x)
        if ratio:
            return ratio
        ys = [y for s, n in terms(x.tree) if n[0] == "r" for y in self._each(n)]
        pair = [(y, m) for y in dict.fromkeys(ys) if y.num and y.v and y.key != x.key for m in [self._scale(y)] if m]
        if len(ys) < 2 or len(pair) < 1:
            return None
        own = b.money(x)
        mine = own[0] if own and own[1] == "cell" else None
        (x0, (s0, by0)) = pair[0]
        for y, (s, by) in pair[1:]:
            sure = by0 == by == "cell"
            if s0[1] != s[1] and not _by_factor(x.tree) and self._apart(x0, s0, y, s):
                named = mine and mine[1] in (s0[1], s[1])
                return {"rule": "scale", "y": y, "said": f"{x.f[:60]} adds up {b.called(x0)} in {_unit(s0)} ({x0.where}) and {b.called(y)} in {_unit(s)} ({y.where})",
                        "why": "The two are not in the same unit" + (f", and the total says {_unit(mine)}" if named else ""), "should": f"Convert one of them: {self._convert(x0, s0, y, s, mine)}",
                        "level": "fault" if sure else "question"}
            if s0[0] and s[0] and s0[0] != s[0]:
                named = mine and mine[0] in (s0[0], s[0])
                return {"rule": "currency", "y": y, "said": f"{x.f[:60]} adds up {b.called(x0)} in {s0[0]} ({x0.where}) and {b.called(y)} in {s[0]} ({y.where})",
                        "why": "Nothing converts the one into the other" + (f", and the total says {mine[0]}" if named else ""), "should": "Convert at a named exchange rate first",
                        "level": "fault" if sure and named else "question"}
        if mine and mine[0] and all(m[0][0] and m[0][0] != mine[0] and m[1] == "cell" for _, m in pair) and len({m[0][0] for _, m in pair}) == 1 and len(pair) == len(set(ys)):
            return {"rule": "currency", "y": x0, "said": f"{x.f[:60]} adds up amounts in {s0[0]} ({x0.where})", "why": f"Its own name says {mine[0]}, and nothing converts them", "should": "Convert at a named exchange rate first, or correct the name",
                    "level": "question", "kind": _LABEL}
        return None

    def _each(self, n) -> list:
        """The cells a part of a sum takes in: of a long range the first ones, which name its unit as well as all of them do."""
        return self.b.inside(n)[:60]

    def _apart(self, x: Cell, s: tuple, y: Cell, z: tuple) -> bool:
        """Single units meet thousands: a file often names a currency and leaves the scale to its title, so the figures themselves have to be apart."""
        return 1.0 not in (s[1], z[1]) or all(abs(q.v) >= 1e5 for q, u in ((x, s), (y, z)) if u[1] == 1.0)

    @staticmethod
    def _convert(x: Cell, s: tuple, y: Cell, z: tuple, mine) -> str:
        (a, u), (c, v) = ((x, s), (y, z)) if s[1] < z[1] else ((y, z), (x, s))
        if mine and mine[1] == u[1]:
            return f"{c.at} times {v[1] / u[1]:,.0f} is in {_unit(u)}"
        return f"{a.at} divided by {v[1] / u[1]:,.0f} is in {_unit(v)}"

    def _taken(self, x: Cell) -> tuple:
        """(its reference, the factor, the cell) of a formula that only takes over one figure: =Model!D4, =Model!D4/1000, =ROUND(D4*1000,0), =-D4."""
        n, times = x.tree, 1.0
        for _ in range(6):
            if n[0] == "f" and n[1] in ("ROUND", "IFERROR", "ABS") and n[2]:
                n = n[2][0]
            elif n[0] == "u" and n[1] == "-":
                n = n[2]
            elif n[0] == "o" and n[1] in "*/":
                side = next((k for k in (3, 2) if (v := self._power(n[k])) and (k == 3 or n[1] == "*")), None)
                if side is None:
                    break
                v = self._power(n[side])
                n, times = n[5 - side], times * v if n[1] == "*" else times / v
            else:
                break
        y = self.b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
        return (n, times, y) if y is not None and y.num else (None, 1.0, None)

    def _power(self, n) -> float | None:
        """10, 100, 1,000 and so on, typed in the formula or in a cell of its own."""
        z = self.b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
        v = n[1] if n[0] == "n" else z.v if z is not None and z.num and self.b.source(z).typed and abs(z.v) >= 1000 else None
        return v if v and v > 0 and v != 1 and abs(math.log10(v) - round(math.log10(v))) < 1e-9 else None

    def _clash_taken(self, x: Cell, y: Cell, times: float) -> dict | None:
        b = self.b
        a, m = b.money(x), self._scale(y)
        if not a or not m or not y.v:
            return None
        (own, by), (s, by_y) = a, m
        said, sure = f"{x.f[:60]} takes over {b.called(y)} in {_unit(s)} ({y.where})", by == by_y == "cell"
        if own[0] and s[0] and own[0] != s[0]:
            return {"rule": "currency", "y": y, "said": said, "why": f"It stands under {own[0]}, and nothing converts the one into the other", "should": "Convert at a named exchange rate first, or correct the name",
                    "level": None if times == 1 else "question", "kind": _LABEL}
        if self._per(x) or self._per(y):
            return None
        want = s[1] / own[1]
        if _same(times, want) or {own[1], s[1]} == {1.0} or s[1] == 1.0 and abs(y.v) < 1e5 or own[1] == 1.0 and abs(x.v or 0) < 1e5 or want == 1 and not sure:
            return None                                            # "Revenue (USD)" on a sheet in thousands names its currency alone: small figures are no single units
        node = next((n for n in walk(x.tree) if n[0] == "r"), None)
        fix = rebuilt(x, x.tree, ("o", "*", node, ("n", want)) if want > 1 else ("o", "/", node, ("n", 1 / want)) if want < 1 else node) if x.tree[0] in "ro" else None
        return {"rule": "scale", "y": y, "said": said + ("" if times == 1 else f" and turns it by {times:,.0f}" if times > 1 else f" and divides it by {1 / times:,.0f}"),
                "why": f"It stands under {_unit(own)}, and the way from {_unit(s)} to {_unit(own)} is {'to multiply by' if want > 1 else 'to divide by'} {max(want, 1 / want):,.0f}" if want != 1 else f"Both are in {_unit(own)}",
                "should": "Convert it" if want != 1 else "Take it over as it stands", "level": "fault" if sure else None if times == 1 else "question", "kind": _LABEL, "fix": fix}

    def _per(self, x: Cell) -> bool:
        """An amount for one of something: a price for a kilo and for a tonne are both in dollars."""
        head = self.b.named(x)[2]
        n = W.norm(f"{self.b.name(x)} {self.b.row_name(*x.key)[1]} {head.text if head is not None and not head.period else ''}")
        return " per " in n or " / " in n or " par " in n or " لكل " in n or self.b.kind(x) in ("price", "cost_price", "per_share", "eps", "share_price", "fx")

    def _clash_ratio(self, x: Cell) -> dict | None:
        """EBITDA in thousands over revenue in millions."""
        b = self.b
        if b.kind(x) not in ("margin", "leverage", "dscr", "icr", "ltv") or _powers(x.tree):
            return None
        q = self._quotient(x)
        ends = [[(y, m) for n in walk(part) if n[0] == "r" for y in self._each(n) if y.num and y.v for m in [self._scale(y)] if m] for part in q] if q else [(), ()]
        if not all(ends) or any(len({m[0][1] for _, m in e}) != 1 for e in ends):
            return None
        (y, (s, by)), (z, (u, bz)) = ends[0][0], ends[1][0]
        if s[1] == u[1] or by != "cell" or bz != "cell" or not self._apart(y, s, z, u):
            return None
        return {"rule": "scale", "y": z, "said": f"{x.f[:60]} divides {b.called(y)} in {_unit(s)} by {b.called(z)} in {_unit(u)}", "why": "The two are not in the same unit", "should": f"Convert one of them: {self._convert(y, s, z, u, None)}", "level": "fault"}

    # ---------------------------------------------------------------------------------------------- what a measure is made of
    def _parts(self, x: Cell) -> list:
        """[(sign, cell)] of a formula that adds and takes off cells and ranges; [] when it does anything else."""
        out = []
        for s, n in terms(x.tree):
            if n[0] == "n" and n[1] == 0:
                continue
            if n[0] == "f" and n[1] in ("ABS",) and n[2] and n[2][0][0] == "r":
                return []
            if n[0] != "r":
                return []
            out += [(s, y) for y in self.b.inside(n) if y.num]
        return out

    def signs(self) -> None:
        """A cost added, a debt added to equity, a line of the statement left out."""
        b = self.b
        for t in b.tables:
            prev = 0
            for k, ln in enumerate(t.lines):
                want = _MADE.get(ln.kind)
                if not want or b.is_ratio(ln.list()[0]) or W._has(ln.label, _MEMO + _CHANGE) or W._has(t.sheet, W.CHECK):
                    continue
                bad: dict = defaultdict(list)
                n = 0
                for x in ln.list():
                    if x.tree is None or is_check(x):
                        continue
                    parts = self._parts(x)
                    n += bool(parts)
                    if ln.kind == "debt_service" and len({s * y.v > 0 for s, y in parts if y.v}) == 1:
                        continue                                   # all of it below nought: a payment shown as one
                    if W._has(ln.label, _ADJUSTED) and any(s > 0 and b.kind(y) == ln.kind for s, y in parts):
                        continue                                   # adjusted EBITDA: one-off costs are added back to EBITDA
                    for s, y in parts:
                        yk = b.kind(y)
                        w = want.get(yk, 0)
                        if yk == "rent" and (W._has(b.name(y), _LET) or any(W._has(m.label, _LETTING) for m in t.lines) or not any(b.kind(z) in ("revenue", "gross_profit", "ebitda") for _, z in parts)):
                            continue                               # the income of a building, not the cost of a shop
                        if yk in ("cost", "tax", "interest") and W._has(b.name(y), _CREDIT):
                            continue
                        if yk in ("tax", "interest", "nwc_change") and s > 0 and y.v > 0 > w and self._charged(y):
                            continue                               # =-B85*rate on a loss: a credit, and its formula takes it off in every other year
                        if yk == "nwc_change":                     # it rises in one year and falls in another: its own formula says which way
                            w = self._grows(y, w)
                        elif w and W._has(b.name(y), _MINUS):
                            w = w if s < 0 else 0                  # "Capex ($m, negative)": wrong only when it is taken off again
                        if w and y.v and (s * w < 0 if yk == "nwc_change" else self._wrong_way(s, y, yk, w)) and not b.is_ratio(y) and not W._has(b.name(y), _CHANGE if yk != "nwc_change" else _DECREASE):
                            bad[b.name(y)].append((x, y, s))
                for hits in bad.values():
                    if len(hits) == n or len(hits) >= 2 and len(hits) >= 0.6 * n:
                        x, y, s = hits[0]
                        w = want[b.kind(y)]
                        self.say("sign", x, f"{x.f[:60]} {'adds' if s > 0 else 'takes off'} {b.called(y)} ({y.at}, {show(y.v, y)})",
                                 f"{b.name(y)[:40]} {'raises' if w > 0 else 'lowers'} {ln.label[:40]}", "Turn its sign around")
                if not t.down:
                    self._left_out(t, ln, t.lines[prev:k])
                prev = k + 1 if ln.kind in ("gross_profit", "ebitda", "ebit", "ebt", "net_income") else prev

    def _wrong_way(self, s: int, y: Cell, k: str, w: int) -> bool:
        """The formula counts a figure the wrong way round. A cost is typed with either sign, so its own sign counts too. A profit can be a loss and a
        net debt net cash: there only the operators tell, from the formula back to where the figure is worked out or typed."""
        if k not in _EITHER:
            return s * y.v * w < 0
        z, seen = y, set()
        while z.tree is not None and z.key not in seen:            # =-Inputs!C11 is a deduction already
            seen.add(z.key)
            t, turn = z.tree, 1
            while t[0] == "u" and t[1] == "-":
                t, turn = t[2], -turn
            to = self.b.cells.get(t[1:4]) if t[0] == "r" and not t[7] else None
            if to is None or not to.num:
                break
            s, z = s * turn, to
        if z.tree is None and z.v < 0 and w < 0:
            return False                                           # typed below nought: a deduction shown as one, or net cash
        return s * w < 0

    def _charged(self, y: Cell) -> bool:
        """The formula takes the figure off (=-B85*rate), and what it is worked out on is negative in this period."""
        ps = signed(y.tree) if y.tree is not None else []
        return len(ps) <= 3 and bool(ps) and ps[0][0] < 0 and any(n[0] == "r" and any(z.num and z.v < 0 for z in self.b.inside(n)) for _, n in ps)

    def _grows(self, y: Cell, w: int) -> int:
        """Which way an increase in working capital has to count, by its own formula: 0 when that can't be told."""
        ps = self._parts(y) if y.tree is not None else []
        if len(ps) < 2 or W._has(self.b.name(y), _MINUS):
            return 0
        at: dict = defaultdict(set)
        for s, c in ps:                                            # what is owed to suppliers counts the other way
            at[self.b_period(c)].add(-s if W._has(self.b.name(c), W.PAYABLE) else s)
        if None in at or len(at) != 2 or any(len(v) != 1 for v in at.values()):
            return 0
        late, early = (at[p].pop() for p in sorted(at, reverse=True))
        return 0 if late == early else w if late > 0 else -w

    def _left_out(self, t: Table, ln: Line, above: list) -> None:
        b = self.b
        need = _NEEDS.get(ln.kind, ())
        xs = [(i, x) for i, x in sorted(ln.cells.items()) if x.tree is not None and self._parts(x) and (not x.link or x.link[1] == x.sheet)]
        if not need or not xs or (t.of == "text" and len(t.lines) > 60):
            return
        for m in above:
            if m.kind not in need or W._has(m.label, _MEMO) or ln.i - m.i > 25 or W.opening(m.label) or W.closing(m.label):
                continue
            i, x = xs[-1]
            y = m.cells.get(i)
            if {q.key for q in b.reads(x)} <= {q.key for q in ln.cells.values()}:
                i, x = next(((j, q) for j, q in xs if not {z.key for z in b.reads(q)} <= {z.key for z in ln.cells.values()}), (i, None))   # a year that adds up its own quarters
                y = m.cells.get(i) if x is not None else None
            if y is None or not y.v or b.is_ratio(y):
                continue
            behind = self._behind(x, 10)
            if y.key in behind or {z.key for z in b.reads(y) if z.v and b.kind(z) == m.kind} & behind or any(z.key in behind for z in self._down(y, 2)):
                continue
            if any(b.kind(b.cells[q]) == m.kind and q[0] != x.sheet for q in behind):
                continue
            self.say("left_out", x, f"{x.f[:60]} never reads {b.called(y)} in {y.at}", f"{show(y.v, y)} of {m.label[:40]} is missing from {ln.label[:40]}", f"Take {y.at} into it")
            return

    def _quotient(self, x: Cell) -> tuple | None:
        """(top, bottom) of a formula that is one division, looking through IFERROR, IF, ROUND and '- 1'."""
        t = x.tree
        for _ in range(4):
            if t[0] == "f" and t[1] in ("IFERROR", "ROUND") and t[2]:
                t = t[2][0]
            elif t[0] == "f" and t[1] == "IF" and len(t[2]) == 3:
                t = t[2][1] if any(n[0] == "o" and n[1] == "/" for n in walk(t[2][1])) else t[2][2]
            elif t[0] == "o" and t[1] == "-" and t[3] == ("n", 1.0):
                t = t[2]
            else:
                break
        return (t[2], t[3]) if t[0] == "o" and t[1] == "/" else None

    def _quotient_as(self, x: Cell, top, low) -> str | None:
        """The formula of x with another division in the place of its own."""
        q = self._quotient(x)
        whole = next((n for n in walk(x.tree) if n[0] == "o" and n[1] == "/" and n[2] is q[0] and n[3] is q[1]), None) if q else None
        return rebuilt(x, whole, ("o", "/", top, low)) if whole is not None else None

    def _kinds(self, n) -> list:
        """[(cell, kind)] of the cells a part of a formula names."""
        return [(y, self.b.kind(y)) for m in walk(n) if m[0] == "r" for y in self.b.inside(m)[:12] if y.num]

    def ratios(self) -> None:
        b = self.b
        for t in b.tables:
            for ln in t.lines:
                for i, x in sorted(ln.cells.items()):
                    if x.tree is None:
                        continue
                    k = b.kind(x)
                    if k not in ("dscr", "icr", "leverage", "ltv", "margin", "growth", "per_share", "ownership") or W.limit(b.name(x)):
                        continue
                    q = self._quotient(x)
                    if q is None:
                        continue
                    top, low = self._kinds(q[0]), self._kinds(q[1])
                    if top and low and self._ratio(x, k, q, top, low, t, i):
                        break

    def _ratio(self, x, k, q, top, low, t, i) -> bool:
        b = self.b
        tk, lk = {kk for _, kk in top}, {kk for _, kk in low}
        name = b.name(x)[:40]
        up, down = _QUOTIENT.get(k, ((), ()))
        if up and tk <= set(down) and lk <= set(up) and not tk & lk:
            self.say("ratio_turned", x, f"{x.f[:60]} divides {b.called(top[0][0])} by {b.called(low[0][0])}", f"{name} is the other way round", "Swap the two",
                     fix=self._quotient_as(x, q[1], q[0]))
            return True
        if k == "dscr" and lk == {"interest"}:
            for ln in t.lines:
                y = ln.cells.get(i)
                if ln.kind == "repayment" and y is not None and y.v and not b.is_ratio(y):
                    self.say("ratio_part", x, f"{x.f[:60]} divides by interest alone", f"Debt service is interest and repayment, and {y.at} holds {show(y.v, y)} of repayment",
                             "Divide by interest plus repayment", fix=self._quotient_as(x, q[0], ("o", "+", q[1], ("r", x.sheet, y.r, y.c, y.r, y.c, (0, 0, 0, 0), False)))
                             if y.sheet == x.sheet and all(z.v * y.v > 0 for z, _ in low) else None)
                    return True
        if k == "margin" and lk == {"cost"} and tk <= {"gross_profit", "ebitda", "ebit", "net_income"}:
            self.say("ratio_base", x, f"{x.f[:60]} divides by {b.called(low[0][0])}", "A margin is a share of revenue, this is a mark-up on cost", "Divide by revenue")
            return True
        if k == "per_share" and lk == {"shares"} and tk == {"ev"} and " ev " not in W.norm(name) and "enterprise" not in name.lower():
            if any(b.kind(y) in ("equity_value", "net_debt", "debt") and y.sheet == x.sheet and y.num and y.v for y in b.formulas):
                self.say("ratio_base", x, f"{x.f[:60]} divides the enterprise value by the shares", "The enterprise value also belongs to the lenders", "Take the equity value, after net debt")
                return True
        if k == "ownership" and lk == {"pre_money"} and tk <= {"invested"}:
            self.say("ratio_base", x, f"{x.f[:60]} divides the investment by the value before it", "The new money is part of the company the investor then owns", "Divide by the value after the investment")
            return True
        if k == "growth" and q[0][0] in "or" and q[1][0] == "r" and len(low) == 1:
            first = q[0][2] if q[0][0] == "o" and q[0][1] == "-" else q[0]
            a = b.cells.get(first[1:4]) if first[0] == "r" and not first[7] else None
            c = low[0][0]
            same_row = a is not None and any(u is v for _, u, _ in b.place.get(a.key, ()) for _, v, _ in b.place.get(c.key, ()))
            pa, pc = (self.b_period(a), self.b_period(c)) if same_row and not W._has(b.name(x), _MEMO) else (None, None)
            if pa and pc and pa[0] == pc[0]:
                if pa[1] < pc[1]:
                    self.say("growth_turned", x, f"{x.f[:60]} compares {b.called(a)} with {b.called(c)}", "Growth is measured from the earlier period to the later one", "Swap the two")
                    return True
                if q[0][0] == "o" and pa == pc and len(top) == 2:
                    self.say("growth_turned", x, f"{x.f[:60]} divides by the later period", "Growth is measured on the period it starts from", "Divide by the earlier period")
                    return True
        if k in ("dscr", "icr", "margin", "ltv") and not W.lagged(b.name(x)):
            own = self.b_period(x)
            ps = [self.b_period(y) for y, _ in top + low]
            if own and all(p and p[0] == own[0] for p in ps):
                pt, pl = {self.b_period(y) for y, _ in top}, {self.b_period(y) for y, _ in low}
                if len(pt) == len(pl) == 1 and pt != pl and not any(W.opening(b.name(y)) or W.closing(b.name(y)) for y, _ in top + low):
                    self.say("ratio_period", x, f"{x.f[:60]} divides {b.called(top[0][0])} by {b.called(low[0][0])}", "The two are of different periods", "Take both from the same period")
                    return True
        return False

    def valuation(self) -> None:
        """The value after the last forecast year, and the discounting."""
        b = self.b
        for x in b.formulas:
            if x.tree is None:
                continue
            for n in walk(x.tree):
                if n[0] == "o" and n[1] == "/" and n[3][0] == "o" and n[3][1] == "-":
                    r, g = (b.cells.get(m[1:4]) if m[0] == "r" and not m[7] else None for m in n[3][2:4])
                    if r is None or g is None or not r.num or not g.num:
                        continue
                    kr, kg = b.kind(r), b.kind(g)
                    if kr == "growth" and kg in ("discount", "rate", "yield"):
                        self.say("terminal", x, f"{x.f[:60]} divides by growth less the discount rate", "The formula for a growing perpetuity divides by the discount rate less growth", "Swap the two")
                    elif kg == "growth" and kr in ("discount", "rate", "yield"):
                        if g.v >= r.v:
                            self.say("terminal", x, f"growth of {show(g.v, g)} is not below the discount rate of {show(r.v, r)}", "A business can't outgrow its cost of capital for ever", "Lower the long-term growth")
                        else:
                            self._perpetuity(x, n[2], g)
            self._discounting(x)

    def _perpetuity(self, x: Cell, top, g: Cell) -> None:
        b = self.b
        flows = [(y, k) for y, k in self._kinds(top) if k not in ("growth", "discount", "discount_factor", "rate") and y.key != g.key]
        grown = any(m[0] == "r" and not m[7] and b.source(b.cells[m[1:4]]).key == b.source(g).key for m in walk(top) if m[0] == "r" and m[1:4] in b.cells)
        if not flows:
            return
        y = b.source(flows[0][0])
        if self._dies(y):
            return
        for t, ln, i in b.place.get(y.key, ()):
            if t.of != "period":
                continue
            later = [j for j in t.order() if t.heads[j].period and j in ln.cells and t.heads[j].period[1] > (t.heads[i].period or (0, 10 ** 9))[1]]
            if later and not W.terminal(t.heads[i].text):
                self.say("terminal", x, f"{x.f[:60]} starts from {b.called(y)}", f"The forecast runs to {t.heads[later[-1]].text}", f"Start from {ln.cells[later[-1]].where}")
                return
        head = b.named(y)[2]
        if not grown and not W.terminal(b.name(y)) and not (head is not None and W.terminal(head.text)) and abs(g.v) > 1e-9 \
                and b.source(g).key not in self._behind(y, 3) and self.b_period(y):
            self.say("terminal", x, f"{x.f[:60]} uses the last year's flow as it stands", f"The first flow after the forecast has grown by {show(g.v, g)}", f"Multiply it by (1 + {g.where})")

    def _dies(self, y: Cell) -> bool:
        return self.b.kind(y) in ("nwc", "discount_factor")

    def _discounting(self, x: Cell) -> None:
        b = self.b
        k = b.kind(x)
        if k in ("tv_pv", "pv"):
            for n in walk(x.tree):
                if n[0] == "o" and n[1] == "*":
                    ks = self._kinds(n)
                    f = next((y for y, kk in ks if kk == "discount_factor"), None)
                    if f is None or not any(kk == "tv" for _, kk in ks):
                        continue
                    for t, ln, i in b.place.get(b.source(f).key, ()):
                        last = max((j for j in ln.cells if t.heads[j].period), default=i)
                        if t.of == "period" and t.heads[i].period and i < last and not W.terminal(t.heads[last].text):
                            self.say("discounting", x, f"{x.f[:60]} discounts the terminal value with the factor of {t.heads[i].text}", f"The terminal value stands at the end of {t.heads[last].text}",
                                     f"Use {ln.cells[last].where}")
                            return
        if k in ("ev", "npv", "value", "equity_value"):
            for s, n in terms(x.tree):
                y = b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
                if y is None or b.kind(y) != "tv" or not y.num:
                    continue
                y = b.source(y)
                others = [z for _, m in terms(x.tree) if m is not n and m[0] == "r" for z in b.inside(m)]
                if y.tree is not None and any(b.kind(z) in ("pv", "npv") or W.kind(b.section(z.sheet, z.r, z.c)) == "pv" for z in others) and not any(
                        m[0] == "o" and m[1] == "^" or m[0] == "f" and m[1] in ("PV", "NPV", "XNPV") for m in walk(y.tree)) and not any(b.kind(z) == "discount_factor" for z in b.reads(y)):
                    self.say("discounting", x, f"{x.f[:60]} adds {b.called(y)} as it stands at the end of the forecast", "The other amounts are discounted to today", "Discount the terminal value first")
                    return
        for n in walk(x.tree):
            if n[0] == "f" and n[1] == "NPV" and len(n[2]) == 2 and n[2][1][0] == "r":
                cells = [y for y in b.inside(n[2][1]) if y.num]
                spot = next(((t, i) for t, _, i in b.place.get(cells[0].key, ()) if t.of == "period"), None) if cells else None
                if spot and spot[0].heads[spot[1]].period[1:] == (0,) and cells[0].v * sum(y.v for y in cells[1:]) < 0:
                    self.say("discounting", x, f"{x.f[:60]} also discounts {b.called(cells[0])}", "NPV takes the first amount as one period away, but this one is paid today",
                             f"Add {cells[0].at} outside the NPV")

    # ---------------------------------------------------------------------------------------------- the same money, the wrong period
    def short_periods(self) -> None:
        """A yearly rate used in full in a month, a quarter or a week."""
        b = self.b
        for t in self._tables("period"):
            ps = [t.heads[i].period for i in t.order() if t.heads[i].period]
            kind = Counter(p[0] for p in ps).most_common(1)[0][0]
            step = min((q[1] - p[1] for p, q in zip(ps, ps[1:]) if q[0] == p[0]), default=0)
            per = {("M", 1): 12, ("M", 3): 4, ("M", 6): 2, ("Q", 1): 4, ("Q", 2): 2, ("W", 1): 52, ("D", 7): 52}.get((kind, step))
            if not per:
                continue
            for ln in t.lines:
                xs = [ln.cells[i] for i in t.order() if i in ln.cells and ln.cells[i].tree is not None and ln.cells[i].v]
                if ln.kind not in ("interest", "interest_income") or not xs or b.is_ratio(xs[0]):
                    continue
                x = xs[0]
                rate = [y for y in b.reads(x) if b.kind(y) in ("rate", "base_rate", "yield") and y.num]
                if len(rate) != 1 or b.source(rate[0]).f or rate[0].v < 0.02 or W._has(b.name(b.source(rate[0])), _SHORT) \
                        or any(n[0] == "n" and n[1] in (12, 4, 52, 365, 360, 2, 30, 7, 90, 91) or n[0] == "o" and n[1] in "^" for n in walk(x.tree)):
                    continue
                base = [y for y in b.reads(x) if y.key != rate[0].key and y.num and y.v]
                if any(math.isclose(abs(x.v / y.v), rate[0].v, rel_tol=1e-6) for y in base):
                    self.say("yearly_rate", x, f"{x.f[:60]} charges {show(rate[0].v, rate[0])} ({b.source(rate[0]).where}) in one {({12: 'month', 4: 'quarter', 2: 'half-year', 52: 'week'})[per]}",
                             "The rate is for a year", f"Divide it by {per}")

    # ---------------------------------------------------------------------------------------------- links and groups
    def links(self) -> None:
        """A cell that takes over a figure of another name, year or case while the right one is there."""
        b = self.b
        for x in b.formulas:
            if x.tree is None or not x.num or is_check(x):
                continue
            node, times, y = self._taken(x)
            if y is None or y.key == x.key:
                continue
            hit = self._other_year(x, y) or self._other_case(x, y) or self._other_line(x, y)
            if hit:
                said, why, right, level = hit
                to = ("r", right.sheet, right.r, right.c, right.r, right.c, (False,) * 4, False) if right is not None else None
                fix = f"={address(right, x.sheet)}" if to and x.link is not None else rebuilt(x, node, to) if to else None
                self.say("wrong_link", x, said, why, f"Link it to {right.where}" if right is not None else "Say which of the two is meant", level=level, fix=fix)

    def _spot(self, y: Cell) -> tuple | None:
        return next(iter(self.b.place.get(y.key, ())), None)

    def _other_year(self, x: Cell, y: Cell) -> tuple | None:
        lab, _, head = self.b.named(x)
        spot, yhead = self._spot(y), self.b.named(y)[2]
        year, how = W.year_named(lab) if not (head is not None and head.period) else (None, "")
        if year is None or how == "other" or not spot or spot[0].of != "period" or yhead is None or not yhead.period or yhead.period[0] != "Y":
            return None
        ln, late = spot[1], yhead.period[1] - year
        if how == "start" and not W.opening(ln.label):             # a year opens with what the year before closed with
            if late != 0 or not W.closing(ln.label):
                return None
            right = next((ln.cells[i] for i, h in spot[0].heads.items() if h.period == ("Y", year - 1) and i in ln.cells), None)
            return (f"it takes {y.where}, what {yhead.text} closed with", f"Its name says the start of {year}", right, "question") if right is not None else None
        if late == 0 or how != "start" and W.lagged(lab):
            return None
        right = next((ln.cells[i] for i, h in spot[0].heads.items() if h.period == ("Y", year) and i in ln.cells), None)
        if right is None:
            return None
        said = f"it takes {y.where}, the figure of {yhead.text}", f"Its name says {year}"
        return (*said, right, None) if how and self._same_item(lab, ln.label) else (*said, None, "question")      # "Net 2027" is Net of 2027; in "Profit under the 2026 tax law" the year can belong to something else

    @staticmethod
    def _same_item(label: str, line: str) -> bool:
        """Nothing is left of a label but the name of the line it reads, once its period is taken out: "Sales in March" over the row Sales."""
        own = frozenset(w for w in W.tokens(label) if w not in W._MONTHS and not W.years(w))
        return bool(own) and own <= W.tokens(line)

    def _other_case(self, x: Cell, y: Cell) -> tuple | None:
        b = self.b
        lab, _, head = b.named(x)
        ylab, _, yhead = b.named(y)
        spot = next(((t, ln, i) for t, ln, i in b.place.get(y.key, ()) if t.of == "case"), None)
        if spot and yhead is not None and yhead.case and head is not None and head.case and yhead.case != head.case and y.sheet != x.sheet \
                and "named" not in (yhead.case, head.case) and not W.tokens(head.text) & W.tokens(ylab):
            right = next((spot[1].cells[i] for i, h in spot[0].heads.items() if (h.text == head.text or h.case == head.case != "named") and i in spot[1].cells), None)
            if right is not None:
                return f"it takes {y.where}, the figure of the case '{yhead.text[:30]}'", f"It stands under '{head.text[:30]}'", right, None
        said = f"{lab} | {head.text}" if head is not None and not head.period and head.text not in lab else lab
        if spot:
            t, ln, i = spot
            named = [j for j, h in t.heads.items() if j in ln.cells and _names_case(lab, h.text, h.case)] if not W._has(t.heads[i].text, _CHOSEN) else []
            if y.tree is not None and any(ln.cells[j] in b.reads(y) for j in named):
                named = []                                         # the cell that picks one of the cases
            if len(named) == 1 and named[0] != i and not _names_case(said, t.heads[i].text, t.heads[i].case) and ln.cells[named[0]].key != x.key and x.key not in {c.key for c in ln.cells.values()}:
                return f"it takes {y.where}, the figure of '{t.heads[i].text[:30]}'", f"Its name says '{t.heads[named[0]].text[:30]}'", ln.cells[named[0]], None
        if y.sheet == x.sheet:
            return None
        # a sheet for each case, or for each company: "Downside: net profit" takes the cell of the sheet Base
        said = f"{said} | {b.section(*x.key)}"
        if _names_sheet(said, y.sheet):
            return None
        for sh in b.sheets:
            z = b.cells.get((sh, y.r, y.c))
            if sh in (y.sheet, x.sheet) or z is None or not z.num or not _names_sheet(said, sh) or b.name(z) != b.name(y) or not b.name(y):
                continue
            return f"it takes {y.where}, from the sheet '{y.sheet[:30]}'", f"Its name says '{sh[:30]}'", z, None
        return None

    def _other_line(self, x: Cell, y: Cell) -> tuple | None:
        b = self.b
        lab, ylab = b.named(x)[0], b.named(y)[0]
        a, c = W.tokens(lab), W.tokens(ylab)
        k, yk = W.kind(lab), W.kind(ylab)
        other = bool(k and yk and _family(k) != _family(yk))
        if not a or not c or not other and (W.lagged(lab) and not W.closing(lab) or W.lagged(ylab) and not W.opening(ylab)):
            return None
        if not other and (W.opening(lab) and not W.opening(ylab) or W.closing(ylab) and not W.closing(lab)):
            return None                                            # a period opens with what the one before closed with
        col = self._named_down(y.sheet, y.c)
        def others(key) -> Iterator:
            return (z for z in col.get(key, ()) if z.r != y.r and z.key != x.key)
        same = list(islice(others(a), 2))
        right = next(others((a, k)), None)
        if not yk and W.tokens(b.section(*y.key)) & a or right is not None and (right.sheet, right.r) == (x.sheet, x.r):
            return None                                            # "Result" under "Solver: the WACC that gives the market price"
        if W.total(lab) and right is not None and y.tree is not None and right.key in {z.key for z in b.reads(y)} and any(z.r == y.r and z.c != y.c and z.sheet == y.sheet for z in b.reads(y)):
            return None                                            # "Total sales from 2025" out of the running total of sales
        if not other and right is not None and any(z.tree is not None and z is not x and b.source(z) is b.source(right) for z in b.by_sheet[x.sheet][x.r].values()):
            return None                                            # the row holds the right figure too, beside another one: "Model" and "Market needs"
        free = right is not None and x.key not in self._behind(right, 4) and not _same(right.v, x.v)
        if not a & c and k and yk and k != yk and free:
            return f"it takes {b.called(y)} from {y.where}", f"{b.called(right)} stands in {right.where}", right, None
        if free and len(same) == 1 and a != c and not a <= c and not c <= a and y.key not in self._behind(right, 4):
            return f"it takes {b.called(y)} from {y.where}", f"{b.called(right)} stands in {right.where}", right, "fault" if y.sheet != x.sheet else "question"
        hit = self._other_measure(x, y, lab, ylab, k, yk, right if free else None)
        if hit or a & c or not k or not yk or k == yk or x.sheet == y.sheet or not x.v or same:
            return hit
        near = [z for z in others(k) if W.tokens(b.name(z)) & a and not b.is_ratio(z)]
        if len(near) == 1 and k in W.MONEY and yk in W.MONEY and x.key not in self._behind(near[0], 4) and near[0].key not in self._behind(y, 2) and not _same(near[0].v, x.v):
            return f"it takes {b.called(y)} from {y.where}", f"{b.called(near[0])} stands in {near[0].where}", near[0], "question"
        return None

    def _named_down(self, sh: str, c: int) -> dict:
        """The figures of a column from the top: {the words of the name: [cells], (the words, the measure in them): [cells], the measure of the row: [cells]}."""
        if not hasattr(self, "_named_in"):
            self._named_in: dict = {}
        if (sh, c) not in self._named_in:
            got = self._named_in[sh, c] = defaultdict(list)
            for z in self.b.down(sh, c):
                if z.num:
                    name = self.b.name(z)
                    for key in (W.tokens(name), (W.tokens(name), W.kind(name)), self.b.kind(z)):
                        got[key].append(z)
        return self._named_in[sh, c]

    def _other_measure(self, x: Cell, y: Cell, lab: str, ylab: str, k: str, yk: str, right) -> tuple | None:
        """A name in per cent over an amount, or the name of an amount over a rate."""
        b = self.b
        own = b.unit(x)[0]
        if not k or not ylab or self._per(x) or self._per(y) or not y.v:
            return None
        rate = k in _PURE and not b.unit(x)[1] or own == "pct" and " % " in W.norm(f"{lab} {b.row_name(*x.key)[1]}")
        if rate and yk in W.MONEY and not b.is_ratio(y) and abs(y.v) >= 5:
            return f"it takes {b.called(y)} from {y.where} ({show(y.v, y)}), an amount", "Its name says a rate", right, "question" if right is None else "fault"
        if k in W.MONEY and (yk in _PURE | {"margin", "growth", "days"} or b.unit(y)[0] == "pct" or W._has(ylab, _PART)) and (b.is_ratio(y) or y.typed and abs(y.v) < 1) and own not in ("pct", "x") and "%" not in str(x.fmt) \
                and abs(y.v) <= 20 and not W.tokens(lab) & W.tokens(ylab):  # a row "Tax" may hold the tax rate
            return f"it takes {b.called(y)} from {y.where} ({show(y.v, y)}), a rate", "Its name says an amount", right, "question" if right is None else "fault"
        return None

    def groups(self) -> None:
        """A group total over the sheets of its companies that leaves one of them out."""
        b = self.b
        for x in b.formulas:
            if x.tree is None:
                continue
            ts = terms(x.tree)
            at = {n[2:4] for s, n in ts if n[0] == "r" and not n[7]}
            used = [n[1] for s, n in ts if n[0] == "r" and not n[7]]
            if len(ts) < 2 or len(used) != len(ts) or len(at) != 1 or len(set(used)) != len(used) or x.sheet in used:
                continue
            r, c = next(iter(at))
            lab = b.name(b.cells[used[0], r, c]) if (used[0], r, c) in b.cells else ""
            for sh in b.sheets:
                y = b.cells.get((sh, r, c))
                if sh in used or sh == x.sheet or y is None or not y.num or not y.v or not lab or b.name(y) != lab or W.total(sh) or W._has(sh, _GROUP) or W.case(sh):
                    continue
                if x.key in {z.key for z in b.reads(y)} or not self._alike(sh, used[0]):
                    continue
                self.say("group_part", x, f"{x.f[:60]} leaves out {sh}", f"{y.where} holds {show(y.v, y)} of the same line", f"Add {y.where}", fix=f"{x.f}+{address(y, x.sheet)}" if all(s > 0 for s, _ in ts) else None)
                break

    def _alike(self, s1: str, s2: str) -> bool:
        if not hasattr(self, "_first_words"):
            self._first_words = defaultdict(set)                   # {sheet: the words of its first two columns}
            for (sh, r, c), x in self.b.cells.items():
                if c <= 2 and isinstance(x.v, str):
                    self._first_words[sh].add((r, c, x.v))
        a, c = (self._first_words.get(s, set()) for s in (s1, s2))
        return len(a & c) >= 0.7 * max(1, min(len(a), len(c))) and len(a & c) >= 3

    def pairs(self) -> None:
        """Totals that have to meet."""
        b = self.b
        on, said = defaultdict(list), lru_cache(None)(W._has)
        for x in b.formulas + [c for c in b.cells.values() if c.typed]:
            if x.num:
                on[x.sheet].append(x)
        for sh in b.sheets:
            for u, v, what in _MEET:
                z = [x for x in on[sh] if said(b.name(x), v)]
                a = [x for x in on[sh] if said(b.name(x), u) and not said(b.name(x), v)] if z else []
                for x in a:
                    y = next((y for y in z if (y.c == x.c or y.r == x.r) and not b.is_ratio(y)), None) or (z[0] if len(z) == len(a) == 1 else None)
                    if y is not None and not b.is_ratio(x) and abs(x.v - y.v) > max(0.01, 1e-3 * abs(x.v)):
                        self.say("not_equal", y, f"it is {show(y.v, y)} while {b.called(x)} ({x.at}) is {show(x.v, x)}", f"{what} have to be equal ({show(abs(x.v - y.v))} apart)", "Find the line that is missing or wrong")
                        if self.out and self.out[-1]["rule"] == "not_equal" and self.out[-1]["where"] == y.where:
                            self.out[-1]["pair"] = (y.key, x.key)
                        break

    def text_numbers(self) -> None:
        """Numbers stored as text: a sum passes over them in silence, and a calculation may stop at them."""
        b, rows = self.b, {}
        for x in list(b.cells.values()):
            if x.f or not isinstance(x.v, str) or len(x.v) > 24 or not any(ch.isdigit() for ch in x.v):
                continue
            t = x.v.translate(_ARABIC_MARKS).replace(",", "").replace("\u00a0", "").replace("\u202f", "").replace(" ", "").strip("$€£%()+-")
            if not t.replace(".", "", 1).isdigit() or W.period(x.v) or x.c == min(b.by_sheet[x.sheet][x.r]):
                continue
            readers = [y for y in b.readers(x.key) if y.tree is not None]
            use = next((y for y in readers if any(n[0] == "f" and n[1] in ("SUM", "AVERAGE", "SUMPRODUCT", "NPV", "IRR") for n in walk(y.tree))), None)
            near = [y for y in (b.cells.get((x.sheet, x.r, x.c + d)) for d in (-1, 1)) if y is not None and y.num] + [
                y for y in (b.cells.get((x.sheet, x.r + d, x.c)) for d in (-1, 1)) if y is not None and y.num]
            why = f"{use.where} passes over it" if use is not None and near else ""
            if not why and not re.fullmatch(r"0\d+", x.v.strip()) and len(t) < 12:      # 0410 is a code
                use = next((y for y in readers if self._works_with(y, x)), None)
                why = f"{use.where} works with it: a sum passes over text, and a calculation can stop at it with #VALUE!" if use is not None else ""
            if why:
                rows.setdefault((x.sheet, x.r), []).append((x, why, _as_number(x.v, near)))
        for hits in rows.values():
            for x, why, v in hits if len(hits) < 3 else hits[:1]:  # a whole row of them is one finding
                more = f", like {len(hits) - 1} more cells of this row up to {hits[-1][0].at}" if len(hits) > 2 else ""
                self.say("text_number", x, f"'{x.v[:20]}' is text, not a number{more}", why, f"Type {'them' if more else 'it'} as {'numbers' if more else 'a number'}", fix=v)

    def _works_with(self, y: Cell, x: Cell, far: int = 3) -> bool:
        """The formula y takes the cell x for a number: it adds, multiplies or compares it with one. A key to look up, a word to join and a switch do not
        count. A link, and an IF or CHOOSE that picks the cell, hand it on to their own readers."""
        def it(n) -> bool:
            if n[0] == "r":
                return n[1:4] == x.key if not n[7] else far < 3 and n[1] == x.sheet and n[2] <= x.r <= n[4] and n[3] <= x.c <= n[5]
            return n[0] == "f" and n[1] in ("IF", "CHOOSE", "IFERROR") and any(it(a) for a in (n[2] if n[1] == "IFERROR" else n[2][1:]))
        def number(n) -> bool:
            z = self.b.cells.get(n[1:4]) if n[0] == "r" and not n[7] else None
            return n[0] in "nu" or z is not None and z.num or n[0] == "o" and n[1] in "+-*/^" or n[0] == "f" and n[1] in _OF_NUMBERS
        if it(y.tree):
            return far > 0 and any(self._works_with(z, y, far - 1) for z in self.b.readers(y.key)[:20] if z.tree is not None)
        for n in walk(y.tree):
            if n[0] == "u" and it(n[2]) or n[0] == "o" and n[1] in "+-*/^" and (it(n[2]) or it(n[3])):
                return True
            if n[0] == "o" and n[1] in ("=", "<>", "<", ">", "<=", ">=") and (it(n[2]) and number(n[3]) or it(n[3]) and number(n[2])):
                return True
            if n[0] == "f" and n[1] in _OF_NUMBERS and any(it(a) for a in n[2]):
                return True
        return False

    def variances(self) -> None:
        """Actual against budget: one row the other way round, or measured on the actual."""
        b = self.b
        self._slips()
        for x in b.formulas:
            self._base(x)
        for t in self._tables("text", "case", "period"):
            if t.down or len(t.lines) < 2:
                continue
            for i, h in t.heads.items():
                xs = [(ln, ln.cells[i]) for ln in t.lines if i in ln.cells and ln.cells[i].tree is not None]
                if h.period or len(xs) < 4 or t.of == "period" and W.total(h.text):
                    continue
                shapes = {x.key: _shape(x.tree, x) for _, x in xs}
                (top, n), = Counter(shapes.values()).most_common(1)
                odd = [(k, ln, x) for k, (ln, x) in enumerate(xs) if shapes[x.key] != top]
                if len(odd) == 1 and n >= 4 and n == len(xs) - 1 and 0 < odd[0][0] < len(xs) - 1 and "R" in top:
                    k, ln, x = odd[0]
                    y = xs[k - 1][1]
                    if not W.total(ln.label) and not W._has(ln.label, _MEMO) and _shape(x.tree, None) != "N" and len(_steps(x)) == len(_steps(y)) and not self._of_another_kind(x, y):   # with one more figure in it, a row can be meant so
                        turned = unsigned(x.tree) == unsigned(y.tree)
                        self.say("odd_row", x, f"{x.f[:60]} is not worked out like the rows around it", f"{y.at} is {y.f[:60]}", "Use the same formula in every row" + (", or say that this row counts the other way" if turned else ""), level="question" if turned else None,
                                 fix=copied(x, y, next((z for _, z in xs if z is not y and shapes[z.key] == top), None)))

    def _slips(self) -> None:
        """One cell of a column, or of a row of cases, that reads its neighbours' cells in another place or with a turned sign: the figures it
        works with are the same as beside it, so nothing explains the difference."""
        b = self.b
        for sh in b.sheets:
            lines: dict = defaultdict(list)
            for r, row in b.by_sheet[sh].items():
                for c, x in row.items():
                    if x.tree is not None and x.r == r and x.c == c and not x.link:
                        lines["down", c].append((r, x))
                        h = b.header(sh, r, c)
                        if h is None or not h.period:
                            lines["across", r].append((c, x))
            for (way, _), xs in lines.items():
                xs.sort(key=lambda p: p[0])
                run: list = []
                for at, x in [*xs, (10 ** 9, None)]:
                    if run and (x is None or at != run[-1][0] + 1):
                        self._slip([y for _, y in run])
                        run = []
                    run.append((at, x))

    @staticmethod
    def _of_another_kind(x: Cell, y: Cell) -> bool:
        """The same cells, but compared the other way round or put together by another function: a floor beside a ceiling, an average of staff beside
        sums of money. Each line of a list has its own."""
        def what(z):
            return [n[1] for n in walk(z.tree) if n[0] == "f" or n[0] == "o" and n[1] in ("<", ">", "<=", ">=", "=", "<>")]
        return what(x) != what(y)

    def _slip(self, run: list) -> None:
        if len(run) < 4:
            return
        far = [_far(x) for x in run]
        for k, x in enumerate(run):
            lo, hi = max(0, k - 3), min(len(run), k + 4)
            near = [far[j] for j in range(lo, hi) if j != k]
            top, n = Counter(near).most_common(1)[0]
            if n < 3 or far[k] == top or far.count(far[k]) > 1 or n < len(near) and k not in (0, len(run) - 1) and (far[k - 1] != top or far[k + 1] != top):
                continue
            y = run[k - 1] if k and far[k - 1] == top else run[k + 1] if k + 1 < len(run) and far[k + 1] == top else None
            if y is None or W.total(self.b.name(x)) or W._has(self.b.name(x), _MEMO):
                continue
            aside = [self.b.cells.get((x.sheet, x.r + dr, x.c + dc)) for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)) if (abs(x.r - y.r), abs(x.c - y.c)) != (abs(dr), abs(dc))]
            if any(z is not None and z.tree is not None and z.refs and _far(z) == far[k] for z in aside):
                continue                                           # the last total of a column belongs to its row
            slipped = _shape(x.tree) == _shape(y.tree) and x.tree[0] != "r" and not is_check(x)
            turned = bool(x.refs) and Counter(_steps(x)) == Counter(_steps(y)) and [n for n in walk(x.tree) if n[0] in "ns"] == [n for n in walk(y.tree) if n[0] in "ns"]
            if not (slipped or turned) or slipped and not turned and not self._one_step(x, y) or self._of_another_kind(x, y):
                continue
            down = x.c == y.c                                      # another line of the statement: a cost can count the other way than sales
            put = copied(x, y, next((z for z, f in zip(run, far) if f == top and z is not y), None))
            more = [z for z in self._cells_of(put, x) if z not in {q.key for q in self.b.reads(x)}]
            if slipped and more and not any(z in self.b.cells and self.b.cells[z].num for z in more):
                continue                                           # nothing stands where it would read: a growth has no first year
            twice = down and slipped and len({n[1:6] for n in x.refs}) < len({n[1:6] for n in y.refs})      # the same figure for two cases
            self.say("odd_row", x, f"{x.f[:60]} is not worked out like the cells beside it", f"{y.at} is {y.f[:60]}", "Use the same formula in both" + (", or say why this one differs" if down and turned else ""), level="question" if down and turned or twice else None, fix=put)
            return

    def _one_step(self, x: Cell, y: Cell) -> bool:
        """The two formulas differ in one relative reference, which in the odd one points into its own row or column block."""
        a, c = _steps(x), _steps(y)
        diff = [(p, q) for p, q in zip(a, c) if p != q]
        return len(a) == len(c) and len(diff) == 1 and diff[0][0][0] == diff[0][1][0] == x.sheet and not any(diff[0][0][2])

    def _base(self, x: Cell) -> None:
        """A variance in per cent of the actual."""
        b = self.b
        if x.tree is None or not W._has(b.called(x) + " " + (b.header(*x.key).text if b.header(*x.key) else ""), _VAR):
            return
        q = self._quotient(x)
        low = [b.cells.get(m[1:4]) for m in walk(q[1]) if m[0] == "r" and not m[7]] if q is not None else []
        if len(low) != 1 or low[0] is None or not low[0].num:
            return
        y = low[0]
        def said(z):
            h = b.header(*z.key)
            return f"{b.called(z)} {h.text if h else ''}"
        if W.actual(said(y)) and not W.budget(said(y)) and any(W.budget(said(z)) for u, _ in self._kinds(q[0]) for z in [u, *b.reads(u)]):
            k = (x.sheet, x.c)
            if k not in self._based:
                self._based.add(k)
                self.say("ratio_base", x, f"{x.f[:60]} divides by {said(y).strip()[:40]}", "A variance is measured against the budget", "Divide by the budget")

    # ---------------------------------------------------------------------------------------------- inputs
    def inputs(self) -> list:
        """The typed figures that formulas read, or that stand where such figures stand."""
        if not hasattr(self, "_inputs"):
            self._inputs = [x for x in self.b.cells.values() if x.typed and not W.period(x.v) and not (x.v == int(x.v) and 0 <= x.v <= 60 and W.step(self.b.name(x))) and self.b.is_read(x.key)]
        return self._inputs

    def solved(self) -> None:
        """An assumption with seven digits among round ones: worked out backwards from the answer."""
        b = self.b
        by = defaultdict(list)
        for x in self.inputs():
            if b.kind(x) in _ASSUMED:
                by[x.sheet].append(x)
        for xs in by.values():
            fine = [x for x in xs if digits(x.v) >= 5]
            if len(xs) < 3 or len(fine) > max(1, len(xs) // 5):
                continue
            for x in fine:
                said = b.beside(x)
                head = b.named(x)[2]
                hit = self._lands(x)
                if W._has(f"{said} {b.name(x)} {b.section(*x.key)}", _MEASURED) and not (hit and digits(x.v) >= 7) or W._has(f"{x.sheet} {head.text if head is not None else ''}", _REFER) or head is not None and W.actual(head.text):
                    continue
                if digits(x.v) >= 6 or hit:
                    self.say("solved", x, f"{b.name(x)[:40] or 'this input'} is typed as {x.v * 100:.6g}%" if b.unit(x)[0] == "pct" else f"{b.name(x)[:40] or 'this input'} is typed as {x.v:.8g}",
                             (f"With it {b.called(hit)} ({hit.where}) lands on {show(hit.v, hit)}, so it looks solved from the answer" if hit else
                              "The other assumptions beside it are round, so it was worked out somewhere, and the file doesn't show where"), "Use a figure that can be supported and let the answer follow, or say what it was solved for")

    def _lands(self, x: Cell) -> Cell | None:
        """A result that the input takes to a round figure."""
        for y in self._down(x, 6):
            if y.num and y.v and not is_check(y) and digits(y.v, 7) <= 3 and self.b.kind(y) != self.b.kind(x) and self.b.kind(y) in ("irr", "moic", "npv", "ev", "equity_value", "per_share", "dscr", "leverage", "icr", "ltv", "margin", "ebitda"):
                return y
        return None

    def dead(self) -> None:
        """An assumption that nothing reads, while the figure it should drive is worked out without it."""
        b = self.b
        live = {(x.sheet, x.c) for x in self.inputs()}
        count = Counter((x.sheet, x.c) for x in self.inputs())
        made = {b.kind(x) for x in b.formulas}
        typed = Counter((y.sheet, y.c) for y in b.cells.values() if y.typed and not W.period(y.v))
        called, idle = defaultdict(list), []
        for y in self.inputs():
            called[b.kind(y), W.tokens(b.name(y))].append(y)
        for x in b.cells.values():
            if not x.typed or not x.v or x.v == int(x.v) and 1900 <= x.v <= 2100 or b.is_read(x.key) or self.b_period(x) or not b.name(x):
                continue
            k, lab = b.kind(x), b.name(x)
            if W._has(lab + " " + b.section(*x.key), _MEMO + _REFER) or W.actual(lab) or W.years(lab) or W._has(f"{x.sheet} {b.beside(x)}", _REFER + W.CHECK):
                continue
            if any((y := b.cells.get((x.sheet, x.r + d, x.c))) is not None and y.typed and y.num and x.v == y.v - d and x.v == int(x.v) and
                   (z := b.cells.get((x.sheet, x.r + 2 * d, x.c))) is not None and z.typed and z.num and y.v == z.v - d for d in (-1, 1)):
                continue                                           # 31, 32, 33: the number of a line in its list
            if self._typed_over(x):
                continue                                           # the figure typed in its row is what to look at, not this input
            if self._typed_instead(x, k):
                continue
            if k not in _DRIVES or W.limit(lab) or not set(_DRIVES[k]) & made or (x.sheet, x.c) not in live or count[x.sheet, x.c] < 4 or count[x.sheet, x.c] < 0.6 * typed[x.sheet, x.c]:
                if self._limit_typed(x, lab):
                    continue
                if not W.limit(lab):                               # a limit that nothing compares with is there to be read
                    idle.append(x)
                continue
            twin = next((y for y in called[k, W.tokens(lab)] if y.key != x.key), None)
            self.say("dead_input", x, "no formula reads this assumption", f"Changing it changes nothing in the model{', which reads ' + twin.where + ' instead' if twin else ''}",
                     "Link it to the figure it should drive, or take it out", level="question" if self._noted(x) not in ("", _COLOUR) else "fault")

        self._idle(idle)

    def _limit_typed(self, x: Cell, lab: str) -> bool:
        """"Least margin wanted" of 15% that nothing reads, and =IF(B4>0.2,"Yes","No") under "Margin is above the least wanted"."""
        said = W.tokens(lab)
        for y in self.b.formulas if len(said) >= 2 else ():
            if y.tree is None or len(W.tokens(self.b.name(y)) & said) < 2 or not any(n[0] == "o" and n[1] in ("<", ">", "<=", ">=") for n in walk(y.tree)):
                continue
            node = [n for m in walk(y.tree) if m[0] == "o" and m[1] in ("<", ">", "<=", ">=") for n in m[2:4] if n[0] == "n" and n[1] not in (0, 1)]
            if len(node) == 1:
                ref = ("r", x.sheet, x.r, x.c, x.r, x.c, (True,) * 4, False)
                self.say("dead_input", y, f"{y.f[:60]} compares with a typed {node[0][1]:g}", f"{lab} is {show(x.v, x)} in {x.where}, and nothing reads it", f"Compare with {x.where}", fix=rebuilt(y, node[0], ref))
                return True
        return False

    def _idle(self, xs: list) -> None:
        """Labelled figures of a block of inputs that no formula reads: what they were typed for is not in the model, or not any more."""
        b, inputs, told = self.b, defaultdict(list), {f["where"] for f in self.out}
        gone = defaultdict(list)
        for x in xs:
            gone[x.sheet, x.c].append(x)
        keys = {x.key for x in xs}
        for y in b.cells.values() if xs else ():
            if (y.sheet, y.c) in gone and y.typed and (y.key in keys or y.v and not W.period(y.v) and b.row_name(*y.key)[0] and not any(t.of == "period" for t, _, _ in b.place.get(y.key, ()))):
                inputs[y.sheet, y.c].append(y)
        for at, dead in gone.items():
            used = [y for y in inputs[at] if b.is_read(y.key)]
            for x in dead if len(dead) <= max(1, len(used) // 3) and 4 <= len(used) <= 60 else ():       # a list of hundreds is data, not a block of inputs
                if any(abs(y.r - x.r) <= 3 for y in used) and x.where not in told and not any(t.of == "period" for t, _, _ in b.place.get(x.key, ())):
                    self.say("dead_input", x, "no formula reads this figure", "The figures beside it drive the model, and changing this one changes nothing", "Link it to what it should drive, or say that it is there to be read", level="question")

    def _typed_over(self, x: Cell) -> bool:
        """The lines on both sides work a figure out from the cells beside this one, and in this line that figure is typed."""
        b, told = self.b, {f["where"] for f in self.out if f["rule"] in ("typed", "odd_one")}
        for down in (True, False):
            def at(k, q=None):
                return b.cells.get((x.sheet, x.r + k, x.c if q is None else q) if down else (x.sheet, x.r if q is None else q, x.c + k))
            near = [(k, at(k)) for k in (-1, 1, -2, 2)]
            hits = defaultdict(list)
            for k, y in near:
                for z in b.readers(y.key)[:12] if y is not None and y.typed else ():
                    if z.sheet == x.sheet and (z.r == y.r if down else z.c == y.c) and z.tree is not None:
                        hits[z.c if down else z.r].append((k, z))
            for q, zs in hits.items():
                own = at(0, q)
                if len(zs) < 2 or own is None or not own.typed or own.f is not None:
                    continue
                if own.where not in told:
                    (k, z), fix = zs[0], copied(own, zs[0][1])
                    note = self._noted(own)
                    self.say("typed", own, f"{show(own.v, own)} is typed where {z.at} has a formula", f"{f'A note says {note}. ' if note not in ('', _COLOUR) else ''}{z.at} is {z.f[:60]}, so {x.at} drives nothing in this line",
                             "Say whether it is meant to stay", level="question", fix=fix)
                return True
        return False

    def _typed_instead(self, x: Cell, k: str) -> bool:
        """The figure of an assumption that nothing reads is typed into the formulas it should drive: 1.15 for a growth of 15%."""
        b = self.b
        if not hasattr(self, "_typed_in"):
            self._typed_in = defaultdict(list)                     # {figure: the formulas that hold it}
            self._typed_checks = defaultdict(list)                 # {figure: the checks that hold it}
            self._typed_hits: dict = {}
            self._typed_by = defaultdict(lambda: defaultdict(list))      # {figure: {measure or word of the name: the numbers of those formulas in that list}}
            for y in b.formulas:                                   # a check compares with figures of its own
                if y.tree is None:
                    continue
                checks = is_check(y) or W.names_check(f"{y.sheet} {b.name(y)}")
                for v in {v for _, v in _figures(y.tree)}:
                    if checks:
                        self._typed_checks[v].append(y)
                    for word in () if checks else (("kind", b.kind(y)), *W.tokens(b.name(y))):
                        self._typed_by[v][word].append(len(self._typed_in[v]))
                    if not checks:
                        self._typed_in[v].append(y)
        ways = [("", x.v)] + ([("1+", 1 + x.v), ("1-", 1 - x.v)] if 0 < abs(x.v) < 1 else [])
        for sign, v in ways:
            v = float(f"{v:.12g}")
            if v not in self._typed_in or v in (0, 1, -1, 12):
                continue
            asked = v, k, W.tokens(b.name(x)), x.v, x.sheet        # the rows of a list ask the same
            if asked not in self._typed_hits:
                held, by = self._typed_in[v], self._typed_by[v]
                near = {n for word in (*(("kind", j) for j in _DRIVES.get(k, ())), *asked[2]) for n in by.get(word, ())}
                self._typed_hits[asked] = [y for n in sorted(near) for y in [held[n]] if y.v != x.v or y.sheet != x.sheet]
            hits = self._typed_hits[asked]
            sure, head = bool(hits), b.named(x)[2]
            if not hits and v not in _COMMON and not sign and not (head is not None and head.case):
                if (v, x.v, x.sheet) not in self._typed_hits:      # no word says so, but a figure like 0.0575 or 310 rarely stands in a formula by chance
                    self._typed_hits[v, x.v, x.sheet] = [y for y in self._typed_in[v] if y.v != x.v or y.sheet != x.sheet]
                hits = self._typed_hits[v, x.v, x.sheet]
            if not hits:
                continue
            y, at = hits[0], address(x, hits[0].sheet).rpartition("!")
            to = f"{at[0]}{at[1]}${letters(x.c)}${x.r}"
            node = [n for n, u in _figures(y.tree) if u == v]
            ref = ("r", x.sheet, x.r, x.c, x.r, x.c, (True,) * 4, False)
            fix = rebuilt(y, node[0], ref if not sign else ("o", sign[1], ("n", 1.0), ref)) if len(hits) == len(node) == 1 else None
            also = [z.at if z.sheet == y.sheet else z.where for z in hits[1:5]]
            more = f", like {', '.join(also)}{f' and {len(hits) - 5} more' if len(hits) > 5 else ''}" if also else ""
            self.say("dead_input", x, "no formula reads this assumption", f"{y.where} has {v:g} typed in it instead ({y.f[:60]}){more}, so changing the assumption changes nothing",
                     f"Put {f'({sign}{to})' if sign else to} in place of {v:g}", level="question" if not sure or self._noted(x) not in ("", _COLOUR) else "fault", fix={"cell": y.where, "formula": fix} if fix else None)
            return True
        return False


# ------------------------------------------------------------------------------------------------ small parts
_MADE = {  # what raises (1) and lowers (-1) a measure when it is a plain sum
    "gross_profit": {"revenue": 1, "cost": -1}, "ebitda": {"revenue": 1, "gross_profit": 1, "cost": -1, "rent": -1, "vacancy": -1, "ebit": 1, "da": 1},
    "ebit": {"ebitda": 1, "gross_profit": 1, "da": -1, "cost": -1, "revenue": 1}, "ebt": {"ebit": 1, "ebitda": 1, "interest": -1, "da": -1, "interest_income": 1},
    "net_income": {"ebt": 1, "ebit": 1, "tax": -1, "interest": -1}, "nopat": {"ebit": 1, "tax": -1},
    "fcf": {"ebitda": 1, "nopat": 1, "net_income": 1, "da": 1, "capex": -1, "tax": -1, "nwc_change": -1}, "cfads": {"ebitda": 1, "capex": -1, "tax": -1, "nwc_change": -1},
    "cash_flow": {"net_income": 1, "da": 1, "capex": -1, "nwc_change": -1},
    "equity_value": {"ev": 1, "debt": -1, "net_debt": -1, "cash": 1, "minority": -1}, "net_debt": {"debt": 1, "cash": -1}, "ev": {"equity_value": 1, "net_debt": 1, "debt": 1, "cash": -1},
    "post_money": {"pre_money": 1, "invested": 1}, "pre_money": {"post_money": 1, "invested": -1}, "debt_service": {"interest": 1, "repayment": 1}}
_NEEDS = {"ebitda": ("cost", "rent"), "gross_profit": ("cost",), "ebit": ("da",), "ebt": ("interest",), "net_income": ("tax",), "fcf": ("capex",), "cfads": ("capex", "tax"),
          "equity_value": ("debt", "net_debt")}
_EARN = ("cfads", "ebitda", "cash_flow", "fcf", "ebit")
_QUOTIENT = {"dscr": (_EARN, ("debt_service", "interest", "repayment")), "icr": (_EARN, ("interest", "debt_service")), "leverage": (("debt", "net_debt"), ("ebitda",)),
             "ltv": (("debt", "net_debt"), ("value", "collateral", "ev", "asset")), "margin": (("ebitda", "gross_profit", "ebit", "net_income"), ("revenue",))}
_ASSUMED = frozenset(("growth", "margin", "discount", "exit_multiple", "entry_multiple", "multiple", "rate", "price", "occupancy", "vacancy", "volume", "churn", "tax_rate", "recovery",
                      "capex", "probability", "entry_price", "haircut", "yield"))
_DRIVES = {"growth": ("revenue", "cost"), "margin": ("ebitda", "gross_profit", "ebit"), "tax_rate": ("tax", "nopat"), "rate": ("interest",), "discount": ("npv", "ev", "pv", "discount_factor", "tv_pv"),
           "exit_multiple": ("ev", "equity_value", "tv"), "days": ("nwc", "nwc_change"), "price": ("revenue",), "volume": ("revenue",), "occupancy": ("revenue",), "vacancy": ("revenue", "ebitda"),
           "capex": ("fcf", "cfads", "cash_flow"), "churn": ("revenue", "volume")}
_DRAWN = W._phrases("drawn|repaid|drawn and repaid|flow|tire|rembourse|مسحوب|مسدد")
_EITHER = frozenset(("ebitda", "ebit", "ebt", "gross_profit", "net_income", "nopat", "fcf", "net_debt", "net_cash", "cash", "ev", "equity_value"))     # below nought in earnest
_CHANGE = W._phrases("change|variance|difference|growth|increase|decrease|movement|variation|ecart|check|per|التغير|الفرق")
_SHARES = ("rate", "base_rate", "growth", "margin", "tax_rate", "discount", "probability", "vacancy", "haircut", "churn", "lgd", "recovery", "yield", "occupancy")
_OF_A_WHOLE = frozenset(("churn", "vacancy", "probability", "haircut", "lgd"))        # more than all of it can't go
_SHARED = frozenset(("revenue", "ebitda", "ebit", "ebt", "net_income", "gross_profit", "cost", "cash_flow", "fcf", "cfads", "capex", "debt", "asset", "value"))
_SPAN = W.tokens("length duration number count durée nombre مدة عدد")
_TIMES = frozenset(("growth", "irr", "moic", "multiple", "exit_multiple", "entry_multiple", "pe", "leverage", "dscr", "icr", "elasticity", "fx", "price", "cost_price", "volume", "shares", "yield"))
_ADJUSTED = W._phrases("adjusted|normalised|normalized|underlying|recurring|before one off|before exceptional|excluding|ajuste|ajustee|retraite|retraitee|normatif|hors exceptionnel|المعدل|المعدلة|معدل|معدلة")
_MINUS = W._phrases("negative|minu|shown as negative|negatif|negative|سالب|بالسالب")
_DECREASE = W._phrases("decrease|diminution|release|انخفاض")
_CREDIT = W._phrases("credit|saving|income|recovered|synergy|synergies|benefit|gain|tax shield|add back|addback|produit|economie|وفر")
_IMPLIED = W._phrases("implied|implicite|ضمني|terminal|long term|perpetual")
_SHORT = W._phrases("monthly|per month|a month|quarterly|per quarter|weekly|per week|mensuel|mensuelle|par mois|trimestriel|شهري|ربع سنوي|periodic|per period")
_AVERAGE, _SPOT = W._phrases("average|avg|moyen|moyenne|متوسط"), W._phrases("closing|spot|year end|end|cloture|ختامي|اقفال")
_EACH = W._phrases("per|each|unit|average|/|a|selling|sale|sales|list|par|unitaire|moyen|للوحدة|سعر البيع")
_LET = W._phrases("rental income|rent income|income from rent|rent received|rent receivable|rents receivable|rent roll|gross rent|net rent|passing rent|contracted rent|headline rent|tenant|loyer percu|loyer encaisse|revenu locatif|revenus locatifs|ايراد الايجار|ايرادات الايجار|الايجارات المحصلة")
_LETTING = W._phrases("net operating income|noi|void|voids|void allowance|vacancy|vacant|tenant|lettable|letting|lease incentive|service charge income|recoverable|non recoverable|vacance|locataire|الشواغر|شاغر|المستاجر")
_STATS = frozenset(("AVERAGE", "MEDIAN", "MIN", "MAX"))
_WITHOUT = W._phrases("excluding|excl|ex|without|other than|except|before|net of|of which|hors|sauf|dont|بدون|باستثناء|منها")
_STANDS = frozenset(("debt", "net_debt", "cash", "net_cash", "asset", "nwc", "collateral"))
_BALANCES = W._phrases("balance|outstanding|principal|loan|solde|encours|stock value|inventory|رصيد|الرصيد|المخزون")
_VAR = W._phrases("variance|var|difference|diff|ecart|vs budget|الانحراف|الفرق")
_SOME = W._phrases("last|two|three|second|third|fourth|dernier|derniere|deux|trois|deuxieme|troisieme|اخر|first|next|ytd|year to date|to date|half|ltm|remaining|average|historical|premier|prochain|اول")
_GROUP = W._phrases("group|consolidated|consolidation|combined|elimination|groupe|consolide|المجموعة|الموحد|الموحدة|موحد")
_MOVES = W._phrases("addition|disposal|dividend|repayment|drawdown|depreciation|receipt|payment|new loan|write off|distribution|acquisition|cession|encaissement|decaissement|اضافات|استبعادات|توزيعات")
_MEASURED = W._phrases("reported|average|audited|statement|annual report|calculated|derived|actual|historical|market|bloomberg|weighted|contract|agreement|invoice|bank|moyenne|contrat|calcule|"
                       "متوسط|فعلي|عقد|محسوب|user|request|client|brief|solved|goal seek|implied|break even|breakeven")
_REFER = W._phrases("reference|for information|memo|peer|comparable|not used|market data|benchmark|context|pour memoire|للعلم|مرجع|sensitivity|tornado|inflation|market growth|industry growth")
_MEET = ((W._phrases("total source|source total|total des ressource|total ressource|اجمالي المصادر|مصادر التمويل"), W._phrases("total use|use total|total des emploi|total emploi|اجمالي الاستخدامات"), "Sources and uses"),
         (W._phrases("total asset|total actif|total de l'actif|اجمالي الاصول|مجموع الاصول"),
          W._phrases("total liabilities and equity|total equity and liabilities|total liability and equity|total equity and liability|total passif|total du passif|اجمالي الخصوم وحقوق الملكية|مجموع الخصوم وحقوق الملكية"),
          "Assets and what finances them"))


def _shape(tree, at: Cell | None = None) -> str:
    """A formula without its addresses; with `at`, each address by its distance from that cell unless it is fixed."""
    out = []
    for n in walk(tree):
        if n[0] == "r":
            if at is None:
                out.append("A" if n[7] else "R")
            else:
                far = [str(v) if fixed else f"[{v - o}]" for v, o, fixed in zip(n[2:6], (at.r, at.c, at.r, at.c), n[6])]
                out.append(("A" if n[7] else "R") + (n[1] if n[1] != at.sheet else "") + ",".join(far))
        elif n[0] == "n":
            out.append(f"N{n[1]:g}")
        elif n[0] in "sb":
            out.append("T")
        else:
            out.append(str(n[1]) + (str(len(n[2])) if n[0] == "f" else ""))
    return " ".join(out)


def _hit(x: Cell, i: int, y: Cell, should: str, fix, kind, so: str = "", per: str = "year") -> dict:
    return {"x": x, "i": i, "of": "formula", "said": f"{x.f[:70]} is not worked out like the {per}s around it", "why": f"{y.at} is {y.f[:60]}{so}", "should": should, "fix": fix, "level": None, "kind": kind}


def _third(fs: list, x: Cell, y: Cell, shapes: dict) -> Cell | None:
    """Another cell of the pattern of y, the nearest."""
    at = {c.key: k for k, (_, c) in enumerate(fs)}
    rest = [c for i, c in fs if c.key not in (x.key, y.key) and shapes[i] == _shape(y.tree)]
    return min(rest, key=lambda c: abs(at[c.key] - at[y.key]), default=None)


def _year_of(day: int) -> int | None:
    return date.fromordinal(day).year if 0 < day < 3_000_000 else None


def _as_number(text: str, near: list) -> float | None:
    """The number that a text holds. None when its comma can be read in two ways: 1,234 is a thousand only among such figures. A comma that can't
    part thousands is the decimal comma of a French or German keyboard: 0,3 and 12,50 and 1.234,5."""
    t = re.sub(r"[\s\u00a0\u202f$€£]", "", text.translate(_ARABIC_MARKS))
    if re.fullmatch(r"\(?[+-]?(?:\d{1,3}(?:\.\d{3})+|\d+),\d+%?\)?", t) and not re.fullmatch(r"\(?[+-]?[1-9]\d{0,2},\d{3}%?\)?", t):
        t = t.replace(".", "").replace(",", ".")
    m = re.fullmatch(r"(\()?([+-]?)(\d{1,3}(?:,\d{3})+|\d+)(\.\d+)?(%)?(\))?", t)
    if m is None or bool(m[1]) != bool(m[6]):
        return None
    v = float(m[3].replace(",", "") + (m[4] or "")) * (-1 if m[1] or m[2] == "-" else 1)
    if t.count(",") == 1 and not m[4] and not any(abs(v) / 30 <= abs(y.v) <= abs(v) * 30 for y in near):
        return None
    return float(f"{v / 100:.12g}") if m[5] else v


# the digits and marks of an Arabic keyboard
_ARABIC_MARKS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬٪", "0123456789.,%")
_OF_NUMBERS = frozenset("SUM AVERAGE MIN MAX MEDIAN ROUND ROUNDUP ROUNDDOWN INT ABS SIGN MOD POWER SQRT EXP LN PRODUCT SUMPRODUCT NPV IRR PMT IPMT PPMT PV FV RATE NPER SLN DB DDB EDATE EOMONTH DATE".split())


_LEVEL = re.compile(r"(?i)\b(?:low|high|bas|haut|basse|haute)\b|منخفض|مرتفع")      # a level, not a judgement
# figures that a formula holds for reasons of its own: days, months, weeks, thousands, a half
_COMMON = frozenset((2, 3, 4, 5, 6, 7, 10, 24, 30, 36, 48, 52, 60, 90, 100, 180, 250, 252, 360, 365, 366, 1000, 10000, 1e6, 1e9, 0.5, 0.25, 0.1, 0.01, 0.001, 1.5, 1.1))


def _figures(tree) -> list:
    """The numbers typed in a formula, each with its part of the tree: 5% is 0.05."""
    whole = [(n, n[2][1] / 100) for n in walk(tree) if n[0] == "u" and n[1] != "-" and n[2][0] == "n"]
    of = {id(n[2]) for n, _ in whole}
    return [(n, float(f"{v:.12g}")) for n, v in whole + [(n, n[1]) for n in walk(tree) if n[0] == "n" and id(n) not in of]]


def _grows_by(y: Cell, z: Cell) -> bool:
    """The formula y holds (1 + z) or (1 - z)."""
    return any(n[0] == "o" and n[1] in "+-" and ("n", 1.0) in n[2:4] and any(m[0] == "r" and m[1:4] == z.key for m in n[2:4]) for n in walk(y.tree))


def _steps(x: Cell) -> list:
    """Each cell a formula reads, by its distance from the formula."""
    return [(n[1], tuple(v if fix else v - o for v, o, fix in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6])), n[6]) for n in walk(x.tree) if n[0] == "r"]


def i_kind(x: Cell) -> bool:
    return x.f is not None


def digits(v: float, top: int = 9) -> int:
    """The significant digits of a typed figure, read as a percentage when it is a fraction: 0.0874312 has six."""
    s = f"{abs(v):.{top}g}"
    s = f"{float(s):.12f}".rstrip("0").rstrip(".").replace(".", "").lstrip("0")
    return len(s.rstrip("0")) or 1


def _span(ln: Line, idx: list) -> str:
    return f"{ln.cells[idx[0]].where} to {ln.cells[idx[-1]].at}" if idx else "the whole row"


def _by_factor(tree) -> bool:
    return any(n[0] == "o" and n[1] in "*/" for n in walk(tree))


_PURE = frozenset(("irr", "moic", "dscr", "icr", "ltv", "leverage", "tax_rate"))


_PART = W._phrases("share|ratio|proportion|percentage|part de|part des|taux|quote part|نسبة|حصة")
_CHOSEN = W._phrases("selected|chosen|live|active|current|in use|used|running|retenu|choisi|actif|selectionne|المختار|الحالي|المستخدم")


def _names_case(said: str, head: str, case: str) -> bool:
    """A name holds the words of a case heading, or the word for the same kind of case: "Net profit, downside" and "Downside case"."""
    ws = W.tokens(head)
    if ws and ws <= W.tokens(said):
        return True
    of = {"base": W._BASE, "down": W._DOWN, "up": W._UP}
    return case in of and bool(W._has(said, of[case])) and not any(W._has(said, words) for c, words in of.items() if c != case)


def _names_sheet(said: str, sheet: str) -> bool:
    ws = W.tokens(sheet)
    return bool(ws) and (ws <= W.tokens(said) and not W.kind(sheet) or bool(W.case(sheet)) and _names_case(said, sheet, W.case(sheet)))


def _powers(tree) -> bool:
    return any(n[0] == "n" and abs(n[1]) >= 10 and abs(math.log10(abs(n[1])) - round(math.log10(abs(n[1])))) < 1e-9 for n in walk(tree))


_LABEL = "label says one thing and the cell holds another"
_SCALES = {1.0: "", 1e3: "thousands", 1e5: "lakh", 1e6: "millions", 1e7: "crore", 1e9: "billions"}


def _unit(s: tuple) -> str:
    return f"{s[0]} {_SCALES.get(s[1], f'in units of {s[1]:,.0f}')}".strip() or "single units"


def _event(text: str) -> tuple | None:
    """(what, which, how much): 'Recovery if default in 2027' -> an event of 2027; 'Delay 6 months' -> a delay of 6; 'Rents -20%' -> a shock."""
    if not text or len(text) > 90:
        return None
    ys = W.years(text)
    if len(ys) == 1 and W._has(text, _EVENT):
        return "event", " ".join(sorted(W.tokens(text))), ys[0]
    s = W.shock(text)
    if s and s["size"]:
        if s["driver"] == "delay":
            return "delay", "", s["size"]
        w = W.WORSE.get(s["driver"], 0)
        if w:
            return ("shock" if w * s["sign"] > 0 else "gain"), f"{s['driver']} {s['sign']} {s['unit']}", s["size"]
    return None


def findings(wb_f, wb_v=None, book: Book | None = None) -> list:
    b = book or Book(wb_f, wb_v)
    return [] if b.too_big else Logic(b).run()


def in_a_list(wb) -> list:
    """What can be wrong in a workbook with too few formulas to be a model, a list of payments: its dates."""
    b = Book(wb)
    if b.too_big:
        return []
    one = Logic(b)
    try:
        one.dates()
    except Exception as e:  # noqa: BLE001 - a list this can't read is no reason to say nothing else of the file
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "sheets.logic.in_a_list")
        return []
    return one.out


def noted(wb, sheet: str, r: int, c: int) -> bool:
    """A comment or a note in the file says that this typed figure is meant (a rule outside this module asks)."""
    if not hasattr(wb, "_mh_logic"):
        b = Book(wb)
        wb._mh_logic = None if b.too_big else Logic(b)
    x = wb._mh_logic.b.cells.get((sheet, r, c)) if wb._mh_logic is not None else None
    return x is not None and wb._mh_logic._noted(x) not in ("", _COLOUR)
