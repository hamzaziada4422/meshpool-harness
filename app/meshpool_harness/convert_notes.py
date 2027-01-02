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


_KINDS = {"calc": ("a spreadsheet", "a workbook", (".xlsx", ".xlsm", ".xls", ".xlsb", ".ods", ".csv", ".tsv")),
          "writer": ("a text document", "a Word file", (".docx", ".docm", ".doc", ".odt", ".rtf", ".md")),      # a .txt may be a table
          "impress": ("a presentation", "a presentation", (".pptx", ".pptm", ".ppsx", ".ppt", ".odp"))}
_INSTEAD = {"calc": "write its table to a .csv file and convert that one to xlsx with convert_document", "writer": "build the Word file with make_document",
            "impress": "build the deck with make_deck"}
NO_WAY = "Running convert_document again changes nothing. "


def _wanted(to: str) -> str:
    return next((k for k, (_, _, ext) in _KINDS.items() if f".{to}" in ext and to not in ("csv", "tsv", "md")), "")


def no_filter(p: Path, to: str) -> str:
    """The same sentence for a pair that only LibreOffice knows it can't make."""
    return (f"{p.name} was not converted: a {p.suffix.lower()} file can't be saved as .{to}. {NO_WAY}"
            f"Read it with read_document, then {_INSTEAD.get(_wanted(to), 'build the file with the tool for that kind')}.")


def no_way(p: Path, to: str) -> str:
    """Why p can never become a `to` (a workbook a Word file, a letter a workbook), and which tool makes that file; "" when it can, or may."""
    from meshpool_harness import lo_run
    want = _wanted(to)
    have = lo_run.module_of(p)
    have = have if have in _KINDS else next((k for k, (_, _, ext) in _KINDS.items() if p.suffix.lower() in ext), "")
    if not want or not have or want == have:
        return ""
    return (f"{p.name} was not converted: it is {_KINDS[have][0]}, and no conversion makes {_KINDS[want][1]} of that. {NO_WAY}"
            f"Read it with read_document, then {_INSTEAD[want]}.")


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


_SHEETS = {".xlsx", ".xlsm", ".xltx", ".xltm", ".xlsb", ".xls", ".ods", ".csv", ".tsv"}


def pages(src: Path, made: Path) -> tuple[int, str]:
    """(how many pages the PDF has, "It has 16 pages: Plan (1-3), Rates (4)."): the sheets as the PDF itself lists them, so a hidden or an empty one
    is not named. (0, "") when it can't be read."""
    try:
        from pypdf import PdfReader
        r = PdfReader(str(made))
        n = len(r.pages)
        sheets = [(str(x.title), r.get_destination_page_number(x) + 1) for x in r.outline if not isinstance(x, list)] if src.suffix.lower() in _SHEETS - {".csv", ".tsv"} else []
    except Exception:  # noqa: BLE001 - the file is there; only its pages are not told
        return 0, ""
    ends = [max(first, at - 1) for first, at in zip([at for _, at in sheets], [*(at for _, at in sheets[1:]), n + 1])]
    named = [f"{name} ({at}{f'-{end}' if end > at else ''})" for (name, at), end in zip(sheets, ends)]
    more = f" and {_n(len(named) - 30, 'more sheet')}" if len(named) > 30 else ""
    return n, f"It has {_n(n, 'page')}" + (f", by sheet: {', '.join(named[:30])}{more}" if named else "") + "."


def _own_hashes(p: Path) -> bool:
    """The workbook may show ### by itself: as a text, or drawn by a formula such as REPT("#", 5). The #,### of a number
    format is none of it."""
    try:
        with zipfile.ZipFile(p) as z:
            parts = {n: z.read(n) for n in z.namelist() if n.endswith((".xml", ".bin"))}
    except (OSError, zipfile.BadZipFile, RuntimeError):
        parts = {"": p.read_bytes()}
    for name, b in parts.items():
        if name.endswith("styles.xml"):
            b = b"".join(re.findall(rb"&quot;(.*?)&quot;", b))
        elif name.endswith(".xml"):
            if re.search(rb"""(?:"|&quot;)#+(?:"|&quot;)""", b):
                return True
            b = re.sub(rb"<(f|c:formatCode|formula\d?)\b[^>]*>[^<]*</\1>|\bformatCode=\"[^\"]*\"", b"", b)
        if b"###" in b or "###".encode("utf-16-le") in b:
            return True
    return False


def _drawn_hashes(p: Path) -> bool:
    """A formula without a saved result draws ### (bars of =REPT(A1,C2)), or may do so as its result can't be had here."""
    from meshpool_harness import xl_values
    need = xl_values._uncached(p)
    if not need:
        return bool(need is None and xl_values._count_reason(p))
    got = xl_values.values(p) or {}
    return any(k not in got or "###" in str(got[k]) for k in need)


def too_narrow(src: Path, made: Path) -> str:
    """One sentence when figures of a workbook stand as ### in the PDF made of it. LibreOffice writes ### for a figure its
    column has no room for; in the workbook a person sees it and widens the column, a PDF goes out as it is."""
    if src.suffix.lower() not in _SHEETS or made.suffix.lower() != ".pdf":
        return ""
    from meshpool_harness.agent.look import _pdf_texts
    figures, pages = 0, []
    try:
        for i, text in enumerate(_pdf_texts(made), 1):
            if n := sum(len(x) // 3 for x in re.findall(r"#{3,}", text)):
                figures += n
                pages.append(i)
        if not figures or _own_hashes(src) or _drawn_hashes(src):
            return ""
    except Exception as e:  # noqa: BLE001 - the file is saved either way
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "convert_notes.too_narrow")
        return ""
    at = ", ".join(map(str, pages[:8])) + (" and others" if len(pages) > 8 else "")
    return (f"{_n(figures, 'figure')} in it can't be read: {'it stands' if figures == 1 else 'they stand'} as ### on page"
            f"{'' if len(pages) == 1 else 's'} {at}, because the column is too narrow. Widen the columns in the workbook "
            "and convert it again.")
