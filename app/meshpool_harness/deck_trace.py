"""Where every figure of a finished deck comes from, looked up at the end of a turn.

The script that makes a deck holds its own figures against its files when it saves (defaults/skills/slides/deck.py). A deck that
another agent made, or that was changed by hand, never went through that. So the finished .pptx is read here, whoever made it,
with the same reader and the same rules: deck.py is loaded from the app's own folder, and there is no second matcher.

What this module decides is which files count as sources, and which of them may say that a figure has another value there:

- may accuse: a file the script named (Deck.given), one the person sent or named by its full name, a workbook made in this turn
- may accuse only when three figures of the deck stand in it under their own names: a file that merely lies in the folder
- never accuse: the person's words, web pages read in this turn, text read from pictures, the older copy of a file this turn changed
- no source at all: other decks in the folder, and notes the agent wrote itself (a figure is not right because it wrote it down twice)

look() adds "figure:differs" to the findings of a deck and leaves the count in f["figures"]. tell() is what the writer hears once of the
figures that were not found. close() keeps the record with the chat's own files, never in the person's folder, and books the
sentence under the reply (checks.traced). No model is called and nothing leaves the computer."""
from __future__ import annotations

import contextlib
import contextvars
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import types
from collections import Counter, OrderedDict
from dataclasses import dataclass, field, replace
from pathlib import Path

RULE = "figure:differs"
BOOKS = (".xlsx", ".xlsm")
NOTES = (".md", ".markdown", ".txt", ".text", ".docx", ".docm", ".pptx", ".pptm", "")      # written in this turn: the agent's own words
LYING = (*BOOKS, ".csv", ".tsv", ".docx", ".md", ".txt", ".pdf", ".html", ".htm", ".eml", ".msg", ".xls", ".ods", ".odt", ".rtf")
EXACT = (".eml", ".msg", ".odt", ".rtf")                       # read in full by docread
OTHER_BOOKS, BOOK_S = (".ods", ".xls"), 30.0                   # read as the .xlsx that LibreOffice makes of them, with their rows and columns: the seconds it gets for one
MAX_LYING, MAX_LYING_MB, MAX_ALL_MB, MAX_DIRS = 20, 20, 60, 400
LYING_S = 5.0                                                  # seconds of one look for the files that merely lie in the folder: a turn has two, as a rule
_LEFT_OUT = "was left out, because "                            # not begun or not finished, to save time: the file itself may be sound
_TOO_SLOW = _LEFT_OUT + "it takes too long to be read at the end of a turn"
MAX_SCAN = 12                                                  # pages of a scan read here: the end of a turn must end
QUALIFIES = 3                                                  # figures found by name before a file that merely lies there may accuse
_OLD_KIND = "is of a kind that can't be read here"             # deck.py's words for a file it has no reader for
_PICTURED = re.compile(r"no text|without text")                # and for a PDF that is a scan, in whole or in part
_NOT_THEIRS = re.compile(r"\[(?:The user|meshpool)\b[^\n\]]*\]?", re.I)          # what the app wrote into a message for the model

_FROM_THE_APP = ("[meshpool]", "[Earlier steps", "Image returned by", "[Session start hook]")     # messages in the person's place that they did not write
_ADDED = re.compile(r"^\[Added by the user[^\]]*\]\s*")

_LOCK = threading.Lock()
_LIB: types.ModuleType | None = None
_MEMO = threading.local()                                      # the files read in this look, so that a second pass reads none again
_DONE: OrderedDict = OrderedDict()                             # what was found for a deck and its sources as they are: a turn looks up to four times
_LAY_THERE: OrderedDict = OrderedDict()                         # (folder, turn) -> {(path, time, size): whether that file of the folder was read}
_FOUND_THEN: OrderedDict = OrderedDict()                        # (session, deck, turn) -> the record before that turn


def swallowed(exc, where):
    from meshpool_harness.core.swallowed import swallowed as _note
    _note(exc, where)


def lib() -> types.ModuleType:
    """deck.py as it ships with this app, loaded once. Compiled here, so that no cache file is written into the app's folder."""
    global _LIB
    with _LOCK:
        if _LIB is None:
            from meshpool_harness import config as C
            from meshpool_harness import pdfium_lock
            pdfium_lock.guard_every_call()                     # its reader opens PDFs by itself: every call waits for the app's one lock
            path = Path(C.APP) / "defaults" / "skills" / "slides" / "deck.py"
            mod = types.ModuleType("meshpool_slides_deck")
            mod.__file__ = str(path)
            sys.modules[mod.__name__] = mod                    # dataclasses look their module up
            try:
                exec(compile(path.read_bytes(), str(path), "exec"), mod.__dict__)  # noqa: S102 - our own file
                _keep_what_was_read(mod)
            except BaseException:
                sys.modules.pop(mod.__name__, None)
                raise
            _LIB = mod
        return _LIB


class _Halt(BaseException):
    """Stop, inside the look. No reader's "except Exception" may take it for a damaged file."""


class _TooLong(BaseException):
    """The time for the files that merely lie in the folder is over, in the middle of one. No reader's "except Exception" may take it for damage."""


def _go_on() -> None:
    halt, until = getattr(_MEMO, "halt", None), getattr(_MEMO, "until", None)
    if halt is not None and halt.is_set():
        raise _Halt()
    if until is not None and time.monotonic() > until:
        raise _TooLong()


def _unless_stopped(work, stopped):
    """work()'s result. The work has a thread of its own, so that Stop is felt at once, whatever is being read. It then ends at
    the next source or row, and nothing it found is used. It is waited for a moment: two threads in python-pptx can mix up files
    (engines/forge/apart.py), and what follows may build slides."""
    if stopped is None:
        return work()
    from meshpool_harness.agent.core import Interrupted
    if stopped():
        raise Interrupted()
    halt, box, here = threading.Event(), {}, contextvars.copy_context()

    def run():
        _MEMO.halt = halt
        try:
            box["got"] = work()
        except BaseException as e:  # noqa: BLE001 - raised again below, in the turn's own thread
            box["error"] = e
    t = threading.Thread(target=here.run, args=(run,), name="deck-trace", daemon=True)
    t.start()
    while t.is_alive():
        t.join(0.1)
        if stopped():
            halt.set()
            t.join(1.0)
            raise Interrupted()
    if "error" in box:
        raise box["error"]
    return box["got"]


def a_moment(seconds: float = 2.0):
    """stopped() for the last look of a turn that was stopped: small files are still read, a large one is not waited for. The time
    runs from the first question."""
    first = []

    def over() -> bool:
        first.append(time.monotonic()) if not first else None
        return time.monotonic() - first[0] > seconds
    return over


