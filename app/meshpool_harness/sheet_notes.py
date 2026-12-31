"""What a sheet doesn't show in its cells, said in one short line each: rows, columns and sheets that are hidden, a total
that takes them in, headings on two lines, the unit in the title, numbers stored as text, values that can be read two
ways, formulas never calculated, figures from other workbooks, pivot tables, macros.

A row hidden in Excel was read as an ordinary line, and its 999 as an ordinary cost. The sheet's own XML is read once as
plain bytes for this (openpyxl's quick reader gives neither hidden rows nor merged cells), and rows nobody hid cost no time:
a ledger of 120,000 rows must stay quick. Each line starts with NOTE, and an ordinary sheet gets none."""
from __future__ import annotations

import bisect
import datetime as _dt
import math
import posixpath
import re
import zipfile
from collections import Counter
from xml.etree import ElementTree

NOTE = "[Note: "
CELLS = 12                                          # cells, ranges or columns named in one line
LONG = 20_000                                       # rows of another sheet that is read for the keys of a SUMIF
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
        self.defined, self._cells = {}, {}                        # {(sheet or "", name): what it stands for}
        self.work, self.told_work = WORK, False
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

    def in_hidden_rows(self, name: str, forms: bool = False) -> dict | None:
        """{(row, column): value} of the hidden rows of another sheet, or their formulas; None when it can't be looked at, or is too
        long to."""
        key = (name, forms)
        if key not in self._cells:
            rows, wb, got = self.marks(name).rows, self._forms if forms else self._wb, None
            ws = wb[name] if wb is not None and name in wb.sheetnames else None
            if rows and hasattr(ws, "iter_rows") and max(rows) <= LONG:
                got = {}
                for r, row in enumerate(ws.iter_rows(max_row=max(rows), values_only=True), start=1):
                    if r in rows:
                        got.update({(r, c): getattr(v, "text", v) if forms else v for c, v in enumerate(row, start=1) if v is not None})
            self._cells[key] = got
        return self._cells[key]


# ------------------------------------------------------------------------------------------------ totals over hidden cells
_NAME = re.compile(r"(?<![\w.!'\"\]$:])([^\W\d][\w.]*)(?![\w.(!:\[$])")
_SHEET = r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*(?::[^\W\d][\w.]*)?))!"
_REF = re.compile(rf"(?:{_SHEET})?(\$?[A-Z]{{1,3}}\$?\d+(?::\$?[A-Z]{{1,3}}\$?\d+)?|\$?[A-Z]{{1,3}}:\$?[A-Z]{{1,3}}|\$?\d+:\$?\d+)")
_TABLE = re.compile(r"([^\W\d]\w*)\[(?:\[#(?:Data|All)\],)?\[?([^\[\]#@]+)\]?\]")
_FUNC = re.compile(r"([A-Z]+)\s*\(", re.I)
_SUMMING = re.compile(r"(?i)(?<![\w.])(?:SUM|SUMIFS?|AVERAGE|AVERAGEIFS?|SUBTOTAL|AGGREGATE)\s*\(")
_CONST = re.compile(r"\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")
_NESTED = re.compile(r"(?i)(?<![\w.])(?:SUBTOTAL|AGGREGATE)\s*\(")
WORK = 600_000                                      # steps for the totals of a whole workbook: about a second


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


class Part:
    """One piece of a sum: a range (sheet, first column, first row, last column, last row) that is added `by` times. fn: the function
    it stands in ("" for a cell by itself); skip: the hidden rows left out ("", "filter" or "all"); nested: a SUBTOTAL in the range is
    left out; only: [(range of keys, criterion)] of a SUMIF."""

    __slots__ = ("place", "by", "fn", "skip", "nested", "only")

    def __init__(self, place, by, fn="", skip="", nested=False, only=()):
        self.place, self.by, self.fn, self.skip, self.nested, self.only = place, by, fn, skip, nested, only


class NotASum(Exception):
    pass


def _cut(f: str, signs: str) -> list[tuple[str, str]]:
    """[(the sign before it, piece)]: a formula cut at the signs that stand in no bracket and no quotes."""
    out, depth, quote, start, sign = [], 0, "", 0, ""
    for i, ch in enumerate(f):
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch in "({[":
            depth += 1
        elif ch in ")}]":
            depth -= 1
        elif not depth and ch in signs and (before := f[start:i].rstrip()) and before[-1] not in "+-*/^" and not (
                ch in "+-" and re.search(r"(?<![A-Za-z$])\d[eE]$", f[max(0, i - 3):i])):
            out.append((sign, f[start:i].strip()))
            start, sign = i + 1, ch
    return [*out, (sign, f[start:].strip())]


