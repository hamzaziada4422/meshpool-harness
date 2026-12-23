"""The page around its exhibits (DK9): where the few words of a panel go, so that columns side by side end together and
words under an exhibit use the width of the page.

Three habits, all geometry, none of them about what the words say:

rows    a short list in a tall column stands as rows the height of the column with a hairline between them (as the steps
        of a process do beside it), so columns of two, three and four points end on one foot;
across  a short list under a page-wide exhibit stands in columns across the page: at the left of the row it left half
        of the page blank;
level   the rows of a two by two dashboard start on one line, and its figures are one size.
"""
from __future__ import annotations

import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR

from . import render as R
from . import spacing as SP

EMU = 914400
ROW_MIN, ROW_MAX = 2, 5           # rows a column of words may stand as
ROWS_BLANK = 0.3                  # of a column's free height still reads as free when its words stand as rows down it
ROW_SHORT = 0.6                   # words that fill less than this share of their column are set as rows
ACROSS_MAX = 4                    # columns of words under a page-wide exhibit
ACROSS_SHORT = 0.6                # the longest line, as a share of the width: from here on a plain list uses the page
WIDE = 0.85                       # a region this share of the page wide is a page-wide row
PANEL_PAD = 0.25                  # words inside a tinted panel
CELL_PAD = 0.2                    # above and below the words of one tinted cell
BODY_TOP = 16                     # pt: words beside an exhibit never outgrow it
FEW_TOP = 20                      # two short points that are a column of their own
ROW_AIR = 0.16                    # a row's line to its words, when no neighbour says otherwise
BOX_TAKES = 0.6                   # inches a box round a takeaway may grow by itself to end with its column
UNDER_ROW = 1.1                   # the tallest row of a list under other panels
LEAD_PT = {12: 14, 14: 16, 16: 20, 20: 20}      # the panel's own claim over its points, one step up the scale
_MARK = re.compile(r"ov_(?:HeadingMark(\d+)|([A-Z][A-Za-z]*?)Bar(\d+))$")      # an accent line, and whose it is
ARGUMENT_HEADS = {"1": "role_subtitle_ExhibitTitle", "2": "role_subtitle_Right"}
LINE_ROOM = 0.93                  # large words wrap sooner in the house face than measured
WORD_ROOM = 0.97                  # the widest word of a text may take this share of its line: past it the program breaks it


# ------------------------------------------------------------------ headings
def lines_of(text: str, size: float, w: float, safety: float = 0.97) -> list[str]:
    """The lines a bold heading breaks into at this width, as the renderer wraps it."""
    out = [""]
    for word in str(text or "").split():
        trial = f"{out[-1]} {word}".strip()
        if out[-1] and R._need_w(trial, size, True) > w * safety:
            out.append(word)
        else:
            out[-1] = trial
    return out


def mark_width(text: str, size: float, w: float, line: int = -1) -> float:
    """The width of an accent line: that of the words it stands against (the last line of a heading over it, the first
    of one under it), never a fixed length and never cut."""
    from .respace import _scaled
    return _ends(text, _scaled(size), w, line)            # 13 pt is set down to 12 on the page (respace.on_scale)


def _ends(text: str, size: float, w: float, line: int) -> float:
    return max(0.1, min(w, R._need_w(lines_of(text, size, w)[line], size, True)))


def fit_marks(sl) -> int:
    """Each accent line as wide as its words are now: the spacing pass and the deck's type scale set headings larger or
    smaller after the line was drawn, and it stopped under the middle of them. Returns how many changed."""
    named = {sh.name: sh for sh in sl.shapes if sh.name}
    turned = any(name.startswith("rtl:mirrored") for name in named)      # an Arabic page: lines start at the right
    k = 0
    for name, mark in named.items():
        m = _MARK.match(name)
        if not m:
            continue
        i = m.group(1) or m.group(3)
        heads = [f"Heading{i}", f"Tab{i}", ARGUMENT_HEADS.get(i)] if m.group(1) else [f"{m.group(2)}Card{i}"]
        head = next((named[h] for h in heads if h in named and named[h].has_text_frame), None)
        par = next((p for p in head.text_frame.paragraphs if p.text.strip()), None) if head is not None else None
        size = next((r.font.size.pt for r in par.runs if r.font.size), None) if par is not None else None
        if not size:
            continue
        tf = head.text_frame
        before, after = (tf.margin_right, tf.margin_left) if turned else (tf.margin_left, tf.margin_right)
        inset = before / EMU if m.group(1) else 0.0       # a line under a heading runs from the panel's edge, badge and all
        room = (head.width - before - after) / EMU
        w = int((inset + _ends(par.text, size, room, -1 if m.group(1) else 0)) * EMU)
        if abs(w - mark.width) > 0.01 * EMU:
            if turned:
                mark.left += mark.width - w
            mark.width = w
            k += 1
    return k


