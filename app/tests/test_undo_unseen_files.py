"""Undo and the files it could not see when the turn began: only in the cloud, or closed to meshpool. One rule: such a file
is followed by what it is (device, inode), not by its name, so wherever a turn moved it, Undo takes it back first and then
restores the texts. Every case of the second and third look, in both ways of recording. Simulated: no Mac, no cloud."""
import os
import random
import shutil
import unicodedata

import pytest
from test_mac_review_two import OLD, CaselessDisk, both, put, shut  # noqa: F401  (fixture)

from meshpool_harness import checkpoints as CP
from meshpool_harness import fsnames

NFC, NFD = "\u00e9.txt", unicodedata.normalize("NFD", "\u00e9.txt")


def tree(r):
    return {str(p.relative_to(r)): p.read_text() for p in sorted(r.rglob("*")) if p.is_file()}


class Case:
    def __init__(self, tmp, mode, away, closed):
        self.r, self.tmp, self.mode, self.away, self.closed = tmp / "Disk" / "p", tmp, mode, away, closed
        self.r.mkdir(parents=True)
        self.c = CP.Checkpoints(str(self.r), tmp / "cp", mode=mode, shared=tmp / "sh")
        self.n = 0

    def seen(self, name, text):
        p = put(self.r / name, text)
        self.n += 1
        os.utime(p, (OLD + self.n, OLD + self.n))
        return p

    def cloud(self, name="plan.txt", text="THE PLAN"):
        self.away.add(self.seen(name, text).stat().st_ino)

    def shut(self, name, text, folder=False):
        p = self.seen(name, text)
        self.closed.add((p.parent if folder else p).stat().st_ino)

    def opened(self):
        self.away.clear()
        self.closed.clear()

    def mv(self, a, b, opened=True):
        def go():
            if opened:
                self.opened()
            os.replace(self.r / a, self.r / b)
        return go

    def write(self, name, text="agent"):
        return lambda: (self.r / name).write_text(text)

    def make(self, n, text="agent"):
        for i in range(n):
            (self.r / f"out{i % 4}").mkdir(exist_ok=True)
            (self.r / f"out{i % 4}/new{i}.txt").write_text(text)

    def turn(self, *steps):
        """A step is a function, or (path, function) for the file tool."""
        self.c.begin_turn("t")
        for s in steps:
            tool, args, f = ("write_file", {"path": s[0]}, s[1]) if isinstance(s, tuple) else ("bash", {"command": "x"}, s)
            if self.mode == "journal":
                with self.c.tool(tool, args):
                    f()
            else:
                f()
        self.c.end_turn()

    def undo(self, turn=1):
        dry = self.c.revert_to_before(turn, dry=True)
        res = self.c.revert_to_before(turn)
        assert sorted(dry["restore"]) == sorted(res["restored"]) and sorted(dry["delete"]) == sorted(res["deleted"])
        self.opened()
        return res


@pytest.fixture
def case(tmp_path, monkeypatch, shut, mode):  # noqa: F811
    away = set()
    monkeypatch.setattr(fsnames, "online_only", lambda st: st.st_ino in away)
    return Case(tmp_path, mode, away, shut)


@pytest.fixture
def mac(case, monkeypatch):
    CaselessDisk(case.tmp / "Disk").put_in(monkeypatch)
    monkeypatch.setattr(fsnames, "CASELESS", True)
    monkeypatch.setattr(CP.Checkpoints, "_case_insensitive", lambda self: True)
    return case


def swap(k, opened):
    def go():
        if opened:
            k.opened()
        os.rename(k.r / "plan.txt", k.r / "t")
        os.rename(k.r / "q.txt", k.r / "plan.txt")
        os.rename(k.r / "t", k.r / "q.txt")
    return go


def linked(k):
    k.opened()
    for n in ("b.txt", "c.txt"):
        os.link(k.r / "plan.txt", k.r / n)
    os.unlink(k.r / "plan.txt")