def _parts(f: str, here: str, book: Book, by: float = 1.0, inside: bool = False) -> list[Part]:
    """What a formula adds up, when it is a sum and nothing else: ranges, cells and numbers with a plus or a minus, rounded or in
    thousands. NotASum for all the rest: a share, a rate, a weight, a branch or a function that isn't known here is no total, and
    then nothing is said. inside: within SUM( ), where a whole range may stand."""
    out: list = []
    for sign, piece in _cut(f, "+-"):
        k = -by if sign == "-" else by
        while piece[:1] in ("+", "-"):
            k, piece = -k if piece[0] == "-" else k, piece[1:].lstrip()
        if _CONST.fullmatch(piece):
            continue
        if len(factors := _cut(piece, "*/")) > 1:                 # SUM(...)/1000 is that sum in thousands; any other factor is none
            left = [(s, x) for s, x in factors if not _CONST.fullmatch(x.lstrip("+-"))]
            if len(left) != 1 or left[0][0] == "/":
                raise NotASum
            for s, x in factors:
                if (s, x) != left[0]:
                    k = k / float(x) if s == "/" and float(x) else k * float(x)
            piece = left[0][1]
            if not any(math.isclose(abs(k / by), 1000 ** n) for n in range(-3, 4)):
                raise NotASum
        if piece[:1] == "(" and _args(piece, 1)[1] == len(piece):
            out += _parts(piece[1:-1], here, book, k, inside)
        elif (m := _FUNC.match(piece)) and _args(piece, m.end())[1] == len(piece):
            out += _call(m[1].upper(), _args(piece, m.end())[0], here, book, k)
        else:
            places = _place(piece, here, book)
            if not places or (not inside and any(p[1:3] != p[3:5] for p in places)):
                raise NotASum
            out += [Part(p, k, "SUM" if inside else "") for p in places]
    return out


def _call(fn: str, args: list[str], here: str, book: Book, by: float) -> list[Part]:
    if fn in ("ROUND", "ROUNDUP", "ROUNDDOWN", "IFERROR", "IFNA") and len(args) == 2 and re.fullmatch(r'-?\d+(?:\.\d+)?|""', args[1]):
        return _parts(args[0], here, book, by)
    if fn == "SUM":
        return [p for x in args if x for p in _parts(x, here, book, by, True)]
    skip, nested, only = "", False, []
    if fn in ("SUBTOTAL", "AGGREGATE"):
        n = 1 if fn == "SUBTOTAL" else 2
        if len(args) <= n or not all(re.fullmatch(r"\d{1,3}", x) for x in args[:n]) or int(args[0]) % 100 not in (1, 9):
            raise NotASum
        how = int(args[1]) if n == 2 else 0
        skip = "all" if how in (1, 3, 5, 7) or int(args[0]) > 100 else "filter"
        nested, fn = how < 4, "AVERAGE" if int(args[0]) % 100 == 1 else "SUM"
        args = args[n:]
    elif fn in ("SUMIF", "AVERAGEIF", "SUMIFS", "AVERAGEIFS"):
        if fn.endswith("IF"):
            args = [args[2] if len(args) > 2 and args[2] else args[0], *args[:2]] if len(args) > 1 else []
        only = [(_place(a, here, book), b) for a, b in zip(args[1::2], args[2::2])]
        args = args[:1]
        if not only or any(len(p) != 1 or p[0][1] != p[0][3] for p, _ in only):
            raise NotASum
        only = [(p[0], b) for p, b in only]
    elif fn != "AVERAGE":
        raise NotASum
    out = [Part(p, by, "AVERAGE" if fn.startswith("AVERAGE") else "SUM", skip, nested, only) for a in args for p in _place(a, here, book)]
    if not out or not all(_place(a, here, book) for a in args):
        raise NotASum
    return out


def _criterion(text: str, g: Grid):
    """What a criterion of SUMIF asks for, as a value; None when it can't be told from the sheet."""
    out = []
    for part in re.findall(r'"(?:[^"]|"")*"|[^&"]+', text):
        part = part.strip()
        if part[:1] == '"':
            out.append(part[1:-1].replace('""', '"'))
        elif box := _box(part):
            if (box[1], box[0]) not in g.values:
                return None
            out.append(g.values[(box[1], box[0])])
        elif part:
            try:
                out.append(float(part))
            except ValueError:
                return None
    return out[0] if len(out) == 1 else "".join(_n(x) if is_number(x) else str(x) for x in out) if out else None


