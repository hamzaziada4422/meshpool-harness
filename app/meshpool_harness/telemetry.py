"""OpenTelemetry export (G-16): spans and metrics over OTLP/HTTP JSON, standard library only.

Off unless MH_OTEL=1 and an endpoint is set (OTEL_EXPORTER_OTLP_ENDPOINT or MH_OTEL_ENDPOINT; headers from
OTEL_EXPORTER_OTLP_HEADERS). Attributes carry ids, names, counts, durations and status; prompt, reply and tool-argument
text (cut to 2 KB) goes out only with MH_OTEL_CONTENT=1. Sending happens on a daemon thread with a 5 s timeout and every
error is swallowed, so a collector that is down never slows or breaks a turn.

One entry point for every front end: Session.__init__ adds `listener(session)` to its listeners, so the app, the terminal,
scheduled runs and every harness report the same way; `cli.run_request` wraps engine runs in `span("meshpool.run")`.
Cost is the receipt's own number, never recomputed.
"""
from __future__ import annotations

import atexit
import contextlib
import contextvars
import json
import os
import queue
import re
import secrets
import threading
import time
import urllib.request


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


_Q: "queue.Queue" = queue.Queue(maxsize=5000)
_THREAD: list = [None]
_LOCK = threading.Lock()
_PARENT: contextvars.ContextVar = contextvars.ContextVar("mh_otel_span", default=None)


