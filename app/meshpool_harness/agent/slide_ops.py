"""edit_office_file on a PowerPoint deck, one slide at a time, for any deck (B6). Slides, rows and columns count
from 1. Parts nobody changed keep the file's own bytes (engines/forge/merge.open_deck). Text is read from the XML, so
looking at a slide never changes it."""
from __future__ import annotations

import copy
import re

from lxml import etree
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TARGET_MODE as RTM
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import _Relationship
from pptx.oxml.ns import qn
from pptx.parts.image import Image
from pptx.text.text import Font, _Paragraph
from pptx.util import Inches, Pt

from engines.forge import merge as MG
from meshpool_harness.agent import word_edit

ALIASES = {"replace": "replace_text", "find_replace": "replace_text"}
_RTL = {"ar", "he", "fa", "ur"}
_LANGS = {"arabic": "ar", "english": "en", "french": "fr", "german": "de", "spanish": "es", "hebrew": "he",
          "persian": "fa", "urdu": "ur"}
_LOCALE = {"ar": "ar-SA", "en": "en-US", "fr": "fr-FR", "de": "de-DE", "es": "es-ES", "he": "he-IL", "fa": "fa-IR",
           "ur": "ur-PK"}


class NotDone(Exception):
    """Why one step was not run, in words."""


def card_line(o: dict) -> str:
    """One step in plain words, for the approval card."""
    op, n = ALIASES.get(str(o.get("op")), str(o.get("op"))), o.get("slide", 1)
    say = lambda k: repr(str(o.get(k) or "")[:50])                       # noqa: E731
    lines = {"set_notes": f"Set the speaker notes on slide {n}", "set_title": f"Set the title of slide {n} to {say('text')}",
             "set_shape_text": f"Change the text of {say('shape')} on slide {n} to {say('text')}",
             "format_text": f"Format {say('find') if o.get('find') else say('shape')} on slide {n}",
             "set_table_cell": f"Set row {o.get('row')}, column {o.get('col')} of the table on slide {n} to {say('text')}",
             "set_chart_data": f"Change the chart's figures on slide {n}",
             "swap_picture": f"Swap a picture on slide {n} for {say('image')}",
             "add_picture": f"Add the picture {say('image')} to slide {n}",
             "add_slide": f"Add a slide {say('title')}", "delete_slide": f"Delete slide {n}",
             "duplicate_slide": f"Duplicate slide {n}", "move_slide": f"Move slide {n} to place {o.get('to')}",
             "set_layout": f"Change the layout of slide {n} to {say('layout')}",
             "translate": f"Translate the deck to {o.get('language') or 'another language'}"}
    return lines.get(op) or op.replace("_", " ")


# ------------------------------------------------------------------------------------------------ looking

def _shapes(shapes):
    for s in shapes:
        yield s
        if s._element.tag == qn("p:grpSp"):
            yield from _shapes(s.shapes)


def _slide(prs, o, key="slide"):
    try:
        n = int(o.get(key) if o.get(key) is not None else 1)
    except (TypeError, ValueError):
        raise NotDone(f"`{key}` must be a slide number") from None
    if not 1 <= n <= len(prs.slides):
        raise NotDone(f"no slide {n}: the deck has {len(prs.slides)}")
    return prs.slides[n - 1], n


def _scope(prs, o) -> list:
    """[(number, slide)] the step is about: `slides` or `slide`, else all."""
    got = o.get("slides") if o.get("slides") not in (None, []) else o.get("slide")
    if got is None:
        return list(enumerate(prs.slides, 1))
    nums = [int(x) for x in re.findall(r"\d+", str(got))]
    return [(n, _slide(prs, {"slide": n})[0]) for n in nums]


