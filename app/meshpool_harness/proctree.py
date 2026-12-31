"""End a process and everything it started, and run a command whose time limit ends its whole tree.

    p = subprocess.Popen(cmd, **group_kw())      # its own process group (POSIX) / process group, no window (Windows)
    kill_tree(p)                                 # killpg on macOS and Linux (even when the leader already exited),
                                                 # the Job Object and taskkill /T on Windows, psutil for strays
    r = run(cmd, timeout=60, capture_output=True, text=True)   # like subprocess.run; a timeout kills the tree

A plain p.kill() (or subprocess.run's own timeout) ends only the process it started: a shell's command, npx's node,
git's helpers, a browser's renderers keep running. A process group outlives its leader, so on POSIX the group is
signalled even when the leader is gone already.
"""
from __future__ import annotations

import contextvars
import os
import signal
import struct
import subprocess
import time

_NO_WINDOW = 0x08000000

try:                      # imported here, once, on the real platform: a first import from inside a call could happen
    import psutil as _psutil          # while a test pretends to be another system, and poison the module for good
except Exception:  # noqa: BLE001
    _psutil = None


# What says that the turn this code runs for was stopped (a function), or None outside a turn. Set around each step of a
# chat (agent/core.py) and each call of a tool server (agent/mcp_stdio.py); a run below then ends with its turn.
STOP: contextvars.ContextVar = contextvars.ContextVar("meshpool_stop", default=None)


class Stopped(subprocess.TimeoutExpired):
    """The turn this program ran for was stopped. A kind of time limit, so whoever ends the program then ends it now."""

    def __str__(self):
        return f"Command '{self.cmd}' was stopped"


def stopped() -> bool:
    fn = STOP.get()
    return bool(fn is not None and fn())


def communicate(p, input=None, timeout: float | None = None) -> tuple:
    """p.communicate(input, timeout) that raises Stopped as soon as the turn it runs for is stopped."""
    given = () if input is None else (input,)
    if STOP.get() is None:
        return p.communicate(*given, timeout=timeout)
    end = None if timeout is None else time.monotonic() + timeout
    while True:
        left = 0.2 if end is None else min(0.2, max(0.0, end - time.monotonic()))
        try:
            return p.communicate(*given, timeout=left)
        except subprocess.TimeoutExpired as e:
            given = ()                         # it has it, or gets the rest: given once
            if stopped():
                raise Stopped(p.args, timeout or 0) from None
            if end is not None and time.monotonic() >= end:
                raise subprocess.TimeoutExpired(p.args, timeout, output=e.output, stderr=e.stderr) from None


def group_kw() -> dict:
    """Popen keyword arguments that give the new process its own group (its pid is the group id on POSIX)."""
    if os.name == "nt":
        return {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x200) | _NO_WINDOW}
    return {"start_new_session": True}


def _descendants(pid: int) -> list:
    """Every live process under pid (psutil), so strays that left the group (setsid) are ended too. [] without it."""
    if _psutil is None:
        return []
    try:
        return _psutil.Process(pid).children(recursive=True)
    except Exception:  # noqa: BLE001 - the process is gone
        return []


def popen_owned(cmd, **kw) -> subprocess.Popen:
    """Popen for an engine that starts commands by itself (Hermes, Pi, Codex ...). Windows: it gets a job of its own
    before it runs, so tree() finds everything it ever started and kill_tree() ends it."""
    if os.name != "nt":
        return subprocess.Popen(cmd, **kw)
    from meshpool_harness import winjob
    kw["creationflags"] = kw.get("creationflags", 0) | winjob.held()
    p = subprocess.Popen(cmd, **kw)
    winjob.confine(p, cap=0)
    return p


def tree(p) -> set:
    """The ids of every live program under p, p itself not included: along the parent links, and on Windows also what
    is in p's job (a Git Bash command's programs lose their parent at once)."""
    pid = getattr(p, "pid", None)
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return set()
    out = {c.pid for c in _descendants(pid)}
    if os.name == "nt":
        from meshpool_harness import winjob
        out |= winjob.members(p)
    return out - {pid}


def kill_new(p, before: set) -> None:
    """End every program under p that is not in `before` (tree() at an earlier time). Never raises."""
    _kill_ids(tree(p) - set(before))


def kill_strays(p, before: set) -> None:
    """Windows: end what is in p's job, is not in `before` and has lost its parent link to p. Never raises."""
    pid = getattr(p, "pid", None)
    if os.name == "nt" and isinstance(pid, int):
        _kill_ids(tree(p) - {c.pid for c in _descendants(pid)} - set(before))


