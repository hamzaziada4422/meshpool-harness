"""The readers docread.py does not hold: archives, databases, Parquet, calendars, contacts, SVG and iWork files; the
check that a zip-based document is not a bomb; and, for a kind nothing here reads, one sentence that says what to save
it as. A file is never answered with its raw bytes, and never with nothing.

Archives are listed from their index or as a stream, and never unpacked to disk. A member whose path climbs out of the
folder is called out before anyone unpacks it.
"""
from __future__ import annotations

import codecs
import contextlib
import io
import itertools
import os
import re
import time
import zipfile
import zlib
from pathlib import Path
from xml.etree import ElementTree

from meshpool_harness.said import Said, counted, join, say


class Unread(Said):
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
    ".zst": ("a file packed with Zstandard", _UNPACK), ".tzst": ("an archive packed with Zstandard", _UNPACK),
    ".lz4": ("a file packed with LZ4", _UNPACK),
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


# One part of an archive split into several files: .7z.001, .zip.002, .z01, .r00, .part2.rar
_PART = re.compile(r"\.(?:7z|zip|rar|tar|gz|tgz|bz2|xz|zst)\.\d{3}$|\.[zr]\d\d$|\.part\d+\.rar$", re.I)


def is_part(p: Path) -> bool:
    return bool(_PART.search(p.name)) and is_binary(head_of(p), p.name)


def _what(text: str) -> Said:
    """What a file is ("a RAR archive"), or what to save it as: the words of SAY as a part of a sentence in any language
    (the string read.is.rar_archive, read.way.export_it_as_pdf)."""
    kind, words = ("is", text.split(" ", 1)[1]) if re.match("an? ", text) else ("way", text)
    return say(f"read.{kind}." + re.sub(r"\W+", "_", words).strip("_").lower(), text)


def _part(p: Path) -> Unread:
    return Unread(say("read.part", f"{p.name} is one part of a split archive, which meshpool cannot read on its own: put all its parts in one folder, open "
                  "the first part (a zip in parts: the .zip file) to extract it, and attach the files inside.", name=p.name))


def for_model(text: str) -> str:
    """An answer of a reading tool as the model gets it. A file that was not read is said once more in plain words: a weak
    model goes on from the sentence for the person to made-up contents."""
    if not isinstance(text, Unread):
        return text
    unpack = ("If 7z, unrar, tar or zstd is installed here, unpack it into a new folder and read the files there. Otherwise tell"
              if "archive" in text or " packed " in text else "Tell")
    return Unread(f"{text}\nNothing in this file was read. {unpack} the user what this says, and do not guess what is in the file.")


# A file that stands where another one should be: a download that did not finish, a link, Office's own helper file, a sign-in page.
_UNFINISHED = {".crdownload", ".part", ".partial", ".download", ".opdownload"}
_GOOGLE = {".gsheet": ("a Google Sheet", "Excel"), ".gdoc": ("a Google Doc", "Word"), ".gslides": ("a Google Slides file", "PowerPoint")}


def _whole(p: Path) -> bool:
    """A finished file that kept the name of a download: a zip has its list of files at its end, and a PDF its last mark. Others don't say."""
    try:
        if (real := content(p)) == ".pdf":
            with open(p, "rb") as fh:
                fh.seek(max(0, p.stat().st_size - 2048))
                return b"%%EOF" in fh.read()
        if head_of(p, 4) == b"PK\x03\x04" and real:
            with zipfile.ZipFile(p) as z:
                return bool(z.namelist())
    except (OSError, zipfile.BadZipFile):
        pass
    return False


def _words_of(html: str) -> str:
    return " ".join(re.sub(r"(?s)<[^>]*>|&nbsp;", " ", html).split())


def _is_data(page: str, forms: list) -> bool:
    """Whether a page holds a table with something in it: two filled rows, or one with a figure beside its name. The table of a form that asks
    for a password only lays the form out."""
    password = r"(?i)<input\b[^>]*type=[\"']?password"
    for f in forms:
        if re.search(password, f):
            page = page.replace(f, " ")
    rows = [[w for c in re.split(r"(?i)<t[dh]\b", r)[1:] if (w := _words_of("<" + c))] for r in re.split(r"(?i)<tr\b", page)[1:] if not re.search(password, r)]
    return sum(map(bool, rows)) > 1 or any(len(r) > 1 and any(ch.isdigit() for ch in "".join(r)) for r in rows)


_INSTEAD = {".html": "a short web page", ".txt": "a short answer from a website"}


def web_page(p: Path) -> tuple | None:
    """(the sentence for the person, what the page says) when a website's short page stands where a PDF or an Office file should be: a sign-in
    page, a refusal, an expired link. Which of them it is can't be told from its words in every language, so the sentence names all three
    and what the page says is always passed on. None for a page with a table or some length: that is an export, and it is read as one."""
    ext = p.suffix.lower()
    if ext not in _SEALED - _PICTURE - {".rtf", ".msg"} or p.stat().st_size > 1_000_000 or (kind := content(p)) not in (".html", ".txt"):
        return None
    from meshpool_harness.docread import decode_text
    page = decode_text(p.read_bytes()).strip("\ufeff \t\r\n")
    if kind == ".txt" and not (page[:1] == "{" and page[-1:] == "}" or page[:1] == "<" and page[-1:] == ">" and "workbook" not in page[:2000].lower()):
        return None
    page = re.sub(r"(?is)<!--.*?-->|<(script|style)\b.*?</\1\s*>", " ", page)
    title = re.search(r"(?is)<title[^>]*>(.*?)</title>", page)
    page = re.sub(r"(?is)<title[^>]*>.*?</title>", " ", page)
    forms = re.findall(r"(?is)<form\b.*?(?:</form>|$)", page)
    password = bool(re.search(r"(?i)<input[^>]*type=[\"']?password", page))
    rest = page
    for f in forms if password else ():
        rest = rest.replace(f, " ")                               # its list of languages can be long
    if len(_words_of(rest)) >= 600 or _is_data(page, forms):
        return None
    if ext in (".doc", ".xls") and not password and not (forms and len(_words_of(page)) < 200) and kind == ".html":
        return None                                               # Word and Excel have saved such files as pages: a short one can be right
    import html
    what = _what(_INSTEAD[kind])
    said = say("read.web_page", f"{p.name} is only {what}, not the file itself: the website may have asked you to sign in or refused the download, or the "
               "link may have expired. Open the link again, download the file, and attach that.", name=p.name, what=what)
    text = page if kind == ".txt" and page.startswith("{") else html.unescape("\n".join(x for x in (_words_of(title[1]) if title else "", _words_of(page)) if x))
    return Unread(said), text


def stand_in(p: Path) -> Unread | None:
    """The sentence for such a file: what it is, and how to get the real one. None for any other, by its name and its first bytes."""
    ext = p.suffix.lower()
    if ext in _UNFINISHED and not is_part(p) and not _whole(p):
        return Unread(say("read.unfinished", f"{p.name} is a download that did not finish, so the file is not all there. Download it again, and attach "
                          "the finished file.", name=p.name))
    if ext in _GOOGLE and p.stat().st_size < 10_000:
        what, app = _GOOGLE[ext]
        return Unread(say("read.google_link", f"{p.name} is only a link to {what}, not the file itself. Open it in your browser, download it as {app} "
                          "from the File menu, and attach that file.", name=p.name, what=_what(what), app=app))
    if p.name.startswith("~$") and _same(ext) in _SEALED and p.stat().st_size < 2000:
        return Unread(say("read.helper", f"{p.name} is a small helper file that Office keeps while a document is open. Attach the document itself: its name "
                          "is the same without the ~$ at the start.", name=p.name))
    return None


