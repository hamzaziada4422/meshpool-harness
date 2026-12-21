"""Automatic icons on list, step and figure layouts.

A native layout with 3 to 6 parallel units (next-steps rows, process steps, a row of figures, a step row) draws one
line icon per unit, chosen from the unit's own words, when every unit has a confident match: a key the writer gave,
or a concept the unit's title (then its text) names early on (compose.meaning_icon, the lexicon the point cards use).
One unit without a match leaves the whole layout without icons: never a stand-in icon, never a row half iconed. A
layout draws its icons only when the slide stays within its icon cap (rules.yaml icons, P9: 6 a slide unless the
archetype has its own), so a list past the cap keeps its numbers.

A unit that carries an icon shows no step number ("if there are icons we dont need numbers"); MH_ICON_NUMBERS=1 keeps
the numbers. MH_AUTO_ICONS=0 turns this off and gives the layouts as they were.

0.0.37 made icons opt-in (a consulting page numbered its points). 0.0.41 turns them back on by default, drawn as
filled badges (render.draw_icon): the user asked for "McKinsey style slides with icons". The user's own words
(units.user_words) can still turn them off ("no icons", "without icons"); then every layout keeps its numbers and an
icon the writer gave is dropped (strip). MH_AUTO_ICONS=1 forces icons on, =0 off.
"""
from __future__ import annotations

import os
import re

MIN_UNITS, MAX_UNITS = 3, 6


_ASK = re.compile(r"\b(?:icons?|iconography|pictograms?|glyphs?)\b|\u0623\u064a\u0642\u0648\u0646", re.I)
_NO = re.compile(r"\b(?:no|without|remove|drop|skip|lose|fewer|less)\s+(?:the\s+|any\s+)?(?:icons?|pictograms?)\b"
                 r"|\bicons?\s+(?:off|removed)\b|\bnot?\s+(?:use|add|want|need)\s+(?:any\s+)?icons?\b", re.I)


def wanted() -> bool:
    """Icons on this deck (0.0.41: on unless the user's own words turn them off): forced by MH_AUTO_ICONS, else on,
    unless the user asked for none ("no icons", "without icons")."""
    v = os.environ.get("MH_AUTO_ICONS", "").strip()
    if v == "0":
        return False
    if v == "1":
        return True
    from .units import user_words
    w = str(user_words() or "").strip()
    if not w:                                             # nothing known: the house default, icons on
        return os.environ.get("MH_ICONS_WHEN_UNKNOWN", "1") != "0"
    return not _NO.search(w)


def on() -> bool:
    return wanted()


def strip(obj):
    """The slides with every writer-given icon key dropped, when the deck draws no icons (a copy; the input is left
    as it is). A layout with no icons numbers its points."""
    if wanted():
        return obj
    if isinstance(obj, list):
        return [strip(x) for x in obj]
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k == "icon" and isinstance(v, str):
                continue
            if k == "style" and v == "icon":              # a badge list drawn as icons: its numbered badges instead
                continue
            out[k] = strip(v)
        return out
    return obj


def numbers() -> bool:
    """Numbers stay beside icons (MH_ICON_NUMBERS=1)."""
    return os.environ.get("MH_ICON_NUMBERS", "0") == "1"


# writer keys from other icon sets, as words this deck's set knows
KEY_WORDS = {"cup": "coffee cup", "mug": "coffee cup", "tea": "coffee cup", "ship": "shipping", "boat": "shipping"}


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
        if not ic or ic in out or not _drawable(ic):   # 0.0.50: an undrawable key (tabler:cup) dropped every
            ic = meaning_icon(title, out) if title else None   # step's icon; the meaning finds one that draws
        if not ic and text:
            ic = meaning_icon(f"{title} {text}".strip(), out)
        if not ic and isinstance(key, str) and key.strip():   # the writer's word in this deck's set: cup ->
            word = key.split(":")[-1].replace("-", " ")         # coffee
            ic = meaning_icon(KEY_WORDS.get(word, word), out)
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
