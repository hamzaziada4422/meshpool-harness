"""Look at anything visual: turn a file the agent made (web page, SVG, image, PDF, slides, workbook, document, CSV)
into PNG pictures it can inspect. Models that can see get the pictures; models that cannot get the text read out of
them (OCR) plus the page size, so every visual output can still be checked.

render(path, pages, out_dir, launch) -> {"shots": [(label, Path)], "notes": [str]}
"""
from __future__ import annotations

import csv
import html
import re
import tempfile
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp"}
WEB = {".html", ".htm", ".svg"}
OFFICE = {".pptx", ".ppt", ".docx", ".doc", ".odt", ".odp", ".ods", ".xlsx", ".xls", ".rtf"}
TABLE = {".csv", ".tsv"}
MAX_PAGES = 8
MAX_SHEET_PAGES = 32
DECK = {".pptx", ".ppt", ".odp"}
LOOK_QUESTIONS = (
    "Look at each page you wrote as its reader; a page the person gave you stays as it is. 1. Is the title true for every figure on the page "
    "(\"the only one\", \"the highest\")? 2. Is a part of the page empty, crowded or cut off? "
    "3. Does a chart or a figure say again what stands beside it? 4. Does one colour mean one thing "
    "in the whole deck? 5. Does a condition that matters stand only in small print? "
    "6. Does a bold start name what its line says? 7. Is something they asked to see missing, such as a measure of a comparison? Name each page "
    "that fails, repair all of them in one go, look at those once more, then stop.")


def kind(path: str) -> str:
    s = Path(path).suffix.lower()
    if s in IMAGES:
        return "image"
    if s in WEB:
        return "web"
    if s == ".pdf":
        return "pdf"
    if s in OFFICE:
        return "office"
    if s in TABLE:
        return "table"
    return ""


def _pick(pages, n: int) -> list[int]:
    """0-based page numbers: all up to MAX_PAGES by default, or the ones asked for ("1,3" or [1, 3] or "2-4")."""
    if not pages:
        return list(range(min(n, MAX_PAGES)))
    want: list[int] = []
    items = pages if isinstance(pages, (list, tuple)) else str(pages).split(",")
    for it in items:
        s = str(it).strip()
        if "-" in s:
            a, _, b = s.partition("-")
            if a.strip().isdigit() and b.strip().isdigit():
                want += range(int(a), int(b) + 1)
        elif s.isdigit():
            want.append(int(s))
    return [p - 1 for p in dict.fromkeys(want) if 0 < p <= n][:MAX_PAGES]


texts: dict = {}          # picture file -> the text the file itself holds, for models that cannot see


def _numbers(src: Path | None, drawn: int) -> tuple[list[int], int, list[str]]:
    """(the slide's own number of each drawn page, the slides of the file, what to say of hidden ones). LibreOffice leaves a hidden
    slide out, so "pages 3" showed slide 4."""
    if src is None:
        return list(range(1, drawn + 1)), drawn, []
    from meshpool_harness import docfigures as DF
    own, n, hidden = DF._numbers(src, drawn)
    many = len(hidden) > 1
    return own, n, [f"Slide{'s' if many else ''} {DF._span(hidden)} {'are' if many else 'is'} hidden in the file and can't be drawn."] if hidden else []


def _pdf_pages(pdf: Path, pages, out: Path, stem: str, width: int = 1200, src: Path | None = None) -> tuple[list, list]:
    """src: the deck the PDF was drawn from, whose slides are numbered in their own way."""
    from meshpool_harness import docfigures as DF
    from meshpool_harness import pdfium_lock as PL
    with PL.document(pdf) as doc:                   # PDFium under the app-wide lock; pages closed before the doc
        own, n, hidden = _numbers(src, len(doc))
        shots = []
        for i in [own.index(k + 1) for k in _pick(pages, n) if k + 1 in own] if pages else _pick(None, len(doc)):
            page = doc[i]
            try:
                f = out / f"{stem}-p{own[i]:02d}.png"
                DF._page_picture(page, width).save(f, optimize=True)            # upright, whatever way the page lies
                shots.append((f"page {own[i]} of {n}", f))
                try:
                    tp = page.get_textpage()
                    try:
                        texts[f] = tp.get_text_range().strip()
                    finally:
                        tp.close()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "view._pdf_pages")
            finally:
                page.close()
        notes = [f"{n} page{'s' if n != 1 else ''} in all."] + ([f"Showing the first {MAX_PAGES}; ask for others with pages."] if len(doc) > MAX_PAGES and not pages else []) + hidden
        return shots, notes


