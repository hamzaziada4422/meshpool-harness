"""One LibreOffice for every meshpool process on this computer, without LibreOffice's own Python.

Before this, each process that converted a file started a LibreOffice of its own: the office tools server, every deck
or workbook job, and every `python -m engines.sheets.check` a workbook job runs to check its file (a new process each
time). On Linux each of those started a kept session (lo_session.py) with a fresh profile, which LibreOffice
restarts once on first use, so each start was two soffice.bin; on a Mac and on Windows every conversion was a one-off
`soffice --convert-to`. Two workbook jobs at once made 42 starts and 104 soffice.bin processes.

Here one LibreOffice runs headless with a profile of its own (made once, kept between starts), and every process
hands it each conversion over LibreOffice's own single-instance pipe: the same message a second `soffice --convert-to`
sends to a LibreOffice that is already running (desktop/source/app/officeipcthread.cxx), written straight to the pipe,
so no process is started per conversion and LibreOffice's Python (which crashed on Macs) is never used.

- The pipe: an AF_UNIX socket /tmp/OSL_PIPE_<uid>_SingleOfficeIPC_<hash> (a named pipe \\\\.\\pipe\\OSL_PIPE_<user>_...
  on Windows), where <hash> is the MD5 of the profile's URL in UTF-16, each byte in hex without its leading zero.
  LibreOffice answers "InternalIPC::SendArguments"; meshpool sends "InternalIPC::Arguments" with the working folder
  and the command's arguments; LibreOffice converts, then answers "InternalIPC::ProcessingDone".
- One conversion at a time across all processes (a lock file): LibreOffice converts one file at a time anyway, and
  two senders at once lost files in a test. A caller waits up to WAIT_S for its turn, then runs its own one-off.
- Started on first use by a small owner process (this module, run with -c) that starts LibreOffice, notices when it
  quits, and stops it after MH_LO_IDLE_S seconds unused (default 120). The app stops it when it closes.
- A conversion that makes no file, or a LibreOffice that does not answer, returns None and the caller runs the one-off
  conversion as before, which also says why a file cannot be converted. A LibreOffice that took longer than the
  caller's timeout is stopped; the next conversion starts a new one. One that could not start is not tried again for
  RETRY_S by any process.
- On by default on Linux only. On a Mac the shared LibreOffice died with "libc++abi: terminating due to uncaught
  exception com::sun::star::uno::..." (M4 MacBook Air, Dec 2026): an error inside one handed-over conversion ended the
  LibreOffice every process was using, and every conversion in flight with it. A one-off `soffice --convert-to` per
  conversion, as Hermes Agent's office skills run it, loses only that conversion, which lo_run.run_soffice runs again
  in a new profile; lo_run.gate keeps the number of LibreOffice runs at once down instead. Windows is off for the same
  reason (its pipe is the least tested part).
- MH_LO_SHARED=1 turns it on anywhere, MH_LO_SHARED=0 off.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
WAIT_S = 180.0              # the longest a conversion waits for another process's conversion to finish
START_S = 60.0
COLD_START_S = 180.0        # the first start after an install (macOS checks a new app) or of a new profile
RETRY_S = 600.0
POLL_S = 1.0

# A blank text document held open, hidden: LibreOffice quits after a handed-over conversion when it has no document
# open (DispatchWatcher: "we don't have any task open so we have to shutdown ourself").
KEEP_OPEN = "private:factory/swriter"

ASK, ARGS, DONE = b"InternalIPC::SendArguments", b"InternalIPC::Arguments", b"InternalIPC::ProcessingDone"


def enabled() -> bool:
    v = os.environ.get("MH_LO_SHARED", "").strip()
    return v == "1" if v in ("0", "1") else sys.platform.startswith("linux")


def idle_s() -> float:
    from meshpool_harness import lowmem
    return max(5.0, lowmem.idle("MH_LO_IDLE_S", 120.0, floor=15.0))


# ---------------------------------------------------------------- where it lives
def _root() -> Path:
    """Per user, outside meshpool's data folder: the profile's URL is part of the pipe's name and must not hold spaces
    or other characters that are written differently in a URL (macOS's Application Support has a space)."""
    if os.environ.get("MH_LO_SHARED_DIR"):             # tests: a folder of their own
        return Path(os.path.realpath(os.environ["MH_LO_SHARED_DIR"]))
    who = str(os.getuid()) if hasattr(os, "getuid") else (os.environ.get("USERNAME") or "user")
    # the real path (macOS: /var is a link to /private/var), so the URL is the one LibreOffice names its pipe after
    return Path(os.path.realpath(tempfile.gettempdir())) / f"meshpool-lo-{who}"


def _dir(exe: str) -> Path:
    """One folder per LibreOffice program (path, size and date): two versions never share a profile."""
    try:
        st = os.stat(exe)
        sig = f"{os.path.realpath(exe)}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        sig = exe
    return _root() / hashlib.sha1(sig.encode("utf-8")).hexdigest()[:12]


def profile_url(d: Path) -> str:
    return (d / "profile").as_uri()


def pipe_hash(url: str) -> str:
    """LibreOffice's CreateMD5FromString: MD5 of the UTF-16 string, each byte as hex without its leading zero."""
    return "".join(format(b, "x") for b in hashlib.md5(url.encode("utf-16-le")).digest())


def pipe_name(d: Path) -> str:
    return "SingleOfficeIPC_" + pipe_hash(profile_url(d))


def ready_name(d: Path) -> str:
    """The --accept pipe LibreOffice opens once it has started up (never connected to: it only says "ready"). A
    command handed over before that is taken as LibreOffice's own start-up command, and LibreOffice quits after it."""
    return "meshpool_ready_" + pipe_hash(profile_url(d))[:16]


def _socket_path(d: Path, name: str = "") -> str | None:
    """Unix: osl's pipe folder is /tmp when it can be written, else /var/tmp."""
    base = "/tmp" if os.access("/tmp", os.W_OK) else "/var/tmp"
    return f"{base}/OSL_PIPE_{os.getuid()}_{name or pipe_name(d)}"


def _ready(d: Path) -> bool:
    if os.name == "nt":
        return _win_pipe(d, ready_name(d)) is not None
    return os.path.exists(_socket_path(d, ready_name(d)))


def _win_pipe(d: Path, name: str = "") -> str | None:
    """Windows: osl puts the user's identity in the name; found by its end among the open pipes."""
    end = "_" + (name or pipe_name(d))
    try:
        names = os.listdir("\\\\.\\pipe\\")
    except OSError:
        return None
    hit = next((n for n in names if n.endswith(end) and n.upper().startswith("OSL_PIPE_")), None)
    return "\\\\.\\pipe\\" + hit if hit else None


# ---------------------------------------------------------------- lock across processes
@contextlib.contextmanager
def _lock(path: Path, wait: float):
    """An exclusive lock on a file, given up after wait seconds. Yields True when held, False when not."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")
    held = False
    try:
        end = time.time() + max(0.0, wait)
        while True:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                held = True
                break
            except OSError:
                if time.time() >= end:
                    break
                time.sleep(0.05)
        yield held
    finally:
        if held:
            try:
                if os.name == "nt":
                    import msvcrt
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except OSError:
                pass
        fh.close()


# ---------------------------------------------------------------- the pipe
class _Unix:
    def __init__(self, path: str, timeout: float):
        self.s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.s.settimeout(timeout)
        try:
            self.s.connect(path)
        except OSError:
            self.s.close()
            raise

    def send(self, b: bytes) -> None:
        self.s.sendall(b)

    def recv(self, timeout: float) -> bytes:
        self.s.settimeout(max(0.1, timeout))
        return self.s.recv(4096)

    def close(self) -> None:
        try:
            self.s.close()
        except OSError:
            pass


class _Win:
    """A Windows named pipe opened as a file. A read has no timeout of its own: it runs in a thread, and a
    LibreOffice that does not answer in time is stopped, which ends the read."""

    def __init__(self, path: str, timeout: float):
        self.f = open(path, "r+b", buffering=0)

    def send(self, b: bytes) -> None:
        self.f.write(b)

    def recv(self, timeout: float) -> bytes:
        box: list = []
        t = threading.Thread(target=lambda: box.append(self._read()), daemon=True)
        t.start()
        t.join(max(0.1, timeout))
        if t.is_alive() or not box:
            raise TimeoutError("no answer")
        if isinstance(box[0], BaseException):
            raise box[0]
        return box[0]

    def _read(self):
        try:
            return self.f.read(4096)
        except BaseException as e:  # noqa: BLE001
            return e

    def close(self) -> None:
        try:
            self.f.close()
        except OSError:
            pass


def _connect(d: Path, timeout: float = 5.0):
    try:
        if os.name == "nt":
            p = _win_pipe(d)
            return _Win(p, timeout) if p else None
        p = _socket_path(d)
        return _Unix(p, timeout) if p and os.path.exists(p) else None
    except OSError:
        return None


def _ends_with_turn() -> None:
    from meshpool_harness import proctree
    if proctree.stopped():
        raise proctree.Stopped("soffice", 0)


def _until_nul(conn, timeout: float) -> bytes:
    buf, end = b"", time.time() + timeout
    while b"\0" not in buf:
        left = end - time.time()
        if left <= 0:
            raise TimeoutError("no answer")
        _ends_with_turn()
        try:
            chunk = conn.recv(left if os.name == "nt" else min(left, 0.25))      # (a Windows pipe is read whole)
        except TimeoutError:
            if left > 0.25 and os.name != "nt":
                continue
            raise
        if not chunk:
            raise ConnectionError("LibreOffice closed the pipe")
        buf += chunk
    return buf.split(b"\0", 1)[0]


def _esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace(",", "\\,").replace("\0", "\\0")


def message(cwd: str, args: list[str]) -> bytes:
    """What a second soffice sends: the working folder's URL after "1", then each argument after a comma."""
    body = "1" + _esc(Path(cwd).resolve().as_uri()) + "".join("," + _esc(str(a)) for a in args)
    return ARGS + body.encode("utf-8") + b"\0"


def _hand_over(conn, cwd: str, args: list[str], timeout: float) -> None:
    if _until_nul(conn, 30.0) != ASK:
        raise ConnectionError("not LibreOffice's pipe")
    conn.send(message(cwd, args))
    if _until_nul(conn, timeout) != DONE:
        raise ConnectionError("LibreOffice did not finish")


# ---------------------------------------------------------------- the owner process
def _state(d: Path) -> dict:
    try:
        return json.loads((d / "state.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _ctime(pid) -> float | None:
    """When a process started (psutil), or None. Kept with each pid in state.json: a pid is a number the system hands
    out again, so a stale state.json (a crash, a restart of the computer) must never make us stop a process that
    merely got the same number."""
    try:
        import psutil
        return round(psutil.Process(int(pid)).create_time(), 2)
    except Exception:  # noqa: BLE001
        return None


def _same(pid, st: dict | None) -> bool:
    """pid still names the process state.json recorded: same start time. A state without start times (written by an
    older meshpool) is trusted only for a process that is LibreOffice or one of our own owner processes."""
    if not pid or int(pid) <= 1:
        return False
    try:
        import psutil
        p = psutil.Process(int(pid))
        want = ((st or {}).get("ct") or {}).get(str(int(pid)))
        if want is not None:
            return abs(p.create_time() - float(want)) < 1.0
        name = (p.name() or "").lower()
        return name.startswith(("soffice", "oosplash")) or "lo_shared" in " ".join(p.cmdline() or [])
    except Exception:  # noqa: BLE001
        return False


def _alive(pid, st: dict | None = None) -> bool:
    try:
        import psutil
        if not (bool(pid) and psutil.pid_exists(int(pid)) and psutil.Process(int(pid)).status() != "zombie"):
            return False
        return st is None or _same(pid, st)
    except Exception:  # noqa: BLE001
        return False


def _kill_pids(pids, st: dict | None = None) -> None:
    """Stop these processes and what they started. With st (a state.json), only those that are still the processes it
    recorded: never one that reused a number."""
    import psutil
    procs = []
    for pid in pids or []:
        try:
            if not pid or int(pid) <= 1 or (st is not None and not _same(pid, st)):
                continue
            p = psutil.Process(int(pid))
            procs += [p] + p.children(recursive=True)
        except Exception:  # noqa: BLE001
            continue
    for p in procs:
        try:
            p.kill()
        except Exception:  # noqa: BLE001, S110
            pass
    end = time.monotonic() + 10
    while procs and time.monotonic() < end:                    # one that ended but was not collected yet (a slow init,
        procs = [p for p in procs if _alive(p.pid) and p.is_running()]        # a container) is gone too: psutil's own
        if procs:                                              # wait took the full ten seconds of closing for it
            time.sleep(0.05)


def _group_kw() -> dict:
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | 0x08000000}   # no window
    return {"start_new_session": True}


def _own(exe: str, d: str) -> None:
    """The owner process: start LibreOffice, then wait. It ends when LibreOffice quits (or is stopped by a caller
    whose conversion ran out of time), and stops LibreOffice once nobody has used it for MH_LO_IDLE_S seconds."""
    from meshpool_harness import lo_run
    d = Path(d)
    said = open(d / "office.log", "wb")                # what LibreOffice says, for the incident when it dies
    office = lo_run.start(                             # an owner that is killed takes its LibreOffice with it
        [exe, f"-env:UserInstallation={profile_url(d)}", "--headless", "--invisible", "--norestore", "--nologo",
         "--nodefault", "--nolockcheck", f"--accept=pipe,name={ready_name(d)};urp;", KEEP_OPEN],
        stdin=subprocess.DEVNULL, stdout=said, stderr=said, env=lo_run.soffice_env(),
        cwd=str(d), **_group_kw())
    said.close()
    pids = {office.pid}
    st = {"owner": os.getpid(), "office": office.pid, "pids": sorted(pids), "started": time.time(), "exe": exe,
          "ct": {str(pid): ct for pid in (os.getpid(), office.pid) if (ct := _ctime(pid)) is not None}}
    (d / "state.json").write_text(json.dumps(st), encoding="utf-8")
    try:
        while True:
            time.sleep(POLL_S)
            try:
                import psutil
                kids = {c.pid for c in psutil.Process(office.pid).children(recursive=True)}
                if not kids <= pids:
                    for k in kids - pids:
                        ct = _ctime(k)
                        if ct is not None:
                            st["ct"][str(k)] = ct
                    pids |= kids
                    st["pids"] = sorted(pids)
                    (d / "state.json").write_text(json.dumps(st), encoding="utf-8")
            except Exception:  # noqa: BLE001, S110 - psutil could not read the tree this time
                pass
            # Windows: soffice.exe may leave soffice.bin running on its own, so any of them alive counts
            if office.poll() is not None and not any(_alive(p) for p in pids - {office.pid}):
                lo_run.trace("shared-exit", None, office.pid, rc=office.returncode,
                             seconds=round(time.time() - st["started"], 1), stderr=said_tail(d))
                return
            if _state(d).get("owner") != os.getpid():
                return                                 # a caller stopped it and a new one may be starting
            try:
                used = (d / "used").stat().st_mtime
            except OSError:
                used = st["started"]
            from meshpool_harness.lo_session import recycle_mb, tree_mb
            big = recycle_mb() > 0 and tree_mb(office.pid) > recycle_mb()
            if big or time.time() - used >= idle_s():
                # unused for a while, or grown past MH_LO_RECYCLE_MB (a long-lived LibreOffice grew to 1 GB in the
                # soak): stopped between two conversions; the next one starts a fresh LibreOffice
                with _lock(d / "lock", 0) as held:     # never in the middle of someone's conversion, and stopped
                    if held:                           # before the lock is let go, so no one hands it a job meanwhile
                        if big:
                            lo_run.trace("shared-recycle", None, office.pid, rss_mb=round(tree_mb(office.pid), 1))
                        _kill_pids(pids, st)
                        lo_run.kill_tree(office)
                        return
    finally:
        _kill_pids(pids, st)
        lo_run.kill_tree(office)
        lo_run.unwatch(office)
        if _state(d).get("owner") == os.getpid():
            (d / "state.json").unlink(missing_ok=True)


def said_tail(d: Path, n: int = 400) -> str:
    """The end of what the shared LibreOffice printed (office.log), without its javaldx lines."""
    from meshpool_harness import lo_run
    try:
        return lo_run.quiet_tail((Path(d) / "office.log").read_text(encoding="utf-8", errors="replace"), n)
    except OSError:
        return ""


def _owner_cmd(exe: str, d: Path) -> list[str]:
    py = sys.executable
    if os.name == "nt":
        w = Path(py).with_name("pythonw.exe")
        py = str(w) if w.exists() else py
    boot = (f"import sys; sys.path.insert(0, {str(APP)!r}); "
            "from meshpool_harness import lo_shared; lo_shared._own(sys.argv[1], sys.argv[2])")
    return [py, *(["-P"] if sys.version_info >= (3, 11) else []), "-c", boot, exe, str(d)]


def _no_sockets(d: Path) -> None:
    """A LibreOffice that was killed leaves its sockets behind, and for a moment they still take a connection: the next
    file went to the one that was dying."""
    if os.name != "nt":
        for name in (pipe_name(d), ready_name(d)):
            with contextlib.suppress(OSError):
                os.unlink(_socket_path(d, name))


def _start(exe: str, d: Path) -> None:
    from engines.forge.common import _profile_fonts
    prof = d / "profile"
    if not (prof / "user").is_dir():
        _profile_fonts(prof)                           # meshpool's fonts and always-recalculate, once per profile
    (d / "state.json").unlink(missing_ok=True)
    _no_sockets(d)
    pr = subprocess.Popen(_owner_cmd(exe, d), stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, cwd=str(d), **_group_kw())
    from meshpool_harness import lo_run
    lo_run.trace("shared", None, pr.pid)


def stop(exe: str | None = None) -> None:
    """Stop the shared LibreOffice (the app is closing). Waits for a conversion in progress up to 30 seconds."""
    dirs = [_dir(exe)] if exe else ([p for p in _root().iterdir() if p.is_dir()] if _root().is_dir() else [])
    for d in dirs:
        with _lock(d / "lock", 30):
            st = _state(d)
            if st:
                (d / "state.json").unlink(missing_ok=True)
                _kill_pids([st.get("owner")] + list(st.get("pids") or []), st)


def end_for(tmp: str, since: float, until: float | None = None) -> int:
    """Stop: end the LibreOffice that converts a file for a command of the turn that ran from since to until (soffice in its shell),
    and one that the turn started and nobody uses. The one that works for an earlier command goes on. tmp: the temporary folder the
    chat's commands have, where that LibreOffice lives (_root). The lock and the half file of one that was ended go too: the file
    was "open in LibreOffice" for ever. Returns how many it ended or saw starting."""
    n, until = 0, until or time.time() + 1
    for d in Path(tmp).glob("meshpool-lo-*/*") if tmp else ():
        st = _state(d)
        try:
            at = float((d / "client").read_text(encoding="ascii"))
        except (OSError, ValueError):
            at = float(st.get("started") or 0)
        if not since <= at < until:
            continue
        n += 1
        if st:                                         # (else: it is just starting, look again)
            (d / "client").unlink(missing_ok=True)
            _kill(d)
    from meshpool_harness import lo_run
    for f in Path(tmp).glob("meshpool-run-*.json") if tmp else ():       # what it was writing when it was ended
        with contextlib.suppress(OSError, ValueError, KeyError):
            note = json.loads(f.read_text(encoding="utf-8"))
            if since <= note["t0"] < until and lo_run.clear_after(note):
                f.unlink(missing_ok=True)
    return n


def _kill(d: Path) -> None:
    st = _state(d)
    (d / "state.json").unlink(missing_ok=True)
    _kill_pids([st.get("owner")] + list(st.get("pids") or []), st)
    _no_sockets(d)


def _broken(d: Path) -> bool:
    try:
        return time.time() - (d / "broken").stat().st_mtime < RETRY_S
    except OSError:
        return False


# ---------------------------------------------------------------- converting
_STARTED: set = set()      # programs this process saw start once (a later start is not a cold one)


def _wait_connect(d: Path, wait: float):
    t0, ready_at = time.time(), None
    while time.time() - t0 < wait:
        _ends_with_turn()                              # it goes on starting, for the next file
        ready = _ready(d)
        conn = _connect(d) if ready else None
        if conn is not None:
            return conn
        if ready:
            ready_at = ready_at or time.time()
            if time.time() - ready_at > 15:
                return None                            # started, but its pipe is not where it was looked for
        if time.time() - t0 > 10 and not _alive((st := _state(d)).get("owner"), st):
            return None                                # the owner is gone (LibreOffice quit at once)
        time.sleep(0.1)
    return None


def _send(exe: str, d: Path, cwd: str, args: list[str], timeout: float) -> bool:
    """Hand one command to the shared LibreOffice, starting it when none runs. True when LibreOffice says it is
    done. Called with the lock held."""
    from meshpool_harness import incidents as IN
    from meshpool_harness.proctree import Stopped
    _ends_with_turn()
    conn = _connect(d)
    if conn is None:
        st = _state(d)
        if _alive(st.get("owner"), st):
            _kill(d)                                   # its owner runs but its pipe is gone: start afresh
        _start(exe, d)
        from meshpool_harness import lo_run
        wait = START_S if (exe in _STARTED or lo_run.is_warm(exe)) else COLD_START_S
        conn = _wait_connect(d, wait)
        if conn is None:
            _kill(d)
            (d / "broken").touch()
            IN.record("libreoffice", "shared-start", "start", msg=f"no pipe after {int(wait)} s", recovered=False,
                      action=f"one-off conversions for {int(RETRY_S // 60)} minutes")
            return False
        _STARTED.add(exe)
    lost = None
    for attempt in (1, 2):
        try:
            _hand_over(conn, cwd, args, timeout)
            if lost is not None:
                IN.record("libreoffice", "shared-lost", "convert", lost, recovered=True,
                          action="connected again and handed the job over")
            return True
        except Stopped:                                # Stop: this file is the only one it works on (the lock is
            _kill(d)                                   # held), and the next conversion of any chat starts it again
            raise
        except TimeoutError as e:
            _kill(d)                                   # stuck on this file: the next conversion starts afresh
            IN.record("libreoffice", "shared-stuck", "convert", e, recovered=False,
                      action="stopped it; this file converts one-off")
            return False
        except (OSError, ConnectionError) as e:
            lost = lost or e
            if attempt == 2:
                IN.record("libreoffice", "shared-lost", "convert", e, msg=said_tail(d), recovered=False,
                          action="this file converts one-off")
                return False
        finally:
            conn.close()
        # a new profile: LibreOffice sets it up and restarts itself once, closing the pipe meanwhile
        conn = _wait_connect(d, START_S)
        if conn is None:
            IN.record("libreoffice", "shared-lost", "convert", lost, msg=said_tail(d), recovered=False,
                      action="this file converts one-off")
            return False
    return False


BREAK_LIMIT = 3
BREAK_WINDOW_S = 86400.0
_OFF_SAID: list = []


def tripped() -> bool:
    """Self-healing from the incident log: the shared LibreOffice failed BREAK_LIMIT times in a day on this computer
    (any meshpool process), so every conversion is the one-off run until those failures are a day old.
    MH_LO_SHARED=1 set by hand keeps it on regardless."""
    if os.environ.get("MH_LO_SHARED", "").strip() == "1":
        return False
    from meshpool_harness import incidents as IN
    if not IN.tripped("libreoffice", ("shared-start", "shared-stuck", "shared-lost"), BREAK_LIMIT, BREAK_WINDOW_S):
        return False
    if not _OFF_SAID:
        _OFF_SAID.append(True)
        IN.record("libreoffice", "shared-off", "breaker", recovered=True,
                  action="one-off conversions until the failures are a day old")
    return True


def run(exe: str, args: list[str], cwd: str, timeout: float = 240) -> bool | None:
    """Run one soffice command line (without the program) in the shared LibreOffice. None when it is not used
    (turned off, not a real LibreOffice, failed recently, or busy past WAIT_S); else whether LibreOffice finished."""
    from meshpool_harness import lo_run
    from meshpool_harness.lo_session import real_office
    if not enabled() or not exe or not real_office(exe):
        return None
    want = lo_run.filter_module(lo_run.convert_to(["soffice", *args]))
    for f in lo_run.conversion_inputs(["soffice", *args]):
        if lo_run.bad_input(Path(cwd) / f) or not lo_run.fits(lo_run.module_of(Path(cwd) / f), want):
            return None       # refused by the one-off run, with the reason; or a filter that would crash this one
    d = _dir(exe)
    if _broken(d) or tripped():
        return None
    try:
        d.mkdir(parents=True, exist_ok=True)
        if os.name != "nt":
            os.chmod(_root(), 0o700)
        with _lock(d / "lock", min(float(timeout), WAIT_S)) as held:
            if not held:
                return None
            try:
                (d / "client").write_text(str(time.time()), encoding="ascii")      # end_for reads it
                with lo_run.noted([exe, *args], cwd, profile_url(d)) as note:
                    note["ended"] = not (did := _send(exe, d, cwd, args, float(timeout)))
                    return did
            finally:
                (d / "client").unlink(missing_ok=True)
                (d / "used").touch()
    except Exception:  # noqa: BLE001 - the one-off run is the fallback
        return None


def convert(exe: str, src: str, to: str, out_dir: str, timeout: float = 240, infilter: str = "") -> Path | None:
    """Convert src the way `soffice --convert-to <to> --outdir <out_dir>` does, in the shared LibreOffice. Returns
    the file it wrote, or None; the caller then runs the one-off command (which also says why it failed)."""
    ext = str(to).split(":", 1)[0]
    out = Path(out_dir) / (Path(src).stem + "." + ext)
    args = ["--headless", "--convert-to", to, *([f"--infilter={infilter}"] if infilter else []),
            "--outdir", os.path.abspath(out_dir), os.path.abspath(src)]
    Path(out_dir).mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    if not run(exe, args, os.path.abspath(out_dir), timeout):
        return None
    try:
        return out if out.is_file() and out.stat().st_mtime >= t0 - 2 else None
    except OSError:
        return None


def status(exe: str) -> dict:
    d = _dir(exe)
    st = _state(d)
    return {"running": bool(st) and _alive(st.get("owner"), st), "office": st.get("office"), "dir": str(d)}


# ---------------------------------------------------------------- left over from a meshpool that was killed
def _ours(p, root: str, exe_dirs: tuple) -> bool:
    """A LibreOffice meshpool started: its profile (-env:UserInstallation) is one meshpool makes for its runs
    (lo_run.meshpool_profile: a "meshpool-" folder in the temporary folder, or ours under `root`), never a match on any
    text in the command line (a user's document may be named anything). When no profile can be read, the program
    decides: the copy that ships inside the app, which only meshpool runs (on a Mac the command line of a process is
    not always readable). A LibreOffice the user opened, with their own profile, is never ours."""
    from meshpool_harness import lo_run
    try:
        prof = lo_run.profile_in(p.cmdline() or [])
    except Exception:  # noqa: BLE001
        prof = ""
    if prof:
        return lo_run.meshpool_profile(prof, extra_roots=(root,) if root else ())
    try:
        exe = os.path.realpath(p.exe() or "")
    except Exception:  # noqa: BLE001
        return False
    return any(exe.startswith(d) for d in exe_dirs if d)


ORPHAN_AGE_S = 120.0
# Where an orphan goes when its parent dies: init or launchd (pid 1), or on Linux a "subreaper" such as the user's own
# systemd, which adopts the orphans of its session in place of pid 1.
ADOPTERS = ("systemd", "launchd", "init")


def orphans(procs, kept: set, now: float, root: str, exe_dirs: tuple, pid_exists, parent_name=None) -> list:
    """Of psutil processes (with info pid, ppid, name, create_time): our LibreOffice processes nobody owns any more.
    parent_name(ppid) names a live parent, so one adopted by a subreaper (ADOPTERS) counts as parentless too."""
    out = []
    for p in procs:
        name = (p.info.get("name") or "").lower()
        if not name.startswith(("soffice", "oosplash")) or p.info["pid"] in kept:
            continue
        if now - (p.info.get("create_time") or now) < ORPHAN_AGE_S:
            continue                                   # just started: may be a conversion finding its feet
        ppid = p.info.get("ppid") or 0
        if ppid > 1 and pid_exists(ppid):
            try:
                adopted = parent_name is not None and (parent_name(ppid) or "").lower() in ADOPTERS
            except Exception:  # noqa: BLE001
                adopted = False
            if not adopted:
                continue                               # someone (a live meshpool, the user's own app) is its parent
        if _ours(p, root, exe_dirs):
            out.append(p)
    return out


def _name_of(pid: int) -> str:
    try:
        import psutil
        return psutil.Process(int(pid)).name()
    except Exception:  # noqa: BLE001
        return ""


REAP_EVERY_S = 600.0


def reap_forever(interval: float | None = None, stop=None) -> None:
    """The running app also looks for LibreOffice nobody owns any more, not only at start: a bench or a second meshpool
    that was killed leaves its LibreOffice behind (owner's Mac: four ran for 11-17 hours, 15 MB to 160 MB each)."""
    import threading
    stop = stop or threading.Event()
    while not stop.wait(REAP_EVERY_S if interval is None else interval):
        reap()


def reap() -> int:
    """At app start: stop LibreOffice processes an earlier meshpool left behind. A meshpool that crashed or was killed
    in the middle of a conversion left its LibreOffice running with no parent (owner's Mac, Dec 2026: one ran for 17
    hours). A process counts when its parent is gone (adopted by init or launchd), it is soffice or oosplash, and it is
    ours (_ours), and no live owner listed it in a state.json. Returns how many were stopped. Never raises."""
    try:
        import psutil
        root = str(_root())
        kept: set = set()
        if _root().is_dir():
            for d in _root().iterdir():
                st = _state(d) if d.is_dir() else {}
                if st and _alive(st.get("owner"), st):
                    kept |= {int(x) for x in st.get("pids") or []}
                elif st:
                    (d / "state.json").unlink(missing_ok=True)
                    _kill_pids([st.get("owner")] + list(st.get("pids") or []), st)
        from meshpool_harness import office_runtime as OR
        exe_dirs = (os.path.realpath(str(OR.bundled_dir())) + os.sep,)
        procs = list(psutil.process_iter(["pid", "ppid", "name", "create_time"]))
        gone = orphans(procs, kept, time.time(), root, exe_dirs, psutil.pid_exists, _name_of)
        _kill_pids([p.pid for p in gone])
        if gone:
            from meshpool_harness import incidents as IN
            IN.record("libreoffice", "orphans", "start", msg=f"{len(gone)} left running by an earlier meshpool",
                      recovered=True, action="stopped them")
        return len(gone)
    except Exception:  # noqa: BLE001
        return 0
