"""The reply text the user sees, made plain: no em dashes.

Release report, Nov 2026: the replies were full of em dashes ("TAM — `USD 12.3 bn`: all bank credit ...",
"Understood — and you're right"). The user's style rules (and meshpool's own) say no em dashes, and a prompt rule alone
did not hold. The final text of a reply goes through dashless() before it is shown or saved as the answer: each em dash
becomes the sentence punctuation it stands for. Code blocks and inline code are never touched.

    "TAM — USD 12.3 bn: all bank credit"           -> "TAM: USD 12.3 bn: all bank credit"   (a label before it)
    "Understood — and you're right"                -> "Understood, and you're right"
    "the rate — about EGP 55 — is current"         -> "the rate, about EGP 55, is current"   (a pair)
    "It is done — The file is saved."              -> "It is done. The file is saved."
    "5—6%"                                         -> "5-6%"
"""
from __future__ import annotations

import re

DASH = "—"
_FENCE = re.compile(r"(^[ \t]*(?:```|~~~)[^\n]*\n.*?(?:^[ \t]*(?:```|~~~)[ \t]*$|\Z))", re.S | re.M)
_INLINE = re.compile(r"(`+)[^`\n]*?\1")
# a short label at the start of a list item ("- **TAM** — USD 12.3 bn", "1. SOM — `USD 84 mn`"), or a bold label
# anywhere at a line's start: the dash reads as a colon
_LABEL = re.compile(r"^(?P<lead>[ \t]*(?:(?:[-*+]|\d{1,2}[.)])[ \t]+)?)(?P<label>[^\n.:;!?]{1,40}?)[ \t]*" + DASH + r"[ \t]*",
                    re.M)


def has_dash(text: str) -> bool:
    return DASH in str(text or "")


def _plain(seg: str) -> str:
    """One stretch of prose (no code): its em dashes in words."""
    if DASH not in seg:
        return seg
    seg = re.sub(r"(?<=\d)\s*" + DASH + r"\s*(?=\d)", "-", seg)                 # 5—6 -> 5-6

    def label(m):
        lab = m.group("label")
        words = lab.split()
        listed = bool(m.group("lead").strip()) or lab.strip().startswith(("**", "__"))
        value = re.match(r"\s*(?:`|\*\*|[$\u20ac\u00a3]|\d|USD|EGP|EUR|GBP)", seg[m.end():m.end() + 6])
        if 0 < len(words) <= 5 and not re.search(r"[,(]", lab) and (listed or value):
            return f"{m.group('lead')}{lab.rstrip()}: "
        return m.group(0)
    seg = _LABEL.sub(label, seg)
    # a pair around a short aside in one sentence: ", aside, "
    seg = re.sub(r"[ \t]*" + DASH + r"[ \t]*([^" + DASH + r"\n.!?]{1,80}?)[ \t]*" + DASH + r"[ \t]*(?=[a-z0-9(\"'`*])",
                 lambda m: f", {m.group(1).strip()}, ", seg)
    # at the end of a line: the sentence ends there
    seg = re.sub(r"[ \t]*" + DASH + r"[ \t]*(?=\n|$)", ".", seg)
    # before a new sentence (a capital that starts a clause, not a name in the middle of one): a full stop
    seg = re.sub(r"(?<=[\w)\]\"'`*%])[ \t]*" + DASH + r"[ \t]*(?=(?:I|It|This|That|The|These|Those|There|We|You|"
                 r"They|He|She|My|Our|Your|Their|Its|Now|Then|So|But|And|Or|If|When|Each|Every|No|Not|One|Two|Three|"
                 r"Both|All|Some|Most|Here|What|Why|How)\b)", ". ", seg)
    # anything left reads as a comma
    seg = re.sub(r"[ \t]*" + DASH + r"[ \t]*", ", ", seg)
    seg = re.sub(r",\s*,", ",", seg)
    seg = re.sub(r",\s*([.:;!?])", r"\1", seg)
    seg = re.sub(r"(^|\n)([ \t]*), ", r"\1\2", seg)                              # never a line that starts ", "
    seg = re.sub(r"\.\.(?!\.)", ".", seg)
    return seg


def _prose(text: str) -> str:
    """The text with its inline code spans kept as they are."""
    out, at = [], 0
    for m in _INLINE.finditer(text):
        out.append(_plain(text[at:m.start()]))
        out.append(m.group(0))
        at = m.end()
    out.append(_plain(text[at:]))
    return "".join(out)


