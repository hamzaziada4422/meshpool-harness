"""Figures in a PDF, Word or PowerPoint file: where they are, a note that says so, and the pages as pictures.

A chart drawn as a picture has no text, so a text reader misses it. Daniel (0.0.18, round 2) dropped a report with
three chart images and asked about "the barriers chart": the agent read only the text and said "The report has no
barriers chart". Now the reader says where the figures are, and a model that takes images gets the pages.
Of a deck it gets every page there is room for, whether a figure was found on it or not: what a slide says is in how it looks.

figures(path) -> [{"page": 3, "unit": "page", "what": "...", "head": "2. Barriers to adoption", "text": "..."}]
note(path, figs) -> the text that lists them, for every model
page_images(path, figs, cap) -> [{"page": 3, "mime": "image/png", "data": base64, "label": "..."}]
deck_pictures(path, question) -> Shown(images, pages, total, ...): the pages of a deck, one or four on a picture
for_question(root, messages, question, see) -> (note, images) for a question that names a chart or figure
for_read(path, pages) -> the pictures that go with a read of the file
"""
from __future__ import annotations

import base64
import io
import math
import os
import re
import tempfile
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness.ui import message_files as MF


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SLIDES = {".pptx", ".pptm", ".ppsx"}
OLD_SLIDES = {".ppt", ".odp"}   # turned into a PDF to be read at all: their pages are shown when the file is read
EXTS = {".pdf", ".docx", *SLIDES}
CAP = 6                         # page images per call
WIDTH = 1000                    # pixels across: about 120 dpi for A4, enough to read a chart's labels
SCAN_PAGES = 120                # pages looked at for figures in one file
PICTURES = 8                    # pictures in one message: a request carries no more than the newest eight (agent/core.py _body)
ON_ONE = 4                      # pages of a longer deck on one picture, two by two
SMALL = 780                     # the long side of such a page, in pixels: its smallest labels can still be read
DRAW_S = 6.0                    # seconds for drawing the pages that go with a message; the rest are named
OFFICE_S = 20                   # seconds LibreOffice gets for a PowerPoint file then
LOOKS = ("view_output", "read_document")     # the tools that show a page
FIG_WORDS = re.compile(r"\b(?:charts?|figures?|fig\.|graphs?|diagrams?|images?|pictures?|plots?|exhibits?|"
                       r"infographics?|visuals?|illustrations?)\b", re.I)
_MEMO: dict = {}
_LOCK = threading.Lock()


def asks_about_figures(text: str) -> bool:
    """True when a message names a chart, figure, graph, diagram or image."""
    return bool(FIG_WORDS.search(str(text or "").split("\n\n​")[0]))


def _head(text: str) -> str:
    for ln in str(text or "").splitlines():
        ln = " ".join(ln.split())
        if len(ln) >= 3:
            return ln[:60]
    return ""


def _real(p: Path) -> str:
    """The ending that fits the file: a PDF is one whatever it is called."""
    try:
        with open(p, "rb") as f:
            return ".pdf" if b"%PDF-" in f.read(1024) else p.suffix.lower()
    except OSError:
        return p.suffix.lower()


# ---------- PDF -----------------------------------------------------------------------------------------------------
def _pdf_figs(p: Path, scans: bool = True) -> list[dict]:
    from meshpool_harness import drawn_charts
    from meshpool_harness import pdfium_lock as PL
    with PL.document(p) as doc:                    # the shared document of this file (docread opened it a moment ago)
        found = drawn_charts.figures(doc, SCAN_PAGES, scans)
    return [{"page": i + 1, "unit": "page", "what": what, "head": _head(text), "text": text.lower()} for i, what, text in found]


# ---------- PowerPoint and Word ---------------------------------------------------------------------------------------
_P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _pptx_figs(p: Path) -> list[dict]:
    from pptx import Presentation
    prs = Presentation(str(p))
    out = []
    for i, s in enumerate(prs.slides, 1):
        el = s._element
        pics = [x for x in el.iter(_P + "pic") if any(True for _ in x.iter(_A + "blip"))]
        if not pics:
            continue
        text = " ".join(t.text or "" for t in el.iter(_A + "t"))
        out.append({"page": i, "unit": "slide", "what": "a picture (a chart, diagram or photo)" if len(pics) == 1
                    else f"{len(pics)} pictures (charts, diagrams or photos)", "head": _head(text),
                    "text": text.lower()})
    return out


