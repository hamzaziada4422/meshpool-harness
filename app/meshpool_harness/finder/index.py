"""The passages the search reads, kept in one small database on this computer (<data folder>/cache/search.sqlite).

What is in it: every chat (what the person wrote and the replies), the files chats made, and the files added to
projects. What is not: incognito chats, deleted chats, sub-agents' own sessions, and the names or text of files an
incognito chat made. A chat or file that changed is read again; one that is gone leaves the database at once
(`forget_chat`, `forget_files`, called where it is deleted) and its bytes are overwritten.

Reading happens in small steps: `refresh` takes at most `seconds` and does the newest first; the rest goes on in one
slow background thread (`later`). Nothing here calls a model or the network."""
from __future__ import annotations

import contextlib
import json
import os
import re
import sqlite3
import threading
import time
from pathlib import Path

from meshpool_harness.finder import files as F
from meshpool_harness.finder import language as L

VERSION = 5                                # a change in what is stored or how words are read: the database starts again
PASSAGE = 260                              # characters of one passage, about
MOST = 2000                                # passages of one chat or file, about; a longer one gets longer passages
BIG_FILE = 400_000                         # bytes: a larger file is read in the background only
BIG_PDF = 100_000                          # and a PDF over this: it can have hundreds of pages
_SAYS = re.compile("\\w|[\u2600-\u27bf\U0001f000-\U0001faff]")       # a line with a letter, a digit or a picture character
_LOCK = threading.RLock()                  # one writer in this process; sqlite's own lock keeps other processes out
_BUSY = threading.Event()                  # the background thread is at work
_GO = threading.Event()                    # its wait before that is over


def swallowed(exc, where):
    from meshpool_harness.core.swallowed import swallowed as _note
    _note(exc, where)


def file() -> Path:
    from meshpool_harness import config as C
    return C.home() / "cache" / "search.sqlite"


def _open() -> sqlite3.Connection:
    p = file()
    p.parent.mkdir(parents=True, exist_ok=True)
    if not p.exists():
        with contextlib.suppress(OSError):
            os.close(os.open(p, os.O_CREAT | os.O_RDWR, 0o600))         # private from its first byte
    db = sqlite3.connect(str(p), timeout=10, isolation_level=None)
    try:
        db.execute("PRAGMA secure_delete=ON")                           # what is deleted is overwritten
        db.execute("PRAGMA synchronous=NORMAL")
        if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
            db.execute("BEGIN IMMEDIATE")
            if db.execute("PRAGMA user_version").fetchone()[0] != VERSION:
                for t in ("passages", "terms", "docs"):
                    db.execute(f"DROP TABLE IF EXISTS {t}")
                db.execute("CREATE TABLE docs(id INTEGER PRIMARY KEY, key TEXT UNIQUE, stamp TEXT, title TEXT, files TEXT, cut INTEGER)")
                db.execute("CREATE VIRTUAL TABLE passages USING fts5(terms, text UNINDEXED, doc UNINDEXED, ord UNINDEXED,"
                           " role UNINDEXED, tokenize='ascii', detail=none)")          # language.py cuts the words; this must not cut them again
                db.execute("CREATE VIRTUAL TABLE terms USING fts5vocab(passages, 'row')")
                with contextlib.suppress(sqlite3.DatabaseError):        # sqlite before 3.42 has no such option
                    db.execute("INSERT INTO passages(passages, rank) VALUES('secure-delete', 1)")
                db.execute(f"PRAGMA user_version={VERSION}")
            db.execute("COMMIT")
    except BaseException:
        db.close()
        raise
    return db


@contextlib.contextmanager
def database():
    """The open database. A damaged file is thrown away once and made again: it holds nothing that cannot be read again."""
    try:
        db = _open()
        db.execute("SELECT count(*) FROM docs").fetchone()
    except sqlite3.OperationalError:                                    # busy, a full disk, no fts5: the caller falls back
        raise
    except sqlite3.DatabaseError:
        for end in ("", "-journal", "-wal", "-shm"):
            Path(str(file()) + end).unlink(missing_ok=True)
        db = _open()
    try:
        yield db
    finally:
        db.close()


