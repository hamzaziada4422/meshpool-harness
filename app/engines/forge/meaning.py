"""What a word in a chart or a table means, and the colour and mark that say so.

Charts and tables took their colours by position: the first series the first theme slot, and so on. That is right for
names, and wrong for words that carry a judgement. A series "Red" came out grey and "Green" navy, in a burgundy deck
"Green" was red; losses were a second blue beside the profits; actual and plan swapped colours with their order.

Every reader of meaning is here, so render.py, chartforms.py and strict.py agree:

- status words (green, on track, complete, positive... and their Arabic): fixed green, amber and red, whatever the
  palette, each with its own mark (round, triangle, square), so a black and white print still tells them apart;
- levels (high, medium, low): good or bad only when the heading says of what ("Risk rating", "Confidence");
- profit and loss, a fall in a measure that should rise: red for the bad news only, never beside a red profit;
- actual and plan: the actual in the strong colour and the plan in the quiet one, in any order; a planned line dashed.

What a status says is read in status_words.py, which way is good for a measure or a scale in measure.py. A page's title is never asked what a word means: it
is a sentence about many things. Where nothing says whether a thing is good or bad, it keeps the palette's colour.

A word is read as a status only where its neighbours are one too: "Red, White, Rosé" are wines, and a column of
"Green, Blue, Red, White" is paint. A name beside a plain good and bad that is neither ("Not reported") is drawn quiet. Colours that are not a status stay theme slots, so a deck keeps its own look."""
from __future__ import annotations

import colorsys
import copy
import re

from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn
from pptx.util import Pt

from . import status_words as SW
from .measure import good_up, is_register, is_result, polarity, scale
from .status_words import plain_arabic

# the second is a lighter shade for two words of one kind on one chart ("very positive" and "positive"), the third stands between
COLOURS = {"good": ("2E7D4F", "8CC2A0", "5BA078"), "warn": ("E69F00", "F5CD78", "EDB63C"), "bad": ("C0392B", "E39A92", "D06A5F"),
           "blue": ("2F6DB5", "93B8DF", "5F92CB")}
QUIET = (TC.ACCENT_5, TC.ACCENT_6)
FIXED = frozenset(h for shades in COLOURS.values() for h in shades)      # the only fixed colours the checker lets pass (P6)
RED = COLOURS["bad"][0]
MARK = {"good": "●", "warn": "▲", "bad": "■", "quiet": "○", "blue": "○"}
MARKS = "●▲■○▼"

_NA = re.compile(r"(?i)^\s*(?:n/?a|nm|none|[-–—]*|tbc|tbd)\s*$")
_STATUS_HEAD = re.compile(r"(?i)\b(?:status|rag|health|progress|state|condition|assessment|on track)\b|(?<!\w)(?:حاله|وضع|موقف|تقدم)(?!\w)")
_RAG = re.compile(r"\bB?RAG\b|(?i:\bred,? (?:amber|yellow),? (?:and |or |/)?green\b)")
_PAINT = re.compile(r"(?i)\b(?:colou?rs?|paints?|kits?|shirts?|wires?|flags?|labels?|inks?|cables?|wines?)\b|(?<!\w)(?:لون|الوان)(?!\w)")
_THING = re.compile(r"(?i)\b(?:white|black|purple|violet|pink|brown|silver|gold|bronze|ros[eé]|navy|teal|cyan|magenta|beige|turquoise|cream)\b|(?<!\w)(?:ابيض|بيضاء|اسود|سوداء|بنفسجي|وردي|بني)(?!\w)")
_LOSS = re.compile(r"(?i)^(?:net |operating )?loss(?:es)?$|^loss[- ]making\b|^in loss$|^(?:صافي )?(?:خساره|خسائر)$")
_GAIN = re.compile(r"(?i)\b(?:profits?|profitable|gains?|wins?|earnings)\b|ربح|ارباح|مكاسب")

