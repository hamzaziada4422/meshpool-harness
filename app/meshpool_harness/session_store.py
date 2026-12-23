"""Crash-safe chat storage: a snapshot plus an append-only journal, and an append-only transcript.

Why: ``session.json`` used to be rewritten whole (every few seconds during a turn) through one shared ``.tmp`` name, or
in place by the harness chats, so a full disk, a kill or two writers left a truncated file and the chat vanished.

Layout of one chat folder:

- ``session.json``       the last full snapshot (written atomically; there is never a moment without a readable one)
- ``session.json.bak``   the snapshot before that (hard link), used when ``session.json`` is damaged
- ``session.journal``    JSON lines appended after the snapshot: ``{"from": n, "messages": [...], "meta": {...}}``
- ``transcript.jsonl``   everything the thread showed, one event per line, append-only; a very long chat opens with its last
                         part, search and export read it all
- ``transcript.state.json``  ``{"running": bool}``
- ``transcript.json``    legacy single-file transcript, still read

All writes go through ``fsio``.
"""
from __future__ import annotations

import base64
import contextlib
import hashlib
import json
import os
import re
import time
import shutil
import threading
import uuid
from pathlib import Path

from meshpool_harness import fsio

JOURNAL_MAX_BYTES = 2 * 1024 * 1024
TRANSCRIPT_MAX_LINES = 6000
TRANSCRIPT_KEEP_LINES = 3000
OLDER = ("The oldest messages of this chat are no longer shown here, so it still opens fast. Search finds them, and /log "
         "saves the whole chat as a file.")

_GENS: dict[str, tuple] = {}                     # chat folder -> (stat of session.json, its generation)
_GENS_GUARD = threading.Lock()


def _dumps(obj, **kw) -> str:
    from meshpool_harness import config as _C           # OSS-29: no key-shaped value reaches a session file
    return _C.redact_key_shapes(json.dumps(obj, ensure_ascii=False, default=str, **kw))


def _looks_complete(p: Path) -> bool:
    """A cheap check that a file ends like a finished JSON object, so a damaged file never replaces the backup."""
    try:
        with open(p, "rb") as f:
            f.seek(0, os.SEEK_END)
            if f.tell() == 0:
                return False
            f.seek(-min(f.tell(), 8), os.SEEK_END)
            return f.read().rstrip().endswith(b"}")
    except OSError:
        return False


def _backup(src: Path, bak: Path) -> None:
    if not _looks_complete(src):
        return
    tmp = bak.with_name(f".{bak.name}.{uuid.uuid4().hex[:8]}.tmp")
    try:
        os.link(src, tmp)
    except OSError:
        try:
            shutil.copyfile(src, tmp)
        except OSError:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            return
    try:
        fsio._replace(str(tmp), str(bak))
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)


def _sj_stat(d: Path):
    try:
        st = (d / "session.json").stat()
        return (st.st_mtime_ns, st.st_size, st.st_ino)
    except OSError:
        return None


def _gen_of(d: Path) -> str | None:
    """The generation of the snapshot on disk now. Cached against the file's stat, so a snapshot written by another
    process (the CLI, a scheduled run) is noticed and later journal lines never carry a stale generation."""
    key, st = str(d), _sj_stat(d)
    with _GENS_GUARD:
        hit = _GENS.get(key)
    if hit and hit[0] == st:
        return hit[1]
    try:
        g = (fsio.read_json(d / "session.json", None) or {}).get("_jgen")
    except (fsio.CorruptFile, AttributeError):
        g = None
    with _GENS_GUARD:
        _GENS[key] = (st, g)
    return g


# ---- images out of line (OSS-05) ------------------------------------------------------------------------------------
BLOB_PREFIX = "meshpool-blob:"
BLOB_GC_AGE = 600.0
_EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/webp": "webp"}
_MIME = {v: k for k, v in _EXT.items()}
_DATA_RE = re.compile(r"^data:(image/[a-z+.-]+);base64,(.*)$", re.S)
_REF_RE = re.compile(r"meshpool-blob:([0-9a-f]{64}\.[a-z]{3,4})")
_NAME_RE = re.compile(r"^[0-9a-f]{64}\.[a-z]{3,4}$")
HEAD = "session.head.json"


