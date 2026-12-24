"""The few plain sentences that the app acts on by itself for make_image (agent/picture_ask.py reads the rest).

  count(text)          3 for "Make 3 pictures of a fox", 1 for "Make a picture of a fox", None for anything less plain.
  plain_new(text)      "Make a picture of a fox", "ارسم لي ثعلب": the whole message is one plain ask for a new picture.
  plain_change(text)   "make the sky purple", "with a red hat", "احذف الخلفية": the whole message is a plain change to a picture.

Each is a form that the WHOLE message has to fit, not words found somewhere in it. A message that fits none is not guessed
at: no picture is paid for, no picture is held back and none is called missing. So a wording that is not known here costs
nothing, and there is no list of exceptions to keep. A new form is only added when it can mean nothing else."""
from __future__ import annotations

import re

from meshpool_harness.agent import make_image as MI


# A thing that can be drawn, in English and in Arabic
_EN, _AR = MI._SUBJECT.pattern[4:].split(r"|(?:^|\s)ل?")


def _any(words: str) -> str:
    return "(?:" + "|".join(words.split()) + ")"


NUMBERS = {w: i for i, ws in enumerate(
    (("one", "واحدة", "واحد"), ("two", "اثنين", "اثنتين"), ("three", "ثلاث", "ثلاثة"), ("four", "أربع", "اربع", "أربعة", "اربعة"),
     ("five", "خمس", "خمسة"), ("six", "ست", "ستة"), ("seven", "سبع", "سبعة"), ("eight", "ثمان", "ثماني", "ثمانية"),
     ("nine", "تسع", "تسعة"), ("ten", "عشر", "عشرة"), ("eleven",), ("twelve",)), 1) for w in ws}
NUM = r"(?P<n>\d{1,4}|" + "|".join(sorted(NUMBERS, key=len, reverse=True)) + ")"
ONE_PIC = _any("picture image photo photograph illustration drawing painting logo icon sticker poster avatar mascot wallpaper portrait cartoon sketch banner pic")
MANY_KINDS = _any("versions variations variants options alternatives takes")
MANY = rf"(?:{ONE_PIC}s|sketches|{MANY_KINDS})\b"
AR_PIC = r"(?:صور[ةه]?|نسخ[ةه]?|شعار(?:ات|ا|ًا)?|رسومات|رسوم|رسم[ةه]|ملصق(?:ات|ا|ًا)?|أيقون(?:ات|ة)|لوجو|لوغو|بوستر)"

_BEFORE = (r"(?:(?:please|now|ok|okay|hi|hello|hey|great|nice|thanks|thank you|and|also|so|yes|then|no|but)[,.!\s]+)*" + MI._CAN +
           r"(?:(?:please|also|now|just|kindly)\s+)?")
_AFTER = r"(?:,?\s+(?:please|now|for me|thanks|thank you))*"
_BEFORE_AR = r"(?:(?:من فضلك|لو سمحت|الآن|والآن|طيب|شكرا|شكرًا|حسنا|هل يمكنك أن|ممكن|هل يمكنك|هل تستطيع أن)[،,.!\s]+)*و?"
_POLITE = re.compile(rf"(?i)\s*{_BEFORE}(?P<core>\S.*?){_AFTER}[\s.!?]*", re.S)
_POLITE_AR = re.compile(rf"\s*{_BEFORE_AR}(?P<core>\S.*?)(?:\s+(?:من فضلك|لو سمحت|الآن))*[\s.!؟]*", re.S)


def core(text: str) -> str:
    """The ask itself: "make it blue" out of "Now can you make it blue, please?"."""
    form = _POLITE_AR if re.search(r"[\u0621-\u064a]", text) else _POLITE
    m = form.fullmatch(text)
    return " ".join(m["core"].split()) if m else ""


# ------------------------------------------------------------------------------------------------ how many
_MAKE = r"(?:(?:make|create|generate|design|draw|paint|sketch|do|give|i need|i want|i(?:'d| would) like|we need|we want)\s+(?:(?:me|us)\s+)?)"
_BETWEEN = (r"(?:(?!(?:of|in|on|at|by|for|from|with|and|or|the|my|our|your|his|her|their|this|that|these|those|x|colou?rs?|tones?|panels?|"
            r"pages?|lines?|inch(?:es)?|year|years|day|months?|px|pixels?|minutes?|hours?|slides?|people|person|pieces?|sided|star|d|k|cm|mm)\b)"
            r"[a-z'-]+\s+)")