def _named(slide, n, name, want=None, what="shape"):
    """The shape called `name`, or the only one `want` accepts; else which ones there are."""
    fit = [s for s in _shapes(slide.shapes) if want is None or want(s)]
    if name:
        hit = next((s for s in fit if s.name == str(name)), None)
    else:
        hit = fit[0] if len(fit) == 1 else None
    if hit is None:
        have = ", ".join(s.name for s in fit) or "none"
        raise NotDone((f"no {what} {str(name)!r} on slide {n}" if name else f"say which {what} on slide {n} with `shape`")
                      + f": it has {have}")
    return hit


def _charts(slide):
    return [r.target_part for r in slide.part.rels.values() if not r.is_external and r.reltype == RT.CHART]


def _plain(p) -> str:
    return "".join(t.text or "" for t in p.iter(qn("a:t"))).strip()


# ------------------------------------------------------------------------------------------------ text

def _main_rpr(p):
    runs = p.findall(qn("a:r"))
    if not runs:
        end = p.find(qn("a:endParaRPr"))
        if end is None:
            return None
        rpr = copy.deepcopy(end)
        rpr.tag = qn("a:rPr")
        return rpr
    rpr = max(runs, key=lambda r: len(r.findtext(qn("a:t")) or "")).find(qn("a:rPr"))
    return None if rpr is None else copy.deepcopy(rpr)


def _para_text(p, text: str):
    """One paragraph's words replaced; its level, bullet and the look of its longest run stay."""
    rpr, end = _main_rpr(p), p.find(qn("a:endParaRPr"))
    for c in list(p):
        if c.tag != qn("a:pPr"):
            p.remove(c)
    if text:
        r = etree.SubElement(p, qn("a:r"))
        if rpr is not None:
            r.append(rpr)
        etree.SubElement(r, qn("a:t")).text = text
    if end is not None:
        p.append(end)


def _body_text(body, lines: list):
    """A text body's paragraphs replaced, line i in the look of paragraph i (else of the last one)."""
    old = body.findall(qn("a:p"))
    new = []
    for i, line in enumerate(lines):
        src = old[min(i, len(old) - 1)]
        p = body.makeelement(qn("a:p"), {})
        for c in src:
            p.append(copy.deepcopy(c))
        _para_text(p, line)
        new.append(p)
    for p in old:
        body.remove(p)
    for p in new:
        body.append(p)


def _lines(v) -> list:
    return [str(x) for x in v] if isinstance(v, list) else str(v or "").split("\n")


def _replace_text(prs, o, ctx):
    paras = [_Paragraph(p, None) for _n, s in _scope(prs, o)
             for root in [s._element, *(c._element for c in _charts(s))] for p in root.iter(qn("a:p"))]
    cut = None if o.get("whole_word") in word_edit.FALSE else []
    n = word_edit.replace(paras, o.get("find", ""), o.get("replace", ""), cut)
    if not n:
        raise NotDone(word_edit.in_longer("replace_text", str(o.get("find", "")), cut) if cut
                      else f"text not found: {str(o.get('find', ''))[:40]!r}")
    return f"replace_text {str(o.get('find', ''))[:30]!r}: {n} place(s){word_edit.left_alone(cut)}"


def _set_notes(prs, o, ctx):
    slide, n = _slide(prs, o)
    text = ctx["notes"](o.get("text", ""))
    if not text:                                              # never "notes set" over notes wiped to nothing
        why = "the text held only [QA] check lines" if str(o.get("text") or "").strip() else "no text was given"
        raise NotDone(f"notes not set on slide {n}: {why}; its notes are unchanged")
    slide.notes_slide.notes_text_frame.text = text
    return f"notes set on slide {n}"


def _title_of(slide):
    if slide.shapes.title is not None:
        return slide.shapes.title
    best = None
    for s in _shapes(slide.shapes):
        if not s.has_text_frame or not _plain(s._element):
            continue
        size = max((int(r.get("sz") or 1800) for r in s._element.iter(qn("a:rPr"))), default=1800)
        key = (-size, s.top or 0)
        if best is None or key < best[0]:
            best = (key, s)
    return best and best[1]


