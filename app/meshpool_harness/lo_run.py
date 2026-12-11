"""How meshpool runs LibreOffice (office_runtime.py decides which one): the environment it gets, macOS's quarantine
flag on a downloaded app, one-off runs in a process group of their own, and failures said in plain words."""
from __future__ import annotations

import contextlib
import json
import os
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
    (soffice_env), its own process group killed whole on a timeout, output captured as text, and at most slots()
    LibreOffice runs at once on this computer, across every meshpool process (gate). The first run of a program in
    this process may be slow while macOS checks a newly installed app: when it runs out of time it gets one more try
    (the check is done by then). A run that crashed (crashed_run) is run once more with a brand-new profile, since a
    profile the crash left half written fails the same way again; the result then has crashed_once=True so a caller
    that keeps its profile for the next run throws it away. Raises subprocess.TimeoutExpired once the time is up."""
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


def _made_since(paths: list[Path], t0: float) -> bool:
    """Every file was written by this run and is whole."""
    try:
        return bool(paths) and all(p.is_file() and p.stat().st_size > 0 and p.stat().st_mtime >= t0 - 2
                                   and _whole(p) for p in paths)
    except OSError:
        return False


def _run_soffice(cmd: list, timeout: float) -> subprocess.CompletedProcess:
    from meshpool_harness import incidents as IN
    exe = str(cmd[0])
    cold = not is_warm(exe)
    trusted = exe in _OK                           # it made a file before here: macOS lets this LibreOffice run
    t0 = time.time()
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
        fresh = tempfile.mkdtemp(prefix="meshpool-lo-retry-")
        try:
            seed_profile(Path(fresh))
            again = with_profile(cmd, fresh)
            try:
                r = _run_once(again, float(timeout))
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
LO_MIN_FREE_MB = 1024       # below this much free memory another LibreOffice run waits for a slot rather than start
MEM_WAIT_S = 60.0           # how long a run killed for memory waits for memory before it is tried again


def _free_mb() -> float | None:
    try:
        import psutil
        return psutil.virtual_memory().available / 2 ** 20
    except Exception:  # noqa: BLE001 - unknown: treated as enough
        return None


def memory_low() -> bool:
    """Too little free memory for another LibreOffice run (MH_LO_MIN_FREE_MB, default LO_MIN_FREE_MB)."""
    try:
        floor = float(os.environ.get("MH_LO_MIN_FREE_MB") or LO_MIN_FREE_MB)
    except ValueError:
        floor = LO_MIN_FREE_MB
    free = _free_mb()
    return free is not None and free < floor


def _wait_for_memory(limit: float) -> bool:
    end = time.time() + limit
    while memory_low():
        if time.time() >= end:
            return False
        time.sleep(1.0)
    return True
_SLOT_SAID: list = []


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
    hard_end = time.time() + max(wait, SLOT_WAIT_S)
    with contextlib.ExitStack() as stack:
        held = False
        try:
            while not held:
                for n in names:
                    if stack.enter_context(lo_shared._lock(n, 0)):
                        held = True
                        break
                    stack.close()                      # this slot is busy: let its file go and try the next
                if held:
                    break
                if time.time() >= end:
                    # every slot is still busy. Running anyway beats failing, but not on a computer already short of
                    # memory: there one more LibreOffice is what gets LibreOffice killed (weak-laptop test, Dec 2026:
                    # seven ran at once on a one-slot computer). Then keep waiting, up to SLOT_WAIT_S in all.
                    if not memory_low() or time.time() >= hard_end:
                        break
                time.sleep(0.2)
        except OSError as _e:
            swallowed(_e, "lo_run.gate")
        if not held and not _SLOT_SAID:
            _SLOT_SAID.append(True)
            from meshpool_harness import incidents as IN
            IN.record("libreoffice", "busy", "slot", msg=f"no free slot of {len(names)} in {int(wait)} s",
                      recovered=True, action="ran LibreOffice without waiting longer")
        yield held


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


KILLED_AFTER_S = 3.0           # a kill this soon after the start is macOS refusing the program: a retry cannot help
KILLED_PAUSE_S = 1.5


def killed_midway(r, seconds: float) -> bool:
    """LibreOffice was killed from outside partway through its work: SIGKILL (-9), or 137 when the Linux launcher
    (oosplash) reports its soffice.bin killed. On a small laptop that is the system ending it for memory (the Linux OOM
    killer, macOS under memory pressure), and the same conversion run again a moment later usually works. A kill in the
    first seconds is macOS refusing a program it does not trust, which a second run cannot change (crashed() leaves
    SIGKILL out for that reason). meshpool's own stops (Stop, a timeout, the job's deadline) end the whole process
    group, the caller included, so they never come back here. Chaos run, Dec 2026: LibreOffice killed during the DCF's
    recalculation failed 3 of 6 rounds with "exit code 137" while the deck renders, which retry, recovered."""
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
