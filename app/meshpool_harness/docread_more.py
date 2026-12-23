"""The readers docread.py does not hold: archives, databases, Parquet, calendars, contacts, SVG and iWork files; the
check that a zip-based document is not a bomb; and, for a kind nothing here reads, one sentence that says what to save
it as. A file is never answered with its raw bytes, and never with nothing.

Archives are listed from their index or as a stream, and never unpacked to disk. A member whose path climbs out of the
folder is called out before anyone unpacks it.
"""
from __future__ import annotations

import codecs
import re
import time
import zipfile
from pathlib import Path

from meshpool_harness import fsnames


class Unread(str):
    """An answer that says a file was not read, and what to do about it. It is shown like any text, but it is never
    kept in the cache or stored as if it were what the file says."""


# ---------- what kind of file it is ----------------------------------------------------------------------------------
IWORK = {".pages", ".key", ".numbers"}
SQLITE = {".sqlite", ".sqlite3", ".db", ".db3"}
TAR = {".tar", ".tgz", ".tbz", ".tbz2", ".txz"}
PACKED = {".gz", ".bz2", ".xz"}
ARCHIVE = {".zip", ".rar", ".7z"} | TAR | PACKED
SOURCE = {".ics", ".vcf", ".svg"}         # text a person edits as it is: read_file and the file view show the source
READS = IWORK | SQLITE | TAR | PACKED | SOURCE | {".parquet", ".svgz"}

# Kinds nobody here reads: what the file is, and what to save it as.
_AS_PDF, _AS_CSV, _AS_PNG = "export it as PDF", "export it as CSV or Excel", "export it as PNG or PDF"
_UNPACK = "extract it into a folder and attach the files inside, or save it as a zip file"
SAY = {
    ".rar": ("a RAR archive", _UNPACK), ".7z": ("a 7-Zip archive", _UNPACK),
    ".dwg": ("an AutoCAD drawing", "export it as PDF or DXF"), ".dwf": ("an AutoCAD drawing", _AS_PDF),
    ".psd": ("a Photoshop image", _AS_PNG), ".psb": ("a Photoshop image", _AS_PNG), ".ai": ("an Illustrator drawing", _AS_PDF),
    ".indd": ("an InDesign document", _AS_PDF), ".sketch": ("a Sketch design", _AS_PDF), ".fig": ("a Figma design", _AS_PDF),
    ".xd": ("an Adobe XD design", _AS_PDF), ".eps": ("an EPS drawing", _AS_PDF), ".cdr": ("a CorelDRAW drawing", _AS_PDF),
    ".skp": ("a SketchUp model", _AS_PDF), ".rvt": ("a Revit model", _AS_PDF), ".vsd": ("a Visio drawing", _AS_PDF),
    ".vsdx": ("a Visio drawing", _AS_PDF), ".mpp": ("a Microsoft Project plan", "export it as PDF or Excel"),
    ".one": ("a OneNote section", _AS_PDF), ".pub": ("a Publisher document", _AS_PDF), ".xps": ("an XPS document", _AS_PDF),
    ".oxps": ("an XPS document", _AS_PDF), ".djvu": ("a DjVu scan", _AS_PDF), ".mobi": ("a Kindle book", "convert it to EPUB or PDF"),
    ".azw3": ("a Kindle book", "convert it to EPUB or PDF"), ".webarchive": ("a Safari web archive", _AS_PDF),
    ".xlsb": ("a binary Excel workbook", "save it as an Excel workbook (xlsx)"),
    ".mdb": ("an Access database", _AS_CSV), ".accdb": ("an Access database", _AS_CSV),
    ".pst": ("an Outlook mailbox", "save the messages you need as text or PDF"),
    ".ost": ("an Outlook mailbox", "save the messages you need as text or PDF"),
    ".sav": ("an SPSS data file", _AS_CSV), ".dta": ("a Stata data file", _AS_CSV), ".rds": ("an R data file", _AS_CSV),
    ".rdata": ("an R data file", _AS_CSV), ".feather": ("a Feather table", _AS_CSV), ".arrow": ("an Arrow table", _AS_CSV),
    ".avro": ("an Avro data file", _AS_CSV), ".orc": ("an ORC data file", _AS_CSV), ".hdf5": ("an HDF5 data file", _AS_CSV),
    ".h5": ("an HDF5 data file", _AS_CSV), ".pkl": ("a Python pickle", _AS_CSV),
}
_PROGRAM = {".exe", ".dll", ".so", ".dylib", ".msi", ".pkg", ".deb", ".rpm", ".apk", ".pyc", ".class", ".wasm", ".o", ".a",
            ".lib", ".ttf", ".otf", ".woff", ".woff2", ".eot"}
