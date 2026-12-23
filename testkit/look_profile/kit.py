"""Shared makers for Sara's files: Word, Excel, PowerPoint, web pages, charts. One look per project."""
import atexit
import base64
import datetime as dt
import glob
import io
import os
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
AR_FONTS = ROOT / "app" / "engines" / "forge" / "fonts"
SERIF, SANS, ARABIC = "Cambria", "Calibri", "Noto Sans Arabic"

# ink: headings. main: the project's colour. pale: soft fill. accent: the second series and small marks. soft: third.
LOOK = {
    "najd": dict(ink="143D2F", main="1C6B50", pale="EAF2EE", accent="B87410", soft="8DB8A5", dark="10352A"),
    "harbour": dict(ink="14304A", main="1F5C8B", pale="EAF0F5", accent="CF5B2E", soft="8FB1CB", dark="10273D"),
    "move": dict(ink="4A2A24", main="A5482F", pale="F8EFEA", accent="2F7F86", soft="D9A48F", dark="3B211C"),
    "bids": dict(ink="1B2A4E", main="2E4FA8", pale="EDF1FA", accent="1E8C7A", soft="9DB0DE", dark="16213D"),
}
GREY, LINE, TEXT = "5B6470", "D5DAE0", "22272E"


def when(text):
    """'2026-12-21 16:40' -> datetime"""
    return dt.datetime.strptime(text, "%Y-%m-%d %H:%M")


# ------------------------------------------------------------------------------------------------ browser and office
_pw = None


def browser():
    global _pw
    if _pw is None:
        from playwright.sync_api import sync_playwright
        pw = sync_playwright().start()
        found = sorted(glob.glob("/opt/pw-browsers/chromium_headless_shell-*/*/chrome-headless-shell"))
        try:
            b = pw.chromium.launch()
        except Exception:
            b = pw.chromium.launch(executable_path=found[-1])
        _pw = (pw, b)
        atexit.register(lambda: (b.close(), pw.stop()))
    return _pw[1]


def fonts_css():
    """The Arabic family for web pages we draw, so a picture is the same on any computer."""
    return "".join(f"@font-face{{font-family:'Noto Sans Arabic';font-weight:{w};"
                   f"src:url(file://{AR_FONTS / f})}}" for w, f in
                   ((400, "NotoSansArabic-Regular.ttf"), (700, "NotoSansArabic-Bold.ttf")))


def page_png(html, out, width, height, scale=1, full=False, path=None):
    p = browser().new_page(viewport={"width": width, "height": height}, device_scale_factor=scale)
    if path:
        p.goto(Path(path).resolve().as_uri())
    else:
        with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
            f.write(html)
        p.goto(Path(f.name).as_uri())
        os.unlink(f.name)
    p.wait_for_timeout(250)
    p.screenshot(path=str(out), full_page=full)
    p.close()


def html_pdf(html, out, landscape=False):
    with tempfile.NamedTemporaryFile("w", suffix=".html", delete=False, encoding="utf-8") as f:
        f.write(html)
    p = browser().new_page()
    p.goto(Path(f.name).as_uri())
    p.pdf(path=str(out), format="A4", landscape=landscape, print_background=True, prefer_css_page_size=True)
    p.close()
    os.unlink(f.name)


def office_pdf(src, outdir):
    """One LibreOffice run for a list of files; the Arabic family comes from the app's own fonts."""
    src = [str(s) for s in (src if isinstance(src, (list, tuple)) else [src])]
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as t:
        conf = Path(t) / "fonts.conf"
        conf.write_text('<?xml version="1.0"?><!DOCTYPE fontconfig SYSTEM "fonts.dtd"><fontconfig>'
                        '<include ignore_missing="yes">/etc/fonts/fonts.conf</include>'
                        f'<dir>{AR_FONTS}</dir><cachedir>{t}/cache</cachedir></fontconfig>')
        subprocess.run(["soffice", f"-env:UserInstallation=file://{t}/lo", "--headless", "--convert-to", "pdf",
                        "--outdir", str(outdir), *src], check=True, timeout=600, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env={**os.environ, "FONTCONFIG_FILE": str(conf)})
    return [outdir / (Path(s).stem + ".pdf") for s in src]


# ------------------------------------------------------------------------------------------------ charts as pictures
def plot(w, h):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.family": ["Carlito", "DejaVu Sans"], "font.size": 11,
                         "axes.edgecolor": "#C3CAD2", "axes.linewidth": .8, "text.color": "#" + TEXT,
                         "axes.labelcolor": "#" + GREY, "xtick.color": "#" + GREY, "ytick.color": "#" + GREY,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.spines.left": False,
                         "ytick.major.size": 0, "xtick.major.size": 0})
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_axisbelow(True)
    return fig, ax


def save_plot(fig, out=None, dpi=200):
    import matplotlib.pyplot as plt
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=dpi, facecolor="white", metadata={"Software": None},
                **({"bbox_inches": "tight", "pad_inches": .28} if out else {}))
    plt.close(fig)
    if out:
        Path(out).write_bytes(buf.getvalue())
    buf.seek(0)
    return buf


