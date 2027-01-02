"""Projects: a name, instructions, knowledge files and a memory of their own, plus an optional linked folder or GitHub
repository. A chat can belong to one project (or to none). See docs/plan/UX_V2.md.

On disk, under the Meshpool data folder (C.home()):

  projects/<pid>/project.json      {id, name, description, created, updated, link, legacy_path}
  projects/<pid>/instructions.md   what the user wants for every chat in the project
  projects/<pid>/memory.md         what agents learned in the project, one fact per line
  projects/<pid>/knowledge/<file>  the user's files (copies; the originals stay where they are)
  projects/<pid>/knowledge/.index.json   text cache: per file size, hash, text length and the chunks used for recall
  projects/.migrated.json          folders already turned into projects (see migrate)
  chats/<id>/                      the private working folder of a chat that has no linked folder
  chats/<id>/.project              the project id of such a chat (so a project note lands in the right memory)

Nothing here ever writes to projects.json or memory/projects/*.md, so the old app version keeps working on the same
data folder: delete projects/ to roll back.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import shutil
import threading
import time
import unicodedata
import uuid
from pathlib import Path
from urllib.parse import unquote

from meshpool_harness import config as C
from meshpool_harness import fsio
from meshpool_harness.said import fields, say


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


ID_RX = re.compile(r"p_[0-9a-f]{10}")
NAME_MAX, DESC_MAX, INSTR_MAX = 80, 400, 8000
FILE_MAX = 25 * 1024 * 1024               # one knowledge file
PROJECT_FILES_MAX = 60
MEM_MAX = 6000                           # characters of project memory kept
CHUNK = 1200
CTX_FILES = 6000                          # characters of knowledge text put into a chat's first message
CTX_WHOLE = 1500                          # a file this small goes in whole

class _XLock:
    """The project store's lock: re-entrant inside a thread, and held across processes (the app, a second window, the
    assistant's tools) on a lock file in the data folder (M20-05)."""

    def __init__(self):
        self._r = threading.RLock()
        self._depth = 0
        self._cm = None

    def __enter__(self):
        self._r.acquire()
        try:
            if self._depth == 0:
                self._cm = fsio.file_lock(root() / ".store")
                self._cm.__enter__()
            self._depth += 1
        except BaseException:
            self._r.release()
            raise
        return self

    def __exit__(self, *exc):
        self._depth -= 1
        try:
            if self._depth == 0:
                cm, self._cm = self._cm, None
                cm.__exit__(*exc)
        finally:
            self._r.release()


_LOCK = _XLock()


# ---------- paths ----------------------------------------------------------------------------------------------------
def root() -> Path:
    return C.home() / "projects"


def chats_root() -> Path:
    return C.home() / "chats"


def _dir(pid: str) -> Path:
    if not isinstance(pid, str) or not ID_RX.fullmatch(pid):
        raise ValueError("That project does not exist.")
    return root() / pid


def _exists(pid: str) -> Path:
    d = _dir(pid)
    if not (d / "project.json").is_file():
        raise KeyError("That project does not exist.")
    return d


def _read(p: Path) -> str:
    try:
        return p.read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""


def _write(p: Path, text: str) -> None:
    fsio.atomic_write_text(p, text, private=True)


def _meta(d: Path) -> dict:
    try:
        m = json.loads((d / "project.json").read_text(encoding="utf-8"))
        return m if isinstance(m, dict) else {}
    except (OSError, ValueError):
        return {}


def _meta_rw(d: Path) -> dict:
    """The project's record for a change: a damaged one raises instead of reading as empty, so a save never replaces a
    project with a stub."""
    try:
        m = fsio.read_json(d / "project.json", default={})
    except fsio.CorruptFile as e:
        raise ValueError("This project's file is damaged, so it was not changed. Restore project.json from a backup.") from e
    return m if isinstance(m, dict) else {}


def _save_meta(d: Path, m: dict) -> None:
    _write(d / "project.json", json.dumps(m, indent=1))


# ---------- projects -------------------------------------------------------------------------------------------------
def _clean_link(link) -> dict | None:
    if not link:
        return None
    if not isinstance(link, dict):
        raise ValueError("A link needs a folder or a repository.")
    path = str(link.get("path") or "").strip().strip('"')
    if not path or not Path(path).expanduser().is_dir():
        raise ValueError("That folder was not found. Pick a folder that exists on this computer.")
    kind = "github" if link.get("type") == "github" or link.get("repo") else "folder"
    out = {"type": kind, "path": str(Path(path).expanduser().resolve())}
    if kind == "github":
        out["repo"] = str(link.get("repo") or "")[:200]
        out["branch"] = str(link.get("branch") or "")[:200]
    return out


def _summary(d: Path, m: dict) -> dict:
    link = m.get("link")
    if link and not Path(link.get("path", "")).is_dir():
        link = dict(link, missing=True)
    idx = _index(d)
    return {"id": m["id"], "name": m.get("name", "Untitled"), "description": m.get("description", ""),
            "created": m.get("created", 0), "updated": m.get("updated", 0), "link": link,
            "has_instructions": bool(_read(d / "instructions.md").strip()), "knowledge_count": len(idx),
            "memory_count": len([l for l in _read(d / "memory.md").splitlines() if l.strip() and not l.startswith("#")]),
            "legacy_path": m.get("legacy_path", ""), "pinned": bool(m.get("pinned")),
            "no_internet": bool(m.get("no_internet"))}


