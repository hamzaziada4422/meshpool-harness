"""What an agent can change in a sheet that is not a cell, for review_cells: frozen rows, colour rules, lists to pick from,
filters, links, protection, the printed page, comments, and what a chart looks like.

Each has a value to compare (facts, so a file saved again by another program reads the same) and a way to write one
version's into the other. A change nobody is told about, and that vanishes when the rest is put back, is the worst case:
what has no writer here is still listed, as "other", and goes back with the old file (review_cells.Workbook)."""
from __future__ import annotations

import copy
import posixpath
import re

from lxml import etree

from meshpool_harness import review_shift as SH
from meshpool_harness.review_ooxml import NOISE, Conflict, local, rels_name, remove, rtype

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
ORDER = ("sheetPr", "dimension", "sheetViews", "sheetFormatPr", "cols", "sheetData", "sheetCalcPr", "sheetProtection", "protectedRanges",
         "scenarios", "autoFilter", "sortState", "dataConsolidate", "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting",
         "dataValidations", "hyperlinks", "printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks", "colBreaks",
         "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing", "legacyDrawing", "legacyDrawingHF", "drawingHF",
         "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst")
NOTHING = ("0", "false", "none", "between", "stop", "noControl", "portrait", "default", "100")    # written out or left out: the same


def insert(root, el) -> None:
    """Put a child of a worksheet where the format's fixed order wants it."""
    before = ORDER[:ORDER.index(local(el)) + 1]
    prev = [x for x in root if local(x) in before]
    if prev:
        prev[-1].addnext(el)
    else:
        root.insert(0, el)


def facts(el, skip=()) -> list:
    """An element as the settings it makes: names, values and words, without what says nothing."""
    out = []
    for x in el.iter() if el is not None else ():
        n = local(x)
        if not n or n in ("extLst", "ext") or any(local(p) == "extLst" for p in x.iterancestors()):
            continue
        at = tuple(sorted((k.rpartition("}")[2], v) for k, v in x.attrib.items() if v not in NOTHING and not NOISE.search(k) and k.rpartition("}")[2] not in skip))
        t = (x.text or "").strip()
        if at or t:
            out.append((n, at, t))
    return out


class Refs:
    """How the cells named in one version read in the other (nothing moved: as they are)."""

    def __init__(self, shift=None, back=False, there_and_back=False):
        self.shift, self.back, self.both = shift, back, there_and_back

    def _do(self, fn, t):
        if self.shift is None or not t:
            return t
        return fn(fn(t, True), False) if self.both else fn(t, self.back)

    def cells(self, t: str) -> str:
        return self._do(lambda x, b: SH.refs(x, self.shift, b), t)

    def formula(self, t: str) -> str:
        return self._do(lambda x, b: SH.formula(x or "", "", {"": self.shift}, b) or "", t)


def _kids(root, *names) -> list:
    return [x for x in root if local(x) in names]


def _one(root, *names):
    for n in names:
        root = next(iter(_kids(root, n)), None) if root is not None else None
    return root


# ---- values ------------------------------------------------------------------------------------------------------------------
def _freeze(sh, _r):
    p = _one(sh.root, "sheetViews", "sheetView", "pane")
    return (p.get("state"), *(int(float(p.get(k) or 0)) for k in ("xSplit", "ySplit"))) if p is not None and (p.get("state") or "").startswith("frozen") else None


VIEW = {"showGridLines": "1", "rightToLeft": "0", "showZeros": "1", "showFormulas": "0", "showRowColHeaders": "1", "zoomScale": "100"}


def _view(sh, _r):
    v = _one(sh.root, "sheetViews", "sheetView")
    flag = {"true": "1", "false": "0"}
    return [k for k, usual in VIEW.items() if v is not None and flag.get(v.get(k), v.get(k) or usual) != usual] + [v.get("zoomScale") if v is not None else None]


def _dxf(sh, i):
    box = sh.book.styles.root
    box = _one(box, "dxfs") if box is not None else None
    items = _kids(box, "dxf") if box is not None else []
    return items[int(i)] if i not in (None, "") and int(i) < len(items) else None


