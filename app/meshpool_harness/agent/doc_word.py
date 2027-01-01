"""Markdown blocks (meshpool_harness/mdblocks.py) written into a Word file with Word's own parts: heading and list
styles, numbering that goes on where the text does, tables with fitted columns, footnotes, tick boxes, a contents list.

make_document writes a whole file with it; the edit steps (agent/word_edit.py) write a few paragraphs into a file
somebody else made, in that file's own look.
"""
from __future__ import annotations

import copy
import re

from meshpool_harness import mdblocks as M

W14 = "http://schemas.microsoft.com/office/word/2010/wordml"
_SUBJECT = re.compile(r"(?i)^(?:re|subject|ref|reference|الموضوع|الموضوع)\s*[:：]")
_FOOT_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.footnotes+xml"
_FOOT_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/footnotes"
_NUM_CT = "application/vnd.openxmlformats-officedocument.wordprocessingml.numbering+xml"
_NUM_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/numbering"
CELL_PAD = 11.5                    # points of padding left and right of a cell's text (docstyle.table: 110 twips each)


_WIDER = {"georgia": 1.14, "verdana": 1.2, "tahoma": 1.05, "segoe ui": 1.05, "trebuchet ms": 1.04, "century gothic": 1.12,
          "courier new": 1.3, "consolas": 1.2}


def columns(b, room: float, font: str | None = "Calibri") -> tuple[list[float], float, bool]:
    """Column widths for a table set in `font`, measured in Helvetica: a word of Calibri may be a little wider ("Medium"
    lost its last letter to the next line), one of Georgia is."""
    from reportlab.pdfbase.pdfmetrics import stringWidth
    k = _WIDER.get((font or "").lower(), 1.0)

    def width_of(text: str, size: float, thick: bool) -> float:
        return stringWidth(text, "Helvetica-Bold" if thick else "Helvetica", size) * k + 0.8
    return M.fit_columns(M.data_rows(b), room, width_of, CELL_PAD, (11, 10, 9, 8, 7.5), b.head)


def needs_landscape(blocks: list, room: float, font: str | None = "Calibri") -> bool:
    """A table too wide for the upright page even in small print: the page is turned on its side."""
    return any(b.kind == "table" and not columns(b, room, font)[2] for b in blocks)


# ---------- numbering ---------------------------------------------------------------------------------------------

def _numbering(doc):
    """The document's numbering part's element, made when the file has none."""
    from docx.opc.packuri import PackURI
    from docx.oxml.ns import nsdecls
    from docx.parts.numbering import NumberingPart
    for rel in doc.part.rels.values():
        if rel.reltype == _NUM_REL:
            return rel.target_part.element
    part = NumberingPart.load(PackURI("/word/numbering.xml"), _NUM_CT, f"<w:numbering {nsdecls('w')}/>".encode(), doc.part.package)
    doc.part.relate_to(part, _NUM_REL)
    return part.element


def _abstract_of(doc, num_id: int):
    from docx.oxml.ns import qn
    root = _numbering(doc)
    num = next((n for n in root.findall(qn("w:num")) if n.get(qn("w:numId")) == str(num_id)), None)
    ref = num.find(qn("w:abstractNumId")).get(qn("w:val")) if num is not None else None
    return next((a for a in root.findall(qn("w:abstractNum")) if a.get(qn("w:abstractNumId")) == ref), None)


def list_of(doc, p) -> tuple[int, int, str] | None:
    """(numId, level, "bullet" or "number") of a paragraph (its own numbering or its style's), or None."""
    from docx.oxml.ns import qn
    num, lvl, el, seen = None, 0, p._p.pPr, 0
    style = p.style
    while seen < 12:
        npr = el.find(qn("w:numPr")) if el is not None else None
        if npr is not None:
            i, n = npr.find(qn("w:ilvl")), npr.find(qn("w:numId"))
            lvl = int(i.get(qn("w:val"))) if i is not None else lvl
            if n is not None:
                num = int(n.get(qn("w:val")))
                break
        if style is None:
            break
        el, style, seen = style.element.pPr, style.base_style, seen + 1
    if not num:
        return None
    a = _abstract_of(doc, num)
    fmt = None
    for x in (a.findall(qn("w:lvl")) if a is not None else []):
        if x.get(qn("w:ilvl")) == str(lvl) and x.find(qn("w:numFmt")) is not None:
            fmt = x.find(qn("w:numFmt")).get(qn("w:val"))
    return num, lvl, "bullet" if fmt in ("bullet", "none", None) else "number"


