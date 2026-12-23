"""One meshpool UI server per MESHPOOL_HOME. Two of them on the same home share the same chats and write over each
other, so the second one stops and says where the first one is.

The lock is the file ui.lock in the home folder: {"pid": ..., "port": ...}. It is looked at and taken under one file
lock, so two servers that start at the same moment cannot both win. A lock whose pid is gone (a crash) is taken over."""
from __future__ import annotations

import contextlib
import json
import os
import time
from pathlib import Path

from meshpool_harness import config as C
from meshpool_harness import fsio
from meshpool_harness.harnesses import _pid_alive


def lock_path() -> Path:
    return C.home() / "ui.lock"


def _read(p: Path) -> dict:
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _answers(port) -> bool:
    """Is a server listening on 127.0.0.1:port? A crash can leave a lock whose pid was reused by an unrelated process."""
    import socket
    try:
        with socket.create_connection(("127.0.0.1", int(port)), timeout=1.0):
            return True
    except (OSError, ValueError, TypeError):
        return False


def _later(p: Path, pid: int) -> bool:
    """The process with the lock's pid started after the lock was written: a crash left the lock, and another program
    has the number now."""
    from meshpool_harness import proctree
    try:
        return proctree.newer_than(pid, p.stat().st_mtime)
    except OSError:
        return False


def _write(p: Path, port: int) -> None:
    fsio.atomic_write_json(p, {"pid": os.getpid(), "port": int(port)}, indent=None, fsync=False, private=True)


def claim() -> dict | None:
    """Take the lock for this process. None when it is ours; else the live server's lock ({pid, port}) that holds it.
    Looking and taking over happen under one file lock: two apps opened at once after a crash both found the old lock,
    each removed "it" (the second one the first's new lock), and both ran on the same chats."""
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    me, gone = os.getpid(), None
    for _ in range(5):
        with fsio.file_lock(p):
            cur = _read(p)
            pid = cur.get("pid")
            if cur == gone or not isinstance(pid, int) or pid == me or not _pid_alive(pid) or _later(p, pid):
                with contextlib.suppress(OSError):            # none, a crash's, or ours from before: take it. A full
                    _write(p, 0)                              # disk: the app opens all the same, to free some space
                return None
        if not cur.get("port"):                               # it is still starting: give it a moment to bind
            for _ in range(25):
                time.sleep(0.2)
                cur = _read(p) or cur
                if cur.get("port") or not _pid_alive(pid):
                    break
            if not _pid_alive(pid):
                continue
        if not cur.get("port") or _answers(cur["port"]):
            return cur
        gone = cur    # the pid lives but nothing answers on its port: a crash, and the pid now belongs to something else
    return {"pid": 0, "port": 0}


def set_port(port: int) -> None:
    try:
        _write(lock_path(), port)
    except OSError:
        pass


def release() -> None:
    p = lock_path()
    if _read(p).get("pid") == os.getpid():
        try:
            p.unlink()
        except OSError:
            pass


def already_running_text(held: dict) -> str:
    port = held.get("port")
    where = f"http://127.0.0.1:{port}" if port else "another window"
    return f"meshpool is already running at {where}. Open that, or quit it first."