def endpoint() -> str:
    return (os.environ.get("MH_OTEL_ENDPOINT") or os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT") or "").strip().rstrip("/")


def enabled() -> bool:
    return os.environ.get("MH_OTEL", "").strip().lower() in ("1", "true", "yes", "on") and bool(endpoint())


def content_on() -> bool:
    return os.environ.get("MH_OTEL_CONTENT", "").strip() == "1"


def _text(v) -> str:
    return str(v or "")[:2048]


def _attr(k: str, v) -> dict:
    if isinstance(v, bool):
        val = {"boolValue": v}
    elif isinstance(v, int):
        val = {"intValue": str(v)}
    elif isinstance(v, float):
        val = {"doubleValue": v}
    else:
        val = {"stringValue": str(v)}
    return {"key": k, "value": val}


def _attrs(d: dict | None) -> list:
    return [_attr(k, v) for k, v in (d or {}).items() if v is not None]


def _resource() -> dict:
    try:
        from meshpool_harness import __version__ as ver
    except Exception:  # noqa: BLE001
        ver = ""
    fe = os.environ.get("MESHPOOL_FRONTEND") or "app"
    return {"attributes": _attrs({"service.name": "meshpool", "service.version": ver, "meshpool.frontend": fe})}


def _headers() -> dict:
    h = {"Content-Type": "application/json"}
    for part in os.environ.get("OTEL_EXPORTER_OTLP_HEADERS", "").split(","):
        k, _, v = part.partition("=")
        if k.strip() and v.strip():
            h[k.strip()] = v.strip()
    return h


def _post(path: str, doc: dict, ep: str | None = None, headers: dict | None = None) -> None:
    try:
        req = urllib.request.Request((endpoint() if ep is None else ep) + path, data=json.dumps(doc).encode(),
                                     method="POST", headers=_headers() if headers is None else headers)
        urllib.request.urlopen(req, timeout=5).read()
    except Exception as _e:  # noqa: BLE001 - a collector that is down is not the user's problem
        swallowed(_e, "telemetry._post")


def _send(items: list) -> None:
    """Each item goes to the collector that was set when it was recorded: a setting changed (or, in tests, another
    test's collector) while items wait in the queue must not send them somewhere else."""
    groups: dict = {}
    for x in items:
        ep, hd = (x[2], x[3]) if len(x) > 3 else (endpoint(), _headers())
        groups.setdefault((ep, tuple(sorted(hd.items()))), []).append(x)
    scope = {"name": "meshpool"}
    for (ep, hd), group in groups.items():
        if not ep:
            continue
        headers = dict(hd)
        spans = [x[1] for x in group if x[0] == "span"]
        metrics = [x[1] for x in group if x[0] == "metric"]
        if spans:
            _post("/v1/traces", {"resourceSpans": [{"resource": _resource(), "scopeSpans": [{"scope": scope, "spans": spans}]}]},
                  ep, headers)
        if metrics:
            _post("/v1/metrics", {"resourceMetrics": [{"resource": _resource(),
                                                       "scopeMetrics": [{"scope": scope, "metrics": metrics}]}]}, ep, headers)


def _worker() -> None:
    while True:
        items = [_Q.get()]
        time.sleep(0.2)                              # batch what arrives in the next moment
        while True:
            try:
                items.append(_Q.get_nowait())
            except queue.Empty:
                break
        try:
            _send([i for i in items if i is not None])
        finally:
            for _ in items:
                _Q.task_done()


def _put(kind: str, doc: dict) -> None:
    with _LOCK:
        if _THREAD[0] is None:
            t = threading.Thread(target=_worker, name="meshpool-otel", daemon=True)
            t.start()
            _THREAD[0] = t
    try:
        _Q.put_nowait((kind, doc, endpoint(), _headers()))
    except queue.Full:
        pass


def flush(timeout: float = 5.0) -> None:
    """Wait (up to `timeout`) for what is queued to be sent: at exit, and in tests."""
    if _THREAD[0] is None:
        return
    done = threading.Event()
    threading.Thread(target=lambda: (_Q.join(), done.set()), daemon=True).start()
    done.wait(timeout)


atexit.register(lambda: flush(2.0) if enabled() else None)


def _ns(t: float) -> str:
    return str(int(t * 1e9))


class _Span:
    def __init__(self, name: str, attrs: dict | None, parent: "_Span | None", trace: str | None = None):
        self.name, self.attrs = name, dict(attrs or {})
        self.trace = trace or (parent.trace if parent else secrets.token_hex(16))
        self.id, self.parent = secrets.token_hex(8), parent.id if parent else ""
        self.start, self.status = time.time(), 1

    def end(self, ok: bool = True, **attrs) -> None:
        self.attrs.update(attrs)
        doc = {"traceId": self.trace, "spanId": self.id, "name": self.name, "kind": 1,
               "startTimeUnixNano": _ns(self.start), "endTimeUnixNano": _ns(time.time()),
               "attributes": _attrs(self.attrs), "status": {"code": 1 if ok else 2}}
        if self.parent:
            doc["parentSpanId"] = self.parent
        _put("span", doc)


def start(name: str, attrs: dict | None = None, parent: "_Span | None" = None) -> "_Span | None":
    return _Span(name, attrs, parent) if enabled() else None


@contextlib.contextmanager
def span(name: str, attrs: dict | None = None):
    """A span around a block; nothing happens (and nothing is imported or sent) while telemetry is off."""
    sp = start(name, attrs, _PARENT.get())
    if sp is None:
        yield None
        return
    tok = _PARENT.set(sp)
    ok = True
    try:
        yield sp
    except BaseException:
        ok = False
        raise
    finally:
        _PARENT.reset(tok)
        sp.end(ok)


def counter(name: str, value, attrs: dict | None = None) -> None:
    if not enabled():
        return
    now = _ns(time.time())
    pt = {"attributes": _attrs(attrs), "startTimeUnixNano": now, "timeUnixNano": now}
    pt["asInt" if isinstance(value, int) else "asDouble"] = str(value) if isinstance(value, int) else float(value)
    _put("metric", {"name": name, "sum": {"aggregationTemporality": 1, "isMonotonic": True, "dataPoints": [pt]}})


class _Turn:
    """What one chat's events have opened so far: the turn, the model call, the tools."""

    def __init__(self, session):
        self.s, self.turn, self.call, self.tools, self.err = session, None, None, {}, ""


def on_event(st: "_Turn", ev: dict) -> None:
    """Map one Session event to spans and metrics. Called for every event; cheap when nothing applies."""
    t = ev.get("type")
    s = st.s
    base = {"meshpool.session": s.id, "meshpool.harness": (getattr(s, "harness", None) or {}).get("id", "")}
    if t == "user" and not ev.get("steer"):
        if st.turn:
            st.turn.end(True)
        st.err = ""
        a = dict(base, **{"meshpool.kind": getattr(s, "kind", "")})
        if content_on():
            a["meshpool.prompt"] = _text(ev.get("text"))
        st.turn = start("meshpool.turn", a)
    elif t == "model_start":
        model = ""
        try:
            model = str(s.agent.current_model() if hasattr(s.agent, "current_model") else getattr(s.agent, "model", "") or "")
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "telemetry.on_event")
        st.call = start("meshpool.model_call", {"gen_ai.request.model": model}, st.turn)
    elif t == "model_end" and st.call:
        st.call.end(True)
        st.call = None
    elif t == "usage":
        model = ev.get("model") or ""
        for kind in ("in", "cached", "out"):
            counter("gen_ai.client.token.usage", int(ev.get(kind) or 0),
                    {"gen_ai.token.type": kind, "gen_ai.request.model": model, "meshpool.aux": bool(ev.get("aux"))})
        counter("meshpool.model.calls", int(ev.get("calls") or 1), {"gen_ai.request.model": model})
    elif t == "tool_start":
        a = {"tool.name": ev.get("name", ""), "meshpool.mcp": bool(ev.get("mcp"))}
        if content_on():
            a["meshpool.tool.args"] = _text(ev.get("summary"))
        st.tools[ev.get("id")] = start("meshpool.tool", a, st.turn)
    elif t == "tool_end":
        sp = st.tools.pop(ev.get("id"), None)
        counter("meshpool.tool.calls", 1, {"tool.name": ev.get("name", ""), "ok": bool(ev.get("ok"))})
        if sp:
            sp.attrs["ok"] = bool(ev.get("ok"))
            sp.end(bool(ev.get("ok")), denied=bool(ev.get("denied")))
    elif t == "assistant" and st.turn and content_on():
        st.turn.attrs["meshpool.reply"] = _text(ev.get("text"))
    elif t == "task_receipt":
        if isinstance(ev.get("cost"), (int, float)):
            counter("meshpool.cost.usd", float(ev["cost"]), {"gen_ai.request.model": str(ev.get("model") or "")})
    elif t == "error":
        st.err = "error"
    elif t in ("turn_end", "interrupted") and (t == "turn_end" or not ev.get("restarted")):
        if st.call:
            st.call.end(False)
            st.call = None
        for sp in st.tools.values():
            if sp:
                sp.end(False)
        st.tools.clear()
        if st.turn:
            st.turn.end(not st.err and t != "interrupted", **({"meshpool.interrupted": True} if t == "interrupted" else {}))
            st.turn = None