def _new_num(doc, abstract_id: str, start: int | None, level: int = 0) -> int:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    root = _numbering(doc)
    new = max((int(n.get(qn("w:numId"))) for n in root.findall(qn("w:num"))), default=0) + 1
    over = "" if start is None else (f'<w:lvlOverride w:ilvl="{level}"><w:startOverride w:val="{start}"/></w:lvlOverride>')
    el = parse_xml(f'<w:num {nsdecls("w")} w:numId="{new}"><w:abstractNumId w:val="{abstract_id}"/>{over}</w:num>')
    last = root.findall(qn("w:num"))
    if last:
        last[-1].addnext(el)
    else:
        root.append(el)
    return new


_FMT = {"number": "decimal", "roman": "lowerRoman", "ROMAN": "upperRoman", "letter": "lowerLetter", "LETTER": "upperLetter"}


def _own_abstract(doc, bullet: bool, mark: tuple = ()) -> str:
    """A list definition of our own: for a file whose styles have none, and for clauses counted (a), (b) or i., ii."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    root = _numbering(doc)
    new = str(max((int(a.get(qn("w:abstractNumId"))) for a in root.findall(qn("w:abstractNum"))), default=-1) + 1)
    fmt = "bullet" if bullet else _FMT[mark[0]] if mark else "decimal"
    before, after = mark[1:] if mark else ("", ".")
    lv = "".join(f'<w:lvl w:ilvl="{k}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/>'
                 f'<w:lvlText w:val="{chr(0x2022) if bullet else f"{before}%{k + 1}{after}"}"/><w:lvlJc w:val="left"/>'
                 f'<w:pPr><w:ind w:left="{360 * (k + 1)}" w:hanging="360"/></w:pPr></w:lvl>' for k in range(4))
    el = parse_xml(f'<w:abstractNum {nsdecls("w")} w:abstractNumId="{new}"><w:multiLevelType w:val="hybridMultilevel"/>{lv}</w:abstractNum>')
    nums = root.findall(qn("w:num"))
    if nums:
        nums[0].addprevious(el)                            # Word wants every abstractNum before the first num
    else:
        root.append(el)
    return new


# ---------- footnotes ---------------------------------------------------------------------------------------------

def _footnotes_part(doc):
    from docx.opc.packuri import PackURI
    from docx.opc.part import Part
    from docx.oxml import OxmlElement
    from docx.oxml.ns import nsdecls, qn
    for rel in doc.part.rels.values():
        if rel.reltype == _FOOT_REL:
            return rel.target_part
    sep = "".join(f'<w:footnote w:type="{t}" w:id="{i}"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
                  f'<w:r><w:{e}/></w:r></w:p></w:footnote>'
                  for t, i, e in (("separator", -1, "separator"), ("continuationSeparator", 0, "continuationSeparator")))
    blob = f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><w:footnotes {nsdecls("w")}>{sep}</w:footnotes>'.encode()
    part = Part(PackURI("/word/footnotes.xml"), _FOOT_CT, blob, doc.part.package)
    doc.part.relate_to(part, _FOOT_REL)
    root = doc.settings.element
    if root.find(qn("w:footnotePr")) is None:
        pr = OxmlElement("w:footnotePr")
        for i in ("-1", "0"):
            f = OxmlElement("w:footnote")
            f.set(qn("w:id"), i)
            pr.append(f)
        before = next((x for x in root if x.tag in (qn("w:endnotePr"), qn("w:compat"), qn("w:docVars"), qn("w:rsids"))), None)
        if before is not None:
            before.addprevious(pr)
        else:
            root.insert(0, pr)
    return part


def _footnote(doc, run_el, text: str) -> None:
    """A real Word footnote at the end of a run, numbered by Word."""
    from docx.oxml import OxmlElement, parse_xml
    from docx.oxml.ns import nsdecls, qn
    from lxml import etree
    from xml.sax.saxutils import escape
    part = _footnotes_part(doc)
    root = parse_xml(part.blob)
    new = max([int(f.get(qn("w:id"))) for f in root.findall(qn("w:footnote"))] + [0]) + 1
    small = '<w:rPr><w:sz w:val="18"/></w:rPr>'
    root.append(parse_xml(
        f'<w:footnote {nsdecls("w")} w:id="{new}"><w:p><w:pPr><w:spacing w:after="0" w:line="240" w:lineRule="auto"/></w:pPr>'
        '<w:r><w:rPr><w:sz w:val="18"/><w:vertAlign w:val="superscript"/></w:rPr><w:footnoteRef/></w:r>'
        f'<w:r>{small}<w:t xml:space="preserve"> {escape(text)}</w:t></w:r></w:p></w:footnote>'))
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    ref = OxmlElement("w:footnoteReference")
    ref.set(qn("w:id"), str(new))
    run_el.append(ref)


# ---------- the writer --------------------------------------------------------------------------------------------

def _tick_box(on: bool):
    """A tick box a click changes in Word (a content control), not a drawn sign."""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls
    f = '<w:rPr><w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:hint="eastAsia"/></w:rPr>'
    return parse_xml(
        f'<w:sdt {nsdecls("w")} xmlns:w14="{W14}"><w:sdtPr>{f}<w14:checkbox><w14:checked w14:val="{int(on)}"/>'
        '<w14:checkedState w14:val="2612" w14:font="MS Gothic"/><w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
        f'</w14:checkbox></w:sdtPr><w:sdtContent><w:r>{f}<w:t>{chr(0x2612 if on else 0x2610)}</w:t></w:r></w:sdtContent></w:sdt>')


class Writer:
    """Appends blocks at the end of a document. like: (pPr, rPr) of a paragraph of the file the plain text should look
    like; like_list: a list paragraph whose list the items join."""

    def __init__(self, doc, refs: dict, picture, room: float, docstyle=None, like=None, like_list=None, house: bool = True):
        self.doc, self.refs, self.picture, self.room, self.DS = doc, refs, picture, room, docstyle
        self.like, self.like_list, self.house = like, like_list, house
        self.left_out: list[str] = []
        self.styles = {s.name for s in doc.styles if s.type == 1}
        self.counting: dict[int, tuple[int, int, tuple]] = {}      # list level -> (numId, the number it would show next, mark)
        self.font = doc.styles["Normal"].font.name if house and "Normal" in self.styles else None
        if house:
            self._house()
        self.after: float = 0                              # space the next paragraph needs above it (after a table)
        self.toc = None

    def _house(self) -> None:
        """The looks our own documents add to Word's styles: points of a list close together whatever their level (Word
        drops the space only between two of one style), a quotation set in from the margin with a line beside it."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        for kind in ("Bullet", "Number", "Continue"):
            for k in ("", " 2", " 3"):
                if f"List {kind}{k}" in self.styles:
                    st = self.doc.styles[f"List {kind}{k}"]
                    st.paragraph_format.space_after = Pt(3)
                    for el in st.element.get_or_add_pPr().findall(qn("w:contextualSpacing")):
                        st.element.pPr.remove(el)
        if "Quote" in self.styles:
            st = self.doc.styles["Quote"]
            st.paragraph_format.left_indent = Pt(18)
            bdr, line = OxmlElement("w:pBdr"), OxmlElement("w:left")
            for k, v in (("w:val", "single"), ("w:sz", "12"), ("w:space", "8"), ("w:color", "C9D3E0")):
                line.set(qn(k), v)
            bdr.append(line)
            st.element.get_or_add_pPr().insert_element_before(
                bdr, "w:shd", "w:tabs", "w:suppressAutoHyphens", "w:bidi", "w:spacing", "w:ind", "w:jc", "w:outlineLvl", "w:rPr")

    # ---- text --------------------------------------------------------------------------------------------------
    def runs(self, par, text: str, bold: bool | None = None, size: float | None = None) -> None:
        for s in M.spans(text, self.refs):
            r = par.add_run()
            if s.note:
                r.font.superscript = True
                _footnote(self.doc, r._r, M.plain(self.refs["notes"][s.note]))
                continue
            if s.br:
                r.add_break()
                continue
            r.text = s.text if s.code else M.held(s.text)
            r.bold = True if s.bold else bold
            if s.italic:
                r.italic = True
            if s.strike:
                r.font.strike = True
            if s.under:
                r.underline = True
            if s.pos:
                setattr(r.font, "superscript" if s.pos == "sup" else "subscript", True)      # one only: None clears both
            if s.code:
                r.font.name = "Consolas"
            if size:
                from docx.shared import Pt
                r.font.size = Pt(size)
            if s.link:
                self._link(par, r, s.link)

    @staticmethod
    def _link(par, run, url: str) -> None:
        """A Word link on the words; "[terms](https://...)" was printed as typed."""
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import RGBColor
        run.font.underline, run.font.color.rgb = True, RGBColor(0x05, 0x63, 0xC1)
        link = OxmlElement("w:hyperlink")
        link.set(qn("r:id"), par.part.relate_to(url, RT.HYPERLINK, is_external=True))
        par._p.append(link)
        link.append(run._r)

    def _style(self, name: str, base: str = "Normal"):
        """The style by its English name; a built-in one the file does not hold yet is added, as Word does."""
        from docx.enum.style import WD_STYLE_TYPE
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        if name in self.styles:
            return self.doc.styles[name]
        st = self.doc.styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH, builtin=True)
        self.styles.add(name)
        if base in self.styles:
            st.base_style = self.doc.styles[base]
        if m := re.match(r"Heading (\d)", name):
            lv = int(m.group(1))
            st.font.bold, st.font.size = True, Pt({1: 15, 2: 12.5}.get(lv, 11.5))
            st.paragraph_format.keep_with_next, st.paragraph_format.space_before = True, Pt(10)
            st.paragraph_format.space_after = Pt(4)
            o = OxmlElement("w:outlineLvl")
            o.set(qn("w:val"), str(lv - 1))
            st.element.get_or_add_pPr().append(o)
        return st

    def paragraph(self, text: str = "", style: str | None = None, bold: bool | None = None):
        """A new last paragraph. Without a style it is the document's body text."""
        from docx.shared import Pt
        p = self.doc.add_paragraph()
        if style:
            p.style = self._style(style)
        elif self.like and self.like[0] is not None:
            old = p._p.pPr
            if old is not None:
                p._p.remove(old)
            p._p.insert(0, copy.deepcopy(self.like[0]))
        if text:
            self.runs(p, text, bold)
        if self.like and self.like[1] is not None and not (style or "").startswith("Heading"):
            self._look(p, self.like[1])
        if self.after:
            above = self.after + (8 if (style or "").startswith("Heading") else 0)
            p.paragraph_format.space_before = Pt(max(above, (p.paragraph_format.space_before or 0) and p.paragraph_format.space_before.pt))
            self.after = 0
        return p

    @staticmethod
    def _look(p, rpr) -> None:
        """Give the paragraph's runs the font, size and colour of `rpr`; what the text marks (bold) stays."""
        from docx.oxml.ns import qn
        for r in p._p.iter(qn("w:r")):
            own = r.find(qn("w:rPr"))
            new = copy.deepcopy(rpr)
            for tag in ("w:b", "w:bCs", "w:i", "w:iCs", "w:u", "w:strike", "w:highlight", "w:vertAlign", "w:rStyle", "w:ins", "w:del"):
                for el in new.findall(qn(tag)):
                    new.remove(el)
            if own is not None:
                for el in own:
                    twin = new.find(el.tag)
                    if twin is not None:
                        new.remove(twin)
                    new.append(copy.deepcopy(el))
                r.remove(own)
                if own.find(qn("w:sz")) is not None:       # a size of its own, for its Arabic too
                    cs_size(new)
            r.insert(0, _ordered(new))

    # ---- blocks ------------------------------------------------------------------------------------------------
    def write(self, blocks: list, level: int = 0) -> None:
        from docx.shared import Pt
        for k, b in enumerate(blocks):
            nxt = blocks[k + 1] if k + 1 < len(blocks) else None
            self.left_out += M.not_put_in(b, self.refs)
            if b.kind == "heading":
                self.paragraph(b.text, f"Heading {min(b.level, 4)}")
            elif b.kind == "para":
                self._para(b, level, blocks[k - 1] if k else None)
            elif b.kind == "list":
                self._list(b, level + 1)
                last = self.doc.paragraphs[-1] if self.doc.paragraphs else None
                if self.house and not level and nxt is not None and nxt.kind != "heading" and last is not None:
                    last.paragraph_format.space_after = Pt(8)
            elif b.kind == "table":
                self._table(b)
            elif b.kind == "code":
                self._code(b, level)
            elif b.kind == "image":
                n = len(self.doc.paragraphs)
                why = self.picture(self.doc, b.text, b.src)
                if why:
                    self.left_out.append(why)
                elif len(self.doc.paragraphs) > n and nxt is not None and nxt.caption:
                    self.doc.paragraphs[-1].paragraph_format.keep_with_next = True
            elif b.kind == "quote":
                for q in b.blocks:
                    if q.kind == "para":
                        for ln in q.lines:
                            self.paragraph(ln, "Quote")
                    else:
                        self.write([q], level)
            elif b.kind == "rule":
                self._rule()
            elif b.kind == "page":
                self.doc.add_page_break()
            elif b.kind == "toc":
                self._toc_start(b)

    def _para(self, b, level: int, prev) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt, RGBColor
        from meshpool_harness import rtl as RTL
        lines = b.lines
        made = []
        for k, ln in enumerate(lines):
            h = self.DS.bold_heading(ln) if self.DS and self.house and not level and not b.sign and not b.caption else None
            alone = (len(lines) == 1 or (k + 1 < len(lines) and len(lines[k + 1]) >= 40))
            if h and alone and not _SUBJECT.match(h):      # a line that is only a bold label: a Heading 2, not Normal
                made.append(self.paragraph(h, "Heading 2"))
                continue
            p = self.paragraph(ln, None if not level else f"List Continue{'' if level < 2 else f' {min(level, 3)}'}")
            made.append(p)
            if b.caption:
                p.alignment = WD_ALIGN_PARAGRAPH.CENTER if prev is not None and prev.kind == "image" else None
                for r in p.runs:
                    r.font.size, r.font.color.rgb = Pt(9), RGBColor(0x44, 0x54, 0x6A)
                    cs_size(r._r.rPr)
        if any(RTL.is_rtl(ln) for ln in lines):            # the e-mail or phone under an Arabic name stands under it, not on the far side
            for p in made:
                if len(p.text.split()) == 1 and not RTL.has_rtl(p.text) or not any(c.isalpha() for c in p.text):
                    p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        for p in made[:-1]:                                # an address, "To: / Date:" lines: one block, set tight
            if not p.style.name.startswith("Heading"):
                p.paragraph_format.space_after = Pt(0)
        if made and (b.gap >= 2 or b.sign):
            made[0].paragraph_format.space_before = Pt(max(36 if b.sign else 0, min(90, 13 * b.gap)))
            if b.sign and len(self.doc.paragraphs) > len(made):
                self.doc.paragraphs[-len(made) - 1].paragraph_format.keep_with_next = True

    def _list(self, b, level: int) -> None:
        from docx.shared import Pt
        for it in b.items:
            first = it.blocks[0] if it.blocks and it.blocks[0].kind == "para" else None
            lines = first.lines if first else [""]
            if it.task is not None:
                p = self.paragraph()
                p._p.append(_tick_box(it.task))
                p.add_run("\u00a0")
                self.runs(p, "\n".join(lines))
                pf = p.paragraph_format
                pf.left_indent, pf.first_line_indent, pf.space_after = Pt(18 * level), Pt(-18), Pt(3)
            else:
                p = self._item(b, it, level)
                self.runs(p, "\n".join(lines))
                if self.like and self.like[1] is not None:
                    self._look(p, self.like[1])
            self.write(it.blocks[1:] if first else it.blocks, level)

    def _item(self, b, it, level: int):
        """A paragraph with the bullet or number of this item."""
        from docx.oxml.ns import qn
        want = "number" if b.ordered else "bullet"
        if self.like_list is not None and level == 1:      # it joins the list it is put into
            p = self.doc.add_paragraph()
            if p._p.pPr is not None:
                p._p.remove(p._p.pPr)
            p._p.insert(0, copy.deepcopy(self.like_list._p.pPr))
            return p
        name = f"List {'Number' if b.ordered else 'Bullet'}{'' if level == 1 else f' {min(level, 3)}'}"
        num_id = None
        if name in self.styles:
            p = self.paragraph(style=name)
            ppr = self.doc.styles[name].element.pPr
            base = ppr.numPr.numId.val if ppr is not None and ppr.numPr is not None and ppr.numPr.numId is not None else None
            abstract = _abstract_of(self.doc, base) if base else None
        else:
            p = self.paragraph(style="List Paragraph" if "List Paragraph" in self.styles else None)
            base = abstract = None
        if b.ordered or base is None:
            if b.mark:                                     # the style's own list counts 1. 2. 3.
                abstract = None
            have = self.counting.get(level)
            if have and have[2] == b.mark and have[1] == it.number and (b.ordered or have[1] == 0):
                num_id = have[0]                           # the list goes on counting after what stood between
            else:
                ref = abstract.get(qn("w:abstractNumId")) if abstract is not None else _own_abstract(self.doc, want == "bullet", b.mark)
                num_id = _new_num(self.doc, ref, it.number if b.ordered else None, 0 if abstract is not None else level - 1)
            self.counting[level] = (num_id, it.number + 1 if b.ordered else 0, b.mark)
            for deeper in [x for x in self.counting if x > level]:
                del self.counting[deeper]
            ppr = p._p.get_or_add_pPr()
            ppr.get_or_add_numPr().get_or_add_numId().val = num_id
            ppr.numPr.get_or_add_ilvl().val = 0 if abstract is not None else min(level, 4) - 1
        if level > 3 and abstract is not None:
            from docx.shared import Pt
            p.paragraph_format.left_indent, p.paragraph_format.first_line_indent = Pt(18 * level), Pt(-18)
        return p

    def _table(self, b) -> None:
        from docx.enum.text import WD_ALIGN_PARAGRAPH
        from docx.shared import Pt
        from docx.oxml.ns import qn
        from meshpool_harness import rtl as RTL
        last = self.doc.element.body[-2] if len(self.doc.element.body) > 1 else None
        if last is not None and last.tag == qn("w:tbl"):   # two tables in a row would become one in Word
            self.paragraph().paragraph_format.space_after = Pt(0)
        widths, size, _ = columns(b, self.room, self.font or "Calibri")
        if self.house and RTL.is_rtl(" ".join(M.plain(c) for r in b.rows for c in r)):
            widths = [w * self.room / sum(widths) for w in widths]       # a narrow one would stand on the far side
        side = {"right": WD_ALIGN_PARAGRAPH.RIGHT, "center": WD_ALIGN_PARAGRAPH.CENTER}
        sides = M.aligns(b)
        # a short table stands whole on one page: one row of eight was left behind at the foot of the page before (26 Dec 2026)
        whole = len(b.rows) <= 12 and all(len(c) <= 60 for r in b.rows for c in map(M.plain, r))
        t = self.doc.add_table(rows=len(b.rows), cols=len(b.rows[0]))
        if "Table Grid" in {s.name for s in self.doc.styles if s.type == 3}:
            t.style = "Table Grid"
        else:
            _borders(t)
        for ci, w in enumerate(widths):
            t.columns[ci].width = Pt(w)
        for ri, row in enumerate(b.rows):
            for ci, cell in enumerate(t.rows[ri].cells):
                cell.width = Pt(widths[ci])
                p = cell.paragraphs[0]
                self.runs(p, row[ci], True if ri == 0 and b.head else None, size if size != 11 else None)
                if sides[ci] in side:
                    p.alignment = side[sides[ci]]
                p.paragraph_format.space_after = Pt(0)
                if ri < 1 and len(b.rows) > 2 or whole and ri < len(b.rows) - 1:
                    p.paragraph_format.keep_with_next = True         # the header is never alone at the foot of a page
        for ri in M.group_rows(b):
            row = t.rows[ri].cells
            row[0].merge(row[-1])
            row[0].paragraphs[0].paragraph_format.keep_with_next = True
        if self.DS:
            self.DS.table(t, header=b.head)
            if self.house:
                _borders(t, "BFC9D6")
                self.DS.table_look(t, header=b.head)
        self.after = 8

    def _code(self, b, level: int) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        p = self.paragraph()
        if self.like and p._p.pPr is not None:
            p._p.remove(p._p.pPr)
        r = p.add_run(b.text)
        r.font.name, r.font.size = "Consolas", Pt(9)
        pf = p.paragraph_format
        pf.line_spacing, pf.space_after = 1.05, Pt(8)
        pf.left_indent = Pt(18 * level) if level else None
        shd = OxmlElement("w:shd")
        for k, v in (("w:val", "clear"), ("w:color", "auto"), ("w:fill", "F4F6F9")):
            shd.set(qn(k), v)
        p._p.get_or_add_pPr().insert_element_before(shd, "w:tabs", "w:suppressAutoHyphens", "w:bidi", "w:spacing", "w:ind", "w:jc", "w:rPr")

    def _rule(self) -> None:
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        p = self.doc.add_paragraph()
        p.paragraph_format.space_after = Pt(6)
        bdr, line = OxmlElement("w:pBdr"), OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "4"), ("w:space", "1"), ("w:color", "C9D3E0")):
            line.set(qn(k), v)
        bdr.append(line)
        p._p.get_or_add_pPr().insert_element_before(bdr, "w:shd", "w:tabs", "w:bidi", "w:spacing", "w:ind", "w:jc", "w:rPr")
        r = p.add_run()
        r.font.size = Pt(4)

    # ---- contents list -----------------------------------------------------------------------------------------
    def _toc_start(self, b) -> None:
        from meshpool_harness import rtl as RTL
        word = b.text or ("المحتويات" if RTL.is_rtl(" ".join(p.text for p in self.doc.paragraphs)) else "Contents")
        self.toc = self.paragraph(word, "TOC Heading")
        if self.house and "Heading 2" in self.styles:
            self.toc.runs[0].font.size = self.doc.styles["Heading 2"].font.size

    def finish(self) -> None:
        """Fill the contents list, now that every heading is there. Word's own field, its entries links; number_contents
        adds the page numbers."""
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        from docx.shared import Pt
        if self.toc is None:
            return
        ps = self.doc.paragraphs
        at = next(i for i, p in enumerate(ps) if p._p is self.toc._p)

        def lv(p):
            m = re.match(r"Heading (\d)$", p.style.name if p.style is not None else "")
            return int(m.group(1)) if m and p.text.strip() else 0
        heads = [(lv(p), p) for p in ps[at + 1:] if lv(p)]
        if not heads:
            self.toc._p.getparent().remove(self.toc._p)
            return
        top = 2 if [lv(p) for p in ps].count(1) == 1 and any(lv(p) == 1 for p in ps[:at]) else 1
        top = max(top, min(v for v, _ in heads))
        heads = [(v, p) for v, p in heads if top <= v <= top + 2]

        def mark(r, kind):
            f = OxmlElement("w:fldChar")
            f.set(qn("w:fldCharType"), kind)
            r._r.append(f)
        prev, first = self.toc._p, True
        for k, (v, h) in enumerate(heads):
            name = f"_Toc{100000 + k}"
            a, z = OxmlElement("w:bookmarkStart"), OxmlElement("w:bookmarkEnd")
            a.set(qn("w:id"), str(9000 + k))
            a.set(qn("w:name"), name)
            z.set(qn("w:id"), str(9000 + k))
            if h._p.pPr is not None:
                h._p.pPr.addnext(a)
            else:
                h._p.insert(0, a)
            h._p.append(z)
            p = self.doc.add_paragraph(style=self._style(f"toc {v - top + 1}"))
            p.paragraph_format.left_indent, p.paragraph_format.space_after = Pt(14 * (v - top)), Pt(3)
            if first:
                mark(p.add_run(), "begin")
                r = p.add_run()
                code = OxmlElement("w:instrText")
                code.set(qn("xml:space"), "preserve")
                code.text = f' TOC \\o "{top}-{top + 2}" \\h \\z \\u '
                r._r.append(code)
                mark(p.add_run(), "separate")
                first = False
            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), name)
            link.set(qn("w:history"), "1")
            link.append(p.add_run(h.text)._r)
            p._p.append(link)
            if k == len(heads) - 1:
                mark(p.add_run(), "end")
                p.paragraph_format.space_after = Pt(12)
            prev.addnext(p._p)
            prev = p._p


