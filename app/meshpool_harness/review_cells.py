"""What changed in a workbook, for review_edits: cells, whole new rows and columns, sheets, charts, and looks.

Read and written in the sheet's own XML, never by saving the workbook again, so everything the change is not about stays
byte for byte. Results of formulas are never listed as changes: a total that moved because a price did is not an edit."""
from __future__ import annotations

import copy
import datetime
import re

from lxml import etree

from meshpool_harness.review_ooxml import Conflict, Package, align, canon, local, rels_name, remove, rtype
from meshpool_harness.review_words import Change, Now, chart_words, pictures

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
REF = re.compile(r"\$?([A-Z]{1,3})\$?(\d{1,7})(?![\w(])")
RANGE = re.compile(r"(?:('(?:[^']|'')+'|[\w.]+)!)?\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?(?![\w(])")
MAX_FORMULAS = 5000
AFTER_DATA = ("sheetCalcPr", "sheetProtection", "protectedRanges", "scenarios", "autoFilter", "sortState", "dataConsolidate",
              "customSheetViews", "mergeCells", "phoneticPr", "conditionalFormatting", "dataValidations", "hyperlinks",
              "printOptions", "pageMargins", "pageSetup", "headerFooter", "rowBreaks", "colBreaks", "customProperties",
              "cellWatches", "ignoredErrors", "smartTags", "drawing")


def col_n(c: str) -> int:
    n = 0
    for x in c:
        n = n * 26 + ord(x) - 64
    return n


def col_s(n: int) -> str:
    s = ""
    while n:
        n, r = divmod(n - 1, 26)
        s = chr(65 + r) + s
    return s


def at(ref: str) -> tuple:
    m = re.fullmatch(r"([A-Z]+)(\d+)", ref)
    return int(m.group(2)), col_n(m.group(1))


def ref_of(rc: tuple) -> str:
    return col_s(rc[1]) + str(rc[0])


class Cell:
    """One cell's content: kind n(umber), s(tring), b(ool), e(rror), f(ormula); val to compare; si/f element to copy."""
    __slots__ = ("kind", "val", "rich", "style", "attrs")

    def __init__(self, kind, val, style, rich=None, attrs=None):
        self.kind, self.val, self.style, self.rich, self.attrs = kind, val, style, rich, attrs or {}

    @property
    def key(self):
        return self.kind, self.val


class Styles:
    """The cell looks of a workbook: what each style number means, so numbers of two files can be compared."""

    def __init__(self, pkg: Package, part: str):
        self.pkg, self.part = pkg, part
        self.root = pkg.tree(part) if pkg.has(part) else None
        self.looks, self.codes = [], []
        if self.root is None:
            return
        from openpyxl.styles.numbers import BUILTIN_FORMATS
        self.fmts = {int(x.get("numFmtId")): x.get("formatCode") or "" for x in self.root.iter(f"{{{S}}}numFmt")}
        fonts, fills, borders = (self._all(n) for n in ("fonts", "fills", "borders"))
        for xf in self._all("cellXfs"):
            code = self.fmts.get(int(xf.get("numFmtId") or 0)) or BUILTIN_FORMATS.get(int(xf.get("numFmtId") or 0), "General")
            al = next((x for x in xf if local(x) == "alignment"), None)
            self.codes.append(code)
            self.looks.append((code, self._bits(fonts, xf.get("fontId"), ("b", "i", "strike", "u", "sz", "color", "name", "vertAlign")),
                               self._fill(fills, xf.get("fillId")), self._border(borders, xf.get("borderId")),
                               tuple(sorted((k, v) for k, v in al.attrib.items() if v not in ("0", "general", "bottom"))) if al is not None else ()))

    def _all(self, name) -> list:
        box = next((x for x in self.root if local(x) == name), None)
        return [x for x in box if isinstance(x.tag, str)] if box is not None else []

    @staticmethod
    def _at(items, i):
        i = int(i or 0)
        return items[i] if i < len(items) else None

    def _bits(self, items, i, names) -> tuple:
        el = self._at(items, i)
        out = []
        for x in el if el is not None else ():
            n = local(x)
            if n in names and x.get("val") not in ("0", "false", "none", "baseline"):
                v = x.get("val")
                out.append((n, f"{float(v):g}" if n == "sz" and v else _colour(x) if n == "color" else v if v not in ("1", "true", "single") else None))
        return tuple(sorted(out, key=str))

    def _fill(self, items, i) -> tuple:
        el = self._at(items, i)
        pf = el[0] if el is not None and len(el) else None
        if pf is None or local(pf) != "patternFill":
            return (canon(pf),) if pf is not None else ()
        kind = pf.get("patternType") or "none"
        fg = next((x for x in pf if local(x) == "fgColor"), None)
        return () if kind == "none" else (kind, _colour(fg) if fg is not None else "")

    def _border(self, items, i) -> tuple:
        el = self._at(items, i)
        return tuple((local(x), x.get("style"), _colour(x[0]) if len(x) else "") for x in el if x.get("style")) if el is not None else ()

    def look(self, i):
        return self.looks[i] if self.root is not None and i < len(self.looks) else None

    def code(self, i) -> str:
        return self.codes[i] if i < len(self.codes) else "General"

    def bring(self, src: "Styles", i: int) -> int:
        """The number here for style i of another version of this workbook; added when this file has no such look."""
        want = src.look(i)
        if want is None or self.root is None or self.look(i) == want:
            return i if self.look(i) == want and want is not None else 0
        if want in self.looks:
            return self.looks.index(want)
        xf = copy.deepcopy(src._all("cellXfs")[i])
        for box, key in (("fonts", "fontId"), ("fills", "fillId"), ("borders", "borderId")):
            el = src._at(src._all(box), xf.get(key))
            here = next(x for x in self.root if local(x) == box)
            here.append(copy.deepcopy(el))
            here.set("count", str(len(here)))
            xf.set(key, str(len(self._all(box)) - 1))
        code, fid = src.code(i), int(xf.get("numFmtId") or 0)
        if fid >= 164:
            hit = next((k for k, v in self.fmts.items() if v == code), None)
            if hit is None:
                hit = max([163, *self.fmts]) + 1
                box = next((x for x in self.root if local(x) == "numFmts"), None)
                if box is None:
                    box = etree.Element(f"{{{S}}}numFmts")
                    self.root.insert(0, box)
                etree.SubElement(box, f"{{{S}}}numFmt", numFmtId=str(hit), formatCode=code)
                box.set("count", str(len(box)))
                self.fmts[hit] = code
            xf.set("numFmtId", str(hit))
        if xf.get("xfId"):
            xf.set("xfId", "0")
        box = next(x for x in self.root if local(x) == "cellXfs")
        box.append(xf)
        box.set("count", str(len(box)))
        self.pkg.touch(self.part)
        self.looks.append(want)
        self.codes.append(code)
        return len(self.looks) - 1


