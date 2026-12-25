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

0.0.52 (a client called pages bad that passed all of the above):

S8 SET      rows, columns or cards of one set are the same height, and their words start at the same place in each (or
            stand in the middle of each); what stands beside a row lines up with it. Lines between rows are evenly
            spaced and start together. Blocks one under the other share both edges.
S9 HOLLOW   a card taller than HOLLOW_MIN holds words, icons or figures over at least HOLLOW of its height.
S10 ICON    an icon keeps ICON_GAP from the words beside it.
S11 HEADS   a table's column heads keep the space to their rule that its rows keep to theirs.
S12 SMALL   no words under TEXT_MIN points but sources, footnotes and page furniture; the points under a table are at
            most TABLE_DROP smaller than its cells.
S13 INK     every run reads at INK_MIN to 1 or better on what is behind it.
S14 LABELS  a line chart's value labels stay LABEL_CLEAR of their height away from the line.
S15 GUTTER  two blocks side by side (a tile and the words beside it, the columns of a page of rows, a chart and the next
            chart) keep GUTTER between ink and ink.
S16 LAST    no block of two or more lines ends on one short word that an earlier break would have kept company, and no
            title on a line under last_line.TITLE_SHORT of its first (last_line.py).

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
POINT_WORDS = 7         # a paragraph under this many words is a point, not running text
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
SET_TOL = 0.08          # inches the members of one set may differ by in height, or in where their words start
HOLLOW_MIN = 1.5        # a card from this height on
HOLLOW = 0.5            # is filled over at least this share of it
ICON_GAP = 0.10         # an icon to the words beside it
TEXT_MIN = 12           # points on a page 7.5 in tall
TABLE_DROP = 2          # points the words under a table may be smaller than its cells
INK_MIN = 4.5           # contrast of a run to its ground
LABEL_CLEAR = 0.5       # of a value label's height, between it and the line
GUTTER = 0.20           # inches between two blocks side by side, ink to ink
CHAR_EM = 0.58          # an average character of the body face, as a share of its size (measured on Segoe UI)


def text_w(pt: float, chars: int = MEASURE_MIN) -> float:
    """Inches a line of `chars` characters takes at `pt` points: the narrowest a column of running text may be."""
    return chars * pt * CHAR_EM / 72


EXEMPT = {"cover", "section_divider", "appendix_divider", "agenda", "end",
          "decision"}                                # measured and placed by its own page (decision_page.py)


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
    for t in items["text"]:                      # the "High" and "Low" at an axis's ends belong to the field beside them
        if not t["framed"] and not re.match(r"ov_M\w*Y(?:End|Low|High)", t["sh"].name or ""):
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
    tf = sh.text_frame
    inner = max(0.2, t["rect"][2] - max(0.2, ((tf.margin_left or 0) + (tf.margin_right or 0)) / 914400))
    lines, long_ = 0, 0
    for para in sh.text_frame.paragraphs:                  # only paragraphs that run on: a short point on one or two
        words, cur = "".join(r.text for r in para.runs).split(), ""       # lines of its own is a list, at any width
        if len(words) < POINT_WORDS:
            continue
        pt = max([r.font.size.pt for r in para.runs if r.font.size] or sizes or [14.0])      # its own size, not its heading's
        for w in words:
            trial = f"{cur} {w}".strip()
            if cur and WS._width(trial, pt) > inner * 0.97:
                lines, long_, cur = lines + 1, long_ + len(cur), w     # a line filled to its edge says how much it holds
            else:
                cur = trial
    return long_ / lines if lines else None


def audit_slide(slide, archetype: str | None = None, cfg: dict | None = None) -> list[dict]:
    if archetype in EXEMPT:
        return _last_findings(slide)
    cfg = cfg or WS.gate_settings()
    items = WS.slide_items(slide, cfg)
    bx, by, bw, bh = items["body"]
    rects = _blocks(items)
    if not rects:
        return _last_findings(slide)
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
    nodes = [c[1] for c in items["containers"] if _NODE.match(c[0].name or "")]
    out += _head_line_findings(slide, items)
    framed = [r for r in _framed(items) if r not in nodes]
    if len(cols) >= 2:                           # balance is for frames (panels, charts, tables): a ragged foot of
        ends = [max(r[1] + r[3] for r in c if r in framed) for c in cols   # top-aligned text is the column's own
                if max(r[2] for r in c) < 0.8 * bw and any(r in framed for r in c)]
        if len(ends) >= 2 and (max(ends) - min(ends)) / bh > BALANCE_GAP:
            out.append({"code": "S4_balance", "value": round((max(ends) - min(ends)) / bh, 2),
                        "message": "side-by-side columns end "
                                   f"{(max(ends) - min(ends)):.2f}in apart"})
    out += _type_findings(items)
    out += _top_findings([c[1] for c in items["containers"] if not _DATA.search(c[0].name or "") and not _NODE.match(c[0].name or "")])
    out += _node_findings(items)
    out += _set_findings(slide, items) + _hollow_findings(items) + _icon_findings(items) + _table_findings(items)
    out += _small_findings(slide, items) + _ink_findings(slide) + _label_findings(slide)
    out += _gutter_findings(slide, items) + _last_findings(slide)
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


