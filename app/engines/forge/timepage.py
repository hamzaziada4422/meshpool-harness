"""The timeline part: milestones, phases and today drawn where their dates are (dates are read by timescale.py).

    {"type": "timeline", "today": "28 Sep 2026", "phases": [{"label", "start", "end"}], "highlight": index,
     "milestones": [{"date", "label", "text", "owner", "bullets"}]}

Three forms, all native shapes:
- across: a band of time with its own scale, a mark at each true date, each name on a line of its own joined to its mark,
  above and below the band in turn (all under it when the part is low);
- in phases: dates that follow each other without a gap (2026, 2027, 2028) are arrows as long as their time, their
  words under them;
- down: the same band down the side of a narrow column.
Dates that cannot be read for certain ("Now", "Next") keep equal steps, and the band then carries no scale. Phases that
run at the same time stand in rows of their own; one that starts in the month the last one ends meets it there.
"""
from __future__ import annotations

import itertools

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

from . import parts as P
from . import render as R
from . import spacing as SP
from . import timescale as TS
from .common import is_rtl

MOST = 8                                                   # milestones one timeline holds
LANE = 0.4                                                 # a row of phases over the band
MOST_LANES = 3
TAG = 0.38                    # the today line over the band, and its word
NARROW = 4.6                  # inches: under this the time line runs down the column
SIZES = ((20, 16), (16, 14), (14, 12), (12, 12))           # name and date, then the words under them (the deck's type scale)
BAND, MARK = 0.27, 0.34                                    # the band of time, a milestone's mark
GAP = 0.25                                                 # between two names on one side
CAPS = (3.9, 3.3, 2.8, 2.4, 2.0, 1.7)                      # the widest a name may run, largest first
TODAY = {"ar": "اليوم", "en": "Today"}
OWNER = {"ar": "المسؤول", "en": "Owner"}
ROOM = {"ar": (1.12, 1.25), "en": (1.0, 1.0)}              # how much wider than measured a line, and one word, can be drawn: the
                                                           # Arabic face of another computer is up to a fifth wider than ours


def lang_of(*texts) -> str:
    return "ar" if is_rtl(" ".join(P._txt(t) for t in texts if t)) else "en"


def milestones(part) -> list[dict]:
    return [m if isinstance(m, dict) else {"label": str(m)} for m in part.get("milestones") or part.get("items") or []]


def words(m, z, lang="en", align=PP_ALIGN.LEFT, date=True) -> list[dict]:
    """The words of one milestone: date, name, what happens then, its points, its owner."""
    big, small = z
    bl = [{"text": P._txt(m.get("date")), "size": big, "bold": True, "numbers": False, "color": TC.ACCENT_1}] if date else []
    bl.append({"text": P._txt(m.get("label") or m.get("title")), "size": big, "bold": True, "numbers": False, "heading": True,
               "space_before": 2 if date else 0, "prov": m.get("prov")})
    if m.get("text"):
        bl.append({"text": P._txt(m["text"]), "size": small, "space_before": 4, "prov": m.get("prov")})
    for d in m.get("bullets") or []:
        bl.append({"text": P._txt(d), "size": small, "bullet": True, "space_before": 3,
                   "prov": (d.get("prov") if isinstance(d, dict) else None) or m.get("prov")})
    if P._txt(m.get("owner")):
        bl.append({"text": f"{OWNER[lang]}: {P._txt(m['owner'])}", "size": small, "numbers": False, "color": TC.TEXT_2, "space_before": 4})
    return [dict(b, align=align) for b in bl if b["text"]]


