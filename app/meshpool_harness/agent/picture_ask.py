"""What a message wants from make_image, and whether a reply says that it is there (agent/picture_turn.py acts on it).

  asked(text)          how many pictures the message plainly asks for; None when it does not say.
  intent(text, ...)    (kind, sure). kind: "new", "change" or "" for a message that wants neither. sure: the words alone
                       are plain enough for the app to make, and pay for, the picture when the model does not.
  says_there(reply)    the reply says that the picture is made or changed.

No word list knows every message, so what is not recognised costs nothing: not sure means that the app never pays by
itself, and no kind means that the reply is left alone."""
from __future__ import annotations

import re

from meshpool_harness.agent import make_image as MI

# ------------------------------------------------------------------------------------------------ how many
_NUMBERS = {w: i for i, ws in enumerate(
    (("one", "واحدة", "واحد"), ("two", "اثنين", "اثنتين"), ("three", "ثلاث", "ثلاثة"), ("four", "أربع", "اربع", "أربعة", "اربعة"),
     ("five", "خمس", "خمسة"), ("six", "ست", "ستة"), ("seven", "سبع", "سبعة"), ("eight", "ثمان", "ثماني", "ثمانية"),
     ("nine", "تسع", "تسعة"), ("ten", "عشر", "عشرة"), ("eleven",), ("twelve",)), 1) for w in ws}
_NUM = r"(?P<n>\d{1,4}|" + "|".join(sorted(_NUMBERS, key=len, reverse=True)) + ")"
_THINGS = (r"(?:pictures?|images?|photos?|photographs?|illustrations?|drawings?|paintings?|logos?|icons?|stickers?|posters?|"
           r"avatars?|mascots?|wallpapers?|portraits?|cartoons?|sketch(?:es)?|banners?|pics?)\b")
_MANY = (r"(?:pictures|images|photos|photographs|illustrations|drawings|paintings|logos|icons|stickers|posters|avatars|mascots|"
         r"wallpapers|portraits|cartoons|sketches|banners|pics|versions|variations|variants|options|alternatives|takes)\b")
# A word between the number and the pictures. Not one that starts another phrase ("3 slides with pictures"), and not a
# measure ("4 color logos", "2 page posters", "1920 x 1080 images").
_BETWEEN = (r"(?:(?!(?:of|in|on|at|by|for|from|with|and|or|the|my|our|your|his|her|their|this|that|these|those|x|colou?rs?|tones?|panels?|"
            r"pages?|lines?|inch(?:es)?|year|years|day|months?|px|pixels?|minutes?|hours?|slides?|people|person|pieces?|sided|star|d|k|cm|mm)\b)"
            r"[a-z'-]+,?\s+)")
_COUNT = re.compile(
    # the number is what is made: "make (me) 3 (small red) pictures", "3 pictures of a fox", "a logo, 3 versions"
    rf"(?i)(?:(?:^|[.!?\n:;]\s*)(?:please\s+)?|\b(?:make|create|generate|design|draw|paint|sketch|do|give|get|want|need|like|see|have|show)\s+"
    rf"(?:(?:me|us)\s+)?(?:exactly\s+|about\s+|another\s+|the\s+)?|[,;(]\s*(?:in\s+|and\s+)?|\bin\s+)"
    rf"(?:{_NUM}|(?P<couple>a couple of))\s+{_BETWEEN}{{0,4}}?{_MANY}(?!\s+(?:into|together|side by side))"
    rf"|(?:^|[.،؟!\n:]\s*|(?:ارسم|[أإا]?نشئ|أنشئ|صمم|[إا]عمل|تعمل|ولد|سو|سوي|أريد|اريد|عايز|أعطني|بدي)\w{{0,2}}\s+(?:(?:لي|لنا)\s+)?)"
    rf"(?:{_NUM.replace('?P<n>', '?P<ar>')}\s+(?:صور[ةه]?|نسخ[ةه]?|شعار(?:ات|ا|ًا)?|رسومات|رسوم|رسمة|ملصق(?:ات|ا|ًا)?|أيقون(?:ات|ة))"
    r"|(?P<two>صورتين|صورتان|نسختين|نسختان|شعارين|رسمتين|ملصقين))(?!\w)")
