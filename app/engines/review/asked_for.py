"""Free checks of a new file against the request that led to it: no model, no guess.

    names      "Harlow & Reid" where the request says "Harlow & Reed"
    dates      12 March where the request says 19 March, two dates for the same event, "Monday" beside a Friday
    amounts    56,000 where the request says 65,000
    sections   a part the request lists that is nowhere in the file
    language   English in an Arabic letter, or the whole file in the wrong language
    unfinished a placeholder, a table whose last row stops, a table wider than its page, text that stops mid-sentence

Each check needs the same thing named on both sides and a plain difference between them. What it cannot decide it leaves
alone: the request may name a date only to say when the file is needed, and a template keeps its placeholders. The rules of
a memo, a report or a model are doc_md's and the workbook check's; this module adds none of its own to them."""
from __future__ import annotations

import datetime as dt
import re
from collections import Counter
from pathlib import Path

SEP = "\u200b"
_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_MONTHS = {m: i % 12 + 1 for i, m in enumerate(
    "january february march april may june july august september october november december "
    "jan feb mar apr may jun jul aug sep oct nov dec".split())}
_MONTHS.update({"sept": 9, "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5, "يونيو": 6,
                "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10, "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12})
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


def _fail(rule: str, message: str) -> dict:
    return {"rule": f"asked:{rule}", "message": message}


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


_EVENTS = (r"(?:move|moving day|meeting|deadline|opening|launch|event|handover|visit|trip|ceremony|training|hearing|interview|"
           r"party|wedding|start date|closing date|delivery)")
_EVENT = re.compile(r"\b(?:the|our) (?:office )?(" + _EVENTS + r")\b(?!\s+(?:back|budget|plan|team))[^.\n;:|]{0,30}$", re.I)
_MOVES = re.compile(r"\b(?:moves?|moving|move)\b[^.,\n;:|\d]{0,60}\bon\s*$", re.I)


def _event(text: str, start: int) -> str:
    before = text[max(0, start - 90):start]
    if _MOVES.search(before):
        return "move"
    m = _EVENT.search(before)
    return re.sub(r"^moving day$", "move", m.group(1).lower()) if m else ""


def _when(req: str, text: str) -> list[dict]:
    out = []
    asked = [x for x in _dates(req) if not _NEEDED_BY.search(req[max(0, x[4] - 60):x[4]])]
    said = _dates(text)
    years = {(d, m): y for d, m, y, *_ in asked if y}
    for d, m, y, w, *_, words in said:
        y = y or years.get((d, m))
        if w is not None and y:
            try:
                real = dt.date(y, m, d).weekday()
            except ValueError:
                continue
            if real != w:
                out.append(_fail("weekday", f"\"{words}\" is wrong: {d}/{m}/{y} is a {_DAYS[real].capitalize()}."))
                break
    for d, m, y, _, _, _, words in asked:
        same = [s for s in said if s[:2] == (d, m)]
        if same:
            other = next((s for s in same if y and s[2] and s[2] != y), None)
            if other and not any(s[2] in (y, None) for s in same):
                out.append(_fail("date", f"The request says {words}; the file says {other[6]}."))
            continue
        near = next((s for s in said if (s[1] == m or s[0] == d) and (not y or not s[2] or s[2] == y)), None)
        if near:
            out.append(_fail("date", f"The request says {words}; the file never does, and says {near[6]}."))
    for d, m, _, _, _, _, words in asked:
        heads: dict = {}
        flat = text.translate(_AR_DIGITS)
        for s in said:
            if re.match(r"\s*(?:to|until|till|-|–|and|or)\s", flat[s[5]:s[5] + 8]) \
                    or re.search(r"\b(?:to|until|till|and|or)\s+(?:\w+day\s+)?$|[-–]\s*$", flat[max(0, s[4] - 20):s[4]]):
                continue                                     # "from 19 March to 21 March" is one event over days
            h = _event(flat, s[4])
            if h:
                heads.setdefault(h, {})[s[:2]] = s[6]
        for h, found in heads.items():
            if (d, m) in found and len(found) > 1:
                rest = next(v for k, v in found.items() if k != (d, m))
                out.append(_fail("two_dates", f"The file gives two dates for the {h}: {found[(d, m)]} and {rest}. The "
                                 f"request says {words}."))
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
    for n in sorted(asked):
        for h in have:
            for i in range(len(h) - len(n) + 1):
                part = h[i:i + len(n)]
                off = [(a, b) for a, b in zip(n, part) if a.lower() != b.lower()]
                if len(off) == 1 and _slip(*off[0]):
                    return [_fail("name", f"The request says {' '.join(n)}; the file says {' '.join(part)}. Use the "
                                  "request's spelling everywhere.")]
    low = text.lower()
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


