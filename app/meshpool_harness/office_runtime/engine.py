"""Runs conversions in one LibreOffice, one at a time, with the drivers below. Used by the broker (one per app session)
and, where the broker cannot be reached, by the calling process itself.

Drivers
- uno:    one LibreOffice kept running with --accept and a worker in LibreOffice's own Python (lo_worker.py) that
          converts each file in it. Linux by default (MH_LO_RESIDENT=1/0 forces it on/off anywhere). Never on a Mac or
          Windows by default: LibreOffice's Python crashed there and every crash put up a system error window.
- oneoff: `soffice --convert-to` per file, on the runner's own copy of the pre-started profile, so there is no
          first-start restart, and never two at once on that profile.

On a hang or crash the whole LibreOffice process tree is killed, LibreOffice is started again once and the file is
tried once more. A kept LibreOffice that fails twice in a row is left alone for LO_RETRY_S (the one-off driver does
the work meanwhile). It is also replaced after RECYCLE_JOBS conversions or when its processes use more than
RSS_LIMIT_MB of memory, so a long session never grows without bound.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path


def _num(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


RECYCLE_JOBS = int(_num("MH_OFFICE_RECYCLE_JOBS", 200))
RSS_LIMIT_MB = _num("MH_OFFICE_RSS_MB", 1500)
LO_RETRY_S = 600.0


class ConvertFailed(subprocess.CalledProcessError):
    """What office_runtime.convert raises when LibreOffice ran but did not make the file, after one restart and one
    more try. A CalledProcessError, as the one-off runs raised before, so callers that handled those still do; str()
    and .reason are the plain reason."""

    def __init__(self, reason: str):
        super().__init__(1, ["soffice"])
        self.reason = reason

    def __str__(self) -> str:
        return self.reason


class Failed(RuntimeError):
    """A conversion that LibreOffice did not finish. str() is the reason in plain words."""

    def __init__(self, reason: str, transient: bool = False):
        super().__init__(reason)
        self.transient = transient


def tree_rss(pid: int) -> int:
    """Resident memory, in bytes, of a process and everything it started (0 when it cannot be read)."""
    try:
        import psutil
        try:
            p = psutil.Process(pid)
            return sum(x.memory_info().rss for x in [p, *p.children(recursive=True)])
        except psutil.Error:
            return 0
    except ImportError:
        pass
    if not os.path.isdir("/proc"):
        return 0
    total = 0
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat", encoding="ascii", errors="replace") as fh:
                fields = fh.read().rsplit(")", 1)[1].split()
            if int(fields[2]) != pid and int(d) != pid:        # field 5 of stat: the process group
                continue
            with open(f"/proc/{d}/status", encoding="ascii", errors="replace") as fh:
                for line in fh:
                    if line.startswith("VmRSS:"):
                        total += int(line.split()[1]) * 1024
                        break
        except (OSError, ValueError, IndexError):
            continue
    return total


def _split(to: str) -> tuple[str, str, str]:
    ext, filt, options = (str(to).split(":", 2) + ["", ""])[:3]
    return ext, filt, options


class OneOff:
    name = "oneoff"

    def __init__(self, exe: str, workdir: Path | None):
        self.exe = exe
        self.workdir = workdir
        self.profile: Path | None = None
        self.launches = 0

    def _profile(self) -> Path:
        from meshpool_harness.office_runtime import profile as P
        if self.profile is None or not self.profile.is_dir():
            self.profile = P.working_copy(self.exe, (self.workdir / "oneoff-profile") if self.workdir else None)
        return self.profile

    def convert(self, src: str, out: Path, to: str, recalc: bool, infilter: str, timeout: float) -> None:
        from meshpool_harness.office_runtime import proc
        prof = self._profile()
        tmp = Path(tempfile.mkdtemp(prefix="meshpool-conv-", dir=str(self.workdir) if self.workdir else None))
        try:
            cmd = [self.exe, f"-env:UserInstallation={prof.as_uri()}", "--headless", "--norestore", "--nologo",
                   "--nodefault", "--nolockcheck"]
            if infilter:
                cmd.append(f"--infilter={infilter}")
            cmd += ["--convert-to", to, "--outdir", str(tmp), str(src)]
            self.launches += 1
            try:
                r = proc._run_once(cmd, timeout)                 # one try: the engine restarts and retries once
                proc.mark_warm(self.exe)
            except subprocess.TimeoutExpired:
                self.reset()
                raise Failed(f"LibreOffice did not finish within {int(timeout)} s", transient=True) from None
            made = tmp / (Path(src).stem + "." + _split(to)[0])
            if not made.is_file():
                self.reset()                                   # a failed run may have left the profile half written
                raise Failed(proc.failure_reason(r.returncode, r.stderr or r.stdout, self.exe),
                             transient=isinstance(r.returncode, int) and r.returncode < 0)
            os.replace(made, out)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def reset(self) -> None:
        if self.profile is not None:
            shutil.rmtree(self.profile, ignore_errors=True)
            self.profile = None

    def close(self) -> None:
        self.reset()

    def running(self) -> bool:
        return False


class Uno:
    name = "uno"

    def __init__(self, exe: str, py: str, workdir: Path | None):
        from meshpool_harness.office_runtime import session as uno
        self.session = uno.Session(exe, py, (workdir / "uno-profile") if workdir else None)
        self.base_jobs = 0

    @property
    def launches(self) -> int:
        return self.session.starts

    def convert(self, src: str, out: Path, to: str, recalc: bool, infilter: str, timeout: float) -> None:
        from meshpool_harness.office_runtime import session as uno
        ext, filt, options = _split(to)
        part = out.with_name(f"{out.stem}.meshpool-{os.getpid()}-{uuid.uuid4().hex[:6]}.{ext}")
        s = self.session
        try:
            with s.lock:
                s.broken_until = 0.0                           # the engine decides when to stop trying, not the session
                s._convert(os.path.abspath(src), os.path.abspath(part), ext, filt, options, infilter, recalc, timeout)
            if not part.is_file():
                raise Failed("LibreOffice ended without making the file")
            os.replace(part, out)
        except uno.ConvertError as e:
            msg = str(e)
            transient = any(w in msg for w in ("stopped", "did not start", "broken", "Disposed", "bridge"))
            raise Failed(msg, transient=transient) from None
        finally:
            part.unlink(missing_ok=True)
        self._maybe_recycle()

    def _maybe_recycle(self) -> None:
        s = self.session
        if s.office is None:
            return
        if s.jobs - self.base_jobs >= RECYCLE_JOBS or tree_rss(s.office.pid) > RSS_LIMIT_MB * (1 << 20):
            self.reset()

    def reset(self) -> None:
        self.session.close()
        self.base_jobs = self.session.jobs

    def close(self) -> None:
        self.reset()

    def running(self) -> bool:
        return self.session.alive()


class Engine:
    """One LibreOffice for one runner. Not thread-safe by itself: the caller (broker queue, or the in-process lock
    in office_runtime) runs one conversion at a time."""

    def __init__(self, exe: str, workdir: Path | None = None):
        from meshpool_harness.office_runtime import session as uno
        self.exe = exe
        self.workdir = Path(workdir) if workdir else None
        if self.workdir:
            self.workdir.mkdir(parents=True, exist_ok=True)
        self.oneoff = OneOff(exe, self.workdir)
        self.uno: Uno | None = None
        if uno.enabled() and uno.real_office(exe):
            py = uno.lo_python(exe)
            if py:
                self.uno = Uno(exe, py, self.workdir)
        self.uno_failures = 0
        self.uno_off_until = 0.0
        self.conversions = 0
        self.restarts = 0
        self.lock = threading.Lock()

    @property
    def launches(self) -> int:
        return self.oneoff.launches + (self.uno.launches if self.uno else 0)

    def driver(self):
        if self.uno is not None and time.time() >= self.uno_off_until:
            return self.uno
        return self.oneoff

    def convert(self, src: str, to: str, out_dir: str, timeout: float = 240, recalc: bool = False,
                infilter: str = "") -> Path:
        """Convert src as `soffice --convert-to <to> --outdir <out_dir>` would. Returns the file written. Raises
        Failed with the reason when LibreOffice could not do it after one restart and one more try."""
        if not os.path.isfile(src):
            raise Failed(f"no such file: {src}")
        Path(out_dir).mkdir(parents=True, exist_ok=True)
        out = Path(out_dir) / (Path(src).stem + "." + _split(to)[0])
        drv = self.driver()
        try:
            drv.convert(src, out, to, recalc, infilter, timeout)
        except Failed as first:
            if not first.transient:
                if drv is self.uno:                            # a file the kept LibreOffice refused: one-off once
                    self.oneoff.convert(src, out, to, recalc, infilter, timeout)
                    self.conversions += 1
                    return out
                raise
            drv.reset()                                        # whole tree killed; started again on the retry
            self.restarts += 1
            try:
                drv.convert(src, out, to, recalc, infilter, timeout)
            except Failed:
                if drv is not self.uno:
                    raise
                self.uno_failures += 1
                if self.uno_failures >= 2:
                    self.uno_off_until = time.time() + LO_RETRY_S
                self.uno.reset()
                self.oneoff.convert(src, out, to, recalc, infilter, timeout)
                self.conversions += 1
                return out
        if drv is self.uno:
            self.uno_failures = 0                              # the kept LibreOffice did the job itself
        self.conversions += 1
        return out

    def stats(self) -> dict:
        return {"exe": self.exe, "driver": self.driver().name, "launches": self.launches,
                "conversions": self.conversions, "restarts": self.restarts,
                "running": bool(self.uno and self.uno.running()),
                "rss_mb": round(tree_rss(self.uno.session.office.pid) / (1 << 20), 1)
                if self.uno and self.uno.session.office else 0.0}

    def close(self) -> None:
        for d in (self.uno, self.oneoff):
            if d is not None:
                try:
                    d.close()
                except Exception:  # noqa: BLE001
                    pass
