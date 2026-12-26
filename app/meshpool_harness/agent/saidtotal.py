"""The total of a bill or a quotation, and what a reply says goes into an amount (agent/samefact.py).

"The total is EGP 150,252 including 14% VAT" is about the total, not about the VAT. "Rent with service charge is 94,500"
is a sum of two figures that stand in different sentences. So the words after "with", "including" and "without" and
before "included" are an aside: they say what the number holds, not which number it is. And "total" is a name like any
other: a document has a line for it, and a plain answer about the total is held against that line and no other.
"""
from __future__ import annotations

import re

from meshpool_harness.agent import evidence as E, samefact as SF, saidnum as S

# ---- asides ----------------------------------------------------------------------------------------------------------
_LEAD = re.compile(r"(?i)\b(?:(?:together |along )?with|including|incl\b\.?|inclusive of|plus|without|excluding|excl\b\.?|exclusive of|net of|on top of)(?=\s)"
                   r"|(?<!\w)و?(?:شامل(?:ا|ة)?|متضمن(?:ا|ة)?|مع|بدون|بعد|قبل|زائد|بالإضافة إلى)(?=\s)")
_TRAIL = re.compile(r"(?i)\s+(?:(?:is|are)\s+)?(?:not\s+)?(?:included|inclusive|incl\b\.?|excluded)(?!\w)|\s+(?:مشمول|متضمن)(?:ة|ا)?(?!\w)")
_STOPS = set("is are was were be comes come costs cost amounts amount makes make totals will it you that this which so = → هو هي يبلغ تبلغ يكون تكون".split())
_DETS = set("the a an your our its their all".split())
_JOINS = set("and or of at & + plus also و".split())
_OUT = re.compile(r"(?i)\b(?:without|excluding|excl|exclusive|excluded|before|net of|not)\b|بدون|قبل|غير")


def _word(t: str) -> str:
    return t.strip("*_()[]\"'.,;:!?؟،؛").lower()


def asides(s: str) -> list[tuple[int, int]]:
    """Where "including 14% VAT", "with installation" and "service charge included" stand."""
    p, out = S.plain(s), []
    for m in _LEAD.finditer(p):
        end, last, k = m.end(), "", 0
        for t in re.finditer(r"\s*(\S+)", p[m.end():]):
            w = _word(t.group(1))
            new = k and last not in _JOINS
            if k and w in _STOPS or new and (w in _DETS or re.match(r"\W*(?:[$€£]|(?:[A-Z]{3})?\d)", t.group(1)) and "%" not in t.group(1)
                                             or t.group(1).strip("*(") in S._CODES) or k >= 10:
                break
            end, last, k = m.end() + t.end(), w, k + 1
            if re.search(r"[,;:.!?)؟،؛]\W*$", t.group(1)):
                end -= len(re.search(r"[,;:.!?)؟،؛]\W*$", t.group(1)).group(0))
                break
        if k:
            out.append((m.start(), end))
    for m in _TRAIL.finditer(p):
        start, k = m.start(), 0
        for t in reversed(list(re.finditer(r"\S+", p[:m.start()]))):
            w = t.group(0)
            if k >= 5 or re.search(r"[,;:.!?)،؛]$", w) or _word(w) in _STOPS or re.search(r"\d", w) and "%" not in w:
                break
            start, k = t.start(), k + 1
            if w[0] in "(*[" or _word(w) in _DETS:
                break
        if k:
            out.append((start, m.end()))
    return out


def _blank(s: str, spans) -> str:
    for a, b in spans:
        s = s[:a] + " " * (b - a) + s[b:]
    return s


def without_asides(s: str, at: int = -1, docs=None, n: S.Num | None = None) -> str:
    """The sentence with its asides blanked, but for the one that holds the number at `at`. docs: only those that name
    another figure of these documents ("with VAT", where the bill has a line for the VAT)."""
    spans = [(a, b) for a, b in asides(s) if not a <= at < b]
    if docs is not None:
        spans = [x for x in spans if _names_a_figure(SF.content(s[x[0]:x[1]]) - SF._NEUTRAL, docs, n)]
    return _blank(s, spans)