def _how_much(req: str, text: str) -> list[dict]:
    asked, said, money = _sums(req, True), _sums(text, False), _sums(text, True)
    for v, words in asked.items():
        if v in said:
            continue
        digits = sorted(f"{v:.0f}")
        near = next((w for x, w in said.items() if x != v and sorted(f"{x:.0f}") == digits and len(set(digits)) > 2), "") \
            or next((w for x, w in money.items() if x in (v * 10, v / 10)), "")
        if near:
            return [_fail("amount", f"The request says {words}; the file never does, and says {near}.")]
    return []


# ---- parts the request lists -------------------------------------------------------------------------------------------
_PARTS = re.compile(r"\b(?:sections?|parts|chapters|headings)\s*(?:on|for|about|called|covering|:)\s*([^.\n;?!]{4,200})", re.I)
_SMALL = {"the", "and", "our", "your", "their", "for", "with", "about", "what", "how", "why", "who", "each", "any", "all", "a",
          "an", "of", "to", "in", "on", "we", "it", "is", "are", "at", "by", "from", "this", "that", "please", "also", "short"}


def _parts(req: str, text: str) -> list[dict]:
    m = _PARTS.search(req)
    if not m:
        return []
    items = [x.strip() for x in re.split(r",|\band\b|&", m.group(1)) if x.strip()]
    low = text.lower()
    gone = []
    for x in items if len(items) >= 2 else []:
        words = [w for w in re.findall(r"[a-z]{3,}", x.lower()) if w not in _SMALL]
        if words and len(words) <= 4 and not any(w[:5] in low for w in words):
            gone.append(x)
    return [_fail("section", f"The request asks for a section on {' and '.join(gone)}; the file has none.")] if gone else []


# ---- language ---------------------------------------------------------------------------------------------------------
_AR = re.compile(r"[\u0600-\u06ff]")
_LATIN = re.compile(r"[A-Za-z]")
_BOTH = re.compile(r"\bbilingual\b|\bboth languages\b|\barabic and english\b|\benglish and arabic\b|\bside by side\b|باللغتين|"
                   r"بالعربي\S* و\S*(?:إنجليزي|انجليزي)|\boriginal\b", re.I)


def _wanted(req: str) -> str:
    ar = bool(re.search(r"\b(?:in|into|to) (?:\w+ )?arabic\b|\barabic (?:letter|memo|report|version|translation|text)\b|"
                        r"بالعربي|باللغة العربية|(?:إلى|الى) العربية", req, re.I))
    en = bool(re.search(r"\b(?:in|into|to) (?:\w+ )?english\b|\benglish (?:letter|memo|report|version|translation)\b|"
                        r"ب(?:ال)?(?:إنجليزي|انجليزي|إنكليزي)|باللغة (?:الإنجليزية|الانجليزية)|(?:إلى|الى) (?:الإنجليزية|الانجليزية)",
                        req, re.I))
    if ar != en:
        return "Arabic" if ar else "English"
    return "Arabic" if not ar and len(_AR.findall(req)) > len(_LATIN.findall(req)) else ""


def _language(req: str, paras: list[str]) -> list[dict]:
    if _BOTH.search(req):
        return []
    full = "\n".join(paras)
    ar, la = len(_AR.findall(full)), len(_LATIN.findall(full))
    if ar + la < 80:
        return []
    main, want = "Arabic" if ar > la else "English" if ar == 0 or la > 3 * ar else "", _wanted(req)
    if want and main and main != want:
        return [_fail("language", f"The file is in {main}; the request asks for {want}.")]
    for p in paras:
        if re.match(r"\s*(?:source|sources|المصدر)\b", p, re.I) or p.strip() in req:
            continue
        a, b = len(_AR.findall(p)), len(_LATIN.findall(p))
        if main == "Arabic" and b > 9 * a and len(re.findall(r"\b[a-z]{2,}\b", p)) >= 6:
            return [_fail("language", f"One part of this {main} file is in English: \"{p.strip()[:70]}\". Write it in {main}.")]
        if main == "English" and a > 9 * b and len(p.split()) >= 5:
            return [_fail("language", f"One part of this {main} file is in Arabic: \"{p.strip()[:70]}\". Write it in {main}.")]
    return []