_SOME = re.compile(rf"(?i){_MAKE}?(?:exactly\s+|another\s+)?(?:{NUM}|(?P<couple>a couple of))\s+{_BETWEEN}{{0,4}}?(?P<head>{MANY})"
                   r"(?P<rest>|\s*:.*|\s+(?:of|for|with|showing|about|from|like|in|on)\s.*)")
_THEN_SOME = re.compile(rf"(?i){_MAKE}an?\s+[^,;:]+[,;]\s*(?:in\s+)?{NUM}\s+(?:different\s+)?{MANY_KINDS}")
_SOME_AR = re.compile(rf"(?:(?:[إا]?رسم|[أإا]?نشئ|صمم|[إا]?عمل|ولد|سوي?|أريد|اريد|عايز|أعطني|بدي)\s+(?:(?:لي|لنا)\s+)?)?"
                      rf"(?:{NUM}\s+{AR_PIC}|(?P<couple>صورتين|صورتان|نسختين|نسختان|شعارين|رسمتين|ملصقين))(?P<rest>|\s.*)")
_A_NUMBER = re.compile(rf"(?i)(?<!\w){NUM}(?!\w)|\d")
# One picture of three cats: a number right after "of" is what the picture shows.
_SHOWS = re.compile(rf"(?i)\b{ONE_PIC}\s+(?:of|with|showing)\s+(?:\d+|{'|'.join(w for w in NUMBERS if w.isascii())})\s+(?:[a-z-]+\s+)?(?:{_EN}|{ONE_PIC}s)")
# Several things in one picture, or one ask for several pictures: the message does not say how many files are wanted.
_ALL_IN_ONE = re.compile(r"(?i)\b(?:(?:sticker |contact |single )?sheets?|grids?|collages?|montages?|strips?|(?:one|a single|the same|(?:in|on|onto|into|for) an?) (?:\w+ )?"
                         rf"(?:page|file|canvas|card|slide|background|{ONE_PIC})|triptychs?|diptychs?|comics?(?! (?:book )?(?:style|look))|tiled?|tiles|mosaics?|layouts?|panels?|together|side by side|next to each other|in a row|a4|storyboards?)\b"
                         r"|(?:^|\s)(?:كولاج|شبكة|ورقة|صفحة|معا|معًا|(?:في|على) (?:صورة|ملصق)|جنبا)(?=[\s.،]|$)")
_JOINS = re.compile(r"(?i)[/&+,;]|\b(?:and|or|plus|vs|versus|each|every|both|per|all|then|also|too|as well|along|addition|twice|dozen|double|several|few|some|multiple|many|different|series|set|collection|pair|couple|"
                    rf"pack|batch|{MANY[:-2]})\b|\sو\S|(?:^|\s)(?:كل|ثم|أو|او|عدة|بعض|مختلفة|مجموعة|أيضا|أيضًا|صور|نسخ|شعارات|رسومات|ملصقات|أيقونات)(?=\s|$)")
_WEAR = (r"(?:(?:sun)?glasses|(?:top |party |santa )?hat|cap|crown|scarf|beard|mou?stache|bow ?tie|tie|cape|helmet|mask|headphones|smile)")
_HARMLESS = re.compile(rf"(?i)\bblack and white\b|\bwith an?\s+(?:\w+\s+)?{_WEAR}\s+and an?\s+(?:\w+\s+)?{_WEAR}\b|\sو(?:رد|رود|لد|جه|حيد|سط)\w*")


def all_in_one(text: str) -> bool:
    return bool(_ALL_IN_ONE.search(text or ""))


# What follows "a picture": "of a small red fox in the snow", "for my cafe". Things and places only. A word that opens a
# new thought ("from various angles", "through the seasons", "as a triptych", "step by step") may ask for several pictures, or for
# several in one, so a sentence with one is not counted at all. A form of its own, not a list of such words, which would never end.
_CLOSED = (r"(?!(?:as|to|into|like|through|throughout|across|along|from|by|that|which|who|so|than|while|when|where|before|after|during|until|per|via|of|for|with|without|about|in|on|at|"
           r"under|near|behind|over|beside|next|range|variety|sequence|progression|evolution|transformation|timeline|step)\b)")
