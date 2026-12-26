"""Shake a workbook: move one input, work the model out again in Python, and look at what happens. More interest that raises the cover, a higher
price that lowers the sales, a check that says OK whatever the figures are: none of that shows while a model stands still.

The evaluator is ours (LibreOffice takes a second for each start). It is trusted only where it gives the same figure as the recalculated
workbook; every other cell is left out, with all that depends on it, and the note says so.

    findings(book) -> ([finding...], "" or what could not be moved and why)"""
from __future__ import annotations

import math
import operator
import time
from collections import defaultdict

from engines.sheets import words as W
from engines.sheets.graph import Book, Cell, is_check, terms, verdict, walk
from engines.sheets.logic import Logic, digits, show
from meshpool_harness.xl_eval import _AGG, _SKIPS, _TAKES_ERRORS, Calc, Unsupported, XlError, _arith, _cmp, _each, _joined, _num, _plus, _Rng, _txt, _yes

SECONDS = 8.0                             # for one workbook, all inputs together
MAX_FORMULAS = 60_000
MAX_READS = 4_000_000                     # cells read through ranges, all formulas together


class _Unknown(Exception):
    """A figure this evaluator does not know."""


_LOST = object()


class Machine:
    def __init__(self, b: Book, seconds: float = SECONDS):
        self.b, self.end = b, time.monotonic() + seconds
        self.fn = Calc.__new__(Calc)
        full = any(x.v is not None for x in b.formulas[:50])
        self.v = {k: "" if full and x.v is None and x.f else _plain(x.v) for k, x in b.cells.items()}          # ="" is a text, and no empty cell
        self.wide = 0                                                  # inside SUMPRODUCT, where ranges are worked through cell by cell
        self.why = ""
        self.lost: set = set()
        self._cells: dict = {}
        self._reach: dict = {}
        self._needs: dict = {}
        self._order()
        if not self.why:
            self._calibrate()

    # ---- order
    def _order(self) -> None:
        b = self.b
        if len(b.formulas) > MAX_FORMULAS:
            self.why = f"{len(b.formulas):,} formulas are more than this test covers"
            return
        reads, need, users = 0, {}, defaultdict(list)
        for x in b.formulas:
            ks = set()
            for n in x.refs:
                ys = b.inside(n)
                reads += len(ys)
                ks.update(y.key for y in ys if y.f)
            if reads > MAX_READS:
                self.why = "its formulas read more cells than this test covers"
                return
            need[x.key] = len(ks)
            for k in ks:
                users[k].append(x.key)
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
        self.loops = [x.key for x in b.formulas if x.key not in got]   # in a circle, or behind one
        self.at = {k: i for i, k in enumerate(order + self.loops)}
        self.users = users
        self.direct: dict = defaultdict(set)                           # typed cell -> the formulas that read it
        for x in b.formulas:
            for n in x.refs:
                for y in b.inside(n):
                    if not y.f:
                        self.direct[y.key].add(x.key)

    # ---- one formula
    def _get(self, k):
        v = self.v.get(k)
        if v is _LOST:
            raise _Unknown
        return v

    def _range(self, n) -> _Rng:
        ks = self._cells.get(n)
        if ks is None:
            _, sh, r1, c1, r2, c2 = n[:6]
            if (r2 - r1 + 1) * (c2 - c1 + 1) > 50_000:
                n2 = self.b._clip(n)
                r2 = min(r2, max(self.b.by_sheet.get(sh, {}), default=1))
                if (r2 - r1 + 1) * (c2 - c1 + 1) > 50_000 or n2 is None:
                    raise Unsupported("range")
            ks = self._cells[n] = ([(sh, r, c) for r in range(r1, r2 + 1) for c in range(c1, c2 + 1)], (r2 - r1 + 1, c2 - c1 + 1))
        out = _Rng(self._get(k) for k in ks[0])
        out.shape = ks[1]
        out.open = n[4] - n[2] >= 1_048_575
        return out

    def run(self, x: Cell):
        try:
            v = self._ev(x.tree, x)
            if isinstance(v, _Rng):
                if len(v) != 1:
                    raise Unsupported("array")
                v = v[0]
            return 0.0 if v is None else v
        except XlError as e:
            return e
        except ArithmeticError:                                        # a division by zero or a figure out of range that no function foresaw
            raise Unsupported("arithmetic") from None

    def _ev(self, n, x):
        v = self._value(n, x)
        if isinstance(v, _Rng) and len(v) != 1 and not self.wide and not self._array(x) and n[0] != "r" and (n[0] != "f" or n[1] not in ("INDEX", "CHOOSE")):
            raise Unsupported("array")                                 # SUM(A1:A3*B1:B3) in a plain cell: each program does its own thing with it
        return v

    def _array(self, x) -> bool:
        return x.f is not None and x.key in self.b.arrays

    def _value(self, n, x):
        t = n[0]
        if t in "nsb":
            return n[1]
        if t == "r":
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
                return _each(lambda p, q: _joined(p) + _joined(q), a, c)
            if not isinstance(a, _Rng) and not isinstance(c, _Rng):
                return _arith(op, a, c) if op in "+-*/^" else _cmp(op, a, c)
            if op in _FAST:
                fast = _vector(_FAST[op], a, c)
                if fast is not None:
                    return fast
            return _each((lambda p, q: _arith(op, p, q)) if op in "+-*/^" else (lambda p, q: _cmp(op, p, q)), a, c)
        if t == "u":
            return _each((lambda p: -_num(p)) if n[1] == "-" else (lambda p: _num(p) / 100), self._ev(n[2], x))
        if t == "x":
            return None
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
        if f == "IF":
            c = self._one(self._ev(a[0], x))
            c = _yes(c)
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
            return _each(lambda p: isinstance(p, XlError) and (f == "ISERROR" or (p.code == "#N/A") == (f == "ISNA")), v) if isinstance(v, _Rng) and len(v) != 1 else False
        if f in ("ROW", "COLUMN"):
            r, c = (x.r, x.c) if not a else (a[0][2], a[0][3]) if a[0][0] == "r" else (None, None)
            if r is None:
                raise Unsupported(f)
            return float(r if f == "ROW" else c)
        got = []
        self.wide += f == "SUMPRODUCT"
        try:
            for n in a:
                try:
                    v = self._ev(n, x)
                except XlError as e:
                    if f not in _TAKES_ERRORS:
                        raise
                    v = e
                if f in _SKIPS and isinstance(v, str) and n[0] not in "rs":
                    raise Unsupported("a text handed on by a function")
                got.append(_Rng([v]) if n[0] == "r" and not n[7] and f in _AGG else v)
        finally:
            self.wide -= f == "SUMPRODUCT"
        return self.fn._func(f, got)

    # ---- the whole model
    def _calibrate(self) -> None:
        """Work every formula out once from the recalculated figures; one that comes out differently is not trusted."""
        b, odd = self.b, defaultdict(int)
        for k in self.at:
            x = b.cells[k]
            if time.monotonic() > self.end:
                self.why = "it is too large to work out in the time this test has"
                return
            try:
                if x.tree is None:
                    raise Unsupported("syntax")
                v = self.run(x)
            except (Unsupported, _Unknown, RecursionError, TypeError, IndexError, KeyError, ValueError, OverflowError) as e:
                self.lost.add(k)
                odd[str(e)[:20]] += 1
                continue
            if not _agree(v, self.v[k]):
                if x.v is None and not self.b_has_values:
                    self.v[k] = v
                    continue
                self.lost.add(k)
                odd["a different figure"] += 1
        self.odd = dict(odd)

    @property
    def b_has_values(self) -> bool:
        return any(x.v is not None for x in self.b.formulas[:50])

    def needs(self, key) -> tuple:
        """The formulas a formula reads."""
        if key not in self._needs:
            self._needs[key] = tuple({y.key for y in self.b.reads(self.b.cells[key]) if y.f})
        return self._needs[key]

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
            circle = set(self.loops)
            for rounds in range(60 if circle.intersection(ks) else 1):
                far = 0.0
                for k in ks:
                    if rounds and k not in circle:
                        continue
                    old = self.v.get(k)
                    if k in self.lost:
                        v = _LOST
                    else:
                        try:
                            v = self.run(self.b.cells[k])
                        except (_Unknown, Unsupported, RecursionError, TypeError, IndexError, KeyError, ValueError, OverflowError):
                            v = _LOST
                    self.v[k] = out[k] = v
                    if isinstance(v, float) and isinstance(old, (int, float)):
                        far = max(far, abs(v - old) / max(1.0, abs(v)))
                if far < 1e-9:
                    break
                if time.monotonic() > self.end:
                    raise TimeoutError
        finally:
            self.v.update(keep)
        return {k: v for k, v in out.items() if v is not _LOST}

    def alone(self, x: Cell, changes: dict):
        """What one formula says when the cells it reads are changed and nothing else is; None when that is not known."""
        keep = {k: self.v.get(k) for k in changes}
        try:
            self.v.update(changes)
            return self.run(x)
        except (_Unknown, Unsupported, RecursionError, TypeError, IndexError, KeyError, ValueError, OverflowError):
            return None
        finally:
            self.v.update(keep)


