"""The last word on where the space of a page goes: rows closed up, then opened to the foot of the body (docs: spacing.md).

Each layout sizes its own blocks, and the room its words leave ended up in one place: a takeaway an inch under its table,
or a third of the page blank under a short list. This pass reads the drawn page as rows (everything that shares a height
is one row), brings loose rows together and then shares the room that is left: exhibits, tables and panels grow taller,
words go up in size as one set, and the gaps between rows open evenly, never past SP.GAP_MAX. Widths, order and words stay.
"""
from __future__ import annotations

import copy
import re

from pptx.util import Emu, Inches, Pt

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


def _on(sl) -> None:
    """Text on this page is measured in the page's own theme fonts. They were the last settled deck's, or Calibri: on a
    client's template with a wider face a box was cut to one line and its second line ran out of it."""
    from . import measure_pptx as MP
    got = {"slide": sl, "theme": {}, "pres": None}
    try:
        prs = sl.part.package.presentation_part
        got.update(theme=MP._theme(sl.slide_layout), pres=prs._element)
    except Exception:  # noqa: BLE001, S110 - a page without a readable theme: the Office default, as before
        pass
    ST._CTX.update(got)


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
    _on(sl)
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


ROW_AIR = 0.24          # inches a table's row may be taller than its words: past 0.25 it reads as stretched (P20)


def _row_caps(sh) -> list[float]:
    """The most each row of a table opens to, never less than it is: its words and ROW_AIR; the heads stay as they are."""
    from .common import font_file, wrap_lines
    f = font_file("Arial", False, False, (("Arial", "Liberation Sans"),))[0]      # as the check reads it
    cw, out = [_in(c.width) for c in sh.table.columns], []
    for k, row in enumerate(sh.table.rows):
        need = 0.0
        for w, cell in zip(cw, row.cells):
            z = next((r.font.size.pt for p in cell.text_frame.paragraphs for r in p.runs if r.font.size), 12)
            text = cell.text_frame.text
            need = max(need, (wrap_lines(text, max(0.3, w - 0.12), z, f, 0.97) if text.strip() else 1) * z * 1.15 / 72 + 0.045)
        out.append(max(_in(row.height), need + ROW_AIR if k else 0.0))
    return out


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
                rows, caps = list(sh.table.rows), _row_caps(sh)
                more = sum(caps) - (it.b - it.a)
                if more > 0.01 and y1 - y0 <= sum(caps) + 0.01:
                    for r, c in zip(rows, caps):
                        r.height = Inches(_in(r.height) + (c - _in(r.height)) * (y1 - y0 - it.b + it.a) / more)
                    sh.height = Inches(y1 - y0)
                    continue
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
    if any((i.sh.name or "").startswith("ov_Road") for i in inside):
        return 1.0                                         # a phase's arrow made higher has a longer point, and its date wrapped
    lim = 1.0
    for i in inside:
        if i.kind == "table":
            n = max(1, len(i.sh.table.rows))
            lim = max(lim, min(GROW, TABLE_ROW * n / max(0.1, i.b - i.a), sum(_row_caps(i.sh)) / max(0.1, i.b - i.a)))
        elif i.kind in ("chart", "panel") and i.h > 0.45:
            lim = max(lim, GROW)
        elif i.kind == "line" and i.h > 0.5:
            lim = max(lim, 1.3)
    if any(i.kind == "table" for i in inside):
        lim = min(lim, max(max(1.0, min(GROW, TABLE_ROW * max(1, len(i.sh.table.rows)) / max(0.1, i.b - i.a),
                                        sum(_row_caps(i.sh)) / max(0.1, i.b - i.a))) for i in inside if i.kind == "table"))
    return lim


def _tallest(p, default: float = 12.0) -> float:
    return max((r.font.size.pt for r in p.runs if r.font.size), default=default)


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
    from . import libcheck as LK
    lib = any(_LIB_CARD.match(i.sh.name or "") for i in texts)
    most = max(LK.scale()["words"], *was) if lib else TEXT_MAX       # a library page stays inside the scale it is judged by
    spc = [(p, p.line_spacing) for i in texts for p in i.sh.text_frame.paragraphs if hasattr(p.line_spacing, "pt")]
    ls, lead = [s.pt for _p, s in spc], [_tallest(p) for p, _s in spc]
    base = {id(i): _need(i.sh) for i in texts}
    wide = [t for t in _texts(sl) if (SP._chars_per_line(t) or 0) >= SP.MEASURE_MIN]
    for k in SIZES:
        new = [_scaled(z * k) for z in was]
        if max(new) > most + 0.5 or new == was:
            continue
        for (_i, r), z in zip(runs, new):
            r.font.size = Pt(z)
        for (p, _s), z, was_z in zip(spc, ls, lead):       # the lines open with their own type: words that stay at 20 pt
            p.line_spacing = Pt(round(z * _tallest(p, was_z) / was_z, 1))      # keep the pitch they had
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


