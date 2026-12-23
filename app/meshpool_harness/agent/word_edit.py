"""The steps of edit_office_file on a Word document: find a place the way a person names it, change only what differs
there, keep everything else (formatting, pictures, footnote marks, breaks, tracked changes, fields).

python-docx's own setters clear a run before they write it, so a picture or a footnote mark in the edited run was lost
and a replacement over several runs lost their bold. Here characters are taken out and put in one by one, in the
elements that hold them."""
from __future__ import annotations

import copy
import re

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph
from docx.text.run import Run

from meshpool_harness import textmatch as TM

W = qn
T, TAB, BR, CR, NBH, R, P = W("w:t"), W("w:tab"), W("w:br"), W("w:cr"), W("w:noBreakHyphen"), W("w:r"), W("w:p")
TBL, TR, TC, RPR, PPR = W("w:tbl"), W("w:tr"), W("w:tc"), W("w:rPr"), W("w:pPr")
_GONE = {W("w:del"), W("w:moveFrom")}
_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"
_CHOICE = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Choice"
_THING = tuple(W(f"w:{t}") for t in ("drawing", "pict", "object", "footnoteReference", "endnoteReference", "fldChar",
                                     "commentReference", "sym", "ptab")) + (BR, "{http://schemas.openxmlformats.org/"
                                                                                "markup-compatibility/2006}AlternateContent")

_T, _I, _V, _B = {"type": "string"}, {"type": "integer"}, {"type": "value"}, {"type": "boolean"}
FIELDS = {**{k: _T for k in "op find replace text author style name image section color align".split()},
          **{k: _V for k in "occurrence paragraph table row column picture value size width whole_word".split()},
          **{k: _B for k in "bold italic underline strike highlight tracked".split()},
          "values": {"type": "array"}}
OPS = {   # step -> the fields it reads; a field it does not read is said, never dropped in silence
    "replace_text": "find replace occurrence table section whole_word tracked author",
    "set_paragraph": "paragraph find text section occurrence",
    "insert_after": "find text occurrence section style paragraph", "insert_before": "find text occurrence section style paragraph",
    "delete_paragraph": "find paragraph occurrence section",
    "append_paragraph": "text style",
    "set_table_cell": "table row column text", "add_table_row": "table row values", "delete_table_row": "table row",
    "check_box": "find value occurrence table section", "add_table_column": "table column values", "delete_table_column": "table column",
    "replace_picture": "picture image width", "insert_picture": "image find width occurrence", "delete_picture": "picture",
    "format_text": "find occurrence table section bold italic underline strike highlight color size align style",
    "tracked_replace": "find replace author occurrence table section whole_word",
    "tracked_delete": "find author occurrence table section whole_word",
    "tracked_insert_after": "find text author occurrence table section", "add_comment": "find text author occurrence table section",
}
ALIASES = {"replace": "replace_text", "find_replace": "replace_text", "find_and_replace": "replace_text",
           "edit_text": "replace_text", "replace_paragraph": "set_paragraph", "edit_paragraph": "set_paragraph",
           "remove_paragraph": "delete_paragraph", "insert_paragraph_after": "insert_after", "add_after": "insert_after",
           "insert_paragraph_before": "insert_before", "add_before": "insert_before", "add_paragraph": "append_paragraph",
           "append": "append_paragraph", "set_cell": "set_table_cell", "edit_table_cell": "set_table_cell",
           "update_table_cell": "set_table_cell", "add_row": "add_table_row", "insert_table_row": "add_table_row",
           "delete_row": "delete_table_row", "delete_rows": "delete_table_row", "tick_box": "check_box", "check": "check_box",
           "tick": "check_box", "set_checkbox": "check_box", "remove_table_row": "delete_table_row", "add_column": "add_table_column",
           "delete_column": "delete_table_column", "swap_picture": "replace_picture", "replace_image": "replace_picture",
           "set_picture": "replace_picture", "add_picture": "insert_picture", "insert_image": "insert_picture",
           "delete_image": "delete_picture", "remove_picture": "delete_picture", "format": "format_text",
           "set_format": "format_text", "comment": "add_comment"}
_FIELD_ALIASES = {"find": ("old", "old_text", "old_string", "search", "anchor", "target", "after", "before"),
                  "replace": ("new", "new_text", "new_string", "with", "replacement", "text", "to"),
                  "text": ("content", "value", "new_text", "new", "markdown", "replace", "paragraph_text"),
                  "paragraph": ("index", "number", "paragraph_number", "paragraph_index"), "column": ("col", "cell"),
                  "values": ("cells", "row_values"), "image": ("path", "file", "picture_path", "image_path"),
                  "occurrence": ("nth", "instance", "match")}
_CHATTER = {"op", "description", "reason", "note", "comment", "why", "explanation", "id", "step", "type", "file", "path",
            "source", "basis"}


_QUOTES = tuple("'\"\u2018\u2019\u201c\u201d\u00ab\u00bb")


class Miss(Exception):
    """The step cannot run; the words say why and what to give instead."""


def names(o: dict) -> dict:
    """The step with its op and fields under the names this module knows."""
    o = dict(o)
    op = str(o.get("op") or "").strip()
    o["op"] = op = ALIASES.get(op, op)
    if op == "replace_text" and o.get("tracked") in (True, "true", "yes", 1):
        o["op"] = op = "tracked_replace"
    if op.startswith("tracked_") or op == "replace_text" and o.get("tracked") in (False, "false", "no", 0):
        o.pop("tracked", None)
    reads = OPS.get(op, "").split()
    for want in reads:
        if o.get(want) is None:
            for other in _FIELD_ALIASES.get(want, ()):
                if other not in reads and o.get(other) is not None:
                    o[want] = o.pop(other)
                    break
    return o


# ---- characters and the elements that hold them ---------------------------------------------------------------------
def runs(p) -> list:
    """The runs a reader sees in the paragraph element `p`: links, content controls and tracked insertions included,
    tracked deletions and the text of a text box anchored here left out."""
    out = []

    def walk(el):
        for ch in el:
            if ch.tag == R:
                out.append(ch)
            elif ch.tag not in _GONE and ch.tag not in (P, PPR, W("w:sdtPr")) and isinstance(ch.tag, str):
                walk(ch)
    walk(p)
    return out


def atoms(p) -> list[tuple[str, object, int]]:
    """(character, the element holding it, its place in that element) for every character of the paragraph."""
    out = []
    for r in runs(p):
        for ch in r:
            if ch.tag == T:
                out += [(c, ch, i) for i, c in enumerate(ch.text or "")]
            elif ch.tag == TAB or ch.tag == CR or ch.tag == NBH or \
                    ch.tag == BR and ch.get(W("w:type")) in (None, "textWrapping"):
                out.append(("\t" if ch.tag == TAB else "-" if ch.tag == NBH else "\n", ch, 0))
    return out


def text_of(p) -> str:
    return "".join(a[0] for a in atoms(p))


def _look(r) -> bytes:
    from lxml import etree
    rPr = r.find(RPR)
    if rPr is None:
        return b""
    return b"".join(sorted(etree.tostring(x) for x in rPr if x.tag not in (W("w:lang"), W("w:noProof"))))


def _set_text(t, s: str) -> None:
    """The text of one w:t; line breaks and tabs in it become their own elements."""
    at = t
    parts = re.split(r"([\n\t])", s)
    t.text = parts[0]
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    for x in parts[1:]:
        if not x:
            continue
        el = OxmlElement("w:br" if x == "\n" else "w:tab" if x == "\t" else "w:t")
        if el.tag == T:
            el.text = x
            el.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        at.addnext(el)
        at = el