_OPEN_AS = {".pages": ("a Pages document", "export it as PDF or Word"), ".key": ("a Keynote presentation", "export it as PDF or PowerPoint"),
            ".numbers": ("a Numbers spreadsheet", "export it as Excel or CSV")}


def cannot(p: Path, why: str = "") -> Unread:
    """The one sentence for a file nothing here reads."""
    ext = p.suffix.lower()
    if ext in _OPEN_AS:
        what, way = _OPEN_AS[ext]
        return Unread(f"{p.name} is {what} that meshpool could not read{', because ' + why if why else ''}: open it in its app, "
                      f"{way}, and attach that file.")
    if ext in _PROGRAM:
        return Unread(f"{p.name} is a program or font file, so there is no document text in it to read.")
    if ext == ".psd":                                        # read as a picture, when it was saved with one
        return Unread(f"{p.name} is a Photoshop image that meshpool cannot show here: export it as PNG or PDF, and attach that file.")
    what, way = SAY.get(ext, ("a binary file of a kind", "open it in the app that made it, export it as PDF, Excel, CSV or plain text"))
    if ext in SAY:
        return Unread(f"{p.name} is {what}, which meshpool cannot read: {way}{'' if ext in ARCHIVE else ', and attach that file'}.")
    return Unread(f"{p.name} is {what} meshpool cannot read: {way}, and attach that file.")


def nothing(p: Path) -> Unread:
    """The one sentence for a file with no bytes, or with no text in them."""
    size = p.stat().st_size
    if not size:
        return Unread(f"{p.name} is empty (0 bytes): download or copy it again, as the last time may not have finished, or the "
                      "file may still be only in the cloud.")
    return Unread(f"{p.name} has no text in it ({size:,} bytes, all of them blank).")


# Endings that always mean text: a stray NUL in a log does not make it a program.
TEXT = {".txt", ".text", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".geojson", ".yaml", ".yml", ".toml",
        ".ini", ".cfg", ".conf", ".xml", ".xsd", ".xsl", ".html", ".htm", ".css", ".log", ".sql", ".srt", ".vtt", ".svg", ".ics",
        ".vcf", ".tex", ".rst", ".dxf", ".py", ".js", ".ts", ".java", ".c", ".h", ".cpp", ".cs", ".go", ".rs", ".rb", ".php", ".sh"}
MAGIC = (b"PK\x03\x04", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!", b"BZh", b"\xfd7zXZ", b"%PDF-", b"8BPS", b"SQLite format 3\x00", b"PAR1",
          b"\xd0\xcf\x11\xe0", b"\x7fELF", b"\x89PNG", b"\xff\xd8\xff", b"GIF8")


