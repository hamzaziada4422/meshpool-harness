"""Whose file is it: the steps of one turn, and which of the folder's Office files they wrote.

Several chats can work in one folder, and the person saves their own files there. A file that changed while a turn ran
is not therefore the turn's: chat B answered "The capital of Peru is Lima" while chat A made plan.xlsx, and B's answer
ended with the fault in A's workbook, which B's model had been told to repair (1 Jan 2027). A file is the turn's when

- one of its steps that could write named it, and it changed after that step began, or a file tool booked it; or
- a tool said that it saved it there, or an engine job of this chat delivered it in this turn; or
- it was written while a step that could write ran (python build.py names no file), and no step of another chat in the
  same folder ran at that moment.

Otherwise nobody knows, and the turn says nothing of it. Of an outside agent not every step is seen, so its whole turn
counts as one step for the others. Outside a turn (a check called by itself) every changed file counts, as before."""
from __future__ import annotations

import contextvars
import functools
import json
import re
import threading
import time
import unicodedata
from pathlib import Path

from meshpool_harness.core.swallowed import swallowed

NOW: contextvars.ContextVar = contextvars.ContextVar("turn_steps", default=None)


def _strings(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _strings(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _strings(v)


def _plain(s: str) -> str:
    return unicodedata.normalize("NFC", s).casefold()


class Steps:
    """The steps of one turn. key: the chat (its sub-agents share the object). slack: how much later than the step itself
    its start and end are heard of, in seconds. whole: not every step of this agent is seen. files: what its file tools wrote."""

    def __init__(self, root, key: str = "", slack: float = 0.1, whole: bool = False, scope: str = "", files=lambda: ()):
        self.root, self.key, self.slack, self.scope = Path(root).resolve(), str(key or ""), slack, scope
        self.files, self.start, self.spans, self.mine, self._lk = files, time.time(), {}, set(), threading.RLock()
        self._whole = {"win": self._open()} if whole else None

    # ---- what ran
    def begin(self, sid, *said) -> None:
        """A step that could write starts. said: its arguments."""
        with self._lk:
            if sid in self.spans:                    # some engines number their calls anew
                self.end(sid)
                self.spans[("before", len(self.spans))] = self.spans.pop(sid)
            self.spans[sid] = {"start": time.time(), "end": None, "said": "", "ended": None, "win": None if self._whole else self._open()}
        self.names(sid, *said)

    def asked(self, sid, yes: bool) -> None:
        """The person was asked about a step, or about all that are waiting, and answered only now."""
        for k in [sid] if sid in self.spans else [k for k, s in list(self.spans.items()) if s["end"] is None]:
            self.agreed(k) if yes else self.drop(k)

    def names(self, sid, *said) -> None:
        s = self.spans.get(sid)
        if s is not None:
            s["said"] += "\n" + _plain("\n".join(_strings(said)))

    def agreed(self, sid) -> None:
        """The person was asked and said yes only now: what was saved while the question stood is not the step's."""
        s = self.spans.get(sid)
        if s is not None:
            s["start"] = time.time()

    def drop(self, sid) -> None:
        """It was not run."""
        s = self.spans.pop(sid, None)
        if s is not None:
            self._over(s, close=True)

    def end(self, sid) -> None:
        s = self.spans.get(sid)
        if s is not None and s["end"] is None:
            s["end"] = time.time()
            self._over(s, close=True)

    def goes_on(self, sid, ended) -> None:
        """It runs on in the background. ended(): when it ended, or None while it runs."""
        s = self.spans.get(sid)
        if s is not None:
            s["ended"] = ended

    def wrote(self, path) -> None:
        with self._lk:
            self.mine.add(str((self.root / path).resolve()))

    def saved(self, out) -> None:
        """An office tool's answer that says where it saved its file."""
        from meshpool_harness.agent.core import _job_file
        made = _job_file(out, self.root)
        if made:
            self.wrote(made)

    def close(self) -> None:
        """The turn is over. What still runs is not waited for."""
        for s in [*self.spans.values(), *([self._whole] if self._whole else [])]:
            self._over(s, close=True)

    # ---- other chats
    def _open(self):
        """This chat is at work in the folder from now on, for the other chats and programs to see."""
        if not self.key:
            return None
        import hashlib
        from meshpool_harness import checkpoints as CP
        from meshpool_harness import config as C
        try:
            name = hashlib.sha1(str(self.root).encode("utf-8", "replace")).hexdigest()[:16]
            return CP._win_open("steps:" + str(self.root), self.key, C.runs_dir() / "steps" / name)
        except Exception as e:  # noqa: BLE001 - the step runs all the same
            swallowed(e, "turn_steps.open")
            return None

    def _over(self, s: dict, close: bool = False) -> bool:
        """Whether another chat's step ran during this one. The other programs' are known when the window is closed."""
        from meshpool_harness import checkpoints as CP
        with self._lk:
            w = s.get("win")
            if w is not None:
                s["over"] = CP._win_close(w) or s.get("over", False)
                s["win"] = None if close else self._open()
            return bool(s.get("over"))

    # ---- whose it is
    def owns(self, path) -> bool:
        try:
            p = (self.root / path).resolve()
            if str(p) in self.mine or any((self.root / f).resolve() == p for f in self.files() or ()):
                return True
            st = p.stat()
        except OSError:
            return False
        with self._lk:
            if not (self._named(p.name, max(st.st_mtime, st.st_ctime)) or self._ran(st.st_mtime) or self._delivered(p)):
                return False
            self.mine.add(str(p))                # for good: the app itself writes its results into it later
            return True

    def _named(self, name: str, changed: float) -> bool:
        pat = re.compile(r"(?<![\w-])" + re.escape(_plain(name)))
        return any(changed >= s["start"] - self.slack and (pat.search(s["said"].replace("\\", "")) or pat.search(s["said"].replace("\\", "/")))
                   for s in self.spans.values())

    def _ran(self, t: float) -> bool:
        for s in self.spans.values():
            end = s["ended"]() if s["ended"] else s["end"]
            if end is not None and s["start"] - self.slack <= t <= end + self.slack and not self._over(self._whole or s):
                return True                      # one that still runs, such as a server, proves nothing
        return False

    def _delivered(self, p: Path) -> bool:
        if not self.scope:
            return False
        from meshpool_harness.agent.office_jobs import scratch_root
        for d in scratch_root(self.scope).glob("*/delivered.json"):
            try:
                if d.stat().st_mtime >= self.start - 1 and any(
                        Path(f).resolve() == p for f in json.loads(d.read_text(encoding="utf-8")).get("files") or []):
                    return True
            except (OSError, ValueError, TypeError, AttributeError):
                continue
        return False


def outside(send):
    """For the send() of an agent that meshpool only watches: its turn is booked (self._book) and ends with send()."""
    @functools.wraps(send)
    def turn(self, *a, **kw):
        b = self._book = begin(self, key=str(getattr(self, "dir", "") or ""), slack=1.0, whole=True, scope=str(getattr(self, "id", "") or ""))
        here = NOW.set(b)
        try:
            return send(self, *a, **kw)
        finally:
            NOW.reset(here)
            b.close()
    return turn


def begin(agent, **kw) -> Steps:
    """The agent's turn starts. The books of its last turns are kept for what the app does after it (by())."""
    b = Steps(agent.root, **kw)
    agent._books = [*(getattr(agent, "_books", None) or [])[-7:], b]
    return b


def mine(root, files) -> list:
    """Those of the files (paths, or relative to root) that the turn running here wrote."""
    b = NOW.get()
    if b is None or Path(root).resolve() != b.root:
        return list(files)
    return [f for f in files if b.owns(f)]


def by(agent, path, since: float = 0) -> bool:
    """Whether a turn of the agent since then wrote the file; yes when no such turn was seen."""
    books = [b for b in getattr(agent, "_books", None) or [] if b.start >= since - 1]
    return not books or any(b.owns(path) for b in books)


def app_wrote(agent, paths) -> None:
    """The app itself writes these for the agent's last turn."""
    for b in (getattr(agent, "_books", None) or [])[-1:]:
        for p in paths or []:
            b.wrote(p)
