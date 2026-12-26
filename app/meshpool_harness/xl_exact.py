"""A person's workbook changed and nothing else in it touched.

openpyxl writes a workbook from what it understood of it: sparklines, slicers, text boxes, form controls, threaded
comments, custom colours and most of a chart's own look are gone after one changed number, and every sheet is written
anew. Here the person's file stays the base. The workbook is saved by openpyxl twice, once as it was read and once with
the change; what differs between the two is the change, and only that is put into the person's own parts: a cell, a row's
height, a name, a rule's area. Every other part stays byte for byte.

When rows, columns or sheets move, the references openpyxl does not know (a sparkline's cells, a chart's ranges, where a
picture stands) move too: they stand on the sheets as hidden names while the edit runs, so xl_refs moves them along.

    keep = Exact(path, wb)        # right after loading
    ... edit wb ...
    keep.let_go()                 # the hidden names go again
    keep.save(part)               # raises Unkept when the change cannot be put into the file

xl_values.fill then works out the formulas that depend on the change, and settle() puts back the results that came out the
same, as they were written before."""
from __future__ import annotations

import copy
import io
import posixpath
import zipfile

from lxml import etree

from meshpool_harness import xl_refs as R

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
Q = f"{{{M}}}"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "http://schemas.openxmlformats.org/package/2006/relationships"
CT = "http://schemas.openxmlformats.org/package/2006/content-types"
_ORDER = ("sheetPr dimension sheetViews sheetFormatPr cols sheetData sheetCalcPr sheetProtection protectedRanges scenarios "
          "autoFilter sortState dataConsolidate customSheetViews mergeCells phoneticPr conditionalFormatting dataValidations "
          "hyperlinks printOptions pageMargins pageSetup headerFooter rowBreaks colBreaks customProperties cellWatches "
          "ignoredErrors smartTags drawing legacyDrawing legacyDrawingHF drawingHF picture oleObjects controls webPublishItems "
          "tableParts extLst").split()
_BOOK = ("fileVersion fileSharing workbookPr workbookProtection bookViews sheets functionGroups externalReferences definedNames "
         "calcPr oleSize customWorkbookViews pivotCaches").split()
_STYLES = "numFmts fonts fills borders cellStyleXfs cellXfs cellStyles dxfs tableStyles colors extLst".split()
# what openpyxl writes too, merged by what differs between its two copies
_MERGED = ("sheetPr sheetViews sheetFormatPr sheetCalcPr sheetProtection scenarios autoFilter sortState mergeCells printOptions "
           "pageMargins pageSetup headerFooter rowBreaks colBreaks").split()
_OUTSIDE = ("protectedRanges", "ignoredErrors", "drawing", "legacyDrawing", "oleObjects", "controls", "extLst", "AlternateContent")
_NAME, _LAST_ROW, _LAST_COL = "_mp_keep_", 1048576, "XFD"
_SIGNS = {**dict.fromkeys(map(ord, "+-*/^&=<>,;:{})%'\"@!#$~?|\\[]"), " "), ord("("): "( "}
_ANYTIME = ("INDIRECT(", "OFFSET(", "NOW(", "TODAY(", "RAND", "ROW(", "ROWS(", "COLUMN", "CELL(", "INFO(", "SHEET", "[")


class Unkept(Exception):
    """The change cannot be put into this workbook; the text says why."""


def _local(el) -> str:
    return etree.QName(el).localname if isinstance(el.tag, str) else ""


def _parse(data: bytes):
    return etree.fromstring(data, etree.XMLParser(resolve_entities=False, huge_tree=True))


def _bytes(root) -> bytes:
    return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _kids(el, kind: str = "") -> list:
    return [] if el is None else [c for c in el if isinstance(c.tag, str) and (not kind or _local(c) == kind)]


def _kid(el, kind: str):
    return next(iter(_kids(el, kind)), None)


def _sig(el, skip=()) -> tuple | None:
    """What an element says, without its layout."""
    if el is None:
        return None
    text = el.text if el.text and (el.text.strip() or not len(el)) else ""
    return _local(el), tuple(sorted((k, v) for k, v in el.attrib.items() if k not in skip)), text or "", tuple(_sig(c) for c in _kids(el))


def _rels_of(part: str) -> str:
    d, n = posixpath.split(part)
    return posixpath.join(d, "_rels", n + ".rels")


def _at(part: str, target: str) -> str:
    return target.lstrip("/") if target.startswith("/") else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))


def _office(kind: str) -> str:
    return "http://schemas.openxmlformats.org/officeDocument/2006/relationships/" + kind


def _free_id(rels: dict) -> str:
    k = 1
    while f"rIdM{k}" in rels:
        k += 1
    return f"rIdM{k}"


def _letter(c: int) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(c)


def _number(letters: str) -> int:
    from openpyxl.utils import column_index_from_string
    return column_index_from_string(letters)


def _split(ref: str) -> tuple[int, int]:
    """(row, column) of "B12"."""
    k = next(i for i, ch in enumerate(ref) if ch.isdigit())
    return int(ref[k:]), _number(ref[:k])


class _Package:
    def __init__(self, data):
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            self.infos = {i.filename: i for i in z.infolist() if not i.is_dir()}
            self.parts = {n: z.read(i) for n, i in self.infos.items()}
        self.book = next((t for k, t, _ in self.rels("").values() if k.endswith("/officeDocument")), "xl/workbook.xml")

    def rels(self, part: str) -> dict:
        """{id: (kind, target part or address, outside)} of a part."""
        raw, out = self.parts.get(_rels_of(part)), {}
        for r in _parse(raw) if raw else ():
            if isinstance(r.tag, str):
                far = r.get("TargetMode") == "External"
                t = r.get("Target") or ""
                out[r.get("Id")] = (r.get("Type") or "", t if far or t.startswith("#") else _at(part, t), far)
        return out

    def set_rels(self, part: str, rels: dict) -> None:
        """Take out what `rels` no longer has and add what is new; the others stay as they are written."""
        name, was = _rels_of(part), self.rels(part)
        if was == rels:
            return
        root = _parse(self.parts[name]) if name in self.parts else etree.Element(f"{{{PR}}}Relationships", nsmap={None: PR})
        for e in _kids(root):
            if e.get("Id") not in rels:
                root.remove(e)
        for i, (kind, target, far) in rels.items():
            if i not in was:
                e = etree.SubElement(root, f"{{{PR}}}Relationship", Id=i, Type=kind,
                                     Target=target if far or target.startswith("#") else "/" + target)
                if far:
                    e.set("TargetMode", "External")
        if len(root):
            self.parts[name] = _bytes(root)
        else:
            self.parts.pop(name, None)

    def kind(self, part: str) -> str:
        """A part's content type."""
        types = _kids(_parse(self.parts["[Content_Types].xml"]))
        return next((e.get("ContentType") for e in types if e.get("PartName", "").lstrip("/").lower() == part.lower()), None) or next(
            (e.get("ContentType") for e in types if (e.get("Extension") or "").lower() == part.rpartition(".")[2].lower()), "")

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
        stem, have, n = stem.rstrip("0123456789"), {p.lower() for p in self.parts}, 1
        while f"{stem}{n}.{ext}".lower() in have:
            n += 1
        return f"{stem}{n}.{ext}"