def _new_run(like, text: str):
    r = OxmlElement("w:r")
    rPr = like.find(RPR) if like is not None else None
    if rPr is not None:
        r.append(copy.deepcopy(rPr))
    t = OxmlElement("w:t")
    r.append(t)
    _set_text(t, text)
    return r


def _prune(el) -> None:
    """Take out a run (and the link or insertion around it) that has nothing left in it."""
    while el is not None and el.tag != P:
        if any(ch.tag != RPR for ch in el):
            return
        up = el.getparent()
        up.remove(el)
        el = up


def splice(p, a: int, b: int, new: str) -> None:
    """Put `new` in the place of the characters a..b of paragraph `p`, in the look most of those characters have."""
    ats = atoms(p)
    if a == b and not new:
        return
    if a < b:
        chosen = ats[a:b]
        count: dict = {}
        for _c, el, _i in chosen:
            k = _look(el.getparent())
            count[k] = count.get(k, 0) + 1
        most = max(count.values())
        look = next(k for k in (_look(x[1].getparent()) for x in chosen) if count[k] == most)
        host_el, host_i = next((el, i) for _c, el, i in chosen if _look(el.getparent()) == look)
        out: dict = {}
        for _c, el, i in chosen:
            out.setdefault(el, set()).add(i)
        touched = []
        for el, gone in out.items():
            run = el.getparent()
            touched.append(run)
            if el.tag == T:
                s = "".join((new if el is host_el and i == host_i else "") if i in gone else c
                            for i, c in enumerate(el.text or ""))
                if s:
                    _set_text(el, s)
                else:
                    run.remove(el)
            elif el is host_el and new:
                t = OxmlElement("w:t")
                run.replace(el, t)
                _set_text(t, new)
            else:
                run.remove(el)
        for run in touched:
            if run.getparent() is not None:
                _prune(run)
        return
    left = ats[a - 1] if a else None
    right = ats[a] if a < len(ats) else None
    use = left or right
    if left and right and left[1].getparent() is not right[1].getparent():
        # between two looks: words that start with a space, or follow one, belong to what comes after
        l_run, r_run = left[1].getparent(), right[1].getparent()
        in_link = l_run.getparent().tag == W("w:hyperlink")
        if in_link or new[:1].isspace() or (left[0].isspace() and not new[-1:].isspace()):
            use = right
        elif not _look(r_run) and _look(l_run) and new[-1:].isspace():
            use = right
    if use is None:                                             # an empty paragraph
        r = _new_run(None, new)
        mark = p.find(f"{PPR}/{RPR}")
        if mark is not None:
            r.insert(0, copy.deepcopy(mark))
        p.append(r)
        return
    el, i = use[1], use[2] + (use is left)
    run = el.getparent()
    if use is left and right is None and run.getparent().tag == W("w:hyperlink"):      # after a link, not in it
        r = _new_run(None, new)
        run.getparent().addnext(r)
        return
    if el.tag == T:
        s = el.text or ""
        _set_text(el, s[:i] + new + s[i:])
    else:
        t = OxmlElement("w:t")
        (el.addnext if use is left else el.addprevious)(t)
        _set_text(t, new)


def split(p, at: int) -> None:
    """Make a run end at character `at`, so a look can be set on whole runs."""
    ats = atoms(p)
    if at <= 0 or at >= len(ats) or ats[at - 1][1].getparent() is not ats[at][1].getparent():
        return
    _c, el, i = ats[at]
    run = el.getparent()
    twin = OxmlElement("w:r")
    if run.find(RPR) is not None:
        twin.append(copy.deepcopy(run.find(RPR)))
    rest = list(el.itersiblings())
    if i:                                                       # inside one w:t
        s = el.text or ""
        t = OxmlElement("w:t")
        _set_text(el, s[:i])
        _set_text(t, s[i:])
        twin.append(t)
    else:
        twin.append(el)
    for x in rest:
        twin.append(x)
    run.addnext(twin)


def runs_in(p, a: int, b: int) -> list:
    split(p, a)
    split(p, b)
    out = []
    for _c, el, _i in atoms(p)[a:b]:
        r = el.getparent()
        if not out or out[-1] is not r:
            out.append(r)
    return out


def _alone(r) -> None:
    """The run holds text only: a picture or a mark in it moves to a run of its own beside it (a tracked change writes
    its runs anew)."""
    kids = [x for x in r if x.tag != RPR]
    text = [i for i, x in enumerate(kids) if x.tag in (T, TAB, CR, NBH, BR) and x.get(W("w:type")) != "page"]
    if not text:
        return
    for part, put in ((kids[:text[0]], r.addprevious), (kids[text[-1] + 1:], r.addnext)):
        if part:
            twin = OxmlElement("w:r")
            if r.find(RPR) is not None:
                twin.append(copy.deepcopy(r.find(RPR)))
            put(twin)
            for x in part:
                twin.append(x)


def _dress(par: Paragraph, a: int, b: int, kind: str, url: str = "") -> None:
    rs = runs_in(par._p, a, b)
    for r in rs:
        run = Run(r, par)
        if kind == "code":
            run.font.name = "Consolas"
        elif kind in ("bold", "italic") and not getattr(run, kind):
            setattr(run, kind, True)
    if kind == "link" and rs:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.shared import RGBColor
        if rs[0].getparent().tag == W("w:hyperlink"):
            return
        link = OxmlElement("w:hyperlink")
        link.set(W("r:id"), par.part.relate_to(url, RT.HYPERLINK, is_external=True))
        rs[0].addprevious(link)
        for r in rs:
            Run(r, par).font.underline, Run(r, par).font.color.rgb = True, RGBColor(0x05, 0x63, 0xC1)
            link.append(r)


def direction(par: Paragraph) -> None:
    """Arabic and Hebrew read from the right; a line that is now Latin reads from the left again."""
    from engines.forge import docstyle as DS
    from meshpool_harness import rtl as RTL
    s = text_of(par._p)
    if RTL.is_rtl(s):
        DS.rtl_paragraph(par)
    elif RTL.has_rtl(s):
        for r in runs(par._p):
            if RTL.has_rtl(Run(r, par).text):
                DS.rtl_run(Run(r, par))
    elif any(c.isalpha() for c in s):
        pPr = par._p.find(PPR)
        bidi = pPr.find(W("w:bidi")) if pPr is not None else None
        if bidi is not None:
            pPr.remove(bidi)
            for r in runs(par._p):
                for x in r.findall(f"{RPR}/{W('w:rtl')}"):
                    x.getparent().remove(x)


def rewrite(par: Paragraph, a: int, b: int, new: str) -> None:
    """The characters a..b of the paragraph now read `new` (Markdown words in it become formatting)."""
    p = par._p
    old = text_of(p)[a:b]
    plain, looks = TM.spans(new)
    if looks and "**" not in new and TM.canon(new)[0].count("*") == TM.canon(old)[0].count("*") and "*" in new:
        plain, looks = new, []                                  # stars the document itself has
    changes = TM.pieces(old, plain)
    for x, y, s in reversed(changes):
        splice(p, a + x, a + y, s)
    if looks:
        at = TM.moved(old, changes, plain)
        for x, y, kind, url in looks:
            _dress(par, a + at(x), a + at(y), kind, url)
    direction(par)
    _twin(p)


def _twin(p) -> None:
    """A text box is stored twice (for Word, and for older programs): the second copy follows the first."""
    up = p.getparent()
    while up is not None and up.tag != _CHOICE:
        up = up.getparent()
    if up is None:
        return
    other = next((x for x in up.itersiblings() if x.tag == _FALLBACK), None)
    if other is None:
        return
    mine, theirs = list(up.iter(P)), list(other.iter(P))
    if len(mine) == len(theirs):
        old = theirs[mine.index(p)]
        old.getparent().replace(old, copy.deepcopy(p))


