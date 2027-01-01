"""Rows, columns and sheets that moved, moved in the file's own XML: the steps `xl_refs.moves` noted, done once more on the parts of the original.

The workbook in memory has moved already, but openpyxl knows only a part of what a file holds. Here every place that names a cell is moved by the rules of
xl_refs (Map, _move, _area), so there is one set of rules: cells, merges, colour rules, drop-downs, links, names, charts, and what openpyxl drops: sparklines, the
colour rules and drop-downs of Excel 2010, text boxes, form controls, comments with replies, slicers, custom views, protected ranges, pivot tables.

    steps = Steps(moves)                     what happened, as one map
    did = replay(k, steps)                   k: xl_package.Package, changed in place
    did.anew, did.names                      cells and names whose result can be another one, because what they read grew, shrank or went
    did.said                                 what went with the lines that were deleted, for the person

What can't be moved safely raises CantMove: the file is then saved the way it was before there was a saver."""
from __future__ import annotations

import re
from html import unescape
from types import SimpleNamespace
from typing import NamedTuple
from xml.sax.saxutils import escape

from openpyxl.utils import get_column_letter

from meshpool_harness import xl_package as PK
from meshpool_harness import xl_refs as XR

BROKEN = XR.BROKEN


class CantMove(Exception):
    """str(e) says what stands in the way."""


class Did(NamedTuple):
    anew: dict                    # {sheet: {(row, column)}}
    names: set
    said: list


# ------------------------------------------------------------------------------------------------ what happened, as one map
class Place:
    """Where the rows and columns of one sheet are now."""

    def __init__(self, title: str):
        self.was = self.title = title
        self.maps: list = []
        self._one: dict = {"row": {}, "col": {}}

    def moves(self, axis: str = "") -> bool:
        return any(not axis or m.axis == axis for m in self.maps)

    def one(self, axis: str, i: int):
        """The row or column i now, None when it is gone."""
        got = self._one[axis]
        if i not in got:
            to = i
            for m in self.maps:
                if m.axis == axis and to is not None:
                    to = m.one(to)
            got[i] = to
        return got[i]

    def cell(self, r: int, c: int):
        r, c = self.one("row", r), self.one("col", c)
        return (r, c) if r and c else None

    def area(self, ref: str):
        """A1:B4 (or several with spaces between) now, None when all of it is gone."""
        for m in self.maps:
            if ref is None:
                break
            ref = XR._area(ref, m)
        return ref

    def anchor(self, start: tuple, end: tuple | None, how: str = "oneCell") -> tuple:
        """((row, column), (row, column) or None) of a drawing's corners now, counted from 0 as the file does. how: "twoCell" moves and stretches with its cells,
        "oneCell" moves and keeps its size, "absolute" stays."""
        def spot(x):
            return SimpleNamespace(row=x[0], col=x[1]) if x else None
        d = SimpleNamespace(anchor=SimpleNamespace(_from=spot(start), to=spot(end), editAs=how))
        for m in self.maps:
            XR._move_drawing(d, m)
        a = d.anchor
        return (a._from.row, a._from.col), (a.to.row, a.to.col) if a.to else None


class Steps:
    def __init__(self, moves, titles):
        """moves: Moved, ("rename", old, new) and ("sheet", title), in order; titles: the sheets of the file as it was."""
        self.places = {t: Place(t) for t in titles}
        self.steps, self.gone, order = [], [], list(titles)
        now = {t.casefold(): t for t in titles}                      # the name a sheet has at this point: the one it had in the file
        for s in moves:
            if isinstance(s, XR.Moved):
                if s.sheet.casefold() in now:
                    m = XR.Map(s.axis, s.at, s.n)
                    self.places[now[s.sheet.casefold()]].maps.append(m)
                    self.steps.append(("move", s.sheet, m))
            elif s[0] == "rename":
                if s[1].casefold() in now:
                    was = now.pop(s[1].casefold())
                    now[s[2].casefold()] = was
                    self.places[was].title = s[2]
                    self.steps.append(s)
                order = [s[2] if XR._same(t, s[1]) else t for t in order]
            elif s[1].casefold() in now:                             # taken out; one that is new holds nothing here yet
                self.gone.append(now.pop(s[1].casefold()))
                self.steps.append(("drop", s[1], list(order)))
                order = [t for t in order if not XR._same(t, s[1])]
            else:
                order.append(s[1])
        # how a text may write the sheets that something happened to
        names = {x.casefold() for s in self.steps for x in s[1:3] if isinstance(x, str)}
        self._names = [n.replace("'", "''") for n in names]
        self.moved = {t for p in self.places.values() if p.maps for t in (p.was.casefold(), p.title.casefold())} | {s[1].casefold() for s in self.steps if s[0] != "rename"}

    def __bool__(self) -> bool:
        return bool(self.steps)

    def touches(self, text: str, host=None) -> bool:
        """Whether the text can name a cell that moved, or a sheet with another name."""
        if host and host.casefold() in self.moved:
            return True
        low = text.casefold()
        return any(n in low for n in self._names)

    def text(self, text: str, host=None, sqref: str | None = None) -> str:
        """What a text (a formula, a name, a link) reads now. host: the sheet it stands on, by its name in the file. sqref: the cells a colour rule or a
        drop-down covers there; rows and columns without a $ count from the first of them."""
        if not self.touches(text, host):
            return text
        for s in self.steps:
            if s[0] == "rename":
                text = XR._resheet(text, s[1], s[2])
                host = s[2] if host and XR._same(host, s[1]) else host
                continue
            if s[0] == "drop":
                text = XR._resheet(text, s[1], None, s[2])
                continue
            _, sheet, m = s
            tops = None
            if sqref and host and XR._same(host, sheet):
                tops, sqref = XR.tops(sqref, m), XR._area(sqref, m)
            text = XR._move(text, host, sheet, m, tops)
        return text

    def anew(self, old: str, new: str, host=None) -> bool:
        """Whether a formula that read `old` and reads `new` can give another figure: what it reads grew, shrank or went, or it counts rows and columns."""
        if _COUNTS.search(new):
            return True
        a, b = [], []
        for text, out in ((old, a), (new, b)):
            for m in XR._REFS.finditer(text):
                if m["skip"]:
                    continue
                if m["cols"] or m["w1"] or str(XR.LAST["row"]) in m[0] or "XFD" in m[0]:
                    if (XR._sheet_of(m) or host or "").casefold() in self.moved:
                        return True                                  # the whole column: what went out of it is not seen by its length
                    out.append(m["cols"] or f"{m['w1']}:{m['w2']}")
                elif m["r2"]:
                    out.append((int(m["r2"]) - int(m["r1"]), XR._number(m["c2"]) - XR._number(m["c1"])))
                else:
                    out.append(0)
        return a != b


_ADDRESS = re.compile(r'\sr="[A-Z]+\d+"')
_COUNTS = re.compile(r"(?<![\w.])(?:ROW|COLUMN|CELL|FORMULATEXT|SHEET)\s*\(", re.I)


