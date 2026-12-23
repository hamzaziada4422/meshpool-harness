"""meshpool keeps its own storage tidy on its own (0.0.43, owner: "not exceed a limit of 15 GB, and it deletes the old
temp files once they're no longer used. Only keeps the output files").

What it manages: meshpool's data folder (C.home()), and in it the chats' own folders (chats/<id>, the folder a chat
without a folder of the user's works in). A folder the user linked is the user's: nothing in it is ever touched here.

    sweep()        one pass: idle temp files in chats' own folders, then meshpool's left-over system temp folders,
                   then the Undo copies of folders whose chats are all deleted, then, when the data folder is over the
                   limit, more of the same, the oldest full step outputs, the oldest Undo copies and the window cache
                   until it is under. Returns what it did. Safe to call at any time; never raises.
    maybe_sweep()  sweep() at most every EVERY seconds (the scheduler loop calls it).
    status()       {limit, auto, last} for Settings, Your data.
    is_temp(rel)   True for a path (relative to a chat's own folder) that is a temp file or inside a temp folder.

What counts as temp, in a chat's own folder: anything under tmp/, temp/, .tmp/, scratch/, a cache or build folder
(__pycache__, .pytest_cache, node_modules, .venv ...), meshpool's own working copies (.meshpool/work, .meshpool/reads,
.meshpool/sec), and files whose names say so (*.tmp, *.part, ~$lock files, .~lock.*#, tmp_*, *_tmp.*). Everything
else is kept: the decks, workbooks, documents, PDFs, pictures, data and code the chat made, and the knowledge/ copies.
Chat history and the files the user attached are never deleted here either (Keep chat files for N days does that, when
the user sets it).

When is temp "no longer used": its chat is not running, and neither the file nor anything else in its chat's folder
changed for MH_TEMP_KEEP_HOURS (default 6). When the data folder is over the limit, temp of any chat that is not
running goes once it is IDLE_OVER (15 minutes) old.
"""
from __future__ import annotations

import contextlib
import fnmatch
import json
import os
import shutil
import threading
import time
from pathlib import Path

from meshpool_harness import config as C

DEFAULT_LIMIT_GB = 15.0
DEFAULT_KEEP_HOURS = 6.0
IDLE_OVER = 15 * 60                    # seconds: over the limit, temp this old goes (a running chat's never does)
EVERY = 20 * 60                        # seconds between sweeps from the scheduler loop
TARGET = 0.9                           # over the limit, free down to this share of it, so it does not run every time
TEMP_DIRS = frozenset({"tmp", "temp", ".tmp", "_tmp", "scratch", "_scratch", "__pycache__", ".pytest_cache",
                       ".mypy_cache", ".ruff_cache", ".hypothesis", ".cache", "node_modules", ".venv", "venv",
                       ".ipynb_checkpoints", ".parcel-cache", ".next", ".turbo"})
MESHPOOL_TEMP = frozenset({"work", "reads", "sec"})          # .meshpool/<these> in a chat's own folder
TEMP_FILES = ("*.tmp", "*.temp", "*.part", "*.crdownload", "*.pyc", "*.pyo", "~$*", ".~lock.*#", "tmp_*", "temp_*",
              "*_tmp.*", "*.tmp.*", ".DS_Store", "Thumbs.db", "*.swp", "nohup.out")

_LOCK = threading.Lock()
_LAST = [0.0]


def _num(key: str, default: float) -> float:
    v = os.environ.get(key)
    if v is None:
        try:
            v = C.read().get(key)
        except Exception:  # noqa: BLE001 - unreadable settings: the default
            v = None
    try:
        return max(0.0, float(v)) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def limit_bytes() -> int:
    """MH_STORAGE_LIMIT_GB (default 15) in bytes; 0 means no limit."""
    return int(_num("MH_STORAGE_LIMIT_GB", DEFAULT_LIMIT_GB) * 1024 ** 3)


