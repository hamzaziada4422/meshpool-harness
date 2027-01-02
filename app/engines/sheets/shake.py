"""Shake a workbook: move one input, work the model out again in Python, and look at what happens. More interest that raises the cover, a higher
price that lowers the sales, a check that says OK whatever the figures are: none of that shows while a model stands still.

The evaluator is ours (LibreOffice takes a second for each start). It is trusted only where it gives the same figure as the recalculated
workbook; every other cell is left out, with all that depends on it, and the note says so.

    findings(book) -> ([finding...], "" or what could not be moved and why)"""
from __future__ import annotations

import math
import operator
import time
from bisect import bisect_left, bisect_right
from collections import defaultdict

from engines.sheets import words as W
from engines.sheets.graph import MAX_CELLS, Book, Cell, _neat, is_check, terms, too_many_cells, verdict, walk
from engines.sheets.logic import Logic, copied, digits, in_a_list, show
from meshpool_harness import xl_cells as XC
from meshpool_harness.xl_eval import _AGG, Calc, Unsupported, XlError, _arith, _cmp, _each, _num, _Rng, _txt

SECONDS = 15.0                            # for one workbook, all inputs together
MAX_FORMULAS = 200_000
MAX_READS = 12_000_000                    # cells read through ranges, all formulas together
MAX_SPAN = 200_000                        # cells in one range


class _Unknown(Exception):
    """A figure this evaluator does not know; it carries the cell."""


_LOST = object()


class _Columns:
    """The cells of each column in the order of its rows, so that a long range is a slice and not a search for every cell."""

    def __init__(self, b: Book, key):
        by: dict = defaultdict(list)
        for k in key:
            by[k[0], k[2]].append(k)
        self.at: dict = defaultdict(dict)                              # sheet -> {column: ((rows, cells) of its formulas, of the others, of all)}
        for (sh, c), ks in by.items():
            ks.sort(key=lambda k: k[1])
            parts = ([k for k in ks if b.cells[k].f], [k for k in ks if not b.cells[k].f], ks)
            self.at[sh][c] = tuple(([k[1] for k in p], p) for p in parts)

    def _of(self, sh: str, c1: int, c2: int) -> list:
        cols = self.at.get(sh, {})
        return [cols[c] for c in range(c1, c2 + 1) if c in cols] if c2 - c1 < 4 * len(cols) else [v for c, v in cols.items() if c1 <= c <= c2]

    def read(self, n) -> tuple:
        """(the formulas, the typed cells) of a reference."""
        _, sh, r1, c1, r2, c2 = n[:6]
        out = ([], [])
        for col in self._of(sh, c1, c2):
            for got, (rows, ks) in zip(out, col):
                got += ks[bisect_left(rows, r1):bisect_right(rows, r2)]
        return out

    def span(self, sh: str, r1: int, c1: int, r2: int, c2: int) -> list:
        """Every place of a range, row by row; None where nothing stands: None has no figure."""
        out, wide = [None] * ((r2 - r1 + 1) * (c2 - c1 + 1)), c2 - c1 + 1
        for c, (_, _, (rows, ks)) in self.at.get(sh, {}).items():
            if c1 <= c <= c2:
                i, j = bisect_left(rows, r1), bisect_right(rows, r2)
                if j - i == r2 - r1 + 1:
                    out[c - c1::wide] = ks[i:j]
                else:
                    for k in ks[i:j]:
                        out[(k[1] - r1) * wide + c - c1] = k
        return out