# ------------------------------------------------------------------------------------------------ the parts of the file
# every element and attribute that holds a formula or a place in the file, outside a sheet's own cells
_TEXTS = re.compile(r"<((?:[\w.-]+:)?(?:f|formula|formula1|formula2|definedName|calculatedColumnFormula|totalsRowFormula|FmlaLink|FmlaRange|FmlaPict|FmlaTxbx|FmlaGroup))(\s[^<>]*)?(?<!/)>([^<]+)</\1>")
_HELD = re.compile(r"""(\s(?:textlink|fmlaLink|fmlaRange|fmlaPict|fmlaTxbx|fmlaGroup|listFillRange|linkedCell|location)=)("[^"<]*"|'[^'<]*')""")
_CFVO = re.compile(r'<(?:[\w.-]+:)?cfvo\b[^<>]*\btype="formula"[^<>]*>')
_POINTS = re.compile(r"xl/(?:(?:worksheets|chartsheets|charts|drawings|ctrlProps|tables|macrosheets|dialogsheets|pivotTables)/[^/]+\.(?:xml|vml)|pivotCache/pivotCacheDefinition[^/]*\.xml|connections\.xml)$", re.I)
# parts that hold no place in a sheet, or only words
_QUIET = re.compile(r"(?:\[Content_Types\]\.xml|.*\.rels|docProps/.*|xl/(?:theme|media|embeddings|printerSettings|persons|slicers|slicerCaches|timelines|timelineCaches|queryTables|externalLinks|richData|model|activeX|"
                    r"comments|threadedComments|pivotCache|webextensions)/.*|xl/(?:styles|sharedStrings|metadata|calcChain|comments[^/]*)\.xml|xl/vba[^/]*)$", re.I)
_SHAPES = re.compile(r"<((?:[\w.-]+:)?)(twoCellAnchor|oneCellAnchor)(\s[^<>]*)?>(.*?)</\1\2>", re.S)
_CONTROL = re.compile(r"<((?:[\w.-]+:)?)anchor(\s[^<>]*)?>(.*?)</\1anchor>", re.S)


def _swap(new: str, was: str, raw: str, quoted: bool = False) -> str:
    """`new` as it is written into the XML; the text that was there when nothing changed."""
    return raw if new == was else PK.quote(new) if quoted else escape(new)


def _texts(xml: str, fn) -> str:
    """Every formula and place of a part through fn(text), which are not in a sheet's cells."""
    def el(m):
        was = unescape(m[3])
        return f"<{m[1]}{m[2] or ''}>{_swap(fn(was), was, m[3])}</{m[1]}>"
    return _held(_TEXTS.sub(el, xml), fn)


def _held(xml: str, fn) -> str:
    def at(m):
        raw = m[2][1:-1]
        was = unescape(raw)
        return f"{m[1]}{m[2][0]}{_swap(fn(was), was, raw, True)}{m[2][0]}" if raw else m[0]

    def cfvo(m):
        return re.sub(r'(\sval=")([^"]*)', lambda v: v[1] + _swap(fn(unescape(v[2])), unescape(v[2]), v[2], True), m[0])
    return _CFVO.sub(cfvo, _HELD.sub(at, xml))


def _corners(xml: str, place: Place, how: str) -> str:
    """The from and to of a drawing's anchor."""
    found = {}
    for side in ("from", "to"):
        m = re.search(rf"<((?:[\w.-]+:)?){side}>(.*?)</\1{side}>", xml, re.S)
        at = {k: re.search(rf"(<(?:[\w.-]+:)?{k}>\s*)(\d+)", m[2]) for k in ("row", "col")} if m else {}
        if m and all(at.values()):
            found[side] = m, at
    if "from" not in found:
        return xml
    now = place.anchor(*((int(found[s][1]["row"][2]), int(found[s][1]["col"][2])) if s in found else None for s in ("from", "to")), how)
    for side, to in reversed(list(zip(("from", "to"), now, strict=True))):
        if side in found:
            m, at = found[side]
            inside = m[2]
            for k, v in sorted(zip(("row", "col"), to, strict=True), key=lambda x: -at[x[0]].start()):
                inside = inside[:at[k].start(2)] + str(v) + inside[at[k].end(2):]
            xml = xml[:m.start(2)] + inside + xml[m.end(2):]
    return xml


def _each(xml: str, name: str, attr: str, fn) -> str:
    """Each element of this name, one after the other: its attribute through fn(value), the element taken out when that gives None."""
    def one(m):
        tag = m[0][:m.end(2) - m.start()]
        was = PK.attrs(tag).get(attr)
        if was is None:
            return m[0]
        new = fn(was)
        return "" if new is None else m[0] if new == was else PK.with_attr(tag, attr, new) + m[0][len(tag):]
    return re.sub(rf"<((?:[\w.-]+:)?){name}(?=[\s/>])([^<>]*)(?:(?<=/)>|>.*?</\1{name}>)", one, xml, flags=re.S)


def _counted(xml: str) -> str:
    """The element with its count right, "" when nothing is in it any more."""
    n = len(PK.children(xml))
    if not n:
        return ""
    a, b = PK.root(xml)
    tag = xml[a:b]
    return xml[:a] + (PK.with_attr(tag, "count", n) if "count" in PK.attrs(tag) else tag) + xml[b:]


def replay(k: PK.Package, steps: Steps) -> Did:
    did = Did({}, set(), [])
    if not steps:
        return did
    if steps.moved and any(n.lower().startswith("xl/revisions/") for n in k.names()):
        raise CantMove("the workbook is shared the old way and keeps a list of each change in it")
    if steps.gone:
        _sheets_gone(k, steps)
    host, sheets = {}, k.sheets()
    for s in sheets:                                                 # which sheet a drawing, a control or a comment belongs to
        todo = [s["part"]]
        while todo:
            part = todo.pop()
            if part not in host and part in k:
                host[part] = s["name"]
                todo += [r.to for r in k.related(part).values() if not r.external and not re.match(r"xl/(?:worksheets|pivotCache|slicerCaches)/", r.to)]
    for s in sheets:
        if s["part"] in k and s["kind"] == "worksheet":
            _Sheet(k, steps, s["name"], s["part"], did).run()
    for part in sorted(k.names(), key=lambda n: n.lower().startswith("xl/drawings/")):          # drawings last: a chart with nothing left to show takes its frame along
        if part == k.book or part in {s["part"] for s in sheets if s["kind"] == "worksheet"}:
            continue
        home = host.get(part)
        place = steps.places.get(home) if home else None
        if re.match(r"xl/(?:comments[^/]*|threadedComments/[^/]*|comments/[^/]*)\.xml$", part, re.I):
            if place and place.maps:
                xml = k.text(part)
                k.write(part, _each(xml, "threadedComment" if "<threadedComment" in xml or ":threadedComment" in xml else "comment", "ref", place.area))
        elif part.endswith(".rels"):
            _links(k, part, steps, host)
        elif _POINTS.match(part):
            _part(k, part, steps, home, place, did)
        elif part.lower() == "xl/volatiledependencies.xml":
            _live(k, part, sheets, steps)
        elif not _QUIET.match(part) and part.lower().endswith((".xml", ".vml")) and steps.moved:
            _unknown(k, part, steps)
    _book(k, steps, did)
    if steps.moved and (chain := k.one(k.book, "calcChain")):        # the order Excel calculates in names every cell; it makes a new one when there is none
        k.unrelate(k.book, chain)
        k.remove(chain)
    return did