_FAST = {"+": _plus, "-": lambda p, q: _plus(p, -q), "*": operator.mul}


def _vector(fn, a, c):
    """a + b, a - b, a * b over ranges that hold numbers alone; None when they hold anything else."""
    u, w = a if isinstance(a, _Rng) else [a], c if isinstance(c, _Rng) else [c]
    if not (all(type(p) is float for p in u) and all(type(p) is float for p in w)):
        return None
    if len(u) == len(w):
        if len(u) > 1 and a.dims() != c.dims() or getattr(a, "open", False) or getattr(c, "open", False):
            return None
        out = _Rng(map(fn, u, w))
    elif len(w) == 1:
        out = _Rng(fn(p, w[0]) for p in u)
    elif len(u) == 1:
        out = _Rng(fn(u[0], q) for q in w)
    else:
        return None
    big = a if len(u) > 1 else c
    if getattr(big, "open", False):
        return None
    out.shape = big.dims() if isinstance(big, _Rng) else (1, 1)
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
def _says(x: Cell, v) -> bool | None:
    """What a check cell answers with a value: 1 and 0 count where the formula ends in them."""
    got = verdict(v) if not isinstance(v, float) else None
    if got is None and isinstance(v, (int, float)) and v in (0, 1) and _one_zero(x):
        return bool(v)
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
        for fn in (self.checks, self.verdicts, self.moves):
            n = len(self.out)
            try:
                fn()
            except Exception as e:  # noqa: BLE001 - one test that stumbles never hides the others
                from meshpool_harness.core.swallowed import swallowed
                swallowed(e, f"sheets.shake.{fn.__name__}")
                del self.out[n:]
        n = len(self.m.lost)
        if n and not self.note and n > 0.02 * len(self.b.formulas):
            self.note = f"{n} of {len(self.b.formulas)} formulas could not be worked out here ({', '.join(sorted(self.m.odd)[:3])}), so nothing was moved through them"
        return self.out

    # ---- can a check fail?
    def _check_cells(self) -> list:
        b, out = self.b, []
        for x in b.cells.values():
            named = W._has(x.sheet, W.CHECK) or W._has(b.name(x), W.CHECK) or (b.named(x)[2] is not None and W._has(b.named(x)[2].text, W.CHECK))
            if x.f and x.tree is not None and (is_check(x) or named and _one_zero(x)):
                out.append((x, bool(named)))
            elif named and isinstance(x.v, bool) and x.c > min(b.by_sheet[x.sheet][x.r]):
                out.append((x, True))
        return out

    def checks(self) -> None:
        b, m = self.b, self.m
        cells = self._check_cells()
        self._found = cells
        copies = []
        for x, named in cells:
            says = _says(x, x.v)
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
                self.say("check_itself", x, f"{x.f[:70]} compares {twin.where} with itself, so this check can never fail", "Both sides come from the same cell",
                         "Compare two figures that are worked out in different ways")
                continue
            if (named or isinstance(x.v, str)) and not self._can_fail(x, reads):
                self.say("check_fixed", x, f"{x.f[:70]} says {str(x.v).upper()} whatever its figures are, so this check can never fail", "Every figure it reads was changed and the answer stayed",
                         "Compare two figures, with a small tolerance, and let the answer depend on it")
                continue
            loose = self._tolerance(x) if not W._has(b.name(x), _WITHIN) else None
            if loose:
                self.say("check_loose", x, f"{x.f[:70]} lets a difference of {show(loose[0])} pass", f"The figure it guards is {show(loose[1])}", "Allow a rounding difference and no more")
            if named:
                copies.append((x, self._restates(x)))
        if len(copies) >= 1 and all(c for _, c in copies) and not self.out:
            x, y = copies[0]
            self.say("check_copy", x, f"{x.f[:70]} works out {y.where} again with the formula of that cell", "It repeats the formula, so a wrong formula passes it, and so does every check here",
                     "Check it from the other side: the balance, the sum of the parts, the total of the statement")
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
            if tol > 0.01 * max(vals) and (tol > 1 or tol > 0.1 * max(vals)) and min(vals) > 1:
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
                    self.say("check_missed", x, f"{(x.f or '')[:70]} does not read {b.called(left[0])} ({left[0].at})", "The overall answer stays good when that check fails", "Take every check into it")

    # ---- a verdict on a limit, the wrong way round
    def verdicts(self) -> None:
        b, m = self.b, self.m
        for x in b.formulas:
            if x.tree is None or x.key in m.lost or not is_check(x) or f"{x.where}" in self.known:
                continue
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
                self.say("verdict_turned", x, f"{x.f[:70]} says '{hi if good > 0 else lo}' for a {'high' if good > 0 else 'low'} {b.name(y)[:30]}",
                         f"{b.name(y)[:30]} has to be {'at least' if good > 0 else 'at most'} {show(at)}", "Turn the comparison around")

    # ---- move an input, look at the results
    def _driver(self, x: Cell) -> str:
        b = self.b
        lab = b.named(x)[0]
        k = b.kind(x)
        if W._has(lab, _SHOCK) or W.base(lab) or W.actual(lab) or W.shock(lab) or k in ("price", "rent", "volume", "revenue", "debt", "invested", "entry_price", "shares") and b.unit(x)[0] == "pct" or (
                k in ("growth", "margin", "tax_rate", "discount", "rate", "vacancy", "occupancy", "churn") and x.v in (0, 1, 2, 3) and b.unit(x)[0] != "pct"):
            return ""                                              # a change to a figure, not the figure
        if k == "growth":
            s = next((kk for kk in ("cost", "price", "rent", "volume", "capex", "nwc") if W._has(lab, dict(W._KINDS)[kk])), "")
            return "cost" if s in ("cost", "rent") and not W._has(lab, dict(W._KINDS)["revenue"]) else s if s in ("capex", "nwc") else "growth"
        if k in ("margin", "price") and W._has(lab, dict(W._KINDS)["cost"]):
            return "cost"
        return k

    def moves(self) -> None:
        b, m = self.b, self.m
        todo = [(self._driver(x), x) for x in self.inputs()]
        has_elastic = any(k == "elasticity" for k, _ in todo)
        todo = [(k, x) for k, x in todo if k in W.MOVES and not W.limit(b.name(x)) and not W._has(b.name(x), _NEITHER) and not (k == "price" and has_elastic)
                and x.v and (x.v > 0 or k in ("cost", "capex", "debt") and not any(y.num and y.v > 0 for y in b.by_sheet[x.sheet][x.r].values()))]
        rank = {k: i for i, k in enumerate(W.MOVES)}
        turn = defaultdict(int)                                        # the first input of each kind goes before the second of any
        order = []
        for k, x in todo:
            order.append((turn[k], rank[k], len(order), k, x))
            turn[k] += 1
        done = 0
        said: set = set()
        by = defaultdict(set)
        for y in b.formulas:
            if y.num and not is_check(y):
                by[b.kind(y)].add(y.key)
        for _, _, _, k, x in sorted(order, key=lambda t: t[:3]):
            if time.monotonic() > m.end:
                break
            done += 1
            v = float(x.v)
            up = v * 1.1 if k in ("cost", "capex", "debt", "cost_price", "price", "volume", "invested", "entry_price", "shares", "revenue", "rent") or abs(v) > 1 else v + 0.1 * abs(v)
            try:
                new = m.move({x.key: up}, set().union(*(by[kk] for kk in W.MOVES[k])))
            except TimeoutError:
                break
            self._judge(k, x, up, new, said)
        if done < len(order):
            self.note = f"{done} of {len(order)} inputs were moved to see how the model answers; the model is too large to move the rest in time"

    def _judge(self, k: str, x: Cell, up: float, new: dict, said: set) -> None:
        b, m = self.b, self.m
        want = W.MOVES[k]
        lines: dict = defaultdict(list)
        for key, v in new.items():
            y = b.cells[key]
            if not isinstance(v, float) or not y.num or is_check(y) or W._has(y.sheet, W.CHECK):
                continue
            kk = b.kind(y)
            if kk not in want:
                continue
            spot = b.place.get(key)
            lab = b.named(y)[0]
            if W._has(lab, _NEITHER) or W.limit(lab) or (kk in W.RATIOS) != b.is_ratio(y) and kk in W.RATIOS or kk in W.MONEY and b.is_ratio(y):
                continue
            lines[(kk, id(spot[0][1])) if spot else (kk, key)].append((m.at[key], y, v))
        for (kk, _), hits in lines.items():
            sign = want[kk]
            old = [(i, y, v) for i, y, v in hits if abs(v - y.v) > 1e-7 * max(1e-6, abs(y.v))]
            size = kk in ("interest", "tax", "cost", "debt_service")       # shown with a minus in some models
            if not old or any(((abs(v) - abs(y.v)) if size else v - y.v) * sign > 0 for _, y, v in old):
                continue
            if any(y.v < 0 for _, y, _ in old) and not size and kk in ("leverage", "icr", "dscr", "ltv", "margin", "tv", "ev", "equity_value", "per_share", "revenue", "irr", "npv", "net_income", "ebt"):
                continue
            _, y, v = min(old, key=lambda t: t[0])
            if y.key in said or f"{y.where}" in self.known or self._explained(y) or self._mixed(k, kk, x, y, new) or not self._one_way(x, up, y, new):
                continue
            said.update(z.key for _, z, _ in old)
            said.update(z for z in m.reach(y.key))
            self.say("moves_wrong", y, f"when {b.called(x)} ({x.where}) goes from {show(x.v, x)} to {show(up, x)}, it goes from {show(y.v, y)} to {show(v, y)}",
                     f"More {_NAME.get(k, k.replace('_', ' '))} has to give {'more' if sign > 0 else 'less'} {_NAME.get(kk, kk.replace('_', ' '))}",
                     f"Look for a turned sign or division in {(y.f or '')[:50]}")

    def _one_way(self, x: Cell, up: float, y: Cell, new: dict) -> bool:
        """Every way in which the input reaches a result pushes it to the same side. Two that pull against each other (a margin that raises the
        profit and the loan that was sized on it) can end up either side, and nothing is said of that."""
        m = self.m
        moved = {**{k: v for k, v in new.items() if isinstance(v, float)}, x.key: up}
        todo, seen, steps = [y.key], set(), 0
        while todo and steps < 400:
            k = todo.pop()
            if k in seen or k == x.key:
                continue
            seen.add(k)
            steps += 1
            was, sides = m.v.get(k), set()
            for z in self.b.reads(self.b.cells[k]):
                v = moved.get(z.key)
                if v is None or not z.num or abs(v - z.v) <= 1e-9 * max(1e-6, abs(z.v)):
                    continue
                got = m.alone(self.b.cells[k], {z.key: v})
                if not isinstance(got, float) or not isinstance(was, float):
                    return False
                if abs(got - was) > 1e-9 * max(1e-6, abs(was)):
                    sides.add(got > was)
                    todo.append(z.key)
            if len(sides) > 1:
                return False
        return steps < 400

    def _explained(self, y: Cell) -> bool:
        """A finding already names a cell that this result is worked out from."""
        return any(f"{k[0]}!{self.b.cells[k].at}" in self.known for k in self._behind(y, 25))

    def _mixed(self, k: str, kk: str, x: Cell, y: Cell, new: dict) -> bool:
        """The input also acts in a way that explains the move: a lower tax with a higher rate on a loss, a price that also sets the debt."""
        b = self.b
        kinds = {b.kind(b.cells[z]) for z in new}
        if k in ("discount", "tax_rate") and kk in ("ev", "equity_value", "per_share", "npv") and "tax_rate" == k:
            return True
        if k == "tax_rate" and any(b.kind(b.cells[z]) in ("ebt", "ebit") and (b.cells[z].v or 0) < 0 for z in self._behind(y, 4) if b.cells[z].num):
            return True
        if k in ("debt", "entry_multiple", "entry_price") and kk in ("irr", "moic", "equity_value") and "invested" in kinds and k == "debt":
            return True
        if k == "shares" and "equity_value" in kinds or k == "revenue" and kk not in ("revenue", "gross_profit"):
            return True
        return k == "rate" and kk in ("net_income", "ebt", "dscr", "icr") and any(b.kind(b.cells[z]) in ("base_rate", "interest_income") for z in new)


