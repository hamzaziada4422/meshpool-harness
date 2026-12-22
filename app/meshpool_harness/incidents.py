"""The incident log: when a part of meshpool fails (LibreOffice, an MCP server, a harness, an engine, the app's own
server), one structured line goes into runs/logs/incidents.jsonl, the step that failed recovers by itself where it
can, and failures that keep coming back change what meshpool does next time.

This is about meshpool's own parts breaking. What a model did wrong in a turn is core/guards.py (failures.csv).

What a line holds: the time, the component and a short failure code (libreoffice/crash, mcp/died ...), the step, the
exception's type, where in meshpool's code it was raised (module:function, never a path), whether meshpool recovered
and what it did, meshpool's version, the OS and a fingerprint that groups the same failure. The error text is cut to
200 characters after secrets (redact.py), paths, addresses and links are taken out. Never a prompt, a reply, a tool
argument or a file's contents.

It stays on this computer. Nothing here sends anything. With OpenTelemetry turned on by the user (telemetry.py,
MH_OTEL=1 and an endpoint), each incident also counts in the meshpool.incidents metric, with the component and
code only. A support report can include digest(), which the user sees before sending.

- record(): add one line. Never raises and never slows the step: a full disk or a read-only folder is ignored.
- recover(): run a step, try once more on a failure it knows, and record what happened.
- tripped(): has this failure happened n times lately? The circuit breaker parts use to switch to a safer path
  (lo_session turns the kept LibreOffice off for a day after it broke three times).
- digest() / report(): recurring failures grouped, for `meshpool doctor --failures` and GET /api/incidents.
- testkit/incident_triage.py turns logs that users chose to share into a ranked list of fixes.

MH_INCIDENTS=0 (or off) turns it off; MH_INCIDENTS=<file> writes elsewhere. The test suite turns it off by default.
"""
from __future__ import annotations

import calendar
import collections
import hashlib
import json
import os
import platform
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from meshpool_harness.core.swallowed import swallowed

SCHEMA = 1
MAX_BYTES = 1_000_000
BACKUPS = 2
MSG_MAX = 200
KEEP_DAYS = 30

_LOCK = threading.Lock()
_SINK: dict = {}                       # path -> RotatingFile
_SEEN: dict = {}                       # (component, code) -> deque of times, this process and what the file held
_LOADED: set = set()                   # paths whose earlier lines were read into _SEEN

# What meshpool does by itself for a known failure, and what makes it go away for good. digest() and the triage
# script show these next to each group, so the person fixing it starts from the known cause.
HINTS = {
    ("libreoffice", "crash"): ("runs the conversion once more", "a document LibreOffice cannot open, or a broken "
                               "LibreOffice install: check the bundled copy and the file type that crashes it"),
    ("libreoffice", "hang"): ("stops LibreOffice and its children; a cold start gets one more try", "a file that "
                              "makes LibreOffice loop, or a dialog waiting in a headless run (profile, macro, "
                              "recovery)"),
    ("libreoffice", "exit"): ("reports the reason in plain words", "read the last line LibreOffice printed"),
    ("libreoffice", "blocked"): ("clears macOS's download mark", "the app opened from Downloads or a translocated "
                                 "copy: move meshpool to Applications"),
    ("libreoffice", "session-start"): ("uses one-off conversions for 10 minutes", "LibreOffice's Python cannot "
                                       "import uno, or the pipe never answered"),
    ("libreoffice", "session-broken"): ("starts the kept LibreOffice again and resends the job", "LibreOffice "
                                        "crashed under its worker"),
    ("libreoffice", "session-stuck"): ("restarts the kept LibreOffice; this file converts one-off", "a file that "
                                       "hangs the kept LibreOffice"),
    ("libreoffice", "session-off"): ("turns the kept LibreOffice off for a day", "the kept session broke three "
                                     "times in a day on this computer"),
    ("libreoffice", "shared-start"): ("uses one-off conversions for a while", "the shared LibreOffice's pipe "
                                      "never answered (a profile LibreOffice could not set up, or a blocked start)"),
    ("libreoffice", "shared-stuck"): ("stops the shared LibreOffice; this file converts one-off", "a file that "
                                      "hangs LibreOffice"),
    ("libreoffice", "shared-lost"): ("connects again once, else this file converts one-off", "the shared "
                                     "LibreOffice quit or restarted while a job was handed over"),
    ("libreoffice", "shared-off"): ("turns the shared LibreOffice off for a day", "it failed three times in a day "
                                    "on this computer"),
    ("mcp", "died"): ("restarts the server and sends the request again", "the server process crashed or exited"),
    ("mcp", "session-lost"): ("starts a new session once", "the server forgot the session (HTTP 404) or closed "
                              "its event stream"),
    ("mcp", "auth"): ("fetches a fresh connector token", "the token expired and could not be refreshed: sign in "
                      "again"),
    ("mcp", "start"): ("marks the server as failed; a failed download is skipped for a while", "the command, "
                       "package or address in the server's settings, or no network"),
    ("harness", "stall"): ("ends the harness; the next message restarts it and reloads the session", "the agent "
                           "sent nothing for its idle limit (MH_ACP_IDLE_S)"),
    ("engine", "error"): ("one more try for a dropped connection or timeout", "see `where` for the code that "
                          "raised"),
    ("ui", "route-error"): ("answers 500 with plain words; the app stays up", "see `where` for the route's code"),
    ("ui", "server-crash"): ("starts serving again on the same port", "see `where`"),
    ("app", "uncaught"): ("nothing: the thread ended", "an exception no code caught; see `where`"),
}


