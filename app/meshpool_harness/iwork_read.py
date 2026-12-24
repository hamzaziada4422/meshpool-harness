"""Pages, Keynote and Numbers files as text, with nothing but the standard library and lxml.

Two formats share the three file names. Up to iWork '09 the document is one XML file (index.xml, or index.apxl in
Keynote). Since 2013 it is a set of .iwa files: Snappy blocks holding protobuf objects that point at each other by
number. Both come as a zip, or as a folder that macOS shows as one file.

read(path) gives Markdown: the slides in their order with their notes, the sheets with their tables, the pages' text.
Values are the ones the app stored when it saved. NotReadable says there is nothing here this module can read (a
password, a damaged file, a picture-only document); the caller words what to do about it.
"""
from __future__ import annotations

import io
import re
import struct
import zipfile
from datetime import datetime, timedelta
from decimal import Context, Decimal
from pathlib import Path

from meshpool_harness.said import join, say

EXT = {".pages", ".key", ".numbers"}
LIMIT = 80_000_000               # bytes unpacked from one document, all parts together
ROWS = 300                       # rows shown of one table
_EPOCH = datetime(2001, 1, 1)    # dates are seconds since then


class NotReadable(ValueError):
    pass


# ---------- the package: a zip or a folder ---------------------------------------------------------------------------
class _Package:
    """The parts of a document by name. A 2013 folder keeps its .iwa files in Index.zip, or loose in Index/."""
    def __init__(self, p: Path):
        self.left, self._get, self._zips = LIMIT, {}, []
        if p.is_dir():
            for f in sorted(p.rglob("*")):
                if f.is_file() and not f.is_symlink():
                    self._get[f.relative_to(p).as_posix()] = (f.stat().st_size, f.read_bytes)
        else:
            self._add(zipfile.ZipFile(p), "")
        inner = next((n for n in self._get if n.rsplit("/", 1)[-1] == "Index.zip"), None)
        if inner:
            self._add(zipfile.ZipFile(io.BytesIO(self.read(inner))), "")

    def _add(self, z: zipfile.ZipFile, base: str) -> None:
        self._zips.append(z)
        for i in z.infolist():
            if not i.is_dir():
                self._get[base + i.filename] = (i.file_size, lambda z=z, i=i: z.read(i))

    def names(self) -> list[str]:
        return list(self._get)

    def read(self, name: str) -> bytes:
        size, get = self._get[name]
        self.take(size)
        return get()

    def take(self, n: int) -> None:
        self.left -= n
        if self.left < 0:
            raise NotReadable(say("read.why.big", "it unpacks to far more than a document holds"))

    def close(self) -> None:
        for z in self._zips:
            z.close()


def _clean(s: str) -> str:
    """Stored text as lines: line and page break characters become new lines, placeholders for pictures are dropped."""
    s = re.sub("[\u2028\u2029\x04\x05\x0b\x0c\r]", "\n", s or "")
    s = re.sub("[\x00-\x08\x0e-\x1f\ufffc\ufffd]", "", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


def _heading(name: str) -> str:
    return "### " + (say("read.table", f"Table: {name}", name=name) if name else say("read.table_unnamed", "Table: Table")) + "\n"


def _sheet(name: str) -> str:
    return "## " + say("read.sheet", f"Sheet: {name}", name=name)


def _slide(n: int, body: list[str], notes: list[str], hidden: bool = False) -> str:
    head = say("read.slide_hidden", f"Slide {n} [skipped in the slide show]", n=n) if hidden else say("read.slide", f"Slide {n}", n=n)
    return "## " + head + "\n" + join("\n", body + [say("read.notes", "[notes]") + f" {x}" for x in notes])


def _table(rows: dict[int, dict[int, str]], title: str, part: tuple = (None, False)) -> str:
    """{row: {column: text}} as a Markdown table under its name. Empty rows and columns around the values are left
    out; an empty row between them stays, so the rows keep their order and distance. part: the rows asked for of a long
    table, and whether a person reads this (docread_more.read)."""
    from meshpool_harness.docread import _md_table
    from meshpool_harness.docread_more import _window, part_line
    rows = {r: c for r, c in rows.items() if any(c.values())}
    if not rows:
        return ""
    lo, hi = min(rows), max(rows)
    cols = [c for r in rows.values() for c, v in r.items() if v]
    a, b = min(cols), max(cols)
    n = hi - lo + 1
    first, many = _window(part[0], ROWS) if n > ROWS else (1, ROWS)         # a table that is shown whole is never cut
    shown = range(lo + first - 1, min(hi + 1, lo + first - 1 + many))
    if first > 1 and shown:                                                 # its headings stay above the later rows
        shown = [lo, *shown]
    out = _heading(title) + part_line(first, max(0, min(many, n - first + 1)), n, ROWS, part[1])
    return out + (_md_table([[rows.get(r, {}).get(c, "") for c in range(a, b + 1)] for r in shown]) if shown else "")


def _date(seconds: float) -> str:
    try:
        d = _EPOCH + timedelta(seconds=seconds)
    except (OverflowError, ValueError):
        return ""
    return d.strftime("%Y-%m-%d") if not (d.hour or d.minute or d.second) else d.isoformat(" ", "minutes")


def _num(v) -> str:
    """A stored number as the app shows it: whole numbers as they are, others to 15 digits (0.1 + 0.2 is 0.3)."""
    d = Decimal(v)
    if d == d.to_integral_value() and abs(d) < Decimal(10) ** 30:
        return str(int(d))
    d = Context(prec=15).plus(d)
    return f"{d.normalize():f}" if d.adjusted() > -12 else str(d.normalize())


# ---------- up to iWork '09: XML -------------------------------------------------------------------------------------
_SF = "{http://developer.apple.com/namespaces/sf}"
_SFA = "{http://developer.apple.com/namespaces/sfa}"


def _tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1] if isinstance(e.tag, str) else ""


