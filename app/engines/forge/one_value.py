"""One figure, one value on every slide (rule P42). Reads the file only: no model call.

A board deck said "Revenue in 2026 was EUR 8.9m" on one slide and "EUR 8.4m" on another, and every check passed it: they
hold a slide against the request or against its own chart, never against the other slides (27 Dec 2026).

    two_values(path) -> [(slide, message)]

What is compared is the same line, or the same row and column of a table, on two slides, and only one that names its year or
the company: "We have 132 associates on shift" says neither, so what it is about stands around it. The company without a year
is compared only when neither slide says a word about time. A year or a date is part of the words of a line, so last year
beside this year is two lines. A rounded figure and a figure in another unit are no fault.
Nor are two pages on two things (option A and B, two countries, the budget and the actual figures). Two pages with several
lines in common that agree in none of them are about two things too, and a table is held against another only for one cell
that differs where the rest of its column and its row agree: a slip is one figure among others that are right. The same fact told in other words is not seen here: read_through.py
reads for it.
"""
from __future__ import annotations

import re

from .common import open_pptx
from .read_through import is_hidden, is_section_page, sections

_FIG = re.compile(r"(?<![\w.,:/])[-+\u2212(]{0,2}\d[\d,]*(?:\.\d+)?(?![\d:/])")
_YEAR = re.compile(r"(?:19|20)\d\d$")
_MON = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b")
_MONTH_LIKE = r"(?:jan|feb|mar(?!k|gi|in)|apr|may|jun(?!ior)|jul|aug|sep|oct|nov|dec(?!i|l))[a-z]*"      # mars and juni too, not marketing
_DATE = re.compile(rf"(?i)\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s+{_MONTH_LIKE}|{_MONTH_LIKE}\s+\d{{1,2}}(?:st|nd|rd|th)?)\b(?!\d)|\b\d+(?:st|nd|rd|th)\b|\b\d{{4}}-\d\d-\d\d\b|\b\d{{1,2}}[./-]\d{{1,2}}[./-]\d{{2,4}}\b")
# the number after one of these is a name: phase 1 and phase 2 are two things, not two values
_NAMED = re.compile(r"(?i)\b(?:phase|step|option|stage|week|wk|day|month|quarter|year|site|store|unit|tier|level|team|group|version|section|figure|table|exhibit|"
                    r"wave|workstream|scenario|item|no\.?|number|priority|risk|goal|part|plan|lot|zone|region|class|series|round|milestone|sprint|block|slide|"
                    r"page|case|model|line|route|branch|building|floor|room|question|top|paragraph|clause|article|note|annex|appendix|chapter|gate|rule|law|iso|ias|ifrs|iec|din|rfc|en)[\s-]*#?$")
_COUNTED = re.compile(r"(?i)\b(?:(week|wk|day|month|quarter|year|site|store|shop|branch|unit|team|group|region|zone|lot|line|route|phase|stage|wave|round|sprint|"
                      r"option|case|scenario|plan|model|version|class|building|floor|plant|warehouse|machine|client|project|product|series)\s*#?(\d{1,3})\b|(mon|tues|wednes|thurs|fri|satur|sun)days?\b)")
_SUM = re.compile(r"(?i)^(?:total|subtotal|sum|other|average|source|note)s?\b")
_ABOUT = re.compile(r"# (?:is|are|was|were)\b")              # "0.95 is not from a cited source": the figure is what the line is about
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬٪", "0123456789.,%")
_DOTTED = re.compile(r"(?<![\d,.])(\d{1,3}(?:\.\d{3})+),(\d{1,2})(?![\d,])")      # 1.234,56
_PERIOD = re.compile(rf"(?i)\b(?:(q[1-4]|h[12])\b|({_MON})|(?:fy|cy)?\s?'?((?:19|20)\d\d)|(?:fy|cy)\s?'?(\d\d))(?!\d)")
# a country or region that opens a title: its capital says nothing there, and two of them are two subjects
_PLACE = re.compile(r"(?i)(?:the )?(egypt|oman|saudi|ksa|uae|emirates|dubai|qatar|kuwait|bahrain|jordan|lebanon|iraq|israel|turkey|türkiye|morocco|tunisia|algeria|libya|"
                    r"nigeria|kenya|ghana|ethiopia|south africa|tanzania|uganda|rwanda|senegal|pakistan|india|bangladesh|sri lanka|china|hong kong|taiwan|japan|"
                    r"korea|south korea|singapore|malaysia|indonesia|thailand|vietnam|philippines|australia|new zealand|usa|us|united states|america|canada|mexico|"
                    r"brazil|argentina|chile|colombia|peru|uk|united kingdom|britain|england|scotland|wales|ireland|france|germany|italy|spain|portugal|"
                    r"netherlands|belgium|luxembourg|switzerland|austria|denmark|sweden|norway|finland|iceland|poland|czechia|slovakia|hungary|romania|bulgaria|"
                    r"greece|croatia|serbia|slovenia|ukraine|russia|estonia|latvia|lithuania|cyprus|malta|europe|asia|africa|north america|south america|"
                    r"latin america|middle east|gulf|gcc|mena|emea|apac)\b")
