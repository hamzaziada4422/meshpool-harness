"""edit_office_file on a PowerPoint deck, one slide at a time, for any deck (B6). Slides, rows and columns count
from 1. Parts nobody changed keep the file's own bytes (engines/forge/merge.open_deck). Text is read from the XML, so
looking at a slide never changes it."""
from __future__ import annotations

import copy
import io
import re
import zipfile
from bisect import bisect_right

from lxml import etree
from pptx.chart.data import BubbleChartData, CategoryChartData, XyChartData
from pptx.dml.color import RGBColor
from pptx.opc.constants import RELATIONSHIP_TARGET_MODE as RTM
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.opc.package import _Relationship
from pptx.oxml.ns import qn
from pptx.text.text import Font, _Paragraph
from pptx.util import Inches, Pt

from engines.forge import merge as MG
from meshpool_harness import rtl as RTL
from meshpool_harness.agent import word_edit
from meshpool_harness.agent.doc_word import picture
from meshpool_harness.figures_match import series_values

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


def _held(shape, p, name: str) -> str | None:
    """What a paragraph's `name` (algn, rtl) is: its own, or what it takes from its shape, the layout and the master."""
    ppr, at = p.find(qn("a:pPr")), shape
    if ppr is not None and ppr.get(name) is not None:
        return ppr.get(name)
    level = "a:lvl%dpPr" % (int(ppr.get("lvl") or 0) + 1 if ppr is not None else 1)
    while at is not None:
        st = at._element.find(f".//{qn('a:lstStyle')}/{qn(level)}")
        if st is not None and st.get(name) is not None:
            return st.get(name)
        at = getattr(at, "_base_placeholder", None)
    ph = shape._element.find(".//" + qn("p:ph"))
    if ph is None:
        return None
    styles = "p:titleStyle" if _kind(ph) == "title" else "p:bodyStyle"
    st = shape.part.slide_layout.slide_master._element.find(f"{qn('p:txStyles')}/{qn(styles)}/{qn(level)}")
    return None if st is None else st.get(name)


# Read from the right, a sign at the start of a line or behind Latin letters is drawn on the other side ("5%-", "+AA"). Arabic words with
# one keep their direction. Behind a figure ("... 100+") it is the other way round: in their own direction it would stand far from it.
_SIGNED = re.compile(r"^[(\[]*[-+\u2212\u2013\u00b1]+[0-9A-Za-z.,]|[A-Za-z][-+\u2212*#]+(?![-+*#0-9A-Za-z\u0600-\u06ff])")


def _from_right(shape, rest: bool = False) -> None:
    """New Arabic or Hebrew words read from the right, and stand there unless they are centred: a slide added to an Arabic
    deck had its bullets at the left and the percent sign before the first word. rest: so are the other words of the slide, and a line
    of figures or a name ("EBITDA 2027", "-5%") stands at the right with them, in its own direction; an English sentence does not."""
    for p in shape.text_frame._txBody.findall(qn("a:p")):
        t = _plain(p)
        if not t or not (RTL.is_rtl(t) or rest and (len(t.split()) <= 3 or not any(ch.isalpha() for ch in t))) or _held(shape, p, "rtl") == "1":
            continue
        centred = _held(shape, p, "algn") in ("ctr", "just", "dist")
        if RTL.has_rtl(t) and not _SIGNED.search(t):
            _direction(p, True, "", centred)
        elif not centred:
            p.get_or_add_pPr().set("algn", "r")


def _new_words(shape, lines: list) -> None:
    """New words in a shape that is there: from the right only when the old ones were not, else it stays as it was set."""
    was = RTL.has_rtl(_plain(shape.text_frame._txBody))
    _body_text(shape.text_frame._txBody, lines)
    if not was:
        _from_right(shape, RTL.is_rtl(" ".join(lines)))


def _replace_text(prs, o, ctx):
    paras = [_Paragraph(p, s) for _n, s in _scope(prs, o)
             for root in [s._element, *(c._element for c in _charts(s))] for p in root.iter(qn("a:p"))]
    cut = None if o.get("whole_word") in word_edit.FALSE else []
    links: list[str] = []
    n = word_edit.replace(paras, o.get("find", ""), o.get("replace", ""), cut, links)
    if not n:
        raise NotDone(word_edit.in_longer("replace_text", str(o.get("find", "")), cut) if cut
                      else f"text not found: {str(o.get('find', ''))[:40]!r}")
    return f"replace_text {str(o.get('find', ''))[:30]!r}: {n} place(s){word_edit.left_alone(cut)}{''.join(f'; {x}' for x in dict.fromkeys(links))}"


