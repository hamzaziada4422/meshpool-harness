"""The page that carries a decision: its title says what to do and why, two or three numbered exhibits prove it, and the
conditions, the price or the worst case stand beside them.

    {"archetype": "decision", "title", "exhibits": [exhibits.py], "side": [{"head", "points": [], "terms": [[label, value]]}],
     "source": {"text"}, "first": the number of the page's first exhibit}

    a_decision(ctx, s, sl, n)     the drawing, registered in render.ARCHETYPES
    too_long(page, rtl)           what does not fit, in words for the writer, measured as it is drawn
"""
from __future__ import annotations

import contextlib
import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Inches, Pt

from . import amount as A, exhibits as X

SIDE = 7                       # of the grid's 24 columns, for the words beside the exhibits; one column of air with a hairline in it
SIZES = (14, 13, 12)           # the words beside the exhibits: the largest that fits, never under 12
HEAD = 14
UNIT = 12
CELL = 12
GAP = 0.24                     # between one exhibit and the next

def _rtl(s) -> bool:
    from .common import is_rtl
    return is_rtl(X.text(s.get("title")))


def _sure(text: str, w: float, bold: bool = False) -> float:
    """The width words may count on. Joined letters come out wider than their measure where Arial's own are not installed."""
    from . import render as R
    return w * (0.84 if bold else 0.92) if R._arabic(text) else w


def _need(blocks: list[dict], w: float, safety: float = 0.98) -> float:
    """render._need, with room for Arabic letters."""
    from . import render as R
    return R._need(blocks, min([_sure(b["text"], w, b.get("bold")) for b in blocks] or [w]), safety)


def unit_line(ex: dict) -> str:
    """The line under an exhibit's head: what is measured, and what our own drawing has to say, in the page's language."""
    ex = X.settle(ex)
    lang, out = ex.get("lang") or "", [ex.get("unit") or ""]
    if ex["kind"] in ("bridge", "support") and X.cut_axis(ex):
        out.append(A.word("zero", lang))
    h = ex.get("hurdle")
    if ex["kind"] == "grid" and h not in (None, ""):
        v = h.get("value") if isinstance(h, dict) else h
        said = X.text(f"{h.get('label', '') if isinstance(h, dict) else ''} {X.show(ex, v) if isinstance(v, (int, float)) else X.text(v)}")
        out.append(A.word("above" if X._below(ex) else "below", lang, said))
    out = [t for t in out if t]
    return ("\u060c " if lang == "ar" else ", ").join(out)


def wide(ex: dict) -> bool:
    """Does the exhibit need the full width?"""
    k = ex["kind"]
    if k == "path":
        return len(ex.get("rows") or []) > 6
    if k == "bridge":
        return len(ex.get("steps") or []) > 4
    if k == "table":
        return len(ex.get("columns") or []) > 3
    if k == "flow":
        return len(ex.get("parties") or []) > 3
    return k == "grid" and len((ex.get("across") or {}).get("labels") or []) > 5


def places(exs: list[dict], x: float, y: float, w: float, h: float) -> list[tuple[float, float, float, float]]:
    """Where each exhibit stands, in their order: side by side, or a wide one over or under two others. A row is as tall as what
    stands in it needs; charts take the room that is left."""
    from . import render as R
    half = (w - R.GUT) / 2                                 # both halves end on the grid
    if len(exs) == 1:
        rows = [[0]]
    elif len(exs) == 2:
        rows = [[0], [1]] if any(wide(e) for e in exs) else [[0, 1]]
    else:
        rows = [[0, 1], [2]] if wide(exs[2]) and not wide(exs[0]) else [[0], [1, 2]]
    room = h - GAP * (len(rows) - 1)
    least = [max(_least(exs[i], w if len(r) == 1 else half) for i in r) for r in rows]
    more = [any(exs[i]["kind"] in X.CHARTS and exs[i]["kind"] != "peers" for i in r) + 0.15 for r in rows]
    spare = room - sum(least)
    # rows of charts are as tall as each other where they can be; one that needs more gets it
    tall = [t * room / sum(least) for t in least] if spare < 0 else [t + spare * m / sum(more) for t, m in zip(least, more)]
    if spare >= 0 and len(rows) == 2 and min(more) > 1:
        tall = [max(least[0], room - max(least[1], room / 2)), 0]
        tall[1] = room - tall[0]
    out: dict = {}
    at = y
    for r, t in zip(rows, tall):
        for j, i in enumerate(r):
            out[i] = (x, at, w, t) if len(r) == 1 else (x + (w - half) * j, at, half, t)
        at += t + GAP
    return [out[i] for i in range(len(exs))]


