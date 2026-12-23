"""Is a message that asks for a zip understood to its last word? Only then may the app choose the files itself.

A person can say "but not the salary notes" in more ways than any list holds, and a wrong guess puts a private file in a zip
that is sent on. So nothing here looks for the ways to say no. It is the other way round: every word that says what goes in
has to be known (a plain word for "these files", or a word of a file's name), and everything beside it has to be a job of a
known kind. One word too many, and the choice is the model's: its zip stays as it is and it gets no note about one."""
from __future__ import annotations

import re

from meshpool_harness import bundle as B
from meshpool_harness import bundle_which as BW

# What may stand in the request for the zip itself, beside the names of the files
_PART = set((
    "the a an my your our all both of these those them em it this and with plus also too as well in into to for me us i we you up "
    "zip archive compress bundle pack package file files folder document documents doc docs everything lot whole entire each "
    "put make create give send get want need have like download export save prepare build do turn convert place collect combine "
    "wrap group deliver share return store gather move hand let us let's design write "
    "one two three four five six seven eight nine ten single compressed format "
    "version versions result results output outputs thing things ones above created made "
    "generated wrote written built did just only simply nothing else alone together now again please pls kindly thanks thank "
    "tonight today asap quick quickly real once go here back so far chat conversation from containing "
    "can could would will d ve attached attachment attachments uploaded "
    "هذه هذي هاي هذول هاذي تلك دي هذين هذا الملف الملفات الملفين المستند المستندات المستندين الوثائق الرسائل الرسالتين التقارير الاثنين "
    "كل جميع كلها كلهم كلا كليهما جميعها شيء شي شئ حاجه ملفاتي ملف ملفات واحد واحده مضغوط ارشيف مجلد زيب لي لنا لو سمحت من فضلك رجاء "
    "الان في داخل الي معا كلاهما المرفق المرفقه المرفقات ثم اريد احتاج فقط بس اضغط ضغط تضغط ازيب ارسل ارسلي ابعث ابعت اعطني اعطيني عطني هات "
    "نزل حمل احفظ صدر ضع حط اجمع اعمل نسخه النسخه النسخ النسختين نسخ الاصدار الاصدارات").split()) | BW.CHOICE
_PLAIN = re.compile(rf"(?:{B._NOUN})", re.I)
# Beside the zip: words that keep something back, or that state a thing about a file. Then the job is not just a job.
_HOLD = re.compile(
    r"\b(?:not|no|non|never|none|nor|nobody|without|except\w*|exclud\w*|exclusive|skip\w*|omit\w*|minus|ignor\w*|leav\w*|left|out|remov\w*|"
    r"delet\w*|drop\w*|strip\w*|apart|aside|away|but|only|unless|besides|beside|private\w*|confidential\w*|secret\w*|sensitive|"
    r"hid(?:e|den)|keep\w*|kept|stay\w*|hold\w*|withh\w+|later|separate\w*|instead|rather|other than|rest|remaining|myself|"
    r"is|are|was|were|isn|aren|should\w*|must\w*|shall|has|have to|belongs?|sure|certain|careful|bar|save for|avoid\w*|forget)\b|n't\b|"
    r"(?<!\w)و?(?:لا|ولا|بلا|بدون|دون|سوي|عدا|الا|باستثناء|ليس|ليست|لم|لن|ما|فقط|بس|خاص\w*|سري\w*|سر|خل\w*|اترك\w*|استثن\w*|تجاهل\w*|احذف\w*|شيل\w*|"
    r"ابق\w*|يبقي|تبقي|ماعدا|(?:من|ب) ?غير|بغير|لكن|الباقي|باقي|لاحقا|يجب|مو|مش)(?!\w)", re.I)
# Files by who made them or when, or by what they are like: that is a choice no name answers
_BY = re.compile(r"\bi(?:'ve| have)?(?: just)? (?:made|wrote|created|built|did)\b|\bfrom to(?:day|night)\b|(?<!would )(?<!'d )(?<!also )(?<!really )\blike\b", re.I)
_FINE = re.compile(r"\bwhat(?:'s| is| are)? (?:in|inside) (?:it|them|there|the (?:zip|files?))(?: is| are)?\b|"
                   r"\bwithout (?:changing|touching|altering|losing)\b|\bnothing else\b", re.I)
_COURTESY = set(("hi hello hey ok okay great good nice perfect excellent super cool wow thanks thank you so much very lovely all fine done "
                 "yes yep please pls these those they it files file documents both everything look looks work job that's that this well now "
                 "شكرا جزيلا مرحبا اهلا تمام ممتاز رائع جميل جيد نعم طيب من فضلك لو سمحت").split())
