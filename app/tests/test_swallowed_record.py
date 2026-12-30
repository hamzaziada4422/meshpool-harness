"""An error the app carried on after left no trace unless MH_DEBUG=1 was set before it happened, which nobody has. The last
50 kinds are kept in memory: where, which error, how often and when. Never what the error said: that holds names and keys."""
import errno
import inspect
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from meshpool_harness import diagnostics as DG
from meshpool_harness.agent import office_jobs as OJ
from meshpool_harness.core import swallowed as SW
from meshpool_harness.core import tools as T

APP = Path(__file__).resolve().parents[1]
KEY = "mk-abcdefghijklmnopqrstuvwxyz0123456789"
SECRET = f"cannot open /home/amal/Salaries 2026.xlsx for amal@example.com with {KEY}"


@pytest.fixture(autouse=True)
def _off(monkeypatch):
    monkeypatch.delenv("MH_DEBUG", raising=False)
    getattr(SW, "_forget", lambda: None)()                                 # (a clean start, where there is a way to)


def _mine(where):
    return [r for r in SW.recent() if r["where"] == where]


def _raise(e, where, note=SW.swallowed, **kw):
    try:
        raise e
    except BaseException as x:  # noqa: BLE001
        note(x, where, **kw)


def test_it_is_kept_without_the_debug_setting(capsys):
    t0 = time.time()
    for _ in range(3):
        _raise(FileNotFoundError(errno.ENOENT, SECRET), "rec.three")
    r, = _mine("rec.three")
    assert r["count"] == 3 and r["errno"] == errno.ENOENT and "FileNotFoundError" in str(r)
    assert t0 - 1 <= r["first"] <= r["last"] <= time.time() + 1
    assert capsys.readouterr().err == ""                                   # and nothing is written


def test_never_what_the_error_said():
    class Amal(Exception):
        pass
    _raise(OSError(errno.EACCES, SECRET, "/home/amal/Salaries 2026.xlsx"), "rec.secret", key=KEY)
    _raise(Amal(SECRET, {"iban": "EG800002000156789012345180002"}), "rec.secret")
    text = json.dumps(SW.recent()) + DG.report().split("Last ")[0]
    for x in (KEY, "Salaries", "amal@", "/home/", "EG8000", "cannot open"):
        assert x not in text, x


def test_the_line_is_one_of_ours_or_none():
    try:
        T.Workspace(str(APP), str(APP / ".run")).read_file(object())
    except BaseException as e:  # noqa: BLE001
        SW.swallowed(e, "rec.line")
    r, = _mine("rec.line")
    assert "meshpool_harness" in str(r) and str(APP) not in str(r)          # a place in the package, not on the disk
    _raise(ValueError("x"), "rec.outside")
    assert "test_swallowed_record" not in str(_mine("rec.outside"))


def test_the_last_fifty_kinds_and_no_more():
    for i in range(120):
        _raise(ValueError(str(i)), f"rec.many.{i}")
    _raise(ValueError("again"), "rec.many.119")
    got = SW.recent()
    assert len(got) == 50 and {r["where"] for r in got} >= {f"rec.many.{i}" for i in range(80, 120)}
    assert not _mine("rec.many.0") and _mine("rec.many.119")[0]["count"] == 2


def test_two_errors_at_one_place_are_two_kinds():
    _raise(ValueError("a"), "rec.kinds")
    _raise(KeyError("a"), "rec.kinds")
    _raise(OSError(errno.ENOSPC, "x"), "rec.kinds")
    _raise(OSError(errno.EACCES, "x"), "rec.kinds")
    assert len(_mine("rec.kinds")) == 4


def test_nothing_makes_it_raise():
    class Bad(Exception):
        errno = property(lambda self: 1 / 0)

        def __str__(self):
            raise RuntimeError("no text")
    for x in (Bad(), None, "text", KeyboardInterrupt()):
        SW.swallowed(x, "rec.bad")
    SW.swallowed(ValueError("a"), None)
    SW.swallowed(ValueError("a"), "x" * 100_000)
    assert len(json.dumps(SW.recent())) < 60_000
    SW.recent().clear()                                                     # a caller's copy, not the record itself
    assert SW.recent()


def test_many_threads_lose_no_count_and_wait_for_nobody():
    def go():
        for _ in range(500):
            _raise(ValueError("a"), "rec.threads")
    ts = [threading.Thread(target=go) for _ in range(8)]
    t0 = time.time()
    [t.start() for t in ts]
    [t.join(20) for t in ts]
    assert _mine("rec.threads")[0]["count"] == 4000 and time.time() - t0 < 10


def test_the_modules_with_a_door_of_their_own_are_kept_too():
    """soffice_cli, ocr and office_jobs run on their own too, so each has a small swallowed() that passes it on."""
    from meshpool_harness import ocr as OCR
    from meshpool_harness import soffice_cli as SC
    for i, m in enumerate((SC, OCR, OJ)):
        _raise(ValueError("a"), f"rec.door.{i}", note=m.swallowed)
        assert _mine(f"rec.door.{i}")[0]["count"] == 1


def test_the_report_a_person_copies_has_them():
    _raise(OSError(errno.ENOSPC, SECRET), "agent.office_jobs.write_record")
    _raise(OSError(errno.ENOSPC, SECRET), "agent.office_jobs.write_record")
    text = DG.report()
    line = next(x for x in text.splitlines() if "agent.office_jobs.write_record" in x)
    assert "OSError" in line and "2" in line


def test_a_report_with_nothing_to_tell_says_so_or_nothing():
    out = subprocess.run([sys.executable, "-c", "from meshpool_harness import diagnostics as D; from meshpool_harness.core import "
                          "swallowed as S; print(len(S.recent())); print(D.report())"], capture_output=True, text=True, timeout=60,
                         cwd=APP, env=dict(os.environ, PYTHONPATH=str(APP), MH_DEBUG="0"))
    assert out.returncode == 0, out.stderr[-500:]
    assert "Traceback" not in out.stdout


def test_it_keeps_no_error_alive():
    """The error holds its frames, and they hold a deck of 200 MB."""
    assert "traceback" not in inspect.signature(SW.swallowed).parameters
    import gc
    import weakref

    class Big(Exception):
        pass
    e = Big("x")
    ref = weakref.ref(e)
    _raise(e, "rec.alive")
    del e
    gc.collect()
    assert ref() is None and _mine("rec.alive")
