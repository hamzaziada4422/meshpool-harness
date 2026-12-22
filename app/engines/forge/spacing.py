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
S4 BALANCE  framed blocks side by side (panels, charts, tables) end within BALANCE_GAP of each other; one short panel
            beside a full one leaves a hole in the page. Ragged top-aligned text is not a breach.

0.0.41 (spacing v2, "we can make much better slides, we need better spacing guidelines"; the full spec is
docs/deck-engine/spacing.md):

S5 TYPE     parallel parts (the columns of a summary, the cards of one list) share one size, and the running text of a
            page keeps within TYPE_SPREAD points: a column shrunk on its own, or a side panel at 16 pt beside a 12 pt
            table, read as two templates on one page.
S6 ALIGN    panels side by side start together: a miss of ALIGN_TOL to ALIGN_MISS reads as a mistake.
S7 TITLE    every content slide's title sits in one box (TITLE_TOP to TITLE_FOOT, bottom-anchored), with or without a
            subtitle: a title that jumps between pages reads as a different template.

The audit reads geometry only (no model, no render) and returns one finding per breach, so the renderer's own
composition can be checked and the next build can be measured against the last.
"""
from __future__ import annotations

import re

from pptx import Presentation

from . import whitespace as WS

TITLE_TOP = 0.20        # the title box's top on every content slide
TITLE_FOOT = 1.06       # the title's last baseline sits here (bottom-anchored), with or without a subtitle
GAP_TIGHT = 0.12        # a heading or label to the block it introduces
GAP_BLOCK = 0.30        # one block to the next in a column
GAP_POINTS = 0.50       # cards of one list: equal gaps, opening from GAP_BLOCK to this when the column has room
GAP_MAX = 0.75          # the widest gap a column may keep before the block under it reads as loose
CARD_AIR = 0.20         # air a card may take past its text (top and bottom together)
CHEVRON_MIN = 1.00      # a chevron of a process or summary row, at least this tall
CHEVRON_PAD = 0.24      # air above and below the claim inside a chevron
FILL_GAP = 0.15         # share of the body that may stay empty under the lowest block
MEASURE_MIN = 26        # characters a line of running text, at least (four columns of 12pt across the body set ~30)
MEASURE_WORDS = 14      # a text block with at least this many words is running text
BALANCE_GAP = 0.22      # share of the body two side-by-side columns may differ by at the foot
ROW_AIR_MAX = 0.12      # air a short table's row may take past its natural height to fill its column
ROW_AIR_ROWS = 10       # tables up to this many rows (header included) may take it
TYPE_SPREAD = 4         # points between the largest and smallest running text on a page, at most
NUMERAL_PT = 24         # a size at or above this is a display figure (a stat), not running text
FOOT_PT = 10            # a size at or below this is a footnote, source or label
ALIGN_TOL = 0.06        # inches two edges may differ by and still read as one edge
ALIGN_MISS = 0.45       # beyond this a different top is a deliberate step, not a miss
CHAR_EM = 0.58          # an average character of the body face, as a share of its size (measured on Segoe UI)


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
                g = _row_gap(r, rects)              # a row under ragged columns is spaced from the longest of them
            if g > GAP_MAX and not even:
                out.append({"code": "S2_rhythm", "value": round(g, 2), "at": [round(v, 2) for v in r],
                            "message": f"a {g:.2f}in gap above a block at {r[1]:.2f}in"})
    for t in items["text"]:
        cpl = _chars_per_line(t)
        if cpl is not None and cpl < MEASURE_MIN:
            out.append({"code": "S3_measure", "value": round(cpl), "text": t["text"][:50],
                        "message": f"running text sets about {cpl:.0f} characters a line"})
    framed = _framed(items)
    if len(cols) >= 2:                           # balance is for frames (panels, charts, tables): a ragged foot of
        ends = [max(r[1] + r[3] for r in c if r in framed) for c in cols   # top-aligned text is the column's own
                if max(r[2] for r in c) < 0.8 * bw and any(r in framed for r in c)]
        if len(ends) >= 2 and (max(ends) - min(ends)) / bh > BALANCE_GAP:
            out.append({"code": "S4_balance", "value": round((max(ends) - min(ends)) / bh, 2),
                        "message": "side-by-side columns end "
                                   f"{(max(ends) - min(ends)):.2f}in apart"})
    out += _type_findings(items)
    out += _top_findings([c[1] for c in items["containers"]])
    return out


def _row_gap(r, rects) -> float:
    """The gap above block r, measured for the whole row it starts (the blocks that start level with it) from the
    lowest block above that row."""
    row = [q for q in rects if abs(q[1] - r[1]) <= ALIGN_TOL]
    lo, hi = min(q[0] for q in row), max(q[0] + q[2] for q in row)
    above = [q[1] + q[3] for q in rects if q[1] + q[3] <= r[1] + 0.01 and q[0] < hi and q[0] + q[2] > lo]
    return r[1] - max(above) if above else 0.0


def _framed(items: dict) -> list:
    rects = [c[1] for c in items["containers"]] + [r for k in ("charts", "pictures") for _s, r in items[k]]
    from .settle import _table_h
    rects += [(r[0], r[1], r[2], min(r[3], _table_h(sh))) for sh, r in items["tables"]]
    return rects


_PEER = re.compile(r"^(.*?)(\d+)(?:_\d+)?$")


def _run_size(sh) -> float | None:
    """The size most of a text shape's characters are set in."""
    got: dict[float, int] = {}
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size and r.text.strip():
                got[r.font.size.pt] = got.get(r.font.size.pt, 0) + len(r.text)
    return max(got, key=got.get) if got else None


