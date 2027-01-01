"""A new slide for a deck that came from a PDF, made by code from content the model gives in one call.

    items = read(new)                                # [Item]; raises Unclear with what to send instead
    got = put("deck.pptx", items)                    # in place; raises Unclear when the words don't fit
    write_pdf("deck.pdf", draw("deck.pptx", folder), got, "deck (updated).pdf")

Such a deck has no layouts and no placeholders: every page is loose shapes, one text box to a line. So the look is read
from the pages themselves (_look): what stands in the same place on most of them is the ground, logo, footer and page number;
the title's usual place, font and colour; the font of the text; the colours of the charts. The new slide is a copy of the
closest ordinary slide with its content taken out, and a title, text, a native chart or table put in (engines/forge/edits.py).
The page numbers after it go up. The PDF is the person's own one with the page put in, so its other pages are the same."""
from __future__ import annotations

import copy
import hashlib
import json
import re
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field, replace
from pathlib import Path

from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn

K = 12700                                             # EMU in a point
MARK = "added:"                                       # p:cSld name of a slide made here: added:<content>:<title>:<what stands under the title>
PAGE = "page:"                                        # p:cSld name of a slide that is a page of the PDF: page:<what stands on it>
UNSEEN = "-"                                          # in place of its words in the last PDF: the slide was hidden, so that PDF has no page for it
# Both go on with |<its words when it was made>|<its words when the last PDF was made>, so a change of one letter is seen (_same, _unprinted).
FROM = "meshpool-pdf:"                                # the deck's identifier: which PDF it was made from
MOST = 12                                             # slides in one call
KINDS = ("column", "bar", "stacked_column", "stacked_bar", "line", "area", "pie", "doughnut")
SHAPE = ('new=[{"after": 3, "title": "<what the slide says, one line>", "body": ["<short line>", "<short line>"], '
         '"chart": {"kind": "column", "categories": ["<name>", "<name>"], "series": {"<what is measured, unit>": [12, 34]}}, '
         '"source": "<where the figures are from>"}]')
# modes of the ground: the shapes of the other slides, a picture of what is the same on all pages, or nothing but a white page
SHAPES, PICTURE, BARE = "shapes", "picture", "bare"
MANY = 300                                            # characters of a slide that the list of slides shows
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_AR = re.compile(r"[\u0600-\u06ff\u0750-\u077f\ufb50-\ufdff\ufe70-\ufefc]")
_FR = re.compile(r"[éèêàçùœ]|\b(?:les?|la|des|une?|du|et|pour|par|sur|dans)\b", re.I)
_BYE = re.compile(r"^\W*(?:thank(?:s| you)|merci|questions?\b|q ?& ?a|contacts?\b|شكر|أسئلة|اسئلة|الأسئلة)", re.I)
_BULLET = re.compile(r"^\s*(?:[•●▪◦‣■–*-]|\d+[.)])\s+")


class Unclear(Exception):
    """What was sent can't be put on a slide; str() tells the model what to change."""


class NoRoom(Unclear):
    """These slides have no place that a title fits in: other words would not help, a plainer slide does."""


# ---------------------------------------------------------------- what the model sends
@dataclass
class Item:
    title: str
    after: int | None = None
    body: list = field(default_factory=list)
    chart: dict | None = None                         # kind, categories, series {name: [numbers]}, format
    table: list | None = None                         # rows of texts, the first is the header
    source: str = ""
    under: str = ""                                   # the line under the title, in a deck that has one
    without: list = field(default_factory=list)       # lines of the other slides that don't fit this one: "EGP m"
    slide: int | None = None                          # the slide made here that this one takes the place of; None: a new one
    drop: bool = False                                # what somebody else put on that slide may go

    @property
    def words(self) -> str:
        return " ".join([self.title, *([self.under] if self.under else []), *self.body, *(str(c) for r in self.table or [] for c in r),
                         *map(str, (self.chart or {}).get("categories", ())), *map(str, (self.chart or {}).get("series", ()))])

    @property
    def mark(self) -> str:
        """The place is not part of it: the same slide sent twice is the same slide."""
        rest = json.dumps([self.body, self.chart, self.table], ensure_ascii=False, sort_keys=True)
        whole = json.dumps([self.title, self.body, self.chart, self.table, self.source, *([self.under] if self.under else []), *([self.without] if self.without else [])],
                           ensure_ascii=False, sort_keys=True)
        return f"{MARK}{_sha(whole)}:{_sha(_plain(self.title) or self.title)}:{_sha(rest)}"

    @property
    def only_goes(self) -> bool:
        """{"slide": 6, "after": 3}: it goes to another place and stays what it is."""
        return self.slide is not None and not (self.title or self.body or self.chart or self.table)


@dataclass
class Made:
    """What the name of a slide says when it was made here."""
    mark: str
    title: str
    rest: str


def _made(name: str) -> Made | None:
    name = name.split("|")[0]
    bits = name.split(":")
    return Made(name, bits[2], bits[3]) if name.startswith(MARK) and len(bits) > 3 else None


def _sha(text: str) -> str:
    return hashlib.sha1(text.encode()).hexdigest()[:12]


def _plain(text: str) -> str:
    return "".join(ch for ch in str(text).casefold() if ch.isalnum())


def _first(d: dict, *names):
    return next((d[n] for n in names if d.get(n) not in (None, "", [], {})), None)


def number(v) -> tuple:
    """(value, decimals, "%" or "") of 2400, "2,400", "EGP 2,400", "12.5%", "(3.1)", "٢٤٠٠"; (None, 0, "") for a gap."""
    if v is None or isinstance(v, bool) or str(v).strip().lower() in ("", "-", "–", "n/a", "na", "none", "null"):
        return None, 0, ""
    t = str(v).translate(_DIGITS).replace("٫", ".").replace("٬", ",").replace("−", "-").replace("\u00a0", " ").replace("٪", "%")
    m = re.search(r"[-+]?\d[\d, ]*(?:\.\d+)?(?:e[-+]?\d+)?", t)
    if not m:
        raise Unclear(f'"{v}" is not a number. Give the chart\'s values as plain numbers, null for a gap.')
    x = float(re.sub(r"[ ,]", "", m[0]))
    if re.search(r"\(\s*[^\d(]*\d[\d,. ]*%?\s*\)", t):
        x = -abs(x)
    dec = len(m[0].split(".")[1]) if "." in m[0] and "e" not in m[0] else 0
    return x, min(dec, 2), "%" if "%" in t else ""


def _chart(c) -> dict:
    if not isinstance(c, dict):
        raise Unclear('chart is {"kind": "column", "categories": [...], "series": {"name": [numbers]}}.')
    kind = re.sub(r"\W+", "_", str(_first(c, "kind", "type") or "column").lower()).replace("_chart", "").strip("_")
    kind = {"columns": "column", "bars": "bar", "donut": "doughnut", "stacked": "stacked_column", "lines": "line"}.get(kind, kind)
    if kind not in KINDS:
        raise Unclear(f'There is no chart kind "{kind}" here: use one of {", ".join(KINDS)}.')
    cats, series = _first(c, "categories", "labels", "x", "names"), _first(c, "series", "values", "data", "y")
    if isinstance(series, dict) and cats is None and all(not isinstance(v, (list, dict)) for v in series.values()):
        cats, series = list(series), [*series.values()]        # {"Basic": 900, "Pro": 2400}
    if isinstance(series, list) and series and all(isinstance(s, dict) for s in series):
        series = {str(_first(s, "name", "label", "title") or f"Series {i + 1}"): _first(s, "values", "data", "y") or [] for i, s in enumerate(series)}
    elif isinstance(series, list) and series and not any(isinstance(s, (list, dict)) for s in series):
        series = {str(_first(c, "name", "title", "unit") or ""): series}
    if not isinstance(cats, list) or not isinstance(series, dict) or not series:
        raise Unclear('A chart needs categories (a list) and series ({"name": [one number for each category]}).')
    out, dec, pct = {}, 0, []
    for name, values in series.items():
        values = values if isinstance(values, list) else [values]
        if len(values) != len(cats):
            raise Unclear(f'The series "{name}" has {len(values)} values for {len(cats)} categories. Give one value for each category, null for a gap.')
        got = [number(v) for v in values]
        dec, pct = max([dec, *(g[1] for g in got)]), pct + [g[2] for g in got if g[0] is not None]
        dec = max(dec, 1) if any(g[0] is not None and g[0] != int(g[0]) for g in got) else dec
        out[str(name)] = [g[0] for g in got]
    if not any(v is not None for vs in out.values() for v in vs):
        raise Unclear("The chart has no numbers. Give the values, or leave the chart out.")
    if kind in ("pie", "doughnut") and len(out) > 1:
        raise Unclear(f"A {kind} shows one series. Use column or bar for several.")
    if len(cats) > 24 or len(out) > 6:
        raise Unclear(f"{len(cats)} categories and {len(out)} series are too many to read on a slide: at most 24 and 6. Group or drop the small ones.")
    return {"kind": kind, "categories": [str(x) for x in cats], "series": out,
            "format": "#,##0" + ("." + "0" * dec if dec else "") + ('"%"' if pct and all(pct) else "")}


def _table(t) -> list:
    rows = _first(t, "rows", "data", "cells") if isinstance(t, dict) else t
    head = _first(t, "header", "headers", "columns") if isinstance(t, dict) else None
    if isinstance(rows, list) and rows and all(isinstance(r, dict) for r in rows):
        head = head or list(dict.fromkeys(k for r in rows for k in r))
        rows = [[r.get(k, "") for k in head] for r in rows]
    if head and isinstance(rows, list):
        rows = [head, *rows]
    if not isinstance(rows, list) or len(rows) < 2 or not all(isinstance(r, (list, tuple)) and r for r in rows):
        raise Unclear('table is a list of rows, the first one the header: [["Plan", "EGP a month"], ["Basic", "900"]].')
    wide = max(map(len, rows))
    if len(rows) > 16 or wide > 8:
        raise Unclear(f"A table of {len(rows)} rows and {wide} columns is too much for a slide: at most 16 rows and 8 columns.")

    def cell(c) -> str:                               # a bare 2400 is shown as the charts show it; a year stays 2027
        if isinstance(c, (int, float)) and not isinstance(c, bool) and abs(c) >= 1000 and not (c == int(c) and 1900 <= c <= 2100):
            return f"{c:,}"
        return "" if c is None else " ".join(str(c).split())
    return [[cell(c) for c in r] + [""] * (wide - len(r)) for r in rows]


def read(new) -> list:
    """The slides that were sent, in the forms models send them: JSON as text, one slide without its list, "rows" for the
    table, "2,400" for a number."""
    for _ in range(2):
        if isinstance(new, str):
            try:
                new = json.loads(new)
            except ValueError:
                raise Unclear(f"new could not be read as JSON. Its shape: {SHAPE}") from None
    if isinstance(new, dict):
        new = new["slides"] if isinstance(new.get("slides"), list) else [new]
    if not isinstance(new, list) or not new or not all(isinstance(x, dict) for x in new):
        raise Unclear(f"new is a list with one entry for each new slide: {SHAPE}")
    if len(new) > MOST:
        raise Unclear(f"{len(new)} slides are too many for one call. Send at most {MOST}.")
    out = []
    for x in new:
        title = " ".join(str(_first(x, "title", "heading", "headline") or "").split())
        body = _first(x, "body", "text", "bullets", "points", "content") or []
        body = body if isinstance(body, list) else str(body).split("\n")
        body = [_BULLET.sub("", " ".join(str(b.get("text", "") if isinstance(b, dict) else b).split())) for b in body]
        after = _first(x, "after", "after_slide", "after_page")
        after = 0 if x.get("after") in (0, "0") else after

        def whole(v):
            got = None if v is None else re.search(r"\d+", str(v).translate(_DIGITS))
            return int(got[0]) if got else None       # "end"
        after = whole(after)
        it = Item(title, after, [b for b in body if b], source=" ".join(str(x.get("source") or "").split()))
        it.under = " ".join(str(_first(x, "subtitle", "subheading", "under") or "").split())
        without = x.get("leave_out") or []
        it.without = [str(w) for w in (without if isinstance(without, list) else [without]) if str(w).strip()]
        it.chart = _chart(x["chart"]) if x.get("chart") else None
        it.table = _table(x["table"]) if x.get("table") else None
        it.slide = whole(x.get("slide"))
        it.drop = str(x.get("drop") or "").lower() in ("true", "1", "yes")
        if it.only_goes and it.after is not None:
            out.append(it)
            continue
        if not title:
            raise Unclear("Each new slide needs a title that says its message in one line.")
        left = [w for w in [title, it.source, it.under, *it.body, *(it.chart or {}).get("categories", []), *(it.chart or {}).get("series", {})] if re.fullmatch(r"<.*>", str(w))]
        if left:
            raise Unclear(f"{left[0]} is only the example. Write what the slide really says.")
        if not (it.body or it.chart or it.table):
            raise Unclear(f'The slide "{title}" has only a title. Give body (a list of short lines), chart or table with it.')
        out.append(it)
    twice = [t for t, k in Counter(_plain(it.title) or it.title for it in out if it.title).items() if k > 1]
    if twice:
        name = next(it.title for it in out if (_plain(it.title) or it.title) == twice[0])
        raise Unclear(f'Two of the slides have the title "{name}". Give each its own title, or send only one of them.')
    return out


# ---------------------------------------------------------------- what stands on the pages
@dataclass
class Thing:
    el: object
    kind: str                                         # text, shape, pic, other
    box: tuple                                        # left, top, right, bottom in points
    text: str = ""
    pt: float = 0.0
    font: str = ""
    bold: bool = False
    ink: str = ""
    fill: str = ""
    line: str = ""
    sha: str = ""
    rpr: object = None
    keep: bool = False                                # part of the deck's frame: ground, logo, footer, page number
    parts: list = field(default_factory=list)         # of a title: the boxes it stands in

    @property
    def wide(self):
        return self.box[2] - self.box[0]

    @property
    def tall(self):
        return self.box[3] - self.box[1]


def _hex(el, path: str) -> str:
    c = el.find(path) if el is not None else None
    return c.get("val", "").upper() if c is not None else ""


def _things(slide) -> list:
    """The shapes of a slide, read from the XML: 200 pages with a few hundred shapes each take a second this way."""
    out = []
    solid, rgb = qn("a:solidFill"), qn("a:srgbClr")
    for el in slide.shapes._spTree:
        tag = el.tag.rsplit("}", 1)[-1]
        if tag not in ("sp", "pic", "cxnSp", "graphicFrame", "grpSp"):
            continue
        x = el.find(qn("p:xfrm")) if tag == "graphicFrame" else el.find(f"{qn('p:grpSpPr' if tag == 'grpSp' else 'p:spPr')}/{qn('a:xfrm')}")
        off, ext = (x.find(qn("a:off")), x.find(qn("a:ext"))) if x is not None else (None, None)
        if off is None or ext is None:
            out.append(Thing(el, "other", (0, 0, 0, 0), "".join(t.text or "" for t in el.iter(qn("a:t")))))
            continue
        left, top = int(off.get("x")) / K, int(off.get("y")) / K
        t = Thing(el, {"pic": "pic", "sp": "shape", "cxnSp": "shape"}.get(tag, "other"),
                  (left, top, left + int(ext.get("cx")) / K, top + int(ext.get("cy")) / K))
        if tag == "pic":
            blip = el.find(f"{qn('p:blipFill')}/{qn('a:blip')}")
            try:
                part = slide.part.related_part(blip.get(qn("r:embed")))
                t.sha = getattr(part, "_mh_sha", "") or hashlib.sha1(part.blob).hexdigest()
                part._mh_sha = t.sha
            except (KeyError, AttributeError, TypeError):
                pass
        elif t.kind == "shape":
            pr = el.find(qn("p:spPr"))
            t.fill, t.line = _hex(pr, f"{solid}/{rgb}"), _hex(pr, f"{qn('a:ln')}/{solid}/{rgb}")
        texts = [(r.find(qn("a:t")).text or "", r.find(qn("a:rPr"))) for r in el.iter(qn("a:r"), qn("a:fld")) if r.find(qn("a:t")) is not None]
        t.text = "".join(s for s, _ in texts)
        if texts and t.kind == "shape":
            t.kind = "text"
            said, rpr = max(texts, key=lambda p: len(p[0].strip()))
            if rpr is not None:
                t.rpr, t.pt, t.bold = rpr, int(rpr.get("sz") or 0) / 100, rpr.get("b") in ("1", "true")
                face = next((f for f in (rpr.find(qn("a:cs" if _AR.search(said) else "a:latin")), rpr.find(qn("a:latin"))) if f is not None), None)
                t.font, t.ink = (face.get("typeface") if face is not None else "") or "", _hex(rpr, f"{solid}/{rgb}")
        out.append(t)
    return out


@dataclass
class Look:
    size: tuple
    pages: list                                       # [[Thing]] of each slide
    ordinary: list                                    # numbers (from 0) of the slides with the usual title
    rtl: bool
    side: str                                         # l, ctr or r: where the titles stand
    title: Thing | None
    title_top: float
    body: Thing | None
    foot_pt: float
    area: tuple                                       # where the content goes
    title_span: tuple                                 # left, right, lowest bottom
    ground: str
    hues: list
    bullet: str
    shift: tuple | None                               # (page number minus the slide's place, its height); None without static numbers
    titles: dict                                      # of the ordinary slides
    bodies: dict                                      # their text, where they have some
    under: Thing | None                               # the line most slides have under the title: "EGP m", "Indicative timetable"
    borrowed: dict                                    # {slide that is a picture: the same page in pieces}
    total: tuple | None                               # (how many pages the pages say there are, where that stands: TOTALS); None: they don't say
    plain_font: str                                   # of figures and Latin letters, which an Arabic deck has in a font of their own


def _near(a: tuple, b: tuple, far: float = 4) -> bool:
    return all(abs(x - y) <= far for x, y in zip(a, b))


