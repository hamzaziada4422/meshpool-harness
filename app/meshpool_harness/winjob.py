"""Windows Job Objects: the app's whole process tree dies with the app, and a shell command has a memory ceiling.

No administrator rights are needed (a Job Object is an ordinary user-level object). Two uses:

* ``adopt_app()``: the running app joins one job marked "kill on close". Every program it starts (LibreOffice, Git,
  Python, tool servers) is in that job too, so when the app is closed, crashes or is killed from Task Manager the
  children go with it instead of staying behind and holding files open (an Excel file, a LibreOffice profile).
  Programs that must outlive the app (the updater's installer) start with CREATE_BREAKAWAY_FROM_JOB, see winproc.py.
  The job allows that only while such a program is being started (``door()``). When it always did, the shell of Git
  for Windows saw it and started every program that way, so what a chat's engine ran outlived Stop and the app.
* ``confine(proc)``: one shell command gets its own (nested) job with a memory ceiling, so a runaway script cannot
  freeze a laptop. Nested jobs need Windows 8 or later; on anything else, or when Windows refuses, nothing happens.
  Start the command with ``held()`` in its creationflags: it then waits until confine() has put it in its job, so
  nothing it starts can be outside.

Everything here is a no-op off Windows, and never raises: a refusal just means the old behaviour (taskkill) stays.
"""
from __future__ import annotations

import contextlib
import ctypes
import os
import threading

KILL_ON_JOB_CLOSE = 0x00002000
BREAKAWAY_OK = 0x00000800
SILENT_BREAKAWAY_OK = 0x00001000
JOB_MEMORY = 0x00000200
EXTENDED_LIMIT_INFO = 9
PROCESS_ID_LIST = 3
CREATE_BREAKAWAY_FROM_JOB = 0x01000000
CREATE_SUSPENDED = 0x00000004

_LOCK = threading.Lock()
_DOOR = threading.RLock()
_APP = {"job": None, "tried": False, "breakaway": False, "nested": False}
_KEEP: list = []                       # per-command job handles stay open until the command's process is gone


class _Basic(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", ctypes.c_uint32), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", ctypes.c_uint32),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", ctypes.c_uint32),
                ("SchedulingClass", ctypes.c_uint32)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOps", "WriteOps", "OtherOps", "ReadBytes", "WriteBytes",
                                               "OtherBytes")]


class _Extended(ctypes.Structure):
    _fields_ = [("Basic", _Basic), ("Io", _IoCounters), ("ProcessMemoryLimit", ctypes.c_size_t),
                ("JobMemoryLimit", ctypes.c_size_t), ("PeakProcessMemoryUsed", ctypes.c_size_t),
                ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)          # AttributeError off Windows: callers catch it
    k.CreateJobObjectW.argtypes, k.CreateJobObjectW.restype = [ctypes.c_void_p, ctypes.c_wchar_p], ctypes.c_void_p
    k.SetInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32]
    k.SetInformationJobObject.restype = ctypes.c_int
    k.IsProcessInJob.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.POINTER(ctypes.c_int)]
    k.IsProcessInJob.restype = ctypes.c_int
    k.QueryInformationJobObject.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p]
    k.QueryInformationJobObject.restype = ctypes.c_int
    k.AssignProcessToJobObject.argtypes, k.AssignProcessToJobObject.restype = [ctypes.c_void_p, ctypes.c_void_p], ctypes.c_int
    k.GetCurrentProcess.argtypes, k.GetCurrentProcess.restype = [], ctypes.c_void_p
    k.CloseHandle.argtypes, k.CloseHandle.restype = [ctypes.c_void_p], ctypes.c_int
    k.TerminateJobObject.argtypes, k.TerminateJobObject.restype = [ctypes.c_void_p, ctypes.c_uint32], ctypes.c_int
    return k


def _make_job(k, flags: int, job_memory: int = 0):
    """A new job with these limits, or None."""
    job = k.CreateJobObjectW(None, None)
    if not job:
        return None
    if not _limits(k, job, flags, job_memory):
        k.CloseHandle(job)
        return None
    return job


def _limits(k, job, flags: int, job_memory: int = 0) -> bool:
    info = _Extended()
    info.Basic.LimitFlags = flags | (JOB_MEMORY if job_memory else 0)
    info.JobMemoryLimit = int(job_memory)
    return bool(k.SetInformationJobObject(job, EXTENDED_LIMIT_INFO, ctypes.byref(info), ctypes.sizeof(info)))


def _off() -> bool:
    return os.environ.get("MH_NO_JOB", "").strip().lower() in ("1", "true", "yes")


def adopt_app(name: str | None = None, k=None) -> bool:
    """Put this process in a "kill on close" job, once. True when it is in one now. MH_NO_JOB=1 turns it off."""
    if (name or os.name) != "nt" or _off():
        return False
    with _LOCK:
        if _APP["tried"]:
            return _APP["job"] is not None
        _APP["tried"] = True
        try:
            k = k or _kernel32()
            job = _make_job(k, KILL_ON_JOB_CLOSE)
            inside = ctypes.c_int(0)                    # one of the app's helpers is in the app's job already
            _APP["nested"] = bool(k.IsProcessInJob(k.GetCurrentProcess(), None, ctypes.byref(inside)) and inside.value)
            if job and k.AssignProcessToJobObject(job, k.GetCurrentProcess()):
                _APP["job"] = job                       # the handle is never closed: closing it (at exit) kills the tree
                _APP["breakaway"] = True
                return True
            if job:
                k.CloseHandle(job)
        except (OSError, AttributeError, ValueError):
            pass
        return False