def list_projects() -> list[dict]:
    out = []
    try:
        dirs = [p for p in root().iterdir() if p.is_dir() and ID_RX.fullmatch(p.name)]
    except OSError:
        dirs = []
    for d in dirs:
        m = _meta(d)
        if m.get("id") == d.name:
            out.append(_summary(d, m))
    return sorted(out, key=lambda r: -float(r.get("updated") or 0))


def linked_paths() -> list[str]:
    """The folders projects are linked to, from project.json alone (list_projects also reads every project's
    knowledge index, which a file-browsing request must not do each time)."""
    out = []
    try:
        dirs = [p for p in root().iterdir() if p.is_dir() and ID_RX.fullmatch(p.name)]
    except OSError:
        return out
    for d in dirs:
        link = _meta(d).get("link")
        if isinstance(link, dict) and link.get("path"):
            out.append(str(link["path"]))
    return out


def create(name: str, description: str = "", instructions: str = "", link=None, legacy_path: str = "") -> dict:
    name = " ".join((name or "").split())[:NAME_MAX]
    if not name:
        raise ValueError("Give the project a name.")
    link = _clean_link(link)
    with _LOCK:
        pid = "p_" + uuid.uuid4().hex[:10]
        d = _dir(pid)
        now = time.time()
        _save_meta(d, {"id": pid, "name": name, "description": (description or "").strip()[:DESC_MAX], "created": now,
                       "updated": now, "link": link, "legacy_path": legacy_path})
        if instructions.strip():
            _write(d / "instructions.md", instructions.strip()[:INSTR_MAX] + "\n")
        return detail(pid)


def for_folder(path: str, name: str = "") -> dict:
    """The project linked to this folder, made (and pinned, so it shows in the sidebar) when there is none. A folder
    picked in onboarding or with the sidebar's "Add a folder" becomes a project: new chats in it work in the folder
    itself, not in a private chat folder."""
    link = _clean_link({"type": "folder", "path": path})
    with _LOCK:
        try:
            dirs = [p for p in root().iterdir() if p.is_dir() and ID_RX.fullmatch(p.name)]
        except OSError:
            dirs = []
        for d in dirs:
            m = _meta(d)
            got = m.get("link")
            if m.get("id") == d.name and isinstance(got, dict) and got.get("path") == link["path"]:
                return update(d.name, pinned=True)
        made = create(name or Path(link["path"]).name or link["path"], link=link)
        return update(made["id"], pinned=True)


def detail(pid: str) -> dict:
    d = _exists(pid)
    m = _meta(d)
    out = _summary(d, m)
    out["instructions"] = _read(d / "instructions.md").strip()
    out["memory"] = memory(pid)
    out["knowledge"] = knowledge_list(pid)
    return out


def update(pid: str, **kw) -> dict:
    with _LOCK:
        d = _exists(pid)
        m = _meta_rw(d)
        if "name" in kw and kw["name"] is not None:
            nm = " ".join(str(kw["name"]).split())[:NAME_MAX]
            if not nm:
                raise ValueError("Give the project a name.")
            m["name"] = nm
        if kw.get("description") is not None:
            m["description"] = str(kw["description"]).strip()[:DESC_MAX]
        if "link" in kw:                                  # {} or None unlinks
            m["link"] = _clean_link(kw["link"])
        if kw.get("instructions") is not None:
            _write(d / "instructions.md", str(kw["instructions"]).strip()[:INSTR_MAX] + "\n")
        if kw.get("no_internet") is not None:             # "No internet in this project": new chats start with it off
            m["no_internet"] = bool(kw["no_internet"])
        if kw.get("pinned") is not None:                  # pinning is not activity: the date stays
            m["pinned"] = bool(kw["pinned"])
        else:
            m["updated"] = time.time()
        _save_meta(d, m)
        return detail(pid)


def unlink_folder(path: str) -> list[dict]:
    """No project works in this folder any more. Those that did with their link, to put back on Undo."""
    with _LOCK:
        got = [{"id": p["id"], "link": p["link"]} for p in list_projects() if (p.get("link") or {}).get("path") == path]
        for r in got:
            update(r["id"], link=None)
    return got


def delete(pid: str) -> None:
    """Remove the project and what it holds. Its chats stay, as plain chats. A linked folder is never touched."""
    with _LOCK:
        d = _exists(pid)
        try:
            from meshpool_harness import memstore as MS
            MS.on_project_deleted(pid)                  # its facts are archived, never lost with the project
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "project_store.delete")
        names = list(_index(d))
        shutil.rmtree(d, ignore_errors=True)
    _forget_text(pid, names)


def get_meta(pid: str) -> dict:
    try:
        return _meta(_exists(pid))
    except (KeyError, ValueError):
        return {}