_WORD = re.compile(r"[^\W\d_]{3,}")
_WHOLE = re.compile(r"\b(?:company|group|firm)\b|(?<!\d)(?:19|20)\d\d(?!\d)")     # the line says whose figure it is, or of which year
_COMPANY = re.compile(r"\b(?:company|group|firm)\b")
_IN_YEAR = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)")
_TIMED = re.compile(rf"(?i)\b(?:(?:to|yester|mon|tues|wednes|thurs|fri|satur|sun)?days?|daily|wks?|week\w*|months?|monthly|quarter\w*|years?|yearly|annual\w*|shifts?|seasons?|"
                    rf"now|then|before|after|since|until|currently|last|next|previous|prior|earlier|later|{_MONTH_LIKE})\b")
_KIND = re.compile(r"(?i)\b(actual|budget|forecast|target|estimate|guidance|restated|revised|draft|original|previous|prior|adjusted|reported|gross|net)(?:s|ed)?\b")
_SIDES = re.compile(r"\b(option|case|scenario|variant|alternative|proposal|offer|bid|supplier|vendor|phase|stage|plan|model|version)s?\b")
_NAME = re.compile(r"\b[A-Z][\w&.-]{0,60}[a-z]\w*|\b[A-Z]{2,}\b")
_UNIT = re.compile(r"[$€£¥%]|\b(?:EUR|USD|GBP|EGP|SEK|NOK|DKK|CHF|AUD|CAD|JPY|CNY|SAR|AED|INR|QAR|KWD|OMR)\b|(?i:\b(?:thousands?|millions?|billions?|k|m|mn|bn)\b)")
_SAME_UNIT = {"€": "eur", "$": "usd", "£": "gbp", "thousands": "k", "thousand": "k", "millions": "m", "million": "m", "mn": "m", "billions": "bn", "billion": "bn"}
_OPENS = set("this that these those there here with without what when where which while after before from into only both most more many some each every your their they".split())      # they name no subject
MOST = 6                                                    # findings per deck


def _split(text: str) -> tuple[str, list[str]]:
    """The words of a line, with # where a figure stood, and its figures as they are written."""
    figs: list[str] = []
    kept: list[str] = []

    def word(m) -> str:
        kept.append(m.group())
        return f"\x00{chr(0xE000 + len(kept) - 1)}"

    def figure(m) -> str:
        raw = m.group()
        if _YEAR.fullmatch(raw.strip("(,")) or _NAMED.search(m.string[max(0, m.start() - 24):m.start()]):
            return raw
        figs.append(raw.lstrip("(").rstrip(","))
        return "#"

    flat = " ".join(str(text).translate(_DIGITS).replace("\u00a0", " ").replace("\u202f", " ").split())
    flat = _DOTTED.sub(lambda m: m.group(1).replace(".", "") + "." + m.group(2), flat)
    flat = _FIG.sub(figure, _DATE.sub(word, flat))
    for i, was in enumerate(kept):
        flat = flat.replace(f"\x00{chr(0xE000 + i)}", was)
    return " ".join(re.sub(r"[()]", " ", flat).lower().split()).strip(" .;:"), figs


def _plain(fig: str) -> str:
    """The digits of a figure. 8,9 is written with a decimal comma, 8,900 is not."""
    return re.sub(r"[^\d.]", "", re.sub(r"^(\D*\d+),(\d{1,2})$", r"\1.\2", fig))


