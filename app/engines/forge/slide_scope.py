"""Which slides a follow-up on a deck asks to change, when the model passed no slide numbers.

A slide a message names is not always the one to change: "keep the first slide, shorten the rest" and "translate all
slides except the last slide" name the slide to leave alone, "make every slide look like slide 1" names the one to
follow. And the user's earlier messages, which ride on every request, name slides of an ask that is done: "less text"
after "... the last slide should say which buyers to sign" is the whole deck.

    asked(task, n) -> Scope: the slides, or None when the request says nothing of which

Each reference becomes one mark in the text (a slide, every slide, the rest), then the words around the marks say which
are kept or only followed. What is not plainly one or the other is a slide to change. slide_praise.py reads what is said
to be fine ("slide 3 looks good", never "make slide 3 look good") and what "except" turns round."""
from __future__ import annotations

import re
from typing import NamedTuple

from engines.forge import slide_praise as SP
from engines.forge.named_deck import fold, slide_refs
from engines.forge.slide_praise import AS_IS as _AS_IS, CHANGE as _CHANGE, CHANGE_AR as _CHANGE_AR, LIST as _LIST_, ONE as _T


class Scope(NamedTuple):
    slides: tuple[int, ...] | None = None        # None: nothing said
    kind: str = ""                               # "named" (these slides), "rest" (all but some), "all", or ""
    kept: tuple[int, ...] = ()                   # the slides the user asked to leave as they are


_ALL = re.compile(
    r"\ball\s+(?:of\s+)?(?:(?:the|my|our|its|these)\s+)?(?:slides|pages)\b|\b(?:every|each)\s+(?:single\s+)?(?:slide|page)\b|"
    r"\b(?:the|this|my|our)\s+(?:whole|entire|full|complete)\s+(?:deck|presentation|ppt|pptx|file|thing|set)\b|"
    r"\b(?:whole|entire)\s+(?:deck|presentation|ppt)\b|\beverything\b|\beverywhere\b|\bthroughout\b|\ball(?=\s+(?:but|except)\b)|"
    r"(?<!\w)(?:كل|جميع|كافه)\s+(?:ال)?(?:شرائح|سلايدات|صفحات|شريحه|سلايده?|صفحه)(?!\w)|(?<!\w)(?:كل|كامل|جميع)\s+العرض(?!\w)|"
    r"(?<!\w)(?:العرض|الشرائح|السلايدات|الصفحات|الملف)\s+(?:كله|كلها|كامل\w*|بالكامل|باكمله\w*)(?!\w)|(?<!\w)كل\s+(?:شي|شيء|حاجه)(?!\w)", re.I)
_REST = re.compile(
    r"\b(?:the\s+)?(?:rest|remainder)\b(?:\s+of\s+(?:(?:the|this|my|our)\s+)?(?:deck|slides|pages|presentation|it|them)\b|(?!\s+of\b))|"
    r"\b(?:all\s+)?(?:the\s+)?(?:other|remaining)\s+(?:slides|pages|ones)\b|\b(?:all\s+)?the\s+others\b|\beverything\s+else\b|"
    r"(?<!\w)(?:باقي|بقيه|سائر)\s+(?:ال)?(?:شرائح|سلايدات|صفحات|عرض)(?!\w)|(?<!\w)(?:الباقي|البقيه)(?!\w)|"
    r"(?<!\w)(?:ال)?(?:شرائح|سلايدات|صفحات)\s+الاخري(?!\w)", re.I)
# "translate the deck": the deck as the thing to change. "in this deck", "slide 3 of the deck" are not.
_DECK = re.compile(
    r"\b(translate|shorten|restyle|redesign|redo|redraw|rewrite|recolou?r|make|polish|simplify|condense|trim|rebrand|uplift|"
    r"improve|convert|tighten|moderni[sz]e)(\s+(?:up\s+|down\s+)?)(?:the|this|my|our|that)\s+(?:deck|presentation|ppt|slides|pages)\b(?!')|"
    r"(?<!\w)(و?(?:ترجم|اختصر|قصر|لخص|حسن|صمم|حول|بسط))(\s+)(?:العرض|الشرائح|السلايدات)(?!\w)", re.I)

# The marks: \ue000<index>\ue001 a slide reference, \ue002 every slide, \ue003 the rest
_LIST = _LIST_ + "(?!')"                                  # never "slide 3's title"
# "and shorten", never the first letter of a word ("خلي الشريحة الثالثة واضحة": make it clear)
_AND_AR = ("و(?:[\ue000\ue002\ue003]|(?:غير|اختصر|ترجم|حسن|عدل|صمم|لخص|قصر|بسط|صلح|احذف|اضف|ضيف|اجعل|خلي?|اعد|حول|قلل|زد|زود|اعمل|كبر|"
           "صغر|لون|رتب|نسق|اكتب)\\w{0,3}(?!\\w))")
