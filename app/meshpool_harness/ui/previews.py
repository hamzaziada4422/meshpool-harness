"""In-app previews of the files a chat makes (the viewer pane in preview.js), behind GET /api/preview.

  Office files (.pptx .docx .doc .odt .odp .xls ...)  LibreOffice (the bundled copy) -> PDF -> PNG pages
  .pdf                                                 PNG pages straight from pypdfium2
  .xlsx .xlsm .csv .tsv                                rows and columns (a table per sheet; the page escapes them)
  .html .md .txt, code                                 the text
  .pages .numbers .key .parquet .sqlite .zip ...       the words the app can read in it (docread_more), read only
  images and .svg                                      the page fetches the bytes from /raw
  .heic .tif                                           PNG pages made with Pillow: a browser draws neither

Every file is read through the same root check as /api/file (W.check_root + W._inside), so nothing outside a project
or a chat's own folder is ever read. A conversion runs on one background thread at a time (LibreOffice is heavy),
never on the request thread: the page polls "working" until the PDF is cached. Pages are rendered on demand and
cached under <home>/previews/<key>/ where key covers path, modified time and size, so an edited file is rendered anew.
"""
from __future__ import annotations

import contextlib
import csv
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import pdfium_lock as _PL
from meshpool_harness.core.swallowed import swallowed
from meshpool_harness.docread import ole_kind
from meshpool_harness.said import fields, say
from meshpool_harness.xl_dates import show_date

MAX_PAGES = 60              # pages offered for one file
PAGE_WIDTH = 1600           # px of a page image in the pane
MAX_WIDTH = 3200            # px at full size over the whole window, on a sharp screen (fullview.js)
MIN_WIDTH = 120
MAX_ROWS, MAX_COLS, MAX_SHEETS = 500, 50, 30
MAX_TEXT = 2_000_000        # bytes of text sent for html, markdown and code
CONVERT_TIMEOUT = 120       # seconds for one LibreOffice conversion
KEEP_DIRS = 150             # cached files kept (oldest are dropped)
SHEET_MAX_BYTES = 40_000_000

OFFICE = {".pptx", ".ppt", ".pptm", ".ppsx", ".pps", ".potx", ".odp", ".docx", ".doc", ".docm", ".dotx", ".odt", ".rtf",
          ".xls", ".xlsb", ".ods"}
# Keynote, Pages and Numbers: the bundled LibreOffice has no importer for them (packaging/lo_prune.py removes etonyek,
# its iWork filter), and asking it to convert one can abort it. They get the no-preview note, never a conversion.
IWORK = {".key", ".pages", ".numbers"}
SHEET = {".xlsx", ".xlsm", ".csv", ".tsv"}
IMAGE = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp"}
PHOTO = {".heic", ".heif", ".tif", ".tiff"}
AUDIO = {".mp3", ".wav", ".m4a", ".ogg", ".oga", ".aac", ".flac"}
VIDEO = {".mp4", ".mov", ".m4v", ".webm", ".ogv"}
TEXT_SKIP = {".zip", ".gz", ".exe", ".dll", ".so", ".dylib", ".bin", ".mp4", ".mov", ".mp3", ".wav", ".7z", ".tar", ".db",
             ".sqlite", ".pyc", ".woff", ".woff2", ".ttf", ".otf", ".ico", ".psd", ".docx~"}

_PDFIUM = _PL.LOCK               # pypdfium2 is not thread-safe: one lock for the whole app
_CONVERT = threading.Lock()     # one LibreOffice conversion at a time
_JOBS: dict[str, dict] = {}     # cache key -> {"state": "working"|"error", "error": str, "t": float}
_JOBS_LOCK = threading.Lock()


def kind_of(p: Path) -> str:
    ext = p.suffix.lower()
    if ext == ".pdf":
        return "pdf"
    if ext in OFFICE:
        return "office"
    if ext in IWORK:
        return "none"
    if ext in SHEET:
        return "sheet"
    if ext in IMAGE:
        return "image"
    if ext in PHOTO:
        return "photo"
    if ext in AUDIO:
        return "audio"
    if ext in VIDEO:
        return "video"
    if ext in (".html", ".htm"):
        return "html"
    if ext in (".md", ".markdown"):
        return "md"
    if ext in TEXT_SKIP:
        return "none"
    return "text"


def _dir() -> Path:
    d = C.home() / "previews"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _key(p: Path) -> str:
    st = p.stat()
    return hashlib.sha1(f"v1|{p}|{st.st_mtime_ns}|{st.st_size}".encode("utf-8", "replace")).hexdigest()[:24]


