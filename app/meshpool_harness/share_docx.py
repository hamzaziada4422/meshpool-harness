"""A chat as a Word file (the document of share_read.py), and as a PDF made from that file by the app's own LibreOffice.

Everything can be edited in Word: headings are heading styles, lists are numbered by Word, tables are tables whose first
row comes again on each page, formulas are Word's own. The body is written as one piece of XML: python-docx, cell by
cell, needed minutes for a table of a thousand rows."""
from __future__ import annotations

import datetime
import io
import re
import shutil
import tempfile
import time
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from lxml import etree

from meshpool_harness import share_md as MD
from meshpool_harness.share_html import shift
from meshpool_harness.share_omml import omml
from meshpool_harness.share_read import _ARABIC, PHONE, is_rtl, svg_picture
from meshpool_harness.share_svg import clean_math
from meshpool_harness.share_words import NOT_INSIDE, WORDS

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
_NS = (f'xmlns:w="{W}" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
       'xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math"')
PAPER = {"A4": (11906, 16838), "Letter": (12240, 15840)}       # twentieths of a point
MARGIN = 1304                                                  # 23 mm
CHECK = ("\u2610", "\u2612")                                 # Word's own boxes; the one with a tick comes as a coloured picture
STEP = 425                                                     # how far each list level moves in
PDF_TIMEOUT_S = 240
_AR = _ARABIC.pattern
_LA = "[A-Za-z\u00c0-\u024f\u0370-\u052f]"
_IN_RTL = re.compile(f"({_LA}(?:[^{_AR[1:-1]}\n]*[A-Za-z\u00c0-\u024f\u0370-\u052f0-9])?|{PHONE.pattern})")
_IN_LTR = re.compile(f"({_AR}(?:[^A-Za-z\u00c0-\u024f\u0370-\u052f]*{_AR})?)")


class NoPdf(Exception):
    """The PDF could not be made here."""


def _style(sid, name, kind="paragraph", based="Normal", ppr="", rpr="", more="", default=False):
    return (f'<w:style w:type="{kind}"{" w:default=" + chr(34) + "1" + chr(34) if default else ""} w:styleId="{sid}"><w:name w:val="{name}"/>'
            + (f'<w:basedOn w:val="{based}"/>' if based and not default else "") + more
            + (f"<w:pPr>{ppr}</w:pPr>" if ppr else "") + (f"<w:rPr>{rpr}</w:rPr>" if rpr else "") + "</w:style>")


def _size(pt):
    return f'<w:sz w:val="{round(pt * 2)}"/><w:szCs w:val="{round(pt * 2)}"/>'


def _font(name, cs="Arial"):
    return f'<w:rFonts w:ascii="{name}" w:hAnsi="{name}" w:eastAsia="{name}" w:cs="{cs}"/>'


