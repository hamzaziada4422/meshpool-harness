"""One click on a file's card puts right what agent/mine.py decided: "Keep both" after a document took the place of the
earlier one (the earlier version, which Undo keeps, comes back beside it), "Replace the earlier one" after a second file.
Both are booked to the turn that made the file, so Undo takes them back with it. A file the person changed is not touched."""
from __future__ import annotations

import os
import threading
from pathlib import Path

from meshpool_harness.agent import mine

BOTH, ONE = "both", "one"


def _choice(x: dict, cp, chat: str) -> str:
    """What the card of a made file (a row of agent/mine.py) offers, or ""."""
    p = Path(x["path"])
    if not p.is_file() or not mine.as_left(p, x):
        return ""
    if x.get("of"):
        return ONE if mine.untouched(x["of"], chat) else ""
    return BOTH if x.get("was") and x["was"] != mine.sha1(p) and cp._has(x["was"]) else ""


def _rel(cp, path) -> str:
    try:
        return Path(path).relative_to(Path(cp.root).resolve()).as_posix()
    except ValueError:
        return ""


def mark(turns: list, cp, chat: str) -> list:
    """The turns for the page, with `twin` on the files that have a choice, in the last turn that changed each."""
    choice = {}
    for x in mine.rows(chat):
        rel = _rel(cp, x["path"]) if x.get("was") or x.get("of") else ""
        if rel and (c := _choice(x, cp, chat)):
            choice[rel] = c
    out = []
    for t in reversed(turns if choice else []):
        ch = [dict(c, twin=choice.pop(c["path"])) if c.get("path") in choice else c for c in t.get("changed") or []]
        out.append(dict(t, changed=ch))
    return out[::-1] or turns


def choose(cp, chat: str, rel: str) -> dict:
    """Do what the card of `rel` offers. {turn, gone, name (the other file), note (for the model)}; ValueError when a
    file is no longer as this chat left it."""
    root = Path(cp.root).resolve()
    p = root / rel
    x = mine.row(p, chat)
    what = _choice(x, cp, chat) if x and rel == _rel(cp, p.resolve()) else ""
    turn = next((t for t in reversed(cp._load()["turns"]) if any(c.get("path") == rel for c in t.get("changed") or [])), None)
    if not what or turn is None:
        raise ValueError(f"{p.name} or the other file was changed since, so both were left as they are.")
    if what == BOTH:
        tag = "\u0627\u0644\u0633\u0627\u0628\u0642" if "\u0600" <= p.stem[:1] <= "\u06ff" else "earlier"
        other, n = p.with_name(f"{p.stem} ({tag}){p.suffix}"), 1
        while other.exists():
            n += 1
            other = p.with_name(f"{p.stem} ({tag} {n}){p.suffix}")
        data, gone = cp._get(x["was"]), []
    else:
        other, data, gone = Path(x["of"]), p.read_bytes(), [rel]
    was = mine.sha1(other)
    with cp._journal_paths(turn, [_rel(cp, other), *gone]):
        part = other.with_name(f".{other.name}.{os.getpid()}.{threading.get_ident()}.part")
        part.write_bytes(data)
        os.replace(part, other)
        if gone:
            p.unlink()
    if gone:
        mine.note(other, chat, x.get("text", ""), title=x.get("title", ""), was=was)
        note = f"The person chose to replace the earlier file: {other.name} now holds the text of {p.name}, and {p.name} is gone."
    else:
        mine.note(other, chat, title=x.get("title", ""))
        mine.note(p, chat, x.get("text", ""), title=x.get("title", ""))
        note = f"The person chose to keep both: {p.name} is the new version, and the earlier one is back as {other.name}."
    return {"turn": turn["n"], "gone": gone, "name": other.name, "note": note}
