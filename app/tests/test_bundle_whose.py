"""F2: two chats at work in one folder at the same time. What the other chat wrote gets into no zip of this one, what this
chat wrote does, and a file that cannot be told is left out and named. The rule is in test_bundle.py (2)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import A, _chat, _model_zip, _put, _zip, _zips, down, save  # noqa: E402,F401
from test_ws09_turns import Turns, idle, wait_for  # noqa: E402

MADE = {"A memo.md": "a", "A plan.md": "p"}
SECRET = "B salary notes.md"


class Desk:
    """Two chats in one folder. B's reply is running while A's reply does its steps."""
    def __init__(self, A, root, sub=""):  # noqa: F811
        self.root, self.n = root, 0
        (root / sub).mkdir(parents=True, exist_ok=True)
        self.a = _chat(A, [("write", MADE, "Done.")], folder=root, title="One")
        self.b = _chat(A, [("hello", {}, "Hi.")], folder=root / sub, title="Two")

    def start(self, s, does):
        s.agent.emit({"type": "tool_start", "id": f"t{self.n}", "name": "bash", "summary": does})
        self.n += 1
        return f"t{self.n - 1}"

    def end(self, s, i, output=""):
        s.agent.emit({"type": "tool_end", "id": i, "name": "bash", "ok": True, "output": output})
        time.sleep(0.25)                             # past the slack between an event and the time of a file

    def step(self, s, does, files, output=""):
        i = self.start(s, does)
        _put(self.root, files)
        self.end(s, i, output)

    def run(self, ask, work, reply="Here."):
        """A's reply to `ask`, with work() while both are at it. Returns A's last zips and event."""
        tb = Turns(self.b, hold=True)
        self.b.send("write my salary notes")
        wait_for(lambda: len(tb.sent) == 1, what="B at work")
        ta = Turns(self.a, hold=False, on_send=lambda n: work(), reply=reply)
        self.a.send(ask)
        wait_for(lambda: len(ta.sent) == 1, what="A at work")
        idle(self.a)
        wait_for(lambda: self.a.view(0)["events"][-1]["type"] in ("checkpoint", "status") or self.a.view(0)["turns"][-1]["done"], what="the checkpoint")
        tb.release()
        idle(self.b)
        zips, ev = _zips(self.a)
        return zips, ev


@pytest.fixture
def desk(A, down, tmp_path):  # noqa: F811
    return Desk(A, tmp_path / "Shared")


def _left(ev):
    return [x["name"] for x in (ev.get("bundle") or {}).get("left_out") or []]


def test_what_the_other_chat_writes_meanwhile_stays_out(desk, save):  # noqa: F811
    zips, ev = desk.run("zip these", lambda: desk.step(desk.b, f"echo x > '{SECRET}'", {SECRET: "secret"}))
    assert _zip(zips[0]["abs"]) == MADE and _left(ev) == []
    for kw in ({}, {"turn": 2}):
        st, r = save(chat=desk.a.id, **kw)
        assert SECRET not in (_zip(r["path"]) if st == 200 else {}), (kw, r)
    assert set(_zip(save(chat=desk.a.id)[1]["path"])) == set(MADE)
    st, r = save(chat=desk.b.id)                     # and the other way round: B's own file, not the zip made for A
    assert st == 200 and set(_zip(r["path"])) == {SECRET} and r["left_out"] == [], r


@pytest.mark.parametrize("b_says", [f"python3 write.py '{SECRET}'", "python3 write.py"])
def test_both_at_work_at_that_moment(desk, save, b_says):  # noqa: F811
    """A's step runs all the while. B's step names the file, or nobody's does: then it is named as left out."""
    def work():
        i = desk.start(desk.a, "sleep 8")
        desk.step(desk.b, b_says, {SECRET: "secret"})
        desk.end(desk.a, i)
    zips, ev = desk.run("zip these", work)
    assert _zip(zips[0]["abs"]) == MADE
    named = [] if SECRET in b_says else [SECRET]
    assert _left(ev) == named
    st, r = save(chat=desk.a.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE)
    assert r["left_out"] == [{"name": n, "why": "shared"} for n in named]


def test_what_this_chat_writes_meanwhile_is_in(desk, save):  # noqa: F811
    """In a step while the other one thinks, and in one that names it while the other's step runs too."""
    def work():
        desk.step(desk.a, "python3 make.py", {"letters/1.md": "1", "tool.py": "x"})
        i = desk.start(desk.b, "sleep 5")
        desk.step(desk.a, "python3 make.py 'A list.md'", {"A list.md": "l"})
        desk.step(desk.a, "python3 more.py", {"A table.csv": "t"}, "Saved A table.csv")
        desk.end(desk.b, i)
    desk.run("write more", work)
    st, r = save(chat=desk.a.id, turn=2)
    assert st == 200 and set(_zip(r["path"])) == {"letters/1.md", "A list.md", "A table.csv"} and r["left_out"] == [], r


