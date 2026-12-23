"""Files of a cloud folder (iCloud Drive, OneDrive, Dropbox) that are listed here and stored somewhere else.

Reading one downloads it. That can take minutes, or never end without internet, and it can fail with "Resource deadlock
avoided". ``fetch(path)`` is called before a file is read by one of the shared readers (one conversion, a few document
reads at a time): it waits outside them, for a limited time, and says in plain words what to do. Everything that looks
through many files (search, Undo's scan) leaves such files alone instead: fsnames.online_only."""
from __future__ import annotations

import errno
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

from meshpool_harness import fsnames

WAIT_S = 60.0                        # how long a read waits for the download
_BUSY: dict[str, dict] = {}          # path -> the download under way: asking again joins it
_LOCK = threading.Lock()
_CODES = {errno.EDEADLK, errno.ETIMEDOUT}
_TEXT = ("{what} is in a cloud folder and is not fully on this computer yet. Connect to the internet, open its folder "
         "in {app}, {do}, wait for it to finish, then try again.")


class NotHere(OSError):
    """The file is in the cloud and did not arrive; the message is the plain sentence."""


def sentence(name) -> str:
    mac = sys.platform == "darwin"
    return _TEXT.format(what=Path(str(name)).name or "The file", app="Finder" if mac else "File Explorer" if os.name == "nt"
                        else "the file manager", do="right-click it and choose Download Now" if mac
                        else "right-click it and choose \u201cAlways keep on this device\u201d")


def failed(e: BaseException, reading: bool = False) -> bool:
    """The error a read gives when a cloud file's contents could not be brought here. A timeout counts when it names a
    file or the caller was `reading` one: a server that does not answer gives the same code."""
    return isinstance(e, NotHere) or (isinstance(e, OSError) and getattr(e, "winerror", None) is None and (
        e.errno == errno.EDEADLK or (e.errno in _CODES and (reading or bool(e.filename)))))


def _placeholder(p: Path) -> Path | None:
    q = p.with_name(f".{p.name}.icloud")
    return q if os.path.lexists(q) else None


def missing(path) -> bool:
    """Not in the folder, but iCloud has it (macOS before 14 lists it as .name.icloud)."""
    p = Path(path)
    return not os.path.lexists(p) and _placeholder(p) is not None


def _read(p: Path, job: dict) -> None:
    try:
        for i in range(4):
            try:
                if _placeholder(p) and not p.exists():
                    subprocess.run(["/usr/bin/brctl", "download", str(p)], capture_output=True, timeout=20,
                                   stdin=subprocess.DEVNULL)            # the one way to ask for a placeholder's file
                    while not p.exists():
                        time.sleep(0.5)
                with open(p, "rb") as f:
                    while f.read(1 << 20):
                        pass
                return
            except OSError as e:
                if e.errno not in _CODES or i == 3:
                    raise
                time.sleep(0.3 * (i + 1))                               # busy being downloaded: ask again
    except Exception as e:  # noqa: BLE001 - told to whoever waits
        job["error"] = e
    finally:
        with _LOCK:
            _BUSY.pop(str(p), None)
        job["done"].set()


def fetch(path, wait_s: float | None = None, stop=None) -> None:
    """Bring a file that is only in the cloud onto this computer. Nothing to do (one stat) for any other file, a
    missing one included. Raises NotHere when it did not arrive in time, or when `stop` says so."""
    p = Path(path)
    try:
        if not fsnames.online_only(os.stat(p)):
            return
    except OSError:
        if not missing(p):
            return
    with _LOCK:
        job = _BUSY.get(str(p))
        if job is None:
            job = _BUSY[str(p)] = {"done": threading.Event(), "error": None}
            threading.Thread(target=_read, args=(p, job), name="cloud-file", daemon=True).start()
    end = time.monotonic() + (WAIT_S if wait_s is None else wait_s)
    while not job["done"].wait(0.2):
        if time.monotonic() > end or (stop and stop()):
            raise NotHere(sentence(p))
    if job["error"] is not None:
        if isinstance(job["error"], PermissionError):
            raise job["error"]
        raise NotHere(sentence(p)) from job["error"]
