"""P24 on what a page leaves unfinished: an empty pale panel, a heading with nothing under it, icons on some items of a row,
a diagram node with no name, section numbers that contradict each other.

The owner's water cycle deck (Dec 2026) had all five and the checker passed it. Measured on the finished file, from geometry
and the shapes' own names; what cannot be told for sure is not reported."""
from __future__ import annotations

import re

PANEL_W, PANEL_H = 1.5, 0.9        # inches: a filled box from this size on is a panel a reader expects words in
NEAR = 0.3                         # inches between a node and the words that name it
_HEADING = re.compile(r"^(?:Heading\d+|role_subtitle_(?:Right|ExhibitTitle|ExhibitUnit|Head\w*))$")
_NODE = re.compile(r"^ov_\w*Node\w*$")
_CHROME = re.compile(r"(?i)^(?:firm|source|foot|slide ?n|date|ov_tag|ov_sectionno|title|logo|ov_tracker|confid)")
_PEER = re.compile(r"^(ov_role_numeral_Stat|role_subtitle_Stat|ov_role_numeral_Kpi|PillarCard|StepCard|ov_Step|ov_PointCard|ov_CycleNode)"
                   r"(?:(\d+)_)?(\d+)$")
_NOT_PANEL = re.compile(r"(?i)(?:band|track|bar|rule|field|argumentpanel|cell|shade|scrim|picture|photo|waffle|area|plot|road|heat|tick|"
                        r"mark|legend|node|hv\d|fill|stage|lib\d)")


def _box(sh):
    if sh.left is None or sh.width is None:
        return None
    return tuple(v / 914400 for v in (sh.left, sh.top, sh.left + sh.width, sh.top + sh.height))


def _text(sh) -> str:
    return sh.text_frame.text.strip() if sh.has_text_frame else ""


def _line(sh) -> bool:
    return (sh._element.tag or "").endswith("}cxnSp") or not sh.height or not sh.width


def _icon(sh) -> bool:
    return bool(re.search(r"Icon(?!Bg)", sh.name or "")) and "BannerIcon" not in sh.name


def _content(sh) -> bool:
    """Something a reader reads or looks at: words, a chart, a table, a picture, an icon, a score's ball, a group."""
    return bool(_text(sh)) or re.match(r"ov_Hv\d", sh.name or "") is not None or sh.shape_type in (3, 6, 13, 19) or _icon(sh) or bool(getattr(sh, "has_chart", False)) or \
        bool(getattr(sh, "has_table", False))


def _light(sh, colors: dict):
    """True for a fill that is pale but not white, None when it cannot be told."""
    try:
        if sh.fill.type != 1:
            return None
        c = sh.fill.fore_color
        rgb = str(c.rgb) if c.type == 1 else None
        if rgb is None:
            key = {"BACKGROUND_1": "lt1", "BACKGROUND_2": "lt2", "LIGHT_1": "lt1", "LIGHT_2": "lt2"}.get(c.theme_color.name)
            rgb = str(colors.get(key) or "").lstrip("#") if key else ""
        if len(rgb) != 6:
            return None
        lum = sum(k * int(rgb[i:i + 2], 16) for k, i in ((0.299, 0), (0.587, 2), (0.114, 4)))
        return 205 < lum < 252
    except (AttributeError, TypeError, ValueError, KeyError):
        return None


def empty_panels(shapes, colors) -> list[str]:
    out = []
    boxes = [(sh, _box(sh)) for sh in shapes]
    for sh, r in boxes:
        if r is None or sh.shape_type != 1 or _text(sh) or _NOT_PANEL.search(sh.name or "") or _CHROME.match(sh.name or ""):
            continue
        if r[2] - r[0] < PANEL_W or r[3] - r[1] < PANEL_H or not _light(sh, colors):
            continue
        if not any(o is not sh and q and _content(o) and min(r[2], q[2]) - max(r[0], q[0]) > 0.05
                   and min(r[3], q[3]) - max(r[1], q[1]) > 0.05 for o, q in boxes):
            out.append(f"a pale box {r[2] - r[0]:.1f} by {r[3] - r[1]:.1f} in has nothing in it")
    return out


def bare_headings(shapes) -> list[str]:
    boxes = [(sh, _box(sh)) for sh in shapes if not _CHROME.match(sh.name or "")]
    heads = [(sh, r) for sh, r in boxes if r and _HEADING.match(sh.name or "") and _text(sh)]
    out = []
    for sh, r in heads:
        below = [q for o, q in boxes if q and o is not sh and _content(o) and not (_HEADING.match(o.name or "") and _text(o))
                 and (q[1] + q[3]) / 2 > (r[1] + r[3]) / 2 + 0.02 and q[3] > r[3] and min(r[2], q[2]) - max(r[0], q[0]) > 0.1]
        stop = min((q[1] for o, q in heads if o is not sh and q[1] > r[3] + 0.3 and min(r[2], q[2]) - max(r[0], q[0]) > 0.5), default=99.0)
        if not any(q[1] < stop for q in below):
            out.append(f"the heading '{_text(sh)[:40]}' has nothing under it")
    return out


def partial_icons(shapes) -> list[str]:
    rows: dict = {}
    icons = [q for sh in shapes if _icon(sh) and not (sh.name or "").startswith("ov_HeadIcon") for q in [_box(sh)] if q]
    if not icons:                                          # (a panel's heading has its own icon: not the first item's)
        return []
    for sh in shapes:
        m, r = _PEER.match(sh.name or ""), _box(sh)
        if m and r:
            rows.setdefault((m.group(1), m.group(2)), []).append(r)
    out = []
    for (name, _i), peers in rows.items():
        if len(peers) < 2:
            continue
        has = [any(r[0] - 0.7 <= (q[0] + q[2]) / 2 <= r[2] and r[1] - 0.9 <= (q[1] + q[3]) / 2 <= r[3] for q in icons) for r in peers]
        if any(has) and not all(has):
            out.append(f"{sum(has)} of {len(has)} items in one row have an icon")
    return out


def bare_nodes(shapes) -> list[str]:
    texts = [q for sh in shapes if _text(sh) and re.search(r"[^\W\d_]", _text(sh)) for q in [_box(sh)] if q]
    bare = 0
    for sh in shapes:
        r = _box(sh)
        if not r or not _NODE.match(sh.name or "") or _text(sh):
            continue
        if not any(q[0] < r[2] + NEAR and q[2] > r[0] - NEAR and q[1] < r[3] + NEAR and q[3] > r[1] - NEAR for q in texts):
            bare += 1
    return [f"{bare} of the diagram's nodes carry no name"] if bare else []


def section_marks(slides) -> list[tuple[int, str]]:
    """[(slide, what is wrong)] when the numbers in the pages' corners do not count: 01 then 03, or fewer than went before."""
    seen, out = 0, []
    for n, sl in enumerate(slides, 1):
        mark = next((_text(sh) for sh in sl.shapes if (sh.name or "") == "ov_SectionNo"), "")
        if not re.fullmatch(r"\d{1,2}", mark):
            continue
        k = int(mark)
        if k not in (seen, seen + 1) or k == 0:
            out.append((n, f"the page is marked section {mark}" + (f" and the section before it is {seen:02d}" if seen else
                                                                   ", the first number in the deck")))
        seen = k
    return out


def page(shapes, colors: dict) -> list[str]:
    return empty_panels(shapes, colors) + bare_headings(shapes) + partial_icons(shapes) + bare_nodes(shapes)
