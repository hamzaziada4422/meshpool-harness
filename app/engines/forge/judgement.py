"""Judgement pages: options scored against criteria (Harvey balls), the 2x2 with its plotted points, SWOT, and the risk
columns that stand in for a challenge matrix. The slide shows what the writer gave: no score turned into another, a key
for every mark, the winner marked where the writer names one, a point where its values put it.

parts.py calls these like its own parts (draw(ctx, sl, n, part, box, look, i, s, card)); diagrams/riskmap.py shares the axes.
"""
from __future__ import annotations

import re
from itertools import product

from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN

from . import house as HS
from . import parts as P
from . import render as R
from .axisway import is_end, turned
from .pick import named_row, picked  # noqa: F401 - (named_row: the tests ask for it here)

# ------------------------------------------------------------------ the few words the engine writes itself

WORDS_AR = {"Low": "منخفض", "High": "مرتفع", "Medium": "متوسط", "Weak": "ضعيف", "Strong": "قوي", "Weight": "الوزن",
            "Weighted score": "النتيجة المرجحة", "Total": "الإجمالي", "Not scored": "لم يقيّم", "Likelihood": "الاحتمال",
            "Impact": "الأثر", "Risk level": "مستوى الخطر", "Risk": "الخطر", "Response": "الإجراء", "Owner": "المسؤول",
            "Helpful": "مفيد", "Harmful": "ضار", "Inside": "داخلي", "Outside": "خارجي",
            "Also scored": "معايير أخرى", "Strengths": "نقاط القوة", "Weaknesses": "نقاط الضعف", "Opportunities": "الفرص", "Threats": "التهديدات"}


def say(word: str, s, near: str = "") -> str:
    """An engine word in the slide's own language: Arabic on a slide whose title (or the part's own words) reads right
    to left. The words were English on Arabic slides."""
    from .common import is_rtl
    title = P._plain(str((s or {}).get("title") or ""))
    return WORDS_AR.get(word, word) if is_rtl(title or near) else word


def word_w(text, size, bold=False) -> float:
    """The width to keep for words set on one line. Arabic is measured in the bundled font, and the font that stands in for
    it on another computer can be a third wider: a label cut to the measured width broke inside its word."""
    from .common import ARABIC
    return R._need_w(text, size, bold) * (1.35 if ARABIC.search(text or "") else 1.0)


# ------------------------------------------------------------------ axes of a matrix

def _two_ends(a: str, b: str) -> bool:
    """Whether "a to b" after an axis's name says its two ends: "low to high", "60 to 10", "0% to 20%". "1 to 5" is the scale
    its values are scored on, and "$ to build" is neither."""
    if (x := quantity(a)) and (y := quantity(b)):
        return x[0] * x[1] > y[0] * y[1] or not (_bare([a]) and _bare([b]))
    return is_end(a) and is_end(b)


def axis(v, s, default: str = "") -> tuple[str, str, str]:
    """(name, low end, high end) of an axis given as text or as {label, low, high}. "Ease, hard -> easy" says all three,
    and so does "Ease, hard to easy": typed arrows are set as words before a slide is drawn."""
    if isinstance(v, dict):
        lab = P._txt({k: v.get(k) for k in ("text", "title", "label")}) or default
        lo, hi = P._txt(v.get("low")), P._txt(v.get("high"))
    else:
        lab, lo, hi = P._txt(v) or default, "", ""
        m = re.match(r"^(.*?)\s*[,،:(]\s*([^,،:()]+?)\s*(->|→|=>|\bto\b|\bإلى\b)\s*([^,:()]+?)\s*\)?\s*$", lab)
        if m and m.group(1).strip() and (m.group(3) not in ("to", "إلى") or _two_ends(m.group(2), m.group(4))):
            lab, lo, hi = m.group(1).strip(), *(w[:1].upper() + w[1:] for w in (m.group(2), m.group(4)))
    return lab, lo or say("Low", s, lab), hi or say("High", s, lab)


END_MAX = 1.25          # inches the words at the ends of the upright axis may take beside the matrix


class Axes:
    """The room two axes take round a matrix, and their drawing: the upright one with its name on top and its ends beside
    it, the level one under it. `inner` is the box the matrix itself is drawn in."""

    def __init__(self, box, xa, ya):
        self.x, self.y, self.w, self.h = box
        self.xa, self.ya = xa, ya
        self.size = R.bump(10, 0.5)
        self.name = R.bump(11, 0.5)
        ends = ya[1:]
        long_ = max(word_w(t, self.size, True) for t in ends)
        word = max(word_w(wd, self.size, True) for t in ends for wd in t.split() or [""])
        self.ew = max(min(long_, END_MAX), word) + 0.06
        self.gw = self.ew + 0.2 if ya[0] else 0.0
        self.top = 0.3 if ya[0] else 0.0
        self.lw = max(word_w(t, self.size, True) for t in xa[1:]) + 0.1
        iw = self.w - self.gw
        self.two = bool(xa[0]) and 2 * self.lw + word_w(xa[0], self.name, True) + 0.2 > iw     # the name under its ends
        self.lw = min(self.lw, iw / 2 - 0.05)
        self.lh = R._need([{"text": max(xa[1:], key=len), "size": self.size, "bold": True}], self.lw) if xa[0] else 0.0
        self.bot = 0.16 + self.lh + (0.24 if self.two else 0.0) if xa[0] else 0.0
        self.inner = (self.x + self.gw, self.y + self.top, iw, self.h - self.top - self.bot)

    def draw(self, sl, i, pre):
        qx, qy, qw, qh = self.inner
        end = {"size": self.size, "bold": True, "numbers": False}
        if self.ya[0]:
            R._write(R._box(sl, qx, self.y, qw, self.top - 0.04, f"ov_{pre}YLabel{i}", MSO_ANCHOR.BOTTOM),
                     [{"text": self.ya[0], "size": self.name, "bold": True, "numbers": False}])
            P._vline(sl, qx - 0.07, qy, qh, TC.TEXT_1, 0.75, f"ov_{pre}YAxis{i}", arrow=True)
            for t, tag, anc in ((self.ya[2], "High", MSO_ANCHOR.TOP), (self.ya[1], "Low", MSO_ANCHOR.BOTTOM)):
                hh = R._need([dict(end, text=t)], self.ew)
                R._write(R._box(sl, self.x, qy if tag == "High" else qy + qh - hh, self.ew, hh, f"ov_{pre}Y{tag}{i}", anc),
                         [dict(end, text=t, align=PP_ALIGN.RIGHT)])
        if self.xa[0]:                                   # clear of the arrow's head, 0.15 in tall
            by = qy + qh + 0.07
            P._arrow(R._rule(sl, qx, by, qw, TC.TEXT_1, 0.75, f"ov_{pre}XAxis{i}"))
            ty = by + 0.09
            R._write(R._box(sl, qx, ty, self.lw, self.lh, f"ov_{pre}XLow{i}"), [dict(end, text=self.xa[1])])
            R._write(R._box(sl, qx + qw - self.lw, ty, self.lw, self.lh, f"ov_{pre}XHigh{i}"),
                     [dict(end, text=self.xa[2], align=PP_ALIGN.RIGHT)])
            x, w = (qx, qw) if self.two else (qx + self.lw, qw - 2 * self.lw)
            R._write(R._box(sl, x, ty + (self.lh if self.two else 0), w, 0.24, f"ov_{pre}XLabel{i}"),
                     [{"text": self.xa[0], "size": self.name, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}])


def tinted(shp, slot, light: float):
    """The shape filled with a lighter tone of a theme colour."""
    shp.fill.solid()
    shp.fill.fore_color.theme_color = slot
    if light:
        shp.fill.fore_color.brightness = light
    return shp


# ------------------------------------------------------------------ options against criteria

