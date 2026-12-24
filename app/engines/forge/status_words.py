"""What a status says: "On track", "Delivered, five months late", "0 overdue", "معرضة للخطر".

A status is read as a person reads it, all of it:
- the first words give the verdict, and what follows can only take it down: "Complete, 20% over budget" and
  "Closed - lost" are bad news, and "On track, but the permit is open" is a warning;
- a "not", a zero or a "nearly" before the word turns it: "Not on track", "0 overdue", "Mostly on track";
- what is over does not count: "Was delayed, now on track", "Complete, all delays resolved".
A text that is no status, or whose verdict is not plain, gives None: no verdict is better than a wrong one.

Arabic is compared without vowel signs, hamza forms and "the", and every word takes its feminine and plural endings,
since a project is masculine and an initiative feminine. Used by meaning.py, which holds the colours and the marks."""
from __future__ import annotations

import re

_AR = re.compile(r"[\u0600-\u06ff]")
_AR_MAP = str.maketrans("أإآٱىة،؛٠١٢٣٤٥٦٧٨٩", "اااايه,;0123456789")


def plain_arabic(t: str) -> str:
    """Arabic as it is compared: "المتأخّرة" is "متاخره". Other text is returned as it is. Patterns go through it too."""
    if not _AR.search(t):
        return t
    t = re.sub(r"[\u064b-\u0652\u0640]", "", t)
    return re.sub(r"(?<!\w)(و?)ال(?=\w{3})", r"\1", t).translate(_AR_MAP)      # not "الآن", "إلى" or "إلغاء"


def _forms(words: str) -> str:
    """Every one of these Arabic words in its masculine, feminine, dual and plural form."""
    return rf"(?:{plain_arabic(words)})(?:ه|ين|ون|ات|ان|ا)?"


_BARE = {                                                  # the whole name or cell, or one part of it
    "good": r"green|complete|completed|done|finished|delivered|achieved|met|pass|passed|positive|healthy|resolved|closed|"
            r"compliant|better|good|excellent|improved|improving|recovered|ahead|won|agree|satisfied|promoters?|favou?rable|"
            r"approved|accepted|successful|paid|settled|wins?|low risk|passed (?:the )?(?:audit|inspection|tests?|review|gate)|"
            r"no (?:(?:major|open|serious|new|known) )?(?:issues?|delays?|risks?|problems?|concerns?|defects?|findings?)|"
            r"خضراء|تمت? (?:تسليم|انجاز|اكمال|استلام|حل|اغلاق|اعتماد)|" +
            _forms("أخضر|مكتمل|منجز|إيجابي|أفضل|تحسن|تحسنت|ملتزم|متحقق|محقق|جيد|ممتاز|ناجح|مغلق|سليم|موافق|راض|راضي|معتمد|مقبول"),
    "warn": r"amber|yellow|orange|fair|partial|partly|partially met|partly met|mixed|watch|caution|slipping|(?:medium|moderate|some) risk|"
            r"صفراء|جزئيا|" + _forms("أصفر|برتقالي|كهرماني|جزئي"),
    "bad": r"red|late|bad|poor|missed|not met|fail|failed|negative|worse|worsened|worsening|deteriorated|deteriorating|declined|declining|"
           r"blocked|critical|lost|behind|disagree|dissatisfied|detractors?|adverse|unfavou?rable|rejected|cancell?ed|abandoned|"
           r"terminated|inadequate|unsatisfactory|unacceptable|breached|in breach|overspent|unpaid|damaged|defective|faulty|loss(?:es)?|high risk|"
           r"(?:failed|missed) (?!to )\w+|"
           r"حمراء|ملغاه|" +
           _forms("أحمر|متأخر|متعثر|سلبي|أسوأ|تراجع|تراجعت|تأخر|تأخرت|حرج|ضعيف|سيئ|سيء|فاشل|راسب|ملغي|ملغى|مرفوض|متوقف|خاسر|غير ملتزم"),
    "quiet": r"grey|gray|neutral|in progress|in process|ongoing|under way|underway|started|not (?:yet )?started|yet to start|not (?:yet )?due|"
             r"not yet|planned|scheduled|upcoming|pending|awaiting|on hold|paused|suspended|deferred|postponed|withdrawn|open|to do|draft|proposed|"
             r"in review|under review|in transit|stable|unchanged|no change|flat|(?:about )?the same|same|passives?|neither|drawn?|tied?|"
             r"incomplete|no (?:decision|sale|award|bid|deal|order)|بدون تغيير|" + 
             _forms("رمادي|محايد|مستقر|معلق|مؤجل|مخطط|مجدول|مفتوح|جار|جاري|غير مكتمل") + "|" + plain_arabic("لم (?:ي|ت)(?:كتمل|بدأ|نجز|نته)(?: بعد)?") + "|",
    "blue": r"blue|زرقاء|ازرق"}