_NEITHER = W._phrases("after tax|net of tax|apres impot|بعد الضريبة|gap|v|versus|change|variance|difference|growth of|per cent of|% of|as % of|days|check|saving|shield|income on|received|loss|headroom|sensitivity|ecart|variation|التغير|الفرق|income")
_SHOCK = W._phrases("shock|stress|sensitivity|delta|change|fall|drop|cut|step|choc|صدمة|تغير|اختبار الضغط")
_WITHIN = W._phrases("within|range|close to|reasonable|proche|dans la fourchette|ضمن")
_BREACH = W._phrases("breach|shortfall|fail|default|trap|lock up|lockup|below|exceed|violation|rupture|depassement|اخلال|خرق|مخالفة")
_MEETS = W._phrases("met|meet|comply|complies|compliance|pass|covenant ok|within|respecte|conforme|ملتزم|الالتزام|مستوفى")
_NAME = {"rate": "interest rate", "dscr": "debt service cover", "icr": "interest cover", "tv": "terminal value", "ev": "enterprise value", "irr": "IRR", "npv": "NPV", "ebitda": "EBITDA", "moic": "money multiple",
         "fcf": "free cash flow", "cfads": "cash for debt service", "ebit": "EBIT", "ebt": "profit before tax", "price": "price", "discount": "discount rate", "cost_price": "input price", "per_share": "value per share",
         "ltv": "loan to value", "tv_pv": "discounted terminal value", "pv": "present value", "eps": "earnings per share", "da": "depreciation", "lgd": "loss given default"}


