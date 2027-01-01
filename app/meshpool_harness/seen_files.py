"""What each file said when a chat last read or wrote it with a tool, so that a later step can tell it is another one now.

A colleague put a row into the shared budget between the model's read and its edit: B5:D5 was Rent when it was read and Van
when it was written, and the tool said "Changed". What is compared is what the file says, not its bytes: a workbook whose
results were filled in, or a file that was only saved again, is the same one. Kept in the chat's own folder (seen.json, gone
with the chat), so a restarted server and the app know it too; for a chat without a folder in memory."""
from __future__ import annotations

import functools
import hashlib
import os
import re
import threading
import time
import zipfile
from pathlib import Path

from meshpool_harness import fsio

MAX_FILES = 200
_MEM: dict = {}                        # chat -> {path: note}, for a chat without a folder
_LOCK = threading.Lock()
_WORDS = re.compile(rb"<w:t(?:\s[^>]*)?>[^<]*|</w:(?:p|tc|tr|tbl)>")
_SLIDE = re.compile(rb"<a:t>[^<]*|</a:(?:p|tc|tr)>|<p:cNvPr\b[^>]*?\bname=\"[^\"]*\"")
_RESULT = re.compile(r"(<f\b.*?(?:/>|</f>))|<v>([^<]*)</v>", re.S)       # a formula counts, its stored result does not


def _workbook(z: zipfile.ZipFile):
    from meshpool_harness import xl_values as XV
    shared = XV._shared_strings(z)
    for name, part in XV._sheet_parts(z).items():
        yield f"#{name}"
        for attrs, inner in XV._CELL.findall(z.read(part).decode("utf-8", "replace")):
            held = _RESULT.search(inner)
            text = XV._cell_text(attrs, inner, shared) or (held and (held.group(1) or held.group(2)))
            if text:                                                     # a cell that only has a look says nothing
                yield f"{XV._REF.search(attrs).group(1)}={text}"


def _slides(z: zipfile.ZipFile):
    rels = dict(re.findall(rb'<Relationship\b(?=[^>]*\bId="([^"]*)")(?=[^>]*\bTarget="([^"]*)")', z.read("ppt/_rels/presentation.xml.rels")))
    for rid in re.findall(rb'<p:sldId\b[^>]*\br:id="([^"]*)"', z.read("ppt/presentation.xml")):
        part = rels[rid].decode().lstrip("/")
        yield from ["#slide", *_SLIDE.findall(z.read(part if part.startswith("ppt/") else "ppt/" + part))]


@functools.lru_cache(maxsize=64)
def _says(path: str, _mtime: int, _size: int) -> str:
    ext = Path(path).suffix.lower()
    if ext in (".xlsx", ".xlsm", ".docx", ".pptx"):
        try:
            with zipfile.ZipFile(path) as z:
                parts = _WORDS.findall(z.read("word/document.xml")) if ext == ".docx" else (_slides if ext == ".pptx" else _workbook)(z)
                h = hashlib.sha1()
                for x in parts:
                    h.update(b"\n" + (x if isinstance(x, bytes) else x.encode("utf-8", "replace")))
                return h.hexdigest()
        except Exception:  # noqa: BLE001 - damaged, locked or unusual: its bytes. An edit or a command never fails on this
            return hashlib.sha1(Path(path).read_bytes()).hexdigest()
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


def stamp(path) -> list:
    """When the file was saved and how long it is; [] when it isn't there."""
    try:
        st = os.stat(path)
    except OSError:
        return []
    return [st.st_mtime_ns, st.st_size]


def now(path) -> dict:
    """How the file is at this moment: {"says": what it says in one short string, "stamp": ...}; {} when it can't be read."""
    at = stamp(path)                                                     # first: a save while it is read is not missed
    try:
        return {"says": _says(str(path), *at), "stamp": at} if at else {}
    except OSError:
        return {}


def _path(p) -> str:
    return os.path.normcase(str(Path(p).resolve()))


def _file(chat: str) -> Path | None:
    from meshpool_harness import config as C
    d = C.runs_dir() / "sessions" / chat
    return d / "seen.json" if re.fullmatch(r"[\w-]+", chat) and d.is_dir() else None


def seen(chat: str) -> dict:
    """{path: {"says", "stamp", "at", "how"}} of every file this chat read or wrote; how is "read" or "wrote"."""
    f = _file(chat)
    try:
        return dict((fsio.read_json(f, {}) if f else _MEM.get(chat)) or {})
    except (OSError, fsio.CorruptFile):
        return {}                                                        # damaged: nothing is known, nothing is refused


def note(chat: str, path, how: str = "read", was: dict | None = None, of: dict | None = None) -> None:
    """Keep that this chat has read or written the file. was: now() from before the read, or of what was written.
    of: copy_of() the file it was made from as a copy; kept until the copy is read with something else in it."""
    was = now(path) if was is None else was
    if not was:
        return
    with _LOCK:
        old = seen(chat).get(_path(path)) or {}
        if of or (old.get("of") and (how == "wrote" or old.get("says") == was["says"])):
            was = {**was, "of": of or old["of"]}
        kept = {**{k: v for k, v in seen(chat).items() if k != _path(path)}, _path(path): {**was, "at": time.time(), "how": how}}
        kept = dict(list(kept.items())[-MAX_FILES:])                     # the newest last
        f = _file(chat)
        if f:
            fsio.atomic_write_json(f, kept, fsync=False)
        else:
            _MEM[chat] = kept


def changed(chat: str, path) -> bool:
    """The file says something else than when this chat last read or wrote it. False for a file it never read."""
    was = seen(chat).get(_path(path)) or {}
    return bool(was) and stamp(path) not in ([], was.get("stamp")) and now(path).get("says") != was.get("says")


def as_noted(chat: str) -> set:
    """The files that are as this chat last read or wrote them."""
    return {p for p in seen(chat) if not changed(chat, p)}


def scripted(chat: str, paths, known: set) -> None:
    """A command of the chat's own changed these files: it knows what it wrote, unless the file was another one before (known)."""
    for p in paths:
        if _path(p) in known and os.path.isfile(p):
            note(chat, p, "wrote")


def copy_of(path, says: str) -> dict:
    """For note(of=...): which file a copy was made from, and what that file said then."""
    return {"path": _path(path), "says": says}


def own_copy(chat: str, path) -> tuple[str, bool]:
    """(the copy this chat made of the file, whether the file was read again after the copy was last read or written); "" when
    there is none, when somebody changed or deleted the copy, or when the file itself has been changed since."""
    notes, key = seen(chat), _path(path)
    for copy, n in reversed(list(notes.items())):
        of = n.get("of") or {}
        if of.get("path") == key:
            fits = os.path.isfile(copy) and not changed(chat, copy) and now(path).get("says") == of.get("says")
            return (copy, notes.get(key, {}).get("at", 0) > n["at"]) if fits else ("", False)
    return "", False
