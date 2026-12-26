"""Finding and changing text in a Word paragraph the way its reader sees it: text inside a content control, a field,
a link or an earlier insertion counts, a straight ' finds the curly one Word typed, and only the words that match are
touched. Used by the edit steps (agent/word_edit.py); find() also serves PowerPoint."""
from __future__ import annotations

import copy
import re
import unicodedata

_SAME = {**dict.fromkeys("\u2018\u2019\u201a\u201b\u2032\u02bc\u00b4`", "'"), **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033\u00ab\u00bb", '"'),
         **dict.fromkeys(map(chr, (*range(0x2010, 0x2016), 0x2212)), "-"), "\u2026": "..."}
_NOTHING = re.compile("[\u00ad\u200b-\u200f\u2060\ufeff\u202a-\u202e\u2066-\u2069\u0640\u064b-\u0652\u0670]")


def even(text: str, fold: bool = False) -> tuple[str, list[int]]:
    """The text with typographic differences evened out, and where each of its characters stands in `text`."""
    out, at = [], []
    for i, ch in enumerate(text):
        if _NOTHING.match(ch):
            continue
        if ch.isspace():
            if out and out[-1] == " ":
                continue
            ch = " "
        for c in _SAME.get(ch) or unicodedata.normalize("NFD", ch.casefold() if fold else ch):       # \u00e9 may be typed as e and its accent
            out.append(c)
            at.append(i)
    return "".join(out), at


# what read_document shows before a paragraph and the file does not hold: "## ", "- ", and the number Word draws
_LEAD = re.compile(r"^\s*(?:#{1,6}\s+)?(?:(?:[-*+>]|\(?(?:\d+|[a-zA-Z]|[ivx]{2,5})[.)]|\d+(?:\.\d+)+\.?(?=\s+[^\W\da-z]))\s+)?")


def without_lead(find: str, new: str, texts: list[str]) -> tuple[str, str]:
    """A step quoted from read_document, "4.2 Fees" to "4.2 Charges" where Word draws the 4.2 itself: both without it."""
    lead = _LEAD.match(find).group(0)
    bare = find[len(lead):]
    if not lead.strip() or not bare.strip() or Finder(find, texts, exact=True) or not Finder(bare, texts):
        return find, new
    return bare, new[_LEAD.match(new).end():]


class Finder:
    """Where `find` stands in a text. Exactly as typed when any of `texts` has it so; else as a reader sees it (quotes,
    dashes, spaces), then without the Markdown marks the model may have quoted, and with fold=True in any case."""

    def __init__(self, find: str, texts: list[str], fold: bool = False, exact: bool = False):
        self.way, self.what = "", find
        if not find.strip():
            return
        if any(find in t for t in texts):
            self.way = "exact"
            return
        from meshpool_harness import mdblocks as M
        flat = find if exact else M.plain(_LEAD.sub("", find, count=1))
        for way in ("even", "fold") if fold else ("even",):
            seen = None
            for what in dict.fromkeys((find, flat)):
                w = even(what, way == "fold")[0].strip()
                if not w:
                    continue
                seen = seen if seen is not None else [even(t, way == "fold")[0] for t in texts]
                if any(w in t for t in seen):
                    self.way, self.what = way, w
                    return

    def __bool__(self) -> bool:
        return bool(self.way)

    def next(self, text: str, start: int = 0) -> tuple[int, int] | None:
        """(start, end) of the next place at or after `start`."""
        if self.way == "exact":
            i = text.find(self.what, start)
            return None if i < 0 else (i, i + len(self.what))
        if not self.way:
            return None
        t, at = even(text, self.way == "fold")
        i = t.find(self.what)
        e = i + len(self.what)
        while i >= 0 and (at[i] < start or e < len(t) and unicodedata.combining(t[e])):       # "cafe" is no part of "caf\u00e9"
            i = t.find(self.what, i + 1)
            e = i + len(self.what)
        if i < 0:
            return None
        return at[i], max(at[e - 1] + 1, at[e] if e < len(at) else len(text))

    def all(self, text: str) -> list[tuple[int, int]]:
        out, k = [], 0
        while hit := self.next(text, k):
            out.append(hit)
            k = hit[1]
        return out


