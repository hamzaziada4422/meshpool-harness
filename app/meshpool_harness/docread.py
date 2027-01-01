"""Read the files people work with as text an agent can use: PDF, Word, PowerPoint, Excel, CSV, Power BI (.pbix,
.pbit), OpenDocument, notebooks, email, HTML and more. Code and plain text read as they are.

extract(path) returns Markdown-ish text. Every reader is optional: a missing library or a damaged file gives a
clear message, never a crash.
"""
from __future__ import annotations

import csv
import io
import json
import re
import os
import sys
import threading
import zipfile
import zlib
from pathlib import Path

from meshpool_harness import docread_more as MORE
from meshpool_harness.said import say

Unread = MORE.Unread                     # a sentence instead of the file's text: shown, never kept or stored as its text


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


DOC_EXT = {".msg", ".zip",".pdf", ".docx", ".docm", ".pptx", ".pptm", ".xlsx", ".xlsm", ".xls", ".csv", ".tsv", ".pbix", ".pbit",
           ".odt", ".ods", ".odp", ".rtf", ".ipynb", ".eml", ".html", ".htm", ".epub", ".doc", ".ppt",
           ".dotx", ".ppsx", ".potx", ".xltx"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".psd"}
# documents that are also text a person edits: read_file and the file view show these as their source
SOURCE_EXT = {".html", ".htm", ".csv", ".tsv", ".ipynb"} | MORE.SOURCE
MAX = 200_000
SHEET_ROWS = 5000                        # rows of one named sheet (a whole workbook: 200 per sheet)


def is_document(p: Path) -> bool:
    """A file read_document has a reader for, or a sentence about (MORE looks at the bytes: .key is also a text file)."""
    return p.suffix.lower() in DOC_EXT or MORE.is_document(p) or bool(MORE.misnamed(p))


def opens_as_text(p: Path) -> bool:
    """A document that read_file and the file view answer with its extracted text instead of its source."""
    return (p.suffix.lower() not in SOURCE_EXT or bool(MORE.misnamed(p))) and is_document(p)


def is_image(p: Path) -> bool:
    return p.suffix.lower() in IMAGE_EXT