def _kill_ids(pids) -> None:
    for pid in pids:
        try:
            _psutil.Process(pid).kill()
        except Exception:  # noqa: BLE001, S110 - it has just ended, or there is no psutil
            pass


def _killpg(pid: int, sig) -> bool:
    """Signal the group led by pid. False when there is no such group, or it is one never to signal: ours, or init's
    (group 1: a stand-in process object with pid 1, from a test's fake Popen, took the whole machine down)."""
    try:
        if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1 or pid == os.getpgrp():
            return False
        os.killpg(pid, sig)
        return True
    except (ProcessLookupError, PermissionError, OSError):
        return False


def _group_alive(pid: int) -> bool:
    return _killpg(pid, 0)


def kill_tree(p, grace: float = 0.0) -> None:
    """End p and everything it started. `grace` seconds (POSIX): SIGTERM first, then SIGKILL for what is left.
    Never raises; reaps p when it can."""
    if p is None:
        return
    pid = getattr(p, "pid", None)
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        pid = None                            # not a process of ours: no group or tree to signal
    try:
        alive = p.poll() is None
    except Exception:  # noqa: BLE001
        alive = True
    kids = _descendants(pid) if (alive and pid) else []
    if os.name == "nt":
        try:
            from meshpool_harness import winjob
            winjob.terminate(p)               # the command's job: everything it started, even after its shell is gone
        except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
            pass
        try:
            if p.poll() is None:
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)], capture_output=True, timeout=15,
                               creationflags=_NO_WINDOW)
        except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
            pass
    elif pid:
        if grace > 0 and _killpg(pid, signal.SIGTERM):
            end = time.monotonic() + grace
            while time.monotonic() < end:
                try:
                    p.wait(timeout=0.1)
                except subprocess.TimeoutExpired:
                    continue
                except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
                    pass
                if not _group_alive(pid):    # leader gone: wait for the rest of the group too
                    break
                time.sleep(0.05)
        _killpg(pid, signal.SIGKILL)          # always: the group outlives its leader when children remain
    for k in kids:
        try:
            k.kill()
        except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
            pass
    try:
        p.kill()
    except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
        pass
    try:
        p.wait(timeout=5)
    except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
        pass
    from meshpool_harness import leftovers     # here: it imports this module
    leftovers.done(pid)


def identity(pid) -> str:
    """What names the process that runs as pid now, and no other one that had or gets the number: "" when it is gone or
    this cannot be read. Never the time of day: that moves when the clock is set, and with it every start time read
    from it (Linux counts from the start of the computer instead)."""
    try:
        pid = int(pid)
        if pid <= 1:
            return ""
        if os.path.exists("/proc/self/stat"):
            with open(f"/proc/{pid}/stat", "rb") as f:
                ticks = f.read().rsplit(b")", 1)[1].split()[19].decode()
            with open("/proc/sys/kernel/random/boot_id", encoding="ascii") as f:
                return f"{f.read().strip()}:{ticks}"
        return repr(_psutil.Process(pid).create_time()) if _psutil is not None else ""
    except Exception:  # noqa: BLE001
        return ""


def group_members(pgid: int) -> list[int]:
    """The processes of a group (POSIX), also when its leader has ended. Not one that has ended itself and only waits
    for the system to collect it: bubblewrap leaves one behind each command, which kept that command "running"."""
    out = []
    for p in _psutil.pids() if _psutil is not None else []:
        try:
            if os.getpgid(p) == pgid and _psutil.Process(p).status() != _psutil.STATUS_ZOMBIE:
                out.append(p)
        except (OSError, _psutil.Error):
            continue
    return out


def _began(p) -> float:
    """When a process started, on this computer's clock. Linux: from its age, since the start time psutil works out there
    is up to a second off (the start of the computer is kept in whole seconds)."""
    try:
        with open(f"/proc/{p.pid}/stat", "rb") as f:
            ticks = int(f.read().rsplit(b")", 1)[1].split()[19])
        return time.time() - time.clock_gettime(time.CLOCK_BOOTTIME) + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, ValueError, IndexError, AttributeError):
        return p.create_time()


MARK = ".meshpool-run"       # a file every command of a chat holds open, in the chat's temporary folder
_RUNS: dict = {}             # a command's own number -> (the chat's temporary folder, when it started)
_HELD: dict = {}             # the marks of commands that are just starting: file descriptor -> number


