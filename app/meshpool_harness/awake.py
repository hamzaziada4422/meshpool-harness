"""Keeps the computer from going to sleep on its own while a task runs (the screen may still turn off).

hold() when a turn starts, release() when it ends; counted, so several chats at once keep it awake until the last
ends. macOS: caffeinate -i. Windows: SetThreadExecutionState from one keeper thread. Linux: systemd-inhibit when
there is one. MH_KEEP_AWAKE=0 turns it off.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
import time


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_lock = threading.Lock()
_count = 0
_proc: subprocess.Popen | None = None
_win: threading.Event | None = None
_gave_up = False                    # the holder ended by itself (no D-Bus, no logind): not started again this run


def _command() -> list[str] | None:
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        return ["caffeinate", "-i", "-w", str(os.getpid())]          # also ends if meshpool goes away
    if sys.platform.startswith("linux") and shutil.which("systemd-inhibit"):
        return ["systemd-inhibit", "--what=idle:sleep", "--who=meshpool", "--why=A task is running",
                "--mode=block", "sleep", "infinity"]
    return None


def _windows_keeper(stop: threading.Event) -> None:
    import ctypes
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001
    k = ctypes.windll.kernel32                                         # type: ignore[attr-defined]
    k.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED)
    stop.wait()
    k.SetThreadExecutionState(ES_CONTINUOUS)


def _start() -> None:
    global _proc, _win
    if sys.platform == "win32":
        _win = threading.Event()
        threading.Thread(target=_windows_keeper, args=(_win,), daemon=True).start()
        return
    cmd = None if _gave_up else _command()
    if cmd:
        try:
            _proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL, start_new_session=True)   # its own group: the
            #                         `sleep infinity` systemd-inhibit starts is ended with it, never left behind
        except OSError:
            _proc = None
            return
        threading.Thread(target=_reap, args=(_proc,), name="awake-reap", daemon=True).start()


def _reap(p: subprocess.Popen) -> None:
    """Wait on the holder so it never stays a zombie: systemd-inhibit with no D-Bus (a container, a minimal desktop)
    exits at once, and nothing else waited on it until the turn ended."""
    global _proc, _gave_up
    try:
        p.wait()
    except Exception:  # noqa: BLE001
        return
    with _lock:
        if _proc is p:                          # it ended by itself, not through _stop: it cannot hold the computer
            _proc = None
            _gave_up = True


def _stop() -> None:
    global _proc, _win
    if _win is not None:
        _win.set()
        _win = None
    p, _proc = _proc, None
    if p is not None:
        from meshpool_harness import proctree
        proctree.kill_tree(p, grace=2)          # the holder and what it started (systemd-inhibit's sleep)


def _at_exit() -> None:
    """The app is quitting with a turn still holding the computer awake: end the holder too (systemd-inhibit and its
    `sleep infinity` would otherwise keep the computer from sleeping long after meshpool is gone)."""
    global _count
    with _lock:
        _count = 0
        _stop()


__import__("atexit").register(_at_exit)


def hold() -> None:
    global _count
    if os.environ.get("MH_KEEP_AWAKE") == "0":
        return
    with _lock:
        _count += 1
        if _count == 1:
            _start()


def release() -> None:
    global _count
    with _lock:
        if _count <= 0:
            return
        _count -= 1
        if _count == 0:
            _stop()


def clock() -> float:
    """Seconds the computer was awake, from some fixed point. A Mac's and Linux's time.monotonic stops in sleep;
    Windows' goes on, so its unbiased interrupt time is read there."""
    if sys.platform == "win32":
        try:
            import ctypes
            t = ctypes.c_ulonglong()
            if ctypes.windll.kernel32.QueryUnbiasedInterruptTime(ctypes.byref(t)):   # type: ignore[attr-defined]
                return t.value / 1e7
        except (AttributeError, OSError):
            pass
    return time.monotonic()


class Deadline:
    """A time limit in seconds the computer was awake. A limit read from the wall clock ended every command and tool
    call that was running when a laptop's lid closed: at wake-up the clock was hours past it."""

    def __init__(self, seconds: float):
        self._end = clock() + float(seconds)

    def left(self) -> float:
        return self._end - clock()

    def over(self) -> bool:
        return self.left() <= 0


def held() -> bool:
    return _count > 0