def _said(sh) -> tuple | None:
    """Where the words of a shape stand, (x, y, w, h), without the insets around them."""
    q = WS._text_ink(sh)
    if not q:
        return None
    tf = sh.text_frame
    a, b = ((v if v is not None else 45720) / 914400 for v in (tf.margin_top, tf.margin_bottom))
    return (q[0], q[1] + a, q[2], max(0.1, q[3] - a - b))


def _spread(vals) -> float:
    return max(vals) - min(vals) if vals else 0.0


# marks whose size is a value (a bar, a share, a bracket): never a set of equals
_NODE = re.compile(r"^ov_(?:ITNode|HubShape|Spoke\d|OC(?:Root|Box|Sub)\d)")
_LEADER = re.compile(r"(?i)axis|link|stub|branch|bus|lead|line\d|tick|base")
_DATA = re.compile(r"(?i)bar\d|seg|tile_?size|mekko|marim|treemap|gantt|waterfall|funnel|pyramid|venn|span|bracket|axis|bubble|lane|phasebar")


def _rules(slide) -> list:
    out = []
    for sh in WS._flatten(slide.shapes):
        x, y, w, h = (WS._emu(v) for v in (sh.left, sh.top, sh.width, sh.height))
        if w >= 1.0 and h < 0.03 and not WS._CHROME.match(sh.name or ""):
            out.append((sh, (x, y, w, h)))
    return out


def _set_findings(slide, items) -> list[dict]:
    """S8 SET."""
    out, sets = [], {}
    for sh, r, _t in items["containers"]:
        m = _PEER.match(sh.name or "")
        if m and not _DATA.search(sh.name):
            sets.setdefault(m.group(1), []).append((sh, r))
    said = [(t["sh"], _said(t["sh"])) for t in items["text"]]
    for name, mem in sets.items():
        one_col = _spread([r[0] for _s, r in mem]) <= SET_TOL
        if len(mem) < 2 or not (one_col or _spread([r[1] for _s, r in mem]) <= SET_TOL):
            continue
        d = _spread([r[3] for _s, r in mem])
        if d > SET_TOL:
            out.append({"code": "S8_set", "value": round(d, 2), "message": f"{name}* are of one set and differ by {d:.2f}in in height"})
        tops, mids = [], []
        for _sh, r in mem:
            ins = [q for _s, q in said if WS._inside(q, r, 0)]
            if ins:
                a, b = min(q[1] for q in ins), max(q[1] + q[3] for q in ins)
                tops.append(a - r[1])
                mids.append((a + b) / 2 - r[1] - r[3] / 2)
        if min(_spread(tops), _spread(mids)) > SET_TOL:
            out.append({"code": "S8_set", "value": round(_spread(tops), 2),
                        "message": f"the words in {name}* start {_spread(tops):.2f}in apart and are not centred"})
    rows: dict = {}
    for sh, q in said:
        m = re.match(r"^(.*?)(\d+)$", sh.name or "")
        if m and not _DATA.search(sh.name):
            rows.setdefault(m.group(1), {})[int(m.group(2))] = q
    names = sorted(rows)
    for k, a in enumerate(names):
        for b in names[k + 1:]:
            both = [(rows[a][i], rows[b][i]) for i in rows[a] if i in rows[b]]
            side = [(p, q) for p, q in both if (p[0] + p[2] <= q[0] + 0.05 or q[0] + q[2] <= p[0] + 0.05)
                    and min(p[1] + p[3], q[1] + q[3]) - max(p[1], q[1]) > 0]
            off = [(p, q) for p, q in side if min(abs(p[1] - q[1]), abs(p[1] + p[3] / 2 - q[1] - q[3] / 2)) > SET_TOL]
            if len(both) >= 2 and off and len(side) == len(both):
                out.append({"code": "S8_set", "value": len(off), "message": f"{a}* and {b}* stand side by side and do not line up"})
    lines, by = _rules(slide), {}
    for sh, r in lines:
        m = _PEER.match(sh.name or "")
        if m:
            by.setdefault((m.group(1), round(r[0], 1), round(r[2], 1)), []).append(r[1])
    for (name, *_r), ys in by.items():
        ys = sorted(set(round(v, 2) for v in ys))
        gaps = [b - a for a, b in zip(ys, ys[1:])]
        if len(gaps) >= 2 and _spread(gaps) > SET_TOL:
            out.append({"code": "S8_set", "value": round(_spread(gaps), 2), "message": f"the rows between {name}* differ by {_spread(gaps):.2f}in"})
    ends: dict = {}
    for sh, r in lines:
        if _LEADER.search(sh.name or ""):                 # a chart's axis, a link or a leader line starts at what it marks
            continue
        ends.setdefault(round((r[0] + r[2]) * 10), []).append((r[2], sh.name))
    for rs in ends.values():
        full, top = max(rs)
        near = [r for r in rs if ALIGN_TOL < full - r[0] <= 1.0]
        if near:
            out.append({"code": "S8_set", "value": round(full - near[0][0], 2), "message": f"{near[0][1]} and {top} end together "
                        f"and start {full - near[0][0]:.2f}in apart"})
    boxes = [r for sh, r, _t in items["containers"] if not _DATA.search(sh.name or "")]
    for a in boxes:
        for b in boxes:
            if abs(a[0] - b[0]) <= 0.03 and 0 <= b[1] - a[1] - a[3] <= 0.4 and ALIGN_TOL < abs(a[2] - b[2]) <= ALIGN_MISS:
                out.append({"code": "S8_set", "value": round(abs(a[2] - b[2]), 2),
                            "message": f"blocks one under the other end {abs(a[2] - b[2]):.2f}in apart on the right"})
    return out


