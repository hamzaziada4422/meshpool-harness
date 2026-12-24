"""What a message wants from make_image, and whether a reply says that it is there (agent/picture_turn.py acts on it).

  asked(text)          how many pictures the message plainly asks for; None when it does not say.
  intent(text, ...)    (kind, sure). kind: "new", "change" or "" for a message that wants neither. sure: the words alone
                       are plain enough for the app to make, and pay for, the picture when the model does not.
  says_there(reply)    the reply says that the picture is made or changed.
  promises(reply)      the reply says that it is about to be, and nothing else.
  waits(reply)         the reply asks the person for something first.

What the app does by itself (pay, hold back, say that some are missing) rests on agent/picture_forms.py alone: the whole
message has to be one plain sentence. The wider lists here only say what a message may be about; at most a reply that speaks
of nothing but a picture is sent back once for it."""
from __future__ import annotations

import re

from meshpool_harness.agent import make_image as MI
from meshpool_harness.agent import picture_forms as PF

# ------------------------------------------------------------------------------------------------ how many
_THINGS = rf"(?:{PF.ONE_PIC}s?|sketches)\b"
# More than one, or no telling: then nothing is held back.
SEVERAL = re.compile(
    rf"(?i)\b(?:{PF.MANY[:-2]}|several|few|some|multiple|many|different|each|every|both|all|series|set|collection|pair|couple|pack|batch|also|"
    r"then)\b"
    r"|(?:^|\s)و?(?:صور|نسخ|عدة|بعض|كل|مختلفة|شعارات|رسومات|ملصقات|أيقونات|مجموعة|ثم|أيضا|أيضًا)(?=\s|$)|\sوصور"
    rf"|\band (?:an?|another|the) (?:[a-z'-]+ ){{0,3}}?(?:{_THINGS}|version\b)")