def order(exs: list[dict]) -> list[dict]:
    """The one that needs the width comes first or last, so the two others stand side by side."""
    if len(exs) == 3 and wide(exs[1]) and not wide(exs[0]):
        return [exs[1], exs[0], exs[2]]
    return exs


def _points(part: dict) -> list:
    """What a part of the side column says. A slide keeps it as "lines": "points" is another thing to the renderer."""
    return part.get("points") or part.get("lines") or []


def _side_blocks(side: list[dict], size: float) -> list[dict]:
    out = []
    for i, part in enumerate(side):
        if part.get("head"):
            out.append({"text": X.text(part["head"]), "size": max(HEAD, size), "bold": True, "numbers": False, "space_before": 13 if i else 0})
        for p in _points(part) or []:
            out.append({"text": X.text(p), "size": size, "bullet": True, "space_before": 4, "accent": False})
    return out


_FIGURE = re.compile(r"^[^\w\s]*\s?[^\W\d]{0,3}\s?[-\u2212(]?\d[\d,.\u066b\u066c]*\)?\s?(?:%|\u066a|x|\u00d7|bps?|bn|m|k)?$")


def _row_h(cells: list[str], widths: list[float], size: float, bold: bool = False) -> float:
    from . import render as R
    from .common import wrap_lines
    f = R._font("body", bold)
    lines = max(wrap_lines(re.sub(r"\*\*", "", c), max(0.3, _sure(c, w - 0.16, bold)), size, f, 0.94) for c, w in zip(cells, widths))
    return lines * size * R._line_factor(f) / 72 + 0.1


def _term_w(terms, w: float, size: float) -> list[float]:
    from . import render as R
    v = max(R._need_w(X.text(t[1]), size, True) for t in terms) * 1.08
    v = min(max(v + 0.22, 0.3 * w), 0.62 * w)
    return [w - v, v]


def _side_parts(side, size, w) -> list[tuple[str, object, float]]:
    """The column cut into text and small tables of terms, with the height of each. Parts of words that follow each other are one text,
    so the space between them holds however the lines fall."""
    out: list = []
    words: list = []

    def put():
        if words:
            out.append(("words", list(words), _need(words, w, 0.94)))
            words.clear()
    for part in side:
        terms = [[X.text(a) for a in t] for t in part.get("terms") or [] if isinstance(t, (list, tuple)) and len(t) == 2]
        new = _side_blocks([dict(part, points=[] if terms else _points(part), lines=[])], size)
        if new and words:
            new[0]["space_before"] = 13
        words += new
        if terms:
            put()
            wd = _term_w(terms, w, min(size, 13))
            out += [("terms", terms, sum(_row_h(t, wd, min(size, 13), True) for t in terms)), ("air", None, 0.2)]
            words += _side_blocks([{"points": _points(part)}], size)
    put()
    return out[:-1] if out and out[-1][0] == "air" else out