def _colour(x) -> str:
    v = x.get("rgb") or (f"theme{x.get('theme')}" if x.get("theme") else f"i{x.get('indexed')}" if x.get("indexed") else "auto")
    tint = float(x.get("tint") or 0)
    return v[-6:].upper() + (f"{tint:.2f}" if tint else "") if x.get("rgb") else v + (f"{tint:.2f}" if tint else "")


class Sheet:
    def __init__(self, book: "Book", el, part: str):
        self.book, self.el, self.part, self.name = book, el, part, el.get("name")
        self.root = book.pkg.tree(part)
        self.data = next((x for x in self.root if local(x) == "sheetData"), None)
        self.cells: dict = {}
        masters: dict = {}
        r = 0
        for row in self.data if self.data is not None else ():
            r, c = int(row.get("r") or r + 1), 0
            for x in row:
                if local(x) != "c":
                    continue
                r, c = at(x.get("r")) if x.get("r") else (r, c + 1)
                self.cells[(r, c)] = book.cell(x, (r, c), masters)
        self.values = {rc: c for rc, c in self.cells.items() if c is not None and c.kind}

    def show(self, rc) -> str:
        c = self.values.get(rc)
        return self.book.show(c) if c is not None else ""

    def child(self, name):
        return next((x for x in self.root if local(x) == name), None)

    # ---- writing
    def put(self, rc, src: "Sheet", old_rc, keep_style=False) -> None:
        """Make this cell hold what the cell old_rc of another version of the sheet holds."""
        old = src.cells.get(old_rc)
        el = self._el(rc, make=old is not None)
        if el is None:
            return
        self._unshare(el)
        was = int(el.get("s") or 0)
        for x in list(el):
            el.remove(x)
        for k in ("t", "cm", "vm"):
            el.attrib.pop(k, None)
        if old is None:
            remove(el)
        elif not old.kind:
            pass                                                  # an empty cell with a look
        elif old.kind == "s":
            el.set("t", "inlineStr")
            box = etree.SubElement(el, f"{{{S}}}is")
            if old.rich is not None:
                for x in old.rich:
                    box.append(copy.deepcopy(x))
            else:
                t = etree.SubElement(box, f"{{{S}}}t")
                t.text = old.val
                if old.val != old.val.strip() or "\n" in old.val:
                    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        elif old.kind == "f":
            f = etree.SubElement(el, f"{{{S}}}f", old.attrs)
            f.text = old.val
        else:
            if old.kind != "n":
                el.set("t", old.kind)
            etree.SubElement(el, f"{{{S}}}v").text = str(old.val) if old.kind != "n" else repr(old.val) if isinstance(old.val, float) else str(old.val)
        if old is not None and not keep_style:
            s = self.book.styles.bring(src.book.styles, old.style)
            if s != was:
                el.set("s", str(s))
        self.book.pkg.touch(self.part)
        self.cells.pop(rc, None)
        self.values.pop(rc, None)
        if old is not None:
            self.cells[rc] = Cell(old.kind, old.val, int(el.get("s") or 0), old.rich, old.attrs)
            if old.kind:
                self.values[rc] = self.cells[rc]
        self.book.unchain(self, rc)

    def _el(self, rc, make):
        r, c = rc
        rows = self.book.rows_of(self)
        row = rows.get(r)
        if row is None:
            if not make:
                return None
            row = etree.Element(f"{{{S}}}row", r=str(r))
            nxt = min((k for k in rows if k > r), default=None)
            rows[nxt].addprevious(row) if nxt is not None else self.data.append(row)
            rows[r] = row
        n = 0
        for x in row:
            if local(x) != "c":
                continue
            n = at(x.get("r"))[1] if x.get("r") else n + 1
            if n == c:
                return x
            if n > c:
                break
        else:
            x = None
        if not make:
            return None
        el = etree.Element(f"{{{S}}}c", r=ref_of(rc))
        x.addprevious(el) if x is not None else row.append(el)
        return el

    def _unshare(self, el) -> None:
        """A formula typed once for many cells: before one of them changes, each gets its own copy."""
        f = next((x for x in el if local(x) == "f"), None)
        if f is None or f.get("t") != "shared":
            return
        si = f.get("si")
        for x in self.data.iter(f"{{{S}}}f"):
            if x.get("t") == "shared" and x.get("si") == si:
                rc = at(x.getparent().get("r"))
                x.text = self.cells[rc].val
                for k in ("t", "si", "ref"):
                    x.attrib.pop(k, None)


