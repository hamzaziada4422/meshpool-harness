"""The pages of make_pdf: Markdown blocks (meshpool_harness/mdblocks.py) laid out as a reader expects a printed
document: an address keeps its lines, a table's columns are as wide as their text needs and break no word, figures line
up on the right, a heading never stands alone at the foot of a page, a long document has page numbers and a footer.
"""
from __future__ import annotations

import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from meshpool_harness import mdblocks as M
from meshpool_harness import rtl as RTL

MARGIN = 2 / 2.54 * 72
STEP = 18                          # how far each list level is set in
PAGES_UNNUMBERED = 2               # as in Word (engines/forge/docstyle.py): two pages need no number
_SYMBOLS = re.compile("[\u2000-\u206f\u2190-\u2bff\ufe00-\ufe0f\U0001f000-\U0001faff]")
_SERIF = re.compile(r"(?i)georgia|times|garamond|cambria|serif|palatino|baskerville|book antiqua|merriweather|playfair")

_ADDRESS = re.compile(r"\S+@\S+|https?://\S+")


def base_text(text: str) -> str:
    """The text that decides the document's font: one arrow or tick must not change the font of every page."""
    return re.sub("\\s+", " ", _SYMBOLS.sub(lambda m: m.group(0) if ord(m.group(0)) in (*range(0x2013, 0x2015), 0x2018, 0x2019, 0x201c, 0x201d, 0x2026) else " ", text))


def _draws(font: str, ch: str) -> bool:
    from reportlab.pdfbase import pdfmetrics
    f = pdfmetrics.getFont(font)
    face = getattr(getattr(f, "face", None), "charToGlyph", None)
    if face is not None:
        return ord(ch) in face
    if not hasattr(f, "encName") or "UCS" in str(getattr(f, "encName", "")):
        return True                                        # a built-in CJK font
    for x in (f, *(getattr(f, "substitutionFonts", None) or [])):
        try:
            ch.encode(x.encName)
            return True
        except (UnicodeEncodeError, LookupError):
            continue
    return False


_SPARE: list = []                  # fonts for signs the text font lacks (tick boxes, arrows), registered when first needed
_SPARE_FILES = ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "{win}/seguisym.ttf", "{win}/seguiemj.ttf", "{win}/arial.ttf",
                "/System/Library/Fonts/Supplemental/Arial Unicode.ttf", "/Library/Fonts/Arial Unicode.ttf",
                "/System/Library/Fonts/Apple Symbols.ttf", "/usr/share/fonts/truetype/noto/NotoSansSymbols2-Regular.ttf",
                "{own}/NotoSansArabic-Regular.ttf", "{own}/Selawik-Regular.ttf")


def _spare_fonts() -> list:
    if not _SPARE:
        import os
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.ttfonts import TTFont
        win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        own = Path(__file__).resolve().parents[2] / "engines" / "forge" / "fonts"
        for k, f in enumerate(_SPARE_FILES):
            f = f.format(win=win, own=own)
            if Path(f).is_file():
                try:
                    pdfmetrics.registerFont(TTFont(f"MPSpare{k}", f))
                    _SPARE.append(f"MPSpare{k}")
                except Exception:  # noqa: BLE001, S112 - a font ReportLab cannot read: the next one
                    continue
        _SPARE.append("ZapfDingbats")
    return _SPARE


def _slanted(reg: str, bold: str) -> None:
    """Bold and italic of an embedded font, for the marks in the text: its own italic files when they lie beside it."""
    from reportlab.lib.fonts import addMapping
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if reg.startswith(("Helvetica", "Times")):
        return
    names = {}
    for key, base, ends in (("i", reg, {"arial.ttf": "ariali.ttf", "segoeui.ttf": "segoeuii.ttf", "Arial.ttf": "Arial Italic.ttf",
                                        "georgia.ttf": "georgiai.ttf", "Georgia.ttf": "Georgia Italic.ttf",
                                        "DejaVuSans.ttf": "DejaVuSans-Oblique.ttf"}),
                            ("bi", bold, {"arialbd.ttf": "arialbi.ttf", "segoeuib.ttf": "segoeuiz.ttf",
                                          "Arial Bold.ttf": "Arial Bold Italic.ttf", "georgiab.ttf": "georgiaz.ttf",
                                          "Georgia Bold.ttf": "Georgia Bold Italic.ttf",
                                          "DejaVuSans-Bold.ttf": "DejaVuSans-BoldOblique.ttf"})):
        names[key] = base
        src = getattr(getattr(pdfmetrics.getFont(base), "face", None), "filename", None)
        if isinstance(src, (str, Path)) and Path(src).name in ends and Path(src).with_name(ends[Path(src).name]).is_file():
            try:
                pdfmetrics.registerFont(TTFont(f"{reg}-{key}", str(Path(src).with_name(ends[Path(src).name]))))
                names[key] = f"{reg}-{key}"
            except Exception:  # noqa: BLE001, S110 - upright then
                pass
    addMapping(reg, 1, 1, names["bi"])
    addMapping(reg, 0, 1, names["i"])
    addMapping(reg, 1, 0, bold)
    addMapping(reg, 0, 0, reg)


