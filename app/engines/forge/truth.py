"""The last word on what a deck states: a line stays when the user's table, files or words bear it out, or an exact calculation from
them does. What nothing bears out goes.

The earlier checks work the other way round: a line stays unless it is proven false. So a wrong total, a rank from the wrong
row, a visit to a site already visited and a rent "about to rise" all reached people (six decks, 24 Dec 2026). This one is
code alone, with no model call, and runs twice: its findings go back to the writer with the other checks, and what is still there
when the deck is finished is put right from the table or taken out.

    src = sources(facts, brief, user_words)
    problems(slides, src) -> [Problem]          # nothing is changed
    gate(slides, src, doubted) -> report        # slides are edited in place
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from itertools import combinations, takewhile

from . import data_claims as D
from . import follows as FO
from .graded import right_grades

_AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩٫٬", "0123456789.,")
_SCALE = {"million": 1e6, "mn": 1e6, "m": 1e6, "مليون": 1e6, "ملايين": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9, "مليار": 1e9,
          "thousand": 1e3, "k": 1e3, "ألف": 1e3}
_FIG = re.compile(r"(?i)(?<![A-Za-z0-9.,^])(\d[\d,]*(?:\.\d+)?)(\s*(?:%|٪|percent\b)|\s*(?:million|billion|thousand|مليون|ملايين|مليار|ألف)(?!\w)|(?:mn|bn|m|b|k)\b(?!²))?")
_DATE = re.compile(r"(?i)\b(?:(\d{1,2})\s+)?(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+((?:19|20)\d\d)\b")
_PERIOD = re.compile(r"(?i)\b(?:[QH][1-4])(?:\s*[’']?\s*(?:20)?\d\d)?\b|\b(?:first|second|third|fourth) (?:quarter|half)\b|(?:الربع|النصف)\s+(?:الأول|الثاني|الثالث|الرابع)")
_ABOUT = re.compile(r"(?i)(?:about|around|roughly|nearly|almost|approximately|over|more than|some|~|نحو|حوالي|قرابة|أكثر من|تقريبا)\s*(?:\w{1,4}\s*)?$")
SKIP = {"source", "sources", "prov", "id", "node", "archetype", "icon", "tags", "firm", "kind", "type", "unit", "format", "category", "from", "to",
        "layout", "theme", "alternatives", "columns", "categories", "highlight_categories", "series", "chart", "table", "rows", "criteria",
        "decimals", "size", "exhibit_unit", "exhibit", "image", "path", "url", "style", "role", "color", "fixed", "notes", "descriptors", "topic"}


@dataclass
class Problem:
    slide: int                                             # from 1
    path: list
    text: str
    why: str


@dataclass
class Sources:
    tables: list = field(default_factory=list)
    facts: list = field(default_factory=list)
    text: str = ""                                         # the user's words and files, lower case
    numbers: set = field(default_factory=set)              # every figure of them that is no cell of a table
    read: list = field(default_factory=list)               # the tables as follows.py reads them, and each added up by its groups
    kin: list = field(default_factory=list)                # the same, each table with its own groups
    given: str = ""                                        # the user's words, and what the files say outside their tables
    proved: dict = field(default_factory=dict)             # {(slide, line): workings.Verdict}: worked out on the table, and run
    words: str = ""                                        # what the tables say, lower case

    def __bool__(self) -> bool:
        return bool(self.tables)


# ---- what is known
def sources(facts: list[dict], files_text: str = "", user_words: str | None = None) -> Sources:
    tables = D.also_written([D.with_worked_out(t) for t in D.rows_of(facts) if len(t) <= D.MAX_ROWS], facts)
    rows = {tuple((k, v) for k, v in r.items()) for t in D.rows_of(facts) for r in t}
    said = [str(files_text or ""), str(user_words or "")]
    nums: set = set()
    for f in facts or []:
        if not isinstance(f, dict) or f.get("agent_asserted"):
            continue
        t = str(f.get("text") or "")
        if tuple((k.strip(), v.strip()) for k, v in D._PAIR.findall(t)) in rows:
            continue
        if not (f.get("agent_said") and user_words is not None):
            said.append(t)
        if not str(f.get("id") or "").startswith("W"):      # the worked-out columns are in the tables already
            nums |= {(v, u) for _, v, u, _ in figures(t)}
    nums |= {(v, u) for _, v, u, _ in figures(str(user_words or ""))}
    for t in tables:
        nums |= {(v, u) for c in t[0] for _, v, u, _ in figures(c)}
    told = [str(user_words or "")] + [str(f.get("text") or "") for f in facts or [] if isinstance(f, dict) and not f.get("agent_asserted") and not (f.get("agent_said") and user_words is not None)
                                      and not str(f.get("id") or "").startswith("W") and tuple((k.strip(), v.strip()) for k, v in D._PAIR.findall(str(f.get("text") or ""))) not in rows]
    told += [x for x in str(files_text or "").splitlines() if x.strip() and "|" not in x and len(re.findall(r"[,;\t]", x)) < max(1, len(tables[0][0]) - 1 if tables else 9)]
    kin = [[FO.table(t, D._label(t, list(t[0]))), *FO.by_group(t, D._label(t, list(t[0])))] for t in tables]
    return Sources(tables, list(facts or []), "\n".join(said).lower(), nums, [x for g in kin for x in g], kin,
                   words=" ".join(f"{k} {v}" for t in tables for r in t for k, v in r.items()).lower(), given="\n".join(dict.fromkeys(x.strip() for x in told if x.strip())))


def figures(text: str, tables: list | None = None) -> list[tuple[str, float, str, int]]:
    """(as written, value, "" or "%", where) of every figure of a line; names of rows, dates, markers and periods are no figures."""
    t = str(text or "").translate(_AR_DIGITS)
    for tab in tables or []:
        for r in tab:
            k = next(iter(r.values()), "")
            if re.search(r"\d", k):
                t = re.sub(rf"(?i)(?<![A-Za-z0-9]){re.escape(k)}(?![A-Za-z0-9])", lambda m: " " * len(m.group(0)), t)
    for pat in (_DATE, re.compile(r"(?i)\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b"), _PERIOD, re.compile(r"\^\w+"), re.compile(r"\b[A-Za-z]+-?\d[\w-]*")):
        t = pat.sub(lambda m: " " * len(m.group(0)), t)
    out = []
    for m in _FIG.finditer(t):
        raw, tail = m.group(1).rstrip(","), (m.group(2) or "").strip().lower()
        v = float(raw.replace(",", ""))
        pct = tail in ("%", "٪", "percent")
        out.append((raw, v if pct else v * _SCALE.get(tail, 1), "%" if pct else "", m.start()))
    return out


def _close(raw: str, v: float, x: float, about: bool = False) -> bool:
    """Is x what is written as raw? To the last digit shown: 5.57 million is never 5.6."""
    shown = float(raw.replace(",", ""))
    scale = v / shown if shown else 1
    d = len(raw.partition(".")[2])
    return abs(abs(x) - v) <= max(0.5 * 10 ** -d * scale * 1.0001, 0.03 * v if about else 0)


def _cols(t: list[dict]) -> dict[str, list]:
    out, label = {}, D._label(t, list(t[0]))[:1]
    for c in t[0]:
        if c in label:
            continue
        vals = [D._num(r.get(c, "")) for r in t]
        if c != D.ALIAS and sum(v is not None for v in vals) >= max(3, 0.7 * len(t)):
            out[c] = vals
    return out


def _groups(t: list[dict]) -> list[list[int]]:
    """The groups of a table: the rows with the same status, area or type, and the first and last ones of its score."""
    label, out = D._label(t, list(t[0])), []
    for c in t[0]:
        if c in label or c == D.ALIAS or c in _cols(t):
            continue
        by: dict = {}
        for i, r in enumerate(t):
            by.setdefault(r.get(c, ""), []).append(i)
        if 1 < len(by) <= max(8, len(t) // 2):
            out += list(by.values())
        dates = {}
        for i, r in enumerate(t):
            y = re.search(r"(?:19|20)\d\d", r.get(c, ""))
            if y:
                dates.setdefault(y.group(), []).append(i)
        out += list(dates.values())
    return out


def _tops(t: list[dict]) -> dict[int, list[int]]:
    at = {id(r): i for i, r in enumerate(t)}
    return {n: [at[id(r)] for r in best] for n in range(2, min(11, len(t))) if (best := D._best(t, n))}


def _sums(vals: list, idx: list[int]) -> list[float]:
    got = [vals[i] for i in idx if vals[i] is not None]
    return [sum(got), sum(got) / len(got), min(got), max(got), max(got) - min(got)] if got else []


def _borne_out(t: list[dict], said: list[int], near: list[int], count: int | None, parts: list | None = None,
               compares: bool = True) -> tuple[set, set]:
    """(values, percentages) that follow from the table for a line that speaks of the rows `said` (or, naming none, of those
    beside it). A line that names its rows, or says "the top six", has the sums of those and of the whole table, no others."""
    cols, plain, pct = _cols(t), set(), set()
    every, tops = list(range(len(t))), _tops(t)
    mine = [x for i, x in enumerate([said, *(parts or [])]) if len(x) > 1]
    if count and count in tops:
        mine.append(tops[count])
    sets = mine or [near] * bool(near) + _groups(t) + list(tops.values())
    groups = _groups(t)
    plain |= {float(len(s)) for s in [*sets, *groups, every]}
    for c, vals in cols.items():
        counted = not D._NOT_COUNTED.search(c)              # a sum of scores says nothing, nor does a share of one
        k0 = 0 if counted else 1
        whole = _sums(vals, every)
        plain |= set(whole[k0:])
        rows = said or near or every
        cells = [vals[i] for i in rows if vals[i] is not None]
        plain |= set(cells)
        means = [_sums(vals, s) for s in sets]
        for s in means:
            plain |= set(s[k0:])
        gm = [_sums(vals, g)[:2] for g in groups]
        for g in gm:
            plain |= set(g[1:])
        wide = [vals[i] for i in sorted({*said, *near}) if vals[i] is not None]
        pairs = list(combinations(wide[:14], 2)) + (
            [] if said or mine or not compares else [p for k in (0, 1)[k0:] for p in combinations([x[k] for x in gm if x], 2)][:2000]) + (
            [(m[1], g[1]) for m in means for g in gm if m and g] if mine else [])
        for a, b in pairs:
            plain.add(abs(a - b))
            pct |= {abs(a - b) / x * 100 for x in (a, b) if x}
        total = whole[0] if whole and counted else 0
        if total:
            pct |= {x / total * 100 for x in cells} | {s[0] / total * 100 for s in means if s} | {g[0] / total * 100 for g in gm if g}
        if D._NOT_COUNTED.search(c) or not any(w.is_integer() for w in cells):
            pct |= set(cells)
    big = {c: v for c, v in cols.items() if not D._NOT_COUNTED.search(c) and not c.startswith("that total") and (not D._RATE.match(c) or " in total (" in c)}
    for a, b in combinations(big, 2):                       # one column for each unit of another: riyals a home, homes a square metre
        for s in ([[i] for i in (said or near)] + sets)[:40]:
            x, y = sum(big[a][i] or 0 for i in s), sum(big[b][i] or 0 for i in s)
            if x and y:
                plain |= {x / y, y / x}
    n = len(t)
    pct |= {len(s) / n * 100 for s in [*sets, *groups]}
    return plain, pct


# ---- what a line says
_HIGH = r"\b(?:highest|largest|biggest|most expensive|dearest|costliest|top[- ]scoring)\b|(?<!\w)[وفبال]{0,3}(?:أعلى|أكبر|أغلى|الأعلى|الأكبر|الأغلى)(?!\w)"
_LOW = r"\b(?:lowest|smallest|cheapest|least expensive)\b|(?<!\w)[وفبال]{0,3}(?:أدنى|أقل|أصغر|أرخص|الأدنى|الأقل|الأصغر|الأرخص)(?!\w)"
_BESTS = r"\b(?:best)\b|(?<!\w)[وفبال]{0,3}(?:أفضل|الأفضل)(?!\w)"
_EXTREME = re.compile(f"(?i)(?P<high>{_HIGH})|(?P<low>{_LOW})|(?P<best>{_BESTS})")
# "the lowest of the three", "less than", "among the recommended five": a smaller field than the table, or no superlative at all
_FIELD = re.compile(r"(?i)\bthan\b|\b(?:of|among|within|in|out of) (?:the |these |those |all )?(?!list|table|file|portfolio|14\b)[\w-]+|(?<!\w)من\s|(?<!\w)(?:بين|ضمن)\s|(?<!\w)في (?!القائمة|الملف|الجدول)")
_ALL = re.compile(r"(?i)\bof all\b(?=\W*$)|\b(?:of|on|in) (?:the |all )?(?:list|table|file|portfolio|shortlist)\b|في (?:القائمة|الملف|الجدول)")
_VISIT = re.compile(r"(?i)(?<!\w)(?:visit(?:ing)?|first visit|inspect)\b(?! (?:reports?|notes?|results?|findings?))|(?<!\w)[وف]?(?:زوروا|زيارة|بزيارة|موعد الزيارة|الزيارة الأولى)(?!\w)")
_HOLD = re.compile(r"(?i)^\W*(?:(?:keep|put)\s+.{0,40}\bon hold\b|hold|pause|stop|drop|reject)\b|(?<!\w)[وف]?(?:أوقفوا|أوقف|نوقف|إيقاف|وقف|نستبعد|استبعدوا|ارفضوا)(?!\w)")
_AGAIN = re.compile(r"(?i)\brenegotiat\w+|(?<!\w)[وف]?(?:أعيدوا|أعد|نعيد|إعادة|بإعادة) التفاوض(?!\w)")
_DONE = (
    (_VISIT, re.compile(r"(?i)^(?:visited|in talks|under negotiation|negotiating|(?:lease |contract )?(?:agreed|signed)|open(?:ed)?|تمت الزيارة|متفق عليه)$"), "a visit, and the table has it as"),
    (re.compile(r"(?i)\bneeds? (?:a |its )?(?:lease|contract)\b"), re.compile(r"(?i)^(?:lease|contract) (?:agreed|signed)$"), "a lease still to come, and the table has it as"),
    (re.compile(r"(?i)^\W*(?:pay|chase)\b"), re.compile(r"(?i)^paid$"), "a payment, and the table has it as"),
    (re.compile(r"(?i)^\W*(?:complete|finish|close)\b"), re.compile(r"(?i)^(?:completed?|finished|closed|done)$"), "something to finish, and the table has it as"),
)
# What a table cannot say by itself. Each is fine when the user's words or files speak of it, and invented when they do not.
_OUTSIDE = (
    ("a price about to change", re.compile(r"(?i)\b(?:before|until|as|when|ahead of)\b.{0,24}\b(?:rents?|prices?|costs?|rates?)\b.{0,24}\b(?:rise|rises|go up|increase|climb)|"
                                           r"\b(?:rents?|prices?|costs?)\s+(?:is|are|will|keeps?|continues?)\b.{0,20}\b(?:ris\w+|climb\w*|increas\w+|go(?:ing)? up)|(?:قبل|مع|بسبب)\s+(?:ارتفاع|زيادة|صعود)\s+(?:ال)?(?:إيجار|أسعار|تكلف|تكاليف)"),
     re.compile(r"(?i)\brising\b|\bincreas|\bgo(?:ing)? up\b|\binflation|ارتفاع|زيادة|تضخم")),
    ("a committee", re.compile(r"(?i)\b(?:executive|steering|investment|audit|risk) committee\b|(?<!\w)[ولب]*(?:ال)?لجنة(?!\w)"), re.compile(r"(?i)committee|لجن")),
    ("a scoring model", re.compile(r"(?i)\b(?:scoring|evaluation|weighted) model\b|نموذج (?:ال)?(?:تقييم|درجات|احتساب)"), re.compile(r"(?i)\bmodel\b|نموذج")),
    ("a threshold nobody set", re.compile(r"(?i)\b(?:confirmation|approval|pass|cut-?off|minimum) (?:threshold|mark|score|line)\b|حد (?:التثبيت|القبول|الاعتماد|النجاح)"),
     re.compile(r"(?i)threshold|cut-?off|pass mark|minimum|الحد|حد ")),
    ("a signing date", re.compile(r"(?i)\bsign(?:ed|ing|s)?\b.{0,24}\b(?:in|during|by|before)\s+(?:\w+\s+)?20\d\d|(?<!\w)[وف]?(?:توق[يّ]?ع|تُوق[ّ]?ع|يوقع|توقيعها|التوقيع)(?!\w).{0,24}20\d\d"),
     re.compile(r"(?i)\bsign(?:ed|ing|s|ature)?\b|توقيع|توقّع")),
    ("a study or a market figure", re.compile(r"(?i)\b(?:studies|research|surveys?|experts?|analysts?) (?:show|say|suggest|find|agree|confirm)s?\b|\b(?:industry|market|sector) (?:average|benchmark|norm)\b|"
                                              r"(?:متوسط|معدل) (?:السوق|القطاع)|(?:الدراسات|الأبحاث|الخبراء) "), re.compile(r"(?i)study|studies|survey|benchmark|market|industry|دراس|السوق|القطاع")),
    ("competitors", re.compile(r"(?i)\bcompetitors?\b|\brivals?\b|(?<!\w)[وف]?(?:ال)?منافس"), re.compile(r"(?i)compet|rival|منافس")),
    ("demand or customers", re.compile(r"(?i)\b(?:growing|rising|strong|falling) demand\b|\bcustomers? (?:want|prefer|expect|say)s?\b|(?:الطلب|طلب) (?:المتزايد|متزايد|المرتفع|القوي)"),
     re.compile(r"(?i)demand|customer|الطلب|عملاء|زبائن")),
    ("a review on a date", re.compile(r"(?i)\breview\b.{0,14}20\d\d|20\d\d\b.{0,20}\breviews?\b|(?<!\w)[وف]?(?:ال)?مراجعة(?!\w).{0,14}20\d\d"), re.compile(r"(?i)\breview|مراجعة")),
    ("an approved budget", re.compile(r"(?i)\b(?:approved|agreed|allocated) budget\b|الميزانية (?:المعتمدة|المقررة)"), re.compile(r"(?i)budget|ميزاني")),
)
_DEALS = r"(?:leases?|contracts?|deals?|agreements?)"
_SIGNED = re.compile(rf"(?i)\bsigned(?P<a>\*{{0,2}}\s+\*{{0,2}}{_DEALS})\b|\b(?P<b>{_DEALS}\b[^.;,]{{0,24}}?\b(?:is|are|was|were|been|now|already)\s+(?:now\s+|already\s+)?)signed\b")
_TO_COME = re.compile(r"(?i)\b(?:before|until|once|when|after|if|not|no|yet|unless|to be|nor)\b[^.;]{0,40}$")


def _signed(text: str) -> re.Match | None:
    """A lease told as signed already, not one that waits for its signature."""
    return next((m for m in _SIGNED.finditer(text) if not _TO_COME.search(text[:m.end()].rsplit("signed", 1)[0])), None)


def _not_signed(src: Sources) -> str:
    """How the table calls it when nothing says that a lease or contract is signed: "agreed", or "" when that is not known."""
    cells = [str(v) for t in src.tables for r in t for v in r.values()]
    if any(re.search(r"(?i)\bsigned\b", v) and not _TO_COME.search(re.split(r"(?i)\bsigned", v)[0]) for v in cells) or any(_signed(x) for x in src.given.splitlines()):
        return ""
    return "agreed" if any(re.search(r"(?i)\bagreed\b", v) for v in cells) else ""


def right_signed(slides: list[dict], src: Sources) -> list[dict]:
    """"Signed leases" where the file has "Lease agreed": the file's word."""
    word, edits = _not_signed(src), []
    if not word:
        return edits

    def fixed(n, x):
        new = x
        while m := _signed(new):
            new = new[:m.start()] + (("Agreed" if m.group(0)[0] == "S" else word) + m.group("a") if m.group("a") else m.group("b") + word) + new[m.end():]
        if new != x:
            edits.append({"id": f"s{n}", "old": x, "new": new, "issue": "the table says agreed, and nothing says signed"})
        return new

    def go(n, x):
        for k, v in list(x.items() if isinstance(x, dict) else enumerate(x)):
            if isinstance(v, str) and not str(k).startswith("_") and k not in ("type", "archetype", "path", "url"):
                x[k] = fixed(n, v)
            elif isinstance(v, (dict, list)) and not str(k).startswith("_"):
                go(n, v)
    for i, s in enumerate(slides, 1):
        if isinstance(s, dict) and not s.get("fixed"):
            go(i, s)
    return edits