def for_name(said: Unread, old: str, name: str) -> Unread:
    """A sentence made for a file under another name (under()), said of the name the person knows."""
    bits = [(t.replace(old, name), k, {a: name if v == old else v for a, v in (vals or {}).items()} if k else vals) for t, k, vals in said.bits]
    return Unread(str(said).replace(old, name), bits)


def cannot(p: Path, why: str = "") -> Unread:
    """The one sentence for a file nothing here reads."""
    ext = p.suffix.lower()
    if is_part(p):
        return _part(p)
    if ext in _OPEN_AS:
        what, way = _OPEN_AS[ext]
        return Unread(say("read.app_why" if why else "read.app", f"{p.name} is {what} that meshpool could not read{', because ' + why if why else ''}: "
                          f"open it in its app, {way}, and attach that file.", name=p.name, what=_what(what), why=why, way=_what(way)))
    if ext in _PROGRAM:
        return Unread(say("read.program", f"{p.name} is a program or font file, so there is no document text in it to read.", name=p.name))
    if ext == ".psd":                                        # read as a picture, when it was saved with one
        return Unread(say("read.psd", f"{p.name} is a Photoshop image that meshpool cannot show here: export it as PNG or PDF, and attach that file.",
                          name=p.name))
    if ext in SAY:
        what, way = SAY[ext]
        return Unread(say("read.unpack" if ext in ARCHIVE else "read.convert",
                          f"{p.name} is {what}, which meshpool cannot read: {way}{'' if ext in ARCHIVE else ', and attach that file'}.",
                          name=p.name, what=_what(what), way=_what(way)))
    return Unread(say("read.unknown", f"{p.name} is a binary file of a kind meshpool cannot read: open it in the app that made it, "
                      "export it as PDF, Excel, CSV or plain text, and attach that file.", name=p.name))


def damaged(p: Path) -> Unread:
    """The one sentence for a file no reader could open. One that starts as its kind should was cut off or harmed; any
    other may be something else under this name."""
    head = head_of(p, 1024)
    if head.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")) or b"%PDF-" in head:
        return Unread(say("read.cut", f"Could not read {p.name}: it is damaged or only a part of it is here, most likely because a download or a copy "
                          "did not finish. Download or copy it again, or ask the sender for a new copy, and attach that.", name=p.name))
    return Unread(say("read.damaged", f"Could not read {p.name}: it is damaged, or is not what its name says. Get a fresh copy of it, and "
                      "attach that.", name=p.name))


class Plain(ValueError):
    """A reader's own reason, in words made for people: said as it is."""


def not_allowed(p: Path) -> Unread:
    return Unread(say("read.no_access", f"Could not read {p.name}: meshpool is not allowed to open it, or another program holds it. Close the program "
                      "that has it open, check that you may open the file yourself, and attach it again.", name=p.name))


def no_reader(p: Path) -> Unread:
    """A part of this install is missing."""
    ext = p.suffix.lower()
    return Unread(say("read.no_reader", f"meshpool cannot read {ext} files here, because a part of this install is missing. Install meshpool again, or "
                      f"save {p.name} as PDF or plain text and attach that.", name=p.name, ext=ext))


def with_password(p: Path) -> Unread:
    if p.suffix.lower() == ".pdf" or is_pdf(head_of(p, 1024)):
        return Unread(say("read.pdf_locked", f"{p.name} is password-protected, so nothing in it could be read. Open it with its password, save or print it "
                          "as a new PDF without one, and attach that copy.", name=p.name))
    return Unread(say("read.file_locked", f"{p.name} is password-protected, so nothing in it could be read. Open it in its app with the password, save "
                      "a copy without one, and attach that copy.", name=p.name))


def no_text(p: Path, pictures: int = 0) -> Unread:
    """The one sentence for a document that opens and has no words in it."""
    if pictures:
        n = counted("read.pictures", pictures, "picture")
        return Unread(say("read.only_pictures", f"{p.name} has no text in it, only {n}. To have the pictures read, attach them as image files, or attach a "
                          "copy with the text typed in.", name=p.name, pictures=n))
    return Unread(say("read.no_text", f"{p.name} opens, but there is no text in it. If it should have some, check that this is the right version, "
                      "save it again in its app and attach that file.", name=p.name))


def _bytes(n: int) -> Said:
    return counted("read.bytes", n, "byte")


def nothing(p: Path) -> Unread:
    """The one sentence for a file with no bytes, or with no text in them."""
    size = p.stat().st_size
    if not size:
        return Unread(say("read.empty", f"{p.name} is empty (0 bytes): download or copy it again, as the last time may not have finished, "
                          "or the file may still be only in the cloud.", name=p.name))
    return Unread(say("read.blank", f"{p.name} has no text in it ({size:,} bytes, all of them blank).", name=p.name, size=_bytes(size)))


# Endings that always mean text: a stray NUL in a log does not make it a program.
TEXT = {".txt", ".text", ".md", ".markdown", ".csv", ".tsv", ".json", ".jsonl", ".ndjson", ".geojson", ".yaml", ".yml", ".toml",
        ".ini", ".cfg", ".conf", ".xml", ".xsd", ".xsl", ".html", ".htm", ".css", ".log", ".sql", ".srt", ".vtt", ".svg", ".ics",
        ".vcf", ".tex", ".rst", ".dxf", ".py", ".js", ".ts", ".java", ".c", ".h", ".cpp", ".cs", ".go", ".rs", ".rb", ".php", ".sh"}
MAGIC = (b"PK\x03\x04", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!", b"BZh", b"\xfd7zXZ", b"%PDF-", b"8BPS", b"SQLite format 3\x00", b"PAR1",
          b"\xd0\xcf\x11\xe0", b"\x28\xb5\x2f\xfd", b"\x7fELF", b"\x89PNG", b"\xff\xd8\xff", b"GIF8")


_OBJECT = re.compile(rb"\d+\s+\d+\s+obj\b")                      # what a PDF is made of, from its first lines on


def _only_words(head: bytes, name: str) -> bool:
    """A text file whose first word looks like a format's mark: "%PDF-1.7 is how such a file starts", "GIF8 Ltd,40"."""
    if Path(name).suffix.lower() not in TEXT or _OBJECT.search(head):
        return False
    try:
        text = codecs.getincrementaldecoder("utf-8")().decode(head)
    except UnicodeDecodeError:
        return False
    return not any(ord(c) < 32 and c not in "\t\n\f\r" for c in text)


def is_pdf(head: bytes, name: str = "") -> bool:
    return head.startswith(b"%PDF-") and not _only_words(head, name)


