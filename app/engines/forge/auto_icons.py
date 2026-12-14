"""Automatic icons on list, step and figure layouts.

A native layout with 3 to 6 parallel units (next-steps rows, process steps, a row of figures, a step row) draws one
line icon per unit, chosen from the unit's own words, when every unit has a confident match: a key the writer gave,
or a concept the unit's title (then its text) names early on (compose.meaning_icon, the lexicon the point cards use).
One unit without a match leaves the whole layout without icons: never a stand-in icon, never a row half iconed. A
layout draws its icons only when the slide stays within its icon cap (rules.yaml icons, P9: 4 a slide unless the
archetype has its own), so a list of 5 or 6 units keeps its numbers under the default cap.

A unit that carries an icon shows no step number ("if there are icons we dont need numbers"); MH_ICON_NUMBERS=1 keeps
the numbers. MH_AUTO_ICONS=0 turns this off and gives the layouts as they were.
"""
from __future__ import annotations

import os

MIN_UNITS, MAX_UNITS = 3, 6


def on() -> bool:
    return os.environ.get("MH_AUTO_ICONS", "1") != "0"


def numbers() -> bool:
    """Numbers stay beside icons (MH_ICON_NUMBERS=1)."""
    return os.environ.get("MH_ICON_NUMBERS", "0") == "1"


def pick(units) -> list[str] | None:
    """One distinct icon per unit ((key, title, text) each), or None: off, fewer than 3 or more than 6 units, or any
    unit with no confident match."""
    units = [tuple(u) + ("",) * (3 - len(tuple(u))) for u in units or []]
    if not on() or not MIN_UNITS <= len(units) <= MAX_UNITS:
        return None
    from . import render as R
    from .compose import meaning_icon, plain
    out: list[str] = []
    for key, title, text in units:
        title, text = plain(R._txt(title)), plain(R._txt(text))
        ic = R.icon_concept(str(key)) if isinstance(key, str) and key.strip() else None   # the writer's concept
        if not ic or ic in out:
            ic = meaning_icon(title, out) if title else None
        if not ic and text:
            ic = meaning_icon(f"{title} {text}".strip(), out)
        if not ic or not _drawable(ic):
            return None
        out.append(ic)
    return out


def _drawable(key: str) -> bool:
    """The deck's icon set (or Lucide) has a drawing for the key, in that set: a unit is never left with neither icon
    nor number, and an automatic icon never brings a second set into the deck (a Tabler icon in a Lucide deck)."""
    from . import render as R
    try:
        deck = R.ICON_SET.get("name") or "lucide"
        iset, nm = R.icon_ref(key, R.ICON_SET.get("name"))
        return iset == deck and bool(nm) and nm != "circle-dot" and bool(R.icon_svg_text(nm, iset))
    except Exception:                                     # noqa: BLE001 - no drawing: no icons for the layout
        return False


def _cap(archetype: str | None) -> int:
    from .common import load_rules
    ic = load_rules()["pptx"]["icons"]
    return int((ic.get("max_per_slide_by_archetype") or {}).get(archetype or "", ic["max_per_slide"]))


def icons_on(sl) -> int:
    """Icons already drawn on the slide (alt text icon:...)."""
    from pptx.oxml.ns import qn
    n = 0
    for el in sl.shapes._spTree.iter(qn("p:cNvPr")):
        if (el.get("descr") or "").startswith("icon:"):
            n += 1
    return n


def room(sl, s: dict | None, k: int) -> bool:
    """k more icons keep the slide within its icon cap (P9, by archetype)."""
    return icons_on(sl) + k <= _cap((s or {}).get("archetype"))