_DAY = re.compile(rf"(?i)\b\d{{1,2}}\s+(?:{FO.MONTH})\b(?!\s+(?:19|20)\d\d)")


def _told_days(text: str, src: Sources) -> str:
    """The line without a day the files' own words give for something else ("the landlord waits until 31 January"): it is no date of a
    column, unless the line speaks of that column."""
    dated = {w[:4].lower() for t in src.tables for c in t[0] if sum(D._date(r.get(c, "")) is not None for r in t) >= 0.5 * len(t) for w in re.findall(r"[A-Za-z]{4,}", c)}
    if any(w[:4].lower() in dated for w in re.findall(r"[A-Za-z]{4,}", text)):
        return text
    return _DAY.sub(lambda m: "that day" if m.group(0).lower() in src.given.lower() else m.group(0), text)


_PARTIAL = re.compile(r"(?i)\bpartial (?:data|information)|\bincomplete\b|بيانات (?:جزئية|ناقصة|غير مكتملة)")
_NONE_BEFORE = re.compile(r"(?i)\b(?:none|no \w+)\b[^.;]{0,30}\b(before|after)\s+$|(?<!\w)لا\s[^.؛]{0,40}(قبل|بعد)\s+$")


_COMPARES = re.compile(r"(?i)\b(?:than|versus|vs|against|more|less|fewer|above|below|higher|lower|cheaper|dearer|gap|difference|ahead|behind|beats?|between|over|apart|"
                       r"\w+er)\b|أقل|أكثر|أعلى|أدنى|أرخص|أغلى|فرق|الفارق|بفارق|مقابل|يتفوق|تتفوق|بين|مقارنة")
