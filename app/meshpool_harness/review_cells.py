"""What changed in a workbook, for review_edits: cells, whole new rows and columns, sheets, charts, and looks.

Read and written in the sheet's own XML, never by saving the workbook again, so everything the change is not about stays
byte for byte. Results of formulas are never listed as changes: a total that moved because a price did is not an edit."""
from __future__ import annotations

import copy
import datetime
import re

from lxml import etree

from meshpool_harness import review_sheet as ST
from meshpool_harness import review_shift as SH
from meshpool_harness.review_ooxml import Conflict, Package, align, canon, local, rels_name, remove, rtype, swap
from meshpool_harness.review_words import Change, Now, chart_words, pictures

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
RID = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
REF = re.compile(r"\$?([A-Z]{1,3})\$?(\d{1,7})(?![\w(])")
RANGE = re.compile(r"(?:('(?:[^']|'')+'|[\w.]+)!)?\$?([A-Z]{1,3})\$?(\d{1,7})(?::\$?([A-Z]{1,3})\$?(\d{1,7}))?(?![\w(])")
MAX_FORMULAS = 5000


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
    def put(self, rc, src: "Sheet", old_rc, keep_style=False, cell=None) -> None:
        """Make this cell hold what the cell old_rc of another version of the sheet holds (cell: that, read through moved
        rows)."""
        old = cell or src.cells.get(old_rc)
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
        self.pairs: list = []                                     # (the sheet before, after), in the order of the new workbook
        self.shifts, self.old_shifts = {}, {}                     # sheets whose rows or columns moved, by name now and before
        self.rows_of, self.of_cell, self.sets = {}, {}, {}        # sheet: its rows change; (sheet, cell): change; (sheet, what): change
        self.look, self.styled = None, {}
        added = []
        for s in self.new.sheets:
            o = self.old.sheet(s.name)
            self.pairs.append((o, s)) if o is not None else added.append(s)
        gone = [s for s in self.old.sheets if self.new.sheet(s.name) is None]
        for s in list(added):
            o = next((o for o in gone if _alike(o, s) >= 0.5), None)
            if o is not None:
                gone.remove(o)
                added.remove(s)
                self.pairs.append((o, s))
                self.changes.append(Change({"type": "sheet", "sheet": s.name, "was": o.name}, o.name, s.name, self._rename(o, s)))
        order = {id(s): i for i, s in enumerate(self.new.sheets)}
        self.pairs.sort(key=lambda p: order[id(p[1])])
        for o, s in self.pairs:
            shift = next((x for x in (SH.find(_lines(o, axis), _lines(s, axis), axis, _line_like) for axis in (0, 1)) if x), None)
            if shift:
                self.shifts[s.name] = self.old_shifts[o.name] = shift
        for o, s in self.pairs:
            self._sheet(o, s)
        for s in added:
            self.changes.append(Change({"type": "sheet", "sheet": s.name}, "", _peek(s) or s.name, self._sheet_out(s)))
        for s in gone:
            self.changes.append(Change({"type": "sheet", "sheet": s.name}, _peek(s) or s.name, "", self._sheet_in(s)))
        self._whole_book()
        if self.looks:
            self.look = Change({"type": "look", "sheets": sorted({n for n, _ in self.looks})}, back=self._look_back)
            self.changes.append(self.look)

    # ---- what a cell holds in between: some changes are back, and a formula reads the lines as they are then
    def _gone(self, now, extra=None) -> dict:
        """The sheets whose moved lines are back in their old places."""
        out = {}
        for name, c in self.rows_of.items():
            if c in now.back or c in now.done or c is extra:
                out[name] = self.shifts[name]
        return out

    def _was(self, o, p, gone=()) -> Cell | None:
        """The old cell p, reading the lines that are still moved where they are now."""
        c = o.cells.get(p) if p is not None else None
        live = {o2.name: self.shifts[s2.name] for o2, s2 in self.pairs if s2.name in self.shifts and s2.name not in gone}
        if c is None or c.kind != "f" or not live:
            return c
        text = SH.formula(c.val, o.name, live, back=True)
        if text is None:
            raise Conflict("linked")                              # it reads a row this reply took out, which is not back yet
        return Cell("f", text, c.style, attrs=c.attrs)

    def _is(self, o, p, s, rc, gone=()) -> Cell | None:
        """The agent's cell rc, once the lines in `gone` are back in their old places."""
        c, x = s.cells.get(rc), o.cells.get(p) if p is not None else None
        if c is None or c.kind != "f" or not gone:
            return c
        if x is not None and x.kind == "f":
            if x.val == c.val:
                return c
            if self._followed(o, x, s, c):
                return self._was(o, p, gone)
        text = SH.formula(c.val, s.name, gone)
        if text is None:
            raise Conflict("linked")                              # it reads the new row
        return Cell("f", text, c.style, attrs=c.attrs)

    def _followed(self, o, x, s, c) -> bool:
        """This formula only moved along with the rows it reads."""
        if not self.shifts:
            return False
        there = SH.formula(x.val, o.name, self.old_shifts, back=True)
        return there is not None and SH.formula(there, s.name, self.shifts) == (SH.formula(c.val, s.name, self.shifts) or "#")

    def _edited(self, o, p, s, rc) -> bool:
        x, y = o.values.get(p), s.values.get(rc)
        if (x.key if x else None) == (y.key if y else None):
            return False
        return not (x and y and x.kind == y.kind == "f" and self._followed(o, x, s, y))

    def _since(self, now) -> dict:
        """The sheets whose lines somebody else moved after this reply: a cell is looked for where it went."""
        if now.since is None:
            gone, out = self._gone(now), {}
            for o, s in self.pairs:
                sh = now.book.sheet(s.name) or now.book.sheet(o.name)
                x = o if s.name in gone else s
                m = next((m for m in (SH.find(_lines(x, axis), _lines(sh, axis), axis, _line_like) for axis in (0, 1)) if m), None) if sh is not None else None
                if m:
                    out[s.name] = m
            now.since = out
        return now.since

    def _place(self, now, s, rc, *cells) -> tuple:
        """(where the cell rc is by now, the given contents as they read there)."""
        moved = self._since(now)
        if not moved:
            return rc, *cells
        here, out = moved[s.name].cell(rc, back=True) if s.name in moved else rc, []
        for c in cells:
            if c is not None and c.kind == "f":
                text = SH.formula(c.val, s.name, moved, back=True)
                c = Cell("f", text, c.style, attrs=c.attrs) if text is not None else None
                here = here if c is not None else None
            out.append(c)
        if here is None:
            raise Conflict()                                      # its row is gone
        return here, *out

    # ---- one sheet
    def _sheet(self, o: Sheet, s: Sheet) -> None:
        shift = self.shifts.get(s.name)
        pairs: dict = {}
        if shift:
            way = shift.kind
            rows = Change({"type": way, "sheet": s.name, "added": shift.added[:50], "removed": shift.gone[:50]},
                          "\n".join(_line(o, n, way) for n in shift.gone[:50]), "\n".join(_line(s, n, way) for n in shift.added[:50]))
            rows.back = self._rebuild(o, s, shift, rows)
            self.rows_of[s.name] = rows
            self.changes.append(rows)
            for rc in sorted(s.cells.keys() | {k for k in (shift.cell(p, back=True) for p in o.cells) if k}):
                if (p := shift.cell(rc)) is not None:
                    pairs[rc] = p
        else:
            pairs = {rc: rc for rc in sorted(o.cells.keys() | s.cells.keys())}
        diff = [rc for rc, p in pairs.items() if self._edited(o, p, s, rc)]
        used = {} if shift else self._groups(o, s, diff)
        for rc in diff:
            if rc in used:
                g = used[rc]
                if g is not None:
                    self.changes.append(self._cells(g[0], o, s, [(x, x) for x in g[2]], g[1]))
                    for x in g[2]:
                        used[x] = None
            else:
                self.changes.append(self._cells("cell", o, s, [(rc, pairs[rc])], {"ref": ref_of(rc)}))
        self._drawings(o, s)
        self._comments(o, s, shift)
        for what in ST.VALUE:
            if not ST.same(what, o, s, shift):
                self._setting(what, o, s)
        seen = set(diff)
        self._sheet_looks(o, s, [(rc, p) for rc, p in pairs.items() if rc not in seen], shift)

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

    def _cells(self, kind, o, s, pairs, where) -> Change:
        def old(p):                                               # as it reads beside the moved rows: only the edit differs
            c = o.values.get(p)
            try:
                return self.old.show(self._was(o, p)) if c is not None else ""
            except Conflict:
                return self.old.show(c)
        ch = Change({"type": kind, "sheet": s.name} | where, " | ".join(t for t in (old(p) for _rc, p in pairs[:40]) if t),
                    " | ".join(t for t in (s.show(rc) for rc, _p in pairs[:40]) if t))
        ch.cells = pairs                                          # (where it is now, where it was)
        self.of_cell.update({(s.name, rc): ch for rc, _p in pairs})

        def back(now):
            sh, gone = self._here(now, o, s), self._gone(now)
            put = []
            for rc, p in pairs:
                here, want, old = self._place(now, s, p if s.name in gone else rc, self._is(o, p, s, rc, gone), self._was(o, p, gone))
                x = sh.values.get(here)
                if (x.key if x else None) != (want.key if want is not None and want.kind else None):
                    raise Conflict()
                put.append((here, rc, p, old))
            for here, rc, p, cell in put:
                same = (o.cells[p].style, s.cells[rc].style) if p in o.cells and rc in s.cells else None
                sh.put(here, o, p, keep_style=bool(same) and self.old.styles.look(same[0]) == self.new.styles.look(same[1]), cell=cell)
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
    def _rebuild(self, o, s, shift, rows):
        """Rows went in or out: the sheet as it was, with the other changes that are kept written into it again, and all
        that somebody else did to it since."""
        def back(now):
            sh, pkg = self._here(now, o, s), now.book.pkg
            if s.name in self._since(now):
                raise Conflict()                                  # its rows moved again since: nobody can tell which is which
            before, after = self._gone(now), self._gone(now, rows)
            isback = lambda c: c in now.back or c in now.done
            want = {}
            for rc in s.values.keys() | {rc for (n, rc) in self.of_cell if n == s.name}:
                p, c = shift.cell(rc), self.of_cell.get((s.name, rc))
                cell = self._was(o, p, before) if c is not None and isback(c) else self._is(o, p, s, rc, before)
                if cell is not None and cell.kind:
                    want[rc] = cell.key
            theirs = [(rc, self._carried(shift, s, rc, sh.values.get(rc))) for rc in sorted(want.keys() | sh.values.keys())
                      if want.get(rc) != (sh.values[rc].key if rc in sh.values else None)]
            dressed = self._dressed(now, o, s, sh, shift, isback)
            keep = [(p, rc, self._is(o, p, s, rc, after)) for (n, rc), c in self.of_cell.items() if n == s.name and not isback(c)
                    and c not in now.todo for p in [shift.cell(rc)]]
            others = self._readers(now, s, sh, shift, before, after)
            looks = self.look is not None and s.name in self.look.where["sheets"] and not isback(self.look) and self.look not in now.todo
            was = _Before(now.book, sh.name)
            self._charts_follow(now, o, s, shift)
            notes = ST.Comments(sh)
            if notes.els or ST.Comments(o).els:
                self._notes_again(now, o, s, shift, notes, isback, was)
            ours = [name for name, same in (
                ("cols", _same_cols(sh, s) or _same_cols(sh, o)),
                ("merges", _merged(o, sh, shift) or _refs_of(sh) == _refs_of(s)),
                ("heights", _same_heights(self.old, o, now.book, sh, shift) or _same_heights(self.new, s, now.book, sh, None))) if same]
            if shift.axis and "cols" not in ours:
                raise Conflict()
            for rc in sorted(sh.values.keys() | sh.cells.keys()):
                if rc not in o.cells:
                    sh.put(rc, o, rc)
            for rc in o.cells:
                sh.put(rc, o, rc, cell=self._was(o, rc, after))
            if "cols" in ours:
                _swap_child(sh, s if looks and shift.axis == 0 else o, "cols")
            if "merges" in ours:
                _merges(sh, s if looks else o, ST.Refs(shift) if looks else ST.Refs())
            else:
                _merges(sh, was.sheet, ST.Refs(shift))
            if "heights" in ours:
                _heights(sh, s if looks else o, (lambda n: shift.new(n)) if looks and shift.axis == 0 else (lambda n: n))
            else:
                _heights(sh, was.sheet, shift.new if shift.axis == 0 else (lambda n: n))
            for what in ("rules", "lists", "filter", "links", "tables"):
                c = self.sets.get((s.name, what))
                kept = c is not None and not isback(c) and c not in now.todo
                if ST.VALUE[what](sh, ST.Refs()) in (ST.VALUE[what](s, ST.Refs()), ST.VALUE[what](o, ST.Refs(shift, back=True)), ST.VALUE[what](o, ST.Refs())):
                    ST.write(what, sh, s if kept else o, ST.Refs(shift) if kept else ST.Refs())
                else:
                    ST.write(what, sh, was.sheet, ST.Refs(shift))
            for p, rc, cell in keep:
                sh.put(p, s, rc, cell=cell)
            if looks:
                for rc, p in self.styled.get(s.name, ()):
                    if p in sh.cells:
                        sh._el(p, make=True).set("s", str(now.book.styles.bring(self.new.styles, s.cells[rc].style)))
            for rc, (p, cell) in theirs:
                sh.put(p, was.sheet, None if cell is None else rc, cell=cell)
            for p, style in dressed:
                sh._el(p, make=True).set("s", str(style))
            for sh2, at_, cell in others:
                sh2.put(at_, sh2, at_, keep_style=True, cell=cell)
            _rename_refs(now.book, self.old, self.new, s, o, shift, self.sets.get(("", "names")), isback, now)
            pkg.touch(sh.part)
            now.changed[None] = set()                             # everything moved: every result is calculated again
        return back

    @staticmethod
    def _carried(shift, s, rc, c) -> tuple:
        """Somebody else's cell, in its place once the rows are back: (where, what)."""
        p = shift.cell(rc)
        if p is None:
            raise Conflict()                                      # it is in a row that goes
        if c is not None and c.kind == "f":
            text = SH.formula(c.val, s.name, {s.name: shift})
            if text is None:
                raise Conflict()
            c = Cell("f", text, c.style, attrs=c.attrs)
        return p, c

    def _dressed(self, now, o, s, sh, shift, isback) -> list:
        """The cells somebody else gave another look since: (where they go, the number of their look)."""
        out, styled = [], {rc for rc, _p in self.styled.get(s.name, ())}
        for rc, c in sh.cells.items():
            p, ch = shift.cell(rc), self.of_cell.get((s.name, rc))
            old = p in o.cells and (isback(ch) if ch is not None else rc in styled and isback(self.look))
            x = self.old.styles.look(o.cells[p].style) if old else self.new.styles.look(s.cells[rc].style) if s.cells.get(rc) else None
            y = now.book.styles.look(c.style) if c is not None else None
            if y != x and not (x is None and y == now.book.styles.look(0)):
                if p is None:
                    raise Conflict()
                out.append((p, c.style))
        return out

    def _readers(self, now, s, sh, shift, before, after) -> list:
        """The formulas of the other sheets that read this one: (sheet, cell, what it holds once the rows are back)."""
        out, known = [], {}
        reads = lambda c: c.kind == "f" and (s.name in c.val or s.name.replace("'", "''") in c.val)
        for o2, s2 in self.pairs:
            if s2 is s:
                continue
            moved = self.shifts.get(s2.name)
            for rc, c2 in s2.values.items():
                if not reads(c2):
                    continue
                p, c = moved.cell(rc) if moved else rc, self.of_cell.get((s2.name, rc))
                if c is not None and (c in now.back or c in now.done):
                    x, y = self._was(o2, p, before), self._was(o2, p, after)
                else:
                    x, y = self._is(o2, p, s2, rc, before), self._is(o2, p, s2, rc, after)
                if x is not None and y is not None:
                    known[(self._here(now, o2, s2).name, p if s2.name in before else rc)] = x.key, y
        for sh2 in now.book.sheets:
            for rc, c in sh2.values.items() if sh2 is not sh else ():
                x, y = known.get((sh2.name, rc)) or (None, None)
                if x == c.key:
                    if y.key != x:
                        out.append((sh2, rc, y))
                elif reads(c):                                    # written since, or in a sheet this reply made
                    text = SH.formula(c.val, sh2.name, {s.name: shift})
                    if text is None:
                        raise Conflict("linked" if any(x2.name == sh2.name for x2 in self.new.sheets) and not any(s2.name == sh2.name for _o, s2 in self.pairs) else "edited")
                    if text != c.val:
                        out.append((sh2, rc, Cell("f", text, c.style, attrs=c.attrs)))
        return out

    def _charts_follow(self, now, o, s, shift) -> None:
        """A chart that is kept draws the same rows once they are back in their places."""
        pkg = now.book.pkg
        olds = {x[1] for o2 in self.old.sheets for x in _anchors(self.old.pkg, o2.part) if x[2] == "chart"}
        for sh2 in now.book.sheets:
            for x in _anchors(pkg, sh2.part):
                if x[2] != "chart" or x[1] in olds:               # as it always was: it says the old places already
                    continue
                part = _chart_part(pkg, x)
                for f in [f for f in pkg.tree(part).iter() if local(f) == "f"]:
                    f.text = SH.formula(f.text or "", "", {s.name: shift}) or f.text
                pkg.touch(part)

    # ---- looks
    def _sheet_looks(self, o, s, pairs, shift) -> None:
        sa, sb = self.old.styles, self.new.styles
        cells = [(rc, p) for rc, p in pairs if p in o.cells and rc in s.cells and sa.look(o.cells[p].style) != sb.look(s.cells[rc].style)]
        parts = [n for n, same in (("cols", _same_cols(o, s)), ("mergeCells", _merged(o, s, shift)),
                                   ("heights", _same_heights(self.old, o, self.new, s, shift))) if not same]
        if not cells and not parts:
            return
        self.styled[s.name] = cells
        rows = self.rows_of.get(s.name)

        def back(now):
            if rows is not None and rows in now.done:
                return                                            # the sheet has just been written as it was
            sh, undone = self._here(now, o, s), rows is not None and rows in now.back
            spots = [(self._place(now, s, p if undone else rc)[0], rc, p) for rc, p in cells]
            if parts and s.name in self._since(now):
                raise Conflict()
            through = shift if undone else None
            if ("cols" in parts and not _same_cols(sh, s) or "mergeCells" in parts and _refs_of(sh) != _refs_of(s, ST.Refs(through))
                    or "heights" in parts and not (_same_heights(now.book, sh, self.new, s, through) if undone else _same_heights(self.new, s, now.book, sh, None))):
                raise Conflict()                                  # somebody set them again since
            for here, rc, _p in spots:
                if here not in sh.cells or now.book.styles.look(sh.cells[here].style) != sb.look(s.cells[rc].style):
                    raise Conflict()
            for here, _rc, p in spots:
                sh._el(here, make=True).set("s", str(now.book.styles.bring(sa, o.cells[p].style)))
            if "cols" in parts:
                _swap_child(sh, o, "cols")
            if "mergeCells" in parts:
                _merges(sh, o, ST.Refs() if undone or not shift else ST.Refs(shift, back=True))
            if "heights" in parts:
                _heights(sh, o, shift.old if shift and shift.axis == 0 and not undone else lambda n: n)
            now.book.pkg.touch(sh.part)
        self.looks.append((s.name, back))

    def _look_back(self, now) -> None:
        for _n, fn in self.looks:
            fn(now)

    # ---- comments, and the settings of a sheet (review_sheet.py)
    def _comments(self, o, s, shift) -> None:
        a, b = ST.Comments(o), ST.Comments(s)
        at_ = lambda rc: shift.cell(rc) if shift else rc
        olds = {(shift.cell(p, back=True) if shift else p): p for p in a.words}
        for rc in sorted(k for k in b.words.keys() | olds.keys() if k is not None):
            p = at_(rc)
            x, y = a.words.get(p, "") if p is not None else "", b.words.get(rc, "")
            if x == y or p is None:                               # one on a new row is part of that row
                continue
            ch = Change({"type": "comment", "sheet": s.name, "ref": ref_of(rc)}, x, y)
            ch.note = rc

            def back(now, rc=rc, p=p, y=y):
                sh = self._here(now, o, s)
                here, cur = self._place(now, s, p if s.name in self._gone(now) else rc)[0], ST.Comments(sh)
                if cur.words.get(here, "") != y:
                    raise Conflict()
                if p in a.words:
                    cur.give(here, a, p)
                else:
                    cur.take(here)
            ch.back = back
            self.changes.append(ch)

    def _notes_again(self, now, o, s, shift, notes, isback, was) -> None:
        """The comments of a sheet whose rows go back to their places; one that somebody wrote since goes along."""
        a, b = ST.Comments(o), ST.Comments(s)
        mine = {c.note: c for c in self.changes if getattr(c, "note", None) and c.where["sheet"] == s.name}
        have = {rc: w for rc, w in b.words.items()}               # what this reply left, less what is back
        for rc, c in mine.items():
            if isback(c):
                have[rc] = a.words.get(shift.cell(rc), "")
        want = {p: (a, p) for p in a.words if shift.cell(p, back=True) not in mine}
        for rc, c in mine.items():
            p = shift.cell(rc)
            if isback(c) or c in now.todo:
                if p in a.words:
                    want[p] = (a, p)
            elif rc in b.words:
                want[p] = (b, rc)
        cur = ST.Comments(was.sheet) if any(notes.words.get(rc, "") != have.get(rc, "") for rc in notes.words.keys() | have.keys()) else notes
        for rc in cur.words.keys() | have.keys() if cur is not notes else ():
            if cur.words.get(rc, "") != have.get(rc, ""):
                p = shift.cell(rc)
                if p is None:
                    raise Conflict()
                want.pop(p, None)
                if rc in cur.words:
                    want[p] = (cur, rc)
        for rc in list(notes.els):
            notes.take(rc)
        for p, (src, q) in sorted(want.items(), key=lambda w: w[0]):
            notes.give(p, src, q)

    def _setting(self, what, o, s) -> None:
        c = Change({"type": "setting", "sheet": s.name, "what": what} | ST.how(what, o, s))
        self.sets[(s.name, what)] = c

        def back(now):
            sh, shift = self._here(now, o, s), self.shifts.get(s.name)
            undone = s.name in self._gone(now)
            if ST.VALUE[what](sh, ST.Refs()) != ST.VALUE[what](s, ST.Refs(shift) if undone else ST.Refs()):
                raise Conflict()
            ST.write(what, sh, o, ST.Refs() if undone or not shift else ST.Refs(shift, back=True))
        c.back = back
        self.changes.append(c)

    def _whole_book(self) -> None:
        """The order of the sheets, the names given to cells, and what only the old file can bring back."""
        mine, theirs = [s.name for _o, s in self.pairs], {id(o): s.name for o, s in self.pairs}
        old = [theirs[id(o)] for o in self.old.sheets if id(o) in theirs]
        if mine != old:
            def order(now):
                box = next(x for x in now.pkg.tree(now.book.main) if local(x) == "sheets")
                els = {x.get("name"): x for x in box}
                here = [n for n in els if n in mine]
                if here != [n for n in mine if n in els] or len(here) < len(mine):
                    raise Conflict()
                was = list(box)
                spots = [i for i, x in enumerate(was) if x.get("name") in mine]
                new = list(was)
                for i, n in zip(spots, old):
                    new[i] = els[n]
                for x in new:
                    box.append(x)
                for n in now.pkg.tree(now.book.main).iter(f"{{{S}}}definedName"):
                    if n.get("localSheetId"):
                        n.set("localSheetId", str(new.index(was[int(n.get("localSheetId"))])))
                now.book.sheets.sort(key=lambda x: new.index(x.el))
                now.pkg.touch(now.book.main)
            self.changes.append(Change({"type": "setting", "what": "order", "how": "changed"}, back=order))
        a, b = _names(self.old, self.old_shifts, self.shifts), _names(self.new, {}, self.shifts)
        raw = _names(self.old, {}, {}), _names(self.new, {}, {})
        if a != b and raw[0] != raw[1]:
            def names(now):
                if _names(now.book, {}, self._live(now)) != b:
                    raise Conflict()
                _write_names(now.book, self.old, {o.name: self.shifts[s.name] for o, s in self.pairs if s.name in self._live(now)}, {o.name: s.name for o, s in self.pairs})
            c = Change({"type": "setting", "what": "names", "how": "changed" if a and b else "added" if b else "removed"}, back=names)
            self.sets[("", "names")] = c
            self.changes.append(c)
        if ST.rest(self.old) != ST.rest(self.new):
            c = Change({"type": "setting", "what": "other", "how": "changed"})
            c.rest = True
            self.changes.append(c)

    def _live(self, now) -> dict:
        gone = self._gone(now)
        return {n: x for n, x in self.shifts.items() if n not in gone}

    # ---- charts and pictures
    def _drawings(self, o, s) -> None:
        a, b = _anchors(self.old.pkg, o.part), _anchors(self.new.pkg, s.part)

        def like(x, y):                                           # a chart that draws other cells now is still that chart
            return 0.5 if x.startswith("chart ") and y.startswith("chart ") else -9.0
        for st in align([x[1] for x in a], [x[1] for x in b], like):
            if st[0] == "added":
                for j in st[2]:
                    self.changes.append(Change({"type": b[j][2], "sheet": s.name}, "", b[j][3], self._anchor_out(o, s, b[j])))
            elif st[0] == "gone":
                for i in st[1]:
                    self.changes.append(Change({"type": a[i][2], "sheet": s.name}, a[i][3], "", self._anchor_in(o, s, a[i])))
            else:
                self._anchor(o, s, a[st[1]], b[st[2]])

    def _anchor(self, o, s, x, y) -> None:
        if x[2] == "chart":
            p, q = _chart(self.old.pkg, x), _chart(self.new.pkg, y)
            if p != q or x[1] != y[1]:
                w = {"type": "chart", "sheet": s.name, "how": "changed"}
                was, now = p["kind"].split(" ")[0], q["kind"].split(" ")[0]
                if was and now and was != now:                    # a line added to columns is a change, not another kind
                    w |= {"was": was, "now": now}
                words = (p["title"], q["title"]) if p["title"] != q["title"] else (x[1][6:], y[1][6:]) if x[1] != y[1] else ("", "")
                self.changes.append(Change(w, *words, self._anchor_swap(o, s, x, y, q), title=q["title"] if p["title"] == q["title"] else ""))
                return
        if ST.spot(x[0]) != ST.spot(y[0]):
            def back(now):
                sh = self._here(now, o, s)
                hit = next((h for h in _anchors(now.book.pkg, sh.part) if h[1] in (x[1], y[1]) and ST.spot(h[0]) == ST.spot(y[0])), None)
                if hit is None:
                    raise Conflict()
                size = ("from", "to", "ext", "pos")
                for z in [z for z in hit[0] if local(z) in size]:
                    hit[0].remove(z)
                for z in reversed([z for z in x[0] if local(z) in size]):
                    hit[0].insert(0, copy.deepcopy(z))
                hit[0].tag = x[0].tag
                now.book.pkg.touch(hit[4])
            self.looks.append((s.name, back))

    def _anchor_swap(self, o, s, x, y, q):
        def back(now):
            pkg, sh = now.book.pkg, self._here(now, o, s)
            reads = {y[1], _chart_reads(self.new.pkg, y, self._gone(now))}      # it followed the rows that are back
            hit = next((h for h in _anchors(pkg, sh.part) if h[1] in reads and _chart(pkg, h) == q), None)
            if hit is None:
                raise Conflict()
            old = next(c for c in hit[0].iter() if local(c) == "chart" and c.get(RID))
            rel = pkg.rel(hit[4], old.get(RID))
            new = pkg.bring(self.old.pkg, x[4], x[0], hit[4])
            swap(hit[0], new)
            self._chart_here(now, (new, "", "chart", "", hit[4]))
            rel.getparent().remove(rel)
            pkg.touch(rels_name(hit[4]))
            pkg.drop(pkg.target(hit[4], rel))
            pkg.touch(hit[4])
        return back

    def _chart_here(self, now, anchor) -> None:
        """An old chart comes back into a workbook whose rows are still moved: it draws them where they are."""
        live = {o.name: self.shifts[s.name] for o, s in self.pairs if s.name in self._live(now)}
        part = _chart_part(now.book.pkg, anchor) if live else ""
        for f in [f for f in now.book.pkg.tree(part).iter() if local(f) == "f"] if part else ():
            f.text = SH.formula(f.text or "", "", live, back=True) or f.text
        if part:
            now.book.pkg.touch(part)

    def _anchor_out(self, o, s, mine):
        def back(now):
            pkg, sh = now.book.pkg, self._here(now, o, s)
            reads = {mine[1], _chart_reads(self.new.pkg, mine, self._gone(now)) if mine[2] == "chart" else mine[1]}
            hit = next((x for x in _anchors(pkg, sh.part) if x[1] in reads), None)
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
                ST.insert(sh.root, el)
                pkg.touch(sh.part)
            new = pkg.bring(self.old.pkg, old[4], old[0], part)
            pkg.tree(part).append(new)
            if old[2] == "chart":
                self._chart_here(now, (new, "", "chart", "", part))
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
            if ST.Comments(sh).words != ST.Comments(s).words or [x[1] for x in _anchors(pkg, sh.part)] != [x[1] for x in _anchors(self.new.pkg, s.part)]:
                raise Conflict()                                  # somebody put a comment or a chart in it since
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
        now.pkg, now.changed, now.since = now.book.pkg, {}, None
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
    notes = ST.Comments(s).words                                  # a comment on a new row is part of it
    return " | ".join([s.show(rc) for rc in sorted(s.values) if rc[axis] == n] + [notes[rc] for rc in sorted(notes) if rc[axis] == n])


