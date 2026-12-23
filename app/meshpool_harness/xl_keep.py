"""A person's workbook changed and nothing else in it lost.

openpyxl writes a workbook from what it understood of it: sparklines, slicers, text boxes, form controls, threaded
comments and most of a chart's own look were gone after one changed number, so the change went into a copy "(edited)"
beside the file. Here the person's file stays the base. Only the sheets' cells, the styles and the shared texts come
from openpyxl; every other part is the person's, byte for byte. When rows, columns or sheets moved, the references in
those parts (a sparkline's cells, a chart's ranges, where a picture stands) move with them: they are put on the sheet as
hidden names while the edit runs, so xl_refs moves them with everything else.

    keep = Keep(path, wb)         # right after loading
    ... edit wb ...
    keep.save(target)             # raises Unkept when the file cannot be put together again

graft(original, edited) does the same after the fact, for an edit that moved nothing."""
from __future__ import annotations

import copy
import io
import posixpath
import re
import zipfile

from lxml import etree

from meshpool_harness import xl_refs as R

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
MC = "http://schemas.openxmlformats.org/markup-compatibility/2006"
# the children of a sheet, in the order the format asks for
_ORDER = ("sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges scenarios "
          "autoFilter sortState dataConsolidate customSheetViews mergeCells phoneticPr conditionalFormatting dataValidations "
          "hyperlinks printOptions pageMargins pageSetup headerFooter rowBreaks colBreaks customProperties cellWatches "
          "ignoredErrors smartTags drawing legacyDrawing legacyDrawingHF drawingHF picture oleObjects controls webPublishItems "
          "tableParts extLst").split()
_THEIRS = {"protectedRanges", "customProperties", "cellWatches", "ignoredErrors", "smartTags", "drawing", "legacyDrawing",
           "legacyDrawingHF", "drawingHF", "picture", "oleObjects", "controls", "webPublishItems", "tableParts", "extLst"}
_PLAIN = re.compile(r"\[Content_Types\]\.xml|_rels/\.rels|docProps/.*|xl/(?:workbook|styles|sharedStrings|metadata|calcChain)\.xml|"
                    r"xl/_rels/workbook\.xml\.rels|xl/theme/.*|xl/worksheets/(?:_rels/)?[^/]+|xl/tables/[^/]+|"
                    r"xl/comments/[^/]+|xl/comments\d*\.xml|xl/drawings/commentsDrawing\d+\.vml|.*/")
_NAME = "_mp_keep_"
_LAST_ROW, _LAST_COL = 1048576, "XFD"


class Unkept(Exception):
    """This workbook cannot be put together again with the change in it; the text says why."""


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _parse(data: bytes):
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, huge_tree=True))