def _ptext(p) -> str:
    """The text of one paragraph; an object anchored in it (a table, a shape) is read on its own."""
    out = [p.text or ""]
    for c in p:
        t = _tag(c)
        out.append("\n" if t in ("br", "lnbr", "crbr", "pgbr") else "\t" if t == "tab" else
                   "" if t == "attachment" else _ptext(c))
        out.append(c.tail or "")
    return re.sub(r"[ \n]*\n[ \n]*", "\n", "".join(out)) if "\n" in "".join(out) else "".join(out)


def _paras(e) -> str:
    return _clean("\n".join(t for t in (_ptext(p).strip() for p in e.iter(_SF + "p")) if t))


def _cell09(c, ids: dict) -> str:
    t = _tag(c)
    if t in ("f", "r"):                                     # a formula: the result it was saved with
        res = c.find(_SF + "r") if t == "f" else c
        return next((v for v in (_cell09(x, ids) for x in (res if res is not None else [])) if v), "")
    if t == "pm":                                           # a pop-up menu: the choice made
        ref = c.find(_SF + "proxied-cell-ref")
        hit = ids.get(ref.get(_SFA + "IDREF")) if ref is not None else None
        return _cell09(hit, ids) if hit is not None else ""
    if c.get(_SF + "v") is not None:
        try:
            return _num(repr(float(c.get(_SF + "v"))))
        except (ValueError, ArithmeticError):
            return c.get(_SF + "v")
    if c.get(_SF + "cell-date") is not None:
        try:
            return _date(float(c.get(_SF + "cell-date")))
        except ValueError:
            return ""
    ct = c.find(_SF + "ct")
    if ct is not None:
        return _clean(ct.get(_SFA + "s") or _paras(ct))
    return _paras(c)


def _table09(m, ids: dict, part: tuple) -> str:
    """One table. Cells come row by row; ct is the step to a cell's column from the one before it (a signed byte, 1
    when absent), and each grid row says how many cells it holds."""
    grid, data = m.find(_SF + "grid"), next(m.iter(_SF + "datasource"), None)
    if data is None:
        return ""
    counts = [int(r.get(_SF + "nc") or 0) for r in grid.iter(_SF + "grid-row")] if grid is not None else []
    rows: dict = {}
    r, left, col = -1, 0, -1
    for c in data:
        try:
            step = int(c.get(_SF + "ct") or 1) if c.get(_SF + "ct") != "0" else 0
        except ValueError:
            step = 1
        if counts:
            while left == 0 and r + 1 < len(counts):
                r += 1
                left = counts[r]
            left -= 1
            col = 0 if col < 0 else (col + step) % 256
        else:
            step = step - 256 if step > 127 else step
            r, col = (r + 1, max(0, col + step)) if step <= 0 or r < 0 else (r, col + step)
        rows.setdefault(r, {})[col] = _cell09(c, ids).replace("\n", " ")
    return _table(rows, m.get(_SF + "name") or "", part)


