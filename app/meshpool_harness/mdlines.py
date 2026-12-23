"""Was a line ended on purpose, or only wrapped at a line length? What mdblocks.py asks of two typed lines that stand
under each other, when their length alone does not tell: a title after a clause, the jobs of a CV, a form's lines."""
from __future__ import annotations

import re
import unicodedata

_MARKS = re.compile(r"^(?:\*\*|__|[*_\"'\u201c\u00ab])+|(?:\*\*|__|[*_\"'\u201d\u00bb)])+$")
_END = tuple(".!?:;\u061f\u061b\u2026")
# "Mr." and "No." end no sentence, and nor does an initial
_SHORT = re.compile(r"(?:^|\s)(?:[^\W\d_]|Mr|Mrs|Ms|Dr|St|No|Nos|Art|Cl|Sec|Fig|vs|cf|approx|e\.g|i\.e|\u062f|\u0623)\.$")
_BLANKS = re.compile(r"(?:_{4,}|\.{6,}|\u2026{2,})\W*$")
# a line that ends in one of these goes on in the next one
_GOES_ON = re.compile(r"(?:[,(\u060c&/\u2013\u2014-]|\b(?:a|an|the|of|to|in|on|at|by|for|from|with|and|or|nor|but|as|is|are|was|were|be|been|that|"
                      r"which|who|if|than|into|under|over|per|between|see|this|these|its|their|his|her|our|your|my|not|shall|will|must|may|"
                      r"de|la|le|les|des|du|et|der|die|das|den|dem|und|von|zu|mit|el|los|las|"
                      r"\u0645\u0646|\u0641\u064a|\u0639\u0644\u0649|\u0625\u0644\u0649|\u0639\u0646|\u0645\u0639|\u0623\u0648|\u0648|\u0623\u0646|\u0625\u0646|"
                      r"\u0628\u064a\u0646|\u0627\u0644\u062a\u064a|\u0627\u0644\u0630\u064a|\u0647\u0630\u0627|\u0647\u0630\u0647|\u0643\u0644|\u0644\u0627))$")
# "Article 2. Rent", "Clause 2 - Price", "Q2. Which day?", "Schedule IV: Goods"; Arabic: a word, a number, a mark
_TITLE = re.compile(r"^[^\W\d_]+(?:\s?\(?\d{1,3}(?:\.\d{1,3})*|\s\(?(?:[IVX]{1,5}|[A-Z]))\)?\s*(?:[.:)]|\s[-\u2013\u2014])(?=\s|$)")
_HOUR = r"(?:\d{1,2}:|\d{2}\.)\d{2}(?:\s*(?:[apAP]\.?[mM]\.?|h)\b)?"
_TIME = re.compile(rf"^{_HOUR}(?:\s*[-\u2013\u2014]\s*{_HOUR})?(?:\s*[-\u2013\u2014:]\s*|\s+)(?=[^\W\d_])")
_FIELD = re.compile(r"^[^\W\d_](?:[^.:;!?()\u061f]|\([^()]*\)){1,90}:(?=\s|$)")
_AMOUNT = re.compile(r"(?:\b(?:19|20)\d\d|[$\u20ac\u00a3]\s?\d[\d.,]*|\b(?i:present|today|now))\)?$")


def bare(s: str) -> str:
    """The line without the marks and quotes around it."""
    return _MARKS.sub("", s.strip()).strip()


def small(s: str) -> bool:
    return bare(s)[:1].islower()


def goes_on(p: str) -> bool:
    """The line cannot end where it does: "... payable to the"."""
    p = p.rstrip()
    return not _BLANKS.search(p) and bool(_GOES_ON.search(p) or _SHORT.search(p))


def ended(p: str) -> bool:
    """The line ends a sentence, or is a line to write on."""
    p = p.strip()
    return bool(_BLANKS.search(p)) or (bare(p).endswith(_END) and not _SHORT.search(p))


def is_title(s: str) -> bool:
    """A line that is all bold, or ends in a colon, stands over what follows."""
    s = s.strip()
    return bool(re.fullmatch(r"\*\*[^*]+\*\*:?|__[^_]+__:?", s)) or bare(s).endswith(":")


def alike(a: str, b: str) -> bool:
    """Two titles of one kind: "Day 1", "Day 2: Naples"."""
    a, b = bare(a.lstrip("# ")).split(), bare(b).split()
    return bool(a and b) and a[0].casefold() == b[0].casefold()


def _opens(p: str, s: str) -> bool:
    """Line s begins the way a new line of a list, an agenda or a contract does."""
    t = bare(s)
    if t and unicodedata.category(s.strip()[0]) == "So":   # a tick, a star, a hand
        return True
    if _TITLE.match(t) and not small(t):
        return True
    if (m := _TIME.match(t)) and not t[m.end():m.end() + 1].islower():
        return True
    return bool(_FIELD.match(bare(p)) and _FIELD.match(t))


def on_purpose(raw: list[str], doubtful: list[int], width: int) -> set[int]:
    """Which of the `doubtful` lines (by index: the line above each was too long for its first word to fit) of a paragraph
    were still begun on purpose."""
    rows = [x.strip() for x in raw]
    out = set()
    free = [k for k in doubtful if not goes_on(rows[k - 1]) and not small(rows[k])]
    for k in free:
        p, s = rows[k - 1], rows[k]
        nxt = rows[k + 1].split(None, 1)[0] if k + 1 < len(rows) and rows[k + 1] else ""
        short = bool(nxt) and len(s) + 1 + len(nxt) <= width - 12 and not ended(s)      # a wrapped text has no short line in it
        caps = sum(c.isalpha() for c in s) > 3 and s.isupper() and not p.isupper()
        if _BLANKS.search(p) or _opens(p, s) or short or caps:
            out.add(k)
    if len(free) == len(doubtful) and free:                # no break falls inside a sentence
        capital = all(bare(rows[k])[:1].isupper() for k in free)
        if all(ended(rows[k - 1]) for k in free) or (capital and (len(free) > 2 or all(
                ended(rows[k - 1]) or _AMOUNT.search(bare(rows[k - 1])) for k in free))):
            out.update(free)
    return out