def folder_gone(k, then=None):
    k.opened()
    os.replace(k.r / "D/plan.txt", k.r / "b.txt")
    os.rmdir(k.r / "D")
    if then:
        (k.r / "D").write_text(then)


def two(k):
    k.cloud()
    k.seen("seen.txt", "older")


# name: (what is there, the turns); Undo gives back exactly what was there, and says nothing
BACK = {
    "read and renamed": (Case.cloud, lambda k: [[k.mv("plan.txt", "p2.txt")]]),
    "renamed, not opened": (Case.cloud, lambda k: [[k.mv("plan.txt", "p2.txt", False)]]),
    "onto a seen file": (two, lambda k: [[k.mv("plan.txt", "seen.txt")]]),
    "onto a seen file, not opened": (two, lambda k: [[k.mv("plan.txt", "seen.txt", False)]]),
    "closed file onto a seen one": (lambda k: (k.shut("k", "KK"), k.seen("seen.txt", "older")), lambda k: [[k.mv("k", "seen.txt")]]),
    "closed file onto a seen one, stays closed": (lambda k: (k.shut("k", "KK"), k.seen("seen.txt", "older")),
                                                  lambda k: [[k.mv("k", "seen.txt", False)]]),
    "onto a file its tool edited": (two, lambda k: [[("seen.txt", k.write("seen.txt")), k.mv("plan.txt", "seen.txt")]]),
    "onto a file its tool made": (Case.cloud, lambda k: [[("n.txt", k.write("n.txt")), k.mv("plan.txt", "n.txt")]]),
    "onto a file its tool made, not opened": (Case.cloud, lambda k: [[("n.txt", k.write("n.txt")), k.mv("plan.txt", "n.txt", False)]]),
    "onto a file an earlier turn edited": (two, lambda k: [[k.write("seen.txt")], [k.mv("plan.txt", "seen.txt")]]),
    "onto a file an earlier turn edited, not opened": (two, lambda k: [[k.write("seen.txt")], [k.mv("plan.txt", "seen.txt", False)]]),
    "renamed in two turns": (Case.cloud, lambda k: [[k.mv("plan.txt", "b.txt")], [k.mv("b.txt", "c.txt")]]),
    "old name taken by the agent": (Case.cloud, lambda k: [[lambda: (k.mv("plan.txt", "b.txt")(), k.write("plan.txt")())]]),
    "folder gone": (lambda k: (k.cloud("D/plan.txt"), k.seen("a", "1")), lambda k: [[lambda: folder_gone(k)]]),
    "folder gone and a file has its name": (lambda k: (k.cloud("D/plan.txt"), k.seen("a", "1")), lambda k: [[lambda: folder_gone(k, "x")]]),
    "hard links, old name removed": (Case.cloud, lambda k: [[lambda: linked(k)]]),
    "two swap names": (lambda k: (k.cloud(), k.cloud("q.txt", "QQ")), lambda k: [[swap(k, True)]]),
    "two swap names, not opened": (lambda k: (k.cloud(), k.cloud("q.txt", "QQ")), lambda k: [[swap(k, False)]]),
    "a chain, not opened": (lambda k: (k.cloud(), k.cloud("q.txt", "QQ"), k.cloud("s.txt", "SS")), lambda k: [
        [k.mv("s.txt", "u.txt", False), k.mv("q.txt", "s.txt", False), k.mv("plan.txt", "q.txt", False)]]),
    "renamed and 20 made": (Case.cloud, lambda k: [[lambda: (k.mv("plan.txt", "b.txt")(), k.make(20))]]),
    "renamed, not opened, and 3 made": (Case.cloud, lambda k: [[lambda: (k.mv("plan.txt", "b.txt", False)(), k.make(3))]]),
    "folder renamed": (lambda k: (k.seen("D/x", "1"), k.cloud("D/plan.txt")), lambda k: [[k.mv("D", "E")]]),
    "folder renamed, not opened": (lambda k: (k.seen("D/x", "1"), k.cloud("D/plan.txt")), lambda k: [[k.mv("D", "E", False)]]),
    "nothing unseen": (lambda k: k.seen("a", "1"), lambda k: [[lambda: (k.make(20), k.write("a")())]]),
    "closed folder left alone": (lambda k: (k.seen("a", "1"), k.shut("c/f", "2", True)), lambda k: [[lambda: (k.make(20), k.write("a")())]]),
    "closed file left alone": (lambda k: (k.seen("a", "1"), k.shut("k", "2")), lambda k: [[lambda: (k.make(20), k.write("a")())]]),
    "left alone": (Case.cloud, lambda k: [[lambda: k.make(20)]]),
    "only read": (Case.cloud, lambda k: [[lambda: (k.opened(), k.make(20))]]),
}


