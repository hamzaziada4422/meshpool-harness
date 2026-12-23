"""What a request asks to have made, read from its own grammar: "write a PARSER for my bank statements", "a deck about
tea and a POSTER for the shop" (used by agent/programs.py and agent/worksteps.py).

A list of words for programs never ends (parser, wizard, cron job, form, merger ...); the words for documents are few.
So it is asked the other way round: a thing that is not a known kind of document may be something that runs. Every
answer here is only ever a reason to keep a file: a word that is missing from the list leaves one build script beside
a document, it never hides one."""
from __future__ import annotations

import re

_DOCS = set("""
deck presentation slide slideshow powerpoint ppt pptx keynote pitch storyboard
document doc docx word pdf file report memo memorandum letter email mail message contract agreement nda lease will deed brief briefing
proposal plan paper whitepaper essay article post blog blogpost newsletter bulletin book ebook booklet chapter story novel poem script-draft
guide guideline manual handbook handout tutorial documentation policy procedure sop charter faq glossary note minute agenda itinerary
summary overview analysis study review assessment evaluation comparison research survey questionnaire quiz exam test worksheet lesson syllabus
curriculum course outline draft version copy translation transcript speech toast text caption bio profile description announcement press-release
release statement notice reminder-letter certificate diploma award badge card flashcard invitation invite event ticket voucher coupon label sticker
envelope menu recipe brochure flyer flier leaflet pamphlet catalogue catalog lookbook poster banner cover thumbnail infographic one-pager
onepager pager two-pager factsheet datasheet scorecard cv resume portfolio headshot application-letter cover-letter reference recommendation
excel xlsx spreadsheet workbook worksheet sheet tab table budget forecast projection model valuation dcf lbo comps p&l pnl ledger register log
cashflow balance-sheet statement invoice bill receipt quote quotation estimate order purchase-order offer tender bid payslip payroll timesheet
tracker schedule timeline roadmap calendar rota roster gantt planner checklist list inventory index csv tsv json xml database dataset data
chart graph plot diagram flowchart orgchart map drawing sketch illustration picture image photo png jpg jpeg svg logo icon wallpaper mockup
wireframe moodboard avatar qr barcode video clip movie film animation gif song music jingle audio narration voiceover recording podcast
subtitle zip archive bundle pack package folder kit template form-letter sample example set series section paragraph intro introduction
conclusion page-break abstract headline title slogan tagline name idea suggestion option answer question number figure markdown html-email
case scenario strategy swot persona framework matrix breakdown reconciliation audit appendix annex exhibit addendum amendment response reply
complaint appeal petition everything eulogy obituary teaser primer dossier digest minutes notes terms invoice-template family-tree tree track voice
""".split())
_PAGES = {"page", "website", "site", "webpage", "homepage", "dashboard"}      # a document only when the turn made a web page
# what a reply calls finished without handing over anything new
_PARTS = set("""number figure change edit fix update correction formula everything total rest result layout design branding colour color font
text work all both formatting rename renaming conversion cleanup split file folder row column cell name link photo""".split())

_MAKE = {"build", "make", "create", "write", "develop", "code", "program", "design", "draft", "compose", "generate", "prepare", "produce",
         "craft", "implement", "need", "want", "give", "get", "send", "record", "like", "love", "have", "provide",
         "deliver", "put"}
_LIGHT = {"make", "need", "want", "give", "get", "send", "like", "love", "have", "prepare", "put"}   # "make the title bigger" makes nothing new
_BEFORE = {"please", "you", "and", "then", "also", "plus", "just", "now", "kindly", "me", "us", "help", "so", "but", "first", "next",
           "finally", "hi", "hello", "hey", "ok", "okay", "yes"}