# ---- unfinished --------------------------------------------------------------------------------------------------------
_TEMPLATE = re.compile(r"\btemplates?\b|\bplaceholders?\b|\bblanks?\b|\bfill(?:ed)? in\b|\bform\b|\bmail merge\b|قالب|نموذج|فراغ", re.I)
_LEFT = re.compile(r"\[(?:insert|name|company|date|client|your|address|amount|phone|email|x+|\.\.\.|tbd|tbc)\b[^\]\n]{0,60}\]|"
                   r"\blorem ipsum\b|\bx{4,}\b|\bxx[:/.]xx\b|\{\{[^}\n]{0,60}\}\}|\bclick to add (?:title|text)\b|<(?:name|date|company|address|amount)>|"
                   r"\[(?:اسم|الاسم|التاريخ|تاريخ|العنوان|المبلغ|أدخل|ادخل)[^\]\n]{0,60}\]", re.I)
_STOPS = re.compile(r"(?:\b(?:and|or|the|of|to|a|an|with|for|in|that|which|because|from|by|is|are|will)|,)$", re.I)


def is_template(request: str) -> bool:
    """A template or a form keeps its placeholders."""
    return bool(_TEMPLATE.search(str(request or "").split(SEP)[0]))


def _unfinished(req: str, paras: list[str], tables: list[list[list[str]]]) -> list[dict]:
    out = []
    if not _TEMPLATE.search(req):
        cells = [c for t in tables for r in t for c in r]
        m = next((m for m in map(_LEFT.search, paras + cells) if m), None)
        if m:
            out.append(_fail("placeholder", f"A placeholder is left in the file: '{m.group(0)}'. Write the real words, or leave "
                             "the line out and say in your answer what is missing."))
        for t in tables:
            full = [r for r in t[:-1] if all(c.strip() for c in r)]
            last = t[-1] if t else []
            if len(t) >= 4 and len(last) >= 3 and len(full) == len(t) - 1 and last[0].strip() \
                    and not re.match(r"\s*(?:(?:grand |sub)?total|sum|المجموع|الإجمالي)", last[0], re.I) \
                    and all(c.strip() in ("", "...", "…") for c in last[1:]):
                out.append(_fail("table", f"A table stops in its last row: '{last[0].strip()[:40]}' has nothing beside it."))
                break
    end = next((p.strip() for p in reversed(paras) if p.strip()), "")
    if len(end.split()) >= 5 and _STOPS.search(end):
        out.append(_fail("stops", f"The text stops in the middle of a sentence: \"...{end[-60:]}\"."))
    return out


def _book_totals(path) -> list[dict]:
    """A total typed into a workbook that is not the sum of the numbers above it (a formula adds them itself)."""
    from openpyxl import load_workbook
    wb = load_workbook(str(path))
    num = lambda c: isinstance(c.value, (int, float)) and not isinstance(c.value, bool) and "%" not in str(c.number_format)  # noqa: E731
    for ws in wb.worksheets:
        if ws.max_row > 2000 or ws.max_column > 60:
            continue
        rows = list(ws.iter_rows())
        for i, r in enumerate(rows):
            label = next((str(c.value) for c in r if c.value not in (None, "")), "")
            if not re.fullmatch(r"\s*(?:grand )?total\s*:?\s*|المجموع|الإجمالي", label, re.I):
                continue
            for j, c in enumerate(r):
                if not num(c):
                    continue
                above, k = [], i - 1
                while k >= 0 and num(rows[k][j]):
                    above.append(rows[k][j].value)
                    k -= 1
                if len(above) >= 2 and abs(sum(above) - c.value) > max(0.51, 0.001 * abs(c.value)):
                    return [_fail("total", f"The total typed in {ws.title}!{c.coordinate} is {c.value:,g}, and the numbers above "
                                  f"it add up to {sum(above):,g}. Use a SUM formula.")]
    return []


def _wide(path) -> list[dict]:
    """A Word table set wider than the text on its page: the last columns are off the paper."""
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(str(path))
    room = max(((s.page_width or 0) - (s.left_margin or 0) - (s.right_margin or 0)) / 635 for s in doc.sections)
    edge = max((s.page_width or 0) / 635 for s in doc.sections)
    for i, t in enumerate(doc.tables, 1):
        fixed = t._tbl.tblPr.find(qn("w:tblLayout"))
        width = sum(int(g.get(qn("w:w")) or 0) for g in t._tbl.tblGrid.findall(qn("w:gridCol")))
        if fixed is not None and fixed.get(qn("w:type")) == "fixed" and room and width > max(room * 1.1, edge * 0.95):
            return [_fail("table", f"Table {i} is wider than the page, so its last columns are cut off. Make it fit the page.")]
    return []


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


