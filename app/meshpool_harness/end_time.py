"""The time between the last answer of a turn and the file in the person's hands, when the turn made a large workbook.

Some twenty checks each open the files of a turn. For a small workbook that is a few seconds. One with 2.4 million cells was not handed over after
eight and a half minutes, Stop did nothing meanwhile, and a normal kill didn't end the process (1 Jan 2027). So:
- a workbook with more than ONCE_BYTES of sheets is read by the end check alone (once_only);
- from LARGE_BYTES on, one Clock holds over every step from the last answer to delivery. A step that isn't done in time is left where it is, and the
  turn goes on without it;
- Stop, and a signal that ends the process, go through at any moment and at every size: 20,000 formulas in 1.5 MB went on for 24 seconds after Stop."""
from __future__ import annotations

import contextvars
import ctypes
import os
import threading
import time
import zipfile
from pathlib import Path

LARGE_BYTES, ONCE_BYTES = 2_000_000, 15_000_000      # the sheets of a workbook, unpacked: about 50,000 and 400,000 cells
ALL_SECONDS = 100.0                                  # from the last answer to the file
FIRST_SECONDS = 20.0                                 # of them for the small checks that come before the check of the file, which has 60 (office_finish)
AGAIN_SECONDS = 30.0                                 # what an answer after a repair gets at least
LEFT_OUT = "how its pages look, and the figures of the reply against it"
CUT = "some of the last checks"
STOP_GRACE = 5.0                                     # what a small workbook's results still get after Stop: without them it opens empty in a preview

ENDING = threading.Event()                           # the process was told to end: no check starts any more
NOW: contextvars.ContextVar = contextvars.ContextVar("end_clock", default=None)
_INSIDE: contextvars.ContextVar = contextvars.ContextVar("end_clock_step", default=False)
_SIZES: dict = {}


class TimeIsUp(BaseException):
    """Ends the thread of a check that nobody waits for any more."""


def _sheet_bytes(path) -> int:
    """The size of a workbook's sheets, unpacked, from the list of its parts. 0 for anything else."""
    try:
        if Path(path).suffix.lower() not in (".xlsx", ".xlsm"):
            return 0
        st = os.stat(path)
        key = str(path), st.st_mtime_ns, st.st_size
        if key not in _SIZES:
            with zipfile.ZipFile(path) as z:
                n = sum(i.file_size for i in z.infolist() if i.filename.startswith("xl/worksheets/") and i.filename.endswith(".xml"))
            if len(_SIZES) > 200:
                _SIZES.clear()
            _SIZES[key] = n
        return _SIZES[key]
    except (OSError, zipfile.BadZipFile, ValueError):
        return 0                                     # said by whoever opens it


def large(path) -> bool:
    return _sheet_bytes(path) > LARGE_BYTES


def once_only(path) -> bool:
    """Too large for every check to open it again: the check at the end of the turn reads it, and no other."""
    return _sheet_bytes(path) > ONCE_BYTES


def others(files) -> list:
    """The files that the other checks may open as well."""
    return [f for f in files if not once_only(f)]


def apart(fn, seconds: float, stopped=lambda: False) -> tuple:
    """(True, fn()) when it is done within `seconds`, else (False, None). It runs in a thread of its own, so that the caller, who may be the main thread,
    sees Stop and a signal at once. What isn't done is ended as soon as it is back in Python; a call into C ends first, and nobody waits for that."""
    got: list = []
    failed: list = []

    def run() -> None:
        try:
            got.append(fn())
        except TimeIsUp:
            pass
        except BaseException as e:  # noqa: BLE001 - raised again below, where the caller waits
            failed.append(e)
    t = threading.Thread(target=contextvars.copy_context().run, args=(run,), daemon=True, name="end-check")
    until = time.monotonic() + seconds
    t.start()
    try:
        while t.is_alive() and (left := until - time.monotonic()) > 0 and not stopped() and not ENDING.is_set():
            t.join(min(left, 0.1))
    finally:
        if t.is_alive():
            ctypes.pythonapi.PyThreadState_SetAsyncExc(ctypes.c_ulong(t.ident), ctypes.py_object(TimeIsUp))
    if failed:
        raise failed[0]
    return (True, got[0]) if got else (False, None)


def _names(names: list) -> str:
    names = list(dict.fromkeys(names))
    first, more = names[:3], len(names) - 3
    return ", ".join(first) + f" and {more} more" if more > 0 else " and ".join(x for x in (", ".join(first[:-1]), first[-1]) if x) if first else ""


class Clock:
    """One turn's. begin() at each last answer; step() for each check until the file is there."""

    def __init__(self, stopped=lambda: False):
        self.stopped, self.on, self.limit, self.used, self.cut, self._files = stopped, False, False, 0.0, False, []      # _files: what the turn made
        self.first = self.until = 0.0
        self.found: dict = {}                            # what the workbook rules said of a file, by its bytes, for the next check of this turn that asks

    def begin(self, files) -> None:
        """The last answer is there, and these files with it: every document of the turn, as the last checks look at each of them."""
        from meshpool_harness import checks as CK
        big = [f for f in files if large(f)]
        now = time.monotonic()
        self.on, self.limit, self._files = bool(files), bool(big), big + [f for f in files if f not in big]
        self.first, self.until = now + FIRST_SECONDS, now + max(ALL_SECONDS - self.used, AGAIN_SECONDS)
        for f in big:
            if once_only(f):
                CK.not_checked("end_once", LEFT_OUT, "it is a large workbook", Path(f).name)

    def left(self) -> float:
        return max(self.until - time.monotonic(), 0.0) if self.limit else float("inf")

    def over(self) -> bool:
        """Nothing more is to be started."""
        return ENDING.is_set() or bool(self.stopped())

    def step(self, fn, default=None, first: bool = False, cut=None, grace: float = 0.0):
        """fn(), or `default` when the time is up before it is done. first: a check that comes before the check of the file. cut(): what is done then,
        where the step has its own words for it. grace: the seconds it still has after a Stop, unless the workbook is large."""
        if ENDING.is_set():
            return default
        if not self.on or _INSIDE.get():
            return fn()
        grace, pressed = 0.0 if self.limit else grace, []
        if self.stopped() and not grace:
            return default
        began = time.monotonic()
        seconds = (self.first if first else self.until) - began if self.limit else float("inf")

        def stopped() -> bool:
            if self.stopped() and not pressed:
                pressed.append(time.monotonic())
            return bool(pressed) and time.monotonic() - pressed[0] >= grace

        def run():
            from engines.sheets import qa
            _INSIDE.set(True)
            if self.limit:
                qa.UNTIL.set(began + seconds)
            return fn()
        done, out = apart(run, seconds, stopped) if seconds > 0 else (False, None)
        self.spent(time.monotonic() - began)
        if not done and not self.over() and cut is not None:
            cut()
        elif not done and not self.over() and not self.cut:
            self.cut = True
            from meshpool_harness import checks as CK
            CK.not_checked("end_time", CUT, "the time for them ran out", _names([Path(f).name for f in self._files if Path(f).is_file()]))
        return out if done else default

    def spent(self, seconds: float) -> None:
        self.used += seconds


def end_soon(code: int, seconds: float = 10.0) -> None:
    """The process was told to end. What still runs in it has this long."""
    ENDING.set()

    def last() -> None:
        time.sleep(seconds)
        os._exit(code)
    threading.Thread(target=last, daemon=True, name="end-of-process").start()