_WISH = {"want", "need", "like", "love", "you", "trying", "have", "us", "me", "help", "able"}
_SKIP = {"up", "out", "me", "us", "please", "also", "just", "now", "together", "new", "quick", "actually"}
_DEFINITE = {"the", "this", "these", "those", "my", "our", "your", "its", "his", "her", "their", "that"}
_DET = _DEFINITE | {"a", "an", "some", "any", "one", "another", "two", "three", "four", "five", "both", "few", "each", "every", "all", "more"}
_STOP = {"for", "about", "of", "on", "with", "from", "in", "to", "by", "at", "around", "regarding", "through", "as", "like", "against",
         "behind", "that", "which", "who", "whose", "where", "when", "whenever", "while", "and", "or", "plus", "but", "so", "if", "because",
         "using", "based", "called", "named", "titled", "i", "we", "they", "he", "she", "it", "you", "is", "are", "was", "will", "can",
         "could", "should", "would", "must", "has", "have", "please", "today", "tomorrow", "now", "asap", "again", "then", "works", "runs", "too", "also",
         "into", "after", "before", "between", "over", "under", "without", "instead", "ready", "each", "every", "per", "them", "me", "us", "not",
         "comparing", "showing", "explaining", "covering", "asking", "summarising", "summarizing", "describing", "listing", "inviting", "telling"}
_TOKEN = re.compile(r"[^\W_][\w'&+-]*|[.,;:!?()\n]")
_ENGLISH = {"the", "a", "an", "of", "to", "for", "my", "me", "and", "this", "in", "with", "it", "is", "on", "from", "please", "i", "we", "you",
            "at", "by", "or", "that", "about", "our", "your", "all", "into"}
_IN_A_FILE = re.compile(r"\b(?:in|as|into) (?:a |an )?(?:ms |microsoft |google )?(?:word|excel|powerpoint|pdf|docx|xlsx|pptx|docs|sheets|slides|"
                        r"spreadsheet)\b")

# Arabic, as plain() writes it: no vowel signs, one form of alef, teh marbuta as heh, final yeh dotted.
_AR_DOCS = set("""
عرض عروض تقديمي بريزنتيشن بوربوينت باوربوينت شرائح شريحه سلايد سلايدات تقرير تقارير ملف ملفات مستند مستندات وثيقه وثائق مذكره مذكرات خطاب
خطابات رساله رسايل رسائل ايميل بريد عقد عقود اتفاقيه خطه خطط مقترح مقال مقاله بحث دراسه تحليل ملخص تلخيص نبذه كتاب كتيب قصه دليل كتالوج بروشور
نشره منشور بوست بوستات ملصق ملصقات بوستر لافته بانر دعوه دعوات بطاقه بطاقات كرت كارت شهاده شهادات سيره فاتوره فواتير ايصال كشف كشوف قائمه قوايم
قوائم لسته جدول جداول ميزانيه موازنه اكسل اكسيل شيت وورد حاسبات توقعات رسم رسمه رسوم رسومات مخطط مخططات خريطه صوره صور شعار لوجو ايقونه تصميم
تصاميم فيديو مقطع صوت تسجيل تعليق ترجمه نص نصوص نسخه نسختين مسوده اختبار اسئله امتحان استبيان منهج درس منيو وصفه جدوله اجنده محضر اعلان اعلانات
عنوان كلمه خطبه سيناريو سكريبت_فيديو قالب ورقه اوراق ارقام بيانات مجلد ارشيف قسيمه تذكره عينه مثال تقويم روزنامه بدي_اف pdf excel word powerpoint
""".split())
_AR_PAGES = {"صفحه", "موقع", "داشبورد"}
_AR_PARTS = {"تعديل", "تعديلات", "تغييرات", "تحديث", "فروع", "نتيجه", "نتائج", "ترتيب", "تنسيق", "شي", "كل", "جميع", "كلها", "كله", "كلهم"}
_AR_VERB = (r"(?:[تان]?(?:سوي|سو|صمم|جهز|حضر|طلع|ولد|برمج|طور)|[تان](?:عمل|كتب|نشئ|نشيء|بني|صنع|عد|عط|عطي)|ابن|ادي|هات|سجل)")
_AR_WISH = r"(?:ابغي|ابغا|ابي|ابيك|بدي|بدنا|محتاج|محتاجه|احتاج|نحتاج|اريد|اريدك|نريد|عايز|عايزك|عايزه|عاوز|عاوزه|نبي|نبغي|ودي)"
_AR_MAKE = re.compile(rf"[وف]?(?:{_AR_VERB}(?:ي|وا|ني|يني|ل?ي|لنا|يلي|ولي)?|{_AR_WISH})")
_AR_SKIP = {"لي", "لنا", "لو", "سمحت", "من", "فضلك", "رجاء", "ان", "انك", "ممكن", "بس", "كمان", "ايضا", "منك", "الان", "بسرعه"}
_AR_JOIN = {"وهو", "وهي", "وهم", "ولكن", "وكل", "ولا", "وما", "ومن", "وفي", "وعن", "وعلي", "ومع", "واذا", "وان", "وكيف", "وهل", "وليس", "وكان", "وايضا",
            "وورد", "واحد", "واحده", "وثيقه", "وثائق", "وصف", "وصفه", "وقت", "ورقه", "وضع", "وصل"}


