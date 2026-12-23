"""Does a library layout beat the slide as the engine draws it? (library_pick.prefer, phase 2 item 2)

A layout from the user's slide library is used only when it is at least as good as the engine's own drawing of the
same slide. Both are drawn alone into a scratch deck and measured the same way:

- every check the native slide passes, the library slide passes too (text past its box, text over text, text across
  a slanted edge or low on its fill: visual_check.layout_findings);
- no decorative arrow points against the order of the diagram (an arrow pointing up inside a funnel that narrows
  down, a left arrow in a left-to-right process);
- no leftover template decoration in gray or a ghost tint (gray rims, timeline dots too pale to see);
- the largest empty area of the body is no bigger than the native slide's (a small allowance);
- the body text sizes stay inside the deck's own scale: no larger than the native slide's largest body text, and
  no smaller than its smallest;
- it breaks no density cap of the deck rules (P10: body words, bullets, bullet levels for its archetype) that the
  native slide keeps.

Release report, Nov 2026: a library funnel came out with decorative arrows pointing up inside a funnel that narrows
down, gray template rims and a quarter of the page empty; a library process had 22 pt callouts and near-invisible
timeline dots. Both now lose to the native drawing.
"""
from __future__ import annotations

import os
import re
import tempfile

from meshpool_harness.core.swallowed import swallowed

EMU = 914400
# preset shapes that point, and where they point before rotation and flips: (dx, dy) with y down the page
ARROWS = {"upArrow": (0, -1), "downArrow": (0, 1), "leftArrow": (-1, 0), "rightArrow": (1, 0),
          "upArrowCallout": (0, -1), "downArrowCallout": (0, 1), "leftArrowCallout": (-1, 0),
          "rightArrowCallout": (1, 0), "notchedRightArrow": (1, 0), "stripedRightArrow": (1, 0),
          "curvedRightArrow": (1, 0), "curvedLeftArrow": (-1, 0), "curvedUpArrow": (0, -1),
          "curvedDownArrow": (0, 1), "bentUpArrow": (0, -1), "triangle": (0, -1), "chevron": (1, 0),
          "homePlate": (1, 0), "flowChartMerge": (0, 1), "flowChartExtract": (0, -1)}
EMPTY_SLACK = 0.07                 # share of the body: a library layout may leave this much more empty (0.0.50:
                                   # the native process now fills its panels, and 3% sent every library process
                                   # layout back)
OWN_SLACK = 0.15                   # 0.0.52: native pages now use the whole body, so a layout from the user's own
                                   # library is held to EMPTY_MAX, not to a page with no gap
HOLLOW = 0.35                      # a tall card whose words fill less of its height than this stands empty
DATA_GRID_EMPTY = 0.20             # 0.0.34: rules.yaml whitespace.max_empty_share, the P20 limit
EMPTY_MAX = 0.12                   # 0.0.34: and never a block over this share, whatever the native slide leaves
SIZE_SLACK = 0.6                   # points
# a value or a number on its own ("$120B", "01.", "15%", "Step 2"): figures may be set larger than words
_NUMLIKE = re.compile(r"(?i)^[\s(]*(?:step|phase|no\.?|#)?\s*[$\u20ac\u00a3\u00a5]?\s*[A-Z]{0,3}\s*[\d.,]+\s*"
                      r"(?:%|x|bn|b|mn|m|k|tn|pp|pts?)?[\s.):]*$")


_FIGURE = re.compile(r"\d[\d,.]*\d%?|\d%?")


def _figures(texts: list[str]) -> set[str]:
    """The figures a page shows, without its step numbers (1 to 12, "03")."""
    got = {f.rstrip(".,") for t in texts for f in _FIGURE.findall(t)}
    return {f for f in got if not (f.isdigit() and int(f) <= 12)}


def _direction(el) -> tuple[float, float] | None:
    """Where a preset arrow shape points on the page, after its flips and rotation, or None."""
    from .component import a
    g = el.find(f".//{a('prstGeom')}")
    if g is None or g.get("prst") not in ARROWS:
        return None
    dx, dy = ARROWS[g.get("prst")]
    xf = el.find(f".//{a('xfrm')}")
    if xf is not None:
        if xf.get("flipH") == "1":
            dx = -dx
        if xf.get("flipV") == "1":
            dy = -dy
        rot = int(xf.get("rot") or 0) / 60000.0
        if rot:
            import math
            t = math.radians(rot)
            dx, dy = dx * math.cos(t) - dy * math.sin(t), dx * math.sin(t) + dy * math.cos(t)
    return dx, dy