def is_binary(head: bytes, name: str = "") -> bool:
    """The first bytes of a file are not text in any encoding a person's file comes in."""
    if not head or head.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")):
        return False
    if head.startswith(MAGIC):
        return True
    from meshpool_harness.docread import decode_text
    odd = sum(c < 32 and c not in (9, 10, 12, 13, 27) for c in head)
    if odd == 0:
        return False
    text = decode_text(head, cut=True)
    if b"\0" in head and "\0" not in text and sum(32 <= ord(c) < 127 or c in "\r\n\t" for c in text) * 5 > len(text) * 4:
        return False                                            # UTF-16 without its mark
    try:
        codecs.getincrementaldecoder("utf-8")().decode(head)     # a letter cut at the end is not an error
        valid = True
    except UnicodeDecodeError:
        valid = False
    if Path(name).suffix.lower() in TEXT:
        return not valid and odd * 20 > len(head)
    if b"\0" in head:
        return True
    # Field separators (a FIX log) and backspaces (a progress line) are how a program writes text
    strange = sum(c < 32 and c not in b"\x01\x08\t\n\x0c\r\x1b\x1c\x1d\x1e\x1f" for c in head)
    if valid or sum(32 <= c < 127 or c in b"\t\n\r" for c in head) * 4 >= len(head) * 3:
        return strange * 5 > len(head)
    return odd * 50 > len(head)


def head_of(p: Path, n: int = 8192) -> bytes:
    try:
        with open(p, "rb") as fh:
            return fh.read(n)
    except OSError:
        return b""


def is_document(p: Path) -> bool:
    """A file of the kinds read here, by its name and its first bytes: .key is also a text file or a private key, and
    .db is what many programs call their own files."""
    ext = p.suffix.lower()
    if ext in IWORK | SQLITE | set(SAY) and p.is_file() and not p.stat().st_size:
        return True                                              # nothing in it to edit as text: extract says it is empty
    if ext in IWORK:
        from meshpool_harness import iwork_read as IW
        return IW.is_iwork(p)
    if ext in SQLITE:
        return is_binary(head_of(p), p.name)
    return ext in READS or (ext in SAY and ext != ".psd" and is_binary(head_of(p), p.name))


# ---------- zip-based documents that unpack to something enormous ----------------------------------------------------
ZIPPED = {".docx", ".docm", ".dotx", ".pptx", ".pptm", ".ppsx", ".potx", ".xlsx", ".xlsm", ".xltx", ".odt", ".ods", ".odp",
          ".epub", ".pbix", ".pbit"} | IWORK
_IN_ROWS = {".xlsx", ".xlsm", ".xltx", ".pbix", ".pbit"}         # read in pieces, so a big honest one is fine
BIG, RATIO, WHOLE = 50_000_000, 150, 400_000_000                 # XML packs 10 to 50 times smaller, a bomb 1000 times


def _mb(n: int) -> str:
    return f"{n / 1e9:.1f} GB" if n >= 1e9 else f"{max(1, round(n / 1e6))} MB" if n >= 1e6 else f"{round(n / 1000)} KB" if n >= 1000 else f"{n} bytes"


def bomb(p: Path) -> Unread | None:
    """The sentence for a document whose parts unpack to far more than its size allows, before anything opens it."""
    if p.suffix.lower() not in ZIPPED or not p.is_file():
        return None
    try:
        with zipfile.ZipFile(p) as z:
            parts = [(i.file_size, i.compress_size) for i in z.infolist()]
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None                                              # not a zip: the reader words that
    total = sum(a for a, _ in parts)
    if not ((total > BIG and total > RATIO * max(1, p.stat().st_size)) or any(a > BIG and a > RATIO * max(1, b) for a, b in parts)
            or (total > WHOLE and p.suffix.lower() not in _IN_ROWS)):
        return None
    return Unread(f"{p.name} was not opened, because it is {_mb(p.stat().st_size)} but unpacks to {_mb(total)}, far more than a "
                  "document of this kind holds: open it in its own app if you trust it, export it as PDF, and attach that file.")


# ---------- archives -------------------------------------------------------------------------------------------------
LISTED, COUNTED, SECONDS = 300, 50_000, 10.0


def _outside(name: str, link: str | None = None) -> bool:
    """Unpacking this member would write, or point, outside the folder it is unpacked in."""
    def climbs(path: str, depth: int = 0) -> bool:
        path = path.replace("\\", "/")
        if path.startswith("/") or re.match(r"[A-Za-z]:", path):
            return True
        for part in path.split("/"):
            depth += -1 if part == ".." else 0 if part in ("", ".") else 1
            if depth < 0:
                return True
        return False
    return climbs(name) or (link is not None and climbs(link, max(0, len([x for x in name.replace("\\", "/").split("/") if x]) - 1)))


