"""Per-turn checkpoints of a project folder, for any harness: what each turn changed, and Undo.

No Git needed. Content is kept in ONE deduplicated, compressed store per folder (shared by every chat in that folder):
``<runs>/checkpoints/<hash of folder>/objects``, plus a persisted stat cache (``stat.json``) so a restart does not
re-read unchanged files. Each chat keeps only a small ``turns.json`` listing, per turn, the paths that turn changed
with their value before (``pre``) and after (``post``). Values: ``"<sha>:<octal mode>"`` for a stored file, a ``"!..."``
marker for a path that exists but whose contents are not stored (ignored, a link; a file too big to copy keeps its
hash, ``"!sha:<sha>:<mode>"``, so Undo can still remove it when a turn made it), ``None`` for absent.

Modes (``Checkpoints(root, store, mode=...)``)
- ``"scan"`` (default; outside agents such as Codex or Pi): ``begin_turn`` scans the folder, ``end_turn`` scans again
  and books every difference to the turn (minus writes Meshpool itself made, see ``note_foreign_write``).
- ``"journal"`` (Meshpool's own agent): ``begin_turn``/``end_turn`` never walk the folder. Changes are booked only
  inside tool calls. Wire-up for the agent loop::

      cp.begin_turn(title, message_index, event_index)
      with cp.tool(name, args, read_only=False):      # around EVERY tool call, whatever its name
          result = run_tool(...)
      cp.window_open() / cp.window_close()            # while a background process the chat started may still run
      cp.end_turn()

  ``write_file``, ``edit``, ``notebook_edit`` (``args["path"]``) and ``apply_patch`` (paths parsed from the patch)
  record the before-image of each target just before and the after-image just after. ``read_only=True`` records
  nothing. Any other tool (shell, MCP, delegate...) is an opaque window: an incremental scan before and after.
  Edits the user makes between tool calls are never booked. ``tool`` is a no-op when no turn is open.

Undo (``revert_to_before(turn)``) only touches paths the turns changed, and only while they still hold what the agent
left. Before it deletes or overwrites a file it copies it to ``<store>/undone/<time>/<path>`` (the newest 20 folders
are kept) and returns that folder as ``"backup"``. Folders the turns made are removed once empty (``"removed_folders"``);
one that has files in it stays, with a note. Paths changed while another chat worked in the same folder are
marked ``ambiguous`` and left alone (reported in ``kept`` with a note). The last ``MH_UNDO_TURNS`` (default 100) turns
stay undoable; older turns keep their file list but not their contents (``pruned``). Turn numbers only ever grow
(``seq``; pass ``seq_floor=`` from chat metadata). ``turns.json`` is written atomically with a ``.bak`` copy and a
damaged one is quarantined and recovered, never treated as empty.

Skipped: .git and other tool folders, dependency and build folders, anything the project's .gitignore lists (simple
patterns), copies of files over 2 MB beyond MAX_BIG (200 MB) or BIG_BUDGET (1 GB a chat), whose hash alone is kept,
and projects with more than 20,000 files. Ignored, too-big and unreadable files, links and
ignored folders are still listed with a "not stored" marker, so a file that only became visible during a turn is never
mistaken for one the agent created, and Undo never deletes or overwrites a path whose earlier (or current) contents it
did not store.
"""
from __future__ import annotations

import contextlib
import difflib
import fnmatch
import functools
import hashlib
import itertools
import json
import os
import re
import shutil
import socket
import stat
import tempfile
import threading
import time
import zlib
from pathlib import Path

from meshpool_harness import fsio


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", ".venv", "venv", "__pycache__", ".mypy_cache", ".pytest_cache",
             ".next", ".nuxt", "dist", "build", ".cache", ".turbo", ".gradle", "target", ".idea", ".DS_Store",
             "Pods", ".terraform", ".tox", "coverage"}
SKIP_FILES = {".DS_Store"}
# Of those names, the ones that are ordinary words too: a deal folder has a "target" and a "build" with the person's own files
# in it. Such a folder is a build's output only when a tool made it: what stands beside it, or in it, says so.
_JS, _PY = ("package.json", "node_modules"), ("pyproject.toml", "setup.py", "setup.cfg")
MADE_BY = {"target": (("Cargo.toml", "pom.xml", "build.sbt", "project.clj"), (".rustc_info.json", "maven-status")),
           "build": ((*_JS, *_PY, "build.gradle", "build.gradle.kts", "CMakeLists.txt", "Makefile", "meson.build", "pubspec.yaml"),
                     ("CMakeCache.txt", "build.ninja")),
           "dist": ((*_JS, *_PY, "Makefile", ".goreleaser.yml", ".goreleaser.yaml"), ()),
           "coverage": ((*_JS, *_PY, ".nycrc"), ("lcov.info", "lcov-report", "clover.xml", "coverage-final.json"))}


def left_out(d) -> bool:
    """Undo does not look into the folder d: a tool made it, and makes it again when it is gone."""
    d = Path(d)
    if d.name not in MADE_BY:
        return d.name in SKIP_DIRS or d.name.startswith(".meshpool")
    beside, inside = MADE_BY[d.name]
    return any((d.parent / x).exists() for x in beside) or any((d / x).exists() for x in (*inside, "CACHEDIR.TAG"))
MAX_FILE = 2_000_000             # files up to this always get a saved copy
MAX_BIG = int(float(os.environ.get("MH_UNDO_BIG_MB", "200") or 200) * 1_000_000)   # bigger ones too, up to this size,
BIG_BUDGET = int(float(os.environ.get("MH_UNDO_BIG_BUDGET_MB", "1000") or 1000) * 1_000_000)  # this much per chat;
MAX_HASH = int(float(os.environ.get("MH_UNDO_HASH_MB", "4000") or 4000) * 1_000_000)  # beyond it only their hash
MAX_FILES = 20_000
WRITE_TOOLS = {"write_file", "edit", "notebook_edit"}
RACY_NS = 2_000_000_000          # a file modified this recently is re-hashed next time (same-size, same-mtime edits)
GC_EVERY = 600
GC_GRACE = 3600
BACKUPS_KEEP = 20
FOREIGN_KEEP = 5000
FOREIGN_AGE = 24 * 3600
AMBIGUOUS_NOTE = "another chat was working in this folder at the same time, so it was left as is"
CHANGED_AFTER = "it changed after the agent's edit (by you or another app), so it was left as is"
GONE_AFTER = "it was renamed, moved or deleted after the agent's edit (by you or another app), so it was not put back"


class MissingObject(OSError):
    """A saved copy is missing or fails its checksum."""


def undo_turns() -> int:
    try:
        return max(1, int(os.environ.get("MH_UNDO_TURNS", 100)))
    except ValueError:
        return 100


# ---------- commits a turn made ----------------------------------------------------------------------------------------
# First-hour run, 0.0.18: "add a function, then commit", then Undo, put the files back and left the commit, so the
# repository showed the commit and, uncommitted, its reverse. Undo now also takes back the commits those turns made,
# while that is safe: the branch is still where the last of them left it, and no remote has the commits.

