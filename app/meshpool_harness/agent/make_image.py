"""make_image: a picture made, or an existing one changed, in a chat (G1).

The chat asks for it ("draw me a fox", "make the sky purple" with a picture attached); the account's own image model
makes it through the OpenAI-compatible /images/generations and /images/edits; the pictures are saved in the chat's
folder and shown in the reply with Download, Edit and Try again (ui/preview.js reads `image` on the files event).

  wanted(text)            does this message ask for a picture? The tool joins the chat's tools from then on.
  prepare(agent, args)    everything that can be wrong, found before any question and before anything is sent.
  agree(agent, job)       more than FREE pictures for one message: the price first, as a card.
  run(agent, job)         the calls, the files, the cost in the usage ledger, and what the model is told.
  mark(files, agent)      the turn's files that are made pictures, with what Try again asks for.

The deck engine has its own image client (engines/forge/design.py): it draws one 16:9 page picture and crops to it.
Prices are the ones it uses (engines/forge/assets/pictures.py)."""
from __future__ import annotations

import base64
import difflib
import hashlib
import io
import json
import re
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from meshpool_harness.core import tools as T
from meshpool_harness.core.tools import ToolError

NAME = "make_image"


class NoPicture(ToolError):
    """Why no picture was made: words for the model, and `key`, the sentence for the person (ui/strings), which
    agent/picture_rule.py puts below the reply."""

    def __init__(self, text: str, key: str, **kw):
        super().__init__(text)
        self.key, self.kw = key, kw


FREE = 4                     # pictures one message may make before the price is asked about
MOST = 50                    # in one call; an image API takes at most PER_CALL at once
PER_CALL = 10
MAX_BYTES = 20 * 1024 * 1024
TIMEOUT_S = 300
SIZES = ("1024x1024", "1536x1024", "1024x1536")
NO_MODEL = ("This account has no image model, so no picture was made. Tell the user that in one sentence, and that a key "
            "or plan with an image model can be added in Settings. Do not draw it another way unless they ask.")

SCHEMA = T._fn(
    NAME, "Make a picture (photo, illustration, logo, icon, sticker, poster art), or change an existing one, with the "
          "account's image model. Use it whenever the user asks for a picture or for a change to one. Give `image` to "
          "change a picture they attached or one in the folder (also one you made): a new file is saved and the "
          "original is kept. For several versions of one idea use `n`, not several calls. The user sees the result in "
          "the chat. Not for charts or diagrams of data (draw those with code).",
    {"prompt": {"type": "string", "description": "What the picture shows, in full: subject, style, colours, any exact "
                                                 "words in it. For a change: what to change and what stays the same"},
     "image": {"type": "string", "description": "Optional: the picture to change: the full path "
                                                "where an attached one is saved, or the path of one in the folder"},
     "n": {"type": "integer", "description": "Optional: how many versions (default 1)"},
     "size": {"type": "string", "description": "Optional: 1024x1024 (square), 1536x1024 (wide) or 1024x1536 (tall)"},
     "background": {"type": "string", "description": "Optional: transparent, for a clear background"},
     "name": {"type": "string", "description": "Optional: a short file name, without the ending"}}, ["prompt"])
# Offered until a message is about a picture: enough to know the tool is there, at a fifth of the size on every call.
SHORT = {"type": "function", "function": {"name": NAME, "description": "Draw a picture.",
                                          "parameters": {"type": "object", "properties": {"prompt": T.S}}}}


# ------------------------------------------------------------------------------------------------ is it asked for
_WORDS = ("picture pictures image images photo photos photograph illustration illustrations drawing drawings logo logos "
          "sticker stickers poster posters painting paintings sketch portrait cartoon artwork wallpaper avatar mascot "
          "banner thumbnail watercolor watercolour caricature clipart selfie infographic").split()
_ASK = re.compile(
    r"(?i)\b(?:" + "|".join(_WORDS) + r"|pics?|imgs?|icons?|emoji|memes?|flyers?|clip art|colou?ring page|book cover|"
    r"album cover|draw|paint|illustrate|png|jpe?g|webp|heic|"
    # the same ask in the other languages people write in here
    r"dessin\w*|dibuj\w*|imagen|imágen\w*|logotipo|bild(?:er)?|zeichn\w*|desenh\w*|imagem|immagin\w*|disegn\w*|resim|çiz)\b"
    r"|صور[ةهت]?|رسم|رسوم|شعار|لوج?و|لوغو|أيقون|ايقون|ملصق|بوستر|بوسطر|لوحة|كاريكاتير|خلفية")


def wanted(text: str) -> bool:
    """The message asks for a picture or is about one. Wide on purpose: a tool offered in vain costs a few tokens, one
    that is missing makes the agent say it cannot draw. A misspelled word counts ("ilustration", "pciture")."""
    text = str(text or "")[:4000]
    if _ASK.search(text):
        return True
    return any(difflib.get_close_matches(w, _WORDS, 1, 0.84) for w in set(re.findall(r"[a-z]{6,14}", text.lower())))


# asks() moves a chat to another agent, so it is narrow where wanted() is wide: the message itself has to ask for a picture
# ("draw me a cat"), not mention one inside a request about something else ("users need a photo for the profile").
_NOUN = (r"(?:picture|image|photo|illustration|drawing|painting|logo|icon|sticker|poster|avatar|mascot|wallpaper|artwork|"
         r"portrait|cartoon|sketch|banner)s?\b"
         # "an image of the sea", not "an image gallery", "an avatar uploader"
         r"(?=\s*(?:$|[.,!?;:\n(\"'-]|(?:of|for|with|without|showing|that|where|about|from|in|on|as|like|to|and|please|at|using|"
         r"by|this|here|today|now)\b))")
_NOT_ADJ = (r"(?!(?:sure|an?|the|this|that|these|those|every|each|all|it|its|to|in|on|with|without|for|of|from|and|or|can|user|"
            r"users|people|docker|container|disk|disc|vm|iso|base|system|boot|when|where|which|if)\b)")
