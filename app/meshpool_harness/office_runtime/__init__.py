"""The only way into LibreOffice. Every conversion, render and recalculation in meshpool goes through this package;
nothing else starts soffice (tests/test_office_single_owner.py fails on any other module that runs it).

Which LibreOffice, first hit wins:
  1. MH_SOFFICE (or SOFFICE, the same thing under the name other tools use): path to the soffice executable.
  2. the bundled copy      <app>/vendor/libreoffice (packaging/build_all.py puts it there from the pinned release).
  3. the system copy       PATH, /Applications, Program Files. Only outside the packaged app: the installed app never
                           uses a LibreOffice the customer happens to have.

How it runs (see broker.py, engine.py, profile.py, cache.py):
- one LibreOffice per app session, owned by a small broker process that every meshpool process talks to; where the
  broker cannot be reached (a sandbox), the calling process runs the same engine itself;
- one pre-started, versioned profile (bundled fonts, Segoe UI drawn as Selawik, recalculate on load, no recovery);
- one bounded queue, with the time spent waiting reported apart from the conversion time;
- a cache keyed by the input's content, the target and the profile;
- a hang or crash kills the whole process tree, restarts LibreOffice once and tries once more;
- counters per job (MH_OFFICE_JOB): launches, conversions, cache hits, queue and conversion time (job_stats, write_qa).

API: available(), status(), convert(), render_pdf(), recalc(), job_stats(), write_qa(), shutdown().
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

VERSION = "26.2.7"          # the release packaging/bundled_tools.py bundles (tests/test_bundled_tools.py keeps them equal)
_EXE = {"darwin": "LibreOffice.app/Contents/MacOS/soffice", "win32": "program/soffice.exe", "linux": "program/soffice"}


def is_packaged() -> bool:
    """True inside the installed app (Meshpool.app, the Windows install, or any frozen build)."""
    if getattr(sys, "frozen", False):
        return True
    from meshpool_harness import config
    return config.packaged()


def bundled_dir() -> Path:
    from meshpool_harness import config
    return config.APP / "vendor" / "libreoffice"


def _bundled_exe() -> str | None:
    rel = _EXE.get(sys.platform)
    if rel:
        p = bundled_dir() / rel
        if p.is_file():
            return str(p)
    return None


def _system_copy() -> str | None:
    # past meshpool's own `soffice` for the agents (it is first on PATH and runs this very function)
    path = os.pathsep.join(d for d in os.environ.get("PATH", "").split(os.pathsep)
                           if d and not _launcher(os.path.join(d, "soffice")))
    hit = shutil.which("soffice", path=path) or shutil.which("libreoffice", path=path)
    if hit:
        return hit
    cands: list[Path] = []
    if os.name == "nt":
        for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files"):
            if base:
                cands.append(Path(base) / "LibreOffice" / "program" / "soffice.exe")
    elif sys.platform == "darwin":
        cands.append(Path("/Applications/LibreOffice.app/Contents/MacOS/soffice"))
    return next((str(c) for c in cands if c.exists()), None)


def _launcher(path: str) -> bool:
    """meshpool's own `soffice` program for the agents (config.office_launcher_dir), not a LibreOffice."""
    try:
        return Path(path).resolve().parent.name == "office-bin" and "meshpool" in Path(path).read_text(
            encoding="utf-8", errors="replace")[:400]
    except OSError:
        return False


def resolve() -> tuple[str | None, str]:
    """(path, source). source is MH_SOFFICE, SOFFICE, bundled, system (outside the packaged app only), or "" when
    there is none."""
    for var in ("MH_SOFFICE", "SOFFICE"):
        override = os.environ.get(var)
        if override and Path(override).is_file():
            return override, var
    hit = _bundled_exe()
    if hit:
        from meshpool_harness.office_runtime import proc as lo_run
        lo_run.mac_gate(hit)       # macOS: a download's quarantine flag taken off the bundled copy, once per process
        return hit, "bundled"
    if not is_packaged():
        hit = _system_copy()
        if hit:
            return hit, "system"
    return None, ""


def find_soffice() -> str | None:
    return resolve()[0]


def describe() -> dict:
    """For the doctor row: {path, source, note}."""
    path, source = resolve()
    if path:
        note = {"bundled": "the copy that ships with meshpool", "MH_SOFFICE": "set by MH_SOFFICE",
                "SOFFICE": "set by SOFFICE", "system": "installed on this computer (source checkout)"}.get(source, source)
        from meshpool_harness.office_runtime import proc as lo_run
        note = lo_run.blocked_reason(path) or note
        return {"path": path, "source": source, "note": note}
    if is_packaged():
        return {"path": None, "source": "", "note": "missing from this install (meshpool never uses a LibreOffice "
                "installed on your computer); reinstall meshpool"}
    return {"path": None, "source": "", "note": "not found: install LibreOffice (https://www.libreoffice.org/download/) "
            "or set MH_SOFFICE to its soffice program"}