# A job of its own that makes or changes files, said before the zip or after it
WORK_NEW = (rf"(?:{B.MAKE_NEW}|finish|complete|compose|prep|put together|draw|merge|combine|join|unite|redesign|remake|recreate|fill in|"
            r"plan|calculate|design)")
WORK_FROM = rf"(?:{B.MAKE_FROM}|revise|polish|improve|proofread|format|reformat|expand|extend|adapt|adjust|replace|duplicate|copy)"
_NEEDS = r"(?:i|we)(?: would|'d)?(?: also| now)? (?:need|want|like|require) (?:(?:an?|some|new|another|more|" + B._NUM + r")\b)"
_WANTED = re.compile(_NEEDS, re.I)
_AR_WANTED = re.compile(r"(?:اريد|احتاج|ابغي|عايز|بدي)(?!\w)", re.I)
_WORK = re.compile(rf"(?:{WORK_NEW}|{WORK_FROM})\b|{_NEEDS}|(?:{B.AR_NEW}|{B.AR_FROM})(?!\w)|(?:اريد|احتاج|ابغي|عايز|بدي)(?!\w)", re.I)
# ... and what is done with the zip or told to the person; about a file by its name these would be a second choice of files
_AFTER = re.compile(r"(?:send|e-?mail|share|give|save|upload|post|name|call|show|hand|forward)(?: (?:me|us))? (?:it|them|that|these|everything|"
                    r"the (?:zip|file|archive|result|link))\b|(?:tell|explain|show|give|send|let) (?:me|us)\b|(?:change|set) (?:the|its) name\b|"
                    r"(?:rename|name|call|save) (?:it|the (?:zip|file|archive))\b|(?:explain|read|check|review|summari[sz]e|compare)\b|"
                    r"(?:ارسل|ابعث|سم|احفظ)\w*(?:ها|ه|هم)(?!\w)", re.I)
_LINK = re.compile(r"(?:\W|\b(?:and|then|but|so|also|just|only|simply|please|pls|now|next|first|finally|afterwards|after that|kindly|just|once done|"
                   r"(?:can|could|would|will) you|i need you to|i want you to|i'd like you to|i (?:want|need) to|i'd like to|go ahead and|let's|help me)\b|(?<!\w)(?:و|ثم|ف|بعدها|ايضا)(?!\w))*", re.I)
_SO_THAT = re.compile(r"\b(?:so(?: that)? (?:i|we) can|(?:for|to)) (?:e-?mail|send|share|download|forward|upload|print|keep|attach)(?:ing)?"
                      r"(?: (?:it|them|these|everything))?(?: (?:on|over|off|around|easily|together))*(?P<to> to (?:(?:my|the|our) )?\w+)?$|"
                      r"\bfor (?P<whom>(?:[\w'-]+ ?){1,4})$", re.I)
_ALL_OF = re.compile(r"\b(?:every\w*|all|lot)\b|كل|جميع", re.I)
_OWN_ACT = re.compile(r"\b(?:i|we)(?: \w+)? (?:need|have|want|got|ought|plan) to (?:send|give|share|e-?mail|hand|deliver|submit)\b", re.I)
_PRONOUN = re.compile(r"\W*(?:(?:zip|bundle|pack|archive|compress|package|put|send|just|only|please|up|me|all(?: of)?)\s+)*"
                      r"(?:them|'?em|it|this|these|those|both|هذه|هذي|تلك|هذه الملفات|هذه المستندات)(?: (?:two|three|four|five|six|\d+))?"
                      r"(?: (?:files|documents|all|both|up|together|please|now))*\W*$", re.I)


def holds_back(text: str) -> bool:
    return bool(_HOLD.search(B._plain(text)))


def _strip(text: str, names) -> str:
    """The text without the full names of files, and without the name of a zip."""
    t = B._plain(text).casefold()
    for n in sorted({B._plain(n).casefold() for n in names}, key=len, reverse=True):
        t = t.replace(n, " \u25a1 ")
    t = re.sub(r"[\"'\u201c\u201d]?(?:in|into|as|to|called|named)? ?[\"'\u201c\u201d]?[^\s,;:\"'<>|]+\.zip\b[\"'\u201c\u201d]?", " ", t)
    return B.FILE_RX.sub(" \u25a1 ", t)              # a name no file has: _pick sees to it


def _tokens(t: str) -> list[str]:
    return re.findall(r"[^\W_]+", t)