def _rules(sh, r):
    out = []
    for cf in _kids(sh.root, "conditionalFormatting"):
        for x in _kids(cf, "cfRule"):
            out.append((r.cells(cf.get("sqref")), facts(x, ("dxfId", "priority", "id", "sqref"))[:1] + [f for c in x if local(c) not in ("formula", "extLst") for f in facts(c)],
                        [r.formula(c.text) for c in _kids(x, "formula")], [f for f in facts(_dxf(sh, x.get("dxfId"))) if f[0] != "dxf"]))
    return sorted(out, key=repr)


def _lists(sh, r):
    return sorted(((r.cells(x.get("sqref")), tuple(sorted((k, v) for k, v in x.attrib.items() if k != "sqref" and v not in NOTHING)),
                    [r.formula(c.text) for c in x]) for x in _one(sh.root, "dataValidations") if isinstance(x.tag, str)), key=repr) if _one(sh.root, "dataValidations") is not None else []


def _filter(sh, r):
    f = _one(sh.root, "autoFilter")
    return (r.cells(f.get("ref")), [x for c in f for x in facts(c)]) if f is not None else None


def _links(sh, r):
    out = []
    for x in _one(sh.root, "hyperlinks") if _one(sh.root, "hyperlinks") is not None else ():
        rel = sh.book.pkg.rel(sh.part, x.get(RID)) if x.get(RID) else None
        out.append((r.cells(x.get("ref")), rel.get("Target") if rel is not None else "", x.get("location") or ""))
    return sorted(out)


def _protect(sh, _r):
    out = []                                                      # what is allowed is written as "0", the rest is locked unless said
    for x in _kids(sh.root, "sheetProtection"):
        locks = {k: v in ("1", "true") for k, v in x.attrib.items() if v in ("0", "1", "true", "false")}
        if locks.get("sheet"):
            out.append(sorted([k for k in ("objects", "scenarios", "selectLockedCells", "selectUnlockedCells") if locks.pop(k, False)] +
                              ["may " + k for k, v in locks.items() if not v and k not in ("objects", "scenarios", "selectLockedCells", "selectUnlockedCells")]))
    return out + [facts(x) for x in _kids(sh.root, "protectedRanges")]


def _print(sh, _r):
    ps, hf, fit = _one(sh.root, "pageSetup"), _one(sh.root, "headerFooter"), _one(sh.root, "sheetPr", "pageSetUpPr")
    return ([(k, ps.get(k)) for k in ("orientation", "paperSize", "scale", "fitToWidth", "fitToHeight") if ps is not None and ps.get(k) not in (None, "1", *NOTHING)],
            fit is not None and fit.get("fitToPage") in ("1", "true"), [f for x in _kids(sh.root, "printOptions") for f in facts(x)],
            re.sub(r"\s+", "", "|".join((x.text or "") for x in hf)).strip("|") if hf is not None else "", [f[1] for x in _kids(sh.root, "rowBreaks", "colBreaks") for f in facts(x)[1:]])


def _margins(sh):
    m = _one(sh.root, "pageMargins")
    return [round(float(m.get(k) or 0), 2) for k in ("left", "right", "top", "bottom")] if m is not None else None


def _tab(sh, _r):
    return facts(_one(sh.root, "sheetPr", "tabColor"))


def _hide(sh, _r):
    return sh.el.get("state") if sh.el.get("state") not in ("visible", "") else None


def _parts(sh) -> dict:
    return {(t := sh.book.pkg.tree(p)).get("displayName") or t.get("name"): (p, t) for p in sh.book.pkg.related(sh.part, "table")}


def _tables(sh, r):
    return sorted((n, r.cells(t.get("ref")), facts(_one(t, "tableStyleInfo"))) for n, (_p, t) in _parts(sh).items())


VALUE = {"freeze": _freeze, "view": _view, "rules": _rules, "lists": _lists, "filter": _filter, "links": _links, "protect": _protect,
         "print": _print, "tab": _tab, "hide": _hide, "tables": _tables}
PIECES = {"rules": ("conditionalFormatting",), "lists": ("dataValidations",), "filter": ("autoFilter", "sortState"), "links": ("hyperlinks",),
          "protect": ("sheetProtection", "protectedRanges"), "print": ("printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks", "colBreaks")}


