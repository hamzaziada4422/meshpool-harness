"""Conversions kept by what they were made from: the input's content (SHA-256), the target filter, the options of the
run (recalculate, import filter) and the profile id (LibreOffice build and settings). Not the file name, not the
caller: the same deck rendered by the validator, the reviewer and the layout check is converted once.

The content hash of a zip-based office file (xlsx, pptx, docx, odf) skips docProps/core.xml: python-pptx and
openpyxl write the current time into it on every save, so two byte-different saves of the same deck would never
match. Everything else in the file counts, member by member, decompressed.

Bounded by size (MH_OFFICE_CACHE_MB, default 256), oldest-used first. MH_CONVERT_CACHE=0 turns it off.
"""
from __future__ import annotations

import hashlib
import io
import os
import shutil
import time
import zipfile
from pathlib import Path

SKIP = frozenset({"docProps/core.xml"})


def enabled() -> bool:
    return os.environ.get("MH_CONVERT_CACHE", "1") != "0"


def limit_bytes() -> int:
    try:
        return max(16, int(os.environ.get("MH_OFFICE_CACHE_MB", "256"))) << 20
    except ValueError:
        return 256 << 20


_NESTED = (".xlsx", ".xlsm", ".docx", ".pptx", ".odt", ".ods", ".odp")
_NESTED_MAX = 64 << 20          # an embedded package larger than this is hashed by its bytes, not opened in memory


def _zip_digest(h, z: zipfile.ZipFile, depth: int) -> None:
    for info in sorted(z.infolist(), key=lambda i: i.filename):
        if info.filename in SKIP or info.is_dir():
            continue
        h.update(info.filename.encode("utf-8", "replace") + b"\0")
        if depth < 2 and info.filename.lower().endswith(_NESTED) and info.file_size <= _NESTED_MAX:
            data = z.read(info)
            if data[:2] == b"PK":
                try:
                    with zipfile.ZipFile(io.BytesIO(data)) as inner:
                        h.update(b"zip\0")
                        _zip_digest(h, inner, depth + 1)
                        h.update(b"\0")
                        continue
                except (zipfile.BadZipFile, RuntimeError, ValueError, NotImplementedError):
                    pass
            h.update(data)
        else:
            with z.open(info) as fh:
                for block in iter(lambda: fh.read(1 << 20), b""):
                    h.update(block)
        h.update(b"\0")


def content_hash(src: str | Path) -> str:
    """SHA-256 of what the file says: for a zip-based office file its members (names and bytes) without
    docProps/core.xml, and the office files embedded in it (a deck's chart workbooks) compared the same way, so saving
    the same content again (python-pptx and openpyxl write the save time into every core.xml) is the same file; for
    anything else its bytes."""
    h = hashlib.sha256()
    p = Path(src)
    try:
        if zipfile.is_zipfile(p):
            with zipfile.ZipFile(p) as z:
                h.update(b"zip\0")
                _zip_digest(h, z, 0)
                return h.hexdigest()
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
        h = hashlib.sha256()                                # unreadable as a zip: hash the bytes as they are
    with open(p, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def key(src: str | Path, to: str, profile_id: str, recalc: bool = False, infilter: str = "") -> str:
    sig = repr((content_hash(src), str(to), bool(recalc), str(infilter or ""), profile_id))
    return hashlib.sha256(sig.encode("utf-8")).hexdigest()[:40]


def folder() -> Path:
    from meshpool_harness.office_runtime import profile
    return profile.root() / "cache"


def _ext(to: str) -> str:
    return str(to).split(":", 1)[0] or "out"


def get(k: str, to: str, dest: Path) -> bool:
    """Copy a kept conversion to dest (written whole, then moved in). False when there is none."""
    if not enabled():
        return False
    f = folder() / f"{k}.{_ext(to)}"
    try:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(f"{dest.name}.{os.getpid()}.{time.monotonic_ns()}.part")
        shutil.copyfile(f, tmp)
        _replace(tmp, dest)
        os.utime(f)                                         # recently used: kept longest
    except OSError:
        return False
    return True


def put(k: str, to: str, made: Path) -> None:
    if not enabled():
        return
    try:
        d = folder()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f"{k}.{os.getpid()}.{time.monotonic_ns()}.part"
        shutil.copyfile(made, tmp)
        _replace(tmp, d / f"{k}.{_ext(to)}")
        trim()
    except OSError:
        pass


def trim() -> None:
    d = folder()
    try:
        files = [f for f in d.iterdir() if f.is_file()]
    except OSError:
        return
    now = time.time()
    keep, total = [], 0
    for f in files:
        try:
            st = f.stat()
        except OSError:
            continue
        if f.name.endswith(".part"):
            if now - st.st_mtime > 3600:                    # left by a crash
                f.unlink(missing_ok=True)
            continue
        keep.append((st.st_mtime, st.st_size, f))
        total += st.st_size
    for _, size, f in sorted(keep):
        if total <= limit_bytes():
            break
        f.unlink(missing_ok=True)
        total -= size


def _replace(tmp: Path, out: Path) -> None:
    """os.replace that waits out Windows' "access denied" while another process reads or replaces the same file."""
    for i in range(6):
        try:
            os.replace(tmp, out)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    os.replace(tmp, out)
