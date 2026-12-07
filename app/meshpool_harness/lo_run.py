"""How meshpool runs LibreOffice (office_runtime.py decides which one): the environment it gets, macOS's quarantine
flag on a downloaded app, one-off runs in a process group of their own, and failures said in plain words."""
from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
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


def trace(kind: str, cmd=None, pid: int | None = None) -> None:
    path = os.environ.get("MH_LO_TRACE", "")
    if not path:
        return
    try:
        rec = {"t": round(__import__("time").time(), 3), "kind": kind, "pid": os.getpid(), "child": pid,
               "role": _role(), "caller": _caller(),
               "to": next((str(cmd[i + 1]) for i, a in enumerate(cmd or []) if a == "--convert-to"
                           and i + 1 < len(cmd)), "")}
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec) + "\n")
    except Exception:  # noqa: BLE001, S110 - the ledger is for measurement only
        pass


# ---------------------------------------------------------------- one-off runs
_LIVE: set = set()          # one-off runs in flight: killed with everything they started at exit (kill_live)
_WARM: set = set()          # programs that started and finished once in this process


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


def is_warm(exe: str) -> bool:
    return exe in _WARM


def mark_warm(exe: str) -> None:
    _WARM.add(exe)


def _run_once(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    pr = subprocess.Popen([str(c) for c in cmd], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, text=True, errors="replace", env=soffice_env(), **_group_kw())
    trace("oneoff", [str(c) for c in cmd], pr.pid)
    _LIVE.add(pr)
    try:
        out, err = pr.communicate(timeout=timeout)
    except BaseException:
        kill_tree(pr)
        try:
            pr.communicate(timeout=5)
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "lo_run._run_once")
        raise
    finally:
        _LIVE.discard(pr)
    return subprocess.CompletedProcess(cmd, pr.returncode, out, err)


def run_soffice(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    """Run one LibreOffice command (cmd[0] is soffice) the way every one-off conversion should: the clean environment
    (soffice_env), its own process group killed whole on a timeout, output captured as text. The first run of a
    program in this process may be slow while macOS checks a newly installed app: when it runs out of time it gets
    one more try (the check is done by then). Raises subprocess.TimeoutExpired once the time is up."""
    from meshpool_harness import incidents as IN
    exe = str(cmd[0])
    cold = not is_warm(exe)
    try:
        r = _run_once(cmd, float(timeout))
    except subprocess.TimeoutExpired as e:
        if not cold:
            IN.record("libreoffice", "hang", "convert", e, msg=f"no answer in {int(float(timeout))} s",
                      recovered=False, action="stopped LibreOffice and what it started")
            raise
        try:
            r = _run_once(cmd, float(timeout))         # LibreOffice is checked by now: the second start is quick
        except subprocess.TimeoutExpired as e2:
            mark_warm(exe)                             # it hung twice: not a cold start, so later runs get no retry
            IN.record("libreoffice", "hang", "cold-start", e2, msg=f"no answer in {int(float(timeout))} s, twice",
                      recovered=False, action="tried again after a cold start")
            raise
        IN.record("libreoffice", "hang", "cold-start", e, recovered=True, action="tried again after a cold start")
    mark_warm(exe)
    if crashed(r.returncode) and not blocked_reason(exe):
        # LibreOffice crashed (a signal, not an exit code): a crash on one run is often not repeated on the next
        # (a race at start, a profile still being written), and a conversion is safe to run again
        first = r
        r = _run_once(cmd, float(timeout))
        IN.record("libreoffice", "crash", "convert", msg=failure_reason(first.returncode, first.stderr, exe),
                  recovered=r.returncode == 0, action="ran the conversion once more")
    elif r.returncode:
        IN.record("libreoffice", "blocked" if blocked_reason(exe) else "exit", "convert",
                  msg=failure_reason(r.returncode, r.stderr or r.stdout, exe), recovered=False)
    return r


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
        why = f"LibreOffice was stopped by the system ({_signal_name(-returncode)})"
        if sys.platform == "darwin" and -returncode == getattr(signal, "SIGKILL", 9):
            why += ". macOS stops a program it does not trust this way. Open meshpool from the Applications folder"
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