def _read09(data: bytes, part: tuple) -> list[str]:
    from lxml import etree
    root = etree.fromstring(data, etree.XMLParser(resolve_entities=False, no_network=True, recover=True))
    if root is None:
        raise NotReadable(say("read.why.no_words", "its text could not be found"))
    ids = {e.get(_SFA + "ID"): e for e in root.iter(_SF + "t") if e.get(_SFA + "ID")}

    def tables(e) -> list[str]:
        return [t for t in (_table09(m, ids, part) for m in e.iter(_SF + "tabular-model")) if t]
    slides = [s for li in root.iter() if _tag(li) == "slide-list" for s in li if _tag(s) == "slide"]
    out = []
    if slides:
        for i, s in enumerate(slides, 1):
            body, notes = [], []
            for st in s.iter(_SF + "text-storage"):
                (notes if st.get(_SF + "kind") == "note" else body).append(_paras(st))
            out.append(_slide(i, [b for b in body if b] + tables(s), [n for n in notes if n]))
        return out
    sheets = [w for w in root.iter() if _tag(w) == "workspace" and any(k.endswith("workspace-name") for k in w.attrib)]
    if sheets:
        for w in sheets:
            name = next(v for k, v in w.attrib.items() if k.endswith("workspace-name"))
            used = {id(x) for m in w.iter(_SF + "tabular-model") for x in m.iter(_SF + "text-storage")}
            text = [_paras(st) for st in w.iter(_SF + "text-storage") if id(st) not in used]
            out.append(join("\n\n", [_sheet(name)] + tables(w) + [t for t in text if t]))
        return out
    skip = {"section-prototypes", "stylesheet", "master-slides", "theme-list"}      # the template's sample text
    stores = [st for st in root.iter(_SF + "text-storage") if not any(_tag(a) in skip for a in st.iterancestors())]
    stores.sort(key=lambda st: st.get(_SF + "kind") != "body")                        # the document's own text first
    seen: set = set()
    for st in stores:
        t = _paras(st)
        if t and t not in seen:                                 # the same header is stored for each kind of page
            seen.add(t)
            if st.get(_SF + "kind") == "header":                 # on the top or at the foot of every page
                where = _tag(st.getparent())
                t = (say("read." + where, f"[{where}]") if where in ("header", "footer") else f"[{where}]") + f" {t}"
            out.append(t)
    if not stores:
        out.append(_paras(root))
    return out + tables(root)


# ---------- since 2013: .iwa -----------------------------------------------------------------------------------------
def _varint(b: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 127) << shift
        if c < 128:
            return n, i
        shift += 7
        if shift > 63:
            raise ValueError("bad number")


def _pack(n: int) -> bytes:
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    return bytes(out + bytes([n]))