def _table(sl, rows: list[list[str]], x, y, widths, size, name, heads=True, mark=(), shade=(), boxed=None, tall=None, right=True):
    """A plain table: hairlines between rows, figures to the right, the head row over a stronger line."""
    from . import render as R
    hs = [_row_h(r, widths, size, heads and i == 0) for i, r in enumerate(rows)]
    if tall and tall > sum(hs):
        more = min((tall - sum(hs)) / len(hs), 0.16)
        hs = [h + more for h in hs]
    gf = sl.shapes.add_table(len(rows), len(widths), Inches(x), Inches(y), Inches(sum(widths)), Inches(sum(hs)))
    gf.name = name
    t = gf.table
    pr = t._tbl.tblPr
    for k in ("firstRow", "bandRow"):
        pr.set(k, "0")
    if heads:
        pr.set("firstRow", "1")
    sid = pr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"      # no style, no grid: the lines are drawn here
    figure = [right and j > 0 and sum(bool(_FIGURE.match(r[j])) for r in rows[1 if heads else 0:]) >= 0.6 * max(1, len(rows) - bool(heads))
              for j in range(len(widths))]
    for j, w in enumerate(widths):
        t.columns[j].width = Inches(w)
    for i, r in enumerate(rows):
        t.rows[i].height = Inches(hs[i])
        head = heads and i == 0
        for j, v in enumerate(r):
            c = t.cell(i, j)
            c.margin_left, c.margin_right = Inches(0.0 if j == 0 and not (mark or shade) else 0.08), Inches(0.08)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.BOTTOM if head else MSO_ANCHOR.MIDDLE
            R._borders(c, bottom=("tx1", 1.0) if head else ("accent5", 0.5))
            fill = "accent2" if i in mark or (i, j) in shade else None
            if fill:
                c.fill.solid()
                c.fill.fore_color.theme_color = TC.ACCENT_2
            else:
                c.fill.background()
            p = c.text_frame.paragraphs[0]
            c.text_frame.word_wrap = True
            p.alignment = PP_ALIGN.RIGHT if figure[j] else PP_ALIGN.LEFT
            bold = head or i in mark or (i, j) == boxed or not heads and j == 1
            R._rich(p, v, size, TC.TEXT_1, bold, numbers=False, accent=False)
    return sum(hs)


def _table_rows(ex: dict) -> tuple[list[list[str]], set, set, tuple | None]:
    """(rows with the heads first, the marked rows, the shaded cells, the base cell) of a table or a grid."""
    if ex["kind"] == "table":
        rows = [[X.text(c) for c in ex["columns"]]] + [[X.cell(c, ex.get("lang") or "") for c in r] for r in ex["rows"]]
        want = ex.get("mark")
        hit = {i for i, r in enumerate(rows) if i and (want == i or X.text(want).lower() == r[0].lower() and want)}
        return rows, hit, set(), None
    ex = X.settle(ex)
    across, down = ex["across"], ex["down"]
    name = f"{X.text(down.get('name'))} \\ {X.text(across.get('name'))}".strip(" \\")
    rows = [[name] + [X.cell(c, ex.get("lang") or "") for c in across["labels"]]]
    rows += [[X.cell(lab, ex.get("lang") or "")] + ["" if v is None else X.show(ex, v) for v in vals] for lab, vals in zip(down["labels"], ex["cells"])]
    h = ex.get("hurdle")
    lim = h.get("value") if isinstance(h, dict) else h
    shade = {(i + 1, j + 1) for i, r in enumerate(ex["cells"]) for j, v in enumerate(r) if None not in (lim, v) and (v > lim if X._below(ex) else v < lim)}
    base = ex.get("base")
    boxed = (base[0] + 1, base[1] + 1) if isinstance(base, (list, tuple)) and len(base) == 2 and all(isinstance(b, int) for b in base) else None
    return rows, set(), shade, boxed


def _words_w(rows, size) -> list[float]:
    """The width under which a column breaks a word."""
    from . import render as R
    return [max(R._need_w(x, size, i == 0) for i, c in enumerate(col) for x in (c.split() or [""])) * 1.04 + 0.2 for col in zip(*rows)]


