"""Gantt plan: a label column, a period header, hairline grid rules, one bar per row, milestones as small diamonds.

A grid part (parts.py): native rectangles and diamonds in theme colours, text written into its shapes and fitted by
measurement (labels that do not fit at the floor lose words from their end, noted in the speaker notes and reported
as a content failure). Rows that cannot fit the height at the minimum pitch are left out and noted.

    {"periods": ["Q1 26", ...], "today": period or date, "highlight_label": what the accent bars mean,
     "rows": [{"label", "start", "end", "group", "owner", "after": [labels of the rows it waits for], "highlight",
               "milestones": [{"at", "label"}]}]}

start, end, at and today are a period (its name, or its index from 0) or a calendar date inside the periods: a bar then
starts and ends part way through a period. The rows share the height they are given; workstreams stand in a column of
their own at the left, owners in one beside the task, and a row that waits for another is joined to its bar by a
connector held by both.
"""
from __future__ import annotations

import math
import re

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Pt

from .. import parts as P
from .. import render as R
from .. import timescale as TS
from ..timepage import OWNER, ROOM, TODAY, lang_of
from . import register
from .tree import FLOOR, clean, fit_node, node_blocks

MAX_ROWS = 14
MIN_PERIODS, MAX_PERIODS = 3, 16
MIN_PITCH = 0.26              # a one-line label at the floor: 0.2 in of text and a little air
MAX_PITCH = 1.5
WIDE = 6.5                    # inches: from here workstreams and owners have a column of their own
GRID = TC.ACCENT_5
GRID_PT = 0.5


def _idx(v, periods):
    """Index of a period from an index (0-based) or its label; None when it is neither."""
    if isinstance(v, bool) or v is None:
        return None
    names = [p.casefold() for p in periods]
    if isinstance(v, float) and v == int(v):
        v = int(v)
    if isinstance(v, int):
        if 0 <= v < len(periods):
            return v
        return names.index(str(v)) if str(v) in names else None
    t = clean(v).casefold()
    if t in names:
        return names.index(t)
    return int(t) if t.isdigit() and int(t) < len(periods) else None


def _clock(periods, rows, today=None):
    """The periods as spans of time (timescale.Clock), or None when their names say no time ("Phase A"). The dates of the
    rows are read with them: they name the year of periods without one, and show what "Mar 26" means."""
    names = {p.casefold() for p in periods}
    dates = [today, *(v for r in rows or [] if isinstance(r, dict) for v in (r.get("start"), r.get("end"), *(
        m.get("at") for m in r.get("milestones") or [] if isinstance(m, dict))))]
    got = TS.read_all(periods, [v for v in dates if isinstance(v, str) and clean(v).casefold() not in names])
    if not got:
        return None
    got[:] = [_whole(v) for v in got]
    for k, p in enumerate(got):                            # "Jan, Mar, May" and "5 Jan, 12 Jan": each column runs on to the next
        if got.clock == "cal" and k + 1 < len(got) and got[k + 1].a > p.b:
            got[k] = p._replace(b=got[k + 1].a)
    if len(got) > 1 and got.clock == "cal" and got[-1].unit == "day" and got[-2].b - got[-2].a > 1:
        got[-1] = got[-1]._replace(b=got[-1].a + got[-2].b - got[-2].a)
    return got


def _whole(s):
    """A counted date as all of its time: week 3 is the seven days that end three weeks in."""
    return s._replace(a=s.b - TS.UNIT_DAYS[s.unit]) if s.clock == "count" and s.b == s.a else s


def _when(v, periods, spans, side, after=None, before=None):
    """Where a date falls, counted in periods from the left edge of the first: its start for a "start", its end for an
    "end", its middle for a milestone. None when it is neither a period nor a date inside them. after, before: the time of
    the bar's other end, which settles the year of a date that does not say it."""
    j = _idx(v, periods)
    if j is not None:
        return j + {"start": 0.0, "end": 1.0}.get(side, 0.5)
    if not spans or not isinstance(v, str):
        return None
    s = spans.read(v, after, before)
    if s is None:
        return None
    s = _whole(s)
    at = {"start": s.a, "end": s.b}.get(side, s.mid)
    if side == "start" and s.clock == "count" and at < spans[0].a <= s.b:       # "Month 0" where the plan starts
        at = spans[0].a
    for k, p in enumerate(spans):
        if p.a <= at < p.b or side == "end" and at == p.b:
            return k + (at - p.a) / (p.b - p.a)
    return None


