"""Programs left running by a meshpool that was killed (a crash, Force quit, the computer out of memory) are ended at
the next start.

A command of the agent or of the Terminal panel (a dev server, a watcher, a long script), an outside agent and a
connected tool server run in their own process groups, so closing meshpool ends them but a kill does not: the dev
server kept running unseen, held its port, and the next one the agent started failed with "address already in use".

Each meshpool process keeps the list of its running commands in <home>/procs/<name>.json, and holds the lock file
beside it while it lives (fsio.hold). reap() reads only lists whose lock is free, so never those of a meshpool that
runs, and ends only a program that proctree.identity says is the very one noted. In doubt it ends nothing. On Windows
the app's Job Object already ends everything with the app (winjob.py), so nothing is written there."""
from __future__ import annotations

import os
import signal
import threading
import uuid
from pathlib import Path

from meshpool_harness import fsio, proctree

_LOCK = threading.Lock()
_MINE: dict = {}                       # {"pid": this process, "run": {pid: identity}, "path": its list, "held": the lock}


def _folder() -> Path:
    from meshpool_harness import config as C
    return C.home() / "procs"


def _save() -> None:
    """Under _LOCK. Never raises: a full disk must not stop a command."""
    try:
        if not _MINE["run"]:
            f, held = _MINE.pop("path", None), _MINE.pop("held", None)
            if f is not None:
                f.unlink(missing_ok=True)
                f.with_suffix(".lock").unlink(missing_ok=True)
                held.close()
            return
        if "path" not in _MINE:
            f = _folder() / f"{uuid.uuid4().hex[:12]}.json"
            f.parent.mkdir(parents=True, exist_ok=True)
            held = fsio.hold(f.with_suffix(".lock"))         # no lock, no list: it could not be told from a dead one's
            if held is None:
                return
            _MINE.update(path=f, held=held)
        fsio.atomic_write_json(_MINE["path"], _MINE["run"], indent=None, fsync=False, private=True)
    except OSError:
        pass


def note(*pids) -> None:
    """Programs of this process that a kill would leave running: the leader of a process group, or one of its group."""
    if os.name == "nt":
        return
    new = {str(p): i for p in pids if isinstance(p, int) and not isinstance(p, bool) and (i := proctree.identity(p))}
    if not new:
        return                                      # it ended already
    with _LOCK:
        if _MINE.get("pid") != os.getpid():         # first command, or a fork
            _MINE.clear()
            _MINE.update(pid=os.getpid(), run={})
        _MINE["run"].update(new)
        _save()


def done(*pids) -> None:
    """They ended, or were stopped."""
    with _LOCK:
        if _MINE.get("pid") == os.getpid() and [p for p in pids if _MINE["run"].pop(str(p), None)]:
            _save()


class Running(set):
    """The commands (Popen) this process has running: the set tools.py ends at exit, noted on disk for reap()."""

    def add(self, p) -> None:
        super().add(p)
        note(getattr(p, "pid", 0))

    def discard(self, p) -> None:
        super().discard(p)
        done(getattr(p, "pid", 0))


def _end(run: dict) -> int:
    n = 0
    for pid, who in run.items() if isinstance(run, dict) else ():
        try:
            pid = int(pid)
            if not who or proctree.identity(pid) != who:
                continue
            if os.getpgid(pid) == pid:
                proctree.kill_group(pid)
            else:                                  # one that its shell had started and left ("server &")
                os.kill(pid, signal.SIGKILL)
            n += 1
        except (OSError, ValueError, TypeError):
            continue
    return n


def reap() -> int:
    """End the commands that meshpool processes which are gone left running. Returns how many. Never raises."""
    n = 0
    try:
        lists = list(_folder().glob("*.json"))
    except OSError:
        return 0
    for f in lists:
        lock = f.with_suffix(".lock")
        try:
            held = fsio.hold(lock) if lock.exists() else None
        except OSError:
            held = None
        if held is None:                           # its meshpool runs, or that cannot be known
            continue
        try:
            n += _end(fsio.read_json(f, {}))
        except fsio.CorruptFile:
            pass
        for x in (f, lock):
            try:
                x.unlink(missing_ok=True)
            except OSError:
                pass
        held.close()
    if n:
        try:
            from meshpool_harness import incidents as IN
            IN.record("process", "left-running", "start", msg=f"{n} left running by an earlier meshpool",
                      recovered=True, action="ended")
        except Exception:  # noqa: BLE001, S110 - a log line only
            pass
    return n
