"""How many things does a request ask for? "Write a letter to the bank, a budget and a checklist" asks for three,
"Write a letter to my mom, my dad and my sister" for one. Commas and "and" look the same in both, so they decide
nothing alone (agent/asked.py read every list as a list of things at first, and told the model that "my dad" was still
missing). What does, for any subject and in both languages:

- a piece is a thing of its own only when it names something a person is handed (`thing`: the noun it is about, "a
  cover letter" -> letter, says so) or a file, or is a job on a file;
- what follows a preposition belongs to it: "a report on the costs and the profit", "a flyer with a photo and a map".
  A piece leaves that reach only when it is built like the first thing and not like what follows the preposition:
  "a letter to THE bank, A budget";
- a job done to "it" or "them" goes on with the thing before.

In doubt there is no list: a list that is wrong costs a needless round and a wrong Progress tab."""
from __future__ import annotations

import re

SEP = "\u200b"                        # what follows it in a message is a note of the app
FILE = re.compile(r"[^\s\"'`<>|:*?,;()\[\]]+\.[A-Za-z][A-Za-z0-9]{1,4}(?![\w.])")
_AR = "\u0621-\u064a"

# ---------- what a person can be handed --------------------------------------------------------------------------------
# The nouns that name a piece of work on their own, whatever it is about. Not a list of requests: the subject, the verb
# and the wording do not matter, and a noun that is missing here only means that no list is kept.
_EN = frozenset("""
letter memo memorandum report paper brief briefing proposal plan budget forecast estimate quote quotation invoice receipt
bill contract agreement nda lease policy waiver certificate license cv resume résumé bio profile portfolio reference
checklist list agenda minutes schedule timetable calendar itinerary rota roster timeline roadmap tracker log register
inventory catalog catalogue directory menu recipe summary outline overview analysis swot review survey questionnaire quiz
exam test form worksheet template sheet spreadsheet workbook table chart graph diagram dashboard infographic model
calculator presentation deck slideshow slides slide poster flyer flier leaflet brochure pamphlet banner sign label card
invitation invite logo icon illustration drawing picture photo image map video draft email mail message text sms reminder announcement
newsletter post caption tweet ad advert advertisement article essay blog story poem song speech toast script program app
website webpage page site faq guide guidebook handbook manual tutorial readme document doc file pdf csv zip archive folder
backup copy version translation transcript note notes key description statement application petition complaint apology
reply response greeting slogan tagline okrs kpis questions ics vcard booklet ebook book syllabus curriculum lesson scorecard excel powerpoint ppt
""".split())
_AR_THING = frozenset("""
خطاب رسالة جواب ميزانية موازنة قائمة لستة ليستة جدول خطة دليل كتيب استمارة نموذج عقد اتفاقية فاتورة إيصال ايصال وصل سند سيرة
تقرير ملخص عرض مذكرة دعوة بطاقة كارت كرت شهادة إعلان اعلان بوستر ملصق منشور بوست إيميل ايميل بريد مقال مقالة كشف سياسة محضر
اختبار امتحان كويز أسئلة اسئلة استبيان وصفة منيو برنامج موقع صفحة تطبيق شعار لوجو رسم مخطط ملف مستند وثيقة ورقة نسخة ترجمة
كلمة خطبة قصيدة بيان تذكير ميثاق سجل حاسبة شريحة شرائح برزنتيشن بروشور فلاير لافتة إقرار توصية جواب شيت ميمو أجندة اجندة
تلخيص تحليل فولدر مجلد سيفي اكسل باوربوينت بوربوينت رد اعتذار تهنئة تحية قصة
""".split())
_AR_THING = _AR_THING | {re.sub("[أإآ]", "ا", w) for w in _AR_THING}
# "a budget tracker", "a profit and loss sheet": the word before them says what they hold, so "a budget and expense
# tracker" can be one thing
_HOLDS = frozenset("tracker template form sheet log page folder file table calculator model planner".split())
_WORD = re.compile(r"[^\W\d_][\w'\u2019-]*")

