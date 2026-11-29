"""The meshpool terminal command on Windows after the installer ran, as a person opens a new terminal and types it.

0.0.21: typing `meshpool` (or `MeshPool`) could open the desktop app instead of the terminal app. Windows tries .EXE
before .CMD in every Path folder, and an install folder with Meshpool.exe was on the user's Path before bin (an older
install, an unexpanded %LOCALAPPDATA% spelling, a trailing backslash). This check, for the installed download:
- builds the Path a new terminal gets (machine Path, then the user's, from the registry, variables expanded);
- checks that `meshpool` and `MeshPool` resolve to <install>\\bin\\meshpool.cmd in Command Prompt (where.exe) and in
  PowerShell (Get-Command), never to Meshpool.exe;
- starts the terminal app through a console (ConPTY, pywinpty) from cmd.exe and from PowerShell, waits for its
  prompt, sends /exit and checks the exit code.
No network and no model call: the app gets a key for an endpoint nothing listens on, and nothing is sent.

Run with the installed Python (it has pywinpty): <install>\\runtime\\python.exe packaging\\win_cli_smoke.py <install>
Exit code 0 when every check passed."""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

READY = "Describe a task"
_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]|\x1b\][^\x07]*\x07|\r")
_FORWARD = re.compile(r"\x1b\[(\d*)C")


def plain(text: str) -> str:
    """The text a person sees: ConPTY often moves the cursor (ESC[nC) where a line has spaces."""
    return _ANSI.sub("", _FORWARD.sub(lambda m: " " * int(m.group(1) or 1), text))


def ready(text: str) -> bool:
    return READY.replace(" ", "") in re.sub(r"\s", "", plain(text))


def new_terminal_path() -> str:
    """The Path a terminal opened now gets: the machine's, then the user's (REG_EXPAND_SZ variables expanded)."""
    import winreg
    parts = []
    for hive, sub in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
                      (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, sub) as k:
                parts.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    return ";".join(p for p in parts if p)


def resolve(env: dict, name: str) -> dict:
    """What each shell runs for `name`: {shell: path}."""
    out = {}
    r = subprocess.run(["where.exe", name], capture_output=True, text=True, env=env, timeout=60)
    out["cmd (where.exe)"] = (r.stdout.strip().splitlines() or [""])[0].strip()
    r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                        f"(Get-Command {name} -CommandType Application | Select-Object -First 1).Source"],
                       capture_output=True, text=True, env=env, timeout=120)
    out["PowerShell (Get-Command)"] = r.stdout.strip()
    return out


class Console:
    """A ConPTY console with a reader thread: pywinpty's read() waits until output comes, so the checks wait on this
    buffer instead, and every wait has a deadline. Cursor-position queries (ESC[6n) get the answer a terminal window
    such as Windows Terminal gives, so neither ConPTY nor prompt_toolkit waits for one."""

    def __init__(self, argv: list, env: dict, cwd: str):
        import threading
        from winpty import PtyProcess
        self.argv = argv
        self.p = PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(30, 120))
        self.buf, self.lock, self.done = "", threading.Lock(), False
        threading.Thread(target=self._pump, daemon=True).start()

    def _pump(self) -> None:
        while True:
            try:
                d = self.p.read(65536)
            except Exception:  # noqa: BLE001 - EOFError, or pywinpty's own error for a closed console
                break
            if not d:
                if not self.p.isalive():
                    break
                time.sleep(0.05)
                continue
            d = d if isinstance(d, str) else d.decode("utf-8", "replace")
            with self.lock:
                self.buf += d
            for _ in range(d.count("\x1b[6n")):
                try:
                    self.p.write("\x1b[1;1R")
                except Exception:  # noqa: BLE001
                    pass
        self.done = True

    def text(self) -> str:
        with self.lock:
            return self.buf

    def wait(self, pred, secs: float) -> bool:
        end = time.time() + secs
        while time.time() < end:
            if pred(self.text()):
                return True
            if self.done and not self.p.isalive():
                return pred(self.text())
            time.sleep(0.1)
        return False

    def evidence(self) -> str:
        t = self.text()
        return f"alive={self.p.isalive()}, {len(t)} chars; screen: {plain(t)[-1200:]!r}; raw tail: {t[-600:]!r}"

    def close(self) -> None:
        if self.p.isalive():
            try:
                self.p.terminate(True)
            except Exception:  # noqa: BLE001
                pass