def number(v) -> int | None:
    """3, "3", "three", "3 versions", "ثلاث" as a number."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"\d+", str(v))
    return int(m.group()) if m else next((PF.NUMBERS[w] for w in re.findall(r"\w+", str(v).lower()) if w in PF.NUMBERS), None)


def asked(text: str) -> int | None:
    """How many pictures the message asks for, when it is one plain ask (picture_forms.count); None when it is not clear.
    None holds nothing back and calls nothing missing."""
    text = str(text or "")
    return 1 if MI._AGAIN.match(text.strip()) else PF.count(text)      # Try again: what follows is only the description


_SAID = re.compile(rf"(?i)\b(?:here (?:are|is)|there are|made|created|drew|generated|have|all|the|your|these)\s+(?:(?:you|all|the|your)\s+)*"
                   rf"(?:{PF.NUM}(?:\s+{PF._BETWEEN}{{0,3}}?{PF.MANY}|\s*(?:[.!,]|$))|(?P<both>both)\b)")


def said_count(final: str) -> int | None:
    """How many pictures the reply says there are, when it is more than one."""
    if re.search(r"(?i)\b(?:in all|total|altogether|so far|earlier)\b", final):
        return None
    m, ar = _SAID.search(final), re.search(rf"(?<!\w){PF.NUM}\s+صور(?!\w)|(?P<two>صورتين|صورتان|الصورتان)", final)
    n = (2 if m["both"] else number(m["n"])) if m else (2 if ar["two"] else number(ar["n"])) if ar else None
    return n if n and 1 < n < 1900 else None


# ------------------------------------------------------------------------------------------------ what is wanted
# Said about the picture, not to have it now: a question, a price first, "not yet", a drawing made of letters, code.
_HOLD = re.compile(
    r"(?i)\b(?:don['’]?t|do not|never|without)\s+(?:\w+\s+)?(?:mak|creat|draw|generat|start|paint|produc|pay|spend|send|us(?:e|ing) (?:the )?(?:tool|credit)|do\b)"
    r"|\bnot (?:yet|now)\b|(?:^|[.,;]\s*)(?:but\s+)?wait\b|\bbefore (?:you|making|drawing|creating|generating|doing|that)\b|\bfirst,?\s+(?:tell|show|ask|say|describe|"
    r"explain|give|let|list|suggest)\b|\b(?:tell|ask|show|describe|explain|check with)\b[^.!?\n]*\bfirst\b|\b(?:just|only) (?:describe|tell|explain|the idea)"
    r"|\bdescribe (?:it|how|what)\b|\bhow (?:much|to|do|does|can|could|would|should|many)\b|\b(?:tell|show|give) me (?:the|its|a) (?:price|cost|prompt)\b"
    r"|\b(?:ascii|unicode|text art|emojis?|pseudo)\b|\b(?:with|using|from|in|out of) (?:only )?(?:letters|characters|symbols|text|words|keyboard)\b"
    r"|\b(?:a|the|me) prompts?\b|\bprompt (?:for|to)\b|\bif (?:it|that|you|this|the)\b|\bwhat if\b|\bonly if\b"
    r"|\b(?:scripts?|snippets?|source code|functions?|api|python|javascript|typescript|call \w+_\w+|\w+_image)\b"
    r"|^\s*(?:do (?:you|we|i|they)|does|did|are|is|was|have|has|what|why|which|who|where|when|should|may|shall)\b"
    r"|لا\s+(?:ترسم|تنشئ|تصنع|تعمل|تبدأ|تصمم|تغير|تعدل)|ليس الآن|ليس بعد|قبل أن|أولا|أولًا|أولاً|كم\s|السعر|سعر|التكلفة|تكلفة|كيف|فقط صف|صف\w*\s+فقط|بالحروف|بالرموز|"
    r"(?:^|\s)هل\s+(?!يمكنك|تستطيع|ممكن)|(?:^|\s)(?:ال)?كود(?=\s|$)|بايثون|سكربت")
_POLITE = r"(?:(?:please|now|ok|okay|hi|hello|hey|great|nice|thanks|and|also|so|yes|then)[,.!\s]+)*" + MI._CAN + r"(?:(?:please|also|now|just|kindly)\s+)?"
_POLITE_AR = r"(?:(?:من فضلك|لو سمحت|الآن|والآن|طيب|شكرا|شكرًا|حسنا|هل يمكنك أن|ممكن|هل يمكنك)[،,.!\s]+)*و?"
_AT = r"(?:^\s*|[.!?\n;]\s*|,\s*(?:and\s+|then\s+)?|\b(?:and|then|but)\s+)" + _POLITE
# "Make me a picture", "صمم لي شعار": of what? The app has nothing to go by.
_OF_NOTHING = re.compile(
    rf"(?i)\s*{_POLITE}(?:make|create|generate|design|draw|paint|sketch|do|give|get|need|want|i need|i want)\s+(?:(?:me|us)\s+)?(?:(?:an?|some|another|one|\d+|two|"
    rf"three|four)\s+)?(?:(?:nice|new|good|cool|beautiful|great|different)\s+)*{_THINGS}(?:\s+(?:for (?:me|us)|please|now|here|today))*[\s.!?]*"
    rf"|\s*{_POLITE_AR}\w+\s+(?:(?:لي|لنا)\s+)?(?:صور[ةه]?|شعار\w*|رسم[ةه]?|ملصق\w*|لوجو|لوغو)(?:\s+(?:من فضلك|جديد[ةه]?|جميل[ةه]?))*[\s.!؟]*")
_ANOTHER = re.compile(
    rf"(?i)\s*{_POLITE}(?:(?:make|create|draw|generate|do|give|get|show)\s+(?:(?:me|us)\s+)?|i(?:'d| would)? (?:want|like|need)\s+)?(?:another|one more|a different|a new|try)\s*"
    rf"(?:one|again|version|variation|{_THINGS})?(?:\s+(?:of (?:it|this|that)|please|like (?:it|this|that)))*[\s.!?]*"
    rf"|\s*{_POLITE}(?:do (?:it|that) )?again(?:\s+please)?[\s.!]*"
    r"|\s*كمان\s+(?:واحد[ةه]|صور[ةه])[\s.!]*"
    r"|\s*(?:(?:اعمل|ارسم|أنشئ|أعطني|أريد)\s+(?:لي\s+)?)?(?:(?:كمان\s+)?(?:واحد[ةه]|صور[ةه]|نسخ[ةه])\s+)?(?:كمان|[أا]خرى|ثانية|تانية|مرة أخرى|مرة ثانية|غيرها)(?:\s+من فضلك)?[\s.!؟]*")
# Another job, whatever else the message says about the picture: its answer is text or a file of another kind.
_OTHER_JOB = re.compile(
    rf"(?i){_AT}(?:describe|translate|summari[sz]e|write(?!\s+[\"'“«])|explain|read|list|extract|caption|identify|tell|transcribe|check|count|compare|find|"
    r"calculate|save|send|share|post|upload|rename|move|copy|delete|print|open|show me (?:what|how)|look (?:at|for|up)|analy[sz]e|review|search|ocr|explain|"
    r"what|who|where|why|how|is|are|does|do you)\b"
    r"|\b(?:tables?|lists?|spread ?sheets?|sheets?|excel|csv|json|docx?|pdf|documents?|reports?|e-?mails?|messages?|letters?|captions?|summary|summaries|"
    r"translations?|paragraphs?|poems?|story|stories|essays?|slides?|presentations?|powerpoint|word (?:file|doc\w*)|decks?|calendars?|contacts?|notes?|expenses?|budgets?|rows?|"
    r"columns?|cells?|databases?|html|recipes?|articles?|tweets?|videos?|songs?|editable|searchable|tasks?|reminders?|folders?|quiz|"
    r"grammar|spelling|typos?|bugs?|buttons?|palettes?|hex|alt text|ideas?|meetings?|events?|appointments?|alarms?|timers?|contracts?|agreements?|invoices?|leases?|"
    r"polic(?:y|ies)|polls?|plans?|conclusions?|albums?|online)\b|\w\.(?:py|js|ts|xlsx?|docx?|pptx?|pdf|csv|txt|md|html?|css|json)\b"
    r"|\b(?:in)?to (?:plain |readable )?(?:text|words|english|arabic|french|spanish|german|markdown|usd|dollars?|euros?)\b"
    r"|\b(?:to|into|as|in) (?:an? )?(?:png|jpe?g|webp|gif|svg|heic|bmp|tiff?|ico)\b|\b\d*\s?[kmg]b\b|\bmy (?:wallpaper|desktop|profile|background)\b"
    r"|\b(?:it|that|this|them|go|put) back\b|\bundo\b|\boriginal\b"
    r"|(?:^|\s)[وفبلك]?(?:ال|لل)?(?:جدول|قائمة|ملف|رسالة|تقرير|ملخص|مصاريف|مصروفات|ملاحظات|مستند|وثيقة|عرض|شرائح|بريد|إيميل|نص|قصة|قصيدة|تعليق|وصف|إكسل|اكسل|وورد|"
    r"تقويم|دولار|جنيه|ريال|العربية|الإنجليزية|الانجليزية)(?=[\s.،؟!]|$)"
    r"|(?:^|[.،؟!\n]\s*|\sو|\s)(?:ترجم|لخص|لخّص|صف|اكتب|[إا]شرح|[إا]قرأ|استخرج|احسب|أرسل|ارسل|احفظ|راجع|تحقق|ما|ماذا|من هو|أين|لماذا|كم)(?=\s)")
_FILE = re.compile(r"(?i)[^\s\"'`(),:;]+\.(?:png|jpe?g|webp|gif|heic|bmp|tiff?)\b")
_PIC = r"(?:pictures?|photos?|photographs?|images?|logos?|icons?|pics?|drawings?|posters?|screenshots?)"
_THE = r"(?:(?:the|my|our|his|her|their|its|this|that|these|those|all|every)\s+)"
_EDIT = re.compile(
    rf"(?i){_AT}(?:"
    rf"(?:make|turn|render|i(?:'d| would)? (?:want|need|like))\s+(?:(?:it|this|that|them|him|her|me(?!\s+(?:an?|some)\b)|everything)|{_THE}[\w'.-]+(?:\s+[\w'.-]+){{0,4}}|\S+\.\w{{3,4}})\s+\S"
    rf"|{_THE}[\w'-]+(?:\s+[\w'-]+)?\s+(?:should|must|needs? to|has to)\s+be\s+\S"
    rf"|(?:change|edit|modify|adjust|fix|improve|replace|swap|colou?r|paint|fill|convert|transform|clean(?: up)?|widen|extend|expand|soften)\s+(?:it|this|that|them|{_THE}?[\w'.-]+)"
    rf"|(?:remove|erase|cut out|take (?:out|away|off)|get rid of|hide|drop)\s+(?!(?:it|this|that|them)\s*(?:[.!?]|$)|{_THE}{_PIC}\b){_THE}?(?:an?\s+)?[\w'.-]+"
    rf"|(?:add|put|place|give|insert|include)\s+(?!(?:it|this|that|these|those|me|us)\b|{_THE}{_PIC}\b)\S"
    r"|write\s+[\"'“«]"
    r"|(?:recolou?r|crop|rotate|resize|flip|mirror|blur|sharpen|brighten|darken|lighten|colou?ri[sz]e|upscale|enhance|retouch|restyle|restore|straighten|zoom)\b)"
    rf"|(?:^|[.!؟\n]\s*|،\s*|\sثم\s+){_POLITE_AR}ت?(?:[إا]?جعل|خل|خلي|خلّي|غي[ّ]?ر|تغيير|حو[ّ]?ل|[أا]زل|إزالة|احذف|امسح|شيل|لو[ّ]?ن(?=ها|ه|\s+\S+(?:\s+\S+)?\s+(?:بال|إلى))|كب[ّ]?ر|صغ[ّ]?ر|[إا]قلب|دو[ّ]?ر|[أا]ضف|ضيف|بد[ّ]?ل|استبدل|"
    r"عد[ّ]?ل|حس[ّ]?ن|وض[ّ]?ح|نظ[ّ]?ف|فت[ّ]?ح|غم[ّ]?ق|قص)(?:ها|ه|هم|لي)?\s*(?:\s\S|$)")
_AR_NOUN = re.compile(r"صور[ةه]|شعار|لوجو|لوغو|ملصق|بوستر|أيقون|ايقون")
# "a clear picture of our finances", "paint a picture of what the market looks like": told in words, not drawn
_FIGURE = re.compile(
    rf"(?i)\b(?:clear|clearer|full|fuller|complete|whole|overall|better|bigger|big|general|accurate|mental)\s+(?:picture|image)s?\b(?:\s+of\b|\s*[.!?]*$)"
    r"|\b(?:picture|image|sketch)\s+(?:of|about)\s+(?:what|how|why|where|whether|when|life|(?:the|our|my|your|their)\s+(?:\w+\s+)?(?:situation|market|econom\w+|finances?|budget|"
    r"state|status|progress|costs?|sales|future|problem|risks?|competition))\b")
_THIS = re.compile(r"(?i)\b(?:it|this|that|these|those|me|him|her|them|us|my|attached|picture|photo|image)\b|هذ[اه]|هذه|الصور|صورتي|المرفق")


def intent(text: str, picture: bool, before: bool = False, code: bool = False) -> tuple[str, bool]:
    """picture: one is attached to the message or named in it. before: the message comes right after a picture made in
    this chat, so that "make it blue" is about that one. code: a Code chat, where "it" is as often the program.

    sure is only said of a message that fits a plain form as a whole (picture_forms.py)."""
    own = _FILE.sub("the picture", str(text or "")).strip()   # "make logo.png blue" asks for no logo
    if not own or len(own) > 2000:
        return "", False
    held, other = bool(_HOLD.search(own)), bool(_OTHER_JOB.search(own))
    if MI._AGAIN.match(own):
        return "new", True
    if before and not picture and _ANOTHER.fullmatch(own):
        return "new", not held
    noun = bool(re.search(MI._NOUN, own, re.I) or _AR_NOUN.search(own))
    if MI.asks(own, code=code) and not _FIGURE.search(own) and (noun or MI._SUBJECT.search(re.sub(r"[؟?!.،,]", " ", own)) or PF.plain_new(own)):
        return "new", not (held or other or _OF_NOTHING.fullmatch(own)) and PF.plain_new(own)
    if held or not (picture or before):
        return "", False
    after = before and not picture
    if PF.plain_change(own, after) and not other:
        return "change", after or not code or bool(re.search(rf"(?i)\b{_PIC}\b|صور[ةه]", own))
    return ("change", False) if _EDIT.search(own) and not other else ("", False)


def about_it(text: str) -> bool:
    """The change is asked for of "it", "this", him or her, or a picture: a bare "Done!" is then about the picture. In "change my
    password" and "add the numbers" it is not."""
    return bool(re.search(rf"(?i)\b(?:it|this|that|him|her|them|(?:make|turn) me|{_PIC})\b|صور|شعار|ها(?=\s|$)|هذ[اه]", _FILE.sub("the picture", text)))


