"""What a request says about a deck that exists, where no model reads it first.

named_slides(text, n): which slides it means ("slide 3", "slides 2 and 5", "the second slide", "the last slide", "slide
two", and the same in Arabic). revise_slides_asked used to read only "slide <number>": "the second slide is empty" was
every slide, so the whole deck was drawn again.

job(text): what `meshpool run "... deck.pptx"` asks: a change, new slides, a new deck, a PDF, or only a question. A
request whose words were on no list was briefed as a new deck and saved over the deck it named; now a new deck is built
only when one is asked for."""
from __future__ import annotations

import re

from engines.forge.asked import _LANGUAGE

_CARD = ("one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
         "eighteen nineteen twenty").split()
_ORD = ("first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth "
        "fifteenth sixteenth seventeenth eighteenth nineteenth twentieth").split()
_NUM = {w: i for i, w in enumerate(_CARD, 1)}
_NTH = {w: i for i, w in enumerate(_ORD, 1)}
_N = r"(?:\d{1,3}(?!\s*[:x\u00d7]\s*\d)(?![\d%])(?!\.\d)|(?:" + "|".join(_CARD) + r")\b)"
_O = r"(?:\d{1,2}(?:st|nd|rd|th)|" + "|".join(_ORD) + ")"
_AND = r"\s*(?:,\s*and\b|,|\band\b|&|\bor\b)\s*"
_TO = r"\s*(?:-|\u2013|\bto\b|\bthrough\b)\s*"
# "make the slides two columns", "every slide 3 bullets": a number of these is not the number of a slide
_COUNTED = re.compile(r"\s+(?:(?:short|long|bold|big|small|large|main|key|equal|clear|single|simple|narrow|wide|extra)\s+){0,2}"
                      r"(?:more|per|each|times?|columns?|bullets?|words?|lines?|points?|charts?|graphs?|fonts?|colou?rs?|rows?|"
                      r"items?|pictures?|images?|photos?|icons?|minutes?|mins?|seconds?|hours?|days?|sizes?|sentences?|"
                      r"paragraphs?|box(?:es)?|cards?|messages?|ideas?|titles?|levels?|steps?|tables?|sections?|parts?|"
                      r"versions?|languages?)\b", re.I)
_LONE_ENDS = re.compile(r"\s*(?:$|[.,;:!?)\n]|(?:is|are|was|needs?|has|have|looks?|should|on|in|of|for)\b)", re.I)
_EN_ONE = re.compile(rf"\b(?:slide|page)\s*(?:no\.?|number|#)?\s*({_N}(?:\s*[-\u2013]\s*{_N})?)", re.I)
_EN_MANY = re.compile(rf"\b(?:slides|pages)\s*(?:no\.?|nos\.?|numbers?|#)?\s*({_N}(?:(?:{_AND}|{_TO}){_N})*)", re.I)
_EN_NTH = re.compile(rf"(?<!\bevery )(?<!\beach )\b((?:{_O}|last|final)(?:{_AND}(?:the\s+)?(?:{_O}|last|final))*)\s+"
                     rf"(?:slides?|pages?)\b", re.I)
_EN_RUN = re.compile(rf"\b(first|last)\s+({_N})\s+(?:slides|pages)\b", re.I)
_EN_FROM_LAST = re.compile(rf"\b(?:({_O})[- ](?:(?:to|from)[- ](?:the[- ])?)?last|next[- ]to[- ]last|last but one|penultimate)\s+"
                           r"(?:slide|page)\b|\b(?:slide|page)\s+before\s+(?:the\s+)?last\b(?!\s+(?:slide|page))", re.I)
_EN_COVER = re.compile(r"\b(?:the|our|my)\s+(?:(?:cover|title|opening)\s+(?:slide|page)\b(?!-)|cover\b(?!\s+(?:letter|note|slides?|pages?)\b))", re.I)
_EN_CLOSE = re.compile(r"\b(?:the|our|my)\s+(?:closing|ending)\s+(?:slide|page)\b", re.I)