def _set_notes(prs, o, ctx):
    slide, n = _slide(prs, o)
    text = ctx["notes"](o.get("text", ""))
    if not text:                                              # never "notes set" over notes wiped to nothing
        why = "the text held only [QA] check lines" if str(o.get("text") or "").strip() else "no text was given"
        raise NotDone(f"notes not set on slide {n}: {why}; its notes are unchanged")
    frame = slide.notes_slide.notes_text_frame
    old = " ".join(frame.text.split())
    frame.text = text
    return f"notes set on slide {n}" + (f" (they said \"{old[:200]}{'...' * (len(old) > 200)}\" before)" if old and old not in " ".join(text.split()) else "")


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
    _new_words(title, _lines(o.get("text")))
    return f"title of slide {n} set"


def _set_shape_text(prs, o, ctx):
    slide, n = _slide(prs, o)
    shape = _named(slide, n, o.get("shape"), lambda s: s.has_text_frame)
    if o.get("text") is None:
        raise NotDone("set_shape_text needs `text`")
    _new_words(shape, _lines(o.get("text")))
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
    _body_text(table.cell(r - 1, c - 1).text_frame._txBody, _lines(o.get("text", o.get("value"))))
    return f"row {r}, column {c} of the table on slide {n} set"


# ------------------------------------------------------------------------------------------------ charts, pictures

def _free_axis(chart, series: dict):
    """An axis whose ends were set for the old figures would cut off the new ones: it is left to the program again."""
    axes = [a for a in chart._chartSpace.iter(qn("c:valAx")) if a.find(qn("c:scaling")) is not None]
    if len(axes) != 1:                                     # a scatter chart, or a second axis: which figures are whose?
        return
    scaling = axes[0].find(qn("c:scaling"))
    ends = {k: scaling.find(qn(f"c:{k}")) for k in ("min", "max")}
    low, high = (None if e is None else float(e.get("val")) for e in ends.values())
    rows = [[float(v) for v in row if v is not None] for row in zip(*series.values())]
    grouping = next((g.get("val") for g in chart._chartSpace.iter(qn("c:grouping"))), "")
    if grouping == "percentStacked":
        return
    if grouping == "stacked":
        rows = [[sum(v for v in row if v < 0), sum(v for v in row if v > 0)] for row in rows]
    flat = [v for row in rows for v in row]
    if flat and (low is not None and min(flat) < low or high is not None and max(flat) > high):
        for e in [*ends.values(), axes[0].find(qn("c:majorUnit"))]:
            if e is not None:
                e.getparent().remove(e)
        if min(flat) >= 0 and next(chart._chartSpace.iter(qn("c:barChart")), None) is not None:
            chart.value_axis.minimum_scale = 0             # columns and bars start at zero


def _figures(s, xy: bool):
    """A series as set_chart_data takes it: its values, or its points. None: they can't all be read."""
    if not xy:
        return series_values(s)
    try:
        cols = [{int(p.get("idx")): float(p.findtext(qn("c:v"))) for v in s._element.findall(qn(f"c:{tag}")) for p in v.iter(qn("c:pt"))}
                for tag in ("xVal", "yVal", "bubbleSize")]
    except (TypeError, ValueError):
        return None
    cols = cols if cols[2] else cols[:2]
    return [[c[i] for c in cols] for i in sorted(cols[0])] if cols[0] and all(c.keys() == cols[0].keys() for c in cols) else None


def _old_total(s, now: list, new: dict, was: dict) -> bool:
    """Whether a series that stays was the sum of the others, as over a stack, and is not that any more. was: {series: its values}."""
    def total(rows):
        return [sum(v or 0 for v in col) for col in zip(*rows)]

    def same(a, b):
        return len(a) == len(b) and all(abs((x or 0) - y) <= 1e-6 * max(1, abs(y)) for x, y in zip(a, b))
    first, mine = now[0]._element.getparent(), was[s._element]
    for group in ([x for x in now if x is not s], [x for x in now if x is not s and x._element.getparent() is first]):
        if len(group) > 1 and any(mine) and same(mine, total([was[x._element] for x in group])):
            return not same(mine, total([new.get(x.name, was[x._element]) for x in group if new.get(x.name, 0) is not None]))
    return False


_NUMBER = re.compile(r"\d+(?:[.,\u066b\u066c]\d+)*")


def _written(text: str) -> list:
    """The numbers in a text: [(as written, value, decimals)]."""
    out = []
    for m in _NUMBER.findall(text):
        plain = re.sub(r"[,\u066c](?=\d{3}(?!\d))", "", m).replace("\u066b", ".").replace(",", ".")
        if plain.count(".") < 2:
            out.append((m, float(plain), len(plain.partition(".")[2])))
    return out


def _is(value: float, shown: float, places: int) -> bool:
    """Whether a figure is this value, rounded to its decimals, whatever the sign."""
    return abs(abs(value) - shown) <= 0.500001 * 10 ** -places