def is_picture(name: str) -> bool:
    """A file in a chat's blobs folder that is a picture of a message (the run trace keeps its steps' bodies there too)."""
    return bool(_NAME_RE.match(name))


def _store_blob(d: Path, url: str):
    """The ref for a data URL (the image written once, content-addressed), or None to leave it inline."""
    m = _DATA_RE.match(url)
    ext = _EXT.get(m.group(1)) if m else None
    if not ext:
        return None
    try:
        raw = base64.b64decode(m.group(2), validate=True)
    except ValueError:
        return None
    if base64.b64encode(raw).decode("ascii") != m.group(2):     # only what round-trips byte for byte
        return None
    name = hashlib.sha256(raw).hexdigest() + "." + ext
    p = d / "blobs" / name
    if p.exists():
        with contextlib.suppress(OSError):
            os.utime(p, None)                                    # still in use: keeps it out of the GC window
    else:
        fsio.atomic_write_bytes(p, raw, fsync=False, private=True)
    return BLOB_PREFIX + name


def externalize(d: Path, messages: list) -> list:
    """``messages`` with inline image data URLs replaced by blob refs; the input is never mutated."""
    out = None
    for i, m in enumerate(messages):
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        parts = None
        for k, part in enumerate(c):
            iu = part.get("image_url") if isinstance(part, dict) and part.get("type") == "image_url" else None
            url = iu.get("url") if isinstance(iu, dict) else None
            if isinstance(url, str) and url.startswith("data:"):
                ref = _store_blob(d, url)
                if ref:
                    if parts is None:
                        parts = list(c)
                    parts[k] = {"type": "image_url", "image_url": {"url": ref}}
        if parts is not None:
            if out is None:
                out = list(messages)
            out[i] = dict(m, content=parts)
    return messages if out is None else out


def resolve_refs(d, messages: list) -> list:
    """The inverse of ``externalize``; a missing blob becomes a text part. Returns a new list when anything changed."""
    d = Path(d)
    out = None
    for i, m in enumerate(messages):
        c = m.get("content") if isinstance(m, dict) else None
        if not isinstance(c, list):
            continue
        parts = None
        for k, part in enumerate(c):
            iu = part.get("image_url") if isinstance(part, dict) and part.get("type") == "image_url" else None
            url = iu.get("url") if isinstance(iu, dict) else None
            if isinstance(url, str) and url.startswith(BLOB_PREFIX):
                name = url[len(BLOB_PREFIX):]
                new = {"type": "text", "text": "[image no longer available]"}
                if _NAME_RE.match(name):
                    try:
                        raw = (d / "blobs" / name).read_bytes()
                        new = {"type": "image_url", "image_url": {
                            "url": "data:%s;base64,%s" % (_MIME.get(name.rsplit(".", 1)[1], "image/png"),
                                                          base64.b64encode(raw).decode("ascii"))}}
                    except OSError:
                        pass
                if parts is None:
                    parts = list(c)
                parts[k] = new
        if parts is not None:
            if out is None:
                out = list(messages)
            out[i] = dict(m, content=parts)
    return messages if out is None else out


def _gc_blobs(d: Path, snapshot_json: str) -> None:
    bd = d / "blobs"
    if not bd.is_dir():
        return
    used = set(_REF_RE.findall(snapshot_json))                    # only pictures: the run trace keeps its steps' full
    try:
        jr = (d / "session.journal").read_text("utf-8", "ignore")
        used |= set(_REF_RE.findall(jr))
    except OSError:
        pass
    now = time.time()
    for p in bd.iterdir():
        try:
            if p.name not in used and is_picture(p.name) and now - p.stat().st_mtime > BLOB_GC_AGE:
                p.unlink()
        except OSError:
            continue


def _head_of(data: dict, count: int) -> dict:
    h = {k: data.get(k) for k in ("id", "workdir", "title", "created", "updated", "model", "harness", "kind",
                                  "imported", "unfinished", "usage")}
    h["count"] = count
    return h