def is_binary(head: bytes, name: str = "") -> bool:
    """The first bytes of a file are not text in any encoding a person's file comes in."""
    if not head or head.startswith((b"\xff\xfe", b"\xfe\xff", b"\xef\xbb\xbf")):
        return False
    if head.startswith(MAGIC) and not _only_words(head, name):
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
    text_name = Path(name).suffix.lower() in TEXT
    if b"\0" in head:
        return not text_name or (not valid and odd * 20 > len(head))
    # Field separators (a FIX log), the start and end of a record (a scanner), backspaces (a progress line) and the
    # Ctrl-Z that ends an old DOS file are how a program writes text
    strange = [c for c in head if c < 32 and c not in b"\x01\x02\x03\x04\x08\t\n\x0b\x0c\r\x1a\x1b\x1c\x1d\x1e\x1f"]
    if valid or sum(32 <= c < 127 or c in b"\t\n\r" for c in head) * 4 >= len(head) * 3:
        return not text_name and (len(strange) * 5 > len(head) or odd * 3 > len(head) * 2)
    # Not UTF-8 and little plain text: Russian in an old encoding, or packed bytes, which have control bytes of all kinds
    return len(set(strange)) > 5 or (not text_name and len(strange) * 50 > len(head))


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
    if is_part(p) or p.is_file() and (stand_in(p) is not None or ext in _UNFINISHED):
        return True
    return ext in READS or (ext in SAY and ext != ".psd" and is_binary(head_of(p), p.name))


# ---------- zip-based documents that unpack to something enormous ----------------------------------------------------
ZIPPED = {".docx", ".docm", ".dotx", ".pptx", ".pptm", ".ppsx", ".potx", ".xlsx", ".xlsm", ".xltx", ".odt", ".ods", ".odp",
          ".epub", ".pbix", ".pbit"} | IWORK
_IN_ROWS = {".xlsx", ".xlsm", ".xltx", ".pbix", ".pbit"}         # read in pieces, so a big honest one is fine
BIG, RATIO, WHOLE = 50_000_000, 150, 400_000_000                 # XML packs 10 to 50 times smaller, a bomb 1000 times


def _mb(n: int) -> Said:
    for unit, one in (("GB", 1e9), ("MB", 1e6), ("KB", 1000)):
        if n >= one:
            x = f"{n / one:.1f}" if unit == "GB" else str(max(1, round(n / one)))
            return say("read." + unit.lower(), f"{x} {unit}", n=x)
    return say("read.bytes", f"{n} bytes", n=n)


