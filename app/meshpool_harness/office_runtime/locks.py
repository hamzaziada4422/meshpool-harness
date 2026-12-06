"""Exclusive file locks across processes (POSIX flock, Windows msvcrt). The OS drops a lock when its holder dies, so a
lock file left behind by a crash never blocks anyone: only a live holder does."""
from __future__ import annotations

import contextlib
import os
import time
from pathlib import Path


class Lock:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.fh = None

    def acquire(self, blocking: bool = True, timeout: float | None = None) -> bool:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(self.path, "a+b")
        end = None if timeout is None else time.monotonic() + timeout
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                self.fh = fh
                return True
            except OSError:
                if not blocking or (end is not None and time.monotonic() >= end):
                    fh.close()
                    return False
                time.sleep(0.05)

    def release(self) -> None:
        fh, self.fh = self.fh, None
        if fh is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        except OSError:
            pass
        fh.close()


@contextlib.contextmanager
def held(path: Path, timeout: float | None = None):
    lk = Lock(path)
    if not lk.acquire(True, timeout):
        raise TimeoutError(f"lock {path} is held")
    try:
        yield
    finally:
        lk.release()
