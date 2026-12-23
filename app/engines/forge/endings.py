"""How a deck ends: the closing page with its next steps, one decision or points to remember, and the page after it.

Next steps used to be one table for every deck, with the owner and the date in the smallest type on the page. A deck now carries
one of five closings (openings.deck_look): "rows" (the table, render.a_closing), columns, rows led by their dates, rows led by their
owners, and a panel with the first step beside the ones that follow. Who and by when are always as large as the words beside them. Each
design says whether these steps fit it; the table stays for what they cannot hold.
"""
from __future__ import annotations

from dataclasses import dataclass

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches

from . import openings as OP
from . import spacing as SP
from .wordwrap import fit_words

WORDS = {"step": ("Next step", "الخطوة التالية"), "what": ("What it involves", "التفاصيل"), "both": ("Owner and timing", "المسؤول والموعد"),
         "who": ("Owner", "المسؤول"), "when": ("Timing", "الموعد"), "agenda": ("Agenda", "جدول الأعمال")}
GAP = 0.16                                                  # between the rows of a set
SIZES = ((20, 16), (16, 14), (14, 12))                      # an action and the words beside it
_NONE = {"owner to confirm", "to confirm", "tbc", "tbd"}


def label(key: str, *said) -> str:
    """A heading of ours in the language of the page."""
    from .common import is_rtl
    return WORDS[key][is_rtl(" ".join(str(t or "") for t in said))]


def who_when(step: dict) -> str:
    said = " · ".join(str(v) for v in (step.get("owner"), step.get("timing")) if v)
    return "" if said.strip().lower() in _NONE else said


def when_head(steps, *said) -> str:
    who, when = (any(st.get(k) for st in steps) for k in ("owner", "timing"))
    return label("both" if who and when else "who" if who else "when", *said)


def facts(steps) -> bool:
    """Points to remember, not steps: no owner, no date and no milestone on any."""
    return not any(st.get(k) for st in steps for k in ("owner", "timing", "milestones"))


@dataclass
class _Step:
    action: str
    points: list
    owner: str
    timing: str
    prov: object


def _steps(steps) -> list[_Step]:
    from . import render as R
    out = []
    for st in steps:
        said = lambda k: "" if str(st.get(k) or "").strip().lower() in _NONE else str(st.get(k) or "").strip()        # noqa: E731, B023
        out.append(_Step(R._txt(st.get("action")).replace("**", "").strip(),
                         [R._txt(b) for b in (st.get("detail"), *(st.get("milestones") or [])[:3]) if R._txt(b).strip()],
                         said("owner"), said("timing"), st.get("prov")))
    return out


def closing(ctx, s, sl, n, steps, style: str) -> bool:
    """Draw the steps in this deck's closing; False when they do not fit it (the table takes them)."""
    from . import render as R
    if s.get("columns") or not steps or any(len(st.get("milestones") or []) > 3 for st in steps):
        return False
    own = _steps(steps)
    notes = s.get("footnotes") or []
    top = R.BODY_Y + 0.05
    bottom = R.BODY_B + 0.12 - (R._notes_h(notes) + 0.1 if notes else 0)
    if len(own) == 1:
        draw = _one
    else:
        if style in ("dates", "owners") and not all(st.timing if style == "dates" else st.owner for st in own):
            style = "columns"                               # led by what only some steps have: not a set
        if style not in _SETS:
            return False
        draw = _SETS[style]
    if not draw(ctx, sl, n, own, top, bottom) and (draw in (_one, _columns) or not _columns(ctx, sl, n, own, top, bottom)):
        return False
    if notes:
        ctx.notes_top = R.FOOT_RULE_Y - 0.03 - R._notes_h(notes)
    return True


def _b(text, size, color=TC.TEXT_1, bold=False, prov=None, before=0, bullet=False, heading=False) -> dict:
    return {"text": text, "size": size, "color": color, "bold": bold, "numbers": False, "prov": prov, "space_before": before, "bullet": bullet,
            "heading": heading, "accent": color == TC.TEXT_1}


def _points(st: _Step, z, color=TC.TEXT_1) -> list:
    """The detail as a sentence, its milestones as points under it."""
    return [_b(t, z, color, prov=st.prov, before=6 if i else 0, bullet=i > 0) for i, t in enumerate(st.points)]