class _Time:
    """Where the milestones, phases and today of a part are, as shares (0 to 1) of its band."""

    def __init__(self, part, ms, s=None):
        self.ms, self.lang = ms, lang_of(part.get("heading"), *(m.get("label") or m.get("title") for m in ms))
        k = len(ms)
        phases = [p for p in part.get("phases") or [] if isinstance(p, dict) and P._txt(p.get("label") or p.get("title"))]
        self.spans = TS.read_all([m.get("date") for m in ms], [part.get("today"), *(p.get(c) for p in phases for c in ("start", "end"))])
        if self.spans and k > 1 and self.spans[-1].mid <= self.spans[0].mid:
            self.spans = None
        self.phased = bool(self.spans and k > 1 and not phases and all(v.b - v.a > 80 for v in self.spans) and TS.in_line(self.spans))
        today = P._txt(part.get("today"))
        names = [P._txt(m.get("date")).casefold() for m in ms]
        even = [j / (k - 1) if k > 1 else 0.0 for j in range(k)]
        self.today, self.phases, self.ticks, self.clock, self.lanes = None, [], [], "", []
        if not self.spans:                                 # equal steps: a phase or today can still name a milestone's date
            self.at = even
            step = {t: p for t, p in zip(names, even)}
            for p in phases:
                a, b = (step.get(P._txt(p.get(c)).casefold()) for c in ("start", "end"))
                if a is None or b is None or b <= a:
                    P._note(s, f"phase not drawn, its dates could not be read: {P._txt(p.get('label') or p.get('title'))}")
                else:
                    self.phases.append((a, b, P._txt(p.get("label") or p.get("title"))))
            if today:
                self.today = step.get(today.casefold())
                if self.today is None:
                    P._note(s, f"today ({today}) is not marked: the dates of this timeline could not be read")
            self._in_lanes(s)
            return
        clock = self.clock = self.spans.clock
        got = []
        for p in phases:
            ends = self.spans.pair(p.get("start"), p.get("end"))
            if ends:
                got.append((*ends, P._txt(p.get("label") or p.get("title"))))
            else:
                P._note(s, "phase not drawn, its dates could not be read for certain (each needs a start and an end on this "
                           f"timeline, with the year): {P._txt(p.get('label') or p.get('title'))}")
        got = _joined(got)
        lo, hi = (self.spans[0].a, self.spans[-1].b) if self.phased else (self.spans[0].mid, self.spans[-1].mid)
        lo, hi = min([lo, *(g[0] for g in got)]), max([hi, *(g[1] for g in got)])
        now = self.spans.read(today) if today else None
        if now and (hi <= lo or lo - 0.35 * (hi - lo) <= now.mid <= hi + 0.35 * (hi - lo)):       # one date alone: any today is a distance to it
            lo, hi = min(lo, now.mid), max(hi, now.mid)
        elif today:
            P._note(s, f"today ({today}) is not marked: it is not a date on this timeline, or its year is not clear")
            now = None

        def at(v):
            return min(1.0, max(0.0, (v - lo) / (hi - lo))) if hi > lo else 0.0        # one date alone: the time starts there
        self.at = [at(v.mid) for v in self.spans]
        self.ends = [(at(v.a), at(v.b)) for v in self.spans]
        self.phases = [(at(a), at(b), t) for a, b, t in sorted(got)]
        self.today = at(now.mid) if now else None
        self.ticks = [(at(v), t) for v, t in TS.ticks(lo, hi, clock, P._txt(ms[0].get("date")), self.lang, self.spans[0].unit,
                                                           self.spans.named)]
        self._in_lanes(s)

    def _in_lanes(self, s):
        """The row of each phase: the first where nothing else is drawn at that time."""
        ends: list[float] = []
        keep = []
        for a, b, text in self.phases:
            u = next((k for k, e in enumerate(ends) if a >= e - 1e-6), len(ends))
            if u >= MOST_LANES:
                P._note(s, f"phase not drawn, {MOST_LANES} others run at the same time: {text}")
                continue
            ends[u:u + 1] = [b]
            keep.append((a, b, text))
            self.lanes.append(u)
        self.phases = keep
        self.head = 0.28 + (LANE + 0.04) * len(ends) if ends else 0.0      # the room of the phases over the band


def _joined(got) -> list[tuple[float, float, str]]:
    """(start, end, name) of each phase in order. "January to March" and "March to September" meet in March, and "month 1
    to 3" and "month 4 to 9" at the end of month 3: two that follow each other are never drawn over each other."""
    got = sorted(got, key=lambda g: (g[0].a, g[1].b))
    out = [[a.a, b.a if b.unit == "day" and b.a > a.a else b.b, t] for a, b, t in got]
    for p, q, (_, end, _t), (start, _e, _u) in zip(out, out[1:], got, got[1:]):
        if q[0] < p[1] and start[:3] == end[:3] and p[0] < end.mid < q[1]:
            p[1] = q[0] = end.mid
        elif start.clock == "count" and 0 < q[0] - p[1] <= TS.UNIT_DAYS[start.unit] + 1e-6:
            q[0] = p[1]
    return [tuple(v) for v in out]


