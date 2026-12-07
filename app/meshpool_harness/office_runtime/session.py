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

START_S = 60.0
COLD_START_S = 180.0         # the first start in this process (macOS checks a newly installed app on its first start)
LO_RETRY_S = 600.0
PY_CHECK_S = 90.0            # "can this Python import uno": a cold start of LibreOffice's Python is slow on a Mac
WORKER = Path(__file__).with_name("lo_worker.py")


def enabled() -> bool:
    """The kept session (and so LibreOffice's Python) is used: MH_LO_RESIDENT=1 or 0 when set, else Linux only."""
    v = os.environ.get("MH_LO_RESIDENT", "").strip()
    if v in ("0", "1"):
        return v == "1"
    return sys.platform.startswith("linux")


def idle_s() -> float:
    try:
        return max(5.0, float(os.environ.get("MH_LO_IDLE_S", "120")))
    except ValueError:
        return 120.0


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


def pyuno_python_version(program: Path) -> str:
    """'3.12' when LibreOffice's pyuno (in its program folder) is linked against libpython3.12, else ''. A Python of
    another version can still import uno (pyuno then runs on that interpreter's symbols with a 3.12 build), which
    works by luck at best; the matching one is asked first."""
    import re
    for name in ("libpyuno.so", "libpyuno.dylib"):
        f = Path(program) / name
        try:
            with open(f, "rb") as fh:
                m = re.search(rb"libpython(3\.\d+)", fh.read(4 << 20))
        except OSError:
            continue
        if m:
            return m.group(1).decode()
    return ""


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
    from meshpool_harness.office_runtime.proc import soffice_env
    here = Path(exe).resolve().parent
    cands = [os.environ.get("MH_LO_PYTHON", ""), str(here / "python.exe"), str(here / "python"),
             str(here.parent / "Resources" / "python")]
    if not str(here).startswith(str(Path(__file__).resolve().parents[2])):   # a system copy, not the bundled one
        want = pyuno_python_version(here)
        if want:                     # Linux: the Python pyuno was built for first, so one runtime is in the process
            cands += [f"/usr/bin/python{want}", shutil.which(f"python{want}") or ""]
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
    def __init__(self, exe: str, py: str, profile_dir: str | Path | None = None):
        self.exe, self.py = exe, py
        self.profile_dir = Path(profile_dir) if profile_dir else None   # a fresh copy of the pristine profile here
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
        from meshpool_harness.office_runtime import proc as lo_run
        cold = self.starts == 0 and not lo_run.is_warm(self.exe)
        try:
            self._start_once(COLD_START_S if cold else START_S)
        except ConvertError as e:
            if not cold or "no uno" in str(e):
                raise
            self._start_once(START_S)                  # checked by now: the second start is quick
        lo_run.mark_warm(self.exe)

    def _start_once(self, wait: float) -> None:
        from meshpool_harness.office_runtime import profile as P
        from meshpool_harness.office_runtime.proc import soffice_env
        env = soffice_env()
        if self.profile_dir is not None:
            self.profile = P.working_copy(self.exe, self.profile_dir)   # started once already: no first-start restart
        else:
            self.profile = Path(tempfile.mkdtemp(prefix="meshpool-lo-"))
            P.write_files(self.profile)
        pipe = f"meshpool_{os.getpid()}_{uuid.uuid4().hex[:12]}"
        self.office = subprocess.Popen(
            [self.exe, f"-env:UserInstallation={self.profile.as_uri()}", "--headless", "--invisible", "--norestore",
             "--nologo", "--nodefault", "--nolockcheck", f"--accept=pipe,name={pipe};urp;StarOffice.ComponentContext"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env, **_group_kw())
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
        from meshpool_harness.office_runtime.proc import kill_tree as _kill_tree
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
        if not self.alive():
            self._stop()
            try:
                self._start()
            except Exception:
                self.broken_until = time.time() + LO_RETRY_S
                raise
        try:
            self._send(src, out, ext, filt, options, infilter, recalc, timeout)
        except ConvertError as e:
            if not (_BROKEN_LINK.search(str(e)) or str(e).startswith("the LibreOffice session stopped:")):
                raise
            self._stop()                                 # LibreOffice went away under the worker: once more, afresh
            self._start()
            self._send(src, out, ext, filt, options, infilter, recalc, timeout)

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
            raise ConvertError("the LibreOffice session stopped answering")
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


def session(exe: str) -> Session | None:
    if not enabled() or not exe or not real_office(exe):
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
    """The old entry point: convert src as `soffice --convert-to <to> --outdir <out_dir>` would, now through
    office_runtime.convert (the one LibreOffice, its queue and cache, on every platform). Returns the file written,
    or None when it failed; the caller's own fallback then runs. exe is the one office_runtime resolves."""
    from meshpool_harness import office_runtime
    try:
        return office_runtime.convert(src, to, out_dir, timeout=timeout, recalc=recalc, infilter=infilter,
                                      exe=exe or None)
    except Exception:  # noqa: BLE001 - the caller reports the failure its own way
        return None


def stats() -> dict:
    """{exe: {starts, jobs, running}} for the LibreOffice this process runs itself (office_runtime's own engines)."""
    from meshpool_harness import office_runtime
    out = {exe: {"starts": s.starts, "jobs": s.jobs, "running": s.alive()} for exe, s in _SESSIONS.items()}
    for exe, e in office_runtime._LOCAL.items():
        out[exe] = {"starts": e.launches, "jobs": e.conversions, "running": bool(e.uno and e.uno.running()),
                    "driver": e.driver().name}
    return out


def _engine_sessions() -> list:
    try:
        from meshpool_harness import office_runtime
        return [e.uno.session for e in list(office_runtime._LOCAL.values()) if e.uno is not None]
    except Exception:  # noqa: BLE001
        return []


def close_all() -> None:
    for s in list(_SESSIONS.values()) + _engine_sessions():
        try:
            s.close()
        except Exception:  # noqa: BLE001
            pass


def kill_all() -> None:
    """Stop every kept LibreOffice now, without waiting for a conversion in progress (the app is closing). A
    conversion that starts one after this is not orphaned: its worker ends LibreOffice once the app's pipe closes."""
    for s in list(_SESSIONS.values()) + _engine_sessions():
        try:
            s._stop()
        except Exception:  # noqa: BLE001
            pass


atexit.register(close_all)