def dashless(text: str) -> str:
    """The reply with each em dash outside code turned into the punctuation it stands for."""
    t = str(text or "")
    if DASH not in t:
        return t
    out, at = [], 0
    for m in _FENCE.finditer(t):
        out.append(_prose(t[at:m.start()]))
        out.append(m.group(0))
        at = m.end()
    out.append(_prose(t[at:]))
    return "".join(out)


class DeltaDashes:
    """The same for a reply that streams in pieces (the terminal prints each piece as it comes): an em dash outside a
    code block becomes a comma, or a colon after a short label that starts a list item. A space at the end of a piece
    is held back until the next piece shows whether a dash follows it."""

    def __init__(self):
        self.fence = False
        self.line = ""
        self.held = ""

    def feed(self, piece: str) -> str:
        out = [self.held]
        self.held = ""
        for ch in str(piece or ""):
            if ch == "\n":
                if self.line.lstrip().startswith(("```", "~~~")):
                    self.fence = not self.fence
                self.line = ""
                out.append(ch)
                continue
            if ch == DASH and not self.fence and self.line.count("`") % 2 == 0:
                head = self.line.strip()
                item = re.match(r"(?:[-*+]|\d{1,2}[.)])\s+(.*)$", head)
                lab = item.group(1) if item else ""
                rep = ":" if lab and len(lab.split()) <= 5 and not re.search(r"[,.:;]", lab) else ","
                while out and out[-1] in (" ", "\t", ""):
                    out.pop()
                if self.line.endswith((" ", "\t")):
                    self.line = self.line.rstrip()
                out.append(rep)
                self.line += rep
                continue
            self.line += ch
            out.append(ch)
        text = "".join(out)
        if text.endswith(" ") and not self.fence:
            self.held, text = " ", text[:-1]
        return text

    def flush(self) -> str:
        h, self.held = self.held, ""
        return h


# ------------------------------------------------------------------ the reply's language
# Phase 3 (a real run, DeepSeek V4.1 Flash, Nov 2026): the user wrote in English ("I don't want any gray text ever,
# and make the funnel look better") and the final reply came back in Chinese. A system prompt line asks for the user's
# language; this check is the guard behind it. It is a character count, no model call: the user's messages are mostly
# in one script (Latin, Chinese or Japanese, Korean, Cyrillic, Arabic ...), the reply is mostly in another, and the
# user did not ask for that language. Code, links and paths are not counted; one CJK character counts as a short word.
_SCRIPTS = (
    ("latin", re.compile(r"[A-Za-zÀ-ɏ]")),
    ("han", re.compile(r"[㐀-䶿一-鿿豈-﫿]")),
    ("kana", re.compile(r"[぀-ヿㇰ-ㇿ]")),
    ("hangul", re.compile(r"[ᄀ-ᇿ㄰-㆏가-힯]")),
    ("cyrillic", re.compile(r"[Ѐ-ӿ]")),
    ("arabic", re.compile(r"[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")),
    ("hebrew", re.compile(r"[֐-׿]")),
    ("greek", re.compile(r"[Ͱ-Ͽ]")),
    ("devanagari", re.compile(r"[ऀ-ॿ]")),
    ("thai", re.compile(r"[฀-๿]")),
)
_WIDE = {"han": 3, "kana": 3, "hangul": 3}           # one character carries about a short word
_NOISE = re.compile(r"https?://\S+|www\.\S+|\S*[/\\]\S*|\S+\.(?:pptx|xlsx|docx|pdf|csv|md|txt|json|png|py|js|html)\b|"
                    r"[\w.+-]+@[\w-]+\.[\w.]+", re.I)