class Machine:
    def __init__(self, b: Book, seconds: float = SECONDS, work: bool = True):
        """`work` False: only what reads what and in which order, no figure is worked out."""
        self.b, self.end = b, time.monotonic() + seconds
        self.fn = Calc.__new__(Calc)
        self.v = {k: _plain(x.v) for k, x in b.cells.items()}
        self.why = ""
        self.lost: dict = {}                                           # formula that is not trusted -> why
        self.dark = False                                              # a figure is unknown while something is moved
        self._cells: dict = {}
        self._reach: dict = {}
        self._leads: dict = {}
        self._dim: dict | None = None                                  # what rests on a formula that is not trusted, once it is asked for
        self.at: dict = {}
        self.behind: dict = {}                                         # formula -> the formulas it reads
        self.direct: dict = defaultdict(set)                           # typed cell -> the formulas that read it
        self.users: dict = defaultdict(list)                           # formula -> the formulas that read it
        self.loops: list = []                                          # in a circle, or behind one
        self.idle: dict = {}                                           # formula -> what it names and, by its switch, doesn't read now
        self.switches: set = set()                                     # what the conditions of these formulas read
        self._order(MAX_FORMULAS if work else 10 * MAX_FORMULAS)
        if work and not self.why:
            self._calibrate()

    # ---- order
    def _order(self, most: int) -> None:
        b = self.b
        if len(b.formulas) > most:
            self.why = f"{len(b.formulas):,} formulas are more than this test covers"
            return
        reads, need, users = 0, {}, self.users
        self.key = {k: k for k in b.cells}                             # one tuple for each cell, however many ranges name it
        self.columns = columns = _Columns(b, self.key)
        seen: dict = {}
        for i, x in enumerate(b.formulas):
            if not i % 500 and time.monotonic() > self.end:
                self.why = "it is too large to work out in the time this test has"
                return
            key, ks = self.key[x.key], set()
            for n in x.refs:
                got = seen.get(n[1:6])
                if got is None:
                    got = seen[n[1:6]] = columns.read(n)
                reads += len(got[0]) + len(got[1])
                ks.update(got[0])
                for k in got[1]:
                    self.direct[k].add(key)
            if reads > MAX_READS:
                self.why = f"its formulas read more than {MAX_READS:,} cells, which is more than this test covers"
                return
            need[key], self.behind[key] = len(ks), tuple(ks)
            for k in ks:
                users[k].append(key)
        ready = [k for k, n in need.items() if not n]
        order = []
        while ready:
            k = ready.pop()
            order.append(k)
            for u in users[k]:
                need[u] -= 1
                if not need[u]:
                    ready.append(u)
        got = set(order)
        self.loops = [x.key for x in b.formulas if x.key not in got]
        self.opened: list = []                                         # what a switch keeps out of a circle as things stand
        if self.loops:
            self._follow_switches()
        self.at = {k: i for i, k in enumerate(order + self.opened + self.loops)}

    def _follow_switches(self) -> None:
        """=IF(switch=1,average,opening): with the switch at 0 the average isn't read, so nothing goes round in a circle."""
        left = set(self.loops)
        for k in self.loops:
            now = self._read_now(self.b.cells[k])
            if now is not None:
                self.idle[k] = set(self.behind[k]) - {q for n in now for q in self.columns.read(n)[0]}
        need = {k: sum(q in left and q not in self.idle.get(k, ()) for q in self.behind[k]) for k in self.loops}
        ready = [k for k in self.loops if not need[k]]
        while ready:
            k = ready.pop()
            self.opened.append(k)
            left.discard(k)
            for u in self.users[k]:
                if u in left and k not in self.idle.get(u, ()):
                    need[u] -= 1
                    if not need[u]:
                        ready.append(u)
        self.loops = [k for k in self.loops if k in left]

    def _read_now(self, x: Cell) -> list | None:
        """The references of a formula without those of the branch that its IF or CHOOSE leaves alone; None when it has none of these."""
        if x.tree is None or not any(n[0] == "f" and n[1] in ("IF", "CHOOSE") for n in walk(x.tree)):
            return None
        out, todo = [], [x.tree]
        while todo:
            n = todo.pop()
            if n[0] == "f" and n[1] in ("IF", "CHOOSE") and len(n[2]) > 1:
                asks = [m for m in walk(n[2][0]) if m[0] == "r"]
                try:
                    v = self._one(self._ev(n[2][0], x))
                    k = int(_num(v)) if n[1] == "CHOOSE" else 1 if (v if isinstance(v, bool) else _num(v)) else 2
                except (XlError, *_STUMBLES):
                    k = None
                out += asks
                self.switches.update(q for m in asks for part in self.columns.read(m) for q in part)
                todo += n[2][1:] if k is None else n[2][k:k + 1]
            elif n[0] == "r":
                out.append(n)
            else:
                todo += [m for part in n[1:] for m in (part if isinstance(part, (list, tuple)) and part and isinstance(part[0], tuple) else [part]) if isinstance(m, tuple) and m and isinstance(m[0], str)]
        return out

    def _turning(self, ks) -> bool:
        """A switch that keeps a circle open is among these cells."""
        return bool(self.opened) and not self.switches.isdisjoint(ks)

    # ---- one formula
    def _get(self, k):
        v = self.v.get(k)
        if v is _LOST:
            raise _Unknown(k)
        return v

    def _range(self, n) -> _Rng:
        ks = self._cells.get(n)
        if ks is None:
            _, sh, r1, c1, r2, c2 = self.b._clip(n)[:6]
            if (r2 - r1 + 1) * (c2 - c1 + 1) > MAX_SPAN:
                raise Unsupported("range")
            ks = self._cells[n] = (self.columns.span(sh, r1, c1, r2, c2), (r2 - r1 + 1, c2 - c1 + 1))
        out = _Rng(map(self.v.get, ks[0]))
        if self.dark:
            for k, v in zip(ks[0], out):
                if v is _LOST:
                    raise _Unknown(k)
        out.shape = ks[1]
        return out

    def run(self, x: Cell):
        try:
            v = self._ev(x.tree, x)
            if isinstance(v, _Rng):
                v = _part(v, self.b.areas.get(x.key), x)
            return 0.0 if v is None else v
        except XlError as e:
            return e

    def _ev(self, n, x):
        t = n[0]
        if t in "nsb":
            return n[1]
        if t == "r":
            if n[1] not in self.b.by_sheet:
                raise Unsupported(_ELSEWHERE) if "[" in n[1] else XlError("#REF!")
            if n[7]:
                return self._range(n)
            v = self._get(n[1:4])
            if isinstance(v, XlError):
                raise v
            return v
        if t == "o":
            op, a, c = n[1], self._ev(n[2], x), self._ev(n[3], x)
            if type(a) is float and type(c) is float and op in _FAST:
                return _FAST[op](a, c)
            if op == "&":
                return _txt(self._one(a)) + _txt(self._one(c))
            if not isinstance(a, _Rng) and not isinstance(c, _Rng):
                return _arith(op, a, c) if op in "+-*/^" else _cmp(op, a, c)
            out = _vector(_FAST[op], a, c) if op in _FAST else None
            if out is None:
                out = _each((lambda p, q: _arith(op, p, q)) if op in "+-*/^" else (lambda p, q: _cmp(op, p, q)), a, c)
            if isinstance(out, _Rng):
                out.shape = next((p.shape for p in (a, c) if isinstance(p, _Rng) and len(p) == len(out)), ())
            return out
        if t == "u":
            return _each((lambda p: -_num(p)) if n[1] == "-" else (lambda p: _num(p) / 100), self._ev(n[2], x))
        if t == "x":
            return None
        if t == "k":
            return n[2]
        if t == "e":
            raise XlError(n[1])
        if t == "v":
            raise Unsupported(n[1])
        if n[1] == "{}":
            out = _Rng(self._ev(a, x) for a in n[2])
            out.shape = n[3]
            return out
        return self._call(n[1], n[2], x)

    @staticmethod
    def _one(v):
        if isinstance(v, _Rng):
            if len(v) != 1:
                raise Unsupported("array")
            v = v[0]
        if isinstance(v, XlError):
            raise v
        return v

    def _call(self, f: str, a: list, x):
        if f in _NOT_HERE:
            raise Unsupported(f)
        if f == "IF":
            c = self._one(self._ev(a[0], x))
            c = c if isinstance(c, bool) else bool(_num(c))
            k = 1 if c else 2
            if k >= len(a):
                return False
            v = self._one(self._ev(a[k], x))
            return 0.0 if v is None else v
        if f in ("IFERROR", "IFNA"):
            try:
                return self._one(self._ev(a[0], x))
            except XlError as e:
                if f == "IFNA" and e.code != "#N/A":
                    raise
                return self._one(self._ev(a[1], x))
        if f in ("ISERROR", "ISERR", "ISNA"):
            try:
                v = self._ev(a[0], x)
            except XlError as e:
                return f == "ISERROR" or (e.code == "#N/A") == (f == "ISNA")
            return _each(lambda p: isinstance(p, XlError), v) if isinstance(v, _Rng) and len(v) != 1 else False
        if f in ("ROW", "COLUMN"):
            r, c = (x.r, x.c) if not a else (a[0][2], a[0][3]) if a[0][0] == "r" else (None, None)
            if r is None:
                raise Unsupported(f)
            return float(r if f == "ROW" else c)
        if f == "SUBTOTAL" and len(a) > 1 and all(n[0] == "r" for n in a[1:]):
            what = _SUBTOTAL.get(int(_num(self._one(self._ev(a[0], x)))) % 100)
            if what is None:
                raise Unsupported(f)
            ys = [y for n in a[1:] for y in self.b.inside(self.b._clip(n)) if y.tree is None or not _functions(y.tree) & {"SUBTOTAL", "AGGREGATE"}]
            return self.fn._func(what, [_Rng(self._get(y.key) for y in ys)])
        got = []
        for n in a:
            v = self._ev(n, x)
            got.append(_Rng([v]) if n[0] == "r" and not n[7] and f in _AGG else v)
        if f in ("RANK", "RANK.EQ"):
            v, up = _num(self._one(got[0])), len(got) > 2 and _num(self._one(got[2])) != 0
            field = [float(p) for p in got[1] if isinstance(p, (int, float)) and not isinstance(p, bool)]
            if v not in field:
                raise XlError("#N/A")
            return 1.0 + sum(p < v if up else p > v for p in field)
        return self.fn._func(f, got)

    # ---- the whole model
    def _calibrate(self) -> None:
        """Work every formula out once from the recalculated figures; one that comes out differently is not trusted."""
        b, odd = self.b, defaultdict(int)
        self.differs: set = set()                                      # functions in formulas that came out differently
        for k in self.at:
            x = b.cells[k]
            if time.monotonic() > self.end:
                self.why = "it is too large to work out in the time this test has"
                return
            try:
                if x.tree is None:
                    raise Unsupported("syntax")
                v = self.run(x)
            except _STUMBLES as e:
                self.lost[k] = _reason(e, x)
                odd[str(e)[:20]] += 1
                continue
            if not _agree(v, self.v[k]):
                if x.v is None and not self.b_has_values:
                    self.v[k] = v
                    continue
                self.lost[k] = f"{x.where} comes out differently here than in the recalculated workbook"
                self.differs |= _functions(x.tree)
                odd["a different figure"] += 1
        self.odd = dict(odd)

    @property
    def b_has_values(self) -> bool:
        return any(x.v is not None for x in self.b.formulas[:50])

    def needs(self, key) -> tuple:
        """The formulas a formula reads."""
        return self.behind.get(key, ())

    def reach(self, key) -> list:
        """The formulas behind an input, in the order they are worked out."""
        if key not in self._reach:
            seen, todo = set(), list(self.direct.get(key, ())) or list(self.users.get(key, ()))
            while todo:
                k = todo.pop()
                if k not in seen:
                    seen.add(k)
                    todo += self.users.get(k, ())
            self._reach[key] = sorted(seen, key=self.at.get)
        return self._reach[key]

    def move(self, changes: dict, wanted=None) -> dict:
        """{cell: new figure} for the formulas that the changed inputs reach; with `wanted`, only those that lead to one of these cells.
        The workbook's own figures stand again afterwards."""
        ks = self.reach(next(iter(changes))) if len(changes) == 1 else sorted({k for c in changes for k in self.reach(c)}, key=self.at.get)
        if wanted is not None:
            inside, lead = set(ks), set()
            todo = [k for k in ks if k in wanted]
            while todo:
                k = todo.pop()
                if k not in lead:
                    lead.add(k)
                    todo += [q for q in self.needs(k) if q in inside]
            ks = [k for k in ks if k in lead]
        keep = {k: self.v.get(k) for k in [*ks, *changes]}
        out = {}
        try:
            self.v.update(changes)
            circle = set(self.loops) | (set(self.opened) if self._turning([*ks, *changes]) else set())
            for rounds in range(60 if circle.intersection(ks) else 1):
                far = 0.0
                for n, k in enumerate(ks):
                    if not n % 200:
                        self.in_time()
                    if rounds and k not in circle:
                        continue
                    old = self.v.get(k)
                    if k in self.lost:
                        v = _LOST
                    else:
                        try:
                            v = self.run(self.b.cells[k])
                        except _STUMBLES:
                            v = _LOST
                    self.v[k] = out[k] = v
                    self.dark = self.dark or v is _LOST
                    if isinstance(v, float) and isinstance(old, (int, float)):
                        far = max(far, abs(v - old) / max(1.0, abs(v)))
                if far < 1e-9:
                    break
        finally:
            self.v.update(keep)
            self.dark = False
        return {k: v for k, v in out.items() if v is not _LOST}

    # ---- one cell written anew
    def repair(self, new: dict, wanted) -> tuple:
        """({cell: its figure}, {cell: why it is not known}) of the `wanted` cells with the cells of `new` ({key: Cell}, its formula read) in the
        place of the workbook's own. Only what a new cell moves is worked out, in an order that follows its new references. The workbook's own
        cells and figures stand again afterwards."""
        b, own = self.b, self.b.cells
        fresh = {k: list(dict.fromkeys(x.key for x in b.readers(k) if x.tree is not None)) for k in new if k not in self.key}   # empty so far
        reads = {k: self._reads_now(x, new) for k, x in new.items()}

        lead = self._lead(frozenset(wanted)) | set(new)
        lead |= self._lead(frozenset(k for ks in reads.values() for k in ks if k not in lead))
        idle = {} if self._turning(lead) and self._turning(new) else self.idle
        joins = defaultdict(list)                                      # {cell: the new formulas that read it}
        for u, ks in reads.items():
            for k in ks:
                joins[k].append(u)
        then, todo, left = {}, list(new), dict.fromkeys(new, 0)        # then: {cell: the cells that follow from it}
        while todo:
            k = todo.pop()
            then[k] = us = [u for u in fresh.get(k) or self.users.get(k) or self.direct.get(k, ()) if u in lead and u not in new and k not in idle.get(u, ())] + joins.get(k, [])
            for u in us:
                if u in left:
                    left[u] += 1
                else:
                    left[u] = 1
                    todo.append(u)
        order = [k for k in new if not left[k]]
        for k in order:                                                # it grows while it is read
            for u in then[k]:
                left[u] -= 1
                if not left[u]:
                    order.append(u)
        why = dict.fromkeys(left.keys() - set(order), _ROUND)
        keep, cells, ranges = {k: self.v.get(k) for k in left}, {k: own.get(k) for k in new}, (self._cells, self.columns)
        stir = set(new)                                                # new, or something it reads has changed
        try:
            own.update(new)
            if fresh:
                self.key.update((k, k) for k in fresh)
                self._cells, self.columns = {}, _Columns(b, self.key)
            self.v.update(dict.fromkeys(why, _LOST))
            self.dark = bool(why)
            for n, k in enumerate(order):
                if not n % 200:
                    self.in_time()
                if k not in stir:
                    continue
                v = self._anew(own[k], k in new, why)
                if v is _LOST or not _still(v, keep[k]):
                    self.v[k] = v
                    self.dark = self.dark or v is _LOST
                    stir.update(then[k])
            unsure = self._rests(new, reads)
            no = {k: why[k] if self.v.get(k) is _LOST else unsure[k] for k in wanted if self.v.get(k) is _LOST or k in unsure}
            return {k: self.v.get(k) for k in wanted if k not in no}, no
        finally:
            self.v.update(keep)
            self.dark, (self._cells, self.columns) = False, ranges
            for k, x in cells.items():
                if x is None:
                    own.pop(k, None)
                    self.v.pop(k, None)
                    self.key.pop(k, None)
                else:
                    own[k] = x

    def _rests(self, new: dict, reads: dict) -> dict:
        """{cell: why it isn't sure}: what rests on a formula that is not trusted or on a circle, with the new cells in place. Such a figure is not
        promised, even when the repair leaves the cause alone: nobody has checked what it is today, and a circle stops where the rounds end."""
        if not self.lost and not self.loops:
            return {}
        if self._dim is None:
            self._dim = self._spread({}, {})
        if not any(k in self._dim or any(q in self._dim for q in reads[k]) for k in new):
            return self._dim
        return self._spread(new, reads)

    def _spread(self, new: dict, reads: dict) -> dict:
        def then(k) -> list:
            return [u for u in self.users.get(k, ()) if u not in new] + [u for u in new if k in reads[u]]
        round_ = set(self.loops)                                       # in a circle or behind one: what the new cells free leaves it
        left = {k: sum(q in round_ for q in (reads[k] if k in new else self.needs(k))) for k in round_}
        free = [k for k, n in left.items() if not n]
        while free:
            k = free.pop()
            round_.discard(k)
            for u in then(k):
                if u in round_:
                    left[u] -= 1
                    if not left[u]:
                        free.append(u)
        out = {k: v for k, v in self.lost.items() if k not in new}
        todo = list(out)
        while todo:
            k = todo.pop()
            for u in then(k):
                if u not in out:
                    out[u] = out[k]
                    todo.append(u)
        return {**dict.fromkeys(round_, _ROUND), **out}

    def _anew(self, x: Cell, new: bool, why: dict):
        """The figure of a cell while others are repaired; the reason goes into `why` when it is not known."""
        k = x.key
        if x.f is None:
            return _plain(x.v)
        odd = _functions(x.tree) & self.differs if new else ()
        if k in self.lost and not new:
            why[k] = self.lost[k]
        elif odd:
            why[k] = f"the repair of {x.where} uses {min(odd)}, which comes out differently here than in the recalculated workbook"
        else:
            try:
                return self.run(x)
            except _Unknown as e:
                why[k] = why.get(e.args[0], "it rests on a cell that is not known")
            except _STUMBLES as e:
                why[k] = _reason(e, x)
        return _LOST

    def _reads_now(self, x: Cell, new: dict) -> set:
        """The cells a new formula reads that are worked out, or are new themselves."""
        if x.tree is None:
            return set()
        return {y.key for n in x.refs for y in self.b.inside(n) if y.f} | {k for k in new for n in x.refs if n[1] == k[0] and n[2] <= k[1] <= n[4] and n[3] <= k[2] <= n[5]}

    def _lead(self, wanted: frozenset) -> set:
        """These cells and every formula behind them."""
        if wanted not in self._leads:
            seen, todo = set(wanted), list(wanted)
            while todo:
                for q in self.behind.get(todo.pop(), ()):
                    if q not in seen:
                        seen.add(q)
                        todo.append(q)
            self._leads[wanted] = seen
        return self._leads[wanted]

    def in_time(self) -> None:
        if time.monotonic() > self.end:
            raise TimeoutError

    def alone(self, x: Cell, changes: dict):
        """What one formula says when the cells it reads are changed and nothing else is; None when that is not known."""
        keep = {k: self.v.get(k) for k in changes}
        try:
            self.v.update(changes)
            return self.run(x)
        except _STUMBLES:
            return None
        finally:
            self.v.update(keep)