def _merge(p, b, o) -> None:
    """Put into `p` what differs between `b` and `o`, two copies openpyxl wrote of the same thing."""
    if _sig(b) == _sig(o):
        return
    for k in {*b.attrib, *o.attrib}:
        if b.get(k) != o.get(k):
            if o.get(k) is None:
                p.attrib.pop(k, None)
            else:
                p.set(k, o.get(k))
    if not len(o) and (b.text or "") != (o.text or ""):
        p.text = o.text
    order = list(dict.fromkeys(_local(c) for c in _kids(o)))
    for kind in dict.fromkeys([_local(c) for c in _kids(b)] + order):
        ps, bs, os_ = (_kids(x, kind) for x in (p, b, o))
        if [_sig(x) for x in bs] == [_sig(x) for x in os_]:
            continue
        if len(ps) == len(bs) == len(os_):
            for x in zip(ps, bs, os_):
                _merge(*x)
            continue
        for x in ps:
            p.remove(x)
        before = [c for c in _kids(p) if _local(c) in order[:order.index(kind)]] if kind in order else []
        at = p.index(before[-1]) + 1 if before else 0
        for k, x in enumerate(os_):
            p.insert(at + k, copy.deepcopy(x))
    if p.get("count") is not None and b.get("count") is not None:
        p.set("count", str(len(_kids(p))))


def _insert(root, el, order) -> None:
    """`el` among the children of `root`, where the format wants it."""
    rank = order.index(_local(el))
    before = [c for c in _kids(root) if _local(c) in order and order.index(_local(c)) <= rank]
    if before:
        before[-1].addnext(el)
    else:
        root.insert(0, el)


