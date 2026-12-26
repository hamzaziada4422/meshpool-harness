"""The Word steps of edit_office_file: changing a file somebody else made, in that file's own look. New text is
Markdown, written by agent/doc_word.py; tables, rows and columns count from 1, as a person counts them."""
from __future__ import annotations

import copy
import re

from meshpool_harness.agent import word_text as WT

OPS = ("replace_text{find,replace,occurrence?: 2 for the second place only,whole_word?,tracked?}, set_paragraph{find or paragraph: "
       "its number,text}, insert_after{find,text}, insert_before{find,text}, append_paragraph{text}, "
       "delete_paragraph{find}, delete_section{find: its heading}, format_text{find,bold,italic,underline,strike,color,highlight,size,"
       "font,style,align}, add_picture{path,find?,text: caption}, replace_picture{picture: its number,image}, delete_picture{picture}, set_table_cell{table,row,column,text}, "
       "add_row{table,values}, delete_rows{table,row,count}, add_column{table,column?,values: from the top}, delete_column{table,column}, check_box{find,checked?}, fill_form{fields:{label: value}}, "
       "add_comment{find,text}, tracked_replace{find,replace}, tracked_delete{find}, tracked_insert_after{find,text}. "
       "`text` is Markdown; tables, rows and columns count from 1")
ALIASES = {"replace": "replace_text", "find_replace": "replace_text", "find_and_replace": "replace_text",
           "delete_text": "replace_text", "remove_text": "replace_text",
           "insert_paragraph_after": "insert_after", "add_paragraph_after": "insert_after", "insert_text_after": "insert_after",
           "insert_paragraph": "insert_after", "insert_paragraph_before": "insert_before", "insert_text_before": "insert_before",
           "add_paragraph": "append_paragraph", "append": "append_paragraph", "append_text": "append_paragraph",
           "remove_paragraph": "delete_paragraph", "remove_section": "delete_section", "format": "format_text",
           "set_format": "format_text", "insert_picture": "add_picture", "add_image": "add_picture", "insert_image": "add_picture",
           "set_cell": "set_table_cell", "fill_cell": "set_table_cell", "add_table_row": "add_row", "insert_row": "add_row",
           "delete_row": "delete_rows", "remove_row": "delete_rows", "delete_table_row": "delete_rows",
           "swap_picture": "replace_picture", "replace_image": "replace_picture", "remove_picture": "delete_picture",
           "insert_column": "add_column", "remove_column": "delete_column", "change_paragraph": "set_paragraph", "check": "check_box", "tick_box": "check_box",
           "checkbox": "check_box", "set_checkbox": "check_box", "fill_field": "fill_form", "fill_fields": "fill_form"}
TRUE = (True, "true", "yes", 1, "1")
FALSE = (False, "false", "no", 0, "0")
_TRACKS = {"insert_after", "insert_before", "append_paragraph", "delete_paragraph", "delete_section", "add_picture", "set_table_cell",
           "add_row", "delete_rows"}
_TOTAL = re.compile(r"(?i)^\s*(?:sub-?total|grand total|total|totals|sum|الإجمالي|الاجمالي|إجمالي|اجمالي|المجموع|مجموع)\b")


class NotDone(Exception):
    """A step that could not run; its text says why, for the model."""


def _tags(*names):
    from docx.oxml.ns import qn
    return [qn(f"w:{n}") for n in names]


def _tag(name):
    from docx.oxml.ns import qn
    return qn(f"w:{name}")


def _flag(o: dict, name: str) -> bool:
    return o.get(name) in TRUE


def _nth(o: dict) -> int:
    """Which of several equal places a step means ("not that one, the other one"), from 1; 0 when it does not say."""
    n = str(o.get("occurrence") or "").strip()
    return int(n) if n.isdigit() else 0


def replace(paragraphs, find: str, new: str, cut: list | None = None, only: int = 0) -> int:
    """Replace every place in Word or PowerPoint paragraphs, in the look of the text that was there. `cut`: takes the
    longer words and figures `find` stands inside ("EBITD" in "EBITDA", "5%" in "12.5%"), which are left alone (Edita,
    0.0.29: 43 places were changed inside a word and cost a 15-minute rebuild); None: they are changed too. `only`: the
    one place that is meant, counted from 1 in the order a reader meets them; 0 is every place."""
    find = str(find or "")
    word = [pp for pp in paragraphs if hasattr(pp, "_p") and pp._p.tag == _tag("p")]
    texts = [WT.text_of(pp._p) if word else "".join(r.text for r in pp.runs) for pp in paragraphs]
    hunt, n = WT.Finder(find, texts), 0
    if not hunt:
        return 0
    seen = 0
    for pp, text in zip(paragraphs, texts):
        places = []
        for a, b in hunt.all(text):
            if cut is not None and (longer := WT.cut_word(text, a, b)):
                cut.append(longer)
                continue
            seen += 1
            if only in (0, seen):
                places.append((a, b))
        for a, b in reversed(places):
            if word:
                put = new
                if not new and a and text[a - 1] == " " and (b == len(text) or text[b] in " .,;:!?)"):
                    a -= 1                                 # "the red car" without "red" has one space, not two
                WT.put(pp._p, a, b, put)
                n += not any(x.tag.endswith("}Fallback") for x in pp._p.iterancestors())     # a text box is there twice
            else:
                _slide_put(pp, a, b, new)
                n += 1
    return n


def in_longer(op: str, find: str, cut: list) -> str:
    """The answer when `find` stands only inside longer words or figures."""
    return (f"{op} {find[:30]!r} not run: it sits inside the longer word {cut[0]!r}. Use the whole word, or "
            "whole_word=false to change part of a word")


def left_alone(cut: list | None) -> str:
    """What is said about the longer words and figures an edit left alone; "" when there were none."""
    names = list(dict.fromkeys(cut or ()))
    more = f" and {len(names) - 8} more" if len(names) > 8 else ""
    return f" (left as it is inside {', '.join(map(repr, names[:8]))}{more})" if names else ""


def _slide_put(pp, a: int, b: int, new: str) -> None:
    pos, first = 0, True
    for r in list(pp.runs):
        t = r.text
        i, j = max(a, pos), min(b, pos + len(t))
        if i < j:
            r.text = t[:i - pos] + (new if first else "") + t[j - pos:]
            first = False
        pos += len(t)


