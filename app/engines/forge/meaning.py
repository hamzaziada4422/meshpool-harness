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

Which way is good for a measure or a scale is read in measure.py. A page's title is never asked what a word means: it
is a sentence about many things. Where nothing says whether a thing is good or bad, it keeps the palette's colour.

A word is read as a status only where all its neighbours are one too: "Red, White, Rosé" are wines, and a column of
"Green, Blue, Red, White" is paint. Colours that are not a status stay theme slots, so a deck keeps its own look."""
from __future__ import annotations

import colorsys
import copy
import re

from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn

from .measure import good_up, is_register, is_result, polarity, scale

# a second, lighter shade for two words of one kind on one chart ("very positive" and "positive")
COLOURS = {"good": ("2E7D4F", "8CC2A0"), "warn": ("E69F00", "F5CD78"), "bad": ("C0392B", "E39A92"), "blue": ("2F6DB5", "93B8DF")}
QUIET = (TC.ACCENT_5, TC.ACCENT_6)
FIXED = frozenset(h for pair in COLOURS.values() for h in pair)      # the only fixed colours the checker lets pass (P6)
RED = COLOURS["bad"][0]
MARK = {"good": "●", "warn": "▲", "bad": "■", "quiet": "○", "blue": "○"}
MARKS = "●▲■○▼"

_BARE = {                                                  # the whole name or cell, or what stands before a colon
    "good": r"green|complete|completed|done|delivered|achieved|met|pass|passed|positive|healthy|resolved|closed|"
            r"compliant|better|good|excellent|improved|improving|ahead|won|agree|satisfied|promoters?|favou?rable|"
            r"أخضر|مكتمل|منجز|إيجابي|أفضل|تحسن|ملتزم",
    "warn": r"amber|yellow|orange|fair|partial|partly|partially met|partly met|mixed|watch|caution|slipping|"
            r"أصفر|برتقالي|كهرماني|جزئي",
    "bad": r"red|late|poor|missed|not met|fail|failed|negative|worse|worsened|worsening|blocked|critical|lost|behind|"
           r"disagree|dissatisfied|detractors?|adverse|unfavou?rable|أحمر|متأخرا?|متعثر|سلبي|أسوأ|تراجع|غير ملتزم",
    "quiet": r"grey|gray|neutral|in progress|in process|ongoing|under way|underway|not (?:yet )?started|yet to start|not (?:yet )?due|not yet|planned|pending|on hold|open|to do|"
             r"stable|unchanged|no change|flat|passives?|neither|unknown|other|not (?:rated|assessed|applicable)|"
             r"غير مكتملة?|لم يكتمل|لم تكتمل|محايد|قيد التنفيذ|جار|جاري|لم يبدأ|مستقر|معلق",
    "blue": r"blue"}
_PHRASE = {                                                # said of nothing but a status: other words may follow
    "good": r"on[ -]track|on[ -]time|on schedule|on budget|under budget|on target|on plan|ahead of (?:plan|schedule)|"
            r"على المسار|في المسار الصحيح|في الموعد",
    "warn": r"at[ -]risk|needs? attention|minor (?:delay|issue)s?|في خطر|معرض للخطر|معرّض للخطر",
    "bad": r"off[ -]track|delayed|overdue|over budget|behind (?:plan|schedule|target)|non[ -]?compliant|"
           r"خارج المسار|متأخرة|متأخر عن"}
_COLOUR = {"green", "amber", "yellow", "orange", "red", "blue", "grey", "gray"}
_STRONG = re.compile(r"(?i)^(?:very|strongly|highly|extremely|severely)\s+")
_LEVEL = re.compile(r"(?i)^(critical|extreme|very high|very low|high|medium|med|moderate|low|severe|minor|مرتفع|مرتفعة|عالي|عالية|"
                    r"متوسط|متوسطة|منخفض|منخفضة)$")
_NA = re.compile(r"(?i)^\s*(?:n/?a|nm|none|[-–—]*|tbc|tbd)\s*$")
_STATUS_HEAD = re.compile(r"(?i)\b(?:status|rag|health|progress|state|condition|assessment|on track)\b|الحالة|حالة|التقدم")
_LOSS = re.compile(r"(?i)^(?:net |operating )?loss(?:es)?$|^loss[- ]making\b|^in loss$|^خسارة$|^خسائر$|^الخسائر$")
_GAIN = re.compile(r"(?i)\b(?:profits?|profitable|gains?|wins?|earnings)\b|ربح|أرباح|مكاسب")

_WHEN = r"(?:(?:19|20)\d{2}[aefpb]?|fy\s?\d{2,4}[aefpb]?|q[1-4](?:\s\d{2,4})?|h[12](?:\s\d{2,4})?|this year|last year)"
_FORECAST_W = r"forecasts?|forecasted|outlook|projections?|projected|expected|متوقع|توقعات"
_PLAN_W = r"plan|planned|budget|budgeted|targets?|goal|المخطط|مخطط|الخطة|خطة|الميزانية|ميزانية|المستهدف|مستهدف|الهدف|" + _FORECAST_W
_ACTUAL = re.compile(r"(?i)\b(?:actuals?|act|achieved|delivered|realised|realized)\b|الفعلي|فعلي|المحقق")
_PLAN_ANY = re.compile(rf"(?i)(?<!\w)(?:{_PLAN_W})(?!\w)")
_PLAN_ALL = re.compile(rf"(?i)^(?:(?:annual|original|revised|latest|full[- ]year)\s+)?(?:{_WHEN}\s+)?(?:{_PLAN_W})(?:\s+{_WHEN})?$")
_FORECAST = re.compile(rf"(?i)(?<!\w)(?:{_FORECAST_W})(?!\w)")
_DEAL = re.compile(r"(?i)\b(?:acquirer|buyer|bidder|acquiror|purchaser|combined|pro forma)\b")
_STATE = re.compile(rf"(?i)^(?:{_WHEN}|before|after|start|end|today|now|{_PLAN_W}|actuals?)$")


_DOTS = {"\U0001f7e2": "green", "\U0001f7e1": "amber", "\U0001f7e0": "amber", "\U0001f534": "red"}      # coloured dots typed by hand
_FRONT = re.compile(rf"^(?:[{MARKS}{''.join(_DOTS)}]\ufe0f?\s*)+")


def bare(v) -> str:
    """The words of a name or cell: no emphasis marks, no status mark in front. A coloured dot alone is its colour."""
    t = re.sub(r"\*\*", "", str(v or "")).strip()
    return _FRONT.sub("", t).strip().strip(".") or _DOTS.get(t[:1], "")


def unmarked(name) -> str:
    """A series' or a category's name as it was written, read back from a built deck: "● Green" is "Green"."""
    return re.sub(rf"^[{MARKS}]\s+(?=[^\W\d_])", "", str(name if name is not None else ""))


def _full(t: str):
    hit = next((k for k, rx in _BARE.items() if re.fullmatch(rx, t, re.I)), None)
    return hit or next((k for k, rx in _PHRASE.items() if re.fullmatch(rx, t, re.I)), None)


# "not on track", "no longer at risk", "nearly on track": the words before a status that change it
_NOT = r"not|no longer|never|cannot|none|nothing|nobody|no(?!\.?\s*\d)|\w+n['’]t|isnt|arent|wasnt|ليس|ليست|ليسوا|غير|لم|لن|لا(?!\s+[يت]زال)"
_NEGATED = re.compile(rf"(?i)(?<!\w)(?:و?(?:{_NOT}))(?!\w)")
_NEARLY = re.compile(r"(?i)\b(?:nearly|almost|barely|hardly|partly|mostly|just about|not (?:fully|quite|entirely|all|always))\b|تقريبا|بالكاد")
_PAST = re.compile(r"(?i)\b(?:was|were|had been|previously|formerly|once|used to be|until recently)\b|كان|كانت")
_NOW = re.compile(r"(?i)\b(?:is |are )?now\s+(?!$)|(?<!\w)(?:الآن|حاليا)\s+")
_OPEN = r"complete|completed|done|delivered|closed|resolved"          # not complete is open, not failed
_SAID_BAD = r"late|behind|blocked|red|delayed|overdue|compliant|متأخرا?|متعثر|متأخرة"

_WORST = ["bad", "warn", "quiet", "good", "blue"]


def _turned(k: str, before: str, word: str):
    """The level of a status word after the words before it: "not" turns it round, "nearly" leaves it a warning."""
    if _PAST.search(before):
        return None
    if _NEARLY.search(before):
        return "warn" if k == "good" else None
    if not _NEGATED.search(before):
        return k
    if k == "good":
        return "quiet" if re.fullmatch(_OPEN, word, re.I) else "bad"
    return "good" if k == "warn" or k == "bad" else None


def _spoken(t: str):
    """The level of a status said among other words: "Projects on track", "Not yet on schedule", "No longer delayed"."""
    now = _NOW.search(t)
    if now:
        return _full(t[now.end():]) or _spoken(t[now.end():])
    halves = re.split(r"(?i)\s(?:but|although|though|however)\s", t)
    if len(halves) > 1:                                    # "on track but at risk from strikes": the worse of the two
        return min(filter(None, (_full(x) or _spoken(x) for x in halves)), key=_WORST.index, default=None)
    got = []
    for k, rx in _PHRASE.items():
        for m in re.finditer(rf"(?<!\w)(?:{rx})(?!\w)", t, re.I):
            if m.start() == 0:                             # "at risk of being delayed" is at risk
                return k
            if m.end() == len(t) and len(t.split()) <= 6 or _NEGATED.match(t):
                got.append((m.start(), _turned(k, t[:m.start()], m.group(0))))
    m = re.match(rf"(?:.*\s)?(?:{_NOT})\s+(?:yet\s+|longer\s+|been\s+|be\s+|fully\s+|quite\s+|an?\s+)?(\S.*)$", t, re.I)
    if not got and m:                                      # "not compliant", "not achieved", "no longer late"
        k = _full(m.group(1))
        if k == "good" or k in ("warn", "bad") and re.fullmatch(_SAID_BAD, m.group(1), re.I):
            got.append((0, _turned(k, t[:m.start(1)], m.group(1))))
    if any(k is None for _, k in got):
        return None
    return min((k for _, k in got), key=_WORST.index, default=None)


def level(v):
    """("good" | "warn" | "bad" | "quiet" | "blue", strong) of one name or cell, or None."""
    t = re.sub(r"\s+", " ", bare(v))
    strong = bool(_STRONG.match(t))
    t = _STRONG.sub("", t)
    if not t or len(t) > 90:
        return None
    lead = re.split(r"\s*[:;,(–—]|\s+-\s+|\.\s", t, maxsplit=1)[0].strip()
    if _PAST.search(lead) and _NOW.search(t):              # "was delayed, now on track"
        lead = t[_NOW.search(t).start():]
    k = _full(t) or _full(lead) or _spoken(lead)
    return (k, strong) if k else None


def _graded(v, polarity: int):
    """level() of high, medium or low, where high is good (1) or bad (-1)."""
    t = bare(v)
    m = _LEVEL.match(re.split(r"\s*[:;,(–—]|\s+-\s+", t, maxsplit=1)[0].strip())
    if not m or not polarity:
        return None
    w = m.group(1).lower()
    if re.match(r"med|moderate|متوسط", w):
        return "warn", False
    high = bool(re.search(r"high|severe|critical|extreme|مرتفع|عالي", w))
    return ("good" if high == (polarity > 0) else "bad"), bool(re.match("very|critical|extreme", w))


def _is_status(levels, names) -> bool:
    kinds = {k for (k, _), n in zip(levels, names) if not re.fullmatch(r"(?i)other|unknown|أخرى", bare(n))}   # "critical" and
    if len(kinds) < 2 or not kinds & {"warn", "bad"}:       # "other" minerals are no scale
        return False
    low = {bare(n).lower() for n in names}
    if low <= _COLOUR and not low & {"green", "amber"}:     # red and grey, red and blue: colours of things
        return False
    return max(sum(1 for k, _ in levels if k == q) for q in kinds) <= 2


def statuses(names: list, context: str = "", title: str = ""):
    """The level of every name when together they are a status scale, else None: "Green, Amber, Red", "Projects on
    track, Projects delayed", "High risk, Medium risk, Low risk". `context`: what the chart measures, a line each.
    `title`: the page's title, which can only say that the words are no status (a malaria test's positives)."""
    names = [bare(n) for n in names]
    p = scale(context)                                     # "Critical, High, Medium, Low" is one scale, read as one
    if p and all(_graded(n, p) for n in names) and _is_status([_graded(n, p) for n in names], names):
        return [_graded(n, p) for n in names]
    if len(names) < 2 or is_result(names, context, title):
        return None
    words = [re.findall(r"[^\W_]+", n.lower()) for n in names]
    common = set(words[0]).intersection(*words[1:]) if words else set()
    keep = [" ".join(w for w in n.split() if w.lower().strip(",.") not in common) for n in names] if common else names
    got = [level(a) or level(b) for a, b in zip(names, keep)]
    if all(got) and _is_status(got, keep):
        return got
    if common:                                             # "High-risk loans", "Medium-risk loans"
        about = " ".join(dict.fromkeys(w for w in words[0] if w in common))
        rated = all(re.search(r"(?i)\b(?:high|medium|moderate|low|critical|severe|minor)[ -]risk\b", n) for n in names)
        p = -1 if rated else polarity(about)
        keep = [" ".join(w for w in words_ if w not in common) for words_ in words]
    got = [_graded(k, p) for k in keep]
    return got if all(got) and _is_status(got, keep) else None


def _shades(levels: list, quiet=QUIET) -> list:
    """The colour of each level: the strong shade first, a lighter one for the second word of the same kind."""
    out: list = [None] * len(levels)
    for k in {k for k, _ in levels}:
        at = sorted((i for i, lv in enumerate(levels) if lv[0] == k), key=lambda i: not levels[i][1])
        for q, i in enumerate(at):
            out[i] = (COLOURS.get(k) or quiet)[min(q, 1)]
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
            look.fill = dict(enumerate(_shades(got, quiet)))
            look.mark = {i: MARK[k] for i, (k, _) in enumerate(got)}
            return look
        loss = [i for i, nm in enumerate(names) if _LOSS.match(bare(nm))]
        rest = [i for i in range(len(names)) if i not in loss]
        if loss and rest and any(_GAIN.search(names[i]) for i in rest):
            look.fill = {i: RED for i in loss}
            look.fill[next(i for i in rest if _GAIN.search(names[i]))] = calm(strong, theme)
            return look
        _actual_and_plan(look, c, names, strong)
        return look
    got = statuses(cats, head + (f"\n{names[0]}" if re.search(r"(?i)\brisks$|مخاطر", names[0]) else ""), f"{names[0]} {title}")
    if got and c.get("kind") not in ("line", "area"):
        look.point = {(0, j): col for j, col in enumerate(_shades(got, quiet))}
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
    return bool(_PLAN_ALL.search(bare(name)))


def _actual_and_plan(look: Look, c: dict, names: list, strong: list) -> None:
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
    cats = [bare(v) for v in c.get("categories") or []]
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
    if not m or _LEVEL.match(m.group(2).strip()) or re.search(r"[▲▼↑↓]", m.group(2)) or len(m.group(2)) > 40:
        return None
    return f"{'▲' if m.group(1) in '▲↑' else '▼'} {m.group(2).strip()}".strip()


def table_marks(cols: list, rows: list, head: str = "", title: str = "") -> dict:
    """{(row, column): level} of the cells that show a status, a rating or a trend, read column by column (or along a
    row whose name says "Status"). A cell that holds only words stays out."""
    cols = [bare(x) for x in cols]
    grid = [[str(v if v is not None else "") for v in r] if isinstance(r, list) else [] for r in rows]
    column = [[bare(r[j]) for r in grid if j < len(r) and not _NA.match(bare(r[j]))] for j in range(len(cols))]
    risks = is_register(cols, [bool(c) and not any(_LEVEL.match(v) or not re.search(r"[^\W\d_]{3}", v) for v in c) for c in column])
    out: dict = {}

    def mark(cells: dict, name: str, first: bool):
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
        said = bool(_STATUS_HEAD.search(name))
        if is_result(full.values(), name, head, title):    # an HIV test, a blood group
            return
        rag = bool(re.search(r"\bRAG\b", name)) and {bare(v).upper() for v in full.values()} <= set("RAG")
        got = {k: level({"R": "red", "A": "amber", "G": "green"}[bare(v).upper()] if rag else v) for k, v in full.items()}
        n = sum(1 for lv in got.values() if lv)
        words = {bare(v).lower() for v in full.values()}
        if said:
            ok = n >= 0.6 * len(full)
        else:
            colour = bool(words & _COLOUR)
            ok = n == len(full) >= 2 and not first and any(lv[0] in ("warn", "bad", "good") for lv in got.values()) \
                and (not colour or "amber" in words or not words <= _COLOUR | {""}) and "blue" not in words
        if not ok:
            p = polarity(name, risks)
            got = {k: _graded(v, p) for k, v in full.items()}
            if not all(got.values()):
                return
        kinds = {lv[0] for lv in got.values() if lv}
        if kinds <= {"quiet"} or not said and not kinds & {"warn", "bad"}:     # "Planned" down the column, or "Open"
            return
        out.update({k: lv[0] for k, lv in got.items() if lv})
    for j in range(len(cols)):
        mark({(i, j): r[j] for i, r in enumerate(grid) if j < len(r)}, cols[j], j == 0)
    for i, r in enumerate(grid):
        if r and _STATUS_HEAD.search(bare(r[0])) and len(bare(r[0]).split()) <= 4 and not any(k[0] == i for k in out):
            mark({(i, j): v for j, v in enumerate(r) if j}, bare(r[0]), False)
    return out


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
