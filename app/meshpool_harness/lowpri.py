"""Background work runs below normal priority, so the laptop stays responsive while meshpool builds (older business
laptops with 4 cores run Outlook, Teams and Excel next to us).

- Windows: BELOW_NORMAL_PRIORITY_CLASS for every helper process meshpool starts (winproc.py adds the flag to each
  Popen; LibreOffice and its children inherit it), and THREAD_PRIORITY_BELOW_NORMAL for a heavy thread of our own.
- Linux: nice +10 for a heavy thread (Linux nice is per thread). macOS: setpriority is per process only, so the app
  itself is left alone there.
- MH_LOW_PRIORITY=0 turns all of it off.

`background()` is a context manager for in-process heavy work (OCR, a deck render): the thread's priority is lowered
inside the block (Windows: restored after it; Linux: the worker thread stays low, as a nice value cannot be taken
back without privileges). It never raises.
"""
from __future__ import annotations

import contextlib
import os
import sys
import threading


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


BELOW_NORMAL_PRIORITY_CLASS = 0x00004000
THREAD_PRIORITY_BELOW_NORMAL = -1
THREAD_PRIORITY_NORMAL = 0
NICE = 10
_PRIORITY_CLASSES = 0x20 | 0x40 | 0x80 | 0x100 | 0x4000 | 0x8000   # NORMAL, IDLE, HIGH, REALTIME, BELOW, ABOVE


def enabled() -> bool:
    return os.environ.get("MH_LOW_PRIORITY", "1").strip() != "0"


def _win_thread(level: int) -> int | None:
    """Set the calling thread's priority on Windows; returns the previous level (None when it cannot be told)."""
    try:
        import ctypes
        k = ctypes.windll.kernel32                        # type: ignore[attr-defined]
        k.GetCurrentThread.restype = ctypes.c_void_p
        h = ctypes.c_void_p(k.GetCurrentThread())
        k.GetThreadPriority.argtypes = [ctypes.c_void_p]
        k.SetThreadPriority.argtypes = [ctypes.c_void_p, ctypes.c_int]
        old = k.GetThreadPriority(h)
        if old == 0x7FFFFFFF:                             # THREAD_PRIORITY_ERROR_RETURN
            return None
        k.SetThreadPriority(h, level)
        return int(old)
    except Exception:  # noqa: BLE001
        return None


def current() -> int | None:
    """This thread's nice value on Linux, its priority level on Windows, else None."""
    try:
        if os.name == "nt":
            return _win_thread_get()
        if sys.platform.startswith("linux"):
            return os.getpriority(os.PRIO_PROCESS, threading.get_native_id())
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "lowpri.current")
    return None


def _win_thread_get() -> int | None:
    try:
        import ctypes
        k = ctypes.windll.kernel32                        # type: ignore[attr-defined]
        k.GetCurrentThread.restype = ctypes.c_void_p
        k.GetThreadPriority.argtypes = [ctypes.c_void_p]
        return int(k.GetThreadPriority(ctypes.c_void_p(k.GetCurrentThread())))
    except Exception:  # noqa: BLE001
        return None


@contextlib.contextmanager
def background():
    """Lower this thread's priority for the block (threads it starts inside the block, such as the ONNX worker pool
    on Linux, inherit it), then put it back."""
    undo = None
    if enabled():
        try:
            if os.name == "nt":
                old = _win_thread(THREAD_PRIORITY_BELOW_NORMAL)
                if old is not None:
                    undo = lambda: _win_thread(old)       # noqa: E731
            elif sys.platform.startswith("linux"):
                tid = threading.get_native_id()
                old = os.getpriority(os.PRIO_PROCESS, tid)
                if old < NICE:                                # a user cannot lower a nice value again: the thread
                    os.setpriority(os.PRIO_PROCESS, tid, NICE)   # stays low (it is a worker; they are short-lived)
        except Exception:  # noqa: BLE001
            undo = None
    try:
        yield
    finally:
        if undo:
            try:
                undo()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "lowpri.background")


def lower_process() -> bool:
    """Below normal priority for this whole process (a helper that does only background work, such as the Office tool
    server that builds decks and workbooks). Returns True when it was lowered."""
    if not enabled():
        return False
    try:
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32                    # type: ignore[attr-defined]
            k.GetCurrentProcess.restype = ctypes.c_void_p
            k.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            return bool(k.SetPriorityClass(ctypes.c_void_p(k.GetCurrentProcess()), BELOW_NORMAL_PRIORITY_CLASS))
        os.nice(5)
        return True
    except Exception:  # noqa: BLE001
        return False


def popen_flags(creationflags: int = 0) -> int:
    """creationflags for a Windows helper process: below normal priority unless it asked for a console or detached."""
    if not enabled() or creationflags & _PRIORITY_CLASSES:    # a site that chose its own class keeps it
        return creationflags
    return creationflags | BELOW_NORMAL_PRIORITY_CLASS