def _keep_what_was_read(mod) -> None:
    read = mod._facts

    def asked_first(fn):
        def then(*a, **k):
            _go_on()
            return fn(*a, **k)
        return then
    for name in ("_let_go", "_fact", "_level", "_sentence", "_pdf_lines", "_judged"):          # a row of a workbook, a figure, a line, 800 letters of a long one, a page, a figure of the deck
        if getattr(mod, name, None) is not None:
            setattr(mod, name, asked_first(getattr(mod, name)))

    def facts(source, need=None):
        _go_on()
        kept = getattr(_MEMO, "read", None)
        if kept is None:
            return read(source, need)
        key = (source.name, source.path, source.text, source.kind)
        if key not in kept:
            one = replace(source, accuse=True)
            kept[key] = _in_time(source.path, lambda: read(one, need)) or ([], _TOO_SLOW, False) if source.kind == "folder" else read(one, need)
        got, why, may = kept[key]
        return got, why, may and source.accuse
    mod._facts = facts


def _in_time(path, work):
    """work()'s result for a file that nobody named, or None when the time for such files is over. What was too slow is not tried again in this turn,
    and what was read may take longer the next time, so that a figure found once is found again."""
    there, st = getattr(_MEMO, "there", None), None
    try:
        st = os.stat(path)
    except OSError:
        there = None
    if there is None:
        return work()
    key = (str(path), st.st_mtime_ns, st.st_size)
    room = LYING_S * (1 + there.get(key, False)) - _MEMO.spent
    if there.get(key) is False or room <= 0:
        there[key] = False
        return None
    began = time.monotonic()
    _MEMO.until = began + room
    try:
        got = work()
        there[key] = True
        return got
    except _TooLong:
        there[key] = False
        return None
    finally:
        _MEMO.until = None
        _MEMO.spent += time.monotonic() - began


# ---------- the sources ----------------------------------------------------------------------------------------------------
@dataclass
class _Src:
    path: Path | None
    how: str                     # given | sent | made | folder | chat | web | ocr
    accuse: bool = False
    text: str | None = None
    name: str = ""
    old: bool = False            # the copy from before this turn changed the file
    place: str = ""              # "page 3" for one page of a scan
    read: Path | None = None     # the copy that is read in its place

    @property
    def named(self) -> bool:     # somebody chose it: when it can't be read, the person hears of it
        return self.how in ("given", "sent", "made")

    def said(self, mod):
        kind = {"chat": "chat", "web": "web", "ocr": "ocr", "made": "made", "folder": "folder"}.get(self.how, "file")
        return mod._Source(self.name, "" if self.text is not None else str(self.read or self.path), self.text, self.accuse, kind)


@dataclass
class _Found:
    """The sources of one deck."""
    files: list = field(default_factory=list)
    lying: list = field(default_factory=list)
    unread: list = field(default_factory=list)                 # [(name, reason, named)]
    claims: list = field(default_factory=list)


def _real(p) -> str:
    return os.path.normcase(os.path.realpath(str(p)))


def _mtime(p) -> float:
    try:
        return os.stat(p).st_mtime
    except OSError:
        return 0.0


def _skip_name(name: str) -> bool:
    return name.startswith(("~$", ".", "._")) or name.lower() in ("thumbs.db", "desktop.ini")


def _claims_of(mod, deck: Path, temp: str = "") -> dict:
    """What the script that made the deck left for this check: its files, sums and cells. In the private temp folder of the chat's commands
    (temp, core/tools.py _scratch), or the system's for an agent outside the app. Only when it was written for what the deck says now: a note
    from an older script, perhaps of another chat, had its own files read. Claims are looked at again, never believed."""
    now = mod._contents_of(deck)
    own = Path(mod._claims_file(deck, temp or tempfile.gettempdir()))
    # in the chat's folder also by what it says: a script may save beside the deck and move it there. The system's folder may hold ten thousands
    for f in [own, *(sorted(own.parent.glob("*.json"), key=_mtime, reverse=True)[:50] if temp else [])]:
        try:
            st = f.stat()
        except OSError:
            continue
        if hasattr(os, "getuid") and st.st_uid != os.getuid():  # somebody else's file on a shared computer
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and now and data.get("contents") == now:
            return {"given": [str(x) for x in data.get("given") or [] if isinstance(x, str)],
                    "claims": [c for c in data.get("claims") or [] if isinstance(c, dict) and isinstance(c.get("text"), str)]}
    return {}


def _lying(root: Path, beside: Path, unread: list) -> list[Path]:
    """The files in the folder that could be a source, the nearest first. Folders of programs, of meshpool and hidden ones are not entered."""
    from meshpool_harness.agent.honesty import _skip_dir
    found, seen = [], 0
    for cur, dirs, files in os.walk(root):
        seen += 1
        depth = len(Path(cur).relative_to(root).parts)
        dirs[:] = sorted(d for d in dirs if not _skip_dir(d) and d.lower() not in ("meshpool outputs", "views")) if depth < 2 and seen < MAX_DIRS else []
        found += [(Path(cur) != beside, depth, -_mtime(Path(cur) / f), Path(cur) / f) for f in files if f.lower().endswith(LYING) and not _skip_name(f)]
    out, room = [], MAX_ALL_MB * 1_000_000
    for *_, p in sorted(found):
        try:
            size = p.stat().st_size
        except OSError:
            continue
        if size > MAX_LYING_MB * 1_000_000 or size > room or len(out) >= MAX_LYING:
            unread.append((p.name, _LEFT_OUT + ("it is too large to be read at the end of a turn" if size > MAX_LYING_MB * 1_000_000 else "there are many files in the folder"), False))
            continue
        room -= size
        out.append(p)
    return out


def said_by_the_person(words: str) -> str:
    """The person's own words: without what only the model sees, and without the lines that name their files."""
    from meshpool_harness.ui.message_files import without_note
    parts = [t.split("\u200b")[0] for t in re.split(r"(?:^|\n\n)(?:Latest message|Earlier messages):[^\S\n]*\n|\f", re.sub(r"(\s{200})\s+", r"\1", str(words or "")))]          # without_note takes time by the square of a run of spaces
    return "\n\f\n".join(t for x in parts if (t := _NOT_THEIRS.sub("", without_note(x)).strip()))          # deck.py reads what a \f parts on its own