def whole(text: str, size: float, w: float, bold: bool = False) -> bool:
    """No word of the text is wider than its place: a word on its own counts as one line however wide it is, and the
    program breaks it in the middle."""
    return all(R._need_w(word, size, bold) <= w for word in str(text or "").split())


def whole_blocks(blocks, w: float, sized=lambda z: z) -> bool:
    return all(whole(b["text"], sized(b["size"]), w - (0.2 if b.get("bullet") else 0.0), bool(b.get("bold"))) for b in blocks)


def word_scale(blocks, w: float) -> float:
    """How far these blocks must be set down for their widest word to fit its line; 1.0 when every word does."""
    return min([1.0] + [(w - (0.2 if b.get("bullet") else 0.0)) / max(0.01, R._need_w(word, b["size"], bool(b.get("bold"))))
                        for b in blocks for word in str(b["text"] or "").split()])


# ------------------------------------------------------------------ what a panel says
def points(part) -> list[dict] | None:
    """The panel's words as separate points, its lead first ({"text", "prov", "lead"}); None when they are not a short
    list: running text, points under points, or a single line."""
    from .parts import _txt
    if not isinstance(part, dict) or part.get("type") not in ("text", "callout"):
        return None
    lead, text = part.get("lead") or part.get("title"), part.get("text")
    bullets = [b if isinstance(b, dict) else {"text": str(b)} for b in part.get("bullets") or []]
    if lead and text or any(int(b.get("level", 0) or 0) for b in bullets):
        return None
    out = [{"text": _txt(lead or text), "prov": part.get("prov"), "lead": True}] if lead or text else []
    out += [{"text": _txt(b), "prov": b.get("prov"), "lead": False} for b in bullets if _txt(b).strip()]
    return out if ROW_MIN <= len(out) <= ROW_MAX else None


def _lines(text, w, z) -> int:
    from .parts import _lines as count
    return count(text, w, z)


def _block(p, z, color=TC.TEXT_1) -> dict:
    return {"text": p["text"], "size": LEAD_PT.get(z, z + 2) if p["lead"] else z, "bold": p["lead"], "numbers": not p["lead"],
            "color": color, "prov": p["prov"]}


def _sizes(most=BODY_TOP) -> list[int]:
    """The sizes of the page's type scale (respace.SCALE), the largest first: one in between is set down to them later."""
    from .respace import SCALE
    return [z for z in reversed(SCALE) if z <= most]


# ------------------------------------------------------------------ rows down a column
def rows_plan(part, w: float, h: float, by_table: bool = False) -> dict | None:
    """{"points", "size"} for a panel whose words fill too little of a column h tall, or None: the words fill it, or
    they are no list. `by_table`: words beside a table stay near its type."""
    pts = points(part)
    if not pts or h < 1.6:
        return None
    base = R.bump(12)
    if R._need([dict(_block(p, base), space_before=5 if k else 0) for k, p in enumerate(pts)], w) >= ROW_SHORT * h:
        return None
    from .parts import STEP_GAP
    rh = (h - STEP_GAP * (len(pts) - 1)) / len(pts)
    z = next((z for z in _sizes((12 if pts[0]["lead"] else 14) if by_table else FEW_TOP if len(pts) == 2 else BODY_TOP)
              if all(R._need([_block(p, z)], w * LINE_ROOM) <= 0.8 * rh and whole_blocks([_block(p, z)], w * WORD_ROOM) for p in pts)), None)
    return {"points": pts, "size": z, "rh": rh} if z and (z >= 14 or by_table) else None      # smaller than a list would set it: a list


def rows_blank(part, w: float, h: float) -> float:
    """The share of a lone column's free height that still reads as free: three points or more stand as rows down it, two
    are a line at its head and a line at its middle, with the page blank under each."""
    return ROWS_BLANK if len(points(part) or ()) > 2 and rows_plan(part, w, h) else 1.0