_A_NUMBER = re.compile(rf"(?i)(?<!\w){_NUM}(?!\w)|\d")
# More than one, or no telling: then nothing is held back.
SEVERAL = re.compile(
    rf"(?i)\b(?:{_MANY[:-2]}|several|few|some|multiple|many|different|each|every|both|all|series|set|collection|pair|couple|pack|batch|also|"
    r"then)\b"
    r"|(?:^|\s)و?(?:صور|نسخ|عدة|بعض|كل|مختلفة|شعارات|رسومات|ملصقات|أيقونات|مجموعة|ثم|أيضا|أيضًا)(?=\s|$)|\sوصور"
    rf"|\band (?:an?|another|the) (?:[a-z'-]+ ){{0,3}}?(?:{_THINGS}|version\b)")
_ONE_OF = re.compile(rf"(?i)\b(?:an?|another)\s+(?:[a-z'-]+\s+){{0,3}}?{_THINGS}\s+(?:of|with|showing)\b")
_KINDS = re.compile(r"(?i)\b(?:versions|variations|variants|options|alternatives|takes)\b")
_DRAW = re.compile(r"(?i)\b(?:draw|paint|sketch|illustrate)\s+(?:(?:me|us)\s+)?(?=(?:an?|my|our|the|some)\s)(?P<what>[^.!?;\n]*)")
_DRAW_AR = re.compile(r"(?:^|[\s.،؟!])[إات]?رسم\s+(?P<what>[^.؟!\n]*)")


