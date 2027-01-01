"""What a person attached to a message, read back from the chat: the words without the note meshpool adds for the
agent, the names of the files, and the pictures themselves, so a message can be corrected and sent again complete.

The note is one line per place, "Attached files (in ...): a.csv, b.pdf" (Session._save_files). The page draws it as file
chips (app.js splitAtt); a title or a search snippet leaves it out."""
from __future__ import annotations

import re
from pathlib import Path

# (?<!\s)\s+ and not \s*: a message with 100,000 empty lines is still read in one pass
NOTE = re.compile(r"(?:(?<!\s)\s+)?\bAttached files \(in [^)\n]*\): ?([^\n]*)")
_OWN = re.compile(r"(?:(?<!\s)\s+)?The user's own files? (?:is|are) at: [^\n]*do not search for it\.")      # chats saved before 0.0.52
_SHOWN = re.compile(r"\[The user attached an image: '(.*?)'(?: \([^)]*\))?\. It is (?:shown to you with this message and "
                    r"saved at: (.+?)\]|saved at: (.+?)\. It is not shown)")


def without_note(text: str) -> str:
    """The words the person wrote."""
    return _OWN.sub("", NOTE.sub("", str(text or "")))


def unhidden(text: str) -> str:
    """A message as the person wrote it, with the names of its files and without the notes only the agent reads."""
    return str(text or "").split("\n\n\u200b")[0]


def together(texts: list) -> str:
    """Messages that waited, as the one that is sent: all the words first, then all the notes only the agent reads. What comes
    after the first note is not shown and not read as the request: with a picture in the first, the words of the next were gone."""
    parts = [str(t or "").partition("\n\n\u200b") for t in texts]
    notes = "\n\n".join(n for _, _, n in parts if n)
    return "\n\n".join(w for w, _, _ in parts if w) + ("\n\n\u200b" + notes if notes else "")


def words(text: str) -> str:
    """What a list or a summary says for the message: the person's words, or the names of the files sent without any."""
    return without_note(text).strip() or ", ".join(names(text))


def without_cut_note(line: str) -> str:
    """A stored line of a chat (summaries.py) without the note, also when the line ends in the middle of it."""
    return re.sub(r"\s*\bAttached(?: files(?: \(in\b[^\n]*)?)?…$", "", without_note(line)).strip()


def paths(text: str) -> list[str]:
    """The files a message names, as it names them."""
    return [p for line in NOTE.findall(str(text or "")) for p in (x.strip() for x in line.split(", ")) if p]


def names(text: str) -> list[str]:
    return [re.split(r"[\\/]", p)[-1] for p in paths(text)]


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


def kept_pictures(session, ev: dict) -> list[dict]:
    """The pictures of a message the agent never got, from the files kept with the chat: {"name", "mime", "data"}."""
    roots = [Path(r).resolve() for r in (session.attachments_dir(), session.workdir) if r]
    at = {Path(p).stem: Path(session.workdir or ".", p) for p in paths(ev.get("text") or "")}         # photo.heic went as photo.png
    return [im for n in map(str, ev.get("images") or []) if (im := _image(roots[0] / n, n, roots) or Path(n).stem in at and _image(at[Path(n).stem], n, roots))]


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