# One read at a time per core pair: several chats reading PDFs at once must not use every core.
_SLOTS = threading.BoundedSemaphore(max(1, (os.cpu_count() or 2) // 2))
PDF_PAGES = 80                           # pages read per call when the caller does not name pages
_CACHE_MAX = 300                         # files kept in the cache folder
_NOT_CACHED = ("Could not read", "meshpool cannot read", "[meshpool] ", "[Meshpool] ")
# Bumped whenever a reader changes what it returns: the cache outlives upgrades, and a file read by an older reader
# kept its old text until the file itself changed (review, 0.0.18: tracked changes, footnotes, RTF, CSV encodings).
READER_VERSION = 30


def _cache_dir() -> Path:
    from meshpool_harness import config as C
    return C.home() / "cache" / "docread"


def _cache_key(p: Path, *args) -> str:
    import hashlib
    st = p.stat()
    return hashlib.sha1(repr((READER_VERSION, str(p.resolve()), st.st_mtime_ns, st.st_size, PDF_PAGES, *args))
                        .encode("utf-8")).hexdigest()


def _cache_get(key: str) -> str | None:
    try:
        f = _cache_dir() / (key + ".txt")
        txt = f.read_text(encoding="utf-8")
        os.utime(f, None)                  # recently used stays
        return txt
    except OSError:
        return None


def _cache_put(key: str, text: str) -> None:
    from meshpool_harness.transcribe import PartialTranscript
    if not text or isinstance(text, (Unread, PartialTranscript)) or text.startswith(_NOT_CACHED) or "OCR did not run" in text:
        return                             # failures and incomplete reads must be tried again
    try:
        d = _cache_dir()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{key}.{os.getpid()}.{threading.get_ident()}.tmp"
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, d / (key + ".txt"))
        files = sorted(d.glob("*.txt"), key=lambda f: f.stat().st_mtime)
        for f in files[:max(0, len(files) - _CACHE_MAX)]:
            f.unlink(missing_ok=True)
    except OSError:
        pass


import logging as _logging

for _n in ("pypdf", "pypdf._reader", "pdfminer"):          # a damaged or oddly fonted PDF logs hundreds of lines of warnings;
    _logging.getLogger(_n).setLevel(_logging.ERROR)         # the text is read anyway, so only real errors are shown


def extract(path: str | Path, max_chars: int = MAX, sheet: str | None = None, pages: str | None = None,
            lang: str = "auto", ocr: str = "auto") -> str:
    """ocr: "auto" reads scanned pages and pictures with OCR, "always" also OCRs pages that have some text
    (mixed scans), "never" skips OCR. The text of a file is kept on disk keyed by its path, size and modified time,
    so reading it again (or in another chat) costs nothing."""
    p = Path(path)
    if p.is_dir() and MORE.is_document(p):         # a Pages, Keynote or Numbers document saved as a folder: its own time
        return _extract(p, max_chars, sheet, pages, lang, ocr)      # says nothing about a change inside, so it is not kept
    if not p.is_file():
        raise FileNotFoundError(f"file not found: {path}")
    if not p.stat().st_size:
        return MORE.nothing(p)
    if os.environ.get("MH_DOC_CACHE", "1") == "0":
        return _extract(p, max_chars, sheet, pages, lang, ocr)
    try:
        key = _cache_key(p, max_chars, sheet, pages, lang, ocr)
    except OSError:
        return _extract(p, max_chars, sheet, pages, lang, ocr)
    hit = _cache_get(key)
    if hit is not None:
        return hit
    with _SLOTS:
        hit = _cache_get(key)              # another chat may have just read it while this one waited its turn
        if hit is not None:
            return hit
        out = _extract(p, max_chars, sheet, pages, lang, ocr)
    _cache_put(key, out)
    return out


OOXML = {".docx", ".docm", ".dotx", ".pptx", ".pptm", ".ppsx", ".potx", ".xlsx", ".xlsm", ".xltx"}


def ole_kind(p: Path) -> str:
    """For a file with an Office 2007+ name that is not a zip package: "encrypted" when it is a password-protected
    Office file (an OLE container with an EncryptedPackage stream), "ole" for an old binary Office file saved under a
    new name, else ""."""
    try:
        with open(p, "rb") as fh:
            if fh.read(8) != b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
                return ""
        try:
            import olefile
            with olefile.OleFileIO(str(p)) as ole:
                return "encrypted" if ole.exists("EncryptedPackage") or ole.exists("EncryptionInfo") else "ole"
        except Exception:  # noqa: BLE001  no olefile, or a damaged container: the stream names are stored in
            try:                # UTF-16 in the container's directory, so the encrypted package's name is found
                with open(p, "rb") as fh:       # without parsing it (an old binary .doc renamed .docx was called
                    raw = fh.read(8 * 1024 * 1024)      # password-protected when olefile was missing)
                return "encrypted" if "EncryptedPackage".encode("utf-16-le") in raw or \
                    "EncryptionInfo".encode("utf-16-le") in raw else "ole"
            except OSError:
                return "encrypted"
    except OSError:
        return ""


def _protected(p: Path) -> str | None:
    """A plain sentence for a password-protected or misnamed Office file (the parsers said "Package not found")."""
    kind = ole_kind(p) if p.suffix.lower() in OOXML else ""
    if kind == "encrypted":
        return Unread(say("read.office_locked", f"{p.name} is password-protected (encrypted), so its text cannot be read. Ask the user to "
                          "remove the password (in Office: File, Info, Protect) and save it again, or to share a copy without one.", name=p.name))
    if kind == "ole":
        return Unread(say("read.office_renamed", f"{p.name} is an old binary Office file saved with a {p.suffix} name. Open it in Office and "
                          f"save it as {p.suffix}, or convert it with LibreOffice, then read that.", name=p.name, ext=p.suffix))
    return None


def old_office(p: Path, ext: str) -> Unread:
    return Unread(say("read.office_old", f"{p.name} is an old Office file ({ext}), and it could not be read here. Open it in {'Word' if ext == '.doc' else 'PowerPoint'}, "
                      f"save it as {ext}x, and attach that file.", name=p.name, ext=ext, new=ext + "x"))


def _old_office(p: Path, ext: str, max_chars: int, sheet, pages, lang: str, ocr: str) -> str:
    """An old Word or PowerPoint file, read from the copy LibreOffice makes of it. The files view shows such a file, and its text was
    said to be out of reach."""
    if (why := MORE.old_trouble(p, ext)) is not None:
        return why
    import time

    from meshpool_harness import pdf_deck
    try:
        with MORE.under(p, ext) as q:
            made = pdf_deck._office(q, ext[1:] + "x", ends=time.monotonic() + 150)
            out = _read(made, max_chars, sheet, pages, lang, ocr)
    except (pdf_deck.DeckError, OSError) as e:
        swallowed(e, "docread._old_office")
        return old_office(p, ext)
    if isinstance(out, Unread):
        return MORE.for_name(out, made.name, p.name)
    return f"# {p.name}\n" + out.removeprefix(f"# {made.name}").lstrip("\n")


def _extract(p: Path, max_chars: int, sheet, pages, lang: str, ocr: str) -> str:
    out = _read(p, max_chars, sheet, pages, lang, ocr)
    return out if out.strip() else MORE.nothing(p)          # only blank lines, or NUL bytes: said, never an empty answer


def _read_as(p: Path, real: str, max_chars: int, sheet, pages, lang: str, ocr: str) -> str:
    """A file whose name says one kind and whose content is another, read as what it is, with a line that says so."""
    if real == ".locked":
        return MORE.with_password(p)
    if real == ".html" and p.suffix.lower() in (".csv", ".tsv"):
        from meshpool_harness import odd_sheets
        return odd_sheets.read(p, "html")
    with MORE.under(p, ".eml" if real == ".mht" else real) as q:      # packed as a mail is
        out = _extract(q, max_chars, sheet, pages, lang, ocr)
        if isinstance(out, Unread):
            return MORE.for_name(out, q.name, p.name)
        out = out.removeprefix(f"# {q.name}").lstrip("\n")
        if real in (".png", ".mp4"):                       # "No text read from NAME": the name the person knows
            out = out.replace(q.name, p.name)
    if not p.suffix:
        return f"# {p.name}\n{out}"
    return f"# {p.name}\n[This {p.suffix} file is really {MORE.IS[real]}; it was read as that.]\n{out}"


class _Other(Exception):
    """A reader found that the file is of another kind: the ending that fits it."""


def _read(p: Path, max_chars: int, sheet, pages, lang: str, ocr: str) -> str:
    ext = p.suffix.lower()
    if (instead := MORE.stand_in(p)) is not None:
        return instead
    if (page := MORE.web_page(p)) is not None:
        said = page[1][:max_chars]
        return f"# {p.name}\n[{page[0]}]\n" + (f"What it says: {said}" if said else "It has no words.")
    late = ext in MORE.TEXT and ext not in (".csv", ".tsv")      # a log or a page can be huge: looked at in what is read of it below
    real = "" if late else MORE.misnamed(p)
    if real:
        return _read_as(p, real, max_chars, sheet, pages, lang, ocr)
    locked = _protected(p) or MORE.bomb(p) or (MORE.with_password(p) if MORE.odf_sealed(p) else None)
    if locked:
        return locked
    fn = {".pdf": _pdf, ".docx": _docx, ".docm": _docx, ".pptx": _pptx, ".pptm": _pptx, ".xlsx": _xlsx,
          ".xlsm": _xlsx, ".xls": _xls, ".csv": _csv, ".tsv": _csv, ".pbix": _pbix, ".pbit": _pbix,
          ".odt": _odf, ".ods": _ods, ".odp": _odf, ".rtf": _rtf, ".ipynb": _ipynb, ".eml": _eml,
          ".html": _html, ".htm": _html, ".epub": _epub, ".msg": _msg,
          ".dotx": _docx, ".ppsx": _pptx, ".potx": _pptx, ".xltx": _xlsx}.get(ext)
    if ext in (".doc", ".ppt"):
        return _old_office(p, ext, max_chars, sheet, pages, lang, ocr)
    from meshpool_harness import transcribe as TX
    if TX.is_media(p):                           # 0.0.39: speech to text is back, through the model service (transcribe.py)
        try:
            text = TX.transcribe(p, language=lang if lang and lang not in ("auto", "eng+ara") else "")
        except TX.SpendingLimit as e:
            return Unread(str(e))
        except RuntimeError as e:
            return Unread(f"{p.name} is an audio or video file ({p.stat().st_size // 1_000_000} MB). It could not be transcribed: {e}")
        partial = isinstance(text, TX.PartialTranscript)
        if partial:
            max_chars = max(max_chars, len(text.partition("\n")[0]))
        if len(text) > max_chars:                  # the whole transcript is kept on disk: say where, never lose the rest
            label = "The rest of this read" if partial else "The whole transcript"
            try:
                where = f"is saved at {TX.saved_copy(p, text)}; read it there in parts."
            except OSError as e:                   # a full disk does not take what was read and paid for
                where = f"could not be saved ({type(e).__name__})."
                if not partial:                    # words by which no cache keeps this answer: the next read tries again
                    text = "[meshpool] The whole transcript could not be saved, so this is only its beginning.\n" + text
            text = type(text)(text[:max_chars] + f"\n\n[... cut at {max_chars} characters of {len(text):,}. {label} {where}]")
        return text
    if ext in IMAGE_EXT:
        from meshpool_harness import ocr
        ocr._heif()
        size = f"{p.stat().st_size // 1024} KB"
        try:
            from PIL import Image
            with Image.open(p) as im:
                size = f"{im.width}x{im.height} px, {size}"
        except Exception as _e:  # noqa: BLE001
            if ext == ".psd":                      # saved without the flat picture other programs need
                return MORE.cannot(p)
            swallowed(_e, "docread._extract")
        return f"# {p.name}\nImage, {size}.\n\n" + ocr.describe(p, p.name, lang)
    raw = b""
    if not fn:                                     # the start is read once: enough to know the kind, and to show plain text
        if not p.is_dir():
            with open(p, "rb") as fh:              # a file that may not be read raises here: never an empty answer
                raw = fh.read(max_chars * 4 + 4)
        if late and (real := MORE.misnamed(p, raw[:8192])):
            return _read_as(p, real, max_chars, sheet, pages, lang, ocr)
        if ext not in MORE.READS and MORE.is_pdf(raw[:8192], p.name):        # an Illustrator file, a PDF without its ending
            fn = _pdf
    if not fn:
        try:
            out = MORE.read(p, max_chars, raw, pages)
        except ImportError as e:
            swallowed(e, "docread._read")
            return MORE.no_reader(p)
        if out is not None:
            if len(out) > max_chars + 500:
                out = out[:max_chars] + f"\n\n[... cut at {max_chars} characters of {len(out)}.]"
            return out
    if not fn:                                     # plain text: only what is shown is read (a 3 GB log is not loaded)
        size = p.stat().st_size
        text = decode_text(raw, cut=size > len(raw)).replace("\0", "")
        if size > len(raw) or len(text) > max_chars:
            text = text[:max_chars] + f"\n\n[... cut at {max_chars} characters of a {size:,}-byte file. Read it in parts.]"
        return text
    try:
        kw = {}
        if fn in (_xlsx, _xls, _ods) and sheet:
            kw["sheet"] = sheet          # one sheet asked for: all of it (a long one goes to a file the caller names,
            kw["rows"] = SHEET_ROWS      # never a fixed cut before the table the agent came for: Edita, table B)
        if fn is _pdf:
            kw.update(pages=pages, lang=lang, ocr_mode=ocr)
        if fn in (_docx, _pptx):
            kw["ocr_mode"] = ocr
        if fn is _pptx and pages:
            kw["pages"] = pages          # slides asked for: those slides (0.0.33: "6-10" returned slide 1 again, twice,
                                         # and the agent went on reading the deck with commands instead of answering)
        out = fn(p, **kw)
    except _Other as e:
        return _read_as(p, str(e), max_chars, sheet, pages, lang, ocr)
    except Pages as e:
        return str(e)
    except ImportError as e:
        swallowed(e, "docread._read")
        return MORE.no_reader(p)
    except Exception as e:  # noqa: BLE001  damaged or unusual files
        swallowed(e, "docread._read")              # the parser's own words go to the log: a person and a model get what to do
        if isinstance(e, MORE.Plain):
            return Unread(f"Could not read {p.name}: {e}")
        if isinstance(e, PermissionError):
            return MORE.not_allowed(p)
        if (ext == ".xls" and MORE.xls_locked(p)) or "encrypted" in str(e).lower():
            return MORE.with_password(p)
        try:
            out = _pdf_plain(p, pages) if fn is _pdf else ""
        except Pages as e2:
            return str(e2)
        if not out and fn is _pdf and MORE._pdf_trouble(p) is None:      # a fault of ours: "damaged" sent the person for a new copy of a sound file
            return (f"meshpool's reader could not read {p.name}. The file itself opens: this is a limit of the reader, not a damaged file. Do not tell "
                    "the user the file is broken; look at its pages with view_output instead.")
        # the reader's limit, not a broken file (Daniel, 0.0.18: "could not parse it"); XML that ends in the middle is one,
        # and every parser's error for it is a SyntaxError
        if not out and ext in OOXML and _opens(p) and not isinstance(e, SyntaxError):
            return (f"meshpool's reader could not read part of {p.name}. The file itself opens: this is a limit of the reader, not a "
                    "damaged file. Do not tell the user the file is broken; read it another way (python-pptx, python-docx or openpyxl "
                    "in a command).")
        if not out:
            return MORE.damaged(p)
    if fn in (_docx, _pptx, _xlsx, _odf, _ods, _rtf, _epub) and not _FRAME.sub("", out).strip():
        n = _pictures_in(p)
        if n == 0 or (n > 0 and ext not in (".docx", ".pptx")):      # for those two the note below says where the pictures are
            return MORE.no_text(p, n)
    if len(out) > max_chars and fn is _pdf:
        out = _cut_pages(out, max_chars)
    elif len(out) > max_chars and fn in (_xlsx, _xls, _ods):
        out = _cut_sheets(out, max_chars)
    elif len(out) > max_chars:
        out = out[:max_chars] + f"\n\n[... cut at {max_chars} characters of {len(out)}. Ask for specific pages or sheets.]"
    if ext in (".pdf", ".docx", ".pptx"):
        try:                                       # charts drawn as pictures have no text: say where they are (Daniel,
            from meshpool_harness import docfigures as DF    # 0.0.18: "The report has no barriers chart")
            fig = DF.note(p, DF.in_pages(DF.figures(p), pages if ext != ".docx" else None, p))
            if fig:
                out += "\n\n" + fig
        except Exception as _e:  # noqa: BLE001 - the note is extra; the text stands without it
            swallowed(_e, "docread._extract")
    return out


# what the readers write around a document's own words
_FRAME = re.compile(r"(?m)^(?:# .*|\d+ slides.*|## Slide \d+: \(no title\).*|Sheets: .*|## Sheet: .*|\[Note: .*|\(empty\))$")


def _pictures_in(p: Path) -> int:
    """How many pictures an Office file holds; -1 when it has a chart or a drawing, which the reader says nothing about."""
    try:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
    except (OSError, zipfile.BadZipFile):
        return 0
    if any(re.search(r"/(?:charts|diagrams|embeddings)/", n) for n in names):
        return -1
    return sum(bool(re.search(r"(?:^|/)(?:media|Pictures)/[^/]+$", n)) for n in names)


def _opens(p: Path) -> bool:
    """True when an Office file is a whole zip package with its main part: it opens, whatever a reader made of it."""
    try:
        with zipfile.ZipFile(p) as z:
            names = set(z.namelist())
            return z.testzip() is None and bool(names & {"word/document.xml", "ppt/presentation.xml", "xl/workbook.xml"})
    except (OSError, zipfile.BadZipFile, zlib.error, RuntimeError, ValueError):
        return False


# ---------- PDF ---------------------------------------------------------------------------------------------------

class Pages(ValueError):
    """The pages a read asked for can't be told from its words, or aren't there: said as it is, the file is sound."""


_PAGE = r"(?:(?:pages?|pp?|pg|slides?)\.?\s*)?"
_PAGES = re.compile(rf"(?i){_PAGE}(\d{{1,9}}|last)?\s*(?:(-|to)\s*(?:{_PAGE}(\d{{1,9}}|last))?)?")


def _page_set(spec: str | None, n: int, unit: str = "page", what: str = "PDF") -> list[int]:
    """"3-7,12", "121–122", "p. 121", "pages 121 to 122", "121;122", "last" -> the pages from 0; all when none is named."""
    asked = re.sub("[\u2010-\u2015\u2212]", "-", str(spec or "")).strip()
    if not asked:
        return list(range(n))
    has, out = f"{n} {unit}{'s' if n != 1 else ''}", []
    for part in filter(None, map(str.strip, re.split("[,;\u060c\u061b]", asked))):
        m = _PAGES.fullmatch(part)
        if not m or not (m[1] or m[3]):
            out = []
            break
        a, b = (n if x.lower() == "last" else int(x) if x else None for x in (m[1] or "", m[3] or ""))
        a, b = 1 if a is None else a, (n if b is None else b) if m[2] else a
        a, b = min(a, b), max(a, b)
        if not 1 <= a <= n:
            raise Pages(f"There is no {unit} {a}, it has {has}.")
        out += range(a - 1, min(n, b))
    if not out:
        raise Pages(f"The {unit}s are written like 3-7,12; this {what} has {has}.")
    return list(dict.fromkeys(out))


def page_count(p: Path) -> int:
    """How many pages a PDF has, or slides a deck."""
    if b"%PDF-" in MORE.head_of(p, 1024):
        from meshpool_harness import pdfium_lock as PL
        with PL.document(p) as doc:
            return len(doc)
    from pptx import Presentation
    return len(Presentation(_main(p)).slides)


class _Scan:
    """What the scanned-page pass did for one PDF: which pages it covers, its notes, its readings."""
    def __init__(self, doc, read_idx, not_read, notes):
        self.doc, self.read_idx, self.not_read, self.notes = doc, read_idx, not_read, notes


def _scan_pass(p: Path, n: int, idx: list[int], pages, ocr_mode: str):
    """Classify the pages and read the scanned, bad-layer and picture-table ones (scanread). None when the PDF is
    ordinary text (the older reader carries on) or OCR is switched off."""
    if ocr_mode == "never":
        return None
    try:
        from meshpool_harness import pdfpages as PP
        from meshpool_harness import scanread as SR
    except Exception:  # noqa: BLE001
        return None
    try:
        scope = idx
        if not pages and n > PDF_PAGES:            # a long report: look at every page, not only the first part
            scope = list(range(n))
        infos = PP.classify(p, scope)
    except Exception:  # noqa: BLE001
        return None
    scans = [i for i in infos if i.needs_reading]
    pics = [i for i in infos if i.has_pictures]
    if not scans and not pics:
        return None
    if scans and len(scans) < len(infos) / 2 and not pages and n > PDF_PAGES:
        scope, infos = idx, [i for i in infos if i.index in set(idx)]    # mostly text: the usual first part
    try:
        doc = SR.read_pdf(p, infos=infos, explicit_pages=bool(pages))
    except Exception as e:  # noqa: BLE001 - the older reader still has a go
        return None if not scans else _Scan(SR.DocRead(str(p), infos), idx, set(), [f"Scanned pages could not be read ({e})."])
    read_idx = sorted(scope)
    not_read = set(doc.not_read)
    notes = list(doc.notes)
    if not_read:
        notes.append(f"{len(not_read)} scanned pages were not read because they do not look like financial statements "
                     f"(for example pages {', '.join(str(i + 1) for i in sorted(not_read)[:6])}). Ask for specific pages to read them.")
    return _Scan(doc, read_idx, not_read, notes)


def _first_part(last: int, n: int) -> str:
    return (f"Showing pages 1 to {last}; {n - last} more pages are not read yet. "
            f"Ask for them with pages=\"{last + 1}-{min(n, last + PDF_PAGES)}\" and so on.")


def _cut_pages(out: str, max_chars: int) -> str:
    """A PDF's text cut at max_chars, with the pages that are really in it said at the top and at the end: 80 dense pages
    are more than fits, and the top still said "pages 1 to 80"."""
    cut = out[:max_chars]
    seen = [int(x) for x in re.findall(r"(?m)^## Page (\d+)", cut)]
    n = int((re.match(r"[^\n]*\n(\d+) pages", out) or [0, 0])[1])
    if len(seen) < 2 or not n:
        return cut + f"\n\n[... cut at {max_chars} characters of {len(out)}. Ask for specific pages or sheets.]"
    last = seen[-2]                                # the newest one is cut in the middle
    cut = re.sub(r"(?m)^Showing pages 1 to \d+; .*$", lambda m: _first_part(last, n), cut, count=1)
    return cut + (f"\n\n[... cut at {max_chars} characters of {len(out)}, in page {seen[-1]} of {n}. "
                  f"Ask for the rest with pages=\"{seen[-1]}-{min(n, last + PDF_PAGES)}\".]")


def _cut_sheets(out: str, max_chars: int) -> str:
    """A workbook's text cut at max_chars, with the sheets that are not in it named at the top and at the end: of 30 tabs
    the first six came, and "ask for specific sheets" did not say which were missing."""
    heads = [(m.start(), m[1]) for m in re.finditer(r"(?m)^## Sheet: (.*?)(?: \(\d+ rows x \d+ columns\))?(?: \[[a-z ]+ sheet: .*)?$", out)]
    cut = out[:max_chars]
    here = [n for at, n in heads if at < max_chars]
    rest = [n for at, n in heads if at >= max_chars]
    if not here:
        return cut + f"\n\n[... cut at {max_chars} characters of {len(out)}. Ask for specific pages or sheets.]"
    named = ", ".join(rest[:60]) + (f" and {len(rest) - 60} more" if len(rest) > 60 else "")
    if rest:
        top, _, below = cut.partition("\n\n## Sheet: ")
        cut = f"{top}\n[Note: too long for one read. Not read yet: {named}. Ask for them one at a time with sheet=\"{rest[0]}\" and so on]\n\n## Sheet: {below}"
    return cut + (f"\n\n[... cut at {max_chars} characters of {len(out)}, in sheet {here[-1]}."
                  + (f" Not shown at all: {named}." if rest else "") + " Ask for the rest with sheet= and a range.]")


def _form_values(r) -> dict[int, list[str]]:
    """{page: ["name: value"]} of the fields of a PDF form. They are no part of a page's text, so a filled form read as an empty one,
    or as a scan. Empty fields are not listed, and a password field is never read."""
    out: dict[int, list[str]] = {}
    try:
        root = r.trailer["/Root"]
        if "/AcroForm" not in root:
            return {}
        for i, page in enumerate(r.pages):
            for ref in list(page.get("/Annots") or [])[:2000]:
                w = ref.get_object()
                if w.get("/Subtype") != "/Widget":
                    continue
                chain = [w]
                while "/Parent" in chain[-1] and len(chain) < 12:
                    chain.append(chain[-1]["/Parent"].get_object())

                def first(key, chain=chain):
                    return next((x[key] for x in chain if key in x), None)
                kind, flags, v = first("/FT"), int(first("/Ff") or 0), first("/V")
                name = str(first("/TU") or ".".join(str(x["/T"]) for x in reversed(chain) if "/T" in x))
                v = v.get_object() if hasattr(v, "get_object") else v
                if kind == "/Btn":
                    on = str(w.get("/AS") or "/Off")
                    v = None if flags & 0x10000 or on == "/Off" else "ticked" if on in ("/Yes", "/On", "/1") else on.lstrip("/")
                elif kind not in ("/Tx", "/Ch") or flags & 0x2000 and kind == "/Tx":
                    v = None
                elif isinstance(v, list):
                    v = ", ".join(map(str, v))
                if v is not None and str(v).strip():
                    out.setdefault(i, []).append(f"{name or 'field'}: {str(v).strip()}")
    except Exception as e:  # noqa: BLE001 - an odd form: the pages stand without it
        swallowed(e, "docread._form_values")
    return out


def _arabic_in_order(p: Path, idx: list, texts: list) -> tuple[list, str]:
    """The pages with Arabic read again by where their words stand (pdf_arabic), and a sentence for the ones whose letters are wrong."""
    from meshpool_harness import pdf_arabic, pdfium_lock as PL
    here = [k for k, t in enumerate(texts) if pdf_arabic.ARABIC.search(t)]
    if here:
        try:
            with PL.document(p) as doc:
                for k in here:
                    page = doc[idx[k]]
                    try:
                        texts[k] = pdf_arabic.page_text(page) or texts[k]
                    finally:
                        page.close()
        except Exception as e:  # noqa: BLE001 - PDFium can't open it: the text as it was
            swallowed(e, "docread._arabic_in_order")
    bad = [idx[k] + 1 for k, t in enumerate(texts) if pdf_arabic.doubt(t)]
    if not bad:
        return texts, ""
    where = f"page{'s' if len(bad) > 1 else ''} {', '.join(map(str, bad[:12]))}" + (" and more" if len(bad) > 12 else "")
    return texts, (f"The Arabic text stored in {where} can't be trusted: the letters in the file are not the ones a person sees. Do not quote it. Look at the "
                   "page as a picture, and tell the user if the words can't be read that way.")


def _pdf_plain(p: Path, pages: str | None) -> str:
    """The text of a PDF that pypdf can't open and PDFium can (browsers use it, so the person sees a good file); ""
    when there is none."""
    from meshpool_harness import pdf_arabic, pdfium_lock as PL
    try:
        with PL.document(p) as doc:
            n = len(doc)
            idx = _page_set(pages, n)
            head = f"# {p.name}\n{n} pages\n" + (f"\n{_first_part(PDF_PAGES, n)}\n" if not pages and n > PDF_PAGES else "")
            texts = []
            for i in idx[:PDF_PAGES]:
                page = doc[i]
                try:
                    tp = page.get_textpage()
                    t = (tp.get_text_range() or "").replace("\r\n", "\n").strip()
                    tp.close()
                    texts.append((i, pdf_arabic.page_text(page) or t if pdf_arabic.ARABIC.search(t) else t))
                finally:
                    page.close()
    except Pages:
        raise
    except Exception as e:  # noqa: BLE001 - nobody here opens it
        swallowed(e, "docread._pdf_plain")
        return ""
    return head + "\n".join(f"\n## Page {i + 1}\n{t}" for i, t in texts) if any(t for _, t in texts) else ""


def _pdf(p: Path, pages: str | None = None, lang: str = "auto", ocr_mode: str = "auto") -> str:
    from meshpool_harness import pdfium_lock as PL
    if MORE.cut_short(p):
        return MORE.damaged(p)
    with PL.reader(p) as r:                        # the app's one shared reader of this file, not a new one per read
        return _pdf_read(r, p, pages, lang, ocr_mode)


def _pdf_read(r, p: Path, pages: str | None, lang: str, ocr_mode: str) -> str:
    if r.is_encrypted:
        try:
            ok = int(r.decrypt(""))                # 0 (NOT_DECRYPTED) means a password is needed; it does not raise
        except Exception:  # noqa: BLE001
            ok = 0
        if not ok:
            return MORE.with_password(p)
    n = len(r.pages)
    meta = r.metadata or {}
    head = f"# {p.name}\n{n} pages" + (f", title: {meta.get('/Title')}" if meta.get("/Title") else "") + "\n"
    idx = _page_set(pages, n)
    scan = _scan_pass(p, n, idx, pages, ocr_mode)         # scanned pages and pictures: read page by page (scanread)
    if scan is not None:
        idx = scan.read_idx
        head += "\n".join("\n" + x for x in scan.notes if x) + ("\n" if scan.notes else "")
    elif not pages and len(idx) > PDF_PAGES:      # a long PDF in one go is slow and floods the context: a first part
        head += f"\n{_first_part(PDF_PAGES, n)}\n"
        idx = idx[:PDF_PAGES]
    texts: list[str] = []
    miner, tries = True, 0
    for i in idx:
        try:
            t = r.pages[i].extract_text() or ""
        except Exception:  # noqa: BLE001
            t = ""
        if len(t.strip()) < 20 and miner and tries < 6:   # each try re-reads the whole file: only a few
            tries += 1
            try:                                   # pdfminer handles some layouts pypdf misses
                from pdfminer.high_level import extract_text
                t2 = extract_text(str(p), page_numbers=[i]) or ""
                t = t2 if len(t2.strip()) > len(t.strip()) else t
                if not t2.strip():
                    miner = False                  # a scan: pdfminer finds nothing and re-reads the file every time
            except Exception:  # noqa: BLE001
                miner = False
        texts.append(t.strip())
    texts, wrong = _arabic_in_order(p, idx, texts)
    filled = {i: "[Filled in on this page's form]\n" + "\n".join(v) for i, v in _form_values(r).items()}
    texts = [(t + "\n\n" + filled[i]).strip() if i in filled else t for i, t in zip(idx, texts)]
    if wrong:
        head += "\n" + wrong + "\n"
    # The text layer is always kept. "auto" OCRs only pages with no or almost no text (scans, perhaps with a stamped
    # page number); "always" OCRs every page as well and adds what it reads next to the text layer.
    done_scan = set(scan.doc.pages) | set(scan.doc.picture_pages) if scan is not None else set()
    blank = [i for i, t in zip(idx, texts) if not t and i not in done_scan]
    if ocr_mode == "always":
        want = blank + [i for i, t in zip(idx, texts) if t and i not in done_scan]
    elif ocr_mode == "auto":
        want = [i for i, t in zip(idx, texts) if len(t) < 50 and i not in done_scan]
    else:
        want = []
    has_text = {i: bool(t) for i, t in zip(idx, texts)}
    want = sorted(dict.fromkeys(want), key=lambda i: (has_text[i], i))     # pages with no text first
    ocr_text: dict[int, str] = {}
    if want:
        try:
            from meshpool_harness import ocr
            if not ocr.available():
                raise RuntimeError(ocr.missing())
            for i, img in ocr.pdf_page_images(p, sorted(want[:40])):
                ocr_text[i] = ocr.describe(img, f"page {i + 1}", lang)
            if ocr_text:
                head += f"\n{len(ocr_text)} page{'s' if len(ocr_text) != 1 else ''} read with OCR.\n"
            elif len(blank) == len(idx):
                head += "\nNo text layer and no page images found in this PDF.\n"
            if len(want) > 40:
                head += "\nOnly the first 40 pages were read with OCR; ask for specific pages for the rest.\n"
        except Exception as e:  # noqa: BLE001
            if blank:
                if len(blank) == n and set(MORE.pdf_pages(p)[1]) == {"blank"}:
                    return MORE.no_text(p)                 # empty pages, no scan
                head += (f"\n{len(blank)} of {len(idx)} pages have no text layer (probably scanned) and OCR did not "
                         f"run: {e}.\n")
            elif ocr_mode == "always":
                head += f"\nOCR did not run ({e}); the text layer is shown.\n"
    parts = []
    for i, t in zip(idx, texts):
        if scan is not None and i in scan.doc.pages:
            md = scan.doc.markdown_for(i)
            parts.append("\n" + md + (f"\n\n[text layer of the page, not trusted]\n{t}" if t and scan.doc.pages[i].reasons and
                                      "text layer" in scan.doc.pages[i].reasons else f"\n\n{filled[i]}" if i in filled else ""))
            continue
        if scan is not None and i in scan.not_read:
            parts.append(f"\n## Page {i + 1} (scanned, not read: it does not look like a financial statement)" + (f"\n{filled[i]}" if i in filled else ""))
            continue
        if scan is not None and i in scan.doc.picture_pages:
            parts.append(f"\n## Page {i + 1}\n{t}\n\n[a table or chart that is a picture in this page, read as follows]\n"
                         + scan.doc.picture_pages[i])
            continue
        o = ocr_text.get(i)
        found = o.split("\n", 1)[1] if o and o.startswith("Text in ") and "\n" in o else ""
        if o is not None and not t:
            parts.append(f"\n## Page {i + 1} (scanned, read with OCR)\n" + (found or o).strip())
        elif found:
            parts.append(f"\n## Page {i + 1}\n{t}\n\n[text in the page image (OCR)]\n{found.strip()}")
        else:
            parts.append(f"\n## Page {i + 1}\n{t}")
    return head + "\n".join(parts)


# ---------- Word ---------------------------------------------------------------------------------------------------

def _picture_text(blobs: list[tuple[str, bytes]], ocr_mode: str) -> list[str]:
    """OCR the larger pictures inside a Word or PowerPoint file (screenshots, scanned pages, charts as images)."""
    if ocr_mode == "never" or not blobs:
        return []
    try:
        from meshpool_harness import ocr
        if not ocr.available():
            return []
    except Exception:  # noqa: BLE001
        return []
    out = []
    for name, data in sorted(blobs, key=lambda b: -len(b[1]))[:8]:
        if len(data) < 30_000 and ocr_mode != "always":
            continue
        try:
            r = ocr.read_image(data)
        except Exception:  # noqa: BLE001
            continue
        if len(r["text"].strip()) > 15:
            out.append(f"[text in picture {name} (OCR)]\n{r['text']}")
    return out


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _w_text(el) -> str:
    """The text of a Word paragraph (or note) as it reads with every tracked change accepted: runs inside hyperlinks,
    content controls, fields and insertions count; deleted and moved-away text does not, and the fallback copy of a
    drawing is not read twice."""
    out = []

    def walk(e):
        for c in e:
            tag = c.tag if isinstance(c.tag, str) else ""
            if tag in (_W + "del", _W + "moveFrom", _MC_FALLBACK, _W + "rPr", _W + "pPr", _W + "instrText"):
                continue
            if tag == _W + "t":
                out.append(c.text or "")
            elif tag == _W + "tab":
                out.append("\t")
            elif tag in (_W + "br", _W + "cr"):
                out.append("\n")
            elif tag == _W + "noBreakHyphen":
                out.append("-")
            else:
                walk(c)
    walk(el)
    return "".join(out)


def _paras_text(root) -> str:
    """The paragraphs under root (a table cell, a header, a note) joined by spaces; a text box's paragraphs are read
    once, as part of the paragraph that holds them."""
    return " ".join(t for t in (_w_text(x).strip() for x in root.iter(_W + "p")
                                if next(x.iterancestors(_W + "p"), None) is None) if t)


def _docx_blocks(parent, d, out: list, numbers=None) -> None:
    """Paragraphs and tables of a body (or a content control inside it) in order, as Markdown. The numbers Word draws
    (a clause's "4.2", "(b)") are read too."""
    from meshpool_harness.word_numbers import Numbers
    if numbers is None:
        try:
            numbers = Numbers(d)
        except Exception as e:  # noqa: BLE001 - the text is read without them
            swallowed(e, "docread.numbers")
            numbers = False
    from docx.table import Table
    from docx.text.paragraph import Paragraph
    for child in parent.iterchildren():
        tag = child.tag if isinstance(child.tag, str) else ""
        if tag == _W + "p":
            t = _w_text(child).strip()
            if not t:
                continue
            mark = numbers.of(child) if numbers else None
            para = Paragraph(child, d)
            try:
                st = (para.style.name if para.style is not None else "") or ""
            except Exception:  # noqa: BLE001  a style id the styles part does not define
                st = ""
            if st.startswith("Heading"):
                lvl = re.sub(r"\D", "", st) or "1"
                out.append("#" * min(6, int(lvl) + 1) + " " + (f"{mark[0]} " if mark and mark[0] != "-" else "") + t)
            elif mark:
                out.append(f"{'   ' * mark[1]}{mark[0]} {t}")
            elif st.startswith("List") or st.startswith("Bullet"):
                out.append("- " + t)
            else:
                out.append(t)
        elif tag == _W + "tbl":
            out.append(_md_table([[_paras_text(c._tc) for c in row.cells] for row in Table(child, d).rows]))
        elif tag in (_W + "sdt", _W + "customXml"):          # content controls: a table of contents, a form field
            content = child.find(_W + "sdtContent") if tag == _W + "sdt" else child
            if content is not None:
                _docx_blocks(content, d, out, numbers)
        elif tag == _W + "altChunk":
            out.append(_chunk(child, d))


def _chunk(el, d) -> str:
    """A whole document put into this one as it was (a web page, a mail, a Word or RTF file): a contract tool writes its text that way,
    and the body around it is empty. Word turns it into paragraphs when it saves."""
    import tempfile
    name = "a part"
    try:
        rel = d.part.rels[el.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")]
        name = Path(rel.target_ref).name
        if rel.is_external:
            return f"[A part of this document is kept in another file, {name}, and is not here.]"
        blob = rel.target_part.blob
        with tempfile.TemporaryDirectory(prefix="meshpool-chunk-", ignore_cleanup_errors=True) as tmp:
            q = Path(tmp) / ("chunk" + (Path(name).suffix.lower() or ".htm"))
            q.write_bytes(blob)
            real = MORE.content(q)
            if real and real != ".txt" and real != MORE._same(q.suffix):
                q = q.rename(q.with_suffix(real))
            if q.suffix == ".mht" or q.suffix == ".mhtml":
                q = q.rename(q.with_suffix(".eml"))             # packed as a mail is
            text = _read(q, MAX, None, None, "auto", "never")
        if not isinstance(text, Unread) and (text := text.removeprefix(f"# {q.name}").strip()):
            return text
    except Exception as e:  # noqa: BLE001 - the rest of the document stands, and the hole in it is said
        swallowed(e, "docread._chunk")
    return f"[A part of this document, {name}, could not be read here. In Word, save the document again as .docx to get its text.]"


def _docx_notes(p: Path) -> list[str]:
    """Footnotes and endnotes, which python-docx does not read: "[^1] text" lines under their own headings."""
    from lxml import etree
    out = []
    try:
        with zipfile.ZipFile(str(p)) as z:
            names = set(z.namelist())
            for part, kind, title in (("word/footnotes.xml", "footnote", "Footnotes"),
                                      ("word/endnotes.xml", "endnote", "Endnotes")):
                if part not in names:
                    continue
                root = etree.fromstring(z.read(part), etree.XMLParser(resolve_entities=False, no_network=True))
                rows = []
                for n in root.iter(_W + kind):
                    if n.get(_W + "type") in ("separator", "continuationSeparator", "continuationNotice"):
                        continue
                    t = _paras_text(n)
                    if t:
                        rows.append(f"[^{n.get(_W + 'id')}] {t}")
                if rows:
                    out.append(f"\n## {title}\n" + "\n".join(rows))
    except Exception:  # noqa: BLE001  notes are extra: a damaged part never fails the read
        return []
    return out


_OTHER_MAIN = re.compile(rb"application/vnd\.(?:openxmlformats-officedocument\.(?:wordprocessingml\.template|presentationml\.(?:template|"
                         rb"slideshow))|ms-word\.\w+\.macroEnabled\w*|ms-powerpoint\.(?:template|slideshow)\.macroEnabled\w*)\.main")


def _inner_parts(z: zipfile.ZipFile) -> list[bytes]:
    """The names of the parts that are whole documents put into this one."""
    import posixpath
    out = []
    for n in z.namelist():
        if re.fullmatch(r"word/_rels/[^/]+\.rels", n):
            for tag in re.findall(rb"<(?:\w+:)?Relationship\b[^>]*/aFChunk[\"'][^>]*>", z.read(n)):
                at = re.search(rb"\bTarget=[\"']([^\"']+)", tag)
                if at and not re.search(rb"TargetMode=[\"']External", tag):
                    out.append(posixpath.normpath(posixpath.join(b"/word", at[1])))
    return list(dict.fromkeys(out))


def _main(p: Path):
    """What python-docx and python-pptx open. They refuse a template (.dotx, .potx), a slide show (.ppsx) and a Word file
    with macros (.docm) by the type written inside, whatever the name, though the parts are the same: those are opened
    from memory as the plain document. So is one with a whole Word file put into it (altChunk): that part has the type of a main
    document, and python-docx took the zip for its XML and the file for a damaged one. No macro runs here."""
    with zipfile.ZipFile(p) as z:
        types = z.read("[Content_Types].xml") if "[Content_Types].xml" in z.namelist() else b""
        inner = _inner_parts(z)
    if not _OTHER_MAIN.search(types) and not inner:
        return str(p)
    out = io.BytesIO()
    with zipfile.ZipFile(p) as z, zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as new:
        for i in z.infolist():
            data = z.read(i)
            if i.filename == "[Content_Types].xml":
                data = _OTHER_MAIN.sub(lambda m: b"application/vnd.openxmlformats-officedocument." + (
                    b"wordprocessingml.document" if b"word" in m[0] else b"presentationml.presentation") + b".main", data)
                for name in inner:                               # its bytes are read by _chunk, whatever type it is said to have
                    data = re.sub(rb"<(?:\w+:)?Override\b[^>]*PartName=[\"']" + re.escape(name) + rb"[\"'][^>]*?(?:/>|>\s*</(?:\w+:)?Override>)", b"", data, flags=re.I)
                    data = re.sub(rb"(</((?:\w+:)?)Types>)", lambda m, n=name: b"<" + m[2] + b'Override PartName="' + n + b'" ContentType="application/octet-stream"/>' + m[1], data)
            new.writestr(i.filename, data)
    out.seek(0)
    return out


CHANGES = 200                              # tracked changes and comments listed


def _docx_changes(d) -> list[str]:
    """Each tracked change: who, when, what and in which sentence. The text itself reads as if all were accepted, so a word
    somebody struck out ("30 days") was nowhere to be seen."""
    said = {"ins": "added", "del": "deleted", "moveFrom": "moved away"}
    rows: list = []
    parts = [d.element.body] + [x._element for s in d.sections for x in (s.header, s.footer) if not x.is_linked_to_previous]
    for root in parts:
        before = None
        for e in root.iter(*(_W + k for k in said)):
            if e.getparent().tag in (_W + "rPr", _W + "trPr"):
                continue                               # the mark of a paragraph or a table row; its words have marks of their own
            kind = e.tag[len(_W):]
            text = _w_text(e) if kind == "ins" else "".join(t.text or "" for t in e.iter(_W + "t", _W + "delText"))
            if not text.strip():
                continue
            who = (kind, e.get(_W + "author") or "", (e.get(_W + "date") or "")[:10])
            para = next(e.iterancestors(_W + "p"), None)
            if rows and before is not None and before is e.getprevious() and rows[-1][0] == who:
                rows[-1][1] += text                    # one change cut into pieces by its formats
            else:
                rows.append([who, text, "" if para is None else " ".join(_w_text(para).split())])
            before = e
    if not rows:
        return []
    out = []
    for (kind, name, day), text, line in rows[:CHANGES]:
        text = " ".join(text.split())
        near = "" if not line or line == text else f", in \"{_near(line, text if kind == 'ins' else '')}\""
        out.append(f"- {name or 'Somebody'}{f' ({day})' if day else ''} {said[kind]} \"{text[:300]}{'...' if len(text) > 300 else ''}\"{near}")
    if len(rows) > CHANGES:
        out.append(f"- ... and {len(rows) - CHANGES} more")
    return ["\n## Tracked changes\n" + "\n".join(out)]


def _near(line: str, text: str, room: int = 140) -> str:
    """The part of a paragraph around these words."""
    if len(line) <= room:
        return line
    at = max(0, line.find(text)) if text else 0
    a = max(0, at - room // 3)
    return ("..." if a else "") + line[a:a + room].strip() + ("..." if a + room < len(line) else "")


def _docx_comments(d) -> list[str]:
    """Each comment with its author and the words it stands beside; a reply and a resolved one are named as that."""
    found = list(d.comments) if hasattr(d, "comments") else []
    if not found:
        return []
    beside: dict = {}
    on: set = set()
    for e in d.element.body.iter():
        if e.tag == _W + "commentRangeStart":
            on.add(e.get(_W + "id"))
            beside.setdefault(e.get(_W + "id"), [])
        elif e.tag == _W + "commentRangeEnd":
            on.discard(e.get(_W + "id"))
        elif e.tag == _W + "t" and on:
            for i in on:
                beside[i].append(e.text or "")
        elif e.tag == _W + "p" and on:
            for i in on:
                beside[i].append(" ")
    state: dict = {}
    for r in d.part.rels.values():
        if r.reltype.endswith("/commentsExtended") and not r.is_external:
            from lxml import etree
            for x in etree.fromstring(r.target_part.blob, etree.XMLParser(resolve_entities=False, no_network=True)):
                a = {k.rpartition("}")[2]: v for k, v in x.attrib.items()}
                state[a.get("paraId")] = (a.get("done") in ("1", "true"), bool(a.get("paraIdParent")))
    out = []
    for c in found[:CHANGES]:
        ids = [next((v for k, v in p.attrib.items() if k.endswith("}paraId")), None) for p in c._comment_elm.iter(_W + "p")]
        done, reply = next((state[i] for i in reversed(ids) if i in state), (False, False))
        words = " ".join("".join(beside.get(str(c.comment_id), [])).split())
        head = (c.author or "") + (" (resolved)" if done else "")
        where = "" if not words else f"on \"{_near(words, '', 100)}\""
        lead = ", ".join(x for x in (head.strip() + (" replied" if reply and c.author else ""), where) if x)
        out.append(f"- {lead}: {c.text}" if lead else f"- {c.text}")
    if len(found) > CHANGES:
        out.append(f"- ... and {len(found) - CHANGES} more")
    return ["\n## Comments\n" + "\n".join(out)]


def _docx(p: Path, ocr_mode: str = "auto") -> str:
    import docx
    d = docx.Document(_main(p))
    out = [f"# {p.name}"]
    _docx_blocks(d.element.body, d, out)
    revs = [sum(1 for e in d.element.body.iter(_W + t) if e.getparent().tag != _W + "rPr") for t in ("ins", "del")]
    shown = set()
    for s in d.sections:                    # every section's header and footer (a linked one is the same text)
        for label, part in (("header", s.header), ("footer", s.footer), ("first page header", s.first_page_header),
                            ("first page footer", s.first_page_footer), ("even page header", s.even_page_header),
                            ("even page footer", s.even_page_footer)):
            if part.is_linked_to_previous:
                continue
            t = _paras_text(part._element)
            if t and (label, t) not in shown:
                shown.add((label, t))
                out.append(f"[{label}] {t}")
    out += _docx_notes(p)
    if revs[0] or revs[1]:
        out.append(f"[tracked changes: {revs[0]} insertion(s) and {revs[1]} deletion(s) not yet accepted; the text "
                   "above reads as if they were accepted]")
    try:
        out += _docx_changes(d)
    except Exception as _e:  # noqa: BLE001 - the text and the count stand without them
        swallowed(_e, "docread._docx_changes")
    blobs = [(Path(r.target_ref).name, r.target_part.blob) for r in d.part.rels.values()
             if "image" in r.reltype and not r.is_external]
    out += _picture_text(blobs, ocr_mode)
    try:
        out += _docx_comments(d)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "docread._docx")
    return "\n\n".join(out)


def _num(v) -> str:
    """A cell or chart value as text. Floats keep their full precision (15 significant digits, so 15432198.75 stays
    15432198.75 and 0.1 + 0.2 shows 0.3); whole numbers lose the trailing .0."""
    if isinstance(v, float) and not isinstance(v, bool):
        return f"{v:.15g}"
    return "" if v is None else str(v)


def _md_table(rows: list[list[str]], ends: dict[int, str] | None = None) -> str:
    """ends: {index of a row: what is said after it}, past its last cell, so that every cell keeps its column."""
    said = [(ends or {}).get(i, "") for i, r in enumerate(rows) if any(str(c).strip() for c in r)]
    rows = [[str(c).replace("|", "\\|").replace("\n", " ") for c in r] for r in rows if any(str(c).strip() for c in r)]
    if not rows:
        return ""
    w = max(len(r) for r in rows)
    rows = [r + [""] * (w - len(r)) for r in rows]
    return "\n".join(["| " + " | ".join(rows[0]) + " |" + said[0], "|" + "---|" * w]
                     + ["| " + " | ".join(r) + " |" + e for r, e in zip(rows[1:], said[1:])])


# ---------- PowerPoint ----------------------------------------------------------------------------------------------

def _pptx(p: Path, ocr_mode: str = "auto", pages: str | None = None) -> str:
    from pptx import Presentation
    prs = Presentation(_main(p))
    n_sl = len(prs.slides)
    want = set(_page_set(pages, n_sl, "slide", "presentation")) if pages else None
    out = [f"# {p.name}\n{n_sl} slides" + (f" (showing slides {pages})" if want is not None else "")]
    blobs = []
    for i, s in enumerate(prs.slides, 1):
        if want is not None and i - 1 not in want:
            continue
        lines = []
        try:
            title = s.shapes.title.text.strip() if s.shapes.title is not None and s.shapes.title.has_text_frame else ""
        except Exception:  # noqa: BLE001
            title = ""
        if not title:                              # a title drawn as a plain shape named "Title 1" (no placeholder)
            title = next((sh.text_frame.text.strip() for sh in s.shapes if str(sh.name).lower().startswith("title")
                          and getattr(sh, "has_text_frame", False) and sh.text_frame.text.strip()), "")
        for sh in s.shapes:
            lines += _shape_text(sh, title)
        notes = ""
        if s.has_notes_slide and s.notes_slide.notes_text_frame is not None:
            notes = s.notes_slide.notes_text_frame.text.strip()
        hidden = " [hidden slide: not shown in the slide show]" if s._element.get("show") in ("0", "false") else ""
        out.append(f"\n## Slide {i}: {title or '(no title)'}{hidden}\n" + "\n".join(lines)
                   + (f"\n[notes] {notes}" if notes else ""))
        for sh in s.shapes:
            if _stype(sh) == 13:
                try:
                    blobs.append((f"on slide {i}", sh.image.blob))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "docread._pptx")
    out += _picture_text(blobs, ocr_mode)
    return "\n".join(out)


def _stype(sh):
    """A shape's type, or None for one python-pptx cannot classify (a shape with no geometry, ink, an OLE object):
    shape_type raises NotImplementedError for those, and one such shape made the whole deck unreadable (Daniel,
    0.0.18: "unrecognized shape type", 2 of 7 slides seen)."""
    try:
        return sh.shape_type
    except Exception:  # noqa: BLE001
        return None


def _shape_text(sh, title: str) -> list[str]:
    try:
        return _shape_text1(sh, title)
    except Exception:  # noqa: BLE001 - an odd shape is skipped, never the slide
        return []


def _shape_text1(sh, title: str) -> list[str]:
    out = []
    if (_stype(sh) == 6 or sh._element.tag.endswith("}grpSp")) and hasattr(sh, "shapes"):          # group
        for x in sh.shapes:
            out += _shape_text(x, title)
        return out
    if getattr(sh, "has_text_frame", False) and sh.has_text_frame:
        for para in sh.text_frame.paragraphs:
            t = "".join(r.text for r in para.runs).strip()
            if t and t != title:
                out.append(("  " * para.level) + "- " + t)
    if getattr(sh, "has_table", False) and sh.has_table:
        out.append(_md_table([[c.text for c in row.cells] for row in sh.table.rows]))
    if getattr(sh, "has_chart", False) and sh.has_chart:
        ch = sh.chart
        try:
            cats = list(ch.plots[0].categories)
            from meshpool_harness.figures_match import shown_series
            series = [(s.name, list(s.values)) for s in shown_series(ch.plots[0])]
            rows = [["", *[str(c) for c in cats]]] + [[n, *[_num(v) for v in vals]]
                                                      for n, vals in series]
            out.append("[chart]\n" + _md_table(rows))
        except Exception:  # noqa: BLE001
            out.append("[chart]")
    if _stype(sh) == 13:
        out.append(f"[picture: {sh.name}]")
    return out


# ---------- Excel and CSV -----------------------------------------------------------------------------------------

def _xlsx(p: Path, sheet: str | None = None, rows: int = 200) -> str:
    from meshpool_harness import odd_sheets, xl_open
    if what := odd_sheets.kind(p):
        return odd_sheets.read(p, what, rows)
    vals = xl_open.open_rows(p, data_only=True)
    if not vals.sheetnames:                        # "Strict Open XML": openpyxl finds no sheet, and it is not empty
        vals.close()
        with odd_sheets.through_libreoffice(p) as made:
            text = _xlsx(made, sheet, rows)
        return f"# {p.name}\n{NOT_EMPTY}\n{text.partition(chr(10))[2]}"
    forms = None
    try:
        try:
            forms = xl_open.open_rows(p, sized=False)
            xl_open.same_sizes(forms, vals)
        except Exception:  # noqa: BLE001
            forms = None
        return _xlsx_text(p, vals, forms, sheet, rows)
    finally:
        for wb in (vals, forms):
            if wb is not None:
                try:
                    wb.close()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "docread._xlsx")


