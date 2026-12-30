"""An engine job's pulse and its per-step trace, written into the job's folder.

The office server ran each engine as a separate process and learned its state only from stage lines and its exit:
a crash, a hang and slow work all read "Still working" until the 30-minute limit (0.0.32 review). Now, in the engine's
own process:

- ``.heartbeat.json`` is rewritten every few seconds with the stage it is on and the model calls in flight, so the
  runner (agent/office_jobs.py) can tell a live build from a frozen one, a model call that never answers, or a step
  that stopped moving, and say which.
- ``trace.jsonl`` gets one line per stage, finished step, model call (role, model, seconds, tokens, error) and error
  (with its traceback): a failed build is pinpointed from the file instead of guessed at.

Both are on only inside an engine job (``MH_JOB_OUT``, set by the runner); elsewhere every call here does nothing.
Nothing here ever raises into the engine.
"""
from __future__ import annotations

import itertools
import json
import os
import sys
import threading
import time
import traceback
from pathlib import Path

BEAT_S = 5.0
_LOCK = threading.Lock()
_IDS = itertools.count(1)
_ST: dict = {"out": None, "t0": 0.0, "stage": "", "stage_at": 0.0, "calls": 0, "inflight": {}, "step": ""}

HEARTBEAT = ".heartbeat.json"
TRACE = "trace.jsonl"
EXIT = ".engine-exit.json"


def active() -> bool:
    return _ST["out"] is not None


def start(out: str | os.PathLike | None = None) -> None:
    """Begin the pulse for the job whose folder is `out` (default MH_JOB_OUT). Once per process."""
    out = out or os.environ.get("MH_JOB_OUT")
    if not out or _ST["out"] is not None:
        return
    _ST["out"], _ST["t0"] = Path(out), time.time()
    trace("start", pid=os.getpid(), resume=os.environ.get("MH_RESUME") == "1")
    _beat()
    threading.Thread(target=_loop, daemon=True, name="job-heartbeat").start()


def _loop() -> None:
    while True:
        time.sleep(BEAT_S)
        _beat()


def _down() -> bool:
    """A model service this engine calls is marked as not reachable (core/gateway): its calls wait for the network."""
    G = sys.modules.get("meshpool_harness.core.gateway")
    try:
        return G is not None and any(h.is_down() for h in list(G._REG.values()))
    except Exception:  # noqa: BLE001 - the pulse goes on whatever this finds
        return False


