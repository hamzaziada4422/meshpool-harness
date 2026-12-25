"""The in-app file browser and editor (editor.js): everything a user does with a file or a folder happens here, inside
Meshpool. Nothing in this module starts another program.

GET  /api/fs/home                         {home, skills}   the Meshpool home folder and the skills folder inside it
GET  /api/fs/list?root=&path=             one folder, lazily: {entries: [{name, path, dir, size, link}]}
GET  /api/fs/search?root=&q=[&content=1]  file names matching q anywhere under root (a flat list); content=1 adds
                                          the lines inside text files that contain q
GET  /api/fs/read?root=&path=             {kind: text|preview|binary|large, text, sha, mtime_ns, ...}
GET  /api/fs/stat?root=&path=             {sha, mtime_ns, size}  to notice a change on disk
GET  /api/fs/figures?chat=                {stale: [{path, name, figures: [{text, now, name}]}]}  files out of date against the chat's workbook
POST /api/fs/save {root, path, text, base_sha, overwrite?}
                                          writes the file; 409 {conflict: true} when it changed on disk since it was read
POST /api/fs/save_downloads {root, path | abs}  copy the file to Downloads, verified; {ok, path, name, size}
POST /api/fs/reveal {root, path}          the one explicit "Show in Finder / File Explorer" action (context menus only)
POST /api/fs/open_in_office {root, path}  "Open in Excel / PowerPoint / Word" on a file card: Office files only, in the person's own app

Safety, in order: the root must be a project the user added, a chat's own folder, or the Meshpool home; the path is
resolved and must stay inside the root (so `..` and a symlink that points out are refused); a save never writes through
a symlink; inside the Meshpool home, files that hold keys and tokens are hidden and refused.
"""
from __future__ import annotations

import contextvars
import hashlib
import os
import re
import shutil
import time
from pathlib import Path
from urllib.parse import parse_qs

from meshpool_harness import config as C
from meshpool_harness.said import error, fields, say
from meshpool_harness.ui import workbench as W


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


HIDE_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache", ".ruff_cache",
             ".next", ".nuxt", ".gradle", ".tox", ".cache", "Pods", ".DS_Store", "Thumbs.db", ".hg", ".svn"}
MAX_LIST = 2000
MAX_TEXT = 2_000_000          # a bigger file is not opened for editing
MAX_SAVE = 4_000_000
MAX_SEARCH = 100
KEEP_BACKUPS = 20
# Inside the Meshpool home only: files that hold keys, tokens or sign-in state are never shown or read here.
# Folders too: the agent browser's profile holds cookies and saved logins (security review).
_SECRET = re.compile(r"(^\.env|token|secret|credential|oauth|\.pem$|\.key$|^id_rsa|\.config$|^mcp.*\.json$|^connectors.*\.json$|"
                     r"^browser-profile|^window-profile|^cookies|^login data|^web data|^local state$)", re.I)
PREVIEW_EXT = {".pdf", ".pptx", ".ppt", ".pptm", ".ppsx", ".pps", ".potx", ".odp", ".docx", ".doc", ".docm", ".dotx", ".odt",
               ".rtf", ".xls", ".xlsx", ".xlsm", ".xlsb", ".ods", ".key", ".pages", ".numbers",
               ".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".ico",
               ".mp3", ".wav", ".m4a", ".ogg", ".oga", ".aac", ".flac", ".mp4", ".mov", ".m4v", ".webm", ".ogv"}


class Conflict(Exception):
    pass


def fs_root(root: str) -> Path:
    """A project folder, a chat's folder (the same rule as every other file route), the Meshpool home or its runs folder."""
    if not root:
        raise ValueError("Choose a folder first.")
    p = Path(root).expanduser().resolve()
    try:
        if p in (C.home().resolve(), C.runs_dir().resolve()):
            return p
    except OSError:
        pass
    return W.check_root(root)


def _is_home(root: Path) -> bool:
    try:
        return root in (C.home().resolve(), C.runs_dir().resolve())
    except OSError:
        return False


def _hidden_name(root: Path, name: str) -> bool:
    return bool(_is_home(root) and _SECRET.search(name))


# The chat the page is showing, set by the server for each request (the X-Meshpool-Chat header, or chat= on a URL an
# <img> loads). Files dropped into a chat are kept in runs/_uploads/chat-<id>: only that chat may open them.
CHAT: contextvars.ContextVar[str] = contextvars.ContextVar("meshpool_fs_chat", default="")


