"""What tells good work from a fault, for the rules of doc_md.py: news from history, a claim from an ordinary word, a
subtotal from a line of the bill, the writer's own terms from a figure that needs a source. Pure functions, no files."""
from __future__ import annotations

import re

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_NTH = r"\d{1,2}(?:st|nd|rd|th)?"
DATE = re.compile(rf"\b(?:{_NTH}[ /.-](?:of )?(?:\w{{3,9}}|\d{{1,2}})\.?,?[ /.-]\d{{2,4}}|{_MONTH} {_NTH},? \d{{4}}|"
                  r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|(?:Q[1-4]|H[12]) ?(?:19|20)\d\d)\b", re.I)

# "Harlow & Reed moves to Aldgate on Friday 19 March.": a first sentence that names the day of something still to come
# is the answer of a memo. A sentence about the past ("On 3 March 1998 the firm opened ...") is background.
_DAY = re.compile(rf"\b(?:(?:mon|tues|wednes|thurs|fri|satur|sun)day|{_NTH} (?:of )?{_MONTH}|{_MONTH} {_NTH}|tomorrow|"
                  r"next (?:week|month|year))\b", re.I)
_PAST = re.compile(r"\b(?:has|have|had|was|were|since|ago|did|began|went|took|came|became|grew|held|met|saw|made|gave|"
                   r"(?<!be )(?<!is )(?<!are )(?<!get )(?!need|speed|feed)(?-i:[a-z]{2,}ed))\b", re.I)
# How a text that is slow to start opens. For a document of no known kind (a guide, a job description) only this is a
# fault: nobody expects a recommendation at the top of one.
_SLOW = re.compile(r"\s*(?:founded|established|since (?:the|its|\d)|(?:over|in|during|for) the (?:past|last)|in recent years|"
                   r"for (?:many|several|decades|years)|as (?:you|we all) know|in today|throughout|history|background)\b", re.I)


def gives_the_news(lead: str) -> bool:
    first = re.split(r"(?<=[.!?])\s+", lead.strip(), maxsplit=1)[0]
    return bool(_DAY.search(first)) and not _PAST.search(first)


def slow_start(lead: str) -> bool:
    return bool(_SLOW.match(lead))


# A title that opens or ends with the kind of document, and a heading that is only that word ("Memorandum").
_KIND_WORDS = (r"memo(?:randum)?", r"report", r"letter", r"proposal", r"minutes", r"notice", r"invoice", "مذكرة", "تقرير",
               "خطاب", "محضر", "فاتورة", "إعلان")


def _plain(s: str) -> str:
    return re.sub(r"[\W_]+", " ", re.sub(r"[*_`]", "", str(s or ""))).strip().lower()


def only_the_kind(heading: str) -> bool:
    return any(re.fullmatch(k, _plain(heading)) for k in _KIND_WORDS)


def kind_said_in(heading: str, title: str) -> bool:
    """The heading is only the kind of document, and the title says that kind already ("Memorandum: Office move")."""
    h, t = _plain(heading), _plain(title)
    return any(re.fullmatch(k, h) and re.search(rf"^{k}\b|\b{k}$", t) for k in _KIND_WORDS)


# ------------------------------------------------------------------ claims (W19)
_SURE = r"best[- ]in[- ]class|world[- ]class|market[- ]leading|industry[- ]leading|unparalleled|revolutionary|unmatched|second to none"
_TOP = r"the best|the leading|the number one|number one|#1"
_SOLD = (r"suppliers?|providers?|compan(?:y|ies)|firms?|products?|brands?|teams?|services?|solutions?|platforms?|banks?|"
         r"partners?|agenc(?:y|ies)|consultants?|experts?|software|tools?|manufacturers?|developers?|vendors?|players?|quality")
_GAIN = r"success|results?|returns?|growth|savings?|satisfaction|profits?"
CLAIM = re.compile(rf"\b(?:{_SURE})\b|(?<!\w)(?:{_TOP})\s+(?:[\w-]+\s+){{0,3}}?(?:{_SOLD})\b|"
                   rf"(?<!\w)(?:{_TOP})\s+(?:[\w-]+\s+){{0,4}}?(?:in|on) (?:the|its|our) (?:\w+ )?(?:world|country|market|industry|region|city|field|class)\b|"
                   rf"\b(?:{_GAIN})\s+(?:(?:is|are)\s+)?guaranteed\b(?! by)|\bguaranteed (?:{_GAIN})\b", re.I)

# ------------------------------------------------------------------ references (W16)
_OTHER = (r"(?:of|to|in|from)\s+(?:(?:the|our|your|his|her|their|its|that|this)\s+)?(?:[\w-]+\s+){0,2}?(?:lease|contract|agreement|"
          r"act|law|regulations?|code|policy|tender|filing|10-[kq]|annual report|prospectus|book|standard|manual)\b")
_ELSEWHERE = re.compile(r"\s*,?\s*" + _OTHER, re.I)


def points_elsewhere(text: str, end: int) -> bool:
    """"Appendix B of the lease": the reference that ends at `end` is to another document."""
    return bool(_ELSEWHERE.match(text[end:]))