# the user's own words that ask for the other language (or a translation): then the reply is meant to be in it
_ASKS = {
    "han": r"chinese|mandarin|cantonese|中文|汉语|漢語|普通话|简体|繁體|翻译|翻譯",
    "kana": r"japanese|日本語|にほんご",
    "hangul": r"korean|한국어",
    "cyrillic": r"russian|ukrainian|bulgarian|serbian|kazakh|cyrillic|по-русски|русск",
    "arabic": r"arabic|farsi|persian|urdu|العربية|بالعربي",
    "hebrew": r"hebrew|עברית",
    "greek": r"greek|ελληνικά",
    "devanagari": r"hindi|marathi|nepali|sanskrit|हिन्दी|हिंदी",
    "thai": r"\bthai\b|ภาษาไทย",
    "latin": r"english|french|spanish|german|italian|portuguese|dutch|turkish|indonesian|malay|vietnamese|polish|"
             r"swedish|romanized|pinyin|romaji|英文|英语|英語|영어|по-английски|английск|إنجليزي|بالإنجليزية",
}
_TRANSLATE = re.compile(r"(?i)translat|traduc|übersetz|翻译|翻譯|번역|перевед|перевод|ترجم")
_EN = re.compile(r"(?i)\b(?:the|and|with|this|that|please|make|what|how|you|my|is|are|of|to|for|it|don't|can)\b")
NAMES = {"han": "Chinese", "kana": "Japanese", "hangul": "Korean", "cyrillic": "Cyrillic script",
         "arabic": "Arabic script", "hebrew": "Hebrew", "greek": "Greek", "devanagari": "Devanagari script",
         "thai": "Thai", "latin": "Latin script"}


def _counted(text: str) -> str:
    t = _FENCE.sub(" ", str(text or ""))
    t = _INLINE.sub(" ", t)
    return _NOISE.sub(" ", t)


def scripts(text: str) -> dict:
    """{script: weight} of the prose in text (code, links, paths and e-mail addresses left out). Kana and Han are one
    family ("cjk" reads as Japanese when kana is there)."""
    t = _counted(text)
    out: dict = {}
    for name, rx in _SCRIPTS:
        n = len(rx.findall(t))
        if n:
            out[name] = n * _WIDE.get(name, 1)
    if "kana" in out and "han" in out:                  # Japanese writes Han too: one script for the comparison
        out["kana"] += out.pop("han")
    return out


def _main(w: dict, total_min: float) -> tuple[str, float]:
    total = sum(w.values())
    if total < total_min:
        return "", 0.0
    name = max(w, key=w.get)
    return name, w[name] / total


def language_name(texts, script: str) -> str:
    """The user's language in words: "English" for English prose, else the script's name ("Chinese", "Korean")."""
    if script == "latin":
        joined = " ".join(str(t or "") for t in texts)
        return "English" if len(set(m.lower() for m in _EN.findall(joined))) >= 3 else "the language of their messages"
    return NAMES.get(script, "the language of their messages")


def wrong_language(user_texts, reply: str) -> tuple[str, str] | None:
    """(the user's language, the reply's language) when the reply is mostly in another script than the user's own
    messages, and the user did not ask for that language or a translation; else None. user_texts: the user's messages
    in this chat (newest last). Cheap: a count of character classes."""
    texts = [str(t or "") for t in (user_texts or []) if str(t or "").strip()]
    body = str(reply or "").strip()
    if not texts or not body or body[:1] in "{[":       # a machine answer (JSON) is not prose
        return None
    uw: dict = {}
    for t in texts[-6:]:
        for k, v in scripts(t).items():
            uw[k] = uw.get(k, 0) + v
    us, ushare = _main(uw, 8)
    rw = scripts(body)
    rs, rshare = _main(rw, 24)
    if not us or not rs or us == rs or ushare < 0.7 or rshare < 0.55:
        return None
    if uw.get(rs, 0) / max(1, sum(uw.values())) >= 0.15:   # the user writes some of it too: a mixed chat
        return None
    asked = " ".join(texts)
    if _TRANSLATE.search(asked) or re.search(r"(?i)" + _ASKS.get(rs, r"(?!x)x"), asked):
        return None
    said = language_name([body], rs)
    return language_name(texts, us), (said if said != "the language of their messages" else NAMES.get(rs, rs))


def language_nudge(user_lang: str, reply_lang: str) -> str:
    """The one finish note that asks for the reply again in the user's language."""
    if user_lang == "the language of their messages":
        return (f"[meshpool] Your reply is in {reply_lang}, not in the language the user writes in. Write the same "
                "reply again in the user's language. Keep its content, numbers and file names as they are.")
    return (f"[meshpool] The user writes in {user_lang}, and your reply is in {reply_lang}. Write the same reply "
            f"again in {user_lang}. Keep its content, numbers and file names as they are.")
