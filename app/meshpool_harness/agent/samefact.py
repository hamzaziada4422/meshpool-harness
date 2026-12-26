"""Is a number or a date in the reply meant to be the one a file gives, and wrong? (agent/rightcheck.py)

"The late fee is USD 15" beside a contract that says 150 is a mistake. "The new salary is 35,200" beside a sheet that
says 32,000 is an answer. The words around both look alike, so two questions are asked, and both must say yes.

1. Is it about the same thing? The words of the reply must be the words of the row or the sentence. A name the file does
   not know ("Google gives 20 days"), a word that makes another figure of it ("new", "net", "second year") or a request
   to change something ends it there.
2. Does it look like a mistake? Two digits swapped, a digit lost or added, one digit wrong, the number of the row beside
   it, the number of the file before it was replaced. A number that is worked out from the row, the question or the
   sentence is an answer.

The clearer the mistake looks, the less the words have to say; a number that looks like no mistake at all is named only
when a plain question about the file gets a plain answer in the file's own words.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from meshpool_harness.agent import evidence as E, saidnum as S

BEFORE, SWAP, ONE, OTHER, FAR = 4, 3, 2, 2, 1                 # how much it looks like a mistake; 0: not at all. BEFORE: the file's old number

# ---- words -----------------------------------------------------------------------------------------------------------
_SAME = {}
for _row in ("salary earn wage", "price cost charge fare", "weight weigh heavy", "person employee worker headcount people staff",
             "start begin commence effective", "end expire finish until",
             "owe due pay payable", "spent spend used use usage took take", "baggage luggage bag",
             "length long", "height tall high", "age old", "distance far", "sale sold sell", "score scored mark point", "notice notic",
             "population people inhabitant", "date day", "keep kept", "send sent", "buy bought", "build built", "grow grew grown", "راتب رواتب مرتب مرتبات اجر", "موظف موظفين موظفون عامل", "سعر اسعار ثمن"):
    _ws = [S.stem(w) for w in _row.split()]
    for _w in _ws:
        _SAME.setdefault(_w, set()).update(_ws)

_SAME[S.stem("pay")] |= _SAME[S.stem("salary")]                  # "Sara's pay" is her salary; what a tenant pays is no salary

# words that say nothing about which figure is meant
_NEUTRAL = {S.stem(w) for w in """his her him hers work works working be is was are were has have had make made making get got gets give gives given pay pays paid cost costs charge charges
amount amounts come comes stand stands reach reached record recorded report reported generate generated bring brought list listed contain
contains include includes employ employs employed receive received receives entitled allow allowed apply applies applied run runs last lasts lasted
hold holds held deliver delivers offer offers need needs require required sit sits lie lies show shows say says find found answer answered
set sets fix fixed exact exactly precise current currently actual actually there here in out on file sheet table row column document contract
agreement report memo note page article bill lease policy form receipt statement listing company firm group business organisation organization data figure information workbook spreadsheet letter invoice
you your they people person persons thing item items unit units piece pieces size level rate fee sum entire whole full overall altogether total
year month week day hour minute quarter time date long much many big large high low heavy old far tall wide expensive cheap please tell know
want show give check look read summarise summarize summary explain what which who when where how does do can could answer question quick quickly brief
short again only just also so and or per each every calendar worth value short main key point detail details overview list bullet
according state stated states equal equals corresponding respective accordingly written approx approximately about
January February March April May June July August September October November December""".split()}
_NEUTRAL |= {S.stem(w) for w in "مجموع اجمالي إجمالي متوسط يبلغ بلغ بلغت تبلغ قيمة قيمته قدره قدرها هي هو كم متى ما اين لدى عدد مبلغ حسب الملف العقد التقرير جنيه وفق يكون تكون مقدار".split()}
_UNIT_WORDS = {S.stem(w) for w in [*S.UNITS, *S._CUR, *S._SCALE] if w.isalpha()}

# the person wants something that is not in the file yet, or somebody else's figure
CHANGES = re.compile(r"(?i)\b(?:rais\w*|increas\w*|reduc\w*|decreas\w*|discount\w*|off|new|budget\w*|plan\w*|forecast\w*|propos\w*|suggest\w*|recommend\w*|"
                     r"chang\w*|updat\w*|edit\w*|adjust\w*|convert\w*|if|compare\w*|comparison|versus|vs|without|excluding|after|before|add|extra|plus|next|"
                     r"instead|other|another|should|would|could|target\w*|goal\w*|estimat\w*|expect\w*|predict\w*|scenario\w*|draft|write|quote for|offer|"
                     r"net|market|typical|normal|usual|average|law|legal|elsewhere|today|now|until|left|remain\w*|ago|since|again|schedule)\b"
                     r"|[+-]?\d+(?:\.\d+)?\s?%|زود|زيادة|خصم|جديد|لو |بدون|خطة|اقترح|قارن|المتبقي|باقي")
# a figure that is another one than the file's, by the reply's own words
_ANOTHER = re.compile(r"(?i)\b(?:new|net|gross|revised|updated|discounted|reduced|raised|adjusted|proposed|sale prices?|similar|typical\w*|normal\w*|market|"
                      r"today|now|as of|tomorrow|yesterday|again|next|second|third|fourth|fifth|another|other|extra|bonus|tax|remaining|final|weighted|"
                      r"law|legal|to cover|enough|moved?|changed?|set to|order(?:ed|s)?)\b|جديد|الجديد|صاف|الباقي|الثاني|القادم")


def content(text: str) -> set[str]:
    """The words that say which figure is meant: no numbers, dates, units, currencies."""
    return S.stems(S.mask(text)) - _UNIT_WORDS


def _wide(ws: set[str]) -> set[str]:
    return ws | {x for w in ws for x in _SAME.get(w, ())}


def missing(ws: set[str], have: set[str]) -> set[str]:
    """The words of the reply that neither the source nor plain English explains."""
    return {w for w in ws if w not in have and w not in _NEUTRAL and not _SAME.get(w, set()) & have
            and not any(len(w) > 4 and len(h) > 4 and (w.startswith(h) or h.startswith(w)) for h in have)}


_NAME = re.compile(r"(?<![\w.])(?:[A-Z][\w&'-]*|[A-Za-z]+-?\d[\w-]*)")


def strangers(text: str, have: set[str]) -> bool:
    """The text names somebody or something the source does not know: "Google", "Bank B", "INV-05"."""
    for m in _NAME.finditer(S.plain(text)):
        w = m.group(0)
        if any(ch.isdigit() for ch in w) and re.search(r"[A-Za-z]", w):
            if E.words(w) not in have and w.lower() not in ("h1", "h2", "q1", "q2", "q3", "q4") and not re.fullmatch(r"(?:[A-Z]{3})?\d[\d.,]*(?:[kKmMbB]|bn)?", w):
                return True
            continue
        s = S.stems(w)
        if s and missing(s - _UNIT_WORDS, have):
            return True
    return False


# ---- the look of a mistake -------------------------------------------------------------------------------------------
@lru_cache(maxsize=8192)
def _slip(v: float, t: float) -> int:
    v, t = abs(v), abs(t)
    if not v or not t or abs(v / t - 1) < 0.002:
        return 0
    r = v / t
    if max(v, t) >= 100 and any(abs(r / k - 1) < 1e-6 for k in (10, 0.1)):
        return SWAP                                           # a zero lost or added
    if not 0.05 < r < 20:
        return 0
    d = 0
    while d < 4 and (abs(v * 10 ** d - round(v * 10 ** d)) > 1e-6 or abs(t * 10 ** d - round(t * 10 ** d)) > 1e-6):
        d += 1
    a, b = str(round(v * 10 ** d)), str(round(t * 10 ** d))
    if len(a) == len(b):
        off = [i for i in range(len(a)) if a[i] != b[i]]
        if len(off) == 2 and off[1] == off[0] + 1 and a[off[0]] == b[off[1]] and a[off[1]] == b[off[0]]:
            return SWAP
        if len(off) == 1 and len(a) > 1:
            return SWAP if min(len(a.rstrip("0")), len(b.rstrip("0"))) >= 4 else ONE
    a, b = sorted((a.rstrip("0"), b.rstrip("0")), key=len)
    if len(b) >= 3 and len(b) == len(a) + 1 and any(b[:i] + b[i + 1:] == a for i in range(len(b))) and 0.09 < r < 11 and abs(r - 1) > 0.03:
        return SWAP
    return 0


def slip(n: S.Num, truth: float) -> int:
    """How much n looks like a slip of the pen for truth."""
    return max(_slip(v, truth) for v in {n.value, n.value / n.scale})


def derived(n: S.Num, source: list, around: list, close: bool = False) -> bool:
    """n is simple arithmetic on two of these numbers. source: at the row or the sentence. around: the person's and the
    other ones of the reply. Ten times a source number, or a tenth, is a lost zero and no arithmetic.
    close: n is a slip of the source's number, so a year of months or a half of something is no explanation."""
    pool = [(abs(x.value), x.pct, near) for near, xs in ((True, around), (False, source)) for x in xs if x.value][:60]
    for i, (a, pa, na) in enumerate(pool):
        for b, pb, nb in pool[i + 1:]:
            ways = [a + b, abs(a - b)]
            if not (a in (10, 100) and not na or b in (10, 100) and not nb):
                ways += [a * b, a / b, b / a]
            for x, y, p in ((a, b, pb), (b, a, pa)):
                if p:
                    ways += [x * y / 100, x * (1 + y / 100), abs(x * (1 - y / 100))]
            if any(n.is_(v) for v in ways):
                return True
    if n.value <= 12 or close:
        return False
    return any(n.is_(a * k) for a, _p, _n in pool for k in (12, 4, 2, 52, 365, 1 / 12, 1 / 4, 1 / 2, 1 / 52, 1 / 365, 7, 30, 1 / 30, 1 / 22)) \
        or len(pool) > 2 and n.is_(sum(a for a, _p, _n in pool))