def draw_rows(ctx, sl, n, plan, box, i, tint=False, foot=0.0, middle=False) -> None:
    """The points as rows with a hairline between them, on the lines of a list of steps beside them; on a tinted panel
    when they are the page's conclusion. `foot`: how far over the box's foot the rows beside it end. The words hang from the
    line over them (first_lines then levels them with the columns beside), or stand in the `middle` of their rows when
    nothing beside them is read line by line with them."""
    from .parts import STEP_GAP, _in_shape
    x, y, w, h = box
    if tint:
        h -= foot
        R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"ov_Tint{i}")
        x, w = x + PANEL_PAD, w - 2 * PANEL_PAD
    k = len(plan["points"])
    rh = (h - STEP_GAP * (k - 1)) / k
    for j, p in enumerate(plan["points"]):
        ry = y + j * (rh + STEP_GAP)
        _in_shape(R._box(sl, x, ry, w, rh, f"ov_Said{i}_{j + 1}"), [_block(p, plan["size"])], ctx, n,
                  (0, 0.02 if middle else ROW_AIR, 0, 0.02), MSO_ANCHOR.MIDDLE if middle else MSO_ANCHOR.TOP)
        if j < k - 1:
            R._rule(sl, x, ry + rh + STEP_GAP / 2, w, TC.ACCENT_5, 0.5, f"ov_SaidRule{i}_{j + 1}")


def first_lines(sl, first: int = 0) -> None:
    """The first words of every column of rows on one line: those of a list of steps stand in the middle of their rows,
    so the points beside them start as far under their line as the steps do. `first`: shapes drawn before the columns."""
    from .respace import _need
    drawn = list(sl.shapes)[first:]
    said = [sh for sh in drawn if re.match(r"ov_Said\d+_\d", sh.name or "") and sh.has_text_frame
            and sh.text_frame.vertical_anchor == MSO_ANCHOR.TOP]
    steps = [sh for sh in drawn if re.match(r"ov_Step\d+_1$", sh.name or "") and sh.has_text_frame
             and sh.text_frame.vertical_anchor == MSO_ANCHOR.MIDDLE]
    if not said or not steps:
        return
    st = steps[0]
    want = max(0.02, (st.top + st.height / 2) / EMU - _need(st) / 2 + 0.05)    # where the first step's words start
    for sh in said:
        base = min((s.top for s in said if s.left == sh.left), default=sh.top) / EMU
        room = sh.height / EMU - (_need(sh) - ROW_AIR)
        sh.text_frame.margin_top = int(max(0.02, min(want - base, room)) * EMU)


def under_rows(part, w: float, h: float, more: float, head: float) -> bool:
    """A short list that ends its column early under other panels takes the column's last inches as rows, when they stay
    close enough to read as one list. `more`: the free height under it, `head`: what its heading takes."""
    pts = points(part)
    return bool(pts) and more > (0.3 if part.get("type") == "text" else BOX_TAKES) and (h + more - head) / len(pts) <= UNDER_ROW and rows_plan(part, w, h + more - head) is not None


# ------------------------------------------------------------------ columns across the page
def across_plan(part, w: float, h: float | None = None) -> dict | None:
    """How a short list stands in columns across a page-wide row, or None: the row is not page-wide, or the lines are
    long enough to use it as a list."""
    pts = points(part)
    if not pts or w < WIDE * (R.RIGHT - R.LEFT) or part.get("_bar"):
        return None
    lead, said = [p for p in pts if p["lead"]], [p for p in pts if not p["lead"]]
    if not ROW_MIN <= len(said) <= ACROSS_MAX:
        return None
    base, tint = R.bump(12), part.get("type") == "callout"
    if max(R._need_w(p["text"], base, p["lead"]) for p in said) > ACROSS_SHORT * w:
        return None
    k, gap = len(said), 0.2 if tint else 0.4
    cw = (w - gap * (k - 1)) / k
    iw = cw - 2 * PANEL_PAD if tint else cw
    lines = lambda p, z: _lines(p["text"], iw * LINE_ROOM, z)  # noqa: E731
    if part.get("_under") and max(lines(p, BODY_TOP) for p in said) > 2:
        return None                                       # what is to be read in full stays one panel under its table
    for z, most in ((16, 2), (14, 3), (12, 9)):
        if max(lines(p, z) for p in said) > most or not whole_blocks([_block(p, z) for p in said], iw * WORD_ROOM):
            continue
        head = R._need([_block(p, z) for p in lead], w) + 0.14 if lead else 0.0
        body = max(R._need([_block(p, z)], iw * LINE_ROOM) for p in said) + (2 * CELL_PAD if tint else 0.08)
        if h is None or head + body <= h + 0.01:
            return {"lead": lead, "said": said, "size": z, "head": head, "body": body, "need": head + body,
                    "cw": cw, "iw": iw, "gap": gap, "tint": tint}
    return None


def across_range(plan) -> tuple[float, float, float]:
    """(min, natural, max) height of points across the page: tinted cells may take a little more air."""
    top = plan["head"] + max(plan["body"], min(1.5 * plan["body"], SP.HOLLOW_MIN - 0.1)) if plan["tint"] else plan["need"]
    return plan["need"], plan["need"], top


