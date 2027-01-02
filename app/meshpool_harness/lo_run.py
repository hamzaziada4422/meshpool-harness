"""How meshpool runs LibreOffice (office_runtime.py decides which one): the environment it gets, macOS's quarantine
flag on a downloaded app, one-off runs in a process group of their own, and failures said in plain words."""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


# ---------------------------------------------------------------- running it
# Every LibreOffice run (the kept session in lo_session.py, its Python worker, and each one-off `soffice
# --convert-to`) goes through soffice_env() and, for a one-off run, run_soffice(). What differs between a real Mac and
# the CI machine that runs the same app (review of 0.0.23, "LibreOffice keeps failing" on a downloaded app):
# - The app's launcher (packaging/mac/launcher/main.c) sets PYTHONHOME and PYTHONPATH to meshpool's own Python and
#   app folder, and every child inherits them. LibreOffice ships its own Python; pointed at meshpool's, it loads the
#   wrong standard library, packages and sitecustomize. CI runs the app's python3 directly, without the launcher.
# - A GUI start has no LANG or LC_* at all; a terminal (and CI) has one.
# - DYLD_* from a terminal start would load other copies of LibreOffice's libraries.
# - A browser download carries macOS's quarantine flag onto every file of the app (CI copies a disk image it built
#   itself, which has none). The bundled LibreOffice.app is a bundle of its own, signed ad hoc and not notarized, so
#   macOS may block it even after the user allowed meshpool. mac_gate() takes the flag off that copy.
# - The first start after an install is slow while macOS checks the large bundle: a cold run gets one more try.
_PY_VARS = ("PYTHONHOME", "PYTHONPATH", "PYTHONSTARTUP", "PYTHONEXECUTABLE", "PYTHONUSERBASE", "PYTHONPYCACHEPREFIX",
            "PYTHONPLATLIBDIR", "PYTHONSAFEPATH", "PYTHONINSPECT", "__PYVENV_LAUNCHER__", "VIRTUAL_ENV",
            "UserInstallation")
_DROP_PREFIXES = ("DYLD_",)
_DROP = ("LD_PRELOAD",)


def soffice_env(base: dict | None = None) -> dict:
    """The environment for LibreOffice and its Python: this process's, without what points at meshpool's own Python
    (PYTHONHOME, PYTHONPATH ...) or loads other libraries (DYLD_*, LD_PRELOAD). LibreOffice's Python never writes
    bytecode (its folder is inside the signed app), and on a Mac started from Finder, with no locale set at all,
    file names are read as UTF-8."""
    env = dict(os.environ if base is None else base)
    for k in list(env):
        if k in _PY_VARS or k in _DROP or k.startswith(_DROP_PREFIXES):
            env.pop(k, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONNOUSERSITE"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["SAL_USE_VCLPLUGIN"] = "svp"              # LibreOffice's window-less drawing, even for a run without --headless
    if sys.platform == "darwin" and not any(env.get(k) for k in ("LC_ALL", "LC_CTYPE", "LANG")):
        env["LC_CTYPE"] = "UTF-8"
    return env


# ---------------------------------------------------------------- macOS: the quarantine flag of a download
XATTR = "/usr/bin/xattr"
_QUARANTINE = "com.apple.quarantine"
_GATE: dict = {}
_GATE_LOCK = threading.Lock()
TRANSLOCATED = ("macOS runs meshpool from a temporary read-only copy, because it was opened where it was downloaded, "
                "so macOS may stop meshpool's LibreOffice. Move meshpool to the Applications folder, open it from "
                "there, and try again")
BLOCKED = ("macOS may stop meshpool's LibreOffice, because the app was downloaded from the internet and meshpool could "
           "not clear that mark. Drag meshpool to the Applications folder again, open it from there, and try again")


def _app_bundle(exe: str) -> Path | None:
    """The innermost .app around exe (LibreOffice.app for the bundled soffice), or None."""
    for parent in Path(exe).parents:
        if parent.suffix == ".app":
            return parent
    return None


def _quarantined(path: Path) -> bool:
    try:
        r = subprocess.run([XATTR, "-p", _QUARANTINE, str(path)], capture_output=True, timeout=20,
                           stdin=subprocess.DEVNULL, env=soffice_env())
    except (OSError, subprocess.SubprocessError):
        return False
    return r.returncode == 0


def mac_gate(exe: str) -> str:
    """macOS only, once per program and process: when the bundled LibreOffice still carries the quarantine flag of a
    download, take it off (the flag is not part of the signature; the updater does the same to the whole app).
    Returns "" when LibreOffice can start, else the plain reason it cannot (blocked_reason gives it again)."""
    if sys.platform != "darwin" or not exe:
        return ""
    with _GATE_LOCK:
        if exe in _GATE:
            return _GATE[exe]
        app = _app_bundle(exe)
        targets = [p for p in (app, Path(exe)) if p is not None]
        why = ""
        if any(_quarantined(p) for p in targets):
            if "/AppTranslocation/" in str(exe):
                why = TRANSLOCATED
            else:
                try:
                    subprocess.run([XATTR, "-dr", _QUARANTINE, str(app or exe)], capture_output=True, timeout=120,
                                   stdin=subprocess.DEVNULL, env=soffice_env())
                except (OSError, subprocess.SubprocessError):
                    pass
                if any(_quarantined(p) for p in targets):
                    why = BLOCKED
        _GATE[exe] = why
        return why


def blocked_reason(exe: str) -> str:
    """The reason mac_gate found that macOS blocks this LibreOffice, or ""."""
    return _GATE.get(exe, "") if exe else ""


# ---------------------------------------------------------------- launch ledger
# MH_LO_TRACE=<file>: every LibreOffice start (a one-off run here, a kept session's start in lo_session) adds one JSON
# line with the process, its role and the caller that asked for it, so a run's launches can be counted by caller
# (testkit/lo_launches.py). Off unless set; a failure to write never stops the run.
_SKIP = ("lo_run.py", "lo_session.py", "lo_shared.py", "soffice_cli.py", f"forge{os.sep}common.py", "contextlib.py",
         "threading.py")


def _caller() -> str:
    import traceback
    frames = [f for f in traceback.extract_stack()[:-3] if not f.filename.endswith(_SKIP)]
    out = []
    for f in reversed(frames):
        parts = Path(f.filename).parts
        mod = "/".join(parts[-2:]) if len(parts) > 1 else f.filename
        out.append(f"{mod.removesuffix('.py')}:{f.name}")
        if len(out) == 2:
            break
    return " < ".join(out) or "?"


def _role() -> str:
    argv = [Path(sys.argv[0]).stem] + sys.argv[1:] if sys.argv else ["?"]
    if "--engine" in argv:
        i = argv.index("--engine")
        return f"engine:{argv[i + 1] if i + 1 < len(argv) else '?'}"
    return " ".join(argv)[:60]


def trace(kind: str, cmd=None, pid: int | None = None, **extra) -> None:
    path = os.environ.get("MH_LO_TRACE", "")
    if not path:
        return
    try:
        rec = {"t": round(__import__("time").time(), 3), "kind": kind, "pid": os.getpid(), "child": pid,
               "role": _role(), "caller": _caller(),
               "to": next((str(cmd[i + 1]) for i, a in enumerate(cmd or []) if a == "--convert-to"
                           and i + 1 < len(cmd)), ""), **extra}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001, S110 - the ledger is for measurement only
        pass


class _Peak:
    """With MH_LO_TRACE set: the largest memory (RSS, MB) a LibreOffice run and every process it started held at once,
    sampled every PEAK_EVERY_S, for the exit line of the ledger (testkit/lo_soak.py reads it)."""
    PEAK_EVERY_S = 0.25

    def __init__(self, pid: int):
        self.pid, self.mb, self._stop = pid, 0.0, threading.Event()
        self._t = threading.Thread(target=self._run, daemon=True, name="meshpool-lo-peak")
        self._t.start()

    def _run(self) -> None:
        try:
            import psutil
            root = psutil.Process(self.pid)
        except Exception:  # noqa: BLE001 - gone already, or no psutil
            return
        while not self._stop.is_set():
            try:
                total = sum(p.memory_info().rss for p in [root, *root.children(recursive=True)])
                self.mb = max(self.mb, total / 2 ** 20)
            except Exception:  # noqa: BLE001, S110 - a process ended between the two reads
                pass
            self._stop.wait(self.PEAK_EVERY_S)

    def stop(self) -> float:
        self._stop.set()
        return round(self.mb, 1)


def _profile_of(cmd) -> str:
    for a in cmd or []:
        if str(a).startswith(("-env:UserInstallation=", "--env:UserInstallation=")):
            return str(a).split("=", 1)[1]
    return os.environ.get("UserInstallation", "")


def trace_exit(cmd, pid: int, rc, err: str, seconds: float, peak_mb: float, how: str = "exit") -> None:
    """One ledger line for a LibreOffice run that ended: exit code, the signal that stopped it, the end of what it said,
    wall time, peak memory, its profile, whether it held a slot (gate) and whether it wrote what it was asked to."""
    if not os.environ.get("MH_LO_TRACE"):
        return
    sig = _signal_name(-rc) if isinstance(rc, int) and rc < 0 else ""
    try:
        outs = expected_outputs(cmd)
        wrote = bool(outs) and all(p.is_file() and p.stat().st_mtime >= time.time() - seconds - 2 for p in outs)
    except Exception:  # noqa: BLE001
        wrote = None
    trace(how, [str(c) for c in cmd], pid, rc=rc, signal=sig, seconds=round(seconds, 2), rss_peak_mb=peak_mb,
          stderr=quiet_tail(err), profile=_profile_of(cmd), slot=getattr(_SLOT, "held", None), wrote=wrote,
          inputs=[str(a) for a in cmd[1:] if not str(a).startswith("-")][-2:])


def quiet_tail(text: str, n: int = 600) -> str:
    """The end of what LibreOffice said, without the javaldx lines it prints on every run."""
    lines = [ln for ln in str(text or "").splitlines() if ln.strip() and "javaldx" not in ln
             and "java may not function" not in ln]
    return "\n".join(lines)[-n:]


# ---------------------------------------------------------------- one-off runs
_LIVE: set = set()          # one-off runs in flight: killed with everything they started at exit (kill_live)
_STARTING: list = []        # the threads in start() right now: their LibreOffice runs already and is not listed yet
_LATE: list = []            # signals that arrived during a start of the main thread: acted on once the run is listed
_WARM: set = set()          # programs that started and finished once in this process
_OK: set = set()            # programs that made a file at least once in this process: macOS let them run


def _group_kw() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | 0x08000000}   # no window
    return {"start_new_session": True}


