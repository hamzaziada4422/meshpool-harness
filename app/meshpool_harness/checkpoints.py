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

When no copy of a file can be kept (no room, not allowed, too large), ``held`` says so before the step runs and the person
is asked (agent/no_copy.py); ``lost`` names what a program changed before anyone could know, and Undo gives the reason
kept in the turn's ``why``. A copy is read back after it is written: half of one never counts. The housekeeping (``gc``)
deletes a copy only after it has read and understood every list that could name it, and never while a command runs.
What one Undo replaced, and the earlier version of what it left alone, can be had for as long as its folder is kept
(``put_kept``, offered under the line in the chat). A file that Office had open while a command ran is left and named. Undo
says how far it is (``undoing``) and ``halt`` stops it between two files; the next Undo goes on from there.
A turn whose app was closed or killed while a command ran is booked from ``open*.json`` when the chat is opened (``recover``).

Seeing what a reply changed in the words of the file, and putting back one change of it: review_edits.py, built on this.

Skipped: version control and caches, folders a program installed and large build folders (told by what stands in them and
by their size, never by the name alone: _left_out), anything the project's .gitignore lists (simple
patterns), copies of files over 2 MB beyond MAX_BIG (200 MB) or BIG_BUDGET (1 GB a chat), whose hash alone is kept,
and projects with more than 20,000 files. A link is recorded by where it points and put back
like a file. Undo never deletes a file that may be all there is of one it could not put back: it stays, with a note.
Ignored, too-big and unreadable files and ignored folders are still listed with a "not stored" marker, so a file that only became visible during a turn is never
mistaken for one the agent created, and Undo never deletes or overwrites a path whose earlier (or current) contents it
did not store.
"""
from __future__ import annotations

import contextlib
import difflib
import errno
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

from meshpool_harness import changetime, fsio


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
STORES = {".git": ("HEAD", "objects"), ".hg": ("requires", "store"), ".svn": ("wc.db", "entries")}     # version control
PROGRAMS = {"pyvenv.cfg", ".package-lock.json", ".yarn-integrity", ".modules.yaml", "Manifest.lock"}   # an install left these
MANY = 2_000                     # a folder with one of the names in SKIP_DIRS is looked into up to this many files
SIGN_MOST, SIGN_S, LINK_S = 1_000, 0.3, 0.5   # how far a folder left out, and what a link points to, is looked at for a change
MAX_FILE = 2_000_000             # files up to this always get a saved copy
MAX_BIG = int(float(os.environ.get("MH_UNDO_BIG_MB", "200") or 200) * 1_000_000)   # bigger ones too, up to this size,
BIG_BUDGET = int(float(os.environ.get("MH_UNDO_BIG_BUDGET_MB", "1000") or 1000) * 1_000_000)  # this much per chat;
MAX_HASH = int(float(os.environ.get("MH_UNDO_HASH_MB", "4000") or 4000) * 1_000_000)  # beyond it only their hash
MAX_FILES = 20_000
WRITE_TOOLS = {"write_file", "edit", "notebook_edit"}
RACY_NS = 2_000_000_000          # a file modified this recently is re-hashed next time (same-size, same-mtime edits)
EMPTY = hashlib.sha1(b"").hexdigest()
REREAD_BYTES, REREAD_S = 100_000_000, 5.0     # where the disk does not tell when a file last changed (changetime.py), its
                                 # content is read again after a command, up to this much; the rest is named by Undo
GC_EVERY = 600
GC_GRACE = 3600
BACKUPS_KEEP = 20
OLDER = "not put back"               # in such a folder: the earlier versions of files Undo left as they are
FOREIGN_KEEP = 20_000             # one Undo can write as many files as a folder may hold (MAX_FILES)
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


def _left_out(d: Path, name: str, count: bool = True) -> str:
    """Whether a folder with a name that build programs use (SKIP_DIRS) is left out: told by what stands in it and by its
    size, never by the name alone (a builder's folder "build" is work like any other). "" it is looked into; "!left:cache"
    version control and caches, never told; "!left:made" installed by a program; "!left:many" more than MANY files."""
    try:
        with os.scandir(d) as it:
            inside = {e.name for e in itertools.islice(it, 5_000)}
    except OSError:
        return ""
    if name in STORES:
        return "!left:cache" if inside & set(STORES[name]) else ""
    if "CACHEDIR.TAG" in inside or name == "__pycache__" and all(x.endswith(".pyc") for x in inside):
        return "!left:cache"
    if inside & PROGRAMS or name == "node_modules" and any((d / x / "package.json").is_file() for x in itertools.islice(sorted(inside), 50)):
        return "!left:made"
    n = 0
    for _, _, files in os.walk(d) if count else ():
        n += len(files)
        if n > MANY:
            return "!left:many"
    return ""


def covers(root, rel: str) -> bool:
    """Undo looks into the folder this file is in."""
    parts, d = rel.split("/")[:-1], Path(root)
    for i, x in enumerate(parts):
        d = d / x
        if x.startswith(".meshpool") or x in SKIP_DIRS and _left_out(d, x, not any(y in SKIP_DIRS for y in parts[:i])):
            return False
    return True


def _sign(d, until: float) -> tuple:
    """What tells that a folder nobody reads has changed: its own date, and names, sizes and dates in it (None: no time)."""
    own, seen, n = 0, 0, 0
    with contextlib.suppress(OSError):
        own = os.lstat(d).st_mtime_ns
        todo = [str(d)]
        while todo and n < SIGN_MOST:
            with os.scandir(todo.pop()) as it:
                for e in itertools.islice(it, SIGN_MOST - n):
                    if time.monotonic() > until:
                        return own, None
                    n += 1
                    folder = e.is_dir(follow_symlinks=False)
                    st = e.stat(follow_symlinks=False)
                    seen ^= zlib.crc32(repr((e.path, folder or (st.st_size, st.st_mtime_ns))).encode("utf-8", "replace"))
                    if folder:
                        todo.append(e.path)
    return own, seen * 10_000 + n


def _changed_sign(a, b) -> bool:
    return a[0] != b[0] or None not in (a[1], b[1]) and a[1] != b[1]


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


def _open_in_office(path: str, *manifests: dict) -> bool:
    """One of these pictures of the folder holds the file Word, Excel, PowerPoint or LibreOffice keeps beside `path` while
    it is open (the names are permrules.office_lock's)."""
    d, _, n = path.rpartition("/")
    d += "/" if d else ""
    return any(d + x in m for m in manifests for x in ("~$" + n, "~$" + n[1:], "~$" + n[2:], f".~lock.{n}#"))


def _same(x, y) -> bool:
    """Same recorded state. Unknown contents are never "the same" as anything; a hash is enough to compare."""
    if x is None or y is None:
        return x is None and y is None
    if _points(x) is not None:
        return x == y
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
    if isinstance(v, str) and v.startswith("!link"):
        return "it is a link, so Undo left it as is"
    if isinstance(v, str) and v.startswith("!big"):
        return f"it is over {MAX_HASH // 1_000_000} MB, too large for Undo to track, so it was left as is"
    return "Undo could not read it, so it was left as is"


# Why there is no copy of a file: what the turn's record keeps, and how Undo says it
WHY = {"room": "there was no room to keep a copy of it", "rights": "meshpool wasn't allowed to save a copy of it",
       "save": "a copy of it couldn't be saved", "read": "it couldn't be read when the step began"}


def _reason(e: OSError) -> str:
    return "room" if e.errno in (errno.ENOSPC, getattr(errno, "EDQUOT", -1)) or getattr(e, "winerror", 0) in (39, 112) else \
        "rights" if e.errno in (errno.EACCES, errno.EPERM, errno.EROFS) else "save"


def _why_unsaved(v, gone: bool = False, why: str = "") -> str:
    """Why Undo has no earlier version of a file to put back, in plain words."""
    if why in WHY:
        return (f"it is no longer there, and Undo can't put it back: {WHY[why]}" if gone else
                f"Undo can't put back its earlier version: {WHY[why]}. It was left as is")
    if gone and _hashed(v):
        return "it is no longer there, and Undo can't put it back: the file is too large to keep a copy of"
    if _hashed(v) or (isinstance(v, str) and v.startswith("!big")):
        return "Undo can't put back its earlier version: the file is too large to keep a copy of, so it was left as is"
    if v == "!ignored":
        return "your .gitignore left it out, so Undo kept no earlier version and left it as is"
    if isinstance(v, str) and v.startswith("!link"):
        return "it was a link before, so Undo left it as is"
    return "its earlier version wasn't saved, and meshpool can't tell why. It was left as is"


class _Unclear(Exception):
    """A list that names saved copies holds something this version does not know: nothing may be thrown away."""


def _named(v) -> set:
    """The saved copies a manifest value stands for: none for None and the "!..." marks, else its sha."""
    if v is None or isinstance(v, str) and v.startswith("!"):
        return set()
    sha = v.partition(":")[0] if isinstance(v, str) else ""
    if len(sha) != 40 or not set(sha) <= set("0123456789abcdef"):
        raise _Unclear(repr(v)[:80])
    return {sha}


def _copies(e) -> set:
    """The saved copies a line of the stat cache stands for ([size, date, change time, sha]). The only place that knows
    where in it the sha is: _load_cache, _scan and the housekeeping must never read it in two ways. They did once, after
    the line had grown a part, and the housekeeping threw away the only copy of files nobody had changed yet."""
    if not isinstance(e, list) or len(e) < 3:
        raise _Unclear(repr(e)[:80])
    return _named(e[-1] or None)


def _known(e) -> bool:
    try:
        return len(e) == 4 and _copies(e) is not None
    except (_Unclear, TypeError):
        return False


def _part(d, k: str, kind: type):
    """What stands under k, of the kind it has to be, or an empty one when it is not there."""
    v = d.get(k) if isinstance(d, dict) else _raise(_Unclear(repr(d)[:80]))
    if v is not None and not isinstance(v, kind):
        raise _Unclear(f"{k}: {v!r}"[:80])
    return v or kind()


def _raise(e: Exception):
    raise e


def _all_there_is(p: str) -> str:
    return f"it may be all there is of {p}, which Undo could not put back, so it was left as is"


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


class _Newer(Exception):
    """The file was saved again after Undo had looked at it."""


def _alike(a, b) -> bool:
    """The same content and rights, whether a copy was kept or not (there was no room before a step, and there is after)."""
    return a == b or bool(_hashed(a)) and _hashed(a) == _hashed(b) and _mode(a) == _mode(b)


def _racy(stamp: list) -> int:
    """How new a stamp is, against RACY_NS: a change right after the file was read could carry the same one. A disk that
    keeps parts of a millisecond needs a moment only for the change time, so a folder of files just copied is read once."""
    _, m, c = stamp[:3]
    return max(m, c - RACY_NS + 50_000_000 if c % 1_000_000 else c)


def _by_folder(files: list, most: int = 20) -> str:
    """Every one of them said: by name, or when they are many by folder with how many are in it."""
    if len(files) <= most:
        return ", ".join(files)
    by: dict = {}
    for f in files:
        d = f.rpartition("/")[0] or "the folder itself"
        by[d] = by.get(d, 0) + 1
    while len(by) > most:                                       # deep trees: one level up, until it can be read
        deep = max(d.count("/") for d in by)
        if not deep:
            break
        up: dict = {}
        for d, n in by.items():
            k = d.rpartition("/")[0] if d.count("/") == deep else d
            up[k] = up.get(k, 0) + n
        by = up
    return f"{len(files)} files, in " + ", ".join(f"{d} ({n})" for d, n in sorted(by.items()))


def _not_looked_at(files: list) -> list:
    folders, files = [f.rstrip("/") for f in files if f.endswith("/")], [f for f in files if not f.endswith("/")]
    one, said = len(files) == 1, []
    if files:
        said.append(f"Not looked at after a command ran: {_by_folder(files)}. This disk does not say when a file last changed, and reading "
                    f"{'it' if one else 'them all'} each time takes too long. If a command changed {'it' if one else 'one of them'} and kept "
                    "the size and the date, Undo did not see it")
    if folders:
        said.append(f"Not looked at: {', '.join(folders)}. {'It holds' if len(folders) == 1 else 'They hold'} too many files, and "
                    f"{'its name is one' if len(folders) == 1 else 'their names are ones'} that programs give to what they build")
    return said


def _link(p) -> str:
    """The recorded value of a link: where it points."""
    try:
        return "!link>" + os.readlink(p)
    except OSError:
        return "!link"


def _points(v) -> str | None:
    """Where a recorded link points, None when the value is no link or an older record that does not say."""
    return v[6:] if isinstance(v, str) and v.startswith("!link>") else None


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
    """Record that Meshpool itself wrote or deleted `path`, or all of a list of them (so a scan window that sees the change
    does not book it to an agent). Kept in memory and in ``<shared>/foreign.jsonl`` (other processes), last 24 h /
    20,000 lines. A list is written at once: one by one, the Undo of 10,000 moved files took more than half an hour."""
    try:
        r = Path(root).resolve()
        rels = [x for x in (_rel_in_root(r, p) for p in ([path] if isinstance(path, (str, os.PathLike)) else path)) if x]
        if not rels:
            return
        new = [{"path": rel, "sha": _plain_sha(r, rel), "time": time.time(), "actor": str(actor)} for rel in rels]
        with _FW_LOCK:
            lst = _FW_MEM.setdefault(str(r), [])
            lst += new
            cut = time.time() - FOREIGN_AGE
            lst[:] = [x for x in lst if x["time"] >= cut][-FOREIGN_KEEP:]
        sh = Path(shared) if shared else default_shared_dir(r)
        f = sh / "foreign.jsonl"
        with fsio.file_lock(sh / "foreign", timeout=5):
            sh.mkdir(parents=True, exist_ok=True)
            with open(f, "a", encoding="utf-8") as fh:
                fh.write("".join(json.dumps(e) + "\n" for e in new))
            if f.stat().st_size > 8_000_000:                    # well over what 20,000 lines take: not again at every write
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
        sig = (st.st_size, st.st_mtime_ns, st.st_ctime_ns, st.st_ino)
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
    turns = contextlib.nullcontext() if shared is None else fsio.file_lock(Path(shared) / "gc", timeout=30)
    try:                                       # never while the housekeeping deletes: it stops as long as a window is open
        turns.__enter__()
    except (OSError, TimeoutError):
        turns = contextlib.nullcontext()
    try:
        return _win_add(w, cur_id=wid, root_key=root_key, store_key=store_key, shared=shared)
    finally:
        turns.__exit__(None, None, None)


def _win_running(shared) -> bool:
    """A command is running in this folder, for whichever chat and program: what stood there before may be needed."""
    with _WIN_LOCK:
        if any(str(w.get("shared")) == str(shared) for ws in _WINDOWS.values() for w in ws.values()):
            return True
    try:
        d = fsio.read_json(Path(shared) / "windows.json", {})
    except (OSError, fsio.CorruptFile):
        return True                                             # it can't be told, so it may be
    now, host = time.time(), socket.gethostname()
    return not isinstance(d, dict) or any(_entry_live(e, now, host) and e.get("pid") != os.getpid() for e in d.values() if isinstance(e, dict))


def _win_add(w: dict, cur_id: str, root_key: str, store_key: str, shared) -> dict:
    wid = cur_id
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
        self._clock = None             # when a file last changed, as this folder's disk tells it (changetime.py)
        self._unread: list | None = None   # what the window that just ended did not look at, until the turn has it
        self._nocopy: dict = {}        # {sha: why} no copy of it could be saved just now, although it should have one
        self._held: dict = {}          # {path: why} what the step that begins could write over with no way back,
        self._agreed: set = set()      # what of it the person said yes to in this turn,
        self._lost: dict = {}          # and {path: why, in words} what was, until somebody has said it (lost())
        self._opened: set = set()      # what changed in it while Word, Excel or LibreOffice had it open
        self.halt = None               # asked between two files of an Undo: true when the person pressed Stop
        self.undoing: dict | None = None   # {"done", "total"} while an Undo runs, for the line that says how far it is
        self._unsaved: set = set()     # what changed in it that Undo has no earlier version of, and
        self._beyond_changed: set = set()      # what links of this folder point to outside it: until the turn has them
        self._look: set = set()        # folders looked into since the turn began: looked into until it ends
        self._tight = False            # too many files: folders with names of build programs are left out after all
        self._slow_links = False       # what links point to took too long to look at: not asked again
        self._maybe: dict = {}         # what the window that just ended may have moved (_moved), until the turn has it
        self.windows: list = []        # the scan windows open now and
        self.writing: set = set()      # the files a tool is writing now: review_edits puts nothing back under them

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
                self._flush_why = _reason(e) if e.errno else "save"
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
        if self._keep(sha) and (not durable or self._whole(sha)):
            return
        saved = zlib.compress(data, 6)
        fsio.atomic_write_bytes(p, saved, fsync=durable, private=True)
        if p.read_bytes() != saved:                             # a full server can take half of it and say nothing
            p.unlink(missing_ok=True)
            raise OSError(errno.EIO, "only a part of the copy was saved")

    def _whole(self, sha: str) -> bool:
        with contextlib.suppress(MissingObject):
            return self._get(sha) is not None
        with contextlib.suppress(OSError):
            (self.objects / sha[:2] / sha[2:]).unlink()          # half a copy never counts as one
        return False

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

    def _keep(self, sha: str) -> bool:
        """Whether the copy is there, and from now on it counts as new: the housekeeping leaves it for an hour, in which the
        turn that needs it is written down."""
        p = self.objects / sha[:2] / sha[2:]
        try:
            st = p.stat()
            if st.st_size and time.time() - st.st_mtime > 600:
                os.utime(p, None)
            return st.st_size > 0
        except OSError:
            return False

    def _all_copies(self) -> set:
        """The shas of every copy there is, asked of the disk once for a whole scan."""
        out = set()
        with contextlib.suppress(OSError):
            for sd in os.scandir(self.objects):
                if sd.is_dir():
                    with contextlib.suppress(OSError):
                        out.update(sd.name + e.name for e in os.scandir(sd.path) if e.stat().st_size)
        return out

    def _touch_objects(self, values) -> None:
        for v in values:
            if _sha(v):
                self._keep(_sha(v))

    def _names(self, files) -> dict:
        """A list of files for a turn's record. All of them are kept, as a copy of its own that turns share."""
        data = "\n".join(sorted(files)).encode("utf-8", "surrogateescape")
        sha = hashlib.sha1(data).hexdigest()
        try:
            self._put(sha, data)
        except OSError:                                         # no room: with the record itself
            return {"n": len(files), "files": sorted(files)}
        return {"n": len(files), "list": sha}

    def names(self, rec) -> list:
        """The files of such a list (records of older versions held up to 200 names themselves)."""
        rec = rec or {}
        if not rec.get("list"):
            return list(rec.get("files") or [])
        try:
            return [x for x in self._get(rec["list"]).decode("utf-8", "surrogateescape").split("\n") if x]
        except MissingObject:
            return []

    def _load_cache(self) -> dict:
        if self._cache is None:
            try:
                raw = fsio.read_json(self.stat_path, {})
            except fsio.CorruptFile:
                raw = {}
            self._cache = {k: v for k, v in raw.items() if _known(v)} if isinstance(raw, dict) else {}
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
    def _scan(self, store: bool = True, persist: bool = True, dirs: set | None = None, ids: dict | None = None,
              unread: list | None = None, look: set | None = None, links: dict | None = None) -> dict | None:
        """Walk the folder (stat only; hash just the files whose stamp changed). -> manifest or None.
        `dirs`, when given, collects the folders walked (so a window can tell which ones a turn made); `ids` what tells the
        entries nobody reads apart (_moved); `unread`, after a command: files whose disk does not tell when they changed are
        read again, the small ones first, and it collects those left out by the limit, and folders that hold too much.
        `look`: folders seen before the command, looked into again whatever stands in them now; `links` collects
        what links point to outside the folder."""
        if self.disabled:
            return None
        cache, copies, tight, looked = self._load_cache(), self._all_copies() if store else set(), self._tight, False
        signs, until_signs, points = [], 0, []
        rules = _ignore_rules(self.root)
        files, count, new_cache, hashed = {}, 0, {}, False
        racy, again = time.time_ns() - RACY_NS, []

        def note(rel: str, marker: str) -> bool:
            nonlocal count
            count += 1
            if count > MAX_FILES and looked and not tight:
                self._tight = True                              # without those folders it may do
                return False
            if count > MAX_FILES:
                self.disabled = ("This folder is too big to track changes in, so Undo is off here. "
                                 "Work in a smaller folder to turn it back on.")
                return False
            files[rel] = marker
            return True

        def again_tight():
            if self.disabled or not self._tight or tight:
                return None
            for x in (dirs, ids, unread, links):
                if x is not None:
                    x.clear()
            return self._scan(store, persist, dirs, ids, unread, look, links)

        for dirpath, dirnames, filenames in os.walk(self.root):
            d = Path(dirpath)
            rel_d = "" if d == self.root else d.relative_to(self.root).as_posix()
            keep = []
            for n in dirnames:
                rel = f"{rel_d}/{n}" if rel_d else n
                skip = n.startswith(".meshpool")
                if not skip and (d / n).is_symlink():
                    points.append((rel + "/", d / n))
                    if not note(rel + "/", _link(d / n)):
                        return again_tight()
                    continue
                left = "!left:cache" if skip else "!ignored" if _ignored(rel, True, rules) else ""
                if n in SKIP_DIRS and rel in (look or ()) and not tight:
                    looked = looked or not left
                elif n in SKIP_DIRS and left != "!left:cache":
                    first = not any(x in SKIP_DIRS for x in rel.split("/")[:-1])
                    left = _left_out(d / n, n, first and not tight and not left) or left or ("!left:many" if tight and first else "")
                    looked = looked or not left
                if left and ids is not None:
                    with contextlib.suppress(OSError):
                        ids[rel + "/"] = ((d / n).lstat().st_ino, 0, 0)
                        if left != "!left:cache":
                            signs.append((rel + "/", d / n))
                if left == "!left:many" and unread is not None:
                    unread.append(rel + "/")
                if left:
                    if not skip and not note(rel + "/", left):
                        return again_tight()
                    continue
                keep.append(n)
                if dirs is not None:
                    dirs.add(rel)
            dirnames[:] = keep
            for n in filenames:
                rel = f"{rel_d}/{n}" if rel_d else n
                if n in SKIP_FILES:
                    continue
                p = d / n
                try:
                    st = p.lstat()
                except OSError:
                    if not note(rel, "!unreadable"):
                        return again_tight()
                    continue
                ident = (st.st_ino, st.st_size, st.st_mtime_ns)
                marker = (_link(p) if stat.S_ISLNK(st.st_mode) else "!special" if not stat.S_ISREG(st.st_mode)
                          else "!ignored" if _ignored(rel, False, rules) else _big(st) if st.st_size > MAX_HASH else "")
                if marker:
                    if _points(marker) is not None:
                        points.append((rel, p))
                    if ids is not None and _points(marker) is None:
                        ids[rel] = (*ident, self._stamp(p, st)[2])
                    if not note(rel, marker):
                        return again_tight()
                    continue
                mode = f":{stat.S_IMODE(st.st_mode):o}"
                prev = cache.get(rel)
                stamp = self._stamp(p, st)
                # a copy that is gone is made again while the file still holds what it held: read, never taken from the list
                if prev and prev[:3] == stamp and (not store or _copies(prev) <= copies):
                    new_cache[rel] = prev
                    if unread is not None and not stamp[2] and st.st_size:
                        again.append((st.st_size, rel, p, mode))
                    if ids is not None and prev[3].startswith(HASHED):
                        ids[rel] = ident
                    if not note(rel, prev[3] + mode):
                        return again_tight()
                    continue
                try:
                    sha = self._file_sha(p, st.st_size, store)
                except OSError:
                    sha = ""
                if ids is not None and (not sha or sha.startswith(HASHED)):     # no copy: only the file itself tells where it went
                    ids[rel] = ident if sha else (*ident, stamp[2])
                if not note(rel, sha + mode if sha else "!unreadable"):
                    return again_tight()
                if sha and _racy(stamp) < racy and sha.removeprefix(HASHED) not in self._nocopy:
                    new_cache[rel] = [*stamp, sha]
                hashed = True
        until_signs = time.monotonic() + SIGN_S
        for rel, p in signs:                                    # after the walk: it takes what time is left for it
            with contextlib.suppress(OSError):
                ids[rel] = (ids[rel][0], *_sign(p, until_signs))
        if links is not None and points:
            links.update(self._beyond(points))
        room, until = REREAD_BYTES, time.monotonic() + REREAD_S
        for size, rel, p, mode in sorted(again):
            if size > room or time.monotonic() > until:
                unread.append(rel)
                continue
            room -= size
            prev = new_cache[rel]
            try:
                if _hash_file(p) == prev[3].removeprefix(HASHED):
                    continue
                new_cache[rel] = [*prev[:3], self._file_sha(p, size, store)]
                files[rel] = new_cache[rel][3] + mode
            except OSError:
                del new_cache[rel]
                files[rel] = "!unreadable"
            hashed = True
        if persist:
            if hashed or len(new_cache) != len(cache):
                self._cache_dirty = True
            self._cache = new_cache
            self._save_cache()
        return files

    def _beyond(self, points: list) -> dict:
        """{link: (what it points to outside this folder, what tells that it changed)}. On a thread of its own, for a moment:
        a server that does not answer must not hold up the reply."""
        out: dict = {}

        def ask():
            for rel, p in points:
                with contextlib.suppress(OSError, ValueError):
                    to = Path(os.path.realpath(p))
                    if to == self.root or self.root in to.parents:
                        continue
                    st = to.stat()
                    out[rel] = str(to), _sign(to, time.monotonic() + LINK_S) if stat.S_ISDIR(st.st_mode) else (st.st_mtime_ns, st.st_size)
        if self._slow_links:
            return {}
        t = threading.Thread(target=ask, daemon=True)
        t.start()
        t.join(LINK_S)
        self._slow_links = t.is_alive()
        return dict(out) if not t.is_alive() else {}

    def _stamp(self, p: Path, st) -> list:
        """What tells that a file is as it was when it was last read. The last part is 0 where the disk does not say."""
        if self._clock is None:
            try:
                self._clock = changetime.clock(self.root)
            except OSError as e:
                swallowed(e, "checkpoints._stamp")
                self._clock = lambda p, st: 0
        return [st.st_size, st.st_mtime_ns, self._clock(p, st)]

    def _value_of(self, rel: str, rules=None, store: bool = True, durable: bool = False):
        """The recorded value of one path now, the way a scan would see it."""
        parts = rel.split("/")
        if any(x in STORES or x.startswith(".meshpool") for x in parts[:-1]) or parts[-1] in SKIP_FILES:
            return None                                         # a file named by a tool or a turn: whatever folder it is in
        rules = _ignore_rules(self.root) if rules is None else rules
        cur = self.root
        for i, x in enumerate(parts[:-1]):
            cur = cur / x
            try:
                st = cur.lstat()
            except OSError:
                return None
            if stat.S_ISLNK(st.st_mode):
                return _link(cur)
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
            return _link(p)
        if not stat.S_ISREG(st.st_mode):
            return "!special"
        if _ignored(rel, False, rules):
            return "!ignored"
        if st.st_size > MAX_HASH:
            return _big(st)
        mode = f":{stat.S_IMODE(st.st_mode):o}"
        cache = self._load_cache()
        prev = cache.get(rel)
        stamp = self._stamp(p, st)
        try:
            if prev and prev[:3] == stamp and (not store or prev[3].startswith(HASHED) or self._keep(prev[3]) and (
                    not durable or self._whole(prev[3]))) and (stamp[2] or _hash_file(p) == prev[3].removeprefix(HASHED)):
                return prev[3] + mode
            sha = self._file_sha(p, st.st_size, store, durable=durable)
        except OSError:
            return "!unreadable"
        if store:
            if _racy(stamp) < time.time_ns() - RACY_NS and sha.removeprefix(HASHED) not in self._nocopy:
                cache[rel] = [*stamp, sha]
                self._cache_dirty = True
        return sha + mode

    def _file_sha(self, p: Path, size: int, store: bool, durable: bool = False) -> str:
        """What a file's value starts with: its sha, after saving a copy (store) when it is small, or big but within
        MAX_BIG and this chat's BIG_BUDGET; else "!sha:<sha>", the hash alone (Lina: a 50,000-row workbook the turn
        made was over 2 MB, untracked, and Undo kept it), which is also what it is when the copy could not be saved
        (_nocopy says why). Raises OSError when it cannot be read."""
        big = size > MAX_FILE
        if big and (not store or size > MAX_BIG or getattr(self, "_big_used", 0) + size > BIG_BUDGET):
            return HASHED + _hash_file(p)
        data = p.read_bytes()
        sha = hashlib.sha1(data).hexdigest()
        if store:
            try:
                self._put(sha, data, durable=durable)
            except OSError as e:
                self._nocopy[sha] = _reason(e)
                return HASHED + sha
            self._nocopy.pop(sha, None)
            if big:
                self._big_used = getattr(self, "_big_used", 0) + size
        return sha

    # ---------- windows (scan-mode turns, journal opaque tools) -----------------------------------------------------
    def _begin_window(self, t: dict | None = None) -> dict | None:
        """`t`: the turn it is for (journal). What stood there before is written down first, so a turn whose app is killed
        while the command runs can still be undone (recover)."""
        w = _win_open(str(self.root), str(self.store.resolve()), self.shared)
        w["dirs"], w["ids"], w["links"] = set(), {}, {}
        w["before"] = self._scan(dirs=w["dirs"], ids=w["ids"], links=w["links"], look=self._look)
        self._look |= w["dirs"]
        if w["before"] is None:
            _win_close(w)
            return None
        self.windows.append(w)
        self._held = {p: why for p, v in w["before"].items() if (why := self._why_none(v))}
        if t is not None:
            w["file"] = self.store / f"open-{w['id']}.json"
            self._write_open(w["file"], t, w)
        return w

    def _why_none(self, v) -> str:
        """Why there is no copy of a file with this value: room, rights, save (it should have one), size, read, or ""."""
        if _hashed(v) and not _stored(v):
            return self._nocopy.get(_hashed(v), "size")
        return "read" if v == "!unreadable" else "size" if str(v).startswith("!big") else ""

    def held(self, named: str | None = None) -> dict:
        """{path: why} for what the step that is about to run could write over with no way back, less what the person
        agreed to: every file whose copy could not be saved, and of those that never get one (too large, not
        readable) the ones the call `named` (None: all of them). The path "": not even the record of what stood there could be written."""
        return {p: why for p, why in self._held.items() if p not in self._agreed
                and (named is None or why not in ("size", "read") or p.rsplit("/", 1)[-1] in named)}

    def agree(self, paths) -> None:
        self._agreed |= set(paths)

    def lost(self) -> dict:
        """{path: why, in words}: files a step changed with no copy of what they held. Each is given once."""
        with self._lk:
            out, self._lost = self._lost, {}
        return out

    def _write_open(self, f: Path, t: dict, w: dict) -> None:
        try:
            fsio.atomic_write_json(f, {"n": t["n"], "time": w["start"], "id": w["id"], "pid": os.getpid(), "host": socket.gethostname(),
                                       "files": w["before"], "dirs": sorted(w["dirs"]), "ids": w["ids"], "links": w["links"]},
                                   indent=None, fsync=False, separators=(",", ":"), private=True)
        except OSError as e:
            self._held[""] = _reason(e)

    def _close_window(self, t: dict, w) -> None:
        """Book what a window saw and write it down; only then what stood there before may go."""
        self._book(t, *self._end_window(w))
        self._flush()
        if w and w.get("file"):
            with contextlib.suppress(OSError):
                w["file"].unlink()

    def recover(self, asked: bool = False) -> None:
        """The app was closed or killed while a command ran: what it changed is booked now, from what was written down before
        it began. Called when the chat is opened again, so what the person does after that stays theirs; `asked`: by
        the chat itself, which runs nothing (a new message, Undo), so whoever has the old number of a program is not asked."""
        with self._lk:
            if self.disabled:
                return
            self._tidy_undo()
            mine = {w["id"] for w in [*self.windows, *([self._win] if self._win else [])] if "id" in w}
            for f in sorted(self.store.glob("open*.json"), key=lambda f: f.name):
                try:
                    raw = fsio.read_json(f, None)
                except (OSError, fsio.CorruptFile):
                    raw = None
                if isinstance(raw, dict):
                    if raw.get("id") in mine:
                        continue
                    with _WIN_LOCK:
                        here = raw.get("id") in _WINDOWS.get(str(self.root), {})
                    if not asked and (here or raw.get("pid") != os.getpid() and _entry_live({**raw, "start": raw.get("time", 0)}, time.time(), socket.gethostname())):
                        continue
                    t = next((x for x in self._load()["turns"] if x["n"] == raw.get("n") and not self._done(x) and not x.get("pruned")), None)
                    if t is not None and isinstance(raw.get("files"), dict):
                        w = {"before": raw["files"], "start": raw.get("time") or t["time"], "over": False,
                             "dirs": set(raw["dirs"]) if "dirs" in raw else None, "ids": raw.get("ids") or {}, "links": raw.get("links") or {}}
                        self._book(t, *self._end_window(w))
                        t["cut"] = self._dirty = True
                        self._flush()
                with contextlib.suppress(OSError):
                    f.unlink()

    def _close_cut_turn(self) -> None:
        """A turn that never ended (the app was closed or killed) is closed as it stands."""
        self.recover(asked=True)
        t = self._open_turn()
        if self._win is not None:
            w, self._win, self._begin = self._win, None, None
            if t is not None:
                self._close_window(t, w)
            elif "id" in w:
                _win_close(w)
        if t is not None and not self.windows:
            t["done"], t["incomplete"], self._dirty = True, True, True
            self._flush()

    def _end_window(self, w) -> tuple:
        """-> (pre, post, ambiguous paths, folders made) for what changed since the window began. Folders are only
        booked when no other chat worked in the folder at the same time (it may have made them)."""
        if not w:
            return {}, {}, set(), set()
        self.windows = [x for x in self.windows if x is not w]
        dirs, ids, links = set(), {}, {}
        self._unread = []
        after = self._scan(dirs=dirs, ids=ids, unread=self._unread, look=w.get("dirs"), links=links)
        over = _win_close(w) if "id" in w else w.get("over", False)
        if after is None:
            return {}, {}, set(), set()
        made = set() if over or w.get("dirs") is None else dirs - w["dirs"]
        before = w["before"]
        fw = _foreign_since(self.root, self.shared, w["start"])
        pre, post, amb = {}, {}, set()
        for path, was in (w.get("ids") or {}).items():          # nobody read it, but it is not as it was
            if path in ids and before.get(path) == after.get(path) and str(after.get(path)).startswith(("!unreadable", "!big")):
                if list(was[1:]) != list(ids[path][1:]):
                    pre[path] = post[path] = after[path]        # not readable before nor after, and changed all the same
            elif path in ids and before.get(path) == after.get(path) and not str(before.get(path)).startswith((HASHED, "!left:cache")) and (
                    _changed_sign(was[1:], ids[path][1:]) if path.endswith("/") else list(was[1:]) != list(ids[path][1:])):
                self._unsaved.add(path)
        self._unsaved |= {p for p, v in after.items() if p.endswith("/") and p not in before and v in ("!ignored", "!left:made")}
        self._beyond_changed |= {to for p, (to, sign) in (w.get("links") or {}).items() if p in links and links[p][0] == to
                                 and (_changed_sign(sign, links[p][1]) if (self.root / p).is_dir() else list(sign) != list(links[p][1]))}
        shut = tuple({p for m in (before, after) for p, v in m.items() if p.endswith("/") and str(v).startswith("!left")})
        for path in sorted(set(before) | set(after)):
            if _alike(before.get(path), after.get(path)):
                continue
            if not path.endswith("/") and path.startswith(shut):   # left out on one side only: it was not looked at, not changed
                self._unread = sorted({*self._unread, next(x for x in shut if path.startswith(x))})
                continue
            if path.endswith("/"):                              # a link to a folder is an entry of its own, like any link
                a, b = before.get(path), after.get(path)
                if _points(a) is None and _points(b) is None:
                    continue
                path = path[:-1]
                pre[path] = a if _points(a) is not None else _val(before, path)
                post[path] = b if _points(b) is not None else _val(after, path)
                if over:
                    amb.add(path)
                continue
            va = _val(after, path)
            if _explained(fw.get(path), va):
                continue
            pre[path], post[path] = _val(before, path), va
            if va is not None and path not in (w.get("named") or ()) and _open_in_office(path, before, after):
                self._opened.add(path)
            if over:
                amb.add(path)
        made = {d for d in made if not any(p.startswith(d + "/") for p in fw)}   # Meshpool's own writes made them
        self._moved(w, pre, post, after, dirs)
        return pre, post, amb, made

    def _moved(self, w: dict, pre: dict, post: dict, after: dict, dirs: set) -> None:
        """What was never read before the turn (left out by .gitignore, too large) and has gone: when it was only moved, the
        file it is now says what it held, so Undo can put it back. A file that may hold it, without proof, goes to
        the turn's "maybe": Undo does not delete that one."""
        gone = {p: v for p, v in (w.get("ids") or {}).items() if not os.path.lexists(self.root / p.rstrip("/"))}
        if not gone:
            return
        new, maybe, before = {}, {}, w["before"]
        for f, v in post.items():
            if _hashed(v):
                with contextlib.suppress(OSError):
                    new[f] = (self.root / f).lstat()
        by_ino, by_size, folders = {}, {}, {}
        for d in dirs - (w.get("dirs") or set()) if any(p.endswith("/") for p in gone) else ():
            with contextlib.suppress(OSError):
                folders[(self.root / d).lstat().st_ino] = d
        for f, st in new.items():
            by_ino[st.st_ino] = f
            by_size.setdefault(st.st_size, []).append(f)
        for p, (ino, size, stamp, *_) in gone.items():
            if p.endswith("/"):
                d = folders.get(ino) if ino else None
                for f in [f for f in new if d and f.startswith(d + "/")]:
                    at = self._stamp(self.root / f, new[f])
                    if at[2] and max(at[1:]) < w["start"] * 1e9:        # nothing touched it since: it moved with its folder
                        pre[p + f[len(d) + 1:]], post[p + f[len(d) + 1:]] = post[f], None
                    else:
                        maybe[f] = p.rstrip("/")
                continue
            f = by_ino.get(ino) if ino else None
            if f and (new[f].st_size, new[f].st_mtime_ns) == (size, stamp):
                pre[p], post[p] = post[f], None
                continue
            if _hashed(before.get(p)):                          # too large for a copy, but its hash is known
                if _hashed(before[p]) in {_hashed(post[x]) for x in new}:
                    continue                                    # it was only moved, and moves back
                alike = [x for x in new if pre.get(x) is None and Path(x).suffix == Path(p).suffix and new[x].st_size > MAX_FILE]
            else:
                alike = by_size.get(size, []) if size else []
            for f in {*([f] if f else []), *alike}:
                maybe[f] = p
        self._maybe = maybe

    def _book(self, t: dict, pre: dict, post: dict, amb=(), made=()) -> None:
        if made:
            with self._lk:
                t["dirs"] = sorted(set(t.get("dirs") or []) | set(made))
                self._dirty = True
        if self._unread is not None:                            # each window looks at all of them, so the last one says it
            with self._lk:
                out, self._unread = self._unread, None
                if out or t.get("unread"):
                    t["unread"] = self._names(out)
                    self._dirty = True
        if self._unsaved or self._beyond_changed:
            with self._lk:
                if self._unsaved:
                    t["unsaved"], self._unsaved = self._names({*self.names(t.get("unsaved")), *self._unsaved}), set()
                away, self._beyond_changed = sorted(self._beyond_changed), set()
                have = t.setdefault("outside", []) if away else []
                have += [p for p in away if p not in have][:50]
                self._dirty = True
        if not post:
            return
        with self._lk:
            if self._opened:
                t["open"], self._opened = sorted({*(t.get("open") or []), *self._opened}), set()
            if self._maybe:
                t["maybe"], self._maybe = {**(t.get("maybe") or {}), **self._maybe}, {}
            self._touch_objects(list(pre.values()) + list(post.values()))
            t.setdefault("pre", {})
            t.setdefault("post", {})
            for p, v in pre.items():
                if p not in t["pre"]:
                    t["pre"][p], why = v, self._why_none(v)
                    if why:
                        t.setdefault("why", {})[p] = why
                        if p in post and (post[p] == v and why != "size" and not _hashed(v) or not _alike(v, post[p])):
                            self._lost[p] = WHY.get(why, "it is too large to keep a copy of")
            t["post"].update(post)
            t["changed"] = self._changed(t, set(amb))
            self._dirty = True

    @staticmethod
    def _changed(t: dict, amb=()) -> list:
        old = {c["path"] for c in t.get("changed") or [] if c.get("ambiguous")}
        out = []
        for p in sorted(t.get("post") or {}):
            a, b = (t.get("pre") or {}).get(p), t["post"][p]
            if _alike(a, b) and not str(a).startswith(("!unreadable", "!big")):
                continue
            c = {"path": p, "status": _status(a, b)}
            if p in old or p in amb:
                c["ambiguous"] = True
            out.append(c)
        return out

    # ---------- turns ------------------------------------------------------------------------------------------------
    def begin_turn(self, title: str, message_index: int | None = None, event_index: int | None = None) -> dict | None:
        with self._lk:
            idx = self._load()
            self._close_cut_turn()
            self._look, self._agreed, self._held = set(), set(), {}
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
                w["file"] = self.store / "open.json"
                self._write_open(w["file"], t, w)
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
                    w = {"before": before, "start": t["time"], "over": False, "file": self.store / "open.json"} if before is not None else None
                self._win = self._begin = None
                self._close_window(t, w)
            elif self._bg_count:
                self._bg_count = 0
                w, self._bg = self._bg, None
                self._close_window(t, w)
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
                    self._close_window(t, w)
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
            for k in ("pre", "post", "before", "after", "dirs", "left", "back", "maybe", "unread", "unsaved", "why"):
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
            if r and r not in out:
                out.append(r)
                with contextlib.suppress(OSError, ValueError):  # written through a link: the file behind it changes
                    real = Path(os.path.realpath(self.root / r)).relative_to(self.root).as_posix()
                    if real not in (*out, "."):
                        out.append(real)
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
        w = self._begin_window(t)
        if w:
            w["named"] = self._targets(name, args)              # what this tool says it writes is its own work
        try:
            yield
        finally:
            self._close_window(t, w)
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
        self._held = {r: why for r, v in pre.items() if (why := self._why_none(v))}
        if not self._flush():                                    # the record of the turn has to be there as well
            self._held[""] = self._flush_why
        missing = {d for r in rels for d in self._missing_parents(r)}     # folders the write may make
        points = [(r, self.root / r) for r in rels if (self.root / r).is_symlink()]
        away = self._beyond(points) if points else {}                       # written through a link: Undo names it
        self.writing |= set(rels)
        try:
            yield
        finally:
            self.writing -= set(rels)
            post = {r: val(r) for r in rels}
            now = self._beyond(points) if away else {}
            self._beyond_changed |= {to for r, (to, sign) in away.items() if r in now and now[r] != (to, sign)}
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
                self._bg = self._begin_window(self._open_turn())

    def window_close(self) -> None:
        with self._lk:
            if self._bg_count <= 0:
                return
            self._bg_count -= 1
            if self._bg_count == 0:
                w, self._bg = self._bg, None
                t = self._open_turn()
                if t is not None:
                    self._close_window(t, w)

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
        turn, self.undoing = int(turn), None
        with self._lk:
            idx = self._load()
            turns = idx["turns"]
            t = next((x for x in turns if x["n"] == turn), None)
            if not t:
                raise ValueError("No such turn.")
            if self.disabled:
                raise ValueError(self.disabled)
            self._close_cut_turn()
            later = [x for x in turns if x["n"] >= turn]
            if any(x.get("pruned") for x in later):
                raise ValueError(f"This turn is too old to undo: meshpool keeps the last {undo_turns()} turns "
                                 "undoable. Undo by hand or with Git.")
            agent_left: dict = {}      # path -> value the agent's last change left
            target: dict = {}          # path -> value before the agent's first change
            amb: set = set()
            made: set = set()          # folders those turns made
            holds: dict = {}           # the content of a file that may be all there is of one Undo has no copy of -> its name
            outside: list = []         # files those turns wrote outside this folder: Undo cannot restore them
            for x in sorted((x for x in later if self._done(x)), key=lambda x: x["n"]):
                made.update(x.get("dirs") or [])
                outside += [p for p in x.get("outside") or [] if p not in outside]
                pre, post = self._pre_post(x)
                holds.update({_hashed(post.get(f)): p for f, p in (x.get("maybe") or {}).items() if _hashed(post.get(f))})
                for ch in x.get("changed") or []:
                    p = ch["path"]
                    agent_left[p] = post.get(p)
                    target.setdefault(p, pre.get(p))
                    if ch.get("ambiguous"):
                        amb.add(p)
            # what the last Undo could not finish: files it already put back (meshpool's own writes, for older turns too)
            whys = {p: w for x in reversed(later) for p, w in (x.get("why") or {}).items()}    # the earliest turn's stands
            opened = {p for x in later for p in x.get("open") or []}
            back, tried = idx.get("back") or {}, idx.get("refused") or []
            # and what an Undo did before the app was killed in the middle of it
            cut = {p: v for r in idx.get("undoing") or [] if r["turn"] >= turn for p, v in r["plan"].items()}
            back = {**{p: v for r in idx.get("undoing") or [] for p, v in r["plan"].items()}, **back}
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
            restored, deleted, kept, notes, before = [], [], [], [], []

            def still(*paths):
                """Right before a file is replaced or removed: the person may have saved it since Undo looked."""
                for path in paths:
                    if self.seen(path) != stamps[path]:
                        v = self._value_of(path, rules, store=False)
                        if not _same(v, now[path]) and v != now[path] and not _same(v, target.get(path)):
                            raise _Newer()

            def keep(path: str, why: str = ""):
                kept.append(path)
                if why:
                    notes.append(f"{path}: {why}")

            rules = _ignore_rules(self.root)
            stamps = {p: self.seen(p) for p in agent_left}
            now = {p: self._value_of(p, rules, store=False) for p in agent_left}
            any_case = self._case_insensitive()
            if any_case:
                # a case-only rename (calc.py -> Calc.py): looked up by name, the old name finds the renamed file here,
                # so it looked untouched; it is gone under its own name
                listed: dict = {}
                for path in [p for p, v in now.items() if v is not None]:
                    d = (self.root / path).parent
                    if d not in listed:
                        try:
                            listed[d] = set(os.listdir(d))
                        except OSError:
                            listed[d] = None
                    if listed[d] is not None and path.rsplit("/", 1)[-1] not in listed[d]:
                        now[path] = None
            # a folder those turns put a link in place of: the link goes, so what stood in the folder can come back
            swapped = tuple(p + "/" for p, v in agent_left.items() if _points(v) is not None and _points(target.get(p)) is None
                            and (_same(now[p], v) or p in back and _same(now[p], back[p])) and p not in amb)
            for path in agent_left:
                if path.startswith(swapped) and (now[path] is None or str(now[path]).startswith("!link")):
                    now[path], agent_left[path] = None, None
            # and the other way round: a folder in place of the person's link. What is in it is not what was behind the link
            for p in [p for p, v in target.items() if _points(v) is not None and (self.root / p).is_dir()
                      and not (self.root / p).is_symlink()]:
                for path in [x for x in target if x.startswith(p + "/") and str(target[x]).startswith(("!link", "!unknown"))]:
                    target[path] = None
            # 1. decide every action first, touching nothing
            unlinks, writes = [], []
            made_now = {_hashed(now[p]) for p in agent_left if target.get(p) is None}
            for path, left in sorted(agent_left.items()):
                cur, tgt = now[path], target.get(path)
                if path in amb:
                    keep(path, AMBIGUOUS_NOTE)
                elif cur is not None and not _hashed(cur) and (_points(cur) is None or left == "!link"):   # can't tell what it holds now
                    keep(path, _why_untracked(cur))
                elif cur is not None and left == "!unreadable":
                    keep(path, "it couldn't be read when the step ended, so Undo can't tell whether it changed since. It was left as is")
                elif _same(cur, tgt):                           # back already: an Undo that a locked file cut short
                    if path in cut and not _same(cur, left):
                        before.append(path)
                elif not _same(cur, left) and not (path in back and _same(cur, back[path])):   # changed after the agent: not ours to undo
                    keep(path, CHANGED_AFTER)
                elif path in opened and not (path in back or path in cut):
                    keep(path, "it was open in Office while a command changed files, so what is in it now may be your own work")
                elif tgt is not None and not _stored(tgt) and _points(tgt) is None and not (_hashed(tgt) and _hashed(tgt) in made_now):
                    keep(path, _why_unsaved(tgt, cur is None, whys.get(path, "")))  # its earlier state was never stored, and it was not only moved
                elif tgt is not None:
                    if not _same(cur, tgt):
                        writes.append(path)
                elif cur is not None:
                    unlinks.append(path)
            if writes and any_case:
                gone, twins = {p.lower() for p in unlinks}, {}
                for path in list(writes):
                    other = self._case_twin(path, twins)
                    if other and path.lower() not in gone:
                        writes.remove(path)
                        keep(path, f"{other} now takes its name on this disk (names ignore case here), so it was left as is")

            # 1b. a file is never deleted while it is all there is of one that does not come back
            carry = {}                                          # only moved: it moves back, large or not
            moved: dict = {}
            for f in reversed(unlinks):
                moved.setdefault(_hashed(now[f]), {}).setdefault(f.rsplit("/", 1)[-1], []).append(f)
            for path in sorted((p for p in writes if _points(target[p]) is None), key=lambda p: _stored(target[p])):
                held_by = moved.get(_hashed(target[path])) or {}   # one with the same name first
                name = path.rsplit("/", 1)[-1]
                name = name if name in held_by else next(iter(held_by), None)
                if name is not None:
                    carry[path] = held_by[name].pop()
                    if not held_by[name]:
                        del held_by[name]
                elif not _stored(target[path]):
                    writes.remove(path)
                    keep(path, _why_unsaved(target[path], now[path] is None, whys.get(path, "")))
            stays = {**holds, **{_hashed(target.get(p)): p for p in kept if _hashed(target.get(p))
                                 and _hashed(now.get(p)) != _hashed(target[p])}}
            stays.pop(EMPTY, None)                              # an empty file holds nothing
            for path in [p for p in unlinks if _hashed(now[p]) in stays]:
                keep(path, _all_there_is(stays[_hashed(now[path])]))
            unlinks = [p for p in unlinks if _hashed(now[p]) not in stays]
            also = self.aside(later)
            unlooked, unsaved = also.get("unlooked") or [], also.get("unsaved") or []
            notes += _not_looked_at(unlooked)
            if unsaved:
                notes.append(f"Changed while a command ran: {_by_folder([p.rstrip('/') for p in unsaved])}. Undo has no earlier version of "
                             f"{'it' if len(unsaved) == 1 else 'them'}, because .gitignore leaves {'it' if len(unsaved) == 1 else 'them'} out "
                             "or a program installed what is in there")
            if any(x.get("cut") for x in later) and (writes or unlinks):
                notes.append("meshpool was closed while a command ran. What changed in the folder until it was opened again counts as that "
                             "command's work")
            if dry:
                # QA report: the dialog before Undo listed every file as one that would change, then Undo kept the
                # ones edited since. The same decisions, made without touching anything, for the dialog to show.
                return {"restore": sorted(writes), "delete": sorted(unlinks), "kept": list(kept), "notes": list(notes),
                        "outside": list(outside), **also}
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
            bdir = self._new_backup()
            copied, failed = [], []                             # failed: the system refused them, half way through
            idx["undoing"] = [*(idx.get("undoing") or []), {"turn": turn, "began": time.time(), "plan": {
                **{p: target[p] for p in writes}, **{p: None for p in unlinks}}}]
            self._dirty = True
            self._flush()                                       # killed in the middle, the next Undo knows how far this one came
            saved_now = "it was saved again while Undo was running, so what was saved is there"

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
            going, coming = set(unlinks), set(writes)
            carry = {p: f for p, f in carry.items() if p in coming and f in going}
            on_the_move, halted = set(carry.values()), False
            self.undoing = {"done": 0, "total": len(unlinks) + len(writes) - len(carry)}

            def stop_here() -> bool:
                nonlocal halted
                halted = halted or bool(self.halt and self.halt())
                return halted
            for path in sorted((p for p in unlinks if p not in on_the_move), reverse=True):
                if stop_here():
                    break
                self.undoing["done"] += 1
                p = self.root / path
                try:
                    if not self._inside(p.parent):
                        keep(path, "it is behind a link that points outside the project, so it was left as is")
                        continue
                    if not backup(path):
                        keep(path, "couldn't save a copy of it first, so it was left as is")
                        continue
                    still(path)
                    p.unlink()
                    deleted.append(path)
                except _Newer:
                    keep(path, saved_now)
                except OSError as e:
                    keep(path, f"couldn't delete it ({e.strerror or e})")
                    failed.append(path)
            blocked = {k.lower(): k for k in kept} if any_case else {}
            for path in writes:
                if stop_here():
                    break
                self.undoing["done"] += 1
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
                    if path.startswith(swapped) and any(q.is_symlink() for q in p.parents if q != self.root and self.root in q.parents):
                        keep(path, "the link that took its folder's place could not be removed, so it was left as is")
                        continue
                    if not _stored(target[path]) and _points(target[path]) is None and path not in carry:
                        keep(path, _why_unsaved(target[path], why=whys.get(path, "")))
                        continue
                    to = _points(target[path])
                    if path in carry and _stored(target[path]):
                        try:
                            still(carry[path])
                        except _Newer:                          # what stands there is new, and the earlier one has its copy
                            keep(carry.pop(path), saved_now)
                    try:
                        data = None if to is not None or path in carry else self._get(_sha(target[path]))
                    except MissingObject:
                        keep(path, "its earlier copy is missing or damaged, so it was left as is")
                        continue
                    still(path)
                    if p.is_symlink():
                        p.unlink()                # replace the link, never write through it
                        stamps[path] = None
                    elif p.is_dir():
                        # a folder now stands where the file was, so it was made after the turn began: remove it only
                        # if nothing but empty folders is left in it
                        if not self._remove_empty_tree(p):
                            keep(path, "a folder with other files in it now has its name, so it was left as is")
                            continue
                        stamps[path] = None
                    if not backup(path):
                        keep(path, "couldn't save a copy of it first, so it was left as is")
                        continue
                    p.parent.mkdir(parents=True, exist_ok=True)
                    if path in carry:
                        still(path, carry[path])
                        os.replace(self.root / carry[path], p)
                        if _mode(target[path]) not in (None, _mode(now[carry[path]])):
                            with contextlib.suppress(OSError):
                                os.chmod(p, _mode(target[path]))
                        restored.append(path)
                        deleted.append(carry.pop(path))
                        continue
                    if to is not None:
                        still(path)
                        p.unlink(missing_ok=True)
                        os.symlink(to, p, target_is_directory=(p.parent / to).is_dir())
                        restored.append(path)
                        continue
                    # atomic: a full disk or a crash mid-Undo leaves the file as it was, never cut short (a link was
                    # removed above, so this writes a file of its own, never through the link)
                    fsio.atomic_write_bytes(p, data, fsync=False, mode=_mode(target[path]), keep_links=True, last=lambda path=path: still(path))
                    restored.append(path)
                except _Newer:
                    keep(path, saved_now)
                except OSError as e:
                    keep(path, f"couldn't put it back ({getattr(e, 'strerror', None) or e})")
                    failed.append(path)
            for path, src in carry.items() if not halted else ():   # it did not move back, so it stays where it is
                keep(src, _all_there_is(path))
            only = {_hashed(target[p]): p for p in reversed(kept) if _hashed(target.get(p)) not in (None, EMPTY)
                    and _hashed(now.get(p)) != _hashed(target[p])}
            for path in list(deleted) if only else ():          # the same rule when the system refused a file after all
                lost = only.get(_hashed(now.get(path)))
                p = self.root / path
                if lost and path in copied and not os.path.lexists(p):
                    with contextlib.suppress(OSError):
                        p.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(bdir / path, p)
                        deleted.remove(path)
                        keep(path, _all_there_is(lost))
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
            note_foreign_write(self.root, restored + deleted, str(self.store), shared=self.shared)
            self._cache_dirty = True
            done = {*restored, *deleted}
            idx["undoing"] = [r for r in idx["undoing"] if r["turn"] < turn]
            for r in idx["undoing"]:                            # an older reply's Undo that was cut short is still to be finished
                r["plan"] = {p: v for p, v in r["plan"].items() if p not in done}
            if not idx["undoing"]:
                idx.pop("undoing")
            for p in before:                                    # done by the Undo that was cut short: it is part of this answer
                (deleted if target.get(p) is None else restored).append(p)
            if halted or any(p not in tried for p in failed):   # the turn stays in the list, so Undo can finish it
                idx["back"] = {**back, **{p: target.get(p) for p in restored}, **{p: None for p in deleted}}
                idx["refused"] = sorted({*tried, *failed})
                self._dirty = True
                self._flush()
                self._save_cache(True)
                self._note_backup(bdir, {p: (target.get(p) if p in done and p in coming else None) for p in copied}, [])
                self._trim_backups()
                at, self.undoing = self.undoing, None
                if halted:
                    raise ValueError(f"Undo was stopped: {at['done']:,} of {at['total']:,} files are done, and nothing is lost. "
                                     "Undo again to finish.")
                raise ValueError(_half_undone(restored, deleted, failed))
            # refused again: one file must not hold up the rest or the older turns. It is listed as not undone, an older
            # turn's Undo tries it once more, and its earlier version is put with the copies Undo keeps
            self.undoing = None
            idx.pop("back", None)
            idx["unfinished"] = [x for x in idx.get("unfinished") or [] if x["n"] < turn]
            if failed:
                failed = [p for p in dict.fromkeys(failed) if p in agent_left]
                idx["unfinished"].append({"n": turn, "pre": {p: target.get(p) for p in failed},
                                          "post": {p: agent_left[p] for p in failed}})
            else:
                idx.pop("refused", None)
            replaced, older = list(dict.fromkeys(copied)), []
            for p in dict.fromkeys(kept):                       # its earlier version can be had under another name
                with contextlib.suppress(MissingObject, OSError):
                    if _stored(target.get(p)) and not _same(target[p], now.get(p)):
                        f = bdir / OLDER / p
                        f.parent.mkdir(parents=True, exist_ok=True)
                        f.write_bytes(self._get(_sha(target[p])))
                        copied.append(p)
                        older.append(p)
            self._note_backup(bdir, {p: target.get(p) if p in coming else None for p in replaced}, older)
            commits = _undo_commits(self.root, [x for x in later if self._done(x)], kept)
            idx["turns"] = [x for x in turns if x["n"] < turn]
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
        out.update(also)
        if removed_dirs:
            out["removed_folders"] = removed_dirs
        if notes:
            out["notes"] = notes
        if copied:
            out["backup"] = str(bdir)
            out["kept_before"] = {"id": bdir.name, "replaced": replaced, "older": older}
        out.update(commits)
        return out

    def _new_backup(self) -> Path:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        return next(d for i in itertools.count(1) if not (d := self.store / "undone" / (stamp if i == 1 else f"{stamp}-{i}")).exists())

    def _note_backup(self, bdir: Path, replaced: dict, older: list) -> None:
        """Beside the folder of copies: what stood in each file's place after Undo ({path: value}), and the older ones."""
        if not replaced and not older:
            return
        with contextlib.suppress(OSError):                      # without it the copies are still there, only not offered
            fsio.atomic_write_text(bdir.with_name(bdir.name + ".json"), json.dumps({"replaced": replaced, "older": older}),
                                   fsync=False, private=True)

    def put_kept(self, ident: str, path: str | None = None, copy: bool = False) -> dict:
        """The way back from one Undo (`ident` is in its "kept_before"): what it replaced or removed stands there again, one
        file or all, or with `copy` under another name beside it. A file saved since Undo is not written over: its copy
        goes beside it too, as the older version of a file Undo left alone always does. What this replaces is kept the
        same way. -> {"restored", "beside": {path: the name it got}, "failed": {path: why}, "kept_before"}"""
        gone = "That copy is not kept any more."
        bdir = self.store / "undone" / str(ident)
        if bdir.parent.name != "undone" or bdir.name != str(ident) or not str(ident).strip("."):
            raise ValueError(gone)
        try:
            rec = json.loads(bdir.with_name(bdir.name + ".json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise ValueError(gone) from None
        replaced, older = rec["replaced"], rec["older"]
        if path is not None and path not in replaced and path not in older:
            raise ValueError(gone)
        out: dict = {"restored": [], "beside": {}, "failed": {}}
        with self._lk:
            new, had = self._new_backup(), {}
            for p in [path] if path is not None else list(replaced):
                src, f = (bdir / p if p in replaced else bdir / OLDER / p), self.root / p
                try:
                    data = src.read_bytes()
                    if not self._inside(f.parent):
                        raise OSError("it is behind a link that points outside the project")
                    was, here = self.seen(p), self._value_of(p, store=False)
                    if _hashed(here) == hashlib.sha256(data).hexdigest() and not copy:
                        continue                                # it is there already
                    f.parent.mkdir(parents=True, exist_ok=True)
                    if copy or p not in replaced or not _same(here, replaced[p]) or f.is_symlink():
                        words = "before Undo" if p in replaced else "older version"
                        f = next(x for i in itertools.count(1) if not os.path.lexists(
                            x := f.with_name(f"{f.stem} ({words}{'' if i == 1 else f' {i}'}){f.suffix}")))
                        out["beside"][p] = f.name
                    else:
                        if f.is_file():
                            dst = new / p
                            dst.parent.mkdir(parents=True, exist_ok=True)
                            shutil.copy2(f, dst)
                        had[p] = None
                        out["restored"].append(p)

                    def last(p=p, was=was):
                        if p in had and self.seen(p) != was:
                            raise OSError("it was saved again just now, so what was saved is there")
                    fsio.atomic_write_bytes(f, data, fsync=False, mode=stat.S_IMODE(src.stat().st_mode), keep_links=True, last=last)
                    if p in had:
                        had[p] = self._value_of(p, store=False)
                    note_foreign_write(self.root, f, str(self.store), shared=self.shared)
                except FileNotFoundError:
                    out["failed"][p] = gone
                except OSError as e:
                    out["failed"][p] = str(e.strerror or e)
                    out["beside"].pop(p, None)
                    had.pop(p, None)
                    if p in out["restored"]:
                        out["restored"].remove(p)
            kept = {p: v for p, v in had.items() if (new / p).is_file() and p in out["restored"]}
            self._note_backup(new, kept, [])
            if kept:
                out["kept_before"] = {"id": new.name, "replaced": list(kept), "older": []}
                self._trim_backups()
        return out

    def seen(self, path: str):
        """What tells that a file is as it was when it was last looked at; None when there is none."""
        p = self.root / path
        try:
            st = p.lstat()
        except OSError:
            return None
        return [st.st_ino, stat.S_IFMT(st.st_mode), *self._stamp(p, st)]

    def aside(self, turns: list) -> dict:
        """What the record of these turns does not hold: {"unlooked": files and folders ("Scans/") nobody looked at after a
        command, "unsaved": those that changed with no earlier version kept}, as far as they are still there."""
        booked = {p for t in turns for p in t.get("post") or {}}
        out = {k: sorted({p for t in turns for p in self.names(t.get(r)) if p not in booked and os.path.lexists(self.root / p)})
               for k, r in (("unlooked", "unread"), ("unsaved", "unsaved"))}
        return {k: v for k, v in out.items() if v}

    def _tidy_undo(self) -> None:
        """Undo was killed while it wrote a file: the half written one beside it (".name.xxxxxxxx.tmp") goes. It is known by
        what is in it, the beginning of what Undo was writing; anything else with such a name is somebody's."""
        for r in self._load().get("undoing") or []:
            for path, v in r["plan"].items():
                p = self.root / path
                if not _stored(v) or not self._inside(p.parent):
                    continue
                with contextlib.suppress(OSError):
                    for e in list(os.scandir(p.parent)):
                        rand = e.name[len(p.name) + 2:-4]
                        if e.name == f".{p.name}.{rand}.tmp" and len(rand) == 8 and e.is_file(follow_symlinks=False) \
                                and e.stat().st_mtime >= r["began"] - 2 and self._get(_sha(v)).startswith(Path(e.path).read_bytes()):
                            os.unlink(e.path)

    def _trim_backups(self) -> None:
        d = self.store / "undone"
        try:
            names = sorted(x.name for x in d.iterdir() if x.is_dir())
        except OSError:
            return
        for n in names[:-BACKUPS_KEEP]:
            shutil.rmtree(d / n, ignore_errors=True)
            with contextlib.suppress(OSError):
                (d / f"{n}.json").unlink()

    def _case_twin(self, path: str, known: dict) -> str | None:
        """Another file in the same folder whose name differs from `path` only in case. known: the folders read so far."""
        p = self.root / path
        if p.parent not in known:
            known[p.parent] = {}
            with contextlib.suppress(OSError):
                for e in os.scandir(p.parent):
                    if not e.is_dir(follow_symlinks=False):
                        known[p.parent].setdefault(e.name.lower(), []).append(e.name)
        other = next((n for n in known[p.parent].get(p.name.lower(), ()) if n != p.name), None)
        return other and (path.rpartition("/")[0] + "/" if "/" in path else "") + other

    # ---------- garbage collection ----------------------------------------------------------------------------------
    def _marks(self):
        """(shas any list still names, chats that are gone). Raises when a list can't be read or holds something that is not
        understood: then nobody knows what it names, and nothing is thrown away."""
        marks: set = set()

        def add_turns(raw):
            raw = {"turns": raw} if isinstance(raw, list) else raw
            for t in _part(raw, "turns", list) + _part(raw, "unfinished", list):
                values = [*_part(t, "pre", dict).values(), *_part(t, "post", dict).values()]
                for pair in _part(t, "left", dict).values():    # as the reply left it (review_edits)
                    values += pair if isinstance(pair, (list, tuple)) else [pair]
                values += [_part(t, k, dict).get("list") for k in ("unread", "unsaved")]
                for v in values:
                    marks.update(_named(v))
            for part in [_part(raw, "back", dict), *(_part(r, "plan", dict) for r in _part(raw, "undoing", list))]:
                for v in part.values():
                    marks.update(_named(v))

        def add_open(d):                                        # what stood there before a command that never ended
            for name in os.listdir(d) if d.exists() else ():
                if name.startswith("open") and name.endswith(".json"):
                    for v in _part(fsio.read_json(d / name, {}), "files", dict).values():
                        marks.update(_named(v))

        reg = {"chats": fsio.read_json(self.shared / "chats.json", {}) or {}}
        dead = []
        for d in map(Path, _part(reg, "chats", dict)):
            if d == self.store:
                continue
            try:
                os.stat(d)
            except (FileNotFoundError, NotADirectoryError):
                dead.append(str(d))
                continue
            raw = None
            try:
                raw = fsio.read_json(d / "turns.json", None)
            except fsio.CorruptFile:
                raw = fsio.read_json(d / "turns.json.bak", None)
                if raw is None:
                    raise
            if raw is None:
                raw = fsio.read_json(d / "turns.json.bak", {})
            add_turns(raw)
            add_open(d)
        add_turns(self._load())
        for v in (self._begin or {}).values():
            marks |= _named(v)
        add_open(self.store)
        disk = {"files": fsio.read_json(self.stat_path, {})}
        for e in [*_part(disk, "files", dict).values(), *(self._cache or {}).values()]:
            marks |= _copies(e)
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
                if _win_running(self.shared):                   # what stood there before that command is known to it alone
                    return {}
                try:
                    marks, dead = self._marks()
                except (_Unclear, fsio.CorruptFile) as e:
                    swallowed(e, "checkpoints.gc: a list was not understood, so no copy was deleted")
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