def brand_fonts(name: str | None) -> tuple[str, str] | None:
    """(regular, bold) for a typeface the user named: its own files on this computer, else the closest built-in one."""
    if not name:
        return None
    import os
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    low = name.lower().strip()
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    mac = Path("/System/Library/Fonts/Supplemental")
    files = {"georgia": [(win / "georgia.ttf", win / "georgiab.ttf"), (mac / "Georgia.ttf", mac / "Georgia Bold.ttf")],
             "verdana": [(win / "verdana.ttf", win / "verdanab.ttf"), (mac / "Verdana.ttf", mac / "Verdana Bold.ttf")],
             "calibri": [(win / "calibri.ttf", win / "calibrib.ttf")], "cambria": [(win / "cambria.ttc", win / "cambriab.ttf")],
             "segoe ui": [(win / "segoeui.ttf", win / "segoeuib.ttf")], "tahoma": [(win / "tahoma.ttf", win / "tahomabd.ttf")],
             "trebuchet ms": [(win / "trebuc.ttf", win / "trebucbd.ttf")]}
    for reg, bold in files.get(low, []):
        if reg.is_file() and bold.is_file():
            tag = "MPB" + re.sub(r"\W", "", low)
            try:
                pdfmetrics.registerFont(TTFont(tag, str(reg)))
                pdfmetrics.registerFont(TTFont(tag + "-Bold", str(bold)))
                _slanted(tag, tag + "-Bold")
                return tag, tag + "-Bold"
            except Exception:  # noqa: BLE001, S112 - the closest built-in one
                continue
    return ("Times-Roman", "Times-Bold") if _SERIF.search(low) else None