# Arabic, compared without vowel marks and with one form of alef, yeh and teh marbuta
_AR_FOLD = str.maketrans({"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627", "\u0649": "\u064a", "\u0629": "\u0647",
                          "\u0640": None, **{chr(c): None for c in range(0x64B, 0x653)}})
_AR_NTH = {"اول": 1, "اولي": 1, "ثاني": 2, "ثانيه": 2, "تاني": 2, "تانيه": 2, "ثالث": 3, "ثالثه": 3, "تالت": 3, "تالته": 3,
           "رابع": 4, "رابعه": 4, "خامس": 5, "خامسه": 5, "سادس": 6, "سادسه": 6, "سابع": 7, "سابعه": 7, "ثامن": 8, "ثامنه": 8,
           "تامن": 8, "تامنه": 8, "تاسع": 9, "تاسعه": 9, "عاشر": 10, "عاشره": 10}
_AR_TEEN = {"حادي": 11, "حاديه": 11, **{k: v + 10 for k, v in _AR_NTH.items() if 2 <= v <= 9}}
_AR_CARD = {"واحد": 1, "اثنين": 2, "اتنين": 2, "ثلاثه": 3, "تلاته": 3, "اربعه": 4, "خمسه": 5, "سته": 6, "سبعه": 7,
            "ثمانيه": 8, "تمانيه": 8, "تسعه": 9, "عشره": 10, "ثلاث": 3, "تلات": 3, "اربع": 4, "خمس": 5, "ست": 6, "سبع": 7,
            "ثماني": 8, "ثمان": 8, "تسع": 9, "عشر": 10}
_AR_B, _AR_E = r"(?<![\w])(?P<p>و?(?:لل|[فبلك])?)", r"(?![\w])"
_AR_SLIDE = r"(?:ال)?(?:شريحه|سلايده?|صفحه)"
_AR_SLIDES = r"(?:ال)?(?:شرائح|شريحتين|شريحتان|سلايدات|صفحات|صفحتين)"
_AR_TWO = r"(?:شريحتين|شريحتان|سلايدين|صفحتين)"
_AR_CARDS = "|".join(sorted(_AR_CARD, key=len, reverse=True))
_AR_NTHS = "|".join(sorted(_AR_NTH, key=len, reverse=True))
_AR_TEENS = "|".join(sorted(_AR_TEEN, key=len, reverse=True))
_AR_ONE = re.compile(_AR_B + _AR_SLIDE + rf"\s+(?:رقم\s+)?(?:ال)?(?P<n>\d{{1,3}}(?![\d%])(?:\s*و\s*\d{{1,2}}(?=\s*(?:$|[.,،؛!؟\n])))?|(?:{_AR_CARDS}){_AR_E})")
_AR_MANY = re.compile(_AR_B + _AR_SLIDES + r"\s+(?:رقم\s+)?(?P<n>\d{1,3}(?:\s*(?:,|،|و|-|\u2013|الي|حتي)\s*\d{1,3})*)")
_AR_THE = re.compile(_AR_B + _AR_SLIDE + rf"\s+(?P<before>قبل\s+)?ال(?P<n>اخيره?|(?:{_AR_TEENS})\s+عشره?|{_AR_NTHS})(?P<more>(?:\s+وال(?:{_AR_NTHS}|اخيره?))*){_AR_E}")
_AR_PRE = re.compile(_AR_B + rf"(?P<n>اخر|{_AR_NTHS})\s+(?:شريحه|سلايده?|صفحه){_AR_E}")
_AR_RUN = re.compile(_AR_B + rf"(?:(?P<end>اول|اخر)\s+(?:(?P<two>{_AR_TWO})|(?P<k>\d{{1,2}}|{_AR_CARDS})\s+(?:شرائح|سلايدات|صفحات))|"
                     rf"ال(?:(?P<two2>{_AR_TWO})|(?:شرائح|سلايدات|صفحات)\s+ال(?P<k2>\d{{1,2}}|{_AR_CARDS}))\s+ال(?P<end2>اولي\w*|اوليين|اخير\w*)){_AR_E}")