def _head_line_findings(slide, items) -> list[dict]:
    """S2 for a line at the head of a column: what it heads starts within GAP_MAX under it."""
    out, bw = [], items["body"][2]
    things = [_said(t["sh"]) or t["ink"] for t in items["text"]] + [r for k in ("icons", "charts", "pictures", "tables", "flow") for _s, r in items[k]]
    things += [c[1] for c in items["containers"]]
    for sh, r in _rules(slide):
        if r[2] >= 0.8 * bw or _LEADER.search(sh.name or "") or _DATA.search(sh.name or ""):
            continue
        under = [q[1] - r[1] for q in things if _x_overlap(q, r) > 0.5 and q[1] + q[3] > r[1] + 0.05]
        if under and min(under) > GAP_MAX:
            out.append({"code": "S2_rhythm", "value": round(min(under), 2), "at": [round(v, 2) for v in r],
                        "message": f"what {sh.name} heads starts {min(under):.2f}in under it"})
    return out


def _node_findings(items) -> list[dict]:
    """The boxes of a diagram joined by lines hang from each other, not from the page's edges: the boxes of one level are
    one height, and a level's only box stands in the middle of the others (a tree or a hub drawn from left to right)."""
    nodes = [(c[0].name, c[1]) for c in items["containers"] if _NODE.match(c[0].name or "")]
    level: dict = {}
    for name, r in nodes:
        level.setdefault(round(r[1 if name.startswith("ov_OC") else 0], 1), []).append(r)
    out = []
    for rs in level.values():
        if _spread([r[3] for r in rs]) > SET_TOL:
            out.append({"code": "S8_set", "value": round(_spread([r[3] for r in rs]), 2),
                        "message": f"boxes of one level differ by {_spread([r[3] for r in rs]):.2f}in in height"})
    if nodes and not nodes[0][0].startswith("ov_OC") and len(level) > 1:
        a, b = min(r[1] for _n, r in nodes), max(r[1] + r[3] for _n, r in nodes)
        for rs in level.values():
            d = abs(rs[0][1] + rs[0][3] / 2 - (a + b) / 2)
            if len(rs) == 1 and d > 2 * SET_TOL:
                out.append({"code": "S4_balance", "value": round(d, 2), "message": f"the box the others hang from stands {d:.2f}in off their middle"})
    return out