_HEAD_MARK = re.compile(r"^(ov_)?Heading(Mark|Rule)\d")


def _level(items) -> None:
    """Heads that miss one line by a hair stand on it: 3.85 and 3.88 in, each set by the words above it."""
    tops: list[list] = []
    for i in sorted((i for i in items if re.match(r"^(ov_)?(Heading(Mark|Rule)?|Text)\d", i.sh.name or "")), key=lambda i: i.y):
        kin = re.sub(r"\d+$", "", i.sh.name)
        row = next((r for r in tops if r[0] == kin and 0.0 < abs(i.y - r[1]) < 0.06), None)
        if row:
            i.sh.top = Emu(int(row[1] * ST.EMU))
        else:
            tops.append([kin, i.y])


def _names_row(items, a, b) -> bool:
    """On a library page: a row of names in bold with the words of each right under it. They opened to three quarters of
    an inch, and each name stood nearer to nothing than to its own words."""
    up = [i for i in items if i.kind == "text" and a[0] - 0.02 <= i.a and i.b <= a[1] + 0.02]
    if not up or not all(_LIB_CARD.match(i.sh.name or "") and len(i.sh.text_frame.text.split()) <= 6
                         and ST._para_style(i.sh, i.sh.text_frame.paragraphs[0])[2] for i in up):
        return False
    low = [i for i in items if i.kind == "text" and b[0] - 0.02 <= i.a and i.b <= b[1] + 0.02]
    return all(any(abs(i.x - j.x) < 0.1 for j in low) for i in up)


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
    heads = [i.b for i in items if _HEAD_MARK.match(i.sh.name or "")]
    tied = [any(a[1] - 0.05 <= h <= b[0] for h in heads) or _names_row(items, a, b) for a, b in zip(rows, rows[1:])]     # words under their head
    if room > 0.05 and gaps:                               # then the gaps, evenly, each up to the widest that still ties
        open_ = [max(0.0, (0.3 if t or g <= 0.12 else SP.GAP_MAX - 0.12) - g) for g, t in zip(gaps, tied)]
        take = min(1.0, room / sum(open_)) if sum(open_) > 0.01 else 0.0
        gaps = [g + o * take for g, o in zip(gaps, open_)]
        room = foot - start - sum(heights) - sum(gaps)
    if room > 0.05:                                        # what no row can use goes above and below the page's block
        under = max(0.0, SP.FILL_GAP * 5.57 - 0.03 - (7.02 - foot))      # as much under it as S1 allows, measured as the
        lone = len(rows) == 1 and any(i.kind == "table" for i in items)
        if lone:                                           # a table on its own: a little more of the room over it than under
            start += room * 0.6
        elif room > under:                                 # audit does (the body runs from 1.45 to 7.02 in). What fits there
            start += min(room - under, max(1.1, room / 2))     # stays there, so every page starts as near one line as it can:
        # a block an inch lower than the page before it read as one that had slipped (the owner's water deck)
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
    return [f for f in SP.audit_slide(sl) if f["code"] != "S16_last"]     # last lines are set when the deck's sizes are (finish)


def _keep(sl):
    tree = sl.shapes._spTree
    return [copy.deepcopy(e) for e in tree]


def _back(sl, kept) -> None:
    tree = sl.shapes._spTree
    for e in list(tree):
        tree.remove(e)
    for e in kept:
        tree.append(copy.deepcopy(e))


def _time_page(sl, top: float) -> bool:
    """A timeline on a page of its own: it is composed for the whole body where it is drawn (timepage.py), marks, names
    and lines together. Opened up afterwards, its heading slid down the page as the dates became fewer."""
    names = [sh.name or "" for sh in sl.shapes if not sh.is_placeholder and sh.top is not None and _in(sh.top) >= top - 0.14
             and not _CHROME.match(sh.name or "")]
    return any(v.startswith("ov_RoadMark") for v in names) and all(re.match(r"(ov_)?(Road|Heading|Icon|Card|Source|Tab)", v) for v in names)