def bomb(p: Path, ext: str = "") -> Unread | None:
    """The sentence for a document whose parts unpack to far more than its size allows, before anything opens it. ext:
    what it is, when its name says something else."""
    ext = ext or p.suffix.lower()
    if ext not in ZIPPED or not p.is_file():
        return None
    try:
        with zipfile.ZipFile(p) as z:
            parts = [(i.file_size, i.compress_size) for i in z.infolist()]
    except (OSError, ValueError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        return None                                              # not a zip: the reader words that
    total = sum(a for a, _ in parts)
    if not ((total > BIG and total > RATIO * max(1, p.stat().st_size)) or any(a > BIG and a > RATIO * max(1, b) for a, b in parts)
            or (total > WHOLE and ext not in _IN_ROWS)):
        return None
    size, all_ = _mb(p.stat().st_size), _mb(total)
    return Unread(say("read.bomb", f"{p.name} was not opened, because it is {size} but unpacks to {all_}, far more than a document of this "
                      "kind holds: open it in its own app if you trust it, export it as PDF, and attach that file.", name=p.name, size=size,
                      total=all_))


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


def _entry(name: str, size: int, link: str | None) -> Said:
    n = _plain(name)
    if link is not None:
        return "- " + say("read.link", f"{n} -> {_plain(link)}", name=n, to=_plain(link))
    return "- " + say("read.entry", f"{n} ({_bytes(size)})", name=n, size=_bytes(size))


def _listing(p: Path, rows: list[tuple[str, int, str | None]], total: int, n: int, how: str, notes: list[str],
             inside: dict[str, list[str]] | None = None) -> str:
    """rows: (name, size, link target or None) of the members kept, the unsafe ones always among them. inside: {a member that
    is an archive itself: the lines for what is in it}."""
    if not n:
        return f"# {p.name}\n" + say("read.archive_empty", "This archive is empty: there are no files in it.")
    bad = [r for r in rows if _outside(r[0], r[2])]
    good = [r for r in rows if r not in bad]
    huge = total > 200_000_000 and total > RATIO * max(1, p.stat().st_size)
    files = counted("read.files", n, "file")
    out = [f"# {p.name}\n" + say("read.archive", f"{files}, {_mb(total)} unpacked.", files=files, size=_mb(total))]
    if bad:
        out.append(say("read.unsafe", f"Warning: this archive is not safe to unpack as it is. {len(bad)} of its entries would land outside the "
                       "folder it is unpacked in (listed last). Take out only the files you need, by name, into a new empty folder.",
                       n=len(bad)))
    if huge:
        size = _mb(p.stat().st_size)
        out.append(say("read.huge", f"Warning: it is only {size} packed, so it may be made to fill the disk. Do not unpack it "
                       "unless the user knows where it comes from.", size=size))
    if not bad and not huge:
        out.append(how)
    out += notes
    for r in good[:LISTED]:
        out += [_entry(*r), *(inside or {}).get(r[0], [])]
    if n - len(bad) > LISTED:
        out.append(say("read.more_files", f"... and {n - len(bad) - LISTED:,} more", n=n - len(bad) - LISTED))
    if bad:
        out.append(say("read.outside", "Outside the folder:"))
        out += [_entry(*r) for r in bad[:50]]
    return join("\n", out)


_EXTRACT = say("read.extract", "To read one of them, extract it first.")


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


def _last_part(p: Path) -> bool:
    """A .zip that is the last file of a split one: its end record counts the parts before it."""
    with open(p, "rb") as fh:
        fh.seek(max(0, p.stat().st_size - 66_000))
        end = fh.read()
    i = end.rfind(b"PK\x05\x06")
    return i >= 0 and end[i + 4:i + 6] not in (b"\0\0", b"\xff\xff", b"")


def read_zip(p: Path) -> str:
    if _last_part(p):
        return _part(p)
    rows, total, count, locked, inside, room = [], 0, 0, False, {}, [INNER_BYTES, INNER_ZIPS]
    with zipfile.ZipFile(p) as z:
        for i in z.infolist():
            if i.is_dir():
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
                if name.lower().endswith(".zip") and link is None:
                    inside[name] = _inner(z, i, room, 1)
    return _listing(p, rows, total, count, _EXTRACT,
                    [say("read.locked", "It is protected with a password: ask the user for it, or for the files themselves.")] if locked else [],
                    inside)


INNER_BYTES, INNER_ZIPS, INNER_DEEP, INNER_LISTED = 100_000_000, 20, 3, 50


def _inner(z: zipfile.ZipFile, i: zipfile.ZipInfo, room: list[int], deep: int) -> list[str]:
    """What is in a zip that lies in a zip, one line a file. It is unpacked in memory, and only as far as `room` (bytes and
    archives left for all of them together) allows: one made to fill the disk is named and left shut."""
    pad = "  " * deep
    shut = [pad + say("read.inner_shut", "(what is in this one was not looked at: it is too big, damaged or protected with a password)")]
    if i.flag_bits & 1 or i.file_size > room[0] or room[1] < 1 or deep > INNER_DEEP:
        return shut
    try:
        with z.open(i) as fh:
            raw = fh.read(room[0] + 1)
        if len(raw) > room[0]:
            return shut
        room[0] -= len(raw)
        room[1] -= 1
        out, n, bad = [], 0, 0
        with zipfile.ZipFile(io.BytesIO(raw)) as y:
            for k in y.infolist():
                if k.is_dir():
                    continue
                n += 1
                name = _zip_name(k)
                bad += _outside(name)
                if n <= INNER_LISTED:
                    out.append(pad + _entry(name, k.file_size, None))
                    if name.lower().endswith(".zip"):
                        out += _inner(y, k, room, deep + 1)
        if n > INNER_LISTED:
            out.append(pad + say("read.more_files", f"... and {n - INNER_LISTED:,} more", n=n - INNER_LISTED))
        if bad:
            out.append(pad + say("read.inner_unsafe", f"Warning: {bad} of these would land outside the folder this inner archive is unpacked in.", n=bad))
        return out
    except (zipfile.BadZipFile, OSError, RuntimeError, NotImplementedError, EOFError, zlib.error):
        return shut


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
                notes = [say("read.archive_part", "[This is a very large archive: only its first part is listed.]")]
                break
    return _listing(p, rows, total, count, _EXTRACT, notes)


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
        return Unread(say("read.packed_other", f"{p.name} holds one packed file, {inner.name}, which is not plain text: extract it to a folder "
                          "and read or attach the file inside.", name=p.name, inner=inner.name))
    text = decode_text(raw, cut=len(raw) > max_chars * 4).replace("\0", "")
    if inner.suffix.lower() == ".svg":
        text = svg_text(raw)
    if len(raw) > max_chars * 4 or len(text) > max_chars:
        text = text[:max_chars] + "\n\n" + say("read.packed_cut", f"[... cut at {max_chars} characters. Unpack the file to read the rest.]",
                                             n=max_chars)
    return f"# {p.name}\n" + say("read.packed", f"[the text of {inner.name}, packed in this file]", inner=inner.name) + "\n\n" + text


# ---------- data ------------------------------------------------------------------------------------------------------
_BLOB = "\ue0b1"                          # around the size of a picture or file in a cell, until _sized puts words there


def _sized(table: str) -> str:
    """A table whose cells with a picture or file in them read "[1,234 bytes]"."""
    parts = re.split(f"{_BLOB}([\\d,]+){_BLOB}", table)
    return join("", [say("read.cell_bytes", f"[{x} bytes]", size=_bytes(int(x.replace(",", "")))) if i % 2 else x for i, x in enumerate(parts)])


def _value(v) -> str:
    from meshpool_harness.docread import _num
    if isinstance(v, (bytes, bytearray, memoryview)):
        return f"{_BLOB}{len(v):,}{_BLOB}"
    s = _num(v)
    return s if len(s) <= 500 else s[:500] + "..."


def _window(pages: str | None, most: int) -> tuple[int, int]:
    """(first row, how many) of a table to show: "201-400" as read_file's start and end or read_document's pages give it,
    else its first `most` rows. One number ("3") is a page, which a table has none of."""
    m = re.fullmatch(r"\s*(\d+)\s*-\s*(\d*)\s*", str(pages or ""))
    if not m:
        return 1, most
    a = max(1, int(m.group(1)))
    return a, max(1, min(int(m.group(2)) - a + 1, 1000)) if m.group(2) else most


def part_line(a: int, shown: int, n: int, most: int, person: bool, whole: str = "") -> str:
    """What stands above a table that is not shown whole, so a part is never taken for all of it. whole: the figures of
    all its rows."""
    if shown >= n:
        return ""
    rows = counted("read.rows", n, "row")
    if not shown:
        return say("read.rows_past", f"This table has only {rows}, so there is nothing to show from row {a:,} on.", rows=rows, a=a) + "\n\n"
    b = a + shown - 1
    out = say("read.rows_shown", f"Rows {a:,} to {b:,} of {n:,} are shown.", a=a, b=b, n=n)
    if not person:
        c = b + 1 if b < n else 1
        out += (f" This is only a part: read the file again with start {c} and end {min(n, c + most - 1)} (read_file) or pages "
                f"\"{c}-{min(n, c + most - 1)}\" (read_document) for {'the next rows' if b < n else 'the first rows'}.")
    if whole:
        out += "\n" + say("read.rows_all", f"All {n:,} rows together: {whole}.", rows=rows, whole=whole)
        out += "" if person else " Use these for a total or an average, not the rows below."
    return out + "\n\n"


def _figures(cols: list[str], row) -> str:
    """"total: sum 10, average 2.5, lowest 1, highest 4; ..." of (sum, average, lowest, highest) for each column in turn."""
    out = []
    for i, k in enumerate(cols):
        v = row[4 * i:4 * i + 4]
        if v[0] is not None:
            k, total, mean, low, high = _value(k), _value(v[0]), _value(float(v[1])), _value(v[2]), _value(v[3])
            out.append(say("read.figures", f"{k}: sum {total}, average {mean}, lowest {low}, highest {high}", col=k, sum=total, average=mean,
                           low=low, high=high))
    return join(say("read.figures_sep", "; "), out)


def read_parquet(p: Path, rows: int = 200, pages: str | None = None, person: bool = False) -> str:
    import duckdb
    from meshpool_harness.docread import _md_table
    c = duckdb.connect(":memory:", config={"autoinstall_known_extensions": "false", "threads": 2, "memory_limit": "1GB"})
    try:
        name = str(p).replace("'", "''")                         # a path with * or ? in it is a pattern to DuckDB
        name = re.sub(r"([*?\[])", r"[\1]", name)
        n = c.execute(f"select count(*) from read_parquet('{name}')").fetchone()[0]
        a, many = _window(pages, rows)
        cur = c.execute(f"select * from read_parquet('{name}') limit {many} offset {a - 1}")
        cols = [(d[0], str(d[1])) for d in cur.description]
        data = cur.fetchall()
        nums = [k for k, t in cols if re.match(r"(TINY|SMALL|BIG|HUGE|U\w*)?INT(EGER)?$|DOUBLE$|FLOAT$|DECIMAL", t)][:30]
        whole = ""
        if nums and len(data) < n:
            q = ", ".join(f"{fn}({k})" for k in ('"' + x.replace('"', '""') + '"' for x in nums) for fn in ("sum", "avg", "min", "max"))
            try:
                whole = _figures(nums, c.execute(f"select {q} from read_parquet('{name}')").fetchone())
            except (duckdb.Error, ValueError, OverflowError):    # the rows are shown without them
                whole = ""
    finally:
        c.close()
    names, many = [f"{a} ({b})" for a, b in cols], counted("read.rows", n, "row")
    out = (f"# {p.name}\n" + say("read.table_size", f"{many} x {len(cols)} columns", rows=many, cols=len(cols)) + "\n"
           + say("read.columns", "Columns: " + ", ".join(names), names=names) + "\n\n" + part_line(a, len(data), n, rows, person, whole))
    return out + (_sized(_md_table([[a for a, _ in cols]] + [[_value(v) for v in r] for r in data])) if data or not n else "")


def _totals(c, table: str, cols: list[str], q) -> str:
    """The figures of the columns of a table that hold only numbers, over all of its rows."""
    import sqlite3
    try:
        kinds = c.execute("select " + ", ".join(f"max(typeof({q(k)}) in ('text', 'blob'))" for k in cols) + f" from {table}").fetchone()
        nums = [k for k, other in zip(cols, kinds) if not other][:30]
        return _figures(nums, c.execute("select " + ", ".join(f"{fn}({q(k)})" for k in nums for fn in ("sum", "avg", "min", "max"))
                                        + f" from {table}").fetchone()) if nums else ""
    except (sqlite3.Error, ValueError, OverflowError):           # too long, or a sum too large: the rows are shown without them
        return ""


def read_sqlite(p: Path, rows: int = 50, pages: str | None = None, person: bool = False) -> str:
    """The tables of a SQLite database. It is opened as a file that never changes: no lock, no journal beside it, and
    only plain tables are read, so nothing stored in the database is run."""
    import sqlite3
    from meshpool_harness.docread import _md_table
    if not head_of(p, 16).startswith(b"SQLite format 3\0"):
        return Unread(say("read.not_sqlite", f"{p.name} is not a SQLite database that can be read (it may be encrypted, or another program's own "
                          "file): open it in the app that made it, export it as CSV or Excel, and attach that file.", name=p.name))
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
        n = counted("read.tables", len(tables), "table")
        out = [f"# {p.name}\n" + (say("read.sqlite", f"SQLite database, {n}: " + ", ".join(tables[:200]), tables=n, names=tables[:200]) if tables
                                  else say("read.sqlite_empty", "This SQLite database is empty: there are no tables in it."))]
        first, many = _window(pages, rows)
        if other:
            out.append(say("read.views", "Views and search indexes, not shown: " + ", ".join(other[:100]), names=other[:100]))
        wal = p.with_name(p.name + "-wal")
        if wal.exists() and wal.stat().st_size:
            out.append(say("read.wal", f"[The newest changes are still in {wal.name}, next to it, and are not shown. Close the app that uses "
                           "the database to have them written.]", name=wal.name))
        for i, t in enumerate(tables):
            if i >= 40 or time.monotonic() > until:
                out.append("\n" + say("read.more_tables", f"[{len(tables) - i} more tables are not shown.]", n=len(tables) - i))
                break
            cols = [r[1] for r in c.execute(f"pragma table_info({q(t)})")]
            pick = ", ".join(f"case typeof({q(k)}) when 'blob' then '{_BLOB}' || length({q(k)}) || '{_BLOB}' when 'text' then "
                             f"substr({q(k)}, 1, 501) else {q(k)} end" for k in cols) or "1"
            line = ""
            try:
                data = c.execute(f"select {pick} from {q(t)} limit {many} offset {first - 1}").fetchall()
                n = len(data)
                if len(data) >= many or first > 1:
                    n = c.execute(f"select count(*) from {q(t)}").fetchone()[0]
                    line = part_line(first, len(data), n, rows, person, _totals(c, q(t), cols, q) if len(data) < n else "")
            except sqlite3.OperationalError as e:
                if "interrupt" not in str(e):
                    out.append("\n## " + say("read.table", f"Table: {t}", name=t) + "\n" + say("read.table_failed", f"(could not be read: {e})", why=str(e)))
                    continue
                n = None
                data = []
            many_ = say("read.rows_many", "many rows") if n is None else counted("read.rows", n, "row")
            out.append("\n## " + say("read.table_rows", f"Table: {t} ({many_})", name=t, rows=many_) + "\n" + line
                       + (_sized(_md_table([cols] + [[_value(v) for v in r] for r in data])) if data or not line else ""))
    finally:
        c.close()
    return join("\n", out)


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
    return ((say("read.drawing_size", f"Drawing, {size}.", size=size) if size else say("read.drawing", "Drawing.")) + "\n"
            + ("\n## " + say("read.drawing_words", "Words in it") + "\n" + "\n".join(f"- {w}" for w in words) + "\n" if words
               else say("read.drawing_no_words", "No words in it.") + "\n") + "\n## " + say("read.drawing_source", "Source") + "\n" + src)


# ---------- the way in -------------------------------------------------------------------------------------------------
def read(p: Path, max_chars: int, head: bytes | None = None, pages: str | None = None, person: bool = False) -> str | None:
    """The text of a file of a kind read here, the sentence for one nothing reads, or None for plain text. head: its
    first bytes, when the caller has them. pages: the rows to show of a long table ("201-400"). person: shown in the app
    and not to the model, so no word on how to call for more."""
    ext = p.suffix.lower()
    if ext in IWORK:
        from meshpool_harness import iwork_read as IW
        if IW.is_iwork(p):
            try:
                return f"# {p.name}\n" + IW.read(p, pages, person)
            except IW.NotReadable as e:
                return cannot(p, e.args[0])
    if p.is_dir():
        return None
    head = head_of(p) if head is None else head[:8192]
    if is_part(p):
        return _part(p)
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
            return read_parquet(p, pages=pages, person=person)
        if head.startswith(b"SQLite format 3\0") or ext in (SQLITE - {".db"}):
            return read_sqlite(p, pages=pages, person=person)
        if ext in TAR or (head[257:262] == b"ustar" and ext not in SAY):
            return read_tar(p)
        if ext in PACKED:
            return read_packed(p, max_chars)
    except ImportError:
        raise
    except Exception as e:  # noqa: BLE001 - a damaged file of a known kind
        from meshpool_harness.docread import swallowed
        swallowed(e, "docread_more.read")
        return damaged(p)
    return cannot(p)


# ---------- what a file really is, whatever its name ends in -----------------------------------------------------------
_WORD, _DECK, _BOOK = {".docx", ".docm", ".dotx", ".dotm"}, {".pptx", ".pptm", ".ppsx", ".ppsm", ".potx", ".potm"}, {".xlsx", ".xlsm", ".xltx", ".xltm"}
_PICTURE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".psd"}
_ODF = {".odt", ".ods", ".odp"}
_SEALED = _WORD | _DECK | _BOOK | _PICTURE | _ODF | {".pdf", ".doc", ".xls", ".ppt", ".msg", ".rtf", ".epub", ".pbix", ".pbit"}
IS = {".pdf": "a PDF", ".docx": "a Word document", ".pptx": "a PowerPoint file", ".xlsx": "an Excel workbook", ".xlsb": "a binary Excel workbook",
       ".doc": "an old Word document", ".ppt": "an old PowerPoint file", ".xls": "an old Excel workbook", ".msg": "an Outlook message",
       ".odt": "an OpenDocument text", ".ods": "an OpenDocument spreadsheet", ".odp": "an OpenDocument presentation", ".epub": "an EPUB book",
       ".pbix": "a Power BI report", ".rtf": "an RTF document", ".html": "a web page", ".mht": "a web page saved as one file", ".txt": "a plain text file", ".zip": "a zip archive",
       ".png": "a picture", ".mp4": "a sound or video file", ".sqlite": "a SQLite database", ".parquet": "a Parquet table",
       ".rar": "a RAR archive", ".7z": "a 7-Zip archive", ".gz": "a packed file"}