def _plain(name: str) -> str:
    return re.sub(r"[\x00-\x1f\x7f\u202a-\u202e\u2066-\u2069\udc80-\udcff]", "?", name)


def _listing(p: Path, rows: list[tuple[str, int, str | None]], total: int, count: int, how: str, notes: list[str]) -> str:
    """rows: (name, size, link target or None) of the members kept, the unsafe ones always among them."""
    bad = [r for r in rows if _outside(r[0], r[2])]
    good = [r for r in rows if r not in bad]
    huge = total > 200_000_000 and total > RATIO * max(1, p.stat().st_size)
    out = [f"# {p.name}\n{count:,} file{'' if count == 1 else 's'}, {_mb(total)} unpacked."]
    if bad:
        out.append(f"Warning: this archive is not safe to unpack as it is. {len(bad)} of its entries would land outside the "
                   "folder it is unpacked in (listed last). Take out only the files you need, by name, into a new empty folder.")
    if huge:
        out.append(f"Warning: it is only {_mb(p.stat().st_size)} packed, so it may be made to fill the disk. Do not unpack it "
                   "unless the user knows where it comes from.")
    if not bad and not huge:
        out.append(how)
    out += notes
    out += [f"- {_plain(n)}" + (f" -> {_plain(k)}" if k is not None else f" ({s:,} byte{'' if s == 1 else 's'})") for n, s, k in good[:LISTED]]
    if count - len(bad) > LISTED:
        out.append(f"... and {count - len(bad) - LISTED:,} more")
    if bad:
        out.append("Outside the folder:")
        out += [f"- {_plain(n)}" + (f" -> {_plain(k)}" if k is not None else f" ({s:,} byte{'' if s == 1 else 's'})") for n, s, k in bad[:50]]
    return "\n".join(out)


def _zip_name(i: zipfile.ZipInfo) -> str:
    """The member's name. An older program stores it without saying the encoding, and Python then reads it as cp437."""
    if i.flag_bits & 0x800:
        return i.filename
    try:
        raw = i.filename.encode("cp437")
        return raw.decode("utf-8")
    except UnicodeEncodeError:
        return i.filename
    except UnicodeDecodeError:
        from meshpool_harness.docread import decode_text
        t = decode_text(raw)
        return t if re.search("[\u0600-\u06ff]", t) else i.filename


def read_zip(p: Path) -> str:
    rows, total, count, locked = [], 0, 0, False
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            if i.is_dir() or not _outside(i.filename) and any(fsnames.mac_litter(x) for x in i.filename.split("/")):
                continue
            count += 1
            total += i.file_size
            locked = locked or bool(i.flag_bits & 1)
            link = None
            if (i.external_attr >> 16) & 0o170000 == 0o120000 and i.file_size < 4096 and not i.flag_bits & 1:
                link = z.read(i).decode("utf-8", errors="replace")
            name = _zip_name(i)
            if len(rows) < LISTED or _outside(name, link):
                rows.append((name, i.file_size, link))
    return _listing(p, rows, total, count, "To read one of them, extract it first.",
                    ["It is protected with a password: ask the user for it, or for the files themselves."] if locked else [])


def read_tar(p: Path) -> str:
    """A tar file, packed or not, read as a stream: nothing is unpacked, and a long one is listed as far as it got."""
    import tarfile
    rows, total, count, notes, until = [], 0, 0, [], time.monotonic() + SECONDS
    with tarfile.open(p, "r|*") as t:
        for m in t:
            t.members = []                                       # tarfile keeps every member it has passed
            if m.isdir():
                continue
            count += 1
            total += m.size
            link = m.linkname if m.issym() else None
            if m.islnk() and _outside(m.linkname):               # a hard link names its target from the top folder
                link = m.linkname
            if len(rows) < LISTED or _outside(m.name, link):
                rows.append((m.name, m.size, link))
            if count >= COUNTED or time.monotonic() > until or total > 20_000_000_000:
                notes = ["[This is a very large archive: only its first part is listed.]"]
                break
    return _listing(p, rows, total, count, "To read one of them, extract it first.", notes)