def _uploads_ok(p: Path) -> None:
    """Refuses a path in runs/_uploads outside config.upload_roots for the chat that asks: its own chat-<id> folder
    and the folders of no chat. Chat A never opens chat B's dropped files, whatever path a message names."""
    try:
        ups = (C.runs_dir() / "_uploads").resolve()
    except OSError:
        return
    if p != ups and ups not in p.parents:
        return
    if not any(p == r or r in p.parents for r in C.upload_roots(CHAT.get() or None)):
        raise ValueError(say("read.other_chat", "That file belongs to another chat."))


def _other_upload(p: Path) -> bool:
    """True for a folder in runs/_uploads that belongs to another chat (a search never walks into it)."""
    if not p.name.startswith("chat-"):
        return False
    try:
        ups = (C.runs_dir() / "_uploads").resolve()
        q = p.resolve()
    except OSError:
        return False
    if q.parent != ups:
        return False
    return q not in C.upload_roots(CHAT.get() or None)


def safe(root_s: str, rel: str) -> tuple[Path, Path]:
    """(root, resolved path). Refuses an absolute path, `..`, a symlink that leaves the root, a secret in the home and
    another chat's dropped files."""
    root = fs_root(root_s)
    rel = str(rel or "").replace("\\", "/").strip()
    if "\0" in rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        raise ValueError(say("read.off_project", "Path is outside the project."))
    p = (root / rel).resolve()
    if p != root and root not in p.parents:
        raise ValueError(say("read.off_project", "Path is outside the project."))
    if any(_hidden_name(root, part) for part in p.relative_to(root).parts):
        raise ValueError(say("read.private", "meshpool keeps that file private."))
    if p != root:
        _uploads_ok(p)
    return root, p


def _rel(root: Path, p: Path) -> str:
    return "" if p == root else p.relative_to(root).as_posix()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ---------------------------------------------------------------------------------------------------- listing
def list_dir(root_s: str, rel: str = "") -> dict:
    root, d = safe(root_s, rel)
    if not d.is_dir():
        raise ValueError(say("read.no_folder", "That is not a folder."))
    rows, total = [], 0
    try:
        with os.scandir(d) as it:
            items = sorted(it, key=lambda e: (not e.is_dir(follow_symlinks=False) and not _dir_link(e), e.name.lower()))
    except PermissionError:
        raise ValueError(W._perm_hint(d))
    for e in items:
        if e.name in HIDE_DIRS or _hidden_name(root, e.name):
            continue
        link = e.is_symlink()
        if link:                                           # a link is shown only when it stays inside the project
            try:
                t = Path(e.path).resolve()
            except OSError:
                continue
            if t != root and root not in t.parents:
                continue
        total += 1
        if len(rows) >= MAX_LIST:
            continue
        try:
            is_dir = e.is_dir()
            st = e.stat()
            rows.append({"name": e.name, "path": _rel(root, Path(e.path)), "dir": is_dir, "link": link,
                         "size": None if is_dir else st.st_size, "mtime": st.st_mtime})
        except OSError:
            continue
    return {"root": str(root), "path": _rel(root, d), "entries": rows, "truncated": total > len(rows)}


def _dir_link(e) -> bool:
    try:
        return e.is_symlink() and e.is_dir()
    except OSError:
        return False