def said_in(messages, latest=()) -> str:
    """The person's messages, in full and the latest first, as said_by_the_person() reads them. latest: those of this session as they were
    typed (core's _user_said, eight at most, gone after a restart); the older ones are read from the chat, where what meshpool wrote to the
    model stands among them and is left out."""
    said = [t.strip() for t in (str(x or "").split("\u200b")[0] for x in latest or ()) if t.strip()]
    bare = lambda t: " ".join(said_by_the_person(t).split())
    older, theirs = [], []
    for m in messages or []:
        c = m.get("content") if m.get("role") == "user" else ""
        t = c if isinstance(c, str) else " ".join(str(p.get("text") or "") for p in c or [] if isinstance(p, dict) and p.get("type") == "text")
        if t.lstrip("\u200b\n ").startswith(_FROM_THE_APP):
            continue
        t = _ADDED.sub("", t).split("\u200b")[0].strip()
        if t:
            theirs.append(t)
    left = [bare(x) for x in said]
    for t in reversed(theirs):                                   # each typed message stands once in the chat: "Yes" is not "Yes, but the budget is .."
        if (b := bare(t)) in left:
            left.remove(b)
        else:
            older.insert(0, t)
    every = [*older, *said]
    return ("Latest message:\n" + every[-1] + ("\n\nEarlier messages:\n" + "\n\f\n".join(reversed(every[:-1])) if every[1:] else ""))[:400_000] if every else ""


def pages_read(messages) -> list[tuple[str, str]]:
    """[(address or question, text)] of the web pages and searches among these messages, for look(heard=...)."""
    from meshpool_harness.agent.honesty import _calls
    out = []
    for name, args, text in _calls(list(messages or [])):
        if re.search(r"fetch_url|web_fetch|web_research|web_search|search_web|browser_(?:open|read)", name) and text.strip():
            out.append((str(args.get("url") or args.get("query") or args.get("q") or "a web page")[:120], text))
    return out


def _collect(mod, root: Path, deck: Path, decks: set, since: float, sent, words: str, heard, was, temp: str) -> _Found:
    got = _claims_of(mod, deck, temp)
    out = _Found(claims=got.get("claims") or [])
    have: dict[str, _Src] = {}
    fresh = {p.name.lower() for p in _written(root, since)}

    def add(p, how: str, accuse: bool) -> None:
        p = Path(p)
        key = _real(p)
        if key in decks or key in have or _skip_name(p.name):
            return
        have[key] = _Src(p, how, accuse)

    chosen = [Path(s) for s in sent or ()]
    low = words.casefold()
    lying = _lying(root, deck.parent, out.unread)
    chosen += [p for p in lying if p.name.casefold() in low]
    for p in chosen:
        in_folder = Path(_real(root)) in Path(_real(p)).parents          # the folder may be a link: both sides as they really lie
        if in_folder and _mtime(p) >= since - 1 and p.suffix.lower() in BOOKS:
            add(p, "made", True)
            continue
        older = p.name.lower() in fresh and not in_folder or p.suffix.lower() in (".pptx", ".pptm") and _became(deck, p)
        add(p, "sent", not older)
        if _real(p) in have:
            have[_real(p)].old = bool(older)
    cells = [c["file"] for c in out.claims if isinstance(c.get("file"), str) and c["file"]]
    for p in map(Path, dict.fromkeys([*(got.get("given") or []), *cells])):
        new = _mtime(p) >= since - 1
        if new and p.suffix.lower() in NOTES and _real(p) not in have:
            out.unread.append((p.name, "was written in this turn, so it proves nothing by itself", False))
            continue
        add(p, "made" if new and p.suffix.lower() in BOOKS else "given", not new or p.suffix.lower() in BOOKS)
    for p in _written(root, since):
        if p.suffix.lower() in BOOKS:
            add(p, "made", True)
    out.files = list(have.values())
    for p in lying:
        if _real(p) in have or _real(p) in decks or _mtime(p) >= since - 1 or p.stem.casefold() == deck.stem.casefold():
            continue                                           # what this turn wrote, and the deck's own PDF or notes, are no source of it
        if p.suffix.lower() not in BOOKS and _ours(was, p):
            continue
        out.lying.append(_Src(p, "folder", True))
    text = said_by_the_person(words)
    if text:
        out.files.append(_Src(None, "chat", False, text, "the chat"))
    for name, page in heard or ():
        out.files.append(_Src(None, "web", False, str(page)[:400_000], str(name)))
    _names([*out.files, *out.lying])
    return out


def _written(root: Path, since: float) -> list[Path]:
    from meshpool_harness.agent.goal import office_files
    return [root / r for r in office_files(root, since, 40)]


def _ours(was, p: Path) -> bool:
    """This chat made the file in an earlier turn: it was not there before."""
    try:
        return was is not None and was(p) == b""
    except Exception:  # noqa: BLE001 - not known: a file of the folder like the others
        return False


def _became(deck: Path, theirs: Path) -> bool:
    """The deck was made from this one of the person's: what stood in it is what was to be changed."""
    try:
        from engines.forge.own_layout import base_of
        return theirs.name.lower() == deck.name.lower() or base_of(deck, [theirs]) == theirs
    except Exception as e:  # noqa: BLE001 - not known: it does not accuse
        swallowed(e, "deck_trace.became")
        return True


def _names(srcs: list) -> None:
    """A name for each source that no other has: the finding names the file, so two files may not share one."""
    used: set = set()
    for s in srcs:
        base = s.name or (s.path.name if s.path else s.how)
        tries = [base, *([f"{s.path.parent.name}/{base}"] if s.path else []), *(f"{base} ({n})" for n in range(2, 99))]
        s.name = next(x for x in tries if x not in used)
        used.add(s.name)


# ---------- files deck.py has no reader for, and pictures ---------------------------------------------------------------------
def _read_elsewhere(src: _Src, why: str) -> tuple[list, str]:
    """([sources made of its text], why it can't be read) through the app's own reader (docread, ocr). Pictures are read on this
    computer only: the reading the model gave a scan in this chat is taken from the cache, a new one is never asked for."""
    from meshpool_harness import docread as DR
    p, ext = src.path, src.path.suffix.lower()
    if ext == ".pdf" or ext in DR.IMAGE_EXT:
        return _read_picture(p, ext, src)
    if ext in OTHER_BOOKS:
        return _read_book(src)
    if not DR.is_document(p) or DR.MORE.__name__ and ext in getattr(DR.MORE, "ARCHIVE", ()):
        return [], why
    text = DR.extract(p, ocr="never")
    if isinstance(text, DR.Unread) or text.startswith(DR._NOT_CACHED) or not text.strip():
        return [], "can't be read"
    return [_Src(p, src.how, src.accuse and ext in EXACT, text, src.name, src.old)], ""