def own_aside(s: str, at: int) -> str:
    """"including USD 400 of sales tax" for the 400: there the aside is what the number is about. "" when it is not in one."""
    for a, b in asides(s):
        if a <= at < b and not re.match(r"(?i)with\b|مع\b|بعد\b|قبل\b", s[a:b]):
            return _blank(s, [(0, a), (b, len(s))])
    return ""


def _names_a_figure(ws: set, docs: list, n) -> bool:
    ws = SF._wide(ws)
    for d in docs if ws else ():
        every, by = SF.facts(d)
        if any(every[i].part & ws and (n is None or every[i].n.pct or SF.same_kind(n, every[i].n)) for w in ws for i in by.get(w, ())):
            return True
    return False


# ---- the line of the total -------------------------------------------------------------------------------------------
TOTAL = re.compile(r"(?i)(?<![\w-])(?:grand |overall )?totals?\b(?! (?:number|of \d))|\b(?:in total|in all|altogether|all in all)\b|\bamounts? (?:due|payable|to pay)\b|\bbalance due\b"
                   r"|(?<!\w)و?(?:ال)?[إا]جمالي|(?<!\w)و?(?:ال)?مجموع")
_LABEL = re.compile(r"(?i)^\W*(?:the |your |invoice |order |quote |quotation )*(?:(?:grand |overall )?total\b|amount (?:due|payable|to pay)\b|balance due\b|(?:ال)?[إا]جمالي|(?:ال)?مجموع)")
# the paper itself is no part of it: "the total of the quotation"
PAPER = {S.stem(w) for w in "quote quotation offer order bill invoice proposal estimate purchase job project work final price due payable".split()} | {S.stem(w) for w in "عرض السعر الفاتورة الطلب النهائي المستحق المطلوب".split()}
_FREE = SF._NEUTRAL | SF._GOES_ON | PAPER
_CHANGED = re.compile(r"(?i)\b(?:remove|drop|take (?:out|off|away)|leave out|skip|cancel|only)\b|احذف|شيل|ازالة|إزالة")


def totals(d: E.Doc) -> list[SF.Fact]:
    """The numbers of the lines that give the plain total: "Total: EGP 117,420", not "Total VAT" or "Total before tax"."""
    if "totals" not in d.memo:
        out = []
        for f in SF.facts(d)[0]:
            if f.n.pct:
                continue
            p = f.text
            a = max([0, *(m.end() for m in SF._CUT.finditer(S.plain(p)) if m.end() <= f.n.start)])
            first = next((x.start for x in S.numbers(p) if x.start >= a), f.n.start)
            head = p[a:first]
            if _LABEL.search(S.plain(head)) and not _OUT.search(head) and not SF.content(without_asides(head)) - _FREE:
                out.append(f)
        d.memo["totals"] = out
    return d.memo["totals"]


def subject(text: str) -> set:
    """The words that make it another figure than the plain total: "cabinets" in "the total for the cabinets"."""
    return SF.content(TOTAL.sub(" ", text)) - _FREE


def summed(docs: list, c: SF.Claim, f: SF.Fact) -> bool:
    """The number is f with another figure of these documents added or taken off, and the reply speaks of both or of
    a sum; or it is the sum of the figures the reply names."""
    named_by = SF._wide(c.full | SF.content(c.asked)) - _FREE
    joined = bool(c.aside or _JOINED.search(S.plain(c.whole)))
    if not joined and not c.n.cur:                            # 60 days is no "90 days less 30 days"
        return False
    others: dict = {}
    named: dict = {}
    for d in docs:
        for g in SF.facts(d)[0][:2000]:
            if g.n.pct or not SF.same_kind(c.n, g.n) or not g.n.value:
                continue
            v, known = abs(g.n.value), bool(g.part & named_by)
            others[v] = others.get(v) or known
            if known:
                named[v] = True
    t = abs(f.n.value)
    if any((joined or known) and v != t and (c.n.is_(t + v) or c.n.is_(abs(t - v))) for v, known in others.items()):
        return True
    if TOTAL.search(S.plain(c.whole)) and not any(totals(d) for d in docs) and len(others) <= 8:
        named = dict.fromkeys(others, True)                   # "the total monthly cost", where no line of the file gives one
    named[t] = True
    sums = {0.0}
    for v in list(named)[:12]:
        sums |= {x + v for x in sums}
    return any(c.n.is_(x) for x in sums - {0.0} - set(named))


