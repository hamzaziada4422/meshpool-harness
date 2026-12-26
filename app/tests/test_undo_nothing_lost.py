"""Undo never deletes a file unless what stood in the folder before the turn is back in its place, or stands somewhere the person
is told about; and it sees a change that keeps a file's length and time stamp. Real commands on real files, in both ways a
turn is booked (a whole turn, one tool call). Invented names."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from meshpool_harness import checkpoints as C

LINKS = pytest.mark.skipif(os.name == "nt", reason="links and mv as a shell on Linux and macOS has them")
FILES = {"a.csv": "year,rent\n2026,100\n", "b.csv": "year,rent\n2026,200\n", "Reports/q3/memo.md": "Larkfield, Q3\n",
         "Reports/index.md": "the list\n", "keep.txt": "mine\n"}


class Box:
    def __init__(self, tmp, mode):
        self.d, self.mode = tmp / "Deal", mode
        for n, t in FILES.items():
            (self.d / n).parent.mkdir(parents=True, exist_ok=True)
            (self.d / n).write_text(t)
        old = 1_700_000_000                                     # an hour nobody works in: the stamps are read as settled
        for p in self.d.rglob("*"):
            os.utime(p, (old, old))
        self.cp = C.Checkpoints(str(self.d), tmp / "store", mode=mode, shared=tmp / "shared")

    def turn(self, *commands):
        self.cp.begin_turn("a reply")
        for c in commands:
            if self.mode == "journal":
                with self.cp.tool("shell", {"command": c}):
                    subprocess.run(c, shell=True, cwd=self.d, check=True)
            else:
                subprocess.run(c, shell=True, cwd=self.d, check=True)
        self.cp.end_turn()

    def all(self) -> dict:
        """What the folder holds: every file and link, a link by where it points."""
        return {p.relative_to(self.d).as_posix(): "-> " + os.readlink(p) if p.is_symlink() else p.read_text()
                for p in sorted(self.d.rglob("*")) if p.is_symlink() or p.is_file()}

    def undo(self, turn=1):
        """Undo as the dialog has it: what it says before is what it does. Nothing that was there before is gone."""
        said = self.cp.revert_to_before(turn, dry=True)
        r = self.cp.revert_to_before(turn)
        assert (said["restore"], said["delete"], sorted(said["kept"])) == (sorted(r["restored"]), sorted(r["deleted"]), sorted(r["kept"])), (said, r)
        return r


@pytest.fixture(params=["scan", "journal"])
def box(request, tmp_path):
    return Box(tmp_path, request.param)


# ---- V0's two faults -------------------------------------------------------------------------------------------------------
@LINKS
def test_a_file_moved_and_a_link_put_in_its_place(box):
    was = box.all()
    box.turn("mkdir data && mv a.csv data/a.csv && ln -s data/a.csv a.csv")
    r = box.undo()
    assert box.all() == was and not (box.d / "data").exists() and r["kept"] == [], r


@pytest.mark.parametrize("command", [
    "cp -p b.csv /dev/null; touch -r a.csv .t && printf 'year,rent\\n2026,999\\n' > a.csv && touch -r .t a.csv && rm .t",
    f"\"{sys.executable}\" -c \"import os; s = os.stat('a.csv'); open('a.csv', 'w').write('year,rent\\n2026,999\\n'); os.utime('a.csv', ns=(s.st_atime_ns, s.st_mtime_ns))\"",
    "touch -r a.csv b.csv && cp -p b.csv a.csv"])
@LINKS
def test_a_change_that_keeps_length_and_time_stamp_is_seen(box, command):
    was = box.all()
    box.turn("true")                                            # the folder is known, as in a chat that goes on
    box.turn(command)
    assert "a.csv" in [c["path"] for c in box.cp.turns()[-1]["changed"]]
    box.undo()
    assert box.all() == was


def _same_stamp(p, text):
    """A command that changes a file and keeps its length and its date."""
    s = os.stat(p)
    assert len(text) == s.st_size
    p.write_text(text, newline="\n")
    os.utime(p, ns=(s.st_atime_ns, s.st_mtime_ns))


def _silent_disk(monkeypatch):
    """A network drive or FAT on Windows: it does not tell when a file last changed."""
    monkeypatch.setattr(C.changetime, "clock", lambda root: lambda p, st: 0)


def test_where_the_disk_does_not_tell_the_content_is_read_after_a_command(box, monkeypatch):
    _silent_disk(monkeypatch)
    was = box.all()
    box.turn("cd .")
    box.cp.begin_turn("a reply")
    with box.cp.tool("shell", {"command": "x"}):
        _same_stamp(box.d / "a.csv", FILES["a.csv"].replace("100", "999"))
    box.cp.end_turn()
    r = box.undo(2)
    assert box.all() == was and "unlooked" not in r


@pytest.mark.parametrize("limit", ["size", "time"])
def test_what_was_too_much_to_read_is_named(box, monkeypatch, limit):
    from meshpool_harness.ui.agent_api import undo_message
    _silent_disk(monkeypatch)
    (box.d / "Scans").mkdir()
    (box.d / "Scans/site.tif").write_text("x" * 5000)
    os.utime(box.d / "Scans/site.tif", (1_700_000_000, 1_700_000_000))
    box.turn("cd .")
    monkeypatch.setattr(C, "REREAD_BYTES" if limit == "size" else "REREAD_S", 1000 if limit == "size" else -1)
    box.cp.begin_turn("a reply")
    with box.cp.tool("shell", {"command": "x"}):
        _same_stamp(box.d / "Scans/site.tif", "y" * 5000)
        (box.d / "b.csv").write_text("other\n")
    box.cp.end_turn()
    r = box.undo(2)
    assert "Scans/site.tif" in r["unlooked"] and "b.csv" not in r["unlooked"] and (box.d / "b.csv").read_text() == FILES["b.csv"]
    assert r["unlooked"] == ["Scans/site.tif"] or limit == "time"             # small ones first
    assert "Not looked at, so please check: " in undo_message(r)[0] and "Scans/site.tif" in undo_message(r)[1]
    # a turn that seems to have changed nothing says it as well
    assert "site.tif" in undo_message({"restored": [], "deleted": [], "kept": [], "conversation": False, "unlooked": r["unlooked"]})[0]


def test_reading_again_uses_up_no_room_for_copies(box, monkeypatch):
    _silent_disk(monkeypatch)
    monkeypatch.setattr(C, "MAX_FILE", 10)
    box.turn("cd .")
    used = getattr(box.cp, "_big_used", 0)
    for _ in range(3):
        box.turn("cd .")
    assert getattr(box.cp, "_big_used", 0) == used


# ---- when a file last changed, on Windows (no Windows here: the calls are checked against a stand-in for kernel32) ---------
class Kernel:
    """kernel32 with one disk."""
    def __init__(self, fs="NTFS", drive=3, change=133_000_000_000_000_000, opens=True, answers=1):
        self.open, self.asked = set(), []

        def volume(path, buf, n):
            buf.value = "D:\\"
            return 1

        def info(vol, a, b, c, d, e, buf, n):
            buf.value = fs
            return 1

        def create(path, access, share, sec, how, flags, template):
            self.asked.append((path, access, share, how, flags))
            if not opens:
                return C.changetime.ctypes.c_void_p(-1).value
            self.open.add(7)
            return 7

        def by_handle(h, what, ref, size):
            assert h == 7 and what == 0 and size == 40
            ref._obj.ChangeTime = change
            return answers
        self.GetVolumePathNameW, self.GetVolumeInformationW, self.CreateFileW, self.GetFileInformationByHandleEx = volume, info, create, by_handle
        self.GetDriveTypeW = lambda vol: drive

        def close(h):
            self.open.discard(h)
            return 1
        self.CloseHandle = close


def test_windows_is_asked_for_the_change_time_and_no_content():
    k = Kernel()
    ns = C.changetime.clock("D:\\Deal", "nt", k)("D:\\Deal\\a.csv", None)
    assert ns == (133_000_000_000_000_000 - 116_444_736_000_000_000) * 100 and 1.6e18 < ns < 1.8e18
    assert k.asked == [("D:\\Deal\\a.csv", 0x80, 7, 3, 0x02200000)] and not k.open      # attributes only, shared with all, closed


@pytest.mark.parametrize("k", [{"drive": 4}, {"fs": "FAT32"}, {"fs": "exFAT"}, {"change": 0}, {"opens": False}, {"answers": 0}], ids=str)
def test_where_windows_does_not_tell_it_says_so(k):
    k = Kernel(**k)
    assert C.changetime.clock("D:\\Deal", "nt", k)("D:\\Deal\\a.csv", None) == 0 and not k.open


@pytest.mark.skipif(os.name != "nt", reason="asks a real Windows disk")
def test_on_a_real_windows_the_change_time_moves_when_the_date_is_set_back(tmp_path):
    p, clock = tmp_path / "a.csv", C.changetime.clock(tmp_path)
    p.write_text("2026,100\n")
    a = clock(p, None)
    C.time.sleep(0.05)
    _same_stamp(p, "2026,999\n" if os.stat(p).st_size == 9 else "2026,999\r\n")
    assert 0 < a < clock(p, None)


@LINKS
def test_a_persons_change_that_keeps_the_stamp_is_not_undone(box):
    box.turn("printf 'year,rent\\n2026,555\\n' > a.csv")
    s = os.stat(box.d / "a.csv")
    (box.d / "a.csv").write_text("year,rent\n2026,777\n")       # by hand, after the turn
    os.utime(box.d / "a.csv", ns=(s.st_atime_ns, s.st_mtime_ns))
    r = box.undo()
    assert (box.d / "a.csv").read_text() == "year,rent\n2026,777\n" and r["kept"] == ["a.csv"]


# ---- chains ----------------------------------------------------------------------------------------------------------------
CHAINS = {
    "moved twice": ["mkdir x && mv a.csv x/a.csv", "mv x/a.csv last.csv"],
    "renamed onto a file that was there": ["mv a.csv b.csv"],
    "two files change names": ["mv a.csv t && mv b.csv a.csv && mv t b.csv"],
    "deleted and made again with other words": ["rm a.csv", "echo new > a.csv", "echo more >> a.csv"],
    "deleted, and a folder made with its name": ["rm a.csv && mkdir a.csv && echo in > a.csv/part.csv"],
    "a folder moved": ["mv Reports Old"],
    "a folder moved and a link in its place": ["mv Reports Old && ln -s Old Reports"],
    "a folder moved, a file in it changed, a link in its place": ["mv Reports Old", "echo changed > Old/q3/memo.md", "ln -s Old Reports"],
    "a link in place of a file, then a file again": ["mv a.csv c.csv && ln -s c.csv a.csv", "rm a.csv && cp c.csv a.csv && echo x >> a.csv"],
    "changed through a link": ["mv a.csv c.csv && ln -s c.csv a.csv", "echo 2027,110 >> a.csv"],
    "a link to a link": ["mv a.csv c.csv && ln -s c.csv d.csv && ln -s d.csv a.csv"],
    "moved up out of its folder, the folder deleted": ["mv Reports/q3/memo.md memo.md && rm -r Reports"],
}


@LINKS
@pytest.mark.parametrize("name", CHAINS)
def test_chains_come_back_as_they_were(box, name):
    was = box.all()
    box.turn(*CHAINS[name])
    assert box.all() != was
    r = box.undo()
    assert box.all() == was and r["kept"] == [], (r, box.all())


@LINKS
@pytest.mark.parametrize("name", CHAINS)
def test_chains_over_several_turns(box, name):
    was = box.all()
    for c in CHAINS[name]:
        box.turn(c)
    box.undo()
    assert box.all() == was


@LINKS
def test_a_link_the_person_had_comes_back(box):
    (box.d / "now.csv").symlink_to("a.csv")
    (box.d / "R").symlink_to("Reports")
    was = box.all()
    box.turn("ln -sfn b.csv now.csv && rm R && mkdir R && cp b.csv keep2.csv")
    box.undo()
    assert {k: v for k, v in box.all().items() if k != "R"} == {k: v for k, v in was.items() if k != "R"} and os.readlink(box.d / "R") == "Reports"


# ---- what the person did after the turn is theirs ---------------------------------------------------------------------------
@LINKS
def test_the_person_made_a_new_file_with_the_name(box):
    """a.csv can't come back over the person's own a.csv, so the moved file, all there is of the old one, stays and is named."""
    box.turn("mkdir data && mv a.csv data/a.csv")
    (box.d / "a.csv").write_text("my own\n")
    r = box.undo()
    assert (box.d / "a.csv").read_text() == "my own\n" and (box.d / "data/a.csv").read_text() == FILES["a.csv"]
    assert sorted(r["kept"]) == ["a.csv", "data/a.csv"] and any("data/a.csv: it may be all there is of a.csv" in n for n in r["notes"]), r


@LINKS
def test_the_person_wrote_through_the_link(box):
    box.turn("mkdir data && mv a.csv data/a.csv && ln -s data/a.csv a.csv")
    (box.d / "a.csv").write_text("year,rent\n2026,321\n")       # by hand: it lands in data/a.csv
    r = box.undo()
    assert (box.d / "data/a.csv").read_text() == "year,rent\n2026,321\n" and "data/a.csv" in r["kept"]
    assert (box.d / "a.csv").read_text() == FILES["a.csv"] and not (box.d / "a.csv").is_symlink()


@LINKS
def test_the_person_pointed_the_link_elsewhere(box):
    box.turn("mkdir data && mv a.csv data/a.csv && ln -s data/a.csv a.csv")
    (box.d / "a.csv").unlink()
    (box.d / "a.csv").symlink_to("b.csv")
    r = box.undo()
    assert os.readlink(box.d / "a.csv") == "b.csv" and (box.d / "data/a.csv").read_text() == FILES["a.csv"], r


@LINKS
def test_the_person_put_a_file_into_the_moved_folder(box):
    box.turn("mv Reports Old")
    (box.d / "Old/mine.md").write_text("mine\n")
    r = box.undo()
    assert box.all() == {**FILES, "Old/mine.md": "mine\n"} and any(n.startswith("Old/: ") for n in r["notes"])


# ---- what Undo never read before -------------------------------------------------------------------------------------------
@LINKS
def test_a_file_gitignore_leaves_out_was_moved(box):
    (box.d / ".gitignore").write_text(".env\nprivate/\n")
    (box.d / ".env").write_text("KEY=mine\n")
    (box.d / "private/deep").mkdir(parents=True)
    (box.d / "private/deep/list.md").write_text("names\n")
    was = box.all()
    box.turn("sleep 0.05; mv .env env.txt && mv private open && echo made > open/new.md")
    r = box.undo()
    now = box.all()
    assert {k: now.get(k) for k in was} == was and "env.txt" not in now, r
    assert "open/deep/list.md" not in now and now.get("open/new.md") == "made\n" and "open/new.md" in r["kept"]   # it may have stood there before


@LINKS
def test_a_file_gitignore_leaves_out_was_copied_and_deleted(box):
    (box.d / ".gitignore").write_text(".env\n")
    (box.d / ".env").write_text("KEY=mine\n")
    box.turn("cat .env > env.txt && rm .env")
    r = box.undo()
    assert (box.d / "env.txt").read_text() == "KEY=mine\n" and any("env.txt: it may be all there is of .env" in n for n in r["notes"]), r


@LINKS
def test_a_file_too_large_for_a_copy_moves_back(box, monkeypatch):
    monkeypatch.setattr(C, "MAX_FILE", 100)
    monkeypatch.setattr(C, "MAX_BIG", 100)
    (box.d / "big.csv").write_text("1,2,3\n" * 100)
    was = box.all()
    box.turn("mkdir data && mv big.csv data/big.csv && ln -s data/big.csv big.csv")
    r = box.undo()
    assert box.all() == was, r


@LINKS
def test_when_the_system_refuses_the_write_the_moved_file_is_there_again(box, monkeypatch):
    box.turn("mkdir data && mv a.csv data/a.csv")
    real, move = C.fsio.atomic_write_bytes, os.replace

    def refuse(p, *a, **k):
        if str(p).endswith("a.csv"):
            raise PermissionError(13, "denied")
        return real(p, *a, **k)

    def no_move(src, dst, **k):                   # what was only moved is renamed back, not written again
        if str(dst).endswith("a.csv"):
            raise PermissionError(13, "denied")
        return move(src, dst, **k)
    monkeypatch.setattr(C.fsio, "atomic_write_bytes", refuse)
    monkeypatch.setattr(os, "replace", no_move)
    with pytest.raises(ValueError, match="not finished|changed nothing"):
        box.cp.revert_to_before(1)
    assert (box.d / "data/a.csv").read_text() == FILES["a.csv"]
    monkeypatch.setattr(C.fsio, "atomic_write_bytes", real)
    monkeypatch.setattr(os, "replace", move)
    box.cp.revert_to_before(1)
    assert box.all() == FILES


def test_a_copy_and_an_empty_file_go_as_before(box):
    shutil.copy(box.d / "a.csv", box.d / "own copy.csv")
    (box.d / "none.txt").write_text("")
    box.turn("cd .")
    box.cp.begin_turn("a reply")
    with box.cp.tool("shell", {"command": "x"}):
        (box.d / "made.txt").write_text("")
        (box.d / "b.csv").write_text("changed\n")
        (box.d / "none.txt").write_text("words\n")
    box.cp.end_turn()
    (box.d / "none.txt").write_text("mine\n")
    r = box.undo(2)
    assert r["deleted"] == ["made.txt"] and r["restored"] == ["b.csv"] and r["kept"] == ["none.txt"]


@LINKS
def test_a_file_still_open_elsewhere_keeps_what_was_moved(box, monkeypatch):
    """a.csv's new self is open in another program, so its old words can't come back: the file they were moved to stays."""
    from meshpool_harness import winlock
    box.turn("mv a.csv old.csv && echo new > a.csv")
    monkeypatch.setattr(winlock, "held", lambda p, *a, **k: Path(p) == box.d / "a.csv")
    with pytest.raises(ValueError, match="open in another program"):
        box.cp.revert_to_before(1)
    r = box.cp.revert_to_before(1)                              # the second time it goes on without that file
    assert (box.d / "old.csv").read_text() == FILES["a.csv"] and (box.d / "a.csv").read_text() == "new\n"
    assert r["deleted"] == [] and "old.csv" in r["kept"] and any(n.startswith("old.csv: it may be all there is of a.csv") for n in r["notes"]), r
