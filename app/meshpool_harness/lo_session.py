"""One LibreOffice per meshpool process, kept running between conversions.

Every deck render, workbook recalculation, preview and document conversion used to start a fresh LibreOffice with a
new profile: half a second of CPU on a fast Linux machine, several seconds on a laptop, and a dozen processes each
time. Here one LibreOffice is started with --accept and a small worker (lo_worker.py, in LibreOffice's own Python,
which has the uno module) converts each file in it. A conversion then costs only the conversion itself.

- Started on first use, closed after MH_LO_IDLE_S seconds unused (default 120: an idle LibreOffice is 200 MB a small laptop needs) and when meshpool exits.
- One job at a time (LibreOffice is single-threaded inside); callers wait their turn.
- Its own throwaway profile, made once per start with the bundled fonts and the always-recalculate settings
  (engines.forge.common._profile_fonts). It never touches the user's own LibreOffice or its profile.
- Any failure (no Python with uno, a crash, a timeout, a file it cannot open) returns None or raises, and the caller
  runs the one-off conversion as before. A session that cannot start is not tried again for LO_RETRY_S.
- LibreOffice and its Python run in lo_run.soffice_env(): the app's launcher points PYTHONHOME and PYTHONPATH
  at meshpool's own Python; with them LibreOffice's Python loads meshpool's standard library and packages, not its own.
- The first start in a process waits COLD_START_S (macOS checks a newly installed app on its first start) and, when
  LibreOffice did not answer in time, tries once more before giving up. A session whose connection to LibreOffice
  broke (LibreOffice crashed or quit under its worker) is started afresh on the next call.
- Documents are opened hidden, read-only, with macros never run and links never updated.
- On by default on Linux only (Windows: opt in with MH_LO_RESIDENT=1; a probe there showed a kept LibreOffice cuts a
  conversion from about 1.2 s to 0.2 s. On Windows soffice.exe is only a launcher for soffice.bin, so the worker, not
  the launcher, is what says the session is alive, a broken link is answered by one restart and retry, and a stop
  lets the worker end LibreOffice before the process tree is killed.) On a Mac, LibreOffice's Python (LibreOfficePython) crashed when meshpool started it, and
  every crash put up macOS's "LibreOfficePython quit unexpectedly" window and took the focus (owner, Dec 2026: "15
  times in 10 mins"); each process doing office work tried it again. Windows is left off for the same reason: its
  crashes can show an error window too. There, every conversion is the one-off `soffice --convert-to` with a profile
  of its own, as Hermes Agent's office skills run it: nothing ever starts LibreOffice's Python.
- MH_LO_RESIDENT=1 turns it on anywhere, MH_LO_RESIDENT=0 off.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


START_S = 60.0
COLD_START_S = 180.0         # the first start in this process (macOS checks a newly installed app on its first start)
LO_RETRY_S = 600.0
PY_CHECK_S = 90.0            # "can this Python import uno": a cold start of LibreOffice's Python is slow on a Mac
WORKER = Path(__file__).with_name("lo_worker.py")


def enabled() -> bool:
    """The per-process kept session (and so LibreOffice's Python) is used: MH_LO_RESIDENT=1 or 0 when set; else
    Linux only, and only when the shared LibreOffice (lo_shared.py, one for every process) is turned off."""
    v = os.environ.get("MH_LO_RESIDENT", "").strip()
    if v in ("0", "1"):
        return v == "1"
    from meshpool_harness import lo_shared
    return sys.platform.startswith("linux") and not lo_shared.enabled()


def idle_s() -> float:
    from meshpool_harness import lowmem
    return max(5.0, lowmem.idle("MH_LO_IDLE_S", 120.0, floor=15.0))


def _group_kw() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | 0x08000000}   # no window
    return {"start_new_session": True}


_PY: dict = {}


def real_office(exe: str) -> bool:
    """A LibreOffice install, not a stand-in script: soffice.bin (soffice.bin.exe) beside it, or the Mac app layout."""
    try:
        here = Path(os.path.realpath(exe)).parent
    except OSError:
        return False
    return ((here / "soffice.bin").is_file() or (here / "soffice.bin.exe").is_file()
            or (here.name == "MacOS" and (here.parent / "Resources").is_dir() and (here.parent / "Info.plist").is_file()))


def lo_python(exe: str) -> str | None:
    """A Python that can import uno and drive this LibreOffice: its own (program/python, python.exe, or the Mac app's
    Resources/python), MH_LO_PYTHON, or for a system LibreOffice the system python3. Checked once per program."""
    try:
        st = os.stat(exe)
        key = (os.path.realpath(exe), st.st_mtime_ns)
    except OSError:
        return None
    if key in _PY:
        return _PY[key]
    from meshpool_harness.lo_run import soffice_env
    here = Path(exe).resolve().parent
    cands = [os.environ.get("MH_LO_PYTHON", ""), str(here / "python.exe"), str(here / "python"),
             str(here.parent / "Resources" / "python")]
    if not str(here).startswith(str(Path(__file__).resolve().parents[1])):   # a system copy, not the bundled one
        cands += ["/usr/bin/python3", shutil.which("python3") or "", sys.executable]   # Linux: python3-uno
    found, slow = None, False
    for c in dict.fromkeys(x for x in cands if x):
        if not os.path.isfile(c):
            continue
        try:
            # LibreOffice's own Python in a clean environment: with the app's PYTHONHOME and PYTHONPATH (the Mac
            # launcher sets both) it loads meshpool's standard library, packages and sitecustomize, not its own
            r = subprocess.run([c, "-c", "import uno"], capture_output=True, timeout=PY_CHECK_S,
                               stdin=subprocess.DEVNULL, env=soffice_env(),
                               **({"creationflags": 0x08000000} if os.name == "nt" else {}))
        except subprocess.TimeoutExpired:
            slow = True                                # not an answer: asked again next time, not remembered as "no"
            continue
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode == 0:
            found = c
            break
    if found or not slow:
        _PY[key] = found
    return found


class ConvertError(RuntimeError):
    pass


class Session:
    def __init__(self, exe: str, py: str):
        self.exe, self.py = exe, py
        self.lock = threading.Lock()
        self.office = self.worker = None
        self.profile: Path | None = None
        self.lines: queue.Queue | None = None
        self.last = time.time()
        self.next_id = 0
        self.starts = self.jobs = 0
        self.broken_until = 0.0
        self._idle: threading.Thread | None = None

    # ---------------------------------------------------------------- life
    def alive(self) -> bool:
        if not (self.office and self.worker and self.worker.poll() is None):
            return False
        # Windows: soffice.exe is a small launcher for soffice.bin; the worker (which is connected to the real
        # LibreOffice) is the better witness there, and a LibreOffice that is gone shows up as a broken link on the
        # next job, which _convert answers by starting afresh
        return os.name == "nt" or self.office.poll() is None

    def _start(self) -> None:
        """Start LibreOffice and the worker. The first start in this process may be slow (macOS checks a newly
        installed app): it waits COLD_START_S, and when LibreOffice did not answer in time it is tried once more."""
        from meshpool_harness import lo_run
        cold = self.starts == 0 and not lo_run.is_warm(self.exe)
        try:
            self._start_once(COLD_START_S if cold else START_S)
        except ConvertError as e:
            if not cold or "no uno" in str(e):
                raise
            self._start_once(START_S)                  # checked by now: the second start is quick
        lo_run.mark_warm(self.exe)

    def _start_once(self, wait: float) -> None:
        from engines.forge.common import _profile_fonts
        from meshpool_harness.lo_run import soffice_env
        env = soffice_env()
        self.profile = Path(tempfile.mkdtemp(prefix="meshpool-lo-"))
        _profile_fonts(self.profile)
        pipe = f"meshpool_{os.getpid()}_{uuid.uuid4().hex[:12]}"
        self.office = subprocess.Popen(
            [self.exe, f"-env:UserInstallation={self.profile.as_uri()}", "--headless", "--invisible", "--norestore",
             "--nologo", "--nodefault", "--nolockcheck", f"--accept=pipe,name={pipe};urp;StarOffice.ComponentContext"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, **_group_kw())
        from meshpool_harness.lo_run import trace
        trace("session", None, self.office.pid)
        self.worker = subprocess.Popen([self.py, str(WORKER), pipe, str(wait)], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
                                       bufsize=1, env=env, **_group_kw())
        self.lines = q = queue.Queue()
        out = self.worker.stdout

        def pump():
            for line in out:
                q.put(line)
            q.put(None)
        threading.Thread(target=pump, daemon=True, name="meshpool-lo-reader").start()
        first = self._read(wait + 10)
        if not first or not first.get("ready"):
            self._stop()
            raise ConvertError("the LibreOffice session did not start: " + str((first or {}).get("error", "no answer")))
        self.starts += 1

    def _stop(self) -> None:
        from engines.forge.common import _kill_tree
        w, o, prof = self.worker, self.office, self.profile
        self.worker = self.office = self.profile = None
        if w is not None:
            try:
                w.stdin.close()
            except OSError:
                pass
            if os.name == "nt":
                # closing stdin makes the worker end LibreOffice itself; on Windows that is the only way to also stop
                # soffice.bin when soffice.exe (the launcher whose process tree taskkill follows) has already gone
                try:
                    w.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    pass
            _kill_tree(w)
        if o is not None:
            _kill_tree(o)
            try:
                o.wait(timeout=10)
            except subprocess.TimeoutExpired:
                pass
        if prof is not None:
            shutil.rmtree(prof, ignore_errors=True)

    def close(self) -> None:
        with self.lock:
            self._stop()

    def _read(self, timeout: float):
        try:
            line = self.lines.get(timeout=max(0.1, timeout))
        except queue.Empty:
            return None
        if line is None:
            return None
        try:
            return json.loads(line)
        except ValueError:
            return {"ok": False, "error": "unreadable answer"}

    def _arm_idle(self) -> None:
        if self._idle is not None and self._idle.is_alive():
            return

        def watch():
            while True:
                time.sleep(min(30.0, idle_s() / 3))
                if self.office is None:
                    return
                if time.time() - self.last >= idle_s() and self.lock.acquire(blocking=False):
                    try:
                        if time.time() - self.last >= idle_s():
                            self._stop()
                            return
                    finally:
                        self.lock.release()
        self._idle = threading.Thread(target=watch, daemon=True, name="meshpool-lo-idle")
        self._idle.start()

    # ---------------------------------------------------------------- work
    def convert(self, src: str, out: str, ext: str, filt: str = "", options: str = "", infilter: str = "",
                recalc: bool = False, timeout: float = 240) -> None:
        # a long job (a 240 s deck render) must not make a preview or a recalculation wait its whole length first:
        # busy, the caller runs its own one-off conversion as before the kept session (review, 0.0.18)
        if not self.lock.acquire(timeout=max(1.0, min(float(timeout), BUSY_WAIT_S))):
            raise ConvertError("the LibreOffice session is busy")
        try:
            self._convert(src, out, ext, filt, options, infilter, recalc, timeout)
        finally:
            self.lock.release()

    def _convert(self, src, out, ext, filt, options, infilter, recalc, timeout) -> None:
        if time.time() < self.broken_until:
            raise ConvertError("the LibreOffice session failed recently")
        from meshpool_harness import incidents as IN
        if not self.alive():
            self._stop()
            try:
                self._start()
            except Exception as e:
                self.broken_until = time.time() + LO_RETRY_S
                IN.record("libreoffice", "session-start", "start", e, recovered=False,
                          action=f"one-off conversions for {int(LO_RETRY_S // 60)} minutes")
                raise
        try:
            self._send(src, out, ext, filt, options, infilter, recalc, timeout)
        except ConvertError as e:
            if str(e) == STUCK:
                IN.record("libreoffice", "session-stuck", "convert", e, recovered=False,
                          action="restarts on next use; this file converts one-off")
                raise
            if not (_BROKEN_LINK.search(str(e)) or str(e).startswith("the LibreOffice session stopped:")):
                raise
            self._stop()                                 # LibreOffice went away under the worker: once more, afresh
            try:
                self._start()
                self._send(src, out, ext, filt, options, infilter, recalc, timeout)
            except Exception as e2:
                IN.record("libreoffice", "session-broken", "convert", e2, recovered=False,
                          action="started it again and resent the job")
                raise
            IN.record("libreoffice", "session-broken", "convert", e, recovered=True,
                      action="started it again and resent the job")

    def _send(self, src, out, ext, filt, options, infilter, recalc, timeout) -> None:
        self.next_id += 1
        req = {"id": self.next_id, "src": src, "out": out, "ext": ext, "filter": filt, "options": options,
               "infilter": infilter, "recalc": recalc}
        try:
            self.worker.stdin.write(json.dumps(req) + "\n")
            self.worker.stdin.flush()
        except OSError as e:
            self._stop()
            raise ConvertError(f"the LibreOffice session stopped: {e}") from e
        rep = self._read(timeout)
        self.last = time.time()
        if rep is None or rep.get("id") != req["id"]:
            self._stop()                                 # stuck on a file, or gone: the next call starts afresh
            raise ConvertError(STUCK)
        self._arm_idle()
        if not rep.get("ok"):
            err = str(rep.get("error") or "conversion failed")
            if _BROKEN_LINK.search(err):
                self._stop()                             # the worker lost LibreOffice: the next call starts afresh
            raise ConvertError(err)
        self.jobs += 1


# the worker's own connection to LibreOffice is gone (LibreOffice crashed or quit under it): every
# job would fail the same way while both processes still run, so the session is replaced instead
_BROKEN_LINK = re.compile(r"DisposedException|Binary URP bridge|already disposed|connection (?:was )?(?:lost|closed|"
                          r"reset)|Broken pipe", re.I)

_SESSIONS: dict = {}
_LOCK = threading.Lock()
BUSY_WAIT_S = 30.0
STUCK = "the LibreOffice session stopped answering"
# self-healing from the incident log: a kept session that broke this many times in a day on this computer is turned
# off for the rest of that day; every conversion is then the one-off run, which has no LibreOffice Python in it
BREAK_LIMIT = 3
BREAK_WINDOW_S = 86400.0
_OFF_SAID: list = []


def tripped() -> bool:
    """The kept session broke BREAK_LIMIT times in BREAK_WINDOW_S (any meshpool process): leave it off for now.
    MH_LO_RESIDENT=1 set by hand keeps it on regardless."""
    if os.environ.get("MH_LO_RESIDENT", "").strip() == "1":
        return False
    from meshpool_harness import incidents as IN
    if not IN.tripped("libreoffice", ("session-start", "session-broken", "session-stuck"), BREAK_LIMIT,
                      BREAK_WINDOW_S):
        return False
    if not _OFF_SAID:
        _OFF_SAID.append(True)
        IN.record("libreoffice", "session-off", "breaker", recovered=True,
                  action="one-off conversions until the failures are a day old")
    return True


def session(exe: str) -> Session | None:
    if not enabled() or not exe or not real_office(exe) or tripped():
        return None
    with _LOCK:
        s = _SESSIONS.get(exe)
        if s is None:
            py = lo_python(exe)
            if not py:
                return None
            s = _SESSIONS[exe] = Session(exe, py)
        return s


def convert(exe: str, src: str, to: str, out_dir: str, timeout: float = 240, recalc: bool = False,
            infilter: str = "") -> Path | None:
    """Convert src the way `soffice --convert-to <to> --outdir <out_dir>` would, in the kept LibreOffice. Returns the
    file it wrote, or None when the session is not available or failed; the caller then runs the one-off command.
    The shared LibreOffice (lo_shared.py: one for every meshpool process) is asked first."""
    from meshpool_harness import lo_shared
    ends = time.monotonic() + float(timeout)
    if lo_shared.enabled():
        made = lo_shared.convert(exe, src, to, out_dir, timeout, infilter)
        if made is not None or not enabled():
            return made
        timeout = ends - time.monotonic()           # the shared and the kept LibreOffice share one deadline: each
        if timeout < 5:                              # with its own, a hung conversion took twice as long
            return None
    s = session(exe)
    if s is None:
        return None
    ext, filt, options = (str(to).split(":", 2) + ["", ""])[:3]
    out = Path(out_dir) / (Path(src).stem + "." + ext)
    part = out.with_name(f"{out.stem}.meshpool-{os.getpid()}-{uuid.uuid4().hex[:6]}.{ext}")   # never over src
    try:
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        s.convert(os.path.abspath(src), os.path.abspath(part), ext, filt, options, infilter, recalc, timeout)
        if not part.is_file():
            return None
        os.replace(part, out)
        return out
    except Exception:  # noqa: BLE001 - the one-off run is the fallback
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        return None


def stats() -> dict:
    return {exe: {"starts": s.starts, "jobs": s.jobs, "running": s.alive()} for exe, s in _SESSIONS.items()}


def close_all() -> None:
    for s in list(_SESSIONS.values()):
        try:
            s.close()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "lo_session.close_all")


def kill_all() -> None:
    """Stop every kept LibreOffice now, without waiting for a conversion in progress (the app is closing). A
    conversion that starts one after this is not orphaned: its worker ends LibreOffice once the app's pipe closes."""
    for s in list(_SESSIONS.values()):
        try:
            s._stop()
        except Exception as _e:  # noqa: BLE001
            swallowed(_e, "lo_session.kill_all")


atexit.register(close_all)