def _git(root, *args, timeout: float = 10) -> tuple[int, str]:
    import subprocess
    from meshpool_harness import bundled
    exe = bundled.git_exe()                    # the app's own Git (never the macOS developer-tools prompt)
    if not exe:
        return 127, ""
    try:
        # never the repository's own programs (hooks, fsmonitor, a pager), and no optional index lock for a look
        safe = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", f"core.hooksPath={os.devnull}", "--no-pager"]
        r = subprocess.run([exe, *safe, "-C", str(root), *args], capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout,
                           stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode, (r.stdout or "").strip()
    except (OSError, subprocess.SubprocessError, ValueError):
        return 1, ""


def _git_head(root) -> dict | None:
    """{"sha", "ref"} of the repository the folder is in (ref "" when HEAD is detached); None outside a repository, or
    in one with no commit yet. MH_UNDO_GIT=0 turns commit tracking off."""
    if os.environ.get("MH_UNDO_GIT", "1") == "0":
        return None
    try:
        p = Path(root).resolve()
        if not any((d / ".git").exists() for d in (p, *p.parents)):
            return None                                 # not a repository: no git call on every turn
    except OSError:
        return None
    rc, sha = _git(root, "rev-parse", "--verify", "-q", "HEAD")
    if rc != 0 or not re.fullmatch(r"[0-9a-f]{40,64}", sha):
        return None
    rc, ref = _git(root, "symbolic-ref", "-q", "HEAD")
    return {"sha": sha, "ref": ref if rc == 0 else ""}


def _pushed(root, old: str, new: str) -> bool:
    """Any commit of old..new is on a remote branch (or git cannot tell). Every one is checked, not only the last: a
    push of the first of two commits must keep them both."""
    a = _git(root, "rev-list", "--count", f"{old}..{new}")
    b = _git(root, "rev-list", "--count", f"{old}..{new}", "--not", "--remotes")
    return bool(a[0] or b[0] or a[1] != b[1])


def _undo_commits(root, turns: list, kept: list) -> dict:
    """After Undo put the files of `turns` back: take back the commits they made with `git reset --mixed` to where
    the branch was before the first of them (the files already hold that state; nothing in the working tree changes).
    Only when the branch is the same one, sits exactly where the last turn left it, the old commit is an ancestor, and
    no remote branch has the new commits. Never raises. {"commits_undone": [...]} or {"commits_kept": [...], "why"}."""
    try:
        first = next((x.get("git") for x in sorted(turns, key=lambda x: x["n"]) if x.get("git")), None)
        last = next((x.get("git_after") for x in sorted(turns, key=lambda x: -x["n"]) if x.get("git_after")), None)
        if not first or not last or first["sha"] == last["sha"]:
            return {}
        now = _git_head(root)
        if not now:
            return {}
        rc, log = _git(root, "log", "--format=%h %s", f"{first['sha']}..{now['sha']}")
        made = [ln for ln in log.splitlines() if ln.strip()][:10] if rc == 0 else []
        if not made:
            return {}
        why = ""
        if now != last or first["ref"] != now["ref"]:
            why = "the branch moved after this reply"
        elif _git(root, "merge-base", "--is-ancestor", first["sha"], now["sha"])[0] != 0:
            why = "the history was rewritten after this reply"
        elif _pushed(root, first["sha"], now["sha"]):
            why = "it was already sent to the remote repository"
        elif kept:
            why = "some files changed after this reply, so they were kept"
        if not why and _git(root, "reset", "-q", "--mixed", first["sha"])[0] != 0:
            why = "git could not move the branch back"
        return {"commits_kept": made, "commits_why": why} if why else {"commits_undone": made}
    except Exception:  # noqa: BLE001 - the files are already back; the commits are only reported
        return {}


def _ignore_rules(root: Path) -> list[tuple[str, bool]]:
    rules = []
    gi = root / ".gitignore"
    try:
        for line in gi.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or line.startswith("!"):
                continue
            rules.append((line.rstrip("/").lstrip("/"), line.endswith("/")))
    except OSError:
        pass
    return rules


def _ignored(rel: str, is_dir: bool, rules) -> bool:
    name = rel.rsplit("/", 1)[-1]
    for pat, dir_only in rules:
        if dir_only and not is_dir:
            continue
        if "/" in pat:
            if fnmatch.fnmatch(rel, pat) or rel.startswith(pat + "/"):
                return True
        elif fnmatch.fnmatch(name, pat):
            return True
    return False


def _ignorer(rules):
    """_ignored for one set of rules, made ready once for all walks over thousands of files: skip(rel, is_dir)."""
    return _ready_ignorer(tuple(rules))


@functools.lru_cache(maxsize=8)
def _ready_ignorer(rules: tuple):
    def ready(pats):
        whole = [fnmatch.translate(os.path.normcase(p)) for p in pats]
        return re.compile("|".join(whole)).match if whole else lambda s: None
    by = {}
    for is_dir in (True, False):
        pats = [p for p, dir_only in rules if is_dir or not dir_only]
        paths = [p for p in pats if "/" in p]
        by[is_dir] = ready([p for p in pats if "/" not in p]), ready(paths), tuple(p + "/" for p in paths)

    def skip(rel: str, is_dir: bool) -> bool:
        name, path, under = by[is_dir]
        return bool(name(os.path.normcase(rel.rsplit("/", 1)[-1])) or under and (path(os.path.normcase(rel)) or rel.startswith(under)))
    return skip


# Manifest values: "<sha>:<octal mode>" for a stored file (old manifests: "<sha>"), "!sha:<sha>:<octal mode>" for a
# file too big to keep a copy of whose hash is known (Undo can remove it when a turn made it, not put back an earlier
# version), or a "!..." marker for a path that exists but whose contents are unknown. Keys ending in "/" are folders that
# were not walked (ignored or a link): everything under them existed, contents unknown.
HASHED = "!sha:"


def _stored(v) -> bool:
    return isinstance(v, str) and not v.startswith("!")


def _sha(v) -> str | None:
    return v.partition(":")[0] if _stored(v) else None


def _hashed(v) -> str | None:
    """The file's hash, stored or not: what tells whether it still holds what the agent left."""
    if _stored(v):
        return _sha(v)
    if isinstance(v, str) and v.startswith(HASHED):
        return v[len(HASHED):].partition(":")[0] or None
    return None


def _mode(v) -> int | None:
    m = v.partition(":")[2] if _stored(v) else v[len(HASHED):].partition(":")[2] if _hashed(v) else ""
    return int(m, 8) if m else None


def _half_undone(restored: list, deleted: list, failed: list) -> str:
    """What to tell someone whose Undo the system stopped part of the way: what went back, what did not, what to do."""
    def names(paths):
        return ", ".join(paths[:5]) + (f" and {len(paths) - 5} more" if len(paths) > 5 else "")
    said = [f"Put back: {names(restored)}."] if restored else []
    said += [f"Removed: {names(deleted)}."] if deleted else []
    one = len(failed) == 1
    return " ".join(["Undo is not finished." if said else "Undo changed nothing."] + said + [
        f"Not undone: {names(failed)}. Another program may have {'it' if one else 'them'} open, or {'it' if one else 'they'} "
        f"may not be changed. Close {'it' if one else 'them'} there, then undo again to finish."])


def _same(x, y) -> bool:
    """Same recorded state. Unknown contents are never "the same" as anything; a hash is enough to compare."""
    if x is None or y is None:
        return x is None and y is None
    if not (_hashed(x) and _hashed(y)):
        return False
    mx, my = _mode(x), _mode(y)
    if os.name == "nt" and mx is not None and my is not None:
        mx, my = mx & 0o200, my & 0o200              # Windows keeps only "read-only": 644 and 666 are the same file
    return _hashed(x) == _hashed(y) and (mx is None or my is None or mx == my)


def _hash_file(p: Path) -> str:
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _why_untracked(v) -> str:
    """Why Undo cannot tell what a file holds now, in plain words."""
    if v == "!ignored":
        return "your .gitignore leaves it out, so Undo does not track it and left it as is"
    if v == "!link":
        return "it is a link, so Undo left it as is"
    if isinstance(v, str) and v.startswith("!big"):
        return f"it is over {MAX_HASH // 1_000_000} MB, too large for Undo to track, so it was left as is"
    return "Undo could not read it, so it was left as is"


def _why_unsaved(v, gone: bool = False) -> str:
    """Why Undo has no earlier version of a file to put back, in plain words. gone: the turn deleted it, so nothing was
    "left as is"."""
    if _hashed(v) or (isinstance(v, str) and v.startswith("!big")):
        why = "Undo can't put back its earlier version: the file is too large to keep a copy of"
    elif v == "!ignored":
        return "your .gitignore left it out, so Undo kept no earlier version" + ("" if gone else " and left it as is")
    elif v == "!link":
        return "it was a link, and Undo keeps no copy of links" if gone else "it was a link before, so Undo left it as is"
    else:
        why = "its earlier version wasn't saved"
    return why if gone else why + ", so it was left as is"


def _unknown(path: str, manifest: dict) -> bool:
    """True if `path` existed in `manifest` without its contents stored (marker, or under an unwalked folder)."""
    v = manifest.get(path)
    if v is not None and not _stored(v):
        return True
    parts = path.split("/")
    return any("/".join(parts[:i]) + "/" in manifest for i in range(1, len(parts)))


def default_shared_dir(root) -> Path:
    from meshpool_harness import config
    key = hashlib.sha1(str(Path(root).resolve()).encode("utf-8", "replace")).hexdigest()[:16]
    return config.runs_dir() / "checkpoints" / key


def _big(st) -> str:
    return f"!big:{st.st_size}:{st.st_mtime_ns}"


def _status(a, b) -> str:
    return "added" if a is None else "deleted" if b is None else "modified"


def _val(manifest: dict, path: str):
    """Value of `path` in a scan manifest: its entry, "!unknown" if it sat under a folder that was not walked."""
    v = manifest.get(path)
    if v is not None:
        return v
    return "!unknown" if _unknown(path, manifest) else None


def _rel_in_root(root: Path, path) -> str | None:
    try:
        p = Path(path)
        full = p if p.is_absolute() else root / p
        real = Path(os.path.realpath(full.parent)) / full.name
        rel = real.relative_to(root).as_posix()
    except (ValueError, OSError, TypeError):
        return None
    return None if rel in ("", ".") else rel


# ---- foreign writes: things Meshpool did on the user's behalf (Undo, the in-app editor, attachments) -------------
_FW_LOCK = threading.Lock()
_FW_MEM: dict[str, list] = {}
_FW_FILE: dict[str, tuple] = {}


def _plain_sha(root: Path, rel: str):
    """Bare sha1 of the file now, None if it is gone, "" if it is not a hashable regular file."""
    p = root / rel
    try:
        st = p.lstat()
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode) or st.st_size > MAX_FILE:
        return ""
    try:
        return hashlib.sha1(p.read_bytes()).hexdigest()
    except OSError:
        return ""


def note_foreign_write(root, path, actor: str = "", shared=None) -> None:
    """Record that Meshpool itself wrote or deleted `path` (so a scan window that sees the change does not book it to
    an agent). Kept in memory and in ``<shared>/foreign.jsonl`` (other processes), last 24 h / 5000 lines."""
    try:
        r = Path(root).resolve()
        rel = _rel_in_root(r, path)
        if not rel:
            return
        e = {"path": rel, "sha": _plain_sha(r, rel), "time": time.time(), "actor": str(actor)}
        with _FW_LOCK:
            lst = _FW_MEM.setdefault(str(r), [])
            lst.append(e)
            cut = time.time() - FOREIGN_AGE
            lst[:] = [x for x in lst if x["time"] >= cut][-FOREIGN_KEEP:]
        sh = Path(shared) if shared else default_shared_dir(r)
        f = sh / "foreign.jsonl"
        with fsio.file_lock(sh / "foreign", timeout=5):
            sh.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(e) + "\n")
            if f.stat().st_size > 600_000:
                keep = [x for x in _read_foreign_file(f) if x["time"] >= time.time() - FOREIGN_AGE][-FOREIGN_KEEP:]
                fsio.atomic_write_text(f, "".join(json.dumps(x) + "\n" for x in keep), fsync=False, private=True)
    except Exception as _e:
        swallowed(_e, "checkpoints.note_foreign_write")


def _read_foreign_file(f: Path) -> list:
    out = []
    try:
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                e = json.loads(line)
                if isinstance(e, dict) and "path" in e and "time" in e:
                    out.append(e)
            except ValueError:
                pass
    except OSError:
        pass
    return out


def _foreign_since(root: Path, shared: Path, start: float) -> dict:
    """path -> [sha, ...] of Meshpool's own writes made since `start`."""
    seen, out = set(), {}
    with _FW_LOCK:
        mem = list(_FW_MEM.get(str(root), []))
    f = shared / "foreign.jsonl"
    try:
        st = f.stat()
        sig = (st.st_mtime_ns, st.st_size)
        cached = _FW_FILE.get(str(f))
        if cached and cached[0] == sig:
            disk = cached[1]
        else:
            disk = _read_foreign_file(f)
            _FW_FILE[str(f)] = (sig, disk)
    except OSError:
        disk = []
    for e in mem + disk:
        if e["time"] < start:
            continue
        k = (e["path"], e["time"], e.get("actor"))
        if k in seen:
            continue
        seen.add(k)
        out.setdefault(e["path"], []).append(e.get("sha"))
    return out


def _explained(shas, value) -> bool:
    for s in shas or []:
        if s is None and value is None:
            return True
        if s and _stored(value) and _sha(value) == s:
            return True
    return False


# ---- open scan windows, per folder, to tell apart chats working in the same folder at the same time ---------------
_WIN_LOCK = threading.Lock()
_WINDOWS: dict[str, dict] = {}
_WIN_IDS = itertools.count(1)


def _pid_alive(pid) -> bool:
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if os.name == "nt":
        try:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, pid)      # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return k.GetLastError() == 5           # access denied: it exists
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok) and code.value == 259      # STILL_ACTIVE
        except Exception:
            return True
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _entry_live(e, now: float, host: str) -> bool:
    if not isinstance(e, dict):
        return False
    try:
        if now - float(e.get("start", 0)) > 6 * 3600:        # abandoned
            return False
    except (TypeError, ValueError):
        return False
    if e.get("host") == host and not _pid_alive(e.get("pid")):
        return False
    return True


def _win_file_update(shared, fn) -> None:
    """Locked read-modify-write of ``<shared>/windows.json``. A damaged file only holds transient state, so it is
    quarantined and treated as empty. Failures here never break a turn (the in-process registry still works)."""
    path = Path(shared) / "windows.json"
    for _ in range(2):
        try:
            # not forced to disk: it says who is working now, which means nothing after a power cut
            fsio.update_json(path, fn, default={}, timeout=5, private=True, fsync=False)
            return
        except fsio.CorruptFile:
            fsio.quarantine(path)
        except Exception:
            return