class Book:
    def __init__(self, data: bytes):
        self.pkg = Package(data)
        self.main = (self.pkg.related("", "officeDocument") or ["xl/workbook.xml"])[0]
        ss = next(iter(self.pkg.related(self.main, "sharedStrings")), "")
        self.strings = [x for x in self.pkg.tree(ss) if local(x) == "si"] if ss else []
        self.styles = Styles(self.pkg, next(iter(self.pkg.related(self.main, "styles")), "xl/styles.xml"))
        pr = next((x for x in self.pkg.tree(self.main) if local(x) == "workbookPr"), None)
        self.d1904 = pr is not None and pr.get("date1904") in ("1", "true")
        self.sheets = []
        for el in self.pkg.tree(self.main).iter(f"{{{S}}}sheet"):
            rel = self.pkg.rel(self.main, el.get(RID))
            t = self.pkg.target(self.main, rel) if rel is not None else ""
            if t and self.pkg.has(t):
                self.sheets.append(Sheet(self, el, t))
        self._rows: dict = {}

    def sheet(self, name):
        return next((s for s in self.sheets if s.name == name), None)

    def rows_of(self, sheet) -> dict:
        if sheet.part not in self._rows:
            out, r = {}, 0
            for x in sheet.data:
                r = int(x.get("r") or r + 1)
                out[r] = x
            self._rows[sheet.part] = out
        return self._rows[sheet.part]

    def cell(self, x, rc, masters) -> Cell | None:
        kids = {local(k): k for k in x}
        style, t = int(x.get("s") or 0), x.get("t") or "n"
        f = kids.get("f")
        if f is not None:
            text = f.text or ""
            if f.get("t") == "shared":
                if text:
                    masters[f.get("si")] = (text, ref_of(rc))
                elif f.get("si") in masters:
                    from openpyxl.formula.translate import Translator
                    text, origin = masters[f.get("si")]
                    text = Translator("=" + text, origin=origin).translate_formula(ref_of(rc))[1:]
            attrs = {k: v for k, v in f.attrib.items() if f.get("t") == "array"}
            if text or attrs:
                return Cell("f", text, style, attrs=attrs)
        if t == "inlineStr":
            box = kids.get("is")
            return self._string(box, style) if box is not None else Cell("", "", style)
        v = kids.get("v")
        if v is None or v.text is None:
            return Cell("", "", style)
        if t == "s":
            i = int(v.text)
            return self._string(self.strings[i], style) if i < len(self.strings) else Cell("", "", style)
        if t in ("b", "e"):
            return Cell(t, v.text, style)
        if t in ("str", "d"):
            return Cell("s", v.text, style)
        try:
            n = float(v.text)
            return Cell("n", int(n) if n.is_integer() and abs(n) < 1e15 else n, style)
        except ValueError:
            return Cell("s", v.text, style)

    @staticmethod
    def _string(box, style) -> Cell:
        text = "".join(t.text or "" for t in box.iter(f"{{{S}}}t") if local(t.getparent()) != "rPh")
        rich = [x for x in box if local(x) in ("r", "t")] if any(local(x) == "r" for x in box) else None
        return Cell("s", text, style, rich) if text else Cell("", "", style)

    def show(self, c: Cell) -> str:
        """A cell's content as the person reads it in the sheet; a formula as they would type it."""
        if c.kind == "f":
            return "=" + c.val
        if c.kind == "b":
            return "TRUE" if c.val == "1" else "FALSE"
        if c.kind != "n":
            return c.val
        code = self.styles.code(c.style)
        from openpyxl.styles.numbers import is_date_format
        if is_date_format(code):
            try:
                from openpyxl.utils.datetime import CALENDAR_MAC_1904, CALENDAR_WINDOWS_1900, from_excel
                d = from_excel(c.val, CALENDAR_MAC_1904 if self.d1904 else CALENDAR_WINDOWS_1900)
                if isinstance(d, datetime.datetime):
                    return d.strftime("%Y-%m-%d") if (d.hour, d.minute, d.second) == (0, 0, 0) else d.strftime("%Y-%m-%d %H:%M")
                return str(d)
            except (ValueError, OverflowError, TypeError):
                pass
        if code.split(";")[0].rstrip().endswith("%"):
            return f"{c.val * 100:.10g}%"
        return f"{c.val:.15g}" if isinstance(c.val, float) else str(c.val)

    # ---- after a cell changed
    def unchain(self, sheet, rc) -> None:
        """Excel keeps a list of its formula cells; an entry for a cell without one makes it offer a repair."""
        part = next(iter(self.pkg.related(self.main, "calcChain")), "")
        if not part:
            return
        root, i, ref = self.pkg.tree(part), None, ref_of(rc)
        for x in list(root):
            i = x.get("i") or i
            if x.get("r") == ref and i == sheet.el.get("sheetId"):
                nxt = x.getnext()
                if x.get("i") and nxt is not None and not nxt.get("i"):
                    nxt.set("i", x.get("i"))
                root.remove(x)
                self.pkg.touch(part)
        if not len(root):
            self.drop_chain()

    def drop_chain(self) -> None:
        for r in self.pkg.rels(self.main):
            if rtype(r) == "calcChain":
                self.pkg.drop(self.pkg.target(self.main, r))
                r.getparent().remove(r)
                self.pkg.touch(rels_name(self.main))

    def stale(self, changed: dict) -> None:
        """Take the stored results out of the formulas that depend on the changed cells ({sheet name: {(row, col)}}), so
        no old total is shown; they are calculated again when the file is opened (and by xl_values.fill)."""
        forms = [(s, rc, c.val) for s in self.sheets for rc, c in s.values.items() if c.kind == "f"]
        if not forms:
            return
        dirty = {n: set(v) for n, v in changed.items()}
        todo = {(s.name, rc): (s, _reach(f, s.name)) for s, rc, f in forms}
        hit = []
        everything = len(forms) > MAX_FORMULAS or None in dirty or any(r is None for _s, r in todo.values())
        while todo and not everything:
            now = [k for k, (_s, boxes) in todo.items()
                   if k[1] in dirty.get(k[0], ()) or any(_touches(b, dirty.get(n, ())) for n, b in boxes)]
            if not now:
                break
            for k in now:
                hit.append((todo.pop(k)[0], k[1]))
                dirty.setdefault(k[0], set()).add(k[1])
        for s, rc in [(s, rc) for s, rc, _f in forms] if everything else hit:
            el = s._el(rc, make=False)
            v = next((x for x in el if local(x) == "v"), None) if el is not None else None
            if v is not None:
                el.remove(v)
                el.attrib.pop("t", None)
                self.pkg.touch(s.part)
                self._calc_on_open()

    def _calc_on_open(self) -> None:
        root = self.pkg.tree(self.main)
        pr = next((x for x in root if local(x) == "calcPr"), None)
        if pr is None:
            pr = etree.Element(f"{{{S}}}calcPr", calcId="191029")
            prev = [x for x in root if local(x) in ("sheets", "functionGroups", "externalReferences", "definedNames")]
            prev[-1].addnext(pr)
        if pr.get("fullCalcOnLoad") not in ("1", "true"):
            pr.set("fullCalcOnLoad", "1")
            self.pkg.touch(self.main)