_START = r"(?:^\s*|[.!?\n:;]\s*|\b(?:also|now|please|hi|hello|hey|ok|okay)[,\s]+|(?P<after>,|\band|\bthen)\s+(?:then\s+)?)"
_CAN = r"(?:(?:please|kindly|just)\s+)?(?:(?:can|could|will|would) you\s+(?:please\s+)?|i(?:'d| would)? (?:want|like) you to\s+|let'?s\s+)?"
_MAKE = re.compile(
    rf"(?i){_START}{_CAN}(?:"
    # make (me) (a|three) (small red) picture
    rf"(?:make|create|generate|design|draw|paint|sketch|do(?!\s+you\b)|give|get)\s+(?:(?:me|us)\s+)?(?:(?:an?|another|some|one|our|my)\s+)?"
    rf"(?:{_NOT_ADJ}[\w'-]+,?\s+){{0,5}}{_NOUN}"
    rf"|(?:create|generate|design|draw|paint|sketch)\s+(?:me\s+|us\s+)?the\s+(?:{_NOT_ADJ}[\w'-]+\s+){{0,3}}{_NOUN}\s+(?:of|for)\b"
    rf"|(?:make|create|draw|generate)\s+(?:me\s+)?(?:another|a new|one more)\s+version\s+of\s+(?:this|that|the)\s+{_NOUN}"
    # draw (me) a cat: the thing itself, with no word for a picture
    r"|(?:draw|paint|illustrate|sketch)\s+(?:(?:me|us)\s+)?(?:an?|my|our|some|two|three|four)\s+\w"
    r"|(?:draw|paint|sketch)\s+(?:me|us)\s+(?!up\b)\w"      # "draw me up a contract" is no picture
    # I need a picture of the sea
    rf"|(?:i|we)(?:'d| would)?\s+(?:also\s+|really\s+)?(?:need|want|like)\s+(?:to have\s+)?(?:an?|another|some|\d+|two|three|four)\s+"
    rf"(?:{_NOT_ADJ}[\w'-]+,?\s+){{0,5}}{_NOUN})"
    r"|(?:^|[\s.،؟!])(?:ارسم|إرسم|ترسم)\w*\s+\S"
    r"|(?:^|[\s.،؟!])(?:صمم|تصمم|اعمل|إعمل|تعمل|أنشئ|انشئ|ولد|ولّد|سو[ِي]?|تسوي)\s+(?:(?:لي|لنا)\s+)?"
    r"(?:(?:\d+|[٠-٩]+|ثلاث|ثلاثة|أربع|اربع|أربعة|خمس|خمسة)\s+)?(?:صور|شعار|لوجو|لوغو|ملصق|بوستر|رسم(?!\s*بياني)|أيقون|ايقون)")
# "When someone clicks save, create an image": the start of the sentence says it is not asked for now
_CLAUSE = re.compile(r"(?i)\b(?:when|whenever|if|once|after|each|every|users?|they|visitors?|let|lets|allow|should|must|can|so)\b")
# The picture is part of a program, or is drawn by one.
_IN_CODE = re.compile(
    r"(?i)[\w)-]\.(?:css|scss|less|html?|vue|svelte|swift|dart|xml|ya?ml|toml|json)\b"
    r"|\b(?:css|html5?|svg|tkinter|swiftui|pygame|matplotlib|seaborn|plotly|ggplot2?|pil|opencv|javascript|typescript|"
    r"mermaid|latex|tikz|database|sprite|game loop|for (?:each|every) (?:user|product|row|record|item|file|entry)|"
    r"(?:in|with|using|via|from) (?:python|pillow|java|php|qt|react|vue|svelte|angular|django|flask|c\+\+|code)|"
    r"button|toolbar|nav ?bar|side ?bar|tooltip|drop-?down|modal|check ?box|placeholder|uploader|"
    r"(?:the|a|html5?) canvas|(?:log ?in|sign ?up|settings|profile|admin|checkout|landing|web) ?(?:page|screen|form|view))s?\b"
    r"|\bالكود\b|\bكود\b|\bدالة\b|\bزر\b|\bواجهة\b")
_DATA = re.compile(                                        # drawn with code, as the tool's own description says
    r"(?i)\b(?:draw|sketch|make|create|generate)\s+(?:me\s+|us\s+)?(?:(?:an?|the|my|our|some)\s+)?"
    rf"(?:{_NOT_ADJ}[\w-]+\s+){{0,3}}(?:charts?|graphs?|plots?|"
    r"diagrams?|flow ?charts?|histograms?|tables?|boxe?s?|rectangles?|lines?|borders?|grids?|curves?|conclusions?|wireframes?|"
    r"timelines?|schema|(?:mind|site|road) ?maps?|mindmaps?|roadmaps?|sitemaps?)\b|ارسم\w*\s+(?:لي\s+)?(?:مخطط|رسم|جدول|خط|مربع|مستطيل)")
# "a logo for my app", "a poster for our library": what the picture is for, not a program to change
_FOR_WHOM = re.compile(r"(?i)\bfor (?:my|our|the) (?:[\w'-]+ ){0,3}?(?:app|application|class|library|web ?site|api)\b")

# In a Code chat a picture word nearly always belongs to the program: "create a banner for the cookie notice", "draw a
# circle at the mouse position", "create an image and push it to ECR". No list of such requests is ever complete, so there
# the whole message has to be one plain ask, for the person or by the word for a picture: "draw me a cat", "make a picture
# of a fox in the snow". It has to be of something no program is made of (_SUBJECT), and nothing may say what it is drawn
# with or when ("in OpenGL", "with paper.js", "on click"): a word right after in, on, with or by is that, unless it is one of
# a few (_BARE). A logo, icon, banner or avatar is not enough. An ask that is missed leaves the chat with the agent it has;
# one that is wrongly taken moves the person's code work.
_ONE = r"(?:an?|two|three|four|five|six|some|\d)"
_PLAIN = re.compile(
    rf"(?i)(?:(?:hi|hello|hey|ok|okay|also|now)[,\s]+)?{_CAN}(?:"
    rf"(?:make|create|generate|draw|paint|sketch|do)\s+(?:(?:me|us)\s+)?{_ONE}\s+(?:{_NOT_ADJ}[a-z'-]+,?\s+){{0,3}}"
    r"(?:picture|image|photo|photograph|illustration|painting|drawing|portrait|cartoon|watercolou?r)s?\s+of"
    r"|(?P<short>(?:draw|paint|sketch|illustrate)\s+(?:me|us))"
    rf")\s+(?P<what>(?:{_ONE}|my)\s+[^\W\d_][^\d_.:;!?\n(){{}}<>=/\\`\"#@*|\[\]]*?)(?:,?\s*please)?\s*[.!?]*\s*")