def _widths(rows, w, size) -> list[float]:
    """Each column as wide as its longest cell while there is room; the longest share what is left, and none breaks a word."""
    from . import render as R
    cols = list(zip(*rows))
    pad = 0.2
    one = [max(R._need_w(c, size, i == 0) for i, c in enumerate(col)) * 1.04 + pad for col in cols]
    word = _words_w(rows, size)
    if sum(one) <= w:
        return [o + (w - sum(one)) / len(one) * (0.4 if j else 1 + 0.6 * (len(one) - 1)) for j, o in enumerate(one)]
    if sum(word) >= w:
        return [x * w / sum(word) for x in word]
    lo, hi = 0.0, w
    for _ in range(40):
        c = (lo + hi) / 2
        lo, hi = (c, hi) if sum(min(o, max(x, c)) for o, x in zip(one, word)) < w else (lo, c)
    return [min(o, max(x, lo)) for o, x in zip(one, word)]


def _flow(ctx, sl, ex, x, y, w, h, name, rtl=False) -> float:
    """Who pays whom: a line for each party, an arrow for each payment from the one that pays to the one that is paid. rtl: the page is
    turned over after it is drawn (render.apply_rtl). That moves a line and leaves its ends, so its ends are changed here."""
    from . import render as R
    ps = [p for p in ex["parties"] if X.text(p.get("name"))]
    pays = ex["payments"]
    slot = w / len(ps)
    at = {X.text(p["name"]): x + slot * (i + 0.5) for i, p in enumerate(ps)}
    bw = min(slot - 0.12, 1.9)
    role = any(X.text(p.get("role")) for p in ps)
    need = max(R._need([{"text": X.text(p["name"]), "size": 12, "bold": True}] + ([{"text": X.text(p.get("role")), "size": 12}] if role else []), bw - 0.12) for p in ps) + 0.08
    for i, p in enumerate(ps):
        cx = at[X.text(p["name"])]
        ln = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(cx), Inches(y + need), Inches(cx), Inches(y + h))
        ln.name = f"{name} line {i + 1}"
        R._strip_style(ln)
        ln.line.color.theme_color, ln.line.width = TC.ACCENT_5, Pt(1)
    for i, p in enumerate(ps):
        b = R._fill(sl, at[X.text(p["name"])] - bw / 2, y, bw, need, TC.ACCENT_2, f"ov_{name} party {i + 1}")
        R._shape_text(b, [{"text": X.text(p["name"]), "size": 12, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}]
                      + ([{"text": X.text(p["role"]), "size": 12, "numbers": False, "align": PP_ALIGN.CENTER}] if X.text(p.get("role")) else []),
                      ctx, None, (at[X.text(p["name"])] - bw / 2 + 0.06, y + 0.03, bw - 0.12, need - 0.06), MSO_ANCHOR.MIDDLE)
    step = (h - need - 0.04) / len(pays)
    size = 12
    for i, p in enumerate(pays):
        a, b = at[X.text(p["from"])], at[X.text(p["to"])]
        yy = y + need + 0.04 + step * (i + 1) - 0.06
        words = X.text(p["what"])
        lo, hi = min(a, b), max(a, b)
        tw = min(max(R._need_w(words, size) * 1.05 + 0.2, 0.5), w)
        room = hi - lo - 0.16
        lines = 1 if tw <= max(room, w * 0.75) or step < 0.62 else 2
        bw_ = min(tw, max(room, slot * 1.5)) if lines == 2 else tw
        cx = min(max((lo + hi) / 2, x + bw_ / 2), x + w - bw_ / 2)
        th = 0.24 * lines
        tb = R._box(sl, cx - bw_ / 2, yy - th - 0.03, bw_, th, f"ov_{name} words {i + 1}", MSO_ANCHOR.BOTTOM, 0.04)
        tb.fill.solid()
        tb.fill.fore_color.theme_color = TC.BACKGROUND_1
        R._write(tb, [{"text": words, "size": size, "numbers": False, "accent": False, "align": PP_ALIGN.CENTER}], ctx, None)
        a, b = (b, a) if rtl else (a, b)
        ar = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(a), Inches(yy), Inches(b), Inches(yy))
        ar.name = f"{name} payment {i + 1}"
        R._strip_style(ar)
        ar.line.color.theme_color, ar.line.width = TC.ACCENT_1, Pt(1.75)
        lnx = ar._element.find(".//" + qn("a:ln"))
        tail = lnx.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
        lnx.append(tail)
    return h