def _often(pages: list, which: list, key) -> list:
    """[(things, how many of these slides have it)]: the same thing in the same place on several slides."""
    groups: dict = defaultdict(list)
    for i in which:
        for t in pages[i]:
            k = key(t)
            if k is None:
                continue
            for g in groups[k]:
                if _near(g[0], t.box):
                    g[1].append(t)
                    g[2].add(i)
                    break
            else:
                groups[k].append((t.box, [t], {i}))
    return [(g[1], len(g[2])) for gs in groups.values() for g in gs]


def _share(values: list, at: float) -> float:
    v = sorted(values)
    return v[min(len(v) - 1, int(len(v) * at))]


def _titles(pages: list, W: float, H: float) -> dict:
    """{slide: its title}: the largest words in the upper third, leaving out what most slides say in the same place. A line that
    came back in pieces (a figure in an Arabic one, a word in bold) is put together, its box is that of its first line."""
    same = Counter(_plain(t.text) for p in pages for t in {_plain(x.text): x for x in p if x.kind == "text"}.values())
    out = {}
    for i, p in enumerate(pages):
        panels = _panels(p, W, H)

        def in_panel(t) -> bool:
            return any(b[0] - 2 <= t.box[0] and t.box[2] <= b[2] + 0.02 * W for b in panels)
        c = [t for t in p if t.kind == "text" and len(_plain(t.text)) > 1 and (t.box[1] < H / 3 or t.box[1] < 0.8 * H and in_panel(t)) and t.pt >= 12]
        c = [t for t in c if not (len(pages) > 2 and same[_plain(t.text)] > len(pages) / 2)] or [t for t in c if t.box[1] < 0.2 * H]
        if c:
            top = max(t.pt for t in c)
            inside = in_panel(max((t for t in c if t.pt == top), key=lambda t: -t.box[1]))
            big = sorted((t for t in p if t.kind == "text" and t.pt >= top - 0.6 and (in_panel(t) if inside else t.box[1] < H / 3) and t.text.strip()),
                         key=lambda t: t.box[1])
            rows: list = []
            for t in big:
                if rows and abs(t.box[1] - rows[-1][0].box[1]) < 0.5 * t.pt:
                    rows[-1].append(t)
                elif not rows or t.box[1] - rows[-1][0].box[1] < 1.9 * t.pt:
                    rows.append([t])
            right = any(_AR.search(t.text) for t in big)
            words = [x.text.strip() for row in rows for x in sorted(row, key=lambda t: t.box[0], reverse=right)]
            lead = max((x for row in rows for x in row), key=lambda t: len(_AR.findall(t.text)) if right else len(t.text))
            one = rows[0]
            out[i] = replace(lead, box=(min(t.box[0] for t in one), min(t.box[1] for t in one), max(t.box[2] for t in one), max(t.box[3] for t in one)),
                             text=" ".join(words), parts=[x for row in rows for x in row])
    return out


def _ring(t: Thing) -> bool:
    return any(True for _ in t.el.iter(qn("a:cubicBezTo"), qn("a:arcTo"))) or sum(1 for _ in t.el.iter(qn("a:pt"))) > 12


def _panel(t: Thing, W: float, H: float) -> bool:
    """A strip down one side of the page. A ring of a round gradient is none, however tall: LibreOffice makes one of dozens of them."""
    return min(t.box[3], H) - max(t.box[1], 0) >= 0.6 * H and not _ring(t) and t.wide <= 0.4 * W and (t.box[0] <= 0.02 * W or t.box[2] >= 0.98 * W)


def _panels(page: list, W: float, H: float) -> list:
    """The boxes of the coloured strips down a side of this page, also of one that came in pieces."""
    side = [t for t in page if t.kind == "shape" and t.fill and t.wide <= 0.4 * W and (t.box[0] <= 0.02 * W or t.box[2] >= 0.98 * W)]
    whole = [t.box for t in side if _panel(t, W, H)]
    return whole or [t.box for t in (_joined(side) if 1 < len(side) <= 300 else []) if _panel(t, W, H)]


def _joined(things: list) -> list:
    """The things of a frame, with the pieces of one area as one: LibreOffice makes a band with a colour that changes along it into
    dozens of thin strips, and each of them looked like a logo beside the title."""
    out, pieces = [], []
    for t in things:
        (pieces if t.kind == "shape" and t.fill else out).append(t)
    seen: dict = {}                                   # every page has the same ones
    for t in pieces:
        seen.setdefault((tuple(round(v) for v in t.box), t.fill), t)
    if len(seen) > 600:
        return [*out, *seen.values()]
    left = [replace(t) for t in seen.values()]
    done = False
    while not done:
        done, rest = True, []
        for t in left:
            for o in rest:
                a, b = o.box, t.box
                gap = max(a[0], b[0]) - min(a[2], b[2]), max(a[1], b[1]) - min(a[3], b[3])
                like = sum(abs(int(o.fill[i:i + 2], 16) - int(t.fill[i:i + 2], 16)) for i in (0, 2, 4)) <= 60
                if max(gap) <= 2 and like:
                    o.box, o.fill = (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])), t.fill      # the next one is like its neighbour
                    done = False
                    break
            else:
                rest.append(t)
        left = rest
    return [*out, *left]