def _unsnap(b: bytes, take) -> bytes:
    """One Snappy block (the raw format: a length, then literals and copies of what came before)."""
    size, i = _varint(b, 0)
    take(size)
    out = bytearray()
    while i < len(b):
        tag = b[i]
        i += 1
        kind = tag & 3
        if kind == 0:
            n = tag >> 2
            if n > 59:
                k = n - 59
                n = int.from_bytes(b[i:i + k], "little")
                i += k
            out += b[i:i + n + 1]
            i += n + 1
        else:
            if kind == 1:
                n, off = (tag >> 2 & 7) + 4, (tag >> 5) << 8 | b[i]
                i += 1
            else:
                k = 2 if kind == 2 else 4
                n, off = (tag >> 2) + 1, int.from_bytes(b[i:i + k], "little")
                i += k
            if not 0 < off <= len(out):
                raise ValueError("bad copy")
            start = len(out) - off
            piece = bytes(out[start:start + n])
            out += piece if len(piece) == n else (piece * (n // len(piece) + 1))[:n]      # a copy that overlaps itself
        if len(out) > size:
            raise ValueError("longer than it says")
    return bytes(out)


def _fields(b: bytes) -> dict[int, list]:
    """A protobuf message as {field number: values}: numbers as int, everything else as bytes."""
    out: dict[int, list] = {}
    i = 0
    while i < len(b):
        key, i = _varint(b, i)
        wire = key & 7
        if wire == 0:
            v, i = _varint(b, i)
        elif wire in (1, 2, 5):
            n, i = _varint(b, i) if wire == 2 else (8 if wire == 1 else 4, i)
            v = b[i:i + n]
            i += n
        else:
            raise ValueError("bad field")
        out.setdefault(key >> 3, []).append(v)
    return out


def _ref(b) -> int:
    return (_fields(b).get(1) or [0])[0] if isinstance(b, bytes) else 0


def _text(b) -> str:
    return b.decode("utf-8", errors="replace") if isinstance(b, bytes) else ""


# parts that hold no text of the document: styles, templates and what the app remembers about its windows
_NOT_TEXT = re.compile(r"(Stylesheet|MasterSlide|TemplateSlide|Metadata|ViewState|AnnotationAuthor)", re.I)
_DOC, _SECOND, _NODE, _NOTE, _STORE, _INFO, _MODEL, _TILE, _RICH, _GROUP = 1, 2, 4, 15, (2001, 2005), 6000, 6001, 6002, 6218, 3008


class _Iwa:
    """Every object of the document by its number: {number: (type, bytes, file it is in)}. A table's own object is
    in the calculation engine's file, its cells in Tables/."""
    def __init__(self, pkg: _Package):
        self.obj: dict[int, tuple[int, bytes, str]] = {}
        self.links: dict[int, bytes] = {}                       # the numbers each object points at, packed
        for name in pkg.names():
            if name.endswith(".iwa") and not _NOT_TEXT.search(name.rsplit("/", 1)[-1]):
                raw, i, parts = pkg.read(name), 0, []
                while i + 4 <= len(raw):
                    n = int.from_bytes(raw[i + 1:i + 4], "little")
                    parts.append(_unsnap(raw[i + 4:i + 4 + n], pkg.take) if raw[i] == 0 else raw[i + 4:i + 4 + n])
                    i += 4 + n
                self._objects(b"".join(parts), name)

    def _objects(self, b: bytes, name: str) -> None:
        i = 0
        while i < len(b):
            n, i = _varint(b, i)
            head = _fields(b[i:i + n])
            i += n
            for k, info in enumerate(head.get(2) or []):
                m = _fields(info)
                size = (m.get(3) or [0])[0]
                if k == 0:
                    n = (head.get(1) or [0])[0]
                    self.obj[n] = ((m.get(1) or [0])[0], b[i:i + size], name)
                    self.links[n] = b"".join(x if isinstance(x, bytes) else _pack(x) for x in m.get(5) or [])
                i += size

    def get(self, ref, kind=None) -> dict[int, list]:
        """The fields of the object `ref` (a number, or the bytes of a reference), {} when it is not there."""
        t, b, _ = self.obj.get(ref if isinstance(ref, int) else _ref(ref), (0, b"", ""))
        return _fields(b) if b and (kind is None or t == kind) else {}

    def points_at(self, ref) -> set[int]:
        b, i, out = self.links.get(ref if isinstance(ref, int) else _ref(ref), b""), 0, set()
        while i < len(b):
            n, i = _varint(b, i)
            out.add(n)
        return out

    def all(self, *kinds, file: str | None = None) -> list[int]:
        return [n for n, (t, _, f) in self.obj.items() if t in kinds and (file is None or f == file)]

    def storage(self, ref) -> str:
        return _clean("".join(map(_text, self.get(ref).get(3) or [])))


def _cell(b: bytes, strings: dict, rich: dict) -> str:
    """One stored table cell (version 5): its kind, flags for the values that follow, then those values."""
    if len(b) < 12:
        return ""
    kind, flags, i = b[1], struct.unpack_from("<I", b, 8)[0], 12
    dec = dbl = secs = None
    sid = rid = 0
    if flags & 1:
        d = b[i:i + 16]
        i += 16
        exp = ((d[15] & 0x7F) << 7 | d[14] >> 1) - 0x1820
        dec = Decimal(int.from_bytes(d[:14], "little") | (d[14] & 1) << 112).scaleb(exp)
        dec = -dec if d[15] & 0x80 else dec
    if flags & 2:
        dbl = struct.unpack_from("<d", b, i)[0]
        i += 8
    if flags & 4:
        secs = struct.unpack_from("<d", b, i)[0]
        i += 8
    if flags & 8:
        sid = struct.unpack_from("<I", b, i)[0]
        i += 4
    if flags & 16:
        rid = struct.unpack_from("<I", b, i)[0]
    if kind in (2, 10):                                        # a number, an amount of money
        return _num(dec if dec is not None else repr(dbl or 0.0))
    if kind == 3:
        return strings.get(sid, "")
    if kind == 5:
        return _date(secs or 0.0)
    if kind == 6:
        return "TRUE" if dbl else "FALSE"
    if kind == 7:
        return str(timedelta(seconds=dbl or 0.0))
    if kind == 8:
        return "#ERROR"
    return rich.get(rid, "") if kind == 9 else ""


def _entries(doc: _Iwa, ref) -> list[dict]:
    """The rows of a table's list of texts, which a long table splits into segments."""
    d = doc.get(ref)
    rows = list(d.get(3) or [])
    for s in d.get(4) or []:
        rows += doc.get(s).get(3) or []
    return [_fields(r) for r in rows]


def _table13(doc: _Iwa, ref: int, used: set, part: tuple) -> str:
    m = doc.get(ref, _MODEL)
    data = _fields((m.get(4) or [b""])[0])
    strings = {(e.get(1) or [0])[0]: _clean(_text((e.get(3) or [b""])[0])) for r in data.get(4) or [] for e in _entries(doc, r)}
    rich = {}
    for r in data.get(17) or []:
        for e in _entries(doc, r):
            store = _ref((doc.get((e.get(9) or [b""])[0], _RICH).get(1) or [b""])[0])
            used.add(store)
            rich[(e.get(1) or [0])[0]] = doc.storage(store)
    tiles = _fields((data.get(3) or [b""])[0])
    size, rows, old = (tiles.get(2) or [256])[0] or 256, {}, False
    for t in tiles.get(1) or []:
        t = _fields(t)
        first = (t.get(1) or [0])[0] * size
        for row in doc.get((t.get(2) or [b""])[0], _TILE).get(5) or []:
            row = _fields(row)
            r, buf, off = first + (row.get(1) or [0])[0], (row.get(6) or [b""])[0], (row.get(7) or [b""])[0]
            if not buf:
                old = old or bool((row.get(3) or [b""])[0])
                continue
            offs = struct.unpack(f"<{len(off) // 2}h", off[:len(off) // 2 * 2])
            wide = 4 if (row.get(8) or [0])[0] else 1
            starts = [(c, (o if wide == 4 else o & 0xFFFF) * wide) for c, o in enumerate(offs) if o != -1]
            for k, (c, o) in enumerate(starts):
                end = starts[k + 1][1] if k + 1 < len(starts) else len(buf)
                if buf[o:o + 1] == b"\x05":
                    rows.setdefault(r, {})[c] = _cell(buf[o:end], strings, rich).replace("\n", " ")
    name = _clean(_text((m.get(8) or [b""])[0]))
    if old and not rows:                                       # saved before 2017: the numbers are stored another way
        words = [s for _, s in sorted(strings.items()) if s]
        return (_heading(name) + say("read.table_words", "[meshpool reads only the words of this table, because an older version of the app "
                                     "saved it. Export the file as Excel or PDF to read its numbers.]") + "\n" + "\n".join(f"- {w}" for w in words))
    return _table(rows, name, part)


def _read13(pkg: _Package, part: tuple) -> list[str]:
    doc = _Iwa(pkg)
    used: set = set()

    def tables(refs) -> list[str]:
        return [t for t in (_table13(doc, r, used, part) for r in refs) if t]

    def words(refs) -> list[str]:
        return [t for t in (doc.storage(r) for r in refs if r not in used) if t]

    def placed(refs) -> list[int]:                             # the tables on a slide or a sheet, groups opened
        found, todo, seen = [], [_ref(r) for r in refs], set()
        while todo:
            n = todo.pop(0)
            if n in seen:
                continue
            seen.add(n)
            t = doc.obj.get(n, (0,))[0]
            if t == _INFO:
                found.append(_ref((doc.get(n).get(2) or [b""])[0]))
            elif t == _GROUP:
                todo += doc.points_at(n)
        used.update(found)
        return found
    top = doc.get(1, _DOC)
    show = next((s for s in (doc.get(r, _SECOND) for r in top.get(2) or []) if s.get(3)), None)    # Keynote
    out = []
    if show:
        nodes = [_ref(n) for n in _fields(show[3][0]).get(2) or []]
        order = []
        while nodes:                                           # a slide's children (an indented group) follow it
            n = nodes.pop(0)
            f = doc.get(n, _NODE)
            if f and n not in used:
                used.add(n)
                order.append(f)
                nodes = [_ref(c) for c in f.get(1) or []] + nodes
        for i, f in enumerate(order, 1):
            file = doc.obj.get(_ref((f.get(2) or [b""])[0]), (0, b"", None))[2]
            if file is None:
                continue
            notes = [_ref((doc.get(n).get(1) or [b""])[0]) for n in doc.all(_NOTE, file=file)]
            slide = doc.get((f.get(2) or [b""])[0])
            tabs = tables(placed((slide.get(7) or []) + (slide.get(42) or [])))
            title = doc.points_at((slide.get(5) or [b""])[0])            # its title comes first
            body = words(sorted((r for r in doc.all(*_STORE, file=file) if r not in notes), key=lambda r: r not in title))
            out.append(_slide(i, body + tabs, words(notes), bool((f.get(4) or [0])[0])))
        rest = tables(m for m in doc.all(_MODEL) if m not in used)
        if rest or any("\n" in s.strip() for s in out):
            return out + rest
        out = []
    for s in top.get(1) or []:                                 # Numbers: the sheets, each with its tables
        f = doc.get(s, _SECOND) or doc.get(s, 3)
        if not f.get(1) or not isinstance(f[1][0], bytes):
            continue
        out.append(join("\n\n", [_sheet(_clean(_text(f[1][0])))] + tables(placed(f.get(2) or []))))
    rest = tables(m for m in doc.all(_MODEL) if m not in used)
    stores = sorted(doc.all(*_STORE), key=lambda n: doc.get(n).get(1) != [0])       # kind 0: the pages' own text
    text = [t for t in dict.fromkeys(words(stores)) if t != "Caption"]        # the hint in a caption nobody wrote
    return out + text + rest if not out else out + (["## " + say("read.other_text", "Other text") + "\n" + "\n".join(text)] if text else []) + rest


# ---------------------------------------------------------------------------------------------------------------------
def is_iwork(p: Path) -> bool:
    """The file (or folder) really is one: .key is also what a private key or an answer key is called."""
    if p.suffix.lower() not in EXT:
        return False
    if p.is_dir():
        return any((p / n).exists() for n in ("Index.zip", "Index", "index.xml", "index.xml.gz", "index.apxl", "index.apxl.gz"))
    try:
        with open(p, "rb") as fh:
            return fh.read(4) == b"PK\x03\x04"
    except OSError:
        return False


def read(p: Path, pages: str | None = None, person: bool = False) -> str:
    pkg = None
    try:
        pkg = _Package(p)
        names = pkg.names()
        if any(n.rsplit("/", 1)[-1] in (".iwpv2", ".iwph") for n in names):
            raise NotReadable(say("read.why.password", "it is protected with a password"))
        xml = next((n for n in names if re.fullmatch(r"index\.(xml|apxl)(\.gz)?", n)), None)
        if xml:
            data = pkg.read(xml)
            if xml.endswith(".gz"):
                import zlib
                d = zlib.decompressobj(31)
                data = d.decompress(data, LIMIT)
                if d.unconsumed_tail:
                    raise NotReadable(say("read.why.big", "it unpacks to far more than a document holds"))
            parts = _read09(data, (pages, person))
        else:
            parts = _read13(pkg, (pages, person))
    except NotReadable:
        raise
    except (OSError, ValueError, IndexError, KeyError, ArithmeticError, struct.error, RuntimeError, RecursionError,
            NotImplementedError, zipfile.BadZipFile) as e:
        raise NotReadable(say("read.why.damaged", "it is damaged or was saved in a way meshpool does not know")) from e
    finally:
        if pkg is not None:
            pkg.close()
    text = join("\n\n", [x.strip() for x in parts if x.strip()])
    if not re.sub(r"(?m)^#.*$", "", text).strip():
        raise NotReadable(say("read.why.no_text", "no text was found in it"))
    return text