# ---- places ---------------------------------------------------------------------------------------------------------
def paragraphs(doc) -> list[Paragraph]:
    """Every paragraph once: the body (tables, text boxes and content controls included), then headers and footers that
    have their own text."""
    out, seen = [], set()

    def add(root, parent):
        for p in root.iter(P):
            up = p.getparent()
            while up is not None and up.tag != _FALLBACK:
                up = up.getparent()
            if up is None and p not in seen:
                seen.add(p)
                out.append(Paragraph(p, parent))
    add(doc.element.body, doc._body)
    for sec in doc.sections:
        for hf in (sec.header, sec.footer, sec.first_page_header, sec.first_page_footer, sec.even_page_header,
                   sec.even_page_footer):
            if not hf.is_linked_to_previous:                    # reading a linked one would add an empty header part
                add(hf._element, hf)
    return out


def _style(par: Paragraph) -> str:
    try:
        return (par.style.name or "") if par.style is not None else ""
    except Exception:  # noqa: BLE001 - a style id the document does not define
        return ""


def _level(par: Paragraph) -> int:
    """A heading's level (0 for a title), or -1."""
    s = _style(par).lower()
    m = re.match(r"(?:heading|überschrift|titre|título)\s*(\d)", s)
    if m:
        return int(m.group(1))
    if s in ("title", "subtitle"):
        return 0
    lv = par._p.find(f"{PPR}/{W('w:outlineLvl')}")
    return int(lv.get(W("w:val"))) + 1 if lv is not None and lv.get(W("w:val"), "9") != "9" else -1


def _is_list(par: Paragraph) -> bool:
    return par._p.find(f"{PPR}/{W('w:numPr')}") is not None or _style(par).lower().startswith("list")


def _tables(doc) -> list:
    from docx.table import Table
    return [Table(t, doc._body) for t in doc.element.body.iter(TBL)
            if not any(a.tag == TBL for a in t.iterancestors())]


def _in(el, tag):
    return next((a for a in el.iterancestors() if a.tag == tag), None)


def _num(v, what: str) -> int | None:
    if v is None or v == "":
        return None
    try:
        return int(float(str(v).strip().lstrip("#")))
    except ValueError:
        words = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "last": -1}
        w = str(v).strip().lower()
        if w in words:
            return words[w]
        raise Miss(f"`{what}` must be a number counted from 1, but it was {str(v)[:30]!r}") from None


def _pick(n: int | None, size: int, what: str) -> int:
    """The place (from 0) of number `n` counted from 1, or from the end when negative."""
    i = n - 1 if n and n > 0 else size + n if n else -1
    if not 0 <= i < size:
        raise Miss(f"there is no {what} {n}: there {'is' if size == 1 else 'are'} {size} {what}{'' if size == 1 else 's'}")
    return i


def _section(pars: list, name: str) -> list:
    """The paragraphs under the heading that reads `name` (or is number `name`), down to the next heading as high."""
    heads = [(i, _level(p)) for i, p in enumerate(pars) if _level(p) >= 0]
    want = TM.canon(TM.unmark(name))[0].strip().lower()
    hit = next((h for h in heads if TM.canon(pars[h[0]].text)[0].strip().lower() == want), None) or \
        next((h for h in heads if want and want in TM.canon(pars[h[0]].text)[0].lower()), None)
    if hit is None:
        said = "; ".join(repr(pars[i].text[:40]) for i, _l in heads[:12])
        raise Miss(f"no heading {name[:40]!r}" + (f": the headings are {said}" if said else ": the document has no headings"))
    end = next((i for i, lv in heads if i > hit[0] and lv <= hit[1]), len(pars))
    return pars[hit[0]:end]


class Place:
    """One match: the paragraphs it covers and where in the first and last of them it starts and ends."""
    def __init__(self, pars, a, b, trimmed):
        self.pars, self.a, self.b, self.trimmed = pars, a, b, trimmed

    @property
    def line(self) -> str:
        return text_of(self.pars[0]._p)

    def says(self) -> str:
        return " / ".join([text_of(self.pars[0]._p)[self.a:] if len(self.pars) > 1 else self.line[self.a:self.b]]
                          + [text_of(p._p) for p in self.pars[1:]])


def _places(doc, o: dict) -> list[Place]:
    """Every place that reads as the step's `find`, in reading order, narrowed to its `table` or `section`."""
    find = str(o.get("find") or "")
    if not find:
        raise Miss("give `find`: the words to look for, as they stand in the document")
    pars = paragraphs(doc)
    if o.get("section"):
        pars = _section(pars, str(o["section"]))
    if o.get("table") is not None:
        t = _table(doc, o["table"])._tbl
        pars = [p for p in pars if any(a is t for a in p._p.iterancestors())]
    groups: list[list] = []                                     # paragraphs that follow each other in one place
    for p in pars:
        if groups and groups[-1][-1]._p.getparent() is p._p.getparent():
            groups[-1].append(p)
        else:
            groups.append([p])
    one, more, exact = [], [], []
    case = not o.get("_any_case")
    marked = find.strip()[:1] in _QUOTES and find.strip()[-1:] in _QUOTES       # the quote marks themselves are meant
    for g in groups:
        texts = [text_of(p._p) for p in g]
        joined = "\n".join(texts)
        hits, trimmed = TM.locate(joined, find, case=case)
        starts = [0]
        for t in texts:
            starts.append(starts[-1] + len(t) + 1)
        for a, b in hits:
            i = next(k for k in range(len(g)) if a < starts[k + 1])
            j = next(k for k in range(i, len(g)) if b <= starts[k + 1])
            pl = Place(g[i:j + 1], a - starts[i], min(b - starts[j], len(texts[j])), trimmed)
            (one if i == j else more).append(pl)
            if marked and joined[a:b] == find:
                exact.append(pl)
    got = exact or one or more
    if not got and case and len(find.strip()) >= 4:              # "the fee" for "The fee"
        try:
            return _places(doc, {**o, "_any_case": True})
        except Miss:
            pass
    if not got:
        near = TM.nearest([text_of(p._p) for p in pars if text_of(p._p).strip()], find)
        cells = " It has `|` marks: a table's cells are changed with set_table_cell." if "|" in find else ""
        raise Miss(f"text not found: {find[:60]!r}.{cells}" + (f" The nearest text is: {near[:200]!r}" if near else ""))
    return got


def _cut(pl: Place) -> str:
    """The longer word a match starts or ends inside of, or ""."""
    first, last = text_of(pl.pars[0]._p), text_of(pl.pars[-1]._p)
    a, b = pl.a, pl.b
    left = a > 0 and first[a - 1].isalnum() and first[a:a + 1].isalnum()
    right = b < len(last) and last[b].isalnum() and last[b - 1:b].isalnum()
    # "100" in "1,100" and "10" in "10.5" are other numbers
    left = left or bool(re.search(r"\d[.,]$", first[:a]) and first[a:a + 1].isdigit())
    right = right or bool(re.match(r"[.,]\d", last[b:]) and last[b - 1:b].isdigit())
    if not (left or right):
        return ""
    return (re.search(r"[\w.,]*$", first[:a]).group() if left else "") + pl.says()[:60] + \
        (re.match(r"[\w.,]*", last[b:]).group() if right else "")


def _words(o, places: list[Place]) -> tuple[list[Place], str]:
    """The places that are whole words, and a note on the others ("EBITD" is not to be changed inside "EBITDA")."""
    if o.get("whole_word") in (False, "false", 0, "no"):
        return places, ""
    cut = [(pl, _cut(pl)) for pl in places]
    ok = [pl for pl, c in cut if not c]
    if not ok:
        raise Miss(f"it sits inside the longer word {cut[0][1]!r}. Use the whole word, or whole_word=false to change "
                   "part of a word")
    longer = next((c for _pl, c in cut if c), "")
    return ok, f" ({len(places) - len(ok)} inside longer words left as they are, e.g. {longer!r})" if longer else ""


