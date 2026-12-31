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

from meshpool_harness.xl_eval import Calc, Unsupported, XlError, _Rng

NOTE = "[Note: "
CELLS = 12                                          # cells, ranges or columns named in one line
LONG = 20_000                                       # rows of a sheet that is read whole to work out a total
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

    def cells(self, name: str, forms: bool = False) -> dict | None:
        """{(row, column): value} of a sheet, or its formulas; None for one that is not there or longer than LONG rows."""
        key = (name, forms)
        if key not in self._cells:
            wb, got = self._forms if forms else self._wb, None
            ws = wb[name] if wb is not None and name in wb.sheetnames else None
            if hasattr(ws, "iter_rows"):
                got = {}
                for r, row in enumerate(ws.iter_rows(max_row=LONG + 1, values_only=True), start=1):
                    if r > LONG:
                        got = None
                        break
                    for c, v in enumerate(row, start=1):
                        v = getattr(v, "text", v) if forms else v
                        if v is not None and (not forms or (isinstance(v, str) and v.startswith("="))):
                            got[(r, c)] = v
            self._cells[key] = got
        return self._cells[key]


# ------------------------------------------------------------------------------------------------ totals over hidden cells
_CALL = re.compile(r"(?<![\w.])(SUM|AVERAGE|SUBTOTAL|AGGREGATE|SUMPRODUCT|SUMIFS?|AVERAGEIFS?)\s*\(", re.I)
_NAME = re.compile(r"(?<![\w.!'\"\]$:])([^\W\d][\w.]*)(?![\w.(!:\[$])")
_SHEET = r"(?:'((?:[^']|'')+)'|([^\W\d][\w.]*(?::[^\W\d][\w.]*)?))!"
_REF = re.compile(rf"(?:{_SHEET})?(\$?[A-Z]{{1,3}}\$?\d+(?::\$?[A-Z]{{1,3}}\$?\d+)?|\$?[A-Z]{{1,3}}:\$?[A-Z]{{1,3}}|\$?\d+:\$?\d+)")
_TABLE = re.compile(r"([^\W\d]\w*)\[(?:\[#(?:Data|All)\],)?\[?([^\[\]#@]+)\]?\]")
_CHAIN = re.compile(r"=\s*\+?\s*\$?[A-Z]{1,3}\$?\d+(?:\s*[+-]\s*\$?[A-Z]{1,3}\$?\d+)+")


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


_THROUGH = ("", "ROUND", "ROUNDUP", "ROUNDDOWN", "IFERROR", "IFNA", "ABS", "N", "SUM")


def _signs(f: str) -> list[tuple[int, bool]]:
    """For each character of a formula: (1 where its value is added, -1 where it is taken away, 0 where it is only compared; whether
    nothing but rounding and the like stands around it)."""
    out = [(1, True)] * len(f)
    stack = [[1, 1, 0, False, True]]                              # sign of the bracket, sign now, start of the part, compared, open to the outside
    quote = ""

    def shut(end: int) -> None:
        if stack[-1][3]:
            out[stack[-1][2]:end] = [(0, False)] * (end - stack[-1][2])
        stack[-1][3] = False
    for i, ch in enumerate(f):
        top = stack[-1]
        out[i] = (top[1], top[4])
        if quote:
            quote = "" if ch == quote else quote
        elif ch in "\"'":
            quote = ch
        elif ch == "(":
            fn = re.search(r"[\w.]*$", f[max(0, i - 40):i])[0].upper()
            stack.append([top[1], top[1], i + 1, False, top[4] and fn in _THROUGH])
        elif ch == ")" and len(stack) > 1:
            shut(i)
            stack.pop()
        elif ch in ",;":
            shut(i)
            top[1], top[2] = top[0], i + 1
        elif ch in "+-" and not re.search(r"\d[eE]$", f[max(0, i - 2):i]):
            before = f[max(0, i - 40):i].rstrip()[-1:]
            if before and before not in "(,;=+-*/^<>&":
                top[1] = top[0]
            if ch == "-":
                top[1] = -top[1]
        elif ch in "<>" or (ch == "=" and i):
            top[3] = True
    while stack:
        shut(len(f))
        stack.pop()
    return out


