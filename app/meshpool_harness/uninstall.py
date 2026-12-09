"""`meshpool uninstall`: remove the terminal install (the command, its private Python and packages).

Your data folder (settings, key, chats, usage ledger) is never deleted here: the path is printed with the one command
that would delete it. The desktop app is removed the way the system removes apps; this says how.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def _install_dir() -> Path:
    return Path(os.environ.get("MESHPOOL_DIR") or Path.home() / ".meshpool-cli")


def _shims(d: Path) -> list[Path]:
    """Command files that run this install: the ones whose text names the install folder."""
    names = ("meshpool", "meshpool.cmd")
    seen: list[Path] = []
    cands = [Path(x) for x in ([shutil.which("meshpool")] if shutil.which("meshpool") else [])]
    for base in (os.environ.get("MESHPOOL_BIN"), Path.home() / ".local" / "bin", Path.home() / "bin",
                 "/opt/homebrew/bin", "/usr/local/bin", d):
        if base:
            cands += [Path(base) / n for n in names]
    for c in cands:
        try:
            if c.is_file() and not c.is_symlink() and str(d) in c.read_text("utf-8", "replace") and c not in seen:
                seen.append(c)
        except OSError:
            continue
    return seen


def _strip_path_lines(d: Path) -> list[str]:
    """Take the lines the installer added to shell start-up files back out."""
    done = []
    for rc in (".zshrc", ".bashrc", ".bash_profile", ".profile", ".config/fish/conf.d/meshpool.fish"):
        f = Path.home() / rc
        try:
            lines = f.read_text("utf-8").splitlines()
        except OSError:
            continue
        out, i, changed = [], 0, False
        while i < len(lines):
            if lines[i].strip() == "# Added by the meshpool installer":
                changed = True
                i += 2 if i + 1 < len(lines) and ("meshpool" in lines[i + 1] or ".local/bin" in lines[i + 1]
                                                   or "fish_add_path" in lines[i + 1] or "export PATH" in lines[i + 1]) else 1
                if out and not out[-1].strip():
                    out.pop()
                continue
            out.append(lines[i])
            i += 1
        if changed:
            try:
                f.write_text("\n".join(out) + "\n", "utf-8")
                done.append(rc)
            except OSError:
                pass
    return done


def main(argv: list[str]) -> int:
    if argv[:1] in (["-h"], ["--help"]):
        print("meshpool uninstall: remove the meshpool command and its private Python and packages "
              "(the terminal install).\nYour settings, key, chats and usage stay where they are.")
        return 0
    d = _install_dir()
    from meshpool_harness import config as C
    data = C.user_home_default() if not os.environ.get("MESHPOOL_HOME") else Path(os.environ["MESHPOOL_HOME"])
    shims = _shims(d)
    if not d.is_dir() and not shims:
        print("meshpool: no terminal install was found here (looked in " + str(d) + ").")
        print("If you installed the desktop app, remove it the way your system removes apps "
              "(macOS: drag meshpool.app to the Bin; Windows: Settings, Apps; Linux: ./install.sh --uninstall in "
              "the unpacked folder).")
        print(f"Your data is in {data} and is not touched.")
        return 0
    for s in shims:
        try:
            s.unlink()
            print(f"Removed the command {s}")
        except OSError as e:
            print(f"Could not remove {s}: {e}", file=sys.stderr)
    if d.is_dir():
        if os.name == "nt":      # this very Python runs from the folder, and Windows will not delete a running program
            import subprocess
            subprocess.Popen(f'ping -n 4 127.0.0.1 >nul & rmdir /s /q "{d}"', shell=True, stdin=subprocess.DEVNULL,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=0x08000008)
            print(f"Removing {d} as soon as this command ends")
        else:
            shutil.rmtree(d, ignore_errors=True)
            print(f"Removed {d}")
    for rc in _strip_path_lines(d):
        print(f"Removed the PATH line meshpool added to ~/{rc}")
    print("")
    print(f"Your data was kept: {data}")
    print("It holds your settings, key, chats and usage. To delete it too: "
          + (f'rmdir /s /q "{data}"' if os.name == "nt" else f'rm -rf "{data}"'))
    return 0
