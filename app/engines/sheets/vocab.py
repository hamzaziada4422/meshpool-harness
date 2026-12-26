"""Words and phrases kept as tables, and the one reader that finds them in a text. No model.

    KIND = Words({"note(s); comment(s)": "note", "source(s); basis": "source"})
    KIND.whole("Sources:") -> "source"       KIND.find("see the comments").value -> "note"

A phrase is written as people write it: "(s)" is an ending that may be missing, "assum*" any ending, "*rate*" anywhere in a word. A phrase is matched word by
word, so "per" is not in "paper". Arabic words are found with or without the article."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import NamedTuple

_PIECE = re.compile(r"\d+|[^\W\d_]+|[^\w\s]|_")


class Hit(NamedTuple):
    start: int
    end: int
    value: object


@lru_cache(maxsize=50_000)
def cut(text: str) -> tuple:
    """((piece in lower case, start, end), ...): words, runs of digits and single signs."""
    return tuple((m.group(0).lower(), m.start(), m.end()) for m in _PIECE.finditer(text))


def digits(t) -> str:
    return "".join(c for c in str(t) if "0" <= c <= "9")


def _bare(w: str) -> str:
    """An Arabic word without its article."""
    return w[2:] if w.startswith("\u0627\u0644") and len(w) > 4 else w


def _forms(phrase: str) -> list[str]:
    head, sep, rest = phrase.partition("(")
    if not sep or not head[-1:].isalnum():
        return [phrase]
    end, _, tail = rest.partition(")")
    return [head + x + t for x in (end, "") for t in _forms(tail)]


class Words:
    def __init__(self, table):
        """table: {"phrase; phrase": value}, or "phrase; phrase" where only finding one matters, or a list of names as they are."""
        self.first: dict = {}                              # the first piece of a phrase -> [(all its pieces, value)]
        self.wild: list = []                               # phrases that begin with any part of a word
        for phrases, value in (table.items() if isinstance(table, dict) else [(table, True)]):
            for phrase in phrases.split(";") if isinstance(phrases, str) else phrases:
                for form in _forms(" ".join(phrase.split())) if isinstance(phrases, str) else [phrase]:
                    parts = self._parts(form)
                    if parts:
                        self.wild.append((parts, value)) if parts[0][1] or parts[0][2] else self.first.setdefault(parts[0][0], []).append((parts, value))
        for v in (*self.first.values(), self.wild):
            v.sort(key=lambda x: -len(x[0]))
        self._all, self._one = lru_cache(maxsize=5000)(self._hits), lru_cache(maxsize=5000)(self._whole)          # a column repeats its names

    @staticmethod
    def _parts(form: str) -> list:
        """[(piece, anything before it, anything after it)]"""
        ps, out = cut(form), []
        for i, (w, a, b) in enumerate(ps):
            if w == "*" and len(ps) > 1:
                continue
            out.append((w, i > 0 and ps[i - 1][0] == "*" and ps[i - 1][2] == a, i + 1 < len(ps) and ps[i + 1][0] == "*" and ps[i + 1][1] == b))
        return out

    @staticmethod
    def _joined(ps, i) -> bool:
        """This piece and the next one are one word: "m" and "2" of "m2"."""
        return i + 1 < len(ps) and ps[i][2] == ps[i + 1][1] and all(w.isalnum() or w == "_" for w in (ps[i][0], ps[i + 1][0]))

    @staticmethod
    def _fits(parts, ps, i) -> bool:
        end = i + len(parts)
        if end > len(ps) or parts[-1][0].isalnum() and not parts[-1][2] and Words._joined(ps, end - 1) or parts[0][0].isalnum() and not parts[0][1] and i and Words._joined(ps, i - 1):
            return False
        for (w, pre, post), (have, _, _) in zip(parts, ps[i:i + len(parts)]):
            if not (have == w or _bare(have) == w or pre and post and w in have or post and not pre and (have.startswith(w) or _bare(have).startswith(w)) or pre and not post and have.endswith(w)):
                return False
        return True

    def _may(self, text: str) -> list:
        """The phrases with an open beginning whose letters stand in the text at all."""
        low = text.lower()
        return [x for x in self.wild if all(w in low for w, _, _ in x[0])]

    def at(self, ps, i, wild=None):
        """(how many pieces, value) of the longest phrase that begins at piece i, or None. wild: what _may() says of the text."""
        best = None
        w = ps[i][0]
        for parts, value in (*self.first.get(w, ()), *(self.first.get(_bare(w), ()) if _bare(w) != w else ()), *(self.wild if wild is None else wild)):
            if (best is None or len(parts) > best[0]) and self._fits(parts, ps, i):
                best = (len(parts), value)
        return best

    def all(self, text) -> list[Hit]:
        text = str(text)
        return list(self._all(text) if len(text) < 300 else self._hits(text))

    def _hits(self, text: str) -> tuple:
        ps, i, out, wild = cut(text), 0, [], self._may(text)
        while i < len(ps):
            got = self.at(ps, i, wild)
            if got and got[1] is not None:                 # None: a phrase that only looks like one ("per cent" is no "per")
                out.append(Hit(ps[i][1], ps[i + got[0] - 1][2], got[1]))
            i += got[0] if got else 1
        return tuple(out)

    def find(self, text) -> Hit | None:
        return next(iter(self.all(text)), None)

    def whole(self, text):
        """The value when the text is one phrase and nothing else but signs around it."""
        text = str(text)
        return self._one(text) if len(text) < 300 else self._whole(text)

    def _whole(self, text: str):
        ps = cut(text)
        if len(ps) > 14:
            return None
        got = self.at(ps, 0) if ps else None
        if got and got[0] == len(ps):
            return got[1]
        lo, hi = 0, len(ps)
        while lo < hi and not ps[lo][0].isalnum():
            lo += 1
        while hi > lo and not ps[hi - 1][0].isalnum():
            hi -= 1
        got = self.at(ps, lo) if lo < hi else None
        return got[1] if got and all(not p[0].isalnum() for p in ps[lo + got[0]:]) else None

    def starts(self, text) -> Hit | None:
        """The phrase that a text begins with, signs before it left out."""
        ps = cut(str(text))
        for i in range(len(ps)):
            if got := self.at(ps, i):
                return Hit(ps[i][1], ps[i + got[0] - 1][2], got[1]) if got[1] is not None else None
            if ps[i][0].isalnum():
                return None
        return None

    def ends(self, text) -> Hit | None:
        """The phrase that a text ends with."""
        ps = cut(str(text))
        for i in range(max(0, len(ps) - 5), len(ps)):
            got = self.at(ps, i)
            if got and i + got[0] == len(ps) and got[1] is not None:
                return Hit(ps[i][1], ps[-1][2], got[1])
        return None

    def without(self, text) -> str:
        """The text with every phrase of the table left out."""
        out, at = [], 0
        for h in self.all(text):
            out.append(text[at:h.start])
            at = h.end
        return " ".join([*out, text[at:]])


def brackets(t: str, kinds: str = "()") -> list[tuple[int, int, str]]:
    """[(start, end, what stands inside)] of the innermost brackets."""
    out, at = [], -1
    for i, c in enumerate(t):
        if c in kinds[::2]:
            at = i
        elif c in kinds[1::2]:
            if at >= 0:
                out.append((at, i + 1, t[at + 1:i]))
            at = -1
    return out


def outside(t: str, kinds: str = "()") -> str:
    for a, b, _ in reversed(brackets(t, kinds)):
        t = t[:a] + " " + t[b:]
    return t