_AR_COVER = re.compile(_AR_B + rf"(?:(?:ال)?(?:شريحه|سلايده?|صفحه)\s+ال(?:غلاف|عنوان)|(?<=لل)غلاف|(?:ال)غلاف){_AR_E}")


_LANGS = _LANGUAGE.pattern.removeprefix("(?i)").removesuffix(r"\b")          # "leave the cover in English" is this deck's
# "page 12 of the annual report", "صفحه 12 من التقرير": a page of a source, not of the deck
_ELSEWHERE = re.compile(rf"\s+(?:(?:of|in|from)\s+(?!\s|english\b|{_LANGS}\b|(?:(?:the|this|my|our)\s+)?(?:deck|presentation|slides)\b)|"
                        r"(?:من|في)\s+(?!\s|(?:ال)?(?:عرض|شرائح|deck)))", re.I)
_PAGE = re.compile(r"\b(?:pages?|cover)\b|صفح|الغلاف", re.I)


def _of_deck(m) -> bool:
    return not (_PAGE.search(m.group(0)) and _ELSEWHERE.match(m.string, m.end()))


def _spread(text: str, value) -> list[int]:
    """The numbers of "2, 3 and 5" or "2 to 4", in the words of either language."""
    parts = re.split(r"\s*(-|\u2013|\bto\b|\bthrough\b|الي|حتي)\s*", text, flags=re.I)
    out, last = [], None
    for i in range(0, len(parts), 2):
        nums = [v for v in (value(w) for w in re.findall(r"\d+|[^\W\d_]+", parts[i])) if v]
        if i and nums and last is not None and last < nums[0]:
            out += range(last + 1, nums[0])
        out += nums
        last = nums[-1] if nums else None
    return out


def _card(w: str) -> int:
    w = w.lower()
    return int(w) if w.isdigit() else _NUM.get(w, 0)


def _one(m) -> tuple[int, str]:
    """(where the reference ends, its numbers) for "slide 3", or (0, "") for "slide one more time", "every slide 3
    bullets": the number counts something else."""
    if re.search(r"\b(?:every|each|per|any|no)\s+$", m.string[:m.start()], re.I) or (
            not m.group(1)[0].isdigit() and _COUNTED.match(m.string, m.end())):
        return 0, ""
    return m.end(), m.group(1)


def _many(m) -> tuple[int, str]:
    """The same for "slides 2, 3 and 5". The last number goes when it counts something ("slides 2, 5 bullets each"), and
    one number alone after "slides" is a slide only when it is written as one ("slides 3 is"), never "slides two"."""
    end, text = m.end(), m.group(1)
    if _COUNTED.match(m.string, end):
        cut = re.search(rf"(?:{_AND}|{_TO}){_N}$", text, re.I)
        if not cut:
            return 0, ""
        text = text[:cut.start()]
        end = m.start(1) + len(text)
    if re.fullmatch(_N, text, re.I) and not (text.isdigit() and _LONE_ENDS.match(m.string, end)):
        return 0, ""
    return end, text


def fold(text: str) -> str:
    """The text with file names out of the way ("slide 4.pptx" is a file) and Arabic letters in one form."""
    return _FILE.sub(" deck ", str(text or "").replace("\u2019", "'")).translate(_AR_FOLD)


