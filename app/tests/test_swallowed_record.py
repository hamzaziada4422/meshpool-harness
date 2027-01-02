"""An error the app carried on after left no trace unless MH_DEBUG=1 was set before it happened, which nobody has. The last
50 kinds are kept in memory: where, which error, how often and when. Never what the error said: that holds names and keys."""
import errno
import inspect
import json
import os
import re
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


# ---- the same fault by other ways in: text where a name or a number is expected ----------------------------------------

def _shown():
    return json.dumps(SW.recent(), ensure_ascii=False) + DG.report().split("Last ")[0]


def test_an_error_number_that_is_a_text_or_a_persons_number():
    for no in ("Amal Hassan", 29801011234567, -5, True, 28.0, None):
        _raise(OSError(no, "x"), "rec.number")
    got = _mine("rec.number")                                              # (Python makes a PermissionError of True)
    assert [r["errno"] for r in got] == [None] * len(got) and sum(r["count"] for r in got) == 6
    assert "Amal Hassan" not in _shown() and "29801011234567" not in _shown()


@pytest.mark.parametrize("folder", ["/home/amal/engines/", "/home/amal/رواتب/meshpool_harness/", "C:\\Users\\amal\\engines\\", "engines/", ""])
def test_a_persons_script_in_a_folder_named_like_ours(folder):
    try:
        exec(compile("1/0", folder + "Salaries.py", "exec"), {})
    except ZeroDivisionError as e:
        SW.swallowed(e, "rec.lookalike")
    assert all(r["file"] == "" and r["line"] == 0 for r in _mine("rec.lookalike")) and _mine("rec.lookalike")
    assert "Salaries" not in _shown() and "رواتب" not in _shown()


@pytest.mark.parametrize("where", ["amal@example.org", "/home/amal/رواتب.xlsx", "C:\\Users\\amal\\Salaries.xlsx", "Amal Hassan could not",
                                   "رواتب", "read " + KEY, 5, b"amal", ("amal",)])
def test_a_place_that_is_not_a_name_is_left_out(where):
    _raise(TypeError("a"), where)
    r = SW.recent()[0]
    assert r["where"] == "" and r["error"] == "TypeError"
    assert "amal" not in str(r).lower()


def test_the_name_stays_and_what_was_put_behind_it_goes():
    _raise(ValueError("a"), "engines.research.dossier._chat_json[amal@example.org]")
    _raise(ValueError("a"), f"rec.with.{'k' * 30}", key="k" * 30)
    _raise(ValueError("a"), "rec.short.key", key="e")                       # a stub of a key hides nothing
    assert _mine("rec.short.key")
    _raise(type("رواتب", (Exception,), {})("a"), "rec.class")
    assert _mine("engines.research.dossier._chat_json") and "kkkk" not in _shown() and "amal@" not in _shown()
    assert _mine("rec.class")[0]["error"] == "" and "رواتب" not in _shown()


# ---- right inputs, and every place the app has -------------------------------------------------------------------------

def _sources():
    for top in ("meshpool_harness", "engines"):
        for f in sorted((APP / top).rglob("*.py")):
            yield f, f.read_text(encoding="utf-8")


def test_every_place_in_the_app_is_named_in_the_report():
    """The removers go over the report too: "refresh_token: OSError" would lose its error."""
    names = {n for _, t in _sources() for n in re.findall(r"\bswallowed\(\w+, *\"([^\"]+)\"[,)]", t)}
    assert len(names) > 500
    names, lost = sorted({n.split(" ")[0] for n in names} | {"core.chatgpt.refresh_token", "ui.account_api.api_key"}), []
    for i in range(0, len(names), SW.KINDS):
        for n in names[i:i + SW.KINDS]:
            _raise(OSError(errno.ENOSPC, "x"), n)
        text = DG.report()
        lost += [n for n in names[i:i + SW.KINDS] if f"\n{n}, OSError ENOSPC, 1 time, " not in text]
    assert not lost