class Exact:
    def __init__(self, path, wb):
        with open(path, "rb") as f:
            self.was = f.read()
        self.path, self.wb, self.o = path, wb, _Package(self.was)
        o = self.o
        self.root, self.sheets, self.trees = _parse(o.parts[o.book]), {}, {}     # sheets: id(sheet) -> (part, <sheet>, title)
        self.names: list = []                                   # (part, element, attribute or None, how, sheet, name, text)
        self.moved, self.values, self.held = set(), {}, True    # values: results taken out until they are worked out again
        try:
            self._read()
        except Exception as e:
            self.let_go()
            raise e if isinstance(e, Unkept) else Unkept(f"{type(e).__name__}: {e}") from e
        self.notes = {id(ws): _notes_of(ws) for ws in wb.worksheets}

    # ---- references outside the cells, held as names while the edit runs --------------------------------------------
    def _read(self) -> None:
        wb, o, rels = self.wb, self.o, self.o.rels(self.o.book)
        by_name = {s.title: s for s in wb._sheets}
        for e in self.root.iter(Q + "sheet"):
            part = rels.get(e.get(RID + "id"), ("", "", False))[1]
            if e.get("name") not in by_name or part not in o.parts:
                raise Unkept(f"its sheet {e.get('name')!r} could not be read")
            ws = by_name[e.get("name")]
            self.sheets[id(ws)] = (part, e, ws.title)
            self._collect(ws if ws in wb.worksheets else wb.worksheets[0], part)
        for kind, part, far in rels.values():
            if kind.endswith("/pivotCacheDefinition") and not far and part in o.parts:
                for el in self._tree(part).iter(Q + "worksheetSource"):
                    ws = by_name.get(el.get("sheet"))
                    if ws is not None and el.get("ref"):
                        self._hold(ws, part, el, None, "source", f"{R.quoted(ws.title)}!{el.get('ref')}")

    def _hold(self, ws, part, el, attr, how, text) -> None:
        from openpyxl.workbook.defined_name import DefinedName
        name = f"{_NAME}{len(self.names)}"
        ws.defined_names[name] = DefinedName(name, attr_text=text)
        self.names.append((part, el, attr, how, ws, name, text))

    def _tree(self, part):
        if part not in self.trees:
            self.trees[part] = _parse(self.o.parts[part])
        return self.trees[part]

    def _collect(self, ws, sheet_part: str) -> None:
        q = R.quoted(ws.title) + "!"
        part = sheet_part

        def areas(el, attr, text):
            if str(text or "").split():
                self._hold(ws, part, el, attr, "areas", ",".join(q + b for b in text.split()))

        def formula(el, attr, text):
            if any(True for _ in R.refs(text)) or ":" in text:
                own = "!" not in text
                self._hold(ws, part, el, attr, "own" if own else "text",
                           R._REFS.sub(lambda m: m.group(0) if m.group("skip") or m.group("sheet") else q + m.group(0), text) if own else text)

        def place(el):                                          # <from> and <to> of what floats over the sheet
            top = next((x for x in _kids(el) if _local(x) == "from"), None)
            at = {_local(x): x for x in _kids(top)}
            if "row" in at and "col" in at and el.get("editAs") != "absolute":
                r, c = int(at["row"].text or 0) + 1, int(at["col"].text or 0) + 1
                self._hold(ws, part, el, None, "row", f"{q}$A${r}:$A${_LAST_ROW}")
                self._hold(ws, part, el, None, "col", f"{q}${_letter(c)}$1:${_LAST_COL}$1")

        def look(el):
            k = _local(el)
            if k in ("twoCellAnchor", "oneCellAnchor", "anchor"):
                place(el)
            elif k == "sqref":
                areas(el, None, el.text)
            elif k == "f" and not len(el) and el.text:
                formula(el, None, el.text)
            elif k in ("threadedComment", "location") and el.get("ref"):
                areas(el, "ref", el.get("ref"))
            elif el.get("sqref"):
                areas(el, "sqref", el.get("sqref"))
            for a in ("textlink", "fmlaLink", "fmlaRange", "fmlaGroup", "fmlaTxbx"):
                if el.get(a):
                    formula(el, a, el.get(a))
        for top in _kids(self._tree(part)):
            for el in top.iter() if _local(top) in _OUTSIDE else ():
                look(el)
        todo, seen = [t for _, t, far in self.o.rels(part).values() if not far], {part}
        while todo:                                             # the drawing, its charts, controls, threads, pivots
            part = todo.pop()
            low = part.lower()
            if part in seen or part not in self.o.parts or not low.endswith(".xml") or any(
                    x in low for x in ("/worksheets/", "xl/tables/", "xl/comments", "xl/slicer", "xl/timeline", "pivotcache")):
                continue
            seen.add(part)
            todo += [t for _, t, far in self.o.rels(part).values() if not far]
            for el in self._tree(part).iter():
                look(el)

    def let_go(self) -> None:
        """Take the names out again, and give each reference that moved its new place."""
        names, self.names = self.names, []
        for part, el, attr, how, ws, name, text in names:
            now = getattr(ws.defined_names.pop(name, None), "attr_text", None)
            if now == text or ws not in self.wb.worksheets:
                continue
            self.moved.add(part)
            broken = now is None or R.BROKEN in now
            if how in ("row", "col"):
                if broken:
                    continue
                a, b = (x.partition(":")[0].rpartition("!")[2].split("$") for x in (text, now))
                step = int(b[2]) - int(a[2]) if how == "row" else _number(b[1]) - _number(a[1])
                for x in [x for end in _kids(el) if _local(end) in ("from", "to") for x in _kids(end, how)]:
                    x.text = str(max(0, int(x.text or 0) + step))
            elif how == "source":
                if not broken:
                    sheet = now.rpartition("!")[0]
                    el.set("sheet", sheet[1:-1].replace("''", "'") if sheet.startswith("'") else sheet)
                    el.set("ref", now.rpartition("!")[2].replace("$", ""))
            else:
                bits = [b.rpartition("!")[2] for b in _areas_in(now or "") if R.BROKEN not in b]
                new = " ".join(bits) if how == "areas" else "" if broken else now if how == "text" else _own(now)
                if not new and attr != "textlink":
                    _gone(el)
                elif attr:
                    el.set(attr, new)
                else:
                    el.text = new
                    for x in _kids(el.getparent()):              # the figures of the old range
                        if _local(x) in ("numCache", "strCache", "multiLvlStrCache"):
                            el.getparent().remove(x)

    # ---- the file again ----------------------------------------------------------------------------------------------
    def save(self, target, edited: bytes) -> None:
        """Write the person's workbook with the change in it. edited: the workbook as openpyxl saved it."""
        from meshpool_harness.xl_edit import open_book
        try:
            wb, rich = open_book(self.path)
            rich()
            buf = io.BytesIO()
            wb.save(buf)
            self._graft(_Package(buf.getvalue()), _Package(edited))
        except Exception as e:  # noqa: BLE001 - whatever the file holds that was not foreseen: the caller has another way
            raise e if isinstance(e, Unkept) else Unkept(f"{type(e).__name__}: {e}") from e
        o = self.o
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in o.parts.items():
                z.writestr(o.infos.get(name, name), data, compress_type=zipfile.ZIP_DEFLATED)

    def _graft(self, b: _Package, n: _Package) -> None:
        o, before = self.o, self.o.led_to()
        self.b, self.n, self.types = b, n, {}
        self.styles = _Styles(self)
        broot, nroot = _parse(b.parts[b.book]), _parse(n.parts[n.book])
        brels, nrels, rels = b.rels(b.book), n.rels(n.book), o.rels(o.book)
        theirs = {e.get("name"): e for e in nroot.iter(Q + "sheet")}
        mine = {e.get("name"): e for e in broot.iter(Q + "sheet")}
        for part in self.moved:
            o.parts[part] = _bytes(self.trees[part])
        sheets, now, changed = _kid(self.root, "sheets"), [], False
        ids = [int(e.get("sheetId") or 0) for _, e, _ in self.sheets.values()]
        seeds, self.formulas_moved, whole = set(), False, False
        for ws in self.wb._sheets:
            ne = theirs[ws.title]
            npart = nrels[ne.get(RID + "id")][1]
            if id(ws) in self.sheets:
                part, e, title = self.sheets[id(ws)]
                if title != ws.title or mine[title].get("state") != ne.get("state"):
                    changed = True
                    e.set("name", ws.title)
                    e.attrib.pop("state", None)
                    if ne.get("state") and ne.get("state") != "visible":
                        e.set("state", ne.get("state"))
                if ws in self.wb.worksheets:
                    s = _Sheet(self, ws, part, brels[mine[title].get(RID + "id")][1], npart)
                    s.patch()
                    seeds |= {(ws.title, *k) for k in s.touched}
                    whole = whole or s.shrunk
            else:
                changed = True
                seeds |= {(ws.title, *k) for k in ws._cells}
                part = o.free("xl/worksheets/sheet1.xml")
                self._copy(n, npart, part)
                ids.append(max(ids, default=0) + 1)
                e = etree.Element(Q + "sheet", name=ws.title, sheetId=str(ids[-1]))
                if ne.get("state") and ne.get("state") != "visible":
                    e.set("state", ne.get("state"))
                i = _free_id(rels)
                rels[i] = (_office("worksheet"), part, False)
                e.set(RID + "id", i)
            now.append(e)
        if changed or [id(x) for x in now] != [id(x) for x in _kids(sheets)]:
            changed = True
            whole = whole or len(now) < len(_kids(sheets)) or any(id(e) not in {id(x) for x in now} for e in _kids(sheets))
            for e in _kids(sheets):
                sheets.remove(e)
            sheets.extend(now)
        live = {e.get(RID + "id") for e in now}
        rels = {i: r for i, r in rels.items() if i in live or not r[0].endswith(("/worksheet", "/chartsheet"))}
        self._book(broot, nroot, changed)
        dirty = self._stale(seeds, whole) if seeds or whole else False
        if dirty:
            calc = _kid(self.root, "calcPr")
            if calc is None:
                calc = etree.Element(Q + "calcPr")
                _insert(self.root, calc, _BOOK)
            calc.set("fullCalcOnLoad", "1")
        if self.formulas_moved or changed:                       # Excel makes this list again when it is not there
            rels = {i: r for i, r in rels.items() if not r[0].endswith("/calcChain")}
        self.styles.write()
        if _sig(self.root) != _sig(_parse(o.parts[o.book])):
            o.parts[o.book] = _bytes(self.root)
        o.set_rels(o.book, rels)
        self._clean(before)

    def _book(self, broot, nroot, changed: bool) -> None:
        """Names that changed, and which sheet is open when the sheets did."""
        def named(root) -> dict:
            titles = [e.get("name") for e in root.iter(Q + "sheet")]
            return {(d.get("name"), titles[int(d.get("localSheetId"))] if d.get("localSheetId") else None): d for d in root.iter(Q + "definedName")}
        was = {t: ws.title for ws in self.wb._sheets if id(ws) in self.sheets for t in [self.sheets[id(ws)][2]]}
        old = {(n, was.get(s, s) if s else None): d for (n, s), d in named(broot).items() if not s or s in was}
        new, box = named(nroot), _kid(self.root, "definedNames")
        titles = [ws.title for ws in self.wb._sheets]
        first = [t for _, _, t in self.sheets.values()]
        have = {}
        for d in _kids(box):
            s = first[int(d.get("localSheetId"))] if d.get("localSheetId") else None
            if s and s not in was:                               # its sheet is gone
                box.remove(d)
                continue
            key = (d.get("name"), was[s] if s else None)
            have[key] = d
            if s:
                d.set("localSheetId", str(titles.index(was[s])))
        for key in {**old, **new}:
            a, b, d = old.get(key), new.get(key), have.get(key)
            if b is None:
                if d is not None and a is not None:
                    box.remove(d)
            elif a is None or (a.text or "") != (b.text or ""):
                if d is not None:
                    d.text = b.text
                    continue
                if box is None:
                    box = etree.Element(Q + "definedNames")
                    _insert(self.root, box, _BOOK)
                d = copy.deepcopy(b)
                if key[1]:
                    d.set("localSheetId", str(titles.index(key[1])))
                box.append(d)
        if box is not None and not len(box):
            self.root.remove(box)
        view, nview, bview = (next(r.iter(Q + "workbookView"), None) for r in (self.root, nroot, broot))
        if view is not None and nview is not None and (changed or bview.get("activeTab") != nview.get("activeTab")):
            view.set("activeTab", nview.get("activeTab") or "0")
            if int(view.get("firstSheet") or 0) >= len(titles):
                view.attrib.pop("firstSheet", None)

    def _copy(self, n: _Package, src: str, to: str) -> None:
        """A part openpyxl made, with all it leads to, under names of its own."""
        rels, data = {}, n.parts[src]
        if "/worksheets/" in src:
            root = _parse(data)
            _inline(root, n)
            for el in root.iter(Q + "c", Q + "row", Q + "col", Q + "cfRule"):
                k = {"col": "style", "cfRule": "dxfId"}.get(_local(el), "s")
                if el.get(k):
                    el.set(k, self.styles.dxf(el.get(k)) if k == "dxfId" else self.styles.xf(el.get(k)))
            data = _bytes(root)
        self.o.parts[to], self.types[to] = data, n.kind(src)
        for i, (kind, t, far) in n.rels(src).items():
            if not far and t in n.parts:
                new = self.o.free(t)
                self.o.parts[new] = b""
                self._copy(n, t, new)
                t = new
            rels[i] = (kind, t, far)
        self.o.parts.pop(_rels_of(to), None)
        self.o.set_rels(to, rels)

    # ---- results that no longer hold -----------------------------------------------------------------------------------
    def _stale(self, seeds: set, whole: bool) -> bool:
        """Take out the stored results that depend on the change; xl_values.fill works them out again. The others stay."""
        cells = {}
        for ws in self.wb.worksheets:
            for (r, c), cell in ws._cells.items():
                v = getattr(cell, "value", None)
                v = getattr(v, "text", v) if not isinstance(v, str) else v
                if R._is_formula(v):
                    cells[(ws.title, r, c)] = v
        dirty = set(cells) if whole else _depends(self.wb, cells, seeds)
        for ws in self.wb.worksheets:
            if id(ws) not in self.sheets:
                continue
            part = self.sheets[id(ws)][0]
            want, root = {(r, c) for t, r, c in dirty if t == ws.title}, self._tree(part)
            hit = False
            for c in root.iter(Q + "c") if want else ():
                v = _kid(c, "v")
                if v is None or not v.text or _kid(c, "f") is None or _split(c.get("r")) not in want:
                    continue
                self.values.setdefault(part, {})[c.get("r")] = (c.get("t"), v.text)
                c.remove(v)
                c.attrib.pop("t", None)
                hit = True
            if hit:
                self.o.parts[part] = _bytes(root)
        return bool(dirty)

    def settle(self, path) -> None:
        """After xl_values.fill: a result that came out as it was is written as it was."""
        if not self.values:
            return
        with zipfile.ZipFile(path) as z:
            infos, parts = z.infolist(), {i.filename: z.read(i) for i in z.infolist()}
        old, hit = _Package(self.was).parts, False
        for part, was in self.values.items():
            root, same = _parse(parts[part]), 0
            for c in root.iter(Q + "c"):
                v, w = _kid(c, "v"), was.get(c.get("r"))
                if w and v is not None and (c.get("t"), v.text) != w and _alike((c.get("t"), v.text), w):
                    v.text = w[1]
                    c.attrib.pop("t", None)
                    if w[0]:
                        c.set("t", w[0])
                    same += 1
            data = _bytes(root) if same else parts[part]
            if part in old and _sig(_parse(old[part])) == _sig(root):
                data = old[part]
            hit = hit or data != parts[part]
            parts[part] = data
        if hit:
            from pathlib import Path
            new = Path(path).with_name(f".{Path(path).name}.settle")
            with zipfile.ZipFile(new, "w", zipfile.ZIP_DEFLATED) as z:
                for i in infos:
                    z.writestr(i, parts[i.filename], compress_type=zipfile.ZIP_DEFLATED)
            new.replace(path)

    def _clean(self, before: set) -> None:
        """Parts that nothing leads to any more go; those nothing led to before stay. New parts have their type named."""
        o = self.o
        for p in before - o.led_to():
            o.parts.pop(p, None)
            o.parts.pop(_rels_of(p), None)
        root, n = _parse(o.parts["[Content_Types].xml"]), 0
        for e in _kids(root, "Override"):
            if (e.get("PartName") or "").lstrip("/") not in o.parts and (e.get("PartName") or "").lstrip("/") in before:
                root.remove(e)
                n += 1
        named = {(e.get("PartName") or "").lstrip("/") for e in _kids(root)}
        ends = {(e.get("Extension") or "").lower(): e.get("ContentType") for e in _kids(root, "Default")}
        for p, kind in self.types.items():
            if p in o.parts and p not in named and kind and ends.get(p.rpartition(".")[2].lower()) != kind:
                etree.SubElement(root, f"{{{CT}}}Override", PartName="/" + p, ContentType=kind)
                n += 1
        if n:
            o.parts["[Content_Types].xml"] = _bytes(root)