NOT_EMPTY = ("[This workbook is in a form meshpool's reader does not know (Strict Open XML), so it was read through "
             "LibreOffice.]")


def _sheet_state(ws) -> str:
    st = getattr(ws, "sheet_state", "visible") or "visible"
    return {"hidden": "hidden", "veryHidden": "very hidden"}.get(st, "")


def _xlsx_text(p: Path, vals, forms, sheet: str | None, rows: int) -> str:
    from meshpool_harness import sheet_notes as SN, xl_notes
    notes = _comments(p)
    book = _book(p, vals, forms)
    said = rows <= SHEET_ROWS                           # more rows are asked for by the search index only: it wants the words
    names = vals.sheetnames
    listed = [n + (f" ({_sheet_state(vals[n])})" if _sheet_state(vals[n]) else "") for n in names]
    out = [f"# {p.name}\nSheets: " + ", ".join(listed)]
    if sheet and sheet not in names:
        match = [n for n in names if n.strip().lower() == str(sheet).strip().lower()]
        if not match:
            return f"{p.name} has no sheet named {sheet!r}. Sheets: {', '.join(listed)}"
        sheet = match[0]
    unvalued, parts = 0, []
    for name in ([sheet] if sheet else names):
        ws = vals[name]
        if not hasattr(ws, "iter_rows"):            # a chart sheet: a chart on its own tab, no cells (it failed the read)
            out.append(f"\n## Chart sheet: {name} (a chart, no cells)")
            continue
        try:
            fws = forms[name] if forms else None
        except KeyError:
            fws = None
        # read-only sheets saved without a <dimension> report max_row/max_column as None: count while reading
        size = f" ({ws.max_row} rows x {ws.max_column} columns)" if ws.max_row and ws.max_column else ""
        state = _sheet_state(ws)
        out.append(f"\n## Sheet: {name}{size}" + (f" [{state} sheet: not shown in Excel]" if state else ""))
        table, nform, more, seen = [], 0, False, xl_notes.Shown()
        frows = fws.iter_rows(max_row=rows) if fws is not None else None
        grid = SN.Grid(name)
        for r_i, row in enumerate(ws.iter_rows()):
            if r_i >= rows:
                more = True
                break
            frow = next(frows, None) if frows is not None else None
            cells = []
            for c_i, c in enumerate(row):
                f = frow[c_i].value if frow is not None and c_i < len(frow) else None
                f = getattr(f, "text", f)                       # a formula over several cells ({=SUM(...)})
                f = f if isinstance(f, str) and f.startswith("=") else None
                if said and (c.value is not None or f):
                    grid.put(r_i + 1, c_i + 1, c.value, f, getattr(c, "number_format", None))
                s = _num(c.value)
                if s:
                    s = seen.text(c, s)
                if f:
                    nform += 1
                    s = f"{s} [{f}]" if s else f"[{f}]"
                cells.append(s)
            table.append(cells)
        grid.whole = not more
        while table and not any(table[-1]):
            table.pop()
        marks = _marks(book, name) if said else SN.Marks()
        unvalued += marks.unvalued
        if not state and (marks.rows or SN.hidden_line(marks, grid)):
            parts.append(name)
        out += _sheet_lines(grid, book) + SN.empty_line(table) if said else []
        out.append(_md_table(table, {r - 1: SN.row_end(marks, r) for r in marks.rows if r <= len(table)}) if table else "(empty)")
        if more:
            total = f" of {ws.max_row}" if ws.max_row else ""
            out.append(f"[first {rows}{total} rows; ask for a sheet or use analyze_data for the rest]")
        if nform:
            out.append(f"[{nform} formulas shown in brackets after their values]")
        out += [x for x in (seen.line(), xl_notes.comment_lines(notes.get(name, []))) if x]
    out[1:1] = [x for x in (
        SN.never_calculated(unvalued) if unvalued else "", SN.MACROS if book.macros else "",
        # a long workbook is cut below: what is hidden far down is said here
        f"[Note: some rows or columns are hidden in {', '.join(parts[:20])}. Each sheet says which]"
        if parts and len(names) > 1 and sum(map(len, out)) > 6000 else "") if x]
    return "\n".join(out)