def _reach(formula: str, sheet: str):
    """The cells a formula reads, as [(sheet, (r1, c1, r2, c2))]; None when only a calculation could tell."""
    text = re.sub(r'"[^"]*"', '""', formula)
    if re.search(r"\b(OFFSET|INDIRECT)\(|\[|\$?[A-Z]{1,3}:\$?[A-Z]{1,3}\b|(?<![\w$])\$?\d+:\$?\d+", text):
        return None
    out = []
    for m in RANGE.finditer(text):
        s = (m.group(1) or sheet).strip("'").replace("''", "'")
        r1, c1 = int(m.group(3)), col_n(m.group(2))
        r2, c2 = (int(m.group(5)), col_n(m.group(4))) if m.group(4) else (r1, c1)
        out.append((s, (min(r1, r2), min(c1, c2), max(r1, r2), max(c1, c2))))
    bare = re.sub(r"\b[A-Z][A-Z0-9.]*\(|\b(TRUE|FALSE)\b", " ", RANGE.sub(" ", text))
    return None if re.search(r"[A-Za-z_]{2,}", bare) else out                    # a named range


def _touches(box, dirty) -> bool:
    r1, c1, r2, c2 = box
    if (r2 - r1 + 1) * (c2 - c1 + 1) < len(dirty):
        return any((r, c) in dirty for r in range(r1, r2 + 1) for c in range(c1, c2 + 1))
    return any(r1 <= r <= r2 and c1 <= c <= c2 for r, c in dirty)


