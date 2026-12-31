"""After an office engine built a file: when the turn has looked at it enough and the reply is due.

0.0.33 (the water cycle chat): the deck was built and saved at 14:39, then the agent checked it, asked for a revision that
was refused, read it three times and never told the user the file was there. So the third time one tool looks at, or
redoes, the same finished file is not run, and the model is told to answer. Until 0.0.52 the count was one number for the
whole turn and every call added to it, so "make a deck, a memo and an Excel tracker, then zip all three" ended without the
zip (B3).

Counted now: LOOKS and REDOES of that one file, matched by its path. Nothing else is: not a call that makes or changes
something (a memo, a zip, a PDF of the deck, new slides, an edit), a look at another file, a source read, or the wait for
a build. Each tool has its own count: a model is checked, recalculated and then read for the memo that quotes it, and the
repair of what a check found is not one more check. A look that names a part of the file (pages, a sheet, cells) is counted
for that part alone: a memo that quotes three sheets reads three sheets, and a 20-page report is drawn eight pages at a
time. A file that something else changed (an edit, a script) is looked at anew. The count of all files is dropped when the
person adds a message or a reply is sent back to be repaired."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

LOOKS = frozenset({"check_deck", "check_workbook", "check_document", "deck_check", "excel_audit", "view_output",
                   "measure_office_file", "read_document", "recalc_and_read", "recalc_values"})
REDOES = frozenset({"revise_slides"})
ALLOWED = 2                                      # calls of one tool on one finished file, or on one part of it; then refused
_MANY = 5000                                     # pages of one call told apart
# the files whose pages, sheets or cells a tool can show one by one; for any other file it shows the whole, whatever it is given
_OFFICE = (".pdf", ".pptx", ".ppt", ".docx", ".doc", ".odt", ".odp", ".ods", ".xlsx", ".xls", ".rtf")
_PAGED = {"view_output": _OFFICE, "measure_office_file": (".pdf",), "read_document": (".pdf", ".pptx", ".pptm")}
_BOOKS = (".xlsx", ".xlsm", ".xls")

_NAME = r"([^\n]+?\.(?:pptx|docx|xlsx|xlsm|pdf))\b"
_SAVED = re.compile(r"\b(?:Saved as:|saved it as) " + _NAME)
_LISTED = re.compile(r"\bFiles:((?:\s*(?:^|(?<=\s))- [^\n]+)+)", re.M)
_ITEM = re.compile(r"(?:^|(?<=\s))- " + _NAME, re.M)
_DONE = re.compile(r"(?m)^Files:|\bFiles: -|\bthe file is built\b|\bSaved as:")
_DRAFT = re.compile(r"EMPTY SHELL, NOT A MODEL|DRAFT, NOT FINISHED")

STOP = ("[meshpool] Not run: the file is built, checked and saved. Stop here and answer the user now: where the file is, "
        "what it contains, and what the checks flagged. Do not read, check or revise it again unless the user asks. If "
        "another part of the request is still open, do that part first.")


def _args(c: dict) -> dict:
    try:
        a = json.loads((c.get("function") or {}).get("arguments") or "{}")
    except (ValueError, TypeError):
        return {}
    return a if isinstance(a, dict) else {}


def call_path(c: dict) -> str:
    """The file a tool call names, as written ("" when it names none)."""
    a = _args(c)
    return str(a.get("path") or a.get("file") or a.get("file_path") or a.get("deck") or "")


def _pages(spec) -> list[str]:
    """"1,3-5" or [1, 3] -> each page by its number; words that are no page number stay as they are."""
    out: list[str] = []
    for one in spec if isinstance(spec, (list, tuple)) else str(spec).split(","):
        one = re.sub(r"\s", "", str(one))
        m = re.fullmatch(r"(\d{1,9})-(\d{1,9})", one)
        if m:
            a, b = int(m[1]), int(m[2])
            out += [str(n) for n in range(a, min(b, a + _MANY) + 1)]
        elif one:
            out.append(str(int(one)) if re.fullmatch(r"\d{1,9}", one) else one)
    return list(dict.fromkeys(out))


def _shown_deck_pages(path: str) -> int:
    """How many pages a whole-deck look draws: 0 when the file cannot be counted, so the old 1-8 count stands."""
    p = Path(os.path.expanduser(path))
    if not p.is_file():
        p = Path(os.environ.get("MESHPOOL_PROJECT") or os.getcwd()) / path
    if p.suffix.lower() != ".pptx" or not p.is_file():
        return 0
    try:
        from pptx import Presentation
        return sum(s._element.get("show") not in ("0", "false") for s in Presentation(str(p)).slides)     # hidden slides are not drawn (view.py)
    except Exception:  # noqa: BLE001
        return 0


def parts(short: str, c: dict) -> list[str]:
    """The parts of the file a look is at: its pages, its sheet, its cells. [""] when it is at the whole file,
    as a redo always is."""
    a, name = _args(c), call_path(c).lower()
    pages = a.get("pages") if name.endswith(_PAGED.get(short, ())) else None
    if short == "view_output":                   # it draws the first few of the pages asked for, not all of them
        from meshpool_harness.view import DECK, MAX_PAGES, MAX_SHEET_PAGES
        if not pages and name.endswith(tuple(DECK)):
            n = _shown_deck_pages(call_path(c))
            if n > MAX_PAGES:
                out = [str(i) for i in range(1, min(n, MAX_SHEET_PAGES) + 1)]
            else:
                out = _pages(f"1-{MAX_PAGES}")[:MAX_PAGES]
        else:
            out = _pages(pages or f"1-{MAX_PAGES}")[:MAX_PAGES]
    else:
        out = _pages(pages) if pages else []
    if not name.endswith(_BOOKS):
        return out or [""]
    sheet, cells = str(a.get("sheet") or "").strip(), a.get("cells") or a.get("refs") or a.get("range")
    if sheet and not cells and "!" in sheet:     # "'5. Sensitivities'!A17:F24" given as the sheet
        sheet, cells = "", sheet
    if cells:
        from meshpool_harness.docread import split_refs
        from meshpool_harness.xl_cells import parse_ref
        for ref in cells if isinstance(cells, (list, tuple)) else split_refs(str(cells)):
            tab, at = parse_ref(str(ref), sheet or None)
            out.append(f"{tab or ''}!{at}".lower())
    elif sheet:
        out.append(sheet.lower())
    return list(dict.fromkeys(out)) or [""]


def sig(p) -> tuple | None:
    """What tells whether a file changed: its time and size, None when it is not there."""
    try:
        st = os.stat(p)
        return (st.st_mtime_ns, st.st_size)
    except (OSError, ValueError):                # ValueError: a NUL in the name
        return None


def _abs(root, path: str) -> str:
    try:
        return os.path.realpath(os.path.join(str(root), os.path.expanduser(path)))
    except ValueError:                           # a NUL in the name: no file; the tool says so itself
        return ""


def made(text: str) -> list[str]:
    """The files an engine's report names as built, in its order."""
    names = _SAVED.findall(text) + [n for block in _LISTED.findall(text) for n in _ITEM.findall(block)]
    return list(dict.fromkeys(n.strip() for n in names))