@both
@pytest.mark.parametrize("name", BACK)
def test_undo_gives_back_exactly_what_was_there(case, mode, name):
    there, turns = BACK[name]
    there(case)
    before, dirs = tree_all(case), sorted(p for p in case.r.rglob("*") if p.is_dir())
    for steps in turns(case):
        case.turn(*steps)
    res = case.undo()
    assert tree(case.r) == before and not res["kept"] and not res.get("notes")
    assert sorted(p for p in case.r.rglob("*") if p.is_dir()) == dirs


def tree_all(k):
    """What is there, closed files included."""
    held = set(k.closed)
    k.closed.clear()
    out = tree(k.r)
    k.closed.update(held)
    return out


@both
def test_two_turns_are_undone_one_by_one(case, mode):
    case.cloud()
    before = tree(case.r)
    case.turn(case.mv("plan.txt", "b.txt"))
    case.turn(case.mv("b.txt", "c.txt"))
    case.undo(2)
    assert tree(case.r) == {"b.txt": "THE PLAN"}
    case.undo(1)
    assert tree(case.r) == before


@both
@pytest.mark.parametrize("opened", [True, False])
def test_a_name_the_person_took_keeps_the_file_where_it_is(case, mode, opened):
    case.cloud()
    case.turn(case.mv("plan.txt", "b.txt", opened))
    (case.r / "plan.txt").write_text("a new one")
    res = case.undo()
    assert tree(case.r) == {"b.txt": "THE PLAN", "plan.txt": "a new one"} and not res["deleted"]
    assert any(n.startswith("b.txt: it is your own plan.txt, and that name is taken now") for n in res["notes"])


@both
def test_a_moved_file_the_person_edited_goes_back_with_the_edit(case, mode):
    case.cloud()
    case.turn(case.mv("plan.txt", "b.txt"))
    (case.r / "b.txt").write_text("the person's")
    case.undo()
    assert "the person's" in tree(case.r).values()


@both
def test_new_files_stay_with_a_note_when_the_unseen_file_is_gone(case, mode):
    """Deleted, and its inode number given to a new file: no new file is taken for it, and none is removed."""
    case.cloud()
    case.turn(lambda: (case.opened(), os.unlink(case.r / "plan.txt"), case.make(5, "agentxxx")))
    res = case.undo()
    assert len(tree(case.r)) == 5 and set(tree(case.r).values()) == {"agentxxx"} and not res["deleted"]
    assert len(res["notes"]) == 6


@both
def test_an_edited_cloud_file_is_said_and_the_new_files_go(case, mode):
    case.cloud()
    case.turn(lambda: (case.opened(), case.write("plan.txt")(), case.make(20)))
    res = case.undo()
    assert tree(case.r) == {"plan.txt": "agent"} and len(res["deleted"]) == 20 and "only in the cloud" in res["notes"][0]


@both
def test_what_may_be_the_persons_stays_and_the_earlier_version_is_put_beside_it(case, mode):
    """Copied, or out of a closed folder: not to be followed, so both texts are kept, under a name nobody has."""
    case.shut("c/f.txt", "CLOSED", True)
    case.seen("seen.txt", "older")
    case.seen("seen (earlier version).txt", "taken")
    case.turn(case.mv("c/f.txt", "seen.txt"))
    res = case.undo()
    assert tree(case.r) == {"seen.txt": "CLOSED", "seen (earlier version).txt": "taken", "seen (earlier version 2).txt": "older"}
    assert "put beside it" in res["notes"][0]