def _exhibit(ctx, sl, n, ex, no, box, rtl, prov) -> None:
    from . import render as R
    x, y, w, h = box
    said = unit_line(ex)
    blocks = [{"text": f"{no}  {ex['head']}", "size": HEAD, "bold": True, "numbers": False, "accent": False, "prov": prov}]
    head_h = _need(blocks, w)
    R._write(R._box(sl, x, y, w, head_h, f"Exhibit {no} head"), blocks, ctx, n)
    top = y + head_h
    if said:
        u = [{"text": said, "size": UNIT, "numbers": False, "color": TC.ACCENT_6}]
        uh = _need(u, w, 0.94)
        R._write(R._box(sl, x, top, w, uh, f"Exhibit {no} unit"), u, ctx, n)
        top += uh
    top += 0.06
    room = y + h - top
    name = f"Exhibit {no}"
    if ex["kind"] in X.CHARTS:
        look = {"font": None, "size": 12, "rtl": rtl}
        from . import client_frame as C, design as D
        look["bad"] = TC.TEXT_1 if C.same_colour(X.RED) == "accent1" else X.RED       # a client whose own colour is red: bad news is dark there
        page = (C.palette() or {}).get("lt1", "FFFFFF")
        if look["bad"] == X.RED and D.lum(page) < 0.4:
            look["on_bad"] = TC.TEXT_1
        gf = X.chart(sl.shapes, ex, x, top, w, room, look, name)
        gf._element.find(".//" + qn("p:cNvPr")).set("descr", alt(ex))
        for v in X.figures(ex):
            ctx.track(n, X.show(X.settle(ex), v), prov)
    elif ex["kind"] == "flow":
        _flow(ctx, sl, ex, x, top, w, min(room, 0.75 + 0.62 * len(ex["payments"])), name, rtl)
    else:
        rows, mark, shade, boxed = _table_rows(ex)
        _table(sl, rows, x, top, _widths(rows, w, CELL), CELL, name, True, mark, shade, boxed, room)
        for r in rows:
            for c in r:
                ctx.track(n, c, prov)


def alt(ex: dict) -> str:
    """The chart in words, for somebody who does not see it."""
    st = X.settle(ex)
    pts = [p for p in [st["start"], *st["steps"], st["end"]] if p] if st["kind"] == "bridge" else st["rows"]
    said = ", ".join(f"{p['label']} {X.show(st, p['value']) if p.get('value') is not None else A.word('until', st.get('lang') or '', X.show(st, p['low']), X.show(st, p['high']))}" for p in pts)
    return f"{st['head']}. {said}"[:250]


@contextlib.contextmanager
def on_page(template=None, brand=None, theme=None, off: bool = False):
    """The margins and the typeface the deck will be drawn with, for measuring words before anything is drawn: ours, or those of a
    person's own template. What was set before comes back."""
    from . import client_frame as C, render as R
    from .template import theme_spec
    with R._RENDER_LOCK, C.on(template, brand, theme, off=off) as frame:
        before = dict(R.FACE)
        fonts = theme_spec(theme)["fonts"]
        R.FACE.update(head=fonts["major"], body=fonts["minor"])
        try:
            yield frame
        finally:
            R.FACE.update(before)


def _frame(side: bool = True) -> tuple[float, float, float, float, float, float]:
    """(left, top, width of the exhibits, height, left and width of the side column) on the frame in use: ours or a person's template."""
    from . import render as R
    top = R.BODY_Y + 0.06
    bottom = max(R.BODY_B, R.FOOT_RULE_Y - 0.16)
    x, w = R.span24(0, R.COLS - SIDE - 2 if side else R.COLS - 1)
    sx, sw = R.span24(R.COLS - SIDE, R.COLS - 1)
    return x, top, w, bottom - top, sx, sw


def _side_size(side, w, h) -> tuple[float, float]:
    """(the type size of the side column, the height it takes)."""
    for size in SIZES:
        got = sum(p[2] for p in _side_parts(side, size, w))
        if got <= h:
            break
    return size, got