def _part(v: _Rng, area, x: Cell):
    """The figure of one cell out of what an array formula gives: a single row or column is repeated over the cells it fills."""
    if len(v) == 1:
        return v[0]
    rows, cols = v.dims()
    if area is None or not area.many or rows * cols != len(v):
        raise Unsupported("array")
    r, c = x.r - area.r1 if rows > 1 else 0, x.c - area.c1 if cols > 1 else 0
    return v[r * cols + c] if r < rows and c < cols else XlError("#N/A")


_ELSEWHERE = "another file"
_SUBTOTAL = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 6: "PRODUCT", 7: "STDEV", 9: "SUM"}      # 109 and the like leave hidden rows out: calibration tells
_NOT_HERE = frozenset(("LET", "LAMBDA", "TABLE", "UNION", "SHARED", ":", "OFFSET", "INDIRECT", "SINGLE", "ANCHORARRAY"))
_ROUND = "it is worked out in a circle, or from cells that are"
_STUMBLES = (_Unknown, Unsupported, RecursionError, TypeError, IndexError, KeyError, ValueError, OverflowError)
_FAST = {"+": operator.add, "-": operator.sub, "*": operator.mul}


def _functions(tree) -> frozenset:
    return frozenset(n[1] for n in walk(tree) if n[0] == "f")