_PLAIN_AR = re.compile(
    r"(?:(?:ممكن|من فضلك|لو سمحت|هل يمكنك أن)[،\s]+)?(?:(?P<short>(?:ارسم|إرسم|ترسم)\s+(?:لي|لنا))"
    r"|(?:اعمل|إعمل|تعمل|صمم|تصمم|أنشئ|انشئ|سو[ِي]?)\s+(?:لي|لنا)\s+صور[ةه])"
    r"\s+(?P<what>[ء-ي\u064b-\u0652،\s]+?)\s*[.!؟]*\s*")
_SUBJECT = re.compile(
    r"(?i)\b(?:cats?|kittens?|dogs?|pupp(?:y|ies)|fox(?:es)?|horses?|ponies|pony|lions?|tigers?|bears?|wolf|wolves|rabbits?|"
    r"bunny|birds?|owls?|eagles?|parrots?|ducks?|chickens?|penguins?|elephants?|giraffes?|monkeys?|camels?|cows?|sheep|goats?|"
    r"deer|whales?|dolphins?|sharks?|fish|octopus|turtles?|butterfl(?:y|ies)|dragons?|unicorns?|dinosaurs?|mermaids?|"
    r"astronauts?|knights?|pirates?|wizards?|witch(?:es)?|princess(?:es)?|superhero(?:es)?|flowers?|roses?|sunflowers?|forests?|"
    r"mountains?|beach(?:es)?|islands?|waterfalls?|sunsets?|sunrises?|rainbows?|lighthouses?|castles?|villages?|cottages?|"
    r"house|cake|pizza|coffee|teapots?|bicycles?|sailboats?|robots?|city|sea|ocean|moon|garden|woman|man|child|children)\b"
    r"|(?:^|\s)ل?(?:قط[ةه]?|قطط|كلب|كلاب|ثعلب|حصان|خيل|أسد|اسد|نمر|دب|ذئب|أرنب|ارنب|عصفور|طائر|بومة|نسر|بطة|فيل|زرافة|قرد|جمل|"
    r"بقرة|خروف|غزال|حوت|دلفين|سمكة|سلحفاة|فراشة|تنين|ديناصور|أميرة|اميرة|فارس|وردة|ورود|زهرة|زهور|غابة|جبل|جبال|شاطئ|جزيرة|"
    r"شلال|غروب|قلعة|قرية|بيت|فنجان|قهوة|كعكة|منارة|روبوت|مدينة|بحر|قمر|حديقة|امرأة|رجل|طفل|طفلة|أطفال)(?=\s|$)")
# "in the snow", "with a hat", "in winter": the picture. "in Unity", "on click", "في بايثون": the program.
_BARE = re.compile(
    r"(?i)\b(?:in|on|with|by|through) (?!(?:an?|the|two|three|four|some|his|her|their|my|no|love|space|flight|bed|snow|rain|winter|"
    r"spring|summer|autumn|watercolou?r|oils?|pencil|ink|black|colou?r|clear|transparent)\b)"
    r"|(?:^|\s)(?:باستخدام|بواسطة|بلغة|بمكتبة|عبر)(?=\s)|(?:^|\s)(?:في|على|مع)\s+(?!(?:غابة|جبل|شاطئ|جزيرة|حديقة|مدينة|قرية|بحر|بيت|"
    r"قلعة|طفل|طفلة|قطة|كلب)(?=\s|$))")
# What says the thing is part of something else, or that more is asked than the picture.
_MORE = re.compile(
    r"(?i)\b(?:that|which|when\w*|while|where|then|so|if|each|every|it|its|this|these|those|them|to|from|"
    r"at(?! (?:night|dawn|dusk|sunset|sunrise|sea|home)\b)|using|via|into|"
    r"onto|per|as|our|above|below|behind|around|between|against|users?|"
    r"with (?!(?:an?|two|three|some|his|her|their|no|clear|transparent)\b)|for (?!(?:an?|my|his|her)\b)|"
    r"(?:of|for|with|and|or|as) the|and (?!(?:an?|two|three|some|his|her|their)\b)|"
    # drawn on a screen by a program, also when it is asked with "me"
    r"bars?|buttons?|forms?|menus?|boards?|loaders?|spinners?|cursors?|pointers?|popups?|dialogs?|widgets?|headers?|footers?|"
    r"screens?|pages?|panels?|cards?|tabs?|badges?|inputs?|fields?|divs?|views?|layouts?|apps?|(?:web ?)?sites?|dashboards?|"
    r"effects?|shaders?|templates?|fixtures?|tests?|data|files?|models?|diagrams?|games?|graphics|css|bash|"
    r"circles?|squares?|triangles?|polygons?|ellipses?|arcs?|dots?|pixels?|spirals?|cubes?|spheres?|shapes?|arrows?|axis|axes|"
    r"maps?|treemaps?|heatmaps?|terminal|console|ascii|fractals?|mazes?|qr|barcodes?|"
    r"docker\w*|containers?|kubernetes|servers?|linux|ubuntu|gradients?|"
    r"canvas|window|top|bottom|left|right|cent(?:er|re)|corner|middle)\b"
    r"|(?:^|\s)(?:[وبفك]?ال|لل)\S|(?:^|\s)(?:عند\w*|لما|كل|لكل|ثم|حسب|إذا|اذا|زر|شاشة|صفحة|واجهة|تطبيق|قائمة|نموذج|شريط|دوكر|"
    r"حاوية|مصغرة|افتراضية|احتياطية|متجاوبة|جدول|مخطط|رسم|دائرة|مربع|مثلث|مستطيل|خط|خلفية)(?=\s|$)|\sو\S+ها?(?=\s|$)")
# Try again's own message (strings pic.again_ask): what follows is the picture's description, however long
_AGAIN = re.compile(r"(?i)make another version of this picture: \S|أنشئ نسخة أخرى من هذه الصورة: \S")