# ---- the comparison ------------------------------------------------------------------------------------------------------------
class Workbook:
    kind = "workbook"

    def __init__(self, old: bytes, new: bytes):
        self.old, self.new = Book(old), Book(new)
        self.changes, self.looks = [], []
        pairs, added = [], []
        for s in self.new.sheets:
            o = self.old.sheet(s.name)
            if o is not None:
                pairs.append((o, s))
            else:
                added.append(s)
        gone = [s for s in self.old.sheets if self.new.sheet(s.name) is None]
        for s in list(added):
            o = next((o for o in gone if _alike(o, s) >= 0.5), None)
            if o is not None:
                gone.remove(o)
                added.remove(s)
                pairs.append((o, s))
                self.changes.append(Change({"type": "sheet", "sheet": s.name, "was": o.name}, o.name, s.name, self._rename(o, s)))
        order = {id(s): i for i, s in enumerate(self.new.sheets)}
        for o, s in sorted(pairs, key=lambda p: order[id(p[1])]):
            self._sheet(o, s)
        for s in added:
            self.changes.append(Change({"type": "sheet", "sheet": s.name}, "", _peek(s) or s.name, self._sheet_out(s)))
        for s in gone:
            self.changes.append(Change({"type": "sheet", "sheet": s.name}, _peek(s) or s.name, "", self._sheet_in(s)))
        if self.looks:
            self.changes.append(Change({"type": "look", "sheets": sorted({n for n, _ in self.looks})}, back=self._look_back))

    # ---- one sheet
    def _sheet(self, o: Sheet, s: Sheet) -> None:
        moved = self._shifted(o, s)
        if moved:
            to_old, added, gone = moved
            rows = Change({"type": moved[3], "sheet": s.name, "added": added[:50], "removed": gone[:50]},
                          "\n".join(_line(o, n, moved[3]) for n in gone[:50]), "\n".join(_line(s, n, moved[3]) for n in added[:50]))
            rows.back = self._rebuild(o, s, to_old, rows)
            self.changes.append(rows)
            for rc in sorted(s.values.keys() | {k for k in (_from(to_old, p) for p in o.values) if k}):
                p = to_old(rc)
                if p is None:
                    continue
                x, y = o.values.get(p), s.values.get(rc)
                if (x.key if x else None) != (y.key if y else None) and "f" not in (x.kind if x else "", y.kind if y else ""):
                    self.changes.append(self._cells("cell", o, s, [(rc, p)], {"ref": ref_of(rc)}, rows))
            self._drawings(o, s)
            return
        diff = sorted(rc for rc in o.values.keys() | s.values.keys()
                      if (o.values[rc].key if rc in o.values else None) != (s.values[rc].key if rc in s.values else None))
        used = self._groups(o, s, diff)
        for rc in diff:
            if rc in used:
                g = used[rc]
                if g is not None:
                    self.changes.append(self._cells(g[0], o, s, [(x, x) for x in g[2]], g[1]))
                    for x in g[2]:
                        used[x] = None
            else:
                self.changes.append(self._cells("cell", o, s, [(rc, rc)], {"ref": ref_of(rc)}))
        self._sheet_looks(o, s, set(diff))
        self._drawings(o, s)

    @staticmethod
    def _groups(o, s, diff) -> dict:
        """Cells that belong together: a row that was empty and is filled now (or the other way round), a new column."""
        out: dict = {}
        for axis, kind in ((0, "row"), (1, "column")):
            lines: dict = {}
            for rc in diff:
                if rc not in out:
                    lines.setdefault(rc[axis], []).append(rc)
            for n, cells in lines.items():
                was, now = (any(k[axis] == n for k in x.values) for x in (o, s)) if len(cells) >= 2 + axis else (True, True)
                if was != now:
                    g = (kind, {"n": n} if axis == 0 else {"ref": col_s(n)}, cells)
                    out.update({rc: g for rc in cells})
        return out

    def _cells(self, kind, o, s, pairs, where, rows=None) -> Change:
        def text(sh, i):
            return " | ".join(t for t in (sh.show(p[i]) for p in pairs[:40]) if t)
        ch = Change({"type": kind, "sheet": s.name} | where, text(o, 1), text(s, 0))
        ch.cells = pairs                                          # (where it is now, where it was)

        def back(now):
            sh = self._here(now, o, s)
            spots = [(p if rows is not None and rows in now.back else rc, rc, p) for rc, p in pairs]
            for here, rc, _p in spots:
                x, y = sh.values.get(here), s.values.get(rc)
                if (x.key if x else None) != (y.key if y else None):
                    raise Conflict()
            for here, rc, p in spots:
                same = (o.cells[p].style, s.cells[rc].style) if p in o.cells and rc in s.cells else None
                sh.put(here, o, p, keep_style=bool(same) and self.old.styles.look(same[0]) == self.new.styles.look(same[1]))
                self._heading(now, sh, here, o.show(p), s.show(rc))
                now.changed.setdefault(sh.name, set()).add(here)
        ch.back = back
        return ch

    @staticmethod
    def _heading(now, sh, rc, old: str, new: str) -> None:
        """The heading of an Excel table is written in the table's own part too, and must read the same there."""
        for part in now.book.pkg.related(sh.part, "table"):
            root = now.book.pkg.tree(part)
            m = re.match(r"([A-Z]+)(\d+):([A-Z]+)", root.get("ref") or "")
            if m and int(m.group(2)) == rc[0] and col_n(m.group(1)) <= rc[1] <= col_n(m.group(3)) and old:
                names = [x for x in root.iter() if local(x) == "tableColumn"]
                k = rc[1] - col_n(m.group(1))
                if k < len(names) and names[k].get("name") == new:
                    names[k].set("name", old)
                    now.book.pkg.touch(part)

    def _here(self, now, o, s) -> Sheet:
        sh = now.book.sheet(s.name) or now.book.sheet(o.name if o is not None else s.name)
        if sh is None:
            raise Conflict()
        return sh

    # ---- rows or columns put in or taken out in the middle: everything after them moved
    @staticmethod
    def _shifted(o: Sheet, s: Sheet):
        for axis, kind in ((0, "rows"), (1, "columns")):
            a, b = _lines(o, axis), _lines(s, axis)
            ka, kb = sorted(a), sorted(b)
            if not ka or not kb or ka == kb and all(a[k] == b[k] for k in ka):
                continue
            na, nb = max(ka), max(kb)
            la, lb = ([x.get(i, "") for i in range(1, n + 1)] for x, n in ((a, na), (b, nb)))
            if la[:min(na, nb)] == lb[:min(na, nb)]:
                continue
            steps = align(la, lb, _line_like, 0.5)
            to = {}
            for st in steps:
                if st[0] in ("same", "changed"):
                    to[st[2] + 1] = st[1] + 1
            moved = [n for n, m in to.items() if n != m and lb[n - 1]]
            stay = [n for n, m in to.items() if n == m and lb[n - 1]]
            alike = sum(la[to[n] - 1] == lb[n - 1] for n in moved)
            if not moved or not alike or (axis == 1 and not stay and alike < 2):
                continue
            # moving explains more than reading every line as edited in its place
            if sum(la[m - 1] == lb[n - 1] for n, m in to.items()) <= sum(x == y and bool(x) for x, y in zip(la, lb)):
                continue
            added = [n for n in range(1, nb + 1) if n not in to and lb[n - 1]]
            gone = [m for m in range(1, na + 1) if m not in set(to.values()) and la[m - 1]]

            def to_old(rc, to=to, axis=axis, na=na, nb=nb):
                n = to.get(rc[axis]) or (rc[axis] - nb + na if rc[axis] > nb else None)
                return None if n is None else ((n, rc[1]) if axis == 0 else (rc[0], n))
            to_old.back = {m: n for n, m in to.items()}
            to_old.axis = axis
            return to_old, added, gone, kind
        return None

    def _rebuild(self, o, s, to_old, rows):
        """Rows went in or out: the sheet as it was, with the other changes that are kept written into it again."""
        def back(now):
            sh = self._here(now, o, s)
            mine = [c for c in self.changes if getattr(c, "cells", None) and c.where["sheet"] == s.name]
            want = {rc: c.key for rc, c in s.values.items()}
            for c in mine:
                if c in now.back or c in now.done:
                    for rc, p in c.cells:
                        want.pop(rc, None)
                        if p in o.values:
                            want[rc] = o.values[p].key
            if want != {rc: c.key for rc, c in sh.values.items()}:
                raise Conflict()
            pkg = now.book.pkg
            keep = [(p, rc) for c in mine if c not in now.back and c not in now.done and c not in now.todo for rc, p in c.cells]
            for rc in sorted(sh.values.keys() | sh.cells.keys()):
                if rc not in o.cells:
                    sh.put(rc, o, rc)
            for rc in o.cells:
                sh.put(rc, o, rc)
            for name in ("cols", "mergeCells", "conditionalFormatting"):
                _swap_child(sh, o, name)
            old_rows = self.old.rows_of(o)
            for n, row in now.book.rows_of(sh).items():
                for k in ("ht", "customHeight", "hidden"):
                    row.attrib.pop(k, None)
                    if n in old_rows and old_rows[n].get(k):
                        row.set(k, old_rows[n].get(k))
            for p, rc in keep:
                sh.put(p, s, rc)
            pkg.touch(sh.part)
            now.changed[None] = set()                             # everything moved: every result is calculated again
        return back

    # ---- looks
    def _sheet_looks(self, o, s, diff) -> None:
        sa, sb = self.old.styles, self.new.styles
        cells = [rc for rc in o.cells.keys() & s.cells.keys() if rc not in diff and sa.look(o.cells[rc].style) != sb.look(s.cells[rc].style)]
        parts = [n for n in ("cols", "mergeCells") if _norm(o.child(n), n) != _norm(s.child(n), n)]
        if not cells and not parts:
            return

        def back(now):
            sh = self._here(now, o, s)
            for rc in cells:
                if rc not in sh.cells or now.book.styles.look(sh.cells[rc].style) != sb.look(s.cells[rc].style):
                    raise Conflict()
            for rc in cells:
                sh._el(rc, make=True).set("s", str(now.book.styles.bring(sa, o.cells[rc].style)))
            for n in parts:
                _swap_child(sh, o, n)
            now.book.pkg.touch(sh.part)
        self.looks.append((s.name, back))

    def _look_back(self, now) -> None:
        for _n, fn in self.looks:
            fn(now)

    # ---- charts and pictures
    def _drawings(self, o, s) -> None:
        a, b = _anchors(self.old.pkg, o.part), _anchors(self.new.pkg, s.part)
        for st in align([x[1] for x in a], [x[1] for x in b], pairs=False):
            if st[0] == "added":
                for j in st[2]:
                    self.changes.append(Change({"type": b[j][2], "sheet": s.name}, "", b[j][3], self._anchor_out(o, s, b[j])))
            elif st[0] == "gone":
                for i in st[1]:
                    self.changes.append(Change({"type": a[i][2], "sheet": s.name}, a[i][3], "", self._anchor_in(o, s, a[i])))

    def _anchor_out(self, o, s, mine):
        def back(now):
            pkg, sh = now.book.pkg, self._here(now, o, s)
            hit = next((x for x in _anchors(pkg, sh.part) if x[1] == mine[1]), None)
            if hit is None:
                raise Conflict()
            box = hit[0].getparent()
            remove(hit[0])
            pkg.touch(hit[4])
            if not len(box):                                      # the last one: the sheet has no drawing any more
                el = sh.child("drawing")
                rel = pkg.rel(sh.part, el.get(RID))
                rel.getparent().remove(rel)
                pkg.touch(rels_name(sh.part))
                remove(el)
                pkg.touch(sh.part)
                pkg.drop(hit[4])
        return back

    def _anchor_in(self, o, s, old):
        def back(now):
            pkg, sh = now.book.pkg, self._here(now, o, s)
            part = next(iter(pkg.related(sh.part, "drawing")), "")
            if not part:
                part = pkg.bring_part(self.old.pkg, old[4])
                root = pkg.tree(part)
                for x in list(root):
                    root.remove(x)
                uri = next(r.get("Type") for r in self.old.pkg.rels(o.part) if rtype(r) == "drawing")
                el = etree.Element(f"{{{S}}}drawing")
                el.set(RID, pkg.add_rel(sh.part, uri, part))
                _insert(sh.root, el)
                pkg.touch(sh.part)
            pkg.tree(part).append(pkg.bring(self.old.pkg, old[4], old[0], part))
            pkg.touch(part)
        return back

    # ---- whole sheets
    def _rename(self, o, s):
        def back(now):
            sh = now.book.sheet(s.name)
            if sh is None or now.book.sheet(o.name) is not None:
                raise Conflict()
            sh.el.set("name", o.name)
            sh.name = o.name
            now.book.pkg.touch(now.book.main)
        return back

    def _sheet_out(self, s):
        def back(now):
            book, pkg = now.book, now.book.pkg
            sh = book.sheet(s.name)
            if sh is None or {k: c.key for k, c in sh.values.items()} != {k: c.key for k, c in s.values.items()} or len(book.sheets) < 2:
                raise Conflict()
            i = [x for x in pkg.tree(book.main).iter(f"{{{S}}}sheet")].index(sh.el)
            rel = pkg.rel(book.main, sh.el.get(RID))
            rel.getparent().remove(rel)
            pkg.touch(rels_name(book.main))
            remove(sh.el)
            _sheet_numbers(pkg.tree(book.main), i, -1)
            pkg.touch(book.main)
            for kind in ("drawing", "vmlDrawing", "comments", "table"):
                for p in pkg.related(sh.part, kind):
                    pkg.drop(p)
            pkg.drop(sh.part)
            book.drop_chain()
            book.sheets.remove(sh)
            now.changed[None] = set()
        return back

    def _sheet_in(self, o):
        def back(now):
            book, pkg = now.book, now.book.pkg
            if book.sheet(o.name) is not None:
                raise Conflict()
            part = pkg.bring_part(self.old.pkg, o.part)
            uri = next(r.get("Type") for r in self.old.pkg.rels(self.old.main) if rtype(r) == "worksheet")
            box = next(x for x in pkg.tree(book.main) if local(x) == "sheets")
            i = min(self.old.sheets.index(o), len(box))
            el = etree.Element(f"{{{S}}}sheet", name=o.name, sheetId=str(max([int(x.get("sheetId") or 0) for x in box] or [0]) + 1))
            if o.el.get("state"):
                el.set("state", o.el.get("state"))
            el.set(RID, pkg.add_rel(book.main, uri, part))
            box.insert(i, el)
            _sheet_numbers(pkg.tree(book.main), i, 1)
            pkg.touch(book.main)
            sh = Sheet(book, el, part)
            book.sheets.insert(i, sh)
            for rc, c in o.cells.items():                         # its words and styles were numbers into the old file's lists
                sh.put(rc, o, rc)
                e = sh._el(rc, make=False)
                if e is not None and c is not None:
                    e.set("s", str(book.styles.bring(self.old.styles, c.style)))
            pkg.touch(part)
            now.changed[None] = set()
        return back

    def open(self, data: bytes) -> Now:
        now = Now(None)
        now.book = Book(data)
        now.pkg, now.changed = now.book.pkg, {}
        return now

    @staticmethod
    def finish(now) -> None:
        if now.changed:
            now.book.stale(now.changed)