def listener(session):
    """The callable Session.__init__ adds to its listeners, or None while telemetry is off (OpenTelemetry, and the
    opt-in crash and health reports below)."""
    health = _health_listener() if crash_enabled() else None
    if not enabled():
        return health
    st = _Turn(session)

    def fn(ev: dict) -> None:
        try:
            on_event(st, ev)
        except Exception as _e:  # noqa: BLE001 - telemetry never touches a turn
            swallowed(_e, "telemetry.listener.fn")
        if health:
            health(ev)
    return fn


# ---------- crash reports and daily health (opt-in) ---------------------------------------------------------------------
# Off unless MH_CRASH_REPORTS=1 (or a machine-wide policy sets crash_reports: true) AND MH_CRASH_ENDPOINT is an https
# address. A policy with crash_reports: false keeps it off whatever the setting says. Only the keys below go out, and
# every string is checked against a pattern, so no prompt, file name, file content or reply can ride along.
CRASH_KEYS = frozenset({"event", "version", "os", "error_code", "feature", "day", "features", "error_codes",
                        "latency_ms", "count"})
_CODE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,63}$")             # an error class name or a code: OSError, E_TIMEOUT
_FEATURE = re.compile(r"^[a-z][a-z0-9_]{0,47}$")                   # a built-in tool or feature name: read_file
_VERSION = re.compile(r"^[0-9A-Za-z.+-]{1,32}$")
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
OS_NAMES = ("darwin", "win32", "linux", "other")
_HEALTH: dict = {"day": "", "features": set(), "errors": {}, "lat": []}
_HLOCK = threading.Lock()