def _plain(own: str) -> bool:
    """The whole message is one ask for a picture (asks, in a Code chat)."""
    from meshpool_harness import office_intent as OI
    own = own.strip()
    if _AGAIN.match(own):
        return True
    m = _PLAIN.fullmatch(own) or _PLAIN_AR.fullmatch(own)
    if not m or _MORE.search(m["what"]) or _IN_CODE.search(own) or _DATA.search(own) or OI.about_code(own):
        return False
    if not _SUBJECT.search(m["what"]) or _BARE.search(m["what"]):
        return False
    return len(m["what"].split()) <= (6 if m.re is _PLAIN_AR or m["short"] else 16)


def asks(text: str, code: bool = False) -> bool:
    """The message plainly asks for a picture to be made: a chat Auto gave to an outside agent, which has no image tool,
    comes to meshpool's own (ui/agent_api.py _office_to_own). A request about code that mentions one does not: it would
    take the chat from the agent that is doing the work, for good. code: it is a Code chat, where only _plain counts."""
    from meshpool_harness import office_intent as OI
    own = str(text or "").split(OI.SEP)[0][:4000]
    if code or _AGAIN.match(own.strip()):                  # Try again: what follows is the picture's description, whatever it says
        return _plain(own)
    asked = any(not (m["after"] and _CLAUSE.search(re.split(r"[.!?\n;]", own[:m.start()])[-1])) for m in _MAKE.finditer(own))
    if not asked or _IN_CODE.search(own) or _DATA.search(own):
        return False
    return not OI.about_code(_FOR_WHOM.sub(" ", own))


def in_chat(messages) -> bool:
    """A picture was already made in this chat ("now at night" after a restart is still about it)."""
    return any((c.get("function") or {}).get("name") == NAME for m in messages or [] if isinstance(m, dict)
               for c in m.get("tool_calls") or [] if isinstance(c, dict))


# ------------------------------------------------------------------------------------------------ the image model
_IMAGE_MODEL = re.compile(
    r"(?i)gpt-image|dall-?e|imagen|flux|stable-?diffusion|sdxl|\bsd-?3|seedream|recraft|ideogram|hidream|kandinsky|"
    r"playground-v|midjourney|nano-?banana|grok-imagine|(?:^|[-_/.])image(?:$|[-_/.:\d])")
_NOT_MAKER = re.compile(r"(?i)embed|vision|video|moderation|upscal|caption|classif|segment|to-text|(?:^|[-_/])ocr")
_EDIT_ONLY = re.compile(r"(?i)[-_/.](?:edit|kontext|inpaint|redux|fill)")
_BEST = ("gpt-image-2", "gpt-image-1.5", "gpt-image-1", "gpt-image-1-mini")


def _bare(model: str) -> str:
    return str(model).rsplit("/", 1)[-1]


def models(ids: list[str], edit: bool = False) -> list[str]:
    """The account's image models, best first. `ids`: what it lists; with no list, the ones meshpool knows are tried."""
    from engines.forge.assets import pictures as P
    named = list(P.settings()["models"])                  # the one chosen in the settings first
    if not ids:
        return named[:2]
    have = [i for i in ids if _IMAGE_MODEL.search(i) and not _NOT_MAKER.search(i)
            and (edit or not _EDIT_ONLY.search(i)) and not (edit and "dall-e-3" in i.lower())]
    order = [*named, *_BEST]

    def rank(i: str) -> tuple:
        b = _bare(i).lower()
        return (0 if edit and _EDIT_ONLY.search(i) else 1, next((k for k, n in enumerate(order) if b == n.lower()), 99))
    return sorted(have, key=rank)[:4]


def price_of(model: str) -> float:
    from engines.forge.assets import pictures as P
    return P.price_of(_bare(model))


# ------------------------------------------------------------------------------------------------ before it runs
def _size(v) -> str:
    """The size to ask for: as given, or a word for a shape, or "" (the image model's own choice)."""
    s = str(v or "").strip().lower().replace("×", "x").replace(" ", "")
    m = re.fullmatch(r"(\d{2,5})x(\d{2,5})", s)
    if m:
        w, h = int(m.group(1)), int(m.group(2))
        return f"{w}x{h}" if w >= 64 and h >= 64 else ""   # "00x00": the image model's own choice
    m = re.fullmatch(r"(\d{1,2}):(\d{1,2})", s)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return "" if not a or not b else SIZES[0] if a == b else SIZES[1] if a > b else SIZES[2]
    return next((z for w, z in (("square", SIZES[0]), ("land", SIZES[1]), ("wide", SIZES[1]), ("horiz", SIZES[1]),
                                ("port", SIZES[2]), ("tall", SIZES[2]), ("vert", SIZES[2])) if w in s), "")


def _clear(v) -> str:
    """"transparent" when a clear background is asked for, not when the words say there must be none."""
    s = str(v or "").strip().lower()
    if re.search(r"transp|clear|alpha", s):
        return "" if re.search(r"\b(?:not?|non|without|never|isn'?t|opaque|solid)\b", s) else "transparent"
    return "transparent" if s in ("none", "no", "no background", "without background") else ""


def _nearest(size: str) -> str:
    w, h = map(int, size.split("x"))
    return min(SIZES, key=lambda z: abs(int(z.split("x")[0]) / int(z.split("x")[1]) - w / max(h, 1)))


