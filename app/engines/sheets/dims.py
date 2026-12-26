"""What a formula works out, from what goes into it: money, a count, a price for one, or a plain number. No model.

    fee [£ per case] x cases [thousand cases]  ->  money, in thousands        cost [£k] / cases [thousand cases]  ->  money for one, in single pounds
    cost [£k] / (1 - rate [%])  ->  money, in thousands                       cost [£k] / cost [£k]  ->  a plain number, a multiple

A Dim is (money, count, scale, currency, what is counted). None: nobody can say."""
from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple


class Dim(NamedTuple):
    money: int = 0
    count: int = 0
    scale: float = 1.0
    cur: str = ""
    of: str = ""                                           # "cases"
    lit: float | None = None                               # a number typed in the formula itself


PLAIN = Dim()
OTHER = "*"                                                # the currency of an exchange rate: what it multiplies is no longer in its own
ANY = Dim(lit=0.0)                                         # nothing, a dash, a nought: it goes with everything
_TOKEN = re.compile(r"""\s*(?:(?P<text>"(?:[^"]|"")*")|(?P<num>\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+)(?![\w!])
    |(?P<ref>(?:(?:'[^']+'|[A-Za-z_\u00c0-\u06ff][\w.]*)!)?\$?[A-Z]{1,3}\$?\d{1,7}(?::\$?[A-Z]{1,3}\$?\d{1,7})?)(?![\w(!])
    |(?P<fn>[A-Za-z_][\w.]*)\s*\(|(?P<name>[A-Za-z_\u00c0-\u06ff][\w.]*|\#[\w/!?]+)|(?P<op><=|>=|<>|[-+*/^%=<>&(),;]))""", re.X)
# which arguments of a function its result is of the kind of
_LIKE = {**dict.fromkeys("SUM MAX MIN AVERAGE MEDIAN IFERROR IFNA LARGE SMALL".split(), slice(None)),
         **dict.fromkeys("ABS ROUND ROUNDUP ROUNDDOWN MROUND INT TRUNC CEILING FLOOR N INDEX SUMIFS AVERAGEIFS MAXIFS MINIFS OFFSET".split(), slice(0, 1)),
         **dict.fromkeys("IF CHOOSE NPV XNPV".split(), slice(1, None)), **dict.fromkeys("SUMIF AVERAGEIF PMT PV".split(), slice(-1, None)), "XLOOKUP": slice(2, 3), "SUBTOTAL": slice(1, None)}
_PLAIN = set("IRR XIRR MIRR RATE AND OR NOT YEARFRAC".split())


def tokens(formula: str) -> list[tuple[str, str]] | None:
    """[(kind, text)] of a formula; None when it holds something nobody can read."""
    out, at = [], 0
    text = formula.lstrip("= +").rstrip()
    while at < len(text):
        m = _TOKEN.match(text, at)
        if not m:
            return None
        out.append((m.lastgroup, m.group(m.lastgroup)))
        at = m.end()
    return out


def refs(formula: str, sheet: str = "") -> list[tuple[str, str, str]]:
    """[(sheet, first cell, last cell)] a formula speaks of: ("Plan", "B5", "G5") of Plan!$B$5:G5. A cell alone is its own last one."""
    out = []
    for m in _TOKEN.finditer(formula):
        if m.lastgroup == "ref":
            where, _, area = m.group("ref").rpartition("!")
            a, _, b = area.replace("$", "").partition(":")
            out.append((where.strip("'") or sheet, a, b or a))
    return out


def like(xs) -> Dim | None:
    """Things added up, compared or chosen from are of one kind; one of them that nobody can place takes the kind of the others."""
    xs = [x for x in xs if x != ANY]
    known = [x for x in xs if x and x.lit is None]
    kinds = {(x.money, x.count, x.scale) for x in known}
    if len(kinds) == 1:
        return known[0] if None not in xs or known[0].money or known[0].count else None
    if known or None in xs:
        return None
    return xs[0] if len(xs) == 1 else PLAIN if xs else ANY


def times(a: Dim | None, b: Dim | None, sign: int = 1) -> Dim | None:
    if a is None or b is None:
        return None
    if a.lit is not None and b.lit is not None:
        return Dim(lit=a.lit * b.lit if sign > 0 else a.lit / b.lit if b.lit else 0.0)
    size = lambda x: 1 / x.lit if x.lit and x.lit >= 1000 and f"{x.lit:.0f}".rstrip("0") == "1" else x.scale  # noqa: E731  # "* 1000" turns thousands into ones
    if not (a.money or a.count or b.money or b.count):
        return PLAIN
    return Dim(a.money + sign * b.money, a.count + sign * b.count, size(a) * size(b) ** sign, "" if OTHER in (a.cur, b.cur) else a.cur or b.cur, a.of or b.of)


def of(formula: str, leaf: Callable[[str], Dim | None], cells: Callable[[str], list]) -> Dim | None:
    """The Dim of a formula. leaf("Plan!B5") gives that of a cell, cells("Plan!B5:G5") those of a range."""
    toks = tokens(formula)
    if toks is None:
        return None
    toks.append(("end", ""))
    pos = 0

    def is_op(*ops) -> bool:
        return toks[pos][0] == "op" and toks[pos][1] in ops

    def take():
        nonlocal pos
        pos += 1
        return toks[pos - 1]

    def compare():
        x, seen = added(), False
        while is_op("=", "<", ">", "<=", ">=", "<>", "&"):
            take()
            added()
            seen = True
        return PLAIN if seen else x

    def added():
        xs = [multiplied()]
        while is_op("+", "-"):
            take()
            xs.append(multiplied())
        return xs[0] if len(xs) == 1 else like(xs)

    def multiplied():
        x = power()
        while is_op("*", "/"):
            sign = 1 if take()[1] == "*" else -1
            x = times(x, power(), sign)
        return x

    def power():
        x = signed()
        while is_op("^"):
            take()
            signed()
            x = PLAIN if x and not (x.money or x.count) else None
        return x

    def signed():
        while is_op("+", "-"):
            take()
        x = atom()
        while is_op("%"):
            take()
            x = PLAIN
        return x

    def atom():
        kind, t = take()
        if kind == "text":
            return ANY
        if kind == "num":
            return Dim(lit=float(t))
        if kind == "ref":
            return like(cells(t)) if ":" in t else leaf(t)
        if kind == "op" and t == "(":
            x = compare()
            if not is_op(")"):
                raise ValueError(formula)
            take()
            return x
        if kind == "fn":
            args = []
            while not is_op(")"):
                if toks[pos][0] == "end":
                    raise ValueError(formula)
                if is_op(",", ";"):
                    take()
                    continue
                args.append(compare())
            take()
            name = t.upper().removeprefix("_XLFN.")
            if name == "SUMPRODUCT":
                x = args[0] if args else None
                for y in args[1:]:
                    x = times(x, y)
                return x
            return PLAIN if name in _PLAIN else like(args[_LIKE[name]]) if name in _LIKE else None
        return None                                        # a name, an error
    try:
        x = compare()
        return x if toks[pos][0] == "end" else None
    except (ValueError, IndexError, RecursionError, OverflowError):
        return None
