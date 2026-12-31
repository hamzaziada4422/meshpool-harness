"""PDF pages one by one: what kind each is (text, scan, bad invisible text layer, text page with a table as a picture),
and each page as a clean picture for reading (300 dpi grayscale capped to a long side of 2200 px, upright, straightened).

    info = classify(path)                     # [PageInfo], one per page, decided page by page (mixed documents)
    img = render(path, 3)                     # PIL "L" image, long side 1600 to 2200 px
    img, turned, skew = prepare(img, ocr_conf=None)

The text layer of a scan is often wrong (an old OCR pass: U+FFFD, mostly symbols, Arabic letters in reversed
presentation forms), so the check is on the text itself, not on whether there is any. Everything here uses PDFium
(pypdfium2), Pillow and numpy only: nothing that needs OpenCV, so it runs on every computer meshpool supports.
"""
from __future__ import annotations

import hashlib
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from meshpool_harness import pdfium_lock as PL

LONG_SIDE = 2200                 # pixels, the cap
MIN_LONG = 1600                  # never send a page smaller than this to a reader: resolution decides accuracy
SCAN_COVER = 0.6                 # one picture over this share of the page, with little text: a scan
IMG_COVER = 0.08                 # a picture over this share of a text page is read as well (a table or chart as a picture)
_AR_PRES = re.compile("[ﭐ-﷿ﹰ-﻿]")
_AR = re.compile("[؀-ۿݐ-ݿﭐ-﷿ﹰ-﻿]")


@dataclass
class PageInfo:
    index: int
    kind: str = "text"                    # text | scan | badlayer | blank
    chars: int = 0
    cover: float = 0.0                    # share of the page under its biggest picture
    reason: str = ""                      # why it is a scan or has a bad layer, in plain words
    images: list = field(default_factory=list)       # [(left, top, right, bottom) in 0..1 of the page] of big pictures
    text: str = ""                        # the text layer as pdfium reads it
    width: float = 0.0                    # the page size in points
    height: float = 0.0
    spread: bool = False                  # two printed pages side by side: read as a left and a right half
    hint: str = ""                        # a statement its text layer names although its numbers are pictures
    back: tuple = ()                      # the picture that covers the page (which one it is, not where it is)
    over: bool = False                    # words a person sees stand over that picture

    @property
    def needs_reading(self) -> bool:
        return self.kind in ("scan", "badlayer")

    @property
    def has_pictures(self) -> bool:
        return self.kind == "text" and bool(self.images)