def _opposite(v: str) -> str:
    return "ERROR" if verdict(v) else "OK"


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


def check(path: str) -> tuple:
    """(findings, what could not be tested) for a workbook file: its structure (logic.py), then its inputs moved. A workbook without a model
    in it (a list, a data extract, a few sums) has nothing to test: ([], "")."""
    from openpyxl import load_workbook

    from engines.sheets import logic, qa
    wb = load_workbook(path)
    n = 0
    for ws in wb.worksheets:
        n += sum(1 for c in getattr(ws, "_cells", {}).values() if c.data_type == "f")
    if n < MIN_FORMULAS:
        return [], ""
    vals, why = qa.values_or_why(path)
    if vals is None:
        vals = load_workbook(path, data_only=True)             # what the file itself remembers; without it nothing can be said
        first = next((c for ws in wb.worksheets for c in getattr(ws, "_cells", {}).values() if c.data_type == "f"), None)
        if first is None or vals[first.parent.title][first.coordinate].value is None:
            return [], f"the logic of the model was not tested: {why}"
    b = Book(wb, vals)
    if b.too_big:
        return [], "the logic of the model was not tested: the workbook holds too many cells"
    out = logic.findings(wb, vals, b)
    more, note = findings(b, out)
    return out + more, note


MIN_FORMULAS = 6
__all__ = ["Machine", "Shake", "digits", "findings"]