def auto_on() -> bool:
    """MH_TEMP_CLEAN: temp files are cleaned on their own (default on)."""
    v = os.environ.get("MH_TEMP_CLEAN")
    if v is None:
        try:
            v = C.read().get("MH_TEMP_CLEAN")
        except Exception:  # noqa: BLE001
            v = None
    return str(v if v is not None else "1").strip().lower() not in ("0", "off", "false", "no")


def keep_seconds() -> float:
    return _num("MH_TEMP_KEEP_HOURS", DEFAULT_KEEP_HOURS) * 3600


def _state_file() -> Path:
    return C.home() / "storage-keeper.json"


def status() -> dict:
    try:
        last = json.loads(_state_file().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        last = {}
    return {"limit_gb": round(limit_bytes() / 1024 ** 3, 2), "auto": auto_on(),
            "keep_hours": round(keep_seconds() / 3600, 2), "last": last if isinstance(last, dict) else {}}


# ---------- what is temp --------------------------------------------------------------------------------------------
def is_temp(rel: str | Path) -> bool:
    """A path relative to a chat's own folder: True when it is temp (see the module text)."""
    parts = Path(str(rel).replace("\\", "/")).parts
    if not parts:
        return False
    if parts[0] == "knowledge":                     # copies of the project's knowledge: kept with the chat
        return False
    if len(parts) >= 3 and parts[0] == ".meshpool" and parts[1] in MESHPOOL_TEMP:
        return True
    if any(p in TEMP_DIRS for p in parts[:-1]):
        return True
    name = parts[-1]
    return any(fnmatch.fnmatchcase(name, pat) or fnmatch.fnmatchcase(name.lower(), pat) for pat in TEMP_FILES)


def _own_roots() -> list[Path]:
    from meshpool_harness import project_store as PS
    root = PS.chats_root()
    try:
        return [d for d in root.iterdir() if d.is_dir() and not d.is_symlink()]
    except OSError:
        return []


def _busy_roots() -> set[str]:
    """Folders of chats that are running now (or waiting on the user): their temp is in use."""
    out: set[str] = set()
    try:
        from meshpool_harness.ui import agent_api as A
        for s in list(A.LIVE.values()):
            if getattr(s, "state", "") not in ("working", "waiting", "starting"):
                continue
            for r in (getattr(getattr(s, "agent", None), "root", None), getattr(s, "workdir", None)):
                if r:
                    with contextlib.suppress(OSError):
                        out.add(os.path.realpath(str(r)))
    except Exception:  # noqa: BLE001, S110 - no app (a test, the command line): nothing is running here
        pass
    return out


def _walk(root: Path):
    """(path, rel, stat) for every file under root, links not followed."""
    for dp, dns, fns in os.walk(root, onerror=lambda e: None):
        dns[:] = [d for d in dns if not os.path.islink(os.path.join(dp, d)) and d != ".git"]
        for f in fns:
            p = os.path.join(dp, f)
            try:
                st = os.lstat(p)
            except OSError:
                continue
            if os.path.islink(p):
                continue
            yield p, os.path.relpath(p, root), st


def _temp_in(root: Path) -> tuple[list, float]:
    """([(path, size, mtime)] of temp files in one chat's folder, newest change of any file in it)."""
    temp, newest = [], 0.0
    try:
        newest = root.stat().st_mtime
    except OSError:
        pass
    for p, rel, st in _walk(root):
        newest = max(newest, st.st_mtime)
        if is_temp(rel):
            temp.append((p, st.st_size, st.st_mtime))
    return temp, newest


def _remove_empty_dirs(root: Path) -> None:
    for dp, dns, fns in os.walk(root, topdown=False, onerror=lambda e: None):
        if Path(dp) == root:
            continue
        rel = os.path.relpath(dp, root)
        if not fns and not dns and (is_temp(os.path.join(rel, "x")) or Path(rel).name in TEMP_DIRS):
            with contextlib.suppress(OSError):
                os.rmdir(dp)


def clean_temp(idle: float, now: float | None = None, need: int = 0) -> dict:
    """Delete temp files in chats' own folders whose chat is not running and whose folder (and the file itself) has
    not changed for `idle` seconds. With `need` > 0, oldest first, and stop once that many bytes are freed."""
    now = time.time() if now is None else now
    busy = _busy_roots()
    cands = []
    for root in _own_roots():
        if os.path.realpath(str(root)) in busy:
            continue
        temp, newest = _temp_in(root)
        if not temp or now - newest < idle:
            continue
        cands += [(m, p, s, root) for p, s, m in temp if now - m >= idle]
    cands.sort()
    freed = files = 0
    touched = set()
    for _m, p, size, root in cands:
        if need and freed >= need:
            break
        try:
            os.unlink(p)
        except OSError:
            continue
        freed += size
        files += 1
        touched.add(root)
    for root in touched:
        _remove_empty_dirs(root)
    return {"freed": freed, "files": files}


# ---------- meshpool's own system temp folders (tempdirs.py) ---------------------------------------------------------
def _alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if pid == os.getpid():
        return True
    try:
        if os.name == "nt":
            import ctypes
            h = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)   # PROCESS_QUERY_LIMITED_INFORMATION
            if not h:
                return False
            ctypes.windll.kernel32.CloseHandle(h)
            return True
        os.kill(pid, 0)
        return True
    except (OSError, AttributeError):
        return False
    except PermissionError:
        return True