YES = re.compile(r"(?i)\s*(?:(?:yes|yep|yeah|ok|okay|sure|go ahead|go on|do it|make it|please do|please|draw it|sounds good|fine)[\s,.!]*)+"
                 r"|\s*(?:(?:نعم|أيوه|ايوه|تمام|موافق|حسنا|حسنًا|طيب|ارسمها?|ارسمه|اعملها?|ابدأ|من فضلك)[\s،.!]*)+")


def before_hold(text: str) -> str:
    """"Make a picture of a fox" out of "Make a picture of a fox but first tell me the price"."""
    return re.split(r"(?i)[\s.,;]+(?:but|and first|first|before|don['’]?t|do not|without)\b|[\s.،]+(?:لكن|ولكن|بس|أولا|أولًا|أولاً|قبل|لا)(?=\s)", str(text or "").strip(),
                    maxsplit=1)[0]


def about_attached(text: str) -> bool:
    """A new picture is asked for out of the one attached: "make a cartoon of this photo", "draw me as a pirate"."""
    return bool(_THIS.search(text))


# ------------------------------------------------------------------------------------------------ what a reply says
_CLAIMS = re.compile(
    r"(?i)\bas (?:you )?(?:asked|requested)\b|\b(?:done|finished|enjoy)\b|\b(?:changed|turned|drew|drawn|painted|edited|designed|recolou?red)\b"
    # "I resized it", "we've cut out the background"; not "I looked at it"
    r"|\b(?:I|we)(?:['’]ve| have)?\s+(?:(?:just|now|also|already|\w+ly)\s+)?(?!(?:look|check|notic|open|examin|analy[sz]|want|need|tri|assum|receiv|view|review|"
    r"understood|describ|translat|read|list|ask|wonder)\w*\b)(?:\w+ed|made|cut|took|put|gave|drew|set|redid)\b"
    # "The sky is now purple", "Your picture is black and white now"
    r"|\b(?:is|are|has|have|looks?)\s+now\b|\bnow (?:is|are|has|have|looks?|in)\b|\b(?:is|are|looks?|has)\b[^.!?\n]{1,60}\bnow\b"
    r"|(?:^|\s)(?:تم|لقد|أنشأت|انشأت|رسمت|صممت|عدلت|عدّلت|غيرت|غيّرت|أزلت|ازلت|حولت|حوّلت|جعلت|أضفت|اضفت|لونت|لوّنت|جاهزة|جاهز|أصبحت?|اصبحت?|صارت?)(?=[\s.!،]|$)")