def _read_book(src: _Src) -> tuple[list, str]:
    """An .ods or an old .xls. Its text alone has no rows or no end: a figure could be credited to the cell of another, or be missed."""
    from meshpool_harness import odd_sheets
    until = getattr(_MEMO, "until", None)
    what = odd_sheets.kind(src.path)
    if what:                                                   # an .xls that is a web page, text or XML
        return [_Src(src.path, src.how, False, odd_sheets.read(src.path, what, 1_000_000), src.name, src.old)], ""
    try:
        made = _MEMO.copies.enter_context(odd_sheets.through_libreoffice(src.path, BOOK_S if until is None else max(1.0, until - time.monotonic())))
    except (ValueError, OSError, subprocess.SubprocessError) as e:
        swallowed(e, "deck_trace.read_book")
        _go_on()
        return [], "can't be read as a table"
    return [replace(src, accuse=False, read=Path(made))], ""


def _read_picture(p: Path, ext: str, src: _Src) -> tuple[list, str]:
    from meshpool_harness import docread as DR
    from meshpool_harness import ocr
    kept = DR._cache_get(DR._cache_key(p, DR.MAX, None, None, "auto", "auto"))
    pages: list = []
    if kept:
        parts = re.split(r"(?m)^## Page (\d+)[^\n]*$", kept)
        pages = [(int(n), t) for n, t in zip(parts[1::2], parts[2::2])] or [(0, _no_head(kept))]
    elif not ocr.available():
        return [], "is a picture, and pictures can't be read on this computer" if ext != ".pdf" else "is a scan, and scans can't be read on this computer"
    elif ext != ".pdf":
        pages = [(0, _no_head(ocr.describe(p, p.name)))]
    else:
        from meshpool_harness import pdfium_lock as PL
        n = PL.page_count(p)
        if n > MAX_SCAN:
            return [], f"{_LEFT_OUT}a scan of {n} pages takes too long to be read at the end of a turn"
        pages = [(i + 1, _no_head(ocr.describe(img, f"page {i + 1}"))) for i, img in ocr.pdf_page_images(p, list(range(n)))]
    out = [_Src(p, "ocr", False, t, f"{src.name}, page {n}" if n else f"{src.name}, the picture", place=f"page {n}" if n else "the picture")
           for n, t in pages if re.search(r"\d", t)]
    return out, "" if out else "holds no text that can be read"


def _no_head(text: str) -> str:
    """Without the reader's own first lines ("Image, 1200x800 px", "Text in page 3 (OCR, ...)")."""
    return re.sub(r"(?m)^(?:# |Image, \d|Text in |\[No text|\[OCR of |\d+ pages?\b)[^\n]*$", "", text)


# ---------- the trace of one deck ------------------------------------------------------------------------------------------
def _by_name(mod, x) -> bool:
    return x.state == "traced" and x.fact is not None and bool(x.item.words & x.fact.words)


def _run(mod, prs, srcs: list, claims: list):
    """One trace. A file that merely lies in the folder accuses only when the deck is seen to come from it."""
    tr = mod._trace(prs, [s.said(mod) for s in srcs], claims)
    known = Counter(x.fact.file for x in tr.found if _by_name(mod, x))
    strangers = {s.name for s in srcs if s.how == "folder" and s.accuse and known[s.name] < QUALIFIES}
    if any(x.fact is not None and x.fact.file in strangers for x in tr.differs):
        for s in srcs:
            s.accuse = s.accuse and s.name not in strangers
        tr = mod._trace(prs, [s.said(mod) for s in srcs], claims)
    return tr


def _trace_deck(mod, prs, got: _Found):
    """(the trace, the sources it used, [(name, why, named)] not read). First the files somebody chose. Only when a figure is not
    found in them, or stands there with another value, the rest of the folder, other kinds of files and pictures are read too."""
    _MEMO.read, _MEMO.copies = {}, contextlib.ExitStack()
    try:
        srcs = got.files
        tr = _run(mod, prs, srcs, got.claims)
        unread = [*got.unread]
        if tr.total > len(tr.traced):
            srcs = [*srcs, *sorted(got.lying, key=_is_large)]     # the small ones first: a large one may take all the time there is
            if got.lying:
                tr = _run(mod, prs, srcs, got.claims)
            more, gone = [], set()
            for name, why in tr.unread:
                s = next((s for s in srcs if s.name == name), None)
                if s is None or s.path is None or not (why == _OLD_KIND or _PICTURED.search(why)) or s.how == "folder" and why != _OLD_KIND:
                    continue
                _go_on()
                try:
                    made, why_not = (_in_time(s.path, lambda s=s, why=why: _read_elsewhere(s, why)) or ([], _TOO_SLOW)) if s.how == "folder" else _read_elsewhere(s, why)
                except Exception as e:  # noqa: BLE001 - it stays among the files that could not be read
                    _stop(e)
                    swallowed(e, "deck_trace.read_elsewhere")
                    continue
                more += made
                gone |= {name} if made else set()
                unread += [(name, why_not, s.named)] if why_not else []
                gone |= {name} if why_not else set()
            if more:
                whole = {s.name for s in more}                 # its text took the place of the file itself
                srcs = [*(s for s in srcs if s.name not in whole), *more]
                tr = _run(mod, prs, srcs, got.claims)
            tr.unread = [u for u in tr.unread if u[0] not in gone]
        by = {s.name: s for s in srcs}
        unread += [(n, why, bool(by.get(n) and by[n].named)) for n, why in tr.unread]
        return tr, srcs, unread
    finally:
        _MEMO.read = None
        _MEMO.copies.close()


def _is_large(s: _Src) -> bool:
    try:
        return s.path.stat().st_size > 1_000_000
    except OSError:
        return False


def _stop(e: BaseException) -> None:
    """Stop, pressed by the person, goes through everything here."""
    from meshpool_harness.agent.core import Interrupted
    if isinstance(e, Interrupted):
        raise e


def _key(item) -> tuple:
    return item.label, item.shown, item.period


@dataclass
class _Before:
    """The deck as this turn found it. Two ways to tell what is this turn's work: in the person's own deck figure by figure, in a deck
    of this chat slide by slide."""
    figures: Counter = field(default_factory=Counter)
    slides: Counter = field(default_factory=Counter)
    known: bool = False
    chats: bool = False                                        # this chat made the deck
    told: Counter = field(default_factory=Counter)             # what an earlier turn's record has as not traced
    earlier: dict = field(default_factory=dict)                # and what it found in the chat or on a page that may be out of reach now

    def stood(self, item, slide: str) -> bool:
        if self.chats and self.slides:
            return self.slides[slide] > 0
        k = _key(item)
        self.figures[k] -= (had := self.figures[k] > 0)
        return had