def _prune() -> None:
    try:
        dirs = sorted((d for d in _dir().iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
        for d in dirs[KEEP_DIRS:]:
            shutil.rmtree(d, ignore_errors=True)
    except OSError:
        pass


def resolve(root: str, rel: str) -> Path:
    """The file, inside the chat's root. Raises ValueError for anything else (same check as /api/file)."""
    from meshpool_harness.ui import files_api as FA
    p = FA.safe(root, rel)[1]
    if not p.is_file():
        raise ValueError(say("read.gone", f"{p.name} was moved, renamed or deleted.", name=p.name))
    return p


# ------------------------------------------------------------------ PDF pages
_PAGES: dict = {}               # cache key -> page count: the strip asks for every page, and each ask opened the PDF


def _page_count(pdf: Path, key: str) -> int:
    """_pdf_pages, kept per cache key (path, modified time and size, or a converted PDF that never changes)."""
    n = _PAGES.get(key)
    if n is None:
        n = _pdf_pages(pdf)
        if len(_PAGES) > 500:
            _PAGES.clear()
        _PAGES[key] = n
    return n


def _pdf_pages(pdf: Path) -> int:
    return _PL.page_count(pdf)


def _render(pdf: Path, page: int, width: int) -> bytes:
    with _PL.document(pdf) as doc:
        pg = doc[page]
        try:
            w_pt = max(1.0, pg.get_width())
            img = _PL.page_image(pg, scale=min(6.0, max(0.2, width / w_pt)), mode="")
        finally:
            pg.close()
    if img.mode not in ("RGB", "L"):
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=False)
    return buf.getvalue()


# ------------------------------------------------------------------ photos a browser can't draw
def _grey(im, none):
    """A picture of measured values in greys, from its darkest to its lightest. A dot without a value is black: NaN and infinity,
    the largest number there is (maps write it so), and `none`, the value the file itself names for it (GDAL_NODATA)."""
    import numpy as np
    from PIL import Image
    a = np.array(im.convert("I").convert("F") if im.mode[0] == "I" else im, dtype="float32")
    on = np.isfinite(a) & (np.abs(a) < 1e30)
    with contextlib.suppress(ValueError):
        on &= a != np.float32(str(none or "nan").strip(" \0"))
    a[~on] = 0
    lo, hi = (float(a[on].min()), float(a[on].max())) if on.any() else (0.0, 0.0)
    a -= lo
    a *= 255 / ((hi - lo) or 1)
    a[~on] = 0
    return Image.fromarray(a.clip(0, 255).astype("uint8"))


def _photo(p: Path, page: int = 0, width: int = 0) -> tuple[int, bytes]:
    """(how many pages, the PNG of one of them at most `width` wide, the way up it was taken). A phone photo is one picture,
    a scan can have many. ValueError with the reason when it can't be drawn."""
    from PIL import Image, ImageOps

    from meshpool_harness import ocr
    ocr._heif()
    n, buf = 1, io.BytesIO()
    try:
        with Image.open(p) as im:
            n = getattr(im, "n_frames", 1) if im.format == "TIFF" else 1
            if width and 0 <= page < n:
                if page:
                    im.seek(page)
                none = getattr(im, "tag_v2", {}).get(42113)
                im = ImageOps.exif_transpose(im)
                ink = {} if im.mode != "CMYK" else {"icc_profile": None}      # the colours of a press mean nothing in a PNG
                if im.mode[:1] in "IF":                   # 16 or 32 bits a dot, a scanner's: from its darkest to its lightest, not all white
                    im = _grey(im, none)
                if im.mode not in ("RGB", "RGBA", "L"):
                    im = im.convert("RGBA" if im.mode in ("LA", "PA") or "transparency" in im.info else "RGB")
                if im.width > width:
                    im.thumbnail((width, im.height))
                im.save(buf, "PNG", compress_level=3, **ink)
    except Image.DecompressionBombError:
        raise ValueError(say("read.too_large", "This file is too large to preview. meshpool cannot show it here.")) from None
    except Exception as e:  # noqa: BLE001 - damaged, or there is no reader for it on this computer
        swallowed(e, "previews.photo")
        if p.suffix.lower().startswith(".hei") and ".heic" not in Image.registered_extensions():
            raise ValueError(say("read.no_view_heic", "Photos of this kind (HEIC) can't be shown on this computer. Save it as JPEG or PNG to see "
                                 "it here.")) from None
        raise ValueError(friendly_error(p, e)) from None
    return n, buf.getvalue()


# ------------------------------------------------------------------ Office -> PDF (background, one at a time)
def _convert_job(src: Path, key: str) -> None:
    if sys.platform.startswith("linux"):          # background work: the chat and the page come first (this thread's
        try:                                      # priority, inherited by LibreOffice)
            os.nice(10)
        except OSError:
            pass
    out = _dir() / key
    try:
        with _CONVERT:
            if (out / "doc.pdf").exists():
                if not (out / "meta.json").exists():          # a crash between the two writes: finish the job
                    part = out / f"meta.{os.getpid()}.{threading.get_ident()}.tmp"
                    part.write_text(json.dumps({"total": _pdf_pages(out / "doc.pdf")}), encoding="utf-8")
                    os.replace(part, out / "meta.json")
                with _JOBS_LOCK:
                    _JOBS.pop(key, None)
                return
            from engines.forge.common import soffice_convert
            tmp = _dir() / (key + ".tmp")
            shutil.rmtree(tmp, ignore_errors=True)
            try:
                made = soffice_convert(str(src), "pdf", str(tmp), timeout=CONVERT_TIMEOUT)
                n = _pdf_pages(made)
                out.mkdir(parents=True, exist_ok=True)
                made.replace(out / "doc.pdf")
                part = out / f"meta.{os.getpid()}.{threading.get_ident()}.tmp"
                part.write_text(json.dumps({"total": n}), encoding="utf-8")   # written whole, then moved: a poll never reads an
                os.replace(part, out / "meta.json")           # empty meta.json (CI failed on that race)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
        _prune()
        with _JOBS_LOCK:
            _JOBS.pop(key, None)
    except subprocess.TimeoutExpired:
        _fail(key, say("read.convert_long", f"Converting {src.name} took longer than {CONVERT_TIMEOUT} seconds. Try again in a moment.",
                       name=src.name, n=CONVERT_TIMEOUT))
    except Exception as e:  # noqa: BLE001 - shown in the pane, in plain words (B6: no paths, no parser errors)
        _fail(key, friendly_error(src, e))


def friendly_error(p: Path, e: BaseException) -> str:
    """A parser or converter failure as one plain sentence: no paths, no exception names, no tool output."""
    what = {".docx": "Word document", ".doc": "Word document", ".docm": "Word document", ".dotx": "Word document",
            ".odt": "document", ".rtf": "document", ".pdf": "PDF", **dict.fromkeys(PHOTO, "picture")}.get(p.suffix.lower(), "file")
    kind = say("read.a." + what.split()[0].lower(), what)
    if isinstance(e, subprocess.TimeoutExpired):
        return say("read.convert_slow", f"Converting this {what} took too long. Try again in a moment.", what=kind)
    if isinstance(e, (OSError, MemoryError)) and not isinstance(e, (ValueError, RuntimeError)) and getattr(e, "errno", None) in (13, 1):
        return say("read.not_allowed", f"meshpool is not allowed to read this {what}.", what=kind)
    return say("read.no_view_damaged", f"This {what} is damaged or is not what its name says, so it cannot be previewed here. Open it in its app.",
               what=kind)


def _fail(key: str, msg: str) -> None:
    with _JOBS_LOCK:
        _JOBS[key] = {"state": "error", "error": msg, "t": time.time()}


def _page_words(p: Path, st: dict, pdf: Path | None = None) -> dict:
    """The title and the text of each page that is ready to show, for a screen reader (page_words.py)."""
    if st.get("state") != "ready":
        return st
    from meshpool_harness.ui import page_words as PW
    d = _dir() / (st.get("key") or _key(p))
    return st | {"words": PW.words(p, pdf or d / "doc.pdf", st["pages"], d / "words.json")}


def _office_state(p: Path) -> dict:
    key = _key(p)
    done = _dir() / key / "meta.json"
    if done.exists() and (done.parent / "doc.pdf").exists():
        try:
            total = json.loads(done.read_text(encoding="utf-8")).get("total", 0)
        except (ValueError, OSError):                      # caught mid-write by an older writer: still working
            return {"state": "working", "key": key}
        return {"state": "ready", "pages": min(total, MAX_PAGES), "total": total, "key": key}
    from meshpool_harness import office_runtime
    if not office_runtime.find_soffice():
        return {"state": "error"} | fields("error", say(
            "read.no_office", f"Previewing {p.suffix} files needs LibreOffice, which is not available ({office_runtime.plain_reason()}). "
            "meshpool cannot show it here.", ext=p.suffix, why=office_runtime.plain_reason()))
    with _JOBS_LOCK:
        job = _JOBS.get(key)
        if job and job["state"] == "working":
            return {"state": "working"}
        if job and job["state"] == "error" and time.time() - job["t"] < 10:
            return {"state": "error"} | fields("error", job["error"])
        _JOBS[key] = {"state": "working", "t": time.time()}
    threading.Thread(target=_convert_job, args=(p, key), daemon=True, name="preview-convert").start()
    return {"state": "working"}


# ------------------------------------------------------------------ tables
def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.10g}"
    if hasattr(v, "isoformat"):                 # datetime, date, time
        if hasattr(v, "hour") and hasattr(v, "year") and not (v.hour or v.minute or v.second):
            return v.date().isoformat()
        return v.isoformat(sep=" ") if hasattr(v, "year") else v.isoformat()
    return str(v)