def same(what: str, o, s, shift=None) -> bool:
    """The setting is the same in both versions; one that stayed where it was, or moved along with the lines, is too."""
    fn = VALUE[what]
    if what == "print" and None not in (a := _margins(o), b := _margins(s)) and a != b:
        return False
    return fn(s, Refs()) == fn(o, Refs()) or (shift is not None and fn(s, Refs(shift)) == fn(o, Refs(shift, there_and_back=True)))


def how(what: str, o, s) -> dict:
    """The change in a word the page can say: added, removed, changed; the page's direction by name."""
    a, b = VALUE[what](o, Refs()), VALUE[what](s, Refs())
    if what == "print":
        x, y = (dict(v[0]).get("orientation") or "portrait" for v in (a, b))
        return {"how": "changed"} | ({"was": x, "now": y} if x != y else {})
    if what in ("view", "tab"):
        return {"how": "changed"}
    if what == "hide":
        return {"how": "added" if b else "removed"}
    return {"how": "changed" if a and b else "added" if b else "removed"}


def write(what: str, sh, src, r: Refs) -> None:
    """Give the sheet the setting as the version `src` has it, its cells read through r."""
    pkg = sh.book.pkg
    if what in ("freeze", "view"):
        box = _one(sh.root, "sheetViews")
        if box is None:
            box = etree.Element(f"{{{S}}}sheetViews")
            etree.SubElement(box, f"{{{S}}}sheetView", workbookViewId="0")
            insert(sh.root, box)
        v, old = _kids(box, "sheetView")[0], _one(src.root, "sheetViews", "sheetView")
        if what == "view":
            for k in VIEW:
                v.attrib.pop(k, None)
                if old is not None and old.get(k):
                    v.set(k, old.get(k))
        else:
            for x in _kids(v, "pane", "selection"):
                v.remove(x)
            for x in reversed(_kids(old, "pane", "selection") if old is not None else []):
                v.insert(0, copy.deepcopy(x))
    elif what == "tables":
        mine, theirs = _parts(sh), _parts(src)
        if mine.keys() != theirs.keys():
            raise Conflict("whole")                               # a table made or taken away: only with the old file
        for n, (part, t) in mine.items():
            old = theirs[n][1]
            for x, y in ((t, old), (_one(t, "autoFilter"), _one(old, "autoFilter"))):
                if x is not None and y is not None and y.get("ref"):
                    x.set("ref", r.cells(y.get("ref")) or x.get("ref"))
            for x in _kids(t, "tableStyleInfo"):
                t.remove(x)
            for x in _kids(old, "tableStyleInfo"):
                t.append(copy.deepcopy(x))
            pkg.touch(part)
    elif what == "hide":
        sh.el.attrib.pop("state", None)
        if src.el.get("state"):
            sh.el.set("state", src.el.get("state"))
        pkg.touch(sh.book.main)
    else:
        for x in _kids(sh.root, *PIECES.get(what, ())):
            sh.root.remove(x)
        for x in _kids(src.root, *PIECES.get(what, ())):
            new = pkg.bring(src.book.pkg, src.part, x, sh.part)
            for y in list(new.iter()):
                for k in ("sqref", "ref"):
                    if y.get(k):
                        moved = r.cells(y.get(k))
                        if moved:
                            y.set(k, moved)
                        elif y is not new:
                            remove(y)
                        else:
                            new = None
                if local(y).startswith("formula") and r.shift is not None:
                    y.text = r.formula(y.text) or y.text
                if y.get("dxfId"):
                    y.set("dxfId", str(_bring_dxf(sh, src, y.get("dxfId"))))
            if new is not None:
                insert(sh.root, new)
        name = {"tab": "tabColor", "print": "pageSetUpPr"}.get(what)
        if name:
            pr, old = _one(sh.root, "sheetPr"), _one(src.root, "sheetPr", name)
            if pr is None and old is not None:
                pr = etree.Element(f"{{{S}}}sheetPr")
                insert(sh.root, pr)
            for x in _kids(pr, name) if pr is not None else ():
                pr.remove(x)
            if old is not None:
                pr.insert(0 if name == "tabColor" else len(pr), copy.deepcopy(old))
    pkg.touch(sh.part)