def _book(p: Path, vals, forms=None):
    from meshpool_harness import sheet_notes as SN
    try:
        return SN.Book(p, vals, forms)
    except Exception as e:  # noqa: BLE001 - the cells stand without what is said about them
        swallowed(e, "docread._book")
        return SN.Book(None, vals, forms)


def _marks(book, name: str):
    from meshpool_harness import sheet_notes as SN
    try:
        return book.marks(name)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "docread._marks")
        return SN.Marks()


def _sheet_lines(grid, book, within: tuple | None = None) -> list[str]:
    from meshpool_harness import sheet_notes as SN
    try:
        return SN.lines(grid, book, within)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "docread._sheet_lines")
        return []


def _comments(p: Path) -> dict:
    from meshpool_harness import xl_notes
    try:
        return xl_notes.comments(p)
    except Exception as e:  # noqa: BLE001 - the cells stand without them
        swallowed(e, "docread._comments")
        return {}


def split_refs(text: str) -> list[str]:
    """"'A, B'!A1:B2, C3; Model!D4" -> ["'A, B'!A1:B2", "C3", "Model!D4"]: commas and semicolons inside a quoted
    sheet name do not split."""
    return [x.strip() for x in re.findall(r"(?:'(?:[^']|'')*'|[^,;'])+", str(text or "")) if x.strip()]


