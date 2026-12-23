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

_BOX = re.compile(r"^(?:\[[ xX_]?\]|\([ _]?\))\s")           # a choice to tick: "[ ] Yes", "( ) No"
# the day a line is about: "12 March", "Monday, 12 March", "March 12", "12/03/2025"
_DATE = re.compile(r"^(?:(?:[^\W\d_]{3,10},?\s+)?\d{1,2}(?:st|nd|rd|th)?\.?\s+(?![a-z])[^\W\d_]{3,}|"
                   r"[A-Z][a-z]{2,8}\s+\d{1,2}\b|\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}\b)")
_FIRM = re.compile(r"\b(?:Ltd|Inc|Co|Corp|Jr|Sr|Esq|Rd|Ave|Bros|Dept)\.$")
_WORD = re.compile(r"[^\W\d_][\w'\u2019]*")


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


def _opens(p: str, s: str, first: str) -> bool:
    """Line s begins the way a new line of a list, an agenda or a contract does."""
    t = bare(s)
    if t and unicodedata.category(s.strip()[0]) == "So":   # a tick, a star, a hand
        return True
    if _DATE.match(bare(first)) and _DATE.match(t):   # a journey, day by day
        return True
    if _TITLE.match(t) and not small(t):
        return True
    if (m := _TIME.match(t)) and not t[m.end():m.end() + 1].islower():
        return True
    return bool(_FIELD.match(bare(p)) and _FIELD.match(t))


def _names(p: str) -> bool:
    """Every word but the small ones has a capital: a line of an address, a post with its firm, not a sentence."""
    words = [w for w in _WORD.findall(p) if len(w) > 3]
    return len(words) > 1 and all(w[0].isupper() for w in words)


def _begins(s: str) -> bool:
    """The line begins as a new one may: with a capital, or a figure."""
    return bare(s)[:1].isupper() or bare(s)[:1].isdigit()


def _chance(rows: list[str]) -> float:
    """How many of the words inside the lines have a capital: how often a wrapped text shows one at a line's start."""
    words = [w for x in rows for w in _WORD.findall(x)[1:]]
    return sum(w[0].isupper() for w in words) / max(1, len(words))


def _even(rows: list[str], doubtful: list[int]) -> bool:
    """Three or more lines filled up to one length: only a program breaks lines so."""
    full = max(len(x) for x in rows)
    return len(doubtful) > 2 and all(len(rows[k - 1]) + 1 + len(rows[k].split(None, 1)[0]) > full for k in doubtful)


def _none_wrapped(rows: list[str], doubtful: list[int], width: int, item: bool) -> bool:
    """No line of the paragraph was wrapped. A wrapped text is a sentence: it breaks before a small letter somewhere and
    ends in a full stop. An address, a signature, a list of people or of jobs does neither."""
    if any(small(rows[k]) for k in doubtful):
        return False
    above = [rows[k - 1] for k in doubtful]
    capital = all(_begins(rows[k]) for k in doubtful)
    if not item and (not ended(rows[-1]) or _FIRM.search(bare(rows[-1]))) and (capital or not _even(rows, doubtful)) and all(
            not goes_on(p) or (p[-1] in ",\u060c" and sum(p.count(c) for c in ",\u060c") < 4) for p in above):
        return True                                        # an address may have a comma after each line
    if any(goes_on(p) for p in above):
        return False
    if all(ended(p) for p in above):
        return True
    return capital and (len(above) > 2 or (not item and width < 60) or (len(above) == 2 and _chance(rows) < 0.22)
                        or all(ended(p) or _names(p) or _AMOUNT.search(bare(p)) for p in above))


def on_purpose(raw: list[str], doubtful: list[int], width: int, item: bool = False) -> set[int]:
    """Which of the `doubtful` lines (by index: the line above each was too long for its first word to fit) of a paragraph
    were still begun on purpose. item: it is a list's item, where a text that goes on is likelier."""
    rows = [x.strip() for x in raw]
    if doubtful and _none_wrapped(rows, doubtful, width, item):
        return set(doubtful)
    out = set()
    block = next((k for k, x in enumerate(rows) if not _names(x)), len(rows))      # an address stands above the text
    for k in doubtful:
        p, s = rows[k - 1], rows[k]
        if _BOX.match(s) or (k < block and not small(s)):
            out.add(k)
        if goes_on(p) or small(s):
            continue
        nxt = rows[k + 1].split(None, 1)[0] if k + 1 < len(rows) and rows[k + 1] else ""
        short = bool(nxt) and len(s) + 1 + len(nxt) <= width - 12 and not ended(s)      # a wrapped text has no short line in it
        caps = sum(c.isalpha() for c in s) > 3 and s.isupper() and not p.isupper()
        if _BLANKS.search(p) or _opens(p, s, rows[0]) or short or caps:
            out.add(k)
    return out