def _lum(c: str) -> float:
    v = [int(c[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    v = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in v]
    return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]


def contrast(a: str, b: str) -> float:
    hi, lo = sorted((_lum(a), _lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def mix(a: str, b: str, share: float) -> str:
    """a with this share of b in it."""
    return "".join(f"{round(int(a[i:i + 2], 16) * (1 - share) + int(b[i:i + 2], 16) * share):02X}" for i in (0, 2, 4))


def _ground_of(page: list, W: float, H: float) -> str:
    """The colour behind the content: the last thing that covers the page; a picture there says nothing by itself."""
    for t in reversed(page):
        if t.kind in ("shape", "text") and t.fill and t.wide >= 0.9 * W and t.tall >= 0.9 * H:
            return t.fill
        if t.kind == "pic" and t.wide >= 0.9 * W and t.tall >= 0.9 * H and t.sha:
            return ""
    return "FFFFFF"


def _look(prs, loose=None) -> Look:
    """loose: the same pages before those that came out badly became pictures. A picture says nothing about titles and colours."""
    W, H = prs.slide_width / K, prs.slide_height / K
    slides = list(prs.slides)
    pages = [_things(s) for s in slides]
    mine = {i for i, s in enumerate(slides) if (s._element.cSld.get("name") or "").startswith(MARK)}
    borrowed, first = {}, list(loose.slides) if loose is not None else []
    for i, s in zip([i for i in range(len(pages)) if i not in mine], first):
        there = [] if any(t.text.strip() for t in pages[i]) else _things(s)
        if any(t.text.strip() for t in there):
            borrowed[i], pages[i] = s, there
    pictures = {i for i, p in enumerate(pages) if not any(t.text.strip() for t in p)}
    every = [i for i in range(len(pages)) if i not in mine and i not in pictures] or [i for i in range(len(pages)) if i not in pictures]
    titles = {i: t for i, t in _titles(pages, W, H).items() if i in every}
    # the ordinary slides: those whose title has the usual size and height
    best: list = []
    for i, t in titles.items():
        alike = [j for j, u in titles.items() if abs(u.pt - t.pt) <= 0.1 * t.pt and abs(u.box[1] - t.box[1]) <= 0.04 * H]
        if (len(alike), -t.box[1]) > (len(best), -titles[best[0]].box[1] if best else 0):
            best = alike
    ordinary = sorted(best)
    title = Counter({i: len(titles[i].text) for i in ordinary}).most_common(1)
    title = titles[title[0][0]] if title else None
    n = len(ordinary)
    here = [titles[i] for i in ordinary]
    rtl = sum(len(_AR.findall(t.text)) for i in every for t in pages[i]) > sum(len(re.findall(r"[A-Za-z]", t.text)) for i in every for t in pages[i])
    title_top = statistics.median(t.box[1] for t in here) if here else 0.06 * H
    title_end = title_top + (title.pt * 1.25 if title else 0.06 * H)
    down = {i: _panels(pages[i], W, H) for i in ordinary}
    strips = list({tuple(round(v) for v in q): q for i in ordinary for q in down[i]}.values())
    panels = [q for i in ordinary for q in down[i]
              if q[0] - 2 <= titles[i].box[0] and titles[i].box[2] <= q[2] + 0.02 * W]
    panel = panels[0] if len(panels) >= max(1, 0.6 * n) else None      # the titles stand in a strip down one side, so the content starts at the top
    if panel is not None:
        title_end = 0.06 * H
    side = "r" if rtl else "l"
    if n >= 2:
        def spread(pick):
            return statistics.pstdev(pick(t) for t in here)
        # titles of about one length say nothing: then the middle of the page decides
        off = {"l": spread(lambda t: t.box[0]), "ctr": spread(lambda t: (t.box[0] + t.box[2]) / 2), "r": spread(lambda t: t.box[2])}
        low = min(off.values())
        ok = [s for s in (side, "ctr", "l", "r") if off[s] <= low + 2]
        side = "ctr" if "ctr" in ok and all(abs((t.box[0] + t.box[2]) / 2 - W / 2) < 0.03 * W for t in here) else ok[0]
    elif here and abs((here[0].box[0] + here[0].box[2]) / 2 - W / 2) < 0.01 * W:
        side = "ctr"
    _frame(pages, ordinary, titles, W, H, title_end)
    for q in strips if n > 1 else []:                 # a strip that came in pieces: all of them are the deck's
        if sum(any(_near(q, o) for o in down[i]) for i in ordinary) >= max(2, 0.6 * n):
            for t in (t for i in ordinary if any(_near(q, o) for o in down[i]) for t in pages[i] if not t.keep and t.kind == "shape" and t.fill):
                t.keep = q[0] - 2 <= t.box[0] and t.box[2] <= q[2] + 2 and q[1] - 2 <= t.box[1] and t.box[3] <= q[3] + 2 and t.wide >= 0.9 * (q[2] - q[0])
    shift = _numbers(pages, ordinary, H) if not any(_unread(s) for s in borrowed.values()) else None
    if shift is not None:
        for i in range(len(pages)):
            for t in _number_things(pages[i], i, shift, H):
                t.keep = True
    total = _total(pages, ordinary, shift, H, rtl) if shift is not None else None
    for i in range(len(pages)) if total is not None else []:
        for t in _total_things(pages[i], _number_things(pages[i], i, shift, H), total):
            t.keep = True
    heads_ = {id(x) for t in titles.values() for x in t.parts}
    content = [t for i in ordinary for t in pages[i] if not t.keep and id(t) not in heads_ and t.box[1] > title_end - 2 and (t.text.strip() or t.kind != "text")]
    under = _under(pages, ordinary, titles, {id(t) for t in content}, title_end, W, H, side)
    subs = {id(t) for t in under.values()}
    content = [t for t in content if id(t) not in subs]
    frame = [t for t in _joined([t for i in ordinary for t in pages[i] if t.keep and not (t.wide >= 0.9 * W and t.tall >= 0.9 * H)])
             if not (t.wide >= 0.9 * W and t.tall >= 0.9 * H)]
    inside = {id(t) for t in content}
    texts = {i: [t for t in pages[i] if id(t) in inside] for i in ordinary}
    body = _body([x for i, x in texts.items() if not _LEGAL.search(titles[i].text)], rtl, H) or _body(list(texts.values()), rtl, H)
    ground = next((g for i in ordinary or every for g in [_ground_of(pages[i], W, H)] if g), "")
    ink = body.ink if body is not None and body.ink else title.ink if title is not None else ""
    ground = ground or ("FFFFFF" if not ink or _lum(ink) < 0.4 else "202020")
    # the margins
    lefts, rights = [t.box[0] for t in content if t.wide < W], [t.box[2] for t in content if t.wide < W]
    m = (statistics.median(t.box[0] for t in here) if side == "l" else W - statistics.median(t.box[2] for t in here) if side == "r" else
         _share(lefts, 0.1) if lefts else 0.05 * W) if here and panel is None else 0.05 * W
    other = max(0.03 * W, min(m, W - _share(rights, 0.9) if side != "r" and rights else _share(lefts, 0.1) if side == "r" and lefts else m))
    L, R = (other, W - m) if side == "r" else (m, W - other)
    for t in frame:                                   # a panel down one side
        if _panel(t, W, H):
            L, R = (max(L, t.box[2] + 0.02 * W), R) if t.box[0] < W / 2 else (L, min(R, t.box[0] - 0.02 * W))
    if R - L < 0.4 * W:
        L, R = 0.05 * W, 0.95 * W
    heads = [t for t in frame if t.box[3] <= title_end + 0.09 * H and t.wide >= 0.3 * W]
    T = max([title_end, *(t.box[3] for t in heads), *(t.box[3] for t in frame if t.box[3] < 0.3 * H and t.tall < 0.25 * H),
             *(t.box[3] for t in under.values())]) + 0.035 * H
    tops = [min(y) for i in ordinary if (y := [t.box[1] for t in pages[i] if id(t) in inside])]
    if tops and T < statistics.median(tops) < T + 0.1 * H:
        T = statistics.median(tops)
    B = min([0.94 * H, *(t.box[1] - 0.02 * H for t in frame if t.box[1] > 0.7 * H)])
    # the title's room: beside a logo that stands on its line, above the rule under it or inside its band
    a, b = L, R
    for t in frame:
        if t.kind == "shape" and any(t.box[0] < x.box[2] and x.box[0] < t.box[2] and t.box[1] < x.box[3] and x.box[1] < t.box[3] for x in here):
            continue                                  # titles stand on it
        if t.wide < 0.5 * W and t.box[1] < title_end - 2 and t.box[3] > title_top + 2 and t.tall < 0.5 * H:
            a, b = (a, min(b, t.box[0] - 0.012 * W)) if t.box[0] + t.box[2] > W else (max(a, t.box[2] + 0.012 * W), b)
    if side == "ctr":
        half = min(W / 2 - a, b - W / 2)
        a, b = W / 2 - half, W / 2 + half
    low = min([T - 0.02 * H, *(t.box[1] - 2 for t in under.values())])
    for t in heads:
        if t.tall < 0.03 * H and t.box[1] > title_end - 4:
            low = min(low, t.box[1] - 2)              # the rule under the titles
        elif t.box[1] <= title_top <= t.box[3]:
            low = min(low, t.box[3] - 4)              # the band they stand in
    if panel is not None:
        a, b = min(t.box[0] for t in here), panel[2] - max(0.012 * W, 0.5 * (min(t.box[0] for t in here) - panel[0]))
        low = min([0.9 * H, *(t.box[1] - 0.02 * H for t in frame if t.box[1] > title_top + 0.1 * H and t.box[0] < panel[2] and t.box[2] > panel[0])])
    elif here and not under and low >= T - 0.02 * H - 1:      # nothing stands under the titles: a long one may be as tall as the tallest of them
        low = max(low, min(max(x.box[3] for t in here for x in t.parts or [t]), title_top + 0.25 * H))
    feet = [t.pt for t in frame if t.kind == "text" and t.box[1] > 0.7 * H and t.pt]
    marks = Counter(t.text.strip()[:1] for t in content if t.kind == "text" and re.match(r"\s*[•●▪◦‣■]", t.text))
    return Look((W, H), pages, ordinary, rtl, side, title, title_top, body, statistics.median(feet) if feet else 9.0, (L, T, R, B), (a, b, low),
                ground, _hues(content, frame, title, ground), marks.most_common(1)[0][0] if marks and sum(marks.values()) >= 3 else "", shift, {i: titles[i] for i in ordinary},
                {i: b for i, x in texts.items() if (b := _body([x], rtl, H, strict=True)) is not None and not (body is not None and b.pt < 0.8 * body.pt)},
                next(iter(under.values()), None), borrowed, total, _plain_font(content))


def _unread(slide) -> bool:
    from meshpool_harness.pdf_deck import UNREAD
    return slide._element.cSld.get("name") == UNREAD


_LEGAL = re.compile(r"\b(?:disclaimers?|important (?:notice|information)|legal (?:notice|information)|forward[- ]looking|avertissement|mentions l[eé]gales)\b|إخلاء|تنويه|إشعار", re.I)


def _under(pages: list, ordinary: list, titles: dict, inside: set, title_end: float, W: float, H: float, side: str) -> dict:
    """{slide: the line under its title}, where most slides have one: in one place and one style, smaller than the title, and not the
    first line of the text itself."""
    found = {}
    for i in ordinary:
        title = titles[i]
        texts = [t for t in pages[i] if t.kind == "text" and id(t) in inside and t.text.strip()]
        for t in texts:
            at = {"l": t.box[0] - title.box[0], "r": t.box[2] - title.box[2]}.get(side, (t.box[0] + t.box[2] - title.box[0] - title.box[2]) / 2)
            if not (title_end - 0.01 * H <= t.box[1] <= title_end + 0.09 * H and abs(at) <= 0.02 * W and t.pt < 0.85 * title.pt and len(t.text) <= 110):
                continue
            if not any(u is not t and (u.pt, u.font, u.ink) == (t.pt, t.font, t.ink) and t.box[1] < u.box[1] < t.box[1] + 2.4 * t.pt for u in texts):
                found[i] = t
            break
    like = Counter((round(t.pt), t.font, t.ink) for t in found.values()).most_common(1)
    found = {i: t for i, t in found.items() if like and (round(t.pt), t.font, t.ink) == like[0][0]}
    top = statistics.median(t.box[1] for t in found.values()) if found else 0
    found = {i: t for i, t in found.items() if abs(t.box[1] - top) <= 4}
    return found if len(found) >= max(2, 0.6 * len(ordinary)) else {}


_CITES = re.compile(r"\W*(?:sources?|note|المصدر|المصادر|مصدر|ملاحظة)\s*[:：]", re.I)      # it says where the figures of its own slide are from


def _behind(t: Thing, W: float, H: float) -> bool:
    """A mark or a band behind the content: a big picture, a panel across the page, a word that is turned or see-through."""
    if t.kind == "text":
        x = t.el.find(".//" + qn("a:xfrm"))
        return t.pt >= 40 and (bool(x is not None and int(x.get("rot") or 0) % 21_600_000) or t.rpr is not None and t.rpr.find(".//" + qn("a:alpha")) is not None)
    return t.kind == "pic" and t.wide * t.tall >= 0.04 * W * H or t.kind == "shape" and t.wide >= 0.9 * W and t.tall >= 0.1 * H


def _frame(pages: list, ordinary: list, titles: dict, W: float, H: float, title_end: float) -> None:
    """Mark what belongs to the deck and not to one slide. That a thing comes back in one place is not enough: the years under two
    charts do so too. It must also stand where such things stand: above or under the content, or along a side."""
    n = len(ordinary)
    need = 1 if n < 2 else max(2, 0.3 * n)
    for i in ordinary:
        for t in pages[i]:
            t.keep = t.wide >= 0.9 * W and t.tall >= 0.9 * H
    title_things = {id(x) for t in titles.values() for x in t.parts}
    foot = 0.86 * H

    def key(t):
        if t.keep or id(t) in title_things or t.kind == "text" and not t.text.strip():
            return None
        return (t.kind, _plain(t.text), t.fill if t.kind != "pic" else "")
    low = []
    for things, k in _often(pages, ordinary, key):
        t = things[0]
        if k < need:
            continue
        if t.kind == "text" and (_CITES.match(t.text) or t.box[1] >= title_end - 0.01 * H and t.box[1] < 0.3 * H):
            continue                                  # what stands under a title is about that slide, though every slide has the same
        strip = t.tall >= 0.6 * H and t.wide <= 0.4 * W and (t.box[0] <= 0.02 * W or t.box[2] >= 0.98 * W)
        above = t.box[3] <= title_end + 0.06 * H and t.box[1] < title_end + 0.045 * H
        if strip or above:
            for x in things:
                x.keep = True
        elif t.box[1] >= foot:
            low.append((things, k))
    rows: dict = defaultdict(list)
    for things, k in low:
        if things[0].kind == "text":
            rows[round((things[0].box[1] + things[0].box[3]) / 8)].append(things)
    crowd = {id(things) for r in rows.values() if len({_plain(x[0].text) for x in r}) > 4 for things in r}      # names under a chart's columns
    for things, k in low:
        if id(things) not in crowd and not (things[0].kind == "text" and re.fullmatch(r"\W*\d[\d.,%]*\W*", things[0].text.translate(_DIGITS))):
            for x in things:
                x.keep = True
    order = {id(t): z for i in ordinary for z, t in enumerate(pages[i])}
    heads = {i: min((order[id(x)] for x in titles[i].parts if id(x) in order), default=0) for i in ordinary}
    where = {id(t): i for i in ordinary for t in pages[i]}
    for things, k in _often(pages, ordinary, lambda t: None if t.keep or not _behind(t, W, H) else (t.kind, t.sha, _plain(t.text), t.fill)):
        first_ = things[0].kind == "text" or all(order[id(x)] < heads[where[id(x)]] for x in things)
        if n > 1 and k >= max(2, 0.6 * n) and first_:
            for x in things:
                x.keep = True
    for things, k in _often(pages, ordinary, lambda t: ("pic", t.sha) if t.kind == "pic" and t.sha and not t.keep else None):
        if n > 1 and k >= max(2, 0.5 * n) and things[0].wide * things[0].tall <= 0.12 * W * H:      # a logo, wherever it is
            for x in things:
                x.keep = True


_INT = re.compile(r"\d+")


def _at_edge(t: Thing, H: float) -> bool:
    return t.kind == "text" and len(t.text.strip()) <= 40 and (t.box[1] >= 0.84 * H or t.box[3] <= 0.12 * H)


def _numbers(pages: list, ordinary: list, H: float) -> tuple | None:
    """The page number minus the slide's place, where most slides have one at one height: 0, or -1 when the cover isn't counted."""
    votes: dict = defaultdict(set)
    for i in ordinary:
        for t in pages[i]:
            if _at_edge(t, H):
                for m in _INT.findall(t.text.translate(_DIGITS))[:2]:
                    if len(m) <= 3 and abs(int(m) - (i + 1)) <= 5:
                        votes[(int(m) - (i + 1), round(t.box[1] / 12))].add((i, t.box[1]))
    if not votes:
        return None
    (shift, _), who = max(votes.items(), key=lambda v: (len(v[1]), -abs(v[0][0]), v[0][1]))
    sure = len({i for i, _ in who}) >= max(2, 0.5 * len(ordinary)) or len(ordinary) == 1 and shift == 0
    return (shift, statistics.median(y for _, y in who)) if sure else None


def _number_things(page: list, i: int, shift: tuple, H: float) -> list:
    return [t for t in page if _at_edge(t, H) and abs(t.box[1] - shift[1]) <= 0.02 * H and str(i + 1 + shift[0]) in _INT.findall(t.text.translate(_DIGITS))[:2]
            and len(re.sub(r"[\W\d]", "", t.text)) <= 24]


AFTER, BEFORE, LEFT, RIGHT = "after", "before", "left", "right"      # TOTALS: in the box of the page number, or in one of its own beside it
_BOTH = re.compile(r"\W*(\d+)\D{1,8}(\d+)\W*")


# "of" between a page number and the number of pages, in the languages people bring decks in. "2 Part 5" stands on every page too, so another word tells nothing.
_OF = frozenset("of outof from من منأصل مناصل از sur de von di da do van av af från fra z ze od из із з din από מתוך dari trên の".split())


def _counts_pages(sign: str, after: str) -> bool:
    """Whether the figure between these two, behind a page number, says how many pages there are: "2 / 5", "2 of 5", "2 | 5", not "2 | 5 March 2026"
    and not "2 Part 5"."""
    return "/" in sign or "".join(sign.split()).casefold() in _OF or not re.search(r"[^\W\d_]", sign) and not re.match(r"[\s.]*[^\W\d_]|\s*[./,-]\s*\d", after)


def _beside(u: Thing, page: list, total: int, side: str) -> Thing | None:
    """The box that says only `total`, on this side of the page number, with a sign or a word for "of" in between: "2", " / ", "5"."""
    by = -1 if side == LEFT else 1
    row = [t for t in page if t is not u and t.kind == "text" and t.text.strip() and abs(t.box[1] + t.box[3] - u.box[1] - u.box[3]) < u.tall
           and by * (t.box[0] + t.box[2] - u.box[0] - u.box[2]) > 0]
    at, between = u, re.sub(r"\w", "", u.text)
    for t in sorted(row, key=lambda t: by * (t.box[0] + t.box[2])):
        if (t.box[0] - at.box[2] if by > 0 else at.box[0] - t.box[2]) > u.tall:
            return None
        said = re.fullmatch(r"\W*(\d+)\W*", t.text.translate(_DIGITS))
        between += re.sub(r"\d", "", t.text)
        if said:
            word = re.sub(r"\W", "", between)
            return t if int(said[1]) == total and between.strip() and (not word or word.casefold() in _OF) else None
        if _INT.search(t.text):
            return None
        at = t
    return None


def _total(pages: list, ordinary: list, shift: tuple, H: float, rtl: bool) -> tuple | None:
    """What the pages say after "of", and where it stands. Read on those whose own number is another one; most of them must have it."""
    for total in dict.fromkeys((len(pages), len(pages) + shift[0])):
        votes: Counter = Counter()
        which = [i for i in ordinary if i + 1 + shift[0] != total]
        for i in which:
            for u in _number_things(pages[i], i, shift, H)[:1]:
                text = u.text.translate(_DIGITS)
                found, both = [int(m) for m in _INT.findall(text)], _BOTH.fullmatch(text)
                if found[:2] == [i + 1 + shift[0], total] and _counts_pages(*_INT.split(text, 2)[1:]):
                    votes[AFTER] += 1
                elif rtl and both and found == [total, i + 1 + shift[0]]:
                    votes[BEFORE] += 1            # "5 / 2", as a line that is read from the right is stored
                elif len(found) == 1:
                    votes.update(side for side in (LEFT, RIGHT) if _beside(u, pages[i], total, side))
        if votes and votes.most_common(1)[0][1] >= max(1, 0.5 * len(which)):
            return total, votes.most_common(1)[0][0]
    return None


def _total_things(page: list, numbers: list, total: tuple | None) -> list:
    """The boxes that hold only the total. On the last page number and total are the same figure: the side tells them apart."""
    if total is None or total[1] not in (LEFT, RIGHT):
        return []
    return [t for u in numbers if (t := _beside(u, page, *total)) is not None]


def _count_things(page: list, i: int, look: Look) -> list:
    """Everything on a page that says which page of how many it is."""
    if look.shift is None:
        return []
    numbers = _number_things(page, i, look.shift, look.size[1])
    return numbers + [t for t in _total_things(page, numbers, look.total) if not any(t is u for u in numbers)]


def _count_on(page: list, i: int, now: int, grown: int, look: Look) -> list:
    """The page number of place i, from 0, becomes that of place `now`, and the total goes up by `grown`. [(box, text before, text now)]"""
    numbers, by = _number_things(page, i, look.shift, look.size[1]), look.shift[0]
    totals = _total_things(page, numbers, look.total)
    n = look.total[0] if look.total else len(look.pages)
    return _renumber([t for t in numbers if not any(t is u for u in totals)], i + 1 + by, now + 1 + by, n, n + grown, look.total is not None and look.total[1] == BEFORE) + (
        _renumber(totals, n, n + grown, -1, -1) if grown else [])


def _body(slides: list, rtl: bool, H: float, strict: bool = False) -> Thing | None:
    """The deck's ordinary text: the size, font and colour most of its lines have. One page full of small print says less about it than
    the lists on three; cells of a table, names in a row and notes at the foot count only when there is nothing else (never when strict)."""
    votes: Counter = Counter()
    first: dict = {}
    for loose in (False, True)[:1 if strict else 2]:
        for things in slides:
            here: Counter = Counter()
            texts = [t for t in things if t.kind == "text" and t.text.strip()]
            for t in texts:
                if not (t.rpr is not None and t.pt >= 9 and " " in t.text.strip() and bool(_AR.search(t.text)) == rtl):
                    continue
                if not loose and (t.box[1] > 0.8 * H or len(t.text.strip()) < 28 and sum(
                        abs(u.box[1] + u.box[3] - t.box[1] - t.box[3]) < t.pt for u in texts) > 2):
                    continue
                k = (round(t.pt), t.font, t.ink)
                here[k] += len(t.text)
                first.setdefault(k, t)
            for k, n in here.items():
                votes[k] += min(n, 300)
        if votes:
            break
    return first[votes.most_common(1)[0][0]] if votes else None


def _plain_font(content: list) -> str:
    votes: Counter = Counter()
    for t in content:
        if t.kind == "text" and t.font and not _AR.search(t.text):
            votes[t.font] += len(_plain(t.text))
    return votes.most_common(1)[0][0] if votes and votes.most_common(1)[0][1] else ""


def _hues(content: list, frame: list, title, ground: str) -> list:
    """The deck's colours, those of its charts first: what is filled, what is drawn as a line, then the frame and the title."""
    area: Counter = Counter()
    for t in content:
        if t.fill and t.kind != "text":
            area[t.fill] += t.wide * t.tall
        if t.line:
            area[t.line] += (t.wide + t.tall) * 0.5
    for t in frame:
        if t.fill:
            area[t.fill] += 0.001
    if title is not None and title.ink:
        area[title.ink] += 0.0005

    def colour(c):
        v = [int(c[i:i + 2], 16) for i in (0, 2, 4)]
        return max(v) - min(v) > 40 and contrast(c, ground) >= 1.5
    out: list = []
    for c, _ in area.most_common():
        if colour(c) and all(sum(abs(int(c[i:i + 2], 16) - int(o[i:i + 2], 16)) for i in (0, 2, 4)) > 60 for o in out):
            out.append(c)
    return out[:6]


# ---------------------------------------------------------------- the page as it is told to the model
def listing(deck) -> list:
    """[(title, what else is on it)] of each slide of a deck made from a PDF."""
    from pptx import Presentation
    prs = Presentation(str(deck))
    look = _look(prs)
    titles = _titles(look.pages, *look.size)
    out = []
    for i, p in enumerate(look.pages):
        t = titles.get(i)
        mine = {id(t), *(id(x) for x in getattr(t, "parts", None) or [])}
        rest = " ".join(x.text.strip() for x in p if x.text.strip() and id(x) not in mine and not x.keep)
        out.append((t.text.strip() if t is not None else "", " ".join(rest.split())[:MANY]))
    return out


def made_here(deck) -> list:
    """The numbers of the slides that were added here, as texts."""
    from pptx import Presentation
    return [str(i) for i, s in enumerate(Presentation(str(deck)).slides, 1) if (s._element.cSld.get("name") or "").startswith(MARK)]


def has_pictures(deck) -> bool:
    """Whether a page of the PDF is only a picture in this deck."""
    from pptx import Presentation
    return any(not (s._element.cSld.get("name") or "").startswith(MARK) and not any(t.text.strip() for t in _things(s)) for s in Presentation(str(deck)).slides)


def words_of(deck) -> str:
    """All that the deck said before anything was added here."""
    from pptx import Presentation
    return "\n".join(t.text for s in Presentation(str(deck)).slides if not (s._element.cSld.get("name") or "").startswith(MARK) for t in _things(s))


def pages_of(pdf) -> list | None:
    """The same for the PDF itself, without LibreOffice: the tallest line in the upper third is the title. None when it is in Arabic: a PDF
    keeps those letters as they are drawn, and only the deck made from it has the words right."""
    from meshpool_harness import pdfium_lock as PL
    out = []
    with PL.document(pdf) as doc:
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            try:
                lines = [" ".join(x.split()) for x in tp.get_text_range().splitlines() if x.strip()]
                if _AR.search(" ".join(lines)):
                    return None
                high = page.get_height()
                rows = [tp.get_rect(k) for k in range(min(tp.count_rects(), 400))]
                top = max((x for x in rows if high - x[3] < high / 3), key=lambda x: (round(x[3] - x[1]), x[3]), default=None)
                seen = set(re.findall(r"\w+", tp.get_text_bounded(*top))) if top else set()
                title = max(lines, key=lambda x: len(seen & set(re.findall(r"\w+", x))), default="") if seen else ""
                out.append((title, " ".join(x for x in lines if x != title)[:MANY]))
            finally:
                tp.close()
                page.close()
    return out


# ---------------------------------------------------------------- putting it on a slide
def _lang(text: str) -> str:
    if len(_AR.findall(text)) > len(re.findall(r"[A-Za-z]", text)):
        return "ar"
    return "fr" if len(_FR.findall(text)) >= 3 and re.search(r"[éèêàçùœ]", text) else "en"


def _faces(look: Look, font: str) -> tuple:
    """(font of Latin letters and figures, font of Arabic ones)"""
    return (look.plain_font or font if look.rtl else font), font


def _rpr(like, pt: float, ink: str, font: tuple, bold: bool, lang: str):
    from lxml import etree
    r = etree.SubElement(etree.Element("x"), qn("a:rPr"))
    for k, v in (("lang", {"ar": "ar-EG", "fr": "fr-FR"}.get(lang, "en-US")), ("sz", str(round(pt * 100))), ("b", "1" if bold else "0"), ("dirty", "0")):
        r.set(k, v)
    fill = like.find(qn("a:solidFill")) if like is not None else None
    if fill is not None and not ink:
        r.append(copy.deepcopy(fill))
    else:
        etree.SubElement(etree.SubElement(r, qn("a:solidFill")), qn("a:srgbClr")).set("val", ink or "000000")
    for tag, face in (("a:latin", font[0]), ("a:ea", font[0]), ("a:cs", font[1])):
        if face:
            etree.SubElement(r, qn(tag)).set("typeface", face)
    return r


def _write(slide, box: tuple, lines: list, look: Look, pt: float, ink: str, font: str, bold=False, side="", like=None, bullet="", gap=0.0,
           anchor="t", name="") -> None:
    from lxml import etree
    from pptx.util import Pt
    left, top, right, low = box
    s = slide.shapes.add_textbox(Pt(left), Pt(top), Pt(right - left), Pt(low - top))
    s.name = name or s.name
    body = s.text_frame._txBody
    pr = body.find(qn("a:bodyPr"))
    for k in list(pr.attrib):
        del pr.attrib[k]
    for c in list(pr):
        pr.remove(c)
    for k, v in (("wrap", "square"), ("lIns", "0"), ("tIns", "0"), ("rIns", "0"), ("bIns", "0"), ("anchor", anchor)):
        pr.set(k, v)
    for p in body.findall(qn("a:p")):
        body.remove(p)
    for i, text in enumerate(lines):
        lang = _lang(text) if _AR.search(text) or re.search(r"[A-Za-z]", text) else "ar" if look.rtl else "en"
        rtl = look.rtl or lang == "ar"
        p = etree.SubElement(body, qn("a:p"))
        ppr = etree.SubElement(p, qn("a:pPr"))
        ppr.set("algn", side or ("r" if rtl else "l"))
        if rtl:
            ppr.set("rtl", "1")
        if gap and i < len(lines) - 1:
            etree.SubElement(etree.SubElement(ppr, qn("a:spcAft")), qn("a:spcPts")).set("val", str(round(gap * 100)))
        if bullet:
            hang = round(pt * 1.1 * K)
            ppr.set("marR" if rtl else "marL", str(hang))
            ppr.set("indent", str(-hang))
            etree.SubElement(ppr, qn("a:buChar")).set("char", bullet)
        latin, arabic = _faces(look, font)
        for piece in (re.split(r"((?:[$€£]\s?)?[0-9A-Za-z](?:[^\u0600-\u06ff]*[0-9A-Za-z%])?)", text) if rtl and latin != arabic else [text]):
            if piece:                                 # a figure in an Arabic line takes the font for Arabic if it isn't told
                r = etree.SubElement(p, qn("a:r"))
                r.append(_rpr(like, pt, ink, (latin, arabic if _AR.search(piece) or not piece.strip() or latin == arabic else latin), bold, lang))
                etree.SubElement(r, qn("a:t")).text = piece


def _whole_words(text: str, wide: float, font: str, bold: bool, most: float, least: float) -> float:
    """The largest size at which the longest word fits in one line; 0 when none does: a word that breaks in the middle is no title."""
    from engines.forge.common import font_file, text_width_in
    path = font_file(font, bold)[0]
    longest = max((text_width_in(w, 100, path) * 72 / 100 for w in text.split()), default=0)      # for each point of size
    size = min(most, int(2 * 0.95 * wide / longest) / 2) if longest else most
    return size if size >= least else 0


def _fit(lines: list, wide: float, tall: float, font: str, bold: bool, most: float, least: float, gap: float) -> tuple:
    """(size, height, fits) of these paragraphs in a box, in points."""
    from engines.forge import edits as E
    size = most
    while True:
        h = sum(E.fit_text(x, wide / 72, 99, font, bold, size, size)["height_in"] * 72 for x in lines) + gap * size * (len(lines) - 1)
        if h <= tall or size <= least:
            return size, h, h <= tall
        size = max(least, size - 0.5)


def _closing(look: Look) -> int:
    """How many slides at the end say goodbye: a new slide for the end goes before them."""
    n = len(look.pages)
    if n < 2:
        return 0
    words = " ".join(t.text for t in sorted((t for t in look.pages[-1] if t.kind == "text"), key=lambda t: -t.pt)[:2])
    few = sum(len(t.text) for t in look.pages[-1]) < 220
    return 1 if few and _BYE.search(words.strip()) or not words and n - 1 not in look.ordinary and n - 2 in look.ordinary else 0


def _model(look: Look, at: int, unseen: set = frozenset()) -> int | None:
    """The slide to copy: an ordinary one with the whole frame, the closest before the new one; one without a page in the PDF only when there is no other."""
    if not look.ordinary:
        return None
    kept = {i: sum(t.keep for t in look.pages[i]) for i in look.ordinary}
    usual = statistics.median(kept.values())
    good = [i for i in look.ordinary if kept[i] >= usual] or look.ordinary
    good = [i for i in good if i not in unseen] or good
    return min(good, key=lambda i: (abs(i - (at - 1)), i > at - 1))


@dataclass
class Added:
    places: list                                      # numbers of the new slides, from 1
    again: list                                       # of them, those made again in place of an earlier one
    there: list                                       # (title, number) of slides that were there already
    moved: int                                        # slides whose page number went up
    plan: list                                        # for each slide: ("old", page), ("number", page) or ("new", 0)
    stuck: list = field(default_factory=list)         # (page of the person's PDF from 0, page of the last one, its number) of later slides that are pictures
    plain: bool = False                               # the pages are pictures: there was no look to take over
    areas: dict = field(default_factory=dict)
    numbers: dict = field(default_factory=dict)       # slide from 0: [(box, text before, text now)] of its page number
    shifted: list = field(default_factory=list)       # those that were there and went to another place
    was: dict = field(default_factory=dict)           # of `again`: the title it had before
    like: dict = field(default_factory=dict)          # new slide, from 1: an older one made here with the same text and figures under another title
    ours: list = field(default_factory=list)          # every slide, from 1, that was made here, now or before
    frozen: bool = False                              # every old slide is only a picture
    lists: dict = field(default_factory=dict)         # old slide, from 1, that lists others with their page numbers: [(title, number there, number now)]
    bare: dict = field(default_factory=dict)          # new slide, from 1: the parts of its chart that are too small for a label
    changed: set = field(default_factory=set)         # slides, from 1, whose words are not those of their page in the PDF
    dropped: dict = field(default_factory=dict)       # of `again`: what somebody else had put there and is gone now
    order: list = field(default_factory=list)         # for each slide where it stood before, from 0; None for a new one
    redrawn: list = field(default_factory=list)       # pages of the new PDF, from 1, that are the person's own but came from the deck
    under: str = ""                                   # what stands under the titles of this deck, when a new slide has nothing there
    titles: dict = field(default_factory=dict)        # new slide, from 1: its title
    lines: dict = field(default_factory=dict)         # new slide, from 1: the lines of the other slides that it has too
    models: dict = field(default_factory=dict)        # new slide, from 1: the slides, from 0, that it should look like
    grounds: set = field(default_factory=set)         # SHAPES, PICTURE, BARE: what the new slides stand on
    hidden: list = field(default_factory=list)        # slides, from 1, that are hidden in the deck: only_seen takes their pages off
    off: list = field(default_factory=list)           # new slides, from 1, that don't look like the others or can't be read (check)


def put(deck: Path, items: list, loose: bytes = b"", ground: str = SHAPES, source: tuple | None = None) -> Added:
    """The new slides in the deck, which is changed only when all of them could be made. Raises Unclear with what to shorten.
    loose: the deck before its bad pages became pictures (pdf_deck.Made.loose). ground: SHAPES, PICTURE or BARE.
    source: (a PDF of these pages, whether it is the one made last time, which has a page for each slide): for the pictures."""
    import io

    from pptx import Presentation
    from meshpool_harness.agent import slide_ops as SO
    from engines.forge import merge as MG
    prs, save = MG.open_deck(deck)
    marks = [(s._element.cSld.get("name") or "") for s in prs.slides]
    was_made = [_made(m) for m in marks]
    look = _look(prs, Presentation(io.BytesIO(loose)) if loose else None)
    n = len(marks)
    page_no: list = []                                # of each slide: its page in the person's PDF
    for m in was_made:
        page_no.append(None if m else sum(x is not None for x in page_no))
    named = [it.slide for it in items if it.slide is not None]
    if twice := next((x for x, k in Counter(named).items() if k > 1), None):
        raise Unclear(f"Slide {twice} is named twice. Send it once.")
    there, todo = [], []
    for it in items:
        # a slide is only replaced or moved when its number was given: a title or a place can be said of two slides
        if it.slide is not None and (not 1 <= it.slide <= n or was_made[it.slide - 1] is None):
            mine = ", ".join(str(k + 1) for k, m in enumerate(was_made) if m)
            raise Unclear(f"Slide {it.slide} was not made by add_slides" + (f"; these were: {mine}." if mine else ", and no other one was.") +
                          " For a new slide leave `slide` out. Words on the other slides are changed with edit_office_file.")
        if it.after is not None and it.after > n:
            raise Unclear(f"after is {it.after}, but the deck has {n} slides. Use 0 for the front, up to {n} for the end, or leave it out.")
        alike = next((k for k, m in enumerate(was_made) if m and it.title and m.title == it.mark.split(":")[2] and k + 1 not in named), None)
        if alike is not None and it.slide is None and was_made[alike].mark == it.mark:
            there.append((it.title, alike + 1))
        elif alike is not None:
            raise Unclear(f'Slide {alike + 1} already has the title "{it.title}". To change or move that slide, send it with "slide": {alike + 1}; '
                          "for another slide give it a title of its own.")
        else:
            todo.append((it, None if it.slide is None else it.slide - 1))
    ids = list(prs.slides._sldIdLst)
    whole = {id(x) for x, s in zip(ids, prs.slides) if _as_written(s)}
    changed = _unprinted(prs.slides, None if source[1] else page_no) if source else set()
    unseen = {i for i, s in enumerate(prs.slides) if _name(s)[2] == UNSEEN} if source and source[1] else set()      # an empty page stands for it (every_page)
    old = {id(x): i for i, x in enumerate(ids)}       # where each slide stood
    page_of = {id(x): p for x, p in zip(ids, page_no) if p is not None}
    made, model_of, was_at, was_said, lines, grounds, gone, fresh, dropped = [], {}, {}, {}, {}, {}, [], {}, {}
    # All of them are made first, behind the last slide. The old ones go when all are there: python-pptx names a slide by how many
    # there are, and one taken off in between made two slides of one name, of which only the last was kept.
    for it, same in todo:
        if it.only_goes:
            continue
        at = (it.after if it.after is not None else n - _closing(look) if same is None else same) or 1
        model = _model(look, at, unseen)
        dress = _like(look, model)
        how = PICTURE if ground == SHAPES and model in look.borrowed and source else ground
        if how == PICTURE:
            dress = _pictured(prs, source, page_no, look, model, dress, grounds, unseen) if source and model is not None else None
            if dress is None:
                how, dress = BARE, _like(look, model)
        if how == BARE:
            dress = _bare(dress)
        slide = _blank(prs, look, model, SO, how, grounds.get(model))
        lines[id(slide)] = _said_everywhere(slide, look, model, it)
        new_id = prs.slides._sldIdLst[-1]
        slide._element.cSld.set("name", it.mark)
        if same is not None and (lost := _lost(prs.slides[same], slide, it, look, same)):
            if not it.drop:
                raise Unclear(f"Slide {same + 1} was changed after add_slides made it, and this stands on it but not in what you sent: {'; '.join(lost)}. Send the slide "
                              'again with the words that the user wants to keep, or with "drop": true if the rest may go: only words can be kept this way. To change only some words, use '
                              "edit_office_file with replace_text: it leaves everything else on the slide.")
            dropped[id(new_id)] = lost
        if same is not None:
            _keep_notes(prs.slides[same], slide)
            if (shown := prs.slides[same]._element.get("show")) is not None:      # hidden stays hidden
                slide._element.set("show", shown)
        made.append((new_id, slide, it, _fill(slide, it, dress), same is not None, dress, how))
        model_of[id(new_id)] = model
        fresh[id(it)] = new_id
        if same is not None:
            was_at[id(new_id)] = same
            was_said[id(new_id)] = next((s.text_frame.text for s in prs.slides[same].shapes if s.name == "Title" and s.has_text_frame), "")
            gone.append(ids[same])
    # `after` is a slide as they are numbered now: each one goes into the gap behind it, those of one gap in the order they were sent
    gaps: dict = defaultdict(list)
    slots = list(ids)
    for it, same in todo:
        x = fresh.get(id(it), ids[same] if same is not None else None)
        if same is not None:
            slots[same] = x if it.after is None else None
        if same is None or it.after is not None:
            gaps[n - _closing(look) if it.after is None else it.after].append(x)
    order = [x for k in range(n + 1) for x in ([slots[k - 1]] if k and slots[k - 1] is not None else []) + gaps[k]]
    slot = {id(fresh.get(id(it), ids[same])): same for it, same in todo if same is not None}

    def before(xs: list, x) -> set:
        """The slides of the old deck that stand before this one."""
        return {slot.get(id(y), old.get(id(y))) for y in xs[:next(i for i, y in enumerate(xs) if y is x)]} - {None}
    shifted = [x for it, same in todo if same is not None and it.after is not None and before(order, x := fresh.get(id(it), ids[same])) != set(range(same))]
    lst = prs.slides._sldIdLst
    for x in list(lst):
        lst.remove(x)
    for x in order:
        lst.append(x)
    for x, *_ in made:
        if id(x) in was_at:
            _lead_to(prs, ids[was_at[id(x)]], x)
    again = [x.get("id") for x, *_ in made if id(x) in was_at and not any(x is y for y in shifted)]
    MG.resection(prs, moved=[x.get("id") for x in [*(x for x, *_ in made), *shifted] if x.get("id") not in again])
    for x in gone:
        prs.part.drop_rel(x.rId)
    places = {id(x): i for i, x in enumerate(order)}
    grown = len(order) - n
    moved, stuck, plan, slides, changes = 0, [], [], list(prs.slides), {}
    new_ids = {id(x) for x, *_ in made}
    for i, x in enumerate(order):
        was = old.get(id(x))
        if id(x) in new_ids:
            plan.append(("new", 0))
            if look.shift is not None and model_of[id(x)] is not None:
                changes[i] = _count_on(_things(slides[i]), model_of[id(x)], i, grown, look)
            continue
        page = page_of.get(id(x))
        hit: list = []
        if look.shift is not None and (was != i or grown):
            hit = [] if was in look.borrowed else _count_on(look.pages[was], was, i, grown, look)
            moved += bool(hit and was != i)
        if page is not None and was != i and (was in look.borrowed or not any(t.text.strip() for t in look.pages[was])):
            stuck.append((page, was, page + 1 + (look.shift[0] if look.shift else 0)))
        if hit:
            changes[i] = hit
        plan.append(("new", 0) if page is None else ("number", page) if hit else ("old", page))
    got = Added([places[id(x)] + 1 for x, *_ in made], [places[id(x)] + 1 for x, _, _, _, again, *_ in made if again],
                there, moved, plan, stuck, bool(made) and (look.title is None or any(how == BARE for *_, how in made)), {places[id(x)] + 1: a for x, _, _, a, *_ in made}, changes)
    got.titles = {places[id(x)] + 1: it.title for x, _, it, *_ in made}
    got.lines = {places[id(x)] + 1: lines[id(s)] for x, s, *_ in made if lines[id(s)]}
    got.models = {places[id(x)] + 1: [places[id(ids[i])] for i in sorted(look.ordinary, key=lambda i: abs(i - (model_of[id(x)] or 0))) if id(ids[i]) in places][:4]
                  for x, *_, how in made if how != BARE}
    got.grounds = {how for *_, how in made}
    got.shifted = [places[id(x)] + 1 for x in shifted]
    got.was = {places[id(x)] + 1: was_said[id(x)] for x, _, _, _, again, *_ in made if again}
    kept = {m.rest: places[id(x)] + 1 for x, m in zip(ids, was_made) if m and id(x) in places}
    got.like = {places[id(x)] + 1: kept[rest] for x, _, it, _, again, *_ in made if not again and (rest := it.mark.rsplit(":", 1)[-1]) in kept}
    got.changed = {at + 1 for at, x in enumerate(order) if old.get(id(x)) in changed}
    got.dropped = {places[id(x)] + 1: dropped[id(x)] for x, *_ in made if id(x) in dropped}
    got.hidden = [i for i, s in enumerate(slides, 1) if _hidden(s)]
    got.lists = _lists(look, order, old, places)
    got.ours = [i for i, s in enumerate(slides, 1) if (s._element.cSld.get("name") or "").startswith(MARK)]
    got.frozen = all(m or i in look.borrowed or not any(t.text.strip() for t in look.pages[i]) for i, m in enumerate(was_made))
    got.order = [was_at.get(id(x), old.get(id(x))) for x in order]
    if not made and not shifted:
        return got
    if look.under is not None and not any(_unread(s) for s in look.borrowed.values()) and any(not it.under for _, _, it, *_ in made):
        got.under = look.under.text.strip()
    stamp(prs, {i for i, x in enumerate(order) if id(x) in whole})      # a page number that went up is no change to the page
    _all_there(prs, [it for it in items if not it.only_goes], len(order))
    save(deck)
    got.bare = _parts(deck, [(places[id(x)] + 1, it, area, dress) for x, _, it, area, _, dress, _ in made])
    return got


def recount(before, deck) -> int:
    """After slides were moved, copied or taken off by other means: the page numbers printed on them say where they stand now. How many changed."""
    from pptx import Presentation
    was, prs = Presentation(str(before)), Presentation(str(deck))
    stood = {x.get("id"): i for i, x in enumerate(was.slides._sldIdLst)}
    n, new_n = len(stood), len(prs.slides)
    look = _look(was)
    if look.shift is None or [x.get("id") for x in prs.slides._sldIdLst] == list(stood):
        return 0
    done, whole = 0, set()
    for i, (x, slide) in enumerate(zip(prs.slides._sldIdLst, prs.slides)):
        things, own = _things(slide), _as_written(slide)
        # a copy has a number of its own and shows the one of the slide it was made from
        at = next((k for k in ([stood[x.get("id")]] if x.get("id") in stood else range(n)) if _number_things(things, k, look.shift, look.size[1])), None)
        if at is not None and _count_on(things, at, i, new_n - n, look):
            done += 1
            whole |= {i} if own else set()
    if done:
        stamp(prs, whole)                             # a page number that changed is no change to the page
        prs.save(str(deck))
    return done


def _lists(look: Look, order: list, old: dict, places: dict) -> dict:
    """{old slide, its number now: [(title, page number there, page number now)]} of the slides that list others with their page numbers and are not
    right any more. Only what is read there counts: on two lines or more the title of another slide and the number that slide had."""
    H, by = look.size[1], look.shift[0] if look.shift is not None else 0
    titles = {i: t for i, t in _titles(look.pages, *look.size).items() if len(_plain(t.text)) >= 4}
    now = {old[id(x)]: places[id(x)] for x in order if id(x) in old}
    out = {}
    for i, page in enumerate(look.pages):
        rows: list = []
        for t in sorted((t for t in page if t.kind == "text" and t.text.strip()), key=lambda t: t.box[1] + t.box[3]):
            if rows and abs(rows[-1][0].box[1] + rows[-1][0].box[3] - t.box[1] - t.box[3]) < max(t.pt, 0.02 * H):
                rows[-1].append(t)
            else:
                rows.append([t])
        said = [(" ".join(t.text for t in r), _plain(" ".join(t.text for t in sorted(r, key=lambda t: t.box[0])))) for r in rows]
        hits = [(t.text, j) for j, t in titles.items() if j != i and any(
            _plain(t.text) in plain and str(j + 1 + by) in _INT.findall(text.translate(_DIGITS)) for text, plain in said)]
        stale = [(t, j + 1 + by, now[j] + 1 + by) for t, j in hits if j in now and now[j] != j]
        if len(hits) > 1 and i in now and (stale or len(order) != len(look.pages)):
            out[now[i] + 1] = stale
    return out


def _all_there(prs, items: list, n: int) -> None:
    """Before it is saved: every slide that was sent is in the deck once, and no two parts of the file have one name."""
    from meshpool_harness.pdf_deck import DeckError
    from meshpool_harness.said import say
    names = [_made(s._element.cSld.get("name") or "") for s in prs.slides]
    parts = [str(p.partname) for p in prs.part.package.iter_parts()]
    if len(names) != n or len(set(parts)) != len(parts) or any(sum(bool(m) and m.mark == it.mark for m in names) != 1 for it in items):
        raise DeckError(say("newslide.not_whole", "No slide was added, because the new slides did not all come out. The deck is as it was."), again=True)


def _said_everywhere(slide, look: Look, model: int | None, it: Item) -> list:
    """The lines of the other slides that the new one has too, without the page number. Which of them are about the figures of one slide
    ("EGP m") nobody can tell from the outside: they are named in the answer, and `leave_out` takes them off."""
    if model is None:
        return []
    off = {_plain(w) or w.strip() for w in it.without}
    things = _things(slide)
    numbers = {id(t) for t in _count_things(things, model, look)}
    out = []
    for t in things:
        said = " ".join(t.text.split())
        if not said or id(t) in numbers:
            continue
        if any((_plain(said) or said) == w or len(w) >= 12 and _plain(said).startswith(w) for w in off):      # a long line is also known by its beginning
            t.el.getparent().remove(t.el)
        elif said not in out and (_plain(said) or re.search(r"[$€£%]", said)):
            out.append(said)
    return out


def _renumber(things: list, was: int, now: int, total: int, new_total: int, before: bool = False) -> list:
    """Put the page number `now` where `was` stands, and the new total after it (before: in front of it). [(box, text before, text now)]"""
    hits = []
    for t in things:
        text = t.text
        found = list(_INT.finditer(text.translate(_DIGITS)))
        if not found or t.el.find(".//" + qn("a:fld")) is not None:
            continue
        swaps = {}
        if turned := before and _BOTH.fullmatch(text.translate(_DIGITS)) and [int(m[0]) for m in found] == [total, was]:
            swaps = {found[0].span(): new_total, found[1].span(): now}
        for k, m in enumerate(found[:2] if not turned else []):
            if int(m[0]) == total and k == 1 and _counts_pages(text[found[0].end():m.start()], text[m.end():]):
                swaps[m.span()] = new_total
            elif int(m[0]) == was and now not in swaps.values():
                swaps[m.span()] = now
        for (a, b), v in sorted(swaps.items(), reverse=True):
            digits = str(v).translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")) if re.search("[٠-٩]", text[a:b]) else str(v)
            text = text[:a] + digits + text[b:]
        if text != t.text:
            first, *rest = list(t.el.iter(qn("a:t")))
            first.text = text
            for r in rest:
                r.text = ""
            hits.append((t.box, t.text, text))
    return hits


def _bare(look: Look) -> Look:
    """A white page with dark words, in the deck's own fonts and colours where they can be read on it."""
    def dark(t):
        return replace(t, ink=t.ink if t.ink and contrast(t.ink, "FFFFFF") >= 4.5 else "222222") if t is not None else None
    L, T, R, B = look.area
    W, H = look.size
    L, R = min(L, 0.08 * W), max(R, 0.92 * W)
    return replace(look, title=dark(look.title), body=dark(look.body), under=dark(look.under), ground="FFFFFF", title_top=0.07 * H, title_span=(L, R, 0.21 * H),
                   area=(L, 0.24 * H, R, min(B, 0.92 * H)), hues=[c for c in look.hues if contrast(c, "FFFFFF") >= 2])


def _pictured(prs, source: tuple, page_no: list, look: Look, model: int, dress: Look, kept: dict, unseen: set) -> Look | None:
    """The look with the colour the picture has where the content goes; the picture itself is put into kept."""
    if model not in kept:
        pdf, last = source
        from meshpool_harness import deck_ground
        kept[model] = deck_ground.what_is_the_same(pdf, {i: i if last else page_no[i] for i in look.ordinary if (i not in unseen if last else page_no[i] is not None)}, look, model)
    if kept[model] is None:
        return None
    ground = kept[model][1]
    hues = [c for c in look.hues if contrast(c, ground) >= 1.5]
    return replace(dress, ground=ground, hues=hues or [c for t in (look.title, look.body) if t is not None and (c := t.ink) and contrast(c, ground) >= 1.5][:1])


def _blank(prs, look: Look, model: int | None, SO, how: str = SHAPES, ground: tuple | None = None):
    """A copy of the model slide with only the deck's frame left on it, behind the last slide."""
    if model is None or how == BARE:
        slide = prs.slides.add_slide(prs.slides[0].slide_layout if len(prs.slides) else prs.slide_layouts[0])
        for s in list(slide.shapes):
            s._element.getparent().remove(s._element)
        for t in _count_things(look.pages[model], model, look) if model is not None else []:
            if t.ink and contrast(t.ink, "FFFFFF") >= 3 and t.el.find(".//*[@" + qn("r:id") + "]") is None:
                slide.shapes._spTree.append(copy.deepcopy(t.el))
        return slide
    if how == PICTURE or model in look.borrowed:
        return _from_pieces(prs, look, model, ground if how == PICTURE else None)
    keep = [k for k, t in enumerate(look.pages[model]) if t.keep]
    # put at the end first: the slides before it keep their numbers
    SO._duplicate_slide(prs, {"slide": model + 1}, {})
    lst = prs.slides._sldIdLst
    x = lst[model + 1]
    lst.remove(x)
    lst.append(x)
    slide = prs.slides[len(lst) - 1]
    for k, t in enumerate(_things(slide)):
        if k not in keep:
            t.el.getparent().remove(t.el)
    slide._element.attrib.pop("show", None)           # the other slide is hidden, not the new one
    for el in [el for el in slide._element if el.tag in (qn("p:timing"), qn("p:transition"), f"{{{_MC}}}AlternateContent")]:
        slide._element.remove(el)
    if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
        slide.notes_slide.notes_text_frame.text = ""
    used = {v for e in slide._element.iter() for v in e.attrib.values()}
    for rid, rel in list(slide.part.rels.items()):    # nothing of the other slide's content stays in the file, a comment on it neither
        if rid not in used and rel.reltype not in (RT.SLIDE_LAYOUT, RT.NOTES_SLIDE):
            slide.part.rels.pop(rid)
    return slide


def _from_pieces(prs, look: Look, model: int, picture: tuple | None = None):
    """The frame of a page that is only a picture in this deck, from the same page in pieces. picture: what is behind the words, drawn by
    the PDF; then only the words come from the pieces."""
    import io
    of = look.borrowed.get(model) or prs.slides[model]
    slide = _blank(prs, look, None, None)
    if picture is not None:
        from meshpool_harness.pdf_deck import _as_picture
        data, *at = picture[0]
        _as_picture(slide, prs, (io.BytesIO(data.getvalue()), *at), "")
        slide.shapes[0].name = "Background"
    elif (ground := of._element.cSld.find(qn("p:bg"))) is not None:
        for old in slide._element.cSld.findall(qn("p:bg")):
            slide._element.cSld.remove(old)
        slide._element.cSld.insert(0, copy.deepcopy(ground))
    tree = slide.shapes._spTree
    for t in look.pages[model]:
        if t.keep and not (t.text.strip() and _unread(of)) and (picture is None or t.text.strip()):
            tree.append(copy.deepcopy(t.el))
    for e in list(slide._element.iter()):
        for k, v in list(e.attrib.items()):
            if k.startswith("{" + "http://schemas.openxmlformats.org/officeDocument/2006/relationships" + "}") and v in of.part.rels:
                rel = of.part.rels[v]
                if rel.reltype.endswith("/image") and not rel.is_external:
                    e.set(k, slide.part.get_or_add_image_part(io.BytesIO(rel.target_part.blob))[1])
                elif e.getparent() is not None:       # a link
                    e.getparent().remove(e)
    return slide


def _like(look: Look, model: int | None) -> Look:
    """The look of the slide that is copied: a deck can have white titles on some slides and gold ones on others."""
    if model not in look.titles:
        return look
    t = look.titles[model]
    alike = [i for i, u in look.titles.items() if (u.font, u.ink) == (t.font, t.ink) and i in look.bodies]
    b = look.bodies.get(model) or (look.bodies[min(alike, key=lambda i: abs(i - model))] if alike else look.body)
    return replace(look, title=t, body=b)


def _style(look: Look) -> tuple:
    """(title font, title ink, title size, bold, body font, body ink, body size)"""
    t, b = look.title, look.body
    dark = _lum(look.ground) < 0.3
    base = "FFFFFF" if dark else "222222"
    k = look.size[1] / 540
    bfont = (b.font if b is not None else "") or (t.font if t is not None else "") or "Arial"
    return ((t.font if t is not None else "") or bfont, (t.ink if t is not None else "") or base, t.pt if t is not None else 26 * k, t.bold if t is not None else True,
            bfont, (b.ink if b is not None else "") or base, min(b.pt, 24 * k) if b is not None and b.pt >= 11 * k else 14 * k)


def _fill(slide, it: Item, look: Look) -> dict:
    """The title, the text and the source; {"chart": box, "table": box} for what is put in afterwards."""
    from engines.forge import edits as E
    lang = _lang(it.words)
    tfont, tink, tpt, tbold, font, ink, pt = _style(look)
    L, T, R, B = look.area
    a, b, low = look.title_span
    k = look.size[1] / 540
    room = max(low - look.title_top, tpt * 1.3)
    most = 3 if b - a > 0.35 * look.size[0] else 10   # in a panel down one side a title has more lines
    size = _whole_words(it.title, b - a, tfont, tbold, tpt, max(12 * k, 0.72 * tpt))
    got = E.fit_text(it.title, (b - a) / 72, room / 72, tfont, tbold, size, max(12 * k, 0.72 * tpt), title=True) if size else None
    if got is None or not got["fits"] or got["lines"] > most:
        fit = int(len(it.title) * min(room / (got["height_in"] * 72), most / got["lines"]) * 0.9) if got else 0
        if fit < 20:                                  # a title like "Price holds at 12.4" has to fit; where it doesn't, the place is wrong and not the words
            raise NoRoom(f'The title "{it.title}" is too long for this deck\'s title place. Say it in fewer words.')
        raise Unclear(f'The title "{it.title}" is too long for this deck\'s title place. Say it in at most {fit} letters.')
    tall = got["height_in"] * 72
    top = min(look.title_top, max(4 * k, low - tall))
    T = max(T, min(top + tall + 0.02 * look.size[1], T + 0.2 * look.size[1]) if low > T - 0.02 * look.size[1] + 1 else T)
    _write(slide, (a, top, b, top + tall), [it.title], look, got["size_pt"], tink, tfont, tbold, look.side, name="Title")
    body = it.body
    if it.under and look.under is not None:
        u = look.under
        if not E.fit_text(it.under, (R - L) / 72, 1.3 * u.pt / 72, u.font or font, u.bold, u.pt, u.pt)["fits"]:
            raise Unclear(f'The subtitle of "{it.title}" is longer than one line. Shorten it.')
        _write(slide, (L, u.box[1], R, u.box[3]), [it.under], look, u.pt, u.ink, u.font or font, u.bold, look.side, like=u.rpr, name="Subtitle")
    elif it.under:                                    # this deck has no line there: it goes where its text goes
        body = [it.under, *it.body]
    if it.source:
        said = it.source if re.match(r"\s*(?:source|sources|المصدر|المصادر|مصدر)\b", it.source, re.I) else (
            {"ar": "المصدر: ", "fr": "Source : "}.get(lang, "Source: ") + it.source)
        spt = max(look.foot_pt, 9 * k)
        h = E.fit_text(said, (R - L) / 72, 99, font, False, spt, spt)["height_in"] * 72
        _write(slide, (L, B - h, R, B), [said], look, spt, mix(ink, look.ground, 0.2), font, anchor="b", name="Source")
        B -= h + 8 * k
    out: dict = {"words": (L, T, R, B)}
    wide, gap = R - L, 0.035 * look.size[0]
    main = [x for x in ("chart", "table") if getattr(it, x)]
    text = (L, T, R, B)
    if len(main) == 2 or main and body:
        cut = wide * (0.5 if len(main) == 2 else 0.6) - gap / 2
        first, second = ((R - cut, T, R, B), (L, T, R - cut - gap, B)) if look.rtl else ((L, T, L + cut, B), (L + cut + gap, T, R, B))
        out[main[0]] = first
        text = second
        if len(main) == 2:
            split = T + (B - T) * (0.6 if body else 1)
            out["table"], text = (second[0], T, second[2], split - (gap / 2 if body else 0)), (second[0], split + gap / 2, second[2], B)
    elif main:
        out[main[0]] = (L, T, R, B)
        if main[0] == "table" and len(it.table[0]) <= 2:
            out["table"] = (R - 0.62 * wide, T, R, B) if look.rtl else (L, T, L + 0.62 * wide, B)
    if body:
        inset = pt * 1.1 if look.bullet else 0
        size, h, fits = _fit(body, text[2] - text[0] - inset, text[3] - text[1], font, False, pt, min(pt, max(11 * k, 0.72 * pt)), 0.5)
        if not fits:
            n = sum(map(len, body))
            raise Unclear(f'The text of the slide "{it.title}" is too long: about {n} letters, and there is room for about {int(n * (text[3] - text[1]) / h * 0.95)}'
                          f"{' beside the ' + main[-1] if main else ''}. Shorten it, or make two slides of it.")
        _write(slide, (text[0], text[1], text[2], text[1] + h + 2), body, look, size, ink, font, bullet=look.bullet, gap=0.5 * size, name="Text")
    return out


def _parts(deck: Path, made: list) -> dict:
    """The native charts and tables, in the deck's font and colours. {slide: the parts of its chart that are too small for a label}"""
    from pptx import Presentation
    from engines.forge import edits as E
    names = []
    for at, it, area, look in made:
        k = look.size[1] / 540
        _, _, _, _, font, ink, pt = _style(look)
        for what in ("chart", "table"):
            if what not in area:
                continue
            x0, y0, x1, y1 = area[what]
            place = {"left": x0 / 72, "top": y0 / 72, "width": (x1 - x0) / 72, "height": (y1 - y0) / 72}
            if what == "chart":
                c = it.chart
                one = next(iter(c["series"])) if len(c["series"]) == 1 else ""
                r = E.add_chart(str(deck), at, c["kind"], c["categories"], c["series"], title=one, number_format=c["format"], alt_text=f"{it.title}. {one}".strip(), **place)
            else:
                r = E.add_table(str(deck), at, it.table, font=font, max_pt=min(14 * k, pt), **place)
                if not r["fits"]:
                    raise Unclear(f'The table of the slide "{it.title}" does not fit: {r["rows"]} rows. Send fewer rows or shorter cells, or make two slides of it.')
            names.append((at, r["shape"], what, it, look, area[what], font, ink, pt))
    small: dict = {}
    if not names:
        return small
    prs = Presentation(str(deck))
    slides = list(prs.slides)
    for at, name, what, it, look, box, font, ink, pt in names:
        shape = next(s for s in reversed(list(slides[at - 1].shapes)) if s.name == name and (s.has_chart if what == "chart" else s.has_table))
        if left := (_dress_chart if what == "chart" else _dress_table)(shape, it, look, box, font, ink, pt, look.size[1] / 540):
            small[at] = left
    prs.save(str(deck))
    return small


def _colours(look: Look, n: int, ink: str) -> list:
    base = look.hues or [look.title.ink if look.title is not None and look.title.ink and contrast(look.title.ink, look.ground) > 1.5 else ink]
    out = list(base)
    share = 0.35
    while len(out) < n:                               # lighter ones of the same
        out += [mix(c, look.ground, share) for c in base]
        share += 0.2
    return out[:n]


def _dress_chart(shape, it: Item, look: Look, box, font: str, ink: str, pt: float, k: float) -> list:
    from pptx.dml.color import RGBColor
    from pptx.enum.chart import XL_LABEL_POSITION, XL_TICK_LABEL_POSITION, XL_TICK_MARK
    from pptx.util import Pt
    ch, c = shape.chart, it.chart
    size = Pt(max(10 * k, min(12 * k, pt)))
    rgb = RGBColor.from_string
    latin, arabic = _faces(look, font)
    ch.font.size, ch.font.name, ch.font.color.rgb, ch.font.bold = size, latin, rgb(ink), False
    faint = mix(ink, look.ground, 0.6)
    if ch.has_title:
        r = ch.chart_title.text_frame.paragraphs[0].runs
        for x in r:
            x.font.size, x.font.bold, x.font.name, x.font.color.rgb = size, False, latin, rgb(ink)
        ch.chart_title.include_in_layout = False
    plot, series = ch.plots[0], list(ch.plots[0].series)
    round_ = c["kind"] in ("pie", "doughnut")
    points = sum(v is not None for vs in c["series"].values() for v in vs)
    stacked, line = c["kind"].startswith("stacked"), c["kind"] in ("line", "area")
    small: list = []
    labels = round_ or points <= (12 if not line else 8)
    if round_:
        for i, col in enumerate(_colours(look, len(c["categories"]), ink)):
            f = series[0].points[i].format
            f.fill.solid()
            f.fill.fore_color.rgb = rgb(col)
            f.line.color.rgb = rgb(look.ground)
    else:
        for s, col in zip(series, _colours(look, len(series), ink)):
            if c["kind"] == "line":
                s.format.line.color.rgb, s.format.line.width, s.smooth = rgb(col), Pt(2.25 * k), False
            else:
                s.format.fill.solid()
                s.format.fill.fore_color.rgb = rgb(col)
        va, ca = ch.value_axis, ch.category_axis
        va.has_major_gridlines = ca.has_major_gridlines = False
        va.major_tick_mark = ca.major_tick_mark = XL_TICK_MARK.NONE
        va.format.line.fill.background()
        ca.format.line.color.rgb = rgb(faint)
        ca.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        va.visible = not labels
        low = min((v for vs in c["series"].values() for v in vs if v is not None), default=0)
        if low >= 0 and c["kind"] != "line":
            va.minimum_scale = 0
        if c["kind"] == "bar" or c["kind"] == "stacked_bar":
            ca.reverse_order = True                   # the first one on top, as it was sent
        if hasattr(plot, "gap_width"):
            plot.gap_width = 120 if len(c["categories"]) <= 3 and len(series) == 1 else 70
    if labels:
        plot.has_data_labels = True
        d = plot.data_labels
        d.show_value, d.number_format, d.number_format_is_linked = True, c["format"], False
        d.font.size, d.font.name, d.font.color.rgb = size, latin, rgb(ink)
        if stacked:
            small = _label_the_parts(series, c, _colours(look, len(series), ink), box, size, latin)
        elif c["kind"] in ("area", "doughnut"):
            cols = _colours(look, max(len(series), 1), ink)
            d.font.color.rgb = rgb("FFFFFF" if contrast(cols[0], "FFFFFF") > 2.5 else "202020")
        elif c["kind"] == "line":
            d.position = XL_LABEL_POSITION.ABOVE
        else:
            d.position = XL_LABEL_POSITION.OUTSIDE_END
    for x in list(ch._chartSpace.iter(qn("a:latin"))):      # Arabic letters take the font named for them
        for tag in ("a:cs", "a:ea"):
            if x.getparent().find(qn(tag)) is None:
                e = copy.deepcopy(x)
                e.tag = qn(tag)
                e.set("typeface", arabic if tag == "a:cs" else latin)
                x.addnext(e) if tag == "a:ea" else x.getparent().append(e)
    return small


def _label_the_parts(series: list, c: dict, cols: list, box, size, font: str) -> list:
    """The labels inside the parts of a stacked chart, each in what can be read on its colour. A part that is thinner than its label gets none:
    -5 stood white on the axis line. What was left out: ["Fuel, Q2: -5"]."""
    from pptx.dml.color import RGBColor
    from pptx.oxml import parse_xml
    many = range(len(c["categories"]))
    rows = [[v or 0 for v in vs] for vs in c["series"].values()]
    whole = max(sum(max(r[i], 0) for r in rows) for i in many) - min(sum(min(r[i], 0) for r in rows) for i in many)
    flat = c["kind"] == "stacked_bar"
    room = 0.7 * (box[2] - box[0] if flat else box[3] - box[1])      # the axis words, the legend and the title take the rest
    left = []
    for s, col, (name, vs) in zip(series, cols, c["series"].items()):
        d = s.data_labels
        d.show_value, d.number_format, d.number_format_is_linked = True, c["format"], False
        d.font.size, d.font.name, d.font.color.rgb = size, font, RGBColor.from_string("FFFFFF" if contrast(col, "FFFFFF") > 2.5 else "202020")
        first = d._element[0]
        for i, v in enumerate(vs):
            needs = size.pt * (0.6 * len(f"{v:g}") + 0.6 if flat else 1.3) if v is not None else 0
            if v is not None and whole and abs(v) / whole * room < needs:
                first.addprevious(parse_xml(f'<c:dLbl xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:idx val="{i}"/><c:delete val="1"/></c:dLbl>'))
                if v:
                    left.append(f"{name}, {c['categories'][i]}: {v:g}")
    return left


def _dress_table(shape, it: Item, look: Look, box, font: str, ink: str, pt: float, k: float) -> None:
    from lxml import etree
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR
    from pptx.util import Pt
    t = shape.table
    pr = t._tbl.tblPr
    pr.set("bandRow", "0")
    style = pr.find(qn("a:tableStyleId"))
    if style is not None:
        style.text = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"      # no style, no lines
    if look.rtl:
        pr.set("rtl", "1")
    head = _colours(look, 1, ink)[0]
    on_head = next((c for c in ("FFFFFF", look.ground) if contrast(c, head) >= 3), None) or max((look.ground, ink, "202020"), key=lambda c: contrast(c, head))
    rows = len(t.rows)
    size = max((r.font.size or 0) for c in t.iter_cells() for p in c.text_frame.paragraphs for r in p.runs) / K
    tall = min(size * 2.5, (box[3] - box[1]) / rows)
    rule = mix(ink, look.ground, 0.75)
    for i, row in enumerate(t.rows):
        row.height = max(row.height, Pt(tall))
        for cell in row.cells:
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.margin_left = cell.margin_right = Pt(8 * k)
            if i == 0:
                cell.fill.solid()
                cell.fill.fore_color.rgb = RGBColor.from_string(head)
            else:
                cell.fill.background()
            tc = cell._tc.get_or_add_tcPr()
            for tag in ("a:lnB", "a:lnT", "a:lnR", "a:lnL"):      # said for each side: what isn't said is drawn black by LibreOffice
                ln = etree.Element(qn(tag))
                if tag == "a:lnB" and i or tag == "a:lnT" and i > 1:
                    ln.set("w", str(round(0.75 * K * k)))
                    etree.SubElement(etree.SubElement(ln, qn("a:solidFill")), qn("a:srgbClr")).set("val", rule)
                else:
                    ln.set("w", "0")
                    etree.SubElement(ln, qn("a:noFill"))
                tc.insert(0, ln)
            for p in cell.text_frame.paragraphs:
                if look.rtl:
                    p._p.get_or_add_pPr().set("rtl", "1")
                    p._p.get_or_add_pPr().set("algn", "r")
                for r in p.runs:
                    r.font.color.rgb = RGBColor.from_string(on_head if i == 0 else ink)
                    latin, arabic = _faces(look, font)
                    r.font.name = latin
                    if r._r.rPr.find(qn("a:cs")) is None:
                        etree.SubElement(r._r.rPr, qn("a:cs")).set("typeface", arabic if _AR.search(r.text) else latin)
    shape.height = sum(r.height for r in t.rows)


def prints(pdf, stuck: list) -> bool:
    """Whether one of these pages has its number printed at its top or bottom."""
    from meshpool_harness import pdfium_lock as PL
    with PL.document(pdf) as doc:
        for i, n in stuck:
            page = doc[i]
            tp = page.get_textpage()
            try:
                w, h = page.get_size()
                edge = tp.get_text_bounded(0, 0, w, 0.12 * h) + "\n" + tp.get_text_bounded(0, 0.9 * h, w, h)
                if str(n) in _INT.findall(edge.translate(_DIGITS)):
                    return True
            finally:
                tp.close()
                page.close()
    return False


# ---------------------------------------------------------------- a deck LibreOffice made from a PDF
def _is_box(sh) -> bool:
    """A plain rectangle, so cutting its frame cuts the shape itself."""
    from pptx.oxml.ns import qn
    path = sh._element.find(".//" + qn("a:path"))
    if path is None:
        return sh._element.find(".//" + qn("a:prstGeom")) is not None and sh._element.find(".//" + qn("a:prstGeom")).get("prst") == "rect"
    if path.find(qn("a:cubicBezTo")) is not None or path.find(qn("a:arcTo")) is not None or path.find(qn("a:quadBezTo")) is not None:
        return False
    w, h = int(path.get("w") or 0), int(path.get("h") or 0)
    pts = [(int(x.get("x")), int(x.get("y"))) for x in path.iter(qn("a:pt"))]
    return bool(w and h and len(pts) >= 4 and all(min(x, w - x) <= w / 500 and min(y, h - y) <= h / 500 for x, y in pts))


def tidy(deck: Path) -> None:
    """What goes a little past the edge of the slide is cut there, as the page of the PDF cut it; numbers of shapes are used once and
    every shape has a name. Nothing looks different. The check at the end of a turn read those as mistakes of the model and sent it
    to move the person's own shapes."""
    from pptx import Presentation
    from pptx.oxml.ns import qn
    prs = Presentation(str(deck))
    W, H = prs.slide_width, prs.slide_height
    for slide in prs.slides:
        for sh in slide.shapes:
            el = sh._element
            x, y, w, h = sh.left, sh.top, sh.width, sh.height
            if None in (x, y, w, h) or not w or not h:
                continue
            if sh.has_text_frame and sh.text_frame.text.strip():
                rows = [max([int(k.get("sz")) for k in q._p.iter(qn("a:rPr")) if k.get("sz")] or [0]) for q in sh.text_frame.paragraphs]
                body, turned = el.find(".//" + qn("a:bodyPr")), el.find(".//" + qn("a:xfrm"))
                if body is not None and body.get("anchor", "t") == "t" and turned is not None and not turned.get("rot"):
                    sh.height = max(h, min(round(sum(rows) * 127 * 1.3), H - y))      # as tall as its lines, not as its letters
                continue
            cut = (max(0, -x), max(0, -y), max(0, x + w - W), max(0, y + h - H))
            xfrm = el.find(".//" + qn("a:xfrm"))
            if not any(cut) or cut[0] + cut[2] >= w or cut[1] + cut[3] >= h or xfrm is None or any(xfrm.get(k) for k in ("rot", "flipH", "flipV")):
                continue
            if sh.shape_type == 13:
                a, b, c, d = sh.crop_left, sh.crop_top, sh.crop_right, sh.crop_bottom
                wide, tall = 1 - a - c, 1 - b - d      # the share of the picture that is shown
                sh.crop_left, sh.crop_top = a + wide * cut[0] / w, b + tall * cut[1] / h
                sh.crop_right, sh.crop_bottom = c + wide * cut[2] / w, d + tall * cut[3] / h
            elif not _is_box(sh) and max(cut) > 12700 / 4:
                continue
            sh.left, sh.top, sh.width, sh.height = x + cut[0], y + cut[1], w - cut[0] - cut[2], h - cut[1] - cut[3]
    for part in [*prs.slides, *prs.slide_masters, *(x for m in prs.slide_masters for x in m.slide_layouts)]:
        seen, named = set(), list(part._element.iter(qn("p:cNvPr")))
        top = max([int(e.get("id") or 0) for e in named] or [0])
        for e in named:
            if not int(e.get("id") or 0) or e.get("id") in seen:
                top += 1
                e.set("id", str(top))
            seen.add(e.get("id"))
            if not e.get("name"):
                e.set("name", ("Picture " if e.getparent().tag == qn("p:nvPicPr") else "Shape ") + e.get("id"))
    stamp(prs)
    prs.save(str(deck))


# ---------------------------------------------------------------- which PDF a deck came from
def _stands(slide) -> str:
    from lxml import etree
    return PAGE + hashlib.sha1(etree.tostring(slide._element.cSld.spTree, method="c14n", exclusive=True)).hexdigest()[:16]


def _name(slide) -> list:
    """[mark, its words when it was made, its words when the last PDF was made] of a slide, from its name."""
    return ((slide._element.cSld.get("name") or "") + "||").split("|")[:3]


def _texts(slide) -> list:
    """Every line on a slide as it is written, those of its tables, charts and diagrams too."""
    from lxml import etree
    p, t, v, r = qn("a:p"), qn("a:t"), qn("c:v"), qn("r:id")[:-2]

    def lines(root) -> list:
        return [(el.text or "") if el.tag == v else "".join(" " if x.tag != t else x.text or "" for x in el.iter(t, qn("a:br"))) for el in root.iter(p, v)]
    tree = slide._element.cSld.spTree
    out = lines(tree)
    for el in tree.iterfind(f".//{qn('a:graphicData')}/*"):
        for key, rid in el.attrib.items():
            if key.startswith(r):
                try:
                    out += lines(etree.fromstring(slide.part.related_part(rid).blob))
                except (KeyError, AttributeError, etree.XMLSyntaxError):      # a link, or a part that is no XML
                    pass
    return [" ".join(x.split()) for x in out if x.strip()]


def _short(*said) -> str:
    return hashlib.sha1("\n".join(map(str, said)).encode()).hexdigest()[:10]


def _drawn_things(slide) -> int:
    """How many pictures, charts, tables, lines and shapes without words are on it."""
    return sum(el.tag != qn("p:sp") or not any((t.text or "").strip() for t in el.iter(qn("a:t")))
               for el in slide._element.cSld.spTree.iter(qn("p:sp"), qn("p:pic"), qn("p:cxnSp"), qn("p:graphicFrame")))


def _brought(slide) -> Counter:
    """What a slide carries beside its words, shapes and notes, in plain words: its links, whatever else the file ties to it, how it comes and
    moves. add_slides puts none of it there, only a link of the deck's frame can come along. One rule for all kinds: what has no name here counts too."""
    out: Counter = Counter()
    rels, linked = slide.part.rels, set()
    for el in slide._element.iter(qn("a:hlinkClick"), qn("a:hlinkHover"), qn("a:hlinkMouseOver")):
        rid, action = el.get(qn("r:id")) or "", el.get("action") or ""
        linked.add(rid)
        if rid in rels and rels[rid].is_external:
            out[f"a link to {rels[rid].target_ref.rstrip('/')}"] += 1
        elif rid in rels or action and not action.endswith("//media"):      # that one is on every video
            out["a link to another slide" if rid in rels or "hlinkshowjump" in action else "a link"] += 1
    kinds: Counter = Counter()
    for rid, rel in rels.items():
        kind = rel.reltype.rsplit("/", 1)[-1]
        if rid in linked or kind in _PLAIN:
            continue
        if kind == "comments" and not rel.is_external:      # the older and the newer format: one element for each comment
            from lxml import etree
            try:
                kinds["comment"] += sum(etree.QName(c).localname == "cm" for c in etree.fromstring(rel.target_part.blob).iterchildren("*"))
            except etree.XMLSyntaxError:
                kinds["comment"] += 1
        else:
            kinds[next((name for start, name in _TIED if kind.lower().startswith(start)), f"something tied to it by another program ({kind})")] = 1
    out.update({f"{n} comment{'s' if n > 1 else ''}" if kind == "comment" else kind: 1 for kind, n in kinds.items() if n})
    # other programs write an empty one of both when they save
    if any(el.get("advTm") or el.get("advClick") in ("0", "false") or any(c.tag != qn("p:extLst") for c in el.iterchildren("*")) for el in slide._element.iter(qn("p:transition"))):
        out["a transition"] = 1
    if any(el.getparent().tag != qn("p:cMediaNode") for t in slide._element.iter(qn("p:timing")) for el in t.iter(qn("p:tgtEl"))):
        out["an animation"] = 1
    return out


_MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
# Not told: what add_slides makes itself, what is left over from a link, and the tags that some programs write on each slide they save
_PLAIN = ("slideLayout", "chart", "image", "notesSlide", "hyperlink", "slide", "tags")
_TIED = (("video", "a video or sound"), ("audio", "a video or sound"), ("media", "a video or sound"), ("diagram", "a diagram"), ("oleobject", "an embedded file"),
         ("package", "an embedded file"), ("vmldrawing", "an embedded file"), ("chart", "a chart"), ("customxml", "something drawn by hand"))


def _own(slide) -> str:
    return f"{_short(*_texts(slide))}.{_drawn_things(slide)}"


def _ties(slide) -> str:
    return _short(*sorted(_brought(slide).elements()))


def _as_written(slide) -> bool:
    """Whether the words and shapes of a slide are as they were made."""
    mark, own, _ = _name(slide)
    return ".".join(own.split(".")[:2]) == _own(slide) if mark.startswith(MARK) else mark == _stands(slide)


def _same(slide) -> bool:
    """Whether a slide is as it was made: a page of the PDF as the PDF had it, a slide of add_slides with what add_slides put on it, and nothing
    tied to it since. A slide made before that was written down has no third part: there _lost asks the new slide."""
    mark, own, _ = _name(slide)
    return _as_written(slide) and not (mark.startswith(MARK) and own.count(".") == 2 and own.split(".")[2] != _ties(slide))


def _unprinted(slides, pages: list | None) -> set:
    """The slides, from 0, whose words are not those their page of the PDF was made with. pages: of each slide its page in the person's own PDF;
    None: the PDF is the one made last. Never by a look at the two: that lets two letters pass, and "not" is three."""
    return {i for i, s in enumerate(slides) if _name(s)[2 if pages is None else 1] != _short(i if pages is None else pages[i], *_texts(s)) and (
        pages is None or pages[i] is not None)}


def _lost(was, now, it: Item, look: Look, at: int) -> list:
    """What a slide made here would lose when it is made again: nothing when it is as it was made, else all that is not in the new content."""
    mark, own, _ = _name(was)
    made, own = _made(mark), own.split(".")
    if made is None:
        return []
    # what is tied to the new one too came with the frame
    ties = [] if len(own) > 2 and own[2] == _ties(was) else [*(_brought(was) - _brought(now))]
    if _as_written(was):
        return ties

    def num(x: str):
        try:
            return float(x)
        except ValueError:
            return None
    chart = it.chart or {}
    new = [" ".join(str(x).split()).lower() for x in [*_texts(now), it.title, it.under, it.source, *it.body, *(c for r in it.table or [] for c in r), *it.without,
                                                      *chart.get("categories", ()), *chart.get("series", ())]]
    figures = {v for vs in chart.get("series", {}).values() for v in vs if v is not None}
    numbers = {" ".join(t.text.split()) for t in _count_things(_things(was), at, look)}
    out = []
    for x in dict.fromkeys(_texts(was)):
        whole = re.compile(rf"(?<!\w){re.escape(x.lower())}(?!\w)")
        if x not in numbers and num(x) not in figures and _sha(_plain(x) or x) != made.title and not any(whole.search(n) for n in new):
            out.append(f'"{x}"')
    more = _drawn_things(was) - int((own[1:] or [""])[0] or _drawn_things(was))
    return out + ([f"{more} picture{'s' if more > 1 else ''} or shape{'s' if more > 1 else ''} without words"] if more > 0 else []) + ties


def _keep_notes(was, now) -> None:
    """The speaker notes of a slide that is made again go over to the new one as they are: they are the person's, and add_slides writes none."""
    rels = now.part.rels
    for r in [r for r in was.part.rels.values() if r.reltype == RT.NOTES_SLIDE]:
        for old in [k for k, x in rels.items() if x.reltype == RT.NOTES_SLIDE]:
            rels.pop(old)
        now.part.relate_to(r.target_part, RT.NOTES_SLIDE)
        for back in r.target_part.rels.values():      # the notes name their slide: the old one would stay in the file by it
            if not back.is_external and back.target_part is was.part:
                back._target = now.part


def _lead_to(prs, was, now) -> None:
    """Whatever leads to the old slide leads to the new one (each a p:sldId): a link on another slide, the outline that is kept folded, a custom show, a
    section. Else it goes nowhere, or to the next slide that gets the number, and the old one stays in the file by it."""
    old, new = prs.part.related_part(was.rId), prs.part.related_part(now.rId)
    own = old.notes_slide.part if old.has_notes_slide else None
    for part in list(prs.part.package.iter_parts()):
        if part not in (prs.part, own):
            for rel in part.rels.values():
                if not rel.is_external and rel.target_part is old:
                    rel._target = new
    for el in list(prs.part._element.iter("*")):
        if el.get(qn("r:id")) == was.rId and el is not was:
            el.set(qn("r:id"), now.rId)
        if el.tag.endswith("}sldId") and el is not now and el is not was:      # of a section: PowerPoint names a slide there by its other number
            if el.get("id") == now.get("id"):
                el.getparent().remove(el)                 # put there with the slide it was copied from
            elif el.get("id") == was.get("id"):
                el.set("id", now.get("id"))


def stamp(prs, only=None) -> None:
    """Write on each slide what stands on it now, so a later look can tell what was made here, and the person's pages, from what was changed."""
    for i, s in enumerate(prs.slides):
        if only is None or i in only:
            mark, own, printed = _name(s)
            if mark.startswith(MARK):
                own = ".".join([_own(s), *(own.split(".")[2:] if own else [_ties(s)])])      # what somebody tied to it is not taken for ours
            else:
                mark = _stands(s)
                own = _short(i, *_texts(s)) if only is None else own      # its words in the person's PDF
            s._element.cSld.set("name", f"{mark}|{own}|{printed}")


def as_in_the_pdf(deck) -> set:
    """The numbers of the slides that are still the person's pages: what is wrong on them was so in their PDF. None in another deck."""
    if not origin(deck)[0]:
        return set()
    from pptx import Presentation
    return {i for i, s in enumerate(Presentation(str(deck)).slides, 1) if _name(s)[0].startswith(PAGE) and _same(s)}


def sha_of(p) -> str:
    try:
        return hashlib.sha1(Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def origin(deck) -> tuple:
    """(sha of the PDF it was made from, sha of the PDF made from it last), "" when there is none. Reads one small part."""
    import zipfile
    try:
        with zipfile.ZipFile(deck) as z:
            m = re.search(rf"{FROM}([0-9a-f]{{40}})(?::([0-9a-f]{{40}}))?".encode(), z.read("docProps/core.xml"))
        return (m[1].decode(), (m[2] or b"").decode()) if m else ("", "")
    except (OSError, KeyError, zipfile.BadZipFile):
        return "", ""


def stale(deck) -> str:
    """The sha of the PDF made from it before its last change, when that change has no PDF: it could not be written, or no slide is shown."""
    import zipfile
    try:
        with zipfile.ZipFile(deck) as z:
            m = re.search(rf"{FROM}[0-9a-f]{{40}}::([0-9a-f]{{40}})".encode(), z.read("docProps/core.xml"))
        return m[1].decode() if m else ""
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""


def mark_of(chat: str) -> str:
    """A chat as it is written into a deck: a short hash, "" for a run outside a chat."""
    return hashlib.sha1(chat.encode()).hexdigest()[:12] if chat else ""


def chat_of(deck) -> str:
    """The mark of the chat that made it, or added to it last; "" when there is none."""
    import zipfile
    try:
        with zipfile.ZipFile(deck) as z:
            m = re.search(rf"{FROM}[0-9a-f:]+#([0-9a-f]{{12}})".encode(), z.read("docProps/core.xml"))
        return m[1].decode() if m else ""
    except (OSError, KeyError, zipfile.BadZipFile):
        return ""


def remember(deck: Path, pdf_sha: str, made_sha: str = "", chat: str = "", older: str = "") -> None:
    """Write it into the file's own properties, and on each slide the words it has in this PDF. older: without a new PDF, the one that stands there still. The properties by hand: LibreOffice names that part in a way python-pptx doesn't know, and it
    would add a second one of the same name, which PowerPoint takes for a damaged file."""
    import io
    import zipfile

    from lxml import etree
    from pptx import Presentation
    prs = Presentation(str(deck))
    for i, s in enumerate(prs.slides):                    # what this PDF shows, and what a new slide has on it
        mark, own, printed = _name(s)
        s._element.cSld.set("name", f"{mark}|{own or (f'{_own(s)}.{_ties(s)}' if mark.startswith(MARK) else '')}|{(UNSEEN if _hidden(s) else _short(i, *_texts(s))) if made_sha else printed}")
    prs.save(str(deck))
    name, tag = "docProps/core.xml", "{http://purl.org/dc/elements/1.1/}identifier"
    data = Path(deck).read_bytes()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        infos = {i.filename: i for i in z.infolist()}     # one of each name
        if name not in infos:
            return
        root = etree.fromstring(z.read(name))
        el = root.find(tag)
        el = etree.SubElement(root, tag) if el is None else el
        el.text = f"{FROM}{pdf_sha}" + (f":{made_sha}" if made_sha else f"::{older}" if older else "") + (f"#{mark_of(chat)}" if chat else "")
        with zipfile.ZipFile(deck, "w", zipfile.ZIP_DEFLATED) as out:
            for n, i in infos.items():
                out.writestr(i, etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True) if n == name else z.read(i))


# ---------------------------------------------------------------- the PDF, and a look at what came out
def draw(deck, folder, ends=None, exe=None) -> Path:
    """The deck as a PDF; what LibreOffice would draw wrongly (a table read from the right, a bar under zero) is drawn from a copy."""
    from engines.forge.drawn_copy import drawn
    from meshpool_harness import pdf_deck as PD
    (to := Path(folder) / "copy").mkdir(exist_ok=True)
    return PD._office(drawn(_all_shown(deck, Path(folder) / "shown"), to), "pdf", "", ends, exe)


def _hidden(slide) -> bool:
    return slide._element.get("show") in ("0", "false")


def _all_shown(deck, folder: Path) -> Path:
    """The deck, or a copy of it in which no slide is hidden: LibreOffice leaves a hidden slide out of the PDF, and every page behind it was taken for the one before."""
    from pptx import Presentation
    prs = Presentation(str(deck))
    if not (hidden := [s for s in prs.slides if _hidden(s)]):
        return Path(deck)
    for s in hidden:
        s._element.attrib.pop("show")
    folder.mkdir(exist_ok=True)
    prs.save(str(folder / Path(deck).name))
    return folder / Path(deck).name


def every_page(pdf, deck, out: Path) -> Path:
    """The PDF made last time with an empty page for each slide that was hidden then, so page and slide have one number again. Such a page is always
    drawn from the deck (_unprinted). When the pages don't add up it is left as it is, and write_pdf sees that."""
    from pptx import Presentation
    from pypdf import PdfReader, PdfWriter
    slides = list(Presentation(str(deck)).slides)
    unseen = [i for i, s in enumerate(slides) if _name(s)[2] == UNSEEN]
    if not unseen:
        return Path(pdf)
    r = PdfReader(str(pdf))
    if len(r.pages) + len(unseen) != len(slides) or not r.pages:
        return Path(pdf)
    w, size = PdfWriter(clone_from=r), r.pages[0].mediabox
    for i in unseen:
        w.insert_blank_page(size.width, size.height, i)
    with open(out, "wb") as fh:
        w.write(fh)
    return Path(out)


def only_seen(pdf, hidden: list) -> str:
    """Take the pages of the hidden slides, from 1, off the PDF, with all that tells of them: their words and pictures, their bookmarks, their fields and
    articles, and what goes by page for the whole file: the tags for reading aloud and the names of the pages. "clean"; "unsure" when a page that stays
    can't be followed: it keeps all it had, and that can have come from a hidden one; "", and no file, when no page would be left."""
    import io

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import NameObject, NullObject

    from meshpool_harness import pdf_used
    w = PdfWriter(clone_from=PdfReader(str(pdf)))
    if len(hidden) >= len(w.pages):
        Path(pdf).unlink()
        return ""
    root = w._root_object
    for key in ("/StructTreeRoot", "/MarkInfo", "/PageLabels"):
        root.pop(NameObject(key), None)
    off, stay = [w.pages[n - 1] for n in hidden], [p for i, p in enumerate(w.pages, 1) if i not in hidden]
    gone = _forget_fields(root, off, stay) | _forget_articles(root, off, stay)
    for n in sorted(hidden, reverse=True):
        w.remove_page(n - 1)
    for n in {p.indirect_reference.idnum for p in off} | gone:
        w._objects[n - 1] = NullObject()                  # what led there leads nowhere
    _forget_places(root)
    missed = pdf_used.own_lists(stay, root["/AcroForm"] if "/AcroForm" in root else None)      # one list for all pages led to the hidden ones' pictures
    pdf_used.forget_common(root)
    got, clean = io.BytesIO(), io.BytesIO()
    w.write(got)
    PdfWriter(clone_from=PdfReader(got)).write(clean)     # copies only what can be reached: nothing of these pages stays in the file
    Path(pdf).write_bytes(clean.getvalue())
    return "unsure" if missed else "clean"


def _forget_fields(root, off: list, stay: list) -> set:
    """Take out of a PDF's form every field that no page shows when the pages `off` are gone; the numbers of the objects that go. A form that can't be
    followed goes whole: the fields on the other pages keep their look."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    def on(pages) -> set:
        return {getattr(a, "idnum", 0) for p in pages for a in (p["/Annots"].get_object() if "/Annots" in p else [])} - {0}
    shown, kept = on(stay), {p.indirect_reference.idnum for p in stay}
    gone, seen = on(off) - shown, set()
    form = root["/AcroForm"].get_object() if "/AcroForm" in root else None
    if form is None:
        return gone

    def stays(ref, deep=0) -> bool:
        n, one = getattr(ref, "idnum", 0), ref.get_object()
        if not isinstance(one, DictionaryObject) or deep > 40 or n and n in seen:
            raise ValueError("a form that can't be followed")
        seen.add(n)
        kids = list(one["/Kids"].get_object()) if "/Kids" in one else []
        left = [k for k in kids if stays(k, deep + 1)]
        if left and len(left) < len(kids):
            one[NameObject("/Kids")] = ArrayObject(left)
            if all("/T" in k.get_object() for k in left):        # fields of their own: what the one above says, they say themselves
                for key in ("/V", "/DV", "/RV", "/TU"):
                    if key in one:
                        value = one.pop(NameObject(key))
                        for k in left:
                            if key != "/TU" and key not in k.get_object():
                                k.get_object()[NameObject(key)] = value
        if left or n not in gone and (n in shown or "/P" in one and getattr(one.raw_get("/P"), "idnum", 0) in kept):
            return True
        gone.add(n)
        return False
    try:
        form[NameObject("/Fields")] = ArrayObject([f for f in form["/Fields"].get_object() if stays(f)] if "/Fields" in form else [])
        for key in ("/XFA", "/CO"):                       # the whole form once more, and the order it is worked out in
            form.pop(NameObject(key), None)
    except Exception:  # noqa: BLE001 - whatever is odd about it, what was hidden must not stay
        root.pop(NameObject("/AcroForm"))
        for p in stay:
            for a in p["/Annots"].get_object() if "/Annots" in p else []:
                if a.get_object().get("/Subtype") == "/Widget":
                    a.get_object().pop(NameObject("/Parent"), None)
    return gone - {0}


def _forget_articles(root, off: list, stay: list) -> set:
    """Take out of a PDF the articles (a text to be read on from page to page) that stand on one of the pages `off`, with their titles; the numbers of the
    objects that go. All of them, when one can't be followed."""
    from pypdf.generic import ArrayObject, NameObject
    if "/Threads" not in root:
        for p in stay:                                    # a piece leads to its article, listed or not
            p.pop(NameObject("/B"), None)
        return set()
    hidden, gone, left = {p.indirect_reference.idnum for p in off}, set(), []
    try:
        for ref in root["/Threads"].get_object():
            one, pieces = ref.get_object(), {}
            at = one.raw_get("/F")
            while at.idnum not in pieces:
                piece = at.get_object()
                pieces[at.idnum], at = piece.raw_get("/P").idnum, piece.raw_get("/N") if "/N" in piece else at
            if hidden & set(pieces.values()):
                gone |= {ref.idnum, *pieces}
                if "/I" in one and hasattr(one.raw_get("/I"), "idnum"):
                    gone.add(one.raw_get("/I").idnum)
            else:
                left.append(ref)
    except Exception:  # noqa: BLE001 - whatever is odd about it, what was hidden must not stay
        left = []
    if left:
        root[NameObject("/Threads")] = ArrayObject(left)
    else:
        root.pop(NameObject("/Threads"))
    for p in stay:
        pieces = [b for b in p["/B"].get_object() if b.idnum not in gone] if left and "/B" in p else []
        p.pop(NameObject("/B"), None)
        if pieces:
            p[NameObject("/B")] = ArrayObject(pieces)
    return gone


def _forget_places(root) -> None:
    """Take out the bookmarks and the named places of a PDF that lead to a page which is no longer there."""
    from pypdf.generic import ArrayObject, NameObject, NullObject, NumberObject
    named: dict = {}

    def solid(x):
        x = x.get_object() if x is not None else None
        return None if isinstance(x, NullObject) else x

    def nowhere(to) -> bool:
        to = solid(to)
        if isinstance(to, (str, bytes)):
            return named.get(str(to), False)
        if isinstance(to, dict):
            to = solid(to.get("/D"))
        return isinstance(to, list) and bool(to) and solid(to[0]) is None

    def places(node, deep=0) -> None:                 # a tree of [name, place, name, place, ...]
        if (node := solid(node)) is None or deep > 20:
            return
        if (pairs := solid(node.get("/Names"))) is not None:
            left = ArrayObject()
            for k in range(0, len(pairs) - 1, 2):
                named[str(solid(pairs[k]))] = gone = nowhere(pairs[k + 1])
                left += [] if gone else pairs[k:k + 2]
            node[NameObject("/Names")] = left
        for kid in solid(node.get("/Kids")) or []:
            places(kid, deep + 1)

    def marks(parent, seen: set) -> list:
        """The bookmarks under this one that stay; those under one that goes take its place."""
        out, at = [], parent.raw_get("/First") if "/First" in parent else None
        while at is not None and at.idnum not in seen:
            seen.add(at.idnum)
            one = at.get_object()
            under, after = marks(one, seen), one.raw_get("/Next") if "/Next" in one else None
            to = one.get("/Dest") if "/Dest" in one else (solid(one.get("/A")) or {}).get("/D")
            if to is not None and nowhere(to):
                out += under
            else:
                hang(one, under)
                out.append(at)
            at = after
        return out

    def hang(parent, kids: list) -> None:
        for key in ("/First", "/Last", "/Count"):
            was = parent.pop(NameObject(key), None)
        if kids:
            parent[NameObject("/First")], parent[NameObject("/Last")] = kids[0], kids[-1]
            parent[NameObject("/Count")] = NumberObject(-len(kids) if was is not None and was < 0 else len(kids))
        for k, x in enumerate(kids):
            one = x.get_object()
            one[NameObject("/Parent")] = parent.indirect_reference
            for key, other in (("/Prev", kids[k - 1] if k else None), ("/Next", kids[k + 1] if k + 1 < len(kids) else None)):
                one.pop(NameObject(key), None)
                if other is not None:
                    one[NameObject(key)] = other
    if (old := solid(root.get("/Dests"))) is not None:
        for k in list(old):
            named[str(k)] = nowhere(old.raw_get(k))
            if named[str(k)]:
                old.pop(NameObject(k))
    if (names := solid(root.get("/Names"))) is not None:
        places(names.get("/Dests"))
    if (top := solid(root.get("/Outlines"))) is not None:
        hang(top, marks(top, set()))


def reordered(pdf, order: list, out: Path) -> Path:
    """The PDF with its pages in this order: the one made last time, after a slide of it went to another place."""
    import ctypes

    import pypdfium2.raw as raw

    from meshpool_harness import pdfium_lock as PL
    want = [x for x in order if x is not None]
    if want == sorted(want):
        return Path(pdf)
    with PL.document(pdf) as doc:
        if sorted(want) != list(range(len(doc))):
            return Path(pdf)
        now = list(range(len(doc)))
        for at, x in enumerate(want):
            if now[at] != x:
                was = now.index(x)
                if not raw.FPDF_MovePages(doc.raw, (ctypes.c_int * 1)(was), 1, at):
                    return Path(pdf)
                now.insert(at, now.pop(was))
        with open(out, "wb") as fh:
            doc.save(fh)
    return out


def _links_off(d, taken: list) -> list:
    """Take the links to other pages off the pages that are taken out of a PDF: a link brings the whole page it leads to. [(page, note, page it leads to, how)]"""
    from pypdf.generic import IndirectObject, NameObject
    pages, out = {p.indirect_reference.idnum: i for i, p in enumerate(d.pages)}, []
    for at in taken:
        for k, note in enumerate(d.pages[at]["/Annots"] if "/Annots" in d.pages[at] else []):
            note = note.get_object()
            to = note["/Dest"] if "/Dest" in note else note["/A"].get("/D") if "/A" in note else None
            to = to.get_object() if to is not None else None
            if isinstance(to, list) and to and isinstance(to[0], IndirectObject) and to[0].idnum in pages:
                out.append((at, k, pages[to[0].idnum], to[1:]))
                for key in ("/Dest", "/A"):
                    note.pop(NameObject(key), None)
    return out


def write_pdf(pdf, new_deck, got: Added, out, plan: list | None = None, go_on=lambda: None) -> bool:
    """The person's PDF with the new pages in it; False when its pages are not the deck's any more. new_deck: the whole new deck
    as a PDF, a page for each slide. Of a page whose number went up only the number is written again; where the PDF's font can't do
    that, and where the person changed the slide, the page is taken from the deck, with no more than it uses itself: LibreOffice gives
    all pages one list, and with it every picture of the deck came along each time."""
    import io

    from pypdf import PdfReader, PdfWriter
    from pypdf.generic import ArrayObject, NameObject

    from meshpool_harness import pdf_used
    plan = plan or got.plan
    d = PdfReader(str(new_deck))
    todo = {page: got.numbers[at] for at, (kind, page) in enumerate(plan) if kind == "number" and at in got.numbers}
    got.redrawn = [at + 1 for at, (k, _) in enumerate(plan) if k != "new" and at + 1 not in got.places]
    done, base = _numbered(pdf, todo, Path(out).with_name(f".{Path(out).name}.numbers"), go_on) if todo else (set(), Path(pdf))
    try:
        r = PdfReader(str(base))
        if r.is_encrypted:
            r.decrypt("")
        if [p for k, p in plan if k != "new"] != list(range(len(r.pages))) or len(d.pages) != len(plan):
            return False
        w = PdfWriter(clone_from=r)
        pdf_used.own_lists([d.pages[at] for at, (kind, page) in enumerate(plan) if kind != "old" and page not in done])
        links = _links_off(d, [at for at, (kind, _) in enumerate(plan) if kind == "new"])
        for at, (kind, page) in enumerate(plan):
            go_on()
            if kind == "new":
                w.insert_page(d.pages[at], at)
            elif kind != "old" and page not in done:      # the page itself stays, so bookmarks and links to it still work
                to, new = w.pages[at], d.pages[at]
                for key in ("/Contents", "/Resources", "/MediaBox"):
                    to[NameObject(key)] = (new.raw_get(key) if key in new else new.mediabox).clone(w)
                for key in ("/CropBox", "/TrimBox", "/BleedBox", "/ArtBox", "/Rotate", "/StructParents", "/Thumb"):
                    to.pop(NameObject(key), None)
        for at, k, to, how in links:                      # they lead to the page in this file
            w.pages[at]["/Annots"][k].get_object()[NameObject("/Dest")] = ArrayObject([w.pages[to].indirect_reference, *how])
        for key in ("/PageLabels", "/Perms"):             # labels by page would be one off; a seal on the old file isn't one on this
            w._root_object.pop(NameObject(key), None)
        whole = io.BytesIO()
        w.write(whole)
        with open(out, "wb") as fh:                      # once more, with only what can be reached: what the redrawn pages showed before goes
            PdfWriter(clone_from=PdfReader(whole)).write(fh)
        got.redrawn = [at + 1 for at, (k, page) in enumerate(plan) if k not in ("new", "old") and page not in done and at + 1 not in got.places]
        return True
    finally:
        if base != Path(pdf):
            base.unlink(missing_ok=True)


def _said(o, tp) -> str:
    import ctypes

    import pypdfium2.raw as raw
    n = raw.FPDFTextObj_GetText(o.raw, tp.raw, None, 0)
    buf = ctypes.create_string_buffer(n + 2)
    raw.FPDFTextObj_GetText(o.raw, tp.raw, ctypes.cast(buf, ctypes.POINTER(raw.FPDF_WCHAR)), n)
    return buf.raw[:n].decode("utf-16-le", "replace").rstrip("\0")


def _face(o, known: dict) -> tuple:
    """(which font it is, whether the file holds it). By the font's own bytes: PDFium leaves the tag of a font that has only some letters
    off its name ("LiberationSans" for "CAAAAA+LiberationSans"), and two pages can each have some letters of one font.
    known: the fonts of this page that were asked for, by their place in memory."""
    import ctypes

    import pypdfium2.raw as raw
    font = raw.FPDFTextObj_GetFont(o.raw)
    at = ctypes.cast(font, ctypes.c_void_p).value
    if at not in known:
        size = ctypes.c_size_t()
        if raw.FPDFFont_GetIsEmbedded(font) == 1 and raw.FPDFFont_GetFontData(font, None, 0, size) and size.value:
            buf = (ctypes.c_uint8 * size.value)()
            raw.FPDFFont_GetFontData(font, buf, size.value, size)
            known[at] = hashlib.sha1(bytes(buf)).hexdigest(), True
        else:
            name = ctypes.create_string_buffer(256)
            raw.FPDFFont_GetBaseFontName(font, name, 256)
            known[at] = name.value.decode("latin-1"), raw.FPDFFont_GetIsEmbedded(font) != 0
    return known[at]


def _numbered(pdf, todo: dict, out: Path, go_on) -> tuple:
    """(pages done, the PDF with their numbers written again). The letters of a page are not drawn again, so it looks as it did,
    also where this computer lacks its fonts. A font in a PDF often has only the letters that were used, and draws an empty box
    for another: a digit that is nowhere in the file in that font isn't written, and the page isn't done here."""
    import ctypes

    import numpy as np
    import pypdfium2 as P
    import pypdfium2.raw as raw

    from meshpool_harness import pdfium_lock as PL
    done: set = set()
    with PL.LOCK:
        doc = P.PdfDocument(Path(pdf).read_bytes())
        try:
            seen: dict = defaultdict(set)
            for i in range(len(doc)):
                go_on()
                page, fonts = doc[i], {}
                tp = page.get_textpage()
                for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1):
                    seen[_face(o, fonts)] |= set(re.findall(r"[0-9٠-٩]", _said(o, tp)))
                tp.close()
                page.close()
            for i, changes in todo.items():
                go_on()
                page = doc[i]
                before = PL.page_array(page, scale=1).astype(int)
                tp = page.get_textpage()
                hits, fonts = [], {}
                for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1):
                    t = _said(o, tp)
                    new = next((b for _, a, b in changes if a.strip() == t.strip()), None)
                    face = _face(o, fonts) if new else ("", False)
                    if new and (not face[1] or set(re.findall(r"[0-9٠-٩]", new)) <= seen[face]):
                        hits.append((o, t.replace(t.strip(), new.strip()), PL.obj_bounds(o)))
                tp.close()
                high = page.get_height()
                hits = [h for h in hits if h[2][3] <= 0.16 * high or h[2][1] >= 0.84 * high] if not page.get_rotation() else []
                if len(hits) != len(changes):
                    page.close()
                    continue
                for o, new, _ in hits:
                    buf = ctypes.create_string_buffer((new + "\0").encode("utf-16-le"))
                    raw.FPDFText_SetText(o.raw, ctypes.cast(buf, raw.FPDF_WIDESTRING))
                ok = raw.FPDFPage_GenerateContent(page.raw)
                page.close()
                page = doc[i]                         # read again, as a reader will
                after = PL.page_array(page, scale=1).astype(int)
                tp = page.get_textpage()
                there = [_said(o, tp).strip() for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=1)]
                tp.close()
                page.close()
                off = np.abs(after - before).max(2) > 12
                for _, _, b in hits:
                    x0, y0, x1, y1 = int(b[0]) - 12, int(high - b[3]) - 3, int(b[2]) + 13, int(high - b[1]) + 4
                    inked = off[max(0, y0):y1, max(0, x0):x1]
                    ok = ok and inked.any()
                    inked[:] = False
                if not ok or off.any() or any(b.strip() not in there for _, _, b in changes):
                    return set(), Path(pdf)           # this file isn't one to write into: take the pages from the deck
                done.add(i)
            if not done:
                return done, Path(pdf)
            with open(out, "wb") as fh:
                doc.save(fh, flags=raw.FPDF_REMOVE_SECURITY)
            return done, out
        except (OSError, ValueError, RuntimeError) as e:
            from meshpool_harness.docread import swallowed
            swallowed(e, "deck_add._numbered")
            return set(), Path(pdf)
        finally:
            doc.close()