def _bring_dxf(sh, src, i) -> int:
    el, styles = _dxf(src, i), sh.book.styles
    box = _one(styles.root, "dxfs")
    if el is None or box is None:
        return int(i)
    for k, x in enumerate(_kids(box, "dxf")):
        if facts(x) == facts(el):
            return k
    box.append(copy.deepcopy(el))
    box.set("count", str(len(_kids(box, "dxf"))))
    styles.pkg.touch(styles.part)
    return len(_kids(box, "dxf")) - 1


# ---- comments ------------------------------------------------------------------------------------------------------------------
class Comments:
    """The comments of one sheet: {(row, column): words}. Each is written twice in the file, its words and its box."""

    def __init__(self, sh):
        self.sh, self.pkg = sh, sh.book.pkg
        self.part = next(iter(self.pkg.related(sh.part, "comments")), "")
        self.box = _one(self.pkg.tree(self.part), "commentList") if self.part else None
        from meshpool_harness.review_cells import at
        self.els = {at(x.get("ref").replace("$", "")): x for x in self.box if local(x) == "comment"} if self.box is not None else {}
        self.words = {rc: "".join(t.text or "" for t in x.iter() if local(t) == "t").strip() for rc, x in self.els.items()}

    def _author(self, x) -> str:
        names = _kids(_one(self.pkg.tree(self.part), "authors"), "author")
        i = int(x.get("authorId") or 0)
        return names[i].text or "" if i < len(names) else ""

    def _vml(self) -> str:
        el = _one(self.sh.root, "legacyDrawing")
        rel = self.pkg.rel(self.sh.part, el.get(RID)) if el is not None else None
        return self.pkg.target(self.sh.part, rel) if rel is not None else ""

    def _shape(self, rc):
        part = self._vml()
        for x in self.pkg.tree(part) if part and self.pkg.has(part) else ():
            d = next((c for c in x if local(c) == "ClientData" and c.get("ObjectType") == "Note"), None)
            if d is not None and tuple(int(_text(d, k)) + 1 for k in ("Row", "Column")) == rc:
                return x
        return None

    def take(self, rc) -> None:
        shape = self._shape(rc)
        if shape is not None:
            remove(shape)
            self.pkg.touch(self._vml())
        remove(self.els.pop(rc))
        self.words.pop(rc, None)
        self.pkg.touch(self.part)
        if not self.els:
            vml = self._vml()
            keep = vml and any(local(x) == "shape" for x in self.pkg.tree(vml))      # buttons and boxes live there too
            for rel in list(self.pkg.rels(self.sh.part)):
                t = self.pkg.target(self.sh.part, rel)
                if t == self.part or (t == vml and not keep):
                    rel.getparent().remove(rel)
                    self.pkg.drop(t)
            self.pkg.touch(rels_name(self.sh.part))
            if not keep and (el := _one(self.sh.root, "legacyDrawing")) is not None:
                remove(el)
                self.pkg.touch(self.sh.part)
            self.part, self.box = "", None

    def give(self, rc, src: "Comments", old_rc) -> None:
        """The comment another version has at old_rc, here at rc."""
        from meshpool_harness.review_cells import ref_of
        if rc in self.els:
            self.take(rc)
        el, shape = src.els[old_rc], src._shape(old_rc)
        if not self.part:
            for kind in ("comments", "vmlDrawing"):
                rel = next((r for r in src.pkg.rels(src.sh.part) if rtype(r) == kind), None)
                if rel is None or (kind == "vmlDrawing" and self._vml()):
                    continue
                part = self.pkg.bring_part(src.pkg, src.pkg.target(src.sh.part, rel))
                rid = self.pkg.add_rel(self.sh.part, rel.get("Type"), part)
                root = self.pkg.tree(part)
                for x in list(_one(root, "commentList")) if kind == "comments" else [x for x in root if local(x) == "shape"]:
                    remove(x)
                self.pkg.touch(part)
                if kind == "comments":
                    self.part, self.box = part, _one(root, "commentList")
                else:
                    new = etree.Element(f"{{{S}}}legacyDrawing")
                    new.set(RID, rid)
                    insert(self.sh.root, new)
                    self.pkg.touch(self.sh.part)
        new, who = copy.deepcopy(el), src._author(el)
        box = _one(self.pkg.tree(self.part), "authors")
        names = [x.text or "" for x in _kids(box, "author")]
        if who not in names:
            etree.SubElement(box, f"{{{S}}}author").text = who
            names.append(who)
        new.set("authorId", str(names.index(who)))
        new.set("ref", ref_of(rc))
        new.attrib.pop("shapeId", None)
        nxt = next((x for k, x in sorted(self.els.items()) if k > rc), None)
        nxt.addprevious(new) if nxt is not None else self.box.append(new)
        self.els[rc], self.words[rc] = new, src.words[old_rc]
        self.pkg.touch(self.part)
        vml = self._vml()
        if shape is not None and vml:
            s2, root = copy.deepcopy(shape), self.pkg.tree(vml)
            used = {x.get("id") for x in root}
            i = 1025
            while f"_x0000_s{i}" in used:
                i += 1
            s2.set("id", f"_x0000_s{i}")
            d = next(c for c in s2 if local(c) == "ClientData")
            for k, v in (("Row", rc[0] - 1), ("Column", rc[1] - 1)):
                next(c for c in d if local(c) == k).text = str(v)
            root.append(s2)
            self.pkg.touch(vml)