def _put(ctx, sl, n, x, y, w, h, name, blocks, anchor=MSO_ANCHOR.TOP, inset=0.0):
    """Words in a box of their own; `inset` keeps them off its left edge, which stands on the page's grid."""
    from . import render as R
    box = R._write(R._box(sl, x, y, w, h, name, anchor), blocks, ctx, n)
    if inset:
        box.text_frame.margin_left = Inches(inset)
    return box


def _tile(ctx, sl, n, x, y, w, h, fill, name, blocks, pad=0.25, right=None):
    """Words written into a filled tile: they move with it."""
    from . import parts as PT
    from . import render as R
    PT._in_shape(R._fill(sl, x, y, w, h, fill, name), blocks, ctx, n, (pad, 0.05, pad if right is None else right, 0.05), MSO_ANCHOR.MIDDLE)


def _fits(blocks, w) -> bool:
    """No word of these is wider than w."""
    from . import render as R
    return all(R._need_w(t, b["size"], b["bold"]) <= 0.94 * w for b in blocks for t in str(b["text"]).split())


def _runs_on(blocks, w) -> bool:
    """Running text here would set too few characters a line (spacing.MEASURE_MIN)."""
    long_ = [b for b in blocks if len(b["text"].split()) >= SP.POINT_WORDS]
    return sum(len(b["text"].split()) for b in blocks) >= SP.MEASURE_WORDS and any(SP.text_w(b["size"]) > w - 0.2 for b in long_)


# ------------------------------------------------------------------ two to four columns
def _columns(ctx, sl, n, steps, top, bottom) -> bool:
    from . import render as R
    k = len(steps)
    if not 2 <= k <= 4 or not all(st.points for st in steps):
        return False
    cw = (R.RIGHT - R.LEFT - R.GUT * (k - 1)) / k
    w, foot, high = cw - 0.5, any(st.owner or st.timing for st in steps), bottom - top
    for za, zd in ((28, 20), (28, 16), (28, 14), (20, 16), (20, 14), (16, 14), (16, 12)):
        name = [[_b(st.action, za, TC.BACKGROUND_1, True, st.prov, heading=True)] for st in steps]
        body = [_points(st, zd) for st in steps]
        end = [[_b(t, zd, TC.TEXT_2, b, st.prov) for t, b in ((st.owner, True), (st.timing, False)) if t] for st in steps]
        head = 0.75 + max(R._need(b, w, 0.94) for b in name)
        low = max(R._need(b, w, 0.94) for b in end if b) + 0.3 if foot else 0.2
        say = max(R._need(b, w, 0.94) for b in body) + 0.4
        if (za < 28 or max(R._need(b, w, 0.94) for b in name) < 1.0) and all(_fits(b, w) for b in (*name, *body, *end)) \
                and not any(_runs_on(b, w) for b in body) and head + say + low <= high:
            break
    else:
        return False
    if head + say + low < 0.5 * high:                       # too few words to reach the foot in columns
        return False
    free = high - head - say - low
    head = min(0.5 * high, head + max(0.45 * free, free - 0.6))      # no wide hole between the words and the line at the foot
    for j, st in enumerate(steps):
        x = R.LEFT + j * (cw + R.GUT)
        R._fill(sl, x, top, cw, head, TC.TEXT_2, f"ov_StepHead{j + 1}")
        _put(ctx, sl, n, x + 0.25, top + 0.14, w, 0.44, f"role_numeral_{j + 1}", [_b(f"{j + 1:02d}", 20, TC.BACKGROUND_1, True, heading=True)])
        _put(ctx, sl, n, x + 0.25, top + 0.55, w, head - 0.7, f"Action{j + 1}", name[j], MSO_ANCHOR.BOTTOM)
        _card(ctx, sl, n, x, top + head, cw, high - head, j + 1, "Detail", body[j], end[j], low if foot else 0)
    return True


def _card(ctx, sl, n, x, y, w, h, no, field, words, end, low):
    """A pale card: the words at its top; who and by when at its foot, under a line."""
    from . import render as R
    R._fill(sl, x, y, w, h, TC.BACKGROUND_2, f"ov_StepBand{no}")
    _put(ctx, sl, n, x + 0.25, y + 0.22, w - 0.5, h - low - 0.25, f"{field}{no}", words)
    if end:
        R._rule(sl, x + 0.25, y + h - low, w - 0.5, TC.ACCENT_1, 1.0, f"StepRule{no}")
        _put(ctx, sl, n, x + 0.25, y + h - low + 0.1, w - 0.5, low - 0.2, f"When{no}", end)