def _sheets_gone(k, steps: Steps) -> None:
    """Sheets that were deleted go with the parts only they lead to. A slicer or a timeline works on a table and is written down in the workbook as well: with
    one of those on the sheet the edit goes the old way."""
    sheets = k.sheets()
    dead = {s["name"]: (i, s) for i, s in enumerate(sheets) if s["name"] in steps.gone}
    caches = "".join(k.text(n) for n in k.names() if re.match(r"xl/(?:slicercaches|timelinecaches)/[^/]*\.xml$", n, re.I))
    for name, (_, s) in dead.items():
        rels = k.related(s["part"]).values()
        if any(r.kind in ("slicer", "timeline") for r in rels):
            raise CantMove(f"there is a slicer or a timeline on {name}, which was deleted")
        for r in rels:
            xml = k.text(r.to) if r.kind == "table" and r.to in k else ""
            number = PK.attrs(xml[slice(*PK.root(xml))]).get("id") if xml else None
            if number and re.search(rf"""\stableId=["']{number}["']""", caches):
                raise CantMove(f"a slicer filters a table on {name}, which was deleted")
        if any(r.kind == "pivotTable" for r in rels) and re.search(rf"""\stabId=["']{s["sheetId"]}["']""", caches):
            raise CantMove(f"a slicer filters a pivot table on {name}, which was deleted")
        k.unrelate(k.book, s["part"])
        _with_its_own(k, s["part"])
    xml = k.text(k.book)
    left, where = [s for s in sheets if s["name"] not in dead], {i for i, _ in dead.values()}
    at = lambda i: max(0, min(i - sum(j < i for j in where), len(left) - 1))  # noqa: E731

    def name(m):
        i = PK.attrs(m[1]).get("localSheetId")
        if i is None:
            return m[0]
        return "" if int(i) in where else PK.with_attr(m[1], "localSheetId", at(int(i))) + m[0][len(m[1]):]
    xml = re.sub(r"(<((?:[\w.-]+:)?)definedName(?:\s[^<>]*)>)[^<]*</\2definedName>", name, xml)
    xml = re.sub(r"<(?:[\w.-]+:)?sheet\s[^<>]*>", lambda m: "" if PK.attrs(m[0]).get("name") in dead and "sheetId" in PK.attrs(m[0]) else m[0], xml)

    def view(m):
        tag = m[0]
        for a in ("activeTab", "firstSheet"):
            if (i := PK.attrs(tag).get(a)) is not None:
                tag = PK.with_attr(tag, a, at(int(i)))
        if PK.attrs(tag).get("activeSheetId") in {s["sheetId"] for _, s in dead.values()}:
            tag = PK.with_attr(tag, "activeSheetId", left[0]["sheetId"])
        return tag
    k.write(k.book, re.sub(r"<(?:[\w.-]+:)?(?:workbookView|customWorkbookView)\s[^<>]*>", view, xml))


def _with_its_own(k, part: str) -> None:
    """The part goes, and what no other part leads to any more."""
    own = {r.to for r in k.related(part).values() if not r.external and r.to in k}
    remove(k, part)
    for x in own:
        others = (n.replace("/_rels/", "/")[:-5] for n in k.names() if n.endswith(".rels") and "/_rels/" in n)
        if x in k and x != k.book and not any(r.to == x and not r.external for n in others for r in k.related(n).values()):
            _with_its_own(k, x)


def _unknown(k, part: str, steps: Steps) -> None:
    text = unescape(k.read(part).decode("utf-8", "replace"))
    for t in {t for p in steps.places.values() if p.maps or p.was in steps.gone for t in (p.was, p.title)}:
        if re.search(rf"(?<!\w){re.escape(t)}'?!\$?[A-Z]{{1,3}}\$?\d", text, re.I):
            raise CantMove(f"a part of the file that meshpool doesn't know ({part}) names cells on {t}")


def _links(k, rels: str, steps: Steps, host: dict) -> None:
    """Links to a place in this workbook that are written as an address: #Model!A5."""
    xml = k.text(rels)
    if '"#' not in xml:
        return
    folder, _, name = rels.rpartition("/_rels/")
    home = host.get(f"{folder}/{name[:-5]}")
    k.write(rels, re.sub(r'(\sTarget="#)([^"]*)', lambda m: m[1] + _swap(steps.text(unescape(m[2]), home), unescape(m[2]), m[2], True), xml))


def _live(k, part: str, sheets: list, steps: Steps) -> None:
    """The cells that take a live price."""
    by_id = {s["sheetId"]: steps.places[s["name"]] for s in sheets if s["name"] in steps.places}

    def one(m):
        a = PK.attrs(m[0])
        place = by_id.get(a.get("s"))
        new = place.area(a["r"]) if place and "r" in a else a.get("r")
        return "" if new is None else PK.with_attr(m[0], "r", new)
    if steps.moved:
        k.write(part, re.sub(r"<(?:[\w.-]+:)?tr\s[^<>]*/>", one, k.text(part)))


def _part(k, part: str, steps: Steps, home, place, did: Did) -> None:
    xml = was = k.text(part)
    fn = lambda text: steps.text(text, home)  # noqa: E731
    low = part.lower()
    if low.startswith("xl/charts/"):
        k.write(part, _chart(xml, fn, lambda a, b: steps.anew(a, b, home)))
        return
    if low.startswith("xl/pivotcache/"):
        def source(m):
            a = PK.attrs(m[0])
            sheet = next((t for t in steps.places if XR._same(t, a.get("sheet"))), None)
            if sheet is None or a.get("id") or a.get("r:id"):        # of another workbook
                return m[0]
            tag = PK.with_attr(m[0], "ref", steps.places[sheet].area(a["ref"]) or a["ref"]) if a.get("ref") else m[0]
            return PK.with_attr(tag, "sheet", steps.places[sheet].title)
        xml = re.sub(r"<(?:[\w.-]+:)?(?:worksheetSource|rangeSet)\s[^<>]*>", source, xml)
    elif low.startswith("xl/pivottables/"):
        if place and place.maps:
            xml = re.sub(r"<(?:[\w.-]+:)?location\s[^<>]*>", lambda m: PK.with_attr(m[0], "ref", place.area(r) or r) if (r := PK.attrs(m[0]).get("ref")) else m[0], xml)
    elif low == "xl/connections.xml":
        xml = re.sub(r'(\scell=")([^"]*)', lambda m: m[1] + _swap(fn(unescape(m[2])), unescape(m[2]), m[2], True), xml)
    elif low.endswith(".vml"):
        xml = _vml(xml, fn, place, _fixed_controls(k, home, steps))
    else:
        xml = _texts(xml, fn)
        if place and place.maps:
            if low.startswith("xl/drawings/"):
                xml = _SHAPES.sub(lambda m: _corners(m[0], place, PK.attrs(m[3] or "").get("editAs", "twoCell")), xml)
                if xml != was:
                    xml = _charts_gone(k, part, xml)
            elif low.startswith("xl/tables/"):
                xml = _each(xml, "singleXmlCell", "r", place.area)
    k.write(part, xml)


def _fixed_controls(k, home, steps: Steps) -> set:
    """The numbers of the form controls that stay where they are on the page."""
    part = k.sheet_part(home) or k.sheet_part(steps.places[home].title) if home in steps.places else ""
    if not part or "<" not in (xml := PK.split_cells(k.text(part))[2]):
        return set()
    out = set()
    for m in re.finditer(r"<((?:[\w.-]+:)?)control(\s[^<>]*)>(.*?)</\1control>", xml, re.S):
        a = _CONTROL.search(m[3])
        if a and not _goes_along(a[2]):
            out.add(PK.attrs(m[2]).get("shapeId"))
    return out