def search(root_s: str, q: str, content: bool = False) -> dict:
    """File names containing q; with content=True, also lines inside text files that contain q (case-insensitive),
    as {name, path, line, text}. Hidden folders and secret-looking files are skipped either way."""
    root, _ = safe(root_s, "")
    q = (q or "").strip().lower()
    if not q:
        return {"results": [], "truncated": False}
    if content:
        names = search(root_s, q)
        return {"results": names["results"], "lines": _search_lines(root, q),
                "truncated": names["truncated"]}
    hits, deadline, truncated = [], time.time() + 2.5, False
    tracked = _git_files(root)
    if tracked is not None:                         # a git repository: what git sees, so ignored files stay out
        for rel in tracked:
            parts = rel.split("/")
            if any(x in HIDE_DIRS or _hidden_name(root, x) for x in parts) or q not in rel.lower():
                continue
            hits.append({"name": parts[-1], "path": rel, "dir": False})
            if len(hits) >= MAX_SEARCH:
                return {"results": hits, "truncated": True}
        return {"results": hits, "truncated": False}
    for cur, dirs, files in os.walk(root, followlinks=False):
        base = Path(cur)
        dirs[:] = sorted(x for x in dirs if x not in HIDE_DIRS and not _hidden_name(root, x)
                         and not _other_upload(base / x))
        for name in sorted(files):
            if _hidden_name(root, name) or name in HIDE_DIRS:
                continue
            rel = _rel(root, base / name)
            if q in rel.lower():
                hits.append({"name": name, "path": rel, "dir": False})
                if len(hits) >= MAX_SEARCH:
                    return {"results": hits, "truncated": True}
        if time.time() > deadline:
            truncated = True
            break
    return {"results": hits, "truncated": truncated}


_GITF: dict = {}                    # root -> (stamp, when, files): one answer for the picker's two requests
_GITF_LOCKS: dict = {}
_GITF_TTL = 2.0


def _git_files(root: Path) -> list | None:
    """The files of root that git tracks or would track (not ignored), relative to root; None when root is not in a
    git repository, git is missing, or MH_PICKER_IGNORED=1 asks for ignored files too.

    The @ picker asks twice per keystroke (file names and symbols, at the same time) and asks again 120 ms after each
    key, each time a git process. Callers within two seconds share one answer while .git/index and HEAD are
    unchanged, and a caller that comes while git runs waits for it. A new untracked file can take two seconds to
    show."""
    if os.environ.get("MH_PICKER_IGNORED") == "1":
        return None
    import subprocess
    import threading

    from meshpool_harness import bundled, fsio
    g = bundled.git_exe()                       # the app's own Git (never the macOS developer-tools prompt)
    if not g:
        return None
    key = str(root)
    gate = _GITF_LOCKS.setdefault(key, threading.Lock())
    with gate:
        stamp = (g, fsio.file_stamp(root / ".git" / "index"), fsio.file_stamp(root / ".git" / "HEAD"))
        hit = _GITF.get(key)
        if hit and hit[0] == stamp and 0 <= time.monotonic() - hit[1] < _GITF_TTL:
            return hit[2]
        try:
            r = subprocess.run([g, "-c", "core.fsmonitor=false", "-c", "core.quotePath=false", "ls-files", "-z", "-co",
                                "--exclude-standard", "--", "."], cwd=str(root), capture_output=True, timeout=3)
        except (OSError, subprocess.TimeoutExpired):
            return None
        out = None if r.returncode else sorted(x for x in r.stdout.decode("utf-8", "replace").split("\0") if x)[:200000]
        if len(_GITF) > 32:
            _GITF.clear()
        _GITF[key] = (stamp, time.monotonic(), out)
        return out


_SYMBOL_EXT = {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".go", ".rs", ".java", ".kt", ".rb", ".php", ".cs",
               ".swift", ".c", ".cc", ".cpp", ".h", ".hpp", ".scala", ".dart", ".lua", ".ex", ".exs"}
_SYMBOL = re.compile(
    r"^\s*(?:export\s+)?(?:default\s+)?(?:pub(?:\([^)]*\))?\s+)?(?:public\s+|private\s+|protected\s+|static\s+|async\s+|"
    r"abstract\s+|final\s+|override\s+|inline\s+)*"
    r"(?P<kind>def|class|function|func|fn|interface|struct|enum|trait|type|module|object)\s+"
    r"(?:\([^)]*\)\s*)?(?P<name>[A-Za-z_$][\w$]*)"
    r"|^\s*(?:export\s+)?(?:const|let|var)\s+(?P<arrow>[A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")


_SYMS: dict = {}                    # file -> (stamp, definitions): the picker asks on every keystroke


