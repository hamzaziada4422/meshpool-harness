"""What the second look at the Mac and cloud changes found: Undo around files it could not see, a folder renamed only in
case, look-alike names, waits for a cloud file in the middle of an edit, and time limits. Simulated: no Mac, no cloud."""
import errno
import json
import os
import threading
import time
import types
import unicodedata
from pathlib import Path

import pytest

from meshpool_harness import awake, cloudfile, fsnames
from meshpool_harness import checkpoints as CP
from meshpool_harness.agent import codemode, core
from meshpool_harness.core import permrules as PR
from meshpool_harness.core.tools import Workspace

NFD, NFC = (unicodedata.normalize(f, "\u00e9.txt") for f in ("NFD", "NFC"))
OLD = time.time() - 3 * 86400


def put(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    os.utime(p, (OLD, OLD))
    os.utime(p.parent, (OLD, OLD))
    return p


@pytest.fixture
def shut(monkeypatch):
    """Files and folders in this set (by inode: a rename does not open them) cannot be read, as before macOS is asked."""
    inodes = set()
    scandir, read = os.scandir, Path.read_bytes

    def no(p):
        try:
            return os.lstat(p).st_ino in inodes
        except OSError:
            return False

    def sc(p="."):
        if no(p):
            raise PermissionError(errno.EPERM, "Operation not permitted", str(p))
        return scandir(p)

    def rb(self):
        if no(self):
            raise PermissionError(errno.EPERM, "Operation not permitted", str(self))
        return read(self)
    monkeypatch.setattr(os, "scandir", sc)
    monkeypatch.setattr(Path, "read_bytes", rb)
    return inodes


def turn(root, tmp, mode, act):
    c = CP.Checkpoints(str(root), tmp / f"cp-{mode}", mode=mode, shared=tmp / f"sh-{mode}")
    c.begin_turn("t")
    if mode == "journal":
        with c.tool("bash", {"command": "x"}):
            act()
    else:
        act()
    c.end_turn()
    return c


both = pytest.mark.parametrize("mode", ["scan", "journal"])


# ---------------------------------------------------------------- 1, 2: Undo and what it could not see
@both
def test_undo_keeps_a_cloud_file_that_was_read_and_renamed(tmp_path, monkeypatch, mode):
    r = tmp_path / "p"
    f = put(r / "Plan.txt", "the plan")
    away = {f.stat().st_ino}
    monkeypatch.setattr(fsnames, "online_only", lambda st: st.st_ino in away)

    def act():
        away.clear()                                          # read: it is on this computer now
        os.rename(f, r / "2026 Plan.txt")
    res = turn(r, tmp_path, mode, act).revert_to_before(1)
    assert (r / "2026 Plan.txt").read_text() == "the plan" and not res["deleted"]
    notes = " ".join(res["notes"])
    assert "2026 Plan.txt: it may be one of your own files" in notes and "\n" not in notes and "Plan.txt" in res["kept"]


@both
@pytest.mark.parametrize("case", ["renamed", "renamed_then_open", "moved_out", "unreadable_moved", "moved_and_edited"])
def test_undo_keeps_what_left_a_folder_it_could_not_see(tmp_path, shut, mode, case):
    r = tmp_path / "p"
    f = put(r / "c" / "f.txt", "mine")
    put(r / "b.txt", "1")
    shut.add((f if case == "unreadable_moved" else r / "c").stat().st_ino)

    def act():
        (r / "b.txt").write_text("agent")
        if case == "renamed_then_open":
            os.rename(r / "c", r / "d")
        shut.clear()
        if case == "renamed":
            os.rename(r / "c", r / "d")
        elif case in ("moved_out", "unreadable_moved", "moved_and_edited"):
            os.rename(f, r / "g.txt")
        if case == "moved_and_edited":
            (r / "g.txt").write_text("mine, and a line")
    res = turn(r, tmp_path, mode, act).revert_to_before(1)
    end = r / ("d/f.txt" if case.startswith("renamed") else "g.txt")
    assert end.read_text().startswith("mine") and res["restored"] == ["b.txt"] and not res["deleted"]
    assert any("may be one of your own" in n for n in res["notes"])


@both
def test_undo_still_removes_a_new_file_when_nothing_unseen_moved(tmp_path, shut, mode):
    """A closed folder, or one file in the cloud, does not switch Undo off for the rest of the project."""
    r = tmp_path / "p"
    put(r / "c" / "f.txt", "mine")
    shut.add((r / "c").stat().st_ino)
    res = turn(r, tmp_path, mode, lambda: (r / "out.txt").write_text("agent")).revert_to_before(1)
    assert res["deleted"] == ["out.txt"] and not (r / "out.txt").exists()


def test_a_file_the_turns_own_tool_made_is_removed_whatever_moved(tmp_path, shut):
    r = tmp_path / "p"
    f = put(r / "c" / "f.txt", "mine")
    shut.add((r / "c").stat().st_ino)
    c = CP.Checkpoints(str(r), tmp_path / "cp", mode="journal", shared=tmp_path / "sh")
    c.begin_turn("t")
    with c.tool("write_file", {"path": "made.txt"}):
        (r / "made.txt").write_text("agent")
    with c.tool("bash", {"command": "x"}):
        shut.clear()
        os.rename(f, r / "g.txt")
        (r / "made.txt").write_text("agent 2")
    c.end_turn()
    assert c.revert_to_before(1)["deleted"] == ["made.txt"] and (r / "g.txt").read_text() == "mine"


@both
def test_an_edit_is_said_when_the_file_can_no_longer_be_read(tmp_path, shut, mode):
    r = tmp_path / "p"
    f = put(r / "f.txt", "mine")

    def act():
        f.write_text("agent")
        shut.add(f.stat().st_ino)
    c = turn(r, tmp_path, mode, act)
    assert "f.txt" in c.revert_to_before(1)["kept"]


def test_a_folder_that_vanishes_during_the_scan_is_not_a_closed_one(tmp_path, monkeypatch):
    r = tmp_path / "p"
    put(r / "b.txt", "1")
    (r / "tmpx").mkdir()
    real = os.scandir

    def gone(p="."):
        if str(p).endswith("tmpx"):
            raise FileNotFoundError(errno.ENOENT, "No such file or directory", str(p))
        return real(p)
    monkeypatch.setattr(os, "scandir", gone)
    assert not any(v == CP.UNSEEN for v in CP.Checkpoints(str(r), tmp_path / "s", shared=tmp_path / "h")._scan().values())


@both
def test_a_leftover_placeholder_does_not_hide_the_real_file(tmp_path, mode):
    r = tmp_path / "p"
    f = put(r / "foo.txt", "mine")
    put(r / ".foo.txt.icloud", "ph")
    assert turn(r, tmp_path, mode, lambda: f.write_text("agent")).revert_to_before(1)["restored"] == ["foo.txt"]
    assert f.read_text() == "mine"


# ---------------------------------------------------------------- 3: only the case of a folder
class CaselessDisk:
    """A disk that ignores case, for the calls Undo makes: a path is looked up in any case (simulated)."""

    def __init__(self, base):
        self.base, self.real = str(base), {}

    def at(self, p):
        p = os.fspath(p)
        if not isinstance(p, str) or not p.startswith(self.base + os.sep):
            return p
        cur = self.base
        for part in p[len(self.base) + 1:].split(os.sep):
            try:
                names = self.real["listdir"](cur)
            except OSError:
                names = []
            cur = os.path.join(cur, part if part in names else next((n for n in names if n.lower() == part.lower()), part))
        return cur

    def put_in(self, mp):
        import builtins
        import io
        self.real = {"listdir": os.listdir}
        for n in ("stat", "lstat", "open", "listdir", "scandir", "unlink", "rmdir", "mkdir", "chmod", "access"):
            f = getattr(os, n)
            mp.setattr(os, n, lambda p=".", *a, _f=f, **k: _f(self.at(p), *a, **k))
        for n in ("rename", "replace"):
            f = getattr(os, n)

            def move(a, b, _f=f, **k):
                x, y = self.at(a), self.at(b)
                return _f(x, os.path.join(os.path.dirname(y), os.path.basename(b)) if x == y else y, **k)
            mp.setattr(os, n, move)
        for m in (builtins, io):
            f = m.open
            mp.setattr(m, "open", lambda p, *a, _f=f, **k: _f(self.at(p) if isinstance(p, (str, os.PathLike)) else p, *a, **k))


@both
def test_simulated_undo_of_a_folder_renamed_only_in_case(tmp_path, monkeypatch, mode):
    """`mv Docs docs` on a Mac: Undo removed docs/a.txt and put nothing back, since Docs/a.txt "was there"."""
    r = tmp_path / "Disk" / "p"
    put(r / "Docs" / "a.txt", "1")
    put(r / "Docs" / "in" / "b.txt", "2")
    CaselessDisk(tmp_path / "Disk").put_in(monkeypatch)
    monkeypatch.setattr(fsnames, "CASELESS", True)
    monkeypatch.setattr(CP.Checkpoints, "_case_insensitive", lambda self: True)
    turn(r, tmp_path, mode, lambda: os.rename(r / "Docs", r / "docs")).revert_to_before(1)
    assert os.listdir(r) == ["Docs"] and (r / "Docs/a.txt").read_text() == "1" and (r / "Docs/in/b.txt").read_text() == "2"


# ---------------------------------------------------------------- 5: time limits
def test_a_program_is_stopped_at_its_limit_though_it_waits_in_a_tool_call(tmp_path):
    from test_codemode import FakeAgent
    a = FakeAgent(tmp_path)
    real, calls = a._run_tool, []
    a._run_tool = lambda c: (calls.append(1), time.sleep(6.5), real(c))[2]
    srv, tools = next(iter(codemode.catalog(a.mcp).items()))
    t0 = time.monotonic()
    out, ok = codemode.run(a, f"for i in range(6):\n    try: {srv}.{next(iter(tools))}()\n    except ToolError: pass\n",
                           timeout=6)
    assert not ok and "timeout" in out and len(calls) == 1 and time.monotonic() - t0 < 10


def test_a_limit_looked_at_rarely_is_kept_and_sleep_does_not_count(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(awake, "clock", lambda: now[0])
    d = awake.Deadline(60)
    now[0] += 61                                              # one long step, no look in between, nobody slept
    assert d.over()
    monkeypatch.undo()
    real = time.time
    d = awake.Deadline(60)
    monkeypatch.setattr(time, "time", lambda: real() + 7200)  # two hours of sleep move the wall clock only
    assert not d.over() and 59 < d.left() <= 60


# ---------------------------------------------------------------- 7: an edit of a cloud file, as the app runs it
@pytest.mark.parametrize("ends", ["limit", "stop"])
@pytest.mark.parametrize("mode", ["auto", "ask"])
@pytest.mark.parametrize("tool", ["edit", "write_file", "edits", "notebook_edit", "apply_patch"])
def test_stop_and_the_limit_hold_for_an_edit_of_a_cloud_file(tmp_path, monkeypatch, tool, mode, ends):
    r = tmp_path / "p"
    f = put(r / "slow.txt", "x\n")
    away, go = {f.stat().st_ino}, threading.Event()
    monkeypatch.setattr(fsnames, "online_only", lambda st: st.st_ino in away)
    monkeypatch.setattr(cloudfile, "_read", lambda p, job: (go.wait(30), job["done"].set()))
    read = []

    def slow(name):
        real = getattr(Path, name)

        def f2(self, *a, **k):
            if self.name == "slow.txt" and not go.is_set():
                read.append(name)
                go.wait(3)                                    # a read of it waits for the download
            return real(self, *a, **k)
        monkeypatch.setattr(Path, name, f2)
    slow("read_bytes")
    slow("read_text")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    a = core.Agent(str(r), mode=mode, approve=lambda *x, **k: ("yes", ""))
    a.checkpoint = CP.Checkpoints(str(r), tmp_path / "cp", mode="journal", shared=tmp_path / "sh")
    a.checkpoint.begin_turn("t")
    monkeypatch.setattr(cloudfile, "WAIT_S", 0.5 if ends == "limit" else 60)
    a._stop = False
    if ends == "stop":
        threading.Timer(0.5, lambda: setattr(a, "_stop", True)).start()
    args = {"edit": {"path": "slow.txt", "old": "x", "new": "y"}, "write_file": {"path": "slow.txt", "content": "y"},
            "edits": {"path": "slow.txt", "edits": [{"old": "x", "new": "y"}]},
            "apply_patch": {"input": "*** Begin Patch\n*** Update File: slow.txt\n@@\n-x\n+y\n*** End Patch"},
            "notebook_edit": {"path": "slow.txt", "cell": 1, "source": "y"}}[tool]
    t0 = time.monotonic()
    try:
        if tool == "apply_patch":                             # offered in the Codex style only: the same two steps
            a.checkpoint.should_stop = a.ws.should_stop
            with a.checkpoint.tool(tool, args), pytest.raises(Exception, match="cloud folder"):
                a.ws.apply_patch(**args)
            return
        out = a._run_tool({"id": "1", "type": "function", "function": {"name": tool.replace("edits", "edit"),
                                                                        "arguments": json.dumps(args)}})
    except core.Interrupted:
        out = "cloud folder"
    finally:
        took = time.monotonic() - t0
        go.set()
        assert not read and took < 3
    assert "cloud folder" in str(out)
    assert f.read_text() == "x\n"


# ---------------------------------------------------------------- 8: look-alike names
def test_a_made_file_that_is_gone_does_not_stand_for_its_look_alike(tmp_path, monkeypatch):
    r = tmp_path / "p"
    put(r / NFD, "the person's")
    if NFD not in os.listdir(r):
        pytest.skip("this disk changes names itself")
    monkeypatch.setenv("HOME", str(tmp_path / "h"))
    monkeypatch.setattr(PR, "_temp_roots", lambda: [])
    for name in (NFD, NFC):
        assert not PR.sandbox_auto_ok(f"rm '{name}'", r, made=[r / NFC], touched=[r / NFC])
        assert not PR.scratch_delete_ok(f"rm '{name}'", r, made=[r / NFC])
    assert PR.scratch_delete_ok(f"rm '{NFD}'", r, made=[r / NFD])


def test_writing_a_file_again_after_it_was_removed_leaves_the_look_alike_alone(tmp_path):
    r = tmp_path / "p"
    put(r / NFD, "the person's")
    put(r / NFC, "chat's")
    if len(os.listdir(r)) < 2:
        pytest.skip("this disk holds one of them")
    w = Workspace(str(r), str(tmp_path / "run"))
    c = CP.Checkpoints(str(r), tmp_path / "cp", mode="journal", shared=tmp_path / "sh")
    w.write_file(NFC, "one")
    (r / NFC).unlink()
    c.begin_turn("t")
    with c.tool("write_file", {"path": NFC}):
        w.write_file(NFC, "two")
    c.end_turn()
    assert (r / NFD).read_text() == "the person's" and (r / NFC).read_text() == "two"
    assert c.revert_to_before(1)["deleted"] == [NFC] and (r / NFD).read_text() == "the person's"


# ---------------------------------------------------------------- the smaller ones
def test_search_in_several_lines_and_for_the_marks_themselves(tmp_path):
    r = tmp_path / "p"
    cafe = unicodedata.normalize("NFD", "caf\u00e9")
    put(r / "n.txt", f"{cafe} one\n{cafe} two\n\u212b unit\n")
    w = Workspace(str(r), str(tmp_path / "run"))
    for pat in (cafe + r" one\n" + cafe, unicodedata.normalize("NFC", cafe) + r" one\ncaf"):
        assert "n.txt:1" in w.grep(pat, "n.txt", multiline=True)
    assert w.grep(r"[\u0300-\u036f]", "n.txt").count("n.txt:") == 2 and "n.txt:3" in w.grep(r"\u212b", "n.txt")


def test_searches_at_the_same_time_each_say_what_they_could_not_open(tmp_path, shut):
    r = tmp_path / "p"
    put(r / "c" / "f.txt", "x")
    for i in range(400):
        (r / f"a{i}.txt").write_text("x")
    shut.add((r / "c").stat().st_ino)
    w, got = Workspace(str(r), str(tmp_path / "run")), []
    for _ in range(8):
        ts = [threading.Thread(target=lambda: got.append("Not a full answer" in w.glob("**/*.md"))) for _ in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    assert got == [True] * 32


def test_a_folder_is_listed_once_for_many_path_checks(tmp_path, monkeypatch):
    r = tmp_path / "p"
    for i in range(50):
        put(r / f"f{i}.txt", "x")
    os.utime(r, (OLD, OLD))
    monkeypatch.setattr(fsnames, "CASELESS", True)
    n, real = [], os.listdir
    monkeypatch.setattr(os, "listdir", lambda p=".": (n.append(str(p)), real(p))[1])
    for i in range(50):
        assert fsnames.real(r / f"f{i}.txt", r).name == f"f{i}.txt"
    assert n.count(str(r)) == 1
    os.rename(r / "f1.txt", r / "F1.txt")                     # a change is seen, in the same tick of the clock too
    (r / "new.txt").write_text("x")
    assert fsnames.listed(r, "F1.txt") == "F1.txt" and fsnames.listed(r, "new.txt") == "new.txt"