# nothing to report: no level of a scale by itself, so it never makes one
NOTHING = (r"other|others|unknown|not known|not reported|no report|no data|no status|no answer|no reply|no response|no opinion|no view|"
           r"don['’]?t know|do not know|not sure|undecided|not (?:rated|assessed|applicable|available|measured|stated|given|recorded|scored)|unrated|"
           r"unassigned|unanswered|unspecified|missing|n/?a|none|" +
           plain_arabic(r"أخرى|غير (?:معروف|محدد|متاح|متوفر|مصنف|مقيم)ة?|لا (?:توجد|يوجد|تتوفر|تتوافر) (?:بيانات|رد|إجابة)|لا (?:ي|ت)نطبق|"
                        r"لا أعرف|لا رأي|لم (?:ي|ت)(?:بلغ|قيم|حدد)(?: عنها| عنه)?|بدون بيانات"))
_BARE["quiet"] += NOTHING
_PHRASE = {                                                # said of nothing but a status: other words may follow
    "good": r"on[ -]track|on[ -]time|on schedule|on budget|under budget|within budget|on target|on plan|ahead of (?:plan|schedule)|" +
            plain_arabic(r"(?:على|في) المسار(?: الصحيح)?|(?:في|ضمن|حسب) (?:الموعد|الجدول|الميزانية|الخطة)(?: المحدد)?|قبل الموعد(?: المحدد)?"),
    "warn": r"at[ -]risk|needs? attention|(?:minor|some|small|slight) (?:delay|issue)s?|" +
            plain_arabic(r"(?:معرض|معرضا|معرضة|عرضة|معرضين|معرضون) ?للخطر|في خطر|(?:ي|ت)حتاج (?:إلى )?(?:انتباه|متابعة|اهتمام|تدخل)|تأخر بسيط|تأخير بسيط"),
    "bad": r"off[ -]track|delayed|overdue|over budget|behind (?:plan|schedule|target)|non[ -]?compliant|" +
           plain_arabic(r"خارج المسار|متأخرات|(?:فوق|تجاوز|تجاوزت) (?:الميزانية|الموعد)|بعد الموعد(?: المحدد)?|") + _forms("متأخر"),
    "quiet": r"in progress|under way|not (?:yet )?started|on hold|awaiting|pending|waiting (?:for|on)|(?:not (?:yet )?)?due (?:in|on|by|at)|" +
             plain_arabic(r"قيد (?:التنفيذ|الإنجاز|المراجعة|العمل|الدراسة|الإعداد|التقدم)|(?:جار|جاري|جارية) (?:التنفيذ|العمل|الإعداد)|بانتظار|في انتظار")}
COLOUR = {"green", "amber", "yellow", "orange", "red", "blue", "grey", "gray", *map(plain_arabic, (
    "أخضر", "خضراء", "أصفر", "صفراء", "برتقالي", "برتقالية", "كهرماني", "أحمر", "حمراء", "أزرق", "زرقاء", "رمادي", "رمادية"))}
AMBER = {"amber", "yellow", "orange", *map(plain_arabic, ("أصفر", "صفراء", "برتقالي", "برتقالية", "كهرماني"))}
_FULL = {k: re.compile(rf"(?i)(?:{rx})") for k, rx in _BARE.items()}
_SAID = {k: re.compile(rf"(?i)(?<!\w)(?:{rx})(?!\w)") for k, rx in _PHRASE.items()}

_STRONG = re.compile(r"(?i)^(?:very|strongly|highly|extremely|severely|seriously|fully|completely|totally)\s+|\s+(?:جدا|بشده)$|(?<=^not )at all\s+")
_WEAK = re.compile(r"(?i)^(?:fairly|somewhat|rather|quite|moderately)\s+(?=(?:dis)?(?:satisfied|agree)|good|poor|better|worse|positive|negative|improved)")
_GRADE = re.compile(r"(?i)^(?:(?P<mid>med|medium|moderate|متوسطه?)|(?P<high>critical|extreme|very high|high|severe|(?:مرتفع|عالي|حرج)ه?(?: جدا)?)|"
                    r"(?P<low>very low|low|minor|منخفضه?(?: جدا)?))$")

