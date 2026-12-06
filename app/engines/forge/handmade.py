"""The look of a deck drawn by a model with python-pptx, which no consultant would ship: boxes with drop shadows (set on
the shape, or inherited from the theme's effect style, which python-pptx's shapes pick up by default) and thin
coloured bars glued to the left edge or across the top of a card or row. Decks made in the desktop app came out that
way: grey cards with shadows, a red bar down every agenda row. The slides engine draws neither (a callout carries an
accent rule as a line, never a bar down its left: render.py), so a deck that has them was built by hand and goes back
to be rebuilt.

findings(path) -> [{"slide": n, "check": "shadow" | "accent_bar", "message": ...}]
"""
from __future__ import annotations

from pptx import Presentation
from pptx.oxml.ns import qn

EMU_IN = 914400
_SHADOWS = ("outerShdw", "innerShdw", "prstShdw")


def _theme_effect_shadows(prs) -> list[bool]:
    """For each of the theme's effect styles (effectRef idx 1, 2, 3): does it draw a shadow?"""
    try:
        master = prs.slide_masters[0]
        for rel in master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                from lxml import etree
                root = etree.fromstring(rel.target_part.blob)
                lst = root.find(".//" + qn("a:effectStyleLst"))
                if lst is None:
                    return []
                return [any(st.find(".//" + qn("a:" + k)) is not None for k in _SHADOWS)
                        for st in lst.findall(qn("a:effectStyle"))]
    except Exception:  # noqa: BLE001, S110 - no theme read: only shadows set on the shapes count
        pass
    return []


def _has_shadow(el, theme_fx: list[bool]) -> bool:
    sppr = el.find(qn("p:spPr"))
    if sppr is not None:
        fx = sppr.find(qn("a:effectLst"))
        if fx is not None:                         # set on the shape: an empty list switches the theme's off
            return any(fx.find(qn("a:" + k)) is not None for k in _SHADOWS)
        if sppr.find(qn("a:effectDag")) is not None:
            return True
    style = el.find(qn("p:style"))
    ref = style.find(qn("a:effectRef")) if style is not None else None
    if ref is None:
        return False
    try:
        idx = int(ref.get("idx") or 0)
    except ValueError:
        return False
    return 0 < idx <= len(theme_fx) and theme_fx[idx - 1]


def _filled(sh) -> bool:
    try:
        return sh.fill.type == 1                   # MSO_FILL.SOLID
    except Exception:  # noqa: BLE001 - pictures, groups, connectors
        return False


def _box(sh):
    if None in (sh.left, sh.top, sh.width, sh.height):
        return None
    return sh.left / EMU_IN, sh.top / EMU_IN, sh.width / EMU_IN, sh.height / EMU_IN


def findings(path: str) -> list[dict]:
    prs = Presentation(str(path))
    theme_fx = _theme_effect_shadows(prs)
    out: list[dict] = []
    for n, slide in enumerate(prs.slides, 1):
        shapes = [sh for sh in slide.shapes if getattr(sh, "shape_type", None) is not None]
        shadowed = [sh for sh in shapes if sh.shape_type in (1, 17) and _has_shadow(sh._element, theme_fx)]
        if shadowed:                               # autoshapes and text boxes with a shadow
            out.append({"slide": n, "check": "shadow", "message":
                        f"Slide {n}: {len(shadowed)} box{'es' if len(shadowed) != 1 else ''} with a drop shadow "
                        f"({', '.join(sh.name for sh in shadowed[:3])}). Shadowed cards are the look of a deck drawn "
                        "by hand; boxes are flat. Rebuild the deck with make_deck (or revise_slides for a deck it "
                        "built), never by drawing shapes."})
        boxes = [(sh, _box(sh)) for sh in shapes if _box(sh) is not None]
        bars = []
        for sh, (x, y, w, h) in boxes:
            if not _filled(sh) or (getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()):
                continue
            vertical = w <= 0.15 and h >= 0.3 and h >= 4 * w
            horizontal = h <= 0.1 and w >= 1.0 and w >= 10 * h
            if not (vertical or horizontal):
                continue
            for other, (ox, oy, ow, oh) in boxes:
                if other is sh or (ow < 0.6 or oh < 0.3):
                    continue
                if not (_filled(other) or (getattr(other, "has_text_frame", False) and other.text_frame.text.strip())):
                    continue
                if vertical and abs(x - ox) <= 0.05 or vertical and abs(x + w - ox) <= 0.05:
                    if min(y + h, oy + oh) - max(y, oy) >= 0.7 * min(h, oh):      # down the card's left edge
                        bars.append(sh)
                        break
                if horizontal and (abs(y - oy) <= 0.05 or abs(y + h - oy) <= 0.05):
                    if min(x + w, ox + ow) - max(x, ox) >= 0.8 * min(w, ow) and ow <= w * 1.25:   # across its top
                        bars.append(sh)
                        break
        if bars:
            out.append({"slide": n, "check": "accent_bar", "message":
                        f"Slide {n}: {len(bars)} coloured bar{'s' if len(bars) != 1 else ''} glued to the edge of a "
                        f"card or row ({', '.join(sh.name for sh in bars[:3])}). Accent bars on cards are the look of "
                        "a deck drawn by hand. Rebuild the deck with make_deck (or revise_slides for a deck it built), "
                        "never by drawing shapes."})
    return out