def clean_stale_tempdirs(now: float | None = None, max_age: float = 86400) -> dict:
    """Temp folders a meshpool process made (tempdirs.py writes each one to its ledger) that outlived it: the process
    is gone, or it is a short-lived folder older than max_age. A running process's until-exit folder stays."""
    from meshpool_harness import tempdirs as TD
    now = time.time() if now is None else now
    keep, freed, gone = [], 0, 0
    for rec in TD.ledger():
        d, pid, t, short = str(rec.get("d") or ""), int(rec.get("pid") or 0), float(rec.get("t") or 0), \
            bool(rec.get("short"))
        if not d or not os.path.isdir(d) or not _in_temp(d):
            continue                                      # gone, or not a temp folder: never removed from here
        dead = not _alive(pid)
        if dead or (short and now - t > max_age):
            size = _du(Path(d))
            shutil.rmtree(d, ignore_errors=True)
            if not os.path.isdir(d):
                freed += size
                gone += 1
                continue
        keep.append(rec)
    TD.ledger_rewrite(keep)
    return {"freed": freed, "folders": gone}


def _in_temp(d: str) -> bool:
    """d is a folder directly inside a system temp folder (where tempfile.mkdtemp puts them), not the folder itself."""
    import tempfile
    try:
        parent = os.path.realpath(os.path.dirname(os.path.realpath(d)))
    except OSError:
        return False
    roots = {tempfile.gettempdir(), os.environ.get("TMPDIR") or "", os.environ.get("TEMP") or "", "/tmp"}
    return any(r and parent == os.path.realpath(r) for r in roots)


def _du(p: Path) -> int:
    from meshpool_harness.ui import account_api as SV
    return SV._du(p)


# ---------- one pass -------------------------------------------------------------------------------------------------
def sweep(now: float | None = None) -> dict:
    """Clean temp, then keep the data folder under the limit. Never deletes outputs, chat history or attachments."""
    now = time.time() if now is None else now
    out = {"t": now, "freed": 0, "temp_files": 0, "tempdirs": 0, "undo": 0, "steps": 0, "cache": 0, "over": False}
    if not _LOCK.acquire(blocking=False):
        return out                                        # a sweep is already running
    try:
        if auto_on():
            r = clean_temp(keep_seconds(), now)
            out["freed"] += r["freed"]
            out["temp_files"] += r["files"]
            r = clean_stale_tempdirs(now)
            out["freed"] += r["freed"]
            out["tempdirs"] += r["folders"]
            got = clean_dead_undo(now)
            out["freed"] += got
            out["undo"] += got
        lim = limit_bytes()
        total = _du(C.home()) if lim else 0
        out["total"] = total
        if lim and total > lim:
            need = int(total - lim * TARGET)
            steps = []
            if auto_on():
                steps.append(("temp_files", lambda n: clean_temp(IDLE_OVER, now, n)))
                steps.append(("steps", lambda n: _trim_step_outputs(n, now)))
            steps += [("undo", _trim_undo), ("cache", _trim_window_cache)]
            for key, fn in steps:
                if need <= 0:
                    break
                try:
                    r = fn(need)
                except Exception as e:  # noqa: BLE001 - one step failing never stops the others
                    _swallowed(e)
                    continue
                got = int(r.get("freed", 0) if isinstance(r, dict) else r or 0)
                out["freed"] += got
                if key == "temp_files" and isinstance(r, dict):
                    out["temp_files"] += r.get("files", 0)
                else:
                    out[key] += got
                need -= got
            out["total"] = _du(C.home())
            out["over"] = out["total"] > lim                # only outputs and chats are left: the user decides
        with contextlib.suppress(OSError):
            _state_file().parent.mkdir(parents=True, exist_ok=True)
            from meshpool_harness import fsio
            fsio.atomic_write_json(_state_file(), out, fsync=False)
        return out
    except Exception as e:  # noqa: BLE001 - storage upkeep never breaks the app
        _swallowed(e)
        return out
    finally:
        _LOCK.release()