def path() -> Path | None:
    v = os.environ.get("MH_INCIDENTS", "").strip()
    if v.lower() in ("0", "off", "false", "no"):
        return None
    if v and v != "1":
        return Path(v).expanduser()
    try:
        from meshpool_harness import config as C
        return C.runs_dir() / "logs" / "incidents.jsonl"
    except Exception:  # noqa: BLE001
        return None


def enabled() -> bool:
    return path() is not None


# ---------------------------------------------------------------- what a line may hold
_PATHLIKE = re.compile(r"(?:file://\S+|(?<![\w.])(?:[A-Za-z]:[\\/]|\\\\|~[\\/]|/)(?:[^\s'\"<>|:;,()]+[\\/]?)+)")
_URL = re.compile(r"\b[a-z][a-z0-9+.-]*://\S+", re.I)
_EMAIL = re.compile(r"\b[\w.+-]+@[\w-]+\.[\w.-]+\b")
_QUOTED = re.compile(r"(['\"‘“])(?:(?!\1).){41,}\1")       # long quoted text: a prompt or file contents


def scrub(text) -> str:
    """Error text that can go in the log: no secrets, paths, addresses, links or long quoted text, one line, short."""
    s = str(text or "")
    try:
        from meshpool_harness.redact import redact
        s = redact(s) if os.environ.get("MH_REDACT") != "0" else s
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "incidents.scrub")
    s = _URL.sub("<url>", s)
    s = _EMAIL.sub("<email>", s)
    s = _PATHLIKE.sub("<path>", s)
    s = _QUOTED.sub(r"\1<text>\1", s)
    s = " ".join(s.split())
    return s[:MSG_MAX]


def _step(step) -> str:
    """A step name (a route's shape, a server or engine name): secrets out, one line, short. Not path-scrubbed: a
    route such as /api/agent/:id is the point."""
    s = str(step or "")
    try:
        from meshpool_harness.redact import redact
        s = redact(s)
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "incidents._step")
    return " ".join(s.split())[:80]


def where(exc: BaseException | None, depth: int = 3) -> list[str]:
    """The innermost frames of exc in meshpool's own code (engines included) as module:function, innermost first."""
    if exc is None or exc.__traceback__ is None:
        return []
    out = []
    for fr in reversed(traceback.extract_tb(exc.__traceback__)):
        f = fr.filename.replace("\\", "/")
        m = re.search(r"/((?:meshpool_harness|engines)/[^\s]+?)\.py$", f)
        if not m:
            continue
        out.append(f"{m.group(1).replace('/', '.')}:{fr.name}")
        if len(out) >= depth:
            break
    return out


def trace(exc: BaseException | None, depth: int = 14) -> list[str]:
    """The whole path to the failure inside meshpool's code, outermost first, as module:function:line. Where
    where() names only the innermost frames (for grouping), this is what a person reads to find the bug: the
    "list index out of range" that stopped a DCF is a line number here, not a bare message."""
    if exc is None or exc.__traceback__ is None:
        return []
    out = []
    for fr in traceback.extract_tb(exc.__traceback__):
        f = fr.filename.replace("\\", "/")
        m = re.search(r"/((?:meshpool_harness|engines)/[^\s]+?)\.py$", f)
        if m:
            out.append(f"{m.group(1).replace('/', '.')}:{fr.name}:{fr.lineno}")
    return out[-depth:]


def _version() -> str:
    try:
        from meshpool_harness import __version__
        return str(__version__)
    except Exception:  # noqa: BLE001
        return ""


def _os() -> str:
    try:
        rel = platform.mac_ver()[0] if sys.platform == "darwin" else platform.release()
    except Exception:  # noqa: BLE001
        rel = ""
    return f"{platform.system().lower()} {rel}".strip()