def stacked(cats, series, colors, w=6.5, h=2.7, fmt="{:.0f}", total=True, unit="", width=.46, title=None, dpi=200,
            out=None, size=11):
    """Stacked columns: a value in each part, the total on top, a legend above."""
    fig, ax = plot(w, h)
    base = [0.0] * len(cats)
    top = max(sum(v[i] for _, v in series) for i in range(len(cats)))
    for (name, vals), c in zip(series, colors):
        ax.bar(cats, vals, bottom=base, color="#" + c, width=width, label=name, edgecolor="white", linewidth=1.6)
        for i, v in enumerate(vals):
            if v > top * .07:
                ax.text(i, base[i] + v / 2, fmt.format(v), ha="center", va="center", color="white", fontsize=size,
                        fontweight="bold")
        base = [b + v for b, v in zip(base, vals)]
    if total:
        for i, b in enumerate(base):
            ax.text(i, b + top * .025, fmt.format(b) + unit, ha="center", va="bottom", fontsize=size + 1.5,
                    fontweight="bold")
    ax.set_ylim(0, top * 1.14)
    ax.set_yticks([])
    ax.tick_params(axis="x", labelsize=size + .5)
    fig.tight_layout(rect=(0, 0, 1, .82 if title else .9))
    x0 = ax.get_position().x0
    if len(series) > 1:
        fig.legend(loc="upper left", bbox_to_anchor=(.01, .87 if title else 1), ncol=len(series), frameon=False,
                   fontsize=size, handlelength=.9, handleheight=.9, columnspacing=1.6)
    if title:
        fig.text(.02, .985, title, fontsize=size + 5, fontweight="bold", va="top")
    return save_plot(fig, out, dpi)


def bars(cats, vals, color, w=6.5, h=2.7, fmt="{:.1f}", title=None, sub=None, out=None, dpi=200, size=11, hi=None,
         soft="B9C4CF"):
    fig, ax = plot(w, h)
    y = list(range(len(cats)))[::-1]
    cs = ["#" + (color if hi is None or c in hi else soft) for c in cats]
    ax.barh(y, vals, color=cs, height=.58)
    for i, v in zip(y, vals):
        ax.text(v + max(vals) * .012, i, fmt.format(v), va="center", fontsize=size, fontweight="bold")
    ax.set_yticks(y, cats, fontsize=size + .5, color="#" + TEXT)
    ax.set_xticks([])
    ax.spines["bottom"].set_visible(False)
    ax.set_xlim(0, max(vals) * 1.12)
    fig.tight_layout(rect=(0, 0, 1, .86 if title else 1))
    if title:
        fig.text(.02, .975, title, fontsize=size + 5, fontweight="bold", va="top")
        if sub:
            fig.text(.02, .895, sub, fontsize=size, color="#" + GREY, va="top")
    return save_plot(fig, out, dpi)


# ------------------------------------------------------------------------------------------------ Word
ORDER = {
    "tcPr": "cnfStyle tcW gridSpan vMerge tcBorders shd noWrap tcMar textDirection tcFitText vAlign",
    "rPr": "rStyle rFonts b bCs i iCs caps smallCaps strike color spacing w kern position sz szCs highlight u shd vertAlign rtl cs lang",
    "pPr": "pStyle keepNext keepLines pageBreakBefore widowControl numPr pBdr shd tabs suppressAutoHyphens bidi adjustRightInd "
           "snapToGrid spacing ind contextualSpacing jc textAlignment outlineLvl rPr sectPr"}