def _sections(fmt: str) -> list[str]:
    """A number format split at the ';' that are not inside quotes or after a backslash."""
    out, cur, q, esc = [], "", False, False
    for ch in fmt:
        if esc:
            cur, esc = cur + ch, False
        elif ch == "\\":
            cur, esc = cur + ch, True
        elif ch == '"':
            cur, q = cur + ch, not q
        elif ch == ";" and not q:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + [cur]


_DATEISH = re.compile(r"[yYmMdDhHsS]")


def _group(digits: str) -> str:
    """Thousands separators on a digit string that may have leading zeros."""
    parts = []
    while digits:
        parts.append(digits[-3:])
        digits = digits[:-3]
    return ",".join(reversed(parts))


_YEAR_WORD = re.compile(r"\b(years?|yr|fy\d*|fiscal|period|periods|calendar)\b|\bfy\b|سنة|عام|السنة", re.I)


def _is_year_value(v) -> bool:
    return (isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15 and v == int(v)
            and 1900 <= abs(v) <= 2100)


def _year_cells(cand: dict, nums_col: dict, nums_row: dict, text: dict) -> set:
    """Which whole numbers from 1900 to 2100 are years, by their column and row: the header or row label says year, or
    every number in that column (or row) is such a number (a row of 2022 2023 2024). The value alone never decides."""
    def said(label) -> bool:
        return bool(label) and bool(_YEAR_WORD.search(str(label)))
    out = set()
    for (i, j) in cand:
        col, row = nums_col.get(j, []), nums_row.get(i, [])
        head = [text.get((k, j)) for k in range(0, 4) if (k, j) in text]
        label = text.get((i, 0)) if (i, 0) in text else None
        if any(said(h) for h in head) or said(label):
            out.add((i, j))
        elif len(col) >= 3 and all(_is_year_value(x) for x in col):
            out.add((i, j))
        elif len(row) >= 3 and all(_is_year_value(x) for x in row):
            out.add((i, j))
    return out