def _hollow_findings(items) -> list[dict]:
    """S9 HOLLOW."""
    out = []
    inner = [(t["sh"], _said(t["sh"])) for t in items["text"]]
    inner += [(sh, r) for k in ("charts", "pictures", "tables", "icons", "flow") for sh, r in items[k]]
    inner += [(c[0], c[1]) for c in items["containers"]]
    for sh, r, _t in items["containers"]:
        if r[3] < HOLLOW_MIN or _DATA.search(sh.name or ""):
            continue
        ins = [q for s, q in inner if q and WS._inside(q, r, 0) and q[2] * q[3] < 0.95 * r[2] * r[3]
               and (s is not sh or q[3] < r[3])]
        if not ins:
            continue
        fill = (max(q[1] + q[3] for q in ins) - min(q[1] for q in ins)) / r[3]
        if fill < HOLLOW:
            out.append({"code": "S9_hollow", "value": round(fill, 2), "at": [round(v, 2) for v in r],
                        "message": f"{sh.name} is {r[3]:.1f}in tall and filled over {fill:.0%} of it"})
    return out


def _icon_findings(items) -> list[dict]:
    """S10 ICON."""
    out = []
    for sh, r in items["icons"]:
        if not (sh.name or "").startswith(("ov_Icon", "Icon")):
            continue
        cy = r[1] + r[3] / 2
        near = [q[0] - r[0] - r[2] for q in (_said(t["sh"]) for t in items["text"])
                if q[1] - 0.05 <= cy <= q[1] + q[3] + 0.05 and q[0] > r[0] + r[2] / 2]
        if near and min(near) < ICON_GAP - 0.005:
            out.append({"code": "S10_icon", "value": round(min(near), 2), "message": f"{sh.name} stands {min(near):.2f}in from its words"})
    return out


def _cell(cell, w: float, h: float) -> tuple[float, float] | None:
    """(space above, space under) the words of a table cell w x h inches."""
    if not cell.text_frame.text.strip():
        return None
    pts = [r.font.size.pt for p in cell.text_frame.paragraphs for r in p.runs if r.font.size] or [14.0]
    inner = max(0.2, w - WS._emu(cell.margin_left) - WS._emu(cell.margin_right))
    lines = 0
    for p in cell.text_frame.paragraphs:
        cur, lines = "", lines + 1
        for word in "".join(r.text for r in p.runs).split():
            trial = f"{cur} {word}".strip()
            if cur and WS._width(trial, max(pts)) > inner:
                cur, lines = word, lines + 1
            else:
                cur = trial
    air = h - lines * max(pts) * 1.2 / 72
    low, up = WS._emu(cell.margin_bottom), WS._emu(cell.margin_top)
    at = str(cell.vertical_anchor or "TOP")
    under = low if "BOTTOM" in at else air - up if "TOP" in at else (air + low - up) / 2
    return air - under, under


def _table_findings(items) -> list[dict]:
    """S11 HEADS, and the size of the words that stand under a table."""
    out = []
    for sh, r in items["tables"]:
        t = sh.table
        ws, hs = ([WS._emu(c.width) for c in t.columns], [WS._emu(x.height) for x in t.rows])
        if len(hs) < 3:
            continue

        def under(i, t=t, ws=ws, hs=hs):
            got = [_cell(t.cell(i, c), ws[c], hs[i]) for c in range(len(ws)) if not t.cell(i, c).is_spanned]
            got = [g for g in got if g]
            return min(got, key=lambda g: g[0] + g[1])[1] if got else None
        head, row = under(0), under(1)
        if head is not None and row is not None and head < min(row, 0.14) - 0.045:
            out.append({"code": "S11_heads", "value": [round(head, 2), round(row, 2)],
                        "message": f"the column heads stand {head:.2f}in over their rule, the rows {row:.2f}in"})
        cell = [x.font.size.pt for c in range(len(ws)) for p in t.cell(1, c).text_frame.paragraphs for x in p.runs if x.font.size]
        low = [_run_size(q["sh"]) for q in items["text"] if q["ink"][1] > r[1] + 0.5 * r[3] and len(q["text"].split()) >= 4
               and _x_overlap(q["ink"], r) > 0.5]
        low = [z for z in low if z]
        if cell and low and min(low) < max(cell) - TABLE_DROP:
            out.append({"code": "S12_small", "value": [min(low), max(cell)],
                        "message": f"the words under the table are {min(low):g}pt, its cells {max(cell):g}pt"})
    return out


_FURNITURE = re.compile(r"(?i)^(?:source|foot|firm|slide ?n|slide number|date|ov_tag|ov_sectionno|stamp|ov_stamp|tracker|ov_tracker|logo|confid)")


