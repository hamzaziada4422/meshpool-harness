"""Diagram parts and archetypes: matrices, trees, Gantt plans, cycles, hub and spoke, pyramids and funnels.

Each diagram is a grid part (parts.py): native shapes in theme colours, text written into its shapes, fitted by
measurement (text that still does not fit at the floor size is cut, noted in the speaker notes and reported to the
content model as a content failure). A diagram can fill a grid region like any other part, or a whole slide through
its archetype, which draws the diagram on the left two thirds and the takeaway and bullets on the right third (or
across the slide when there is no argument).

    {"archetype": "risk_matrix", "title": "...", "x_axis": "Likelihood", "y_axis": "Impact",
     "items": [{"label": "Supplier failure", "x": 3, "y": 3}], "takeaway": {"text": "..."}, "bullets": [...]}

A module registers a diagram with `register(part_type, draw, needs, check, min_h, archetypes)`; this package imports
its modules at the end, so the registry is complete once `engines.forge.diagrams` is imported.

Design numbers were taken from the golden library items and the reference decks (proportions and spacing only; no
shape, text or image was copied): see docs/deck-engine/engine-spec.md, "Diagram archetypes".
"""
from __future__ import annotations

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from .. import parts as P
from .. import render as R

DRAW: dict = {}          # part type -> draw(ctx, sl, n, part, box, look, i, s, card)
NEEDS: dict = {}         # part type -> keys of which at least one must be non-empty
CHECKS: dict = {}        # part type -> check(part, i) -> list of error messages
MIN_H: dict = {}         # part type -> smallest height in inches it can be drawn at
ARCHETYPES: dict = {}    # archetype name -> part type


def register(part_type, draw, needs, check=None, min_h=2.0, archetypes=()):
    DRAW[part_type] = draw
    NEEDS[part_type] = tuple(needs)
    CHECKS[part_type] = check or (lambda p, i: [])
    MIN_H[part_type] = min_h
    for a in archetypes or (part_type,):
        ARCHETYPES[a] = part_type


# ------------------------------------------------------------------ shared helpers

def txt(v) -> str:
    return P._txt(v)


def label_box(ctx, sl, n, s, shp, blocks, w, h, what, anchor=MSO_ANCHOR.MIDDLE, margins=(0.06, 0.04, 0.06, 0.04),
              grow=0):
    """Fit blocks into a shape (grow up to `grow` type steps first, then cut what does not fit at the floor) and
    write them into it."""
    iw, ih = w - margins[0] - margins[2], h - margins[1] - margins[3]
    bl = R._grow(blocks, iw, ih, grow) if grow else blocks
    bl = P._fit_trim(bl, iw, ih, s, what, ctx, n)
    P._in_shape(shp, bl, ctx, n, margins, anchor)
    return shp


def text_at(ctx, sl, n, s, x, y, w, h, blocks, name, what, anchor=MSO_ANCHOR.TOP, align=None):
    """A free text box (no fill) fitted to (w, h)."""
    if align is not None:
        for b in blocks:
            b.setdefault("align", align)
    bl = P._fit_trim(blocks, w, h, s, what, ctx, n)
    R._write(R._box(sl, x, y, w, h, name, anchor), bl, ctx, n)


def connect(sl, a, b, name, color=TC.TEXT_2, weight=0.75, arrow=False, a_site=None, b_site=None):
    """A straight connector glued to shapes a and b (glued lines are structure, not decoration, for P9)."""
    from pptx.enum.shapes import MSO_CONNECTOR
    from pptx.util import Pt
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 1, 1)
    c.begin_connect(a, a_site if a_site is not None else 3)
    c.end_connect(b, b_site if b_site is not None else 1)
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color = color
    c.line.width = Pt(weight)
    if arrow:
        P._arrow(c)
    return c


# ------------------------------------------------------------------ archetype wrapper

ARGUMENT_KEYS = ("takeaway", "bullets", "callout")