def _masked(d, boxes: list, k: float):
    """The page without its number, for a comparison."""
    from PIL import ImageDraw
    from meshpool_harness.pdf_deck import Drawn
    im = d.image.copy()
    out = [x for x in d.lines if not any(x.box[0] < b[2] and x.box[2] > b[0] and x.box[1] < b[3] and x.box[3] > b[1] for b in boxes)]
    for b in boxes:
        ImageDraw.Draw(im).rectangle(b, fill=(128, 128, 128))
    figures = [x for x in d.figures if not any(x.box[0] < b[2] and x.box[2] > b[0] and x.box[1] < b[3] and x.box[3] > b[1] for b in boxes)]
    return Drawn(im, out, d.only_picture, d.wordless, Counter("".join(x.text for x in out)), figures)


def others_differ(was: bytes, deck, pdf, page, got: Added, plan: list) -> list | None:
    """The slides, from 1, of which something else than the page number says other words than before, in the deck or in the PDF; None when it
    could not be compared. was: the deck before, pdf: the PDF before (None: there was none), page: the new one."""
    import io

    from pptx import Presentation

    from meshpool_harness import pdfium_lock as PL

    def words(text: str) -> Counter:
        return Counter(re.sub(r"(?<!\S)/|/(?!\S)", " / ", text).split())      # "2 6/" is how PDFium reads a page number in pieces

    def same(a: Counter, b: Counter, at: int) -> bool:
        numbers = [(words(x), words(y)) for _, x, y in got.numbers.get(at, [])]
        return a == b or not (a - b) - sum((x for x, _ in numbers), Counter()) and not (b - a) - sum((y for _, y in numbers), Counter())
    try:
        old, new = ([words("\n".join(t.text for t in _things(s))) for s in Presentation(f).slides] for f in (io.BytesIO(was), str(deck)))
        out = {at + 1 for at, k in enumerate(got.order) if at + 1 not in got.places and not same(old[k], new[at], at)}
        if pdf is not None:
            texts = []
            for f in (pdf, page):
                with PL.document(f) as doc:
                    texts.append([])
                    for i in range(len(doc)):
                        tp = doc[i].get_textpage()
                        texts[-1].append(words(tp.get_text_range()))
                        tp.close()
            if len(texts[1]) != len(plan):
                return None
            out |= {at + 1 for at, (kind, k) in enumerate(plan) if kind != "new" and at + 1 not in [*got.places, *got.redrawn] and not same(texts[0][k], texts[1][at], at)}
        return sorted(out)
    except Exception as e:  # noqa: BLE001 - then nothing is said about the other slides
        from meshpool_harness.docread import swallowed
        swallowed(e, "deck_add.others_differ")
        return None