class Editor:
    """One edit_office_file call on one document. paragraphs(): every paragraph once, headers included."""

    def __init__(self, doc, paragraphs, picture, docstyle, image=None):
        self.doc, self.paragraphs, self.picture, self.DS = doc, lambda: paragraphs(doc), picture, docstyle
        self.image = image                                 # the picture file a step names, or an error saying why not
        self.done: list[str] = []
        self.errors: list[str] = []

    def run(self, operations: list) -> None:
        for o in operations:
            op = str(o.get("op") or "")
            op = ALIASES.get(op.strip().lower(), op.strip())
            if op == "replace_text" and _flag(o, "tracked"):
                op = "tracked_replace"                     # replace_text{tracked: true} asks for a tracked change
            if op == "add_comment" and not o.get("find") and o.get("cell"):
                o = {**o, "find": o["cell"]}
            fn = getattr(self, f"_op_{op}", None)
            if fn is None:
                self.errors.append(f"unknown op {op!r}. Word steps: {OPS}")
                continue
            try:
                said = fn(o)
                if _flag(o, "tracked") and "tracked" not in said:
                    said += (" (as a tracked change)" if op in _TRACKS else ". This was changed directly: a step "
                             f"of this kind ({op}) is not kept as a tracked change")
                self.done.append(said)
            except NotDone as e:
                self.errors.append(f"{op}: {e}" if not str(e).startswith((op, "text not found", "comment anchor")) else str(e))

    # ---- finding -----------------------------------------------------------------------------------------------
    @staticmethod
    def _find(o: dict) -> str:
        return str(next((o[k] for k in ("find", "after", "before", "anchor", "label", "heading") if isinstance(o.get(k), str) and o[k].strip()), ""))

    def _missing(self, find: str, lead: str = "text not found") -> str:
        near = WT.nearest(find, [WT.text_of(p._p) for p in self.paragraphs()])
        why = ""
        if "\n" in find.strip():
            why = ". `find` must lie in one paragraph: make one step for each"
        return f"{lead}: {find[:60]!r}" + (f". The nearest text in the file is {near!r}" if near else "") + why

    def _anchor(self, o: dict, body: bool = False, sure: bool = False):
        """The paragraph a step names by some of its text: the one that is only this text (a heading) before one that
        mentions it. sure: the step removes it, so two that fit equally well are asked about, not guessed."""
        find = self._find(o)
        if not find:
            raise NotDone("it needs `find`: some text of the paragraph it is about")
        ps = [p for p in self.paragraphs() if not body or p.part is self.doc.part]
        texts = [WT.text_of(p._p) for p in ps]
        hunt = WT.Finder(find, texts, fold=True)
        hits = [(p, t) for p, t in zip(ps, texts) if hunt and hunt.next(t)]
        if not hits:
            raise NotDone(self._missing(find))
        if n := _nth(o):
            if n > len(hits):
                raise NotDone(f"{find[:60]!r} is in {len(hits)} paragraph(s), so there is no number {n}")
            return hits[n - 1][0]
        exact = WT.Finder(find, texts) if sure else None
        if sure and not any(exact and exact.next(t) or WT.even(t, True)[0].startswith(WT.even(hunt.what, True)[0]) for _, t in hits):
            raise NotDone(f"{find[:60]!r} is not there in these letters, so nothing was removed. The nearest is in "
                          f"{hits[0][1].strip()[:90]!r}: quote it as it is written")      # "Rose" is not in "Prices rose"
        whole = [p for p, t in hits if hunt.next(t) and WT.even(t, True)[0].strip(" :") == WT.even(hunt.what, True)[0].strip(" :")]
        if sure and len(whole) != 1 and len(hits) > 1:
            raise NotDone(f"{find[:60]!r} is in {len(hits)} paragraphs, so nothing was removed. Quote more of the one that is "
                          "meant: " + "; ".join(repr(t.strip()[:70]) for _, t in hits[:4]))
        return whole[0] if whole else hits[0][0]

    # ---- what a paragraph is -----------------------------------------------------------------------------------
    def _is_head(self, p) -> bool:
        name = (p.style.name if p.style is not None else "") or ""
        if re.match(r"(?i)(?:heading \d|title|subtitle|toc heading)", name):
            return True
        t = WT.text_of(p._p).strip()                       # a short bold line over plain text: how most people make one
        if not t or len(t) > 80 or t[-1] in ".,;" or self._list(p):
            return False
        rs = [r for r in WT.runs(p._p) if WT.run_text(r).strip()]
        return bool(rs) and all(self._bold(r, p) for r in rs) and _tag("tc") not in {x.tag for x in p._p.iterancestors()}

    @staticmethod
    def _bold(r, p) -> bool:
        from docx.text.run import Run
        b = Run(r, p).bold
        return bool(p.style is not None and p.style.font.bold) if b is None else b

    def _level(self, p) -> int:
        m = re.match(r"(?i)heading (\d)", (p.style.name if p.style is not None else "") or "")
        return int(m.group(1)) if m else 1 if re.match(r"(?i)title", p.style.name or "") else 9

    def _list(self, p):
        from meshpool_harness.agent import doc_word as DW
        try:
            return DW.list_of(self.doc, p)
        except (KeyError, AttributeError, ValueError):
            return None

    def _blank(self, p_el) -> bool:
        return not WT.text_of(p_el).strip() and not any(p_el.iter(*_tags("drawing", "pict", "object", "sectPr", "br", "sdt")))

    def _body_like(self, near=None, back: bool = False):
        """The paragraph new body text should look like: the closest plain one after `near` (or before it)."""
        ps = [p for p in self.doc.paragraphs]
        k = next((i for i, p in enumerate(ps) if near is not None and p._p is near._p), len(ps) if near is None else 0)
        after, before = ps[k + 1:], ps[:k][::-1]
        for p in (before + after if back or near is None else after + before):
            if WT.text_of(p._p).strip() and not self._is_head(p) and not self._list(p):
                name = (p.style.name or "") if p.style is not None else ""
                if not re.match(r"(?i)(?:caption|quote|toc|header|footer)", name):
                    return p
        return None

    @staticmethod
    def _look_of(p):
        """(pPr, rPr) of a paragraph, without what belongs to it alone."""
        if p is None:
            return None
        ppr = copy.deepcopy(p._p.pPr) if p._p.pPr is not None else None
        for el in list(ppr) if ppr is not None else []:
            if el.tag in _tags("sectPr", "keepNext", "pageBreakBefore", "pPrChange", "outlineLvl", "framePr"):
                ppr.remove(el)
            elif el.tag == _tag("rPr"):
                for x in [x for x in el if x.tag in _tags("ins", "del", "moveFrom", "moveTo")]:
                    el.remove(x)
        first = next((r for r in WT.runs(p._p) if WT.run_text(r).strip()), None)
        rpr = first.find(_tag("rPr")) if first is not None else None
        rpr = copy.deepcopy(rpr) if rpr is not None else None
        return ppr, rpr

    # ---- writing new blocks ------------------------------------------------------------------------------------
    def _room(self, p=None) -> float:
        """The width new text has, in points: the cell's, else the page's between its margins."""
        cell = next((x for x in p._p.iterancestors(_tag("tc"))), None) if p is not None else None
        if cell is not None:
            w = cell.find(f"{_tag('tcPr')}/{_tag('tcW')}")
            if w is not None and w.get(_tag("type")) == "dxa":
                return max(40.0, int(float(w.get(_tag("w")) or 0)) / 20 - 11)
        s = self.doc.sections[-1]
        try:
            return max(120.0, (s.page_width - s.left_margin - s.right_margin) / 12700)
        except TypeError:
            return 451.0

    def _write(self, text: str, anchor=None, before: bool = False, model=None, like_list=None, style: str | None = None,
               tracked: bool = False, author: str = "meshpool") -> list:
        """Markdown as new paragraphs and tables next to `anchor` (or at the end); the new elements."""
        from docx.text.paragraph import Paragraph
        from meshpool_harness import mdblocks as M
        from meshpool_harness.agent import doc_word as DW
        text = str(text).replace("\r\n", "\n").strip("\n")
        typed = anchor if anchor is not None else model
        clause = r"\(?(?:\d+|[a-zA-Z]|[ivxIVX]+)"
        if typed is not None and not self._list(typed) and re.match(rf"\s*{clause}[.)]\s", WT.text_of(typed._p)):
            text = re.sub(rf"(?m)^(\s*{clause})([.)])(?=\s)", r"\1\\\2", text)       # numbers typed by hand go on typed by hand
        elif like_list is not None and (self._list(like_list) or (0, 0, ""))[2] == "number":
            text = re.sub(rf"(?m)^{clause}[.)]\s+", "1. ", text)                    # "c. Keep a record" joins a list Word numbers
        blocks, refs = M.read(text)
        if not blocks:
            raise NotDone("it has no `text` to add")
        used = {self._level(p) for p in self.doc.paragraphs if re.match(r"(?i)heading \d", (p.style.name if p.style is not None else "") or "")}
        for b in blocks:                                   # "## 3A" beside headings read_document shows as "## 3": the same level
            if b.kind == "heading" and used and b.level > max(used):
                b.level -= 1
        body = self.doc.element.body
        room, left = self._room(anchor), []
        w = DW.Writer(self.doc, refs, lambda d, alt, src: self.picture(d, alt, src, room / 72 * 25.4, 180), room, self.DS,
                      like=self._look_of(model), like_list=like_list, house=False)
        n = len([x for x in body if x.tag != _tag("sectPr")])
        w.write(blocks)
        new = [x for x in body if x.tag != _tag("sectPr")][n:]
        left += w.left_out
        if left and not new:
            raise NotDone("the picture was not added: " + "; ".join(left))
        fake = self._fake_head() if any(b.kind == "heading" for b in blocks) else None
        old = next((t for t in self.doc.tables if t._tbl not in new), None)
        for el in new:
            if el.tag == _tag("tbl"):
                st = old._tbl.tblPr.find(_tag("tblStyle")) if old is not None else None
                if st is not None and el.tblPr.find(_tag("tblStyle")) is not None:
                    el.tblPr.find(_tag("tblStyle")).set(_tag("val"), st.get(_tag("val")))
                continue
            p = Paragraph(el, self.doc._body)
            if style:
                p.style = style
            elif fake is not None and re.match(r"Heading \d", p.style.name or ""):
                look = self._look_of(fake)
                txt = p.text
                for ch in list(el):
                    el.remove(ch)
                if look[0] is not None:
                    el.append(look[0])
                r = p.add_run(txt)
                if look[1] is not None:
                    r._r.insert(0, look[1])
                r.bold = True
        if anchor is not None:
            self._place(new, anchor, before)
        self._from_right(new)
        if tracked:
            for el in new:
                _mark_new(el, author)
        if left:
            self.errors.append("picture left out: " + "; ".join(left))
        return new

    def _fake_head(self):
        """A bold line used as a heading, when the file has no heading styles of its own in use."""
        ps = self.doc.paragraphs
        if any(re.match(r"(?i)heading \d", (p.style.name if p.style is not None else "") or "") and p.text.strip()
               and p._p.getnext() is not None for p in ps[:-1] if not self._new_head(p)):
            return None
        return next((p for p in ps if self._is_head(p) and not re.match(r"(?i)heading \d|title|subtitle", p.style.name or "")
                     and p.alignment in (None, 0)), None)

    def _new_head(self, p) -> bool:
        return p._p in getattr(self, "_fresh", ())

    def _place(self, new: list, anchor, before: bool) -> None:
        target = anchor._p
        while target.getparent().tag == _tag("sdtContent") and len(target.getparent()) == 1:
            target = target.getparent().getparent()        # a control that holds this one paragraph: beside it, not in it
        if anchor.part is not self.doc.part:
            for el in new:                                 # a link's address is kept in the body's part only
                for h in list(el.iter(_tag("hyperlink"))):
                    for r in list(h):
                        h.addprevious(r)
                    h.getparent().remove(h)
        sect = anchor._p.pPr.find(_tag("sectPr")) if anchor._p.pPr is not None else None
        for el in (new if before else reversed(new)):
            (target.addprevious if before else target.addnext)(el)
        if sect is not None and not before and new[-1].tag == _tag("p"):
            new[-1].get_or_add_pPr().append(sect)          # the section ends after the new text, not before it
        cell = target.getparent()
        if cell.tag == _tag("tc") and cell[-1].tag == _tag("tbl"):
            from docx.oxml import OxmlElement
            cell.append(OxmlElement("w:p"))                # Word needs a paragraph after a table in a cell

    def _turn(self, ps: list) -> None:
        """Paragraphs whose new words read from the right, and that do not stand so yet."""
        self._from_right([p._p for p in ps if p._p.find(f"{_tag('pPr')}/{_tag('bidi')}") is None])

    def _from_right(self, new: list) -> None:
        from docx.table import Table
        from docx.text.paragraph import Paragraph
        from meshpool_harness import rtl as RTL
        if not self.DS:
            return
        for el in new:
            if el.tag == _tag("tbl"):
                t = Table(el, self.doc._body)
                if RTL.is_rtl(" ".join(c.text for r in t.rows for c in r.cells)):
                    self.DS.rtl_table(t)
            elif RTL.is_rtl(WT.text_of(el)):
                self.DS.rtl_paragraph(Paragraph(el, self.doc._body))

    # ---- the steps: text ---------------------------------------------------------------------------------------
    def _op_replace_text(self, o: dict) -> str:
        find, new = str(o.get("find") or ""), str(o.get("replace", o.get("text", "")) or "")
        ps = self.paragraphs()
        cut = None if o.get("whole_word") in FALSE else []
        texts = [WT.text_of(p._p) for p in ps]
        find, new = WT.without_lead(find, new, texts)
        hunt, only = WT.Finder(find, texts), _nth(o)
        if not hunt and "\n" in find.strip():
            return self._replace_lines(ps, texts, find, new)
        if not hunt:
            raise NotDone(self._missing(find) if find else "it needs `find`")
        whole = [p for p, t in zip(ps, texts) if (h := hunt.next(t)) and not t[:h[0]].strip() and not t[h[1]:].strip()]
        n = replace(ps, find, new, cut, only)
        if not n and cut and not only:
            raise NotDone(in_longer("replace_text", find, cut))
        if not n:
            raise NotDone(f"{find[:60]!r} is there {sum(len(hunt.all(t)) for t in texts) - len(cut or ())} time(s), so there is no number {only}")
        whole = [p for p in whole if not only or not WT.text_of(p._p).strip()]
        self._turn([p for p, t in zip(ps, texts) if WT.text_of(p._p) != t])
        kept: list[str] = []
        for p in whole:
            if not new.strip():
                if has := WT.holds(p._p):                  # only the words were asked about: a picture or page break stays
                    kept += has
                else:
                    self._remove(p._p)                     # no empty bullet or line where the text was
        near = WT.Finder(WT.even(find)[0], [WT.even(t)[0] for t in texts]) if hunt.way == "exact" else None
        more = sum(len(near.all(WT.even(t)[0])) for t in texts) - sum(len(hunt.all(t)) for t in texts) if near else 0
        return (f"replace_text {find[:30]!r}: {n} place(s)" + left_alone(cut) + (f" (what stood beside the text was kept: {_count(kept)})" if kept else "") +
                (f" ({more} more with other quote marks, dashes or spaces were left as they are)" if more > 0 else ""))

    def _replace_lines(self, ps: list, texts: list, find: str, new: str) -> str:
        """`find` runs over paragraphs that stand one after the other: each is changed where it stands."""
        want = [WT.even(x)[0].strip() for x in find.split("\n") if x.strip()]
        have = [(p, WT.even(t)[0].strip()) for p, t in zip(ps, texts) if t.strip()]
        at = [k for k in range(len(have) - len(want) + 1) if [t for _, t in have[k:k + len(want)]] == want
              and len({p._p.getparent() for p, _ in have[k:k + len(want)]}) == 1]
        if len(at) != 1:
            raise NotDone(f"these {len(want)} paragraphs are there {len(at)} times. Quote more of the ones that are meant" if at else
                          self._missing(find))
        old, lines = [p for p, _ in have[at[0]:at[0] + len(want)]], [x.strip() for x in new.split("\n") if x.strip()]
        for p, line in zip(old, lines):
            WT.put(p._p, 0, len(WT.text_of(p._p)), line)
        if len(lines) > len(old):
            item = old[-1] if self._list(old[-1]) else None
            self._write("\n\n".join(lines[len(old):]), old[-1], model=old[-1], like_list=item)
        for p in old[len(lines):]:
            if not WT.holds(p._p):
                self._remove(p._p)
            else:
                WT.put(p._p, 0, len(WT.text_of(p._p)), "")
        self._turn(old[:len(lines)])
        return f"replace_text: {len(old)} paragraph(s) from {find.strip()[:40]!r}"

    def _op_set_paragraph(self, o: dict) -> str:
        """New words for one paragraph, named by its number (headings are not counted) or by some of its text."""
        new = str(o.get("text", o.get("replace", "")) or "")
        if not new.strip():
            raise NotDone("it needs `text`; to take the paragraph out use delete_paragraph")
        k = o.get("paragraph") if o.get("paragraph") is not None else o.get("idx")
        if str(k if k is not None else "").strip().isdigit():
            ps = [p for p in self.doc.paragraphs if WT.text_of(p._p).strip() and not self._is_head(p)]
            if not 1 <= int(k) <= len(ps):
                raise NotDone(f"there is no paragraph {k}: without its headings and tables the document has {len(ps)}")
            p = ps[int(k) - 1]
        else:
            p = self._anchor({**o, "find": self._find(o) or str(k or "")}, sure=True)
        was = WT.text_of(p._p)
        first, *more = [x for x in new.split("\n") if x.strip()]
        WT.put(p._p, 0, len(was), first)
        if more:
            self._write("\n\n".join(more), p, model=p, like_list=p if self._list(p) else None)
        self._turn([p])
        return f"the paragraph {was.strip()[:40]!r} has its new text"

    def _tracked(self, o: dict, op: str) -> str:
        find, author = self._find(o), o.get("author") or "meshpool"
        new = str(o.get("replace", o.get("text", "")) or "")
        ps = self.paragraphs()
        if op == "tracked_replace":
            find, new = WT.without_lead(find, new, [WT.text_of(p._p) for p in ps])
        head, *rest = new.split("\n") if op == "tracked_insert_after" else [new]
        rest = "\n".join(rest).strip("\n")
        at = None
        if op == "tracked_insert_after" and rest:
            at = self._anchor({"find": find})
        n, mine, cut = 0, set(), None if op == "tracked_insert_after" or o.get("whole_word") in FALSE else []
        if head or op != "tracked_insert_after":
            while n < 1000 and tracked(ps, op, find, head, author, mine, cut, _nth(o) - 1):     # every place, like replace_text
                n += 1
                if _nth(o):
                    break
                if op == "tracked_insert_after":
                    break
        if at is not None:                                 # each new line is a paragraph of its own
            item = self._list(at)
            self._write(rest, at, model=self._body_like(at) if self._is_head(at) else at, like_list=at if item else None,
                        tracked=True, author=author)
            n = n or 1
        if not n and cut:
            raise NotDone(in_longer(op, find, cut))
        if not n:
            raise NotDone(self._missing(find, "not found inside one piece of formatted text"))
        if op == "tracked_delete" or not new:
            for p in ps:
                if not WT.text_of(p._p).strip() and next(p._p.iter(_tag("del")), None) is not None and not WT.holds(p._p):
                    _mark_para(p._p, "w:del", author)      # accepting it leaves no empty line
        return f"{op} {find[:30]!r}: tracked change in {n} place(s){left_alone(cut)}"

    def _op_tracked_replace(self, o):
        return self._tracked(o, "tracked_replace")

    def _op_tracked_delete(self, o):
        return self._tracked(o, "tracked_delete")

    def _op_tracked_insert_after(self, o):
        return self._tracked(o, "tracked_insert_after")

    def _insert(self, o: dict, before: bool) -> str:
        at = self._anchor(o)
        head, item = self._is_head(at), self._list(at)
        model = self._body_like(at, back=before) if head else at
        if o.get("style") and o["style"] not in self._styles():
            raise NotDone(self._no_style(o["style"]))
        new = self._write(o.get("text") or o.get("replace") or "", at, before, model,
                          at if item and not head and not o.get("style") else None, o.get("style"), _flag(o, "tracked"), o.get("author") or "meshpool")
        return f"added {len(new)} paragraph(s) {'before' if before else 'after'} {WT.text_of(at._p).strip()[:40]!r}"

    def _op_insert_after(self, o):
        return self._insert(o, False)

    def _op_insert_before(self, o):
        return self._insert(o, True)

    def _styles(self) -> list[str]:
        return [s.name for s in self.doc.styles if s.type == 1]

    def _no_style(self, name) -> str:
        return (f"the document has no paragraph style {str(name)[:40]!r}; leave style out or use one it has, e.g. "
                + ", ".join(self._styles()[:8]))

    def _op_append_paragraph(self, o: dict) -> str:
        if o.get("style") and o["style"] not in self._styles():
            raise NotDone(self._no_style(o["style"]))
        self._write(o.get("text") or "", None, model=self._body_like(), style=o.get("style"), tracked=_flag(o, "tracked"),
                    author=o.get("author") or "meshpool")
        return "appended a paragraph"

    def _remove(self, el) -> None:
        """Take a paragraph out whole; where Word needs one (a cell's only paragraph, a section's last) it is emptied."""
        box = el.getparent()
        if box is None:
            return
        ppr = el.find(_tag("pPr"))
        alone = box.tag in _tags("tc", "hdr", "ftr", "txbxContent", "footnote") and sum(x.tag == _tag("p") for x in box) < 2
        if alone or (ppr is not None and ppr.find(_tag("sectPr")) is not None):
            for x in [x for x in el if x.tag != _tag("pPr")]:
                el.remove(x)
            return
        prev, nxt = el.getprevious(), el.getnext()
        box.remove(el)
        if box.tag == _tag("sdtContent") and not len(box):
            box.getparent().getparent().remove(box.getparent())
        if prev is not None and nxt is not None and prev.tag == nxt.tag == _tag("p") and self._blank(prev) and self._blank(nxt):
            nxt.getparent().remove(nxt)                    # the empty lines around it: one is enough

    def _op_delete_paragraph(self, o: dict) -> str:
        find = self._find(o)
        parts = [x for x in find.split("\n") if x.strip()] or [""]
        at = [self._anchor({"find": x}, sure=True) for x in parts]        # all found before any is removed
        held = [x for p in at for x in WT.holds(p._p)]
        for p in at:
            if _flag(o, "tracked"):
                self._strike(p._p, o.get("author") or "meshpool")
            else:
                self._remove(p._p)
        return f"removed {len(at)} paragraph(s), {find.strip()[:40]!r}" + (f", with what else was in it: {_count(held)}" if held else "")

    @staticmethod
    def _strike(el, author: str, mark: bool = True) -> None:
        """The whole of a paragraph as a tracked deletion: its words, pictures and breaks, and its own mark."""
        for r in WT.runs(el):
            if any(x.tag != _tag("rPr") for x in r):
                _strike_run(r, author)
        if mark:
            _mark_para(el, "w:del", author)

    def _op_delete_section(self, o: dict) -> str:
        from docx.text.paragraph import Paragraph
        ps = [p for p in self.doc.paragraphs if self._is_head(p)]
        find = self._find(o)
        hunt = WT.Finder(find, [p.text for p in ps], fold=True) if find else None
        hits = [p for p in ps if hunt and hunt.next(p.text)]
        exact = [p for p in hits if WT.even(p.text, True)[0].strip(" :") == WT.even(find, True)[0].strip(" :")]
        hits = exact or hits
        if len(hits) != 1:
            raise NotDone((f"{len(hits)} headings have {find[:40]!r}" if hits else f"no heading {find[:40]!r}") +
                          ". The headings are: " + "; ".join(p.text.strip()[:60] for p in ps[:30]))
        level, el, gone = self._level(hits[0]), hits[0]._p, []
        while el is not None and el.tag != _tag("sectPr"):
            if gone and el.tag == _tag("p"):
                p = Paragraph(el, self.doc._body)
                if self._is_head(p) and self._level(p) <= level:
                    break
            gone.append(el)
            el = el.getnext()
        words = sum(len(WT.text_of(p).split()) for x in gone for p in x.iter(_tag("p")))
        held = ["table" for x in gone if x.tag == _tag("tbl")] + [h for x in gone for h in WT.holds(x)]
        for x in gone:
            if _flag(o, "tracked"):
                for tr in x.iter(_tag("tr")):
                    _mark_row(tr, "w:del", o.get("author") or "meshpool")
                for p in list(x.iter(_tag("p"))):
                    if not any(a.tag == _tag("r") for a in p.iterancestors()):     # a text box goes with the run it is in
                        self._strike(p, o.get("author") or "meshpool")
            elif x.tag == _tag("p"):
                self._remove(x)
            elif x.getparent() is not None:
                x.getparent().remove(x)
        return f"removed the section {find.strip()[:40]!r} ({words} words{', ' + _count(held) if held else ''})"

    def _op_format_text(self, o: dict) -> str:
        from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_COLOR_INDEX
        from docx.shared import Pt, RGBColor
        from docx.text.run import Run
        find = self._find(o)
        if not find:
            raise NotDone("it needs `find`: the words to format")
        looks = {k: o[k] for k in ("bold", "italic", "underline", "strike") if o.get(k) is not None}
        colour = str(o.get("color") or o.get("colour") or "").strip()
        rgb = None
        if colour:
            named = {"red": "C00000", "green": "00803C", "blue": "1F4E9E", "orange": "D9730D", "yellow": "B8860B", "grey": "666666",
                     "gray": "666666", "black": "000000", "white": "FFFFFF", "purple": "6B3FA0"}
            hx = named.get(colour.lower(), colour.lstrip("#"))
            hx = "".join(c * 2 for c in hx) if re.fullmatch(r"[0-9A-Fa-f]{3}", hx) else hx
            if not re.fullmatch(r"[0-9A-Fa-f]{6}", hx):
                raise NotDone(f"color {colour[:20]!r} must be a hex colour such as #C00000")
            rgb = RGBColor.from_string(hx.upper())
        mark = o.get("highlight")
        if mark not in (None, *FALSE):
            name = "YELLOW" if mark in TRUE else str(mark).strip().upper().replace(" ", "_")
            mark = getattr(WD_COLOR_INDEX, name if name != "GREEN" else "BRIGHT_GREEN", WD_COLOR_INDEX.YELLOW)
        side = str(o.get("align") or "").lower()
        sides = {"left": "LEFT", "right": "RIGHT", "center": "CENTER", "centre": "CENTER", "justify": "JUSTIFY"}
        if side and side not in sides:
            raise NotDone("align must be left, center, right or justify")
        if o.get("style") and o["style"] not in self._styles():
            raise NotDone(self._no_style(o["style"]))
        if not (looks or rgb is not None or mark is not None or side or o.get("style") or o.get("size") or o.get("font")):
            raise NotDone("say what to change: bold, italic, underline, strike, color, highlight, size, font, style or align")
        ps = self.paragraphs()
        hunt, n, seen = WT.Finder(find, [WT.text_of(p._p) for p in ps]), 0, 0
        if not hunt:
            raise NotDone(self._missing(find))
        for p in ps:
            hits = hunt.all(WT.text_of(p._p))
            seen += len(hits)
            if _nth(o):
                hits = [h for i, h in enumerate(hits, seen - len(hits) + 1) if i == _nth(o)]
            for a, b in reversed(hits):
                n += 1
                for r in WT.isolate(p._p, a, b) if (looks or rgb is not None or mark is not None or o.get("size") or o.get("font")) else []:
                    f = Run(r, p).font
                    for k, v in looks.items():
                        setattr(f, k, v in TRUE)
                    if rgb is not None:
                        f.color.rgb = rgb
                    if mark is not None:
                        f.highlight_color = None if mark in FALSE else mark
                    if o.get("size"):
                        f.size = Pt(float(o["size"]))
                    if o.get("font"):
                        f.name = str(o["font"])
            if hits and o.get("style"):
                p.style = o["style"]
            if hits and side:
                p.alignment = getattr(WD_ALIGN_PARAGRAPH, sides[side])
        if not n:
            raise NotDone(f"{find[:60]!r} is there {seen} time(s), so there is no number {_nth(o)}")
        return f"formatted {find[:30]!r} in {n} place(s)"

    def _op_add_picture(self, o: dict) -> str:
        src = str(o.get("path") or o.get("src") or o.get("image") or o.get("file") or "").strip()
        if not src:
            raise NotDone("it needs `path`: a picture in the project folder")
        at = self._anchor(o, body=True) if self._find(o) else None
        cap = " ".join(str(o.get("text") or o.get("caption") or "").split())
        self._write(f"![{cap}](<{src}>)" + (f"\n\n*{cap}*" if cap else ""), at, model=self._body_like(at),
                    tracked=_flag(o, "tracked"), author=o.get("author") or "meshpool")
        return f"added the picture {src} " + (f"after {WT.text_of(at._p).strip()[:40]!r}" if at is not None else "at the end")

    def _pictures(self) -> list:
        """[(the picture, its frame, the part it is in)], the body's first, then those in headers and footers."""
        A, out, seen = "{http://schemas.openxmlformats.org/drawingml/2006/main}", [], set()
        for p in self.paragraphs():
            for b in p._p.iter(A + "blip"):
                up = next((x for x in b.iterancestors() if x.tag == _tag("drawing") or str(x.tag).endswith("}Fallback")), None)
                if up is not None and up.tag == _tag("drawing") and b not in seen:
                    seen.add(b)
                    out.append((b, up, p.part))
        return out

    def _pick_picture(self, o: dict) -> tuple:
        pics, k = self._pictures(), o.get("picture") or o.get("idx") or 1
        if not pics:
            raise NotDone("the document has no picture")
        if not str(k).isdigit() or not 1 <= int(k) <= len(pics) or (len(pics) > 1 and not o.get("picture")):
            raise NotDone(f"say which `picture`, 1 to {len(pics)}, counted from the top (those in headers come last)")
        return pics[int(k) - 1]

    def _op_replace_picture(self, o: dict) -> str:
        """Another picture where one stands, as wide as it was and in its own proportions."""
        from docx.oxml.ns import qn
        blip, frame, part = self._pick_picture(o)
        src = str(o.get("image") or o.get("path") or o.get("src") or "").strip()
        if not src or self.image is None:
            raise NotDone("it needs `image`: a picture in the project folder")
        try:
            rid, img = part.get_or_add_image(str(self.image(src)))
        except NotDone:
            raise
        except Exception as e:  # noqa: BLE001 - what the fence or the picture's own reader says
            raise NotDone(f"the picture was not changed: {e or type(e).__name__}") from None
        blip.set(qn("r:embed"), rid)
        for x in [x for x in blip if x.tag.endswith("}extLst")]:       # an SVG twin of the old picture would still be shown
            blip.remove(x)
        for x in [x for x in blip.getparent() if x.tag.endswith("}srcRect")]:
            blip.getparent().remove(x)
        ext = next(iter(frame.iter(qn("wp:extent"))))
        cx = int(ext.get("cx"))
        cy = round(cx * img.px_height * (img.horz_dpi or 72) / (img.px_width * (img.vert_dpi or 72)))
        pic = next((x for x in blip.iterancestors() if x.tag.endswith("}pic")), None)
        inner = [x for x in (pic.iter(qn("a:ext")) if pic is not None else ()) if x.get("cx")]
        for x in (ext, *inner[:1]):
            x.set("cx", str(cx))
            x.set("cy", str(cy))
        return f"put the picture {src} in the place of picture {o.get('picture') or 1}"

    def _op_delete_picture(self, o: dict) -> str:
        _blip, frame, _part = self._pick_picture(o)
        r = frame.getparent()
        r.remove(frame)
        return f"took out picture {o.get('picture') or 1}"

    def _op_add_comment(self, o: dict) -> str:
        from docx.oxml import OxmlElement
        find = self._find(o)
        ps = [p for p in self.paragraphs() if p.part is self.doc.part]        # Word has no comments in a header
        texts = [WT.text_of(p._p) for p in ps]
        hunt = WT.Finder(find, texts, fold=True)
        hit = next(((p, x) for p, t in zip(ps, texts) if hunt and (x := hunt.next(t))), None)
        if not hit:
            raise NotDone(self._missing(find, "comment anchor not found"))
        p, (a, b) = hit
        rs = WT.isolate(p._p, a, b)
        c = self.doc.part._comments_part.comments.add_comment(text=str(o.get("text") or ""), author=o.get("author") or "meshpool")

        def out(el):                                       # a field is rewritten by Word: the marks stand outside it
            while el.getparent() is not p._p and el.getparent().tag not in _tags("ins"):
                el = el.getparent()
            return el
        first, last = out(rs[0]), out(rs[-1])
        els = []
        for tag in ("w:commentRangeStart", "w:commentRangeEnd", "w:commentReference"):
            el = OxmlElement(tag)
            el.set(_tag("id"), str(c.comment_id))
            els.append(el)
        r = OxmlElement("w:r")
        r.append(els[2])
        first.addprevious(els[0])
        last.addnext(els[1])
        els[1].addnext(r)
        return "added a comment"

    # ---- the steps: tables -------------------------------------------------------------------------------------
    def _tables(self) -> list:
        from docx.table import Table
        TBL = _tag("tbl")
        return [Table(t, self.doc._body) for t in self.doc.element.body.iter(TBL) if not any(True for _ in t.iterancestors(TBL))]

    def _table(self, o: dict):
        ts = self._tables()
        if not ts:
            raise NotDone("the document has no table")
        k = o.get("table")
        k = int(k) if str(k if k is not None else "").strip().lstrip("-").isdigit() else k
        if k is None:
            if len(ts) > 1:
                raise NotDone(f"say which `table`, 1 to {len(ts)}: " + "; ".join(f"{i}: {self._cells(t.rows[0])}" for i, t in enumerate(ts[:12], 1)))
            k = 1
        if isinstance(k, str):                             # named by its header or by words in it
            hits = [i for i, t in enumerate(ts, 1) if WT.even(k, True)[0] in WT.even(" ".join(c.text for r in t.rows for c in r.cells), True)[0]]
            if len(hits) != 1:
                raise NotDone(f"{len(hits)} tables have {k[:40]!r}; give the table's number, 1 to {len(ts)}")
            k = hits[0]
        if not 1 <= k <= len(ts):
            raise NotDone(f"there is no table {k}: the document has {len(ts)} table{'s' if len(ts) != 1 else ''}")
        return k, ts[k - 1]

    @staticmethod
    def _cells(row) -> str:
        return " | ".join(dict.fromkeys(c.text.strip()[:24] or "(empty)" for c in row.cells))

    @staticmethod
    def _cell_look(p, model):
        """The look of new text in the empty paragraph `p` of a cell: its own, else that of `model`, a cell of its column."""
        own = look = p.find(f"{_tag('pPr')}/{_tag('rPr')}")
        if own is None and model is not None:
            first = next((x for q in model.iter(_tag("p")) for x in WT.runs(q) if WT.run_text(x).strip()), None)
            look = first.find(_tag("rPr")) if first is not None else None
        if look is None:
            return None
        rpr = copy.deepcopy(look)
        rpr.tag = _tag("rPr")
        for x in [x for x in rpr if x.tag in _tags("ins", "del", "b", "bCs") or (x.tag == _tag("rStyle"))]:
            if own is None or x.tag not in _tags("b", "bCs"):
                rpr.remove(x)
        return rpr

    def _set_cell(self, cell_el, text, model=None, tracked_by: str = "") -> None:
        """New text in a cell, in the cell's own look; an empty cell takes `model`'s (a cell of its column)."""
        from docx.oxml import OxmlElement
        from docx.text.paragraph import Paragraph
        text = "" if text is None else str(text)
        ps = [p for p in cell_el.iter(_tag("p")) if next(p.iterancestors(_tag("tc"))) is cell_el]
        p = next((x for x in ps if WT.text_of(x).strip()), ps[0])
        lines = text.split("\n") if text else [""]
        had = WT.text_of(p)
        if tracked_by:                                     # all the old words struck out, the new ones once
            from meshpool_harness import mdblocks as M
            first = next((r for r in WT.runs(p) if WT.run_text(r).strip()), None)
            look = copy.deepcopy(first.find(_tag("rPr"))) if first is not None and first.find(_tag("rPr")) is not None else None
            if first is None:
                look = self._cell_look(p, model)
            words = [q for q in ps if not any(q.iter(*_tags("drawing", "pict", "object")))]
            last = (words or ps)[-1]                       # a cell's last paragraph cannot go, so the new text stands there
            for q in ps:
                if q in words:
                    self._strike(q, tracked_by, mark=q is not last)
                elif t := WT.text_of(q):                   # beside a picture: its words only
                    tracked([Paragraph(q, self.doc._body)], "tracked_delete", t, "", tracked_by)
            if text:
                r = OxmlElement("w:r")
                if look is not None:
                    r.append(look)
                WT.set_run(r, M.plain(text))
                new, old = _wrap("w:ins", [r], tracked_by), next(reversed(list(last.iter(_tag("del")))), None)
                old = None if old is not None and old.getparent().tag == _tag("rPr") else old
                old = old.getparent() if old is not None and old.getparent().tag == _tag("ins") else old
                last.append(new) if old is None else old.addnext(new)
                self._from_right([last])
            return
        if had:
            WT.put(p, 0, len(had), lines[0])
        elif lines[0]:
            r = OxmlElement("w:r")
            look = self._cell_look(p, model)
            if look is not None:
                r.append(look)
            WT.set_run(r, "x")
            box = next((s.find(_tag("sdtContent")) for s in p.iter(_tag("sdt"))), None)
            (box if box is not None else p).append(r)
            WT.put(p, 0, 1, lines[0])
        for q in ps:
            if q is not p and q.getparent() is not None and not any(q.iter(*_tags("drawing", "pict"))):
                q.getparent().remove(q)
        last = p
        for ln in lines[1:]:
            twin = copy.deepcopy(p)
            WT.put(twin, 0, len(WT.text_of(twin)), ln) if ln and WT.text_of(twin) else None
            last.addnext(twin)
            last = twin
        self._from_right([x for x in (p, last) if x is not None])

    def _op_set_table_cell(self, o: dict) -> str:
        k, t = self._table(o)
        rows = list(t.rows)
        r, find = o.get("row"), self._find(o)
        if r is None and find:
            r = next((i for i, x in enumerate(rows, 1) if x.cells and WT.even(x.cells[0].text, True)[0].strip(" :*") == WT.even(find, True)[0].strip(" :*")), None)
            if r is None:
                raise NotDone(f"table {k} has no row that starts with {find[:40]!r}")
        if not isinstance(r, int) or not 1 <= r <= len(rows):
            raise NotDone(f"table {k} has {len(rows)} rows, so there is no row {r}. To add one use add_row")
        cells = rows[r - 1].cells
        c = str(o.get("column") or o.get("col") or "").strip()
        if not c.isdigit():
            names = [WT.even(x.text, True)[0].strip(" :*") for x in rows[0].cells]
            want = WT.even(c, True)[0].strip(" :*")
            if want not in names or not c:
                raise NotDone(f"say which `column`, 1 to {len(cells)}: {self._cells(rows[0])}")
            c = str(names.index(want) + 1)
        c = int(c)
        if not 1 <= c <= len(cells):
            raise NotDone(f"table {k} has {len(cells)} columns, so there is no column {c}")
        text = o.get("text", o.get("value", o.get("replace")))
        near = next((rows[i].cells[c - 1]._tc for i in range(r - 2, 0, -1) if c <= len(rows[i].cells) and rows[i].cells[c - 1].text.strip()), None)
        self._set_cell(cells[c - 1]._tc, text, near, (o.get("author") or "meshpool") if _flag(o, "tracked") else "")
        return f"table {k}, row {r}, column {c} set to {str(text or '')[:40]!r}"

    def _op_add_row(self, o: dict) -> str:
        k, t = self._table(o)
        values = o.get("values") or []
        if isinstance(values, dict):
            values = [values]
        many = values if values and isinstance(values[0], list) else [values]
        rows = [x for x in t._tbl.iter(_tag("tr")) if next(x.iterancestors(_tag("tbl"))) is t._tbl]
        if not values or not rows:
            raise NotDone("it needs `values`: one for each column")

        def tcs(tr):
            return [c for c in tr.iter(_tag("tc")) if next(c.iterancestors(_tag("tr"))) is tr]

        def words(tr):
            return ["".join(WT.text_of(p) for p in c.iter(_tag("p"))).strip() for c in tcs(tr)]
        width = max(len(tcs(tr)) for tr in rows)
        if any(len(v) > width for v in many):
            raise NotDone(f"table {k} has {width} columns ({self._cells(t.rows[0])}), but {max(map(len, many))} values were given")
        total = len(rows) > 1 and next((bool(_TOTAL.match(x)) for x in words(rows[-1]) if x), False)
        by = (o.get("author") or "meshpool") if _flag(o, "tracked") else ""
        data = [tr for tr in (rows[1:-1] if total else rows[1:]) if tr.find(f"{_tag('trPr')}/{_tag('del')}") is None]
        said = []
        for vals in many:
            vals = [*vals, *[""] * (width - len(vals))]
            blank = next((tr for tr in data if not any(words(tr)) and len(tcs(tr)) == width), None) if o.get("row") is None else None
            full = [tr for tr in data if any(words(tr)) and len(tcs(tr)) == width]
            if blank is not None:                          # a form with rows waiting to be filled
                for c, v, m in zip(tcs(blank), vals, tcs(full[-1]) if full else [None] * width):
                    if str(v if v is not None else "") or not by:
                        self._set_cell(c, v, m, by)
                said.append(f"filled the empty row {rows.index(blank) + 1} of table {k}")
                continue
            model = full[-1] if full else next(tr for tr in rows if len(tcs(tr)) == width)
            if len(full) > 2 and self._shade(full[-1]) != self._shade(full[-2]):
                model = full[-2]                           # banded rows go on alternating
            new = copy.deepcopy(model)
            for el in new.iter():
                for a in [a for a in el.attrib if a.endswith(("}paraId", "}textId"))]:
                    del el.attrib[a]
            _settle(new)
            for el in list(new.iter(*_tags("vMerge", "tblHeader", "bookmarkStart", "bookmarkEnd", "commentRangeStart",
                                           "commentRangeEnd", "commentReference", "footnoteReference", "endnoteReference"))):
                el.getparent().remove(el)
            head = model is rows[0]
            if head:
                for el in list(new.iter(*_tags("b", "bCs", "shd"))):
                    el.getparent().remove(el)
            for c, v in zip(tcs(new), vals):
                self._set_cell(c, v)
            if by:
                _mark_new(new, by)
            at = o.get("row")
            if isinstance(at, int) and 2 <= at <= len(rows):
                rows[at - 1].addprevious(new)
                rows.insert(at - 1, new)
                said.append(f"added row {at} to table {k}")
            elif total:
                rows[-1].addprevious(new)
                rows.insert(-1, new)
                said.append(f"added a row to table {k} above its last row ({words(rows[-1])[0][:30] or 'total'!r}), whose figures were not "
                            "changed: work them out again and set them")
            else:
                rows[-1].addnext(new)
                rows.append(new)
                said.append(f"added a row at the end of table {k}")
            data.append(new)
        return "; ".join(dict.fromkeys(said))

    @staticmethod
    def _shade(tr) -> tuple:
        return tuple(x.get(_tag("fill")) for x in tr.iter(_tag("shd")))

    def _op_delete_rows(self, o: dict) -> str:
        k, t = self._table(o)
        rows = [x._tr for x in t.rows]
        r, n = o.get("row") or o.get("start") or o.get("idx"), int(o.get("count") or o.get("amount") or 1)
        if not isinstance(r, int) or not 1 <= r <= len(rows) or r + n - 1 > len(rows) or n < 1:
            raise NotDone(f"table {k} has {len(rows)} rows: give `row` from 1 to {len(rows)} and a `count` that fits")
        gone = self._cells(t.rows[r - 1])
        if _flag(o, "tracked"):
            for tr in rows[r - 1:r - 1 + n]:
                _mark_row(tr, "w:del", o.get("author") or "meshpool")
                for p in list(tr.iter(_tag("p"))):
                    if not any(a.tag == _tag("r") for a in p.iterancestors()):
                        self._strike(p, o.get("author") or "meshpool")
            return f"deleted {n} row(s) of table {k} from row {r} ({gone[:60]})"
        if n == len(rows):
            t._tbl.getparent().remove(t._tbl)
            return f"removed table {k}, as all of its rows were deleted"
        for tr in rows[r - 1:r - 1 + n]:
            tr.getparent().remove(tr)
        return f"deleted {n} row(s) of table {k} from row {r} ({gone[:60]})"

    def _column(self, o: dict, t, new: bool = False) -> int:
        c, heads = str(o.get("column") or o.get("col") or "").strip(), [WT.even(x.text, True)[0].strip(" :*") for x in t.rows[0].cells]
        if new and not c:
            return len(heads)
        k = int(c) if c.isdigit() else heads.index(WT.even(c, True)[0].strip(" :*")) + 1 if WT.even(c, True)[0].strip(" :*") in heads else 0
        if not 1 <= k <= len(heads) + new:
            raise NotDone(f"say which `column`, 1 to {len(heads)}: {self._cells(t.rows[0])}")
        return k - 1

    def _op_add_column(self, o: dict) -> str:
        k, t = self._table(o)
        values = o.get("values") or []
        if not values:
            raise NotDone("it needs `values`: the column's cells from the top, its heading first")
        at = self._column(o, t, new=True)
        self._columns(t, k, at, [v[0] if isinstance(v, list) and v else v for v in values])
        return f"added the column {str(values[0])[:30]!r} to table {k}"

    def _op_delete_column(self, o: dict) -> str:
        k, t = self._table(o)
        at = self._column(o, t)
        name = t.rows[0].cells[at].text.strip()
        self._columns(t, k, at, None)
        return f"took the column {name[:30]!r} out of table {k}"

    def _columns(self, t, k: int, at: int, values: list | None) -> None:
        """Take out column `at`, or put a new one before it when `values` are given. The table keeps its width."""
        rows = [x for x in t._tbl if x.tag == _tag("tr")]
        cells = [[c for c in tr if c.tag == _tag("tc")] for tr in rows]
        grid = t._tbl.tblGrid
        cols = list(grid)
        if any(len(c) != len(cols) for c in cells):
            raise NotDone(f"table {k} has cells merged across columns, so a column cannot be added or taken out by itself")
        if values is not None and len(values) > len(rows):
            raise NotDone(f"table {k} has {len(rows)} rows, but {len(values)} values were given")

        def width(c):
            return int(c.get(_tag("w")) or 0)
        total = sum(map(width, cols))
        if values is None:
            grid.remove(cols[at])
        else:
            twin = copy.deepcopy(cols[min(at, len(cols) - 1)])
            (cols[at].addprevious if at < len(cols) else cols[-1].addnext)(twin)
        for r, (tr, tcs) in enumerate(zip(rows, cells)):
            if values is None:
                tr.remove(tcs[at])
                continue
            tc = copy.deepcopy(tcs[max(0, at - 1)])
            _settle(tc)
            for el in list(tc.iter(*_tags("bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "commentReference",
                                          "footnoteReference", "endnoteReference"))):
                el.getparent().remove(el)
            (tcs[at].addprevious if at < len(tcs) else tcs[-1].addnext)(tc)
            self._set_cell(tc, values[r] if r < len(values) else "")
        now = sum(map(width, grid))
        if total and now:
            widths = [round(width(c) * total / now) for c in grid]
            for c, w in zip(grid, widths):
                c.set(_tag("w"), str(w))
            for tr in rows:
                for tc, w in zip([c for c in tr if c.tag == _tag("tc")], widths):
                    for x in tc.findall(f"{_tag('tcPr')}/{_tag('tcW')}"):
                        x.set(_tag("w"), str(w))
                        x.set(_tag("type"), "dxa")

    # ---- the steps: forms --------------------------------------------------------------------------------------
    def _op_check_box(self, o: dict) -> str:
        find, on = self._find(o), o.get("checked", o.get("value", True)) not in FALSE
        if not self._tick(find, on):
            raise NotDone(f"no tick box at {find[:40]!r}" if find else "it needs `find`: the words next to the box")
        return f"{'ticked' if on else 'cleared'} the box at {find[:40]!r}"

    def _tick(self, find: str, on: bool) -> bool:
        ps = self.paragraphs()
        hunt = WT.Finder(find, [WT.text_of(p._p) for p in ps], fold=True)
        hits = [(p._p, x) for p in ps if hunt and (x := hunt.next(WT.text_of(p._p)))]
        for p, (a, b) in hits:                             # the box before the words, else the one after them
            boxes = _boxes(p)
            pick = [x for x in boxes if x[0] <= a][-1:] or [x for x in boxes if x[0] >= b][:1]
            if pick:
                pick[0][1](on)
                return True
        for p, _ in hits:                                  # the label in one cell, its box in the next or the last
            cell = next(p.iterancestors(_tag("tc")), None)
            for near in (cell.getprevious(), cell.getnext()) if cell is not None else ():
                boxes = _boxes(near) if near is not None and near.tag == _tag("tc") else []
                if boxes:
                    boxes[0][1](on)
                    return True
        return False

    def _op_fill_form(self, o: dict) -> str:
        fields = o.get("fields") or ({self._find(o): o.get("text", o.get("value"))} if self._find(o) else None)
        if not isinstance(fields, dict) or not fields:
            raise NotDone("it needs `fields`: {label: value}")
        done = []
        self.filled: list = []                             # (paragraph, text) put into a line: it is no part of the next label
        for want, value in fields.items():
            if self._fill(str(want), value):
                done.append(str(want))
            else:
                self.errors.append(f"no place to fill in {str(want)[:60]!r}" + (f"; the form's named fields are {named}" if (named := ", ".join(self._controls())[:600]) else ""))
        if not done:
            raise NotDone("nothing was filled")
        return "filled in " + ", ".join(done)

    def _controls(self) -> dict:
        """{name: w:sdt} of the content controls that have one."""
        out = {}
        for s in self.doc.element.body.iter(_tag("sdt")):
            pr = s.find(_tag("sdtPr"))
            for tag in ("alias", "tag"):
                el = pr.find(_tag(tag)) if pr is not None else None
                if el is not None and el.get(_tag("val")):
                    out.setdefault(el.get(_tag("val")), s)
        return out

    def _fill(self, want: str, value) -> bool:
        from meshpool_harness.agent.pdf_form import key
        text = "" if value is None else str(value)
        name = key(want)
        if value in (True, False) and isinstance(value, bool):
            return self._tick(want, value)
        for k, s in self._controls().items():
            if key(k) == name:
                boxes = _boxes(s)
                if boxes:
                    boxes[0][1](text.strip().lower() not in ("false", "no", "off", "0", ""))
                    return True
                ps = list(s.iter(_tag("p"))) or list(s.iterancestors(_tag("p")))[:1]
                rs = [r for r in s.iter(_tag("r")) if WT.run_text(r)]
                if rs:
                    WT.typed_in(rs[0])
                    WT.set_run(rs[0], text)
                    for r in rs[1:]:
                        WT.drop_run(r)
                    return True
                if ps:
                    self._set_cell(ps[0], text) if ps[0].getparent().tag == _tag("tc") else None
        ps = self.paragraphs()
        for shape in ("{{%s}}", "{{ %s }}", "[%s]", "\u00ab%s\u00bb", "<%s>"):
            if replace(ps, shape % want, text):
                return True
        for t in self._tables():
            rows = list(t.rows)
            for ri, row in enumerate(rows):
                cells = row.cells
                for ci, c in enumerate(cells):
                    if key(c.text) != name:
                        continue
                    nxt = next((x for x in cells[ci + 1:] if x._tc is not c._tc), None)
                    if nxt is not None and (not nxt.text.strip() or _GAP.fullmatch(nxt.text.strip()) or _hint(nxt._tc)):
                        self._set_cell(nxt._tc, text)
                        return True
                    below = rows[ri + 1].cells[ci] if ri + 1 < len(rows) and ci < len(rows[ri + 1].cells) else None
                    if below is not None and below._tc is not c._tc and (not below.text.strip() or _hint(below._tc)):
                        self._set_cell(below._tc, text)
                        return True
        near = []                                          # "Name: Ann Date: ____", with Ann filled in some time before
        for p in ps:                                       # "Name: ________", "Date ________", and "Name:" with nothing after it
            t = seen = WT.text_of(p._p)
            for q, had in self.filled:
                if q is p._p:
                    seen = seen.replace(had, "\n" * len(had), 1)
            for m in _BLANK.finditer(seen):
                if key(m.group(1)) == name:
                    self._fill_line(p._p, t, m, text)
                    return True
                if m.start() and seen[:m.start()].rstrip()[-1:] in (":", "\uff1a") and name and key(m.group(1)).endswith(name) \
                        and re.search(r"(?:^|\s)" + re.escape(want.strip(" :").split()[0]) + r"\b", m.group(1), re.I):
                    near.append((p._p, t, m, text))
        if len(near) == 1:
            self._fill_line(*near[0])
            return True
        return False

    def _fill_line(self, p, t: str, m, text: str) -> None:
        a, b = m.span(2) if m.group(2) is not None else m.span(3)
        if a == b:
            r = next(reversed(WT.runs(p)), None)
            if r is not None:
                WT.set_run(r, WT.run_text(r).rstrip() + " " + text)
        else:
            new = ("" if t[a - 1].isspace() else " ") + text + (" " if b < len(t) and not t[b].isspace() else "")
            WT.put(p, a, b, new)
        if text.strip():
            self.filled.append((p, text))


