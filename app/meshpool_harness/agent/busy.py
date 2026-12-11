"""A helper process that is still working after its call returned says so, so the idle reaper (mcp._reap_loop) does
not stop it.

The office server answers a deck, workbook or document call within about 30 s and keeps building in a thread of its
own (office_mcp_server._engine, since 0.0.30). The reaper stopped any pooled server with no call in flight for
MH_MCP_IDLE_S (60 s, less in low-memory mode), so a build longer than that was killed with its server whenever the
agent did not ask for its status in time. The agent then saw "lost when the office engine restarted" and built the
same deck again, over and over (owner's Mac, Dec 2026: four restarts, an hour, no deck).

While a job runs, its server holds <home>/mcp-busy/<pid>. The reaper leaves a process alone while that file exists
and is younger than MAX_S; a file left behind by a process that died names a pid that no longer runs a server.
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

MAX_S = 24 * 3600.0            # a stuck marker expires. Not 2 h: the marker's age is wall-clock time, and a laptop
                               # asleep for longer woke up to a server stopped mid-build (0.0.32 audit); the build's own
                               # deadline counts awake time only (office_jobs.AwakeClock) and still ends a stuck job
_LOCK = threading.Lock()
_COUNT = [0]


def _path(pid: int) -> Path:
    from meshpool_harness import config as C
    return C.home() / "mcp-busy" / str(int(pid))


def enter() -> None:
    """This process starts work that outlives its call. Never raises."""
    with _LOCK:
        _COUNT[0] += 1
        try:
            p = _path(os.getpid())
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
        except OSError:
            pass


def leave() -> None:
    """That work is done; the file goes when nothing else in this process is running. Never raises."""
    with _LOCK:
        _COUNT[0] = max(0, _COUNT[0] - 1)
        if _COUNT[0]:
            return
        try:
            _path(os.getpid()).unlink(missing_ok=True)
        except OSError:
            pass


def held(pid) -> bool:
    """True while process pid says it is still working."""
    try:
        if not pid:
            return False
        return time.time() - _path(int(pid)).stat().st_mtime < MAX_S
    except (OSError, ValueError, TypeError):
        return False