def plain(text) -> str:
    """Lower case, one kind of space and quote; Arabic without vowel signs, one form of alef, yeh and teh marbuta."""
    t = re.sub(r"[\u064b-\u065f\u0670\u0640]", "", str(text or "").lower())
    t = re.sub(r"[أإآٱ]", "ا", t).replace("ة", "ه").replace("ى", "ي").replace("\u2019", "'")
    return re.sub(r"[*`_\"]+|[ \t]+", " ", t).replace("  ", " ")


def _request(text) -> str:
    """The part of a message where a request is: its start and its end. A document pasted between them asks for nothing."""
    t = str(text or "")
    return plain(t if len(t) <= 5000 else t[:3000] + "\n" + t[-2000:])


def _one(word: str) -> list[str]:
    """The word and its singular."""
    w = word.removesuffix("'s")
    return [w, *([w[:-1]] if w.endswith("s") else []), *([w[:-2]] if w.endswith("es") else []), *([w[:-3] + "y"] if w.endswith("ies") else [])]


def is_document(word: str, made=(), parts: bool = False) -> bool:
    known = _DOCS | (_PARTS if parts else set()) | (_PAGES if {".html", ".htm"} & set(made) else set())
    last = word.rpartition("-")[2]
    return any(w in known for w in [*_one(word), *_one(last)])


def _phrase(tok: list[str], i: int) -> tuple[list[str], bool, int]:
    """The noun phrase from token i: its words, whether it is a definite one ("the title"), and where it ends."""
    n = len(tok)
    while i < n and tok[i] in _SKIP:
        i += 1
    definite = i < n and tok[i] in _DEFINITE
    words: list[str] = []
    while i < n and tok[i][0].isalnum():
        if words and i + 1 < n and _joins(words[-1], tok[i]) and tok[i + 1] not in _DET | _STOP and tok[i + 1][0].isalnum():
            words += [tok[i], tok[i + 1]]
            i += 2
            continue
        if words and (tok[i] in _STOP or is_document(words[-1]) and re.search(r"(?:ing|ed)$", tok[i])):
            break
        if not words and tok[i] in _STOP and tok[i] not in _DET:
            break
        if tok[i] not in _DET:
            words.append(tok[i])
        i += 1
    return words, definite, i


def _joins(before: str, word: str) -> bool:
    """Two words that describe one thing: "a sell-side or M&A deck", "a sales and marketing plan". Not "a parser and report"."""
    return not is_document(before) and (word == "or" or word == "and" and (
        before in ("profit", "cash", "revenue", "income", "risk", "health", "research", "finance", "question")
        or bool(re.search(r"(?:ing|(?<![eo]r)s)$", before))))