def _num(v):
    if isinstance(v, bool):
        return None
    try:
        return float(str(v).strip().replace(",", "").replace("−", "-").rstrip("%").strip())
    except (TypeError, ValueError):
        return None


_SCALE = re.compile(r"(?i)\b(\d{1,3})\s*(?:to|-|–|—|إلى)\s*(\d{1,3})\b")
_COUNTED = re.compile(r"(?i)\b(?:years?|quarters?|months?|weeks?|days?|phases?|steps?|waves?|options?|sites?|lots?|items?|pages?|top|q)\s*$")
_LASTS = re.compile(r"(?i)\s*(?:years?|quarters?|months?|weeks?|days?|hours?|minutes?|people|options?|sites?)\b")
_BEST = re.compile(r"(?i)\b(\d{1,3})\s*(?:=|is)\s*(?:the\s+)?(best|strong(?:est)?|high(?:est)?|excellent|full|أفضل|قوي)")
_ENDS = re.compile(r"((?<!\d)[-−+]?\d{1,3})\s*=\s*([^\d,;()=]+?)\s*(?=[,;()]|\bto\b|\band\b|إلى|[–-]|\d|$)")
_GOOD = re.compile(r"(?i)\b(?:best|strong\w*|excellent|good|low\w* risk|أفضل|قوي)\b")
_BAD = re.compile(r"(?i)\b(?:worst|weak\w*|poor|bad|high\w* risk|أسوأ|ضعيف)\b")


def _named_ends(text) -> dict[float, str]:
    """{score: the word for it} of a line such as "1 = low risk to 5 = high risk"."""
    return {float(m.group(1).replace("−", "-")): m.group(2).strip() for m in _ENDS.finditer(P._plain(text))}


def stated_scale(text) -> tuple[float | None, float | None]:
    """(lowest, highest) score a text states: "scored 1-10", "1 = weak, 5 = strong", "4 = best" (its lowest is not said)."""
    text = P._plain(text)
    for m in _SCALE.finditer(text):                      # "Years 1-3" and "options 1-4" count things, "2-3 months" is a time
        if not (_COUNTED.search(text[:m.start()]) or _LASTS.match(text[m.end():])):
            return float(m.group(1)), float(m.group(2))
    ends = _named_ends(text)
    if len(ends) > 1:
        return min(ends), max(ends)
    return (None, float(m.group(1))) if (m := _BEST.search(text)) else (None, None)


def scale_ends(part, scale) -> tuple[str, str, bool]:
    """(word for the lowest score, word for the highest, is the lowest the best), as the heading says them: "1 = low risk to
    5 = high risk". Empty when it does not."""
    at = _named_ends(P._txt(part.get("heading")))
    lo, hi = at.get(float(scale[0]), ""), at.get(float(scale[1]), "")
    cap = lambda t: t[:1].upper() + t[1:]                                          # noqa: E731
    return cap(lo), cap(hi), bool(lo and _GOOD.search(lo) or hi and _BAD.search(hi))


# scores given as words, in five steps
LEVELS = {0: ("none", "very low", "very poor", "very weak"),
          1: ("low", "weak", "poor", "bad", "no", "✗", "✘", "○", "منخفض", "منخفضة", "ضعيف", "ضعيفة", "لا"),
          2: ("medium", "moderate", "partial", "partly", "fair", "average", "mixed", "◐", "متوسط", "متوسطة", "جزئي", "جزئيا"),
          3: ("high", "strong", "good", "yes", "✓", "✔", "●", "مرتفع", "مرتفعة", "عالي", "عالية", "عال", "قوي", "قوية", "جيد", "جيدة", "نعم"),
          4: ("very high", "very strong", "very good", "excellent", "full", "ممتاز", "ممتازة")}
_LEVEL = {w: k for k, ws in LEVELS.items() for w in ws}
_BLANK = ("", "none", "n/a", "na", "-", "–", "—", "?", "tbd", "nan", "null")


def word_scores(rows) -> dict[int, str] | None:
    """{level: the writer's word for it} when every score of a grid is a word ("High", "Low"), else None."""
    said: dict[int, list] = {}
    for r in rows:
        for v in r.get("scores") or []:
            w = str("" if v is None else v).strip()
            if w.lower() in _LEVEL and not (v is None):
                said.setdefault(_LEVEL[w.lower()], [])
                if w.lower() not in [x.lower() for x in said[_LEVEL[w.lower()]]]:
                    said[_LEVEL[w.lower()]].append(w)
            elif w.lower() not in _BLANK:
                return None
    if not said or set(said) == {0}:                     # "none" alone says that nothing was scored
        return None
    return {k: " / ".join(x[:1].upper() + x[1:] for x in said[k]) for k in sorted(said)}


def score_scale(part: dict, scores: list) -> tuple[float, float, bool]:
    """(lowest, highest, percent) of a grid's scores: what the writer states ("scale", or "1 to 5" in the heading), else
    the smallest usual scale that holds every number: 0-1 shares, 0-4, 1-5, 0-10, percent."""
    nums = [f for v in scores if not str(v).strip().endswith("%") for f in [_num(v)] if f is not None]
    if not nums:
        return 0.0, 100.0, True
    sc = part.get("scale")
    head = " ".join(P._txt(part.get(k)) for k in ("heading", "unit", "caption"))
    lo = hi = None
    if isinstance(sc, dict):
        lo, hi = _num(sc.get("min", sc.get("from"))), _num(sc.get("max", sc.get("to")))
    elif isinstance(sc, list) and len(sc) >= 2:
        lo, hi = _num(sc[0]), _num(sc[-1])
    elif sc is not None:
        head = f"{sc} {head}"
    if hi is None:
        lo, hi = stated_scale(head)
    if hi is not None and hi > max(lo if lo is not None else 0.0, 0.0) and max(nums) <= hi and min(nums) >= (lo or 0.0):
        lo = lo if lo is not None else 1.0 if hi == 5 and min(nums) >= 1 else 0.0
        return lo, hi, hi in (1, 100)
    top = max(nums)
    if lo is None and hi is not None and hi <= min(nums) < top and _GOOD.search(_named_ends(head).get(hi, "")):
        return hi, top, False                            # ranks, "1 = best": the scale runs from the best to the last place given
    if min(nums) < 0:                                    # -2 to +2: the middle is a half-full ball, not an empty one
        a = next((v for v in (1, 2, 3, 5, 10, 100) if v >= max(top, -min(nums))), max(top, -min(nums)))
        return -float(a), float(a), False
    if top <= 1 and any(f != int(f) for f in nums):
        return 0.0, 1.0, True
    if top <= 4:
        return 0.0, 4.0, False
    if top <= 5:
        return (1.0 if min(nums) >= 1 else 0.0), 5.0, False
    return (0.0, 10.0, False) if top <= 10 else (0.0, 100.0, True)


def fill_of(v, scale) -> int | None:
    """How full the ball of one score is, in percent; None when no score was given. Drawn as it is: 3.5 of 4 was rounded to
    a full ball and 90% too, and "n/a" came out as the empty ball of the worst score."""
    f = _num(v)
    if f is None:
        return None
    lo, hi, _pct = scale
    if str(v).strip().endswith("%"):
        lo, hi = 0.0, 100.0
    p = 100.0 * (f - lo) / (hi - lo)
    p = max(0.0, min(100.0, p))
    return 100 if p == 100 else 0 if p == 0 else max(1, min(99, int(p + 0.5)))


def _wedge(sl, cx, cy, d, pct, name, alt):
    """A Harvey ball: a ring and a native pie wedge filled from 12 o'clock; 100 is a full disc."""
    full = pct >= 100
    ring = P._shape(sl, MSO_SHAPE.OVAL, cx - d / 2, cy - d / 2, d, d, f"ov_{name}",
                    fill=TC.TEXT_2 if full else TC.BACKGROUND_1, line=TC.TEXT_2, weight=1.0)
    R._alt(ring, alt)
    if 0 < pct < 100:
        pie = P._shape(sl, MSO_SHAPE.PIE, cx - d / 2, cy - d / 2, d, d, f"ov_{name}_fill", fill=TC.TEXT_2)
        pie.adjustments[0] = 270.0 * 60000 / 100000
        pie.adjustments[1] = (270.0 + 360.0 * pct / 100) % 360 * 60000 / 100000