def slide_refs(t: str, n: int) -> list[tuple[int, int, list[int]]]:
    """(start, end, slide numbers) of every slide a folded text names, in order. Numbers past the deck's n are kept
    out. The Arabic letter in front ("and", "to", "like") stays outside."""
    got: list[tuple[int, int, list[int]]] = []

    def nth(w: str) -> int:
        w = w.lower()
        return n if w in ("last", "final") else int(re.match(r"\d+", w).group(0)) if w[0].isdigit() else _NTH.get(w, 0)
    for rx, read in ((_EN_ONE, _one), (_EN_MANY, _many)):
        for m in filter(_of_deck, rx.finditer(t)):
            end, text = read(m)
            if end:
                got.append((m.start(), end, _spread(text, _card)))
    for m in _EN_FROM_LAST.finditer(t):
        got.append((m.start(), m.end(), [n + 1 - nth(m.group(1)) if m.group(1) else n - 1]))
    for m in filter(_of_deck, _EN_NTH.finditer(t)):
        words = [w for w in re.findall(r"\d{1,2}(?:st|nd|rd|th)|[a-z]+", m.group(1), re.I) if w.lower() not in ("and", "or", "the")]
        if len(words) > 1 or not m.group(0).lower().endswith("s"):       # "the last slides": how many is not said
            got.append((m.start(), m.end(), [nth(w) for w in words]))
    for m in _EN_RUN.finditer(t):
        k = min(_card(m.group(2)), n)
        got.append((m.start(), m.end(), list(range(1, k + 1) if m.group(1).lower() == "first" else range(n - k + 1, n + 1))))
    for rx, k in ((_EN_COVER, 1), (_EN_CLOSE, n)):
        got += [(m.start(), m.end(), [k]) for m in filter(_of_deck, rx.finditer(t))]
    num = lambda w: int(w) if w.isdigit() else _AR_CARD.get(w, 0)  # noqa: E731
    for rx in (_AR_ONE, _AR_MANY):
        got += [(m.end("p"), m.end(), _spread(m.group("n"), num)) for m in filter(_of_deck, rx.finditer(t))]
    for m in filter(_of_deck, _AR_THE.finditer(t)):
        w = m.group("n").split()
        k = n if w[0].startswith("اخير") else _AR_TEEN[w[0]] if len(w) > 1 else _AR_NTH[w[0]]
        got.append((m.end("p"), m.end(), [k - 1 if m.group("before") else k] + [
            n if x.startswith("اخير") else _AR_NTH[x] for x in re.findall(r"وال(\w+)", m.group("more"))]))
    for m in _AR_PRE.finditer(t):
        got.append((m.end("p"), m.end(), [n if m.group("n") == "اخر" else _AR_NTH[m.group("n")]]))
    for m in _AR_RUN.finditer(t):
        k = min(2 if m.group("two") or m.group("two2") else num(m.group("k") or m.group("k2")), n)
        first = (m.group("end") or m.group("end2")).startswith("اول")
        got.append((m.end("p"), m.end(), list(range(1, k + 1) if first else range(n - k + 1, n + 1))))
    got += [(m.end("p"), m.end(), [1]) for m in filter(_of_deck, _AR_COVER.finditer(t))]
    out, at = [], 0
    for a, b, nums in sorted(got, key=lambda g: (g[0], -g[1])):          # "second to last slide" holds "last slide"
        if a >= at:
            out.append((a, b, sorted({int(x) for x in nums if 0 < int(x) <= n})))
            at = b
    return out


def named_slides(text: str, n: int) -> list[int]:
    """The slides of a deck of n that the text names, in either language; empty when it names none of them. What the
    text wants of them ("all except slide 3") is slide_scope.py's to say."""
    return sorted({k for _, _, nums in slide_refs(fold(text), n) for k in nums})


_FILE = re.compile(r"\b\w[\w.()-]*\.pptx?\b", re.I)
_NEW = re.compile(r"(?<!\bthe )\b(?:new|another|separate|fresh)\s+(?:[\w-]+\s+){0,3}?(?:decks?|presentations?)\b|"
                  r"\b(?:\d{1,2}|" + "|".join(_CARD) + r")[- ]slides?\s+(?:on|about|for|covering|deck|presentation)\b|"
                  r"(?:^|[.!?:]\s+)(?:an?\s+)?(?:[\w-]+\s+)?(?<!\bthe )(?<!\bthis )(?<!\bmy )(?<!\bour )(?:decks?|presentations?)\s+(?:on|about|covering)\s", re.I)
_NEW_AR = re.compile(r"عرض\S*(?:\s+\S+)?\s+(?:ال)?جديد")
_PDF = re.compile(r"\b(?:to|as|in|into|a)\s+(?:an?\s+)?pdf\b(?!\s+(?:i|we|you|that|with|from|attached)\b)|\bpdf\s+(?:version|copy|export|of)\b|"
                  r"(?:الي|الى|إلى|بصيغه|بصيغة|ملف|ك)\s*pdf", re.I)