def _meets(v, want) -> bool | None:
    """Whether SUMIF counts a row whose key is v; None when that can't be told."""
    if isinstance(v, _dt.date) or isinstance(want, _dt.date):
        return v == want if type(v) is type(want) else None
    sign, text = re.match(r"(<>|<=|>=|=|<|>)?(.*)", str(want), re.S).groups() if isinstance(want, str) else ("", _n(want) if is_number(want) else str(want))
    try:
        n = float(text)
    except ValueError:
        n = None
    if sign in ("<", ">", "<=", ">="):
        if n is None or not is_number(v):
            return False if n is not None else None
        return {"<": v < n, ">": v > n, "<=": v <= n, ">=": v >= n}[sign]
    if n is not None:
        try:
            same = v is not None and abs(float(v) - n) < 1e-9
        except (TypeError, ValueError):
            same = False
    else:
        rx = "".join(re.escape(x[1]) if len(x) == 2 else ".*" if x == "*" else "." if x == "?" else re.escape(x) for x in re.findall(r"~[*?~]|.", text, re.S))
        same = isinstance(v, str) and bool(re.fullmatch(rx, v, re.I | re.S)) if text else v in (None, "")
    return not same if sign == "<>" else same


def _summed(f: str, here: str, book: Book) -> list[tuple[str, int, int, int, int]]:
    """The ranges a formula adds up somewhere in it, for the figures stored as text that such a sum leaves out."""
    return [p for m in re.finditer(r"(?i)(?<![\w.])(?:SUM|AVERAGE|SUBTOTAL|AGGREGATE)\s*\(", f) for a in _args(f, m.end())[0] for p in _place(a, here, book)]


def _in(at: tuple[int, int], within: tuple | None) -> bool:
    return within is None or (within[1] <= at[0] <= within[3] and within[0] <= at[1] <= within[2])


class TooMuch(Exception):
    pass