def xlsx_range(p: Path, ref: str, sheet: str | None = None) -> str:
    """The values and formulas of one or more cell ranges of a workbook: "'5. Sensitivities'!A17:F24", "B4:D9" with
    `sheet`, several separated by commas. Values are the ones saved in the file (no recalculation here); a formula
    with no saved value says so. From the Edita run: the whole-sheet read was cut before table B, and the agent
    exported CSV files through LibreOffice to see it."""
    import openpyxl
    from meshpool_harness import xl_cells as XC
    try:
        forms = openpyxl.load_workbook(str(p), data_only=False)
    except (zipfile.BadZipFile, zlib.error, SyntaxError) as e:            # SyntaxError: every XML parser's own
        swallowed(e, "docread.xlsx_range")
        return MORE.damaged(p)
    if not forms.sheetnames:
        from meshpool_harness import odd_sheets
        with odd_sheets.through_libreoffice(p) as made:
            return xlsx_range(made, ref, sheet)
    vals = openpyxl.load_workbook(str(p), data_only=True)
    try:
        from meshpool_harness import xl_notes
        notes = _comments(p)
        book = _book(p, vals, forms)
        out = [f"# {p.name}"]
        uncached = 0
        for one in split_refs(ref):
            want, rng = XC.parse_ref(one, sheet)
            name = XC.match_sheet(forms.sheetnames, want) if want else forms.sheetnames[0]
            if name is None:
                out.append(f"\n{p.name} has no sheet named {want!r}. Sheets: {', '.join(forms.sheetnames)}")
                continue
            if not XC.is_range(rng):
                out.append(f"\n{one!r} is not a cell range: write it like 'Sheet name'!A17:F24 or B4.")
                continue
            fws, vws = forms[name], vals[name]
            if not hasattr(fws, "cell"):
                out.append(f"\n{name} is a chart sheet: it has no cells.")
                continue
            c0, r0, c1, r1 = XC.bounds(rng, fws.max_row, fws.max_column)
            for r in range(r0, r1 + 1):
                for c in range(c0, c1 + 1):
                    f = fws.cell(r, c).value
                    if isinstance(f, str) and f.startswith("=") and vws.cell(r, c).value is None:
                        uncached += 1
            label = f"{XC.quote_sheet(name)}!{XC.col_letter(c0)}{r0}:{XC.col_letter(c1)}{r1}"
            out.append(f"\n## {label} ({r1 - r0 + 1} rows x {c1 - c0 + 1} columns), values as saved in the file")
            out += _sheet_lines(_part_grid(name, fws, vws, r0, r1), book, (c0, r0, c1, r1))
            out.append(XC.range_text(fws, vws, rng))
            seen = xl_notes.Shown()
            for row in vws.iter_rows(min_row=r0, max_row=r1, min_col=c0, max_col=c1):
                for c in row:
                    if c.value is not None:
                        seen.text(c, _num(c.value))
            out += [x for x in (seen.line(), xl_notes.comment_lines(notes.get(name, []), (c0, r0, c1, r1))) if x]
        if uncached:
            out.append(f"\n[{uncached} formula cell(s) have no value saved in the file (written by code, not yet "
                       "calculated): recalc_and_read calculates them without changing the file]")
        return "\n".join(out)
    finally:
        for wb in (forms, vals):
            try:
                wb.close()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "docread.xlsx_range")


