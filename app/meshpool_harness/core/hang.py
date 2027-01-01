"""Notice a hung check instead of waiting for it: a command that prints nothing while its process tree burns a full
CPU core is stuck in a loop, not slow; one that prints nothing and uses no CPU waits on input, a lock or the network.
Local only: reads process CPU times, sends nothing anywhere. Switch: MH_HANG_NOTE=0."""
from __future__ import annotations

import os
import time

IDLE_FRAC = 0.02                      # below this share of one core, a silent command is waiting, not working


def enabled() -> bool:
    return os.environ.get("MH_HANG_NOTE", "1") != "0"


def quiet_seconds() -> float:
    try:
        return max(0.5, float(os.environ.get("MH_HANG_QUIET_S", "120") or 120))
    except ValueError:
        return 120.0


def cpu_fraction() -> float:
    """Share of one core that counts as busy (MH_HANG_CPU_FRAC, default 0.9; lower it on a loaded machine)."""
    try:
        return min(1.0, max(0.1, float(os.environ.get("MH_HANG_CPU_FRAC", "0.9") or 0.9)))
    except ValueError:
        return 0.9


def _proc_tree_cpu(pid: int) -> float | None:
    """Linux without psutil: user plus system seconds of pid and its descendants, from /proc."""
    try:
        tick = os.sysconf("SC_CLK_TCK")
        kids: dict[int, list[int]] = {}
        own: dict[int, float] = {}
        for name in os.listdir("/proc"):
            if not name.isdigit():
                continue
            try:
                with open(f"/proc/{name}/stat", encoding="utf-8", errors="replace") as f:
                    raw = f.read()
            except OSError:
                continue
            rest = raw[raw.rfind(")") + 2:].split()      # after "pid (comm) ": state, ppid, ... utime, stime at 11, 12
            n = int(name)
            kids.setdefault(int(rest[1]), []).append(n)
            own[n] = (int(rest[11]) + int(rest[12])) / tick
        if pid not in own:
            return None
        total, todo = 0.0, [pid]
        while todo:
            x = todo.pop()
            total += own.get(x, 0.0)
            todo.extend(kids.get(x, ()))
        return total
    except (OSError, ValueError, IndexError):
        return None


def sample(pid: int) -> dict:
    """CPU seconds of the process and all its descendants, and the wall time of the reading: {"cpu": s, "t": s}.
    {} when it cannot be read (the process is gone, or no psutil and not Linux)."""
    cpu = None
    try:
        import psutil
        p = psutil.Process(pid)
        cpu = 0.0
        for q in [p] + p.children(recursive=True):
            try:
                t = q.cpu_times()
                cpu += t.user + t.system
            except Exception as _e:  # noqa: BLE001 - one child gone mid-read must not lose the rest
                from meshpool_harness.core.swallowed import swallowed
                swallowed(_e, "core.hang.child_cpu")
    except ImportError:
        cpu = _proc_tree_cpu(pid) if os.name == "posix" and os.path.isdir("/proc") else None
    except Exception:  # noqa: BLE001 - never let a probe break the command
        cpu = None
    return {} if cpu is None else {"cpu": cpu, "t": time.time()}


class HangWatch:
    """Fed by the output pump (output()) and polled (check(now)). check returns "hung" (no output for quiet_s while
    the tree used at least cpu_frac of one core), "idle" (no output and almost no CPU for quiet_s) or "". It samples
    at most every few seconds and never blocks. sampler and now are injectable for tests."""

    def __init__(self, pid, quiet_s=None, cpu_frac=None, sampler=None, now=None):
        self.pid = pid
        self.quiet_s = float(quiet_s) if quiet_s is not None else quiet_seconds()
        self.cpu_frac = cpu_frac if cpu_frac is not None else cpu_fraction()
        self._sampler = sampler or (lambda: sample(pid))
        self._every = max(0.1, min(5.0, self.quiet_s / 4))
        self.last_output = time.time() if now is None else now
        self._base = None                    # (t, cpu) at the first sample after the last output
        self._last = None                    # the newest (t, cpu)
        self._at = None                      # when the last sample was taken

    def output(self, now=None) -> None:
        self.last_output = time.time() if now is None else now
        self._base = self._last = self._at = None

    def quiet_for(self, now=None) -> float:
        return (time.time() if now is None else now) - self.last_output

    def check(self, now=None) -> str:
        t = time.time() if now is None else now
        try:
            if self._at is None or t - self._at >= self._every:
                s = self._sampler()
                self._at = t
                if s:
                    self._last = (t, s["cpu"])
                    if self._base is None:
                        self._base = self._last
            if t - self.last_output < self.quiet_s or not self._base or not self._last:
                return ""
            span = self._last[0] - self._base[0]
            if span < self.quiet_s * 0.75:        # not watched long enough in silence to judge
                return ""
            frac = (self._last[1] - self._base[1]) / span
        except Exception:  # noqa: BLE001
            return ""
        if frac >= self.cpu_frac:
            return "hung"
        return "idle" if frac < IDLE_FRAC else ""


def note(kind: str, secs: float, pid) -> str:
    """The one line for the model."""
    n = int(secs)
    if kind == "hung":
        return (f"[meshpool] No output for {n} s while using a full CPU core: this looks hung (an infinite loop or a "
                f"busy wait), not slow. Stop it (write_stdin with chars \"\\u0003\", Ctrl+C, ends it; or run kill on its process, pid {pid}, or start "
                f"again), then run the single failing test with a timeout and -x, e.g. timeout 60 python -m pytest "
                f"-x <test>, and get a stack dump (python -X faulthandler, or py-spy dump --pid <pid> if installed).")
    if kind == "idle":
        return (f"[meshpool] No output and no CPU use for {n} s (pid {pid}): it is waiting on something (input, a lock, "
                f"a server or the network). Check what it waits for before waiting longer.")
    return ""