@both
def test_a_closed_folder_or_log_that_is_written_to_keeps_no_new_file(case, mode):
    case.shut("pg/f", "1", True)
    case.shut("s.log", "2")

    def act():
        held = set(case.closed)
        case.closed.clear()
        (case.r / "pg/wal").write_text("x")
        (case.r / "s.log").write_text("line")
        case.closed.update(held)
        case.make(20)
    case.turn(act)
    res = case.undo()
    assert len(res["deleted"]) == 20 and tree(case.r) == {"pg/f": "1", "pg/wal": "x", "s.log": "line"}


# ---------------------------------------------------------------- a disk that ignores case (simulated)
MAC = {
    "case": (Case.cloud, "plan.txt", "Plan.txt"),
    "accents": (lambda k: k.cloud(NFC), NFC, NFD),
    "folder": (lambda k: k.cloud("Docs/plan.txt"), "Docs", "docs"),
}


@both
@pytest.mark.parametrize("opened", [True, False])
@pytest.mark.parametrize("name", MAC)
def test_simulated_a_cloud_file_whose_name_changed_only_in_case_or_accents(mac, mode, name, opened):
    there, old, new = MAC[name]
    there(mac)
    before = tree(mac.r)
    mac.turn(mac.mv(old, new, opened))
    assert tree(mac.r) != before
    res = mac.undo()
    assert tree(mac.r) == before and not res["kept"] and not res.get("notes")


@both
def test_simulated_a_deleted_file_comes_back_under_the_name_a_cloud_file_leaves(mac, mode):
    mac.cloud("b", "B")
    mac.seen("a.txt", "A")
    before = tree(mac.r)
    mac.turn(lambda: os.unlink(mac.r / "a.txt"), mac.mv("b", "A.txt", False))
    res = mac.undo()
    assert tree(mac.r) == before and not res["kept"]


# ---------------------------------------------------------------- any order of steps
NAMES = ["a.txt", "A.txt", "b", "d/x", "d/y", "D/x", "e/f/g", NFC, NFD, "z"]


def steps_at_random(k, rnd, cloud):
    """One step a program could take. No cloud file's text is written over or deleted: that text nobody has."""
    r, files = k.r, [p for p in sorted(k.r.rglob("*")) if p.is_file()]
    op, to = rnd.choice("wmmmmdsoRc"), r / rnd.choice(NAMES)
    if not files:
        return
    f, g = rnd.choice(files), rnd.choice(files)

    def ino(p):
        return os.lstat(p).st_ino if os.path.lexists(p) else None
    if op in "wmc" and ino(to) in cloud and (op != "m" or ino(to) != ino(f)) or op in "cd" and ino(f) in cloud:
        return
    try:
        if op in "wmc":
            to.parent.mkdir(parents=True, exist_ok=True)
        if op == "w":
            to.write_text(str(rnd.random()))
        elif op == "m":
            os.rename(f, to)
        elif op == "c":
            shutil.copy2(f, to)
        elif op == "d":
            f.unlink()
        elif op == "s" and f != g:
            os.rename(f, r / "tmp")
            os.rename(g, f)
            os.rename(r / "tmp", g)
        elif op == "o":
            k.away.discard(ino(f))
        elif op == "R":
            os.rename(r / rnd.choice(["d", "D", "e"]), r / rnd.choice(["d2", "D", "d"]))
    except (OSError, shutil.SameFileError):
        pass