def mark_kw(folder) -> dict:
    """Popen keyword arguments that let the program hold a mark in the chat's temporary folder open (POSIX), with the command's own
    number in its name. What it starts holds it too, also with an emptied environment, a temporary folder of its own or a session
    of its own. After the start: number(p, kw), and unmark(kw)."""
    if os.name == "nt" or not folder:                        # Windows: the command's job has everything it ever started
        return {}
    import secrets
    n = 2 ** 62 + secrets.randbits(61)
    try:
        fd = os.open(at := os.path.join(folder, f"{MARK}-{n}"), os.O_RDONLY | os.O_CREAT | os.O_CLOEXEC, 0o600)
        if os.path.isdir("/proc/self/fd"):                   # Linux shows the name of an open file that is gone
            os.unlink(at)
    except OSError:
        return {}
    _RUNS[n], _HELD[fd] = (folder, time.time()), n
    return {"pass_fds": (fd,)}


def unmark(kw: dict) -> None:
    for fd in kw.get("pass_fds", ()):
        _HELD.pop(fd, None)
        os.close(fd)


NUMBER_S = 0.01               # how long giving a new command its number may take in all


def number(p, kw: dict) -> None:
    """Linux: a command that has just started gets its number as a limit too, which everything it ever starts has: a program that
    Python starts closes the mark and may get an emptied environment. The limit is about real-time programs, far too high to mean
    anything (some hundred thousand years). Tried once for each program and for NUMBER_S in all, so a command never waits for it:
    the system refuses it for a program of another user (sudo). Then the mark has to do."""
    n = next((_HELD.get(fd) for fd in kw.get("pass_fds", ())), None)
    if not n:
        return
    try:
        import resource
        until, tried, new, clean = time.monotonic() + NUMBER_S, set(), [p.pid], 0
        while clean < 2:                                       # and what its shell has started in the meantime, or was just starting
            for pid in new:
                tried.add(pid)
                try:
                    resource.prlimit(pid, resource.RLIMIT_RTTIME, (n, resource.RLIM_INFINITY))
                except OSError:                                # it has ended, or it runs as another user
                    continue
            if time.monotonic() >= until:
                return
            time.sleep(0.001)
            new = [k for k in _under(p.pid) if k not in tried and _number(k) not in (n, 0)]
            clean = 0 if new else clean + 1
    except (ImportError, AttributeError, ValueError):           # another system: the mark is enough
        pass


def _under(pid: int) -> list[int]:
    """Linux: the programs under this one, along the parent links."""
    out, more = [], [pid]
    while more:
        try:
            with open(f"/proc/{(at := more.pop())}/task/{at}/children", encoding="ascii") as f:
                kids = [int(x) for x in f.read().split()]
        except (OSError, ValueError):
            continue
        out += kids
        more += kids
    return out


def _number(pid: int) -> int:
    """The number a program has from its command; -1 for none, 0 when it has ended or this is no Linux."""
    try:
        with open(f"/proc/{pid}/limits", encoding="ascii") as f:
            n = next(x for x in f if x.startswith("Max realtime timeout")).split()[3]
        return int(n) if n.isdecimal() else -1
    except (OSError, StopIteration, IndexError, ValueError):
        return 0


def _marks(p) -> list[str]:
    """The marks a program holds open, by path."""
    if os.name == "nt":
        return []
    try:
        fds = f"/proc/{p.pid}/fd"
        if not os.path.isdir("/proc/self/fd"):
            return [os.path.realpath(f.path) for f in p.open_files() if MARK in f.path]
        out = []
        for n in os.listdir(fds):
            try:
                out.append(os.readlink(f"{fds}/{n}").removesuffix(" (deleted)"))
            except OSError:                                  # closed meanwhile
                continue
        return [x for x in out if MARK in x]
    except (_psutil.Error, OSError):
        return []


def _command(p) -> tuple | None:
    """(folder, start) of the command this program came from: by its number, or by the mark it holds (it was gone from under the
    command before that had its number: a busy computer, or a Mac)."""
    run = _RUNS.get(_number(p.pid))
    return run or next((_RUNS[int(n)] for x in _marks(p) if (n := x.rpartition("-")[2]).isdecimal() and int(n) in _RUNS), None)


def _of(p, folder: str) -> bool:
    """This program was started by a command whose temporary folder is `folder`: it has that folder in its environment."""
    try:
        return p.environ().get("TMPDIR") == folder
    except (_psutil.Error, OSError):
        return False


