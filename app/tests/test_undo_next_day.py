"""Undo after an hour, after a restart and after the app was killed: the copy it needs is there, what it says is true, and
nobody's file goes. In both ways a turn is booked, for a shell command and for the office tool. Invented names."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import threading
import time

import openpyxl
import pytest

from meshpool_harness import checkpoints as C
from meshpool_harness import fsio
from meshpool_harness import review_edits as RE
from meshpool_harness.agent import office_mcp_server as O
from meshpool_harness.ui.agent_api import undo_message

LINKS = pytest.mark.skipif(os.name == "nt", reason="a shell and links as Linux and macOS have them")


class Desk:
    def __init__(self, tmp, mode):
        self.tmp, self.mode, self.d = tmp, mode, tmp / "Larkfield"
        self.d.mkdir()
        for i in range(5):
            (self.d / f"Budget {i}.csv").write_text(f"Revenue,{i}00\n")
        wb = openpyxl.Workbook()
        wb.active.append(["Rent", 1200])
        wb.save(self.d / "Forecast.xlsx")
        self.settle()
        self.open()

    def settle(self):
        for p in self.d.rglob("*"):
            if p.is_file() and not p.is_symlink():
                os.utime(p, (1_700_000_000, 1_700_000_000))

    def open(self):
        """The app starts (again): nothing is remembered but what is on the disk."""
        self.cp = C.Checkpoints(str(self.d), self.tmp / "chat", mode=self.mode, shared=self.tmp / "shared")
        return self.cp

    def turn(self, *acts, cp=None):
        cp = cp or self.cp
        cp.begin_turn("a reply")
        for a in acts:
            if self.mode == "journal":
                with cp.tool("edit_office_file" if a is office else "bash", {}):
                    a(self.d)
            else:
                a(self.d)
        cp.end_turn()
        return cp.turns()[-1]["n"]

    def later(self, hours=3):
        """Time goes by for all the app keeps: the dates of its files, and the times written in them."""
        for f in [*(self.tmp / "shared").rglob("*"), *(self.tmp / "chat").rglob("*")]:
            if f.is_file():
                st = f.stat()
                if f.suffix in (".json", ".bak"):
                    f.write_text(json.dumps(_earlier(json.loads(f.read_text()), hours * 3600)))
                os.utime(f, (st.st_atime - hours * 3600, st.st_mtime - hours * 3600))
        C._LAST_GC.clear()

    def copies(self) -> set:
        return {f.parent.name + f.name for f in (self.tmp / "shared" / "objects").rglob("*") if f.is_file()}

    def all(self) -> dict:
        return {p.relative_to(self.d).as_posix(): hashlib.sha1(p.read_bytes()).hexdigest() for p in sorted(self.d.rglob("*")) if p.is_file()}


def _earlier(x, secs):
    if isinstance(x, dict):
        return {k: v - secs if k in ("time", "start", "began", "end") and isinstance(v, (int, float)) else _earlier(v, secs) for k, v in x.items()}
    return [_earlier(v, secs) for v in x] if isinstance(x, list) else x


def office(d):
    msg, err = O.edit_office_file("Forecast.xlsx", [{"op": "set_cell", "sheet": "Sheet", "cell": "B1", "value": 99}])
    assert not err, msg


def shell(command):
    return lambda d: subprocess.run(command, shell=True, cwd=d, check=True)


def write(name, text):
    return lambda d: ((d / name).parent.mkdir(parents=True, exist_ok=True), (d / name).write_text(text))


@pytest.fixture(params=["scan", "journal"])
def desk(request, tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path / "Larkfield"))
    monkeypatch.setattr(O._CALL, "asked", None, raising=False)
    C._LAST_GC.clear()
    return Desk(tmp_path, request.param)


# ---- 1. housekeeping --------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize("act", [write("Budget 1.csv", "RUINED\n"), office], ids=["shell", "office tool"])
@pytest.mark.parametrize("restart", [False, True], ids=["same app", "restarted"])
def test_the_earlier_version_is_there_the_next_day(desk, act, restart):
    desk.turn(write("note.txt", "a"))
    desk.turn(write("note.txt", "b"))
    was = desk.all()
    desk.later()
    if restart:
        desk.open()
    desk.cp.gc(force=True)
    n = desk.turn(act)
    assert desk.all() != was
    r = desk.cp.revert_to_before(n)
    assert desk.all() == was and r["kept"] == [], r


def test_a_copy_that_is_gone_is_made_again_before_it_is_needed(desk):
    desk.turn(write("note.txt", "a"))
    was = desk.all()
    shutil.rmtree(desk.tmp / "shared" / "objects")
    r = desk.cp.revert_to_before(desk.turn(write("Budget 1.csv", "RUINED\n")))
    assert desk.all() == was and r["kept"] == [], r


def test_nothing_is_thrown_away_while_a_command_runs(desk):
    """Another chat of the same folder tidies up while this one's command is running, for hours."""
    desk.turn(write("note.txt", "a"))
    was = desk.all()
    other = C.Checkpoints(str(desk.d), desk.tmp / "other", mode=desk.mode, shared=desk.tmp / "shared")

    def tidy(d):
        desk.later()
        (desk.tmp / "shared" / "stat.json").unlink()
        other.gc(force=True)
        (d / "Budget 1.csv").write_text("RUINED\n")
    r = desk.cp.revert_to_before(desk.turn(tidy))
    assert desk.all() == was and r["kept"] == [], r


