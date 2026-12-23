"""One lock and one shared reader for every PDF the app opens.

PDFium (pypdfium2) is not thread-safe: two threads opening, rendering or closing documents at the same time can crash
the whole process (a segfault, not a Python error). Every module that touches pypdfium2 takes LOCK around the open,
the reads/renders and the close, so only one thread is ever inside PDFium.

Opening a PDF is the expensive part (parse the file, build the page tree; pypdf also keeps every object it read), and
one read of a report used to open the same file four times (text, figures, scan check, render). So the app keeps ONE
small shared cache of open documents instead of a reader per read:

  * lazy: nothing is opened until a read asks; the file is read once into memory (no file handle stays open, so a
    temp folder holding the PDF can still be deleted on Windows);
  * shared: the PDFium document and the pypdf reader of one file are opened once and reused by every caller, keyed by
    path + modified time + size (a rewritten file is a new entry, the old one is dropped);
  * bounded: at most MAX_DOCS files / MAX_BYTES in memory (half on a low-memory laptop; a file over MAX_FILE is read
    the old way, opened and closed per call);
  * idle shutdown: an entry nobody holds is closed after MH_PDF_IDLE_S seconds (60, shorter on low memory) by one
    small daemon thread that ends when the cache is empty; close_all() runs at exit and can be called on teardown.

The shared document is READ-ONLY for everyone: a caller that edits pages (remove_obj, gen_content, insert) opens its
own pypdfium2.PdfDocument under LOCK instead (render_qa does), or the next reader would see the edited pages.

Children (pages, text pages, bitmaps) are closed explicitly before their document: if a child is left to the
garbage collector it can be finalized after its document closed, on any thread, outside the lock, which is what
printed "pypdfium2 ... _close_template ... AssertionError" during forge runs.

    with document(path) as doc:                 # LOCK held for the whole block; the shared doc is NOT closed on exit
        ...
    doc = checkout(path); ...; checkin(path)    # the same, for a reader that works across several calls (LOCK per call)
    with reader(path) as r:                     # the shared pypdf PdfReader (one thread at a time per file)
        ...
    imgs = render_pages(path, [0, 1], width=1280)   # RGB PIL images, each page and bitmap closed before the doc
"""
from __future__ import annotations

import atexit
import io
import os
import threading
import time
from contextlib import contextmanager
from pathlib import Path


def swallowed(exc, where):             # one debug-log line for an error carried on after (core/swallowed.py)
    try:
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:
        return
    _note(exc, where)


LOCK = threading.RLock()     # reentrant: a helper can be called from inside another module's locked block


def _locked(fn):
    def call(*args):
        with LOCK:
            return fn(*args)
    call.__name__ = getattr(fn, "__name__", "pdfium_call")
    call.__wrapped__ = fn
    return call


def guard_every_call() -> bool:
    """Every PDFium function holds LOCK while it runs, whoever calls it: a module that forgot the lock, pypdfium2's own
    finalizers (a page or document freed by the garbage collector on any thread), another library on pypdfium2. The
    app crashed twice (macOS crash reports, 0.0.30) with one thread in FPDF_LoadPage and another freeing a document in
    FPDF_CloseDocument at the same moment: a segfault that takes the whole app down, not a Python error. pypdfium2
    looks its functions up on pypdfium2.raw at each call, so wrapping them there covers every caller. Once per process;
    False when pypdfium2 is not installed."""
    try:
        import ctypes
        import pypdfium2.raw as raw
    except Exception:  # noqa: BLE001 - no pypdfium2: nothing to guard
        return False
    if getattr(raw, "_meshpool_locked", False):
        return True
    with LOCK:
        for name in list(vars(raw)):
            fn = getattr(raw, name, None)
            if isinstance(fn, ctypes._CFuncPtr):
                setattr(raw, name, _locked(fn))
        raw._meshpool_locked = True
    return True


guard_every_call()