_SUMMED = re.compile(r"(?i)\b(?:total|sum of(?: the)?|combined|summed) (?:scores?|points|ratings?)\b|(?:مجموع|إجمالي) (?:الدرجات|درجات|التقييمات)")
_LIMIT = re.compile(r"(?i)(?:\bcap(?:ped)?|\bceiling|\blimit|\bmaximum|\bat most|\bno more than|\bup to|سقف|بسقف|السقف|حد أقصى)\W*(?:\w+\W+){0,2}$")


def _said(text: str, t: list[dict]) -> list[int]:
    got = D._named(text, t, D._label(t, list(t[0])))
    return [i for i, r in enumerate(t) if any(r is g for g in got)]


_PRICE = re.compile(r"(?i)rent|price|cost|fee|rate\b|إيجار|سعر|تكلف")
_WORDS = (("إيجار", r"rent"), ("درج", r"score|rating"), ("تقييم", r"score|rating"), ("مساح", r"met|area|size"), ("منزل|منازل|أسر", r"homes|household"), ("سعر", r"price"),
          ("تكلف", r"cost"), ("إيراد|مبيعات", r"revenue|sales"), ("ربح|أرباح", r"profit"), ("عميل|عملاء", r"customer"))


def _column(mark: str, after: str, cols: list[str]) -> str:
    """The column a superlative speaks of when no figure stands by it: "the cheapest", "the highest rent", "أعلى إيجار"."""
    if re.search(r"(?i)cheap|expensive|dear|costl|أرخص|أغلى", mark):
        return next((c for c in cols if _PRICE.search(c) and " in total (" not in c and not c.startswith("that total")), "")
    near = re.split(r"(?i)[.,;،؛:]|\b(?:and|with|but|while|where|whose)\b", after[:28])[0].lower()
    if re.search(r"(?i)\bper\b|/|لكل", near):
        return ""
    for c in cols:
        if any(re.search(rf"\b{re.escape(w)}", near) for w in re.findall(r"[a-z]{4,}", c.lower().split(" per ")[0])) or \
                any(re.search(ar, near) and re.search(en, c, re.I) for ar, en in _WORDS):
            return c
    return ""