def test_a_copy_needed_again_counts_as_new(desk):
    """The file went back to words an old, unused copy holds: that copy must not go as an old one."""
    desk.turn(write("Budget 1.csv", "second\n"), write("Budget 1.csv", "third\n"))
    sha = hashlib.sha1(b"second\n").hexdigest()
    desk.cp._put(sha, b"second\n")
    desk.later()
    desk.cp._put(sha, b"second\n")
    desk.cp.gc(force=True)
    assert desk.cp._get(sha) == b"second\n"


@pytest.mark.parametrize("hours", [2, 26, 8 * 24, 35 * 24], ids=["an hour", "a day", "a week", "a month"])
@pytest.mark.parametrize("restart", [False, True], ids=["same app", "restarted"])
def test_every_file_comes_back_however_long_it_was(desk, hours, restart):
    """V0's case, and the one it can't make: the app stays open. Two files deleted, two changed, one by the office tool."""
    start = desk.all()
    first = desk.turn(write("log.txt", "first look\n"))
    one = desk.all()
    desk.later(hours)
    if restart:
        desk.open()
    desk.turn(lambda d: None)                                    # the first reply after it, and the tidying that follows it
    desk.cp.gc(force=True)
    n = desk.turn(lambda d: (d / "Budget 1.csv").unlink(), lambda d: (d / "Budget 2.csv").unlink(),
                  write("Budget 3.csv", "RUINED\n"), office)
    r = desk.cp.revert_to_before(n)
    assert r["kept"] == [] and desk.all() == one
    r = desk.cp.revert_to_before(first)
    assert r["kept"] == [] and desk.all() == start


def _spoil(f, change):
    d = json.loads(f.read_text())
    change(d)
    f.write_text(json.dumps(d))


UNREAD = {
    "a line of the file list has a new shape": lambda s, o: _spoil(s / "stat.json", lambda d: d.update({"x.csv": {"sha": "?"}})),
    "a line of the file list ends in something else": lambda s, o: _spoil(s / "stat.json", lambda d: d.update({"x.csv": [1, 2, 3, "f" * 64]})),
    "the file list is damaged": lambda s, o: (s / "stat.json").write_text("{"),
    "the file list is not a list of files": lambda s, o: (s / "stat.json").write_text("[1]"),
    "another chat's record has a new shape": lambda s, o: _spoil(o / "turns.json", lambda d: d["turns"][0]["pre"].update({"y.csv": ["?"]})),
    "another chat's record holds a reply of a new kind": lambda s, o: _spoil(o / "turns.json", lambda d: d["turns"].append("?")),
    "another chat's record is damaged": lambda s, o: [f.write_text("{") for f in (o / "turns.json", o / "turns.json.bak")],
    "a command's list is damaged": lambda s, o: (o / "open-1.json").write_text("{"),
    "a command's list has a new shape": lambda s, o: (o / "open-1.json").write_text('{"n": 1, "files": ["a"]}'),
    "the list of chats is damaged": lambda s, o: (s / "chats.json").write_text("{"),
    "the list of commands is damaged": lambda s, o: (s / "windows.json").write_text("{"),
}