_MARKS = ((b"\x89PNG", ".png"), (b"\xff\xd8\xff", ".png"), (b"GIF87a", ".png"), (b"GIF89a", ".png"), (b"II*\0", ".png"), (b"MM\0*", ".png"),
          (b"8BPS\0", ".png"), (b"SQLite format 3\0", ".sqlite"), (b"PAR1", ".parquet"), (b"7z\xbc\xaf", ".7z"), (b"Rar!\x1a", ".rar"),
          (b"\x1f\x8b", ".gz"), (b"OggS\0", ".mp4"), (b"ID3", ".mp4"))
# "<html>,page" is the first line of a table about tags: after the tag of a page comes another tag or its text, not a separator
_PAGE = re.compile(r"(?s)(?:<\?xml[^>]*>\s*|<!--.*?-->\s*)*(?:<!doctype html|<html(?=[\s>])[^>]*>(?!\t| *[,;|])|<table[\s>].*<tr)", re.I)


def _same(ext: str) -> str:
    """One ending for all the endings of a kind."""
    return (".docx" if ext in _WORD else ".pptx" if ext in _DECK else ".xlsx" if ext in _BOOK else ".png" if ext in _PICTURE
            else {".htm": ".html", ".mhtml": ".mht", ".pbit": ".pbix"}.get(ext, ext))


