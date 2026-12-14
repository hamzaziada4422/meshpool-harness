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


def _dir() -> Path:
    """The folder the pool named when it started this server (MH_BUSY_DIR), so both sides agree even when MESHPOOL_HOME
    differs between them; else meshpool's home."""
    d = os.environ.get("MH_BUSY_DIR")
    if d:
        return Path(d)
    from meshpool_harness import config as C
    return C.home() / "mcp-busy"


def _name() -> str:
    """This server's marker name: the key the pool gave it (MH_BUSY_KEY), else its pid. On Windows a venv's python.exe is
    a launcher that starts the real interpreter as a child, so the pid the pool watched was never the pid that wrote
    the marker, and the reaper stopped a server mid-build (0.0.32 audit)."""
    return os.environ.get("MH_BUSY_KEY") or str(os.getpid())


def _path(name) -> Path:
    return _dir() / str(name)


_WARNED = [False]


def enter() -> None:
    """This process starts work that outlives its call. Never raises."""
    with _LOCK:
        _COUNT[0] += 1
        try:
            p = _path(_name())
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
        except OSError as e:                     # the reaper cannot see this build: said once, in the incident log
            if not _WARNED[0]:
                _WARNED[0] = True
                try:
                    from meshpool_harness import incidents as _IN
                    _IN.record("office", "busy_marker_failed", "busy", e, recovered=False)
                except Exception:  # noqa: BLE001, S110
                    pass


def leave() -> None:
    """That work is done; the file goes when nothing else in this process is running. Never raises."""
    with _LOCK:
        _COUNT[0] = max(0, _COUNT[0] - 1)
        if _COUNT[0]:
            return
        try:
            _path(_name()).unlink(missing_ok=True)
        except OSError:
            pass


def held(pid, key: str = "", folder: str = "") -> bool:
    """True while the server started with MH_BUSY_KEY=key (or process pid) says it is still working."""
    base = Path(folder) if folder else _dir()
    for name in (key, str(int(pid)) if str(pid or "").isdigit() and int(pid) else ""):
        if not name:
            continue
        try:
            if time.time() - (base / name).stat().st_mtime < MAX_S:
                return True
        except OSError:
            continue
    return False
