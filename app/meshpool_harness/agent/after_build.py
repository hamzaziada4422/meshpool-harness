"""After an office engine built a file: when the turn has looked at it enough and the reply is due.

0.0.33 (the water cycle chat): the deck was built and saved at 14:39, then the agent checked it, asked for a revision that
was refused, read it three times and never told the user the file was there. So the third look at, or redo of, the same
finished file is not run, and the model is told to answer. Until 0.0.52 the count was one number for the whole turn and
every call added to it, so "make a deck, a memo and an Excel tracker, then zip all three" ended without the zip (B3).

Counted now: LOOKS and REDOES of that one file, matched by its path. Nothing else is: not a call that makes or changes
something (a memo, a zip, a PDF of the deck, new slides, an edit), a look at another file, a source read, or the wait for
a build. A file that something else changed (an edit, a script) is looked at anew. The count of all files is dropped when
the person adds a message or a reply is sent back to be repaired."""
from __future__ import annotations

import json
import os
import re

LOOKS = frozenset({"check_deck", "check_workbook", "check_document", "deck_check", "excel_audit", "view_output",
                   "measure_office_file", "read_document", "recalc_and_read", "recalc_values"})
REDOES = frozenset({"revise_slides"})
ALLOWED = 2                                      # looks and redoes of one finished file; the next one is refused

_NAME = r"([^\n]+?\.(?:pptx|docx|xlsx|xlsm|pdf))\b"
_SAVED = re.compile(r"\b(?:Saved as:|saved it as) " + _NAME)
_LISTED = re.compile(r"\bFiles:((?:\s*(?:^|(?<=\s))- [^\n]+)+)", re.M)
_ITEM = re.compile(r"(?:^|(?<=\s))- " + _NAME, re.M)
_DONE = re.compile(r"(?m)^Files:|\bFiles: -|\bthe file is built\b|\bSaved as:")
_DRAFT = re.compile(r"EMPTY SHELL, NOT A MODEL|DRAFT, NOT FINISHED")

STOP = ("[meshpool] Not run: the file is built, checked and saved. Stop here and answer the user now: where the file is, "
        "what it contains, and what the checks flagged. Do not read, check or revise it again unless the user asks. If "
        "another part of the request is still open, do that part first.")


def call_path(c: dict) -> str:
    """The file a tool call names, as written ("" when it names none)."""
    try:
        a = json.loads((c.get("function") or {}).get("arguments") or "{}")
    except (ValueError, TypeError):
        return ""
    a = a if isinstance(a, dict) else {}
    return str(a.get("path") or a.get("file") or a.get("file_path") or a.get("deck") or "")


def sig(p) -> tuple | None:
    """What tells whether a file changed: its time and size, None when it is not there."""
    try:
        st = os.stat(p)
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def _abs(root, path: str) -> str:
    return os.path.realpath(os.path.join(str(root), os.path.expanduser(path)))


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
    n, before = counts[key]
    now = sig(key)
    if short in LOOKS and now != before:
        n = 0                                    # edited since: this look is not a repeat, and "checked" would be false
    if n >= ALLOWED:
        return STOP
    counts[key] = (n + 1, now)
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
    if short in REDOES:                          # its own change opens no new round: check, redo, check, redo had no end
        key = _finished(counts, root, call_path(c))
        if key:
            counts[key] = (counts[key][0], sig(key))
        return
    if not _DONE.search(text):
        return
    for name in made(text):
        key = _abs(root, name)
        counts.pop(key, None)                    # last in the order: what a look without a path means
        counts[key] = (0, sig(key))