_UNIT = re.compile(r"[-\u2212(]?\s?(?:[$\u20ac\u00a3\u00a5]|[A-Z]{3}\s)?\s?([0-9][0-9.,]*)\s?(?:%|[^\W\d_]{1,3})?\)?")      # GBP 5.1m, (4.2), 9%


def _new_label(text: str, old, new):
    """What a label written by hand says for its point's new figure: "" where the plain figure does, the same words with the new
    number ("EUR 5.1m"), or None: the label does not show the figure of its point ("COVID-19", "+4.1", "10 (62%)")."""
    if old is None or "+" in text or (old < 0) != bool(re.search("[-\u2212(]", text)):
        return None
    if [_is(old, x, k) for _m, x, k in _written(text)] == [True] and not re.search(r"[^\W\d]|[%$\u20ac\u00a3\u00a5]", text):
        return ""
    unit = _UNIT.fullmatch(text.strip())
    if unit is None or new is None or (new < 0) != (old < 0):
        return None
    [(was, shown, places)] = _written(unit.group(1)) or [("", 0, 0)]
    by = next((k for k in ((100, 1) if "%" in text else (1,)) if was and _is(old * k, shown, places)), 0)
    if not by:
        return None
    figure = f"{abs(new) * by:{',' if re.search(r',[0-9]{3}(?![0-9])', was) else ''}.{places}f}"
    return text.replace(was, figure.replace(".", ",") if places and "." not in was else figure)


def _labels_in_words(pairs: list, n: int) -> str:
    """The labels somebody wrote as words over their point's old figure show the new one from now on; others stay, and the answer
    names them. Over the bars of a bridge, which stand on one that nobody sees, the step is not done. pairs: [(series, new values)]."""
    hidden = any(s._element.find(f"{qn('c:spPr')}/{qn('a:noFill')}") is not None for s, _new in pairs)
    found, stay = [], []
    for s, new in pairs:
        old, new = series_values(s), [v[1] if isinstance(v, list) else v for v in new or []]
        if new and old != new and any(re.search(r"\d", v.text or "") for e in s._element.iter() if etree.QName(e).localname == "dlblRangeCache"
                                      for v in e.iter()):
            raise NotDone(f"the labels of {s.name} on slide {n} are read from cells and would keep the old figures: {_AGAIN}")
        for lab in s._element.iter(qn("c:dLbl")):
            tx = lab.find(qn("c:tx"))
            text = "" if tx is None else _plain(tx) or "".join(v.text or "" for v in tx.iter(qn("c:v")))
            if not re.search(r"\d", text):
                continue
            at = int(lab.find(qn("c:idx")).get("val"))
            was, now = (v[at] if at < len(v) else None for v in (old, new))
            says = _new_label(text, was, now)
            if hidden and says is None:
                raise NotDone(f"the labels of the chart on slide {n} are written as words ({text!r}) and would keep the old figures: {_AGAIN}")
            if says is None and new and old != new:
                stay.append(text)
            elif says is not None and was != now:
                found.append((lab, tx, text, says))
    for lab, tx, _text, says in found:
        if says:
            first, *more = tx.iter(qn("a:t"), qn("c:v"))
            first.text = says
            for e in more:
                e.text = ""
            continue
        rpr, show = next(tx.iter(qn("a:rPr")), None), lab.find(qn("c:showVal"))
        fmt = lab.getparent().find(qn("c:numFmt")) if lab.find(qn("c:numFmt")) is None else None
        if rpr is not None and lab.find(qn("c:txPr")) is None:       # the words had a look: the figure has it too
            lab.get_or_add_txPr()
            old = next(lab.find(qn("c:txPr")).iter(qn("a:defRPr")))
            new = copy.deepcopy(rpr)
            new.tag = qn("a:defRPr")
            old.getparent().replace(old, new)
        if fmt is not None:
            tx.addnext(copy.deepcopy(fmt))
        lab.remove(tx)
        if show is not None:
            show.set("val", "1")
    out = f"; labels that were words show the new figure now: {', '.join(x[2] for x in found)}"[:300] if found else ""
    return out + (f"; labels left as they are, see whether they still fit: {', '.join(stay)}"[:300] if stay else "")


_AGAIN = "run the script that made this page again with the new figures, or make the page anew"


