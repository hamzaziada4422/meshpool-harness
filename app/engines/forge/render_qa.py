"""What a reader sees on the drawn page, measured on the rendered PDF and its pixels (P1 render_* checks).

The box checks (P1 spans, P8, P31) compare shapes with shapes. They cannot see a dashed median line drawn through a
data label inside a chart, a label half on a bar and half off it, text cut at the slide edge, or text that hardly
stands out from its fill. This module looks at the page the way the reader does:

    findings = analyse(pdf_path, frames=[[(x, y, w, h, "chart"), ...] per page], slide_w_in=13.333)

Method (no extra dependency: pypdfium2, Pillow and numpy are already bundled):
  1. render each page; remove every text object from the PDF and render it again. The second picture holds only what
     is NOT text: bars, lines, markers, panels, logos.
  2. for each text span (its rectangle from the PDF text layer), the area it covers in the text-free picture should
     be one flat colour (the page, or the fill the text sits on). Ink that is not that colour inside the span's
     rectangle is something drawn through the text: ink_through_text.
  3. the text's own pixels (first picture minus second) give its colour: against the flat colour under it, a
     contrast below 3 to 1 is low_contrast; ink on the outermost pixel row or column of the slide is edge_clip.
  4. text spans inside a chart frame are compared with each other (P1 skips them): chart_text_collision.

Every finding is {"slide", "check", "message", "boxes": [(x0, y0, x1, y1) in inches]} and none of them depends on
shape names, so a new exhibit is covered without being listed.
"""
from __future__ import annotations

import collections
import hashlib
import os


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SCALE = 2.0              # pixels per point: 1920 px across a 13.33 in slide
INK_MIN = 0.06           # share of a text rectangle that must hold foreign ink to count (a rule across it counts whole)
INK_DIST = 60            # sum of |dR|+|dG|+|dB| that makes a pixel differ from the flat colour under the text
CONTRAST_MIN = 3.0
EDGE_PX = 1