@pytest.mark.parametrize("what", UNREAD)
@pytest.mark.parametrize("restart", [False, True], ids=["same app", "restarted"])
def test_the_tidying_throws_nothing_away_when_it_cannot_read_a_list(desk, what, restart):
    other = C.Checkpoints(str(desk.d), desk.tmp / "other", mode=desk.mode, shared=desk.tmp / "shared")
    desk.turn(write("Budget 0.csv", "the other chat was here\n"), cp=other)
    desk.turn(write("note.txt", "a"))
    nobody = desk.tmp / "shared" / "objects" / "ab" / ("c" * 38)
    nobody.parent.mkdir(exist_ok=True)
    nobody.write_text("x")
    desk.later()
    if restart:
        desk.open()
    had = desk.copies()
    UNREAD[what](desk.tmp / "shared", desk.tmp / "other")
    desk.cp.gc(force=True)
    assert desk.copies() == had


def test_what_another_chat_needs_is_found_in_its_second_list(desk):
    other = C.Checkpoints(str(desk.d), desk.tmp / "other", mode=desk.mode, shared=desk.tmp / "shared")
    n = desk.turn(write("Budget 0.csv", "the other chat was here\n"), cp=other)
    old = hashlib.sha1(b"Revenue,000\n").hexdigest()
    t = desk.tmp / "other" / "turns.json"
    shutil.copy(t, t.with_name("turns.json.bak"))
    t.unlink()                                                   # killed between two steps of writing it
    desk.later()
    desk.open().gc(force=True)
    assert old in desk.copies() and n


def test_what_nobody_needs_still_goes(desk):
    desk.turn(write("note.txt", "a"))
    sha = hashlib.sha1(b"unused").hexdigest()
    desk.cp._put(sha, b"unused")
    desk.later()
    assert desk.cp.gc(force=True)["deleted"] >= 1 and not desk.cp._has(sha)


# ---- 3. files not looked at ----------------------------------------------------------------------------------------------------
def test_what_was_not_looked_at_is_counted_once_and_in_the_view(desk, monkeypatch):
    for i in range(400):
        write(f"Scans/{i % 4}/page {i:03}.csv", f"{i:06}")(desk.d)
    desk.settle()
    monkeypatch.setattr(C.changetime, "clock", lambda root: lambda p, st: 0)
    monkeypatch.setattr(C, "REREAD_BYTES", 0)
    desk.open()
    n = desk.turn(write("note.txt", "a"))
    v = RE.review(desk.cp, n)
    left = set(desk.all()) - {"note.txt"}
    assert set(v["unlooked"]) == left and len(left) == 406
    r = desk.cp.revert_to_before(n)
    msg, detail = undo_message(r)
    assert set(r["unlooked"]) == left and "and 402 more" in msg
    assert "406 files" in detail and "Scans/0 (100)" in detail, detail


# ---- 4. folders are looked into, whatever they are called -------------------------------------------------------------------------
@pytest.mark.parametrize("name", ["build", "dist", "target", "coverage", "venv", "Projects/build/Plot 4"])
def test_a_folder_is_not_passed_over_for_its_name(desk, name):
    write(f"{name}/Costs.csv", "Steel,410\n")(desk.d)
    desk.settle()
    was = desk.all()
    n = desk.turn(write(f"{name}/Costs.csv", "RUINED\n"), write(f"{name}/new.csv", "x"))
    assert {c["path"] for c in desk.cp.turns()[-1]["changed"]} == {f"{name}/Costs.csv", f"{name}/new.csv"}
    r = desk.cp.revert_to_before(n)
    assert desk.all() == was and r["kept"] == []