def _describe(frame, slide, gone: list, cats: list, rows: list) -> str:
    """The text for people who can't see the chart: a sentence with a figure the chart no longer has gives way to the new
    figures, the others stay, a heading that stands on the slide too. Without one (gone: those figures) the text stays as it is."""
    about = frame._element.nvGraphicFramePr.cNvPr
    said = re.split(r"(?<=\.)\s+", (about.get("descr") or "").strip())
    shown = [_plain(p).strip() for p in slide._element.iter(qn("a:p"))]

    def old(sentence):                                     # as exact as it is written: "14 shops" is not 13.6
        return sentence.rstrip(".") not in shown and (
            any(_is(v, x, k) and (abs(abs(v) - x) < 1e-9 or len(m.strip("0.,")) > 2) for m, x, k in _written(sentence) for v in gone)
            or any("e+" in f"{v:g}" and f"{round(v, 2):g}" in sentence for v in gone))        # as the slides kit writes a million
    keep = [x for x in said if not old(x)]
    if len(keep) == len(said):
        return ""
    chart = frame.chart
    head = " ".join(keep) or (chart.chart_title.text_frame.text if chart.has_title and chart.chart_title.has_text_frame else "") or "Chart"
    say = lambda v: "; ".join(f"{x:.10g}" for x in v) if isinstance(v, list) else f"{float(v):.10g}"             # noqa: E731
    text = f"{head.rstrip('.')}. " + "; ".join(f"{name}: " + ", ".join(
        f"{c} {say(v)}".strip() for c, v in zip(cats or [""] * len(vs), vs) if v is not None) for name, _own, vs in rows)
    about.set("descr", text if len(text) <= 900 else text[:900].rpartition(",")[0])
    return "; the description for people who can't see the chart has the new figures"


def _number_categories(chart):
    """The cache of a category axis that holds dates or numbers, with their format; None for words."""
    cat = next(chart._chartSpace.iter(qn("c:cat")), None)
    return next((e for e in cat.iter(qn("c:numCache"), qn("c:numLit"))), None) if cat is not None else None


def _category_names(chart, raw: list) -> list:
    """The categories as a person reads them: a date for 46023.0, 2024 for 2024.0."""
    from openpyxl.styles.numbers import is_date_format
    from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel
    cache = _number_categories(chart)
    if cache is None:
        return raw
    code = cache.findtext(qn("c:formatCode")) or "General"
    epoch = CALENDAR_MAC_1904 if chart._chartSpace.date_1904 else CALENDAR_WINDOWS_1900
    try:
        return [str(from_excel(float(c), epoch)).removesuffix(" 00:00:00") if is_date_format(code) else f"{float(c):.10g}" for c in raw]
    except (ValueError, OverflowError):
        return raw


def _same_categories(chart, data, raw: list) -> None:
    """The chart's own categories again: dates and numbers stay that, in their format, and groups keep their parts."""
    cache, levels = _number_categories(chart), chart.plots[0].categories.levels
    data.categories = raw
    if cache is not None:
        try:
            values = [float(c) for c in raw]
        except ValueError:
            return
        data.categories = [int(v) if v.is_integer() else v for v in values]
        data.categories.number_format = cache.findtext(qn("c:formatCode")) or "General"
    elif len(levels) > 1:
        rows = [sorted((p.idx, p.v.text or "") for p in x._element.iter(qn("c:pt"))) for x in reversed(levels)]
        starts = [[i for i, _label in row] for row in rows]
        data.categories, made = [], {}
        for leaf in starts[-1]:
            node, path = data.categories, ()
            for row, at in zip(rows, starts):              # from the group down to the part
                path += (max(0, bisect_right(at, leaf) - 1),)
                if path not in made:
                    made[path] = (node.add_sub_category if len(path) > 1 else node.add_category)(row[path[-1]][1])
                node = made[path]


