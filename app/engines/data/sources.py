"""The quote sources of a data analysis: the text of each input file, whole, that quotes in the answer are checked
against (engines/data/checks.py check_quotes).

- Text files are decoded whatever wrote them: a byte-order mark names UTF-16 or UTF-8, else UTF-8, else Windows-1252
  (docread.decode_text). Reading them as UTF-8 turned Excel's "Unicode text" and Notepad's UTF-16 into noise, and
  every quote from them was rejected as made up.
- Documents are read with the app's reader with OCR on, so a scanned PDF or a photo of a page is a source too (with
  OCR off, its quotes could never match anything).
- Long documents are read in parts and joined, never cut: the reader stops at 200,000 characters per call and at 80
  pages of a PDF, and a quote from page 120 was rejected.
"""
from __future__ import annotations

import sys
from pathlib import Path

TEXT_EXT = (".txt", ".md", ".vtt", ".srt", ".text", ".log")
PDF_PART = 40                     # pages per read: the reader OCRs at most 40 pages per call
PART_CHARS = 5_000_000            # characters per read: large enough that one part is never cut
MAX_TEXT_BYTES = 200_000_000      # a text file larger than this is not a set of interview notes


def _failed(text: str) -> bool:
    low = text.lower()
    return low.startswith(("could not read", "meshpool cannot read")) or "is password-protected" in low[:300]


def _pdf_pages(p: Path) -> int:
    try:
        from pypdf import PdfReader
        return len(PdfReader(str(p)).pages)
    except Exception:  # noqa: BLE001 - unreadable here: the reader says why when it is read
        return 0


def load_source(path: str | Path) -> str | None:
    """The whole text of one input file, or None when it has no text to quote (or cannot be read)."""
    from meshpool_harness import docread as DR
    p = Path(path)
    if p.suffix.lower() in TEXT_EXT:
        with open(p, "rb") as fh:
            raw = fh.read(MAX_TEXT_BYTES)
        return DR.decode_text(raw, cut=p.stat().st_size > len(raw))
    if p.suffix.lower() == ".pdf":
        n = _pdf_pages(p)
        if n > PDF_PART:
            parts = []
            for a in range(1, n + 1, PDF_PART):
                part = DR.extract(p, max_chars=PART_CHARS, pages=f"{a}-{min(n, a + PDF_PART - 1)}", ocr="auto")
                if not _failed(part):
                    parts.append(part)
            return "\n".join(parts) or None
    if DR.is_document(p) or DR.is_image(p):
        text = DR.extract(p, max_chars=PART_CHARS, ocr="auto")
        return None if _failed(text) else text
    return None


def load_sources(files: list[str] | None) -> dict[str, str]:
    """{file name: text} for every input that has text. An unreadable attachment does not stop the analysis, but it
    is said on stderr (the job's log)."""
    sources: dict[str, str] = {}
    for f in files or []:
        if not Path(f).is_file():
            continue
        name = Path(f).name
        try:
            text = load_source(f)
            if text:
                sources[name] = text
        except Exception as e:  # noqa: BLE001 - an unreadable attachment must not stop the run, but is not silent
            print(f"data engine: could not load {name} as a quote source ({type(e).__name__}: {e})", file=sys.stderr)
    return sources