def _least(ex: dict, w: float) -> float:
    """The height under which an exhibit cannot be read, with its head."""
    head = _need([{"text": f"9  {ex['head']}", "size": HEAD, "bold": True}], w)
    said = unit_line(ex)
    head += (_need([{"text": said, "size": UNIT}], w, 0.94) if said else 0) + 0.06
    if ex["kind"] in X.CHARTS:
        return head + (0.27 * len(ex["rows"]) if ex["kind"] == "peers" else 1.35)
    if ex["kind"] == "flow":
        return head + 0.55 + 0.37 * len(ex["payments"])
    rows = _table_rows(ex)[0]
    wd = _widths(rows, w, CELL)
    return head + sum(_row_h(r, wd, CELL, i == 0) for i, r in enumerate(rows))


def _in_columns(side: list[dict], cols: list[tuple], size: float) -> list[tuple] | None:
    """The parts of the words over columns [(x, y, w, h)], in their order and none cut in two: [(column, its parts)], or None when they do not fit."""
    out, left = [], list(side)
    for c in cols:
        mine: list = []
        while left and sum(p[2] for p in _side_parts([*mine, left[0]], size, c[2])) <= c[3]:
            mine.append(left.pop(0))
        out.append((c, mine))
    return None if left else [o for o in out if o[1]]


def _over_a_mark(exs, side) -> tuple | None:
    """A template with a mark of its own in the right margin leaves a narrow page beside it and room over it. The first of two exhibits keeps the
    width. The words begin in the room over the mark and go on beside the second exhibit."""
    from . import client_frame as C
    from . import render as R
    room = (C.NOW.get("frame") or {}).get("beside")
    if not room or _rtl({"title": exs[0]["head"]}) or len(exs) != 2 or wide(exs[1]):
        return None
    x, y, _w, h, _sx, _sw = _frame(False)
    w, right, bw, bh = R.span24(0, R.COLS - 1)[1], room[0], room[2] - room[0], room[3] - y
    half = (w - R.GUT) / 2
    top, low, spare = _least(exs[0], w), _least(exs[1], half), h - GAP
    if bw < 2.2 or bh < 1.2 or top + low > spare:
        return None
    tall = min(max(top, spare * 0.5), spare - low)
    for size in SIZES:
        got = _in_columns(side, [(right, y, bw, bh), (x + w - half, y + tall + GAP, half, spare - tall)], size)
        if got:
            return [(x, y, w, tall), (x, y + tall + GAP, half if len(got) > 1 else w, spare - tall)], got, size
    return None


def arrange(exs: list[dict], side: list[dict]) -> tuple[list[tuple], list[tuple], float, float]:
    """(where each exhibit stands, [(column of words, its parts)], their type size, the height the words take in a column of their own). A short column
    stands beside the first exhibit only and the others take the whole width under both, so no corner of the page is left empty."""
    from . import render as R
    x, y, w, h, sx, sw = _frame(bool(side))
    if not side:
        return places(exs, x, y, w, h), [], 0, 0
    if over := _over_a_mark(exs, side):
        return over[0], over[1], over[2], 0
    size, got = _side_size(side, sw, h)
    under = exs[1:]
    full = sx + sw - x
    if got <= 0.6 * h and (len(exs) == 2 or len(exs) == 3 and not any(wide(e) for e in under)):
        half = full if len(under) == 1 else (full - R.GUT) / 2
        top, low, room = max(_least(exs[0], w), got + 0.05), max(_least(e, half) for e in under), h - GAP
        if top + low <= room:
            tall = min(max(top, room * 0.5), room - low)
            return [(x, y, w, tall), *((x + (full - half) * i, y + tall + GAP, half, room - tall) for i in range(len(under)))], [((sx, y, sw, tall), side)], size, got
    return places(exs, x, y, w, h), [((sx, y, sw, h), side)], size, got