def totals_off(pdf, got: Added) -> list:
    """The slides, from 1, that say how many there are and don't say how many there are now, and the new ones that don't say it where the others do.
    Read from the finished PDF, where a page that is a picture in the deck has its words too."""
    from meshpool_harness import pdfium_lock as PL
    said = []
    with PL.document(pdf) as doc:
        for i in range(len(doc)):
            page = doc[i]
            tp = page.get_textpage()
            try:
                w, h = page.get_size()
                edges = [tp.get_text_bounded(0, 0, w, 0.16 * h), tp.get_text_bounded(0, 0.88 * h, w, h)]
            finally:
                tp.close()
                page.close()
            pairs = set()
            for text in edges:
                bits = re.split(r"(\d+)", " ".join(text.translate(_DIGITS).split()))      # words, figure, words, figure, words
                for k in range(1, len(bits) - 2, 2):
                    a, sign, b, after = *bits[k:k + 3], "".join(bits[k + 3:])
                    if len(re.sub(r"\W", "", sign)) <= 5 and (sign.strip() and _counts_pages(sign, after) or re.match(r"\s*/", after) or re.search(r"/\s*$", bits[k - 1])):
                        pairs |= {(int(a), int(b)), (int(b), int(a))}
            said.append(pairs)
    now = len(said)
    before = sum(x is not None for x in got.order)
    if now != len(got.order) or now == before:
        return []
    best: dict = {}
    for by in (0, -1, -2):                            # the cover, and what is before it, may not be counted
        for total in {before, before + by}:
            hits = {}                                 # slide from 0: whether it says how many there are now
            for at, was in enumerate(got.order):
                own = {k + 1 + by for k in (at, was) if k is not None}      # a number that didn't go up is still a page number
                says = {b for a, b in said[at] if a in own and b in (total, total + now - before)}
                if says:
                    hits[at] = total + now - before in says
            if len(hits) > len(best) and len(hits) >= max(2, 0.5 * now):
                best = hits
    if best:
        best = {**{n - 1: False for n in got.places if n not in got.again}, **best}
    return [at + 1 for at in sorted(best) if not best[at]]


