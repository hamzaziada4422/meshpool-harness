"""End a process and everything it started, and run a command whose time limit ends its whole tree.

    p = subprocess.Popen(cmd, **group_kw())      # its own process group (POSIX) / process group, no window (Windows)
    kill_tree(p)                                 # killpg on macOS and Linux (even when the leader already exited),
                                                 # the Job Object and taskkill /T on Windows, psutil for strays
    r = run(cmd, timeout=60, capture_output=True, text=True)   # like subprocess.run; a timeout kills the tree

A plain p.kill() (or subprocess.run's own timeout) ends only the process it started: a shell's command, npx's node,
git's helpers, a browser's renderers keep running. A process group outlives its leader, so on POSIX the group is
signalled even when the leader is gone already.
"""
from __future__ import annotations

import os
import signal
import subprocess
import time

_NO_WINDOW = 0x08000000

try:                      # imported here, once, on the real platform: a first import from inside a call could happen
    import psutil as _psutil          # while a test pretends to be another system, and poison the module for good
except Exception:  # noqa: BLE001
    _psutil = None


def group_kw() -> dict:
    """Popen keyword arguments that give the new process its own group (its pid is the group id on POSIX)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | _NO_WINDOW}
    return {"start_new_session": True}


def _descendants(pid: int) -> list:
    """Every live process under pid (psutil), so strays that left the group (setsid) are ended too. [] without it."""
    if _psutil is None:
        return []
    try:
        return _psutil.Process(pid).children(recursive=True)
    except Exception:  # noqa: BLE001 - the process is gone
        return []


def _killpg(pid: int, sig) -> bool:
    """Signal the group led by pid. False when there is no such group (or it is ours: never signal ourselves)."""
    try:
        if pid <= 0 or pid == os.getpgrp():
            return False
        os.killpg(pid, sig)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _group_alive(pid: int) -> bool:
    return _killpg(pid, 0)


def kill_tree(p, grace: float = 0.0) -> None:
    """End p and everything it started. `grace` seconds (POSIX): SIGTERM first, then SIGKILL for what is left.
    Never raises; reaps p when it can."""
    if p is None:
        return
    pid = getattr(p, "pid", None)
    try:
        alive = p.poll() is None
    except Exception:  # noqa: BLE001
        alive = True
    kids = _descendants(pid) if (alive and pid) else []
    if os.name == "nt":
        try:
            from meshpool_harness import winjob
            winjob.terminate(p)               # the command's job: everything it started, even after its shell is gone
        except Exception:  # noqa: BLE001
            pass
        try:
            if p.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=15,
                               creationflags=_NO_WINDOW)
        except Exception:  # noqa: BLE001
            pass
    elif pid:
        if grace > 0 and _killpg(pid, signal.SIGTERM):
            end = time.monotonic() + grace
            while time.monotonic() < end:
                try:
                    p.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    continue
                except Exception:  # noqa: BLE001
                    pass
                if not _group_alive(pid):    # leader gone: wait for the rest of the group too
                    break
                time.sleep(0.05)
        _killpg(pid, signal.SIGKILL)          # always: the group outlives its leader when children remain
    for k in kids:
        try:
            k.kill()
        except Exception:  # noqa: BLE001
            pass
    try:
        p.kill()
    except Exception:  # noqa: BLE001
        pass
    try:
        p.wait(timeout=5)
    except Exception:  # noqa: BLE001
        pass


def run(cmd, timeout: float | None = None, *, input=None, capture_output: bool = False, check: bool = False,
        confine: bool = False, **kw) -> subprocess.CompletedProcess:
    """subprocess.run with the process in its own group and the whole tree killed on a timeout (or on any error,
    Ctrl+C included). Raises subprocess.TimeoutExpired after the kill, like subprocess.run. `confine` (Windows):
    also give it a kill-on-close Job Object, so its tree can be ended even after its first process has gone."""
    for k, v in group_kw().items():
        if k == "creationflags":
            kw[k] = kw.get(k, 0) | v
        else:
            kw.setdefault(k, v)
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    p = subprocess.Popen(cmd, **kw)
    if confine and os.name == "nt":
        try:
            from meshpool_harness import winjob
            winjob.confine(p, cap=0)
        except Exception:  # noqa: BLE001
            pass
    try:
        out, err = p.communicate(input, timeout=timeout)
    except subprocess.TimeoutExpired:
        kill_tree(p)
        try:
            out, err = p.communicate(timeout=5)
        except Exception:  # noqa: BLE001 - a stray holding the pipe open: give up on the rest of the output
            out = err = None
        raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err) from None
    except BaseException:
        kill_tree(p)
        raise
    r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
    if check:
        r.check_returncode()
    return r