def _win_open(root_key: str, store_key: str, shared=None) -> dict:
    wid = f"{os.getpid()}-{next(_WIN_IDS)}-{os.urandom(3).hex()}"
    w = {"id": wid, "root": root_key, "store": store_key, "start": time.time(), "over": False, "shared": shared}
    with _WIN_LOCK:
        cur = _WINDOWS.setdefault(root_key, {})
        for k, o in list(cur.items()):
            if time.time() - o["start"] > 6 * 3600:          # abandoned
                del cur[k]
            elif o["store"] != store_key:
                o["over"] = w["over"] = True
        cur[w["id"]] = w
    if shared is not None:
        host = socket.gethostname()

        def add(d):
            if not isinstance(d, dict):
                d = {}
            now = time.time()
            for k in [k for k, e in d.items() if not _entry_live(e, now, host)]:
                del d[k]                                          # stale: pruned
            mine = {"store": store_key, "pid": os.getpid(), "start": w["start"], "host": host}
            for e in d.values():
                if e.get("store") != store_key:
                    e["overlap"] = mine["overlap"] = True
            d[wid] = mine
            return d
        _win_file_update(shared, add)
    return w


def _win_close(w: dict) -> bool:
    with _WIN_LOCK:
        _WINDOWS.get(w["root"], {}).pop(w["id"], None)
    over = w["over"]
    if w.get("shared") is not None:
        host = socket.gethostname()

        def drop(d):
            nonlocal over
            if not isinstance(d, dict):
                return {}
            e = d.pop(w["id"], None)
            if isinstance(e, dict) and e.get("overlap"):
                over = True
            now = time.time()
            for k in [k for k, x in d.items() if not _entry_live(x, now, host)]:
                del d[k]
            return d
        _win_file_update(w["shared"], drop)
    w["over"] = over
    return over


_PATCH_RE = re.compile(r"^\*\*\* (?:Add File|Update File|Delete File|Move to): (.+?)\s*$")
_UDIFF_RE = re.compile(r"^(?:---|\+\+\+) [ab]/(.+?)(?:\t.*)?\s*$")


def _patch_paths(args: dict) -> list:
    out = []
    for v in (args or {}).values():
        if not isinstance(v, str):
            continue
        for line in v.splitlines():
            m = _PATCH_RE.match(line) or _UDIFF_RE.match(line)
            if m and m.group(1) not in out:
                out.append(m.group(1))
    return out


_LAST_GC: dict[str, float] = {}