def clean_dead_undo(now: float) -> int:
    """Undo copies of folders in which no chat is left (chats deleted before 0.0.52 left theirs behind), a day old."""
    from meshpool_harness.ui import account_api as SV
    root, freed = SV._checkpoints_root(), 0
    for d in (list(root.iterdir()) if root.is_dir() else []):
        try:
            f = d / "chats.json"
            reg = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(reg, dict) or not reg or now - f.stat().st_mtime < 86400 or \
                    any(Path(sp).is_dir() for sp in reg):
                continue
        except (OSError, ValueError):
            continue                                  # no list, or unreadable: cannot tell, kept
        n = _du(d)
        shutil.rmtree(d, ignore_errors=True)
        freed += n - (_du(d) if d.exists() else 0)
    return freed


def _trim_step_outputs(need: int, now: float) -> int:
    """The full inputs and outputs of single steps (the run trace's blobs, tool-output/), oldest first, of chats that are
    not running. The chat itself, its log and the part of each output the chat shows stay."""
    from meshpool_harness import session_store as SS
    from meshpool_harness.agent.core import SESSIONS
    busy, cands = set(), []
    with contextlib.suppress(Exception):
        from meshpool_harness.ui import agent_api as A
        busy = {sid for sid, s in list(A.LIVE.items()) if getattr(s, "state", "") in ("working", "waiting", "starting")}
    for sub in ("blobs", "tool-output"):
        for d in (SESSIONS.glob(f"*/{sub}") if SESSIONS.is_dir() else []):
            if d.parent.name in busy or d.is_symlink():
                continue
            for e in os.scandir(d):
                if e.is_file(follow_symlinks=False) and not SS.is_picture(e.name):     # a picture belongs to a message
                    st = e.stat(follow_symlinks=False)
                    if now - st.st_mtime >= IDLE_OVER:
                        cands.append((st.st_mtime, st.st_size, e.path))
    freed = 0
    for _m, size, p in sorted(cands):
        if freed >= need:
            break
        with contextlib.suppress(OSError):
            os.unlink(p)
            freed += size
    return freed


def _trim_undo(need: int) -> int:
    """The oldest Undo copies of chats that are not open, until `need` bytes are freed."""
    from meshpool_harness.ui import account_api as SV
    root = SV._checkpoints_root()
    have = _du(root)
    if have <= 0:
        return 0
    keep_mb = max(0, (have - need) // (1024 * 1024))
    if keep_mb < 1:
        return SV.clear_checkpoints()
    return SV.prune_checkpoints(keep_mb)


def _trim_window_cache(need: int) -> int:
    from meshpool_harness.ui import account_api as SV
    return SV.clear_window_cache()


def maybe_sweep(now: float | None = None) -> dict | None:
    now = time.time() if now is None else now
    if now - _LAST[0] < EVERY:
        return None
    _LAST[0] = now
    return sweep(now)


def _swallowed(e) -> None:
    try:
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "storage_keeper")
    except Exception:  # noqa: BLE001, S110
        pass