def _cols(sh) -> dict:
    """Column widths and hidden columns: {column: (width, hidden, whether somebody set it)}."""
    out: dict = {}
    for x in sh.child("cols") if sh.child("cols") is not None else ():
        for n in range(int(x.get("min")), min(int(x.get("max")), int(x.get("min")) + 200) + 1):
            hidden = x.get("hidden") in ("1", "true")
            out[n] = round(float(x.get("width") or 0), 1), hidden, hidden or x.get("customWidth") in ("1", "true")
    return out


def _same_cols(a, b) -> bool:
    """A width another program only wrote down, or marked as set at the same number, is not a change."""
    x, y = _cols(a), _cols(b)
    return all((n in x and n in y and x[n][:2] == y[n][:2]) or not (n in x and x[n][2] or n in y and y[n][2]) for n in x.keys() | y.keys())


def _swap_child(sh: Sheet, o: Sheet, name: str) -> None:
    for x in [x for x in sh.root if local(x) == name]:
        remove(x)
    for x in [x for x in o.root if local(x) == name]:
        new = copy.deepcopy(x)
        for c in new if name == "cols" else ():
            c.attrib.pop("style", None)
        ST.insert(sh.root, new)
    sh.book.pkg.touch(sh.part)


def _refs_of(sh, r=None) -> list:
    """The merged cells of a sheet."""
    box, r = sh.child("mergeCells"), r or ST.Refs()
    return sorted(y for y in (r.cells(x.get("ref")) for x in box if isinstance(x.tag, str)) if y) if box is not None else []


