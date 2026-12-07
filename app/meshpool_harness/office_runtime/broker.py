"""The office broker: one small process per app session (per MESHPOOL_HOME) that owns the only LibreOffice and the
only queue. Every meshpool process (the app, engine jobs, check scripts, MCP servers) sends it conversions.

- Started detached by the first caller: `python -m meshpool_harness.office_runtime serve`.
- Listens on 127.0.0.1, on a port the OS picks. The port and a random token are in <home>/office/broker.json, readable
  only by the user (0600 on POSIX; under the user's own data folder on Windows). A request without the token is
  dropped.
- broker.lock is held for the broker's whole life: a second broker sees it and exits, and a lock left by a broker
  that crashed is free again (the OS drops it with the process), so a stale broker.json is simply replaced.
- One queue, bounded (MH_OFFICE_QUEUE, default 64); one conversion at a time. The same input asked for twice while it
  is being converted is converted once (single flight); the second caller gets a copy.
- Each answer reports the time spent waiting in the queue separately from the conversion itself, and the broker keeps
  counters per job (MH_OFFICE_JOB of the caller).
- Exits after MH_OFFICE_IDLE_S without work (default 300), once every app process that used it has gone, and on
  SIGTERM/SIGINT/SIGHUP. LibreOffice goes with it (whole process tree). The LibreOffice processes it runs are written to
  broker.json, and the next broker kills any left over by one that was killed itself.

Wire format: one JSON line per connection each way.
"""
from __future__ import annotations

import json
import os
import queue
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

PROTOCOL = 1


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def base() -> Path:
    from meshpool_harness.office_runtime import profile
    return profile.root()


def info_path() -> Path:
    return base() / "broker.json"


def read_info() -> dict | None:
    try:
        return json.loads(info_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write_private(path: Path, data: dict) -> None:
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, path)


def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        k = ctypes.windll.kernel32                              # type: ignore[attr-defined]
        h = k.OpenProcess(0x1000, False, int(pid))             # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return False
        try:
            code = ctypes.c_ulong()
            return bool(k.GetExitCodeProcess(h, ctypes.byref(code))) and code.value == 259   # STILL_ACTIVE
        finally:
            k.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:                                                         # a zombie child of ours is not alive
        with open(f"/proc/{pid}/stat", encoding="ascii", errors="replace") as fh:
            return fh.read().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return True


def _started(pid: int) -> float | None:
    """When the process started (seconds since the epoch), or None when it cannot be told."""
    try:
        import psutil
        return round(psutil.Process(pid).create_time(), 2)
    except Exception:  # noqa: BLE001 - no psutil, or the process is gone
        return None


def still_ours(pid: int, started: float | None) -> bool:
    """pid is still the LibreOffice an earlier broker wrote down: a LibreOffice process, started when it was then.
    After a restart, or a long while, the number can belong to anything else (a shell, the app itself), and killing
    its process group would take that down."""
    if not pid_alive(pid):
        return False
    try:
        import psutil
        p = psutil.Process(pid)
        if started is not None and abs(p.create_time() - float(started)) > 1.0:
            return False
        cmd = p.cmdline()
        names = (p.name() + " " + (Path(cmd[0]).name if cmd else "")).lower()
    except ImportError:
        if not sys.platform.startswith("linux"):
            return False                                     # cannot tell: leave it alone
        try:
            names = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")[0].decode(errors="replace").lower()
        except OSError:
            return False
    except Exception:  # noqa: BLE001 - gone, or not ours to read
        return False
    return "soffice" in names or "oosplash" in names


