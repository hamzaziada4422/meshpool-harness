"""What a sheet doesn't show in its cells, said in one short line each: rows, columns and sheets that are hidden, a total
that takes them in, headings on two lines, the unit in the title, numbers stored as text, values that can be read two
ways, formulas never calculated, figures from other workbooks, pivot tables, macros.

A row hidden in Excel was read as an ordinary line, and its 999 as an ordinary cost. The sheet's own XML is read once as
plain bytes for this (openpyxl's quick reader gives neither hidden rows nor merged cells), and rows nobody hid cost no time:
a ledger of 120,000 rows must stay quick. Each line starts with NOTE, and an ordinary sheet gets none."""
from __future__ import annotations

import bisect
import datetime as _dt
import posixpath
import re
import zipfile
from xml.etree import ElementTree

NOTE = "[Note: "
CELLS = 12                                          # cells, ranges or columns named in one line
_WHY = {"": "", "filter": ": filtered out", "group": ": in a closed group"}
_ATTR = re.compile(rb"""([\w:]+)\s*=\s*(?:"([^"]*)"|'([^']*)')""")
_DATA = re.compile(rb"<((?:\w+:)?)sheetData\b[^>]*?(/?)>")
_TOTAL = re.compile(r"(?i)\b(?:sub-?|grand )?total(?:s|e|en)?\b|\bsums?\b|\bsomme\b|\bsumme\b|إجمالي|اجمالي|الإجمالي|المجموع|مجموع")


def _attrs(raw: bytes) -> dict:
    return {k.rpartition(b":")[2].decode(): (a or b).decode("utf-8", "replace") for k, a, b in _ATTR.findall(raw)}


def letter(n: int) -> str:
    out = ""
    while n:
        n, k = divmod(n - 1, 26)
        out = chr(65 + k) + out
    return out


def _index(letters: str) -> int:
    n = 0
    for ch in letters:
        n = n * 26 + ord(ch) - 64
    return n


def _spans(ns) -> list[tuple[int, int]]:
    out: list = []
    for n in sorted(ns):
        if out and n == out[-1][1] + 1:
            out[-1][1] = n
        else:
            out.append([n, n])
    return [tuple(x) for x in out]


def _and(parts: list[str]) -> str:
    return parts[0] if len(parts) == 1 else ", ".join(parts[:-1]) + " and " + parts[-1]


def _named(ns, name=str, word: str = "row") -> str:
    """"row 4", "rows 4, 7 to 9 and 12", "rows 1 to 3, ... and 1,204 more"."""
    ns = sorted(ns)
    spans = _spans(ns)
    said = [name(a) if a == b else f"{name(a)} to {name(b)}" if b > a + 1 else f"{name(a)}, {name(b)}" for a, b in spans[:CELLS]]
    left = len(ns) - sum(b - a + 1 for a, b in spans[:CELLS])
    text = ", ".join(said) + f" and {left:,} more" if left else _and(", ".join(said).split(", "))
    return f"{word}{'s' if len(ns) > 1 else ''} {text}"


# ------------------------------------------------------------------------------------------------ the sheet's own XML
class Marks:
    """What is hidden or merged in one sheet. rows: {row: "" by hand, "filter" or "group"}, only rows with something in them;
    numbers: {column: [(row, value)]} of the hidden cells that hold a number (value None: a formula without a result)."""

    def __init__(self):
        self.rows: dict[int, str] = {}
        self.cols: dict[int, str] = {}
        self.numbers: dict[int, list] = {}
        self.merges: list[tuple[int, int, int, int]] = []        # first column, first row, last column, last row
        self.unvalued = 0                                         # formulas with no result in the file

    def hides(self, r: int, c: int) -> bool:
        return r in self.rows or c in self.cols

    def add(self, r: int, c: int, value) -> None:
        self.numbers.setdefault(c, []).append((r, value))

    def inside(self, c0: int, r0: int, c1: int, r1: int, manual_only: bool = False, cols_only: bool = False) -> list[tuple[int, int, object]]:
        """The hidden cells of a range that change its sum: (row, column, value)."""
        out = []
        for c, cells in self.numbers.items():
            if not c0 <= c <= c1:
                continue
            for r, v in cells[bisect.bisect_left(cells, r0, key=lambda x: x[0]):]:
                if r > r1:
                    break
                by_row = self.rows.get(r)
                if by_row is not None and (cols_only or (manual_only and by_row == "filter")):
                    continue                                      # left out of the sum with its row, hidden column or not
                out.append((r, c, v))
        return out


def _hidden(a: dict, size: str) -> bool:
    return a.get("hidden") in ("1", "true") or a.get(size) in ("0", "0.0")


def scan(src, width: int = 0) -> Marks:
    """The marks of a sheet from its XML. width: the last column with a cell, so that a sheet whose unused columns are all
    hidden says nothing of them."""
    m, buf = Marks(), b""
    while not (start := _DATA.search(buf)):
        block = src.read(1 << 20)
        if not block:
            return m
        buf += block
    px = re.escape(start[1])
    for tag in re.findall(rb"<" + px + rb"col\b([^>]*)>", buf[:start.start()]):
        a = _attrs(tag)
        if _hidden(a, "width"):
            for c in range(int(a.get("min", 0)), min(int(a.get("max", 0)), width or 16384) + 1):
                m.cols[c] = "group" if int(a.get("outlineLevel") or 0) else ""
    row_tag, close = re.compile(rb"<" + px + rb"row\b([^>]*)>"), b"</" + start[1] + b"row>"
    cell = re.compile(rb"<" + px + rb"c\b([^>]*?)(?:/>|>(.*?)</" + px + rb"c>)", re.S)
    v_tag = re.compile(rb"<" + px + rb"v\b[^>]*>([^<]*)</" + px + rb"v>")
    f_mark = b"<" + start[1] + b"f"
    bare = re.compile(rb"<" + px + rb"c\b([^>]*)>\s*<" + px + rb"f\b[^>]*(?:/>|>[^<]*</" + px + rb"f>)\s*(?:<" + px + rb"v\s*/>|<" + px
                      + rb"v>\s*</" + px + rb"v>)?\s*</" + px + rb"c>")
    in_cols = re.compile(rb"<" + px + rb"c\b([^>]*?\br=[\"'](?:" + b"|".join(letter(c).encode() for c in m.cols) + rb")\d+[\"'][^>]*?)(?:/>|>(.*?)</"
                         + px + rb"c>)", re.S) if m.cols else None
    used: set = set()
    state = {"row": 0, "count": False}

    def value(a: dict, body: bytes) -> tuple[bool, object]:
        """(something is in the cell, its number, None for a formula without one, False for no number)"""
        got = v_tag.search(body)
        text = got[1].strip() if got else b""
        if a.get("t", "n") == "n":
            if text:
                try:
                    return True, float(text)
                except ValueError:
                    return True, False
            return f_mark in body, None if f_mark in body else False
        return bool(text) or b"<" + start[1] + b"is" in body, False

    def rows(block: bytes) -> None:
        if f_mark in block:
            m.unvalued += sum(_attrs(a).get("t") != "str" for a in bare.findall(block))        # t="str": the result is an empty text
        if in_cols and not state["count"]:
            for tag, body in in_cols.findall(block):
                a = _attrs(tag)
                there, n = value(a, body)
                at = re.fullmatch(r"([A-Z]+)(\d+)", a.get("r", ""))
                if there and at:
                    used.add(_index(at[1]))
                    if n is None or n:
                        m.add(int(at[2]), _index(at[1]), n)
        if not state["row"] and (first := row_tag.search(block)):
            state["count"] = "r" not in _attrs(first[1])          # rows without a number are counted from the first on
        if not (state["count"] or b"hidden=" in block or b'ht="0' in block or b"hidden =" in block):
            state["row"] = state["row"] or 1
            return
        for tag in row_tag.finditer(block):
            a = _attrs(tag[1])
            state["row"] = r = int(a.get("r") or state["row"] + 1)
            if not _hidden(a, "ht") or tag[1].endswith(b"/"):
                continue
            end = block.find(close, tag.end())
            col, there = 0, False
            for at, body in cell.findall(block[tag.end():end if end >= 0 else len(block)]):
                ca = _attrs(at)
                where = re.match(r"[A-Z]+", ca.get("r", ""))
                col = _index(where[0]) if where else col + 1
                some, n = value(ca, body)
                there = there or some
                if some and (n is None or n) and col not in m.cols:
                    m.add(r, col, n)
            if there:
                m.rows[r] = "group" if int(a.get("outlineLevel") or 0) else ""

    if start[2]:
        rest = buf[start.end():]
    else:
        rest, shut = buf[start.end():], b"</" + start[1] + b"sheetData>"
        while (end := rest.find(shut)) < 0:
            block = src.read(1 << 20)
            if not block:
                end = len(rest)
                break
            rest += block
            cut = rest.rfind(close) + len(close)
            if cut >= len(close) and rest.find(shut) < 0:
                rows(rest[:cut])
                rest = rest[cut:]
        rows(rest[:end])
        rest = rest[end:]
    while block := src.read(1 << 20):
        rest += block
    m.cols = {c: k for c, k in m.cols.items() if c in used or state["count"]}
    for a in map(_attrs, re.findall(rb"<" + px + rb"mergeCell\b([^>]*)>", rest)):
        if box := _box(a.get("ref", "")):
            m.merges.append(box)
    for a, body in re.findall(rb"<" + px + rb"autoFilter\b([^>]*[^/])>(.*?)</" + px + rb"autoFilter>", rest, re.S):
        if b"filterColumn" in body:
            filtered(m, _attrs(a).get("ref", ""))
    for cells in m.numbers.values():
        cells.sort(key=lambda x: x[0])
    return m