def _docx_figs(p: Path) -> list[dict]:
    """Pictures in a Word file. Pages are not known without laying it out: each is placed after its heading."""
    import docx
    d = docx.Document(str(p))
    W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
    out, head, n = [], "", 0
    for para in d.element.body.iter(W + "p"):
        style = para.find(f"{W}pPr/{W}pStyle")
        t = "".join(x.text or "" for x in para.iter(W + "t")).strip()
        if t and style is not None and str(style.get(W + "val", "")).lower().startswith(("heading", "title")):
            head = t[:60]
        chart = any(True for _ in para.iter(C + "chart"))       # Word's own chart: the reader gives no text for it either
        if chart or any(True for _ in para.iter(_A + "blip")) or any(True for _ in para.iter("{urn:schemas-microsoft-com:vml}imagedata")):
            n += 1
            out.append({"page": None, "unit": "picture", "n": n, "what": "a chart" if chart else "a picture (a chart, diagram or photo)",
                        "head": head, "text": head.lower()})
    return out


def figures(path) -> list[dict]:
    """Where the figures are in a PDF, Word or PowerPoint file ([] for none, or for any other file). Remembered per
    version of the file."""
    p = Path(path)
    ext = _real(p)
    if ext not in EXTS:
        return []
    try:
        st = p.stat()
        key = (str(p.resolve()), st.st_mtime_ns, st.st_size)
    except OSError:
        return []
    with _LOCK:
        if key in _MEMO:
            return [dict(f) for f in _MEMO[key]]
    try:
        figs = _pdf_figs(p) if ext == ".pdf" else _docx_figs(p) if ext == ".docx" else _pptx_figs(p)
    except Exception:  # noqa: BLE001 - a reader problem means no note, never a failed read
        figs = []
    with _LOCK:
        if len(_MEMO) > 200:
            _MEMO.clear()
        _MEMO[key] = figs
    return [dict(f) for f in figs]


def in_pages(figs: list, pages: str | None, path=None) -> list:
    """The figures on the pages a read asked for ("1-3,7"); all when it named none."""
    want = _page_set(pages, path)
    return figs if want is None else [f for f in figs if f.get("page") is None or f["page"] in want]


def _page_set(pages, path=None) -> set[int] | None:
    """The pages a read asked for, told as the reader tells them; None when it named none, and no page when the reader could not tell."""
    if not str(pages or "").strip():
        return None
    from meshpool_harness import docread
    try:
        return {i + 1 for i in docread._page_set(pages, docread.page_count(Path(path)) if path and "last" in str(pages).lower() else 100_000)}
    except Exception as e:  # noqa: BLE001 - nothing was read, so nothing is shown with it
        docread.swallowed(e, "docfigures._page_set")
        return set()


def _where(f: dict) -> str:
    if f.get("page") is None:
        return f"picture {f.get('n', 1)}" + (f" (after \"{f['head']}\")" if f.get("head") else "")
    return f"{f['unit']} {f['page']}" + (f" ({f['head']})" if f.get("head") else "")


def note(path, figs: list) -> str:
    """The figure note for every model, with images or without: where the figures are, and that a figure the model
    cannot see is still there."""
    if not figs:
        return ""
    name = Path(path).name
    lines = [f"[Figures] {name} has figures that are pictures, not text, so their numbers and labels may be missing "
             "from the text:"]
    lines += [f"- {_where(f)}: {f['what']}. See the page image." for f in figs[:20]]
    if len(figs) > 20:
        lines.append(f"- and {len(figs) - 20} more.")
    spots = [_where(f).split(" (")[0] for f in figs[:6]]
    where = spots[0] if len(spots) == 1 else ", ".join(spots[:-1]) + " and " + spots[-1]
    lines.append(f"When the page images are shown to you, read each figure from its image. When they are not, say "
                 f"that the file has a chart or figure on {where} that you cannot read as text. Never say that the "
                 "file has no chart or figure.")
    return "\n".join(lines)