def plan_on_last(got: Added) -> list:
    """The plan when the pages come from the PDF made last time, not from the person's first one: the slides added then are pages of it."""
    out, page = [], 0
    for at in range(len(got.plan)):
        if at + 1 in got.places and at + 1 not in got.again:
            out.append(("new", 0))
        else:
            out.append(("drawn" if at + 1 in got.again else "number" if at in got.numbers else "old", page))
            page += 1
    return out


def check(pdf, drawn, got: Added, trust: bool, go_on=lambda: None) -> tuple:
    """({new slide: what a reader would see wrong}, plan); got.off: those that need another ground, not other words. An old page that no longer looks like the PDF's, because the person
    changed its slide, is taken from the deck. trust: the deck was made a moment ago and compared then."""
    from meshpool_harness import pdf_deck as PD, pdfium_lock as PL
    faults, plan, numbers = {}, list(got.plan), {at: [c[0] for c in cs] for at, cs in got.numbers.items()}
    new = PL.checkout(drawn)
    old = PL.checkout(pdf) if pdf else None
    try:
        with PL.LOCK:
            shown = [PD._shown(old[i]) for i in range(len(old))] if old is not None and not trust else []
        size, fits = PD._fits(shown) if shown else ((0, 0), [])
        for at, (kind, page) in enumerate(plan):
            go_on()
            if at + 1 in got.places:
                with PL.LOCK:
                    s, f = PD._fits([PD._shown(new[at])])
                    now = PD._draw(new[at], f[0], s)
                    area = got.areas.get(at + 1, {}).get("words")
                    like = [PD._draw(new[i], f[0], s) for i in got.models.get(at + 1, []) if i < len(new)]
                why = _unlike_the_others(now, like, area, PD.LONG / max(s)) or _hard_to_read(now, got.lines.get(at + 1, []) + [t for _, was, t in got.numbers.get(at, []) for t in (was, t)])
                if why:
                    got.off.append(at + 1)
                if why := why or _seen(now, got.titles.get(at + 1, "")):
                    faults[at + 1] = why
            elif kind != "new" and at + 1 in got.changed:
                plan[at] = ("drawn", page)
            elif kind != "new" and page < len(fits):
                with PL.LOCK:
                    s, f = PD._fits([PD._shown(new[at])])
                    a, b = PD._draw(old[page], fits[page], size), PD._draw(new[at], f[0], s)
                k = PD.LONG / max(size)
                boxes = [tuple(v * k + o for v, o in zip(x, (-3, -3, 9, 3))) for x in numbers.get(at, [])]
                if a.lines and not b.lines:           # the slide is a picture of this page: it has no words to compare
                    a, b = (PD.Drawn(x.image, [], signs=Counter()) for x in (a, b))
                if PD.compare(*((_masked(a, boxes, k), _masked(b, boxes, k)) if boxes else (a, b))):
                    plan[at] = ("drawn", page)
    finally:
        PL.checkin(new)
        if old is not None:
            PL.checkin(old)
    return faults, plan