def read_head(d) -> dict | None:
    """The small listing record of a chat, or None when there is none (an older chat) or it is unreadable."""
    try:
        # written right after each snapshot: a head older than session.json was left by a build that does not write
        # heads (or by a failed write), so it is stale and the caller reads the chat itself
        if os.stat(Path(d) / HEAD).st_mtime_ns < os.stat(Path(d) / "session.json").st_mtime_ns:
            return None
        h = fsio.read_json(Path(d) / HEAD, None)
    except (fsio.CorruptFile, OSError):
        return None
    return h if isinstance(h, dict) and isinstance(h.get("id"), str) and h["id"] else None


# Each message of the user's has an id in memory (m["uid"], agent/core.py). In the files the ids stand beside the
# messages, [[position, id], ...] under IDS: an older version sends the saved messages as they are, and a strict service
# refuses a request with a field it does not know.
IDS = "message_ids"


def _ids_beside(messages: list) -> tuple[list, list]:
    """(messages without ids, [[position, id], ...]); the input is never changed."""
    ids = [[i, m["uid"]] for i, m in enumerate(messages) if isinstance(m, dict) and m.get("uid")]
    if not any(isinstance(m, dict) and "uid" in m for m in messages):
        return messages, ids
    return [{k: v for k, v in m.items() if k != "uid"} if isinstance(m, dict) and "uid" in m else m
            for m in messages], ids


def _ids_back(messages: list, ids) -> list:
    """The inverse. A position that holds no message of the user's is passed over."""
    for x in ids if isinstance(ids, list) else ():
        if isinstance(x, list) and len(x) == 2 and isinstance(x[0], int) and 0 <= x[0] < len(messages) \
                and isinstance(messages[x[0]], dict) and messages[x[0]].get("role") == "user" and x[1]:
            messages[x[0]]["uid"] = str(x[1])
    return messages


def move_ids_out(sessions) -> int:
    """Chats saved by a test build of 0.0.52, with the ids inside their messages, are written anew once. -> how many."""
    n = 0
    for sj in Path(sessions).glob("*/session.json"):
        try:
            if sj.stat().st_mtime < 1797897600:           # 22 Dec 2026: before the first build with ids
                continue
            if not any(b'"uid"' in f.read_bytes() for f in (sj, sj.with_name("session.journal")) if f.is_file()):
                continue
            with fsio.file_lock(sj):
                data = _load(sj)
                if data is None:
                    continue
                inside = lambda ms: any(isinstance(m, dict) and "uid" in m for m in ms or [])     # noqa: E731
                ids = data.pop(IDS, None)
                old = inside(data.get("messages")) or any(inside(r.get("messages")) for r in _records(sj.parent))
                if old and isinstance(data.get("messages"), list):
                    data["messages"] = _ids_back(data["messages"], ids)
                    data = _replay(sj.parent, data)
                    data.pop("_jgen", None)
                    _write_locked(sj.parent, data)
                    _write_locked(sj.parent, data)       # and again: the copy kept as session.json.bak as well
                    n += 1
        except (OSError, TimeoutError):
            continue
    return n


def write_snapshot(d, data: dict) -> None:
    """Write the whole chat. The previous snapshot is kept as ``session.json.bak``; the journal it superseded goes."""
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    with fsio.file_lock(d / "session.json"):
        _write_locked(d, data)


def _write_locked(d: Path, data: dict) -> None:
    sj = d / "session.json"
    gen = uuid.uuid4().hex[:12]
    msgs = data.get("messages")
    slim = data
    if isinstance(msgs, list):
        clean, ids = _ids_beside(externalize(d, msgs))
        slim = dict(data, messages=clean, **{IDS: ids})
    if sj.exists():
        _backup(sj, d / "session.json.bak")
    fsio.atomic_write_json(sj, dict(slim, _jgen=gen), indent=None, default=str, private=True)
    with contextlib.suppress(OSError):
        fsio.atomic_write_json(d / HEAD, _head_of(data, len(msgs) if isinstance(msgs, list) else 0),
                               indent=None, fsync=False, default=str, private=True)
    with _GENS_GUARD:
        _GENS[str(d)] = (_sj_stat(d), gen)
    with contextlib.suppress(OSError):
        os.unlink(d / "session.journal")
    with contextlib.suppress(Exception):
        if (d / "blobs").is_dir():
            _gc_blobs(d, json.dumps(slim.get("messages"), ensure_ascii=False, default=str))