def _alike(a: Sheet, b: Sheet) -> float:
    n = max(len(a.values), len(b.values))
    return sum(1 for k, c in a.values.items() if k in b.values and b.values[k].key == c.key) / n if n else 0.0


def _peek(s: Sheet) -> str:
    rows: dict = {}
    for rc in sorted(s.values):
        rows.setdefault(rc[0], []).append(s.show(rc))
    return "\n".join(" | ".join(v[:12]) for v in list(rows.values())[:12])


def _lines(s: Sheet, axis) -> dict:
    """Each row (or column) as text; a formula counts by its shape, since its row numbers move with it."""
    out: dict = {}
    for rc in sorted(s.values, key=lambda k: (k[axis], k[1 - axis])):
        c = s.values[rc]
        v = "=" + REF.sub("#", c.val) if c.kind == "f" else str(c.val)
        out[rc[axis]] = out.get(rc[axis], "") + f"\x1f{rc[1 - axis]}\x1e{v}"
    return out


def _line_like(a: str, b: str) -> float:
    x, y = set(a.split("\x1f")), set(b.split("\x1f"))
    return 2 * len(x & y - {""}) / max(1, len(x - {""}) + len(y - {""}))


def _line(s: Sheet, n: int, kind: str) -> str:
    axis = 0 if kind == "rows" else 1
    return " | ".join(s.show(rc) for rc in sorted(s.values) if rc[axis] == n)