def _pages(mod, prs, items) -> dict[int, str]:
    """{slide: a mark of what a reader sees on it}, the same wherever the slide stands: its words and its figures, not its number."""
    by: dict = {}
    for x in items:
        by.setdefault(x.slide, []).append((x.where, *_key(x)))
    out = {}
    for n, slide in enumerate(prs.slides, 1):
        words = [t for sh in mod._slide_shapes(slide.shapes) for t in _texts(sh) if not t.strip().isdigit()]
        out[n] = hashlib.sha256(repr((words, sorted(by.get(n, [])))).encode("utf-8", "replace")).hexdigest()[:20]
    return out


def _texts(shape) -> list[str]:
    el = getattr(shape[0] if isinstance(shape, tuple) else shape, "_element", None)
    return [] if el is None else [t.text or "" for t in el.iter("{http://schemas.openxmlformats.org/drawingml/2006/main}t")]


def _asked(fn, deck: Path) -> bytes | None:
    try:
        return fn(deck) if fn is not None else None
    except Exception as e:  # noqa: BLE001 - not known
        _stop(e)
        return None


def _before(mod, deck: Path, turn, was, there: bool, record: dict) -> _Before:
    """What the deck held when this turn began: the copy Undo keeps, else what the record of the turn before says, else the copy from
    before this chat. Nothing of the three for a file that was there: every figure may be the person's, and none is sent back."""
    from pptx import Presentation
    first, began = _asked(was, deck), _asked(turn, deck)
    out = _Before(chats=first == b"" or first is None and bool(record.get("ours")))
    rows = [x for x in record.get("figures") or [] if isinstance(x, dict)]
    key = lambda x: (x.get("figure"), x.get("shown"), x.get("period"))  # noqa: E731
    out.told = Counter(key(x) for x in rows if x.get("state") == "untraced")
    out.earlier = {key(x): x for x in rows if x.get("state") == "traced" and x.get("kind") in ("chat", "web")}
    if began is None and not record:
        began = first
    if began:
        import io
        try:
            prs = Presentation(io.BytesIO(began))
            items = mod._slide_items(prs)
            out.figures, out.slides, out.known = Counter(map(_key, items)), Counter(_pages(mod, prs, items).values()), True
            return out
        except Exception as e:  # noqa: BLE001 - what was there does not open: the record may still say
            swallowed(e, "deck_trace.before")
    if began == b"":
        out.known = True
    elif record:
        out.figures, out.slides, out.known = Counter(map(key, rows)), Counter(record.get("pages") or []), True
    elif there:
        out.known = False
    else:
        out.known = True
    return out


def turn_began(cp):
    """was(path) for this turn alone: what a file held when the turn began, from the chat's checkpoints. Checkpoints.was says what it
    held before the chat first wrote it, which in a second turn is not the same. b"": it was not there. None: not known."""
    from meshpool_harness.checkpoints import _rel_in_root, _sha, _val

    def held(path) -> bytes | None:
        rel, t = _rel_in_root(cp.root, path), cp._open_turn()
        if not rel or t is None:
            return None
        pre = cp._begin_manifest(t) if t.get("mode") == "scan" else t.get("pre")
        if not isinstance(pre, dict) or t.get("mode") != "scan" and rel not in pre:
            return None
        v = _val(pre, rel) if t.get("mode") == "scan" else pre[rel]
        return b"" if v is None else cp._get(_sha(v)) if _sha(v) else None
    return held


def _outside(session_dir, root: Path):
    """(was, turn) for the turn of an outside agent, which hands neither to the gate: the app keeps its checkpoints beside its record."""
    try:
        store = Path(session_dir or "") / "checkpoints"
        if not session_dir or not (store / "turns.json").is_file():
            return None, None
        from meshpool_harness.checkpoints import Checkpoints
        cp = Checkpoints(str(root), store)
        turn = turn_began(cp)

        def was(path):
            cp._begin = cp._begin if cp._begin is not None else cp._begin_manifest(cp._open_turn() or {"n": None})
            return cp.was(path)
        return was, turn
    except Exception as e:  # noqa: BLE001 - not known
        swallowed(e, "deck_trace.outside")
        return None, None