def _still(v, old) -> bool:
    """The figure has not changed: no more than the last digits of a computer's sum."""
    if isinstance(v, XlError) or isinstance(old, XlError):
        return isinstance(v, XlError) and isinstance(old, XlError) and v.code == old.code
    if type(v) is float and type(old) is float:
        return math.isclose(v, old, rel_tol=1e-12)
    return type(v) is type(old) and v == old


def _reason(e: Exception, x: Cell) -> str:
    """Why a formula could not be worked out, in words for a person."""
    said = str(e)
    if x.tree is None:
        return f"the formula in {x.where} can't be read here"
    if isinstance(e, Unsupported) and said == "range":
        return f"{x.where} reads a range that is too long to work out here"
    if isinstance(e, Unsupported) and said == _ELSEWHERE:
        return f"{x.where} reads another file"
    if isinstance(e, Unsupported) and said in _functions(x.tree) and said[:1].isalpha() and said not in ("UNION", "SHARED", "SINGLE", "ANCHORARRAY"):
        return f"{x.where} uses {said}, which can't be worked out here"
    return f"{x.where} can't be worked out here"


def _vector(fn, a, c):
    """a + b, a - b, a * b over ranges that hold numbers alone; None when they hold anything else."""
    u, w = a if isinstance(a, _Rng) else [a], c if isinstance(c, _Rng) else [c]
    if not (all(type(p) is float for p in u) and all(type(p) is float for p in w)):
        return None
    if len(u) == len(w):
        out = _Rng(map(fn, u, w))
    elif len(w) == 1:
        out = _Rng(fn(p, w[0]) for p in u)
    elif len(u) == 1:
        out = _Rng(fn(u[0], q) for q in w)
    else:
        return None
    return out


def _plain(v):
    if isinstance(v, bool) or v is None:
        return v
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, str):
        return XlError(v) if v.startswith("#") and v.endswith(("!", "?", "/A")) else v
    try:
        return _num(v)
    except XlError:
        return v


def _agree(a, c) -> bool:
    if isinstance(a, XlError) or isinstance(c, XlError):
        return isinstance(a, XlError) and isinstance(c, XlError)
    if isinstance(a, str) or isinstance(c, str):
        return _txt(a).strip().lower() == _txt(c).strip().lower()
    try:
        x, y = _num(a), _num(c)
    except XlError:
        return False
    return math.isclose(x, y, rel_tol=1e-6, abs_tol=1e-6)