def draw_across(ctx, sl, n, plan, box, i) -> None:
    """The points side by side: tinted cells for a takeaway, open columns with a hairline between them for plain words."""
    x, y, w, h = box
    if plan["lead"]:
        R._write(R._box(sl, x, y, w, plan["head"], f"ov_SaidLead{i}"), [_block(p, plan["size"]) for p in plan["lead"]], ctx, n)
        y, h = y + plan["head"], h - plan["head"]
    tall = min(h, max(plan["body"], SP.HOLLOW_MIN - 0.1)) if plan["tint"] else min(h, plan["body"])
    from .parts import _in_shape, _vline
    for j, p in enumerate(plan["said"]):
        cx = x + j * (plan["cw"] + plan["gap"])
        bl = [_block(p, plan["size"])]
        if plan["tint"]:
            cell = R._fill(sl, cx, y, plan["cw"], tall, TC.BACKGROUND_2, f"ov_TintCell{i}_{j + 1}")
            _in_shape(cell, bl, ctx, n, (PANEL_PAD, 0.05, PANEL_PAD, 0.05), MSO_ANCHOR.MIDDLE)
            continue
        R._write(R._box(sl, cx, y, plan["cw"], tall, f"ov_Said{i}_{j + 1}"), bl, ctx, n)
        if j:
            _vline(sl, cx - plan["gap"] / 2, y + 0.03, tall - 0.06, name=f"ov_SaidRuleV{i}_{j}")


# ------------------------------------------------------------------ open columns of words
HEAD_TOPS = (28, 20, 16)          # pt: the name of a column
RULED_AIR = 0.7                   # the most air under a row's words: past SP.GAP_MAX two rows read as two pages


def column_rows(ctx, sl, n, units, spans, box, heads, icons=None, name="Pillar", hl=None) -> bool:
    """Columns of two to five short points of uneven number, their points on shared rows with a line over each across the
    page: as lists they ended at four different heights over a blank half page. `heads`: each column's heading blocks. False
    when the points are too long, too many or have a figure or points of their own."""
    x, y, w, h = box
    k = max(len(u["bullets"]) for u in units)
    if not 2 <= k <= 5 or any(u.get("figure") or not u["bullets"] or any(int(b.get("level", 0) or 0) for b in u["bullets"]) for u in units):
        return False
    from .parts import PILLAR_ICON, _txt
    tws = [R.span24(a, b)[1] - 0.2 for a, b in spans]
    up = PILLAR_ICON + 0.24 if icons else 0.0
    words = [[{"text": _txt(b), "bold": bool(b.get("_lead")), "prov": b.get("prov")} for b in u["bullets"]] for u in units]
    plan = None
    long_ = not all(whole(bl[-1]["text"], 14, tw * WORD_ROOM, True) for bl, tw in zip(heads, tws))      # only a name too long
    for z, most in ((20, 2), (16, 2), (14, 3), *(((12, 3),) if long_ else ())):                         # for 14 pt takes 12
        tall = max(R._need([dict(c, size=z)], tw * LINE_ROOM) for cs, tw in zip(words, tws) for c in cs)
        if max(_lines(c["text"], tw * LINE_ROOM, z) for cs, tw in zip(words, tws) for c in cs) > most:
            continue
        fits = lambda q, one: all(whole(b["text"], q, tw * WORD_ROOM, True) and (not one or _lines(b["text"], tw * LINE_ROOM, q) == 1)  # noqa: E731, B023
                                  for bl, tw in zip(heads, tws) for b in bl[-1:])
        hz = next((q for q in HEAD_TOPS if (q <= 20 or k <= 3) and q >= z and fits(q, True)), z if z < 16 and not fits(16, False) else max(16, z))
        if not fits(hz, False) or not all(whole_blocks([dict(c, size=z)], tw * WORD_ROOM) for cs, tw in zip(words, tws) for c in cs):
            continue                                      # a heading never stands smaller than its points, and no word is broken
        hb = [[dict(b, size=hz if q == len(bl) - 1 else R.bump(12)) for q, b in enumerate(bl)] for bl in heads]
        hh = 0.14 + max(R._need(bl, tw) for bl, tw in zip(hb, tws)) + 0.12
        if up + hh + k * (tall + 0.2) <= h:
            plan = (z, tall, hb, hh)
            break
    if not plan:
        return False
    z, tall, hb, hh = plan
    rh = min((h - up - hh) / k, tall + RULED_AIR)
    top = y + min(0.1, h - up - hh - k * rh)
    for j, (u, (a, b), tw) in enumerate(zip(units, spans, tws)):
        cx, cw = R.span24(a, b)
        if icons:
            R.draw_icon(sl, icons[j], cx, top, PILLAR_ICON, TC.ACCENT_1, u["head"], f"ov_Icon_{icons[j]}_{name}{j + 1}")
        first = hb[j][0]
        R._fill(sl, cx, top + up, mark_width(first["text"], first["size"], tw, line=0), 0.04, TC.ACCENT_1, f"ov_{name}Bar{j + 1}")
        card = R._fill(sl, cx, top + up + 0.06, cw, hh - 0.06, TC.BACKGROUND_2, f"{name}Card{j + 1}")
        card.fill.background()
        R._shape_text(card, hb[j], ctx, n, (cx, top + up + 0.12, tw, hh - 0.14))
        for r, c in enumerate(words[j]):
            R._write(R._box(sl, cx, top + up + hh + r * rh + 0.12, tw, rh - 0.14, f"ov_{name}Said{j + 1}_{r + 1}"),
                     [dict(c, size=z, color=TC.ACCENT_1 if hl == j and c["bold"] else TC.TEXT_1)], ctx, n)
    for r in range(k):
        R._rule(sl, x, top + up + hh + r * rh, w, TC.TEXT_2 if not r else TC.ACCENT_5, 0.5, f"ov_{name}Line{r + 1}")
    return True