_HERE = re.compile(
    r"(?i)\b(?:here(?:['’]s| is| are| you go| you are| it is| they are)|there you (?:go|are))\b(?!\s+(?:what|how|why|some ideas|a few|an? idea|(?:the|an?|my|your|its)\s+"
    r"(?:\w+\s+)?(?:description|translation|summary|prompt|price|cost|plan|list|text|answer|explanation|steps?|caption|table)))"
    r"|(?<!\w)و?(?:تفضلي?|تفضلوا|إليكم?|اليكم?|هذه|هاهي|ها هي)(?!\w)")
_FAILED = re.compile(
    r"(?i)\b(?:sorry|won['’]t|can['’]t|couldn['’]t|not able|(?:was|were|is|are|has|have|did|do|does) not|(?:was|were|did|do|does)n['’]t|"
    r"no picture|no image|declined|nothing was)\b|لا (?:أستطيع|استطيع|يمكن|أقدر|توجد|يوجد)|لم |تعذر|تعذّر|فشل|للأسف|عذر|آسف|غير متاح")
_SHOWN = re.compile(r"!?\[[^\]]*\]\([^)]*\)|(?i:[\w ./\\-]+\.(?:png|jpe?g|webp|gif|heic|bmp|tiff?))\b|[\W_]+")


