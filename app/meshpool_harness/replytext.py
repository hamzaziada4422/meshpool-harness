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


def _plain(seg: str, mid: bool = False) -> str:
    """One stretch of prose (no code): its em dashes in words. mid: the stretch follows inline code on its line, so
    its start is not a line start ("`deck.pptx` — one slide" keeps its comma: the re-run read "`deck.pptx`one slide")."""
    if DASH not in seg:
        return seg
    seg = re.sub(r"(?<=\d)\s*" + DASH + r"\s*(?=\d)", "-", seg)                 # 5—6 -> 5-6
    seg = re.sub(r"(\|[ \t]*[*_]*)" + DASH, r"\1-", seg)                             # it opens a cell of a table: nothing here
    if not mid:                                                                    # ... the first cell, where no bar stands before it
        seg = re.sub(r"(?m)^([ \t]*[*_]*)" + DASH + r"(?=[*_]*[ \t]*\|)", r"\1-", seg)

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
    seg = re.sub(r"(\n)([ \t]*), " if mid else r"(^|\n)([ \t]*), ", r"\1\2", seg)   # never a line that starts ", "
    seg = re.sub(r"\.\.(?!\.)", ".", seg)
    return seg


def _prose(text: str) -> str:
    """The text with its inline code spans kept as they are."""
    out, at = [], 0
    mid = False
    for m in _INLINE.finditer(text):
        out.append(_plain(text[at:m.start()], mid))
        out.append(m.group(0))
        at = m.end()
        mid = True
    out.append(_plain(text[at:], mid))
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
    is held back until the next piece shows whether a dash follows it, and a dash that starts a line until the next letter
    shows whether it is an empty first cell ("— | 5")."""

    def __init__(self):
        self.fence = False
        self.line = ""
        self.held = ""
        self.first = ""

    def feed(self, piece: str) -> str:
        out = [self.held]
        self.held = ""
        for ch in str(piece or ""):
            if self.first:
                if ch in " \t*_":
                    self.first += ch
                    continue
                rest, self.first = self.first[1:], ""
                rest = "-" + rest if ch == "|" else "." if ch == "\n" else rest.lstrip()
                out.append(rest)
                self.line += rest
            if ch == "\n":
                if self.line.lstrip().startswith(("```", "~~~")):
                    self.fence = not self.fence
                self.line = ""
                out.append(ch)
                continue
            if ch == DASH and not self.fence and self.line.count("`") % 2 == 0:
                head = self.line.strip()
                if not head.strip("*_"):
                    self.first = ch
                    continue
                item = re.match(r"(?:[-*+]|\d{1,2}[.)])\s+(.*)$", head)
                lab = item.group(1) if item else ""
                rep = ":" if lab and len(lab.split()) <= 5 and not re.search(r"[,.:;]", lab) else ","
                if head.rstrip("*_ \t").endswith("|"):          # it opens a cell of a table: nothing here
                    out.append("-")
                    self.line += "-"
                    continue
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
        h, self.held = self.held + ("." if self.first else ""), ""
        self.first = ""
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


# letters that words of English take over from French and Spanish: crème brûlée, façade, naïve, jalapeño
_LENT = set("\u00e0\u00e2\u00e7\u00e8\u00e9\u00ea\u00eb\u00ee\u00ef\u00f1\u00f4\u00fb")


def _not_english(t: str) -> bool:
    """Its Latin words have the letters of another language (für, não, więcej), and it has few small words of English: a quotation at
    most. A word with a capital is often a name (Müller, São Paulo) and tells nothing. Without such letters it can't be told: no."""
    words = re.findall(r"[^\W\d_]+", t)
    with_ = [w for w in words if w[0].islower() and re.search(r"[\u00df-\u024f\u1e00-\u1eff]", w)]
    sure = any(c > "\u00de" and c not in _LENT for w in with_ for c in w) or len(set(with_)) > 2
    return sure and len(with_) >= 0.03 * len(words) and 2 * len(with_) > len(_EN.findall(t))


