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

A word is read as a status only where all its neighbours are one too: "Red, White, Rosé" are wines, and a column of
"Green, Blue, Red, White" is paint. Colours that are not a status stay theme slots, so a deck keeps its own look."""
from __future__ import annotations

import colorsys
import copy
import re

from pptx.dml.color import RGBColor
from pptx.enum.dml import MSO_LINE, MSO_THEME_COLOR as TC
from pptx.oxml.ns import qn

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
           r"disagree|dissatisfied|detractors?|adverse|unfavou?rable|أحمر|متأخر|متعثر|سلبي|أسوأ|تراجع|غير ملتزم",
    "quiet": r"grey|gray|neutral|in progress|in process|ongoing|under way|underway|not started|planned|pending|on hold|open|to do|"
             r"stable|unchanged|no change|flat|passives?|neither|unknown|other|not rated|"
             r"محايد|قيد التنفيذ|جار|جاري|لم يبدأ|مستقر|معلق",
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
_RISKY = r"risk|threat|severity|likelihood|probability|exposure|vulnerab|hazard|danger|خطر|مخاطر|خطورة|احتمال"
_HIGH_BAD = re.compile(rf"(?i){_RISKY}")
_HIGH_GOOD = re.compile(r"(?i)confidence|readiness|maturity|quality|satisfaction|compliance|resilience|of success|ثقة|جاهزية|نضج|جودة")
_STATUS_HEAD = re.compile(r"(?i)\b(?:status|rag|health|progress|state|condition|assessment|on track)\b|الحالة|حالة|التقدم")
_LAB_TEST = re.compile(r"(?i)\b(?:infect|covid|virus|swab|screening|test results?|antibod)")

_UP_GOOD = re.compile(r"(?i)\b(?:profits?|ebitd?a|earnings|net income|operating (?:income|result)|(?:net|group|annual) result|margins?|"
                      r"surplus|revenues?|sales|cash ?flow|cash generated|roi|roe|roic|irr|npv|eps|value created|"
                      r"(?:revenue|sales|profit|earnings|gdp|like-for-like) growth|total (?:shareholder )?returns?|"
                      r"return on|on[ -]time|answered|satisfaction|retention|uptime|availability|productivity|quality)\b|ربح|أرباح|هامش|صافي الدخل")
_DOWN_GOOD = re.compile(r"(?i)\b(?:costs?|expenses?|spend|emissions?|churn|complaints?|defects?|errors?|debt|turnover of staff|staff turnover|"
                        r"attrition|accidents?|injur\w+|incidents?|waste|delays?|downtime|absence|absenteeism|waiting|wait|losses|deaths?|"
                        r"backlog|overruns?|deficit|tax(?:es)?)\b|تكلفة|تكاليف|انبعاثات|شكاوى|مصروفات|ديون")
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


def bare(v) -> str:
    """The words of a name or cell: no emphasis marks, no status mark in front."""
    return re.sub(rf"^[{MARKS}]\s*", "", re.sub(r"\*\*", "", str(v or "")).strip()).strip().strip(".")


def _full(t: str):
    hit = next((k for k, rx in _BARE.items() if re.fullmatch(rx, t, re.I)), None)
    return hit or next((k for k, rx in _PHRASE.items() if re.fullmatch(rx, t, re.I)), None)


def level(v):
    """("good" | "warn" | "bad" | "quiet" | "blue", strong) of one name or cell, or None."""
    t = re.sub(r"\s+", " ", bare(v))
    strong = bool(_STRONG.match(t))
    t = _STRONG.sub("", t)
    if not t or len(t) > 90:
        return None
    lead = re.split(r"\s*[:;,(–—]|\s+-\s+|\.\s", t, maxsplit=1)[0].strip()
    k = _full(t) or _full(lead) or next((k for k, rx in _PHRASE.items() if re.match(rf"(?:{rx})\b", t, re.I)
                                         or re.search(rf"\b(?:{rx})$", t, re.I) and len(t.split()) <= 5), None)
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


def polarity(head: str, around: str = "") -> int:
    """What "high" means under a heading: 1 good, -1 bad, 0 not known. "Impact" and "Rating" are bad only beside a risk."""
    h = bare(head)
    if _HIGH_GOOD.search(h):
        return 1
    if _HIGH_BAD.search(h) and not re.search(r"(?i)appetite|return|reward|mitigat", h):
        return -1
    if re.search(r"(?i)\b(?:impact|rating|score|level|consequence)\b|الأثر|التقييم", h) and _HIGH_BAD.search(around or ""):
        return -1
    return 0


def _is_status(levels, names) -> bool:
    kinds = {k for k, _ in levels}
    if len(kinds) < 2 or not kinds & {"warn", "bad"}:
        return False
    low = {bare(n).lower() for n in names}
    if low <= _COLOUR and not low & {"green", "amber"}:     # red and grey, red and blue: colours of things
        return False
    return max(sum(1 for k, _ in levels if k == q) for q in kinds) <= 2


def statuses(names: list, context: str = ""):
    """The level of every name when together they are a status scale, else None: "Green, Amber, Red", "Projects on
    track, Projects delayed", "High risk, Medium risk, Low risk". `context`: what the chart measures."""
    names = [bare(n) for n in names]
    p = polarity(context)                                  # "Critical, High, Medium, Low" is one scale, read as one
    if p and all(_graded(n, p) for n in names) and _is_status([_graded(n, p) for n in names], names):
        return [_graded(n, p) for n in names]
    if len(names) < 2 or _LAB_TEST.search(context or ""):
        return None
    words = [re.findall(r"[^\W_]+", n.lower()) for n in names]
    common = set(words[0]).intersection(*words[1:]) if words else set()
    keep = [" ".join(w for w in n.split() if w.lower().strip(",.") not in common) for n in names] if common else names
    got = [level(a) or level(b) for a, b in zip(names, keep)]
    if all(got) and _is_status(got, keep):
        return got
    p = polarity(" ".join(sorted(common)) if common else context)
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
def good_up(*texts) -> int:
    """Whether a rise of this measure is good (1), bad (-1) or not known (0): the first text that says so decides."""
    for t in texts:
        up, down = _UP_GOOD.search(str(t or "")), _DOWN_GOOD.search(str(t or ""))
        if up and down:
            if re.search(r"(?i)profits? (?:or|and|/|&) loss", str(t)):
                return 1
            continue
        if up or down:
            return 1 if up else -1
    return 0


