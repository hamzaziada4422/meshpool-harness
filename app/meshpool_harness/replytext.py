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