def _lum(rgb) -> float:
    def c(v):
        v = v / 255.0
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (c(float(x)) for x in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def _dump(reg_f, reg_b, text, tc, bg, n, span) -> None:
    """MH_QA_DUMP=<folder>: keep the drawn and the bare crop of a faint label, to see on a CI machine what was read."""
    d = os.environ.get("MH_QA_DUMP")
    if not d:
        return
    try:
        import numpy as np
        from PIL import Image
        os.makedirs(d, exist_ok=True)
        stem = os.path.join(d, f"faint_{len(os.listdir(d)):03d}")
        for tag, reg in (("full", reg_f), ("bare", reg_b)):
            im = Image.fromarray(np.ascontiguousarray(reg))
            im.resize((max(1, im.width * 8), max(1, im.height * 8)), Image.NEAREST).save(f"{stem}_{tag}.png")
        with open(stem + ".txt", "w", encoding="utf-8") as f:
            f.write(f"text={text!r} tc={tc} bg={bg} glyph_px={n} span_pt={span}\n")
    except Exception as _e:  # noqa: BLE001 - a debugging aid only
        swallowed(_e, "engines.forge.render_qa._dump")


def contrast(a, b) -> float:
    la, lb = _lum(a), _lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _mode_color(px):
    """The most common colour of an (h, w, 3) uint8 block, quantised to 16 levels per channel."""
    import numpy as np
    q = (px.reshape(-1, 3) >> 4).astype(np.int32)
    key = q[:, 0] * 256 + q[:, 1] * 16 + q[:, 2]
    vals, counts = np.unique(key, return_counts=True)
    k = int(vals[counts.argmax()])
    sel = key == k
    return tuple(int(x) for x in px.reshape(-1, 3)[sel].mean(axis=0)), float(counts.max()) / len(key)


def label_key(text: str) -> str:
    """A label's identity for matching the drawn text with the shape that holds it: no spaces or signs, 8 characters."""
    import re
    return re.sub(r"[\s\u2212\u2013\u2014+\-]+", "", text or "")[:8]


def unreadable(text: str) -> bool:
    """Text PDFium gives back as glyph codes, not letters (the bundled LibreOffice on a Mac exports some fonts without a
    text map: '!\x10\x08"\x15'). It cannot be matched to the master's words or to the shape that holds it."""
    return any(ord(c) < 32 and c not in "\t\n\r" for c in text or "")


_PAGES_KEEP = 64
_PAGES: dict = collections.OrderedDict()
PAGES_ANALYSED = [0]                # how many pages were really measured in this process (the tests count it)


def _page_key(full, bare, spans, pics, lines, frames, k_in, skip_text, masked_labels) -> str:
    """Everything the measuring of one page reads: the picture with and without its text, the text spans, the pictures
    and lines, the frames, the scale and the words to skip. A page with the same key gives the same findings, so in a
    repair round the pages that did not change are not measured again."""
    h = hashlib.sha256()
    for arr in (full, bare):
        h.update(repr(arr.shape).encode())
        h.update(arr.tobytes())
    h.update(repr((spans, pics, lines, frames, k_in, skip_text,
                   None if masked_labels is None else sorted(masked_labels), SCALE, INK_MIN, INK_DIST,
                   CONTRAST_MIN, EDGE_PX)).encode())
    return h.hexdigest()


def _spans(page, h_pt):
    tp = page.get_textpage()
    out = []
    for i in range(tp.count_rects()):
        l, b, r, t = tp.get_rect(i)
        txt = tp.get_text_bounded(l, b, r, t).strip()
        if txt:
            out.append((txt, (l, h_pt - t, r, h_pt - b)))
    tp.close()
    return out


def _only_signs(page, h_pt) -> set:
    """The boxes of _spans that are drawn with no letter or digit of their own. The brackets of a right-to-left line are
    one piece of the PDF that spans the words between them: _spans reads those words in it a second time."""
    import ctypes

    import pypdfium2.raw as raw
    tp = page.get_textpage()
    runs, last = [], None                              # the pieces as PDFium makes them: one for each text object in a row
    box = [ctypes.c_double() for _ in range(4)]        # left, right, bottom, top
    for i in range(tp.count_chars()):
        if raw.FPDFText_IsGenerated(tp, i) == 1 or not raw.FPDFText_GetCharBox(tp, i, *box) \
                or box[1].value - box[0].value < 0.01 or box[3].value - box[2].value < 0.01:
            continue
        obj = ctypes.cast(raw.FPDFText_GetTextObject(tp, i), ctypes.c_void_p).value
        if not runs or obj != last:
            runs.append(False)
        last, runs[-1] = obj, runs[-1] or chr(raw.FPDFText_GetUnicode(tp, i)).isalnum()
    n = tp.count_rects()
    rects = [tp.get_rect(i) for i in range(n)] if n == len(runs) else []       # else they can't be told apart: none is left out
    tp.close()
    return {(l, h_pt - t, r, h_pt - b) for (l, b, r, t), letters in zip(rects, runs) if not letters}


def analyse(pdf_path: str, frames: list | None = None, slide_w_in: float | None = None,
            skip_text: str = "", masked_labels: set | None = None) -> list[dict]:
    """Findings for every page of the PDF. `frames`: per page, [(x, y, w, h, role)] in inches (chart and table
    frames); `skip_text`: the master's own words (no whitespace), never reported."""
    import numpy as np
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw
    import ctypes
    import re
    from meshpool_harness import pdfium_lock as PL
    out: list[dict] = []
    PL.LOCK.acquire()                                           # PDFium is not thread-safe: the app-wide lock
    try:
        doc = pdfium.PdfDocument(str(pdf_path))             # its own copy: this check removes the text from the pages
    except BaseException:
        PL.LOCK.release()
        raise
    try:
        for pi in range(len(doc)):
            page = doc[pi]
            w_pt, h_pt = page.get_size()
            k_in = (slide_w_in or w_pt / 72.0) / w_pt          # points -> inches
            n = pi + 1
            spans = _spans(page, h_pt)
            if not spans:
                page.close()
                continue
            signs = _only_signs(page, h_pt) if any(len(f) > 4 and f[4] == "chart" for f in
                                                   (frames[pi] if frames and pi < len(frames) else []) or []) else set()
            full = PL.page_array(page, scale=SCALE, rev_byteorder=True)[..., :3]
            pics = []
            for o in list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE])):
                try:
                    l, b, r, t = PL.obj_bounds(o)
                    pics.append((l, h_pt - t, r, h_pt - b))
                except Exception as _e:  # noqa: BLE001
                    swallowed(_e, "engines.forge.render_qa.analyse")
            lines = [(l, y0, r, y1) for l, y0, r, y1 in pics if min(r - l, y1 - y0) <= 10 < max(r - l, y1 - y0)]
            pics = [p_ for p_ in pics if min(p_[2] - p_[0], p_[3] - p_[1]) > 10]    # a thin image is a line's shadow
                                          # thin strokes: a rule, a dashed median, an axis
            for o in list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_PATH])):
                try:
                    l, b, r, t = PL.obj_bounds(o)
                except Exception:  # noqa: BLE001
                    continue
                if (r - l <= 3.6 and t - b >= 10) or (t - b <= 3.6 and r - l >= 10):
                    c = [ctypes.c_uint() for _ in range(4)]
                    try:
                        raw.FPDFPageObj_GetStrokeColor(o.raw, *c)
                        rgb = tuple(x.value for x in c[:3])
                    except Exception:  # noqa: BLE001
                        rgb = (0, 0, 0)
                    if contrast(rgb, (255, 255, 255)) >= 2.0:      # a pale gridline is not a clash
                        lines.append((l, h_pt - t, r, h_pt - b))
            removed = list(page.get_objects(filter=[raw.FPDF_PAGEOBJ_TEXT]))
            for o in removed:
                page.remove_obj(o)
            page.gen_content()
            bare = PL.page_array(page, scale=SCALE, rev_byteorder=True)[..., :3]
            for o in removed:                                   # a removed object is ours to free: now, before the
                o.close()                                       # document closes (else its finalizer asserts later)
            page.close()
            H, W = bare.shape[:2]
            pkey = _page_key(full, bare, spans, pics, lines, (frames[pi] if frames and pi < len(frames) else []) or [],
                            k_in, skip_text, masked_labels)
            kept = _PAGES.get(pkey)
            if kept is not None:                                # this page looked exactly like this before: same findings
                _PAGES.move_to_end(pkey)
                for check, count, tail, boxes in kept:
                    out.append({"slide": n, "check": check, "count": count, "message": f"Slide {n}: " + tail,
                                "boxes": list(boxes)})
                continue
            PAGES_ANALYSED[0] += 1
            first = len(out)
            fr = (frames[pi] if frames and pi < len(frames) else []) or []
            ink, faint, clip, coll = [], [], [], []
            boxes_in = []
            for text, (x0, y0, x1, y1) in spans:
                key = re.sub(r"\s+", "", text)[:14]
                if skip_text and key and key in skip_text:
                    continue
                _cx, _cy = (x0 + x1) / 2, (y0 + y1) / 2
                px0, py0 = max(0, int(x0 * SCALE) + 1), max(0, int(y0 * SCALE) + 1)
                px1, py1 = min(W, int(x1 * SCALE) - 1), min(H, int(y1 * SCALE) - 1)
                if px1 - px0 < 3 or py1 - py0 < 3:
                    continue
                reg_b = bare[py0:py1, px0:px1]
                bg, share = _mode_color(reg_b)
                d_b = np.abs(reg_b.astype(np.int16) - np.array(bg, dtype=np.int16)).sum(axis=2)
                other = d_b > INK_DIST
                frac = 0.0
                if other.any():                                 # ink the shade of the page is no clash (a faint gridline)
                    c = reg_b[other].astype(np.float64) / 255.0
                    lin = np.where(c <= 0.03928, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
                    lum = lin @ np.array([0.2126, 0.7152, 0.0722])
                    lb = _lum(bg)
                    ratio = (np.maximum(lum, lb) + 0.05) / (np.minimum(lum, lb) + 0.05)
                    mask = np.zeros(other.shape, dtype=bool)
                    mask[other] = ratio >= 1.3
                    frac = float(mask.sum()) / other.size
                    h_, w_ = mask.shape                         # a rule or a dashed line runs the whole way across
                    if mask.any() and not mask[int(0.25 * h_):max(int(0.25 * h_) + 1, int(0.75 * h_)),
                                               int(0.15 * w_):max(int(0.15 * w_) + 1, int(0.85 * w_))].any():
                        frac = 0.0       # ink only along the box's edges: a table border grazing a tall span (Windows
                                         # fonts give text a taller box), not drawing through the letters
                    side = max(2, int(0.15 * w_))
                    inner = mask[int(0.2 * h_):max(int(0.2 * h_) + 1, int(0.75 * h_)), side:max(side + 1, w_ - side)]
                    if inner.size and (inner.sum(axis=0).max() >= 0.7 * inner.shape[0] or
                                       inner.sum(axis=1).max() >= 0.7 * inner.shape[1]):
                        frac = max(frac, 1.0)
                box = (x0 * k_in, y0 * k_in, x1 * k_in, y1 * k_in)
                if frac >= INK_MIN and share >= 0.4:            # a busy background (a photo) is not a clash
                    ink.append(f"'{text[:24]}' ({frac * 100:.0f}% of it crossed by other drawing)")
                    boxes_in.append(box)
                # the text's colour is read with a margin: the span the PDF gives a narrow glyph ("1") can be 2 or 3 px
                # wide and off by one, and then only its anti-aliased edge was read (1.3 to 1 on Windows)
                ex0, ey0 = max(0, int(x0 * SCALE) - 2), max(0, int(y0 * SCALE) - 1)
                ex1, ey1 = min(W, int(x1 * SCALE) + 3), min(H, int(y1 * SCALE) + 2)
                reg_fx, reg_bx = full[ey0:ey1, ex0:ex1], bare[ey0:ey1, ex0:ex1]
                d_f = np.abs(reg_fx.astype(np.int16) - reg_bx.astype(np.int16)).sum(axis=2)
                glyph = d_f > INK_DIST
                if glyph.sum() >= 8:
                    g = reg_fx[glyph]
                    far = np.abs(g.astype(np.int16) - np.array(bg, dtype=np.int16)).sum(axis=1)
                    top = g[far >= np.percentile(far, 90)]     # the middle of a stroke: its soft edges made grey of 4.6 to 1 in 8 points read 2.8
                    tc = tuple(int(v) for v in np.median(top, axis=0))
                    if contrast(tc, bg) < CONTRAST_MIN and any(ch.isalnum() for ch in text):
                        faint.append(f"'{text[:24]}' ({contrast(tc, bg):.1f} to 1)")
                        boxes_in.append(box)
                        _dump(reg_fx, reg_bx, text, tc, bg, int(glyph.sum()), (x0, y0, x1, y1))
                    gy, gx = np.nonzero(glyph)
                    gx0, gy0, gx1, gy1 = gx.min() + px0, gy.min() + py0, gx.max() + px0, gy.max() + py0
                    if gx0 <= EDGE_PX or gy0 <= EDGE_PX or gx1 >= W - 1 - EDGE_PX or gy1 >= H - 1 - EDGE_PX:
                        clip.append(f"'{text[:24]}' touches the edge of the slide")
                        boxes_in.append(box)
                for f in fr:                                    # text cut by the frame of the chart or table it is in
                    fx, fy, fw, fh = f[:4]
                    if fx <= (box[0] + box[2]) / 2 <= fx + fw and fy <= (box[1] + box[3]) / 2 <= fy + fh:
                        over = max(fx - box[0], box[2] - (fx + fw), fy - box[1], box[3] - (fy + fh))
                        if over > 0.06:
                            clip.append(f"'{text[:24]}' runs {over:.2f} in past its {f[4] if len(f) > 4 else 'frame'}")
                            boxes_in.append(box)
                        break
            thru = []
            for text, (x0, y0, x1, y1) in spans:                # a line whose path runs through a label, even when the
                k14 = re.sub(r"\s+", "", text)[:14]                  # bar on top hides part of it
                if (skip_text and k14 and k14 in skip_text) or (masked_labels is not None and label_key(text) in masked_labels):
                    continue
                if unreadable(text):            # glyph codes, not text: it cannot be told from the master's own words
                    continue
                hh, ww = y1 - y0, x1 - x0
                inner = (x0 + 0.08 * ww, y0 + 0.2 * hh, x1 - 0.08 * ww, y1 - 0.25 * hh)
                for lx0, ly0, lx1, ly1 in lines:
                    if lx0 < inner[2] and lx1 > inner[0] and ly0 < inner[3] and ly1 > inner[1]:
                        vert = lx1 - lx0 <= 3.6
                        if (vert and ly1 - ly0 > 1.2 * hh) or (not vert and lx1 - lx0 > 1.2 * ww):
                            thru.append(f"'{text[:24]}' sits on a line that runs through it")
                            boxes_in.append((x0 * k_in, y0 * k_in, x1 * k_in, y1 * k_in))
                            break
            ch = [(t, (a * k_in, b * k_in, c * k_in, d * k_in)) for t, (a, b, c, d) in spans
                  if (a, b, c, d) not in signs and any(f[0] <= (a + c) / 2 * k_in <= f[0] + f[2] and f[1] <= (b + d) / 2 * k_in <= f[1] + f[3]
                         for f in fr if len(f) > 4 and f[4] == "chart")]
            ch = [(t, b) for t, b in ch if any(c.isalnum() for c in t)]     # the "/" of an Arabic unit comes back as a piece of its own
            for i, (ta, a) in enumerate(ch):
                for tb, b in ch[i + 1:]:
                    ix = min(a[2], b[2]) - max(a[0], b[0])
                    iy = min(a[3], b[3]) - max(a[1], b[1])
                    if ix > 0.03 and iy > 0.04:
                        coll.append(f"'{ta[:20]}' x '{tb[:20]}'")
                        boxes_in.append(a)
            for check, items, msg in (
                    ("render_ink_through_text", ink, "text has other drawing running through it: {}"),
                    ("render_line_through_label", thru, "a line runs through or under a label: {}"),
                    ("render_low_contrast", faint, "text hardly stands out from what is behind it: {}"),
                    ("render_clipped", clip, "text is cut off or runs past its frame: {}"),
                    ("render_chart_text_collision", coll, "labels inside a chart overlap each other: {}")):
                if items:
                    out.append({"slide": n, "check": check, "count": len(items),
                                "message": f"Slide {n}: " + msg.format("; ".join(items[:3])) + ".",
                                "boxes": boxes_in[:6]})
            _PAGES[pkey] = [(f["check"], f["count"], f["message"].split(": ", 1)[1], tuple(f["boxes"]))
                           for f in out[first:]]
            while len(_PAGES) > _PAGES_KEEP:
                _PAGES.popitem(last=False)
    finally:
        doc.close()
        PL.LOCK.release()
    return out