def _same(a: str, b: str) -> bool:
    """One value: equal, or the one with more digits rounds to the other. A sign is not compared ("fell by 5", "-5"), and
    1.234 may be a thousand as well as one and a bit."""
    ways = [{_plain(x), re.sub(r"\D", "", x) if re.fullmatch(r"\D*\d{1,3}(?:\.\d{3})+", x) else _plain(x)} for x in (a, b)]
    return any(_equal(x, y) for x in ways[0] for y in ways[1])


def _equal(a: str, b: str) -> bool:
    dec = min(len(x.partition(".")[2]) for x in (a, b))
    return abs(float(a) - float(b)) <= 0.5 * 10 ** -dec + 1e-9 if a.count(".") != b.count(".") or len(a) != len(b) else float(a) == float(b)


def _shapes(shapes):
    for sh in shapes:
        if hasattr(sh, "shapes"):
            yield from _shapes(sh.shapes)
        else:
            yield sh


def _unit(slide, table) -> str:
    """The currencies and scales named over a table: every text above it that is no title. One more unit than needed is
    a comparison less, one too few is a right deck sent back."""
    over = [sh for sh in _shapes(slide.shapes) if sh.has_text_frame and sh.text_frame.text.strip() and None not in (sh.top, table.top)
            and sh.top < table.top
            and (sh._element.getparent().tag.endswith("}grpSp")            # its place is told inside the group, not on the slide
                 or sh.left < table.left + table.width and sh.left + sh.width > table.left)
            and sh.shape_id != getattr(slide.shapes.title, "shape_id", None)]
    said = " ".join(sh.text_frame.text for sh in over)
    return " ".join(sorted(_SAME_UNIT.get(u.lower(), u.lower()) for u in _UNIT.findall(f"{said} {table.table.cell(0, 0).text}")))      # each as often as it is said: a legend names both


def _lines(slide):
    """(key, figures, the line as it reads, its row and column in a table) for each line of text and each table cell with a figure."""
    for sh in _shapes(slide.shapes):
        if sh.name == "Source" or sh.is_placeholder and "SLIDE_NUMBER" in str(sh.placeholder_format.type):
            continue
        if sh.has_text_frame:
            for p in sh.text_frame.paragraphs:
                for line in re.split(r"[\v\n]|(?<=[.!?])\s+(?=[A-Z])", "".join(r.text for r in p.runs) or p.text):
                    key, figs = _split(line)
                    whose = len(_WORD.findall(_UNIT.sub(" ", key.upper()).lower())) >= 2 and _WHOLE.search(key)
                    if figs and whose and not _SUM.match(key) and not _ABOUT.match(key):
                        yield key, figs, " ".join(line.split()), ()
        elif getattr(sh, "has_table", False) and sh.has_table:
            over = _unit(slide, sh)
            rows = [[" ".join(c.text.split()) for c in r.cells] for r in sh.table.rows]
            for r in rows[1:]:
                for head, cell in zip(rows[0][1:], r[1:]):
                    unit, figs = _split(cell)
                    of = f"{r[0]} | {head}".lower()
                    if len(figs) == 1 and head and _WORD.search(r[0]) and not _SUM.match(r[0]) and _WHOLE.search(of):
                        yield f"{of} | {unit} | {over}", figs, f"{r[0]}, {head}: {cell}", (r[0].lower(), head.lower())


def _names(title: str, lower: set[str], inside: set[str]) -> set[str]:
    """The names in a title. Its first word is one only when the deck writes it with a capital inside a line too."""
    found = {m.group(): m.start() for m in _NAME.finditer(title)}
    return {w for w, at in found.items() if at or w in inside and w.lower() not in lower}


def _numbered(texts) -> dict[str, set[str]]:
    """What the texts number: week 12, site 4. And the days of the week they name."""
    out: dict[str, set[str]] = {}
    for word, no, day in _COUNTED.findall(" | ".join(texts)):
        out.setdefault(word.lower() or "day", set()).add(no or day.lower()[:3])
    return out


def _other_number(one, two) -> bool:
    """Both number one kind of thing, and not the same one."""
    a, b = _numbered(one), _numbered(two)
    return any(not a[k] & b[k] for k in a.keys() & b.keys())