# ---------- cutting text into passages ---------------------------------------------------------------------------------
_COLOURS = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b]*(?:\x07|\x1b\\)|[@-Z\\^_])")          # what a terminal is told, not text
# characters nobody can see: control characters and zero bytes, and marks that turn the direction of what follows
_UNSEEN = dict.fromkeys([*range(32), *range(0x7f, 0xa0), 0xad, 0xfeff, 0xfffd, *range(0x202a, 0x202f), *range(0x2066, 0x206a), *range(0xfff9, 0xfffc)])
_UNSEEN |= {9: " ", 10: "\n", 11: "\n", 12: "\n", 13: "\n", 0x85: "\n", 28: " ", 29: " ", 30: " ", 31: " "}


def clean(text) -> str:
    """The text without anything that cannot be seen."""
    t = str(text or "")
    return (_COLOURS.sub("", t) if "\x1b" in t else t).translate(_UNSEEN)


def _lines(text: str):
    """Plain reading lines of Markdown, tables and extracted files: no marks, one table row a line."""
    from meshpool_harness.ui.agent_api import plain_markdown
    for ln in clean(text).splitlines():
        ln = ln.strip()
        if not ln or ln.startswith("```") or not _SAYS.search(ln):
            continue
        if ln.startswith("|"):
            ln = " · ".join(c.strip() for c in ln.strip("|").split("|") if c.strip())
        ln = plain_markdown(ln)
        if ln:
            yield ln