def _unlike_the_others(now, others: list, area: tuple | None, k: float) -> str:
    """Whether the ground of the new slide is the one of the slides beside it. What is the same on all of those must be on the new one too,
    around the content and, where nothing is written, behind it."""
    import numpy as np
    pages = [np.asarray(o.image).astype(np.int16) for o in others if o.image.size == now.image.size]
    if not pages:
        return ""
    new = np.asarray(now.image).astype(np.int16)
    same = np.max(pages, axis=0) - np.min(pages, axis=0)
    same = same.max(2) <= 12
    if len(pages) == 1:                               # nobody can tell ground from content on one page: only its rim is compared
        rim = max(4, round(0.02 * min(new.shape[:2])))
        same[rim:-rim, rim:-rim] = False
    for x in now.lines:
        same[max(0, int(x.box[1]) - 4):int(x.box[3]) + 5, max(0, int(x.box[0]) - 4):int(x.box[2]) + 5] = False
    off = np.abs(new - pages[0]).max(2) > 40
    inside = np.zeros(same.shape, bool)
    if area is not None:
        L, T, R, B = (round(v * k) for v in area)
        inside[max(0, T):max(0, B), max(0, L):max(0, R)] = True
    for part, most in ((same & ~inside, 0.04), (same & inside, 0.75)):      # a chart or a table covers much of the inside
        if part.sum() > 0.01 * part.size and (off & part).sum() > most * part.sum():
            return "what is behind the words does not look like that of the other slides"
    return ""