def started_in(folder: str, since: float, until: float | None = None) -> tuple[list, list]:
    """(the programs (psutil) that commands with the temporary folder `folder` started between since and until, those that may be
    one of them or belong to an earlier command), wherever they are now: one that left its command's group (setsid, nohup, a
    daemon) has no parent link to find it by. Not a program that started earlier, nor what that one starts."""
    if _psutil is None or not folder:
        return [], []
    mine, old, new = [], set(), []
    for p in _psutil.process_iter():
        try:
            if p.pid == os.getpid():
                continue
            run = _command(p)
            if run is None and not _of(p, folder) or run is not None and run[0] != folder or p.status() == _psutil.STATUS_ZOMBIE:
                continue
            at = run[1] if run else _began(p)
            if at < since - 0.03:
                old.add(p.pid)
            elif until is None or at < until:
                (mine if run else new).append(p)
        except (_psutil.Error, OSError):
            continue

    def group(pid) -> int:
        try:
            return os.getpgid(pid) if os.name != "nt" else 0
        except OSError:
            return 0
    groups, sure = {group(i) for i in old} - {0}, {p.pid for p in mine}
    unsure = []
    for p in new:
        try:
            up = {x.pid for x in p.parents()}
            if up & old or group(p.pid) in groups:
                continue
            # it lost its parent, and a server of an earlier message still runs: that one may have started it
            (mine if not old or up & sure or os.getpid() in up else unsure).append(p)
        except (_psutil.Error, OSError):
            continue
    return mine, unsure


# ---- a window the person may be typing in --------------------------------------------------------------------------------------
def _x11_windows(env: dict) -> set:
    """The programs that show a window on the X screen of this environment, minimized ones too. The screen itself is asked, in its
    own protocol: which windows are there, and which program each belongs to. Raises OSError or struct.error when it doesn't say."""
    import socket
    pack, unpack_from = struct.pack, struct.unpack_from
    screen = env.get("DISPLAY", "").split(".")[0].removeprefix("unix").removeprefix(":")
    if not screen.isdecimal():                                 # none, or one on another computer
        return set()
    cookie = b""                                               # what lets a program of this user in
    try:
        with open(env.get("XAUTHORITY") or os.path.join(env.get("HOME", ""), ".Xauthority"), "rb") as f:
            while (family := f.read(2)) and not cookie:
                _host, number_, name, data = [f.read(int.from_bytes(f.read(2), "big")) for _ in range(4)]
                if family in (b"\x01\x00", b"\xff\xff") and number_ in (b"", screen.encode()) and name == b"MIT-MAGIC-COOKIE-1":
                    cookie = data
    except OSError:
        pass

    def pad(b: bytes) -> bytes:
        return b + bytes(-len(b) % 4)
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(2)                                        # it answers in a millisecond; a loaded computer in more
        s.connect(f"/tmp/.X11-unix/X{screen}")                 # noqa: S108 - where X has it
        f, name = s.makefile("rb"), b"MIT-MAGIC-COOKIE-1" if cookie else b""
        s.sendall(pack("<BxHHHHxx", ord("l"), 11, 0, len(name), len(cookie)) + pad(name) + pad(cookie))
        ok, units = unpack_from("<B5xH", f.read(8))
        setup = f.read(4 * units)
        if ok != 1:
            return set()
        root, = unpack_from("<I", setup, 32 + (unpack_from("<H", setup, 16)[0] + 3) // 4 * 4 + 8 * setup[21])

        def ask(op: int, detail: int, data: bytes) -> bytes:
            s.sendall(pack("<BBH", op, detail, 1 + len(pad(data)) // 4) + pad(data))
            while True:
                r = f.read(32)
                if len(r) < 32 or r[0] == 0:                   # it is gone, or an error: that window has just closed
                    return bytes(32)
                if r[0] == 1:                                  # (else: news about something else)
                    return r + f.read(4 * unpack_from("<I", r, 4)[0])

        def ids(r: bytes, n: int) -> tuple:
            return unpack_from(f"<{n}I", r, 32)
        tree = ask(15, 0, pack("<I", root))                    # the windows on the screen itself, those that show
        shown = {w for w in ids(tree, unpack_from("<H", tree, 16)[0]) if ask(3, 0, pack("<I", w))[26]}
        atom = ask(16, 1, pack("<Hxx", 16) + b"_NET_CLIENT_LIST")[8:12]        # and those a desktop has in a frame of its own
        listed = ask(20, 0, pack("<I", root) + atom + pack("<III", 0, 0, 4096))
        shown |= set(ids(listed, unpack_from("<I", listed, 16)[0]))
        there, res = unpack_from("<BB", ask(98, 0, pack("<Hxx", 10) + b"X-Resource"), 8)
        whose = [ask(res, 4, pack("<III", 1, w, 2)) for w in shown] if there else []
        return {unpack_from("<I", r, 44)[0] for r in whose if len(r) >= 48}


def _windows_on_screen() -> set:
    """Windows: the programs with a window that can be seen."""
    import ctypes
    out: set = set()
    try:
        user = ctypes.WinDLL("user32")
        kind = ctypes.WINFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)
        user.IsWindowVisible.argtypes = user.GetWindowTextLengthW.argtypes = [ctypes.c_void_p]
        user.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_uint32)]
        user.EnumWindows.argtypes = [kind, ctypes.c_void_p]

        def each(h, _):
            if user.IsWindowVisible(h) and user.GetWindowTextLengthW(h):
                pid = ctypes.c_uint32()
                user.GetWindowThreadProcessId(h, ctypes.byref(pid))
                out.add(pid.value)
            return 1
        user.EnumWindows(kind(each), None)
    except (AttributeError, OSError):
        pass
    return out