# ------------------------------------------------------------------ rows led by a date, rows led by an owner
def _row_sizes(steps, lead, w, lw, rh, lead_z, own=None, ow=0.0):
    """The largest type at which every row holds its words: (action, words, lead), or None."""
    from . import render as R
    for lines, (za, zd) in ((1, SIZES[0]), (1, SIZES[1]), (2, SIZES[0]), (2, SIZES[1]), (1, SIZES[2]), (4, SIZES[2])):
        for zl in lead_z:                                   # a name or a date stays on one line where some size allows it
            heads = [lead(st, zl, zd) for st in steps]
            rows = [[_b(st.action, za, bold=True, prov=st.prov, heading=True), *[dict(p, space_before=4) for p in _points(st, zd)]] for st in steps]
            ends = [own(st, zd) for st in steps] if own else []
            if zl < zd or not all(_fits(b, lw) for b in heads) or not all(_fits(b, ow) for b in ends) or max(R._need(b, lw, 0.94) for b in heads) > rh - 0.16 \
                    or any(R._need_w(b[0]["text"], zl, True) > 0.94 * lw * lines for b in heads):
                continue
            if max(R._need(b, w, 0.94) for b in rows) <= rh - 0.16 and max((R._need(b, ow, 0.94) for b in ends), default=0) <= rh - 0.16:
                return heads, rows, ends
    return None


def _dates(ctx, sl, n, steps, top, bottom) -> bool:
    """By when, large; what; who."""
    from . import render as R
    k = len(steps)
    if not 3 <= k <= 6:
        return False
    rh = min(SP.HOLLOW_MIN - 0.02, (bottom - top - GAP * (k - 1)) / k)       # three rows a little lower: none is half empty
    step = rh + (bottom - top - k * rh) / (k - 1)
    lw, (ox, ow) = R.span24(0, 5)[1], R.span24(19, 23)
    owned = all(st.owner for st in steps)
    x, w = R.span24(6, 18 if owned else 23)
    under = lambda st, z: [_b(st.owner, z, TC.TEXT_2, True, st.prov)]                                # noqa: E731
    got = _row_sizes(steps, lambda st, zl, zd: [_b(st.timing, zl, TC.BACKGROUND_1, True, st.prov, heading=True)] + (
        [] if owned or not st.owner else [_b(st.owner, zd, TC.BACKGROUND_1, prov=st.prov, before=2)]), w, lw - 0.5, rh, (28, 20, 16), under if owned else None, ow)
    if not got:
        return False
    heads, rows, ends = got
    for j in range(k):
        y = top + j * step
        R._fill(sl, R.LEFT + lw, y, R.RIGHT - R.LEFT - lw, rh, TC.BACKGROUND_2, f"ov_StepBand{j + 1}")
        _tile(ctx, sl, n, R.LEFT, y, lw, rh, TC.ACCENT_1 if j == 0 else TC.TEXT_2, f"When{j + 1}", heads[j])
        _put(ctx, sl, n, x, y, w, rh, f"Action{j + 1}", rows[j], MSO_ANCHOR.MIDDLE)
        if owned:
            _put(ctx, sl, n, ox, y, ow, rh, f"Owner{j + 1}", ends[j], MSO_ANCHOR.MIDDLE)
    return True


def _owners(ctx, sl, n, steps, top, bottom) -> bool:
    """Who, large in the open, and by when under the name; what they do on a light band beside it."""
    from . import render as R
    k = len(steps)
    if not 3 <= k <= 5:
        return False
    rh = min(SP.HOLLOW_MIN - 0.02, (bottom - top - GAP * (k - 1)) / k)       # as the dates
    step = rh + (bottom - top - k * rh) / (k - 1)
    lw, x = R.span24(0, 6)[1], R.colx24(7)
    w = R.RIGHT - x - 0.5
    got = _row_sizes(steps, lambda st, zl, zd: [_b(st.owner, zl, TC.ACCENT_1, True, st.prov, heading=True)] + (
        [_b(st.timing, zd, TC.TEXT_2, prov=st.prov, before=3)] if st.timing else []), w, lw, rh, (28, 20, 16))
    if not got:
        return False
    heads, rows, _ends = got
    for j in range(k):
        y = top + j * step
        _put(ctx, sl, n, R.LEFT, y, lw, rh, f"When{j + 1}", heads[j], MSO_ANCHOR.MIDDLE)
        _tile(ctx, sl, n, x, y, R.RIGHT - x, rh, TC.BACKGROUND_2, f"OwnerAction{j + 1}", rows[j])
    return True


