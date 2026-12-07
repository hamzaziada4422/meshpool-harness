"""0.0.21: the meshpool terminal command must work on Mac, Windows and Linux.

macOS: `meshpool` in Terminal stopped at once ("zsh: suspended (tty output)  meshpool"), then the shell lost the terminal
("zsh: error on TTY read: Input/output error") and the window closed. The terminal app read the user's login
environment (agent/mcp.py, for MCP servers) with `$SHELL -ilc ...` as an ordinary child of the terminal's foreground
job. An interactive zsh opens /dev/tty and puts its own jobs in the terminal's foreground; when it was killed by the
time limit (a slow .zshrc) or left a job behind, meshpool was a background job and the terminal stopped it.

Windows: `meshpool` or `MeshPool` could open the desktop app: a folder with Meshpool.exe before bin on the user's Path
(Windows tries .EXE before .CMD in each folder, ignoring case), which the installer did not take off unless it matched
the install folder exactly as stored (winpath.py, packaging/nsis/winsetup.ps1).

Also: the message for a masked key named Settings when the bad key was one the user's shell exported (it wins over
the saved key, and the desktop app has no shell environment)."""
import os
try:
    import pty                  # Unix only: the zsh checks below need it (they are skipped where zsh is missing)
except ImportError:
    pty = None
import select
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
APP = ROOT / "app"
needs_zsh = pytest.mark.skipif(not shutil.which("zsh") or os.name == "nt", reason="needs zsh (macOS's shell)")


def _foreground_job(cmd: str, env: dict, secs: float = 60) -> str:
    """Run cmd as a foreground job of a real interactive zsh on a pseudo-terminal; what the terminal showed."""
    pid, fd = pty.fork()
    if pid == 0:
        os.execve(shutil.which("zsh"), ["zsh", "-f", "-i"], {**env, "PS1": "SHELL-READY> "})
    out, sent, end = b"", False, time.time() + secs
    try:
        while time.time() < end:
            r, _, _ = select.select([fd], [], [], 0.2)
            if r:
                try:
                    d = os.read(fd, 65536)
                except OSError:
                    break
                out += d
            if not sent and b"SHELL-READY>" in out:
                os.write(fd, cmd.encode() + b"\n")
                sent = True
            if sent and (b"PROBE-DONE" in out or b"suspended" in out):
                time.sleep(0.5)
                break
    finally:
        os.kill(pid, 9)
        os.waitpid(pid, 0)
    return out.decode("utf-8", "replace")


@needs_zsh
def test_reading_the_login_environment_never_takes_the_terminal(tmp_path):
    """The probe shell meets a .zshrc slower than its time limit (it is killed mid-job): meshpool must still own the
    terminal afterwards. Before the fix: the terminal's foreground was the killed probe's job."""
    zd = tmp_path / "zd"
    zd.mkdir()
    (zd / ".zshrc").write_text("sleep 31.7\n")
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import os, sys\nsys.path.insert(0, %r)\nfrom meshpool_harness.agent import mcp\nmcp._read_login_env()\n"
        "fd = sys.stdin.fileno()\nprint('FG-OK' if os.tcgetpgrp(fd) == os.getpgrp() else 'FG-LOST')\n"
        "print('PROBE-DONE', flush=True)\n" % str(APP))
    env = {**os.environ, "SHELL": shutil.which("zsh"), "ZDOTDIR": str(zd), "MH_LOGIN_ENV_S": "2"}
    env.pop("MESHPOOL_RESOLVING_ENV", None)
    env.pop("MH_LOGIN_ENV", None)
    try:
        out = _foreground_job(f"{sys.executable} {probe}", env)
    finally:
        subprocess.run(["pkill", "-f", "sleep 31.7"], capture_output=True)
    assert "FG-OK" in out and "suspended" not in out, out[-1500:]