def find(name: str) -> str:
    """The id of the project someone means by its id or, when one project only has it, by its name."""
    if get_meta(name):
        return name
    def plain(x):
        return " ".join(unicodedata.normalize("NFC", str(x or "")).casefold().split())
    ids = [p["id"] for p in list_projects() if plain(name) and plain(p.get("name")) == plain(name)]
    if len(ids) > 1:
        raise ValueError(f"{len(ids)} projects are called {name}: {', '.join(ids)}. Use the id of the one you mean.")
    if not ids:
        raise ValueError(f"No project called {name}. `meshpool projects list` shows them.")
    return ids[0]


def touch(pid: str) -> None:
    try:
        with _LOCK:
            d = _exists(pid)
            m = _meta_rw(d)
            m["updated"] = time.time()
            _save_meta(d, m)
    except (KeyError, ValueError, OSError):
        pass


def legacy_map() -> dict:
    """{linked folder path: project id}: how chats made before projects existed find their project."""
    return link_index()[0]


def _record(raw: bytes) -> dict:
    try:
        m = json.loads(raw.decode("utf-8"))
    except ValueError:
        return {}
    return m if isinstance(m, dict) else {}


def link_index() -> tuple[dict, set]:
    """(legacy_map(), the ids of the projects that exist), from project.json alone. The sidebar asks every few
    seconds; it used to build both from list_projects, which reads four files of every project, twice per call. Each
    project.json's parse is kept while the file is unchanged."""
    try:
        dirs = [p for p in root().iterdir() if ID_RX.fullmatch(p.name) and p.is_dir()]
    except OSError:
        dirs = []
    rows = []
    for d in dirs:
        m = fsio.parse_cached(d / "project.json", _record, "project-json", missing={})
        if m.get("id") == d.name:
            rows.append(m)
    rows.sort(key=lambda m: -float(m.get("updated") or 0))
    out: dict = {}
    for m in rows:
        link = m.get("link")
        for k in (m.get("legacy_path", ""), link.get("path", "") if isinstance(link, dict) else ""):
            if k:
                out.setdefault(k, m["id"])
    return out, {m["id"] for m in rows}


# ---------- memory ---------------------------------------------------------------------------------------------------
def memory(pid: str) -> str:
    from meshpool_harness import memstore as MS
    _exists(pid)
    return MS.text(f"project:{pid}")


def memory_set(pid: str, text: str) -> str:
    from meshpool_harness import memstore as MS
    with _LOCK:
        _exists(pid)
        MS.replace_scope_text(f"project:{pid}", text)
        touch(pid)
        return memory(pid)


def memory_add(pid: str, note: str) -> str:
    from meshpool_harness import assistant as AS
    from meshpool_harness import memstore as MS
    note = " ".join((note or "").split())
    if not note:
        raise ValueError("A project note needs the note.")
    if AS.BAD.search(note):
        raise ValueError("Memory does not store secrets or instructions about the system.")
    with _LOCK:
        _exists(pid)
        f, made = MS.add(note[:400], scope=f"project:{pid}", source={"type": "chat"}, check=False)
        if made:
            touch(pid)
    return "Saved to this project's memory." if made else "Already in this project's memory."


def memory_clear(pid: str) -> None:
    memory_set(pid, "")


# ---------- knowledge ------------------------------------------------------------------------------------------------
TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".xml", ".html", ".htm", ".py",
            ".js", ".ts", ".tsx", ".jsx", ".css", ".sql", ".sh", ".toml", ".ini", ".cfg", ".log", ".rst", ".tex", ".java",
            ".c", ".h", ".cpp", ".go", ".rs", ".rb", ".php", ".swift", ".kt", ".srt", ".vtt", ".jsonl"}


def _kdir(pid: str) -> Path:
    return _exists(pid) / "knowledge"


_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


def _safe_name(name: str) -> str:
    n = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", Path(name or "file").name).rstrip(". ")
    if n in (".", ".."):
        n = ""
    if n.partition(".")[0].lower() in _RESERVED:           # CON, NUL, PRN ... cannot be file names on Windows
        n = "_" + n
    if len(n) > 120:                                       # keep the extension, cut the middle
        stem, dot, ext = n.rpartition(".")
        n = (stem[:100] + dot + ext[:15]) if dot and len(ext) <= 15 and stem else n[:120]
    return fsio.cut_name(n or "file")


def _stored_name(idx: dict, name: str) -> str:
    """The name a project file is kept under: the exact name when the project has it (an older version kept names of
    up to 255 bytes), else the name a new file gets."""
    return name if name in idx else _safe_name(name)