def _file_symbols(f: Path) -> tuple | None:
    """The definitions in one source file as (name, name in lower case, kind, line); None for a link, a file over
    1 MB or one that cannot be read. Kept while the file's stamp is unchanged: typing in the @ picker read and scanned
    every source file of the project on each keystroke. A file changed in the last two seconds is read each time."""
    import stat as _stat

    from meshpool_harness import fsio
    try:
        st = f.lstat()
    except OSError:
        return None
    if _stat.S_ISLNK(st.st_mode) or not _stat.S_ISREG(st.st_mode) or st.st_size > 1_000_000:
        return None
    stamp = (st.st_mtime_ns, st.st_size, st.st_ino, st.st_ctime_ns)
    hit = _SYMS.get(str(f))
    if hit and hit[0] == stamp:
        return hit[1]
    t0 = time.time()
    try:
        text = f.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    out = []
    for i, line in enumerate(text.splitlines(), 1):
        m = _SYMBOL.match(line)
        if m:
            name = m.group("name") or m.group("arrow")
            if name:
                out.append((name, name.lower(), "function" if m.group("arrow") else m.group("kind"), i))
    out = tuple(out)
    old = (t0 - fsio.RACY_S) * 1e9
    if stamp[0] < old and stamp[3] < old:
        if len(_SYMS) > 50000:
            _SYMS.clear()
        _SYMS[str(f)] = (stamp, out)
    return out


def symbols(root_s: str, q: str) -> dict:
    """Functions, classes and similar definitions whose name contains q, for the @ picker: {name, kind, path, line}.
    Source files only, up to 1 MB each, about 1.5 seconds; names that start with q first."""
    root, _ = safe(root_s, "")
    q = (q or "").strip().lower()
    if len(q) < 2:
        return {"results": []}
    files = _git_files(root)
    if files is None:
        files = []
        for cur, dirs, names in os.walk(root, followlinks=False):
            dirs[:] = sorted(x for x in dirs if x not in HIDE_DIRS and not _hidden_name(root, x))
            files += [_rel(root, Path(cur) / n) for n in sorted(names)]
            if len(files) > 20000:
                break
    hits, deadline = [], time.time() + 1.5
    for rel in files:
        if Path(rel).suffix.lower() not in _SYMBOL_EXT or any(x in HIDE_DIRS for x in rel.split("/")):
            continue
        for name, low, kind, i in _file_symbols(root / rel) or ():
            if q in low:
                hits.append({"name": name, "kind": kind, "path": rel, "line": i})
        if time.time() > deadline or len(hits) > 400:
            break
    hits.sort(key=lambda h: (not h["name"].lower().startswith(q), len(h["name"]), h["path"]))
    return {"results": hits[:20]}


MAX_LINE_HITS = 200


def _search_lines(root: Path, q: str) -> list:
    """Lines that contain q in the text files under root: at most 200, files up to 2 MB, about 3 seconds."""
    hits, deadline = [], time.time() + 3.0
    for cur, dirs, files in os.walk(root, followlinks=False):
        base = Path(cur)
        dirs[:] = sorted(x for x in dirs if x not in HIDE_DIRS and not _hidden_name(root, x)
                         and not _other_upload(base / x))
        for name in sorted(files):
            if _hidden_name(root, name) or name in HIDE_DIRS:
                continue
            f = base / name
            try:
                if f.is_symlink() or f.stat().st_size > 2_000_000:
                    continue
                raw = f.read_bytes()
            except OSError:
                continue
            if b"\0" in raw[:4096]:
                continue
            for i, line in enumerate(raw.decode("utf-8", "replace").splitlines(), 1):
                if q in line.lower():
                    hits.append({"name": name, "path": _rel(root, f), "line": i, "text": line.strip()[:200]})
                    if len(hits) >= MAX_LINE_HITS:
                        return hits
            if time.time() > deadline:
                return hits
    return hits


# ---------------------------------------------------------------------------------------------------- read
def plain_text(p: Path) -> bool:
    """A file with words in it that is not the kind its name says (notes.key): it is shown and edited as text."""
    from meshpool_harness.docread import MORE
    head = MORE.head_of(p)
    return bool(head) and not MORE.is_document(p) and not MORE.is_binary(head, p.name)


def _words(p: Path, base: dict) -> dict:
    """A database, a Parquet table or an archive: the words the app reads in it, read only, or what to do with it."""
    from meshpool_harness.ui import previews as P
    if base["size"] <= MAX_TEXT:
        base["sha"] = _file_sha(p)
    m = P.words(p)
    if m["kind"] == "md":
        return base | {"kind": "text", "eol": "lf", "readonly": True} | fields("text", m["said"]) | fields("note", say(
            "read.words_only", "These are the words meshpool reads in this file, so it is read only here."))
    return base | {"kind": "binary"} | fields("note", m["said"])


