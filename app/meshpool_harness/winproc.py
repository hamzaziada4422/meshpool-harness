"""H-28: on Windows every process Meshpool starts gets CREATE_NO_WINDOW, so no console window flashes.

Every helper also starts at below normal priority (lowpri.py): LibreOffice, the tool servers and shell commands are
background work, and on a 4-core laptop with Outlook and Teams open the user's own programs must stay quick.
MH_LOW_PRIORITY=0 turns that off.

subprocess.run / check_output / call all go through Popen, so one wrapper on Popen.__init__ covers every spawn site
(ours and our libraries') instead of 90 call sites each remembering the flag. A site that asks for its own console
(CREATE_NEW_CONSOLE) or a detached process keeps what it asked for.

os.startfile is wrapped too: PowerPoint, Excel or the browser that a click in the app starts is the user's own program
and stays open when the app closes. It was in the app's job and ended with it, unsaved work included (Dec 2026).
"""
from __future__ import annotations

import os
import subprocess

from . import lowpri as LP

CREATE_NO_WINDOW = 0x08000000
_CREATE_NEW_CONSOLE = 0x00000010
_DETACHED_PROCESS = 0x00000008


def install(popen=None, name: str | None = None) -> bool:
    """Wrap `popen.__init__` (default subprocess.Popen) once. Returns True when installed (only on Windows)."""
    if (name or os.name) != "nt":
        return False
    popen = popen or subprocess.Popen
    if getattr(popen.__init__, "_mh_nowindow", False):
        return True
    orig = popen.__init__

    def init(self, *a, **kw):
        fl = kw.get("creationflags", 0) or 0
        if not fl & (_CREATE_NEW_CONSOLE | _DETACHED_PROCESS):
            kw["creationflags"] = LP.popen_flags(fl | CREATE_NO_WINDOW)
        elif fl & _DETACHED_PROCESS:                    # meant to outlive the app (the updater's installer): leave its job
            from meshpool_harness import winjob
            with winjob.door() as opened:
                if opened:
                    try:
                        return orig(self, *a, **{**kw, "creationflags": fl | winjob.CREATE_BREAKAWAY_FROM_JOB})
                    except OSError:                     # the job may not allow it after all: start it inside the job
                        pass
        orig(self, *a, **kw)

    init._mh_nowindow = True
    popen.__init__ = init
    if popen is subprocess.Popen and hasattr(os, "startfile"):
        os.startfile = outliving(os.startfile)
    return True


def outliving(orig):
    """os.startfile whose program does not end with the app."""
    def startfile(path, *a, **kw):
        from meshpool_harness import winjob
        if winjob.nested() and not a and not kw:        # a helper cannot open the app's job: File Explorer starts it
            target = _program(os.fspath(path))
            if target:
                subprocess.Popen(f'explorer.exe "{target}"')       # quoted whole: it splits its arguments at a comma
                return None
        with winjob.door(every=True):
            return orig(path, *a, **kw)
    return startfile


def _program(name: str) -> str:
    """The full path of a file, a folder or a program known by name ("excel", as in Start, Run); "" for the rest."""
    if '"' in name or "://" in name:
        return ""
    if os.path.exists(name):
        return os.path.abspath(name)
    try:
        import winreg
    except ImportError:
        return ""
    exe = name if name.lower().endswith(".exe") else name + ".exe"
    if "\\" in exe or "/" in exe:
        return ""
    for root in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            found = winreg.QueryValue(root, "Software\\Microsoft\\Windows\\CurrentVersion\\App Paths\\" + exe).strip('"')
        except OSError:
            continue
        found = os.path.expandvars(found)
        if os.path.isfile(found):
            return found
    import shutil
    found = shutil.which(exe)
    return os.path.abspath(found) if found else ""