def kill_tree(proc) -> None:
    """End a LibreOffice run and every process it started (soffice starts soffice.bin, which outlives a plain kill)."""
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, timeout=15)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        proc.kill()
    except OSError:
        pass


def kill_live() -> None:
    for pr in list(_LIVE):
        kill_tree(pr)


def start(cmd, one_off: bool = False, **kw) -> subprocess.Popen:
    """Start a LibreOffice process in a group of its own (_group_kw) and watch it; unwatch(proc) once it has ended.
    one_off lists it in _LIVE too. Popen returns a moment after the program began to run. A signal in that moment found
    nothing to kill, this process ended and the LibreOffice stayed (seen on a busy computer), so the guard and the
    signal handlers are up before it, and a signal is held until the run is listed."""
    guard()
    install_signal_handlers()                  # before Popen: until then a signal takes its default action
    me = threading.get_ident()
    pr = None
    try:
        _STARTING.append(me)
        try:
            pr = subprocess.Popen(cmd, **kw)
            if one_off:
                _LIVE.add(pr)
            watch(pr)
        finally:
            _STARTING.remove(me)
            if threading.current_thread() is threading.main_thread():
                _act_on_late()
    except BaseException:                      # KeyboardInterrupt or the app's own exit; the run was killed first
        if pr is not None:
            _LIVE.discard(pr)
            unwatch(pr)
        raise
    return pr


def _act_on_late() -> None:
    """Every signal held during a start takes effect now, also when an earlier one raises."""
    if _LATE:
        try:
            _on_signal(_LATE.pop(0), None)
        finally:
            _act_on_late()


def is_warm(exe: str) -> bool:
    return exe in _WARM


def mark_warm(exe: str) -> None:
    _WARM.add(exe)


# ---------------------------------------------------------------- dying with the process that started it
# A LibreOffice run is in a process group of its own, so kill_tree can end it whole on a timeout. The other side of that:
# when the process that started it dies (SIGKILL from a caller's timeout, a job the app stopped, the app quitting, a
# crash), nothing ends the group, and on a Mac, where the bundled LibreOffice has no headless backend and shows a Dock
# icon even with --headless, it sat in the Dock for good (owner's Mac, Dec 2026). Three things stop that:
# - the guard: one small process per meshpool process, started before its first LibreOffice run. watch() tells it, through
#   a pipe, each process group that starts and ends; when the pipe closes before "done" (this process is gone, however
#   it died), the guard kills the groups still listed. It blocks on the pipe, so it costs no CPU while it waits. The
#   soffice launcher (soffice_cli.py) uses the same guard. On Windows every meshpool process is in a kill-on-close Job
#   Object already (winjob.adopt_app) and each run gets one of its own (winjob.confine).
# - SIGTERM, SIGINT and SIGHUP end the runs in flight first (install_signal_handlers), then take effect as before.
# - at app start, lo_shared.reap stops what an older meshpool, without these, left running (meshpool_profile).
# PR_SET_PDEATHSIG is not used on Linux: it fires when the thread that started the run ends, not the process, and the
# preexec_fn it needs is not safe in a program with threads.
# Called with (pid, started) as each watched LibreOffice starts (True) and ends (False).
WATCHERS: list = []

_GUARD = r"""
import os, signal, sys
r = int(sys.argv[1]); groups = set(); buf = b""
while True:
    try:
        d = os.read(r, 4096)
    except OSError:
        d = b""
    if not d:
        break
    buf += d
    *lines, buf = buf.split(b"\n")
    for line in lines:
        if line == b"done":
            sys.exit(0)
        if line[:1] in (b"+", b"-") and line[1:].isdigit():
            (groups.add if line[:1] == b"+" else groups.discard)(int(line[1:]))
for g in groups:
    try:
        if g > 1:
            os.killpg(g, signal.SIGKILL)
    except OSError:
        pass
"""

_GUARD_STATE: dict = {"tell": None, "pid": 0, "proc": None}
_GUARD_LOCK = threading.RLock()
_GROUPS: set = set()         # process groups this process has told its guard about and not yet taken back
_RESTARTED = [0.0]


def _guard_off() -> bool:
    return os.name != "posix" or bool(os.environ.get("MH_SOFFICE_NO_GUARD")) or not sys.executable


def _start_guard():
    """Start a guard for this process; returns its tell function, or None when it cannot start."""
    try:
        r, w = os.pipe()                       # not inherited by anything else this process starts (PEP 446)
    except OSError as _e:
        swallowed(_e, "lo_run._start_guard")
        return None
    try:
        proc = subprocess.Popen([sys.executable, "-I", "-c", _GUARD, str(r), f"launcher={os.getpid()}"],
                                pass_fds=(r,), start_new_session=True, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (OSError, ValueError) as _e:
        os.close(w)
        swallowed(_e, "lo_run._start_guard")
        return None
    finally:
        os.close(r)

    def tell(pid, started: bool) -> None:
        if pid is None:                        # this process is ending normally: the guard just exits
            text = b"done\n"
        else:
            text = (b"+" if started else b"-") + str(int(pid)).encode() + b"\n"
        try:
            os.write(w, text)
        except OSError:
            if pid is not None and started:    # the guard is gone (killed on its own): a new one, told everything
                _restart_guard(tell)
    tell.fd = w
    _GUARD_STATE.update(tell=tell, pid=os.getpid(), proc=proc)
    return tell


def _drop_guard(tell) -> None:
    with contextlib.suppress(ValueError):
        WATCHERS.remove(tell)
    with contextlib.suppress(OSError, AttributeError):
        os.close(tell.fd)
    if _GUARD_STATE["tell"] is tell:
        _GUARD_STATE.update(tell=None, pid=0, proc=None)


def _restart_guard(old) -> None:
    with _GUARD_LOCK:
        if _GUARD_STATE["tell"] is not old:
            return
        _drop_guard(old)
        if time.time() - _RESTARTED[0] < 10:   # one that dies at once (it cannot start here) is not started forever
            return
        _RESTARTED[0] = time.time()
        new = guard()
        if new is not None:
            for g in list(_GROUPS):
                new(g, True)


def guard():
    """This process's guard (POSIX): started once, on first use, and put in WATCHERS. Returns its tell(pid, started)
    function (tell(None, False) says "done": the guard exits without killing anything), or None when there is none
    (Windows, MH_SOFFICE_NO_GUARD set, or it could not start)."""
    if _guard_off():
        return None
    with _GUARD_LOCK:
        if _GUARD_STATE["tell"] is not None and _GUARD_STATE["pid"] == os.getpid():
            return _GUARD_STATE["tell"]
        tell = _start_guard()
        if tell is not None:
            WATCHERS.append(tell)
        return tell


def guard_done() -> None:
    """This process ends normally with nothing left to guard (the soffice launcher, at its end): the guard exits."""
    with _GUARD_LOCK:
        tell = _GUARD_STATE["tell"]
        if tell is None or _GUARD_STATE["pid"] != os.getpid():
            return
        tell(None, False)
        _drop_guard(tell)


def _after_fork() -> None:
    # a forked child must not hold the parent's pipe open (the parent's guard would wait for the child too) nor tell
    # that guard about its own runs: it starts a guard of its own when it needs one
    tell = _GUARD_STATE["tell"]
    _GUARD_STATE.update(tell=None, pid=0, proc=None)
    _GROUPS.clear()
    _STARTING.clear()                          # the parent's other threads are not in the child
    _LATE.clear()
    if tell is not None:
        with contextlib.suppress(ValueError):
            WATCHERS.remove(tell)
        with contextlib.suppress(OSError, AttributeError):
            os.close(tell.fd)


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_after_fork)