class Sum:
    """One sum in a formula. places: its ranges, each with the function it stands in; skip: the hidden rows it leaves out ("",
    "filter" or "all"); only: whether a row must meet a criterion to count."""

    __slots__ = ("word", "places", "skip", "only")

    def __init__(self, word, places, skip="", only=False):
        self.word, self.places, self.skip, self.only = word, places, skip, only


def _sums(f: str, here: str, book: Book) -> tuple[list[Sum], str]:
    """(the sums of a formula, the formula with a blank in the place of each)"""
    out, rest = [], f
    if _CHAIN.fullmatch(f):
        return [Sum("total", [(*p, "") for x in _REF.finditer(f) for p in _place(x[0], here, book)])], f
    for m in _CALL.finditer(f):
        args, end = _args(f, m.end())
        fn, word, skip, only = m[1].upper(), "total", "", False
        rest = rest[:m.start()] + " " * (end - m.start()) + rest[end:]
        if fn in ("SUBTOTAL", "AGGREGATE"):
            code = args.pop(0) if args else ""
            if not code.isdigit() or int(code) % 100 not in (1, 9):
                continue
            word = "average" if int(code) % 100 == 1 else word
            skip = "all" if int(code) > 100 else "filter"
            if fn == "AGGREGATE":
                skip = "all" if args and args.pop(0) in ("1", "3", "5", "7") else "filter"
        elif fn.startswith("AVERAGE"):
            word = "average"
        if fn.endswith(("IF", "IFS")):
            if len(args) < 2:
                continue
            args, only = [args[2] if len(args) > 2 and args[2] and fn.endswith("IF") else args[0]], True
        if fn == "SUMPRODUCT":                                    # (C2:C4="x")*B2:B4 is one argument with two ranges
            args = [x[0] for a in args for x in (*_TABLE.finditer(a), *_REF.finditer(a), *_NAME.finditer(a))]
        out.append(Sum(word, [(*p, fn) for a in args for p in _place(a, here, book)], skip, only))
    return out, rest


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


_BRANCH = re.compile(r"(?i)(?<![\w.])(?:IFS?|IFERROR|IFNA|CHOOSE|SWITCH|MAX|MIN|MEDIAN|LARGE|SMALL|INDEX|V?LOOKUP|XLOOKUP|MATCH|ABS)\s*\(")
_COMPARED = re.compile(r'"(?:[^"]|"")*"|\'(?:[^\']|\'\')*\'')
_CANT = (Unsupported, XlError, RecursionError, ValueError, TypeError, IndexError, ZeroDivisionError, OverflowError)