def contents_pages(pdf, names: int) -> list[int]:
    """The page each contents entry leads to, read from its link in the document printed as a PDF; [] when a link is
    missing. A number is only written when it is known."""
    from pypdf import PdfReader
    r = PdfReader(str(pdf))
    at = {p.indirect_reference.idnum: k for k, p in enumerate(r.pages, 1)}
    seen: list[tuple] = []                                 # (page, height on it, where it leads): a PDF lists links in any order
    for k, page in enumerate(r.pages):
        for a in page.get("/Annots") or []:
            a = a.get_object()
            box = [float(x) for x in a["/Rect"]]
            if abs(box[2] - box[0]) < 12:                  # the small number of a footnote links to its note
                continue
            d = a.get("/Dest") or (a.get("/A") or {}).get("/D")
            if isinstance(d, str):
                d = (r.named_destinations.get(d) or {}).get("/Page") if d in r.named_destinations else None
                d = [d] if d is not None else None
            if d and getattr(d[0], "idnum", None) in at:
                seen.append((k, -max(box[1], box[3]), at[d[0].idnum]))
    out = [n for _, _, n in sorted(seen)]
    return out if len(out) == names and out == sorted(out) else []


def contents_entries(doc) -> list:
    """The paragraphs of the contents list."""
    from docx.oxml.ns import qn
    return [p for p in doc.paragraphs if any((h.get(qn("w:anchor")) or "").startswith("_Toc") for h in p._p.findall(qn("w:hyperlink")))]