def _watch(pid: int, started: bool) -> None:
    if started:
        _GROUPS.add(pid)
        guard()                                # the first run of this process starts its guard
        install_signal_handlers()              # from the main thread only; elsewhere it does nothing
    else:
        _GROUPS.discard(pid)
    for w in list(WATCHERS):
        try:
            w(pid, started)
        except Exception as _e:  # noqa: BLE001 - a watcher never stops a run
            swallowed(_e, "lo_run._watch")


def watch(proc) -> None:
    """A LibreOffice process (or a program that starts one, such as the soffice launcher) that this process started in
    a process group of its own (_group_kw): it dies with this process, however this process ends. unwatch(proc) once
    it has ended. Never raises."""
    pid = getattr(proc, "pid", None)
    if not isinstance(pid, int) or pid <= 1:
        return
    if os.name == "nt":
        try:
            from meshpool_harness import winjob
            winjob.confine(proc, cap=0)        # a kill-on-close job of its own, no memory ceiling
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "lo_run.watch")
        return
    _watch(pid, True)


def unwatch(proc) -> None:
    pid = getattr(proc, "pid", None)
    if os.name != "nt" and isinstance(pid, int) and pid > 1:
        _watch(pid, False)


def watched_run(cmd, timeout: float | None = None, *, input=None, capture_output: bool = False, check: bool = False,
                **kw) -> subprocess.CompletedProcess:
    """subprocess.run for a command that starts LibreOffice outside run_soffice (the office kits' own soffice calls):
    in a process group of its own, watched (it dies with this process), ended whole on a timeout, on any error here
    and by kill_live. Raises subprocess.TimeoutExpired after the kill, like subprocess.run."""
    for k, v in _group_kw().items():
        kw[k] = kw.get(k, 0) | v if k == "creationflags" else v
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    short = disk_short(profile_in(list(cmd)[1:] if isinstance(cmd, (list, tuple)) else []) or None)
    if short:                     # never a start that ends in LibreOffice's own disk-full window
        trace("refused", [str(c) for c in cmd] if isinstance(cmd, (list, tuple)) else [str(cmd)], None, reason="disk")
        if check:
            raise subprocess.CalledProcessError(1, cmd, "", short)
        return subprocess.CompletedProcess(cmd, 1, "" if capture_output else None, short if capture_output else None)
    with noted(cmd, kw.get("cwd")):
        r = _watched(cmd, timeout, input, kw)
    if check:
        r.check_returncode()
    return r


def _watched(cmd, timeout, input, kw: dict) -> subprocess.CompletedProcess:
    pr = start(cmd, one_off=True, **kw)
    try:
        try:
            out, err = pr.communicate(input, timeout=timeout)
        except subprocess.TimeoutExpired:
            kill_tree(pr)
            try:
                out, err = pr.communicate(timeout=5)
            except Exception:  # noqa: BLE001 - a stray holding the pipe open: the rest of the output is lost
                out = err = None
            raise subprocess.TimeoutExpired(cmd, timeout, output=out, stderr=err) from None
        except BaseException:
            kill_tree(pr)
            raise
    finally:
        _LIVE.discard(pr)
        unwatch(pr)
    return subprocess.CompletedProcess(cmd, pr.returncode, out, err)


# ---------------------------------------------------------------- SIGTERM, SIGINT and SIGHUP
_SIGNALS = ("SIGTERM", "SIGINT", "SIGHUP")
_PREV: dict = {}


def _kill_everything() -> None:
    """Every LibreOffice this process runs: the one-off runs, every watched group (the kept session, the shared
    LibreOffice of an lo_shared owner), and the kept session's own state when lo_session is loaded (never imported
    here: this runs inside a signal handler)."""
    kill_live()
    for g in list(_GROUPS):
        with contextlib.suppress(OSError):
            if g > 1 and g != os.getpgrp():
                os.killpg(g, signal.SIGKILL)
    ses = sys.modules.get("meshpool_harness.lo_session")
    if ses is not None:
        with contextlib.suppress(Exception):
            ses.kill_all()


def _on_signal(signum, frame):
    if threading.get_ident() in _STARTING:     # in start() on this thread: it calls back once the run is listed
        _LATE.append(signum)
        return None
    try:
        end = time.monotonic() + 2             # another thread's start: a moment, then its run is listed too
        while _STARTING and time.monotonic() < end:
            time.sleep(0.01)
        _kill_everything()
    except Exception:  # noqa: BLE001, S110 - the signal must take effect whatever happened here
        pass
    prev = _PREV.get(signum, signal.SIG_DFL)
    if callable(prev):
        return prev(signum, frame)             # the handler that was there before (SIGINT: KeyboardInterrupt)
    if prev == signal.SIG_IGN:
        return None
    signal.signal(signum, signal.SIG_DFL)      # the default action: the process ends by this signal, as it would have
    os.kill(os.getpid(), signum)
    return None


def install_signal_handlers() -> bool:
    """On SIGTERM, SIGINT and SIGHUP, end this process's LibreOffice runs first, then let the signal do what it did
    before: the handler that was installed is called, or the default action taken. A signal that is ignored stays
    ignored. POSIX, from the main thread only (Python allows no other); idempotent. True when the handlers are in."""
    if os.name != "posix" or threading.current_thread() is not threading.main_thread():
        return False
    for name in _SIGNALS:
        sig = getattr(signal, name, None)
        if sig is None:
            continue
        try:
            cur = signal.getsignal(sig)
            if cur is _on_signal or cur is None or cur == signal.SIG_IGN:
                continue                       # ours already, set outside Python, or ignored on purpose (nohup)
            _PREV[sig] = cur
            signal.signal(sig, _on_signal)
        except (ValueError, OSError):
            return False
    return True


def add_beneath(sig, handler) -> bool:
    """When this module's handler is on sig and had only the default action beneath it, put handler there instead
    (called after the LibreOffice runs end). True when it did."""
    try:
        if signal.getsignal(sig) is _on_signal and _PREV.get(sig, signal.SIG_DFL) in (signal.SIG_DFL, None):
            _PREV[sig] = handler
            return True
    except (ValueError, OSError):
        pass
    return False


# ---------------------------------------------------------------- whose profile it is
# Every profile meshpool makes for a LibreOffice run is a folder whose name starts with "meshpool-" directly in the
# temporary folder (lo_shared's folder, lo_session, run_soffice, the soffice launcher, the checks and the office kits),
# or one under the sandbox's ~/.cache/meshpool/sandbox-office-profile. The other prefixes are names older versions used.
PROFILE_PREFIXES = ("meshpool-", "mh_lo_", "mh-goal-lo-", "mp-recalc-")


def _temp_roots() -> set:
    roots = {tempfile.gettempdir(), "/tmp", "/var/tmp", "/private/tmp", "/private/var/tmp", os.environ.get("TMPDIR", "")}
    return {os.path.realpath(r).rstrip("/\\") for r in roots if r} | {r.rstrip("/\\") for r in roots if r}


