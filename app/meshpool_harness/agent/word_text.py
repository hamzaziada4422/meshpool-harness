"""Finding and changing text in a Word paragraph the way its reader sees it: text inside a content control, a field,
a link or an earlier insertion counts, a straight ' finds the curly one Word typed, and only the words that match are
touched. Used by the edit steps (agent/word_edit.py); find() also serves PowerPoint."""
from __future__ import annotations

import copy
import re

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
        for c in _SAME.get(ch, ch.casefold() if fold else ch):
            out.append(c)
            at.append(i)
    return "".join(out), at


# what read_document shows before a paragraph and the file does not hold: "## ", "- ", and the number Word draws
_LEAD = re.compile(r"^\s*(?:#{1,6}\s+)?(?:(?:[-*+>]|\(?(?:\d+|[a-zA-Z]|[ivx]{2,5})[.)]|\d+(?:\.\d+)+\.?(?=\s+[^\W\da-z]))\s+)?")


def without_lead(find: str, new: str, texts: list[str]) -> tuple[str, str, str, str]:
    """A step quoted from read_document, "4.2 Fees" to "4.2 Charges" where Word draws the 4.2 itself: both without it, and
    the number each of them had ("4.2", "4.2"). A bullet or a "#" is no number."""
    def split(t: str) -> tuple[str, str, str]:
        lead = _LEAD.match(t).group(0)
        number = lead.strip().lstrip("#").strip()
        return lead, "" if number in ("-", "*", "+", ">") else number, t[len(lead):]
    lead, had, bare = split(find)
    if not lead.strip() or not bare.strip() or Finder(find, texts, exact=True) or not Finder(bare, texts):
        return find, new, "", ""
    lead, wants, rest = split(new)
    if wants and not had:                                  # "- Smith" to "J. Smith"
        return bare, new[len(lead) - len(lead.lstrip(" #")):], "", ""
    return bare, rest, had, wants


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
        while i >= 0 and at[i] < start:
            i = t.find(self.what, i + 1)
        if i < 0:
            return None
        e = i + len(self.what)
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


_HAMZA = str.maketrans("\u0622\u0623\u0625\u0671\u0624\u0626\u0649", "\u0627\u0627\u0627\u0627\u0648\u064a\u064a")


def nearest(find: str, texts: list[str]) -> str:
    """The text of the document closest to one that was not found, to name in the answer; "" when nothing is near. A letter
    typed without its hamza is near ("المادة الاولى" for "المادة الأولى"): the text is named, never changed for it."""
    def words_of(t: str) -> set:
        return set(re.findall(r"\w+", even(t, True)[0].translate(_HAMZA)))
    words = words_of(find)
    best, score = "", 0.0
    for t in texts:
        have = words_of(t)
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


# a mail or web address, whole
_ADDRESS = re.compile(r"(?i)(?:https?://|www\.)[^\s<>()\"',;]*[\w/]|[\w.+-]+@[\w.-]*\w")
# one of these, a word or a whole figure (9:00, 12.5, 4/5/2027, O'Brien, with the marks over its letters), a blank, or one sign
_PIECE = re.compile(rf"{_ADDRESS.pattern[4:]}|" r"\s|(?:[\w\u0300-\u036f\u0640\u064b-\u065f\u0670\u200b-\u200f]|(?<=\w)[.,:/'\u2019\u066b\u066c\-\u2010-\u2013](?=\w))+|.", re.S)