def file_hash(path: str | Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


_LEADER = re.compile(r"(?:[.·•…_=*‐-―-]\s*){4,}")             # the dots of a table of contents, the line of a form


def _words_in(text: str) -> int:
    """Words and figures in a text layer. A run of letters without spaces (Chinese, Thai, a layer that lost its spaces)
    counts as one word for each ten."""
    letters = re.findall(r"[^\W\d_]{2,}", text)
    return sum(-(-len(w) // 10) for w in letters) + len(re.findall(r"(?<!\w)\(?\d[\d.,]*\d%?\)?(?!\w)", text))


def layer_problem(text: str) -> str:
    """Why a text layer cannot be trusted ("" when it looks like real text). The words are counted with the spaces between
    them: counted without, a page of ordinary sentences was a few long runs, "almost no words", and was read as a scan."""
    text = _LEADER.sub(" ", text or "")
    t = re.sub(r"\s", "", text)
    if len(t) < 30:
        return ""
    if t.count("�") / len(t) > 0.03:
        return "the text layer is damaged"
    alnum = sum(ch.isalnum() for ch in t)
    if alnum / len(t) < 0.5:
        return "the text layer is mostly symbols"
    ar = len(_AR.findall(t))
    if ar > 20 and len(_AR_PRES.findall(t)) / ar > 0.3:
        return "the Arabic text layer is in a form that reads backwards"
    if len(t) > 400 and _words_in(text) < len(t) / 40:
        return "the text layer has almost no words"
    from meshpool_harness.pdf_arabic import doubt
    return doubt(text)


def _page_info(doc, i: int) -> PageInfo:
    page = doc[i]
    try:
        return _page_info_of(page, i)
    finally:
        page.close()                              # the page (and its text page) closes before the document


def _page_info_of(page, i: int) -> PageInfo:
    import pypdfium2.raw as raw
    pi = PageInfo(index=i)
    try:
        w, h = page.get_size()
        tp = page.get_textpage()
        try:
            pi.text = (tp.get_text_range() or "").strip()
        finally:
            tp.close()
        if _AR.search(pi.text):                   # Arabic by where its words stand: a file's own order can be backwards
            from meshpool_harness import pdf_arabic
            pi.text = pdf_arabic.page_text(page) or pi.text
        pi.chars = len(re.sub(r"\s", "", pi.text))
    except Exception:  # noqa: BLE001
        w, h, pi.text, pi.chars = 612.0, 792.0, "", 0
    pi.width, pi.height = float(w), float(h)
    best, held = 0.0, []
    for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE], max_depth=3):
        try:
            l, b, r, t = PL.obj_bounds(obj)
            area = max(0.0, (r - l)) * max(0.0, (t - b)) / max(1.0, w * h)
            best = max(best, area)
            if area >= IMG_COVER:
                try:
                    px = PL.image_px(obj)
                except Exception:  # noqa: BLE001
                    px = (1000, 1000)
                if area >= SCAN_COVER:
                    pi.back = _which(obj, px)
                if px[0] >= 300 and px[1] >= 100:
                    pi.images.append((max(0.0, l / w), max(0.0, 1 - t / h), min(1.0, r / w), min(1.0, 1 - b / h)))
                    held.append((obj, (l, b, r, t)))
        except Exception:  # noqa: BLE001
            continue
    invisible = visible = inside = 0
    if best >= SCAN_COVER and pi.chars >= 5:         # text over a full-page picture: is it a hidden OCR layer?
        for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=3):
            try:
                if raw.FPDFTextObj_GetTextRenderMode(obj.raw) == 3:
                    invisible += 1
                else:
                    visible += 1
                    _, b, _, t = PL.obj_bounds(obj)
                    inside += 0.1 * h < (b + t) / 2 < 0.9 * h      # not a stamp or a page number on a scan
            except Exception:  # noqa: BLE001
                continue
    pi.cover = round(best, 3)
    pi.over = inside >= 2 and not invisible
    bad = layer_problem(pi.text)
    if best >= SCAN_COVER and ((pi.chars < 200 and (invisible or inside < 2)) or (invisible and not visible)):
        pi.kind = "scan"
        pi.reason = "the page is one picture" + (" with a hidden text layer" if pi.chars else "")
        if bad:
            pi.reason += f" and {bad}"
    elif bad:
        pi.kind, pi.reason = "badlayer", bad
    elif pi.chars < 5 and not pi.images:
        pi.kind = "blank"
    elif pi.chars >= 5 and held:
        pi.images = [box for box, (obj, at) in zip(pi.images, held) if not _backdrop(page, obj, at)]
    elif pi.chars < 5 and pi.images:
        pi.kind, pi.reason = "scan", "the page is a picture"
    return pi