def _set_title(prs, o, ctx):
    slide, n = _slide(prs, o)
    title = _title_of(slide)
    if title is None:
        raise NotDone(f"slide {n} has no title to change")
    _body_text(title.text_frame._txBody, _lines(o.get("text")))
    return f"title of slide {n} set"


def _set_shape_text(prs, o, ctx):
    slide, n = _slide(prs, o)
    shape = _named(slide, n, o.get("shape"), lambda s: s.has_text_frame)
    if o.get("text") is None:
        raise NotDone("set_shape_text needs `text`")
    _body_text(shape.text_frame._txBody, _lines(o.get("text")))
    return f"text of {shape.name} on slide {n} set"


def _split(r, at: int):
    """Cut a run in two at character `at`, both in its look; the second is returned."""
    t = r.findtext(qn("a:t")) or ""
    more = copy.deepcopy(r)
    r.find(qn("a:t")).text, more.find(qn("a:t")).text = t[:at], t[at:]
    r.addnext(more)
    return more


def _runs_of(p, find: str) -> list:
    """The runs that hold `find` in this paragraph, cut so they hold nothing else."""
    out, start = [], 0
    while True:
        runs = p.findall(qn("a:r"))
        a = "".join(r.findtext(qn("a:t")) or "" for r in runs).find(find, start)
        if a < 0:
            return out
        start, b, at = a + len(find), a + len(find), 0
        for r in runs:
            size = len(r.findtext(qn("a:t")) or "")
            lo, hi = max(a - at, 0), min(b - at, size)
            if lo < hi:
                if hi < size:
                    _split(r, hi)
                out.append(_split(r, lo) if lo else r)
            at += size


def _format_text(prs, o, ctx):
    slide, n = _slide(prs, o)
    root = _named(slide, n, o.get("shape"))._element if o.get("shape") else slide._element
    find = str(o.get("find") or "")
    if not find and not o.get("shape"):
        raise NotDone("format_text needs `find` (the words) or `shape`")
    look = {k: o[k] not in word_edit.FALSE for k in ("bold", "italic", "underline") if o.get(k) is not None}
    color = str(o.get("color") or "").lstrip("#")
    if color and not re.fullmatch(r"[0-9A-Fa-f]{6}", color):
        raise NotDone("`color` must be six hex digits, like 003366")
    if not (look or color or o.get("size") or o.get("font")):
        raise NotDone("format_text needs bold, italic, underline, size, color or font")
    runs = [r for p in root.iter(qn("a:p")) for r in (_runs_of(p, find) if find else p.findall(qn("a:r")))]
    if not runs:
        raise NotDone(f"text not found on slide {n}: {find[:40]!r}")
    for r in runs:
        font = Font(r.get_or_add_rPr())
        for k, v in look.items():
            setattr(font, k, v)
        if o.get("size"):
            font.size = Pt(float(o["size"]))
        if o.get("font"):
            font.name = str(o["font"])
        if color:
            font.color.rgb = RGBColor.from_string(color.upper())
    return f"formatted {find[:30]!r} on slide {n}" if find else f"formatted {o['shape']} on slide {n}"


def _set_table_cell(prs, o, ctx):
    slide, n = _slide(prs, o)
    frame = _named(slide, n, o.get("shape"), lambda s: s.has_table, "table")
    table = frame.table
    rows, cols = len(table.rows), len(table.columns)
    r, c = int(o.get("row") or 0), int(o.get("col") or o.get("column") or 0)
    if not (1 <= r <= rows and 1 <= c <= cols):
        raise NotDone(f"the table on slide {n} has {rows} rows and {cols} columns, so there is no row {r}, column {c}")
    from engines.forge.rtl_table import as_read
    _body_text(as_read(frame)[r - 1][c - 1].text_frame._txBody, _lines(o.get("text", o.get("value"))))      # the column as the document reader counts it
    return f"row {r}, column {c} of the table on slide {n} set"