_ACTS = r"(?:called|named|wearing|holding|riding|playing|sitting|sleeping|eating|drinking|reading|flying|running|standing|swimming|jumping|dancing|looking|smiling)"
_NP = rf"(?:(?:an?|the|my|our|your|his|her|their|its|this|that|these|two|three|four)\s+)?(?:{_CLOSED}[^\W\d_][\w'’.-]*\s+){{0,3}}?{_CLOSED}[^\W\d_][\w'’.-]*"
_PLACE = (rf"(?:(?:of|with|without|showing|about|in|on|at|under|near|behind|over|next to|beside|by(?=\s+(?:the|an?|my)\b)|for|{_ACTS}(?:\s+(?:in|on|at|with))?)\s+{_NP}|{_ACTS})")
_REST = re.compile(rf"(?i)(?:\s+(?:and\s+)?{_PLACE}(?:\s+and\s+(?=(?:an?|the|my|his|her)\s){_NP})?){{0,4}}")
_JUST_ONE = re.compile(rf"(?i)(?:{_MAKE}(?:an?|one|another|my|our|the)\s+(?:{_CLOSED}[\w'-]+\s+){{0,5}}?{ONE_PIC}(?P<of>.*)"
                       rf"|(?:draw|paint|sketch|illustrate)\s+(?:(?:me|us)\s+)?(?P<it>(?:an?|my|our|the|some)\s.*))")
_JUST_ONE_AR = re.compile(rf"(?:[إا]?رسم|ترسم|[أإا]?نشئ|تنشئ|صمم|تصمم|[إا]?عمل|تعمل|ولد|سوي?|أريد|اريد|عايز|أعطني|بدي)\s+(?:(?:لي|لنا)\s+)?"
                          rf"(?:صور[ةه](?:\s+\S+)?|(?:شعار|لوجو|لوغو|ملصق|بوستر|أيقونة)(?:\s+\S+){{0,2}}|(?:صور[ةه]\s+)?ل?{_AR}(?:\s+\S*[^\s])?)")
_AR_OPEN = re.compile(r"(?:^|\s)(?:من|عبر|خلال|حسب|ب?خطو\S*|[وبلك]?ال?(?:فصول|زوايا|مراحل)|[لب]?مراحل|[لب]?فصول|[لب]?زوايا|ك\S+[ةه])(?=\s|$)")


_AR_LETTER = re.compile(r"[\u0621-\u064a]")


def _one_thing(said: str) -> bool:
    """"a picture of a fox in the snow": one, and nothing in it that could be a row of them ("angles", "seasons")."""
    if _AR_LETTER.search(said):
        return bool(_JUST_ONE_AR.fullmatch(said)) and not _AR_OPEN.search(said)
    m = _JUST_ONE.fullmatch(said)
    if not m:
        return False
    rest = m["of"] if m["of"] is not None else " of " + m["it"]
    return bool(_REST.fullmatch(rest)) and not re.search(rf"(?i)\b(?!(?:{_WEAR}|{_ACTS})\b)(?:\w{{2,}}(?<![suia'’])s|\w{{3,}}ing)\b", rest)


def number_in(m) -> int:
    n = 2 if m["couple"] else int(m["n"]) if m["n"].isdigit() else NUMBERS[m["n"].lower()]
    return 0 if 1900 <= n <= 2100 else n                   # "2025 posters": a year


def count(text: str) -> int | None:
    said = core(str(text or "")[:2000])
    if not said or "\n" in text.strip() or re.search(r"[.!?؟]\s", said):       # more than one sentence: more than one ask
        return None
    m = _THEN_SOME.fullmatch(said)
    if m:
        return number_in({"couple": None, "n": m["n"]}) or None
    m = _SOME.fullmatch(said) or _SOME_AR.fullmatch(said)
    if m:
        rest = _HARMLESS.sub(" ", m["rest"])
        listed = rest.lstrip().startswith(":")             # "3 pictures: a fox, a cat and a dog"
        more = re.sub(r"(?i),|\band (?=(?:an?|the|his|her|my|our)\s)", " ", rest) if listed or m.re is _SOME else rest
        kinds = m.re is _SOME and re.fullmatch(MANY_KINDS, m["head"], re.I)     # "five versions of a fox logo"
        plain = listed or (len(rest.split()) <= 2 if m.re is _SOME_AR else _REST.fullmatch(rest.rstrip()))
        if not plain or _A_NUMBER.search(rest) or all_in_one(rest) or _JOINS.search(more) or not kinds and re.search(rf"(?i)\b{ONE_PIC}s?\b|{AR_PIC}", rest):
            return None
        return number_in(m) or None
    if not MI.asks(said):
        return None
    one = " ".join(_SHOWS.sub("picture of it", _HARMLESS.sub(" ", said)).split())
    things = re.findall(rf"(?i)(?<!this )(?<!that )(?<!the )\b{ONE_PIC}\b", one)      # "a logo with a matching icon"
    return None if _A_NUMBER.search(one) or _JOINS.search(one) or len(things) > 1 or not _one_thing(said if _AR_LETTER.search(said) else one) else 1


