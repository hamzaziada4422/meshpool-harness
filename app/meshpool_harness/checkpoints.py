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
import hashlib
import itertools
import json
import os
import re
import shutil
import socket
import stat
import threading
import time
import zlib
from pathlib import Path

from meshpool_harness import cloudfile, fsio, fsnames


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


# Manifest values: "<sha>:<octal mode>" for a stored file (old manifests: "<sha>"), "!sha:<sha>:<octal mode>" for a
# file too big to keep a copy of whose hash is known (Undo can remove it when a turn made it, not put back an earlier
# version), or a "!..." marker for a path that exists but whose contents are unknown. Keys ending in "/" are folders that
# were not walked (ignored or a link): everything under them existed, contents unknown.
HASHED = "!sha:"


UNSEEN = "!unreadable"              # a file, or with a "/" a folder, that is there and could not be read
ONLINE = "!online"                  # a cloud folder's file whose contents are not on this computer
MAYBE_NOTE = ("it may be one of your own files, moved or renamed: meshpool could not see all of them when the turn began, so "
              "it was left as is")


def _blind(manifest: dict, path: str) -> bool:
    """The scan could not see what `path` held: it, or a folder above it, was not readable or only in the cloud.
    A file that shows up later under it was there all along: Undo deleted the files of a folder that macOS let
    meshpool read only in the middle of a turn, as if the agent had made them."""
    parts = path.split("/")
    return manifest.get(path) in (UNSEEN, ONLINE) or \
        any(manifest.get("/".join(parts[:i]) + "/") == UNSEEN for i in range(1, len(parts)))


_UNDOING: set = set()                 # stores whose Undo is at work now, in this process (one chat has several Checkpoints objects)


def _identity(path, st) -> list:
    """What tells a file from every other, whatever its name: [device, inode, when it was made, size, modified time]."""
    return [st.st_dev, st.st_ino, fsnames.born(path), st.st_size, st.st_mtime_ns]


def _is(one: list, two: list) -> bool:
    """Both are the same file. An inode is given to a new file once its file is gone, so the time it was made must be
    the same too, or where the disk does not keep that, its size and modified time."""
    if one[:2] != two[:2]:
        return False
    return one[2] == two[2] if one[2] is not None and two[2] is not None else one[3:] == two[3:]


def _link(links: list, path: str, who: list) -> dict | None:
    """The record of `path` as a second name of that file, in [{"path", "id", "of"}]."""
    return next((x for x in links if x["path"] == path and _is(x["id"], who)), None)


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
    if v == ONLINE:
        return "it is only in the cloud now, not on this computer, so it was left as is"
    if isinstance(v, str) and v.startswith("!big"):
        return f"it is over {MAX_HASH // 1_000_000} MB, too large for Undo to track, so it was left as is"
    return "Undo could not read it, so it was left as is"