def read_packed(p: Path, max_chars: int) -> str:
    """One file packed on its own (.gz, .bz2, .xz): its text, or what it is. Only as much is unpacked as is shown."""
    import bz2
    import gzip
    import lzma
    inner = Path(p.stem)
    if inner.suffix.lower() == ".tar":
        return read_tar(p)
    how = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}[p.suffix.lower()]
    with how(p, "rb") as fh:
        raw = fh.read(max_chars * 4 + 4)
    if raw[257:262] == b"ustar":
        return read_tar(p)
    from meshpool_harness.docread import DOC_EXT, decode_text
    if is_binary(raw[:8192], inner.name) or inner.suffix.lower() in DOC_EXT - TEXT:
        return Unread(f"{p.name} holds one packed file, {inner.name}, which is not plain text: extract it to a folder and read or "
                      "attach the file inside.")
    text = decode_text(raw, cut=len(raw) > max_chars * 4).replace("\0", "")
    if inner.suffix.lower() == ".svg":
        text = svg_text(raw)
    if len(raw) > max_chars * 4 or len(text) > max_chars:
        text = text[:max_chars] + f"\n\n[... cut at {max_chars} characters. Unpack the file to read the rest.]"
    return f"# {p.name}\n[the text of {inner.name}, packed in this file]\n\n{text}"


# ---------- data ------------------------------------------------------------------------------------------------------
def _value(v) -> str:
    from meshpool_harness.docread import _num
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"[{len(v):,} bytes]"
    s = _num(v)
    return s if len(s) <= 500 else s[:500] + "..."


def read_parquet(p: Path, rows: int = 200) -> str:
    import duckdb
    from meshpool_harness.docread import _md_table
    c = duckdb.connect(":memory:", config={"autoinstall_known_extensions": "false", "threads": 2, "memory_limit": "1GB"})
    try:
        name = str(p).replace("'", "''")                         # a path with * or ? in it is a pattern to DuckDB
        name = re.sub(r"([*?\[])", r"[\1]", name)
        n = c.execute(f"select count(*) from read_parquet('{name}')").fetchone()[0]
        cur = c.execute(f"select * from read_parquet('{name}') limit {rows}")
        cols = [(d[0], str(d[1])) for d in cur.description]
        data = cur.fetchall()
    finally:
        c.close()
    out = (f"# {p.name}\n{n:,} row{'' if n == 1 else 's'} x {len(cols)} columns\nColumns: " + ", ".join(f"{a} ({b})" for a, b in cols) + "\n\n"
           + _md_table([[a for a, _ in cols]] + [[_value(v) for v in r] for r in data]))
    return out + (f"\n[first {rows} of {n:,} rows; export it as CSV or query it in Python for the rest]" if n > rows else "")