def respace(sl, top: float, bottom: float) -> bool:
    """Compose the drawn body of a slide between `top` and `bottom`; returns whether anything moved. Each way of using
    the room is drawn and audited (spacing.audit_slide) and the page keeps the first one without a fault, or the one
    with the fewest."""
    if _time_page(sl, top):
        return False
    _level(_items(sl, top))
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


_NUMBERED = re.compile(r"^(role_numeral_|[A-Z][A-Za-z]*?)(\d+)$")


def _abreast(items) -> list[list]:
    """The cells of each numbered row (Action2, Detail2, When2) that stand side by side with their words centred."""
    rows: dict = {}
    for i in items:
        m = _NUMBERED.match(i.sh.name or "")
        if m and i.kind == "text" and i.anchor == "ctr":
            rows.setdefault(m.group(2), []).append(i)
    def mid(i):
        return i.y + i.h / 2
    icons = [i for i in items if (i.sh.name or "").startswith("ov_Icon")]
    return [[i.sh for i in (*r, *(c for c in icons if abs(mid(c) - mid(r[0])) < 0.06))] for r in rows.values() if len(r) > 1
            and max(map(mid, r)) - min(map(mid, r)) < 0.06
            and all(a.x + a.w <= b.x + 0.05 for a, b in zip(sorted(r, key=lambda i: i.x), sorted(r, key=lambda i: i.x)[1:]))]


def _compose(sl, top: float, bottom: float, larger: bool) -> bool:
    if any((sh.name or "").startswith(("ov_GTopRule", "ov_StatementPanel")) for sh in sl.shapes):
        return False                                       # a plan's rows are one height: stretched by their words they
                                                           # are not; a statement panel runs beside the rows, not among them
    items = _items(sl, top)
    rows = _rows(items)
    body, used = bottom - top, sum(b - a for a, b in rows)
    abreast = _abreast(items) if larger else []
    if larger and not _in_cards(sl) and used < 0.6 * body and _raise_type(sl, items, body - used - 0.3 * len(rows)) > 1.0:
        _make_room(items, rows)
        for row in abreast:                                # a name, its words and its date were centred on one line: they
            a = min(_in(sh.top) for sh in row)             # still are when one of them now takes two lines and the rest one
            mid = (a + max(_in(sh.top) + _in(sh.height) for sh in row)) / 2
            for sh in row:
                sh.top = Inches(mid - _in(sh.height) / 2)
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
            was = _tallest(p)
            for r in p.runs:
                z = r.font.size.pt if r.font.size else 0
                if z != _scaled(z):
                    r.font.size = Pt(_scaled(z))
            if hasattr(p.line_spacing, "pt") and _tallest(p) < was:      # its lines close up with it
                p.line_spacing = Pt(round(p.line_spacing.pt * _tallest(p) / was, 1))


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
        elif len(set(sets)) > 1:                           # one card's heading the size of its words, the others' larger
            for part in (slice(0, 1), slice(1, None)):     # (0.0.52): the headings one size, then the words under them
                runs = [[r for p in sh.text_frame.paragraphs[part] for r in p.runs if r.font.size] for sh in shs]
                if not all(runs) or len({len(sh.text_frame.paragraphs) > 1 for sh in shs}) > 1:
                    continue
                low = min(max(r.font.size.pt for r in rs) for rs in runs)
                for rs in runs:
                    for r in rs:
                        if r.font.size.pt > low:
                            r.font.size = Pt(low)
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
            if i.kind == "fix":                            # a sign centred on the words beside it stays centred on them
                d = next((shift[id(j)] + grow.get(id(j), 0.0) / 2 for j in items if j.kind == "text" and row_of(j) == row_of(i)
                          and abs(j.a + j.b - i.a - i.b) < 0.1 and 0 <= max(j.x - i.x - i.w, i.x - j.x - j.w) < 0.5), d)
            i.sh.top = Inches(i.y + d)
            if g:
                i.sh.height = Inches(i.h + g)


_LIB_CARD = re.compile(r"^ov_Lib\d+_Text")
CARD_PADS = (0.15, 0.2, 0.25, 0.3)     # inches from a card's edge to its words
CARD_FILL = 0.51       # share of a card its words take, at least
ARROW_POINT = 0.25     # depth of an arrow's point as a share of its height, when its name is set large
HEAD_MAX = 1.49        # inches an arrow or head over a card may grow to