_INDEF = r"(?:an?|another|some|one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2}|several|new)"
_POSS = r"(?:my|our|your|his|her|their|its)"
_DEF = r"(?:the|this|that|these|those|both|all|each|every)"
_DETS = re.compile(rf"\b(?:({_INDEF})|({_POSS})|({_DEF}))\b", re.I)
_PREP = re.compile(r"(?<![\w-])(?:to|for|by|at|as|in|into|on|onto|about|of|from|with|without|between|like|per|using|including|containing|"
                   r"comparing|covering|showing|listing|saying|telling|asking|explaining|called|named|titled|that|which|who|whose|"
                   r"where|when|while|because|so|has|have|based|over|under|after|before|during|against|via|through|"
                   r"\w{3,}ing(?=\s+(?:an?|the|my|our|your|his|her|their|two|three|some)\b))(?![\w-])", re.I)
_HAS = frozenset("with without including containing has have comparing between covering showing listing called named titled".split())
# the last ones say what a thing holds: "خطة تشمل ميزانية" (a plan that includes a budget), "موقع بصفحة رئيسية" (with a home page)
_AR_PREP = re.compile(r"(?:^|\s)(?:(إلى|الى|في|كملفات|كملف)(?=\s)|(عن|حول|من|بين|على|مع|فيه|فيها|عليه|عليها|بها|به|ب|بـ|بدون|باسم|"
                      r"(?:شامل|متضمن)[ةا]?|(?:[يت](?:شمل|تضمن|ضم|حتوي|حوي|عرض|وضح|شرح|غطي|بين|ناقش|تناول|تكلم|تحدث|ركز|ذكر))(?:\s+على|\s+عن)?)(?=\s)|"
                      r"(?=(ب(?:ال)?)(?:صفح|صور|جدول|جداول|رسم|رسوم|خريط|ملخص|مقدم|قائم|نموذج|عنوان|شعار))|(لل|لـ|ل)(?=[" + _AR + r"]{2}))", re.I)
# "Add a chart", "include a summary", "ضيف جدول": the verb of what goes INTO a thing. What it names is a part of that thing,
# however it is listed; it makes nothing a person is handed on its own
_INTO = re.compile(r"^\W*(?:(?:also|then|and|please|now|just|next|finally|make sure (?:to|you)|be sure to)\s+)*(?:(?:add|include|insert|put|attach|embed|"
                   r"append|incorporate|merge|combine|replace)\b|(?:use|show|place|feature|mention|cover|contain|join|swap)\s+(?:an?|the|my|our|some|one|two|three)\b)"
                   r"|^\W*و?(?:أضف|اضف|أضيفي|اضيفي|ضيف|ضيفي|حط|حطي|ضع|ضعي|أدرج|ادرج|أدخل|ادخل|زود|أرفق|ارفق|استخدم|استعمل|اذكر|أذكر|ادمج|دمج|اجمع)\s", re.I)
_IN_IT = re.compile(r"\b(?:on|in|into|inside|within) (?:it|them)\b|(?:^|\s)(?:فيه|فيها|فيهم|عليه|عليها|بداخله|بداخلها)(?=\s|$)", re.I)
# "a chart and a table in the report", "a photo and a map on the poster": they go into a thing that is there
_IN_DOC = re.compile(r"\b(?:in|into|inside|on)\s+(?:the|my|our|your|this|that)\s+([\w'-]+(?:\s+[\w'-]+)?)\s*$", re.I)
_BOXES = frozenset("folder file zip archive directory desktop".split())
_SHEETS = frozenset("poster flyer flier leaflet brochure card page slide sign banner label menu website site cover".split())
# nouns that are mostly a part of something: they stand alone when they are asked for alone, not when they are added
PARTS = frozenset("table chart graph diagram picture image photo map logo icon drawing illustration page slide title "
                  "description key جدول رسم صورة خريطة شعار لوجو صفحة شريحة".split())
MOSTLY_PARTS = PARTS | frozenset("summary sheet form agenda outline ملخص نموذج".split())      # in a sentence after the one that names the thing
_WANTS_IT = re.compile(r"\b(?:who|which|that)\s+\w+\s+(?:an?|the|some)\b", re.I)            # "my boss, who wants a chart"
_SAME = re.compile(r"^\W*(?:(?:an?|another|one|the|و)\s+)*cop(?:y|ies)\b(?!\s+of\b)|^\W*و?نسخة\s+(?:إلى|الى|ل)"
                   r"|^\W*(?:one|two|three|four|five|\d+)[ -](?:pages?|slides?|sheets?|sides?)\W*$", re.I)       # "an email to Tom and a copy to Sara"