def _starts(tok: list[str], i: int) -> bool:
    """Is the verb at i the start of an order or a wish ("please write", "I want to build"), not part of a story?"""
    if i == 0 or not tok[i - 1][0].isalnum() or tok[i - 1] in _BEFORE:
        return True
    if tok[i - 1] in ("can", "could", "would", "will") and tok[i - 2:i - 1] == ["you"]:
        return True                                        # "I wondered if you could make"
    if tok[i] in ("need", "want") and tok[i - 1] in ("i", "we", "really", "also"):
        return True
    if tok[i] in ("like", "love") and tok[i - 1] in ("i'd", "we'd", "would") or tok[i] == "have" and tok[i - 2:i] in (["can", "i"], ["can", "we"]):
        return True
    return tok[i - 1] == "to" and i > 1 and tok[i - 2] in _WISH


def _english(text: str, made) -> list[bool]:
    tok = _TOKEN.findall(text)
    got: list[bool] = []

    def take(i: int, light: bool = False) -> None:
        words, definite, end = _phrase(tok, i)
        if not words or light and definite:
            return
        rest = " ".join(tok[end:end + 12])
        inside = _IN_A_FILE.search(re.split(r"\b(?:that|which|where|to|and|i|we)\b|[.;\n]", rest)[0])      # "a training program in Word"
        got.append(is_document(words[-1], made) or "qr" in words or bool(inside and words[-1] not in ("app", "game", "bot")))

    for i, w in enumerate(tok):
        if w == "set" and tok[i + 1:i + 2] == ["up"] and _starts(tok, i):
            take(i + 2)
        elif w in _MAKE and _starts(tok, i) and (w != "put" or tok[i + 1:i + 2] == ["together"]):
            take(i + 1, w in _LIGHT)
        elif w == "for" and i and tok[i - 1] in ("looking", "asking", "after"):
            take(i + 1)
        elif w in ("and", "plus", ",") and tok[i + 1:i + 2] and tok[i + 1] in ("a", "an", "another") and got:
            take(i + 1)
    if not got and tok and (tok[0] in ("a", "an") or re.search(r"(?:er|or)s?$", tok[0]) and len(tok) > 1 and tok[1] in ("for", "that", "which", "to")):
        take(0)                                            # no verb: "a parser for my statements"
    return got


def _arabic(text: str, made) -> list[bool]:
    tok = re.findall(r"[\w-]+|[.،,؛:!?؟\n]", text)
    known = _AR_DOCS | (_AR_PAGES if {".html", ".htm"} & set(made) else set())
    got: list[bool] = []
    i = 0
    while i < len(tok):
        if not _AR_MAKE.fullmatch(tok[i]):
            i += 1
            continue
        i += 1
        while i < len(tok) and (tok[i] in _AR_SKIP or _AR_MAKE.fullmatch(tok[i]) and not _known(tok[i], known)):
            i += 1
        if i < len(tok) and tok[i][0].isalnum():
            got.append(_known(tok[i], known) or tok[i] == "نموذج" and tok[i + 1:i + 2] in (["مالي"], ["تقييم"], ["ماليا"]))
    return got


def _known(word: str, known: set[str]) -> bool:
    w = word.removeprefix("ال")
    return any(x in known for x in (w, w.removesuffix("ا"), w.removesuffix("ين"), w.removesuffix("ات"), w.removesuffix("ات") + "ه"))


def other_than_documents(text: str, made=()) -> bool:
    """Does the request ask for a thing that is no known kind of document? `made`: the types the turn made. A language
    this cannot read counts as yes."""
    t = _request(text)
    if re.search(r"[\u0600-\u06ff]", t):
        return False in _arabic(t, made) + _english(t, made)
    words = re.findall(r"[^\W\d_]+", t)
    if not re.search(r"[a-z]", t) and words or len(words) > 3 and not _ENGLISH & set(words) and not any(is_document(w) for w in words):
        return True
    return False in _english(t, made)


_READY = re.compile(r"^(?:[^.;:!?\n]{0,60}? )?(?:is|are) (?:now |all |both |also |up and )?(?:ready|done|finished|complete|completed|live|working|running|"
                    r"built|installed|set up|in place)\b|^(?:[^.;:!?\n]{0,30}? )?(?:works|runs)\b")
