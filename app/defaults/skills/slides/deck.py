"""Page parts for a new PowerPoint deck: the agent writes one short script with them, looks at the drawn pages and fixes
what it sees. Everything is native and editable: a theme, three layouts with real placeholders, charts, tables.

Every part is given a Box, a rectangle in inches. A page has one, `page.body`; cut it up with .cols() and .rows(), and
edges line up by themselves. Text goes down in size only as far as MIN; what still does not fit, overlaps or leaves the
page is printed by save(), so a script never fails without saying so and never hides a fault either.
"""
import copy
import math
import re
from dataclasses import dataclass

from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_AXIS_CROSSES, XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.dml import MSO_LINE
from pptx.enum.dml import MSO_THEME_COLOR as TC
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.xmlchemy import OxmlElement
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

W, H, EDGE, GAP = 13.333, 7.5, 0.6, 0.35
TITLE, HEAD, BODY, MIN, TABLE, TABLE_MIN, LABEL, SOURCE, FIGURE, COVER = 28, 18, 16, 14, 14, 12, 12, 10, 36, 40
# A screen, and a sheet that is printed and read in the hand: a teaser, a fact sheet, a tear sheet.
_SCREEN = dict(W=W, H=H, EDGE=EDGE, GAP=GAP, TITLE=TITLE, HEAD=HEAD, BODY=BODY, MIN=MIN, TABLE=TABLE, TABLE_MIN=TABLE_MIN, LABEL=LABEL, SOURCE=SOURCE, FIGURE=FIGURE, COVER=COVER)
_SHEET = dict(W=8.27, H=11.69, EDGE=0.7, GAP=0.28, TITLE=20, HEAD=13, BODY=11, MIN=10, TABLE=10, TABLE_MIN=9, LABEL=9, SOURCE=8, FIGURE=26, COVER=30)
INK, PAPER, DARK, TINT, MAIN, MARK, MUTED, GOOD, BAD = (TC.TEXT_1, TC.BACKGROUND_1, TC.TEXT_2, TC.BACKGROUND_2, TC.ACCENT_1,
                                                       TC.ACCENT_2, TC.ACCENT_3, TC.ACCENT_4, TC.ACCENT_5)
COLORS = {"ink": "22282B", "dark": "183A37", "tint": "EEF2F1", "main": "1F6F68", "mark": "C8553D", "muted": "A3ADB0",
          "good": "4C8C5A", "bad": "B5473C", "soft": "6B777B"}
_SLOT = {"ink": "dk1", "dark": "dk2", "tint": "lt2", "main": "accent1", "mark": "accent2", "muted": "accent3",
         "good": "accent4", "bad": "accent5", "soft": "accent6"}
# Widths of Calibri's letters in thousandths of the type size: text is measured here, on any computer, fonts or not.
_WIDTH = {c: w for w, cs in {
    220: " 'il", 240: ",j’‘", 260: ".:;I", 300: "()-[]`f", 320: "!J{}", 340: "rt", 380: "/\\", 400: "\"sz", 420: "Lc“”", 440: "x",
    460: "?FSZkvy|", 480: "ETYag", 500: "#$*+0123456789<=>^_e~–•−€£", 520: "KPXbdhnopqu", 540: "BCR", 560: "V", 580: "A", 620: "DH",
    640: "GNU", 660: "O", 680: "&Q", 720: "%w", 800: "m", 860: "M", 880: "W", 900: "@—"}.items() for c in cs}
# Other fonts against Calibri, and how much wider their bold is.
_WIDER = {"arial": (1.12, 1.09), "helvetica": (1.12, 1.09), "segoe ui": (1.1, 1.09), "tahoma": (1.1, 1.15), "aptos": (1.08, 1.06), "georgia": (1.12, 1.13),
          "trebuchet ms": (1.08, 1.07), "verdana": (1.29, 1.14), "century gothic": (1.2, 1.05), "cambria": (1.02, 1.07), "times new roman": (1.02, 1.06)}
_font = {"wider": (1.0, 1.03)}
_ARABIC = re.compile(r"[\u0590-\u08ff\ufb1d-\ufefc]")


def _wide(text, size, bold=False):
    """The width of one line in inches."""
    n = sum(_WIDTH.get(c) or (1000 if ord(c) > 0x2e7f and not _ARABIC.match(c) else 600 if c.isupper() else 510) for c in text)
    wider, thick = _font["wider"]
    return n * size * wider * (thick if bold else 1) * 1.03 / 72000


def _lines(text, size, width, bold=False):
    """How many lines the text takes in that width."""
    count, at, space = 1, 0.0, _wide(" ", size, bold)
    for word in _plain(text).split():
        w = _wide(word, size, bold)
        if at and at + space + w > width:
            count, at = count + 1, w
        else:
            at += (space if at else 0) + w
        while at > width > 0.2:
            count, at = count + 1, at - width
    return count


def _plain(text):
    return re.sub(r"\*\*(.+?)\*\*", r"\1", str(text))


TIME = re.compile(r"\d|^(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)|^(?:ال)?(?:يناير|فبراير|مارس|[أا]بريل|مايو|يونيو|يوليو|[أا]غسطس|سبتمبر|"
                  r"[أا]كتوبر|نوفمبر|ديسمبر|ربع)", re.I)


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    rtl: bool = False

    def cols(self, *parts, gap=GAP):
        """Side by side: cols(3, 2) is two boxes, 3 to 2. In a right-to-left deck the first is on the right."""
        total, x, out = sum(parts), self.x, []
        for p in (parts[::-1] if self.rtl else parts):
            w = (self.w - gap * (len(parts) - 1)) * p / total
            out.append(Box(x, self.y, w, self.h, self.rtl))
            x += w + gap
        return out[::-1] if self.rtl else out

    def rows(self, *parts, gap=GAP):
        """One under the other: rows(1, 3)."""
        total, y, out = sum(parts), self.y, []
        for p in parts:
            h = (self.h - gap * (len(parts) - 1)) * p / total
            out.append(Box(self.x, y, self.w, h, self.rtl))
            y += h + gap
        return out

    def inset(self, by=0.2):
        return Box(self.x + by, self.y + by, self.w - 2 * by, self.h - 2 * by, self.rtl)


