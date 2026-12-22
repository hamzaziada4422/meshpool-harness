"""The last word on where the space of a page goes: rows closed up, then opened to the foot of the body (docs: spacing.md).

Each layout sizes its own blocks, and the room its words leave ended up in one place: a takeaway an inch under its table,
or a third of the page blank under a short list. This pass reads the drawn page as rows (everything that shares a height
is one row), brings loose rows together and then shares the room that is left: exhibits, tables and panels grow taller,
words go up in size as one set, and the gaps between rows open evenly, never past SP.GAP_MAX. Widths, order and words stay.
"""
from __future__ import annotations

import copy

from pptx.util import Inches, Pt

from . import legible as LG
from . import line_labels as LL
from . import settle as ST
from . import spacing as SP
from . import whitespace as WS
from .whitespace import _CHROME, _visible_fill, _visible_line

LOOSE = 0.60          # a gap between rows wider than this closes to GAP_ROW
GAP_ROW = 0.45
FOOT_AIR = 0.12       # inches left between the last row and the foot of the body
GROW = 1.7            # the most a row of panels, tables or drawings may grow
TABLE_ROW = 0.8       # inches: past this a table's rows read as separate lines
SIZES = (1.6, 1.5, 1.4, 1.3, 1.2, 1.1)
TEXT_MAX = 22         # points running text may be raised to; under NUMERAL_PT


def _in(v) -> float:
    return (v or 0) / 914400


def _need(sh) -> float:
    """The height a box needs for its words with its own insets: words that sit under an icon keep the icon's room (the
    box was cut to its words alone, which then slid up over the icon)."""
    bp = sh.text_frame._txBody.bodyPr
    lr, tb = (_in(int(bp.get(a_) or da)) + _in(int(bp.get(b_) or db)) for a_, b_, da, db in
              (("lIns", "rIns", 91440, 91440), ("tIns", "bIns", 45720, 45720)))
    return ST._need_h(sh, max(0.3, 0.95 * (_in(sh.width) - lr) + 0.2)) + max(0.0, tb - 0.1)   # a line that only just
    # fits may break in the real font: measured a little narrower


class _Item:
    __slots__ = ("sh", "kind", "x", "y", "w", "h", "a", "b", "anchor")

    def __init__(self, sh):
        self.sh = sh
        self.x, self.y, self.w, self.h = _in(sh.left), _in(sh.top), _in(sh.width), _in(sh.height)
        self.anchor = "t"
        self.a, self.b = self.y, self.y + self.h
        name = sh.name or ""
        if getattr(sh, "has_table", False) and sh.has_table:
            self.kind = "table"
            self.b = self.y + min(self.h, ST._table_h(sh)) if ST._table_h(sh) else self.b
        elif getattr(sh, "has_chart", False) and sh.has_chart:
            self.kind = "chart"
        elif self.w < 0.03 or self.h < 0.03 or sh.shape_type == 9:
            self.kind = "line"
        elif sh.shape_type in (6, 13, 5) or "Icon" in name or (self.w < 0.8 and self.h < 0.8 and not _has_text(sh)):
            self.kind = "fix"
        elif sh.shape_type == 1 and _round(sh):
            self.kind = "fix"
        elif ST._is_text(sh) and not _visible_fill(sh) and not _visible_line(sh):
            self.kind = "text"
            need = min(self.h, _need(sh)) if _has_text(sh) else 0.0
            self.anchor = sh.text_frame._txBody.bodyPr.get("anchor") or "t"
            self.a = self.y + {"ctr": (self.h - need) / 2, "b": self.h - need}.get(self.anchor, 0.0)
            self.b = self.a + need
            if not need:
                self.kind = "empty"
        elif _visible_fill(sh) or _visible_line(sh):
            self.kind = "panel"
        else:
            self.kind = "empty"


def _has_text(sh) -> bool:
    return bool(getattr(sh, "has_text_frame", False) and sh.has_text_frame and sh.text_frame.text.strip())


