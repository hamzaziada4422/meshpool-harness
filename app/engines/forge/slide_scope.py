"""Which slides a follow-up on a deck asks to change, when the model passed no slide numbers.

A slide a message names is not always the one to change: "keep the first slide, shorten the rest" and "translate all
slides except the last slide" name the slide to leave alone, "make every slide look like slide 1" names the one to
follow. And the user's earlier messages, which ride on every request, name slides of an ask that is done: "less text"
after "... the last slide should say which buyers to sign" is the whole deck.

    asked(task, n) -> Scope: the slides, or None when the request says nothing of which

Each reference becomes one mark in the text (a slide, every slide, the rest), then the words around the marks say which
are kept or only followed. What is not plainly one or the other is a slide to change."""
from __future__ import annotations

import re
from typing import NamedTuple

from engines.forge.named_deck import fold, slide_refs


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
_T = "(?:\ue000\\d+\ue001|\ue002|\ue003)"
_LIST_ = rf"((?:the\s+)?{_T}(?:(?:\s*,\s*(?:and\s+)?|\s+(?:and|or|plus)\s+|\s*&\s*|\s*(?:[,،]\s*)?و\s?)(?:the\s+)?{_T})*)"
_LIST = _LIST_ + "(?!')"                                  # never "slide 3's title"
_AS_IS = (r"(?:as\s+(?:is|it\s+is|they\s+are)|alone|unchanged|untouched|intact|the\s+same|like\s+that|(?:exactly\s+)?the\s+way\s+\w+\s+(?:is|are)|"
          r"exactly\s+as\s+\w+\s+(?:is|are)|كما\s+(?:هي|هو)|زي\s*ما\s+(?:هي|هو)|مثلما\s+(?:هي|هو)|علي\s+حال\w+|(?:بدون|دون)\s+(?:تغيير|تعديل))")
_ENDS = rf"(?=\s*(?:$|[.,;:!?)\n،؛؟\u2013-])|\s+(?:{_AS_IS}|and|but|then|while|or)\b|\s+(?:{_AS_IS}|لكن|بس|ثم|و\S))"
_CHANGE = (r"(?:touch|chang|edit|alter|translat|modify|redo|rewrit|shorten|redraw|rebuild|includ|updat|restyl|recolou?r|mess\s+with)"
           r"(?:e|ing|ying)?")
_KEEP = [re.compile(p, re.I) for p in (
    rf"\b(?:keep|leave|preserve|retain|skip|spare|ignore)\s+{_LIST}{_ENDS}",
    rf"\b(?:do\s+not|don't|never|without|no\s+need\s+to)\s+{_CHANGE}\s+{_LIST}",
    rf"\bno\s+changes?\s+(?:to|on|in)\s+{_LIST}",
    rf"{_LIST}\s+(?:(?:should|must|can|has\s+to|have\s+to)\s+)?(?:stays?|remains?)\s*(?:{_AS_IS}|$|[.,;!\n])",
    rf"{_LIST}\s+(?:should|must)\s+not\s+(?:be\s+)?{_CHANGE}",
    rf"\b(?:except(?:ing)?|apart\s+from|other\s+than|excluding|besides|save\s+for|aside\s+from|leaving\s+out)\s+(?:(?:for|on|in)\s+)?{_LIST}",
    rf"\ue002(?:\s*,)?\s+but\s+(?:not\s+)?(?:(?:for|on|in)\s+)?{_LIST}",
    rf"(?:,|\band|\bbut)\s+not\s+(?:(?:for|on|in)\s+)?{_LIST}",
    rf"(?<!\w)(?:ما\s*عدا|عدا|باستثناء|الا)\s+(?:في\s+)?{_LIST}",
    rf"(?<!\w)و?(?:اترك|اتركي|اتركوا|ابق|ابقي|ابقوا|خل|خلي|سيب|سيبي|احتفظ|احتفظي|حافظ|حافظي)\s+(?:علي\s+|ب)?{_LIST}{_ENDS}",
    rf"(?<!\w)و?(?:لا|ما|بدون|دون)\s+(?:تغير\w?|تلمس\w?|تعدل\w?|تمس|تترجم\w?|تختصر\w?|تغيير|تعديل|لمس|ترجمه)\s+{_LIST}")]
_GOOD = [re.compile(p, re.I) for p in (                    # a slide that is fine, unless "but" says what is wrong with it
    rf"{_LIST}\s+(?:is|are|looks?|seems?|reads?|works?)\s+(?:(?:already|now|really|very|pretty|quite|all|just|so|both|absolutely)\s+)*"
    r"(?:fine|good|great|ok|okay|perfect|nice|excellent|done|finished|lovely|well)\b",
    rf"\b(?:i|we)\s+(?:(?:really|quite|do|both)\s+)?(?:like|love)\s+{_LIST}", rf"\bhappy\s+with\s+{_LIST}",
    rf"{_LIST}\s+(?:جيده?|ممتازه?|جميله?|رائعه?|تمام|كويسه?|حلوه?|مناسبه?|مثاليه?)(?!\w)",
    rf"(?<!\w)(?<!لا )(?<!لم )(?<!ما )(?:تعجبني|يعجبني|عجبتني|عجبني|اعجبتني|اعجبني)\s+{_LIST}")]
_KEEP_BUT = _KEEP[0]
_BUT = re.compile(r"\s*(?:,|،)?\s*(?:but|just|only|though|however|لكن|بس)(?!\w)([^.!?؟\n]*)", re.I)
_LOOK = (r"(?:look|style|styling|design|layout|format|formatting|colou?rs?|palette|fonts?|structure|size|spacing|tone|background)"
         r"(?:\s+(?:and|&)\s+\w+)?")
