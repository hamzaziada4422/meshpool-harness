"""P11: is a title a sentence or a topic label? ("The depot causes most late buses" or "Loans by group")

A list of verbs alone cannot tell. It missed plain sentences whose verb was not on it (borrow, eat, clean), every Arabic
title, and passed labels whose noun is also a verb ("Risks and mitigations"). So beside the list (validate_pptx._VERBS):
  - a word that is as often a noun counts as a verb only where a verb stands: before an article, a possessive, an amount;
  - any word that is not a preposition, right before an article or a possessive, is a verb ("Volunteers polish the floors");
  - an Arabic sentence may have no verb at all, so only a short title with none is a label."""
from __future__ import annotations

import re

# as often a noun or an adjective in a label: "Cost overview", "Key risks", "Causes of delay", "Clean energy"
NOUNISH = set("""risk cost plan target point rank signal total average mean mark price pilot benchmark test limit fund finance account cause
clean thin burn flood change result market group shop stock trade order function position value work play need lead delay
repair harvest plant mine paint heat cool dry empty spill leak love hate hope wish answer call rent walk drive ride visit
catch crash break speed rule tax guide trust doubt spread float sink look sound drink cook feed breed wash watch hire quit
pack load smell taste fight tear wear fix demand supply ship store label form name figure number date count""".split())
MORE = set("""borrow eat sleep teach learn write read speak tell ask send wait sing swim fly travel arrive depart listen hear feel think
know believe understand remember forget want like prefer enjoy grow bake freeze melt boil pour fill throw pull drag dig
refine weave sew mend replace belong contain consist concern relate resemble differ vary happen occur appear disappear vanish
exist allow forbid prevent avoid refuse reject deny admit accept permit encourage discourage persuade convince reconcile
outspend outsell outlive outperform underprice overpay repay prepay refund reimburse lend sell resell recruit employ dismiss
join leave thrive flourish wither decay rot die survive kill injure hurt harm heal cure hasten postpone cancel reschedule
double-count replicate repeat fall rise shrink fluctuate oscillate swing explain describe reveal expose hide conceal disclose
show donate contribute volunteer subscribe unsubscribe renew bring fetch deliver collect gather unpack unload vote elect
govern regulate subsidise subsidize steer follow chase escape substitute drown choose pick scatter bear rely become seem roll""".split()) - NOUNISH
IRREGULAR = set("""ate slept taught learnt learned wrote spoke told sent sang swam rode flew heard felt thought knew understood forgot fed
drank froze threw caught dug wove sewed repaid lent rented quit left died hurt hid chose bore wore tore sank drowned became
lay fled fought broke woke shook stole swore struck stuck swept bent bound bled blew""".split())
_ARTICLE = {"the", "a", "an", "our", "its", "their", "my", "your"}
_BEFORE_NOUN = {"the", "a", "an", "our", "its", "their", "his", "her", "my", "your", "this", "these", "those", "every", "each"}
_AMOUNT = _BEFORE_NOUN | {"to", "up", "down", "out", "off", "more", "less", "most", "least", "half", "all", "both", "nothing", "only", "about",
                          "nearly", "almost", "over", "under", "it", "us", "them", "that", "too", "no", "not", "one", "two", "three", "four",
                          "five", "six", "seven", "eight", "nine", "ten", "twice", "third", "faster", "slower", "better", "worse", "well"}
_NO_VERB = set("""of in on at by for to from with without within into onto over under above below across after before behind beside besides between
beyond during inside outside near off out past per since through throughout till until toward towards up upon via versus vs than as and or
but nor so yet if when while where why how what which who whose that because although though all both half only just even also not then
about against along amid among around despite except like unlike plus minus regarding worth including following beneath down once
whether according twice double such many quite rather is are""".split())
_AR_VERB = re.compile(
    r"^(?:و|ف)?(?:(?:س)?[يتن][\u0621-\u064a]{2,}|نما|نمت|زاد\w*|ارتفع\w*|انخفض\w*|تراجع\w*|بلغ\w*|حقق\w*|أضاف\w*|وصل\w*|تضاعف\w*|كان\w*|ليس\w*|لن|لم|لا|هو|هي|"
    r"أصبح\w*|بدأ\w*|فاق\w*|خسر\w*|كسب\w*|قاد\w*|جاء\w*|ممكن|يجب|ينبغي)$")
_AR_NOUN = re.compile(r"^(?:و)?(?:ت\w{2,}[يا]\w|ت\w+ات|نتائج|نظرة|نظام|نسب\w*|نمو|نقاط|نموذج|تحليل|تقرير|توزيع|تكلفة|تكاليف|تفاصيل|ترتيب|تطوير|تنفيذ|تمويل|تسويق|نهاية|نص|نوع|نطاق|تعريف|تاريخ)$")
_FOREIGN = re.compile(r"(?i)\b(?:le|la|les|des|du|une|est|el|los|las|del|una|der|die|das|und|ist|il|gli|della|os|dos|das|wir|nous|sont)\b")
SHORT = 4              # words: an Arabic (or French, German ...) title of at most this many with no verb is a label


def _forms(w: str) -> set:
    """The dictionary words a written word may come from by -s, -es, -ies."""
    return {w} | ({w[:-1], w[:-2]} | ({w[:-3] + "y"} if w.endswith("ies") else set()) if w.endswith("s") and len(w) > 3 else set())


def other_language(title: str) -> bool | None:
    """True or False for a title that is not in English, None for an English one."""
    words = re.findall(r"[^\W\d_]+", title)
    if not words:
        return None
    if not re.search(r"[A-Za-z]{2}", title) or len(re.findall(r"[\u0600-\u06ff]{2,}", title)) > len(words) / 2:
        return len(words) > SHORT or any(_AR_VERB.match(w) and not _AR_NOUN.match(w) for w in words[:3])
    if len(_FOREIGN.findall(title)) >= 2 and not re.search(r"(?i)\b(?:the|and|of|to|is)\b", title):
        return len(words) > SHORT
    return None


def noun_here(words: list[str], i: int) -> bool:
    """Right after an article or a possessive a word is a noun ("the terms of the offer")."""
    return i > 0 and words[i - 1] in _ARTICLE


def placed(words: list[str], i: int) -> bool:
    """A word that is as often a noun stands where a verb does: before an article, a possessive or an amount; written with
    -s inside the title and before no "of" or "and" ("a full purchase means dealing with ..."); or bare after a plural
    ("process owners work across the hospitals")."""
    nxt = words[i + 1] if i + 1 < len(words) else ""
    if noun_here(words, i) or not nxt:
        return False
    if nxt in _AMOUNT or re.match(r"[$€£+-]?\d", nxt) and not re.fullmatch(r"(?:19|20)\d\d", nxt):
        return True
    w, prev = words[i], words[i - 1] if i else ""
    if w not in NOUNISH:                                   # its -s form
        return bool(prev) and (nxt == "as" or nxt not in _NO_VERB) and prev not in _NO_VERB
    return len(prev) > 3 and prev.endswith("s") and not prev.endswith(("ss", "us", "is", "'s")) and nxt not in ("of", "and", "or", "by")


def sentence(words: list[str]) -> bool:
    """What the verb list of validate_pptx leaves out. words: lower case, figures kept."""
    for i, w in enumerate(words):
        if w in IRREGULAR or _forms(w) & MORE and not noun_here(words, i):
            return True
        if _forms(w) & NOUNISH and placed(words, i):
            return True
        nxt = words[i + 1] if i + 1 < len(words) else ""
        if nxt in _BEFORE_NOUN and i and w.isalpha() and w not in _NO_VERB and not w.endswith("ing"):
            return True
    return False
