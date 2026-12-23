"""The words a chat is named from: what the person asked, with its links kept short, and when a file's name is better.

- short_links(text): a link reads as its site ("https://acme.com/brand/logo.svg?token=x" -> "acme.com"), so the sentence
  around it stays whole and nothing private in the link shows in a title.
- ask_lines(text): the message's lines, links shortened, with a line that is only a link joined to the request it goes
  with ("acme.com: Summarise this page").
- names_something(name), says_more(name, ask): a file name names a chat only when it has two real words and says more
  than the ask. "d", "index", "output", "deck" and "final v2" never do.

Plain rules, no model call.
"""
from __future__ import annotations

import re
import unicodedata

GREETING = re.compile(r"^(?:hi|hello|hey|hiya|howdy|hallo|hej|hola|greetings|good\s+(?:morning|afternoon|evening|day))"
                      r"(?:\s+(?:there|all|team|everyone|again)|\s+(?-i:[A-Z])[\w-]*(?=\s*[,!.]))?\s*[,.!?:;-]*\s*", re.I)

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


# -------------------------------------------------------------------------------------------------------- file names
# Names a tool or a person gives a file that says nothing about what is in it.
_SCRATCH = frozenset("""index main output out untitled readme final finished version ver draft new old copy latest updated
edited fixed test tmp temp file files document documents doc docs data result download attachment sample example
default""".split())
# What a file is, not what it is about: "deck" is a real word in "Client deck", and never one that says more than the ask.
_KINDS = frozenset("""deck decks presentation presentations slide slides slideshow powerpoint pptx ppt memo report reports
workbook spreadsheet sheet sheets excel xlsx tracker page pages website site webpage web app apps tool pdf html csv word
docx notes note md summary table tables chart charts model letter email brief version option part""".split())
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
من في على عن الى إلى مع هذا هذه ذلك تلك و او أو ثم ان أن لا نعم حسنا طيب شكرا فضلك لي لنا هل ما ماذا كيف اعمل أعمل اعملي
اكتب أكتب انشئ أنشئ جهز ابدأ ابدا استمر تابع كمل عدل اصلح أصلح ملف عرض تقديمي تقرير مذكرة جدول صفحة موقع""".split())
_UUID = re.compile(r"[0-9a-f]{8}([-_ ]?[0-9a-f]{4}){3}[-_ ]?[0-9a-f]{12}|\b(?=[a-f]*\d)[0-9a-f]{12,}\b", re.I)
_PERIOD = re.compile(r"(?:q[1-4]|h[12]|fy\d{2,4})", re.I)
_NO_SPACES = re.compile(r"[\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def _words(text: str) -> list[str]:
    """The words of a name or an ask in lower case: letters only, two or more, or a period such as Q3. Numbers, dates,
    version marks and ids are not words. Chinese and Japanese have no spaces, so each pair of characters counts."""
    t = _UUID.sub(" ", unicodedata.normalize("NFC", str(text or "")))
    t = "".join(c for c in t if not unicodedata.category(c).startswith("M"))              # Arabic vowel marks split a word
    out = []
    for w in re.findall(r"[^\W_]+", re.sub(r"(?<=[a-z]{2})(?=[A-Z])", " ", t)):
        if _NO_SPACES.search(w):
            out += [w[i:i + 2] for i in range(max(1, len(w) - 1))]
        elif _PERIOD.fullmatch(w) or (len(w) > 1 and w.isalpha()):
            out.append(w.lower())
    return out


def _subject(text: str) -> set[str]:
    """What a name or an ask is about: its words without grammar, the kind of file and scratch names."""
    return {re.sub(r"(?<=[a-z]{3})s$", "", w) for w in _words(text) if w not in _PLAIN | _KINDS | _SCRATCH}


def about_something(text: str) -> bool:
    """The words name a subject, not only a kind of file or a scratch name."""
    return bool(_subject(text))


def names_something(name: str) -> bool:
    """A file name with at least two real words, one of them about its subject."""
    return len([w for w in _words(name) if w not in _SCRATCH | _PLAIN]) >= 2 and bool(_subject(name))


def says_more(name: str, ask: str) -> bool:
    """The name says more than the ask: always over an ask with no subject ("Go ahead", "Make me a deck"), else only
    with more to say and something new in it."""
    n, a = _subject(name), _subject(ask)
    return bool(n) and (not a or (bool(n - a) and len(n) > len(a)))