def _kill_group(pid: int) -> None:
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=15)
        else:
            os.killpg(pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass


# ---------------------------------------------------------------------------------------------------- server
class _Job:
    def __init__(self, req: dict):
        self.req = req
        self.done = threading.Event()
        self.result: dict = {}
        self.queued = time.monotonic()


class Server:
    def __init__(self, idle_s: float | None = None):
        self.idle_s = idle_s if idle_s is not None else _num("MH_OFFICE_IDLE_S", 300)
        self.qmax = int(_num("MH_OFFICE_QUEUE", 64))
        self.q: queue.Queue = queue.Queue(maxsize=self.qmax)
        self.engines: dict = {}
        self.inflight: dict = {}
        self.jobs: dict = {}
        self.apps: set = set()
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.last = time.monotonic()
        self.busy = False
        self.token = secrets.token_hex(32)
        self.sock: socket.socket | None = None
        self.info: dict = {}

    # ------------------------------------------------------------------ life
    def run(self) -> int:
        from meshpool_harness.office_runtime import locks
        d = base()
        d.mkdir(parents=True, exist_ok=True)
        me = locks.Lock(d / "broker.lock")
        if not me.acquire(blocking=False):
            return 0                                             # another broker serves this home
        try:
            self._clean_stale()
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.bind(("127.0.0.1", 0))
            self.sock.listen(64)
            self.sock.settimeout(1.0)
            self.info = {"protocol": PROTOCOL, "pid": os.getpid(), "port": self.sock.getsockname()[1],
                         "token": self.token, "started": time.time(), "lo_pids": []}
            _write_private(info_path(), self.info)
            for sig in ("SIGTERM", "SIGINT", "SIGHUP", "SIGBREAK"):
                if hasattr(signal, sig):
                    try:
                        signal.signal(getattr(signal, sig), lambda *_: self.stop.set())
                    except (ValueError, OSError):
                        pass
            threading.Thread(target=self._work, daemon=True, name="office-broker-worker").start()
            threading.Thread(target=self._watch, daemon=True, name="office-broker-watch").start()
            while not self.stop.is_set():
                try:
                    conn, _ = self.sock.accept()
                except socket.timeout:
                    continue
                except OSError:
                    break
                threading.Thread(target=self._serve, args=(conn,), daemon=True).start()
        finally:
            self._shutdown()
            me.release()
        return 0

    def _clean_stale(self) -> None:
        old = read_info()
        if old:
            started = old.get("lo_started") or {}
            for pid in old.get("lo_pids") or []:
                if still_ours(int(pid), started.get(str(pid))):
                    _kill_group(int(pid))
        try:
            info_path().unlink()
        except OSError:
            pass
        import shutil
        for name in ("uno-profile", "oneoff-profile"):
            shutil.rmtree(base() / "broker" / name, ignore_errors=True)

    def _shutdown(self) -> None:
        self.stop.set()
        for eng in list(self.engines.values()):
            eng.close()
        try:
            if self.sock:
                self.sock.close()
        except OSError:
            pass
        cur = read_info()
        if cur and cur.get("pid") == os.getpid():
            try:
                info_path().unlink()
            except OSError:
                pass

    def _watch(self) -> None:
        gone_since = None
        while not self.stop.wait(1.0):
            with self.lock:
                idle = not self.busy and self.q.empty() and not self.inflight
                apps = list(self.apps)
            if idle and time.monotonic() - self.last >= self.idle_s:
                self.stop.set()
                return
            if apps and idle and not any(pid_alive(p) for p in apps):
                gone_since = gone_since or time.monotonic()
                if time.monotonic() - gone_since >= _num("MH_OFFICE_GRACE_S", 5):
                    self.stop.set()                              # every app process that used it has gone
                    return
            else:
                gone_since = None
            self._note_lo_pids()

    def _note_lo_pids(self) -> None:
        pids = []
        for eng in list(self.engines.values()):
            s = eng.uno.session if eng.uno else None
            if s is not None and s.office is not None:
                pids.append(s.office.pid)
        from meshpool_harness.office_runtime import proc
        pids += [p.pid for p in list(proc._LIVE)]
        if pids != self.info.get("lo_pids"):
            self.info["lo_pids"] = pids
            known = self.info.get("lo_started") or {}
            self.info["lo_started"] = {str(p): known.get(str(p)) or _started(p) for p in pids}
            try:
                _write_private(info_path(), self.info)
            except OSError:
                pass

    # ------------------------------------------------------------------ requests
    def _serve(self, conn: socket.socket) -> None:
        with conn:
            try:
                conn.settimeout(30)
                req = json.loads(_readline(conn))
            except (OSError, ValueError):
                return
            if not isinstance(req, dict) or not secrets.compare_digest(str(req.get("token", "")), self.token):
                return
            conn.settimeout(None)
            try:
                rep = self._handle(req)
            except Exception as e:  # noqa: BLE001 - said to the caller, never kills the broker
                rep = {"ok": False, "kind": "failed", "error": f"office broker: {e}"}
            try:
                conn.sendall((json.dumps(rep) + "\n").encode("utf-8"))
            except OSError:
                pass

    def _handle(self, req: dict) -> dict:
        op = req.get("op")
        if op == "ping":
            return {"ok": True, "pid": os.getpid(), "protocol": PROTOCOL}
        if op == "stats":
            return {"ok": True, "jobs": self._stats(req.get("job")), "engines": [e.stats() for e in self.engines.values()],
                    "queue": self.q.qsize(), "pid": os.getpid()}
        if op == "shutdown":
            self.stop.set()
            return {"ok": True}
        if op != "convert":
            return {"ok": False, "kind": "failed", "error": f"unknown request {op!r}"}
        self.last = time.monotonic()
        with self.lock:
            for p in req.get("apps") or []:
                self.apps.add(int(p))
        return self._convert(req)

    def _count(self, job: str, **add) -> None:
        with self.lock:
            j = self.jobs.setdefault(job or "", {"launches": 0, "conversions": 0, "cache_hits": 0, "failures": 0,
                                                 "queue_s": 0.0, "convert_s": 0.0})
            for k, v in add.items():
                j[k] = round(j[k] + v, 3) if isinstance(v, float) else j[k] + v

    def _stats(self, job) -> dict:
        with self.lock:
            if job is None:
                return {k: dict(v) for k, v in self.jobs.items()}
            return dict(self.jobs.get(job, {}))

    def _convert(self, req: dict) -> dict:
        from meshpool_harness.office_runtime import cache, profile
        job = str(req.get("job") or "")
        src, to, out_dir = req["src"], req["to"], req["out_dir"]
        dest = Path(out_dir) / (Path(src).stem + "." + str(to).split(":", 1)[0])
        try:
            k = cache.key(src, to, profile.profile_id(req["exe"]), bool(req.get("recalc")), req.get("infilter", ""))
        except OSError as e:
            return {"ok": False, "kind": "failed", "error": f"cannot read {Path(src).name}: {e}"}
        if cache.get(k, to, dest):
            self._count(job, cache_hits=1)
            return {"ok": True, "path": str(dest), "cached": True, "queue_s": 0.0, "convert_s": 0.0, "launches": 0}
        with self.lock:
            leader = self.inflight.get(k) if cache.enabled() else None
            if leader is None:
                mine = _Job(req)
                mine.key = k
                self.inflight[k] = mine
        if leader is not None:                                   # the same input is being converted: wait for it
            leader.done.wait(float(req.get("wait_s", 900)))
            if leader.result.get("ok") and cache.get(k, to, dest):
                self._count(job, cache_hits=1)
                return {"ok": True, "path": str(dest), "cached": True,
                        "queue_s": round(time.monotonic() - leader.queued, 3), "convert_s": 0.0, "launches": 0}
            return dict(leader.result) if leader.result else {"ok": False, "kind": "failed", "error": "timed out"}
        try:
            self.q.put_nowait(mine)
        except queue.Full:
            with self.lock:
                self.inflight.pop(k, None)
            mine.done.set()
            return {"ok": False, "kind": "busy", "error": "the office queue is full"}
        mine.done.wait()
        return mine.result

    def _work(self) -> None:
        from meshpool_harness.office_runtime import cache, engine as E
        while not self.stop.is_set():
            try:
                job = self.q.get(timeout=0.5)
            except queue.Empty:
                continue
            req = job.req
            started = time.monotonic()
            waited = started - job.queued
            with self.lock:
                self.busy = True
            try:
                eng = self.engines.get(req["exe"])
                if eng is None:
                    eng = self.engines[req["exe"]] = E.Engine(req["exe"], base() / "broker")
                before = eng.launches
                try:
                    made = eng.convert(req["src"], req["to"], req["out_dir"], float(req.get("timeout", 240)),
                                       bool(req.get("recalc")), str(req.get("infilter") or ""))
                    cache.put(job.key, req["to"], made)
                    job.result = {"ok": True, "path": str(made), "cached": False}
                    self._count(req.get("job"), conversions=1)
                except E.Failed as e:
                    job.result = {"ok": False, "kind": "failed", "error": str(e)}
                    self._count(req.get("job"), failures=1)
                launched = eng.launches - before
                spent = time.monotonic() - started
                job.result.update(queue_s=round(waited, 3), convert_s=round(spent, 3), launches=launched)
                self._count(req.get("job"), launches=launched, queue_s=waited, convert_s=spent)
            except Exception as e:  # noqa: BLE001
                job.result = {"ok": False, "kind": "failed", "error": f"office broker: {e}"}
            finally:
                self.last = time.monotonic()
                with self.lock:
                    self.busy = False
                    self.inflight.pop(job.key, None)
                job.done.set()
                self._note_lo_pids()


def _readline(conn: socket.socket, limit: int = 1 << 20) -> str:
    buf = bytearray()
    while b"\n" not in buf:
        chunk = conn.recv(65536)
        if not chunk:
            break
        buf += chunk
        if len(buf) > limit:
            raise ValueError("request too long")
    return buf.split(b"\n", 1)[0].decode("utf-8")


def serve(idle_s: float | None = None) -> int:
    return Server(idle_s).run()


# ---------------------------------------------------------------------------------------------------- client
class Unreachable(RuntimeError):
    """No broker could be reached or started (a sandbox without loopback, a read-only home...)."""


def _call(info: dict, payload: dict, timeout: float) -> dict:
    with socket.create_connection(("127.0.0.1", int(info["port"])), timeout=min(5.0, timeout)) as s:
        s.settimeout(timeout)
        s.sendall((json.dumps({**payload, "token": info["token"]}) + "\n").encode("utf-8"))
        line = _readline(s)
    if not line:
        raise ConnectionError("the office broker closed the connection")
    return json.loads(line)


def _ping(info: dict | None) -> bool:
    if not info or info.get("protocol") != PROTOCOL:
        return False
    try:
        return bool(_call(info, {"op": "ping"}, 2.0).get("ok"))
    except (OSError, ValueError):
        return False


def _spawn() -> None:
    from meshpool_harness.office_runtime import proc
    app = str(Path(__file__).resolve().parents[2])
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([app] + [p for p in env.get("PYTHONPATH", "").split(os.pathsep) if p])
    env.pop("MH_OFFICE_JOB", None)
    py = os.environ.get("MESHPOOL_PYTHON") or sys.executable
    flags = sys.version_info >= (3, 11) and ["-P"] or []
    kw: dict = {}
    if os.name == "nt":
        kw["creationflags"] = 0x00000200 | 0x08000000           # new process group, no window
    else:
        kw["start_new_session"] = True
    d = base()
    d.mkdir(parents=True, exist_ok=True)
    log = open(d / "broker.log", "ab")
    try:
        subprocess.Popen([py, *flags, "-m", "meshpool_harness.office_runtime", "serve"], cwd=str(d), env=env,
                         stdin=subprocess.DEVNULL, stdout=log, stderr=log, close_fds=True, **kw)
    finally:
        log.close()
    _ = proc                                                      # (the broker sets up its own LibreOffice env)


def ensure(start_timeout: float = 30.0) -> dict:
    """The running broker's connection details, starting one if none answers. Raises Unreachable."""
    from meshpool_harness.office_runtime import locks
    info = read_info()
    if _ping(info):
        return info
    try:
        with locks.held(base() / "broker-start.lock", timeout=start_timeout):
            info = read_info()
            if _ping(info):
                return info
            _spawn()
            end = time.monotonic() + start_timeout
            while time.monotonic() < end:
                info = read_info()
                if _ping(info):
                    return info
                time.sleep(0.1)
    except (OSError, TimeoutError) as e:
        raise Unreachable(f"the office broker could not start: {e}") from e
    raise Unreachable("the office broker did not answer")


def request(payload: dict, timeout: float) -> dict:
    """Send one request, starting the broker when needed; a broker that went away is started once more."""
    for attempt in range(2):
        info = ensure()
        try:
            return _call(info, payload, timeout)
        except (OSError, ValueError) as e:
            if attempt:
                raise Unreachable(f"the office broker stopped answering: {e}") from e
    raise Unreachable("the office broker stopped answering")


def running() -> dict | None:
    info = read_info()
    return info if _ping(info) else None


def stop() -> bool:
    info = read_info()
    if not _ping(info):
        return False
    try:
        _call(info, {"op": "shutdown"}, 5.0)
    except (OSError, ValueError):
        return False
    return True