def some(text: str) -> bool:
    """The message asks for a number of pictures, also when it is not clear how many files that makes."""
    said = core(text)
    return bool(_SOME.fullmatch(said) or _SOME_AR.fullmatch(said))


def named_whole(ask: str, final: str) -> bool:
    """"Here is the triptych", "Here is the frieze." after "4 pictures of a fox for a frieze": the one thing that the pictures were to be in is there."""
    m = re.match(r"(?i)\W*(?:here(?:['’]s| is)|this is)\s+(?:the|your|an?)\s+(?:[\w'-]+\s+)?([\w-]+)\W*(?:\s(?:of|with|for)\s.*)?$", final.strip().split("\n")[0].split(". ")[0])
    return bool(m) and bool(re.search(rf"(?i)\b(?:for|in|on|as|into|to form|like) (?:an?|one|the) (?:[\w-]+ ){{0,2}}?{re.escape(m[1])}\b", ask))


def holds_them(prompt: str) -> bool:
    """The picture asked of the image model has several in it: "a comic with 4 cartoons"."""
    return all_in_one(prompt) or bool(re.search(rf"(?i)\b{MANY}", prompt) or _A_NUMBER.search(prompt))


# ------------------------------------------------------------------------------------------------ a new picture
# A thing that can be drawn. "Draw a number", "draw a parallel", "draw a bath" have none of them.
_DRAWN = rf"(?:{_EN}|\b(?:helicopters?|(?:aero)?planes?|rockets?|trucks?|cars?|bees?|snails?|frogs?|snowm[ae]n|elf|elves|fair(?:y|ies)|clowns?|bab(?:y|ies)|girls?|boys?)\b)"
_NO_FIGURE = r"(?!(?:clear|full|fuller|complete|whole|overall|better|bigger|big|accurate|general|rough|vivid|true|realistic view|mental)\b)"
_NEW = re.compile(
    rf"(?i)(?:(?:make|create|generate|design)\s+(?:(?:me|us)\s+)?(?:an?|another|one|two|three|four|five|\d+|my|our|some)\s+(?:{_NO_FIGURE}(?!of\b)[\w'-]+\s+){{0,5}}?{ONE_PIC}s?"
    # "a picture of what the market looks like" is told in words
    r"(?:\s+(?:of|for|with|showing|in|from|on|at|where|about)\s+(?!(?:what|how|why|where|whether|when|life)\b)\S.*)?"
    rf"|(?:i need|i want|i(?:'d| would) like|we need)\s+(?:an?|\d+|two|three|four)\s+(?:[\w'-]+\s+){{0,3}}?(?:logo|sticker|icon|avatar|mascot|illustration)s?\s+(?:of|for|with)\s.*)")
_DRAW = re.compile(rf"(?i)(?:draw|sketch|illustrate|paint(?!\s+(?:my|our)\b))\s+(?:(?:me|us)\s+)?(?:an?|my|our|some|two|three|\d+)\s+(?:[\w'-]+\s+){{0,3}}?"
                   rf"(?:{ONE_PIC}s?\s+of\s+(?:(?:an?|the|my|our|some|two|three|\d+)\s+)?(?:[\w'-]+\s+){{0,3}}?)?{_DRAWN}"
                   r"(?:\s+(?:in|on|with|at|and|wearing|under|near|by|holding|riding|playing|sitting|sleeping|eating|flying|running|standing|swimming|jumping|dancing|looking|next)\s.*)?")