class Pages:
    """One PDF: compose() makes its parts, build() writes them (twice when page numbers or a contents list need it)."""

    def __init__(self, markdown: str, title: str | None, page: tuple, fonts: tuple[str, str], picture, chart,
                 brand: dict | None = None, footer: str | None = None, like=None):
        """like: a page of a PDF that is there (pdf_page.Look), for a page that goes in beside it: its margins and the sizes of
        its type are taken over, and the page is neither turned on its side nor numbered."""
        from reportlab.lib import colors
        from reportlab.lib.styles import ParagraphStyle
        self.md, self.title, self.fonts, self.picture, self.chart, self.footer = markdown, title, fonts, picture, chart, footer
        self.blocks, self.refs = M.read(markdown)
        self.up = min((b.level for b in self.blocks if b.kind == "heading"), default=1) - 1 if like else 0      # "## Prices" alone leads its page
        self.reg, self.bold = fonts
        _slanted(*fonts)
        c, f = (brand or {}).get("colors") or {}, (brand or {}).get("fonts") or {}
        body = brand_fonts(f.get("minor"))
        plain = self.reg == "Helvetica"                    # another script keeps the font that can draw it
        if body and plain:
            self.reg, self.bold = body
        head = (brand_fonts(f.get("major")) if plain else None) or (self.reg, self.bold)
        self.colour = colors.HexColor("#" + str(c.get("primary") or "000000").lstrip("#"))
        self.rtl = RTL.is_rtl(M.plain(_ADDRESS.sub("", markdown)))
        self.left_out: list[str] = []
        self.notes: list[str] = []                         # footnote labels in the order they are cited
        self.pagesize, self.like = page, like
        self.left, self.top, self.right, self.foot = like.margins if like else (MARGIN,) * 4
        self.width = page[0] - self.left - self.right
        if not like and any(b.kind == "table" and not self._columns(b, self.width)[2] for b in self.blocks) and page[0] < page[1]:
            self.pagesize = (page[1], page[0])             # a table too wide for the upright page: turned on its side
            self.width = page[1] - 2 * MARGIN
        self.height = self.pagesize[1] - self.top - self.foot
        pt, lead = (like.body, like.leading) if like else (10.5, 14.5)
        self.pt = pt
        base = dict(fontName=self.reg, fontSize=pt, leading=lead, spaceAfter=like.between if like else 7, allowWidows=0, allowOrphans=0,
                    bulletFontName=self.reg, bulletFontSize=pt)
        if like and like.ink:
            base["textColor"] = colors.HexColor(like.ink)
        self.body = ParagraphStyle("body", **base)
        self.head = {k: ParagraphStyle(f"h{k}", parent=self.body, fontName=head[1], fontSize=s, leading=s * 1.25,
                                       spaceBefore=a, spaceAfter=like.after_head if like else 5, textColor=self.colour)
                     for k, (s, a) in enumerate(self._head_sizes())}
        self.head[0].spaceAfter = max(10, self.head[1].spaceAfter)
        self.small = ParagraphStyle("small", parent=self.body, fontSize=min(9, pt), leading=min(9, pt) * 4 / 3, spaceAfter=4)
        self.at: dict[int, int] = {}                       # heading -> its page, from the first pass
        self.total = 0

    def _head_sizes(self) -> list[tuple[float, float]]:
        """(size, room above) of the title and of each level of heading; beside a page that is there, its own heading leads."""
        if not self.like:
            return [(21, 0), (16, 14), (13, 13), (11.5, 10), (10.5, 8)]
        top, pt = max(self.like.heading, self.pt), self.pt
        return [(top, 0), (top, pt * 1.2), (pt + (top - pt) * 0.4, pt * 1.1), (pt, pt), (pt, pt * 0.8)]

    # ---- text --------------------------------------------------------------------------------------------------
    def markup(self, spans: list, font: str | None = None, size: float = 10.5) -> str:
        """Spans as ReportLab's markup; a sign the font lacks is drawn in one that has it. Raised and lowered figures
        stay close enough to the line for a PDF reader to copy "m2" as one word."""
        up, low = (f'<{t} rise="{size * k:.1f}" size="{size * 0.72:.1f}">' for t, k in (("super", 0.28), ("sub", 0.17)))
        out = []
        for s in spans:
            if s.br:
                out.append("<br/>")
                continue
            if s.note:
                if s.note not in self.notes:
                    self.notes.append(s.note)
                out.append(f"{up}{self.notes.index(s.note) + 1}</super>")
                continue
            code = s.code and all(_draws("Courier", ch) for ch in s.text)
            text = re.sub(r" {3,}", lambda m: "\u00a0" * (len(m.group(0)) - 1) + " ", s.text if s.code else M.held(s.text))     # "Signed: ____     Date: ____"
            t = self._signs(text, "Courier" if code else (font or self.reg))
            if code:
                t = f'<font name="Courier">{t}</font>'
            if s.pos:
                t = f"{low}{t}</sub>" if s.pos == "sub" else f"{up}{t}</super>"
            for on, tag in ((s.strike, "strike"), (s.under, "u"),
                            (s.italic, "i"), (s.bold, "b")):
                if on:
                    t = f"<{tag}>{t}</{tag}>"
            if s.link:
                t = f'<a href={quoteattr(s.link)} color="#0563C1">{t}</a>'
            out.append(t)
        return "".join(out)

    def _signs(self, text: str, font: str) -> str:
        out, cur, name = [], "", ""
        for ch in text:
            use = ""
            if ch > "\x7e" and not _draws(font, ch):
                use = next((f for f in _spare_fonts() if _draws(f, ch)), "")
                if not use:
                    if ch in "\u2610\u2b1c\u25a2":
                        ch, use = "\u274f", "ZapfDingbats"
                    elif ch in "\u2611\u2612\u2705":
                        ch, use = "\u2714", "ZapfDingbats"
                    elif ch >= "\U0001f000" or ch in "\ufe0e\ufe0f\u200d\u200b":
                        continue                           # no font here draws it: nothing, not a black box
            if use != name:
                out.append(f'<font name="{name}">{escape(cur)}</font>' if name else escape(cur))
                cur, name = "", use
            cur += ch
        out.append(f'<font name="{name}">{escape(cur)}</font>' if name else escape(cur))
        return "".join(out)

    def para(self, text: str, style, width: float | None = None, marker: str = "", sym: str = ""):
        """One paragraph (lines apart where the text has a line break). width: a cell's room, where a long address is
        broken at a sign, never a word in the middle."""
        from reportlab.lib.enums import TA_LEFT, TA_RIGHT
        from reportlab.platypus import Paragraph
        spans = M.spans(text, self.refs)
        words = "".join(s.text for s in spans)
        if width:
            spans = self._soften(spans, width, style)
        if marker and not sym and not _draws(self.reg, marker[0]):
            sym = next((f for f in _spare_fonts() if _draws(f, marker[0])), "")
        if RTL.has_rtl(words):
            rtl = RTL.is_rtl(_ADDRESS.sub("", words))        # a mail address has more letters than the line it stands in
            if rtl:
                style = style.clone(style.name + "-rtl", rightIndent=style.leftIndent, leftIndent=0,
                                    alignment=TA_RIGHT if style.alignment == TA_LEFT else style.alignment)
            return _rtl_class()(self, spans, style, rtl, marker, sym)
        if marker:
            style = style.clone(style.name + "-item", bulletIndent=max(0, style.leftIndent - getattr(style, "hang", STEP) + 3), bulletFontName=sym or self.reg)
        return Paragraph(self.markup(spans, style.fontName, style.fontSize), style, bulletText=marker or None)

    def _soften(self, spans: list, width: float, style) -> list:
        from reportlab.pdfbase.pdfmetrics import stringWidth
        out = []
        for s in spans:
            font = self.bold if s.bold else style.fontName

            def fold(m, font=font):
                w = m.group(0)
                if stringWidth(w, font, style.fontSize) <= width:
                    return w
                got, cur = [], ""
                for piece in M.soft(w):
                    if cur and stringWidth(cur + piece, font, style.fontSize) > width:
                        got.append(cur)
                        cur = ""
                    cur += piece
                return "\n".join([*got, cur])
            parts = re.sub(r"\S+", fold, s.text).split("\n") if not s.br else [s.text]
            for k, p in enumerate(parts):
                if k:
                    out.append(M.Span("\n", br=True))
                out.append(M.replace(s, text=p))
        return out

    # ---- tables ------------------------------------------------------------------------------------------------
    def _columns(self, b, room: float) -> tuple[list[float], float, bool]:
        from reportlab.pdfbase.pdfmetrics import stringWidth

        def width_of(t, size, thick):
            return stringWidth(RTL.shape(t), self.bold if thick else self.reg, size) + 0.6
        return M.fit_columns(M.data_rows(b), room, width_of, 12, (10, 9, 8, 7.5), b.head)

    def table(self, b, room: float):
        from reportlab.lib import colors
        from reportlab.platypus import Table, TableStyle
        widths, size, fits = self._columns(b, room)
        side = M.aligns(b)
        rows = b.rows
        if RTL.is_rtl(" ".join(M.plain(c) for r in rows for c in r)):
            rows, widths, side = [r[::-1] for r in rows], widths[::-1], [x if x != "left" else "" for x in side[::-1]]
        kind = {"left": 0, "center": 1, "right": 2, "": 0}
        cell = self.body.clone("cell", fontSize=size, leading=size * 1.28, spaceAfter=0, spaceBefore=0)
        body = [[self.para(c, cell.clone(f"cell{k}{ri == 0 and b.head}", alignment=kind[side[k]],
                                         fontName=self.bold if b.head and ri == 0 else self.reg), widths[k] - 12) if c else ""
                 for k, c in enumerate(r)] for ri, r in enumerate(rows)]
        for ri in M.group_rows(b):                         # one cell across the table: its words stand in the first one
            body[ri] = [self.para(b.rows[ri][0], cell, room - 12)] + [""] * (len(widths) - 1)
        t = Table(body, colWidths=widths, repeatRows=1 if b.head and len(rows) > 1 else 0, hAlign="RIGHT" if self.rtl else "LEFT",
                  spaceBefore=8, spaceAfter=12)
        look = [("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#C9D3E0")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
        if b.head:
            look.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EEF3FA")))
        look += [("SPAN", (0, ri), (-1, ri)) for ri in M.group_rows(b)]
        t.setStyle(TableStyle(look))
        return t

    def code(self, text: str, room: float):
        from reportlab.lib import colors
        from reportlab.pdfbase.pdfmetrics import stringWidth
        from reportlab.platypus import Table, TableStyle
        font = "Courier" if all(_draws("Courier", ch) for ch in text if ch != "\n") else self.reg
        n = max(20, int((room - 16) / stringWidth("0", font, 8.5)))
        lines = []
        for ln in text.split("\n"):
            while len(ln) > n:                             # a long command goes on in the next line, not off the page
                cut = ln.rfind(" ", int(n * 0.5), n)
                cut = n if cut < 0 else cut + 1
                lines.append(ln[:cut])
                ln = "    " + ln[cut:]
            lines.append(ln)
        t = Table([[x] for x in lines], colWidths=[room], hAlign="LEFT", spaceBefore=6, spaceAfter=10)
        t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), font, 8.5, 11), ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F4F6F9")),
                               ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                               ("TOPPADDING", (0, 0), (-1, -1), 0.5), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                               ("TOPPADDING", (0, 0), (-1, 0), 6), ("BOTTOMPADDING", (0, -1), (-1, -1), 7)]))
        return t

    # ---- the document ------------------------------------------------------------------------------------------
    def compose(self) -> list:
        """The PDF's parts. Raises ValueError when a chart block cannot be drawn."""
        self.left_out, self.notes, self.count = [], [], 0
        flow = [self.para(self.title, self._title_style())] if self.title else []
        flow += self._flow(self.blocks, 0)
        cited = [n for n in self.notes if n in self.refs["notes"]]
        if cited:
            from reportlab.lib import colors
            from reportlab.platypus import HRFlowable
            flow.append(HRFlowable(width="30%", thickness=0.5, color=colors.HexColor("#9AA5B4"), spaceBefore=14, spaceAfter=6,
                                   hAlign="RIGHT" if self.rtl else "LEFT"))
            for k, n in enumerate(cited, 1):
                flow.append(self.para(f"{k}. {self.refs['notes'][n]}", self.small))
        return self._keep_heads(flow)

    def _title_style(self):
        """The title's style, a little smaller when that keeps one last word from standing on a line of its own."""
        from reportlab.pdfbase.pdfmetrics import stringWidth
        st = self.head[0]
        if self.like:
            return st
        size = next((s for s in (21, 20, 19, 18, 17) if stringWidth(RTL.shape(M.plain(self.title)), st.fontName, s) <= self.width - 1), 21)
        return st if size == 21 else st.clone("title", fontSize=size, leading=size * 1.25)

    def _flow(self, blocks: list, level: int, colour=None) -> list:
        from reportlab.lib import colors
        from reportlab.platypus import HRFlowable, KeepTogether, PageBreak, Spacer
        out: list = []
        body = self.body if not level else self.body.clone(f"in{level}", leftIndent=STEP * level, spaceAfter=4)
        if colour is not None:
            body = body.clone(body.name + "-quote", textColor=colour)
        room = self.width - STEP * level

        def inset(f):
            if not level:
                return [f]
            from reportlab.platypus import Indenter
            side = {"right": STEP * level} if self.rtl else {"left": STEP * level}
            return [Indenter(**side), f, Indenter(**{k: -v for k, v in side.items()})]
        for k, b in enumerate(blocks):
            if b.gap >= 2 and not b.sign:
                out.append(Spacer(1, min(90, 14 * b.gap)))
            if b.kind == "heading":
                p = self.para(b.text, self.head[min(b.level - (0 if level else self.up), 4)])
                if not level:
                    p._head = (b.level, M.plain(b.text, self.refs), self.count)
                    self.count += 1
                out.append(p)
            elif b.kind == "para":
                text = "\n".join(b.lines)
                if b.caption:
                    out.append(self.para(text, self.small.clone("caption", alignment=1 if blocks[k - 1].kind == "image" else 0,
                                                                textColor=colors.HexColor("#44546A"), spaceAfter=10)))
                    if out[-2:-1] and blocks[k - 1].kind == "image" and not level:
                        out[-2:] = [KeepTogether(out[-2:])]
                    continue
                p = self.para(text, body)
                if b.sign and out:
                    out[-1:] = [KeepTogether([out[-1], Spacer(1, max(34, 14 * b.gap)), p])]
                    continue
                if len(b.lines) == 1 and re.fullmatch(r"\*\*[^*]+\*\*:?", b.lines[0].strip()) and k + 1 < len(blocks):
                    p._lead = True                         # a bold label over what follows: kept with it
                out.append(p)
            elif b.kind == "list":
                out += self._list(b, level + 1)
                if not level and out:
                    out.append(Spacer(1, 4))
            elif b.kind == "table":
                out += inset(self.table(b, room))
            elif b.kind == "code":
                out += inset(self.chart(b.text) if b.src == "chart" else self.code(b.text, room))
                if b.src == "chart":
                    out.append(Spacer(1, 8))
            elif b.kind == "image":
                pic, why = self.picture(b.src, room, self.height * 0.8)
                if why:
                    self.left_out.append(why)
                    continue
                pic.spaceBefore, pic.spaceAfter = 8, 8
                pic.hAlign = "CENTER" if not level else "RIGHT" if self.rtl else "LEFT"
                out += inset(pic)
            elif b.kind == "quote":
                out += self._flow(b.blocks, level + 1, colors.HexColor("#44546A"))
            elif b.kind == "rule":
                if k + 1 < len(blocks):
                    out.append(HRFlowable(width="100%", thickness=0.6, color=colors.HexColor("#C9D3E0"), spaceBefore=6, spaceAfter=8))
            elif b.kind == "page":
                out.append(PageBreak())
            elif b.kind == "toc":
                out += self._contents(b)
        return out

    def _list(self, b, level: int) -> list:
        out: list = []
        digits = bool(re.search("[\u0660-\u0669]", self.md)) and self.rtl
        for it in b.items:
            wide = {"": 0, "(": 6}[b.mark[1]] + 3 * (b.mark[0] in ("roman", "ROMAN")) if b.mark and not self.rtl else 0      # room for "(iii)"
            style = self.body.clone(f"item{level}", leftIndent=STEP * level + wide, spaceAfter=3, hang=STEP + wide)
            sym = ""
            if it.task is not None:
                mark = "\u2612" if it.task else "\u2610"
                sym = next((f for f in _spare_fonts() if _draws(f, mark)), "")
                if not sym:
                    mark, sym = ("\u2714" if it.task else "\u274f"), "ZapfDingbats"
            elif b.ordered:
                mark = M.sign(it.number, b.mark)
                if digits:
                    mark = mark.translate({48 + d: 0x660 + d for d in range(10)})
            else:
                mark = "\u2022" if level != 2 else "\u2013"
            first = it.blocks[0] if it.blocks and it.blocks[0].kind == "para" else None
            out.append(self.para("\n".join(first.lines) if first else " ", style, marker=mark, sym=sym))
            out += self._flow(it.blocks[1:] if first else it.blocks, level)
        return out

    def _contents(self, b) -> list:
        """The contents list: each heading after it, its page number and a link to it."""
        from reportlab.platypus import Spacer
        heads = [(lv, t, k) for k, (lv, t) in enumerate(M.headings(self.blocks))][self.count:]
        top = min((lv for lv, _, _ in heads), default=1)
        heads = [h for h in heads if h[0] <= top + 2]
        if not heads:
            return []
        word = b.text or ("المحتويات" if self.rtl else "Contents")
        return [self.para(word, self.head[2]), *[_toc_line()(self, t, lv - top, k) for lv, t, k in heads], Spacer(1, 10)]

    def _keep_heads(self, flow: list) -> list:
        """Every heading moves to the next page unless what follows it starts under it on the same page."""
        from reportlab.platypus import CondPageBreak
        out, i = [], 0

        def is_head(f):
            return hasattr(f, "_head") or hasattr(f, "_lead")
        while i < len(flow):
            if not is_head(flow[i]):
                out.append(flow[i])
                i += 1
                continue
            j, need = i, 0.0
            while j < len(flow) and is_head(flow[j]):
                need += flow[j].wrap(self.width, self.height)[1] + flow[j].getSpaceBefore() + flow[j].getSpaceAfter()
                j += 1
            nxt = next((f for f in flow[j:] if type(f).__name__ != "Indenter"), None)
            if nxt is not None:
                parts = getattr(nxt, "_content", None) or [nxt]
                h = sum(f.wrap(self.width, self.height)[1] + f.getSpaceBefore() for f in parts)
                rows = getattr(nxt, "_rowHeights", None)
                if rows:
                    h = sum(rows[:3])
                elif getattr(nxt, "style", None) is not None:
                    h = min(h, 2.2 * nxt.style.leading)
                need += h + 9
            if out and need < self.height * 0.9:
                out.append(CondPageBreak(need))
            out += flow[i:j]
            i = j
        return out

    def build(self, target, refit=None) -> None:
        """Write the PDF. A first pass counts the pages; a second one is made when there is a number to write. refit:
        make_pdf's second try, which takes out the parts that fit on no page."""
        import io
        self.at, self.total = {}, 0
        first = io.BytesIO()
        self.total = self._write(first, (refit or list)(self.compose()))
        if self.total > PAGES_UNNUMBERED and not self.like or any(b.kind == "toc" for b in self.blocks):
            first = io.BytesIO()
            self._write(first, (refit or list)(self.compose()))
        Path(target).write_bytes(first.getvalue())

    def _write(self, target, flow: list) -> int:
        from reportlab.platypus import BaseDocTemplate, Frame, PageTemplate
        me = self

        class Doc(BaseDocTemplate):
            def afterFlowable(self, f):
                h = getattr(f, "_head", None)
                if h is None:
                    return
                me.at[h[2]] = self.page
                self.canv.bookmarkPage(f"h{h[2]}")
                lv = min(h[0] - 1, getattr(self, "_deep", -1) + 1)
                self._deep = lv
                self.canv.addOutlineEntry(h[1] or " ", f"h{h[2]}", lv, closed=lv > 0)

        def foot(canv, doc):
            if self.like:
                self.like.draw_running(canv, self.reg)
                return
            text = self.footer or ""
            if self.total > PAGES_UNNUMBERED:
                num = f"صفحة {doc.page} من {self.total}" if self.rtl else f"Page {doc.page} of {self.total}"
                text = f"{text}  |  {num}" if text else num
            if text:
                canv.saveState()
                canv.setFont(self.reg, 9)
                canv.setFillGray(0.35)
                canv.drawCentredString(self.pagesize[0] / 2, MARGIN * 0.55, RTL.visual(text))
                canv.restoreState()
        title = self.title or next((t for _, t in M.headings(self.blocks)), None)
        doc = Doc(target, pagesize=self.pagesize, leftMargin=self.left,
                  rightMargin=self.right, topMargin=self.top, bottomMargin=self.foot, title=title or "Document")
        doc.addPageTemplates(PageTemplate(id="p", onPage=foot, frames=[
            Frame(self.left, self.foot, self.width, self.height, leftPadding=0, rightPadding=0, topPadding=0, bottomPadding=0)]))
        doc.build(flow)
        return doc.page