_EDIT = re.compile(r"\b(?:fix|improve|clean|tidy|adjust|update|change|correct|replace|add|insert|remove|delete|shorten|translate|rewrite|edit)\b", re.I)
_ASK_ONLY = re.compile(r"^\W*(?:(?:what|why|how|where|when|who|which|is|are|does|do)\b|(?:هل|ما|ماذا|لماذا|كيف|أين|متى|كم)\s)[^!]*[?؟]\s*$|"
                       r"^\W*(?:how\s+(?:many|long|much)|what(?:'s|\s+is|\s+are)|which|who|كم\s|ما\s+(?:هو|هي)\s)[^!.?\n]*[.\s]*$|"
                       r"^\W*(?:please\s+)?(?:summari[sz]e|explain|describe|review|compare|check|read|tell me|لخص|اشرح|راجع)\b(?!.*(?:\b(?:and|then|fix|correct|update)\b|\sو))", re.I)

# The deck as what a new one is made from: "in the look of board.pptx", "using the template board.pptx", "one pager from
# board.pptx", "بنفس شكل board.pptx". \u25a1 is the deck's file name. "Improve the look of \u25a1" changes that deck.
_LOOK_OF = (r"(?:look(?:\s+and\s+feel)?|style|styling|design|layout|format|branding|brand|theme|template|colou?rs?|palette|fonts?|structure|slides?)")
_SOURCE = re.compile(
    rf"\b(?:in|with|to|use|uses|using|copy|copying|follow|following|match|matching|same|keep|keeping|borrow|take)\s+"
    rf"(?:the\s+|an?\s+)?(?:(?:exact\s+)?same\s+|exact\s+)?{_LOOK_OF}\s+(?:of|as|from)\s+(?:the\s+|my\s+|our\s+)?\u25a1|"
    rf"\ban?\s+(?:[\w-]+\s+){{0,3}}(?:version|copy|variant)\s+of\s+\u25a1|\bsame\s+{_LOOK_OF}\s+(?:in|on|that)\b[^.;\n]*\u25a1|"
    rf"\b(?:using|based\s+on|modell?ed\s+on|like|from|out\s+of|use)\s+(?:the\s+|my\s+|our\s+)?(?:(?:\w+\s+)?{_LOOK_OF}\s+(?:(?:of|from)\s+)?|(?:template|style|look|design)\s+in\s+|deck\s+|file\s+)?\u25a1|"
    rf"(?:نفس|ذات)\s+(?:\S+\s+){{1,3}}\u25a1|(?:باستخدام|مستخدما|باستعمال|بناء\s+علي|اعتمادا\s+علي|بالاعتماد\s+علي|استنادا\s+الي|علي\s+غرار|مثل|زي|من)\s+"
    rf"(?:(?:قالب|ملف|عرض|شكل|تصميم)\s+)?\u25a1|(?<!\w)(?:ب|علي\s+)(?:قالب|شكل|تصميم|ستايل|اسلوب)\s+\u25a1", re.I)