@needs_zsh
def test_the_terminal_app_runs_in_the_foreground_and_gives_the_shell_back(tmp_path):
    """The real terminal app from an interactive zsh, as a person types it (packaging/cli_pty_smoke.py, the same check
    the release builds run on the downloads): its prompt, /exit and Ctrl+C twice, exit code 0, the shell answers."""
    launcher = tmp_path / "meshpool"
    safe_path = " -P" if sys.version_info >= (3, 11) else ""          # -P is new in 3.11
    launcher.write_text(f"#!/bin/bash\nexport PYTHONPATH={APP}\nexec {sys.executable}{safe_path} -m meshpool_harness \"$@\"\n")
    launcher.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST")}
    try:
        r = subprocess.run([sys.executable, str(ROOT / "packaging" / "cli_pty_smoke.py"), "--cmd", str(launcher),
                            "--slow-rc"], capture_output=True, text=True, timeout=300, env=env, stdin=subprocess.DEVNULL)
    finally:
        subprocess.run(["pkill", "-f", "sleep 31.7"], capture_output=True)
    assert r.returncode == 0 and "cli smoke: PASSED" in r.stdout, r.stdout[-3000:] + r.stderr[-1000:]


# ---------- Windows: the user's Path (winpath.py) --------------------------------------------------------------------
ENV = {"LOCALAPPDATA": r"C:\Users\ana\AppData\Local", "USERPROFILE": r"C:\Users\ana"}
INST = r"C:\Users\ana\AppData\Local\Programs\Meshpool"
BIN = INST + r"\bin"
FILES = {(INST + r"\Meshpool.exe").lower(), r"c:\users\ana\old-meshpool\meshpool.exe", (BIN + r"\meshpool.cmd").lower()}


def _exists(f):                                       # Windows file names ignore case
    return f.lower() in FILES


def test_bin_goes_first_and_every_folder_that_answers_meshpool_before_it_goes():
    from meshpool_harness import winpath as W
    cur = (r"C:\Windows\system32;%LOCALAPPDATA%\Programs\Meshpool\;C:\Users\ana\old-meshpool;C:\tools;"
           r"%LOCALAPPDATA%\Programs\Meshpool\bin")
    assert W.clashes(cur, BIN, _exists, ENV) == [r"%LOCALAPPDATA%\Programs\Meshpool" + "\\", r"C:\Users\ana\old-meshpool"]
    new = W.fix(cur, BIN, _exists, env=ENV)
    assert new == BIN + r";C:\Windows\system32;C:\tools"
    assert W.clashes(new, BIN, _exists, ENV) == []
    assert W.fix(new, BIN, _exists, env=ENV) == new              # stable: a second run changes nothing


def test_case_quotes_and_slashes_do_not_hide_a_clash():
    from meshpool_harness import winpath as W
    cur = r'"c:/users/ana/APPDATA/local/programs/meshpool";' + BIN.upper()
    assert W.clashes(cur, BIN, _exists, ENV) == ['"c:/users/ana/APPDATA/local/programs/meshpool"']
    assert W.fix(cur, BIN, _exists, env=ENV) == BIN


def test_bin_missing_is_a_clash_and_other_folders_keep_their_spelling():
    from meshpool_harness import winpath as W
    assert W.clashes(r"C:\tools", BIN, _exists, ENV) == ["(bin is not on Path)"]
    assert W.fix(r"%USERPROFILE%\go\bin;C:\tools", BIN, _exists, env=ENV) == BIN + r";%USERPROFILE%\go\bin;C:\tools"


def test_the_installer_script_follows_the_same_rules():
    ps = (ROOT / "packaging" / "nsis" / "winsetup.ps1").read_text(encoding="utf-8")
    assert all(ord(c) < 128 for c in ps)                           # Windows PowerShell reads it in the ANSI code page
    assert "ExpandEnvironmentVariables" in ps and "function AnswersMeshpool" in ps
    assert '@(".com", ".exe", ".bat")' in ps and "$parts = @($AddPath) + $parts" in ps


def test_the_release_builds_check_the_terminal_command_on_every_platform():
    wf = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
    mac = (ROOT / "packaging" / "mac" / "smoke_dmg.sh").read_text(encoding="utf-8")   # every Mac image runs it
    assert "bash packaging/mac/smoke_dmg.sh" in wf and mac.count("packaging/cli_pty_smoke.py") >= 2   # Mac (twice)
    assert wf.count("packaging/cli_pty_smoke.py") >= 2            # Linux root, Linux user
    win = (ROOT / "packaging" / "win" / "install_smoke.sh").read_text(encoding="utf-8")   # both Windows legs run it
    assert wf.count("bash packaging/win/install_smoke.sh") >= 2
    assert "packaging/win_cli_smoke.py" in win and "old-meshpool" in win


