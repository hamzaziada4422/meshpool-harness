"""What a person attached to a message, read back from the chat: the words without the note meshpool adds for the
agent, the names of the files, and the pictures themselves, so a message can be corrected and sent again complete.

The note is a line for each place, "Attached files (in ...): a.csv, b.pdf". This module alone writes it (note_lines) and reads
it (paths, names, lists, has_note, without_note). Other code had patterns of its own: the reader that sends a document's text
with the message knew one place of three, so an ordinary upload arrived without it. The page reads the same line in app.js
splitAtt, which tests/test_bring_list.py runs on the same examples; a title or a search snippet leaves it out."""
from __future__ import annotations

import re
from pathlib import Path

# (?<!\s)\s+ and not \s*: a message with 100,000 empty lines is still read in one pass
NOTE = re.compile(r"(?:(?<!\s)\s+)?\bAttached files \(in [^)\n]*\): ?([^\n]*)")
_OWN = re.compile(r"(?:(?<!\s)\s+)?The user's own files? (?:is|are) at: [^\n]*do not search for it\.")      # chats saved before 0.0.52
_SHOWN = re.compile(r"\[The user attached an image: '(.*?)'(?: \([^)]*\))?\. It is (?:shown to you with this message and "
                    r"saved at: (.+?)\]|saved at: (.+?)\. It is not shown)")
KEPT = "meshpool's attachments for this chat"
_ABS = re.compile(r"[\\/]|~[\\/]|[A-Za-z]:[\\/]")                    # /u/a.pdf, ~/a.pdf, C:\a.pdf, \\server\a.pdf
# A comma may stand in a name ("report v1.2, final.pdf"), so a name ends at one of these endings, not at any dot. app.js
# has the same list (ATT_ENDS). An ending that is not here costs nothing: note_lines gives such a file a line of its own.
ENDINGS = frozenset("""pdf doc docx docm dot dotx dotm rtf odt ott pages epub xls xlsx xlsm xlsb xltx xltm ods ots numbers csv tsv ppt pptx pptm pps
ppsx pot potx potm odp key msg eml ics vcf pbix pbit zip rar 7z tar gz tgz bz2 xz png jpg jpeg jfif gif webp bmp tif tiff heic heif avif ico svg psd
mp3 wav m4a aac flac ogg oga opus wma aif aiff amr mid midi mp4 mov m4v mkv avi webm wmv flv mpeg mpg 3gp mts m2ts txt md markdown
json jsonl yaml yml toml ini cfg conf xml html htm css log sql db sqlite parquet py ipynb js mjs ts tsx jsx java c h cpp hpp cs go rs rb php swift kt sh bat
ps1 r rmd tex bib srt vtt env example gitignore dockerfile""".split())


# ---------------------------------------------------------------- written
def _one_by_one(names: list) -> list[list[str]]:
    """The names in as few lines as read back the same: "Makefile, b.pdf" would read as one name."""
    lines: list[list[str]] = []
    for n in names:
        if lines and _split(", ".join([*lines[-1], n])) == [*lines[-1], n]:
            lines[-1].append(n)
        else:
            lines.append([n])
    return lines


def note_lines(here: list, kept: list, where: str, root="") -> str:
    """The lines that name the files of a message, to go after its words; "" without files. here: files used where they are,
    in `where` ("the project folder"), by their path in root. kept: full paths in the chat's attachments. A name in root that
    would read as two ("notes.txt, final.pdf") is written with its full path."""
    here = [n if _split(n) == [n] or not root else str(Path(root) / n) for n in map(str, here or [])]
    return "".join(f"\n\nAttached files (in {place}): {', '.join(line)}"
                   for place, names in ((where, here), (KEPT, list(map(str, kept or [])))) for line in _one_by_one(names))


# ---------------------------------------------------------------- read
def _ends(name: str) -> bool:
    end = name.rpartition(".")[2] if "." in name else ""
    return (end if len(end) == 1 else end.lower()) in ENDINGS


def _split(line: str) -> list[str]:
    """The names of one line. After a full path the next name starts at the next full path; else a name ends at a file ending."""
    out, cur = [], ""
    for bit in line.split(", "):
        full = bool(_ABS.match(bit.lstrip()))
        if cur and (full or not _ABS.match(cur) and _ends(cur.rstrip())):
            out.append(cur.strip())
            cur = bit
        else:
            cur = f"{cur}, {bit}" if cur else bit.strip() and bit
    return out + ([cur.strip()] if cur.strip() else [])


def _on_disk(line: str, root) -> list[str]:
    """The names of one line, a piece that is a file in root before what the words alone say (bundle_api's old rule)."""
    bits, out = line.split(", "), []
    if len(bits) == 1 or len(bits) > 400:
        return _split(line)
    while bits := bits[next((i for i, b in enumerate(bits) if b.strip()), len(bits)):]:       # (no empty one first)
        for k in range(min(len(bits), 20), 0, -1):
            name = ", ".join(bits[:k]).strip()
            try:
                if name and Path(root, name).is_file():
                    break
            except (OSError, ValueError):                # longer than a name can be
                continue
        else:                                            # no file (any more): as it reads
            name = next(iter(_split(", ".join(bits))), "")
            k = max(1, name.count(", ") + 1)
        if name:
            out.append(name)
        bits = bits[k:]
    return out