# a whole figure as written: 5 000 000 with blanks between the thousands, else digits with a point, comma, colon or the like
# between them (12.5, 5,000.50, 1,50,000, clause 5.2.1, 10:30, Arabic too), or .5; a point that ends a sentence is no part
_FIGURE = re.compile(r"(?<!\d)\d{1,3}(?:[ \u00a0\u2009\u202f]\d{3})+(?!\d)(?:[.,\u066b]\d+)?|"
                     r"(?:(?<![\w.,])[.\u066b])?\d+(?:[.,:'\u2019\u00b7\u060c\u066b\u066c]\d+)*")
_JOINS = " \u00a0\u2009\u202f.,:'\u2019\u00b7\u060c\u066b\u066c"


def cut_word(text: str, a: int, b: int) -> str:
    """The longer word or figure a match at [a, b) would cut ("5,000" in "15,000", "5%" in "12.5%"), or ""."""
    digits = any(ch.isdigit() for ch in text[a:b])
    k = a                                                  # from where a figure around the match can begin
    while k and (text[k - 1].isdigit() or text[k - 1] in _JOINS):
        k -= 1
    for m in _FIGURE.finditer(text, k):
        if m.start() >= b:
            break
        if (m.start() < a < m.end() and text[a].isdigit()) or (m.start() < b < m.end() and digits):
            return m.group()
    if not ((text[a].isalnum() and a > 0 and text[a - 1].isalnum()) or
            (text[b - 1].isalnum() and b < len(text) and text[b].isalnum())):
        return ""
    while a > 0 and text[a - 1].isalnum():
        a -= 1
    while b < len(text) and text[b].isalnum():
        b += 1
    return text[a:b]


def _word(ch: str) -> bool:
    return ch.isalnum() or ch == "_"


def _tokens(t: str) -> list[str]:
    """Words, figures ("3,250.50x" is one), runs of blanks, and every other sign alone."""
    out, i = [], 0
    while i < len(t):
        j, kind = i + 1, 0 if _word(t[i]) else 1 if t[i].isspace() else 2
        while j < len(t) and kind < 2:
            inside = kind == 0 and t[j] in ".," and t[j - 1].isdigit() and t[j + 1:j + 2].isdigit()
            if not (inside or (_word(t[j]) if kind == 0 else t[j].isspace())):
                break
            j += 1
        out.append(t[i:j])
        i = j
    return out


def beside(text: str, last: bool) -> str:
    """The last word of a text with what follows it, or the first with what stands before it."""
    order = range(len(text) - 1, -1, -1) if last else range(len(text))
    seen, end = False, None
    for i in order:
        if _word(text[i]):
            seen, end = True, i
        elif seen:
            break
    return "" if end is None else text[end:] if last else text[:end + 1]


def pieces(old: str, new: str) -> list[tuple[int, int, str]]:
    """[(start, end, text)]: the parts of `old` that change and what stands there after, in order. Words that read the
    same stay as they are typed in `old`, with their look. Two texts with little in common are one change."""
    import difflib
    a, b = _tokens(old), _tokens(new)
    ka, kb = ([even(t)[0] or t for t in x] for x in (a, b))
    if ka == kb:                                           # only the typing differs, and that is what was asked
        ka, kb = a, b
    lo, ha, hb = 0, len(a), len(b)
    while lo < min(ha, hb) and ka[lo] == kb[lo]:
        lo += 1
    while ha > lo and hb > lo and ka[ha - 1] == kb[hb - 1]:
        ha, hb = ha - 1, hb - 1
    if ha == lo and hb == lo:
        return []
    pos = [0]
    for t in a:
        pos.append(pos[-1] + len(t))
    blocks = [(i + lo, j + lo, k) for i, j, k in difflib.SequenceMatcher(None, ka[lo:ha], kb[lo:hb], autojunk=False).get_matching_blocks()
              if any(x[0].isalnum() for x in ka[i + lo:i + lo + k])]
    kept = sum(len(x) for i, _j, k in blocks for x in ka[i:i + k])
    if 2 * kept < max(len("".join(ka[lo:ha])), len("".join(kb[lo:hb]))):
        blocks = []
    out, i0, j0 = [], lo, lo
    for i, j, k in [*blocks, (ha, hb, 0)]:
        if i > i0 or j > j0:
            out.append((pos[i0], pos[i], "".join(b[j0:j])))
        i0, j0 = i + k, j + k
    return out


