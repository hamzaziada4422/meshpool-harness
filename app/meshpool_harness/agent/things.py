"""The noun a piece of a request is about ("a cover letter to the bank" -> letter), whether a verb leads it, and which words two
texts share. How many things a request asks for is read in agent/asked.py."""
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
_WORD = re.compile(r"[^\W\d_][\w'\u2019-]*")

_INDEF = r"(?:an?|another|some|one|two|three|four|five|six|seven|eight|nine|ten|\d{1,2}|several|new)"
_POSS = r"(?:my|our|your|his|her|their|its)"
_DEF = r"(?:the|this|that|these|those|both|all|each|every)"
_PREP = re.compile(r"(?<![\w-])(?:to|for|by|at|as|in|into|on|onto|about|of|from|with|without|between|like|per|using|including|containing|"
                   r"comparing|covering|showing|listing|saying|telling|asking|explaining|called|named|titled|that|which|who|whose|"
                   r"where|when|while|because|so|has|have|based|over|under|after|before|during|against|via|through|"
                   r"\w{3,}ing(?=\s+(?:an?|the|my|our|your|his|her|their|two|three|some)\b))(?![\w-])", re.I)
_MAKES = re.compile(r"^(?:\W*(?:please|also|then|and|now|next|finally|kindly)\b)*\W*(?:make|create|build|generate|produce|prepare|draft|write|"
                    r"design|do|need|want|get|give|put together|draw up|we need|i need|(?:i|we)(?:'d| would) like)\b"
                    r"|^\W*(?:و)?(?:اعمل|اعملي|اعملوا|إعمل|اصنع|جهز|جهزي|حضر|حضري|أنشئ|انشئ|سوي|اكتب|اكتبي|صمم|صممي|أريد|اريد|عايز|عايزة|عاوز|"
                    r"عاوزة|محتاج|محتاجة|أحتاج|احتاج|أبغى|ابغى|ابي)(?:لي)?(?:\s+(?:لي|لنا|ليا))?\s+", re.I)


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


def led(piece: str) -> bool:
    """The piece starts with a verb: "check the spelling", "tell me the total". No name of a thing has "the" second."""
    return bool(re.match(rf"\s*(?!(?:{_INDEF}|{_POSS}|{_DEF})\b)[a-z'-]+ (?:me |us |up |out )?(?:{_INDEF}|{_POSS}|{_DEF})\s", piece, re.I))


def makes(piece: str) -> bool:
    """The piece is led by a verb that makes or asks for something new: "write", "I need", "اكتب"."""
    return bool(_MAKES.match(piece))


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