# a label and its place to write: "Name: ____", "Name ____", "Name:" at the end of the line
_BLANK = re.compile(r"([^:\n_\t]{1,80}?)(?:\s*[:\uff1a]\s*(_{2,}|\.{4,}|\u2026{2,}|\t+|(?=\s*$))|\s*(_{4,}|\.{6,}|\u2026{3,}))")
_GAP = re.compile(r"[_.\u2026\s]+")


def _hint(cell) -> bool:
    """A cell that only shows a control's grey prompt ("Click here to enter text")."""
    return any(True for _ in cell.iter(_tag("showingPlcHdr")))


_BOX_ON = {"\u2610": "\u2612", "\u25a1": "\u2612", "\u25a2": "\u2612", "\u2751": "\u2612", "\u274f": "\u2612", "\u2752": "\u2612", "\u25fb": "\u2612",
           "\u2b1c": "\u2612"}
_BOX_OFF = {"\u2611": "\u2610", "\u2612": "\u2610", "\u2705": "\u2610", "\u25a0": "\u25a1"}


def _boxes(root) -> list:
    """[(where it stands in the text, set(on))] of the tick boxes in a paragraph, cell or control: Word's own controls,
    old form fields, box signs and "[ ]"."""
    W14 = "{http://schemas.microsoft.com/office/word/2010/wordml}"
    out: list = []
    for p in ([root] if root.tag == _tag("p") else list(root.iter(_tag("p"))) or [next(root.iterancestors(_tag("p")), root)]):
        pos, seen = 0, set()
        for r in WT.runs(p):
            text = WT.run_text(r)
            box = next((s for s in r.iterancestors(_tag("sdt")) if any(True for _ in s.iter(W14 + "checkbox"))), None)
            if box is not None and (root.tag != _tag("sdt") or box is root):
                if box not in seen:
                    seen.add(box)
                    out.append((pos, lambda on, box=box: _set_control(box, on, W14)))
            elif root.tag != _tag("sdt"):
                for m in re.finditer(r"[\u2610\u2611\u2612\u25a1\u25a2\u25a0\u2751\u274f\u2752\u25fb\u2b1c\u2705]|\[[ xX\u00a0]?\]", text):
                    def sign(on, p=p, a=pos + m.start(), old=m.group(0)):
                        new = ("[x]" if on else "[ ]") if old[0] == "[" else (_BOX_ON if on else _BOX_OFF).get(old, old)
                        WT.put(p, a, a + len(old), new)
                    out.append((pos + m.start(), sign))
                for s in r.findall(_tag("sym")):
                    if (s.get(_tag("char")) or "").upper()[-2:] in ("A8", "6F", "71", "FE", "FD", "78", "52"):
                        def wing(on, s=s):
                            s.set(_tag("font"), "Wingdings")
                            s.set(_tag("char"), "F0FE" if on else "F0A8")
                        out.append((pos, wing))
                for c in r.iter(_tag("checkBox")):
                    def old_field(on, c=c):
                        from docx.oxml import OxmlElement
                        for x in c.findall(_tag("checked")):
                            c.remove(x)
                        el = OxmlElement("w:checked")
                        el.set(_tag("val"), "1" if on else "0")
                        c.append(el)
                    out.append((pos, old_field))
            pos += len(text)
    return out