def _given(v, scale) -> str:
    """A score as the writer gave it, for the words beside its ball: a share of 1 reads as a percentage."""
    t, f = str(v).strip(), _num(v)
    if t.endswith("%"):
        return t
    _lo, hi, pct = scale
    return f"{f:g}" if not pct else f"{f * 100:.0f}%" if hi <= 1 else f"{f:g}%"


def _weights(part, crit_raw) -> list[float] | None:
    w = part.get("weights")
    if isinstance(w, dict):
        by = {P._plain(str(k)).strip().lower(): v for k, v in w.items()}
        w = [by.get(P._plain(P._txt(c)).strip().lower()) for c in crit_raw]
    if not isinstance(w, list):
        w = [c.get("weight") if isinstance(c, dict) else None for c in crit_raw]
    w = [_num(x.get("value", x.get("weight")) if isinstance(x, dict) else x) for x in w]
    return w if len(w) == len(crit_raw) and all(x is not None and x >= 0 for x in w) and sum(w) > 0 else None


def weight_words(w: list[float]) -> list[str]:
    """Weights that add up to 100 (or to 1) as shares; others as they stand."""
    t = sum(w)
    if abs(t - 100) < 0.6 or abs(t - 1) < 0.006:
        k = 1 if t > 2 else 100
        return [f"{round(x * k, 1):g}%" for x in w]
    return [f"×{x:g}" for x in w]


def on_scale(v, scale) -> float | None:
    """A score as a number of the grid's own scale: "80%" beside scores of 0 to 4 is 3.2, never 80."""
    f = _num(v)
    if f is None or not str(v).strip().endswith("%"):
        return f
    return scale[0] + (scale[1] - scale[0]) * f / 100


def _means(rows, w, read) -> list[float | None]:
    """The average of each row over every criterion, by the weights; None for a row with a score missing (an average over
    the criteria that are left does not compare)."""
    out = []
    for r in rows:
        v = [read(x) for x in (list(r.get("scores") or []) + [None] * len(w))[:len(w)]]
        out.append(None if any(x is None for x, k in zip(v, w) if k) else sum((x or 0) * k for x, k in zip(v, w)) / sum(w))
    return out


def _total_words(tot, pct: bool) -> list[str]:
    k = 100 if pct and max([t for t in tot if t is not None] or [2]) <= 1 else 1
    have = [round(t * k + 1e-9, 6) for t in tot if t is not None]
    dec = next((d for d in (0 if pct else 1, 1, 2) if len({round(t + 1e-9, d) for t in have}) == len(set(have))), 2)
    return ["–" if t is None else f"{t * k + 1e-9:.{dec}f}" + ("%" if pct else "") for t in tot]


def harvey_rows(part) -> list[dict]:
    return [r if isinstance(r, dict) else {"label": str(r[0]), "scores": list(r[1:])} if isinstance(r, (list, tuple)) and r
            else {"label": str(r)} for r in part.get("rows") or []]


CRIT_MAX = 10             # criteria a grid the width of the page holds


def harvey_plan(part, most: int = CRIT_MAX) -> dict:
    """What a grid says, worked out once for the drawing, the measuring and the strict table. The weighted score counts
    every criterion; of more than `most` the ones that weigh least are not drawn, and `left` names them."""
    raw = part.get("criteria") or part.get("columns") or []
    rows = harvey_rows(part)
    m = len(raw)
    words = word_scores(rows)
    if words:                                            # "High", "Medium", "Low": balls by the level each word stands for
        rows = [dict(r, scores=[_LEVEL.get(str(v).strip().lower()) if v is not None else None for v in r.get("scores") or []]) for r in rows]
        scale = (0.0 if 0 in words else 1.0, 4.0 if 4 in words else 3.0, False)
    else:
        scale = score_scale(part, [v for r in rows for v in (r.get("scores") or [])[:max(1, m)]])
    w = _weights(part, raw)
    tot = _total_words(_means(rows, w, lambda v: on_scale(v, scale)), scale[2]) if w and not words else []
    head, marks = "Weighted score", _means(rows, w or [1.0] * max(1, m), lambda v: fill_of(v, scale))
    if not w and rows and all(r.get("total") not in (None, "") for r in rows):     # totals the writer gives, as given
        tot, head = [P._txt(r["total"]) for r in rows], "Total"
        v = [_num(t) for t in tot]
        if all(x is not None for x in v) and max(v) > 0:
            marks = [100 * x / max(v) for x in v]
    if scale_ends(part, scale)[2]:
        marks = [None if v is None else 100 - v for v in marks]
    keep = sorted(sorted(range(m), key=lambda c: -w[c] if w else c)[:most])
    ww = weight_words(w) if w else []
    name = lambda c: P._txt(raw[c]) + (f" {ww[c]}" if ww else "")                  # noqa: E731
    at = lambda sc, c: sc[c] if c < len(sc) else None                              # noqa: E731
    return {"crit": [P._txt(raw[c]) for c in keep], "rows": [dict(r, scores=[at(r.get("scores") or [], c) for c in keep]) for r in rows],
            "scale": scale, "words": words, "weights": [ww[c] for c in keep] if ww else None, "totals": tot, "total_head": head,
            "marks": marks, "left": [name(c) for c in range(m) if c not in keep]}


def said_score(v, pl) -> str:
    """A score in the writer's own terms: its word, or its figure."""
    return pl["words"].get(v, str(v)) if pl["words"] else _given(v, pl["scale"])


def _key_marks(scale, words=None) -> list[tuple[int, str]]:
    """The levels the key shows and the score each stands for: all five where they are whole numbers of the scale, or the
    words the writer scored in."""
    if words:
        return [(fill_of(k, scale), t) for k, t in words.items()]
    lo, hi, pct = scale
    at = [(q, lo + (hi - lo) * q / 100) for q in (0, 25, 50, 75, 100)]
    if pct:
        return [(q, f"{q}%") for q, _v in at]
    if any(abs(v - round(v)) > 1e-9 for _q, v in at):
        at = [at[0], at[2], at[4]]
    return [(q, f"{v:g}") for q, v in at]


HV_KEY_H = 0.36


def harvey_h(part) -> tuple[float, float, float]:
    """(least, natural, most) height of the grid under its heading."""
    k = len(part.get("rows") or [])
    pl = harvey_plan(part)
    more = (HV_KEY_H if part.get("legend", True) else 0.0) + (0.24 if pl["weights"] else 0.0) + (0.26 if pl["left"] else 0.0)
    return 0.4 + 0.32 * k + more, 0.5 + 0.5 * k + more, 0.5 + 1.3 * k + more