def keep_endings(text: str, was: str) -> str:
    """`text` (plain \\n) with the ending each line had in `was`, a file that mixes two; new lines end like the one before."""
    import difflib
    old, b = was.split("\n"), text.replace("\r\n", "\n").split("\n")
    a, crlf = [ln.removesuffix("\r") for ln in old], [ln.endswith("\r") for ln in old]
    lo, ha, hb = 0, len(a), len(b)
    while lo < min(ha, hb) and a[lo] == b[lo]:
        lo += 1
    while ha > lo and hb > lo and a[ha - 1] == b[hb - 1]:
        ha, hb = ha - 1, hb - 1
    out = crlf[:lo] + [False] * (hb - lo) + crlf[ha:]
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a[lo:ha], b[lo:hb], autojunk=False).get_opcodes():
        for k in range(j2 - j1):
            out[lo + j1 + k] = crlf[lo + i1 + k] if tag != "insert" and i1 + k < i2 else crlf[max(0, min(lo + i2, len(old)) - 1)]
    return "".join(ln + ("" if i == len(b) - 1 else "\r\n" if out[i] else "\n") for i, ln in enumerate(b))


def nearest(find: str, texts: list[str]) -> str:
    """The text of the document closest to one that was not found, to name in the answer; "" when nothing is near."""
    words = set(re.findall(r"\w+", even(find, True)[0]))
    best, score = "", 0.0
    for t in texts:
        have = set(re.findall(r"\w+", even(t, True)[0]))
        s = len(words & have) / max(1, len(words)) - 0.002 * abs(len(have) - len(words))
        if s > score:
            best, score = t, s
    return best.strip()[:160] if score >= 0.5 else ""


# ---------- the runs of a Word paragraph --------------------------------------------------------------------------

def _q(*names):
    from docx.oxml.ns import qn
    return {qn(f"w:{n}") for n in names}


def runs(p) -> list:
    """The run elements whose text a reader sees, in order (`p`: the w:p element)."""
    R, INTO = _q("r"), _q("ins", "moveTo", "hyperlink", "sdt", "sdtContent", "fldSimple", "smartTag", "customXml")
    out: list = []

    def walk(el):
        for ch in el:
            if ch.tag in R:
                out.append(ch)
            elif ch.tag in INTO:
                walk(ch)
    walk(p)
    return out


_TEXTY = ("t", "tab", "br", "cr", "noBreakHyphen", "ptab")


def is_text(ch) -> bool:
    """Text a reader reads. A page or column break stands in a run like a line break, but is no part of the words."""
    if ch.tag not in _q(*_TEXTY):
        return False
    return ch.tag not in _q("br") or not any(k.endswith("}type") and v != "textWrapping" for k, v in ch.attrib.items())


def run_text(r) -> str:
    return "".join(str(ch) for ch in r if is_text(ch))


_HOLDS = {"picture": ("drawing", "pict", "object"), "note mark": ("footnoteReference", "endnoteReference"), "sign": ("sym",),
          "form field": ("ffData",)}


def holds(el) -> list[str]:
    """What an element holds beside its words, by name, once for each: "picture", "page break", "note mark"..."""
    SKIP, out = _q("del", "moveFrom", *_HOLDS["picture"]), []
    for x in el.iter():
        name = next((k for k, tags in _HOLDS.items() if x.tag in _q(*tags)), "")
        if x.tag in _q("br") and not is_text(x):
            name = "page break"
        elif str(x.tag).endswith("/math}oMath"):
            name = "formula"
        if name and not any(a.tag in SKIP or str(a.tag).endswith("}Fallback") for a in x.iterancestors()):
            out.append(name)
    return out


def text_of(p) -> str:
    return "".join(run_text(r) for r in runs(p))


def set_run(r, text: str) -> None:
    """New text in a run; a picture or note mark in the same run stays."""
    from docx.oxml import OxmlElement
    from docx.text.run import Run
    keep = [ch for ch in r if not (is_text(ch) or ch.tag in _q("rPr"))]
    if not keep:
        Run(r, None).text = text
        return
    first = next((ch for ch in r if is_text(ch)), None)
    tmp = OxmlElement("w:r")
    Run(tmp, None).text = text
    for ch in list(tmp):
        if first is not None:
            first.addprevious(ch)
        else:
            r.append(ch)
    new = set(tmp)
    for ch in [c for c in r if is_text(c)]:
        if first is not None and ch not in new and ch is not first and _before(first, ch):
            r.remove(ch)
    if first is not None:
        r.remove(first)