class _Styles:
    """The person's styles with new ones added at the end. openpyxl's numbers are not always theirs."""

    def __init__(self, x: Exact):
        self.o, self.n = x.o, x.n
        self.part = next((t for k, t, _ in x.o.rels(x.o.book).values() if k.endswith("/styles")), None)
        if self.part is None:
            raise Unkept("it has no styles")
        self.root = _parse(x.o.parts[self.part])
        self.theirs = _parse(x.n.parts[next(t for k, t, _ in x.n.rels(x.n.book).values() if k.endswith("/styles"))])
        base = _parse(x.b.parts[next(t for k, t, _ in x.b.rels(x.b.book).values() if k.endswith("/styles"))])
        self.same = min(len(_kids(_kid(base, "cellXfs"))), len(_kids(_kid(self.root, "cellXfs"))))
        self.known, self.rules, self.new = {}, {}, False

    def seen(self, theirs, own) -> None:
        self.known.setdefault(theirs or "0", own or "0")

    def _box(self, kind: str):
        box = _kid(self.root, kind)
        if box is None:
            box = etree.Element(Q + kind, count="0")
            _insert(self.root, box, _STYLES)
        return box

    def _put(self, kind: str, el) -> str:
        """The number of `el` in the person's list, added when it is not there."""
        box = self._box(kind)
        have = [_sig(c) for c in _kids(box)]
        if _sig(el) in have:
            return str(have.index(_sig(el)))
        box.append(copy.deepcopy(el))
        box.set("count", str(len(have) + 1))
        self.new = True
        return str(len(have))

    def xf(self, i) -> str:
        i = i or "0"
        if i not in self.known:
            self.known[i] = i if int(i) < self.same else self._add(int(i))
        return self.known[i]

    def _add(self, i: int) -> str:
        el = copy.deepcopy(_kids(_kid(self.theirs, "cellXfs"))[i])
        for attr, kind in (("fontId", "fonts"), ("fillId", "fills"), ("borderId", "borders")):
            el.set(attr, self._put(kind, _kids(_kid(self.theirs, kind))[int(el.get(attr) or 0)]))
        el.set("numFmtId", self.number(el.get("numFmtId") or "0"))

        def style_names(root):
            return {c.get("xfId"): c.get("name") for c in _kids(_kid(root, "cellStyles"))}
        name = style_names(self.theirs).get(el.get("xfId"))
        el.set("xfId", next((k for k, v in style_names(self.root).items() if v == name), "0"))
        for a, on in (("applyFont", el.get("fontId")), ("applyFill", el.get("fillId")), ("applyBorder", el.get("borderId")),
                      ("applyNumberFormat", el.get("numFmtId"))):
            if on != "0":
                el.set(a, "1")
        return self._put("cellXfs", el)

    def number(self, i: str) -> str:
        code = next((c.get("formatCode") for c in _kids(_kid(self.theirs, "numFmts")) if c.get("numFmtId") == i), None)
        if code is None:
            return i
        box = _kids(_kid(self.root, "numFmts"))
        got = next((c.get("numFmtId") for c in box if c.get("formatCode") == code), None)
        if got is None:
            got = str(max([163, *(int(c.get("numFmtId")) for c in box)]) + 1)
            self._put("numFmts", etree.Element(Q + "numFmt", numFmtId=got, formatCode=code))
        return got

    def dxf(self, i: str) -> str:
        if i not in self.rules:
            self.rules[i] = self._put("dxfs", _kids(_kid(self.theirs, "dxfs"))[int(i)])
        return self.rules[i]

    def write(self) -> None:
        if self.new:
            self.o.parts[self.part] = _bytes(self.root)