def p_harvey(ctx, sl, n, part, box, look, i, s, card):
    x, y, w, h = box
    if card is not None and P.OPEN_CARDS:                # no card is seen: the rows end where the column beside them ends
        h += P.LOOKS[look]["pad"]
    pl = harvey_plan(part)
    thead = say(pl["total_head"], s)
    tw = max(0.95, max(word_w(wd, 12, True) for wd in thead.split()) + 0.2) if pl["totals"] else 0.0
    top = R.bump(13, 0.5)

    def heads(words, m):
        """(type size, label column, score column) at which every column-head word stands on one line ("Certa / inty"
        never), or size None. The labels give room before the heads go under 12 pt."""
        lw = min(2.6, max(1.2, 0.34 * w))
        for low, least in ((12, 1.2), (10, 0.95)):
            while True:
                cw = (w - lw - tw) / m
                z = next((z for z in range(int(top), low - 1, -1) if all(word_w(wd, z, True) <= cw - 0.12 for wd in words)), None)
                if z or lw <= least + 0.01:
                    break
                lw = max(least, lw - 0.1)
            if z:
                break
        return z, lw, cw
    while True:                                          # more criteria than the width holds: the lightest stand under the grid
        m = max(1, len(pl["crit"]))
        hz, lw, cw = heads([wd for c in pl["crit"] for wd in c.split()], m)
        if hz or m <= 6:
            break
        pl = harvey_plan(part, m - 1)
    crit, rows, scale, weights, tot = (pl[k] for k in ("crit", "rows", "scale", "weights", "totals"))
    if part.get("weights") and not weights:
        P._note(s, f"part {i}: the weights are not shown: one number is needed for each of the {len(crit) + len(pl['left'])} criteria")
    hz = hz or 10
    left = f"{say('Also scored', s)}: " + "; ".join(pl["left"]) if pl["left"] else ""
    head = [[{"text": c, "size": hz, "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}] for c in crit]
    if tot:
        head.append([{"text": thead, "size": min(hz, 13), "bold": True, "numbers": False, "align": PP_ALIGN.CENTER}])
    wid = [cw] * len(crit) + ([tw] if tot else [])
    hh = max([R._need(b, c - 0.08) for b, c in zip(head, wid)] or [0.3]) + 0.04
    hx = x + lw
    for c_, (b, c) in enumerate(zip(head, wid)):
        R._write(R._box(sl, hx + 0.04, y, c - 0.08, hh, f"ov_HvHead{i}_{c_ + 1}", MSO_ANCHOR.BOTTOM), b)
        hx += c
    y0 = y + hh
    if weights:                                          # what each criterion counts for, under its name
        R._write(R._box(sl, x, y0, lw - 0.1, 0.24, f"ov_HvWeightHead{i}"),
                 [{"text": say("Weight", s), "size": 12, "numbers": False, "color": TC.TEXT_2}])
        for c_, t in enumerate(weights):
            R._write(R._box(sl, x + lw + c_ * cw + 0.04, y0, cw - 0.08, 0.24, f"ov_HvWeight{i}_{c_ + 1}"),
                     [{"text": t, "size": 12, "numbers": False, "color": TC.TEXT_2, "align": PP_ALIGN.CENTER}])
        y0 += 0.24
    R._rule(sl, x, y0 + 0.04, w, TC.TEXT_1, 0.75, f"HvRule{i}")
    body_y = y0 + 0.08
    if left:                                             # on its own line at the foot: what the score counts and no column shows
        lh = R._need([{"text": left, "size": 12}], w) + 0.02
        h -= lh
        R._write(R._box(sl, x, y + h, w, lh, f"ov_HvLeft{i}"), [{"text": left, "size": 12, "numbers": False, "color": TC.TEXT_2}], ctx, n)
    key_h = HV_KEY_H if part.get("legend", True) and (y + h - body_y - HV_KEY_H) / max(1, len(rows)) >= 0.3 else 0.0
    rh = min(1.3, (y + h - body_y - key_h) / max(1, len(rows)))
    keep = rows
    while keep and rh < 0.3:
        P._note(s, f"part {i}: Harvey-ball row left out: {P._txt(keep[-1].get('label'))}")
        keep = keep[:-1]
        rh = (y + h - body_y) / max(1, len(keep))
    best = picked(part, keep, s, pl["marks"], bool(tot))
    fills = [[fill_of(v, scale) for v in ((r.get("scores") or []) + [None] * m)[:m]] for r in keep]
    shown = {v for r in fills for v in r if v is not None}
    figures = bool(shown - {q for q, _t in _key_marks(scale, pl["words"])})   # a score between two levels: its figure beside its ball
    cells = HS.consulting()                              # 0.0.42: every row a light cell under its label and one
    if cells:                                            # under its scores, white gaps between (a consulting matrix)
        rh = min(rh, 1.0)
    d = min(0.32 if cells else 0.34, rh * (0.5 if cells else 0.62), cw * (0.36 if figures else 0.55))
    ix = 0.12 if cells else 0.0
    lz = R.bump(13 if cells else 14)
    while lz > 12 and any(R._need([{"text": P._txt(r.get("label")), "size": lz, "bold": True}], lw - 0.16 - ix) > rh - 0.1
                          for r in keep):                # the labels of one grid are one size, clear of their cells' edges
        lz -= 1
    for r_, r in enumerate(keep):
        ry = body_y + r_ * rh
        on = r_ == best
        cell = None
        if cells:
            cell = P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry + 0.03, lw - 0.06, rh - 0.06, f"ov_HvCell{i}_{r_ + 1}",
                            fill=TC.ACCENT_1 if on else TC.BACKGROUND_2)
            P._shape(sl, MSO_SHAPE.RECTANGLE, x + lw, ry + 0.03, w - lw, rh - 0.06, f"ov_HvScores{i}_{r_ + 1}",
                     fill=TC.BACKGROUND_2, line=TC.ACCENT_1 if on else None, weight=1.5)
        elif on:                                         # not a band that is drawn open: the marked option keeps its field
            P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry + 0.02, w, rh - 0.04, f"ov_HvBest{i}_{r_ + 1}", fill=TC.BACKGROUND_2,
                     line=TC.ACCENT_1, weight=1.5)
        elif rh > 0.75 and r_ % 2 == 0 and card is None:    # tall rows: alternate light bands keep the eye on the row
            P._shape(sl, MSO_SHAPE.RECTANGLE, x, ry, w, rh, f"ov_HvBand{i}_{r_ + 1}", fill=TC.BACKGROUND_2)
        lb = [{"text": P._txt(r.get("label")), "size": lz, "numbers": False, "bold": on or cells,
               "color": TC.BACKGROUND_1 if on and cells else TC.TEXT_1}]
        ins = ix or (0.08 if on else 0.0)
        lb = P._fit_trim(lb, lw - 0.16 - ins, rh - 0.08, s, f"row {r_ + 1} of part {i}", ctx, n)
        if cell is not None:                             # the label is the cell's own text: it moves and edits with it
            P._in_shape(cell, lb, ctx, n, (ix, 0.02, 0.1, 0.02), MSO_ANCHOR.MIDDLE)
        else:
            R._write(R._box(sl, x + ins, ry, lw - 0.1 - ins, rh, f"ov_HvLabel{i}_{r_ + 1}", MSO_ANCHOR.MIDDLE), lb)
        for c_, f in enumerate(fills[r_]):
            cx, cy = x + lw + (c_ + 0.5) * cw, ry + rh / 2
            tag = f"{i}_{r_ + 1}_{c_ + 1}"
            if f is None:                                # not scored: said so, never the empty ball of the worst score
                R._write(R._box(sl, cx - cw / 2 + 0.04, cy - 0.13, cw - 0.08, 0.26, f"ov_HvNone{tag}", MSO_ANCHOR.MIDDLE),
                         [{"text": "–", "size": 14, "bold": True, "numbers": False, "color": TC.TEXT_2, "align": PP_ALIGN.CENTER}])
                continue
            v = r["scores"][c_]
            if figures:
                t = _given(v, scale)
                fw = word_w(t, 12) + 0.08
                cx -= (fw + 0.06) / 2
                R._write(R._box(sl, cx + d / 2 + 0.06, cy - 0.13, fw, 0.26, f"ov_HvFig{tag}", MSO_ANCHOR.MIDDLE),
                         [{"text": t, "size": 12, "numbers": False, "color": TC.TEXT_1}])
            _wedge(sl, cx, cy, d, f, f"Hv{tag}", f"Harvey ball {f}%")
        if tot:
            R._write(R._box(sl, x + w - tw, ry + 0.04, tw, rh - 0.08, f"ov_HvTotal{i}_{r_ + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": tot[r_], "size": min(18, R.bump(15)), "bold": True, "numbers": False, "align": PP_ALIGN.CENTER,
                       "color": TC.ACCENT_1 if on else TC.TEXT_1}])
        if r_ < len(keep) - 1 and not cells and not on and r_ + 1 != best:
            R._rule(sl, x, ry + rh, w, TC.ACCENT_5, 0.5, f"ov_HvRowRule{i}_{r_ + 1}")
    if key_h and keep:
        _harvey_key(sl, part, pl, any(f is None for r in fills for f in r), x, w, body_y + len(keep) * rh + 0.07, i, s)


