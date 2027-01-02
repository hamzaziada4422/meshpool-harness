"""Checks the kit tools share: the Python packages they need, and where LibreOffice is.

The same file sits in deck/tools and excel/tools. Import it first in a tool:

    import kitenv; kitenv.need("pptx", "lxml")        # a clear message, not a traceback, when a package is missing
    kitenv.use_soffice()                              # puts the right soffice first on PATH for the programs run next

LibreOffice is looked for in this order (the first that exists wins):
  1. SOFFICE, then MH_SOFFICE: the program named by the caller
  2. the copy bundled with the meshpool app (meshpool_harness.office_runtime), when this runs inside the app
  3. the usual install places: /Applications/LibreOffice.app and ~/Applications on macOS, Program Files on Windows,
     /usr/bin, /opt/libreoffice* and /snap/bin on Linux
  4. soffice or libreoffice on PATH, if it runs (a Homebrew link whose app was deleted does not)
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path

# import name -> pip name, for the packages the tools use
PIP = {"pptx": "python-pptx", "lxml": "lxml", "PIL": "Pillow", "numpy": "numpy", "openpyxl": "openpyxl",
       "defusedxml": "defusedxml"}


def need(*modules: str) -> None:
    """Exit with one plain sentence when a Python package is missing."""
    gone = [m for m in modules if find_spec(m) is None]
    if not gone:
        return
    pips = " ".join(PIP.get(m, m) for m in gone)
    here = Path(__file__).resolve().parent
    sys.exit(f"missing Python package{'s' if len(gone) > 1 else ''}: {', '.join(gone)}. "
             f"Install with: {sys.executable} -m pip install {pips}  (all of them: -r {here / 'requirements.txt'})")


def _runs(path: str) -> bool:
    return bool(path) and os.path.isfile(path) and os.access(path, os.X_OK)


def _inside_meshpool() -> bool:
    """True when this kit runs inside the installed meshpool app (unless MH_ALLOW_SYSTEM_SOFFICE=1). A 0.0.30 user's Mac
    had 9 crashes of their own /Applications/LibreOffice.app, started by meshpool's Python: this lookup fell back to it
    when the app's copy was not found, and it ran in the user's own LibreOffice profile."""
    if os.environ.get("MH_ALLOW_SYSTEM_SOFFICE") == "1":
        return False
    try:
        from meshpool_harness import office_runtime
        if office_runtime.is_packaged():
            return True
    except Exception:                      # noqa: S110 - meshpool_harness not on the path: judge by where this file is
        pass
    here = str(Path(__file__).resolve()).replace("\\", "/")
    return ".app/Contents/" in here or "/programs/meshpool/" in here.lower()


def find_soffice() -> str | None:
    for var in ("SOFFICE", "MH_SOFFICE"):
        p = os.environ.get(var)
        if p and _runs(p):
            return p
    try:                                   # inside the meshpool app: its bundled LibreOffice
        from meshpool_harness import office_runtime
        p = office_runtime.find_soffice()
        if p and _runs(p):
            return p
    except Exception:                      # noqa: S110 - not inside the app (or no copy bundled): look on
        pass
    if _inside_meshpool():                 # the app runs only its own LibreOffice, never the computer's
        return None
    home = Path.home()
    fixed = [
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        str(home / "Applications/LibreOffice.app/Contents/MacOS/soffice"),
        "/usr/bin/soffice", "/usr/local/bin/soffice", "/snap/bin/libreoffice", "/usr/bin/libreoffice",
    ]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), r"C:\Program Files"):
        if base:
            fixed.append(str(Path(base) / "LibreOffice" / "program" / "soffice.exe"))
    fixed += sorted(str(p) for p in Path("/opt").glob("libreoffice*/program/soffice"))
    for p in fixed:
        if _runs(p):
            return p
    for name in ("soffice", "libreoffice"):
        p = shutil.which(name)
        if p and _runs(p) and _wrapper_target_exists(p):
            return p
    return None


def _wrapper_target_exists(p: str) -> bool:
    """A Homebrew `soffice` is a two-line script that execs the app; when the app was deleted it points at nothing."""
    try:
        with open(p, "rb") as f:
            head = f.read(400)
    except OSError:
        return False
    if not head.startswith(b"#!"):
        return True                        # a real program, not a script
    for tok in head.decode("utf-8", "ignore").split():
        tok = tok.strip('"\'')
        if tok.startswith("/") and tok.endswith("soffice") and not os.path.exists(tok):
            return False
    return True


def use_soffice(required: bool = False) -> str | None:
    """Put the LibreOffice found first on PATH as `soffice` and set SOFFICE, so the scripts that call a bare `soffice` use it."""
    p = find_soffice()
    if not p:
        if required:
            sys.exit("LibreOffice not found. Install it (macOS: brew install --cask libreoffice; Linux: apt install "
                     "libreoffice) or set SOFFICE to the soffice program.")
        return None
    os.environ["SOFFICE"] = p
    d = str(Path(p).parent)
    if Path(p).name.lower() not in ("soffice", "soffice.exe"):          # e.g. libreoffice: expose it as soffice
        shim = Path(tempfile.gettempdir()) / "kit-soffice-bin"
        shim.mkdir(exist_ok=True)
        link = shim / "soffice"
        if not link.exists():
            try:
                link.symlink_to(p)
            except OSError:
                return p
        d = str(shim)
    os.environ["PATH"] = d + os.pathsep + os.environ.get("PATH", "")
    return p


if __name__ == "__main__":
    # `eval "$(python3 tools/kitenv.py --shell)"` in a shell script, or plain: print the soffice path
    p = find_soffice()
    if "--shell" in sys.argv:
        if p:
            print(f'export SOFFICE="{p}"; export PATH="$PATH:{Path(p).parent}"')
        sys.exit(0)
    print(p or "")
    sys.exit(0 if p else 1)