def filtered(m: Marks, ref: str) -> None:
    """The hidden rows under a filter that is on were hidden by it, not by hand."""
    if box := _box(ref):
        for r in m.rows:
            if box[1] < r <= box[3]:
                m.rows[r] = "filter"


def _box(ref: str) -> tuple[int, int, int, int] | None:
    got = re.fullmatch(r"\$?([A-Z]{1,3})\$?(\d+)(?::\$?([A-Z]{1,3})\$?(\d+))?", ref or "")
    if not got:
        return None
    c0, r0 = _index(got[1]), int(got[2])
    c1, r1 = (_index(got[3]), int(got[4])) if got[3] else (c0, r0)
    return min(c0, c1), min(r0, r1), max(c0, c1), max(r0, r1)


def from_loaded(vws, fws=None) -> Marks:
    """The same for a sheet openpyxl has loaded whole."""
    m = Marks()
    width = vws.max_column or 1
    for key, d in vws.column_dimensions.items():
        if d.hidden or d.width == 0:
            a = d.min or _index(key)
            for c in range(a, min(d.max or a, width) + 1):
                m.cols[c] = "group" if d.outlineLevel else ""
    rows = {r: "group" if d.outlineLevel else "" for r, d in vws.row_dimensions.items() if d.hidden or d.height == 0}
    m.merges = [(b.min_col, b.min_row, b.max_col, b.max_row) for b in vws.merged_cells.ranges]
    used, seen = set(), set()
    if rows or m.cols:
        for row in (fws or vws).iter_rows():
            for cell in row:
                if cell.value is None or not (cell.row in rows or cell.column in m.cols):
                    continue
                used.add(cell.column)
                seen.add(cell.row)
                v = vws.cell(cell.row, cell.column).value
                if v is None or (is_number(v) and v):
                    m.add(cell.row, cell.column, v)
    m.cols = {c: k for c, k in m.cols.items() if c in used}
    m.rows = {r: k for r, k in rows.items() if r in seen}
    if vws.auto_filter.ref and vws.auto_filter.filterColumn:
        filtered(m, vws.auto_filter.ref)
    for t in vws.tables.values():
        if t.autoFilter and t.autoFilter.filterColumn:
            filtered(m, t.autoFilter.ref)
    return m


def from_xls(sh) -> Marks:
    """The same for a sheet of an old .xls, opened by xlrd with its formats."""
    m = Marks()
    for c, info in getattr(sh, "colinfo_map", {}).items():
        if (info.hidden or info.width == 0) and c < sh.ncols and any(sh.cell_type(r, c) not in (0, 6) for r in range(sh.nrows)):
            m.cols[c + 1] = "group" if info.outline_level else ""
    for r, info in getattr(sh, "rowinfo_map", {}).items():
        if (info.hidden or info.height == 0) and r < sh.nrows and any(t not in (0, 6) for t in sh.row_types(r)):
            m.rows[r + 1] = "group" if info.outline_level else ""
    for r in range(sh.nrows) if m.cols else [r - 1 for r in sorted(m.rows)]:
        for c in range(sh.row_len(r)):
            if m.hides(r + 1, c + 1) and sh.cell_type(r, c) == 2 and sh.cell_value(r, c):
                m.add(r + 1, c + 1, sh.cell_value(r, c))
    m.merges = [(c0 + 1, r0 + 1, c1, r1) for r0, r1, c0, c1 in getattr(sh, "merged_cells", [])]
    return m