class Proof(Calc):
    """Works out a formula with the hidden cells as they are and without them. A total is named only when the first gives what
    the file holds and the second gives something else: what the formula looks like proves nothing (IF, CHOOSE, a weight of 0, a
    sum that is taken away again)."""

    def __init__(self, g: Grid, book: Book):
        self.g, self.book, self.left = g, book, 3_000_000         # cells it may look at for one sheet
        self.memo, self.at, self.depth, self.reach = {}, [], 0, {}
        self.off, self.off_sheet, self.times = {}, "", 0.0
        self.names = {k: v.lstrip("=") for (at, name), v in sorted(book.defined.items(), key=lambda x: x[0][0] == g.name)
                      if at in ("", g.name) for k in [name.upper()]}

    def out(self, f: str, off=(), sheet: str = "", times: float = 0.0):
        """The result with the cells of `off`, or all of a sheet, left out (times 0) or multiplied. None: it can't be worked out; an
        XlError where the cell would show one."""
        self.memo, self.off, self.off_sheet, self.times, self.depth = {}, off, sheet, times, 0

        def ranges(m) -> str:
            got = _place(m[0], self.g.name, self.book)
            return f"'{got[0][0].replace(chr(39), chr(39) * 2)}'!{letter(got[0][1])}{got[0][2]}:{letter(got[0][3])}{got[0][4]}" if len(got) == 1 else m[0]
        try:
            v = self.run(_TABLE.sub(ranges, f[1:]), self.g.name)
        except XlError as e:
            return e
        except _CANT:
            return None
        return float(v) if is_number(v) else v

    def _sheet(self, sheet: str, forms: bool = False) -> dict | None:
        if sheet == self.g.name and self.g.whole:
            return self.g.forms if forms else self.g.values
        return self.book.cells(sheet, forms)

    def _reaches(self, sheet: str, f: str, depth: int = 0) -> bool:
        """Whether a formula takes in hidden cells, by itself or through the cells it names."""
        for m in _REF.finditer(f):
            for p in _place(m[0], sheet, self.book):
                if p[0] == self.off_sheet or self.book.marks(p[0]).inside(*p[1:5]):
                    return True
                if p[1:3] == p[3:5] and depth < 3 and (inner := (self._sheet(p[0], True) or {}).get((p[2], p[1]))) and self._reaches(p[0], inner, depth + 1):
                    return True
        return False

    def _look(self, sheet: str, r: int, c: int):
        self.left -= 1
        cells = self._sheet(sheet)
        if self.left < 0 or cells is None:
            raise Unsupported("size")
        key, v = (sheet, r, c), cells.get((r, c))
        if key in self.off or (self.off_sheet and sheet == self.off_sheet):
            return v * self.times if self.times and is_number(v) else None
        if v is None or self.off or self.off_sheet:
            f = (self._sheet(sheet, True) or {}).get((r, c))
            if f and key not in self.reach:
                self.reach[key] = self._reaches(sheet, f)
            if f and (v is None or self.reach[key]):              # worked out again, without what is left out
                if key not in self.memo:
                    if self.depth > 3:
                        raise Unsupported("depth")
                    self.memo[key], self.depth = None, self.depth + 1
                    try:
                        self.memo[key] = self._sub(f[1:], sheet)
                    except XlError as e:
                        self.memo[key] = e
                    finally:
                        self.depth -= 1
                return self.memo[key]
        return XlError(v) if isinstance(v, str) and v[:1] == "#" and v[-1:] in "!?A" else v

    def _ref_values(self, sh, rng):
        got = _place(rng, sh, self.book)
        if len(got) != 1:
            raise Unsupported(rng)
        sheet, c0, r0, c1, r1 = got[0]
        if r1 - r0 >= LONG or c1 - c0 >= 1000:                    # B:B and 3:5 end where the sheet does
            cells = self._sheet(sheet)
            if cells is None:
                raise Unsupported("size")
            r1, c1 = min(r1, max((r for r, _ in cells), default=r0)), min(c1, max((c for _, c in cells), default=c0))
        out = _Rng([self._look(sheet, r, c) for r in range(r0, r1 + 1) for c in range(c0, c1 + 1)])
        out.shape = (r1 - r0 + 1, c1 - c0 + 1)
        if ":" in rng:
            return out
        if isinstance(out[0], XlError):
            raise out[0]
        return out[0]

    def _call(self, name: str):
        if name not in ("SUBTOTAL", "AGGREGATE"):
            return super()._call(name)
        self._eat("(")
        code, skip, bad = int(self._scalar(self._expr())), "all", False
        if name == "AGGREGATE":
            self._eat(",")
            how = int(self._scalar(self._expr()))
            skip, bad = "all" if how in (1, 3, 5, 7) else "filter", how in (2, 3, 6, 7)
        elif code < 100:
            skip = "filter"
        fn = {1: "AVERAGE", 2: "COUNT", 3: "COUNTA", 4: "MAX", 5: "MIN", 9: "SUM"}.get(code % 100)
        values = _Rng()
        while self._peek()[1] == ",":
            self._eat()
            kind, ref = self._eat()
            places = _place(ref, self.sheet, self.book) if kind in ("ref", "ident") and fn else []
            if not places:
                raise Unsupported(name)
            for sheet, c0, r0, c1, r1 in places:
                rows, forms = self.book.marks(sheet).rows, self._sheet(sheet, True) or {}
                for r in range(r0, min(r1, r0 + LONG) + 1):
                    if r in rows and (skip == "all" or rows[r] == "filter"):
                        continue
                    for c in range(c0, c1 + 1):
                        if not re.match(r"=\s*(?:SUBTOTAL|AGGREGATE)\(", forms.get((r, c), ""), re.I):
                            v = self._look(sheet, r, c)
                            if not (bad and isinstance(v, XlError)):
                                values.append(v)
        self._eat(")")
        return self._func(fn, [values])

    def _func(self, name, a):
        if not re.fullmatch(r"(?:SUM|AVERAGE|COUNT)IFS?", name):
            return super()._func(name, a)
        many, count = name.endswith("S"), name.startswith("COUNT")
        keys = [*zip(a[0 if count else 1::2], a[1 if count else 2::2])] if many else [(a[0], a[1])]
        values = a[0] if count or many or len(a) < 3 else a[2]
        if any(not isinstance(x, _Rng) or len(x) != len(values) for x in [values, *(k for k, _ in keys)]):
            raise Unsupported(name)
        hits = []
        for i, v in enumerate(values):
            met = [_meets(k[i], self._scalar(want)) if self._scalar(want) is not None else None for k, want in keys]
            if None in met and False not in met:
                raise Unsupported(name)
            if all(met):
                hits.append(v)
        if count:
            return float(len(hits))
        return super()._func("SUM" if name.startswith("SUM") else "AVERAGE", [_Rng(hits)])