def _fill_hex(sp, cols: dict, line: bool = False) -> str | None:
    """The solid fill of a shape (line=True: its outline's colour) as hex, or None."""
    from .requested import _color_of
    from .component import a
    spPr = sp.find("{http://schemas.openxmlformats.org/presentationml/2006/main}spPr")
    if spPr is None:
        return None
    f = spPr.find(f"{a('ln')}/{a('solidFill')}") if line else spPr.find(a("solidFill"))
    return _color_of(f, cols) if f is not None else None


OWN_MARKS = ("PointRule",)                        # shapes the engine draws itself beside a library layout


def _gray(h: str) -> bool:
    """A neutral gray fill: low chroma, neither near-white nor near-black."""
    from .brand import chroma, contrast
    return bool(h) and chroma(h) <= 0.10 and 1.25 <= contrast(h, "FFFFFF") <= 9.0


def _ghost(h: str) -> bool:
    """A tint so pale it barely shows on a white page."""
    from .brand import contrast
    return bool(h) and 1.02 <= contrast(h, "FFFFFF") < 1.3


def _inter(a_, b_) -> float:
    x0, y0 = max(a_[0], b_[0]), max(a_[1], b_[1])
    x1, y1 = min(a_[0] + a_[2], b_[0] + b_[2]), min(a_[1] + a_[3], b_[1] + b_[3])
    return max(0, x1 - x0) * max(0, y1 - y0)


def _cut(s_: dict, later: list, faces: dict, ink_box: tuple) -> bool:
    """Whether a filled shape drawn after a text runs through one of its lines (libcover: by its outline, not its box)."""
    over = [o for o in later if o["fill"] and not o["text"] and not o["frame"] and _inter(ink_box, o["box"]) > 0]
    if not over or s_["depth"]:
        return False
    from . import libcover as LC
    try:
        words = LC.lines(s_["sh"], faces)
        return any(LC.under(words, g) for o in over if (g := LC.outline(o["el"], o["box"])))
    except Exception as _swx:                            # noqa: BLE001 - words or a shape that cannot be measured
        swallowed(_swx, "forge.libcheck.cut")
        return False