def windows(procs) -> list:
    """Those of procs that own a window on the person's screen, by what the screen says (Windows, X), and what runs in them (the
    editor in a terminal window). A program that only can draw has none. A Mac and Wayland tell nobody: there are none there."""
    made, on = set(), _windows_on_screen() if os.name == "nt" else set()
    envs = {}
    for p in procs if os.name != "nt" else ():
        try:
            if p.name().lower() in ("xvfb", "xvnc", "xephyr"):  # a screen that the work itself made: nobody types there
                made |= {a for a in p.cmdline()[1:] if a.startswith(":")}
            env = p.environ()
            envs.setdefault(env.get("DISPLAY", "").split(".")[0], env)
        except (_psutil.Error, OSError):
            continue
    for screen in envs.keys() - made - {""}:
        try:
            on |= _x11_windows(envs[screen])
        except (OSError, ValueError, IndexError, struct.error):  # it doesn't answer
            continue
    return list({k.pid: k for p in procs if p.pid in on for k in [p, *_descendants(p.pid)]}.values())


# ---- ask first, then end -------------------------------------------------------------------------------------------------------
ASK_S = 1.0                  # how long a program that was asked to end has to save its work
_ASKED: dict = {}            # (its id, its start) -> when it was asked


def members(p) -> list:
    """The programs of a command that runs: itself, what it started and its group."""
    pid = getattr(p, "pid", None)
    if _psutil is None or not isinstance(pid, int) or isinstance(pid, bool) or pid <= 1:
        return []
    out = {k.pid: k for k in _descendants(pid)}
    for i in [pid, *(group_members(pid) if os.name != "nt" else tree(p))]:
        try:
            out.setdefault(i, _psutil.Process(i))
        except _psutil.Error:
            continue
    return [k for k in out.values() if k.pid != os.getpid()]


def end(procs, but=()) -> int:
    """One pass: ask each program to end, and end one that was asked ASK_S ago and still runs. Those in `but` are left alone.
    Returns how many there were to end; call it again until that is 0. Never raises."""
    now, n = time.monotonic(), 0
    for k in [k for k, at in list(_ASKED.items()) if now - at > 600]:
        _ASKED.pop(k, None)
    keep = {p.pid for p in but}
    for p in procs:
        try:
            if p.pid in keep or p.status() == _psutil.STATUS_ZOMBIE:
                continue
            n += 1
            key = (p.pid, p.create_time())
            at = _ASKED.setdefault(key, now)
            if os.name == "nt" or now - at >= ASK_S:           # Windows has no way to ask a program without a window
                p.kill()
            elif at == now and p.name() != "bwrap":              # the sandbox around a command ends all of it at once: it goes last
                p.terminate()
        except (_psutil.Error, OSError):                       # it has just ended, or it runs as another user
            continue
    return n


def end_command(p, secs: float = ASK_S + 0.5) -> None:
    """End the command a step waits for, with everything it started, a window too: asked first, ended a second later."""
    if os.name == "nt":
        kill_tree(p)                                          # with its job, which has everything it ever started
        return
    until = time.monotonic() + secs
    while end(members(p)) and time.monotonic() < until:
        try:
            p.wait(timeout=0.05)
        except subprocess.TimeoutExpired:
            pass


