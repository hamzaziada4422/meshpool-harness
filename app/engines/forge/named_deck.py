"""What a request says about a deck that exists, where no model reads it first.

named_slides(text, n): which slides it means ("slide 3", "slides 2 and 5", "the second slide", "the last slide", "slide
two", and the same in Arabic). revise_slides_asked used to read only "slide <number>": "the second slide is empty" was
every slide, so the whole deck was drawn again.

job(text): what `meshpool run "... deck.pptx"` asks: a change, new slides, a new deck, a PDF, or only a question. A
request whose words were on no list was briefed as a new deck and saved over the deck it named; now a new deck is built
only when one is asked for."""
from __future__ import annotations

import re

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
_EN_ONE = re.compile(rf"\b(?:slide|page)\s*(?:no\.?|number|#)?\s*({_N}(?:\s*[-\u2013]\s*{_N})?)", re.I)
_EN_MANY = re.compile(rf"\b(?:slides|pages)\s*(?:no\.?|nos\.?|numbers?|#)?\s*({_N}(?:(?:{_AND}|{_TO}){_N})*)", re.I)
_EN_NTH = re.compile(rf"(?<!\bevery )(?<!\beach )\b((?:{_O}|last|final)(?:{_AND}(?:the\s+)?(?:{_O}|last|final))*)\s+"
                     rf"(?:slides?|pages?)\b", re.I)
_EN_RUN = re.compile(rf"\b(first|last)\s+({_N})\s+(?:slides|pages)\b", re.I)
_EN_BEFORE_LAST = re.compile(r"\b(?:second[- ]to[- ]last|second[- ]last|next[- ]to[- ]last|last but one|penultimate)\s+"
                             r"(?:slide|page)\b", re.I)
_EN_COVER = re.compile(r"\b(?:the|our|my)\s+(?:cover|title|opening)\s+(?:slide|page)\b(?!-)", re.I)
_EN_CLOSE = re.compile(r"\b(?:the|our|my)\s+(?:closing|ending)\s+(?:slide|page)\b", re.I)

# Arabic, compared without vowel marks and with one form of alef, yeh and teh marbuta
_AR_FOLD = str.maketrans({"\u0623": "\u0627", "\u0625": "\u0627", "\u0622": "\u0627", "\u0649": "\u064a", "\u0629": "\u0647",
                          "\u0640": None, **{chr(c): None for c in range(0x64B, 0x653)}})
_AR_NTH = {"اول": 1, "اولي": 1, "ثاني": 2, "ثانيه": 2, "تاني": 2, "تانيه": 2, "ثالث": 3, "ثالثه": 3, "تالت": 3, "تالته": 3,
           "رابع": 4, "رابعه": 4, "خامس": 5, "خامسه": 5, "سادس": 6, "سادسه": 6, "سابع": 7, "سابعه": 7, "ثامن": 8, "ثامنه": 8,
           "تامن": 8, "تامنه": 8, "تاسع": 9, "تاسعه": 9, "عاشر": 10, "عاشره": 10}
_AR_TEEN = {"حادي": 11, "حاديه": 11, **{k: v + 10 for k, v in _AR_NTH.items() if 2 <= v <= 9}}
_AR_CARD = {"واحد": 1, "اثنين": 2, "اتنين": 2, "ثلاثه": 3, "تلاته": 3, "اربعه": 4, "خمسه": 5, "سته": 6, "سبعه": 7,
            "ثمانيه": 8, "تمانيه": 8, "تسعه": 9, "عشره": 10}
_AR_B, _AR_E = r"(?<![\w])(?:[وفبلك]|لل|بال|وال)?", r"(?![\w])"
_AR_SLIDE = r"(?:ال)?(?:شريحه|سلايد|صفحه)"
_AR_SLIDES = r"(?:ال)?(?:شرائح|شريحتين|شريحتان|سلايدات|صفحات|صفحتين)"
_AR_CARDS = "|".join(_AR_CARD)
_AR_NTHS = "|".join(sorted(_AR_NTH, key=len, reverse=True))
_AR_TEENS = "|".join(sorted(_AR_TEEN, key=len, reverse=True))
_AR_ONE = re.compile(_AR_B + _AR_SLIDE + rf"\s+(?:رقم\s+)?(\d{{1,3}}(?![\d%])|(?:{_AR_CARDS}){_AR_E})")
_AR_MANY = re.compile(_AR_B + _AR_SLIDES + r"\s+(?:رقم\s+)?(\d{1,3}(?:\s*(?:,|،|و|-|\u2013|الي|حتي)\s*\d{1,3})*)")
_AR_THE = re.compile(_AR_B + _AR_SLIDE + rf"\s+(قبل\s+)?ال(اخيره?|(?:{_AR_TEENS})\s+عشره?|{_AR_NTHS})((?:\s+وال(?:{_AR_NTHS}|اخيره?))*){_AR_E}")
_AR_PRE = re.compile(_AR_B + rf"(اخر|{_AR_NTHS})\s+(?:شريحه|سلايد|صفحه){_AR_E}")


