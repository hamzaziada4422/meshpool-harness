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


def mark_kw(folder) -> dict:
    """Popen keyword arguments that let the program hold the chat's mark open (POSIX). What it starts holds it too, also with an
    emptied environment, a temporary folder of its own or a session of its own. Close "pass_fds" with unmark after the start."""
    if os.name == "nt" or not folder:                        # Windows: the command's job has everything it ever started
        return {}
    try:
        return {"pass_fds": (os.open(os.path.join(folder, MARK), os.O_RDONLY | os.O_CREAT | os.O_CLOEXEC, 0o600),)}
    except OSError:
        return {}


def unmark(kw: dict) -> None:
    for fd in kw.get("pass_fds", ()):
        os.close(fd)


def _of(p, folder: str) -> bool:
    """This program was started by a command whose temporary folder is `folder`: it has that folder in its environment, or holds
    the mark in it open."""
    try:
        if p.environ().get("TMPDIR") == folder:
            return True
    except (_psutil.Error, OSError):
        pass
    if os.name == "nt":
        return False
    mark = os.path.join(folder, MARK)
    try:
        fds = f"/proc/{p.pid}/fd"
        if os.path.isdir("/proc/self/fd"):
            for n in os.listdir(fds):
                try:
                    if os.readlink(f"{fds}/{n}").removesuffix(" (deleted)") == mark:
                        return True
                except OSError:                              # closed meanwhile
                    continue
            return False
        return any(os.path.realpath(f.path) == os.path.realpath(mark) for f in p.open_files())
    except (_psutil.Error, OSError):
        return False


def started_in(folder: str, since: float, until: float | None = None) -> list:
    """The programs (psutil) that commands with the temporary folder `folder` started between since and until, wherever they are
    now: one that left its command's group (setsid, nohup, a daemon) has no parent link to find it by. Not a program
    that started earlier, nor what that one starts."""
    if _psutil is None or not folder:
        return []
    old, new = set(), []
    for p in _psutil.process_iter():
        try:
            if p.pid == os.getpid() or not _of(p, folder) or p.status() == _psutil.STATUS_ZOMBIE:
                continue
            at = _began(p)
            if at < since - 0.03:
                old.add(p.pid)
            elif until is None or at < until:
                new.append(p)
        except (_psutil.Error, OSError):
            continue

    def group(pid) -> int:
        try:
            return os.getpgid(pid) if os.name != "nt" else 0
        except OSError:
            return 0
    groups = {group(i) for i in old} - {0}
    out = []
    for p in new:
        try:
            if not ({x.pid for x in p.parents()} & old or group(p.pid) in groups):
                out.append(p)
        except (_psutil.Error, OSError):
            continue
    return out


def kill_started_in(folder: str, since: float, until: float | None = None) -> list[int]:
    """End every program of started_in, with what it started. Returns the ids it ended."""
    ended = []
    for p in started_in(folder, since, until):
        try:
            for k in [*p.children(recursive=True), p]:
                k.kill()
                ended.append(k.pid)
        except (_psutil.Error, OSError):
            continue
    return ended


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
