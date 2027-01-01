"""Free checks of a new file against the request that led to it: no model, no guess.

    names      "Harlow & Reid" where the request says "Harlow & Reed"
    dates      12 March where the request says 19 March, two dates for the same event, "Monday" beside a Friday
    amounts    56,000 where the request says 65,000
    sections   a part the request lists that is nowhere in the file
    language   English in an Arabic letter, or the whole file in the wrong language
    unfinished a placeholder, a table whose last row stops, a table wider than its page, text that stops mid-sentence

Each check needs the same thing named on both sides and a plain difference between them. What it cannot decide it leaves
alone: the request may name a date only to say when the file is needed, and a template keeps its placeholders. Every place
where a fault stands is named and counted ("n"), so that a repair of some of them is seen as one. The rules of
a memo, a report or a model are doc_md's and the workbook check's; this module adds none of its own to them."""
from __future__ import annotations

import datetime as dt
import re
from pathlib import Path

SEP = "\u200b"
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MONTHS = {m: i % 12 + 1 for i, m in enumerate(
    "january february march april may june july august september october november december "
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MONTHS.update({"sept": 9, "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5, "يونيو": 6,
                "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
                "كانون الثاني": 1, "شباط": 2, "آذار": 3, "اذار": 3, "نيسان": 4, "أيار": 5, "ايار": 5, "حزيران": 6, "تموز": 7,
                "آب": 8, "أيلول": 9, "ايلول": 9, "تشرين الأول": 10, "تشرين الاول": 10, "تشرين الثاني": 11,
                "كانون الأول": 12, "كانون الاول": 12})
_MON = "(?:" + "|".join(sorted(_MONTHS, key=len, reverse=True)) + r")\b"
_DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_AR_DAYS = {"الاثنين": 0, "الإثنين": 0, "الثلاثاء": 1, "الأربعاء": 2, "الاربعاء": 2, "الخميس": 3, "الجمعة": 4, "السبت": 5,
            "الأحد": 6, "الاحد": 6}
_DAY = "(?:(?P<w>" + "|".join(_DAYS + list(_AR_DAYS)) + r"),?\s+(?:the\s+)?)?"
_DATE = re.compile(
    _DAY + r"(?<![\d/.-])(?:(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>" + _MON + r")(?:,?\s+(?P<y1>(?:19|20)\d\d)\b)?|"
    r"(?P<m2>" + _MON + r")\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?\b(?:,?\s+(?P<y2>(?:19|20)\d\d)\b)?|"
    r"(?P<y3>(?:19|20)\d\d)-(?P<m3>\d\d)-(?P<d3>\d\d))", re.I)
_NEEDED_BY = re.compile(r"\b(?:need|want|due|ready|send|give|have|deadline)\b[^.\n]{0,40}\b(?:by|before|on)\s*$", re.I)


def _fail(rule: str, message: str, n: int = 1) -> dict:
    """n: in how many places the fault stands."""
    return {"rule": f"asked:{rule}", "message": message, "n": max(1, n)}


def _some(things: list[str], limit: int = 5) -> str:
    """'a', 'b' and 'c'; a long list ends in "and 4 more"."""
    things = list(dict.fromkeys(things))
    extra = len(things) - limit
    if extra > 0:
        return ", ".join(things[:limit]) + f" and {extra} more"
    return " and ".join(filter(None, [", ".join(things[:-1]), things[-1]]))


_ENGLISH = {"the", "and", "with", "are", "you", "our", "your", "this", "that", "have", "for", "from", "please", "their", "be",
            "by", "it", "not", "they", "of", "to", "is", "we", "in", "will"}


def _in_english(text: str, least: int = 2) -> bool:
    """The small words of English are in it (French, Swedish or Spanish in Latin letters have none or one of them)."""
    return len(_ENGLISH & set(re.findall(r"[a-z]+", text.lower()))) >= least


def _dates(text: str) -> list[tuple]:
    """[(day, month, year or None, weekday or None, start, end, words)] in a text."""
    out = []
    t = text.translate(_AR_DIGITS)
    for m in _DATE.finditer(t):
        g = m.groupdict()
        k = next(k for k in "123" if g["d" + k])
        mon = g["m" + k]
        mon = int(mon) if mon.isdigit() else _MONTHS[mon.lower()]
        w = g["w"]
        w = None if not w else _DAYS.index(w.lower()) if w.lower() in _DAYS else _AR_DAYS[w]
        d = int(g["d" + k])
        if 1 <= d <= 31 and 1 <= mon <= 12:
            out.append((d, mon, int(g["y" + k]) if g["y" + k] else None, w, m.start(), m.end(), m.group(0).strip()))
    return out


# The same date in another form: 12/03/2027, "the twelfth of June", the first day of "12 to 14 March".
_ONES = "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth " \
        "sixteenth seventeenth eighteenth nineteenth twentieth".split()
_ORDINALS = {w: i for i, w in enumerate(_ONES, 1)} | {f"twenty-{w}": 20 + i for i, w in enumerate(_ONES[:9], 1)} \
    | {"thirtieth": 30, "thirty-first": 31}
_ORD = "(" + "|".join(sorted((w.replace("-", "[- ]") for w in _ORDINALS), key=len, reverse=True)) + ")"
_IN_FIGURES = re.compile(r"(?<![\d/.])(\d{1,2})[/.-](\d{1,2})(?:[/.-](?:\d\d){1,2})?(?![\d/])")
_YEAR_FIRST = re.compile(r"(?<![\d/.])(?:19|20)\d\d[/.](\d{1,2})[/.](\d{1,2})(?![\d/])")
_IN_WORDS = re.compile(rf"\b(?:{_ORD}(?: day)?\s+(?:of\s+)?({_MON})|({_MON})\s+(?:the\s+)?{_ORD}\b)", re.I)
_FIRST_OF = re.compile(r"\b(\d{1,2})(?:st|nd|rd|th)?\s*(?:-|–|,|&|/|\bto\b|\band\b|\bor\b|\buntil\b|\bday of\b)\s*"
                       r"(?:\d{1,2}(?:st|nd|rd|th)?\s*(?:,|&|\band\b)\s*)*(?:\d{1,2}(?:st|nd|rd|th)?\s+)?(" + _MON + ")", re.I)


def _also(text: str) -> set[tuple[int, int]]:
    """(day, month) of dates written in figures or words. 3/12 can be read both ways, so it counts as both."""
    t = text.translate(_AR_DIGITS)
    out = set()
    for m in _IN_FIGURES.finditer(t):
        a, b = int(m.group(1)), int(m.group(2))
        out |= {(a, b), (b, a)}
    out |= {(int(m.group(2)), int(m.group(1))) for m in _YEAR_FIRST.finditer(t)}
    for m in _IN_WORDS.finditer(t):
        out.add((_ORDINALS[re.sub(r"\s", "-", (m.group(1) or m.group(4)).lower())], _MONTHS[(m.group(2) or m.group(3)).lower()]))
    for m in _FIRST_OF.finditer(t):
        out.add((int(m.group(1)), _MONTHS[m.group(2).lower()]))
    return out


# "The launch is on 5 May" gives the date of the launch. "The launch party is on", "the meeting was planned for" and "the
# training on 11 May is for managers" do not.
_EVENTS = (r"(?:move|moving day|meeting|deadline|opening|launch|event|handover|visit|trip|ceremony|training|hearing|interview|"
           r"party|wedding|start date|closing date|delivery)")
_EVENT = re.compile(r"\b(?:the|our) (?:office )?(" + _EVENTS + r")(?:\s+date)?\s*(?::|\b(?:is|will be|takes place|will take place|"
                    r"happens|starts|begins)\b)(?:\s+(?:now|set for|planned for|due))?(?:\s+on)?\s*$", re.I)
_MOVES = re.compile(r"\b(?:we|the (?:office|company|firm|team))\s+(?:are |is |will )?(?:all )?(?:moves?|moving)"
                    r"(?:\s+(?:(?:the |our )?office|from|to|into|out)\b[^.,\n;:|\d]{0,50})?\s+on\s*$", re.I)
_NEW_DATE = re.compile(r"\b(?:moved|postponed?|resched\w+|instead|brought forward|put back|changed?|delayed|no longer|cancel\w*)\b", re.I)
_OTHER_DATE = re.compile(r"\b(?:by|before|until|till|since|after|rsvp|dated|reply|respond|deadline|latest|born|last|was|were)\b"
                         r"[^.\n]{0,25}$", re.I)


def _event(text: str, start: int) -> str:
    before = text[max(0, start - 90):start]
    if _MOVES.search(before):
        return "move"
    m = _EVENT.search(before)
    return re.sub(r"^moving day$", "move", m.group(1).lower()) if m else ""


def _dateline(text: str, start: int, end: int) -> bool:
    """The date stands on its line with hardly a word beside it: the day the letter was written."""
    a, b = text.rfind("\n", 0, start) + 1, text.find("\n", end)
    return len(re.findall(r"\w+", text[a:start] + " " + text[end:b if b >= 0 else len(text)])) <= 3


# ---- the dates a file holds outside its text ---------------------------------------------------------------------------
_DATE_MONTHS = ["", *(m.capitalize() for m in list(_MONTHS)[:12])]
_BARE = {"date", "dates", "day", "days", "yyyy", "تاريخ", "يوم"}      # on a label they say that a date follows, not which one


def _says(words: str) -> list[str]:
    """The words that name something, without the dates between them."""
    t = _plain_ar(_DATE.sub(" ", words.translate(_AR_DIGITS)).lower())
    return [w for w in (re.sub("^ال", "", x) for x in re.findall(r"[^\W\d_]{3,}", t)) if w not in _SMALL and w not in _BARE]


def _same_word(a: str, b: str) -> bool:
    """start and starts, move and moving, opens and opening."""
    n = max(3, min(len(a), len(b)) - 1)
    return a[:n] == b[:n]


def _is_for(req: str, start: int, end: int) -> list[str]:
    """What the request calls the date that stands there: the words before it in its sentence, else those after it."""
    flat = req.translate(_AR_DIGITS)
    others = _dates(req)
    a = max([m.end() for m in re.finditer(r"[.!?؟;](?=\s)|\n", flat[:start])] + [x[5] for x in others if x[5] <= start] + [0])
    stop = re.search(r"[.!?؟;](?=\s|$)|\n", flat[end:])
    b = min([x[4] for x in others if x[4] >= end] + [end + stop.start() if stop else len(flat)])
    return _says(flat[a:start]) or _says(flat[end:b])


def _shows_a_day(fmt) -> bool:
    """"Jan 2027" over a column is a month, and "Monday" is no date a person can check."""
    return bool(re.search(r"(?<!d)d{1,2}(?!d)", re.sub(r'"[^"]*"|\[[^\]]*\]|\\.', "", str(fmt).split(";")[0]), re.I))


def _in_book(path, asked: list[tuple]) -> tuple[list[tuple], list[tuple], dict]:
    """(the dates asked for that stand nowhere in the workbook, the dates in it that could stand in their place, the days
    each label is given).
    A date is a number with a date format, typed or worked out by a formula, or it is text. Its label is the text to its left
    in the row, or else the text over it: [(day, month, year, words, label, True when the text is a sentence, its cell)]."""
    from openpyxl import load_workbook
    from openpyxl.styles.numbers import is_date_format
    left, own, labels, no_result = list(asked), [], {}, set()

    def there(d, m, y):
        left[:] = [x for x in left if x[:2] != (d, m) or (x[2] and y and x[2] != y)]

    def keep(d, m, y, words, label, sentence, at):
        labels.setdefault(label, set()).add((d, m))
        if any(d == x[0] or m == x[1] or (m, d) == x[:2] for x in asked):
            own.append((d, m, y, words, label, sentence, at))
    wb = load_workbook(str(path), read_only=True, data_only=True)
    try:
        for ws in wb.worksheets:
            ws.reset_dimensions()                            # some programs write a size that is too small
            over: dict = {}
            for row in ws.iter_rows():
                beside = []
                for j, c in enumerate(row):
                    v = c.value
                    if v is None:
                        if is_date_format(getattr(c, "number_format", None)) and c.data_type != "str":       # "str": worked out, and it shows nothing
                            no_result.add((ws.title, c.coordinate))
                        continue
                    if isinstance(v, dt.date):               # a date with a time is one too
                        there(v.day, v.month, v.year)
                        if _shows_a_day(c.number_format):
                            keep(v.day, v.month, v.year, f"{v.day} {_DATE_MONTHS[v.month]} {v.year}",
                                 " ".join(beside) or over.get(j, ""), False, f"{ws.title}!{c.coordinate}")
                    elif isinstance(v, str):
                        said, flat = _dates(v), v.translate(_AR_DIGITS)
                        for d, m, y, _, a, b, words in said:
                            there(d, m, y)
                            short = _dateline(flat, a, b)
                            if short or not _OTHER_DATE.search(flat[max(0, a - 40):a]):
                                keep(d, m, y, words, v if _says(v) or not short else " ".join(beside) or over.get(j, ""), not short, f"{ws.title}!{c.coordinate}")
                        for d, m in _also(v) if re.search(r"\d|" + _MON, flat, re.I) else ():
                            there(d, m, None)
                        if not said:
                            over[j] = v
                            beside.append(v)
                if not left:
                    return [], [], {}
    finally:
        wb.close()
    if no_result:                                            # a date cell that is empty, or a formula not worked out yet
        wb = load_workbook(str(path), read_only=True)
        try:
            for ws in wb.worksheets:
                ws.reset_dimensions()
                if any(c.value is not None and (ws.title, c.coordinate) in no_result for r in ws.iter_rows() for c in r):
                    return [], [], {}                    # it may be the date asked for: nothing can be said
        finally:
            wb.close()
    return left, own, labels


def _asked_dates(req: str) -> list[tuple]:
    return [x for x in _dates(req) if not _NEEDED_BY.search(req[max(0, x[4] - 60):x[4]])]


def other_dates(path, request: str) -> list[dict]:
    """[{"at", "said"}] for a date asked for that the workbook never holds, where it holds another one in its place. Another date is in its place
    only when its label names what the request names, all of it, and the workbook gives that label one date. A question to the person, never a fault:
    a payment due on a weekend moves to the next working day, and a day can be given to say that another one was agreed."""
    req = _own_words(request)
    asked = _asked_dates(req)
    if not asked or Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
        return []
    out: dict = {}
    left, own, labels = _in_book(path, asked)
    named: dict = {}
    for label, given in labels.items():
        named.setdefault(frozenset(_says(label)), set()).update(given)
    days = {x[:2] for x in asked}
    for d, m, y, _, start, end, words in left:
        what = _is_for(req, start, end)
        for d2, m2, y2, said, label, sentence, at in own:
            here = _says(label)
            hits = [any(_same_word(a, b) for b in what) for a in here]
            if not hits or not (any(hits) if sentence else all(hits) and len(named[frozenset(here)]) == 1):
                continue
            if (d2, m2) == (d, m):
                out[words] = (at, f"it says {said}, and the request {words}")
            elif (d2, m2) not in days and (d2 == d or m2 == m or (d2, m2) == (m, d)) and (not y or not y2 or y2 == y):
                out[words] = (at, f"it says {said}, and the request {words}, which the file never does")
            else:
                continue
            break
    return [{"at": at, "said": said} for at, said in out.values()]


def _elsewhere(path) -> str:
    """All the words of a Word or PowerPoint file, those outside the running text too: headers, date fields, notes under the
    page, groups of shapes, speaker notes, and the dates along a chart."""
    import zipfile

    from lxml import etree
    from openpyxl.styles.numbers import is_date_format
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel
    out = []
    with zipfile.ZipFile(str(path)) as z:
        for n in z.namelist():
            if not re.match(r"(?:word/(?:document|header|footer|footnotes|endnotes)|(?:word|ppt)/(?:charts/chart|diagrams/data)|"
                            r"ppt/(?:slides|notesSlides)/)[^/]*\.xml$", n):
                continue
            root = etree.fromstring(z.read(n), etree.XMLParser(resolve_entities=False, huge_tree=True))
            out += ["".join(p.xpath(".//*[local-name()='t']/text()")) for p in root.xpath("//*[local-name()='p']")]
            if "/charts/" not in n:
                continue
            late = root.xpath("//*[local-name()='date1904'][not(@val) or @val='1' or @val='true']")
            for k in root.xpath("//*[local-name()='numCache' or local-name()='strCache']"):
                vals = k.xpath("./*[local-name()='pt']/*[local-name()='v']/text()")
                if is_date_format("".join(k.xpath("./*[local-name()='formatCode']/text()")) or None):
                    vals = [str(from_excel(float(v), CALENDAR_MAC_1904 if late else CALENDAR_WINDOWS_1900))[:10] for v in vals]
                out += vals
    return "\n".join(out)


def _when(req: str, text: str, path=None) -> list[dict]:
    out = []
    asked = _asked_dates(req)
    said = _dates(text)
    flat = text.translate(_AR_DIGITS)
    years = {(d, m): y for d, m, y, *_ in asked if y}
    for d, m, y, w, *_, words in said:
        y = y or years.get((d, m))
        if w is not None and y:
            try:
                real = dt.date(y, m, d).weekday()
            except ValueError:
                continue
            if real != w:
                out.append(_fail("weekday", f"\"{words}\" is wrong: {d}/{m}/{y} is a {_DAYS[real].capitalize()}.", flat.count(words)))
    out = list({x["message"]: x for x in out}.values())
    days, also = {x[:2] for x in asked}, _also(text)
    book = path is not None and Path(path).suffix.lower() in (".xlsx", ".xlsm")
    whole = None                                             # read only when a date seems to be missing
    for d, m, y, _, _, _, words in asked if not book else ():          # a workbook: other_dates
        same = [s for s in said if s[:2] == (d, m)]
        if same:
            other = next((s for s in same if y and s[2] and s[2] != y), None)
            if other and not any(s[2] in (y, None) for s in same):
                whole = whole if whole is not None or path is None else _elsewhere(path)
                if any(s[:2] == (d, m) and s[2] in (y, None) for s in _dates(whole or "")):
                    continue
                out.append(_fail("date", f"The request says {words}; the file says {other[6]}."))
            continue
        if (d, m) in also:
            continue
        near = next((s for s in said if (s[1] == m or s[0] == d) and s[:2] not in days and (not y or not s[2] or s[2] == y)
                     and not _dateline(flat, s[4], s[5]) and not _OTHER_DATE.search(flat[max(0, s[4] - 40):s[4]])), None)
        if near:
            whole = whole if whole is not None or path is None else _elsewhere(path)
            if whole and ((d, m) in _also(whole) or any(s[:2] == (d, m) and (not y or s[2] in (y, None)) for s in _dates(whole))):
                continue
            out.append(_fail("date", f"The request says {words}; the file never does, and says {near[6]}."))
    if len(days) != 1 or _NEW_DATE.search(req):              # the request itself names two dates, or a date that changed
        return out
    (d, m), words = asked[0][:2], asked[0][6]
    heads: dict = {}
    for s in said:
        if re.match(r"\s*(?:to|until|till|-|–|and|or)\s", flat[s[5]:s[5] + 8]) \
                or re.search(r"\b(?:to|until|till|and|or)\s+(?:\w+day\s+)?$|[-–]\s*$", flat[max(0, s[4] - 20):s[4]]):
            continue                                         # "from 19 March to 21 March" is one event over days
        h = _event(flat, s[4])
        if h:
            heads.setdefault(h, {})[s[:2]] = s[6]
    for h, found in heads.items():
        rest = [v for k, v in found.items() if k != (d, m)]
        if (d, m) in found and rest:
            out.append(_fail("two_dates", f"The file gives two dates for the {h}: {found[(d, m)]} and {_some(rest)}. The "
                             f"request says {words}.", len(rest)))
    return out


# ---- names ------------------------------------------------------------------------------------------------------------
_CAP = r"[A-Z][\w'’]*[a-z][\w'’]*"
_NAME = re.compile(rf"\b{_CAP}(?:\s+(?:&|and|of|al|el|bin|de|van|von)\s+{_CAP}|\s+{_CAP}){{1,3}}|\b(?:Mr|Mrs|Ms|Dr|Miss|Prof)\.?\s+{_CAP}")
_NOT_NAMES = set(_DAYS) | {m for m in _MONTHS if m.isascii()} | {
    "write", "make", "create", "draft", "prepare", "please", "dear", "word", "excel", "powerpoint", "the", "a", "an", "and", "of",
    "new", "our", "my", "your", "in", "to", "for", "from", "with", "build", "send", "one", "add", "note", "memo", "letter"}


_PAPER = (r"(?i:\b(?:letter|reference|invitation|contract|agreement|nda|offer|certificate|invoice|proposal|quote)\b)[^.\n]{0,30}"
          r"\b(?:to|for|with|about|between)\s+")


def _names(text: str) -> set[tuple]:
    out = set()
    for ln in text.splitlines():
        for m in _NAME.finditer(ln):
            w = [re.sub(r"['’]s$", "", x).rstrip(".") for x in m.group(0).split()]
            while w and w[0].lower() in _NOT_NAMES:
                w.pop(0)
            while w and w[-1].lower() in _NOT_NAMES:
                w.pop()
            if len(w) >= 2:
                out.add(tuple(w))
    return out


def _slip(a: str, b: str) -> bool:
    """One word is the other with a letter or two wrong: Reed and Reid, Porter and Portar. Not Austria and Australia, and
    not a longer form of the same word (German, Germany)."""
    x, y = a.lower(), b.lower()
    if x == y or min(len(x), len(y)) < 4 or x[0] != y[0] or x.startswith(y) or y.startswith(x) or abs(len(x) - len(y)) > 1:
        return False
    if len(x) == len(y):
        diff = [i for i in range(len(x)) if x[i] != y[i]]
        return len(diff) == 1 or (len(diff) == 2 and x[diff[0]] == y[diff[1]] and x[diff[1]] == y[diff[0]])
    s, g = sorted((x, y), key=len)
    return any(g[:i] + g[i + 1:] == s for i in range(len(g)))


def _who(req: str, text: str) -> list[dict]:
    have = _names(text)
    asked = _names(req)
    low = text.lower()
    out: dict = {}
    for n in sorted(asked):
        for h in sorted(have):
            for i in range(len(h) - len(n) + 1):
                part = h[i:i + len(n)]
                off = [(a, b) for a, b in zip(n, part) if a.lower() != b.lower()]
                if len(off) != 1 or not _slip(*off[0]) or part in asked:       # Mario Costa may write about Maria Costa
                    continue
                if off[0][0] == n[0] and " ".join(n).lower() in low:
                    continue                                 # Anna Brown is there, and so is Anne Brown: two people
                out.setdefault(off[0], _fail("name", f"The request says {' '.join(n)}; the file says {' '.join(part)}. Use "
                                             "the request's spelling everywhere.", len(re.findall(rf"\b{re.escape(off[0][1])}\b", text))))
    if out:
        return list(out.values())
    for n in sorted(asked if len(_LATIN.findall(text)) > len(_AR.findall(text)) else ()):
        words = [w for w in n if len(w) > 2 and w.lower() not in ("and", "miss", "prof", "mrs")]
        if words and not any(w.lower() in low for w in words) \
                and re.search(_PAPER + re.escape(" ".join(n)[:12]), re.sub(r"\s+", " ", req)):
            return [_fail("name", f"The request is about {' '.join(n)}; the file never names them.")]
    return []


# ---- amounts ----------------------------------------------------------------------------------------------------------
_CUR = r"(?:[$€£¥]|\b(?:USD|EUR|GBP|SAR|AED|EGP)\b)"
_SUM = re.compile(rf"(?:{_CUR}\s?(\d[\d,]*(?:\.\d+)?)|\b(\d[\d,]*(?:\.\d+)?))\s?(k|m|mn|bn|million|billion|thousand)?\b", re.I)
_ROUGH = re.compile(r"\b(?:about|around|roughly|approx\w*|nearly|almost|over|under|up to|at most|at least|max(?:imum)?|less than|"
                    r"more than|circa)\s*$|~\s*$", re.I)


def _sums(text: str, money_only: bool) -> dict[float, str]:
    out = {}
    for m in _SUM.finditer(text.translate(_AR_DIGITS)):
        cur = m.group(1) is not None or re.match(r"\s?(?:pounds|dollars|euros|riyals?|dirhams?|USD|EUR|GBP|SAR|AED|EGP)\b",
                                                 text[m.end():m.end() + 10], re.I)
        if money_only and (not cur or _ROUGH.search(text[max(0, m.start() - 14):m.start()])):
            continue
        v = float((m.group(1) or m.group(2)).replace(",", ""))
        v *= {"k": 1e3, "t": 1e3, "m": 1e6, "b": 1e9}.get((m.group(3) or " ")[0].lower(), 1)
        if v >= 100:
            out.setdefault(round(v, 2), m.group(0).strip())
    return out


# An amount beside one of these is another amount than the one asked for.
_OTHER_SUM = re.compile(r"\b(?:last|previous|earlier|before|prior|was|were|had|each|per|fees?|deposit|interest|tax|vat|discount|saving|"
                        r"monthly|weekly|\d+\s?%|percent|per cent)\b", re.I)


def _other_sum(text: str, words: str) -> bool:
    """Every place where the amount stands has such a word close to it."""
    at = [m.start() for m in re.finditer(re.escape(words), text)]
    return all(_OTHER_SUM.search(re.split(r"[.!?]\s|\n", text[max(0, i - 30):i])[-1] + " _ "
                                 + re.split(r"[.!?,;](?:\s|$)|\n", text[i + len(words):i + len(words) + 16])[0]) for i in at)


def _how_much(req: str, text: str) -> list[dict]:
    asked, said, money = _sums(req, True), _sums(text, False), _sums(text, True)
    out = []
    for v, words in asked.items():
        parts = [x for x in money if x < v]
        if v in said or any(abs(x * k - v) < 1 for x in parts for k in (*range(2, 10), 11, 12)) \
                or any(abs(a + b - v) < 1 for i, a in enumerate(parts) for b in parts[i + 1:]):
            continue                                         # said, or given in parts that make it up
        digits = sorted(f"{v:.0f}")
        slips = [w for x, w in said.items() if x != v and x not in asked and sorted(f"{x:.0f}") == digits and len(set(digits)) > 2] \
            + [w for x, w in money.items() if x in (v * 10, v / 10) and x not in asked]
        near = next((w for w in slips if not _other_sum(text.translate(_AR_DIGITS), w)), "")
        if near:
            out.append(_fail("amount", f"The request says {words}; the file never does, and says {near}."))
    return out


# ---- parts the request lists -------------------------------------------------------------------------------------------
_PARTS = re.compile(r"\b(?:sections?|parts|chapters|headings)\s*(?:on|for|about|called|covering|:)\s*([^.\n;?!]{4,200})", re.I)
_SMALL = {"the", "and", "our", "your", "their", "for", "with", "about", "what", "how", "why", "who", "each", "any", "all", "a",
          "an", "of", "to", "in", "on", "we", "it", "is", "are", "at", "by", "from", "this", "that", "please", "also", "short"}
_ALWAYS = re.compile(r"\W*(?:next steps?|summary|introduction|conclusions?|contents|background|recommendations?|sources?|"
                     r"appendix|notes?)\W*$", re.I)


def _parts(req: str, text: str, heads: list[str]) -> list[dict]:
    """A part the request lists that is not in the file. A heading may use another word for it ("Schedule" for timeline), so
    a part is missing only when no heading is left over that could be it. Only for an English file: the words are compared."""
    m = _PARTS.search(req)
    if not m or not _in_english(text, 3) or len(_AR.findall(text)) > len(_LATIN.findall(text)):
        return []
    items = [x.strip() for x in re.split(r",|\band\b|&", m.group(1)) if x.strip()]
    stem = lambda x: [w[:5] for w in re.findall(r"[a-z]{3,}", x.lower()) if w not in _SMALL]  # noqa: E731
    low, about = text.lower(), " ".join([req[:m.start()], req[m.end():]]).lower()
    gone, there = [], []
    for x in items if len(items) >= 2 else []:
        words = stem(x)
        if words and len(words) <= 4:
            (there if any(w in low for w in words) else gone).append(x)
    known = {w for x in there for w in stem(x)}
    spare = [h for h in heads if not _ALWAYS.match(h) and not known & set(stem(h))
             and not any(w[:4] in about for w in stem(h))]     # a heading with the request's own words is the title
    if len(spare) >= len(gone):
        return []
    return [_fail("section", f"The request asks for a section on {' and '.join(gone)}; the file has none.", len(gone))]


# ---- language ---------------------------------------------------------------------------------------------------------
_AR = re.compile(r"[\u0600-\u06ff]")
_LATIN = re.compile(r"[A-Za-z]")
_BOTH = re.compile(r"\bbilingual\b|\bboth languages\b|\barabic and english\b|\benglish and arabic\b|\bside by side\b|باللغتين|"
                   r"بالعربي\S* و\S*(?:إنجليزي|انجليزي)|\boriginal\b", re.I)


_DOC = (r"(?:letters?|memos?|reports?|versions?|translations?|texts?|e-?mails?|notes?|documents?|cvs?|resum[eé]s?|contracts?|"
        r"agreements?|invitations?|proposals?|presentations?|decks?|slides?|papers?|summar(?:y|ies)|files?|articles?|essays?|"
        r"messages?|flyers?|posters?|guides?|plans?|budgets?|spreadsheets?|workbooks?|invoices?|minutes|announcements?|poems?|"
        r"stor(?:y|ies)|speech(?:es)?|polic(?:y|ies)|forms?)")
_MAKE = r"\b(?:write|make|create|draft|prepare|build|produce|send|give|need|want|do|compose|type)\b"
_BEFORE = r"(?:\s+(?:me|us|a|an|the|one|two|three|short|formal|polite|brief|new|simple|long|good|nice|full|page|my|our|\d+))*\s+"
_STUDIED = re.compile(r"\b(?:grades?|marks?|class(?:es)?|lessons?|exams?|tests?|courses?|scores?|degree|progress|results?|speak\w*|spoke|"
                      r"talk\w*|teach\w*|taught|read\w*|learn\w*|fluent|weak|good|bad|better|fail\w*|pass\w*|homework)\b[^.,;]{0,20}$", re.I)


def _asks(req: str, language: str) -> bool:
    """The file itself is asked for in this language: "a letter in Arabic", "write it in Arabic", "an Arabic letter", or the
    request ends with "in Arabic". Not "about the Arabic report my son got" and not "into Arabic markets"."""
    if re.search(rf"{_MAKE}{_BEFORE}{language}\s+(?:\w+\s+)?{_DOC}\b", req, re.I) \
            or re.search(rf"\btranslat\w+\b[^.\n]{{0,80}}\b(?:in|into|to)\s+(?:\w+\s+)?{language}\b", req, re.I) \
            or re.search(rf"\b(?:(?:{_DOC}|all|write|answer)\s+(?:in|into)|(?:it|this|that|them|everything)\s+(?:(?:but|now|again|only)\s+)?"
                         rf"(?:in|into|to))\s+(?:(?:formal|simple|plain|modern|standard|good)\s+)?{language}\b"
                         r"(?!\s+(?:markets?|class\w*|lessons?|schools?|teachers?|countr\w+|studies|literature|food))", req, re.I):
        return True
    m = re.search(rf"\bin\s+(?:formal |simple |plain |modern |standard )?{language}\W*$", req, re.I)
    return bool(m) and not _STUDIED.search(req[:m.start()])


def _plain_ar(t: str) -> str:
    """Arabic letters people write in more than one way, written in one."""
    t = re.sub("[\u064b-\u0652\u0640]", "", t)
    return t.translate(str.maketrans("أإآىةؤئ", "اااي" + "هوي"))


_AR_DOC = r"(?:رساله|خطاب|ايميل|بريد|تقرير|مذكره|دعوه|سيره|عقد|عرض|ملخص|نص|نسخه|ملف|مستند|مقال|ترجمه|وثيقه|اعلان)"
_AR_EN = r"(?:انجليزيه?|انكليزيه?|انقليزيه?|انجلش|english)"
_AR_FOR_EN = re.compile(rf"\b(?:ب|بال|لل|ل)(?:لغه )?(?:ال)?{_AR_EN}\b|\bباللغه (?:ال)?{_AR_EN}|\bالي (?:اللغه )?(?:ال)?{_AR_EN}\b|"
                        rf"\b(?:ال)?{_AR_DOC} (?:(?!ل|عن|الي)\S+ )?(?:ال)?{_AR_EN}\b|\bin english\b", re.I)
_AR_FOR_AR = re.compile(r"\bبال?عربيه?\b|\bباللغه العربيه\b|\b(?:الي|لل) ?(?:ال)?عربيه?\b")
_AR_OTHER = re.compile(rf"{_AR_EN}|فرنسي|الماني|اسباني|ايطالي|تركي|برتغالي|هولندي|سويدي|روسي|صيني|\b(?:french|german|spanish|turkish)\b", re.I)
_AR_AGAIN = re.compile(r"\b(?:نسخه|نفس|كمان|تاني|تانيه|ثاني|ثانيه|اخر|اخري|ايضا|برضه|مثل|زي|كرر|اعد|كذلك)\b")


def _wanted(req: str) -> tuple[str, bool]:
    """(the language the file is asked for in, or "", whether the request says so). An Arabic request with no word on it
    asks for Arabic, unless it speaks of another language or of one more of what was made before."""
    if len(_AR.findall(req)) > len(_LATIN.findall(req)):
        t = _plain_ar(req)
        en, ar = bool(_AR_FOR_EN.search(t)), bool(_AR_FOR_AR.search(t))
        if en or ar:
            return ("" if en and ar else "English" if en else "Arabic"), True
        return ("" if _AR_OTHER.search(t) or _AR_AGAIN.search(t) else "Arabic"), False
    ar, en = _asks(req, "arabic"), _asks(req, "english")
    return ("Arabic" if ar else "English") if ar != en else "", True


def _script(text: str) -> str:
    ar, la = len(_AR.findall(text)), len(_LATIN.findall(text))
    return "" if ar + la < 80 else "Arabic" if ar > la else "English" if ar == 0 or la > 3 * ar else ""


def _beside(path) -> str:
    """The language of the last Word or PowerPoint file made in the same folder before this one ("" when there is none):
    the chat may go on in it while the person writes in the other."""
    p = Path(path)
    try:
        near = sorted(((q.stat().st_mtime, q) for q in p.parent.iterdir() if q.suffix.lower() in (".docx", ".pptx") and q != p
                       and not q.name.startswith("~$") and q.stat().st_size < 5_000_000), reverse=True)
        return _script("\n".join(_read(near[0][1])[0])) if near else ""
    except Exception:  # noqa: BLE001 - a file beside this one that cannot be read says nothing
        return ""


def _language(req: str, paras: list[str], path=None) -> list[dict]:
    if _BOTH.search(req):
        return []
    main, (want, said) = _script("\n".join(paras)), _wanted(req)
    if want and main and main != want and (said or path is None or _beside(path) != main):
        return [_fail("language", f"The file is in {main}; the request asks for {want}.", len(paras))]
    other = {"Arabic": "English", "English": "Arabic"}.get(main)
    odd = []
    for p in paras if other else []:
        if re.match(r"\s*(?:source|sources|المصدر)\b", p, re.I) or p.strip() in req:
            continue
        a, b = len(_AR.findall(p)), len(_LATIN.findall(p))
        if (main == "Arabic" and b > 9 * a and len(re.findall(r"\b[a-z]{2,}\b", p)) >= 6) \
                or (main == "English" and a > 9 * b and len(p.split()) >= 5):
            odd.append(p.strip())
    if not odd:
        return []
    return [_fail("language", f"{'One part' if len(odd) == 1 else f'{len(odd)} parts'} of this {main} file {'is' if len(odd) == 1 else 'are'} "
                  f"in {other}: " + _some([f"\"{p[:70]}\"" for p in odd], 3) + f". Write it in {main}.", len(odd))]


# ---- unfinished --------------------------------------------------------------------------------------------------------
_TEMPLATE = re.compile(r"\btemplates?\b|\bplaceholders?\b|\bblanks?\b|\bfill(?:ed)? in\b|\bform\b|\bmail merge\b|"
                       r"\bquiz\w*|\bworksheets?\b|\bgaps?\b|\bcloze\b|\bexercises?\b|قالب|نموذج|فراغ", re.I)
_LEFT = re.compile(r"\[(?:insert|name|company|date|client|your|address|amount|phone|email|x+|\.\.\.|tbd|tbc)\b[^\]\n]{0,60}\]|"
                   r"\blorem ipsum\b|\bx{4,}\b(?!\s?\d)|\bxx[:/.]xx\b|\{\{[^}\n]{0,60}\}\}|\bclick to add (?:title|text)\b|<(?:name|date|company|address|amount)>|"
                   r"\[(?:اسم|الاسم|التاريخ|تاريخ|العنوان|المبلغ|أدخل|ادخل)[^\]\n]{0,60}\]", re.I)
# No sentence ends in these. In a long line, and not in a list or a greeting, "of" or a comma is a stop too.
_STOPS = re.compile(r"\b(?:and|or|the|a|an|because)$", re.I)
_STOPS_LONG = re.compile(r"(?:\b(?:of|to|with|for|which|from|by|is|are|will)|,)$", re.I)
# The last row of a list people sign or fill in by hand is empty on purpose.
_BY_HAND = re.compile(r"\b(?:sign\w*|initials?|log|attendance|register|check-?lists?|tick|done|rota|planner|timetable|tracker|notes?|"
                      r"comments?|score|date signed|witness)\b|توقيع|سجل|حضور|ملاحظات", re.I)
_SUM_ROW = re.compile(r"\s*(?:(?:grand |sub-? ?)?total|sum|المجموع|الإجمالي|الاجمالي)", re.I)


def is_template(request: str) -> bool:
    """A template or a form keeps its placeholders."""
    return bool(_TEMPLATE.search(str(request or "").split(SEP)[0]))


def _unfinished(req: str, paras: list[str], tables: list[list[list[str]]]) -> list[dict]:
    out = []
    if not _TEMPLATE.search(req):
        cells = [c for t in tables for r in t for c in r]
        from engines.review import doc_kinds as K
        from engines.review.doc_md import OWN_FIELD
        own = K.classify(req, "word", "\n".join(paras[:12])) in K.OWN_FACTS       # a letter's [Your name] is the person's to fill in
        left = [m.group(0) for x in paras + cells for m in _LEFT.finditer(x) if not (own and OWN_FIELD.fullmatch(m.group(0)))]
        if left:
            out.append(_fail("placeholder", ("A placeholder is" if len(set(left)) == 1 else "Placeholders are") + " left in the file: "
                             + _some([f"'{x}'" for x in left], 8) + ". Write the real words, or leave the line out and say in your "
                             "answer what is missing.", len(left)))
        ends = []
        for t in tables if not _BY_HAND.search(req) else []:
            full = [r for r in t[:-1] if all(c.strip() for c in r)]
            last = t[-1] if t else []
            if len(t) >= 4 and len(last) >= 3 and len(full) == len(t) - 1 and last[0].strip() and not _SUM_ROW.match(last[0]) \
                    and not _BY_HAND.search(" | ".join(t[0] + [last[0]])) and all(c.strip() in ("", "...", "…") for c in last[1:]):
                ends.append(f"'{last[0].strip()[:40]}'")
        if ends:
            out.append(_fail("table", f"A table stops in its last row: {_some(ends)} has nothing beside it.", len(ends)))
    end = next((p.strip() for p in reversed(paras) if p.strip()), "")
    n = len(end.split())
    if (n >= 5 and _STOPS.search(end)) or (n >= 12 and _STOPS_LONG.search(end)):
        out.append(_fail("stops", f"The text stops in the middle of a sentence: \"...{end[-60:]}\"."))
    return out


# ---- totals -----------------------------------------------------------------------------------------------------------
_TOTAL_ROW = re.compile(r"\s*(?:(?:grand )?total\s*(?:due|cost|costs|amount)?\s*:?|المجموع|الإجمالي|الاجمالي)\s*(?:\([^)]*\))?\s*", re.I)
_SUBTOTAL = re.compile(r"\s*(?:sub-? ?total|المجموع الفرعي|الإجمالي الفرعي|الاجمالي الفرعي)\s*:?\s*", re.I)


def _twice(labels: list[str], above: list[float], total: float) -> float | None:
    """What the lines above a typed total add up to, when the total counts a subtotal a second time, else None. Only this is certain from figures alone.
    A total that isn't the sum of its lines may be an average price, people counted once, a balance or a sum with a line the table doesn't show,
    and twice the subtotal alone may be two sites or both ways."""
    run = part = 0.0
    subs = []
    for name, v in zip(labels, above):
        if not _SUBTOTAL.fullmatch(name):
            run, part = run + v, part + v
        elif min(abs(v - run), abs(v - part)) > 0.005:
            return None
        else:
            subs.append(v)
            part = 0.0
    near = max(0.005, 1e-9 * abs(total))
    return run if any(subs) and abs(part) > near and abs(total - run - sum(subs)) <= near and abs(total - run) > near else None


def _said_twice(where: str, total: float, run: float) -> str:
    return f"The total typed in {where} is {total:,g}, and the lines above it add up to {run:,g}: a subtotal is counted a second time."


def table_totals(path) -> list[dict]:
    """A total in a table of a Word file that counts a subtotal twice."""
    from engines.review.doc_md import _val
    out = []
    for t in _read(path)[1]:
        for i, r in enumerate(t):
            if i < 3 or not _TOTAL_ROW.fullmatch(r[0]):
                continue
            rows = [x for x in t[1:i] if len(x) == len(r)]
            for c in range(1, len(r)):
                v, above = _val(r[c]), [_val(x[c]) for x in rows]
                if v is None or any(x is None for x in above):
                    continue
                run = _twice([x[0] for x in rows], above, v)
                if run is not None:
                    out.append(_fail("total", _said_twice(f"the column '{t[0][c][:30]}'", v, run)))
    return out


def unlike_totals(path) -> list[tuple]:
    """(row, heading, the total, what its lines add up to) for a typed total in a table of a Word file that isn't the sum of its lines and that nothing
    in the figures explains, the first of each table. The same reading as in a workbook (engines/sheets/typed_totals.py), and a question as there."""
    from openpyxl import Workbook
    from engines.review.doc_md import _format, _val
    from engines.sheets.typed_totals import unexplained
    tables = _read(path)[1]

    def asked(points: bool) -> dict:
        """points: 12.400 is twelve thousand, in a column where every figure with a point has this form."""
        wb, out = Workbook(), {}
        for k, t in enumerate(tables):
            ws = wb.create_sheet(str(k))
            for c in range(1, max(map(len, t), default=0) + 1):
                col = [r[c - 1].strip() if c <= len(r) else "" for r in t]
                thousands = points and all(re.fullmatch(r"\D*[1-9]\d{0,2}(?:\.\d{3})+\D*", x) for x in col if "." in x and _val(x) is not None)
                for i, text in enumerate(col, 1):
                    v = _val(text.replace(".", "") if thousands else text) if c > 1 else None
                    if v is not None and abs(v) > 1e15:
                        v = None
                    if text:
                        ws.cell(i, c, text if v is None else v).number_format = "0%" if v is not None and _format(text) == "pct" else "General"
        for s, found in unexplained(wb).items():
            out |= {(int(s), r, c): (name.strip(), total, run) for r, c, name, total, run in found}
        return out

    plain = asked(False)
    got = {at: x for at, x in asked(True).items() if at in plain} if plain else {}                     # right when read either way: nothing to ask
    first = {at[0]: (at, x) for at, x in reversed(sorted(got.items()))}
    head = lambda k, c: h if tables[k] and c <= len(tables[k][0]) and (_val(h := tables[k][0][c - 1].strip()) is None or re.fullmatch(r"(?:19|20)\d\d", h)) else ""  # noqa: E731
    return list(dict.fromkeys((name, head(k, at[2]), total, run) for k, (at, (name, total, run)) in sorted(first.items())))


def _wide(path) -> list[dict]:
    """A Word table set wider than the text on its page: the last columns are off the paper."""
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(str(path))
    room = max(((s.page_width or 0) - (s.left_margin or 0) - (s.right_margin or 0)) / 635 for s in doc.sections)
    edge = max((s.page_width or 0) / 635 for s in doc.sections)
    out = []
    for i, t in enumerate(doc.tables, 1):
        fixed = t._tbl.tblPr.find(qn("w:tblLayout"))
        width = sum(int(g.get(qn("w:w")) or 0) for g in t._tbl.tblGrid.findall(qn("w:gridCol")))
        if fixed is not None and fixed.get(qn("w:type")) == "fixed" and room and width > max(room * 1.1, edge * 0.95):
            out.append(_fail("table", f"Table {i} is wider than the page, so its last columns are cut off. Make it fit the page."))
    return out


def _headings(path) -> list[str]:
    """The headings of a Word file, and short lines that stand over a paragraph as one."""
    from engines.review.doc_md import _blocks
    b = [x for x in _blocks(str(path)) if x[0] == "t" or x[2].strip()]
    out = []
    for i, x in enumerate(b):
        if x[0] == "p" and (x[1].lower().startswith("heading") or (
                len(x[2].split()) <= 6 and not re.search(r"[.:,;!?،؟\d]", x[2]) and i + 1 < len(b)
                and (b[i + 1][0] == "t" or len(b[i + 1][2].split()) > 6))):
            out.append(x[2].strip())
    return out


def _read(path) -> tuple[list[str], list]:
    """(paragraphs, tables as rows of cells) of a Word, Excel or PowerPoint file."""
    ext = Path(path).suffix.lower()
    if ext == ".docx":
        from engines.review.doc_md import _blocks
        blocks = _blocks(str(path))
        return [b[2] for b in blocks if b[0] == "p"], [b[1] for b in blocks if b[0] == "t"]
    if ext == ".pptx":
        from pptx import Presentation
        paras, tables = [], []
        for s in Presentation(str(path)).slides:
            for sh in s.shapes:
                if sh.has_text_frame:
                    paras += [p.text for p in sh.text_frame.paragraphs if p.text.strip()]
                elif getattr(sh, "has_table", False) and sh.has_table:
                    tables.append([[c.text for c in r.cells] for r in sh.table.rows])
        return paras, tables
    from openpyxl import load_workbook
    wb = load_workbook(str(path), read_only=True)
    try:
        return [v for ws in wb.worksheets for r in ws.iter_rows(max_row=2000, values_only=True) for v in r
                if isinstance(v, str) and not v.startswith("=")], []
    finally:
        wb.close()


def _own_words(request: str) -> str:
    """What the person wrote. The app's line with the names of the files they attached asks for nothing: a date in the name
    of a price list ("Market data 4 Dec.xlsx") was wanted in the letter and in the model (27 Dec 2026)."""
    from meshpool_harness.ui.message_files import without_note
    return without_note(str(request or "").split(SEP)[0])


def check(path, request: str) -> list[dict]:
    """[{"rule": "asked:...", "message", "n"}] for a new Word, Excel or PowerPoint file. Raises when the file cannot be read."""
    req = _own_words(request)
    ext = Path(path).suffix.lower()
    paras, tables = _read(path)
    text = "\n".join(paras + [" | ".join(r) for t in tables for r in t])
    out = _who(req, text) + _when(req, text, path)
    if ext in (".xlsx", ".xlsm"):
        return out + [f for f in _unfinished(req, paras, []) if f["rule"] == "asked:placeholder"]
    out += _how_much(req, text) + _language(req, paras, path) + _unfinished(req, paras, tables)
    if ext == ".docx":
        out += _parts(req, text, _headings(path)) + _wide(path)
    return out


def once(fails: list[dict]) -> list[dict]:
    """The document rules name each placeholder too: one the check above has named already is not said twice."""
    named = " ".join(x["message"] for x in fails if x["rule"] == "asked:placeholder")
    return [x for x in fails if not (x["rule"].endswith("W3") and any(q in named for q in re.findall(r"'[^']+'", x["message"])))]


def facts_lost(request: str, before: str, after: str) -> bool:
    """A name or a date of the request was in the text before a cut and is not there after it."""
    req, a, b = _own_words(request), before.lower(), after.lower()
    if any(n[-1].lower() in a and n[-1].lower() not in b for n in _names(req)):
        return True
    was, now = {x[:2] for x in _dates(before)}, {x[:2] for x in _dates(after)} | _also(after)
    return any(x[:2] in was and x[:2] not in now for x in _dates(req))


# ---- spelling ---------------------------------------------------------------------------------------------------------
# What a proofreading model was paid for on every Word file: a misspelt common word and a small word typed twice. A word is put
# right only where it cannot be anything else: in small letters (Dr Teh is a name), in a line of English ("les adresses" is
# right in French), not in quotes, not when the request has it, and not in a text about spelling.
_TYPOS = dict(p.split(":") for p in (
    "teh:the recieve:receive recieved:received recieving:receiving seperate:separate seperately:separately definately:definitely "
    "occured:occurred occuring:occurring occurence:occurrence accomodate:accommodate accomodation:accommodation untill:until "
    "wich:which becuase:because beleive:believe begining:beginning buisness:business "
    "comittee:committee commitee:committee concious:conscious enviroment:environment existance:existence "
    "experiance:experience familar:familiar foriegn:foreign goverment:government gaurantee:guarantee garantee:guarantee "
    "immediatly:immediately independant:independent knowlege:knowledge maintainance:maintenance maintenence:maintenance "
    "managment:management neccessary:necessary necesary:necessary noticable:noticeable ocasion:occasion occassion:occasion "
    "oppurtunity:opportunity posession:possession prefered:preferred priviledge:privilege probaly:probably "
    "proffesional:professional publically:publicly recomend:recommend reccomend:recommend "
    "recomended:recommended refered:referred relevent:relevant responsability:responsibility "
    "succesful:successful succesfully:successfully sucessful:successful suprise:surprise thier:their tommorow:tomorrow "
    "tommorrow:tomorrow tomorow:tomorrow truely:truly unfortunatly:unfortunately writting:writing agreeement:agreement "
    "arguement:argument assesment:assessment attendence:attendance availible:available avaliable:available benifit:benefit "
    "benifits:benefits collegue:colleague collegues:colleagues developement:development dissapoint:disappoint "
    "equiptment:equipment expences:expenses febuary:february finaly:finally acheive:achieve acheived:achieved "
    "aquire:acquire acknowlege:acknowledge appartment:apartment aproval:approval liason:liaison milennium:millennium").split())
_WORD = re.compile(r"(?<!word )(?<![\w@/.\\*_\"'“‘«-])[a-z]{3,14}(?![\w@/\\*_\"'”’»-]|\.\w)")
_TWICE = re.compile(r"\b(the|an|our|your)[ \t]+\1\b(?![-'’])")
_ON_SPELLING = re.compile(r"\b(?:mis-?)?spell(?:ings?|ed|t)?\b|\btypos?\b|\bproof-?read|\bdictation\b|\bworksheets?\b", re.I)
_QUOTED = re.compile(r"\"[^\"\n]*\"|“[^”\n]*”|«[^»\n]*»|(?<!\w)['‘][^'’\n]*['’](?!\w)|\[[^\]\n]*\]\([^)\n]*\)|`[^`\n]*`")


def fix_spelling(markdown: str, request: str = "") -> tuple[str, list[tuple[str, str]]]:
    """(the text, [(wrong, right)]) with common misspellings and doubled small words of an English text put right."""
    text, fixes = str(markdown), []
    if _ON_SPELLING.search(text) or _ON_SPELLING.search(str(request)):
        return text, []
    asked = set(re.findall(r"[a-z]+", str(request).lower()))

    def word(m):
        w = m.group(0)
        good = _TYPOS.get(w)
        if not good or w in asked:
            return w
        fixes.append((w, good))
        return good

    def twice(m):
        fixes.append((m.group(0), m.group(1)))
        return m.group(1)
    out, code = [], False
    for ln in text.split("\n"):
        if ln.strip().startswith("```"):
            code = not code
        if not code and _in_english(ln):
            bits, at = [], 0
            for q in [*_QUOTED.finditer(ln), None]:            # what stands in quotes, code and links stays
                bits.append(_TWICE.sub(twice, _WORD.sub(word, ln[at:q.start() if q else len(ln)])))
                if q:
                    bits.append(q.group(0))
                    at = q.end()
            ln = "".join(bits)
        out.append(ln)
    return "\n".join(out), list(dict.fromkeys(fixes))