def number(v) -> int | None:
    """3, "3", "three", "3 versions", "ثلاث" as a number."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    m = re.search(r"\d+", str(v))
    return int(m.group()) if m else next((_NUMBERS[w] for w in re.findall(r"\w+", str(v).lower()) if w in _NUMBERS), None)


def _of(m) -> int:
    n = 2 if m["two"] or m["couple"] else number(m["n"] or m["ar"]) or 1
    return 0 if 1900 <= n <= 2100 else max(n, 1)           # "2025 posters": a year


def _listed(text: str) -> bool:
    """More than one thing to draw: "a cat, a dog and a horse", "قطة وكلب". One picture or three? It does not say."""
    if len(list(MI._MAKE.finditer(text))) > 1:
        return True
    m = _DRAW.search(text)
    if m:
        head = re.split(r"(?i)\b(?:with|in|on|of|at|wearing|holding|under|near|and his|and her)\b", m["what"], maxsplit=1)[0]
        art = r"(?:an?|another|one|my|our|the|some)\s"
        return bool(re.search(rf"(?i)(?:,|\band)\s+{art}", head) or re.search(rf"(?i),\s*(?:and\s+)?{art}", m["what"]))
    m = _DRAW_AR.search(text)
    return bool(m and re.search(r"،|\sو(?!رد|رود|لد|جه|حيد|سط|اقف|اسع)\w", m["what"]))


def asked(text: str) -> int | None:
    """How many pictures the message asks for: the number it asks to have made, 1 for one plain ask, None when it is not
    clear. A number that says something else (a year, a size, "4 colors", "a collage of 4 photos") is never a count."""
    text = str(text or "")[:2000]
    if MI._AGAIN.match(text.strip()):                      # Try again: what follows is only the description
        return 1
    found = list(_COUNT.finditer(text))
    if len(found) > 1:
        return None
    if _ONE_OF.search(text) and not _KINDS.search(text) and not found and MI.asks(text) and not _listed(text):
        # "a picture of three paintings" is one picture
        return None if re.search(rf"(?i)\band (?:an?|another|the) (?:[a-z'-]+ ){{0,3}}?{_THINGS}|\b(?:then|also)\b", text) else 1
    if found:
        return _of(found[0]) or None
    if not MI.asks(text) or SEVERAL.search(text) or _A_NUMBER.search(text) or _listed(text):
        return None
    return 1


_SAID = re.compile(rf"(?i)\b(?:here (?:are|is)|there are|made|created|drew|generated|have|all|the|your|these)\s+(?:(?:you|all|the|your)\s+)*"
                   rf"(?:{_NUM}(?:\s+{_BETWEEN}{{0,3}}?{_MANY}|\s*(?:[.!,]|$))|(?P<both>both)\b)")


def said_count(final: str) -> int | None:
    """How many pictures the reply says there are, when it is more than one."""
    if re.search(r"(?i)\b(?:in all|total|altogether|so far|earlier)\b", final):
        return None
    m, ar = _SAID.search(final), re.search(rf"(?<!\w){_NUM}\s+صور(?!\w)|(?P<two>صورتين|صورتان|الصورتان)", final)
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
_COLOURS = (r"red|orange|yellow|green|blue|purple|violet|pink|brown|black|white|gr[ae]y|gold(?:en)?|silver|teal|turquoise|navy|beige|maroon|cyan|magenta|colou?r(?:s|ful|ed)?")
# What only a picture has or can become: with a picture attached or named, these words alone say that it is to be changed.
_VISUAL = re.compile(
    rf"(?i)\b(?:{_COLOURS}|gr[ae]yscale|monochrome|sepia|bright(?:er)?|dark(?:er)?|light(?:er|ing)?|warm(?:er)?|cool(?:er)?|sharp(?:er)?|blur(?:ry|red|rier)?|"
    r"vivid|contrast|saturat\w+|night(?:time)?|day(?:time|light)?|sunset|sunrise|dawn|dusk|snow\w*|rain\w*|winter|summer|autumn|spring|sky|background|foreground|bigger|smaller|"
    r"larger|wider|taller|square|round(?:ed)?|circular|transparent|cartoon\w*|water ?colou?r|sketch|painting|anime|style|vintage|realistic|3d|pixel|"
    r"watermark|shadows?|glasses|sunglasses|hats?|hair|beard|smil\w+|"
    r"recolou?r|crop|rotate|resize|flip|mirror|sharpen|brighten|darken|lighten|colou?ri[sz]e|upscale|enhance|retouch|restore)\b"
    r"|[أا]زرق|زرقاء|[أا]حمر|حمراء|[أا]خضر|خضراء|[أا]صفر|صفراء|[أا]سود|سوداء|[أا]بيض|بيضاء|بنفسجي|وردي|برتقالي|بني|رمادي|ذهبي|فضي|لون|ألوان|ليل|نهار|غروب|شروق|"
    r"خلفي|سماء|ثلج|شتاء|[أا]كبر|[أا]صغر|[أا]وضح|[أا]فتح|[أا]غمق|كرتون|نظار|قبع|شفاف")
# "edit this photo", "remove the text": what is changed is the picture itself, or something in it
_DIRECT = re.compile(
    rf"(?i)\b(?:change|edit|modify|adjust|fix|improve|clean(?: up)?|extend|expand)\s+{_THE}?{_PIC}\b"
    r"|\b(?:remove|erase|cut out|take (?:out|away|off)|get rid of|hide)\s+(?:(?:the|this|that|these|those|all|every|a|an|my|his|her)\s+)?(?:[\w'-]+\s+){0,2}?"
    r"(?:people|persons?|m[ae]n|wom[ae]n|guys?|girls?|boys?|kids?|child(?:ren)?|cars?|trees?|dogs?|cats?|text|writing|words?|letters|objects?|wires?|scratches|stains?|"
    r"wrinkles|reflections?|borders?|frames?|crowds?)\b"
    r"|\b(?:put|add|place)\s+(?:an?|some)\s+[\w' -]{1,30}\s(?:on|to|in|behind|next to)\s+(?:the|this|my|his|her)\b"
    r"|(?:عد[ّ]?ل|حس[ّ]?ن|وض[ّ]?ح|كب[ّ]?ر|صغ[ّ]?ر|غي[ّ]?ر|نظ[ّ]?ف|[إا]قلب|دو[ّ]?ر)\s+(?:هذه\s+)?(?:ال)?(?:صور|شعار|لوجو|لوغو)")
# "with a hat", "at night please", "bigger", "again but blue": right after a picture, a few words are a change to it
_BIT = re.compile(
    r"(?i)(?:(?:now|and|but|again|ok|okay|no|please|just|yes|same|the same|a bit|a little|even|much|slightly|this time|(?:make |draw |do )?(?:me )?(?:another|one more)(?: one)?|"
    r"و?الآن|طيب|لكن|بس|نفسها|أكثر)[,\s]+)*(?P<what>(?:with(?:out)?\s+\S|\S).*)", re.S)
_AR_NOUN = re.compile(r"صور[ةه]|شعار|لوجو|لوغو|ملصق|بوستر|أيقون|ايقون")
# drawn up, not drawn
_NO_DRAWING = re.compile(r"(?i)\b(?:draw|sketch)\s+(?:(?:me|us)\s+)?(?:up|out|attention|breath|blood|money|cards?|lots?|names?|comparisons?|parallels?)\b")
_THIS = re.compile(r"(?i)\b(?:it|this|that|these|those|me|him|her|them|us|my|attached|picture|photo|image)\b|هذ[اه]|هذه|الصور|صورتي|المرفق")


def intent(text: str, picture: bool, before: bool = False, code: bool = False) -> tuple[str, bool]:
    """picture: one is attached to the message or named in it. before: the message comes right after a picture made in
    this chat, so that "make it blue" is about that one. code: a Code chat, where "it" is as often the program."""
    own = _FILE.sub("the picture", str(text or "")).strip()   # "make logo.png blue" asks for no logo
    if not own or len(own) > 2000:
        return "", False
    held, other = bool(_HOLD.search(own)), bool(_OTHER_JOB.search(own))
    if MI._AGAIN.match(own):
        return "new", True
    if before and not picture and _ANOTHER.fullmatch(own):
        return "new", not held
    if MI.asks(own, code=code) and not _NO_DRAWING.search(own) and (
            re.search(MI._NOUN, own, re.I) or MI._SUBJECT.search(re.sub(r"[؟?!.،,]", " ", own)) or _AR_NOUN.search(own)
            or (_DRAW.search(own) or _DRAW_AR.search(own)) and not other):
        return "new", not (held or _OF_NOTHING.fullmatch(own))
    if other or held or not (picture or before):
        return "", False
    # "change my address to the one in this photo": what is seen there says nothing about the change
    words = re.sub(rf"(?i)\b(?:in|from|on|like|of|as|to the one in)\s+{_THE}{_PIC}\b", " ", own)
    looks = bool(_VISUAL.search(words) or _DIRECT.search(own))
    if _EDIT.search(own):
        return "change", (before and not picture or looks) and \
            not (code and not before and not re.search(rf"(?i)\b{_PIC}\b|صور[ةه]", own))
    m = _BIT.fullmatch(own)
    if before and not picture and m and len(own.split()) <= 9 and not own.endswith(("?", "؟")) and (
            re.match(r"(?i)with(?:out)?\s+(?:an?|the|some|his|her|more|less|no)\s", m["what"])
            or looks and re.match(rf"(?i)(?:(?:in|at|on|more|less|too|with(?:out)?|a|the|في|مع)\s+)?(?:\w+\s+)?(?:ال)?(?:{_VISUAL.pattern[4:]})", m["what"])):
        return "change", True
    return "", False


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
    r"|تفضل|إليك|اليك|هذه|هاهي|ها هي")
_FAILED = re.compile(
    r"(?i)\b(?:sorry|won['’]t|can['’]t|couldn['’]t|not able|(?:was|were|is|are|has|have|did|do|does) not|(?:was|were|did|do|does)n['’]t|"
    r"no picture|no image|declined|nothing was)\b|لا (?:أستطيع|استطيع|يمكن|أقدر|توجد|يوجد)|لم |تعذر|تعذّر|فشل|للأسف|عذر|آسف|غير متاح")
_SHOWN = re.compile(r"!?\[[^\]]*\]\([^)]*\)|(?i:[\w ./\\-]+\.(?:png|jpe?g|webp|gif|heic|bmp|tiff?))\b|[\W_]+")


def fails(final: str) -> bool:
    from meshpool_harness.agent.core import _SAYS_FAILED
    return bool(_FAILED.search(final) or _SAYS_FAILED.search(final))


def says_there(final: str) -> bool:
    """The reply says that the picture is made or changed. "Here is the translation: good morning" gives what it speaks
    of in the reply itself, so nothing is missing."""
    from meshpool_harness.agent.core import claims_done
    if fails(final):
        return False
    if claims_done(final) or _CLAIMS.search(final):
        return True
    m = _HERE.search(final)
    if not m:
        return False
    given = re.search(r"[:：]\s*(?=\S)(?!//)(.+)", final[m.end():], re.S)
    return not (given and _SHOWN.sub("", given.group(1)))