_WHEN = r"(?:(?:19|20)\d{2}[aefpb]?|fy\s?\d{2,4}[aefpb]?|q[1-4](?:\s\d{2,4})?|h[12](?:\s\d{2,4})?|this year|last year)"
_FORECAST_W = r"forecasts?|forecasted|outlook|projections?|projected|expected|متوقعه?|توقعات"
_PLAN_W = r"plan|planned|budget|budgeted|targets?|goal|مخططه?|مخطط لها?|خطه|ميزانيه|موازنه|مستهدفه?|مستهدفات|هدف|مقدره?|" + _FORECAST_W
_ACTUAL = re.compile(r"(?i)\b(?:actuals?|act|achieved|delivered|realised|realized)\b|(?<!\w)(?:فعليه?|فعليا|محققه?)(?!\w)")
_PLAN_ANY = re.compile(rf"(?i)(?<!\w)(?:{_PLAN_W})(?!\w)")
_PLAN_ALL = re.compile(rf"(?i)^(?:(?:annual|original|revised|latest|full[- ]year)\s+)?(?:{_WHEN}\s+)?(?:{_PLAN_W})(?:\s+{_WHEN})?$")
_FORECAST = re.compile(rf"(?i)(?<!\w)(?:{_FORECAST_W})(?!\w)")
_DATE = re.compile(rf"(?i)^(?:{_WHEN}|week \d+|w\d+|now|today|current|latest|previous|before|after|"
                   r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?(?: \d{2,4})?|(?:ربع|شهر|اسبوع)(?!\w).*)$")
_DEAL = re.compile(r"(?i)\b(?:acquirer|buyer|bidder|acquiror|purchaser|combined|pro forma)\b")
_STATE = re.compile(rf"(?i)^(?:{_WHEN}|before|after|start|end|today|now|{_PLAN_W}|actuals?)$")


_DOTS = {"\U0001f7e2": "green", "\U0001f7e1": "amber", "\U0001f7e0": "amber", "\U0001f534": "red", "\U0001f535": "blue", "⚪": "grey"}      # coloured dots typed by hand
_FRONT = re.compile(rf"^(?:[{MARKS}{''.join(_DOTS)}]\ufe0f?\s*)+")


def bare(v) -> str:
    """The words of a name or cell: no emphasis marks, no status mark in front. A coloured dot alone is its colour."""
    t = re.sub(r"\*\*", "", str(v or "")).strip()
    return _FRONT.sub("", t).strip().strip(".") or _DOTS.get(t[:1], "")


def unmarked(name) -> str:
    """A series' or a category's name as it was written, read back from a built deck: "● Green" is "Green"."""
    return re.sub(rf"^[{MARKS}]\s+(?=[^\W\d_])", "", str(name if name is not None else ""))


def level(v):
    """("good" | "warn" | "bad" | "quiet" | "blue", strong) of one name or cell, or None (status_words.py)."""
    return SW.read(bare(v))


def _graded(v, polarity: int):
    """level() of high, medium or low, where high is good (1) or bad (-1)."""
    return SW.graded(bare(v), polarity)


def _is_status(levels, names) -> bool:
    kinds = {k for (k, _), n in zip(levels, names) if not re.fullmatch(SW.NOTHING, SW.words_of(bare(n)), re.I)}   # "critical" and
    if len(kinds) < 2 or not kinds & {"warn", "bad"}:       # "other" minerals are no scale
        return False
    low = {SW.words_of(bare(n)).lower() for n in names}
    if low <= SW.COLOUR and not low & {"green", "amber", "اخضر", "خضراء", "كهرماني"}:
        return False                                        # red and grey, red and blue: colours of things
    return max(sum(1 for k, _ in levels if k == q) for q in kinds) <= 3


def _rest_quiet(got: list, names: list, context: str) -> list | None:
    """A scale with a name in it that is no level ("On time, Delayed, Diverted"): that name is drawn quiet, and one more
    series does not cost the others their colours. Only beside a plain good and bad, and never beside another colour."""
    left = [i for i, g in enumerate(got) if not g]
    known = [i for i, g in enumerate(got) if g]
    said = bool(_STATUS_HEAD.search(plain_arabic(context)))
    kinds = {got[i][0] for i in known}
    if not left or len(left) > 2 or len(left) >= len(known) + said or "good" not in kinds or not kinds & {"warn", "bad"} \
            or any(_THING.search(plain_arabic(names[i])) for i in left):
        return None
    low = {SW.words_of(names[i]).lower() for i in known}
    if low <= SW.COLOUR and not (low & SW.AMBER and len(kinds) > 2 or said and "bad" in kinds):      # green, red and oolong tea
        return None
    return [g or ("quiet", False) for g in got] if _is_status([got[i] for i in known], [names[i] for i in known]) else None