def read(root_s: str, rel: str) -> dict:
    root, p = safe(root_s, rel)
    if not p.is_file():
        raise ValueError(say("read.gone", f"{p.name} was moved, renamed or deleted.", name=p.name))
    st = p.stat()
    ext = p.suffix.lower()
    base = {"path": _rel(root, p), "name": p.name, "ext": ext.lstrip("."), "size": st.st_size, "mtime_ns": st.st_mtime_ns}
    from meshpool_harness import docread
    if ext in PREVIEW_EXT and not (ext in docread.MORE.IWORK and plain_text(p)):
        return base | {"kind": "preview"}
    if st.st_size and ext not in PREVIEW_EXT and (ext == ".zip" or (docread.MORE.is_document(p) and docread.opens_as_text(p))):
        return _words(p, base)
    if st.st_size > MAX_TEXT:
        return base | {"kind": "large"} | fields("note", say("read.no_edit_2mb", "This file is larger than 2 MB, so it is not opened for editing."))
    try:
        data = p.read_bytes()
    except PermissionError:
        raise ValueError(W._perm_hint(p))
    base["sha"] = _sha(data)
    if not data and docread.opens_as_text(p):
        return base | {"kind": "binary"} | fields("note", docread.MORE.nothing(p))
    if docread.MORE.is_binary(data[:8000], p.name):
        return base | {"kind": "binary"} | fields("note", docread.MORE.cannot(p))
    eol = "crlf" if b"\r\n" in data[:65536] else "lf"
    try:
        text = data.decode("utf-8")
        if "\0" in text[:8000]:                    # UTF-16 without its mark is valid UTF-8
            raise UnicodeDecodeError("utf-8", data[:1], 0, 1, "UTF-16")
    except UnicodeDecodeError:
        return base | {"kind": "text", "eol": eol, "readonly": True, "text": docread.decode_text(data).replace("\0", "").replace("\r\n", "\n")} | fields(
            "note", say("read.not_utf8", "This file is not UTF-8, so it is read only here."))
    return base | {"kind": "text", "eol": eol, "readonly": False, "text": text.replace("\r\n", "\n")}


_SHAS: dict = {}                    # file -> (stamp, sha): the open editor asks every 4 s whether the file changed


def _file_sha(p: Path) -> str:
    """sha256 of the file, kept while its stamp (modified time, size, inode, change time) is unchanged. A file
    changed in the last two seconds is hashed again each time: a second write in the same clock tick could leave its
    stamp the same."""
    from meshpool_harness import fsio
    stamp = fsio.file_stamp(p)
    hit = _SHAS.get(str(p))
    if stamp is not None and hit and hit[0] == stamp:
        return hit[1]
    t0 = time.time()
    sha = _sha(p.read_bytes())
    old = (t0 - fsio.RACY_S) * 1e9
    if stamp is not None and fsio.file_stamp(p) == stamp and stamp[0] < old and stamp[3] < old:
        if len(_SHAS) > 256:
            _SHAS.clear()
        _SHAS[str(p)] = (stamp, sha)
    return sha


def stat(root_s: str, rel: str) -> dict:
    root, p = safe(root_s, rel)
    if not p.is_file():
        return {"gone": True}
    st = p.stat()
    sha = _file_sha(p) if st.st_size <= MAX_TEXT else ""
    return {"gone": False, "mtime_ns": st.st_mtime_ns, "size": st.st_size, "sha": sha}


# ---------------------------------------------------------------------------------------------------- save
def _backup(root: Path, p: Path, data: bytes) -> str:
    """The content before this save, kept in the Meshpool runs folder: user-edits/<file key>/<time>_<name>.bak."""
    key = hashlib.sha1(str(p).encode("utf-8", "replace")).hexdigest()[:12]
    d = C.runs_dir() / "user-edits" / key
    d.mkdir(parents=True, exist_ok=True)
    name = f"{time.strftime('%Y%m%d-%H%M%S')}_{time.time_ns() % 1000000:06d}_{p.name}.bak"
    (d / name).write_bytes(data)
    old = sorted(d.glob("*.bak"))
    for f in old[:-KEEP_BACKUPS]:
        try:
            f.unlink()
        except OSError:
            pass
    return str(d / name)