def _round(sh) -> bool:
    g = sh._element.find(".//{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
    return g is not None and g.get("prst") in ("ellipse", "pie", "donut", "blockArc", "arc", "chord", "teardrop")


def _items(sl, top) -> list[_Item]:
    ST._CTX["slide"] = sl
    out = []
    for sh in sl.shapes:
        if sh.is_placeholder or _CHROME.match(sh.name or "") or sh.top is None or _in(sh.top) < top - 0.14:
            continue
        out.append(_Item(sh))
    return out


def _rows(items) -> list[list[float]]:
    """[top, foot] of each row of the page: spans of height with anything but a rule in them, merged where they meet."""
    rows: list[list[float]] = []
    for it in sorted((i for i in items if i.kind not in ("line", "empty")), key=lambda i: i.a):
        if rows and it.a <= rows[-1][1] + 0.03:
            rows[-1][1] = max(rows[-1][1], it.b)
        else:
            rows.append([it.a, it.b])
    return rows


def _mapper(old, new):
    """y -> y', straight between the matching edges of the old and new rows, and shifted outside them."""
    pts = [(o, n) for a, b in zip(old, new) for o, n in zip(a, b)]

    def f(y):
        if y <= pts[0][0]:
            return y + pts[0][1] - pts[0][0]
        for (o0, n0), (o1, n1) in zip(pts, pts[1:]):
            if y <= o1:
                return n0 + (n1 - n0) * (y - o0) / (o1 - o0) if o1 > o0 else n1
        return y + pts[-1][1] - pts[-1][0]
    return f


def _place(items, f) -> None:
    for it in items:
        sh = it.sh
        if it.kind == "fix":
            sh.top = Inches(f(it.y + it.h / 2) - it.h / 2)
        elif it.kind == "text":
            a, b = f(it.a), f(it.b)
            h = max(b - a, it.b - it.a)
            sh.top, sh.height = Inches(a + {"ctr": (b - a - h) / 2, "b": b - a - h}.get(it.anchor, 0.0)), Inches(h)
        elif it.kind == "table":
            y0, y1 = f(it.a), f(it.b)
            k = (y1 - y0) / max(0.01, it.b - it.a)
            sh.top = Inches(y0)
            if k > 1.01:
                rows = list(sh.table.rows)
                nat = [max(_in(r.height), (it.b - it.a) / len(rows) * 0.6) for r in rows]
                grow = (y1 - y0) / sum(nat)
                for r, h in zip(rows, nat):
                    r.height = Inches(h * grow)
                sh.height = Inches(y1 - y0)
        else:
            y0, y1 = f(it.y), f(it.y + it.h)
            sh.top, sh.height = Inches(y0), Inches(max(0.0, y1 - y0))


def _overlaid(items, chart) -> bool:
    """Marks drawn over a chart's own plot (a growth arrow, a value label): the chart keeps its height, so they fit it."""
    return any(i is not chart and i.kind != "empty" and i.x >= chart.x - 0.1 and i.x + i.w <= chart.x + chart.w + 0.1
               and i.a > chart.a + 0.02 and i.b < chart.b - 0.02 for i in items)


def _limit(items, row) -> float:
    """How many times its height a row may take."""
    inside = [i for i in items if i.kind != "empty" and i.a >= row[0] - 0.02 and i.b <= row[1] + 0.02]
    if any(i.kind == "chart" and _overlaid(items, i) for i in inside):
        return 1.0
    lim = 1.0
    for i in inside:
        if i.kind == "table":
            n = max(1, len(i.sh.table.rows))
            lim = max(lim, min(GROW, TABLE_ROW * n / max(0.1, i.b - i.a)))
        elif i.kind in ("chart", "panel") and i.h > 0.45:
            lim = max(lim, GROW)
        elif i.kind == "line" and i.h > 0.5:
            lim = max(lim, 1.3)
    if any(i.kind == "table" for i in inside):
        lim = min(lim, max(min(GROW, TABLE_ROW * max(1, len(i.sh.table.rows)) / max(0.1, i.b - i.a)) for i in inside if i.kind == "table"))
    return lim


def _raise_type(sl, items, spare: float) -> float:
    """Set every line of running text on the page larger by one factor, while each still fits its width and the rows it
    grows fit the spare height. Returns the factor used (1.0: nothing changed)."""
    texts = [i for i in items if i.kind == "text" or i.kind == "panel" and _has_text(i.sh)]
    from . import render as R
    runs = [(i, r) for i in texts for p in i.sh.text_frame.paragraphs for r in p.runs
            if r.font.size and SP.FOOT_PT < r.font.size.pt < SP.NUMERAL_PT]
    if not runs or any(i.kind in ("chart", "table") for i in items):
        return 1.0
    was = [r.font.size.pt for _i, r in runs]
    spc = [(p, p.line_spacing) for i in texts for p in i.sh.text_frame.paragraphs if hasattr(p.line_spacing, "pt")]
    ls = [s.pt for _p, s in spc]
    base = {id(i): _need(i.sh) for i in texts}
    wide = [t for t in _texts(sl) if (SP._chars_per_line(t) or 0) >= SP.MEASURE_MIN]
    for k in SIZES:
        new = [_scaled(z * k) for z in was]
        if max(new) > TEXT_MAX + 0.5 or new == was:
            continue
        for (_i, r), z in zip(runs, new):
            r.font.size = Pt(z)
        for (p, _s), z in zip(spc, ls):
            p.line_spacing = Pt(round(z * k, 1))
        ok, more = True, 0.0
        for i in texts:
            inner = i.w - _in(i.sh.text_frame.margin_left) - _in(i.sh.text_frame.margin_right) - 0.04
            z = max((r.font.size.pt for p in i.sh.text_frame.paragraphs for r in p.runs if r.font.size), default=12)
            if any(R._need_w(w, z, True) > inner for w in i.sh.text_frame.text.split()):
                ok = False
            need = _need(i.sh)
            if i.kind == "panel" and need > i.h * 1.3:
                ok = False
            more = max(more, need - (base[id(i)] if i.kind == "text" else i.h))
        ok = ok and all((SP._chars_per_line(t) or 0) >= SP.MEASURE_MIN for t in wide)   # never into a narrow column
        if ok and more * max(1, len(_rows([i for i in items if i in texts]))) <= spare * 0.8:
            return k
    for (_i, r), z in zip(runs, was):
        r.font.size = Pt(z)
    for (p, _s), z in zip(spc, ls):
        p.line_spacing = Pt(z)
    return 1.0


def _spread_rows(items, top, bottom, close=True) -> bool:
    rows = _rows(items)
    if not rows:
        return False
    foot = bottom - FOOT_AIR
    gaps = [b[0] - a[1] for a, b in zip(rows, rows[1:])]
    if close:
        gaps = [GAP_ROW if g > LOOSE else g for g in gaps]
    heights = [b - a for a, b in rows]
    start = min(rows[0][0], top + 0.25)
    room = foot - start - sum(heights) - sum(gaps)
    lims = [_limit(items, r) for r in rows]
    if room > 0.05:
        can = [h * (k - 1) for h, k in zip(heights, lims)]
        take = min(1.0, room / sum(can)) if sum(can) > 0.01 else 0.0
        heights = [h + c * take for h, c in zip(heights, can)]
        room = foot - start - sum(heights) - sum(gaps)
    if room > 0.05 and gaps:                               # then the gaps, evenly, each up to the widest that still ties
        open_ = [max(0.0, SP.GAP_MAX - 0.12 - g) if g > 0.12 else max(0.0, 0.3 - g) for g in gaps]
        take = min(1.0, room / sum(open_)) if sum(open_) > 0.01 else 0.0
        gaps = [g + o * take for g, o in zip(gaps, open_)]
        room = foot - start - sum(heights) - sum(gaps)
    if room > 0.05:                                        # what no row can use goes above and below the page's block
        start += min(max(room * 0.45, room - (SP.FILL_GAP - 0.03) * (bottom - top)), 0.8)
    new, y = [], start
    for h, g in zip(heights, [*gaps, 0.0]):
        new.append([y, y + h])
        y += h + g
    if all(abs(a - c) < 0.02 and abs(b - d) < 0.02 for (a, b), (c, d) in zip(rows, new)):
        return False
    _place(items, _mapper(rows, new))
    return True


def _texts(sl) -> list[dict]:
    from . import whitespace as WS
    return WS.slide_items(sl, WS.gate_settings())["text"]


def findings(sl) -> list[dict]:
    """What the spacing audit says of the drawn slide."""
    return SP.audit_slide(sl)


def _keep(sl):
    tree = sl.shapes._spTree
    return [copy.deepcopy(e) for e in tree]


def _back(sl, kept) -> None:
    tree = sl.shapes._spTree
    for e in list(tree):
        tree.remove(e)
    for e in kept:
        tree.append(copy.deepcopy(e))


def respace(sl, top: float, bottom: float) -> bool:
    """Compose the drawn body of a slide between `top` and `bottom`; returns whether anything moved. Each way of using
    the room is drawn and audited (spacing.audit_slide) and the page keeps the first one without a fault, or the one
    with the fewest."""
    items = _items(sl, top)
    rows = _rows(items)
    if not rows:
        return False
    body = bottom - top
    spare = bottom - rows[-1][1]
    loose = any(b[0] - a[1] > LOOSE for a, b in zip(rows, rows[1:]))
    if spare <= 0.1 * body and not loose and not findings(sl):
        return False
    kept, best = _keep(sl), None
    for larger in (True, False):
        moved = _compose(sl, top, bottom, larger)
        score = len(findings(sl))
        if best is None or score < best[0]:
            best = (score, _keep(sl), moved)
        if not score:
            break
        _back(sl, kept)
    if best[0] > 0 and len(findings(sl)) < best[0]:        # as it was drawn is the better page
        return False
    _back(sl, best[1])
    return best[2]


def _compose(sl, top: float, bottom: float, larger: bool) -> bool:
    if any((sh.name or "").startswith("ov_GTopRule") for sh in sl.shapes):
        return False                                       # a plan's rows are one height: stretched by their words they are not
    items = _items(sl, top)
    rows = _rows(items)
    body, used = bottom - top, sum(b - a for a, b in rows)
    if larger and used < 0.6 * body and _raise_type(sl, items, body - used - 0.3 * len(rows)) > 1.0:
        _make_room(items, rows)
        items = _items(sl, top)
    return _spread_rows(items, top, bottom)


SCALE = (12, 14, 16, 20, 28)       # the sizes words are set in; anything between goes down to the next


def _scaled(z: float) -> float:
    return max(v for v in SCALE if v <= z) if SCALE[0] < z < SCALE[-1] else z


def on_scale(sl) -> None:
    """The page's words in the deck's few sizes from the start. A page fitted at 13, 15, 17 and 18 pt was set down by the
    deck's type scale afterwards, and what had filled its box or matched its table no longer did."""
    def frames():
        for sh in WS._flatten(sl.shapes):
            if sh.is_placeholder or _CHROME.match(sh.name or ""):
                continue
            if getattr(sh, "has_table", False) and sh.has_table:
                yield from (c.text_frame for r in sh.table.rows for c in r.cells)
            elif sh.has_text_frame:
                yield sh.text_frame
    for tf in frames():
        for p in tf.paragraphs:
            for r in p.runs:
                z = r.font.size.pt if r.font.size else 0
                if z != _scaled(z):
                    r.font.size = Pt(_scaled(z))


def even_type(sl, sizes=()) -> bool:
    """Peers in one size and the running text of a page within SP.TYPE_SPREAD points, by setting the larger ones down
    to a size the page already uses: words never get larger here, so nothing that fitted can run over."""
    texts = [t for t in _texts(sl) if SP._run_size(t["sh"]) and SP.FOOT_PT < SP._run_size(t["sh"]) < SP.NUMERAL_PT]
    running = [t for t in texts if len(t["text"].split()) >= 6]
    used = sorted({SP._run_size(t["sh"]) for t in texts} | set(sizes))
    changed = False
    if running:
        cap = min(SP._run_size(t["sh"]) for t in running) + SP.TYPE_SPREAD
        to = max(z for z in used if z <= cap)
        over = {SP._run_size(t["sh"]) for t in running if SP._run_size(t["sh"]) > cap}
        for t in texts:                                    # every text of that size, so a short claim keeps the size of
            if SP._run_size(t["sh"]) in over:              # the longer ones beside it
                _set_down(t["sh"], to)
                changed = True
    peers: dict = {}
    for t in running:
        m = SP._PEER.match(t["sh"].name or "")
        if m:
            peers.setdefault(m.group(1), []).append(t["sh"])
    for shs in peers.values():
        sets = [SP._sizes(sh) for sh in shs]
        if len(set(sets)) > 1 and len({len(z) for z in sets}) == 1:      # the same roles in each, at different sizes
            low = [min(z[k] for z in sets) for k in range(len(sets[0]))]
            for sh, zs in zip(shs, sets):
                for a, b in zip(zs, low):
                    if a > b:
                        _set_down(sh, b, a)
                        changed = True
    return changed


def _set_down(sh, to: float, only: float | None = None) -> None:
    for p in sh.text_frame.paragraphs:
        for r in p.runs:
            if r.font.size and r.font.size.pt > to and (only is None or r.font.size.pt == only):
                r.font.size = Pt(to)


def _make_room(items, rows) -> None:
    """After the type went up: each box takes the height its words now need, and what stands under it moves down."""
    def row_of(i):
        return next((k for k, (a, b) in enumerate(rows) if i.a <= b + 0.02), len(rows))

    grow, shift = {}, {}
    for i in items:
        if i.kind == "text" or i.kind == "panel" and _has_text(i.sh):
            grow[id(i)] = max(0.0, _need(i.sh) - (i.b - i.a))
    order = sorted(items, key=lambda i: i.a)
    for i in order:
        shift[id(i)] = max((shift.get(id(j), 0.0) + grow.get(id(j), 0.0) for j in order
                            if j is not i and j.b <= i.a + 0.02 and j.kind != "empty"
                            and (row_of(j) < row_of(i) or min(i.x + i.w, j.x + j.w) - max(i.x, j.x) > 0.05)), default=0.0)
    for i in items:
        d, g = shift[id(i)], grow.get(id(i), 0.0)
        if i.kind == "text":
            i.sh.top, i.sh.height = Inches(i.a + d), Inches(i.b - i.a + g)
        elif i.kind == "line" and i.h > 0.3 or i.kind == "panel" and not g:
            foot = max((shift[id(j)] + grow.get(id(j), 0.0) for j in items if j.kind == "text" and j.a >= i.y - 0.05
                        and j.b <= i.y + i.h + 0.05), default=d)
            i.sh.top, i.sh.height = Inches(i.y + d), Inches(i.h + max(0.0, foot - d))
        else:
            i.sh.top = Inches(i.y + d)
            if g:
                i.sh.height = Inches(i.h + g)


def finish(path: str) -> int:
    """After the deck's type scale is settled: even type on each page. Returns the number of pages changed."""
    from pptx import Presentation
    prs = Presentation(path)
    sizes = {SP._run_size(sh) for sl in prs.slides for sh in sl.shapes if _has_text(sh)} - {None}
    k = sum(even_type(sl, sizes) for i, sl in enumerate(prs.slides) if i)
    if k:
        prs.save(path)
    return k


# ------------------------------------------------------------------ the next composition
VARIANTS = 1          # other compositions tried for a page that breaks a spacing rule


def _copy(v):
    """Containers copied through, everything else (shapes, the presentation) by reference."""
    if isinstance(v, dict):
        c = copy.copy(v)
        for k in c:
            c[k] = _copy(c[k])
        return c
    if type(v) in (list, set, tuple):
        return type(v)(_copy(x) for x in v)
    return v


def _wipe(sl, first: int) -> None:
    """Everything drawn after the page's first shapes (its title, its section number) goes."""
    for sh in list(sl.shapes)[first:]:
        if not sh.is_placeholder:
            sh._element.getparent().remove(sh._element)


def _drop_unused(sl) -> None:
    """The charts and pictures of the compositions that were not kept leave the file."""
    from lxml import etree
    xml = etree.tostring(sl._element).decode()
    for rid, rel in list(sl.part.rels.items()):
        if rel.reltype.rsplit("/", 1)[-1] in ("chart", "image") and f'"{rid}"' not in xml:
            sl.part.rels.pop(rid)


def best_page(ctx, s: dict, sl, draw, top: float, bottom: float) -> None:
    """Draw a page, settle its space and audit it; when it breaks a spacing rule, draw the next composition its layout
    has (ctx.variant) and keep the one that breaks fewer."""
    from . import render as R

    def compose() -> int:
        draw()
        if R.OPEN_LOOK:
            R._open_page(sl)
        on_scale(sl)
        even_type(sl, range(10, 40))                       # to the largest size allowed: the deck's scale comes later
        respace(sl, top, bottom)
        LL.settle(sl)                                      # value labels off their line, every word readable
        LG.settle(sl)
        return len(findings(sl))
    state, spec, first = _copy(vars(ctx)), _copy(s), len(sl.shapes)
    score = compose()
    for v in range(1, VARIANTS + 1):
        if not score:
            return
        kept, done, said = _keep(sl), _copy(vars(ctx)), _copy(s)
        try:
            _restore(ctx, s, state, spec)
            ctx.variant = v
            _wipe(sl, first)
            new = compose()
        except (KeyError, TypeError, IndexError, ValueError, AttributeError, ZeroDivisionError):
            new = score                                     # the other composition cannot be drawn: the first stands
        if new >= score:
            _back(sl, kept)
            _restore(ctx, s, done, said)
        else:
            score = new
        ctx.variant = 0
        _drop_unused(sl)


def _restore(ctx, s: dict, state: dict, spec: dict) -> None:
    vars(ctx).clear()
    vars(ctx).update(_copy(state))
    s.clear()
    s.update(_copy(spec))