def _url_path(url: str) -> str:
    from urllib.parse import unquote, urlparse
    text = str(url)
    if text.lower().startswith("file:"):
        u = urlparse(text)
        return unquote(u.path.lstrip("/") if u.path[2:3] == ":" else u.path)
    return text


def meshpool_profile(url: str, extra_roots=()) -> bool:
    """True when a LibreOffice profile (a file URL or a path) is one meshpool made for its own runs (see above): a
    LibreOffice running in it was started by meshpool, never by the user."""
    path = _url_path(url)
    if not path or "$" in path:                # $SYSUSERCONFIG and the like: LibreOffice's own default profile
        return False
    p = Path(path)
    norm = str(p).replace("\\", "/")
    if "/.cache/meshpool/sandbox-office-profile/" in norm + "/":
        return True
    for root in extra_roots:
        r = str(root).rstrip("/\\")
        if r and (norm == r or norm.startswith(r.replace("\\", "/") + "/")):
            return True
    roots = _temp_roots()
    for parent in [p, *p.parents]:
        if parent.name.startswith(PROFILE_PREFIXES):
            up = str(parent.parent).rstrip("/\\")
            # macOS: each user's temporary folder is /var/folders/xx/yyyy/T
            if up in roots or os.path.realpath(up) in roots or (parent.parent.name == "T" and "/var/folders/" in up):
                return True
    return False


def profile_in(cmdline) -> str:
    """The -env:UserInstallation value of a LibreOffice command line, or ""."""
    for a in cmdline or []:
        a = str(a)
        if a.startswith(("-env:UserInstallation=", "--env:UserInstallation=")):
            return a.split("=", 1)[1]
    return ""


# ---------------------------------------------------------------- what a run that was ended leaves beside its file
@contextlib.contextmanager
def noted(cmd, cwd=None, profile: str = ""):
    """Around a conversion: a note in the temporary folder that says where it saves. When the run is ended (an error, or
    note["ended"] is set), clear_after(note) takes its lock and its half file away. Stop can end the program that runs this too: then the note stays, and Stop does it
    (lo_shared.end_for)."""
    cmd = [str(c) for c in cmd] if isinstance(cmd, (list, tuple)) else []
    here, profile = Path(cwd or os.getcwd()), profile or profile_in(cmd)
    files = [str(here / p) for p in expected_outputs(cmd)] if profile else []
    said = {"t0": time.time(), "profile": profile, "files": files}
    if not files:
        yield said
        return
    note = Path(tempfile.gettempdir()) / f"meshpool-run-{os.getpid()}-{threading.get_ident()}-{time.monotonic_ns()}.json"
    try:
        with contextlib.suppress(OSError):
            note.write_text(json.dumps(said), encoding="utf-8")
        yield said
    except BaseException:
        said["ended"] = True
        raise
    finally:
        end = time.monotonic() + 1                     # it was killed just now
        while said.get("ended") and not clear_after(said) and time.monotonic() < end:
            time.sleep(0.05)
        with contextlib.suppress(OSError):
            note.unlink(missing_ok=True)


def clear_after(note: dict) -> bool:
    """Remove the lock that a LibreOffice which was ended left beside the files of this note, and the half file (lu....tmp) it was
    writing. A lock names the profile of its LibreOffice, and each of meshpool's has a profile of its own: one of any other program
    stays. False: that LibreOffice still runs, and nothing was touched. Never raises."""
    try:
        import psutil
        mine, held = os.path.realpath(_url_path(note["profile"])), set()
        for p in psutil.process_iter(["name"]):
            if not (p.info["name"] or "").lower().startswith(("soffice", "oosplash")):
                continue
            try:
                if os.path.realpath(_url_path(profile_in(p.cmdline())) or os.sep) == mine:
                    return False
                held |= {os.path.realpath(f.path) for f in p.open_files()}
            except psutil.NoSuchProcess:
                continue
            except psutil.Error:                       # another user's: what it holds can't be seen
                held = None
                break
        for f in map(Path, note["files"]):
            lock = f.with_name(f".~lock.{f.name}#")
            if lock.is_file() and os.path.realpath(_url_path(
                    lock.read_text(encoding="utf-8", errors="replace").strip().rstrip(";").rpartition(",")[2])) == mine:
                lock.unlink()
            for half in f.parent.glob("lu*.tmp") if held is not None else ():
                if half.is_file() and half.stat().st_mtime >= note["t0"] and os.path.realpath(half) not in held:
                    half.unlink()
    except Exception as e:  # noqa: BLE001 - a rest that stays is no reason to fail
        swallowed(e, "lo_run.clear_after")
    return True