def _part_known(part: str, fits) -> bool:
    t = B._INTO_ZIP.sub(" zip ", part)
    m = _SO_THAT.search(t.rstrip(" .!,"))
    # "zip these for Sara": who gets it. "everything for Sara" may be a choice of files
    whom = m and " ".join(x or "" for x in m.group("to", "whom"))
    if m and not (m.group("whom") and _ALL_OF.search(t)) and not _HOLD.search(whom) and not any(
            fits(w) or _PLAIN.fullmatch(w) for w in _tokens(whom)):
        t = t[:m.start()]
    if _BY.search(t) or _HOLD.search(re.sub(r"\b(?:only|nothing else)\b|(?<!\w)(?:فقط|بس)(?!\w)", " ", t)):
        return False
    if re.search(r"(?<!\w)[-\u2013\u2014~=<>^*/(\[](?=\s*\w)|\w[~=<>^*/]", t):
        return False                                 # "zip these - salary notes"
    for w in _tokens(t):
        bare = re.sub(r"^(?:و|ف|ب|ل|ك)(?=\w{3})", "", w)
        if BW.bare(w) in BW.CHOICE:
            continue
        stem = re.sub(r"(?:هما|هم|ها|هن)$", "", bare)
        if not (w.isdigit() or w in _PART or bare in _PART or stem in _PART or _PLAIN.fullmatch(w) or fits(w)):
            return False
    # "zip these, salary notes ...": all of them, and then one of them by its name. Which is it?
    bits = [b for b in re.split(r"\b(?:and|with|plus)\b|[,&+;\u060c]| و(?=\u25a1)", t) if b.strip()]
    if len(bits) > 1 and any(_PRONOUN.fullmatch(b) for b in bits):
        return not any("\u25a1" in b or any(fits(w) and w not in _PART for w in _tokens(b)) for b in bits if not _PRONOUN.fullmatch(b))
    return True


def _polite(c: str) -> bool:
    return all(w in _COURTESY for w in _tokens(c))


def _job(c: str, after: bool) -> bool:
    c = _FINE.sub(" ", c[_LINK.match(c).end():])
    if not c.strip() or _polite(c):
        return True
    return bool(_WORK.match(c) or (after and _AFTER.match(c))) and not _HOLD.search(c)


def _head_jobs(head: str) -> list[str]:
    return [c for c in B._clauses(head) if c[_LINK.match(c).end():].strip() and not _polite(c)]


def clear(q: dict, names, fits) -> bool:
    """q: bundle.request. names: the files of the chat. fits(word): does a file go by this word?"""
    head, part, tail = (_strip(q[k], names) for k in ("head", "part", "tail"))
    if _OWN_ACT.search(head[-40:] + part) or (q["made"] and re.search(
            rf"\b(?:{B._ALL}|all|every\w*|these|those|them)\b|{B._AR_ALL}|(?<!\w)(?:كل|جميع|هذه|الملفات)(?!\w)", head, re.I)):
        return False                                 # "we need to send everything in a zip by Friday"; "a page with all files in a zip"
    if not _part_known(part, fits) or not all(_job(c, False) for c in _head_jobs(head)):
        return False
    return all(_job(b, True) for c in B._clauses(tail) for b in _beside(c))


def _beside(c: str) -> list[str]:
    """The next jobs of a sentence, each on its own: what follows a comma or an "and" has to be a job as well."""
    c = re.sub(r"(\b(?:about|for|to|of|with|between|from)\b[^,;]*?),? and\b(?! (?:then|also|please))", r"\1 &", c, flags=re.I)
    return [b for b in re.split(r"[,;:\u060c()\u2013\u2014]|\band\b", c) if _tokens(b)]


def job_of(head: str) -> str:
    """Does what comes before the zip ask for a file: "new" (write two letters), "from" (translate the memo), or ""."""
    for rx, kind in ((_FROM, "from"), (_NEW, "new")):
        for c in B._clauses(head):
            if any(B._to_us(c, m.start()) or not c.isascii() for m in rx.finditer(c)):
                return kind
    return ""


_NEW = re.compile(rf"\b{WORK_NEW}\b|{_NEEDS}|(?<!\w)(?:و|ثم )?{B.AR_NEW}|{_AR_WANTED.pattern}", re.I)
_FROM = re.compile(rf"\b{WORK_FROM}\b|(?<!\w)(?:و|ثم )?{B.AR_FROM}", re.I)


def fresh(q: dict, names, fits) -> bool:
    """One job in other words, and its result in a zip: "now a poster for the shop please, and zip it". What this reply made
    is meant, when the model made no zip of it. Not with a word that keeps a file back, or with more than one sentence."""
    head, part, tail = (_strip(q[k], names) for k in ("head", "part", "tail"))
    jobs = _head_jobs(head)
    return bool(len(jobs) == 1 and not q["made"] and not _HOLD.search(jobs[0]) and not _OWN_ACT.search(head[-40:] + part)
                and q["mode"] == "these" and re.search(r"\b(?:it|them|'?em|this|the result)\b|(?:ها|هم|هما)(?!\w)", part)
                and _part_known(part, fits) and all(_job(b, True) for c in B._clauses(tail) for b in _beside(c)))