def journal_size(d) -> int:
    try:
        return os.path.getsize(Path(d) / "session.journal")
    except OSError:
        return 0


def _append_line(p: Path, line: str) -> None:
    """Append, whole or not at all: on a full disk what was half written is taken back, so the next try (the same events
    again) does not leave them in the file twice."""
    p.parent.mkdir(parents=True, exist_ok=True)
    raw, size = line.encode("utf-8", "surrogatepass"), None
    try:
        with open(p, "ab") as f:
            size = f.tell()
            if size > 0:
                with open(p, "rb") as r:             # a crash left a torn last line: start a new one
                    r.seek(-1, os.SEEK_END)
                    if r.read(1) != b"\n":
                        raw = b"\n" + raw
            f.write(raw)
            f.flush()                # no fsync per append: the full snapshot at turn end is the durable point
    except OSError:                  # a full disk took part of it: all or nothing, because the caller appends it again
        if size is not None:
            with contextlib.suppress(OSError):
                os.truncate(p, size)
        raise


def append_journal(d, start: int, messages: list, meta: dict) -> None:
    d = Path(d)
    with fsio.file_lock(d / "session.json"):
        clean, ids = _ids_beside(externalize(d, messages))
        rec = {"from": start, "messages": clean, "meta": meta, **({IDS: ids} if ids else {})}
        gen = _gen_of(d)
        if gen:
            rec["gen"] = gen
        _append_line(d / "session.journal", _dumps(rec) + "\n")
        h = read_head(d)
        if h is not None:                              # keep the listing record current without reading the chat
            h.update({k: meta[k] for k in ("title", "updated", "model", "unfinished", "usage") if k in meta})
            h["count"] = start + len(messages)
            with contextlib.suppress(OSError):
                fsio.atomic_write_json(d / HEAD, h, indent=None, fsync=False, default=str, private=True)


def _load(p: Path):
    """The snapshot in p, None when there is no file. A damaged one is set aside, after a second look under the lock
    (another process may have saved a good one meanwhile). One that cannot be opened now (too many open files, a drive
    that is away) is not damaged: OSError, and nothing is touched."""
    def look():
        try:
            data = fsio.read_json(p, None)
        except fsio.CorruptFile as e:
            if isinstance(e.cause, OSError):
                raise e.cause from None
            raise
        if data is not None and not isinstance(data, dict):
            raise fsio.CorruptFile(p, ValueError("not an object"))
        return data
    try:
        return look()
    except fsio.CorruptFile:
        try:
            with fsio.file_lock(p.with_name("session.json"), timeout=5):
                try:
                    return look()
                except fsio.CorruptFile:
                    fsio.quarantine(p)
        except TimeoutError:
            pass
        return None


def _read_snapshot(d: Path):
    data = _load(d / "session.json")
    if data is not None:
        return data, True
    data = _load(d / "session.json.bak")
    if data is not None:
        _restore(d)
    return data, False


def _restore(d: Path) -> bool:
    """The backup becomes ``session.json`` again. Every list and every open looks for that name, so a chat whose
    damaged snapshot was set aside could be read once and then never opened again ("Not found")."""
    sj = d / "session.json"
    try:
        with fsio.file_lock(sj, timeout=5):
            if not sj.exists():
                fsio.atomic_write_bytes(sj, (d / "session.json.bak").read_bytes(), private=True)
                return True
    except (OSError, TimeoutError):
        pass
    return False


def restore_all(root) -> int:
    """At the app's start: chats a build without _restore left with only their backup."""
    try:
        return sum(_restore(b.parent) for b in Path(root).glob("*/session.json.bak")
                   if not (b.parent / "session.json").exists() and _looks_complete(b))
    except OSError:
        return 0


def _records(d: Path) -> list:
    """The journal's records, a torn line (a crash mid-append) left out."""
    try:
        lines = (d / "session.journal").read_bytes().split(b"\n")
    except OSError:
        return []
    out = []
    for raw in lines:
        if raw.strip():
            try:
                rec = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(rec, dict):
                out.append(rec)
    return out


