"""The words a chat is named from: what the person asked, with its links kept short, and when a file's name is better.

- short_links(text): a link reads as its site ("https://acme.com/brand/logo.svg?token=x" -> "acme.com"), so the sentence
  around it stays whole and nothing private in the link shows in a title.
- ask_lines(text): the message's lines, links shortened, with a line that is only a link joined to the request it goes
  with ("acme.com: Summarise this page").
- panel_ask(text), request_text(text): what the person typed, whole, without the block the Office panel puts first, the
  notes and file list meshpool adds, and a sentence that only hands over the attached file.
- names_something(name), says_more(name, ask, shown): a file name names a chat only when it has two real words and says
  what the ask says and more. "d", "index", "output", "deck" and "final v2" never do, and "User guide" never names the
  chat that asked for a calculator.
- first_request(messages): the message a chat is named from: the first one that is more than a hello ("hi", "can you
  help me?").
- files_for(paths, ask): the files that can name the chat when the ask names only a kind of thing: a deck for "Make me a
  PowerPoint", the pages for "Build me a website", never the privacy policy beside index.html.

Plain rules, no model call.
"""
from __future__ import annotations

import re
import unicodedata

# Hello in French, German, Spanish and Arabic. It counts only before a pause, at the end of the line or before the words a request begins with:
# "Bonjour tristesse", "Hallo Welt poster" and "أهلا بكم لوحة ترحيب" are subjects.
_HELLO = (r"(?:bonjour|bonsoir|salut|coucou|hallo|moin(?:\s+moin)?|servus|gr(?:ü|ue)(?:ß|ss)\s+gott|guten?\s+(?:tag|morgen|abend)|hej|hola"
          r"|buen(?:os\s+d[ií]as|as\s+(?:tardes|noches)|as|\s+d[ií]a)|(?:ال)?سلام\s+عليكم(?:\s+ورحم[ةه]\s+الله(?:\s+(?:تعالى\s+)?وبركاته)?)?|(?:صباح|مساء)\s+(?:ال)?(?:خير|نور)"
          r"|مرحب(?:ا\u064b?|\u064bا)|[أا]?هل(?:ا\u064b?|\u064bا)(?:\s+(?:وسهل(?:ا\u064b?|\u064bا)|بكم?))?)")
_HELLO_TO = (r"(?:\s+(?:[àa]\s+tou(?:te)?s|tout\s+le\s+monde|madame|monsieur|mesdames|messieurs|zusammen|allerseits|a\s+todos|equipo|جميعا\u064b?|يا\s+\w+|(?-i:[A-ZÀ-Þ])[\w-]*)){0,3}")
_HOW_ARE_YOU = (r"(?:(?:comment\s+)?ça\s+va|comment\s+(?:allez-vous|vas-tu)|wie\s+geht(?:['’]s|\s+es\s+(?:ihnen|dir|euch))|(?:qué|que)\s+tal|c[óo]mo\s+est[áa](?:s|n)?|كيف\s+(?:ال)?حال(?:ك|كم)?)")
_PAUSE = (r"\s*(?:(?:[,!?،؛؟…]|[.:;–-](?=[\s.]|$))+\s*[¿¡]*|$|(?=\s(?:" + _HOW_ARE_YOU + r"|je|j['’]|peux|pou[vr]|merci|ich|wir|kann|können|bitte|necesito|quiero|quisiera|puede|por\s+favor|هل|ممكن|محتاج|عايز|عاوز|[أا]ريد|[أا]حتاج|من\s+فضلك|لو\s+سمحت)))")
GREETING = re.compile(r"^(?:(?:hi|hello|hey|hiya|howdy|greetings|good\s+(?:morning|afternoon|evening|day))(?![\w-])"
                      r"(?:\s+(?:there|all|team|everyone|again|zusammen)|\s+(?-i:[A-Z])[\w-]*(?=\s*[,!.]))?\s*[,.!?:;-]*\s*"
                      rf"|{_HELLO}(?!\w){_HELLO_TO}{_PAUSE}(?:\s*(?:{_HELLO}|{_HOW_ARE_YOU})(?!\w){_HELLO_TO}{_PAUSE})*)\s*", re.I)

# ------------------------------------------------------------------------------------------------------------- links
_MD_LINK = re.compile(r"!?\[([^\[\]\n]{1,300})\]\(\s*<?(?:[a-z][a-z0-9+.-]{1,15}://|www\.)[^\s()]*(?:\([^\s()]*\)[^\s()]*)*>?"
                      r"(?:\s+\"[^\"\n]{0,200}\")?\s*\)", re.I)