class Doc:
    """A Word file in the firm's house style: letterhead, title block, headings, tables, figures, footer."""

    def __init__(self, look, title, kind="", rtl=False, by="Sara Haddad", footer=None):
        import docx
        from docx.shared import Cm, Pt, RGBColor
        self.c, self.rtl, self.title = LOOK[look], rtl, title
        self.Pt, self.Cm, self.RGB = Pt, Cm, RGBColor
        d = self.d = docx.Document()
        s = d.sections[0]
        s.page_width, s.page_height = Cm(21), Cm(29.7)
        s.left_margin = s.right_margin = Cm(2.4)
        s.top_margin, s.bottom_margin, s.header_distance, s.footer_distance = Cm(2.6), Cm(2.0), Cm(1.1), Cm(.9)
        self.width = 21 - 4.8
        d.core_properties.title, d.core_properties.author = title, by
        body = ARABIC if rtl else SANS
        head = ARABIC if rtl else SERIF
        for name, font, size, color, before, after, bold in (
                ("Normal", body, 10.5, TEXT, 0, 6, False), ("Title", head, 27, self.c["ink"], 6, 4, rtl),
                ("Subtitle", body, 13, GREY, 0, 12, False), ("Heading 1", head, 15 if rtl else 16, self.c["ink"], 9 if rtl else 16, 4, True),
                ("Heading 2", body, 12, self.c["main"], 11, 3, True), ("List Bullet", body, 10.5, TEXT, 0, 3, False),
                ("List Number", body, 10.5, TEXT, 0, 3, False), ("Caption", body, 9.5, GREY, 3, 10, False)):
            st = d.styles[name]
            self._font(st, font, size, color, bold)
            st.font.italic = False
            f = st.paragraph_format
            f.space_before, f.space_after, f.line_spacing = Pt(before), Pt(after), 1.0 if size > 14 else 1.12
            for tag in ("spacing", "iCs", "kern"):  # python-docx's own Title and Subtitle are spread out and slanted
                for e in st.element.xpath(f"./w:rPr/w:{tag}"):
                    e.getparent().remove(e)
            if name.startswith("Heading"):
                f.keep_with_next = True
            for e in st.element.xpath("./w:pPr/w:pBdr"):
                e.getparent().remove(e)
        self._head(s, kind)
        self._foot(s, footer or title)

    # -- low level
    def _font(self, st, font, size, color, bold=False):
        from docx.oxml.ns import qn
        st.font.size, st.font.bold = self.Pt(size), bold
        st.font.color.rgb = self.RGB.from_string(color)
        r = st.element.get_or_add_rPr()
        rf = r.find(qn("w:rFonts"))
        if rf is None:
            rf = r.makeelement(qn("w:rFonts"), {})
            r.insert(0, rf)
        for k in list(rf.attrib):
            del rf.attrib[k]
        for k in ("ascii", "hAnsi", "cs", "eastAsia"):
            rf.set(qn("w:" + k), font)
        self._cs(r, size, bold)

    def _cs(self, rpr, size=None, bold=None):
        from docx.oxml.ns import qn
        for tag, val in (("w:szCs", str(int(size * 2)) if size else None), ("w:bCs", "1" if bold else None)):
            for old in rpr.findall(qn(tag)):
                rpr.remove(old)
            if val:
                e = rpr.makeelement(qn(tag), {qn("w:val"): val})
                rpr.append(e)

    def _bidi(self, p):
        """Right to left for one paragraph and its words."""
        if not self.rtl:
            return p
        from docx.oxml.ns import qn
        big = max([r.font.size.pt for r in p.runs if r.font.size] or [p.style.font.size.pt if p.style.font.size else 10.5])
        p.paragraph_format.line_spacing = self.Pt(big * 1.62)  # the Arabic family is very tall; this keeps lines together
        pp = p._p.get_or_add_pPr()
        if pp.find(qn("w:bidi")) is None:
            e = pp.makeelement(qn("w:bidi"), {})
            late = [c for c in pp if c.tag in (qn("w:spacing"), qn("w:ind"), qn("w:jc"), qn("w:rPr"), qn("w:sectPr"))]
            late[0].addprevious(e) if late else pp.append(e)
        for r in p.runs:
            rp = r._r.get_or_add_rPr()
            if rp.find(qn("w:rtl")) is None:
                rp.append(rp.makeelement(qn("w:rtl"), {}))
            if r.bold:
                self._cs(rp, None, True)
            if r.font.size:
                self._cs(rp, r.font.size.pt, r.bold)
        return p

    def runs(self, p, text, **kw):
        """**bold** inside plain text."""
        for i, part in enumerate(text.split("**")):
            if part:
                r = p.add_run(part)
                r.bold = True if i % 2 or kw.get("bold") else None
                if kw.get("size"):
                    r.font.size = self.Pt(kw["size"])
                if kw.get("color"):
                    r.font.color.rgb = self.RGB.from_string(kw["color"])
                if kw.get("font"):
                    from docx.oxml.ns import qn
                    rf = r._r.get_or_add_rPr().get_or_add_rFonts()
                    for k in ("ascii", "hAnsi", "cs"):
                        rf.set(qn("w:" + k), kw["font"])
        return self._bidi(p)

    def _shade(self, cell, color):
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        cell._tc.get_or_add_tcPr().append(parse_xml(f'<w:shd {nsdecls("w")} w:val="clear" w:color="auto" w:fill="{color}"/>'))

    def _edges(self, cell, **kw):
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        x = "".join(f'<w:{k} w:val="single" w:sz="{v[0]}" w:space="0" w:color="{v[1]}"/>'
                    for k, v in sorted(kw.items(), key=lambda t: ["top", "left", "bottom", "right"].index(t[0])))
        pr = cell._tc.get_or_add_tcPr()
        e = parse_xml(f'<w:tcBorders {nsdecls("w")}>{x}</w:tcBorders>')
        shd = pr.xpath("./w:shd")
        shd[0].addprevious(e) if shd else pr.append(e)

    def _grid(self, rows, widths, pad=(70, 100), hang=False):
        """A plain table with fixed widths in cm and roomy cells."""
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls, qn
        t = self.d.add_table(rows=rows, cols=len(widths))
        t.autofit = False
        pr = t._tbl.tblPr
        if self.rtl:
            e = pr.makeelement(qn("w:bidiVisual"), {})
            (pr.find(qn("w:tblStyle")) if pr.find(qn("w:tblStyle")) is not None else pr[0]).addnext(e)
        for old in pr.findall(qn("w:tblInd")):
            pr.remove(old)
        lay = pr.find(qn("w:tblLayout"))
        ind = parse_xml(f'<w:tblInd {nsdecls("w")} w:w="{0 if hang else pad[1]}" w:type="dxa"/>')  # fills start on the margin
        lay.addprevious(ind) if lay is not None else pr.append(ind)
        look = pr.find(qn("w:tblLook"))
        if look is not None:
            pr.remove(look)
        pr.append(parse_xml(f'<w:tblCellMar {nsdecls("w")}><w:top w:w="{pad[0]}" w:type="dxa"/><w:left w:w="{pad[1]}" '
                            f'w:type="dxa"/><w:bottom w:w="{pad[0]}" w:type="dxa"/><w:right w:w="{pad[1]}" w:type="dxa"/></w:tblCellMar>'))
        for row in t.rows:
            row._tr.get_or_add_trPr().append(parse_xml(f'<w:cantSplit {nsdecls("w")}/>'))
            for c, w in zip(row.cells, widths):
                c.width = self.Cm(w)
                c.vertical_alignment = 1
                c.paragraphs[0].paragraph_format.space_after = self.Pt(0)
        for col, w in zip(t.columns, widths):
            col.width = self.Cm(w)
        return t

    def _head(self, s, kind):
        p = s.header.paragraphs[0]
        p.paragraph_format.tab_stops.clear_all()
        st = self.d.styles["Header"].paragraph_format.tab_stops
        for t in list(st):
            st.clear_all()
            break
        p.paragraph_format.tab_stops.add_tab_stop(self.Cm(self.width), 2)
        self.runs(p, "Harlow & Reed", font=SERIF, size=13, color=self.c["ink"], bold=True)
        if kind:
            self.runs(p, "\t" + kind, size=9.5, color=GREY)

    def _foot(self, s, text):
        from docx.oxml import OxmlElement
        from docx.oxml.ns import qn
        p = s.footer.paragraphs[0]
        for _ in self.d.styles["Footer"].paragraph_format.tab_stops:
            self.d.styles["Footer"].paragraph_format.tab_stops.clear_all()
            break
        p.paragraph_format.tab_stops.add_tab_stop(self.Cm(self.width), 2)
        self.runs(p, text + "\t", size=9, color=GREY)
        for kind, txt in (("begin", None), (None, "PAGE"), ("end", None)):
            r = p.add_run()
            r.font.size, r.font.color.rgb = self.Pt(9), self.RGB.from_string(GREY)
            e = OxmlElement("w:fldChar" if kind else "w:instrText")
            if kind:
                e.set(qn("w:fldCharType"), kind)
            else:
                e.text = txt
            r._r.append(e)
        self._bidi(p)

    # -- what the files are made of
    def titles(self, sub=None, facts=None):
        self._bidi(self.d.add_paragraph(self.title, style="Title"))
        if sub:
            self._bidi(self.d.add_paragraph(sub, style="Subtitle"))
        if facts:
            t = self._grid(len(facts), [2.9, self.width - 2.9], pad=(35, 0))
            for i, (k, v) in enumerate(facts):
                a, b = t.rows[i].cells
                self.runs(a.paragraphs[0], k, color=GREY)
                self.runs(b.paragraphs[0], v)
                edge = {}
                if i == 0:
                    edge["top"] = (6, self.c["ink"])
                if i == len(facts) - 1:
                    edge["bottom"] = (6, self.c["ink"])
                if edge:
                    self._edges(a, **edge), self._edges(b, **edge)
            self.gap(13)
        return self

    def gap(self, pt):
        p = self.d.add_paragraph()
        p.paragraph_format.space_after, p.paragraph_format.line_spacing = self.Pt(0), self.Pt(max(pt, 1))
        return self

    def h1(self, t):
        self._bidi(self.d.add_heading(t, 1))
        return self

    def h2(self, t):
        self._bidi(self.d.add_heading(t, 2))
        return self

    def p(self, *texts, **kw):
        for t in texts:
            self.runs(self.d.add_paragraph(), t, **kw)
        return self

    def bullets(self, items, style="List Bullet"):
        for t in items:
            self.runs(self.d.add_paragraph(style=style), t)
        self.d.paragraphs[-1].paragraph_format.space_after = self.Pt(8)
        return self

    def box(self, head, text):
        """The one thing the reader must see: a soft filled block."""
        t = self._grid(1, [self.width], pad=(170, 240))
        c = t.rows[0].cells[0]
        self._shade(c, self.c["pale"])
        p = c.paragraphs[0]
        p.paragraph_format.space_after = self.Pt(3)
        self.runs(p, head, bold=True, color=self.c["main"], size=11.5)
        for x in text if isinstance(text, list) else [text]:
            q = c.add_paragraph()
            q.paragraph_format.space_after = self.Pt(2)
            self.runs(q, x, size=11)
        return self.gap(8)

    def figures(self, items):
        """Three or four big numbers in a row: [(number, what it is)]."""
        t = self._grid(1, [self.width / len(items)] * len(items), pad=(60, 60), hang=True)
        for c, (n, what) in zip(t.rows[0].cells, items):
            c.vertical_alignment = 0
            self._edges(c, top=(6, LINE))
            p = c.paragraphs[0]
            p.paragraph_format.space_before = self.Pt(3)
            self.runs(p, n, font=ARABIC if self.rtl else SERIF, size=18 if self.rtl else 22, color=self.c["main"], bold=self.rtl or None)
            self.runs(c.add_paragraph(), what, size=9.5, color=GREY)
        return self.gap(1 if self.rtl else 4)

    def table(self, head, rows, widths, right=(), total=False, note=None, size=10, bold_first=False):
        t = self._grid(1 + len(rows), widths, pad=(62, 90))
        from docx.oxml import parse_xml
        from docx.oxml.ns import nsdecls
        t.rows[0]._tr.get_or_add_trPr().append(parse_xml(f'<w:tblHeader {nsdecls("w")}/>'))
        for i, row in enumerate([head] + rows):
            last = total and i == len(rows)
            for j, v in enumerate(row):
                c = t.rows[i].cells[j]
                p = c.paragraphs[0]
                if j in right:
                    p.alignment = 2 if not self.rtl else 0
                if i == 0:
                    self._shade(c, self.c["ink"])
                    self._edges(c, left=(4, self.c["ink"]), right=(4, self.c["ink"]), top=(4, self.c["ink"]), bottom=(4, self.c["ink"]))
                    self.runs(p, str(v), bold=True, color="FFFFFF", size=size)
                else:
                    if last:
                        self._shade(c, self.c["pale"])
                    self._edges(c, bottom=(4, LINE) if not last else (8, self.c["ink"]))
                    self.runs(p, str(v), size=size, bold=last or (bold_first and j == 0))
                if j in right and self.rtl:
                    from docx.oxml.ns import qn
                    jc = p._p.pPr.find(qn("w:jc"))
                    if jc is not None:
                        jc.set(qn("w:val"), "end")
        if note:
            self._bidi(self.d.add_paragraph(note, style="Caption"))
        else:
            self.gap(8)
        return self

    def picture(self, buf, caption=None, width=None):
        p = self.d.add_paragraph()
        p.paragraph_format.space_after = self.Pt(2)
        p.paragraph_format.keep_with_next = bool(caption)
        inline = p.add_run().add_picture(buf, width=self.Cm(width or self.width))._inline
        for side in "TBLR":  # without these LibreOffice pushes the picture a few millimetres to the right
            inline.set("dist" + side, "0")
        if caption:
            self._bidi(self.d.add_paragraph(caption, style="Caption"))
        return self

    def tick(self, items, widths=None):
        """A checklist: [(time, what, who)]."""
        w = widths or [.9, 1.9, self.width - 6.8, 4.0]
        t = self._grid(len(items), w, pad=(40, 60))
        for row, it in zip(t.rows, items):
            for c, v in zip(row.cells, ("☐",) + it):
                self._edges(c, bottom=(4, LINE))
                self.runs(c.paragraphs[0], v, size=13 if v == "☐" else 10.5, font="DejaVu Sans" if v == "☐" else None,
                          color=self.c["main"] if v == "☐" else (GREY if v == it[-1] else None))
        return self.gap(1)

    def page(self):
        self.d.add_page_break()
        return self

    def save(self, path, at):
        cp = self.d.core_properties
        cp.created, cp.modified, cp.last_modified_by, cp.comments = at, at, "Sara Haddad", ""
        s = self.d.sections[0]
        for root in (self.d.element, self.d.styles.element, s.header._element, s.footer._element):
            for tag, order in ORDER.items():  # Word wants these parts in the order of its file format
                rank = {n: i for i, n in enumerate(order.split())}
                for e in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}" + tag):
                    e[:] = sorted(e, key=lambda c: rank.get(c.tag.split("}")[1], 99))
        self.d.save(path)