_BACK = re.compile(r"\b(?:it|its|them|itself)\b|^\W*(?:that|this|these|those)\b(?!\s+\w)|\bones?\W*$|(?:^|\s)[" + _AR + r"]{3,}(?:ها|هم|هما)(?:\s|$)", re.I)
_INSIDE = re.compile(r"\b(?:at|on) (?:the )?(?:top|bottom|end|start|beginning|side|back|front|cover|last page|first page)\b|\binside\b|^\W*save (?:as|to|in)\b", re.I)
_MAKES = re.compile(r"^(?:\W*(?:please|also|then|and|now|next|finally|kindly)\b)*\W*(?:make|create|build|generate|produce|prepare|draft|write|"
                    r"design|do|need|want|get|give|put together|draw up|we need|i need|(?:i|we)(?:'d| would) like)\b"
                    r"|^\W*(?:و)?(?:اعمل|اعملي|اعملوا|إعمل|اصنع|جهز|جهزي|حضر|حضري|أنشئ|انشئ|سوي|اكتب|اكتبي|صمم|صممي|أريد|اريد|عايز|عايزة|عاوز|"
                    r"عاوزة|محتاج|محتاجة|أحتاج|احتاج|أبغى|ابغى|ابي)(?:لي)?(?:\s+(?:لي|لنا|ليا))?\s+", re.I)
_READS = re.compile(r"^\W*(?:read|open|look at|check|use|using|take|load|go through|see|افتح|اقرأ|اقرا|شوف|راجع)\s", re.I)
_TO_EACH = re.compile(r"\b(?:to|both|each of|each|every one of)\s*$|\b(?:create|make|write|save|generate|produce)(?: me)?\s*$|(?:إلى|الى|كلا من|كل من)\s*$", re.I)


def _bare(w: str) -> str:
    w = re.sub("[\u064b-\u0652\u0640]", "", w.lower().replace("\u2019", "'"))
    return re.sub(r"'s$", "", w)


def _one(w: str) -> str:
    """The singular of an English noun."""
    if w in _EN:
        return w
    for end, new in (("ies", "y"), ("es", ""), ("s", "")):
        if w.endswith(end) and w[:-len(end)] + new in _EN:
            return w[:-len(end)] + new
    return ""


def _arabic(w: str) -> str:
    n = re.sub("[أإآ]", "ا", _bare(w))
    n = re.sub("^و?(?:بال|كال|لل|ال)(?=...)", "", n)
    for x in (n, re.sub("^و(?=....)", "", n), re.sub("(?:ين|ان|ات|ي|ك|نا)$", "", n), re.sub("(?:تين|تان|ين|ان|ات|تي|تك|تنا)$", "ة", n)):
        if x in _AR_THING:
            return x
    return ""


def thing(piece: str) -> str:
    """The noun of the thing a piece names ("a cover letter to the bank" -> "letter", "للميزانية الجديدة" -> "ميزانية"), or
    "" when it names nothing a person can be handed."""
    t = piece.strip(" .,;:!\u060c\u061b\"'()")
    t = re.sub(r"(?:\W+(?:pls|plz|please|thanks|thx|asap|now|today|too|made|done|ready|من فضلك|لو سمحت))+\W*$", "", t, flags=re.I)
    m = _MAKES.match(t)
    if m and re.search("[" + _AR + "]", m.group()):
        t = t[m.end():]
    m = _PREP.search(t)
    run = t[:m.start()] if m and m.start() else t
    en = re.match(r"[^" + _AR + r"]*", run).group()             # "checklist \u0644\u0644\u0640 launch": the English noun ends where Arabic starts
    toks = _WORD.findall(en)
    if toks and re.search("[a-z]", toks[-1], re.I):
        return _one(_bare(toks[-1]).split("-")[-1])
    ar = re.findall("[" + _AR + "\u064b-\u0652\u0640]+", run)
    if not ar:
        return ""
    return _arabic(ar[0])


def many(piece: str) -> bool:
    """The thing a piece names is more than one ("3 letters", "these files")."""
    t = piece.strip(" .,;:!\"'()")
    m = _PREP.search(t)
    toks = _WORD.findall(t[:m.start()] if m and m.start() else t)
    last = _bare(toks[-1]) if toks else ""
    return bool(re.match("[a-z]", last)) and _one(last) != last or bool(re.search("[" + _AR + "](?:ات|ين)(?:\\s|$)", t))