def _figures(mod, deck: Path, rel: str, got: _Found, since: float, before: _Before) -> dict:
    from pptx import Presentation
    prs = Presentation(str(deck))
    tr, srcs, unread = _trace_deck(mod, prs, got)
    by = {s.name: s for s in srcs}
    pages = _pages(mod, prs, [x.item for x in tr.found])
    told_before = before.told
    from meshpool_harness.filereply import differs_said
    rows, differs, tell, lines, differ = [], [], [], [], {}
    chat = " ".join(s.text or "" for s in srcs if s.how == "chat")
    for x in tr.found:
        k = _key(x.item)
        stood = before.stood(x.item, pages.get(x.item.slide, ""))
        said_then = before.earlier.get(k) if x.state == "untraced" else None
        if said_then:                                          # the person's word or a page of an earlier turn, no longer at hand
            x.state, x.why = "traced", ""
        f, s = x.fact, by.get(x.fact.file) if x.fact else None
        others = [o for o in x.others if o.file in by and not by[o.file].old]
        for o in others:
            if s is not None and (s.named or s.how == "chat") and by[o.file].named:
                differ.setdefault((s.name, o.file), []).append(x.item.slide)
        if others and f is None and x.state == "traced":        # a stated sum or an assumption over a source that has the figure: worth a word, no fault
            lines.append(f"Slide {x.item.slide}: {mod._differ_said(replace(x, others=others))}"[:300])
            for o in others:
                differ.setdefault(("", o.file), []).append(x.item.slide)
        two = {"slide": x.item.slide, "shown": x.item.shown, "name": _short(mod._called(x.item)), "file": Path(s.path.name if s and s.path else f.file).name if f and x.by == "source" else "",
               "has": mod._worth_said(f) if f and x.by == "source" else x.should, "place": _place(s, f)} if x.state == "differs" else {}
        rows.append({"slide": x.item.slide, "where": x.item.where, "figure": x.item.label, "shown": x.item.shown, "value": float(f"{x.item.value:.12g}"),
                     "unit": x.item.unit or x.item.cur, "period": x.item.period, "state": x.state, "by": x.by, "source": (s.path.name if s and s.path else f.file) if f else "",
                     "path": str(s.path) if s and s.path else "", "place": _place(s, f), "quote": f.quote if f else "", "why": differs_said([two]) if two else x.why or x.should,
                     "others": [f"{o.file}: {o.quote} ({o.place})" for o in others][:4], "kind": s.how if s else "", "found": x.unnamed})
        if two:
            rows[-1]["two"] = two
        if said_then:
            rows[-1].update({n: said_then.get(n, "") for n in ("by", "source", "path", "place", "quote", "kind")})
        if x.state == "traced" and f is not None and f.place.endswith(mod._HIDDEN):
            lines.append(f"Slide {x.item.slide}: the figure {x.item.shown} ({_short(x.item.label or x.item.where)}) is from {rows[-1]['source']}, {f.place}")
        if x.state == "differs":
            line = differs_said([two])
            line = line[0].upper() + line[1:]
            newly = s is not None and s.path is not None and (s.how == "made" or _mtime(s.path) >= since - 1)
            if (stood or not before.known) and not newly:                # it stood there when this turn began, and its source is as it was
                lines.append(f"{line} This figure was there before this turn.")
            else:
                lines.append(line)
                differs.append({"message": f"Slide {x.item.slide} {mod._wrong_said(x)}"[:600], "differs": two})
        elif x.state == "untraced":
            near = (getattr(x, "like", ()) or x.should or getattr(x, "doubt", None) or getattr(x, "remark", False)) and x.why or ""          # its digits or its name do stand in a source, or its rows add up to something else: say it, not that it is in none
            lines.append(f"Slide {x.item.slide}: the figure {x.item.shown} ({_short(x.item.label or x.item.where)}) was not found in a source" + (f" under this name: {near}" if near else ""))
            known_one = told_before[k] > 0
            told_before[k] -= known_one
            if before.known and not (stood or known_one):
                tell.append({"slide": x.item.slide, "shown": x.item.shown, "label": _short(x.item.label or x.item.where), "told": _stands_in(x.item.shown, chat), "near": near[:240], "stands": getattr(x, "stands", False)})
    used = {x.fact.file for x in tr.found if x.fact}
    quiet = {n for n, _, _ in unread}
    usable = [s for s in srcs if s.name not in quiet or s.name in used]
    some = {s.path.name for s in srcs if s.path and s.name in used} | {n for n, why, _ in unread if why.startswith("has a cell of more than")}          # all but that cell was read
    all_found = len(tr.traced) == tr.total
    unread = list(dict.fromkeys(unread))
    say = [n for n, _, named in unread if named or not all_found and not any(s.named for s in usable)]
    say = [n for n in say if "proves nothing" not in next(w for m, w, _ in unread if m == n)]
    left_out = [n for n in say if n not in some and any(m == n and w.startswith(_LEFT_OUT) for m, w, _ in unread)]
    has_facts = bool(tr.traced or tr.differs) or any(s.how != "chat" for s in usable)
    return {"total": tr.total, "traced": len(tr.traced), "found": len(tr.unnamed), "differs": len(tr.differs), "untraced": len(tr.untraced), "passed": tr.passed, "slides": list(tr.slides),
            "open_slides": sorted({x.item.slide for x in tr.untraced}), "source": has_facts, "unread": [n for n in say if n not in some and n not in left_out],
            "left_out": left_out, "partly": [n for n in say if n in some], "why_unread": [[n, w] for n, w, _ in unread], "differ": [[sorted(set(v)), a, b] for (a, b), v in differ.items()],
            "pages": [pages[n] for n in sorted(pages)], "ours": before.chats, "rows": rows, "fails": differs, "tell": tell, "lines": lines, "rel": rel,
            "sources": [{"name": s.name, "path": str(s.path or ""), "kind": s.how, "may_accuse": s.accuse} for s in srcs]}


def _stands_in(shown: str, text: str) -> bool:
    """Whether the number of a figure is in the person's message, with or without its commas."""
    flat = lambda t: re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)
    n = re.search(r"\d[\d.,]*", flat(shown))
    return bool(n and re.search(rf"(?<![\d.,]){re.escape(n[0].rstrip('.,'))}(?![\d]|[.,]\d)", flat(text)))


def _place(s: _Src | None, f) -> str:
    if f is None:
        return ""
    if s is not None and s.how == "ocr":
        return f"{s.place}, read from the picture"
    return f.place.removeprefix("the chat, ")


def _short(text: str, n: int = 70) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "..."


# ---------- what the end of a turn calls -----------------------------------------------------------------------------------
def look(report: dict, root, since: float, sent=(), words: str = "", heard=(), scope: str = "", was=None, there=(), kept=None, temp: str = "",
         turn=None, stopped=None) -> None:
    """Traces every deck of the report. Adds a "figure:differs" finding for each figure that has another value in its source, and the count in
    f["figures"]. Never raises, but Stop goes through.

    sent: the files the person sent. words: their messages. heard: pages_read(). was(path): what a file held before this
    chat wrote it, turn(path): before this turn (turn_began). there: the files that were in the folder before the turn. kept: the session
    folder, for the record of an earlier turn. temp: the temp folder the chat's commands ran with, when it is known. stopped(): whether
    the person pressed Stop: core.Interrupted, and the report is as it was, so that no figure passes for right. False: no look."""
    decks = [f for f in (report or {}).get("files") or [] if str(f.get("file") or "").lower().endswith((".pptx", ".pptm"))]
    if not decks or stopped is False:
        return
    found = _unless_stopped(lambda: _look(decks, Path(root), float(since or 0), sent, str(words or ""), heard, scope, was, there, kept, temp, turn), stopped)
    for f, res in zip(decks, found):
        f["figures"] = res
        f.setdefault("fails", []).extend({"rule": RULE, **x, "scope": "content", "n": 1} for x in res.get("fails") or [])


