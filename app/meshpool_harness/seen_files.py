"""What each file said when a chat last read or wrote it with a tool, so that a later step can tell it is another one now.

A colleague put a row into the shared budget between the model's read and its edit: B5:D5 was Rent when it was read and Van
when it was written, and the tool said "Changed". What is compared is what the file says, not its bytes: a workbook whose
results were filled in, or a file that was only saved again, is the same one. Kept in the chat's own folder (seen.json, gone
with the chat), so a restarted server and the app know it too; for a chat without a folder in memory."""
from __future__ import annotations

import functools
import hashlib
import html
import os
import re
import threading
import time
import unicodedata
import zipfile
from pathlib import Path

from meshpool_harness import fsio

MAX_FILES = 200
_MEM: dict = {}                        # chat -> {path: note}, for a chat without a folder
_LOCK = threading.Lock()
_WORDS = re.compile(r"<[wa]:t(?:\s[^>]*)?>([^<]*)|</[wa]:(p|tc|tr|tbl)>|<p:(pic|graphicFrame)\b")
# the same words once more for an older program; a slide's number, today's date
_TWICE = re.compile(r"<mc:Fallback\b[^>]*(?<!/)>.*?</mc:Fallback>|<a:fld\b[^>]*(?<!/)>.*?</a:fld>", re.S)
_RESULT = re.compile(r"<f\b([^>]*?)(?:/>|>([^<]*)</f>)|<v>([^<]*)</v>")  # a formula counts, its stored result does not
_SI = re.compile(r'\bt="shared".*?\bsi="(\d+)"|\bsi="(\d+)".*?\bt="shared"')
_AT = re.compile(r"\"[^\"]*\"|'[^']*'|(?<![\w.$])(\$?)([A-Z]{1,3})(\$?)(\d+)(?![\w(.!])")


def _text(xml: bytes):
    """The words of a letter or a slide, a paragraph at a time, with the end of each cell, row and table: how a program cuts a
    paragraph into pieces, its empty paragraphs and its names for things are its own, and another at each save."""
    words = ""
    for m in _WORDS.finditer(_TWICE.sub("", xml.decode("utf-8", "replace"))):
        if m.group(2) is m.group(3) is None:
            words += m.group(1)
        elif m.group(2) != "p":
            yield f"#{m.group(2) or m.group(3)}"
        elif words := " ".join(html.unescape(words).split()):
            yield words
            words = ""


def _column(n: int) -> str:
    return (_column((n - 1) // 26) if n > 26 else "") + chr(65 + (n - 1) % 26)


def _place(ref: str) -> tuple[int, int]:
    letters = ref.rstrip("0123456789")
    return functools.reduce(lambda n, c: n * 26 + ord(c) - 64, letters, 0), int(ref[len(letters):])


def _formula(ref: str, attrs: str, text: str, first: dict) -> str:
    """The formula in words, whatever program saved it. Excel writes one that was filled down once, and the others as "the same"
    (first: {its number: (cell, formula)}); LibreOffice and openpyxl write each."""
    si = _SI.search(attrs)
    if si and text:
        first[si.group(1) or si.group(2)] = (ref, text)
    elif si and (at := first.get(si.group(1) or si.group(2))):
        (c, r), (c0, r0) = _place(ref), _place(at[0])

        def moved(m):
            if not m.group(2):                                           # words, or the name of a sheet
                return m.group()
            col = m.group(2) if m.group(1) else _column(max(1, _place(m.group(2) + "1")[0] + c - c0))
            return m.group(1) + col + m.group(3) + (m.group(4) if m.group(3) else str(int(m.group(4)) + r - r0))
        text = _AT.sub(moved, html.unescape(at[1]))
    return "=" + html.unescape(text)


def _number(v: str) -> str:
    try:
        return f"{float(v):.12g}"                                        # 1900.0 and 0.30000000000000004 as another program writes them
    except ValueError:
        return v


def _workbook(z: zipfile.ZipFile):
    from meshpool_harness import xl_values as XV
    shared = XV._shared_strings(z)
    for name, part in XV._sheet_parts(z).items():
        yield f"#{name}"
        first: dict = {}
        for attrs, inner in XV._CELL.findall(z.read(part).decode("utf-8", "replace")):
            held, ref = _RESULT.search(inner), XV._REF.search(attrs).group(1)
            text = XV._cell_text(attrs, inner, shared)
            if text is None and held:
                text = _number(held.group(3)) if held.group(3) is not None else _formula(ref, held.group(1), held.group(2) or "", first)
            if text:                                                     # a cell that only has a look says nothing
                yield f"{ref}={text}"


def _slides(z: zipfile.ZipFile):
    rels = dict(re.findall(rb'<Relationship\b(?=[^>]*\bId="([^"]*)")(?=[^>]*\bTarget="([^"]*)")', z.read("ppt/_rels/presentation.xml.rels")))
    for rid in re.findall(rb'<p:sldId\b[^>]*\br:id="([^"]*)"', z.read("ppt/presentation.xml")):
        part = rels[rid].decode().lstrip("/")
        yield from ["#slide", *_text(z.read(part if part.startswith("ppt/") else "ppt/" + part))]


@functools.lru_cache(maxsize=64)
def _says(path: str, _mtime: int, _size: int) -> str:
    ext = Path(path).suffix.lower()
    if ext in (".xlsx", ".xlsm", ".docx", ".pptx"):
        try:
            with zipfile.ZipFile(path) as z:
                parts = _text(z.read("word/document.xml")) if ext == ".docx" else (_slides if ext == ".pptx" else _workbook)(z)
                h = hashlib.sha1()
                for x in parts:
                    h.update(b"\n" + x.encode("utf-8", "replace"))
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


def read_before(chat: str, kinds: tuple, secs: float = 2.0) -> list[str]:
    """The files of these kinds that this chat has only read and that say something else now, the last read first; what is not
    compared within secs is left out. What it wrote itself is the Undo record's to tell (checkpoints.changed_since)."""
    out, t0 = [], time.monotonic()
    for p, was in reversed(list(seen(chat).items())):
        if was.get("how") == "read" and p.lower().endswith(kinds) and stamp(p) not in ([], was.get("stamp")):
            if time.monotonic() - t0 > secs:
                break
            if now(p).get("says", was.get("says")) != was.get("says"):
                out.append(str(Path(p).resolve()))               # Windows: with its capitals again
    return out


def as_noted(chat: str, path=None) -> set:
    """The files (or only this one) that are as this chat last read or wrote them."""
    return {p for p in seen(chat) if (path is None or _path(path) == p) and not changed(chat, p)}


def scripted(chat: str, paths, known: set, said: str | None = None) -> None:
    """The chat's own command (or the app, for it) changed these files: it knows what it wrote, unless the file was another one before
    (known), or the command doesn't name it (said: told()): a colleague can save it while a download runs."""
    for p in paths:
        if _path(p) in known and os.path.isfile(p) and (said is None or re.search(rf"(?<!\w){re.escape(_plain(os.path.basename(p)))}(?!\w|\.\w)", said)):
            note(chat, p, "wrote")


def _plain(text: str) -> str:
    return re.sub(r"""[\\'"]""", "", unicodedata.normalize("NFC", text)).casefold()


def told(args: dict, root) -> str:
    """What a command says, with the scripts it names, to look for the name of a file in."""
    from meshpool_harness.core import deliver as DL
    from meshpool_harness.ui import bundle_steps as BS
    said = DL._strings(args)
    return _plain("\n".join([said, *(BS._script(Path(root), x) for x in BS._scripts(said[:BS._MOST]))]))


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
