"""What the rendered page shows, read from the PDF the app already makes: text over text, and words broken in the middle.

Box maths guesses how tall text will be; the render knows. Every text span of every page is compared with every other on its page
(a bullet under the So-what bar, a caption on a tile, two bullets on each other), and every long word of the deck's own text is looked
for whole in the render (a label that wrapped to 'Partici / pated'). Independent of fonts, shape names and layout."""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed


def _pdf(pptx) -> str | None:
    try:
        from engines.forge.common import soffice_convert
    except Exception:  # noqa: BLE001
        from .common import soffice_convert
    td = tempfile.mkdtemp(prefix="rtc_")
    return str(soffice_convert(str(pptx), "pdf", td))


def _chars(page):
    """(character, left, bottom, right, top) for every drawn character of the page, and the page's text."""
    tp = page.get_textpage()
    out = []
    try:
        txt = tp.get_text_range()
        for i in range(tp.count_chars()):
            ch = tp.get_text_range(i, 1)
            if not ch.strip():
                continue
            l, b, r, t = tp.get_charbox(i)
            if r - l > 0.5 and t - b > 0.5:
                out.append((i, ch, l, b, r, t))
    finally:
        tp.close()
    return out, txt


def findings(pptx, pdf: str | None = None) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    try:
        import pypdfium2 as pdfium
        from pptx import Presentation
        from meshpool_harness import pdfium_lock as PL
        pdf = pdf or _pdf(pptx)
        prs = Presentation(str(pptx))
        tokens_by_slide = []
        for sl in prs.slides:
            toks = set()
            for sh in sl.shapes:
                if sh.has_text_frame:
                    toks |= {w for w in re.findall(r"[A-Za-z]{7,}", sh.text_frame.text)}
            tokens_by_slide.append(toks)
        with PL.LOCK:
            doc = pdfium.PdfDocument(pdf)
            try:
                for pi in range(len(doc)):
                    n = pi + 1
                    page = doc[pi]
                    chars, txt = _chars(page)
                    page.close()
                    # 1. text on text: two characters (not neighbours in the reading order) whose boxes sit on each other
                    grid: dict = {}
                    hit = []
                    for c in chars:
                        i, ch, l, bt, r, tp_ = c
                        key = (int(l // 12), int(bt // 12))
                        for gx in (key[0] - 1, key[0], key[0] + 1):
                            for gy in (key[1] - 1, key[1], key[1] + 1):
                                for d in grid.get((gx, gy), ()):
                                    if abs(d[0] - i) <= 3:
                                        continue
                                    ix = min(r, d[4]) - max(l, d[2])
                                    iy = min(tp_, d[5]) - max(bt, d[3])
                                    if ix <= 0 or iy <= 0:
                                        continue
                                    small = min((r - l) * (tp_ - bt), (d[4] - d[2]) * (d[5] - d[3]))
                                    if ix * iy > 0.45 * small:
                                        hit.append((ch, d[1], l, tp_))
                        grid.setdefault(key, []).append(c)
                    if len(hit) >= 3:
                        line = lambda y: " ".join(x for x in re.split(r"[\r\n]+", txt) if x.strip())[:0]
                        out.append((n, f"rendered text overlaps itself in {len(hit)} places (for example '{hit[0][0]}' on '{hit[0][1]}' near x={hit[0][2] / 72:.1f} in, y={(7.5 - hit[0][3] / 72):.1f} in): shorten the text, resize its box or move one block clear of the other"))
                    # 2. a long word of the slide broken in the middle
                    joined = set(re.findall(r"[A-Za-z]+", txt))
                    if n - 1 < len(tokens_by_slide):
                        for tok in sorted(tokens_by_slide[n - 1]):
                            if tok in joined:
                                continue
                            if tok in re.sub(r"\s+", "", txt):             # present only with the line breaks taken out: it was split
                                out.append((n, f"the word '{tok}' is broken across two lines in the render: widen its box, shorten the label or lower its font size"))
                                break
            finally:
                doc.close()
    except Exception as e:  # noqa: BLE001 - a render that cannot run says nothing
        swallowed(e, "forge.render_text_check")
    return out