def _set_chart_data(prs, o, ctx):
    slide, n = _slide(prs, o)
    frame = _named(slide, n, o.get("shape"), lambda s: s.has_chart, "chart")
    chart = frame.chart
    series = o.get("series")
    if not isinstance(series, dict) or not any(series.values()) or not all(v is None or isinstance(v, list) for v in series.values()):
        raise NotDone('set_chart_data needs `series` like {"name": [figures]}')
    fmt = next((e.text for e in chart._chartSpace.iter(qn("c:formatCode")) if e.text), "General")
    kind = chart.chart_type.name
    xy = kind.startswith(("XY", "BUBBLE"))
    raw = [] if xy else [str(c) for c in chart.plots[0].categories]
    had = [] if xy else _category_names(chart, raw)
    cats = [] if xy else o.get("categories") or had
    kept = [str(c) for c in cats] in (raw, had)
    cats = had if kept else cats
    series = {str(k): v if xy or v is None else [None if x is None else float(x) for x in v] for k, v in series.items()}
    if not xy and any(v is not None and len(v) != len(cats) for v in series.values()):
        raise NotDone(f"each series needs {len(cats)} figures, one per category")
    now = every = list(chart.series)
    names, was = [s.name for s in now], {} if xy else {s._element: series_values(s) for s in now}
    left, fresh = [s for s in now if s.name not in series], [k for k in series if k not in names]
    free = [i for i, s in enumerate(now) if series.get(s.name) is None]
    given = [k for k in fresh if series[k] is not None]
    place = dict(zip(free, given)) if not left or len(free) == len(given) else {}      # a new name in the place of one that goes: its look
    stay, said, rows = ", ".join(s.name or "one without a name" for s in left), "", []
    pairs: list = []                                       # each series of the chart and its new figures (None: it goes)
    if len(left) == len(now) <= len(fresh):                # none of the old names: other series in their place, as they come
        said, now = f", in place of {stay}" if stay else "", []
    else:
        left = [] if place else left
        ask = f"the chart on slide {n} also has {stay}: give the figures of every series, or null for one to take out"
        if any(names.count(k) > 1 for k in series):
            raise NotDone(f"two series of the chart on slide {n} have the same name")
        if left and fresh:
            raise NotDone(f"{', '.join(fresh)} is new, and {ask}")
        if left and [str(c) for c in cats] != had:
            raise NotDone(f"the categories change, and {ask}")
        for i, s in enumerate(now):
            values = series[place[i]] if i in place else series.get(s.name, _figures(s, xy))
            if s in left and (values is None or not xy and len(values) != len(cats)):
                raise NotDone(f"the figures of {s.name} can't be read, and {ask}")
            if s in left and not xy and _old_total(s, now, series, was):
                raise NotDone(f"{s.name} on slide {n} is the sum of the others: give its new figures too")
            own = next((e.text for tag in ("c:val", "c:yVal") for v in s._element.findall(qn(tag)) for e in v.iter(qn("c:formatCode")) if e.text), fmt)
            rows += [] if values is None else [(place.get(i, s.name), own, values)]
            pairs.append((s, values))
        said = f"; as before: {stay} (null takes a series out)" if left else ""
        said += "".join(f"; {k} in place of {now[i].name or 'one without a name'}" for i, k in place.items())
        now = [s for i, s in enumerate(now) if i not in place]
    rows += [(k, fmt, series[k]) for k in given if not pairs or k not in place.values()]
    pairs = pairs or [(s, row[2]) for s, row in zip(every, rows)]
    data = (BubbleChartData if kind.startswith("BUBBLE") else XyChartData if xy else CategoryChartData)(number_format=fmt)
    if kept and not xy:
        _same_categories(chart, data, raw)
    elif not xy:
        data.categories = cats
    for name, own, values in rows:
        if not xy:
            data.add_series(name, values, own)
            continue
        one = data.add_series(name, number_format=own)
        for p in values:
            one.add_data_point(*(float(x) for x in p))
    said += _labels_in_words(pairs, n)
    flat = lambda rows: [x for v in rows or [] for x in (v if isinstance(v, list) else [v])]                       # noqa: E731
    same = [s.name for s in every] == [name for name, *_ in rows] and had == [str(c) for c in cats]
    gone = [v for s, new in pairs for was in [flat(_figures(s, xy) or series_values(s))] for v, w in zip(was, flat(new) if same else [None] * len(was))
            if v is not None and v != w]
    for s in now:                                          # out by name: replace_data takes the last ones away
        if series.get(s.name, 0) is None:
            s._element.getparent().remove(s._element)
    chart.replace_data(data)
    _free_axis(chart, {i: values for i, (_name, _own, values) in enumerate(rows)})
    return f"chart on slide {n} given its new figures{said}{_describe(frame, slide, gone, cats, rows)}"


def _image(o, ctx):
    path = ctx["image"](str(o.get("image") or o.get("path") or ""))      # raises NotDone outside the project
    data, w, h, _dpi = picture(path)
    return data, w / h


def _swap_picture(prs, o, ctx):
    slide, n = _slide(prs, o)
    pic = _named(slide, n, o.get("shape"), lambda s: s._element.tag == qn("p:pic"), "picture")
    path, aspect = _image(o, ctx)
    left, top, w, h = pic.left, pic.top, pic.width, pic.height
    nw, nh = (int(h * aspect), h) if w / h > aspect else (w, int(w / aspect))    # whole, inside the old frame
    blip = next(pic._element.iter(qn("a:blip")))
    old = blip.get(qn("r:embed"))
    _part, rid = slide.part.get_or_add_image_part(path)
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
    slide.shapes.add_picture(path, left, top, w, h)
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


def _new_slide(prs, layout):
    """A new last slide under a part name of its own. python-pptx names it by how many slides there are: after one
    was deleted that is the name of another, and the file held two parts of one name."""
    slide, pkg = prs.slides.add_slide(layout), prs.part.package
    if [p.partname for p in pkg.iter_parts()].count(slide.part.partname) > 1:
        slide.part.partname = pkg.next_partname("/ppt/slides/slide%d.xml")
    return slide