MAX_DOCS = 2                 # open files kept at once (1 on a low-memory laptop)
MAX_BYTES = 96 * 1024 * 1024  # their bytes together (half on a low-memory laptop)
MAX_FILE = 48 * 1024 * 1024   # a bigger file is not kept: opened and closed per call, as before
IDLE_S = 60.0                # an entry nobody holds is closed after this long unused (MH_PDF_IDLE_S overrides)

_CACHE: dict = {}            # (realpath, mtime_ns, size) -> _Entry, oldest first
_CLOCK = threading.RLock()   # guards _CACHE and the entries' counters (never held while PDFium or pypdf works)
_REAPER: list = []           # the one idle-shutdown thread while there is anything to close
STATS = {"opened": 0, "reused": 0, "closed": 0}   # counters for tests and the incident log


class _Entry:
    __slots__ = ("key", "data", "doc", "reader", "pins", "used", "rlock", "dead")

    def __init__(self, key, data):
        self.key, self.data, self.doc, self.reader = key, data, None, None
        self.pins, self.used, self.dead = 0, time.monotonic(), False
        self.rlock = threading.RLock()      # one thread at a time inside this file's pypdf reader

    def close(self):
        """Close what is open (PDFium under LOCK) and drop the bytes. The caller made sure nobody holds it."""
        doc, self.doc, self.reader, self.data, self.dead = self.doc, None, None, b"", True
        if doc is not None:
            with LOCK:
                try:
                    doc.close()
                except Exception as exc:  # noqa: BLE001 - already closed or damaged: nothing left to free
                    swallowed(exc, "pdfium_lock.close")
        STATS["closed"] += 1