def _look(decks: list, root: Path, since: float, sent, words: str, heard, scope: str, was, there, kept, temp: str, turn) -> list[dict]:
    try:
        mod, root = lib(), root.resolve()
        if not words and scope:
            from meshpool_harness.office_finish import _words
            words = _words(scope, "")
        if not sent and words:                                 # an outside agent's turn: the files its messages name
            from engines.forge.own_layout import named_in
            sent = [p for p in named_in(words) if p.is_file()]
        ours = {_real(root / f["file"]) for f in decks}
        if was is None and turn is None:
            was, turn = _outside(kept, root)
    except Exception as e:  # noqa: BLE001 - said under the reply as not checked
        _stop(e)
        swallowed(e, "deck_trace.look")
        return [{"error": type(e).__name__} for _ in decks]
    before, out = {str(x).replace("\\", "/") for x in there or ()}, []
    with _LOCK:
        _MEMO.there, _MEMO.spent = _LAY_THERE.setdefault((str(root), since), {}), 0.0
        while len(_LAY_THERE) > 8:
            _LAY_THERE.popitem(last=False)
    for f in decks:
        deck = root / f["file"]
        _go_on()
        try:
            got = _collect(mod, root, deck, ours, since, sent, words, heard, was, temp)
            record = _before_this_turn(kept, f["file"], since)
            then = _before(mod, deck, turn, was, str(f["file"]).replace("\\", "/") in before, record)
            sign = _signature(deck, got, then)
            with _LOCK:
                res = _DONE.get(sign)
            if res is None:
                res = _figures(mod, deck, f["file"], got, since, then)
                res["sha"] = _sha256(deck)
                if not res["unread"]:                          # what could not be read may be readable at the next look
                    with _LOCK:
                        _DONE[sign] = res
                        while len(_DONE) > 8:
                            _DONE.popitem(last=False)
            out.append(dict(res))
        except Exception as e:  # noqa: BLE001 - said under the reply as not checked
            _stop(e)
            swallowed(e, "deck_trace.look")
            out.append({"error": type(e).__name__})
    return out


def traced_figures(deck) -> list[str]:
    """The figures of a deck that this turn's trace found, as they stand on its slides, or [] when it was not looked at. The older check of
    a turn's figures (agent/honesty.py) takes them for told: it asked about a first half that the person had given in the chat."""
    try:
        sha = _sha256(Path(deck))
    except OSError:
        return []
    with _LOCK:
        res = next((r for r in reversed(_DONE.values()) if r.get("sha") == sha), None)
    rows = (res or {}).get("rows") or []
    open_ones = {r["shown"] for r in rows if r["state"] != "traced"}
    return list(dict.fromkeys(r["shown"] for r in rows if r["state"] == "traced" and r["shown"] not in open_ones))


def _sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _signature(deck: Path, got: _Found, then: _Before) -> str:
    """The deck and its sources as they are now: the same again, and nothing has to be read twice."""
    h = hashlib.sha256(deck.read_bytes())
    for s in [*got.files, *got.lying]:
        try:
            st = s.path.stat() if s.path else None
        except OSError:
            st = None
        h.update(repr((s.name, str(s.path), s.how, s.accuse, s.old, s.text, st and (st.st_mtime_ns, st.st_size))).encode("utf-8", "replace"))
    h.update(repr((str(deck), got.claims, got.unread, then.known, then.chats, then.earlier,
                   *(sorted(c.items(), key=repr) for c in (then.figures, then.slides, then.told)))).encode("utf-8", "replace"))
    return h.hexdigest()


def recheck(report: dict | None, root, look_again, session_dir) -> bool:
    """A deck that was written again after its count was booked (the look at its pages asked for a change) is counted again, so that the
    line never speaks of figures nobody looked at. look_again(report): look() with what the turn knows. True when there was one."""
    from meshpool_harness import checks as CK
    files = []
    for f in (report or {}).get("files") or []:
        g = f.get("figures") or {}
        try:
            if g.get("sha") and _sha256(Path(root) / f["file"]) != g["sha"]:
                files.append(f)
        except OSError:                                        # gone or open elsewhere: what was said was said of the file as it was
            continue
    for f in files:
        f.pop("figures")
        f["fails"] = [x for x in f["fails"] if x["rule"] != RULE]
    if files:
        try:
            look_again({"files": files})
        finally:
            for f in files:
                if not f.get("figures"):                       # Stop: the count that stands is of another version of the file
                    CK.not_checked("figures_traced", "where the figures come from", "", Path(f["file"]).name)
        close({"files": files}, session_dir)
    return bool(files)


def tell(report: dict) -> str:
    """What the writer is told, once, of the figures that were not found ("" for none). What stood in the deck before this turn, what an
    earlier turn was told, and what the slides engine drew are left out. Of the files that merely lie in the folder, and that nobody spoke
    of, only those are named whose figure is quoted here: nobody chose to show the others."""
    lines, more, unread, names, theirs, stand, chat, more_there = [], 0, [], [], [], [], False, 0
    lay, shut = set(), set()
    for f in (report or {}).get("files") or []:
        g = f.get("figures") or {}
        if f.get("engine_built") or not g.get("tell"):
            continue
        said = [x for x in g["tell"] if x.get("told")]
        there = [x for x in g["tell"] if x.get("stands") and not x.get("told")]
        rest = [x for x in g["tell"] if not x.get("told") and not x.get("stands")]
        stand += [f"- {f['file']}, slide {x['slide']}: {x['shown']} ({x['label']}): {x['near']}" for x in there[:12]]
        more_there += max(0, len(there) - 12)
        lines += [f"- {f['file']}, slide {x['slide']}: {x['shown']} ({x['label']})" + (f": {x['near']}" if x.get("near") else "") for x in rest[:12]]
        theirs += [f"- {f['file']}, slide {x['slide']}: {x['shown']} ({x['label']})" for x in said[:12]]
        more += max(0, len(rest) - 12)
        chat = chat or any(s["kind"] == "chat" for s in g["sources"])
        away = [n for n, _ in g["why_unread"] if n not in g["partly"]]
        kinds = {s["name"]: s["kind"] for s in g["sources"]}
        lies = {n for n, k in kinds.items() if k == "folder"} | {n for n, w in g["why_unread"] if n not in kinds and w.startswith(_LEFT_OUT)}
        unread += [f"{n} {w}." for n, w in g["why_unread"] if n not in lies and f"{n} {w}." not in unread]
        names += [s["name"] for s in g["sources"] if s["kind"] not in ("chat", "folder") and s["name"] not in names and s["name"] not in away]
        lay |= lies - set(away)
        shut |= lies & set(away)
    own = ["The numbers of these figures are in the person's message, so keep them. Only check that each stands beside the right name and unit, and name the person as the source:",
           *theirs] if theirs else []
    if stand:
        own += ["The numbers of these figures stand in a source, but under other words or beside another value. Check that each is the figure you mean, and name that source on the slide:",
                *stand, *([f"- and {more_there} more"] if more_there else [])]
    if not lines:
        return "\n".join(own)
    names += sorted(n for n in lay if any(n in x for x in (*lines, *stand)))
    rest, count = len(lay - set(names)), lambda n: f"{n} other file{'s' * (n > 1)} in the folder"
    looked = [*names[:6], *(["others"] if len(names) > 6 else []), *([count(rest)] if rest else []), *(["the person's message"] if chat else [])]
    where = f"were not found under the name they have on the slide ({'looked at: ' + ', '.join(looked)})" if looked else "have no source: no file could be looked at" if shut or unread else "have no source: no file was given for them"
    if shut:
        unread.insert(0, f"{count(len(shut))} {'were' if len(shut) > 1 else 'was'} not read.")
    return "\n".join([f"These figures on the slides {where}, and no sum or assumption is stated for them:", *lines, *([f"- and {more} more"] if more else []), *unread[:5],
                      "Look each one up. If you mistyped it, change it. If you worked it out, write how on the slide or in the source line. If it is an assumption or an "
                      "estimate, say so there. If it comes from somewhere else, name that. If you know none of this, ask the person where it comes from, or say on the slide that it is an assumption. Never make up a source.", *own])


