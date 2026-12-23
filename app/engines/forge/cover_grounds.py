"""The grounds of a cover in two columns: the title at the left, the deck's sections or the figures of its decision at the right.

One for each cover of openings.LOOKS, with the same mark, moved to where the two columns leave room: a deck with named sections is as
much its own as one without. The list stands between 1.25 and 5.55 in; the marks stand under it, behind it or beside it. Every
ground a paper cover carries (openings.PAPER) is white at the top left, where a logo stands.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from pptx.enum.dml import MSO_THEME_COLOR as TC

from . import openings as OP

W, H = OP.W, OP.H
X = 8.29                                                    # where the right column's ground starts; its words start at 8.83
LIST = (8.83, 1.25, 12.733, 5.55)


@dataclass
class Ground:
    ink: object = TC.TEXT_1                                 # the title, what stands under it, the date
    soft: object = TC.TEXT_2
    foot: object = TC.TEXT_2
    bar: object = TC.ACCENT_1
    row: object = TC.TEXT_1                                 # the list: its words, its lines, its numbers
    line: object = TC.ACCENT_5
    no: object = TC.ACCENT_1
    light: bool = False                                     # the top left is dark: light marks
    foot_y: float = 6.5


_NAVY = dict(ink=TC.BACKGROUND_1, soft=TC.BACKGROUND_2, foot=TC.BACKGROUND_2, row=TC.BACKGROUND_1, line=TC.ACCENT_1, no=TC.BACKGROUND_1, light=True)
_RIGHT = dict(row=TC.BACKGROUND_1, line=TC.ACCENT_1, no=TC.BACKGROUND_1)      # white page, dark right column


def _dark(a, seed, paper, stops):
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    a.rect(W - 0.3, 0, 0.3, H, TC.ACCENT_1)
    return Ground(**_NAVY)


def _split(a, seed, paper, stops):
    a.rect(X - 0.1, 0, W - X + 0.1, H, TC.TEXT_2, name="ov_CoverPanel")
    a.rect(W - 0.9, 0, 0.9, 0.9, TC.ACCENT_1)
    a.rect(W - 0.9, 0.9, 0.9, 0.16, TC.TEXT_2, 0.25)
    return Ground(**_RIGHT)


def _block(a, seed, paper, stops):
    a.rect(0, 0, X - 0.1, H, TC.ACCENT_1, name="ov_CoverBlock")
    a.rect(X - 0.1, 6.15, W - X + 0.1, H - 6.15, TC.TEXT_2)
    a.rect(X - 0.7, 5.55, 0.6, 0.6, TC.ACCENT_1, 0.6)
    white = TC.BACKGROUND_1
    return Ground(white, white, white, white, light=True)


def _diagonal(a, seed, paper, stops):
    top, bot = X + 0.1, X - 0.55
    if paper:
        a.poly([(top, 0), (W, 0), (W, H), (bot, H)], TC.TEXT_2, name="ov_CoverBlock")
        a.poly([(top - 0.2, 0), (top, 0), (bot, H), (bot - 0.2, H)], TC.ACCENT_1, name="ov_CoverStripe")
        return Ground(**_RIGHT)
    a.poly([(0, 0), (top, 0), (bot, H), (0, H)], TC.TEXT_2, name="ov_CoverBlock")
    a.poly([(top, 0), (top + 0.2, 0), (bot + 0.2, H), (bot, H)], TC.ACCENT_1, name="ov_CoverStripe")
    return Ground(TC.BACKGROUND_1, TC.BACKGROUND_2, TC.BACKGROUND_2, light=True)


def _band(a, seed, paper, stops):                           # the curve of the cover, on its side
    edge = [(X + 0.12 - 0.5 * math.sin(math.pi * (0.12 + 0.8 * i / 40)), H * i / 40) for i in range(41)]
    a.poly([(x - 0.24, y) for x, y in edge] + [(x - 0.13, y) for x, y in reversed(edge)], TC.ACCENT_3, name="ov_CoverStripe")
    a.poly(edge + [(W, H), (W, 0)], TC.ACCENT_1, name="ov_CoverBlock")
    return Ground(row=TC.BACKGROUND_1, line=TC.BACKGROUND_1, no=TC.BACKGROUND_1)


def _rings(a, seed, paper, stops):
    for r, slot, light in ((1.8, TC.ACCENT_1, 0.86), (1.46, TC.ACCENT_1, 0.66), (1.12, TC.ACCENT_1, 0.38), (0.78, TC.ACCENT_1, 0.0), (0.4, TC.TEXT_2, 0.0)):
        a.poly([(W, H)] + OP._arc(W, H, r, 180, 270), slot, light)
    return Ground()


def _grid(a, seed, paper, stops):
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    near, far, step = [], [], 0.36
    for i in range(15):
        for j in range(5):
            r = 0.15 * (1 - math.hypot(i / 15.5, j / 5.6))
            if r > 0.02:
                (near if r > 0.09 else far).append(OP._arc(W - 0.22 - i * step, H - 0.22 - j * step, r, 0, 330, 11))
    a.poly(far, TC.ACCENT_1, name="ov_CoverPoints1")
    a.poly(near, TC.ACCENT_1, 0.45, name="ov_CoverPoints2")
    return Ground(**_NAVY)


def _waves(a, seed, paper, stops):
    for base, amp, slot, light in ((6.05, 0.2, TC.ACCENT_1, 0.6), (6.4, 0.16, TC.ACCENT_1, 0.0)):
        a.poly([(i * W / 60, base + amp * math.sin(2 * math.pi * 1.2 * i / 60 + base)) for i in range(61)] + [(W, H), (0, H)], slot, light)
    return Ground(foot=TC.BACKGROUND_1, foot_y=6.75)


def _circles(a, seed, paper, stops):                        # the large one holds the list
    big, small = ((LIST[0] + LIST[2]) / 2, (LIST[1] + LIST[3]) / 2, 3.35), (8.5, 6.2, 0.8)
    a.poly([(min(x, W), y) for x, y in OP._arc(*big, 0, 360, 120)[:-1]], TC.BACKGROUND_2, name="ov_CoverPanel")
    a.disc(*small, TC.ACCENT_1)
    a.poly(OP._lens(big, small), TC.TEXT_2)
    return Ground()


def _route(a, seed, paper, stops):                          # the road runs down the list, with a stop at each row
    a.rect(X - 0.4, 0, W - X + 0.4, H, TC.BACKGROUND_2, name="ov_CoverPanel")
    at = lambda y: X + 0.06 + 0.11 * math.sin(y * 1.7)      # noqa: E731
    ys = [i * H / 60 for i in range(61)]
    a.poly([(at(y) - 0.045, y) for y in ys] + [(at(y) + 0.045, y) for y in reversed(ys)], TC.ACCENT_1, 0.35)
    for i, y in enumerate(stops):
        a.disc(at(y), y, 0.15, TC.TEXT_2 if i == len(stops) - 1 else TC.ACCENT_1)
        a.disc(at(y), y, 0.065, TC.BACKGROUND_1)
    return Ground()


def _steps(a, seed, paper, stops):
    run, rise = 0.9, 0.27
    for k, (slot, light) in enumerate(((TC.ACCENT_1, 0.8), (TC.ACCENT_1, 0.0), (TC.TEXT_2, 0.0))):
        x, y = 7.93 + k * run, 7.23
        pts = [(x, H)]
        while x < W - 0.01:
            nxt = min(W, x + run)
            pts += [(x, y), (nxt, y)]
            x, y = nxt, y - rise
        a.poly(pts + [(W, H)], slot, light)
    return Ground()


def _centre(a, seed, paper, stops):
    a.rect(0, 0, W, H, TC.TEXT_2, name="ov_CoverField")
    for cy, big, small, (p, q) in ((0, 1.05, 0.55, (90, 180)), (H, 1.75, 1.0, (180, 270))):
        a.poly([(W, cy)] + OP._arc(W, cy, big, p, q), TC.TEXT_2, 0.12)
        a.poly([(W, cy)] + OP._arc(W, cy, small, p, q), TC.ACCENT_1)
    return Ground(**_NAVY)


def _tiles(a, seed, paper, stops):
    OP._tile_field(a, seed, 0.75, 7, 2, 6.0)
    return Ground()


_GROUNDS = {"dark": _dark, "split": _split, "block": _block, "diagonal": _diagonal, "band": _band, "rings": _rings, "grid": _grid, "waves": _waves,
            "circles": _circles, "route": _route, "steps": _steps, "centre": _centre, "tiles": _tiles}


def ground(sl, style: str, seed: int, paper: bool, stops) -> Ground:
    """Draw the ground of this cover and say in which colours its words stand on it. `stops`: the middle of each row of the list."""
    return _GROUNDS[style](OP._Art(sl), seed, paper, stops)