def _replay(d: Path, data: dict) -> dict:
    gen = data.get("_jgen")
    msgs = data.get("messages")
    if not isinstance(msgs, list):
        return data
    for rec in _records(d):
        if rec.get("gen") != gen:
            continue                                  # belongs to another snapshot
        start, new = rec.get("from"), rec.get("messages")
        if not isinstance(start, int) or not isinstance(new, list) or not (0 <= start <= len(msgs)):
            continue
        msgs = msgs[:start] + _ids_back(new, rec.get(IDS))
        if isinstance(rec.get("meta"), dict):
            data.update(rec["meta"])
    data["messages"] = msgs
    return data


def read(d, resolve_blobs: bool = False) -> dict | None:
    """The chat as last saved, or ``None`` when nothing usable exists. A damaged snapshot is quarantined and the
    backup is used; the journal is replayed on top. Images are blob refs unless ``resolve_blobs`` (what goes to a
    model); listings and search keep the refs."""
    d = Path(d)
    data, primary = _read_snapshot(d)
    if data is None:
        return None
    ids = data.pop(IDS, None)
    if isinstance(data.get("messages"), list):
        data["messages"] = _ids_back(data["messages"], ids)
    data = _replay(d, data)
    data.pop("_jgen", None)
    if resolve_blobs and isinstance(data.get("messages"), list):
        data["messages"] = resolve_refs(d, data["messages"])
    return data


def read_path(p, resolve_blobs: bool = False) -> dict | None:
    return read(Path(p).parent, resolve_blobs)


def stamp(d) -> tuple:
    """Cache key for a chat folder's saved state (snapshot and journal)."""
    d = Path(d)
    out = []
    for n in ("session.json", "session.journal"):
        try:
            st = (d / n).stat()
            out.append((st.st_mtime_ns, st.st_size))
        except OSError:
            out.append(None)
    return tuple(out)