def _source(agent, name: str) -> dict:
    """The picture to change: {"name", "data", "mime"}. Only one from the chat's folder, a folder the user added, or the
    files they attached; anything else would be sent to the image service because a page or a file said to."""
    from meshpool_harness import attach_notes as AN
    from meshpool_harness import config as C
    raw = str(name).strip().strip("\"'`")
    raw = T.expand_path(T.fix_win_path(re.sub(r"^file://(?:localhost)?(?=/)", "", raw)))
    base = Path(raw.replace("\\", "/")).name
    ws = agent.ws
    own = [Path(ws.root), *map(Path, getattr(ws, "extra_roots", []) or [])]
    kept = [Path(p) for p in C.upload_roots(agent.id)]
    said = [raw] if "\\" not in raw else [raw, raw.replace("\\", "/")]     # art\\logo.png, on a Mac too
    if Path(raw).is_absolute():
        tries = [Path(raw)]
    else:                                                  # a bare name can be more than one picture: _named says which
        tries = [r / x for x in said if "/" in x for r in own + kept]
    found = next((p for p in tries if p.is_file()), None) or (_named(agent, base, own, kept) if base else None)
    if found is None and (now := _attached(agent)) and len(now) == 1:      # one picture came with this message: it is meant
        found = now[0]
    if found is None:
        have = sorted({p.name for r in own if r.is_dir() for p in r.iterdir() if p.suffix.lower() in _ENDINGS})
        raise NoPicture(f"The picture {base or raw} was not found in this chat's folder or its attachments, so nothing was "
                        "sent. " + (f"Pictures in the folder: {', '.join(have[:8])}. " if have else "") +
                        "Ask the user to attach it, or give its exact name.", "pic.no_file", name=base or raw)
    real = found.resolve()
    inside = any(real == r or r in real.parents for r in (x.resolve() for x in own + kept))
    if not inside and not getattr(ws, "anywhere", False):  # Bypass permissions: no folder limit
        raise NoPicture(f"{base} is not in this chat's folder or its attachments, so it was not sent. Ask the user to "
                        "attach it to a message.", "pic.no_file", name=base)
    data = real.read_bytes()
    kind = _kind(data)
    if kind == TOO_LARGE:
        raise NoPicture(f"{base} is too large to change here (more than {MOST_PIXELS // 1_000_000} million pixels), so it was "
                        "not sent. Tell the user, and ask for a smaller copy.", "pic.no_large", name=base)
    if kind not in ("png", "jpeg", "webp") or len(data) > MAX_BYTES:
        data = _smaller(AN.as_png(data) or b"")
        kind = _kind(data)
    if not data:
        raise NoPicture(f"{base} is not a picture that can be opened, so it was not sent.", "pic.no_open", name=base)
    return {"name": found.name, "path": str(real), "data": data, "mime": "image/" + kind}


def _attached(agent) -> list[Path]:
    """The pictures attached to this message."""
    said = str((getattr(agent, "_user_said", None) or [""])[-1])
    return [p for p in (Path(agent.ws.root) / x for x in re.findall(r"saved at: (.+?)(?:\]|\. It(?:s| is)\b)", said))
            if p.suffix.lower() in _ENDINGS and p.is_file()]


def _named(agent, base: str, own: list[Path], kept: list[Path]) -> Path | None:
    """The picture a bare name means. One attached to this message comes first. Else the name has to mean one picture:
    a file in the folder and an attachment, or two attachments (every pasted picture is called image.png), can share it,
    and changing the wrong one costs money and is not noticed; the model is then given the full paths to choose from."""
    low = base.casefold()

    def named(p: Path) -> bool:                            # "Logo.PNG" for logo.png; "image (2).png" was attached as image.png
        n = p.name.casefold()
        return low in (n, re.sub(r" \(\d+\)(?=\.[^.]+$)", "", n)) and p.is_file()

    def first(roots: list[Path]) -> list[Path]:
        for r in roots:
            if (r / base).is_file():
                return [r / base]
            hit = [p for p in r.iterdir() if p.name.casefold() == low and p.is_file()] if r.is_dir() else []
            if hit:
                return hit[:1]
        return []
    mine = [r for r in kept if r.name.startswith("chat-") and r.is_dir()]
    found = [p for r in mine for p in sorted(r.iterdir()) if named(p)] + first(own)
    now = {p.resolve() for p in _attached(agent)}
    found = [p for p in found if p.resolve() in now] or found
    if len(found) > 1:                                     # the same picture kept twice is one picture
        found = list({p.read_bytes(): p for p in reversed(found)}.values())[::-1]
    if len(found) > 1:
        raise NoPicture(f"{len(found)} pictures here are called {base}, so nothing was sent: " + "; ".join(map(str, found))
                        + ". Call make_image again with the full path of the one the user means. Ask them only if the chat "
                          "does not make it clear.", "pic.no_which", name=base)
    return found[0] if found else next(iter(first([r for r in kept if r not in mine])), None)


TOO_LARGE = "too large"
MOST_PIXELS = 178_000_000    # Pillow opens no picture above this
_ENDINGS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif", ".ico")


def _kind(data: bytes) -> str:
    """png, jpeg, webp, gif or another picture format; TOO_LARGE; "" for a file that is not a picture."""
    from PIL import Image
    try:
        with Image.open(io.BytesIO(data)) as im:
            return str(im.format or "").lower()
    except Image.DecompressionBombError:
        return TOO_LARGE
    except Exception:  # noqa: BLE001 - not a picture
        return ""


def _smaller(png: bytes) -> bytes:
    from PIL import Image
    if len(png) <= MAX_BYTES:                              # b"" too: not a picture
        return png
    with Image.open(io.BytesIO(png)) as im:
        im.thumbnail((3000, 3000))
        out = io.BytesIO()
        im.save(out, "PNG")
        return out.getvalue()


def _can_save(root: Path) -> None:
    """The pictures are paid for once they are made, so that they can be kept is known before anything is sent."""
    try:
        with tempfile.TemporaryFile(dir=root) as f:
            f.write(b"x")
    except OSError:
        raise NoPicture("The chat's folder is gone or files cannot be saved in it, so nothing was sent and nothing was paid. Tell the "
                        "user, and that another folder can be chosen for this chat.", "pic.no_folder") from None


def prepare(agent, args: dict) -> dict:
    """The job, or a ToolError in plain words. Nothing is sent and nothing is asked here."""
    c = _count(agent)
    try:
        job = _prepare(agent, args, c)
    except ToolError as e:
        c["why"] = (getattr(e, "key", "pic.none"), getattr(e, "kw", {}))
        raise
    c.pop("why", None)
    return job


def _same(args: dict, image: str) -> tuple:
    """What makes two calls the very same one: the prompt, the picture, the size and the background."""
    return " ".join(str(args.get("prompt") or "").lower().split()), image, _size(args.get("size")), _clear(args.get("background"))


