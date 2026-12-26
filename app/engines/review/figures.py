"""The figures of a text, however they are written, and what a repair did to them.

    numbers(text) -> its figures, in the digits of any language, with a point or a comma for the decimals
    known(n, text) -> does the text hold this figure
    worked_out(n, text) -> is it the sum, difference, product, change, share or average of the few figures in this text
    moved(before, after, asked, known) -> the lines whose figures a repair changed although nobody objected to them"""
from __future__ import annotations

import bisect
import difflib
import re
import unicodedata
from collections import Counter

_THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:([,.' \u2019])\d{3})(?:\1\d{3})*(?!\d)")
_MARKS = str.maketrans("\u066b\u066c\u066a\u00a0\u202f\u2212", ".,%  -")


def west(text) -> str:
    """The text with western digits and marks, no thousands marks, and a point before the decimals."""
    t = str(text)
    if not t.isascii():
        t = "".join(str(unicodedata.digit(c)) if c.isdecimal() else c for c in t.translate(_MARKS))
    t = _THOUSANDS.sub(lambda m: "".join(c for c in m[0] if c.isdigit()), t)
    return re.sub(r"(?<=\d),(?=\d)", ".", t)


def numbers(text) -> list:
    from engines.research.library import parse_numbers
    return parse_numbers(west(text), keep_years=True)


def counts(n) -> bool:
    """A figure worth tracing: not 3 of 5 slides, not a year."""
    return bool(n.unit or n.scale != 1.0 or n.decimals or abs(n.value) >= 100 and not 1900 <= n.value <= 2100)


class Held:
    """The figures of a long text, sorted, so that a workbook of thousands of rows is searched at once."""

    def __init__(self, found: list):
        self.said, self.whole = sorted(abs(h.value / h.scale) for h in found), sorted(abs(h.value) for h in found)

    def has(self, n) -> bool:
        """As the text says it, or as a table does whose heading holds the unit. A loss of 1.1 is -1.1 in a table."""
        half = 0.5 * 10 ** -n.decimals

        def near(x: float, ys: list) -> bool:
            i = bisect.bisect_left(ys, min(x / 1.006, x - half))
            return i < len(ys) and ys[i] <= max(x / 0.994, x + half)
        said, whole = abs(n.value / n.scale), abs(n.value)
        return near(said, self.said) or near(said, self.whole) or near(whole, self.said)


def known(n, pool) -> bool:
    return (pool if isinstance(pool, Held) else Held(numbers(pool) if isinstance(pool, str) else pool)).has(n)


def worked_out(n, pool) -> bool:
    xs = [h.value / h.scale for h in (numbers(pool) if isinstance(pool, str) else pool) if not 1990 <= h.value <= 2100][:16]
    total = sum(xs)
    got = [total, total / len(xs)] if xs else []
    for a in xs:
        got += [a / total * 100] if total else []
        got += [y for b in xs for y in (a - b, a + b, a * b, a * b / 100, *((a / b, (a / b - 1) * 100, a / b * 100) if b else ()))]
    v = abs(n.value / n.scale)
    return any(abs(abs(x) - v) <= max(0.006 * v, 0.55 * 10 ** -n.decimals) for x in got)


def _line(text: str) -> str:
    return " ".join(str(text).lower().split())


def _shape(line: str) -> str:
    """The line with every figure as 0."""
    t = west(line).translate(str.maketrans("123456789", "000000000"))
    while "00" in t:
        t = t.replace("00", "0")
    return t.replace("0.0", "0")


class _Lines:
    """The lines a repair wrote, to find the one an old line has become: the same but for its figures, else the most alike."""

    def __init__(self, lines: list[str]):
        self.values = {x: _values(x) for x in lines}
        self.left, self.words = {}, {}
        for x in lines:
            self.left.setdefault(_shape(x), []).append(x)
        for s in self.left:
            for w in set(s.split()):
                self.words.setdefault(w, []).append(s)

    def twin(self, line: str, mine: list) -> str:
        shape = _shape(line)
        if shape not in self.left:
            near = Counter(s for w in set(shape.split()) for s in self.words.get(w, ())[:200]).most_common(6)
            best = max(((difflib.SequenceMatcher(None, shape, s, autojunk=False).ratio(), s) for s, _ in near), default=(0, ""))
            shape = best[1] if best[0] > 0.6 else ""
        here = self.left.get(shape) or []
        same = next((x for x in here if self.values[x] == mine), None)
        got = same or next(iter(here), "")
        if len(here) > 1:                                  # each new line stands for one old one
            here.remove(got)
        return got


def _values(text: str) -> list[float]:
    return [round(n.value, 9) for n in numbers(text)]


def moved(before: str, after: str, asked: str = "", source=lambda: "", strict: bool = False) -> list[str]:
    """Lines of `before` whose figures are others now, or gone, though the message that asked for the repair is not about them, and
    lines with a figure that is new and that neither the texts nor source() hold; the first few of them. strict: a reader asked for
    the repair, so nothing is to be added or dropped that it did not name; a check may ask for a part that is missing, or for a
    shorter text."""
    was, now = Counter(map(_line, before.splitlines())), Counter(map(_line, after.splitlines()))
    old, new = list((was - now).elements()), _Lines(list((now - was).elements()))
    named, about, held, out = Held(numbers(asked)), _line(asked), Held(numbers(after)), []
    for line in old:
        mine = _values(line)
        if len(out) >= 5:
            break
        if not mine or _spoken_of(line, about):
            continue
        twin = new.twin(line, mine)
        here = new.values.get(twin, [])
        lost, come = Counter(mine) - Counter(here), Counter(here) - Counter(mine)
        if twin and (strict or come or here != mine and not lost):
            # a typed total that is a formula now, or a figure the message names, may be another one
            formula = not come and lost and sum(lost.values()) <= twin.count("=") - line.count("=")
            ours = (lost or come) and all(known(n, named) for n in numbers(line) + numbers(twin) if round(n.value, 9) in {*lost, *come})
            out += [line] if here != mine and not formula and not ours else []
        elif strict and not twin and any(counts(n) and not known(n, held) and not known(n, named) for n in numbers(line)):
            out.append(line)
    if strict and not out:
        there = Held(numbers(before))
        fresh = [(x, n) for x in new.values for n in numbers(x) if counts(n) and not known(n, there)]
        pool = Held(numbers(source()) if fresh else [])
        out = [x for x, n in fresh if not known(n, pool) and not worked_out(n, asked)][:5]
    return out


def _spoken_of(line: str, about: str) -> bool:
    """Does the message quote this line, or a part of it?"""
    quoted = [_line(x).strip(" .\u2026") for x in re.findall(r"[\"\u201c\u00ab]([^\"\u201c\u201d\u00ab\u00bb]{6,})[\"\u201d\u00bb]", about)]
    return any(q and (q in line or len(line) >= 6 and line in q) for q in quoted)