def statuses(names: list, context: str = "", title: str = ""):
    """The level of every name when together they are a status scale, else None: "Green, Amber, Red", "Projects on
    track, Projects delayed", "High risk, Medium risk, Low risk". `context`: what the chart measures, a line each.
    `title`: the page's title, which can only say that the words are no status (a malaria test's positives)."""
    names = [bare(n) for n in names]
    plain = [SW.words_of(n) for n in names]
    p = scale(context)                                     # "Critical, High, Medium, Low" is one scale, read as one
    if p and all(_graded(n, p) for n in names) and _is_status([_graded(n, p) for n in names], names):
        return [_graded(n, p) for n in names]
    if len(names) < 2 or is_result(names, context, title):
        return None
    words = [re.findall(r"[^\W_]+", n.lower()) for n in plain]
    common = set(words[0]).intersection(*words[1:]) if words else set()
    keep = [" ".join(w for w in n.split() if w.lower().strip(",.") not in common) for n in plain] if common else plain
    got = [level(a) or level(b) for a, b in zip(names, keep)]
    got = got if all(got) and _is_status(got, keep) else _rest_quiet(got, keep, context)
    if got:
        return [(k, strong) for k, (_, strong) in zip(SW.beside_worse([k for k, _ in got], names), got)]
    if common:                                             # "High-risk loans", "Medium-risk loans"
        about = " ".join(dict.fromkeys(w for w in words[0] if w in common))
        rated = all(re.search(r"(?i)\b(?:high|medium|moderate|low|critical|severe|minor)[ -]risk\b", n) for n in names)
        p = -1 if rated else polarity(about)
        keep = [" ".join(w for w in words_ if w not in common) for words_ in words]
    got = [_graded(k, p) for k in keep]
    return got if all(got) and _is_status(got, keep) else None


_OVER = re.compile(r"(?i)\b(?:over|more than|above|or more)\b|[>+]|(?<!\w)(?:اكثر|أكثر|فوق)(?!\w)")


def _shades(levels: list, quiet=QUIET, names: list | None = None) -> list:
    """The colour of each level: the strong shade first, a lighter one for the next word of the same kind. "1 to 5 days
    late" is lighter than "Over 5 days late", and of three quiet names the work in progress is blue."""
    out: list = [None] * len(levels)
    names = names or [""] * len(levels)
    if sum(1 for k, _ in levels if k == "quiet") > 2:
        levels = [("blue", s) if k == "quiet" and SW.ACTIVE.search(SW.words_of(bare(n))) else (k, s) for (k, s), n in zip(levels, names)]
    most = [max((float(x.replace(",", "")) + bool(_OVER.search(str(n))) for x in re.findall(r"\d+(?:,\d{3})*", str(n))), default=None)
            for n in names]                                # "31 to 60 days", then "Over 60 days"
    for k in {k for k, _ in levels}:
        at = [i for i, lv in enumerate(levels) if lv[0] == k]
        days = all(most[i] is not None for i in at)
        at.sort(key=lambda i: (not levels[i][1], -most[i] if days else 0))
        of = COLOURS.get(k) or (*quiet, COLOURS["blue"][1])
        order = (0, 2, 1) if len(at) == 3 and k in COLOURS else (0, 1, 2)
        for q, i in enumerate(at):
            out[i] = of[order[min(q, 2)]]
    return out


# ------------------------------------------------------------------ colours
def _reads_as_status(hexv: str | None) -> bool:
    """A red or an amber: beside a loss it would read as bad news too."""
    if not hexv:
        return False
    h, li, sa = colorsys.rgb_to_hls(*(int(hexv[i:i + 2], 16) / 255 for i in (0, 2, 4)))
    return sa >= 0.3 and 0.12 <= li <= 0.93 and (h * 360 <= 60 or h * 360 >= 335)