_ENDS = rf"(?=\s*(?:$|[.,;:!?)\n،؛؟\u2013-])|\s+(?:{_AS_IS}|and|but|then|while|or)\b|\s+(?:{_AS_IS}|لكن|بس|ثم|{_AND_AR}))"
_KEEP = [re.compile(p, re.I) for p in (
    rf"(?<!not )(?<!n't )(?<!never )\b(?:keep|leave|preserve|retain|skip|spare|ignore)\s+(?:only\s+)?{_LIST}{_ENDS}",
    rf"(?<!why )\b(?:do\s+not|don't|never|without|no\s+need\s+to)\s+{_CHANGE}\s+{_LIST}",
    rf"\bno\s+changes?\s+(?:to|on|in)\s+{_LIST}",
    rf"{_LIST}\s+(?:(?:should|must|can|has\s+to|have\s+to)\s+)?(?:stays?|remains?)\s*(?:{_AS_IS}|$|[.,;!\n])",
    rf"{_LIST}\s+(?:should|must)\s+not\s+(?:be\s+)?{_CHANGE}",
    rf"\b(?:except(?:ing)?|apart\s+from|other\s+than|excluding|besides|save\s+for|aside\s+from|leaving\s+out)\s+(?:(?:for|on|in)\s+)?{_LIST}",
    rf"\ue002(?:\s*,)?\s+but\s+(?:not\s+)?(?:(?:for|on|in)\s+)?{_LIST}",
    rf"(?:,|\band|\bbut)\s+not\s+(?:(?:for|on|in)\s+)?{_LIST}",
    rf"(?<!\w)(?:ما\s*عدا|عدا|باستثناء|الا)\s+(?:في\s+)?{_LIST}",
    rf"(?<!\w)و?(?:اترك|اتركي|اتركوا|ابق|ابقي|ابقوا|خل|خلي|سيب|سيبي|احتفظ|احتفظي|حافظ|حافظي)\s+(?:علي\s+|ب)?{_LIST}{_ENDS}",
    rf"(?<!\w)و?(?:لا|ما|بدون|دون)\s+{_CHANGE_AR}\s+{_LIST}",
    rf"(?<!\w)و?خلي?\s+(\ue003)\s+(?:ب|بال)?(?:ال)?(?:انجليزي|انكليزي|عربي|فرنسي)\w*")]
_KEEP_BUT, _KEEP_STAYS = (_KEEP[0], _KEEP[9]), _KEEP[3]
_BUT_PART = re.compile(r"\s*(?:,|،)?\s*(?:except(?:\s+(?:for|that))?|apart\s+from|other\s+than|aside\s+from|(?<!\w)(?:ما\s*عدا|عدا|الا|باستثناء))"
                       r"\s+([^.!?؟\n]*)", re.I)         # "slide 3 is good except the title"
_THEN = re.compile(rf"\s+{_AS_IS}", re.I)
_AND = re.compile(r"\s+(?:(?:and|then|ثم)\s+|(?=و))([^.!?؟\n]*)", re.I)
_BUT = re.compile(r"\s*(?:,|،)?\s*(?:but|just|only|though|however|لكن|بس)(?!\w)([^.!?؟\n]*)", re.I)
_LOOK = (r"(?:look|style|styling|design|layout|format|formatting|colou?rs?|palette|fonts?|structure|size|spacing|tone|background)"
         r"(?:\s+(?:and|&)\s+\w+)?")
_LIKE = [re.compile(p, re.I) for p in (                    # a slide that is followed, not changed
    rf"(?:([\w']+)\s+)?\blike\s+(?:(?:on|in)\s+)?{_LIST}",
    rf"()\b(?:match(?:es|ing)?(?:\s+(?:to|with))?|same\s+as|similar\s+to|identical\s+to|based\s+on|modell?ed\s+on|consistent\s+with|"
    rf"in\s+line\s+with|compared?\s+(?:to|with)|as\s+(?:on|in|for|\w+\s+as))\s+{_LIST}",
    rf"()\b(?:use|copy|take|reuse|apply|borrow|with|in|to|follow|match|has|have|same)\s+(?:the\s+)?(?:same\s+)?(?:\w+\s+)?{_LOOK}\s+"
    rf"(?:of|from|on|as|as\s+on|as\s+in)\s+{_LIST}",
    rf"()\b(?:use|copy|take|reuse|apply|borrow|with)\s+{_LIST_}(?=')",
    rf"()\b(?:use|copy|take|reuse|repeat)\b[^.;,\ue000-\ue003]{{0,40}}?\bfrom\s+{_LIST}",
    rf"()(?<!\w)و?(?:مثل|زي|تشبه|يشبه|شبه|تطابق|يطابق|علي\s+غرار|(?:ب|من\s+)?نفس\s+\S+(?:\s+\S+)?)\s+{_LIST}",
    rf"()\b(?:different(?:ly)?\s+(?:from|to|than)|differs?\s+from|than(?:\s+(?:on|in))?)\s+{_LIST}",
    rf"()(?<!\w)ك{_LIST}")]