def _harvey_key(sl, part, pl, gaps, x, w, y, i, s):
    """The scale under the grid: every level a ball can show, with the score it stands for and a word at each end."""
    sc = part.get("scale") if isinstance(part.get("scale"), dict) else {}
    lg = part.get("legend") if isinstance(part.get("legend"), dict) else {}
    near = " ".join(P._txt(r.get("label")) for r in harvey_rows(part)[:2])
    lo_, hi_, turned = scale_ends(part, pl["scale"])
    weak, strong = say("Weak", s, near), say("Strong", s, near)
    low = P._txt(sc.get("low") if isinstance(sc.get("low"), str) else lg.get("low")) or lo_ or (strong if turned else weak)
    high = P._txt(sc.get("high") if isinstance(sc.get("high"), str) else lg.get("high")) or hi_ or (weak if turned else strong)
    marks = _key_marks(pl["scale"], pl["words"])
    z, d = 12, 0.18
    ends = {} if pl["words"] else {0: f"{marks[0][1]} {low}", len(marks) - 1: f"{marks[-1][1]} {high}"}
    labs = [ends.get(k, t) for k, (_q, t) in enumerate(marks)]
    none = say("Not scored", s, near)
    need = lambda ls: sum(d + 0.06 + word_w(t, z) + 0.26 for t in ls)          # noqa: E731
    extra = word_w("–", z, True) + 0.18 + word_w(none, z) + 0.1 if gaps else 0.0
    if need(labs) + extra > w and not pl["words"]:                           # a narrow panel: the words at the two ends, the levels between
        labs = [""] * len(marks)
        lead = [(low, 0.08)]
    else:
        lead = []
    tw = sum(word_w(t, z) + 0.12 for t, _g in lead) + need(labs) + (word_w(high, z) + 0.1 if lead else 0) + extra
    cx = x + max(0.0, w - tw + (0.0 if gaps or lead else 0.18))      # the last word ends with the grid

    def word(t, name, bold=False):
        nonlocal cx
        ww = word_w(t, z, bold) + 0.08
        R._write(R._box(sl, cx, y, ww, 0.26, name, MSO_ANCHOR.MIDDLE),
                 [{"text": t, "size": z, "bold": bold, "numbers": False, "color": TC.TEXT_2}])
        cx += ww
    if lead:
        word(low, f"ov_HvKey{i}_low")
        cx += 0.04
    for k, ((q, _t), t) in enumerate(zip(marks, labs)):
        _wedge(sl, cx + d / 2, y + 0.13, d, q, f"HvKeyBall{i}_{k + 1}", f"Key: {ends.get(k, marks[k][1])} ({q}%)")
        cx += d + 0.06
        if t:
            word(t, f"ov_HvKey{i}_{k + 1}")
        cx += 0.18 if t else 0.08
    if lead:
        word(high, f"ov_HvKey{i}_high")
        cx += 0.14
    if gaps:
        word("–", f"ov_HvKey{i}_none", True)
        cx += 0.06
        word(none, f"ov_HvKey{i}_none_word")


# ------------------------------------------------------------------ 2x2

LEVEL_WORDS = {"low": 1.0, "medium": 2.0, "med": 2.0, "mid": 2.0, "high": 3.0}
POINTS_MAX = 14
DOT = 0.2
# what a unit makes of its number, so that "$300K" lies below "$2.4M" and "8 weeks" below "6 months" (times in days)
UNITS = {f: ws.split() for f, ws in ((1e3, "k thousand ألف آلاف"), (1e6, "m mn mm million millions مليون ملايين"),
                                     (1e9, "b bn billion billions مليار مليارات"), (1e12, "t tn trillion trillions تريليون"),
                                     (1 / 1440, "min mins minute minutes دقيقة دقائق"), (1 / 24, "h hr hrs hour hours ساعة ساعات"),
                                     (1.0, "d day days يوم أيام"), (7.0, "w wk wks week weeks أسبوع أسابيع"),
                                     (30.4, "mo mos month months شهر أشهر شهور شهرا"), (91.3, "quarter quarters"),
                                     (365.0, "y yr yrs year years سنة سنوات عام أعوام"))}
_FACTOR = {w: f for f, ws in UNITS.items() for w in ws}
_QTY = re.compile(r"[^\d(−.-]*(\()?[^\d−.-]*([−-])?[^\d.]*?(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(?:(%|[^\W\d_]+)[^\d]*|(?:/|of|out of|من)\s*\d+|[^\d]*)")


