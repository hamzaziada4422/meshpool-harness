"""One budget per DCF job: awake seconds and model calls, shared by the partner rounds, the reviewer rounds and the
research a build does, plus one fetch deadline per build. When it is spent the work stops cleanly and the reply says
why it stopped and what is still open, instead of a loop that runs until a client times out.

    with budget.job(company="Acme") as J:          # one per dcf_from_scanned call
        res = partner.run(build, J.client(live_client), ...)
    J.stopped                                      # "" or why the work stopped early, in plain words
    J.notes                                        # what failed or fell back on the way, in plain words

    budget.current()                               # the job this thread works for, or None
    budget.note("The Treasury feed was slow: the copy saved on 2026-12-01 was used.")
    budget.memo(("segments", path), lambda: ...)   # per-company work done once per job, reused by later rounds
    budget.fetch_timeout(30)                       # a fetch's timeout inside the build's fetch deadline
    budget.parallel([f1, f2], seconds)             # collectors at once; what is not back by then is left out

Awake seconds: time.monotonic(), which does not count a computer asleep on Linux and macOS, so a laptop closed mid-job
does not spend the budget. Settings: MH_DCF_BUDGET_S (420), MH_DCF_MODEL_CALLS (40), MH_DCF_FETCH_S (90 per build).
A context variable carries the job, so builds in other threads (other chats) keep their own.
"""
from __future__ import annotations

import contextlib
import contextvars
import os
import threading
import time

DEFAULT_S = float("inf")   # 0.0.33: no wall clock (was 420 s); the model-call count is the cap
DEFAULT_CALLS = 80         # 0.0.33: was 40
DEFAULT_FETCH_S = 300.0    # 0.0.33: was 90; each fetch still has its own 30 s timeout
RESERVE_S = 45.0           # a full build (workbook, gate, rubric) takes about this: no new round starts with less left

_JOB: contextvars.ContextVar = contextvars.ContextVar("dcf_budget_job", default=None)


class Spent(RuntimeError):
    """The job's time or model calls are used up: callers stop the step and go on with what they have."""


def _env_f(name: str, default: float) -> float:
    try:
        v = float(os.environ.get(name, "") or default)
        return v if v > 0 else default
    except ValueError:
        return default


class Job:
    def __init__(self, seconds: float | None = None, calls: int | None = None, fetch_s: float | None = None,
                 company: str = ""):
        self.seconds = float(seconds if seconds is not None else _env_f("MH_DCF_BUDGET_S", DEFAULT_S))
        self.calls_max = int(calls if calls is not None else _env_f("MH_DCF_MODEL_CALLS", DEFAULT_CALLS))
        self.fetch_s = float(fetch_s if fetch_s is not None else _env_f("MH_DCF_FETCH_S", DEFAULT_FETCH_S))
        self.company = company
        self.t0 = time.monotonic()
        self.calls = 0
        self.builds = 0
        self.stopped = ""                       # why the job stopped early, said in the reply
        self.notes: list[str] = []              # failures and fallbacks on the way, said in the reply
        self.cache: dict = {}
        self.fetch_ends = self.t0 + self.fetch_s
        self._lock = threading.Lock()

    # ---- time
    def elapsed(self) -> float:
        return time.monotonic() - self.t0

    def left(self) -> float:
        return self.seconds - self.elapsed()

    def time_spent(self) -> bool:
        return self.left() <= 0

    def room_for_build(self) -> bool:
        """Time for one more full build: the partner does not start a round it cannot finish."""
        return self.left() > RESERVE_S

    # ---- model calls
    def calls_left(self) -> int:
        return self.calls_max - self.calls

    def charge(self, task: str = "") -> None:
        with self._lock:
            if self.time_spent():
                self._stop(f"the job's time ({self.seconds:.0f} s) was used up")
                raise Spent(self.stopped)
            if self.calls >= self.calls_max:
                self._stop(f"the job's {self.calls_max} model calls were used up")
                raise Spent(self.stopped)
            self.calls += 1

    def spent(self) -> str:
        """Why no more model work should start ("" while there is budget left)."""
        if self.time_spent():
            self._stop(f"the job's time ({self.seconds:.0f} s) was used up")
        elif self.calls >= self.calls_max:
            self._stop(f"the job's {self.calls_max} model calls were used up")
        else:
            return ""
        return self.stopped

    def _stop(self, why: str) -> None:
        if not self.stopped:
            self.stopped = why

    # ---- builds and fetches
    def new_build(self) -> None:
        """A build starts: it gets its own fetch deadline (cached reads from earlier builds cost nothing)."""
        with self._lock:
            self.builds += 1
            self.fetch_ends = time.monotonic() + self.fetch_s

    def fetch_left(self) -> float:
        return self.fetch_ends - time.monotonic()

    # ---- notes and cache
    def note(self, text: str) -> None:
        t = " ".join(str(text or "").split())
        if not t:
            return
        with self._lock:
            if t not in self.notes:
                self.notes.append(t)

    def memo(self, key, fn):
        """fn() once per job for this key; later rounds reuse the answer (an exception is not kept)."""
        with self._lock:
            if key in self.cache:
                return self.cache[key]
        v = fn()
        with self._lock:
            self.cache[key] = v
        return v

    def client(self, inner):
        return None if inner is None else BudgetClient(inner, self)

    def summary(self) -> dict:
        return {"seconds": round(self.elapsed(), 1), "budget_s": self.seconds, "model_calls": self.calls,
                "model_calls_max": self.calls_max, "builds": self.builds, "stopped": self.stopped,
                "notes": list(self.notes)}