def _toc_line():
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Flowable

    class TocLine(Flowable):
        """One line of the contents list: the heading, dots, its page; the line is a link."""

        def __init__(self, pages: Pages, text: str, level: int, key: int):
            Flowable.__init__(self)
            self.p, self.text, self.level, self.key = pages, text, level, key

        def wrap(self, w, h):
            self.width, self.height = w, 17 if self.level else 19
            return self.width, self.height

        def draw(self):
            c, p, size = self.canv, self.p, self.p.pt
            page = str(p.at.get(self.key, ""))
            inset, room = 14 * self.level, self.width - 14 * self.level - 30
            font = p.bold if self.level == 0 else p.reg
            t = self.text
            while t and stringWidth(RTL.shape(t), font, size) > room:
                t = t[:-2].rstrip() + "\u2026" if not t.endswith("\u2026") else t[:-2].rstrip() + "\u2026"
            t = "".join(ch for ch in t if _draws(font, ch) or ord(ch) < 127)
            w, n = stringWidth(RTL.shape(t), font, size), stringWidth(page, p.reg, size)
            dots = max(0, int((self.width - inset - w - n - 12) / stringWidth(" .", p.reg, size)))
            y = 4
            c.setFont(font, size)
            if p.rtl:
                c.drawRightString(self.width - inset, y, RTL.visual(t))
            else:
                c.drawString(inset, y, t)
            c.setFont(p.reg, size)
            if p.rtl:
                c.drawString(0, y, page)
            else:
                c.drawRightString(self.width, y, page)
            c.setFillGray(0.6)
            if p.rtl:
                c.drawString(n + 6, y, ". " * dots)
            else:
                c.drawRightString(self.width - n - 4, y, " ." * dots)
            c.setFillGray(0)
            c.linkRect("", f"h{self.key}", (0, 0, self.width, self.height), relative=1, thickness=0)
    return TocLine