def slot_hex(slot, theme: dict | None):
    name = getattr(slot, "name", "")
    key = {"TEXT_1": "dk1", "TEXT_2": "dk2", "BACKGROUND_1": "lt1", "BACKGROUND_2": "lt2"}.get(name) or \
        ("accent" + name.rsplit("_", 1)[1] if name.startswith("ACCENT_") else None)
    return (theme or {}).get(key)


def calm(slots, theme: dict | None):
    """The first of these slots that is neither red nor amber in this deck's theme (a burgundy deck's own accent is a
    red, so its profits would look like its losses)."""
    return next((s for s in slots if not _reads_as_status(slot_hex(s, theme))), TC.ACCENT_6)


def fill(fmt, colour) -> None:
    """A solid fill in a theme slot or one of the fixed colours."""
    fmt.solid()
    ink(fmt.fore_color, colour)


def ink(clr, colour) -> None:
    if isinstance(colour, str):
        clr.rgb = RGBColor.from_string(colour)
    else:
        clr.theme_color = colour


# ------------------------------------------------------------------ charts
class Look:
    """How a chart's meaning is drawn: `fill` {series: colour}, `point` {(series, category): colour}, `mark` {series:
    mark}, `cat_mark` {category: mark}, `dash` {series}. Empty when nothing in the chart carries a meaning."""

    def __init__(self):
        self.fill, self.point, self.mark, self.cat_mark, self.dash, self.positive = {}, {}, {}, {}, set(), None

    def __bool__(self):
        return bool(self.fill or self.point or self.dash)

    def name(self, i: int, name) -> str:
        """A series' name as the chart shows it: its mark in front, so the legend is the key to the marks."""
        return f"{self.mark[i]} {_FRONT.sub('', str(name))}" if i in self.mark else str(name)

    def cat(self, j: int, name) -> str:
        return f"{self.cat_mark[j]} {_FRONT.sub('', str(name))}" if j in self.cat_mark else str(name)

    def paint(self, s, i: int, marker: bool = True) -> None:
        """The series and its points in their colours, over whatever the palette or a preset gave them."""
        line = s._element.getparent().tag == qn("c:lineChart")
        col = self.fill.get(i)
        if line:
            if col is not None:
                ink(s.format.line.color, col)
                if marker and s._element.find(qn("c:marker")) is not None:
                    fill(s.marker.format.fill, col)
                    ink(s.marker.format.line.color, col)
            if i in self.dash:
                s.format.line.dash_style = MSO_LINE.DASH
            return
        if col is not None:
            fill(s.format.fill, col)
        if any(a == i for a, _ in self.point):
            s.invert_if_negative = False
            for (a, j), c in self.point.items():
                if a == i:
                    fill(s.points[j].format.fill, c)


def _dark_inside(s, j: int) -> None:
    """The figure of one bar in the colour of text, when it stands inside the bar: a label of its own, or a copy of the series' one."""
    all_ = s._element.find(qn("c:dLbls"))
    if all_ is None:
        return
    mine = next((d for d in all_.findall(qn("c:dLbl")) if d.find(qn("c:idx")).get("val") == str(j)), None)
    look = all_ if mine is None else mine
    place, shown = look.find(qn("c:dLblPos")), look.find(qn("c:showVal"))
    if shown is None or shown.get("val") == "0" or place is not None and place.get("val") == "outEnd":
        return
    if mine is None:
        mine = all_.makeelement(qn("c:dLbl"), {})
        mine.append(mine.makeelement(qn("c:idx"), {"val": str(j)}))
        mine.extend(copy.deepcopy(e) for e in all_ if e.tag not in (qn("c:dLbl"), qn("c:showLeaderLines"), qn("c:leaderLines"), qn("c:extLst")))
        after = [d for d in all_.findall(qn("c:dLbl")) if int(d.find(qn("c:idx")).get("val")) < j]
        all_.insert(all_.index(after[-1]) + 1 if after else 0, mine)
    for clr in mine.iter(qn("a:schemeClr")):
        clr.set("val", "tx1")


