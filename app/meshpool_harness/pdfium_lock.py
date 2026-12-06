"""One lock for every PDFium (pypdfium2) call in the app.

PDFium is not thread-safe: two threads opening, rendering or closing documents at the same time can crash the
whole process (a segfault, not a Python error). Every module that touches pypdfium2 takes LOCK around the open,
the reads/renders and the close, so only one thread is ever inside PDFium.

Children (pages, text pages, bitmaps) are closed explicitly before their document: if a child is left to the
garbage collector it can be finalized after its document closed, on any thread, outside the lock, which is what
printed "pypdfium2 ... _close_template ... AssertionError" during forge runs.

    with document(path) as doc:                 # LOCK held for the whole block; doc closed on exit
        ...
    imgs = render_pages(path, [0, 1], width=1280)   # RGB PIL images, each page and bitmap closed before the doc
"""
from __future__ import annotations

import threading
from contextlib import contextmanager
from pathlib import Path

LOCK = threading.RLock()     # reentrant: a helper can be called from inside another module's locked block


@contextmanager
def document(path: str | Path):
    """Open a PDF under LOCK and close it on exit (the lock stays held for the whole block)."""
    import pypdfium2 as pdfium
    with LOCK:
        doc = pdfium.PdfDocument(str(path))
        try:
            yield doc
        finally:
            doc.close()


def page_image(page, *, scale: float, mode: str = "RGB", **render_kw):
    """Render one page (caller holds LOCK) to an independent PIL image and close the bitmap right away."""
    bm = page.render(scale=scale, **render_kw)
    try:
        img = bm.to_pil()
        img = img.convert(mode) if mode and img.mode != mode else img.copy()   # never share the bitmap's buffer
    finally:
        bm.close()
    return img


def page_array(page, *, scale: float, **render_kw):
    """Render one page (caller holds LOCK) to an independent numpy array and close the bitmap right away."""
    bm = page.render(scale=scale, **render_kw)
    try:
        return bm.to_numpy().copy()
    finally:
        bm.close()


def render_pages(path: str | Path, pages=None, *, scale: float | None = None, width: int | None = None,
                 mode: str = "RGB", **render_kw) -> list:
    """Render pages (0-based indexes; None = all) to PIL images. `width` (pixels) wins over `scale`."""
    out = []
    with document(path) as doc:
        idx = range(len(doc)) if pages is None else pages
        for i in idx:
            page = doc[i]
            try:
                s = width / max(1.0, page.get_width()) if width else (scale or 1.0)
                out.append(page_image(page, scale=s, mode=mode, **render_kw))
            finally:
                page.close()
    return out


def page_count(path: str | Path) -> int:
    with document(path) as doc:
        return len(doc)