_RTL: list = []


def _rtl_class():
    if _RTL:
        return _RTL[0]
    from reportlab.pdfbase.pdfmetrics import stringWidth
    from reportlab.platypus import Paragraph

    class RTLParagraph(Paragraph):
        """A paragraph with Arabic or Hebrew in it, broken into lines at the width it is given and each line drawn in
        its visual order (meshpool_harness/rtl.py): ReportLab has no right-to-left layout of its own without rlbidi
        and uharfbuzz. A list's number or bullet stands on the right."""

        def __init__(self, pages, spans=None, style=None, rtl=True, marker="", sym="", bulletText=None, frags=None, **kw):
            self._src = None
            if spans is None or frags is not None:         # a part made by split(): its lines are already laid out
                Paragraph.__init__(self, pages, spans if spans is not None else style, bulletText=bulletText, frags=frags, **kw)
                return
            self._pages, self._src, self._rtl, self._mark, self._sym = pages, spans, rtl, marker, sym
            Paragraph.__init__(self, " ", style)

        def _lines(self, room: float) -> list[list]:
            """The logical lines, each a list of (character, its span)."""
            st, p = self.style, self._pages
            rows: list[list] = [[]]
            for s in self._src:
                if s.br:
                    rows.append([])
                    continue
                if s.note:
                    p.markup([s])                          # gives the note its number
                    s = M.Span(str(p.notes.index(s.note) + 1), pos="sup")
                rows[-1] += [(ch, s) for ch in s.text]

            def width(part):
                w, i = 0.0, 0
                while i < len(part):
                    j = i
                    while j < len(part) and part[j][1] is part[i][1]:
                        j += 1
                    font = p.bold if part[i][1].bold else st.fontName
                    w += stringWidth(RTL.shape("".join(c for c, _ in part[i:j])), font, st.fontSize)
                    i = j
                return w
            out = []
            for row in rows:
                words, cur = [], []
                for c in row:
                    if c[0].isspace():
                        if cur:
                            words.append((cur, c))
                            cur = []
                    else:
                        cur.append(c)
                if cur:
                    words.append((cur, (" ", cur[-1][1])))
                line: list = []
                for w, gap in words:
                    if line and width([*line, *w]) > room:
                        out.append(line[:-1])
                        line = []
                    line += [*w, gap]
                out.append(line[:-1] if line else [])
            return out

        def wrap(self, availWidth, availHeight):
            if self._src is None:
                return Paragraph.wrap(self, availWidth, availHeight)
            st = self.style
            room = max(20.0, availWidth - st.leftIndent - st.rightIndent)
            text = []
            for line in self._lines(room):
                whole = "".join(c for c, _ in line)
                looks = {s.look() for _, s in line}
                if len(looks) < 2:
                    one = line[0][1] if line else M.Span()
                    text.append(self._pages.markup([M.replace(one, text=RTL.visual(whole, self._rtl), note="")], st.fontName, st.fontSize))
                    continue
                parts: list = []
                for ch, k in RTL.visual_from(whole, self._rtl):
                    s = line[k][1]
                    if parts and parts[-1][0] is s:
                        parts[-1][1] += ch
                    else:
                        parts.append([s, ch])
                text.append(self._pages.markup([M.replace(s, text=t, note="") for s, t in parts], st.fontName, st.fontSize))
            Paragraph.__init__(self, "<br/>".join(text) or " ", st)
            return Paragraph.wrap(self, availWidth, availHeight)

        def split(self, availWidth, availHeight):
            got = Paragraph.split(self, availWidth, availHeight)
            for k, part in enumerate(got if self._src is not None else []):
                if part is not self:                       # the number stays with the first part
                    part._pages, part._rtl, part._sym, part._mark = self._pages, self._rtl, self._sym, "" if k else self._mark
            return got

        def draw(self):
            mark = getattr(self, "_mark", "")
            Paragraph.draw(self)
            if not mark:
                return
            c, st = self.canv, self.style
            y = self.height - st.fontSize                  # where ReportLab puts the first line of the text
            font = self._sym or self._pages.reg
            c.saveState()
            c.setFont(font, st.fontSize)
            c.setFillColor(st.textColor)
            if self._rtl:
                right = self.width - st.rightIndent + STEP - 3
                num, dot = (mark[:-1], ".") if mark.endswith(".") else (mark, "")
                x = right - stringWidth(num, font, st.fontSize)
                c.drawString(x, y, num)
                if dot:                                    # the dot stands left of the number, as in Word
                    c.drawRightString(x - 0.4, y, dot)
            else:
                c.drawString(max(0, st.leftIndent - STEP + 3), y, mark)
            c.restoreState()

    _RTL.append(RTLParagraph)
    return RTLParagraph
