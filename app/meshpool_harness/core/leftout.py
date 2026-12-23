"""A whole-file write that leaves part of the file out: "<!-- rest of the page unchanged -->".

A weak model asked for a small change writes the changed part and a line that says the rest is the same. Taken as the
file, everything else was gone. `fill` puts the left-out lines back from the file on disk."""
from __future__ import annotations

import re

_SAME = (r"(?:unchanged|(?:stays?|remains?|is|are|keep)(?: \w+)? (?:the )?(?:same|as[ -]is|unchanged|as before)|"
         r"same as (?:before|above|original|the original)|as before|as[ -]is|omitted(?: for brevity)?|not shown|goes here|"
         r"continues)")
_LEFT = r"(?:the )?(?:rest|remainder|remaining|existing|other|previous|original|everything else|all else)\b"
_FILE = (r"(?:code|file|page|document|component|function|class|method|module|script|styles?|content|contents|text|html|css|"
         r"markup|sections?|article|letter|memo|report|rows?|lines|items|data|body)")
_GAP = re.compile("|".join([
    rf"(?:\.{{3}} ?|\u2026 ?)?{_LEFT}[^\n]{{0,60}}? ?{_SAME}",                    # the rest of the page is unchanged
    rf"(?:\.{{3}}|\u2026) ?{_LEFT}[^\n]{{0,60}}",                               # ... existing code
    rf"(?:the )?(?:rest|remainder) of (?:the |this |your )?{_FILE}(?: here)?",
    r"existing (?:code|content|text|lines)", r"\.{3}", r"\u2026",
    "(?:\u0628\u0627\u0642\u064a|\u0628\u0642\u064a\u0629) .{0,60}(?:\u0643\u0645\u0627 (?:\u0647\u0648|\u0647\u064a)|(?:\u0628)?\u062f\u0648\u0646 \u062a\u063a\u064a\u064a\u0631)",
]), re.I)
_WRAP = re.compile(r"^(?:<!--|/\*+|//+|#+|--|;+|%+|\{/\*|[\[(*_]+|\"\"\"|\'\'\')?\s*(.*?)\s*(?:-->|\*+/\}?|[\])*_]+|\"\"\"|\'\'\')?$")


class Unclear(Exception):
    """Where the left-out part goes cannot be read off the text."""


def is_gap(line: str) -> bool:
    """The line stands for text that was left out: a comment or a bracket that says so. A bare "..." can be real."""
    s = line.strip()
    if not s or len(s) > 140:
        return False
    inner = _WRAP.match(s).group(1).strip()
    if inner in ("...", "\u2026"):
        return inner != s
    if inner == s and not s.startswith(("...", "\u2026")):
        return False
    return bool(_GAP.fullmatch(inner) or _GAP.fullmatch(inner.rstrip(". \u2026")))


def fill(content: str, current: str) -> str | None:
    """`content` with every left-out part put back from `current`; None when nothing is left out. The line before and
    the line after a left-out part must stand in the file once: with a changed or new line there, whether it replaces
    the file's next line or joins it is not known."""
    new, cur = content.replace("\r\n", "\n").split("\n"), current.replace("\r\n", "\n").split("\n")
    have = {x.strip() for x in cur}
    gaps = [i for i, x in enumerate(new) if is_gap(x) and x.strip() not in have]
    if not gaps:
        return None

    def place(i: int, by: int) -> int:
        """The line of the file that the last (by=-1) or first (by=1) written line next to a gap is."""
        while 0 <= i < len(new) and not new[i].strip():
            i += by
        if not 0 <= i < len(new) or i in gaps:
            return -1 if by < 0 else len(cur)             # nothing written there: from the start, or to the end
        at = [k for k, x in enumerate(cur) if x.strip() == new[i].strip()]
        if len(at) != 1:
            raise Unclear
        return at[0]
    out, at, last = [], 0, -1
    for g in gaps:
        a, b = place(g - 1, -1), place(g + 1, 1)
        if a >= b or a < last:
            raise Unclear
        written = [x for x in new[at:g]]
        while written and not written[-1].strip():
            written.pop()
        if at == 0 and written:                             # what stands before the first written line is not lost
            top = next(x.strip() for x in written if x.strip())
            hits = [k for k, x in enumerate(cur) if x.strip() == top]
            if hits and any(x.strip() for x in cur[:hits[0]]):
                raise Unclear
        out += written + cur[a + 1:b]
        at, last = g + 1, b
        while b < len(cur) and at < len(new) and not new[at].strip():     # the file's own blank lines are there already
            at += 1
    tail = new[at:]
    return "\n".join(out + (tail if last < len(cur) else []))
