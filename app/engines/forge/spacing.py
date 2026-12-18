"""The spacing system: what a well-spaced consulting page looks like, as numbers, and an audit of a built deck against it.

0.0.40 (Hamza: "we need better spacing guidelines"). The renderer already kept text off text (settle.py) and the
quality gate already caught a page that is mostly blank (whitespace.py). Neither said where the space on a page goes,
so pages shipped with a callout floating far under its table, a number alone at the top of a tall region, step columns
that end halfway down, and a side panel three words wide. The rules below are the reference decks' habits, measured
on the drawn page (inches on a 13.33 x 7.5 slide, body between the title rule and the footnotes):

S1 FILL     the content reaches the foot: at most FILL_GAP of the body is left empty under the lowest block.
S2 RHYTHM   blocks in one column are spaced by GAP_TIGHT (a heading to what it heads), GAP_BLOCK (block to block) or
            at most GAP_MAX: a wider gap reads as two pages, or as a block that has come loose.
S3 MEASURE  running text sets at least MEASURE_MIN characters a line; a column narrower than that is a list of
            fragments ("Break-even: the / market price of / $40.00 needs a flat").
S4 BALANCE  side-by-side columns end within BALANCE_GAP of each other; one short column beside a full one leaves a
            hole in the page.

The audit reads geometry only (no model, no render) and returns one finding per breach, so the renderer's own
composition can be checked and the next build can be measured against the last.
"""
from __future__ import annotations

from pptx import Presentation

from . import whitespace as WS

GAP_TIGHT = 0.12        # a heading or label to the block it introduces
GAP_BLOCK = 0.30        # one block to the next in a column
GAP_MAX = 0.75          # the widest gap a column may keep before the block under it reads as loose
FILL_GAP = 0.15         # share of the body that may stay empty under the lowest block
MEASURE_MIN = 26        # characters a line of running text, at least (four columns of 12pt across the body set ~30)
MEASURE_WORDS = 14      # a text block with at least this many words is running text
BALANCE_GAP = 0.22      # share of the body two side-by-side columns may differ by at the foot
ROW_AIR_MAX = 0.12      # air a short table's row may take past its natural height to fill its column
ROW_AIR_ROWS = 10       # tables up to this many rows (header included) may take it
CHAR_EM = 0.52          # an average character of the body face, as a share of its size


def text_w(pt: float, chars: int = MEASURE_MIN) -> float:
    """Inches a line of `chars` characters takes at `pt` points: the narrowest a column of running text may be."""
    return chars * pt * CHAR_EM / 72


EXEMPT = {"cover", "section_divider", "appendix_divider", "agenda", "end"}


def _blocks(items: dict) -> list[tuple[float, float, float, float]]:
    """Every body block as a rectangle: text by its ink, exhibits and panels by their frame. A text inside a panel is
    the panel's, not a block of its own."""
    rects = []
    for c in items["containers"]:
        rects.append(c[1])
    for k in ("charts", "pictures", "flow"):
        rects += [r for _s, r in items[k]]
    from .settle import _table_h
    for sh, r in items["tables"]:                # a table is as tall as its rows, not its frame
        rects.append((r[0], r[1], r[2], min(r[3], _table_h(sh))))
    for t in items["text"]:
        if not t["framed"]:
            rects.append(t["ink"])
    return [r for r in rects if r[2] > 0.05 and r[3] > 0.05]


def _x_overlap(a, b) -> float:
    lo, hi = max(a[0], b[0]), min(a[0] + a[2], b[0] + b[2])
    return max(0.0, hi - lo) / max(0.01, min(a[2], b[2]))


def _columns(rects) -> list[list]:
    """Blocks grouped into columns: a block joins the column of any block it shares half its width with."""
    cols: list[list] = []
    for r in sorted(rects, key=lambda r_: (r_[0], r_[1])):
        home = [c for c in cols if any(_x_overlap(r, q) >= 0.5 for q in c)]
        if not home:
            cols.append([r])
            continue
        home[0].append(r)
        for c in home[1:]:                       # a full-width block joins the columns it spans into one
            home[0].extend(c)
            cols.remove(c)
    return cols