def save(body: dict) -> dict:
    root_s, rel = body.get("root", ""), body.get("path", "")
    root, p = safe(root_s, rel)
    lexical = root / str(rel).replace("\\", "/")
    if lexical.is_symlink():                                 # never write through a link, even one that stays inside
        raise ValueError(say("save.link", "That file is a link, so meshpool will not write to it."))
    text = body.get("text")
    if not isinstance(text, str):
        raise ValueError("Nothing to save.")
    if len(text.encode("utf-8")) > MAX_SAVE:
        raise ValueError(say("save.too_much", "That is too much text to save here (4 MB at most)."))
    if not p.is_file():
        raise Conflict(say("save.gone", "This file is gone from the folder. Nothing was saved."))
    try:
        cur = p.read_bytes()
    except PermissionError:
        raise ValueError(W._perm_hint(p))
    base_sha = str(body.get("base_sha") or "")
    if not body.get("overwrite") and base_sha and _sha(cur) != base_sha:
        raise Conflict(say("save.changed", "This file changed on disk since you opened it. Nothing was saved."))
    try:
        cur.decode("utf-8")
    except UnicodeDecodeError:
        raise ValueError(say("save.not_utf8", "This file is not UTF-8 text, so it cannot be saved here."))
    text = text.replace("\r\n", "\n")
    if b"\r\n" in cur[:65536]:                               # keep the file's line endings: a one-line edit stays one line
        text = text.replace("\n", "\r\n")
    new = text.encode("utf-8")
    from meshpool_harness.ui import agent_api as A
    A.mark_shared(str(root))                                  # a turn running here can no longer be undone as a whole
    backup = ""
    if cur != new:
        try:
            backup = _backup(root, p, cur)
        except OSError:
            backup = ""
        tmp = p.with_name(f".{p.name}.mp-{os.getpid()}.tmp")
        try:
            tmp.write_bytes(new)
            try:
                shutil.copymode(p, tmp)
            except OSError:
                pass
            os.replace(tmp, p)
        except PermissionError:                  # Windows refuses the rename while Excel or Word has the file open
            raise ValueError(say("save.busy", f"meshpool could not save {p.name}: it is read-only, or another app has it open. Close "
                                 "it there and save again.", name=p.name)) from None
        except OSError as e:                     # a full disk, a folder that went away
            why = e.strerror or "the disk refused it"
            raise ValueError(say("save.failed", f"meshpool could not save {p.name} ({why}). Nothing was changed.", name=p.name, why=why)) from None
        finally:
            try:
                tmp.unlink()
            except OSError:
                pass
    try:
        from meshpool_harness.checkpoints import note_foreign_write
        note_foreign_write(str(root), str(p), "editor")
        from meshpool_harness import project_store as PS
        PS.knowledge_edited(str(root), p.name)
    except Exception as _e:
        swallowed(_e, "ui.files_api.save")
    st = p.stat()
    return {"ok": True, "path": _rel(root, p), "size": st.st_size, "mtime_ns": st.st_mtime_ns, "sha": _sha(new),
            "backup": Path(backup).name if backup else ""}


# ---------------------------------------------------------------------------------------------------- reveal
def reveal(body: dict) -> dict:
    """The only way the app asks the operating system to show a file: a person picked "Show in Finder / File
    Explorer" from a context menu. It shows the folder (the file selected where the system can); it never opens the file."""
    p = _deliverable(body)
    if not p.exists():
        raise ValueError(say("read.gone", f"{p.name} was moved, renamed or deleted.", name=p.name))
    from meshpool_harness.ui.desktop import show_in_folder
    try:
        show_in_folder(p)
    except FileNotFoundError as e:           # no xdg-open (a server or a bare Linux): no error name, just where it is
        raise ValueError(say("read.no_manager", f"This computer has no file manager meshpool can open. The file is at: {p}", path=p)) from e
    except OSError as e:
        why = e.strerror or e
        raise ValueError(say("read.manager_failed", f"The file manager did not open ({why}). The file is at: {p}", why=why, path=p)) from e
    return {"ok": True}