def fails(final: str) -> bool:
    from meshpool_harness.agent.core import _SAYS_FAILED
    return bool(_FAILED.search(final) or _SAYS_FAILED.search(final))


def _sentences(text: str) -> list[str]:
    return [p for p in re.split(r"(?<=[.!?؟])\s+|\n+", text.strip()) if p.strip(" *_#-")]


# "Tell me the name too", "I need the date first", "أخبرني": the person has to say something before it goes on
_ASKS = re.compile(
    r"(?i)[?؟][\W_]*$|\b(?:tell|send|give|show) (?:me|us)\b|\blet (?:me|us) know\b"
    r"|^\W*(?:(?:sure|ok|okay|great|of course|also|and|first|then|but|so)[,.!]?\s+)*(?:please|kindly|just (?:type|write|enter|say)|type|enter|choose|pick|describe|share|provide|reply|answer|confirm|upload|attach)\b"
    r"|\b(?:I|we)(?:['’]ll| will|['’]d| would)?\s+(?:(?:still|just|first|also|only)\s+)*(?:need|like to know|have to know|require)\b|\bbefore I\b|\b(?:is|are) (?:still )?missing\b|\bwould help\b|\bwaiting for\b"
    r"|(?:^|\s)و?(?:[أا]خبرني|[أا]خبريني|قل لي|قولي لي|[أا]رسل|ابعت|حدد|اختر|[أا]حتاج|نحتاج|اكتب|اكتبي|زودني|شاركني|[أا]عطني|[أا]ريد أن أعرف)(?=[\s:،.]|$)")