def _ends(r, periods, spans):
    """Where a row's bar starts and ends (_when)."""
    def time(v):
        k = min(int(v), len(spans) - 1)
        return spans[k].a + (v - k) * (spans[k].b - spans[k].a)
    a, b = _when(r.get("start"), periods, spans, "start"), _when(r.get("end"), periods, spans, "end")
    if spans and a is None and b is not None:
        a = _when(r.get("start"), periods, spans, "start", before=time(b))
    elif spans and b is None and a is not None:
        b = _when(r.get("end"), periods, spans, "end", after=time(a))
    return a, b


def _where(periods):
    return f"periods {periods[0]!r} to {periods[-1]!r}, or an index 0 to {len(periods) - 1}, or a date inside them (with its year, when they run over more than one)"


def _gantt_check(p, i) -> list[str]:
    errs = []
    raw = p.get("periods")
    if not isinstance(raw, list) or not MIN_PERIODS <= len(raw) <= MAX_PERIODS:
        errs.append(f"periods: needs {MIN_PERIODS} to {MAX_PERIODS} period labels (got "
                    f"{len(raw) if isinstance(raw, list) else 'none'}); use coarser periods if there are more")
        return errs
    periods = [clean(v) for v in raw]
    if not all(periods):
        errs.append("periods: every period needs a label")
        return errs
    dup = sorted({v for v in periods if periods.count(v) > 1})
    if dup:
        errs.append(f"periods: duplicate label {dup[0]!r}; labels must be unique so that rows can refer to them")
    rows = p.get("rows")
    spans = _clock(periods, rows if isinstance(rows, list) else [], p.get("today"))
    if not isinstance(rows, list) or not rows:
        errs.append("needs 'rows': a list of {label, start, end, group?, owner?, after?, milestones?, highlight?}")
        return errs
    if len(rows) > MAX_ROWS:
        errs.append(f"{len(rows)} rows: at most {MAX_ROWS} fit a plan; merge or drop {len(rows) - MAX_ROWS}")
    for j, r in enumerate(rows):
        if not isinstance(r, dict) or not clean(r.get("label")):
            errs.append(f"rows[{j}]: needs a 'label'")
            continue
        who = f"rows[{j}] ({clean(r['label'])!r})"
        has_bar = r.get("start") is not None or r.get("end") is not None
        ms = r.get("milestones")
        if ms is not None and not isinstance(ms, list):
            errs.append(f"{who}: 'milestones' must be a list of {{at, label}}")
            ms = None
        if not has_bar and not ms:
            errs.append(f"{who}: needs 'start' and 'end', or at least one milestone")
        if has_bar:
            a, b = _ends(r, periods, spans)
            for key, val, got in (("start", r.get("start"), a), ("end", r.get("end"), b)):
                if val is None:
                    errs.append(f"{who}: needs '{key}' (a bar has a start and an end, both inclusive)")
                elif got is None:
                    errs.append(f"{who}: {key} {val!r} is not one of the {_where(periods)}")
            if a is not None and b is not None and b <= a:
                last, first = ((periods[k] if k is not None else str(v)) for k, v in ((_idx(r[c], periods), r[c]) for c in ("end", "start")))
                errs.append(f"{who}: ends in {last!r} before it starts in {first!r}; swap start and end")
        for g, m in enumerate(ms or []):
            if not isinstance(m, dict) or not clean(m.get("label")):
                errs.append(f"{who}.milestones[{g}]: needs 'at' and a short 'label'")
            elif _when(m.get("at"), periods, spans, "at") is None:
                errs.append(f"{who}.milestones[{g}] ({clean(m['label'])!r}): at {m.get('at')!r} is not one of the "
                            f"{_where(periods)}")
        if r.get("group") is not None and not isinstance(r.get("group"), str):
            errs.append(f"{who}: 'group' must be the workstream name as text")
    return errs