# ---------- the masked-key message names where the key came from -----------------------------------------------------
def test_a_masked_key_from_the_shell_is_named_as_such(monkeypatch, tmp_path):
    from meshpool_harness import config as C
    from meshpool_harness import providers as PV
    home = tmp_path / "home"
    home.mkdir()
    (home / "meshpool.config").write_text("MESHPOOL_API_KEY=mp-realkey-1234567890abcdef\n")
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setattr(C, "_INJECTED", set())
    monkeypatch.setenv("MESHPOOL_API_KEY", "mp-43Ux7\u2022\u2022\u2022\u2022\u2022")
    msg = PV.key_problem(PV.key())
    assert "MESHPOOL_API_KEY" in msg and "shell" in msg and "Settings" not in msg
    monkeypatch.delenv("MESHPOOL_API_KEY")
    assert PV.key_problem(PV.key()) == ""                         # the saved key is fine


@pytest.mark.parametrize("key", ["sk-proj-AbC123_def-456", "mp-realkey-1234567890abcdef", "sk-ant-api03-xyz_ABC-123"])
def test_real_keys_never_look_masked(key):
    from meshpool_harness import providers as PV
    assert PV.key_problem(key) == ""


# ---------- the Windows console check's own logic (packaging/win_cli_smoke.py), with a stand-in for pywinpty --------
class _FakePty:
    """Speaks like pywinpty's PtyProcess: the app's screen comes in pieces, with ConPTY's cursor moves for spaces."""

    def __init__(self, screen, code=0, ends=True):
        self.chunks, self.code, self.ends, self.alive, self.exitstatus = list(screen), code, ends, True, None
        self.written, self.line = [], ""

    def read(self, n):
        if self.chunks:
            return self.chunks.pop(0)
        if not self.alive:
            raise EOFError
        return ""

    def isalive(self):
        return self.alive

    def write(self, s):
        """Like the terminal app in a Windows console: typed keys are echoed on the input line; Enter on its own runs
        the line; keys that arrive together with an Enter are a paste (prompt_toolkit's ConsoleInputReader), which
        only fills the line."""
        self.written.append(s)
        if "\r" in s and s != "\r":
            self.chunks.append(s.replace("\r", "\r\n"))           # pasted: shown, not run
        elif s == "\r":
            if self.line == "/exit" and self.ends:
                self.alive, self.exitstatus = False, self.code
            self.line = ""
        else:
            self.line = getattr(self, "line", "") + s
            self.chunks.append(s)

    def terminate(self, force=False):
        self.alive = False


def _win_smoke(monkeypatch, pty):
    import importlib
    import types
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        W = importlib.import_module("win_cli_smoke")
    finally:
        sys.path.pop(0)
    monkeypatch.setitem(sys.modules, "winpty", types.SimpleNamespace(
        PtyProcess=types.SimpleNamespace(spawn=lambda *a, **k: pty)))
    monkeypatch.setattr(W.time, "sleep", lambda s: None)
    return W


def test_the_windows_console_check_sees_the_prompt_through_conpty_and_needs_exit_code_0(monkeypatch):
    screen = ["\x1b[?25l\x1b[2J", "  Meshpool v0.0.21\r\n  Describe\x1b[1Ca\x1b[1Ctask, or type /help\r\n", "❯ "]
    pty = _FakePty(screen)
    W = _win_smoke(monkeypatch, pty)
    assert W.console_run(["cmd.exe", "/d", "/c", "meshpool"], {}, ".") == []
    assert pty.written == ["/exit", "\r"]                   # typed, then Enter on its own: never a paste
    bad = _FakePty(screen, code=3)
    W = _win_smoke(monkeypatch, bad)
    assert "exit code 3" in " ".join(W.console_run(["cmd.exe"], {}, "."))
    silent = _FakePty(["Meshpool.exe started the desktop app"], ends=False)
    silent.alive = False
    W = _win_smoke(monkeypatch, silent)
    assert "no prompt" in " ".join(W.console_run(["cmd.exe"], {}, "."))