def _styles() -> str:
    bold, q = "<w:b/><w:bCs/>", "<w:qFormat/>"
    head = "".join(
        _style(f"Heading{n}", f"heading {n}", more='<w:next w:val="Normal"/>' + q, rpr=bold + color + _size(pt),
               ppr=f'<w:keepNext/><w:keepLines/><w:spacing w:before="{before}" w:after="{after}"/><w:outlineLvl w:val="{n - 1}"/>')
        for n, pt, before, after, color in (
            (1, 11, 360, 60, '<w:color w:val="5B5E66"/>'), (2, 15, 280, 80, ""), (3, 13, 240, 80, ""), (4, 11.5, 200, 60, ""), (5, 11, 200, 60, ""),
            (6, 11, 200, 60, '<w:color w:val="5B5E66"/>')))
    line = '<w:{} w:val="single" w:sz="4" w:space="0" w:color="C9CCD3"/>'
    return (f'<w:styles {_NS}><w:docDefaults><w:rPrDefault><w:rPr>{_font("Calibri")}<w:color w:val="1C1D20"/>{_size(11)}'
            '<w:lang w:val="en-US" w:eastAsia="en-US" w:bidi="ar-SA"/></w:rPr></w:rPrDefault>'
            '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            + _style("Normal", "Normal", default=True, more=q)
            + '<w:style w:type="character" w:default="1" w:styleId="DefaultParagraphFont"><w:name w:val="Default Paragraph Font"/></w:style>'
            '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:tblPr><w:tblInd w:w="0" w:type="dxa"/>'
            '<w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/><w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
            + _style("Title", "Title", more='<w:next w:val="Normal"/>' + q, ppr='<w:keepNext/><w:spacing w:after="200" w:line="240" w:lineRule="auto"/>', rpr=bold + _size(21)) + head
            + _style("ListParagraph", "List Paragraph", ppr='<w:spacing w:after="120"/><w:contextualSpacing/>', more=q)
            + _style("Quote", "Quote", rpr='<w:color w:val="5B5E66"/>', more=q)
            + _style("Code", "Code", ppr='<w:shd w:val="clear" w:color="auto" w:fill="F4F5F7"/><w:spacing w:before="60" w:after="160" w:line="250" w:lineRule="auto"/><w:jc w:val="left"/>',
                     rpr=_font("Consolas", "Courier New") + "<w:noProof/>" + _size(9.5), more=q)
            + _style("TableText", "Table text", ppr='<w:spacing w:before="40" w:after="40" w:line="240" w:lineRule="auto"/>', rpr=_size(10))
            + _style("TableText2", "Table text small", based="TableText", rpr=_size(8.5)) + _style("TableText3", "Table text smallest", based="TableText", rpr=_size(7))
            + _style("Small", "Small text", rpr='<w:color w:val="5B5E66"/>' + _size(9.5)) + _style("Footer", "footer", ppr='<w:spacing w:after="0"/><w:jc w:val="center"/>', rpr='<w:color w:val="5B5E66"/>' + _size(9))
            + _style("Hyperlink", "Hyperlink", kind="character", based="DefaultParagraphFont", rpr='<w:color w:val="0B5CAD"/><w:u w:val="single"/>')
            + _style("InlineCode", "Inline code", kind="character", based="DefaultParagraphFont",
                     rpr=_font("Consolas", "Courier New") + "<w:noProof/>" + _size(10) + '<w:shd w:val="clear" w:color="auto" w:fill="F0F1F4"/>')
            + '<w:style w:type="table" w:customStyle="1" w:styleId="PlainTable"><w:name w:val="Plain lines"/><w:basedOn w:val="TableNormal"/><w:tblPr><w:tblBorders>'
            + "".join(line.format(x) for x in ("top", "left", "bottom", "right", "insideH", "insideV")) + "</w:tblBorders></w:tblPr></w:style></w:styles>")


def _levels(num: bool, side: str = "left") -> str:
    out = []
    for i in range(9):
        fmt, text, font = ("decimal", f"%{i + 1}.", "") if num else ("bullet", "\u2022\u2013"[i % 2], f"<w:rPr>{_font('Arial')}</w:rPr>")
        out.append(f'<w:lvl w:ilvl="{i}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{text}"/><w:lvlJc w:val="{side}"/>'
                   f'<w:pPr><w:ind w:left="{STEP * (i + 1)}" w:hanging="{STEP}"/></w:pPr>{font}</w:lvl>')
    return "".join(out)