_NOT = r"not|no longer|never|unlikely|far from|nowhere near|rarely|seldom|cannot|none|nothing|nobody|no(?!\.?\s*\d)|without|\w+n['’]t|isnt|arent|wasnt|ليس|ليست|ليسوا|غير|لم|لن|بدون|بلا|لا(?!\s+[يت]زال)"
_NEGATED = re.compile(rf"(?i)(?<!\w)(?:و?(?:{_NOT}))(?!\w)")
_NEARLY = re.compile(r"(?i)\b(?:nearly|almost|barely|hardly|partly|partially|mostly|largely|broadly|just about|all but|most|"
                     r"not (?:fully|quite|entirely|all|always))\b|تقريبا|بالكاد|معظم|(?<!\w)غالبا")
_SLIGHTLY = re.compile(r"(?i)\b(?:slightly|a little|a bit|marginally|somewhat|minor)\b|قليلا|(?<!\w)طفيف")
_PAST = re.compile(r"(?i)\b(?:was|were|had been|previously|formerly|once|used to be|until recently|earlier|initially)\b|(?<!\w)كانت?(?!\w)|سابقا")
_NOW = re.compile(r"(?i)\b(?:is |are )?now\s+(?!$)|(?<!\w)(?:الان|حاليا)\s+")
# not complete is open, not failed
_OPEN = r"complete|completed|done|finished|delivered|closed|resolved|approved|accepted|paid|settled|" + _forms("مكتمل|منجز|مغلق")
_SAID_BAD = r"late|behind|blocked|red|delayed|overdue|compliant|" + _forms("متأخر|متعثر")
_STEADY = r"stable|unchanged|no change|flat|(?:about )?the same|same|neutral|n/?a|none|other|" + _forms("مستقر")
ACTIVE = re.compile(r"(?i)(?<!\w)(?:in progress|in process|ongoing|under ?way|in review|under review|in transit|قيد|جار|جاري|جاريه)(?!\w)")