def _prepare(agent, args: dict, c: dict) -> dict:
    from meshpool_harness import transcribe as TR
    prompt = str(args.get("prompt") or "").strip()
    if not prompt:
        raise ToolError("make_image needs a prompt: what the picture shows.")
    want = max(1, int(args.get("n") or 1))
    src = _source(agent, args["image"]) if str(args.get("image") or "").strip() else None
    same = _same(args, hashlib.sha256(src["data"]).hexdigest() if src else "")
    have = [p for p in c["sent"].get(same, []) if p.is_file()]
    if have and want == 1:
        return {"have": have}
    _can_save(Path(agent.ws.root))
    base, key = TR._endpoint()
    if not base:
        raise NoPicture(NO_MODEL, "pic.no_model")
    try:
        found = models(agent._wait(TR.endpoint_models, base, key), edit=bool(src)) or \
            models(agent._wait(TR.endpoint_models, base, key, True), edit=bool(src))  # a new key or plan since the last look
    except TR.NoList as e:                   # nobody knows what the account has: not the same as having no image model
        raise NoPicture(f"No picture was made: {e}. Tell the user that in one sentence.",
                        "pic.no_account" if e.bad_key else "pic.no_answer") from e
    if not found:
        raise NoPicture(NO_MODEL, "pic.no_model")
    return {"prompt": prompt[:30000], "src": src, "models": found, "base": base.rstrip("/"), "key": key, "want": want,
            "n": min(want, MOST), "size": same[2], "background": same[3], "same": same, "name": str(args.get("name") or "")}


# ------------------------------------------------------------------------------------------------ the price
def _count(agent) -> dict:
    """The pictures of this message so far; starts again with each message. agreed: how many may be made with no question.
    sent: the pictures of each call (_same). why: the reason the last call made none. called, back: agent/picture_rule.py."""
    c = agent.__dict__.setdefault("_pictures", {})
    if c.get("turn") != getattr(agent, "_turn_no", 0):
        c.clear()
        c.update(turn=getattr(agent, "_turn_no", 0), made=0, agreed=FREE, sent={})
    return c


def _coming(agent, call_id: str, n: int) -> int:
    """This call's pictures and those of the make_image calls after it in the same step: one question for them all. The
    very same call again makes none."""
    calls = next((m.get("tool_calls") for m in reversed(getattr(agent, "messages", None) or [])
                  if m.get("role") == "assistant"), None) or []
    at = next((i for i, c in enumerate(calls) if call_id and c.get("id") == call_id), None)
    if at is None:
        return n
    seen = set()
    for c in calls[at:]:
        f = c.get("function") or {}
        if f.get("name") == NAME:
            try:
                a = json.loads(f.get("arguments") or "{}")
                more, same = max(1, min(int(a.get("n") or 1), MOST)), _same(a, str(a.get("image") or ""))
            except (ValueError, TypeError, AttributeError):
                more, same = 1, None
            if c is not calls[at] and (more > 1 or same is None or same not in seen):
                n += more
            seen.add(same)
    return min(n, MOST)


def agree(agent, job: dict, call_id: str = "") -> tuple[bool, str]:
    """(go on, the user's note). Up to FREE pictures for one message are simply made. Beyond that the count and the price
    are shown first; where nothing asks (Skip and Bypass permissions) they are said in the chat as the work starts."""
    from meshpool_harness import config as C
    from meshpool_harness.agent.core import _sandbox_auto_on
    from meshpool_harness.core import permrules as PR
    c = _count(agent)
    if job.get("have"):                                    # it is there already: nothing to pay
        return True, ""
    if c.get("no"):
        c["why"] = ("pic.no_agreed", {})
        return False, ""                                   # one no is enough for one message
    n = _coming(agent, call_id, job["n"])
    each = price_of(job["models"][0])
    over = c["made"] + n > c["agreed"]
    skip = agent.mode in C.SKIP_MODES
    every = agent.mode == "ask" and not _sandbox_auto_on()       # Settings: ask before every command and change
    if not over and not (every and not skip):
        return True, ""
    what, cost = f"{n} pictures" if n > 1 else "a picture", f"${n * each:.2f}"
    if skip:
        agent.emit({"type": "status", "text": f"Making {what} for about {cost}."})
        c["agreed"] = max(c["agreed"], c["made"] + n)
        return True, ""
    if not agent.approve:
        return False, (f"Nobody is here to agree to the price of {what} (about {cost}). Up to {FREE} for one message "
                       "need no answer.")
    lines = [f"Each picture costs about ${each:.2f}."]
    if c["made"]:
        lines.append(f"{c['made']} already made for this message.")
    if job["want"] > MOST:
        lines.append(f"{MOST} is the most for one message, not {job['want']}.")
    decision, note = PR.approve_with_scope(agent.approve, "mcp", f"Make {what} for about {cost}?",
                                           "\n".join(lines) + "\n\nDetails:\n" + job["prompt"][:3000], "once")
    if decision not in ("yes", "always", "save"):
        c["no"], c["why"] = not note, ("pic.no_agreed", {})       # with a note the model may put it right and ask again
        return False, note or ""
    c["agreed"] = max(c["agreed"], c["made"] + n)
    return True, note or ""


