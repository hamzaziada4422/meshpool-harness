"""One LibreOffice render per deck version inside a forge job.

A forge build draws the deck again after every repair, undo, re-layout and review round, and each of those draws
used to be rendered by LibreOffice: the validator's render check, the bubble-label pass, the partner review and the
layout look each made their own PDF of the same deck.pptx (the Dec 2026 office audit counted 9 to 15 renders per deck).
Inside a job (`session()`, opened by build.build), the first render of a deck version is kept and every later ask for
the same version gets that PDF; a version that really changed is rendered again.

"The same version" is what the deck says, not its bytes: the zip members, without docProps/core.xml, and with the
workbooks embedded behind each chart compared the same way. python-pptx stamps the save time into the deck's own
core.xml and into the core.xml of every embedded chart workbook, so two saves of unchanged slides never match byte for
byte (the office runtime's own cache, keyed on the outer package, misses them for that reason). LibreOffice does not
draw either of those files.

Outside a session nothing is kept: `pdf()` renders into the folder given, as the callers did before.
"""
from __future__ import annotations

import contextlib
import contextvars
import functools
import hashlib
import io
import shutil
import tempfile
import threading
import zipfile
from pathlib import Path

SKIP = frozenset({"docProps/core.xml"})
_NESTED = (".xlsx", ".xlsm", ".docx", ".pptx", ".odt", ".ods", ".odp")


def _zip_digest(h, z: zipfile.ZipFile, depth: int) -> None:
    for info in sorted(z.infolist(), key=lambda i: i.filename):
        if info.filename in SKIP or info.is_dir():
            continue
        data = z.read(info)
        h.update(info.filename.encode("utf-8", "replace") + b"\0")
        if depth < 2 and info.filename.lower().endswith(_NESTED) and data[:2] == b"PK":
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as inner:
                    h.update(b"zip\0")
                    _zip_digest(h, inner, depth + 1)
                    h.update(b"\0")
                    continue
            except (zipfile.BadZipFile, RuntimeError, ValueError, NotImplementedError):
                pass
        h.update(data)
        h.update(b"\0")


def version_key(path: str | Path) -> str:
    """SHA-256 of what the deck says: its members without docProps/core.xml, embedded packages compared the same way;
    a file that is not a zip, by its bytes."""
    h = hashlib.sha256()
    try:
        with zipfile.ZipFile(path) as z:
            h.update(b"zip\0")
            _zip_digest(h, z, 0)
            return h.hexdigest()
    except (zipfile.BadZipFile, OSError, RuntimeError, ValueError, NotImplementedError):
        h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


class _Session:
    def __init__(self):
        self.root = Path(tempfile.mkdtemp(prefix="forge-pdf-"))
        self.lock = threading.Lock()
        self.made: dict[str, Path] = {}
        self.flight: dict[str, threading.Lock] = {}
        self.renders = 0            # LibreOffice asked to draw a deck version
        self.reused = 0             # a version already drawn in this job

    def close(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)


_CURRENT: contextvars.ContextVar[_Session | None] = contextvars.ContextVar("forge_deck_pdf", default=None)


@contextlib.contextmanager
def session():
    """Keep one PDF per deck version until the block ends (its PDFs are removed then). Nested: the outer one is used."""
    if _CURRENT.get() is not None:
        yield _CURRENT.get()
        return
    s = _Session()
    tok = _CURRENT.set(s)
    try:
        yield s
    finally:
        _CURRENT.reset(tok)
        s.close()


def per_job(fn):
    """Run fn inside a session()."""
    @functools.wraps(fn)
    def wrapped(*a, **kw):
        with session():
            return fn(*a, **kw)
    return wrapped


def stats() -> dict | None:
    s = _CURRENT.get()
    return None if s is None else {"renders": s.renders, "reused": s.reused}


def made(path: str | Path) -> Path | None:
    """The PDF this job already made of the deck as it is now, or None (no session, or this version not drawn yet).
    Never renders."""
    s = _CURRENT.get()
    if s is None:
        return None
    try:
        k = version_key(path)
    except OSError:
        return None
    with s.lock:
        p = s.made.get(k)
    return p if p is not None and p.is_file() else None


def _default_convert(src, to, out_dir, timeout=240):
    from . import common
    return common.soffice_convert(src, to, out_dir, timeout)


def pdf(path: str | Path, out_dir: str | Path, timeout: float = 240, convert=None) -> Path:
    """The PDF of the deck at `path`. In a session: the one already made of this version, else rendered once and kept
    (out_dir is not used). Outside one: rendered into out_dir. `convert` is the converter to use (the caller's
    soffice_convert); raises what it raises (office_runtime.Unavailable, RuntimeError with LibreOffice's reason)."""
    convert = convert or _default_convert
    s = _CURRENT.get()
    if s is None:
        return Path(convert(str(path), "pdf", str(out_dir), timeout))
    k = version_key(path)
    with s.lock:
        hit = s.made.get(k)
        if hit is not None and hit.is_file():
            s.reused += 1
            return hit
        lk = s.flight.setdefault(k, threading.Lock())
    with lk:                                         # one render per version, also when two threads ask at once
        with s.lock:
            hit = s.made.get(k)
            if hit is not None and hit.is_file():
                s.reused += 1
                return hit
        d = s.root / k[:24]
        d.mkdir(parents=True, exist_ok=True)
        got = Path(convert(str(path), "pdf", str(d), timeout))
        with s.lock:
            s.made[k] = got
            s.renders += 1
        return got
