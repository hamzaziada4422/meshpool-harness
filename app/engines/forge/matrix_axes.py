"""Where the words of a matrix's two axes go: the name of each axis and the two ends it runs between.

An end can be one word ("Low") or a phrase ("Rare: less than once in five years"). One line each is kept while it
fits. Past that the words wrap: the ends of the y axis in a column of at most a quarter of the width, the ends of the
x axis on both sides of its name, or above it where the three do not fit side by side. Ends no arrangement holds are
drawn as Low and High and a name is left out; both are written to the speaker notes, so no words are lost and nothing
is printed over anything else.
"""
from __future__ import annotations

import re

from . import render as R
from .common import is_rtl

GAP = 0.12                      # clear space between two texts of the x axis
SAFE, SAFE_AR = 0.95, 0.85      # the renderer can set a line about 5% wider than measured, Arabic up to 15%
ROOM = 0.03                     # past the text's own height, so that rounding never cuts a line


def one_line(text) -> str:
    """An axis word as typed, with line breaks, tabs and double spaces made one space: the plan breaks the lines itself,
    and a line break cannot be measured as part of a line. A space that never breaks is kept."""
    return re.sub(r"[^\S\u00a0\u202f]+", " ", text).strip()


def _safe(text) -> float:
    return SAFE_AR if is_rtl(text) else SAFE


def _glued(text) -> str:
    """For measuring: a space that never breaks (before a name's arrow) counts as part of the word."""
    return text.replace("\u00a0", "-")


def _line_w(text, size) -> float:
    return R._need_w(_glued(text), size, True) / _safe(text)


def _end_w(text, size) -> float:
    """One line of an end: the column's own margin covers what a Latin line is set wider than measured."""
    return _line_w(text, size) if is_rtl(text) else R._need_w(text, size, True)


def _word_w(text, size) -> float:
    return max((_line_w(t, size) for t in _glued(text).split()), default=0.0) + 0.01


def _tall(text, size, w) -> float:
    return R._need([{"text": _glued(text), "size": size, "bold": True}], w, _safe(text)) + ROOM if text else 0.0


def _steps(a, b, step=0.05):
    while a < b:
        yield a
        a += step
    yield b