def as_grid(s: dict) -> dict:
    """The diagram archetype as a grid slide: the diagram part, and a text part with the takeaway and bullets (main
    two thirds and side third), or the diagram across the slide when there is no argument."""
    kind = ARCHETYPES[s["archetype"]]
    part = {k: v for k, v in s.items() if k not in ("archetype", "title", "subtitle", "source", "notes", "node", "id",
                                                    "section", "density", "footnotes", "gaps", "tags", "title_prov",
                                                    *ARGUMENT_KEYS, "layout", "look", "parts", "alternatives")
            and not str(k).startswith("_")}       # not the build's notes (_qa, _viz): a failed part shows its words (0.0.33)
    part.update(type=kind, heading=s.get("exhibit_title") or s.get("subtitle") or "")
    part.pop("exhibit_title", None)
    tk = s.get("takeaway")
    tk = tk if isinstance(tk, dict) else ({"text": str(tk)} if tk else {})
    bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in s.get("bullets") or []]
    parts = [part]
    lone = bool(tk.get("text")) and not bullets and not (isinstance(s.get("callout"), dict) and (
        s["callout"].get("bullets") or s["callout"].get("text")))
    if lone:
        # a takeaway with nothing under it is the so-what band under the diagram, which takes the full width: beside
        # it, one bold line sat at the top of an empty third of the slide (p3 battery, the TAM/SAM/SOM circles)
        parts.append({"type": "callout", "text": tk["text"], "prov": tk.get("prov")})
    elif tk.get("text") or bullets:
        parts.append({"type": "text", "heading": "", "lead": tk.get("text", ""), "prov": tk.get("prov"),
                      "bullets": bullets})
    if isinstance(s.get("callout"), dict) and (s["callout"].get("bullets") or s["callout"].get("text")):
        parts.append(dict(s["callout"], type="callout"))
    out = {k: v for k, v in s.items() if k in ("title", "source", "notes", "node", "id", "section", "density",
                                                "footnotes", "gaps", "tags", "title_prov", "_cont", "_section")}
    wide = len(parts) == 2 and kind in ("risk_matrix", "matrix3x3") and riskmap.owned(part)      # a map and its register
    lay = "full" if len(parts) == 1 else "halves_v" if lone or wide else ("main_side" if len(parts) == 2 else "main_stack")
    out.update(archetype="grid", layout=s.get("layout") or lay, look=s.get("look") or "editorial", parts=parts,
               _keep_layout=not s.get("layout"))
    return out


def a_diagram(ctx, s, sl, n):
    """Archetype entry point: draws the slide as its grid, keeping the archetype's name on the slide (P15)."""
    g = as_grid(s)
    P.a_grid(ctx, g, sl, n)
    for k in ("notes",):                                  # what the grid noted (cuts, layout changes) stays on the slide
        if g.get(k):
            s[k] = g[k]


def schema_errors(s: dict) -> list[str]:
    """Precise messages for a diagram archetype (the same checks as its part)."""
    kind = ARCHETYPES.get(s.get("archetype"))
    if kind is None:
        return []
    part = as_grid(s)["parts"][0]
    return [e.replace("part 1 ", "") for e in part_errors(part, 1)]


def part_errors(p, i) -> list[str]:
    t = p.get("type")
    if not any(p.get(k) for k in NEEDS[t]):
        return [f"part {i} ({t}): needs one of {', '.join(repr(k) for k in NEEDS[t])}"]
    return [f"part {i} ({t}): {e}" for e in CHECKS[t](p, i)]


def fallback(s: dict) -> dict:
    """A diagram slide that fails its schema keeps every part that can be drawn faithfully (its words as text)."""
    return P.grid_fallback(as_grid(s))


# ------------------------------------------------------------------ the other diagram modules register themselves
from . import riskmap, layers, radial, tree, gantt, sizing, chain  # noqa: E402,F401
from .. import judgement as _J  # noqa: E402