# ------------------------------------------------------------------ the first step large, the rest beside it
def _panel(ctx, sl, n, steps, top, bottom) -> bool:
    from . import render as R
    k = len(steps)
    if not 3 <= k <= 5 or not steps[0].points:
        return False
    pw = R.span24(0, 9)[1]
    w, x = pw - 0.6, R.colx24(10)
    first, high, cw = steps[0], bottom - top, R.RIGHT - x
    end = lambda st, z, c: [_b(t, z, c, b, st.prov) for t, b in ((st.owner, True), (st.timing, False)) if t]        # noqa: E731
    line = lambda st, z: [_b(" · ".join(t for t in (st.owner, st.timing) if t), z, TC.TEXT_2, True, st.prov)] if st.owner or st.timing else []        # noqa: E731
    rh = (high - GAP * (k - 2)) / (k - 1)
    tall = rh >= SP.HOLLOW_MIN                              # a tall card has who and when at its foot, a low one under its words
    for za, zd in ((28, 20), *SIZES):
        rows = [[_b(f"{j + 2:02d}   {st.action}", za, bold=True, prov=st.prov, heading=True), *[dict(p, space_before=4) for p in _points(st, zd)]]
                + ([] if tall else [dict(b, space_before=5) for b in line(st, zd)]) for j, st in enumerate(steps[1:])]
        low = zd / 72 * 1.35 + 0.3 if tall and any(line(st, zd) for st in steps[1:]) else 0
        if all(_fits(b, cw - 0.5) for b in rows) and max(R._need(b, cw - 0.5, 0.94) for b in rows) <= rh - low - (0.3 if tall else 0.12) \
                and all(R._need_w(b["text"], zd, True) < 0.94 * (cw - 0.5) for st in steps[1:] for b in line(st, zd)) \
                and (zd == SIZES[-1][1] or not _runs_on(_points(first, zd), w)):          # the dark panel sets the same size
            break
    else:
        return False
    for zt, zb in ((28, 20), (28, 16), (20, 16), (20, 14)):
        head = [_b(first.action, zt, TC.BACKGROUND_1, True, first.prov, heading=True)]
        body = _points(first, max(zb, zd), TC.BACKGROUND_2)
        foot = end(first, max(zb, zd), TC.BACKGROUND_1)
        hh, bh, fh = R._need(head, w, 0.94), R._need(body, w, 0.94), R._need(foot, w, 0.94) + 0.2 if foot else 0
        if _fits(head + body + foot, w) and (zb == 14 or not _runs_on(body, w)) and 0.35 + 0.65 + hh + 0.2 + bh + 0.3 + fh + 0.25 <= high:
            break
    else:
        return False
    R._fill(sl, R.LEFT, top, pw, high, TC.TEXT_2, "ov_StepPanel1")
    y = top + 0.35
    _put(ctx, sl, n, R.LEFT + 0.3, y, w, 0.6, "role_numeral_1", [_b("01", 28, TC.BACKGROUND_1, True, heading=True)])
    _put(ctx, sl, n, R.LEFT + 0.3, y + 0.65, w, hh, "Lead1", head)
    _put(ctx, sl, n, R.LEFT + 0.3, y + 0.85 + hh, w, bh, "LeadDetail1", body)
    if foot:
        R._rule(sl, R.LEFT + 0.3, bottom - fh - 0.2, w, TC.ACCENT_1, 1.0, "StepRule1")
        _put(ctx, sl, n, R.LEFT + 0.3, bottom - fh - 0.08, w, fh - 0.12, "LeadWhen1", foot)
    for j, blocks in enumerate(rows):
        y = top + j * (rh + GAP)
        if tall:
            _card(ctx, sl, n, x, y, cw, rh, j + 2, "Action", blocks, line(steps[j + 1], zd), low)
        else:
            R._fill(sl, x, y, cw, rh, TC.BACKGROUND_2, f"ov_StepBand{j + 2}")
            _put(ctx, sl, n, x + 0.25, y, cw - 0.5, rh, f"Action{j + 2}", blocks, MSO_ANCHOR.MIDDLE)
    return True


_SETS = {"columns": _columns, "dates": _dates, "owners": _owners, "panel": _panel}


