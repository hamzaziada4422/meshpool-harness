"""The figures of a text, however they are written, and what a repair did to them.

    numbers(text) -> its figures, in the digits of any language, with a point or a comma for the decimals
    known(n, text) -> does the text hold this figure
    worked_out(n, text) -> is it the sum, difference, product, change, share or average of the few figures in this text
    moved(before, after, asked, known) -> the lines whose figures a repair changed although nobody objected to them"""
from __future__ import annotations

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


def _same(a, b) -> bool:
    """As the text says it, or as a table does whose heading holds the unit. A loss of 1.1 is -1.1 in a table."""
    near = lambda x, y: abs(abs(x) - abs(y)) <= max(abs(y) * 0.006, 0.5 * 10 ** -a.decimals)  # noqa: E731
    return any(near(x, y) for x, y in ((a.value / a.scale, b.value / b.scale), (a.value / a.scale, b.value), (a.value, b.value / b.scale)))


def known(n, pool) -> bool:
    return any(_same(n, h) for h in (numbers(pool) if isinstance(pool, str) else pool))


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


def moved(before: str, after: str, asked: str = "", source=lambda: "", strict: bool = False) -> list[str]:
    """Lines of `before` whose figures are others now, or gone, though the message that asked for the repair is not about them, and
    lines with a figure that is new and that neither the texts nor source() hold. strict: a reader asked for the repair, so
    nothing is to be added or dropped that it did not name; a check may ask for a part that is missing, or for a shorter text."""
    was, now = Counter(map(_line, before.splitlines())), Counter(map(_line, after.splitlines()))
    old, new = list((was - now).elements()), list((now - was).elements())
    named, about = numbers(asked), _line(asked)
    held = numbers(after)
    values = lambda t: [round(n.value, 9) for n in numbers(t)]  # noqa: E731
    bare = lambda t: west(t).translate(str.maketrans("123456789", "000000000"))  # noqa: E731
    out = []
    for line in old:
        mine = values(line)
        if not mine or _spoken_of(line, about):
            continue
        near = max(new, key=lambda x: difflib.SequenceMatcher(None, bare(line), bare(x), autojunk=False).ratio(), default="")
        twin = near if near and difflib.SequenceMatcher(None, bare(line), bare(near), autojunk=False).ratio() > 0.6 else ""
        here = values(twin)
        lost, come = Counter(mine) - Counter(here), Counter(here) - Counter(mine)
        turned = not lost and not come and here != mine
        if twin and (lost or come or turned):
            filled = max(0, twin.count("=") - line.count("="))          # a typed total that is a formula now
            if not (not come and not turned and sum(lost.values()) <= filled) and (turned or not all(any(_same(n, h) for h in named) for n in numbers(line) + numbers(twin)
                                                                         if round(n.value, 9) in lost or round(n.value, 9) in come)):
                if strict or come or turned:
                    out.append(line)
        elif strict and not twin and any(counts(n) and not known(n, held) and not known(n, named) for n in numbers(line)):
            out.append(line)
    if strict and not out:
        fresh = [(x, n) for x in new for n in numbers(x) if counts(n) and not known(n, numbers(before))]
        if fresh:
            pool = numbers(source())
            out += [x for x, n in fresh if not known(n, pool) and not worked_out(n, asked)]
    return out


def _spoken_of(line: str, about: str) -> bool:
    """Does the message quote this line, or a part of it?"""
    quoted = [_line(x).strip(" .\u2026") for x in re.findall(r"[\"\u201c\u00ab]([^\"\u201c\u201d\u00ab\u00bb]{6,})[\"\u201d\u00bb]", about)]
    return any(q and (q in line or len(line) >= 6 and line in q) for q in quoted)