def goes_back(piece: str) -> bool:
    """The piece is about the thing before it: "send it to me", "at the top"."""
    return bool(_BACK.search(piece) or _INSIDE.search(piece))


def _det(piece: str) -> str:
    """How a piece points: "a" (new), "my", "the", or "" (says nothing)."""
    m = _DETS.match(piece.strip())
    return "" if not m else "a" if m.group(1) else "my" if m.group(2) else "the"


class _Piece:
    """The thing at the head of a piece, and what its last preposition is about."""

    def __init__(self, text: str):
        self.text = text
        self.noun = thing(text)
        self.arabic = bool(re.match("[^A-Za-z]*[" + _AR + "]", text))
        if self.arabic:
            ms = list(_AR_PREP.finditer(text))
            self.prep = "" if not ms else "has" if ms[-1].group(2) or ms[-1].group(3) else "to"
            after = text[ms[-1].end():] if ms else ""
            self.det = "the" if re.match(r"\s*(?:ال|لل)", self._head()) else "a"
            self.obj = "the" if after.startswith("ال") or ms and ms[-1].group(4) == "لل" else "a"
        else:
            head = next(iter(_DETS.finditer(text)), None)
            ms = [m for m in _PREP.finditer(text) if m.start()]
            self.prep = "" if not ms else ms[-1].group().lower()
            self.det = "" if not head or ms and head.start() > ms[0].start() else _det(text[head.start():])
            self.obj = _det(text[ms[-1].end():]) if ms else ""
            if any(m.group().lower() in _HAS or m.group().lower().endswith("ing") for m in ms) or _WANTS_IT.search(text):
                self.prep = "with"

    def _head(self) -> str:
        toks = self.text.split()
        return toks[1] if len(toks) > 1 and _MAKES.match(self.text) else toks[0] if toks else ""


def _own(last: _Piece, p: _Piece, making: bool) -> bool:
    """`p` stands next to the thing `last` names, not next to what `last` says about it."""
    if not p.noun or led(p.text) or _INSIDE.search(p.text) or _SAME.search(p.text) or p.det != "a" and goes_back(p.text):
        return False                                      # "a tweet to promote it" is a thing, "send it to me" is not
    if p.prep and p.prep == last.prep != "with" and last.noun and not p.arabic:
        return True                                       # "the contract as text and the letter as text"
    if p.arabic and last.arabic:
        if not last.prep:
            return last.noun != "" and (p.det == "a" or last.det == "the" and making)
        return p.det == "a" and (last.prep == "to" or last.obj == "the")
    if not last.prep:
        if p.det == "a":
            return bool(last.noun or not led(last.text) or making or FILE.search(last.text))     # not "add a flag, a test"
        return bool(last.noun) and (making if p.det else True) and (not p.det or p.det == last.det)
    if last.prep == "with":
        return False
    if p.det == "a":
        return last.obj != "a" or last.prep == "to"
    # "a letter to the bank, budget and checklist" is a list in a hurry; "a guide to the invoices and contracts" is not
    # nor is "a policy for email, text and phone use": there the first of them has no "the" either
    return not p.det and bool(last.noun) and last.prep in ("to", "for") and bool(last.obj) and not many(p.text)


def _job(piece: str) -> bool:
    """A job on a file of its own: "add a total to sales.xlsx", "zip both"."""
    m = FILE.search(piece)
    return bool(m and not _INSIDE.search(piece) and piece[:m.start()].strip() and not _PREP.match(piece.strip()) and not _BACK.search(piece[:m.start()])
                and not _det(piece)) or bool(re.match(r"\w+ (?:both|all)(?: of them)?$", piece.strip(), re.I))


def _asks_new(piece: str) -> bool:
    """"make a budget", "write me the letter": a making verb with a thing of its own."""
    m = _MAKES.match(piece)
    rest = re.sub(r"^\s*(?:me|us)\s+", "", piece[m.end():]) if m else ""
    return bool(m and thing(rest or piece) and (_det(rest) == "a" or re.match("[" + _AR + "]", piece.strip())
                                                and not goes_back(piece)) and not _INSIDE.search(piece))