def _size_of(sh) -> float:
    return SP._run_size(sh) or 0.0


def _arrow(sh) -> bool:
    return sh.shape_type == 1 and str(sh.auto_shape_type).split(" ")[0] in ("CHEVRON", "PENTAGON") and len(sh.adjustments) > 0


def _name_fits(h, z: float, tall: float) -> bool:
    """A head's words at z points in its shape: an arrow holds them between its points, and no word is broken."""
    text = h.text_frame.text
    w = _in(h.width) - 2 * ARROW_POINT * tall - 0.1 if _arrow(h) else _in(h.width) * (0.9 if "RECT" in str(getattr(h, "auto_shape_type", "RECT")) else 0.5)
    font = ST._font(h)
    if max((ST.text_width_in(x, z, font) for x in text.split()), default=0) > w:
        return False
    lines, cur = 1, ""
    for x in text.split():
        cur, lines = (f"{cur} {x}".strip(), lines) if ST.text_width_in(f"{cur} {x}".strip(), z, font) <= w else (x, lines + 1)
    return lines <= 2 and lines * z * 1.2 / 72 <= 0.8 * tall


def _in_cards(sl) -> bool:
    """A library page whose words stand in filled boxes: the boxes are theirs, larger type would run over them."""
    solid = [sh for sh in sl.shapes if not sh.is_placeholder and _visible_fill(sh) and _in(sh.height) > 0.3]
    return any(o.left <= sh.left + 9144 and o.left + o.width >= sh.left + sh.width - 9144 and o.top <= sh.top + 9144
               and o.top + o.height >= sh.top + sh.height - 9144
               for sh in sl.shapes if _LIB_CARD.match(sh.name or "") and re.search(r"[^\W\d]", sh.text_frame.text) for o in solid)


def raise_lib(sl) -> None:
    """A library page is drawn in the small type of a page full of words: with few, they go up together to the largest
    size that every one of their boxes holds."""
    from . import libcheck as LK
    _on(sl)
    said = [sh for sh in sl.shapes if _LIB_CARD.match(sh.name or "") and _has_text(sh)]
    small = [sh for sh in said if 0 < _size_of(sh) < 20]
    for sh in said:                                        # a number alone stands in the middle of its arrow
        if _visible_fill(sh) and not re.search(r"[^\W\d]", sh.text_frame.text):
            sh.text_frame._txBody.bodyPr.set("anchor", "ctr")
    top = LK.scale()["words"]                              # the deck's own largest size for words: past it our own check
    names = [sh for sh in small if ST._para_style(sh, sh.text_frame.paragraphs[0])[2]]       # refused the client's page
    for z in (v for v in (20, 16, 14) if v <= top):
        up = [sh for sh in small if _size_of(sh) < z]
        kept = [copy.deepcopy(sh.text_frame._txBody) for sh in up]
        for sh in up:
            for r in (r for p in sh.text_frame.paragraphs for r in p.runs):
                r.font.size = Pt(z)
        if all(_need(sh) <= 0.9 * _in(sh.height) and _unbroken(sh, z) for sh in up):
            break
        for sh, body in zip(up, kept):
            sh._element.replace(sh.text_frame._txBody, body)
    low = min((_size_of(sh) for sh in names), default=0)
    for sh in said if low else ():                         # words never stand larger than the name over them
        if sh not in names and len(sh.text_frame.text.split()) >= 4 and _size_of(sh) > low:
            for r in (r for p in sh.text_frame.paragraphs for r in p.runs):
                r.font.size = Pt(low)


def _unbroken(sh, z: float) -> bool:
    w = _in(sh.width) * (0.5 if sh.shape_type == 1 and "RECT" not in str(sh.auto_shape_type) else 0.9)
    return max((ST.text_width_in(x, z, ST._font(sh)) for x in sh.text_frame.text.split()), default=0) <= w