# ------------------------------------------------------------------------------------------------ the checks of the model
def met(b: Book, x: Cell) -> bool:
    """=ROUND(B9-B15,2) under two balances that were worked out apart, read by nobody and with no other like it: the last line of a reconciliation."""
    t = x.tree
    if t is None or not x.num or t[0] != "f" or t[1] != "ROUND" or t[2][0][0] != "o" or t[2][0][1] != "-" or any(n[0] != "r" or n[7] for n in t[2][0][2:4]) or b.is_read(x.key):
        return False
    ys = [b.cells.get(n[1:4]) for n in t[2][0][2:4]]
    if any(y is None or y.tree is None or not y.num or not y.v or y.link is not None for y in ys) or not 0.5 < ys[0].v / ys[1].v < 2:
        return False
    return not any(y.key != x.key and y.sheet == x.sheet and y.tree is not None and y.tree[0] == "f" and y.tree[1] == "ROUND" and len(y.refs) == 2 for y in b.formulas)


def is_gap(b: Book, x: Cell) -> bool:
    """A check that shows the difference: =ROUND(C23-C30,3) under "Check", where 0 is what it hopes for. The workbook says so at the figure itself; a sheet
    called "EBITDA check" holds subtractions that are results (31 Dec 2026: synergies of 5.4 were told as a check that fails)."""
    if x.tree is None or not x.num:
        return False
    t = x.tree
    while t[0] == "f" and t[1] in ("ROUND", "ABS", "INT", "TRUNC", "ROUNDDOWN", "ROUNDUP") and t[2]:
        t = t[2][0]
    ts = [s for s, n in terms(t) if any(m[0] == "r" for m in walk(n))]      # =B2/B3-1 is a growth rate, on a checks tab too
    if not (any(s > 0 for s in ts) and any(s < 0 for s in ts)) or a_side(b, x):
        return False
    return W._has(b.name(x), W.CHECK) or b.named(x)[2] is not None and W._has(b.named(x)[2].text, W.CHECK) or meant_nil(b, x)


_DIFFERENCE = W._phrases("difference|diff|ecart|differenz|الفرق|فرق")


def _differs(b: Book, x: Cell) -> bool:
    """=B2-C2 under "Difference" in a table whose names stand under "Check": Check | Found | Should be | Difference. A plan and what came of it need not agree."""
    k = bisect_left(at := b._heads_over.get((x.sheet, x.c), ()), x.r)
    if not k or not W._has(b.header(x.sheet, x.r, x.c).text, _DIFFERENCE):
        return False
    over, names, own = b._line(x.sheet, at[k - 1])[0], b._line(x.sheet, x.r)[0], [y for y in b.reads(x) if y.num]
    return bool(over and names and over[0][0] == names[0][0] < x.c and W._has(over[0][1], W.CHECK)) and len(own) == 2 and all(y.sheet == x.sheet and y.r == x.r for y in own) \
        and not any((h := b.header(y.sheet, y.r, y.c)) is not None and W._has(h.text, W.BUDGET) for y in own)


def meant_nil(b: Book, x: Cell) -> bool:
    """A formula tests the cell itself, and nothing beside it, against 0 or a tolerance, or it is a difference in a table of checks. The words over the names of the rows say nothing: a check line on top
    ("Check: cash against the bank") was taken for the heading of every result under it (1 Jan 2027: cash less loan was told as a check that fails)."""
    if _differs(b, x):
        return True

    def reads(tree) -> list:
        return [m[1] == x.sheet and m[2] <= x.r <= m[4] and m[3] <= x.c <= m[5] for m in walk(tree) if m[0] == "r"]
    for y in b.readers(x.key):
        if y.key == x.key or y.tree is None:
            continue
        tests = [(n[1], one, other) for n in walk(y.tree) if n[0] == "o" and n[1] in ("=", "<>", "<", "<=", ">", ">=") for one, other in ((n[2], n[3]), (n[3], n[2])) if any(reads(one))]
        if sum(reads(y.tree)) == len(tests) and any(                     # =IF(C5=0,0,B5/C5) keeps a division from failing, and tests nothing
                all(reads(one)) and (other[0] == "n" and other[1] == 0 if how in ("=", "<>") else any(m[0] == "f" and m[1] == "ABS" for m in walk(one))) for how, one, other in tests):
            return True
    return False


def a_side(b: Book, x: Cell) -> bool:
    """One of the two figures that a check beside it holds against each other: Found =Ledger!B4-Ledger!B2, before Difference =B3-C3 or Result =IF(B3=C3,"ok","look").
    It is a figure like any other, and no difference that has to be 0 (31 Dec 2026: most workbooks with a table of checks were told of a check that fails)."""
    for y in b.readers(x.key):
        if y.key == x.key or y.sheet != x.sheet or y.r != x.r and y.c != x.c or y.tree is None:
            continue
        for n in walk(y.tree):
            if n[0] == "o" and n[1] in ("-", "=", "<>"):
                one, other = ({m[1:6] for m in walk(side) if m[0] == "r"} for side in n[2:4])
                at = (*x.key, *x.key[1:])
                if at in one and other - {at} or at in other and one - {at}:
                    return True
    return False


def passes(b: Book, x: Cell) -> bool:
    """Another cell of the row says that its check holds: a result that is ok, TRUE or its number for it, or a difference of 0. The same check for another
    period is no result of this one."""
    shape = _bare_shape(x)
    for y in b.by_sheet[x.sheet][x.r].values():
        if y.key == x.key or y.f is None or y.tree is None or _bare_shape(y) == shape:
            continue
        if b.source(y).f and (verdict(y.v) is True or _flag(y, y.v) is True) or y.num and abs(y.v) <= 0.011 and is_gap(b, y):
            return True
    return False


def _flag(x: Cell, v) -> bool | None:
    """What a 1 or a 0 of =IF(ABS(D2)<0.01,1,0) says: 1 holds there, and 0 holds in =IF(D2=0,0,1), which counts faults. None when the formula doesn't tell."""
    if not _one_zero(x) or v not in (0, 1):
        return None
    test, yes, _ = x.tree[2]
    if test[0] != "o" or test[1] not in ("=", "<", "<=", "<>") and not (test[1] in (">", ">=") and test[3][0] == "n" and abs(test[3][1]) < 1 and test[2][:2] == ("f", "ABS")):
        return None
    return (v == yes[1]) == (test[1] in ("=", "<", "<="))


def _says(x: Cell, v) -> bool | None:
    """What a check cell answers with a value: 1 and 0 count where the formula ends in them."""
    got = verdict(v) if not isinstance(v, float) else None
    if got is None and isinstance(v, (int, float)) and v in (0, 1) and _one_zero(x):
        told = _flag(x, v)
        return bool(v) if told is None else told
    return got


def _one_zero(x: Cell) -> bool:
    t = x.tree
    return t is not None and t[0] == "f" and t[1] == "IF" and len(t[2]) == 3 and t[2][1:] in ([("n", 1.0), ("n", 0.0)], [("n", 0.0), ("n", 1.0)])