_NEW_AR = re.compile(r"(?:صمم|تصمم|[إا]عمل|تعمل|[أا]نشئ|تنشئ|ول[ّ]?د|سو[ِي]?)\s+(?:(?:لي|لنا)\s+)?(?:\S+\s+)?(?:صور[ةه]?|صورتين|شعار\w*|ملصق\w*|رسم[ةه])\s+(?!عن\s|واضحة|كاملة|شاملة).*"
                     rf"|(?:[إا]?رسم|ترسم)\s+(?:(?:لي|لنا)\s+)?(?:صور[ةه]\s+)?(?:[\w]+\s+)?ل?{_AR}(?:\s.*)?")


# made with a program, or by one
_BY_PROGRAM = re.compile(r"(?i)\b(?:in|with|using|as|on) (?:figma|canva|photoshop|illustrator|unity|unreal|opengl|webgl|blender|godot|roblox|minecraft|scratch|procreate|turtle|base64|"
                         r"excel|word|click|hover|load|tap)\b")


def plain_new(text: str) -> bool:
    said = core(text)
    return bool(said) and not _BY_PROGRAM.search(said) and not re.search(r"[.!?؟]\s+\S+\s+\S", said) and any(f.fullmatch(said) for f in (_NEW, _DRAW, _NEW_AR))


# ------------------------------------------------------------------------------------------------ a change to a picture
_PRAISE = re.compile(
    r"(?i)(?:(?:oh|wow|ok|okay|very|so|really|that(?:['’]s| is)|it(?:['’]s| is)|this is|what an?|i (?:really )?(?:like|love) (?:it|this|that)|thanks|thank you|thx|cool|nice|great|good|lovely|"
    r"beautiful|perfect|awesome|amazing|excellent|wonderful|cute|pretty|a lot|so much|very much|job|work|style|colou?rs|sky|one|picture|image|photo|شكرا|شكرًا|جزيلا|جزيلًا|جميل[ةه]?|رائع[ةه]?|"
    r"حلو[ةه]?|ممتاز[ةه]?|جدا|جدًا|سماء|صور[ةه]|ألوان|أحسنت)[\s,.!،]*){1,8}")


def praise(text: str) -> bool:
    """"Cool, thanks": the next message can still be about the picture before it."""
    return bool(_PRAISE.fullmatch(text.strip()))


PIC = r"(?:pictures?|photos?|photographs?|images?|logos?|icons?|pics?|drawings?|posters?|illustrations?|stickers?)"
_DET = r"(?:(?:the|this|that|my|our|his|her|their|its|these|those|all|every)\s+)"
_COLOUR = (r"(?:(?:light|dark|deep|pale|bright|navy|sky|more|less|a bit|a little|much|all|completely)\s+)*"
           r"(?:red|orange|yellow|green|blue|purple|violet|pink|brown|black(?: and white)?|white|gr[ae]y|gold(?:en)?|silver|teal|turquoise|navy|beige|maroon|cyan|magenta|"
           r"colou?rful|b&w)")
_LOOK = (rf"(?:{_COLOUR}|(?:(?:a bit|a little|a lot|much|even|slightly|more|less|too|very)\s+)*"
         r"(?:bright(?:er)?|dark(?:er)?|light(?:er)?|warm(?:er)?|cool(?:er)?|sharp(?:er)?|blurr(?:y|ier|ed)|vivid|bigger|smaller|larger|wider|taller|square|round|"
         r"circular|transparent|realistic|vintage|night(?:time)?|day(?:time)?|winter|summer|autumn|sunset|cartoonish)|(?:at|in the) (?:night|sunset|sunrise|dawn|dusk)|in (?:winter|summer|autumn|colou?r|the snow|the rain))")
_STYLE = (r"(?:(?:an?\s+)?(?:[\w-]+\s+)?(?:water ?colou?r|cartoon|painting|sketch|drawing|anime|comic|pixel art|line art|pop art|silhouette|sticker|night scene|winter scene)"
          rf"(?:\s+(?:style|painting|drawing|picture))?|{_COLOUR}|night|day|winter|summer)")
# What is in a picture. Nothing that is as often outside it: no wall, header, button, room, stain or cake.
_IN_IT = (r"(?:(?:\w+\s+)?(?:sky|background|foreground|sea|ocean|water|grass|clouds?|eyes?|hair|beard|face|skin|teeth|lips|shirt|t-shirt|dress|jacket|coat|suit|hat|cap|scarf|shoes|"
          r"car|bike|boat|flowers?|fur|text)|cats?|dogs?|fox(?:es)?|horses?|birds?|bears?|lions?|tigers?|rabbits?|owls?|fish|man|woman|boy|girl|child|person)")