@pytest.mark.parametrize("disk", ["linux", "mac, simulated"])
def test_any_order_of_steps_is_undone_exactly(tmp_path, monkeypatch, disk):
    away = set()
    monkeypatch.setattr(fsnames, "online_only", lambda st: st.st_ino in away)
    if disk != "linux":
        CaselessDisk(tmp_path).put_in(monkeypatch)
        monkeypatch.setattr(fsnames, "CASELESS", True)
        monkeypatch.setattr(CP.Checkpoints, "_case_insensitive", lambda self: True)
    wrong = []
    for seed in range(80):
        rnd = random.Random(seed)
        away.clear()
        k = Case(tmp_path / str(seed), rnd.choice(["scan", "journal"]), away, set())
        for n in rnd.sample(NAMES, 6):
            if not os.path.lexists(k.r / n):
                k.seen(n, n + "!" * k.n)
                if rnd.random() < .5:
                    away.add(os.lstat(k.r / n).st_ino)
        cloud, before = set(away), tree(k.r)
        for _ in range(rnd.randrange(1, 4)):
            k.turn(*[lambda: steps_at_random(k, rnd, cloud)] * rnd.randrange(1, 5))     # noqa: B023
        for n in range(len(k.c.turns()), 0, -1) if rnd.random() < .4 else [1]:
            k.c.revert_to_before(n)
        if tree(k.r) != before:
            wrong.append(seed)
    assert not wrong


@both
def test_moves_are_followed_after_a_crash_in_the_middle_of_a_turn(case, mode):
    """The next start books what the turn that never ended did; the identities are kept with the turn."""
    two(case)
    before = tree(case.r)
    case.c.begin_turn("t")
    if mode == "journal":
        with case.c.tool("bash", {"command": "x"}):
            case.mv("plan.txt", "seen.txt", False)()
    else:
        case.mv("plan.txt", "seen.txt", False)()
    case.c = CP.Checkpoints(str(case.r), case.tmp / "cp", mode=mode, shared=case.tmp / "sh")
    case.c.end_turn()
    case.undo(1)
    assert tree(case.r) == before


# ---------------------------------------------------------------- a moved file another program holds (Windows)
def locked(monkeypatch, name):
    real, on = os.rename, [True]

    def rename(a, b, **k):
        if on[0] and os.path.basename(a) == name:
            raise PermissionError(13, "Permission denied", str(a))
        return real(a, b, **k)
    monkeypatch.setattr(os, "rename", rename)
    return on


@both
def test_a_moved_file_that_is_held_goes_back_with_the_second_undo(case, mode, monkeypatch):
    two(case)
    case.seen("notes.md", "old")
    before = tree(case.r)
    case.turn(case.mv("plan.txt", "seen.txt", False), case.write("notes.md"))
    on = locked(monkeypatch, "seen.txt")
    with pytest.raises(ValueError, match="Not undone: seen.txt"):
        case.c.revert_to_before(1)
    assert (case.r / "seen.txt").read_text() == "THE PLAN" and (case.r / "notes.md").read_text() == "old"
    on[0] = False
    res = case.undo()
    assert tree(case.r) == before and not res["kept"]


@both
def test_a_moved_file_that_stays_held_is_followed_by_the_undo_of_an_older_turn(case, mode, monkeypatch):
    two(case)
    before = tree(case.r)
    case.turn(case.write("a.txt"))
    case.turn(case.mv("plan.txt", "seen.txt", False))
    on = locked(monkeypatch, "seen.txt")
    with pytest.raises(ValueError):
        case.c.revert_to_before(2)
    res = case.c.revert_to_before(2)
    assert res["kept"] == ["seen.txt"] and len(case.c.turns()) == 1
    on[0] = False
    case.undo(1)
    assert tree(case.r) == before


@both
def test_an_undo_cut_short_puts_one_earlier_version_beside_a_file(case, mode, monkeypatch):
    case.shut("c/f.txt", "CLOSED", True)
    case.cloud("q.txt", "Q")
    case.seen("seen.txt", "older")
    case.turn(case.mv("q.txt", "r.txt", False), case.mv("c/f.txt", "seen.txt"))
    on = locked(monkeypatch, "r.txt")
    with pytest.raises(ValueError):
        case.c.revert_to_before(1)
    on[0] = False
    case.undo()
    assert tree(case.r) == {"q.txt": "Q", "seen.txt": "CLOSED", "seen (earlier version).txt": "older"}