_DROP = re.compile(rf"(?<!not )(?<!n't )\b(?:never\s+mind|forget(?:\s+about)?)\s+({_T})", re.I)       # "never mind slide 2, fix slide 3"
# "only slide 2", "translate slide 2 only": what is said of the rest is not a thing to do
_ONLY = re.compile(rf"\b(?:only|just)\s+(?:(?:fix|change|edit|redo|translate|shorten|update|improve|on|in|for)\s+){{0,2}}{_LIST}(?!\s+(?:is|are|has|have)\b)|"
                   rf"{_LIST_}\s+(?:only|فقط|وحدها|لوحدها)(?=\s*(?:$|[.,;:!?)\n،؛؟\u2013-])|\s+(?:and|but|please)\b|\s+و)", re.I)
_REST_NEEDS = re.compile("\ue003\\s+(?:needs?|should|must|has|have|is|are|looks?)\\b", re.I)
_NTH_ALONE = re.compile(r"(\b(?:except(?:ing)?|apart\s+from|other\s+than|but|not|besides|excluding)\s+(?:for\s+)?the\s+(?:first|second|third|fourth|fifth|"
                        r"sixth|seventh|eighth|ninth|tenth|\d{1,2}(?:st|nd|rd|th)|last|final))(?:\s+one)?(?=\s*(?:$|[.,;!?)\n])|\s+(?:is|are|looks?)\b)", re.I)
_NTH_ALONE_AR = re.compile(r"((?<!\w)(?:ما\s*عدا|عدا|باستثناء|الا)\s+)(ال(?:اول|ثاني|ثالث|تالت|رابع|خامس|سادس|سابع|ثامن|تاسع|عاشر|اخير)[يه]?ه?)(?=\s*(?:$|[.,،؛!؟\n])|\s+\S{3,6}\s*(?:$|[.,،؛!؟\n]))")
_LIKE_NOT = {"i", "we", "you", "they", "he", "she", "not", "don't", "doesn't", "didn't", "would", "i'd", "we'd", "really", "never",
             "do", "does", "also"}
_OF_ALL = re.compile("(\ue000\\d+\ue001)\\s+(?:(?:of|in|from)|من|في)\\s+\ue002")              # "slide 3 of the whole deck"
_ALL_ON = re.compile("\ue002\\s+(?:(?:on|in|of|from)|في|علي|من)\\s+(?:the\\s+)?(\ue000\\d+\ue001)", re.I)      # "everything on slide 3"
_ALL_OF_IT = re.compile("(\\b(?:on|in)\\s+\ue000\\d+\ue001\\s*,?\\s*(?:(?!and\\b|or\\b)[a-z]+\\s+){0,2})everything\\b", re.I)  # "on slide 6 change everything"
_QUOTED = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|\u00ab[^\u00bb\n]*\u00bb|(?<!\w)\'[^\'\n]+\'(?!\w)')