_CLAUSE = re.compile(r"(?:^|[.,;:!?\n]|\band\b|\bso\b|\bnow\b)\s*(?=(?:the|your|this|my|our) )")
_AR_READY = re.compile(r"(?:^|[.،,؛:!?؟\n]|\bو(?=ال))\s*((?:[\w-]+ ){1,4})(?:صار |صارت |الان |الحين |بقي |بقت )?(?:جاهز|شغال|يعمل|تعمل|بيشتغل|بتشتغل)")


def handed_over(reply: str, made=()) -> bool:
    """Does the reply say a thing is ready that is no document: "The parser is ready", "الدالة جاهزة"?"""
    r = plain(reply)[:20000]
    for m in _CLAUSE.finditer(r):
        rest = r[m.end():m.end() + 160]
        words, _, end = _phrase(_TOKEN.findall(rest), 0)
        said = rest[rest.find(words[-1]) + len(words[-1]):].lstrip() if words else ""
        if words and not is_document(words[-1], made, parts=True) and "." not in rest[:rest.find(words[-1])] and _READY.search(said) \
                and not re.match(r"\.\w", said):
            return True
    known = _AR_DOCS | _AR_PARTS | (_AR_PAGES if {".html", ".htm"} & set(made) else set())
    return any(not any(_known(re.sub(r"^و(?=ال)", "", w), known) for w in m.group(1).split()) and re.search(r"[\u0600-\u06ff]", m.group(1))
               for m in _AR_READY.finditer(r))


_ABOUT = re.compile(r"\b(?:about|on|for|of|regarding|between|comparing|whether|how|why)\b")
_MORE = re.compile(r"(?:\band\b|\bplus\b|\balso\b|\bthen\b|(?<= )[&+/]|,|\bas well as\b)\s+(?:(?:also|then|please)\s+)?"
                   r"(?:(?:a|an|another|some|one|two|three|four|five|\d+)\b|(?!(?:if|whether|how|why|what|when|where|that)\b)[^\W\d_]+ "
                   r"(?:the|a|an|me|us|my|our|your|some|it as)\b)")
_WITH = re.compile(r"\bwith (?!(?:the|this|that|my|our|your|their|its|these|those|it|them|us|me)\b|\d+ (?:slides?|pages?|tabs?|sheets?)\b|"
                   r"(?:[^\W\d_]+ ){0,3}?(?:charts?|graphs?|tables?|numbers?|figures?|images?|pictures?|photos?|examples?|sources?|citations?|"
                   r"sections?|slides?|summary|colou?rs?|branding|logo|animations?|formulas?|columns?|rows?|tabs?|bullets?|headings?|titles?)\b)\w")
_LOOSE = re.compile(r"\band [^\W\d_]|\bplus\b|(?<= )[&+/] ?[^\W\d_]")


def more_than_one(texts) -> bool:
    """May a request ask for a second thing: "a deck and a poster", "a video with subtitles", "عرض وملصق"? Topics joined
    by "and" ("about tea and coffee") are one thing; when it is not clear what is asked for, yes."""
    named = 0
    for text in texts or ():
        t = _request(text)
        things = _english(t, ()) + (_arabic(t, ()) if re.search(r"[\u0600-\u06ff]", t) else [])
        if len(things) > 1 or False in things:
            return True
        named += len(things)
        if re.search(r"[\u0600-\u06ff]", t):
            words = re.findall(r"[^\W\d_]+", t)
            for i, w in enumerate(words):
                if w == "مع" or len(w) > 3 and w[0] == "و" and w not in _AR_JOIN and (
                        not w.startswith("وال") or not {"عن", "حول", "بخصوص", "بين"} & set(words[:i])):
                    return True
        elif not re.search(r"[a-z]", t) and re.search(r"\w", t):
            return True
        if _MORE.search(t) or _WITH.search(t) or re.search(r"\beverything\b", t):
            return True
        if any(not _ABOUT.search(t[max(t.rfind(".", 0, m.start()), t.rfind("\n", 0, m.start()), 0):m.start()]) for m in _LOOSE.finditer(t)):
            return True
    return not named