def console_run(argv: list, env: dict, cwd: str) -> list:
    """Start the terminal app through a ConPTY console, see its prompt, /exit, check the exit code; [] when ok."""
    c = Console(argv, env, cwd)
    name, errs = " ".join(argv), []
    try:
        if not c.wait(ready, 120):
            return [f"{name}: no prompt from the terminal app in 120 s ({c.evidence()})"]
        time.sleep(1.5)
        # Typed as a person types it: the command, then Enter on its own once the line shows it. Windows' console
        # reader (prompt_toolkit's ConsoleInputReader) takes keys that arrive together with an Enter as a paste, and a
        # pasted line is put in the input box, not run.
        mark = len(plain(c.text()))
        c.p.write("/exit")
        if not c.wait(lambda t: "/exit" in plain(t)[mark:], 15):
            return [f"{name}: /exit was typed but the input line did not show it in 15 s ({c.evidence()})"]
        time.sleep(0.5)
        c.p.write("\r")
        if not c.wait(lambda _t: not c.p.isalive(), 60):
            errs.append(f"{name}: still running 60 s after /exit ({c.evidence()})")
        elif c.p.exitstatus not in (0, None):
            errs.append(f"{name}: exit code {c.p.exitstatus} after /exit, expected 0 ({c.evidence()})")
        if "Traceback (most recent call last)" in plain(c.text()):
            errs.append(f"{name}: a traceback ({c.evidence()})")
    finally:
        c.close()
    return errs


def safe_streams(streams=None) -> None:
    """A screen with glyphs (box lines, the prompt's arrow) must print in a cp1252 build log, never crash it."""
    for st in streams or (sys.stdout, sys.stderr):
        try:
            st.reconfigure(errors="backslashreplace")
        except (AttributeError, ValueError):
            pass


def main() -> int:
    safe_streams()
    if os.name != "nt" or len(sys.argv) != 2:
        print("usage (Windows): <install>\\runtime\\python.exe packaging\\win_cli_smoke.py <install folder>")
        return 2
    import threading

    def watchdog():                              # the step's own time limit would end it with no word of why
        time.sleep(600)
        print("FAIL win cli smoke: still running after 10 minutes", flush=True)
        os._exit(1)
    threading.Thread(target=watchdog, daemon=True).start()
    inst = Path(sys.argv[1]).resolve()
    want = str(inst / "bin" / "meshpool.cmd").lower()
    tmp = Path(tempfile.mkdtemp(prefix="meshpool-cli-smoke-"))
    home, proj = tmp / "mhome", tmp / "project"
    home.mkdir()
    proj.mkdir()
    (home / "meshpool.config").write_text("MESHPOOL_API_KEY=test-key-1234\nMESHPOOL_BASE_URL=http://127.0.0.1:9/v1\n",
                                          encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith(("MH_", "MESHPOOL_", "PYTHON"))}
    env.update(PATH=new_terminal_path(), MESHPOOL_HOME=str(home), MH_KEEP_AWAKE="0", MH_TELEMETRY="0")
    errs = []
    for name in ("meshpool", "MeshPool", "MESHPOOL"):
        for shell, got in resolve(env, name).items():
            ok = got.lower() == want
            print(f"win cli smoke: {name} in {shell} -> {got or '(not found)'}: {'ok' if ok else 'FAIL'}", flush=True)
            if not ok:
                errs.append(f"{name} in {shell} resolves to {got or 'nothing'}, expected {want}")
    if not errs:                                 # Python starts in a console and prints, before the full-screen app
        c = Console(["cmd.exe", "/d", "/c", "meshpool --version"], env, str(proj))
        try:
            if not c.wait(lambda t: "meshpool " in plain(t) and not c.p.isalive(), 90):
                errs.append(f"meshpool --version in a console did not print its version and end in 90 s ({c.evidence()})")
        finally:
            c.close()
        print(f"win cli smoke: meshpool --version in a console: {'ok' if not errs else 'FAIL'}", flush=True)
    if not errs:
        for argv in (["cmd.exe", "/d", "/c", "meshpool"],
                     ["powershell.exe", "-NoProfile", "-Command", "meshpool; exit $LASTEXITCODE"]):
            got = console_run(argv, env, str(proj))
            print(f"win cli smoke: console {argv[0]}: {'ok' if not got else 'FAIL'}", flush=True)
            errs += got
    shutil.rmtree(tmp, ignore_errors=True)
    for e in errs:
        print("FAIL " + e, flush=True)
    print(f"win cli smoke: {'PASSED' if not errs else 'FAILED'}", flush=True)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