def _dash(plot, ahead: list) -> None:
    """The pieces of each line that lead to a forecast period, dashed; its markers there are hollow."""
    for s in plot.series:
        look = s._element.find(qn("c:spPr"))
        line = None if look is None else look.find(qn("a:ln"))
        if line is None or line.find(qn("a:solidFill")) is None or line.find(qn("a:prstDash")) is not None:
            continue                                       # unseen, or dashed as a whole
        for j in (j for j, a in enumerate(ahead) if a and j < len(s.values) and s.values[j] is not None):
            p = s.points[j]
            mark = s._element.find(qn("c:marker"))
            p.format.line.dash_style = MSO_LINE.DASH
            part = p.format.line._ln
            part.set("w", line.get("w") or "28575")
            for old in part.findall(qn("a:solidFill")):
                part.remove(old)
            part.insert(0, copy.deepcopy(line.find(qn("a:solidFill"))))
            if mark is not None and mark.find(qn("c:spPr")) is not None:
                p.marker.format.fill.solid()
                p.marker.format.fill.fore_color.theme_color = TC.BACKGROUND_1
                p.marker.format.line._get_or_add_ln().insert(0, copy.deepcopy(line.find(qn("a:solidFill"))))


def light_forecasts(prs) -> None:
    """Bars of a forecast period in a light tint of their own colour, with a line around them, beside actual ones, and a line dashed where it
    leads to one. Which period is a forecast is read from its label ("2026E", "FY27F"). A figure that stands inside a light bar turns dark."""
    from .chart_text import when
    for ch in (sh.chart for sl in prs.slides for sh in sl.shapes if sh.has_chart):
        for plot in ch.plots:
            ahead = [when(c) == "forecast" for c in plot.categories]
            if all(ahead) or not any(ahead):
                continue
            if plot._element.tag == qn("c:lineChart"):
                _dash(plot, ahead)
            if plot._element.tag != qn("c:barChart"):
                continue
            stacked = plot._element.find(qn("c:grouping")).get("val") != "clustered"
            for s in plot.series:
                base = s._element.find(qn("c:spPr"))
                if base is None or base.find(qn("a:solidFill")) is None:
                    continue                               # an outline or an unseen base: nothing to tint
                for j in (j for j, a in enumerate(ahead) if a and j < len(s.values) and s.values[j] is not None):
                    f = s.points[j].format
                    if f.fill.type is None:                # no colour of its own: the series' one, its outline too
                        dpt = f._element
                        dpt.remove(dpt.get_or_add_spPr())
                        dpt.append(copy.deepcopy(base))
                        f = s.points[j].format
                    elif f.fill.type != 1:
                        continue
                    tint = f.fill.fore_color
                    if not stacked:
                        ink(f.line.color, str(tint.rgb) if tint.type == 1 else tint.theme_color)
                        f.line.width = Pt(1)
                    clr = f._element.find(qn("c:spPr")).find(qn("a:solidFill"))[0]
                    clr.append(clr.makeelement(qn("a:alpha"), {"val": "40000"}))    # paper through it: a tint of any colour, navy too
                    _dark_inside(s, j)


def _num(v):
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def read(c: dict, head: str = "", title: str = "", theme: dict | None = None) -> Look:
    """The meaning of a chart spec. `head`: the lines that say what is measured (the part's heading, the subtitle)."""
    look = Look()
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    cats = [str(v) for v in c.get("categories") or []]
    if not series or c.get("_colors") or c.get("_histogram"):
        return look
    names = [str(se.get("name") or "") for se in series]
    own = c.get("_palette")                                # a company template's accents, in its order
    strong = list(own) if own else [TC.TEXT_2, TC.ACCENT_1, TC.ACCENT_4]
    grey = c.get("_context_color")                         # its own grey: accent 5 can be the colour it keeps for losses
    quiet = QUIET if grey is None else (grey, calm([s for s in reversed(strong) if s != grey], theme))
    if len(series) > 1:
        got = statuses(names, head, title)
        if got:
            look.fill = dict(enumerate(_shades(got, quiet, names)))
            look.mark = {i: MARK[k] for i, (k, _) in enumerate(got)}
            return look
        loss = [i for i, nm in enumerate(names) if _LOSS.match(SW.words_of(bare(nm)))]
        rest = [i for i in range(len(names)) if i not in loss]
        if loss and rest and any(_GAIN.search(plain_arabic(names[i])) for i in rest):
            look.fill = {i: RED for i in loss}
            look.fill[next(i for i in rest if _GAIN.search(plain_arabic(names[i])))] = calm(strong, theme)
            return look
        _actual_and_plan(look, c, names, strong)
        return look
    got = statuses(cats, head + (f"\n{names[0]}" if re.search(r"(?i)\brisks$|مخاطر", names[0]) else ""), f"{names[0]} {title}")
    if got and c.get("kind") not in ("line", "area"):
        look.point = {(0, j): col for j, col in enumerate(_shades(got, quiet, cats))}
        look.cat_mark = {j: MARK[k] for j, (k, _) in enumerate(got)}
        return look
    vals = [_num(v) for v in series[0].get("values") or []]
    if c.get("_neg_color") is None and any(v is not None and v < 0 for v in vals) \
            and good_up(names[0], head) > 0 and c.get("kind") in ("column", "bar", "diverging_bar"):
        look.point = {(0, j): RED for j, v in enumerate(vals) if v is not None and v < 0}
        look.positive = calm([TC.ACCENT_1, TC.TEXT_2] if c.get("_sign_colors") or c.get("kind") == "diverging_bar" else strong, theme)
    return look