class _Sheet:
    """One sheet of the person's file, and the same sheet as openpyxl wrote it before (b) and after (n) the change."""

    def __init__(self, x: Exact, ws, part: str, bpart: str, npart: str):
        self.x, self.ws, self.part, self.npart, self.bpart = x, ws, part, npart, bpart
        self.root = x._tree(part)
        self.b, self.n = _parse(x.b.parts[bpart]), _parse(x.n.parts[npart])
        _inline(self.b, x.b)
        _inline(self.n, x.n)
        self.moves = [(axis, R.RowMap(at, n)) for axis, at, n in getattr(ws, "mp_moves", ())]
        self.touched: set = set()                               # cells whose content is another one
        self.shrunk = any(m.n < 0 for _, m in self.moves)
        self.rels = x.o.rels(part)

    def to(self, r: int, c: int):
        """Where a cell of the old sheet stands now, or None when it is gone."""
        for axis, m in self.moves:
            if axis == "row":
                r = m.one(r)
            else:
                c = m.one(c)
            if r is None or c is None:
                return None
        return r, c

    def area(self, ref: str) -> str | None:
        for axis, m in self.moves:
            ref = R._area(ref, m) if axis == "row" else _cols_area(ref, m)
            if not ref:
                return None
        return ref

    def patch(self) -> None:
        x = self.x
        was = _sig(self.root) if self.part in x.moved else None
        if not self.moves and x.b.parts[self.bpart] == x.n.parts[self.npart] and x.b.rels(self.bpart) == x.n.rels(self.npart) and \
                self._same_tables():
            now = _notes_of(self.ws)
            if now == x.notes[id(self.ws)]:
                return
        before = _sig(_parse(x.o.parts[self.part])) if was is None else was
        self._cells()
        self._cols()
        for kind in _MERGED:
            p, b, n = (_kid(r, kind) for r in (self.root, self.b, self.n))
            if _sig(b) == _sig(n):
                continue
            if n is None:
                if p is not None:
                    self.root.remove(p)
            elif p is None or b is None:
                if p is not None:
                    self.root.remove(p)
                _insert(self.root, copy.deepcopy(n), _ORDER)
            else:
                _merge(p, b, n)
        d, n = _kid(self.root, "dimension"), _kid(self.n, "dimension")
        if d is not None and n is not None and _sig(n) != _sig(_kid(self.b, "dimension")):
            d.set("ref", n.get("ref"))
        self._rules()
        self._lists()
        self._links()
        self._tables()
        self._notes()
        if len(_drawn(x.n, self.npart)) > len(_drawn(x.b, self.bpart)):
            raise Unkept("a chart or picture was added to a sheet")
        if _sig(self.root) != before:
            x.o.parts[self.part] = _bytes(self.root)
        x.o.set_rels(self.part, self.rels)

    # ---- cells and rows
    def _cells(self) -> None:
        x, data = self.x, _kid(self.root, "sheetData")
        rows, cells = {}, {}
        r = 0
        for row in _kids(data, "row"):
            r = int(row.get("r") or r + 1)
            row.set("r", str(r))
            rows[r], c = row, 0
            for el in _kids(row, "c"):
                c = _split(el.get("r"))[1] if el.get("r") else c + 1
                el.set("r", f"{_letter(c)}{r}")
                cells[(r, c)] = el
        broot, nroot = ({_split(c.get("r")): c for c in t.iter(Q + "c")} for t in (self.b, self.n))
        for k, el in broot.items():
            if k in cells:
                x.styles.seen(el.get("s"), cells[k].get("s"))
        shared: dict = {}                                        # formulas written once for many cells
        for k, el in cells.items():
            f = _kid(el, "f")
            if f is not None and f.get("t") == "shared":
                shared.setdefault(f.get("si"), []).append(el)
        if self.moves:
            cells, broot = ({t: el for k, el in d.items() if (t := self.to(*k))} for d in (cells, broot))
            for k, el in cells.items():
                el.set("r", f"{_letter(k[1])}{k[0]}")
                f = _kid(el, "f")
                for a in ("ref", "r1", "r2") if f is not None else ():
                    if f.get(a):
                        f.set(a, self.area(f.get(a)) or f.get(a))
            self._rows(rows, data, cells)
            rows = {int(row.get("r")): row for row in _kids(data, "row")}
        for t in (broot, nroot):                                 # a sensitivity table moved with its cell, above
            for el in t.values():
                f = _kid(el, "f")
                for a in ("ref", "r1", "r2") if f is not None and f.get("t") == "dataTable" else ():
                    f.attrib.pop(a, None)
        loose = set()                                            # shared formulas to write out
        for k in {*broot, *nroot}:
            a, b, el = broot.get(k), nroot.get(k), cells.get(k)
            if a is not None and b is not None and _sig(a, ("r",)) == _sig(b, ("r",)):
                continue
            same = a is not None and b is not None and _sig(a, ("r", "s")) == _sig(b, ("r", "s"))
            f = _kid(el, "f") if el is not None else None
            if not same:
                self.touched.add(k)
                if f is not None or _kid(b, "f") is not None:
                    x.formulas_moved = x.formulas_moved or f is None or b is None or _kid(b, "f") is None
                if f is not None and f.get("t") == "shared":
                    loose.add(f.get("si"))
            if b is None:
                if el is not None:
                    el.getparent().remove(el)
                    del cells[k]
                continue
            if el is None:
                el = cells[k] = self._new_cell(rows, data, k)
            if a is None or a.get("s") != b.get("s"):
                el.attrib.pop("s", None)
                if x.styles.xf(b.get("s")) != "0":
                    el.set("s", x.styles.xf(b.get("s")))
            if not same:
                self._fill(el, b)
        for si, els in shared.items():
            if self.moves or si in loose:
                for el in els:
                    k = _split(el.get("r"))
                    f = _kid(el, "f")
                    if cells.get(k) is el and f is not None and f.get("t") == "shared" and _kid(nroot.get(k), "f") is not None:
                        v = f.getnext()
                        el.replace(f, copy.deepcopy(_kid(nroot[k], "f")))
                        if v is not None and _local(v) == "v" and _kid(el, "v") is None:
                            el.append(v)
        if self.moves:
            x.formulas_moved = True
        self._row_looks(rows, data)

    def _fill(self, el, new) -> None:
        """What a cell holds, as openpyxl wrote it, in the person's cell."""
        old = _kid(el, "f")
        for c in [c for c in _kids(el) if _local(c) != "extLst"]:
            el.remove(c)
        for a in ("t", "vm", "cm"):
            if not (a == "cm" and old is not None and old.get("t") == "array" and _kid(new, "f") is not None and _kid(new, "f").get("t") == "array"):
                el.attrib.pop(a, None)
        f = _kid(new, "f")
        if new.get("t") and f is None:
            el.set("t", new.get("t"))
        for i, c in enumerate(c for c in _kids(new) if f is None or _local(c) == "f"):
            el.insert(i, copy.deepcopy(c))

    def _new_cell(self, rows: dict, data, k):
        r, c = k
        row = rows.get(r)
        if row is None:
            row = etree.Element(Q + "row", r=str(r))
            after = max((q for q in rows if q < r), default=None)
            if after is None:
                data.insert(0, row)
            else:
                rows[after].addnext(row)
            rows[r] = row
        row.attrib.pop("spans", None)
        el = etree.Element(Q + "c", r=f"{_letter(c)}{r}")
        before = [x for x in _kids(row, "c") if _split(x.get("r"))[1] < c]
        if before:
            before[-1].addnext(el)
        else:
            row.insert(0, el)
        return el

    def _rows(self, rows: dict, data, cells: dict) -> None:
        """The rows and cells of the person's sheet at their new places."""
        keep = {id(el) for el in cells.values()}
        for r, row in rows.items():
            data.remove(row)
            for el in _kids(row, "c"):
                if id(el) not in keep:
                    row.remove(el)
            if any(axis == "col" for axis, _ in self.moves):
                row.attrib.pop("spans", None)
                for el in sorted(_kids(row, "c"), key=lambda e: _split(e.get("r"))[1]):
                    row.append(el)
            for axis, m in self.moves:
                r = m.one(r) if axis == "row" and r else r
            if r:
                row.set("r", str(r))
                data.append(row)
        for row in sorted(_kids(data, "row"), key=lambda e: int(e.get("r"))):
            data.append(row)

    def _row_looks(self, rows: dict, data) -> None:
        def looks(root, moved: bool) -> dict:
            out = {}
            for row in root.iter(Q + "row"):
                r = int(row.get("r"))
                for axis, m in self.moves if moved else ():
                    r = m.one(r) if axis == "row" and r else r
                if r:
                    out[r] = {k: v for k, v in row.attrib.items() if k not in ("r", "spans")}
            return out
        a, b = looks(self.b, True), looks(self.n, False)
        for r in {*a, *b}:
            x, y = a.get(r, {}), b.get(r, {})
            for k in {*x, *y}:
                if x.get(k) == y.get(k):
                    continue
                if r not in rows:
                    self._new_cell(rows, data, (r, 1)).getparent().remove(_kids(rows[r], "c")[0])
                if y.get(k) is None:
                    rows[r].attrib.pop(k, None)
                else:
                    rows[r].set(k, self.x.styles.xf(y[k]) if k == "s" else y[k])
        for r, row in rows.items():
            if r not in b and not len(row) and row.getparent() is not None and set(row.attrib) <= {"r", "spans"}:
                data.remove(row)

    def _cols(self) -> None:
        def wide(root) -> dict:
            out = {}
            for c in _kids(_kid(root, "cols"), "col"):
                for k in range(int(c.get("min")), int(c.get("max")) + 1):
                    out[k] = {a: v for a, v in c.attrib.items() if a not in ("min", "max")}
            return out
        p, b, n = wide(self.root), wide(self.b), wide(self.n)
        for k, a in b.items():
            if a.get("style") and k in p:
                self.x.styles.seen(a["style"], p[k].get("style"))
        turned = [m for axis, m in self.moves if axis == "col"]
        for m in turned:
            p, b = ({t: v for k, v in d.items() if (t := m.one(k)) and t <= 16384} for d in (p, b))
        if b == n and not turned:
            return
        for k in {*b, *n}:
            x, y = b.get(k, {}), n.get(k, {})
            for a in {*x, *y}:
                if x.get(a) != y.get(a):
                    p.setdefault(k, {}).pop(a, None)
                    if y.get(a) is not None:
                        p[k][a] = self.x.styles.xf(y[a]) if a == "style" else y[a]
        box = _kid(self.root, "cols")
        if box is None:
            box = etree.Element(Q + "cols")
            _insert(self.root, box, _ORDER)
        for c in _kids(box):
            box.remove(c)
        last = None
        for k in sorted(k for k, v in p.items() if v):
            if last is not None and int(last.get("max")) == k - 1 and p[k] == p[k - 1]:
                last.set("max", str(k))
            else:
                last = etree.SubElement(box, Q + "col", {"min": str(k), "max": str(k), **p[k]})
        if not len(box):
            self.root.remove(box)

    # ---- colour rules, drop-downs, links
    def _rules(self) -> None:
        def rules(root) -> dict:
            out = {}
            for cf in _kids(root, "conditionalFormatting"):
                for rule in _kids(cf, "cfRule"):
                    key, i = (rule.get("priority"), rule.get("type")), 0
                    while (*key, i) in out:
                        i += 1
                    out[(*key, i)] = (cf, rule)
            return out

        def facts(at):
            return (set((at[0].get("sqref") or "").split()), [f.text for f in at[1].iter(Q + "formula")]) if at else None
        p, b, n = rules(self.root), rules(self.b), rules(self.n)
        for key in {**b, **n}:
            if facts(b.get(key)) == facts(n.get(key)):
                continue
            if key not in n:
                if key in p:
                    p[key][0].remove(p[key][1])
                continue
            ncf, nrule = n[key]
            if key not in b:
                new = etree.Element(Q + "conditionalFormatting", sqref=ncf.get("sqref"))
                new.append(copy.deepcopy(nrule))
                if nrule.get("dxfId"):
                    new[0].set("dxfId", self.x.styles.dxf(nrule.get("dxfId")))
                _insert(self.root, new, _ORDER)
                continue
            if key not in p:
                raise Unkept("a colour rule could not be followed")
            cf, rule = p[key]
            for f, g in zip(rule.iter(Q + "formula"), nrule.iter(Q + "formula")):
                f.text = g.text
            if len(_kids(cf, "cfRule")) > 1:                     # the others in the group may cover another area now
                twin = copy.copy(cf)
                for c in list(twin):
                    twin.remove(c)
                cf.addnext(twin)
                twin.append(rule)
                cf = twin
            cf.set("sqref", ncf.get("sqref"))
        for cf in _kids(self.root, "conditionalFormatting"):
            if not _kids(cf, "cfRule"):
                self.root.remove(cf)

    def _lists(self) -> None:
        p, b, n = (_kids(_kid(r, "dataValidations"), "dataValidation") for r in (self.root, self.b, self.n))
        if [_sig(x) for x in b] == [_sig(x) for x in n]:
            return
        if len(p) != len(b):
            raise Unkept("its drop-downs could not be followed")

        def kind(x):
            return tuple(sorted((k, v) for k, v in x.attrib.items() if k != "sqref"))
        left = list(n)
        for old, base in zip(p, b):
            new = next((x for x in left if kind(x) == kind(base)), None) if len(b) != len(n) else left[0]
            if new is None:
                old.getparent().remove(old)
                continue
            left.remove(new)
            _merge(old, base, new)
        box = _kid(self.root, "dataValidations")
        if left and box is None:
            box = etree.Element(Q + "dataValidations", count="0")
            _insert(self.root, box, _ORDER)
        for x in left:
            box.append(copy.deepcopy(x))
        if box is not None:
            box.set("count", str(len(_kids(box))))
            if not len(box):
                self.root.remove(box)

    def _links(self) -> None:
        def links(root, rels, moved=False) -> dict:
            out = {}
            for h in _kids(_kid(root, "hyperlinks"), "hyperlink"):
                ref = self.area(h.get("ref")) if moved else h.get("ref")
                if ref:
                    out[ref] = (h, rels.get(h.get(RID + "id"), ("", "", False))[1], h.get("location"), h.get("tooltip"))
            return out
        b, n = links(self.b, self.x.b.rels(self.bpart), True), links(self.n, self.x.n.rels(self.npart))
        if not self.moves and {k: v[1:] for k, v in b.items()} == {k: v[1:] for k, v in n.items()}:
            return
        p, box = links(self.root, self.rels, True), _kid(self.root, "hyperlinks")
        for h in _kids(box):
            box.remove(h)
        for ref, (h, target, *rest) in n.items():
            if ref in p and ref in b and b[ref][1:] == n[ref][1:]:
                h = p[ref][0]
            else:
                h = copy.deepcopy(h)
                h.attrib.pop(RID + "id", None)
                if target:
                    i = _free_id(self.rels)
                    self.rels[i] = (_office("hyperlink"), target, True)
                    h.set(RID + "id", i)
            h.set("ref", ref)
            if box is None:
                box = etree.Element(Q + "hyperlinks")
                _insert(self.root, box, _ORDER)
            box.append(h)
        used = {h.get(RID + "id") for h in _kids(box)}
        self.rels = {i: r for i, r in self.rels.items() if i in used or not r[0].endswith("/hyperlink")}
        if box is not None and not len(box):
            self.root.remove(box)

    # ---- tables and notes
    def _table_parts(self, pkg: _Package, part: str) -> dict:
        out = {}
        for i, (kind, t, _) in pkg.rels(part).items():
            if kind.endswith("/table"):
                root = _parse(pkg.parts[t])
                root.attrib.pop("id", None)
                out[root.get("displayName")] = (i, t, root)
        return out

    def _same_tables(self) -> bool:
        b, n = self._table_parts(self.x.b, self.bpart), self._table_parts(self.x.n, self.npart)
        return {k: _sig(v[2]) for k, v in b.items()} == {k: _sig(v[2]) for k, v in n.items()}

    def _tables(self) -> None:
        x = self.x
        p, b, n = (self._table_parts(*a) for a in ((x.o, self.part), (x.b, self.bpart), (x.n, self.npart)))
        if n.keys() - b.keys():
            raise Unkept("a table was added")
        for name, (i, part, _) in p.items():
            if name not in n:
                self.rels.pop(i, None)
                box = _kid(self.root, "tableParts")
                for e in _kids(box):
                    if e.get(RID + "id") == i:
                        box.remove(e)
                if box is not None:
                    box.set("count", str(len(box)))
                    if not len(box):
                        self.root.remove(box)
            elif _sig(b[name][2]) != _sig(n[name][2]):
                root = _parse(x.o.parts[part])
                _merge(root, b[name][2], n[name][2])
                x.o.parts[part] = _bytes(root)

    def _notes(self) -> None:
        """Notes: moved with their cells, taken out, changed or added, each in the part the person's file has for them."""
        x = self.x
        old, now = x.notes[id(self.ws)], _notes_of(self.ws)
        was = {f"{_letter(t[1])}{t[0]}": v for k, v in old.items() if (t := self.to(*_split(k)))}
        if now == was and not (self.moves and old):
            return
        part = next((t for k, t, _ in self.rels.values() if k.endswith("/comments")), None)
        if part is None:                                         # the first notes of this sheet
            src = {k.rpartition("/")[2]: (i, t) for i, (k, t, _) in x.n.rels(self.npart).items()}
            if _kid(self.root, "legacyDrawing") is not None or not {"comments", "vmlDrawing"} <= src.keys():
                raise Unkept("its notes could not be written")
            for kind, name in (("comments", "xl/comments1.xml"), ("vmlDrawing", "xl/drawings/vmlDrawing1.vml")):
                to, i = x.o.free(name), _free_id(self.rels)
                x.o.parts[to] = x.n.parts[src[kind][1]]
                x.types[to] = x.n.kind(src[kind][1]) if kind == "comments" else "application/vnd.openxmlformats-officedocument.vmlDrawing"
                self.rels[i] = (_office(kind), to, False)
            e = etree.Element(Q + "legacyDrawing")
            e.set(RID + "id", i)
            _insert(self.root, e, _ORDER)
            return
        root = _parse(x.o.parts[part])
        authors, box = _kid(root, "authors"), _kid(root, "commentList")
        drawing = _kid(self.root, "legacyDrawing")
        vpart = self.rels[drawing.get(RID + "id")][1] if drawing is not None else None
        if vpart is None:
            raise Unkept("its notes have no boxes")
        vml = _parse(x.o.parts[vpart])
        X, V = "{urn:schemas-microsoft-com:office:excel}", "{urn:schemas-microsoft-com:vml}"
        shapes = {}
        for s in vml.iter(V + "shape"):
            d = s.find(X + "ClientData")
            if d is not None and d.get("ObjectType") == "Note" and d.find(X + "Row") is not None:
                shapes[(int(d.find(X + "Row").text) + 1, int(d.find(X + "Column").text) + 1)] = s

        def stand(s, r, c, step_r, step_c):
            d = s.find(X + "ClientData")
            d.find(X + "Row").text, d.find(X + "Column").text = str(r - 1), str(c - 1)
            a = d.find(X + "Anchor")
            if a is not None and a.text:
                n = [int(v) for v in a.text.split(",")]
                for i, by in ((0, step_c), (2, step_r), (4, step_c), (6, step_r)):
                    n[i] = max(0, n[i] + by)
                a.text = ", ".join(map(str, n))
        placed = {}
        for e in _kids(box, "comment"):
            r, c = _split(e.get("ref"))
            to, s = self.to(r, c), shapes.get((r, c))
            name = f"{_letter(to[1])}{to[0]}" if to else ""
            if name not in now:
                box.remove(e)
                if s is not None:
                    s.getparent().remove(s)
                continue
            e.set("ref", name)
            placed[name] = e
            if s is not None and to != (r, c):
                stand(s, *to, to[0] - r, to[1] - c)
            if now[name] != was.get(name):
                _say(_kid(e, "text"), now[name][0])
        for name in now.keys() - placed.keys():
            text, author = now[name]
            names = [a.text or "" for a in _kids(authors)]
            if author not in names:
                etree.SubElement(authors, Q + "author").text = author
                names.append(author)
            e = etree.SubElement(box, Q + "comment", ref=name, authorId=str(names.index(author)))
            _say(etree.SubElement(e, Q + "text"), text)
            like = next(iter(shapes.values()), None)
            if like is None:
                raise Unkept("its notes have no boxes to copy")
            s, (r, c) = copy.deepcopy(like), _split(name)
            d = s.find(X + "ClientData")
            r0, c0 = int(d.find(X + "Row").text) + 1, int(d.find(X + "Column").text) + 1
            stand(s, r, c, r - r0, c - c0)
            ids = {q.get("id") for q in vml.iter(V + "shape")}
            s.set("id", next(f"_x0000_s{k}" for k in range(1025, 99999) if f"_x0000_s{k}" not in ids))
            like.getparent().append(s)
        box[:] = sorted(box, key=lambda e: _split(e.get("ref")))
        x.o.parts[part], x.o.parts[vpart] = _bytes(root), etree.tostring(vml)