class Checkpoints:
    def __init__(self, root: str, store: Path, mode: str = "scan", shared=None, seq_floor: int = 0):
        self.root = Path(root).resolve()
        self.store = Path(store)
        self.mode = "journal" if mode == "journal" else "scan"
        self.shared = Path(shared) if shared else default_shared_dir(self.root)
        self.objects = self.shared / "objects"
        self.legacy_objects = self.store / "objects"
        self.stat_path = self.shared / "stat.json"
        self.index_path = self.store / "turns.json"
        self.bak_path = self.store / "turns.json.bak"
        self.seq_path = self.store / "seq"
        self.disabled = ""
        self.warning = ""
        self.seq_floor = int(seq_floor or 0)
        self._lk = threading.RLock()
        self._idx: dict | None = None
        self._dirty = False
        self._cache: dict | None = None
        self._cache_dirty = False
        self._cache_saved = 0.0
        self._registered = False
        self._bg = None
        self._bg_count = 0
        self._win = None
        self._begin = None
        self._legacy: dict = {}

    @property
    def seq(self) -> int:
        return self._load()["seq"]

    # ---------- turns.json ---------------------------------------------------------------------------------------
    def _read_index(self):
        """-> (raw, recovered). Damage is quarantined and recovered from the .bak; never treated as empty."""
        def ok(x):
            return isinstance(x, list) or (isinstance(x, dict) and isinstance(x.get("turns"), list))
        try:
            raw = fsio.read_json(self.index_path, None)
            if raw is None and self.bak_path.exists():       # crashed between quarantine and rewrite
                raw = fsio.read_json(self.bak_path, None)
                return (raw, True) if ok(raw) else (None, False)
            if raw is not None and not ok(raw):
                raise fsio.CorruptFile(self.index_path, ValueError("unexpected shape"))
            return raw, False
        except fsio.CorruptFile:
            fsio.quarantine(self.index_path)
            try:
                bak = fsio.read_json(self.bak_path, None)
                if ok(bak):
                    return bak, True
                if bak is not None:
                    fsio.quarantine(self.bak_path)
            except fsio.CorruptFile:
                fsio.quarantine(self.bak_path)
            self.warning = "The Undo history of this chat was damaged and could not be recovered."
            return None, True

    def _read_seq_file(self) -> int:
        try:
            return int(self.seq_path.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            return 0

    def _load(self) -> dict:
        with self._lk:
            if self._idx is not None:
                return self._idx
            raw, recovered = self._read_index()
            if isinstance(raw, list):
                raw = {"seq": 0, "turns": raw}
            idx = raw if isinstance(raw, dict) else {"seq": 0, "turns": []}
            idx["turns"] = [t for t in idx["turns"] if isinstance(t, dict)]
            top = max([int(t.get("n") or 0) for t in idx["turns"]] + [int(idx.get("seq") or 0)])
            idx["seq"] = max(top, self.seq_floor, self._read_seq_file())
            self._idx = idx
            if recovered:
                self._dirty = True
                self._flush()
            return idx

    def _flush(self) -> bool:
        """Write turns.json (atomic, previous version kept as .bak). A failure keeps the in-memory state for a retry."""
        with self._lk:
            if self._idx is None or not self._dirty:
                return True
            try:
                self.store.mkdir(parents=True, exist_ok=True)
                with fsio.file_lock(self.index_path, timeout=10):
                    if self.index_path.exists():
                        with contextlib.suppress(OSError):
                            self.bak_path.unlink()
                        try:
                            os.link(self.index_path, self.bak_path)
                        except OSError:
                            with contextlib.suppress(OSError):
                                shutil.copy2(self.index_path, self.bak_path)
                    fsio.atomic_write_json(self.index_path, self._idx, indent=None, separators=(",", ":"), private=True)
                    with contextlib.suppress(OSError):
                        fsio.atomic_write_text(self.seq_path, str(self._idx["seq"]), fsync=False, private=True)
            except (OSError, TimeoutError) as e:
                self.warning = f"Couldn't save the Undo history ({getattr(e, 'strerror', None) or e})."
                return False
            self._dirty = False
            self.warning = ""
            return True

    def _register(self) -> None:
        if self._registered:
            return
        try:
            def add(d):
                d[str(self.store)] = {"time": time.time(), "root": str(self.root)}
            fsio.update_json(self.shared / "chats.json", add, default={}, timeout=5, private=True)
            self._registered = True
        except Exception as _e:
            swallowed(_e, "checkpoints.Checkpoints._register")

    @staticmethod
    def _done(t: dict) -> bool:
        return bool(t["done"]) if "done" in t else bool(t.get("after"))

    def _open_turn(self) -> dict | None:
        ts = self._load()["turns"]
        return ts[-1] if ts and not self._done(ts[-1]) and not ts[-1].get("pruned") else None

    # ---------- object store ---------------------------------------------------------------------------------------
    def _put(self, sha: str, data: bytes, durable: bool = False) -> None:
        p = self.objects / sha[:2] / sha[2:]
        try:
            if p.stat().st_size > 0:
                return
        except OSError:
            pass
        fsio.atomic_write_bytes(p, zlib.compress(data, 6), fsync=durable, private=True)

    def _get(self, sha: str) -> bytes:
        for base in (self.objects, self.legacy_objects):
            try:
                data = zlib.decompress((base / sha[:2] / sha[2:]).read_bytes())
            except (OSError, zlib.error):
                continue
            if hashlib.sha1(data).hexdigest() == sha:
                return data
        raise MissingObject(f"the saved copy {sha[:8]} is missing or damaged")

    def was(self, path) -> bytes | None:
        """What a file of the folder held before this chat first wrote it. b"": it was not there, so whatever is wrong in
        it is this chat's own doing. None: no copy was kept, nothing can be said."""
        rel = _rel_in_root(self.root, path)
        try:
            for t in self._load()["turns"] if rel else ():
                if t.get("pruned"):
                    return None
                now = self.mode == "scan" and not self._done(t)
                if now and self._begin is None:
                    return None
                pre = {rel: _val(self._begin, rel)} if now else self._pre_post(t)[0]
                if rel in pre:
                    return b"" if pre[rel] is None else self._get(_sha(pre[rel])) if _sha(pre[rel]) else None
        except (OSError, KeyError, ValueError):
            pass
        return None

    def changed_since(self, kinds: tuple) -> list:
        """The files of these kinds (".xlsx", ...) that hold something else now than this chat's last change to them left:
        [(path, sure)], the latest turn first. Nothing is written. sure is False when another chat worked in the folder at
        the same time and the file may be that chat's. A file that Undo or Try again kept because the person had changed it
        counts too ("theirs", revert_to_before). Not listed: a file that is gone, one whose content Undo does not
        know, and one written around a turn that was cut off (its last write was never booked)."""
        with self._lk:
            idx = self._load()
            turns = [t for t in idx["turns"] if self._done(t)]
            undone = [x.get("post") or {} for x in idx.get("unfinished") or []] + [idx.get("back") or {}]
            theirs = dict(idx.get("theirs") or {})
        surely = {c["path"] for t in turns for c in t.get("changed") or [] if not c.get("ambiguous")}
        rules, seen, out, cut = _ignore_rules(self.root), set(), [], 0

        def look(path: str, left: str | None, sure: bool) -> None:
            if path in seen or not path.lower().endswith(kinds) or any(x.startswith(("~$", ".")) for x in path.split("/")):
                return
            seen.add(path)
            left, now = _hashed(left), _hashed(self._value_of(path, rules, store=False))
            # what an Undo put back, or could not take back, is no change from outside
            if left and now and now != left and now not in {_hashed(x.get(path)) for x in undone}:
                out.append((path, sure))
        for t in reversed(turns):
            cut = t["n"]
            if t.get("incomplete"):
                break
            try:
                post = self._pre_post(t)[1]
            except ValueError:                     # the record of an old turn is damaged: nothing can be said
                break
            for path in (c["path"] for c in t.get("changed") or []):
                look(path, post.get(path), path in surely)
        else:
            cut = 0
        for path, x in theirs.items():                 # of a turn that is gone; not from before one that was cut off
            if x["n"] > cut:
                look(path, x["left"], True)
        return out

    def moved(self, kinds: tuple) -> list[tuple[str, str]]:
        """The files of these kinds that this chat made or changed, that are not there under their name any more, and where a file with the
        same content is: [(path, now)], the latest turn first. The person renamed "Year plan.docx", and "the year plan" was made again."""
        with self._lk:
            left, seen = {}, set()
            for t in reversed([t for t in self._load()["turns"] if self._done(t)]):
                try:
                    post = self._pre_post(t)[1]
                except ValueError:
                    break
                for c in t.get("changed") or []:
                    if c["path"] not in seen and c["path"].lower().endswith(kinds) and not c.get("ambiguous"):
                        left[c["path"]] = post.get(c["path"])
                    seen.add(c["path"])
            return list(self._same_now({p: v for p, v in left.items() if not os.path.lexists(self.root / p)}).items())

    def _same_now(self, lost: dict, secs: float = 1.5) -> dict:
        """{path: the same file under its new name}, of lost ({path: its value}): on the disk a renamed file stays the file it was. One
        that only holds the same is not it: the letter of last year that the chat had copied. Nothing of a path when two files hold the
        same, when another lost file did, or when the folder is too big to look through in secs."""
        held = [h for v in lost.values() if (h := _hashed(v))]
        want = {h: p for p, v in lost.items() if (h := _hashed(v)) and held.count(h) == 1 and h != hashlib.sha1(b"").hexdigest()}
        ends, own, ids, found, end = {Path(p).suffix.lower() for p in want.values()}, set(), {}, {}, time.monotonic() + secs
        if not want:
            return {}
        for t in self._load()["turns"]:                    # the chat's own copy of it, is not the renamed file
            own |= {p for p, v in {**(t.get("pre") or {}), **(t.get("post") or {})}.items() if v}
            ids.update(t.get("ids") or {})
        size = {}
        for h in want:
            with contextlib.suppress(OSError):
                size[h] = len(self._get(h))
        ignored = _ignorer(_ignore_rules(self.root))
        for d, subs, names in os.walk(self.root):
            at = Path(d).relative_to(self.root).as_posix()
            at = "" if at == "." else at + "/"
            subs[:] = [x for x in subs if not left_out(Path(d, x)) and not ignored(at + x, True)]
            for n in names:
                if time.monotonic() > end:
                    return {}
                if Path(n).suffix.lower() not in ends or at + n in own or n.startswith("~$"):
                    continue
                with contextlib.suppress(OSError):
                    st = os.lstat(os.path.join(d, n))
                    if stat.S_ISREG(st.st_mode) and (len(size) < len(want) or st.st_size in size.values()) and (
                            h := _hash_file(Path(d, n))) in want:
                        found.setdefault(h, []).append((at + n, st.st_ino))
        return {want[h]: at[0][0] for h, at in found.items() if len(at) == 1 and at[0][1] and at[0][1] == ids.get(want[h])}

    def torn(self, turns: int = 1) -> list[tuple[str, bool]]:
        """The Office files and PDFs that the last turns damaged, as no program opens them now: [(path, kept)]. kept: a version that
        opens was there before, and Undo of the turn that replaced it brings it back. Stop while a script saves over a good workbook
        left half of it, and nobody said that the whole one is still kept (1 Jan 2027). Without such a version only a turn that was
        stopped or cut off counts: an empty placeholder is as it should be. So is a pointer file of Git LFS, whatever was there before."""
        from meshpool_harness.core import deliver as DL

        def opens(v, path: str) -> bool:
            try:
                with tempfile.TemporaryDirectory() as d:
                    f = Path(d) / ("x" + Path(path).suffix)
                    f.write_bytes(self._get(_sha(v)))
                    return DL.check_file(f)["ok"]
            except OSError:
                return False

        def pointer(f: Path) -> bool:
            with f.open("rb") as fh:
                return fh.read(23) == b"version https://git-lfs"
        with self._lk:
            if self.disabled:
                return []
            rows, rules, seen, out = [], _ignore_rules(self.root), set(), []
            for t in reversed(self._load()["turns"][-turns:]):
                try:
                    rows.append((t, *self._pre_post(t, live=turns == 1)))
                except (OSError, ValueError):          # the record is damaged: of this turn and the older ones nothing is said
                    break
            for i, (by, _pre, post) in enumerate(rows):
                for path in [p for p in post if p not in seen and Path(p).suffix.lower() in DL._ZIPPED | {".pdf"}
                             and not any(x.startswith(("~$", ".")) for x in p.split("/"))][:50]:       # Excel's own "~$Plan.xlsx" is none
                    seen.add(path)
                    f = self.root / path
                    if not f.is_file() or DL.check_file(f)["ok"] or pointer(f) or not _same(self._value_of(path, rules, store=False), post[path]):
                        continue
                    kept = False
                    for t, pre, _post in rows[i:]:
                        if kept or any(c["path"] == path and c.get("ambiguous") for c in t.get("changed") or []):
                            break                      # Undo leaves a file that may be another chat's
                        kept = _stored(pre.get(path)) and opens(pre[path], path)
                    if kept or by.get("stopped") or by.get("incomplete"):
                        out.append((path, kept))
        return out

    def _has(self, sha: str) -> bool:
        return (self.objects / sha[:2] / sha[2:]).exists()

    def _touch_objects(self, values) -> None:
        now = time.time()
        for v in values:
            s = _sha(v)
            if not s:
                continue
            p = self.objects / s[:2] / s[2:]
            try:
                if now - p.stat().st_mtime > 600:
                    os.utime(p, None)
            except OSError:
                pass

    def _load_cache(self) -> dict:
        if self._cache is None:
            try:
                raw = fsio.read_json(self.stat_path, {})
            except fsio.CorruptFile:
                raw = {}
            self._cache = {k: v for k, v in (raw or {}).items() if isinstance(v, list) and len(v) == 3}
        return self._cache

    def _save_cache(self, force: bool = False) -> None:
        if self._cache is None or not self._cache_dirty:
            return
        if not force and time.time() - self._cache_saved < 5:
            return
        try:
            fsio.atomic_write_json(self.stat_path, self._cache, indent=None, fsync=False, separators=(",", ":"),
                                   private=True)
            self._cache_dirty = False
            self._cache_saved = time.time()
        except OSError:
            pass

    # ---------- reading the folder -----------------------------------------------------------------------------------
    def _scan(self, store: bool = True, persist: bool = True, dirs: set | None = None) -> dict | None:
        """Walk the folder (stat only; hash just the files whose size or mtime changed). -> manifest or None.
        `dirs`, when given, collects the folders walked (so a window can tell which ones a turn made)."""
        if self.disabled:
            return None
        cache = self._load_cache()
        ignored = _ignorer(_ignore_rules(self.root))
        files, count, new_cache, hashed = {}, 0, {}, False
        racy = time.time_ns() - RACY_NS

        def note(rel: str, marker: str) -> bool:
            nonlocal count
            count += 1
            if count > MAX_FILES:
                self.disabled = ("This folder is too big to track changes in, so Undo is off here. "
                                 "Work in a smaller folder to turn it back on.")
                return False
            files[rel] = marker
            return True

        for dirpath, dirnames, filenames in os.walk(self.root):
            d = Path(dirpath)
            rel_d = "" if d == self.root else d.relative_to(self.root).as_posix()
            keep = []
            for n in dirnames:
                rel = f"{rel_d}/{n}" if rel_d else n
                if left_out(d / n):
                    continue
                if (d / n).is_symlink():
                    if not note(rel + "/", "!link"):
                        return None
                    continue
                if ignored(rel, True):
                    if not note(rel + "/", "!ignored"):
                        return None
                    continue
                keep.append(n)
                if dirs is not None:
                    dirs.add(rel)
            dirnames[:] = keep
            for n in filenames:
                rel = f"{rel_d}/{n}" if rel_d else n
                if n in SKIP_FILES:
                    continue
                p = os.path.join(dirpath, n)                # text, not a Path: this runs for every file, twice for each command
                try:
                    st = os.lstat(p)
                except OSError:
                    if not note(rel, "!unreadable"):
                        return None
                    continue
                marker = ("!link" if stat.S_ISLNK(st.st_mode) else "!special" if not stat.S_ISREG(st.st_mode)
                          else "!ignored" if ignored(rel, False) else _big(st) if st.st_size > MAX_HASH else "")
                if marker:
                    if not note(rel, marker):
                        return None
                    continue
                mode = f":{stat.S_IMODE(st.st_mode):o}"
                prev = cache.get(rel)
                if prev and prev[0] == st.st_size and prev[1] == st.st_mtime_ns:
                    new_cache[rel] = prev
                    if not note(rel, prev[2] + mode):
                        return None
                    continue
                try:
                    sha = self._file_sha(Path(p), st.st_size, store)
                except OSError:
                    sha = ""
                if not note(rel, sha + mode if sha else "!unreadable"):
                    return None
                if sha and st.st_mtime_ns < racy:
                    new_cache[rel] = [st.st_size, st.st_mtime_ns, sha]
                hashed = True
        if persist:
            if hashed or len(new_cache) != len(cache):
                self._cache_dirty = True
            self._cache = new_cache
            self._save_cache()
        return files

    def _value_of(self, rel: str, rules=None, store: bool = True, durable: bool = False):
        """The recorded value of one path now, the way a scan would see it."""
        parts = rel.split("/")
        if any(left_out(self.root.joinpath(*parts[:i])) for i in range(1, len(parts))) or parts[-1] in SKIP_FILES:
            return None
        rules = _ignore_rules(self.root) if rules is None else rules
        cur = self.root
        for i, x in enumerate(parts[:-1]):
            cur = cur / x
            try:
                st = cur.lstat()
            except OSError:
                return None
            if stat.S_ISLNK(st.st_mode):
                return "!link"
            if not stat.S_ISDIR(st.st_mode):
                return None
            if _ignored("/".join(parts[:i + 1]), True, rules):
                return "!ignored"
        p = self.root / rel
        try:
            st = p.lstat()
        except OSError:
            return None
        if stat.S_ISDIR(st.st_mode):
            return None
        if stat.S_ISLNK(st.st_mode):
            return "!link"
        if not stat.S_ISREG(st.st_mode):
            return "!special"
        if _ignored(rel, False, rules):
            return "!ignored"
        if st.st_size > MAX_HASH:
            return _big(st)
        mode = f":{stat.S_IMODE(st.st_mode):o}"
        cache = self._load_cache()
        prev = cache.get(rel)
        if prev and prev[0] == st.st_size and prev[1] == st.st_mtime_ns and (
                not store or str(prev[2]).startswith(HASHED) or self._has(prev[2])):
            return prev[2] + mode
        try:
            sha = self._file_sha(p, st.st_size, store, durable=durable)
        except OSError:
            return "!unreadable"
        if store:
            if st.st_mtime_ns < time.time_ns() - RACY_NS:
                cache[rel] = [st.st_size, st.st_mtime_ns, sha]
                self._cache_dirty = True
        return sha + mode

    def _file_sha(self, p: Path, size: int, store: bool, durable: bool = False) -> str:
        """What a file's value starts with: its sha, after saving a copy (store) when it is small, or big but within
        MAX_BIG and this chat's BIG_BUDGET; else "!sha:<sha>", the hash alone (Lina: a 50,000-row workbook the turn
        made was over 2 MB, untracked, and Undo kept it). Raises OSError when it cannot be read."""
        big = size > MAX_FILE
        if big and (not store or size > MAX_BIG or getattr(self, "_big_used", 0) + size > BIG_BUDGET):
            return HASHED + _hash_file(p)
        data = p.read_bytes()
        sha = hashlib.sha1(data).hexdigest()
        if store:
            self._put(sha, data, durable=durable)
            if big:
                self._big_used = getattr(self, "_big_used", 0) + size
        return sha

    # ---------- windows (scan-mode turns, journal opaque tools) -----------------------------------------------------
    def _begin_window(self) -> dict | None:
        w = _win_open(str(self.root), str(self.store.resolve()), self.shared)
        w["dirs"] = set()
        w["before"] = self._scan(dirs=w["dirs"])
        if w["before"] is None:
            _win_close(w)
            return None
        return w

    def _end_window(self, w) -> tuple:
        """-> (pre, post, ambiguous paths, folders made) for what changed since the window began. Folders are only
        booked when no other chat worked in the folder at the same time (it may have made them)."""
        if not w:
            return {}, {}, set(), set()
        dirs = set()
        after = self._scan(dirs=dirs)
        over = _win_close(w) if "id" in w else w.get("over", False)
        if after is None:
            return {}, {}, set(), set()
        made = set() if over or w.get("dirs") is None else dirs - w["dirs"]
        before = w["before"]
        fw = _foreign_since(self.root, self.shared, w["start"])
        pre, post, amb = {}, {}, set()
        for path in sorted(set(before) | set(after)):
            if path.endswith("/") or before.get(path) == after.get(path):
                continue
            va = _val(after, path)
            if _explained(fw.get(path), va):
                continue
            pre[path], post[path] = _val(before, path), va
            if over:
                amb.add(path)
        made = {d for d in made if not any(p.startswith(d + "/") for p in fw)}   # Meshpool's own writes made them
        return pre, post, amb, made

    def _book(self, t: dict, pre: dict, post: dict, amb=(), made=()) -> None:
        if made:
            with self._lk:
                t["dirs"] = sorted(set(t.get("dirs") or []) | set(made))
                self._dirty = True
        if not post:
            return
        with self._lk:
            self._touch_objects(list(pre.values()) + list(post.values()))
            t.setdefault("pre", {})
            t.setdefault("post", {})
            for p, v in pre.items():
                t["pre"].setdefault(p, v)
            gone = [p for p, v in post.items() if v is None and (pre.get(p) or t["post"].get(p)) is not None]
            if gone:                                   # also one the turn made itself: its record is None, None then
                t["removed"] = sorted({*(t.get("removed") or []), *gone})
            t["post"].update(post)
            for p in post:                             # the file itself, whatever its name: _same_now
                with contextlib.suppress(OSError):
                    t.setdefault("ids", {})[p] = os.lstat(self.root / p).st_ino
            t["changed"] = self._changed(t, set(amb))
            self._dirty = True

    @staticmethod
    def _changed(t: dict, amb=()) -> list:
        old = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        out = []
        for p in sorted(t.get("post") or {}):
            a, b = (t.get("pre") or {}).get(p), t["post"][p]
            if a == b:
                continue
            c = {"path": p, "status": _status(a, b)}
            if p in old or p in amb:
                c["ambiguous"] = True
            out.append(c)
        return out

    # ---------- turns ------------------------------------------------------------------------------------------------
    def begin_turn(self, title: str, message_index: int | None = None, event_index: int | None = None, named: list | None = None) -> dict | None:
        """named: the files of the folder that the whole message names (the title is only its start)."""
        with self._lk:
            idx = self._load()
            if self.mode == "scan":
                if self.disabled:
                    return None
                w = self._begin_window()
                if w is None:
                    return None
                self._win = w
                self._begin = w["before"]
            prev = self._open_turn()
            if prev is not None:                       # a turn that never ended (crash): close it as it stands
                prev["done"], prev["incomplete"] = True, True
            n = idx["seq"] + 1
            idx["seq"] = n
            idx.pop("refused", None)                   # a new message: the next Undo says again what it cannot do
            t = {"n": n, "title": (title or "")[:120], "time": time.time(), "message_index": message_index,
                 "event_index": event_index, "pre": {}, "post": {}, "changed": [], "done": False, "mode": self.mode,
                 **({} if named is None else {"named": named})}
            head = _git_head(self.root)
            if head:
                t["git"] = head                        # where the repository's branch was: Undo takes back its commits
            idx["turns"].append(t)
            self._dirty = True
            self._register()
            self._flush()
            if self.mode == "scan":
                with contextlib.suppress(OSError):
                    fsio.atomic_write_json(self.store / "open.json", {"n": n, "time": t["time"], "files": self._begin},
                                           indent=None, fsync=False, separators=(",", ":"), private=True)
            self._save_cache(True)
            return dict(t)

    def end_turn(self, stopped: bool = False):
        """stopped: Stop ended it, maybe in the middle of a save (torn)."""
        with self._lk:
            t = self._open_turn()
            if t is None:
                return
            if stopped:
                t["stopped"] = True
            if self.mode == "scan":
                w = self._win
                if w is None:
                    before = self._begin_manifest(t)
                    w = {"before": before, "start": t["time"], "over": False} if before is not None else None
                self._win = self._begin = None
                self._book(t, *self._end_window(w))
                with contextlib.suppress(OSError):
                    (self.store / "open.json").unlink()
            elif self._bg_count:
                self._bg_count = 0
                w, self._bg = self._bg, None
                self._book(t, *self._end_window(w))
            t["done"] = True
            t["changed"] = self._changed(t)
            if t.get("git"):
                after = _git_head(self.root)
                if after:
                    t["git_after"] = after
            self._dirty = True
            self._prune()
            self._flush()
        self._save_cache(True)
        self.gc()

    def close_cut_off(self) -> dict | None:
        """The app closed in the middle of the last turn: it is closed as it stands, as begin_turn would do at the next message,
        so the chat can offer its Undo now. Returns the turn when it changed files. Scan mode leaves it to begin_turn: what
        the turn wrote was never booked there, and a scan now would book what the person has done since."""
        with self._lk:
            t = self._open_turn()
            if t is None or self.mode != "journal":
                return None
            t["done"], t["incomplete"] = True, True
            self._dirty = True
            self._flush()
        return self.turns()[-1] if t.get("changed") else None

    def to_journal(self, message_index: int | None = None) -> None:
        """The chat moved mid-turn from an outside agent (booked by scanning the folder) to meshpool's own (whose tools
        book their writes): what the scan window saw so far is booked, the window closes, and the open turn goes on
        in journal mode from `message_index` (the conversation position Undo cuts back to)."""
        with self._lk:
            t = self._open_turn()
            if t is not None and self.mode == "scan":
                w, self._win, self._begin = self._win, None, None
                if w is not None:
                    self._book(t, *self._end_window(w))
                with contextlib.suppress(OSError):
                    (self.store / "open.json").unlink()
            self.mode = "journal"
            if t is not None:
                t["mode"] = "journal"
                if message_index is not None:
                    t["message_index"] = message_index
                self._dirty = True
                self._flush()

    def _begin_manifest(self, t: dict):
        if self._begin is not None:
            return self._begin
        try:
            raw = fsio.read_json(self.store / "open.json", None)
        except fsio.CorruptFile:
            return None
        if isinstance(raw, dict) and raw.get("n") == t["n"] and isinstance(raw.get("files"), dict):
            return raw["files"]
        return None

    def _prune(self) -> None:
        turns = self._load()["turns"]
        live = [t for t in turns if not t.get("pruned") and self._done(t)]
        for t in live[:max(0, len(live) - undo_turns())]:
            for k in ("pre", "post", "before", "after", "dirs", "ids"):
                t.pop(k, None)
            t["pruned"] = True
            t["done"] = True
            self._dirty = True
        self._cleanup_legacy()

    def _cleanup_legacy(self) -> None:
        if any("before" in t for t in self._load()["turns"]):
            return
        for d in (self.store / "objects", self.store / "manifests"):
            if d.exists():
                shutil.rmtree(d, ignore_errors=True)

    def note_attached(self, n: int, paths: list) -> None:
        """OM-03: files the user attached to turn `n` that meshpool copied into the folder ("sample (2).csv"). They
        were written before the turn began, so its scan does not count them; Undo of the turn removes them while they
        still hold what was attached."""
        with self._lk:
            t = next((x for x in self._load()["turns"] if x.get("n") == n), None)
            if t is None:
                return
            for p in paths:
                rel = _rel_in_root(self.root, p)
                if rel:
                    t.setdefault("attached", []).append({"path": rel, "sha": _plain_sha(self.root, rel)})
            self._dirty = True
            self._flush()

    def turns(self) -> list:
        return [{"n": t.get("n"), "title": t.get("title"), "time": t.get("time"), "changed": t.get("changed"),
                 "done": self._done(t), "pruned": bool(t.get("pruned")), "message_index": t.get("message_index"),
                 "event_index": t.get("event_index"), **({"named": t["named"]} if "named" in t else {})} for t in self._load()["turns"]]

    # ---------- journal: tool calls ------------------------------------------------------------------------------------
    def _missing_parents(self, rel: str) -> list:
        """The folders on the way to `rel` that do not exist yet."""
        parts = rel.split("/")[:-1]
        out = []
        for i in range(len(parts)):
            d = "/".join(parts[:i + 1])
            if out or not os.path.lexists(self.root / d):
                out.append(d)
        return out

    def _targets(self, name: str, args: dict) -> list:
        if name == "apply_patch":
            raw = _patch_paths(args)
        else:
            raw = next(([args[k]] for k in ("path", "file_path", "notebook_path")
                        if isinstance(args.get(k), str) and args[k]), [])
        out = []
        for p in raw:
            r = _rel_in_root(self.root, p)
            if r and r not in out:
                out.append(r)
        return out

    @contextlib.contextmanager
    def tool(self, name: str, args: dict, read_only: bool = False):
        """Wrap one tool call (journal mode). See the module docstring. Yields a list that holds, once a shell command or
        the like is over, the files that this call itself changed."""
        did: list = []
        t = None if (self.mode != "journal" or read_only) else self._open_turn()
        if t is None:
            yield did
            return
        args = args if isinstance(args, dict) else {}
        from meshpool_harness import seen_files as SF
        chat = self.store.parent.name
        if name in WRITE_TOOLS or name == "apply_patch":
            self._note_outside(t, name, args)
            to = self._targets(name, args)
            known = set().union(*(SF.as_noted(chat, self.root / p) for p in to))
            with self._journal_paths(t, to):
                yield did
            try:                                                 # it knows what it wrote
                SF.scripted(chat, [self.root / p for p in to if SF.changed(chat, self.root / p)], known)
            except OSError as e:
                swallowed(e, "checkpoints.tool")
            return
        known = set() if "__" in name else SF.as_noted(chat)          # the office tools keep for themselves what they read and wrote
        from meshpool_harness.core import permrules as PR
        if any(PR.leaves_running(c) for c in PR.commands_of(name, args)):
            self.goes_on()
        said = SF.told(args, self.root) if known else ""              # before it runs: a script may delete itself
        w = self._begin_window()
        try:
            yield did
        finally:
            pre, post, *more = self._end_window(w)
            did += [p for p in post if pre.get(p) != post[p]]
            if known:
                try:
                    SF.scripted(chat, [self.root / p for p in did], known, said)
                except OSError as e:                                 # the next edit by address asks for a read, no more
                    swallowed(e, "checkpoints.tool")
            self._book(t, pre, post, *more)
            self._flush()
            self._save_cache()

    @contextlib.contextmanager
    def _journal_paths(self, t: dict, rels: list):
        """Book the writes to `rels` made inside this block to turn `t`: the value before (unless the turn already
        has one for that path) and the value after."""
        rules = _ignore_rules(self.root)

        def val(r, durable=False):
            try:
                return self._value_of(r, rules, durable=durable)
            except Exception:
                return "!unreadable"
        pre = {r: val(r, True) for r in rels if r not in (t.get("pre") or {})}
        missing = {d for r in rels for d in self._missing_parents(r)}     # folders the write may make
        try:
            yield
        finally:
            post = {r: val(r) for r in rels}
            made = {d for d in missing if (self.root / d).is_dir() and not (self.root / d).is_symlink()}
            self._book(t, pre, post, made=made)
            self._flush()

    def turn_written(self) -> list[str] | None:
        """The files (relative paths) the open turn wrote so far: booked by its tools (journal) or seen changed since
        it began (scan). None when no turn is open or it cannot tell (Undo off). meshpool's own end-of-turn writes
        (xl_values.fill) touch only these: a workbook the turn only read is never rewritten (Lina, round 3: a pandas
        check turn left region_summary.xlsx with a new size and md5, and no "file changed")."""
        with self._lk:
            t = self._open_turn()
            if t is None:
                return None
            if self.mode == "journal":
                pre, post = t.get("pre") or {}, dict(t.get("post") or {})
                w = getattr(self, "_bg", None)
                out = [p for p, v in post.items() if pre.get(p) != v and v is not None]
                if w is None:
                    return out
                before = w.get("before") or {}
            else:
                w = getattr(self, "_win", None)
                before = (w or {}).get("before") if w else self._begin_manifest(t)
                out = []
            if before is None:
                return out if self.mode == "journal" else None
            after = self._scan(store=False, persist=False)
        if after is None:
            return None
        return list(dict.fromkeys(out + [p for p, v in after.items()
                                         if not p.endswith("/") and before.get(p) != v and not v.startswith("!")]))

    def turn_changed(self) -> list[tuple] | None:
        """[(path, "added", "modified" or "deleted")] of what the open turn's own steps did to the folder so far, a shell
        command's too; not what another chat may have done. None when it cannot tell (no turn open, an outside agent)."""
        with self._lk:
            t = self._open_turn()
            if t is None or self.mode != "journal":
                return None
            out = {c["path"]: c["status"] for c in self._changed(t) if not c.get("ambiguous")}
            if getattr(self, "_bg", None) is not None:             # a background program is booked when it ends
                for p in self.turn_written() or []:
                    out.setdefault(p, "modified")
        return sorted(out.items())

    def wrote_before(self, path) -> bool:
        """An earlier turn of this chat made or changed the file at this path. Not what another chat may have done, and not a
        turn that was undone (its record is gone)."""
        rel = _rel_in_root(self.root, path)
        with self._lk:
            return bool(rel) and any(c["path"] == rel and c.get("status") != "deleted" and not c.get("ambiguous")
                                     for t in self._load()["turns"] if self._done(t) for c in t.get("changed") or [])

    def was_put_back(self, path) -> bool:
        """The file at this path is as Undo or Try again left it: nobody has changed it since."""
        rel = _rel_in_root(self.root, path)
        with self._lk:
            left = (self._load().get("put_back") or {}).get(rel) if rel else None
            try:
                return bool(left) and _hashed(self._value_of(rel, _ignore_rules(self.root), store=False)) == left
            except (OSError, ValueError):
                return False

    def turn_left(self) -> dict[str, str]:
        """{relative path: how the newest turn left it}: "there" (made or changed), "gone" (from before the turn, deleted or moved
        away) or "lost" (made by the turn itself and gone again). Not a file it tried to write and never did. {} without a record."""
        with self._lk:
            t = (self._load()["turns"] or [None])[-1]
            if t is None or t.get("pruned"):
                return {}
            try:
                pre, post = self._pre_post(t, live=True)
            except (OSError, ValueError):
                return {}
            out = {p: "gone" if pre.get(p) is not None else "lost" for p in t.get("removed") or []}
            out.update({p: "gone" for p, v in post.items() if v is None and pre.get(p) is not None})
            out = {p: how for p, how in out.items() if not (self.root / p).exists()}
            out.update({p: "there" for p, v in post.items() if v is not None and pre.get(p) != v and (self.root / p).exists()})
        return out

    def left_so(self, path) -> bool | None:
        """The file is as the open turn's own writes left it. False: somebody else changed or removed it since (the person, in
        another program). None: it cannot be told (no turn open, scan mode, a background process, a file the turn never booked)."""
        rel = _rel_in_root(self.root, path)
        with self._lk:
            t = self._open_turn()
            post = (t or {}).get("post") or {}
            if self.mode != "journal" or getattr(self, "_bg", None) is not None or not rel or rel not in post:
                return None
            left = post[rel]
            try:
                now = self._value_of(rel, _ignore_rules(self.root), store=False)
            except (OSError, ValueError):
                return None
        if left is None or now is None:
            return left is now
        return _hashed(left) == _hashed(now) if _hashed(left) and _hashed(now) else None

    def others_saved(self, path) -> bool:
        """Somebody else (a colleague, a sync program) saved this file during the open turn: no step of the turn wrote what stands in
        it. The checks at the end went by the time alone, and told the model to repair a colleague's deck. False when it cannot be
        told (no turn open, Undo off, scan mode, a program in the background or one a command left running): the time decides then."""
        rel = _rel_in_root(self.root, path)
        with self._lk:
            t = self._open_turn()
            if t is None or not rel or self.disabled or self.mode != "journal" or getattr(self, "_bg", None) is not None or t.get("goes_on"):
                return False
            try:
                now = _hashed(self._value_of(rel, _ignore_rules(self.root), store=False))
            except (OSError, ValueError):
                return False
            return bool(now) and now not in {_hashed(v) for v in (t.get("post") or {}).values()}      # any: meshpool may have renamed it

    def was_there(self, path, unchanged: bool = False) -> bool:
        """What stands at this path was in the folder before the open turn: under this name (the turn may have changed it, a photo
        turned upright, or never touched it), or with the same content under another (moved, renamed). False also when no record can tell.
        unchanged: only when it holds what a file held there before the turn wrote or moved it."""
        rel = _rel_in_root(self.root, path)
        with self._lk:
            t = self._open_turn()
            if t is None or not rel:
                return False
            try:
                pre, post = self._pre_post(t, live=True)
                now = _hashed(self._value_of(rel, _ignore_rules(self.root), store=False))
            except (OSError, ValueError):
                return False
        if unchanged:
            return bool(now) and now in {_hashed(v) for v in pre.values()}
        untouched = rel not in post and getattr(self, "_bg", None) is None        # a background program is booked when it ends
        return pre.get(rel) is not None or bool(now) and (untouched or now in {_hashed(v) for v in pre.values()})

    def gone(self) -> list[Path]:
        """The files that were in the folder before the open turn and aren't any more: deleted, or renamed."""
        with self._lk:
            t = self._open_turn()
            try:
                return [self.root / p for p, v in self._pre_post(t, live=True)[0].items() if v and not os.path.lexists(self.root / p)] if t else []
            except (OSError, ValueError):
                return []

    @contextlib.contextmanager
    def own_write(self, paths):
        """Wrap a write Meshpool itself makes to files in the folder during a turn, outside any tool call: the
        formula results written into a workbook at the end of a turn (xl_values.fill), a recalculation saved back.
        It is booked to the open turn like a tool's write, so Undo puts back what the file held before the turn and
        never takes Meshpool's own write for a change the user made. Scan mode needs nothing: the turn's closing scan
        books it. A no-op when no turn is open."""
        t = self._open_turn() if self.mode == "journal" else None
        rels = []
        for p in ([paths] if isinstance(paths, (str, os.PathLike)) else list(paths or [])):
            r = _rel_in_root(self.root, p)
            if r and r not in rels:
                rels.append(r)
        if t is None or not rels:
            yield
            return
        with self._journal_paths(t, rels):
            yield

    def _note_outside(self, t: dict, name: str, args: dict) -> None:
        """A write to a file outside this folder: Undo cannot put it back, so the turn keeps its path and Undo names it
        (WF-C: Undo said "Files are back to how they were" while the user's own file outside the chat's folder still
        had the agent's change)."""
        raw = _patch_paths(args) if name == "apply_patch" else next(
            ([args[k]] for k in ("path", "file_path", "notebook_path") if isinstance(args.get(k), str) and args[k]), [])
        out = []
        for p in raw:
            if _rel_in_root(self.root, p) is None and Path(str(p)).is_absolute():
                out.append(str(p))
        if out:
            with self._lk:
                have = t.setdefault("outside", [])
                have += [p for p in out if p not in have][:50]
                self._dirty = True

    def window_open(self) -> None:
        """Keep a scan window open (journal mode): a background process the chat started may still change files."""
        with self._lk:
            if self.mode != "journal" or self._open_turn() is None:
                return
            self._bg_count += 1
            if self._bg_count == 1:
                self._bg = self._begin_window()

    def goes_on(self) -> None:
        """A command of the open turn left a program running that may save files later. For others_saved only: what Undo books
        stays as it is, so it never takes back what somebody else saved meanwhile."""
        with self._lk:
            t = self._open_turn()
            if t is not None and not t.get("goes_on"):
                t["goes_on"] = self._dirty = True

    def window_close(self) -> None:
        with self._lk:
            if self._bg_count <= 0:
                return
            self._bg_count -= 1
            if self._bg_count == 0:
                w, self._bg = self._bg, None
                t = self._open_turn()
                if t is not None:
                    self._book(t, *self._end_window(w))
                    self._flush()

    # ---------- reading ------------------------------------------------------------------------------------------------
    def _manifest(self, mid: str):
        try:
            m = fsio.read_json(self.store / "manifests" / f"{mid}.json", None)
        except fsio.CorruptFile:
            return None
        return m if isinstance(m, dict) else None

    def _pre_post(self, t: dict, live: bool = False) -> tuple:
        """(pre, post) of a turn, whatever format it was written in."""
        if "before" not in t:
            if live and not self._done(t) and t.get("mode") == "scan":
                before = self._begin_manifest(t)
                after = self._scan(store=False, persist=False) if before is not None else None
                if after is not None:
                    paths = self._paths_differing(before, after)
                    return ({p: _val(before, p) for p in paths}, {p: _val(after, p) for p in paths})
            return t.get("pre") or {}, t.get("post") or {}
        if not t.get("after"):
            return {}, {}
        if t["n"] not in self._legacy:
            a, b = self._manifest(t["before"]), self._manifest(t["after"])
            if a is None or b is None:
                raise ValueError(f"The saved Undo record of turn {t['n']} is missing or damaged.")
            paths = [c["path"] for c in t.get("changed") or []]
            self._legacy[t["n"]] = ({p: _val(a, p) for p in paths}, {p: _val(b, p) for p in paths})
        return self._legacy[t["n"]]

    @staticmethod
    def _paths_differing(a: dict, b: dict) -> list:
        return [p for p in sorted(set(a) | set(b)) if not p.endswith("/") and a.get(p) != b.get(p)]

    def _text(self, v, path: str):
        if not v:
            return []
        if not _stored(v):
            return None                          # exists, contents not stored: shown like a binary file
        try:
            data = self._get(_sha(v))
        except MissingObject:
            try:
                data = (self.root / path).read_bytes()
            except OSError:
                return None
            if hashlib.sha1(data).hexdigest() != _sha(v):
                return None
        if b"\0" in data[:8000]:
            return None
        return data.decode("utf-8", "replace").splitlines()

    def diff(self, turn: int | None = None, max_chars: int = 400_000) -> dict:
        """Unified diff for one turn, or for the whole thread (turn None: first turn's start to now). Writes nothing."""
        turns = self._load()["turns"]
        if not turns:
            return {"files": [], "patch": "", "note": self.disabled or "No changes recorded yet."}
        amb = set()
        if turn is None:
            a, b = {}, {}
            for t in sorted(turns, key=lambda x: x["n"]):
                if t.get("pruned"):
                    continue
                try:
                    pre, post = self._pre_post(t, live=True)
                except ValueError:
                    continue
                for p in sorted(post):
                    if pre.get(p) == post[p] and p not in a:
                        continue
                    a.setdefault(p, pre.get(p))
                    b[p] = post[p]
                amb |= {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        else:
            t = next((x for x in turns if x["n"] == turn), None)
            if not t:
                raise ValueError("No such turn.")
            if t.get("pruned"):
                return {"files": [c | {"add": 0, "del": 0, "binary": True} for c in t.get("changed") or []],
                        "patch": "", "note": "This turn is too old to show its changes."}
            a, b = self._pre_post(t, live=True)
            amb = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        files, chunks, size = [], [], 0
        for path in sorted(set(a) | set(b)):
            if a.get(path) == b.get(path):
                continue
            ch = {"path": path, "status": _status(a.get(path), b.get(path))}
            if path in amb:
                ch["ambiguous"] = True
            old, new = self._text(a.get(path), path), self._text(b.get(path), path)
            if old is None or new is None:
                files.append(ch | {"add": 0, "del": 0, "binary": True})
                chunks.append(f"diff --meshpool a/{path} b/{path}\nBinary file {ch['status']}\n")
                continue
            lines = list(difflib.unified_diff(old, new, f"a/{path}", f"b/{path}", n=3, lineterm=""))
            add = sum(1 for x in lines if x.startswith("+") and not x.startswith("+++"))
            rem = sum(1 for x in lines if x.startswith("-") and not x.startswith("---"))
            files.append(ch | {"add": add, "del": rem})
            text = "\n".join(lines) + "\n"
            if size + len(text) <= max_chars:
                chunks.append(text)
                size += len(text)
        return {"files": files, "patch": "".join(chunks), "note": ""}

    # ---------- undo ---------------------------------------------------------------------------------------------------
    def revert_to_before(self, turn: int, dry: bool = False) -> dict:
        """Undo the file changes the agent made in `turn` and every later turn. Only files those turns changed are
        touched, and only while they still hold what the agent left: files the user (or another tool) created or
        edited since stay as they are and are listed in "kept". Whatever Undo deletes or overwrites is first copied to
        "backup". Folders those turns made go too once empty ("removed_folders"); one with files in it is left, with a
        note. Returns what changed on disk."""
        turn = int(turn)
        with self._lk:
            idx = self._load()
            turns = idx["turns"]
            t = next((x for x in turns if x["n"] == turn), None)
            if not t:
                raise ValueError("No such turn.")
            if self.disabled:
                raise ValueError(self.disabled)
            later = [x for x in turns if x["n"] >= turn]
            if any(x.get("pruned") for x in later):
                raise ValueError(f"This turn is too old to undo: meshpool keeps the last {undo_turns()} turns "
                                 "undoable. Undo by hand or with Git.")
            agent_left: dict = {}      # path -> value the agent's last change left
            target: dict = {}          # path -> value before the agent's first change
            amb: set = set()
            made: set = set()          # folders those turns made
            outside: list = []         # files those turns wrote outside this folder: Undo cannot restore them
            for x in sorted((x for x in later if self._done(x)), key=lambda x: x["n"]):
                made.update(x.get("dirs") or [])
                outside += [p for p in x.get("outside") or [] if p not in outside]
                pre, post = self._pre_post(x)
                for ch in x.get("changed") or []:
                    p = ch["path"]
                    agent_left[p] = post.get(p)
                    target.setdefault(p, pre.get(p))
                    if ch.get("ambiguous"):
                        amb.add(p)
            # what the last Undo could not finish: files it already put back (meshpool's own writes, for older turns too)
            back, tried = idx.get("back") or {}, idx.get("refused") or []
            for x in sorted((x for x in idx.get("unfinished") or [] if x["n"] >= turn), key=lambda x: x["n"]):
                newer = {c["path"] for y in later if y["n"] > x["n"] for c in y.get("changed") or []}
                for p in x["post"]:
                    after = next((y for y in later if y["n"] > x["n"] and any(c["path"] == p for c in y.get("changed") or [])),
                                 None)
                    if after is not None and not _same(self._pre_post(after)[0].get(p), x["post"][p]):
                        continue                                # edited by the person since: that text is what goes back
                    if p not in newer:
                        agent_left[p] = x["post"][p]
                    if p not in {c["path"] for y in later if y["n"] < x["n"] for c in y.get("changed") or []}:
                        target[p] = x["pre"].get(p)
            restored, deleted, kept, notes = [], [], [], []

            def keep(path: str, why: str = ""):
                kept.append(path)
                if why:
                    notes.append(f"{path}: {why}")

            rules = _ignore_rules(self.root)
            now = {p: self._value_of(p, rules, store=False) for p in agent_left}
            if self._case_insensitive():
                # a case-only rename (calc.py -> Calc.py): looked up by name, the old name finds the renamed file here,
                # so it looked untouched; it is gone under its own name
                for path in [p for p, v in now.items() if v is not None]:
                    try:
                        names = os.listdir((self.root / path).parent)
                    except OSError:
                        continue
                    if path.rsplit("/", 1)[-1] not in names:
                        now[path] = None
            # 1. decide every action first, touching nothing
            unlinks, writes = [], []
            for path, left in sorted(agent_left.items()):
                cur, tgt = now[path], target.get(path)
                if path in amb:
                    keep(path, AMBIGUOUS_NOTE)
                elif cur is not None and not _hashed(cur):      # can't tell what it holds now
                    keep(path, _why_untracked(cur))
                elif _same(cur, tgt):                           # back already: an Undo that a locked file cut short
                    continue
                elif not _same(cur, left) and not (path in back and _same(cur, back[path])):   # changed after the agent: not ours to undo
                    keep(path, CHANGED_AFTER if cur is not None else GONE_AFTER)
                elif tgt is not None and not _stored(tgt):      # its earlier state was never stored
                    keep(path, _why_unsaved(tgt, cur is None))
                elif tgt is not None:
                    if not _same(cur, tgt):
                        writes.append(path)
                elif cur is not None:
                    unlinks.append(path)
            if writes and self._case_insensitive():
                gone = {p.lower() for p in unlinks}
                for path in list(writes):
                    other = self._case_twin(path)
                    if other and path.lower() not in gone:
                        writes.remove(path)
                        keep(path, f"{other} now takes its name on this disk (names ignore case here), so it was left as is")

            moved = self._same_now({p: agent_left[p] for p in kept if f"{p}: {GONE_AFTER}" in notes})
            gone = [p for p in kept if now.get(p, "") is None]      # kept, and no longer there: "stays as it is" is not true of it
            # Mac and Linux put a file back under an open window, and that window's next save brings the change back: said, never refused,
            # because a lock file a crash left behind would stop Undo for good
            from meshpool_harness.core.permrules import office_lock
            opened = [p for p in sorted(writes + unlinks) if office_lock(self.root / p)]
            if dry:
                # QA report: the dialog before Undo listed every file as one that would change, then Undo kept the
                # ones edited since. The same decisions, made without touching anything, for the dialog to show.
                return {"restore": sorted(writes), "delete": sorted(unlinks), "kept": list(kept), "gone": gone, "notes": list(notes),
                        "outside": list(outside), "open": opened, "moved": moved}
            # Windows: a file open in Word or Excel can be neither replaced nor deleted. Said before anything is touched:
            # Undo used to put the others back, drop the turn from its list and leave this one for good, with no second try
            from meshpool_harness import winlock
            held = [p for p in sorted(writes + unlinks) if winlock.held(self.root / p)]
            if any(p not in tried for p in held):               # the second time it goes on without them
                idx["refused"] = sorted({*tried, *held})
                self._dirty = True
                self._flush()
                names = ", ".join(Path(p).name for p in held[:3]) + (" and more" if len(held) > 3 else "")
                raise ValueError(f"{names} {'is' if len(held) == 1 else 'are'} open in another program (for example Word "
                                 "or Excel). Close it there, then undo again. Nothing was changed.")
            # 2. apply: removals first (so a case-only rename or a file<->folder swap can be put back), then writes
            stamp = time.strftime("%Y%m%d-%H%M%S")
            bdir = self.store / "undone" / stamp
            for i in itertools.count(2):
                if not bdir.exists():
                    break
                bdir = self.store / "undone" / f"{stamp}-{i}"
            copied, failed = [], []                             # failed: the system refused them, half way through

            def backup(path: str) -> bool:
                p = self.root / path
                if p.is_symlink() or not p.is_file():
                    return True
                try:
                    dst = bdir / path
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    shutil.copy2(p, dst)
                    copied.append(path)
                    return True
                except OSError:
                    return False

            for path in held:
                keep(path, "it is still open in another program, so it was not undone")
                failed.append(path)
            unlinks, writes = [p for p in unlinks if p not in held], [p for p in writes if p not in held]
            for path in sorted(unlinks, reverse=True):
                p = self.root / path
                try:
                    if not self._inside(p.parent):
                        keep(path, "it is behind a link that points outside the project, so it was left as is")
                        continue
                    if not backup(path):
                        keep(path, "couldn't save a copy of it first, so it was left as is")
                        continue
                    p.unlink()
                    deleted.append(path)
                except OSError as e:
                    keep(path, f"couldn't delete it ({e.strerror or e})")
                    failed.append(path)
            blocked = {k.lower(): k for k in kept} if self._case_insensitive() else {}
            for path in writes:
                p = self.root / path
                clash = blocked.get(path.lower())
                if clash and clash != path:       # the other-case name could not be removed and is this same file here
                    keep(path, f"{clash} still has its name on this disk (names ignore case here), so it was left as is")
                    if clash in failed:
                        failed.append(path)
                    continue
                try:
                    if not self._inside(p.parent):
                        keep(path, "it is behind a link that points outside the project, so it was left as is")
                        continue
                    try:
                        data = self._get(_sha(target[path]))
                    except MissingObject:
                        keep(path, "its earlier copy is missing or damaged, so it was left as is")
                        continue
                    if p.is_symlink():
                        p.unlink()                # replace the link, never write through it
                    elif p.is_dir():
                        # a folder now stands where the file was, so it was made after the turn began: remove it only
                        # if nothing but empty folders is left in it
                        if not self._remove_empty_tree(p):
                            keep(path, "a folder with other files in it now has its name, so it was left as is")
                            continue
                    if not backup(path):
                        keep(path, "couldn't save a copy of it first, so it was left as is")
                        continue
                    p.parent.mkdir(parents=True, exist_ok=True)
                    # atomic: a full disk or a crash mid-Undo leaves the file as it was, never cut short (a link was
                    # removed above, so this writes a file of its own, never through the link)
                    fsio.atomic_write_bytes(p, data, fsync=False, mode=_mode(target[path]), keep_links=True)
                    restored.append(path)
                except OSError as e:
                    keep(path, f"couldn't put it back ({getattr(e, 'strerror', None) or e})")
                    failed.append(path)
            # 2b. copies of files the user attached in those turns (OM-03), while they hold what was attached
            for a in [a for x in later for a in (x.get("attached") or []) if isinstance(a, dict)]:
                path = str(a.get("path") or "")
                p = self.root / path
                if not path or path in deleted or p.is_symlink() or not p.is_file() or not self._inside(p.parent):
                    continue
                if not a.get("sha") or _plain_sha(self.root, path) != a["sha"]:
                    keep(path, "a copy of a file you attached; it changed after that, so it was left as is")
                    continue
                if not backup(path):
                    keep(path, "couldn't save a copy of it first, so it was left as is")
                    continue
                try:
                    p.unlink()
                    deleted.append(path)
                except OSError as e:
                    keep(path, f"couldn't delete it ({e.strerror or e})")
                    failed.append(path)
            # 3. the folders those turns made, deepest first, once empty; one with anything in it stays
            removed_dirs = []
            for d in sorted(made, reverse=True):
                p = self.root / d
                if d in kept or p.is_symlink() or not p.is_dir() or not self._inside(p.parent):
                    continue
                try:
                    p.rmdir()
                    removed_dirs.append(d)
                except OSError as e:
                    try:
                        full = next(p.iterdir(), None) is not None
                    except OSError:
                        full = False
                    notes.append(f"{d}/: a turn made this folder, but it has files in it now, so it was left as is"
                                 if full else f"{d}/: couldn't remove this folder ({e.strerror or e})")
            cache = self._load_cache()
            for path in restored + deleted:
                cache.pop(path, None)
                note_foreign_write(self.root, path, str(self.store), shared=self.shared)
            self._cache_dirty = True
            if any(p not in tried for p in failed):             # the turn stays in the list, so Undo can finish it
                idx["back"] = {**back, **{p: target.get(p) for p in restored}, **{p: None for p in deleted}}
                idx["refused"] = sorted({*tried, *failed})
                self._dirty = True
                self._flush()
                self._save_cache(True)
                self._trim_backups()
                raise ValueError(_half_undone(restored, deleted, failed))
            # refused again: one file must not hold up the rest or the older turns. It is listed as not undone, an older
            # turn's Undo tries it once more, and its earlier version is put with the copies Undo keeps
            idx.pop("back", None)
            put = {**(idx.get("put_back") or {}), **{p: h for p in restored if (h := _hashed(target.get(p)))}}
            idx["put_back"] = dict(list(put.items())[-200:])
            idx["unfinished"] = [x for x in idx.get("unfinished") or [] if x["n"] < turn]
            if failed:
                failed = [p for p in dict.fromkeys(failed) if p in agent_left]
                idx["unfinished"].append({"n": turn, "pre": {p: target.get(p) for p in failed},
                                          "post": {p: agent_left[p] for p in failed}})
                for p in failed:
                    with contextlib.suppress(MissingObject, OSError):
                        if _stored(target.get(p)):
                            f = bdir / "not put back" / p
                            f.parent.mkdir(parents=True, exist_ok=True)
                            f.write_bytes(self._get(_sha(target[p])))
                            copied.append(p)
            else:
                idx.pop("refused", None)
            commits = _undo_commits(self.root, [x for x in later if self._done(x)], kept)
            idx["turns"] = [x for x in turns if x["n"] < turn]
            # the person's version of a file those turns wrote stays, and no turn in the list tells of it any more
            why = set(notes)
            mine = {p: {"n": turn, "left": agent_left[p]} for p in kept
                    if why & {f"{p}: {CHANGED_AFTER}", f"{p}: {GONE_AFTER}"} and _hashed(agent_left.get(p))}
            if mine or idx.get("theirs"):
                idx["theirs"] = {**(idx.get("theirs") or {}), **mine}
            self._legacy.clear()
            self._dirty = True
            self._prune()
            self._flush()
            self._save_cache(True)
            self._trim_backups()
        self.gc()
        out = {"restored": restored, "deleted": deleted, "kept": kept, "message_index": t.get("message_index")}
        if gone := [p for p in kept if now.get(p, "") is None]:
            out["gone"] = gone
        if moved:
            out["moved"] = moved
        if outside:
            out["outside"] = outside
        if opened := [p for p in opened if p in restored or p in deleted]:
            out["open"] = opened
        if removed_dirs:
            out["removed_folders"] = removed_dirs
        if notes:
            out["notes"] = notes
        if copied:
            out["backup"] = str(bdir)
        out.update(commits)
        return out

    def _trim_backups(self) -> None:
        d = self.store / "undone"
        try:
            names = sorted(x.name for x in d.iterdir() if x.is_dir())
        except OSError:
            return
        for n in names[:-BACKUPS_KEEP]:
            shutil.rmtree(d / n, ignore_errors=True)

    def _case_twin(self, path: str) -> str | None:
        """Another file in the same folder whose name differs from `path` only in case."""
        p = self.root / path
        try:
            for e in os.scandir(p.parent):
                if e.name != p.name and e.name.lower() == p.name.lower() and not e.is_dir(follow_symlinks=False):
                    return (path.rpartition("/")[0] + "/" if "/" in path else "") + e.name
        except OSError:
            pass
        return None

    # ---------- garbage collection ----------------------------------------------------------------------------------
    def _marks(self):
        """Shas still referenced by any chat's turns or the stat cache, or None when something is unreadable."""
        marks: set = set()

        def add(v):
            s = _sha(v)
            if s:
                marks.add(s)

        def add_turns(turns):
            for t in turns:
                for k in ("pre", "post"):
                    for v in (t.get(k) or {}).values():
                        add(v)

        try:
            reg = fsio.read_json(self.shared / "chats.json", {}) or {}
        except fsio.CorruptFile:
            return None, []
        dead = []
        for sp in list(reg):
            if Path(sp) == self.store:
                continue
            d = Path(sp)
            if not d.exists():
                dead.append(sp)
                continue
            raw = None
            for f in (d / "turns.json", d / "turns.json.bak"):
                try:
                    raw = fsio.read_json(f, None)
                    break
                except fsio.CorruptFile:
                    continue
            else:
                return None, []
            if isinstance(raw, dict):
                raw = (raw.get("turns") or []) + (raw.get("unfinished") or [])
            add_turns([t for t in raw or [] if isinstance(t, dict)])
            with contextlib.suppress(Exception):
                o = fsio.read_json(d / "open.json", None)
                for v in ((o or {}).get("files") or {}).values():
                    add(v)
        add_turns(self._load()["turns"] + (self._load().get("unfinished") or []))
        for v in (self._begin or {}).values():
            add(v)
        try:
            disk = fsio.read_json(self.stat_path, {}) or {}
        except fsio.CorruptFile:
            return None, []
        for e in list(disk.values()) + list((self._cache or {}).values()):
            if isinstance(e, list) and len(e) == 3:
                marks.add(e[2])
        return marks, dead

    def gc(self, force: bool = False) -> dict:
        """Delete saved copies nothing refers to any more (older than an hour). At most every 10 minutes unless forced."""
        key = str(self.shared)
        now = time.time()
        if not force and now - _LAST_GC.get(key, 0) < GC_EVERY:
            return {}
        _LAST_GC[key] = now
        try:
            self._save_cache(True)
            with fsio.file_lock(self.shared / "gc", timeout=30 if force else 2):
                marks, dead = self._marks()
                if marks is None:
                    return {}
                deleted = kept = 0
                try:
                    subs = list(os.scandir(self.objects))
                except OSError:
                    subs = []
                for sd in subs:
                    if not sd.is_dir():
                        continue
                    for e in os.scandir(sd.path):
                        sha = sd.name + e.name
                        try:
                            old = e.stat().st_mtime < now - GC_GRACE
                        except OSError:
                            continue
                        if sha in marks or not old:
                            kept += 1
                            continue
                        with contextlib.suppress(OSError):
                            os.unlink(e.path)
                            deleted += 1
                    with contextlib.suppress(OSError):
                        os.rmdir(sd.path)
                if dead:
                    def drop(d):
                        for s in dead:
                            d.pop(s, None)
                    with contextlib.suppress(Exception):
                        fsio.update_json(self.shared / "chats.json", drop, default={}, timeout=5, private=True)
                return {"deleted": deleted, "kept": kept}
        except (OSError, TimeoutError):
            return {}

    def _inside(self, p: Path) -> bool:
        try:
            Path(os.path.realpath(p)).relative_to(self.root)
            return True
        except ValueError:
            return False

    @staticmethod
    def _remove_empty_tree(d: Path) -> bool:
        for dirpath, dirnames, filenames in os.walk(d, topdown=False):
            if filenames:
                return False
            try:
                os.rmdir(dirpath)
            except OSError:
                return False
        return True

    def _case_insensitive(self) -> bool:
        name = self.root.name
        if name.swapcase() != name:
            alt = self.root.parent / name.swapcase()
            try:
                return alt.exists() and os.path.samefile(alt, self.root)
            except OSError:
                return False
        try:
            self.store.mkdir(parents=True, exist_ok=True)
            probe = self.store / "CaseProbe.tmp"
            probe.write_bytes(b"")
            try:
                return (self.store / "caseprobe.tmp").exists()
            finally:
                probe.unlink()
        except OSError:
            return False