# ---------- pictures of the pages -------------------------------------------------------------------------------------
def _turn(page) -> int:
    """How far to turn the picture of an open PDFium page clockwise so that its words are upright: 0, 90, 180 or 270. Taken
    from the way most of its letters stand, as the page is shown; 0 for a page without a text layer."""
    import ctypes

    import pypdfium2.raw as raw
    tp = page.get_textpage()
    ways = [0, 0, 0, 0]
    try:
        n, m, at = tp.count_chars(), raw.FS_MATRIX(), page.get_rotation() // 90
        for i in range(0, n, max(1, n // 400)):
            if not chr(raw.FPDFText_GetUnicode(tp.raw, i) or 32).isalnum() or not raw.FPDFText_GetMatrix(tp.raw, i, ctypes.byref(m)):
                continue
            if m.a * m.d - m.b * m.c > 0:              # a mirrored letter (some Arabic fonts are drawn so) says nothing
                ways[(round(math.degrees(math.atan2(m.b, m.a)) / 90) - at) % 4] += 1
    finally:
        tp.close()
    most = max(range(4), key=lambda i: ways[i])
    return most * 90 if ways[most] >= 12 and ways[most] >= 0.7 * sum(ways) else 0


def _page_picture(page, size: float, long_side: bool = False):
    """An open PDFium page as a picture, upright, `size` pixels wide (or along its long side). The caller holds the lock."""
    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness import pdfpages as PP
    try:
        turn = _turn(page)
    except Exception as e:  # noqa: BLE001 - then it is shown as it lies
        swallowed(e, "docfigures._turn")
        turn = 0
    w, h = page.get_size()
    if turn in (90, 270):
        w, h = h, w
    return PP.rotate_by(PL.page_image(page, scale=size / max(1.0, w, h if long_side else 0)), turn)


def _png(im, tight: bool = True) -> bytes:
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=tight)             # tight: a tenth smaller, and three times as long
    return buf.getvalue()


def _pictures(pdf: Path, pages: list[int], width: int = WIDTH) -> dict:
    """{page number: its picture, upright}; a page that can't be drawn is left out."""
    from meshpool_harness import pdfium_lock as PL
    imgs = {}
    with PL.document(pdf) as doc:                   # PDFium under the app-wide lock; pages closed before the doc
        for n in pages:
            if not 1 <= n <= len(doc):
                continue
            try:
                pg = doc[n - 1]
                try:
                    imgs[n] = _page_picture(pg, width)
                finally:
                    pg.close()
            except Exception:  # noqa: BLE001 - one bad page does not stop the rest
                continue
    return imgs


def _render_pdf(pdf: Path, pages: list[int], width: int = WIDTH) -> dict[int, bytes]:
    return {n: _png(im) for n, im in _pictures(pdf, pages, width).items()}


def _office_pdf(p: Path, tmp: str, seconds: int = 240) -> Path | None:
    """The file as a PDF, through the kept LibreOffice (engines.forge.common.soffice_convert)."""
    import sys
    app = Path(__file__).resolve().parents[1]
    if str(app) not in sys.path:
        sys.path.insert(0, str(app))
    try:
        from engines.forge.common import soffice_convert
        pdf = soffice_convert(str(p), "pdf", tmp, timeout=seconds)
        return pdf if pdf and Path(pdf).is_file() else None
    except Exception as e:  # noqa: BLE001 - no LibreOffice: the note alone
        swallowed(e, "docfigures._office_pdf")
        return None


def _hidden(p: Path) -> tuple[int, list[int]]:
    """(slides in a PowerPoint file, the hidden ones: LibreOffice leaves them out, so the pages after them move up)."""
    from pptx import Presentation
    show = [s._element.get("show") != "0" for s in Presentation(str(p)).slides]
    return len(show), [i for i, on in enumerate(show, 1) if not on]


def _numbers(p: Path, drawn: int) -> tuple[list[int], int, list[int]]:
    """(the number of each drawn page, the pages of the file, the hidden slides)."""
    if _real(p) in SLIDES:
        try:
            total, hidden = _hidden(p)
            if total - len(hidden) == drawn:
                return [n for n in range(1, total + 1) if n not in hidden], total, hidden
        except Exception as e:  # noqa: BLE001 - counted as they are drawn
            swallowed(e, "docfigures._numbers")
    return list(range(1, drawn + 1)), drawn, []


def _version(p: Path) -> str:
    """The file as it is now: the same page of a file that was changed is another page."""
    try:
        return f"{p.resolve()}|{p.stat().st_mtime_ns}"
    except OSError:
        return str(p)


def page_images(path, figs: list, cap: int = CAP, width: int = WIDTH, most: int | None = None) -> list[dict]:
    """The pages that hold these figures as pictures, upright, at most `cap`, in page order; `most`: characters of base64 for
    all of them. [] when they cannot be drawn (no PDF renderer, no LibreOffice for a Word or PowerPoint file)."""
    from meshpool_harness import pdfium_lock as PL
    p = Path(path)
    ext = _real(p)
    if ext not in EXTS or not figs or cap < 1:
        return []
    try:
        with tempfile.TemporaryDirectory(prefix="mh_fig_") as tmp:
            pages = sorted({f["page"] for f in figs if f.get("page")})
            pdf = p if ext == ".pdf" else _office_pdf(p, tmp)
            if pdf is None:
                return []
            at = {n: n for n in pages}
            if ext in SLIDES:
                at = {n: i for i, n in enumerate(_numbers(p, PL.page_count(pdf))[0], 1)}
            elif ext == ".docx":              # Word: the pages are known once it is laid out
                at = {f["page"]: f["page"] for f in _pdf_figs(pdf, scans=False)}
                pages = sorted(at)
            pages = [n for n in pages if n in at][:cap]
            got = _pictures(pdf, [at[n] for n in pages], width)
    except Exception as e:  # noqa: BLE001
        swallowed(e, "docfigures.page_images")
        return []
    unit, out = "slide" if ext in SLIDES else "page", []
    share = (_chars() if most is None else most) // max(1, len(got))
    for n in pages:
        if at[n] in got:
            mime, data = _fit(got[at[n]], share)
            out.append({"page": n, "pages": [n], "file": _version(p), "mime": mime, "data": data, "label": f"{p.name}, {unit} {n}:"})
    return out


# ---------- the pages of a deck ----------------------------------------------------------------------------------------
@dataclass
class Shown:
    images: list = field(default_factory=list)
    pages: list = field(default_factory=list)       # the numbers of the pages on them
    total: int = 0                                  # pages of the file
    hidden: list = field(default_factory=list)      # hidden slides: they can't be drawn
    small: bool = False                             # four pages on a picture


def is_deck(path, asked: str = "") -> bool:
    """Slides: a PowerPoint file, or a PDF that pdf_kind takes for one (or for slides printed on a sheet)."""
    p = Path(path)
    ext = _real(p)
    if ext != ".pdf":
        return ext in SLIDES or ext in OLD_SLIDES
    from meshpool_harness import pdf_kind
    k = pdf_kind.kind(p, asked)
    return k.kind == "deck" or k.per_sheet > 1


def _chars() -> int:
    """Characters of pictures one message may bring: two thirds of what is taken for too big a request (agent/core.py)."""
    try:
        return int(os.environ.get("MH_BIG_REQUEST", "3000000")) * 2 // 3
    except ValueError:
        return 2_000_000


@dataclass
class Room:
    """What a message still has room for, and what the chat offers. The person's own pictures go first."""
    slots: int = PICTURES
    chars: int = field(default_factory=_chars)
    looks: tuple = LOOKS                            # the tools of this chat that show a page
    seen: object = None                             # path -> the pages of it that are pictures in this chat already


def _jpeg(im, quality: int) -> str:
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=quality)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def _fit(im, most: int) -> tuple[str, str]:
    """(mime, base64) of a picture in at most `most` characters: as PNG when it is lines and letters, else as a photo, then
    smaller."""
    photo = _jpeg(im, 85)
    if len(photo) < 500_000:                          # packing a photo as PNG takes seconds, to be thrown away
        data = base64.b64encode(_png(im, False)).decode("ascii")
        if len(data) <= min(most, 350_000):
            return "image/png", data
    while len(photo) > most and max(im.size) >= 400:
        photo = _jpeg(im, 70)
        if len(photo) > most:
            im = im.resize((im.width * 3 // 4, im.height * 3 // 4))
            photo = _jpeg(im, 85)
    return "image/jpeg", photo


def _together(tiles: list) -> object:
    """Up to four pages on one picture, each under its number."""
    from PIL import Image, ImageDraw, ImageFont
    w, h, bar = max(t.width for _, t in tiles), max(t.height for _, t in tiles), 24
    sheet = Image.new("RGB", (w * min(2, len(tiles)) + 8 * (len(tiles) > 1), (h + bar) * ((len(tiles) + 1) // 2)), "#5F6B76")
    pen = ImageDraw.Draw(sheet)
    for i, (n, t) in enumerate(tiles):
        x, y = (i % 2) * (w + 8), (i // 2) * (h + bar)
        pen.text((x + 6, y + 2), str(n), fill="white", font=ImageFont.load_default(17))
        sheet.paste(t, (x, y + bar))
    return sheet


_NAMED = re.compile(r"(?:\b(?:slides?|pages?|pp?\.|diapos?(?:itives?)?)|(?:ال)?(?:شريحة|شرائح|صفحة|صفحات|سلايد))\s*(?:no\.?|number|n°|رقم)?\s*"
                    r"(\d{1,4}(?:\s*(?:-|–|to|and|,|&|à|et|و|إلى)\s*\d{1,4})*)", re.I)


def _named_pages(question: str) -> list[int]:
    """The pages a message names: "slide 12", "pages 3 to 5", "الشريحة ٤"."""
    out: list[int] = []
    for m in _NAMED.finditer(MF.without_note(str(question or ""))[:QUESTION_MAX]):
        for a, b in re.findall(r"(\d+)(?:\s*(?:-|–|to|à|إلى)\s*(\d+))?", m[1]):
            out += range(int(a), min(int(b or a), int(a) + 7) + 1)
    return list(dict.fromkeys(out))


def _about(pdf: Path, question: str, few: int = 2) -> list[int]:
    """The pages of a long deck whose words are those of the question, the best first."""
    from meshpool_harness import pdfium_lock as PL
    want = _words(MF.without_note(question))
    if len(want) < 2:
        return []
    score = []
    with PL.document(pdf) as doc:
        for i in range(min(len(doc), 400)):
            page = doc[i]
            try:
                tp = page.get_textpage()
                try:
                    score.append((len(want & _words(tp.get_text_range())), -i))
                finally:
                    tp.close()
            finally:
                page.close()
    return [1 - i for n, i in sorted(score, reverse=True)[:few] if n >= 2]


def deck_pictures(path, question: str = "", slots: int = PICTURES, most: int | None = None, only: set | None = None,
                  skip=(), seconds: float = DRAW_S, office: int = OFFICE_S) -> Shown:
    """The pages of a deck as pictures: one page on each when they fit in `slots` pictures, else four, so that 32 pages go
    along and not 8. In file order, but a page the question names comes first and large. `most`: characters of base64 for all
    of them. `only`: the pages asked for; `skip`: those the model has. Never raises."""
    p, out = Path(path), Shown()
    most = _chars() if most is None else most
    try:
        with tempfile.TemporaryDirectory(prefix="mh_deck_") as tmp:
            pdf = p if _real(p) == ".pdf" else _office_pdf(p, tmp, office)
            if pdf is not None:
                _draw_deck(p, pdf, question, slots, most, only, skip, time.monotonic() + seconds, out)
    except Exception as e:  # noqa: BLE001 - the text stands without them
        swallowed(e, "docfigures.deck_pictures")
    return out


def _draw_deck(p: Path, pdf: Path, question: str, slots: int, most: int, only, skip, until: float, out: Shown) -> None:
    from meshpool_harness import pdfium_lock as PL
    from meshpool_harness import pdfpages as PP
    numbers, out.total, out.hidden = _numbers(p, PL.page_count(pdf))
    at = {n: i for i, n in enumerate(numbers) if (only is None or n in only) and n not in skip}
    if slots < 1 or not at or most < 60_000:
        return
    unit = "slide" if _real(p) in SLIDES | OLD_SLIDES else "page"
    groups = [[n] for n in at]
    if len(at) > slots:
        first = [n for n in _named_pages(question) if n in at][:max(1, slots // 2)]
        if not first and len(at) > slots * ON_ONE and question:
            first = [numbers[i - 1] for i in _about(pdf, question) if numbers[i - 1] in at][:slots // 2]
        rest = [n for n in at if n not in first]
        groups = [[n] for n in first] + [rest[i:i + ON_ONE] for i in range(0, len(rest), ON_ONE)]
        groups, out.small = groups[:slots], True
    with PP.opened(pdf) as doc:
        for group in groups:
            tiles = []
            for n in group:
                if time.monotonic() > until and (tiles or out.images):
                    break
                try:
                    with PL.LOCK:                      # page by page: other threads read PDFs in between
                        page = doc[at[n]]
                        try:
                            tiles.append((n, _page_picture(page, WIDTH if len(group) == 1 else SMALL, True)))
                        finally:
                            page.close()
                except Exception as e:  # noqa: BLE001 - one bad page does not stop the rest
                    swallowed(e, "docfigures._draw_deck")
            if not tiles:
                continue
            on = [n for n, _ in tiles]
            mime, data = _fit(tiles[0][1] if len(tiles) == 1 else _together(tiles), most // len(groups))
            out.images.append({"page": on[0], "pages": on, "file": _version(p), "mime": mime, "data": data,
                               "label": f"{p.name}, {unit}{'s' if len(on) > 1 else ''} {_span(on)}:"})
            out.pages += on
    out.small = any(len(im["pages"]) > 1 for im in out.images)


def _span(pages) -> str:
    """1, 2, 3, 7 -> "1 to 3 and 7"."""
    runs: list[list[int]] = []
    for n in sorted(pages):
        if runs and n == runs[-1][1] + 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    bits = [x for a, b in runs for x in ([f"{a} to {b}"] if b > a + 1 else dict.fromkeys((str(a), str(b))))]
    return bits[0] if len(bits) == 1 else ", ".join(bits[:-1]) + " and " + bits[-1]


def _count(p: Path) -> int:
    """The pages of a deck, without drawing it; 0 when that can't be said."""
    from meshpool_harness import pdfium_lock as PL
    try:
        return PL.page_count(p) if _real(p) == ".pdf" else _hidden(p)[0]
    except Exception as e:  # noqa: BLE001
        swallowed(e, "docfigures._count")
        return 0


def deck_note(path, got: Shown | None, looks=LOOKS) -> str:
    """What the model is told about the pages of a deck: how many of how many it sees, and how to see the others. got: None for
    a model that can't look at pictures. looks: the tools of this chat that show a page."""
    p = Path(path)
    unit = "slide" if _real(p) in SLIDES | OLD_SLIDES else "page"
    if got is None:
        n = _count(p)
        return (f"[meshpool] {p.name} is a deck" + (f" of {n} {unit}{'s' if n != 1 else ''}" if n else "") + ". This model can't look at "
                f"pictures, so no {unit} is sent as one: you have only the words, not the charts, colours and layout. Say so where it matters.")
    if got.hidden:                                    # view_output counts the slides that are drawn, not the slide's own number
        looks = tuple(t for t in looks if t != "view_output")
    if not got.images:
        return (f"[meshpool] The {unit}s of {p.name} are not shown to you as pictures" + (
                f": there is no room for them in this message. {_how(p, looks, 1, got.total, unit)}" if got.total else
                " because they could not be drawn here. You have only the words: do not say how it looks."))
    left = [n for n in range(1, got.total + 1) if n not in got.pages and n not in got.hidden]
    said = f"[meshpool] {len(got.pages)} of {got.total} {unit}s shown: {p.name}, {unit}{'s' if len(got.pages) > 1 else ''} {_span(got.pages)}"
    said += (", as pictures after this text" + (f", up to {ON_ONE} on each, every one under its number" if got.small else "")) + "."
    if got.hidden:
        many = len(got.hidden) > 1
        said += f" {unit.capitalize()}{'s' if many else ''} {_span(got.hidden)} {'are' if many else 'is'} hidden in the file and can't be drawn."
    if left:
        said += f" You have not seen the others. {_how(p, looks, left[0], got.total, unit)}"
    elif got.small and "view_output" in looks:
        said += f" To see one large, call view_output with pages, for example \"{got.pages[0]}\"."
    return said


def _how(p: Path, looks, first: int, total: int, unit: str) -> str:
    if not looks:
        return f"Say which {unit}s you did not see when the answer depends on them."
    span = f"{first}-{min(total, first + 7)}" if total > first else str(first)
    return f"To see them, call {' or '.join(looks)} on it with pages, for example \"{span}\"."


def for_read(path, pages=None, skip=(), slots: int = 4, listed: bool = True) -> list[dict]:
    """The pictures that go with a read of this file: of a deck the pages that were read, of another file those with figures
    (listed: the reader named some). skip: the pages the model has already."""
    p = Path(path)
    if slots < 1 or not p.is_file():
        return []
    if not is_deck(p):
        if not listed:
            return []
        if _real(p) == ".docx":                       # its pages are known once it is laid out
            return [im for im in page_images(p, figures(p), cap=slots + len(skip)) if im["page"] not in skip][:slots]
        return page_images(p, [f for f in in_pages(figures(p), pages, p) if f["page"] not in skip], cap=slots)
    got = deck_pictures(p, slots=slots, only=_page_set(pages, p), skip=skip, seconds=2 * DRAW_S, office=120)
    if got.images and len(got.pages) + len(set(skip)) < got.total:
        got.images[0]["label"] = f"[{len(got.pages)} of {got.total} pages shown now: {_span(got.pages)}]\n" + got.images[0]["label"]
    return got.images


# ---------- a question about a chart -----------------------------------------------------------------------------------
_STOP = {"chart", "charts", "figure", "figures", "graph", "graphs", "diagram", "image", "images", "picture", "looking",
         "what", "which", "where", "when", "does", "show", "shows", "this", "that", "their", "there", "they", "with",
         "from", "about", "report", "file", "document", "deck", "slide", "page", "have", "your", "into", "them"}


def _words(text: str) -> set[str]:
    return {w[:6] for w in re.findall(r"[a-z][a-z-]{3,}", str(text or "").lower()) if w not in _STOP}


_DOC_EXT = re.compile(r"\.(?:pdf|docx|pptx|pptm|ppsx)\b", re.I)
_NAME_CH = re.compile(r"[\w .()\-]")
NAME_MAX = 160                  # characters before ".pdf" looked at for the name (and the words before it)
QUESTION_MAX = 8_000            # characters of a message searched for document names


def _named_docs(question: str) -> list[str]:
    """The "... name.pdf" runs in a message: each extension with the name characters just before it, at most NAME_MAX.
    Linear in the message: the old lazy pattern retried from every start and took 56 s on 80 KB."""
    own = str(question or "").split("\n\n​")[0][:QUESTION_MAX]
    out, prev = [], 0
    for m in _DOC_EXT.finditer(own):
        k = m.start()
        stop = max(prev, k - NAME_MAX)
        while k > stop and _NAME_CH.match(own[k - 1]):
            k -= 1
        if k < m.start():
            out.append(own[k:m.end()])
        prev = m.end()
    return out


def docs_in_chat(root, messages: list, question: str = "") -> list[Path]:
    """The PDF, Word and PowerPoint files this chat is about, newest first: named in the question, attached to a
    message ("Attached files (in ...): a.pdf, b.docx") or read with read_document."""
    root = Path(root or ".")
    seen: list[Path] = []

    def add(name: str):
        name = str(name or "").strip().strip("`'\"")
        if not name or Path(name).suffix.lower() not in EXTS:
            return
        q = Path(name)
        q = q if q.is_absolute() else root / q
        try:
            if q.is_file() and q.resolve() not in [x.resolve() for x in seen]:
                seen.append(q)
        except OSError:
            pass
    for m in _named_docs(MF.without_note(question)):
        words = m.split()                    # "the chart in report.pdf": the name is the shortest tail that exists
        for k in range(1, len(words) + 1):
            n = len(seen)
            add(" ".join(words[-k:]))
            if len(seen) > n:
                break
    for nm in chat_folder_files(question, root):          # and the files sent with it
        add(nm)
    if seen:
        return seen[:2]
    import json
    for m in reversed(messages or []):
        c = m.get("content")
        text = c if isinstance(c, str) else " ".join(x.get("text", "") for x in c or [] if isinstance(x, dict)) \
            if isinstance(c, list) else ""
        if m.get("role") == "user":
            for nm in MF.paths(text, root):
                add(nm)
        for tc in m.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if str(fn.get("name", "")).endswith("read_document"):
                try:
                    add((json.loads(fn.get("arguments") or "{}") or {}).get("path", ""))
                except (ValueError, AttributeError):
                    pass
        if len(seen) >= 2:
            break
    return seen[:2]


TEXT_CAP = 30_000               # characters of an attached file's text that go with the message
TEXT_FILES = 2                  # attached files whose text goes with it; the others are named


def chat_folder_files(question: str, root=None) -> list[str]:
    """The files sent with this message, wherever they are kept: the chat's own folder, the project folder, or meshpool's
    attachments. This looked for the first of these only, so an ordinary upload never reached the model with its message."""
    return MF.paths(str(question or "").split("\n\n\u200b")[0], root)


def _sent_with_chat(p: Path, root) -> bool:
    """p is where files sent with a message are kept: the chat's folder or meshpool's attachments. A line pasted from a page
    or a mail that names another file of this computer brings nothing."""
    from meshpool_harness import config as C
    p = p.resolve()
    return any(p.is_relative_to(d.resolve()) for d in (Path(root or "."), C.runs_dir() / "_uploads"))


def _text_now(p: Path) -> str:
    """The text that goes with the message: what the file itself holds. Reading a scanned page takes a model or many
    seconds, before the message is even kept, so such pages are named and left to read_document, which shows its progress.
    "" for a file that is all pictures, or cannot be read."""
    from meshpool_harness import docread
    slow, bare = [], False
    if p.suffix.lower() == ".pdf":
        try:
            from meshpool_harness import pdfium_lock as PL
            from meshpool_harness import pdfpages as PP
            infos = PP.classify(p, list(range(min(PL.page_count(p), docread.PDF_PAGES))))
            slow = [i.index + 1 for i in infos if i.needs_reading or i.has_pictures]
            bare = not any(i.text.strip() for i in infos)
        except Exception:  # noqa: BLE001 - locked or damaged: the reader says it in words
            slow = []
    if slow and bare:
        return ""
    text = str(docread.extract(p, max_chars=TEXT_CAP, ocr="never" if slow else "auto") or "").strip()
    if text and len(text) >= TEXT_CAP:
        text += "\n[meshpool] The text above is cut here. Read the rest with read_document."
    if text and slow:
        some = ", ".join(map(str, slow[:12])) + (f" and {len(slow) - 12} more" if len(slow) > 12 else "")
        text += (f"\n[meshpool] Page{'s' if len(slow) > 1 else ''} {some} may hold more than this text, or other words: a scan, a picture, "
                 "or a text layer that looks wrong. Read them with read_document before you rely on them.")
    return text


def _meant(p: Path, words: str) -> bool:
    """The person's words name this file ("what does lease 7 say?")."""
    return p.name.lower() in words or len(p.stem) > 3 and bool(re.search(rf"(?<!\w){re.escape(p.stem.lower())}(?!\w)", words))


def for_attachments(root, question: str, see: bool, cap: int = CAP, room: Room | None = None) -> tuple[str, list]:
    """The PDF, Word and PowerPoint files sent with this message reach the model as text, with the pages of a deck, or the
    pages of a report that hold figures, as images (Daniel, round 3: the model saw three chart pages, no text, and asked him
    to paste the report). At most
    TEXT_FILES of them, those the words name first; the note says which others were not read. ("", []) when the message
    has no such file."""
    from meshpool_harness import attach_notes as AN
    docs, others = [], []
    for name in dict.fromkeys(chat_folder_files(question, root)):
        q = Path(root or ".") / name
        try:
            if q.is_file() and _sent_with_chat(q, root):
                (docs if q.suffix.lower() in EXTS else others).append(q)
        except (OSError, ValueError):
            pass
    if not docs:
        return "", []
    words = MF.without_note(question).split("\n\n\u200b")[0].lower()
    docs.sort(key=lambda p: not _meant(p, words))
    parts, read, show, shut = [], [], [], []
    told = str(question).partition("\n\n\u200b")[2]       # what the app said of a file already (attach_notes.told)
    for d in docs[:TEXT_FILES + 2]:                     # one that cannot be read leaves its place to the next
        if len(read) == TEXT_FILES:
            break
        try:
            text = _text_now(d)
        except Exception:  # noqa: BLE001 - a file that cannot be read is left to read_document
            continue
        if text.startswith("# "):                       # what every reader puts above a file's text
            parts.append(f"[meshpool] The text of the attached file {d.name}:\n{text}")
            read.append(d)
            show.append(d)
        elif not text:                                   # all pictures: no words to send, but its pages can be looked at
            show.append(d)
        else:                                            # locked, damaged, blank: a sentence that says so, once
            shut.append(d)
            if text not in told:
                parts.append(f"[meshpool] The attached file {d.name} was not read: {text}")
    left = [p.name for p in docs if p not in read and p not in shut] + [p.name for p in others if AN.kind(p.name) == "document"]
    if read and left:
        parts.append(f"[meshpool] Read at once, with the text above: {'; '.join(p.name for p in read)}. Not read yet: {'; '.join(left)}. "
                     "Read those you need with read_document before you answer about them, and say which you did not read.")
    note_, images = for_question(root, [], question, see, cap, docs=show[:TEXT_FILES], room=room)
    return "\n\n".join(parts + ([note_] if note_ else [])), images


def for_question(root, messages: list, question: str, see: bool, cap: int = CAP, docs: list | None = None,
                 room: Room | None = None) -> tuple[str, list]:
    """For a message that names a chart or figure: (a note on where the figures are in this chat's documents, the
    page pictures when the model takes images). ("", []) for any other message, or when no document has figures.
    docs: the files sent with the message, which need not name a figure (for_attachments); of a deck its pages go along."""
    if docs is None and not asks_about_figures(question):
        return "", []
    room = room or Room()
    sent, want = docs is not None, _words(question)
    work = []                                         # (file, its figures, is it a deck): those with something to show
    for doc in docs if sent else docs_in_chat(root, messages, question):
        figs, deck = figures(doc), is_deck(doc, question)
        if figs or deck and (sent or _named_pages(question)):
            work.append((doc, figs, deck))
    if not work:
        return "", []
    notes, images = [], []
    slots, chars, until = room.slots, room.chars, time.monotonic() + DRAW_S
    for i, (doc, figs, deck) in enumerate(work):
        mine, share = math.ceil(slots / (len(work) - i)), chars // (len(work) - i)       # what one leaves goes to the next
        ranked = sorted(figs, key=lambda f: (-len(want & _words(f.get("text", ""))), f.get("page") or 0))
        pick = sorted(ranked[:max(1, min(mine, cap))], key=lambda f: f.get("page") or 0)
        has = room.seen(doc) if see and room.seen and not sent else set()
        need = set(_named_pages(question)) or (set(range(1, _count(doc) + 1)) if deck else {f.get("page") for f in pick})
        got: list = []
        if has and need <= has:                       # sent earlier in this chat, and the model still has them
            notes.append(f"[meshpool] You have the pictures of {doc.name} from earlier in this chat: {_span(has)}. Look at them there.")
        elif deck and see:
            shown = deck_pictures(doc, question, mine, share, seconds=max(1.0, until - time.monotonic()))
            got = shown.images
            notes.append(deck_note(doc, shown, room.looks))
        elif deck:
            notes.append("\n".join([deck_note(doc, None)] + ([note(doc, figs)] if figs and not sent else [])))
        else:
            got = page_images(doc, pick, cap=min(mine, cap), most=share) if see else []
            n = ("The attached file has figures.\n" if sent else "The user asks about a chart or figure.\n") + note(doc, figs)
            if got:
                n += "\nThe pages with figures follow as images: " + ", ".join(g["label"].rstrip(":") for g in got) + "."
            elif see and mine < 1:
                n += "\nThis message has no room for the pages as pictures" + (f": look at them with {' or '.join(room.looks)}." if room.looks else ".")
            elif see:
                n += "\nThe pages could not be drawn as pictures here, so you cannot see the figures."
            else:
                n += "\nThis model cannot see images, so you cannot see the figures."
            notes.append("[meshpool] " + n)
        images += got
        slots -= len(got)
        chars -= sum(len(g["data"]) for g in got)
    return "\n\n".join(notes), images