def _gaps(col) -> list[tuple[float, tuple]]:
    """(gap in inches, block under the gap) for each vertical gap in a column, by the union of its blocks' spans."""
    spans = sorted(col, key=lambda r: r[1])
    out, bottom = [], spans[0][1] + spans[0][3]
    for r in spans[1:]:
        if r[1] > bottom + 0.01:
            out.append((r[1] - bottom, r))
        bottom = max(bottom, r[1] + r[3])
    return out


def _chars_per_line(t: dict) -> float | None:
    """Characters a drawn line holds: the text over the lines it wraps to at its size and width."""
    text = " ".join(t["text"].split())
    if len(text.split()) < MEASURE_WORDS:
        return None
    sh = t["sh"]
    sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
    pt = max(sizes) if sizes else 14.0
    inner = max(0.2, t["rect"][2] - 0.2)
    lines = 0
    for para in sh.text_frame.paragraphs:
        words, cur = "".join(r.text for r in para.runs).split(), ""
        if not words:
            continue
        lines += 1
        for w in words:
            trial = f"{cur} {w}".strip()
            if cur and WS._width(trial, pt) > inner * 0.97:
                lines, cur = lines + 1, w
            else:
                cur = trial
    return len(text) / max(1, lines)


def audit_slide(slide, archetype: str | None = None, cfg: dict | None = None) -> list[dict]:
    if archetype in EXEMPT:
        return []
    cfg = cfg or WS.gate_settings()
    items = WS.slide_items(slide, cfg)
    bx, by, bw, bh = items["body"]
    rects = _blocks(items)
    if not rects:
        return []
    out: list[dict] = []
    low = max(r[1] + r[3] for r in rects)
    left = (by + bh - low) / bh
    if left > FILL_GAP:
        out.append({"code": "S1_fill", "value": round(left, 2),
                    "message": f"{left:.0%} of the body is empty under the lowest block"})
    cols = _columns(rects)
    for col in cols:
        gaps = _gaps(col)
        for g, r in gaps:
            others = sorted(x for x, q in gaps if q is not r)
            even = others and g <= 1.5 * others[len(others) // 2]     # evenly spread rows are a rhythm, not a hole
            if g > GAP_MAX and not even:
                out.append({"code": "S2_rhythm", "value": round(g, 2), "at": [round(v, 2) for v in r],
                            "message": f"a {g:.2f}in gap above a block at {r[1]:.2f}in"})
    for t in items["text"]:
        cpl = _chars_per_line(t)
        if cpl is not None and cpl < MEASURE_MIN:
            out.append({"code": "S3_measure", "value": round(cpl), "text": t["text"][:50],
                        "message": f"running text sets about {cpl:.0f} characters a line"})
    if len(cols) >= 2:
        ends = [max(r[1] + r[3] for r in c) for c in cols if max(r[2] for r in c) < 0.8 * bw]
        if len(ends) >= 2 and (max(ends) - min(ends)) / bh > BALANCE_GAP:
            out.append({"code": "S4_balance", "value": round((max(ends) - min(ends)) / bh, 2),
                        "message": "side-by-side columns end "
                                   f"{(max(ends) - min(ends)):.2f}in apart"})
    return out


def audit(path: str, archetypes: list | None = None) -> list[dict]:
    """[{n, archetype, findings}] for every slide of a deck."""
    prs = Presentation(path)
    res = []
    for i, sl in enumerate(prs.slides, 1):
        a = (archetypes or [])[i - 1] if archetypes and i <= len(archetypes) else None
        if a is None and i == 1:
            a = "cover"
        res.append({"n": i, "archetype": a, "findings": audit_slide(sl, a)})
    return res