def _line(sl, x0, y0, x1, y1, name, color=TC.TEXT_2, weight=0.75, dash=False):
    c = sl.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x0), Inches(y0), Inches(x1), Inches(y1))
    c.name = name
    R._strip_style(c)
    c.line.color.theme_color, c.line.width = color, Pt(weight)
    if dash:
        from pptx.enum.dml import MSO_LINE_DASH_STYLE
        c.line.dash_style = MSO_LINE_DASH_STYLE.DASH
    return c


def _mark(sl, cx, cy, i, j, on, alt=""):
    d = MARK * (1.3 if on else 1.0)
    sh = P._shape(sl, MSO_SHAPE.DIAMOND, cx - d / 2, cy - d / 2, d, d, f"ov_RoadMark{i}_{j + 1}", fill=TC.ACCENT_1, line=TC.BACKGROUND_1,
                  weight=1.5)
    if alt:
        R._alt(sh, alt)


# ------------------------------------------------------------------ across the page

def _row(at, widths, x, w) -> list[float]:
    """Left edges of the names on one side of the band: each at its mark, moved no more than their widths ask for."""
    lx = []
    for a, wl in zip(at, widths):
        lx.append(max(min(a, x + w - wl), lx[-1] + widths[len(lx) - 1] + GAP if lx else x))
    edge = x + w
    for j in range(len(lx) - 1, -1, -1):
        lx[j] = min(lx[j], edge - widths[j])
        edge = lx[j] - GAP
    return lx


def _tight(bl, w, least, wide=1.0) -> float:
    """The width the words need once they are wrapped at w: the line a name stands on is as long as its words."""
    high, v = R._need(bl, (w - 0.04) / wide), w
    while v - 0.1 >= least and R._need(bl, (v - 0.1 - 0.04) / 1.04 / wide) <= high + 1e-6:
        v -= 0.1
    return v


def _plan(t, x, w, h, both, extra):
    """The best type size, width of a name and side of each name: (cost, size, sides, left edges, widths, heights). Large
    type first, then marks that stand over their own names, then the two sides in turn."""
    k = len(t.ms)
    marks = [x + MARK / 2 + a * (w - MARK) for a in t.at]
    if both:
        turns = [tuple(j % 2 for j in range(k))]
        turns += [c for c in itertools.product((0, 1), repeat=k) if c[0] == 0 and c not in turns and abs(2 * sum(c) - k) <= 2]
    else:
        turns = [(1,) * k]
    best = None
    line, word = ROOM[t.lang]
    for zi, z in enumerate(SIZES):
        bl = [words(m, z, t.lang) for m in t.ms]
        full = [max(R._need_w(b["text"], b["size"], b.get("bold")) + (0.2 if b.get("bullet") else 0) for b in q) * 1.04 * line + 0.08 for q in bl]
        long_ = [max([R._need_w(wd, b["size"], b.get("bold")) for b in q for wd in b["text"].split()] or [0.3]) * word + 0.12 for q in bl]
        for ci, cap in enumerate(CAPS):
            ws = [_tight(q, max(min(f, cap), min(g, w)), g, line) for q, f, g in zip(bl, full, long_)]
            hs = [R._need(q, (wl - 0.04) / line) + 0.04 for q, wl in zip(bl, ws)]
            deep = sum(max(0, P._lines(q[1]["text"], wl - 0.04, q[1]["size"], True) - 3) for q, wl in zip(bl, ws) if len(q) > 1)
            for c in turns:
                side = [[j for j in range(k) if c[j] == u] for u in (0, 1)]
                if any(sum(ws[j] for j in q) + GAP * (len(q) - 1) > w for q in side if q):
                    continue
                up, dn = (max([hs[j] for j in q] or [0.0]) for q in side)
                tall = up + dn + extra + (0.4 if up else 0) + 0.4
                if tall > h:
                    continue
                lx = [0.0] * k
                for q in side:
                    for j, v in zip(q, _row([marks[j] for j in q], [ws[j] for j in q], x, w)):
                        lx[j] = v
                off = sum(max(0.0, lx[j] - marks[j], marks[j] - lx[j] - ws[j]) for j in range(k))
                cost = (0, 0.5, 1.6, 3.2)[zi] + 0.9 * off + 0.12 * ci + 0.5 * deep + 0.35 * sum(c[j] == c[j + 1] for j in range(k - 1) if both)
                if best is None or cost < best[0] - 1e-9:
                    best = (cost, z, c, lx, ws, up, dn)
        if best and best[0] < 0.5:
            break
    return marks, best