# ------------------------------------------------------------------ one decision
def _one(ctx, sl, n, steps, top, bottom) -> bool:
    """The ask in large type, and beside it who decides and by when."""
    from . import render as R
    st = steps[0]
    side = [(label(k, st.action), v) for k, v in (("who", st.owner), ("when", st.timing)) if v]
    pw = R.span24(0, 15)[1] if side else R.RIGHT - R.LEFT
    w, f = pw - 0.9, None
    path = R._font("head", True)
    for zb in (20, 16):
        body = _points(st, zb)
        bh = R._need(body, min(w, 8.4), 0.94) if body else 0
        f = fit_words(st.action, w, path, (44, 40, 36, 32, 28), 4)
        hh = f.lines * R._pitch(f.size, 1.1) / 72 + 0.06
        if hh + bh + 1.25 <= bottom - top:
            break
    else:
        return False
    R._fill(sl, R.LEFT, top, pw, bottom - top, TC.BACKGROUND_2, "ov_AskPanel")
    y = top + (bottom - top - hh - (0.25 + bh if body else 0) - 0.3) / 2 + 0.3
    R._fill(sl, R.LEFT + 0.5, y - 0.3, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "AskBar")      # as over the title of a cover
    box = _put(ctx, sl, n, R.LEFT, y, pw, hh, "role_numeral_Ask",
               [dict(_b(t, f.size, bold=True, prov=st.prov, heading=True), line_spacing=1.1) for t in (f.said or (f.text,))], inset=0.5)
    box.text_frame.margin_right = Inches(pw - 0.5 - f.width)
    if body:
        box = _put(ctx, sl, n, R.LEFT, y + hh + 0.25, pw, bh, "AskDetail", body, inset=0.5)
        box.text_frame.margin_right = Inches(pw - 0.5 - min(w, 8.4))
    x = R.LEFT + pw + R.GUT
    for i, (head, said) in enumerate(side):
        h, sw = (bottom - top - R.GUT * (len(side) - 1)) / len(side), R.RIGHT - x
        g = fit_words(said, sw - 0.6, R._font("body", True), (28, 24, 20), 3)
        blocks = [_b(head, 14, TC.BACKGROUND_1)] + [_b(t, g.size, TC.BACKGROUND_1, True, st.prov, 4 if j == 0 else 0) for j, t in enumerate(g.said or (g.text,))]
        _tile(ctx, sl, n, x, top + i * (h + R.GUT), sw, h, TC.TEXT_2 if i == 0 else TC.ACCENT_1, f"AskWho{i + 1}", blocks, 0.3, sw - 0.3 - g.width)
    return True


# ------------------------------------------------------------------ the page after it
def end_page(ctx, s, sl, n) -> None:
    """The last page (a thank-you, a contact line): the words of the end on the marks the deck opened with."""
    from . import chrome as CH
    from . import render as R
    look = OP.LOOKS["dark"]
    title, sub = OP._said(s)
    a = OP._Art(sl)
    a.rect(0, 0, OP.W, OP.H, TC.TEXT_2, name="ov_CoverField")
    a.poly([(OP.W, 0)] + OP._arc(OP.W, 0, 4.6, 90, 180), TC.TEXT_2, 0.12)
    a.poly([(OP.W, 0)] + OP._arc(OP.W, 0, 2.7, 90, 180), TC.ACCENT_1)
    f = fit_words(title, 9.6, R._font("head", True), look.sizes, 3)
    sf = fit_words(sub, 8.6, R._font("body"), (20, 18, 16), 4) if sub else None
    th = f.lines * R._pitch(f.size, 1.05) / 72
    top = 3.9 - (0.35 + th + (0.2 + OP.sub_height(sf) if sf else 0)) / 2
    R._fill(sl, R.LEFT, top, R.span24(0, 1)[1], 0.06, TC.ACCENT_1, "CoverBar")
    OP.set_title(ctx, s, sl, n, f, R.LEFT, top + 0.35, 9.6, TC.BACKGROUND_1, PP_ALIGN.LEFT)
    OP.set_subtitle(ctx, s, sl, n, sub, sf, R.LEFT, top + 0.35 + th + 0.2, 9.6, TC.BACKGROUND_2)
    OP._foot(sl, s, OP.replace(look, foot=(R.LEFT, 6.5, 8.0)))
    CH._cover_logos(sl, R.LEFT + 0.2, 0.6, plate=True)
    CH.top_row(ctx, s, sl, light=True, left_at=(R.LEFT, 0.12))