# A link ends at a space, a quote or angle bracket, Arabic punctuation, or Chinese and Japanese text, which follow a link
# with no space between.
_LINK = re.compile(r"<?(?<![A-Za-z0-9_.@/-])(?:([a-z][a-z0-9+.-]{1,15})://|(?=www\.\w))([^\s<>\"“”«»`،؛؟\u3000-\u30ff\u3400-\u9fff\uff00-\uffef]+)>?", re.I)
_PAIRS = {")": "(", "]": "[", "}": "{"}


def _site(m: re.Match) -> str:
    """The site a link points to, and the bracket or full stop after it that is not part of the link."""
    rest, tail = m.group(2), ""
    while rest and (rest[-1] in ".,;:!?'*_’" or rest[-1] in _PAIRS and rest.count(_PAIRS[rest[-1]]) < rest.count(rest[-1])):
        rest, tail = rest[:-1], rest[-1] + tail
    if (m.group(1) or "").lower() == "file":
        return rest + tail                                             # a path: it is shown as its file name
    host = re.split(r"[/?#\\]", rest, maxsplit=1)[0].rsplit("@", 1)[-1]  # never the name and password before the @
    host = re.sub(r"^www\.(?=[^.]+\.)", "", host.lower())
    return host + tail


def short_links(text: str) -> str:
    """Each link in text as its site's name; a markdown link as its words."""
    return _LINK.sub(_site, _MD_LINK.sub(r"\1", text))


_BARE = r"(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?|localhost(?::\d+)?"
_ONLY_SITES = re.compile(rf"\s*(?:{_BARE})(?:[\s,]+(?:{_BARE}))*\s*", re.I)


def only_links(text: str) -> bool:
    """The text is one or more links (or site names) and no request."""
    return bool(_ONLY_SITES.fullmatch(text)) or bool(
        _LINK.search(text) and not re.search(r"[^\W_]", _LINK.sub(" ", re.sub(r"^\s*\d+[.)]\s", "", text))))


def ask_lines(text: str) -> list[str]:
    """The message's first lines that are not empty, links shortened. A link on a line of its own joins the request
    after it, or, when the request came first, the line before it."""
    out: list[str] = []
    held: list[str] = []

    def join():
        if out and not (GREETING.match(out[-1]) and GREETING.match(out[-1]).end() == len(out[-1])):
            out[-1] += (" " if out[-1][-1] in ":,.!?-" else ": ") + ", ".join(held)
            held.clear()

    own = str(text or "")[:20000].split("\n\n\u200b")[0].replace("\u200b", "")      # never the notes meshpool adds
    for ln in own.splitlines()[:40]:
        ln = ln.strip()[:2000]
        if not ln or held and ln.startswith("Attached files (in "):
            continue
        short = short_links(ln).strip()
        if _LINK.search(ln) and only_links(ln):
            held.append(re.sub(r"^\d+[.)]\s+", "", short).strip(" .,;:!?-*•()[]\"'"))
            continue
        if held:
            join()
        if held:
            short = ", ".join(held) + ": " + short
            held.clear()
        if short:
            out.append(short)
    if held:
        join()
    return out + ([", ".join(held)] if held else [])


# ---------------------------------------------------------------------------------------------------- the whole ask
_PANEL = re.compile(r"\s*\[I am in ([A-Za-z]+), using the meshpool panel\.[^\]]*\]\s*")
_PANEL_AT = re.compile(r"(?:The active cell is|Nothing is selected|Selected |Selection )")
# "This is the Northfield bench." over an attached file: it says what the file is and asks for nothing. A sentence that
# goes on ("..., make a deck of it", "... and compare them") may hold the request, so it is kept.
_HANDS_OVER = re.compile(r"(?:(?:this|these|here|attached)\s+(?:is|are)|(?:here|this)['’]s|هذا|هذه|هذي|إليك|اليك|مرفق)\s"
                         r"(?![^\n]*(?:[,;:،؛]|\band\b|\bplease\b))[^\n]*", re.I)


def _without(text: str, start: int, end: str) -> str:
    """text without the block that starts at `start` and ends with `end`; as it is when there is no such block."""
    stop = text.find(end, start) if start >= 0 else -1
    return text if stop < 0 else text[:start] + text[stop + len(end):].lstrip()


