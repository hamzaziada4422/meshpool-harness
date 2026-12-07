"""Log files that rotate by size while the app runs (H-23): the app log, each MCP server's log and Pi's log.

RotatingFile is a small text file object backed by logging.handlers.RotatingFileHandler (path, path.1, path.2, ...).
PipedLog gives a child process a pipe for its stderr and copies what arrives into a RotatingFile, because a child that
writes straight into a file keeps writing to the old, renamed file after a rotation."""
from __future__ import annotations

import logging
import logging.handlers
import os
import threading
import time
from pathlib import Path


def swallowed(exc, where):                 # one debug-log line for an error carried on after (core/swallowed.py);
    try:                                   # imported here, when used, so importing this module stays as it was
        from meshpool_harness.core.swallowed import swallowed as _note
    except ImportError:                    # run on its own, outside the app: no debug log to write to
        return
    _note(exc, where)


MAX_BYTES = 5_000_000
BACKUPS = 3


class RotatingFile:
    encoding = "utf-8"

    def __init__(self, path, max_bytes: int = MAX_BYTES, backups: int = BACKUPS, stamp: bool = False):
        self.path = Path(path)
        self.stamp = stamp                             # each line starts with the local time (app.log: audit B7)
        self._bol = True
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._h = logging.handlers.RotatingFileHandler(self.path, maxBytes=max_bytes, backupCount=backups,
                                                       encoding="utf-8", errors="replace")
        self._h.terminator = ""
        # Reentrant: when this file is sys.stderr, an error inside emit() is reported by logging (handleError) to
        # sys.stderr, which is this file again, on the same thread. A plain Lock deadlocked the app there.
        self._lock = threading.RLock()
        self._piece = max(1, int(max_bytes) // 4)      # chars per record: even 4-byte characters stay within one file
        self.closed = False

    def write(self, s) -> int:
        if not s or self.closed:
            return 0
        if isinstance(s, bytes):
            s = s.decode("utf-8", "replace")
        with self._lock:
            if self.stamp:
                s = self._stamped(s)
            try:
                # One record is never split by the handler, so a big write (a pump that fell behind reads up to 64 KB at
                # once) would make a file larger than max_bytes: cut it into pieces that each fit.
                for i in range(0, len(s), self._piece):
                    self._h.emit(logging.LogRecord("meshpool", logging.INFO, "", 0, s[i:i + self._piece], None, None))
            except Exception:  # noqa: BLE001 - a full disk must not crash the app
                return 0
        return len(s)

    def _stamped(self, s: str) -> str:
        now = time.strftime("%Y-%m-%d %H:%M:%S%z ")
        out = []
        for piece in s.splitlines(keepends=True):
            if self._bol:
                out.append(now)
            out.append(piece)
            self._bol = piece.endswith("\n")
        return "".join(out)

    def flush(self) -> None:
        with self._lock:
            try:
                self._h.flush()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "logfiles.RotatingFile.flush")

    def tell(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0

    def isatty(self) -> bool:
        return False

    def close(self) -> None:
        self.closed = True
        with self._lock:
            try:
                self._h.close()
            except Exception as _e:  # noqa: BLE001
                swallowed(_e, "logfiles.RotatingFile.close")


def scrub_lines(path, needle: str = "?k=", backups: int = BACKUPS) -> int:
    """Remove every line that contains needle from a log and its rotated copies (path.1, path.2, ...). Older builds
    wrote the app's one-time access link (http://127.0.0.1:PORT/?k=...) into app.log, which any local process may
    read (audit 0.0.21, B8). Returns how many lines were removed, or -1 when a file could not be rewritten. Call it
    before anything writes to the log."""
    from meshpool_harness import fsio
    removed = 0
    p = Path(path)
    for f in [p] + [p.with_name(f"{p.name}.{i}") for i in range(1, backups + 1)]:
        try:
            raw = f.read_bytes()
        except OSError:
            continue
        if needle.encode() not in raw:
            continue
        lines = raw.splitlines(keepends=True)
        keep = [ln for ln in lines if needle.encode() not in ln]
        try:
            fsio.atomic_write_bytes(f, b"".join(keep))
        except OSError:                    # Windows: the launcher holds app.log open, so rewrite it in place
            try:
                with open(f, "r+b") as fh:
                    fh.write(b"".join(keep))
                    fh.truncate()
            except OSError:
                return -1
        removed += len(lines) - len(keep)
    return removed


class PipedLog:
    """stderr=PipedLog(path) for subprocess.Popen: call release() once the child has started, close() when it is done."""

    def __init__(self, path, max_bytes: int = MAX_BYTES, backups: int = BACKUPS, stamp: bool = False):
        self.sink = RotatingFile(path, max_bytes, backups, stamp=stamp)
        self.path = self.sink.path
        self._r, self._w = os.pipe()
        self._wopen = True
        self._t = threading.Thread(target=self._pump, daemon=True, name="log-pump")
        self._t.start()

    def fileno(self) -> int:
        return self._w

    def _pump(self) -> None:
        try:
            with os.fdopen(self._r, "rb", closefd=True) as f:
                while True:
                    chunk = f.read1(65536) if hasattr(f, "read1") else f.read(65536)
                    if not chunk:
                        break
                    self.sink.write(chunk.decode("utf-8", "replace"))
        except (OSError, ValueError):
            pass

    def release(self) -> None:
        """Close this process's copy of the write end: the pump ends when the child (and what it started) exits."""
        if self._wopen:
            self._wopen = False
            try:
                os.close(self._w)
            except OSError:
                pass

    def tell(self) -> int:
        return self.sink.tell()

    def flush(self) -> None:
        self._t.join(0.3)                 # whatever the child printed before it exited has been copied
        self.sink.flush()

    def close(self) -> None:
        self.release()
        self._t.join(1.0)
        self.sink.close()


# ---------------------------------------------------------------- crash diagnostics
CRASH_LOG = "crash.log"
CRASH_MAX = 2_000_000                     # bytes; the file is moved to crash.log.1 at start once it is bigger
_CRASH: dict = {}
_CRASH_LOCK = threading.RLock()


def install_crash_handlers(folder) -> Path | None:
    """At app start: a native crash (a segfault in a library, an abort) writes the Python stack of every thread to
    folder/crash.log through faulthandler, and an uncaught exception in the main thread or any other thread is written
    there too, with its time and thread name, before the usual report on stderr (app.log). On Mac and Linux app.log is
    a pipe copied by a thread that dies with the process, so a crash report written there would be lost: crash.log is
    a plain file, kept open for the life of the process. Safe to call again (does nothing). Returns the file's path,
    or None when it could not be opened."""
    import faulthandler
    import sys
    with _CRASH_LOCK:
        if _CRASH.get("file") is not None:
            return _CRASH["path"]
        path = Path(folder) / CRASH_LOG
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            try:
                if path.stat().st_size > CRASH_MAX:
                    os.replace(path, path.with_name(CRASH_LOG + ".1"))
            except OSError:
                pass
            f = open(path, "a", encoding="utf-8", errors="replace")      # noqa: SIM115 - kept open on purpose
        except OSError:
            return None
        _CRASH.update(file=f, path=path)
        _crash_write(f"\n=== {time.strftime('%Y-%m-%d %H:%M:%S%z')} pid {os.getpid()} started\n")
        try:
            faulthandler.enable(file=f, all_threads=True)
        except Exception:  # noqa: BLE001, S110 - no fileno (an odd stream): the hooks below still log
            pass
        prev_sys, prev_thread = sys.excepthook, threading.excepthook

        def sys_hook(tp, value, tb):
            _crash_exception("main thread", tp, value, tb)
            try:
                prev_sys(tp, value, tb)
            except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
                pass

        def thread_hook(args):
            if args.exc_type is SystemExit:
                return prev_thread(args)
            name = getattr(args.thread, "name", None) or "a thread"
            _crash_exception(f"thread {name}", args.exc_type, args.exc_value, args.exc_traceback)
            try:
                prev_thread(args)
            except Exception:  # noqa: BLE001, S110 - best effort: cleanup or a log that must never raise
                pass

        sys.excepthook, threading.excepthook = sys_hook, thread_hook
        return path


def _crash_write(text: str) -> None:
    with _CRASH_LOCK:
        f = _CRASH.get("file")
        if f is None:
            return
        try:
            f.write(text)
            f.flush()
        except Exception:  # noqa: BLE001, S110 - a full disk must not make a crash worse
            pass


def _crash_exception(where: str, tp, value, tb) -> None:
    import traceback
    try:
        text = "".join(traceback.format_exception(tp, value, tb))
    except Exception:  # noqa: BLE001
        text = f"{getattr(tp, '__name__', tp)}: {value!r}\n"
    _crash_write(f"--- {time.strftime('%Y-%m-%d %H:%M:%S%z')} uncaught exception in {where}\n{text}")