def measure(path: str, order_texts: list[str] | None = None) -> dict:
    """What a one-slide deck shows: {"findings", "arrows_against", "gray", "ghost", "gray_text", "hidden", "empty",
    "sizes", "order", "missing"}."""
    from pptx import Presentation
    from .measure_pptx import _walk
    from .requested import _theme, gray_text
    from . import render as R
    from .brand import contrast
    from .component import a
    prs = Presentation(path)
    W = prs.slide_width
    sl = prs.slides[0]
    cols, faces = _theme(path)
    top, bottom = R.BODY_Y * EMU, R.BODY_B * EMU
    shapes = []                                          # in drawing order: a later shape lies over an earlier one
    for sh, _d, box in _walk(sl.shapes):
        if box is None or sh._element.tag.endswith("}grpSp"):
            continue
        el = sh._element
        text = sh.text_frame.text.strip() if getattr(sh, "has_text_frame", False) and sh.has_text_frame else ""
        sp = el.tag.endswith("}sp") or el.tag.endswith("}cxnSp")
        shapes.append({"sh": sh, "depth": _d, "el": el, "box": box, "text": text, "fill": _fill_hex(el, cols) if sp else None,
                       "line": _fill_hex(el, cols, line=True) if sp else None,
                       "frame": el.tag.endswith("}graphicFrame") or el.tag.endswith("}pic"),
                       "body": top - 0.05 * EMU <= box[1] + box[3] / 2 <= bottom + 0.05 * EMU})
    rects, sizes, texts, gray, ghost, arrows, hidden = [], [], [], 0, 0, [], 0
    for i, s_ in enumerate(shapes):
        x, y, w, h = s_["box"]
        el, text, fill = s_["el"], s_["text"], s_["fill"]
        if not s_["body"]:
            continue
        if text:
            for r in el.iter(a("r")):
                rp, t_ = r.find(a("rPr")), "".join(q.text or "" for q in r.iter(a("t"))).strip()
                if rp is not None and rp.get("sz") and t_:
                    sizes.append((int(rp.get("sz")) / 100, bool(_NUMLIKE.match(t_))))
            texts.append((text, (x + w / 2, y + h / 2)))
            rects.append(s_["box"])
            ink_box = s_["box"]                          # 0.0.33: where the words really are (a label in a
            try:                                         # wheel's wedge is a short line, not the wedge's box)
                from .visual_check import _ink
                k_ = _ink(s_["sh"], faces) if s_["depth"] == 0 else None
                if k_ is not None:
                    ink_box = (int(k_[0] * EMU), int(k_[1] * EMU), int((k_[2] - k_[0]) * EMU),
                               int((k_[3] - k_[1]) * EMU))
            except Exception:                            # noqa: BLE001, S110 - ink not measurable: the shape box stands in
                pass
            area = max(1, ink_box[2] * ink_box[3])       # covered by an opaque shape drawn after it: not seen
            if any(o["fill"] and not o["text"] and _inter(ink_box, o["box"]) >= 0.5 * area
                   for o in shapes[i + 1:]) or _cut(s_, shapes[i + 1:], faces, ink_box):
                hidden += 1
            continue
        if s_["frame"] or (fill and contrast(fill, "FFFFFF") >= 1.3):
            rects.append(s_["box"])                      # a light panel with nothing in it is still empty space
        ink = fill or s_["line"]
        if ink and str(getattr(s_["sh"], "name", "")).startswith(OWN_MARKS):
            ink = None                                   # the engine's own rules between notes, not the template's
        if ink:
            covers_text = any(t["text"] and _inter(s_["box"], t["box"]) > 0 for t in shapes)
            if _gray(ink):
                gray += 1
            elif _ghost(ink) and (min(w, h) <= 0.4 * EMU or not covers_text):
                ghost += 1
        d = _direction(el)
        if d:
            arrows.append((d, (x + w / 2, y + h / 2)))
    mids = [(s_["box"][0] + s_["box"][2] / 2, s_["box"][1] + s_["box"][3] / 2) for s_ in shapes if s_["body"] and s_["text"]
            and next((b.get("anchor") for b in s_["el"].iter(a("bodyPr"))), None) == "ctr"]
    piled = sum(any(abs(x - u) + abs(y - v) < 0.1 * EMU for u, v in mids[:i]) for i, (x, y) in enumerate(mids))
    order, found = None, 0
    if order_texts:
        cs = []
        for t in order_texts:
            hit = next((c for tx, c in texts if t and t.lower() in tx.lower()), None)
            if hit:
                cs.append(hit)
        found = len(cs)
        if len(cs) >= 2:
            dx, dy = cs[-1][0] - cs[0][0], cs[-1][1] - cs[0][1]
            n = (dx * dx + dy * dy) ** 0.5 or 1
            order = (dx / n, dy / n)
    against = 0
    if order:
        for (dx, dy), _c in arrows:
            n = (dx * dx + dy * dy) ** 0.5 or 1
            if (dx * order[0] + dy * order[1]) / n < -0.5:
                against += 1
    try:
        from .visual_check import layout_findings
        findings = layout_findings(path)
    except Exception:                                   # noqa: BLE001 - a deck the checker cannot read
        findings = []
    try:
        gtext = len(gray_text(path))
    except Exception:                                   # noqa: BLE001
        gtext = 0
    return {"findings": findings, "arrows_against": against, "gray": gray, "ghost": ghost, "gray_text": gtext,
            "hidden": hidden, "piled": piled, "empty": _empty_share(rects, W, top, bottom), "sizes": sorted(set(sizes)),
            "order": order, "missing": len(order_texts or []) - found, "figures": sorted(_figures([t for t, _c in texts]))}


def scale() -> dict:
    """The deck's type scale in its density mode, as render.py set it: {"words": largest body size for words,
    "figures": largest for a figure, "floor": smallest body size}."""
    from . import render as R
    body = ("label", "body", "lead", "cell", "head", "intro", "bullet", "callout", "exhibit")   # not the title or notes
    words = [v for k, v in {**dict(R.ARGUMENT), **dict(R.T)}.items() if k in body and isinstance(v, (int, float))]
    return {"words": max(words or [16]), "figures": max(28.0, float(dict(R.T).get("num") or 0)),
            "floor": min(12.0, min(words or [12]))}