# ------------------------------------------------------------------------------------------------ Excel
class Book:
    """A workbook with a titled sheet, real formulas with their results stored, number formats and charts."""

    def __init__(self, path, look, at, title, by="Sara Haddad"):
        import xlsxwriter
        self.c, self.wb = LOOK[look], xlsxwriter.Workbook(str(path))
        self.wb.set_properties({"title": title, "author": by, "company": "Harlow & Reed", "created": at})
        self._f = {}

    def f(self, **kw):
        kw = {"font_name": SANS, "font_size": 11, "font_color": "#" + TEXT, "valign": "vcenter", **kw}
        k = tuple(sorted(kw.items()))
        if k not in self._f:
            self._f[k] = self.wb.add_format(kw)
        return self._f[k]

    def sheet(self, name, title, sub, widths, rtl=False, tab=None, portrait=False):
        ws = self.wb.add_worksheet(name)
        ws.hide_gridlines(2)
        ws.set_paper(9)
        if not portrait:
            ws.set_landscape()
        ws.fit_to_pages(1, 1)
        ws.set_margins(.35, .35, .35, .35)
        ws.set_column(0, 0, 2.2)
        for i, w in enumerate(widths):
            ws.set_column(i + 1, i + 1, w)
        ws.set_default_row(19)
        ws.set_row(0, 10)
        ws.set_row(1, 30)
        if rtl:
            ws.right_to_left()
        font = ARABIC if rtl else SERIF
        ws.write(1, 1, title, self.f(font_name=font, font_size=20, bold=rtl, font_color="#" + self.c["ink"]))
        ws.write(2, 1, sub, self.f(font_name=ARABIC if rtl else SANS, font_color="#" + GREY))
        if tab:
            ws.set_tab_color("#" + tab)
        return ws

    def head(self, ws, row, names, right=(), font=SANS, col=1):
        ws.set_row(row, 24)
        for j, n in enumerate(names):
            ws.write(row, col + j, n, self.f(font_name=font, bold=True, font_color="#FFFFFF", bg_color="#" + self.c["ink"],
                                             **({"align": "right", "num_format": "@_0" if isinstance(n, str) else "0_0"} if j in right or font == ARABIC else {"align": "left", "indent": 1})))

    def cell(self, ws, row, col, v, fmt=None, value=None, **kw):
        """A value, or '=formula' with its result in `value`."""
        style = {"bottom": 1, "bottom_color": "#" + LINE}
        if fmt:
            style["num_format"] = fmt
        style.update(kw)
        if not isinstance(v, str) or v.startswith("=") or kw.get("align") == "right":
            # The space on the right is part of the number format: LibreOffice drops the indent of some right-set cells.
            style["num_format"] = ";".join(x + "_0" for x in style.get("num_format", "@" if isinstance(v, str) and v[:1] != "=" else "0").split(";"))
            style = {"align": "right", **style}
        else:
            style = {"indent": 1, **style}
        if isinstance(v, str) and v.startswith("="):
            ws.write_formula(row, col, v, self.f(**style), value)
        elif isinstance(v, (dt.date, dt.datetime)):
            ws.write_datetime(row, col, v, self.f(**style))
        else:
            ws.write(row, col, v, self.f(**style))

    def total(self, ws, row, col, v, fmt=None, value=None, **kw):
        self.cell(ws, row, col, v, fmt, value, **{"bold": True, "bg_color": "#" + self.c["pale"], "top": 1,
                                                  "top_color": "#" + self.c["ink"], "bottom": 1, "bottom_color": "#" + self.c["ink"], **kw})

    def chart(self, kind, title, series, cats, size=(560, 300), colors=None, sub=None, labels=None, axis_fmt="#,##0",
              gap=60, legend=True):
        """series: [(name, range)], ranges as [sheet, r0, c0, r1, c1]."""
        ch = self.wb.add_chart({"type": kind, **({"subtype": sub} if sub else {})})
        cs = colors or [self.c["main"], self.c["accent"], self.c["soft"]]
        for (n, r), c in zip(series, cs):
            s = {"name": n, "categories": cats, "values": r}
            if kind == "line":
                s["line"] = {"color": "#" + c, "width": 2.5}
            else:
                s.update(fill={"color": "#" + c}, border={"color": "#FFFFFF", "width": 1}, gap=gap)
                if sub != "stacked":
                    s["overlap"] = -5
            if labels:
                s["data_labels"] = {"value": True, "num_format": labels, "font": {
                    "name": SANS, "size": 10, "color": "#FFFFFF" if sub == "stacked" else "#" + TEXT}}
            ch.add_series(s)
        ch.set_title({"name": title, "overlay": False, "name_font": {"name": SANS, "size": 12, "bold": True, "color": "#" + TEXT}})
        axis = {"num_font": {"name": SANS, "size": 10, "color": "#" + GREY}, "line": {"color": "#" + LINE}}
        value = {"num_format": axis_fmt, "major_gridlines": {"visible": not labels, "line": {"color": "#E7EAEE"}},
                 "line": {"none": True}, "num_font": axis["num_font"], "visible": not labels}
        if kind == "bar":
            ch.set_x_axis({**value})
            ch.set_y_axis({**axis, "reverse": True, "major_gridlines": {"visible": False}})
        else:
            ch.set_x_axis({**axis, "label_position": "low"})
            ch.set_y_axis(value)
        ch.set_legend({"position": "bottom", "font": {"name": SANS, "size": 10, "color": "#" + TEXT}} if legend and len(series) > 1 else {"none": True})
        ch.set_chartarea({"border": {"color": "#" + LINE}, "fill": {"color": "#FFFFFF"}})
        ch.set_size({"width": size[0], "height": size[1]})
        return ch

    def save(self):
        self.wb.close()


