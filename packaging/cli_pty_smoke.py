"""The meshpool terminal command, started from a real interactive shell on a pseudo-terminal, the way a person types it.

0.0.21: on a Mac, `meshpool` in Terminal stopped at once ("zsh: suspended (tty output)  meshpool"), then the shell lost
the terminal ("zsh: error on TTY read: Input/output error") and the window closed. The terminal app read the user's
login environment with `$SHELL -ilc ...` as an ordinary child: an interactive zsh takes the terminal for its own jobs,
and when it was killed by the time limit (a slow .zshrc) or left a job behind, meshpool was a background job.

This check, for the real downloads (macOS and Linux; POSIX only), runs the given launcher as a foreground job of an
interactive zsh (bash when there is no zsh) and checks that:
- the terminal app shows its prompt and is never stopped by the terminal ("suspended", "error on TTY read");
- /exit ends it with exit code 0 and the shell gets the terminal back (it answers the next command);
- Ctrl+C twice at the prompt also ends it and gives the shell back.
With --slow-rc the login-environment probe meets a .zshrc slower than its time limit (the case that broke).
No network and no model call: the app is given a key for an endpoint nothing listens on, and nothing is sent.

Usage: python3 packaging/cli_pty_smoke.py --cmd /path/to/meshpool [--slow-rc] [--keep]
Exit code 0 when every check passed."""
from __future__ import annotations

import argparse
import os
import pty
import re
import select
import shutil
import signal
import sys
import tempfile
import time
from pathlib import Path

READY = b"Describe a task"
BAD = (b"suspended", b"error on TTY", b"Stopped", b"Traceback (most recent call last)")
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\x1b[()][0-9A-Za-z]|\r")


def plain(b: bytes) -> str:
    t = re.sub(r"\x1b\[(\d*)C", lambda m: " " * int(m.group(1) or 1), b.decode("utf-8", "replace"))
    return _ANSI.sub("", t)


class Shell:
    """An interactive shell on a pseudo-terminal (it is the session leader and owns the terminal, like a terminal
    window's shell); commands typed into it run as its foreground jobs."""

    def __init__(self, env: dict, cwd: str):
        sh = shutil.which("zsh")
        argv = [sh, "-f", "-i"] if sh else [shutil.which("bash") or "/bin/bash", "--norc", "--noprofile", "-i"]
        self.name = Path(argv[0]).name
        env = {**env, "PS1": "SHELL-READY> ", "PROMPT": "SHELL-READY> ", "TERM": "xterm-256color",
               "COLUMNS": "100", "LINES": "30"}
        self.pid, self.fd = pty.fork()
        if self.pid == 0:                                   # the child: the pty is its controlling terminal
            try:
                os.chdir(cwd)
                os.execve(argv[0], argv, env)
            finally:
                os._exit(127)
        self.out = b""

    def read(self, secs: float) -> None:
        end = time.time() + secs
        while time.time() < end:
            r, _, _ = select.select([self.fd], [], [], 0.1)
            if r:
                try:
                    d = os.read(self.fd, 65536)
                except OSError:
                    return
                if not d:
                    return
                self.out += d

    def wait_for(self, marker: bytes, secs: float, since: int = 0) -> bool:
        end = time.time() + secs
        while time.time() < end:
            self.read(0.2)
            tail = self.out[since:]
            if marker in tail or any(b in tail for b in BAD):
                return marker in tail
        return False

    def send(self, data: bytes) -> None:
        os.write(self.fd, data)

    def close(self) -> None:
        try:
            os.kill(self.pid, signal.SIGKILL)
            os.waitpid(self.pid, 0)
        except OSError:
            pass


def one(cmd: str, env: dict, cwd: str, how: str) -> list[str]:
    """Start the terminal app from the shell, end it with /exit or Ctrl+C twice; [] when all was well."""
    sh = Shell(env, cwd)
    errs = []
    try:
        if not sh.wait_for(b"SHELL-READY>", 20):
            return [f"the {sh.name} shell did not start: {plain(sh.out)[-400:]}"]
        mark = len(sh.out)
        sh.send(cmd.encode() + b"\n")
        if not sh.wait_for(READY, 90, mark):
            bad = [b.decode() for b in BAD if b in sh.out[mark:]]
            return [f"no prompt from the terminal app ({', '.join(bad) or 'timed out'}): {plain(sh.out[mark:])[-1500:]}"]
        sh.read(1.5)                                         # MCP servers starting, the login-environment probe
        if how == "exit":
            sh.send(b"/exit\r")
        else:
            sh.send(b"\x03")
            sh.read(0.6)
            sh.send(b"\x03")
        after = len(sh.out)
        if not sh.wait_for(b"SHELL-READY>", 30, after):
            return [f"{how}: the shell did not get the terminal back: {plain(sh.out[after:])[-1500:]}"]
        rc_mark = len(sh.out)
        sh.send(b"echo RC=$?\n")
        if not sh.wait_for(b"RC=", 10, rc_mark):
            return [f"{how}: the shell does not answer after the terminal app ended: {plain(sh.out[rc_mark:])[-600:]}"]
        sh.read(0.5)
        m = re.search(r"RC=(\d+)", plain(sh.out[rc_mark:]))
        rc = int(m.group(1)) if m else -1
        if rc != 0:
            errs.append(f"{how}: exit code {rc}, expected 0: {plain(sh.out[mark:])[-800:]}")
        bad = [b.decode() for b in BAD if b in sh.out[mark:]]
        if bad:
            errs.append(f"{how}: the terminal said {', '.join(bad)}: {plain(sh.out[mark:])[-800:]}")
    finally:
        sh.close()
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--cmd", required=True, help="the meshpool command to type (a path, or a shell command line)")
    ap.add_argument("--slow-rc", action="store_true", help="a .zshrc slower than the login-environment time limit")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folders")
    a = ap.parse_args()
    if os.name == "nt":
        print("cli_pty_smoke: POSIX only (the Windows build checks its console separately)")
        return 2
    tmp = Path(tempfile.mkdtemp(prefix="meshpool-cli-smoke-"))
    home, proj, zd = tmp / "mhome", tmp / "project", tmp / "zdot"
    for d in (home, proj, zd):
        d.mkdir()
    (home / "meshpool.config").write_text("MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:9/v1\n",
                                          encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith(("MH_", "MESHPOOL_"))}
    env.update(MESHPOOL_HOME=str(home), MH_KEEP_AWAKE="0", MH_TELEMETRY="0", NO_COLOR="",
               SHELL=shutil.which("zsh") or shutil.which("bash") or "/bin/sh")
    if a.slow_rc:
        (zd / ".zshrc").write_text("sleep 31.7\n", encoding="utf-8")
        env.update(ZDOTDIR=str(zd), MH_LOGIN_ENV_S="2")
    t0, errs = time.time(), []
    try:
        for how in ("exit", "ctrl-c"):
            got = one(a.cmd, env, str(proj), how)
            print(f"cli smoke: {how}: {'ok' if not got else 'FAIL'}", flush=True)
            errs += got
    finally:
        if not a.keep:
            shutil.rmtree(tmp, ignore_errors=True)
        os.system("pkill -f 'sleep 31.7' >/dev/null 2>&1")      # the slow .zshrc's job, if one was left
    for e in errs:
        print("FAIL " + e, flush=True)
    print(f"cli smoke: {'PASSED' if not errs else 'FAILED'} ({shutil.which('zsh') and 'zsh' or 'bash'}, "
          f"{'slow .zshrc, ' if a.slow_rc else ''}{time.time() - t0:.0f} s)", flush=True)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