def _zip_kind(p: Path) -> str:
    """What a zip holds: Word, Excel, PowerPoint, OpenDocument, EPUB and Power BI files are all zips. "" when it can't be
    opened, or is some program's own format."""
    try:
        with zipfile.ZipFile(p) as z:
            names = {i.filename.replace("\\", "/") for i in z.infolist()}

            def start(name: str) -> bytes:
                with z.open(name) as fh:
                    return fh.read(100_000)
            tops = {n.split("/")[0].lower() for n in names if "/" in n} & {"word", "ppt", "xl"}
            if tops and ("[Content_Types].xml" in names or names & {"word/document.xml", "ppt/presentation.xml", "xl/workbook.xml"}):
                top = next(iter(tops))
                if len(tops) > 1:                                # the main part, not a folder a program left behind
                    m = re.search(rb"""officeDocument["'][^>]*Target=["']/?(word|ppt|xl)/|Target=["']/?(word|ppt|xl)/[^>]*officeDocument["']""",
                                  start("_rels/.rels")) if "_rels/.rels" in names else None
                    if not m:
                        return ""
                    top = (m.group(1) or m.group(2)).decode()
                return ".xlsb" if "xl/workbook.bin" in names and top == "xl" else {"word": ".docx", "ppt": ".pptx", "xl": ".xlsx"}[top]
            if "mimetype" in names:
                mime = start("mimetype").strip()
                return next((e for k, e in ((b"opendocument.text", ".odt"), (b"opendocument.spreadsheet", ".ods"), (b"opendocument.presentation", ".odp"),
                                            (b"epub", ".epub")) if k in mime), "")
            if names & {"DataModel", "DataModelSchema", "Report/Layout"}:
                return ".pbix"
            own = "[Content_Types].xml" in names or any(n.endswith((".iwa", "Index.zip", "index.apxl")) for n in names)
            return "" if own or not names else ".zip"
    except (OSError, ValueError, RuntimeError, NotImplementedError, KeyError, zipfile.BadZipFile):
        return ""


def _ole_kind(p: Path) -> str:
    """What an old binary Office container holds; ".locked" for a new Office file with a password."""
    try:
        import olefile
        with olefile.OleFileIO(str(p)) as ole:
            for name, e in (("EncryptedPackage", ".locked"), ("WordDocument", ".doc"), ("Workbook", ".xls"), ("Book", ".xls"),
                            ("PowerPoint Document", ".ppt"), ("__properties_version1.0", ".msg")):
                if ole.exists(name):
                    return e
    except Exception:  # noqa: BLE001 - no olefile, or a damaged container: nobody can say
        return ""
    return ""


def content(p: Path, head: bytes | None = None) -> str:
    """The ending that fits what is in a file, from its first bytes (and a zip's list of names); "" when they don't say."""
    head = head_of(p) if head is None else head
    if head.startswith(b"%PDF-"):
        return ".pdf" if _OBJECT.search(head) else ""
    if head.startswith(b"PK\x03\x04"):
        return _zip_kind(p)
    if head.startswith(b"\xd0\xcf\x11\xe0"):
        return _ole_kind(p)
    if head[:4] == b"RIFF":
        return {b"WEBP": ".png", b"WAVE": ".mp4", b"AVI ": ".mp4"}.get(head[8:12], "")
    if head[4:8] == b"ftyp":
        return ".png" if head[8:12] in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif") else ".mp4"
    mark = next((e for m, e in _MARKS if head.startswith(m)), "")
    if mark and (b"\0" in head or mark in (".7z", ".gz")):
        return mark
    if head.lstrip().startswith(b"{\\rtf"):
        return ".rtf"
    if not head.strip() or is_binary(head):
        return ""
    from meshpool_harness.docread import decode_text
    text = decode_text(head, cut=True).lstrip("\ufeff \t\r\n")
    if re.search(r'progid="Word\.Document"|<w:wordDocument', text[:2000]):
        return ""                                                # Word 2003 XML: its tags are no text for anyone
    if re.match(r"(?:[\w-]+:.*\r?\n(?:[ \t].*\r?\n)*)*MIME-Version:", text) and re.search(r"(?i)multipart/related", text[:2000]) \
            and not re.search(r"(?m)^From: .*@", text[:2000]):
        return ".mht"                                            # what a wiki's "Export to Word" and a saved web page are
    return ".html" if _PAGE.match(text) else ".txt" if text else ""


def misnamed(p: Path, head: bytes | None = None) -> str:
    """The ending a file should have, when its name says one kind and its content is clearly another; else "". A right file
    of any kind gives "": .docm is Word, .xps and .sketch are zips, and a text file may talk about "%PDF-1.7".
    head: the file's start, when the caller has read it already."""
    ext = p.suffix.lower()
    if not p.is_file() or is_part(p) or ext in SQLITE | TAR | PACKED | _PROGRAM:
        return ""
    from meshpool_harness.transcribe import MEDIA_EXT
    if ext in MEDIA_EXT:
        return ""
    real, name = content(p, head), _same(ext)
    if not real or real == name:
        return ""
    text = real in (".txt", ".html", ".rtf", ".mht")
    if ext in _SEALED:
        if ext == ".pdf" and b"%PDF-" in head_of(p):             # a line or a mail header before its start
            return ""
        if (name == ".xlsx" or ext == ".xls") and (real in (".txt", ".html") or (ext, real) == (".xls", ".xlsx")):
            return ""                                            # odd_sheets reads these and says so
        if (ext in _WORD | _DECK and real in (".doc", ".ppt")) or (ext in _WORD | _DECK | _BOOK and real == ".locked"):
            return ""                                            # docread._protected has the sentence
        return "" if real == ".zip" and ext in _ODF | {".epub", ".pbix", ".pbit"} else real
    if ext in TEXT | {".eml", ".ipynb"}:
        return real if not text or (ext in (".csv", ".tsv") and real == ".html") else ""
    if ext == ".zip":
        return real
    if ext in IWORK or ext in SAY:
        return real if not text and not (real == ".zip" and ext not in ARCHIVE) and (ext, real) != (".ai", ".pdf") else ""
    if ext in _UNFINISHED:
        return real
    return real if real in _SEALED and real not in (".pdf", ".rtf") or real in (".locked", ".xlsb") else ""     # no ending, or one nobody knows


@contextlib.contextmanager
def under(p: Path, ext: str):
    """The same file under the ending that fits it, for the readers and libraries that go by the name."""
    import shutil
    import tempfile
    with tempfile.TemporaryDirectory(prefix="meshpool-read-", ignore_cleanup_errors=True) as tmp:
        q = Path(tmp) / ((p.stem[:120] or "file") + ext)
        for put in (os.symlink, os.link, shutil.copyfile):       # Windows allows the first to few
            try:
                put(p.resolve(), q)
                break
            except (OSError, NotImplementedError):
                continue
        yield q