# ------------------------------------------------------------------------------------------------ charts, pictures

def _set_chart_data(prs, o, ctx):
    slide, n = _slide(prs, o)
    frame = _named(slide, n, o.get("shape"), lambda s: s.has_chart, "chart")
    chart = frame.chart
    series = o.get("series")
    if not isinstance(series, dict) or not series or not all(isinstance(v, list) for v in series.values()):
        raise NotDone('set_chart_data needs `series` like {"name": [figures]}')
    fmt = next((e.text for e in chart._chartSpace.iter(qn("c:formatCode")) if e.text), "General")
    kind = chart.chart_type.name
    if kind.startswith(("XY", "BUBBLE")):
        data = (BubbleChartData if kind.startswith("BUBBLE") else XyChartData)(number_format=fmt)
        for name, points in series.items():
            s = data.add_series(str(name))
            for p in points:
                s.add_data_point(*(float(x) for x in p))
    else:
        cats = o.get("categories") or list(chart.plots[0].categories)
        if any(len(v) != len(cats) for v in series.values()):
            raise NotDone(f"each series needs {len(cats)} figures, one per category")
        data = CategoryChartData(number_format=fmt)
        data.categories = cats
        for name, values in series.items():
            data.add_series(str(name), [None if v is None else float(v) for v in values])
    before = _reach(chart)
    chart.replace_data(data)
    return f"chart on slide {n} given its new figures" + _room_again(slide, frame, before)


def _reach(chart):
    """What the axis and the names beside a chart were made for: how high and how low its columns go, their last figures, and the lines that never change."""
    bars, flat, highs, lows = [], {}, [0.0], [0.0]
    for plot in chart.plots:
        rows = [(s.name, list(s.values)) for s in plot.series]
        stacked = any(g.get("val") in ("stacked", "percentStacked") for g in plot._element.iterfind(qn("c:grouping")))
        for column in zip(*(vs for _, vs in rows)):
            vs = [v for v in column if v is not None]
            highs.append(sum(v for v in vs if v > 0) if stacked else max(vs, default=0))
            lows.append(sum(v for v in vs if v < 0) if stacked else min(vs, default=0))
        flat.update({name: vs[0] for name, vs in rows if len(vs) > 1 and len(set(vs)) == 1})
        bars += [(name, vs[-1]) for name, vs in rows if vs and stacked]
    return max(highs), min(lows), bars, flat


def _room_again(slide, frame, before):
    """The deck kit sets the ends of an axis and writes names beside the chart as text. New figures outgrow both: a bar was cut off at the
    old end of the axis, and the name of a limit stayed where its line had been. Then the program sets the axis and a legend has the names."""
    from pptx.enum.chart import XL_LEGEND_POSITION
    chart, over = frame.chart, lambda s: s.left < frame.left + frame.width and frame.left < s.left + s.width and s.top < frame.top + frame.height and frame.top < s.top + s.height
    high, low, bars, flat = _reach(chart)
    laid = [s for s in slide.shapes if s._element.tag == qn("p:grpSp") and over(s)]
    names = [s for s in laid if s.name == "Names"]
    scales = [ax.find(qn("c:scaling")) for ax in chart._chartSpace.iter(qn("c:valAx"))]
    top, foot = ([float(e.get("val")) for x in scales for e in x.iterfind(qn(tag))] for tag in ("c:max", "c:min"))
    cut = len(scales) == 1 and (any(before[0] <= t < high for t in top) or any(low < f <= before[1] for f in foot))         # an end that a person set inside the figures is meant
    if cut or names and (before[2], before[3]) != (bars, flat):
        for x in scales:
            for tag in ("c:max", "c:min"):
                if (e := x.find(qn(tag))) is not None and not (tag == "c:min" and float(e.get("val")) == 0 <= low):
                    x.remove(e)
        sizes = [r.font.size for g in names for s in g.shapes if s.has_text_frame for p in s.text_frame.paragraphs for r in p.runs if r.font.size]
        for g in names:
            g._element.getparent().remove(g._element)
        if names:
            for lay in chart._chartSpace.findall(f".//{qn('c:plotArea')}/{qn('c:layout')}/{qn('c:manualLayout')}"):
                lay.getparent().remove(lay)
            chart.has_legend = False
            chart.has_legend = True
            chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.TOP, False
            if sizes:
                chart.legend.font.size = sizes[0]
            for ser in chart._chartSpace.iter(qn("c:ser")):           # a line that is not drawn: the sum over a stack
                if ser.find(f"{qn('c:spPr')}/{qn('a:ln')}/{qn('a:noFill')}") is not None and ser.getparent().tag == qn("c:lineChart"):
                    gone = etree.Element(qn("c:legendEntry"))
                    etree.SubElement(gone, qn("c:idx")).set("val", ser.find(qn("c:idx")).get("val"))
                    etree.SubElement(gone, qn("c:delete")).set("val", "1")
                    chart.legend._element.find(qn("c:legendPos")).addnext(gone)
    left = [s.name for s in laid if s.name != "Names"]
    return f". What is laid over the chart did not move ({', '.join(left)}): look at the page, and delete or move it where it no longer fits" if left else ""


