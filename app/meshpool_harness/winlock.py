"""Windows: a rename that waits for a file someone is holding for a moment.

Antivirus, the search indexer and OneDrive open a file just after it is written, and Windows then refuses to replace it
(PermissionError) for a few tenths of a second. On Linux and Mac the same rename works. fsio.py and config.py already
try again; about 40 other places that write a temporary file and rename it over the real one did not, so a saved
setting, plan, skill, thumbnail or finished deck was lost to a scan. As with winproc.py, one wrapper covers every place,
ours and our libraries' (pathlib's Path.replace and Path.rename call os.replace and os.rename too).

A file really open in Word or Excel is still refused after WAIT_S, with the error it always gave."""
from __future__ import annotations

import errno
import os
import time

WAIT_S = 1.0
_STEP_S = 0.05
_BUSY = (5, 32, 33)                  # access denied (a target that is open), sharing violation, lock violation


def raw(fn):
    """The function without the wait, for a caller that has its own loop (fsio, config)."""
    return getattr(fn, "_mh_raw", fn)


def _patient(fn):
    def wait(src, dst, *a, **kw):
        end = time.monotonic() + WAIT_S
        while True:
            try:
                return fn(src, dst, *a, **kw)
            except PermissionError as e:
                if getattr(e, "winerror", None) not in (*_BUSY, None) or time.monotonic() >= end or os.path.isdir(dst):
                    raise                                      # a folder in the way never goes by itself
                time.sleep(_STEP_S)
    wait._mh_raw = fn
    wait.__name__, wait.__doc__ = fn.__name__, fn.__doc__
    return wait


def install(name: str | None = None, mod=os) -> bool:
    """Wrap os.replace and os.rename once. True when installed (only on Windows)."""
    if (name or os.name) != "nt":
        return False
    for f in ("replace", "rename"):
        if not hasattr(getattr(mod, f), "_mh_raw"):
            setattr(mod, f, _patient(getattr(mod, f)))
    return True


def _open_to_delete(path: str, _flags: int = 0) -> int:
    """Windows: open the file asking for the right to delete it, which is what replacing and deleting need, and close it.
    A program that lets others write but not delete refuses this (Python's own open() asks only to read or write and
    would get through); a read-only file does not. Raises PermissionError with the Windows code."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                              wintypes.DWORD, wintypes.HANDLE]
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    # DELETE; share read, write and delete; OPEN_EXISTING; FILE_FLAG_BACKUP_SEMANTICS and _OPEN_REPARSE_POINT
    h = k.CreateFileW(path, 0x00010000, 7, None, 3, 0x02200000, None)
    if h in (None, wintypes.HANDLE(-1).value, -1):
        code = ctypes.get_last_error()
        e = PermissionError(errno.EACCES, "in use") if code in _BUSY else OSError(errno.EIO, f"error {code}")
        e.winerror = code
        raise e
    k.CloseHandle(h)
    return -1


def held(path, name: str | None = None, opener=None, tries: int = 6) -> bool:
    """Another program has the file open so that it cannot be replaced or removed (Word and Excel do this). Asked without
    changing it; a scan that lets go within a moment does not count. Never on Mac or Linux, where an open file can be
    replaced."""
    if (name or os.name) != "nt" or os.path.isdir(path) or os.path.islink(path):
        return False
    opener = opener or _open_to_delete
    for i in range(tries):
        try:
            fd = opener(os.fspath(path), os.O_RDWR | getattr(os, "O_BINARY", 0))
            if fd >= 0:
                os.close(fd)
            return False
        except PermissionError as e:
            if getattr(e, "winerror", None) not in (32, 33, None):
                return False                                        # not ours to change: said where it is written
        except OSError:
            return False
        if i < tries - 1:
            time.sleep(_STEP_S)
    return True
