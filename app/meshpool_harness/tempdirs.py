"""Temporary folders that are removed again.

    d = until_exit("ooxml_xsd_")         # lives as long as the process (a per-process cache); removed at exit
    d = short_lived("review_")           # for one job whose files are read soon after: removed at exit, and folders
                                         # of this kind older than a few hours are removed as new ones are made, so
                                         # a long-running app does not fill the temp folder

tempfile.mkdtemp() alone leaves every folder behind for good (slide pictures, learned looks, schema copies).

Each folder is also written to a ledger in meshpool's data folder (0.0.43), so the ones a process could not remove
(it crashed, or was killed) are found and removed later by storage_keeper.clean_stale_tempdirs.
"""
from __future__ import annotations

import atexit
import json
import os
import shutil
import tempfile
import threading
import time

TTL = 6 * 3600                                   # seconds a short-lived folder is kept in a running app

_LOCK = threading.Lock()
_MADE: list[str] = []                            # every folder made here, removed at exit
_SHORT: dict[str, float] = {}                    # short-lived folder -> made at (monotonic)


def ledger_path():
    from meshpool_harness import config as C
    return C.home() / "tmp-ledger.jsonl"


def _note(d: str, short: bool) -> None:
    """One ledger line for a folder made here. Best effort: a data folder that cannot be written changes nothing."""
    if os.environ.get("MH_TEMP_LEDGER", "1") == "0":
        return
    try:
        p = ledger_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        with _LOCK, open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps({"d": d, "pid": os.getpid(), "t": time.time(), "short": short}) + "\n")
    except Exception:  # noqa: BLE001, S110 - the ledger only helps a later cleanup
        pass


def ledger() -> list[dict]:
    """The ledger's records (later lines for the same folder win)."""
    out: dict[str, dict] = {}
    try:
        with open(ledger_path(), encoding="utf-8") as f:
            for line in f:
                try:
                    rec = json.loads(line)
                except ValueError:
                    continue
                if isinstance(rec, dict) and rec.get("d"):
                    out[str(rec["d"])] = rec
    except OSError:
        return []
    return list(out.values())


def ledger_rewrite(keep: list[dict]) -> None:
    """Keep only these records (folders still in use)."""
    try:
        p = ledger_path()
        tmp = p.with_name(p.name + ".new")
        with _LOCK:
            with open(tmp, "w", encoding="utf-8") as f:
                for rec in keep:
                    f.write(json.dumps(rec) + "\n")
            os.replace(tmp, p)
    except OSError:
        pass


def until_exit(prefix: str = "meshpool_", _short: bool = False) -> str:
    """A new private folder (mkdtemp: 0700) removed when the process exits."""
    d = tempfile.mkdtemp(prefix=prefix)
    with _LOCK:
        _MADE.append(d)
    _note(d, _short)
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
    d = until_exit(prefix, _short=True)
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