def _empty_share(rects, W, top, bottom) -> float:
    """The largest empty rectangle of the body, as a share of the body (a 64 x 36 grid)."""
    import numpy as np
    from .whitespace import largest_empty
    from . import render as R
    gx, gy = 64, 36
    left, right = R.LEFT * EMU, R.RIGHT * EMU
    bw, bh = max(1, right - left), max(1, bottom - top)
    full = np.zeros((gy, gx), dtype=bool)
    for x, y, w, h in rects:
        c0, c1 = int((x - left) / bw * gx), int((x + w - left) / bw * gx + 0.999)
        r0, r1 = int((y - top) / bh * gy), int((y + h - top) / bh * gy + 0.999)
        full[max(0, r0):max(0, min(gy, r1)), max(0, c0):max(0, min(gx, c1))] = True
    try:
        area = largest_empty(~full)[0]
    except Exception:                                   # noqa: BLE001
        return 0.0
    return area / float(gx * gy)


def density(path: str) -> int:
    """How many P10 density caps (body words, bullets, bullet levels) the one slide breaks, measured and capped as the
    deck rules do (validate_pptx: the slide's archetype tag and density mode)."""
    from .common import load_rules
    from .measure_pptx import measure as M
    from .validate_pptx import body_cap, density_caps, slide_density
    rules = load_rules()
    R = rules["pptx"]
    m = M(path, rules)
    n = 0
    for sl in m.get("slides") or []:
        D = density_caps(R, slide_density(sl, R))
        cap = body_cap(D, sl)
        bcap = body_cap(D, sl, "bullets_by_archetype", "max_bullets")
        n += int(sl.get("body_words", 0) > cap) + int(sl.get("bullets", 0) > bcap) + \
            int(sl.get("bullet_levels", 0) > D["max_bullet_levels"])
    return n


def trial(slide: dict, template: str | None = None) -> str | None:
    """The slide drawn alone into a scratch deck (no library step inside): its path, or None when it cannot be drawn.
    The caller removes the folder."""
    from . import render as R
    from .library_pick import TRIAL
    d = tempfile.mkdtemp(prefix="libcheck_")
    p = os.path.join(d, "t.pptx")
    TRIAL["depth"] = TRIAL.get("depth", 0) + 1
    try:
        R._render([dict(slide)], p, template or R.default_template(), carry=False)
    except Exception:                                   # noqa: BLE001
        return None
    finally:
        TRIAL["depth"] -= 1
    return p if os.path.isfile(p) else None


def _kinds(findings) -> dict:
    out: dict = {}
    for f in findings or []:
        k = "overlap" if "overlap" in f else "fit" if ("past its box" in f or "does not fit" in f) else \
            re.sub(r"\W+", " ", f.split(":")[0])[:30]
        out[k] = out.get(k, 0) + 1
    return out


SETTLED = "the engine's own page draws this kind of content better than a library layout"
FORMS = ("matrix",)     # what a layout of ours (built in or fetched) draws better than the engine: a SWOT or a 2x2 stands in quadrants on it and
#                         in four columns natively. Every layout that fits was drawn beside the native page for texts,
#                         summaries, processes, timelines, agendas, cycles, funnels, pyramids and Venn diagrams of 3 to 8
#                         parts: the native page was the clearer one each time, also where a layout left less space open.


def settled(lib_slide: dict, own: bool) -> bool:
    """Whether the kind of content alone decides for the native page. A client's own page and a grid drawn with the
    slide's own shares are always measured."""
    return bool(lib_slide.get("form")) and lib_slide["form"] not in FORMS and not own and not lib_slide.get("shares")


