"""What the tests of the page parts share: reading a saved deck back as a person sees it. Shapes with their place, the colour
of every word and of what lies behind it, the figures the trace reads, and the look at the finished file."""
import contextlib
import io
import re
import sys
from pathlib import Path
from types import SimpleNamespace as Seen

from lxml import etree
from pptx import Presentation
from pptx.oxml.ns import qn

APP = Path(__file__).resolve().parents[1]
sys.path[:0] = [p for p in (str(APP), str(APP / "defaults" / "skills" / "slides")) if p not in sys.path]
import deck as D  # noqa: E402

SIDES = [{}, {"rtl": True}, {"paper": "A4"}]
IDS = ["left to right", "right to left", "A4"]
NUMBER = re.compile(r"\s*[1-9]\s*")


def save(d, path):
    """(faults, remarks) of save(), as texts. Remarks are what a reader will notice."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        faults = d.save(path)
    lines, remarks, on = out.getvalue().splitlines(), [], False
    for line in lines:
        if line.startswith("What a reader will notice"):
            on = True
        elif on and line.startswith("slide "):
            remarks.append(line)
        elif on:
            break
    assert "did not run" not in out.getvalue(), out.getvalue()                # a look that broke is no silence
    assert "were not checked" not in out.getvalue() and "was not checked" not in out.getvalue(), out.getvalue()
    return [w for _, w in faults], remarks


def right(d, path):
    """A right deck: save() has nothing to say, neither a fault nor a remark."""
    faults, remarks = save(d, path)
    assert (faults, remarks) == ([], []), (faults, remarks)


def drawn_right(folder, name):
    """The look at the finished file, with its pages drawn, proves no fault either."""
    from meshpool_harness import office_finish as OF
    r = OF.check_file(folder, name, render=True, request="Make the paper for the board")
    assert not r.get("error"), r
    proved = [x["message"] for x in r["fails"] if OF.proved(x)]
    assert proved == [], proved


def items(prs):
    """[(label, figure)] as the trace reads them, spaces plain."""
    return [(" ".join(x.label.split()), x.shown.replace("\u00a0", " ").replace("\u2212", "-")) for x in D._slide_items(prs)]


def plain(text):
    return " ".join(str(text).replace("\u00a0", " ").replace("\u2212", "-").replace("\u200e", "").split())


def shapes(slide):
    """Every shape of the slide with its box in inches, members of groups too, from the back to the front."""
    out = []
    for sh, b in D._things(slide.shapes):
        out.append(Seen(shape=sh, name=sh.name, x=b.x, y=b.y, w=b.w, h=b.h, r=b.x + b.w, b=b.y + b.h, mx=b.x + b.w / 2, my=b.y + b.h / 2,
                        text=plain(sh.text_frame.text) if sh.has_text_frame else ""))
    return out


def named(slide, name):
    return [s for s in shapes(slide) if s.name == name]


def saying(slide, text):
    return [s for s in shapes(slide) if text in s.text]


def circles(slide):
    """The numbers 1, 2 .. that stand alone in a shape of their own, by number."""
    out = {}
    for s in shapes(slide):
        if NUMBER.fullmatch(s.text) and not s.shape.is_placeholder:
            out.setdefault(int(s.text), []).append(s)
    return out


def marked_columns(slide):
    """The columns of the first chart over which circles are laid, by the number in the circle: {1: [2]} is the third column."""
    chart, frame = charts(slide)[0], named(slide, "Chart")[0]
    x, _, w, _ = pinned(chart)
    count, left, wide = len(list(chart.plots[0].categories)), frame.x + frame.w * x, frame.w * w
    return {n: at for n, found in circles(slide).items() if (at := [int((s.mx - left) / wide * count // 1) for s in found if s.name == "Mark"])}


def charts(slide):
    return [s.shape.chart for s in shapes(slide) if getattr(s.shape, "has_chart", False) and s.shape.has_chart]


def tables(slide):
    return [s.shape.table for s in shapes(slide) if getattr(s.shape, "has_table", False) and s.shape.has_table]


def cells(table):
    """Row by row in the order a person reads them: the kit writes the columns of an Arabic table from the right."""
    turned = next(a for a in table._tbl.iterancestors() if a.tag == qn("p:graphicFrame")).nvGraphicFramePr.cNvPr.get("name").endswith("from the right")
    return [[plain(c.text) for c in list(r.cells)[::-1 if turned else 1]] for r in table.rows]


def crossing(a, b, tol=0.02):
    return min(a.r, b.r) - max(a.x, b.x) > tol and min(a.b, b.b) - max(a.y, b.y) > tol


def off_the_page(prs):
    w, h = prs.slide_width / 914400, prs.slide_height / 914400
    return [(n, s.name, s.text[:30]) for n, sl in enumerate(prs.slides, 1) for s in shapes(sl)
            if s.x < -0.02 or s.y < -0.02 or s.r > w + 0.02 or s.b > h + 0.02]


def words_over_words(slide):
    """Pairs of shapes with words whose boxes cross. A box is as high as its words, so two that cross are printed over each other."""
    full = [s for s in shapes(slide) if s.text]
    for s in full:
        if s.shape.is_placeholder and s.shape._element is slide.shapes.title._element:                # its box has room for two lines, whatever it holds
            s.b = s.y + D._lines(s.text, D.TITLE, s.w, True) * D.TITLE * 1.2 / 72
    return [(a.text[:30], b.text[:30]) for i, a in enumerate(full) for b in full[i + 1:] if crossing(a, b, 0.04)]


# ---------------------------------------------------------------------------------------------------------- colours
def lum(color):
    parts = [int(color[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return sum(k * (v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4) for k, v in zip((0.2126, 0.7152, 0.0722), parts))


def contrast(a, b):
    low, high = sorted((lum(a), lum(b)))
    return (high + 0.05) / (low + 0.05)


class Colours:
    """RRGGBB of every colour in a saved deck, by its theme and the map of its master."""

    def __init__(self, prs):
        master = prs.slide_masters[0]
        theme = next(r.target_part for r in master.part.rels.values() if r.reltype.endswith("/theme"))
        scheme = etree.fromstring(theme.blob).find(".//" + qn("a:clrScheme"))
        self.slot = {etree.QName(e).localname: (e[0].get("val") if e[0].tag == qn("a:srgbClr") else e[0].get("lastClr")).upper() for e in scheme}
        self.map = dict(master._element.find(qn("p:clrMap")).attrib)
        self.master = master

    def hex(self, el):
        """Of an a:solidFill or any element that holds one colour. None when it holds none."""
        for c in el.iter(qn("a:srgbClr"), qn("a:schemeClr"), qn("a:sysClr")):
            base = c.get("val").upper() if c.tag == qn("a:srgbClr") else c.get("lastClr") if c.tag == qn("a:sysClr") else self.slot[self.map.get(c.get("val"), c.get("val"))]
            import colorsys
            r, g, b = (int(base[i:i + 2], 16) / 255 for i in (0, 2, 4))
            for tint in (int(x.get("val")) / 100000 for x in c.findall(qn("a:tint"))):      # mixed as light is: black at 75% is 898989, the grey of Office's own covers
                r, g, b = (((v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4) * tint + 1 - tint) ** (1 / 2.4) * 1.055 - 0.055 for v in (r, g, b))
            hue, light, sat = colorsys.rgb_to_hls(r, g, b)
            for change in c:
                by = int(change.get("val") or 0) / 100000
                kind = etree.QName(change).localname
                light = light * by if kind == "lumMod" else light + by if kind == "lumOff" else light
                sat = min(1, sat * by) if kind == "satMod" else sat
            return "".join(f"{round(v * 255):02X}" for v in colorsys.hls_to_rgb(hue, min(1, max(0, light)), sat))
        return None

    def fill(self, shape):
        """The colour a shape is filled with, None when what is behind it shows."""
        pr = shape._element.find(qn("p:spPr"))
        solid = pr.find(qn("a:solidFill")) if pr is not None else None
        return self.hex(solid) if solid is not None else None

    def page(self, slide):
        for part in (slide, slide.slide_layout, slide.slide_layout.slide_master):
            bg = part._element.find(qn("p:cSld") + "/" + qn("p:bg"))
            if bg is not None and self.hex(bg):
                return self.hex(bg)
        return "FFFFFF"

    def behind(self, slide, seen, at=None):
        x, y = at or (seen.mx, seen.my)
        color = self.page(slide)
        for s in shapes(slide):
            if s.shape._element is seen.shape._element:
                break
            if s.x - 0.01 <= x <= s.r + 0.01 and s.y - 0.01 <= y <= s.b + 0.01:
                color = self.fill(s.shape) or color
        return self.fill(seen.shape) or color

    def inherited(self, slide, shape):
        """The colour a placeholder's words have from its layout or the master."""
        if shape.is_placeholder:
            at = shape.placeholder_format.idx
            for ph in slide.slide_layout.placeholders:
                if ph.placeholder_format.idx == at:
                    own = ph._element.find(".//" + qn("a:lstStyle") + "//" + qn("a:solidFill"))
                    if own is not None:
                        return self.hex(own)
            if "TITLE" in str(shape.placeholder_format.type):
                own = self.master._element.find(".//" + qn("p:titleStyle") + "//" + qn("a:solidFill"))
                if own is not None:
                    return self.hex(own)
        return self.slot[self.map["tx1"]]