def test_what_a_program_made_is_told_by_what_stands_in_it(desk):
    write("venv/pyvenv.cfg", "home = /usr\n")(desk.d)
    write("venv/lib/x.py", "1")(desk.d)
    write("node_modules/left/package.json", "{}")(desk.d)
    write("__pycache__/a.cpython-313.pyc", "x")(desk.d)
    write(".git/HEAD", "ref: refs/heads/main\n")(desk.d)
    write("target/CACHEDIR.TAG", "Signature: 8a477f597d28d172789f06886806bc55\n")(desk.d)
    desk.settle()
    desk.turn(write("venv/lib/x.py", "2"), write("node_modules/left/package.json", "{1}"), write("target/a.o", "1"), write("note.txt", "a"))
    assert [c["path"] for c in desk.cp.turns()[-1]["changed"]] == ["note.txt"]


def test_a_very_large_build_folder_is_left_out_and_named(desk, monkeypatch):
    monkeypatch.setattr(C, "MANY", 20)
    for i in range(30):
        write(f"build/{i}.o", "x")(desk.d)
    desk.settle()
    n = desk.turn(write("build/3.o", "RUINED"), write("note.txt", "a"))
    r = desk.cp.revert_to_before(n)
    msg, detail = undo_message(r)
    assert "build" in msg and "build" in detail and "No files" not in msg, (msg, detail)


def test_a_folder_looked_at_before_a_command_is_looked_at_after_it(desk, monkeypatch):
    monkeypatch.setattr(C, "MANY", 20)
    write("build/Costs.csv", "Steel,410\n")(desk.d)
    desk.settle()
    was = desk.all()
    n = desk.turn(lambda d: [write(f"build/{i}.o", "x")(d) for i in range(40)], write("build/Costs.csv", "RUINED\n"))
    r = desk.cp.revert_to_before(n)
    assert desk.all() == was and r["kept"] == []


def test_undo_stays_on_when_such_folders_make_it_too_many(desk, monkeypatch):
    monkeypatch.setattr(C, "MAX_FILES", 30)
    for i in range(28):
        write(f"dist/{i}.js", "x")(desk.d)
    n = desk.turn(write("Budget 1.csv", "RUINED\n"))
    r = desk.cp.revert_to_before(n)
    assert r["restored"] == ["Budget 1.csv"] and "dist" in undo_message(r)[0]


# ---- 5. the person saves while Undo runs -----------------------------------------------------------------------------------------
@pytest.mark.parametrize("what", ["changed", "made"])
def test_what_the_person_saves_while_undo_runs_stays(desk, monkeypatch, what):
    name = "Budget 1.csv" if what == "changed" else "new.csv"
    n = desk.turn(write(name, "the agent's\n"), write("Budget 2.csv", "the agent's too\n"))
    real, seen = shutil.copy2, []

    def copy2(src, dst, **k):
        out = real(src, dst, **k)
        if os.path.basename(src) == name and not seen:
            seen.append(1)
            (desk.d / name).write_text("the person's own words\n")
        return out
    monkeypatch.setattr(shutil, "copy2", copy2)
    r = desk.cp.revert_to_before(n)
    assert seen and (desk.d / name).read_text() == "the person's own words\n"
    assert r["kept"] == [name] and r["restored"] == ["Budget 2.csv"]
    msg, detail = undo_message(r)
    assert name in msg and "while Undo was running" in detail
    assert not [p for p in desk.d.iterdir() if p.name.endswith(".tmp")]


def test_a_put_back_of_one_change_does_not_write_over_a_save_either(desk, monkeypatch):
    n = desk.turn(write("Budget 1.csv", "the agent's\n"))
    real = C.Checkpoints._inside

    def inside(self, p):                                        # the last thing looked at before the file is written
        (desk.d / "Budget 1.csv").write_text("the person's own words\n")
        return real(self, p)
    monkeypatch.setattr(C.Checkpoints, "_inside", inside)
    out = RE.put_back(desk.cp, n, "Budget 1.csv")
    assert (desk.d / "Budget 1.csv").read_text() == "the person's own words\n" and out["kept"] == ["Budget 1.csv"]