def _in(at: tuple[int, int], within: tuple | None) -> bool:
    return within is None or (within[1] <= at[0] <= within[3] and within[0] <= at[1] <= within[2])


def _same(a, b) -> bool:
    return abs(a - b) <= max(1e-7, 1e-10 * max(abs(a), abs(b))) if is_number(a) and is_number(b) else a == b


def _plain_sum(f: str, sums: list[Sum], rest: str) -> int:
    """1 or -1 for a formula that is one sum of ranges and nothing else, or a minus before it; 0 for any other."""
    if len(sums) != 1 or sums[0].only or not sums[0].places or not re.fullmatch(r"=\s*[+-]?\s*", rest):
        return 0
    args = _args(f, f.index("(") + 1)[0]
    if sums[0].places[0][5] == "SUMPRODUCT" or not all(_place(x, sums[0].places[0][0], Book()) or not re.search(r"[-+*/^&<>=()]", x) for x in args):
        return 0
    return -1 if "-" in rest else 1


def _added(proof: Proof, f: str, value, hit: list) -> tuple[list, float | None] | None:
    """(the hidden cells that count in a formula, what they add to its result), proven by working it out; None: they don't, or it
    can't be told. The amount is None where there is a result but no amount to name."""
    now = proof.out(f)
    if now is None or (is_number(value) and (not is_number(now) or abs(now - value) > 1e-4 * max(1, abs(value)))):
        return None
    text = isinstance(now, str) and "&" in f
    if not text and not is_number(now):
        return None
    cells = {(s, r, c) for s, r, c, _ in hit}
    less = proof.out(f, cells)
    if less is None or _same(now, less):
        return None
    amount = now - less if is_number(now) and is_number(less) else None      # an average of nothing is an error
    bare = _COMPARED.sub("", f[1:])
    if not text and (_BRANCH.search(bare) or (re.search("[<>=]", bare) and "SUMPRODUCT" not in bare.upper())):
        # the hidden cells may only decide which branch is taken: what they add shows when they are made larger and smaller
        up, down = proof.out(f, cells, times=1.25), proof.out(f, cells, times=0.75)
        if not (is_number(up) and is_number(down)) or _same(up, now) or abs((up - now) - (now - down)) > 1e-6 * max(1, abs(now)):
            return None
        amount = (up - now) * 4
    rows = {(s, r) for s, r, _ in cells}
    if len(rows) <= 40 and len(cells) > 1:
        lines = {(s, r) for s, r in rows if not _same(proof.out(f, {x for x in cells if x[:2] == (s, r)}), now)}
        hit = [x for x in hit if x[:2] in lines] or hit
    return hit, amount