def _merged(o, s, shift) -> bool:
    return _refs_of(o) == _refs_of(s) or bool(shift) and _refs_of(o, ST.Refs(shift, there_and_back=True)) == _refs_of(s, ST.Refs(shift))


def _merges(sh, src, r) -> None:
    _swap_child(sh, src, "mergeCells")
    box = sh.child("mergeCells")
    for x in list(box) if box is not None else ():
        ref = r.cells(x.get("ref"))
        x.set("ref", ref) if ref else box.remove(x)
    if box is not None:
        box.set("count", str(len(box)))
        if not len(box):
            remove(box)


def _height(row) -> tuple:
    if row is None:
        return False, None
    return row.get("hidden") in ("1", "true"), round(float(row.get("ht")), 1) if row.get("ht") and row.get("customHeight") in ("1", "true") else None


def _same_heights(old, o, new, s, shift) -> bool:
    """The rows are as high as they were and none was hidden. A height another program only wrote down is not a change."""
    a, b = old.rows_of(o), new.rows_of(s)
    for n in a.keys() | b.keys():
        m = shift.old(n) if shift and shift.axis == 0 else n
        if m is None:
            continue
        x, y = _height(a.get(m)), _height(b.get(n))
        if x[0] != y[0] or x[1] != y[1] and not (y[1] and a.get(m) is not None and round(float(a[m].get("ht") or 0), 1) == y[1]):
            if n in b or x != (False, None):
                return False
    return True