class Deck:
    """Deck(colors={"main": "7A3E2B"}, font="Calibri"): the look, set once in the theme. Right to left when rtl=True.
    paper="A4" or "Letter": upright sheets to print, with type for reading in the hand."""

    def __init__(self, colors=None, font="Calibri", rtl=False, paper=""):
        globals().update({**_SHEET, **({"W": 8.5, "H": 11.0} if str(paper).lower() == "letter" else {})} if paper else _SCREEN)
        self.prs, self.rtl, self.font, self.pages, self.faults = Presentation(), rtl, font, [], []
        self.colors = {**COLORS, **{k: str(v).lstrip("#").upper() for k, v in (colors or {}).items() if k in COLORS}}
        self.prs.slide_width, self.prs.slide_height = Inches(W), Inches(H)
        _font["wider"] = _WIDER.get(font.lower(), (1.0, 1.03))
        self._theme()
        self._layouts()

    # ------------------------------------------------------------------------------------------------ the frame
    def _theme(self):
        part = self.prs.slide_master.part.part_related_by(RT.THEME)
        root = etree.fromstring(part.blob)
        scheme = root.find(".//" + qn("a:clrScheme"))
        for name, slot in _SLOT.items():
            el = scheme.find(qn("a:" + slot))
            for old in list(el):
                el.remove(old)
            etree.SubElement(el, qn("a:srgbClr")).set("val", self.colors[name])
        for kind in ("a:majorFont", "a:minorFont"):
            root.find(".//" + qn(kind)).find(qn("a:latin")).set("typeface", self.font)
        part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    def _layouts(self):
        names = {"Title Slide": "Cover", "Section Header": "Section", "Title Only": "Page"}
        for lay in list(self.prs.slide_layouts):
            if lay.name in names:
                lay.name = names[lay.name]
            else:
                self.prs.slide_layouts.remove(lay)
        master = self.prs.slide_master
        side = "r" if self.rtl else "l"
        for ph in master.placeholders:
            kind = ph.placeholder_format.type
            if "TITLE" in str(kind):
                _place(ph, Box(EDGE, 0.45, W - 2 * EDGE, TITLE / 28))
                body = ph._element.txBody.find(qn("a:bodyPr"))
                for k, v in {"anchor": "t", "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
                    body.set(k, v)
                for auto in list(body):
                    body.remove(auto)
        styles = master._element.find(qn("p:txStyles"))
        level = styles.find(qn("p:titleStyle")).find(qn("a:lvl1pPr"))
        level.set("algn", side)
        level.set("rtl", "1" if self.rtl else "0")
        run = level.find(qn("a:defRPr"))
        run.set("sz", str(TITLE * 100))
        run.set("b", "1")
        for lay in self.prs.slide_layouts:
            for ph in list(lay.placeholders):
                kind = str(ph.placeholder_format.type)
                if "SLIDE_NUMBER" in kind:
                    _place(ph, Box(EDGE if self.rtl else W - EDGE - 0.6, H - 0.52, 0.6, 0.28))
                    _style(ph, SOURCE, "accent6" if lay.name == "Page" else "bg1", "l" if self.rtl else "r", "ctr")
                elif "DATE" in kind or "FOOTER" in kind:
                    ph._element.getparent().remove(ph._element)
                elif lay.name == "Page":
                    xfrm = ph._element.spPr.find(qn("a:xfrm"))
                    if xfrm is not None:
                        ph._element.spPr.remove(xfrm)
                elif "TITLE" in kind and "SUBTITLE" not in kind:
                    _place(ph, Box(EDGE + 0.3, H * 0.31, W - 2 * EDGE - 1.2, 1.5))
                    _style(ph, COVER, "bg1", side, "b")
                else:
                    _place(ph, Box(EDGE + 0.3, H * 0.31 + 1.65, W - 2 * EDGE - 1.2, 0.9))
                    _style(ph, 18, "bg1", side, "t")
            if lay.name != "Page":
                fill = lay.background.fill
                fill.solid()
                fill.fore_color.theme_color = DARK

    def _add(self, layout, title):
        lay = next(x for x in self.prs.slide_layouts if x.name == layout)
        sl = self.prs.slides.add_slide(lay)
        sl.shapes.title.text_frame.text = str(title)
        return sl

    # ------------------------------------------------------------------------------------------------ the pages
    def cover(self, title, under="", layout="Cover"):
        sl = self._add(layout, title)
        for ph in list(sl.placeholders):
            if ph.placeholder_format.idx:
                if under:
                    ph.text_frame.text = str(under)
                else:
                    ph._element.getparent().remove(ph._element)
        page = Page(self, sl, cover=True)
        full = w = W - 2 * EDGE - 1.2
        n = _lines(title, COVER, full, True)
        if n > 2:
            page.fault("the title takes more than two lines")
        elif n == 2:                                    # two lines of about the same length, not one long line and a stray word
            while w > 4 and _lines(title, COVER, w - 0.1, True) == 2:
                w -= 0.1
            w = min(full, w + 0.25)
            _place(sl.shapes.title, Box(EDGE + 0.3 + (full - w if self.rtl else 0), H * 0.31, w, 1.5))
        return page

    def section(self, title, under=""):
        return self.cover(title, under, "Section")

    def page(self, title, source="", notes=""):
        """A page with its message as the title. source: where the figures come from, small at the foot."""
        sl = self._add("Page", title)
        for ph in sl.slide_layout.placeholders:
            if "SLIDE_NUMBER" in str(ph.placeholder_format.type):
                sl.shapes._spTree.append(copy.deepcopy(ph._element))
        if notes:
            sl.notes_slide.notes_text_frame.text = str(notes)
        page = Page(self, sl)
        n = _lines(title, TITLE, W - 2 * EDGE, True)
        if n > 2:
            page.fault("the title takes more than two lines: shorten it")
        elif n == 2 and _wide(str(title), TITLE, True) < 1.2 * (W - 2 * EDGE):
            page.fault("only a word or two of the title stand on its second line: shorten it to one line")
        top = 0.7 + (0.45 if n == 1 else 0.9) * TITLE / 28
        page.body = Box(EDGE, top, W - 2 * EDGE, H - 0.75 - top, self.rtl)
        if source:
            page._text(Box(EDGE + (0.8 if self.rtl else 0), H - 0.55, W - 2 * EDGE - 0.8, 0.34, self.rtl), [str(source)], SOURCE, SOURCE,
                       color=TC.ACCENT_6, name="Source", anchor=MSO_ANCHOR.MIDDLE)
        return page

    def save(self, path):
        """Writes the file and prints the faults page by page. Fix those in the script, then look at the pages."""
        for p in self.pages:
            p._one_size()
            p._close_gaps()
            p._layout_faults()
        self.prs.save(str(path))
        print(f"{path}: {len(self.pages)} slides")
        for n, what in self.faults:
            print(f"slide {n}: {what}")
        if not self.faults:
            print("Nothing overlaps, runs over or leaves the page. Now look at the drawn pages.")
        return self.faults


class Page:
    def __init__(self, deck, slide, cover=False):
        self.deck, self.slide, self.cover, self.body, self.placed, self.sized = deck, slide, cover, None, [], []
        deck.pages.append(self)
        self.n = len(deck.pages)

    def fault(self, what):
        self.deck.faults.append((self.n, what))

    def _took(self, box, what):
        if box.x < -0.01 or box.y < -0.01 or box.x + box.w > W + 0.01 or box.y + box.h > H - 0.55:
            self.fault(f"{what} leaves the page or runs into the source line")
        self.placed.append((box, what))

    def _one_size(self):
        """Words of one kind have one size on a page: two lists side by side stood in 11 and 10 points."""
        least = {}
        for sh, first, size in self.sized:
            least[sh.name, first] = min(size, least.get((sh.name, first), size))
        for sh, first, size in self.sized:
            if size > least[sh.name, first]:
                for par in sh.text_frame.paragraphs:
                    for run in par.runs:
                        run.font.size = Pt(least[sh.name, first])

    def _close_gaps(self):
        """Words and panels are only as high as they need, so under them the page had a hole. What stands below moves up and
        its charts take the room. A page with shapes of the script's own is left as it was drawn."""
        own = {"Text", "Heading", "Panel", "Figure", "Figure label", "Table", "Chart", "Chart title", "Picture"}
        shapes = [x for x in self.slide.shapes if not x.is_placeholder and x.name != "Source"]
        if self.cover or any(x.name not in own for x in shapes):
            return
        bands = []
        for box, what in sorted(self.placed, key=lambda t: t[0].y):
            if bands and box.y < bands[-1][1]:
                bands[-1][1] = max(bands[-1][1], box.y + box.h)
            else:
                bands.append([box.y, box.y + box.h])
        moved, ups = 0.0, []
        for k, (top, _) in enumerate(bands):
            hole = top - bands[k - 1][1] - GAP if k else 0
            moved += hole if hole > 0.2 else 0
            ups.append(moved)
        if not moved:
            return

        def band(y):
            return max(k for k, (top, _) in enumerate(bands) if y >= top - 0.03)
        last, grew = len(bands) - 1, False
        for x in shapes:
            k = band(x.top / 914400)
            x.top = Inches(x.top / 914400 - ups[k])
            if k == last and x.name == "Chart":
                x.height, grew = Inches(x.height / 914400 + moved), True
        self.placed = [(Box(b.x, b.y - ups[band(b.y)], b.w, b.h + (moved if grew and band(b.y) == last and what == "the chart" else 0), b.rtl), what)
                       for b, what in self.placed]

    def _layout_faults(self):
        for i, (a, x) in enumerate(self.placed):
            for b, y in self.placed[i + 1:]:
                wide = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
                high = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
                if wide > 0.03 and high > 0.03:
                    self.fault(f"{x} and {y} overlap")
        if not self.cover:
            if not self.placed:
                self.fault("there is nothing under the title")
            elif max(b.y + b.h for b, _ in self.placed) < self.body.y + self.body.h * 0.6:
                self.fault("the lower part of the page is empty: give the main part more height or say more")

    # ---------------------------------------------------------------------------------------------------- words
    def _text(self, box, paras, size, least, color=INK, bold=False, bullet=False, align=None, anchor=MSO_ANCHOR.TOP, name="Text",
              space=6, what=None):
        def high(s):
            wide = box.w - (0.25 if bullet else 0)
            return sum(_lines(p, s, wide, bold) * s * 1.2 for p in paras) / 72 + space * (len(paras) - 1) / 72
        first = size
        while size > least and high(size) > box.h:
            size -= 1
        if high(size) > box.h + 0.04 and what:
            self.fault(f"{what} is too long for its box ({_plain(paras[0])[:40]!r}): shorten it or give it more room")
        sh = self.slide.shapes.add_textbox(Inches(box.x), Inches(box.y), Inches(box.w), Inches(box.h))
        sh.name = name
        tf = sh.text_frame
        tf.word_wrap, tf.vertical_anchor = True, anchor
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        for i, p in enumerate(paras):
            par = tf.paragraphs[0] if not i else tf.add_paragraph()
            _fill(par, p, size, color, bold)
            par.space_after = Pt(space if i < len(paras) - 1 else 0)
            self._side(par, align)
            if bullet:
                pr = par._p.get_or_add_pPr()
                pr.set("marL", str(Inches(0.25)))                   # the side the line starts from, right to left too
                pr.set("indent", str(-Inches(0.25)))
                etree.SubElement(pr, qn("a:buFont")).set("typeface", "Arial")
                etree.SubElement(pr, qn("a:buChar")).set("char", "•")
        self.sized.append((sh, first, size))
        return size, min(box.h, high(size))

    def _side(self, par, align=None):
        par.alignment = align or (PP_ALIGN.RIGHT if self.deck.rtl else PP_ALIGN.LEFT)
        if self.deck.rtl:
            par._p.get_or_add_pPr().set("rtl", "1")

    def text(self, box, *paras, head="", size=None):
        """Paragraphs; **bold** inside them works. head: a short heading above."""
        self._words(box, _flat(paras), head, size or BODY, False)

    def bullets(self, box, *items, head="", size=None):
        """Three to five short points."""
        self._words(box, _flat(items), head, size or BODY, True)

    def _words(self, box, paras, head, size, bullet):
        top = 0.0
        if head:
            _, top = self._text(Box(box.x, box.y, box.w, 0.4, box.rtl), [head], HEAD, BODY, MAIN, True, name="Heading", what="the heading")
            top += 0.1
        room = Box(box.x, box.y + top, box.w, box.h - top, box.rtl)
        _, used = self._text(room, paras, size, min(size, MIN), bullet=bullet, what="the text", space=9 if bullet else 8)
        self._took(Box(box.x, box.y, box.w, top + used, box.rtl), "the text")

    def callout(self, box, *paras, head=""):
        """Words on a tinted panel, as high as they need: the decision asked for, the one thing to remember."""
        paras = _flat(paras)
        box = Box(box.x, box.y, box.w, min(box.h, self._need(box.w - 0.44, paras, head) + 0.46), box.rtl)
        self._panel(box)
        n = len(self.placed)
        self._words(box.inset(0.22), paras, head, BODY, False)
        self.placed[n:] = [(box, "the panel")]

    def _need(self, width, paras, head):
        """The height words take at the usual size."""
        rows = sum(_lines(p, BODY, width) * BODY * 1.2 for p in paras) + 8 * (len(paras) - 1)
        return rows / 72 + (_lines(head, HEAD, width, True) * HEAD * 1.2 / 72 + 0.1 if head else 0)

    def _panel(self, box):
        sh = self.slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(box.x), Inches(box.y), Inches(box.w), Inches(box.h))
        sh.name = "Panel"
        sh.fill.solid()
        sh.fill.fore_color.theme_color = TINT
        sh.line.fill.background()
        sh._element.remove(sh._element.find(qn("p:style")))         # no shadow and no outline from the theme

    def numbers(self, box, *items):
        """Two to four headline figures side by side, or one under the other in a narrow box: ("9.1 million", "EBITDA in November", "budget 10.5")."""
        parts = [1] * len(items)
        for b, it in zip(box.rows(*parts) if box.cols(*parts)[0].w < 1.5 <= box.h / len(items) + 0.4 else box.cols(*parts), items):
            big, label, *more = it
            high = 0.62 * FIGURE / 36
            self._text(Box(b.x, b.y, b.w, high, b.rtl), [str(big)], FIGURE, FIGURE * 2 // 3, MAIN, True, name="Figure", what="a headline figure")
            _, under = self._text(Box(b.x, b.y + high + 0.04, b.w, max(0.25, b.h - high - 0.04), b.rtl), [str(label), *map(str, more)], MIN, LABEL,
                                  name="Figure label", space=2, what="the label of a figure")
            self._took(Box(b.x, b.y, b.w, high + 0.04 + under, b.rtl), "a headline figure")

    def steps(self, box, *items):
        """Dated steps, options or parts side by side on panels: ("By 15 December", "Freight", "Rebook the two invoices")."""
        across = box.cols(*[1] * len(items), gap=0.25)
        high = max(self._need(across[0].w - 0.4, [str(x) for x in it[1:]] or [" "], str(it[0])) for it in items) + 0.42
        for b, it in zip(across, items):
            b = Box(b.x, b.y, b.w, min(b.h, high), b.rtl)
            self._panel(b)
            head, *rest = [str(x) for x in it]
            n = len(self.placed)
            self._words(b.inset(0.2), rest or [" "], head, BODY, False)
            self.placed[n:] = [(b, f"the panel {head!r}")]

    # --------------------------------------------------------------------------------------------------- tables
    def table(self, box, rows, widths=None, total=False, mark=(), size=None):
        """rows[0] is the header. Columns of figures are set right by themselves. total=True: the last row is the total.
        mark: numbers of the rows (header 0) to bring out. widths: shares, such as [3, 1, 1]."""
        size = size or TABLE
        rows = [[("" if c is None else str(c)) for c in r] for r in rows]
        nc = max(map(len, rows))
        rows = [r + [""] * (nc - len(r)) for r in rows]
        figs = [c > 0 and _figures([r[c] for r in rows[1:]]) for c in range(nc)]             # the first column names the rows, also when it holds prices or years
        if not widths:
            widths = [max(1.0, min(4.5, max(_wide(_plain(r[c]), size) for r in rows) + 0.25)) for c in range(nc)]
        cw = [box.w * w / sum(widths) for w in widths]
        gap = [0.34 if c and figs[c - 1] and not figs[c] else 0.08 for c in range(nc)]     # words after a column of figures

        def heights(s):
            return [max(_lines(r[c], s, cw[c] - 0.08 - gap[c], not i) for c in range(nc)) * s * 1.2 / 72 + 0.14 for i, r in enumerate(rows)]
        while size > TABLE_MIN and sum(heights(size)) > box.h:
            size -= 1
        hs = heights(size)
        if sum(hs) > box.h + 0.04:
            self.fault("the table is too long for its box: fewer rows or columns, or a second page")
        room = min(1.8, max(1.0, box.h / sum(hs)))
        hs = [h * room for h in hs]
        gf = self.slide.shapes.add_table(len(rows), nc, Inches(box.x), Inches(box.y), Inches(box.w), Inches(sum(hs)))
        gf.name, t = "Table", gf.table
        pr = t._tbl.tblPr
        pr.set("firstRow", "1")
        pr.set("bandRow", "0")
        if self.deck.rtl:
            pr.set("rtl", "1")
        pr.find(qn("a:tableStyleId")).text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        for c in range(nc):
            t.columns[c].width = Inches(cw[c])
        for i, r in enumerate(rows):
            t.rows[i].height = Inches(hs[i])
            last = total and i == len(rows) - 1
            for c, val in enumerate(r):
                cell = t.cell(i, c)
                cell.margin_left, cell.margin_right = Inches(0.08 if self.deck.rtl else gap[c]), Inches(gap[c] if self.deck.rtl else 0.08)
                cell.margin_top = cell.margin_bottom = Inches(0.04)
                cell.vertical_anchor = MSO_ANCHOR.BOTTOM if not i else MSO_ANCHOR.MIDDLE
                par = cell.text_frame.paragraphs[0]
                _fill(par, val, size, INK, not i or last or i in mark)
                self._side(par, PP_ALIGN.RIGHT if figs[c] else None)
                if i in mark:
                    cell.fill.solid()
                    cell.fill.fore_color.theme_color = TINT
                _rule(cell, "a:lnB", 12700 if not i else 6350, "tx1" if not i else "accent3") if not last else None
                _rule(cell, "a:lnT", 12700, "tx1") if last else None
        self._took(Box(box.x, box.y, box.w, sum(hs), box.rtl), "the table")

    # --------------------------------------------------------------------------------------------------- charts
    def bars(self, box, names, series, title="", fmt="#,##0.0", highlight=None, stacked=False, across=False):
        """Columns, or bars lying down with across=True. series: {"Budget": [..], "Actual": [..]}; the last one is the one that
        speaks, the others are grey. A series that never changes is a limit (a covenant, a minimum) and is drawn as a dashed line.
        highlight: the names or numbers of the bars to bring out when there is one series."""
        T = XL_CHART_TYPE
        kind = (T.BAR_STACKED if stacked else T.BAR_CLUSTERED) if across else (T.COLUMN_STACKED if stacked else T.COLUMN_CLUSTERED)
        limits = [] if across else _limits(series)
        series = {**{n: v for n, v in series.items() if n not in limits}, **{f"{n} {_say(fmt, series[n][0])}": series[n] for n in limits}}
        k = len(series) - len(limits)
        heights = [sum(v or 0 for v in c) for c in zip(*list(series.values())[:k])]
        over = stacked and not across and k > 1 and len({round(h, 6) for h in heights}) > 1 and all((v or 0) >= 0 for vs in series.values() for v in vs)
        if over:                                         # the height of the whole stack, as a figure over it
            series["Total"] = heights
        ch = self._chart(box, kind, names, series, title, fmt)
        plot = ch.plots[0]
        if limits or over:
            _as_lines(ch, len(limits) + over, fmt if over else "")
        _from_zero(ch, series)
        plot.gap_width, plot.overlap = (45 if k == 1 or stacked else 60), (100 if stacked else -5)
        ch.value_axis.visible = False
        if across or self.deck.rtl and not all(TIME.search(str(n)) for n in names):       # read from the right; time keeps its way
            ch.category_axis.reverse_order = True
        pick = [highlight] if isinstance(highlight, (str, int)) else list(highlight or [])
        pick = {names.index(p) if p in names else p for p in pick}
        order = [MAIN] if k == 1 else ([MAIN, MARK, MUTED, GOOD, TC.ACCENT_6, DARK][:k] if stacked else ([MUTED, TC.ACCENT_6, DARK][:k - 1] + [MAIN]))
        for i, s in enumerate(plot.series):
            _solid(s.format.fill, order[i % len(order)])
            s.invert_if_negative = False
            if k == 1 and pick:
                _solid(s.format.fill, MUTED)
                for j in pick:
                    _solid(s.points[j].format.fill, MAIN)
            _labels(s, fmt, XL_LABEL_POSITION.CENTER if stacked else XL_LABEL_POSITION.OUTSIDE_END,
                    PAPER if stacked and order[i % len(order)] not in (MUTED,) else INK)
            least = 0.24 * max(map(abs, heights), default=0) / max(0.5, box.h - 1.3) if stacked and not across else 0
            for j, v in enumerate(s.values):
                if v is not None and abs(v) < least:         # too thin to hold its figure: the table or the text has it
                    _no_label(s, j)
        return ch

    def line(self, box, names, series, title="", fmt="#,##0.0", low=None):
        """Lines over time; the last series is the one that speaks and the last point of each is labelled. A series that never
        changes is a limit, drawn dashed. low: where the axis starts, when it should not be worked out from the figures."""
        limits = _limits(series)
        series = {**{f"{n} {_say(fmt, series[n][0])}": series[n] for n in limits}, **{n: v for n, v in series.items() if n not in limits}}
        ch = self._chart(box, XL_CHART_TYPE.LINE, names, series, title, fmt)
        va = ch.value_axis
        va.has_major_gridlines = True
        va.major_gridlines.format.line.color.theme_color = TINT
        va.format.line.fill.background()
        va.tick_labels.number_format, va.tick_labels.number_format_is_linked = fmt, False
        flat = [v for vs in series.values() for v in vs if v is not None]
        if flat:
            va.minimum_scale, va.maximum_scale, va.major_unit = _axis(min(flat), max(flat), fmt, low)
            va.crosses = XL_AXIS_CROSSES.MINIMUM if va.minimum_scale > 0 else va.crosses
        k = len(series) - len(limits)
        order = [MARK] * len(limits) + [MUTED, TC.ACCENT_6, DARK, GOOD][:k - 1] + [MAIN]
        ends = sorted((next((v for v in reversed(vs) if v is not None), 0), n) for n, vs in list(series.items())[len(limits):])
        near = {n for (a, m), (b, o) in zip(ends, ends[1:]) if b - a < 0.12 * (va.maximum_scale - va.minimum_scale) for n in (m, o)} if flat else set()
        for i, s in enumerate(ch.plots[0].series):
            s.smooth = False
            s.format.line.width = Pt(2.75)
            s.format.line.color.theme_color = order[i % len(order)]
            if i < len(limits):
                _dashed(s)
                continue
            vals = [v for v in s.values]
            last = max((j for j, v in enumerate(vals) if v is not None), default=0)
            lab = s.points[last].data_label
            falls = last and vals[last] < next((v for v in reversed(vals[:last]) if v is not None), vals[last])
            under = s.name == ends[0][1] if s.name in near else falls                          # clear of the line and of the other label
            lab.position = XL_LABEL_POSITION.BELOW if under else XL_LABEL_POSITION.RIGHT if s.name in near and s.name != ends[-1][1] else XL_LABEL_POSITION.ABOVE
            lab.has_text_frame = False
            dl = lab._get_or_add_dLbl()
            dl.find(qn("c:showVal")).set("val", "1")
            lab.font.size, lab.font.bold = Pt(LABEL), True
            num = etree.Element(qn("c:numFmt"))
            num.set("formatCode", fmt)
            num.set("sourceLinked", "0")
            dl.insert(1 + (dl.find(qn("c:layout")) is not None), num)
        return ch

    def bridge(self, box, steps, title="", fmt="{:,.1f}"):
        """From one total to another: [("Budget", 10.5), ("Price", -1.6), ("Cost", 0.8), ("Actual", 9.7)]. The first and the last
        are totals, what is between them changes; a subtotal is ("Gross profit", 8.2, "total"). A rise is green and a fall
        red; where that is the wrong way round (a cost, a gap) say so: ("Not covered", 106, "bad"). It has to add up."""
        spans, at = [], 0.0
        for i, st in enumerate(steps):
            name, v = st[0], float(st[1])
            tot = i in (0, len(steps) - 1) or (len(st) > 2 and st[2] == "total")
            if tot and i and abs(at - v) > 0.051 * max(1, 10 ** (len(str(int(abs(v)))) - 3)):
                self.fault(f"the bridge does not add up: {name} is {v:g}, the steps before it give {at:g}")
            lo, hi = (min(0, v), max(0, v)) if tot else (min(at, at + v), max(at, at + v))
            at = v if tot else at + v
            how = st[2] if len(st) > 2 else ""
            spans.append((name, v, lo, hi, tot, how == "good" or v >= 0 and how != "bad"))
        ends, start = [x for s in spans for x in s[2:4] if x], 0
        moves = [s[2:4] for s in spans if not s[4]]
        tops = [s[3] for s in spans if s[4]]
        if moves and min(tops) > 0 and min(m[0] for m in moves) > 0:
            low, high = min(tops + [m[0] for m in moves]), max(tops + [m[1] for m in moves])
            if high - low < 0.2 * high:                  # small steps between large totals: they could not be seen from zero
                step = 10 ** math.floor(math.log10(high - low or high))
                start = max(0, math.floor((low - (high - low)) / step) * step)
        if start:
            title = f"{title} ({'المحور يبدأ من' if self.deck.rtl else 'axis starts at'} {fmt.format(start)})".strip()
        pad = (max(abs(x) for x in ends) - start) * 0.09
        data = {"Below": [s[2] if s[2] > 0 else s[3] if s[3] < 0 else 0 for s in spans],
                "Change": [max(0, s[3]) - max(0, s[2]) for s in spans],
                "Change under zero": [min(0, s[2]) - min(0, s[3]) for s in spans],
                "Label": [-pad if s[3] < 0 else pad for s in spans]}
        if not any(data["Change under zero"]):
            del data["Change under zero"]
        ch = self._chart(box, XL_CHART_TYPE.COLUMN_STACKED, [s[0] for s in spans], data, title, "0.0", legend=False)
        ch.value_axis.visible = False
        _from_zero(ch, {n: v for n, v in data.items() if n != "Label"})
        if start:
            ch.value_axis.minimum_scale = start
        plot = ch.plots[0]
        plot.gap_width, plot.overlap = 35, 100
        for s in plot.series:
            if s.name in ("Below", "Label"):
                s.format.fill.background()
            else:
                for j, sp in enumerate(spans):
                    _solid(s.points[j].format.fill, DARK if sp[4] else GOOD if sp[5] else BAD)
            if s.name == "Label":
                for j, sp in enumerate(spans):
                    lab = s.points[j].data_label
                    lab.position = XL_LABEL_POSITION.CENTER
                    par = lab.text_frame.paragraphs[0]
                    _fill(par, ("\u200e" if self.deck.rtl else "") + ("" if sp[4] or sp[1] < 0 else "+") + fmt.format(sp[1]).replace("-", "\u2212"), LABEL + 1, INK, True)
        self.slide.shapes[-1]._element.nvGraphicFramePr.cNvPr.set("descr", (f"{title or 'Bridge'}. " + ", ".join(
            f"{sp[0]} {'' if sp[4] or sp[1] < 0 else '+'}{fmt.format(sp[1])}" for sp in spans))[:900])
        return ch

    def _chart(self, box, kind, names, series, title, fmt, legend=True):
        series = series if isinstance(series, dict) else dict(series)
        bad = [n for n, v in series.items() if len(v) != len(names)]
        if bad:
            raise ValueError(f"{bad[0]!r} has {len(series[bad[0]])} values for {len(names)} names")
        full, top = box, 0.0
        if title:                                   # what is shown and its unit, as text: it lines up with the page
            _, top = self._text(Box(box.x, box.y, box.w, 0.55, box.rtl), [title], MIN, LABEL, TC.ACCENT_6, True, name="Chart title",
                                what="the chart title")
            top += 0.08
        cd = CategoryChartData()
        cd.categories = [str(n) for n in names]
        for n, v in series.items():
            cd.add_series(str(n), [None if x is None else float(f"{x:.12g}") for x in v])     # whole, as 17.448% cut to 17.45% shows as 17.5%
        gf = self.slide.shapes.add_chart(kind, Inches(box.x), Inches(box.y + top), Inches(box.w), Inches(box.h - top), cd)
        gf.name, ch = "Chart", gf.chart
        gf._element.nvGraphicFramePr.cNvPr.set("descr", f"{title or 'Chart'}. " + "; ".join(     # read out to people who can't see it
            f"{s}: " + ", ".join(f"{n} {round(v, 2):g}" for n, v in zip(names, vs) if v is not None)
            for s, vs in series.items() if s not in ("Below", "Label"))[:900])
        ch.font.size = Pt(LABEL)
        ch.font.color.theme_color = INK
        ch.has_title = False
        ch.has_legend = legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
            ch.legend.font.size = Pt(LABEL)
        ca = ch.category_axis
        ca.has_major_gridlines = ch.value_axis.has_major_gridlines = False
        ca.format.line.color.theme_color = MUTED
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        if box.w < 3 or box.h - top < 1.6:
            self.fault("a chart is too small to read: give it a bigger box")
        self._took(full, "the chart")
        return ch

    def picture(self, box, path, about=""):
        """A picture inside the box, never stretched. about: what it shows, for people who can't see it."""
        pic = self.slide.shapes.add_picture(str(path), Inches(box.x), Inches(box.y))
        f = min(Inches(box.w) / pic.width, Inches(box.h) / pic.height)
        pic.width, pic.height = Emu(int(pic.width * f)), Emu(int(pic.height * f))
        pic.name = "Picture"
        pic._element.nvPicPr.cNvPr.set("descr", about)
        self._took(Box(box.x, box.y, Emu(pic.width).inches, Emu(pic.height).inches), "the picture")


# ------------------------------------------------------------------------------------------------------- small parts
def _flat(items):
    return [str(x) for it in items for x in (it if isinstance(it, (list, tuple)) else [it])]


def _place(shape, b):
    shape.left, shape.top, shape.width, shape.height = Inches(b.x), Inches(b.y), Inches(b.w), Inches(b.h)


def _style(ph, size, color, side, anchor):
    body = ph._element.txBody
    pr = body.find(qn("a:bodyPr"))
    for k, v in {"anchor": anchor, "lIns": "0", "rIns": "0", "tIns": "0", "bIns": "0"}.items():
        pr.set(k, v)
    for auto in list(pr):
        pr.remove(auto)
    lst = body.find(qn("a:lstStyle"))
    for old in list(lst):
        lst.remove(old)
    lvl = etree.SubElement(lst, qn("a:lvl1pPr"))
    for k, v in {"marL": "0", "indent": "0", "algn": side, "rtl": "1" if side == "r" else "0"}.items():
        lvl.set(k, v)
    etree.SubElement(lvl, qn("a:buNone"))
    run = etree.SubElement(lvl, qn("a:defRPr"))
    run.set("sz", str(size * 100))
    run.set("b", "1" if size > 20 else "0")
    run.set("cap", "none")
    etree.SubElement(etree.SubElement(run, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
    for own in body.iterfind(".//" + qn("a:fld") + "/" + qn("a:rPr")):     # LibreOffice draws a page number in the master's pale grey
        for old in list(own):
            own.remove(old)
        own.set("sz", str(size * 100))
        etree.SubElement(etree.SubElement(own, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
        etree.SubElement(own, qn("a:latin")).set("typeface", "+mn-lt")


def _fill(par, text, size, color, bold):
    for i, bit in enumerate(re.split(r"\*\*(.+?)\*\*", str(text))):
        if bit or not i:
            run = par.add_run()
            run.text = bit
            run.font.size, run.font.bold = Pt(size), bool(bold or i % 2)
            if isinstance(color, RGBColor):
                run.font.color.rgb = color
            else:
                run.font.color.theme_color = color


def _limits(series):
    """The series that hold one figure all along, beside others that move: a covenant, a minimum, a target."""
    flat = [n for n, v in series.items() if len(v) > 2 and None not in v and len(set(v)) == 1]
    return flat if len(flat) < len(series) else []


def _places(fmt):
    m = re.search(r"0\.(0+)", fmt)
    return len(m[1]) if m else 0


def _say(fmt, v):
    """One figure as the chart's number format writes it, with every place it has: 3.75x, not 3.8x."""
    v, n = v * (100 if "%" in fmt else 1), _places(fmt)
    while n < 3 and abs(round(v, n) - v) > 1e-9:
        n += 1
    before, _, after = re.sub(r"[\"\\\\]", "", fmt.split(";")[0]).partition("0" if "#" not in fmt else "#")
    return before + f"{v:{',' if ',' in fmt else ''}.{n}f}".replace("-", "\u2212") + re.sub(r"^[#0,.]*", "", after)


def _axis(lo, hi, fmt, low=None):
    """(where the axis starts, where it ends, its step): about four steps, each a figure the format can write. It starts at
    zero unless every figure lies far from it, when the lines would be one flat band at the top."""
    start = low if low is not None else 0 if 0 <= lo < 0.5 * hi else lo - 0.3 * (hi - lo) if lo != hi else lo * 0.8
    least = 10.0 ** -(_places(fmt) + (2 if "%" in fmt else 0))
    want, step = max((hi - start) / 4, least), least
    for k in range(40):
        step = least * (1, 2, 5)[k % 3] * 10 ** (k // 3)
        if step >= want * 0.8:
            break
    start = low if low is not None else math.floor(start / step + 1e-9) * step
    if low is None and lo >= 0:
        start = max(0, start)
    end = start + math.ceil((hi - start) / step + 0.15) * step
    return round(start, 6), round(end, 6), round(step, 6)


def _from_zero(ch, series):
    """Bars are read by their length: PowerPoint would start them at, say, 80 when all figures are near 100."""
    flat = [v for vs in series.values() for v in vs if v is not None]
    if flat and min(flat) >= 0:
        ch.value_axis.minimum_scale = 0
    elif flat and max(flat) <= 0:
        ch.value_axis.maximum_scale = 0


def _dashed(s):
    s.smooth = False
    s.format.line.width, s.format.line.dash_style = Pt(1.75), MSO_LINE.DASH
    s.format.line.color.theme_color = MARK


def _no_label(s, j):
    dl = s.points[j].data_label._get_or_add_dLbl()
    for old in list(dl)[1:]:
        dl.remove(old)
    etree.SubElement(dl, qn("c:delete")).set("val", "1")


def _as_lines(ch, n, total=""):
    """The last n series of a column chart become lines on the same axes. total: the last one is only figures, in this format."""
    bars = ch._chartSpace.find(".//" + qn("c:barChart"))
    new = OxmlElement("c:lineChart")
    etree.SubElement(new, qn("c:grouping")).set("val", "standard")
    etree.SubElement(new, qn("c:varyColors")).set("val", "0")
    for ser in bars.findall(qn("c:ser"))[-n:]:
        for old in ser.findall(qn("c:invertIfNegative")):
            ser.remove(old)
        mark = OxmlElement("c:marker")
        etree.SubElement(mark, qn("c:symbol")).set("val", "none")
        ser.insert([etree.QName(x).localname for x in ser].index("tx") + 1, mark)
        new.append(ser)
    etree.SubElement(new, qn("c:marker")).set("val", "1")
    for ax in bars.findall(qn("c:axId")):
        new.append(copy.deepcopy(ax))
    bars.addnext(new)
    line = next(x for x in ch.plots if x._element.tag == qn("c:lineChart"))
    for s in line.series:
        _dashed(s)
    if total:
        s.format.line.fill.background()
        _labels(s, total, XL_LABEL_POSITION.ABOVE, INK)
        s.data_labels.font.bold = True
        gone = etree.Element(qn("c:legendEntry"))
        etree.SubElement(gone, qn("c:idx")).set("val", s._element.find(qn("c:idx")).get("val"))
        etree.SubElement(gone, qn("c:delete")).set("val", "1")
        ch._chartSpace.find(".//" + qn("c:legendPos")).addnext(gone)


def _solid(fill, color):
    fill.solid()
    fill.fore_color.theme_color = color


def _labels(series, fmt, where, color):
    fmt = fmt if ";" in fmt else f'{fmt};"\u2212"{fmt}'                    # a real minus sign, as in the text and the bridge
    d = series.data_labels
    d.show_value, d.number_format, d.number_format_is_linked, d.position = True, fmt, False, where
    d.font.size, d.font.bold = Pt(LABEL), False
    d.font.color.theme_color = color


def _figures(cells):
    """A column of figures: most cells that hold something start or end as one."""
    full = [_plain(c).strip() for c in cells if _plain(c).strip() not in ("", "-", "–", "n/a")]
    return bool(full) and sum(bool(re.fullmatch(r"[^\w]{0,3}(?:[A-Z]{2,3}\s?)?[\d.,\s'\u202f]*\d[\d.,]*\s?[^\w\s]{0,2}\s?(?:x|m|mn|bn|k|pp|bps|%|pts)?\)?(?:, .*\d.*)?", c))
                              for c in full) >= 0.7 * len(full)


def _rule(cell, tag, width, color):
    pr = cell._tc.get_or_add_tcPr()
    ln = etree.Element(qn(tag))
    ln.set("w", str(width))
    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:schemeClr")).set("val", color)
    order = ["lnL", "lnR", "lnT", "lnB"]
    at = sum(1 for el in pr if etree.QName(el).localname in order and order.index(etree.QName(el).localname) < order.index(tag[2:]))
    pr.insert(at, ln)