def _setting(name: str) -> str:
    v = os.environ.get(name)
    if v is None:
        try:
            from meshpool_harness import config as C
            v = C.read().get(name)
        except Exception:  # noqa: BLE001
            v = None
    return str(v or "").strip()


def crash_endpoint() -> str:
    e = _setting("MH_CRASH_ENDPOINT")
    return e if e.lower().startswith("https://") else ""


def crash_enabled() -> bool:
    try:
        from meshpool_harness import policy as POL
        p = POL.get("crash_reports")
    except Exception:  # noqa: BLE001
        p = False
    on = p if isinstance(p, bool) else _setting("MH_CRASH_REPORTS").lower() in ("1", "true", "yes", "on")
    return bool(on) and bool(crash_endpoint())


def _os() -> str:
    import sys
    return sys.platform if sys.platform in OS_NAMES else "other"


def _version() -> str:
    try:
        from meshpool_harness import __version__ as ver
    except Exception:  # noqa: BLE001
        ver = ""
    return ver if _VERSION.match(ver or "") else "unknown"


def sanitize(doc: dict) -> dict:
    """Only allow-listed keys, each value of its own shape. Anything else is dropped, never cut and kept."""
    out: dict = {}
    for k, v in (doc or {}).items():
        if k not in CRASH_KEYS:
            continue
        if k == "event" and v in ("crash", "health"):
            out[k] = v
        elif k == "version" and isinstance(v, str) and _VERSION.match(v):
            out[k] = v
        elif k == "os" and v in OS_NAMES:
            out[k] = v
        elif k == "day" and isinstance(v, str) and _DAY.match(v):
            out[k] = v
        elif k == "error_code" and isinstance(v, str) and _CODE.match(v):
            out[k] = v
        elif k == "feature" and isinstance(v, str) and _FEATURE.match(v):
            out[k] = v
        elif k == "features" and isinstance(v, (list, tuple, set)):
            out[k] = sorted({x for x in v if isinstance(x, str) and _FEATURE.match(x) and "__" not in x})[:100]
        elif k == "error_codes" and isinstance(v, dict):
            out[k] = {c: int(n) for c, n in list(v.items())[:50]
                      if isinstance(c, str) and _CODE.match(c) and isinstance(n, int) and not isinstance(n, bool)}
        elif k == "latency_ms" and isinstance(v, dict):
            out[k] = {s: int(n) for s, n in v.items() if s in ("p50", "p90", "max") and isinstance(n, (int, float))
                      and not isinstance(n, bool)}
        elif k == "count" and isinstance(v, int) and not isinstance(v, bool):
            out[k] = v
    return out


def crash_event(exc: BaseException, feature: str = "") -> dict:
    return sanitize({"event": "crash", "version": _version(), "os": _os(), "error_code": type(exc).__name__,
                     "feature": feature})


def _send_crash(doc: dict) -> None:
    def go():
        try:
            req = urllib.request.Request(crash_endpoint(), data=json.dumps(sanitize(doc)).encode(), method="POST",
                                         headers={"Content-Type": "application/json", "User-Agent": "meshpool"})
            urllib.request.urlopen(req, timeout=5).read()
        except Exception as _e:  # noqa: BLE001 - a report that cannot go out is dropped
            swallowed(_e, "telemetry._send_crash.go")
    threading.Thread(target=go, name="meshpool-crash", daemon=True).start()