def kill_group(pid: int, grace: float = 0.5) -> None:
    """End a process group and what its leader started, by the leader's pid alone (no Popen object: another meshpool
    process started it). POSIX only: SIGTERM, then SIGKILL after `grace` seconds."""
    kids = _descendants(pid)
    if _killpg(pid, signal.SIGTERM):
        end = time.monotonic() + grace
        while time.monotonic() < end and _group_alive(pid):
            time.sleep(0.05)
        _killpg(pid, signal.SIGKILL)
    for k in kids:
        try:
            k.kill()
        except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
            pass


def run(cmd, timeout: float | None = None, *, input=None, capture_output: bool = False, check: bool = False,
        confine: bool = False, **kw) -> subprocess.CompletedProcess:
    """subprocess.run with the process in its own group and the whole tree killed on a timeout (or on any error,
    Ctrl+C included). Raises subprocess.TimeoutExpired after the kill, like subprocess.run. `confine` (Windows):
    also give it a kill-on-close Job Object, so its tree can be ended even after its first process has gone."""
    for k, v in group_kw().items():
        if k == "creationflags":
            kw[k] = kw.get(k, 0) | v
        else:
            kw.setdefault(k, v)
    if input is not None:
        kw["stdin"] = subprocess.PIPE
    if capture_output:
        kw["stdout"] = kw["stderr"] = subprocess.PIPE
    if confine and os.name == "nt":            # it starts paused; winjob.confine below lets it go once it is in its job
        from meshpool_harness import winjob
        kw["creationflags"] = kw.get("creationflags", 0) | winjob.held()
    p = subprocess.Popen(cmd, **kw)
    if confine and os.name == "nt":
        try:
            from meshpool_harness import winjob
            winjob.confine(p, cap=0)
        except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
            pass
    try:
        out, err = communicate(p, input, timeout)
    except subprocess.TimeoutExpired as e:
        kill_tree(p)
        try:
            out, err = p.communicate(timeout=5)
        except Exception:  # noqa: BLE001 - a stray holding the pipe open: give up on the rest of the output
            out = err = None
        raise type(e)(cmd, timeout, output=out, stderr=err) from None
    except BaseException:
        kill_tree(p)
        raise
    r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
    if check:
        r.check_returncode()
    return r


# ------------------------------------------------------------------ commands inside a container
def docker_argv(container: str, cdir: str, cmd: str, timeout_s: float) -> tuple[list, str]:
    """argv for `bash -lc cmd` inside a container, and the file there that holds its pid. Killing the local docker
    client does not end what runs in the container, so the command's pid is written down for docker_kill, and the
    container's own `timeout` (a little later than ours) is the backstop when that kill cannot run."""
    import secrets
    pidf = f"/tmp/.meshpool-run-{secrets.token_hex(6)}.pid"
    wrap = (f'if command -v timeout >/dev/null 2>&1; then timeout -k 5 {int(timeout_s) + 2} bash -lc "$1" & '
            f'else bash -lc "$1" & fi; echo $! > {pidf} 2>/dev/null; wait $!; rc=$?; rm -f {pidf}; exit $rc')
    return ["docker", "exec", "-w", cdir, container, "bash", "-c", wrap, "meshpool", cmd], pidf


def docker_kill(container: str, pidf: str) -> None:
    """End, inside the container, the command docker_argv started (its process group: `timeout` leads one)."""
    try:
        subprocess.run(["docker", "exec", container, "sh", "-c",
                        f'p=$(cat {pidf} 2>/dev/null) || exit 0; kill -TERM -- "-$p" 2>/dev/null || '
                        f'kill -TERM "$p" 2>/dev/null; sleep 1; kill -KILL -- "-$p" 2>/dev/null || '
                        f'kill -KILL "$p" 2>/dev/null; rm -f {pidf}'],
                       capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return


def docker_exec(container: str, cdir: str, cmd: str, timeout: float, **kw) -> subprocess.CompletedProcess:
    """run() for `bash -lc cmd` inside a container: on a timeout the docker client is ended here and the command
    there. Raises subprocess.TimeoutExpired, like run()."""
    argv, pidf = docker_argv(container, cdir, cmd, timeout)
    try:
        return run(argv, timeout=timeout, **kw)
    except subprocess.TimeoutExpired:
        docker_kill(container, pidf)
        raise