_IT = rf"(?:it|this|that|them|him|her|{_DET}+(?:whole\s+)?{PIC})"
_THING = rf"(?:{_IT}|{_DET}{_IN_IT})"
_WHERE = (rf"(?:\s+(?:in|of|on|from)\s+{_DET}+{PIC}|\s+in (?:the )?(?:back(?:ground)?|front|foreground|corner|middle)|\s+(?:behind|next to|near|around)\s+(?:me|him|her|them|us|it))?")
_GONE = (rf"(?:{_DET}|an?\s+)(?:other\s+|extra\s+)?(?:\w+\s+)?(?:background|people|persons?|m[ae]n|wom[ae]n|guys?|girls?|boys?|kids?|child(?:ren)?|cars?|trees?|dogs?|cats?|birds?|text|writing|watermarks?|"
         r"wires?|scratches|wrinkles|reflections?|borders?|frame|crowd|shadows?|glasses|hat|date|logo)")
_NEWCOMER = (rf"(?:(?:an?|some|more|two|three)\s+)?(?:[\w-]+\s+)?(?:{_WEAR}|snow|rain|rainbow|clouds?|stars|sun|moon|sunset|flowers|trees|birds?|cats?|dogs?|balloons?|fog|shadow|(?:\w+ )?border)")
_EDIT = re.compile(
    rf"(?i)(?:make|turn|i want|i(?:'d| would) like)\s+{_THING}\s+(?:look\s+)?{_LOOK}{_WHERE}"
    rf"|(?:make|turn|change|convert|transform)\s+{_IT}\s+(?:in)?to\s+{_STYLE}"
    rf"|make\s+{_IT}\s+(?:(?:look\s+)?like\s+)?{_STYLE}"
    rf"|make\s+(?:him|her|them|{_DET}(?:man|woman|boy|girl|child|dog|cat|fox|person|people))\s+(?:look\s+)?(?:smile|younger|older|taller|slimmer)"
    r"|make\s+(?:me|us)\s+look\s+(?:younger|older|taller|slimmer)"
    rf"|(?:change|turn)\s+(?:the\s+)?(?:colou?r of\s+)?{_THING}(?:\s+colou?r)?\s+(?:in)?to\s+{_LOOK}{_WHERE}"
    rf"|(?:change|replace)\s+{_DET}(?:background|sky)\s+(?:to|with|by)\s+(?:(?:an?|the|some)\s+)?[\w-]+(?:\s+[\w-]+){{0,2}}"
    rf"|{_DET}{_IN_IT}\s+(?:should|must|needs? to|has to)\s+be\s+{_LOOK}"
    rf"|(?:remove|erase|cut out|take (?:out|away|off)|get rid of|hide|blur)\s+{_GONE}{_WHERE}"
    rf"|(?:add|put|give (?:him|her|it|them))\s+{_NEWCOMER}(?:\s+(?:on|to|in|behind|next to|over)\s+(?:{_THING}|(?:his|her|their|my|the) head))?"
    rf"|(?:crop|rotate|resize|flip|mirror|sharpen|brighten|darken|lighten|colou?ri[sz]e|upscale|enhance|retouch|restore|straighten|recolou?r)\s+(?:{_IT}|{_DET}(?:old\s+)?(?:{PIC}|background|sky|face))"
    r"(?:\s+(?:(?:to|into|as) (?:an? )?(?:square|circle)|(?:to the )?(?:left|right)|\d+ degrees|upside down|horizontally|vertically|a (?:bit|little)))?")
# Right after a picture, a few words are a change to it. Not a colour or a "nice sky" alone, which can be about anything.
_BIT = re.compile(
    rf"(?i)(?:(?:again|same|the same|this time|just|yes|now|and|but|(?:make |draw |do )?(?:me )?(?:another|one more)(?: one)?|it)[,\s]+)*"
    rf"(?:with(?:out)?\s+(?:the\s+)?(?:{_NEWCOMER}|{_WEAR})|(?:at|in the)\s+(?:night|sunset|sunrise|dawn|dusk|snow|rain)|in\s+(?:winter|summer|autumn|{_COLOUR})|"
    r"(?:(?:a bit|a little|much|even|slightly)\s+)?(?:bigger|smaller|brighter|darker|lighter|warmer|sharper|wider))"
    rf"|(?:again|same|the same|(?:another|one more)(?: one)?)[,\s]+(?:but\s+)?(?:in\s+)?{_LOOK}")