def _say(el, text: str) -> None:
    for c in _kids(el):
        el.remove(c)
    t = etree.SubElement(etree.SubElement(el, Q + "r"), Q + "t")
    t.text = text
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")


def _notes_of(ws) -> dict:
    return {c.coordinate: (c.comment.text, c.comment.author) for c in ws._cells.values() if getattr(c, "comment", None)}


def _drawn(pkg: _Package, part: str) -> list:
    return [a for k, t, _ in pkg.rels(part).values() if k.endswith("/drawing") and t in pkg.parts for a in _kids(_parse(pkg.parts[t]))]


def _inline(root, pkg: _Package) -> None:
    """Words kept in the shared list, put into the cells themselves."""
    cells = [c for c in root.iter(Q + "c") if c.get("t") == "s"]
    if not cells:
        return
    if not hasattr(pkg, "words"):
        pkg.words = _kids(_parse(pkg.parts[next(t for k, t, _ in pkg.rels(pkg.book).values() if k.endswith("/sharedStrings"))]), "si")
    for c in cells:
        v = _kid(c, "v")
        if v is None:
            continue
        new = etree.Element(Q + "is")
        new.extend(copy.deepcopy(x) for x in pkg.words[int(v.text)])
        c.replace(v, new)
        c.set("t", "inlineStr")