def _heights(sh, src, line) -> None:
    """Row heights and hidden rows as `src` has them. line(n): which row of src row n is."""
    mine, theirs = sh.book.rows_of(sh), src.book.rows_of(src)
    for n, row in mine.items():
        old = theirs.get(line(n))
        for k in ("ht", "customHeight", "hidden"):
            row.attrib.pop(k, None)
            if old is not None and old.get(k):
                row.set(k, old.get(k))
    sh.book.pkg.touch(sh.part)


def _plain(text) -> str:
    """'Prices'!A1 and Prices!A1 are the same cell."""
    return re.sub(r"'([^\W\d][\w.]*)'!", r"\1!", text or "")


def _names(book, there: dict, back: dict) -> list:
    """The names given to cells: (name, the sheet it belongs to, what it reads). there, back: read through moved rows."""
    out, sheets = [], [x.get("name") for x in book.pkg.tree(book.main).iter(f"{{{S}}}sheet")]
    for x in book.pkg.tree(book.main).iter(f"{{{S}}}definedName"):
        if (x.get("name") or "").startswith("_xlnm._Filter"):
            continue
        t, i = _plain(x.text), x.get("localSheetId")
        t = SH.formula(t, "", there, back=True) or "#REF!" if there else t
        out.append((x.get("name"), sheets[int(i)] if i and int(i) < len(sheets) else "", (SH.formula(t, "", back) or "#REF!") if back else t))
    return sorted(out)