def _header_plan(periods, pw, size0):
    """(size, lines, stride): the largest header type at which every period label fits its column in one or two
    lines; else labels on every stride-th period only."""
    for lines in (1, 2):
        for size in dict.fromkeys((size0, FLOOR)):
            ok = all(max([R._need_w(wd, size, True) for wd in lb.split()] or [0]) + 0.06 <= pw
                     and P._lines(lb, pw - 0.06, size, True) <= lines for lb in periods)
            if ok:
                return size, lines, 1
    need = max(R._need_w(lb, FLOOR, True) for lb in periods) + 0.1
    return FLOOR, 1, max(2, math.ceil(need / pw))


def _waits(v) -> list[str]:
    return [clean(x) for x in (v if isinstance(v, list) else [v]) if x is not None and clean(x)]


def _read_rows(part, periods, spans, s, i):
    rows = []
    for r in part.get("rows") or []:
        if not isinstance(r, dict) or not clean(r.get("label")):
            continue
        a, b = _ends(r, periods, spans)
        ms = []
        for m in r.get("milestones") or []:
            at = _when(m.get("at"), periods, spans, "at") if isinstance(m, dict) else None
            if at is None:
                continue
            if b is not None and _idx(m.get("at"), periods) is not None and at < b <= at + 0.5:
                at = b                                     # a period's milestone on a bar that ends in it: what the bar ends with
            ms.append((at, clean(m.get("label"))))
        if (a is None or b is None or b <= a) and not ms:
            continue
        bar = (a, b) if a is not None and b is not None and b > a else None
        dated = bar and _idx(r.get("start"), periods) is None and _idx(r.get("end"), periods) is None
        rows.append({"label": clean(r.get("label")), "bar": bar, "ms": sorted(ms), "hl": bool(r.get("highlight")),
                     "group": clean(r.get("group")) if r.get("group") else "", "owner": clean(r.get("owner")) if r.get("owner") else "",
                     "after": _waits(r.get("after")), "prov": r.get("prov"),
                     "dates": _short_dates(r["start"], r["end"]) if dated else ""})
    return rows


def _loose(lang) -> float:
    """How much wider a line of words may set than it measures: the Arabic face on the page is wider than the one measured."""
    return max(1.03, ROOM[lang][0])


def _short_dates(a, b) -> str:
    """The two dates of a bar in few words: the year is in the heads of the periods."""
    a, b = (re.sub(r"[\s,]+(?:19|20)\d\d$", "", clean(v)) for v in (a, b))
    return f"{a} - {b}" if a.casefold() != b.casefold() else a


def _elbow(sl, a, b, name, turn=0.1, above=False):
    """A connector from bar a down (or up) to bar b, held by both: into the left end of b when that is clear of a's
    middle (and no name stands there: above), else into its nearest side. turn: how far under a the line goes across, so
    that it never runs along the rule between two rows."""
    E = 914400
    ax, bl, bm = (a.left + a.width / 2) / E, b.left / E, (b.left + b.width / 2) / E
    down = b.top >= a.top
    y0 = (a.top + (a.height if down else 0)) / E
    side = bl >= ax + 0.1 and not above
    x1, y1 = (bl, (b.top + b.height / 2) / E) if side else (bm, (b.top + (0 if down else b.height)) / E)
    c = sl.shapes.add_connector(MSO_CONNECTOR.ELBOW, 0, 0, 1, 1)
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color, c.line.width = TC.TEXT_1, Pt(1.0)
    c.begin_connect(a, 2 if down else 0)
    c.end_connect(b, 1 if side else 0 if down else 2)
    geom = c._element.find(".//" + qn("a:prstGeom"))
    geom.set("prst", "bentConnector2" if side else "bentConnector3")
    w, h = abs(x1 - ax), abs(y1 - y0)
    if not side and h > 0:
        av = geom.find(qn("a:avLst"))
        if av is None:
            av = geom.makeelement(qn("a:avLst"), {})
            geom.append(av)
        for old in list(av):
            av.remove(old)
        av.append(av.makeelement(qn("a:gd"), {"name": "adj1", "fmla": f"val {int(100000 * min(0.5, turn / h))}"}))
    xf = c._element.find(".//" + qn("a:xfrm"))             # drawn on its side, then turned: it leaves the bar downwards
    for k in ("flipH", "flipV", "rot"):
        xf.attrib.pop(k, None)
    xf.set("rot", "16200000" if x1 >= ax else "5400000")
    if down == (x1 >= ax):
        xf.set("flipH", "1")
    c.left, c.top, c.width, c.height = (Emu(int(v * E)) for v in ((ax + x1) / 2 - h / 2, (y0 + y1) / 2 - w / 2, h, w))
    ln = c.line._get_or_add_ln()
    for old in ln.findall(qn("a:tailEnd")):
        ln.remove(old)
    tail = ln.makeelement(qn("a:tailEnd"), {"type": "triangle", "w": "med", "len": "med"})
    ln.append(tail)
    return c