def fit_cards(sl, top: float, bottom: float) -> bool:
    """A library page's row of cards is drawn for more words than a slide may bring: tall boxes with two lines in them.
    The cards take the width of the arrow or head over them, larger type, and the height their words need; the set
    then sits in the middle of the body."""
    _on(sl)
    lib = [sh for sh in sl.shapes if (sh.name or "").startswith("ov_Lib") and sh.top is not None]
    cards = [sh for sh in lib if _LIB_CARD.match(sh.name) and re.search(r"[^\W\d]", sh.text_frame.text)
             and _visible_fill(sh) and _in(sh.height) >= SP.HOLLOW_MIN]      # an arrow with a number in it is no card
    if len(cards) < 2 or max(_in(c.top) for c in cards) - min(_in(c.top) for c in cards) > 0.05:
        return False
    if all(_need(c) >= SP.HOLLOW * _in(c.height) for c in cards):
        return False
    over = [sh for sh in lib if sh not in cards]
    y0 = _in(cards[0].top)
    if any(_in(sh.top) + _in(sh.height) > y0 + 0.05 for sh in over):
        return False                                        # something beside or under the cards: not a plain row
    heads = []
    for c in cards:
        near = [h for h in over if abs(_in(h.left) - _in(c.left)) < 0.1 and _in(h.width) >= _in(c.width) - 0.05]
        heads.append(max(near, key=lambda h: _in(h.top), default=None))
    if all(heads):
        for c, h in zip(cards, heads):
            c.left, c.width = h.left, h.width
    set_top = min([_in(h.top) for h in over] + [y0])
    above, plain = y0 - set_top, bool(over) and all(heads) and len(over) == len(heads)
    high = max((_in(h.height) for h in heads if h is not None), default=0.0)
    tops = max(high, HEAD_MAX) if plain else high           # an arrow or head may grow with the type under it
    room = bottom - top - above - (tops - high)

    def dress(z, pad):
        for c in cards:
            tf = c.text_frame
            tf.margin_top = tf.margin_bottom = tf.margin_left = tf.margin_right = Emu(int(pad * ST.EMU))
            tf._txBody.bodyPr.set("anchor", "t")
            for r in (r for p in tf.paragraphs for r in p.runs):
                r.font.size = Pt(z)
        need = [_need(c) for c in cards]
        return max(need), min(need) - 2 * pad

    def named(z) -> bool:                                   # the names over the cards fit at this size too
        return plain and all(max(_size_of(h), z) == _size_of(h) or _name_fits(h, z, tops) for h in heads)
    ways = []
    for z in (28, 20, 16, 14):
        if z > 20 and not named(z):
            continue
        for pad in CARD_PADS:
            need, words = dress(z, pad)
            if need <= room and words >= CARD_FILL * need:
                ways.append((min(room, max(need, words / CARD_FILL)) >= 0.45 * room, z, need, pad))
        if ways:
            break                                           # the largest type that fits, then the roomiest margins
    if not ways:
        ways = [(False, 14, 0.0, CARD_PADS[0])]
    _full, z, _n, pad = max(ways)
    need, words = dress(z, pad)
    tall = max(need, min(words / CARD_FILL, room))
    if plain:
        above += tops - high
        for h in heads:
            h.height = Emu(int(_in(h.height) * tops / high * ST.EMU))
            if _size_of(h) < z and _name_fits(h, z, tops):
                if _arrow(h):
                    h.adjustments[0] = min(h.adjustments[0], ARROW_POINT)
                    h.text_frame.margin_left = h.text_frame.margin_right = Emu(int(0.05 * ST.EMU))
                for r in (r for p in h.text_frame.paragraphs for r in p.runs):
                    r.font.size = Pt(z)
    shift = top + max(0.0, bottom - top - above - tall) / 2 - set_top
    for sh in over:
        sh.top = Emu(int((_in(sh.top) + shift) * ST.EMU))
    for c in cards:
        c.top, c.height = Emu(int((set_top + above + shift) * ST.EMU)), Emu(int(tall * ST.EMU))
    return True


def finish(path: str) -> int:
    """After the deck's type scale is settled: even type on each page. Returns the number of pages changed."""
    from pptx import Presentation
    prs = Presentation(path)
    sizes = {SP._run_size(sh) for sl in prs.slides for sh in sl.shapes if _has_text(sh)} - {None}
    k = sum(even_type(sl, sizes) for i, sl in enumerate(prs.slides) if i)
    from .last_line import settle as last_lines
    k += sum(last_lines(sl) for sl in prs.slides)          # no block ends on one short word (spacing S16)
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
        fitted = fit_cards(sl, top, bottom)
        even_type(sl, range(10, 40))                       # to the largest size allowed: the deck's scale comes later
        if not fitted:
            raise_lib(sl)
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