def _set_control(box, on: bool, w14: str) -> None:
    cb = next(box.iter(w14 + "checkbox"))
    state = cb.find(w14 + "checked")
    if state is None:
        state = cb.makeelement(w14 + "checked", {})
        cb.insert(0, state)
    state.set(w14 + "val", "1" if on else "0")
    look = cb.find(w14 + ("checkedState" if on else "uncheckedState"))
    code = look.get(w14 + "val") if look is not None else None
    rs = [r for r in box.iter(_tag("r")) if WT.run_text(r)]
    if rs:
        WT.set_run(rs[0], chr(int(code, 16)) if code else "\u2612" if on else "\u2610")


# ---------- tracked changes ---------------------------------------------------------------------------------------

_REV_ID = [0]


def _next_id() -> str:
    import datetime as _dt
    _REV_ID[0] += 1                                        # unique across calls in the same millisecond
    return str((int(_dt.datetime.now().timestamp() * 1000) % 100000000) + _REV_ID[0])


def _stamp(el, author: str):
    import datetime as _dt
    el.set(_tag("id"), _next_id())
    el.set(_tag("author"), author)
    el.set(_tag("date"), _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return el


def _wrap(tag: str, children: list, author: str):
    from docx.oxml import OxmlElement
    w = _stamp(OxmlElement(tag), author)
    for c in children:
        w.append(c)
    return w


def _mark_para(p, tag: str, author: str) -> None:
    """The paragraph's own mark as inserted or deleted, so accepting or rejecting leaves no empty line."""
    from docx.oxml import OxmlElement
    ppr = p.get_or_add_pPr()
    rpr = ppr.find(_tag("rPr"))
    if rpr is None:
        rpr = OxmlElement("w:rPr")
        after = next((x for x in ppr if x.tag in _tags("sectPr", "pPrChange")), None)
        if after is not None:
            after.addprevious(rpr)
        else:
            ppr.append(rpr)
    if rpr.find(_tag(tag[2:])) is None:
        rpr.insert(0, _stamp(OxmlElement(tag), author))


def _strike_run(r, author: str) -> None:
    """A run as a tracked deletion, where it stands."""
    for tag, new in (("t", "delText"), ("instrText", "delInstrText")):
        for t in r.findall(_tag(tag)):
            t.tag = _tag(new)
            t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    box, k = r.getparent(), r.getparent().index(r)
    box.insert(k, _wrap("w:del", [r], author))


def _mark_row(tr, tag: str, author: str) -> None:
    """A table row as inserted or deleted, so Word offers the row itself to accept or reject."""
    from docx.oxml import OxmlElement
    pr = tr.get_or_add_trPr()
    if pr.find(_tag(tag[2:])) is None:
        new, after = _stamp(OxmlElement(tag), author), pr.find(_tag("trPrChange"))
        pr.append(new) if after is None else after.addprevious(new)


def _settle(el) -> None:
    """Accept the tracked changes in a copied row: it is new text of its own, not a second copy of somebody's change."""
    for x in list(el.iter(*_tags("del", "moveFrom", "rPrChange", "pPrChange", "tcPrChange", "trPrChange", "cellIns", "cellDel"))):
        if x.getparent() is not None:
            x.getparent().remove(x)
    for x in list(el.iter(*_tags("ins", "moveTo"))):
        for ch in list(x):
            x.addprevious(ch)
        x.getparent().remove(x)


def _count(names: list[str]) -> str:
    """["picture", "picture", "table"] as "2 pictures, 1 table"."""
    return ", ".join(f"{names.count(n)} {n}{'s' if names.count(n) > 1 else ''}" for n in dict.fromkeys(names))


def _mark_new(el, author: str) -> None:
    for tr in el.iter(_tag("tr")):
        _mark_row(tr, "w:ins", author)
    for p in [el] if el.tag == _tag("p") else list(el.iter(_tag("p"))):
        for r in WT.runs(p):
            box = r.getparent()
            k = box.index(r)
            box.insert(k, _wrap("w:ins", [r], author))
        _mark_para(p, "w:ins", author)


def tracked(paragraphs, op: str, find: str, new: str, author: str, mine: set | None = None,
            cut: list | None = None, skip: int = 0) -> bool:
    """A real Word revision (w:del and w:ins), so Word shows it as a tracked change to accept or reject. The text may
    lie in plain runs, in a content control or link, and in runs of an earlier insertion (w:ins), across several runs:
    a policy with tracked changes already in it failed step after step ("not found inside one piece of formatted
    text"), as only plain runs were searched. Text inside an earlier insertion is deleted inside that insertion (w:ins
    > w:del, as Word writes it), so the earlier revision stays as it was; deleted text (w:del) is never matched.
    `mine`: insertions this edit made, which later rounds of the same edit skip. `cut`: takes the longer words and figures
    `find` stands inside, which are left alone; None: they are changed too. `skip`: so many places are passed over first.
    Of a sentence sent back whole only the words that differ are marked, as a person who tracks changes would do."""
    from docx.oxml import OxmlElement
    if not find:
        return False
    mine = mine if mine is not None else set()
    R, INS = _tag("r"), _tag("ins")
    INTO = _tags("hyperlink", "sdt", "sdtContent", "smartTag", "fldSimple", "customXml", "moveTo")
    QUIET = _tags("del", "moveFrom", "proofErr", "bookmarkStart", "bookmarkEnd", "commentRangeStart", "commentRangeEnd", "pPr",
                  "sdtPr", "sdtEndPr", "smartTagPr", "moveToRangeStart", "moveToRangeEnd")

    def run_like(base, text, deleted=False):
        el = copy.deepcopy(base)
        for ch in list(el):
            if ch.tag != _tag("rPr"):
                el.remove(ch)
        if not deleted:
            WT.set_run(el, text)
            return el
        t = OxmlElement("w:delText")
        t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        t.text = text
        el.append(t)
        return el

    def groups(p):
        """Runs that read as one stretch of text, in order. Deleted text and bookmarks are skipped; anything else (an
        insertion this edit made) ends a stretch."""
        out, cur = [], []

        def walk(container):
            nonlocal cur
            for ch in container:
                if ch.tag == R:
                    cur.append(ch)
                elif ch.tag in INTO or (ch.tag == INS and ch not in mine):
                    walk(ch)
                elif ch.tag in QUIET:
                    continue
                elif cur:
                    out.append(cur)
                    cur = []
        walk(p)
        return out + ([cur] if cur else [])

    every = [(segs, "".join(map(WT.run_text, segs))) for pp in paragraphs for segs in groups(pp._p)]
    hunt = WT.Finder(find, [t for _, t in every])
    for segs, whole in every:
        span = hunt.next(whole) if hunt else None
        while span and cut is not None and (word := WT.cut_word(whole, *span)):
            cut.append(word)
            span = hunt.next(whole, span[1])
        while span and skip > 0:
            skip -= 1
            span = hunt.next(whole, span[1])
        if not span:
            continue
        s, e = span
        if op == "tracked_replace" and len(whole[s:e].split()) > 4 and new:
            parts = WT.pieces(whole[s:e], new)
            if not parts:
                continue                                   # it reads so already
            a, b = parts[0][0], parts[-1][1]
            put = "".join(t + whole[s + j:s + n] for (_i, j, t), n in zip(parts, [x[0] for x in parts[1:]] + [b]))
            if a == b:                                     # words put in: marked with the word before or after them
                step = -1 if a else 1
                word = next(iter(re.findall(r"\w+\W*$" if a else r"^\W*\w+", whole[s:e][:a] if a else whole[s:e][b:])), "")
                a, b, put = (a - len(word), b, word + put) if step < 0 else (a, b + len(word), put + word)
            s, e, new = s + a, s + b, put
        pos, hit = 0, []
        for r in segs:
            t = WT.run_text(r)
            a, b = max(s, pos), min(e, pos + len(t))
            if a < b:
                hit.append((r, t, a - pos, b - pos))
            pos += len(t)
        first, last = hit[0][0], hit[-1][0]
        after_el = None                                    # where the new text goes: after the last matched piece
        for r, t, a, b in hit:
            WT.typed_in(r)
            pieces = [run_like(r, t[:a])] if t[:a] else []
            pieces.append(run_like(r, t[a:b]) if op == "tracked_insert_after" else _wrap("w:del", [run_like(r, t[a:b], True)], author))
            end = pieces[-1]
            if t[b:]:
                pieces.append(run_like(r, t[b:]))
            other = [ch for ch in r if ch.tag != _tag("rPr") and not WT.is_text(ch)]
            if other:                                      # a picture or page break in the same run is not the text's to take
                first_text = next((k for k, ch in enumerate(r) if WT.is_text(ch)), 0)
                lead = [ch for ch in other if r.index(ch) < first_text]
                for part, at in ((lead, 0), ([ch for ch in other if ch not in lead], len(pieces) + bool(lead))):
                    if part:
                        keep = run_like(r, "")
                        for ch in [ch for ch in keep if ch.tag != _tag("rPr")]:
                            keep.remove(ch)
                        keep.extend(part)
                        pieces.insert(at, keep)
            for el in pieces:
                r.addprevious(el)
            r.getparent().remove(r)
            if r is last:
                after_el = end
        if op in ("tracked_replace", "tracked_insert_after") and new:
            ins = _wrap("w:ins", [run_like(first if op == "tracked_replace" else last, new)], author)
            mine.add(ins)
            box = after_el.getparent()
            if box.tag == INS:                             # inside an earlier insertion: split it, ours goes between
                tail = list(box)[box.index(after_el) + 1:]
                box.addnext(ins)
                if tail:
                    twin = copy.deepcopy(box)
                    for ch in list(twin):
                        twin.remove(ch)
                    twin.set(_tag("id"), _next_id())
                    for ch in tail:
                        twin.append(ch)
                    ins.addnext(twin)
            else:
                after_el.addnext(ins)
        return True
    return False