def _one(places: list[Place], o: dict) -> tuple[Place, str]:
    n = _num(o.get("occurrence"), "occurrence")
    if n is None:
        note = f" (the first of {len(places)} places; give occurrence for another)" if len(places) > 1 else ""
        return places[0], note
    return places[_pick(n, len(places), "place")], ""


# ---- new and removed paragraphs -------------------------------------------------------------------------------------
def _body_like(doc, near: Paragraph | None) -> Paragraph | None:
    """The ordinary paragraph a new one copies its look from: `near` itself, else the closest one in the same place."""
    def plain(p):
        return _level(p) < 0 and text_of(p._p).strip() and _in(p._p, TC) is None
    if near is not None and _level(near) < 0:
        return near
    if near is None:
        return next((p for p in reversed(doc.paragraphs) if plain(p) and not _is_list(p)), None)
    for x in (near._p.itersiblings(P), near._p.itersiblings(P, preceding=True)):
        for el in x:
            p = Paragraph(el, near._parent)
            if plain(p) and not _is_list(p):
                return p
    return None


def _clone(par: Paragraph | None, parent, keep_list: bool) -> Paragraph:
    """An empty paragraph with the look of `par`."""
    p = OxmlElement("w:p")
    new = Paragraph(p, parent)
    if par is None:
        return new
    pPr = par._p.find(PPR)
    if pPr is not None:
        pPr = copy.deepcopy(pPr)
        for t in ("w:sectPr", "w:pageBreakBefore", "w:keepNext", "w:framePr", "w:pPrChange", "w:bidi") + \
                (() if keep_list else ("w:numPr",)):
            for x in pPr.findall(W(t)):
                pPr.remove(x)
        p.append(pPr)
    count: dict = {}
    for r in runs(par._p):                                      # the look most of its text has, without its emphasis
        k = _look(r)
        n = len(Run(r, par).text)
        count[k] = (count.get(k, (0, r))[0] + n, r)
    if count:
        r = OxmlElement("w:r")
        rPr = max(count.values(), key=lambda x: x[0])[1].find(RPR)
        if rPr is not None:
            rPr = copy.deepcopy(rPr)
            for x in list(rPr):
                if x.tag in {W(f"w:{t}") for t in ("b", "bCs", "i", "iCs", "u", "strike", "highlight", "rtl", "vanish",
                                                   "rPrChange", "ins", "vertAlign")} or \
                        x.tag == W("w:rStyle"):
                    rPr.remove(x)
            r.append(rPr)
        t = OxmlElement("w:t")
        r.append(t)
        p.append(r)
    return new


def _fill(par: Paragraph, text: str) -> None:
    from engines.forge import docstyle  # noqa: F401 - on the path before the first use
    plain, looks = TM.spans(text)
    r = next(iter(runs(par._p)), None)
    if r is None:
        par._p.append(_new_run(None, plain))
    else:
        t = r.find(T)
        _set_text(t if t is not None else r.makeelement(T), plain)
    for a, b, kind, url in looks:
        _dress(par, a, b, kind, url)
    direction(par)


def _blocks(doc, text: str, near: Paragraph | None, parent, style: str | None = None) -> list:
    """New paragraphs and tables for Markdown `text`, in the document's own look, as elements to put in place."""
    have = {s.name: s for s in doc.styles if s.type == 1}
    lines = [ln.rstrip() for ln in str(text).replace("\r\n", "\n").split("\n")]
    like = _body_like(doc, near)
    listy = like is not None and _is_list(like)
    base = like if not listy else _body_like(doc, None)
    out, i = [], 0
    while i < len(lines):
        s = lines[i].strip()
        i += 1
        if not s:
            continue
        if s.startswith("|") and i < len(lines) and re.match(r"^\s*\|?\s*:?-{2,}", lines[i]):
            rows = [s]
            while i < len(lines) and lines[i].strip().startswith("|"):
                rows.append(lines[i].strip())
                i += 1
            out.append(_new_table(doc, [[c.strip() for c in r.strip("|").split("|")] for r in rows
                                        if not re.match(r"^\|?\s*:?-{2,}", r)]))
            continue
        head = re.match(r"(#{1,6})\s+(.*)", s)
        item = re.match(r"(?:[-*+\u2022]|(\d{1,3}[.)]))\s+(.*)", s)
        if style:
            par = _clone(None, parent, False)
            par.style = have[style]
            s = (head or item).group(2) if head or item else s
        elif head and f"Heading {min(len(head.group(1)), 9)}" in have:
            par = _clone(None, parent, False)
            par.style, s = have[f"Heading {len(head.group(1))}"], head.group(2)
        elif item and listy:
            par, s = _clone(like, parent, True), item.group(2)
        elif item and ("List Number" if item.group(1) else "List Bullet") in have:
            par, s = _clone(base, parent, False), item.group(2)
            par.style = have["List Number" if item.group(1) else "List Bullet"]
        elif listy and len([x for x in lines if x.strip()]) == 1:   # one line next to a list item is another item
            par = _clone(like, parent, True)
        else:
            par = _clone(base, parent, False)
        _fill(par, s)
        out.append(par._p)
    return out


def _new_table(doc, rows: list):
    t = doc.add_table(rows=len(rows), cols=max(map(len, rows)))
    mine = next((x for x in _tables(doc) if x._tbl is not t._tbl), None)
    try:
        t.style = mine.style if mine is not None and mine.style is not None else "Table Grid"
    except KeyError:
        pass
    for r, row in enumerate(rows):
        for c, v in enumerate(row):
            _fill(t.cell(r, c).paragraphs[0], v)
            if r == 0:
                for x in t.cell(r, c).paragraphs[0].runs:
                    x.bold = True
    t._tbl.getparent().remove(t._tbl)
    return t._tbl


def _has_things(p) -> bool:
    return any(x.tag in _THING for r in runs(p) for x in r) or p.find(f"{PPR}/{W('w:sectPr')}") is not None


def _drop(p) -> None:
    """Take an empty paragraph out, unless its place cannot do without one (a table cell, a header) or it still holds a
    picture, a mark or a section's settings."""
    up = p.getparent()
    if text_of(p).strip() or _has_things(p):
        return
    others = [x for x in up if x.tag in (P, TBL) and x is not p]
    if not others or (up.tag == TC and (not [x for x in others if x.tag == P] or up[-1] is p and others[-1].tag == TBL)):
        return
    up.remove(p)