def _bytes(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _rels_of(part: str) -> str:
    d, n = posixpath.split(part)
    return posixpath.join(d, "_rels", n + ".rels")


def _at(part: str, target: str) -> str:
    return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


class _Package:
    def __init__(self, data):
        with zipfile.ZipFile(data) as z:
            self.parts = {i.filename: z.read(i) for i in z.infolist() if not i.is_dir()}

    def rels(self, part: str) -> dict:
        """{id: (kind, target part or address, outside)} of a part."""
        raw = self.parts.get(_rels_of(part))
        out = {}
        for r in _parse(raw) if raw else ():
            if isinstance(r.tag, str):
                far = r.get("TargetMode") == "External"
                t = r.get("Target") or ""
                out[r.get("Id")] = (r.get("Type") or "", t if far or t.startswith("#") else _at(part, t), far)
        return out

    def set_rels(self, part: str, rels: dict) -> None:
        if not rels:
            self.parts.pop(_rels_of(part), None)
            return
        root = etree.Element(f"{{{PR}}}Relationships", nsmap={None: PR})
        for i, (kind, target, far) in rels.items():
            e = etree.SubElement(root, f"{{{PR}}}Relationship", Id=i, Type=kind,
                                 Target=target if far or target.startswith("#") else "/" + target)
            if far:
                e.set("TargetMode", "External")
        self.parts[_rels_of(part)] = _bytes(root)

    def kind(self, part: str) -> str:
        """A part's content type."""
        types = _parse(self.parts["[Content_Types].xml"])
        for e in types:
            if e.get("PartName", "").lstrip("/").lower() == part.lower():
                return e.get("ContentType") or ""
        return next((e.get("ContentType") or "" for e in types
                     if (e.get("Extension") or "").lower() == part.rpartition(".")[2].lower()), "")

    def led_to(self) -> set:
        """The parts the workbook leads to."""
        seen, todo = set(), [t for _, t, far in self.rels("").values() if not far]
        while todo:
            p = todo.pop()
            if p in seen or p not in self.parts:
                continue
            seen.add(p)
            todo += [t for _, t, far in self.rels(p).values() if not far and not t.startswith("#")]
        return seen

    def free(self, part: str) -> str:
        stem, _, ext = part.rpartition(".")
        stem = stem.rstrip("0123456789")
        have, n = {p.lower() for p in self.parts}, 1
        while f"{stem}{n}.{ext}".lower() in have:
            n += 1
        return f"{stem}{n}.{ext}"


def needed(path) -> bool:
    """Whether the workbook holds anything openpyxl would lose or write in its own way."""
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            if any(not _PLAIN.fullmatch(n) for n in names) or str(path).lower().endswith(".xlsm"):
                return True
            if re.search(rb"<(?:\w+:)?(?:tableStyle|ext)\b", z.read("xl/styles.xml") if "xl/styles.xml" in names else b""):
                return True
            for n in names:
                if n.startswith("xl/worksheets/") and n.endswith(".xml"):
                    tail = b""                                  # streamed: a big sheet is never held whole
                    with z.open(n) as f:
                        while chunk := f.read(1 << 20):
                            if re.search(rb"<(?:\w+:)?extLst|<(?:\w+:)?(?:ignoredErrors|protectedRanges)\b|\scm=\"", tail + chunk):
                                return True
                            tail = chunk[-64:]
    except (OSError, zipfile.BadZipFile, KeyError):
        return False
    return False


def graft(original, edited) -> None:
    """Put back into `edited`, a copy of `original` that openpyxl saved with other cells, everything it lost."""
    from meshpool_harness.xl_edit import open_book
    wb, rich = open_book(edited)
    k = Keep(original, wb)
    rich()
    k.save(edited)


def _comments(ws) -> dict:
    return {c.coordinate: (c.comment.text, c.comment.author) for c in ws._cells.values() if getattr(c, "comment", None)}


class Keep:
    def __init__(self, path, wb):
        self.wb = wb
        self.o = o = _Package(path)
        self.loose = {p for p in o.parts if "_rels/" not in p} - o.led_to()      # there before, led to by nothing: they stay
        self.book = next((t for k, t, _ in o.rels("").values() if k.endswith("/officeDocument")), "xl/workbook.xml")
        self.root = _parse(o.parts[self.book])
        rels = o.rels(self.book)
        self.sheets: dict = {}                                  # id(sheet object) -> (its part, its <sheet>, its title)
        self.trees: dict = {}                                   # part -> its tree, for those with references in them
        self.names: list = []                                   # (part, element, attribute or None, how, sheet, name, text)
        try:
            self._read(rels)
        except Exception as e:
            self._let_go_names()
            raise e if isinstance(e, Unkept) else Unkept(f"{type(e).__name__}: {e}") from e
        self.notes = {id(ws): _comments(ws) for ws in wb.worksheets}

    def _let_go_names(self) -> None:
        for name in self.names:
            name[4].defined_names.pop(name[5], None)

    def _read(self, rels: dict) -> None:
        wb, o = self.wb, self.o
        by_name = {s.title: s for s in wb._sheets}
        for e in self.root.iter(f"{{{M}}}sheet"):
            part = rels.get(e.get(RID + "id"), ("", "", False))[1]
            if e.get("name") not in by_name or part not in o.parts:
                raise Unkept(f"its sheet {e.get('name')!r} could not be read")
            ws = by_name[e.get("name")]
            self.sheets[id(ws)] = (part, e, ws.title)
            self._collect(ws if ws in wb.worksheets else wb.worksheets[0], part)

    # ---- references outside the cells, held as names while the edit runs
    def _hold(self, ws, part, el, attr, how, text) -> None:
        from openpyxl.workbook.defined_name import DefinedName
        name = f"{_NAME}{len(self.names)}"
        ws.defined_names[name] = DefinedName(name, attr_text=text)
        self.names.append((part, el, attr, how, ws, name, text))

    def _tree(self, part):
        if part not in self.trees:
            self.trees[part] = _parse(self.o.parts[part])
        return self.trees[part]

    def _collect(self, ws, part: str) -> None:
        q = R.quoted(ws.title) + "!"
        root = self._tree(part)

        def areas(el, attr, text):
            bits = str(text or "").split()
            if bits:
                self._hold(ws, part_, el, attr, "areas", ",".join(q + b for b in bits))

        def formula(el, attr, text):
            text = str(text or "")
            if re.search(r"\d|\$[A-Z]", text):
                own = "!" not in text
                self._hold(ws, part_, el, attr, "own" if own else "text",
                           R._REFS.sub(lambda m: m.group(0) if m.group("skip") or m.group("sheet") else q + m.group(0), text)
                           if own else text)

        def place(el):                                          # <from>/<to> of what floats over the sheet
            ends = {_local(x): x for x in el if _local(x) in ("from", "to")}
            if "from" not in ends or el.get("editAs") == "absolute":
                return
            at = {_local(x): x for x in ends["from"]}
            if at.get("row") is None or at.get("col") is None:
                return
            r, c = int(at["row"].text or 0) + 1, int(at["col"].text or 0) + 1
            self._hold(ws, part_, el, None, "row", f"{q}$A${r}:$A${_LAST_ROW}")
            self._hold(ws, part_, el, None, "col", f"{q}${_letter(c)}$1:${_LAST_COL}$1")
        part_ = part
        for top in root:
            if not isinstance(top.tag, str) or not (_local(top) in _THEIRS or _local(top) == "AlternateContent"):
                continue
            for el in top.iter():
                k = _local(el)
                if k == "sqref":
                    areas(el, None, el.text)
                elif k == "f" and len(el) == 0 and el.text:
                    formula(el, None, el.text)
                elif k == "anchor":
                    place(el)
                elif el.get("sqref"):
                    areas(el, "sqref", el.get("sqref"))
        todo, seen = [t for k, t, far in self.o.rels(part).values() if not far], {part}
        while todo:                                             # the drawing, its charts, controls, threads, pivots
            part_ = todo.pop()
            low = part_.lower()
            if part_ in seen or part_ not in self.o.parts or not low.endswith(".xml") or "/worksheets/" in low or \
                    low.startswith(("xl/tables/", "xl/comments", "xl/slicer", "xl/timeline")):
                continue
            seen.add(part_)
            if "pivotcache" in low:
                continue
            todo += [t for k, t, far in self.o.rels(part_).values() if not far]
            for el in self._tree(part_).iter():
                k = _local(el)
                if k in ("twoCellAnchor", "oneCellAnchor"):
                    place(el)
                elif k == "f" and len(el) == 0 and "!" in (el.text or ""):
                    formula(el, None, el.text)
                elif k == "threadedComment" and el.get("ref"):
                    areas(el, "ref", el.get("ref"))
                elif k == "location" and el.get("ref"):
                    areas(el, "ref", el.get("ref"))
                for a in ("textlink", "fmlaLink", "fmlaRange", "fmlaGroup", "fmlaTxbx"):
                    if el.get(a):
                        formula(el, a, el.get(a))

    def _let_go(self) -> dict:
        """Take the names out again; {part: True} of the parts whose references moved, with the new ones in place."""
        moved: dict = {}
        for part, el, attr, how, ws, name, text in self.names:
            now = getattr(ws.defined_names.pop(name, None), "attr_text", None) if ws in self.wb.worksheets else None
            if now == text or ws not in self.wb.worksheets:
                continue
            moved[part] = True
            if how in ("row", "col"):
                m = re.search(r"!\$([A-Z]+)\$(\d+)", now or "")
                was = re.search(r"!\$([A-Z]+)\$(\d+)", text)
                if m and was:
                    step = int(m.group(2)) - int(was.group(2)) if how == "row" else _number(m.group(1)) - _number(was.group(1))
                    for end in el:
                        for x in end if _local(end) in ("from", "to") else ():
                            if _local(x) == how:
                                x.text = str(max(0, int(x.text or 0) + step))
                continue
            if how == "areas":
                left = [b.rpartition("!")[2] for b in _pieces(now or "") if R.BROKEN not in b]
                new = " ".join(left)
            else:
                new = R.BROKEN if R.BROKEN in (now or R.BROKEN) else now if how == "text" else re.sub(r"(?:'(?:[^']|'')+'|[^\W\d][\w.]*)!", "", now)
            if how == "areas" and not new or how != "areas" and R.BROKEN in new and attr is None:
                _gone(el)
            elif attr:
                el.set(attr, "" if R.BROKEN in new else new)
            else:
                el.text = new
                for x in list(el.getparent()):                  # the figures of the old range
                    if _local(x) in ("numCache", "strCache", "multiLvlStrCache"):
                        el.getparent().remove(x)
        return moved

    # ---- the file again
    def save(self, target) -> None:
        moved = self._let_go()
        buf = io.BytesIO()
        self.wb.save(buf)
        try:
            self._graft(_Package(buf), moved)
        except (KeyError, ValueError, AttributeError, etree.LxmlError) as e:
            raise Unkept(f"its parts could not be put together again ({type(e).__name__}: {e})") from e
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in self.o.parts.items():
                z.writestr(name, data)

    def _graft(self, n: _Package, moved: dict) -> None:
        o, book = self.o, self.book
        nbook = next(t for k, t, _ in n.rels("").values() if k.endswith("/officeDocument"))
        nroot, nrels, rels = _parse(n.parts[nbook]), n.rels(nbook), o.rels(book)
        theirs = {e.get("name"): e for e in nroot.iter(f"{{{M}}}sheet")}
        types: dict = {}
        for part in moved:
            o.parts[part] = _bytes(self.trees[part])            # a sheet's own is written again below
        sheets = self.root.find(f"{{{M}}}sheets")
        for e in list(sheets):
            sheets.remove(e)
        ids = [int(e.get("sheetId") or 0) for _, e, _ in self.sheets.values()]
        for ws in self.wb._sheets:
            ne = theirs[ws.title]
            npart = nrels[ne.get(RID + "id")][1]
            if id(ws) in self.sheets:
                part, e, _ = self.sheets[id(ws)]
                e.set("name", ws.title)
                e.attrib.pop("state", None)
                if ne.get("state") and ne.get("state") != "visible":
                    e.set("state", ne.get("state"))
                if ws in self.wb.worksheets:
                    self._sheet(ws, part, n, npart, types)
            else:
                part = o.free("xl/worksheets/sheet1.xml")
                o.parts[part] = b""
                self._new_sheet(part, n, npart, types)
                ids.append(max(ids, default=0) + 1)
                e = etree.Element(f"{{{M}}}sheet", name=ws.title, sheetId=str(ids[-1]))
                rid = _free_id(rels)
                rels[rid] = (_office("worksheet"), part, False)
                e.set(RID + "id", rid)
            sheets.append(e)
        live = {e.get(RID + "id") for e in sheets}
        rels = {i: r for i, r in rels.items() if not (r[0].endswith(("/worksheet", "/chartsheet")) and i not in live)
                and not r[0].endswith("/calcChain")}
        for k in ("definedNames", "calcPr"):
            _swap_child(self.root, nroot, k)
        nview, view = nroot.find(f".//{{{M}}}workbookView"), self.root.find(f".//{{{M}}}workbookView")
        if nview is not None and view is not None:
            view.set("activeTab", nview.get("activeTab") or "0")
            if int(view.get("firstSheet") or 0) >= len(sheets):
                view.attrib.pop("firstSheet", None)
        self._styles(n, nrels, rels, types)
        for kind in ("sharedStrings",):
            src = next((t for k, t, _ in nrels.values() if k.endswith("/" + kind)), None)
            old = next((t for k, t, _ in rels.values() if k.endswith("/" + kind)), None)
            if src:
                part = old or o.free("xl/sharedStrings.xml").replace("1.xml", ".xml")
                o.parts[part] = n.parts[src]
                types[part] = n.kind(src)
                if not old:
                    rels[_free_id(rels)] = (_office(kind), part, False)
        o.parts[book] = _bytes(self.root)
        o.set_rels(book, rels)
        self._clean(types)

    def _sheet(self, ws, part: str, n: _Package, npart: str, types: dict) -> None:
        o, old = self.o, self._tree(part)
        new, nrels, rels = _parse(n.parts[npart]), n.rels(npart), o.rels(part)
        out = etree.Element(old.tag, nsmap={**new.nsmap, **old.nsmap})
        if old.get(f"{{{MC}}}Ignorable"):
            out.set(f"{{{MC}}}Ignorable", old.get(f"{{{MC}}}Ignorable"))
        kids = [c for c in new if isinstance(c.tag, str) and _local(c) not in _THEIRS]
        for el in old:
            k = _local(el)
            if k in _THEIRS or k == "AlternateContent":
                kids.append(el)
        rels = {i: r for i, r in rels.items() if not r[0].endswith("/hyperlink")}
        for c in kids:
            if _local(c) == "hyperlinks":
                for h in c:
                    if h.get(RID + "id"):
                        i = _free_id(rels)
                        rels[i] = nrels[h.get(RID + "id")]
                        h.set(RID + "id", i)
        kids = self._tables(ws, kids, rels, n, nrels, types)
        now = _comments(ws)
        if now != self.notes[id(ws)]:
            kids = self._notes(kids, rels, n, new, nrels, types, bool(now))
        kids.sort(key=_rank)                                    # stable: what they share keeps its order
        for c in kids:
            out.append(c)
        self._rules(old, out)
        self._arrays(old, out)
        o.parts[part] = _bytes(out)
        o.set_rels(part, rels)

    def _new_sheet(self, part: str, n: _Package, npart: str, types: dict) -> None:
        rels = {}
        for i, (kind, t, far) in n.rels(npart).items():
            if not far and t in n.parts:
                to = self.o.free(t)
                self.o.parts[to] = n.parts[t]
                types[to] = n.kind(t)
                t = to
            rels[i] = (kind, t, far)
        self.o.parts[part] = n.parts[npart]
        types[part] = n.kind(npart)
        self.o.set_rels(part, rels)

    def _tables(self, ws, kids: list, rels: dict, n: _Package, nrels: dict, types: dict) -> list:
        """Each table keeps its part and number; one the edit changed gets its new area and columns."""
        now = {}
        for k, t, _ in nrels.values():
            if k.endswith("/table"):
                r = _parse(n.parts[t])
                now[r.get("displayName")] = r
        parts = next((c for c in kids if _local(c) == "tableParts"), None)
        for i, (k, t, _) in list(rels.items()):
            if not k.endswith("/table"):
                continue
            old = _parse(self.o.parts[t])
            new = now.pop(old.get("displayName"), None)
            if new is None:
                del rels[i]
                for tp in list(parts) if parts is not None else ():
                    if tp.get(RID + "id") == i:
                        parts.remove(tp)
            elif _table_facts(old) != _table_facts(new):
                new.set("id", old.get("id"))
                self.o.parts[t] = _bytes(new)
        if now:
            raise Unkept("a table was added")
        if parts is not None:
            if len(parts):
                parts.set("count", str(len(parts)))
            else:
                kids = [c for c in kids if c is not parts]
        return kids

    def _notes(self, kids: list, rels: dict, n: _Package, new, nrels: dict, types: dict, some: bool) -> list:
        """The sheet's notes as they are now: openpyxl's, with the boxes it draws for them."""
        if any(_local(x) in ("controls", "oleObjects") for c in kids for x in c.iter()) or any(
                k.endswith("/ctrlProp") for k, _, _ in rels.values()):
            raise Unkept("it has form controls on a sheet whose notes changed")
        kids = [c for c in kids if _local(c) != "legacyDrawing"]
        rels_ = {i: r for i, r in rels.items() if not r[0].endswith("/comments")}
        drawn = {i for i, r in rels.items() if r[0].endswith("/vmlDrawing")}
        hf = {x.get(RID + "id") for c in kids for x in c.iter() if _local(x) in ("legacyDrawingHF", "drawingHF")}
        rels.clear()
        rels.update({i: r for i, r in rels_.items() if i not in drawn - hf})
        if not some:
            return kids
        for kind in ("comments", "vmlDrawing"):
            src = next(((i, t) for i, (k, t, _) in nrels.items() if k.endswith("/" + kind)), None)
            if src is None:
                raise Unkept("its notes could not be written")
            to = self.o.free("xl/comments1.xml" if kind == "comments" else "xl/drawings/vmlDrawing1.vml")
            self.o.parts[to] = n.parts[src[1]]
            types[to] = n.kind(src[1]) if kind == "comments" else "application/vnd.openxmlformats-officedocument.vmlDrawing"
            i = _free_id(rels)
            rels[i] = (_office(kind), to, False)
            if kind == "vmlDrawing":
                e = etree.Element(f"{{{M}}}legacyDrawing")
                e.set(RID + "id", i)
                kids.append(e)
        return kids

    def _rules(self, old, out) -> None:
        """A colour rule's link to its newer part (a data bar's own colours), which openpyxl leaves out."""
        def rules(root):
            by: dict = {}
            for r in root.iter(f"{{{M}}}cfRule"):
                by.setdefault(r.get("type"), []).append(r)
            return by
        a, b = rules(old), rules(out)
        for kind, was in a.items():
            if len(was) == len(b.get(kind, [])):
                for x, y in zip(was, b[kind]):
                    ext = x.find(f"{{{M}}}extLst")
                    if ext is not None and y.find(f"{{{M}}}extLst") is None:
                        y.append(copy.deepcopy(ext))

    def _arrays(self, old, out) -> None:
        """A formula that spills (=UNIQUE(...)) is marked on its cell; without the mark Excel shows {=UNIQUE(...)}."""
        had = {}
        for c in old.iter(f"{{{M}}}c"):
            if c.get("cm"):
                f = c.find(f"{{{M}}}f")
                had[(f.text if f is not None else None)] = c.get("cm")
        for c in out.iter(f"{{{M}}}c") if had else ():
            f = c.find(f"{{{M}}}f")
            if f is not None and f.get("t") == "array" and f.text in had:
                c.set("cm", had[f.text])

    def _styles(self, n: _Package, nrels: dict, rels: dict, types: dict) -> None:
        src = next(t for k, t, _ in nrels.values() if k.endswith("/styles"))
        part = next((t for k, t, _ in rels.values() if k.endswith("/styles")), None)
        if part is None:
            part = "xl/styles.xml"
            rels[_free_id(rels)] = (_office("styles"), part, False)
            self.o.parts[part] = n.parts[src]
            types[part] = n.kind(src)
            return
        old, new = _parse(self.o.parts[part]), _parse(n.parts[src])
        root = etree.Element(new.tag, nsmap={**new.nsmap, **old.nsmap})
        if old.get(f"{{{MC}}}Ignorable"):
            root.set(f"{{{MC}}}Ignorable", old.get(f"{{{MC}}}Ignorable"))
        for c in list(new):
            if _local(c) not in ("tableStyles", "extLst"):
                root.append(c)
        for c in list(old):
            if _local(c) in ("tableStyles", "extLst"):
                root.append(c)
        self.o.parts[part] = _bytes(root)

    def _clean(self, types: dict) -> None:
        """Parts nothing leads to any more go, and every part has its type named."""
        o = self.o
        seen = o.led_to()
        for p in list(o.parts):
            if p == "[Content_Types].xml" or p == "_rels/.rels" or p in seen or p in self.loose:
                continue
            m = re.fullmatch(r"(.*?)_rels/([^/]+)\.rels", p)
            if not (m and m.group(1) + m.group(2) in seen):
                del o.parts[p]
        root = _parse(o.parts["[Content_Types].xml"])
        for e in list(root):
            name = (e.get("PartName") or "").lstrip("/")
            if name and name not in o.parts:
                root.remove(e)
        named = {(e.get("PartName") or "").lstrip("/") for e in root}
        ends = {(e.get("Extension") or "").lower(): e.get("ContentType") for e in root if e.get("Extension")}
        for p, kind in types.items():
            if p in o.parts and p not in named and kind and ends.get(p.rpartition(".")[2].lower()) != kind:
                etree.SubElement(root, f"{{{CT}}}Override", PartName="/" + p, ContentType=kind)
        o.parts["[Content_Types].xml"] = _bytes(root)


def _office(kind: str) -> str:
    return "http://schemas.openxmlformats.org/officeDocument/2006/relationships/" + kind


def _free_id(rels: dict) -> str:
    k = 1
    while f"rIdM{k}" in rels:
        k += 1
    return f"rIdM{k}"


def _rank(c) -> int:
    k = _local(c)
    if k == "AlternateContent":
        k = next((_local(x) for x in c.iter() if _local(x) in _ORDER and x is not c), "controls")
    return _ORDER.index(k) if k in _ORDER else len(_ORDER)


def _swap_child(root, new, kind: str) -> None:
    """`kind` of a workbook as openpyxl has it now, in its place."""
    order = ("fileVersion fileSharing workbookPr workbookProtection bookViews sheets functionGroups externalReferences "
             "definedNames calcPr oleSize customWorkbookViews pivotCaches").split()
    old, got = root.find(f"{{{M}}}{kind}"), new.find(f"{{{M}}}{kind}")
    if old is not None:
        root.remove(old)
    if got is None or not (len(got) or kind == "calcPr"):
        return
    before = [c for c in root if _local(c) in order and order.index(_local(c)) < order.index(kind)]
    if before:
        before[-1].addnext(got)
    else:
        root.insert(0, got)


def _table_facts(t) -> tuple:
    cols = [(c.get("name"), c.get("totalsRowLabel"), *((_local(x), x.text) for x in c)) for c in t.iter(f"{{{M}}}tableColumn")]
    return t.get("ref"), t.get("totalsRowCount") or "0", cols


def _pieces(text: str) -> list:
    return re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", text)


def _letter(c: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def _number(letters: str) -> int:
    from openpyxl.utils import column_index_from_string
    return column_index_from_string(letters)


def _gone(el) -> None:
    """What a reference belonged to, taken out because the cells it read are gone: a sparkline, a rule, a chart's
    series; a name or labels only leave the series without them."""
    up = {"sparkline", "conditionalFormatting", "dataValidation", "threadedComment", "ignoredError", "protectedRange"}
    at = el
    while at is not None:
        k = _local(at)
        if k in ("tx", "cat", "xVal"):
            break
        if k in up or k == "ser":
            break
        at = at.getparent()
    if at is not None and at.getparent() is not None:
        holder = at.getparent()
        holder.remove(at)
        if not len(holder) and _local(holder) in ("sparklines", "conditionalFormattings", "dataValidations", "ignoredErrors",
                                                  "protectedRanges"):
            top = holder.getparent()
            top.remove(holder)
            if _local(top) in ("sparklineGroup", "ext") and top.getparent() is not None:
                top.getparent().remove(top)
    elif el.text:
        el.text = R.BROKEN
