"""What a conversion cannot do or leaves out, said with it (hunt X9, X10): "Saved: offer.pdf" said nothing about a hidden
slide that is not in the PDF, a deleted price that is, or the macros that are gone."""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

_PAGES = {"pdf", "png", "jpg", "jpeg", "svg"}
_PICTURES = _PAGES - {"pdf"}
_WITH_MACROS = {"docm", "dotm", "xlsm", "xltm", "xlsb", "pptm", "ppsm", "potm", "doc", "xls", "ppt", "odt", "ods", "odp"}


def locked(p: Path) -> str:
    """The reader's sentence for a file with a password, before LibreOffice is asked (it says only "could not be
    loaded"); "" when the file opens without one."""
    from meshpool_harness import docread
    ext = p.suffix.lower()
    if docread.ole_kind(p) == "encrypted":
        return str(docread._protected(p) or f"{p.name} is password-protected (encrypted). Ask the user to remove the password "
                   "and save it again, or to share a copy without one.")
    if ext == ".pdf":
        try:
            from pypdf import PdfReader
            r = PdfReader(str(p))
            if r.is_encrypted and not int(r.decrypt("")):
                return f"{p.name} is password-protected. Ask the user for a copy without the password."
        except Exception:  # noqa: BLE001 - a damaged PDF: the conversion says so
            return ""
    if ext in (".odt", ".ods", ".odp"):
        try:
            with zipfile.ZipFile(p) as z:
                if b"encryption-data" in z.read("META-INF/manifest.xml"):
                    return f"{p.name} is password-protected. Ask the user for a copy without the password."
        except (OSError, KeyError, zipfile.BadZipFile):
            return ""
    return ""


def _n(n: int, one: str) -> str:
    return f"{n} {one}{'' if n == 1 else 's'}"


def left_out(p: Path, to: str) -> str:
    """One sentence for each thing of p that is not in the converted file, or is in it and should perhaps not be."""
    out: list = []
    try:
        with zipfile.ZipFile(p) as z:
            names = z.namelist()
            text = {n: z.read(n) for n in names if re.fullmatch(
                r"word/(?:document|comments|header\d*|footer\d*|footnotes)\.xml|ppt/presentation\.xml|ppt/slides/slide\d+\.xml|"
                r"xl/workbook\.xml|xl/comments\d*\.xml", n)}
    except (OSError, zipfile.BadZipFile, RuntimeError):
        names, text = [], {}
    whole = b"".join(text.values())
    paged = to in _PAGES
    changes = len(re.findall(rb"<w:(?:ins|del|moveFrom|moveTo) ", whole))
    if changes and paged:
        out.append(f"It shows {_n(changes, 'tracked change')} as marked text, with the deleted words still in it: for a clean "
                   "copy, accept or reject them first.")
    hidden = sum(bool(re.search(rb'<p:sld\b[^>]*\sshow="(?:0|false)"', b)) for n, b in text.items() if n.startswith("ppt/slides/"))
    if hidden and paged:
        out.append(f"{_n(hidden, 'hidden slide')} {'is' if hidden == 1 else 'are'} not in it.")
    sheets = len(re.findall(rb'<sheet\b[^>]*\sstate="(?:hidden|veryHidden)"', text.get("xl/workbook.xml", b"")))
    if sheets and paged:
        out.append(f"{_n(sheets, 'hidden sheet')} {'is' if sheets == 1 else 'are'} not in it.")
    if any(n.endswith("vbaProject.bin") for n in names) and to not in _WITH_MACROS:
        out.append("The macros are not in it.")
    math = len(re.findall(rb"<m:oMath[ >]", whole))
    if math and paged:
        out.append(f"{_n(math, 'equation')} may be missing from it: look at it before you hand it over.")
    comments = len(re.findall(rb"<(?:w:comment|comment) ", b"".join(b for n, b in text.items() if "comments" in n)))
    if comments and paged:
        out.append(f"{_n(comments, 'comment')} {'is' if comments == 1 else 'are'} not in it.")
    if any(n.startswith("ppt/notesSlides/notesSlide") for n in names) and paged:
        out.append("The speaker notes are not in it.")
    if to in _PICTURES:
        out.append("A picture holds the first page only.")
    return " ".join(out)