def _page_layout(prs, after: int):
    """The layout of an ordinary page after slide `after`: that slide's own when it holds a title and a body, else the
    first that does, else that of the closest slide with a title (its body becomes a text box). Never a cover or a
    divider while there is another: a subtitle is no body."""
    def holds(x):
        return {"title" if ph.get("type") == "title" else "body" for _e, ph in _holders(x.shapes._spTree)
                if ph.get("type", "obj") in ("title", "obj", "body")}
    pages = [x for x in _layouts(prs) if x._element.get("type") not in ("title", "secHead") and "title" in holds(x)]
    slides = list(prs.slides)
    near = [s.slide_layout for s in slides[:after][::-1] + slides[after:]]
    full = [x for x in pages if {"title", "body"} <= holds(x)]
    if near and near[0] in full:
        return near[0]
    return next(iter(full + [x for x in near if x in pages] + pages + _layouts(prs)))


def _add_slide(prs, o, ctx):
    total = len(prs.slides)
    after = total if o.get("after") is None else int(o["after"])
    if not 0 <= after <= total:
        raise NotDone(f"no slide {after}: the deck has {total}")
    layout = _find_layout(prs, o["layout"]) if o.get("layout") else _page_layout(prs, after)
    slide = _new_slide(prs, layout)
    filled, said = [], " ".join(_lines(o.get("title")) + _lines(o.get("body")))
    if not any(ch.isalpha() for ch in said):                   # figures alone: as the rest of the deck
        said = " ".join(_plain(x._element) for x in prs.slides)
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
        _from_right(shape, RTL.is_rtl(said))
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
    new = _new_slide(prs, src.slide_layout)
    part, pkg = new.part, prs.part.package
    for c in list(new._element):
        new._element.remove(c)
    for k, v in src._element.attrib.items():
        new._element.set(k, v)
    for c in src._element:
        new._element.append(copy.deepcopy(c))
    for name in ("shapes", "placeholders", "background"):      # python-pptx keeps the ones it had: the next step of the same
        new.__dict__.pop(name, None)                           # call wrote into those, said "set", and the copy kept its old words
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

def _direction(p, rtl: bool, locale: str, centred: bool | None = None):
    ppr = p.find(qn("a:pPr"))
    if rtl or (ppr is not None and ppr.get("rtl") == "1"):
        ppr = p.get_or_add_pPr()
        ppr.set("rtl", "1" if rtl else "0")
        if centred is None:
            sp = next((a for a in p.iterancestors() if a.tag == qn("p:sp")), None)
            ph = None if sp is None else sp.find(".//" + qn("p:ph"))
            centred = ph is not None and ph.get("type") in ("ctrTitle", "subTitle")
        if ppr.get("algn") == ("l" if rtl else "r") or (rtl and ppr.get("algn") is None and not centred):
            ppr.set("algn", "r" if rtl else "l")
    for rpr in p.iter(qn("a:rPr"), qn("a:endParaRPr")) if locale else ():
        rpr.set("lang", locale)


def _chart_words(chart) -> list:
    """The c:v elements of a chart's categories, series names and labels: words, never figures."""
    figures = tuple(qn(f"c:{k}") for k in ("numCache", "numLit", "numRef"))
    return [v for v in chart._element.iter(qn("c:v")) if (v.text or "").strip()
            and not any(a.tag in figures for a in v.iterancestors())]


def _twice(tables: list, want: dict) -> set:
    """The words of `want` to leave as they are, so that no table gets two columns of one name: Excel calls such a
    workbook damaged."""
    kept: set = set()
    while True:
        for names in tables:
            now = [(x if x in kept else want.get(x, x)).strip().casefold() for x in names]
            hit = [x for x, n in zip(names, now) if x in want and x not in kept and n != x.casefold() and now.count(n) > 1]
            if hit:
                kept.add(hit[-1])
                break
        else:
            return kept


def _translate_chart(chart, want: dict, twice: set) -> int:
    """The words of `want` changed in one chart and in the workbook behind it, where PowerPoint reads them again when
    the data is opened. Returns how many. Figures and formats stay; a word the workbook keeps (a link to a file
    elsewhere, a formula) is not changed in the chart either. twice: gets the words left because another column of the
    data has that name."""
    hits = [v for v in _chart_words(chart) if v.text.strip() in want]
    if hits and chart._element.find(qn("c:externalData")) is not None:
        found: set = set()
        try:
            book = chart.chart_workbook.xlsx_part
            book.blob, found = _translate_book(book.blob, want, twice)
        except (KeyError, ValueError, AttributeError, zipfile.BadZipFile, etree.XMLSyntaxError):
            pass
        hits = [v for v in hits if v.text.strip() in found or v.getparent().tag != qn("c:pt")]
    for v in hits:
        v.text = want[v.text.strip()]
    return len(hits)