class _Doc:
    def __init__(self, doc: dict, rich: dict, paper: str, pdf: bool):
        import docx
        self.d = docx.Document()
        self.doc, self.rich, self.rtl, self.pdf = doc, rich, doc["rtl"], pdf
        self.say = WORDS["ar" if self.rtl else "en"]
        self.paper = PAPER.get(paper, PAPER["A4"])
        self.width = self.paper[0] - 2 * MARGIN
        self.nums: list = []                             # the first number of each numbered list
        self.maths: dict = {}
        self.pics: dict = {}
        self.n_pic = 0

    # -------------------------------------------------------------------------------------------- words
    def text(self, s: str, rpr: str, rtl: bool) -> str:
        if not s:
            return ""
        t = lambda x: f'<w:t xml:space="preserve">{escape(x)}</w:t>'          # noqa: E731
        if not rtl and not _ARABIC.search(s):
            return f"<w:r>{f'<w:rPr>{rpr}</w:rPr>' if rpr else ''}{t(s)}</w:r>"
        out = []
        for i, seg in enumerate((_IN_RTL if rtl else _IN_LTR).split(s)):
            if not seg:
                continue
            right = (i % 2 == 0) == rtl
            if self.pdf and rtl and not right and PHONE.fullmatch(seg):
                seg = "\u2066" + seg + "\u2069"          # LibreOffice orders by the characters alone, not by the run
            pr = rpr + ("<w:rtl/>" if right else "")
            out.append(f"<w:r>{f'<w:rPr>{pr}</w:rPr>' if pr else ''}{t(seg)}</w:r>")
        return "".join(out)

    def ins(self, xs, rtl: bool, fmt=frozenset(), link=False) -> str:
        rpr = (('<w:rStyle w:val="Hyperlink"/>' if link else "") + ("<w:b/><w:bCs/>" if "b" in fmt else "") + ("<w:i/><w:iCs/>" if "i" in fmt else "")
               + ("<w:strike/>" if "s" in fmt else "") + ('<w:vertAlign w:val="superscript"/>' if "sup" in fmt else '<w:vertAlign w:val="subscript"/>' if "sub" in fmt else ""))
        out = []
        for x in xs:
            k = x[0]
            if k == "text":
                out.append(self.text(x[1], rpr, rtl))
            elif k == "br":
                out.append("<w:r><w:br/></w:r>")
            elif k == "code":
                out.append(self.text(x[1], '<w:rStyle w:val="InlineCode"/>' + ("<w:b/><w:bCs/>" if "b" in fmt else ""), False))
            elif k == "math":
                out.append(self.math(x[1], x[2]))
            elif k == "img":
                out.append(self.picture(x[1], x[2]))
            elif k == "a":
                inner = self.ins(x[2], rtl, fmt, True)
                if link or "<w:hyperlink" in inner:
                    out.append(inner)
                else:
                    from docx.opc.constants import RELATIONSHIP_TYPE as RT
                    out.append(f'<w:hyperlink r:id="{self.d.part.relate_to(x[1], RT.HYPERLINK, is_external=True)}">{inner}</w:hyperlink>')
            else:
                out.append(self.ins(x[1], rtl, fmt | {k}, link))
        return "".join(out)

    def math(self, tex: str, display: bool = False) -> str:
        """Word's own formula. In the PDF a picture of it: the app's LibreOffice comes without its formula part, and a
        formula it cannot draw would be a gap in the sentence. With neither, the source."""
        if self.pdf:
            if got := self.rich["formulas"].get((tex, display)):
                return self.picture(got[0], tex, got[1] / got[0]["w"] * 11 / 12)       # drawn for 12 point letters
            return self.text(tex, '<w:rStyle w:val="InlineCode"/>', False)
        if (tex, display) not in self.maths:
            m = clean_math(self.rich["math"].get(tex))
            o = omml(m, display) if m is not None else None
            self.maths[tex, display] = etree.tostring(o, encoding="unicode") if o is not None else ""
        return self.maths[tex, display] or self.text(tex, '<w:rStyle w:val="InlineCode"/>', False)

    def picture(self, pic: dict, words: str, scale: float = 1.0) -> str:
        """A picture at its own size, or as wide as the text when it is wider."""
        data = pic["data"]
        if id(pic) not in self.pics:
            self.pics[id(pic)] = self.d.part.get_or_add_image(io.BytesIO(data))[0]
        w, h = pic["w"] * scale * 9525, pic["h"] * scale * 9525
        most_w, most_h = self.width * 635, (self.paper[1] - 2 * MARGIN) * 635 * 0.8
        k = min(1.0, most_w / w, most_h / h)
        self.n_pic += 1
        cx, cy, a, p = max(1, int(w * k)), max(1, int(h * k)), "http://schemas.openxmlformats.org/drawingml/2006/main", "http://schemas.openxmlformats.org/drawingml/2006/picture"
        return ('<w:r><w:drawing><wp:inline xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" distT="0" distB="0" distL="0" distR="0">'
                f'<wp:extent cx="{cx}" cy="{cy}"/><wp:docPr id="{self.n_pic}" name="Picture {self.n_pic}" descr={quoteattr(words[:900])}/>'
                f'<a:graphic xmlns:a="{a}"><a:graphicData uri="{p}"><pic:pic xmlns:pic="{p}"><pic:nvPicPr><pic:cNvPr id="{self.n_pic}" name="Picture {self.n_pic}"/><pic:cNvPicPr/></pic:nvPicPr>'
                f'<pic:blipFill><a:blip r:embed="{self.pics[id(pic)]}"/><a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{cx}" cy="{cy}"/></a:xfrm>'
                '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>')

    # -------------------------------------------------------------------------------------------- paragraphs
    def p(self, runs: str, style="", rtl=False, num=None, ind=0, hang=0, quote=0, jc="", keep=False) -> str:
        side = "right" if rtl else "left"
        ppr = (f'<w:pStyle w:val="{style}"/>' if style else "") + ("<w:keepNext/>" if keep else "")
        if num:
            ppr += f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>'
        if quote:
            ppr += f'<w:pBdr><w:{side} w:val="single" w:sz="18" w:space="8" w:color="C9CCD3"/></w:pBdr>'
        ppr += "<w:bidi/>" if rtl else ""
        if not num and (ind or quote):
            ppr += f'<w:ind w:left="{ind + 260 * quote}"' + (f' w:hanging="{hang}"' if hang else "") + "/>"
        ppr += f'<w:jc w:val="{jc}"/>' if jc else ""
        if self.pdf and "<w:drawing" in runs and "<w:t" in runs:      # a formula stands with its middle on the line, not on top of it
            ppr += '<w:textAlignment w:val="center"/>'
        return f"<w:p>{f'<w:pPr>{ppr}</w:pPr>' if ppr else ''}{runs}</w:p>"

    def blocks(self, bl, up: int, depth=0, quote=0, first=None) -> str:
        """first: how the first paragraph of a list item is marked, (list, level) or the box of a task."""
        out, ind = [], STEP * depth
        for b in bl:
            t, mark = b["t"], first
            first = None
            rtl = is_rtl(MD.words([b]), self.rtl)
            if mark is not None and t != "p":            # an item that begins with code or a table: its mark on a line of its own
                out.append(self.p("" if isinstance(mark, tuple) else self.text(mark, "", rtl), "ListParagraph", rtl, num=mark if isinstance(mark, tuple) else None, ind=ind))
                mark = None
            if t == "p":
                runs = self.ins(b["in"], rtl)
                if isinstance(mark, str):
                    out.append(self.p(self.text(mark + " ", "", rtl) + runs, "ListParagraph", rtl, ind=ind, hang=STEP // 2, quote=quote))
                else:
                    style = "ListParagraph" if mark or depth else "Quote" if quote else ""
                    out.append(self.p(runs, style, rtl, num=mark, ind=ind, quote=quote))
            elif t == "h":
                out.append(self.p(self.ins(b["in"], rtl), f"Heading{max(1, min(6, b['level'] + up))}", rtl, ind=ind, quote=quote))
            elif t == "hr":
                out.append('<w:p><w:pPr><w:pBdr><w:bottom w:val="single" w:sz="4" w:space="1" w:color="C9CCD3"/></w:pBdr></w:pPr></w:p>')
            elif t == "code":
                out.append(self.code(b["text"], ind, quote))
            elif t == "math":
                got = self.math(b["tex"], True)
                own = got.startswith("<m:")
                out.append(self.p(f"<m:oMathPara>{got}</m:oMathPara>" if own else got, jc="" if own else "center"))
            elif t == "diagram":
                out.append(self.diagram(b["src"], ind, quote))
            elif t == "quote":
                out.append(self.blocks(b["blocks"], up, depth, min(quote + 1, 5)))
            elif t == "list":
                level = min(depth, 8)
                if b["ordered"]:
                    self.nums.append((b["start"], level))
                    num = (len(self.nums) + 1, level)
                else:
                    num = (1, level)
                for it in b["items"]:
                    box = None if it["check"] is None else CHECK[bool(it["check"])]
                    out.append(self.blocks(it["blocks"], up, min(depth + 1, 9), quote, box or num) if it["blocks"] else self.p("", "ListParagraph", self.rtl, num=num))
            elif t == "table":
                out.append(self.table(b, rtl))
        return "".join(out)

    def code(self, text: str, ind=0, quote=0) -> str:
        rows = [f'<w:t xml:space="preserve">{escape(ln.expandtabs(4))}</w:t>' if ln else "" for ln in text.split("\n")]
        return self.p("<w:r>" + "<w:br/>".join(rows) + "</w:r>", "Code", ind=ind, quote=quote)

    def diagram(self, src: str, ind=0, quote=0) -> str:
        d = self.rich["diagrams"].get(src) or {}
        if "word" not in d:
            d["word"] = d.get("picture") or (svg_picture(d["svg"]) if d.get("svg") else None)
        return self.p(self.picture(d["word"], self.say["diagram"] + ": " + src, 0.5), jc="center", quote=quote) if d["word"] else self.code(src, ind, quote)

    def table(self, b, rtl: bool) -> str:
        n = len(b["head"])
        style = "TableText" if n <= 5 else "TableText2" if n <= 8 else "TableText3"
        wide = self.widths(b, 5.4 if n <= 5 else 4.6 if n <= 8 else 3.8)
        jc = [{"right": "" if rtl else "right", "center": "center"}.get(a, "") for a in b["align"]]      # in a line read from the right, the right is where it starts

        def row(cells, head=False):
            tcs = []
            for i, c in enumerate(cells):
                r = is_rtl(MD.words(c), rtl)
                side = jc[i] if r == rtl or jc[i] == "center" else ("right" if rtl and b["align"][i] == "right" else "" if b["align"][i] != "right" else "")
                tcs.append(f'<w:tc><w:tcPr><w:tcW w:w="{wide[i]}" w:type="dxa"/>' + ('<w:shd w:val="clear" w:color="auto" w:fill="F0F1F4"/>' if head else "")
                           + f'</w:tcPr>{self.p(self.ins(c, r, frozenset("b") if head else frozenset()), style, r, jc=side)}</w:tc>')
            return f'<w:tr><w:trPr><w:cantSplit/>{"<w:tblHeader/>" if head else ""}</w:trPr>{"".join(tcs)}</w:tr>'
        mar = "" if n <= 5 else f'<w:tblCellMar><w:left w:w="{70 if n <= 8 else 45}" w:type="dxa"/><w:right w:w="{70 if n <= 8 else 45}" w:type="dxa"/></w:tblCellMar>'
        return ('<w:tbl><w:tblPr><w:tblStyle w:val="PlainTable"/>' + ("<w:bidiVisual/>" if rtl else "") + f'<w:tblW w:w="{sum(wide)}" w:type="dxa"/><w:tblLayout w:type="fixed"/>{mar}</w:tblPr>'
                f'<w:tblGrid>{"".join(f"<w:gridCol w:w={chr(34)}{x}{chr(34)}/>" for x in wide)}</w:tblGrid>' + row(b["head"], True) + "".join(row(r) for r in b["rows"])
                + '</w:tbl><w:p><w:pPr><w:spacing w:after="80" w:line="120" w:lineRule="exact"/></w:pPr></w:p>')

    def widths(self, b, char_pt: float) -> list:
        """Each column by what stands in it: its longest word always fits when there is room, long texts share the rest."""
        rows = [b["head"], *b["rows"][:400]]
        cols = [[MD.words(r[i]) for r in rows] for i in range(len(b["head"]))]
        least = [min(18, max((len(x) for c in col for x in c.split()), default=1)) + 3 for col in cols]
        want = [max(lo, min(46, max((len(c) for c in col), default=1)) + 3) for lo, col in zip(least, cols)]
        room = self.width / 20 / char_pt
        if sum(want) > room > sum(least):
            k = (room - sum(least)) / (sum(want) - sum(least))
            want = [lo + (w - lo) * k for lo, w in zip(least, want)]
        elif sum(want) > room:
            want = least
        out = [int(self.width * w / sum(want)) for w in want]
        out[-1] += self.width - sum(out)
        return out

    # -------------------------------------------------------------------------------------------- the file
    def build(self) -> None:
        say, rtl = self.say, self.rtl
        title = self.doc["title"] or say["chat"]
        head = lambda s, n=1: self.p(self.text(s, "", rtl), f"Heading{n}", rtl)         # noqa: E731
        small = lambda s, r=rtl: self.p(self.text(s, "", r), "Small", r)                # noqa: E731
        out, last = [self.p(self.text(title, "", is_rtl(title, rtl)), "Title", is_rtl(title, rtl))], "q"
        for part in self.doc["parts"]:
            kind = part["kind"]
            if kind == "q":
                out += [head(say["question"]), self.blocks(part["blocks"], shift(part["blocks"], 2))]
                if part.get("files"):
                    out.append(small(f'{say["attached"]}: {", ".join(part["files"])}'))
            else:
                if last == "q" and not self.doc["one"]:
                    out.append(head(say["answer"]))
                if kind == "steps":
                    out.append(small(say["steps"]))
                    out += [self.p(self.text(s, "", is_rtl(s, rtl)), "ListParagraph", is_rtl(s, rtl), num=(1, 0)) for s in part["steps"]]
                else:
                    out.append(self.blocks(part["blocks"], shift(part["blocks"], 1 if self.doc["one"] else 2)))
            last = kind
        if self.doc["not_inside"]:
            out.append(head(say[NOT_INSIDE]))
            out += [self.p(self.text(n, "", is_rtl(n, rtl)), "ListParagraph", rtl, num=(1, 0)) for n in self.doc["not_inside"]]
        big = etree.XMLParser(huge_tree=True, resolve_entities=False)
        body = self.d.element.body
        sect = body.sectPr
        for e in [e for e in body if e is not sect]:
            body.remove(e)
        for e in list(etree.fromstring(f"<w:body {_NS}>{''.join(out)}</w:body>".encode("utf-8", "replace"), big)):
            sect.addprevious(e)
        self._parts(sect, title)

    def _parts(self, sect, title: str) -> None:
        part = self.d.part
        for mine, theirs in ((_styles(), self.d.styles.element), (self._numbering(), part.numbering_part.element)):
            for e in list(theirs):
                theirs.remove(e)
            theirs.extend(list(etree.fromstring(mine.encode("utf-8"))))
        sec = self.d.sections[0]
        foot = sec.footer
        foot.is_linked_to_previous = False
        for p in list(foot._element):
            foot._element.remove(p)
        foot._element.append(etree.fromstring(
            f'<w:p {_NS}><w:pPr><w:pStyle w:val="Footer"/></w:pPr><w:r><w:fldChar w:fldCharType="begin"/></w:r><w:r><w:instrText xml:space="preserve"> PAGE </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r><w:r><w:t>1</w:t></w:r><w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>'))
        keep = [e for e in sect if e.tag.endswith("Reference")]
        for e in list(sect):
            sect.remove(e)
        w, h = self.paper
        sect.extend(keep + list(etree.fromstring(
            f'<w:sectPr {_NS}><w:pgSz w:w="{w}" w:h="{h}"/><w:pgMar w:top="{MARGIN}" w:right="{MARGIN}" w:bottom="{MARGIN}" w:left="{MARGIN}" w:header="700" w:footer="600" w:gutter="0"/>'
            f'<w:cols w:space="708"/>{"<w:bidi/>" if self.rtl else ""}</w:sectPr>')))
        sets = self.d.settings.element
        for e in [e for e in sets if e.tag == f"{{{W}}}compat"]:
            sets.remove(e)
        mode = etree.fromstring(f'<w:compat {_NS}><w:compatSetting w:name="compatibilityMode" w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat>')
        after = [e for e in sets if etree.QName(e).localname in ("docVars", "rsids", "mathPr", "attachedSchema", "themeFontLang", "clrSchemeMapping", "shapeDefaults",
                                                                 "decimalSymbol", "listSeparator")]
        after[0].addprevious(mode) if after else sets.append(mode)       # else Word opens it as a file of an old version
        for rid, rel in list(part.package.rels.items()):          # the picture of an empty page that the template carries
            if rel.reltype.endswith("/thumbnail"):
                part.package.rels.pop(rid)
        c, now = self.d.core_properties, datetime.datetime.now(datetime.timezone.utc).replace(tzinfo=None, microsecond=0)
        c.title, c.author, c.comments, c.last_modified_by, c.keywords, c.revision = title[:250], "", "", "", "", 1
        c.created = c.modified = now
        c.language = "ar" if self.rtl else "en"

    def _numbering(self) -> str:
        lists = [f'<w:num w:numId="{i + 2}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="{lv}"><w:startOverride w:val="{start}"/></w:lvlOverride></w:num>'
                 for i, (start, lv) in enumerate(self.nums)]
        side = "right" if self.pdf and self.rtl else "left"        # LibreOffice takes the side as it is, Word turns it with the line
        return (f'<w:numbering {_NS}><w:abstractNum w:abstractNumId="0"><w:multiLevelType w:val="hybridMultilevel"/>{_levels(False, side)}</w:abstractNum>'
                f'<w:abstractNum w:abstractNumId="1"><w:multiLevelType w:val="multilevel"/>{_levels(True, side)}</w:abstractNum>'
                '<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>' + "".join(lists) + "</w:numbering>")


def paper() -> str:
    """Letter in the United States and Canada, A4 everywhere else: the app's rule for every document it makes."""
    from meshpool_harness.agent.office_mcp_server import page_size
    return page_size()


def write(doc: dict, rich: dict, path, pdf: bool = False) -> None:
    d = _Doc(doc, rich, paper(), pdf)
    d.build()
    d.d.save(str(path))


def write_pdf(doc: dict, rich: dict, path) -> None:
    """The Word file through the app's own LibreOffice. Its files are made in a private folder that goes at once: the
    shared cache of conversions is not used, so a chat that leaves no trace leaves none there."""
    from meshpool_harness import lo_run, lo_session, office_runtime
    exe = office_runtime.find_soffice()
    if not exe:
        raise NoPdf("no office engine")
    ends = time.monotonic() + PDF_TIMEOUT_S
    with tempfile.TemporaryDirectory(prefix="share-") as tmp:
        src = Path(tmp) / "chat.docx"
        write(doc, rich, src, pdf=True)
        made = lo_session.convert(exe, str(src), "pdf", tmp, PDF_TIMEOUT_S)
        if made is None:
            with tempfile.TemporaryDirectory(prefix="share-lo-", ignore_cleanup_errors=True) as profile:
                try:
                    lo_run.run_soffice([exe, f"-env:UserInstallation={Path(profile).as_uri()}", "--headless", "--norestore", "--convert-to", "pdf",
                                        "--outdir", tmp, str(src)], max(30, ends - time.monotonic()))
                except Exception as e:  # noqa: BLE001 - it hung or would not start: the person hears the way out, not this
                    raise NoPdf(str(e)) from e
            made = Path(tmp) / "chat.pdf"
        if not made.is_file() or not made.read_bytes()[:5] == b"%PDF-":
            raise NoPdf("nothing was made")
        shutil.move(str(made), str(path))