class Look:
    """How a chart's meaning is drawn: `fill` {series: colour}, `point` {(series, category): colour}, `mark` {series:
    mark}, `cat_mark` {category: mark}, `dash` {series}. Empty when nothing in the chart carries a meaning."""

    def __init__(self):
        self.fill, self.point, self.mark, self.cat_mark, self.dash, self.positive = {}, {}, {}, {}, set(), None

    def __bool__(self):
        return bool(self.fill or self.point or self.dash)

    def name(self, i: int, name) -> str:
        """A series' name as the chart shows it: its mark in front, so the legend is the key to the marks."""
        return f"{self.mark[i]} {name}" if i in self.mark else str(name)

    def cat(self, j: int, name) -> str:
        return f"{self.cat_mark[j]} {name}" if j in self.cat_mark else str(name)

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


def read(c: dict, head: str = "", theme: dict | None = None) -> Look:
    """The meaning of a chart spec. `head`: the slide's title and subtitle, which say what is measured."""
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
        got = statuses(names, head)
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
    got = statuses(cats, f"{names[0]} {head}")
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
    return change and good_up(series[0].get("name"), f"{cats[0]} {cats[-1]}", head) > 0


# ------------------------------------------------------------------ tables
_TREND = re.compile(r"^\s*([▲▼↑↓])\s*(.*)$", re.S)


def trend_text(v: str) -> str | None:
    """A table cell that opens with a typed arrow, with the arrow as a mark: "↓ Better" is "▼ Better". None: no such cell."""
    m = _TREND.match(v)
    if not m or re.search(r"[▲▼↑↓]", m.group(2)) or len(m.group(2)) > 40:
        return None
    return f"{'▲' if m.group(1) in '▲↑' else '▼'} {m.group(2).strip()}".strip()


def table_marks(cols: list, rows: list, head: str = "") -> dict:
    """{(row, column): level} of the cells that show a status, a rating or a trend, read column by column (or along a
    row whose name says "Status"). A cell that holds only words stays out."""
    cols = [bare(x) for x in cols]
    grid = [[str(v if v is not None else "") for v in r] if isinstance(r, list) else [] for r in rows]
    around = " ".join(cols) + " " + str(head or "")
    out: dict = {}

    def mark(cells: dict, title: str, first: bool):
        """cells: {(r, c): text}"""
        full = {k: v for k, v in cells.items() if not _NA.match(bare(v)) or _TREND.match(v)}
        if not full:
            return
        for k, v in full.items():
            if _TREND.match(v):
                lv = level(_TREND.match(v).group(2))
                sign = good_up(grid[k[0]][0] if k[1] and grid[k[0]] else "", title) * (1 if _TREND.match(v).group(1) in "▲↑" else -1)
                out[k] = lv[0] if lv else "good" if sign > 0 else "bad" if sign < 0 else "quiet"
        if any(k in out for k in full):
            return
        said = bool(_STATUS_HEAD.search(title))
        got = {k: level(v) for k, v in full.items()}
        n = sum(1 for lv in got.values() if lv)
        words = {bare(v).lower() for v in full.values()}
        if said:
            ok = n >= 0.6 * len(full)
        else:
            colour = bool(words & _COLOUR)
            ok = n == len(full) >= 2 and not first and any(lv[0] in ("warn", "bad", "good") for lv in got.values()) \
                and (not colour or "amber" in words or not words <= _COLOUR | {""}) and "blue" not in words
        if not ok:
            p = polarity(title, around)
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
    return trend_text(str(v)) or MARK[lv] + " " + re.sub(rf"^[{MARKS}]\s*", "", str(v))


def mark_cells(columns: list, rows: list, head: str = "") -> tuple[list, dict]:
    """(rows with a mark in front of each status, {(row, column): level})."""
    got = table_marks(columns, rows, head)
    if not got:
        return rows, got
    return [[marked(v, got[(i, j)]) if (i, j) in got else v for j, v in enumerate(r)] if isinstance(r, list) else r
            for i, r in enumerate(rows)], got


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
