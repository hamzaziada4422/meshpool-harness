"""Reads of public data sources, cached: the same Treasury feed, Damodaran page, Yahoo quote or SEC file asked for
several times in one build (or by the next build) is read once.

    text = netcache.fetch(url, lambda timeout: _download(url, timeout), ttl=6 * 3600, disk=True,
                          label="the US Treasury yield feed")

- In this process a copy is kept for `ttl` seconds; callers asking for the same page at the same time wait for the one
  read in flight instead of starting their own.
- disk=True (only for sources that change at most daily: Treasury, Damodaran, SEC files) also keeps the page on disk
  for the rest of the day, so a restarted app or the next build does not read it again; and when a later read fails or
  the build's fetch time is spent, the last copy saved on disk (up to STALE_DAYS old) stands in, and the job's notes
  say which source was a saved copy and from which day. Never a copy older than that, never an invented page.
- Every read's timeout is cut to what is left of the build's fetch deadline (budget.fetch_timeout): one slow source no
  longer stalls the build for 30 s x 3 tries.
- While the internet is switched off nothing is read and nothing saved is passed off as live: the offline guard raises.

MH_NETCACHE=0 turns the cache off; MH_NETCACHE_DIR moves the disk copies (tests).
"""
from __future__ import annotations

import datetime as dt
import hashlib
import os
import threading
import time
from pathlib import Path

STALE_DAYS = 7
MEM_MAX_CHARS = 2_000_000       # a bigger page (an SEC company-facts file) is kept on disk only
_MEM: dict = {}                    # url -> (monotonic time, text)
_LOCKS: dict = {}
_GUARD = threading.Lock()


def enabled() -> bool:
    return os.environ.get("MH_NETCACHE", "1") != "0"


def _dir() -> Path | None:
    d = os.environ.get("MH_NETCACHE_DIR")
    if d:
        return Path(d)
    try:
        from meshpool_harness import config as C
        return C.home() / "cache" / "net"
    except Exception:  # noqa: BLE001 - no data folder: memory only
        return None


def _file(url: str) -> Path | None:
    d = _dir()
    return None if d is None else d / (hashlib.sha256(url.encode("utf-8")).hexdigest()[:32] + ".txt")


def _disk_read(url: str, fresh_only: bool) -> tuple[str, str] | None:
    """(text, the day it was saved) from disk: today's copy when fresh_only, else one up to STALE_DAYS old."""
    f = _file(url)
    if f is None:
        return None
    try:
        st = f.stat()
        day = dt.date.fromtimestamp(st.st_mtime)
        age = (dt.date.today() - day).days
        if (fresh_only and age != 0) or age > STALE_DAYS:
            return None
        return f.read_text(encoding="utf-8"), day.isoformat()
    except (OSError, ValueError):
        return None


def _disk_write(url: str, text: str) -> None:
    f = _file(url)
    if f is None:
        return
    try:
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_name(f"{f.name}.{os.getpid()}.{threading.get_ident()}.part")
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, f)
    except OSError as e:
        from meshpool_harness.core.swallowed import swallowed
        swallowed(e, "valuation.netcache.disk_write")


def _lock(url: str) -> threading.Lock:
    with _GUARD:
        return _LOCKS.setdefault(url, threading.Lock())


def clear() -> None:
    """Forget the in-process copies (tests)."""
    with _GUARD:
        _MEM.clear()


def fetch(url: str, getter, ttl: float = 3600.0, disk: bool = False, label: str = "", timeout: float = 30.0) -> str:
    """The page's text: from this process's copy, today's disk copy, or a read with getter(timeout). A failed read
    falls back to the last disk copy (disk=True), noted in the job; otherwise the error is raised."""
    from engines.valuation import budget
    from meshpool_harness import offline as _OFF
    _OFF.require()                                       # internet off: nothing read, nothing saved passed off as live
    if not enabled():
        return getter(budget.fetch_timeout(timeout))
    now = time.monotonic()
    hit = _MEM.get(url)
    if hit and now - hit[0] < ttl:
        return hit[1]
    with _lock(url):                                     # one read in flight per page; the others wait for it
        hit = _MEM.get(url)
        if hit and time.monotonic() - hit[0] < ttl:
            return hit[1]
        if disk:
            got = _disk_read(url, fresh_only=True)
            if got is not None:
                if len(got[0]) <= MEM_MAX_CHARS:
                    _MEM[url] = (time.monotonic(), got[0])
                return got[0]
        try:
            text = getter(budget.fetch_timeout(timeout))
        except Exception as e:
            if type(e).__name__ == "NoInternet":
                raise
            old = _disk_read(url, fresh_only=False) if disk else None
            if old is None:
                raise
            why = "the build's time for reading sources was used up" if isinstance(e, budget.Spent) else \
                f"it did not answer ({type(e).__name__})"
            budget.note(f"{label or url} could not be read now ({why}); the copy saved on {old[1]} was used.")
            _MEM[url] = (time.monotonic() - max(0.0, ttl - 300), old[0])     # retried after five minutes
            return old[0]
        if len(text) <= MEM_MAX_CHARS:
            _MEM[url] = (time.monotonic(), text)
        if disk:
            _disk_write(url, text)
        return text