def _rounded(v, places: int, scale: int = 0) -> str:
    """v x 10^scale with this many decimals and digit groups, rounded as Excel does: a half goes away from zero, on the 15 digits Excel
    keeps. Python rounds the binary value, and a half to the even digit: 92.5% stood as 92% here and as 93% in Excel."""
    from decimal import ROUND_HALF_UP, Context, Decimal
    if not abs(v) < 1e15:                                 # no decimals are left at this size; inf and nan
        return f"{v * 10 ** scale:,.{places}f}"
    d = Decimal(f"{abs(v):.15g}").scaleb(scale).quantize(Decimal(1).scaleb(-places), ROUND_HALF_UP, Context(prec=places + 40))
    return f"{d.copy_sign(Decimal(1 if v >= 0 else -1)):,f}"


def _plain(v, year: bool = False) -> str:
    """A number in General format, as the preview shows it: 12,582 and 0.2516 (Excel's General has no separators, but a
    row of unseparated figures is hard to read for a person). year=True keeps 1900 to 2100 without a separator; only
    the caller that has seen the column or row can say so."""
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return _cell(v)
    if isinstance(v, float) and (v != v or v in (float("inf"), float("-inf"))):
        return _cell(v)
    if year and (isinstance(v, int) or v == int(v) if abs(v) < 1e15 else False) and 1900 <= abs(v) <= 2100:
        return _cell(v)                                   # a year, as the column or row around it says
    if abs(v) >= 1000 and abs(v) < 1e15:
        t = _rounded(v, 2)
        return t.rstrip("0").rstrip(".") if "." in t else t
    return _cell(v)