class Totals:
    """The totals of one sheet that take in what is hidden. Only a formula that is a sum is looked at, and for each hidden cell it
    is counted how often the sum adds it and takes it away: that is all, nothing is worked out again."""

    def __init__(self, g: Grid, book: Book):
        self.g, self.book, self.known = g, book, {}

    def _spend(self, n: int) -> None:
        self.book.work -= n
        if self.book.work < 0:
            raise TooMuch

    def parts(self, at: tuple[int, int]) -> list[Part] | None:
        """The parts of a formula of this sheet; None for one that is no sum."""
        if at not in self.known:
            f = self.g.forms[at]
            self._spend(3 + len(f) // 8)
            try:
                got = _parts(f[1:], self.g.name, self.book)
                if any(p.fn == "AVERAGE" for p in got) and (len({id(p.only) for p in got}) > 1 or got[0].by != 1 or any(p.fn != "AVERAGE" for p in got)
                                                            or len(_cut(f[1:], "+-")) > 1):
                    got = None
            except (NotASum, OverflowError, RecursionError):
                got = None
            self.known[at] = got
        return self.known[at]

    def _form(self, sheet: str, r: int, c: int) -> str:
        if sheet == self.g.name:
            return self.g.forms.get((r, c), "")
        return str((self.book.in_hidden_rows(sheet, True) or {}).get((r, c), ""))

    def _hit(self, part: Part, at: tuple[int, int]) -> list[tuple[int, int, object]]:
        """The hidden cells a part counts."""
        sheet, c0, r0, c1, r1 = part.place
        m = self.book.marks(sheet)
        if not m.numbers:
            return []
        hit = [x for x in m.inside(c0, r0, c1, r1, part.skip == "filter", part.skip == "all") if sheet != self.g.name or x[:2] != at]
        self._spend(1 + len(hit) * (1 + 3 * len(part.only)))
        if hit and _own_group(self.g, m, sheet, hit, part.place[1:]):
            return []
        if part.nested and hit:
            inner = [(x, self._form(sheet, *x[:2])) for x in hit]
            if any(_NESTED.search(f) and not re.match(r"=\s*(?:SUBTOTAL|AGGREGATE)\(", f, re.I) for _, f in inner):
                raise NotASum
            hit = [x for x, f in inner if not _NESTED.search(f)]
        return [x for x in hit if x[0] in m.rows and self._meets(part, x[0])] if part.only else hit

    def _meets(self, part: Part, r: int) -> bool:
        """Whether a hidden row meets the criteria of a SUMIF. What can't be told is no."""
        for (sheet, c0, r0, _, _), text in part.only:
            at, want = (r0 + r - part.place[2], c0), _criterion(text, self.g)
            cells = self.g.values if sheet == self.g.name else self.book.in_hidden_rows(sheet) if at[0] in self.book.marks(sheet).rows else None
            if want is None or cells is None or (sheet == self.g.name and at in self.g.forms and at not in cells) or not _meets(cells.get(at), want):
                return False
        return True

    def _running(self, at: tuple[int, int], parts: list[Part]) -> bool:
        """A balance that is carried on, a change since the line before, or a figure that runs along with its list: no total."""
        (r, c), forms = at, self.g.forms
        here = [p.place[1:] for p in parts if p.place[0] == self.g.name]
        if any(r0 == r == r1 for _, r0, _, r1 in here) and any(not r0 <= r <= r1 for _, r0, _, r1 in here):
            return True                                           # =D8+B9-C9, =B9-B8
        for dr, dc, runs in ((1, 0, any((r0 < r == r1) or (c0, r0, c1, r1) == (c, r - 1, c, r - 1) for c0, r0, c1, r1 in here)),
                             (0, 1, any((c0 < c == c1) or (c0, r0, c1, r1) == (c - 1, r, c - 1, r) for c0, r0, c1, r1 in here))):
            if runs and any(_moved(forms[at], k * dr, k * dc) == forms.get((r + k * dr, c + k * dc)) for k in (-1, 1)):
                return True                                       # =SUM(B$2:B9) copied down beside its list, =SUM($B3:E3) along it
        return False

    def _again(self, parts: list[Part], cells: set, depth: int = 0) -> dict:
        """{hidden cell: how often it is counted} through the shown cells of this sheet that a formula takes in. NotASum where one of
        them does something else with it."""
        out: dict = {}
        for p in parts:
            sheet, c0, r0, c1, r1 = p.place
            size = (r1 - r0 + 1) * (c1 - c0 + 1)
            if sheet != self.g.name or size > 2000:
                continue
            self._spend(size // 4)
            for at in ((r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)):
                f = self.g.forms.get(at)
                if not f or self.book.marks(sheet).hides(*at) or (p.nested and _NESTED.search(f)):
                    continue
                inner = self.parts(at) if depth < 3 else None
                if inner is None:
                    if self._names(f, cells):
                        raise NotASum
                    continue
                for q in inner:
                    for r, c, _ in self._hit(q, at):
                        out[(q.place[0], r, c)] = out.get((q.place[0], r, c), 0) + q.by * p.by
                for k, n in self._again(inner, cells, depth + 1).items():
                    out[k] = out.get(k, 0) + n * p.by
        return out

    def _names(self, f: str, cells: set) -> bool:
        places = [p for m in _REF.finditer(f) for p in _place(m[0], self.g.name, self.book)]
        return any(s == sheet and c0 <= c <= c1 and r0 <= r <= r1 for sheet, c0, r0, c1, r1 in places for s, r, c in cells)

    def _stale(self, at: tuple[int, int], parts: list[Part], value) -> bool:
        """Whether the result in the file is plainly not that of the formula (a file some program changed and never worked out)."""
        g, total = self.g, 0.0
        if not is_number(value) or not g.whole or any(p.fn == "AVERAGE" or p.skip or p.only or p.place[0] != g.name for p in parts) or re.search(
                r"(?i)IFERROR|IFNA|(?<![\w.$])\d+(?:\.\d+)?(?![\w:(])", re.sub(r"(?i),\s*-?\d+\s*\)", ")", g.forms[at])):
            return False
        for p in parts:
            _, c0, r0, c1, r1 = p.place
            if (r1 - r0 + 1) * (c1 - c0 + 1) > 2000:
                return False
            for cell in ((r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)):
                v = g.values.get(cell)
                if v is None and cell in g.forms:
                    return False
                total += p.by * v if is_number(v) else 0
        return abs(total - value) > max(1, 0.01 * abs(value))

    def look(self, at: tuple[int, int]) -> list[tuple[str, str, tuple | None, tuple | None, float | None]]:
        """[(word, sheet, hidden rows, hidden columns, the amount)] of one formula; rows None for a hidden sheet."""
        g, book, value = self.g, self.book, self.g.values.get(at)
        if ("-" in g.forms[at] and is_number(value) and abs(value) < 1e-6) or not (value is None or is_number(value)):
            return []                                             # a check row that comes to nothing
        parts = self.parts(at)
        if not parts:
            return []
        out, by_sheet = [], {}
        word = "average" if parts[0].fn == "AVERAGE" else "total"
        if g.name not in book.hidden and value != 0:
            for p in parts:
                if p.place[0] in book.hidden:
                    by_sheet[p.place] = by_sheet.get(p.place, 0) + p.by
            for sheet in sorted({place[0] for place, n in by_sheet.items() if n}):
                out.append((word if len(parts) > 1 or parts[0].fn else "figure", sheet, None, None, None))
        if len(parts) < 2 and not parts[0].fn:
            return out
        hits: dict = {}
        times: dict = {}
        for p in parts:
            if p.place[0] in book.hidden and g.name not in book.hidden:
                continue
            for r, c, v in self._hit(p, at):
                hits[(p.place[0], r, c)] = v
                times[(p.place[0], r, c)] = times.get((p.place[0], r, c), 0) + p.by
        if not hits or self._running(at, parts) or self._stale(at, parts, value):
            return out
        for cell, n in self._again(parts, set(hits)).items():
            if cell in times:
                times[cell] += n
        hits = {k: v for k, v in hits.items() if abs(times[k]) > 1e-12}
        for sheet in sorted({s for s, *_ in hits}):
            rows = book.marks(sheet).rows
            mine = {k: v for k, v in hits.items() if k[0] == sheet}
            amount = None if word == "average" or any(v is None for v in mine.values()) else sum(times[k] * v for k, v in mine.items())
            out.append((word, sheet, tuple(sorted({r for _, r, _ in mine if r in rows})), tuple(sorted({c for _, r, c in mine if r not in rows})), amount))
        return out


_CELL = re.compile(r"(?<![\w.'!$])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\w(])")


def _moved(f: str, dr: int, dc: int) -> str:
    """The formula as it is when it is copied so many rows down and columns to the right."""
    def to(m) -> str:
        c, r = _index(m[2]) + (0 if m[1] else dc), int(m[4]) + (0 if m[3] else dr)
        return f"{m[1]}{letter(c) if c > 0 else '#'}{m[3]}{r}"
    return _CELL.sub(to, f)


def _over_hidden(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    here = book.marks(g.name)
    found: dict = {}
    amounts: dict = {}
    look, all_ = Totals(g, book), True
    cells = [at for at in g.forms if not here.hides(*at) and _in(at, within)] if book.hides_something() else []
    crowded = Counter(c for _, c in cells)                        # the total under a list comes before a column that is all formulas
    try:
        for at in sorted(cells, key=lambda x: (not _SUMMING.search(g.forms[x]), crowded[x[1]] > 200, x) if len(cells) > 2000 else x):
            try:
                got = look.look(at)
            except NotASum:
                continue
            for word, sheet, rows, cols, amount in got:
                found.setdefault((word, sheet, rows, cols), []).append(at)
                amounts[(word, sheet, rows, cols)] = amount
    except TooMuch:
        all_ = book.told_work
        book.told_work = True
    for cell, hit in _typed_totals(g, here):
        if _in(cell, within):
            key = ("total", g.name, tuple(sorted({r for r, c, _ in hit if r in here.rows})), tuple(sorted({c for r, c, _ in hit if r not in here.rows})))
            found.setdefault(key, []).append(cell)
            amounts[key] = sum(v for *_, v in hit)
    out = []
    for (word, sheet, rows, cols), at in sorted(found.items(), key=lambda x: min(x[1]))[:CELLS]:
        many = len(set(at)) > 1
        where = "" if sheet == g.name else f" of the sheet {sheet}"
        if word == "figure":
            out.append(f"{NOTE}the figure{'s' if many else ''} in {_cells(at)} come{'' if many else 's'} from the hidden sheet {sheet}]")
            continue
        if rows is None:
            what = f"cells of the hidden sheet {sheet}"
        else:
            what = "hidden " + _and([x for x in (rows and _named(rows), cols and _named(cols, letter, "column")) if x]) + where
        n = None if rows is None or many or word != "total" else amounts[(word, sheet, rows, cols)]
        out.append(f"{NOTE}the {word}{'s' if many else ''} in {_cells(at)} include{'' if many else 's'} {what}"
                   + (_adds(n, len(rows) + len(cols) > 1) if n else "") + "]")
    if not all_:
        out.append(f"{NOTE}this workbook has more formulas than are looked at one by one, so other totals can hold hidden rows, columns or sheets too]")
    return out


def _adds(n: float, many: bool) -> str:
    return f", which {'add' if many else 'adds'} {n:.12g}" if n > 0 else f", which {'take' if many else 'takes'} {-n:.12g} away"


def _own_group(g: Grid, m: Marks, sheet: str, hit, box) -> bool:
    """A subtotal whose lines are all folded away in a closed group: that is how an outline works."""
    if any((m.rows.get(r) or m.cols.get(c)) != "group" for r, c, _ in hit):
        return False
    c0, r0, c1, r1 = box
    if sheet != g.name or r1 > g.last or (r1 - r0 + 1) * (c1 - c0 + 1) > 100_000:
        return False
    return not any(is_number(g.values.get((r, c))) and not m.hides(r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1))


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
# headings whose figures have decimals, often three: places on the map, rates of a bond, and the currencies with 1,000 parts
_MAP = re.compile(r"(?i)\b(?:lat|latitude|lon|lng|long|longitude)\b|خط (?:ال)?(?:عرض|طول)")
_THREE = re.compile(r"(?i)\b(?:coupon|yield|ytm|beta|fx|(?:exchange|interest|swap) rate|KWD|BHD|OMR|JOD|TND|IQD|LYD)\b")
_RATE = re.compile(r"(?i)\b(?:rates?|spot|mid|bid|ask|close|kurs|taux|cours)\b")
_PERCENT = re.compile(r"(?i)[%٪]|\b(?:per ?cent|percentage|pct)\b|نسبة")
_PAIR = re.compile(r"\s*(?!([A-Z]{3})[/ -]?\1)" + r"(?:EGP|USD|EUR|GBP|SAR|AED|QAR|KWD|BHD|OMR|JOD|MAD|TND|INR|PKR|CHF|JPY|CNY|TRY|CAD|AUD|NZD|SGD|ZAR|NGN|KES|BRL|SEK|NOK|DKK|PLN)[/ -]?" * 2 + r"\s*")
_BY_DAY = re.compile(r"(?i)date|\bday\b|\bdue\b|\bpaid\b|issued|period|تاريخ|يوم")
_NO_DATE = re.compile(r"(?i)\b(?:scores?|results?|records?|ratios?|sizes?|dimensions?|scale|parts?|fractions?|grades?|mix|odds|w[-/]d[-/]l|w[-/]l[-/]d)\b|نتيجة|مقاس")


class Figure:
    """A number written as text. reads: its value, or the two it can be; sign: the decimal sign it proves; groups: the sign it
    proves to part thousands; hint: the decimal sign its heading speaks for; plain: only digits; strong: nothing but a number is written so."""

    __slots__ = ("text", "reads", "sign", "groups", "plain", "strong", "arabic", "hint")

    def __init__(self, text, reads, sign="", groups="", plain=False, strong=False, arabic=False):
        self.text, self.reads, self.sign, self.groups = text, reads, sign, groups
        self.plain, self.strong, self.arabic, self.hint = plain, strong, arabic, ""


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


def _by_heading(head: str, column: list[Figure], beside=(), labels=()) -> None:
    """Under "KWD", "coupon" or "%" a figure like 1.250 has decimals as a rule. That is a hint and no proof: it keeps the figure from
    being called open, no value is stated for it, and what the file itself shows goes first. Only a place on the map can't be read
    another way: there is no latitude 30044. beside: the texts in the same lines; GBPUSD makes a rate one of exchange. labels: what
    stands in front of each figure; "Total %" beside 100.000 makes the column one of shares."""
    if _RATE.search(head) and any(isinstance(x, str) and _PAIR.fullmatch(x) for x in beside):
        head += " fx"
    where = _MAP.search(head)
    share = _PERCENT.search(head) or any(len(f.reads) == 2 and f.reads[1] == 100 and _PERCENT.search(x) for f, x in zip(column, labels))
    if not where and not share and (not _THREE.search(head) or re.search(rf"(?i){_BIG}", head)):
        return
    for f in column:
        s = "," if "," in f.text or "\u060c" in f.text else "."
        if len(f.reads) == 2 and (where or share or s == "."):
            if where and abs(f.reads[0]) > 180 and not any(x.groups == s for x in column):
                f.reads, f.sign = f.reads[1:], s
            else:
                f.hint = s


def _two_ways(s: str, every: list[Figure], sep: str) -> tuple[int | None, Figure | None]:
    """How "1,200" (s: its sign) is meant in this file: 0 for 1200, 1 for 1.2, None when that stays open, with a neighbour that shows
    the other use, and -1 when nobody would ask, but nothing proves it either: then no value is stated. Only figures that can be read
    in one way prove something, all of them together: 12.5 and 1,200,000 show how both signs are used, 1 250 000 shows that a comma
    does not part the thousands. sep: the separator of a CSV file, "" for a workbook."""
    other = "." if s == "," else ","
    signs, parts = {x.sign for x in every if x.sign}, {x.groups for x in every if x.groups}
    thousands, decimal = s in parts or other in signs, s in signs or other in parts
    if thousands and not decimal and parts <= {s}:
        return 0, None
    if decimal and not thousands and len(parts) < 2:
        return 1, None
    if signs or parts:
        return None, next((x for x in every if x.sign == s), None)
    if s == "." and sep in (",", "|"):
        return -1, None                                           # a comma parts the columns there
    hints = {x.hint for x in every if x.hint}
    if len(hints) == 1 and (s == "," or s in hints):
        return -1, None
    if s == "," and sep != ";" and not any(len(x.reads) == 2 and "." in x.text for x in every):
        return -1, None
    return None, None


def _settle(column: list[Figure], every: list[Figure], sep: str = "") -> tuple[list[Figure], Figure | None]:
    """The figures of a column that stay open, and the neighbour that keeps them so. Where the file proves the reading they get it."""
    ways: dict = {}
    left = []
    for f in column:
        if len(f.reads) == 2:
            s = "," if "," in f.text or "\u060c" in f.text else "."
            if s not in ways:
                ways[s] = _two_ways(s, every, sep)
            way = ways[s][0]
            if way is None:
                left.append(f)
            elif way >= 0:
                f.reads = f.reads[way:][:1]
    return left, next((w for _, w in ways.values() if w), None)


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
        for sheet, c0, r0, c1, r1 in _summed(f, g.name, book):
            for c in range(c0, min(c1, max(columns)) + 1) if sheet == g.name else ():
                for r, _ in columns.get(c, []):
                    if r0 <= r <= r1:
                        summed.setdefault((r, c), set()).add(cell)
    numbers: dict = {}
    for (r, c), v in g.values.items():
        if is_number(v) and not (float(v).is_integer() and 1900 <= v <= 2100):
            numbers.setdefault(c, []).append(r)
    said: list = []
    open_: list = []
    over = {c: _heads(g, min(r for r, _ in col), c) for c, col in columns.items()}
    tops = {c: heads[0] if heads else "" for c, heads in over.items()}
    texts: dict = {}
    for (_, c), v in g.values.items():
        if c in columns and isinstance(v, str):
            texts.setdefault(c, []).append(v)
    codes = {c for c in columns if _is_code(tops[c], texts[c])}
    for c, col in columns.items():
        _by_heading(" ".join(over[c]), [f for _, f in col], [v for r, _ in col[:50] for _, v in g.row(r)] if _RATE.search(tops[c]) else (),
                    [str(next((v for k, v in g.row(r) if k < c), "")) for r, _ in col])
    every = [f for c, col in columns.items() if c not in codes for _, f in col]
    totals: set = set()
    for c, col in sorted(columns.items()):
        top, code = tops[c], c in codes
        strong = any(f.strong for _, f in col) or (top and sum(len(f.reads) == 2 for _, f in col) > 1)      # "Sales" over 1.200 and 1.350
        keep = []
        for r, f in col:
            if f.plain and 1900 <= f.reads[0] <= 2100 and not is_number(g.values.get((r - 1, c))):
                continue                                          # the year over a column
            if (r, c) in summed or f.strong or (not code and (numbers.get(c) if f.plain else strong or numbers.get(c))):
                keep.append((r, f))
        if not keep:
            continue
        left, why = _settle([f for _, f in keep], every)
        left_ids = {id(f) for f in left}
        two = {r for r, f in keep if id(f) in left_ids}
        if two:
            open_ += _open_line([((r, c), f) for r, f in keep if r in two], why)
        for r, _ in keep:
            totals |= summed.get((r, c), set())
        sure = [(r, f) for r, f in keep if r not in two]
        if len(keep) > 4:
            like = next((f for _, f in sure if len(f.reads) == 1), None)
            said.append(_cells([(r, c) for r, _ in keep]) + (f" (like \"{like.text}\" = {_n(like.reads[0])})" if like else ""))
        else:
            said += [f"{letter(c)}{r} \"{f.text}\"" + (f" = {_n(f.reads[0])}" if len(f.reads) == 1 else "") for r, f in keep]
    if not said:
        return []
    more = f" and {len(said) - CELLS} more" if len(said) > CELLS else ""
    leave = f", which leaves them out of the total{'s' if len(totals) > 1 else ''} in {_cells(totals)}" if totals else ""
    return [f"{NOTE}numbers stored as text{leave}: " + "; ".join(said[:CELLS]) + more + "]", *open_]


def _open_line(cells: list, why: Figure | None) -> list[str]:
    f = cells[0][1]
    where = _cells([at for at, _ in cells]) if cells[0][0] else "this file"
    reason = f"another figure there has {'a comma' if why.sign == ',' else 'a point'} for its decimals, \"{why.text}\"" if why else "nothing there settles it"
    return [f"{NOTE}\"{f.text}\" in {where} can be read as {_n(f.reads[0])} or as {_n(f.reads[1])}: {reason}"
            + (f". The same goes for {len(cells) - 1} more there" if len(cells) > 1 else "") + "]"]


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
    """columns: {name: its texts}. Day or month first: said when nothing in the file settles it, or when both are in one column."""
    kinds, out = {}, []
    for name, texts in columns.items():
        got = [(int(m[1]), int(m[3]), t) for t in texts if (m := _DATE.fullmatch(t))]
        got = [x for x in got if 0 < x[0] <= 31 and 0 < x[1] <= 31 and min(x[:2]) <= 12]
        if got:
            kinds[name] = (next((t for a, b, t in got if a > 12), ""), next((t for a, b, t in got if b > 12), ""),
                           next((t for a, b, t in got if a <= 12 and b <= 12 and a != b), ""), len(got))
    settled = any(bool(a) != bool(b) for a, b, *_ in kinds.values())
    for name, (day, month, open_, n) in kinds.items():
        days = [d for d in (real or {}).get(name, [])]
        if day and month:
            out.append(f"{NOTE}{name} has dates with the day first (\"{day.strip()}\") and with the month first (\"{month.strip()}\")"
                       + (f", so \"{open_.strip()}\" can be either" if open_ else "") + "]")
        elif day and not open_ and len(days) > 1 and n > 1 and all(d.day <= 12 for d in days):
            out.append(f"{NOTE}{name} has some dates as text, all with a day after the 12th, like \"{day.strip()}\", and real dates only up to the "
                       "12th: the real ones may have had their day and month swapped when the file was opened]")
        elif open_ and not day and not month and not settled:
            out.append(f"{NOTE}dates in {name}, like \"{open_.strip()}\", can have the day or the month first: nothing in the file settles it]")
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


def table_lines(rows: list[list[str]], sep: str) -> list[str]:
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
    for c, col in columns.items():
        _by_heading(heads.get(c, ""), col, [v for row in rows[:50] for v in row])

    def name(c) -> str:
        said = " ".join(top[c].split()) if c < len(top) else ""
        return f"column {letter(c + 1)}" + (f" ({said[:30]})" if said and not figure(said) else "")

    def telling(col) -> list[Figure]:
        return [f for f in col if f.sign or f.groups or len(f.reads) == 2]
    every = [f for c, col in columns.items() if c not in codes for f in telling(col)]
    out = []
    comma, point = (next((f for f in every if f.sign == s), None) for s in ",.")
    if comma and not point:
        out.append(f"{NOTE}this file writes decimals with a comma: \"{comma.text}\" is {_n(comma.reads[0])}]")
    elif comma:
        out.append(f"{NOTE}this file writes decimals in two ways: \"{comma.text}\" is {_n(comma.reads[0])} and \"{point.text}\" is {_n(point.reads[0])}]")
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
        left, why = _settle(telling(col), every + telling(col), sep)
        if left:
            line = _open_line([(None, left[0])], why)[0].replace("in this file", f"in {name(c)}", 1)
            n = len({f.text for f in left}) - 1
            out.append(line[:-1] + (f". The same goes for {n:,} more there" if n else "") + "]")
    return out + _dates({name(c): v for c, v in dates.items() if not _no_dates([heads.get(c, "")])})