def panel_ask(text: str) -> tuple[str, str]:
    """(the Office app, what the person typed) for the first message of an Office panel chat (office/taskpane.js
    buildMessage), without the panel's own block, the selection and the document's outline. ("", text) for any other
    message."""
    text = str(text or "")
    m = _PANEL.match(text)
    if not m:
        return "", text
    rest = text[m.end():]
    at = re.search(r"(?m)^[^\n]*:\n<selection>", rest)
    rest = _without(rest, at.start() if at else -1, "</selection>")
    rest = _without(rest, rest.find("<doc_context>"), "</doc_context>")
    paras = [x.strip() for x in re.split(r"\n\s*\n", rest) if x.strip()]
    if len(paras) > 1 and "\n" not in paras[0] and _PANEL_AT.match(paras[0]):
        paras = paras[1:]                                              # the context line when there was no selection text
    return m.group(1), "\n\n".join(paras)


def request_text(text: str, attached: bool | None = None) -> str:
    """All of what the person asked for, links shortened, for says_more: the title shows only the first sentence, and the
    subject often comes after it ("Make a deck, a memo and an Excel tracker for the Lisbon launch"). attached: the
    message came with files (None: read it from the text)."""
    lines = ask_lines(panel_ask(text)[1])
    own = [ln for ln in lines if not ln.startswith("Attached files (in ")]
    if attached if attached is not None else len(own) < len(lines):
        own = [s for ln in own for s in re.split(r"(?<=[.!?؟…])\s+", ln) if not _HANDS_OVER.fullmatch(s)]
    return "\n".join(own)


# -------------------------------------------------------------------------------------------------------- file names
# Names a tool or a person gives a file that says nothing about what is in it.
_SCRATCH = frozenset("""index main output out untitled readme final finished version ver draft new old copy latest updated
edited fixed test tmp temp file files document documents doc docs data result download attachment sample example
default""".split())
# What a file is, not what it is about: "deck" is a real word in "Client deck", and never one that says more than the ask.
_KINDS = frozenset("""deck decks presentation presentations slide slides slideshow powerpoint pptx ppt memo report reports
workbook spreadsheet sheet sheets excel xlsx tracker page pages website site webpage web app apps tool pdf html csv word
docx notes note md summary table tables chart charts model financial letter email brief version option part dashboard dashboards""".split())
# Words that carry no subject: grammar, courtesy, and what the person wants done with it.
_PLAIN = frozenset("""a an the this that these those it its he she they them his her their we us our i me my mine you your
yours is are was were be been am do does did done can could would should will shall may might must have has had of on in at
to for from by with without and or but so if then than as into onto over under about up down out off all any some every
each both one two three first second next last same other another more most less very just only also too not no yes ok okay
sure please pls thanks thank hi hello hey dear go ahead continue carry start proceed keep try again now here there today
what which who whom whose when where why how make made making create build write draft prepare produce generate give get
let lets want need like help show tell put take turn use using add change update edit fix improve redo do finish send save
open read look see check review work working thing things stuff something everything anything well good great nice better
quick simple little summarise summarize explain translate analyse analyze compare find search download upload
convert extract http https www com org net io
من في على عن الى مع هذا هذه ذلك تلك او ثم ان لا نعم حسنا طيب شكرا فضلك تفضل لي لنا هل ما ماذا كيف الان اعمل اعملي اكتب
انشئ جهز ابدا استمر تابع كمل عدل اصلح نفذ حول لخص ترجم حلل افتح استخدم""".split())
_KINDS_AR = frozenset("""ملف ملفا ملفات عرض عرضا عروض تقديمي تقديميا تقرير تقريرا مذكره جدول جدولا صفحه موقع موقعا تطبيق تطبيقا
شرائح بوربوينت بريزنتيشن اكسل وورد""".split())
# Words that name no subject in an ask but can in a file name ("Launch plan"): what the person handed over, the job in
# general, how good it must be and who reads it. "Execute the plan", "Make slides from the attached file for my client".
_HANDED = frozenset("""attached attachment attachments uploaded sent shared provided included enclosed above below task tasks
job plan plans project work step steps instruction instructions request brief spec template outline idea ideas content
contents text info information detail details material materials screenshot image images picture pictures
execute run perform complete follow implement resume retry begin transform combine merge put together based according
proceed approve approved confirm confirmed discussed agreed mentioned described asked requested needed wanted started say
says said before after again same per via through instead back
professional beautiful polished clean modern elegant short long full detailed proper perfect excellent amazing nicer simpler
fine right correct cool ready possible asap don doesn didn ll ve re im
client clients board boss team investor investors meeting english arabic talked spoke style fill filled
tomorrow tonight week monday tuesday wednesday thursday friday saturday sunday
مهمه عمل مرفق مرفقه مرفقات خطه تعليمات مشروع نص محتوى محتوي عميل فريق مجلس اداره عربي عربيه انجليزي انجليزيه كامل جميل
احترافي نهائي نهائيه شغل ده دي دا عايز عاوز عايزه بتاع""".split())
# All of a message that only says hello or asks whether meshpool can help, with an optional name before it.
_OPENS = frozenset("""hi hello hey hiya howdy hallo hej hola greetings good morning afternoon evening day there all everyone
team meshpool how are you is it going doing today can could would will you please help me us with something some i we need
have want to ask a an quick question questions your
مرحبا مرحبتين اهلا وسهلا هلا سلام عليكم صباح مساء خير نور كيف حالك هل يمكنك ممكن تقدر مساعدتي مساعده تساعدني ساعدني من فضلك لدي عندي
سوال احتاج اريد في شيء لو سمحت""".split())
_NAMES_SELF = re.compile(r"(?:my name is|i(?: a|['’])m|this is|انا|أنا|اسمي)\s+(?-i:[A-Z\u0600-\u06ff])[\w-]*"
                         r"(?:\s+(?:from|at|من)\s+(?:the\s+)?\w+)?[\s,.!-]*", re.I)
