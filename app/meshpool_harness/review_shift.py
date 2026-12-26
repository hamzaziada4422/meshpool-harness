"""Rows or columns put into (or taken out of) the middle of a sheet, for review_cells: which line became which, and what a
formula reads once the lines have moved.

A formula that only follows its lines (=B5*C5 is =B6*C6 one row lower, a total grows with the row put in above it) was not
edited. One that also became an average, or got a tax added, was. To tell them apart, a formula is written as it would
read in the other version of the sheet and compared there."""
from __future__ import annotations

from meshpool_harness import xl_refs as R
from meshpool_harness.review_ooxml import align


class Shift:
    """One sheet whose lines moved. axis 0: rows, 1: columns; to: {place now: place before}."""

    def __init__(self, axis: int, to: dict, na: int, nb: int, added: list, gone: list):
        self.axis, self.to, self.na, self.nb, self.added, self.gone = axis, to, na, nb, added, gone
        self.fro = {m: n for n, m in to.items()}

    @property
    def kind(self) -> str:
        return "columns" if self.axis else "rows"

    def old(self, n):
        return self.to.get(n) or (n - self.nb + self.na if n > self.nb else None)

    def new(self, m):
        return self.fro.get(m) or (m - self.na + self.nb if m > self.na else None)

    def cell(self, rc, back=False):
        """Where the cell rc of the new sheet was in the old one (back: the other way); None: it is only in one of them."""
        n = (self.new if back else self.old)(rc[self.axis])
        return None if n is None else (n, rc[1]) if self.axis == 0 else (rc[0], n)

    def span(self, a, b, back):
        """A range of lines in the other version. A line that is only here does not count at its ends: a total that was
        stretched over a new last row reads the same rows as before, and that row."""
        f = self.new if back else self.old
        a, b = min(a, b), max(a, b)
        while a < b and f(a) is None:
            a += 1
        while b > a and f(b) is None:
            b -= 1
        a, b = f(a), f(b)
        return None if a is None or b is None else (a, b)


def find(a: dict, b: dict, axis: int, like) -> Shift | None:
    """The move that turns the lines a {number: text} into b; None when reading every line in its place explains as much."""
    ka, kb = sorted(a), sorted(b)
    if not ka or not kb or ka == kb and all(a[k] == b[k] for k in ka):
        return None
    na, nb = max(ka), max(kb)
    la, lb = ([x.get(i, "") for i in range(1, n + 1)] for x, n in ((a, na), (b, nb)))
    if la[:min(na, nb)] == lb[:min(na, nb)]:
        return None
    to = {st[2] + 1: st[1] + 1 for st in align(la, lb, like, 0.5) if st[0] in ("same", "changed")}
    moved = [n for n, m in to.items() if n != m and lb[n - 1]]
    stay = [n for n, m in to.items() if n == m and lb[n - 1]]
    alike = sum(la[to[n] - 1] == lb[n - 1] for n in moved)
    near = sum(like(la[to[n] - 1], lb[n - 1]) for n in moved)     # every price changed as well: the names still tell
    if not moved or not (alike or near >= 1.5) or (axis == 1 and not stay and alike < 2):
        return None
    if alike and sum(la[m - 1] == lb[n - 1] for n, m in to.items()) <= sum(x == y and bool(x) for x, y in zip(la, lb)):
        return None
    if not alike and near + sum(like(la[to[n] - 1], lb[n - 1]) for n in stay) <= 1 + sum(like(x, y) for x, y in zip(la, lb) if x and y):
        return None
    was = set(to.values())
    return Shift(axis, to, na, nb, [n for n in range(1, nb + 1) if n not in to and lb[n - 1]],
                 [m for m in range(1, na + 1) if m not in was and la[m - 1]])


def formula(text: str, home: str, shifts: dict, back=False) -> str | None:
    """A formula of the sheet `home` as it reads in the other version: from the new sheets to the old ones, or with back
    from the old to the new. shifts: {sheet name: Shift}. None when it reads a line the other version does not have."""
    from meshpool_harness.review_cells import col_n, col_s
    lost = []

    def one(m):
        sh = None if m.group("skip") else shifts.get(R._sheet_of(m) or home)
        if sh is None:
            return m.group(0)
        name = m.group("sheet") or ""
        if m.group("c1") is None:
            cols = m.group("cols")
            if (cols is None) == bool(sh.axis):                    # whole columns while rows moved, or the other way round
                return m.group(0)
            x, y = cols.split(":") if cols else (m.group("w1"), m.group("w2"))
            got = sh.span(col_n(x.strip("$").upper()), col_n(y.strip("$").upper()), back) if cols else sh.span(int(x), int(y), back)
            if got is None:
                lost.append(m.group(0))
                return "#REF!"
            if cols:
                return name + ":".join(("$" if t[0] == "$" else "") + col_s(n) for t, n in zip((x, y), got))
            return f"{name}{m.group('b1')}{got[0]}:{m.group('b2')}{got[1]}"
        c1, c2 = m.group("c1"), m.group("c2") or ""
        d1, d2, e1, e2 = "$" * c1.startswith("$"), "$" * c2.startswith("$"), m.group("a1"), m.group("a2")
        r1, r2, c1, c2 = m.group("r1"), m.group("r2"), c1.strip("$").upper(), c2.strip("$").upper()
        p, q = [int(r1), col_n(c1)], [int(r2), col_n(c2)] if c2 else None
        got = sh.span(p[sh.axis], (q or p)[sh.axis], back)
        if got is None:
            lost.append(m.group(0))
            return "#REF!"
        if q and p[sh.axis] > q[sh.axis]:
            got = got[::-1]
        p[sh.axis] = got[0]
        out = f"{d1}{col_s(p[1])}{e1}{p[0]}"
        if q:
            q[sh.axis] = got[1]
            out += f":{d2}{col_s(q[1])}{e2}{q[0]}"
        return name + out
    if not shifts:
        return text
    out = R._REFS.sub(one, text)
    return None if lost else out


def refs(text: str, shift: Shift | None, back=False) -> str:
    """The cells a rule, a merge or a comment covers ("B2:B6 D4"), in the other version."""
    if shift is None:
        return text
    return " ".join(sorted(x for x in (formula(r, "", {"": shift}, back) for r in (text or "").split()) if x))