# ------------------------------------------------------------------------------------------------ the workbook's other parts
class Book:
    """The parts of an .xlsx beside its cells: tables, pivot tables, links to other workbooks, macros. A part that can't be
    read is left out; the cells stand without it."""

    def __init__(self, path=None, wb=None, forms=None):
        self.names, self.hidden, self.links, self.tables, self.pivots = [], set(), {}, {}, {}
        self.macros, self._marks, self._wb, self._forms = False, {}, wb, forms
        self.defined = {}                                         # {(sheet or "", name): what it stands for}
        if wb is not None:
            for where, there in [("", wb), *((ws.title, ws) for ws in wb.worksheets)]:
                for name, d in (getattr(there, "defined_names", None) or {}).items():
                    self.defined[(where, name.lower())] = str(getattr(d, "attr_text", "") or "")
            self.names = list(wb.sheetnames)
            self.hidden = {ws.title for ws in wb.worksheets if getattr(ws, "sheet_state", "visible") != "visible"}
        if path is not None:
            with zipfile.ZipFile(path) as z:
                self._parts(z)

    def _parts(self, z: zipfile.ZipFile) -> None:
        have = set(z.namelist())
        self.macros = any(n.endswith("vbaProject.bin") for n in have)

        def tree(name):
            return ElementTree.fromstring(z.read(name)) if name in have else ElementTree.Element("none")

        def rels(name):
            d, _, f = name.rpartition("/")
            return {r.get("Id"): (r.get("Type", "").rpartition("/")[2], r.get("Target", "") if r.get("TargetMode") == "External" else
                                  posixpath.normpath(posixpath.join(d, r.get("Target", ""))) if not r.get("Target", "").startswith("/")
                                  else r.get("Target", "")[1:]) for r in tree(f"{d}/_rels/{f}.rels".lstrip("/"))}

        def ident(e):
            return next((v for k, v in e.attrib.items() if k.endswith("}id")), "")
        if not any(re.search(r"/(?:tables|pivotTables|externalLinks)/", n) for n in have):
            return
        main = next((t for k, t in rels("").values() if k == "officeDocument"), "xl/workbook.xml")
        book, to = tree(main), rels(main)
        for n, e in enumerate((e for e in book.iter() if e.tag.endswith("}externalReference")), start=1):
            for kind, target in rels(to.get(ident(e), ("", ""))[1]).values():
                if kind.startswith("externalLink") or kind == "xlPathMissing":
                    from urllib.parse import unquote
                    self.links.setdefault(n, re.split(r"[\\/]", unquote(target))[-1])
        for s in (e for e in book.iter() if e.tag.endswith("}sheet")):
            for kind, target in rels(to.get(ident(s), ("", ""))[1]).values():
                if kind == "table":
                    t = tree(target)
                    self.tables[(t.get("displayName") or t.get("name") or "").lower()] = (
                        s.get("name"), t.get("ref", ""), [c.get("name", "") for c in t.iter() if c.tag.endswith("}tableColumn")],
                        any(e.tag.endswith("}filterColumn") for e in t.iter()), int(t.get("totalsRowCount") or 0))
                elif kind == "pivotTable":
                    t = tree(target)
                    cache = next((c for k, c in rels(target).values() if k == "pivotCacheDefinition"), "")
                    d = tree(cache)
                    src = next((e for e in d.iter() if e.tag.endswith("}worksheetSource")), None)
                    where = "" if src is None else src.get("name") or (f"{src.get('sheet') or ''}!{src.get('ref') or ''}").strip("!")
                    if src is not None and ident(src):
                        where = "another workbook"
                    at = next((e.get("ref", "") for e in t.iter() if e.tag.endswith("}location")), "")
                    self.pivots.setdefault(s.get("name"), []).append((at, where, d.get("refreshedDate")))

    def marks(self, name: str) -> Marks:
        """The marks of a sheet, read when first asked for."""
        if name not in self._marks:
            m = Marks()
            ws = self._wb[name] if self._wb is not None and name in self._wb.sheetnames else None
            if hasattr(ws, "_get_source"):
                with ws._get_source() as src:
                    m = scan(src, ws.max_column or 0)
            elif hasattr(ws, "row_dimensions"):
                m = from_loaded(ws, self._forms[name] if self._forms is not None else None)
            for sheet, ref, _, on, _ in self.tables.values():
                if sheet == name and on:
                    filtered(m, ref)
            self._marks[name] = m
        return self._marks[name]

    def hides_something(self) -> bool:
        return bool(self.hidden) or self._wb is None or any(self.marks(n).numbers for n in self.names)


# ------------------------------------------------------------------------------------------------ totals over hidden cells
_NAME = re.compile(r"(?<![\w.!'\"\]$:])([^\W\d][\w.]*)(?![\w.(!:\[$])")
_SHEET = r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*(?::[^\W\d][\w.]*)?))!"
_REF = re.compile(rf"(?:{_SHEET})?(\$?[A-Z]{{1,3}}\$?\d+(?::\$?[A-Z]{{1,3}}\$?\d+)?|\$?[A-Z]{{1,3}}:\$?[A-Z]{{1,3}}|\$?\d+:\$?\d+)")
_TABLE = re.compile(r"([^\W\d]\w*)\[(?:\[#(?:Data|All)\],)?\[?([^\[\]#@]+)\]?\]")
_NESTED = re.compile(r"(?i)(?<![\w.])(?:SUBTOTAL|AGGREGATE)\s*\(")


def _args(f: str, at: int) -> tuple[list[str], int]:
    """The arguments of a call whose bracket opens before `at`, and where it closes."""
    depth, quote, out, start = 1, "", [], at
    for i in range(at, len(f)):
        ch = f[i]
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
            if not depth:
                return [*out, f[start:i].strip()], i + 1
        elif ch in ",;" and depth == 1:
            out.append(f[start:i].strip())
            start = i + 1
    return [], len(f)


def _place(arg: str, here: str, book: Book, deep: bool = False) -> list[tuple[str, int, int, int, int]]:
    """The ranges an argument names, [(sheet, first column, first row, last column, last row)]; [] for anything else."""
    if _NAME.fullmatch(arg) and (stands := book.defined.get((here, arg.lower())) or book.defined.get(("", arg.lower()))) and not deep:
        return [p for x in re.findall(r"(?:'(?:[^']|'')*'|[^,'])+", stands.lstrip("=")) for p in _place(x.strip(), here, book, True)]
    if t := _TABLE.fullmatch(arg):
        got = book.tables.get(t[1].lower())
        box = _box(got[1]) if got else None
        if not box or t[2] not in got[2]:
            return []
        c = box[0] + got[2].index(t[2])
        return [(got[0], c, box[1] + 1, c, box[3] - got[4])]
    m = _REF.fullmatch(arg)
    if not m:
        return []
    sheet, ref = (m[1] or "").replace("''", "'") or m[2] or here, m[3].replace("$", "")
    if box := _box(ref):
        pass
    elif ref[0].isdigit():
        a, b = sorted(map(int, ref.split(":")))
        box = (1, a, 16384, b)
    else:
        a, b = sorted(map(_index, ref.split(":")))
        box = (a, 1, b, 1048576)
    names = [sheet]
    if ":" in sheet and sheet not in book.names:                 # Jan:Dec!B5, with every sheet between them
        a, _, b = sheet.partition(":")
        if a in book.names and b in book.names:
            i, j = sorted((book.names.index(a), book.names.index(b)))
            names = book.names[i:j + 1]
    return [(n, *box) for n in names if n in book.names or n == here]


class Grid:
    """The cells of a sheet that are shown: values, formulas and number formats by (row, column)."""

    def __init__(self, name: str, last: int = 0, whole: bool = False):
        self.name, self.last, self.whole = name, last, whole      # whole: no row of the sheet is missing here
        self.values: dict = {}
        self.forms: dict = {}
        self.formats: dict = {}

    def put(self, r: int, c: int, value, formula=None, fmt=None) -> None:
        if value not in (None, ""):
            self.values[(r, c)] = value
        if formula:
            self.forms[(r, c)] = formula
        if fmt and is_number(value) and "," in fmt:
            self.formats[(r, c)] = fmt
        self.last = max(self.last, r)

    def row(self, r: int) -> list[tuple[int, object]]:
        if not hasattr(self, "_rows"):
            self._rows: dict = {}
            for (k, c), v in sorted(self.values.items()):
                self._rows.setdefault(k, []).append((c, v))
        return self._rows.get(r, [])