class Shake(Logic):
    def __init__(self, book: Book, known: list = (), seconds: float = SECONDS):
        super().__init__(book)
        self.known = {f["where"] for f in known}
        self.m = Machine(book, seconds)
        self.note = ""

    def run(self) -> list:
        if self.m.why:
            self.note = f"the inputs were not moved to see how the model answers: {self.m.why}"
            return []
        late = ""
        for fn in (self.checks, self.verdicts):
            n = len(self.out)
            try:
                fn()
            except TimeoutError:                                       # what was found so far stands, and the rest is said
                late = "the time for this test ran out before every check was tried with other inputs"
                break
            except Exception as e:  # noqa: BLE001 - one test that stumbles never hides the others
                from meshpool_harness.core.swallowed import swallowed
                swallowed(e, f"sheets.shake.{fn.__name__}")
                del self.out[n:]
        n = len(self.m.lost)
        if n:
            self.note = f"{n} of {len(self.b.formulas)} formulas could not be worked out here ({', '.join(sorted(self.m.odd)[:3])}), so nothing was moved through them: {XC.cells_text([k[:1] + (self.b.cells[k].at,) for k in self.m.lost])}"
        self.note = "; ".join(t for t in (self.note, late) if t)
        return self.out

    # ---- can a check fail?
    def _check_cells(self) -> list:
        b, out = self.b, []
        for x in b.cells.values():
            named = W._has(x.sheet, W.CHECK) or W._has(b.name(x), W.CHECK) or (b.named(x)[2] is not None and W._has(b.named(x)[2].text, W.CHECK))
            if x.f and x.tree is not None and (is_check(x) or named and _one_zero(x)):
                out.append((x, bool(named)))
            elif x.f and is_gap(b, x):
                out.append((x, True))
            elif named and isinstance(x.v, bool) and x.c > min(b.by_sheet[x.sheet][x.r]):
                out.append((x, True))
        return out

    def _typed_gaps(self) -> None:
        """A 0 or an "OK" typed where the checks beside it are worked out."""
        b = self.b
        for x in b.cells.values():
            v = x.v
            word = isinstance(v, str) and verdict(v) and len(v.split()) <= 2 and x.c > min(b.by_sheet[x.sheet][x.r])      # "Balance sheet balances" is the name of a check
            if x.f or x.r in b.head_rows[x.sheet] or not (isinstance(v, (int, float)) and v == 0 or word) or not (W._has(b.name(x), W.CHECK) or W._has(x.sheet, W.CHECK)):
                continue
            for line, own in ((b.by_sheet[x.sheet][x.r], x.c), ({y.r: y for r in b.by_sheet[x.sheet].values() for y in [r.get(x.c)] if y is not None}, x.r)):
                near = [line.get(own - 1), line.get(own + 1)]
                near = [y for y in near if y is not None and y.tree is not None and any(n[0] == "r" for n in walk(y.tree)) and (is_gap(b, y) or is_check(y) or _one_zero(y))]
                if a_side(b, x) and not (len(near) == 2 and _bare_shape(near[0]) == _bare_shape(near[1])):      # what a figure should be is typed, and may be 0
                    continue
                if near and (len(near) == 2 or sum(1 for y in line.values() if y.tree is not None and _bare_shape(y) == _bare_shape(near[0])) >= 2) and x.where not in {f["where"] for f in self.out}:
                    y = near[0]
                    self.say("check_fixed", x, f"{show(v, x) if not isinstance(v, str) else v.upper()} is typed, so this check can never fail", f"{y.at} beside it is worked out: {_neat(y.f or '')}", "Put the formula of the cells beside it here",
                             fix=copied(x, y, None))
                    break

    def _once_for_the_row(self, before: int) -> None:
        """A check that can never fail in every year is one finding, at its first cell."""
        first, keep = {}, []
        for f in self.out[before:]:
            x = self._where.get(f["where"])
            k = (f["rule"], x.sheet, x.r, _bare_shape(x)) if x is not None and x.tree is not None and f["rule"] in ("check_fixed", "check_itself", "check_loose") else None
            if k is None or k not in first:
                keep.append(f)
                if k:
                    first[k] = (f, x)
            else:
                f0, x0 = first[k]
                f0["cells"] = f0.get("cells") or [x0.at]
                f0["cells"].append(x.at)
        for f, x0 in first.values():
            if len(f.get("cells") or ()) > 1:
                f["message"] += f" The same goes for {len(f['cells']) - 1} more cell{'s' if len(f['cells']) > 2 else ''} up to {f['cells'][-1]}."
        self.out[before:] = keep

    def checks(self) -> None:
        cells = self._check_cells()
        self._found = cells
        self._where = {x.where: x for x, _ in cells}
        before = len(self.out)
        try:
            self._each_check(cells)
            self._typed_gaps()
        finally:
            self._once_for_the_row(before)

    def _each_check(self, cells: list) -> None:
        b, m = self.b, self.m
        copies = []
        for x, named in cells:
            m.in_time()
            gap = is_gap(b, x) and not is_check(x) and not _one_zero(x)
            says = abs(x.v) < 0.5 if gap and isinstance(x.v, (int, float)) else _says(x, x.v)
            reads = [y for y in b.reads(x)]
            if x.f is None or not any(n[0] == "r" for n in walk(x.tree)):
                if named and says:
                    self.say("check_fixed", x, f"{x.f or str(x.v).upper()} reads no figure of the model, so this check can never fail", "It says yes whatever the model does",
                             "Compare two figures that are worked out in different ways")
                continue
            if says is not True or x.key in m.lost:
                continue
            twin = self._same_figure(x)
            if twin:
                self.say("check_itself", x, f"{_neat(x.f)} compares {twin.where} with itself, so this check can never fail", "Both sides come from the same cell",
                         "Compare two figures that are worked out in different ways")
                continue
            if gap:
                y = self._restates(x)
                if y is not None:
                    copies.append((x, y))
                else:
                    copies.append((x, None))
                continue
            if (named or isinstance(x.v, str)) and not self._can_fail(x, reads):
                self.say("check_fixed", x, f"{_neat(x.f)} says {str(x.v).upper()} whatever its figures are, so this check can never fail", "Every figure it reads was changed and the answer stayed",
                         "Compare two figures, with a small tolerance, and let the answer depend on it")
                continue
            loose = self._tolerance(x) if not W._has(b.name(x), _WITHIN) else None
            if loose:
                self.say("check_loose", x, f"{_neat(x.f)} lets a difference of {show(loose[0])} pass", f"The figure it guards is {show(loose[1])}", "Allow a rounding difference and no more")
            if named:
                copies.append((x, self._restates(x)))
        told = set()
        for x, y in copies if not self.out or not all(c for _, c in copies) else ():
            alone = all(c for _, c in copies)
            if y is None or told and (alone or (x.sheet, x.r) in told):
                continue
            told.add((x.sheet, x.r))
            self.say("check_copy", x, f"{_neat(x.f)} works out {y.where} again with the formula of that cell", "It repeats the formula, so a wrong formula passes it" + (", and so does every check here" if alone else ""),
                     "Check it from the other side: the balance, the sum of the parts, the total of the statement", level=None if alone else "question")
        self._master(cells)

    def _same_figure(self, x: Cell) -> Cell | None:
        b = self.b
        for n in walk(x.tree):
            if n[0] == "o" and n[1] in ("=", "-", "<=", ">=") and n[2][0] == n[3][0] == "r" and not n[2][7] and not n[3][7]:
                y, z = b.cells.get(n[2][1:4]), b.cells.get(n[3][1:4])
                # closing cash of the cash flow against the cash of the balance sheet that is linked to it is a tie, not a check of nothing
                if y is not None and z is not None and b.source(y).key == b.source(z).key and (y.key == z.key or x.sheet in (y.sheet, z.sheet) and x.r in (y.r, z.r)):
                    return b.source(y)
        return None

    def _can_fail(self, x: Cell, reads: list) -> bool:
        m = self.m
        for k in [n[1:4] for n in x.refs if not (n[4] - n[2] or n[5] - n[3]) and n[1:4] not in self.b.cells][:20]:      # empty today: the test waits for its figure
            for w in (1.0, -1e6, 1e6, "x"):
                got = m.alone(x, {k: w})
                if got is None or isinstance(got, XlError) or _says(x, got) is not True:
                    return True
        for y in reads[:60]:
            v = m.v.get(y.key)
            words = [n[1] for q in (x, y) if q.tree is not None for n in walk(q.tree) if n[0] == "s"][:12]
            tries = [not v] if isinstance(v, bool) else [_opposite(v), "x", *words] if isinstance(v, str) else [XlError("#REF!")] if isinstance(v, XlError) else \
                [v * 1.1 + 1, v * 10 + 100, -v - 1, 0.0, v * 1e6 + 1e6, "x"] if isinstance(v, (int, float)) else [1.0, 1e6]
            for w in tries:
                got = m.alone(x, {y.key: w})
                if got is None or isinstance(got, XlError) or _says(x, got) is not True:
                    return True
        return not reads

    def _tolerance(self, x: Cell) -> tuple | None:
        """(what it lets pass, the figure it guards) when that is more than 1%."""
        b = self.b
        for n in walk(x.tree):
            if n[0] != "o" or n[1] not in ("<", "<=", ">", ">="):
                continue
            a, c = (n[2], n[3]) if n[1][0] == "<" else (n[3], n[2])
            if a[0] != "f" or a[1] != "ABS":
                continue
            tol = c[1] if c[0] == "n" else b.cells[c[1:4]].v if c[0] == "r" and not c[7] and c[1:4] in b.cells else None
            sides = [t for _, t in terms(a[2][0])] if a[2] else []
            vals = []
            for t in sides:
                try:
                    vals.append(abs(_num(self.m._one(self.m._ev(t, x)))))
                except (Unsupported, _Unknown, XlError):
                    return None
            if not isinstance(tol, (int, float)) or len(vals) < 2 or not max(vals):
                continue
            if tol >= max(vals) and tol >= 5 or tol > 0.01 * max(vals) and (tol > 1 or tol > 0.1 * max(vals)) and min(vals) > 1:
                return tol, max(vals)
        return None

    def _restates(self, x: Cell) -> Cell | None:
        """The cell whose own formula a check repeats: =ABS(Model!C8-(Model!C2-Model!C5))<1 where Model!C8 is =C2-C5."""
        b = self.b
        for n in walk(x.tree):
            if n[0] == "o" and n[1] in ("=", "-"):
                for one, other in ((n[2], n[3]), (n[3], n[2])):
                    y = b.cells.get(one[1:4]) if one[0] == "r" and not one[7] else None
                    if y is not None and y.tree is not None and other[0] in "of" and _bare(y.tree) == _bare(other):
                        return y
        return None

    def _master(self, cells: list) -> None:
        """'All checks pass' that leaves one of the checks out."""
        b = self.b
        by = defaultdict(list)
        for x, _ in cells:
            by[x.sheet, x.c].append(x)
        for (sh, c), xs in by.items():
            keys = {x.key: x for x in xs}
            for x in xs:
                mine = {y.key for y in b.reads(x)} & set(keys)
                if len(mine) < 2:
                    continue
                left = [y for y in xs if y.key != x.key and y.key not in mine and not ({z.key for z in b.reads(y)} & set(keys)) and x.key not in {z.key for z in b.reads(y)}]
                rows = [k[1] for k in mine]
                left = [y for y in left if min(rows) - 1 <= y.r <= max(rows) + 1 or len(left) == 1 and y.r < x.r]
                if left and len(left) < len(mine):
                    self.say("check_missed", x, f"{_neat(x.f or '')} does not read {b.called(left[0])} ({left[0].at})", "The overall answer stays good when that check fails", "Take every check into it")

    # ---- a verdict on a limit, the wrong way round
    def verdicts(self) -> None:
        b, m = self.b, self.m
        for x in b.formulas:
            if x.tree is None or x.key in m.lost or not is_check(x) or f"{x.where}" in self.known:
                continue
            m.in_time()
            reads = [y for y in b.reads(x) if y.num]
            lim = [y for y in reads if W.limit(b.name(y)) or b.header(*y.key) is not None and W.limit(b.header(*y.key).text)]
            meas = [y for y in reads if b.kind(y) in ("dscr", "icr", "leverage", "ltv") and y not in lim]
            if not meas or len({b.name(y) for y in meas}) != 1 or len(lim) > 1 or len(reads) > len(meas) + len(lim):
                continue
            y = meas[0]
            good = W.GOOD[b.kind(y)]
            at = lim[0].v if lim else next((n[1] for n in walk(x.tree) if n[0] == "n" and n[1]), None)
            if not at or at < 0:
                continue
            hi, lo = (m.alone(x, {z.key: at * k for z in meas}) for k in (10, 0.1))
            if isinstance(hi, bool) and (W._has(b.name(x), _BREACH) or not (W._has(b.name(x), W.CHECK + _MEETS) or W._has(x.sheet, W.CHECK))):
                continue
            a, c = _says(x, hi), _says(x, lo)
            if a is None or c is None or a == c:
                continue
            if a != (good > 0):
                self.say("verdict_turned", x, f"{_neat(x.f)} says '{hi if good > 0 else lo}' for a {'high' if good > 0 else 'low'} {b.name(y)[:30]}",
                         f"{b.name(y)[:30]} has to be {'at least' if good > 0 else 'at most'} {show(at)}", "Turn the comparison around")

    # ---- move an input, look at the results