# ------------------------------------------------------------------ the writer's own terms (W5)
OWN_TERMS = re.compile(r"\b(?:(?:fixed|our|total) (?:price|fee)|we (?:charge|offer|will pay)|(?:our|a|the) (?:salary|day rate|allowance)|"
                       r"salary of|(?:is|are) (?:covered|paid|refunded|allowed|limited)\b[^.]{0,30}?\bup to)\b", re.I)


# ------------------------------------------------------------------ the same figure twice (W6)
_COMMON = frozenset("a an the our its their his her your this that these those we us it and or but of in on for to with by from at as if so "
                    "then while when total overall group company annual yearly full year reported expected expect had has have is are was were "
                    "all net gross firm business will would said says show shows which where also after before average".split())
_OF = re.compile(r"\b(?:of|for|in|from|on)\s+(?:the\s+|our\s+)?([a-z][\w-]*)", re.I)


def whose(sentence: str, start: int, between: str) -> tuple:
    """What a key noun is of: "Freight costs", "sales in Egypt". () for the company's own figure."""
    before = re.search(r"([\w&'-]+)\s+$", sentence[:start])
    words = ([before.group(1)] if before else []) + _OF.findall(between)
    return tuple(sorted({w.lower() for w in words if w.lower() not in _COMMON and not w[:1].isdigit()}))


# ------------------------------------------------------------------ tables (W7, W8, W9)
_SUM = re.compile(r"\s*(?:(?:grand |sub-?\s?)?total|sum|vat|tax|discount|shipping|delivery|balance|amount due)\b|"
                  r"\s*(?:ال)?(?:مجموع|إجمالي|اجمالي|ضريبة|خصم|شحن|توصيل|مبلغ المستحق)", re.I)
_SUB = re.compile(r"\s*sub-?\s?total\b", re.I)
_LESS = re.compile(r"\s*(?:discount|less|credit|deposit paid|already paid)\b", re.I)
_RATE = re.compile(r"\b(?:rates?|unit (?:price|cost)|averages?|avg|mean|median|each|"
                   r"per (?:unit|item|piece|head|person|hour|day|night|kg|litre|desk|sqm|m2))\b", re.I)
_AMOUNT = re.compile(r"\b(?:amount|total|value|sales|cost)\b", re.I)
_MEASURE = re.compile(r"\s*(?:$|key|(?:.*\b)?(?:measures?|metrics?|kpis?|indicators?|figures?)\b|(?:ال)?(?:مؤشر|مقياس))", re.I)
_OPTIONAL = re.compile(r"\b(?:notes?|comments?|remarks?|optional)\b|ملاحظات", re.I)


def sum_line(row: list) -> bool:
    return any(_SUM.match(c) for c in row)


def not_added_up(hdr: list, c: int) -> bool:
    """A column of rates or prices for one: its total row holds an average, or the same rate again."""
    name = hdr[c] if c < len(hdr) else ""
    return bool(_RATE.search(name) or (re.fullmatch(r"\s*price\b.*", name, re.I)
                                       and any(_AMOUNT.search(h) for k, h in enumerate(hdr) if k and k != c)))


def total_of(labels: list, col: list) -> float | None:
    """What the rows above a total come to (None: fewer than two figures). A subtotal that adds up stands for the rows
    above it, so it is not counted with them; one that does not add up is counted as it was, and the total shows it."""
    whole, part, subs, n = 0.0, 0.0, 0.0, 0
    found = False
    for lab, v in zip(labels, col):
        if v is None:
            continue
        n += 1
        if _SUB.match(lab):
            if min(abs(v - part), abs(v - whole)) > max(0.01 * abs(v), 0.51):
                return subs + part + v if n >= 2 else None
            whole, part, subs, found = (whole, 0.0, whole, True)
        else:
            v = -abs(v) if _LESS.match(lab) else v
            whole, part = whole + v, part + v
    return whole if n >= 2 else None


def one_measure_a_row(rows: list, value_format) -> bool:
    """Sales, margin and staff under one another: each row has its own unit, so a column of them is meant to mix."""
    if _MEASURE.match(rows[0][0]):
        return True
    kinds = [{value_format(c) for c in r[1:]} - {None} for r in rows[1:]]
    return max((sum(value_format(c) is not None for c in r[1:]) for r in rows[1:]), default=0) >= 2 \
        and all(len(k) <= 1 for k in kinds)


def header_missing(rows: list, width: int) -> bool:
    hdr = rows[0]
    blank = [k for k, h in enumerate(hdr[:width]) if not h.strip()]
    if not blank or width < 2 or len(blank) == len(hdr):
        return False
    return not (blank == [0] and all(r[0].strip() for r in rows[1:]))       # the corner above the row names


def blank_cells(rows: list) -> int:
    """Empty cells that want a value: not those beside a subtotal, and not in a column of notes."""
    hdr = rows[0]
    return sum(1 for r in rows[1:] if not sum_line(r) for k, c in enumerate(r)
               if not c.strip() and not (k < len(hdr) and _OPTIONAL.search(hdr[k])))