def _part_grid(name: str, fws, vws, r0: int, r1: int):
    """The rows of a range with the first ones of its sheet, where the title, the unit and the headings are."""
    from meshpool_harness import sheet_notes as SN
    grid = SN.Grid(name)
    for a, b in ((1, min(40, r0 - 1)), (r0, r1)):
        for row in fws.iter_rows(min_row=a, max_row=b) if b >= a else ():
            for c in row:
                if c.value is None:
                    continue
                f = getattr(c.value, "text", c.value)
                f = f if isinstance(f, str) and f.startswith("=") and c.data_type == "f" else None
                grid.put(c.row, c.column, vws.cell(c.row, c.column).value, f, c.number_format)
    return grid


def xlsx_sheet_ranges(p: Path, sheet: str) -> tuple[str, str]:
    """(the whole sheet as xlsx_range gives it, the sheet's sections): for a sheet too long for one tool result.
    A section starts at a row whose only text is a title in the first columns (e.g. "B. GROSS IRR: EXIT MULTIPLE vs
    ENTRY PRICE"); each is named with the range that holds it, to ask read_document or recalc_and_read for."""
    from meshpool_harness import xl_cells as XC, xl_open
    wb = xl_open.open_rows(p, sized=False)
    try:
        name = XC.match_sheet(wb.sheetnames, sheet)
        if name is None:
            raise KeyError(sheet)
        ws = wb[name]
        last_c = 1
        rows = []
        for r_i, row in enumerate(ws.iter_rows(values_only=True), start=1):
            filled = [i for i, v in enumerate(row, start=1) if v not in (None, "")]
            if filled:
                last_c = max(last_c, filled[-1])
            rows.append((r_i, row, filled))
        last_r = max((r for r, _, f in rows if f), default=1)
    finally:
        wb.close()
    titles = [(r, str(row[f[0] - 1]).strip()) for r, row, f in rows
              if len(f) == 1 and f[0] <= 2 and isinstance(row[f[0] - 1], str) and not str(row[f[0] - 1]).startswith("=")
              and len(str(row[f[0] - 1]).strip()) <= 120]
    sec = []
    q = XC.quote_sheet(name)
    for k, (r, t) in enumerate(titles[:25]):
        end = (titles[k + 1][0] - 1) if k + 1 < len(titles) else last_r
        sec.append(f"- {q}!A{r}:{XC.col_letter(last_c)}{end}  {t[:90]}")
    guide = (f"Sections of {q} (rows 1-{last_r}, columns A-{XC.col_letter(last_c)}); read one with range=:\n"
             + "\n".join(sec)) if sec else ""
    return xlsx_range(p, f"{q}!A1:{XC.col_letter(last_c)}{last_r}"), guide


def _xls(p: Path, sheet: str | None = None, rows: int = 200) -> str:
    from meshpool_harness import odd_sheets
    what = odd_sheets.kind(p)
    if what == "zip":
        import shutil
        import tempfile
        with tempfile.TemporaryDirectory(prefix="meshpool-sheets-") as tmp:
            text = _xlsx(Path(shutil.copy(p, Path(tmp) / (p.stem + ".xlsx"))), sheet, rows)
        return f"# {p.name}\n[This .xls file is really {odd_sheets.WORDS[what]}.]\n{text.partition(chr(10))[2]}"
    if what:
        return odd_sheets.read(p, what, rows)
    import xlrd
    from meshpool_harness import sheet_notes as SN
    try:
        wb = xlrd.open_workbook(str(p), formatting_info=True)        # which rows and columns are hidden, what is merged
    except Exception as e:  # noqa: BLE001 - an odd style table: the values are read without it
        swallowed(e, "docread._xls")
        wb = xlrd.open_workbook(str(p))
    book = SN.Book()
    book.names, book.hidden = wb.sheet_names(), {s.name for s in wb.sheets() if s.visibility}
    hidden = {s.name: {1: "hidden", 2: "very hidden"}.get(s.visibility, "") for s in wb.sheets()}
    listed = [n + (f" ({hidden[n]})" if hidden.get(n) else "") for n in wb.sheet_names()]
    out = [f"# {p.name}\nSheets: " + ", ".join(listed)]
    if sheet and sheet not in wb.sheet_names():
        return f"{p.name} has no sheet named {sheet!r}. Sheets: {', '.join(listed)}"
    for name in ([sheet] if sheet else wb.sheet_names()):
        sh = wb.sheet_by_name(name)
        out.append(f"\n## Sheet: {name} ({sh.nrows} rows x {sh.ncols} columns)"
                   + (f" [{hidden[name]} sheet: not shown in Excel]" if hidden.get(name) else ""))
        try:
            marks = book._marks[name] = SN.from_xls(sh)
        except Exception as e:  # noqa: BLE001
            swallowed(e, "docread._xls")
            marks = book._marks[name] = SN.Marks()
        grid, table = SN.Grid(name), []
        for r in range(min(rows, sh.nrows)):
            table.append([])
            for c in range(sh.row_len(r)):
                v = _xls_value(sh, r, c, wb.datemode)
                grid.put(r + 1, c + 1, v, None, _xls_format(wb, sh, r, c))
                table[-1].append(str(v))
        out += _sheet_lines(grid, book) + SN.empty_line(table)
        out.append(_md_table(table, {r - 1: SN.row_end(marks, r) for r in marks.rows}) or "(empty)")
        if sh.nrows > rows:
            out.append(f"[first {rows} of {sh.nrows} rows; ask for a sheet or use analyze_data for the rest]")
    return "\n".join(out)


def _xls_value(sh, r: int, c: int, datemode: int):
    """A cell of an old workbook: a date was read as the days since 1900 (46027.0), an error as its number."""
    import xlrd
    v, kind = sh.cell_value(r, c), sh.cell_type(r, c)
    if kind == xlrd.XL_CELL_DATE:
        try:
            when = xlrd.xldate_as_datetime(v, datemode)
            return when.time() if v < 1 else when
        except (ValueError, OverflowError, xlrd.XLDateError):
            return v
    if kind == xlrd.XL_CELL_ERROR:
        return xlrd.error_text_from_code.get(v, "#ERROR")
    return bool(v) if kind == xlrd.XL_CELL_BOOLEAN else v


def _xls_format(wb, sh, r: int, c: int) -> str:
    try:
        return wb.format_map[wb.xf_list[sh.cell_xf_index(r, c)].format_key].format_str
    except Exception:  # noqa: BLE001 - opened without its formats
        return ""