def is_number(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _total(f: str, here: str, book: Book) -> tuple[tuple[str, int, int, int, int], int] | None:
    """(the range, 0 or the 9 or 109 of a SUBTOTAL) of a formula that is =SUM(one range) or =SUBTOTAL(9, one range) and nothing else.
    None for any other: a variance, a due date, a share, a rate, a projection or a check has a sum in it too and is no total."""
    m = re.match(r"=\s*(SUM|SUBTOTAL)\s*\(", f, re.I)
    args, end = _args(f, m.end()) if m else ([], 0)
    how = 0
    if m and m[1].upper() == "SUBTOTAL":
        if len(args) != 2 or args[0] not in ("9", "109"):
            return None
        how = int(args.pop(0))
    if len(args) != 1 or f[end:].strip():
        return None
    places = _place(args[0], here, book)
    return (places[0], how) if len(places) == 1 and places[0][1:3] != places[0][3:5] else None


def _in(at: tuple[int, int], within: tuple | None) -> bool:
    return within is None or (within[1] <= at[0] <= within[3] and within[0] <= at[1] <= within[2])


_CELL = re.compile(r"(?<![\w.'!$])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\w(])")


def _moved(f: str, dr: int, dc: int) -> str:
    """The formula as it is when it is copied so many rows down and columns to the right."""
    def to(m) -> str:
        c, r = _index(m[2]) + (0 if m[1] else dc), int(m[4]) + (0 if m[3] else dr)
        return f"{m[1]}{letter(c) if c > 0 else '#'}{m[3]}{r}"
    return _CELL.sub(to, f)


def _carried(g: Grid, at: tuple[int, int], box: tuple[int, int, int, int]) -> bool:
    """=SUM(B$2:B9) copied down beside its list, or a window that moves along with it: a running figure and no total."""
    (r, c), (c0, r0, c1, r1), f = at, box, g.forms[at]
    return any((moved := _moved(f, k * dr, k * dc)) != f and moved == g.forms.get((r + k * dr, c + k * dc))
               for dr, dc, along in ((1, 0, r1 > r0), (0, 1, c1 > c0)) if along for k in (-1, 1))


def _hits(g: Grid, book: Book, place: tuple, how: int) -> list[tuple[int, int, object]]:
    """The hidden cells that such a formula adds up. The lines of a closed group are not among them: an outline shows that they are there.
    A SUBTOTAL leaves out what a filter hides, or all hidden rows, and every other SUBTOTAL."""
    m = book.marks(place[0])
    hit = [x for x in m.inside(*place[1:], how == 9, how == 109) if (m.rows[x[0]] if x[0] in m.rows else m.cols.get(x[1])) != "group"]
    if how and hit:
        return [x for x in hit if not _NESTED.search(g.forms.get(x[:2], ""))] if place[0] == g.name else []
    return hit


def _over_hidden(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    """The totals of a sheet that take in what is hidden."""
    here = book.marks(g.name)
    found: dict = {}                                              # {(kind, sheet, hidden rows, hidden columns): [the amount, cells]}
    known: dict = {}
    shown: dict = {}                                              # {column: the rows with a formula that is seen}
    cells = [at for at in sorted(g.forms) if not here.hides(*at)] if book.hides_something() else []
    for r, c in cells:
        shown.setdefault(c, []).append(r)
    for at in cells:
        value = g.values.get(at)
        if not _in(at, within) or not (value is None or is_number(value)):
            continue
        f = g.forms[at]
        if value != 0 and g.name not in book.hidden and (one := _place(f[1:].strip(), g.name, book)) and len(one) == 1 and one[0][1:3] == one[0][3:5]:
            if one[0][0] in book.hidden:
                found.setdefault(("figure", one[0][0], (), ()), [None, []])[1].append(at)
            continue
        if not (got := _total(f, g.name, book)) or _carried(g, at, got[0][1:]):
            continue
        sheet, *box = got[0]
        if sheet in book.hidden and g.name not in book.hidden:
            found.setdefault(("sheet", sheet, (), ()), [None, []])[1].append(at)
            continue
        if got not in known:
            known[got] = None
            if hit := _hits(g, book, *got):
                rows = book.marks(sheet).rows
                # a subtotal in the range can hold the hidden row once more, and then the amount is another one
                sure = sheet == g.name and g.whole and all(is_number(v) for *_, v in hit) and not any(
                    bisect.bisect_left(rs, box[1]) < bisect.bisect_right(rs, box[3]) for c, rs in shown.items() if box[0] <= c <= box[2])
                known[got] = (("total", sheet, tuple(sorted({r for r, *_ in hit if r in rows})), tuple(sorted({c for r, c, _ in hit if r not in rows}))),
                              sum(v for *_, v in hit) if sure else None)
        if known[got]:
            key, n = known[got]
            found.setdefault(key, [n, []])[1].append(at)
    for cell, hit in _typed_totals(g, here):
        if _in(cell, within):
            key = ("total", g.name, tuple(sorted({r for r, c, _ in hit if r in here.rows})), tuple(sorted({c for r, c, _ in hit if r not in here.rows})))
            found.setdefault(key, [sum(v for *_, v in hit), []])[1].append(cell)
    out = []
    for (kind, sheet, rows, cols), (n, at) in sorted(found.items(), key=lambda x: min(x[1][1]))[:CELLS]:
        many = len(set(at)) > 1
        if kind == "figure":
            out.append(f"{NOTE}the figure{'s' if many else ''} in {_cells(at)} come{'' if many else 's'} from the hidden sheet {sheet}]")
            continue
        what = f"cells of the hidden sheet {sheet}" if kind == "sheet" else "hidden " + _and([x for x in (
            rows and _named(rows), cols and _named(cols, letter, "column")) if x]) + ("" if sheet == g.name else f" of the sheet {sheet}")
        out.append(f"{NOTE}the total{'s' if many else ''} in {_cells(at)} include{'' if many else 's'} {what}"
                   + (_adds(n, len(rows) + len(cols) > 1) if n and not many else "") + "]")
    return out


def _adds(n: float, many: bool) -> str:
    return f", which {'add' if many else 'adds'} {n:.12g}" if n > 0 else f", which {'take' if many else 'takes'} {-n:.12g} away"


def _typed_totals(g: Grid, m: Marks):
    """A total typed or pasted as a number, that is right only with the hidden rows above it."""
    if not m.rows:
        return
    for r in range(2, g.last + 1):
        row = g.row(r)
        if r in m.rows or not row or not any(isinstance(v, str) and len(v) < 60 and _TOTAL.search(v) for _, v in row[:3]):
            continue
        for c, v in row:
            if not is_number(v) or (r, c) in g.forms or c in m.cols:
                continue
            up, all_, seen = r - 1, 0.0, 0.0
            hit, count = [], 0
            while is_number(x := g.values.get((up, c))):
                all_ += x
                count += 1
                if up in m.rows:
                    hit += [(up, c, x)] if x else []
                else:
                    seen += x
                up -= 1
            near = max(1e-6, abs(v) * 1e-9)
            if hit and count > 1 and abs(all_ - v) <= near < abs(seen - v):
                yield (r, c), hit


# ------------------------------------------------------------------------------------------------ numbers and dates as text
_DIGITS = {**{0x660 + i: str(i) for i in range(10)}, **{0x6F0 + i: str(i) for i in range(10)}, 0x66C: "\u2019", 0x60C: ",", 0x66B: "\u066b",
           0xA0: " ", 0x202F: " ", 0x2009: " ", 0x2212: "-", 0x2013: "-", 0x200E: None, 0x200F: None}
_CUR = (r"(?:EGP|USD|EUR|GBP|SAR|AED|QAR|KWD|BHD|OMR|JOD|MAD|TND|DZD|INR|PKR|BDT|CHF|JPY|CNY|TRY|CAD|AUD|SGD|ZAR|NGN|KES|BRL|SEK|NOK|DKK|PLN|"
        r"L\.?E\.?|Rs\.?|US\$|[$€£¥₹])")
_MONEY = rf"(?:{_CUR}|ج\.م\.?|ر\.س\.?|جنيه|ريال|درهم|دينار|دولار)"
_FIGURE = re.compile(rf"(?P<open>\()?\s*(?P<s1>[-+])?\s*(?:{_MONEY}\s*)?(?P<s2>-)?(?P<n>\d[\d.,\u066b\u2019' ]*?)\s*(?P<pct>[%٪])?\s*(?:{_MONEY})?(?P<s3>-)?\s*(?P<close>\))?")
_GROUPS = re.compile(r"\d{1,3}(?:([ ,.\u2019'])\d{3})(?:\1\d{3})*")
_LAKH = re.compile(r"\d{1,2}(?:,\d{2})+,\d{3}")
_DATE = re.compile(r"\s*(\d{1,2})([/-])(\d{1,2})\2(\d{4}|\d{2})(?:[ T]\d{1,2}:\d{2}.*)?\s*")
_CODE = re.compile(r"(?i)\b(?:codes?|ids?|no|nos|num|number|ref|reference|account|acct|a/c|phone|mobile|tel|fax|zip|post ?codes?|postal|postleitzahl|sku|serial|iban|vat|version|section|"
                   r"clause|year|release|revision|build|wbs|boq|outline|chapter|paragraph|para|article|section)\b|رقم|كود|هاتف|موبايل|سنة|حساب|بند|№|#")
_LISTED = re.compile(r"(?i)\s*(?:(?:work|bill|cost|pay|line) )?(?:items?|tasks?|line|pos(?:ition)?|level|activity|step|s/?n|s[rl])\.?\s*")      # the whole heading
_NUMBERED = re.compile(r"\s*\d{1,3}(?:\.\d{1,3}){2,}\.?\s*")                # 1.2.10 as a line of a contract or a bill of quantities
_BY_DAY = re.compile(r"(?i)date|\bday\b|\bdue\b|\bpaid\b|issued|period|تاريخ|يوم")
_NO_DATE = re.compile(r"(?i)\b(?:scores?|results?|records?|ratios?|sizes?|dimensions?|scale|parts?|fractions?|grades?|mix|odds|w[-/]d[-/]l|w[-/]l[-/]d)\b|نتيجة|مقاس")


class Figure:
    """A number written as text. reads: its value, or the two it can be; sign: the decimal sign it proves; groups: the sign it
    proves to part thousands; plain: only digits; strong: nothing but a number is written so."""

    __slots__ = ("text", "reads", "sign", "groups", "plain", "strong", "arabic")

    def __init__(self, text, reads, sign="", groups="", plain=False, strong=False, arabic=False):
        self.text, self.reads, self.sign, self.groups = text, reads, sign, groups
        self.plain, self.strong, self.arabic = plain, strong, arabic


def figure(text: str) -> Figure | None:
    if len(text) > 40 or not any(ch.isdigit() for ch in text):
        return None
    t = text.strip().translate(_DIGITS)
    m = _FIGURE.fullmatch(t)
    if not m or bool(m["open"]) != bool(m["close"]):
        return None
    body = m["n"].strip()
    minus = -1 if m["open"] or "-" in (m["s1"], m["s2"], m["s3"]) else 1
    by = minus * (0.01 if m["pct"] else 1)
    arabic = bool(re.search("[\u0660-\u0669\u06f0-\u06f9]", text))

    def made(values, **kw) -> Figure:
        return Figure(text.strip(), [round(v * by, 12) for v in values], arabic=arabic, **kw)
    if body.isdigit():
        if len(body) > 15 or (len(body) > 1 and body[0] == "0"):
            return None
        return made([int(body)], plain=body == t)
    clean = re.sub(r"[ ,.\u2019']", "", body)
    if "\u066b" in body:                                          # the Arabic decimal sign is only that
        whole, _, part = clean.partition("\u066b")
        return made([float(f"{whole}.{part}")], strong=True) if whole.isdigit() and part.isdigit() else None
    if _LAKH.fullmatch(body):
        return made([int(clean)], groups=",", strong=True)
    if (g := _GROUPS.fullmatch(body)) and body[0] != "0":
        s, n = g[1], int(clean)
        if s in ",." and len(clean) <= 6:
            a, _, b = body.partition(s)
            return made([n, float(f"{a}.{b}")], strong=s == ",")
        return made([n], groups=s, strong=s == ",")
    d = re.fullmatch(r"(.*?)([.,])(\d+)", body)
    if not d or (whole := d[1]) == "":
        return None
    g = _GROUPS.fullmatch(whole) or _LAKH.fullmatch(whole)
    if not whole.isdigit() and (not g or (g.re is _GROUPS and g[1] == d[2]) or (g.re is _LAKH and d[2] == ",")):
        return None
    if whole.isdigit() and len(whole) > 1 and whole[0] == "0":
        return None
    n = float(re.sub(r"\D", "", whole) + "." + d[3])
    return made([n], sign=d[2], groups="" if whole.isdigit() else "," if g.re is _LAKH else g[1], strong=not whole.isdigit())


def _is_code(head: str, texts=()) -> bool:
    """A column that numbers its rows: 1.100 is an item there and 4.2.10 a clause, not an amount."""
    return bool(_CODE.search(head) or _LISTED.fullmatch(head) or any(_NUMBERED.fullmatch(t) and not _GROUPS.fullmatch(t.strip()) for t in texts))


def _open(column: list[Figure]) -> tuple[list[Figure], tuple[Figure, Figure] | None]:
    """The figures of a column that are open, and the two that show why. "1,250" is 1250 or 1.25, and also an item, a time or a cost centre.
    No heading and no other column settles that, so no value is ever stated for it. It is named in one case only: figures with a single
    reading prove that its own column is written in more than one way."""
    signs, parts = {}, {}
    for f in column:
        if len(f.reads) == 1 and not f.arabic:
            signs.setdefault(f.sign, f)
            parts.setdefault(f.groups, f)
    signs.pop("", None)
    parts.pop("", None)
    both = next(((parts[s], signs[s]) for s in parts if s in signs), None)
    why = both or next((tuple(x.values())[:2] for x in (parts, signs) if len(x) > 1), None)
    if not why:
        return [], None
    open_ = []
    for f in column:
        if len(f.reads) == 2 and not f.arabic:
            s = "," if "," in f.text else "."
            if s not in parts or s in signs:                      # 1,350,000 in the column shows what the comma of 1,250 is
                open_.append(f)
    return open_, why


def _n(v) -> str:
    return f"{v:.15g}"


def _cells(cells, cap: int = CELLS) -> str:
    from meshpool_harness.xl_cells import cell_list
    return cell_list([f"{letter(c)}{r}" for r, c in cells], cap)


def _as_text(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    """Numbers stored as text in a workbook, and the ones of them that can be read two ways."""
    columns: dict = {}
    for (r, c), v in g.values.items():
        if isinstance(v, str) and (r, c) not in g.forms and _in((r, c), within) and (f := figure(v)):
            columns.setdefault(c, []).append((r, f))
    if not columns:
        return []
    summed: dict = {}
    for cell, f in g.forms.items():
        if (got := _total(f, g.name, book)) and got[0][0] == g.name:
            _, c0, r0, c1, r1 = got[0]
            for c in range(c0, min(c1, max(columns)) + 1):
                for r, _ in columns.get(c, []):
                    if r0 <= r <= r1:
                        summed.setdefault((r, c), set()).add(cell)
    numbers: dict = {}
    for (r, c), v in g.values.items():
        if is_number(v) and not (float(v).is_integer() and 1900 <= v <= 2100):
            numbers.setdefault(c, []).append(r)
    said: list = []
    open_: list = []
    totals: set = set()
    for c, col in sorted(columns.items()):
        amounts = bool(numbers.get(c)) or any(f.strong for _, f in col)
        head = next(iter(_heads(g, min(r for r, _ in col), c)), "")
        code = _is_code(head, [v for (_, k), v in g.values.items() if k == c and isinstance(v, str)]) if amounts else False
        two, why = _open([f for _, f in col])
        asked = {id(f) for f in two}
        keep = []
        for r, f in col:
            if f.plain and 1900 <= f.reads[0] <= 2100 and not is_number(g.values.get((r - 1, c))):
                continue                                          # the year over a column
            if (r, c) in summed or f.strong or id(f) in asked or (amounts and not code and len(f.reads) == 1 and (numbers.get(c) or not f.plain)):
                keep.append((r, f))
        if not keep:
            continue
        if two:
            open_.append(_open_line(_cells([(r, c) for r, f in keep if id(f) in asked]), two, why))
        for r, _ in keep:
            totals |= summed.get((r, c), set())
        if len(keep) > 4:
            like = next((f for _, f in keep if len(f.reads) == 1), None)
            said.append(_cells([(r, c) for r, _ in keep]) + (f" (like \"{like.text}\" = {_n(like.reads[0])})" if like else ""))
        else:
            said += [f"{letter(c)}{r} \"{f.text}\"" + (f" = {_n(f.reads[0])}" if len(f.reads) == 1 else "") for r, f in keep]
    if not said:
        return open_
    more = f" and {len(said) - CELLS} more" if len(said) > CELLS else ""
    leave = f", which leaves them out of the total{'s' if len(totals) > 1 else ''} in {_cells(totals)}" if totals else ""
    return [f"{NOTE}numbers stored as text{leave}: " + "; ".join(said[:CELLS]) + more + "]", *open_]


def _open_line(where: str, open_: list[Figure], why: tuple[Figure, Figure]) -> str:
    f, more = open_[0], len({x.text for x in open_}) - 1
    return (f"{NOTE}\"{f.text}\" in {where} can be read as {_n(f.reads[0])} or as {_n(f.reads[1])}: figures there are written in more than one way, "
            f"like \"{why[0].text}\" and \"{why[1].text}\"" + (f". The same goes for {more:,} more there" if more else "") + "]")


def _no_dates(heads: list[str]) -> bool:
    """Headings, the nearest first, over something that only looks like a date: a score of 3-1-20, a size of 10/12/25."""
    head = heads[0] if heads else ""
    return bool(_NO_DATE.search(head) or _CODE.search(head) or _LISTED.fullmatch(head)) and not any(map(_BY_DAY.search, heads))


def _heads(g: Grid, r: int, c: int) -> list[str]:
    """The texts right above a cell, the nearest first: its heading, on one line or more. A line with nothing else in it is the
    title of the sheet, and no heading once there is one."""
    out: list = []
    for k in range(r - 1, max(0, r - 60), -1):
        v = g.values.get((k, c))
        if isinstance(v, str) and not figure(v) and not _DATE.fullmatch(v):
            if out and len(g.row(k)) < 2:
                break
            out.append(v)
        elif out:
            break
    return out


def _dates(columns: dict[str, list[str]], real: dict | None = None) -> list[str]:
    """columns: {name: its texts}. Day or month first: said when both are in one column. A column where every day is up to the 12th gets
    no note: a heading, a title, a month beside it or the run of the dates can say the order, and nothing here can prove that none does."""
    kinds, out = {}, []
    for name, texts in columns.items():
        got = [(int(m[1]), int(m[3]), t) for t in texts if (m := _DATE.fullmatch(t))]
        got = [x for x in got if 0 < x[0] <= 31 and 0 < x[1] <= 31 and min(x[:2]) <= 12]
        if got:
            kinds[name] = (next((t for a, b, t in got if a > 12), ""), next((t for a, b, t in got if b > 12), ""),
                           next((t for a, b, t in got if a <= 12 and b <= 12 and a != b), ""), len(got))
    for name, (day, month, open_, n) in kinds.items():
        days = [d for d in (real or {}).get(name, [])]
        if day and month:
            out.append(f"{NOTE}{name} has dates with the day first (\"{day.strip()}\") and with the month first (\"{month.strip()}\")"
                       + (f", so \"{open_.strip()}\" can be either" if open_ else "") + "]")
        elif day and not open_ and len(days) > 1 and n > 1 and all(d.day <= 12 for d in days):
            out.append(f"{NOTE}{name} has some dates as text, all with a day after the 12th, like \"{day.strip()}\", and real dates only up to the "
                       "12th: the real ones may have had their day and month swapped when the file was opened]")
    return out


# ------------------------------------------------------------------------------------------------ headings and units
_BIG = r"(?:['\u2019]?000['\u2019]?s?|thousands?|millions?|billions?|lakhs?|lacs?|crores?)"
_UNIT = [re.compile(x) for x in (
    rf"(?<![\w\d]){_CUR}\s*(?:(?i:{_BIG}|mn|mln|mm|bn|cr|k|m|b))(?![\w&'])",
    rf"(?i:\b(?:in|figures|amounts|values)\s+(?:in\s+)?(?:{_CUR}\s*)?{_BIG}(?:\s+(?:of\s+)?(?:{_CUR}(?!\w)|[a-z]+ (?:pounds|dollars|riyals|dirhams|dinars|rupees)|pounds|dollars|euros|riyals|dirhams|dinars|rupees))?)",
    rf"(?<![\d.,]\s)(?<![\w.,])(?i:{_BIG})\s+(?:(?i:of)\s+)?{_CUR}(?!\w)", r"(?<![\w.,])['\u2019]000['\u2019]?s?(?!\w)", r"\((?:000s?|000['\u2019]s)\)",
    rf"(?i:\b(?:figures|amounts|values|expressed|stated|reported|presented)\s+(?:are\s+)?in\s+){_CUR}(?!\w)", r"(?<!\w)(?:k|K|M|Md)€", r"(?i:\ben\s+(?:milliers|millions|milliards)(?:\s+(?:de\s+|d['\u2019]\s*)\w+)?)",
    r"ب(?:ال)?(?:ألف|الف|آلاف|مليون|ملايين|مليار)(?:\s+(?:جنيه|ريال|درهم|دولار|دينار|يورو)(?:\s+(?:مصري|سعودي|إماراتي|أمريكي|كويتي))?)?",
    r"(?<!\d\s)(?<!\d)(?<![\u0621-\u064a])(?:ألف|الف|مليون|مليار)\s+(?:جنيه|ريال|درهم|دولار|دينار|يورو)")]


def unit_in(text: str) -> str:
    got = [m[0].strip(" ()") for rx in _UNIT if (m := rx.search(text))]
    return max(got, key=len) if got else ""


def _units(g: Grid) -> list[tuple[str, int, int]]:
    """The units stated in title rows (rows of words above the figures), with their cells."""
    out: list = []
    for r in range(1, min(g.last, 15) + 1):
        row = g.row(r)
        if any(is_number(v) and not _label(v) for _, v in row):
            break
        for k, (c, v) in enumerate(row):
            if isinstance(v, str) and len(v) <= 200 and (r, c) not in g.forms and (u := unit_in(v)) and u not in [x for x, *_ in out]:
                if len(row) == 1 or ((k == 0 or len(row) <= 3) and len(u) >= len(v.strip(" ()[]:")) - 1):       # a title, or the unit alone
                    out.append((u, r, c))
    return out


def _label(v) -> bool:
    return isinstance(v, (str, _dt.date)) or (is_number(v) and float(v).is_integer() and 1900 <= v <= 2100)


def _headings(g: Grid, m: Marks) -> tuple[list[str], int]:
    """(the line that reads headings on several lines down each column, the last row of them)."""
    inside = {}
    for box in m.merges:
        if (box[2] - box[0] + 1) * (box[3] - box[1] + 1) <= 2000:
            for r in range(box[1], box[3] + 1):
                for c in range(box[0], box[2] + 1):
                    inside[(r, c)] = box

    def at(r, c):
        box = inside.get((r, c))
        return g.values.get((box[1], box[0]) if box else (r, c))

    def spread(r) -> bool:
        """A heading over several columns, with a heading for each of them below."""
        row = g.row(r)
        if len(row) < 2 or not all(_label(v) for _, v in row):
            return False
        return any(b[2] > b[0] and b[1] == b[3] == r and (r, b[0]) in g.values and not (b[0] == left and 2 * (b[2] - b[0] + 1) >= wide - left + 1)
                   and sum(_label(g.values.get((r + 1, c))) for c in range(b[0], b[2] + 1)) > 1 for b in m.merges)
    left, wide = min((c for _, c in g.values), default=1), max((c for _, c in g.values), default=1)
    first = next((r for r in range(1, min(g.last, 40) + 1) if spread(r)), 0)
    if not first:
        return [], 0
    last = first
    while spread(last) and last < first + 4:
        last += 1
    out = []
    for c in range(1, wide + 1):
        parts: list = []
        for r in range(first, last + 1):
            v = at(r, c)
            v = f"{v:%Y-%m-%d}" if isinstance(v, _dt.date) else "" if v is None else " ".join(str(v).split())
            if v and v not in parts:
                parts.append(v)
        if len(parts) > 1:
            out.append(f"{letter(c)} = {' / '.join(parts)}")
    more = f"; and {len(out) - 60} more columns" if len(out) > 60 else ""
    return ([f"{NOTE}headings on {last - first + 1} lines (rows {first} to {last}), read down: " + "; ".join(out[:60]) + more + "]"] if out else []), last


def _merged_down(g: Grid, m: Marks, after: int) -> list[str]:
    """A name merged over several rows stands in the first of them only."""
    got = []
    for c0, r0, c1, r1 in sorted(m.merges, key=lambda b: (b[1], b[0])):
        v = g.values.get((r0, c0))
        if r1 > r0 > after and v is not None and any(c > c1 for r in range(r0 + 1, min(r1, g.last) + 1) for c, _ in g.row(r)):
            got.append(f"{letter(c0)}{r0}:{letter(c1)}{r1} \"{' '.join(str(v).split())[:40]}\"")
    more = f" and {len(got) - CELLS} more" if len(got) > CELLS else ""
    return [f"{NOTE}merged cells, whose value counts for every row they cover: " + ", ".join(got[:CELLS]) + more + "]"] if got else []


_SCALED = re.compile(r"[0#?](,+)(?![0#?,])")


def _scaled(g: Grid) -> list[str]:
    """Cells shown in thousands or millions by their number format, while the file holds the whole number."""
    from meshpool_harness.ui.previews import _number
    groups: dict = {}
    for cell, fmt in g.formats.items():
        bare = re.sub(r'"[^"]*"|\\.|\[[^\]]*\]|[_*].', "", fmt.split(";")[0])
        if (m := _SCALED.search(bare)) and g.values[cell]:
            groups.setdefault(len(m[1]), []).append(cell)
    out = []
    for k, cells in sorted(groups.items()):
        cell = max(cells, key=lambda x: abs(g.values[x]))
        out.append(f"{NOTE}Excel shows {_cells(cells)} divided by {1000 ** k:,}: {_number(g.values[cell], g.formats[cell])} on the screen is "
                   f"{_n(g.values[cell])} here]")
    return out


# ------------------------------------------------------------------------------------------------ the lines of a sheet
def _quote(name: str) -> str:
    return name if re.fullmatch(r"\w+", name) else f"'{name}'"


def hidden_line(m: Marks, g: Grid | None = None) -> str:
    """What of the sheet a person does not see in Excel."""
    parts = []
    if m.cols:
        head = {c: next((v for r in range(1, min(g.last, 15) + 1) if isinstance(v := g.values.get((r, c)), str)), "") for c in m.cols} if g else {}
        names = [f"{letter(c)} ({' '.join(head[c].split())[:30]})" if head.get(c) else letter(c) for c in sorted(m.cols)]
        parts.append(f"hidden column {names[0]}" if len(names) == 1 else "hidden " + _named(m.cols, letter, "column") if len(names) > 6 else
                     "hidden columns " + _and(names))
    for why, by in (("", ""), ("filter", " (a filter is on)"), ("group", " (in closed groups)")):
        if rows := [r for r, k in m.rows.items() if k == why]:
            parts.append("hidden " + _named(rows) + by)
    return f"{NOTE}not seen in Excel: " + "; ".join(parts) + "]" if parts else ""


def row_end(m: Marks, r: int) -> str:
    return f" [hidden row{_WHY[m.rows[r]]}]" if r in m.rows else ""


def empty_line(table: list[list]) -> list[str]:
    """The empty rows of a table, which are not shown: without a word every row under one seemed to stand higher up than it does. Nothing when
    all empty ones come before or after the filled rows."""
    filled = [r for r, row in enumerate(table, start=1) if any(str(v).strip() for v in row)]
    if not filled or filled[-1] - filled[0] + 1 == len(filled):
        return []
    gone = set(range(1, filled[-1])).difference(filled)
    return [f"{NOTE}{_named(gone)} {'are' if len(gone) > 1 else 'is'} empty and not shown]"]


def lines(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    """The notes of one sheet. within: (first column, first row, last column, last row) of the part that was asked for."""
    m = book.marks(g.name)
    units = _units(g)
    out = []
    if units:
        out.append(f"{NOTE}unit in the title: " + ", ".join(f"{u} ({letter(c)}{r})" for u, r, c in units[:4]) + "]")
    seen, shown, parts = g, m, m
    if within:
        c0, r0, c1, r1 = within
        seen = Grid(g.name, g.last)
        seen.values, seen.forms, seen.formats = ({k: v for k, v in d.items() if _in(k, within)} for d in (g.values, g.forms, g.formats))
        shown = Marks()
        shown.rows = {r: k for r, k in m.rows.items() if r0 <= r <= r1}
        shown.cols = {c: k for c, k in m.cols.items() if c0 <= c <= c1}
        parts = Marks()
        parts.merges = [b for b in m.merges if b[0] <= c1 and b[2] >= c0 and b[1] <= r1 and b[3] >= r0]
    if line := hidden_line(shown, g):
        out.append(line)
    heads, last = _headings(g, m)
    out += _over_hidden(g, book, within) + heads + _merged_down(g, parts, last) + _as_text(g, book, within) + _scaled(seen)
    texts: dict = {}
    real: dict = {}
    no_dates: dict = {}
    for (r, c), v in sorted(seen.values.items()):
        if isinstance(v, str) and c not in no_dates and _DATE.fullmatch(v):
            no_dates[c] = _no_dates(_heads(g, r, c))
        if isinstance(v, str) and len(v) < 30 and (r, c) not in g.forms and not no_dates.get(c):
            texts.setdefault(f"column {letter(c)}", []).append(v)
        elif isinstance(v, _dt.date):
            real.setdefault(f"column {letter(c)}", []).append(v)
    out += _dates(texts, real)
    for at, where, when in book.pivots.get(g.name, []):
        box = _box(at)
        if within and box and not (box[0] <= within[2] and box[2] >= within[0] and box[1] <= within[3] and box[3] >= within[1]):
            continue
        out.append(f"{NOTE}{at} is a pivot table" + (f" made from {where}" if where else "") + f": its figures are from the last time it was refreshed{_day(when)}]")
    linked: dict = {}
    for cell, f in seen.forms.items():
        for n in set(re.findall(r"\[(\d+)\][^\[\]]*!", f)):
            linked.setdefault(int(n), []).append(cell)
    if linked:
        said = [f"{_cells(cells, 4)} from {book.links.get(n) or 'another file'}" for n, cells in sorted(linked.items())]
        out.append(f"{NOTE}figures taken from other workbooks, which are not in this file: " + "; ".join(said[:CELLS])
                   + (f" and {len(said) - CELLS} more" if len(said) > CELLS else "") + ". They are as they were when this one was last saved]")
    return out


def _day(serial) -> str:
    try:
        return f", {_dt.datetime(1899, 12, 30) + _dt.timedelta(days=float(serial)):%d %B %Y}"
    except (TypeError, ValueError, OverflowError):
        return ""


def never_calculated(n: int) -> str:
    return (f"{NOTE}{n:,} formula{'s were' if n > 1 else ' was'} never calculated, so the file holds no result for {'them' if n > 1 else 'it'} and only the "
            "formula stands here. recalc_and_read works out the values without changing the file]")


MACROS = NOTE + "this workbook has macros. They were not run, and what they do is not shown here]"


# ------------------------------------------------------------------------------------------------ a CSV file
_OPEN = re.compile(r"\d{1,3}[.,]\d{3}")               # what can be read two ways


_AFTER = re.compile(r"\d[\d.,' \u00a0\u202f]*[-\u2212]")                # "12.500,00-", as SAP writes a credit


def table_lines(rows: list[list[str]]) -> list[str]:
    """The notes of a table that is all text: how it writes decimals, figures and dates that can be read two ways."""
    if not rows:
        return []
    top = next((row for row in rows if len([v for v in row if v.strip()]) > 1), rows[0])      # below a title line
    heads = {c: v for c, v in enumerate(top) if not figure(v)}
    numbered: set = set()
    columns: dict = {}
    dates: dict = {}
    for k, row in enumerate(rows):
        for c, v in enumerate(row):
            if v[:1].isdigit() and len(v) <= 25 and ("/" in v or "-" in v):
                if _DATE.fullmatch(v):
                    dates.setdefault(c, []).append(v)
            if k < 3000 and v and (f := figure(v)):
                columns.setdefault(c, []).append(f)
            elif k < 3000 and v[:1].isdigit() and _is_code("", (v,)):
                numbered.add(c)
    codes = {c for c in columns if c in numbered or _is_code(heads.get(c, ""))}

    def name(c) -> str:
        said = " ".join(top[c].split()) if c < len(top) else ""
        return f"column {letter(c + 1)}" + (f" ({said[:30]})" if said and not figure(said) else "")

    out = []
    comma: dict = {}
    for c, col in sorted(columns.items()):                        # each column by itself: 1.1 and 14.30 in another one are an item and a time
        if c not in codes and (f := next((f for f in col if f.sign == "," and (f.groups or re.search(r",\d\d", f.text))), None)):
            point = next((x for x in col if x.sign == "."), None)
            comma.setdefault(bool(point), []).append((name(c), f, point))
    for two, got in sorted(comma.items()):
        where, f, point = got[0]
        out.append(f"{NOTE}{where} writes decimals {'in two ways' if two else 'with a comma'}: \"{f.text}\" is {_n(f.reads[0])}"
                   + (f" and \"{point.text}\" is {_n(point.reads[0])}" if two else "")
                   + (f". So {'do' if len(got) > 2 else 'does'} {_and([n for n, *_ in got[1:9]])}" if len(got) > 1 else "") + "]")
    if after := next((f for c, col in columns.items() if c not in codes and len(col) > 1 for f in col if _AFTER.fullmatch(f.text)), None):
        out.append(f"{NOTE}a minus after a figure makes it negative: \"{after.text}\" is {_n(after.reads[0])}]")
    if arabic := next((f for col in columns.values() for f in sorted(col, key=lambda x: x.plain) if f.arabic), None):
        out.append(f"{NOTE}figures in Arabic digits: \"{arabic.text}\" is {_n(arabic.reads[0])}]")
    for c, col in sorted(columns.items()):
        if len(out) >= CELLS or not any(len(f.reads) == 2 for f in col) or c in codes:
            continue
        if len(rows) > 3000:                                      # what settles it can stand further down
            texts = {row[c] for row in rows[3000:] if c < len(row)}
            open_ = [t for t in texts if _OPEN.fullmatch(t)][:2000]
            col += [f for t in open_ + [t for t in texts if ("," in t or "." in t) and not _OPEN.fullmatch(t)][:2000] if (f := figure(t))]
        left, why = _open(col)
        if left:
            out.append(_open_line(name(c), left, why))
    return out + _dates({name(c): v for c, v in dates.items() if not _no_dates([heads.get(c, "")])})
