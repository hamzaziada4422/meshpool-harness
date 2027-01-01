"""Messages a chat took but has not started on, kept on disk until they are saved as part of the chat.

A message sent to a new chat waits for its tools to start (up to 45 s), and one sent while the agent works may wait for
the current turn to end. Until then it lived in memory only: meshpool closed or killed in that time lost it, and a new
chat came back empty. <chat>/waiting.json lists them; the next start puts them back in the chat, with a line that says
they were not run. Each message has an id, which its "user" event carries too ("wid"): what the chat's saved events
name is in the chat already. A message leaves the file only once that event is saved.

A message added to a running turn is shown in the chat at once, and the agent reads it before its next step. Closed in between, it
stood there and no request ever held it (1 Jan 2027): unread() finds it, and give() hands it over with the next message."""
from __future__ import annotations

import json
import uuid
from collections import Counter
from pathlib import Path

from meshpool_harness import fsio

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


def unread(sess) -> list[int]:
    """The places (in sess.events) of the messages added to the turn that meshpool closed on, which the agent had not read. Only for a
    chat opened again, until its next turn starts, and for meshpool's own agents: Pi doesn't say what it has read."""
    from meshpool_harness import chat_rewind as CR
    n = getattr(sess, "_opened_n", 0)
    if not n or not hasattr(sess.agent, "_take_inbox"):
        return []
    with sess.lock:
        evs = list(sess.events)
    start = max((i for i, e in enumerate(evs[:n]) if e.get("type") == "user" and not e.get("steer")), default=0)
    mi = evs[start].get("mi") if start < len(evs) else None
    if not isinstance(mi, int) or not any(e.get("restarted") for e in evs[start:] if e.get("type") == "interrupted"):
        return []                                    # another program's turn, or one that came to its end
    added, read = [], 0
    for i, e in enumerate(evs[start + 1:], start + 1):
        if e.get("type") == "user" and e.get("steer") and i < n:
            added.append(i)
        elif e.get("type") == "steer_read":
            read = len(added)
        elif e.get("type") == "unsteer" and len(added) > read:
            added.pop()
    if len(added) == read:
        return []
    msgs = sess.agent.messages                       # closing may still have put it into the history
    told = Counter(CR._text(m.get("content"))[len(CR.STEER):].strip() for m in msgs[mi if mi < len(msgs) else 0:] if CR._is_steer(m))
    out = []
    for k, i in enumerate(added):
        t = str(evs[i].get("text") or "").strip()
        told[t] -= 1
        if told[t] < 0 and k >= read:
            out.append(i)
    return out


def behind(events, box: Path) -> str:
    """The request that the last turn worked on, with what was added to it: for the message box. "Continue" and the app's own next steps
    are passed over. box: the chat's attachments, where its pictures are."""
    from meshpool_harness.ui.agent_api import _carries_on
    added, taken, last = [], 0, ""
    for e in reversed(events):
        t = str(e.get("text") or "").strip()
        if e.get("type") == "user" and (pics := [str(box / n) for n in e.get("images") or [] if f"/{n}" not in t and (box / n).is_file()]):
            t = f"{t}\n\nAttached files (in meshpool's attachments for this chat): {', '.join(pics)}".strip()
        if e.get("type") == "unsteer":
            taken += 1
        elif e.get("type") == "user" and t and not e.get("own"):
            last = last or t
            if e.get("steer") and taken:
                taken -= 1
            elif e.get("steer") or not _carries_on(t):
                added.append(t)
                if not e.get("steer"):
                    return "\n\n".join(reversed(added))
    return last


def give(sess, text: str) -> None:
    """Before the next message's turn: what the agent had not read goes into its history, in front of that message. Not what was put
    back in the message box and is in the message itself."""
    from meshpool_harness.ui import message_files as MF
    todo, sess._opened_n = unread(sess), 0
    items = []
    for ev in [sess.events[i] for i in todo]:
        said, shown = MF.without_note(ev.get("text")).strip(), set(MF.names(ev.get("text")))
        if f"\n{said}\n" in f"\n{MF.without_note(text)}\n" and shown <= set(MF.names(text)):
            continue
        pics, said = MF.kept_pictures(sess, ev), str(ev.get("text") or "")
        said = "\n\n".join([sess._save_images(said, pics), *("\u200b" + n for n in sess._save_texts(said))])
        items.append((sess._body(said, pics or None), pics))
    if todo:
        sess.agent._take_inbox(items)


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
                again.append(f"Attached files (in meshpool's attachments for this chat): {', '.join(kept)}")
            self.sess.emit({"type": "interrupted", "text": NOTE, "resend": "\n\n".join(again)})
            self.sess.emit({"type": "turn_end", "synthetic": True})
        else:
            self.saved(0)
        return len(back)