def _text(el, name) -> str:
    return (next((x.text for x in el if local(x) == name), "") or "0").strip()


# ---- charts --------------------------------------------------------------------------------------------------------------------
# what programs write differently for the same chart: its data (compared on its own), and defaults
UNSAID = set("f v t ptCount pt idx order axId crossAx axPos formatCode lang style externalData roundedCorners date1904 crosses crossBetween majorTickMark "
             "minorTickMark tickLblPos lblOffset auto lblAlgn noMultiLvlLbl plotVisOnly dispBlanksAs autoTitleDeleted layout defRPr bodyPr endParaRPr rPr "
             "pageMargins headerFooter pageSetup ln thickness marker varyColors".split())
USUAL = (("prstDash", "solid"), ("gapWidth", "150"))


def chart_facts(root) -> dict:
    """What a chart is: its kind, its title, the cells it draws, and everything else about its look."""
    plot = next((x for x in root.iter() if local(x) == "plotArea"), None)
    kinds = []
    for x in plot if plot is not None else ():
        n = local(x)
        if n.endswith("Chart"):
            way = next((c.get("val") for c in x if local(c) == "barDir"), "")
            kinds.append({"bar3DChart": "bar", "line3DChart": "line", "pie3DChart": "pie", "area3DChart": "area", "ofPieChart": "pie", "surface3DChart": "surface"}.get(n, n[:-5]) if way != "col" else "column")
    title = next((x for x in root.iter() if local(x) == "title" and local(x.getparent()) == "chart"), None)
    texts = lambda x: "".join(y.text or "" for y in x.iter() if local(y) == "t")
    look = [f for f in facts(root) if f[0] not in UNSAID and (f[0], f[1][0][1] if f[1] else "") not in USUAL and ("formatCode", "General") not in f[1]]
    return {"kind": " ".join(dict.fromkeys(kinds)), "title": texts(title) if title is not None else "",
            "look": [texts(x) for x in root.iter() if local(x) == "title" and x is not title] + look}


def spot(anchor) -> tuple:
    """Where a chart or a picture stands and how large it is."""
    return tuple((local(x), *(int(_text(x, k)) for k in ("col", "row"))) for x in anchor if local(x) in ("from", "to")) + \
        tuple((round(int(x.get("cx")) / 9525), round(int(x.get("cy")) / 9525)) for x in anchor if local(x) == "ext" and x.get("cx"))


# ---- parts nobody here can write one by one ----------------------------------------------------------------------------------
def rest(book) -> dict:
    """The other things a workbook holds, for "something else changed": pivot tables, slicers, macros, tables, names."""
    out: dict = {}
    for n in book.pkg.names():
        kind = re.sub(r"\d+$", "", posixpath.splitext(posixpath.basename(n))[0])
        if n.startswith("xl/") and not n.endswith(".rels") and kind in ("pivotTable", "slicer", "timeline", "vbaProject", "externalLink", "ctrlProp"):
            out[kind] = out.get(kind, 0) + 1
    return out


__all__ = ["Comments", "Conflict", "ORDER", "Refs", "chart_facts", "facts", "how", "insert", "rest", "same", "spot", "write"]