def _backdrop(page, obj, at) -> bool:
    """A picture on a page of text with nothing in it to read: a band, a shadow or a shade of colour, or a photo behind words a person
    sees. Each was sent to the model as "one scanned page". Print on paper has one tone over much of it; a photo has not, but a page
    photographed under a lamp has not either: a caption on it does not make it a photo, its lines of print tell."""
    import numpy as np
    import pypdfium2.raw as raw
    try:
        im = obj.get_bitmap(render=False).to_pil().convert("L")
        im.thumbnail((900, 900))
        a = np.asarray(im).astype(int)
        if a.size < 100:
            return True
        steps = [(np.abs(np.diff(a, axis=k)) > 16).mean() for k in (0, 1)]
        if max(steps) < 0.0002:                    # not one stroke of a letter
            return True
        if np.bincount(a.ravel() // 16, minlength=16).max() > 0.35 * a.size:
            return False
        l, b, r, t = at
        lines = set()
        for o in page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT], max_depth=3):
            x0, y0, x1, y1 = PL.obj_bounds(o)
            if l < (x0 + x1) / 2 < r and b < (y0 + y1) / 2 < t and raw.FPDFTextObj_GetTextRenderMode(o.raw) != 3:
                lines.add(round((y0 + y1) / 8))
        return bool(lines) and (len(lines) > 3 or not _printed(a))
    except Exception as e:  # noqa: BLE001 - a picture nobody can look into here is read as before
        from meshpool_harness.docread import swallowed
        swallowed(e, "pdfpages")
    return False


def _printed(a) -> bool:
    """Lines of print in a picture (levels of grey): rows full of edges with clean rows between them, again and again."""
    import numpy as np
    edges = (np.abs(np.diff(a, axis=1)) > 24).mean(axis=1)
    full, clean, n, on = max(0.02, np.percentile(edges, 90) * 0.4), np.percentile(edges, 90) * 0.1, 0, False
    for x in edges:
        if not on and x > full:
            n, on = n + 1, True
        elif x <= clean:
            on = False
    return n >= 6


def _which(obj, px) -> tuple:
    """Tells one picture of a file from another: its size and a checksum of its stored bytes."""
    import ctypes
    import zlib

    import pypdfium2.raw as raw
    n = raw.FPDFImageObj_GetImageDataRaw(obj.raw, None, 0)
    if not n:
        return ()
    buf = (ctypes.c_ubyte * n)()
    raw.FPDFImageObj_GetImageDataRaw(obj.raw, buf, n)
    return (*px, n, zlib.crc32(buf))


def _without_template(infos: list[PageInfo]) -> list[PageInfo]:
    """The picture behind a deck's slides is no table to read, and a slide with two words on it is no scan: each slide of an ordinary
    deck was sent to the model as "a scanned page". It is the template when the same picture lies on several pages and behind words a
    person sees on one of them; a scanned page that is in the file twice has no such words."""
    n = Counter(i.back for i in infos if i.back)
    template = {i.back for i in infos if i.back and i.over and n[i.back] > 1}
    for i in infos:
        if i.back in template and i.kind != "badlayer":
            i.images = [b for b in i.images if (b[2] - b[0]) * (b[3] - b[1]) < SCAN_COVER]
            i.kind, i.reason = ("text" if i.chars or i.images else "blank"), ""
    return infos


def classify(path: str | Path, pages: list[int] | None = None) -> list[PageInfo]:
    with PL.document(path) as doc:                  # one open document, under the app-wide PDFium lock
        idx = pages if pages is not None else range(len(doc))
        out = []
        for i in idx:
            try:
                out.append(_page_info(doc, i))
            except Exception:  # noqa: BLE001 - one bad page does not stop the rest
                out.append(PageInfo(index=i, kind="scan", reason="the page could not be opened as text"))
        return _without_template(out)


def summary_line(infos: list[PageInfo]) -> str:
    """The plain-words line about how a document is made ("" for an ordinary text document)."""
    n = len(infos)
    scans = sum(1 for p in infos if p.kind == "scan")
    bad = sum(1 for p in infos if p.kind == "badlayer")
    pics = sum(1 for p in infos if p.has_pictures)
    bits = []
    if scans:
        bits.append(("This PDF is made of scanned pages" if scans == n else "Some pages of this PDF are scans")
                    + f" ({scans} of {n})")
    if bad:
        bits.append(f"{bad} page{'s have' if bad != 1 else ' has'} text that cannot be trusted and "
                    f"{'were' if bad != 1 else 'was'} read as a picture")
    if pics:
        bits.append(f"{pics} text page{'s' if pics != 1 else ''} hold{'s' if pics == 1 else ''} tables or charts as pictures")
    return "; ".join(bits)