def _periods(title: str) -> set[str]:
    """The years, quarters, half-years and months a title names. FY25 is 2025."""
    return {(q or mon[:3] or year or "20" + short).lower() for q, mon, year, short in _PERIOD.findall(title)}


def _apart(one: set[str], two: set[str]) -> bool:
    """Two periods: April and May of one year, 2025 and 2026, Q1 and May. Months must be the same on both sides: a date of
    publication stands beside the month, and "may" is a verb too."""
    (m, n), *rest = [[{p for p in side if (p[0].isdigit(), p[-1].isdigit()) == kind} for side in (one, two)] for kind in ((False, False), (True, True), (False, True))]
    x, y = one - {"may"}, two - {"may"}
    return bool(one and two) and (not one & two or bool(m and n and m != n) or any(p and q and not p & q for p, q in [(x, y), *rest]))


def _under(slide) -> set[str]:
    """The short texts of a slide that stand alone and hold no figure: "April 2026" under a title. Page numbers are left out."""
    texts = (" ".join(sh.text_frame.text.split()) for sh in _shapes(slide.shapes) if sh.has_text_frame and sh.name != "Source")
    return {t for t in texts if len(t.split()) <= 6 and not _split(t)[1] and not re.fullmatch(r"(?i)(?:page|slide)\s*\d+(?:\s*(?:of|/)\s*\d+)?", t)}


def _labelled(one: set[str], two: set[str]) -> bool:
    """Each slide has a short text with a number that the other has not (Wk 12 and Wk 13)."""
    return all(any(re.search(r"\d", t) for t in side) for side in (one - two, two - one))


def _one_slip(cell: tuple, agree: list[tuple], differ: list[tuple]) -> bool:
    """One cell that differs in a table that is the same otherwise. A column or a row that differs is another shop's, against the
    same targets, and so may be a cell with nothing else in its column."""
    row, head = cell
    below, beside = sum(h == head for _, h in agree), sum(r == row for r, _ in agree)
    return len(differ) == 1 and below > 0 and (beside > 0 or below == len(agree) > 1)


def _two_subjects(a: str, b: str, on_a: str, on_b: str) -> bool:
    """Each title opens with a word that the other slide does not have: "Footwear holds its margin", "Accessories earn more"."""
    x, y = (m.group().lower() if (m := re.match(r"[^\W\d_]{4,}", t.strip())) else "" for t in (a, b))
    return bool(x and y) and not {x, y} & _OPENS and x not in on_b.lower() and y not in on_a.lower()


def _said(slide) -> str:
    """All a slide says, its source line apart."""
    return " | ".join([sh.text_frame.text for sh in _shapes(slide.shapes) if sh.has_text_frame and sh.name != "Source"]
                      + [c.text for sh in _shapes(slide.shapes) if getattr(sh, "has_table", False) and sh.has_table for r in sh.table.rows for c in r.cells])


def _timed(said: str) -> bool:
    """Whether a slide says a word about time: a year, a month, a week, a shift, "today"."""
    return bool(_TIMED.search(said) or _PERIOD.search(said) or _DATE.search(said))


def _kinds(texts) -> set[str]:
    return set(_KIND.findall(" | ".join(texts).lower()))


def _two_things(a: str, b: str) -> bool:
    """Titles of two periods or two places, or two titles of one shape: "Option A costs less" and "Option B is faster"."""
    if _apart(_periods(a), _periods(b)) or (x := _PLACE.match(a)) and (y := _PLACE.match(b)) and x.group(1).lower() != y.group(1).lower():
        return True
    if set(_KIND.findall(a.lower())) != set(_KIND.findall(b.lower())):
        return True
    short = [set(re.findall(r"[^\W_]+", _PERIOD.sub(" ", x.lower()))) for x in (a, b)]
    if max(map(len, short)) <= 5 and any(len(w) > 3 for w in short[0] & short[1]) and short[0] - short[1] and short[1] - short[0]:
        return True                                         # "Customer A" and "Customer B", "Prices before March" and "Prices from March"
    a, b = (re.findall(r"[^\W_]+", x.lower()) for x in (a, b))
    if a == b or min(len(a), len(b)) < 2:
        return False
    sides = [set(_SIDES.findall(" ".join(x))) for x in (a, b)]
    return bool(sides[0] & sides[1]) or a[0] != b[0] and a[1] == b[1] or a[:2] == b[:2]