def _swot_check(p, i) -> list[str]:
    n = sum(bool(p.get(k)) for k in _J.SWOT_KEYS)
    if p.get("quadrants") and not n:
        return [] if len(p["quadrants"]) == 4 else ["'quadrants' needs exactly 4 (strengths, weaknesses, opportunities, threats)"]
    return [] if n >= 2 else ["needs 'strengths', 'weaknesses', 'opportunities' and 'threats', each a list of points"]


register("swot", _J.p_swot, (*_J.SWOT_KEYS, "quadrants"), _swot_check, min_h=2.6, archetypes=("swot",))


# ------------------------------------------------------------------ cases: logo, big figure, one line per company
def _cases_check(p, i) -> list[str]:
    rows = p.get("rows") or []
    errs = []
    if not 2 <= len(rows) <= 6:
        errs.append(f"{len(rows)} rows: give 2-6 companies")
    bad = [j + 1 for j, r in enumerate(rows) if not isinstance(r, dict) or not r.get("company")]
    if bad:
        errs.append(f"rows {bad}: each needs 'company', 'value' and 'text'")
    return errs


def p_cases(ctx, sl, n, part, box, look, i, s, card):
    """Company proof points: the company's mark (fetched as SVG and drawn as a vector shape, logos.py) or its name as
    a bold wordmark, then a big figure in the accent colour and one line of text, hairlines between the rows."""
    from .. import logos as LG
    x, y, w, h = box
    rows = [r for r in part.get("rows") or [] if isinstance(r, dict)][:6]
    k = max(1, len(rows))
    rh = h / k
    lw = min(1.9, w * 0.32)
    tx = x + lw + 0.2
    for j, r in enumerate(rows):
        ry = y + j * rh
        company = txt(r.get("company"))
        mark = r.get("logo") or (str(LG.fetch(company)) if LG.fetch(company) else None)
        lh = min(0.42, rh * 0.45)
        drawn = R.logo_shape(sl, mark, x, ry + (rh - lh) / 2, lh, lw / lh, f"ov_CaseLogo{i}_{j + 1}",
                            f"{company} logo") if mark else 0.0
        if drawn and drawn < lh * 1.3:                 # a square symbol (Simple Icons often has no wordmark): the
            text_at(ctx, sl, n, s, x + drawn + 0.12, ry, lw - drawn - 0.12, rh,       # name beside it
                    [{"text": company, "size": R.bump(13, 0.5), "bold": True, "numbers": False}],
                    f"ov_CaseName{i}_{j + 1}", f"company {j + 1} of part {i}", MSO_ANCHOR.MIDDLE)
        if not drawn:
            text_at(ctx, sl, n, s, x, ry, lw, rh, [{"text": company, "size": R.bump(14, 0.5), "bold": True,
                                                    "numbers": False}], f"ov_CaseName{i}_{j + 1}",
                    f"company {j + 1} of part {i}", MSO_ANCHOR.MIDDLE)
        bl = []
        if r.get("value"):                             # the figure large in the accent colour, its line under it
            bl.append({"text": txt(r["value"]), "size": R.bump(20, 0.5), "bold": True, "numbers": False,
                       "color": TC.ACCENT_1, "prov": r.get("prov")})
        bl.append({"text": txt(r.get("text")), "size": R.bump(12, 0.5), "space_before": 1, "prov": r.get("prov")})
        text_at(ctx, sl, n, s, tx, ry + 0.04, x + w - tx, rh - 0.08, bl, f"ov_CaseText{i}_{j + 1}",
                f"case {j + 1} of part {i}", MSO_ANCHOR.MIDDLE)
        if j < k - 1:
            R._rule(sl, x, ry + rh, w, TC.ACCENT_5, 0.5, f"ov_CaseRule{i}_{j + 1}")


register("cases", p_cases, ("rows",), _cases_check, min_h=1.6, archetypes=("cases",))