def _swap_lines(doc, pl: Place, new: str) -> None:
    """The text of `pl` now reads `new`: line by line, so a line that stays keeps its place and look."""
    import difflib
    pars = pl.pars
    if pl.trimmed:
        new = new.strip()
    lines = [x for x in re.split(r"\n\s*\n|\n", new.replace("\r\n", "\n")) if x.strip()] if "\n" in new else [new]
    if len(pars) == 1:
        old = text_of(pars[0]._p)[pl.a:pl.b]
        if len(lines) == 1 or "\n" in old:                      # an address keeps its line breaks
            body = new if "\n" in old else lines[0]
            if _level(pars[0]) >= 0 or _is_list(pars[0]):
                body = re.sub(r"^\s*(?:#{1,6}|[-*+\u2022]|\d{1,3}[.)])\s+", "", body) if pl.a == 0 else body
            if not body and 0 < pl.a:
                s = text_of(pars[0]._p)
                if s[pl.a - 1].isspace() and (pl.b >= len(s) or s[pl.b].isspace() or s[pl.b] in ".,;:!?)"):
                    pl.a -= 1                                   # no double space where the words were
            rewrite(pars[0], pl.a, pl.b, body)
            if not body:
                _drop(pars[0]._p)
            return
    olds = [text_of(p._p) for p in pars]
    cut = [(pl.a if i == 0 else 0, pl.b if i == len(pars) - 1 else len(t)) for i, t in enumerate(olds)]
    ka = [TM.canon(t[a:b])[0].strip() for t, (a, b) in zip(olds, cut)]
    kb = [TM.canon(TM.unmark(x))[0].strip() for x in lines]
    last = pars[0]
    gone = []
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, ka, kb, autojunk=False).get_opcodes():
        if tag == "equal":
            last = pars[i2 - 1]
            continue
        for k in range(max(i2 - i1, j2 - j1)):
            if i1 + k < i2:
                p, (a, b) = pars[i1 + k], cut[i1 + k]
                if j1 + k < j2:
                    s = lines[j1 + k].strip()
                    if _level(p) >= 0 or _is_list(p):
                        s = re.sub(r"^(?:#{1,6}|[-*+\u2022]|\d{1,3}[.)])\s+", "", s)
                    rewrite(p, a, b, s)
                    last = p
                else:
                    rewrite(p, a, b, "")
                    gone.append(p)
            else:
                for el in _blocks(doc, lines[j1 + k], last, last._parent):
                    last._p.addnext(el)
                    if el.tag == P:
                        last = Paragraph(el, last._parent)
    for p in gone:
        _drop(p._p)


# ---- tables and pictures --------------------------------------------------------------------------------------------
def _table(doc, n):
    ts = _tables(doc)
    if not ts:
        raise Miss("the document has no table")
    if n is None:
        if len(ts) > 1:
            said = "; ".join(f"{i} ({', '.join(c.text.strip()[:20] for c in t.rows[0].cells)[:60]})"
                             for i, t in enumerate(ts[:12], 1))
            raise Miss(f"there are {len(ts)} tables: give `table`, one of {said}")
        return ts[0]
    return ts[_pick(_num(n, "table"), len(ts), "table")]


def _row(t, v, what="row") -> int:
    rows = t.rows
    try:
        return _pick(_num(v, what), len(rows), "row")
    except Miss as e:
        want = TM.canon(str(v))[0].strip().lower()
        hits = [i for i, r in enumerate(rows) if r.cells and TM.canon(r.cells[0].text)[0].strip().lower() == want]
        if len(hits) == 1:
            return hits[0]
        raise e


def _col(t, v) -> int:
    try:
        return _pick(_num(v, "column"), len(t.columns), "column")
    except Miss as e:
        want = TM.canon(str(v))[0].strip().lower()
        hits = [i for i, c in enumerate(t.rows[0].cells) if TM.canon(c.text)[0].strip().lower() == want]
        if hits:
            return hits[0]
        raise e


def _fill_cell(tc, text: str, parent) -> None:
    """The cell reads `text`, in the look its first words had."""
    ps = [x for x in tc if x.tag == P]
    first = next((p for p in ps if text_of(p)), ps[0])
    for p in ps:
        if p is not first and not _has_things(p):
            tc.remove(p)
    par = Paragraph(first, parent)
    rewrite(par, 0, len(text_of(first)), str(text))


def _total_row(t) -> bool:
    return len(t.rows) > 2 and TM.is_total(t.rows[-1].cells[0].text)


def _add_row(t, at: int | None, values: list) -> int:
    trs = [x for x in t._tbl if x.tag == TR]
    if at is None:
        at = len(trs) - 1 if _total_row(t) else len(trs)
    head = trs[0].find(f"{W('w:trPr')}/{W('w:tblHeader')}") is not None
    like = at - 1 if at > (1 if len(trs) > 1 else 0) else min(at, len(trs) - 1)
    if like == 0 and len(trs) > 1 and (head or at <= 1):
        like = 1
    tr = copy.deepcopy(trs[like])
    for x in tr.findall(f"{W('w:trPr')}/{W('w:tblHeader')}"):
        x.getparent().remove(x)
    cells = [x for x in tr if x.tag == TC]
    if len(values) > len(cells):
        raise Miss(f"the table has {len(cells)} columns, but {len(values)} values were given")
    for i, tc in enumerate(cells):
        for x in tc.findall(f"{W('w:tcPr')}/{W('w:vMerge')}"):
            if x.get(W("w:val")) == "restart":
                x.getparent().remove(x)
        for d in [d for d in tc.iter(W("w:drawing"))]:
            d.getparent().remove(d)
        _fill_cell(tc, "" if i >= len(values) or values[i] is None else str(values[i]), t._parent)
    if at < len(trs):
        trs[at].addprevious(tr)
    else:
        trs[-1].addnext(tr)
    return at


def _columns(t, at: int, values: list | None) -> None:
    """Take out column `at`, or put a new one before it when `values` are given. The table keeps its width."""
    if len({len([c for c in tr if c.tag == TC]) for tr in t._tbl if tr.tag == TR}) != 1:
        raise Miss("this table has merged cells across columns, so a column cannot be added or taken out by itself")
    grid = t._tbl.tblGrid
    cols = list(grid)
    total = sum(int(c.get(W("w:w")) or 0) for c in cols)
    if values is None:
        grid.remove(cols[at])
    else:
        twin = copy.deepcopy(cols[min(at, len(cols) - 1)])
        (cols[at].addprevious if at < len(cols) else cols[-1].addnext)(twin)
    for r, tr in enumerate(x for x in t._tbl if x.tag == TR):
        tcs = [c for c in tr if c.tag == TC]
        if values is None:
            tr.remove(tcs[at])
            continue
        tc = copy.deepcopy(tcs[max(0, at - 1)] if at else tcs[0])
        _fill_cell(tc, "" if r >= len(values) or values[r] is None else str(values[r]), t._parent)
        (tcs[at].addprevious if at < len(tcs) else tcs[-1].addnext)(tc)
    now = sum(int(c.get(W("w:w")) or 0) for c in grid)
    if not total or not now:
        return
    widths = [round(int(c.get(W("w:w"))) * total / now) for c in grid]
    for c, w in zip(grid, widths):
        c.set(W("w:w"), str(w))
    for tr in (x for x in t._tbl if x.tag == TR):
        for tc, w in zip([c for c in tr if c.tag == TC], widths):
            for x in tc.findall(f"{W('w:tcPr')}/{W('w:tcW')}"):
                x.set(W("w:w"), str(w))
                x.set(W("w:type"), "dxa")


def _pictures(doc) -> list:
    """(the picture element, the part it lies in): the body's first, then those in headers and footers."""
    out, seen = [], set()

    def add(root, part):
        for b in root.iter(W("a:blip")):
            up = b.getparent()
            while up is not None and up.tag not in (_FALLBACK, W("w:drawing")):
                up = up.getparent()
            if up is not None and up.tag == W("w:drawing") and b not in seen and b.get(W("r:embed")):
                seen.add(b)
                out.append((b, up, part))
    add(doc.element.body, doc.part)
    for sec in doc.sections:
        for hf in (sec.first_page_header, sec.header, sec.even_page_header, sec.first_page_footer, sec.footer,
                   sec.even_page_footer):
            if not hf.is_linked_to_previous:
                add(hf._element, hf.part)
    return out


def _image(resolve, path) -> str:
    if not path:
        raise Miss("give `image`: the picture file to use")
    try:
        p = resolve(str(path))
    except PermissionError:
        raise Miss(f"{str(path)[:200]} is outside the project folder. Ask the user to attach it, or to put it in the folder") from None
    if not p.is_file():
        raise Miss(f"picture file not found: {path}")
    if p.suffix.lower() in (".svg", ".webp", ".ico", ".heic", ".avif"):
        raise Miss(f"Word files here take PNG, JPG, GIF, BMP or TIFF pictures; make a PNG of {p.name} first")
    return str(p)