def faint(prs, least=4.5):
    """[(slide, words, their contrast)] of every word on a page that is hard to read against what lies behind it."""
    colours, out = Colours(prs), []

    def look(n, frame, behind, usual):
        for par in frame.paragraphs:
            for run in par.runs:
                if run.text.strip():
                    solid = run._r.find(qn("a:rPr") + "/" + qn("a:solidFill"))
                    got = contrast(colours.hex(solid) if solid is not None else usual, behind)
                    if got < least:
                        out.append((n, run.text[:30], round(got, 1)))
    for n, slide in enumerate(prs.slides, 1):
        for s in shapes(slide):
            if getattr(s.shape, "has_table", False) and s.shape.has_table:
                back = colours.behind(slide, s)
                for cell in s.shape.table.iter_cells():
                    pr = cell._tc.find(qn("a:tcPr"))
                    solid = pr.find(qn("a:solidFill")) if pr is not None else None
                    look(n, cell.text_frame, colours.hex(solid) if solid is not None else back, colours.slot[colours.map["tx1"]])
            elif s.text:
                look(n, s.shape.text_frame, colours.behind(slide, s), colours.inherited(slide, s.shape))
    return out


# ----------------------------------------------------------------------------------------------- what is in a chart
def val(el, path, default=None):
    """The val of an element down that path: val(ser, "c:marker/c:symbol")."""
    got = el.find("/".join(qn(p) for p in path.split("/")))
    return default if got is None else got.get("val")