def reads(colour, theme: dict | None) -> bool:
    """Whether a figure in this colour reads on the page (4.5 to 1): an amber or a pale grey does not."""
    from .component import _ratio
    hexv = colour if isinstance(colour, str) else slot_hex(colour, theme)
    return not hexv or _ratio(hexv, (theme or {}).get("lt1", "FFFFFF")) >= 4.5


def is_plan(name) -> bool:
    """A series that is a plan, a budget, a target or a forecast by its own name."""
    return bool(_PLAN_ALL.search(SW.words_of(bare(name))))


def _actual_and_plan(look: Look, c: dict, names: list, strong: list) -> None:
    names = [SW.words_of(n) for n in names]
    said = any(_ACTUAL.search(n) for n in names)
    plan = [i for i, n in enumerate(names) if (_PLAN_ANY if said else _PLAN_ALL).search(bare(n)) and not _ACTUAL.search(n)]
    real = [i for i in range(len(names)) if i not in plan]
    if not plan or not real or len(real) > len(strong) or any(_DEAL.search(n) for n in names):
        return
    if not said and (any(_PLAN_ANY.search(bare(names[i])) for i in real)              # a monthly and an annual plan are two tariffs;
                     or len(real) > 1 and any(bare(names[i]).lower() == "target" for i in plan)      # Walmart, Target, Costco
                     and not all(_STATE.match(bare(names[i])) for i in real)):
        return
    look.fill = {i: strong[q] for q, i in enumerate(real)}
    line = c.get("kind") == "line"
    quiet = [c["_context_color"]] if c.get("_context_color") is not None else \
        [TC.ACCENT_6, TC.ACCENT_5] if line else [TC.ACCENT_5, TC.ACCENT_6]
    for q, i in enumerate(i for i in plan if not (line and len(real) == 1 and _FORECAST.search(names[i]))):
        look.fill[i] = quiet[min(q, len(quiet) - 1)]
    for i in plan:                                         # a forecast goes on from the actual line in its colour
        look.fill.setdefault(i, look.fill[real[0]])
    look.dash = set(plan)


def bridge_falls(c: dict, head: str = "") -> bool:
    """Whether the falls of a bridge are bad news: a measure that should rise, walked from one state to another (2024 to
    2025, plan to actual). A walk from revenue down to profit only takes its costs off."""
    cats = [SW.words_of(bare(v)) for v in c.get("categories") or []]
    series = [se for se in c.get("series") or [] if isinstance(se, dict)]
    if len(cats) < 3 or not series:
        return False
    a, b = cats[0].lower(), cats[-1].lower()
    core = lambda t: re.sub(rf"(?i)\b(?:{_WHEN}|{_PLAN_W}|actuals?)\b|\W+", "", t)          # noqa: E731
    change = bool(_STATE.match(a) and _STATE.match(b)) or (bool(core(a)) and core(a) == core(b)) or not (core(a) and core(b))
    return change and good_up(series[0].get("name"), cats[0], cats[-1], head) > 0