def _image(o, ctx):
    path = ctx["image"](str(o.get("image") or o.get("path") or ""))      # raises NotDone outside the project
    w, h = Image.from_file(str(path)).size
    return path, w / h


def _swap_picture(prs, o, ctx):
    slide, n = _slide(prs, o)
    pic = _named(slide, n, o.get("shape"), lambda s: s._element.tag == qn("p:pic"), "picture")
    path, aspect = _image(o, ctx)
    left, top, w, h = pic.left, pic.top, pic.width, pic.height
    nw, nh = (int(h * aspect), h) if w / h > aspect else (w, int(w / aspect))    # whole, inside the old frame
    blip = next(pic._element.iter(qn("a:blip")))
    old = blip.get(qn("r:embed"))
    _part, rid = slide.part.get_or_add_image_part(str(path))
    blip.set(qn("r:embed"), rid)
    for c in list(blip):
        if c.tag == qn("a:extLst"):                            # an SVG twin would still show the old picture
            blip.remove(c)
    pic.crop_left = pic.crop_right = pic.crop_top = pic.crop_bottom = 0
    pic.left, pic.top, pic.width, pic.height = left + (w - nw) // 2, top + (h - nh) // 2, nw, nh
    if old and old in slide.part.rels and not any(old in e.attrib.values() for e in slide._element.iter()):
        slide.part.rels.pop(old)
    return f"picture on slide {n} swapped"


def _add_picture(prs, o, ctx):
    slide, n = _slide(prs, o)
    path, aspect = _image(o, ctx)
    w = Inches(float(o["width_in"])) if o.get("width_in") else None
    h = Inches(float(o["height_in"])) if o.get("height_in") else None
    if not w and not h:
        w = int(min(prs.slide_width * 0.5, prs.slide_height * 0.5 * aspect))
    w, h = w or int(h * aspect), h or int(w / aspect)
    left = Inches(float(o["left_in"])) if o.get("left_in") is not None else (prs.slide_width - w) // 2
    top = Inches(float(o["top_in"])) if o.get("top_in") is not None else (prs.slide_height - h) // 2
    slide.shapes.add_picture(str(path), left, top, w, h)
    return f"picture added to slide {n}"


# ------------------------------------------------------------------------------------------------ slides

def _layouts(prs):
    return [x for m in prs.slide_masters for x in m.slide_layouts]


def _find_layout(prs, name):
    hit = next((x for x in _layouts(prs) if x.name.lower() == str(name).strip().lower()), None)
    if hit is None:
        raise NotDone(f"no layout {str(name)!r}: the deck's layouts are {', '.join(x.name for x in _layouts(prs))}")
    return hit