def _write_names(book, src, shifts: dict, renamed: dict) -> None:
    root, old = book.pkg.tree(book.main), src.pkg.tree(src.main)
    sheets, was = [x.get("name") for x in root.iter(f"{{{S}}}sheet")], [x.get("name") for x in old.iter(f"{{{S}}}sheet")]
    for x in [x for x in root if local(x) == "definedNames"]:
        root.remove(x)
    box = next((copy.deepcopy(x) for x in old if local(x) == "definedNames"), None)
    for x in list(box) if box is not None else ():
        i = x.get("localSheetId")
        name = was[int(i)] if i and int(i) < len(was) else ""
        home = next((n for n in (renamed.get(name, name), name) if n in sheets), None)
        if name and home is None:
            box.remove(x)
            continue
        if name:
            x.set("localSheetId", str(sheets.index(home)))
        x.text = SH.formula(x.text or "", "", shifts, back=True) or x.text
    if box is not None and len(box):
        [x for x in root if local(x) in ("sheets", "functionGroups", "externalReferences")][-1].addnext(box)
    book.pkg.touch(book.main)


def _rename_refs(book, old, new, s, o, shift, change, isback, now) -> None:
    """Rows of one sheet are back in their places: the names that point at them follow."""
    olds = {(n, sh): t for n, sh, t in _names(old, {}, {})}
    news = {(n, sh): t for n, sh, t in _names(new, {}, {})}
    sheets = [x.get("name") for x in book.pkg.tree(book.main).iter(f"{{{S}}}sheet")]
    for x in book.pkg.tree(book.main).iter(f"{{{S}}}definedName"):
        i = x.get("localSheetId")
        key = (x.get("name"), sheets[int(i)] if i and int(i) < len(sheets) else "")
        t, was = _plain(x.text), olds.get(key)
        if news.get(key) == was:
            continue                                              # it was never changed, so it says the old place already
        got = SH.formula(t, "", {s.name: shift})
        x.text = was if was is not None and SH.formula(was, "", {o.name: shift}, back=True) == t else got or t
        book.pkg.touch(book.main)


class _Before:
    """The sheet as it was just before this change went back, read again only when something of it is carried over."""

    def __init__(self, book, name):
        self.data, self.name, self._sheet = book.pkg.save(), name, None

    @property
    def sheet(self) -> Sheet:
        self._sheet = self._sheet or Book(self.data).sheet(self.name)
        return self._sheet


def _chart_part(pkg, anchor) -> str:
    c = next(c for c in anchor[0].iter() if local(c) == "chart" and c.get(RID))
    rel = pkg.rel(anchor[4], c.get(RID))
    t = pkg.target(anchor[4], rel) if rel is not None else ""
    return t if pkg.has(t) else ""


def _chart_reads(pkg, anchor, shifts) -> str:
    """What a chart is known by (_anchors), read through moved rows."""
    part = _chart_part(pkg, anchor)
    fs = [SH.formula(f.text or "", "", shifts) or f.text or "" for f in pkg.tree(part).iter() if local(f) == "f"] if part else []
    return "chart " + " ".join(sorted(f.replace("$", "").replace("'", "") for f in fs))


def _chart(pkg, anchor) -> dict:
    t = _chart_part(pkg, anchor)
    return ST.chart_facts(pkg.tree(t)) if t else {"kind": "", "title": "", "look": []}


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
