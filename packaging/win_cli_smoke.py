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


def console_run(argv: list, env: dict, cwd: str) -> list:
    """Start the terminal app through a ConPTY console, see its prompt, /exit, check the exit code; [] when ok."""
    from winpty import PtyProcess
    p = PtyProcess.spawn(argv, cwd=cwd, env=env, dimensions=(30, 120))
    buf, errs, end = "", [], time.time() + 120
    try:
        while time.time() < end and not ready(buf):
            try:
                d = p.read(65536)
            except EOFError:
                break
            if d:
                buf += d if isinstance(d, str) else d.decode("utf-8", "replace")
            elif not p.isalive():
                break
            else:
                time.sleep(0.05)
        text = plain(buf)
        if not ready(buf):
            return [f"{' '.join(argv)}: no prompt from the terminal app: {text[-1500:]}"]
        time.sleep(1.5)
        p.write("/exit\r")
        end = time.time() + 60
        while time.time() < end and p.isalive():
            try:
                p.read(65536)
            except EOFError:
                break
            time.sleep(0.05)
        if p.isalive():
            errs.append(f"{' '.join(argv)}: still running 60 s after /exit")
        elif p.exitstatus not in (0, None):
            errs.append(f"{' '.join(argv)}: exit code {p.exitstatus} after /exit, expected 0")
        if "Traceback (most recent call last)" in text:
            errs.append(f"{' '.join(argv)}: a traceback: {text[-1500:]}")
    finally:
        if p.isalive():
            try:
                p.terminate(True)
            except Exception:  # noqa: BLE001
                pass
    return errs


def main() -> int:
    if os.name != "nt" or len(sys.argv) != 2:
        print("usage (Windows): <install>\\runtime\\python.exe packaging\\win_cli_smoke.py <install folder>")
        return 2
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