# What the named deck is used as ("take \u25a1 as the starting point for ...", "استخدم \u25a1 كقالب"), a deck like it on another
# subject ("the same as \u25a1 but for hiring"), and a deck that answers it
_ROLE = r"(?:template|starting\s+point|start|base|basis|reference|model|example|guide|source|inspiration|foundation|sample|blueprint|skeleton|pattern)"
_AS_BASE = re.compile(
    rf"(?<!\bof )(?<!\bin )(?<!\bon )(?<!\bsave )(?<!\bexport )\u25a1\s+(?:as|for)\s+(?:(?:the|an?|my|our|your)\s+)?(?:\w+\s+)?{_ROLE}\b(?!\s+(?:for|on|of)\s+(?:all|every|each|the\s+(?:other|rest|slides))\b)|"
    r"(?<!في )(?<!من )\u25a1\s+(?:ك\s?(?:ال)?(?:قالب|نموذج|مرجع|اساس|مثال|قاعده|مصدر|نقطه|بدايه)|(?:قالبا|نموذجا|مرجعا|اساسا|مثالا|مصدرا|قاعده)(?!\w))|"
    r"\bsame\s+(?:(?:thing|deck|presentation|slides|story|structure)\s+)?as\s+(?:(?:in|the|my|our)\s+)*\u25a1\s*,?\s*(?:but|only|just|except|for|about|on)\b|"
    r"(?:\A|[.!?;]\s+)(?:(?:please|can\s+you|could\s+you)\s+)*(?:repeat|replicate|recreate|duplicate|clone|copy)\s+\u25a1\s+(?:for|but|about|on|with)\b|"
    r"(?:\A|[.!?;]\s+)(?:(?:please|can\s+you|could\s+you)\s+)*(?:do|make|create|build|write|prepare|draft|produce|give\s+me|need)\s+(?:me\s+)?the\s+(?:[\w-]+\s+){1,3}(?:version|edition|variant)\s+of\s+\u25a1|"
    r"(?<!\w)و?(?:ابن|اعتمد|استند)\w?\s+(?:علي|الي)\s+\u25a1|\bbuild(?:ing)?\s+(?:up)?on\s+\u25a1|\b(?:reply|respond|response|answer|follow[- ]?up|sequel|counter)\s+(?:to|for|on)\s+\u25a1\s+(?:with|by|on|about|for|in)\b|"
    r"(?:نفس|مثل|زي)\s+(?:\S+\s+)?\u25a1\s+(?:لكن|ولكن|بس)|(?<!\w)و?(?:كرر|انسخ|قلد)\w?\s+\u25a1\s+(?:ل\S+|عن|لكن|بس)", re.I)
# "for a deck on hiring", "لعرض عن التوظيف": the thing to make, when nothing is to be changed in the named one
_FOR_A_DECK = re.compile(
    r"\b(?:for|into|as|towards?)\s+an?(?:other)?\s+(?:(?!to\b|on\b|in\b|for\b|of\b)[\w-]+\s+){0,3}(?:decks?|presentations?|pitch|slideshow|proposal)\s+(?:on|about|covering)\s+"
    r"(?!(?:mon|tues|wednes|thurs|fri|satur|sun)day\b|(?:the\s+)?\d|(?:january|february|march|april|may|june|july|august|september|october|november|december|tomorrow|stage|screen|zoom|teams)\b)|"
    r"\u25a1\s*,?\s*but\s+(?:for|about)\b|\b(?:a\s+similar(?:\s+(?:one|deck))?|another(?:\s+one)?|one\s+like\s+(?:it|this|that))\s+(?:for|about|on)\b|"
    r"(?<!\w)(?:ل|الي\s+)(?:عرض|بريزنتيشن|شرائح)\s+(?:\S+\s+)?(?:عن|حول|بخصوص)(?!\w)|(?<!\w)(?:مثله|زيه|مشابه\w*)\s+(?:عن|ل\S+)", re.I)
_CHANGES_IT = re.compile(
    r"\b(?:fix|improve|clean|tidy|adjust|update|change|correct|replace|insert|remove|delete|shorten|translate|rewrite|edit|polish|restyle|redesign|simplify|"
    r"trim|condense|tighten|cut|rework)\b[^.;\n]*\u25a1|(?:غير|اختصر|ترجم|حسن|عدل|صلح|احذف|لخص|بسط)\w?\s[^.\n]*\u25a1", re.I)
_SOURCE_LAST = re.compile(rf"[,;:\u2013-]\s*(?:the\s+)?{_LOOK_OF}\s+(?:of|as|from)\s+\u25a1", re.I)      # "a tea pitch, look of \u25a1"
_ON_IT = re.compile(r"\bmake\s+\u25a1\s+(?:look|feel|read|good|great|nice|ready|clear|work|fit|suitable|less|more|easier|\w+er\b|an?\s(?!.*\b(?:on|about)\b))|"
                    r"\bmake\s+(?:all|every|each)\s+(?:of\s+)?(?:the\s+)?slides?\s+(?:in|of)\s+\u25a1|"
                    r"\b(?:need|want)\s+\u25a1\s+(?!as\b|but\b|for\s+an?\b)\w", re.I)