_FILE = re.compile(r"(?i)[^\s\"']+\.(?:docx?|pdf|xls[xm]?|csv|tsv|txt|md|pptx?)\b")      # "offer.docx" asks for no offer


def amount(v: float, pct: bool = False) -> S.Num:
    """A cell as a number."""
    return S.Num(str(v), 0, 0, v, 1.0, pct=pct)


@dataclass
class Claim:
    """One number of one sentence, with what the person asked."""
    n: S.Num
    said: str                                                 # the clause it stands in
    sentence: str
    asked: str
    loose: float = 0.0
    alone: bool = True                                        # one file in the chat: a plain answer is about that file
    words: set = field(default_factory=set)
    around: list = field(default_factory=list)                # the other numbers of the sentence, and the question's
    whole: str = ""                                           # the sentence with its asides ("including VAT")
    before: str = ""                                          # what the person said earlier in the chat
    aside: bool = False                                       # one of them names another figure of the file

    def __post_init__(self):
        self.asked = _FILE.sub(" ", self.asked)
        self.whole = self.whole or self.sentence
        self.full = content(self.whole)
        self.words = {w for w in content(self.said)} or content(self.sentence)
        if not self.words - _NEUTRAL:                         # "It is USD 15."
            self.words = self.words | content(self.asked)
        self.around = [m for m in S.numbers(self.whole) if m.value != self.n.value] + list(S.numbers(self.asked))

    def wrong(self, look: int, have: set[str], everything: set[str], dated: bool = False) -> bool:
        """Is it a mistake? have: the words at the source. everything: the words of all files of the chat. dated: the clause names the
        year of the source too. "Revenue in 2023 was 6.8 million, and there were 57 employees": what else the sentence or the question
        is about does not change which figure that is. "Group revenue in 2023" has a word more, and is another figure."""
        if not look or _says(_ANOTHER, self.sentence, have) or strangers(self.sentence, everything) \
                or strangers(re.sub(r"(?:^|(?<=[.!?\n]))\s*[^\W\d_]+", " ", self.asked), everything):
            return False
        if look == BEFORE and content(self.said) & have and not missing(content(self.said), have):
            return True                                       # the file changed since: whatever was asked, this is old
        off, told = missing(self.words, have), self.words - _NEUTRAL - _GOES_ON
        if look >= SWAP:
            return len(off) <= len(told) / 2 and (bool(told) or not missing(content(self.asked), everything))
        if off or _says(CHANGES, self.asked, have):
            return False
        if look == FAR and not self.alone or self.n.unit and self.n.unit[0] == "time" and S.dates(self.sentence):
            return False                                      # "30 days after 1 March is 31 March"
        if look == FAR and any(not same_kind(m, self.n) or not 0.05 < abs(m.value / (self.n.value or 1)) < 20 for m in S.numbers(self.said if dated else self.sentence)):
            return False                                      # "2 chicken and 1 salad come to 410"
        return not missing(content(self.asked), everything if look == ONE or dated else have) and bool(told)