def test_every_small_door_passes_the_error_on():
    n = 0
    for f, t in _sources():
        for name, door in re.findall(r"^(?=def (\w+)\(\w+[^,()]*, where[^,()]*\))(def .*?)(?=^\S|\Z)", t, re.S | re.M):
            if "core.swallowed" in door:
                ns = {}
                exec("from __future__ import annotations\n" + door, ns)
                n += 1
                _raise(ValueError("a"), f"rec.every.{n}", note=ns[name])
                assert SW.recent()[0]["where"].endswith(f"rec.every.{n}"), (f, door)      # (one puts its module before it)
    assert n > 90


def test_a_call_without_a_place_does_not_stop_the_work(tmp_path, monkeypatch):
    """The slide library calls it like that: a labels file that can't be read ended in a TypeError."""
    from engines.forge.assets import registry as RG
    monkeypatch.setattr(RG, "_LABELS", dict(RG._LABELS, key=None))
    monkeypatch.setattr(RG, "label_paths", lambda: [tmp_path])              # there, and no file
    assert RG.labels() == {}
    r = SW.recent()[0]
    assert r["file"] == "engines/forge/assets/registry.py" and r["line"] and r["where"] == "" and r["errno"] == errno.EISDIR


def test_with_the_debug_setting_it_is_written_and_kept(monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    _raise(ValueError("bad chart"), "rec.debug")
    assert capsys.readouterr().err == "[swallowed] rec.debug: ValueError: bad chart\n"
    assert _mine("rec.debug")[0]["count"] == 1


# ---- cost, locks, other processes --------------------------------------------------------------------------------------

def test_a_hundred_thousand_calls_from_several_threads():
    err = []
    for i in range(80):
        try:
            raise ValueError(str(i))
        except ValueError as e:
            err.append(e)
    spent = []

    def go(k):
        t0 = time.thread_time()
        for i in range(12_500):
            SW.swallowed(err[(i + k) % 80], f"rec.load.{(i + k) % 80}")
        spent.append(time.thread_time() - t0)
    ts = [threading.Thread(target=go, args=(k,)) for k in range(8)]
    [t.start() for t in ts]
    [t.join(60) for t in ts]
    assert len(spent) == 8 and len(SW.recent()) == 50
    each = sum(spent) / 100_000 * 1e6
    print(f"{each:.1f} microseconds a call")
    assert each < 100                                                       # about 3 when the computer is free


def test_an_object_that_is_cleaned_up_while_the_record_is_open():
    """A finaliser runs in whatever thread happens to be there, also in the middle of a call here."""
    done = []

    def go():
        with SW._LOCK:
            _raise(ValueError("a"), "rec.again")
            done.append(1)
    t = threading.Thread(target=go, daemon=True)
    t.start()
    t.join(10)
    assert done


JOB = """
import sys
sys.path.insert(0, %r)
from meshpool_harness.agent.office_jobs import guard_from_env
from meshpool_harness.core.swallowed import swallowed
guard_from_env()
for i in range(5000):
    try:
        raise OSError(28, "cannot save /home/amal/رواتب.xlsx for amal@example.org with %s")
    except OSError as e:
        swallowed(e, "rec.job")
for i in range(1000):
    swallowed(ValueError(str(i)), "rec.job.many_%%d" %% i)
print("built")
"""


@pytest.mark.parametrize("job", [True, False])
def test_a_build_leaves_its_own_with_its_trace(tmp_path, job):
    env = {k: v for k, v in os.environ.items() if not k.startswith("MH_JOB")}
    if job:
        env["MH_JOB_OUT"] = str(tmp_path)
    out = subprocess.run([sys.executable, "-c", JOB % (str(APP), KEY)], capture_output=True, text=True, timeout=60, env=env, cwd=tmp_path)
    assert out.stdout.strip() == "built", out.stderr[-500:]
    f = tmp_path / "trace.jsonl"
    if not job:
        assert not f.exists()
        return
    text = f.read_text(encoding="utf-8")
    rows = [r for r in map(json.loads, text.splitlines()) if r["kind"] == "swallowed"]
    mine = [r for r in rows if r["where"] == "rec.job"]
    assert [r["count"] for r in mine] == [1, 10, 100, 1000]                 # not 5000 lines
    assert mine[0]["error"] == "OSError" and mine[0]["errno"] == 28 and mine[0]["first"] <= mine[-1]["last"]
    assert len(rows) == 200
    assert not re.search(r"amal|رواتب|cannot save|mk-", text)