def cut(parts: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """[(role, text)] -> [(role, passage)]: whole lines together up to PASSAGE characters, never across two messages."""
    parts = [(role, list(_lines(text))) for role, text in parts]
    size = max(PASSAGE, sum(len(ln) + 1 for _, lns in parts for ln in lns) // MOST)
    out = []
    for role, lns in parts:
        cur = ""
        for ln in lns:
            while len(ln) > 3 * size:                                   # one endless line
                k = ln.rfind(" ", size, 2 * size)
                k = k if k > 0 else max((m.end() for m in re.finditer(r"[^\w\s]", ln[size:2 * size])), default=0) + size
                back = 0 if k > size else 40                             # no place to cut: a word on the cut is in both
                k = k if k > size else 2 * size
                out.append((role, (cur + "\n" + ln[:k]).strip()))
                cur, ln = "", ln[k - back:].strip()
            if cur and len(cur) + len(ln) > size:
                out.append((role, cur))
                cur = ""
            cur = f"{cur}\n{ln}" if cur else ln
        if cur:
            out.append((role, cur))
    return out[-(1 << 19):]                                             # the numbers of a document's rows end at 1 << 20


def _words(role: str, text: str) -> str:
    """A message without the notes meshpool adds. Of its line about attached files the names stay: with the folder in it, the name of the
    account or "uploads" found every chat that ever had a file."""
    t = text.split("\n\n\u200b")[0]
    if role == "user":
        from meshpool_harness.chat_rewind import STEER
        from meshpool_harness.ui import message_files as MF
        t = t.removeprefix(STEER).lstrip() if t.startswith(STEER) else t
        if "Attached files (in " in t or "The user's own file" in t:
            t = "\n\n".join(x for x in (MF.without_note(t).strip(), ", ".join(MF.names(t))) if x)
    return t


def _chat_parts(d: dict) -> list[tuple[str, str]]:
    """What the person and the assistant said, in order, without the notes meshpool adds to a message."""
    out = []
    for m in d.get("messages") or []:
        if not isinstance(m, dict) or m.get("role") not in ("user", "assistant"):
            continue
        c = m.get("content")
        if isinstance(c, list):
            c = "\n".join(str(x.get("text") or "") for x in c if isinstance(x, dict))
        if isinstance(c, str) and c.strip() and c != "(no reply)":
            out.append((m["role"], _words(m["role"], c)))
    for e in d.get("events") or []:                                     # chats of other agents keep events, not messages
        if isinstance(e, dict) and e.get("type") in ("user", "assistant") and isinstance(e.get("text"), str):
            out.append((e["type"], _words(e["type"], e["text"])))
    return out


def chat_parts(folder: Path, d: dict) -> list[tuple[str, str]]:
    """What the chat's page shows (transcript.jsonl), in order: `d`, the saved conversation, holds only a summary of the
    beginning once a long chat was shortened. What only `d` has is added: the first messages of a chat too long for its
    transcript, and what was said in the terminal by an older version, also in between."""
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent import compaction as K
    kept = _chat_parts(d)
    try:
        shown = _chat_parts(SS.TranscriptLog(folder).read() or {})
    except OSError:
        shown = []
    if not shown:
        return kept
    there = {t: i for i, (_, t) in reversed(list(enumerate(shown)))}
    more: dict = {}                                            # what only `d` has, by the place on the page it stands before
    at = 0
    for part in kept:
        if part[1] in there:
            at = max(at, there[part[1]] + 1)
        elif not part[1].startswith(K.MARK):
            more.setdefault(at, []).append(part)
    return [p for i in range(len(shown) + 1) for p in (*more.get(i, ()), *shown[i:i + 1])]


def _file_text(p: Path) -> str:
    return F.read(p)[0]


# ---------- writing ------------------------------------------------------------------------------------------------------
def _drop(db, doc: int) -> None:
    db.execute("DELETE FROM passages WHERE rowid >= ? AND rowid < ?", (doc << 20, (doc + 1) << 20))
    db.execute("DELETE FROM docs WHERE id=?", (doc,))


def _put(db, key: str, stamp: str, title: str, parts: list[tuple[str, str]], there: str, files: list | None = None,
         whole: bool = True) -> None:
    """Replace one chat or file. Passage rows are numbered inside their document, so dropping one is a range. `there`:
    the folder or file it was read from; when that was deleted meanwhile, nothing is kept. `whole`: False when only its first part was read."""
    title = " ".join(clean(title).split())
    ps = [("title", title), *cut(parts)]
    rows = [(L.index_terms(re.sub(r"[_\-.]+", " ", t) + " " + t if r == "title" else t), t, r) for r, t in ps]    # before the write lock
    with _LOCK:
        if os.path.exists(there):
            _write(db, key, stamp, title, rows, files, whole)


def _write(db, key: str, stamp: str, title: str, rows: list, files: list | None, whole: bool = True) -> None:
    db.execute("BEGIN IMMEDIATE")
    try:
        old = db.execute("SELECT id FROM docs WHERE key=?", (key,)).fetchone()
        if old:
            _drop(db, old[0])
        doc = db.execute("INSERT INTO docs(key, stamp, title, files, cut) VALUES(?,?,?,?,?)",
                         (key, stamp, title, json.dumps(files or [], ensure_ascii=False), int(not whole))).lastrowid
        db.executemany("INSERT INTO passages(rowid, terms, text, doc, ord, role) VALUES(?,?,?,?,?,?)",
                       [((doc << 20) + i, terms, t, doc, i, r) for i, (terms, t, r) in enumerate(rows)])
        db.execute("COMMIT")
    except BaseException:
        db.execute("ROLLBACK")
        raise


def _forget(keys: list[str]) -> None:
    if not file().exists():
        return
    try:
        with _LOCK, database() as db:
            db.execute("BEGIN IMMEDIATE")
            for k in keys:
                for (doc,) in db.execute("SELECT id FROM docs WHERE key=?", (k,)).fetchall():
                    _drop(db, doc)
            db.execute("COMMIT")
    except (sqlite3.Error, OSError) as e:
        swallowed(e, "finder.forget")


def forget_chat(sid: str) -> None:
    """A chat was deleted for good: its words leave, and the files only it made (they are found again if they are still
    someone's)."""
    if not file().exists():
        return
    try:
        with _LOCK, database() as db:
            r = db.execute("SELECT files FROM docs WHERE key=?", ("c:" + sid,)).fetchone()
        _forget(["c:" + sid] + [file_key(root, rel) for root, rel in (json.loads(r[0]) if r else [])])
    except (sqlite3.Error, OSError, ValueError) as e:
        swallowed(e, "finder.forget_chat")


def forget_files(pid: str, names: list[str]) -> None:
    """These files were taken out of a project, or the project was deleted."""
    _forget([f"k:{pid}/{n}" for n in names])


def file_key(root: str, rel: str) -> str:
    return "f:" + os.path.normpath(os.path.join(str(root), str(rel)))


# ---------- what there is to read ---------------------------------------------------------------------------------------
def _chat_stamp(sessions: str, sid: str, title: str) -> str:
    """Changes with the messages (session_store.stamp), with what the page shows and with what an Undo did to the files."""
    d = f"{sessions}{os.sep}{sid}{os.sep}"
    return "|".join((_stat(d + "session.json"), _stat(d + "session.journal"), _stat(d + "transcript.jsonl"),
                     _stat(f"{d}checkpoints{os.sep}turns.json"), title))


def _stat(p: str) -> str:
    try:
        st = os.stat(p)
        return f"{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        return ""


def _todo(db, rows: list[dict], sessions: Path) -> tuple[list, list]:
    """(what must be read, newest first; the keys that are gone). Only looks at dates and sizes."""
    have = {k: (s, f) for k, s, f in db.execute("SELECT key, stamp, files FROM docs")}
    todo, seen, files = [], set(), {}
    for r in rows:                                                      # newest first already
        k, st = "c:" + r["id"], _chat_stamp(str(sessions), r["id"], r["title"])
        seen.add(k)
        old = have.get(k)
        if not old or old[0] != st:
            todo.append(("chat", k, st, r))
        for root, rel in json.loads(old[1]) if old else []:
            files.setdefault(file_key(root, rel), rel)
    from meshpool_harness import project_store as PS
    for p in PS.list_projects():
        d = PS.root() / p["id"]
        for name in PS._index(d):
            fp = str(d / "knowledge" / name)
            st, k = _stat(fp), f"k:{p['id']}/{name}"
            if st:
                seen.add(k)
                if k not in have or have[k][0] != st:
                    todo.append(("file", k, st, fp))
    for k, rel in files.items():
        st = _stat(k[2:])
        if st:
            seen.add(k)
            if k not in have or have[k][0] != st:
                todo.append(("file", k, st, k[2:]))
    return todo, [k for k in have if k not in seen]


def _read_one(db, job: tuple, sessions: Path) -> list[tuple]:
    """Read one chat or file into the database. A chat gives the files it made as further work."""
    kind, key, st, what = job
    if kind == "file":
        try:
            text, whole = F.read(Path(what))
        except Exception as e:  # noqa: BLE001 - a file that cannot be read is still found by its name
            swallowed(e, "finder.read_file")
            text, whole = "", True
        _put(db, key, st, Path(what).name, [("file", text)], what, whole=whole)
        return []
    from meshpool_harness import session_store as SS
    from meshpool_harness.ui import hub
    d = SS.read(sessions / what["id"])
    if not isinstance(d, dict):
        d = {}
    made = [[what["workdir"], f["path"]] for f in hub._session_files(what)]
    _put(db, key, st, what["title"], chat_parts(sessions / what["id"], d), str(sessions / what["id"]), made)
    return [("file", file_key(*m), s, file_key(*m)[2:]) for m in made if (s := _stat(file_key(*m)[2:]))]


def _heavy(job: tuple) -> bool:
    return job[0] == "file" and int(job[2].rpartition(":")[2] or 0) > (BIG_PDF if job[3].lower().endswith(".pdf") else BIG_FILE)


def refresh(rows: list[dict], sessions: Path, seconds: float = 0.8) -> int:
    """Bring the database up to date, for at most about `seconds`. Returns how many chats and files are still to be
    read; those go on in the background."""
    with database() as db:
        if _BUSY.is_set() and _GO.is_set() and db.execute("SELECT count(*) FROM docs").fetchone()[0] > 100:
            seconds *= 0.2                                              # the background is at it, and there is enough to show
        todo, gone = _todo(db, rows, sessions)
        if gone:
            with _LOCK:
                db.execute("BEGIN IMMEDIATE")
                for k in gone:
                    for (doc,) in db.execute("SELECT id FROM docs WHERE key=?", (k,)).fetchall():
                        _drop(db, doc)
                db.execute("COMMIT")
        left = _work(db, todo, sessions, time.monotonic() + seconds)
    if left:
        later(0.5, rows)
    return len(left)


def _work(db, todo: list, sessions: Path, end: float) -> list:
    done, left, i = set(), [], 0
    todo = list(todo)
    while i < len(todo):
        if time.monotonic() > end:
            return left + todo[i:]
        job = todo[i]
        i += 1
        if job[1] in done:
            continue
        if _heavy(job):
            left.append(job)
            continue
        done.add(job[1])
        more = [j for j in _read_one(db, job, sessions)
                if (db.execute("SELECT stamp FROM docs WHERE key=?", (j[1],)).fetchone() or [""])[0] != j[2]]
        todo[i:i] = more                                                # a chat's files right after it
    return left


# ---------- in the background ----------------------------------------------------------------------------------------------
def listing() -> list[dict]:
    """Every chat the search may read, newest first."""
    from meshpool_harness.ui import agent_api as A
    return [r for r in A.listing() if not A.read_meta(r["id"]).get("incognito")]


def later(wait: float = 0.0, rows: list[dict] | None = None) -> None:
    """Read what is left, one chat or file at a time with a rest after each, so the app stays quick meanwhile. One
    thread at most; a search does not wait for the one that starts late. `rows`: the chat list, when the caller has it."""
    if _BUSY.is_set():
        if wait < 2:
            _GO.set()
        return
    _BUSY.set()
    _GO.clear()
    from meshpool_harness.ui import agent_api as A
    threading.Thread(target=_loop, args=(wait, A.SESSIONS, rows), daemon=True, name="meshpool-search-index").start()


def _loop(wait: float, sessions: Path, rows: list[dict] | None) -> None:
    try:
        _GO.wait(wait)
        _GO.set()                                                       # at work: a search leaves the reading to it
        from meshpool_harness import lowpri
        from meshpool_harness.ui import agent_api as A
        with lowpri.background():
            if A.SESSIONS != sessions:                                  # another data folder meanwhile (tests)
                return
            with database() as db:
                todo, _ = _todo(db, listing() if rows is None else rows, sessions)
                while todo and A.SESSIONS == sessions:
                    job = todo.pop(0)
                    t0 = time.monotonic()
                    more = _read_one(db, job, sessions)
                    todo[:0] = [j for j in more
                                if (db.execute("SELECT stamp FROM docs WHERE key=?", (j[1],)).fetchone() or [""])[0] != j[2]]
                    time.sleep(min(1.0, 0.005 + 1.5 * (time.monotonic() - t0)))      # at most 40% of one core
    except Exception as e:  # noqa: BLE001 - the next search goes on from here
        swallowed(e, "finder.background")
    finally:
        _BUSY.clear()


def last_reply(key: str) -> str:
    """How a chat ended: its last message from the assistant, "" when there is none."""
    with database() as db:
        r = db.execute("SELECT id FROM docs WHERE key=?", (key,)).fetchone()
        if not r:
            return ""
        rows = db.execute("SELECT role, text FROM passages WHERE rowid >= ? AND rowid < ? ORDER BY rowid DESC LIMIT 12",
                          (r[0] << 20, (r[0] + 1) << 20)).fetchall()
    out = []
    for role, text in rows:                                             # the last run of passages one reply was cut into
        if role == "assistant":
            out.append(text)
        elif out:
            break
    return "\n".join(reversed(out))
