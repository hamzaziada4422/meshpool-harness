"""Temporary folders that are removed again.

    d = until_exit("ooxml_xsd_")         # lives as long as the process (a per-process cache); removed at exit
    d = short_lived("review_")           # for one job whose files are read soon after: removed at exit, and folders
                                         # of this kind older than a few hours are removed as new ones are made, so
                                         # a long-running app does not fill the temp folder

tempfile.mkdtemp() alone leaves every folder behind for good (slide pictures, learned looks, schema copies).
"""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
import threading
import time

TTL = 6 * 3600                                   # seconds a short-lived folder is kept in a running app

_LOCK = threading.Lock()
_MADE: list[str] = []                            # every folder made here, removed at exit
_SHORT: dict[str, float] = {}                    # short-lived folder -> made at (monotonic)


def until_exit(prefix: str = "meshpool_") -> str:
    """A new private folder (mkdtemp: 0700) removed when the process exits."""
    d = tempfile.mkdtemp(prefix=prefix)
    with _LOCK:
        _MADE.append(d)
    return d


def short_lived(prefix: str = "meshpool_", ttl: float | None = None) -> str:
    """A new private folder for one job, removed at exit; short-lived folders older than `ttl` seconds (default
    TTL) are removed now."""
    ttl = TTL if ttl is None else ttl
    now = time.monotonic()
    with _LOCK:
        old = [d for d, t in _SHORT.items() if now - t > ttl]
        for d in old:
            _SHORT.pop(d, None)
    for d in old:
        shutil.rmtree(d, ignore_errors=True)
    d = until_exit(prefix)
    with _LOCK:
        _SHORT[d] = now
    return d


def _cleanup() -> None:
    with _LOCK:
        ds = list(_MADE)
        _MADE.clear()
        _SHORT.clear()
    for d in ds:
        if os.path.isdir(d):
            shutil.rmtree(d, ignore_errors=True)


atexit.register(_cleanup)