def _swap_picture(blip, drawing, part, image: str, width=None) -> None:
    rid, img = part.get_or_add_image(image)
    blip.set(W("r:embed"), rid)
    for x in list(blip):                                        # an SVG twin of the old picture would still be shown
        if x.tag == W("a:extLst"):
            blip.remove(x)
    fill = blip.getparent()
    for x in fill.findall(W("a:srcRect")):
        fill.remove(x)
    ext = next(iter(drawing.iter(W("wp:extent"))))
    cx = int(float(width) * 914400) if width else int(ext.get("cx"))
    cy = round(cx * img.px_height * (img.horz_dpi or 72) / (img.px_width * (img.vert_dpi or 72)))
    inner = [x for p in fill.iterancestors() if p.tag == W("pic:pic") for x in p.iter(W("a:ext")) if x.get("cx")]
    for x in (ext, *inner[:1]):
        x.set("cx", str(cx))
        x.set("cy", str(cy))


# ---- the steps ------------------------------------------------------------------------------------------------------
def _short(s: str, n: int = 90) -> str:
    s = " ".join(str(s).split())
    return s if len(s) <= n else s[:n - 3].rstrip() + "..."


def _first(text: str) -> str:
    """The first line of new text, for the person."""
    return TM.unmark(next((x for x in str(text).splitlines() if x.strip()), ""))


def _was_now(was: str, now: str) -> str:
    was, now = _short(TM.unmark(was)), _short(TM.unmark(now))
    return f'took out "{was}"' if not now else f'"{was}" is now "{now}"'


def _numbered(doc, o) -> Paragraph:
    """Paragraph number `paragraph` of the text: headings, empty lines, tables and list items are not counted."""
    body = [p for p in paragraphs(doc) if _in(p._p, TBL) is None and p.part is doc.part
            and _in(p._p, W("w:txbxContent")) is None]
    if o.get("section"):
        body = _section(body, str(o["section"]))
    full = [p for p in body if text_of(p._p).strip() and _level(p) < 0]
    text = [p for p in full if not _is_list(p)]
    n = _num(o.get("paragraph"), "paragraph")
    return text[_pick(n, len(text), "paragraph")] if len(text) >= abs(n or 0) else full[_pick(n, len(full), "paragraph")]


def _whole(par: Paragraph) -> Place:
    return Place([par], 0, len(text_of(par._p)), False)


def _target(doc, o) -> tuple[Paragraph, str]:
    """The paragraph a step names by its number or by words in it."""
    if o.get("paragraph") is not None:
        if isinstance(o["paragraph"], str) and not re.fullmatch(r"\s*-?\d+\s*|first|second|third|fourth|fifth|last", o["paragraph"].lower()):
            o = {**o, "find": o["paragraph"]}
        else:
            return _numbered(doc, o), ""
    pl, note = _one(_places(doc, o), o)
    return pl.pars[0], note


def _replace_text(doc, o) -> tuple[str, str]:
    new = str(o.get("replace") if o.get("replace") is not None else "")
    all_, note = _words(o, _places(doc, o))
    n = None if str(o.get("occurrence")).strip().lower() == "all" else _num(o.get("occurrence"), "occurrence")
    if n is not None:
        i = _pick(n, len(all_), "place")
        note += f" (place {i + 1} of {len(all_)}, in {_short(all_[i].line, 60)!r})"
        all_ = [all_[i]]
    elif len(all_) > 1:
        note += "; every place was changed: " + "; ".join(repr(_short(p.line, 45)) for p in all_[:6]) + \
            (f" and {len(all_) - 6} more" if len(all_) > 6 else "") + ". Use occurrence, table or section for one of them"
    was = all_[0].says()
    find, given = str(o.get("find")), new
    for pl in reversed(all_):
        new = TM.recase(find, given, pl.says())
        _swap_lines(doc, pl, new)
    said = _was_now(was, new) + (f" ({len(all_)} places)" if len(all_) > 1 else "")
    return f"replace_text {str(o.get('find'))[:30]!r}: {len(all_)} place(s){note}", said


def _insert(doc, o, after: bool) -> tuple[str, str]:
    text = str(o.get("text") or "")
    if not text.strip():
        raise Miss("give `text`: the new paragraph")
    style = o.get("style") or None
    _known_style(doc, style)
    par, note = _target(doc, o)
    at, near = par._p, par
    if (cell := _in(at, TC)) is not None and _in(at, W("w:txbxContent")) is None:   # next to a table, not in one of its cells
        at = [x for x in cell.iterancestors() if x.tag == TBL][-1]
        near = None
    new = _blocks(doc, text, near, par._parent, style)
    for el in new if not after else reversed(new):
        (at.addnext if after else at.addprevious)(el)
    where = "after" if after else "before"
    return f"added {len(new)} paragraph(s) {where} {_short(text_of(par._p), 60)!r}{note}", f'added "{_short(_first(text))}"'


def _known_style(doc, style) -> None:
    have = [s.name for s in doc.styles if s.type == 1]
    if style and style not in have:
        raise Miss(f"the document has no paragraph style {style[:40]!r}; leave style out or use one it has, e.g. "
                   + ", ".join(have[:8]))


def _format(doc, o) -> tuple[str, str]:
    from docx.enum.text import WD_ALIGN_PARAGRAPH as AL
    from docx.enum.text import WD_COLOR_INDEX as HI
    from docx.shared import Pt, RGBColor
    said = [k for k in ("bold", "italic", "underline", "strike", "highlight", "color", "size", "align", "style") if o.get(k) is not None]
    if not said:
        raise Miss("give what to set: bold, italic, underline, strike, highlight, color, size, align or style")
    colour = str(o.get("color") or "").lstrip("#")
    named = {"red": "C00000", "blue": "1F4E9E", "green": "2E7D32", "black": "000000", "grey": "595959", "gray": "595959",
             "orange": "C55A11", "white": "FFFFFF", "purple": "5B2C83", "navy": "14304F", "yellow": "BF9000"}
    colour = named.get(colour.lower(), colour)
    if colour and not re.fullmatch(r"[0-9A-Fa-f]{6}", colour):
        raise Miss(f"`color` must be a hex colour like 1F4E9E, but it was {str(o['color'])[:20]!r}")
    _known_style(doc, o.get("style"))
    all_ = _places(doc, o)
    if o.get("occurrence") is not None and str(o["occurrence"]).lower() != "all":
        all_ = [_one(all_, o)[0]]
    for pl in reversed(all_):
        for i, par in enumerate(pl.pars):
            a = pl.a if i == 0 else 0
            b = pl.b if i == len(pl.pars) - 1 else len(text_of(par._p))
            if o.get("style"):
                par.style = o["style"]
            if o.get("align"):
                al = {"left": AL.LEFT, "right": AL.RIGHT, "center": AL.CENTER, "centre": AL.CENTER, "justify": AL.JUSTIFY}
                if str(o["align"]).lower() not in al:
                    raise Miss("`align` is left, right, center or justify")
                par.alignment = al[str(o["align"]).lower()]
            if not {"bold", "italic", "underline", "strike", "highlight", "color", "size"} & set(said):
                continue
            for r in runs_in(par._p, a, b):
                f = Run(r, par).font
                for k in ("bold", "italic", "underline", "strike"):
                    if o.get(k) is not None:
                        setattr(f, k, bool(o[k]))
                if o.get("highlight") is not None:
                    f.highlight_color = HI.YELLOW if o["highlight"] else None
                if colour:
                    f.color.rgb = RGBColor.from_string(colour.upper())
                if o.get("size"):
                    f.size = Pt(float(re.sub(r"[^\d.]", "", str(o["size"])) or 11))
            _twin(par._p)
    what = ", ".join(k if o[k] is True else f"{k} {o[k]}" for k in said)
    was = _short(all_[0].says(), 60)
    return f"format_text {was!r}: {len(all_)} place(s), {what}", f'"{was}": {what}'