# ------------------------------------------------------------------ how much of its place a panel uses
def blank(part, w: float, h: float, alone: bool) -> float:
    """The area of a w x h place a panel of words leaves blank beside its lines (inches squared): a page-wide row of
    short lines counted as full, so three words at the left of an empty page won over the columns asked for."""
    if part.get("type") not in ("text", "callout", "quote") or w < 0.6 * (R.RIGHT - R.LEFT) or across_plan(part, w):
        return 0.0
    from .parts import GAP, _text_blocks
    bl = _text_blocks(part)
    used = max((R._need_w(b["text"], b["size"], bool(b.get("bold"))) + (0.2 if b.get("bullet") else 0) for b in bl), default=w)
    return (1 - used / w) * w * (h + GAP) if len(bl) > 1 and used < ACROSS_SHORT * w else 0.0      # the gap under it is as blank


# ------------------------------------------------------------------ a dashboard's rows and figures
def level_grid(cols, H: float, top: float, need, gap: float, stretch: float) -> list | None:
    """Two columns of two panels, [[(j, box, part), (j, box, part)], ...]: the same boxes with each row on one line,
    or None when the rows do not fit so."""
    if len(cols) != 2 or any(len(c) != 2 for c in cols):
        return None
    rows = [max(need(c[r]) for c in cols) for r in (0, 1)]
    spare = H - sum(rows) - gap
    if spare < -0.01:
        return None
    if all(c[r][2].get("type") not in ("text", "callout", "quote") for c in cols for r in (0, 1)):
        rows = [r + spare / 2 for r in rows]              # exhibits and figures take the room
        if max(rows) - min(rows) < 0.6 and max(rows) <= (H - gap) / 2 + 0.3:
            rows = [(H - gap) / 2] * 2
        if any(need(c[r]) > rows[r] + 0.01 for c in cols for r in (0, 1)):
            return None
    else:
        wider = min(max(0.0, spare), stretch)
        gap += wider
        if any(c[1][2].get("type") not in ("text", "callout", "quote") for c in cols):
            rows[1] += max(0.0, spare - wider)            # figures or an exhibit in the last row run down to the foot
    at = [top, top + rows[0] + gap]
    return [(c[r][0], (c[r][1][0], at[r], c[r][1][2], rows[r]), c[r][2]) for c in cols for r in (0, 1)]


def one_figure_size(placed, look):
    """The figures of two or more panels of figures on one page are one size: 48 pt beside 54 read as a mistake."""
    from .parts import _overhead, _stat_items, _visual_stats, stats_plan
    ks = [k for k, (_j, _b, p) in enumerate(placed) if p.get("type") == "stats" and not _visual_stats(p) and _stat_items(p)]
    if len(ks) < 2:
        return placed
    took = {}
    for k in ks:
        _j, b, p = placed[k]
        took[k] = stats_plan(_stat_items(p), b[2], False, b[3] - _overhead(p, b[2], look)[0], up=int(p.get("_bump") or 0))["vsize"]
    low, out = min(took.values()), list(placed)
    if max(took.values()) > low:
        for k in ks:
            j, b, p = out[k]
            out[k] = (j, b, dict(p, _figure_max=low))
    return out