def verdict(lib: dict, native: dict) -> list[str]:
    """Why the library slide loses to the native one ([] when it wins or ties)."""
    why = []
    nk, lk = _kinds(native.get("findings")), _kinds(lib.get("findings"))
    worse = [k for k, v in lk.items() if v > nk.get(k, 0)]
    if worse:
        why.append("fails checks the native slide passes: " + ", ".join(sorted(worse)))
    if lib.get("density", 0) > native.get("density", 0):
        why.append("breaks a density cap (P10) the native slide keeps")
    if lib.get("hollow", 0) > native.get("hollow", 0) and not lib.get("own") and lib.get("form") not in FORMS:
        # (the quadrants of a 2x2 are equal by nature: one with a single line in it still says where that line belongs)
        why.append("a few words in tall empty cards")
    if lib.get("spacing", 0) > native.get("spacing", 0):
        why.append("breaks a spacing rule the native slide keeps")
    if lib.get("missing", 0) > native.get("missing", 0):
        why.append("not every item of the slide shows on it")
    lost = set(native.get("figures") or []) - set(lib.get("figures") or [])
    if lost and not lib.get("own") and not lib.get("data_grid"):    # the share from stage to stage of a funnel
        why.append("leaves out figures the native slide works out: " + ", ".join(sorted(lost)[:4]))
    if lib.get("hidden", 0) > native.get("hidden", 0):
        why.append(f"{lib['hidden']} text(s) covered by a shape drawn over them")
    if lib.get("piled", 0) > native.get("piled", 0):         # labels curved round a ring, drawn without the curve
        why.append("labels lie on top of each other")
    if lib.get("gray_text", 0) > native.get("gray_text", 0):
        why.append("more text in gray than the native slide")
    if lib.get("arrows_against"):
        why.append(f"{lib['arrows_against']} decorative arrow(s) point against the diagram's order")
    if lib.get("gray", 0):                              # the native slide's own neutral tiers are drawn on purpose;
        why.append("leftover template decoration in gray")   # a template's gray rims and bowls are not
    if lib.get("ghost", 0):
        why.append("marks in a tint too pale to see")
    if lib.get("data_grid"):                             # 0.0.34: a template drawn with the slide's own shares (a
        if lib.get("empty", 0) > DATA_GRID_EMPTY:        # dot per percent) is held to the deck's dead-space limit,
            why.append(f"an empty block of {lib['empty']:.0%} of the body")   # not to a native slide packed edge
    elif lib.get("empty", 0) > native.get("empty", 0) + (OWN_SLACK if lib.get("own") else EMPTY_SLACK):          # to edge
        why.append(f"more empty space ({lib['empty']:.0%} of the body against {native.get('empty', 0):.0%})")
    elif lib.get("empty", 0) > max(EMPTY_MAX, native.get("empty", 0) + 0.02) and \
            os.environ.get("MH_LIBRARY_EMPTY_MAX", "1") != "0":
        # 0.0.34: a native slide with a gap of its own (an executive summary at 14%) let a layout with a band as
        # wide pass; a library slide is held to a fixed limit too
        why.append(f"an empty block of {lib['empty']:.0%} of the body")
    sc = native.get("scale") or scale()
    nw = [z for z, num in native.get("sizes") or [] if not num]
    nf = [z for z, num in native.get("sizes") or []]
    cap_w = max([sc["words"]] + nw) + SIZE_SLACK
    cap_f = max([sc["figures"]] + nf) + SIZE_SLACK
    floor = min([sc["floor"]] + nf) - 1.0
    big = sorted({z for z, num in lib.get("sizes") or [] if z > (cap_f if num else cap_w)})
    small = sorted({z for z, num in lib.get("sizes") or [] if z < floor})
    if big:
        why.append(f"text set at {big[-1]:g} pt, larger than the deck's scale ({cap_w - SIZE_SLACK:g} pt for words)")
    if small:
        why.append(f"text set at {small[0]:g} pt, smaller than the deck's scale ({floor + 1:g} pt)")
    return why


def hollow(path: str) -> int:
    """How many tall cards (over half the body's height, narrower than half a page) hold a few words in the middle of
    nothing: such a page has no empty block to measure, and still looks unfinished."""
    from pptx import Presentation
    from . import render as R
    from .whitespace import _text_ink
    out, sl = 0, Presentation(path).slides[0]
    box = [(sh, *((v or 0) / EMU for v in (sh.left, sh.top, sh.width, sh.height))) for sh in sl.shapes]
    inks = []
    for sh, *_b in box:
        if getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip():
            q, top = _text_ink(sh), (sh.text_frame.margin_top or 0) / EMU      # the words alone, without the inset above
            inks.append((q[0], q[1] + top, q[2], max(0.1, q[3] - top)))
    for sh, x, y, w, h in box:
        if h < 0.5 * (R.BODY_B - R.BODY_Y) or w > (R.RIGHT - R.LEFT) / 2 or not sh._element.tag.endswith("}sp"):
            continue
        ys = [(max(y, q[1]), min(y + h, q[1] + q[3])) for q in inks
              if x - 0.05 <= q[0] + q[2] / 2 <= x + w + 0.05 and y <= q[1] + q[3] / 2 <= y + h]
        if ys and sum(b - a_ for a_, b in ys) < HOLLOW * h:
            out += 1
    return out