def language_tags(text: str) -> dict:
    """What a Word file says its text is in, for the spelling check: {"w:val": of Latin, Greek and Cyrillic letters,
    "w:eastAsia", "w:bidi"}, each only where the template's own (English, English, Arabic) is wrong: the language of a script that has
    only one, or None where the letters tell that it is another but not which (German, French, Russian, Chinese), so that Word takes
    its own default. In doubt the template's stays: an invoice or a menu in English has hardly a small word of English in it."""
    t = _counted(text)
    n = {name: len(rx.findall(t)) for name, rx in _SCRIPTS}
    out = {}
    if n["greek"] > max(n["latin"], n["cyrillic"]):
        out["w:val"] = "el-GR"
    elif n["cyrillic"] > n["latin"] or _not_english(t):
        out["w:val"] = None
    if n["hangul"] > n["han"] + n["kana"]:
        out["w:eastAsia"] = "ko-KR"
    elif n["han"] + n["kana"]:                          # a Chinese text has a kana sign at most in a name
        out["w:eastAsia"] = "ja-JP" if n["kana"] >= 0.1 * (n["han"] + n["kana"]) else None
    for name, tag in (("hebrew", "he-IL"), ("thai", "th-TH")):
        if n[name] > max(n["arabic"], n["devanagari"]):
            out["w:bidi"] = tag
    return out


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


_CHECK_TALK = re.compile(
    r"(?:(?<=[.!?]) +|(?<=\n)|^)(?:The|My|Its) (?:workbook|deck|document|slide|file|layout|final)? ?check(?:s|er)? (?:passed|ran clean|came back clean)"
    r"[^.!?\n]*\b(?:apart from|except(?: for)?|with|but|bar)\b(?P<rest>(?:[^.!?\n]|\.(?=\w))*)[.!]", re.M)
# "The last check reported: "... No problems found."" and "The deck is saved at the path below." with no path below: nothing to use.
_CHECK_QUOTE = re.compile(
    r"(?:(?<=[.!?]) +|(?<=\n)|^)(?:The|My|Its) (?:(?:last|final|latest|automatic|built-in) )?check(?:s|er)? (?:reported|says?|said|returned|confirmed|found)\b(?:(?!error|problem|issue|warning|fail|\bno\b)[^\n])*?"
    r"\b[Nn]o (?:problems?|issues?|errors?)(?: (?:were )?found)?\b[.!]?[\"”']?[.!]?(?=\s|$)", re.M)
_PATH_BELOW = re.compile(r"(?i)(?:(?<=[.!?]) +|(?<=\n)|^)(?:The|Your) [\w ]{3,30} (?:is|has been|was) saved (?:at|in|to|under) the (?:path|location|link) below[.:]?(?=\s*$)", re.M)
_STYLE_ONLY = re.compile(r"(?i)\b(?:link[- ]colou?rs?|colou?r(?:s|ed)?|fonts?|styl(?:e|ing)|alignment|spacing|margins?|formatting)\b")
_MATTERS = re.compile(r"(?i)\b(?:wrong|errors?|total|figures?|numbers?|formulas?|overlap\w*|cut|missing|broken|empty|not (?:checked|run)|read(?:able)?)\b")


def without_check_talk(text: str) -> str:
    """The reply without a sentence on a check that passed but for a point of style: "The workbook check passed apart from
    one layout warning that the summary's cells aren't in link colour" told a client nothing they can use. A check that
    found something about the figures, or did not run, stays in the reply."""
    def one(m):
        rest = m.group("rest")
        return "" if _STYLE_ONLY.search(rest) and not _MATTERS.search(rest) else m.group(0)
    text = str(text or "")
    for rx in (_CHECK_QUOTE, _PATH_BELOW):
        if rx.search(text) and rx.sub("", text).strip():
            text = re.sub(r"\n{3,}", "\n\n", rx.sub("", text)).strip()
    if "check" not in text:
        return text
    return _CHECK_TALK.sub(one, text).rstrip() if _CHECK_TALK.search(text) else text


def language_asked(message: str) -> str:
    """The language a file asked for in this message is to be in, by the message's script ("Arabic"), or "" when it is
    in Latin letters, mixed, or names another language or a translation."""
    text = str(message or "")
    script, share = _main(scripts(text), 8)
    if not script or script == "latin" or share < 0.7 or _TRANSLATE.search(text) or re.search(r"(?i)" + _ASKS["latin"], text):
        return ""
    return {"arabic": "Arabic", "cyrillic": "the language of the message"}.get(script) or \
        NAMES[script].replace(" script", "")


def language_note(text: str) -> str:
    """The note that goes with a chat's first message when it is not in Latin letters: an Arabic request was answered "I'll build a
    3-slide management deck" and its file got an English name, though the last reply came in Arabic (24 December 2026)."""
    text = re.sub(r"(?m)^Attached files \(.*$", "", str(text or ""))
    us, share = _main(scripts(text), 8)
    if not us or us == "latin" or share < 0.6 or _TRANSLATE.search(text) or re.search(r"(?i)" + _ASKS["latin"], text):
        return ""
    return (f"\n\n\u200b[meshpool] The user writes in {language_name([text], us)}. Every sentence they see is in their language, also the "
            "line before a tool call and the options of a question. A new file gets a short name in their language, passed as save_as, "
            "unless they named it. What goes into a file is in their language too, unless they say otherwise.")