def missing_reason() -> str:
    return describe()["note"]


def unavailable_reason() -> str:
    """Why Meshpool has no LibreOffice to run, in words a user can trust; "" when it has one. Says "not installed"
    only when no soffice exists on this computer at all: a system copy Meshpool deliberately leaves alone (the
    packaged app never uses it) is named as such."""
    if find_soffice():
        return ""
    if is_packaged() and _system_copy():
        return ("meshpool's bundled LibreOffice is not available; meshpool does not use the LibreOffice installed "
                "on this computer")
    return "LibreOffice is not installed"


class Unavailable(RuntimeError):
    """Raised where a LibreOffice run is needed and Meshpool has none to use. The message carries the real reason."""

    def __init__(self):
        why = unavailable_reason() or "LibreOffice is not available"
        super().__init__(why if "bundled" in why else f"{why} ({missing_reason()})")


def is_unavailable(exc: BaseException) -> bool:
    """True for "no LibreOffice to run" (Unavailable, or the older "not installed" RuntimeError text), as opposed to
    a run that started and failed."""
    return isinstance(exc, Unavailable) or (isinstance(exc, RuntimeError) and "not installed" in str(exc))


# ================================================================================================== the API
import threading as _threading
import time as _time

_LOCAL: dict = {}                 # exe -> engine.Engine, when this process works without the broker
_LOCAL_LOCK = _threading.Lock()
_LOCAL_JOBS: dict = {}            # job -> counters for work done here (no broker)
_BROKER_DOWN_UNTIL = [0.0]


from meshpool_harness.office_runtime.engine import ConvertFailed  # noqa: E402,F401  (a CalledProcessError)


def available() -> bool:
    """A LibreOffice meshpool may run exists (value checks can run)."""
    return bool(find_soffice())


def broker_enabled() -> bool:
    """The shared broker is used (MH_OFFICE_BROKER=0 keeps every conversion inside the calling process)."""
    return os.environ.get("MH_OFFICE_BROKER", "1") != "0"


def current_job() -> str:
    """The job conversions are counted under: MH_OFFICE_JOB, else this process (one `meshpool run` is one job), so a
    job's counters never include another process's conversions on the shared broker."""
    return os.environ.get("MH_OFFICE_JOB", "") or f"pid-{os.getpid()}"


def _apps() -> list:
    pids = [os.getpid()]
    for var in ("MH_APP_PID",):
        try:
            pids.append(int(os.environ.get(var, "0")))
        except ValueError:
            pass
    return [p for p in dict.fromkeys(pids) if p > 0]


def _count_local(job: str, **add) -> None:
    j = _LOCAL_JOBS.setdefault(job, {"launches": 0, "conversions": 0, "cache_hits": 0, "failures": 0,
                                     "queue_s": 0.0, "convert_s": 0.0})
    for k, v in add.items():
        j[k] = round(j[k] + v, 3) if isinstance(v, float) else j[k] + v


def _convert_here(exe: str, src: str, to: str, out_dir: str, timeout: float, recalc: bool, infilter: str,
                  job: str) -> Path:
    from meshpool_harness.office_runtime import cache, engine as E, profile as P
    dest = Path(out_dir) / (Path(src).stem + "." + str(to).split(":", 1)[0])
    k = cache.key(src, to, P.profile_id(exe), recalc, infilter)
    if cache.get(k, to, dest):
        _count_local(job, cache_hits=1)
        return dest
    t0 = _time.monotonic()
    with _LOCAL_LOCK:
        waited = _time.monotonic() - t0
        if cache.get(k, to, dest):                          # another thread made it while this one waited
            _count_local(job, cache_hits=1, queue_s=waited)
            return dest
        eng = _LOCAL.get(exe)
        if eng is None:
            eng = _LOCAL[exe] = E.Engine(exe)
        before = eng.launches
        t1 = _time.monotonic()
        try:
            made = eng.convert(src, to, out_dir, timeout, recalc, infilter)
        except E.Failed as e:
            _count_local(job, failures=1, launches=eng.launches - before, queue_s=waited,
                         convert_s=_time.monotonic() - t1)
            raise ConvertFailed(f"LibreOffice could not convert {Path(src).name}: {e}") from None
        _count_local(job, conversions=1, launches=eng.launches - before, queue_s=waited,
                     convert_s=_time.monotonic() - t1)
    cache.put(k, to, made)
    return made