class Axes:
    """The plan for one matrix in a box `w` by `h` (inches). `left`, `top` and `foot` are the space the words take;
    `x_words` is [(tag, text, dx, dy, width, height)] from the grid's left edge and the top of the band's text; the
    y ends are `y_low` and `y_high`, each in a box `y_w` wide and `y_h` tall."""

    def __init__(self, x_axis, y_axis, w, h, ends_size, name_size, pad, clear, line_h, top_h, y_ends=True):
        self.size, self.name_size, self.line_h, self.top_h = ends_size, name_size, line_h, top_h
        self.lost: list = []
        (self.x_name, *x_ends), (self.y_name, *y_ends_) = x_axis, y_axis
        self.left = self.y_w = self.y_h = 0.0
        self.y_low, self.y_high = y_ends_
        if y_ends:
            self._y(w, h, pad)
        room = w - self.left
        self.top = 0.0
        if self.y_name:
            need = _tall(self.y_name, name_size, room)
            if _line_w(self.y_name, name_size) <= room:
                self.top = top_h
            elif need <= 0.14 * h and _word_w(self.y_name, name_size) <= room:
                self.top = max(top_h, need + 0.04)
            else:
                self.lost.append(self.y_name)
                self.y_name = ""
        self._x(x_ends, room, h, clear)

    def _plain(self, name, ends):
        """The two ends as one short word each, in the language of the words they stand for."""
        name = name.strip("↑→ \u00a0")
        self.lost.append(f"{name}: {ends[0]} / {ends[1]}" if name else f"{ends[0]} / {ends[1]}")
        return ("منخفض", "مرتفع") if is_rtl(" ".join(ends)) else ("Low", "High")

    def _y(self, w, h, pad):
        ends = (self.y_low, self.y_high)
        one, word = max(_end_w(t, self.size) for t in ends), max(_word_w(t, self.size) for t in ends)
        cap, most = max(min(one, 0.6), 0.25 * w - pad, min(word, 0.35 * w)), 0.24 * h
        wide = one
        if one > cap:                                    # phrases: the narrowest column that holds them in 3 lines
            tall = lambda c: max(_tall(t, self.size, c) for t in ends)                                  # noqa: E731
            three = _tall("A\nA\nA", self.size, cap)
            wide = next((c for c in _steps(word, cap) if tall(c) <= three), cap) if word <= cap else None
            if wide is None or tall(wide) > most:
                self.y_low, self.y_high = ends = self._plain(self.y_name, ends)
                wide = max(_end_w(t, self.size) for t in ends)
            wide += 0.02
        self.left, self.y_w = wide + pad, wide
        self.y_h = max(self.line_h, max(_tall(t, self.size, wide) for t in ends) if one > cap else 0.0)

    def _x(self, ends, room, h, clear):
        most = max(self.line_h, 0.2 * h)
        plan = self._row(ends, self.x_name, room, clear) or self._wrapped(ends, self.x_name, room, most)
        if plan is None:                                 # too long for any arrangement: short ends under the full name,
            ends = self._plain(self.x_name, ends)        # then short ends alone
            plan = self._row(ends, self.x_name, room, clear) or self._wrapped(ends, self.x_name, room, most)
            if plan is None:
                self.lost.append(self.x_name)
                self.x_name = ""
                plan = self._row(ends, "", room, clear) or self._row(ends, "", room, 0.0)
        self.x_words = plan or []
        self.foot = max((dy + hh for _t, _s, _dx, dy, _w, hh in self.x_words), default=0.0)

    def _row(self, ends, name, room, clear):
        """Everything on one line, the name centred between two equal ends."""
        side = max(_end_w(t, self.size) for t in ends) + clear
        if 2 * side + (_line_w(name, self.name_size) if name else 0.0) > room:
            return None
        return [("Low", ends[0], 0.0, 0.0, side, self.line_h)] + (
            [("Name", name, side, 0.0, room - 2 * side, self.line_h)] if name else []) + [
            ("High", ends[1], room - side, 0.0, side, self.line_h)]

    def _wrapped(self, ends, name, room, most):
        """Three columns, the name in as few lines as the lowest band allows, or the ends in two halves with the name
        under them where that is lower."""
        word = max(_word_w(t, self.size) for t in ends)
        best = None
        if name:
            full = _line_w(name, self.name_size) + 0.02
            for nw in _steps(min(_word_w(name, self.name_size), full), full):
                side = (room - nw - 2 * GAP) / 2
                if side < word:
                    break
                tall = max(_tall(name, self.name_size, nw), *(_tall(t, self.size, side) for t in ends))
                if best is None or tall < best[0] + 0.01:
                    best = (tall, [("Low", ends[0], 0.0, 0.0, side, tall), ("Name", name, side + GAP, 0.0, nw, tall),
                                   ("High", ends[1], room - side, 0.0, side, tall)])
        half = (room - GAP) / 2
        if half >= word and (not name or _word_w(name, self.name_size) <= room):
            a, b = max(_tall(t, self.size, half) for t in ends), _tall(name, self.name_size, room)
            if best is None or a + b < best[0] - 0.01:
                best = (a + b, [("Low", ends[0], 0.0, 0.0, half, a), ("High", ends[1], room - half, 0.0, half, a)] +
                        ([("Name", name, 0.0, a, room, b)] if name else []))
        return best[1] if best and best[0] <= most else None

    def note(self, ctx, n, s, what):
        """Words with no room on the slide go to the speaker notes and are reported like any other cut text."""
        if self.lost:
            R._cut_note(s if s is not None else {}, self.lost)
            if ctx is not None:
                ctx.miss(n, what, max(3, sum(len(t.split()) for t in self.lost)))