def _narrowed(t, w):
    """No size fits: equal columns at the smallest type, and what does not fit is noted (parts._fit_trim)."""
    k = len(t.ms)
    cw = (w - GAP * (k - 1)) / k
    return SIZES[-1], [j * (cw + GAP) for j in range(k)], [cw] * k


def _phases_row(ctx, sl, n, s, t, x, y, w, i, span=lambda a: a):
    """The phases over the band: a light bar as long as each one's time."""
    for j, (a, b, text) in enumerate(t.phases):
        px, pw = x + span(a) * w, (span(b) - span(a)) * w
        sh = P._shape(sl, MSO_SHAPE.PENTAGON, px + 0.02, y + t.lanes[j] * (LANE + 0.04), max(0.1, pw - 0.04), LANE, f"ov_RoadPhase{i}_{j + 1}", fill=TC.BACKGROUND_2)
        sh.adjustments[0] = 0.35
        z = next((v for v in (14, 12) if R._need_w(text, v, True) <= pw - 0.4), 12)
        P._in_shape(sh, P._fit_trim([{"text": text, "size": z, "bold": True, "numbers": False, "color": TC.TEXT_2}], max(0.3, pw - 0.3), 0.36,
                                    s, f"phase {j + 1} of part {i}", ctx, n), ctx, n, (0.12, 0.02, 0.14, 0.02), MSO_ANCHOR.MIDDLE)


def _band(sl, t, x, y, w, i, marks, down=False, thick=BAND):
    """The band of time, with a stroke and its words at each step of the scale that no mark covers."""
    if not t.ticks:
        a, b = marks[0], marks[-1]
        if b - a < 0.1:                                    # one date: the line runs on from it
            b = (y if down else x) + w
        if down:
            R._fill(sl, x + BAND / 2 - 0.025, a, 0.05, b - a, TC.ACCENT_1, f"ov_RoadBand{i}")
        else:
            R._fill(sl, a, y + BAND / 2 - 0.025, b - a, 0.05, TC.ACCENT_1, f"ov_RoadBand{i}")
        return
    if down:
        R._fill(sl, x + BAND / 2 - 0.06, y, 0.12, w, TC.TEXT_2, f"ov_RoadBand{i}")
        return
    size = 14 if thick >= 0.38 else 12
    R._fill(sl, x, y, w, thick, TC.TEXT_2, f"ov_RoadBand{i}")
    left, pos = x, [x + MARK / 2 + a * (w - MARK) for a, _ in t.ticks] + [x + w]
    for j, (_, text) in enumerate(t.ticks):
        tx, to = pos[j], pos[j + 1] if t.clock == "cal" else pos[j] + 0.1
        need = R._need_w(text, size) + 0.1
        if x + 0.05 < tx < x + w - 0.05 and all(abs(tx - m) > MARK / 2 for m in marks):
            _line(sl, tx, y, tx, y + thick, f"ov_RoadTick{i}_{j + 1}", TC.BACKGROUND_1, 0.75)
        at = max(tx + 0.05, left)                          # after its stroke, or the first place in its time no mark covers
        while at <= to and not all(m + MARK / 2 + 0.03 <= at or m - MARK / 2 - 0.03 >= at + need for m in marks):
            at += 0.04
        if at <= to and at + need <= (to if t.clock == "cal" else x + w):
            R._write(R._box(sl, at, y, need, thick, f"ov_RoadScale{i}_{j + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": text, "size": size, "numbers": False, "color": TC.BACKGROUND_1}])
            left = at + need


