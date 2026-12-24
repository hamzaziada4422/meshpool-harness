"""What tells good work from a fault, for the rules of doc_md.py (news from history is in doc_news.py): a claim from an ordinary word, a
subtotal from a line of the bill, the writer's own terms from a figure that needs a source. Pure functions, no files."""
from __future__ import annotations

import re

from engines.review.doc_news import MONTH as _MONTH
from engines.review.doc_news import NTH as _NTH

DATE = re.compile(rf"\b(?:{_NTH}[ /.-](?:of )?(?:\w{{3,9}}|\d{{1,2}})\.?,?[ /.-]\d{{2,4}}|{_MONTH} {_NTH},? \d{{4}}|"
                  r"\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|(?:Q[1-4]|H[12]) ?(?:19|20)\d\d)\b", re.I)

# How a text that is slow to start opens. For a document of no known kind (a guide, a job description) only this is a
# fault: nobody expects a recommendation at the top of one.
_SLOW = re.compile(r"\s*(?:founded|established|since (?:the|its|\d)|(?:over|in|during|for) the (?:past|last)|in recent years|"
                   r"for (?:many|several|decades|years)|as (?:you|we all) know|in today|throughout|history|background)\b", re.I)


def slow_start(lead: str) -> bool:
    return bool(_SLOW.match(lead))


# ------------------------------------------------------------------ blanks somebody still has to fill (W3)
# "Insert price here" is a blank of a template: no article. "Insert your badge here" tells the reader what to do, unless the
# thing is one a writer fills in ("insert your address here"). "Insert coin here" is the label of a machine.
_THING = r"(?:coins?|cards?|badges?|keys?|tickets?|tokens?|batter(?:y|ies)|paper|cables?|plugs?|disks?|discs?)"
_ONE = r"(?:the|a|an|your|our|my|his|her|their|its|this|that|these|those|each|every|any|all|both|one|it|them)"
_FILLED = (r"(?:names?|initials|signatures?|text|dates?|days?|times?|months?|years?|logos?|images?|pictures?|photos?|figures?|numbers?|"
           r"titles?|address(?:es)?|postcode|e-?mails?|phone|telephone|mobile|website|url|links?|contacts?|amounts?|prices?|costs?|"
           r"fees?|rates?|totals?|salary|percentage|tables?|charts?|details|content|data|sources?|company|client|customer|supplier|"
           r"tenant|landlord|employer|employee|recipient|quotes?|summary|paragraphs?|sections?|clauses?|description|examples?|reasons?|"
           r"terms|reference|position|role|department|location|venue|period|deadline)")
_W = r"[a-z'’&/-]+"
BLANK = (rf"insert (?!{_ONE} )(?!(?:{_W} ){{0,3}}?{_THING} here)(?:{_W} ){{1,6}}?here|"
         rf"insert {_ONE} (?:{_W} ){{0,3}}?{_FILLED} (?:(?:of|for) (?:{_W} ){{1,4}}?)?here")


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
_ELSEWHERE = re.compile(r"\s*,?\s*(?:of|to|in|from)\s+(?:(the|our|your|his|her|their|its|that|this)\s+)?((?:[\w-]+\s+){0,2}?)(lease|contract|"
                        r"agreement|act|law|regulations?|code|policy|tender|filing|10-[kq]|annual report|prospectus|book|standard|manual)\b"
                        r"(\s+(?:dated|signed|no\b|number|(?:of\s+)?\d))?", re.I)
_SELF = frozenset("present said same current above foregoing".split())


def points_elsewhere(text: str, end: int, kind: str = "", title: str = "") -> bool:
    """"Appendix B of the lease": the reference that ends at `end` is to another document. "Annex 1 to this agreement" is
    not, nor is "the agreement" in an agreement, nor a document called by the words of this one's own title."""
    m = _ELSEWHERE.match(text[end:])
    if not m:
        return False
    which, more, noun, dated = (g or "" for g in m.groups())
    more = [w for w in more.lower().split() if w not in _SELF]
    if which.lower() == "this":
        return False
    if dated:                                               # "the agreement dated 3 March 2024"
        return True
    if kind in ("contract", "plan", "document") and {*more, noun.lower()} <= set(_plain(title).split()):
        return False
    return not (kind == "contract" and not more and noun.lower() in ("agreement", "contract"))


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
# A line taken off the bill though it is written without a minus: "Discount", "Loyalty discount 5%", "Less deposit", "Credit
# note 12". Not "Credit card payment", "Discount stores" or "Less urgent repairs", which are lines like any other.
_LESS = re.compile(r"\s*(?!.*\b(?:before|after|without|excluding)\b)(?:"
                   r"(?:less:?\s+)?(?:[\w%.-]+\s+){0,3}?discounts?(?:\s+(?:given|applied|agreed|code\b.*))?(?=\s*(?:$|[(:,;–-]|\d|(?:of|at|for|on)\b))|"
                   r"less\s*:|less\s+(?:the\s+|your\s+|any\s+)?(?:deposits?|credits?|payments?|advances?|refunds?|vat|tax|rebates?|amounts?)\b|"
                   r"credit\s+(?:notes?|applied|brought forward)\b|(?:deposit\s+)?(?:already\s+)?paid(?:\s+(?:already|to date|so far|in advance))?\s*(?:$|[(:,;–-]))", re.I)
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


def _comes_to(labels: list, col: list, less: bool) -> float | None:
    """What the rows above a total come to (None: fewer than two figures); with `less`, a discount is taken off. A subtotal
    that adds up stands for the rows above it, so it is not counted with them; one that does not add up is counted as it
    was, and the total shows it."""
    whole, part, subs, n = 0.0, 0.0, 0.0, 0
    for lab, v in zip(labels, col):
        if v is None:
            continue
        n += 1
        if _SUB.match(lab):
            if min(abs(v - part), abs(v - whole)) > max(0.01 * abs(v), 0.51):
                return subs + part + v if n >= 2 else None
            part, subs = 0.0, whole
        else:
            v = -abs(v) if less and _LESS.match(lab) else v
            whole, part = whole + v, part + v
    return whole if n >= 2 else None


def wrong_total(labels: list, col: list, total: float) -> float | None:
    """What the rows come to when `total` is not it, else None. A discount written without a minus may be meant either way
    (a line of a bill, or one of the discounts somebody gave), so a total that fits either reading is right."""
    sums = [s for s in (_comes_to(labels, col, True), _comes_to(labels, col, False)) if s is not None]
    if not sums or any(abs(s - total) <= max(0.01 * abs(total), 0.51) for s in sums):
        return None
    return sums[0]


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