# ---------- rendering --------------------------------------------------------------------------------------------------

_PDFIUM = PL.LOCK                                   # the app-wide PDFium lock (reentrant)


def _render_page(doc, index: int, dpi: int, long_side: int):
    page = doc[index]
    try:
        w, h = page.get_size()
        scale = dpi / 72
        long_px = max(w, h) * scale
        if long_px > long_side:
            scale *= long_side / long_px
        elif long_px < MIN_LONG:
            scale *= MIN_LONG / long_px
        return PL.page_image(page, scale=scale, mode="L", grayscale=True)
    finally:
        page.close()


@__import__("contextlib").contextmanager
def opened(path: str | Path):
    """The PDF opened once for a whole call (many pages, several threads): pass it to render(doc=...). Each PDFium
    call takes the app-wide lock; the lock is not held in between, so other threads keep working."""
    doc = PL.checkout(path)                 # the app's shared document of this file
    try:
        yield doc
    finally:
        PL.checkin(doc)


def render(path: str | Path, index: int, dpi: int = 300, long_side: int = LONG_SIDE, crop=None, doc=None):
    """One page as a grayscale PIL image: 300 dpi, long side capped to `long_side`, never below MIN_LONG. `crop` is
    (left, top, right, bottom) in 0..1 of the page: that part only, still at full page resolution. `doc`: the document
    from opened(), so a call that renders many pages opens the file once."""
    if doc is not None:
        with PL.LOCK:
            img = _render_page(doc, index, dpi, long_side)
    else:
        with PL.document(path) as d:                # pdfium is not safe to call from several threads at once
            img = _render_page(d, index, dpi, long_side)
    if crop:
        W, H = img.size
        img = img.crop((int(crop[0] * W), int(crop[1] * H), int(crop[2] * W), int(crop[3] * H)))
    return img


def upscale_crop(img, box, target_long: int = 2200):
    """A region of a page image ((left, top, right, bottom) in 0..1) enlarged so its long side is `target_long`: a row
    read again at a higher scale."""
    from PIL import Image
    W, H = img.size
    c = img.crop((int(box[0] * W), int(box[1] * H), int(box[2] * W), int(box[3] * H)))
    k = target_long / max(c.size)
    if k > 1:
        c = c.resize((max(1, int(c.width * k)), max(1, int(c.height * k))), Image.LANCZOS)
    return c


def jpeg_bytes(img, quality: int = 88) -> bytes:
    import io
    b = io.BytesIO()
    img.convert("L" if img.mode in ("L", "1") else "RGB").save(b, "JPEG", quality=quality)
    return b.getvalue()


# ---------- orientation and skew -------------------------------------------------------------------------------------------

def rotate_by(img, degrees: int):
    """Turn a page clockwise by 0, 90, 180 or 270 degrees."""
    from PIL import Image
    d = int(degrees) % 360
    if d == 90:
        return img.transpose(Image.ROTATE_270)
    if d == 180:
        return img.transpose(Image.ROTATE_180)
    if d == 270:
        return img.transpose(Image.ROTATE_90)
    return img


def _profile_score(small, angle: float) -> float:
    import numpy as np
    from PIL import Image
    r = small.rotate(angle, resample=Image.BILINEAR, fillcolor=255)
    a = np.asarray(r, dtype=np.float32)
    dark = (a < 128).sum(axis=1).astype(np.float32)
    return float(np.var(np.diff(dark)))


