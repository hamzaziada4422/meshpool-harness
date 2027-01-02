"""Messages a chat took but has not started on, kept on disk until they are saved as part of the chat.

A message sent to a new chat waits for its tools to start (up to 45 s), and one sent while the agent works may wait for
the current turn to end. Until then it lived in memory only: meshpool closed or killed in that time lost it, and a new
chat came back empty. <chat>/waiting.json lists them; the next start puts them back in the chat, with a line that says
they were not run. Each message has an id, which its "user" event carries too ("wid"): what the chat's saved events
name is in the chat already. A message leaves the file only once that event is saved."""
from __future__ import annotations

import json
import uuid
from pathlib import Path

from meshpool_harness import fsio
from meshpool_harness.ui import message_files as MF

NAME = "waiting.json"
NOTE = "meshpool closed before it started on this. Your message is kept above; send it again to run it."


def rows(folder: Path) -> list[dict]:
    try:
        got = json.loads((folder / NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [r for r in got if isinstance(r, dict) and r.get("id")] if isinstance(got, list) else []


def read(folder: Path) -> list[str]:
    """The texts that wait, a picture without a text by its name."""
    return [str(r.get("text") or ", ".join(i["name"] for i in r.get("images") or [])) for r in rows(folder)]


class Box:
    """One chat's waiting messages. A row's place: "queue" and "after" as in Session.queue and _after_stop, "start"
    for the turn being started, or its event's number once it is in the chat. Every change is made and written under
    the chat's lock, so an older list never lands after a newer one."""

    def __init__(self, sess, folder: Path):
        self.sess, self.folder, self.rows, self.written = sess, folder, [], []

    def _write(self) -> None:
        if getattr(self.sess, "quits", False):              # closing empties the queue: what waited is what counts
            return
        want = [{k: r[k] for k in ("id", "text", "images")} for r in self.rows]
        if want == self.written or not self.folder.is_dir():     # (a deleted chat's folder is not made again)
            return
        try:
            if want:
                fsio.atomic_write_json(self.folder / NAME, want, indent=None, fsync=False, private=True)
            else:
                (self.folder / NAME).unlink(missing_ok=True)
            self.written = want
        except OSError:
            self.written = None                             # tried again at the next change, and when the chat is saved

    def add(self, text: str, images, place: str) -> None:
        with self.sess.lock:
            self.rows.append({"id": uuid.uuid4().hex[:12], "text": str(text or "").split("\u200b")[0].strip(),
                              "images": [{"name": str(i.get("name") or "image"), "path": str(i.get("kept") or "")}
                                         for i in images or [] if isinstance(i, dict)], "place": place})
            self._write()

    def move(self, a: str, b: str) -> None:
        with self.sess.lock:
            for r in self.rows:
                if r["place"] == a:
                    r["place"] = b

    def drop(self, place: str, last: bool = False) -> None:
        with self.sess.lock:
            gone = [r for r in self.rows if r["place"] == place][-1 if last else 0:]
            self.rows = [r for r in self.rows if r not in gone]
            self._write()

    def shown(self, i: int) -> list[str]:
        """Event i is the message of the turn being started. The ids it carries."""
        ids = [r["id"] for r in self.rows if r["place"] == "start"]
        self.move("start", i)
        return ids

    def saved(self, total: int) -> None:
        """The chat's events before number `total` are on disk."""
        with self.sess.lock:
            self.rows = [r for r in self.rows if not (isinstance(r["place"], int) and r["place"] < total)]
            self._write()

    def _made_from_history(self, back: list) -> None:
        """The agent saves a message in its own history a moment before the chat shows it. Closed in between, a new chat is made
        from that history and has the message already, without its id: it gets the id, and is not shown a second time."""
        for e in reversed(self.sess.events):
            if e.get("type") != "user":                     # answered, or worked on: not one that waited
                return
            if e.get("wid") or e.get("steer") or not back:
                return
            if str(e.get("text") or "").strip() == str(back[0]["text"]).strip():
                e["wid"], back[0]["place"] = [back[0]["id"]], e.get("i", 0)
                if back[0]["images"]:
                    e["images"] = [i["name"] for i in back[0]["images"]]
                return

    def restore(self) -> int:
        """A chat opened again: what waited when meshpool closed goes back in it. Returns how many messages."""
        self.written = found = rows(self.folder)
        with self.sess.lock:
            have = {i for e in self.sess.events if e.get("type") == "user" for i in e.get("wid") or []}
            self.rows = [{"text": "", "images": [], **r, "place": "back"} for r in found if r["id"] not in have]
            back = list(self.rows)
            self._made_from_history(back)
        for r in back:
            if isinstance(r["place"], int):                 # on the screen already
                continue
            r["place"] = "start"
            self.sess.emit({"type": "user", "text": r["text"], "images": [i["name"] for i in r["images"]]})
        if back:
            kept = [i["path"] for r in back for i in r["images"] if i.get("path")]
            again = [r["text"] for r in back if r["text"]]
            if kept:                                        # sent again, the agent finds the pictures where they are
                again.append(MF.note_lines([], kept, "").strip())
            self.sess.emit({"type": "interrupted", "text": NOTE, "resend": "\n\n".join(again)})
            self.sess.emit({"type": "turn_end", "synthetic": True})
        else:
            self.saved(0)
        return len(back)