def _comment(doc, o) -> tuple[str, str]:
    pl, note = _one(_places(doc, o), o)
    par = pl.pars[0]
    b = pl.b if len(pl.pars) == 1 else len(text_of(par._p))
    rs = runs_in(par._p, pl.a, b)
    if not rs:
        raise Miss(f"comment anchor not found: {str(o.get('find'))[:40]!r}")
    if len({r.getparent() for r in rs}) > 1 or rs[0].getparent() is not par._p:
        rs = [r._r for r in par.runs]                           # words in a link or an insertion: the whole paragraph
    doc.add_comment([Run(r, par) for r in rs], text=str(o.get("text") or ""), author=o.get("author") or "meshpool")
    return f"added a comment{note}", f'added a comment on "{_short(pl.says(), 60)}"'


def _track(doc, o, tracked) -> tuple[str, str]:
    """A real Word revision at each place (tracked_insert_after: the first)."""
    op, new, mine = o["op"], str(o.get("replace") if o["op"] == "tracked_replace" else o.get("text") or ""), set()
    places, note = _words(o, _places(doc, o))
    n = _num(o.get("occurrence"), "occurrence")
    if n is not None:
        places = [places[_pick(n, len(places), "place")]]
    elif op == "tracked_insert_after":
        places = places[:1]
    was, done, given = places[0].says(), 0, new
    for pl in reversed(places):
        if len(pl.pars) > 1:
            continue
        p, text = pl.pars[0], text_of(pl.pars[0]._p)
        if op == "tracked_replace":
            new = TM.recase(str(o.get("find")), given, pl.says())
        cuts = [(pl.a, pl.b, new)]
        if op == "tracked_replace" and len(text[pl.a:pl.b].split()) >= 6:       # a long passage sent back: its changes only
            cuts = [(pl.a + a, pl.a + b, s) for a, b, s in TM.pieces(text[pl.a:pl.b], TM.spans(new)[0])]
        got = False
        for a, b, s in reversed(cuts):
            step_ = op
            if a == b:                                          # words put in: after the character before them
                a, step_ = (a - 1, "tracked_insert_after") if a else (a, "")
            if not step_:
                a, b, s, step_ = 0, 1, s + text[:1], "tracked_replace"
            for r in runs_in(p._p, a, b):
                _alone(r)
            find = text[a:b]
            nth = sum(text.startswith(find, i) for i in range(a))
            got = tracked([p], step_, find, s, o.get("author") or "meshpool", mine, nth) or got
        done += got
    if not done:
        raise Miss(f"{str(o.get('find'))[:40]!r} not found inside one piece of formatted text (use a shorter phrase)")
    said = f'added "{_short(new)}"' if op == "tracked_insert_after" else _was_now(was, "" if op == "tracked_delete" else new)
    return f"{op} {str(o.get('find'))[:30]!r}: tracked change in {done} place(s){note}", said + ", as a tracked change"


def _tracked_lines(doc, o) -> tuple[str, str]:
    """New paragraphs after the one with `find`, as Word tracks them: the words and each paragraph's end are insertions."""
    import datetime as _dt
    par, note = _target(doc, o)
    new = [x for x in _blocks(doc, str(o["text"]), par, par._parent) if x.tag == P]
    if not new:
        raise Miss("a table cannot be added as a tracked change: use insert_after")
    ids = [int(x.get(W("w:id")) or 0) for x in doc.element.body.iter(W("w:ins"), W("w:del")) if (x.get(W("w:id")) or "0").isdigit()]
    n, stamp = max([1000, *ids]), _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    def ins():
        nonlocal n
        n += 1
        e = OxmlElement("w:ins")
        for k, v in (("w:id", str(n)), ("w:author", o.get("author") or "meshpool"), ("w:date", stamp)):
            e.set(W(k), v)
        return e
    at = par._p
    for p in new:
        for r in [x for x in p if x.tag == R]:
            box = ins()
            r.addprevious(box)
            box.append(r)
        pPr = p.find(PPR)
        if pPr is None:
            pPr = OxmlElement("w:pPr")
            p.insert(0, pPr)
        rPr = pPr.find(RPR)
        if rPr is None:
            rPr = OxmlElement("w:rPr")
            late = next((x for x in pPr if x.tag in (W("w:sectPr"), W("w:pPrChange"))), None)
            (pPr.append if late is None else late.addprevious)(rPr)
        rPr.insert(0, ins())
        at.addnext(p)
        at = p
    return (f"tracked_insert_after {str(o.get('find'))[:30]!r}: {len(new)} new paragraph(s) as a tracked change{note}",
            f'added "{_short(_first(o["text"]))}", as a tracked change')


_BOX_OFF, _BOX_ON = "\u2610\u25a1\u25fb", "\u2611\u2612"
_W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"


def _tick(doc, o) -> tuple[str, str]:
    """Tick (or with value false, clear) the box that belongs to the words `find`: a content control, an old form field
    or a box typed as a sign. The one before the words, else the first after them, else the one in the same table row."""
    pl, note = _one(_places(doc, o), o)
    on = str(o.get("value") if o.get("value") is not None else True).strip().lower() not in ("false", "no", "off", "0", "unchecked")
    p = pl.pars[0]._p
    boxes, seen = [], 0                                         # (place in the paragraph's text, element or None)
    for c, el, i in atoms(p):
        sdt = next((a for a in el.iterancestors(W("w:sdt")) if a.find(f"{W('w:sdtPr')}/{_W14}checkbox") is not None), None)
        if sdt is not None or c in _BOX_OFF + _BOX_ON:
            boxes.append((seen, sdt, el, i))
        seen += 1
    before = [b for b in boxes if b[0] < pl.a]
    pick = before[-1] if before else next((b for b in boxes if b[0] >= pl.b), None)
    old = p.findall(f".//{W('w:ffData')}/{W('w:checkBox')}")
    if pick is None and not old:
        row = next(p.iterancestors(TR), None)
        for q in row.iter(P) if row is not None else ():
            sdt = next((x for x in q.iter(W("w:sdt")) if x.find(f"{W('w:sdtPr')}/{_W14}checkbox") is not None), None)
            sign = next(((el, i) for c, el, i in atoms(q) if c in _BOX_OFF + _BOX_ON), None)
            old = old or q.findall(f".//{W('w:ffData')}/{W('w:checkBox')}")
            if sdt is not None or sign:
                pick = (0, sdt, *(sign or (None, 0)))
                break
    if pick is not None:
        _at, sdt, el, i = pick
        sign = "\u2612" if on else "\u2610"
        if sdt is not None:
            box = sdt.find(f"{W('w:sdtPr')}/{_W14}checkbox")
            now = box.find(_W14 + "checked")
            if now is None:
                now = box.makeelement(_W14 + "checked", {})
                box.insert(0, now)
            now.set(_W14 + "val", "1" if on else "0")
            code = box.find(_W14 + ("checkedState" if on else "uncheckedState"))
            if code is not None and re.fullmatch(r"[0-9A-Fa-f]{4,5}", code.get(_W14 + "val") or ""):
                sign = chr(int(code.get(_W14 + "val"), 16))
            t = next((x for x in sdt.iter(T)), None)
            if t is not None:
                t.text = sign
            else:
                sym = next((x for x in sdt.iter(W("w:sym"))), None)
                if sym is not None:
                    sym.set(W("w:char"), f"{ord(sign):04X}")
        elif el is not None:
            t = el.text or ""
            el.text = t[:i] + sign + t[i + 1:]
    elif old:
        box = old[0]
        now = box.find(W("w:checked"))
        if now is None:
            now = OxmlElement("w:checked")
            box.append(now)
        now.set(W("w:val"), "1" if on else "0")
    else:
        raise Miss(f"there is no box to tick by {_short(pl.says(), 40)!r}")
    return f"{'ticked' if on else 'cleared'} the box by {_short(pl.says(), 40)!r}{note}", \
        f'{"ticked" if on else "cleared"} the box "{_short(pl.says())}"'