def _from(to_old, p):
    n = to_old.back.get(p[to_old.axis])
    return None if n is None else ((n, p[1]) if to_old.axis == 0 else (p[0], n))


def _norm(el, name):
    if el is None:
        return []
    if name == "mergeCells":
        return sorted(x.get("ref") for x in el)
    out = []
    for x in el:
        for n in range(int(x.get("min")), min(int(x.get("max")), int(x.get("min")) + 200) + 1):
            if x.get("customWidth") in ("1", "true") or x.get("hidden") in ("1", "true"):
                out.append((n, round(float(x.get("width") or 0), 1), x.get("hidden") in ("1", "true")))
    return out


def _swap_child(sh: Sheet, o: Sheet, name: str) -> None:
    for x in [x for x in sh.root if local(x) == name]:
        remove(x)
    for x in [x for x in o.root if local(x) == name]:
        new = copy.deepcopy(x)
        if name == "cols":
            for c in new:
                c.attrib.pop("style", None)
            sh.data.addprevious(new)
        else:
            _insert(sh.root, new)
    sh.book.pkg.touch(sh.part)


def _insert(root, el) -> None:
    """Put a child of a worksheet where the format's fixed order wants it."""
    before = AFTER_DATA[:AFTER_DATA.index(local(el)) + 1]
    prev = [x for x in root if local(x) == "sheetData" or local(x) in before]
    prev[-1].addnext(el)


