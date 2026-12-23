"""One meshpool UI server per MESHPOOL_HOME. Two of them on the same home share the same chats and write over each
other, so the second one stops and says where the first one is.

The server holds the file ui.held in the home folder for as long as it runs (fsio.hold): two that start at the same
moment cannot both have it, and after a crash it is free. ui.lock beside it says where the server is: {"pid", "port"}."""
from __future__ import annotations

import contextlib
import errno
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


_HELD: list = []                          # the open lock file of this server: the system frees it when the process ends


def _write(port: int) -> None:
    p = lock_path()
    try:
        fsio.atomic_write_json(p, {"pid": os.getpid(), "port": int(port), "held": True}, indent=None, fsync=False,
                               private=True)
    except OSError:                       # a full disk: the lock is held all the same; no old address stays behind
        with contextlib.suppress(OSError):
            p.unlink()


def claim(wait_s: float = 5.0) -> dict | None:
    """Take the lock for this process. None when it is ours; else what is known of the live server that has it ({pid,
    port}; port 0 when it still starts after wait_s). OSError: nothing can be written in the data folder."""
    if _HELD:
        return None
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    held = fsio.hold(p.with_name("ui.held"))
    cur = _read(p)
    if held is not None:
        # A server of an older version holds no lock file, and some disks only pretend to lock: one whose process runs
        # and whose port answers is there, whatever the lock says.
        pid, port = cur.get("pid"), cur.get("port")
        if not isinstance(pid, int) or pid == os.getpid() or not _pid_alive(pid) or (not _answers(port) if port else cur.get("held")):
            _HELD.append(held)
            _write(0)
            return None
        held.close()
        return cur
    end = time.monotonic() + wait_s
    while time.monotonic() < end and not (cur.get("port") and _pid_alive(cur.get("pid"))):     # it still starts
        time.sleep(0.2)
        cur = _read(p)
    return cur if cur.get("port") and _pid_alive(cur.get("pid")) else {"pid": cur.get("pid") or 0, "port": 0}


def set_port(port: int) -> None:
    _write(port)


def release() -> None:
    p = lock_path()
    if _read(p).get("pid") == os.getpid():
        with contextlib.suppress(OSError):
            p.unlink()
    while _HELD:
        _HELD.pop().close()


def already_running_text(held: dict) -> str:
    port = held.get("port")
    where = f"http://127.0.0.1:{port}" if port else "another window"
    return f"meshpool is already running at {where}. Open that, or quit it first."


def cannot_start_text(e: OSError) -> str:
    if isinstance(e, TimeoutError):
        return ("meshpool is already starting or closing. Wait a moment, then open it again. If that does not help, end meshpool "
                "in the system's list of running programs first.")
    if e.errno == errno.ENOSPC:
        return "The disk is full, so meshpool cannot start. Free some space, then open it again."
    if e.errno in (errno.ENOLCK, errno.ENOSYS, errno.EOPNOTSUPP):
        return (f"The disk with meshpool's data folder, {C.home()}, cannot lock files (some network folders cannot). Set MESHPOOL_HOME "
                "to a folder on this computer, then open it again.")
    return (f"meshpool cannot write to its data folder, {C.home()} ({e.strerror or e}). Make the folder writable, or set "
            "MESHPOOL_HOME to another folder, then open it again.")