def link_for(old: str, new: str, target: str) -> str:
    """Where a link goes whose words were `old` and are `new` now: to the new address when that is what it shows, else where it went.
    "mona@nile.example" still wrote to ali. A mail or telephone link that showed its own address and shows none now goes nowhere (""),
    as another person may be meant; a web link keeps its page under words ("booking form") and under its own address cut short."""
    way = re.match(r"(?i)mailto:|tel:|https?://", target)
    if not way or old == new or not new.strip():
        return target
    way = way.group().lower()
    if way == "tel:":
        to, was, now = (re.sub(r"\D", "", t).lstrip("0") for t in (target, old, new))
        return "" if len(was) > 4 and to.endswith(was) and not (now and to.endswith(now)) else target
    web, dots = way != "mailto:", ("\u2026", "...")

    def bare(t):
        t = t if web else t.partition("?")[0]
        return re.sub(r"(?i)^(?:mailto:|https?://)?(?:www\.)?", "", t).rstrip("/").casefold()

    def shown(t):
        """The addresses in t. One word without http or www is one when it starts as they do: not "Booking.", "12.5" or "offer.pdf"."""
        from meshpool_harness.agent.honesty import MORE_EXT, SOURCE_EXT
        one = t.strip().rstrip(".,;:!?")
        return _ADDRESS.findall(t) or [one] * bool(re.fullmatch(r"(?:[\w-]+\.)+[^\W\d_]{2,}(?::\d+)?(?:[/?#]\S*)?", one)
                                                   and not ("/" not in one and one.lower().endswith(SOURCE_EXT + MORE_EXT)))

    def begins(t, x):                                      # nile.example is not the beginning of nile.example.org
        return t.startswith(x) and ("/" in x or t[len(x):len(x) + 1] in ("", "/", "?", "#", ":"))
    now, was = shown(new), [bare(x).rstrip("\u2026.") for x in shown(old)]
    own = any(begins(bare(target), x) if web else bare(target) == x for x in was)
    if bare(target) in map(bare, now):
        return target
    if web and (new.rstrip().endswith(dots) or any(d in x and shown(x) for x in new.split() for d in dots)
                or any(begins(x, bare(y)) for x in (bare(target), *was) for y in now)):
        return target
    if len(now) == 1 and (own or _ADDRESS.fullmatch(new.strip())):
        to = now[0]
        if re.match(r"(?i)https?://", to):
            return to
        if "@" in to and "/" not in to:
            return f"mailto:{to}{''.join(target.partition('?')[1:]) if not web else ''}"
        return (way if web else "http://") + to
    return "" if own and not web else target


def link_note(now: str, was: str, to: str) -> str:
    return f"the link of {now[:60]!r} goes to {to} now" if to else f"{now[:60]!r} is no link any more: it went to {was}"


def pieces(old: str, new: str, looks: list) -> list[tuple[int, int, str]]:
    """What to write where, so that `old` reads `new` and the words both have keep their own look: a letter sent "again with
    another date" lost its bold date, or went bold from end to end. looks: of each character of `old`, (its look, whether it
    is in a link, whether it is raised or lowered). Whole words only. New words take the look of those they stand for, most of them; words put in between
    take that of the word they lean on."""
    from difflib import SequenceMatcher
    a, b, n = _PIECE.findall(old), _PIECE.findall(new), 0
    if not any(t[0].isalnum() for t in {*a} & {*b}):
        return [(0, len(old), new)]                        # no word in common: in the look of its first letter
    while n < min(len(a), len(b)) and a[n] == b[n]:
        n += 1
    e = 0
    while e < min(len(a), len(b)) - n and a[-1 - e] == b[-1 - e]:
        e += 1
    x, y = a[n:len(a) - e], b[n:len(b) - e]
    def kind(t):
        return t if not t[0].isalnum() else any(ch.isdigit() for ch in t)
    ops = [("replace", 0, len(x), 0, len(y))]
    if list(map(kind, x)) == list(map(kind, y)):           # Monday 4 May, 9:00 to Friday 8 June, 10:00: word for word
        ops = [("replace", i, i + 1, i, i + 1) for i in range(len(x)) if x[i] != y[i]]
    elif max(len(x), len(y)) < 1000:
        m = SequenceMatcher(None, x, y, autojunk=False)
        same = a[:n] + a[len(a) - e:] + [t for k in m.get_matching_blocks() for t in x[k.a:k.a + k.size]]
        if 2 * sum(not t.isspace() for t in same) > max(sum(not t.isspace() for t in z) for z in (a, b)):       # the same sentence, changed
            ops = [o for o in m.get_opcodes() if o[0] != "equal"]
    at, out = [0], []                                      # where each piece begins; the changes
    for t in a:
        at.append(at[-1] + len(t))
    for _, i, j, k, m in ops:
        i, j, text = at[n + i], at[n + j], "".join(y[k:m])
        if i < j and text:
            low = [x for x in looks[i:j] if not x[2]] or looks[i:j]         # "1st" with its st raised: "2nd" is not raised as a whole
            of = [x[0] for x in low]
            first = next(k for k in range(i, j) if looks[k][0] == max(dict.fromkeys(of), key=of.count))
            out += [(i, first, "")] * (first > i) + [(first, j, text)]
        elif i < j:                                        # "**Monday 4 May** from" without " 4 May": the plain blank stays, not the bold one
            back = i > 0 and old[i - 1] == old[j - 1] and old[j - 1].isspace() and looks[i - 1] == looks[j - 2] != looks[j - 1]
            out.append((i - back, j - back, ""))
        elif text:                                         # put in between: " morning" leans on what is before it, "all of " on what follows
            back = i == len(old) or i > 0 and (text[0].isspace() or not text[-1].isspace())
            if 0 < i < len(old) and looks[i - back][1] and not looks[i - (not back)][1]:
                back = not back                            # not into a link
            elif 0 < i < len(old) and looks[i - back][2] and not looks[i - (not back)][2] and not looks[i - (not back)][1]:
                back = not back                            # nor up beside the st of "1st"
            k = i
            while back and k and looks[k - 1][2]:
                k -= 1
            if 0 < k < i and not looks[i - 1][1]:          # at the very end: with the word, in the look of its first part
                out.append((k - 1, i, old[k - 1:i] + text))
                continue
            out.append((i - 1, i, old[i - 1] + text) if back else (i, i + 1, text + old[i]))
    return out