def skew_angle(img, limit: float = 6.0) -> float:
    """The angle in degrees (counter-clockwise positive, as PIL rotates) that makes the text lines level, found from
    the sharpness of the row profile of dark pixels on a reduced copy. 0.0 when the page is level or has no text."""
    from PIL import Image
    small = img.convert("L")
    k = 900 / max(small.size)
    if k < 1:
        small = small.resize((max(1, int(small.width * k)), max(1, int(small.height * k))), Image.BILINEAR)
    # a faint page: stretch so the text is dark enough to count
    import numpy as np
    a = np.asarray(small)
    lo, hi = np.percentile(a, 2), np.percentile(a, 98)
    if hi - lo < 30:
        return 0.0
    from PIL import ImageOps
    small = ImageOps.autocontrast(small, cutoff=2)
    best, best_s = 0.0, _profile_score(small, 0.0)
    if best_s <= 0:
        return 0.0
    ang = -limit
    while ang <= limit + 1e-9:
        s = _profile_score(small, ang)
        if s > best_s:
            best, best_s = ang, s
        ang += 0.5
    fine = best - 0.5
    while fine <= best + 0.5 + 1e-9:
        s = _profile_score(small, fine)
        if s > best_s:
            best, best_s = fine, s
        fine += 0.1
    base = _profile_score(small, 0.0)
    return round(best, 2) if best_s > base * 1.05 else 0.0


def deskew(img, angle: float | None = None):
    from PIL import Image
    a = skew_angle(img) if angle is None else angle
    if abs(a) <= 0.5:
        return img, 0.0
    return img.rotate(a, resample=Image.BICUBIC, fillcolor=255), a


def enhance(img):
    """Mild contrast stretch for a faint page (never a hard black and white: thin Arabic marks would vanish). CLAHE
    where OpenCV is installed, else Pillow's autocontrast."""
    try:
        import cv2
        import numpy as np
        c = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        from PIL import Image
        return Image.fromarray(c.apply(np.asarray(img.convert("L"))))
    except Exception:  # noqa: BLE001
        from PIL import ImageOps
        return ImageOps.autocontrast(img.convert("L"), cutoff=1)


def flatten(img, upscale_below: int = 1500):
    """A second, easier-to-read copy of a faint, shaded or blurred page: the uneven light divided out, speckle
    removed, the contrast stretched and the strokes lightly sharpened, bigger when the page is small. Pillow and numpy only (no OpenCV), so it
    runs everywhere. Used for the extra looks; the first read stays on the plain page."""
    import numpy as np
    from PIL import Image, ImageFilter, ImageOps
    g = img.convert("L")
    small = g.copy()
    small.thumbnail((400, 400), Image.BILINEAR)
    bg = small.filter(ImageFilter.MaxFilter(9)).filter(ImageFilter.GaussianBlur(10)).resize(g.size, Image.BILINEAR)
    a = np.asarray(g).astype(np.float32) / np.maximum(np.asarray(bg).astype(np.float32), 1.0)
    out = Image.fromarray(np.clip(a * 255.0, 0, 255).astype(np.uint8))
    out = ImageOps.autocontrast(out.filter(ImageFilter.MedianFilter(3)), cutoff=0.5)
    k = upscale_below / max(out.size)
    if k > 1:
        out = out.resize((int(out.width * k), int(out.height * k)), Image.LANCZOS)
    return out.filter(ImageFilter.UnsharpMask(radius=1.5, percent=60, threshold=3))


def best_orientation(img, score) -> int:
    """0, 90, 180 or 270: the turn that reads best. `score(image) -> float` is the local reader's mean line confidence
    times text length on a reduced copy. The page stays as it is unless a turn is clearly better."""
    from PIL import Image
    small = img.copy()
    small.thumbnail((1100, 1100), Image.BILINEAR)
    base = score(small)
    best, best_s = 0, base
    for d in (180, 90, 270):
        s = score(rotate_by(small, d))
        if s > best_s * 1.3 and s > base + 0.05:
            best, best_s = d, s
    return best