def _hard_to_read(d, theirs=()) -> str:
    """Pale words on a pale ground, of those written new: the lines the other slides have too (theirs) are as pale there."""
    import numpy as np

    from meshpool_harness import pdf_deck as PD
    image, theirs = np.asarray(d.image), [PD._letters(t) for t in theirs]
    for x in d.lines:
        if len(x.text) > 2 and not any(x.text in t for t in theirs) and x.tall >= 6 and (seen := PD._ink(image, [x])):
            part = image[PD._around([x], image.shape)].reshape(-1, 3).astype(np.int16)
            far = np.abs(part - seen[0]).max(1)
            ink = part[far >= max(1, 0.9 * far.max())].mean(0)
            if contrast(*("".join(f"{int(v):02X}" for v in c) for c in (ink, seen[0]))) < 1.6:
                return "some words can hardly be told from what is behind them"
    return ""


def _seen(d, title: str = "") -> str:
    """What is wrong on the drawn slide: words over each other, off the page, or a word of the title in two lines."""
    W, H = d.image.size
    lines = [x for x in d.lines if len(x.text) > 0]
    if any(x.box[0] < -2 or x.box[1] < -2 or x.box[2] > W + 2 or x.box[3] > H + 2 for x in lines):
        return "some words run off the slide"
    for i, a in enumerate(lines):
        for b in lines[i + 1:]:
            w, h = min(a.box[2], b.box[2]) - max(a.box[0], b.box[0]), min(a.box[3], b.box[3]) - max(a.box[1], b.box[1])
            if w > 4 and h > 0.45 * min(a.tall, b.tall) and w > 0.15 * min(a.box[2] - a.box[0], b.box[2] - b.box[0]):
                return "some words stand over each other"
    rows: dict = defaultdict(list)
    for x in lines:
        at = next((y for y in rows if abs(y - (x.box[1] + x.box[3]) / 2) < 0.4 * x.tall), (x.box[1] + x.box[3]) / 2)
        rows[at].append(x)
    said = ["".join(x.text for x in sorted(r, key=lambda x: x.box[0])) for r in rows.values()]
    for w in re.findall(r"[A-Za-z0-9]{3,}", title):
        if not any(w in x for x in said) and any(x.endswith(w[:k]) and y.startswith(w[k:]) for k in range(1, len(w)) for x in said for y in said if x is not y):
            return "a word of the title is broken in the middle"
    return ""