_ODD_KEY = {"html": "read.is.odd_html", "text": "read.is.odd_text", "xml": "read.is.odd_xml", "zip": "read.is.odd_zip"}


def _by_commas(p: Path) -> bool:
    from meshpool_harness import csv_shape
    from meshpool_harness.docread import decode_text
    head = head_of(p, 65536)
    return csv_shape.separator(decode_text(head, cut=len(head) == 65536))[0] in ",;"


def _name_of(real: str) -> Said:
    return _what(IS[real])


# ---------- what a person should hear about a file they attach ---------------------------------------------------------
def for_person(path, sees: bool = True) -> list[str]:
    """The sentences for the person about a file: locked, damaged, empty, another kind than its name says, longer than is
    read at once, or a scan the model can't look at (sees=False). [] for a good file. It never reads the whole file and
    never raises: under a second for 150 MB."""
    p = Path(path)
    try:
        return _for_person(p, sees)
    except Exception as e:  # noqa: BLE001 - a remark must never stop a message
        from meshpool_harness.docread import swallowed
        swallowed(e, "docread_more.for_person")
        return []


def _for_person(p: Path, sees: bool) -> list[str]:
    from meshpool_harness import docread, odd_sheets
    if not p.is_file():
        return []
    if (instead := stand_in(p)) is not None:
        return [instead]
    if not p.stat().st_size:
        return [nothing(p)]
    if (page := web_page(p)) is not None:
        return [page[0]]
    real, ext = misnamed(p), p.suffix.lower()
    if real == ".locked":
        return [with_password(p)]
    kind = real or (".pdf" if ext not in _SEALED | READS and is_pdf(head_of(p, 1024), p.name) else ext)
    as_kind = p if not real else p.with_name((p.stem or "file") + real)
    if kind in SAY and kind not in _PICTURE and (real or is_document(p)):
        return [for_name(cannot(as_kind), as_kind.name, p.name)]
    if kind in (".doc", ".ppt"):
        if (why := old_trouble(p, kind)) is not None:
            return [why]
    wrong = (None if real else docread._protected(p)) or bomb(p, kind) or _trouble(p, kind)
    if wrong:
        return [wrong]
    out = []
    odd = odd_sheets.kind(p) if not real else ""
    if real or odd:
        end = real or {"html": ".html", "zip": ".xlsx", "text": ".csv", "xml": ".xml"}[odd]
        what = _name_of(real) if real else say(_ODD_KEY[odd], odd_sheets.WORDS[odd])
        if ext:
            if odd == "text" and not _by_commas(p):              # a .csv is cut at its commas: tabbed text named so falls apart in its figures
                out.append(say("read.really_as_is", f"{p.name} is really {what}, although its name ends in {ext}. meshpool reads it as what it is.",
                               name=p.name, what=what, ext=ext))
            else:
                out.append(say("read.really", f"{p.name} is really {what}, although its name ends in {ext}. meshpool reads it as what it is; to open it "
                               f"in other apps, rename it to end in {end}.", name=p.name, what=what, ext=ext, end=end))
    return out + (_pdf_notes(p, sees) if _same(kind) == ".pdf" else [])


def old_trouble(p: Path, ext: str) -> Unread | None:
    """Why an old Word or PowerPoint file (.doc, .ppt) can't be read here; None when LibreOffice can be asked."""
    from meshpool_harness import docread, office_runtime
    head = head_of(p)
    if not head.startswith(b"\xd0\xcf\x11\xe0"):                 # Word 2003 wrote .doc as XML too, which LibreOffice opens
        if b"<w:wordDocument" in head or b'progid="Word.Document"' in head:
            return None if office_runtime.find_soffice() else docread.old_office(p, ext)
        return damaged(p)
    if (real := _ole_kind(p)) != ext:
        return with_password(p) if real == ".locked" else damaged(p)
    try:
        import olefile
        with olefile.OleFileIO(str(p)) as ole:
            start = ole.openstream("WordDocument" if ext == ".doc" else "PowerPoint Document").read(12)
            if len(start) < 12 or not any(start):
                return damaged(p)                                # only the shell of such a file
            if ext == ".doc":                                    # the first block of a Word file has a flag for a password
                locked = bool(start[11] & 1)
            else:
                locked = ole.exists("EncryptedSummary") or ole.exists("Current User") and ole.openstream("Current User").read(16)[12:16] == b"\xdf\xc4\xd1\xf3"
    except Exception:  # noqa: BLE001 - no olefile, or a damaged part: LibreOffice says whether it opens
        locked = False
    return with_password(p) if locked else None if office_runtime.find_soffice() else docread.old_office(p, ext)


# the parts of a workbook without which it isn't read; a damaged picture or chart leaves its cells as they are
_NEEDED = re.compile(r"\[Content_Types\]|content\.xml|docProps/c|xl/(?:_rels/|workbook|styles|sharedStrings|theme/|worksheets/|externalLinks/)")


def _trouble(p: Path, ext: str) -> Unread | None:
    """The sentence for a document that can't be opened or has nothing in it, from its outline alone."""
    if ext == ".pdf":
        return _pdf_trouble(p)
    if ext == ".xls" and head_of(p, 4) == b"\xd0\xcf\x11\xe0":
        return with_password(p) if xls_locked(p) else None
    if ext not in _WORD | _DECK | _BOOK | _ODF | {".epub", ".zip"}:
        return None
    if not head_of(p, 4).startswith(b"PK"):
        from meshpool_harness import odd_sheets
        return None if odd_sheets.kind(p) else damaged(p)
    try:
        with zipfile.ZipFile(p) as z:
            parts = {i.filename: i.file_size for i in z.infolist()}
            if ext in _ODF and odf_locked(z):
                return with_password(p)
            main = {".docx": "word/", ".pptx": "ppt/", ".xlsx": "xl/", ".odt": "content.xml", ".ods": "content.xml", ".odp": "content.xml"}.get(_same(ext))
            if main and not any(n.startswith(main) for n in parts):
                return damaged(p)
            if _same(ext) in (".docx", ".pptx", ".xlsx", ".ods") and sum(parts.values()) < 30_000_000:
                for n in parts:                                  # bytes changed on the way: reading the part fails
                    if _same(ext) in (".docx", ".pptx") or _NEEDED.match(n):
                        z.read(n)
            return no_text(p) if _same(ext) in (".docx", ".pptx", ".xlsx") and _no_words(z, parts) else None
    except (zipfile.BadZipFile, zlib.error, ElementTree.ParseError):
        return _part(p) if ext == ".zip" and _last_part(p) else damaged(p)