def _extremes(text: str, t: list[dict], said: list[int], count: int | None) -> str:
    """ "870, the lowest rent" of a list that holds 650; "WR-01 (38) and SR-01 (29) are the best" where SR-02 is 31."""
    figs, cols = figures(text, [t]), _cols(t)
    marks = list(_EXTREME.finditer(text))
    for j, m in enumerate(marks):
        rest = text[m.end():m.end() + 40]
        stop = marks[j + 1].start() if j + 1 < len(marks) else len(text)
        field_ = _FIELD.search(rest)
        if (field_ and not _ALL.search(rest)) or count or D._NOT_IN.search(text[:m.start()]) or re.search(r"(?i)(?:\bor|\bat|(?<!\w)أو)\s+$", text[:m.start()]) or \
                re.match(rf"\s*(?:ال)?(?:{'|'.join(D._COUNT)})(?!\w)", rest):
            continue
        if re.search(r"[؀-ۿ]", m.group(0)) and not re.search(r"ال(?:أ|ا)", m.group(0)) and not re.match(r"\s+(?!و|من\s|في\s|ب|مقابل|لكن|مما|كما)[^\W\d]", rest):
            continue                                        # "كثافة أقل" is "less", "أقل كثافة" the least
        k = len(said)
        if m.group("best") or k > 1:                        # said of several rows: they must be the first or the last ones
            if k < 2:
                continue
            for c, vals in cols.items():
                mine = [vals[i] for i in said]
                if None in mine or not all(any(_close(r, v, x) for r, v, u, _ in figs if not u) for x in mine):
                    continue
                order = sorted(v for v in vals if v is not None)
                ends = [order[:k], order[-k:]] if m.group("best") else [order[-k:]] if m.group("high") else [order[:k]]
                if sorted(mine) not in ends:
                    return f"these are not the {m.group(0).strip()} ones by {c}: the table has {', '.join(f'{x:,g}' for x in (ends[0]))}"
                break
            continue
        after = [f for f in figs if m.end() <= f[3] < min(stop, m.end() + 45) and not f[2]]
        before = [f for f in figs if m.start() - 25 <= f[3] < m.start() and not f[2]]
        if not after and not before and k == 1 and (c := _column(m.group(0), text[m.end():stop], list(cols))):
            mine, ends = cols[c][said[0]], [x for x in cols[c] if x is not None]
            true = max(ends) if m.group("high") else min(ends)
            if mine is not None and mine != true:
                return f"{next(iter(t[said[0]].values()))} is not the {m.group(0).strip()} by {c}: {mine:,g}, and the table has {true:,g}"
            continue
        for raw, v, _, _ in (after or before[-1:])[:1]:
            for c, vals in cols.items():
                own = [vals[i] for i in said] if said else [x for x in vals]
                if any(x is not None and _close(raw, v, x) for x in own):
                    ends = [x for x in vals if x is not None]
                    true = max(ends) if m.group("high") else min(ends)
                    if not _close(raw, v, true):
                        return f"{raw} is not the {m.group(0).strip()} {c}: the table has {true:,g}"
                    break
    return ""


_OPENS = re.compile(r"(?i)\b(?:opens?|opening|starts?|due|comes?) (last|latest|first|earliest)\b|\b(last|first) to (?:open|start)\b|(?:آخر|أول) (?:موقع|موعد|المواقع)")


def _in_time(text: str, t: list[dict], said: list[int]) -> str:
    m = _OPENS.search(text)
    if not m or len(said) != 1 or _FIELD.search(text[m.end():m.end() + 30]) and not _ALL.search(text[m.end():m.end() + 40]):
        return ""
    for c in t[0]:
        got = [(D._date(r.get(c, "")) or ((int(r[c]), 13, 0) if re.fullmatch(r"20\d\d", r.get(c, "")) else None)) for r in t]
        if sum(d is not None for d in got) >= 0.7 * len(t) and got[said[0]]:
            late = bool(re.search(r"(?i)last|latest|آخر", m.group(0)))
            true = (max if late else min)(d for d in got if d)
            return "" if got[said[0]] == true else f"{next(iter(t[said[0]].values()))} is not the {'last' if late else 'first'} by {c}"
    return ""


def _wrong_row(text: str, t: list[dict], said: list[int]) -> str:
    """ "NR-01 81 and NR-03 88": each has the other's figure. Read only where every name comes before its figure."""
    label = D._label(t, list(t[0]))
    spots = sorted((m.start(), m.end(), i) for i in said for c in label[:1] for m in re.finditer(rf"(?i)(?<![A-Za-z0-9]){re.escape(t[i][c])}(?![A-Za-z0-9])", text))
    figs, cols = [f for f in figures(text, [t]) if not f[2]], _cols(t)
    if len(spots) < 2 or not figs or figs[0][3] < spots[0][0] or \
            not all(any(a[1] <= f[3] < b for f in figs) for a, b in zip(spots, [x[0] for x in spots[1:]] + [len(text)])):
        return ""
    for (_, e, i), nxt in zip(spots, [*spots[1:], (len(text), 0, -1)]):
        f = next((f for f in figs if e <= f[3] < min(nxt[0], e + 30)), None)
        if not f or f[1] < 10:
            continue
        for c, vals in cols.items():
            others = [j for j in said if j != i and vals[j] is not None and _close(f[0], f[1], vals[j])]
            if others and not any(v[i] is not None and _close(f[0], f[1], v[i]) for v in cols.values()):
                return f"{f[0]} is {t[others[0]][label[0]]}'s {c}, not {t[i][label[0]]}'s"
    return ""


def _no_earlier(text: str, t: list[dict]) -> str:
    for m in _DATE.finditer(text):
        w = _NONE_BEFORE.search(text[:m.start()])
        if not w:
            continue
        side, at = (w.group(1) or w.group(2)).lower(), D._date(m.group(0))
        for c in t[0]:
            for r in t:
                d = D._date(r.get(c, ""))
                if d and at and (d < at if side in ("before", "قبل") else d > at) and not _said(text, t):
                    return f"{next(iter(r.values()))} has {c} {r[c]}"
    return ""