def lists(text: str, root=None) -> list[list[str]]:
    """The files of each line, as it names them. root: the chat's folder, to settle a name that can be read in two ways."""
    return [x for x in (_split(line) if root is None else _on_disk(line, root) for line in NOTE.findall(str(text or ""))) if x]


def paths(text: str, root=None) -> list[str]:
    """The files a message names, as it names them."""
    return [p for line in lists(text, root) for p in line]


def names(text: str) -> list[str]:
    return [re.split(r"[\\/]", p)[-1] for p in paths(text)]


def has_note(text: str) -> bool:
    """The message came with files."""
    return bool(NOTE.search(str(text or "")) or _OWN.search(str(text or "")))


def is_note(line: str) -> bool:
    """The whole line is one that names files, not a sentence that holds the words."""
    return bool(NOTE.match(str(line or "")))


def without_note(text: str) -> str:
    """The words the person wrote."""
    return _OWN.sub("", NOTE.sub("", str(text or "")))


def words(text: str) -> str:
    """What a list or a summary says for the message: the person's words, or the names of the files sent without any."""
    return without_note(text).strip() or ", ".join(names(text))


def without_cut_note(line: str) -> str:
    """A stored line of a chat (summaries.py) without the note, also when the line ends in the middle of it."""
    return re.sub(r"\s*\bAttached(?: files(?: \(in\b[^\n]*)?)?…$", "", without_note(line)).strip()


def _image(p: Path, name: str, roots: list[Path]) -> dict | None:
    """The picture at p, when it is one of this chat's own files and still shows as `name`."""
    from meshpool_harness import attach_notes as AN
    try:
        p = p.resolve()
        if not any(r in p.parents for r in roots) or not p.is_file():
            return None
        im = AN.shown_image(p.name, p.read_bytes())
    except OSError:
        return None
    return dict(im, name=name) if im else None


def _sent(session, pos: int, ev: dict) -> tuple[str, list[str]]:
    """The message at events[pos] as the model got it: its text with the notes, and its pictures as data URLs."""
    parts, said = [], ""
    try:
        from meshpool_harness import chat_rewind as CR
        msgs = getattr(session.agent, "messages", None) or []
        mi = CR.message_for_event(session, pos)
        content = msgs[mi].get("content") if isinstance(mi, int) and 0 < mi < len(msgs) else None
        if isinstance(content, str):
            return content, []
        for part in content or []:
            if part.get("type") == "text" and not parts and not said:
                said = str(part.get("text") or "")
            elif part.get("type") == "image_url":
                parts.append(str((part.get("image_url") or {}).get("url") or ""))
            else:
                break                                # pages of a document follow with labels of their own: not the user's
    except Exception:  # noqa: BLE001 - an agent without messages of its own, or a message it summarized away
        return "", []
    return said, parts


def unseen_note(session, pos: int) -> str:
    """The line naming the files, for a message saved without it: before 0.0.52 it stood after the mark that ends what
    is shown when a picture went along, so the message never named its files. "" when there is none."""
    with session.lock:
        ev = dict(session.events[pos]) if 0 <= pos < len(session.events) else {}
    if ev.get("type") != "user" or NOTE.search(str(ev.get("text") or "")):
        return ""
    hidden = _sent(session, pos, ev)[0].partition("\n\n\u200b")[2]
    lines = [m.group(0).strip() for m in re.finditer(r"(?m)^Attached files \(in [^)\n]*\): ?[^\n]*$", hidden)]
    return "".join("\n\n" + x for x in lines)


def pictures(session, pos: int) -> list[dict]:
    """The pictures the message at events[pos] was sent with, in the order it shows them: {"name", "mime", "data"}, or
    {"name", "gone": True} for one the chat no longer has. The file kept with the chat comes first (the full picture),
    then the model's own copy."""
    with session.lock:
        ev = dict(session.events[pos]) if 0 <= pos < len(session.events) else {}
    shown = [str(n) for n in ev.get("images") or []]
    if ev.get("type") != "user" or not shown:
        return []
    said, parts = _sent(session, pos, ev)
    box = session.attachments_dir()
    roots = [Path(r).resolve() for r in (box, session.workdir) if r]
    saved = [(n, Path(a or b)) for n, a, b in _SHOWN.findall(said)]      # where each picture was kept, in order
    named = [Path(session.workdir or ".", p) for p in paths(ev.get("text") or "")]
    out = []
    for k, name in enumerate(shown):
        im = None
        at = next((x for x in saved if x[0] == name), None) or \
            next((x for x in saved if Path(x[0]).stem == Path(name).stem), None)      # photo.heic went as photo.png
        if at:
            saved.remove(at)
            im = _image(at[1], name, roots)
        if not im and k < len(parts):                # the model's copy, by its place in the message
            head, _, data = parts[k].partition(";base64,")
            if head.startswith("data:") and data:
                im = {"name": name, "mime": head[5:], "data": data}
        if not im and shown.count(name) == 1:         # by its name: never when two were called the same
            for p in [box / name, *(x for x in named if x.stem == Path(name).stem)]:
                im = im or _image(p, name, roots)
        if not im:
            same = getattr(session, "_last_images", None) or []
            if [str(x.get("name") or "image") for x in same] == shown:
                im = {q: same[k].get(q) for q in ("name", "mime", "data")}
        out.append(im if im and im.get("data") else {"name": name, "gone": True})
    return out