def test_reading_the_other_chats_file_does_not_make_it_ours(desk, save):  # noqa: F811
    def work():
        desk.step(desk.b, "python3 write.py", {SECRET: "secret"})
        desk.step(desk.a, f"cat '{SECRET}'", {})
    zips, _ = desk.run("zip these", work)
    assert _zip(zips[0]["abs"]) == MADE and SECRET not in _zip(save(chat=desk.a.id)[1]["path"])


def test_a_zip_of_the_other_chat_is_not_the_replys(desk):
    zips, ev = desk.run("zip these", lambda: desk.step(desk.b, "zip b.zip x.md", {"x.md": "x"}) or _b_zip(desk))
    assert [z["name"] for z in zips if z["path"] in {x["path"] for x in ev["bundle"]["zips"]}] == ["One.zip"], ev
    assert _zip(desk.root / "One.zip") == MADE


def _b_zip(desk):
    i = desk.start(desk.b, "zip b.zip x.md")
    _model_zip("b.zip", ["x.md"])(desk.root)
    desk.end(desk.b, i)


def test_the_models_zip_with_the_other_chats_file_in_it_is_named(desk):
    def work():
        desk.step(desk.b, f"echo > '{SECRET}'", {SECRET: "secret"})
        i = desk.start(desk.a, "zip -r all.zip .")
        _model_zip("all.zip", [*MADE, SECRET])(desk.root)
        desk.end(desk.a, i)
    _, ev = desk.run("zip these", work)
    assert ev["bundle"]["zips"][0]["other"] == [SECRET], ev


def test_when_nothing_is_clear_it_is_said_and_no_chat_takes_the_others_name(desk, save, A):  # noqa: F811
    A.write_meta(desk.a.id, title="zip these", renamed=False)

    def work():
        i, k = desk.start(desk.a, "sleep 8"), desk.start(desk.b, "python3 write.py")
        _put(desk.root, {"Salary report.md": "secret"})
        desk.end(desk.b, k)
        desk.end(desk.a, i)
    desk.run("go on", work)
    st, r = save(chat=desk.a.id, turn=2)
    assert st == 400 and "Salary report.md" in r["error"] and r["error"].endswith("card."), r
    ev = {"type": "files", "files": [], "shared": {"ours": [], "theirs": ["B.md"], "unsure": ["C.md"]}}
    from meshpool_harness.ui import bundle_whose as BW
    assert BW.strangers([ev], [{"changed": [{"path": "D.md", "ambiguous": True}, {"path": "E.md"}]}]) == {"B.md", "C.md", "D.md"}
    evs = A.LIVE[desk.a.id].events
    evs.append(ev)
    _put(desk.root, {"B.md": "x"})
    assert "B" not in (desk.a._retitle([{"n": 9, "changed": [{"path": "B.md", "status": "added"}]}]) or "")


def test_a_chat_in_a_folder_inside_counts_too(A, down, tmp_path):  # noqa: F811
    d = Desk(A, tmp_path / "Shared", "sub")
    zips, _ = d.run("zip these", lambda: d.step(d.b, "echo > notes.md", {"sub/notes.md": "secret"}))
    assert _zip(zips[0]["abs"]) == MADE


def test_an_unclear_file_with_no_step_at_all_stays_out(desk):
    zips, ev = desk.run("zip these", lambda: _put(desk.root, {SECRET: "secret"}))
    assert _zip(zips[0]["abs"]) == MADE and _left(ev) == [SECRET]


def test_a_record_from_before_is_read_by_undos_mark(A, save):  # noqa: F811
    s = _chat(A, [("write", MADE, "Done.")])
    _put(s.workdir, {SECRET: "secret"})
    s.emit({"type": "user", "text": "go on"})
    s.emit({"type": "files", "files": [{"path": SECRET, "name": SECRET, "inside": True, "new": True, "abs": str(Path(s.workdir) / SECRET)}]})
    s.emit({"type": "checkpoint", "turns": [{"n": 2, "changed": [{"path": SECRET, "status": "added", "ambiguous": True}]}]})
    st, r = save(chat=s.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE) and r["left_out"] == [{"name": SECRET, "why": "shared"}]