def language_nudge(user_lang: str, reply_lang: str) -> str:
    """The one finish note that asks for the reply again in the user's language."""
    if user_lang == "the language of their messages":
        return (f"[meshpool] Your reply is in {reply_lang}, not in the language the user writes in. Write the same "
                "reply again in the user's language. Keep its content, numbers and file names as they are.")
    return (f"[meshpool] The user writes in {user_lang}, and your reply is in {reply_lang}. Write the same reply "
            f"again in {user_lang}. Keep its content, numbers and file names as they are.")


# ------------------------------------------------------------------ a reply that ends on an offer
# p3 battery (real Work-mode turns, DeepSeek V4.1 Flash): after the turn's one nudge to act instead of offering, replies
# still ended "one line back and I'll do it", "say the word", "When the file tools are back, ask me to ...". The answer
# above such an ending stands on its own; the offer only asks the user for another round. As the turn's last step the
# trailing sentences that only offer more work go from what is shown (the full reply stays in the run's turn.log).
# A question the agent needs answered ("Which brand colours should the deck use, yours or the default navy?") stays,
# and nothing in or after a code block is touched.
_SENT = re.compile(r"(?<=[.!?])\s+(?=\S)")
_CLAUSE = re.compile(r"[,;:]\s+")
_SUBORDINATE = re.compile(r"(?i)^\W*(?:when|whenever|if|once|after|before|until|unless|as soon as|should|while|"
                          r"since you|in case)\b")       # "When the file tools are back, ask me ...": no finding
_KEEP_MIN = 40                       # what is left must say something: at least this many characters of prose


def _needed_question(sent: str) -> bool:
    s = sent.strip()
    # Any question stays: "Shall I retry the commit with signing off?" asks consent the agent needs (Omar, round 4).
    # Offers phrased as questions are handled by the turn's one nudge, which asks the model to act or ask plainly.
    return s.endswith("?")


def _ends_in_code(body: str) -> bool:
    fences = re.findall(r"(?m)^[ \t]*(?:```|~~~)", body)
    if len(fences) % 2:
        return True                                       # an open code block runs to the end
    last = [p for p in re.split(r"\n\s*\n", body) if p.strip()][-1:]
    return bool(last) and bool(re.search(r"(?m)^[ \t]*(?:```|~~~)|^\s*\|", last[0]))


def drop_trailing_offer(text: str, is_offer, most: int = 3) -> tuple[str, str]:
    """(the reply without the sentences at its end that only offer more work, what was dropped). is_offer(sentence)
    returns a regex match for an offer, or None. A sentence that carries a finding before its offer ("They are
    indicative, not audit-grade, tell me if you have better numbers and I will rebuild") keeps the finding.
    Unchanged when the reply ends in code or a table, when the last sentence is a question that needs the user's
    answer, or when too little would be left."""
    t = str(text or "")
    body = t.rstrip()
    if not body or _ends_in_code(body):
        return text, ""
    paras = re.split(r"(\n\s*\n)", body)
    dropped: list[str] = []
    for _ in range(most):
        while paras and not paras[-1].strip():
            paras.pop()
        if not paras:
            break
        sents = _SENT.split(paras[-1].rstrip())
        sent = sents[-1]
        m = is_offer(sent)
        whole = m is None and is_offer(re.sub(r"[*_`]", "", sent)) is not None
        if (m is None and not whole) or _needed_question(re.sub(r"[*_`]", "", sent)):
            break
        pre = sent[:m.start()] if m is not None else ""
        cut = list(_CLAUSE.finditer(pre))
        lead = re.sub(r"[*_`#>]", " ", pre[:cut[-1].start()]) if cut else ""
        if cut and len(lead.split()) >= 6 and not _SUBORDINATE.match(lead):
            keep = pre[:cut[-1].start()].rstrip(" ,;:")           # a finding, then the offer: the finding stays
            if keep.count("**") % 2:
                keep += "**"
            dropped.append(sent[cut[-1].end():].strip())
            sents[-1] = keep + "."
            paras[-1] = " ".join(sents)
            break
        dropped.append(sent.strip())
        sents = sents[:-1]
        if sents:
            paras[-1] = " ".join(sents)
            continue
        paras.pop()
    if not dropped:
        return text, ""
    kept = "".join(paras).rstrip()
    prose = re.sub(r"[*_`#>\-\s]+", " ", kept).strip()
    if kept.endswith(":") or len(prose) < _KEEP_MIN or not re.search(r"[.!?)\]\d%]$", kept.rstrip("*_ ")):
        return text, ""
    return kept, " ".join(reversed(dropped))
