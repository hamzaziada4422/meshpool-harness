"""Large words broken where a person would break them: never inside a hyphenated word or a range.

Office breaks a line after a hyphen, so "plant-based" ended as "plant-" and "2026-28" stood on two lines of a cover, while our own
measuring took a word as whole. fit_words() lays the words out the way the drawing program will, at every width and size on offer and
with room for a face that runs a little wider or narrower, and takes the largest type whose lines all end well: on a whole word, not on
"a" or "of", and not with one word left on the last line.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache

_LOOSE = re.compile(r"(?i)^(?:a|an|the|of|to|in|on|at|for|by|and|or|with|from|into|as|its|our|your|&|في|من|إلى|على|عن|و|أو)$")
_CUT = re.compile("(?<=\\w[-\u2010\u2013])(?=\\w)")          # where Office may break a word
WIDE = (0.96, 1.0, 1.06)                                    # the drawn face against the measured one
WIDE_AR = (0.86, 1.0, 1.26)                                 # Arabic is drawn in another face than it is measured in: the widest
                                                            # (DejaVu Sans Bold) sets three words of a title 26% wider


@dataclass
class Fit:
    size: float
    width: float                                            # the width the words are wrapped at, inches
    lines: int
    text: str
    said: tuple = ()                                        # the lines, when no width keeps every word whole: broken on purpose

    def write(self, tf) -> None:
        tf.text = self.text if not self.said else self.said[0]
        for more in self.said[1:]:
            tf.paragraphs[0].add_line_break()
            tf.paragraphs[0].add_run().text = more


def _lay(words, space, width) -> list[list]:
    """Lines as [last word, words in it, its width, ends inside a word] for words given as lists of (piece, width)."""
    out, cur, have, last = [], 0.0, 0, ""
    for word in words:
        whole = "".join(p for p, _ in word)
        for i, (_piece, w) in enumerate(word):
            gap = space if have and i == 0 else 0.0
            if have and cur + gap + w > width:
                out.append([last, have, cur, i > 0])
                cur, have, gap = 0.0, 0, 0.0
            cur, have, last = cur + gap + w, have + (i == 0 or not have), whole
    out.append([last, have, cur, False])
    return out


def _price(lines, few: bool) -> float | None:
    """What is wrong with these lines (0: nothing), None for a broken word."""
    if any(ln[3] for ln in lines):
        return None
    if len(lines) == 1:
        return 0.0
    cost = 0.15 * len(lines) + 1.4 * sum(bool(_LOOSE.match(ln[0])) for ln in lines[:-1])
    wide = max(ln[2] for ln in lines)
    if lines[-1][1] == 1 and not few:
        cost += 2.0
    return cost + 0.8 * max(0.0, 0.55 - lines[-1][2] / wide) + 0.4 * (1 - min(ln[2] for ln in lines) / wide)


def cuts(text: str, w: float, path, z) -> bool:
    """A word of this text ends up on two lines when it is set at z points in w inches."""
    words, space = _measured(" ".join(str(text or "").split()), path)
    return any(ln[3] for k in WIDE for ln in _lay([[(p, v * z * k) for p, v in word] for word in words], space * z * k, w))


@lru_cache(maxsize=4096)
def _measured(text: str, path) -> tuple:
    from .common import text_width_in
    words = tuple(tuple((p, text_width_in(p, 100, path) / 100) for p in _CUT.split(w)) for w in text.split())
    return words, text_width_in("a b", 100, path) / 100 - text_width_in("ab", 100, path) / 100


def fit_words(text: str, w: float, path, sizes, most: int = 3, ok=None, fair: float = 3.0) -> Fit:
    """The largest of `sizes` at which the words take at most `most` lines in w inches, and the width to wrap them at. Lines priced
    `fair` or more are broken by hand when that reads better."""
    from .common import is_rtl
    text = " ".join(str(text or "").split())
    words, space = _measured(text, path)
    faces = WIDE_AR if is_rtl(text) else WIDE
    few, best = len(words) < 4, None
    for step, z in enumerate(sizes):
        scaled = {k: [[(p, v * z * k) for p, v in word] for word in words] for k in faces}
        if best is not None and best[0] <= 0.4 * step:
            break                                           # smaller type can only cost more
        for back in range(0, int(0.45 * w / 0.1) + 1):
            width = w - 0.1 * back
            laid = [_lay(scaled[k], space * z * k, width) for k in faces]
            if len({len(x) for x in laid}) > 1 and back + 1 <= int(0.45 * w / 0.1) and best is not None:
                continue
            if max(len(x) for x in laid) > most or any(ln[2] > width + 1e-6 for x in laid for ln in x):
                break
            f = Fit(z, width, max(len(x) for x in laid), text)
            if ok and not ok(f):
                break
            costs = [_price(x, few) for x in laid]
            if None in costs or (faces is WIDE_AR and len({len(x) for x in laid}) > 1):
                continue                                    # as many lines in every face, or broken by hand below: a title
                                                            # that took one line more ran into its subtitle
            cost = max(costs) + 0.4 * step + (0.5 if len({len(x) for x in laid}) > 1 else 0)
            if best is None or cost < best[0] - 0.02:
                best = (cost, f)
    if best is not None and best[0] < fair and faces is not WIDE_AR:
        return best[1]                                      # (in Arabic few widths suit every face: the small type of one that does
                                                            # is weighed against larger lines broken by hand)
    made = _by_hand(text, words, space, w, faces[-1], sizes, most, ok, few)
    if made is not None and (best is None or made[0] < best[0]):
        return made[1]
    if best is not None:
        return best[1]
    z = sizes[-1]                                           # too long for its place: the smallest size, as it falls
    return Fit(z, w, len(_lay([[(p, v * z * faces[-1]) for p, v in word] for word in words], space * z * faces[-1], w)), text)


def _by_hand(text, words, space, w, wide, sizes, most, ok, few):
    """The evenest lines with whole words, broken where they end: used when no width gives them by itself."""
    said, whole = text.split(), [sum(v for _, v in word) for word in words]
    for step, z in enumerate(sizes):
        k = z * wide
        for count in range(1, most + 1):
            best = {(0, 0): (0.0, ())}                       # (words used, lines) -> (cost, line ends)
            target = (sum(whole) + space * (len(whole) - 1)) * k / count
            for used in range(len(said)):
                for ln in range(count):
                    if (used, ln) not in best:
                        continue
                    cost0, ends = best[used, ln]
                    for to in range(used + 1, len(said) + 1):
                        width = (sum(whole[used:to]) + space * (to - used - 1)) * k
                        if width > w:
                            break
                        cost = cost0 + (width - target) ** 2 / target ** 2 + (1.4 if to < len(said) and _LOOSE.match(said[to - 1]) else 0) \
                            + (2.0 if to == len(said) and to - used == 1 and count > 1 and not few else 0) \
                            + (1.5 if ln == 0 and to == 1 < count and width < 0.5 * target else 0)      # one short word, alone on top
                        if (to, ln + 1) not in best or cost < best[to, ln + 1][0]:
                            best[to, ln + 1] = (cost, ends + (to,))
            got = best.get((len(said), count))
            if got:
                f = Fit(z, w, count, text, tuple(" ".join(said[a:b]) for a, b in zip((0,) + got[1], got[1])) if count > 1 else ())
                if not ok or ok(f):
                    return got[0] + 0.4 * step, f
    return None
