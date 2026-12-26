"""When a file last changed, as the disk itself keeps it: no program sets it back, where `cp -p`, `touch -r` and robocopy do
set the date people see. On Linux and macOS that is st_ctime. On Windows st_ctime is when the file was made, and the time
wanted here is ChangeTime (FILE_BASIC_INFO), asked for file by file without opening the content."""
from __future__ import annotations

import ctypes
import os

TELLS = {"NTFS", "REFS"}         # the disks of Windows that keep ChangeTime; FAT has none, and a server's answer is its own
_LOCAL = {2, 3, 6}               # GetDriveTypeW: removable, fixed, RAM disk (4 is a network drive)
_1601 = 116_444_736_000_000_000  # Windows counts from 1601, in steps of 100 ns


class FileBasicInfo(ctypes.Structure):
    _fields_ = [(n, ctypes.c_int64) for n in ("CreationTime", "LastAccessTime", "LastWriteTime", "ChangeTime")] + \
               [("FileAttributes", ctypes.c_uint32)]


def clock(root, name: str | None = None, k=None):
    """-> f(path, its lstat): when the file last changed, in ns, or 0 where this disk does not tell."""
    if (name or os.name) != "nt":
        return lambda p, st: st.st_ctime_ns
    p_, d, w = ctypes.c_void_p, ctypes.c_uint32, ctypes.c_wchar_p
    k = k or ctypes.WinDLL("kernel32")
    for f, res, args in (("GetVolumePathNameW", ctypes.c_int, [w, p_, d]), ("GetDriveTypeW", d, [w]),
                         ("GetVolumeInformationW", ctypes.c_int, [w, p_, d, p_, p_, p_, p_, d]),
                         ("CreateFileW", p_, [w, d, d, p_, d, d, p_]), ("CloseHandle", ctypes.c_int, [p_]),
                         ("GetFileInformationByHandleEx", ctypes.c_int, [p_, ctypes.c_int, p_, d])):
        getattr(k, f).restype, getattr(k, f).argtypes = res, args
    volume, kind = ctypes.create_unicode_buffer(1024), ctypes.create_unicode_buffer(64)
    if not (k.GetVolumePathNameW(str(root), volume, 1024) and k.GetDriveTypeW(volume.value) in _LOCAL
            and k.GetVolumeInformationW(volume.value, None, 0, None, None, None, kind, 64) and kind.value.upper() in TELLS):
        return lambda p, st: 0

    def changed(p, st) -> int:
        # FILE_READ_ATTRIBUTES, which an open Word or Excel does not refuse; share all; OPEN_EXISTING; backup semantics
        # and the link itself, not what it points to
        h = k.CreateFileW(str(p), 0x80, 7, None, 3, 0x02200000, None)
        if h in (None, p_(-1).value, -1):
            return 0
        try:
            info = FileBasicInfo()
            ok = k.GetFileInformationByHandleEx(h, 0, ctypes.byref(info), ctypes.sizeof(info))
            return (info.ChangeTime - _1601) * 100 if ok and info.ChangeTime > _1601 else 0
        finally:
            k.CloseHandle(h)
    return changed