def two_values(path) -> list[tuple[int, str]]:
    slides = list(open_pptx(str(path)).slides)
    texts = [p.text for s in slides for sh in _shapes(s.shapes) if sh.has_text_frame for p in sh.text_frame.paragraphs]
    lower = {w for t in texts for w in re.findall(r"\b[a-z][\w-]+", t)}
    inside = {m.group() for t in texts for m in _NAME.finditer(t) if m.start()}
    heads = [s.shapes.title.text_frame.text if s.shapes.title is not None else "" for s in slides]
    titles = [_names(t, lower, inside) for t in heads]
    under = [_under(s) for s in slides]
    marked = [is_section_page(s) for s in slides]           # a picture on a section page is for looks, a chart or a table is not
    parts = sections([[t for sh in _shapes(s.shapes) for t in ([p.text.strip() for p in sh.text_frame.paragraphs] if sh.has_text_frame else
                                                               [] if mark and not getattr(sh, "has_chart", False) and not getattr(sh, "has_table", False) else ["not a section page"] * 9) if t]
                      for s, mark in zip(slides, marked)], marked)
    said = [_said(s) for s in slides]
    timed = [_timed(t) for t in said]
    at: dict[str, list] = {}
    for n, slide in enumerate(slides, 1):
        for key, figs, line, cell in () if is_hidden(slide) else _lines(slide):
            at.setdefault(key, []).append((n, figs, line, cell))
    both: dict[tuple, list[list]] = {}                      # of two slides and a kind of line: those that agree, those that do not
    for told in at.values():
        for i, (n, figs, _, cell) in enumerate(told):
            for m, was, _, _ in told[:i]:
                if m != n and len(figs) == len(was):
                    both.setdefault((m, n, bool(cell)), [[], []])[not all(map(_same, was, figs))].append(cell)
    out: list[tuple[int, str]] = []
    for key, told in at.items():
        first = told[0]
        if len({n for n, *_ in told}) > 2 and len({tuple(f) for _, f, *_ in told}) == len(told):
            continue                                        # another value on each of three slides or more: a series
        for n, figs, line, cell in told[1:]:
            a, b = titles[first[0] - 1], titles[n - 1]
            if n == first[0] or len(figs) != len(first[1]) or all(_same(x, y) for x, y in zip(first[1], figs)) or a and b and not a & b:
                continue
            if not _COMPANY.search(key) and _two_subjects(heads[first[0] - 1], heads[n - 1], said[first[0] - 1], said[n - 1]):
                continue
            if _two_things(heads[first[0] - 1], heads[n - 1]) or _kinds(under[first[0] - 1]) != _kinds(under[n - 1]):
                continue
            if not _IN_YEAR.search(key) and (timed[first[0] - 1] or timed[n - 1]) or _labelled(under[first[0] - 1], under[n - 1]):
                continue
            agree, differ = both[first[0], n, bool(cell)]
            if not _one_slip(cell, agree, differ) if cell else len(differ) > max(1, len(agree)):
                continue
            if _other_number([heads[first[0] - 1]], [heads[n - 1]]) or _other_number(under[first[0] - 1], under[n - 1]):
                continue
            x, y = parts[first[0] - 1], parts[n - 1]
            if x and y and x != y and heads[first[0] - 1] == heads[n - 1]:          # one page layout in two sections
                continue
            x, y = under[first[0] - 1], under[n - 1]
            if _apart(_periods(" | ".join(x - y)), _periods(" | ".join(y - x))) or any(_two_things(v, w) for v in x - y for w in y - x):      # "Consumer products", "Enterprise products"
                continue
            if cell and x - y - set(heads) and y - x - set(heads):          # each table under a name of its own: Online, Stores
                continue
            if cell:                                        # shares beside amounts under one heading: far apart, not two values
                x, y = (float(_plain(f[0])) for f in (first[1], figs))
                if not 0.5 <= (x / y if y else 0) <= 2:
                    continue
            out.append((n, f"Slides {first[0]} and {n} give two values for one line: \"{first[2][:110]}\" and \"{line[:110]}\". If it is one figure, keep the right "
                           "one on both. If not, say on each slide what the figure is for."))
            break
    return out[:MOST]