# ---- 6. killed while a command runs ----------------------------------------------------------------------------------------------
def _killed(desk, *acts):
    """The app goes in the middle of a command: nothing it still had to do is done."""
    cp = desk.cp
    cp.begin_turn("a reply")
    if desk.mode == "journal":
        running = cp.tool("bash", {})
        running.__enter__()
        desk.kept_alive = running
    for a in acts:
        a(desk.d)
    with C._WIN_LOCK:
        C._WINDOWS.clear()
    return cp.turns()[-1]["n"]


@pytest.mark.parametrize("then", ["undo", "dry", "another message"])
def test_killed_while_a_command_runs(desk, then):
    was = desk.all()
    n = _killed(desk, write("Budget 1.csv", "RUINED\n"), write("made/by it.csv", "x"), lambda d: (d / "Budget 2.csv").unlink())
    cp = desk.open()
    if then == "dry":
        d = cp.revert_to_before(n, dry=True)
        assert d["restore"] == ["Budget 1.csv", "Budget 2.csv"] and d["delete"] == ["made/by it.csv"]
    if then == "another message":
        desk.turn(write("note.txt", "a"))
    r = cp.revert_to_before(n)
    assert desk.all() == was and r["kept"] == [] and not (desk.d / "made").exists(), r
    assert "had changed" not in undo_message(r)[0]


def test_what_the_person_did_after_the_app_was_opened_again_stays(desk):
    n = _killed(desk, write("Budget 1.csv", "RUINED\n"))
    cp = desk.open()
    cp.recover()
    write("Budget 1.csv", "typed in again by hand\n")(desk.d)
    write("mine.txt", "mine")(desk.d)
    r = cp.revert_to_before(n)
    assert (desk.d / "Budget 1.csv").read_text() == "typed in again by hand\n" and (desk.d / "mine.txt").exists() and r["kept"] == ["Budget 1.csv"]


def test_killed_after_a_write_of_its_own(tmp_path):
    desk = Desk(tmp_path, "journal")
    was = desk.all()
    desk.cp.begin_turn("a reply")
    with desk.cp.tool("write_file", {"path": "Budget 1.csv"}):
        write("Budget 1.csv", "RUINED\n")(desk.d)
    n = desk.cp.turns()[-1]["n"]
    r = desk.open().revert_to_before(n)
    assert desk.all() == was and r["restored"] == ["Budget 1.csv"]


def test_an_open_window_that_still_runs_is_left_alone(tmp_path):
    """The list of chats opens the same record while a reply is running: that must not end it."""
    desk = Desk(tmp_path, "journal")
    desk.cp.begin_turn("a reply")
    with desk.cp.tool("bash", {}):
        write("Budget 1.csv", "one\n")(desk.d)
        C.Checkpoints(str(desk.d), tmp_path / "chat", mode="journal", shared=tmp_path / "shared").recover()
        write("Budget 2.csv", "two\n")(desk.d)
    desk.cp.end_turn()
    assert [c["path"] for c in desk.cp.turns()[-1]["changed"]] == ["Budget 1.csv", "Budget 2.csv"]


def test_the_copies_of_a_killed_command_are_kept(desk):
    was = desk.all()
    n = _killed(desk, write("Budget 1.csv", "RUINED\n"))
    desk.later()
    with C._WIN_LOCK:
        C._WINDOWS.clear()
    (desk.tmp / "shared" / "windows.json").unlink(missing_ok=True)
    (desk.tmp / "shared" / "stat.json").unlink(missing_ok=True)
    C.Checkpoints(str(desk.d), desk.tmp / "other", mode=desk.mode, shared=desk.tmp / "shared").gc(force=True)
    desk.open().revert_to_before(n)
    assert desk.all() == was


# ---- 7. killed in the middle of Undo ----------------------------------------------------------------------------------------------
class Killed(BaseException):
    pass