def read(text: str, n: int) -> Scope:
    """What one message asks of a deck of n slides."""
    t = _QUOTED.sub(" ", fold(text))                         # a new title may name a slide too
    t = _NTH_ALONE_AR.sub(r"\1الشريحه \2", _NTH_ALONE.sub(r"\1 slide", t))         # "all slides except the third"
    refs: list[list[int]] = []
    parts, at = [], 0
    for a, b, nums in slide_refs(t, n):
        if nums:                                             # a slide the deck does not have says nothing
            parts += [t[at:a], f"\ue000{len(refs)}\ue001"]
            refs.append(nums)
            at = b
    t = "".join([*parts, t[at:]])
    t = _ALL_OF_IT.sub(r"\1 it", t)
    t = _ALL.sub("\ue002", _REST.sub("\ue003", t))
    t = _DECK.sub(lambda m: (m.group(1) or m.group(3)) + (m.group(2) or m.group(4)) + "\ue002", t)
    t = _ALL_ON.sub(r"\1", _OF_ALL.sub(r"\1", t))

    def nums_of(marks: str) -> set[int]:
        return {k for i in re.findall("\ue000(\\d+)", marks) for k in refs[int(i)]}
    kept: set[int] = set()
    fine: set[int] = set()                                   # said to be good: weaker than "leave it"
    like: set[int] = set()

    def drop(m, g: int) -> str:                              # the words stay, the marks go: they are not for changing
        return m.group(0)[:m.start(g) - m.start()] + "\ue004" + m.group(0)[m.end(g) - m.start():]

    def still(m) -> bool:                                    # "slide 3 is good but too long", "keep slide 3 and shorten it"
        but = _BUT.match(m.string, m.end()) or _BUT_PART.match(m.string, m.end())
        if but:
            return not re.search(_T, but.group(1))
        then = _THEN.match(m.string, m.end())
        but = _BUT.match(m.string, then.end()) if then else _AND.match(m.string, m.end())
        return bool(but and not re.search(_T, but.group(1)) and SP.about_it(but.group(1)))

    def praise(m) -> str:
        nums = nums_of(m.group(1))
        if still(m) or not SP.is_praise(m, nums | ({0, 1} if re.search("[\ue002\ue003]", m.group(1)) else set())):
            return m.group(0)
        fine.update(nums)
        said.append((m.string[:m.start()], m.string[m.end():]))
        return drop(m, 1)

    def keep(m) -> str:
        if (m.re in _KEEP_BUT and still(m)) or (m.re is _KEEP_STAYS and SP.asked_as_question(m.string, m.end(1))):
            return m.group(0)
        kept.update(nums_of(m.group(1)))
        return drop(m, 1)
    said: list[tuple[str, str]] = []
    t, good, wrong = SP.exceptions(_DROP.sub(lambda m: drop(m, 1), SP.split_clauses(t)))
    fine.update(*map(nums_of, good))
    fine.difference_update(*map(nums_of, wrong))

    def follow(m) -> str:
        if (m.group(1) or "").lower() in _LIKE_NOT:
            return m.group(0)
        like.update(nums_of(m.group(2)))
        return drop(m, 2)
    for rx in SP.PRAISE:                                     # before "like": "I like slide 1"
        t = rx.sub(praise, t)
    for rx in _KEEP:
        t = rx.sub(keep, t)
    for rx in _LIKE:
        t = rx.sub(follow, t)
    named = nums_of(t)
    only = {k for m in _ONLY.finditer(t) for k in nums_of(m.group(1) or m.group(2))}
    if only and "\ue002" not in t and not _REST_NEEDS.search(t):
        t = t.replace("\ue003", " ")
    kept |= fine - named                                     # "I like slide 3. Make slide 3 shorter"
    want = named - kept or named
    everything = set(range(1, n + 1))
    if "\ue002" in t or "\ue003" in t:
        want, kind = everything - kept - (like - named), "rest" if kept or like else "all"
    elif want or not (kept or like):
        kind = "named" if want else ""
    elif said and kept == fine:                              # only praise: never "change all the others" by itself
        if SP.about_it(said[-1][1]):
            want, kept, kind = fine, set(), "named"
        elif SP.beside(said[0][0], said[-1][1]):
            want, kind = everything - fine, "rest"
        else:
            return Scope(kept=())
    else:
        want, kind = everything - kept - like, "rest"
    return Scope(tuple(sorted(want)), kind, tuple(sorted(kept))) if want else Scope(kept=tuple(sorted(kept)))


def asked(task: str, n: int) -> Scope:
    """What the user's latest message and the model's request ask of a deck of n slides: never an earlier message. The
    user's words decide; the request adds what they leave open, and the slides it names for "the rest" or "it". When the
    request names just the slides these patterns took for the ones to leave, the patterns misread: the model read the
    whole message."""
    from engines.forge.units import now_of
    said, request = now_of(task)
    user, model = read(said, n), read(request, n)
    if not user.kind:
        slides = set(model.slides or ()) - set(user.kept)
        return Scope(tuple(sorted(slides)) or None, model.kind if slides else "", tuple(sorted({*user.kept, *model.kept})))
    if model.kind != "named" or user.kind == "all":
        return user
    if user.kind == "rest" and set(model.slides) <= set(user.kept):
        return model
    both = set(user.slides) & set(model.slides)
    if user.kind == "named":
        return user if both else user._replace(slides=tuple(sorted({*user.slides, *model.slides})))
    return user._replace(slides=tuple(sorted(both))) if both else user