def _no_words(z: zipfile.ZipFile, parts: dict) -> bool:
    """An Office file with no word, number, picture, chart or drawing in it. Only small parts are looked into: a big one
    has something in it."""
    if any(re.search(r"/(?:media|charts|diagrams|embeddings|drawings)/", n) for n in parts):
        return False
    text = [n for n in parts if re.fullmatch(r"word/(?:document\d*|header\d*|footer\d*|footnotes|endnotes|comments)\.xml|ppt/slides/slide\d+\.xml|"
                                             r"ppt/notesSlides/notesSlide\d+\.xml|xl/worksheets/sheet\d+\.xml", n)]
    if not any(n.startswith("ppt/slides/slide") for n in text) and "ppt/presentation.xml" in parts:
        return True                                              # a deck without slides
    if not text or sum(parts[n] for n in text) > 3_000_000:
        return False
    for n in text:
        raw = z.read(n)
        if re.search(rb"<(?:\w+:)?(?:t|v|f|delText)(?:\s[^>]*)?>[^<]*[^<\s]", raw) or b"<w:drawing" in raw or b"<p:pic" in raw or b"altChunk" in raw:
            return False
        ElementTree.fromstring(raw)                              # no words because its XML is cut off: damaged, not empty
    return True


def odf_locked(z: zipfile.ZipFile) -> bool:
    try:
        return b"encryption-data" in z.read("META-INF/manifest.xml")
    except (KeyError, zipfile.BadZipFile, zlib.error):
        return False


def odf_sealed(p: Path) -> bool:
    """An OpenDocument file with a password: its parts are encrypted, and were read as pages of noise."""
    if p.suffix.lower() not in _ODF:
        return False
    try:
        with zipfile.ZipFile(p) as z:
            return odf_locked(z)
    except (OSError, zipfile.BadZipFile):
        return False


def xls_locked(p: Path) -> bool:
    """An old workbook that asks for a password: its first records hold a FilePass one."""
    try:
        import olefile
        with olefile.OleFileIO(str(p)) as ole:
            raw = ole.openstream("Workbook" if ole.exists("Workbook") else "Book").read(4096)
    except Exception:  # noqa: BLE001 - not such a workbook, or a damaged one: its reader says so
        return False
    at = 0
    while at + 4 <= len(raw):
        kind, size = int.from_bytes(raw[at:at + 2], "little"), int.from_bytes(raw[at + 2:at + 4], "little")
        if kind in (0x2F, 0x85, 0x0A):                           # the password, or the first sheet and the end: too late for one
            return kind == 0x2F
        at += 4 + size
    return False


def cut_short(p: Path) -> bool:
    """A PDF made for the web gives its own length in its first lines: a shorter file without its end is only its start,
    although it may open with all its pages counted."""
    m = re.search(rb"/Linearized\b[^>]*?/L\s+(\d+)", head_of(p, 1024))
    if not m or p.stat().st_size >= int(m.group(1)):
        return False
    return not _tail(p, b"startxref")


def _tail(p: Path, mark: bytes) -> bool:
    with open(p, "rb") as fh:
        fh.seek(max(0, p.stat().st_size - 2048))
        return mark in fh.read()


def _pdf_trouble(p: Path) -> Unread | None:
    from meshpool_harness import pdfium_lock as PL
    if cut_short(p) or (p.stat().st_size > 20_000_000 and not (_OBJECT.search(head_of(p)) or _tail(p, b"startxref"))):
        return damaged(p)                                        # nothing of a PDF at either end: PDFium would search all of it
    try:
        with PL.document(p) as doc:
            if len(doc):
                return None
    except Exception as e:  # noqa: BLE001 - PDFium's reasons are words: "Incorrect password error", "Unsupported security scheme"
        if re.search("password|security", str(e), re.I):
            return with_password(p)
    try:                                                         # PDFium gives up on some files the reader here can read
        if p.stat().st_size < 50_000_000:
            with PL.reader(p) as r:
                return None if len(r.pages) else damaged(p)
    except Exception:  # noqa: BLE001 - nobody here can open it
        return damaged(p)
    return damaged(p)


def scan_words(p: Path, whole: bool) -> Said:
    """What to do about scanned pages when the model can't look at pictures."""
    from meshpool_harness import ocr
    pages = say("read.scan_all", "scanned pages") if whole else say("read.scan_some", "some scanned pages")
    if ocr.installed():
        return say("read.scan_unsure", f"{p.name} has {pages}, and this model can't look at pictures, so words and numbers on them may be read wrong. "
                   "Check the figures you use against the pages, or choose a model that can look at pictures.", name=p.name, pages=pages)
    return say("read.scan_blind", f"{p.name} has {pages}, and nothing here can read them: this model can't look at pictures. Choose a model that can, "
               "or attach a copy of the file with real text in it.", name=p.name, pages=pages)


def _bare(page) -> str:
    """"" for a page with words on it; else "blank", "form", "picture" (one picture over most of it, as a scanner
    makes) or "drawn". "few": a few words on such a picture, a stamp on a scan or the title of a slide."""
    import pypdfium2.raw as raw
    from meshpool_harness import pdfium_lock as PL
    tp = page.get_textpage()
    try:
        if tp.count_chars() > 200:
            return ""
        some = len((tp.get_text_range() or "").strip()) >= 5
    finally:
        tp.close()
    w, h = page.get_size()
    if page.get_rotation() in (90, 270):
        w, h = h, w
    seen = "form" if raw.FPDFPage_GetAnnotCount(page) else "blank"         # its words are in the fields to fill in
    for o in itertools.islice(page.get_objects(max_depth=2), 500):
        seen = "drawn"
        if o.type == raw.FPDF_PAGEOBJ_IMAGE:
            a, b, c, d = PL.obj_bounds(o)
            if (c - a) * (d - b) >= 0.6 * w * h:
                return "few" if some else "picture"
    return "" if some else seen


def pdf_pages(p: Path) -> tuple[int, list[str], bool]:
    """(how many pages, what _bare says of up to 12 of them, or of more when those are empty, whether the first is upright)."""
    from meshpool_harness import pdfium_lock as PL
    with PL.document(p) as doc:
        n, out, upright = len(doc), [], True
        some = sorted({round(i * (n - 1) / max(1, min(n, 12) - 1)) for i in range(min(n, 12))})
        for at, i in enumerate([*some, *(i for i in range(min(n, 1000)) if i not in some)]):
            if at >= len(some) and set(out) != {"blank"}:
                break
            page = doc[i]
            try:
                w, h = page.get_size()
                upright = h >= w if i == 0 else upright
                out.append(_bare(page))
            finally:
                page.close()
    if "few" in out:                                              # told apart as they are for reading: by the words and where they stand
        from meshpool_harness import pdfpages
        scans = {i.index for i in pdfpages.classify(p, some) if i.kind == "scan"}
        out = [("picture" if some[k] in scans else "") if x == "few" else x for k, x in enumerate(out)]
    return n, out, upright


def _pdf_notes(p: Path, sees: bool) -> list[str]:
    from meshpool_harness import docread
    try:
        n, bare, upright = pdf_pages(p)
    except Exception:  # noqa: BLE001 - only the older reader opens it: it is read, with nothing to add
        return []
    if all(x == "blank" for x in bare):
        return [no_text(p)]
    out, whole = [], all(bare) and "form" not in bare
    if n > docread.PDF_PAGES:
        first = docread.PDF_PAGES
        out.append(say("read.long", f"{p.name} has {n} pages, and meshpool starts with the first {first}. To use a later part, name its pages or what to "
                       "look for in it.", name=p.name, n=n, first=first))
    # a photo page or a cover in a deck is no scan: a few such pages count only between upright pages of text
    if not sees and (whole or (upright and bare.count("picture") * 4 >= len(bare))):
        out.append(scan_words(p, whole))
    return out