def _anchors(pkg, part) -> list:
    """The charts and pictures of a sheet: (anchor element, what it is, "chart" or "picture", its words, its part)."""
    out = []
    for d in pkg.related(part, "drawing"):
        for x in pkg.tree(d):
            if not isinstance(x.tag, str):
                continue
            c = next((c for c in x.iter() if local(c) == "chart" and c.get(RID)), None)
            if c is not None:
                rel = pkg.rel(d, c.get(RID))
                t = pkg.target(d, rel) if rel is not None else ""
                f = " ".join(sorted((v.text or "").replace("$", "").replace("'", "") for v in pkg.tree(t).iter() if local(v) == "f")) if pkg.has(t) else ""
                title = next((v for v in pkg.tree(t).iter() if local(v) == "title"), None) if pkg.has(t) else None
                words = "".join(v.text or "" for v in title.iter() if local(v) == "t") if title is not None else ""
                out.append((x, "chart " + f, "chart", words or chart_words(pkg, t).split("\n")[0][:80] if pkg.has(t) else "", d))
            elif pic := pictures(x, pkg, d):
                out.append((x, pic, "picture", "", d))
    return out


def _sheet_numbers(root, i, step) -> None:
    """Names and the open tab point at sheets by their place in the list, which moved."""
    for n in [x for x in root.iter(f"{{{S}}}definedName") if x.get("localSheetId")]:
        k = int(n.get("localSheetId"))
        if step < 0 and k == i:
            box = n.getparent()
            box.remove(n)
            if not len(box):
                remove(box)
        elif k > i or (step > 0 and k == i):
            n.set("localSheetId", str(k + step))
    count = sum(1 for _ in root.iter(f"{{{S}}}sheet"))
    for v in root.iter(f"{{{S}}}workbookView"):
        for key in ("activeTab", "firstSheet"):
            if int(v.get(key) or 0) >= count:
                v.set(key, str(count - 1))