def too_long(page: dict) -> list[str]:
    """What does not fit the page at a size that can be read, for its writer. [] when all of it does."""
    out = []
    side = [p for p in page.get("side") or [] if isinstance(p, dict)]
    exs = order([X.settle(e) for e in page.get("exhibits") or []])
    boxes, cols, _size, got = arrange(exs, side) if exs else ([], [], 0, 0)
    h = cols[0][0][3] if cols else 0
    if got > h:
        words = sum(len(X.text(t).split()) for p in page.get("side") or [] for t in [p.get("head"), *(_points(p) or []), *[" ".join(map(str, t)) for t in p.get("terms") or []]])
        out.append(f"the column beside the exhibits has {words} words and has room for about {int(words * h / got * 0.95)}: say the same in fewer words; "
                   "keep every condition, limit, fee and risk")
    for ex, box in zip(exs, boxes):
        need = _least(ex, box[2])
        if ex["kind"] in X.CHARTS and (long_ := X.long_labels(ex, box[2], 2 if _rtl(page) else 3)):
            out.append(f"the exhibit \"{ex['head'][:60]}\" has labels too long for their place: {', '.join(long_)}. Say each in two or three words")
        if ex["kind"] in ("table", "grid") and sum(_words_w(_table_rows(ex)[0], CELL)) > box[2]:
            out.append(f"the exhibit \"{ex['head'][:60]}\" needs more columns than have room: leave out the one the decision does not turn on")
        if need > box[3] + 0.02:
            what = "shorten its head and keep fewer rows" if ex["kind"] in ("table", "grid", "flow", "peers") else "shorten its head"
            out.append(f"the exhibit \"{ex['head'][:60]}\" needs {need:.1f} in and has {box[3]:.1f}: {what}, or leave one exhibit out")
    return out


def errors(s: dict) -> list[str]:
    """For render.schema_errors: is this a page that can be drawn?"""
    exs = s.get("exhibits")
    if not isinstance(exs, list) or not exs:
        return ["a decision page needs its exhibits"]
    return [f"exhibit {i}: {f}" for i, e in enumerate(exs, 1) for f in X.faults(X.settle(e))[:1] if X.settle(e)["kind"] not in X.KINDS or "needs" in f]


def a_decision(ctx, s, sl, n) -> None:
    from . import render as R
    rtl = _rtl(s)
    R._header(ctx, {k: v for k, v in s.items() if k not in ("_section", "subtitle", "tracker")}, sl, n)
    for t in s.get("traced") or []:                        # where each figure of the page comes from, found when it was written (decide.traced)
        ctx.prov.setdefault(str(n), []).append({"text": str(t[0]), "prov": str(t[1])})
    side = [p for p in s.get("side") or [] if isinstance(p, dict)]
    exs = order([X.settle(e) for e in s["exhibits"]])
    no = int(s.get("first") or 1)
    boxes, cols, size, got = arrange(exs, side)
    for i, (ex, box) in enumerate(zip(exs, boxes)):
        _exhibit(ctx, sl, n, ex, no + i, box, rtl, ex.get("prov") or s.get("title_prov"))
    if got:                                                # one column of its own, with a line before it
        sx, y, _sw, h = cols[0][0]
        mid = (boxes[0][0] + _frame()[2] + sx) / 2
        line = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(mid), Inches(y + 0.03), Inches(mid), Inches(y + h))
        line.name = "Side rule"
        R._strip_style(line)
        line.line.color.theme_color, line.line.width = TC.ACCENT_5, Pt(0.75)
        if got > h + 0.02:
            ctx.miss(n, "the column beside the exhibits", 10)
    k = 0
    for (sx, at, sw, _h), mine in cols:
        for kind, what, tall in _side_parts(mine, size, sw):
            k += 1
            if kind == "words" and what:
                R._write(R._box(sl, sx, at, sw, tall, f"Side {k}"), what, ctx, n)
            elif kind == "terms":
                _table(sl, what, sx, at, _term_w(what, sw, min(size, 13)), min(size, 13), f"Terms {k}", heads=False)
                for t in what:
                    ctx.track(n, t[1], s.get("title_prov"))
            at += tall