def _bodies(slide):
    """(name, text body, sizes' owner, shape) of every text on a slide, the cells of its tables included."""
    for sh in WS._flatten(slide.shapes):
        if getattr(sh, "has_table", False) and sh.has_table:
            for i, row in enumerate(sh.table.rows):
                for j, c in enumerate(row.cells):
                    if not c.is_spanned:
                        yield f"{sh.name} cell {i + 1},{j + 1}", c.text_frame, c, sh
        elif sh.has_text_frame and sh.text_frame.text.strip():
            yield sh.name or "", sh.text_frame, None, sh


def _small_findings(slide, items) -> list[dict]:
    """S12 SMALL."""
    try:
        tall = slide.part.package.presentation_part.presentation.slide_height / 914400
    except AttributeError:
        tall = 7.5
    floor, low = TEXT_MIN * min(1.0, tall / 7.5), {}
    for name, tf, _c, sh in _bodies(slide):
        if _FURNITURE.match(name) or sh.is_placeholder and sh.placeholder_format.type not in (1, 2, 3, 7):
            continue
        for p in tf.paragraphs:
            for r in p.runs:
                if r.font.size and r.text.strip() and r.font.size.pt < floor - 0.01:
                    low.setdefault(re.sub(r"\d+", "", name), set()).add(r.font.size.pt)
    return [{"code": "S12_small", "value": min(zs), "message": f"{name} is set at {min(zs):g}pt, under {floor:g}"} for name, zs in low.items()]


def _colour(node, theme: dict, cmap: dict) -> str | None:
    """The hex of a solidFill's colour on this slide."""
    from .component import Mapper
    if node is None or not len(node):
        return None
    c = node[0]
    v = c.get("val")
    if c.tag.endswith("}schemeClr") and v in theme and v not in ("tx1", "tx2", "bg1", "bg2"):
        return Mapper(theme, {}).effective(c)
    return Mapper(theme, cmap).effective(c)


def _theme(slide) -> tuple[dict, dict]:
    from .client_frame import palette
    from .component import target_theme
    theme = dict(target_theme(slide))
    if palette():                                          # while a client's page is drawn: what each role will show
        return theme, {k: k for k in ("tx1", "tx2", "bg1", "bg2")} if "tx1" in theme else {"tx1": "dk1", "bg1": "lt1", "tx2": "dk2", "bg2": "lt2"}
    m = slide.slide_layout.slide_master._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}clrMap")
    return theme, dict(m.attrib) if m is not None else {}


def weak_inks(slide):
    """Every run under INK_MIN on its ground: (shape, run, its colour, the ground's, what paints the ground: a shape, a
    table cell's properties or None for the page)."""
    from .brand import contrast
    from .meaning import MARKS
    try:
        theme, cmap = _theme(slide)
    except (AttributeError, KeyError, ValueError):
        return
    fill = WS._A + "solidFill"
    page = None
    for part in (slide, slide.slide_layout, slide.slide_layout.slide_master):
        bg = part._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}bgPr")
        ref = part._element.find(".//{http://schemas.openxmlformats.org/presentationml/2006/main}bgRef")
        node = bg.find(fill) if bg is not None else ref
        if node is not None:
            page = _colour(node, theme, cmap)
        if bg is not None or ref is not None:
            break
    if page is None:
        page = _hex_of("bg1", theme, cmap)
    grounds = []
    for sh in WS._flatten(slide.shapes):
        rect = tuple(WS._emu(v) for v in (sh.left, sh.top, sh.width, sh.height))
        sp = WS._sppr(sh)
        own = None
        if sh.shape_type == 13 or sp is not None and any(sp.find(WS._A + k) is not None for k in ("gradFill", "blipFill", "pattFill")):
            grounds.append((rect, None, None))
        elif sp is not None and sp.find(fill) is not None:
            own = _colour(sp.find(fill), theme, cmap)
            grounds.append((rect, own, sh))
        if sh.is_placeholder:
            continue
        table = getattr(sh, "has_table", False) and sh.has_table
        cells = [(c.text_frame, c._tc.tcPr) for row in sh.table.rows for c in row.cells if not c.is_spanned] if table else \
            [(sh.text_frame, None)] if sh.has_text_frame and sh.text_frame.text.strip() else []
        for tf, tc in cells:
            q = rect if table else (_said(sh) or rect)
            _r, under, by = next((g for g in reversed(grounds) if WS._inside(q, g[0], 0) and g[0][2] * g[0][3] > 0), (None, page, None))
            if tc is not None and tc.find(fill) is not None:
                under, by = _colour(tc.find(fill), theme, cmap), tc
            if own:
                under, by = own, sh
            if under is None:                              # a picture or a gradient behind the words
                continue
            for p in tf.paragraphs:
                for r in p.runs:
                    rp = r._r.rPr
                    node = rp.find(fill) if rp is not None else None
                    fg = _colour(node, theme, cmap) if node is not None else None
                    if fg and r.text.strip().strip(MARKS) and contrast(fg, under) < INK_MIN - 0.02:   # a status mark is a
                        yield sh, r, fg, under, by             # sign, read by its shape and by the word beside it