# ------------------------------------------------------------------ tables
_TREND = re.compile(r"^\s*([▲▼↑↓])\s*(.*)$", re.S)


def trend_text(v: str) -> str | None:
    """A table cell that opens with a typed arrow, with the arrow as a mark: "↓ Better" is "▼ Better". None: no such cell."""
    m = _TREND.match(v)
    if not m or SW.is_grade(m.group(2)) or re.search(r"[▲▼↑↓]", m.group(2)) or len(m.group(2)) > 40:
        return None
    return f"{'▲' if m.group(1) in '▲↑' else '▼'} {m.group(2).strip()}".strip()


def table_marks(cols: list, rows: list, head: str = "", title: str = "") -> dict:
    """{(row, column): level} of the cells that show a status, a rating or a trend, read column by column (or along a
    row whose name says "Status"). A cell that holds only words stays out."""
    cols = [bare(x) for x in cols]
    grid = [[str(v if v is not None else "") for v in r] if isinstance(r, list) else [] for r in rows]
    column = [[bare(r[j]) for r in grid if j < len(r) and not _NA.match(bare(r[j]))] for j in range(len(cols))]
    risks = is_register(cols, [bool(c) and not any(SW.is_grade(v) or not re.search(r"[^\W\d_]{3}", v) for v in c) for c in column])
    out: dict = {}
    about = [f"{x}" for x in str(head or "").split("\n")]
    rag_page = any(_RAG.search(x) for x in (*about, *cols))        # "RAG status by quarter" is said of every column
    read: dict = {}                                                # {column: its levels}, read and not marked yet
    spoken: dict = {}                                              # {(row, column): text} of the marks that a status word gave

    def mark(cells: dict, name: str, first: bool, j: int | None = None):
        """cells: {(r, c): text}"""
        full = {k: v for k, v in cells.items() if not _NA.match(bare(v)) or _TREND.match(v)}
        if not full:
            return
        for k, v in full.items():
            if trend_text(v):
                lv = level(_TREND.match(v).group(2))
                sign = good_up(grid[k[0]][0] if k[1] and grid[k[0]] else "", name) * (1 if _TREND.match(v).group(1) in "▲↑" else -1)
                out[k] = lv[0] if lv else "good" if sign > 0 else "bad" if sign < 0 else "quiet"
        if any(k in out for k in full):
            return
        said = bool(_STATUS_HEAD.search(plain_arabic(name)))
        if is_result(full.values(), name, head, title):    # an HIV test, a blood group
            return
        if (rag_page or _RAG.search(name)) and {bare(v).upper() for v in full.values()} <= set("RAGB"):
            full = {k: {"R": "red", "A": "amber", "G": "green", "B": "blue"}[bare(v).upper()] for k, v in full.items()}
        got = {k: level(v) for k, v in full.items()}
        n = sum(1 for lv in got.values() if lv)
        words = {SW.words_of(bare(v)).lower() for v in full.values()}
        if said:
            ok = n >= 0.6 * len(full)
        else:
            colour = bool(words & SW.COLOUR)
            ok = n == len(full) >= 2 and not first and any(lv[0] in ("warn", "bad", "good") for lv in got.values()) \
                and (not colour or words & SW.AMBER or not words <= SW.COLOUR | {""}) and not words & {"blue", "ازرق"}
        if not ok:
            p = polarity(name, risks)
            graded = {k: _graded(v, p) for k, v in full.items()}
            if not all(graded.values()):
                if j is not None and not first and n >= 0.6 * len(full):
                    read[j] = (full, got, words)
                return
            got = graded
        kinds = {lv[0] for lv in got.values() if lv}
        if kinds <= {"quiet"} or not said and not kinds & {"warn", "bad"}:     # "Planned" down the column, or "Open"
            if ok and j is not None and kinds - {"quiet"}:
                read[j] = (full, got, words)
            return
        out.update({k: lv[0] for k, lv in got.items() if lv})
        if ok:
            spoken.update({k: full[k] for k, lv in got.items() if lv})
    for j in range(len(cols)):
        mark({(i, j): r[j] for i, r in enumerate(grid) if j < len(r)}, cols[j], j == 0, j)
    _sisters(read, spoken, out, cols, rag_page, any(_STATUS_HEAD.search(plain_arabic(x)) for x in about))
    for i, r in enumerate(grid):
        if r and _STATUS_HEAD.search(plain_arabic(bare(r[0]))) and len(bare(r[0]).split()) <= 4 and not any(k[0] == i for k in out):
            mark({(i, j): v for j, v in enumerate(r) if j}, bare(r[0]), False)
    at = list(spoken)
    out.update(zip(at, SW.beside_worse([out[k] for k in at], [spoken[k] for k in at])))
    return out