def _says(rx: re.Pattern, text: str, have: set[str]) -> bool:
    """The text holds one of these words, and it is not a word of the source ("Budget 2026" is a column there)."""
    return any(not (w := re.sub(r"[\W\d_]+$", "", m.group(0))) or S.stem(w) not in _wide(have) for m in rx.finditer(S.plain(text)))


# ---- a row of a table ------------------------------------------------------------------------------------------------
def row_words(t: E.Table, rows: list[int]) -> set[str]:
    cells = " ".join(str(v) for i in rows for v in t.rows[i] if isinstance(v, str))
    return S.stems(cells + " " + re.sub(r"[_.\-/()]+", " ", " ".join([*t.head, t.where])))


# ---- a sentence of a document ----------------------------------------------------------------------------------------
_CUT = re.compile(r"(?:,(?!\d{3}\b|\d{1,2}\b(?!\d))|[;،]|:(?!\s*(?:[A-Z]{3}\s?|[$€£]\s?)?\d)|\s[-–—]\s|\band\b|\bwhile\b|\bbut\b|(?<=\s)و(?=ال))\s*")


# "Gross margin was 38.5%, against 36.9% a year earlier": the second part has no subject of its own
_GOES_ON = {S.stem(w) for w in "against from versus vs compared earlier before after previous previously prior rising falling growing up down instead whom which plus more less later then above below over under".split()}
# without these words in the reply it may be another figure
_KIND_OF = {S.stem(w) for w in "gross net operating minimum maximum min max adjusted basic diluted previous sick maternity domestic foreign".split()}