def _beat() -> None:
    out = _ST["out"]
    if out is None:
        return
    with _LOCK:
        calls = sorted(_ST["inflight"].items())
        rec = {"ts": time.time(), "pid": os.getpid(), "stage": _ST["stage"], "stage_at": _ST["stage_at"],
               "step": _ST["step"], "calls": _ST["calls"],
               "inflight": [{"id": i, "role": c["role"], "since": c["since"]} for i, c in calls]}
    if calls and _down():
        rec["down"] = True
    try:
        f = out / HEARTBEAT
        tmp = f.with_name(f".heartbeat.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(rec), encoding="utf-8")
        os.replace(tmp, f)
    except OSError:                       # a full disk: the file's time still says that the engine lives (Watch), or a
        try:                              # working build was ended as one that hangs
            f.touch()
        except OSError:
            pass


def trace(kind: str, **kw) -> None:
    out = _ST["out"]
    if out is None:
        return
    try:
        row = {"ts": round(time.time(), 3), "t": round(time.time() - _ST["t0"], 2), "kind": kind,
               "stage": _ST["stage"], **kw}
        line = json.dumps(row, ensure_ascii=False, default=str)
        with _LOCK, open(out / TRACE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception:  # noqa: BLE001, S110 - a trace line never breaks a build
        pass


def stage(label: str) -> None:
    if _ST["out"] is None or not label or label.split(":", 1)[-1].strip().startswith("still building"):
        return
    with _LOCK:
        _ST["stage"], _ST["stage_at"] = str(label)[:160], time.time()
    trace("stage", label=str(label)[:160])


def step(name: str, resumed: bool = False) -> None:
    if _ST["out"] is None:
        return
    with _LOCK:
        _ST["step"] = str(name)
    trace("step", name=str(name), resumed=resumed)


def call_start(role: str, model: str) -> int:
    if _ST["out"] is None:
        return 0
    cid = next(_IDS)
    with _LOCK:
        _ST["calls"] += 1
        _ST["inflight"][cid] = {"role": str(role), "model": str(model), "since": time.time()}
    return cid


def call_end(cid: int, usage: dict | None = None, error: BaseException | None = None) -> None:
    if not cid or _ST["out"] is None:
        return
    with _LOCK:
        c = _ST["inflight"].pop(cid, None)
    if not c:
        return
    u = usage or {}
    trace("call", role=c["role"], model=c["model"], s=round(time.time() - c["since"], 2),
          tokens_in=u.get("prompt_tokens"), tokens_out=u.get("completion_tokens"),
          cost=u.get("cost"), error=(f"{type(error).__name__}: {error}"[:400] if error else None))


def error(exc: BaseException, where: str = "") -> None:
    trace("error", where=where, type=type(exc).__name__, msg=str(exc)[:600],
          tb="".join(traceback.format_exception(type(exc), exc, exc.__traceback__))[-3000:])


def exit_reason(why: str) -> None:
    """Written by the engine's own guard just before it ends the job (its deadline passed, or the app is gone), so
    the runner reports the real cause instead of "ran short of memory"."""
    out = _ST["out"] or (Path(os.environ["MH_JOB_OUT"]) if os.environ.get("MH_JOB_OUT") else None)
    if out is None:
        return
    try:
        (Path(out) / EXIT).write_text(json.dumps({"why": why, "ts": time.time(), "stage": _ST["stage"]}),
                                      encoding="utf-8")
    except OSError:
        pass
    trace("exit", why=why)


# -- the runner's side --------------------------------------------------------------------------------------------
def trace_to(out, kind: str, **kw) -> None:
    """A trace line written by the runner (the engine is gone or stuck): same file, same shape."""
    try:
        row = {"ts": round(time.time(), 3), "kind": kind, "by": "runner", **kw}
        with _LOCK, open(Path(out) / TRACE, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
    except Exception:  # noqa: BLE001, S110
        pass


def since_start(out, kind: str) -> list[dict]:
    """The trace lines of one kind from the engine's last run."""
    rows: list[dict] = []
    try:
        for ln in (Path(out) / TRACE).read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                r = json.loads(ln)
            except ValueError:
                continue
            if r.get("kind") == "start":
                rows = []
            elif r.get("kind") == kind:
                rows.append(r)
    except OSError:
        pass
    return rows


def read(out) -> dict:
    try:
        return json.loads((Path(out) / HEARTBEAT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def read_exit(out) -> dict:
    try:
        return json.loads((Path(out) / EXIT).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def clear(out) -> None:
    for name in (HEARTBEAT, EXIT):
        try:
            (Path(out) / name).unlink()
        except OSError:
            pass


# No pulse yet since the process started. Measured from the start of the process to its first beat (30 December 2026):
# 0.5 s from a cold disk, 4.1 s on a ninth of one core, 6.5 s there without compiled files, 19.8 s with every file
# 20 ms late as well, as on an old hard disk behind a virus scanner. The limit is six times the slowest.
FIRST_BEAT_S = float(os.environ.get("OFFICE_FIRST_BEAT_S", "120"))
FROZEN_S = float(os.environ.get("OFFICE_FROZEN_S", "120"))       # no pulse at all: the process is stuck
CALL_HANG_S = float(os.environ.get("OFFICE_CALL_HANG_S", "900"))  # one model call longer than every client timeout
STAGE_HANG_S = float(os.environ.get("OFFICE_STAGE_HANG_S", "900"))  # no stage, step or call change, none in flight


class Watch:
    """Judges a job's pulse in awake seconds (the runner's clock), so a laptop asleep mid-build is never a hang. Each
    look() returns "" while the job is alive and moving, else why it is stuck, in words for the user. Make it when the
    engine's process starts: a job waiting for its place has not started."""

    def __init__(self, out, clock):
        self.out, self.clock = Path(out), clock
        self.ts = None                              # the last beat seen; None until the first one
        self.ts_at = clock.elapsed()
        self.sig = None
        self.sig_at = clock.elapsed()
        self.oldest = None
        self.oldest_at = clock.elapsed()
        self.last = {}

    def look(self) -> str:
        hb = read(self.out) or self.last            # (one that cannot be read just now: as it was)
        now = self.clock.elapsed()
        try:
            beat = (hb.get("ts"), (self.out / HEARTBEAT).stat().st_mtime_ns)
        except OSError:
            beat = self.ts
        if beat is None:                            # it has not beaten once: starting, or hung before it could
            if now - self.ts_at > FIRST_BEAT_S:
                return f"the engine gave no sign of life in its first {int(now - self.ts_at)} s"
            return ""
        self.last = hb
        if beat != self.ts:
            self.ts, self.ts_at = beat, now
        sig = (hb.get("stage"), hb.get("stage_at"), hb.get("step"), hb.get("calls"))
        if sig != self.sig:
            self.sig, self.sig_at = sig, now
        inflight = hb.get("inflight") or []
        oldest = min((c.get("id") for c in inflight), default=None)
        if oldest != self.oldest or hb.get("down"):     # waiting for the network is no hang: the call gives up by itself
            self.oldest, self.oldest_at = oldest, now   # (gateway, 30 min), and the engine says why
        where = describe(hb)
        if now - self.ts_at > FROZEN_S:
            return f"the engine stopped responding for {int(now - self.ts_at)} s{where}"
        if oldest is not None and now - self.oldest_at > CALL_HANG_S:
            role = next((c.get("role") for c in inflight if c.get("id") == oldest), "") or "a"
            return f"a model call ({role}) got no answer for {int((now - self.oldest_at) // 60)} min{where}"
        if oldest is None and now - self.sig_at > STAGE_HANG_S:
            return f"the build made no progress for {int((now - self.sig_at) // 60)} min{where}"
        return ""


def describe(hb: dict) -> str:
    st = str(hb.get("stage") or "").split(":", 1)[-1].strip()
    return f" while {st[0].lower() + st[1:]}" if st else ""


def progress(out, started: float) -> str:
    """The progress line the server writes while a call waits: what the engine is really doing, from its pulse."""
    hb = read(out)
    sec = int(time.time() - started)
    clock = f"{sec // 60}:{sec % 60:02d}"
    if not hb:
        return f"still building ({clock})"
    age = time.time() - float(hb.get("ts") or 0)
    if age > 60:
        return f"no word from the engine for {int(age)} s ({clock})"
    st = str(hb.get("stage") or "").split(":", 1)[-1].strip()
    calls = hb.get("inflight") or []
    wait = ""
    if calls:
        longest = int(time.time() - min(float(c.get("since") or time.time()) for c in calls))
        if longest >= 30:
            wait = f", waiting {longest} s on the model"
    return f"still building ({clock}){', ' + st if st else ''}{wait}"