_BOMS = ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe\x00\x00", "utf-32-le"), (b"\x00\x00\xfe\xff", "utf-32-be"),
         (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be"))
_DECLARED = re.compile(rb"""^\s*<\?xml[^>]{0,200}?encoding\s*=\s*["']([\w.:-]+)|<meta[^>]{0,200}?charset\s*=\s*["']?([\w.:-]+)""", re.I)


def encoding_of(raw: bytes, cut: bool = False) -> tuple[str, bytes]:
    """(encoding, byte-order mark) of a text file, whatever program wrote it: a BOM names the encoding (Excel's
    "Unicode text" is UTF-16), else UTF-8, else UTF-16 without a BOM, else the one an XML or HTML file or a script declares, else
    Windows-1256 when the letters read as Arabic words, else UTF-8 again when only some bytes are damaged (_utf8_mostly),
    else Windows-1252 (Excel on Windows: euro sign, curly quotes, accents). That last one is a guess: Russian, Czech or
    Japanese text in an old encoding ends there too, so nothing may be rewritten on the strength of it."""
    for bom, enc in _BOMS:
        if raw.startswith(bom):
            return enc, bom
    # UTF-16 with no byte-order mark first: NUL bytes are valid UTF-8, so plain ASCII text saved as UTF-16 "decoded"
    # as UTF-8 with a NUL after every letter (review, 0.0.18)
    head = raw[:4000]
    if len(head) >= 4 and head[1::2].count(0) > len(head) // 4 and head[0::2].count(0) < len(head) // 20:
        return "utf-16-le", b""
    if len(head) >= 4 and head[0::2].count(0) > len(head) // 4 and head[1::2].count(0) < len(head) // 20:
        return "utf-16-be", b""
    try:
        raw.decode("utf-8")
        return "utf-8", b""
    except UnicodeDecodeError as err:
        e = err
        if cut and e.start >= len(raw) - 3 and e.reason == "unexpected end of data":
            return "utf-8", b""
        near = raw[max(0, e.start - 200_000):e.start + 200_000]          # a long log is judged around its first bad byte
    from meshpool_harness import text_guess as TG
    mostly = _utf8_mostly(near, 10)                                      # a page can say one thing and be another
    line = None if mostly else TG.coding_line(raw[:2048].decode("latin-1"))
    if line:                                                             # a script names it in a comment: used where it fits
        name = TG.fits(line, raw, e.start)
        if name:
            return name, b""
    said = None if mostly or line else _DECLARED.search(raw[:2048])
    if said:
        name = TG.codec(next(g for g in said.groups() if g).decode("ascii", "replace"), page=bool(said.group(2)))
        if name == "cp1252" and set(raw) & {0x81, 0x8D, 0x8F, 0x90, 0x9D}:        # bytes that encoding has no sign for
            name = "iso8859-1"
        if name and not name.startswith("utf") and name not in TG.NOT_TEXT:
            return name, b""
    return ("cp1256" if _arabic(near) else "utf-8" if _utf8_mostly(near) else "cp1252"), b""


def _utf8_mostly(raw: bytes, times: int = 1) -> bool:
    """UTF-8 text with some bytes that are not (a log cut in the middle of a letter, two programs writing to one file):
    at least as many real UTF-8 letters as stray bytes (or so many times more). The ranges left out hold no everyday letters, but a capital
    with an accent before a closing quote in Windows-1252 has the same bytes (the ß and the quote of "Spaß")."""
    text = raw.decode("utf-8", errors="surrogateescape")
    stray = len(re.findall("[\udc80-\udcff]", text))
    letters = len(re.findall("[^\x00-\x7f\u0180-\u02ff\u0700-\u07ff\ud800-\udfff]", text))
    return 0 < letters >= stray * times


def _arabic(raw: bytes) -> bool:
    """Bytes that are Windows-1256: read that way, the letters that are not plain Latin are Arabic and stand next to
    each other in words (an umlaut or an accent in a Western file stands alone). Everyday letters such as lam, mim and
    waw must be among them: Russian capitals, and Russian in KOI8, read as Arabic letters too, but never as those."""
    text = raw.decode("cp1256", errors="replace")
    odd = [c for c in text if ord(c) > 127 and c.isalpha()]
    arabic = sum("\u0600" <= c <= "\u06ff" for c in odd)
    paired = sum(len(m) for m in re.findall("[\u0620-\u064a]{2,}", text))
    common = sum(c in "\u0644\u0645\u0646\u0647\u0648\u0649\u064a" for c in odd)
    return arabic >= 4 and arabic >= 0.95 * len(odd) and paired >= 0.7 * arabic and common >= 0.1 * arabic


def decode_text(raw: bytes, cut: bool = False) -> str:
    """Bytes of a text file as text (encoding_of). cut: raw is only the start of the file, so a character split at the
    end is dropped."""
    enc, bom = encoding_of(raw, cut)
    body = raw[len(bom):]
    if enc.startswith("utf-16"):
        body = body[:len(body) - len(body) % 2]
    text = body.decode(enc, errors="replace")
    return text.rstrip("\ufffd") if cut and enc == "utf-8" else text


def sniff_delimiter(text: str, default: str = ",") -> str:
    """The delimiter of a CSV sample (comma, semicolon, tab or bar), else default."""
    from meshpool_harness import csv_shape
    return csv_shape.separator(text)[0] if text.strip() else default


def _table_lines(data: list) -> list[str]:
    from meshpool_harness import sheet_notes as SN
    try:
        return SN.table_lines(data)
    except Exception as e:  # noqa: BLE001 - the rows stand without what is said about them
        swallowed(e, "docread._table_lines")
        return []


def _csv(p: Path, rows: int = 300) -> str:
    from meshpool_harness import csv_shape, sheet_notes
    size = p.stat().st_size
    with open(p, "rb") as fh:                      # only the start of a big file, never all of it
        raw = decode_text(fh.read(5_000_000), cut=size > 5_000_000)
    if size > 5_000_000 and "\n" in raw:
        raw = raw[:raw.rfind("\n") + 1]             # the last line is cut in the middle, a quote in it with it
    delim = "\t" if p.suffix.lower() == ".tsv" and "\t" in raw else sniff_delimiter(raw)
    csv.field_size_limit(min(sys.maxsize, 2**31 - 1))     # a huge cell must not fail the whole file
    data, said = csv_shape.table(csv_shape.without_sep_line(raw), delim)
    cut = p.stat().st_size > 5_000_000
    said += _table_lines(data) + sheet_notes.empty_line(data[:rows])
    out = (f"# {p.name}\n{'at least ' if cut else ''}{len(data)} rows x {max((len(r) for r in data), default=0)} columns\n"
           + "".join(x + "\n" for x in said) + "\n" + _md_table(data[:rows]))
    if len(data) > rows:
        out += f"\n[first {rows} of {len(data)} rows; use analyze_data for the full file]"
    if p.stat().st_size > 5_000_000:
        out += "\n[only the first 5 MB of this file were read; use analyze_data for the full file]"
    return out


# ---------- Power BI --------------------------------------------------------------------------------------------------

def _pbix(p: Path) -> str:
    out = [f"# {p.name}"]
    with zipfile.ZipFile(str(p)) as z:
        names = z.namelist()
        lay = next((n for n in names if n.lower() == "report/layout"), None)
        if lay:
            try:
                L = json.loads(z.read(lay).decode("utf-16-le", errors="replace").lstrip("\ufeff"))
                out.append(f"\n## Report: {len(L.get('sections') or [])} pages")
                for sec in L.get("sections") or []:
                    out.append(f"\n### Page: {sec.get('displayName', sec.get('name'))}")
                    for vc in sec.get("visualContainers") or []:
                        try:
                            cfg = json.loads(vc.get("config") or "{}")
                            sv = cfg.get("singleVisual") or {}
                            vt = sv.get("visualType", "visual")
                            fields = []
                            for role, proj in (sv.get("projections") or {}).items():
                                fields += [f"{role}: {x.get('queryRef')}" for x in proj]
                            title = ""
                            for o in ((sv.get("vcObjects") or {}).get("title") or []):
                                t = (((o.get("properties") or {}).get("text") or {}).get("expr") or {}).get("Literal", {})
                                title = str(t.get("Value", "")).strip("'")
                            out.append(f"- {vt}" + (f" \"{title}\"" if title else "") + (f": {'; '.join(fields)}" if fields else ""))
                        except ValueError:
                            continue
            except ValueError:
                out.append("(the report layout could not be read)")
        schema = next((n for n in names if n.lower() == "datamodelschema"), None)
        if schema:                                  # .pbit templates keep the model as JSON
            try:
                M = json.loads(z.read(schema).decode("utf-16-le", errors="replace").lstrip("\ufeff"))
                out.append(_model_from_schema(M.get("model") or {}))
            except ValueError:
                pass
    if p.suffix.lower() == ".pbix":
        try:
            out.append(_model_from_pbixray(p))
        except ImportError:
            out.append("\n(The data model needs the pbixray library, which is not in this install.)")
        except Exception as e:  # noqa: BLE001
            out.append(f"\n(The data model could not be decoded: {type(e).__name__}: {e})")
    return "\n".join(out)


def _model_from_schema(m: dict) -> str:
    out = ["\n## Data model"]
    for t in m.get("tables") or []:
        cols = [c.get("name") for c in t.get("columns") or [] if not str(c.get("name", "")).startswith("RowNumber")]
        out.append(f"\n### Table: {t.get('name')}\nColumns: {', '.join(cols)}")
        for ms in t.get("measures") or []:
            expr = ms.get("expression")
            expr = "\n".join(expr) if isinstance(expr, list) else expr
            out.append(f"- Measure {ms.get('name')} = {expr}")
    rels = m.get("relationships") or []
    if rels:
        out.append("\n### Relationships\n" + "\n".join(f"- {r.get('fromTable')}[{r.get('fromColumn')}] -> "
                                                       f"{r.get('toTable')}[{r.get('toColumn')}]" for r in rels))
    return "\n".join(out)


def _model_from_pbixray(p: Path, rows: int = 20) -> str:
    from pbixray import PBIXRay
    m = PBIXRay(str(p))
    out = ["\n## Data model"]
    try:
        out.append(f"Size: {m.size / 1e6:.1f} MB, tables: {', '.join(map(str, m.tables))}")
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "docread._model_from_pbixray")
    sch = getattr(m, "schema", None)
    if sch is not None and len(sch):
        out.append("\n### Columns\n" + _md_table([list(map(str, sch.columns))] + sch.head(400).astype(str).values.tolist()))
    for attr, title in (("dax_measures", "DAX measures"), ("dax_columns", "Calculated columns"),
                        ("relationships", "Relationships"), ("power_query", "Power Query (M)")):
        try:
            df = getattr(m, attr)
        except Exception:  # noqa: BLE001
            continue
        if df is None or not len(df):
            continue
        out.append(f"\n### {title}")
        for rec in df.to_dict("records")[:200]:
            out.append("- " + "; ".join(f"{k}: {v}" for k, v in rec.items() if v is not None and str(v) != "nan"))
    for t in list(m.tables)[:12]:
        try:
            df = m.get_table(t)
            out.append(f"\n### Sample of {t} ({len(df)} rows)\n" + _md_table([list(map(str, df.columns))] +
                                                                           df.head(rows).astype(str).values.tolist()))
        except Exception:  # noqa: BLE001
            continue
    return "\n".join(out)


# ---------- other formats -----------------------------------------------------------------------------------------

def _xml_text(data: bytes) -> str:
    t = re.sub(rb"<text:(p|h)[^>]*>", b"\n", data)
    t = re.sub(rb"<table:table-row[^>]*>", b"\n", t)
    t = re.sub(rb"<table:table-cell[^>]*>", b" | ", t)
    end = t.rfind(b">") + 1
    t = re.sub(rb"<[^>]+>", b"", t[:end]) + t[end:]
    import html
    return html.unescape(t.decode("utf-8", errors="replace"))


def _odf(p: Path) -> str:
    with zipfile.ZipFile(str(p)) as z:
        return f"# {p.name}\n" + re.sub(r"\n{3,}", "\n\n", _xml_text(z.read("content.xml"))).strip()


_ODS = {f"{{urn:oasis:names:tc:opendocument:xmlns:{k}:1.0}}": k for k in ("table", "office", "text")}
_ODS_REF = re.compile(r"\[\$?(?:'((?:[^']|'')+)'|([^\[\].:']*))\.(\$?[A-Z]+\$?\d+)(?::[^\[\].]*\.(\$?[A-Z]+\$?\d+))?\]")


def _ods_name(tag: str) -> str:
    ns, _, name = tag.rpartition("}")
    return f"{_ODS[ns + '}']}:{name}" if ns + "}" in _ODS else ""


def _ods_text(e) -> str:
    """The words of a cell, without its comment."""
    out = []

    def walk(x):
        k = _ods_name(x.tag)
        if k == "office:annotation":
            return
        out.append({"text:s": " " * min(100, int(x.get(x.tag[:-1] + "c") or 1)), "text:tab": "\t", "text:line-break": "\n"}.get(k, "") if k != "text:p" or not out else "\n")
        out.append(x.text or "")
        for y in x:
            walk(y)
            out.append(y.tail or "")
    for x in e:
        if _ods_name(x.tag).startswith("text:"):
            walk(x)
    return "".join(out).strip()


def _ods_value(a: dict, text: str):
    """A number as a number, a date as it is stored, everything else as it is shown."""
    kind = a.get("office:value-type")
    if kind == "float" and re.fullmatch(r"-?[\d.]+(?:[eE][-+]?\d+)?", a.get("office:value") or ""):
        v = float(a["office:value"])
        return int(v) if v.is_integer() and abs(v) < 1e15 else v
    return (a.get("office:date-value") or text).removesuffix("T00:00:00") if kind == "date" else text


def _ods(p: Path, sheet: str | None = None, rows: int = 200) -> str:
    """An OpenDocument workbook, said the way _xls says an Excel one. A run of equal cells is stored once with a count: read once,
    "999, 0, 0, 0" came as "999 | 0" and every column after it stood under the wrong heading."""
    from xml.etree import ElementTree

    from meshpool_harness import sheet_notes as SN
    book, sheets, hidden_styles = SN.Book(), [], set()
    with zipfile.ZipFile(str(p)) as z, z.open("content.xml") as src:
        this = None
        for when, e in ElementTree.iterparse(src, ("start", "end")):
            k = _ods_name(e.tag)
            if not k.startswith("table:") and not e.tag.endswith("}style"):
                continue
            a = {_ods_name(x) or x.rpartition("}")[2]: v for x, v in e.attrib.items()}
            if when == "end" and e.tag.endswith("}style"):
                if any(x.tag.endswith("}table-properties") and _ods_name(y).endswith(":display") and v == "false" for x in e for y, v in x.attrib.items()):
                    hidden_styles.add(a.get("name"))
            elif when == "start" and k == "table:table" and this is None:
                this = SN.Grid(a.get("table:name") or f"Sheet{len(sheets) + 1}")
                this.table, this.n, this.width, this.col, this.depth = [], 0, 0, 0, 0
                marks = book._marks[this.name] = SN.Marks()
                sheets.append(this)
                book.names.append(this.name)
                if a.get("table:style-name") in hidden_styles or a.get("table:display") == "false":
                    book.hidden.add(this.name)
            elif this is None:
                continue
            elif when == "start" and k in ("table:table-row-group", "table:table-column-group"):
                this.depth += 1
            elif when == "end" and k in ("table:table-row-group", "table:table-column-group"):
                this.depth -= 1
            elif when == "end" and k == "table:table-column":
                n = int(a.get("table:number-columns-repeated") or 1)
                if a.get("table:visibility") in ("collapse", "filter"):
                    marks.cols.update({this.col + i: "group" if this.depth else "" for i in range(1, min(n, 1000) + 1)})
                this.col += n
            elif when == "end" and k == "table:table-row":
                _ods_row(e, a, this, marks, rows)
                e.clear()
            elif when == "end" and k == "table:table":
                marks.cols = {c: v for c, v in marks.cols.items() if c <= this.width}
                this = None
                e.clear()
    if not sheets:
        raise ValueError("no table in it")
    said = {n: "hidden" for n in book.hidden}
    listed = [n + (" (hidden)" if n in said else "") for n in book.names]
    if sheet and sheet not in book.names:
        return f"{p.name} has no sheet named {sheet!r}. Sheets: {', '.join(listed)}"
    out = [f"# {p.name}\nSheets: " + ", ".join(listed)]
    for g in sheets:
        if sheet and g.name != sheet:
            continue
        marks = book._marks[g.name]
        out.append(f"\n## Sheet: {g.name} ({g.n} rows x {g.width} columns)" + (" [hidden sheet: not shown in Excel]" if g.name in said else ""))
        g.whole = g.n <= rows
        out += _sheet_lines(g, book) + SN.empty_line(g.table)
        out.append(_md_table(g.table, {r - 1: SN.row_end(marks, r) for r in marks.rows}) or "(empty)")
        if g.n > rows:
            out.append(f"[first {rows} of {g.n} rows; ask for a sheet or use analyze_data for the rest]")
    return "\n".join(out)