def _number(v, fmt) -> str:
    """A number as the cell's number format shows it: digit groups, decimals, percent, currency text, a negative or
    zero section. The preview showed 412000 for a cell Excel shows as 412,000. Formats it does not cover (dates,
    fractions, scientific) and General keep the plain text."""
    if not fmt or isinstance(v, bool) or not isinstance(v, (int, float)) or fmt in ("General", "@"):
        return _plain(v) if fmt != "@" else _cell(v)
    secs = _sections(str(fmt))
    sign = ""
    if v < 0 and len(secs) >= 2 and secs[1].strip():
        sec, v = secs[1], -v
    elif v == 0 and len(secs) >= 3:
        sec = secs[2]
    else:
        sec = secs[0]
        if v < 0:
            sign, v = "-", -v
    pre, num, post, i, gen, hundred = "", "", "", 0, False, False
    while i < len(sec):                                  # literal text before and after one run of digit placeholders
        ch = sec[i]
        if sec[i:i + 7].lower() == "general" and not num and not gen:
            gen, i = True, i + 7                         # General inside a longer format is the plain number, not the word
            continue
        if ch == '"':
            j = sec.find('"', i + 1)
            j = len(sec) if j < 0 else j
            lit, i = sec[i + 1:j], j + 1
        elif ch == "\\" and i + 1 < len(sec):
            lit, i = sec[i + 1], i + 2
        elif ch == "[":
            j = sec.find("]", i)
            j = len(sec) if j < 0 else j
            inner, i = sec[i + 1:j], j + 1
            lit = inner[1:].split("-", 1)[0] if inner.startswith("$") else ""     # [$EUR-407] is a currency, [Red] is not
        elif ch in "_*":
            lit, i = "", i + 2                           # padding and fill characters
        elif ch in "0#?.,":
            if num and post:                             # a second run of placeholders: not a format this covers
                return _cell(v if not sign else -v)
            num += ch
            i += 1
            continue
        elif ch in "eE" and num:
            return _cell(v if not sign else -v)
        elif _DATEISH.match(ch) or ch == "/":
            return _cell(v if not sign else -v)
        else:
            lit, i = ch, i + 1
            hundred = hundred or ch == "%"               # 0% is times a hundred; 0"%" and 0\% only show the sign
        if num or gen:
            post += lit
        else:
            pre += lit
    if gen:
        return sign + pre + _cell(v) + post
    if not num:
        return pre + post if pre or post else _cell(v if not sign else -v)
    body = num.rstrip(",")
    scale = 2 * hundred - 3 * (len(num) - len(body))                   # trailing commas scale by thousands
    whole, _, frac = body.partition(".")
    need = frac.count("0")
    places = sum(frac.count(c) for c in "0#?")
    text = _rounded(v, places, scale)
    text = text if "," in whole else text.replace(",", "")
    if places > need:                                    # optional decimals (#, ?) drop trailing zeros
        a, _, b = text.partition(".")
        b = b[:need] + b[need:].rstrip("0")
        text = a + ("." + b if b else "")
    zeros = whole.count("0")
    if zeros:                                            # 00000 keeps leading zeros: 02139 stays 02139
        a, dot, b = text.partition(".")
        digits = a.replace(",", "").zfill(zeros)
        if "," in whole:
            digits = _group(digits)
        text = digits + dot + b
    if "0" not in whole:
        a, dot, b = text.partition(".")
        if a in ("0", ""):
            text = (dot + b) if b else ""
    if sign and text.strip("0.,") == "":
        sign = ""                                        # -0.001 shown as 0, not -0
    return sign + pre + text + post


def _active_sheet(p: Path) -> int:
    """The tab the workbook opens on in Excel (a model saved to open on its Outputs tab opens there here too)."""
    try:
        import openpyxl
        wb = openpyxl.load_workbook(p, read_only=True)
        try:
            return max(0, min(int(wb.active.title and wb.sheetnames.index(wb.active.title)), MAX_SHEETS - 1))
        finally:
            wb.close()
    except Exception:  # noqa: BLE001
        return 0


def _right_to_left(wb, ws) -> bool:
    """Whether a sheet of a workbook opened read-only reads from the right (openpyxl does not say): its view comes
    before its cells."""
    try:
        with wb._archive.open(ws._worksheet_path) as fh:
            top = fh.read(8192).split(b"<sheetData", 1)[0]
        return bool(re.search(rb"<(?:\w+:)?sheetView\b[^>]*\brightToLeft=\"(?:1|true)\"", top))
    except Exception:  # noqa: BLE001 - shown from the left then
        return False