def _goes_along(attrs: str | None) -> bool:
    a = PK.attrs(attrs or "")
    return any(a.get(x) in ("1", "true") for x in ("moveWithCells", "sizeWithCells"))


def _vml(xml: str, fn, place, fixed: set) -> str:
    """The old drawing of a sheet: the boxes of its comments and its form controls."""
    def shape(m):
        text, data = m[0], re.search(r"<((?:[\w.-]+:)?)ClientData\s[^<>]*>(.*?)</\1ClientData>", m[0], re.S)
        if not data:
            return text
        inside = _texts(data[2], fn)
        if place and place.maps:
            row, col = (re.search(rf"(<(?:[\w.-]+:)?{x}>\s*)(\d+)", inside) for x in ("Row", "Column"))
            if row and col:
                now = place.cell(int(row[2]) + 1, int(col[2]) + 1)
                if now is None:
                    return ""                                        # the box of a comment that went with its cell
                inside = re.sub(r"(<(?:[\w.-]+:)?Row>\s*)\d+", rf"\g<1>{now[0] - 1}", inside)
                inside = re.sub(r"(<(?:[\w.-]+:)?Column>\s*)\d+", rf"\g<1>{now[1] - 1}", inside)
            number = re.search(r'\sid="[^"]*?_s(\d+)"', text)

            def anchor(a):
                n = [int(x) for x in re.findall(r"-?\d+", a[2])]
                if len(n) != 8 or number and number[1] in fixed:
                    return a[0]
                (n[2], n[0]), (n[6], n[4]) = place.anchor((n[2], n[0]), (n[6], n[4]))
                return a[1] + ", ".join(map(str, n)) + a[3]
            inside = re.sub(r"(<(?:[\w.-]+:)?Anchor>)([^<]*)(<)", anchor, inside)
        return text[:data.start(2)] + inside + text[data.end(2):]
    return re.sub(r"<((?:[\w.-]+:)?)shape(?=[\s>])[^<>]*>.*?</\1shape>", shape, xml, flags=re.S)


# ------------------------------------------------------------------------------------------------ charts
_REF = r"<((?:[\w.-]+:)?)({})>(.*?)</\1\2>"


def _chart(xml: str, fn, other_figures) -> str:
    """A chart's ranges through fn(text). The figures it keeps of them stay when it reads the same cells in another place; when other_figures(old, new) says there
    are more or fewer of them, they go, and who opens the file reads the cells. A series whose values were deleted goes, as in the workbook in memory."""
    def text(raw):
        t = unescape(raw)
        new = fn(t)
        return new, _swap(new, t, raw), other_figures(t, new)

    def ref(m):                                                      # numRef, strRef, multiLvlStrRef: one text and its figures
        f = re.search(r"(<((?:[\w.-]+:)?)f(?:\s[^<>]*)?>)([^<]*)(</\2f>)", m[3])
        if not f:
            return m[0]
        _, raw, other = text(f[3])
        rest = m[3][f.end():]
        if other:
            rest = re.sub(r"<((?:[\w.-]+:)?)(numCache|strCache|multiLvlStrCache)>.*?</\1\2>", "", rest, flags=re.S)
        return f"<{m[1]}{m[2]}>{m[3][:f.start()]}{f[1]}{raw}{f[4]}{rest}</{m[1]}{m[2]}>"

    def dim(m):                                                      # the charts of Excel 2016 keep theirs beside the text
        inside = re.sub(r"(<((?:[\w.-]+:)?)f(?:\s[^<>]*)?>)([^<]*)(</\2f>)", lambda f: f[1] + text(f[3])[1] + f[4], m[4])
        if any(text(f)[2] for f in re.findall(r"<(?:[\w.-]+:)?f(?:\s[^<>]*)?>([^<]*)<", m[4])):
            inside = re.sub(r"<((?:[\w.-]+:)?)lvl(?=[\s>])[^<>]*?(?:/>|>.*?</\1lvl>)", "", inside, flags=re.S)
        return f"<{m[1]}{m[2]}{m[3] or ''}>{inside}</{m[1]}{m[2]}>"
    done = re.sub(_REF.format("numRef|strRef|multiLvlStrRef"), ref, xml, flags=re.S)
    done = re.sub(r"<((?:[\w.-]+:)?)(strDim|numDim)(\s[^<>]*)?>(.*?)</\1\2>", dim, done, flags=re.S)
    seen = [m.span() for m in re.finditer(_REF.format("numRef|strRef|multiLvlStrRef"), done, re.S)] + [m.span() for m in re.finditer(r"<((?:[\w.-]+:)?)(strDim|numDim)(?:\s[^<>]*)?>.*?</\1\2>", done, re.S)]

    def rest(m):                                                     # the labels taken from cells, the ranges behind a filter
        return m[0] if any(a <= m.start() < b for a, b in seen) and m[1].rpartition(":")[2] == "f" else f"<{m[1]}{m[2] or ''}>{text(m[3])[1]}</{m[1]}>"
    done = re.sub(r"<((?:[\w.-]+:)?(?:f|sqref))(\s[^<>]*)?>([^<]+)</\1>", rest, done)
    return _series_gone(xml, done) if done != xml and BROKEN in done else done


_SER = re.compile(r"<((?:[\w.-]+:)?)ser>(.*?)</\1ser>", re.S)


def _series_gone(was: str, now: str) -> str:
    """Out goes a series whose values are gone, and a name or labels that are gone; what was so before stays as it was."""
    old = [m[0] for m in _SER.finditer(was)]
    for m, before in reversed(list(zip(_SER.finditer(now), old, strict=True))):
        inside = m[2]

        def dead(name, text):
            x = re.search(rf"<((?:[\w.-]+:)?){name}(?=[\s>]).*?</\1{name}>", text, re.S)
            f = re.search(r"<(?:[\w.-]+:)?f(?:\s[^<>]*)?>([^<]*)<", x[0]) if x else None
            return x if f and BROKEN in f[1] else None
        if any(dead(n, inside) and not dead(n, before) for n in ("val", "yVal")):
            now = now[:m.start()] + now[m.end():]
            continue
        for n in ("tx", "cat", "xVal"):
            if (x := dead(n, inside)) is not None:
                inside = inside.replace(x[0], "", 1)
        now = now[:m.start(2)] + inside + now[m.end(2):]
    return now


def _charts_gone(k, drawing: str, xml: str) -> str:
    """The frames of charts in which no series is left, and their parts."""
    for rid, r in k.related(drawing).items():
        if r.kind != "chart" or r.to not in k or _SER.search(k.text(r.to)) or not re.search(r"<(?:[\w.-]+:)?plotArea", k.text(r.to)):
            continue
        frame = next((m for m in _SHAPES.finditer(xml) if re.search(rf':id="{re.escape(rid)}"', m[0])), None)
        if frame is None or "AlternateContent" in frame[0] or r.to not in k.changed():
            continue
        xml = xml[:frame.start()] + xml[frame.end():]
        for x in {x.to for x in k.related(r.to).values() if not x.external and x.to in k}:
            remove(k, x)
        remove(k, r.to)
        k.unrelate(drawing, r.to)
    return xml


def remove(k, part: str) -> None:
    """A part and the list of what it leads to."""
    for x in (part, k._rels_of(part)):
        if x in k:
            k.remove(x)