def _sizes(sh) -> tuple:
    return tuple(sorted({r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs
                         if r.font.size and r.text.strip()}))


def _type_findings(items: dict) -> list[dict]:
    """S5 TYPE: parallel parts (cards, columns, rows drawn from one list: ov_Flow_Support1..4) share one size, and the
    running text of a page keeps to TYPE_STEPS sizes within TYPE_SPREAD points of each other."""
    out, peers, running = [], {}, []
    for t in items["text"]:
        sh = t["sh"]
        z = _run_size(sh)
        if z is None or z >= NUMERAL_PT or z <= FOOT_PT:
            continue
        if len(t["text"].split()) >= 6:
            running.append(z)
        m = _PEER.match(sh.name or "")
        if m and len(t["text"].split()) >= 6:          # a peer's type is the set of sizes it uses (a stat tile sets
            peers.setdefault(m.group(1), []).append(_sizes(sh))   # its figure, label and detail in three)
    for name, zs in peers.items():
        if len(zs) >= 2 and len(set(zs)) > 1:
            lo, hi = min(min(z) for z in zs), max(max(z) for z in zs)
            out.append({"code": "S5_type", "value": [lo, hi],
                        "message": f"parallel parts {name}* set in different sizes ({lo:g}-{hi:g}pt): peers share "
                                   "one size"})
    if running and max(running) - min(running) > TYPE_SPREAD:
        out.append({"code": "S5_type", "value": [min(running), max(running)],
                    "message": f"running text spans {min(running):g}-{max(running):g}pt on one page "
                               f"(at most {TYPE_SPREAD}pt apart)"})
    return out


def _top_findings(panels) -> list[dict]:
    """S6 ALIGN: panels side by side that start almost together start together. A miss of a quarter inch reads as a
    mistake; a clear step (a heading tab over one of them) does not. Charts and tables are left out: their frames
    carry their own inner air."""
    out, seen = [], set()
    for k, a in enumerate(panels):
        for b in panels[k + 1:]:
            side = a[0] + a[2] <= b[0] + 0.05 or b[0] + b[2] <= a[0] + 0.05
            d = abs(a[1] - b[1])
            if side and ALIGN_TOL < d <= ALIGN_MISS:
                key = tuple(sorted((round(a[1], 2), round(b[1], 2))))
                if key not in seen:
                    seen.add(key)
                    out.append({"code": "S6_align", "value": round(d, 2),
                                "message": f"blocks side by side start {d:.2f}in apart ({key[0]:.2f}in, "
                                           f"{key[1]:.2f}in): share the top edge"})
    return out


def _title_box(sl):
    for sh in sl.shapes:
        if sh.is_placeholder and sh.placeholder_format.type in (1, 3) and sh.has_text_frame:   # title, centre title
            box = next((b for b in _own_and_inherited(sl, sh) if b.top is not None and b.height is not None), None)
            return box and (round(box.top / 914400, 2), round((box.top + box.height) / 914400, 2))
    return None


def _own_and_inherited(sl, sh) -> list:
    """The placeholder and the ones it takes its position from: in a deck made elsewhere the title often has none of its
    own, and its layout's may have none either."""
    out, titles = [sh], (1, 3)
    for up in (sl.slide_layout, sl.slide_layout.slide_master):
        out += [p for p in up.placeholders if p.placeholder_format.type in titles]
    return out


def audit(path: str, archetypes: list | None = None) -> list[dict]:
    """[{n, archetype, findings}] for every slide of a deck. S7 TITLE is a deck rule: every content slide's title
    sits in the same box, so the eye finds it in the same place on every page."""
    prs = Presentation(path)
    res, boxes = [], {}
    for i, sl in enumerate(prs.slides, 1):
        a = (archetypes or [])[i - 1] if archetypes and i <= len(archetypes) else None
        if a is None and i == 1:
            a = "cover"
        if a is None and sl._element.cSld.get("name") in ("arch:end", "ov_closing"):    # a closing page on the client's
            a = "end"                                                                   # own layout keeps its own places
        res.append({"n": i, "archetype": a, "findings": audit_slide(sl, a)})
        if a not in EXEMPT:
            b = _title_box(sl)
            if b:
                boxes[i] = b
    if boxes:
        from collections import Counter
        usual = Counter(boxes.values()).most_common(1)[0][0]
        for r in res:
            b = boxes.get(r["n"])
            if b and (abs(b[0] - usual[0]) > ALIGN_TOL or abs(b[1] - usual[1]) > ALIGN_TOL):
                r["findings"].append({"code": "S7_title", "value": list(b),
                                      "message": f"the title box sits at {b[0]:.2f}-{b[1]:.2f}in, the deck's at "
                                                 f"{usual[0]:.2f}-{usual[1]:.2f}in"})
    return res