def _ink_findings(slide) -> list[dict]:
    """S13 INK."""
    from .brand import contrast
    out = {}
    for sh, r, fg, under, _by in weak_inks(slide):
        k = contrast(fg, under)
        if k < out.get(sh.name, (99,))[0]:
            out[sh.name] = (k, fg, under, r.text.strip()[:24])
    return [{"code": "S13_ink", "value": round(k, 1), "message": f'"{t}" in {name}: {a} on {b} is {k:.1f} to 1'}
            for name, (k, a, b, t) in out.items()]


def _hex_of(role: str, theme: dict, cmap: dict) -> str:
    return theme.get(role) or theme.get(cmap.get(role, role)) or ("FFFFFF" if role.startswith("bg") else "000000")


def _label_findings(slide) -> list[dict]:
    """S14 LABELS."""
    from .line_labels import clearances, crowded
    out = []
    for sh in WS._flatten(slide.shapes):
        if getattr(sh, "has_chart", False) and sh.has_chart:
            bad = [c for c in clearances(sh) if c < LABEL_CLEAR - 0.02]
            if bad:
                out.append({"code": "S14_labels", "value": round(min(bad), 2),
                            "message": f"{len(bad)} value label(s) of {sh.name} touch the line or nearly do"})
            near = crowded(sh)
            if near:
                out.append({"code": "S14_labels", "value": 0.0,
                            "message": f"{', '.join(near[:4])} in {sh.name} touch(es) another line, the axis or another label"})
    return out


_MARK = re.compile(r"(?i)numeral|badge|^ov_M\d|arrow|label|legend")      # a number or name set beside the thing it marks


def _gutter_findings(slide, items) -> list[dict]:
    """S15 GUTTER. The tiles of one set, and a tile flush with its own field, are one block: their distance is a matter of
    style. A band behind a whole row is the page's ground, not a block."""
    bw, out = items["body"][2], {}
    tiles = [(c[0], c[1]) for c in items["containers"] if c[1][2] < 0.8 * bw and not _NODE.match(c[0].name or "")
             and _solid(c[0])]
    shown = [(sh, r, "exhibit") for k in ("charts", "pictures", "tables") for sh, r in items[k]]
    words = [(t["sh"], _said(t["sh"]) or t["ink"], "words") for t in items["text"]
             if not _MARK.search(t["sh"].name or "") and not _DATA.search(t["sh"].name or "")
             and not any(s is not t["sh"] and WS._inside(t["ink"], r, 0) or s is t["sh"] for s, r in tiles)]
    heads = [(sh, r, "rule") for sh, r in _rules(slide) if not _LEADER.search(sh.name or "") and not _DATA.search(sh.name or "")]
    all_ = [(sh, r, "tile") for sh, r in tiles] + shown + words + heads
    for k, (sa, a, ka) in enumerate(all_):
        for sb, b, kb in all_[k + 1:]:
            if ka == kb == "tile" or sa is sb:
                continue
            if min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]) < (-0.01 if "rule" in (ka, kb) else 0.1):
                continue
            gap = max(a[0], b[0]) - min(a[0] + a[2], b[0] + b[2])
            if -0.02 <= gap < GUTTER - 0.01:
                key = tuple(sorted(re.sub(r"\d+", "", s.name or "") for s in (sa, sb)))
                if gap < out.get(key, (9,))[0]:
                    out[key] = (gap, sa.name, sb.name)
    return [{"code": "S15_gutter", "value": round(g, 2), "message": f"{a} and {b} stand {g:.2f}in apart"} for g, a, b in out.values()]


def _solid(sh) -> bool:
    return WS._visible_fill(sh) or WS._visible_line(sh)


def _last_findings(slide) -> list[dict]:
    """S16 LAST."""
    from .last_line import left_over
    return [{"code": "S16_last", "value": word, "message": f'"{word}" stands alone on the last line of {sh.name}'}
            for sh, word in left_over(slide)]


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
