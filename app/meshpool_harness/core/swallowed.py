"""What becomes of an error the app deliberately carries on after.

Many steps (styling a chart, saving a copy, running a check) must never stop the work when they fail, so they catch the
error and go on. swallowed(exc, where) keeps that it happened, in two ways. It never shows anything to the user and never
raises.

- Always: a short record in memory of the last 50 kinds, for "Copy diagnostics" (diagnostics.py): where, which error, the
  line of ours it came from, how often and when. NEVER what the error said, its arguments, a path outside the package or
  the key: those hold people's names, files and keys. In a build's own process the same fields go to its trace.jsonl.
- With MH_DEBUG=1: one line on stderr, which is the app log, with the message, run through the app's secret remover."""
from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from collections import OrderedDict

_MAX = 300
KINDS = 50                                       # a new kind takes the place of the one that was quiet the longest
_JOB_LINES = 200                                 # at most, in one build's trace
_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # holds meshpool_harness, engines
_NAME = re.compile(r"([A-Za-z_]\w*(?:\.[\w<>]+)+)(?:[ \[].*)?|[A-Za-z_]\w*", re.S | re.A)     # "a.b.c", "a.b.c[detail]", "a"
_OURS = re.compile(r"(?:meshpool_harness|engines)/[A-Za-z0-9_/-]+\.py")

_LOCK = threading.RLock()                        # re-entrant: a finaliser may call swallowed() while this thread holds it
_KINDS: OrderedDict = OrderedDict()              # (where, error, errno, file, line) -> [count, first, last, count to tell at]
_FILES: dict = {}                                # a code object's file name -> its place in the package, or ""
_GOOD: set = set()                               # names already looked at that may stay as they are
_told = 0


def _after_fork() -> None:
    global _LOCK
    _LOCK = threading.RLock()                    # another thread of the parent may have held it


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def enabled() -> bool:
    return os.environ.get("MH_DEBUG") == "1"


def _place(name: str) -> str:
    """'meshpool_harness/core/tools.py' for a file of ours, "" for any other: a person's folder may be called engines."""
    got = _FILES.get(name)
    if got is None:
        got = ""
        if os.path.normcase(name).startswith(os.path.normcase(_ROOT + os.sep)):
            rel = name[len(_ROOT) + 1:].replace(os.sep, "/")
            got = rel if _OURS.fullmatch(rel) else ""
        if len(_FILES) > 2000:                   # code made on the fly has a new name each time
            _FILES.clear()
        _FILES[name] = got
    return got


def _name(text, key: str) -> str:
    """text when it is a name from the program, else "": an f-string or a made-up class could bring anything in."""
    if not isinstance(text, str) or (len(key) >= 8 and key in text):
        return ""
    if text in _GOOD:
        return text
    m = _NAME.fullmatch(text) if len(text) < 500 else None
    got = "" if m is None else (m.group(1) or text)[:80]
    if got == text and len(_GOOD) < 2000:
        _GOOD.add(text)
    return got


def _keep(exc, where, key: str) -> None:
    file, line, tb = "", 0, getattr(exc, "__traceback__", None)
    while tb is not None:                        # the innermost line of ours; the frames themselves are not kept
        got = _place(tb.tb_frame.f_code.co_filename)
        if got:
            file, line = got, tb.tb_lineno
        tb = tb.tb_next
    no = exc.errno if isinstance(exc, OSError) else None      # OSError takes any two things: a text or a long number is not one
    if type(no) is not int or not 0 < no < 100_000:
        no = None
    kind = (_name(where, key), _name(type(exc).__name__, key), no, file, line)
    now = time.time()
    with _LOCK:
        row = _KINDS.get(kind)
        if row is None:
            row = _KINDS[kind] = [0, now, now, 1]
            while len(_KINDS) > KINDS:
                _KINDS.popitem(last=False)
        else:
            _KINDS.move_to_end(kind)
        row[0] += 1
        row[2] = now
        heart = sys.modules.get("meshpool_harness.heartbeat")
        job = heart._ST["out"] if heart is not None else None
        if job is None or row[0] < row[3]:
            return
        row[3] = row[0] * 10                     # the 1st, 10th, 100th time: a loop must not fill the disk
        rec = _row(kind, row)
    _tell_job(job, heart.TRACE, rec)


def _row(kind: tuple, row: list) -> dict:
    return {**dict(zip(("where", "error", "errno", "file", "line"), kind)), "count": row[0], "first": row[1], "last": row[2]}


def _tell_job(out, name: str, rec: dict) -> None:
    """The app cannot see into a build's process, so its record goes where its other steps are. Not through
    heartbeat.trace: its lock is not re-entrant, and a finaliser that came here while the pulse held it would stop the pulse."""
    global _told
    if _told >= _JOB_LINES:
        return
    _told += 1
    with open(os.path.join(out, name), "a", encoding="utf-8") as f:
        f.write(json.dumps({"ts": round(time.time(), 3), "kind": "swallowed", **rec}) + "\n")


def recent() -> list[dict]:
    """The kinds of error this process carried on after, the newest first: where, error (its class), errno, file and line
    (ours, else "" and 0), count, first and last (seconds since 1970). A copy."""
    with _LOCK:
        return [_row(k, r) for k, r in reversed(_KINDS.items())]


def swallowed(exc: BaseException, where: str = "", *, key: str = "") -> None:
    """Record that `exc` was caught and ignored at `where` (a short name such as "forge.render.chart_style")."""
    try:
        _keep(exc, where, key)
    except Exception:  # noqa: BLE001, S110 - the record must never be the thing that fails
        pass
    try:
        if not enabled():
            return
        from meshpool_harness.redact import redact
        msg = f"{type(exc).__name__}: {exc}"
        if len(key) >= 8:
            msg = msg.replace(key, "***")
        msg = redact(msg)
        msg = " ".join(msg.split())[:_MAX]
        sys.stderr.write(f"[swallowed] {where}: {msg}\n")
        sys.stderr.flush()
    except Exception:  # noqa: BLE001 - the log line must never be the thing that fails
        return