def line_problem(text: str, src: Sources, near: list[list[int]] | None = None) -> str:
    """Why a line cannot stay as it is, or ""."""
    flat = text.replace("**", "").translate(_AR_DIGITS)
    for what, says, told in _OUTSIDE:
        if says.search(flat) and not told.search(src.text):
            return f"{what}: neither the table nor the request speaks of it"
    if flat.count("=") >= 3:                                # the key of a scale, not a statement
        return ""
    count = D.top_count(flat)
    if D.false_rank(flat, src.tables):
        return "the row is among the first ones of the table"
    if D.false_gap(flat, src.tables):
        return "the table has this data"
    if "[GAP" in flat and any(all(t[i].values()) for t in src.tables for i in _said(flat, t)):
        return "the table has this data"
    if why := FO.unheard(flat, src.text + " " + src.words, src.read):
        return why
    if not re.search(r"[؀-ۿ]", flat) and src.read:            # the tables that hold the names of the line judge it: all of them say it is false, or it stays
        fam = [[(FO.speaks_of(flat, t), t) for t in g] for g in src.kin]
        most = max(max(n for n, _ in g) for g in fam)
        dayless = _told_days(flat, src)
        whys = [next((w for n, t in g if (not t.of_groups or n == 2) and (w := FO.wrong(dayless, t, _near_of(t, near, src)))), "") for g in fam if max(n for n, _ in g) == most]
        if whys and all(whys):
            return whys[0]
    borne: list[tuple[set, set]] = []
    spans: list = []
    for k, t in enumerate(src.tables):
        said = _said(flat, t)
        if (_PARTIAL.search(flat) and not any(not r.get(c) for r in t for c in r)):
            return "nothing is missing: every cell of the table has a value"
        for asks, done, what in _DONE:
            if asks.search(flat):
                rows = said or ((near or [[]])[k] if near and len(near[k]) == 1 and len(flat.split()) <= 14 else [])
                for i in rows:
                    st = next((v for v in t[i].values() if done.match(str(v).strip())), "")
                    if st:
                        return f"{next(iter(t[i].values()))} is told to get {what} \"{st}\""
        for check in (_extremes(flat, t, said, count), _wrong_row(flat, t, said), _no_earlier(flat, t), _in_time(flat, t, said)):
            if check:
                return check
        if _SUMMED.search(flat) and any(D._RANKS.search(c) for c in t[0]):
            return "scores are not added up: their total says nothing"
        beside_ = (near or [[]] * len(src.tables))[k]
        parts = [own for a, b in _spans(flat) if len(own := _said(flat[a:b], t)) > 1 and own != said]
        borne.append(_borne_out(t, said, beside_, count, parts, bool(_COMPARES.search(flat))))
        spans.append([(a, b, None if (own := _said(flat[a:b], t)) or not said else _borne_out(t, [], sorted({*said, *beside_}), count, None, bool(_COMPARES.search(flat)))) for a, b in _spans(flat)])
    if not re.search(r"(?i)\b[qh][1-4]\b|الربع|النصف|quarter", src.text) and (m := _PERIOD.search(flat)) and not any(FO.spans_of_time(flat, t) for t in src.read) and \
            not (FO.asks(flat) and not re.search(r"\d{4}", m.group(0))):
        return f"{m.group(0)}: no such period in the table or the request"
    have = {m.group(0).lower() for m in _DATE.finditer(src.text)} | {str(v).lower() for t in src.tables for r in t for v in r.values() if D._date(v)}
    for m in _DATE.finditer(flat):
        if D._date(m.group(0)) not in {D._date(x) for x in have}:
            return f"{m.group(0)}: no such date in the table or the request"
    lit = [t for t in src.read if FO.speaks_of(flat, t) == 2 or not t.of_groups]
    lit = lit if any(FO.speaks_of(flat, t) == 2 or FO.groups(flat, t) for t in lit) else src.read
    figs, good = figures(flat, src.tables), []
    left = []
    for raw, v, u, at in figs:
        about = bool(_ABOUT.search(flat[:at]))
        side = re.search(r"(?i)\b(?:(over|more than|above|exceed\w*|at least|well over)|(under|less than|fewer than|below|almost|nearly|just under))\s+(?:USD |EUR |AED |SAR |GBP |[$€£])?$", flat[:at])
        if u != "%" and v < 10 and "." not in raw or re.fullmatch(r"(?:19|20)\d\d", raw) and _year_known(raw, src):
            continue
        ok = any(fu == u and _close(raw, v, fv, about) for fv, fu in src.numbers) or bool(re.search(r"[؀-ۿ]", flat)) and \
            any(_close(raw, v, x, about) for plain, pct in [*borne, *(b for sp in spans for a, e, b in sp if b and a <= at < e)] for x in (pct if u == "%" else plain))
        if not ok and u != "%" and _LIMIT.search(flat[:at]):  # a cap set at what another row pays: the user's own figure, in a proposal
            ok = any(x is not None and _close(raw, v, x) for t in src.tables for vals in _cols(t).values() for x in vals)
        ok = ok or any(FO.bears(flat, at, lambda x, raw=raw, v=v, about=about, side=side: _close(raw, v, x, about and not side) or bool(side and v) and (1 <= abs(x) / v <= 1.2 if side.group(1) else 0.85 <= abs(x) / v <= 1), u, t, _near_of(t, near, src)) for t in lit)
        if not ok:
            ok = _proposed(flat, at, src.read) or any(FO.bounded(flat, at, t) for t in lit)
        (good if ok else left).append((raw, v, u))
    sums_ = re.search(r"(?i)\b(?:less|minus|plus|times|divided|difference|gap|points|equals|makes|leaves|or|i\.e\.)\b|[=+×]|\d \(|[؀-ۿ]", flat)
    for raw, v, u in left:                                  # worked out in the line itself: "85 less 79.7 is 5.3"
        ops = [x for (_, a, _), (_, b, _) in combinations(good, 2) for x in (a - b, a + b, a * b, *((a / b, b / a) if u != "%" else (a / b * 100, b / a * 100, abs(a - b) / b * 100, abs(a - b) / a * 100))) if b and a]
        if not sums_ or not any(_close(raw, v, x) for x in ops):
            who = ", ".join(next(iter(src.tables[0][i].values())) for i in _said(flat, src.tables[0])[:6])
            return f"{raw}{u} is not in the table or the request, nor worked out from them" + (f" for {who}" if who else "")
    return ""


_GOAL = re.compile(r"(?i)\b(?:the|our|this|its|their|these)\s+(?:USD|EUR|AED|SAR|GBP|[$€£])?\s*$")


def _near_of(t, near, src) -> list[int]:
    k = next((k for k, x in enumerate(src.tables) if x is t.rows), None)
    return near[k] if near and k is not None else []


def _proposed(text: str, at: int, tabs: list = ()) -> bool:
    """A figure of a proposal ("cap the rent at EUR 95", "target 60%") is what is asked for, not a fact; "cut the 500k overspend" states one."""
    asks = FO.asks(text) and all(FO.asks(text, t) for t in tabs) or re.search(r"(?i)\b(?:should|could|must|aim(?:ing)? (?:to|for)|target(?:ing)?|we (?:propose|recommend|suggest)|goal)\b", text[:at])
    return bool(asks) and not _GOAL.search(text[:at])


def _spans(text: str) -> list[tuple[int, int]]:
    """The parts of a line between its commas: "negotiate ER-02, and refuse 1,420" says nothing of ER-02's rent."""
    cut = [0, *(m.end() for m in re.finditer(r"[،؛;:]\s|,\s", text)), len(text)]
    return list(zip(cut, cut[1:]))


def _year_known(raw: str, src: Sources) -> bool:
    import time
    y = int(raw)
    return raw in src.text or any(raw in str(v) for t in src.tables for r in t for v in r.values()) or abs(y - time.localtime().tm_year) <= 1


# ---- where the lines stand
SENTENCE = re.compile(r"(?<=[.!?؟])\s+")


def _walk(obj, path, out):
    if isinstance(obj, dict):
        v, lab = obj.get("value"), next((obj[k] for k in ("label", "text", "name") if isinstance(obj.get(k), str)), "")
        tile = isinstance(v, (str, int, float)) and not isinstance(v, bool) and lab and re.search(r"\d", str(v))
        if tile:
            out.append((path, f"{v} {lab}"))
        for k, x in obj.items():
            if k in SKIP or str(k).startswith("_") or tile and k in ("value", "label"):
                continue
            if isinstance(x, str) and x.strip():
                out.append((path + [k], x))
            elif isinstance(x, (dict, list)):
                _walk(x, path + [k], out)
        c = obj.get("chart") if isinstance(obj.get("chart"), dict) else None
        for k in ("callout", "note", "subtitle") if c else ():
            x = c.get(k)
            if isinstance(x, dict) and isinstance(x.get("text"), str):
                out.append((path + ["chart", k, "text"], x["text"]))
            elif isinstance(x, str) and x.strip():
                out.append((path + ["chart", k], x))
    elif isinstance(obj, list):
        for i, x in enumerate(obj):
            if isinstance(x, str) and x.strip():
                out.append((path + [i], x))
            else:
                _walk(x, path + [i], out)