def _before(a, b) -> bool:
    return a.getparent().index(a) < b.getparent().index(b)


def split_run(r, k: int):
    """Cut a run after its k-th character; the second part (a new run after it)."""
    twin = copy.deepcopy(r)
    pos = 0
    for a, b in zip(list(r), list(twin)):
        if a.tag in _q("rPr"):
            continue
        n = len(str(a)) if is_text(a) else 0
        if a.tag in _q("t") and pos < k < pos + n:
            t = a.text
            for el, part in ((a, t[:k - pos]), (b, t[k - pos:])):
                el.text = part
                el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        elif pos + n <= k and (n or pos < k):
            twin.remove(b)
        else:
            r.remove(a)
        pos += n
    r.addnext(twin)
    return twin


def isolate(p, a: int, b: int) -> list:
    """The runs that hold exactly the characters [a, b) of the paragraph, cut out of their neighbours where needed."""
    out, pos = [], 0
    for r in runs(p):
        n = len(run_text(r))
        if n and pos < b and pos + n > a:
            if pos < a:
                r, n, pos = split_run(r, a - pos), n - (a - pos), a
            if pos + n > b:
                split_run(r, b - pos)
                n = b - pos
            out.append(r)
        pos += n
    return out


def typed_in(r) -> None:
    """Tell a content control it now holds real text: no longer its grey prompt, and not overwritten from the data
    it was tied to when Word opens the file."""
    for box in r.iterancestors(*_q("sdt")):
        pr = next((x for x in box if x.tag in _q("sdtPr")), None)
        for el in [x for x in (pr if pr is not None else []) if x.tag in _q("showingPlcHdr", "dataBinding")]:
            pr.remove(el)
    rpr = next((x for x in r if x.tag in _q("rPr")), None)
    st = next((x for x in rpr if x.tag in _q("rStyle")), None) if rpr is not None else None
    if st is not None and "placeholder" in str(st.values()).lower():
        rpr.remove(st)


def drop_run(r) -> None:
    """Take a run's text out; the run goes too when nothing else is in it."""
    if any(not (is_text(ch) or ch.tag in _q("rPr")) for ch in r):
        for ch in [c for c in r if is_text(c)]:
            r.remove(ch)
        return
    box = r.getparent()
    box.remove(r)
    if box.tag in _q("ins", "hyperlink", "smartTag") and not len(box):
        box.getparent().remove(box)


def put(p, a: int, b: int, new: str) -> None:
    """Write `new` over the characters [a, b): only the words that differ are touched, each in the look of the words it
    takes the place of, so a bold amount in a sentence sent back whole stays bold. **Bold** in `new` is made bold."""
    text = text_of(p)
    for i, j, t in reversed(pieces(text[a:b], new) if new and "**" not in new and "\n" not in new else [(0, b - a, new)]):
        i, j = a + i, a + j
        if i == j and i > a:                               # words put in look like the word before them
            i, t = i - 1, text[i - 1] + t
        elif i == j and j < b:
            j, t = j + 1, t + text[j]
        _put(p, i, j, t)


def _put(p, a: int, b: int, new: str) -> None:
    from meshpool_harness import mdblocks as M
    pos = 0
    # only stars ask for bold here: "x**2 and __init__" is written as given
    marked = M.spans(new) if "**" in new and any(s.bold for s in M.spans(new.replace("_", "\ue000"))) else []
    for r in runs(p):                                      # inside one plain run: the run stays whole
        n = len(run_text(r))
        if not marked and new and pos <= a and b <= pos + n and all(ch.tag in _q("rPr", "t") for ch in r):
            t = run_text(r)
            set_run(r, t[:a - pos] + new + t[b - pos:])
            typed_in(r)
            return
        pos += n
    hit = isolate(p, a, b)
    if not hit:
        return
    typed_in(hit[0])
    if marked:
        from docx.text.run import Run
        for s in reversed(marked):
            twin = copy.deepcopy(hit[0])
            set_run(twin, "\n" if s.br else s.text)
            if s.bold:
                Run(twin, None).bold = True
            if s.italic:
                Run(twin, None).italic = True
            hit[0].addnext(twin)
        drop_run(hit[0])
    elif new:
        set_run(hit[0], new)
    for r in hit[0 if not new else 1:]:
        drop_run(r)