def led(piece: str) -> bool:
    """The piece starts with a verb: "check the spelling", "tell me the total". No name of a thing has "the" second."""
    return bool(re.match(rf"\s*(?!(?:{_INDEF}|{_POSS}|{_DEF})\b)[a-z'-]+ (?:me |us |up |out )?(?:{_INDEF}|{_POSS}|{_DEF})\s", piece, re.I))


def makes(piece: str) -> bool:
    """The piece is led by a verb that makes or asks for something new: "write", "I need", "اكتب"."""
    return bool(_MAKES.match(piece))


def goes_in(piece: str) -> bool:
    """The piece says what goes into a thing: "add a chart", "حط خريطة"."""
    return bool(_INTO.match(piece))


def _works(piece: str) -> bool:
    """The piece is led by a verb that makes nothing new: "add a chart", "merge the letter", "update sales.xlsx"."""
    return not _MAKES.match(piece) and (goes_in(piece) or led(piece) or _job(piece))


def stands(piece: str) -> bool:
    """A sentence, a line or a row that asks for one thing of its own."""
    return not _SAME.search(piece) and bool(_asks_new(piece) or thing(piece) and _det(piece) == "a" and not _INSIDE.search(piece))


def _in_doc(piece: str) -> bool:
    m = _IN_DOC.search(piece)
    n = thing(m.group(1)) if m else ""
    return bool(n) and n not in _BOXES and (n in _SHEETS or not re.match(r"on\b", m.group(), re.I))


def things(pieces: list, seps: list, strong: tuple = ()) -> list:
    """The things among the pieces of one sentence, each with what belongs to it. `seps[i]` stood before `pieces[i]`;
    `strong`: the indexes that come after "and also", "then" or ";", which can hold any other job too."""
    if len(pieces) < 2:
        return pieces
    if any(re.search(r"\bor\b|(?:^|\s)(?:أو|او)\s", p, re.I) for p in pieces[1:]):
        return [_join(pieces, seps)]
    k = max((i for i, p in enumerate(pieces) if _IN_IT.search(p) or i and _in_doc(p)), default=-1)
    while k > 0 and not (_MAKES.match(pieces[k]) or goes_in(pieces[k]) or led(pieces[k])):
        k -= 1
    if k >= 0:                                            # "..., I want a photo and a map on it": all of it is about the thing before
        pieces, seps, strong = pieces[:k + 1], seps[:k + 1], tuple(i for i in strong if i < k)
        if k < 1 or len(pieces) < 3:
            return [_join(pieces, seps)]
        pieces, seps = pieces[:k], seps[:k]
    making = bool(_MAKES.match(pieces[0]))
    out, last = [[0]], _Piece(pieces[0])
    named = [bool(FILE.search(p)) and not re.sub(r"\W|^(?:the|both)\b", "", FILE.sub("", p, count=1), flags=re.I) for p in pieces]
    f0 = FILE.search(pieces[0])
    each = f0 is not None and _TO_EACH.search(pieces[0][:f0.start()]) is not None and not last.noun      # "add a total to a.xlsx and b.xlsx"
    nouns = [thing(p) for p in pieces]
    if making and nouns[0] and nouns[0] not in PARTS and all(n in PARTS and not _asks_new(p) for n, p in zip(nouns[1:], pieces[1:])):
        return [_join(pieces, seps)]                      # "a menu for my cafe, a drinks page and a dessert page"
    works = _works(pieces[0])                             # the verb in charge: what follows "add" is added, whatever it is
    for i in range(1, len(pieces)):
        t = pieces[i]
        p = _Piece(t)
        if goes_in(t) and not _job(t) or works and not (named[i] or _asks_new(t) or _job(t) and not thing(t) or led(t) or i in strong and not goes_in(pieces[out[-1][0]])):
            works = works or goes_in(t)
            out[-1].append(i)
            continue
        works = _works(t)
        if named[i]:
            new = each
        elif i in strong:
            new = _own(last, p, making) or _asks_new(t) or not goes_back(t) and not _SAME.search(t) and (
                last.prep != "with" and (bool(p.noun) or p.det == "a") or
                led(t) or bool(FILE.search(t))
                or re.match("[" + _AR + "]", t) is not None and len(t.split()) > 1)
        else:
            unknown = len(pieces) > 2 and making and last.noun and not last.prep and p.det == "a" == _det(t) and not goes_back(t) and not _SAME.search(t)
            new = _own(last, p, making) or unknown or _asks_new(t) or _job(t) and (len(out) > 1 or not t.lower().endswith(("both", "all")))
        if new:
            out.append([i])
            last = p
        else:
            out[-1].append(i)
            if not p.noun and _PREP.match(t):
                last = _Piece(_join([pieces[x] for x in out[-1]], [seps[x] for x in out[-1]]))
    if any(_Piece(pieces[g[0]]).det in ("the", "my") for g in out[1:]) \
            and any(not _PREP.match(pieces[x]) for g in out for x in g[1:]):
        return [_join(pieces, seps)]                      # "make the letter, the budget and the checklist shorter": one job on three
    got = [_join([pieces[x] for x in g], [seps[x] for x in g]) for g in out]
    if len(got) == 2 and len(pieces) == 2 and not strong and not named[1]:
        a, b = _Piece(got[0]), _Piece(got[1])                # "a budget and expense tracker": one determiner, one thing or two
        if not b.det and not a.arabic and not a.prep and b.noun in _HOLDS:
            return [got[0] + seps[1] + got[1]]
    keep, reading = [], False                             # "use a photo, a map and a logo": all of it is what goes in
    for g, x in zip(out, got):
        reading = bool(_READS.match(x)) or reading and not (_asks_new(x) or _job(x) or led(x) or g[0] in strong)
        keep += [] if reading else [x]
    return keep