# "I'll draw it once I know": what comes after such words is not there yet
_LATER = re.compile(r"(?i)\b(?:I|we)(?:['’]ll| will| can|['’]m going to| am going to|['’]re going to)\b|\b(?:once|as soon as|until)\b|^\W*(?:when|after)\b|(?:^|\s)و?(?:س[أن]\w+|سوف)")


# "Here are three styles. Which one do you like?": something to choose from
_CHOICE = re.compile(r"(?i)\bhere(?:['’]s| is| are)\s+(?:[\w'-]+\s+){0,4}?(?:ideas?|options?|styles?|questions?|directions?|concepts?|suggestions?|choices?|examples?|colou?rs|details)\b")
_QUESTION = re.compile(r"(?i)\W*(?:(?:and|so|but|ok|okay|sure)[,\s]+)?(?:what|which|who|when|where|how|is|are|do|does|should|shall|can|could|would|will)\b.*\?[\W_]*$|[\u0621-\u064a].*؟[\W_]*$", re.S)


def _says_here(p: str) -> bool:
    """"Here is your fox, do you like it?" says so. "Tell me the name and the logo is ready", "هل تفضل صورة واقعية؟" (do you
    prefer) and "Which one, when the picture is ready?" ask before they come to it."""
    here = min((m.start() for m in (_PIC_DONE.search(p), _HERE.search(p)) if m), default=None)
    ask = _ASKS.search(p)
    return here is not None and not (ask and ask.start() < here) and not (_QUESTION.match(p) and re.search(r"\w", p[:here]))


def _stated(final: str) -> str:
    """What the reply says is so: without its questions, and without what it says it will do."""
    out, parts = [], _sentences(final)
    asks = any(_ASKS.search(p) for p in parts)
    for p in parts:
        if _says_here(p) and not (asks and _CHOICE.search(p)):
            out.append(p)
        elif _CHOICE.search(p) and asks:
            continue
        elif not _ASKS.search(p) and not re.search(r"(?i)\b(?:almost|nearly|soon)\b|\bthen (?:it|the|your|this)\b", p):
            m = _LATER.search(p)
            out.append(re.sub(r"(?i)\bas (?:you )?(?:asked|requested)\b", "", p[:m.start()]) if m else p)
    return "\n".join(out)


def says_there(final: str) -> bool:
    """The reply says that the picture is made or changed. "Here is the translation: good morning" gives what it speaks
    of in the reply itself, so nothing is missing."""
    from meshpool_harness.agent.core import claims_done
    if fails(final):
        return False
    stated = _stated(final)
    if claims_done(stated) or _CLAIMS.search(stated):
        return True
    m = _HERE.search(final) if _HERE.search(stated) else None
    if not m:
        return False
    given = re.search(r"[:：]\s*(?=\S)(?!//)(.+)", final[m.end():], re.S)
    return not (given and _SHOWN.sub("", given.group(1)))