def _spacing(path: str, own: bool = False) -> tuple[int, int]:
    """(spacing rules the page breaks, its cards that are mostly empty). A client's own page may stay lower than ours: its
    empty foot is judged by OWN_SLACK alone."""
    from pptx import Presentation
    from . import spacing as SP
    codes = [f["code"] for f in SP.audit_slide(Presentation(path).slides[0])]
    bare = 0 if own else codes.count("S9_hollow")          # judged with hollow(), which sees the same fault on open columns
    return sum(c not in (("S16_last", "S1_fill") if own else ("S16_last",)) for c in codes) - bare, bare     # those are set in the finished deck


def _room(path: str, own: bool = False) -> dict:
    n, bare = _spacing(path, own)
    return {"spacing": n, "hollow": max(hollow(path), bare)}


def _users_own(s: dict) -> bool:
    from . import component as CP
    try:
        return bool(s.get("item")) and CP._own(s["item"])
    except Exception:                                   # noqa: BLE001 - an item that cannot be looked up: the stricter limit
        return False


_UNDRAWN = ("notes", "_qa", "qa", "alternatives", "_pages")      # what a slide carries and its page never shows
_JUDGED: dict = {}


def _look() -> str:
    """Everything outside a slide that its drawing depends on: the deck's look and the engine's switches."""
    from . import auto_icons as AI
    from . import house as HS
    from . import render as R
    return repr((R.DENSITY, R.ICON_SET, R.NOTES, R.FACE, R.BRAND, R.FRAME, R.SPLIT_TABLES, R.POINTS, R.PICTURES, sorted(R.CONTEXT_SLOTS.items()),
                 HS.consulting(), AI.wanted(), scale(), sorted((k, v) for k, v in os.environ.items() if k.startswith(("MH_", "FORGE_")))))


def judged(lib_slide: dict, native_slide: dict, order_texts: list[str], template: str | None = None, kept: dict | None = None) -> list[str]:
    """compare(), remembered: a deck is drawn again after every round of checks, and drawing each unchanged slide's
    trials again was three quarters of the drawing (0.0.52)."""
    try:
        import json

        def page(x):
            return json.dumps({k: v for k, v in x.items() if k not in _UNDRAWN}, sort_keys=True, default=repr)
        at = os.stat(template) if template and os.path.isfile(template) else None
        key = hash((page(lib_slide), page(native_slide), tuple(order_texts or ()), str(template),
                    at and (at.st_mtime_ns, at.st_size), _look()))
    except Exception:                                   # noqa: BLE001 - a slide with no key is measured
        return compare(lib_slide, native_slide, order_texts, template, kept)
    if key not in _JUDGED:
        if len(_JUDGED) > 600:
            _JUDGED.clear()
        _JUDGED[key] = tuple(compare(lib_slide, native_slide, order_texts, template, kept))
    return list(_JUDGED[key])


def compare(lib_slide: dict, native_slide: dict, order_texts: list[str], template: str | None = None,
            kept: dict | None = None) -> list[str]:
    """Draw both and measure them: [] when the library slide may be used, else the reasons it may not. `kept`: the native
    slide's measures are left there and used again for the next layout tried against the same slide."""
    import shutil
    paths = []
    try:
        own, form = _users_own(lib_slide), lib_slide.get("form")
        if settled(lib_slide, own):
            return [SETTLED]
        grid = bool(lib_slide.get("shares")) and os.environ.get("MH_LIBRARY_DATA_GRIDS", "1") != "0"
        nm = dict(kept or {})
        if not nm and (np_ := trial(native_slide, template)) is not None:
            paths.append(np_)
            nm = measure(np_, order_texts)
            nm.update(density=density(np_), **_room(np_))
            if kept is not None:
                kept.update(nm)
        lp = trial(lib_slide, template)
        if lp is None:
            return ["the library layout could not be drawn"]
        paths.append(lp)
        lm = measure(lp, order_texts)
        lm["density"] = density(lp)
        lm.update(own=own, **_room(lp, own))
        lm["data_grid"], lm["form"] = grid, form
        if not nm:                                      # nothing to compare with: the absolute checks still hold
            nm = {"findings": lm["findings"], "gray": 0, "ghost": 0, "empty": 1.0, "sizes": [], "hidden": 0,
                  "gray_text": 0, "missing": 0}
        nm["scale"] = scale()
        return verdict(lm, nm)
    except Exception as e:                              # noqa: BLE001 - a check that cannot run keeps the native
        return [f"could not be measured ({type(e).__name__})"]
    finally:
        for p in paths:
            shutil.rmtree(os.path.dirname(p), ignore_errors=True)