def _pdf_n(pdf: Path) -> int:
    from meshpool_harness import pdfium_lock as PL
    with PL.document(pdf) as doc:
        return len(doc)


def _deck_sheets(pdf: Path, out: Path, stem: str, width: int = 1200, src: Path | None = None) -> tuple[list, list]:
    """All pages of a long deck, at most MAX_SHEET_PAGES, as 2 by 2 sheets (engines.forge.review.contact_sheets)."""
    from engines.forge.review import contact_sheets
    from meshpool_harness import docfigures as DF
    from meshpool_harness import pdfium_lock as PL
    with PL.document(pdf) as doc:
        drawn = len(doc)
        own, n, hidden = _numbers(src, drawn)
        pngs, page_text = [], {}
        for i in range(min(drawn, MAX_SHEET_PAGES)):
            page = doc[i]
            try:
                f = out / f"{stem}-p{own[i]:02d}.png"
                DF._page_picture(page, width).save(f, optimize=True)
                pngs.append((own[i], f))
                try:
                    tp = page.get_textpage()
                    try:
                        page_text[own[i]] = tp.get_text_range().strip()
                    finally:
                        tp.close()
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "view._deck_sheets")
                    page_text[own[i]] = ""
            finally:
                page.close()
    shots = []
    for k, (nums, blob) in enumerate(contact_sheets(pngs), 1):
        f = out / f"{stem}-s{k:02d}.png"
        f.write_bytes(blob)
        a, b = nums[0], nums[-1]
        shots.append((f"pages {a} to {b} of {n}", f))
        texts[f] = "\n".join(f"page {i} of {n}\n{page_text.get(i, '')}".rstrip() for i in nums)
    notes = [f"{n} page{'s' if n != 1 else ''} in all.",
             ("Every page is" if drawn <= MAX_SHEET_PAGES else f"Only the first {MAX_SHEET_PAGES} are")
             + " shown small. Ask for pages to see one large" + (" or to see the others." if drawn > MAX_SHEET_PAGES else "."), *hidden]
    return shots, notes


def _table_html(path: Path) -> str:
    import io
    import itertools

    from meshpool_harness.csv_shape import without_sep_line
    from meshpool_harness.docread import decode_text, sniff_delimiter
    with path.open("rb") as fh:                  # 200 rows are drawn: the start of a big file is enough
        raw = fh.read(2_000_001)
    text = decode_text(raw[:2_000_000], cut=len(raw) > 2_000_000)
    delim = "\t" if path.suffix.lower() == ".tsv" else sniff_delimiter(text)
    rows = list(itertools.islice(csv.reader(io.StringIO(without_sep_line(text), newline=""), delimiter=delim), 200))
    head, body = (rows[0], rows[1:]) if rows else ([], [])
    tr = lambda cells, tag: "<tr>" + "".join(f"<{tag}>{html.escape(c)}</{tag}>" for c in cells) + "</tr>"
    return ("<!doctype html><meta charset=utf-8><style>body{font:14px system-ui;margin:16px}table{border-collapse:collapse}"
            "td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}th{background:#f3f3f3}</style><table>"
            + tr(head, "th") + "".join(tr(r, "td") for r in body) + "</table>")