def lines(slides: list[dict]) -> list[tuple[list, str]]:
    out: list = []
    for i, s in enumerate(slides):
        if isinstance(s, dict) and s.get("archetype") not in ("cover", "section_divider", "agenda", "appendix_divider", "end") and not s.get("fixed"):
            _walk(s, [i], out)
    return out


def _nearby(path: list, found: list, t: list[dict]) -> list[int]:
    """The rows spoken of beside a line that names none: in its own block, else on its slide."""
    for depth in range(len(path) - 1, 0, -1):
        got = sorted({i for p, x in found if p[:depth] == path[:depth] for i in _said(x, t)})
        if got:
            return got
    return []


def _stale(text: str, n: int, stale: set, src: Sources) -> bool:
    return bool(stale) and any((n, v) in stale for _, v, u, _ in figures(text, src.tables) if not u)


def problems(slides: list[dict], src: Sources, doubted: set[str] | None = None, stale: set = frozenset()) -> list[Problem]:
    if not src and not doubted:
        return []
    found = lines(slides)
    out = []
    for p, text in found:
        ran = src.proved.get((p[0] + 1, text))
        sure = ran is not None and ran.says == "true"
        why = "" if sure or not src else ran.why if ran is not None and ran.says == "false" else line_problem(text, src, [_nearby(p, found, t) for t in src.tables])
        if not why and not sure and text.strip() in (doubted or ()):
            why = "the readers could not agree that it is true"
        if not why and _stale(text, p[0] + 1, stale, src):
            why = "true only of the chart as it stood before it was put right"
        if why:
            out.append(Problem(p[0] + 1, p, text, why))
    if src:
        out += _at_odds(found, src, {tuple(x.path) for x in out})
    return out


def _at_odds(found: list, src: Sources, gone: set) -> list[Problem]:
    """Two lines of one deck that ask for different things: a visit and a stop for one site, or a new negotiation that names NR-04 in the
    heading and NR-05 in the plan."""
    out = []
    t = src.tables[0]
    def rows_after(x, m):                                   # what the verb asks it of, not every row of the line
        return _said(x[m.end():m.end() + 60], t)
    asks = {name: [(p, x, rows_after(x.replace("**", ""), m)) for p, x in found if tuple(p) not in gone and (m := pat.search(x.replace("**", "")))]
            for name, pat in (("visit", _VISIT), ("hold", _HOLD), ("again", _AGAIN))}
    status = lambda i: " ".join(str(v) for v in t[i].values()).lower()                     # noqa: E731
    for p, x, rows in asks["visit"]:
        for p2, x2, rows2 in asks["hold"]:
            both = set(rows) & set(rows2)
            if both and p != p2:
                i = sorted(both)[0]
                loser = (p, x) if "hold" in status(i) else (p2, x2)
                if not any(q.path == loser[0] for q in out):
                    out.append(Problem(loser[0][0] + 1, loser[0], loser[1], f"the deck asks both to visit and to stop {next(iter(t[i].values()))}"))
    again = [(p, x, set(r)) for p, x, r in asks["again"] if r]
    for p, x, r in again:
        rest = [o for q, _, o in again if q != p]
        if len(rest) > 1 and not any(r & o for o in rest) and set.intersection(*rest):
            who = next(iter(t[sorted(set.intersection(*rest))[0]].values()))
            out.append(Problem(p[0] + 1, p, x, f"the rest of the deck asks to negotiate {who} again, not this one"))
    return out


# ---- the exhibits
def exhibits(slides: list[dict], src: Sources) -> list[Problem]:
    """A chart or table of the table's own rows, most of whose figures are one of its columns, and the ones that are not: a question with
    both values. It can be a slip, a scenario, a restated year or another unit, so nothing is written over. A figure that the person's
    words or another file give is right."""
    out: list = []
    given = {v for v, _u in src.numbers}

    def ask(n, path, rows, vals, whole):
        found = [(sum(r is not None for r in at), c, at, t) for t in src.tables for at in [rows(t)] if sum(r is not None for r in at) > 2 and (not whole or None not in at)
                 for c in [_which([v for v, r in zip(vals, at) if r is not None], [r for r in at if r is not None], t)] if c]
        odd = [[(i, r, c, true) for i, r in enumerate(at) if r is not None and vals[i] is not None and (true := D._num(r.get(c, ""))) is not None and not _same(vals[i], true)
                and not any(_same(vals[i], g) for g in given)] for _k, c, at, _t in found]
        for i, r, c, true in min(odd, key=len, default=[]):
            name = next(iter(r.values()))
            out.append(Problem(n, path, f"{name}: {vals[i]:,g}", f"the file has {true:,g} for {name} ({c})"))

    def fix(n, path, x):
        def at(t):
            key = D._label(t, list(t[0]))[0]
            by = {str(r[key]).lower(): r for r in t}
            return lambda s: by.get(str(s).strip().lower()) or next((r for k, r in by.items() if re.search(rf"(?<![A-Za-z0-9]){re.escape(k)}(?![A-Za-z0-9])", str(s).lower())), None)
        cats, grid = x.get("categories"), x.get("rows")
        for s in x["series"] if isinstance(cats, list) and isinstance(x.get("series"), list) else ():
            vals = s.get("values") if isinstance(s, dict) else None
            if isinstance(vals, list) and len(vals) == len(cats):
                ask(n, path, lambda t: list(map(at(t), cats)), [v if isinstance(v, (int, float)) else None for v in vals], True)
        if isinstance(grid, list) and len(grid) > 2 and all(isinstance(g, list) for g in grid):
            for j in range(1, min(map(len, grid))):
                ask(n, path, lambda t: [next((r for cell in g[:2] if isinstance(cell, (str, int)) and (r := at(t)(cell))), None) for g in grid],
                    [D._num(str(g[j]).replace("**", "")) for g in grid], False)

    def go(n, path, obj):
        if isinstance(obj, dict):
            fix(n, path, obj)
        for k, v in obj.items() if isinstance(obj, dict) else enumerate(obj):
            if isinstance(v, (dict, list)) and not str(k).startswith("_") and k != "alternatives":
                go(n, [*path, k], v)
    for i, s in enumerate(slides, 1):
        if isinstance(s, dict) and not s.get("fixed"):
            go(i, [i - 1], s)
    return out


def _same(a: float, b: float) -> bool:
    return abs(a - b) <= max(0.51 if float(a).is_integer() and not float(b).is_integer() else 0.06, 0.0005 * abs(b))


def _which(vals: list, rows: list[dict], t: list[dict]) -> str:
    """The column these figures are, when most of them are its cells."""
    best, name = 0, ""
    for c in _cols(t):
        hit = sum(isinstance(v, (int, float)) and (x := D._num(r.get(c, ""))) is not None and _same(v, x) for v, r in zip(vals, rows))
        if hit > best:
            best, name = hit, c
    return name if best >= max(2, 0.6 * len(vals)) and best >= 2 else ""