def capture_crash(exc: BaseException, feature: str = "") -> bool:
    """Send one crash report when the user (or their organization) turned crash reports on. True when sent."""
    try:
        note_error(type(exc).__name__)
        if not crash_enabled():
            return False
        _send_crash(crash_event(exc, feature))
        return True
    except Exception:  # noqa: BLE001 - reporting a crash never causes one
        return False


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def _builtin_tools() -> frozenset:
    """meshpool's own tool names. Only these are counted, so a connector's (MCP) tool name never leaves the computer."""
    try:
        from meshpool_harness.agent import core as A
        from meshpool_harness.core import tools as TL
        return frozenset(TL.SCHEMAS) | frozenset(A.BUILTIN) | frozenset(A.WORK_TOOLS) | frozenset(A.PLAN_TOOLS) \
            | frozenset(A.LEAN_WORK_TOOLS) | frozenset(A.READ_ONLY)
    except Exception:  # noqa: BLE001 - no list, no names
        return frozenset()


def note_feature(name: str) -> None:
    if isinstance(name, str) and _FEATURE.match(name) and "__" not in name and name in _builtin_tools():
        with _HLOCK:
            if len(_HEALTH["features"]) < 200:
                _HEALTH["features"].add(name)


def note_error(code: str) -> None:
    if isinstance(code, str) and _CODE.match(code):
        with _HLOCK:
            if code in _HEALTH["errors"] or len(_HEALTH["errors"]) < 50:
                _HEALTH["errors"][code] = _HEALTH["errors"].get(code, 0) + 1


def note_latency(ms: float) -> None:
    with _HLOCK:
        if len(_HEALTH["lat"]) < 5000:
            _HEALTH["lat"].append(max(0, int(ms)))


def health_event(day: str | None = None) -> dict:
    with _HLOCK:
        lat = sorted(_HEALTH["lat"])
        feats, errs = set(_HEALTH["features"]), dict(_HEALTH["errors"])
    lm = {}
    if lat:
        lm = {"p50": lat[len(lat) // 2], "p90": lat[min(len(lat) - 1, int(len(lat) * 0.9))], "max": lat[-1]}
    return sanitize({"event": "health", "version": _version(), "os": _os(), "day": day or _today(),
                     "features": feats, "error_codes": errs, "latency_ms": lm, "count": len(lat)})


def _health_file():
    from meshpool_harness import config as C
    return C.home() / "health-sent.json"


def maybe_send_health() -> bool:
    """At most one health summary a day: the day's features, error codes and model speed. True when sent."""
    try:
        if not crash_enabled():
            return False
        f, today = _health_file(), _today()
        try:
            last = json.loads(f.read_text(encoding="utf-8")).get("day", "")
        except (OSError, ValueError):
            last = ""
        if last == today:
            return False
        doc = health_event(today)
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps({"day": today}), encoding="utf-8")
        with _HLOCK:
            _HEALTH.update(features=set(), errors={}, lat=[])
        _send_crash(doc)
        return True
    except Exception:  # noqa: BLE001
        return False


def _health_listener():
    """A Session listener that notes built-in tool names, error codes and model latency; never text."""
    start = [0.0]

    def fn(ev: dict) -> None:
        try:
            t = ev.get("type")
            if t == "model_start":
                start[0] = time.time()
            elif t == "model_end" and start[0]:
                note_latency((time.time() - start[0]) * 1000)
                start[0] = 0.0
            elif t == "tool_start" and not ev.get("mcp"):
                note_feature(str(ev.get("name") or ""))
            elif t == "error":
                note_error(str(ev.get("code") or "error"))
            elif t == "turn_end":
                maybe_send_health()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "telemetry._health_listener.fn")
    return fn