# "page 12 of the annual report", "صفحه 12 من التقرير": a page of a source, not of the deck
_ELSEWHERE = re.compile(r"\s+(?:(?:of|in|from)\s+(?!\s|(?:(?:the|this|my|our)\s+)?(?:deck|presentation|slides)\b)|"
                        r"(?:من|في)\s+(?!\s|(?:ال)?(?:عرض|شرائح|deck)))", re.I)
_PAGE = re.compile(r"pages?\b|صفح", re.I)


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


def named_slides(text: str, n: int) -> list[int]:
    """The slides of a deck of n that the text names, in either language; empty when it names none of them."""
    t = _FILE.sub(" deck ", str(text or ""))                          # "slide 4.pptx" is a file
    got: list[int] = []

    def card(w: str) -> int:
        w = w.lower()
        return int(w) if w.isdigit() else _NUM.get(w, 0)

    def nth(w: str) -> int:
        w = w.lower()
        return n if w in ("last", "final") else int(re.match(r"\d+", w).group(0)) if w[0].isdigit() else _NTH.get(w, 0)
    for rx in (_EN_ONE, _EN_MANY):
        for m in filter(_of_deck, rx.finditer(t)):
            got += _spread(m.group(1), card)
    before = _EN_BEFORE_LAST.search(t)
    if before:
        got.append(n - 1)
        t = _EN_BEFORE_LAST.sub(" ", t)
    for m in filter(_of_deck, _EN_NTH.finditer(t)):
        got += [nth(w) for w in re.findall(r"\d{1,2}(?:st|nd|rd|th)|[a-z]+", m.group(1), re.I) if w.lower() not in ("and", "or", "the")]
    for m in _EN_RUN.finditer(t):
        k = min(card(m.group(2)), n)
        got += range(1, k + 1) if m.group(1).lower() == "first" else range(n - k + 1, n + 1)
    got += [1] if _EN_COVER.search(t) else []
    got += [n] if _EN_CLOSE.search(t) else []
    a = t.translate(_AR_FOLD)
    for m in filter(_of_deck, _AR_ONE.finditer(a)):
        got.append(int(m.group(1)) if m.group(1).isdigit() else _AR_CARD[m.group(1)])
    for m in _AR_MANY.finditer(a):
        got += _spread(m.group(1), lambda w: int(w) if w.isdigit() else 0)
    for m in filter(_of_deck, _AR_THE.finditer(a)):
        w = m.group(2).split()
        k = n if w[0].startswith("اخير") else _AR_TEEN[w[0]] if len(w) > 1 else _AR_NTH[w[0]]
        got.append(k - 1 if m.group(1) else k)
        got += [n if x.startswith("اخير") else _AR_NTH[x] for x in re.findall(r"وال(\w+)", m.group(3))]
    for m in _AR_PRE.finditer(a):
        got.append(n if m.group(1) == "اخر" else _AR_NTH[m.group(1)])
    return sorted({int(x) for x in got if 0 < int(x) <= n})


_FILE = re.compile(r"\b\w[\w.()-]*\.pptx?\b", re.I)
_NEW = re.compile(r"(?<!\bthe )\b(?:new|another|separate|fresh)\s+(?:[\w-]+\s+){0,3}?(?:decks?|presentations?)\b|"
                  r"\b(?:\d{1,2}|" + "|".join(_CARD) + r")[- ]slides?\s+(?:on|about|for|covering|deck|presentation)\b|"
                  r"(?:^|[.!?:]\s+)(?:an?\s+)?(?:[\w-]+\s+)?(?<!\bthe )(?<!\bthis )(?<!\bmy )(?<!\bour )(?:decks?|presentations?)\s+(?:on|about|covering)\s", re.I)
_NEW_AR = re.compile(r"عرض\S*(?:\s+\S+)?\s+(?:ال)?جديد")
_PDF = re.compile(r"\b(?:to|as|in|into|a)\s+(?:an?\s+)?pdf\b|\bpdf\s+(?:version|copy|export|of)\b|(?:الي|الى|إلى|بصيغه|بصيغة|ملف|ك)\s*pdf", re.I)
_ASK_ONLY = re.compile(r"^\W*(?:(?:what|why|how|where|when|who|which|is|are|does|do)\b|(?:هل|ما|ماذا|لماذا|كيف|أين|متى|كم)\s)[^!]*[?؟]\s*$|"
                       r"^\W*(?:please\s+)?(?:summari[sz]e|explain|describe|review|check|read|tell me|لخص|اشرح|راجع)\b(?!.*(?:\b(?:and|then)\b|\sو))", re.I)


def job(text: str) -> str:
    """"add" (more slides), "new" (another deck), "pdf", "read" (a question, a summary), else "change"."""
    from meshpool_harness.office_intent import adds_slides, styled_deliverable
    t = str(text or "")
    if adds_slides(t):
        return "add"
    bare = _FILE.sub(" ", t)
    if styled_deliverable(t) or _NEW.search(bare) or _NEW_AR.search(t):
        return "new"
    if _PDF.search(t):
        return "pdf"
    return "read" if _ASK_ONLY.search(t) else "change"
