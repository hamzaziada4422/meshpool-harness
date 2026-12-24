"""F2: whose is a new file, in a folder that is not the chat's alone? What another chat, a program it left running or the
person saved gets into no zip of this chat, what this chat wrote does, and a file that cannot be told is left out and
named, with a click to include it. The rule is in test_bundle.py (2)."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_bundle_chat import A, _chat, _model_zip, _put, _step, _zip, _zips, down, save  # noqa: E402,F401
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
        desk.step(desk.a, "python3 make.py letters/1.md tool.py", {"letters/1.md": "1", "tool.py": "x"})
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
    assert st == 200 and r == {"ok": False, "left_out": [{"name": "Salary report.md", "why": "shared"}]}, "nothing is saved, the file is named"
    st, r = save(chat=desk.a.id, turn=2, unsure=True)
    assert st == 200 and set(_zip(r["path"])) == {"Salary report.md"} and r["left_out"] == []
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


# ------------------------------------------------------------------------------- a program that another chat left running
@pytest.mark.parametrize("tool,does", [
    ("bash_start", "python3 long.py"), ("bash_start", f"sleep 9; echo secret > '{SECRET}'"),
    ("bash", f"nohup sh -c \"sleep 9; echo secret > '{SECRET}'\" >/dev/null 2>&1 &"), ("shell", "python3 long.py &"),
    ("bash", "python3 starts_another.py")])
@pytest.mark.parametrize("b_ended", [True, False])
@pytest.mark.parametrize("b_closed", [False, True])
def test_a_program_the_other_chat_left_running(desk, save, A, tool, does, b_ended, b_closed):  # noqa: F811
    def b_starts(n=0):
        desk.b.agent.emit({"type": "tool_start", "id": "bg", "name": tool, "summary": does})
        desk.b.agent.emit({"type": "tool_end", "id": "bg", "name": tool, "ok": True, "output": "started"})
    if b_closed and not b_ended:
        pytest.skip("a chat at work is not closed")
    tb = Turns(desk.b, hold=not b_ended, on_send=b_starts)
    desk.b.send("start the salary job")
    wait_for(lambda: len(tb.sent) == 1, what="B")
    if b_ended:
        idle(desk.b)
    if b_closed:
        A.LIVE.pop(desk.b.id)
    time.sleep(0.3)

    def work(n):
        i = desk.start(desk.a, "sleep 12; echo hi")
        _put(desk.root, {SECRET: "secret"})
        desk.end(desk.a, i)
    ta = Turns(desk.a, hold=False, on_send=work, reply="The zip is below.")
    desk.a.send("zip these")
    wait_for(lambda: len(ta.sent) == 1, what="A")
    idle(desk.a)
    tb.release()
    zips, ev = _zips(desk.a)
    assert _zip(zips[0]["abs"]) == MADE
    named = SECRET in does and not b_closed          # B's own step says that it is B's
    assert _left(ev) == ([] if named else [SECRET])
    st, r = save(chat=desk.a.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE) and [x["name"] for x in r["left_out"]] == _left(ev)


def test_what_this_chats_own_program_writes_later_is_this_chats(desk, save):  # noqa: F811
    def starts(n):
        i = desk.start(desk.a, "nohup python3 make.py 'A table.csv' &")
        desk.end(desk.a, i)
    for ask, does in (("make the table", starts), ("go on", lambda n: desk.end(desk.a, desk.start(desk.a, "sleep 5"), _put(desk.root, {"A table.csv": "1"}) or ""))):
        t = Turns(desk.a, hold=False, on_send=does)
        desk.a.send(ask)
        wait_for(lambda t=t: len(t.sent) == 1, what="A")
        idle(desk.a)
    st, r = save(chat=desk.a.id)
    assert st == 200 and set(_zip(r["path"])) == {*MADE, "A table.csv"} and r["left_out"] == [], r


# ------------------------------------------------------------------------------------------ one chat, and the person saves
def _alone(A, root, ask, steps, reply="The zip is below.", tool="bash"):  # noqa: F811
    """One chat in the person's folder. steps: (command, files that appear while it runs)."""
    _put(root, {"budget.csv": "old"})
    s = _chat(A, [("write", MADE, "Done.")], folder=root, title="One")

    def work(n):
        for k, (does, files) in enumerate(steps):
            s.agent.emit({"type": "tool_start", "id": f"p{k}", "name": tool, "summary": does})
            _put(root, files)
            s.agent.emit({"type": "tool_end", "id": f"p{k}", "name": tool, "ok": True, "output": ""})
            time.sleep(0.25)
    t = Turns(s, hold=False, on_send=work, reply=reply)
    s.send(ask)
    wait_for(lambda: len(t.sent) == 1, what="the turn")
    idle(s)
    if tool == "bash":                               # a write tool books its file itself: this stand-in for one leaves no record
        wait_for(lambda: sum(e["type"] == "checkpoint" for e in s.view(0)["events"]) == 2, what="the checkpoint")
    return s