def open_in_office(body: dict) -> dict:
    """A person clicked "Open in Excel" (PowerPoint, Word) on a file card: the file opens in their own Office app.
    Only Office files, only files of this chat (or that a turn reported making); see desktop.open_in_office."""
    p = _deliverable(body)
    if not p.is_file():
        raise ValueError(say("read.gone", f"{p.name} was moved, renamed or deleted.", name=p.name))
    from meshpool_harness.ui.desktop import open_in_office as _open
    return {"ok": True, "app": _open(p)}


def _deliverable(body: dict) -> Path:
    """The file a card means: a path inside the chat's folder, or (abs) a file outside it that a turn reported making."""
    from meshpool_harness.core import deliver as DL
    ab = str(body.get("abs") or "")
    if ab:
        if not DL.is_delivered(ab) and not _in_record(ab):
            raise ValueError(say("read.not_delivered", "That file is not one this chat made."))
        return Path(ab).resolve()
    return safe(body.get("root", ""), body.get("path", ""))[1]


def _in_record(ab: str) -> bool:
    """The chat on the screen has a card for this file outside its folder. What was delivered is kept in memory only, so
    after a restart the chat's own saved record says it (a file the reply only named has no card and is not in it)."""
    from meshpool_harness.ui import bundle_api as BA
    try:
        evs, want = BA._chat_events(CHAT.get())[0], str(Path(ab).resolve())
        return any(not f.get("inside") and str(f.get("abs") or "") == want
                   for e in evs if e.get("type") == "files" for f in e.get("files") or [])
    except (BA._NoChat, OSError):
        return False


def save_downloads(body: dict) -> dict:
    """Copy a produced file into the person's Downloads folder, prove the copy and say where it went. A refusal (a
    macOS privacy block, a full disk, a missing file) is one plain sentence; the page then offers the browser save."""
    from meshpool_harness.core import deliver as DL
    p = _deliverable(body)
    if not os.path.lexists(p):
        return {"error": f"{p.name} is no longer in its folder. It was moved, renamed or deleted.", "gone": "file"}
    try:
        r = DL.save_to_downloads(p)
    except DL.SaveError as e:
        raise ValueError(str(e)) from e
    DL.register([{"abs": str(Path(r["path"]).resolve())}])          # so "Show" can reveal the saved copy
    return {"ok": True, **r}


def out_of_date(chat: str) -> list[dict]:
    """The files of a chat that still say a figure its workbook no longer has (engines/sheets/book.py marks)."""
    if not re.fullmatch(r"[\w.\-]{1,160}", chat) or ".." in chat:
        return []
    from engines.sheets import book
    return book.marks(chat)


def home_info() -> dict:
    home = C.home()
    for sub in ("skills", "chats"):                  # chats: the private folders of chats started without a folder
        try:
            (home / sub).mkdir(parents=True, exist_ok=True)
        except OSError:
            pass
    return {"home": str(home.resolve()), "skills": "skills", "chats": "chats"}


# ---------------------------------------------------------------------------------------------------- http glue
def handle(method: str, u, body: bytes = b""):
    import json
    p = u.path
    if method == "GET":
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if p == "/api/fs/home":
            return 200, home_info()
        if p == "/api/fs/list":
            return 200, list_dir(q.get("root", ""), q.get("path", ""))
        if p == "/api/fs/search":
            return 200, search(q.get("root", ""), q.get("q", ""), q.get("content") == "1")
        if p == "/api/fs/symbols":
            return 200, symbols(q.get("root", ""), q.get("q", ""))
        if p == "/api/fs/read":
            return 200, read(q.get("root", ""), q.get("path", ""))
        if p == "/api/fs/stat":
            return 200, stat(q.get("root", ""), q.get("path", ""))
        if p == "/api/fs/figures":
            return 200, {"stale": out_of_date(q.get("chat", ""))}
        return 404, {"error": "Not found."}
    b = json.loads(body.decode("utf-8")) if body else {}
    if p == "/api/fs/save":
        try:
            return 200, save(b)
        except Conflict as e:
            cur = {}
            try:
                cur = stat(b.get("root", ""), b.get("path", ""))
            except (ValueError, OSError):
                pass
            return 409, error(e) | {"conflict": True, "current": cur}
    if p == "/api/fs/reveal":
        return 200, reveal(b)
    if p == "/api/fs/open_in_office":
        return 200, open_in_office(b)
    if p == "/api/fs/save_downloads":
        r = save_downloads(b)
        return (200 if r.get("ok") else 400), r
    return 404, {"error": "Not found."}