@pytest.mark.parametrize("at", [1, 2, 3])
def test_killed_in_the_middle_of_undo(desk, monkeypatch, at):
    was = desk.all()
    first = desk.turn(write("Budget 1.csv", "first\n"), write("Budget 2.csv", "first\n"), write("Budget 3.csv", "first\n"), write("new.csv", "x"))
    between = desk.all()
    second = desk.turn(write("Budget 1.csv", "second\n"), write("Budget 2.csv", "second\n"))
    real, count = os.replace, []

    def stop(src, dst, **k):
        if str(dst).startswith(str(desk.d)):
            count.append(1)
            if len(count) == at:
                raise Killed()
        return real(src, dst, **k)
    monkeypatch.setattr(os, "replace", stop)
    unlink = os.unlink
    monkeypatch.setattr(os, "unlink", lambda p, *a, **k: None if str(p).endswith(".tmp") and str(p).startswith(str(desk.d)) else unlink(p, *a, **k))
    with pytest.raises(Killed):
        desk.cp.revert_to_before(first)
    monkeypatch.undo()
    assert [p for p in desk.d.iterdir() if p.name.endswith(".tmp")]
    cp = desk.open()
    dry = cp.revert_to_before(first, dry=True)
    assert dry["kept"] == []
    if at == 2:                                                 # they ask for the last reply alone this time
        r = cp.revert_to_before(second)
        now = desk.all()
        assert r["kept"] == [] and now["Budget 1.csv"] == between["Budget 1.csv"] and now["Budget 2.csv"] == between["Budget 2.csv"]
    r = cp.revert_to_before(first)
    msg, detail = undo_message(r)
    assert desk.all() == was and r["kept"] == [] and "agent's edit" not in msg + detail, (msg, detail)
    assert "Budget 1.csv" in msg and "new.csv" in msg


@LINKS
@pytest.mark.parametrize("at", [0, 1, 2, 3])
def test_killed_in_an_undo_of_a_folder_that_became_a_link(desk, monkeypatch, at):
    (desk.d / "Scans").mkdir()
    for n in ("a", "b"):
        (desk.d / "Scans" / f"{n}.csv").write_text(f"{n}\n")
    desk.open()
    was = desk.all()
    n = desk.turn(shell("mv 'Budget 1.csv' moved.csv; mkdir E; mv Scans E/Scans; ln -s E/Scans Scans"))
    count = []
    for name in ("replace", "unlink", "symlink"):
        def stop(*a, real=getattr(os, name), **k):
            if any(str(desk.d) in str(x) for x in a):
                if len(count) == at:
                    raise Killed()
                count.append(1)
            return real(*a, **k)
        monkeypatch.setattr(os, name, stop)
    with pytest.raises(Killed):
        desk.cp.revert_to_before(n)
    monkeypatch.undo()
    r = desk.open().revert_to_before(n)
    assert desk.all() == was and r["kept"] == [] and not (desk.d / "Scans").is_symlink(), r


@LINKS
def test_a_folder_put_where_the_persons_link_was(desk):
    away = desk.tmp / "away"
    away.mkdir()
    (away / "t.csv").write_text("theirs\n")
    os.symlink(away, desk.d / "Link")
    desk.open()
    n = desk.turn(shell("rm Link; mkdir Link; echo agent > Link/t.csv"))
    r = desk.cp.revert_to_before(n)
    assert os.readlink(desk.d / "Link") == str(away) and (away / "t.csv").read_text() == "theirs\n" and not r["kept"], r


@LINKS
def test_the_write_tool_through_a_link_inside_the_folder(tmp_path):
    d = Desk(tmp_path, "journal")
    os.symlink("Budget 1.csv", d.d / "Latest.csv")
    before = d.all()
    d.cp.begin_turn("a reply")
    with d.cp.tool("write_file", {"path": "Latest.csv"}):
        (d.d / "Latest.csv").write_text("agent\n")
    d.cp.end_turn()
    r = d.cp.revert_to_before(d.cp.turns()[-1]["n"])
    assert d.all() == before and r["restored"] == ["Budget 1.csv"] and (d.d / "Latest.csv").is_symlink()


def test_a_temporary_file_of_the_persons_stays(desk):
    n = desk.turn(write("Budget 1.csv", "first\n"))
    write(".Budget 1.csv.abcdefgh.tmp", "the person's")(desk.d)
    desk.cp.revert_to_before(n)
    assert (desk.d / ".Budget 1.csv.abcdefgh.tmp").exists()