def p_gantt(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    periods = [clean(v) for v in part.get("periods") or []][:MAX_PERIODS]
    NP = len(periods)
    spans = _clock(periods, part.get("rows") or [], part.get("today"))
    rows, cut = _read_rows(part, periods, spans, s, i), []
    if len(rows) > MAX_ROWS:
        cut += [r["label"] for r in rows[MAX_ROWS:]]
        rows = rows[:MAX_ROWS]
    lang = lang_of(*(r["label"] for r in rows))
    today = _when(part.get("today"), periods, spans, "at") if part.get("today") not in (None, "") else None
    if today is None and part.get("today") not in (None, ""):
        P._note(s, f"today ({part['today']}) is not marked: it is not inside the periods of the plan")
    key = clean(part.get("highlight_label")) if any(r["hl"] for r in rows) and part.get("highlight_label") else ""
    wide, loose = w >= WIDE, _loose(lang)
    grouped, owned = any(r["group"] for r in rows), any(r["owner"] for r in rows)
    foot = 0.3 if today is not None or key else 0.0

    def lines_of(rs):
        out, g = [], None
        for r in rs:
            if not wide and r["group"] and r["group"] != g:   # narrow: the workstream on a line of its own
                out.append(("group", r))
            g = r["group"] or g
            out.append(("row", r))
        return out
    while len(lines_of(rows)) * MIN_PITCH > h - 0.36 - foot and len(rows) > 1:   # as many rows as fit at the least pitch
        cut.append(rows.pop()["label"])
    if cut:
        R._cut_note(s if s is not None else {}, cut)
        if ctx is not None:
            ctx.miss(n, f"rows of the plan in part {i}", max(3, 2 * len(cut)))
    ls = lines_of(rows)
    L = len(ls)
    rough = (h - 0.4 - foot) / L
    size0 = 16 if wide and rough >= 0.62 and NP <= 12 else 14 if rough >= 0.4 else max(12, R.bump(12, 0.5) - (1 if rough < 0.3 else 0))
    # columns: workstream, task, owner, then the time
    indent = 0.14 if grouped and not wide else 0.0
    cap = (0.27 if grouped or owned else 0.33) * w if wide else 0.35 * w
    sz = size0
    while True:
        nat = max([R._need_w(r["label"], sz, r["hl"]) * loose + indent for r in rows]
                  + [R._need_w(r["group"], sz, True) for r in rows if r["group"] and not wide] + [0.8]) + 0.26
        if nat <= cap or sz <= 12 or sz <= 14 and rough >= 2 * R._pitch(sz) / 72 + 0.1:   # a long name takes two lines
            break                                                                          # before it goes under 12 pt
        sz -= 2
    lw = min(cap, nat)
    gw = ow = 0.0
    if wide and grouped:
        word = max(R._need_w(v, sz, True) for r in rows for v in r["group"].split() or [""]) * ROOM[lang][1]
        gw = max(word + 0.24, min(0.15 * w, max(R._need_w(r["group"], sz, True) for r in rows) * loose + 0.24))
    if wide and owned:
        word = max(R._need_w(v, sz) for r in rows for v in [*r["owner"].split(), OWNER[lang]]) * ROOM[lang][1]
        ow = max(word + 0.2, min(0.14 * w, max(R._need_w(v, sz, v == OWNER[lang]) for r in rows for v in (r["owner"], OWNER[lang])) * loose + 0.2))
    lx, ox = x + gw, x + gw + lw
    x0 = ox + ow
    pw = (x + w - x0) / NP
    hs, hlines, stride = _header_plan(periods, pw, min(14, sz))
    hh = hlines * R._pitch(hs) / 72 + 0.14
    pitch = max(MIN_PITCH, min(MAX_PITCH, (h - hh - foot - 0.02) / L))
    oy = y
    gy0 = oy + hh                                          # the grid starts under the header
    bh = max(0.12, min(0.56, pitch * (0.55 if pitch < 0.7 else 0.48)))
    dd = min(0.42, max(0.17, bh))
    n_ = [0]

    def nm(tag):
        n_[0] += 1
        return f"ov_G{tag}{i}_{n_[0]}"

    def at(v):
        return x0 + v * pw

    def words(text, size, color=TC.TEXT_1, bold=False, align=PP_ALIGN.LEFT):
        return [{"text": text, "size": size, "bold": bold, "numbers": False, "color": color, "align": align}]
    ry = lambda k: gy0 + k * pitch                                                      # noqa: E731
    base = ry(L)
    # the workstreams, behind everything
    if wide and grouped:
        k = 0
        while k < L:
            e = k + 1
            while e < L and ls[e][1]["group"] == ls[k][1]["group"]:
                e += 1
            g = ls[k][1]["group"]
            if g:
                cell = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry(k) + 0.02, gw - 0.08, (e - k) * pitch - 0.04, nm("Group"), fill=TC.BACKGROUND_2)
                P._in_shape(cell, fit_node(ctx, n, s, g, "", gw - 0.2, (e - k) * pitch - 0.06, sz, False, f"group {g!r}", TC.TEXT_2,
                                           TC.TEXT_2, PP_ALIGN.LEFT), ctx, n, (0.07, 0.02, 0.07, 0.02), MSO_ANCHOR.MIDDLE)
            k = e
    for k, (kind, r) in enumerate(ls):
        if kind == "group":
            band = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry(k), w, pitch, nm("Group"), fill=P._surface(look))
            bl = fit_node(ctx, n, s, r["group"], "", lw - 0.14, pitch - 0.04, sz, False, f"group {r['group']!r}",
                          TC.TEXT_2, TC.TEXT_2, PP_ALIGN.LEFT)
            P._in_shape(band, bl, ctx, n, (0.08, 0.02, w - lw + 0.06, 0.02), MSO_ANCHOR.MIDDLE)
    R._rule(sl, x, gy0, w, TC.TEXT_1, 0.75, nm("TopRule"))
    for k in range(1, L + 1):                              # a darker line where one workstream ends
        new = wide and grouped and k < L and ls[k][1]["group"] != ls[k - 1][1]["group"]
        R._rule(sl, x if new or k == L or not (wide and grouped) else lx, ry(k), w if new or k == L or not (wide and grouped) else w - gw,
                TC.TEXT_2 if new else GRID, GRID_PT, nm("Row"))
    segs, k0 = [], 0                                       # period rules run through the rows, not the group bands
    for k, (kind, _) in enumerate(ls + [("group", None)]):
        if kind == "group":
            if k > k0:
                segs.append((k0, k))
            k0 = k + 1
    for a, b in segs:
        for j in range(NP + 1):
            P._vline(sl, at(j), ry(a), (b - a) * pitch, GRID, GRID_PT, nm("Period"))
    # header labels
    if ow:
        R._write(R._box(sl, ox, oy, ow, hh, nm("OwnerHead"), MSO_ANCHOR.MIDDLE), words(OWNER[lang], hs, TC.TEXT_2, True))
    for j, lb in enumerate(periods):
        if j % stride:
            continue
        cx0 = at(j)
        wcell = min(stride * pw, x + w - cx0)
        al = PP_ALIGN.CENTER if stride == 1 else PP_ALIGN.LEFT
        if stride > 1 and wcell < R._need_w(lb, hs, True) + 0.1:       # the last label keeps its width, flush right
            wcell = R._need_w(lb, hs, True) + 0.1
            cx0, al = x + w - wcell, PP_ALIGN.RIGHT
        cell = P._shape(sl, MSO_SHAPE.RECTANGLE, cx0, oy, wcell, hh, nm("Head"))
        bl = P._fit_trim(words(lb, hs, TC.TEXT_2, True, al), wcell - 0.06, hh - 0.06, s, f"period {lb!r} of part {i}", ctx, n)
        P._in_shape(cell, bl, ctx, n, (0.03, 0.03, 0.03, 0.03), MSO_ANCHOR.MIDDLE)
    # bars, then the names and milestones
    bars = {}
    for k, (kind, r) in enumerate(ls):
        if kind == "row" and r["bar"]:
            a, b = at(r["bar"][0]) + 0.02, at(r["bar"][1]) - 0.02
            bars[k] = P._shape(sl, MSO_SHAPE.RECTANGLE, a, ry(k) + (pitch - bh) / 2, max(0.05, b - a), bh, nm("Bar"),
                               fill=TC.ACCENT_1 if r["hl"] else TC.TEXT_2)
    if today is not None:
        P._vline(sl, at(today), gy0, base - gy0 + 0.05, TC.TEXT_1, 2.0, nm("Today"))
        need = R._need_w(TODAY[lang], 12, True) + 0.14
        R._write(R._box(sl, min(at(today) - need / 2, x + w - need), base + 0.05, need, 0.24, nm("TodayText"), MSO_ANCHOR.TOP),
                 words(TODAY[lang], 12, TC.TEXT_1, True, PP_ALIGN.CENTER))
    if key:
        P._shape(sl, MSO_SHAPE.RECTANGLE, lx + 0.04, base + 0.11, 0.24, 0.14, nm("Key"), fill=TC.ACCENT_1)
        room = (at(today) - 0.4 if today is not None else x + w) - lx - 0.36
        R._write(R._box(sl, lx + 0.36, base + 0.06, max(0.8, room), 0.24, nm("KeyText"), MSO_ANCHOR.MIDDLE),
                 P._fit_trim(words(key, 12), max(0.8, room), 0.24, s, f"the key of part {i}", ctx, n))
    msz, full = 12 if pitch < 0.5 else 14, set()
    for k, (kind, r) in enumerate(ls):
        if kind == "group":
            continue
        ind = indent if r["group"] else 0.0
        lab = P._shape(sl, MSO_SHAPE.RECTANGLE, lx, ry(k), lw, pitch, nm("Label"))
        sub = "" if wide else r["owner"]
        bl = fit_node(ctx, n, s, r["label"], sub, lw - 0.1 - ind - 0.04, pitch - 0.04, sz, sub and pitch < 0.5,
                      f"row {r['label']!r} of part {i}", TC.TEXT_1, TC.TEXT_2, PP_ALIGN.LEFT)
        if not r["hl"]:
            for b in bl:
                b.update(bold=False, text=b["text"].replace("**", ""))
        P._in_shape(lab, bl, ctx, n, (0.04 + ind, 0.02, 0.06, 0.02), MSO_ANCHOR.MIDDLE)
        if ow and r["owner"]:
            cell = R._box(sl, ox, ry(k), ow, pitch, nm("Owner"), MSO_ANCHOR.MIDDLE)
            R._write(cell, P._fit_trim(words(r["owner"], sz, TC.TEXT_2), ow - 0.08, pitch - 0.02, s, f"the owner of row {k + 1}", ctx, n), ctx, n)
        if _marks_of(ctx, sl, n, s, i, r, bars.get(k), ry(k), pitch, bh, dd, msz, at, x0, x + w, nm, words):
            full.add(k)
    # the lines between the bars, once it is known which bars have a name at their left end
    last = list(bars.values())[-1]._element if bars else None
    of = {}
    for k, (kind, r) in enumerate(ls):
        if kind == "row":
            of.setdefault(r["label"].casefold(), k)
    missing = []
    for k, (kind, r) in enumerate(ls):
        for dep in r["after"] if kind == "row" else ():
            p_ = of.get(dep.casefold())
            if p_ is None or p_ not in bars or k not in bars or p_ == k:
                missing.append(f"{r['label']} waits for {dep}")
                continue
            c = _elbow(sl, bars[p_], bars[k], nm("After"), 0.3 * (pitch - bh), k in full)
            last.addnext(c._element)                       # over the bars, under the names
            if r["bar"][0] < ls[p_][1]["bar"][1] - 1e-6:   # both dates are the writer's: drawn as given, and said
                P._note(s, f"check the dates: {r['label']} waits for {dep} but starts before it ends")
    if missing:
        P._note(s, "not drawn as a line on the plan: " + "; ".join(missing))