def waits(final: str) -> bool:
    """The reply asks the person for something ("What is the name? I'll draw it once I know.") and says of no picture that
    it is there. The next word is theirs: nothing is made, paid for or added under it."""
    return any(_ASKS.search(p) for p in _sentences(final)) and not says_there(final)


# "I'll draw it now.", "Creating your picture now...": the whole sentence. One with more in it ("..., but the name would help",
# "with your cafe's name", "as soon as I have it") may be waiting for the person, so it is none.
_VERB = r"(?:mak|creat|draw|generat|design|paint|sketch|illustrat|edit|chang|remov|add|turn)"
_WILL_MAKE = re.compile(
    rf"(?i)\W*(?:(?:sure|ok|okay|great|alright|of course|certainly|absolutely)[,!.]?\s+)?(?:now\s+)?"
    rf"(?:(?:I(?:['’]ll| will|['’]m| am)|let me)\s+(?:(?:now|just|going to|go ahead and|start|be|use (?:the )?(?:make_image|image) (?:tool )?to|quickly)\s+)*{_VERB}(?:e|ing)?"
    rf"|{_VERB}ing)\s+(?P<what>[^,;:،؛]{{1,160}})"
    r"|\W*(?:(?:حسنا|حسنًا|تمام|بالطبع|بكل سرور|أكيد)[،.!\s]+)?(?:الآن\s+)?(?:سوف\s+|س)[أن](?:رسم|نشئ|صمم|عمل|صنع|جعل|غير|عدل|زيل|ضيف|قوم)\w*(?P<ar>[^,;:،؛]{0,160})")
_WITH_MORE = re.compile(
    r"(?i)\b(?:but|though|once|when|after|if|as|until|unless|first|next|then|later|need|names?|details|and|so|which|what|your (?:\w+ )?(?:text|colou?rs|style|words))\b"
    r"|(?:^|\s)و?(?:بعد\w*|عند\w*|حين\w*|حالما|فور|بمجرد|إذا|اذا|لو|أولا|أولًا|أولاً|ثم|متى|لاحقا|لكن|بس|ال?اسم\w*|اسم\w*|باسم\w*)(?=\s|[.!،]|$)")


def _will(sentence: str) -> bool:
    m = _WILL_MAKE.fullmatch(sentence)
    return bool(m) and not _WITH_MORE.search(m["what"] or m["ar"] or "")


_STALLS = re.compile(r"(?i)\W*(?:(?:one|just a) (?:moment|second|sec)|please wait|hold on|working on it|on it|coming (?:right )?up|right away|لحظة(?: واحدة)?|جاري العمل)(?:,? please)?\W*")


def promises(final: str) -> bool:
    """"I will now make the picture." or "Sure!" and nothing else: a model that stopped halfway."""
    parts = _sentences(final)
    return bool(parts) and not any(_ASKS.search(p) for p in parts) and not says_there(final) and all(
        _will(p) or _STALLS.fullmatch(p) or _BARE.fullmatch(p) for p in parts)


# "Done!", "Here you go.", "تم.": nothing but the claim
_BARE = re.compile(
    r"(?i)[\W_]*(?:(?:all |it(?:['’]s| is) )?(?:done|finished|ready)|here (?:you (?:go|are)|(?:it|he|she) is|they are)|there you (?:go|are)|enjoy|as (?:you )?(?:asked|requested)|sure|ok(?:ay)?|of course|"
    r"certainly|absolutely|great|no problem|(?:I|we)(?:['’]ve| have)?\s+(?:(?:just|now|also)\s+)?(?:did|done|made|changed|edited|updated|fixed|adjusted|created|drew|drawn) (?:it|that|this|them|him|her)(?: for you)?|"
    r"تم|تفضلي?|تفضلوا|جاهز[ةه]?|تم التعديل|تم التغيير|حسنا|حسنًا|بالطبع|بكل سرور)[\W_]*")