PRIVATE = {"salaries.csv": "Sara,900", "budget.csv": "new private numbers"}


@pytest.mark.parametrize("does", ["sleep 5; echo ok", "ls -la", "cat budget.csv; cat salaries.csv; sleep 2", "python3 check.py",
                                  "python3 - <<'X'\nimport pandas as pd\nprint(pd.read_csv('budget.csv'), open('salaries.csv').read())\nX",
                                  "echo x > old-salaries.csv; cp a 'my budget.csv'", "cp x archive/salaries.csv; cp x archive/budget.csv"])
def test_what_the_person_saves_meanwhile_is_not_the_chats(A, save, tmp_path, does):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "zip these", [(does, PRIVATE)])
    zips, ev = _zips(s)
    assert _zip(zips[0]["abs"]) == MADE and set(_left(ev)) == set(PRIVATE)
    st, r = save(chat=s.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE)
    assert {(x["name"], x["why"]) for x in r["left_out"]} == {(n, "unsure") for n in PRIVATE}
    st, r = save(chat=s.id, unsure=True)             # "Download with them"
    assert st == 200 and set(_zip(r["path"])) == {*MADE, *PRIVATE} and r["left_out"] == []


def test_the_chat_is_not_named_after_the_persons_file(A, tmp_path):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "go on", [("sleep 5", {"Salaries 2027.xlsx": "x"})])
    A.write_meta(s.id, title="go on", renamed=False)
    assert "Salaries" not in (s._retitle([{"n": 2, "changed": [{"path": "Salaries 2027.xlsx", "status": "added"}]}]) or "")


@pytest.mark.parametrize("does,files", [
    ("python3 - <<'X'\nfor n in ['Sara', 'Omar']:\n    save(f'{n}.md')\nX", ["Sara.md", "Omar.md"]),
    ("python3 - <<'X'\nfor r in rows: save(f\"Offer for {r['who']}.md\")\nX", ["Offer for Sara Ali.md", "Offer for \u0639\u0645\u0631.md"]),
    ("for i in 1 2; do echo x > Chapter-$i.md; done", ["Chapter-1.md", "Chapter-2.md"]),
    ("python3 - <<'X'\nout = Path('letters')\nfor n in people: (out / (n + '.md')).write_text('x')\nX", ["letters/Sara.md", "letters/Omar.md"]),
    ("python3 - <<'X'\nimport pandas as pd\nd = pd.read_csv('budget.csv'); d.to_csv('budget.csv')\nX", ["budget.csv"]),
    ("sed -i s/old/new/ budget.csv", ["budget.csv"]), ("python3 fix.py 2>&1 | tee ./out/log.md", ["out/log.md"]),
    ('sh -c "echo hi > notes.md"', ["notes.md"]), ("OUT=x; echo > $OUT/a.md", ["x/a.md"])])
def test_what_a_step_says_it_makes_is_the_chats(A, save, tmp_path, does, files):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "go on", [(does, dict.fromkeys(files, "x"))])
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and r["left_out"] == [] and set(_zip(r["path"])) == set(files), r


def test_a_script_says_what_it_makes_even_when_it_is_gone_again(A, save, tmp_path):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "go on", [
        ("cat > mk.py <<'X'\nsave('Budget 1.md')\nX", {}), ("python3 mk.py && rm mk.py", {"Budget 1.md": "x"}),
        ("python3 on_disk.py", {"on_disk.py": "save('Budget 2.md')", "Budget 2.md": "x"})])
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and set(_zip(r["path"])) == {"Budget 1.md", "Budget 2.md"}, r