def _alike(a: tuple, b: tuple) -> bool:
    if (a[0] or "n") != (b[0] or "n"):
        return False
    if a[0] not in (None, "n"):
        return a[1] == b[1]
    x, y = float(a[1]), float(b[1])
    return abs(x - y) <= 1e-12 * max(1.0, abs(x), abs(y))


def _areas_in(text: str) -> list:
    """The areas of "'A'!B2,'A'!C3:C9"; a comma inside a sheet's name is no end."""
    out, cur, inside = [], "", False
    for ch in text:
        inside = inside != (ch == "'")
        if ch == "," and not inside:
            out, cur = [*out, cur], ""
        else:
            cur += ch
    return [*out, cur] if cur else out


def _own(text: str) -> str:
    """A reference to the sheet it stands on, without the sheet's name."""
    return R._REFS.sub(lambda m: m.group(0) if m.group("skip") or not m.group("sheet") else m.group(0)[len(m.group("sheet")):], text)


def _cols_area(ref: str, m) -> str | None:
    from openpyxl.utils.cell import range_boundaries
    out = []
    for piece in ref.replace("$", "").split():
        c0, r0, c1, r1 = range_boundaries(piece)
        got = m.span(c0, c1) if c0 else (None, None)
        if got:
            a, b = (f"{_letter(c) if c else ''}{r or ''}" for c, r in ((got[0], r0), (got[1], r1)))
            out.append(a if a == b and ":" not in piece else f"{a}:{b}")
    return " ".join(out) or None