# ------------------------------------------------------------------------------------------------ ranges that take a new line in
def widen(k, sheets: list, fn, charts) -> None:
    """Ranges that ended on the last line of a list or a timeline and take the new one in, where openpyxl doesn't see them. fn(text, sheet) gives the text with
    those ranges longer; charts: the parts of the charts openpyxl can't read."""
    for title, part in sheets:
        head, cells, tail = PK.split_cells(k.text(part))
        if not re.search(r"<(?:[\w.-]+:)?(?:extLst|protectedRanges|ignoredErrors)[\s>]", tail):
            continue
        around, out, pos = "<x>" + tail[tail.index(">") + 1:tail.rindex("</")] + "</x>" if tail.startswith("</") else "<x>" + tail[:tail.rindex("</")] + "</x>", [], 0
        for t in PK.children(around):
            xml = around[t.start:t.end]
            if t.name == "extLst":
                def one(m, title=title):
                    if m["tag"]:
                        was = unescape(m["text"])
                        return f"<{m['tag']}>{_swap(fn(was, title), was, m['text'])}</{m['tag']}>"
                    own = r"<((?:[\w.-]+:)?f)>([^<]*)</\1>" if m["kind"] == "sparkline" else r"<((?:[\w.-]+:)?(?:f|sqref))>([^<]*)</\1>"
                    return re.sub(own, lambda x: f"<{x[1]}>{_swap(fn(unescape(x[2]), title), unescape(x[2]), x[2])}</{x[1]}>", m[0])
                xml = _NEWER.sub(one, xml)
            elif t.name in ("protectedRanges", "ignoredErrors"):
                xml = re.sub(r'(\ssqref=")([^"]*)', lambda m, title=title: m[1] + fn(m[2], title), xml)
            out += [around[pos:t.start], xml]
            pos = t.end
        done = "".join([*out, around[pos:]])[3:-4]
        shut = tail[:tail.index(">") + 1] if tail.startswith("</") else ""
        k.write(part, head + cells + shut + done + tail[tail.rindex("</"):])
    for part in charts:
        k.write(part, _chart(k.text(part), lambda t: fn(t, None), lambda a, b: a != b))


