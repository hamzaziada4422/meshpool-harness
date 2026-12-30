"""Slides or a report: what a PDF is, so that "add a slide" makes a slide in its look and "add a page" leaves every other
page of a contract as it was.

    k = kind(path, "add a slide about pricing")      # Kind(kind="deck", why="Its pages have the shape of slides ...", ...)

Decided from the shape of the pages, how they are written (few words, or running text), the program that made the file,
how many slides are printed on a sheet, and the word the person used. "unclear" is a real answer: the caller then does
what changes least (treat it as a report) and says so. At most 12 pages are looked at. It never raises.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from statistics import median

from meshpool_harness.said import say

LOOK = 12                                             # pages looked at, spread over the file
_SLIDE_SHAPES = (16 / 9, 16 / 10, 4 / 3)              # long side to short side; A4 is 1.414, US letter 1.294
_PAPER = ((595, 842), (612, 792), (612, 1008), (842, 1191), (792, 1224), (420, 595), (499, 709), (729, 1032))      # points
_SLIDES_APP = re.compile(r"powerpoint|keynote|impress|beamer|google slides", re.I)
_PAGES_APP = re.compile(r"\bword\b|\bwriter\b|excel|\bcalc\b", re.I)
_SAYS_SLIDE = re.compile(r"\bsli(?:de|ed|d)s?\b|\bdeck\b|\bpresentation\b|\bdiapos?(?:itives?)?\b|شريح|شرائح|سلايد|عرض تقديمي|العرض التقديمي", re.I)
_SAYS_PAGE = re.compile(r"\bpages?\b|\breport\b|\brapport\b|\bcontract\b|\bcontrat\b|\bclause\b|صفح|تقرير|عقد|بند", re.I)
_GRIDS = ((3, 3), (2, 3), (3, 2), (2, 2), (1, 3), (1, 2))      # slides on a sheet: across, down; the most first


@dataclass
class Kind:
    kind: str                                         # deck | report | unclear
    why: str                                          # one plain sentence
    pages: int = 0
    size: tuple[float, float] = (0.0, 0.0)            # of the first page as it is shown, in points
    per_sheet: int = 1                                # slides printed on one page


@dataclass
class _Page:
    size: tuple[float, float]                         # as its text runs: a page put on its side counts as it is read
    lines: list                                       # (left, bottom, right, top) of each run of text
    words: int
    long: int                                         # lines of 70 letters and more: running text


def _sideways(tp) -> bool:
    """Most of its letters are drawn up or down the page. Asked of the letters: a browser places each one by itself, so a page
    of running text is a thousand narrow boxes, taller than wide, and an upright report was taken for wide slides."""
    import pypdfium2.raw as raw
    m, n, seen, up = raw.FS_MATRIX(), tp.count_chars(), 0, 0
    for i in range(0, n, max(1, n // 200)):
        if raw.FPDFText_IsGenerated(tp.raw, i) != 1 and raw.FPDFText_GetMatrix(tp.raw, i, m):
            seen, up = seen + 1, up + (abs(m.b) > abs(m.a))
    return up > seen / 2


def _joined(lines: list) -> list:
    """The boxes of one line as one box, where they follow each other with no more room than a space takes."""
    out: list = []
    for r in lines:
        if out:
            a, tall = out[-1], max(out[-1][3] - out[-1][1], r[3] - r[1])
            if min(a[3], r[3]) - max(a[1], r[1]) > 0.4 * min(a[3] - a[1], r[3] - r[1]) and -0.3 * tall < r[0] - a[2] < 0.6 * tall:
                out[-1] = (min(a[0], r[0]), min(a[1], r[1]), max(a[2], r[2]), max(a[3], r[3]))
                continue
        out.append(tuple(r))
    return out


def _page(page) -> _Page:
    w, h = page.get_size()
    tp = page.get_textpage()
    try:
        text = tp.get_text_range() or ""
        rects = [tp.get_rect(i) for i in range(min(tp.count_rects(), 3000))]
        sideways = _sideways(tp)
    finally:
        tp.close()
    left, bottom = page.get_cropbox()[:2]
    if page.get_rotation() in (90, 270):              # get_size is of the page as shown, the text is placed as it was drawn
        w, h = h, w
    lines = [(a - left, b - bottom, c - left, d - bottom) for a, b, c, d in rects if c > a and d > b]
    if sideways:
        w, h, lines = h, w, [(b, a, d, c) for a, b, c, d in lines]
    elif not lines:
        w, h = page.get_size()
    return _Page((w, h), _joined(lines), len(text.split()), sum(len(x.strip()) >= 70 for x in text.splitlines()))


def _full(p: _Page) -> bool:
    """A page of running text, not a slide."""
    return p.long >= 8 or p.words >= 450


def _heading(p: _Page) -> bool:
    tall = [r[3] - r[1] for r in p.lines]
    return len(tall) > 1 and max(tall) >= 13 and max(tall) >= 1.35 * median(tall)


def _is_grid(p: _Page, across: int, down: int) -> bool:
    """Each part of the page has its own title, of one size and in one place of its part."""
    w, h = p.size
    cells: dict = {}
    for r in p.lines:
        x, y = (r[0] + r[2]) / 2, (r[1] + r[3]) / 2
        crosses = any(r[0] < w * i / across - 4 and r[2] > w * i / across + 4 for i in range(1, across))
        if crosses and h * 0.08 < y < h * 0.92:       # a sheet's own header, date and page number may cross
            return False
        if not crosses:
            cells.setdefault((min(across - 1, int(x * across / w)), min(down - 1, int(y * down / h))), []).append(r)
    if len(cells) < across * down:
        return False
    title = {}
    for at, rs in cells.items():
        top = max(rs, key=lambda r: r[3] - r[1])
        if len(rs) < 3 or top[3] - top[1] < 1.3 * median(r[3] - r[1] for r in rs):
            return False
        title[at] = top
    size = title[0, 0][3] - title[0, 0][1]
    # a "g" or a "y" makes one title a third taller than the next, and lower
    return all(abs((t[3] - t[1]) - size) <= 0.4 * size and abs(t[1] - title[0, y][1]) <= 0.4 * size
               and (abs(t[0] - title[x, 0][0]) <= 3 or abs((t[0] + t[2]) - (title[x, 0][0] + title[x, 0][2])) <= 6)
               for (x, y), t in title.items())


def _per_sheet(pages: list[_Page], n: int, slides_app: bool) -> int:
    """How many slides are printed on a page; 1 when that can't be told. The last sheet may be half empty, and one page of
    four charts is not a sheet of slides."""
    full = pages[:-1] if len(pages) > 1 and n > 1 else pages
    if n < 2 and not slides_app:
        return 1
    return next((a * d for a, d in _GRIDS if sum(_is_grid(p, a, d) for p in full) > 0.7 * len(full)), 1)


def _like(size, shapes) -> bool:
    a, b = max(size), max(1.0, min(size))
    return any(abs(a / b - s) <= 0.012 * s for s in shapes)


def _on_paper(size) -> bool:
    a, b = sorted(size)
    return any(abs(a - x) <= 6 and abs(b - y) <= 6 for x, y in _PAPER)


def _decide(pages: list[_Page], n: int, app: str, asked: str) -> tuple[str, str, int]:
    slides_app, pages_app = bool(_SLIDES_APP.search(app)), bool(_PAGES_APP.search(app))
    says_slide, says_page = bool(_SAYS_SLIDE.search(asked)), bool(_SAYS_PAGE.search(asked))
    per = _per_sheet(pages, n, slides_app)
    if per > 1:
        return "unclear", say("read.pdf_sheets", f"It has {per} slides printed on each page.", n=per), per
    wide = [p for p in pages if p.size[0] > p.size[1] * 1.02]
    if 0.25 < len(wide) / len(pages) < 0.75:
        return "unclear", say("read.pdf_mixed", "Some of its pages are wide like slides and others are upright like a report."), 1
    full = sum(map(_full, pages)) > len(pages) / 2
    size = pages[len(pages) // 2].size
    if not len(wide) > len(pages) / 2:
        if slides_app and (full or _on_paper(size)):
            return "unclear", say("read.pdf_notes", "It comes from a slides program, but its pages are upright, like notes pages."), 1
        if not full and not _on_paper(size) and (slides_app or says_slide):
            return "deck", say("read.pdf_upright_slides", "Its pages are upright slides with few words on each."), 1
        if not full and says_slide and any(p.words for p in pages):
            return "unclear", say("read.pdf_upright_few", "Its pages are upright like a report, with few words on each like slides."), 1
        return "report", say("read.pdf_upright", "Its pages are upright, like a report or a contract."), 1
    if slides_app:
        return "deck", say("read.pdf_app", "It comes from a slides program."), 1
    if full and not (says_slide and _like(size, _SLIDE_SHAPES)):
        if pages_app and not says_slide:
            return "report", say("read.pdf_wide_report", "It was made as a document, with its pages on their side."), 1
        return "unclear", say("read.pdf_wide_full", "Its pages are wide like slides, but full of running text like a report."), 1
    if pages_app:
        return ("unclear" if says_slide else "report",
                say("read.pdf_wide_report", "It was made as a document, with its pages on their side."), 1)
    if _like(size, _SLIDE_SHAPES) or (says_slide and not says_page):
        return "deck", say("read.pdf_slides", "Its pages have the shape of slides."), 1
    if not says_page and n >= 3 and sum(map(_heading, pages)) >= 0.8 * len(pages):
        return "deck", say("read.pdf_headed", "Its pages are wide, each with a large title and few words, like slides."), 1
    return "unclear", say("read.pdf_wide", "Its pages are wide, and nothing shows whether they are slides or pages of a report."), 1


def kind(path: str | Path, asked: str = "") -> Kind:
    n, size = 0, (0.0, 0.0)
    try:
        from meshpool_harness import pdfium_lock as PL
        with PL.document(path) as doc:
            n = len(doc)
            look = sorted({round(i * (n - 1) / max(1, min(n, LOOK) - 1)) for i in range(min(n, LOOK))})
            meta, pages = doc.get_metadata_dict(), []
            for i in look:
                page = doc[i]
                try:
                    size = tuple(map(float, page.get_size())) if i == 0 else size
                    pages.append(_page(page))
                finally:
                    page.close()
        what, why, per = _decide(pages, n, f"{meta.get('Creator', '')} {meta.get('Producer', '')}", str(asked or ""))
        return Kind(what, why, n, size, per)
    except Exception as e:  # noqa: BLE001 - locked, damaged, not a PDF: nobody can say, and that is the answer
        from meshpool_harness.docread import swallowed
        swallowed(e, "pdf_kind.kind")
        return Kind("unclear", say("read.pdf_closed", "It could not be opened, so its pages could not be looked at."), n, size)
