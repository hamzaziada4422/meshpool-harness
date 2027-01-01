"""Stop ends what a step waits for inside the app too: a LibreOffice run and a hook had no word of it, ran to their time
limit, and LibreOffice was then started a second time. Real programs; only those these tests started are looked at (each
carries MH_TEST_MARK)."""
import contextlib
import os
import shutil
import sys
import threading
import time
import uuid
from pathlib import Path

import psutil
import pytest

from meshpool_harness import lo_run, lo_shared, proctree
from meshpool_harness.agent import extras as EX
from meshpool_harness.core import tools as T
from test_stop_hangs_up import serve  # noqa: F401
from test_stop_now import READY, _call, _last_user, _said, chat, posix  # noqa: F401
from test_ws09_turns import A, idle, wait_for  # noqa: F401

pytestmark = posix


@pytest.fixture(autouse=True)
def mark(monkeypatch):
    """Every program started from here on carries this mark, whoever its parent is."""
    m = uuid.uuid4().hex
    monkeypatch.setenv("MH_TEST_MARK", m)
    yield m
    for p in _left(m):
        with contextlib.suppress(psutil.Error):                    # it ended just now
            p.kill()


def _left(m):
    """The programs that are left. The app's own guard of its LibreOffice runs (lo_run._start_guard) is one for the whole
    app and stays until the app closes: it belongs to no turn."""
    out = []
    for p in psutil.process_iter():
        try:
            if p.pid != os.getpid() and p.environ().get("MH_TEST_MARK") == m and p.status() != "zombie" \
                    and not p.cmdline()[-1].startswith("launcher="):
                out.append(p)
        except (psutil.Error, IndexError):
            continue
    return out


def _lines(m):
    """Their command lines."""
    out = []
    for p in _left(m):
        try:
            out.append(p.cmdline())
        except psutil.Error:                                       # it ended just now
            continue
    return out


def _nothing_left(m, secs=3.0):
    end = time.time() + secs
    while _left(m) and time.time() < end:
        time.sleep(0.1)
    return _lines(m)


def _answers(s):
    """The next message is answered, once, and nothing else is said."""
    wait_for(lambda: s.state == "idle", 20, "the chat to be ready")
    n, asked = len(s.events), len([1 for i in range(len(s.srv.asked)) if "Capital?" in _last_user(s.srv, i)])
    s.send("Capital?")
    wait_for(lambda: len(s.events) > n and s.state == "idle", 20, "the next turn")
    new = s.events[n:]
    assert [e["text"] for e in new if e["type"] == "user"] == ["Capital?"], new
    assert [e["text"] for e in new if e["type"] == "assistant"] == ["Paris."], new
    assert len([e for e in new if e["type"] == "turn_end"]) == 1
    assert len([1 for i in range(len(s.srv.asked)) if "Capital?" in _last_user(s.srv, i)]) == asked + 1