def fingerprint(component: str, code: str, step: str = "", exc_type: str = "", frames=()) -> str:
    """The same failure on any computer gets the same id: component, code, step, exception type and the innermost
    meshpool frame. Not the message (it holds numbers and names that differ each time)."""
    key = "|".join([component, code, step, exc_type, (list(frames) or [""])[0]])
    return hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


# ---------------------------------------------------------------- writing
def _sink(p: Path):
    s = _SINK.get(p)
    if s is None or s.closed:
        from meshpool_harness.logfiles import RotatingFile
        s = _SINK[p] = RotatingFile(p, MAX_BYTES, BACKUPS)
    return s


def record(component: str, code: str, step: str = "", exc: BaseException | None = None, msg: str = "",
           recovered: bool | None = None, action: str = "") -> dict | None:
    """Add one incident. Returns the line written (None when the log is off). Never raises."""
    if component == "libreoffice":          # in an engine job: its runner reads why a build has no file (office_jobs)
        try:
            from meshpool_harness import heartbeat as HB
            HB.trace("libreoffice", code=code, recovered=recovered, msg=scrub(msg or str(exc or ""))[:300])
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "incidents.record.trace")
    try:
        p = path()
        if p is None:
            return None
        frames = where(exc)
        etype = type(exc).__name__ if exc is not None else ""
        text = msg or (str(exc) if exc is not None else "")
        step = _step(step)
        row = {"v": SCHEMA, "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "component": component,
               "code": code, "step": step, "exc": etype, "where": frames, "trace": trace(exc), "msg": scrub(text),
               "recovered": recovered, "action": action[:120], "app": _version(), "os": _os(),
               "arch": platform.machine().lower(), "py": platform.python_version(),
               "frontend": os.environ.get("MESHPOOL_FRONTEND") or "", "fp": fingerprint(component, code, step, etype,
                                                                                       frames)}
        line = json.dumps(row, ensure_ascii=False) + "\n"
        with _LOCK:
            _load(p)
            _SEEN.setdefault((component, code), collections.deque(maxlen=500)).append(time.time())
            _sink(p).write(line)
            _sink(p).flush()
        try:
            from meshpool_harness import telemetry
            telemetry.counter("meshpool.incidents", 1, {"meshpool.component": component, "meshpool.code": code,
                                                         "meshpool.recovered": bool(recovered)})
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "incidents.record")
        return row
    except Exception:  # noqa: BLE001 - the log must never be what fails
        return None


def recover(fn, *, component: str, code: str, step: str = "", retry_on=(Exception,), tries: int = 2,
            action: str = "tried again", give_up=None):
    """fn() once more after a failure in retry_on (up to `tries` runs in all), recording one incident for the episode:
    recovered=True when a later run worked, False (and the last error raised) when none did. give_up(exc) -> True
    stops retrying at once (a failure that would only repeat)."""
    first = None
    for i in range(max(1, tries)):
        try:
            out = fn()
        except retry_on as e:  # noqa: PERF203
            first = first or e
            if i + 1 >= tries or (give_up and give_up(e)):
                record(component, code, step, e, recovered=False, action=action if i else "")
                raise
            continue
        if first is not None:
            record(component, code, step, first, recovered=True, action=action)
        return out
    return None  # pragma: no cover


# ---------------------------------------------------------------- reading
def _parse(lines) -> list[dict]:
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("component") and d.get("code"):
            out.append(d)
    return out


def _files(p: Path) -> list[Path]:
    return [f for f in [p.with_name(f"{p.name}.{i}") for i in range(BACKUPS, 0, -1)] + [p] if f.is_file()]


def _ts(d: dict) -> float:
    try:
        return float(calendar.timegm(time.strptime(d.get("ts", ""), "%Y-%m-%dT%H:%M:%SZ")))
    except (ValueError, OverflowError):
        return 0.0


def read(days: float = KEEP_DAYS, p: Path | None = None) -> list[dict]:
    """Incidents of the last `days` days, oldest first, from the log and its rotated copies."""
    p = p or path()
    if p is None:
        return []
    since = time.time() - float(days) * 86400
    rows = []
    for f in _files(p):
        try:
            rows += _parse(f.read_text(encoding="utf-8", errors="replace").splitlines())
        except OSError:
            continue
    return [r for r in rows if _ts(r) >= since]


def _load(p: Path) -> None:
    """Once per process: what earlier runs recorded counts toward tripped() too (caller holds _LOCK)."""
    if p in _LOADED:
        return
    _LOADED.add(p)
    for r in read(7, p):
        _SEEN.setdefault((r["component"], r["code"]), collections.deque(maxlen=500)).append(_ts(r))