def _finished(counts: dict, root, path: str) -> str:
    """The finished file `path` means: by its full path, or by its name when nothing is at that path (the office tools
    find a file by its name). A call that names no file looks at the one finished last."""
    if not path:
        return next(reversed(counts), "")
    full = _abs(root, path)
    if full in counts:
        return full
    if os.path.exists(full):
        return ""
    return next((k for k in counts if os.path.basename(k) == os.path.basename(full)), "")


def refusal(g: dict, short: str, c: dict, root, asks: tuple) -> str:
    """STOP when this call is one look too many at a finished file, else "" (and the look is counted). `asks` changes
    when more was asked for since: the person added a message, or the reply was sent back."""
    counts = g.get("office_done")
    if g.get("office_done_asks") != asks:
        g["office_done_asks"] = asks
        if counts:
            counts.clear()
    if not counts or short not in LOOKS | REDOES:
        return ""
    key = _finished(counts, root, call_path(c))
    if not key:
        return ""
    seen, before = counts[key]
    now = sig(key)
    if now != before:
        seen = {}                                # edited since: this call is not a repeat, and "checked" would be false
    at = [(short, p) for p in parts(short, c)]   # each tool its own count, for the whole file ("") or each part of it
    if all(seen.get(p, 0) >= ALLOWED for p in at):
        return STOP
    counts[key] = ({**seen, **{p: seen.get(p, 0) + 1 for p in at}}, now)
    return ""


def note(g: dict, short: str, c: dict, text: str, root, going: bool) -> None:
    """After an engine's call: a file it finished starts at no looks; one it left unfinished, or is still redoing, is not
    a finished file (the owner's Edita DCF, 14 Dec: every repair of a draft was refused)."""
    counts = g.setdefault("office_done", {})
    if going or _DRAFT.search(text):
        for name in made(text) + [call_path(c)]:
            if name or short in REDOES:
                counts.pop(_finished(counts, root, name), None)
        return
    if short in REDOES:                          # what it drew anew is looked at anew; the redoes themselves still count,
        key = _finished(counts, root, call_path(c))              # or check, redo, check, redo had no end
        if key and sig(key) != counts[key][1]:
            counts[key] = ({k: n for k, n in counts[key][0].items() if k[0] in REDOES}, sig(key))
        return
    if not _DONE.search(text):
        return
    for name in made(text):
        key = _abs(root, name)
        counts.pop(key, None)                    # last in the order: what a look without a path means
        counts[key] = ({}, sig(key))