def _translate_book(blob: bytes, want: dict, twice: set) -> tuple[bytes, set]:
    """(the .xlsx with the texts of `want` changed where a whole cell holds one, and the heads of its tables with them;
    the texts that were there)."""
    found: set = set()
    ns, out = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}", io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(blob)) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        tables = [[c.get("name", "").strip() for c in etree.fromstring(old.read(n)).iter(f"{ns}tableColumn")]
                  for n in old.namelist() if re.fullmatch(r"xl/tables/[^/]+\.xml", n)]
        same = _twice(tables, want)
        twice |= same
        want = {k: v for k, v in want.items() if k not in same}
        for info in old.infolist():
            data = old.read(info)
            if re.fullmatch(r"xl/(?:sharedStrings|worksheets/[^/]+|tables/[^/]+)\.xml", info.filename):
                root, changed = etree.fromstring(data), False
                for cell in root.iter(f"{ns}si", f"{ns}is"):
                    parts = [t for t in cell.iter(f"{ns}t") if t.getparent().tag != f"{ns}rPh"]
                    text = "".join(t.text or "" for t in parts).strip()
                    if text in want:
                        for i, t in enumerate(parts):
                            t.text = "" if i else want[text]
                        changed = True
                        found.add(text)
                for col in root.iter(f"{ns}tableColumn"):
                    if col.get("name", "").strip() in want:
                        col.set("name", want[col.get("name").strip()])
                        changed = True
                if changed:
                    data = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            new.writestr(info, data)
    return out.getvalue(), found


def _fixed_words(slide) -> list:
    """The words of SmartArt and of the newer chart kinds (waterfall, funnel), which no step here can change."""
    out = []
    for rel in slide.part.rels.values():
        if not rel.is_external and rel.reltype.rsplit("/", 1)[-1] in ("diagramData", "chartEx"):
            root = etree.fromstring(rel.target_part.blob)
            out += [_plain(p) for p in root.iter(qn("a:p"))]
            out += [(e.text or "").strip() for e in root.iter() if isinstance(e.tag, str)
                    and e.tag.endswith(("/chartex}pt", "/chartex}v")) and not e.getparent().tag.endswith("}numDim")
                    and not any(a.tag.endswith("}numDim") for a in e.iterancestors())]
    return [x for x in out if x]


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
    charts = [c for _n, s in scope for c in _charts(s)]
    in_charts = lambda: [v.text.strip() for c in charts for v in _chart_words(c)]           # noqa: E731
    if not isinstance(texts, dict) or not texts:
        raise NotDone("translate needs `texts` {words as they are: words in the new language}. The deck says: "
                      + " | ".join(dict.fromkeys([_plain(p) for p in found] + in_charts()))[:3000])
    want = {str(k).strip(): str(v) for k, v in texts.items()}
    rtl, locale = lang.split("-")[0] in _RTL, _LOCALE.get(lang, lang or "en-US")
    done, left = 0, []
    # a figure is left without a word, but not one in Arabic digits in a deck that now reads from the left
    names = lambda x: any(ch.isalpha() or (not rtl and ch.isdecimal() and not ch.isascii()) for ch in x)   # noqa: E731
    for p in found:
        old = _plain(p)
        if old not in want:
            if names(old):
                left.append(old)
            continue
        _para_text(p, want[old])
        _direction(p, rtl, locale)
        tbl = next((a for a in p.iterancestors() if a.tag == qn("a:tbl")), None)
        if tbl is not None and tbl.tblPr is not None:
            tbl.tblPr.set("rtl", "1" if rtl else "0")
        done += 1
    twice: set = set()
    in_chart = sum(_translate_chart(c, want, twice) for c in charts)
    left += [x for x in in_charts() if names(x) and x not in want.values()]
    fixed = [x for _n, s in scope for x in _fixed_words(s) if names(x)]
    stuck = list(dict.fromkeys([x for x in left if x in want and x not in twice] + fixed))
    twice = [x for x in dict.fromkeys(left) if x in twice]
    left = [x for x in left if x not in want]
    if not (done or in_chart or twice):
        raise NotDone("translate: none of the words given are on those slides")
    left = list(dict.fromkeys(left))
    some = lambda xs: " | ".join(x[:60] for x in xs[:15]) + (f" and {len(xs) - 15} more" if len(xs) > 15 else "")   # noqa: E731
    return (f"translated {done} paragraph(s)" + (f" and {in_chart} word(s) in charts" if in_chart else "")
            + (f"; no translation was given for, so left as they were: {some(left)}" if left else "")
            + (f"; in a diagram or chart whose words can't be changed here, so left as they were: {some(stuck)}" if stuck else "")
            + (f"; another column of the chart's data would have the same name, so left as they were (give another "
               f"word): {some(twice)}" if twice else ""))


_OPS = {"replace_text": _replace_text, "set_notes": _set_notes, "set_title": _set_title,
        "set_shape_text": _set_shape_text, "format_text": _format_text, "set_table_cell": _set_table_cell,
        "set_chart_data": _set_chart_data, "swap_picture": _swap_picture, "add_picture": _add_picture,
        "add_slide": _add_slide, "delete_slide": _delete_slide, "duplicate_slide": _duplicate_slide,
        "move_slide": _move_slide, "set_layout": _set_layout, "translate": _translate}