def count(component: str, codes, within_s: float = 86400) -> int:
    """How many incidents of component with one of codes happened in the last within_s seconds (any process)."""
    p = path()
    if p is None:
        return 0
    if isinstance(codes, str):
        codes = (codes,)
    since = time.time() - within_s
    with _LOCK:
        _load(p)
        return sum(1 for c in codes for t in _SEEN.get((component, c), ()) if t >= since)


def tripped(component: str, codes, n: int, within_s: float = 86400) -> bool:
    return count(component, codes, within_s) >= n


def reset() -> None:
    """Forget what this process counted and close the files (tests, and after the user clears the log)."""
    with _LOCK:
        _SEEN.clear()
        _LOADED.clear()
        for s in _SINK.values():
            s.close()
        _SINK.clear()


def digest(rows: list[dict] | None = None, days: float = KEEP_DAYS) -> list[dict]:
    """Incidents grouped by fingerprint, the most frequent and least often recovered first."""
    rows = read(days) if rows is None else rows
    groups: dict = {}
    for r in rows:
        g = groups.get(r.get("fp"))
        if g is None:
            g = groups[r.get("fp")] = {"fp": r.get("fp"), "component": r["component"], "code": r["code"],
                                       "step": r.get("step", ""), "exc": r.get("exc", ""), "where": r.get("where", []),
                                       "count": 0, "recovered": 0, "unrecovered": 0, "first": r.get("ts"),
                                       "last": r.get("ts"), "versions": set(), "os": set(), "sample": ""}
        g["count"] += 1
        if r.get("recovered") is True:
            g["recovered"] += 1
        elif r.get("recovered") is False:
            g["unrecovered"] += 1
        g["last"] = max(g["last"] or "", r.get("ts") or "")
        g["first"] = min(g["first"] or r.get("ts") or "", r.get("ts") or "")
        if r.get("app"):
            g["versions"].add(r["app"])
        if r.get("os"):
            g["os"].add(r["os"])
        g["sample"] = r.get("msg") or g["sample"]
    out = []
    for g in groups.values():
        auto, fix = HINTS.get((g["component"], g["code"]), ("", ""))
        g.update(versions=sorted(g["versions"]), os=sorted(g["os"]), auto=auto, fix=fix)
        out.append(g)
    out.sort(key=lambda g: g["last"] or "", reverse=True)                 # newest first among equals
    out.sort(key=lambda g: -(g["unrecovered"] * 3 + g["count"]))
    return out


def report(days: float = 7) -> str:
    """The developer report: recurring failures on this computer in plain lines."""
    p = path()
    if p is None:
        return "The incident log is off (MH_INCIDENTS=0)."
    groups = digest(days=days)
    if not groups:
        return f"No failures recorded in the last {int(days)} days ({p})."
    lines = [f"Failures in the last {int(days)} days, most important first ({p}):", ""]
    for g in groups:
        rec = f"{g['recovered']} recovered, {g['unrecovered']} not" if (g["recovered"] or g["unrecovered"]) else \
            "recovery not applicable"
        step = f" [{g['step']}]" if g["step"] else ""
        lines.append(f"{g['count']:>4}x  {g['component']}/{g['code']}{step}  {g['exc'] or ''}  ({rec}; last {g['last']})")
        if g["where"]:
            lines.append(f"       where: {' < '.join(g['where'])}")
        if g["sample"]:
            lines.append(f"       said:  {g['sample']}")
        if g["auto"]:
            lines.append(f"       meshpool does: {g['auto']}")
        if g["fix"]:
            lines.append(f"       likely cause: {g['fix']}")
    return "\n".join(lines)


# ---------------------------------------------------------------- uncaught exceptions
_HOOKED: list = []


def install_hooks() -> None:
    """Record an exception no code caught, in the main thread or any other, then let Python report it as before."""
    if _HOOKED:
        return
    _HOOKED.append(True)
    prev_sys, prev_thread = sys.excepthook, threading.excepthook

    def on_sys(t, e, tb):
        if not issubclass(t, (KeyboardInterrupt, SystemExit)):
            record("app", "uncaught", "main", e)
        prev_sys(t, e, tb)

    def on_thread(args):
        if args.exc_type is not None and not issubclass(args.exc_type, SystemExit):
            name = re.sub(r"\d+", "N", getattr(args.thread, "name", "") or "")
            record("app", "uncaught", name, args.exc_value)
        prev_thread(args)

    sys.excepthook = on_sys
    threading.excepthook = on_thread