def test_a_tool_that_takes_the_name_makes_it_the_chats_also_when_it_is_saved_again(A, save, tmp_path):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "go on", [("Report.md", {"Report.md": "x"}), ("other/budget.csv", {"Report.md": "xy", "budget.csv": "p"})],
               tool="write_file")
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and set(_zip(r["path"])) == {"Report.md"} and r["left_out"] == [{"name": "budget.csv", "why": "unsure"}]


def test_in_a_folder_of_its_own_nothing_is_asked_about(A, save):  # noqa: F811
    """meshpool made the folder for this chat: a loop that names nothing still makes the chat's files."""
    from meshpool_harness import project_store as PS
    root = Path(PS.new_scratch())
    s = _alone(A, root, "go on", [("python3 letters.py", {"Sara.md": "x", "Omar.md": "x"})])
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and set(_zip(r["path"])) == {"Sara.md", "Omar.md"} and r["left_out"] == []


def test_the_models_zip_of_a_file_that_is_not_certain_does_not_accuse(A, tmp_path):  # noqa: F811
    root = tmp_path / "Mine"

    def zips(*a):
        _model_zip("all.zip", [*MADE, "salaries.csv", "budget.csv"])(root)
    _put(root, {"other.md": "o"})
    s = _alone(A, root, "go on", [("python3 letters.py", {"salaries.csv": "x"})])
    t = Turns(s, hold=False, on_send=lambda n: _step(s, zips), reply="It is in all.zip.")
    s.send("zip it all")
    wait_for(lambda: len(t.sent) == 1, what="the turn")
    idle(s)
    z = _zips(s)[1]["bundle"]["zips"][0]
    assert z["maybe"] == ["salaries.csv"] and z["other"] == ["budget.csv"], z


# --------------------------------------------------------------------------------------- two chats of one project
def _project(A, d):  # noqa: F811
    from meshpool_harness import project_store as PS
    pid = PS.create("Bakery")["id"]
    for s in (d.a, d.b):
        A.write_meta(s.id, project_id=pid)
    return pid


@pytest.mark.parametrize("a_does,b_does,inside", [
    ("python3 mk1.py Budget.md", "python3 mk2.py Menu.md", {"Budget.md", "Menu.md"}),
    ("python3 mk.py Budget.md Menu.md", "python3 mk.py Budget.md Menu.md", {"Budget.md", "Menu.md"}),
    ("sleep 8", "python3 write.py", set())])
def test_a_file_of_either_chat_of_a_project_is_the_projects(A, desk, save, a_does, b_does, inside):  # noqa: F811
    pid = _project(A, desk)

    def work():
        i, k = desk.start(desk.a, a_does), desk.start(desk.b, b_does)
        _put(desk.root, {"Budget.md": "x", "Menu.md": "y"})
        desk.end(desk.b, k)
        desk.end(desk.a, i)
    desk.run("go on", work)
    st, r = save(project=pid)
    names = [n.split("/")[-1] for n in _zip(r["path"])]
    assert st == 200 and sorted(names) == sorted([*MADE, *inside]), r
    assert sorted(x["name"] for x in r["left_out"]) == sorted({"Budget.md", "Menu.md"} - inside), "a name twice, or missing"
    st, r = save(project=pid, unsure=True)
    assert sorted(n.split("/")[-1] for n in _zip(r["path"])) == sorted([*MADE, "Budget.md", "Menu.md"]) and r["left_out"] == []


def test_a_file_of_a_chat_outside_the_project_is_not_the_projects(A, desk, save):  # noqa: F811
    pid = _project(A, desk)
    A.write_meta(desk.b.id, project_id="")

    def work():
        i, k = desk.start(desk.a, "python3 mk.py Budget.md"), desk.start(desk.b, "python3 mk.py Budget.md")
        _put(desk.root, {"Budget.md": "x"})
        desk.end(desk.b, k)
        desk.end(desk.a, i)
    desk.run("go on", work)
    st, r = save(project=pid)
    assert {n.split("/")[-1] for n in _zip(r["path"])} == set(MADE) and r["left_out"] == [{"name": "Budget.md", "why": "shared"}]