def _index(d: Path) -> dict:
    try:
        return json.loads((d / "knowledge" / ".index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _text_of(p: Path) -> str:
    return _words_of(p)[0]


def _words_of(p: Path) -> tuple[str, str]:
    """(the words of a file, for recall; why there are none). An answer that says a file cannot be read (Unread) is
    never stored as if the file said it."""
    try:
        from meshpool_harness import docread
        if p.suffix.lower() in TEXT_EXT:
            with open(p, "rb") as fh:
                raw = fh.read(1_600_004)
            text = docread.decode_text(raw, cut=len(raw) > 1_600_000).replace("\0", "")[:400_000]
            return (text, "") if text.strip() else ("", docread.MORE.nothing(p))
        if docread.is_document(p):
            text = docread.extract(p, max_chars=400_000)
            return ("", text) if isinstance(text, docread.Unread) else (str(text or ""), "")
        from meshpool_harness.transcribe import is_media
        if docread.is_image(p) or is_media(p):
            return "", ""
        if docread.MORE.is_binary(docread.MORE.head_of(p), p.name):
            return "", docread.MORE.cannot(p)
        return str(docread.extract(p, max_chars=400_000) or ""), ""        # text with an ending nobody listed
    except Exception:  # noqa: BLE001 - a file that cannot be read is still kept, just without recall text
        return "", ""


def _chunks(text: str) -> list[str]:
    text = re.sub(r"[ \t]+", " ", text or "").strip()
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if len(cur) + len(para) > CHUNK and cur:
            out.append(cur.strip())
            cur = ""
        while len(para) > CHUNK:
            out.append(para[:CHUNK])
            para = para[CHUNK:]
        cur += para + "\n\n"
    if cur.strip():
        out.append(cur.strip())
    return out


def knowledge_list(pid: str) -> list[dict]:
    d = _exists(pid)
    idx = _index(d)
    rows = []
    for name, e in sorted(idx.items(), key=lambda kv: kv[0].lower()):
        if (d / "knowledge" / name).is_file():
            rows.append({"name": name, "size": e.get("size", 0), "added": e.get("added", 0), "text_chars": e.get("chars", 0),
                         "readable": bool(e.get("chars")), "why": e.get("why", ""), **({"why_say": e["why_say"]} if e.get("why_say") else {})})
    return rows


def _entry(data: bytes, text: str, why: str = "") -> dict:
    return {"size": len(data), "hash": hashlib.sha1(data).hexdigest()[:16], "added": time.time(),
            "chars": len(text), "chunks": _chunks(text)[:200], "head": " ".join(text[:240].split()), **(fields("why", why) if why else {})}


def of_knowledge(path: str) -> str:
    """The project id when `path` is a project's own files folder, else "". Search opens a project's file from there."""
    try:
        p = Path(path).expanduser().resolve()
        return p.parent.name if p.name == "knowledge" and ID_RX.fullmatch(p.parent.name) and p.parent.parent == root().resolve() else ""
    except OSError:
        return ""


def knowledge_edited(folder: str, name: str) -> None:
    """A project's file was changed in the app's editor: the text its chats are given follows."""
    pid = of_knowledge(folder)
    if not pid:
        return
    with _LOCK:
        d = _exists(pid)
        idx, p = _index(d), d / "knowledge" / name
        if name in idx and p.is_file():
            idx[name] = _entry(p.read_bytes(), *_words_of(p)) | {"added": idx[name].get("added", 0)}
            _write(d / "knowledge" / ".index.json", json.dumps(idx))


def _forget_text(pid: str, names: list) -> None:
    """The search on this computer (finder/) lets go of these files' words at once."""
    try:
        from meshpool_harness.finder import index as FI
        FI.forget_files(pid, names)
    except Exception as _e:  # noqa: BLE001 - the next search drops them too
        swallowed(_e, "project_store._forget_text")


def knowledge_add(pid: str, name: str, data: bytes) -> dict:
    if len(data) > FILE_MAX:
        raise ValueError(say("read.project_size", f"Knowledge files can be up to {FILE_MAX // (1024 * 1024)} MB.", n=FILE_MAX // (1024 * 1024)))
    if not data:
        raise ValueError(say("read.project_empty", "That file is empty."))
    with _LOCK:
        d = _exists(pid)
        k = d / "knowledge"
        idx = _index(d)
        name = _stored_name(idx, name)
        if name == ".index.json":
            name = "index.json"
        if name not in idx and len(idx) >= PROJECT_FILES_MAX:
            raise ValueError(say("read.project_full", f"A project holds up to {PROJECT_FILES_MAX} files. Remove one first.", n=PROJECT_FILES_MAX))
        k.mkdir(parents=True, exist_ok=True)
        p = k / name
        fsio.atomic_write_bytes(p, data, private=True)
        text, why = _words_of(p)
        was = (idx.get(name) or {}).get("hash")
        idx[name] = _entry(data, text, why)
        _write(k / ".index.json", json.dumps(idx))
        touch(pid)
        return {"name": name, "size": len(data), "readable": bool(text), "text_chars": len(text),
                **({"replaced": True} if was and was != idx[name]["hash"] else {})}        # another paper stood under this name


def knowledge_remove(pid: str, name: str) -> None:
    with _LOCK:
        d = _exists(pid)
        idx = _index(d)
        name = _stored_name(idx, name)
        idx.pop(name, None)
        try:
            (d / "knowledge" / name).unlink()
        except OSError:
            pass
        if (d / "knowledge").is_dir():
            _write(d / "knowledge" / ".index.json", json.dumps(idx))
        touch(pid)
    _forget_text(pid, [name])


def knowledge_path(pid: str, name: str) -> Path:
    p = _kdir(pid) / _stored_name(_index(_exists(pid)), name)
    if not p.is_file():
        raise KeyError("That file is not in the project.")
    return p


def _scores(task: str, passages: list[str]) -> list[tuple[float, int]]:
    """How much of the question each passage has: (weight, number of its words). Words of every script, by their stems (finder/language.py); a word that
    few passages have says more than one that stands in all of them."""
    from meshpool_harness.finder import language as L
    asked = list(dict.fromkeys(frozenset(L.forms(w)) for w in L.words(task or "", asked=True) if not L.small(w)))
    met: dict[str, frozenset] = {}                         # a piece of text between two spaces -> the asked words it has
    found = []
    for c in passages:
        has: set = set()
        for t in set(c.split()) if asked else ():
            if t not in met:
                stems = {f for w in L.words(t) for f in L.forms(w)}
                met[t] = frozenset(k for k, forms in enumerate(asked) if forms & stems)
            has |= met[t]
        found.append(has)
    n = [sum(k in has for has in found) for k in range(len(asked))]
    return [(sum(math.log((len(passages) + 1) / n[k]) for k in sorted(has)), len(has)) for has in found]


def knowledge_context(pid: str, task: str = "", at: dict | None = None) -> str:
    """The knowledge part of a chat's first message: the file list with a line each, small files whole, and for
    larger ones the passages that match the task. Deterministic for the same task (no clocks, sorted names).
    at: {name: the path of this chat's copy} (chat_files)."""
    d = _exists(pid)
    idx = _index(d)
    names = [n for n in sorted(idx, key=str.lower) if (d / "knowledge" / n).is_file()]
    if not names:
        return ""
    at = at or {}
    lines = ["Files in this project's knowledge (the user added them for every chat here)"
             + (". The whole file opens at the path behind its name:" if at else ":")]
    for n in names:
        e = idx[n]
        lines.append(f"- {n}" + (f" ({at[n]})" if n in at else "") + (f": {e['head']}" if e.get("head") else " (no text could be read from it)"))
    small = {n for n in names if 0 < idx[n].get("chars", 0) <= CTX_WHOLE}
    pool = [(n, i, c) for n in names for i, c in enumerate(["\n\n".join(idx[n].get("chunks") or [])] if n in small else idx[n].get("chunks") or [])]
    score, words = zip(*_scores(task, [c for _, _, c in pool])) if pool else ((), ())
    big = [k for k, x in enumerate(pool) if x[0] not in small]
    hits = [k for k in big if score[k] > 0]
    whole = sorted((k for k in range(len(pool)) if pool[k][0] in small), key=lambda k: (-score[k], k))
    left, used = CTX_FILES, {}

    def take(k: int, room: int) -> None:
        nonlocal left
        used[k] = pool[k][2][:room]
        left -= len(used[k])
    # small files whole. While a larger one has an answer too, its best passage keeps its room, and small files with less than
    # half as many words of the question as that one take half of the room at most
    most, best = max((words[k] for k in hits), default=0), max((score[k], len(pool[k][2])) for k in hits)[1] if hits else 0
    for k in whole:
        if left > 0 and (not hits or CTX_FILES - left + len(pool[k][2]) <= (CTX_FILES - best if 2 * words[k] >= most else CTX_FILES // 2)):
            take(k, left)
    hits = hits or big[:2]
    had: dict[str, int] = {}
    while hits and left >= 200:                            # the best passage first; each one a file has given makes its next count less
        k = max(hits, key=lambda k: (score[k] / (1 + had.get(pool[k][0], 0)), -k))
        hits.remove(k)
        had[pool[k][0]] = had.get(pool[k][0], 0) + 1
        take(k, left)
    for k in whole:
        if left > 0 and k not in used:
            take(k, left)
    if out := [pool[k][0] for k in sorted(whole) if k not in used]:
        lines.append("There was no room here for the text of: " + ", ".join(out))
    body = [f"[{pool[k][0]}" + ("" if pool[k][0] in small else f", passage {pool[k][1] + 1}") + f"]\n{used[k]}"
            for k in sorted(used, key=lambda k: (pool[k][0] not in small, k))]
    return "\n".join(lines) + ("\n\n" + "\n\n".join(body) if body else "")


# ---------- the text a project adds to a chat's first message ----------------------------------------------------------
def context_parts(pid: str, task: str = "", instructions_on: bool = True, memory_on: bool = True,
                  exclude=(), at: dict | None = None) -> tuple[str, str]:
    """(instructions, background): the user's directions for this project, and the data (memory and knowledge) the
    app puts inside the memory fence. Both may be empty. at: where this chat's copies of the files are."""
    try:
        d = _exists(pid)
    except (KeyError, ValueError):
        return "", ""
    m = _meta(d)
    head = f"This chat is in the project \"{m.get('name', '')}\"."
    if m.get("description"):
        head += " " + m["description"].strip()
    ins = _read(d / "instructions.md").strip() if instructions_on else ""
    text = head
    if ins:
        text += ("\nThe user's instructions for every chat in this project (follow them; where they differ from the "
                 "general instructions, these win):\n" + ins[:INSTR_MAX])
    back = []
    from meshpool_harness import memstore as MS
    mem = MS.project_text(pid, exclude) if memory_on else ""
    if mem:
        back.append("About this project:\n" + mem[-2500:])
    k = knowledge_context(pid, task, at)
    if k:
        back.append(k)
    return text, "\n\n".join(back)


def rules_note(pid: str, on: bool, had: list | None, n: int) -> tuple[str, list, bool]:
    """(what to tell a chat already begun about the instructions of its project, what to keep of it, whether the chat knows
    nothing of this project). had: [[the number of messages before the one that brought them, project, mark of the
    instructions]], None for a chat from before this was kept: nobody knows what it was given, so nothing is said. What a
    message that was taken back said is not known any more."""
    try:
        ins = _read(_exists(pid) / "instructions.md").strip()[:INSTR_MAX] if pid and on else ""
    except (KeyError, ValueError):
        pid, ins = "", ""
    now = [pid, hashlib.sha1(ins.encode()).hexdigest()[:16] if ins else ""]
    kept = [x for x in had or [] if x[0] < n]
    was = kept[-1][1:] if kept else now if had is None else ["", ""]
    rec = kept if kept and was == now else (kept + [[n, *now]])[-20:]
    if was == now or not (was[1] or was[0] == pid and ins):
        return "", rec, bool(pid) and was[0] != pid
    if was[0] != pid:
        return "This chat is no longer in the project it was in. The instructions it was given for that project no longer hold.", rec, bool(pid)
    return (("The user changed the instructions of this chat's project. These hold from now on, in place of the earlier ones (follow "
             "them; where they differ from the general instructions, these win):\n" + ins) if ins else
            "The instructions it was given for this chat's project no longer hold.", rec, False)


# ---------- chats' own folders -----------------------------------------------------------------------------------------
def new_scratch(pid: str = "") -> str:
    """A private working folder for a chat with no linked folder. In a project, the project's knowledge files are
    copied into it (knowledge/) so the agent can open them in full."""
    d = chats_root() / uuid.uuid4().hex[:12]
    d.mkdir(parents=True, exist_ok=True)
    if pid:
        try:
            _exists(pid)
            (d / ".project").write_text(pid, encoding="utf-8")
            k = _kdir(pid)
            names = [n for n in _index(_exists(pid)) if (k / n).is_file()]
            if names:
                (d / "knowledge").mkdir(exist_ok=True)
                for n in names:
                    try:           # a copy, not a link: an edit by the agent must never reach the project's own file
                        shutil.copy2(k / n, d / "knowledge" / n)
                    except OSError:
                        pass
        except (KeyError, ValueError):
            pass
    return str(d.resolve())


def _sha(p: Path) -> str:
    try:
        return hashlib.sha1(p.read_bytes()).hexdigest()[:16]
    except OSError:
        return ""


def chat_files(pid: str, workdir: str, box, had: dict | None = None) -> tuple[dict, dict, str]:
    """({name: path} of the project's files as this chat can open them, what it was given, what to tell the model). A chat in
    a private folder has its copies in knowledge/ there (new_scratch). A chat that works in a linked folder gets them in
    `box`, where its attachments are: nothing is put in the person's folder, and no other chat may read them.
    `had`: what this gave back at the last message, {name: [the versions the chat was given]}. A file that changed in the
    project since is copied again and a new one is added; a copy the chat itself changed, or removed, stays so."""
    own = is_scratch(workdir)
    to = (Path(workdir) if own else Path(box)) / "knowledge"
    had = had if had and had.get("at") == str(to) else {}
    if had and not own and had.get("pid") != pid:          # it left that project: what it was given goes (rebind_chat does the private folders)
        for n, was in had["files"].items():
            if _sha(to / n) in was:
                (to / n).unlink(missing_ok=True)
    given = had["files"] if had.get("pid") == pid else None
    try:
        k, idx = _kdir(pid), _index(_exists(pid))
    except (KeyError, ValueError):
        return {}, {}, ""
    try:                                                   # no record: a copy is as old as its original, so older than the mark
        begun = (Path(workdir) / ".project").stat().st_mtime_ns if own else time.time_ns()
    except OSError:
        begun = 0
    files, changed, new, kept = dict(given or {}), [], [], []
    for n, e in idx.items():
        src, dst, was, h = k / n, to / n, files.get(n) or [], e.get("hash", "")
        try:
            a, b = src.stat(), dst.stat() if dst.is_file() else None
            last, same = was[-1:] == [h], b is not None and (a.st_size, a.st_mtime_ns) == (b.st_size, b.st_mtime_ns)
            if last and (b is None or same):
                continue
            here = h if same else _sha(dst)
            if here and here != h and here not in was and (given is not None or b.st_mtime_ns > begun):
                kept += [n] if given is not None and not last else []
            elif here != h:
                to.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, dst)
                (changed if here or was else new).append(n)
            elif given is not None and not last:           # copied for a message that never went out
                (changed if was else new).append(n)
            files[n] = was if last else [*was, h][-8:]
        except OSError:                                    # open in another program: the next message tries again
            continue
    said = " ".join(t + ", ".join(ns) + "." for t, ns in (
        ("Changed since this chat was last given them, so what you read of them before is out of date: ", changed), ("New: ", new),
        ("Changed in the project too, but left here as this chat made them: ", kept)) if ns)
    return ({n: f"knowledge/{n}" if own else str(to / n) for n in idx if (to / n).is_file()}, {"at": str(to), "pid": pid, "files": files},
            f"[meshpool] The files of this chat's project, in {'knowledge' if own else to}: {said}" if said else "")


def rebind_chat(path: str, pid: str) -> None:
    """A chat moved to another project (or out of one): its own folder points at the new project, and the old
    project's knowledge copies are replaced by the new one's (M20-01). A linked folder is the person's own: untouched."""
    if not path or not is_scratch(path):
        return
    d = Path(path).expanduser().resolve()
    mark = d / ".project"
    old = _read(mark).strip()
    if old == (pid or ""):
        return
    if old and ID_RX.fullmatch(old):                        # copies made from the old project's knowledge go
        try:
            k = _kdir(old)
            for n in list(_index(root() / old)):
                if (d / "knowledge" / n).is_file() and (k / n).is_file():
                    (d / "knowledge" / n).unlink()
        except (OSError, KeyError, ValueError):
            pass
    if not pid:
        with contextlib.suppress(OSError):
            mark.unlink()
        return
    _exists(pid)
    mark.write_text(pid, encoding="utf-8")
    k = _kdir(pid)
    for n in _index(_exists(pid)):
        if (k / n).is_file():
            (d / "knowledge").mkdir(exist_ok=True)
            with contextlib.suppress(OSError):
                shutil.copy2(k / n, d / "knowledge" / n)


def moved_home(path) -> str:
    """The folder of a chat without one of its own, where it is now: a chat keeps the full path, and on a computer with
    another user name (or a moved data folder) that path is gone while the folder is there, under the same name in this
    app's own chats folder. Any other path comes back as it is."""
    old = str(path or "")
    parts = re.split(r"[\\/]", old.rstrip("\\/"))
    if len(parts) > 2 and parts[-2] == "chats" and re.fullmatch(r"[0-9a-f]{12}", parts[-1]) and not Path(old).is_dir():
        here = chats_root() / parts[-1]
        if here.is_dir() and not here.is_symlink():
            return str(here)
    return old


_PATH_BEGINS = re.compile(r"""(?:^|(?<=["'`(])|(?<=\): )|(?<=, ))(?:[A-Za-z]:[\\/]|/)""")


def moved_files(data: dict, sid: str) -> dict:
    """A saved chat whose data folder was moved: what its messages say of its own attached files and its own folder becomes the
    place they are at now (the chips opened nothing, and the model was given paths that are gone). Only this chat's id and its own
    folder's name count, only where the old place is gone and the new one is there. What was saved on the disk isn't changed here."""
    work = str(data.get("workdir") or "")
    own = {("chats", Path(work).name): work} if is_scratch(work) else {}
    own[("runs", "_uploads", f"chat-{sid}")] = str(C.runs_dir() / "_uploads" / f"chat-{sid}")
    own = {k: v for k, v in own.items() if os.path.isdir(v) and not os.path.islink(v)}
    texts: list[str] = []

    def walk(x, put=None):
        if isinstance(x, str):
            if not any(k[-1] in x for k in own):
                return x
            texts.append(x)
            return put(x) if put else x
        if isinstance(x, dict):
            new = {k: walk(v, put) for k, v in x.items()}
            return new if any(new[k] is not v for k, v in x.items()) else x
        if isinstance(x, list):
            new = [walk(v, put) for v in x]
            return new if any(a is not b for a, b in zip(new, x, strict=True)) else x
        return x

    parts = {k: data[k] for k in ("messages", "events") if isinstance(data.get(k), list)}
    if own:
        walk(parts)
    gone: dict[str, str] = {}                              # the old place as it is written there -> the new one, written alike
    for k, here in own.items():
        tail = re.compile(r"[\\/]{1,2}" + r"[\\/]{1,2}".join(map(re.escape, k)) + r"(?![\w-])")
        for t in texts:
            for m in tail.finditer(t):
                head = t[max(0, m.start() - 600):m.start()].rsplit("\n", 1)[-1]
                at = [b.start() for b in _PATH_BEGINS.finditer(head)]
                old = head[at[-1]:] + m.group(0) if at else ""
                if not old or old in gone or old == here:
                    continue
                spelt = {old, unquote(old)}
                with contextlib.suppress(ValueError):      # in a tool call's arguments: "C:\\\\Users", "\\u0645"
                    spelt.add(json.loads(f'"{old}"'))
                with contextlib.suppress(OSError, ValueError):
                    if not any(os.path.lexists(s) for s in spelt):
                        gone[old] = json.dumps(here)[1:-1] if "\\\\" in old or "\\u" in old else here
    if not gone:
        return data
    rx = re.compile(r"(?<![\w/\\.~%-])(" + "|".join(map(re.escape, sorted(gone, key=len, reverse=True))) + r")(?![\w-])")
    return {**data, **walk(parts, lambda s: rx.sub(lambda m: gone[m.group(1)], s))}


def is_scratch(path: str) -> bool:
    try:
        p = Path(path).expanduser().resolve()
        return p.parent == chats_root().resolve()
    except OSError:
        return False


def remove_scratch(path: str) -> None:
    if path and is_scratch(path):
        shutil.rmtree(path, ignore_errors=True)


def for_root(path: str) -> str:
    """The project a working folder belongs to: a chat's own folder made inside a project, or a linked folder."""
    if not path:
        return ""
    try:
        p = Path(path).expanduser().resolve()
    except OSError:
        return ""
    if is_scratch(str(p)):
        pid = _read(p / ".project").strip()
        return pid if ID_RX.fullmatch(pid) and (root() / pid / "project.json").is_file() else ""
    return legacy_map().get(str(p), "")


# ---------- migration --------------------------------------------------------------------------------------------------
def _migrated_file() -> Path:
    return root() / ".migrated.json"


def migrate(extra_paths=()) -> list[dict]:
    """Turn the folders the old app listed (projects.json), and folders its chats worked in, into projects with a
    linked folder, once each. Copies the folder's old notes into the project's memory. Reads old data only."""
    from meshpool_harness import assistant as AS
    from meshpool_harness.ui import workbench as W
    try:
        from meshpool_harness.ui.desktop import default_project
        skip = {str(default_project().resolve()), str(Path.home().resolve())}
    except Exception:  # noqa: BLE001
        skip = {str(Path.home().resolve())}
    with _LOCK:
        try:
            seen = json.loads(_migrated_file().read_text(encoding="utf-8")).get("paths", {})
        except (OSError, ValueError):
            seen = {}
        names = {}
        try:
            for r in W.projects():
                names[r["path"]] = r.get("name") or Path(r["path"]).name
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "project_store.migrate")
        listed = [Path(x).expanduser() for x in names]            # what the old app called a project
        for p in extra_paths:
            # A chat's folder counts only when it sits in a folder the old app listed as a project; a plain folder
            # a chat once worked in is not a project (M20-07).
            try:
                rp = Path(p).expanduser().resolve()
            except (OSError, TypeError):
                continue
            hit = next((q for q in listed if q.resolve() == rp or q.resolve() in rp.parents), None)
            if hit is not None and str(hit) not in names:
                names[str(hit)] = hit.name
        made = []
        linked = legacy_map()        # folders a project already links ("Add a folder" makes the project at once)
        for path, name in names.items():
            try:
                rp = str(Path(path).expanduser().resolve())
            except OSError:
                continue
            if rp in seen or rp in skip or is_scratch(rp) or not Path(rp).is_dir():
                continue
            if linked.get(rp) or linked.get(str(Path(path).expanduser())):
                # First-hour run, 0.0.18: a folder added in the app got a second, unpinned project at the next start,
                # and new chats in it went there, out of the pinned folder's list in the sidebar
                seen[rp] = linked.get(rp) or linked.get(str(Path(path).expanduser()))
                continue
            managed = False
            try:
                managed = W.is_managed(rp)
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "project_store.migrate")
            link = {"type": "folder", "path": rp}
            if managed:
                try:
                    slug = W._github_slug(W._git(Path(rp), "remote", "get-url", "origin", check=False))
                except Exception:  # noqa: BLE001
                    slug = ""
                link = {"type": "github", "path": rp, "repo": slug, "branch": ""}
            proj = create(name, link=link, legacy_path=rp)
            old = AS.project_memory(rp)
            if old:
                memory_set(proj["id"], old)
            seen[rp] = proj["id"]
            made.append(proj)
        _write(_migrated_file(), json.dumps({"version": 1, "paths": seen}, indent=1))
        return made


def api_action(pid: str, b: dict) -> dict:
    """The /api/pj/<id> POST body (app and `meshpool projects`): update, delete, memory and knowledge actions."""
    act, got = b.get("action", "update"), {}
    if act == "update":
        kw = {k: b[k] for k in ("name", "description", "instructions", "link", "pinned", "no_internet") if k in b}
        return update(pid, **kw)
    if act == "delete":
        delete(pid)
        return {"ok": True}
    if act == "memory_set":
        memory_set(pid, b.get("text", ""))
    elif act == "memory_add":
        memory_add(pid, b.get("text", ""))
    elif act == "memory_clear":
        memory_clear(pid)
    elif act == "knowledge_add":
        import base64
        got = knowledge_add(pid, b.get("name", ""), base64.b64decode(b.get("data", "")))
    elif act == "knowledge_remove":
        knowledge_remove(pid, b.get("name", ""))
    else:
        raise ValueError("Unknown project action.")
    return dict(detail(pid), **({"replaced": got["name"]} if got.get("replaced") else {}))
