"""Messages a chat took but has not started on, kept on disk until they are part of the chat.

A message sent to a new chat waits for its tools to start (up to 45 s), and one sent while the agent works may wait for
the current turn to end. Until then it lived in memory only: meshpool closed or killed in that time lost it, and a new
chat came back empty. <chat>/waiting.json holds the texts; the next start puts them back in the chat, with a line that
says they were not run."""
from __future__ import annotations

import json
from pathlib import Path

from meshpool_harness import fsio

NAME = "waiting.json"
NOTE = "meshpool closed before it started on this. Your message is kept above; send it again to run it."


def _shown(text) -> str:
    return str(text or "").split("\u200b")[0].strip()


def note(sess, folder: Path, skip: tuple = ()) -> None:
    """Write down what waits in this chat now: the message being started, then the queue. skip: meshpool's own
    follow-ups (a goal's next turn). Never raises."""
    if getattr(sess, "quits", False) or not folder.is_dir():     # closing empties the queue: what waited is what
        return                                             # counts; a deleted chat's folder is not made again
    with sess.lock:
        rows = [getattr(sess, "_starting", "")] + [
            q[0] if isinstance(q, (list, tuple)) else q
            for q in [*(getattr(sess, "queue", None) or []), *(getattr(sess, "_after_stop", None) or [])]]
        rows = [_shown(t) for t in rows if t not in skip]
        rows = [t for t in rows if t]
        if rows == getattr(sess, "_waiting_saved", []):
            return
        sess._waiting_saved = rows
    try:
        if rows:
            fsio.atomic_write_json(folder / NAME, rows, indent=None, fsync=False, private=True)
        else:
            (folder / NAME).unlink(missing_ok=True)
    except OSError:
        sess._waiting_saved = None                         # tried again at the next change


def read(folder: Path) -> list[str]:
    try:
        rows = json.loads((folder / NAME).read_text(encoding="utf-8"))
        return [t for t in rows if isinstance(t, str) and t] if isinstance(rows, list) else []
    except (OSError, ValueError):
        return []


def restore(sess, folder: Path) -> int:
    """A chat opened again: what waited when meshpool closed goes back in it. Returns how many messages."""
    rows = read(folder)
    with sess.lock:
        last = next((_shown(e.get("text")) for e in reversed(sess.events) if e.get("type") == "user"), "")
    if rows and rows[0] == last:                           # killed just as it went into the chat
        rows = rows[1:]
    for t in rows:
        sess.emit({"type": "user", "text": t, "images": []})
    if rows:
        sess.emit({"type": "interrupted", "text": NOTE, "resend": "\n\n".join(rows)})
        sess.emit({"type": "turn_end", "synthetic": True})
    try:
        (folder / NAME).unlink(missing_ok=True)
    except OSError:
        pass
    return len(rows)