def _today(sl, t, cx, y, h, x, w, i, busy):
    """The today line across the band, its word on the side with no name's line beside it."""
    text = TODAY[t.lang]
    need = R._need_w(text, 12, True) + 0.12
    up = sum(1 for a, b, side in busy if side == 0 and a - 0.05 < cx + need / 2 and b + 0.05 > cx - need / 2)
    dn = sum(1 for a, b, side in busy if side == 1 and a - 0.05 < cx + need / 2 and b + 0.05 > cx - need / 2)
    top = up <= dn
    out = TAG - 0.22
    _line(sl, cx, y - out if top else y - 0.06, cx, y + h + 0.06 if top else y + h + out, f"ov_RoadToday{i}", TC.TEXT_1, 2.25)
    R._write(R._box(sl, min(max(x, cx - need / 2), x + w - need), y - out - 0.22 if top else y + h + out, need, 0.22, f"ov_RoadTodayText{i}",
                    MSO_ANCHOR.BOTTOM if top else MSO_ANCHOR.TOP),
             [{"text": text, "size": 12, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER, "color": TC.TEXT_1}])


def _across(ctx, sl, n, t, hl, x, y, w, h, i, s):
    head = t.head
    both = h - head >= 3.2 and len(t.ms) > 1
    tag = 0.0 if t.today is None else TAG                  # with every name under the band, the word "Today" stands over it
    extra = BAND + head + (0.0 if both else tag)
    marks, best = _plan(t, x, w, h, both, extra)
    if best is None and both:                              # too many words for two rows of names at any size
        extra += tag
        both, (marks, best) = False, _plan(t, x, w, h, False, extra)
    if best is None:
        z, lx, ws = _narrowed(t, w)
        lx, sides, up, dn = [x + v for v in lx], (1,) * len(t.ms), 0.0, h - extra - 0.4
    else:
        _c, z, sides, lx, ws, up, dn = best
    room = h - extra - up - dn
    stem = min(SP.GAP_MAX - 0.07, room / 2) if up else min(0.6, max(0.3, room))   # a name never comes loose from its band
    spare = max(0.0, room - stem * (2 if up else 1))
    thick = BAND + (min(0.15, spare / 4) if up and t.ticks else 0.0)      # a page of few words: a stronger band
    spare -= thick - BAND
    yb = y + head + (up + stem if up else tag) + (max(0.45 * spare, spare - 0.07 * h) if up else (0.2 if len(t.ms) > 1 else 0.4) * spare)   # midway between the title rule and the foot rule
    if t.phases:
        _phases_row(ctx, sl, n, s, t, x + MARK / 2, y, w - MARK, i)
    k = len(t.ms)
    busy, spot = [], []
    for j in range(k):
        foot = yb - stem if sides[j] == 0 else yb + thick + stem      # the line a name stands on, or hangs from
        ex = min(max(marks[j], lx[j]), lx[j] + ws[j])
        _line(sl, marks[j], yb + thick / 2, ex, foot, f"ov_RoadStem{i}_{j + 1}")
        _line(sl, lx[j], foot, lx[j] + ws[j], foot, f"ov_RoadLine{i}_{j + 1}")
        busy.append((min(marks[j], ex), max(marks[j], ex), sides[j]))
        spot.append((foot, PP_ALIGN.RIGHT if marks[j] > lx[j] + 0.75 * ws[j] and j else PP_ALIGN.LEFT))
    _band(sl, t, x, yb, w, i, marks, thick=thick)
    if t.today is not None:
        _today(sl, t, x + MARK / 2 + t.today * (w - MARK), yb, thick, x, w, i, busy)
    for j, m in enumerate(t.ms):
        _mark(sl, marks[j], yb + thick / 2, i, j, hl == j, f"{P._txt(m.get('date'))}: {P._txt(m.get('label') or m.get('title'))}")
        foot, al = spot[j]
        th = up if sides[j] == 0 else dn
        bl = words(m, z, t.lang, al)
        if best is None or R._need(bl, ws[j] - 0.04) > th + 0.01:
            bl = P._fit_trim(bl, ws[j] - 0.02, th, s, f"milestone {j + 1} of part {i}", ctx, n)
        R._write(R._box(sl, lx[j], foot - th - 0.03 if sides[j] == 0 else foot + 0.05, ws[j], th, f"ov_RoadText{i}_{j + 1}",
                        MSO_ANCHOR.BOTTOM if sides[j] == 0 else MSO_ANCHOR.TOP), bl, ctx, n)