@dataclass
class Fact:
    """One number of a document with the words of its own part of the sentence, and of the whole sentence."""
    n: S.Num
    part: set
    whole: set
    text: str
    years: set


def facts(d: E.Doc) -> tuple[list[Fact], dict]:
    """(the numbers of a document, {word: which of them stand in a sentence with it})."""
    if "facts" not in d.memo:
        out, by = [], {}
        for text, have in d.sentences:
            if len(out) > 8000:
                break
            nums = S.numbers(text)
            if not nums:
                continue
            cuts, ys = [0, *(m.end() for m in _CUT.finditer(S.plain(text))), len(text) + 1], years(text)
            for n in nums:
                a = max(c for c in cuts if c <= n.start)
                b = min(c for c in cuts if c > n.start)
                own = content(text[a:b]) - _NEUTRAL - _GOES_ON
                for w in have:
                    by.setdefault(w, []).append(len(out))
                out.append(Fact(n, own or have, have, text, ys))
        d.memo["facts"] = out, by
    return d.memo["facts"]


_EACH = re.compile(r"\s*(?:per|for each|/)\s*(?!(?:day|week|month|quarter|year|annum)\b)[^\W\d_]")       # "1.50 per kWh" is no "618.00"


def same_kind(a: S.Num, b: S.Num) -> bool:
    if a.pct or b.pct:
        return a.pct and b.pct and (not a.period or not b.period or a.period == b.period)
    if a.cur or b.cur:
        return bool(a.cur & b.cur) and bool(_EACH.match(a.after)) <= bool(_EACH.match(b.after))
    if a.unit or b.unit:
        return bool(a.unit and b.unit and a.unit[0] == b.unit[0])
    x, y = S.stem(a.noun or "-"), S.stem(b.noun or "-")
    return not (a.noun and b.noun) or x == y or y in _SAME.get(x, ()) or x in _NEUTRAL or y in _NEUTRAL