def _marks_of(ctx, sl, n, s, i, r, bar, top, pitch, bh, dd, msz, at, x0, right, nm, words):
    """A row's milestones, each with its name beside it, and a dated bar's dates: in the row's free space, else on the bar.
    True when a name stands at the bar's left end."""
    cy = top + pitch / 2
    bar_l, bar_r = (bar.left / 914400, (bar.left + bar.width) / 914400) if bar is not None else (None, None)
    xs = [min(max(at(v), x0 + dd / 2), right - dd / 2) for v, _ in r["ms"]]
    th = R._pitch(msz) / 72 + 0.06
    taken = []
    loose = _loose(lang_of(*(v for _, v in r["ms"])))

    def two(text):
        """The words of a milestone on two lines of about the same length, and how wide they are."""
        ws = text.split()
        return min((max(R._need_w(" ".join(q), msz) for q in (ws[:c], ws[c:])) * loose + 0.12 for c in range(1, len(ws))), default=99.0)

    def put(text, zone, kind, y_=None, size=msz):
        a, b = zone
        lines = 2 if kind == "two" else 1
        need = two(text) if lines == 2 else R._need_w(text, size) * loose + 0.1
        near = b if kind in ("on-left", "left", "under") else a      # the edge next to the mark
        lx = near - need if near == b else near
        white, tall = kind.startswith("on-"), th + (lines - 1) * R._pitch(size) / 72
        shp = P._shape(sl, MSO_SHAPE.RECTANGLE, lx, (y_ if y_ is not None else cy) - tall / 2, need, tall, nm("MLabel"),
                       fill=None if white else TC.BACKGROUND_1)    # as high as its words: the lines of the row stay
        P._in_shape(shp, words(text, size, TC.BACKGROUND_1 if white else TC.TEXT_1, False, PP_ALIGN.RIGHT if near == b else PP_ALIGN.LEFT),
                    ctx, n, (0.03, 0.0, 0.03, 0.0), MSO_ANCHOR.MIDDLE)
        taken.append((lx, lx + need))

    for m, (_, text) in enumerate(r["ms"]):
        mx = xs[m]
        P._shape(sl, MSO_SHAPE.DIAMOND, mx - dd / 2, cy - dd / 2, dd, dd, nm("Milestone"),
                 fill=TC.TEXT_2 if r["hl"] and bar_l is not None and bar_l < mx < bar_r + dd / 2 else TC.ACCENT_1, line=TC.BACKGROUND_1, weight=1.0)
        lo, hi = mx - dd / 2 - 0.05, mx + dd / 2 + 0.05
        nxt = xs[m + 1] - dd / 2 - 0.05 if m + 1 < len(xs) else right
        prv = max([xs[m - 1] + dd / 2 + 0.05 if m else x0, *(b for _, b in taken)])
        zones = []
        if bar_l is None or mx > bar_r - dd:
            zones.append(("right", (hi, nxt)))
            if pitch >= th + R._pitch(msz) / 72 + 0.06:      # two lines beside the mark, before it goes to the bar's other end,
                zones.append(("two", (hi, nxt)))           # where the lines from the rows above come in
        if bar_l is not None and bar_l < mx <= bar_r + dd:
            if bh >= th - 0.05:
                zones += [("on-left", (max(bar_l + 0.05, prv), min(lo, bar_r))), ("on-right", (hi, min(nxt, bar_r - 0.05)))]
        if bar_l is None or mx < bar_l:
            zones.append(("left", (prv, lo)))
            zones.append(("right", (hi, min(nxt, bar_l - 0.05) if bar_l is not None else nxt)))
        if (pitch - bh) / 2 >= th + 0.01:
            zones.append(("under", (x0, mx + dd / 2)))
        if bar_l is not None and mx >= bar_l:
            zones.append(("left", (prv, bar_l - 0.05)))
            zones.append(("right", (max(hi, bar_r + 0.05), nxt)))
        need = R._need_w(text, msz) * loose + 0.1
        kind, zone = next(((k, z) for k, z in zones if z[1] - z[0] >= (two(text) if k == "two" else need)), (None, None))
        if kind is None:                                   # no room for all of it: as many words as the widest place holds
            kind, zone = max((q for q in zones if q[0] != "two"), key=lambda q: q[1][1] - q[1][0])
            keep = text.split()
            while len(keep) > 1 and R._need_w(" ".join(keep) + "…", msz) * loose + 0.1 > zone[1] - zone[0]:
                keep.pop()
            R._cut_note(s if s is not None else {}, [text])
            if ctx is not None:
                ctx.miss(n, f"milestone {text!r} of part {i}", 3)
            text = " ".join(keep) + "…"
        put(text, zone, kind, cy + bh / 2 + th / 2 + 0.005 if kind == "under" else None)
    if r["dates"] and bar_l is not None:
        need = R._need_w(r["dates"], msz) * 1.03 + 0.1
        inner = [v for v in xs if bar_l < v < bar_r + dd / 2]
        if need <= (min(inner) - dd / 2 if inner else bar_r) - bar_l - 0.1 and bh >= th - 0.05 and not taken:
            P._in_shape(bar, words(r["dates"], msz, TC.BACKGROUND_1), ctx, n, (0.1, 0.0, 0.05, 0.0), MSO_ANCHOR.MIDDLE)
        elif not xs and bar_r + 0.06 + need <= right:
            put(r["dates"], (bar_r + 0.06, right), "right")
    return bar_l is not None and any(bar_l - 0.12 <= b <= bar_l + 0.01 for _, b in taken)