def step(doc, o: dict, resolve, tracked) -> tuple[str, str]:
    """Run one step (its names already read by `names`) on `doc`: (what was done for the model, the change in words for
    the person). Miss when it cannot run."""
    op = o["op"]
    if op not in OPS:
        raise Miss(f"unknown op {op!r} (" + ", ".join(OPS) + ")")
    odd = [k for k in o if k not in _CHATTER and k not in OPS[op].split() and o[k] not in (None, "")]
    if odd and op in ("replace_text", "tracked_replace", "tracked_delete", "delete_paragraph", "format_text") and \
            o.get("occurrence") is None and len(_places(doc, o)) > 1:
        raise Miss(f"it has no field {odd[0]!r}, and the text stands in {len(_places(doc, o))} places. To change one of "
                   "them give occurrence (1 for the first), table or section")
    did, said = _run(doc, op, o, resolve, tracked)
    return did + (f" (ignored, not a field of {op}: {', '.join(odd)})" if odd else ""), said


def _run(doc, op, o, resolve, tracked) -> tuple[str, str]:
    if op == "replace_text":
        return _replace_text(doc, o)
    if op == "tracked_insert_after" and "\n" in str(o.get("text") or "").strip("\r") and str(o["text"]).strip():
        return _tracked_lines(doc, o)
    if op.startswith("tracked_"):
        return _track(doc, o, tracked)
    if op == "check_box":
        return _tick(doc, o)
    if op == "add_comment":
        return _comment(doc, o)
    if op == "format_text":
        return _format(doc, o)
    if op in ("insert_after", "insert_before"):
        return _insert(doc, o, op == "insert_after")
    if op == "append_paragraph":
        _known_style(doc, o.get("style"))
        text = str(o.get("text") or "")
        body = doc.element.body
        ends = [x for x in body if x.tag in (P, TBL)]
        near = Paragraph(ends[-1], doc._body) if ends and ends[-1].tag == P and text_of(ends[-1]).strip() else None
        if near is not None and _is_list(near) and not re.match(r"\s*(?:[-*+\u2022]|\d{1,3}[.)])\s", text):
            near = None
        new = _blocks(doc, text, near, doc._body, o.get("style") or None) or [OxmlElement("w:p")]
        for el in new:
            if ends:
                ends[-1].addnext(el)
            else:
                body.insert(0, el)
            ends = [el]
        return "appended a paragraph", f'added "{_short(TM.unmark(text))}" at the end'
    if op in ("set_paragraph", "delete_paragraph"):
        par, note = _target(doc, o)
        was = text_of(par._p)
        new = "" if op == "delete_paragraph" else str(o.get("text") or "")
        if op == "set_paragraph" and not new.strip():
            raise Miss("give `text`: what the paragraph should read (delete_paragraph takes one out)")
        _swap_lines(doc, _whole(par), new)
        return (f"deleted the paragraph {_short(was, 60)!r}{note}" if not new else
                f"paragraph {_short(was, 60)!r} rewritten{note}"), _was_now(was, new)
    if op in ("set_table_cell", "add_table_row", "delete_table_row", "add_table_column", "delete_table_column"):
        t = _table(doc, o.get("table"))
        if op == "set_table_cell":
            if o.get("row") is None or o.get("column") is None:
                raise Miss("give `row` and `column`, counted from 1 (the header row is row 1), or their labels")
            r, c = _row(t, o["row"]), _col(t, o["column"])
            cell = t.cell(r, c)
            was = cell.text
            _fill_cell(cell._tc, str(o.get("text") if o.get("text") is not None else ""), t._parent)
            return (f"table cell row {r + 1}, column {c + 1} ({_short(t.cell(r, 0).text, 30)}) set, it was {_short(was, 40)!r}",
                    f'"{_short(was)}" is now "{_short(cell.text)}" in the table' if was else f'put "{_short(cell.text)}" in the table')
        if op == "add_table_row":
            vals = o.get("values") or []
            if len(vals) == 1 and isinstance(vals[0], list):
                vals = vals[0]
            n = _num(o.get("row"), "row")
            at = _add_row(t, None if n is None else n - 1 if 1 <= n <= len(t.rows) else None, vals)
            return f"added row {at + 1} to the table", "added the row " + _short(" | ".join("" if v is None else str(v) for v in vals))
        if op == "delete_table_row":
            r = _row(t, o.get("row"))
            tr = t.rows[r]._tr
            was = " | ".join(dict.fromkeys(c.text.strip() for c in t.rows[r].cells))
            if len(t.rows) == 1:
                raise Miss("it is the table's only row")
            tr.getparent().remove(tr)
            return f"deleted row {r + 1} of the table ({_short(was, 60)})", f'took the row "{_short(was)}" out of the table'
        if op == "add_table_column":
            n = _num(o.get("column"), "column")
            at = n - 1 if n and 1 <= n <= len(t.columns) else len(t.columns)
            _columns(t, at, o.get("values") or [])
            return f"added column {at + 1} to the table", f'added the column "{_short((o.get("values") or [""])[0])}" to the table'
        c = _col(t, o.get("column"))
        was = t.cell(0, c).text
        _columns(t, c, None)
        return f"deleted column {c + 1} ({_short(was, 40)}) of the table", f'took the column "{_short(was)}" out of the table'
    if op == "insert_picture":
        from docx.shared import Inches
        image = _image(resolve, o.get("image"))
        at, after = None, False
        if o.get("find"):
            at, after = _target(doc, o)[0]._p, True
        else:
            at = next((x for x in doc.element.body if x.tag in (P, TBL)), None)
        par = Paragraph(OxmlElement("w:p"), doc._body)
        if at is None:
            doc.element.body.insert(0, par._p)
        else:
            (at.addnext if after else at.addprevious)(par._p)
        sec = doc.sections[0]
        room = (sec.page_width - sec.left_margin - sec.right_margin) / 914400
        shape = par.add_run().add_picture(image)
        w = min(float(o["width"]) if o.get("width") else min(shape.width / 914400, 1.6 if not after else room), room)
        shape.height, shape.width = round(shape.height * Inches(w) / shape.width), Inches(w)
        return "added the picture", f"added the picture {image.replace(chr(92), '/').rsplit('/', 1)[-1]}"
    pics = _pictures(doc)
    if not pics:
        raise Miss("the document has no picture" + ("; use insert_picture{image, find}" if op == "replace_picture" else ""))
    n = _num(o.get("picture"), "picture")
    if n is None and len(pics) > 1:
        raise Miss(f"there are {len(pics)} pictures: give `picture`, counted from 1 in reading order")
    i = _pick(n or 1, len(pics), "picture")
    blip, drawing, part = pics[i]
    if op == "replace_picture":
        image = _image(resolve, o.get("image"))
        _swap_picture(blip, drawing, part, image, o.get("width"))
        return f"picture {i + 1} replaced, as wide as it was", f"the picture is now {image.replace(chr(92), '/').rsplit('/', 1)[-1]}"
    run = drawing.getparent()
    run.remove(drawing)
    p = _in(run, P)
    _prune(run)
    if p is not None:
        _drop(p)
    return f"picture {i + 1} taken out", "took the picture out"