def raised(look: bytes) -> bool:
    """Superscript or subscript, in Word or on a slide."""
    return bool(re.search(rb'vertAlign [^>]*"(?:super|sub)script"|baseline="-?[1-9]', look))


def put(p, a: int, b: int, new: str, part=None, links: list | None = None) -> None:
    """Write `new` over the characters [a, b). What stays the same keeps its look (pieces); the rest is written in the look of
    what was there. **Bold** in it is made bold, and then all of it is in the look of the first character. part: what the paragraph
    belongs to, so that a link that shows an address goes where it says; links: takes a line for each that changed."""
    from docx.oxml.ns import qn

    def shows(h):
        return "".join(run_text(r) for r in h.iter(*_q("r")))
    was = {h: shows(h) for h in p.iter(*_q("hyperlink")) if part is not None and h.get(qn("r:id")) in part.rels}
    _put(p, a, b, new)
    for h, old in was.items():
        now, goes = shows(h), part.rels[h.get(qn("r:id"))].target_ref
        if h.getparent() is None or (to := link_for(old, now, goes)) == goes:
            continue
        if to:
            h.set(qn("r:id"), part.relate_to(to, "http://schemas.openxmlformats.org/officeDocument/2006/relationships/hyperlink", is_external=True))
            h.attrib.pop(qn("w:tooltip"), None)
        else:
            for x in list(h):
                h.addprevious(x)
                for st in list(x.iter(*_q("rStyle"))):     # the blue and the line under it
                    st.getparent().remove(st)
            h.getparent().remove(h)
        if links is not None:
            links.append(link_note(now, goes, to))


def _put(p, a: int, b: int, new: str) -> None:
    from docx.oxml.ns import qn
    from lxml.etree import tostring
    looks, pos = [], 0
    for r in runs(p):
        t = run_text(r)
        if t and pos < b and pos + len(t) > a:
            rpr, link = r.find(qn("w:rPr")), next(r.iterancestors(qn("w:hyperlink")), None)
            look = b"" if rpr is None else tostring(rpr)
            looks.append(((look, link), link is not None, raised(look), t[max(0, a - pos):b - pos]))
        pos += len(t)
    parts = [(0, b - a, new)]
    old_link = any(re.search(r'(?i)HYPERLINK\s+"?(?:mailto:|tel:|https?:)', x) for el in p.iter(*_q("instrText", "fldSimple"))
                   for x in (el.text, el.get(qn("w:instr"))) if x)                          # a link made with a field: no word of it is kept
    if len(looks) > 1 and new and "**" not in new and not old_link:
        parts = pieces("".join(x[3] for x in looks), new, [x[:3] for x in looks for _ in x[3]])
    for i, j, text in reversed(parts):
        _write(p, a + i, a + j, text)


def _write(p, a: int, b: int, new: str) -> None:
    """Write `new` over the characters [a, b), in the look of the first of them. **Bold** in it is made bold."""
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