def _sisters(read: dict, spoken: dict, out: dict, cols: list, rag: bool, status: bool) -> None:
    """The columns of one table are read together: "Q1" to "Q4", or "Scope, Budget, Schedule". A column that holds only
    Green and Red, or only Green, says nothing by itself; beside a marked column in the same words it is marked too.
    `rag`, `status`: the page says red, amber, green, or status, of its table."""
    paint = {j for j in read if _PAINT.search(plain_arabic(cols[j]))}
    colours = {j for j, (_, _, words) in read.items() if j not in paint and words <= SW.COLOUR}
    kinds = {lv[0] for j in colours for lv in read[j][1].values() if lv}
    seen = {SW.words_of(bare(v)).lower() for v in spoken.values()}
    grid = len(colours) > 1 and all(read[j][2] <= {"green", "red", "اخضر", "احمر", "خضراء", "حمراء"} | SW.AMBER for j in colours)
    if colours and (rag or seen & SW.COLOUR or {"good", "bad"} <= kinds and (grid or status and all(_DATE.match(plain_arabic(cols[j])) for j in colours))):
        seen |= {w for j in colours for w in read[j][2]}
    for j, (full, got, words) in read.items():
        if j in paint or not words & seen or words <= SW.COLOUR and j not in colours:
            continue
        for k, lv in got.items():
            if lv:
                out[k], spoken[k] = lv[0], full[k]


def marked(v, lv: str) -> str:
    """The cell's text with its mark in front: a trend keeps its arrow."""
    return trend_text(str(v)) or f"{MARK[lv]} {_FRONT.sub('', str(v))}".strip()


def mark_cells(columns: list, rows: list, head: str = "", title: str = "", known: list | None = None) -> tuple[list, dict]:
    """(rows with a mark in front of each status, {(row, column): level}). `known`: the levels read on the page before,
    when these rows are the rest of its table (carried), so a column keeps its reading overleaf."""
    if known and [len(r) for r in known] == [len(r) if isinstance(r, list) else -1 for r in rows]:
        got = {(i, j): lv for i, r in enumerate(known) for j, lv in enumerate(r) if lv}
    else:
        got = table_marks(columns, rows, head, title)
    if not got:
        return rows, got
    return [[marked(v, got[(i, j)]) if (i, j) in got else v for j, v in enumerate(r)] if isinstance(r, list) else r
            for i, r in enumerate(rows)], got


def carried(rows: list, got: dict, start: int) -> tuple[list, list]:
    """(the rows from `start` on, their levels), for the page that goes on with a table: the rows as they were written,
    never with marks in them, which would be read as arrows and marked again."""
    return rows[start:], [[got.get((i, j)) for j in range(len(r))] if isinstance(r, list) else [] for i, r in enumerate(rows)][start:]


def paint_marks(table, got: dict, header_rows: int = 1) -> None:
    """The mark of each status cell in its colour; the word keeps the colour of text, which reads on any fill."""
    for (i, j), lv in got.items():
        if i + header_rows >= len(table.rows) or j >= len(table.columns):
            continue
        run = next((r for p in table.cell(i + header_rows, j).text_frame.paragraphs for r in p.runs if r.text.strip()), None)
        if run is None or run.text[0] not in MARKS:
            continue
        if len(run.text) > 1:                              # the mark is a run of its own
            rest = copy.deepcopy(run._r)
            run._r.addnext(rest)
            rest.find(qn("a:t")).text, run.text = run.text[1:], run.text[0]
        ink(run.font.color, COLOURS[lv][0] if lv in COLOURS else TC.ACCENT_6)