def _gone(el) -> None:
    """What a reference belonged to, taken out because the cells it read are gone: a sparkline, a rule, a chart's series;
    a name or labels only leave the series without them."""
    whole = {"sparkline", "conditionalFormatting", "dataValidation", "threadedComment", "ignoredError", "protectedRange", "ser", "tx",
             "cat", "xVal"}
    at = el
    while at is not None and _local(at) not in whole:
        at = at.getparent()
    if at is None or at.getparent() is None:
        el.text = R.BROKEN if el.text else el.text
        return
    while at.getparent() is not None:
        holder = at.getparent()
        holder.remove(at)
        if len(holder) or _local(holder) not in ("sparklines", "sparklineGroup", "sparklineGroups", "conditionalFormattings", "dataValidations",
                                                 "ignoredErrors", "protectedRanges", "ext", "extLst"):
            return
        at = holder


def _depends(wb, cells: dict, seeds: set) -> set:
    """The formula cells whose result can be another one when the cells `seeds` changed."""
    from collections import defaultdict
    titles = {ws.title.casefold(): ws.title for ws in wb.worksheets}
    names = {}
    for ws in [None, *wb.worksheets]:
        for k, d in (wb if ws is None else ws).defined_names.items():
            names[(k.casefold(), ws.title if ws is not None else None)] = str(d.attr_text or "")
    one, many = defaultdict(set), defaultdict(set)                # (sheet, row, column) and (sheet, r0, r1, c0, c1) -> formulas
    out, todo = set(), list(seeds)

    def reads(text: str, host: str, me, depth: int = 0) -> None:
        up = text.upper()
        if depth > 8 or any(w in up for w in _ANYTIME):
            out.add(me)
            return
        for m in R._REFS.finditer(text):
            if m.group("skip"):
                if m.group("skip")[:1] != '"':
                    out.add(me)
                continue
            t = titles.get(str(R._sheet_of(m) or host or "").casefold())
            if t is None:
                out.add(me)
            elif m.group("cols") or m.group("w1"):
                many[(t, 1, _LAST_ROW, 1, 16384)].add(me)
            else:
                r1, c1 = int(m.group("r1")), _number(m.group("c1").replace("$", "").upper())
                if m.group("r2"):
                    r2, c2 = int(m.group("r2")), _number(m.group("c2").replace("$", "").upper())
                    many[(t, min(r1, r2), max(r1, r2), min(c1, c2), max(c1, c2))].add(me)
                else:
                    one[(t, r1, c1)].add(me)
        rest = R._REFS.sub(" ", text)
        for w in rest.translate(_SIGNS).split():
            if w.endswith("(") or not (w[0].isalpha() or w[0] == "_"):
                continue
            got = names.get((w.casefold(), host)) or names.get((w.casefold(), None))
            if got is not None:
                reads(got, host, me, depth + 1)
            elif w.upper() not in ("TRUE", "FALSE") and "(" not in w:
                out.add(me)
    for me, text in cells.items():
        reads(text, me[0], me)
    todo += out
    out |= {s for s in seeds if s in cells}
    by_column = defaultdict(list)                                 # a narrow range under each of its columns, a wide one under 0
    for (s, r0, r1, c0, c1), us in many.items():
        for col in range(c0, c1 + 1) if c1 - c0 < 64 else (0,):
            by_column[(s, col)].append((r0, r1, c0, c1, us))
    done = set()
    while todo:
        k = todo.pop()
        if k in done:
            continue
        done.add(k)
        t, r, c = k
        hit = set(one.get(k, ()))
        for r0, r1, c0, c1, us in (*by_column[(t, c)], *by_column[(t, 0)]):
            if r0 <= r <= r1 and c0 <= c <= c1:
                hit |= us
        for h in hit - out:
            out.add(h)
        todo += [h for h in hit if h not in done]
    return out