_UUID = re.compile(r"[0-9a-f]{8}([-_ ]?[0-9a-f]{4}){3}[-_ ]?[0-9a-f]{12}|\b(?=[a-f]*\d)[0-9a-f]{12,}\b", re.I)
_PERIOD = re.compile(r"(?:q[1-4]|h[12]|fy\d{2,4})", re.I)
_AR_LETTERS = str.maketrans("أإآٱةؤ", "ااااهو")
_AR_THE = re.compile(r"^[وف]?(?:ال|لل|بال|كال)(?=\w{3})")
_NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def _words(text: str) -> list[str]:
    """The words of a name or an ask in lower case: letters only, two or more, or a period such as Q3. Numbers, dates,
    version marks and ids are not words. Chinese and Japanese have no spaces, so each pair of characters counts. Arabic
    words read the same with "the", a joined "and" or another form of alef."""
    t = _UUID.sub(" ", unicodedata.normalize("NFC", str(text or "")))
    t = "".join(c for c in t if not unicodedata.category(c).startswith("M"))              # Arabic vowel marks split a word
    t = re.sub(r"power[ _-]?point", " powerpoint ", t, flags=re.I)                        # one word, not "Power" and "Point"
    out = []
    for w in re.findall(r"[^\W_]+", re.sub(r"(?<=[a-z]{2})(?=[A-Z])", " ", t)):
        if _NO_SPACES.search(w):
            out += [w[i:i + 2] for i in range(max(1, len(w) - 1))]
        elif _PERIOD.fullmatch(w) or (len(w) > 1 and w.isalpha()):
            out.append(_AR_THE.sub("", w.lower().translate(_AR_LETTERS)))
    return out


_NO_SUBJECT = _PLAIN | _KINDS | _KINDS_AR | _SCRATCH


def _subject(text: str, ask: bool = False) -> set[str]:
    """What a name or an ask is about: its words without grammar, the kind of file and scratch names (and, in an ask,
    what the person handed over and how they want it)."""
    skip = _NO_SUBJECT | _HANDED if ask else _NO_SUBJECT
    return {re.sub(r"(?<=[a-z]{3})s$", "", w) for w in _words(text) if w not in skip}


def about_something(text: str) -> bool:
    """The words name a subject, not only a kind of file or a scratch name."""
    return bool(_subject(text))


def about_ask(ask: str) -> bool:
    """The ask names a subject. "Make me a PowerPoint", "Execute the plan" and "Use the attached file" name none."""
    return bool(_subject(ask, True))


def names_something(name: str) -> bool:
    """A file name with at least two real words, one of them about its subject."""
    return len([w for w in _words(name) if w not in _SCRATCH | _PLAIN]) >= 2 and bool(_subject(name))


def clear_ask(ask: str, shown: str) -> bool:
    """The ask names its subject, and so does the title it gives the chat (`shown`: its first sentence, cut short)."""
    return bool(_subject(ask, True)) and bool(_subject(shown, True))