_JOINED = re.compile(r"(?i)\b(?:together|both|combined|plus|with|and|sum|includ\w*|adds?|added|as well as|without|excluding|less|minus|net|after)\b|[+&]|(?<!\w)(?:مع|معا|شامل|زائد|بدون|بعد)(?!\w)|\sو(?=\w)")


_TAXED = re.compile(r"(?i)\b(?:with|incl\w*\.?(?: of)?)\s+(?:the |all )?(?:\d+(?:\.\d+)?\s?%\s+)?(?:sales )?(?:vat|tax\w*)\b|\b(?:vat|tax)\s+(?:is )?included|(?:شامل\w*|مع)\s+(?:ال)?ضريب")


def about_total(docs: list, c: SF.Claim, reply: str, everything: set, old, unless: re.Pattern):
    """What the lines of the total say about this claim: True (it is right), (document, fact) that it gets wrong, or
    None when it is not about the total."""
    own = subject(c.sentence)
    says = bool(TOTAL.search(S.plain(c.sentence)))
    asks = bool(TOTAL.search(S.plain(c.asked)))
    if not says and not c.aside and (own or subject(c.asked)):
        return None
    lines = [(d, f) for d in docs for f in totals(d) if SF.same_kind(c.n, f.n) or c.n.cur and not f.n.cur and not f.n.unit and not f.n.noun]
    if any(SF._equal(c.n, f.n, c.loose) for _d, f in lines):
        return True
    parts = set().union(*(g.part for d in docs for g in SF.facts(d)[0] if SF.same_kind(c.n, g.n))) - _FREE
    if not lines or not (says or asks and not own or c.aside and not own & SF._wide(parts)) or SF.missing(own, everything) or SF._says(SF._ANOTHER, re.sub(r"(?i)\b(?:final|orders?)\b", " ", c.sentence), {"total"}) \
            or SF.strangers(c.sentence, everything) or any(SF._says(unless, c.sentence, f.whole) for _d, f in lines):
        return None
    same = [g for d in docs for g in SF.facts(d)[0] if SF.same_kind(c.n, g.n) and SF._equal(c.n, g.n, 0.0)]
    stands = bool(same)
    if says and not own and len(lines) == 1 and same and _TAXED.search(S.plain(c.whole)) and not _OUT.search(c.whole) \
            and all(_OUT.search(g.text) or re.search(r"(?i)\bsub-?total|\bnet\b", g.text) for g in same):
        return lines[0]                                       # "the total including VAT" with the number of the line without it
    if own and stands:
        return None
    d, f = max(lines, key=lambda x: SF.slip(c.n, x[1].n.value))
    look = SF.BEFORE if old(d) else SF.slip(c.n, f.n.value)
    if look < SF.SWAP:                                        # no slip of the pen: only a plain answer to a plain question
        values = {x.n.value for _d, x in lines}
        if len(values) > 1 or not c.alone or own or c.aside or subject(c.asked) or not (asks or re.search(r"(?i)\bhow much\b|كم", c.asked)) \
                or SF.CHANGES.search(S.plain(c.before + " " + c.asked)) or _CHANGED.search(c.before + " " + c.asked) \
                or SF.content(reply) & parts or not 0.2 < c.n.value / (f.n.value or 1) < 5 or len(S.numbers(c.sentence)) > 1:
            return None
    if not stands and (SF.derived(c.n, list(S.numbers(f.text)), c.around, look >= SF.SWAP) or summed(docs, c, f)):
        return None
    return d, f