def _screenshot_page(launch, url: str, out_file: Path, width: int, full: bool = True):
    browser = launch()
    try:
        ctx = browser.new_context(viewport={"width": width, "height": 800}, device_scale_factor=1)
        page = ctx.new_page()
        page.goto(url, wait_until="load", timeout=20000)
        page.wait_for_timeout(400)
        page.screenshot(path=str(out_file), full_page=full)
        try:
            texts[out_file] = page.inner_text("body", timeout=3000).strip()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "view._screenshot_page")
        ctx.close()
    finally:
        browser.close()


def _as_finished(p: Path, tmp: Path) -> Path:
    """A workbook as it stands when the turn is over: xl_charts sets a sheet without a page set-up to one page wide then, and the look
    before that showed a table cut over three pages, to be "fixed" (covenant case, 26 Dec 2026). On a copy; the file stays as it is."""
    if p.suffix.lower() != ".xlsx":
        return p
    import shutil

    from meshpool_harness import xl_charts
    copy = tmp / "as-finished" / p.name
    copy.parent.mkdir()
    try:
        shutil.copyfile(p, copy)
        xl_charts.free_charts(copy)
        xl_charts.print_one_page_wide(copy)
    except Exception as e:  # noqa: BLE001 - then it is drawn as it is
        swallowed(e, "view._as_finished")
        return p
    return copy


def render(path: str, pages=None, out_dir: Path | None = None, launch=None, width: int = 1280) -> dict:
    p = Path(path).expanduser()
    if not p.is_absolute():
        import os
        base = Path(os.environ.get("MESHPOOL_PROJECT") or Path.cwd())
        rel, p = p, base / p
        # "work/deck.pptx" asked from inside the folder named work: the path repeats the project's own name
        if not p.exists() and len(rel.parts) > 1 and rel.parts[0] == base.name and (base / Path(*rel.parts[1:])).exists():
            p = base / Path(*rel.parts[1:])
    if not p.exists():
        raise FileNotFoundError(f"There is no file at {p}.")
    k = kind(str(p))
    if not k:
        raise ValueError(f"I can't draw a {p.suffix or 'file like this'}. It works for web pages, SVG, images, PDF, "
                         "slides, documents, workbooks and CSV.")
    texts.clear()
    from meshpool_harness import tempdirs                # no folder given: one that is removed again
    out = Path(out_dir) if out_dir else Path(tempdirs.short_lived("view_"))
    out.mkdir(parents=True, exist_ok=True)
    import hashlib
    # the folder's own hash in the name: a/report.pdf and b/report.pdf in one shared views folder kept overwriting
    # each other's pictures
    stem = f"{p.stem}-{hashlib.sha1(str(p.resolve()).encode('utf-8', 'surrogatepass')).hexdigest()[:6]}"
    shots: list = []
    notes: list[str] = []
    if k == "image":
        from PIL import Image
        with Image.open(p) as im:
            notes.append(f"Image, {im.width} by {im.height} pixels.")
            f = out / f"{stem}.png"
            im.convert("RGB").save(f, optimize=True)
        shots.append(("image", f))
    elif k == "pdf":
        shots, notes = _pdf_pages(p, pages, out, stem)
    elif k == "office":
        from engines.forge.common import soffice_convert
        with tempfile.TemporaryDirectory() as tmp:
            pdf = soffice_convert(str(_as_finished(p, Path(tmp))), "pdf", tmp)
            if p.suffix.lower() in DECK and not pages and _pdf_n(pdf) > MAX_PAGES:
                shots, notes = _deck_sheets(pdf, out, stem, src=p)
            else:
                shots, notes = _pdf_pages(pdf, pages, out, stem, src=p if p.suffix.lower() in DECK else None)
        _own_text(p, shots)
    elif k == "web":
        if launch is None:
            raise RuntimeError("No browser is available to draw this page.")
        f = out / f"{stem}.png"
        url = p.resolve().as_uri()
        if p.suffix.lower() == ".svg":                       # a bare SVG document cannot be screenshotted whole
            wrap = out / f"{stem}-svg.html"
            wrap.write_text(f'<!doctype html><body style="margin:0;background:#fff"><img src="{url}" style="max-width:100%"></body>', encoding="utf-8")
            url = wrap.as_uri()
        _screenshot_page(launch, url, f, width)
        shots.append((f"full page at {width} px wide", f))
    elif k == "table":
        if launch is None:
            raise RuntimeError("No browser is available to draw this table.")
        tmp_html = out / f"{stem}-table.html"
        tmp_html.write_text(_table_html(p), encoding="utf-8")
        f = out / f"{stem}.png"
        _screenshot_page(launch, tmp_html.as_uri(), f, 1100)
        shots.append(("first 200 rows", f))
    return {"kind": k, "shots": shots, "notes": notes, "file": str(p)}


