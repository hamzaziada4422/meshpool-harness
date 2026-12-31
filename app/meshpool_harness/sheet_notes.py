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
        if wb is not None:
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


# ------------------------------------------------------------------------------------------------ totals over hidden cells
_CALL = re.compile(r"(?<![\w.])(SUM|AVERAGE|SUBTOTAL|AGGREGATE|SUMPRODUCT)\s*\(", re.I)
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


def _place(arg: str, here: str, book: Book) -> list[tuple[str, int, int, int, int]]:
    """The ranges an argument names, [(sheet, first column, first row, last column, last row)]; [] for anything else."""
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

    def __init__(self, name: str, last: int = 0):
        self.name, self.last = name, last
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


def _sums(f: str, here: str, book: Book):
    """(word, ranges, hidden rows left out: "", "filter" or "all", the rest of the formula) for each sum in a formula."""
    if _CHAIN.fullmatch(f):
        yield "total", [p for x in _REF.finditer(f) if (f[:x.start()].rstrip()[-1:] or "+") != "-" for p in _place(x[0], here, book)], "", ""
        return
    for m in _CALL.finditer(f):
        args, end = _args(f, m.end())
        fn, word, skip = m[1].upper(), "total", ""
        if fn in ("SUBTOTAL", "AGGREGATE"):
            code = args.pop(0) if args else ""
            if not code.isdigit() or int(code) % 100 not in (1, 9):
                continue
            word = "average" if int(code) % 100 == 1 else word
            skip = "all" if int(code) > 100 else "filter"
            if fn == "AGGREGATE":
                skip = "all" if args and args.pop(0) in ("1", "3", "5", "7") else "filter"
        elif fn == "AVERAGE":
            word = "average"
        yield word, [(*p, fn) for a in args for p in _place(a, here, book)], skip, f[:m.start()] + "0" + f[end:]


def _in(at: tuple[int, int], within: tuple | None) -> bool:
    return within is None or (within[1] <= at[0] <= within[3] and within[0] <= at[1] <= within[2])


def _over_hidden(g: Grid, book: Book, within: tuple | None = None) -> list[str]:
    here = book.marks(g.name)
    found: dict = {}
    amounts: dict = {}

    def note(cell, word, sheet, hit) -> None:
        rows = {r for r, c, _ in hit if r in book.marks(sheet).rows}
        cols = {c for r, c, _ in hit if r not in rows}
        key = (word, sheet, tuple(sorted(rows)), tuple(sorted(cols)))
        found.setdefault(key, []).append(cell)
        amounts[key] = None if any(v is None for *_, v in hit) else sum(v for *_, v in hit)

    for (r, c), f in g.forms.items():
        if here.hides(r, c) or not _in((r, c), within):
            continue
        for word, places, skip, rest in _sums(f, g.name, book):
            for sheet, c0, r0, c1, r1, *fn in places:
                if sheet in book.hidden and g.name not in book.hidden:
                    found.setdefault((word, sheet, None, None), []).append((r, c))
                    continue
                m = book.marks(sheet)
                if not m.numbers:
                    continue
                hit = [x for x in m.inside(c0, r0, c1, r1, skip == "filter", skip == "all") if sheet != g.name or x[:2] != (r, c)]
                if fn == ["SUMPRODUCT"]:                          # a hidden column of weights or keys is what it is there for
                    hit = [x for x in hit if x[0] in m.rows]
                if not hit or (rest and any(_touches(rest, g.name, sheet, x, book) for x in hit)):
                    continue                                      # =SUM(B2:B5)-B4 takes the hidden cell out again
                if _own_group(g, m, sheet, hit, (c0, r0, c1, r1)):
                    continue
                note((r, c), word, sheet, hit)
    for cell, hit in _typed_totals(g, here):
        if _in(cell, within):
            note(cell, "total", g.name, hit)
    out = []
    for (word, sheet, rows, cols), cells in list(found.items())[:CELLS]:
        at = _cells(cells)
        many = len(set(cells)) > 1
        where = "" if sheet == g.name else f" of the sheet {sheet}"
        if rows is None:
            what = f"cells of the hidden sheet {sheet}"
        else:
            what = "hidden " + _and([x for x in (rows and _named(rows), cols and _named(cols, letter, "column")) if x]) + where
        n = None if rows is None or many or word != "total" else amounts[(word, sheet, rows, cols)]
        out.append(f"{NOTE}the {word}{'s' if many else ''} in {at} include{'' if many else 's'} {what}"
                   + (f", which add{'' if len(rows) + len(cols) > 1 else 's'} {n:.15g}" if n else "") + "]")
    return out