def _xlsx_sheets(p: Path) -> list[dict]:
    """Each sheet's rows as text, as Excel shows them: the cached value of a formula (the formula itself when the file
    was never calculated), numbers in the cell's number format. A sheet also lists its formulas by "row:col" for
    the cells that show a value (the page shows them on hover) and says when it is hidden."""
    import openpyxl
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    wf = openpyxl.load_workbook(p, read_only=True, data_only=False)     # F-24: formulas with no cached value show as text
    from meshpool_harness import xl_open
    xl_open.real_sizes(wb, wf)                                          # never the size the file states (reset_dimensions)
    out = []
    try:
        try:
            from meshpool_harness import xl_values
            calc = xl_values.values(p) or {}           # formulas with no stored result (openpyxl): computed once per file version
        except Exception:  # noqa: BLE001
            calc = {}
        for ws in wb.worksheets[:MAX_SHEETS]:
            rows, cols, more, forms, unc = [], 0, False, {}, []
            cand, nums_col, nums_row, text = {}, {}, {}, {}
            days: dict = {}                        # what a date shown as "5 Jan 2026" sorts by
            try:
                frows = wf[ws.title].iter_rows(max_col=MAX_COLS, values_only=True)
            except Exception:  # noqa: BLE001
                frows = iter(())
            for i, row in enumerate(ws.iter_rows(max_col=MAX_COLS)):
                if i >= MAX_ROWS:
                    more = True
                    break
                frow = tuple(next(frows, ()))
                frow += (None,) * (len(row) - len(frow))
                cells = []
                for j, (c, f) in enumerate(zip(row, frow)):
                    v = getattr(c, "value", None)
                    if not isinstance(f, str):
                        f = getattr(f, "text", None)                                  # an array formula
                        if isinstance(f, str) and f and not f.startswith("="):
                            f = "=" + f
                    elif getattr(c, "data_type", None) != "f" and not f.startswith("="):
                        f = None                                                      # a text label, not a formula
                    if v is None and f and f.startswith("="):
                        from openpyxl.utils import get_column_letter
                        v = calc.get((ws.title, f"{get_column_letter(j + 1)}{i + 1}"))
                    if f and f.startswith("="):
                        forms[f"{i}:{j}"] = f[:2000]
                    if v is None and f and f.startswith("="):
                        cells.append("")                 # never calculated and cannot be here: blank with a marker,
                        unc.append(f"{i}:{j}")           # never the formula text as if it were the value
                        continue
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        nums_col.setdefault(j, []).append(v)
                        nums_row.setdefault(i, []).append(v)
                        if _is_year_value(v) and getattr(c, "number_format", None) in (None, "", "General"):
                            cand[(i, j)] = v
                    elif isinstance(v, str) and v.strip():
                        text[(i, j)] = v
                    try:
                        day = show_date(v, getattr(c, "number_format", None))
                        cells.append(_number(v, getattr(c, "number_format", None)) if day is None else day)
                        if day is not None and hasattr(v, "isoformat"):
                            days[f"{i}:{j}"] = v.isoformat()
                    except (ValueError, TypeError, OverflowError):
                        cells.append(_cell(v))
                while cells and cells[-1] == "" and f"{i}:{len(cells) - 1}" not in unc:
                    cells.pop()
                cols = max(cols, len(cells))
                rows.append(cells)
            for (i, j) in _year_cells(cand, nums_col, nums_row, text):
                if i < len(rows) and j < len(rows[i]):
                    rows[i][j] = _cell(cand[(i, j)])
            while rows and not rows[-1]:
                rows.pop()
            sheet = {"name": ws.title, "rows": [r + [""] * (cols - len(r)) for r in rows], "cols": cols, "more": more,
                     "wide": (ws.max_column or 0) > MAX_COLS}
            if forms:
                sheet["formulas"] = {k: v for k, v in forms.items() if int(k.split(":")[0]) < len(rows)}
            if unc:
                sheet["uncalc"] = [k for k in unc if int(k.split(":")[0]) < len(rows)]
            if getattr(ws, "sheet_state", "visible") != "visible":
                sheet["hidden"] = True
            if days:
                sheet["days"] = days
            if _right_to_left(wb, ws):
                sheet["rtl"] = True
            out.append(sheet)
        extra = len(wb.worksheets) - MAX_SHEETS
    finally:
        wb.close()
        wf.close()
    if extra > 0:
        out.append(fields("name", say("read.more_sheets", f"+{extra} more", n=extra)) | {"rows": [], "cols": 0, "more": False, "wide": False})
    return out


def _csv_sheet(p: Path) -> list[dict]:
    from meshpool_harness.csv_shape import without_sep_line
    from meshpool_harness.docread import decode_text, sniff_delimiter
    with open(p, "rb") as fh:
        raw = fh.read(SHEET_MAX_BYTES)
    text = decode_text(raw, cut=len(raw) >= SHEET_MAX_BYTES)   # UTF-16 from Excel, Windows-1252 euro signs and quotes
    delim = "\t" if p.suffix.lower() == ".tsv" else sniff_delimiter(text)
    try:                                          # a cell over 128 KB must not fail the whole preview
        csv.field_size_limit(max(csv.field_size_limit(), min(len(text) + 1, 2 ** 31 - 1)))
    except (OverflowError, ValueError):
        pass
    rows, cols, more = [], 0, False
    for i, row in enumerate(csv.reader(io.StringIO(without_sep_line(text)), delimiter=delim)):
        if i >= MAX_ROWS:
            more = True
            break
        rows.append([c[:2000] for c in row[:MAX_COLS]])
        cols = max(cols, len(rows[-1]))
    return [{"name": p.stem, "rows": [r + [""] * (cols - len(r)) for r in rows], "cols": cols, "more": more, "wide": False}]