class BudgetClient:
    """A model client whose every call is charged to the job; once the job is spent a call raises Spent, which the
    callers already treat as a failed call (they go on without that step)."""

    def __init__(self, inner, job: Job):
        self.inner, self.job = inner, job

    def chat(self, *a, **kw):
        self.job.charge(str(kw.get("task_id") or ""))
        return self.inner.chat(*a, **kw)

    def __getattr__(self, name):
        return getattr(self.inner, name)


def current() -> Job | None:
    return _JOB.get()


@contextlib.contextmanager
def job(**kw):
    """A job for this thread (and the threads parallel() starts from it). A job already running is reused, so a build
    inside a partner round shares the partner's budget."""
    j = _JOB.get()
    if j is not None:
        yield j
        return
    j = Job(**kw)
    tok = _JOB.set(j)
    try:
        yield j
    finally:
        _JOB.reset(tok)


@contextlib.contextmanager
def build_scope():
    """One build: inside a job, a fresh fetch deadline; outside one (a direct call, a test), a job that holds only the
    fetch deadline and the notes, with no limit on model calls or time."""
    j = _JOB.get()
    if j is not None:
        j.new_build()
        yield j
        return
    j = Job(seconds=10 ** 9, calls=10 ** 9)
    j.new_build()
    tok = _JOB.set(j)
    try:
        yield j
    finally:
        _JOB.reset(tok)


def note(text: str) -> None:
    j = _JOB.get()
    if j is not None:
        j.note(text)


def memo(key, fn):
    j = _JOB.get()
    return j.memo(key, fn) if j is not None else fn()


def spent() -> str:
    j = _JOB.get()
    return j.spent() if j is not None else ""


def wrap(client):
    """The client charged to the current job (as is when there is none)."""
    j = _JOB.get()
    if j is None or client is None or isinstance(client, BudgetClient):
        return client
    return j.client(client)


def fetch_timeout(default: float) -> float:
    """A fetch's timeout inside the build's fetch deadline. Raises Spent when the deadline has passed, so the caller
    falls back to its saved snapshot at once instead of waiting."""
    j = _JOB.get()
    if j is None:
        return default
    left = j.fetch_left()
    if left <= 0.5:
        raise Spent(f"the build's {j.fetch_s:.0f} s for reading sources was used up")
    return max(0.5, min(float(default), left))


def parallel(fns: list, seconds: float | None = None) -> list:
    """Run the callables at once, each in a copy of this context (the job and the knobs follow), and return their
    results in order; one that raised or is not back within `seconds` (default: the build's fetch time left) gives
    None. The threads that are still running finish in the background and fill the caches for later reads."""
    if not fns:
        return []
    if seconds is None:
        j = _JOB.get()
        seconds = j.fetch_left() if j is not None else DEFAULT_FETCH_S
    out: list = [None] * len(fns)
    done = [threading.Event() for _ in fns]

    def run(i, f, ctx):
        try:
            out[i] = ctx.run(f)
        except Exception:  # noqa: BLE001 - a collector that failed is None; it records its own reason
            out[i] = None
        finally:
            done[i].set()
    for i, f in enumerate(fns):
        threading.Thread(target=run, args=(i, f, contextvars.copy_context()), daemon=True,
                         name=f"dcf-collect-{i}").start()
    ends = time.monotonic() + max(0.0, float(seconds))
    for e in done:
        e.wait(max(0.0, ends - time.monotonic()))
    return [out[i] if done[i].is_set() else None for i in range(len(fns))]