# ---------- the record and the line ----------------------------------------------------------------------------------------
_HEAD = {"en": ["Slide", "Figure", "On the slide", "Value", "State", "Source file", "Place", "Quoted words", "Note"],
         "ar": ["الشريحة", "الرقم", "كما يظهر", "القيمة", "الحالة", "ملف المصدر", "الموضع", "نص المصدر", "ملاحظة"]}
_STATE = {"en": {"traced": "traced", "differs": "another value elsewhere", "untraced": "not traced", "found": "found, its name is in another language"},
          "ar": {"traced": "له مصدر", "differs": "له قيمة أخرى في موضع آخر", "untraced": "دون مصدر", "found": "موجود، واسمه بلغة أخرى"}}


def record_name(rel: str) -> str:
    """The name of a deck's record, without its ending. A deck in a folder below has that folder in it: two may share a name."""
    from meshpool_harness.fsio import cut_name
    p = Path(str(rel).replace("\\", "/"))
    return cut_name(" - ".join([*p.parts[:-1], p.stem]), 180)


def _record_of(session_dir, rel: str) -> dict:
    """What an earlier turn of this chat wrote down of the deck, {} for nothing."""
    try:
        data = json.loads((Path(session_dir) / "figures" / f"{record_name(rel)}.json").read_text(encoding="utf-8")) if session_dir else {}
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) and isinstance(data.get("figures"), list) else {}


def _before_this_turn(session_dir, rel: str, since: float) -> dict:
    """The record as the turn that began at `since` found it. The turn writes its own over it, and may look again after that."""
    key = (str(session_dir), rel, since)
    with _LOCK:
        if key not in _FOUND_THEN:
            _FOUND_THEN[key] = _record_of(session_dir, rel)
            while len(_FOUND_THEN) > 32:
                _FOUND_THEN.popitem(last=False)
        return _FOUND_THEN[key]


def _write_record(folder: Path, rel: str, deck: str, g: dict) -> None:
    import io

    import openpyxl
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    from openpyxl.styles import Alignment, Font

    from meshpool_harness import fsio
    from meshpool_harness.filereply import differs_said, language
    folder.mkdir(parents=True, exist_ok=True)
    data = {"deck": deck, "at": time.strftime("%Y-%m-%d %H:%M:%S"), **{k: g[k] for k in ("total", "traced", "found", "differs", "untraced", "slides", "sha", "ours", "pages")},
            "sources": g["sources"], "not_read": [{"file": n, "why": w} for n, w in g["why_unread"]]}
    # one figure to a line: whoever looks up "14.7" gets the whole of it with that line
    rows = ",\n".join(json.dumps(r, ensure_ascii=False) for r in g["rows"])
    fsio.atomic_write_text(folder / f"{record_name(rel)}.json", json.dumps(data, ensure_ascii=False, indent=1)[:-2] + f',\n "figures": [\n{rows}\n]}}\n')
    lang = language(" ".join(r["figure"] for r in g["rows"]))
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Figures" if lang == "en" else "الأرقام"
    ws.sheet_view.rightToLeft = lang == "ar"
    rows = [[r["slide"], r["figure"], r["shown"], r["value"], _STATE[lang]["found" if r.get("found") else r["state"]], r["source"], r["place"], r["quote"], "; ".join(x for x in (differs_said([r["two"]], lang) if r.get("two") else r["why"], *r["others"]) if x)] for r in g["rows"]]
    for i, row in enumerate([_HEAD[lang], *rows], 1):
        for j, v in enumerate(row, 1):
            c = ws.cell(i, j)
            if isinstance(v, str):
                c.value = ILLEGAL_CHARACTERS_RE.sub("", v)[:32_000]
                c.data_type = "s"                              # "=SUM(..." quoted from a file is words here, never a formula
            else:
                c.value = v
            c.alignment = Alignment(vertical="top", wrap_text=j in (2, 8, 9))
            c.font = Font(bold=i == 1)
    for j, w in enumerate((8, 34, 14, 14, 20, 26, 20, 50, 40)):
        ws.column_dimensions["ABCDEFGHI"[j]].width = w
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    fsio.atomic_write_bytes(folder / f"{record_name(rel)}.xlsx", buf.getvalue())


def record_path(session_dir, deck, root=None) -> Path | None:
    """The record of a deck, when an earlier turn of this chat left one."""
    p = Path(str(deck))
    try:
        rel = str(p.resolve().relative_to(Path(root).resolve())) if root and p.is_absolute() else str(p)
        f = Path(session_dir) / "figures" / f"{record_name(rel)}.json"
        return f if f.is_file() else None
    except (OSError, ValueError, TypeError):
        return None


def close(report: dict, session_dir) -> None:
    """The record of each deck in <session_dir>/figures, and the sentence under the reply. Never raises, but Stop goes through."""
    from meshpool_harness import checks as CK
    files = [f for f in (report or {}).get("files") or [] if f.get("figures")]
    same = Counter(Path(f["file"]).name for f in files)
    for f in files:
        g, name = f["figures"], Path(f["file"]).name
        name = name if same[name] == 1 else str(f["file"])
        if g.get("error"):
            CK.not_checked("figures_traced", "where the figures come from", "", name)
            continue
        if session_dir:
            try:
                _write_record(Path(session_dir) / "figures", f["file"], str(f["file"]), g)
            except Exception as e:  # noqa: BLE001 - the count stands without the record
                _stop(e)
                swallowed(e, "deck_trace.record")
        if g["total"]:
            CK.traced(name, g["total"], g["traced"], g["slides"] if g["source"] else [], g["open_slides"], g["source"], g["unread"], g["partly"], g["differ"], g["lines"], g.get("passed", False), g.get("left_out", ()), g.get("found", 0))