# ---- 8. a large file renamed and edited ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("save", ["in place", "as a new file"])
def test_a_large_file_renamed_and_edited_is_not_taken_away(desk, monkeypatch, save):
    monkeypatch.setattr(C, "MAX_FILE", 1000)
    monkeypatch.setattr(C, "MAX_BIG", 2000)
    (desk.d / "Model.csv").write_bytes(b"original," * 1000)
    desk.settle()
    desk.open()

    def act(d):
        os.rename(d / "Model.csv", d / "Model v2.csv")
        data = (d / "Model v2.csv").read_bytes().replace(b"original", b"edited!!", 1) + b"more"
        if save == "in place":
            (d / "Model v2.csv").write_bytes(data)
        else:
            fsio.atomic_write_bytes(d / "Model v2.csv", data)
    r = desk.cp.revert_to_before(desk.turn(act))
    assert (desk.d / "Model v2.csv").exists() and sorted(r["kept"]) == ["Model v2.csv", "Model.csv"]
    assert "Model.csv" in undo_message(r)[0] and "all there is of Model.csv" in undo_message(r)[1]


# ---- 9. what Undo has no earlier version of -------------------------------------------------------------------------------------------
@pytest.mark.parametrize("gone", [False, True])
def test_a_file_gitignore_leaves_out_is_named_when_it_changed(desk, gone):
    write(".gitignore", "*.dat\nprivate/\n")(desk.d)
    write("m.dat", "original")(desk.d)
    write("other.dat", "original")(desk.d)
    write("private/deep/list.csv", "original")(desk.d)
    desk.settle()
    n = desk.turn(write("m.dat", "RUINED!!"), write("private/deep/list.csv", "RUINED!!"), write("note.txt", "a"))
    v = RE.review(desk.cp, n)
    assert v["unsaved"] == ["m.dat", "private/"]
    r = desk.cp.revert_to_before(n)
    msg, detail = undo_message(r)
    assert "m.dat" in msg and "private" in msg and "other.dat" not in msg + detail and ".gitignore" in msg + detail, (msg, detail)


@LINKS
@pytest.mark.parametrize("folder", [False, True])
def test_a_file_written_through_the_persons_link_is_told(desk, folder):
    away = desk.tmp / "Elsewhere"
    away.mkdir()
    (away / "Rates.csv").write_text("SONIA,4.1\n")
    os.symlink(away if folder else away / "Rates.csv", desk.d / ("Shared" if folder else "Rates link.csv"))
    n = desk.turn(write("Shared/Rates.csv" if folder else "Rates link.csv", "RUINED\n"))
    r = desk.cp.revert_to_before(n)
    msg, _ = undo_message(r)
    assert ("Elsewhere" in msg if folder else "Rates.csv" in msg) and "No files in this chat's folder had changed" not in msg, msg
    assert (away / "Rates.csv").read_text() == "RUINED\n"


@LINKS
def test_a_file_written_through_a_link_by_the_write_tool_is_told(tmp_path):
    desk = Desk(tmp_path, "journal")
    away = tmp_path / "Rates.csv"
    away.write_text("SONIA,4.1\n")
    os.symlink(away, desk.d / "Rates link.csv")
    desk.cp.begin_turn("a reply")
    with desk.cp.tool("write_file", {"path": "Rates link.csv"}):
        (desk.d / "Rates link.csv").write_text("RUINED\n")
    desk.cp.end_turn()
    assert "Rates.csv" in undo_message(desk.cp.revert_to_before(1))[0]


def test_a_command_waits_only_a_moment_for_the_tidying(desk):
    """Tidying and a command that starts take turns: neither can see half of what the other does."""
    desk.turn(write("note.txt", "a"))
    held, go = threading.Event(), threading.Event()

    def tidy():
        with fsio.file_lock(desk.tmp / "shared" / "gc"):
            held.set()
            go.wait(5)
    t = threading.Thread(target=tidy)
    t.start()
    held.wait(5)
    threading.Timer(.3, go.set).start()
    t0 = time.monotonic()
    desk.turn(write("note.txt", "b"))
    t.join()
    assert .2 < time.monotonic() - t0 < 4