def _equal(a: S.Num, b: S.Num, loose: float) -> bool:
    if a.is_(b.value, loose) or b.alts and any(a.is_(v, loose) for v in b.alts):
        return True
    return bool(a.unit and b.unit and a.unit[0] == b.unit[0] and a.unit[0] != "temperature"
                and abs(a.value * a.unit[2] - b.value * b.unit[2]) <= max(0.02 * abs(b.value) * b.unit[2], a.slack * a.unit[2]))


def years(t: str) -> set[str]:
    return set(re.findall(r"(?<!\d)(?:19|20)\d\d(?!\d)", S.plain(t))) | {q.lower() for q in re.findall(r"(?i)\b[qh][1-4]\b", t)}


def in_text(docs: list[E.Doc], c: Claim, everything: set[str], old, unless: re.Pattern, reply: str = "") -> tuple[E.Doc, Fact] | None:
    """The fact of these documents that the claim gets wrong. old(doc) says the number is the one from before.
    unless: words that make the claim a plan or a guess, where the document does not use them too."""
    from meshpool_harness.agent import saidtotal as T
    total = T.about_total(docs, c, reply or c.whole, everything, old, unless)
    if total:
        return None if total is True else total
    ws = c.words - _NEUTRAL - _GOES_ON or c.words
    wide = _wide(ws)
    if not any(w in facts(d)[1] for d in docs for w in wide):
        wide = _wide(c.words)                                 # "The monthly fee is": plain words, and the source has them
    best, top, right, mine, full = [], 0.0, 0, years(c.said), wide | _wide(c.full - _NEUTRAL)
    for d in docs:
        every, by = facts(d)
        for i in sorted({i for w in wide for i in by.get(w, ())}):
            f = every[i]
            if not same_kind(c.n, f.n):
                continue
            part, whole = len(f.part & wide), len(f.whole & wide)
            if (f.part & full or f.part == f.whole) and _equal(c.n, f.n, c.loose):
                right = max(right, len(f.whole & full))
            if f.years and not mine <= f.years:
                continue
            score = 2 * part + whole
            if score > top:
                best, top = [], score
            if score == top:
                best.append((d, f))
    if not best or len(best) > 6 or right and right >= max(len(f.whole & wide) for _d, f in best) or any(_equal(c.n, f.n, c.loose) for _d, f in best):
        return None                                           # it does say so
    for d, f in best:
        look = BEFORE if old(d) else slip(c.n, f.n.value)
        if not look and len(best) == 1 and not (c.n.unit and f.n.unit and c.n.unit[1] != f.n.unit[1]):
            look = FAR if 0.2 < c.n.value / (f.n.value or 1) < 5 else 0
            same = [g for g in facts(d)[0] if same_kind(c.n, g.n) and _equal(c.n, g.n, 0.0)]
            if same:                                          # "the kitchen costs" what the total says, not what the cabinets cost
                look = 0 if any(g in T.totals(d) for g in same) and f.part - wide - _NEUTRAL else OTHER
        if c.aside and look < SWAP:
            continue
        if look < SWAP and (f.part & _KIND_OF) - _wide(c.words | content(c.asked)):
            continue
        if c.wrong(look, f.whole | f.part | S.stems(re.sub(r"[_.\-]", " ", d.name)), everything, bool(mine) and mine == f.years):
            return None if _says(unless, c.sentence, f.whole) or any(derived(c.n, list(S.numbers(x.text)), c.around, look >= SWAP) or look != BEFORE and T.summed(docs, c, x) for _d, x in best) else (d, f)
    return None