def convert(src, to: str, out_dir, *, timeout: float = 240, recalc: bool = False, infilter: str = "",
            job: str | None = None, exe: str | None = None) -> Path:
    """Convert src as `soffice --convert-to <to> --outdir <out_dir>` would and return the file written
    (out_dir/<stem>.<ext>). recalc=True recalculates every formula before saving (workbooks). Raises Unavailable when
    there is no LibreOffice, ConvertFailed when it could not make the file. exe: a LibreOffice other than the one
    resolve() finds (only for callers that were handed one)."""
    exe = exe or find_soffice()
    if not exe:
        raise Unavailable()
    src, out_dir = os.path.abspath(str(src)), os.path.abspath(str(out_dir))
    if not os.path.isfile(src):
        raise ConvertFailed(f"LibreOffice could not convert {Path(src).name}: there is no such file")
    job = current_job() if job is None else job
    if broker_enabled() and _time.time() >= _BROKER_DOWN_UNTIL[0]:
        from meshpool_harness.office_runtime import broker
        payload = {"op": "convert", "exe": exe, "src": src, "to": to, "out_dir": out_dir, "timeout": timeout,
                   "recalc": bool(recalc), "infilter": infilter or "", "job": job, "apps": _apps(),
                   "wait_s": 900}
        end = _time.monotonic() + 900 + timeout
        try:
            while True:
                rep = broker.request(payload, timeout=timeout + 900)
                if rep.get("kind") != "busy" or _time.monotonic() > end:
                    break
                _time.sleep(0.5)
        except broker.Unreachable:
            _BROKER_DOWN_UNTIL[0] = _time.time() + 60          # work here for a minute, then try the broker again
        else:
            if rep.get("ok"):
                return Path(rep["path"])
            raise ConvertFailed(f"LibreOffice could not convert {Path(src).name}: {rep.get('error')}")
    return _convert_here(exe, src, to, out_dir, timeout, bool(recalc), infilter or "", job)


def render_pdf(src, out_dir=None, *, timeout: float = 240) -> Path:
    """A PDF of a deck, document or workbook (next to it unless out_dir is given)."""
    return convert(src, "pdf", out_dir or Path(src).parent, timeout=timeout)


def recalc(xlsx, out_dir, *, timeout: float = 240) -> Path:
    """The workbook with every formula recalculated by LibreOffice and its computed values saved, in out_dir."""
    return convert(xlsx, "xlsx:Calc MS Excel 2007 XML", out_dir, timeout=timeout, recalc=True)


def job_stats(job: str | None = None) -> dict:
    """Counters for one job (default: MH_OFFICE_JOB): launches, conversions, cache_hits, failures, queue_s,
    convert_s; the broker's and this process's own added together."""
    job = current_job() if job is None else job
    out = {"launches": 0, "conversions": 0, "cache_hits": 0, "failures": 0, "queue_s": 0.0, "convert_s": 0.0}
    parts = [_LOCAL_JOBS.get(job, {})]
    if broker_enabled():
        from meshpool_harness.office_runtime import broker
        info = broker.running()
        if info:
            try:
                parts.append(broker._call(info, {"op": "stats", "job": job}, 5.0).get("jobs") or {})
            except (OSError, ValueError):
                pass
    for p in parts:
        for k, v in p.items():
            if k in out:
                out[k] = round(out[k] + v, 3) if isinstance(v, float) else out[k] + v
    return out


def write_qa(qa_path, job: str | None = None) -> dict:
    """Put job_stats() under "office" in a qa.json (created when missing). Returns the counters."""
    import json
    stats = job_stats(job)
    p = Path(qa_path)
    try:
        data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    data["office"] = stats
    try:
        p.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except OSError:
        pass
    return stats


def status() -> dict:
    """For the doctor and the tests: which LibreOffice, the broker (if running) and this process's engines."""
    d = describe()
    out = {"soffice": d, "broker": None, "local": [e.stats() for e in _LOCAL.values()]}
    if broker_enabled():
        from meshpool_harness.office_runtime import broker
        info = broker.running()
        if info:
            try:
                out["broker"] = broker._call(info, {"op": "stats"}, 5.0)
            except (OSError, ValueError):
                pass
    return out


def shutdown() -> None:
    """Stop the LibreOffice this process runs itself (not the shared broker: other processes use it)."""
    for e in list(_LOCAL.values()):
        e.close()
    _LOCAL.clear()


def stop_broker() -> bool:
    """Stop the shared broker and its LibreOffice now (the app is quitting)."""
    from meshpool_harness.office_runtime import broker
    return broker.stop()


import atexit as _atexit  # noqa: E402
_atexit.register(shutdown)