def _touches(rest: str, here: str, sheet: str, cell, book: Book) -> bool:
    """The rest of the formula takes this cell away again."""
    return any(s == sheet and c0 <= cell[1] <= c1 and r0 <= cell[0] <= r1 for x in _REF.finditer(rest)
               if re.search(r"(?i)-\s*(?:SUM\s*)?\(*\s*$", rest[:x.start()]) for s, c0, r0, c1, r1 in _place(x[0], here, book))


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
_CODE = re.compile(r"(?i)\b(?:codes?|ids?|no|nos|num|number|ref|reference|account|acct|a/c|phone|mobile|tel|fax|zip|post\w*|sku|serial|iban|vat|version|section|"
                   r"clause|year)\b|رقم|كود|هاتف|موبايل|سنة|حساب|№|#")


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


def _two_ways(s: str, column: list[Figure], every: list[Figure], sep: str) -> tuple[int | None, Figure | None]:
    """How "1,200" (s: its sign) is meant in this column: 0 for 1200, 1 for 1.2, None when that stays open, with the neighbour
    that shows the other use. sep: the separator of a CSV file, "" for a workbook. A comma with nothing against it parts
    thousands; a point parts decimals where the file is written in English."""
    if s == "." and sep in (",", "|") and not any(x.groups == "." for x in every):
        return 1, None
    if s == "." and any(x.sign == "." for x in every) and not any(x.sign == "," or x.groups == "." for x in every):
        return 1, None                                            # 2.375 beside 5.01%: a point is the decimal point all over
    for near in (column, every):
        signs = [x for x in near if x.sign]
        same = [x for x in signs if x.sign == s]
        parts = any(x.groups == s for x in near)
        if same:                                                  # 0,350 beside 1,200: three decimals everywhere
            return (1, None) if not parts and all(x.places == 3 for x in same) else (None, same[0])
        if parts or signs:
            return 0, None
    if s == ",":
        return (None if sep == ";" else 0), None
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
            for _, places, _, _ in _sums(f, g.name, book):
                for sheet, c0, r0, c1, r1, *fn in places:
                    if sheet == g.name and fn and fn != ["SUMPRODUCT"]:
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
    every = [f for col in columns.values() for _, f in col]
    totals: set = set()
    for c, col in sorted(columns.items()):
        top = next((v for r in range(1, min(c_r for c_r, _ in col)) if isinstance(v := g.values.get((r, c)), str)), "")
        code = bool(_CODE.search(top))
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
    for (r, c), v in seen.values.items():
        if isinstance(v, str) and len(v) < 30 and (r, c) not in g.forms:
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


def table_lines(rows: list[list[str]], sep: str) -> list[str]:
    """The notes of a table that is all text: how it writes decimals, figures and dates that can be read two ways."""
    if not rows:
        return []
    top = rows[0]
    columns: dict = {}
    dates: dict = {}
    for k, row in enumerate(rows):
        for c, v in enumerate(row):
            if v[:1].isdigit() and len(v) <= 25 and ("/" in v or "-" in v):
                if _DATE.fullmatch(v):
                    dates.setdefault(c, []).append(v)
            elif k < 3000 and v and (f := figure(v)):
                columns.setdefault(c, []).append(f)

    def name(c) -> str:
        said = " ".join(top[c].split()) if c < len(top) else ""
        return f"column {letter(c + 1)}" + (f" ({said[:30]})" if said and not figure(said) else "")

    def telling(col) -> list[Figure]:
        return [f for f in col if f.sign or f.groups or len(f.reads) == 2]
    every = [f for col in columns.values() for f in telling(col)]
    out = []
    comma, point = (next((f for f in every if f.sign == s), None) for s in ",.")
    if comma and not point:
        out.append(f"{NOTE}this file writes decimals with a comma: \"{comma.text}\" is {_n(comma.reads[0])}]")
    elif comma:
        out.append(f"{NOTE}this file writes decimals in two ways: \"{comma.text}\" is {_n(comma.reads[0])} and \"{point.text}\" is {_n(point.reads[0])}]")
    if arabic := next((f for col in columns.values() for f in sorted(col, key=lambda x: x.plain) if f.arabic), None):
        out.append(f"{NOTE}figures in Arabic digits: \"{arabic.text}\" is {_n(arabic.reads[0])}]")
    for c, col in sorted(columns.items()):
        if len(out) >= CELLS or not any(len(f.reads) == 2 for f in col) or _CODE.search(top[c] if c < len(top) else ""):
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
    return out + _dates({name(c): v for c, v in dates.items()})