def _run_once(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    with noted(cmd):
        return _run_noted(cmd, timeout)


def _run_noted(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    from meshpool_harness import proctree
    if proctree.stopped():                         # the turn it is for was stopped: nothing starts, also no second try
        raise proctree.Stopped(cmd, timeout)
    pr = start([str(c) for c in cmd], one_off=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
               stderr=subprocess.PIPE, text=True, errors="replace", env=soffice_env(), **_group_kw())
    t0 = time.time()
    peak = None
    try:
        trace("oneoff", [str(c) for c in cmd], pr.pid)
        peak = _Peak(pr.pid) if os.environ.get("MH_LO_TRACE") else None
        out, err = proctree.communicate(pr, None, timeout)      # ends with its turn, not when the file is done
    except BaseException as e:
        kill_tree(pr)
        try:
            pr.communicate(timeout=5)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "lo_run._run_once")
        if peak is not None:
            trace_exit(cmd, pr.pid, pr.returncode, "", time.time() - t0, peak.stop(),
                       "timeout" if isinstance(e, subprocess.TimeoutExpired) else "stopped")
        raise
    finally:
        _LIVE.discard(pr)
        unwatch(pr)
    if peak is not None:
        trace_exit(cmd, pr.pid, pr.returncode, err, time.time() - t0, peak.stop())
    return subprocess.CompletedProcess(cmd, pr.returncode, out, err)


# A LibreOffice start writes its profile ("user installation") first. With the disk nearly full that fails, and
# LibreOffice then shows a modal "Fatal Error ... insufficient free disk space" window even with --headless (owner's
# Mac, Dec 2026, a recalc profile in $TMPDIR). meshpool checks the free space itself and never starts it short.
DISK_NEED_MB = 300.0
DISK_SHORT_MSG = ("Error: LibreOffice was not started: the disk is nearly full ({free:.0f} MB free at {where}; it needs "
                  "about {need:.0f} MB). Free some disk space and try again.")


def disk_short(where=None) -> str:
    """A plain error when the disk LibreOffice's profile goes on has too little free space to start it, else "".
    where: a profile path, a file:// profile URL or a folder (default: the temp folder). MH_LO_NEED_DISK_MB sets the
    need (0 turns the check off)."""
    try:
        need = float(os.environ.get("MH_LO_NEED_DISK_MB", DISK_NEED_MB))
    except ValueError:
        need = DISK_NEED_MB
    if need <= 0:
        return ""
    w = str(where or tempfile.gettempdir())
    if w.startswith("file:"):
        from urllib.parse import unquote, urlparse
        w = unquote(urlparse(w).path)
        if os.name == "nt" and re.match(r"^/[A-Za-z]:", w):
            w = w[1:]
    d = Path(w)
    while not d.exists() and d.parent != d:
        d = d.parent
    try:
        free = shutil.disk_usage(str(d)).free / 1e6
    except OSError:
        return ""
    return DISK_SHORT_MSG.format(free=free, where=d, need=need) if free < need else ""


def run_soffice(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    """Run one LibreOffice command (cmd[0] is soffice) the way every one-off conversion should: the clean environment
    (soffice_env), its own process group killed whole on a timeout, output captured as text, and at most slots()
    LibreOffice runs at once on this computer, across every meshpool process (gate). The first run of a program in
    this process may be slow while macOS checks a newly installed app: when it runs out of time it gets one more try
    (the check is done by then). A run that crashed (crashed_run) is run once more with a brand-new profile, since a
    profile the crash left half written fails the same way again; the result then has crashed_once=True so a caller
    that keeps its profile for the next run throws it away. Raises subprocess.TimeoutExpired once the time is up."""
    no = refused(cmd)
    if no is not None:
        return no
    short = disk_short(profile_in(cmd[1:]) or None)
    if short:
        trace("refused", [str(c) for c in cmd], None, reason="disk")
        return subprocess.CompletedProcess(cmd, 1, "", short)
    cmd, own = harden(cmd)
    try:
        with gate(timeout):
            return _run_soffice(cmd, timeout)
    finally:
        if own:
            shutil.rmtree(own, ignore_errors=True)


# ---------------------------------------------------------------- the command line every run gets
# A run without these can stop to show a window: the recovery dialog after an earlier crash (--norestore), the
# start centre (--nodefault), the splash (--nologo), or a wait on another LibreOffice's lock (--nolockcheck).
SAFE_FLAGS = ("--norestore", "--nolockcheck", "--nologo", "--nodefault")
# --headless used to be added only to conversions and prints; every other run (a macro, a UNO listener started with --accept and
# --invisible, a file opened to recalculate) ran with the Mac's window system. The 0.0.30 crash reports showed 17
# meshpool LibreOffice crashes, all on that GUI plugin (Calc input timers, NSApplication events), and a LibreOffice
# icon in the Dock. meshpool never needs a LibreOffice window, so every run gets --headless now.


def _has(args: list, flag: str) -> bool:
    bare = flag.lstrip("-")
    return any(str(a).split("=", 1)[0].lstrip("-") == bare for a in args)


def harden(cmd: list) -> tuple[list, str | None]:
    """(cmd as it runs, a profile made for it or None). Adds SAFE_FLAGS and --headless
    where the caller left them out, and a new profile of its own when it names none: a run in LibreOffice's default
    profile shares it with the user's own LibreOffice and with any other run at the same time, which is how one run
    hands its work to another, waits on its lock, or crashes on a profile the other left half written."""
    out = [str(c) for c in cmd]
    if not out:
        return out, None
    exe, args = out[0], out[1:]
    add = [f for f in SAFE_FLAGS if not _has(args, f)]
    if not _has(args, "--headless"):              # every run, not only conversions (see above)
        add.append("--headless")
    own = None
    given = _profile_of(args)
    if given:                                     # a profile the caller made: with the settings every run needs
        quiet_profile(given)
    if not any(a.startswith(("-env:UserInstallation=", "--env:UserInstallation=")) for a in args) \
            and not os.environ.get("UserInstallation"):    # (the sandbox gives each command its own, by environment)
        try:
            own = tempfile.mkdtemp(prefix="meshpool-lo-")
            seed_profile(Path(own))
            add.insert(0, f"-env:UserInstallation={Path(own).as_uri()}")
        except OSError as _e:
            swallowed(_e, "lo_run.harden")
            own = None
    return [exe, *add, *args], own


def expected_outputs(cmd: list) -> list[Path]:
    """The files a plain `--convert-to` run writes (out folder / input stem . format), or [] when it is not one."""
    args = [str(a) for a in cmd[1:]]
    to, outdir, files, i = "", os.getcwd(), [], 0
    while i < len(args):
        a = args[i]
        k = a.split("=", 1)[0]
        if k in ("--convert-to", "-convert-to"):
            if "=" in a:
                to = a.split("=", 1)[1]
            elif i + 1 < len(args):
                to, i = args[i + 1], i + 1
        elif k in ("--outdir", "-outdir"):
            if "=" in a:
                outdir = a.split("=", 1)[1]
            elif i + 1 < len(args):
                outdir, i = args[i + 1], i + 1
        elif not a.startswith("-"):
            files.append(a)
        i += 1
    if not to or not files:
        return []
    ext = to.split(":", 1)[0]
    return [Path(outdir) / f"{Path(f).stem}.{ext}" for f in files]


_ZIPPED = {".docx", ".xlsx", ".pptx", ".xlsm", ".docm", ".pptm", ".odt", ".ods", ".odp", ".odg"}

# ---------------------------------------------------------------- what is handed to LibreOffice
# LibreOffice opens anything: random bytes named .xlsx are read as text and drawn as thousands of pages (soak, Dec
# 2026: 70-160 s and 430 MB each, holding one of the two LibreOffice slots the whole time, so every other chat's
# conversion waited behind it). A file whose name says Office or OpenDocument but whose bytes are neither (no zip with
# the right parts, no old binary Office file, not text) is refused before LibreOffice starts, with the reason.
_OOXML = {".docx", ".xlsx", ".pptx", ".xlsm", ".docm", ".pptm", ".dotx", ".dotm", ".xltx", ".xltm", ".potx",
          ".potm", ".ppsx", ".ppsm"}
_ODF = {".odt", ".ods", ".odp", ".odg", ".ott", ".ots", ".otp"}
_OLE2 = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"          # .doc, .xls, .ppt (and one of them renamed .docx)


def _texty(head: bytes) -> bool:
    """CSV, HTML or XML saved under an Office name (web exports do this): LibreOffice reads those fine."""
    if head.startswith((b"\xff\xfe", b"\xfe\xff")):    # UTF-16 text with its byte-order mark
        return True
    if not head or b"\0" in head:
        return False
    try:
        head.decode("utf-8")
        return True
    except UnicodeDecodeError as e:
        if e.start >= len(head) - 4:               # cut in the middle of a character at the end of the sample
            return True
    printable = sum(1 for b in head if b >= 32 or b in (9, 10, 13))
    return printable / len(head) > 0.97          # Windows-1252 text


def bad_input(path) -> str:
    """Why this file must not be handed to LibreOffice, in plain words; "" when it can be."""
    p = Path(path)
    try:
        size = p.stat().st_size
    except OSError:
        return ""                                  # not a file meshpool can see: LibreOffice says what it says
    if not p.is_file():
        return ""
    if size == 0:
        return f"{p.name} is empty (0 bytes)"
    ext = p.suffix.lower()
    if ext not in _OOXML and ext not in _ODF and ext != ".pdf":
        return ""
    try:
        with open(p, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return ""
    if ext == ".pdf":
        return "" if b"%PDF-" in head[:1024] else f"{p.name} is not a PDF (it has no PDF header), or it is damaged"
    if head.startswith(_OLE2) or _texty(head):
        return ""
    import zipfile
    try:
        with zipfile.ZipFile(p) as z:
            names = set(z.namelist())
    except (zipfile.BadZipFile, OSError, EOFError, ValueError):
        return (f"{p.name} is damaged or is not a real {ext} file (its contents are not a complete Office file; "
                "a download or copy may have been cut off)")
    need = ("[Content_Types].xml",) if ext in _OOXML else ("mimetype", "content.xml")
    if not any(n in names for n in need):
        return f"{p.name} is not a real {ext} file (it is a zip archive without the parts of an Office file)"
    return ""


# An export filter named in --convert-to ("xlsx:Calc MS Excel 2007 XML", as qa.recalc asks) is used on whatever
# LibreOffice opened, and LibreOffice opens by contents: a CSV or HTML page saved as .xlsx (web exports), or a Word file
# handed to a recalculation, opens in Writer, and Calc's export filter on a Writer document ends LibreOffice with
# "Unspecified Application Error / Fatal exception: Signal 6" (soak, Dec 2026: 6 of 6 such recalculations; in the shared
# LibreOffice it took down every conversion in flight). --calc makes text open in Calc; nothing makes a Word file one.
_FILTER_MODULE = (("calc", ("calc", "starcalc", "excel")), ("impress", ("impress", "powerpoint")),
                  ("draw", ("draw_",)), ("writer", ("writer", "word", "rich text")))


def filter_module(to: str) -> str:
    """The module of the export filter named in a --convert-to value ("xlsx:Calc MS Excel 2007 XML" -> calc), or ""
    when none is named (LibreOffice then picks one that fits the document)."""
    parts = str(to).split(":", 2)
    if len(parts) < 2 or not parts[1].strip():
        return ""
    name = parts[1].lower()
    return next((m for m, keys in _FILTER_MODULE if any(k in name for k in keys)), "")


def module_of(path) -> str:
    """The module LibreOffice opens this file in, read from its contents: calc, writer, impress, draw, "text" (Writer,
    or Calc with --calc), or "" when it cannot be told here (an old binary Office file, a picture, a PDF)."""
    p = Path(path)
    try:
        with open(p, "rb") as fh:
            head = fh.read(4096)
    except OSError:
        return ""
    if head.startswith(b"PK"):
        import zipfile
        try:
            with zipfile.ZipFile(p) as z:
                names = z.namelist()
                mime = z.read("mimetype").decode("ascii", "replace") if "mimetype" in names else ""
        except (zipfile.BadZipFile, OSError, EOFError, ValueError, KeyError):
            return ""
        for prefix, mod in (("xl/", "calc"), ("word/", "writer"), ("ppt/", "impress")):
            if any(n.startswith(prefix) for n in names):
                return mod
        for key, mod in (("spreadsheet", "calc"), ("text", "writer"), ("presentation", "impress"),
                         ("graphics", "draw")):
            if key in mime:
                return mod
        return ""
    if head.startswith(_OLE2) or head.startswith(b"%PDF"):
        return ""
    return "text" if _texty(head) else ""


def fits(have: str, want: str, calc_flag: bool = False) -> bool:
    """A document opened in module `have` can take an export filter of module `want` (Impress and Draw are one
    program inside LibreOffice; text opens in Calc with --calc)."""
    return (not want or have == want or {have, want} <= {"impress", "draw"}
            or (have == "text" and want == "calc" and calc_flag))


def wrong_module(path, to: str, args=()) -> str:
    """Why converting this file with the export filter named in `to` would crash LibreOffice (see above), or ""."""
    want = filter_module(to)
    if not want:
        return ""
    have = module_of(path)
    if not have or fits(have, want, _has(list(args), "--calc")):
        return ""
    kind = {"calc": "a spreadsheet", "writer": "a text document", "impress": "a presentation", "draw": "a drawing",
            "text": "plain text, which LibreOffice opens as a text document"}
    return f"{Path(path).name} is {kind.get(have, have)}, not {kind.get(want, want)}"


def convert_to(cmd: list) -> str:
    """The --convert-to value of a command line ("pdf", "xlsx:Calc MS Excel 2007 XML"), or ""."""
    args = [str(a) for a in cmd[1:]]
    return next((args[i + 1] for i, a in enumerate(args[:-1]) if a in ("--convert-to", "-convert-to")),
                next((a.split("=", 1)[1] for a in args if a.startswith(("--convert-to=", "-convert-to="))), ""))


def conversion_inputs(cmd: list) -> list[Path]:
    """The files a plain `--convert-to` run opens, or [] when it is not one."""
    args = [str(a) for a in cmd[1:]]
    if not any(a.split("=", 1)[0] in ("--convert-to", "-convert-to") for a in args):
        return []
    files, i = [], 0
    while i < len(args):
        a = args[i]
        if a.split("=", 1)[0] in ("--convert-to", "-convert-to", "--outdir", "-outdir") and "=" not in a:
            i += 2
            continue
        if not a.startswith("-"):
            files.append(Path(a))
        i += 1
    return files


def refused(cmd: list) -> subprocess.CompletedProcess | None:
    """For a plain conversion of a file bad_input refuses: the result LibreOffice itself gives a file it cannot open
    (exit 0, nothing written, "source file could not be loaded"), with the reason, and LibreOffice never started.
    Callers already turn that into "LibreOffice made no file and said: ...". None when every input can be opened."""
    args, to = [str(a) for a in cmd[1:]], convert_to(cmd)
    for f in conversion_inputs(cmd):
        why = bad_input(f) or wrong_module(f, to, args)
        if why:
            trace("refused", [str(c) for c in cmd], None, reason=why, inputs=[str(f)])
            return subprocess.CompletedProcess(cmd, 0, "", f"Error: source file could not be loaded: {why}")
    return None


def _whole(p: Path) -> bool:
    """The file is complete, not cut off by the crash: a PDF ends with its %%EOF marker, an Office or OpenDocument
    file is a zip whose every member reads back. Other formats (csv, txt, png) only need to be there and not empty."""
    ext = p.suffix.lower()
    if ext == ".pdf":
        with open(p, "rb") as fh:
            fh.seek(max(0, p.stat().st_size - 2048))
            return b"%%EOF" in fh.read()
    if ext in _ZIPPED:
        import zipfile
        try:
            with zipfile.ZipFile(p) as z:
                return z.testzip() is None
        except (zipfile.BadZipFile, OSError, EOFError):
            return False
    return True


def _clear_own_locks(cmd: list, t0: float) -> None:
    """Remove the ".~lock.<name>#" files the run that died left next to its outputs and inputs. LibreOffice killed while
    it saved keeps its lock on the output, and the run again then aborts the save ("SfxBaseModel::impl_store failed:
    Io Abort") and exits 0 with no file (chaos run, Dec 2026: 1 DCF recalculation in 6). Only locks made since this
    run started go: an older one is a LibreOffice the person has open."""
    files = list(expected_outputs(cmd)) + [Path(a) for a in cmd[1:] if not str(a).startswith("-")]
    for p in files:
        lock = p.with_name(f".~lock.{p.name}#")
        try:
            if lock.is_file() and lock.stat().st_mtime >= t0 - 2:
                lock.unlink()
        except OSError as _e:
            swallowed(_e, "lo_run._clear_own_locks")


def _made_since(paths: list[Path], t0: float) -> bool:
    """Every file was written by this run and is whole."""
    try:
        return bool(paths) and all(p.is_file() and p.stat().st_size > 0 and p.stat().st_mtime >= t0 - 2
                                   and _whole(p) for p in paths)
    except OSError:
        return False


def _run_soffice(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    from meshpool_harness import incidents as IN
    from meshpool_harness.proctree import Stopped
    exe = str(cmd[0])
    cold = not is_warm(exe)
    trusted = exe in _OK                           # it made a file before here: macOS lets this LibreOffice run
    t0 = time.time()
    try:
        r = _run_once(cmd, float(timeout))
    except Stopped:                                # Stop was pressed: no fault of this LibreOffice, and not run again
        raise
    except subprocess.TimeoutExpired as e:
        if not cold:
            IN.record("libreoffice", "hang", "convert", e, msg=f"no answer in {int(float(timeout))} s",
                      recovered=False, action="stopped LibreOffice and what it started")
            raise
        try:
            r = _run_once(cmd, float(timeout))         # LibreOffice is checked by now: the second start is quick
        except Stopped:
            raise
        except subprocess.TimeoutExpired as e2:
            mark_warm(exe)                             # it hung twice: not a cold start, so later runs get no retry
            IN.record("libreoffice", "hang", "cold-start", e2, msg=f"no answer in {int(float(timeout))} s, twice",
                      recovered=False, action="tried again after a cold start")
            raise
        IN.record("libreoffice", "hang", "cold-start", e, recovered=True, action="tried again after a cold start")
    mark_warm(exe)
    # killed from outside: late in its run, or at any point once this LibreOffice has worked here (macOS refuses a
    # program it does not trust at its first start, not after it has made files; engine stress test, Dec 2026:
    # killed about 1 s into a DCF recalculation while other conversions ran)
    killed = killed_midway(r, time.time() - t0) or (_sigkilled(r.returncode) and trusted)
    if (crashed_run(r) or killed) and not blocked_reason(exe) and _made_since(expected_outputs(cmd), t0):
        # it crashed on its way out, after the file was written (the Mac "libc++abi: terminating due to uncaught
        # exception" at shutdown): the file is complete, and running it again would only crash a second time
        IN.record("libreoffice", "crash", "after-output", msg=crash_lines(r), recovered=True,
                  action="kept the file it wrote before it crashed")
        done = subprocess.CompletedProcess(cmd, 0, r.stdout, r.stderr)
        done.crashed_once = True                       # a caller that keeps its profile throws it away
        return done
    if (crashed_run(r) or killed) and not blocked_reason(exe):
        if killed:                                     # memory was short: give it a moment to come back
            time.sleep(KILLED_PAUSE_S)
            _wait_for_memory(MEM_WAIT_S)
        # LibreOffice crashed (a signal, an access violation, or an uncaught UNO exception: "libc++abi: terminating
        # due to uncaught exception" on a Mac). The conversion is safe to run again, in a profile of its own
        first = r
        _clear_own_locks(cmd, t0)
        fresh = tempfile.mkdtemp(prefix="meshpool-lo-retry-")
        try:
            seed_profile(Path(fresh))
            again = with_profile(cmd, fresh)
            try:
                r = _run_once(again, float(timeout))
            except Stopped:
                raise
            except subprocess.TimeoutExpired as e:
                IN.record("libreoffice", "crash", "convert", e, msg=crash_lines(first),
                          recovered=False, action="ran it again in a new profile; that run did not answer")
                raise
        finally:
            shutil.rmtree(fresh, ignore_errors=True)
        r = subprocess.CompletedProcess(cmd, r.returncode, r.stdout, r.stderr)
        r.crashed_once = True
        IN.record("libreoffice", "crash", "convert", msg=crash_lines(first), recovered=r.returncode == 0,
                  action="ran the conversion again in a new profile")
    elif r.returncode:
        IN.record("libreoffice", "blocked" if blocked_reason(exe) else "exit", "convert",
                  msg=failure_reason(r.returncode, r.stderr or r.stdout, exe), recovered=False)
    if r.returncode == 0:
        _OK.add(exe)
    return r


# ---------------------------------------------------------------- a crash, and the profile for running it again
# What LibreOffice prints when it dies of an error it did not handle: an uncaught C++ exception on a Mac (libc++abi,
# the M4 MacBook Air crash), LibreOffice's own crash handler, and Windows' error text.
CRASH_SAID = ("libc++abi", "terminating due to uncaught exception", "terminate called after throwing",
              "fatal exception: signal", "unspecified application error", "uncaught exception")


def crashed_run(r) -> bool:
    """True when the run crashed: stopped by a signal (crashed), or ended with an error and said one of CRASH_SAID."""
    if crashed(r.returncode):
        return True
    said = f"{r.stderr or ''}\n{r.stdout or ''}".lower()
    return bool(r.returncode) and any(m in said for m in CRASH_SAID)


def crash_lines(r) -> str:
    """The lines of a crashed run worth keeping in the incident log: the crash message itself, else the last line."""
    lines = [ln.strip() for ln in f"{r.stderr or ''}\n{r.stdout or ''}".splitlines() if ln.strip()]
    hits = [ln for ln in lines if any(m in ln.lower() for m in CRASH_SAID)]
    head = failure_reason(r.returncode, r.stderr or r.stdout, str((r.args or [""])[0]))
    return (head + (": " + " | ".join(hits[:3]) if hits else ""))[:600]


def seed_profile(profile: Path) -> None:
    """A new LibreOffice profile with meshpool's bundled fonts, the font substitutions and recalculate-on-load
    (engines.forge.common._profile_fonts): the settings every meshpool conversion runs with."""
    profile.mkdir(parents=True, exist_ok=True)
    try:
        from engines.forge.common import _profile_fonts
        _profile_fonts(profile)
    except Exception as _e:  # noqa: BLE001 - an empty profile still converts, with the system's fonts
        swallowed(_e, "lo_run.seed_profile")


def quiet_profile(url: str) -> None:
    """A profile named by a file URL (or a path), set up with meshpool's settings when it lacks them
    (engines.forge.common.quiet_profile): convert_document, the office kits and an agent's own profile used to run
    with LibreOffice's defaults, lock files and auto-save timers on."""
    try:
        from urllib.parse import unquote, urlparse
        text = str(url)
        if text.lower().startswith("file:"):
            u = urlparse(text)
            path = Path(unquote(u.path.lstrip("/") if u.path[2:3] == ":" else u.path))
        elif "$" in text or not os.path.isabs(text):
            return                                 # $SYSUSERCONFIG and the like: LibreOffice's own, left alone
        else:
            path = Path(text)
        if not path.is_dir():
            return                                 # not made yet: never a folder made here on a guess
        from engines.forge.common import quiet_profile as _quiet
        _quiet(path)
    except Exception as _e:  # noqa: BLE001 - the run goes ahead with the profile as it is
        swallowed(_e, "lo_run.quiet_profile")


def with_profile(cmd: list, profile: str) -> list:
    """cmd with its profile (-env:UserInstallation) set to profile, added after the program when it had none."""
    url = f"-env:UserInstallation={Path(profile).as_uri()}"
    out = [str(c) for c in cmd]
    for i, a in enumerate(out[1:], 1):
        if a.startswith(("-env:UserInstallation=", "--env:UserInstallation=")):
            out[i] = url
            return out
    return [out[0], url, *out[1:]]


# ---------------------------------------------------------------- how many LibreOffice runs at once
# Every LibreOffice run takes 200-400 MB and a core while it starts. Two deck jobs, the office tools server and a
# workbook check at once started 40+ LibreOffice processes on one laptop, and on an 8 GB Mac that ran it out of
# memory: LibreOffice then crashes or hangs, not slows down. Each run takes one of slots() lock files, shared by every
# meshpool process on the computer, for as long as it runs; a run that finds none free waits for one.
SLOT_WAIT_S = 300.0
MEM_WAIT_S = 60.0           # how long a run killed for memory waits for memory before it is tried again


def memory_low() -> bool:
    """Too little memory to start another LibreOffice (has_room, MH_LO_NEED_MB)."""
    return not has_room()


def _wait_for_memory(limit: float) -> bool:
    end = time.time() + limit
    while memory_low():
        if time.time() >= end:
            return False
        time.sleep(1.0)
    return True


_SLOT_SAID: list = []
_SLOT = threading.local()          # .held: whether this thread's run holds a slot (for the ledger's exit line)


def slots() -> int:
    """How many LibreOffice runs at once: MH_LO_SLOTS, else 2 on a computer with more than 8.5 GB and 1 below."""
    try:
        n = int(os.environ.get("MH_LO_SLOTS", "0"))     # LibreOffice runs at once on this computer (0: by memory)
        if n > 0:
            return n
    except ValueError:
        pass
    try:
        from meshpool_harness import lowmem
        return 2 if lowmem.level() == 0 else 1
    except Exception:  # noqa: BLE001
        return 2


def _slot_dir() -> Path:
    from meshpool_harness import lo_shared
    return lo_shared._root() / "slots"


@contextlib.contextmanager
def gate(timeout: float):
    """Hold one of slots() lock files while LibreOffice runs. Waits up to half the run's time (at most SLOT_WAIT_S)
    for one; when none comes free, or no lock can be taken here (a sandbox, a folder that cannot be written), the run
    goes ahead anyway: a slow conversion is better than none. Yields True when a slot is held."""
    from meshpool_harness import lo_shared
    try:
        d = _slot_dir()
        names = [d / f"slot-{i}" for i in range(slots())]
        d.mkdir(parents=True, exist_ok=True)
    except Exception:  # noqa: BLE001
        yield False
        return
    wait = min(SLOT_WAIT_S, max(1.0, float(timeout) / 2))
    end = time.time() + wait
    want = d / f"want-{os.getpid()}-{threading.get_ident()}"
    hard_end = time.time() + max(wait, SLOT_WAIT_S)
    with contextlib.ExitStack() as stack:
        held = False
        said = 0.0
        try:
            from meshpool_harness.proctree import stopped
            while not held and not stopped():
                for n in names:
                    if stack.enter_context(lo_shared._lock(n, 0)):
                        held = True
                        break
                    stack.close()                      # this slot is busy: let its file go and try the next
                if held and not has_room() and time.time() < end:
                    stack.close()                      # a slot, but not the memory to start in: wait (see has_room)
                    held = False
                if held:
                    break
                if time.time() >= end:
                    # every slot is still busy. Running anyway beats failing, but not on a computer already short of
                    # memory: there one more LibreOffice is what gets LibreOffice killed (weak-laptop test, Dec 2026:
                    # seven ran at once on a one-slot computer). Then keep waiting, up to SLOT_WAIT_S in all.
                    if has_room() or time.time() >= hard_end:
                        break
                if time.time() - said > 2:             # waiting: a kept LibreOffice gives its slot up (slot_wanted)
                    said = time.time()
                    want.touch()
                time.sleep(0.2)
        except OSError as _e:
            swallowed(_e, "lo_run.gate")
        finally:
            with contextlib.suppress(OSError):
                want.unlink(missing_ok=True)
        if not held and not _SLOT_SAID:
            _SLOT_SAID.append(True)
            from meshpool_harness import incidents as IN
            IN.record("libreoffice", "busy", "slot", msg=f"no free slot of {len(names)} in {int(wait)} s",
                      recovered=True, action="ran LibreOffice without waiting longer")
        _SLOT.held = held
        try:
            yield held
        finally:
            _SLOT.held = None


def take_slot():
    """A slot for a LibreOffice that stays running (the kept session, lo_session.py), taken now or not at all: an
    ExitStack to close() when that LibreOffice stops, or None when every slot is in use or memory is short (has_room).
    Kept sessions used to stand outside the slots: five chats kept five LibreOffice processes of 0.6-1.5 GB each, and
    on a 3 GB laptop the system killed them in the middle of conversions (soak, Dec 2026: 9 kills in 320
    conversions). Where no slot file can be made at all, an empty ExitStack: the session goes ahead."""
    from meshpool_harness import lo_shared
    try:
        d = _slot_dir()
        d.mkdir(parents=True, exist_ok=True)
        names = [d / f"slot-{i}" for i in range(slots())]
    except Exception:  # noqa: BLE001
        return contextlib.ExitStack()
    if not has_room() or slot_wanted():
        return None                                    # a one-off conversion waiting goes first
    for n in names:
        stack = contextlib.ExitStack()
        try:
            if stack.enter_context(lo_shared._lock(n, 0)):
                return stack
        except OSError as _e:
            swallowed(_e, "lo_run.take_slot")
            return contextlib.ExitStack()
        stack.close()
    return None


WANT_S = 10.0           # a want- file this fresh means its run is still waiting (gate touches it every 2 s)


def slot_wanted() -> bool:
    """A conversion is waiting for a slot now (gate leaves a want- file while it waits). A kept session that holds a
    slot then stops after its conversion: a kept LibreOffice per chat held both slots for good, and the other chats'
    one-off conversions waited out their whole wait (soak, Dec 2026)."""
    try:
        now = time.time()
        for p in _slot_dir().glob("want-*"):
            try:
                age = now - p.stat().st_mtime
            except OSError:
                continue
            if age < WANT_S:
                return True
            if age > 600:
                with contextlib.suppress(OSError):
                    p.unlink()                         # left by a process that was killed while it waited
    except Exception as _e:  # noqa: BLE001
        swallowed(_e, "lo_run.slot_wanted")
    return False


# ---------------------------------------------------------------- memory before a start
NEED_MB = 450.0         # what a LibreOffice start and an ordinary conversion take (soak: median 200 MB, decks 550-650)
MB = 1024 * 1024


def _cgroup_room() -> float | None:
    """Linux: MB left under the memory limit of the cgroup this process runs in (v2, then v1), page cache it can drop
    counted as free; None when there is no limit. psutil's figure is the whole machine's, which a container or a
    systemd slice does not get."""
    if not sys.platform.startswith("linux"):
        return None
    try:
        lines = Path("/proc/self/cgroup").read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for ln in lines:
        parts = ln.split(":", 2)
        if len(parts) != 3:
            continue
        ctl, rel = parts[1], parts[2].lstrip("/")
        if ctl == "":
            base, lim_f, use_f, stat_key = Path("/sys/fs/cgroup") / rel, "memory.max", "memory.current", "inactive_file"
        elif "memory" in ctl.split(","):
            base, lim_f, use_f, stat_key = (Path("/sys/fs/cgroup/memory") / rel, "memory.limit_in_bytes",
                                            "memory.usage_in_bytes", "total_inactive_file")
        else:
            continue
        try:
            lim = (base / lim_f).read_text(encoding="utf-8").strip()
            if lim == "max" or int(lim) >= 1 << 60:
                continue
            use = int((base / use_f).read_text(encoding="utf-8"))
            cache = 0
            for row in (base / "memory.stat").read_text(encoding="utf-8").splitlines():
                k, _, v = row.partition(" ")
                if k == stat_key:
                    cache = int(v)
            return (int(lim) - use + cache) / MB
        except (OSError, ValueError):
            continue
    return None


def room_mb() -> float | None:
    """MB of memory a new LibreOffice could use now: the machine's available memory, or the cgroup's room when that is
    smaller. None when it cannot be told."""
    try:
        import psutil
        room = psutil.virtual_memory().available / MB
    except Exception:  # noqa: BLE001
        room = None
    cg = _cgroup_room()
    if cg is not None:
        room = cg if room is None else min(room, cg)
    return room


def has_room() -> bool:
    """Enough memory to start LibreOffice now (MH_LO_NEED_MB, default NEED_MB). On a small laptop a start without it
    ends with the system killing LibreOffice, or another program, partway through: waiting for a conversion to end
    and give its memory back is the better choice."""
    try:
        need = float(os.environ.get("MH_LO_NEED_MB", NEED_MB))
    except ValueError:
        need = NEED_MB
    room = room_mb()
    return room is None or need <= 0 or room >= need


def crashed(returncode) -> bool:
    """A crash: stopped by a signal other than the ones meshpool or the user send to end it. SIGKILL is left out: on a
    Mac it is how macOS stops a program it does not trust, which a second run cannot change."""
    if not isinstance(returncode, int):
        return False
    if returncode >= 0:
        # Windows reports a crash as an NTSTATUS exit code: access violation, stack buffer overrun, heap corruption
        return os.name == "nt" and (returncode & 0xFFFFFFFF) in (0xC0000005, 0xC0000409, 0xC0000374)
    return -returncode not in (getattr(signal, "SIGKILL", 9), getattr(signal, "SIGTERM", 15),
                               getattr(signal, "SIGINT", 2))


# a kill this soon after the start is macOS refusing the program (code signing, before any work): a retry cannot
# help. mac_gate catches the usual refusal first (blocked_reason); elsewhere every kill is the system ending it
KILLED_AFTER_S = 0.5 if sys.platform == "darwin" else 0.0
KILLED_PAUSE_S = 1.5


def killed_midway(r, seconds: float) -> bool:
    """LibreOffice was killed from outside partway through its work: SIGKILL (-9), or 137 when the Linux launcher
    (oosplash) reports its soffice.bin killed. On a small laptop that is the system ending it for memory (the Linux OOM
    killer, macOS under memory pressure), and the same conversion run again a moment later usually works. A kill in the
    first seconds is macOS refusing a program it does not trust, which a second run cannot change (crashed() leaves
    SIGKILL out for that reason). meshpool's own stops (Stop, a timeout, the job's deadline) end the whole process
    group, the caller included, so they never come back here. Chaos run, Dec 2026: LibreOffice killed during the DCF's
    recalculation failed 3 of 6 rounds with "exit code 137" while the deck renders, which retry, recovered; with a 3 s
    floor the kills in a short recalculation's first seconds still failed, so the floor is now macOS-only and short."""
    rc = getattr(r, "returncode", None)
    return rc in (-getattr(signal, "SIGKILL", 9), 128 + getattr(signal, "SIGKILL", 9)) and seconds >= KILLED_AFTER_S


def _sigkilled(returncode) -> bool:
    """Ended by SIGKILL (POSIX)."""
    return isinstance(returncode, int) and returncode < 0 and -returncode == getattr(signal, "SIGKILL", 9)


def _signal_name(n: int) -> str:
    try:
        return signal.Signals(n).name
    except (ValueError, AttributeError):
        return f"signal {n}"


def failure_reason(returncode, stderr: str = "", exe: str = "") -> str:
    """Why a LibreOffice run made no file, in plain words (no trailing period: callers put it after a colon). The
    quarantine reason (mac_gate) comes first when the run was stopped by a signal or said nothing at all."""
    lines = [ln.strip() for ln in str(stderr or "").splitlines() if ln.strip()]
    said = lines[-1][:300] if lines else ""
    gate = blocked_reason(exe)
    if gate and ((isinstance(returncode, int) and returncode < 0) or not said):
        return gate
    if isinstance(returncode, int) and returncode < 0:
        if not _sigkilled(returncode):
            return f"LibreOffice was stopped by the system ({_signal_name(-returncode)})"
        if exe in _OK:
            # it converted before in this process, so macOS trusts it: something ended it while it worked. The old
            # text sent the user to reinstall although the same LibreOffice had just made hundreds of files
            if memory_low():
                return ("LibreOffice was stopped by the system (SIGKILL) because the computer ran low on memory. Close a "
                        "few apps or wait for other documents to finish, then try again")
            return "LibreOffice was stopped by the system (SIGKILL) while it was working, by another program or macOS"
        why = "LibreOffice was stopped by the system (SIGKILL) before it made the file"
        if memory_low():
            return why + ". The computer is low on memory: close a few apps and try again"
        if sys.platform == "darwin":
            why += (". If this happens every time, macOS may be stopping it: open meshpool from the Applications "
                    "folder and try again")
        return why
    if returncode:
        return f"LibreOffice stopped with exit code {returncode}" + (f": {said}" if said else "")
    if said:
        return f"LibreOffice made no file and said: {said}"
    return "LibreOffice ended without making the file"


class RunFailed(subprocess.CalledProcessError):
    """A LibreOffice run that ended with an error. str() and .reason say what happened in plain words, not the command
    line (which carries a temporary profile path nobody needs to read)."""

    def __init__(self, r: subprocess.CompletedProcess, exe: str = ""):
        super().__init__(r.returncode, r.args, r.stdout, r.stderr)
        self.reason = failure_reason(r.returncode, r.stderr or r.stdout, exe or str((r.args or [""])[0]))

    def __str__(self) -> str:
        return self.reason