# ------------------------------------------------------------------ public API
def meta(root: str, rel: str, thumb: bool = False) -> dict:
    """What the viewer shows for a file. thumb=True (a file card's thumbnail): a workbook comes as pages, its first
    sheet drawn by LibreOffice like a deck or a document, instead of rows and columns (Sara: the .xlsx card had a
    generic icon next to the .pptx, .docx and .pdf thumbnails)."""
    from meshpool_harness.ui import files_api as FA
    p = resolve(root, rel)
    st = p.stat()
    k = kind_of(p)
    if k == "none" and p.suffix.lower() in IWORK and FA.plain_text(p):
        k = "text"                                     # an answer key, or notes, with a Keynote or Pages name
    base = {"name": p.name, "path": rel, "ext": p.suffix.lower().lstrip("."), "size": st.st_size, "mtime": st.st_mtime,
            "kind": k}
    from meshpool_harness.docread import MORE, opens_as_text
    if not st.st_size and (k not in ("text", "md", "html") or opens_as_text(p)):
        return base | {"kind": "none", "state": "ready"} | fields("note", MORE.nothing(p))
    if k in ("office", "sheet"):
        bomb = MORE.bomb(p)
        if bomb:                                       # before LibreOffice or openpyxl unpacks it
            raise ValueError(bomb)
    if thumb and k == "sheet" and p.suffix.lower() in (".xlsx", ".xlsm") and st.st_size <= SHEET_MAX_BYTES:
        import zipfile
        if zipfile.is_zipfile(p):
            return base | {"kind": "pages"} | _office_state(p)
    if k == "pdf":
        try:
            n = _page_count(p, _key(p))
        except Exception:  # noqa: BLE001
            raise ValueError(say("read.no_view_pdf", "This PDF is damaged or protected, so it cannot be previewed here. Open it in "
                                 "its app.")) from None
        st = {"state": "ready", "pages": min(n, MAX_PAGES), "total": n}
        return base | {"kind": "pages"} | (st if thumb else _page_words(p, st, p))
    if k == "office":
        if p.suffix.lower() in (".docx", ".docm", ".dotx", ".pptx", ".pptm", ".ppsx", ".potx"):
            import zipfile
            kind = "zip" if zipfile.is_zipfile(p) else ole_kind(p)     # an old binary file ("ole"): LibreOffice reads it
            if kind == "encrypted":
                raise ValueError(say("read.no_view_locked", "This file is password-protected, so it cannot be previewed here. Open it in "
                                     "its app."))
            if not kind:                                # B6: not even a package: say so before LibreOffice is asked
                raise ValueError(friendly_error(p, ValueError("not a package")))
        return base | {"kind": "pages"} | (_office_state(p) if thumb else _page_words(p, _office_state(p)))
    if k == "sheet":
        if st.st_size > SHEET_MAX_BYTES:
            return base | {"kind": "none"} | fields("note", say("read.too_large", "This file is too large to preview. meshpool cannot show it "
                                                                       "here."))
        if p.suffix.lower() in (".xlsx", ".xlsm"):
            try:
                sheets = _xlsx_sheets(p)
                if not sheets:                     # "Strict Open XML": not empty, LibreOffice draws it below
                    raise LookupError("no sheet found")
                if p.suffix.lower() == ".xlsx":
                    from meshpool_harness.ui import sheet_charts
                    drawn = sheet_charts.on_sheets(p)
                    for s in sheets:
                        if drawn.get(s["name"]):
                            s["charts"] = drawn[s["name"]]
                return base | {"state": "ready", "sheets": sheets, "active": _active_sheet(p)}
            except Exception:  # noqa: BLE001 - a workbook openpyxl cannot read: let LibreOffice draw it
                import zipfile
                kind = "zip" if zipfile.is_zipfile(p) else ole_kind(p)
                if kind == "encrypted":
                    raise ValueError(say("read.no_view_book_locked", "This workbook is password-protected, so it cannot be previewed here. "
                                         "Open it in its app.")) from None
                if not kind:
                    raise ValueError(say("read.no_view_book", "This workbook is damaged, so it cannot be previewed. Open it in its app.")) from None
                return base | {"kind": "pages"} | _page_words(p, _office_state(p))
        return base | {"state": "ready", "sheets": _csv_sheet(p)}
    if k == "image":
        return base | {"state": "ready", "mime": "image/svg+xml" if p.suffix.lower() == ".svg" else None}
    if k == "photo":                                # drawn once here, so a damaged one is said and not shown as an empty page
        n = _photo(p)[0]
        page_png(root, rel, 0, MIN_WIDTH * 2 if thumb else PAGE_WIDTH)
        return base | {"kind": "pages", "state": "ready", "pages": min(n, MAX_PAGES), "total": n}
    if k in ("audio", "video"):
        return base | {"state": "ready"}
    if k == "none" and p.suffix.lower() == ".zip":              # what is in it, by name (never unpacked)
        import zipfile
        from meshpool_harness.ui.bundle_held import name_of
        try:
            with zipfile.ZipFile(p) as z:
                rows = [{"name": name_of(i), "size": i.file_size} for i in z.infolist() if not i.is_dir()]
        except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError):
            rows = []                                          # damaged, or one part of several: _words says which
        said = base | {"state": "ready"} | _words(p, thumb)
        warns = any(k in json.dumps(said, default=str) for k in ('"read.unsafe"', '"read.huge"'))     # its warning comes first
        return said | {"kind": "none", "files": rows[:500], "total": len(rows)} if rows and not warns else said
    if k == "none":
        return base | {"state": "ready"} | _words(p, thumb)
    if st.st_size > MAX_TEXT:
        return base | {"kind": "none", "state": "ready"} | fields("note", say("read.over_2mb", "This file is larger than 2 MB. meshpool cannot "
                                                                                         "show it here."))
    data = p.read_bytes()
    from meshpool_harness.docread import decode_text
    if MORE.is_binary(data[:8000], p.name):
        return base | {"kind": "none", "state": "ready"} | _words(p, thumb)
    return base | {"state": "ready", "text": decode_text(data).replace("\0", "")}