def says_more(name: str, ask: str, shown: str | None = None) -> bool:
    """The name says more about this chat than its title from the ask (`shown`; `ask` is the whole request):
    - an ask with no subject ("Go ahead", "Make me a deck"): any name with one;
    - a title that lost the subject ("Make a deck, a memo and an Excel tracker for…"): a name about that subject;
    - else only a name with every subject word of the ask and one more ("Egypt tea exports 2026" for tea exports). A name
      with other words ("Privacy policy" for a bakery's website) is about one file, not about the chat."""
    n, a = _subject(name), _subject(ask, True)
    if not n or not a:
        return bool(n)
    if not clear_ask(ask, ask if shown is None else shown):
        return len(n & a) >= min(2, len(a))
    return n > a


# ------------------------------------------------------------------------------------ which message, and which files
def _only_opens(text: str) -> bool:
    """The message says hello, says who is writing or asks for help, and says nothing about the work."""
    if "Attached files (in " in text:
        return False
    said = request_text(text)
    g = GREETING.match(said)
    said = _NAMES_SELF.sub(" ", said[g.end():] if g else said)
    return set(_words(said)) <= _OPENS


def first_request(messages: list) -> str:
    """The message a chat is named from: the first that is more than a hello, else the first one."""
    said = [str(m or "") for m in messages]
    return next((m for m in said if not _only_opens(m)), said[0] if said else "")


_PAGES, _SLIDES, _SHEETS, _TEXTS = (".html", ".htm"), (".pptx", ".pdf"), (".xlsx", ".csv"), (".docx", ".pdf", ".md")
_KIND_FILES = {**dict.fromkeys("website webpage web site app apps html tool موقع موقعا تطبيق تطبيقا".split(), _PAGES),
               **dict.fromkeys("deck decks presentation presentations slide slides slideshow powerpoint pptx ppt عرض عرضا عروض "
                               "شرائح بوربوينت بريزنتيشن".split(), _SLIDES),
               **dict.fromkeys("workbook spreadsheet sheet sheets excel xlsx اكسل".split(), _SHEETS),
               **dict.fromkeys("memo report reports letter summary docx word تقرير تقريرا مذكره وورد".split(), _TEXTS),
               **dict.fromkeys(("dashboard", "dashboards"), (*_PAGES, *_SHEETS))}


_MAKES = frozenset("""make making create build write draft prepare produce generate design give need want turn convert
اعمل اعملي اكتب جهز انشئ حول عايز عاوز عايزه اريد احتاج""".split())
_TOPIC = re.compile(r"\b(?:about|on|of|for|regarding|covering|عن|بخصوص|حول)\s+(.+)", re.I | re.S)


def _kinds(ask: str) -> list:
    return [_KIND_FILES.get(w) for w in _words(ask) if w in _KINDS | _KINDS_AR and w not in ("page", "pages", "صفحه")]


def asks_for_a_kind(ask: str) -> bool:
    """The ask is for one kind of document, with one plain word before it and no topic: "Make a pitch deck", "Write an
    executive summary". The deck that was made says what it is about. Not "Make a Tesla deck" (a name) and not "Make a
    deck about tea" (a topic)."""
    s, kinds, topic = _subject(ask, True), set(_kinds(ask)), _TOPIC.search(ask)
    return (len(s) == 1 and len(kinds) == 1 and not kinds & {None, _PAGES} and bool(_MAKES & set(_words(ask)))
            and not (topic and _subject(topic.group(1), True))
            and not any(w[0].isupper() and w.lower().startswith(next(iter(s))) for w in ask.split()[1:]))


def files_for(paths: list, ask: str) -> tuple[list, bool]:
    """(the files whose name can stand for the chat when the ask has no subject, whether the name must hold for all of
    them). An ask that names a kind of thing is about the files of that kind; a website or an app is all its pages. Beside
    an index.html, notes, data and other pages are parts of the site, whatever was asked."""
    kinds = _kinds(ask)
    want = {e for k in kinds if k for e in k} if all(kinds) else set()
    mine = [p for p in paths if str(p).lower().endswith(tuple(want))] if want else []
    if want == set(_PAGES) or asks_for_a_kind(ask):
        return mine, want == set(_PAGES)
    if mine:
        return mine, any(str(p).lower().endswith(_PAGES) for p in mine)
    if any(re.search(r"(?:^|[/\\])index\.html?$", str(p), re.I) for p in paths):
        return [p for p in paths if not str(p).lower().endswith((*_PAGES, ".md", ".csv"))], False
    return list(paths), False