def right_tops(slides: list[dict], src: Sources) -> tuple[list[dict], set]:
    """A chart called "the five best" that is not the first five of its own column shows the first five. With it, the figures that were
    true of the chart as it stood (its lowest bar, the gap from first to last) and are not any more."""
    edits, stale = [], set()
    for n, s in enumerate(slides, 1):
        if s.get("fixed") or not any("the slide says these are the" in m for m in D.not_the_top([s], src.facts).get(1, [])):
            continue
        for x in [s.get("chart"), *(p.get("chart") for p in s.get("parts") or [] if isinstance(p, dict))]:
            if not isinstance(x, dict) or len(x.get("series") or []) != 1 or not x.get("categories"):
                continue
            vals, k = x["series"][0].get("values") or [], len(x["categories"])
            for t in src.tables:
                key = D._label(t, list(t[0]))[0]
                at = {r[key].lower(): r for r in t}
                rows = [at.get(str(c).strip().lower()) for c in x["categories"]]
                c = _which(vals, rows, t) if all(rows) else ""
                if not c or not all(isinstance(v, (int, float)) and _same(v, D._num(r.get(c, "")) or 0) for v, r in zip(vals, rows)):
                    continue                               # a figure that is not the table's is asked about (exhibits), not written over
                first = [r for _, r in D._ranked(t, c)]
                first = first[:k] if sum(vals) / k > sum(D._num(r[c]) for r in t) / len(t) else first[::-1][:k]
                old, x["categories"] = x["categories"], [r[key] for r in first]
                now = x["series"][0]["values"] = [D._num(r[c]) for r in first]
                spread = {max(vals) - min(vals)} - {max(now) - min(now)}
                stale |= {(n, v) for v in (set(vals) - set(now)) | spread}
                for w in ("descriptors", "deltas", "callout"):
                    x.pop(w, None)
                if isinstance(x.get("highlight_categories"), list):
                    x["highlight_categories"] = [h for h in x["highlight_categories"] if h in x["categories"]]
                edits.append({"id": f"s{n}", "old": ", ".join(map(str, old)), "new": ", ".join(x["categories"]), "issue": f"the first {k} by {c}"})
    return edits, stale


# ---- putting it right
_CLAUSE = re.compile(r"\s*[؛;]\s+|:\s+|\.\s+|,\s+(?:and|but|so|while|because)\s+|\s+(?:because|while|but)\s+|،\s+(?=و|لكن|بينما|لأن|أي)|\s+لأن\s+")


_HANGS = re.compile(r"(?i)(?:but|while|because|so|which|and|it|they|this|these)\b|(?:و)?(?:لكن|لكنه|لكنها|بل|بينما|لأن|لأنه|لأنها|هو|هي|هما|هم|وهو|وهي|وهما)(?!\w)")


def _true_line(t: list[dict], old: str, near: list[int]) -> str:
    """A sentence the table bears out, for the place of a title that cannot be empty."""
    c = next((c for c in t[0] if D._RANKS.search(c) and D._ranked(t, c)), None) or next(iter(_cols(t)), None)
    got = D._ranked(t, c) if c else None
    if not got:
        return ""
    key = D._label(t, list(t[0]))[0]
    name, v = got[0][1][key], got[0][1][c]
    if re.search(r"[؀-ۿ]", old):
        word = "الدرجة" if D._RANKS.search(c) else c
        return f"{name} الأعلى في {word} ({v}) من بين {len(t)}"
    return f"{name} has the highest {c[:1].lower() + c[1:]} of the {len(t)}: {v}"


def _shorter(text: str, src: Sources, near, n: int = 0, stale: set = frozenset()) -> str:
    """What is left of a line when the parts nothing bears out are cut."""
    head, sep, body = text.partition(" | ")
    if not sep:
        head, body = "", text
    if "[GAP" in text:
        return ""
    parts = [x.strip(" .") for x in _CLAUSE.split(body) if x and x.strip()]
    good = [x for x in parts if len(x.split()) >= 4 and not _HANGS.match(x) and not line_problem(x, src, near) and not _stale(x, n, stale, src)]
    if len(parts) < 2 or not good or len(good) == len(parts):
        return ""
    best = max(good, key=len)
    best = re.sub(r"^و(?=[^\W\d_]{3})", "", best)
    if best.count("**") % 2:
        best = best.replace("**", "")
    return (head + sep if sep else "") + best[:1].upper() + best[1:]


EARLIER = "an earlier version of this work: what it was drawn from counts, the deck itself is no source"
_FILE_HEAD = re.compile(r"(?m)^--- (.+?)(?: \([^()]*\))? ---[ \t]*$")
_NO_NAME = {"source", "sources", "data", "from", "with", "based", "analysis", "analyses", "file", "files", "table", "sheet", "rows", "page", "pages", "chart", "figure", "figures", "calculation",
            "calculations", "estimate", "estimates", "attached", "provided", "given", "user", "your", "accessed", "المصدر", "المصادر", "تحليل", "بيانات", "ملف", "الملف", "جدول", "الجدول", "بناء", "على"}


def _source_heard(piece: str, corpus: str) -> bool:
    """Is it named in the files, the request or a page that was read? Every word that names something, and two of them side by
    side: "company" and "accounts" somewhere in a long file are no "Company accounts"."""
    words = [w for w in re.findall(r"[^\W\d_]{3,}", piece.lower()) if w not in _NO_NAME]
    if not words:
        return True
    if not all(re.search(rf"(?<!\w){re.escape(w[:-1] if len(w) > 4 and w.endswith('s') else w)}", corpus) for w in words):
        return False
    return len(words) == 1 or any(re.search(rf"(?<!\w){re.escape(a)}(?:\W|_)+(?:(?:of|the|and|for|في|من)\W+)?{re.escape(b)}", corpus) for a, b in zip(words, words[1:]))


def _earlier(brief: str) -> tuple[str, dict]:
    """(the brief without the decks this app drew before, {the name of each: {slide number: what its source line names}})."""
    cut = re.split(r"(?m)^(--- .+? ---)[ \t]*$", brief)
    kept, old = cut[0], {}
    for head, body in zip(cut[1::2], cut[2::2]):
        if EARLIER not in head:
            kept += head + body
            continue
        at = old[head[4:].partition(f" ({EARLIER})")[0]] = {}
        page = 0
        for line in body.splitlines():
            if line.startswith("## Slide "):
                page = int("".join(takewhile(str.isdigit, line[9:])) or 0)
            label, sep, said = line.strip("- ").partition(":")
            if page and sep and label.strip().lower() in ("source", "sources", "المصدر"):
                at.setdefault(page, []).extend(q.strip() for q in said.split(";") if q.strip())
    return kept, old


def _drawn_from(piece: str, old: dict, files: list[str]) -> list[str]:
    """What stood behind the slide of an earlier version that a source names; the piece itself when it names no such deck."""
    page = re.search(r"(?i)(?:\bslides?|شريحة)\s*(\d+)", piece)
    low, name = piece.lower(), piece[:page.start() if page else None].partition(",")[0].strip().lower()
    given = [f.lower() for f in files]
    if any(f in low for f in given) or name in [f.rpartition(".")[0] for f in given] and not page:
        return [piece]                                     # the person's files first: "Alder credit.xlsx" is not the deck "Alder credit.pptx"
    deck = next((n for n in old if n.lower() in low or n.lower().rpartition(".")[0] == name), None)
    if deck is None and (not page or not old or any(f.rpartition(".")[0] in low for f in given)):
        return [piece]
    decks = [old[deck]] if deck else list(old.values())
    return [q for d in decks for n, got in d.items() if not page or n == int(page[1]) for q in got]