def test_the_windows_check_reads_what_cmd_and_powershell_would_run(monkeypatch):
    import subprocess as sp
    W = _win_smoke(monkeypatch, _FakePty([]))
    seen = []

    def fake_run(argv, **kw):
        seen.append(argv)
        if argv[0] == "where.exe":
            return sp.CompletedProcess(argv, 0, "C:\\M\\bin\\meshpool.cmd\r\nC:\\Old\\Meshpool.exe\r\n", "")
        return sp.CompletedProcess(argv, 0, "C:\\M\\bin\\meshpool.cmd\r\n", "")
    monkeypatch.setattr(W.subprocess, "run", fake_run)
    got = W.resolve({"PATH": "x"}, "MeshPool")
    assert got == {"cmd (where.exe)": "C:\\M\\bin\\meshpool.cmd", "PowerShell (Get-Command)": "C:\\M\\bin\\meshpool.cmd"}
    assert seen[0] == ["where.exe", "MeshPool"] and "Get-Command MeshPool" in seen[1][-1]


class _BlockingPty(_FakePty):
    """Like pywinpty: read() waits until output comes (it never returns "" while the app runs). The 0.0.21 Windows
    build hung here for 23 minutes: the old check only looked at its deadline between reads."""

    def __init__(self, screen, answer_to=None, then=()):
        super().__init__(screen)
        import threading
        self.more = threading.Event()
        self.answer_to, self.then = answer_to, list(then)

    def read(self, n):
        if self.chunks:
            return self.chunks.pop(0)
        self.more.wait()
        self.more.clear()
        if self.then:
            return self.then.pop(0)
        if not self.alive:
            raise EOFError
        return ""

    def write(self, s):
        super().write(s)
        if s == self.answer_to or not self.alive:
            self.more.set()


def test_a_console_that_goes_quiet_is_a_failure_with_its_screen_not_a_hang(monkeypatch):
    import time as _t
    pty = _BlockingPty(["  Meshpool v0.0.21\r\n  Starting MCP servers"])
    W = _win_smoke(monkeypatch, pty)
    monkeypatch.setattr(W.time, "sleep", _t.sleep)
    c = W.Console(["cmd.exe", "/d", "/c", "meshpool"], {}, ".")
    t0 = _t.time()
    assert c.wait(W.ready, 0.5) is False and _t.time() - t0 < 3
    assert "Starting MCP servers" in c.evidence() and "alive=True" in c.evidence()
    c.close()
    assert pty.alive is False


def test_the_console_answers_a_cursor_position_query_as_a_terminal_window_does(monkeypatch):
    import time as _t
    pty = _BlockingPty(["\x1b[6n"], answer_to="\x1b[1;1R", then=["  Describe a task, or type /help\r\n❯ "])
    W = _win_smoke(monkeypatch, pty)
    monkeypatch.setattr(W.time, "sleep", _t.sleep)
    c = W.Console(["cmd.exe"], {}, ".")
    assert c.wait(W.ready, 5) is True and pty.written[0] == "\x1b[1;1R"
    c.close()


def test_the_windows_check_types_exit_and_enter_apart_so_the_console_never_reads_a_paste(monkeypatch):
    # The 0.0.21 Windows build: "/exit\r" written at once came in as a paste, filled the input line and was never run,
    # so the app was "still running 60 s after /exit". A fake that reads keys as that console does.
    import time as _t
    screen = ["  Describe a task, or type /help\r\n", "\u276f "]
    pty = _BlockingPty(screen)
    W = _win_smoke(monkeypatch, pty)
    monkeypatch.setattr(W.time, "sleep", _t.sleep)
    real_write = pty.write

    def write(s):
        real_write(s)
        pty.more.set()                                       # the echo is there to read
    pty.write = write
    c_errs = W.console_run(["cmd.exe", "/d", "/c", "meshpool"], {}, ".")
    assert c_errs == [] and pty.written == ["/exit", "\r"] and pty.alive is False


def test_a_screen_with_glyphs_prints_in_a_cp1252_log(monkeypatch):
    import io
    sys.path.insert(0, str(ROOT / "packaging"))
    try:
        import win_cli_smoke as W
    finally:
        sys.path.pop(0)
    raw = io.BytesIO()
    out = io.TextIOWrapper(raw, encoding="cp1252")
    W.safe_streams([out])
    print("FAIL screen: \u276f \u2500\u2500 /exit", file=out, flush=True)
    assert b"\\u276f" in raw.getvalue() and b"/exit" in raw.getvalue()