_COUNT = {w: n for n, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_N = r"(?:\d[\d.,]*|" + "|".join(_COUNT) + r"|nil|صفر)"
_COUNTED = re.compile(rf"(?i)^(?P<few>(?:only|just|merely)\s+)?(?P<n>{_N})(?!\s*(?:-|–|to)\s*\d)\s*(?P<pct>%|per ?cent)?"
                      rf"(?:\s+(?:out of|of|من|من اصل)\s+(?:the\s+)?(?P<all>{_N}))?(?:\s+[^\W\d]+){{0,3}}\s*$")
_ZERO = re.compile(rf"(?i)(?<![\w.,-])(?:0+(?:[.,]0+)?|zero|nil|صفر)(?![\w.,]|\s*(?:-|–|to)\s*\d)\s*%?"
                   rf"(?:\s+(?:out of|of|من|من اصل)\s+{_N})?(?:\s+[^\W\d]+){{0,3}}\s*$")
_FEW = re.compile(r"(?i)^(?:only|just|few|a few|some|several|half)\b|^(?:بعض|نصف|فقط)(?!\w)")

# what follows the verdict ("Delivered, five months late"): the news in it, and what makes it no news
_BUT = re.compile(r"(?i)(?<!\ball)[\s,;.]+(?:but|although|though|however|albeit|except(?: for)?|apart from|aside from|و?لكن(?:ه|ها|هم)?|باستثناء|عدا)\s+")
_CUT = re.compile(r"\s*(?:[:;()\[\]–—|]|,(?!\d))\s*|\s+-+\s+|\.\s+")
_ENDED = (r"lost|cancell?ed|rejected|refused|abandoned|terminated|blocked|stopped|halted|failed|missed|withdrawn|breached|overspent|unsafe|" +
          _forms("مرفوض|ملغي|ملغاة|متوقف|فاشل"))
_BAD_NEWS = re.compile(
    r"(?i)(?<![\w-])(?:(?<!in )(?<!until )(?<!since )(?<!from )(?<!of )late(?=$|\s+(?:by|on|and|with|again|for|to|delivery|finish|completion|handover|opening)\b)|"
    r"delays?(?=$|\s+(?:of|to|in|on|at|from|by|with|and)\b)|delayed|overdue|past due|behind(?=$|\s+(?:plan|schedule|target|time|on|by|the)\b)|"
    r"(?:over|above)[ -](?:the |its |their )?(?:budget|cost|estimate|schedule)s?|over-?spen[dt]|over-?runs?|overran|over-?spending|"
    r"(?:after|past) (?:the |its )?(?:deadline|due date|target date)|(?:below|short of|under) (?:the |its )?(?:target|plan|standard|forecast)|"
    r"to (?:miss|overrun|slip|fail)|"
    rf"(?:{_ENDED})$|^(?:{_ENDED})(?![\w-])|" +
    plain_arabic(r"تأخير|تأخر|بتأخير|متأخر\w*|(?:فوق|تجاوز|تجاوزت|أعلى من) (?:الميزانية|الموعد)|خسارة") + r")(?!\w)")
_WARN_NEWS = re.compile(r"(?i)\b(?:in dispute|disputed|slipping|at risk|unpaid|unsigned|"
                        r"with (?!no |zero |0 )(?:\w+ )?(?:defects?|snags?|issues?|conditions?|reservations?|problems?|gaps?|exceptions?|delays?)|"
                        r"(?:defects?|snags?|issues?|problems?|gaps?) (?:open|remain\w*|outstanding))\b")
_NOT_YET = re.compile(r"(?i)\bnot (?:yet |fully )?(?:paid|accepted|approved|signed(?: off)?|tested|certified|confirmed|resolved|fixed|settled)\b")
_GOOD_NEWS = re.compile(r"(?i)\b(?:early|earlier|ahead|cheaper|faster|(?:below|under) (?:the |its )?(?:budget|cost|estimate))\b|مبكرا")
_MENDED = re.compile(r"(?i)\b(?:resolved|fixed|recovered|cleared|paid|settled|solved|repaired|corrected|made up|caught up|absorbed|avoided|prevented|"
                     r"waived|despite|fewer|less|fell|reduced|cut|down)\b|رغم|معالج|تجنب")


def _mended(t: str) -> bool:
    m = _MENDED.search(t)
    return bool(m) and not _NEGATED.search(t[:m.start()])


# "Amber to green", "Turned red"
_MOVED = re.compile(r"(?i)^(?:(?:turned|gone|went|back to|moved to) |(?:from )?(?P<was>\S.*?)\s*(?:\bto\b|→|->|(?<!\w)الي(?!\w))\s*)(?P<to>\S+)$")
_ENDS_LATE = re.compile(r"(?i)^(?:\w+\s+){0,3}(?:days?|weeks?|months?|quarters?|years?|hours?|minutes?|"
                        r"running|still|too|already|badly|well|slightly) (?:late|behind)$")
_BEGINS = re.compile(rf"(?i)^(?P<w>{_OPEN}|achieved|met|pass|passed|won|good|open|planned|ongoing)\s+(?P<rest>\S.*)$")

# "Cancelled by the client", "Approved by the board", "Scheduled for May". Not "Won by a rival" or "Closed for repairs"
_WITH_MORE = re.compile(
    r"(?i)^(?:(?P<good>(?:completed|finished|delivered|approved|accepted|paid|settled|resolved|won|closed) (?:in|on|at|since)|(?:approved|accepted) by|"
    r"(?:completed|finished|delivered|resolved) (?:to|with|after|from))|"
    r"(?P<bad>(?:cancell?ed|rejected|refused|blocked|terminated|abandoned|failed|missed|lost|unpaid) (?:in|on|at|by|to|after|for|due|because|over|since))|"
    r"(?P<quiet>(?:planned|scheduled|postponed|deferred|paused|suspended|withdrawn|under review|in review) "
    r"(?:in|on|by|for|until|since|to|after|pending|from|at)))\s+(?P<rest>\S.*)$")

_WORST = ["bad", "warn", "quiet", "good", "blue"]


def _worst(kinds):
    return min(filter(None, kinds), key=_WORST.index, default=None)


def _full(t: str):
    return next((k for rx in (_FULL, _SAID) for k, p in rx.items() if p.fullmatch(t)), None)


def _number(w) -> float:
    w = str(w).lower()
    if w in _COUNT or w in ("nil", "صفر"):
        return _COUNT.get(w, 0)
    whole, *part = w.replace(",", "").split(".")
    return float(f"{whole or 0}.{''.join(part) or 0}")


def _none_of(before: str) -> bool:
    """A count of nothing before the word: "0 overdue", "Zero actions overdue", "0 of 12 late", "with 0 delays"."""
    return bool(_ZERO.search(before))


def _turned(k: str, before: str, word: str):
    """The level of a status word after the words before it: "not" or a zero turns it round, "nearly" leaves it a warning."""
    if _PAST.search(before):
        return None
    if _NEARLY.search(before):
        return None if k != "good" else "quiet" if re.fullmatch(_OPEN, word, re.I) else "warn"
    if _SLIGHTLY.search(before) and k == "bad":
        return "warn"
    if _NEGATED.search(before) or _none_of(before):
        if k == "good":
            return "quiet" if re.fullmatch(_OPEN, word, re.I) else "bad"
        return "good" if k in ("warn", "bad") else None
    m = _COUNTED.match(before)
    if k == "good" and m:                                  # "12 of 12 on track" is good, "9 of 12 on track" is not all of it
        n, of = _number(m.group("n")), 100.0 if m.group("pct") else _number(m.group("all")) if m.group("all") else None
        if re.fullmatch(_OPEN, word, re.I) and of and n < of:
            return "quiet"                                 # "50% complete" is still under way
        return None if m.group("few") else k if of is None or n >= of else None if m.group("pct") else "warn"
    if k == "good" and _FEW.match(before):
        return None
    return k


def _spoken(t: str):
    """The level of a status said among other words: "Projects on track", "Not yet on schedule", "No longer delayed"."""
    got = []
    for k, rx in _SAID.items():
        for m in rx.finditer(t):
            before = t[:m.start()]
            if not before.strip():                         # "at risk of being delayed" is at risk, "on track with minor issues" is not quite
                return _down(k, [_news(t[m.end():])])
            if m.end() == len(t) and len(t.split()) <= 6 or _NEGATED.match(t) or _COUNTED.match(before):
                got.append(_turned(k, before, m.group(0)))
    m = re.match(rf"(?:.*\s)?(?:{_NOT})\s+(?:yet\s+|longer\s+|been\s+|be\s+|fully\s+|quite\s+|very\s+|an?\s+)?(\S.*)$", t, re.I)
    if not got and m:                                      # "not compliant", "not achieved", "no longer late"
        k = _full(m.group(1))
        if k == "good" or k in ("warn", "bad") and re.fullmatch(_SAID_BAD, m.group(1), re.I):
            got.append(_turned(k, t[:m.start(1)], m.group(1)))
    return None if None in got else _worst(got)


def _news(t: str):
    """The bad news in what follows a verdict ("five months late", "20% over budget"), if there is any."""
    t = t.strip()
    if _NOT_YET.search(t):
        return "warn"
    if not t or _mended(t) or _PAST.search(t):
        return None
    for k, rx in (("bad", _BAD_NEWS), ("warn", _WARN_NEWS)):
        m = rx.search(t)
        if m and not (_NEGATED.search(t[:m.start()]) or _none_of(t[:m.start()])):
            return "warn" if _SLIGHTLY.search(t[:m.start()]) else k
    return None


def _down(k, after: list):
    """A verdict after what was said behind it: good news and work in progress can turn out worse, a named warning stays."""
    return _worst([k, *(a for a in after if a in ("bad", "warn"))]) if k in ("good", "quiet") else k


def _one(t: str):
    """The level of one part, without a comma or a "but" in it."""
    k = _full(t) or _spoken(t)
    if k:
        return k
    m = _MOVED.match(t)
    if m and _full(m.group("to")) and (not m.group("was") or _full(m.group("was"))):
        return _full(m.group("to"))
    m = _BEGINS.match(t)                                   # "Delivered five months late", "Closed lost"
    if m and not _PAST.search(m.group("rest")):
        said = _full(m.group("rest")) or _spoken(m.group("rest")) or _news(m.group("rest"))
        if said in ("bad", "warn") or said and said == _full(m.group("w")):
            return said
    count, _, word = t.rpartition(" ")
    if (_COUNTED.match(count) or re.fullmatch(_NEARLY, count)) and _full(word) in ("good", "bad"):     # "0 late", "6 late", "12 of 12 complete"
        return _turned(_full(word), count, word)
    m = _WITH_MORE.match(t)
    if m:
        k = next(g for g in ("good", "bad", "quiet") if m.group(g))
        return _down(k, [_news(t[len(m.group(k).split()[0]):])])
    if _ENDS_LATE.match(t) and _news(t):                   # "Two weeks late", "One week behind"
        return _news(t)
    return None


def _after(t: str):
    """What a later part says, a verdict or news."""
    t = t.strip()
    if _NOT_YET.search(t):
        return "warn"
    if not t or _mended(t) or _PAST.search(t):
        return None
    return _full(t) or _spoken(t) or _news(t) or _one(t) or ("good" if _GOOD_NEWS.search(t) else None)


def _said(t: str):
    now = _NOW.search(t)
    if now:                                                # "Was delayed, now on track": what holds today
        k = _said(t[now.end():])
        if k or _PAST.search(t[:now.start()]):
            return k
        t = t[:now.start()].rstrip(" ,;:-")
    if not t.strip():
        return None
    but = [[p for p in _CUT.split(x) if p.strip()] for x in _BUT.split(t)]
    parts = [p.strip() for x in but for p in x]
    if not parts:
        return None
    first, rest, turn = _one(parts[0]), [_after(p) for p in parts[1:]], len(but) > 1
    if first is None:                                      # "Costs are fine but behind schedule"
        return _worst([_one(p) for p in parts]) if turn else None
    if turn and first == "warn":
        return _worst([first, *rest])
    if first == "good":
        if re.match(r"(?i)(?:met|achieved)\b", parts[0]):  # "Met, 3% below target": a measure that should be low
            rest = [None if re.search(r"(?i)\b(?:below|under)\b", p) else x for p, x in zip(parts[1:], rest)]
        k = _down(first, rest)
        if k == "good" and turn and "good" not in rest:    # "On track, but the permit is open"
            return "warn"
        if k == "good" and any(r == "quiet" and _FULL["quiet"].fullmatch(p) and not re.fullmatch(_STEADY, p, re.I) for p, r in zip(parts[1:], rest)):
            return "quiet"                                 # "Closed - no decision"
        return k
    if first == "quiet":
        k = _down(first, rest)
        return "good" if k == "quiet" and ACTIVE.search(parts[0]) and any(_SAID["good"].search(p) and r == "good" for p, r in zip(parts[1:], rest)) else k
    return first


def words_of(v: str) -> str:
    """A name or cell as it is compared: one space, plain Arabic, no closing full stop."""
    return re.sub(r"\s+", " ", plain_arabic(str(v))).strip()


def read(v: str):
    """("good" | "warn" | "bad" | "quiet" | "blue", strong) of a name or cell without its mark, or None."""
    t = words_of(v)
    strong = bool(_STRONG.search(t))
    t = _WEAK.sub("", _STRONG.sub("", t))
    if not t or len(t) > 90:
        return None
    k = _full(t)
    two = re.fullmatch(r"([^\W\d]+)\s*[/-]\s*([^\W\d]+)", t)
    if not k and two and {x.lower() for x in two.groups()} <= COLOUR:            # "Amber/Red"
        k = _worst([_full(x) for x in two.groups()])
    k = k or _said(t)
    return (k, strong) if k else None


def graded(v: str, polarity: int):
    """read() of high, medium or low, where high is good (1) or bad (-1)."""
    m = _GRADE.match(_CUT.split(words_of(v), maxsplit=1)[0].strip())
    if not m or not polarity:
        return ("quiet", False) if polarity and re.fullmatch(NOTHING, words_of(v), re.I) else None      # "Not rated"
    if m.group("mid"):
        return "warn", False
    return ("good" if bool(m.group("high")) == (polarity > 0) else "bad"), bool(re.search(r"(?i)^(?:very|critical|extreme)|جدا|حرج", m.group(0)))


def is_grade(v: str) -> bool:
    return bool(_GRADE.match(words_of(v)))


# ------------------------------------------------------------------ late beside cancelled
_CANCELLED = re.compile(r"(?i)\bcancell?ed\b|(?<!\w)ملغ(?:ي|اه|يه)(?!\w)")
_LATE = re.compile(r"(?i)\b(?:late|delay\w*|overdue|behind)\b|(?<!\w)(?:متاخر|تاخ)")


def beside_worse(kinds: list, texts: list) -> list:
    """Late is the middle of the scale where something was cancelled: "On time, Delayed, Cancelled" is green, amber, red."""
    if "warn" in kinds or not any(k == "bad" and _CANCELLED.search(words_of(t)) for k, t in zip(kinds, texts)):
        return kinds
    return ["warn" if k == "bad" and _LATE.search(words_of(t)) and not _CANCELLED.search(words_of(t)) else k for k, t in zip(kinds, texts)]
