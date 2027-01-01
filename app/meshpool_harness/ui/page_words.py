"""The words of each slide or page in the preview, for a person who cannot see its picture: a title for the picture's
name, and the text that follows it out of sight (preview.js: pvSayPage). Sent with GET /api/preview.

A deck's words come from the .pptx itself, in the order the slide reads (its title first, then from the top down); a
document's, and any deck python-pptx cannot read, from the pages' own text. Read once per version of the file and kept
beside its pictures. It never raises: without the words the pages are still shown."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from meshpool_harness import pdfium_lock as _PL
from meshpool_harness.core.swallowed import swallowed

MAX_TITLE, MAX_TEXT = 200, 6000        # characters for one page
DECK = {".pptx", ".pptm", ".ppsx", ".potx"}
_TITLE_PT = 18                         # a line this large at the top of a slide is its title, whatever the shape is called


def words(src: Path, pdf: Path, pages: int, kept: Path) -> list[dict]:
    """[{"title", "text"}] for the first `pages` pages."""
    try:
        got = json.loads(kept.read_text(encoding="utf-8"))
        if isinstance(got, list) and len(got) == pages:
            return got
    except (OSError, ValueError):
        pass
    try:
        out = _slides(src, pages) if src.suffix.lower() in DECK else None
        out = _pages(pdf, pages) if out is None else out
    except Exception as e:  # noqa: BLE001 - an odd file is still shown, without its words
        swallowed(e, "page_words.words")
        return []
    try:
        kept.parent.mkdir(parents=True, exist_ok=True)
        part = kept.with_name(f"words.{os.getpid()}.{threading.get_ident()}.tmp")
        part.write_text(json.dumps(out, ensure_ascii=False), encoding="utf-8")
        os.replace(part, kept)
    except OSError as e:
        swallowed(e, "page_words.keep")
    return out


def _clean(s: str) -> str:
    lines = (" ".join(x.replace("\x0b", " ").replace("\ufffe", "-").split()) for x in str(s).replace("\r", "\n").split("\n"))
    return "\n".join(x for x in lines if x)[:MAX_TEXT]


def _pages(pdf: Path, pages: int) -> list[dict]:
    out = []
    with _PL.document(pdf) as doc:
        for i in range(pages):
            pg = doc[i]
            try:
                tp = pg.get_textpage()
                try:
                    out.append({"title": "", "text": _clean(tp.get_text_bounded())})
                finally:
                    tp.close()
            finally:
                pg.close()
    return out


def _slides(src: Path, pages: int) -> list[dict] | None:
    """None when the file's slides are not the pages on the screen (one that is hidden is not drawn), or it cannot be read."""
    try:
        from pptx import Presentation
        slides = [s for s in Presentation(str(src)).slides if s._element.get("show") not in ("0", "false")]
    except Exception as e:  # noqa: BLE001 - a damaged part: LibreOffice drew it, so its pages have the text
        swallowed(e, "page_words.slides")
        return None
    if len(slides) < pages:
        return None
    return [_slide(s) for s in slides[:pages]]


def _slide(slide) -> dict:
    parts = sorted(_leaves(slide.shapes), key=lambda x: (x[0], x[1]))
    head = _title_shape(slide, parts)
    title = " ".join(_text(head).split()) if head is not None else ""
    lines = [t for _, _, sh in parts if head is None or sh._element is not head._element for t in _lines(sh)]
    return {"title": title[:MAX_TITLE], "text": _clean("\n".join(([title] if title else []) + lines))}


def _leaves(shapes, dx=0, dy=0, depth=0):
    """(top, left, shape) of everything on the slide that can hold words, groups opened."""
    for sh in shapes:
        top, left = (sh.top or 0) + dy, (sh.left or 0) + dx
        if hasattr(sh, "shapes") and depth < 8:        # a group: its parts, where the group is
            inner = [(x.top or 0, x.left or 0) for x in sh.shapes]
            if inner:
                yield from _leaves(sh.shapes, left - min(x[1] for x in inner), top - min(x[0] for x in inner), depth + 1)
        else:
            yield round(top / 91440), left, sh         # a tenth of an inch: boxes on one line are read across


def _text(sh) -> str:
    return sh.text_frame.text.strip() if getattr(sh, "has_text_frame", False) else ""


def _title_shape(slide, parts):
    t = slide.shapes.title
    if t is not None and _text(t):
        return t
    for _, _, sh in parts:
        if str(sh.name).lower().startswith("title") and _text(sh):
            return sh
    for _, _, sh in parts[:6]:                         # drawn as a plain text box: the first large line near the top
        sizes = [r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size] if _text(sh) else []
        if sizes and max(sizes) >= _TITLE_PT and len(_text(sh)) <= MAX_TITLE:
            return sh
    return None


def _lines(sh) -> list[str]:
    try:
        if getattr(sh, "has_table", False) and sh.has_table:
            from engines.forge.rtl_table import as_read
            return [", ".join(c for c in (" ".join(x.text.split()) for x in row) if c) for row in as_read(sh)]
        if getattr(sh, "has_chart", False) and sh.has_chart:
            from meshpool_harness.figures_match import shown_series
            plot = sh.chart.plots[0]
            cats = [str(c) for c in plot.categories]
            return [f"{s.name}: " + ", ".join(f"{c} {v:g}" for c, v in zip(cats, s.values) if v is not None) for s in shown_series(plot)]
        return _text(sh).split("\n")
    except Exception as e:  # noqa: BLE001 - one odd shape is skipped, never the slide
        swallowed(e, "page_words.shape")
        return []