def test_a_hook_that_hangs(chat, mark, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(EX, "hooks", lambda root: {**{k: [] for k in ("SessionStart", "UserPromptSubmit", "PostToolUse", "Stop",
                        "SubagentStop", "PreCompact", "SessionEnd", "Notification")}, "PreToolUse": [{"command": "sleep 305"}]})
    s = chat(("bash", {"command": "echo hi"}))
    s.send("Run it")
    wait_for(lambda: _left(mark), 20, "the hook")
    s.stop()                                                       # an ordinary Stop is enough
    idle(s, READY)
    assert _nothing_left(mark) == []
    monkeypatch.setattr(EX, "hooks", lambda root: {k: [] for k in ("SessionStart", "UserPromptSubmit", "PreToolUse",
                        "PostToolUse", "Stop", "SubagentStop", "PreCompact", "SessionEnd", "Notification")})
    _answers(s)


@pytest.fixture
def office(tmp_path, monkeypatch):
    """A LibreOffice that never finishes, with a child of its own as the real one has."""
    f = tmp_path / "soffice"
    f.write_text("#!/bin/sh\nsleep 306 &\nsleep 307\n")
    f.chmod(0o755)
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    return str(f)


def test_a_libreoffice_run_of_a_step_ends(chat, monkeypatch, office, mark):  # noqa: F811
    ran = []

    def convert(self, *a, **k):
        ran.append(1)
        try:
            return lo_run.run_soffice([office, "--headless", "--convert-to", "pdf", "x.xlsx"], 120).stdout
        except Exception as e:
            ran.append(e)
            raise
    monkeypatch.setattr(T.Workspace, "read_file", convert)
    monkeypatch.setattr(lo_run, "is_warm", lambda exe: False)                      # a cold one is tried a second time
    s = chat(("read_file", {"path": "x.xlsx"}))
    s.send("Show it")
    wait_for(lambda: len(_left(mark)) >= 2, 20, "LibreOffice")
    s.stop()
    idle(s, READY)
    assert _nothing_left(mark) == []
    wait_for(lambda: len(ran) == 2, 5, "the step to hear of it")
    assert isinstance(ran[1], proctree.Stopped)
    _answers(s)


def test_nothing_starts_for_a_turn_that_was_stopped(office, mark):
    was = proctree.STOP.set(lambda: True)
    try:
        with pytest.raises(proctree.Stopped):
            lo_run.run_soffice([office, "x"], 60)
        assert _left(mark) == []
    finally:
        proctree.STOP.reset(was)


@pytest.mark.skipif(not (shutil.which("soffice") and sys.platform.startswith("linux")), reason="needs LibreOffice on Linux")
def test_the_shared_libreoffice_is_freed_by_stop_and_then_works_again(tmp_path, monkeypatch, mark):
    """The one every chat uses: the file of the stopped turn is given up, and the next file is converted."""
    monkeypatch.setenv("MH_LO_SHARED", "1")
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    exe, stop, got = shutil.which("soffice"), threading.Event(), []
    big, small = tmp_path / "big.csv", tmp_path / "small.csv"
    small.write_text("a,b\n1,2\n")
    with open(big, "w") as f:
        for i in range(400_000):
            f.write(f"{i},{i * 3},row {i},{i % 7}\n")

    def run():
        proctree.STOP.set(stop.is_set)
        t0 = time.time()
        try:
            got.append(lo_shared.run(exe, ["--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(big)],
                                     str(tmp_path), 300))
        except Exception as e:  # noqa: BLE001
            got.append(e)
        got.append(time.time() - t0)
    th = threading.Thread(target=run, daemon=True)
    th.start()
    try:
        root = Path(os.environ["MH_LO_SHARED_DIR"])              # (one that is still starting has no file yet, and goes on for the next)
        wait_for(lambda: any(lo_shared._ready(p.parent) for p in root.glob("*/state.json")), 60, "LibreOffice")
        time.sleep(1.0)
        assert th.is_alive(), f"it was done before it could be stopped: {got}"
        stop.set()
        t0 = time.time()
        th.join(10)
        assert not th.is_alive() and time.time() - t0 < 5
        assert not got[0] and not (tmp_path / "big.pdf").exists()
        d, = Path(os.environ["MH_LO_SHARED_DIR"]).iterdir()
        assert lo_shared._connect(d) is None, "the next file would go to the one that was just ended"
        assert lo_shared.run(exe, ["--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(small)], str(tmp_path), 60)
        assert (tmp_path / "small.pdf").stat().st_size > 500
    finally:
        stop.set()
        lo_shared.stop()


@pytest.mark.skipif(not (shutil.which("soffice") and sys.platform.startswith("linux")), reason="needs LibreOffice on Linux")
@pytest.mark.parametrize("shared", ["1", "0"], ids=["kept warm", "one run"])
@pytest.mark.parametrize("now", [False, True], ids=["Stop", "Stop now"])
def test_a_file_that_was_being_saved_is_not_open_for_ever(chat, monkeypatch, A, mark, shared, now):  # noqa: F811
    """Stop while LibreOffice saved Sales.xlsx left its lock and half a file. The next change was refused, because Sales.xlsx was
    "open in LibreOffice", and went into "Sales (edited).xlsx"."""
    import openpyxl
    from meshpool_harness import config as C
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MH_LO_SHARED", shared)
    monkeypatch.setenv("MH_LO_NEED_MB", "0")
    monkeypatch.delenv("MH_LO_SHARED_DIR", raising=False)
    monkeypatch.setattr(C, "bundled_python", lambda *a, **k: sys.executable)
    monkeypatch.setenv("PATH", C.office_launcher_dir() + os.pathsep + os.environ["PATH"])
    monkeypatch.setenv("MESHPOOL_PROJECT", str(A.PROJ))
    (A.PROJ / "Sales.csv").write_text("".join(f"{i},item {i % 90},{i * 7 % 1000}\n" for i in range(60_000)))
    b = openpyxl.Workbook()
    b.active["A1"] = "old"
    b.save(A.PROJ / "Sales.xlsx")
    lock, theirs = A.PROJ / ".~lock.Sales.xlsx#", A.PROJ / ".~lock.Plan.xlsx#"
    theirs.write_text(",lina,laptop,01.01.2027 09:00,file:///home/lina/.config/libreoffice/4;")
    s = chat(("bash", {"command": "soffice --headless --convert-to xlsx Sales.csv"}))
    s.send("Turn Sales.csv into a workbook")
    wait_for(lock.exists, 60, "LibreOffice to save")
    time.sleep(0.1)
    s.stop(now=now)
    idle(s, 20)
    wait_for(lambda: not lock.exists() and not list(A.PROJ.glob("lu*.tmp")), 5, "the lock and the half file to go")
    assert theirs.exists()
    out = O.TOOLS["edit_office_file"][0](path="Sales.xlsx", operations=[{"op": "set_cell", "cell": "A1", "value": "new"}])
    assert openpyxl.load_workbook(A.PROJ / "Sales.xlsx").active["A1"].value == "new", out
    assert not list(A.PROJ.glob("*edited*"))


def test_the_lock_and_the_half_file_of_another_program_stay(tmp_path, mark):
    """Two LibreOffices in one folder: only what the one that was ended has left goes."""
    import subprocess
    prof, t0 = (tmp_path / "meshpool-soffice-a b").as_uri(), time.time()
    f = tmp_path / "Sales.xlsx"
    note, lock = {"t0": t0 - 1, "profile": prof, "files": [str(f)]}, tmp_path / ".~lock.Sales.xlsx#"
    office = tmp_path / "bin" / "soffice.bin"
    office.parent.mkdir()
    shutil.copy(shutil.which("sleep"), office)
    for whose in ("file:///home/lina/.config/libreoffice/4", (tmp_path / "meshpool-soffice-b").as_uri(), ""):
        lock.write_text(f"Lina, Finance,lina,laptop,01.01.2027 09:00,{whose};")
        assert lo_run.clear_after(note) and lock.exists(), whose
    lock.write_text(f",lina,laptop,01.01.2027 09:00,{prof};")
    with open(tmp_path / "lu11aa.tmp", "wb") as held:                # a person's LibreOffice, which saves at this moment
        p = subprocess.Popen([str(office), "30"], stdout=held)
    try:
        (tmp_path / "lu22bb.tmp").write_bytes(b"half")
        (tmp_path / "lu33cc.tmp").write_bytes(b"from last week")
        os.utime(tmp_path / "lu33cc.tmp", (t0 - 9e5, t0 - 9e5))
        wait_for(lambda: psutil.Process(p.pid).name() == "soffice.bin", 5, "the program")
        assert lo_run.clear_after(note)
        assert sorted(x.name for x in tmp_path.glob("lu*")) == ["lu11aa.tmp", "lu33cc.tmp"] and not lock.exists()
    finally:
        p.kill()
        p.wait()


def test_a_conversion_that_goes_on_keeps_its_lock(tmp_path, mark):
    """One that an earlier command left in the background, or that another message started."""
    import json
    import subprocess
    prof = (tmp_path / "meshpool-soffice-x").as_uri()
    lock, note = tmp_path / ".~lock.Sales.xlsx#", tmp_path / "meshpool-run-1.json"
    lock.write_text(f",lina,laptop,01.01.2027 09:00,{prof};")
    note.write_text(json.dumps({"t0": 1000.0, "profile": prof, "files": [str(tmp_path / "Sales.xlsx")]}))
    office = tmp_path / "soffice.bin"
    shutil.copy(sys.executable, office)
    p = subprocess.Popen([str(office), "-c", "input()", f"-env:UserInstallation={prof}"], stdin=subprocess.PIPE, env={**os.environ, "PYTHONHOME": sys.base_prefix})
    try:
        wait_for(lambda: psutil.Process(p.pid).name() == "soffice.bin" and len(psutil.Process(p.pid).cmdline()) == 4, 5, "the program")
        lo_shared.end_for(str(tmp_path), 999.0, 1001.0)
        assert lock.exists() and note.exists()
    finally:
        p.kill()
        p.wait()
    lo_shared.end_for(str(tmp_path), 1001.0)
    assert lock.exists() and note.exists()
    lo_shared.end_for(str(tmp_path), 999.0, 1001.0)
    assert not lock.exists() and not note.exists()