def _join(pieces: list, seps: list) -> str:
    return pieces[0] + "".join(s + p for s, p in zip(seps[1:], pieces[1:]))


# ---------- what a text is about -----------------------------------------------------------------------------------------
POLITE = re.compile(r"^\s*(?:(?:please|pls|plz|hi|hello|hey|ok|okay|so|now|and|also|then|next|finally|plus|first|"
                     r"(?:can|could|would|will) (?:you|u)|(?:can|could|may) (?:i|we)(?: (?:also|just|please))*(?: (?:get|have))?|(?:i|we)(?:['\u2019]d(?: also)? like| (?:(?:also|just|still) )?(?:need|want|would (?:also )?like))(?: you)?(?: to)?|\u0645\u0646 \u0641\u0636\u0644\u0643|"
                     r"\u0644\u0648 \u0633\u0645\u062d\u062a|\u0645\u062d\u062a\u0627\u062c|\u0639\u0627\u064a\u0632|\u0639\u0627\u0648\u0632|\u0623\u0631\u064a\u062f|\u0627\u0631\u064a\u062f|\u0648?\u0643\u0645\u0627\u0646|\u062b\u0645)\b[,:]?\s*)+", re.I)
_STOP = frozenset("""the and for with from into that this then also make made write create draft prepare build give
send add put get need want file files folder separate short long new list text word excel page copy one two three each some
your our her his its their about after before who all please own number""".split())


def norm(w: str) -> str:
    w = re.sub(r"[\u064b-\u0652\u0640]", "", w.lower())
    w = re.sub("[\u0623\u0625\u0622]", "\u0627", w).replace("\u0629", "\u0647").replace("\u0649", "\u064a")
    if re.match("[\u0621-\u064a]", w):
        w = re.sub("^(?:\u0648|\u0641)?(?:\u0628\u0627\u0644|\u0643\u0627\u0644|\u0644\u0644|\u0627\u0644)(?=..)", "", w)
    return w


def words(text: str) -> list:
    """The words that carry a text's subject, in a form that "answer"/"answers" and "العقد"/"للعقد" share."""
    out = []
    for w in re.findall(r"[^\W_]+", str(text or "")):
        n = norm(w)
        if len(n) >= 2 and n not in _STOP and not n.isdigit() and n not in out:
            out.append(n)
    return out


def alike(a: str, b: str) -> bool:
    if a == b:
        return True
    if min(len(a), len(b)) < 3:
        return False
    if re.match("[\u0621-\u064a]", a):
        s, long = sorted((a, b), key=len)
        return s in long or len(s) >= 4 and a[:4] == b[:4]
    return min(len(a), len(b)) >= 4 and a[:4] == b[:4]