def _why_unsaved(v) -> str:
    """Why Undo has no earlier version of a file to put back, in plain words."""
    if _hashed(v) or (isinstance(v, str) and v.startswith("!big")):
        return "Undo can't put back its earlier version: the file is too large to keep a copy of, so it was left as is"
    if v == "!ignored":
        return "your .gitignore left it out, so Undo kept no earlier version and left it as is"
    if v == "!link":
        return "it was a link before, so Undo left it as is"
    if v == ONLINE:
        return "its earlier version was only in the cloud, not on this computer, so it was left as is"
    return "its earlier version wasn't saved, so it was left as is"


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
        folder = fsnames.real(full.parent, root)            # spelled as a scan spells it: one file, one entry
        rel = (folder / fsnames.listed(folder, full.name)).relative_to(root).as_posix()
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
            fsio.update_json(path, fn, default={}, timeout=5, private=True)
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
        self.should_stop = None              # the agent's Stop, while one of its tools runs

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
    def _scan(self, store: bool = True, persist: bool = True, dirs: set | None = None, look: dict | None = None) -> dict | None:
        """Walk the folder (stat only; hash just the files whose size or mtime changed). -> manifest or None.
        `dirs`, when given, collects the folders walked (so a window can tell which ones a turn made). `look`: the
        inode of every file by its exact name ("ino"), and of what could not be seen what identifies it ("unseen")."""
        if self.disabled:
            return None
        cache = self._load_cache()
        rules = _ignore_rules(self.root)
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

        shut: list = []                     # folders that could not be listed (macOS asks first for Documents and Desktop)
        for dirpath, dirnames, filenames in os.walk(self.root, onerror=lambda e: None if isinstance(
                e, (FileNotFoundError, NotADirectoryError)) else shut.append(getattr(e, "filename", ""))):
            d = Path(dirpath)
            rel_d = "" if d == self.root else d.relative_to(self.root).as_posix()
            keep = []
            for n in dirnames:
                rel = f"{rel_d}/{n}" if rel_d else n
                if n in SKIP_DIRS or n.startswith(".meshpool"):
                    continue
                if (d / n).is_symlink():
                    if not note(rel + "/", "!link"):
                        return None
                    continue
                if _ignored(rel, True, rules):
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
                real = fsnames.placeholder_of(n)
                if real and real not in filenames:       # ".Report.pages.icloud": the file is there, its contents are in iCloud
                    if not note(f"{rel_d}/{real}" if rel_d else real, ONLINE):
                        return None
                    continue
                p = d / n
                try:
                    st = p.lstat()
                except OSError:
                    if not note(rel, "!unreadable"):
                        return None
                    continue
                if look is not None:
                    look["ino"][rel] = st.st_ino
                marker = ("!link" if stat.S_ISLNK(st.st_mode) else "!special" if not stat.S_ISREG(st.st_mode)
                          else "!ignored" if _ignored(rel, False, rules) else _big(st) if st.st_size > MAX_HASH else "")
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
                if fsnames.online_only(st):  # reading it would download it: a whole cloud folder at the first message
                    if prev:
                        new_cache[rel] = prev
                    if look is not None:
                        look["unseen"][rel] = _identity(p, st)
                    if not note(rel, ONLINE):
                        return None
                    continue
                try:
                    sha = self._file_sha(p, st.st_size, store)
                except OSError:
                    sha = ""
                    if look is not None:
                        look["unseen"][rel] = _identity(p, st)
                if not note(rel, sha + mode if sha else "!unreadable"):
                    return None
                if sha and st.st_mtime_ns < racy:
                    new_cache[rel] = [st.st_size, st.st_mtime_ns, sha]
                hashed = True
        for bad in shut:
            rel = os.path.relpath(bad or self.root, self.root).replace(os.sep, "/")
            if rel == "." or not note(rel + "/", UNSEEN):
                return None                  # the folder itself cannot be read: this turn is not tracked
            if look is not None:
                with contextlib.suppress(OSError):
                    st = os.lstat(self.root / rel)
                    look["unseen"][rel + "/"] = _identity(self.root / rel, st)
        if persist:
            if hashed or len(new_cache) != len(cache):
                self._cache_dirty = True
            self._cache = new_cache
            self._save_cache()
        return files

    def _value_of(self, rel: str, rules=None, store: bool = True, durable: bool = False):
        """The recorded value of one path now, the way a scan would see it."""
        parts = rel.split("/")
        if any(x in SKIP_DIRS or x.startswith(".meshpool") for x in parts[:-1]) or parts[-1] in SKIP_FILES:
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
        if fsnames.online_only(st) and not (prev and prev[0] == st.st_size and prev[1] == st.st_mtime_ns):
            if not store:                    # a look, for Undo or a list: not worth a download
                return ONLINE
            try:                             # its copy needs the download; Stop and the time limit hold here as well
                cloudfile.fetch(p, stop=self.should_stop)
            except OSError:
                return ONLINE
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
        w["dirs"], w["look"] = set(), {"ino": {}, "unseen": {}}
        w["before"] = self._scan(dirs=w["dirs"], look=w["look"])
        if w["before"] is None:
            _win_close(w)
            return None
        return w

    def _end_window(self, w) -> tuple:
        """-> (pre, post, ambiguous paths, folders made, unseen) for what changed since the window began. Folders are
        only booked when no other chat worked in the folder at the same time (it may have made them). unseen: see
        _unseen_now; None unless something could not be seen when the window began."""
        if not w:
            return {}, {}, set(), set(), None
        dirs, look = set(), {"ino": {}, "unseen": {}}
        after = self._scan(dirs=dirs, look=look)
        over = _win_close(w) if "id" in w else w.get("over", False)
        if after is None:
            return {}, {}, set(), set(), None
        before = w["before"]
        changed = [p for p in sorted(set(before) | set(after)) if not p.endswith("/") and before.get(p) != after.get(p)]
        made = set() if over or w.get("dirs") is None else {d for d in dirs - w["dirs"] if not _blind(before, d)}
        fw = _foreign_since(self.root, self.shared, w["start"])
        moved, unseen = set(), None
        if any(v in (ONLINE, UNSEEN) for v in before.values()):
            unseen, not_made = self._unseen_now(w, after, look["ino"], [p for p in changed if p not in fw], made)
            made -= not_made
            moved = {*unseen["links"], *(p for b, m in unseen["ids"].items() for p in (b, m["at"]))}
            changed = sorted({*changed, *moved})
        pre, post, amb = {}, {}, set()
        for path in changed:
            va = _val(after, path)
            gone = va is None and not _blind(after, path)
            if path not in moved:
                if _blind(before, path) and not gone and not self._written_since(path, w["start"]):
                    continue                # only seen now, not changed: a folder the person allowed, a download
                if after.get(path) in (ONLINE, UNSEEN) and not self._written_since(path, w["start"]):
                    continue                # the same file, sent back to the cloud or closed
            if _explained(fw.get(path), va):
                continue
            pre[path], post[path] = _val(before, path), va
            if over:
                amb.add(path)
        made = {d for d in made if not any(p.startswith(d + "/") for p in fw)}   # Meshpool's own writes made them
        return pre, post, amb, made, unseen

    def _unseen_now(self, w: dict, after: dict, ino: dict, changed: list, new_dirs: set) -> tuple:
        """({"ids": {old name: {"id": identity, "at": name now, "val": value}}, "links": {path: {"id", "of"}},
        "maybe": {path: value}}, folders not to call made). Where the files are now that could not be seen when the window began (only in the cloud, or closed).

        One rule: a file is its identity, not its name. The same file in another place was moved, whatever else happened
        to either name, and Undo takes it back ("ids"; "val" when its text could be read since and is still the old one).
        A second name it was given (a hard link) is one of "links": Undo takes that name away.
        What cannot be followed so is only suspected ("maybe"), and Undo leaves it: a file out of a closed folder, or a
        copy. Of an unseen file that is still in its place and was written to (a log, a database's folder) nothing
        follows for the turn's other files, except for one that is older than the turn or has that file's size or time.
        When one is gone and not found, every new file may be a copy of it."""
        before, start, look = w["before"], w["start"], w.get("look")
        ids, maybe, links, by_ino = {}, {}, {}, {}
        used: set = set()
        for p, n in ino.items():
            by_ino.setdefault(n, []).append(p)
        left, gone, sizes, times, moved_dirs = False, look is None, set(), set(), set()

        def here(p, want) -> bool:
            try:
                return _is(want, _identity(self.root / p, os.lstat(self.root / p)))
            except OSError:
                return False
        for p in [p for p, v in before.items() if v in (ONLINE, UNSEEN)]:
            want = (look or {}).get("unseen", {}).get(p)
            if p.endswith("/"):
                d = p.rstrip("/")
                if (self.root / d).is_dir() and (want is None or here(d, want)):
                    left = left or self._written_since(d, start) or any(
                        self._written_since(os.path.relpath(os.path.join(x, n), self.root), start)
                        for x, dirs, files in os.walk(self.root / d) for n in dirs + files)
                    continue
                hits = [q for q in new_dirs if want and here(q, want)]
                moved_dirs.update(hits)
                left, gone = True, gone or not hits
                continue
            at = [q for q in by_ino.get(want[1], []) if here(q, want)] if want else []
            new = [q for q in at if q != p and not _is(want, (look["unseen"].get(q) or [None] * 5))]     # not its name before
            for q in new:
                links.setdefault(q, {"id": want, "of": p})
            new = [q for q in new if q not in used]
            if p in at:
                if not self._written_since(p, start):
                    continue
            elif at and not new:
                continue                         # one of its names was removed, the file is there under another
            elif at:
                q = min(new, key=lambda q: (before.get(q) is not None, q))
                used.add(q)
                st = os.lstat(self.root / q)
                same = [st.st_size, st.st_mtime_ns] == want[3:]
                ids[p] = {"id": want, "at": q, "val": after[q] if same and _stored(after.get(q)) else None}
                continue
            elif _blind(after, p) or p in after and want is None:
                continue                         # in a folder that is closed now, or back in the cloud (.name.icloud)
            elif p not in after:
                gone = True
            left = True
            if want and want[3]:
                sizes.add(want[3])
                times.add(want[4])
        links = {q: x for q, x in links.items() if q not in used}
        taken = {*used, *links}
        if left or gone:
            seen = set((look or {}).get("ino", {}).values())
            for p in changed:
                if p in taken or after.get(p) is None or _blind(before, p):
                    continue
                try:
                    st = os.lstat(self.root / p)
                except OSError:
                    continue
                if not (any(p.startswith(d + "/") for d in moved_dirs) or gone and before.get(p) is None
                        or st.st_size in sizes or st.st_mtime_ns in times):
                    if st.st_ino in seen:        # a file that was seen, under another name or edited in place
                        continue
                    birth = fsnames.born(self.root / p)
                    if st.st_mtime >= start - 1 and (birth is None or birth >= start - 0.05):
                        continue
                maybe[p] = after[p]
        not_made = set()
        for d in new_dirs if left or gone else ():
            with contextlib.suppress(OSError):
                if gone or d in moved_dirs or os.lstat(self.root / d).st_mtime < start - 1 or \
                        (fsnames.born(self.root / d) or start) < start - 0.05:
                    not_made.add(d)
        return {"ids": ids, "links": links, "maybe": maybe}, not_made

    def _written_since(self, rel: str, start: float) -> bool:
        """The file's modified time is later than `start` (its download or a changed permission leaves that alone)."""
        try:
            return (self.root / rel).lstat().st_mtime >= start - 1
        except OSError:
            return False

    def _book(self, t: dict, pre: dict, post: dict, amb=(), made=(), unseen=None) -> None:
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
            t["post"].update(post)
            for p, m in ((unseen or {}).get("ids") or {}).items():
                known = next((x for x in (t.get("ids") or {}).values() if x["at"] == p and _is(x["id"], m["id"])), None)
                link = _link(t.get("links") or [], p, m["id"])
                if link:                                # a second name the turn gave it, renamed
                    t["links"].append({**link, "path": m["at"]})
                elif known is None:
                    t.setdefault("ids", {}).setdefault(p, m)
                else:                                   # moved on by a later step of the turn
                    known.update(at=m["at"], val=known["val"] or m["val"])
            for q, x in ((unseen or {}).get("links") or {}).items():
                if not _link(t.get("links") or [], q, x["id"]):
                    t.setdefault("links", []).append({"path": q, **x})
            for p, v in ((unseen or {}).get("maybe") or {}).items():
                t.setdefault("maybe", {}).setdefault(p, v)
            t["changed"] = self._changed(t, set(amb))
            self._dirty = True

    @staticmethod
    def _changed(t: dict, amb=()) -> list:
        old = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        out = []
        moved = {p for b, m in (t.get("ids") or {}).items() for p in (b, m["at"])}      # two unread files that swapped names
        for p in sorted(t.get("post") or {}):
            a, b = (t.get("pre") or {}).get(p), t["post"][p]
            if a == b and (a is None or p not in moved):
                continue
            c = {"path": p, "status": _status(a, b)}
            if p in old or p in amb:
                c["ambiguous"] = True
            out.append(c)
        return out

    # ---------- turns ------------------------------------------------------------------------------------------------
    def begin_turn(self, title: str, message_index: int | None = None, event_index: int | None = None) -> dict | None:
        with self._lk:
            self.finish_undo()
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
                 "event_index": event_index, "pre": {}, "post": {}, "changed": [], "done": False, "mode": self.mode}
            head = _git_head(self.root)
            if head:
                t["git"] = head                        # where the repository's branch was: Undo takes back its commits
            idx["turns"].append(t)
            self._dirty = True
            self._register()
            self._flush()
            if self.mode == "scan":
                with contextlib.suppress(OSError):
                    fsio.atomic_write_json(self.store / "open.json", {"n": n, "time": t["time"], "files": self._begin,
                                                                       "unseen": self._win["look"]["unseen"]},
                                           indent=None, fsync=False, separators=(",", ":"), private=True)
            self._save_cache(True)
            return dict(t)

    def end_turn(self):
        with self._lk:
            t = self._open_turn()
            if t is None:
                return
            if self.mode == "scan":
                w = self._win
                if w is None:
                    before = self._begin_manifest(t)
                    w = {"before": before, "start": t["time"], "over": False, "look": self._begin_look()} \
                        if before is not None else None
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

    def _begin_look(self) -> dict | None:
        try:
            raw = fsio.read_json(self.store / "open.json", None)
        except fsio.CorruptFile:
            return None
        return {"ino": {}, "unseen": raw["unseen"]} if isinstance(raw, dict) and isinstance(raw.get("unseen"), dict) else None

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
            for k in ("pre", "post", "before", "after", "dirs", "ids", "links", "maybe"):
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
                 "event_index": t.get("event_index")} for t in self._load()["turns"]]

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
            typed = os.path.normpath(str(p)).replace(os.sep, "/")
            if r and r != typed:                 # one file under both names (a Mac): booked once
                with contextlib.suppress(OSError):
                    typed = r if os.path.samefile(self.root / r, self.root / typed) else typed
            for x in (r, typed if r and fsnames.same(r) == fsnames.same(typed) else None):    # a look-alike beside it, or
                if x and x not in out:                                                        # the chat's own under that name
                    out.append(x)
        return out

    @contextlib.contextmanager
    def tool(self, name: str, args: dict, read_only: bool = False):
        """Wrap one tool call (journal mode). See the module docstring."""
        t = None if (self.mode != "journal" or read_only) else self._open_turn()
        if t is None:
            yield
            return
        args = args if isinstance(args, dict) else {}
        if name in WRITE_TOOLS or name == "apply_patch":
            self._note_outside(t, name, args)
            with self._journal_paths(t, self._targets(name, args)):
                yield
            return
        w = self._begin_window()
        try:
            yield
        finally:
            self._book(t, *self._end_window(w))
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
        for m in (t.get("ids") or {}).values():      # a file that was moved here unread: its text, before it is written over
            if m["at"] in rels and not m["val"]:
                with contextlib.suppress(OSError):
                    v, st = val(m["at"], True), os.lstat(self.root / m["at"])
                    if _stored(v) and [st.st_size, st.st_mtime_ns] == m["id"][3:]:
                        m["val"] = v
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
                                         if not p.endswith("/") and before.get(p) != v and not v.startswith("!")
                                         and (not _blind(before, p) or self._written_since(p, t.get("time") or 0))]))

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
        return [p for p in sorted(set(a) | set(b)) if not p.endswith("/") and a.get(p) != b.get(p)
                and not _blind(a, p) and not _blind(b, p)]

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
        with self._lk:
            held = self.finish_undo()
            _UNDOING.add(str(self.store))
            try:
                return self._revert(int(turn), dry, held)
            finally:
                _UNDOING.discard(str(self.store))

    def _revert(self, turn: int, dry: bool, waiting: set) -> dict:
        with self._lk:
            idx = self._load()
            turns = idx["turns"]
            t = next((x for x in turns if x["n"] == turn), None)
            if not t:
                raise ValueError("No such turn.")
            if self.disabled:
                raise ValueError(self.disabled)
            half = idx.get("half") or [turn, turn]     # an Undo from there was stopped after it moved files
            first = next((x for x in turns if x["n"] == half[0]), None)
            if first and half[0] < turn <= half[1]:
                raise ValueError(f"An earlier Undo, back to before \"{first.get('title') or 'an earlier message'}\", is not "
                                 "finished. Undo from there again first. Nothing was changed.")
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
                if path not in kept:
                    kept.append(path)
                if why:
                    notes.append(f"{path}: {why}")

            rules = _ignore_rules(self.root)
            now = {p: self._value_of(p, rules, store=False) for p in agent_left}
            if self._case_insensitive():
                # a case-only rename (calc.py -> Calc.py): looked up by name, the old name finds the renamed file here,
                # so it looked untouched; it is gone under its own name
                names: dict = {}
                carried = {fsnames.fold(p): p for p, v in (idx.get("back") or {}).items() if v is not None and p not in agent_left}
                for path in [p for p, v in now.items() if v is not None]:
                    if not self._own_name(path, names):
                        other = carried.get(fsnames.fold(path))
                        if other:                 # an Undo that was stopped gave its folder the old name: the file is there
                            agent_left[other], target[other], now[other] = idx["back"][other], None, now[path]
                        now[path] = None
            # 1. decide every action first, touching nothing
            unlinks, writes, beside, moves, maybe, plan = [], [], [], {}, {}, None
            follow = [x for x in later if self._done(x)] + [x for x in idx.get("unfinished") or [] if x["n"] >= turn]
            was = dict(agent_left)
            if any(x.get("ids") or x.get("links") or x.get("maybe") for x in follow):
                plan, maybe = self._moves_to_take_back(follow, agent_left, target, now, amb, unlinks, beside, keep, waiting)
                moves = {m["at"]: m["old"] for m in plan["moves"]}
            linked = [x["path"] for x in plan["links"]] if plan else []
            for path, left in sorted(agent_left.items()):
                cur, tgt = now[path], target.get(path)
                if path in maybe and path not in amb and _same(cur, left):
                    held = maybe[path]                          # it may be the person's: it stays, with what was there
                    if cur is not None and (_hashed(cur) == _hashed(held) or not _hashed(held)):       # before beside it
                        if _stored(tgt):
                            beside.append((path, tgt))
                        keep(path, MAYBE_NOTE + ("; its earlier version is put beside it" if _stored(tgt) else ""))
                        continue
                    if _stored(held) and _stored(tgt):          # written over or moved on by a later step: its text comes back
                        beside.append((path, held))
                    elif _stored(held):
                        tgt = target[path] = held
                if path in amb:
                    keep(path, AMBIGUOUS_NOTE)
                elif cur is not None and not _hashed(cur):      # can't tell what it holds now
                    keep(path, _why_untracked(cur))
                elif _same(cur, tgt):                           # back already: an Undo that a locked file cut short
                    continue
                elif not _same(cur, left) and not (path in back and _same(cur, back[path])):   # changed after the agent: not ours to undo
                    keep(path, CHANGED_AFTER)
                elif tgt is not None and not _stored(tgt):      # its earlier state was never stored
                    keep(path, _why_unsaved(tgt))
                elif tgt is not None:
                    if not _same(cur, tgt):
                        writes.append(path)
                elif cur is not None:
                    unlinks.append(path)
            if writes and self._case_insensitive():
                gone = {fsnames.fold(p) for p in [*unlinks, *moves, *linked]}
                for path in list(writes):
                    other = self._case_twin(path)
                    if other and fsnames.fold(path) not in gone:
                        writes.remove(path)
                        keep(path, f"{other} now takes its name on this disk (names ignore case here), so it was left as is")

            if dry:
                # QA report: the dialog before Undo listed every file as one that would change, then Undo kept the
                # ones edited since. The same decisions, made without touching anything, for the dialog to show.
                return {"restore": sorted({*writes, *moves.values()}),
                        "delete": sorted({*unlinks, *linked, *moves} - {*writes, *moves.values()}), "kept": list(kept), "notes": list(notes),
                        "outside": list(outside)}
            # Windows: a file open in Word or Excel can be neither replaced nor deleted. Said before anything is touched:
            # Undo used to put the others back, drop the turn from its list and leave this one for good, with no second try
            from meshpool_harness import winlock
            held = [p for p in sorted({*writes, *unlinks, *moves}) if winlock.held(self.root / p)]
            if any(p not in tried for p in held):               # the second time it goes on without them
                idx["refused"] = sorted({*tried, *held})
                self._dirty = True
                self._flush()
                names = ", ".join(Path(p).name for p in held[:3]) + (" and more" if len(held) > 3 else "")
                raise ValueError(f"{names} {'is' if len(held) == 1 else 'are'} open in another program (for example Word "
                                 "or Excel). Close it there, then undo again. Nothing was changed.")
            # 2. apply: removals first (so a case-only rename or a file<->folder swap can be put back), then the person's
            # own files back under their names, then writes
            stamp = time.strftime("%Y%m%d-%H%M%S")
            bdir = self.store / "undone" / stamp
            for i in itertools.count(2):
                if not bdir.exists():
                    break
                bdir = self.store / "undone" / f"{stamp}-{i}"
            if moves or linked:
                # from here on the moves can be finished by whoever comes next, whatever stops this Undo (finish_undo)
                plan.update(made=sorted(made), backup=str(bdir), turns=[turn, turns[-1]["n"]],
                            clear={p: now[p] for p in unlinks if now.get(p)})
                try:
                    fsio.atomic_write_json(self.store / "undo.json", plan, indent=None, private=True)
                except OSError as e:
                    raise ValueError(f"Undo did not start: meshpool could not save what it is about to do ({e.strerror or e}). "
                                     "Nothing was changed.") from e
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
            deleted = [p for p in deleted if p not in moves.values()]
            for path, old, why in self._run_plan(plan) if moves or linked else ():
                if why:
                    keep(path, f"it is your own {old}, and it couldn't be moved back ({why})" if old else
                         f"couldn't take this second name of your own file away ({why})")
                    failed.append(path)
                    writes = [p for p in writes if p not in (path, old)]
                    continue
                if old:
                    restored.append(old)
                if path not in writes and path not in moves.values():
                    deleted.append(path)
            back = idx.get("back") or {}
            for path, held in beside:
                p = self.root / path
                there = False                     # put there by the first try of an Undo that a locked file cut short
                for i in itertools.count(1):
                    q = p.with_name(f"{p.stem} (earlier version{f' {i}' if i > 1 else ''}){p.suffix}")
                    there = _plain_sha(self.root, q.relative_to(self.root).as_posix()) == _sha(held)
                    if there or not os.path.lexists(q):
                        break
                try:
                    if self._inside(p.parent) and not there:
                        p.parent.mkdir(parents=True, exist_ok=True)
                        fsio.atomic_write_bytes(q, self._get(_sha(held)), fsync=False, mode=_mode(held))
                        note_foreign_write(self.root, q, str(self.store), shared=self.shared)
                except OSError as e:
                    notes.append(f"{path}: its earlier version couldn't be put beside it ({e.strerror or e})")
            blocked = {fsnames.fold(k): k for k in kept} if self._case_insensitive() else {}
            for path in writes:
                p = self.root / path
                clash = blocked.get(fsnames.fold(path))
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
                    if self._case_insensitive():
                        self._folder_names_back(path, made)
                    p.parent.mkdir(parents=True, exist_ok=True)
                    # atomic: a full disk or a crash mid-Undo leaves the file as it was, never cut short (a link was
                    # removed above, so this writes a file of its own, never through the link)
                    fsio.atomic_write_bytes(p, data, fsync=False, mode=_mode(target[path]), keep_links=True)
                    if path not in restored:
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
                if self._case_insensitive() and not self._own_name(d, {}):
                    continue                    # it has its old name again (Docs, renamed docs by the turn)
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
            idx["unfinished"] = [x for x in idx.get("unfinished") or [] if x["n"] < turn]
            if failed:
                failed = [p for p in dict.fromkeys(failed) if p in agent_left]
                idx["unfinished"].append({"n": turn, "pre": {p: target.get(p) for p in failed},
                                          "post": {p: was.get(p) for p in failed},
                                          "ids": {o: m for x in reversed(follow) for o, m in (x.get("ids") or {}).items()
                                                  if o in [moves.get(p) for p in failed]},
                                          "links": [x for y in follow for x in y.get("links") or [] if x["path"] in failed]})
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
            still = {c["path"] for x in idx["turns"] for c in x.get("changed") or []}
            back = {p: v for p, v in back.items() if p in still}            # an older turn's names Undo emptied: still its work
            idx.pop("back", None)
            if back:
                idx["back"] = back
            if turn <= half[0]:
                idx.pop("half", None)
            for m in [m for x in idx["turns"] for m in (x.get("ids") or {}).values() if m["at"] in restored]:
                with contextlib.suppress(OSError):        # written anew: an earlier turn follows this file from now on
                    p = self.root / m["at"]
                    m["id"] = _identity(p, os.lstat(p))
            self._legacy.clear()
            self._dirty = True
            self._prune()
            self._flush()
            self._save_cache(True)
            self._trim_backups()
        self.gc()
        out = {"restored": restored, "deleted": deleted, "kept": kept, "message_index": t.get("message_index")}
        if outside:
            out["outside"] = outside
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

    def _where(self, ids: list) -> dict:
        """{n: exact paths} of the files with these identities, by the names their folders list."""
        inodes: dict = {}
        for n, m in enumerate(ids):
            inodes.setdefault(m["id"][1], []).append(n)
        out: dict = {}
        for d, dirs, files in os.walk(self.root):
            dirs[:] = [x for x in dirs if x not in SKIP_DIRS and not x.startswith(".meshpool")]
            for f in files:
                p = os.path.join(d, f)
                with contextlib.suppress(OSError):
                    st = os.lstat(p)
                    if st.st_ino in inodes:
                        who = _identity(p, st)
                        for n in inodes[st.st_ino]:
                            if _is(ids[n]["id"], who):
                                out.setdefault(n, []).append(os.path.relpath(p, self.root).replace(os.sep, "/"))
        return out

    def _moves_to_take_back(self, later: list, agent_left: dict, target: dict, now: dict, amb: set, unlinks: list,
                            beside: list, keep, waiting: set) -> tuple:
        """(the plan of the moves, {path: value} of the suspected files) for what those turns did to files that could not
        be seen (_unseen_now). The moves are taken back first; so that the usual restore of texts can follow, `now`,
        `agent_left` and `target` are changed here to what they are once every moved file is in its place again: where
        one sits now there is nothing, and what was there before the turns is what the name gets back. `waiting`: the
        temporary names of files an earlier Undo could not put back yet."""
        raw, maybe, links = [], {}, []
        for x in sorted(later, key=lambda x: x["n"]):
            links += [v for v in x.get("links") or [] if not _link(links, v["path"], v["id"])]
            for p, m in (x.get("ids") or {}).items():
                link = _link(links, p, m["id"])
                if link:                               # a second name, renamed: still one
                    links += [] if _link(links, m["at"], m["id"]) else [{**link, "path": m["at"]}]
                else:
                    raw.append({**m, "from": p})
            for p, v in (x.get("maybe") or {}).items():
                maybe.setdefault(p, v)
        found = self._where(raw + links)
        ids: list = []                                 # one for each file and name it had: (record, its names now)
        for n, m in enumerate(raw):
            at = found.get(n, [])
            known = next((k for k, _ in ids if _is(k["id"], m["id"]) and (k["at"] == m["from"] or len(at) < 2)), None)
            if known is None:
                ids.append((m, at))
            else:
                known.update(at=m["at"], val=known["val"] or m["val"])
        going, drop, used = {}, set(), set()           # going: name now -> its record
        for m, at in ids:
            used.update({m["from"]} & set(at))
        for m, at in ids:
            old = m["from"]
            if old in at or old in amb or any(p in amb for p in at):
                if old in at and old in agent_left:
                    if self._as_it_was(old, m):
                        drop.add(old)                  # away and back again, or never left
                    elif _stored(m["val"]) and not _stored(target.get(old)):
                        target[old] = m["val"]         # moved back by an Undo that was stopped: only its text is left to do
                continue
            free = [p for p in at if p not in used]
            here = next((p for p in [m["at"], *free] if p in free and p in agent_left), None)
            if here is None and self._case_insensitive():        # its folder has another spelling since: the same place
                here = next((p for p in free if fsnames.fold(p) == fsnames.fold(m["at"])), None)
                if here is not None and m["at"] in agent_left:
                    now[m["at"]] = agent_left[m["at"]] = None
            if here is not None:
                used.add(here)
                going[here] = m
            elif at and waiting & set(at):
                drop.add(old)
                if m["at"] in agent_left:
                    now[m["at"]] = agent_left[m["at"]] = None
                keep(old, "another program has it open; meshpool gives it its name back as soon as it can")
            elif at:
                drop.add(old)
                keep(old, f"you moved or renamed it after that (it is {at[0]} now), so it was left as is")
            elif _stored(m["val"]) and not _stored(target.get(old)):
                target[old] = m["val"]                 # the file itself is gone, its text is known
        plan: dict = {"moves": [], "links": []}
        # second names (hard links) the turns gave those files: taken away, while the file has another name
        for i, x in enumerate(links):
            q, cur = x["path"], now.get(x["path"])
            back = [(p, m["from"]) for p, m in going.items() if _is(m["id"], x["id"])]
            there = set(found.get(len(raw) + i, []))
            if q in going or q in amb or q not in agent_left or q not in there and q not in [o for _, o in back]:
                continue
            if q in there and _hashed(cur) and target.get(q) is None and (
                    _same(cur, agent_left[q]) or _hashed(cur) == _hashed(target.get(x["of"]) or self._value_of(x["of"], [], store=False))):
                agent_left[q] = cur                    # its text is known: a new file like any other
            elif back or any(not _link(links, p, x["id"]) and (p not in agent_left or target.get(p) is not None) for p in there):
                plan["links"].append({"path": q, "id": x["id"]})
                now[q] = agent_left[q] = None
            else:
                agent_left.pop(q)
                keep(q, f"it is your own {x['of']}, which has no other name now, so it was left as is")
        # a name the person took in the meantime: the file stays where it is, and so does one that wanted its place
        while True:
            stuck = [p for p, m in going.items() if m["from"] not in going and now.get(m["from"], self._there(m["from"])) is not None
                     and not (m["from"] in agent_left and _same(now.get(m["from"]), agent_left[m["from"]]))]
            if not stuck:
                break
            for p in stuck:
                old, tgt = going.pop(p)["from"], target.get(p)
                agent_left.pop(p, None)
                if _stored(tgt):
                    beside.append((p, tgt))
                keep(p, f"it is your own {old}, and that name is taken now, so it was left as is"
                     + ("; its earlier version is put beside it" if _stored(tgt) else ""))
        for old in drop - set(going):
            agent_left.pop(old, None)
        held = {p: (now.get(p), agent_left.get(p), self._as_it_was(p, m)) for p, m in going.items()}
        for p in going:
            now[p] = agent_left[p] = None
        for p, m in going.items():
            old, (cur, left, as_was) = m["from"], held[p]
            if now.get(old) is not None:               # the turn's own file has the name now
                unlinks.append(old)
            known = m["val"] or target.get(old)
            if as_was or _stored(known) and _same(cur, known):
                agent_left.pop(old, None)
            else:                                      # it was changed as well: its text goes back where it is known
                now[old], agent_left[old], target[old] = cur, left, known or UNSEEN
            tmp = (Path(p).parent / f".{Path(p).name[:80]}.undo-{os.urandom(4).hex()}.tmp").as_posix()
            plan["moves"].append({"id": m["id"], "at": p, "old": old, "tmp": tmp, "val": cur})
        return plan, {p: v for p, v in maybe.items() if p not in held}

    def finish_undo(self) -> set:
        """An Undo that was stopped while it moved the person's files (the app ended, a full disk): do what is left of its
        plan. Called when the chat is opened, when a turn begins and before the next Undo. Returns the temporary names
        of files another program still holds; their plan stays for the next time."""
        path = self.store / "undo.json"
        with self._lk:
            if str(self.store) in _UNDOING or not path.exists():
                return set()
            try:
                plan = fsio.read_json(path, None)
            except fsio.CorruptFile:
                fsio.quarantine(path)
                return set()
            _UNDOING.add(str(self.store))
            try:
                self._run_plan(plan, clear=True)
                left = fsio.read_json(path, None)
            except (OSError, fsio.CorruptFile):
                left = plan
            finally:
                _UNDOING.discard(str(self.store))
            return {m["tmp"] for m in (left or {}).get("moves") or [] if os.path.lexists(self.root / m["tmp"])}

    def _run_plan(self, plan: dict, clear: bool = False) -> list:
        """Do the moves of an Undo: [(name now, name before or "" for a second name, why not or "")]. Every step looks
        where the file itself is, so the plan can be stopped anywhere and run again. A file whose old name is held by
        another of them, or by itself in another case, goes through its temporary name; none is left under one, unless
        another program keeps it there: then the plan is kept too. What was emptied is noted as Undo's own change."""
        moves, out, pos = plan["moves"], [], {}
        where = self._where(moves)
        done = []
        for n, m in enumerate(moves):
            at = where.get(n, [])
            pos[n] = next((p for p in (m["old"], m["tmp"], m["at"]) if p in at), None)
            if pos[n] is None:
                out.append((m["at"], m["old"], "it was moved or removed in the meantime"))
        done = [n for n in pos if pos[n] == moves[n]["old"]]
        todo = [n for n in pos if pos[n] not in (None, moves[n]["old"])]
        if clear:                                      # the turn's own files, when it was stopped before they were gone
            rules, sits = _ignore_rules(self.root), set(pos.values())
            for p, v in plan["clear"].items():
                if p not in sits and _same(self._value_of(p, rules, store=False), v):
                    with contextlib.suppress(OSError):
                        copy = Path(plan["backup"]) / p
                        copy.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(self.root / p, copy)
                        os.unlink(self.root / p)

        def rename(n: int, to: str) -> None:
            src, dst = self.root / pos[n], self.root / to
            if not self._inside(src.parent) or not self._inside(dst.parent):
                raise OSError("it is behind a link that points outside the project")
            dst.parent.mkdir(parents=True, exist_ok=True)
            os.rename(src, dst)
            pos[n] = to

        def back_to(n: int) -> bool:
            """Put it where it was before this Undo. A file that took that place in the meantime goes back first."""
            m = moves[n]
            k = next((k for k in done if pos[k] == m["at"]), None)
            if k is not None and back_to(k):
                done.remove(k)
                out.append((moves[k]["at"], moves[k]["old"], "another file that changes places with it is held"))
            if not os.path.lexists(self.root / m["at"]):
                with contextlib.suppress(OSError):
                    rename(n, m["at"])
            return pos[n] == m["at"]

        def give_up(n: int, why: str) -> None:
            m = moves[n]
            todo.remove(n)
            if pos[n] == m["tmp"]:
                if not os.path.lexists(self.root / m["old"]):
                    with contextlib.suppress(OSError):
                        rename(n, m["old"])            # refused only for a moment
                        done.append(n)
                        return
                if not back_to(n) and all(os.path.lexists(self.root / m[k]) and not self._sits(m[k], files) for k in ("at", "old")):
                    old = Path(m["old"])               # both its names are someone else's by now
                    other = next(q for i in itertools.count(1) if not os.path.lexists(
                        self.root / (q := (old.parent / f"{old.stem} (yours{f' {i}' if i > 1 else ''}){old.suffix}").as_posix())))
                    with contextlib.suppress(OSError):
                        rename(n, other)
                        why += f"; it is {other} now"
            out.append((m["at"], m["old"], why))
        files = [m["id"][:2] for m in moves]
        gone: dict = {}

        def unlink(last: bool) -> None:
            """Take the second names away: before the moves, as one may need that name, and after them."""
            for x in plan["links"]:
                q, p = x["path"], self.root / x["path"]
                try:
                    st = os.lstat(p)
                    if not _is(x["id"], _identity(p, st)) or not self._own_name(q, {}):
                        continue
                    if st.st_nlink < 2 or not self._inside(p.parent):
                        if last:
                            out.append((q, "", "the file has no other name now"))
                        continue
                    os.unlink(p)
                    gone[q] = None
                    out.append((q, "", ""))
                except FileNotFoundError:
                    if last and clear:
                        gone[q] = None                 # by the Undo that was stopped
                except OSError as e:
                    if last:
                        out.append((q, "", str(e.strerror or e)))
        unlink(False)
        while todo:
            n = next((n for n in todo if not os.path.lexists(self.root / moves[n]["old"])), None)
            to = moves[n]["old"] if n is not None else ""
            if n is None:
                taken = [k for k in todo if not self._sits(moves[k]["old"], [moves[k]["id"][:2] for k in todo])]
                for k in taken:
                    give_up(k, "that name is taken")
                if taken:
                    continue
                n = next((k for k in todo if pos[k] != moves[k]["tmp"]), todo[0])
                to = moves[n]["tmp"]
                if pos[n] == to:
                    give_up(n, "that name is taken")
                    continue
            try:
                if to == moves[n]["old"]:
                    if self._case_insensitive():
                        self._folder_names_back(to, set(plan["made"]))
                    rename(n, to)
                    todo.remove(n)
                    done.append(n)
                else:
                    rename(n, to)
            except OSError as e:
                give_up(n, str(e.strerror or e))
        unlink(True)
        back = {**{moves[n]["at"]: None for n in done}, **gone}
        if self._case_insensitive():                   # the turn's files that went along with a folder's name
            for p, v in plan["clear"].items():
                real = self._spelled(p)
                if real and real != p:
                    back[real] = v
        back.update({moves[n]["old"]: moves[n]["val"] for n in done if moves[n]["old"] not in back or moves[n]["val"] is not None})
        out += [(moves[n]["at"], moves[n]["old"], "") for n in done]
        idx = self._load()
        idx["back"] = {**(idx.get("back") or {}), **back}
        idx["half"] = plan["turns"]                    # until that Undo came to its end
        for p in {*back, *(moves[n]["at"] for n in done)}:
            note_foreign_write(self.root, p, str(self.store), shared=self.shared)
        self._dirty = True
        if self._flush():                              # not saved: the plan stays, and says it again the next time
            path, held = self.store / "undo.json", [m for n, m in enumerate(moves) if pos[n] == m["tmp"]]
            with contextlib.suppress(OSError):
                if held:                               # with those that stand in its way
                    fsio.atomic_write_json(path, {**plan, "links": [], "clear": {}}, indent=None, private=True)
                else:
                    path.unlink(missing_ok=True)
        return out

    def _sits(self, path: str, files: list) -> bool:
        """What has this name is one of `files` ([device, inode])."""
        try:
            st = os.lstat(self.root / path)
        except OSError:
            return True
        return [st.st_dev, st.st_ino] in files

    def _as_it_was(self, path: str, m: dict) -> bool:
        """The followed file at `path` still has the size and modified time it had before the turn."""
        try:
            st = os.lstat(self.root / path)
        except OSError:
            return False
        return [st.st_size, st.st_mtime_ns] == m["id"][3:]

    def _there(self, path: str):
        """Something has exactly this name (a value like the ones in `now`), or None."""
        return UNSEEN if os.path.lexists(self.root / path) and self._own_name(path, {}) else None

    def _own_name(self, path: str, names: dict) -> bool:
        """Every part of `path` is in its folder in exactly this case (`names`: the folders listed so far)."""
        d = self.root
        for part in path.split("/"):
            if d not in names:
                try:
                    names[d] = set(os.listdir(d))
                except OSError:
                    return True                   # cannot tell: taken as it was
            if part not in names[d]:
                return False
            d = d / part
        return True

    def _spelled(self, path: str) -> str:
        """The name in the folders that finds this path on a disk where case does not count; "" when there is none."""
        done: list = []
        for part in path.split("/"):
            try:
                names = os.listdir(self.root.joinpath(*done))
            except OSError:
                return ""
            real = part if part in names else next((n for n in names if fsnames.fold(n) == fsnames.fold(part)), None)
            if real is None:
                return ""
            done.append(real)
        return "/".join(done)

    def _folder_names_back(self, path: str, made: set) -> None:
        """A turn renamed Docs to docs, on a disk where both are one folder: it gets its name back before its files do."""
        done, made = [], {fsnames.fold(d) for d in made}      # "docs/sub", when docs is Docs again by now
        for part in path.split("/")[:-1]:
            here = self.root.joinpath(*done)
            try:
                names = os.listdir(here)
            except OSError:
                return
            other = next((n for n in names if n != part and fsnames.fold(n) == fsnames.fold(part)), None)
            if part not in names and other and fsnames.fold("/".join([*done, other])) in made:
                with contextlib.suppress(OSError):
                    os.rename(here / other, here / part)
            done.append(part)

    def _case_twin(self, path: str) -> str | None:
        """Another file in the same folder whose name differs from `path` only in case or in the form of an accent."""
        p = self.root / path
        try:
            for e in os.scandir(p.parent):
                if e.name != p.name and fsnames.fold(e.name) == fsnames.fold(p.name) and not e.is_dir(follow_symlinks=False):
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
                for k in ("pre", "post", "maybe"):
                    for v in (t.get(k) or {}).values():
                        add(v)
                for m in (t.get("ids") or {}).values():
                    add(m.get("val"))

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