# ------------------------------------------------------------------ phases side by side

ARROW = 0.24                                               # of an arrow's width that is no room for its date: the gap before it, its
                                                           # margins; and its point, which grows with its height


def _in_phases(ctx, sl, n, t, hl, x, y, w, h, i, s) -> bool:
    """Arrows as long as their time, words under each. False when one is too short for its words."""
    k = len(t.ms)
    ends = t.ends
    ws = [(b - a) * w for a, b in ends]
    line, word = ROOM[t.lang]
    for z in SIZES:
        bh = 0.62 if z[0] >= 16 else 0.45
        bl = [words(m, z, t.lang, date=False) for m in t.ms]
        fit = [ws[j] - 0.3 >= max([R._need_w(wd, b["size"], b.get("bold")) for b in bl[j] for wd in b["text"].split()] or [0]) * word + 0.06
               and R._need_w(P._txt(m.get("date")), z[0], True) * max(1.04, line) <= ws[j] - ARROW - 0.2 * bh for j, m in enumerate(t.ms)]
        need = [R._need(bl[j], (ws[j] - 0.34) / line) + 0.06 for j in range(k)]
        if all(fit) and bh + 0.22 + max(need) + (0.3 if t.today is not None else 0) <= h:
            break
    else:
        return False
    top = 0.36 if t.today is not None else 0.0
    used = top + bh + 0.22 + max(need)
    icons = P._step_icons(sl, s, [{"icon": m.get("icon"), "title": m.get("label") or m.get("title"), "text": m.get("text")} for m in t.ms])
    ic = 0.6 if icons and h - used >= 0.9 else 0.0
    used += ic + 0.12 if ic else 0.0
    y += top + max(0.0, h - used) * 0.42                   # a little over the middle: more room under the words than over the arrows
    ty = y + bh + 0.22
    tall = min(h, max(need) + (ic + 0.12 if ic else 0.0) + 0.25)
    for j, m in enumerate(t.ms):
        px = x + ends[j][0] * w
        sh = P._shape(sl, MSO_SHAPE.PENTAGON, px + (0.03 if j else 0), y, ws[j] - (0.03 if j else 0), bh, f"ov_RoadMark{i}_{j + 1}",
                      fill=TC.ACCENT_1 if hl == j else TC.TEXT_2)
        sh.adjustments[0] = 0.3
        P._in_shape(sh, [{"text": P._txt(m.get("date")), "size": z[0], "bold": True, "numbers": False, "color": TC.BACKGROUND_1}], ctx, n,
                    (0.05, 0.02, 0.14, 0.02) if t.lang == "ar" else (0.14, 0.02, 0.05, 0.02), MSO_ANCHOR.MIDDLE)       # the wider one where the words start
        if j:
            P._vline(sl, px + 0.03, ty, tall, TC.ACCENT_5, 0.75, f"ov_RoadRule{i}_{j}")
        if ic:
            R.draw_icon(sl, icons[j], px + 0.14, ty, ic, TC.ACCENT_1, P._txt(m.get("label") or m.get("title"))[:60])
        R._write(R._box(sl, px + 0.14, ty + (ic + 0.12 if ic else 0.0), ws[j] - 0.3, max(need), f"ov_RoadText{i}_{j + 1}"), bl[j], ctx, n)
    if t.today is not None:
        _today(sl, t, x + t.today * w, y, bh, x, w, i, [(0, 0, 0), (x, x + w, 1)])
    return True


# ------------------------------------------------------------------ down a narrow column