def _over_hidden(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    here = book.marks(g.name)
    found: dict = {}
    amounts: dict = {}
    proof = Proof(g, book)

    def note(cell, word, sheet, hit, amount) -> None:
        rows = {r for r, c, _ in hit if r in book.marks(sheet).rows}
        cols = {c for r, c, _ in hit if r not in rows}
        key = (word, sheet, tuple(sorted(rows)), tuple(sorted(cols)))
        found.setdefault(key, []).append(cell)
        amounts[key] = amount

    for (r, c), f in g.forms.items():
        if here.hides(r, c) or not _in((r, c), within):
            continue
        sums, rest = _sums(f, g.name, book)
        value = g.values.get((r, c))
        if "-" in f and is_number(value) and abs(value) < 1e-6:
            continue                                              # a check row that comes to nothing
        plain = _plain_sum(f, sums, rest)
        if g.name not in book.hidden and book.hidden and (value is None or (is_number(value) and value)):
            for sheet in sorted(_from_hidden(f, rest, g.name, book) | {p[0] for x in sums for p in x.places if p[0] in book.hidden}):
                now, less = proof.out(f), proof.out(f, sheet=sheet)
                if plain or re.fullmatch(r"=\s*\+?\s*", _REF.sub("", f)) or (now is not None and less is not None and not _same(now, less)):
                    found.setdefault(("total" if sums or "+" in f else "figure", sheet, None, None), []).append((r, c))
        hits: dict = {}
        words = set()
        for one in sums:
            for sheet, c0, r0, c1, r1, fn in one.places:
                m = book.marks(sheet)
                if not m.numbers or (sheet in book.hidden and g.name not in book.hidden):
                    continue
                hit = [x for x in m.inside(c0, r0, c1, r1, one.skip == "filter", one.skip == "all") if sheet != g.name or x[:2] != (r, c)]
                if fn == "SUMPRODUCT" or one.only:                # a hidden column of weights or keys is what it is there for
                    hit = [x for x in hit if x[0] in m.rows]
                if hit and not _own_group(g, m, sheet, hit, (c0, r0, c1, r1)):
                    hits.setdefault(sheet, []).extend(hit)
                    words.add(one.word)
        word = "average" if words == {"average"} else "total"
        for sheet, hit in hits.items():
            if plain:
                note((r, c), word, sheet, hit, None if any(v is None for *_, v in hit) else plain * sum(v for *_, v in hit))
            elif got := _added(proof, f, value, [(sheet, *x) for x in hit]):
                note((r, c), word, sheet, [x[1:] for x in got[0]], got[1])
    for cell, hit in _typed_totals(g, here):
        if _in(cell, within):
            note(cell, "total", g.name, hit, sum(v for *_, v in hit))
    out = []
    for (word, sheet, rows, cols), cells in list(found.items())[:CELLS]:
        at = _cells(cells)
        many = len(set(cells)) > 1
        where = "" if sheet == g.name else f" of the sheet {sheet}"
        if word == "figure":
            out.append(f"{NOTE}the figure{'s' if many else ''} in {at} come{'' if many else 's'} from the hidden sheet {sheet}]")
            continue
        if rows is None:
            what = f"cells of the hidden sheet {sheet}"
        else:
            what = "hidden " + _and([x for x in (rows and _named(rows), cols and _named(cols, letter, "column")) if x]) + where
        n = None if rows is None or many or word != "total" else amounts[(word, sheet, rows, cols)]
        out.append(f"{NOTE}the {word}{'s' if many else ''} in {at} include{'' if many else 's'} {what}"
                   + (_adds(n, len(rows) + len(cols) > 1) if n else "") + "]")
    return out


def _adds(n: float, many: bool) -> str:
    return f", which {'add' if many else 'adds'} {n:.12g}" if n > 0 else f", which {'take' if many else 'takes'} {-n:.12g} away"


def _from_hidden(f: str, rest: str, here: str, book: Book) -> set:
    """The hidden sheets a formula takes a figure from as it is, alone or as a part of a sum: =Old!B2, =SUM(B2,B4)+Old!B1. A rate
    or a list that is looked up or multiplied there is no such figure."""
    out, signs = set(), _signs(f)
    for m in _REF.finditer(rest):
        sign, plain = signs[m.start()]
        before, after = rest[:m.start()].rstrip()[-1:], rest[m.end():].lstrip()[:1]
        if sign and plain and ":" not in m[3] and before in ("=", "+", "-", "(") and after in ("", "+", "-", ")", ","):
            out |= {p[0] for p in _place(m[0], here, book) if p[0] in book.hidden}
    return out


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
_PAIR = re.compile(r"\s*(?!([A-Z]{3})[/ -]?\1)" + r"(?:EGP|USD|EUR|GBP|SAR|AED|QAR|KWD|BHD|OMR|JOD|MAD|TND|INR|PKR|CHF|JPY|CNY|TRY|CAD|AUD|NZD|SGD|ZAR|NGN|KES|BRL|SEK|NOK|DKK|PLN)[/ -]?" * 2 + r"\s*")
_BY_DAY = re.compile(r"(?i)date|\bday\b|\bdue\b|\bpaid\b|issued|period|تاريخ|يوم")
_NO_DATE = re.compile(r"(?i)\b(?:scores?|results?|records?|ratios?|sizes?|dimensions?|scale|parts?|fractions?|grades?|mix|odds|w[-/]d[-/]l|w[-/]l[-/]d)\b|نتيجة|مقاس")


class Figure:
    """A number written as text. reads: its value, or the two it can be; sign: the decimal sign it proves; groups: the sign it
    proves to part thousands; plain: only digits; strong: nothing but a number is written so."""

    __slots__ = ("text", "reads", "sign", "groups", "plain", "strong", "places", "arabic")

    def __init__(self, text, reads, sign="", groups="", plain=False, strong=False, places=0, arabic=False):
        self.text, self.reads, self.sign, self.groups = text, reads, sign, groups
        self.plain, self.strong, self.places, self.arabic = plain, strong, places, arabic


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
            return made([n, float(f"{a}.{b}")], strong=s == ",", places=3)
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
    return made([n], sign=d[2], groups="" if whole.isdigit() else "," if g.re is _LAKH else g[1], strong=not whole.isdigit(), places=len(d[3]))


def _is_code(head: str, texts=()) -> bool:
    """A column that numbers its rows: 1.100 is an item there and 4.2.10 a clause, not an amount."""
    return bool(_CODE.search(head) or _LISTED.fullmatch(head) or any(_NUMBERED.fullmatch(t) and not _GROUPS.fullmatch(t.strip()) for t in texts))


def _by_heading(head: str, column: list[Figure], beside=()) -> None:
    """Settles 30.044 under "lat" and 1.250 under "KWD": what is written there has decimals, whatever the rest of the file does.
    beside: the texts in the same lines; GBPUSD makes a rate one of exchange."""
    if _RATE.search(head) and any(isinstance(x, str) and _PAIR.fullmatch(x) for x in beside):
        head += " fx"
    where = _MAP.search(head)
    if not where and (not _THREE.search(head) or re.search(rf"(?i){_BIG}", head)):
        return
    for s in ".," if where else ".":
        if not any(f.groups == s for f in column):
            for f in column:
                if len(f.reads) == 2 and ("," if "," in f.text or "\u060c" in f.text else ".") == s:
                    f.reads, f.sign = f.reads[1:], s


def _two_ways(s: str, column: list[Figure], every: list[Figure], sep: str) -> tuple[int | None, Figure | None]:
    """How "1,200" (s: its sign) is meant in this column: 0 for 1200, 1 for 1.2, None when that stays open, with the neighbour
    that shows the other use. sep: the separator of a CSV file, "" for a workbook. Only a figure with one reading settles
    another: 1,085 beside 1.250 can be a rate beside 1250. A comma with nothing against it, and no such point in the file, parts
    thousands."""
    if s == "." and sep in (",", "|") and not any(x.groups == "." for x in every):
        return 1, None
    if s == "." and any(x.sign == "." for x in every) and not any(x.sign == "," or x.groups == "." for x in every):
        return 1, None                                            # 2.375 beside 5.01%: a point is the decimal point all over
    if s == "." and sep != ";" and not any(x.sign == "," or x.groups == "." for x in every):
        if any(x.groups == "," for x in every) and not any(len(x.reads) == 2 and "," in x.text for x in column):
            return 1, None                                        # a rate of 1.250 beside sales of 1,200,000: commas part the thousands
    for near in (column, every):
        signs = [x for x in near if x.sign]
        same = [x for x in signs if x.sign == s]
        parts = any(x.groups == s for x in near)
        if same:                                                  # 0,350 beside 1,200: three decimals everywhere
            return (1, None) if not parts and all(x.places == 3 for x in same) else (None, same[0])
        if parts or signs:
            return 0, None
    if s == "," and sep != ";" and not any(len(x.reads) == 2 and "." in x.text for x in every):
        return 0, None
    return None, None


def _settle(column: list[Figure], every: list[Figure], sep: str = "") -> tuple[list[Figure], Figure | None]:
    """The figures of a column that stay open, and the neighbour that keeps them so. The others get their one reading."""
    ways: dict = {}
    left = []
    for f in column:
        if len(f.reads) == 2:
            s = "," if "," in f.text or "\u060c" in f.text else "."
            if s not in ways:
                ways[s] = _two_ways(s, column, every, sep)
            if ways[s][0] is None:
                left.append(f)
            else:
                f.reads = f.reads[ways[s][0]:][:1]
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
        if _CALL.search(f):
            for one in _sums(f, g.name, book)[0]:
                for sheet, c0, r0, c1, r1, fn in one.places if not one.only else ():
                    if sheet == g.name and fn and fn != "SUMPRODUCT":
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
    over = {c: _heads(g, min(r for r, _ in col), c) for c, col in columns.items()}
    tops = {c: heads[0] if heads else "" for c, heads in over.items()}
    texts: dict = {}
    for (_, c), v in g.values.items():
        if c in columns and isinstance(v, str):
            texts.setdefault(c, []).append(v)
    codes = {c for c in columns if _is_code(tops[c], texts[c])}
    for c, col in columns.items():
        _by_heading(" ".join(over[c]), [f for _, f in col], [v for r, _ in col[:50] for _, v in g.row(r)] if _RATE.search(tops[c]) else ())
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
            said.append(_cells([(r, c) for r, _ in keep]) + (f" (like \"{sure[0][1].text}\" = {_n(sure[0][1].reads[0])})" if sure else ""))
        else:
            said += [f"{letter(c)}{r} \"{f.text}\"" + ("" if r in two else f" = {_n(f.reads[0])}") for r, f in keep]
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
        left, why = _settle(telling(col), every, sep)
        if left:
            line = _open_line([(None, left[0])], why)[0].replace("in this file", f"in {name(c)}", 1)
            n = len({f.text for f in left}) - 1
            out.append(line[:-1] + (f". The same goes for {n:,} more there" if n else "") + "]")
    return out + _dates({name(c): v for c, v in dates.items() if not _no_dates([heads.get(c, "")])})