def words(p: Path, thumb: bool = False) -> dict:
    """A file with no picture to show: its words when the app can read them (a Pages or Numbers document, a database, a
    Parquet table, the list of what an archive holds), {"kind": "md", "said"}, else what to save it as, {"kind": "none",
    "said"}."""
    cannot = {"kind": "none", "said": say("read.not_here", "meshpool cannot show it here.")}
    ext = p.suffix.lower()
    if thumb or (p.stat().st_size > SHEET_MAX_BYTES and ext != ".zip"):
        return cannot
    from meshpool_harness.docread import MORE
    if ext == ".psd":                                       # the model reads it as a picture; the browser cannot draw it
        return {"kind": "none", "said": MORE.cannot(p)}
    try:
        text = MORE.read(p, 60_000, person=True)
    except Exception as e:  # noqa: BLE001 - a missing library, a file that went away
        swallowed(e, "previews.words")
        text = None
    if not text:
        return cannot
    if isinstance(text, MORE.Unread):
        return {"kind": "none", "said": text}
    text = text.removeprefix(f"# {p.name}\n").lstrip("\n")      # the pane already shows the name
    if len(text) > 60_000:
        text = text[:60_000] + "\n\n" + say("read.rest", "[the rest is not shown here]")
    return {"kind": "md", "said": text}


def _words(p: Path, thumb: bool = False) -> dict:
    m = words(p, thumb)
    if m["kind"] == "md":
        return {"kind": "md", "read": True} | fields("text", m["said"])
    return fields("note", say("read.no_preview", "There is no preview for this kind of file.") + " " + m["said"])


def _keep_page(f: Path, data: bytes) -> None:
    f.parent.mkdir(parents=True, exist_ok=True)
    # each request writes its own part file: two requests for one page (two tabs) shared one name, and the second
    # move found nothing there and failed the page
    tmp = f.with_name(f"{f.stem}.{os.getpid()}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    for i in range(5):
        try:
            tmp.replace(f)
            break
        except PermissionError:      # Windows: the other request is moving its copy of this page there right now
            if f.exists():           # the same page either way: keep the one in place
                tmp.unlink(missing_ok=True)
                break
            time.sleep(0.05 * (i + 1))
    else:
        tmp.replace(f)


def chart_png(root: str, rel: str, number: int) -> bytes:
    """PNG of one chart of a workbook, counted from 0 over its sheets."""
    from meshpool_harness.docread import MORE
    from meshpool_harness.ui import sheet_charts
    p = resolve(root, rel)
    if p.suffix.lower() != ".xlsx" or p.stat().st_size > SHEET_MAX_BYTES or MORE.bomb(p):
        raise ValueError("No such page.")
    return sheet_charts.png(p, number, _dir() / _key(p))


def page_png(root: str, rel: str, page: int, width: int = PAGE_WIDTH) -> bytes:
    """PNG of one page (0-based `page`), at most MAX_WIDTH wide. Cached by file path, mtime and size."""
    p = resolve(root, rel)
    k = kind_of(p)
    if k in ("pdf", "photo"):
        pdf, key = p, _key(p)
    elif k in ("office", "sheet"):
        st = _office_state(p)
        if st["state"] == "working":
            raise ValueError("Still converting. Try again in a moment.")
        if st["state"] == "error":
            raise ValueError(st["error"])
        key = st["key"]
        pdf = _dir() / key / "doc.pdf"
    else:
        raise ValueError("This file has no pages.")
    width = max(MIN_WIDTH, min(MAX_WIDTH, width))
    d = _dir() / key
    f = d / f"page{page}_{width}.png"                # "p0_900.png", kept up to 0.0.57, is a form without what is filled in
    if 0 <= page < MAX_PAGES and f.exists():       # rendered before from this very file: no need to open the PDF
        try:
            os.utime(d)                            # looked at now: _prune drops the folders nobody has looked at longest
            return f.read_bytes()
        except OSError:
            pass
    total = _photo(p)[0] if k == "photo" else _page_count(pdf, key)
    if not 0 <= page < min(total, MAX_PAGES):
        raise ValueError("No such page.")
    data = _photo(p, page, width)[1] if k == "photo" else _render(pdf, page, width)
    try:
        _keep_page(f, data)
    except OSError as e:       # the folder was cleared at this moment, or the disk is full: the page is still shown
        swallowed(e, "previews.keep_page")
    if k in ("pdf", "photo"):
        _prune()
    return data