def series_xml(chart):
    return list(chart._chartSpace.iter(qn("c:ser")))


def series_name(ser):
    return "".join(v.text or "" for v in ser.iterfind(qn("c:tx") + "//" + qn("c:v")))


def real_series(chart):
    """[(name, values)] of what a reader sees: neither the numbers of the marks nor a series without fill and line."""
    return [(plain(series_name(s)), [float(v.text) for v in s.iterfind(qn("c:val") + "//" + qn("c:v"))]) for s in series_xml(chart)
            if not NUMBER.fullmatch(series_name(s))]


def mark_points(chart):
    """{number: the place of its point} of the numbered circles in a chart."""
    out = {}
    for ser in series_xml(chart):
        if NUMBER.fullmatch(series_name(ser)):
            out[int(series_name(ser))] = [int(val(p, "c:idx")) for p in ser.findall(qn("c:dPt"))]
    return out


def explained(p, wanted=True):
    """As if a panel on the page explained each mark by its name, which is what gives marks their numbers."""
    p.points = [(m[2], k, lambda them: None) for k, m in enumerate(p.marks)] if wanted else []


def brought_out(p, names, asked):
    """What a part tells when its mark= brings these names out. asked takes the numbers that save() gives them."""
    p._mark(names, (), [(j, None) for j in range(len(names))], lambda numbers, marks: asked.append([(n, names[j]) for n, (j, _) in zip(numbers, marks)]))


def workbook(chart):
    """The rows of the sheet behind the chart, which "Edit data" opens."""
    from openpyxl import load_workbook
    book = load_workbook(io.BytesIO(chart.part.chart_workbook.xlsx_part.blob))
    return [list(r) for r in book.active.iter_rows(values_only=True)]


def pinned(chart):
    """The place of the plot area as shares of the chart, None when the program that draws it chooses."""
    man = chart._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout"))
    if man is None or val(man, "c:layoutTarget") != "inner":
        return None
    return tuple(float(val(man, "c:" + k)) for k in "xywh")


def point_fill(colours, ser, j):
    """The colour of one bar: its own, else that of its series."""
    for p in ser.findall(qn("c:dPt")):
        if int(val(p, "c:idx")) == j and p.find(qn("c:spPr") + "/" + qn("a:solidFill")) is not None:
            return colours.hex(p.find(qn("c:spPr") + "/" + qn("a:solidFill")))
    solid = ser.find(qn("c:spPr") + "/" + qn("a:solidFill"))
    return colours.hex(solid) if solid is not None else None


def outlined(ser, j=None):
    """Whether the bar (or with no j the whole series) has a drawn outline."""
    at = [ser] if j is None else [p for p in ser.findall(qn("c:dPt")) if int(val(p, "c:idx")) == j]
    return any(p.find(qn("c:spPr") + "/" + qn("a:ln") + "/" + qn("a:solidFill")) is not None for p in at)


def opened(path):
    return Presentation(str(path))


def bar_hues(series):
    """The colour each bar of a series is seen in, (theme colour, brightness): its own, or else that of its series, which the legend shows."""
    own = {int(p.find(qn("c:idx")).get("val")) for p in series._element.iterfind(qn("c:dPt"))}
    return [(c.theme_color, round(c.brightness, 2)) for j in range(len(series.values)) for c in [(series.points[j] if j in own else series).format.fill.fore_color]]