def _own_text(p: Path, shots: list) -> None:
    """The words from the Office file itself. Read back from the drawn page, Arabic comes in the order of its shapes, with
    letters and signs swapped (يزوتلا ع for التوزيع), and a model that cannot see then "corrects" words that are right."""
    try:
        if p.suffix.lower() == ".pptx":
            from pptx import Presentation

            def words(shapes):
                for sh in shapes:
                    if sh.shape_type == 6:
                        yield from words(sh.shapes)
                    elif getattr(sh, "has_table", False) and sh.has_table:
                        yield from (" | ".join(c.text for c in r.cells) for r in sh.table.rows)
                    elif getattr(sh, "has_chart", False) and sh.has_chart:
                        from meshpool_harness.figures_match import shown_series
                        for pl in sh.chart.plots:
                            yield "Chart: " + ", ".join(str(c) for c in pl.categories)
                            yield from (f"{s.name}: " + ", ".join(f"{v:g}" for v in s.values if v is not None) for s in shown_series(pl))
                    elif sh.has_text_frame and sh.text_frame.text.strip():
                        yield sh.text_frame.text
            slides = list(Presentation(str(p)).slides)                       # the labels hold each slide's own number (_numbers)
            for label, f in shots:
                m = re.match(r"page (\d+) of (\d+)", label)
                if m and int(m.group(2)) == len(slides):
                    texts[f] = "\n".join(words(slides[int(m.group(1)) - 1].shapes))
                    continue
                m = re.match(r"pages (\d+) to (\d+) of (\d+)", label)
                if m and int(m.group(3)) == len(slides):
                    bits = []
                    for i in range(int(m.group(1)), int(m.group(2)) + 1):
                        if slides[i - 1]._element.get("show") != "0":         # a hidden one is not drawn
                            bits.append(f"page {i} of {len(slides)}\n" + "\n".join(words(slides[i - 1].shapes)))
                    texts[f] = "\n".join(bits)
        elif p.suffix.lower() == ".docx" and any(re.search(r"[\u0600-\u06ff]", texts.get(f, "")) for _, f in shots):
            from docx import Document
            from docx.table import Table
            whole = "\n".join("\n".join(" | ".join(c.text for c in r.cells) for r in b.rows) if isinstance(b, Table) else b.text
                              for b in Document(str(p)).iter_inner_content())
            for i, (_, f) in enumerate(shots):
                texts[f] = "(the whole document) " + whole if not i else "(its text is above)"
    except Exception as _e:  # noqa: BLE001 - what the page gave stands
        swallowed(_e, "view._own_text")


def reading(shots: list) -> str:
    """What a model that cannot see images gets instead of the picture: the text read out of it (OCR) or, when OCR is
    not installed, the text the file itself holds. It says plainly when the picture itself was not seen."""
    ocr = None
    try:
        from meshpool_harness import ocr as _o
        ocr = _o if _o.available() else None
    except Exception:  # noqa: BLE001
        ocr = None
    parts = []
    for label, f in shots[:MAX_PAGES]:
        if ocr:
            parts.append(f"[{label}] " + ocr.describe(f, Path(f).name))
        elif texts.get(f):
            parts.append(f"[{label}] Text on it (from the file, not from the picture):\n" + texts[f][:2500])
        else:
            parts.append(f"[{label}] No text could be read from it.")
    if not ocr and parts:
        parts.append("Note: this is text, not a look. If no picture came with it, say that the look was not checked.")
    return "\n".join(parts)