def read_sqlite(p: Path, rows: int = 50) -> str:
    """The tables of a SQLite database. It is opened as a file that never changes: no lock, no journal beside it, and
    only plain tables are read, so nothing stored in the database is run."""
    import sqlite3
    from meshpool_harness.docread import _md_table
    if not head_of(p, 16).startswith(b"SQLite format 3\0"):
        return Unread(f"{p.name} is not a SQLite database that can be read (it may be encrypted, or another program's own file): "
                      "open it in the app that made it, export it as CSV or Excel, and attach that file.")
    c = sqlite3.connect(p.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    until = time.monotonic() + SECONDS
    c.set_progress_handler(lambda: time.monotonic() > until, 20_000)
    c.text_factory = lambda b: b.decode("utf-8", errors="replace")

    def q(s: str) -> str:
        return '"' + s.replace('"', '""') + '"'
    try:
        names = c.execute("select name, type, sql from sqlite_master where type in ('table','view') and name not like "
                          "'sqlite!_%' escape '!' order by rowid").fetchall()
        tables = [n for n, t, sql in names if t == "table" and not str(sql or "").lower().lstrip().startswith("create virtual")]
        other = [n for n, _, _ in names if n not in tables]
        out = [f"# {p.name}\nSQLite database, {len(tables)} table{'' if len(tables) == 1 else 's'}: " + ", ".join(tables[:200])]
        if other:
            out.append("Views and search indexes, not shown: " + ", ".join(other[:100]))
        wal = p.with_name(p.name + "-wal")
        if wal.exists() and wal.stat().st_size:
            out.append(f"[The newest changes are still in {wal.name}, next to it, and are not shown. Close the app that uses the "
                       "database to have them written.]")
        for i, t in enumerate(tables):
            if i >= 40 or time.monotonic() > until:
                out.append(f"\n[{len(tables) - i} more tables are not shown.]")
                break
            cols = [r[1] for r in c.execute(f"pragma table_info({q(t)})")]
            pick = ", ".join(f"case typeof({q(k)}) when 'blob' then '[' || length({q(k)}) || ' bytes]' when 'text' then "
                             f"substr({q(k)}, 1, 501) else {q(k)} end" for k in cols) or "1"
            try:
                data = c.execute(f"select {pick} from {q(t)} limit {rows}").fetchall()
                n = f"{len(data):,}" if len(data) < rows else f"{c.execute(f'select count(*) from {q(t)}').fetchone()[0]:,}"
            except sqlite3.OperationalError as e:
                if "interrupt" not in str(e):
                    out.append(f"\n## Table: {t}\n(could not be read: {e})")
                    continue
                n = "many"
                data = []
            out.append(f"\n## Table: {t} ({n} row{'' if n == '1' else 's'})\n" + _md_table([cols] + [[_value(v) for v in r] for r in data]))
            if len(data) == rows and n != str(rows):
                out.append(f"[first {rows} of {n} rows; query it in Python (sqlite3) for the rest]")
    finally:
        c.close()
    return "\n".join(out)


# ---------- calendars, contacts, drawings ------------------------------------------------------------------------------
def card_text(raw: bytes) -> str:
    """A calendar (.ics) or contact file (.vcf) with its long lines joined and encoded words decoded. Lines are folded
    by bytes, so a letter can be split between two of them: they are joined before the text is decoded."""
    from meshpool_harness.docread import decode_text
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        raw = decode_text(raw).encode("utf-8")
    raw = re.sub(rb"\r\n?", b"\n", raw)
    out, lines = [], re.sub(rb"\n[ \t]", b"", raw).split(b"\n")
    k = 0
    while k < len(lines):
        ln = lines[k]
        k += 1
        head, colon, body = ln.partition(b":")
        if colon and re.search(rb";(ENCODING=)?QUOTED-PRINTABLE\b", head, re.I):
            import quopri
            while body.endswith(b"=") and k < len(lines):       # a line that goes on ends in "="
                body = body[:-1] + lines[k]
                k += 1
            cs = re.search(rb";CHARSET=\"?([\w.-]+)", head, re.I)
            body = quopri.decodestring(body)
            try:
                text = body.decode(cs.group(1).decode() if cs else "utf-8")
            except (LookupError, UnicodeDecodeError):
                text = decode_text(body)
            head = re.sub(rb";(?:ENCODING=)?QUOTED-PRINTABLE\b|;CHARSET=\"?[\w.-]+\"?", b"", head, flags=re.I)
            out.append(decode_text(head) + ":" + re.sub(r"\s*\n\s*", ", ", text.replace("\r", "").strip()))
        elif colon and len(body) > 400 and re.search(rb";(ENCODING=(B|BASE64)|BASE64)\b|^data:[^,]{1,80};base64,", head + b";" + body[:100], re.I):
            out.append(decode_text(head) + f": [picture or file, {len(body) * 3 // 4:,} bytes]")
        else:
            out.append(decode_text(ln))
    return "\n".join(out).strip("\n")


def read_card(p: Path) -> str:
    raw = head_of(p, 20_000_000)
    text = card_text(raw)
    n = [(len(re.findall(rf"(?im)^BEGIN:{k}\s*$", text)), w) for k, w in (("VEVENT", "event"), ("VTODO", "task"), ("VCARD", "contact"))]
    said = ", ".join(f"{c:,} {w}{'' if c == 1 else 's'}" for c, w in n if c)
    return f"# {p.name}\n" + (said + "\n\n" if said else "\n") + text


def svg_text(raw: bytes) -> str:
    """An SVG drawing: the words in it first, then its source with the long runs of path numbers and embedded pictures
    cut short."""
    from meshpool_harness.docread import decode_text
    src = decode_text(raw).replace("\0", "")
    words, size = [], ""
    raw = re.sub(rb"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=\s]{200,}", rb"\1", raw)    # the parser stops at a picture over 10 MB
    try:
        from lxml import etree
        root = etree.fromstring(raw, etree.XMLParser(resolve_entities=False, no_network=True, recover=True, huge_tree=False))
        if root is not None:
            size = " x ".join(x for x in (root.get("width"), root.get("height")) if x)
            for e in root.iter():
                if isinstance(e.tag, str) and e.tag.rsplit("}", 1)[-1] in ("title", "desc", "text", "foreignObject"):
                    t = " ".join("".join(x for x in e.itertext() if isinstance(x, str)).split())
                    if t:
                        words.append(t)
    except (ImportError, ValueError, SyntaxError):               # lxml's XMLSyntaxError is a SyntaxError
        words = [" ".join(re.sub(r"<[^>]+>", " ", t).split()) for t in re.findall(r"(?s)<text\b[^>]*>(.*?)</text>", src)[:5000]]
    src = re.sub(r"""(\b(?:d|points|values)\s*=\s*(["']))([^"']{200})[^"']*\2""", r"\1\3...\2", src)
    src = re.sub(r"(data:[\w/+.-]+;base64,)[A-Za-z0-9+/=\s]{200,}", r"\1...", src)
    return ("Drawing" + (f", {size}" if size else "") + ".\n" + ("\n## Words in it\n" + "\n".join(f"- {w}" for w in words) + "\n"
                                                                if words else "No words in it.\n") + f"\n## Source\n{src}")


# ---------- the way in -------------------------------------------------------------------------------------------------
def read(p: Path, max_chars: int, head: bytes | None = None) -> str | None:
    """The text of a file of a kind read here, the sentence for one nothing reads, or None for plain text. head: its
    first bytes, when the caller has them."""
    ext = p.suffix.lower()
    if ext in IWORK:
        from meshpool_harness import iwork_read as IW
        if IW.is_iwork(p):
            try:
                return f"# {p.name}\n" + IW.read(p)
            except IW.NotReadable as e:
                return cannot(p, str(e))
    if p.is_dir():
        return None
    head = head_of(p) if head is None else head[:8192]
    try:
        if ext == ".zip":
            return read_zip(p)
        if ext in (".ics", ".vcf"):
            return read_card(p)
        if ext == ".svg":
            return f"# {p.name}\n" + svg_text(head_of(p, 20_000_000))
        if ext == ".svgz":
            import gzip
            with gzip.open(p, "rb") as fh:
                return f"# {p.name}\n" + svg_text(fh.read(20_000_000))
        if not is_binary(head, p.name):
            return None
        if head.startswith(b"PAR1"):
            return read_parquet(p)
        if head.startswith(b"SQLite format 3\0") or ext in (SQLITE - {".db"}):
            return read_sqlite(p)
        if ext in TAR or (head[257:262] == b"ustar" and ext not in SAY):
            return read_tar(p)
        if ext in PACKED:
            return read_packed(p, max_chars)
    except ImportError:
        raise
    except Exception as e:  # noqa: BLE001 - a damaged file of a known kind
        from meshpool_harness.docread import swallowed
        swallowed(e, "docread_more.read")
        return Unread(f"Could not read {p.name}: it is damaged, or is not what its name says ({type(e).__name__}).")
    return cannot(p)
