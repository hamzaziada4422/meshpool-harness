"""Programs left running by a meshpool that was killed (a crash, Force quit, the computer out of memory) are ended at
the next start.

A command of the agent or of the Terminal panel (a dev server, a watcher, a long script), an outside agent and a
connected tool server run in their own process groups, so closing meshpool ends them but a kill does not: the dev server kept running unseen, held its port, and the next one the
agent started failed with "address already in use".

Each meshpool process keeps the list of its running commands in <home>/procs/<pid>.json, written when one starts or
ends and gone when none runs. reap() reads the lists of processes that are gone and ends what is still there. A process
is known by its pid and its start time, so a program that later got the same number is never touched. On Windows the
app's Job Object already ends everything with the app (winjob.py), so nothing is written there."""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

from meshpool_harness import proctree

_LOCK = threading.Lock()
_MINE: dict = {}                       # {"pid": this process, "path": its list, "run": {pid: start time}}


def _folder() -> Path:
    from meshpool_harness import config as C
    return C.home() / "procs"


def _save() -> None:
    """Under _LOCK. Never raises: a full disk must not stop a command."""
    f, run = _MINE["path"], _MINE["run"]
    try:
        if not run:
            f.unlink(missing_ok=True)
            return
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps({"pid": os.getpid(), "started": _MINE["started"], "run": run}), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:
        pass


def note(pid: int) -> None:
    """A command of this process started as the leader of its own process group."""
    if os.name == "nt" or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return
    t = proctree.started(pid)
    if not t:
        return                                      # it ended already
    with _LOCK:
        if _MINE.get("pid") != os.getpid():         # first command, or a fork
            _MINE.clear()
            _MINE.update(pid=os.getpid(), started=proctree.started(os.getpid()), run={},
                         path=_folder() / f"{os.getpid()}.json")
        _MINE["run"][str(pid)] = t
        _save()


def done(pid) -> None:
    """The command ended, or was stopped."""
    with _LOCK:
        if _MINE.get("pid") == os.getpid() and _MINE["run"].pop(str(pid), None) is not None:
            _save()


class Running(set):
    """The commands (Popen) this process has running: the set tools.py ends at exit, noted on disk for reap()."""

    def add(self, p) -> None:
        super().add(p)
        note(getattr(p, "pid", 0))

    def discard(self, p) -> None:
        super().discard(p)
        done(getattr(p, "pid", 0))


def reap() -> int:
    """End the commands that meshpool processes which are gone left running. Returns how many. Never raises."""
    n = 0
    try:
        lists = list(_folder().glob("*.json"))
    except OSError:
        return 0
    for f in lists:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
            owner, run = d.get("pid"), dict(d.get("run") or {})
            if proctree.same_process(owner, d.get("started")):
                continue
        except (OSError, ValueError, TypeError, AttributeError):
            owner, run = None, {}
        for pid, t in run.items():
            try:
                if proctree.same_process(int(pid), t) and os.getpgid(int(pid)) == int(pid):
                    proctree.kill_group(int(pid))
                    n += 1
            except (OSError, ValueError, TypeError):
                continue
        try:
            f.unlink(missing_ok=True)
        except OSError:
            pass
    if n:
        try:
            from meshpool_harness import incidents as IN
            IN.record("process", "left-running", "start", msg=f"{n} left running by an earlier meshpool",
                      recovered=True, action="ended")
        except Exception:  # noqa: BLE001, S110 - a log line only
            pass
    return n