_WITHIN = W._phrases("within|range|close to|reasonable|proche|dans la fourchette|ضمن")
_BREACH = W._phrases("breach|shortfall|fail|default|trap|lock up|lockup|below|exceed|violation|rupture|depassement|اخلال|خرق|مخالفة")
_MEETS = W._phrases("met|meet|comply|complies|compliance|pass|covenant ok|within|respecte|conforme|ملتزم|الالتزام|مستوفى")
_NAME = {"rate": "interest rate", "dscr": "debt service cover", "icr": "interest cover", "tv": "terminal value", "ev": "enterprise value", "irr": "IRR", "npv": "NPV", "ebitda": "EBITDA", "moic": "money multiple",
         "fcf": "free cash flow", "cfads": "cash for debt service", "ebit": "EBIT", "ebt": "profit before tax", "price": "price", "discount": "discount rate", "cost_price": "input price", "per_share": "value per share",
         "ltv": "loan to value", "tv_pv": "discounted terminal value", "pv": "present value", "eps": "earnings per share", "da": "depreciation", "lgd": "loss given default"}


def _opposite(v: str) -> str:
    return "ERROR" if verdict(v) else "OK"


def _bare_shape(x: Cell) -> tuple:
    """A formula with each reference by its distance: the same in every column of a row."""
    return tuple((n[1], *(v if fixed else v - o for v, o, fixed in zip(n[2:6], (x.r, x.c, x.r, x.c), n[6]))) if n[0] == "r" else n[:2] for n in walk(x.tree)) if x.tree is not None else ()