def as_table(p) -> dict | None:
    """A plan that cannot be drawn, as the table it still is: task, dates and owner. Its fields one under the other, the
    names of its periods first, said nothing and ran off the page."""
    rows = [r for r in p.get("rows") or [] if isinstance(r, dict) and clean(r.get("label"))][:MAX_ROWS]
    if not rows:
        return None
    ar = lang_of(*(r["label"] for r in rows)) == "ar"

    def said(v):
        names = [clean(q) for q in p.get("periods") or []]
        j = _idx(v, names) if names else None
        return names[j] if j is not None else clean(v) if v not in (None, "") else ""
    heads = ["المهمة", "البداية", "النهاية", "المعالم", "المسؤول"] if ar else ["Task", "Start", "End", "Milestones", "Owner"]
    body = [[clean(r["label"]), said(r.get("start")), said(r.get("end")),
             "; ".join(" ".join(v for v in (said(m.get("at")), clean(m.get("label"))) if v) for m in r.get("milestones") or [] if isinstance(m, dict)),
             clean(r.get("owner"))] for r in rows]
    keep = [c for c in range(5) if c == 0 or any(row[c] for row in body)]
    return {"type": "table", "heading": p.get("heading"), "table": {
        "columns": [heads[c] for c in keep], "rows": [[row[c] or "-" for c in keep] for row in body]}}


register("gantt", p_gantt, ("rows",), _gantt_check, min_h=3.0, archetypes=("gantt", "gantt_plan"))