def _limits() -> tuple[int, int]:
    try:
        from meshpool_harness import lowmem
        lv = lowmem.level()
    except Exception:  # noqa: BLE001
        lv = 0
    return (MAX_DOCS if lv == 0 else 1), (MAX_BYTES if lv == 0 else MAX_BYTES // 2)


def _idle_s() -> float:
    try:
        from meshpool_harness import lowmem
        return float(lowmem.idle("MH_PDF_IDLE_S", IDLE_S, floor=10.0))
    except Exception:  # noqa: BLE001
        return IDLE_S


def _key(path) -> tuple:
    p = os.path.realpath(str(path))
    st = os.stat(p)
    return (p, st.st_mtime_ns, st.st_size)


def _evict_locked(keep=None) -> list:
    """Entries to close: stale versions of a file, then the oldest unheld ones until under the limits. Returned, not
    closed, so the caller closes them outside _CLOCK (closing takes LOCK)."""
    n_max, b_max = _limits()
    out = []
    if keep is not None:
        for k, e in list(_CACHE.items()):
            if e is not keep and e.pins == 0 and k[0] == keep.key[0]:      # an older version of the same file
                _CACHE.pop(k)
                out.append(e)
    for k, e in list(_CACHE.items()):
        if len(_CACHE) <= n_max and sum(x.key[2] for x in _CACHE.values()) <= b_max:
            break
        if e.pins == 0 and e is not keep:
            _CACHE.pop(k)
            out.append(e)
    return out


def _reap_loop():
    while True:
        idle = _idle_s()
        time.sleep(max(1.0, min(10.0, idle / 2)) if idle > 0 else 10.0)
        now = time.monotonic()
        dead = []
        with _CLOCK:
            for k, e in list(_CACHE.items()):
                if e.pins == 0 and idle > 0 and now - e.used >= idle:
                    _CACHE.pop(k)
                    dead.append(e)
            stop = not _CACHE
            if stop:
                _REAPER.clear()
        for e in dead:
            e.close()
        if stop:
            return


def _start_reaper_locked():
    if not _REAPER:
        t = threading.Thread(target=_reap_loop, name="pdf-idle-shutdown", daemon=True)
        _REAPER.append(t)
        t.start()


def _entry(path) -> tuple[_Entry, bool]:
    """The shared entry for this file version, pinned for the caller. (entry, cached): a file over MAX_FILE is not
    cached, so its entry is private and closed when released."""
    key = _key(path)
    with _CLOCK:
        e = _CACHE.get(key)
        if e is not None and not e.dead:
            e.pins += 1
            e.used = time.monotonic()
            _CACHE[key] = _CACHE.pop(key)            # most recently used last
            STATS["reused"] += 1
            return e, True
    big = key[2] > MAX_FILE
    if big:
        e = _Entry(key, b"")
        e.pins = 1
        return e, False
    with open(key[0], "rb") as fh:                   # read once, then no file handle stays open
        data = fh.read()
    e = _Entry(key, data)
    e.pins = 1
    drop = []
    with _CLOCK:
        again = _CACHE.get(key)
        if again is not None and not again.dead:     # another thread opened it meanwhile: share that one
            again.pins += 1
            again.used = time.monotonic()
            STATS["reused"] += 1
            return again, True
        _CACHE[key] = e
        STATS["opened"] += 1
        drop = _evict_locked(keep=e)
        _start_reaper_locked()
    for x in drop:
        x.close()
    return e, True


def _release(e: _Entry, cached: bool) -> None:
    with _CLOCK:
        e.pins = max(0, e.pins - 1)
        e.used = time.monotonic()
        closing = (not cached) and e.pins == 0
        if closing:
            _CACHE.pop(e.key, None)
        drop = [] if closing else _evict_locked()
    if closing:
        e.close()
    for x in drop:
        x.close()


def _pdfium_doc(e: _Entry):
    """The entry's PDFium document, opened on first use (caller holds LOCK)."""
    if e.doc is None:
        import pypdfium2 as pdfium
        e.doc = pdfium.PdfDocument(e.data if e.data else e.key[0])
    return e.doc


_PINS: dict = {}             # id(doc) -> (entry, cached): what checkin() releases


def checkout(path: str | Path):
    """The shared PDFium document of this file (opened on first use). Pair with checkin(path, doc). Call PDFium on it
    only while holding LOCK; the document is not closed by anyone while it is checked out."""
    e, cached = _entry(path)
    try:
        with LOCK:
            doc = _pdfium_doc(e)
    except BaseException:
        _release(e, cached)
        raise
    with _CLOCK:
        _PINS.setdefault(id(doc), []).append((e, cached))
    return doc


def checkin(doc) -> None:
    """Give a checked-out document back (it stays open in the cache until it is idle or evicted)."""
    with _CLOCK:
        lst = _PINS.get(id(doc))
        if not lst:
            return
        e, cached = lst.pop()
        if not lst:
            _PINS.pop(id(doc), None)
    _release(e, cached)


@contextmanager
def document(path: str | Path):
    """The file's shared PDFium document, under LOCK for the whole block. It is not closed on exit: it is reused by the
    next read of the same file and closed when idle."""
    with LOCK:
        doc = checkout(path)
        try:
            yield doc
        finally:
            checkin(doc)


@contextmanager
def reader(path: str | Path):
    """The file's shared pypdf PdfReader (opened on first use), one thread at a time per file."""
    e, cached = _entry(path)
    try:
        with e.rlock:
            if e.reader is None:
                from pypdf import PdfReader
                e.reader = PdfReader(io.BytesIO(e.data)) if e.data else PdfReader(e.key[0])
            yield e.reader
    finally:
        _release(e, cached)


def release(path: str | Path) -> None:
    """Close this file's idle entries now (a caller about to delete or rewrite the PDF)."""
    p = os.path.realpath(str(path))
    with _CLOCK:
        dead = [_CACHE.pop(k) for k in list(_CACHE) if k[0] == p and _CACHE[k].pins == 0]
    for e in dead:
        e.close()


def close_all() -> None:
    """Close every idle entry (app teardown, a memory squeeze). Entries still held close when released."""
    with _CLOCK:
        dead = [_CACHE.pop(k) for k in list(_CACHE) if _CACHE[k].pins == 0]
    for e in dead:
        e.close()


def open_count() -> int:
    with _CLOCK:
        return len(_CACHE)


atexit.register(close_all)


def page_image(page, *, scale: float, mode: str = "RGB", **render_kw):
    """Render one page (caller holds LOCK) to an independent PIL image and close the bitmap right away."""
    bm = page.render(scale=scale, **render_kw)
    try:
        img = bm.to_pil()
        img = img.convert(mode) if mode and img.mode != mode else img.copy()   # never share the bitmap's buffer
    finally:
        bm.close()
    return img


def page_array(page, *, scale: float, **render_kw):
    """Render one page (caller holds LOCK) to an independent numpy array and close the bitmap right away."""
    bm = page.render(scale=scale, **render_kw)
    try:
        return bm.to_numpy().copy()
    finally:
        bm.close()


def render_pages(path: str | Path, pages=None, *, scale: float | None = None, width: int | None = None,
                 mode: str = "RGB", **render_kw) -> list:
    """Render pages (0-based indexes; None = all) to PIL images. `width` (pixels) wins over `scale`."""
    out = []
    with document(path) as doc:
        idx = range(len(doc)) if pages is None else pages
        for i in idx:
            page = doc[i]
            try:
                s = width / max(1.0, page.get_width()) if width else (scale or 1.0)
                out.append(page_image(page, scale=s, mode=mode, **render_kw))
            finally:
                page.close()
    return out


def page_count(path: str | Path) -> int:
    with document(path) as doc:
        return len(doc)


# ---------- page objects across pypdfium2 4 and 5 -------------------------------------------------------------------------
# pypdfium2 5 named these get_bounds() / get_px_size(); 4 (the Mac app bundles 4.30.1) calls them get_pos() / get_size().
# Calling the 5 names on 4 raised AttributeError, which the callers swallowed: every scanned PDF page was taken for a blank
# page and a scanned annual report built nothing (Dec 2026, M4 Mac, 0.0.31).
def obj_bounds(obj) -> tuple:
    """(left, bottom, right, top) of a page object, in PDF points."""
    f = getattr(obj, "get_bounds", None) or obj.get_pos
    return tuple(f())


def image_px(obj) -> tuple:
    """(width, height) in pixels of an image object."""
    f = getattr(obj, "get_px_size", None) or obj.get_size
    return tuple(f())


def text_pieces(tp) -> list[tuple[str, tuple]]:
    """[(text, (left, bottom, right, top))] of the pieces of text of an open text page, as drawn. A sign the face of a line
    does not have (the hyphen that does not break, in many) is drawn from another face, in the gap the line leaves for it,
    and PDFium gives it as a piece of its own inside the first: it is put back in its line. Two texts that really are on
    top of each other stay two pieces."""
    got = [tp.get_rect(i) for i in range(tp.count_rects())]
    out = [[tp.get_text_bounded(*r).strip(), r] for r in got]
    for k, (sign, (l, b, r, t)) in enumerate(out):
        if not 0 < len(sign) <= 2:
            continue
        for j, (_text, (l1, b1, r1, t1)) in enumerate(out):
            if j != k and out[j][0] and l1 < l and r < r1 and b1 <= (b + t) / 2 <= t1 and r - l < t1 - b1 and \
                    tp.get_text_bounded(l, b1, r, t1).strip() == sign:      # nothing of the line itself is drawn there
                before, after = tp.get_text_bounded(l1, b1, l, t1), tp.get_text_bounded(r, b1, r1, t1)
                out[j][0], out[k][0] = (before.rstrip(" ") + sign + after.lstrip(" ")).strip(), ""
                break
    return [(text, r) for text, r in out if text]
