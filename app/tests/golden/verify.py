"""What "a real file" means for a golden flow. Each check returns a list of problems; [] is a pass.

xlsx: opens, recalculates in LibreOffice with no error value anywhere, has live formulas, and every typed-in number on
      an inputs/assumptions sheet has a Source beside it (no "user provided" for a figure the user never gave).
pptx: opens, every slide has a title that is a sentence (an action title), nothing is left empty or a placeholder.
docx: opens, has headings and body text, no template placeholder or "TODO" left in.
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

ERRORS = ("#REF!", "#DIV/0!", "#NAME?", "#VALUE!", "#N/A", "#NUM!", "#NULL!", "Err:")
PLACEHOLDER = re.compile(r"\b(TODO|TBD|lorem ipsum|XXX|\[insert|\[source\]|<placeholder>)", re.I)
INPUT_SHEET = re.compile(r"input|assumption", re.I)
FAKE_SOURCE = re.compile(r"^\s*(user[ -]?provided|n/?a|tbd|assumed|none|-)\s*$", re.I)


def xlsx(path: Path, require_sources: bool = True, min_formulas: int = 10) -> list[str]:
    from openpyxl import load_workbook
    problems = []
    try:
        wb = load_workbook(path)                       # formulas
    except Exception as e:  # noqa: BLE001
        return [f"{path.name} does not open: {type(e).__name__}: {e}"]
    formulas = sum(1 for ws in wb for row in ws.iter_rows() for c in row if isinstance(c.value, str) and c.value.startswith("="))
    if formulas < min_formulas:
        problems.append(f"only {formulas} formulas: the model is typed-in numbers, not a model")
    from engines.sheets import qa
    if hasattr(qa, "values_or_why"):
        vals, why = qa.values_or_why(str(path))
    else:                                              # older releases (0.0.28): same recalculation, no wrapper
        try:
            vals, why = qa.recalc_values(str(path)), ""
        except Exception as e:  # noqa: BLE001
            vals, why = None, f"{type(e).__name__}: {e}"
    if vals is None:
        problems.append(f"could not recalculate: {why}")
    else:
        for ws in vals:
            for row in ws.iter_rows():
                for c in row:
                    if isinstance(c.value, str) and c.value.startswith(ERRORS):
                        problems.append(f"{ws.title}!{c.coordinate} is {c.value}")
        empty = [ws.title for ws in vals if ws.max_row <= 1 and ws.max_column <= 1]
        if empty:
            problems.append(f"empty sheets: {empty}")
    if require_sources:
        for ws in wb:
            if not INPUT_SHEET.search(ws.title):
                continue
            head = {str(c.value).strip().lower(): c.column for row in ws.iter_rows(min_row=1, max_row=6) for c in row
                    if isinstance(c.value, str)}
            scol = next((col for k, col in head.items() if k.startswith("source")), None)
            if scol is None:
                problems.append(f"{ws.title}: no Source column")
                continue
            for row in ws.iter_rows():
                nums = [c for c in row if isinstance(c.value, (int, float)) and not isinstance(c.value, bool)
                        and c.column != scol and not (row[0].row <= 6)]
                if not nums:
                    continue
                src = ws.cell(row=row[0].row, column=scol).value
                if not isinstance(src, str) or len(src.strip()) < 8 or FAKE_SOURCE.match(src):
                    problems.append(f"{ws.title} row {row[0].row}: typed-in number with no real source ({src!r})")
    return problems


def pptx(path: Path, min_slides: int = 3, min_title_words: int = 6) -> list[str]:
    problems = []
    try:
        from pptx import Presentation
        prs = Presentation(str(path))
    except Exception as e:  # noqa: BLE001
        return [f"{path.name} does not open: {type(e).__name__}: {e}"]
    if len(prs.slides) < min_slides:
        problems.append(f"{len(prs.slides)} slides, expected at least {min_slides}")
    for i, sl in enumerate(prs.slides, 1):
        title = sl.shapes.title.text_frame.text.strip() if sl.shapes.title is not None else ""
        if len(title.split()) < min_title_words:
            problems.append(f"slide {i}: title is not a sentence ({title!r})")
        texts = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
        if PLACEHOLDER.search(" ".join(texts)):
            problems.append(f"slide {i}: placeholder text left in")
        for sh in sl.shapes:
            if sh.is_placeholder and sh.has_text_frame and not sh.text_frame.text.strip():
                problems.append(f"slide {i}: empty placeholder {sh.name}")
    return problems


def docx(path: Path, min_words: int = 150) -> list[str]:
    problems = []
    try:
        from docx import Document
        d = Document(str(path))
    except Exception as e:  # noqa: BLE001
        return [f"{path.name} does not open: {type(e).__name__}: {e}"]
    text = "\n".join(p.text for p in d.paragraphs)
    if len(text.split()) < min_words:
        problems.append(f"only {len(text.split())} words")
    if not any(p.style.name.lower().startswith("heading") for p in d.paragraphs):
        problems.append("no headings")
    if PLACEHOLDER.search(text):
        problems.append("placeholder text left in")
    return problems


def zip_ok(path: Path) -> list[str]:
    try:
        with zipfile.ZipFile(path) as z:
            bad = z.testzip()
        return [f"corrupt member {bad}"] if bad else []
    except zipfile.BadZipFile as e:
        return [f"{path.name} is not a valid Office file: {e}"]
