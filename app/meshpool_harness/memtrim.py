"""Give memory the app has already freed back to the computer.

A soak (testkit/soak_app.py, 0.0.51) showed the app process climbing for as long as it ran while its live data did not:
after 12 minutes Python held 79 MB, the C heap had 82 MB in use, and another 453 MB was memory already freed that glibc
kept. Every request and preview runs in its own thread, glibc gives threads their own heaps (up to 8 per core), and the
page pictures drawn in them leave each heap at its largest size. Nothing leaked, but the computer never got it back.

  tune()    once, before the server's threads start: a few shared heaps instead of dozens, and large blocks (a page
            picture) mapped on their own, so freeing one returns it at once. Linux only.
  trim()    hand back what is free now: malloc_trim on Linux, malloc_zone_pressure_relief on macOS. Windows returns
            freed blocks itself.
  start()   tune(), then trim() in a daemon thread, only when the process has grown since the last one. Every 15 seconds:
            checking a changed deck or workbook takes 20 to 40 MB for a moment, and once a minute left the app holding
            them most of the time (185 to 205 MB in a soak, 140 to 165 now). A trim takes 2 to 10 ms.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading

from meshpool_harness.core.swallowed import swallowed

EVERY_S = 15.0
GREW = 8 * 1024 * 1024            # a smaller change is not worth a walk over the heaps
M_MMAP_THRESHOLD, M_ARENA_MAX = -3, -8          # malloc.h
ARENAS, MAPPED = 4, 1024 * 1024
_STARTED: list = []


def _libc():
    return ctypes.CDLL(None, use_errno=False)


def tune() -> bool:
    """Fewer malloc heaps, and big blocks mapped on their own. A value the user set (MALLOC_ARENA_MAX) is kept."""
    if not sys.platform.startswith("linux") or os.environ.get("MALLOC_ARENA_MAX"):
        return False
    try:
        mallopt = _libc().mallopt                 # musl has none: AttributeError
        return bool(mallopt(M_ARENA_MAX, ARENAS)) and bool(mallopt(M_MMAP_THRESHOLD, MAPPED))
    except (OSError, AttributeError) as e:
        swallowed(e, "memtrim.tune")
        return False


def trim() -> bool:
    """Hand freed memory back to the system. False when this system has no call for it."""
    try:
        if sys.platform.startswith("linux"):
            _libc().malloc_trim(ctypes.c_size_t(0))
            return True
        if sys.platform == "darwin":
            relief = _libc().malloc_zone_pressure_relief
            relief.argtypes, relief.restype = [ctypes.c_void_p, ctypes.c_size_t], ctypes.c_size_t
            relief(None, 0)
            return True
    except (OSError, AttributeError) as e:
        swallowed(e, "memtrim.trim")
    return False


def _rss() -> int:
    import psutil
    return int(psutil.Process().memory_info().rss)


def _loop(stop: threading.Event) -> None:
    low = 0                               # the size after the last trim, or smaller if it shrank since
    while not stop.wait(EVERY_S):
        try:
            now = _rss()
            if now < low + GREW:
                low = min(low, now)
                continue
            if not trim():
                return
            low = _rss()
        except Exception as e:  # noqa: BLE001 - upkeep never takes the app down
            swallowed(e, "memtrim.loop")


def start() -> threading.Event:
    """Tune malloc and keep trimming until the returned event is set. A second call returns the first one's event."""
    if not _STARTED:
        tune()
        stop = threading.Event()
        _STARTED.append(stop)
        threading.Thread(target=_loop, args=(stop,), daemon=True, name="meshpool-memtrim").start()
    return _STARTED[0]