# ------------------------------------------------------------------------------------------------ PowerPoint
class Deck:
    """13.33 x 7.5 inch slides on real layouts: titles sit in title places, charts and tables are native."""

    def __init__(self, look, title, client, at, by="Sara Haddad"):
        import re
        import pptx
        from pptx.dml.color import RGBColor
        from pptx.util import Inches, Pt
        self.I, self.Pt, self.RGB, self.c = Inches, Pt, RGBColor.from_string, LOOK[look]
        self.client, self.n = client, 0
        p = self.p = pptx.Presentation()
        p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
        for rel in p.slide_master.part.rels.values():
            if rel.reltype.endswith("/theme"):
                x = rel.target_part.blob.decode("utf8")
                x = re.sub(r'(<a:majorFont>\s*<a:latin typeface=")[^"]*', r"\g<1>" + SERIF, x)
                x = re.sub(r'(<a:minorFont>\s*<a:latin typeface=")[^"]*', r"\g<1>" + SANS, x)
                for tag, c in (("dk2", "ink"), ("lt2", "pale"), ("accent1", "main"), ("accent2", "accent"), ("accent3", "soft")):
                    x = re.sub(rf"(<a:{tag}>\s*<a:srgbClr val=\")[0-9A-Fa-f]{{6}}", r"\g<1>" + self.c[c], x)
                rel.target_part._blob = x.encode("utf8")
        cp = p.core_properties
        cp.title, cp.author, cp.created, cp.modified, cp.last_modified_by = title, by, at, at, by
        self.only = next(l for l in p.slide_layouts if l.name == "Title Only")
        self.blank = self.only
        for holder in (p.slide_master, self.only):
            for sh in list(holder.placeholders):
                if sh.placeholder_format.type in (13, 15, 16):
                    sh._element.getparent().remove(sh._element)
                elif sh.placeholder_format.type == 1:
                    sh.left, sh.top, sh.width, sh.height = Inches(.7), Inches(.5), Inches(11.9), Inches(1.0)

    def text(self, s, x, y, w, h, paras, size=16, color=TEXT, font=None, bold=False, align=None, anchor=None, gap=6):
        b = s.shapes.add_textbox(self.I(x), self.I(y), self.I(w), self.I(h))
        self.fill_text(b.text_frame, paras, size, color, font, bold, align, anchor, gap)
        return b

    def fill_text(self, tf, paras, size, color=TEXT, font=None, bold=False, align=None, anchor=None, gap=6):
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        if anchor is not None:
            tf.vertical_anchor = anchor
        for i, t in enumerate(paras if isinstance(paras, list) else [paras]):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = self.Pt(gap)
            p.line_spacing = 1.04
            if align:
                p.alignment = align
            for k, part in enumerate(t.split("**")):
                if part:
                    r = p.add_run()
                    r.text = part
                    r.font.size, r.font.bold = self.Pt(size), bool(k % 2) or bold
                    r.font.color.rgb = self.RGB(color)
                    if font:
                        r.font.name = font

    def rect(self, s, x, y, w, h, fill, line=None, shape=1):
        r = s.shapes.add_shape(shape, self.I(x), self.I(y), self.I(w), self.I(h))
        if fill:
            r.fill.solid()
            r.fill.fore_color.rgb = self.RGB(fill)
        else:
            r.fill.background()
        if line:
            r.line.color.rgb = self.RGB(line)
            r.line.width = self.Pt(1)
        else:
            r.line.fill.background()
        st = r._element.find("{http://schemas.openxmlformats.org/presentationml/2006/main}style")
        r._element.remove(st)  # the default style brings a shadow
        return r

    def cover(self, title, sub, date, art, kind=None):
        """A dark first slide with a drawing on the right."""
        s = self.p.slides.add_slide(self.only)
        self.n += 1
        s.background.fill.solid()
        s.background.fill.fore_color.rgb = self.RGB(self.c["dark"])
        pic = s.shapes.add_picture(art, self.I(7.0), 0, self.I(6.333), self.I(7.5))
        s.shapes._spTree.remove(pic._element)
        s.shapes._spTree.insert(2, pic._element)
        t = s.shapes.title
        t.left, t.top, t.width, t.height = self.I(.7), self.I(2.15), self.I(5.9), self.I(2.3)
        self.fill_text(t.text_frame, title, 40, "FFFFFF", SERIF, align=1, anchor=4)
        self.text(s, .7, 4.65, 5.7, 1.0, sub, 19, self.c["soft"])
        self.text(s, .7, .6, 5, .5, "Harlow & Reed", 18, "FFFFFF", SERIF, True)
        self.text(s, .7, 6.55, 5.7, .4, date, 14, "FFFFFF")
        return s

    def slide(self, title, source=None):
        s = self.p.slides.add_slide(self.only)
        self.n += 1
        t = s.shapes.title
        t.left, t.top, t.width, t.height = self.I(.7), self.I(.5), self.I(11.9), self.I(1.05)
        self.fill_text(t.text_frame, title, 27, self.c["ink"], SERIF, align=1, anchor=1)
        self.text(s, .7, 7.0, 9.5, .3, (f"Source: {source}" if source else self.client), 10.5, GREY)
        self.text(s, 10.6, 7.0, 2.0, .3, f"Harlow & Reed   {self.n}", 10.5, GREY, align=3)
        return s

    def chart(self, s, kind, cats, series, x, y, w, h, colors=None, fmt="0", stacked=False, size=13, legend=True, gap=55):
        from pptx.chart.data import CategoryChartData
        from pptx.enum.chart import XL_CHART_TYPE as X
        from pptx.enum.chart import XL_LABEL_POSITION as L
        from pptx.enum.chart import XL_LEGEND_POSITION as G
        d = CategoryChartData()
        d.categories = cats
        for n, v in series:
            d.add_series(n, [round(a, 2) for a in v])
        t = {("col", True): X.COLUMN_STACKED, ("col", False): X.COLUMN_CLUSTERED, ("bar", False): X.BAR_CLUSTERED,
             ("bar", True): X.BAR_STACKED, ("line", False): X.LINE_MARKERS}[(kind, stacked)]
        ch = s.shapes.add_chart(t, self.I(x), self.I(y), self.I(w), self.I(h), d).chart
        ch.font.size, ch.font.name = self.Pt(size), SANS
        ch.font.color.rgb = self.RGB(TEXT)
        ch.has_title = False
        ch.has_legend = legend and len(series) > 1
        if ch.has_legend:
            ch.legend.position, ch.legend.include_in_layout = G.TOP, False
        v, c = ch.value_axis, ch.category_axis
        v.visible, v.has_major_gridlines = False, False
        v.minimum_scale = 0
        c.format.line.color.rgb = self.RGB("C3CAD2")
        c.has_major_gridlines = False
        c.major_tick_mark = -4142
        if kind == "bar":
            c.reverse_order = True
        pl = ch.plots[0]
        if kind != "line":
            pl.gap_width = gap
            pl.overlap = 100 if stacked else -6
        for sr, col in zip(pl.series, colors or [self.c["main"], self.c["accent"], self.c["soft"]]):
            if kind == "line":
                sr.format.line.color.rgb = self.RGB(col)
                sr.format.line.width = self.Pt(3)
                sr.smooth = False
            else:
                sr.format.fill.solid()
                sr.format.fill.fore_color.rgb = self.RGB(col)
                sr.format.line.color.rgb = self.RGB("FFFFFF")
            dl = sr.data_labels
            dl.show_value, dl.number_format, dl.number_format_is_linked = True, fmt, False
            dl.font.size, dl.font.bold = self.Pt(size), True
            dl.font.color.rgb = self.RGB("FFFFFF" if stacked else TEXT)
            dl.position = L.CENTER if stacked else (L.ABOVE if kind == "line" else L.OUTSIDE_END)
        return ch

    def table(self, s, head, rows, x, y, widths, row_h=.45, size=14, right=(), total=False):
        g = s.shapes.add_table(len(rows) + 1, len(head), self.I(x), self.I(y), self.I(sum(widths)), self.I(row_h * (len(rows) + 1)))
        t = g.table
        pr = t._tbl.tblPr
        for k in ("bandRow", "firstRow"):
            pr.set(k, "0")
        st = pr.find("{http://schemas.openxmlformats.org/drawingml/2006/main}tableStyleId")
        if st is not None:
            st.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
        for j, w in enumerate(widths):
            t.columns[j].width = self.I(w)
        from lxml import etree
        ns = "http://schemas.openxmlformats.org/drawingml/2006/main"
        for i, r in enumerate([head] + rows):
            t.rows[i].height = self.I(row_h)
            last = total and i == len(rows)
            for j, v in enumerate(r):
                c = t.cell(i, j)
                self.fill_text(c.text_frame, str(v), size, "FFFFFF" if i == 0 else TEXT, bold=i == 0 or last,
                               align=3 if j in right else 1, gap=0)
                c.margin_left = c.margin_right = self.I(.12)
                c.margin_top = c.margin_bottom = self.I(.05)
                c.vertical_anchor = 3
                tp = c._tc.get_or_add_tcPr()
                if i:
                    ln = etree.SubElement(tp, f"{{{ns}}}lnB", w="9525" if not last else "15875")
                    f = etree.SubElement(ln, f"{{{ns}}}solidFill")
                    etree.SubElement(f, f"{{{ns}}}srgbClr", val=LINE if not last else self.c["ink"])
                fill = self.c["ink"] if i == 0 else (self.c["pale"] if last else None)
                f = etree.SubElement(tp, f"{{{ns}}}" + ("solidFill" if fill else "noFill"))
                if fill:
                    etree.SubElement(f, f"{{{ns}}}srgbClr", val=fill)
        return t

    def stat(self, s, x, y, w, number, what, size=40, color=None):
        self.text(s, x, y, w, .8, number, size, color or self.c["main"], SERIF)
        self.text(s, x, y + size / 72 * 1.35, w, .9, what, 14, GREY)

    def save(self, path):
        self.p.save(path)


