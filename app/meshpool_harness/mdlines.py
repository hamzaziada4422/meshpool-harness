"""Were these lines typed one by one, or is this one text that a program broke at a line length? Typed lines stay as typed
in a file meshpool makes. A wrong join changes the document, a line end too many only looks loose: when in doubt, typed."""
from __future__ import annotations

import re

# One such line and the block is not wrapped text:
_OWN = re.compile(r"^\S*(?:@|://|www\.)\S*$"                                       # an e-mail or a web address
                  r"|^[^\W\d_][^\s:]*(?:\s[^\s:]+){0,3}:(?!\S)|:$"                  # "cc: ...", "Date of birth: ...", "The points are:"
                  r"|^\*\*[^*]+\*\*|^__[^_]+__"                                      # it begins in bold
                  r"|_{4}|\.{6}|\u2026{2}"                                            # there to write on
                  r"|^\[[ xX_]?\]|^\([ _]?\)|^[\u2010-\u2015\u2190-\u2bff\U0001f000-\U0001faff]"     # a box, a dash, a sign
                  r"|[^\W\d_]-$")                                                    # "co-": with or without a space?
_END = re.compile(r"[.!?:;\u061f\u061b\u2026][\"'\u201d\u2019\u00bb)*_]*$")
_COMMA = (",", "\u060c")


def wrapped(raw: list[str]) -> bool:
    """The whole block is one text that a program wrapped: three or more lines, each filled until the next word had no
    room, at a usual width, and read on as sentences: most breaks fall before a small letter inside a sentence, and the
    last line ends one. A script without capitals tells less: there it takes four lines, the last one short, as names
    in a list are often of one length."""
    raw = [x.rstrip() for x in raw]
    rows = [x.strip() for x in raw]
    if len(rows) < 3 or not all(rows) or not _END.search(rows[-1]) or rows[-1].endswith((";", "\u061b")):
        return False
    if any(map(_OWN.search, [*rows[:-1], rows[-1].rstrip(":")])):       # a wrapped text may lead to a list: "as follows:"
        return False
    full = max(map(len, raw))
    breaks = list(zip(rows, rows[1:]))
    if not 50 <= full <= 120 or any(len(a) + 1 + len(b.split(None, 1)[0]) <= full for a, b in zip(raw, rows[1:])):
        return False
    if not any(c.islower() for c in "".join(rows)) and (len(rows) < 4 or len(rows[-1]) > 0.85 * full):
        return False
    on = [(a, b) for a, b in breaks if not _END.search(a) and b[0].isalpha() and not b[0].isupper()]
    inside = sum(not a.endswith(_COMMA) for a, _ in on)     # after a comma a list may go on as well as a sentence
    return inside > len(breaks) - len(on)
