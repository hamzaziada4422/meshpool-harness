"""What a deck build did and how long each step took (Dec 2026: a deck took about 45 minutes after the app said
"2 to 5 minutes"). Every stage line the build shows goes in here with its start and duration; build() writes it to
timeline.json next to the deck. The build also has one wall-clock budget: past it no new review, storyboard or
quality round starts, and the deck ships with its open issues listed. Builds run one at a time, so one recorder."""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

# MH_DECK_BUDGET_S: seconds after which no new review round starts (default 900 = 15 minutes; 0 = no budget)
DEFAULT_BUDGET_S = 900

_T: dict = {}


def _awake_clock():
    """A clock that stops while the computer sleeps. time.monotonic already does on a Mac and on Linux, but not on
    Windows, where a laptop closed for an hour came back with the 420 s budget spent and no review round run (0.0.32
    audit, S7). Windows' unbiased interrupt time leaves the sleep out; time.monotonic is the fallback."""
    if os.name == "nt":
        try:
            import ctypes
            k32 = ctypes.windll.kernel32                      # type: ignore[attr-defined]
            box = ctypes.c_ulonglong()
            if k32.QueryUnbiasedInterruptTime(ctypes.byref(box)):
                def now() -> float:
                    k32.QueryUnbiasedInterruptTime(ctypes.byref(box))
                    return box.value / 1e7                    # 100 ns units
                return now
        except Exception:  # noqa: BLE001, S110 - an old Windows: the plain clock
            pass
    return time.monotonic


_now = _awake_clock()


def begin(budget_s: float | None = None, spent: float = 0.0) -> None:
    """spent: seconds an earlier run of this build already used (a resumed build goes on with the time it has left,
    it does not get a second full budget)."""
    b = budget_s if budget_s is not None else float(os.environ.get("MH_DECK_BUDGET_S") or DEFAULT_BUDGET_S)
    _T.clear()
    _T.update(t0=_now() - max(0.0, float(spent or 0.0)), budget=b, steps=[], cut=[])


def _kind(text: str) -> str:
    return re.sub(r"\s*\(round \d+\)", "", re.sub(r"\d+", "N", text)).strip()


def mark(text: str) -> None:
    """A new stage starts; the previous one ends."""
    if not _T:
        return
    now = _now()
    if _T["steps"]:
        _T["steps"][-1]["secs"] = round(now - _T["steps"][-1]["_t"], 2)
    _T["steps"].append({"stage": text, "kind": _kind(text), "at": round(now - _T["t0"], 2), "_t": now})


def fallback(what: str, why: str) -> None:
    """A path that did not work and was replaced by another one: always recorded (timeline.json 'fallbacks'), never silent."""
    if _T is not None:
        _T.setdefault("fallbacks", []).append({"what": what, "why": str(why)[:300], "at": round(elapsed(), 1) if _T else 0.0})


def cap_fallback(seconds: float | None = None) -> None:
    """The full pipeline that takes over from the fast path gets a hard 3 minutes (MH_DECK_FALLBACK_S) before no new round or stage starts;
    it ships what it has (B8.2: both old builders stalled for 25-28 minutes)."""
    if not _T:
        return
    sec = seconds if seconds is not None else float(os.environ.get("MH_DECK_FALLBACK_S") or 180)
    if sec > 0:
        _T["budget"] = min(_T.get("budget") or 1e12, elapsed() + sec)


def call_cap(default: float = 600.0) -> float:
    """A model call may wait no longer than the time left in the build's budget (never less than 60 s): a call queued behind another
    run on the same gateway slot cannot hold the build for 10 minutes (B8, 9 Dec: 30+ minutes with the fast path 'running')."""
    if not _T or not _T.get("budget"):
        return default
    return max(60.0, min(default, _T["budget"] - elapsed()))


def elapsed() -> float:
    return _now() - _T["t0"] if _T else 0.0


def over_budget(what: str = "") -> bool:
    """True once the budget is spent; the loop that asked stops and the cut is recorded."""
    if not _T or not _T["budget"] or elapsed() < _T["budget"]:
        return False
    if what and what not in _T["cut"]:
        _T["cut"].append(what)
    return True


def report() -> dict:
    if not _T:
        return {}
    mark("end")
    steps = [{k: v for k, v in s.items() if k != "_t"} for s in _T["steps"][:-1]]
    by: dict[str, dict] = {}
    for s in steps:
        d = by.setdefault(s["kind"], {"count": 0, "secs": 0.0})
        d["count"] += 1
        d["secs"] = round(d["secs"] + s.get("secs", 0), 2)
    return {"total_s": round(elapsed(), 2), "budget_s": _T["budget"], "cut": list(_T["cut"]),
            "timeouts": list(_T.get("timeouts", [])), "fallbacks": list(_T.get("fallbacks", [])), "steps": steps,
            "by_kind": by}


def write(out: Path) -> dict:
    rep = report()
    try:
        (Path(out) / "timeline.json").write_text(json.dumps(rep, indent=1))
    except OSError:
        pass
    return rep


# MH_DECK_CALL_S: seconds one model call inside a deck build may take (default 240) before it is abandoned, retried
# once, and then fails with a clear message. The client alone may wait out rate limits for 30 minutes and retry 25 times.
DEFAULT_CALL_S = 240


class TimedOut(RuntimeError):
    pass


class GuardedClient:
    """The build's client with a hard deadline on every chat call: one retry, then TimedOut (a RuntimeError, so every
    caller's existing failure handling applies). Other attributes pass straight through."""

    def __init__(self, inner, call_s: float | None = None):
        self._inner = inner
        self._call_s = call_s

    def __getattr__(self, name):
        return getattr(self._inner, name)

    @property
    def __class__(self):                      # isinstance(client, LiveClient) must see through the deadline wrapper: it did
        return self._inner.__class__          # not, so research, synthesis and the dossier were silently off in every live build

    def chat(self, **kw):
        import contextvars
        import threading
        own = kw.pop("_call_s", None)                      # a call that is known to be long (the whole deck as code)
        limit = own if own is not None else self._call_s if self._call_s is not None else float(
            os.environ.get("MH_DECK_CALL_S") or DEFAULT_CALL_S)
        if not limit:
            return self._inner.chat(**kw)
        last = None
        for attempt in (1, 2):
            box: dict = {}
            ctx = contextvars.copy_context()

            def run():
                try:
                    box["r"] = ctx.run(self._inner.chat, **kw)
                except BaseException as e:  # noqa: BLE001 - handed back to the caller's thread
                    box["e"] = e
            t = threading.Thread(target=run, daemon=True, name="deck-model-call")
            t.start()
            t.join(limit)
            if "r" in box:
                return box["r"]
            if "e" in box:
                raise box["e"]
            last = f"{kw.get('model')} did not answer within {limit:.0f}s"
            if _T is not None and _T:
                _T.setdefault("timeouts", []).append({"model": str(kw.get("model")), "attempt": attempt,
                                                      "task": str(kw.get("task_id") or ""), "at": round(elapsed(), 1)})
        raise TimedOut(f"{last} (twice); the step was skipped, not waited for (MH_DECK_CALL_S)")