def check(path, request: str) -> list[dict]:
    """[{"rule": "asked:...", "message"}] for a new Word, Excel or PowerPoint file. Raises when the file cannot be read."""
    req = str(request or "").split(SEP)[0]
    ext = Path(path).suffix.lower()
    paras, tables = _read(path)
    text = "\n".join(paras + [" | ".join(r) for t in tables for r in t])
    out = _who(req, text) + _when(req, text)
    if ext in (".xlsx", ".xlsm"):
        return out + [f for f in _unfinished(req, paras, []) if f["rule"] == "asked:placeholder"] + _book_totals(path)
    out += _how_much(req, text) + _language(req, paras) + _unfinished(req, paras, tables)
    if ext == ".docx":
        out += _parts(req, text) + _wide(path)
    return out


# ---- spelling ---------------------------------------------------------------------------------------------------------
# What a proofreading model was paid for on every Word file: a misspelt common word and a word typed twice. Only words that
# are never right as they stand, so nothing can be made worse.
_TYPOS = dict(p.split(":") for p in (
    "teh:the recieve:receive recieved:received recieving:receiving seperate:separate seperately:separately definately:definitely "
    "occured:occurred occuring:occurring occurence:occurrence accomodate:accommodate accomodation:accommodation untill:until "
    "wich:which becuase:because beleive:believe adress:address adresses:addresses begining:beginning buisness:business "
    "comittee:committee commitee:committee concious:conscious enviroment:environment existance:existence "
    "experiance:experience familar:familiar foriegn:foreign goverment:government gaurantee:guarantee garantee:guarantee "
    "immediatly:immediately independant:independent knowlege:knowledge maintainance:maintenance maintenence:maintenance "
    "managment:management neccessary:necessary necesary:necessary noticable:noticeable ocasion:occasion occassion:occasion "
    "oppurtunity:opportunity paralel:parallel posession:possession prefered:preferred priviledge:privilege probaly:probably "
    "proffesional:professional profesional:professional publically:publicly recomend:recommend reccomend:recommend "
    "recomended:recommended refered:referred relevent:relevant responsability:responsibility responsable:responsible "
    "succesful:successful succesfully:successfully sucessful:successful suprise:surprise thier:their tommorow:tomorrow "
    "tommorrow:tomorrow tomorow:tomorrow truely:truly unfortunatly:unfortunately writting:writing agreeement:agreement "
    "arguement:argument assesment:assessment attendence:attendance availible:available avaliable:available benifit:benefit "
    "benifits:benefits collegue:colleague collegues:colleagues developement:development dissapoint:disappoint "
    "equiptment:equipment expences:expenses febuary:february finaly:finally acheive:achieve acheived:achieved "
    "aquire:acquire acknowlege:acknowledge appartment:apartment aproval:approval liason:liaison milennium:millennium").split())
_WORD = re.compile(r"(?<![\w@/.\\-])[A-Za-z]{4,14}(?![\w@/\\-]|\.\w)|(?<![\w@/.\\-])[Tt]eh(?![\w@/\\-]|\.\w)")
_TWICE = re.compile(r"\b(the|an|of|to|and|for|with|at|from|by|we|our|your|this)[ \t]+\1\b(?!-)|\b(The)[ \t]+the\b")


def fix_spelling(markdown: str) -> tuple[str, list[tuple[str, str]]]:
    """(the text, [(wrong, right)]) with common misspellings and doubled small words put right. Code and links stay."""
    fixes: list = []

    def word(m):
        w = m.group(0)
        good = _TYPOS.get(w.lower())
        if not good or w.isupper():
            return w
        good = good.capitalize() if w[0].isupper() else good
        fixes.append((w, good))
        return good

    def twice(m):
        fixes.append((m.group(0), m.group(1) or m.group(2)))
        return m.group(1) or m.group(2)
    out, code = [], False
    for ln in str(markdown).split("\n"):
        if ln.strip().startswith("```"):
            code = not code
        if not code and "`" not in ln and "](" not in ln:
            ln = _TWICE.sub(twice, _WORD.sub(word, ln))
        out.append(ln)
    return "\n".join(out), list(dict.fromkeys(fixes))