_LIKE = [re.compile(p, re.I) for p in (                    # a slide that is followed, not changed
    rf"(?:([\w']+)\s+)?\blike\s+(?:(?:on|in)\s+)?{_LIST}",
    rf"()\b(?:match(?:es|ing)?(?:\s+(?:to|with))?|same\s+as|similar\s+to|identical\s+to|based\s+on|modell?ed\s+on|consistent\s+with|"
    rf"in\s+line\s+with|compared?\s+(?:to|with)|as\s+(?:on|in|for))\s+{_LIST}",
    rf"()\b(?:use|copy|take|reuse|apply|borrow|with|in|to|follow|match|has|have|same)\s+(?:the\s+)?(?:same\s+)?(?:\w+\s+)?{_LOOK}\s+"
    rf"(?:of|from|on|as|as\s+on|as\s+in)\s+{_LIST}",
    rf"()\b(?:use|copy|take|reuse|apply|borrow|with)\s+{_LIST_}(?=')",
    rf"()\b(?:use|copy|take|reuse|repeat)\b[^.;,\ue000-\ue003]{{0,40}}?\bfrom\s+{_LIST}",
    rf"()(?<!\w)و?(?:مثل|زي|تشبه|يشبه|شبه|تطابق|يطابق|علي\s+غرار|(?:ب|من\s+)?نفس\s+\S+(?:\s+\S+)?)\s+{_LIST}",
    rf"()(?<!\w)ك{_LIST}")]
_LIKE_NOT = {"i", "we", "you", "they", "he", "she", "not", "don't", "doesn't", "didn't", "would", "i'd", "we'd", "really", "never",
             "do", "does", "also"}
_OF_ALL = re.compile("(\ue000\\d+\ue001)\\s+(?:(?:of|in|from)|من|في)\\s+\ue002")              # "slide 3 of the whole deck"
_ALL_ON = re.compile("\ue002\\s+(?:(?:on|in|of)|في|علي)\\s+(?:the\\s+)?(\ue000\\d+\ue001)", re.I)      # "everything on slide 3"
_QUOTED = re.compile(r'"[^"\n]*"|\u201c[^\u201d\n]*\u201d|\u00ab[^\u00bb\n]*\u00bb')


def read(text: str, n: int) -> Scope:
    """What one message asks of a deck of n slides."""
    t = _QUOTED.sub(" ", fold(text))                         # a new title may name a slide too
    refs: list[list[int]] = []
    parts, at = [], 0
    for a, b, nums in slide_refs(t, n):
        if nums:                                             # a slide the deck does not have says nothing
            parts += [t[at:a], f"\ue000{len(refs)}\ue001"]
            refs.append(nums)
            at = b
    t = "".join([*parts, t[at:]])
    t = _ALL.sub("\ue002", _REST.sub("\ue003", t))
    t = _DECK.sub(lambda m: (m.group(1) or m.group(3)) + (m.group(2) or m.group(4)) + "\ue002", t)
    t = _ALL_ON.sub(r"\1", _OF_ALL.sub(r"\1", t))

    def nums_of(marks: str) -> set[int]:
        return {k for i in re.findall("\ue000(\\d+)", marks) for k in refs[int(i)]}
    kept: set[int] = set()
    like: set[int] = set()

    def drop(m, g: int) -> str:                              # the words stay, the marks go: they are not for changing
        return m.group(0)[:m.start(g) - m.start()] + "\ue004" + m.group(0)[m.end(g) - m.start():]

    def keep(m) -> str:
        but = _BUT.match(m.string, m.end())
        if but and not re.search(_T, but.group(1)):          # "slide 3 is good but too long": slide 3
            return m.group(0)
        kept.update(nums_of(m.group(1)))
        return drop(m, 1)

    def follow(m) -> str:
        if (m.group(1) or "").lower() in _LIKE_NOT:
            return m.group(0)
        like.update(nums_of(m.group(2)))
        return drop(m, 2)
    for rx in _GOOD:                                         # before "like": "I like slide 1"
        t = rx.sub(keep, t)
    for rx in _KEEP:
        t = rx.sub(keep if rx is _KEEP_BUT else lambda m: kept.update(nums_of(m.group(1))) or drop(m, 1), t)
    for rx in _LIKE:
        t = rx.sub(follow, t)
    want = nums_of(t) - kept
    everything = set(range(1, n + 1))
    if "\ue002" in t or "\ue003" in t or (not want and (kept or like)):
        want, kind = everything - kept - (like - nums_of(t)), "rest" if kept or like else "all"
    else:
        kind = "named" if want else ""
    return Scope(tuple(sorted(want)), kind, tuple(sorted(kept))) if want else Scope(kept=tuple(sorted(kept)))


def asked(task: str, n: int) -> Scope:
    """What the user's latest message and the model's request ask of a deck of n slides: never an earlier message. The
    user's words decide; the request adds what they leave open, and the slides it names for "the rest" or "it"."""
    from engines.forge.units import now_of
    said, request = now_of(task)
    user, model = read(said, n), read(request, n)
    if not user.kind:
        slides = set(model.slides or ()) - set(user.kept)
        return Scope(tuple(sorted(slides)) or None, model.kind if slides else "", tuple(sorted({*user.kept, *model.kept})))
    if model.kind != "named" or user.kind == "all":
        return user
    both = set(user.slides) & set(model.slides)
    if user.kind == "named":
        return user if both else user._replace(slides=tuple(sorted({*user.slides, *model.slides})))
    return user._replace(slides=tuple(sorted(both))) if both else user