# ------------------------------------------------------------------------------------------------ the calls
def _form(fields: dict, src: dict) -> tuple[bytes, str]:
    mark = uuid.uuid4().hex
    out = [f'--{mark}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode() for k, v in fields.items()]
    ext = src["mime"].split("/")[1].replace("jpeg", "jpg")
    out += [f'--{mark}\r\nContent-Disposition: form-data; name="image"; filename="picture.{ext}"\r\n'
            f"Content-Type: {src['mime']}\r\n\r\n".encode(), src["data"], f"\r\n--{mark}--\r\n".encode()]
    return b"".join(out), f"multipart/form-data; boundary={mark}"


def _send(job: dict, fields: dict, source: str) -> tuple[int, dict, list[bytes]]:
    """One image call: (status, answer, pictures). What it cost goes in the ledger here, so a call that finishes after
    Stop is counted too. A spending limit it would pass stops the turn, as for any model call."""
    from meshpool_harness import transcribe as TR
    from meshpool_harness.core import endpoint as EP
    from meshpool_harness.core import usage
    from meshpool_harness.core.private_words import walk
    model, each, key = fields["model"], price_of(fields["model"]), job["key"]
    if job["src"]:
        body, ctype = _form(fields, job["src"])
    else:
        body, ctype = json.dumps(fields).encode(), "application/json"
    url = EP.with_query(f"{job['base']}/images/{'edits' if job['src'] else 'generations'}")
    req = urllib.request.Request(url, data=body, method="POST",
                                 headers={**TR._headers(job["base"], key), "Content-Type": ctype})
    with usage.reserve(model, base=job["base"], usd=each * int(fields["n"])):
        try:
            with EP.urlopen(req, timeout=TIMEOUT_S) as r:
                st, raw = r.status, r.read()
        except urllib.error.HTTPError as e:
            st, raw = e.code, e.read()
        except Exception as e:  # noqa: BLE001 - no answer: said in plain words by the caller
            usage.record_failed(model, base=job["base"], source=source, why=type(e).__name__)
            return 0, {"error": {"message": EP.redact_key(f"{type(e).__name__}: {e}", key)[:300]}}, []
        try:
            d = json.loads(raw.decode("utf-8", "replace"))
            d = d if isinstance(d, dict) else {}
        except ValueError:
            d = {}
        # everything but the pictures and their addresses, which are used as they came
        d = {k: v if k == "data" else walk(v, lambda s: EP.redact_key(s, key)) for k, v in d.items()}
        pics = _pictures(d) if st == 200 else []
        if st == 200:
            cost = each * max(len(pics), 1)
            usage.record(model, d.get("usage") if isinstance(d.get("usage"), dict) else None, base=job["base"],
                         source=source, request_chars=len(job["prompt"]),
                         extra={"cost": cost, "budget_cost": cost, "price_src": "picture", "pictures": len(pics)})
    return st, d, pics


def _pictures(d: dict) -> list[bytes]:
    out = []
    for row in d.get("data") or []:
        if not isinstance(row, dict):
            continue
        b = row.get("b64_json") or row.get("url") or ""
        try:
            if str(b).startswith("http"):
                from engines.forge.design import _get_bytes
                data = next((got for _ in range(3) if (got := _get_bytes(b, 120))), b"")      # it is paid for: not lost to one slow answer
            else:
                data = base64.b64decode(str(b).split(",", 1)[-1])
        except ValueError:
            data = b""
        if data and _kind(data):
            out.append(data)
    return out


_NO_SUCH = re.compile(r"(?i)model_not_|(?:invalid|unknown|unsupported|no such) model|model\b.{0,90}(?:does not exist|"
                      r"not (?:exist|found|available|enabled|supported|allowed)|no access)|not have access to (?:the )?model")


def _message(d: dict) -> str:
    e = d.get("error")
    m = e.get("message") if isinstance(e, dict) else e or d.get("message") or d.get("detail")
    return " ".join(str(m or "").split())


def _missing(st: int, d: dict) -> bool:
    """The account cannot use this image model (or the service makes no pictures at all)."""
    code = str((d.get("error") or {}).get("code") or "") if isinstance(d.get("error"), dict) else ""
    return st in (404, 405) or st in (400, 403) and bool(_NO_SUCH.search(f"{code} {_message(d)}"))


def _why_key(st: int, d: dict) -> str:
    """The sentence for the person that goes with _why."""
    own = _own_limit(st, d)
    if own:
        return "pic.limit_" + own
    low = (_message(d) + " " + json.dumps(d.get("error") or "")).lower()
    if _RULES.search(low):
        return "pic.no_rules"
    if st in (401, 402) or _CREDIT.search(low):
        return "pic.no_account"
    return "pic.no_busy" if st == 429 else "pic.no_answer" if st == 0 else "pic.no_service"


_RULES = re.compile(r"safety|moderation|content.?policy|content filter")
_CREDIT = re.compile(r"insufficient_quota|out of credit|budget.{0,20}exceed|billing")
MONTH_USED = "This month's allowance for this image model is used. It can make pictures again next month."


def _own_limit(st: int, d: dict) -> str:
    from meshpool_harness.core import own_limits as OL
    return OL.kind(f"HTTP {st}: {_message(d)}")


def _why(st: int, d: dict, base: str) -> str:
    """One plain sentence for a call that failed: no codes, no JSON."""
    from urllib.parse import urlparse

    from meshpool_harness.core import errtext as ET
    from meshpool_harness.core import own_limits as OL
    own = _own_limit(st, d)
    if own:
        return MONTH_USED if own == "model" else OL.WORDS[own]
    said, host = _message(d), urlparse(base).hostname or ""
    low = (said + " " + json.dumps(d.get("error") or "")).lower()
    if _RULES.search(low):
        return ("The image service did not make this picture: its safety rules do not allow this request. Tell the "
                "user, and offer a version that leaves out what was refused.")
    if st == 402 or _CREDIT.search(low):
        return ET.out_of_credit(host).replace(", then press Try again", ", then ask again")
    if st == 429:
        return "The image service is busy or this account's limit for pictures was reached. Try again in a minute."
    if st == 401:
        return ET.key_rejected(host)
    if st == 0:
        return "The image service did not answer. Check the internet connection and try again."
    if st == 200:
        return "The image service answered without a picture. Try again."
    if st == 413:
        return "The picture is too large for the image service. Make it smaller and try again."
    if 400 <= st < 500 and said and not re.search(r"[{}<>]|https?:", said):
        return "The image service did not accept this request. It said: " + said[:240]
    return "The image service had a problem, so this did not work. Try again in a minute."


def _batch(agent, job: dict, left: int) -> tuple[list[bytes], str]:
    """One successful call's pictures, or ([], the plain reason), with job["why"] its sentence for the person. What a model
    does not take (a size, several at once, a clear background) is asked for the way it does, and the next of the account's image models is tried when one cannot."""
    job.setdefault("per", PER_CALL)
    why, clear = NO_MODEL, False
    job["why"] = "pic.no_model"
    while job["models"]:
        model = job["models"][0]
        f = {"model": model, "prompt": job["prompt"], "n": min(left, job["per"])}
        if job["size"]:
            f["size"] = job["size"]
        if job["background"]:
            f["background"] = job["background"]
        st, d, pics = agent._wait(_send, job, f, agent._src())
        if pics:
            return pics, ""
        err = d.get("error")                               # OpenAI names the field beside the message, not in it
        said = f"{_message(d)} {err.get('param') or '' if isinstance(err, dict) else ''}".lower()
        if _missing(st, d):
            if job["src"] and "gpt-image" not in model.lower() and not _NO_SUCH.search(said):
                why = "The image model on this account can make new pictures, but it cannot change an existing one."
        elif st == 400 and job["background"] and re.search(r"background|transparen", said):
            clear = True
        elif st == 400 and job["size"] and re.search(r"\bsize|dimension|resolution|aspect", said):
            near = _nearest(job["size"])
            job["size"] = near if near != job["size"] else ""
            continue
        elif st == 400 and f["n"] > 1 and re.search(r"\bn\b|number of images|one image|n=1", said):
            job["per"] = 1
            continue
        else:
            job["why"] = _why_key(st, d)
            return [], _why(st, d, job["base"])
        job["models"] = job["models"][1:]
    job["why"] = "pic.no_clear" if clear else job["why"]
    return [], ("The image model on this account cannot make a clear background, so nothing was made. Ask the user if a "
                "plain white one will do." if clear else why)


# ------------------------------------------------------------------------------------------------ the files
_LEAD = re.compile(r"(?i)^(?:please\s+)?(?:(?:make|create|draw|generate|design|paint)\s+)?(?:me\s+)?(?:(?:an?|the)\s+)?"
                   r"(?:(?:\w+\s+)?(?:picture|image|photo|illustration|drawing)\s+of\s+)?(?:(?:an?|the)\s+)?"
                   r"(?:(?:ارسم|[أا]نشئ|صمم|اعمل)\s+)?(?:لي\s+)?(?:(?:\d+\s+)?صور[ةه]?\s+)?")


def _stem(job: dict) -> str:
    """A name a person recognises: the one asked for, the changed picture's own, else the first words of the prompt."""
    s = re.sub(r"\.(?:png|jpe?g|webp|gif)$", "", job["name"], flags=re.I)
    if not s and job["src"]:
        s = re.sub(r"(?: edited| معدلة)?(?: \d+)?$", "", Path(job["src"]["name"]).stem)
        s += " معدلة" if re.search(r"[\u0600-\u06ff]", s) else " edited"
    if not s:
        s = _LEAD.sub("", re.split(r"[\n.;:,]", job["prompt"], maxsplit=1)[0]) or job["prompt"]
    s = " ".join(re.sub(r"[^\w\s-]", " ", s).split())
    s = s[:48].rsplit(" ", 1)[0] if len(s) > 48 and " " in s[:48] else s[:48]
    return "picture" if not s.strip("-_ ") or T.reserved_name(s) else s


def _save(root: Path, stem: str, data: bytes) -> Path:
    ext = {"jpeg": "jpg", "webp": "webp", "gif": "gif"}.get(_kind(data), "png")
    for i in range(1, 10000):
        p = root / (f"{stem}.{ext}" if i == 1 else f"{stem} {i}.{ext}")
        try:
            with p.open("xb") as f:                         # never over a file that is there
                f.write(data)
            return p
        except FileExistsError:
            continue
        except OSError:
            if p.is_file() and p.stat().st_size < len(data):
                p.unlink(missing_ok=True)                  # half a picture, on a full disk
            raise
    raise OSError("no free name")


def _keep(stem: str, data: bytes) -> Path:
    """A picture that is paid for and that the chat's folder does not take (it was there a moment ago): in meshpool's own
    folder, else in the computer's folder for temporary files."""
    from meshpool_harness import config as C
    for root in (C.home() / "pictures", Path(tempfile.gettempdir()) / "meshpool pictures"):
        try:
            root.mkdir(parents=True, exist_ok=True)
            return _save(root, stem, data)
        except OSError as e:
            why = e
    raise NoPicture(f"The picture was made and could not be saved anywhere: {why.strerror or 'it did not work'}. Tell the user.",
                    "pic.not_saved")


def run(agent, job: dict) -> str:
    """Make the pictures and say what was saved. Those made before a failure are kept and said."""
    from PIL import Image
    c, root = _count(agent), Path(agent.ws.root)
    if job.get("have"):
        return ("Already made for this message: " + ", ".join(p.name for p in job["have"]) + ". The very same call makes and "
                "costs nothing more. The user sees it in the chat. If they asked for more pictures, call again with another "
                "prompt or with `n`; if not, answer in one short sentence.")
    made, why, stem = [], "", _stem(job)
    ask = {"prompt": job["prompt"], **{k: job[k] for k in ("size", "background") if job[k]},
           **({"from": job["src"]["name"]} if job["src"] else {})}
    t_end = time.time() + 3 * TIMEOUT_S
    while len(made) < job["n"] and not why:
        if job["n"] > 1:
            agent._status(f"Making picture {len(made) + 1} of {job['n']}")
        pics, why = _batch(agent, job, job["n"] - len(made))
        for data in pics[:job["n"] - len(made)]:
            try:
                p = _save(root, stem, data)
            except OSError:
                c["why"] = ("pic.not_saved", {})
                p = _keep(stem, data)
                c.setdefault("kept", []).append(p)
            made.append((p, data))
            c["made"] += 1
            c["sent"].setdefault(job["same"], []).append(p)
            agent.__dict__.setdefault("_made_pictures", {})[str(p.resolve())] = ask
        if not why and time.time() > t_end:
            why = "The image service is very slow now, so the rest were left out. Try again later."
    if not made:
        c["why"] = (job["why"], {})
        raise ToolError(why)
    lines, filled = [], False
    for p, data in made:
        with Image.open(io.BytesIO(data)) as im:
            lines.append(f"Saved {p.name if p.parent == root else p} ({im.width}x{im.height})")
            filled |= bool(job["background"]) and im.convert("RGBA").getextrema()[3][0] == 255
    if filled:
        lines.append("The image model did not give a clear background. Tell the user so.")
    if any(p.parent != root for p, _ in made):
        lines.append("This chat's folder could not be written to, so that is where they were saved. Tell the user so.")
    if len(made) < job["n"]:
        lines.append(f"Only {len(made)} of {job['n']} were made. {why} Tell the user how many there are.")
    if job["want"] > MOST:
        lines.append(f"{MOST} is the most for one message, not {job['want']}. Tell the user so.")
    lines.append("The user already sees every picture in the chat, with Download, Edit and Try again under it. Answer in "
                 "one short sentence; do not show, link or describe the pictures again.")
    return "\n".join(lines)


def mark(files: list, agent) -> None:
    """Rows of the turn's "files" event that are pictures made here get "image": what Try again asks for."""
    made = getattr(agent, "_made_pictures", None) or {}
    for f in files if made else []:
        ask = made.get(str(f.get("abs") or ""))
        if ask:
            f["image"] = ask