_KEEP = re.compile(rf"(?i)(?:keep|leave)\s+(?:{_IT}|{_DET}?(?:rest|other\s+\w+|{_IN_IT}))(?:\s+(?:as (?:it|they) (?:is|are)|the same))?")
_AR_COLOUR = (r"(?:ال)?(?:[أا]زرق|زرقاء|[أا]حمر|حمراء|[أا]خضر|خضراء|[أا]صفر|صفراء|[أا]سود|سوداء|[أا]بيض|بيضاء|بنفسجي[ةه]?|وردي[ةه]?|برتقالي[ةه]?|بني[ةه]?|رمادي[ةه]?|ذهبي[ةه]?|فضي[ةه]?)")
_AR_LOOK = rf"(?:{_AR_COLOUR}(?:\s+(?:فاتح|غامق|و{_AR_COLOUR}))?|[أا]كبر|[أا]صغر|[أا]فتح|[أا]غمق|شفاف[ةه]?|(?:في\s+)?(?:الليل|النهار|الغروب|الشتاء)|ليلا|ليلًا)"
_AR_PIC = r"(?:هذه\s+|هذا\s+)?(?:ال)?(?:صور[ةه]|شعار|لوجو|لوغو|رسم[ةه]|ملصق)"
_AR_THING = rf"(?:{_AR_PIC}|(?:ال)(?:سماء|خلفية|بحر|ماء|عين|عيون|شعر|وجه|قميص|فستان|سيارة|قبعة|قطة|كلب|ثعلب|حصان|عشب))"
_EDIT_AR = re.compile(
    rf"ت?(?:[إا]?جعل|خل|خلي|خلّي|لو[ّ]?ن)(?:ها|ه)?\s+(?:{_AR_THING}\s+)?(?:ب|بال)?(?:اللون\s+)?{_AR_LOOK}"
    rf"|ت?(?:غي[ّ]?ر|حو[ّ]?ل)\s+(?:لون\s+)?{_AR_THING}\s+(?:إلى|الى|ل)\s*(?:ال)?(?:لون\s+)?(?:{_AR_LOOK}|كرتون|رسم[ةه]?|شاطئ|بحر|غابة|جبل|أنمي|ليل|نهار)"
    rf"|ت?(?:[أا]زل|احذف|حذف|امسح|شيل)\s+(?:ال)(?:خلفية|أشخاص|اشخاص|ناس|نص|كتابة|رجل|سيارة|ظل)(?:\s+من\s+{_AR_PIC})?"
    rf"|ت?(?:[إا]قلب|دو[ّ]?ر|كب[ّ]?ر|صغ[ّ]?ر|فت[ّ]?ح|غم[ّ]?ق|وض[ّ]?ح|قص)\s*(?:ها|ه|\s{_AR_PIC})"
    r"|ت?(?:[أا]ضف|ضيف|ضع|حط)\s+(?:لها\s+|له\s+)?(?:قبعة|نظارة|نظارات|وشاح|ثلج|نجوم|قمر|غيوم|زهور|ورود)(?:\s+(?:حمراء|زرقاء|سوداء))?")
_BIT_AR = re.compile(rf"(?:(?:لكن|بس|نفسها|كمان|أكثر)\s+)*(?:(?:في|عند)\s+(?:الليل|النهار|الغروب|الشتاء|الثلج)|(?:مع|بدون)\s+(?:قبعة|نظارة|ثلج|وشاح)|[أا]كبر|[أا]صغر)")


def plain_change(text: str, before: bool = False) -> bool:
    """before: the message comes right after a picture made in this chat."""
    said = re.sub(r"(?i)\bblack and white\b", "b&w", core(text))
    parts = [p for p in re.split(r"(?i)\s*(?:[,.;]\s*(?:and\s+|then\s+)?|\s(?:and|then)\s)\s*", said) if p] if said else []
    forms = (_EDIT, _EDIT_AR, _BIT, _BIT_AR) if before else (_EDIT, _EDIT_AR)

    def fits(p: str, forms: tuple) -> bool:
        return any(f.fullmatch(p) for f in forms)
    if before and fits(said, forms):                       # "again, but blue": one form with a comma in it
        return True
    return bool(parts) and fits(parts[0], forms) and all(fits(p, (*forms, _BIT, _KEEP)) for p in parts[1:])