def _kind(ph) -> str:
    t = ph.get("type", "obj")
    return "title" if t in ("title", "ctrTitle") else "body" if t in ("obj", "body", "subTitle") else t


def _holders(shapes_element):
    return [(el, ph) for el in shapes_element.iterchildren() for ph in el.iter(qn("p:ph"))]


def _place(prs, el, at: int):
    """Put slide `el` (a p:sldId) at number `at`, and in the section of the slide before it."""
    lst = prs.slides._sldIdLst
    lst.remove(el)
    lst.insert(max(0, at - 1), el)
    MG.resection(prs, moved=[el.get("id")])


def _add_slide(prs, o, ctx):
    total = len(prs.slides)
    after = total if o.get("after") is None else int(o["after"])
    if not 0 <= after <= total:
        raise NotDone(f"no slide {after}: the deck has {total}")
    both = lambda x: {"title", "body"} <= {_kind(ph) for _e, ph in _holders(x.shapes._spTree)}   # noqa: E731
    if o.get("layout"):
        layout = _find_layout(prs, o["layout"])
    else:
        near = prs.slides[max(after - 1, 0)].slide_layout if total else None
        layout = near if near is not None and both(near) else next((x for x in _layouts(prs) if both(x)), _layouts(prs)[0])
    slide = prs.slides.add_slide(layout)
    filled = []
    for want, value, top, height in (("title", o.get("title"), 0.05, 0.18), ("body", o.get("body"), 0.27, 0.65)):
        if not value:
            continue
        lines = [re.sub(r"^\s*[-•*]\s+", "", x) for x in _lines(value)]
        shape = next((s for s in slide.placeholders if _kind(s._element.find(".//" + qn("p:ph"))) == want), None)
        if shape is None:
            shape = slide.shapes.add_textbox(prs.slide_width // 20, int(prs.slide_height * top),
                                             prs.slide_width * 9 // 10, int(prs.slide_height * height))
            shape.text_frame.word_wrap = True
        _body_text(shape.text_frame._txBody, lines)
        filled.append(shape._element)
    for shape in list(slide.placeholders):                     # nothing left saying "Click to add text"
        if shape._element not in filled:
            shape._element.getparent().remove(shape._element)
    if o.get("notes"):
        slide.notes_slide.notes_text_frame.text = ctx["notes"](o["notes"])
    _place(prs, prs.slides._sldIdLst[-1], after + 1)
    return f"slide added as number {after + 1}"


def _delete_slide(prs, o, ctx):
    slide, n = _slide(prs, o)
    if len(prs.slides) == 1:
        raise NotDone("it is the only slide of the deck, so it stays")
    gone, el = slide.part, prs.slides._sldIdLst[n - 1]
    rid = el.get(qn("r:id"))
    for other in prs.slides:                                   # links to it go, their words stay
        for key, rel in list(other.part.rels.items()):
            if other.part is gone or rel.is_external or rel.target_part is not gone:
                continue
            for link in [e for e in other._element.iter() if e.get(qn("r:id")) == key]:
                link.getparent().remove(link)
            other.part.rels.pop(key)
    for show in [e for e in prs.part._element.iter(qn("p:sld")) if e.get(qn("r:id")) == rid]:
        show.getparent().remove(show)                          # custom shows
    prs.slides._sldIdLst.remove(el)
    prs.part.rels.pop(rid)
    MG.resection(prs)
    return f"deleted slide {n}"


def _duplicate_slide(prs, o, ctx):
    src, n = _slide(prs, o)
    new = prs.slides.add_slide(src.slide_layout)
    part, pkg = new.part, prs.part.package
    for c in list(new._element):
        new._element.remove(c)
    for k, v in src._element.attrib.items():
        new._element.set(k, v)
    for c in src._element:
        new._element.append(copy.deepcopy(c))
    rels, base = part.rels._rels, part.rels._base_uri
    rels.clear()
    own, copied = [], {}
    for rel in src.part.rels.values():                         # the same ids: the copied XML names them
        if rel.reltype == RT.NOTES_SLIDE:
            continue
        if rel.is_external:
            rels[rel.rId] = _Relationship(base, rel.rId, rel.reltype, RTM.EXTERNAL, rel.target_ref)
        elif rel.reltype in (RT.SLIDE_LAYOUT, RT.SLIDE, RT.IMAGE, RT.MEDIA, RT.VIDEO, RT.AUDIO):
            rels[rel.rId] = _Relationship(base, rel.rId, rel.reltype, RTM.INTERNAL, rel.target_part)
        else:
            own.append(rel)                                    # a chart, SmartArt, ...: the copy gets its own
    for rel in own:
        if rel.reltype == RT.CHART:
            got = part.relate_to(MG._copy_chart(rel.target_part, pkg, lambda root: None), rel.reltype)
        else:
            got = MG._copy_part(rel.target_part, part, rel.reltype, pkg, copied)
        if got != rel.rId:
            MG._fix_rid(part, got, rel.rId)
    if src.has_notes_slide and src.notes_slide.notes_text_frame is not None:
        body = new.notes_slide.notes_text_frame._txBody
        for p in body.findall(qn("a:p")):
            body.remove(p)
        for p in src.notes_slide.notes_text_frame._txBody.findall(qn("a:p")):
            body.append(copy.deepcopy(p))
    _place(prs, prs.slides._sldIdLst[-1], n + 1)
    return f"slide {n} duplicated as slide {n + 1}"


def _move_slide(prs, o, ctx):
    _s, n = _slide(prs, o)
    _t, to = _slide(prs, o, "to")
    _place(prs, prs.slides._sldIdLst[n - 1], to)
    return f"slide {n} moved to place {to}"


def _set_layout(prs, o, ctx):
    slide, n = _slide(prs, o)
    layout = _find_layout(prs, o.get("layout"))
    free = _holders(layout.shapes._spTree)
    pairs = []
    for el, ph in _holders(slide.shapes._spTree):
        fit = [(e, p) for e, p in free if _kind(p) == _kind(ph)]
        hit = next((x for x in fit if x[1].get("idx") == ph.get("idx")), fit[0] if fit else None)
        if hit:
            free.remove(hit)
        pairs.append((el, ph, hit and hit[1]))
    for el, ph, to in pairs:
        if to is None:                                         # no place for it there: it keeps its own
            shape = next(s for s in slide.shapes if s._element is el)
            box = shape.left, shape.top, shape.width, shape.height
            MG._inherit(el, slide)
            if None not in box:
                shape.left, shape.top, shape.width, shape.height = box
            ph.getparent().remove(ph)
            continue
        for k in ("type", "idx"):
            ph.attrib.pop(k, None)
            if to.get(k) is not None:
                ph.set(k, to.get(k))
    next(r for r in slide.part.rels.values() if r.reltype == RT.SLIDE_LAYOUT)._target = layout.part
    return f"slide {n} now uses the layout {layout.name}"


# ------------------------------------------------------------------------------------------------ translate

def _direction(p, rtl: bool, locale: str):
    ppr = p.find(qn("a:pPr"))
    if rtl or (ppr is not None and ppr.get("rtl") == "1"):
        ppr = p.get_or_add_pPr()
        ppr.set("rtl", "1" if rtl else "0")
        sp = next((a for a in p.iterancestors() if a.tag == qn("p:sp")), None)
        ph = None if sp is None else sp.find(".//" + qn("p:ph"))
        centred = ph is not None and ph.get("type") in ("ctrTitle", "subTitle")
        if ppr.get("algn") == ("l" if rtl else "r") or (rtl and ppr.get("algn") is None and not centred):
            ppr.set("algn", "r" if rtl else "l")
    for rpr in p.iter(qn("a:rPr"), qn("a:endParaRPr")):
        rpr.set("lang", locale)


def _translate(prs, o, ctx):
    texts = o.get("texts")
    lang = str(o.get("language") or "").strip().lower()
    lang = _LANGS.get(lang, lang)
    scope = _scope(prs, o)
    found = []
    for _n, s in scope:
        roots = [s._element, *(c._element for c in _charts(s))]
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            roots.append(s.notes_slide.notes_text_frame._txBody)
        found += [p for root in roots for p in root.iter(qn("a:p")) if _plain(p)]
    if not isinstance(texts, dict) or not texts:
        raise NotDone("translate needs `texts` {words as they are: words in the new language}. The deck says: "
                      + " | ".join(dict.fromkeys(_plain(p) for p in found))[:3000])
    want = {str(k).strip(): str(v) for k, v in texts.items()}
    rtl, locale = lang.split("-")[0] in _RTL, _LOCALE.get(lang, lang or "en-US")
    done, left = 0, []
    for p in found:
        old = _plain(p)
        if old not in want:
            if any(ch.isalpha() for ch in old):
                left.append(old)
            continue
        _para_text(p, want[old])
        _direction(p, rtl, locale)
        tbl = next((a for a in p.iterancestors() if a.tag == qn("a:tbl")), None)
        if tbl is not None and tbl.tblPr is not None:
            from engines.forge.rtl_table import is_plan, turn, turned_by_kit
            frame = next(a for a in tbl.iterancestors() if a.tag == qn("p:graphicFrame"))
            name = frame.nvGraphicFramePr.cNvPr
            if is_plan(frame):                                               # its bars lie over the columns where they are
                done += 1
                continue
            if turned_by_kit(name.get("name")) and not rtl:                  # it reads from the left now
                turn(tbl)
                name.set("name", "Table")
            if not turned_by_kit(name.get("name")):
                tbl.tblPr.set("rtl", "1" if rtl else "0")
        done += 1
    if not done:
        raise NotDone("translate: none of the words given are on those slides")
    left = list(dict.fromkeys(left))
    return (f"translated {done} paragraph(s)" + (f"; no translation was given for, so left as they were: "
            f"{' | '.join(x[:60] for x in left[:15])}" + (f" and {len(left) - 15} more" if len(left) > 15 else "")
            if left else ""))


_OPS = {"replace_text": _replace_text, "set_notes": _set_notes, "set_title": _set_title,
        "set_shape_text": _set_shape_text, "format_text": _format_text, "set_table_cell": _set_table_cell,
        "set_chart_data": _set_chart_data, "swap_picture": _swap_picture, "add_picture": _add_picture,
        "add_slide": _add_slide, "delete_slide": _delete_slide, "duplicate_slide": _duplicate_slide,
        "move_slide": _move_slide, "set_layout": _set_layout, "translate": _translate}


def run(source, out, operations: list, image, notes) -> tuple[list, list, int]:
    """Run the steps on `source`, each on the deck as the one before left it, and write `out` (nothing when no step
    ran). Returns (done, errors, the slides the deck has now). image(name) gives the picture file to read or raises NotDone; notes(text) is what may go into notes."""
    prs, save = MG.open_deck(source)
    done, errors, ctx = [], [], {"image": image, "notes": notes}
    for o in operations:
        op = ALIASES.get(o.get("op"), o.get("op"))
        fn = _OPS.get(op)
        if fn is None:
            errors.append(f"unknown op {op!r} ({', '.join(_OPS)})")
            continue
        try:
            done.append(fn(prs, o, ctx))
        except NotDone as e:
            errors.append(str(e))
        except Exception as e:  # noqa: BLE001 - one step that cannot run costs only itself
            errors.append(f"{op} not run: {type(e).__name__}: {str(e)[:150]}")
    if done:
        save(out)
    return done, errors, len(prs.slides)