def quantity(v) -> tuple[float, float] | None:
    """(number, what its unit multiplies it by) of a value as it is written: "$2.4M" is (2.4, 1e6), "5 of 10" is (5, 1).
    None when it is no single number ("10-20")."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v), 1.0
    m = _QTY.fullmatch(P._plain(v).strip())
    if not m:
        return None
    n = float(m.group(3).replace(",", "")) * (-1 if m.group(1) or m.group(2) else 1)
    return n, _FACTOR.get((m.group(4) or "").lower(), 1.0)


def _pos(v):
    q = quantity(v)
    return q[0] * q[1] if q else LEVEL_WORDS.get(str(v).strip().lower())


def points_of(part, qs) -> list[dict]:
    """The things to plot: "points" of the part, and items of a quadrant that carry an x and a y."""
    out = []
    for p in part.get("points") or []:
        if isinstance(p, dict) and _pos(p.get("x")) is not None and _pos(p.get("y")) is not None:
            out.append(dict(p, _x=_pos(p["x"]), _y=_pos(p["y"]), _q=None))
    for j, q in enumerate(qs):
        for it in q.get("items") or []:
            if isinstance(it, dict) and it.get("x") is not None and it.get("y") is not None and \
                    _pos(it["x"]) is not None and _pos(it["y"]) is not None:
                out.append(dict(it, _x=_pos(it["x"]), _y=_pos(it["y"]), _q=j))
    return out


def _is_point(it) -> bool:
    return isinstance(it, dict) and it.get("x") is not None and it.get("y") is not None and _pos(it["x"]) is not None \
        and _pos(it["y"]) is not None


def runs_down(ax: tuple[str, str, str], raw) -> bool:
    """Whether an axis (name, low end, high end) runs from the most to the least of its measure, in figures ("60 -> 10") or
    in words ("High -> Low")."""
    lo, hi = quantity(ax[1]), quantity(ax[2])
    if lo and hi and lo[0] * lo[1] != hi[0] * hi[1]:
        return lo[0] * lo[1] > hi[0] * hi[1]
    return turned(*ax, any(quantity(v) for v in raw))


def _ends(ax, raw) -> tuple[float | None, float | None]:
    """The stated ends of an axis, the smaller first, in the values' own measure. Ends and values may carry the unit differently: an axis that
    ends at "$3M" with points at 1.2, or one that ends at 3 with points at "$1.2M"."""
    lo, hi = (quantity(v) for v in (ax.get("min"), ax.get("max")))
    lo, hi = lo or quantity(ax.get("low")), hi or quantity(ax.get("high"))
    got = [q for v in raw for q in [quantity(v)] if q]
    if lo is None or hi is None or not got:
        return None, None
    lo, hi = sorted((lo, hi), key=lambda q: q[0] * q[1])
    most, unit = max(n * f for n, f in got), max(f for _n, f in got)
    a, b = lo[0] * lo[1], hi[0] * hi[1]
    if unit == 1 != hi[1] and most <= hi[0]:             # bare values on an axis with a unit
        return a / hi[1], hi[0]
    if hi[1] == 1 != unit and most > b:                  # values with a unit on a bare axis
        return lo[0] * unit, b * unit
    return a, b


def _bare(raw) -> bool:
    """Only plain numbers: a score. "62%" and "$3" are measures, which no scale of scores holds."""
    return all(isinstance(v, (int, float)) or re.fullmatch(r"\s*\d+(?:\.\d+)?\s*(?:(?:/|of|out of|من)\s*\d+)?\s*", str(v)) for v in raw)


def _said_scale(text: str, vals) -> tuple[float, float] | None:
    """The scale a text states ("scored 1-10", "4 = best", "5 of 10"), when it holds every value."""
    lo, hi = stated_scale(text)
    if hi is None and (m := re.search(r"(?i)\d\s*(?:/|of|out of|من)\s*(\d{1,3})\b", text)):
        hi = float(m.group(1))
    if hi is not None and lo is None:
        lo = 1.0 if hi in (3, 5) and min(vals) >= 1 else 0.0
    return (lo, hi) if hi is not None and lo < hi and lo <= min(vals) and max(vals) <= hi else None


def _scored(lo: float, hi: float) -> tuple[float, float]:
    """The field of a scale of scores: from 1, each score has a step of its own, so 1 is not on the edge."""
    return (lo - 0.5, hi + 0.5) if lo == 1 else (lo, hi)


def _guess(vals) -> tuple[float, float] | None:
    """The usual scale that a set of plain numbers is on."""
    a, b = min(vals), max(vals)
    whole = all(v == int(v) for v in vals)
    if a >= 0 and b <= 1:
        return 0.0, 1.0
    if a >= 1 and b <= 5 and whole:
        return _scored(1.0, 3.0 if b <= 3 else 5.0)
    if a >= 0 and b <= 10 and b > 5:
        return 0.0, 10.0
    return (0.0, 100.0) if 0 <= a < 50 < b <= 100 else None


def _spans(part, pts, s) -> list[tuple[float, float, float]]:
    """(low end, middle line, high end) of the two axes: the ends an axis states in figures, else the scale the slide states,
    else the scale the values are on (one for both axes when both are scores), else the values' own range with air. The
    middle line moves to part what the writer put on its two sides when it can. An axis that runs from high to low comes
    out as (highest, middle, lowest)."""
    axes = [part.get("x_axis") or part.get("x"), part.get("y_axis") or part.get("y")]
    named = [axis(a or "", s) for a in axes]
    raw = [[p[k] for p in pts] for k in ("x", "y")]
    vals = [[p[k] for p in pts] for k in ("_x", "_y")]
    about = " ".join(P._txt(part.get(k)) for k in ("scale", "heading", "unit", "caption")) + " " + P._txt((s or {}).get("subtitle"))
    bare = [_bare(r) for r in raw]
    said = [None, None]
    for k in (0, 1):
        lo, hi = _ends(dict(axes[k] if isinstance(axes[k], dict) else {}, low=named[k][1], high=named[k][2]), raw[k])
        if lo is not None and lo < hi and lo <= min(vals[k]) and max(vals[k]) <= hi:
            said[k] = lo, hi
        elif bare[k]:
            own = " ".join([P._txt(axes[k]), *(str(v) for v in raw[k])])
            got = _said_scale(own, vals[k]) or _said_scale(about, vals[k])
            said[k] = _scored(*got) if got else None
    both = vals[0] + vals[1]
    one = _guess(both) if all(bare) and said == [None, None] and max(both) <= 10 and min(map(max, vals)) > 1 and \
        all(v == int(v) for v in both) else None
    out = []
    for k, (key, near, far) in enumerate((("_x", (0, 2), (1, 3)), ("_y", (2, 3), (0, 1)))):
        a, b = min(vals[k]), max(vals[k])
        air = 0.15 * ((b - a) or abs(b) or 1.0)
        lo, hi = said[k] or one or _guess(vals[k]) or (a - air, b + air)
        ax = axes[k] if isinstance(axes[k], dict) else {}
        first, last = _pos(ax.get("min")), _pos(ax.get("max"))
        down = runs_down(named[k], raw[k]) if first is None or last is None or first <= last else True
        if down:
            near, far = far, near
        mid = next((_pos(ax[q]) for q in ("mid", "middle", "split", "threshold") if ax.get(q) is not None and _pos(ax[q]) is not None), None)
        if mid is None or not lo < mid < hi:
            mid = 1.0 if 0 < lo < 1 < hi and abs(lo * hi - 1) < 0.02 else (lo + hi) / 2      # "10x -> 0.1x" parts at 1x
            nr, fr = ([p[key] for p in pts if p["_q"] in js] for js in (near, far))
            if nr and fr and max(nr) < min(fr) and not max(nr) <= mid <= min(fr):
                mid = (max(nr) + min(fr)) / 2
        out.append((hi, mid, lo) if down else (lo, mid, hi))
    return out


def _share(v, span) -> float:
    lo, mid, hi = span
    return 0.5 * (v - lo) / (mid - lo) if (v <= mid) == (lo < hi) else 0.5 + 0.5 * (v - mid) / (hi - mid)


def _over(a, b) -> float:
    return max(0.0, min(a[0] + a[2], b[0] + b[2]) - max(a[0], b[0])) * max(0.0, min(a[1] + a[3], b[1] + b[3]) - max(a[1], b[1]))


SWOT_KEYS = ("strengths", "weaknesses", "opportunities", "threats")
_SWOT = (r"strength|نقاط القوة|القوة", r"weakness|نقاط الضعف|الضعف", r"opportunit|الفرص|فرص", r"threat|التهديد|تهديد")


def is_swot(part, qs) -> bool:
    return part.get("type") == "swot" or not part.get("x_axis") and not part.get("y_axis") and len(qs) == 4 and all(
        re.search(p, P._plain(P._txt(q.get("title"))).lower()) for p, q in zip(_SWOT, qs))


def p_matrix2x2(ctx, sl, n, part, box, look, i, s, card):
    qs = [q if isinstance(q, dict) else {"title": str(q)} for q in (part.get("quadrants") or [])[:4]]
    qs += [{"title": ""}] * (4 - len(qs))
    if is_swot(part, qs):
        return _swot(ctx, sl, n, part, qs, box, i, s)
    near = " ".join(P._txt(q.get("title")) for q in qs)
    xa = axis(part.get("x_axis") or part.get("x") or "", s, "")
    ya = axis(part.get("y_axis") or part.get("y") or "", s, "")
    if not (s or {}).get("title"):
        xa, ya = ((a[0], *(say(w, s, near) for w in a[1:])) for a in (xa, ya))
    ax = Axes(box, xa, ya)
    qx, qy, iw, ih = ax.inner
    g = 0.08
    qw, qh = (iw - g) / 2, (ih - g) / 2
    pts = points_of(part, qs)
    odd = [P._txt(p) for p in part.get("points") or [] if not _is_point(p)]
    if odd:
        P._note(s, f"part {i}: not plotted, x and y must each be one number: " + "; ".join(odd))
    if len(pts) > POINTS_MAX:
        P._note(s, f"part {i}: points left out of the 2x2: " + "; ".join(P._txt(p) for p in pts[POINTS_MAX:]))
        pts = pts[:POINTS_MAX]
    hl = part.get("highlight")
    on = [hl == j and not isinstance(hl, bool) or bool(q.get("highlight")) for j, q in enumerate(qs)]
    rects = [(qx + (j % 2) * (qw + g), qy + (j // 2) * (qh + g), qw, qh) for j in range(4)]
    lists = [[it for it in q.get("items") or [] if not _is_point(it)] for q in qs]
    marg = (0.14, 0.1, 0.14, 0.08)

    def blocks(j, z):
        dark = on[j] and not pts
        fg = TC.BACKGROUND_1 if dark else TC.TEXT_1
        bl = [{"text": P._txt(qs[j]["title"]), "size": 12 + max(z, -1), "bold": True, "numbers": False,
               "color": TC.BACKGROUND_1 if dark else TC.TEXT_2}] if qs[j].get("title") else []
        return bl + [{"text": P._txt(it), "size": 12 + max(z, -1), "bullet": True, "space_before": 4 + z if z > -2 else 1, "color": fg,
                      "prov": it.get("prov") if isinstance(it, dict) else None} for it in lists[j]]
    # one size for the four boxes: words that fill a small part of their box read larger, and neighbours match
    room = lambda j, z: R._need(blocks(j, z), qw - marg[0] - marg[2]) <= (0.4 if pts else 0.92) * (qh - marg[1] - marg[3])   # noqa: E731
    z = next((z for z in range(2 if pts else 5, -3, -1) if all(room(j, z) for j in range(4))), -2)
    dots = _dots(part, pts, s, (qx, qy, iw, ih)) if pts else []
    taken = []
    for j, (rx, ry, rw, rh) in enumerate(rects):
        shp = P._shape(sl, MSO_SHAPE.RECTANGLE, rx, ry, rw, rh, f"ov_Quadrant{i}_{j + 1}", fill=TC.TEXT_2 if on[j] and not pts
                       else TC.BACKGROUND_2)
        if on[j] and pts:
            tinted(shp, TC.ACCENT_1, 0.75)
        bl = blocks(j, z)
        if not bl:
            continue
        bl = P._fit_trim(bl, rw - marg[0] - marg[2], rh - marg[1] - marg[3], s, f"quadrant {j + 1} of part {i}", ctx, n)
        anc, al = MSO_ANCHOR.TOP, PP_ALIGN.LEFT
        if pts:                                          # the box's name in the corner its points leave free
            tw = min(rw - 0.28, max(R._need_w(b["text"], b["size"], b.get("bold")) + (0.2 if b.get("bullet") else 0) for b in bl) + 0.05)
            th = R._need(bl, tw)
            corner = [(a, b) for b, a in product((PP_ALIGN.LEFT, PP_ALIGN.RIGHT), (MSO_ANCHOR.TOP, MSO_ANCHOR.BOTTOM))]
            if j >= 2:
                corner = [corner[k] for k in (1, 0, 3, 2)]
            spots = []
            for a, b in corner:
                bx = rx + 0.14 if b == PP_ALIGN.LEFT else rx + rw - 0.14 - tw
                by = ry + 0.1 if a == MSO_ANCHOR.TOP else ry + rh - 0.08 - th
                spots.append((sum(_over((bx - 0.05, by - 0.05, tw + 0.1, th + 0.1), (cx - r_, cy - r_, 2 * r_, 2 * r_))
                                  for cx, cy, r_ in dots), len(spots), a, b, (bx, by, tw, th)))
            _o, _k, anc, al, rect = min(spots, key=lambda e: e[:2])
            taken.append(rect)
        P._in_shape(shp, [dict(b, align=al) for b in bl], ctx, n, marg, anc)
    ax.draw(sl, i, "Mx")
    if pts:
        _plot(ctx, sl, n, part, pts, dots, taken, (qx, qy, iw, ih), i, s, xa[0], ya[0])


def _dots(part, pts, s, frame) -> list[tuple[float, float, float]]:
    """(centre x, centre y, radius) of every point: where its values put it. Points on one spot stand side by side."""
    x, y, w, h = frame
    sx, sy = _spans(part, pts, s)
    sizes = [_pos(p.get("size")) if p.get("size") is not None else None for p in pts]
    top = max([v for v in sizes if v is not None] or [0])
    bubbles = top > 0 and all(v is not None and v >= 0 for v in sizes)
    out = []
    for p, v in zip(pts, sizes):
        r = max(0.08, 0.36 * (v / top) ** 0.5) if bubbles else DOT / 2     # areas compare, not widths
        cx = min(max(x + _share(p["_x"], sx) * w, x + r + 0.02), x + w - r - 0.02)
        cy = min(max(y + h - _share(p["_y"], sy) * h, y + r + 0.02), y + h - r - 0.02)
        while any(abs(cx - a) < 0.6 * r and abs(cy - b) < 0.6 * r for a, b, _r in out) and cx + 3 * r < x + w:
            cx += 2 * r
        out.append((cx, cy, r))
    return out


def _plot(ctx, sl, n, part, pts, dots, taken, frame, i, s, xname, yname):
    """The points and their names: each name on the free side of its point, all in one size."""
    x, y, w, h = frame
    z = 14 if len(pts) <= 6 and w > 6 else 13 if len(pts) <= 9 and w > 5 else 12
    rings = [(cx - r, cy - r, 2 * r, 2 * r) for cx, cy, r in dots]
    boxes: dict = {}
    order = sorted(range(len(pts)), key=lambda k: -sum(1 for q in range(len(pts)) if abs(dots[q][0] - dots[k][0]) < 1.6
                                                       and abs(dots[q][1] - dots[k][1]) < 0.5))
    wide = min(2.2, 0.42 * w)

    def spots(k):
        cx, cy, r = dots[k]
        t = P._txt(pts[k].get("label") or pts[k].get("text") or pts[k].get("title") or pts[k].get("name"))
        one = R._need_w(t, z) + 0.08
        for lim in ([one] if one <= wide else [wide]) + [max(0.9, one * 0.58)]:
            lw = min(lim, wide)
            lh = R._need([{"text": t, "size": z}], lw) + 0.02
            for bx, by, al in ((cx + r + 0.05, cy - lh / 2, PP_ALIGN.LEFT), (cx - r - 0.05 - lw, cy - lh / 2, PP_ALIGN.RIGHT),
                               (cx - lw / 2, cy + r + 0.01, PP_ALIGN.CENTER), (cx - lw / 2, cy - r - 0.01 - lh, PP_ALIGN.CENTER)):
                yield (bx, by, lw, lh), al, t

    def cost(rect, k, rank):
        out = rect[2] * rect[3] - _over(rect, (x + 0.02, y + 0.02, w - 0.04, h - 0.04))
        return (40 * out + 12 * sum(_over(rect, b[0]) for q, b in boxes.items() if q != k)
                + 14 * sum(_over(rect, b) for b in rings) + 8 * sum(_over(rect, b) for b in taken) + 0.01 * rank
                + (0.012 if rect[0] < x + w / 2 < rect[0] + rect[2] else 0))
    for _pass in range(3):
        for k in order:
            boxes[k] = min(((cost(sp[0], k, r_), r_, sp) for r_, sp in enumerate(spots(k))), key=lambda e: e[:2])[2]
    any_on = any(p.get("highlight") for p in pts)
    for k, (p, (cx, cy, r)) in enumerate(zip(pts, dots)):
        rect, al, t = boxes[k]
        lit = bool(p.get("highlight"))
        dot = P._shape(sl, MSO_SHAPE.OVAL, cx - r, cy - r, 2 * r, 2 * r, f"ov_MxPoint{i}_{k + 1}",
                       fill=TC.ACCENT_1 if lit or not any_on else TC.TEXT_2, line=TC.BACKGROUND_1, weight=1.0)
        said = "; ".join(f"{nm or ax_} {p[ax_]}" for nm, ax_ in ((xname, "x"), (yname, "y")))
        R._alt(dot, f"{t}: {said}" + (f"; {P._txt(part.get('size_label')) or 'size'} {p['size']}" if p.get("size") is not None else ""))
        R._write(R._box(sl, *rect, f"ov_MxLabel{i}_{k + 1}", MSO_ANCHOR.MIDDLE),
                 [{"text": t, "size": z, "bold": lit, "numbers": False, "align": al, "prov": p.get("prov")}], ctx, n)


# ------------------------------------------------------------------ SWOT

def swot_quadrants(part, s) -> list[dict]:
    """The four boxes of a SWOT, from its four lists or from quadrants in the usual order."""
    if not any(part.get(k) for k in SWOT_KEYS):
        return [q if isinstance(q, dict) else {"title": "", "items": [q]} for q in (part.get("quadrants") or [])[:4]]
    near = " ".join(P._txt(v) for k in SWOT_KEYS for v in (part.get(k) if isinstance(part.get(k), list) else [part.get(k)]))
    out = []
    for k in SWOT_KEYS:
        v = part.get(k)
        if isinstance(v, dict):
            v = v.get("items") or v.get("bullets") or [v]
        v = v if isinstance(v, list) else re.split(r"\s*;\s*|\n+", str(v)) if v else []
        out.append({"title": say(k.capitalize(), s, near), "items": [e for e in v if P._txt(e).strip()]})
    return out


def p_swot(ctx, sl, n, part, box, look, i, s, card):
    qs = swot_quadrants(part, s)
    _swot(ctx, sl, n, part, qs + [{"title": ""}] * (4 - len(qs)), box, i, s)


def _swot(ctx, sl, n, part, qs, box, i, s):
    """Four boxes, each under a head of its own: helpful in the accent, harmful in the dark colour, what is inside the
    organisation in the upper row and what is outside it in the lower one. One type size for all four."""
    x, y, w, h = box
    near = " ".join(P._txt(q.get("title")) for q in qs)
    zc = 12
    rows = [say("Inside", s, near), say("Outside", s, near)]
    lw = max(word_w(t, zc, True) for t in rows) + 0.2
    top, g, hh = 0.28, 0.12, 0.4
    qw, qh = (w - lw - g) / 2, (h - top - g) / 2
    marg = (0.14, 0.1, 0.14, 0.08)

    def blocks(q, z):
        its = q.get("items") or []
        return [{"text": P._txt(it), "size": 12 + z, "bullet": True, "space_before": (4 + z) if k else 0, "color": TC.TEXT_1,
                 "prov": it.get("prov") if isinstance(it, dict) else None} for k, it in enumerate(its)]
    z = next((z for z in range(6, 0, -1) if all(R._need(blocks(q, z), qw - 0.28) <= 0.92 * (qh - hh - 0.18) for q in qs)), 0)
    for c, t in enumerate((say("Helpful", s, near), say("Harmful", s, near))):
        R._write(R._box(sl, x + lw + c * (qw + g), y, qw, top - 0.04, f"ov_SwotColumn{i}_{c + 1}", MSO_ANCHOR.BOTTOM),
                 [{"text": t, "size": zc, "bold": True, "numbers": False, "color": TC.TEXT_2}])
    for j, q in enumerate(qs):
        r_, c = divmod(j, 2)
        qx, qy = x + lw + c * (qw + g), y + top + r_ * (qh + g)
        if not c:
            R._write(R._box(sl, x, qy, lw - 0.12, hh, f"ov_SwotRow{i}_{r_ + 1}", MSO_ANCHOR.MIDDLE),
                     [{"text": rows[r_], "size": zc, "bold": True, "numbers": False, "color": TC.TEXT_2}])
        head = P._shape(sl, MSO_SHAPE.RECTANGLE, qx, qy, qw, hh, f"ov_SwotHead{i}_{j + 1}", fill=TC.TEXT_2 if c else TC.ACCENT_1)
        P._in_shape(head, [{"text": P._txt(q.get("title")), "size": 15, "bold": True, "numbers": False, "color": TC.BACKGROUND_1}],
                    ctx, n, (0.14, 0.03, 0.14, 0.03), MSO_ANCHOR.MIDDLE)
        shp = P._shape(sl, MSO_SHAPE.RECTANGLE, qx, qy + hh, qw, qh - hh, f"ov_Quadrant{i}_{j + 1}", fill=TC.BACKGROUND_2)
        if bl := blocks(q, z):
            bl = P._fit_trim(bl, qw - 0.28, qh - hh - 0.18, s, f"quadrant {j + 1} of part {i}", ctx, n)
            P._in_shape(shp, bl, ctx, n, marg, MSO_ANCHOR.TOP)


# ------------------------------------------------------------------ risks as columns

def lens_columns(ctx, s, sl, n, items, heads, box):
    """Two to four rows of a matrix as columns: the icon and the name of each on one line over a rule, then every lens
    ("Exposure", "Mitigation") at one height across the page: its name, what it says, and the detail under it as a point.
    As one list of bullets the lens and its own detail looked like equals. Each item: {label, icon, cells: [[lead, prov,
    detail, prov]]}."""
    x, y, w, h = box
    k, g = len(items), 0.35
    cw = (w - g * (k - 1)) / k
    d = 0.5 if all(it.get("icon") for it in items) else 0.42

    def head(it, z):
        return [{"text": it["label"], "size": R.bump(15) + z, "bold": True, "numbers": False, "heading": True, "prov": it.get("prov")}]

    def lens(it, c, z):
        lead, lp, detail, dp = it["cells"][c]
        bl = [{"text": (f"{heads[c]}: " if heads[c] else "") + lead, "size": R.bump(12) + z, "bold": True, "numbers": False, "prov": lp}] \
            if lead else [{"text": heads[c], "size": R.bump(12) + z, "bold": True, "numbers": False}] if heads[c] and detail else []
        if detail:
            bl.append({"text": detail, "size": R.bump(12) + z, "bullet": True, "space_before": 5, "prov": dp})
        return bl
    c_n = max(len(it["cells"]) for it in items)

    def plan(z):
        hh = max(d, *(R._need(head(it, z), cw - (d + 0.14 if d else 0)) for it in items)) + 0.1
        lh = [max(R._need(lens(it, c, z), cw * 0.96) for it in items if c < len(it["cells"])) for c in range(c_n)]
        return hh, lh, hh + 0.2 + sum(lh) + 0.36 * (c_n - 1)
    z = next((z for z in range(5, -1, -1) if plan(z)[2] <= 0.94 * h), 0)
    hh, lh, need = plan(z)
    air = min(0.45, max(0.0, h - need) / (c_n + 1))
    for j, it in enumerate(items):
        cx = x + j * (cw + g)
        if it.get("icon"):
            R._icon(sl, it["icon"], cx, y + (hh - 0.1 - d) / 2, d, it["label"][:60])
        else:                                            # no icon for every row: a number on every one
            no = R._fill(sl, cx, y + (hh - 0.1 - d) / 2, d, d, TC.TEXT_2, f"ov_Badge{j + 1}", MSO_SHAPE.OVAL)
            R._shape_text(no, [{"text": str(j + 1), "size": R.T["head"], "bold": True, "numbers": False, "color": TC.BACKGROUND_1,
                                "align": PP_ALIGN.CENTER}], ctx, n, (cx, y + (hh - 0.1 - d) / 2, d, d), MSO_ANCHOR.MIDDLE)
        ins = d + 0.14 if d else 0.0
        R._write(R._box(sl, cx + ins, y, cw - ins, hh - 0.1, f"Column{j + 1}", MSO_ANCHOR.MIDDLE), head(it, z), ctx, n)
        R._rule(sl, cx, y + hh, cw, TC.ACCENT_1, 1.0, f"ov_ColumnRule{j + 1}")
        ty = y + hh + 0.2
        for c in range(len(it["cells"])):
            if c:
                R._rule(sl, cx, ty - 0.18 - air / 2, cw, TC.ACCENT_5, 0.5, f"ov_LensRule{j + 1}_{c + 1}")
            bl = P._fit_trim(lens(it, c, z), cw, lh[c] + 0.1, s, f"column {j + 1}", ctx, n)
            if bl:
                R._write(R._box(sl, cx, ty, cw, lh[c] + 0.04, f"ColumnDetail{j + 1}_{c + 1}"), bl, ctx, n)
            ty += lh[c] + 0.36 + air
