"""The figures of a text, however they are written, and what a repair did to them.

    numbers(text) -> its figures, in the digits of any language, with a point or a comma for the decimals
    known(n, text) -> does the text hold this figure
    worked_out(n, text) -> is it the sum, difference, product, change, share or average of the few figures in this text
    moved(before, after, asked, known) -> the lines whose figures a repair changed although nobody objected to them
    data_moved(before, after, asked, held) -> the values of its charts and tables that a repair changed"""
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
    """Does n follow from these figures: a sum, a difference, a share? In a text each row counts for itself as well: with "A: 18; 9; 13" beside
    "B: 40; 44; 45" the share of 18 in its own row is lost in the total of both."""
    if isinstance(pool, str) and len(rows := [r for r in pool.replace("\n", ";").split(";") if r.strip()]) > 1:
        return any(worked_out(n, numbers(x)) for x in [*rows, pool])
    xs = [h.value / h.scale for h in (numbers(pool) if isinstance(pool, str) else pool) if not 1990 <= h.value <= 2100][:16]
    total = sum(xs)
    got = [total, total / len(xs)] if xs else []
    for a in xs:
        got += [a / total * 100] if total else []
        got += [total - a, (total - a) / (len(xs) - 1)] if len(xs) > 2 else []          # all of them but one: "the average of the others"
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


# ---- a repair of a sentence never changes data
def _names(text) -> list[str]:
    """The words of a cell or a line, in any language, without its figures."""
    return re.findall(r"[^\W\d_]{2,}", str(text))


def cells(rows: list) -> dict:
    """{(name of the row, label of the column): figure} of a chart or a table; a cell of words is none."""
    out: dict = {}
    for r in rows[1:]:
        for h, c in zip(rows[0][1:], r[1:]):
            got = numbers(c)
            if len(got) == 1 and len(_names(c)) <= 2:
                out.setdefault((_line(r[0]), _line(h)), got[0].value)
    return out


def _step(old: dict, new: dict) -> float:
    """What the whole table was multiplied by, when it is told in thousands or millions now; else 1."""
    ks = {round(new[k] / v, 6) for k, v in old.items() if k in new and v}
    return ks.pop() if len(ks) == 1 and ks <= {1e3, 1e6, 1e-3, 1e-6} else 1.0


def data_moved(before: list, after: list, asked: str = "", held: str = "", strict: bool = False, text: str = "") -> list[str]:
    """before, after: the charts and tables of a file, each as rows of cells with the labels first. The values that are others now, or
    (strict: a reader asked for the repair) stand nowhere in the file any more, text included. One may change only when the finding quotes that
    very value, not a sentence, and a line of `held` gives the new one for the same label."""
    old, left, out = [t for t in map(cells, before) if t], [t for t in map(cells, after) if t], []
    alike = lambda a, b: (sum(k in b and b[k] == v for k, v in a.items()), len(a.keys() & b.keys()))  # noqa: E731
    pairs = []
    for _ in old:                                          # the pair that is most alike first: slides change places
        i, j = max(((i, j) for i in range(len(old)) for j in range(len(left)) if old[i] is not None and left[j] is not None), key=lambda x: alike(old[x[0]], left[x[1]]), default=(None, None))
        if i is None or not alike(old[i], left[j])[1]:
            break
        pairs.append((old[i], left[j]))
        old[i] = left[j] = None
    there = Held(numbers(text) + [n for t in after for r in t for c in r[1:] for n in numbers(c)])
    for was, now in pairs + [(t, {}) for t in old if t]:
        k = _step(was, now)
        for (row, col), v in was.items():
            new = now.get((row, col))
            if new is None:
                if strict and not any(there.has(n) for n in numbers(f"{v:.12g}")):
                    out.append(f"{row} {col}: {v:g} is gone".strip())
            elif abs(new - v * k) > 1e-9 * max(abs(new), 1) and not (_the_fault(row, col, v, asked) and _given(row, col, new, held)):
                out.append(f"{row} {col}: {v:g} became {new:g}".strip())
    return out


def _the_fault(row: str, col: str, v: float, asked: str) -> bool:
    """Is a finding of this message about that very value? A reader's finding opens with what it quotes: the value or its row, not a
    sentence. A check says the value and its label in its own words."""
    for x in asked.splitlines():
        body = re.sub(r"^-\s*(?:slide \d+:\s*)?", "", x, flags=re.I)
        if body == x:
            continue
        quote = re.match(r"\u201c([^\u201d]*)\u201d", body)
        said = _line(quote[1] if quote else body)
        names = set(_names(f"{row} {col}"))
        if any(abs(n.value - v) < 1e-9 for n in numbers(said)) and (not (set(_names(said)) - names) if quote else row and row in said or col and col in said):
            return True
    return False


def _given(row: str, col: str, v: float, held: str) -> bool:
    """Does a line give this value for this label: is it the first figure after the label?"""
    for x in map(_line, west(held).splitlines()):
        for name in (col, row) if not col or col not in x else (col,):
            for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", x) if name else ():
                n = next(iter(numbers(x[m.end():])), None)
                if n and any(abs(n.value * k - v) < 1e-9 * max(abs(v), 1) for k in (1.0, 1e-3, 1e-6, 1e-9, 1e3, 1e6)):
                    return True
    return False