# what puts slides in, takes them out or moves them, also under a name nobody knows: remove_slide, reorder_slides. Not add_slide_number
_MOVES = re.compile(r"(?:add|append|insert|delete|remove|drop|move|copy|duplicate|reorder|swap)_(?:[a-z]+_)*slides?(?:_(?:at|before|after|to|from)(?:_.*)?)?", re.I)


def _numbers(v) -> list[int]:
    """The slides a field names: 3, "3", [2, 3], "2, 3"; nothing for a word."""
    return [int(x) for x in re.findall(r"\d+", str(v))] if re.fullmatch(r"[\d\s,\[\]'\"-]+", str(v)) else []


def _unsure_from(prs, o: dict, op) -> int:
    """The first slide whose number isn't what the next steps count on, now that this step (one of _MOVES) was not run."""
    total = len(prs.slides)

    def at(v, last: bool = False) -> int:                     # a number, or a title
        if last and str(v).strip().lower() in ("end", "last"):
            return total
        named = [i for i, s in enumerate(prs.slides, 1) if (t := _title_of(s)) is not None and _plain(t._element).casefold() == str(v).strip().casefold()]
        n = min(_numbers(v) or named, default=0)
        return n if n <= total else total if last else 0       # a slide that isn't there: any other may have been meant
    if op.lower().startswith(("add_", "append_", "insert_")):
        ends, after = ("end", "last", str(total + 1)), str(o.get("after") if o.get("after") is not None else "").strip().lower()
        if after:
            return total + 1 if after in ends[:2] else 1 if after == "0" else at(after) + 1 if at(after) else 1
        where = next((o[k] for k in ("before", "at", "position", "index", "slide", "slides", "to") if o.get(k) is not None), None)
        if where is not None:
            return total + 1 if str(where).strip().lower() in ends else max(1, at(where))
        # no place: behind the last slide; a step nobody knows may give it in a field nobody knows
        return total + 1 if op == "add_slide" or not set(o) - {"op", "title", "subtitle", "body", "text", "bullets", "content", "layout", "notes", "image", "after"} else 1
    n = at(o["slide"] if o.get("slide") is not None else o.get("slides") or "")
    if op == "move_slide" and o.get("to") is not None:
        n = min(n, at(o["to"], last=True))
    return n + 1 if n and op == "duplicate_slide" else max(1, n)


def _counts_on(o: dict, op) -> int:
    """The highest slide number a step names, 0 when it goes by words or to the end."""
    if op == "add_slide":
        return max(_numbers(o.get("after")), default=0)
    every = [n for k in ("slide", "slides", "to") if o.get(k) is not None for n in map(int, re.findall(r"\d+", str(o[k])))]      # as _scope reads them: "slides 2 and 3"
    return max(every, default=0 if op in ("replace_text", "translate") else 1)


def run(source, out, operations: list, image, notes, gone: dict | None = None) -> tuple[list, list, int]:
    """Run the steps on `source`, each on the deck as the one before left it, and write `out` (nothing when no step
    ran). Returns (done, errors, the slides the deck has now). image(name) gives the picture file to read or raises NotDone; notes(text) is what may go into notes.
    gone: {a place in `operations`: the steps that were turned away right before it}"""
    prs, save = MG.open_deck(source)
    done, errors, ctx = [], [], {"image": image, "notes": notes}
    unsure = 1 << 30                                          # from this slide on, the numbers are not what the next steps count on

    def missed(o):
        nonlocal unsure
        op = str(o.get("op") or "").strip()
        if _MOVES.fullmatch(op):
            unsure = min(unsure, _unsure_from(prs, o, op))
    for i, o in enumerate(operations):
        for x in (gone or {}).get(i, ()):
            missed(x)
        op, ran = ALIASES.get(o.get("op"), o.get("op")), len(done)
        fn = _OPS.get(op)
        if fn is None:
            errors.append(f"unknown op {op!r} ({', '.join(_OPS)})")
            missed(o)
            continue
        try:
            if _counts_on(o, op) >= unsure:
                raise NotDone(f"{op} not run (slide {_counts_on(o, op)}), as a step before it that adds, removes or moves slides was not: the numbers of the slides are "
                              "not what this step counts on")
            done.append(fn(prs, o, ctx))
        except NotDone as e:
            errors.append(str(e))
        except Exception as e:  # noqa: BLE001 - one step that cannot run costs only itself
            errors.append(f"{op} not run: {type(e).__name__}: {str(e)[:150]}")
        if len(done) == ran:
            missed(o)
    if done:
        save(out)
    return done, errors, len(prs.slides)