@contextlib.contextmanager
def door(k=None, every: bool = False):
    """While this is open, a program started with CREATE_BREAKAWAY_FROM_JOB leaves the app's job: the updater's
    installer must. every=True: so does any program this process starts, for a start that cannot carry the flag
    (os.startfile). A program with a job of its own keeps its children in it either way. Gives False when there is no app job to leave (or Windows refused), and then changes nothing."""
    with _DOOR:
        job = _APP["job"] if _APP["breakaway"] else None
        opened = False
        try:
            if job is not None:
                k = k or _kernel32()
                opened = _limits(k, job, KILL_ON_JOB_CLOSE | BREAKAWAY_OK | (SILENT_BREAKAWAY_OK if every else 0))
        except (OSError, AttributeError, ValueError):
            opened = False
        try:
            yield opened
        finally:
            if opened:
                try:
                    _limits(k, job, KILL_ON_JOB_CLOSE)
                except (OSError, AttributeError, ValueError):
                    pass


def nested() -> bool:
    """This process was in a job before it made its own (a helper of the app is): what it starts cannot leave that."""
    return bool(_APP["nested"])


def members(proc, name: str | None = None, k=None) -> set:
    """The ids of every program in the job confine() gave this process, itself included. A program whose parent has
    gone is there too: the parent links of a Git Bash command end at once, and a search along them missed it."""
    if (name or os.name) != "nt" or _off():
        return set()
    out: set = set()
    try:
        k = k or _kernel32()
        with _LOCK:
            jobs = [j for j, p in _KEEP if p is proc]
        for j in jobs:
            for room in (512, 8192):
                class _Ids(ctypes.Structure):
                    _fields_ = [("assigned", ctypes.c_uint32), ("listed", ctypes.c_uint32), ("ids", ctypes.c_size_t * room)]
                got = _Ids()
                ok = k.QueryInformationJobObject(j, PROCESS_ID_LIST, ctypes.byref(got), ctypes.sizeof(got), None)
                if ok and got.listed >= got.assigned or room == 8192:
                    out |= {int(x) for x in got.ids[:min(got.listed, room)]}
                    break
    except (OSError, AttributeError, ValueError):
        pass
    return out


def memory_cap_bytes(total_bytes: int | None = None) -> int:
    """The ceiling for one shell command: MH_CMD_MEMORY_MB, else half of this computer's memory but between 2 and 8
    GB. 0 means no ceiling (MH_CMD_MEMORY_MB=0)."""
    raw = os.environ.get("MH_CMD_MEMORY_MB", "").strip()
    if raw:
        try:
            return max(0, int(raw)) * 1024 * 1024
        except ValueError:
            pass
    if total_bytes is None:
        try:
            import psutil
            total_bytes = int(psutil.virtual_memory().total)
        except Exception:  # noqa: BLE001
            total_bytes = 8 * 1024 ** 3
    gb = 1024 ** 3
    return max(2 * gb, min(8 * gb, total_bytes // 2))


def held(name: str | None = None) -> int:
    """The creation flag for a command that confine() is called on next: it starts paused, and confine() lets it go."""
    return CREATE_SUSPENDED if (name or os.name) == "nt" and not _off() else 0


def _let_go(proc) -> None:
    """Let a command started with held() run. Nothing happens to one that runs already."""
    try:
        nt = ctypes.WinDLL("ntdll")
        nt.NtResumeProcess.argtypes, nt.NtResumeProcess.restype = [ctypes.c_void_p], ctypes.c_long
        if nt.NtResumeProcess(int(proc._handle)) >= 0:
            return
    except (OSError, AttributeError, ValueError, TypeError):
        pass
    try:
        import psutil
        psutil.Process(proc.pid).resume()
    except Exception:  # noqa: BLE001, S110 - it has ended, or was never paused
        pass


def confine(proc, name: str | None = None, k=None, cap: int | None = None) -> bool:
    """_confine(), and then the command may run, whatever Windows said (see held())."""
    try:
        return _confine(proc, name, k, cap)
    finally:
        if (name or os.name) == "nt" and not _off():
            _let_go(proc)


def _confine(proc, name: str | None, k, cap: int | None) -> bool:
    """Give a just-started command a job with a memory ceiling (and kill-on-close, so it cannot outlive the app even
    if the app's own job could not be made). True when Windows accepted it. Never raises."""
    if (name or os.name) != "nt" or _off():
        return False
    try:
        k = k or _kernel32()
        cap = memory_cap_bytes() if cap is None else cap
        job = _make_job(k, KILL_ON_JOB_CLOSE, cap)
        if not job:
            return False
        h = getattr(proc, "_handle", None)
        if h is None or not k.AssignProcessToJobObject(job, int(h)):
            k.CloseHandle(job)
            return False
        with _LOCK:
            _KEEP.append((job, proc))
            if len(_KEEP) > 32:                          # handles of commands that are over: let Windows have them back
                for j, p in list(_KEEP):
                    if p.poll() is not None:
                        _KEEP.remove((j, p))
                        k.CloseHandle(j)
        return True
    except (OSError, AttributeError, ValueError):
        return False


def terminate(proc, name: str | None = None, k=None) -> bool:
    """End a command and everything it started through the job confine() gave it: at once, and also what a Git Bash
    command left behind after its shell had gone (taskkill /T follows parent ids, which a dead shell no longer has).
    True when a job was found and ended. Never raises."""
    if (name or os.name) != "nt" or _off():
        return False
    try:
        k = k or _kernel32()
        with _LOCK:
            jobs = [j for j, p in _KEEP if p is proc]
        done = False
        for j in jobs:
            done = bool(k.TerminateJobObject(j, 1)) or done
        return done
    except (OSError, AttributeError, ValueError):
        return False