# ------------------------------------------------------------------------------------------------ the workbook
def _book(k, steps: Steps, did: Did) -> None:
    xml = k.text(k.book)

    def name(m):
        tag, raw = m[1], m[4]
        was = unescape(raw)
        new = steps.text(was)
        called = PK.attrs(tag).get("name", "")
        if BROKEN in new and BROKEN not in was and called.casefold() in ("_xlnm.print_area", "_xlnm.print_titles", "_xlnm._filterdatabase"):
            left = [x for x in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", new) if BROKEN not in x]
            if not left:
                return ""
            new = ",".join(left)
        if new != was and steps.anew(was, new) or steps.moved and steps.touches(was) and steps.anew(was, new):
            did.names.add(called.casefold())
        return f"{tag}{_swap(new, was, raw)}{m[5]}"
    xml = re.sub(r"(<((?:[\w.-]+:)?)definedName(\s[^<>]*)>)([^<]*)(</\2definedName>)", name, xml)

    def sheet(m):
        a = PK.attrs(m[0])
        place = steps.places.get(a.get("name"))
        return PK.with_attr(m[0], "name", place.title) if place and "sheetId" in a and place.title != a["name"] else m[0]
    k.write(k.book, re.sub(r"<(?:[\w.-]+:)?sheet\s[^<>]*>", sheet, xml))


# ------------------------------------------------------------------------------------------------ one sheet
class _Sheet:
    def __init__(self, k, steps: Steps, title: str, part: str, did: Did):
        self.k, self.steps, self.title, self.part, self.did = k, steps, title, part, did
        self.place = steps.places[title]

    def fn(self, text: str, sqref=None) -> str:
        return self.steps.text(text, self.title, sqref)

    def run(self) -> None:
        xml = self.k.text(self.part)
        if not self.place.maps and not self.steps.touches(unescape(xml)):
            return
        head, cells, tail = PK.split_cells(xml)
        self.p = PK.prefix(head)
        around, mark = head + tail, len(head)
        self.views = any(t.name == "customSheetViews" for t in PK.children(around))
        out, pos = [], 0
        for t in PK.children(around):
            if t.name == "sheetData":
                if head.endswith("/>"):
                    continue
                out += [around[pos:mark], self._covered(cells, self._cells(cells), around[t.end:])]
                pos = mark
                continue
            new = self._beside(t.name, around[t.start:t.end])
            out += [around[pos:t.start], new]
            pos = t.end
        self.k.write(self.part, "".join([*out, around[pos:]]))

    # ---------------------------------------------------------------- beside the cells
    def _beside(self, name: str, xml: str) -> str:
        area, fn, moved = self.place.area, self.fn, bool(self.place.maps)
        if name == "conditionalFormatting":
            return self._rule(xml)
        if name == "dataValidations":
            return _counted(re.sub(r"<((?:[\w.-]+:)?)dataValidation(?=[\s>])[^<>]*?(?:/>|>.*?</\1dataValidation>)", lambda m: self._rule(m[0]), xml, flags=re.S))
        if name == "extLst":
            return self._later(xml)
        if name in ("AlternateContent", "controls", "oleObjects"):
            return _CONTROL.sub(lambda m: _corners(m[0], self.place, "oneCell" if _goes_along(m[2]) else "absolute"), _held(xml, fn)) if moved else _held(xml, fn)
        if name == "dataConsolidate":
            return re.sub(r"<(?:[\w.-]+:)?dataRef\s[^<>]*>", self._source, xml)
        if name == "hyperlinks":
            gone = []

            def link(m):
                a = PK.attrs(m[0])
                new = area(a["ref"]) if a.get("ref") else a.get("ref")
                if new is None:
                    gone.extend(v for key, v in a.items() if key.endswith(":id"))
                    return ""
                tag = m[0] if new == a["ref"] else PK.with_attr(m[0], "ref", new)
                return _held(tag, fn)
            xml = re.sub(r"<(?:[\w.-]+:)?hyperlink\s[^<>]*/>", link, xml)
            self.k.unlink(self.part, set(gone))
            return xml if PK.children(xml) else ""
        if not moved:
            return xml
        if name == "dimension":
            return re.sub(r'(\sref=")([^"]*)', lambda m: m[1] + (area(m[2]) or "A1"), xml)
        if name == "cols":
            return self._cols(xml)
        if name == "mergeCells":
            def merged(ref):
                new = area(ref)
                return new if new and ":" in new and len(set(new.split(":"))) == 2 else None
            return _counted(_each(xml, "mergeCell", "ref", merged))
        for one, element, attr in (("protectedRanges", "protectedRange", "sqref"), ("ignoredErrors", "ignoredError", "sqref"), ("cellWatches", "cellWatch", "r"), ("smartTags", "cellSmartTags", "r"),
                                   ("webPublishItems", "webPublishItem", "sourceRef"), ("sortState", "sortCondition", "ref")):
            if name == one:
                xml = _each(xml, element, attr, area)
                if name == "sortState":
                    ref = area(PK.attrs(xml[slice(*PK.root(xml))]).get("ref", "A1"))
                    a, b = PK.root(xml)
                    return xml[:a] + PK.with_attr(xml[a:b], "ref", ref) + xml[b:] if ref and PK.children(xml) else ""
                return _counted(xml)
        if name == "scenarios":
            return _each(xml, "inputCells", "r", area)
        if name == "customSheetViews":
            return self._views(xml)
        if self.views:                                               # openpyxl sees the filter and the breaks of a view in their place, so nobody else would move these
            return self._filters(xml) if name == "autoFilter" else self._breaks(xml) if name in ("rowBreaks", "colBreaks") else xml
        return xml

    def _source(self, m) -> str:
        a = PK.attrs(m[0])
        place = next((p for t, p in self.steps.places.items() if XR._same(t, a.get("sheet"))), None)
        if place is None or any(x.endswith(":id") for x in a):
            return m[0]
        if a.get("ref"):
            return PK.with_attr(PK.with_attr(m[0], "ref", place.area(a["ref"]) or a["ref"]), "sheet", place.title)
        return PK.with_attr(m[0], "sheet", place.title)

    def _rule(self, xml: str) -> str:
        """A colour rule or a drop-down: the cells it covers and its formulas, which count from the first of them."""
        a, b = PK.root(xml)
        sqref = PK.attrs(xml[a:b]).get("sqref", "")
        new = self.place.area(sqref) if sqref and self.place.maps else sqref
        if new is None:
            return ""
        return (xml[a:b] if new == sqref else PK.with_attr(xml[a:b], "sqref", new)) + _texts(xml[b:], lambda t: self.fn(t, sqref))

    def _views(self, xml: str) -> str:
        """The views people saved for themselves: what is selected, frozen, filtered and broken into pages in each."""
        one = self.place.one

        def pane(m):
            tag, a = m[0], PK.attrs(m[0])
            if a.get("topLeftCell"):
                tag = PK.with_attr(tag, "topLeftCell", self._corner(a["topLeftCell"]))
            if a.get("state") in ("frozen", "frozenSplit"):
                for key, axis in (("xSplit", "col"), ("ySplit", "row")):
                    n = int(float(a.get(key) or 0))
                    if n:
                        to = [x for i in range(1, n + 1) if (x := one(axis, i))]
                        tag = PK.with_attr(tag, key, max(to) if to else None)
            return tag
        xml = re.sub(r"<(?:[\w.-]+:)?pane\s[^<>]*>", pane, xml)
        xml = re.sub(r"<(?:[\w.-]+:)?customSheetView\s[^<>]*>", lambda m: PK.with_attr(m[0], "topLeftCell", self._corner(c)) if (c := PK.attrs(m[0]).get("topLeftCell")) else m[0], xml)
        xml = re.sub(r"<(?:[\w.-]+:)?selection\s[^<>]*>", lambda m: self._selection(m[0]), xml)
        return self._filters(self._breaks(xml))

    def _breaks(self, xml: str) -> str:
        """Where the pages end."""
        one = self.place.one
        for name, axis in (("rowBreaks", "row"), ("colBreaks", "col")):
            xml = re.sub(rf"<((?:[\w.-]+:)?){name}(?=[\s>])[^<>]*>.*?</\1{name}>", lambda m, axis=axis: _each(m[0], "brk", "id", lambda i: str(x) if (x := one(axis, int(i))) else None), xml, flags=re.S)
        return xml

    def _filters(self, xml: str) -> str:
        """The area of a filter, which of its columns it looks at, and by what it is sorted."""
        area, one = self.place.area, self.place.one

        def filtered(m):
            tag = m[0][:m[0].index(">") + 1]
            was = PK.attrs(tag).get("ref", "")
            ref = area(was)
            if ref is None:
                return ""
            first, to = XR._box(was)[0], XR._box(ref)[0]
            inside = _each(m[0][len(tag):], "filterColumn", "colId", lambda i: str(x - to) if (x := one("col", first + int(i))) else None)
            return PK.with_attr(tag, "ref", ref) + _each(_each(inside, "sortCondition", "ref", area), "sortState", "ref", area)
        return re.sub(r"<((?:[\w.-]+:)?)autoFilter(?=[\s/>])[^<>]*?(?:/>|>.*?</\1autoFilter>)", filtered, xml, flags=re.S)

    def _corner(self, ref: str) -> str:
        c, r = XR._box(ref)[:2]
        return f"{get_column_letter(self.place.one('col', c) or c)}{self.place.one('row', r) or r}"

    def _selection(self, tag: str) -> str:
        a = PK.attrs(tag)
        ref = self.place.area(a.get("sqref") or "A1") or self._corner(a.get("activeCell") or "A1")
        cell = self.place.area(a.get("activeCell") or "A1") or ref.split()[0].split(":")[0]
        return PK.with_attr(PK.with_attr(tag, "activeCell", cell), "sqref", ref)

    def _cols(self, xml: str) -> str:
        """Widths and looks of columns; a run a new column goes into is parted, and the new one gets its own from the workbook in memory."""
        if not self.place.moves("col"):
            return xml
        runs = []
        for t in PK.children(xml):
            tag = xml[t.start:t.end]
            a = PK.attrs(tag)
            spans = [(int(a["min"]), int(a["max"]))]
            for m in self.place.maps:
                if m.axis == "col":
                    spans = [got for x, y in spans for lo, hi in ([(x, m.at - 1), (m.at, y)] if m.n > 0 and x < m.at <= y else [(x, y)]) if (got := m.span(lo, hi))]
            runs += [(x, y, tag) for x, y in spans]
        a, b = PK.root(xml)
        return xml[a:b] + "".join(PK.with_attr(PK.with_attr(tag, "min", x), "max", y) for x, y, tag in sorted(runs)) + xml[xml.rindex("</"):] if runs else ""

    # ---------------------------------------------------------------- what Excel 2010 and later keep at the end of a sheet
    def _later(self, xml: str) -> str:
        fn, area = self.fn, self.place.area
        place = r"<((?:[\w.-]+:)?)sqref>([^<]*)</\1sqref>"

        def block(m):
            if tag := m["tag"]:                                      # an f or a sqref of something else
                was = unescape(m["text"])
                if tag.rpartition(":")[2] == "sqref":
                    new = area(was) if self.place.maps else was
                    if new is None:
                        raise CantMove(f"something of a newer Excel on {self.title} stood on cells that were deleted")
                    return f"<{tag}>{new}</{tag}>"
                return f"<{tag}>{_swap(fn(was), was, m['text'])}</{tag}>"
            s = re.search(place, m[0])
            sqref = s[2] if s else ""
            new = area(sqref) if sqref and self.place.maps else sqref
            if new is None:
                return ""
            text = m[0].replace(s[0], f"<{s[1]}sqref>{new}</{s[1]}sqref>") if s else m[0]
            at = None if m["kind"] == "sparkline" else sqref
            done = _texts(text, lambda t: fn(t, at))
            if BROKEN not in done or BROKEN in text:
                return done
            if m["kind"] == "conditionalFormatting":
                done = re.sub(r"<((?:[\w.-]+:)?)cfRule(?=[\s>])[^<>]*>.*?</\1cfRule>", lambda r: "" if BROKEN in r[0] else r[0], done, flags=re.S)
                self.did.said.append(f"a colour rule on {self.place.title} that read it was removed")
                return done if "cfRule" in done else ""
            self.did.said.append(f"the small chart in {new} on {self.place.title} went, because the figures it showed were deleted" if m["kind"] == "sparkline" else
                                 f"a drop-down on {self.place.title} that read it was removed")
            return ""
        out = _held(_NEWER.sub(block, xml), fn)
        if self.place.maps:
            out = self._empty(out)
            for m in re.finditer(r"<((?:[\w.-]+:)?)ext(?=\s)([^<>]*)>(.*?)</\1ext>", out, re.S):
                if (PK.attrs(m[2]).get("uri") or "").upper() not in _KNOWN and re.search(r'\s(?:ref|sqref|r|cell|activeCell)="\$?[A-Z]{1,3}\$?\d+', m[3]):
                    raise CantMove(f"something of a newer Excel on {self.title} names cells in a way meshpool doesn't know")
        return out

    @staticmethod
    def _empty(xml: str) -> str:
        """Lists that lost their last entry go, and the block they stood in."""
        def count(m):
            n = len(re.findall(r"<(?:[\w.-]+:)?dataValidation(?=[\s>])", m[0]))
            return PK.with_attr(m[0][:m[0].index(">") + 1], "count", n) + m[0][m[0].index(">") + 1:]
        xml = re.sub(r"<((?:[\w.-]+:)?)dataValidations(?=[\s>])[^<>]*>.*?</\1dataValidations>", count, xml, flags=re.S)
        xml = re.sub(r"<((?:[\w.-]+:)?)sparklineGroup(?=[\s>])[^<>]*>.*?</\1sparklineGroup>", lambda m: m[0] if re.search(r"<(?:[\w.-]+:)?sparkline[\s>]", m[0]) else "", xml, flags=re.S)
        was = ""
        while was != xml:
            was = xml
            xml = re.sub(r"<((?:[\w.-]+:)?)(sparklines|sparklineGroups|conditionalFormattings|dataValidations|ext|extLst)(?:\s[^<>]*)?(?<!/)>\s*</\1\2>", "", xml)
        return xml

    # ---------------------------------------------------------------- the cells
    def _cells(self, data: str) -> str:
        if "<!" in data or "<?" in data:
            raise CantMove("there are remarks among the cells")
        p, place, moved, by_col = self.p, self.place, bool(self.place.maps), self.place.moves("col")
        shared = self._shared(data)
        numbers = re.compile(rf"""(<{p}c\s[^<>]*?\br=["'][A-Z]+)\d+""")
        cell_rx = re.compile(rf"<{p}c(\s[^<>]*?)?(?:/>|>(.*?)</{p}c>)", re.S)
        formula = f"<{p}f"
        last = 0

        def row(m):
            nonlocal last
            head, inside = m[1] or "", m[2] or ""
            said = re.search(r"""\sr=["'](\d+)["']""", head)
            r = last = int(said[1]) if said else last + 1
            to = place.one("row", r)
            if to is None:
                return ""
            if moved and (to != r or not said):
                head = PK.with_attr(f"<x{head}>", "r", to)[2:-1]
            if by_col and (s := re.search(r"""\sspans=["'](\d+):(\d+)["']""", head)):
                got = place.area(f"{get_column_letter(int(s[1]))}1:{get_column_letter(int(s[2]))}1") if int(s[2]) <= XR.LAST["col"] else None
                box = XR._box(got) if got else None
                head = PK.with_attr(f"<x{head}>", "spans", f"{box[0]}:{box[2]}" if box else None)[2:-1]
            if inside:
                n = len(re.findall(rf"<{p}c[\s/>]", inside))
                if formula in inside or by_col or moved and n != len(numbers.findall(inside)):
                    at = 0

                    def cell(c):
                        nonlocal at
                        ref = re.search(r"""\sr=["']([A-Z]+)(\d+)["']""", c[1] or "")
                        at = XR._number(ref[1]) if ref else at + 1
                        return self._cell(c, r, at, to, shared)
                    inside = cell_rx.sub(cell, inside)
                elif to != r:
                    inside = numbers.sub(rf"\g<1>{to}", inside)
            return f"<{p}row{head}>{inside}</{p}row>" if inside else f"<{p}row{head}/>"
        return re.sub(rf"<{p}row(\s[^<>]*?)?(?:/>|>(.*?)</{p}row>)", row, data, flags=re.S)

    def _covered(self, was: str, data: str, tail: str) -> str:
        """The new cells inside a merged one, in the look of the one before: the line around or under a title is drawn on the cells it covers."""
        if not any(m.n > 0 for m in self.place.maps):
            return data
        p, new = self.p, {}
        for ref in re.findall(r"""<(?:[\w.-]+:)?mergeCell\s[^<>]*?\bref=["']([^"']+)["']""", tail):
            now = self.place.area(ref)
            if not now or ":" not in now:
                continue
            c0, r0, c1, r1 = XR._box(ref)
            a0, b0, a1, b1 = XR._box(now)
            if (a1 - a0, b1 - b0) == (c1 - c0, r1 - r0) or (a1 - a0 + 1) * (b1 - b0 + 1) > 5000:
                continue
            cols, rows = ({self.place.one(axis, i): i for i in range(x, y + 1)} for axis, x, y in (("col", c0, c1), ("row", r0, r1)))
            for r in range(b0, b1 + 1):
                for c in range(a0, a1 + 1):
                    if r not in rows or c not in cols:
                        like = tuple(next((of[i] for i in range(at, first - 1, -1) if i in of), None) for of, at, first in ((rows, r, b0), (cols, c, a0)))
                        if None not in like:
                            new[r, c] = like
        looks = {}
        for r, c in set(new.values()):
            tag = re.search(rf"""<{p}c\s[^<>]*?\br=["']{get_column_letter(c)}{r}["'][^<>]*>""", was)
            if tag and (s := PK.attrs(tag[0]).get("s")) not in (None, "0"):
                looks[r, c] = s
        by_row: dict = {}
        for (r, c), like in new.items():
            if like in looks:
                by_row.setdefault(r, {})[c] = f'<{p}c r="{get_column_letter(c)}{r}" s="{looks[like]}"/>'
        if not by_row:
            return data
        out, pos, left = [], 0, sorted(by_row)
        for m in re.finditer(rf"<{p}row(\s[^<>]*?)?(?:/>|>(.*?)</{p}row>)", data, re.S):
            n = re.search(r"""\sr=["'](\d+)["']""", m[1] or "")
            if not n:
                return data
            while left and left[0] < int(n[1]):
                r = left.pop(0)
                out += [data[pos:m.start()], f'<{p}row r="{r}">' + "".join(x for _, x in sorted(by_row[r].items())) + f"</{p}row>"]
                pos = m.start()
            if left and left[0] == int(n[1]):
                cells = [(XR._number(x[1]), x[0]) for x in re.finditer(rf"""<{p}c\s[^<>]*?\br=["']([A-Z]+)\d+["'][^<>]*?(?:/>|>.*?</{p}c>)""", m[2] or "", re.S)]
                if "".join(x for _, x in cells) != (m[2] or "").strip():
                    return data
                there = {c for c, _ in cells}
                cells = sorted(cells + [(c, x) for c, x in by_row[left.pop(0)].items() if c not in there])
                out += [data[pos:m.start()], f"<{p}row{(m[1] or '').rstrip('/')}>" + "".join(x for _, x in cells) + f"</{p}row>"]
                pos = m.end()
        out.append(data[pos:])
        return "".join(out + [f'<{p}row r="{r}">' + "".join(x for _, x in sorted(by_row[r].items())) + f"</{p}row>" for r in left])

    def _cell(self, m, r: int, c: int, to: int, shared: dict) -> str:
        p, col = self.p, self.place.one("col", c)
        if col is None:
            return ""
        attrs, inner = m[1] or "", m[2] or ""
        if self.place.maps and f"<{p}f" not in inner and (first := _ADDRESS.match(attrs)):       # a hundred thousand figures only change their address
            return f'<{p}c r="{get_column_letter(col)}{to}"{attrs[first.end():]}{m[0][m.end(1) - m.start():]}'
        if self.place.maps:
            attrs = PK.with_attr(f"<x{attrs}>", "r", f"{get_column_letter(col)}{to}")[2:-1]
        f = re.search(rf"<{p}f(\s[^<>]*?)?(?:/>|>([^<]*)</{p}f>)", inner)
        if f:
            a, was = PK.attrs(f[1] or ""), unescape(f[2] or "")
            tag, text, old = f"<{p}f{f[1] or ''}>", was, was
            if a.get("t") == "shared":
                old, new, alone = shared[r, c]
                if alone:
                    tag, text = f"<{p}f>", new
                else:
                    text = new if was else ""
                    tag = PK.with_attr(tag, "ref", self.place.area(a["ref"])) if a.get("ref") and self.place.maps else tag
                now = new
            elif a.get("t") == "dataTable":
                now = text
                tag, other = self._table(tag, a)
                if other:
                    self.did.anew.setdefault(self.place.title, set()).add((to, col))
            else:
                text = now = self.fn(was)
                if a.get("ref") and self.place.maps:
                    tag = PK.with_attr(tag, "ref", self.place.area(a["ref"]) or a["ref"])
            if self.steps.moved and (old != now or self.steps.touches(old, self.title)) and self.steps.anew(old, now, self.title):
                self.did.anew.setdefault(self.place.title, set()).add((to, col))
            new = f"{tag}{f[2] if text == was and f[2] else escape(text)}</{p}f>" if text else f"{tag[:-1].rstrip()}/>"
            inner = inner[:f.start()] + new + inner[f.end():]
        return f"<{p}c{attrs}/>" if m[0].endswith("/>") else f"<{p}c{attrs}>{inner}</{p}c>"

    def _table(self, tag: str, a: dict) -> tuple[str, bool]:
        """A what-if data table: the cells it fills and those it puts its values into; whether its figures can be others now."""
        if not self.place.maps:
            return tag, False
        ref = self.place.area(a["ref"])
        c0, r0, c1, r1 = XR._box(a["ref"])
        now = self.place.area(f"{get_column_letter(max(c0 - 1, 1))}{max(r0 - 1, 1)}:{get_column_letter(c1)}{r1}")
        size = lambda x: (XR._box(x)[2] - XR._box(x)[0], XR._box(x)[3] - XR._box(x)[1])  # noqa: E731
        other = not now or size(now) != (c1 - max(c0 - 1, 1), r1 - max(r0 - 1, 1))
        tag = PK.with_attr(tag, "ref", ref or a["ref"])
        for k, off in (("r1", "del1"), ("r2", "del2")):
            if a.get(k) and a.get(off) not in ("1", "true"):
                new = self.place.area(a[k])
                tag = PK.with_attr(tag, k, new)
                if not new:
                    tag, other = PK.with_attr(tag, off, 1), True
        return tag, other

    def _shared(self, data: str) -> dict:
        """{(row, column): (its formula, its formula now, whether it is written out)} of the cells that share the text of another one. They go on sharing
        when each still reads what the first one's text gives it; a line that went in between them ends that, and each gets its own."""
        if 't="shared"' not in data and "t='shared'" not in data:
            return {}
        p, groups, first, out = self.p, {}, {}, {}
        r = c = 0
        for m in re.finditer(rf"<{p}row(\s[^<>]*?)?/?>|<{p}c(\s[^<>]*?)?(?:/>|>(?:\s*<{p}f(\s[^<>]*?)(?:/>|>([^<]*)<))?)", data):
            if m[0].startswith(f"<{p}row"):
                r, c = int(PK.attrs(m[1] or "").get("r") or r + 1), 0
                continue
            ref = re.search(r"""\sr=["']([A-Z]+)\d+["']""", m[2] or "")
            c = XR._number(ref[1]) if ref else c + 1
            if not m[3] or "shared" not in m[3]:
                continue
            si = PK.attrs(m[3]).get("si")
            groups.setdefault(si, []).append((r, c))
            if m[4]:
                if si in first:
                    raise CantMove("shared formulas are numbered twice")
                first[si] = (r, c), unescape(m[4])
        for si, cells in groups.items():
            if si not in first:
                raise CantMove("a shared formula has no text")
            (r0, c0), text = first[si]
            if not self.steps.touches(text, self.title):
                out.update({at: (text, text, False) for at in cells})
                continue
            old = {at: slid(text, at[0] - r0, at[1] - c0) for at in cells}
            new = {at: self.fn(t) for at, t in old.items()}
            home = self.place.cell(r0, c0)
            alone = home is None or any(new[at] != slid(new[r0, c0], now[0] - home[0], now[1] - home[1]) for at in cells if (now := self.place.cell(*at)))
            out.update({at: (old[at], new[at], alone) for at in cells})
        return out


_NEWER = re.compile(r"<(?P<p>(?:[\w.-]+:)?)(?P<kind>conditionalFormatting|dataValidation|sparkline)(?=[\s>])[^<>]*>.*?</(?P=p)(?P=kind)>|<(?P<tag>(?:[\w.-]+:)?(?:f|sqref))>(?P<text>[^<]*)</(?P=tag)>", re.S)
# what a newer Excel keeps in a sheet and is moved above: colour rules, drop-downs, sparklines; slicers, timelines and web parts name no cell but in an f
_KNOWN = {"{78C0D931-6437-407D-A8EE-F0AAD7539E65}", "{CCE6A557-97BC-4B89-ADB6-D9C93CAAB3DF}", "{05C60535-1F16-4FD2-B633-F4F36F0B64E0}", "{A8765BA9-456A-4DAB-B4F3-ACF838C121DE}",
          "{3A4CF648-6AED-40F4-86FF-DC5316D8AED3}", "{7E03D99C-DC04-49D9-9315-930204A7B6E9}", "{B025F937-C7B1-47D3-B67F-A62EFF666E3E}"}


def slid(text: str, rows: int, cols: int) -> str:
    """A formula copied so many rows down and columns to the right: what has no $ goes along."""
    if not rows and not cols:
        return text

    def col(x):
        n = XR._number(x) + (0 if x.startswith("$") else cols)
        return ("$" * x.startswith("$") + get_column_letter(n)) if 1 <= n <= XR.LAST["col"] else None

    def row(mark, x):
        n = int(x) + (0 if mark else rows)
        return f"{mark}{n}" if 1 <= n <= XR.LAST["row"] else None

    def sub(m):
        if m["skip"]:
            return m[0]
        if m["cols"]:
            out = [col(x) for x in m["cols"].split(":")]
        elif m["w1"]:
            out = [row(m["b1"], m["w1"]), row(m["b2"], m["w2"])]
        else:
            if XR._number(m["c1"]) > XR.LAST["col"] or int(m["r1"]) > XR.LAST["row"]:
                return m[0]
            out = [a + b if (a := col(m[c])) and (b := row(m[d], m[e])) else None for c, d, e in (("c1", "a1", "r1"), ("c2", "a2", "r2")) if m[e]]
        return (m["sheet"] or "") + (":".join(out) if None not in out else BROKEN)
    return XR._REFS.sub(sub, text)
