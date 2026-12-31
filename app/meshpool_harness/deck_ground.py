"""The ground of a new slide in a deck that came as a PDF: what is the same behind and around the content of its pages, drawn by the PDF
itself. It takes things off a page to do so, and therefore opens a copy of its own, never the document that others read
(pdfium_lock.document)."""
from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from pathlib import Path


def what_is_the_same(pdf, pages: dict, look, model: int) -> tuple | None:
    """(picture as pdf_deck places it, its colour where the content goes): the model's page with only what is the same on most ordinary
    pages and stands behind or around the content, drawn by the PDF itself. Words are not part of it. None when there is no telling."""
    import ctypes

    import numpy as np
    import pypdfium2 as P
    import pypdfium2.raw as raw

    from meshpool_harness import pdf_deck as PD, pdfium_lock as PL
    from meshpool_harness.deck_add import _near
    if model not in pages:
        return None
    W, H = look.size
    near = sorted(pages, key=lambda i: abs(i - model))[:12]
    foot, head = 0.86 * H, look.title_top + (look.title.pt * 1.25 if look.title is not None else 0.06 * H) + 0.06 * H

    def paint(o) -> tuple:
        """What it is and where it stands, in points of the slide; "" for words."""
        x0, y0, x1, y1 = PL.obj_bounds(o)
        x0, y0, x1, y1 = fit.put((x0, y0, x1, y1))
        box = (max(0, x0), max(0, H - y1), min(W, x1), min(H, H - y0))
        kind = o.type
        if kind == raw.FPDF_PAGEOBJ_TEXT:
            return "", box
        if kind == raw.FPDF_PAGEOBJ_IMAGE:
            size = raw.FPDFImageObj_GetImageDataRaw(o.raw, None, 0)
            buf = (ctypes.c_ubyte * size)() if size else b""
            if size:
                raw.FPDFImageObj_GetImageDataRaw(o.raw, buf, size)
            return hashlib.sha1(bytes(buf)).hexdigest(), box
        if kind == raw.FPDF_PAGEOBJ_FORM:             # the same only when all that is in it is
            n = raw.FPDFFormObj_CountObjects(o.raw)
            inner = []
            for k in range(min(n, 500)):
                x = raw.FPDFFormObj_GetObject(o.raw, k)
                a, b, c, d = (ctypes.c_float() for _ in range(4))
                raw.FPDFPageObj_GetBounds(x, a, b, c, d)
                if raw.FPDFPageObj_GetType(x) == raw.FPDF_PAGEOBJ_TEXT:
                    return "", box                    # words are written on the slide, or left off it
                inner.append((raw.FPDFPageObj_GetType(x), *(round(v.value) for v in (a, b, c, d))))
            return f"form {hash(tuple(inner))}", box
        r, g, b, a = (ctypes.c_uint() for _ in range(4))
        solid = raw.FPDFPageObj_GetFillColor(o.raw, r, g, b, a)
        return f"{kind} {(r.value, g.value, b.value, a.value) if solid else ''}", box

    def around(box) -> bool:
        x0, y0, x1, y1 = box
        wide, tall = x1 - x0, y1 - y0
        return (wide >= 0.9 * W and tall >= 0.1 * H or y1 <= head or y0 >= foot or tall >= 0.6 * H and wide <= 0.35 * W and (x0 <= 0.02 * W or x1 >= 0.98 * W))
    with PL.LOCK:
        doc = P.PdfDocument(Path(pdf).read_bytes())
        try:
            if max(pages.values()) >= len(doc):
                return None
            shown = []
            for i in range(len(doc)):
                pg = doc[i]
                shown.append(PD._shown(pg))
                pg.close()
            size, fits = PD._fits(shown)
            votes: Counter = Counter()
            boxes: dict = defaultdict(list)
            for i in near:
                fit, page = fits[pages[i]], doc[pages[i]]
                seen = set()
                for o in page.get_objects(max_depth=1):
                    what, box = paint(o)
                    if what:
                        k = next((k for k in boxes[what] if _near(k[1], box, 2)), None)
                        if k is None:
                            k = (len(boxes[what]), box)
                            boxes[what].append(k)
                        seen.add((what, k))
                votes.update(seen)
                page.close()
            need = max(2, 0.6 * len(near))
            fit, page = fits[pages[model]], doc[pages[model]]
            for o in list(page.get_objects(max_depth=1)):
                what, box = paint(o)
                k = next((k for k in boxes[what] if _near(k[1], box, 2)), None) if what else None
                whole = box[2] - box[0] >= 0.9 * W and box[3] - box[1] >= 0.9 * H
                if k is None or not around(box) or not (votes[(what, k)] >= need or len(near) == 1 and whole):
                    page.remove_obj(o)
            picture = PD._picture_of(page, fit, size)
            shot = np.asarray(PL.page_image(page, scale=300 / max(page.get_width(), page.get_height())))
            page.close()
        finally:
            doc.close()
    L, T, R, B = look.area
    h, w = shot.shape[:2]
    part = shot[int(T / H * h):max(int(T / H * h) + 1, int(B / H * h)), int(L / W * w):max(int(L / W * w) + 1, int(R / W * w))]
    colour = np.median(part.reshape(-1, 3), axis=0).astype(int)
    return picture, "".join(f"{v:02X}" for v in colour)