def _down(ctx, sl, n, t, hl, x, y, w, h, i, s):
    k = len(t.ms)
    left = R._need_w(TODAY[t.lang], 12, True) + 0.14 if t.today is not None else 0.0
    ax, tx = x + left, x + left + BAND + 0.4
    tw = x + w - tx
    ms = t.ms
    if t.phases:                                           # no room for a bar of their own: named with the date
        def of(a):
            return next((p[2] for p in reversed(t.phases) if p[0] <= a + 1e-6), "")
        ms = [dict(m, date=" | ".join(v for v in (P._txt(m.get("date")), of(a)) if v)) for m, a in zip(ms, t.at)]
    air = 0.12
    for z in SIZES[1:]:
        bl = [words(m, z, t.lang) for m in ms]
        hs = [R._need(q, tw / ROOM[t.lang][0]) + 0.04 for q in bl]
        if sum(hs) + air * (k - 1) <= h:
            break
    else:
        hs = [(h - air * (k - 1)) / k] * k
    y0, y1 = y + max(MARK / 2, min(hs[0], h) / 2), y + h - max(MARK / 2, hs[-1] / 2)
    marks = [y0 + a * (y1 - y0) for a in t.at]
    ly, low = [], y
    for m_, hh in zip(marks, hs):
        ly.append(max(low, m_ - hh / 2))
        low = ly[-1] + hh + air
    low = y + h
    for j in range(k - 1, -1, -1):
        ly[j] = min(ly[j], low - hs[j])
        low = ly[j] - air
    for j in range(k):
        _line(sl, ax + BAND / 2, marks[j], tx - 0.08, ly[j] + hs[j] / 2, f"ov_RoadStem{i}_{j + 1}")
    _band(sl, t, ax, y0, y1 - y0, i, marks, down=True)
    if t.today is not None:
        cy = y0 + t.today * (y1 - y0)
        _line(sl, ax - 0.04, cy, ax + BAND + 0.04, cy, f"ov_RoadTodayLine{i}", TC.TEXT_1, 2.25)
        R._write(R._box(sl, x, cy - 0.12, left - 0.04, 0.24, f"ov_RoadTodayText{i}", MSO_ANCHOR.MIDDLE),
                 [{"text": TODAY[t.lang], "size": 12, "bold": True, "numbers": False}])
    for j, m in enumerate(ms):
        _mark(sl, ax + BAND / 2, marks[j], i, j, hl == j, f"{P._txt(m.get('date'))}: {P._txt(m.get('label') or m.get('title'))}")
        R._write(R._box(sl, tx, ly[j], tw, hs[j], f"ov_RoadText{i}_{j + 1}", MSO_ANCHOR.MIDDLE),
                 P._fit_trim(bl[j], tw, hs[j], s, f"milestone {j + 1} of part {i}", ctx, n), ctx, n)


def draw(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    ms = milestones(part)
    if len(ms) > MOST:
        P._note(s, f"part {i}: milestones left out: " + "; ".join(P._txt(v) for v in ms[MOST:]))
        ms = ms[:MOST]
    if not ms:
        return
    t = _Time(part, ms, s)
    hl = part.get("highlight")
    if w < NARROW or w < 0.8 * h:
        _down(ctx, sl, n, t, hl, x, y, w, h, i, s)
    elif not (t.phased and _in_phases(ctx, sl, n, t, hl, x, y, w, h, i, s)):
        _across(ctx, sl, n, t, hl, x, y, w, h, i, s)


def heights(part, w) -> tuple[float, float]:
    """(least, natural) height of a timeline w wide, for the composition of a page with other parts."""
    ms = milestones(part)[:MOST]
    if not ms:
        return 1.4, 2.0
    t = _Time(part, ms)
    if w < NARROW:                                         # down the column: every name at its own height
        left = R._need_w(TODAY[t.lang], 12, True) + 0.14 if t.today is not None else 0.0
        out = [sum(R._need(words(m, z, t.lang), w - left - BAND - 0.4) + 0.16 for m in ms) for z in (SIZES[-1], SIZES[2])]
        return min(out), max(out)
    out = []
    for z in (SIZES[-1], SIZES[2]):
        if t.phased:
            out.append(0.7 + max(R._need(words(m, z, t.lang, date=False), max(0.6, (b - a) * w - 0.34)) for m, (a, b) in zip(ms, t.ends)) + 0.1)
        else:
            cw = max(0.6, (w - GAP * (len(ms) - 1)) / len(ms) - 0.04)
            out.append(BAND + 0.45 + t.head + max(R._need(words(m, z, t.lang), cw) for m in ms) + 0.1)
        out[-1] += TAG if t.today is not None else 0.0
    return min(out), max(out)