_PIC_WORD = (rf"(?:{_PIC}|paintings?|cartoons?|illustrations?|stickers?|avatars?|mascots?|wallpapers?|portraits?|sketch(?:es)?|banners?)\b"
             r"(?!['’]s|\s+(?:plans?|captions?|descriptions?|titles?|text|prompts?|ideas?|lists?|details|sizes?|names?|concepts?|briefs?)\b)")
_NP = r"(?:(?!(?:of|from|in|on|for|to|about|what|how|why|with|at|and)\b)[\w'’-]+\s+){0,5}?"
_PIC_DONE = re.compile(
    rf"(?i)\bhere(?:['’]s| is| are)\s+{_NP}{_PIC_WORD}"
    rf"|\b(?:I|we)(?:['’]ve| have)?\s+(?:(?:just|now|also|already)\s+)?(?:made|created|drew|drawn|generated|designed|painted|sketched)\s+{_NP}{_PIC_WORD}"
    rf"|\b(?:I|we)(?:['’]ve| have)?\s+(?:(?:just|now|also|already)\s+)?(?:edited|changed|updated|modified|adjusted|recolou?red|cropped|resized|turned|brightened|darkened|enhanced|retouched|improved)\s+"
    rf"{_NP}(?:(?:in|of|from)\s+(?:the|your|this)\s+)?{_PIC_WORD}"
    rf"|\b(?:the|your|this)\s+(?:new\s+|edited\s+)?{_PIC_WORD}\s+(?:(?:is|are|has been|have been|was)\s+(?:now\s+)?(?:ready|done|finished|updated|changed|edited|made|created|attached|below|above)|(?:is|are|has|looks?)\s+now)\b"
    r"|(?:تم|تفضل|إليك|اليك|هذه|لقد|أنشأت|انشأت|رسمت|صممت|عدلت|عدّلت|غيرت|غيّرت|حولت|جعلت|أصبحت)[^.!؟\n]*(?:صور[ةه]|صورتك|شعار|رسم[ةه]|ملصق)")
_TELLS_OF_IT = re.compile(rf"(?i)(?:it|he|she|they|i|we|you|let me|hope|would|want|if|(?:the|your|this)\s+(?:\w+\s+)?{_PIC_WORD})\b[^\d:]*")


_SMALL = set("i we ve have has had been is are was it its this that the a an your you my me for to of in on as now just also and done made here him her he she they them "
             "لقد تم الآن هذه هذا من في إلى الى لك".split())


def _echoes(sentence: str, words: str) -> bool:
    """"I made it blue" after "make it blue": it claims what was asked for and gives nothing."""
    def of(t: str) -> set:
        return {re.sub(r"^ال", "", w)[:4] for w in re.findall(r"[^\W_]+", t.lower()) if w not in _SMALL}
    return says_there(sentence) and of(sentence) <= of(words)


def only_claims(final: str) -> bool:
    """Every sentence says that the picture is there, or tells of it. "Done! Your number is 7." has an answer in it as well."""
    said = re.sub(r"!?\[([^\]]*)\]\(([^)\s]*)\)", r" \2 ", final)
    parts = [p.strip() for p in _sentences(said)]
    return all(_BARE.fullmatch(p) or says_there(p) or _TELLS_OF_IT.fullmatch(p) for p in parts)


def says_picture(final: str, bare: bool = True, words: str = "") -> bool:
    """The reply is about nothing else than a picture that it says is there: for a message that may have asked for something else.
    An answer in it ("Done: Meet at five.", a link, a sum) makes it a reply that is left alone. bare: "Done!" counts too, and
    so does saying back what was asked for (words)."""
    if fails(final) or re.search(r"https?://", final):
        return False
    said = re.sub(r"!?\[([^\]]*)\]\(([^)\s]*)\)", r" \2 ", final)
    given = re.search(r"[:：]\s+(\S.*)", said, re.S)
    if given and _SHOWN.sub("", given.group(1)):
        return False
    parts = _sentences(said)
    pic = [p for p in parts if _PIC_DONE.search(p) or _FILE.search(p) and says_there(p)]
    rest = [p for p in parts if p not in pic and not _BARE.fullmatch(p) and not (bare and words and _echoes(p, words))]
    return bool(pic or bare and parts and len(rest) < len(parts)) and all(pic and _TELLS_OF_IT.fullmatch(p.strip()) for p in rest)