def number_contents(doc, pages: list[int], room: float) -> None:
    """Dots and a page number at the end of each contents entry, as Word writes them itself (a PAGEREF field)."""
    from docx.enum.text import WD_TAB_ALIGNMENT, WD_TAB_LEADER
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    from docx.shared import Pt
    ns = nsdecls("w")
    for p, n in zip(contents_entries(doc), pages):
        p.paragraph_format.tab_stops.add_tab_stop(Pt(room), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        link = p._p.find(qn("w:hyperlink"))
        for x in ("<w:tab/>", '<w:fldChar w:fldCharType="begin"/>',
                  f'<w:instrText xml:space="preserve"> PAGEREF {link.get(qn("w:anchor"))} \\h </w:instrText>',
                  '<w:fldChar w:fldCharType="separate"/>', f"<w:t>{n}</w:t>", '<w:fldChar w:fldCharType="end"/>'):
            link.append(parse_xml(f"<w:r {ns}>{x}</w:r>"))


_RPR_ORDER = ("rStyle rFonts b bCs i iCs caps smallCaps strike dstrike outline shadow emboss imprint noProof snapToGrid vanish "
              "webHidden color spacing w kern position sz szCs highlight u effect bdr shd fitText vertAlign rtl cs em lang "
              "eastAsianLayout specVanish oMath").split()


def _ordered(rpr):
    """A run's properties in the order Word's schema asks for."""
    def key(el):
        name = el.tag.rsplit("}", 1)[-1]
        return _RPR_ORDER.index(name) if name in _RPR_ORDER else 99
    kids = sorted(rpr, key=key)
    for el in kids:
        rpr.remove(el)
    for el in kids:
        rpr.append(el)
    return rpr


def picture(path, data=None) -> tuple:
    """(what to read it from, width, height, dots per inch) of a picture file for a Word file, a PDF or a slide. A phone photo
    held upright is stored on its side with a turn mark, which none of these follow: it is turned here. Of a kind they do not
    take it becomes PNG. Else the file's own bytes; the file itself is never changed. data: read from this instead."""
    import io
    import struct
    from PIL import Image, ImageOps
    with Image.open(data or path) as im:
        kind, dpi = (im.format or "").upper().replace("MPO", "JPEG"), im.info.get("dpi")
        taken, broken = kind in ("PNG", "JPEG", "GIF", "BMP", "TIFF"), (SyntaxError, ValueError, OSError, struct.error)
        try:
            turned = im.getexif().get(274) in range(2, 9)
        except broken:                                     # a broken mark: as it lies, and saved without it
            turned = None
        if turned or turned is None or data is None and not taken:
            try:
                shown = ImageOps.exif_transpose(im) if turned else im
                keep, out = {"dpi": dpi} if dpi else {}, io.BytesIO()
                if kind == "JPEG":
                    shown.save(out, "JPEG", quality=92, icc_profile=shown.info.get("icc_profile"), **keep)
                else:
                    (shown if shown.mode in ("1", "L", "P", "RGB") else shown.convert("RGBA")).save(out, "PNG", **keep)
                data, im = out, shown
            except broken:                                 # its last bytes are missing: viewers still show it, so it goes in as it is
                if data is None and not taken:
                    raise
        w, h = im.size
    if data is not None:
        data.seek(0)
    return data if data is not None else str(path), w, h, max(float((dpi or (96, 96))[0] or 96), 1.0)


def cs_size(rpr, arabic: bool = False) -> None:
    """Arabic and Hebrew take their size from w:szCs: where a run has one, or is such text, it follows a new w:sz."""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    sz, cs = rpr.find(qn("w:sz")), rpr.find(qn("w:szCs"))
    if cs is None and (arabic or rpr.find(qn("w:rtl")) is not None):
        cs = OxmlElement("w:szCs")
        sz.addnext(cs)
    if cs is not None:
        cs.set(qn("w:val"), sz.get(qn("w:val")))


def _borders(t, colour: str = "auto") -> None:
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    sides = "".join(f'<w:{s} w:val="single" w:sz="4" w:space="0" w:color="{colour}"/>'
                    for s in ("top", "left", "bottom", "right", "insideH", "insideV"))
    pr = t._tbl.tblPr
    old = pr.find(qn("w:tblBorders"))
    if old is not None:
        pr.remove(old)
    el = parse_xml(f'<w:tblBorders {nsdecls("w")}>{sides}</w:tblBorders>')
    before = next((x for x in pr if x.tag in (qn("w:shd"), qn("w:tblLayout"), qn("w:tblCellMar"), qn("w:tblLook"))), None)
    if before is not None:
        before.addprevious(el)
    else:
        pr.append(el)