def _ods_row(e, a: dict, g, marks, rows: int) -> None:
    """One stored row, which may stand for many: its cells go into the grid under their own numbers."""
    from meshpool_harness import sheet_notes as SN
    cells, c = [], 0
    for x in e:
        k = _ods_name(x.tag)
        if k not in ("table:table-cell", "table:covered-table-cell"):
            continue
        at = {_ods_name(y): v for y, v in x.attrib.items()}
        n = int(at.get("table:number-columns-repeated") or 1)
        v = _ods_value(at, _ods_text(x))
        form = _ODS_REF.sub(lambda m: (f"'{m[1]}'!" if m[1] else f"{m[2].lstrip('$')}!" if m[2] else "") + m[3] + (f":{m[4]}" if m[4] else ""),
                            (at.get("table:formula") or "").partition(":")[2]).replace(";", ",")
        if v not in (None, "") or form:
            cells += [(c + i, v, form) for i in range(1, min(n, 1000) + 1)]
        wide, high = int(at.get("table:number-columns-spanned") or 1), int(at.get("table:number-rows-spanned") or 1)
        if (wide > 1 or high > 1) and len(marks.merges) < 5000:
            marks.merges.append((c + 1, g.n + 1, c + wide, g.n + high))
        c += n
    times, off = int(a.get("table:number-rows-repeated") or 1), a.get("table:visibility") in ("collapse", "filter")
    if not cells:
        g.blank = getattr(g, "blank", 0) + times                 # the empty rows to the end of the sheet are no rows
        return
    empty, g.blank = getattr(g, "blank", 0), 0
    g.n += empty
    g.table += [[] for _ in range(min(empty, max(0, rows - len(g.table))))]
    g.width = max(g.width, cells[-1][0])
    for i in range(min(times, 2_000)):
        r = g.n + i + 1
        if off:
            marks.rows[r] = "filter" if a["table:visibility"] == "filter" else "group" if g.depth else ""
        for col, v, _ in cells:
            if marks.hides(r, col) and SN.is_number(v) and v:
                marks.add(r, col, v)
        if r <= rows:
            line = [""] * cells[-1][0]
            for col, v, form in cells:
                g.put(r, col, v, form)
                line[col - 1] = str(v)
            g.table.append(line)
    g.n += times


_RTF_TOKEN = re.compile(r"\\([a-zA-Z]+)(-?\d+)? ?|\\'([0-9a-fA-F]{2})|\\([\s\S])|([{}])|([^\\{}\r\n]+)|[\r\n]+")
# groups whose text is not part of the document: tables of fonts, colours and styles, metadata, pictures, field codes
_RTF_SKIP = {"fonttbl", "colortbl", "stylesheet", "info", "pict", "listtable", "listoverridetable", "rsidtbl",
             "generator", "xmlnstbl", "themedata", "colorschememapping", "datastore", "latentstyles", "fldinst",
             "objdata", "header", "footer", "headerl", "headerr", "headerf", "footerl", "footerr", "footerf",
             "expandedcolortbl", "filetbl", "revtbl", "mmathPr", "pgdsctbl", "listtext", "pntext"}
_RTF_CHARS = {"par": "\n", "line": "\n", "sect": "\n\n", "page": "\n\n", "row": "\n", "cell": " | ", "tab": "\t",
              "emdash": "\u2014", "endash": "\u2013", "bullet": "\u2022", "lquote": "\u2018", "rquote": "\u2019",
              "ldblquote": "\u201c", "rdblquote": "\u201d", "emspace": " ", "enspace": " ", "qmspace": " "}


def _rtf_text(s: str) -> str:
    """The text of an RTF document: \\'e9 and \\u8364 decoded in the file's code page, the font, colour and style
    tables, pictures and field codes left out (a regex left "Helvetica;" and dropped every accented letter)."""
    out, pend = [], bytearray()
    codepage, uc, skip_n = "cp1252", 1, 0
    stack: list[tuple[bool, int]] = []
    skip = False
    star = False

    def flush():
        if pend:
            out.append(bytes(pend).decode(codepage, errors="replace"))
            pend.clear()
    for m in _RTF_TOKEN.finditer(s):
        word, arg, hexb, sym, brace, text = m.groups()
        if brace == "{":
            stack.append((skip, uc))
            star = False
            continue
        if brace == "}":
            flush()
            skip, uc = stack.pop() if stack else (False, 1)
            skip_n = 0
            continue
        if word is not None:
            if word in _RTF_SKIP or star:
                skip, star = True, False
            if skip:
                continue
            if word == "ansicpg" and arg:
                try:
                    codepage = "cp" + str(int(arg))
                    "".encode(codepage)
                except (LookupError, ValueError):
                    codepage = "cp1252"
            elif word == "uc" and arg:
                uc = max(0, int(arg))
            elif word == "u" and arg:
                flush()
                n = int(arg)
                out.append(chr(n + 65536 if n < 0 else n))
                skip_n = uc
            elif word in _RTF_CHARS:
                flush()
                out.append(_RTF_CHARS[word])
            continue
        if sym is not None:
            if sym == "*":
                star = True
                continue
            if skip:
                continue
            if skip_n:
                skip_n -= 1
                continue
            flush()
            out.append({"~": "\u00a0", "_": "-", "-": "", "\n": "\n", "\r": "\n"}.get(sym, sym))
            continue
        if skip:
            continue
        if hexb is not None:
            if skip_n:
                skip_n -= 1
            else:
                pend.append(int(hexb, 16))
            continue
        if text:
            flush()
            if skip_n:
                drop = min(skip_n, len(text))
                text, skip_n = text[drop:], skip_n - drop
            out.append(text)
    flush()
    return re.sub(r"\n{3,}", "\n\n", "".join(out))


def _rtf(p: Path) -> str:
    s = p.read_bytes()[:50_000_000].decode("latin-1")      # RTF is 7-bit: other bytes are escaped as \'hh
    return f"# {p.name}\n" + _rtf_text(s).strip()


def _ipynb(p: Path) -> str:
    nb = json.loads(p.read_text(encoding="utf-8"))
    out = [f"# {p.name}"]
    for i, c in enumerate(nb.get("cells") or [], 1):
        src = "".join(c.get("source") or [])
        if c.get("cell_type") == "code":
            out.append(f"\n## Cell {i} (code)\n```\n{src}\n```")
            for o in c.get("outputs") or []:
                txt = "".join(o.get("text") or (o.get("data") or {}).get("text/plain") or [])
                if txt:
                    out.append("Output:\n```\n" + txt[:2000] + "\n```")
        else:
            out.append(f"\n## Cell {i} ({c.get('cell_type')})\n{src}")
    return "\n".join(out)


def _eml(p: Path) -> str:
    import email
    from email import policy
    m = email.message_from_bytes(p.read_bytes(), policy=policy.default)
    head = "\n".join(f"{k}: {m[k]}" for k in ("From", "To", "Cc", "Date", "Subject") if m[k])
    body = m.get_body(preferencelist=("plain", "html"))
    text = _mail_text(body) if body is not None else ""
    atts = []
    for a in m.iter_attachments():
        name, kind = a.get_filename(), a.get_content_type()
        if kind == "message/rfc822":                       # a mail forwarded as it was
            inner = a.get_payload()
            inner = inner[0] if isinstance(inner, list) and inner else a
            atts.append((name or f"{inner['Subject'] or 'no subject'} (an email)", len(inner.as_bytes())))
        elif not name and kind.startswith("text/") and a.get_content_disposition() != "attachment":
            text += "\n\n" + _mail_text(a)                 # more text of the mail itself, below a picture or a footer
        elif a.is_multipart():
            atts.append((name or kind, 0))
        else:
            atts.append((name or f"no name ({kind})", len(a.get_payload(decode=True) or b"")))
    return f"# {p.name}\n{head}\n\n{text}" + _attachments(atts, "in Python: email.message_from_bytes(data, policy=email.policy.default), then iter_attachments()")


def _mail_text(part) -> str:
    raw = part.get_payload(decode=True) or b""
    try:
        text = part.get_content()
    except (LookupError, UnicodeError, KeyError):          # an encoding nobody knows, "unknown-8bit"
        text = "\ufffd"
    if "\ufffd" in text:                                  # it says one encoding, or none, and is written in another
        text = decode_text(raw).replace("\r\n", "\n")
    return _strip_html(text) if part.get_content_type() == "text/html" else text


def _attachments(atts: list[tuple[str, int]], how: str) -> str:
    """The files in a mail, and how to get at them: they were named, and nothing said that their text is not here."""
    if not atts:
        return ""
    named = ", ".join(f"{' '.join(n.split())}" + (f" ({MORE._bytes(size)})" if size else "") for n, size in atts)
    return (f"\n\nAttachments: {named}\n[Note: what is in the attachments is not read here. To read one, save it out of the mail first ({how}), "
            "or ask the user to attach it on its own]")


def _strip_html(s: str) -> str:
    import html
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</(p|div|li|h[1-6]|tr)>", "\n", s)
    end = s.rfind(">") + 1                   # text after the last '>' holds no tag; keeps this linear on bad input
    s = re.sub(r"<[^>]+>", " ", s[:end]) + s[end:]
    return re.sub(r"[ \t]+", " ", html.unescape(s)).strip()


HTML_MAX = 20_000_000


def _html(p: Path) -> str:
    with open(p, "rb") as fh:                      # a huge saved page or log: the start is read, not all of it
        raw = fh.read(HTML_MAX + 1)
    if real := MORE.misnamed(p, raw[:8192]):
        raise _Other(real)
    text = _strip_html(decode_text(raw[:HTML_MAX], cut=len(raw) > HTML_MAX))
    if len(raw) > HTML_MAX:
        text += f"\n\n[only the first {HTML_MAX // 1_000_000} MB of this page were read]"
    return text


def _epub(p: Path) -> str:
    out = [f"# {p.name}"]
    with zipfile.ZipFile(str(p)) as z:
        for n in sorted(x for x in z.namelist() if x.lower().endswith((".xhtml", ".html", ".htm"))):
            t = _strip_html(z.read(n).decode("utf-8", errors="replace"))
            if t:
                out.append(t)
    return "\n\n".join(out)


def _msg(p: Path) -> str:
    """Outlook .msg: sender, recipients, subject, body and attachment names (OLE property streams)."""
    import olefile
    ole = olefile.OleFileIO(str(p))

    def prop(code: str, base: str = "") -> str:
        for suffix in ("001F", "001E"):
            name = f"{base}__substg1.0_{code}{suffix}"
            if ole.exists(name):
                raw = ole.openstream(name).read()
                text = raw.decode("utf-16-le", errors="replace") if suffix == "001F" else decode_text(raw)
                return text.rstrip("\x00")
        return ""
    head = [f"From: {prop('0C1A')} <{prop('5D01') or prop('0C1F')}>", f"To: {prop('0E04')}", f"Cc: {prop('0E03')}",
            f"Subject: {prop('0037')}"]
    body = prop("1000")
    if not body:
        html = ""
        if ole.exists("__substg1.0_10130102"):
            html = decode_text(ole.openstream("__substg1.0_10130102").read())
        body = _strip_html(html) if html else ""
    atts = []
    for entry in ole.listdir(streams=False, storages=True):
        if entry and entry[0].startswith("__attach_version1.0_") and len(entry) == 1:
            n = prop("3707", entry[0] + "/") or prop("3704", entry[0] + "/") or prop("3001", entry[0] + "/")
            data = entry[0] + "/__substg1.0_37010102"
            if n or ole.exists(data):
                atts.append((n or "no name", ole.get_size(data) if ole.exists(data) else 0))
    ole.close()
    return f"# {p.name}\n" + "\n".join(h for h in head if not h.endswith(": ") and h != "From:  <>") + \
        f"\n\n{body.strip()}" + _attachments(atts, "in Python with olefile: the stream __substg1.0_37010102 of each __attach_version1.0_ storage")