def right_sources(slides: list[dict], brief: str, facts: list[dict]) -> list[dict]:
    """A source line names what the deck was made from. One that nothing given or read speaks of ("Company accounts" under a table
    of depots.csv) becomes the name of the file, or of the page its facts came from, or goes. A slide of an earlier version of the
    same work is no source either: the line names what that slide was drawn from."""
    brief, versions = _earlier(str(brief or ""))
    behind = "\n".join(q for d in versions.values() for got in d.values() for q in got)
    files = [x for x in dict.fromkeys(_FILE_HEAD.findall("\n" + brief.partition("\n--- ")[1].strip("\n") + brief.partition("\n--- ")[2]))]
    cited = {str(f.get("id")): f for f in facts or [] if isinstance(f, dict) and not f.get("agent_asserted") and (f.get("url") or f.get("research"))}
    corpus = "\n".join([brief, behind] + [" ".join(str(f.get(k) or "") for k in ("text", "source", "url", "company", "label", "title")) for f in cited.values()]).lower()
    edits = []

    def name_of(f):
        return str(f.get("label") or f.get("company") or f.get("source") or f.get("url") or "").strip()

    def go(n, x):
        if isinstance(x, list):
            for y in x:
                go(n, y)
        if not isinstance(x, dict):
            return
        src = x.get("source")
        old = src.get("text") if isinstance(src, dict) else src
        if isinstance(old, str) and old.strip() and not re.search(r"(?i)illustrative|توضيحي", old):
            parts = [q.strip() for q in re.split(r"\s*[;؛|]\s*", old) if q.strip()]
            good = list(dict.fromkeys(q for p in parts for q in _drawn_from(p, versions, files) if _source_heard(q, corpus)))
            if good != parts:
                if not good:
                    read = [name_of(cited[str(i)]) for i in (src.get("prov") or [] if isinstance(src, dict) else []) if str(i) in cited]
                    good = [q for q in dict.fromkeys(read) if q][:3] or (files if len(files) <= 3 else [])
                new = (", " if all(q in files for q in good) else "; ").join(good)
                if not new:
                    x.pop("source", None)
                elif isinstance(src, dict):
                    src["text"] = new
                else:
                    x["source"] = new
                edits.append({"id": f"s{n}", "old": old, "new": new, "issue": "a source nobody gave and nothing was read from"})
        for k, y in x.items():
            if k != "source" and isinstance(y, (dict, list)):
                go(n, y)
    for n, s in enumerate(slides, 1):
        go(n, s)
    return edits


def gate(slides: list[dict], src: Sources, doubted: set[str] | None = None) -> dict:
    """Edit `slides` in place: {"edits": [{"id", "old", "new", "issue"}], "removed", "changed", "left"}."""
    tops, stale = right_tops(slides, src) if src else ([], set())
    edits = (right_grades(slides, src.tables) + right_signed(slides, src) if src else []) + tops + (D.right_scale(slides, src.tables) if src else [])
    for _ in range(4):                                      # a line cut short is read again as it now stands
        bad = problems(slides, src, doubted, stale)
        if not bad:
            break
        found = lines(slides)
        done = 0
        for b in bad:
            near = [_nearby(b.path, found, t) for t in src.tables]
            title = len(b.path) == 2 and b.path[1] in ("title", "subtitle")
            if _gone(slides, b.path):                       # it stood in a block that is out already
                continue
            new = _shorter(b.text, src, near, b.slide, stale) if src else ""
            if not new and _beside(slides, b.path):         # the detail or the date of a step: the step itself stays
                pass
            elif not new and D._drop(slides, b.path):
                pass
            elif not new and title and src and b.path[1] == "title":
                head, sep, _ = b.text.partition(" | ")
                new = (head + sep if sep else "") + _true_line(src.tables[0], b.text, near[0])
            if new and new != b.text:
                _put(slides, b.path, new)
            elif not new and not _gone(slides, b.path):
                _put(slides, b.path, "")
            else:
                new = new if new != b.text else ""
            edits.append({"id": f"s{b.slide}", "old": b.text, "new": new, "issue": b.why})
            done += 1
        for s in slides:
            D._sweep(s)
            _tidy(s)
        if not done:
            break
    _notes(slides, src, edits, stale)
    seen = [e for e in edits if not e.get("notes")]
    left = problems(slides, src, doubted, stale)
    asks = exhibits(slides, src) if src else []
    return {"kind": "truth", "edits": edits, "asks": [f"Slide {b.slide} shows {b.text}, and {b.why}" for b in asks], "changed": sum(bool(e["new"]) for e in seen), "removed": sum(not e["new"] for e in seen),
            "left": [{"id": f"s{b.slide}", "text": b.text, "issue": b.why} for b in left + asks]}


_FIRST = ("action", "title", "heading", "lead", "text", "label", "name")


def _beside(slides, path) -> bool:
    """Take out a field that only adds to its item, and say so; False for the words the item is about."""
    obj = slides
    for k in path[:-1]:
        obj = obj[k]
    if len(path) < 4 or not isinstance(obj, dict) or not isinstance(path[-1], str):
        return False
    main = next((k for k in _FIRST if isinstance(obj.get(k), str) and obj[k].strip()), None)
    if not main or main == path[-1]:
        return False
    obj.pop(path[-1], None)
    return True


def _put(slides, path, value):
    obj = slides
    for k in path[:-1]:
        obj = obj[k]
        if obj is None:
            return
    if value or not isinstance(obj, dict):
        obj[path[-1]] = value
    else:
        obj.pop(path[-1], None)


def _gone(slides, path) -> bool:
    obj = slides
    for k in path:
        if obj is None or isinstance(obj, dict) and k not in obj:
            return True
        try:
            obj = obj[k]
        except (IndexError, KeyError, TypeError):
            return True
    return obj is None


def _tidy(obj):
    """Lists the sweep does not know (tiles, steps, panels) lose their empty places too, and an empty callout goes."""
    if isinstance(obj, dict):
        for k, v in list(obj.items()):
            if isinstance(v, list) and k not in ("values", "rows", "scores") and any(x is None for x in v):
                obj[k] = [x for x in v if x is not None]
            if k == "callout" and isinstance(v, dict) and not v.get("text"):
                obj.pop(k)
                continue
            _tidy(obj.get(k))
    elif isinstance(obj, list):
        for x in obj:
            _tidy(x)


def _notes(slides: list[dict], src: Sources, edits: list[dict], stale: set = frozenset()) -> None:
    """The speaker says nothing the slide may not say."""
    for i, s in enumerate(slides if src else [], 1):
        t = s.get("notes") if isinstance(s, dict) else None
        if not isinstance(t, str) or not t.strip():
            continue
        near = [_nearby([i - 1, "notes"], lines(slides), x) for x in src.tables]
        ran = lambda x: src.proved.get((i, x))              # noqa: E731,B023
        said = [(x, ("" if ran(x) and ran(x).says == "true" else ran(x).why if ran(x) and ran(x).says == "false" else line_problem(x, src, near)) or ("true only of the chart as it stood" if _stale(x, i, stale, src) else "")) for x in SENTENCE.split(t)]
        if any(why for _, why in said):
            s["notes"] = " ".join(x for x, why in said if not why)
            edits += [{"id": f"s{i}.notes", "old": x, "new": "", "issue": why, "notes": True} for x, why in said if why]


def bear_out(facts: list[dict], files_text: str = "", user_words: str | None = None) -> int:
    """The assistant's own figures that follow exactly from the user's table are facts after all (the total rent of 14 rows)."""
    src = sources(facts, files_text, user_words)
    n = 0
    for f in facts if src else []:
        if f.get("agent_asserted"):
            t = re.sub(r"\s*\[unsourced:.*\]$", "", str(f.get("text") or ""))
            if not line_problem(t, src):
                f.pop("agent_asserted")
                f["text"], f["worked_out"] = t, True
                n += 1
    return n


def in_words(rep: dict | None) -> str:
    """What the person is told, or ""."""
    if not rep:
        return ""
    asks = list(rep.get("asks") or [])[:3]
    gone, put = int(rep.get("removed") or 0), int(rep.get("changed") or 0)
    bits = []
    if gone:
        bits.append(f"took out {gone} statement{'s' if gone > 1 else ''} that the user's file and words do not bear out")
    if put:
        bits.append(f"put {put} right from the user's table")
    return ((" The last check " + " and ".join(bits) + ": say so in one plain sentence.") if bits else "") + \
        (" " + ". ".join(asks) + ". Nothing was written over: if it is another case, year or unit, say which on the slide, and if you can't tell, ask which figure is meant." if asks else "")