_TAKES_OUT = re.compile(r"\b(?:from|on|with|use|take|open)\s+\u25a1\s*,?\s*(?:(?:and|then|please|to)\s+)*(?:remove|delete|drop|cut|strip|erase|take\s+out|tidy|clean|fix|"
                        r"polish|improve|shorten|simplify|translate)\b|(?:من|في)\s+\u25a1\s*[,،]?\s*و?(?:احذف|ازل|امسح|شيل|انزع|اختصر|عدل)|"
                        r"\b(?:remove|delete|drop|take|cut|strip|erase|clear|clean|trim)\b[^.;\n]*\bfrom\s+(?:(?:the|my|our)\s+)?\u25a1|"
                        r"(?:احذف|ازل|امسح|شيل|انزع)[^.\n]*\sمن\s+\u25a1|\buse\s+\u25a1\s*(?:,|and)\s+(?:to\s+)?(?:fix|update|change|shorten|translate|make)\b|"
                        r"\bkeep\w*\s[^.;\n]*\u25a1\s*,?\s*(?:but|and)\b", re.I)
# "make a deck on hiring", "اعمل عرض عن التوظيف": one more deck, not the one named
_MAKES = re.compile(
    r"\b(?:make|create|build|prepare|draft|write|design|generate|produce|put\s+together|need|want|give\s+me)\s+(?:me\s+|us\s+)?(?:an?|another|one)\s+"
    r"(?:(?!to\b|on\b|in\b|for\b|of\b)[\w-]+\s+){0,3}(?:decks?|presentations?|pitch|slideshow|one[- ]pager|proposal)\b|"
    r"(?<!\w)و?(?:اعمل|اعملي|اعملوا|اصنع|انشئ|انشيء|انشي|سو|سوي|جهز|حضر|صمم|اكتب|ابن|اعد|ابغي|ابي|اريد|عايز|عاوز|احتاج|محتاج)\s+(?:لي\s+|لنا\s+)?"
    r"(?:عرضا?|بريزنتيشن|بوربوينت|باوربوينت|شرائح)(?!\w)(?!\s*\u25a1)", re.I)
_OTHER_KIND = re.compile(r"\b(?:in)?to\s+(?:an?\s+)?(?:(?:ms|microsoft|google)\s+)?(?:word|docx?|document|excel|xlsx|spreadsheet|report|memo|html|web\s?page|website)\b", re.I)


def _mark(t: str, name: str) -> str:
    return (re.sub(re.escape(name), "\u25a1", t, flags=re.I) if name else _FILE.sub("\u25a1", t)).translate(_AR_FOLD)


def makes_another(text: str, name: str = "") -> bool:
    """The request is for one more deck, and the named one is only its look or its source."""
    t = _mark(str(text or ""), name)
    if _ON_IT.search(t):
        return False
    if _AS_BASE.search(t) or (_FOR_A_DECK.search(t) and not _CHANGES_IT.search(t)):
        return True
    return bool(_MAKES.search(t) or (_SOURCE.search(t) and not _TAKES_OUT.search(t))
                or (_SOURCE_LAST.search(t) and not _EDIT.search(t)))


def job(text: str, name: str = "") -> str:
    """"add" (more slides), "new" (another deck, or something made from this one), "pdf", "read" (a question, a
    summary), else "change". name: the deck's file name, when the text names more than one."""
    from meshpool_harness.office_intent import adds_slides, styled_deliverable
    t = str(text or "")
    if adds_slides(t):
        return "add"
    if makes_another(t, name) or (not _ON_IT.search(_mark(t, name)) and (
            (styled_deliverable(t) and not _CHANGES_IT.search(_mark(t, name))) or _NEW.search(_FILE.sub(" ", t)) or _NEW_AR.search(t))):
        return "new"
    if _PDF.search(t) and not _EDIT.search(t):
        return "pdf"
    if _OTHER_KIND.search(t) and re.search(r"\b(?:turn|convert|export|change|transform)\b", t, re.I):
        return "new"
    return "read" if _ASK_ONLY.search(_FILE.sub("deck", t)) else "change"
