"""How much of a figure arrives in a total: 1 when it is added, 0.85 when it is turned into pounds first, 0.02 when only two per cent of it are, and
0 when it is merely looked at, as the condition of an IF is. The formulas between the two are gone through once, with the values the workbook holds."""
from __future__ import annotations

from engines.sheets.graph import Book, Cell

CELLS, DEEP = 2000, 60                            # more formulas than this between the two: not known


class _Unknown(Exception):
    pass


def share(b: Book, x: Cell, y: Cell) -> float | None:
    """What the total x grows by when y grows by one. None: it can't be told, as with a figure that is looked up."""
    done: dict = {y.key: 1.0}
    way: set = set()

    def cell(z: Cell) -> float:
        if z.key not in done:
            if z.key in way or len(way) > DEEP or len(done) > CELLS:
                raise _Unknown
            way.add(z.key)
            done[z.key] = of(z.tree)[1] if z.tree is not None else 0.0
            way.discard(z.key)
        return done[z.key]

    def both(u: tuple, v: tuple, op: str) -> tuple:
        (p, dp), (q, dq) = u, v
        if op in "+-":
            k = 1 if op == "+" else -1
            return None if p is None or q is None else p + k * q, dp + k * dq
        if not dp and not dq and (p is None or q is None or op not in "*/"):
            return None, 0.0
        if op not in "*/" or dq and p is None or dp and q is None or op == "/" and (not q or dq and p is None):
            raise _Unknown
        if op == "*":
            return None if p is None or q is None else p * q, (dp * q if dp else 0.0) + (dq * p if dq else 0.0)
        return None if p is None else p / q, dp / q - (dq * p / q / q if dq else 0.0)

    def listed(args: list) -> list:
        out = []
        for a in args:
            out += [(z.v, cell(z)) for z in b.inside(a) if z.num] if a[0] == "r" and a[7] else [of(a)]
        return out

    def of(n) -> tuple:
        """(the value of a part of a formula or None, what it grows by)"""
        kind = n[0]
        if kind == "n":
            return float(n[1]), 0.0
        if kind == "r" and not n[7]:
            z = b.cells.get(n[1:4])
            return (0.0, 0.0) if z is None else (z.v if z.num else None, cell(z))
        if kind == "u":
            v, d = of(n[2])
            k = {"-": -1.0, "%": 0.01}.get(n[1], 1.0)
            return None if v is None else v * k, d * k
        if kind == "o" and n[1] in ("+", "-", "*", "/"):
            return both(of(n[2]), of(n[3]), n[1])
        if kind == "o" or kind in "sbe":
            if kind == "o" and n[1] == "^" and any(of(a)[1] for a in n[2:4]):
                raise _Unknown
            return None, 0.0                                       # a comparison, a text: no amount
        if kind != "f":
            raise _Unknown
        name, args = n[1], n[2]
        if name == "IF" and len(args) > 1:
            return None, max((of(a)[1] for a in args[1:]), key=abs)
        if name in ("IFERROR", "ROUND", "ROUNDUP", "ROUNDDOWN") and args:
            return of(args[0])
        if name in ("COUNT", "COUNTA", "COUNTIF", "COUNTIFS"):
            return None, 0.0
        if name in ("SUM", "AVERAGE", "MAX", "MIN"):
            xs = listed(args)
            vs = [v for v, _ in xs]
            if name in ("SUM", "AVERAGE"):
                k = 1.0 if name == "SUM" else 1.0 / max(len(xs), 1)
                return None if None in vs else sum(vs) * k, sum(d for _, d in xs) * k
            return None if None in vs or not vs else max(vs) if name == "MAX" else min(vs), max((d for _, d in xs), key=abs, default=0.0)
        if any(of(a)[1] if a[0] != "r" or not a[7] else any(cell(z) for z in b.inside(a)) for a in args):
            raise _Unknown
        return None, 0.0

    try:
        return of(x.tree)[1]
    except (_Unknown, RecursionError, OverflowError):
        return None