def _bare(tree) -> str:
    """A formula by the cells it reads and what it does with them, wherever it stands."""
    out = []
    for n in walk(tree):
        out.append(f"{n[1]}!{n[2:6]}" if n[0] == "r" else f"{n[1]}" if n[0] in "nsbou" else f"{n[1]}{len(n[2])}" if n[0] == "f" else "x")
    return " ".join(out)


def findings(b: Book, known: list = (), seconds: float = SECONDS) -> tuple:
    if b.too_big:
        return [], "the inputs were not moved to see how the model answers: the workbook holds too many cells"
    s = Shake(b, known, seconds)
    return s.run(), s.note


def questions(b: Book) -> list:
    """What looks wrong by the names of the rows and can't be proven from the formulas: findings in the same form, for a reader that knows
    finance to confirm or drop. Never for a person as they stand."""
    from engines.sheets.logic import Logic as Structure
    if b.too_big:
        return []
    one = Structure(b)
    two = Shake(b, one.run())
    two.run()
    return one.asked + two.asked


def check(path: str) -> tuple:
    """(findings, what could not be tested) for a workbook file: its structure (logic.py), then its inputs moved. A workbook without a model
    in it (a list, a data extract, a few sums) has nothing to test: ([], ""). What is proved wrong and what is a question both come back; each
    says what its repair does to the main results (effect.py), or why that isn't known."""
    seen = examine(path)
    return seen.found, seen.note


class Seen:
    """What one look at a workbook file gave: the findings of check(), and what they rest on, for a reader that says more (audit.py)."""

    def __init__(self, path: str):
        self.path, self.found, self.note = str(path), [], ""
        self.formulas = self.cells = 0
        self.wb = self.vals = None             # the workbook with its formulas, and with its figures
        self.undo: dict = {}                   # Logic.undo
        self.why = ""                          # why the figures are not freshly worked out
        self.recalc = True                     # False: the caller asked for the file as it is
        self.book: Book | None = None          # None: the findings of the logic were not looked for
        self.machine: Machine | None = None


NOT_ASKED = "it was not asked for"
SHORT = "the workbook is so large that the time for them ran out"


def examine(path: str, recalc: bool = True, seconds: float | None = None) -> Seen:
    """`seconds`: what the whole look may take, for a caller who has somebody waiting. What was not looked at then is in the note (SHORT)."""
    from openpyxl import load_workbook

    from engines.sheets import effect, qa
    end = None if seconds is None else time.monotonic() + seconds

    def left(most: float) -> float:
        return most if end is None else min(most, max(1.0, end - time.monotonic()))
    out = Seen(path)
    out.recalc = recalc
    if too_many_cells(path):
        out.note = "the logic of the model was not tested: the workbook holds too many cells"
        return out
    out.wb = wb = load_workbook(path)
    for ws in wb.worksheets:
        held = getattr(ws, "_cells", {}).values()
        out.cells += len(held)
        out.formulas += sum(1 for c in held if c.data_type == "f")
    if out.formulas < MIN_FORMULAS:
        if out.cells > MAX_CELLS:
            out.note = "the dates of the workbook were not tested: it holds too many cells"
            return out
        out.found = in_a_list(wb)                              # a list of payments has dates that can be turned
        for f in out.found:
            f.update(effect=None, effect_why="the workbook has no results that rest on it", weight=0.0)
        return out
    vals, why = qa.values_or_why(path) if recalc else (None, NOT_ASKED)
    out.vals, out.why = vals, why
    if vals is None:
        out.vals = vals = load_workbook(path, data_only=True)  # what the file itself remembers; without it nothing can be said
        first = next((c for ws in wb.worksheets for c in getattr(ws, "_cells", {}).values() if c.data_type == "f"), None)
        if first is None or vals[first.parent.title][first.coordinate].value is None:
            out.note = f"the logic of the model was not tested: {why}"
            return out
    b = Book(wb, vals)
    b.file = str(path)
    if b.too_big:
        out.note = "the logic of the model was not tested: the workbook holds too many cells"
        return out
    out.book = b
    one = Logic(b)
    one.seconds = None if end is None else end - time.monotonic()
    one.run()
    two = Shake(b, one.out, left(SECONDS))
    two.run()
    out.machine, out.undo = two.m, one.undo
    asked = one.asked + two.asked
    out.found = found = list({id(f): f for f in one.out + two.out + asked}.values())
    for f in asked:                                            # never read as a fault by somebody who takes the list as it is
        f["level"] = "question"
    for f in found:
        f.setdefault("level", "fault")
    two.m.end = time.monotonic() + left(10)
    out.found = found = effect._safe(lambda: effect.veto(b, found, two.m), lambda no: found)
    effect.attach(b, found, two.m, f"the figures could not be recalculated: {why}" if why else "", **({} if end is None else {"seconds": left(effect.SECONDS)}))
    for f in [f for f in found if f["rule"] == "circular" and f["fix"] and not why][:2]:
        effect.of_a_circle(b, f, two.m)
    late = sum(f["effect_why"] == effect.LATE for f in found)
    left = f"for {late} of {len(found)} findings the change in the main results was not worked out, because the time for it ran out" if late else ""
    slow = f"{one.left} of the comparisons were not made, because {SHORT}" if one.left else ""
    out.note = "; ".join(t for t in (two.note, slow, left) if t)
    return out


MIN_FORMULAS = 3
__all__ = ["Machine", "Seen", "Shake", "digits", "examine", "findings"]