def said(d) -> list[str]:
    """Every message of the user and every reply of a chat, from its whole transcript. The saved conversation holds only
    what was said since the last compaction."""
    out = []
    try:
        raw = (Path(d) / "transcript.jsonl").read_bytes()
    except OSError:
        return out
    for ln in raw.split(b"\n"):
        if b'"type": "user"' not in ln and b'"type": "assistant"' not in ln:
            continue                                   # a step: not parsed
        try:
            e = json.loads(ln.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if isinstance(e, dict) and e.get("type") in ("user", "assistant") and isinstance(e.get("text"), str):
            out.append(e["text"])
    return out


class TranscriptLog:
    """What a thread shows, saved as one JSON event per line so a save appends instead of rewriting everything."""

    def __init__(self, d):
        self.dir = Path(d)
        self.path = self.dir / "transcript.jsonl"
        self.state = self.dir / "transcript.state.json"
        self.legacy = self.dir / "transcript.json"
        self._running: bool | None = None
        self.hidden: int | None = None               # bytes at the file's start the thread does not show; None: not known
        self._guard = threading.RLock()

    # -- writing
    @staticmethod
    def _enc(events) -> bytes:
        return "".join(_dumps(e) + "\n" for e in events).encode("utf-8", "surrogatepass")

    def append(self, events: list) -> None:
        if not events:
            return
        with self._guard, fsio.file_lock(self.path):
            if not self.path.exists():                 # first append after the old format: carry the old events over
                old = self._read_legacy()
                if old and old.get("events"):
                    fsio.atomic_write_bytes(self.path, self._enc(old["events"]), private=True)
            _append_line(self.path, self._enc(events).decode("utf-8", "surrogatepass"))

    def rewrite(self, events: list, running: bool, head: bytes | None = None) -> None:
        """Replace what the thread shows (Undo, rewind). A thread that shows only the last part of its chat starts with
        the OLDER line: the part before it stays in the file as it is (head: that part, for a fork's new file). A list
        that lost the line keeps that part too: nothing a person cannot see is ever deleted by a save."""
        with self._guard, fsio.file_lock(self.path):
            if head is None:
                head = self.head(events) or self._not_shown(events)
                self.hidden = len(head)
            fsio.atomic_write_bytes(self.path, head + self._enc(e for e in events if not e.get("older")), private=True)
            self._write_state(running)

    def _not_shown(self, events: list) -> bytes:
        """The hidden part for a list without the OLDER line: b"" when the list is the whole chat (it begins as the file
        does, or `hidden` says the thread shows it all)."""
        if self.hidden == 0 or (not events and self.hidden is None):
            return b""
        try:
            raw = self.path.read_bytes()
        except OSError:
            return b""
        first, e = (self.parse(raw[:raw.find(b"\n") + 1]) or [{}])[0], events[0] if events else {}
        same = first.get("uid") == e.get("uid") if first.get("uid") and e.get("uid") else \
            all(first.get(k) == e.get(k) for k in ("type", "text", "t", "id"))
        return b"" if e and same else raw[:self.hidden if self.hidden is not None else self._cut(raw)]

    def head(self, events: list) -> bytes:
        """The part of the file the thread does not show: up to the place its OLDER line names."""
        at = int((events[0].get("older") if events else 0) or 0)
        if at <= 0:
            return b""
        try:
            with open(self.path, "rb") as f:
                raw = f.read(at)
        except OSError:
            return b""
        return raw if raw.endswith(b"\n") or not raw else raw + b"\n"

    def set_running(self, running: bool) -> None:
        with self._guard, fsio.file_lock(self.path):
            if self._running is None:
                try:
                    self._running = bool((fsio.read_json(self.state, {}) or {}).get("running"))
                except (fsio.CorruptFile, AttributeError):
                    self._running = None
            if self._running is not None and self._running == bool(running):
                return
            self._write_state(running)

    def _write_state(self, running: bool) -> None:
        running = bool(running)
        fsio.atomic_write_json(self.state, {"running": running}, indent=None, private=True)
        self._running = running

    # -- reading
    def _read_events(self) -> list:
        """What the thread shows: all of it, or past TRANSCRIPT_MAX_LINES the last TRANSCRIPT_KEEP_LINES from a message
        of the user's on, after a line that says so. Nothing is deleted or moved for it."""
        try:
            raw = self.path.read_bytes()
        except OSError:
            return []
        at = self._cut(raw)
        if not at:
            return self.parse(raw)
        return [{"type": "status", "text": OLDER, "older": at}, *self.parse(raw[at:])]

    @staticmethod
    def _cut(raw: bytes) -> int:
        """Where the part the thread shows begins: a message that started a turn, never one added while it worked."""
        if raw.count(b"\n") <= TRANSCRIPT_MAX_LINES:
            return 0
        at = len(raw)
        for _ in range(TRANSCRIPT_KEEP_LINES + 1):
            at = raw.rfind(b"\n", 0, at)
        first = at = at + 1

        def starts(a: int, b: int) -> bool:
            return b'"type": "user"' in raw[a:b] and b'"steer": true' not in raw[a:b]
        while at < len(raw):
            end = raw.find(b"\n", at)
            end = len(raw) if end < 0 else end
            if starts(at, end):
                return at
            at = end + 1
        end = first - 1                                      # one turn longer than all that: from its message on
        while end > 0:
            at = raw.rfind(b"\n", 0, end) + 1
            if starts(at, end):
                return at
            end = at - 1
        return first

    @staticmethod
    def parse(raw: bytes) -> list:
        out = []
        for ln in raw.split(b"\n"):
            if not ln.strip():
                continue
            try:
                e = json.loads(ln.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                continue                               # a torn line
            if isinstance(e, dict):
                out.append(e)
        return out

    def _read_legacy(self):
        try:
            d = fsio.read_json(self.legacy, None)
        except fsio.CorruptFile:
            return None
        return d if isinstance(d, dict) else None

    def read(self) -> dict | None:
        if self.path.exists():
            try:
                running = bool((fsio.read_json(self.state, {}) or {}).get("running"))
            except (fsio.CorruptFile, AttributeError):
                running = False
            return {"events": self._read_events(), "running": running}
        old = self._read_legacy()
        if old is None:
            return None
        return {"events": old.get("events") or [], "running": bool(old.get("running"))}