# ------------------------------------------------------------------------------------------------ drawings
def art(kind, look, w=950, h=1125):
    """A quiet line drawing for covers: 'city' (street plan), 'port' (cranes), 'building' (windows)."""
    out = Path(tempfile.gettempdir()) / f"mp-look-art-{os.getpid()}.png"
    page_png(f"<style>*{{margin:0}}</style>{art_svg(kind, look, w, h)}", out, w, h)
    from PIL import Image
    buf = io.BytesIO()
    Image.open(out).convert("RGB").quantize(128).save(buf, "PNG", optimize=True)
    out.unlink()
    buf.seek(0)
    return buf


def art_svg(kind, look, w=950, h=1125):
    import random
    r, c = random.Random(7), LOOK[look]
    bg, a, b, hi = "#" + c["dark"], "#" + c["main"], "#" + c["soft"], "#" + c["accent"]
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" style="display:block"><rect width="{w}" height="{h}" fill="{bg}"/>']
    if kind == "city":
        o.append(f'<g transform="translate({w / 2},{h / 2}) rotate(-17) translate(-900,-900)">')
        x = 0
        blocks = []
        while x < 1800:
            bw = r.choice([70, 90, 120, 150])
            y = 0
            while y < 1800:
                bh = r.choice([50, 70, 90, 130])
                blocks.append((x, y, bw - 12, bh - 12))
                y += bh + (22 if r.random() < .12 else 0)
            x += bw + (26 if r.random() < .22 else 0)
        for bx, by, bw, bh in blocks:
            q = r.random()
            o.append(f'<rect x="{bx}" y="{by}" width="{bw}" height="{bh}" fill="{a}" opacity="{.18 + .55 * q ** 2:.2f}"/>')
        o.append(f'<path d="M-50 1130 C500 1010 700 1220 1100 860 S1600 480 1900 520" stroke="{bg}" stroke-width="46" fill="none"/>'
                 f'<path d="M-50 1130 C500 1010 700 1220 1100 860 S1600 480 1900 520" stroke="{b}" stroke-width="2" fill="none" opacity=".7"/>')
        for i, (px, py) in enumerate([(620, 520), (800, 690), (980, 560), (700, 890), (910, 1030), (1090, 760), (1180, 980), (760, 1210), (1010, 1260), (1210, 610), (840, 420), (1130, 1170)]):
            o.append(f'<circle cx="{px}" cy="{py}" r="34" fill="{hi}" opacity=".18"/><circle cx="{px}" cy="{py}" r="{13 if i % 3 else 18}" fill="{hi}"/>')
        o.append("</g>")
    elif kind == "port":
        sea = h * .72
        o.append(f'<rect y="{h * .30}" width="{w}" height="{sea - h * .30}" fill="{a}" opacity=".18"/><circle cx="{w * .70}" cy="{h * .30}" r="{w * .13}" fill="{hi}" opacity=".95"/>')
        for i, (x, s, op) in enumerate([(w * .02, .74, .45), (w * .32, .86, .7), (w * .62, 1.05, 1)]):
            k = lambda v: v * s * w / 950
            y = sea
            o.append(f'<g stroke="{b}" stroke-width="{k(9):.1f}" fill="none" opacity="{op}" stroke-linejoin="round">'
                     f'<path d="M{x} {y} V{y - k(430)} M{x + k(150)} {y} V{y - k(430)} M{x} {y - k(190)} H{x + k(150)} M{x} {y} L{x + k(150)} {y - k(190)} M{x + k(150)} {y} L{x} {y - k(190)}"/>'
                     f'<path d="M{x - k(190)} {y - k(430)} H{x + k(330)} M{x} {y - k(430)} L{x + k(75)} {y - k(620)} L{x + k(150)} {y - k(430)} M{x + k(75)} {y - k(620)} L{x - k(180)} {y - k(430)} M{x + k(75)} {y - k(620)} L{x + k(320)} {y - k(430)}"/>'
                     f'<path d="M{x - k(110)} {y - k(430)} V{y - k(250)}" stroke-width="{k(3):.1f}"/></g>'
                     f'<rect x="{x - k(150)}" y="{y - k(250)}" width="{k(80)}" height="{k(34)}" fill="{hi}" opacity="{op}"/>')
        n, bw = 17, w / 17
        for row in range(3):
            for i in range(n):
                if row == 2 and r.random() < .5 or row == 1 and r.random() < .15:
                    continue
                o.append(f'<rect x="{i * bw + 1.5:.1f}" y="{sea + 40 * h / 1125 - row * 36 * h / 1125:.1f}" width="{bw - 3:.1f}" height="{33 * h / 1125:.1f}" fill="{r.choice([a, a, b, "#" + c["ink"], hi])}" opacity="{r.choice([.95, .8, .65])}"/>')
        o.append(f'<rect y="{sea + 74 * h / 1125}" width="{w}" height="{h}" fill="{bg}"/>')
        for i in range(16):
            y = sea + (95 + i * 17) * h / 1125
            x = r.random() * w * .5
            o.append(f'<path d="M{x:.0f} {y:.0f} h{w * (.15 + r.random() * .5):.0f}" stroke="{b}" stroke-width="2" opacity="{.5 - i * .025:.2f}"/>')
    else:
        cols, rows = 9, 13
        cw, rh = w / cols, h / rows
        for i in range(cols):
            for j in range(rows):
                q = r.random()
                lit = q > .86
                o.append(f'<rect x="{i * cw + 7:.1f}" y="{j * rh + 7:.1f}" width="{cw - 14:.1f}" height="{rh - 14:.1f}" fill="{hi if lit else a}" opacity="{.95 if lit else .16 + .5 * q ** 2:.2f}"/>')
                if q < .5:
                    o.append(f'<rect x="{i * cw + 7:.1f}" y="{j * rh + 7:.1f}" width="{cw - 14:.1f}" height="{(rh - 14) * (.2 + q):.1f}" fill="{b}" opacity=".28"/>')
    return "".join(o) + "</svg>"


def data_uri(buf, mime="image/png"):
    return f"data:{mime};base64," + base64.b64encode(buf.getvalue() if hasattr(buf, "getvalue") else buf).decode()
