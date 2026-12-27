"""F2, before 0.0.53: three faults a review found in how a reply's files are told from the person's (ui/bundle_steps.py).

1. A long unbroken text in a command (a picture inside a page) kept the whole app still at the end of the reply.
2. A file that a step only read, or was given, went into the zip as the chat's when the person saved it meanwhile. A file
   from before the reply is the chat's only when a step surely writes it; in doubt it is left out and named.
3. A command that had ended (exec_command, bash_start) counted as running for good."""
from __future__ import annotations

import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
from test_bundle_whose import MADE, A, _alone, _chat, _put, _zip, _zips, down, save  # noqa: E402,F401
from test_ws09_turns import Turns, idle, wait_for  # noqa: E402

from meshpool_harness.core import tools as T  # noqa: E402
from meshpool_harness.ui import bundle_steps as BS  # noqa: E402

N = 300_000


class Chat:
    def __init__(self, root, ws=None):
        self.workdir, self.agent, self.id = str(root), type("Agent", (), {"messages": [], "ws": ws})(), "c"


def _events(*steps):
    """steps: (name, summary, output). One second each, one second apart."""
    evs, t = [{"type": "user", "text": "go", "t": 1.0}], 10.0
    for i, (name, does, out) in enumerate(steps):
        evs += [{"type": "tool_start", "id": str(i), "name": name, "summary": does, "t": t},
                {"type": "tool_end", "id": str(i), "name": name, "ok": True, "output": out, "t": t + 1}]
        t += 2
    return evs


# ------------------------------------------------------------------------------------------------------- 1. the time
LONG = {"unbroken": "iVBORw0KGgo", "double quotes": '"', "single quotes": "'", "backslash quotes": '\\"', "dollars": "$", "open braces": "{",
        "closed braces": "{}", "quoted braces": '"{"}', "a brace in each quote": '"{x', "dollar brackets": "$(", "dots": ".", "endings": ".py",
        "quoted endings": '"a.md', "arrows": ">", "arrow words": ">a", "blanks": " ", "commas": ", ", "brackets": "save(", "percents": "%0",
        "the name": "budget.csv ", "the name in a folder": "x/budget.csv ", "the name in quotes": "'budget.csv',", "a variable": "x='budget.csv';",
        "built names": '"Invoice {n}.md" ', "bare built names": "{n}.md`", "shell names": "a$b.md ", "scripts": "x.py ", "equals": "a=", "slashes": "a/"}


@pytest.mark.parametrize("what", LONG)
@pytest.mark.parametrize("head", ["cat > page.html <<'X'\n", "echo "])
def test_the_time_grows_with_the_length_only(tmp_path, what, head):
    text = head + (LONG[what] * (N // len(LONG[what]) + 1))[:N] + " budget.csv"
    files = [tmp_path / n for n in ("budget.csv", "Invoice 7.md", "page.html", "a.md")]
    t = time.process_time()
    s = BS.steps_of(Chat(tmp_path), _events(("bash", text, "ok")))[0]
    for p in files:
        BS.names(s, p), BS.pattern(s, p.name), BS.writes(s, p, p.name), BS.folder(s["text"], "out/" + p.name, {"out"})
    assert time.process_time() - t < 1.5, what


def test_one_long_line_does_not_make_a_name_match_slowly():
    t = time.process_time()
    assert not BS._fits(["", "a", "a", "a", "a", "a", "b.md"], "a" * 250 + ".md")
    assert BS._fits(["Invoice ", " of ", ".docx"], "out/Invoice 3 of May.docx") and not BS._fits(["Invoice ", ".docx"], "Invoice a/b.docx")
    assert time.process_time() - t < 0.2


def test_a_picture_inside_a_page_does_not_hold_up_the_end_of_a_reply(A, tmp_path, monkeypatch):  # noqa: F811
    from meshpool_harness.ui import bundle_api as BA
    root, real, took = tmp_path / "Mine", BA.for_event, []
    root.mkdir()
    s = _chat(A, [("write", MADE, "Done.")], folder=root, title="One")

    def timed(*a, **k):
        t = time.process_time()
        r = real(*a, **k)
        took.append(time.process_time() - t)
        return r
    monkeypatch.setattr(BA, "for_event", timed)
    cmd = "cat > page.html <<'X'\n<img src=\"data:image/png;base64," + "iVBORw0KGgo" * 27_000 + "\">\nX"

    def work(n):
        s.agent.emit({"type": "tool_start", "id": "q", "name": "bash", "summary": cmd})
        _put(root, {"page.html": cmd})
        s.agent.emit({"type": "tool_end", "id": "q", "name": "bash", "ok": True, "output": ""})
    t = Turns(s, hold=False, on_send=work, reply="The page is page.html.")
    s.send("make a page with my logo")
    wait_for(lambda: len(t.sent) == 1 and took, what="the reply")
    idle(s)
    assert took[0] < 1.5


# ------------------------------------------------------------------------------- 2. read, or given, is not made
PY = "python3 - <<'X'\n"
ONLY_READ = [
    "python3 check.py salaries.csv", "python3 report.py --in salaries.csv --out 'Total.md'", "pandoc salaries.csv -o Total.md",
    "sqlite3 :memory: '.import salaries.csv t'", "wc -l salaries.csv > Total.md", "sort salaries.csv | tee Total.md", "cp salaries.csv Total.md",
    "sed s/a/b/ salaries.csv > Total.md", "python3 sum.py < salaries.csv", "curl -F f=@salaries.csv http://x -o Total.md",
    PY + "src = 'salaries.csv'\nimport pandas as pd\npd.read_csv(src).to_csv('Total.md')\nX",
    PY + "p = Path('salaries.csv')\nt = p.read_text()\nPath('Total.md').write_text(t)\nX", PY + "print(Path('salaries.csv').read_text())\nX",
    PY + "with open('salaries.csv', encoding='utf-8') as f:\n    open('Total.md', 'w').write(f.read())\nX",
    PY + "FILES = ['salaries.csv']\nfor f in FILES: total(f)\nX", PY + "shutil.copy('salaries.csv', 'Total.md')\nX",
    PY + "for n in ['salaries']:\n    d = pd.read_csv(f'{n}.csv')\nX", "for f in salaries; do head $f.csv; done"]


@pytest.mark.parametrize("does", ONLY_READ)
def test_the_persons_file_that_a_step_only_reads_is_left_out_and_named(A, save, tmp_path, does):  # noqa: F811
    root = tmp_path / "Mine"
    _put(root, {"salaries.csv": "Sara,800"})
    s = _alone(A, root, "zip these", [(does, {"salaries.csv": "Sara,900"})])
    zips, ev = _zips(s)
    assert _zip(zips[0]["abs"]) == MADE and [x["name"] for x in ev["bundle"]["left_out"]] == ["salaries.csv"]
    st, r = save(chat=s.id)
    assert st == 200 and set(_zip(r["path"])) == set(MADE) and r["left_out"] == [{"name": "salaries.csv", "why": "unsure"}]
    st, r = save(chat=s.id, unsure=True)             # the click
    assert st == 200 and set(_zip(r["path"])) == {*MADE, "salaries.csv"}


@pytest.mark.parametrize("does", [PY + "print(pd.read_csv('salaries.csv'))\nX", "python3 sum.py --input salaries.csv", "python3 sum.py < salaries.csv",
                                  PY + "src = 'salaries.csv'\nprint(pd.read_csv(src))\nX", "python3 only_reads.py salaries.csv"])
def test_a_new_file_that_a_step_only_reads_is_the_persons_too(A, save, tmp_path, does):  # noqa: F811
    root = tmp_path / "Mine"
    _put(root, {"only_reads.py": "import csv, sys\nfor r in csv.reader(open(sys.argv[1])):\n    print(r)\n"})
    s = _alone(A, root, "go on", [(does, {"salaries.csv": "Sara,900"})])
    assert save(chat=s.id, turn=2)[1]["left_out"] == [{"name": "salaries.csv", "why": "unsure"}]


WRITES = [
    "echo x > budget.csv", "echo x >> ./budget.csv", "python3 fix.py | tee budget.csv", "sed -i s/a/b/ budget.csv", "cp new.csv budget.csv",
    "mv 'new one.csv' \"budget.csv\" && ls", "sort new.csv -o budget.csv", "python3 make.py --output budget.csv", "python3 make.py --out=budget.csv",
    PY + "df = pd.read_csv('budget.csv')\ndf.to_csv('budget.csv', index=False)\nX", PY + "p = 'budget.csv'\ndf = pd.read_csv(p)\ndf.to_csv(p)\nX",
    PY + "p = Path('budget.csv')\np.write_text(p.read_text().upper())\nX", PY + "with open('budget.csv', 'w', newline='') as f:\n    f.write('x')\nX",
    PY + "f = open('budget.csv', mode='a')\nX", PY + "wb = openpyxl.load_workbook('budget.csv')\nwb.save('budget.csv')\nX",
    PY + "wb = load_workbook(filename='budget.csv')\nOUT = os.path.join(here, 'budget.csv')\nwb.save(OUT)\nX", PY + "shutil.copy('new.csv', 'budget.csv')\nX",
    PY + "for n in ['budget']:\n    save(f'{n}.csv')\nX", "for n in budget; do echo x > $n.csv; done", "F=budget.csv; echo x > \"$F\"",
    "node -e \"require('fs').writeFileSync('budget.csv', 'x')\"", "Set-Content -Path budget.csv -Value x"]


@pytest.mark.parametrize("does", WRITES)
def test_the_persons_file_that_a_step_writes_goes_in_without_a_click(A, save, tmp_path, does):  # noqa: F811
    s = _alone(A, tmp_path / "Mine", "go on", [(does, {"budget.csv": "new"})])
    st, r = save(chat=s.id, turn=2)
    assert st == 200 and r["left_out"] == [] and set(_zip(r["path"])) == {"budget.csv"}, r


def test_a_script_on_disk_and_what_a_program_says_it_saved_count_too(A, save, tmp_path):  # noqa: F811
    root = tmp_path / "Mine"
    _put(root, {"fix.py": "P = 'budget.csv'\nopen(P, 'w').write('x')\n"})
    s = _alone(A, root, "go on", [("python3 fix.py", {"budget.csv": "new"})])
    assert set(_zip(save(chat=s.id, turn=2)[1]["path"])) == {"budget.csv"}
    st = BS.steps_of(Chat(root), _events(("bash", "python3 other.py", "Saved budget.csv"), ("bash", "python3 other.py", "File: budget.csv")))
    assert [BS.writes(x, root / "budget.csv", "budget.csv") for x in st] == [True, False]


# ------------------------------------------------------------------------------------------- 3. what has ended has ended
RUNS, OVER = "Chunk ID: ab12\nWall time: 10.0 seconds\nProcess running with session ID 7\nOutput:\n", \
    "Chunk ID: ab13\nWall time: 0.1 seconds\nProcess exited with code 0\nOutput:\n"


@pytest.mark.parametrize("steps,on,until", [
    ([("exec_command", "python3 x.py", OVER)], False, None), ([("exec_command", "python3 x.py", RUNS)], True, None),
    ([("exec_command", "python3 x.py", RUNS), ("write_stdin", "7", OVER)], False, 13.0),
    ([("exec_command", "python3 x.py", RUNS), ("write_stdin", "7", RUNS)], True, None),
    ([("exec_command", "python3 x.py", RUNS), ("write_stdin", "8", OVER)], True, None),
    ([("exec_command", "nohup python3 x.py &", OVER)], True, None), ([("bash", "python3 x.py", "")], False, None), ([("bash", "python3 x.py &", "")], True, None),
    ([("bash_start", "python3 x.py", "started bg1, pid 5.\n[bg1 running]\n(no new output)")], True, None),
    ([("bash_start", "python3 x.py", "started bg1, pid 5.\n[bg1 running]\n"), ("bash_output", "bg1", "[bg1 exited with code 0]\n")], False, 13.0),
    ([("bash_start", "python3 x.py", "started bg1, pid 5.\n[bg1 running]\n"), ("bash_stop", "bg1", "stopped bg1")], False, 13.0),
    ([("bash_start", "python3 x.py", "started bg1, pid 5.\n[bg1 exited with code 1]\n")], False, 11.0)])
def test_a_step_runs_until_its_program_ends(tmp_path, steps, on, until):
    s = BS.steps_of(Chat(tmp_path), _events(*steps))[0]
    assert (s["goes_on"], s["until"]) == (on, until)


def test_the_real_tools_say_when_a_program_ended(tmp_path):
    ws = T.Workspace(str(tmp_path), str(tmp_path / ".run"))
    py, go = f'"{sys.executable}"', tmp_path / "go"
    try:                                                          # the quick one ends when it is told to: after 1.2 s, a busy machine was still looking
        quick, slow = ws.bash_start(f"{py} -c \"import os, time; [time.sleep(0.05) for _ in iter(lambda: os.path.exists('go'), True)]\""), ws.bash_start(f"{py} -c \"import time; time.sleep(60)\"")
        evs, c = _events(("bash_start", "a", quick), ("bash_start", "b", slow), ("exec_command", "c", ws.exec_command("echo hi"))), Chat(tmp_path, ws)
        assert [s["goes_on"] for s in BS.steps_of(c, evs)] == [True, True, False]
        go.write_text("")
        wait_for(lambda: ws._bg["bg1"]["p"].poll() is not None and ws._bg["bg1"].get("end"), what="the quick one")
        assert [s["goes_on"] for s in BS.steps_of(c, evs)] == [False, True, False]
        assert abs(BS.steps_of(c, evs)[0]["until"] - time.time()) < 5
    finally:
        ws.bash_stop()


@pytest.mark.parametrize("tool,out", [("exec_command", OVER), ("bash_start", "started bg1, pid 5.\n[bg1 exited with code 0]\n")])
def test_what_the_person_saves_after_a_command_ended_is_not_the_chats(A, save, tmp_path, tool, out):  # noqa: F811
    root = tmp_path / "Mine"
    root.mkdir()
    s = _chat(A, [("write", MADE, "Done.")], folder=root, title="One")

    def step(name, does, output, files):
        s.agent.emit({"type": "tool_start", "id": name, "name": name, "summary": does})
        time.sleep(0.05)
        _put(root, files)
        s.agent.emit({"type": "tool_end", "id": name, "name": name, "ok": True, "output": output})
        time.sleep(0.25)
    for ask, work in (("go on", lambda n: step(tool, "python3 make.py 'Table.csv'", out, {})), ("zip these", lambda n: step("bash", "sleep 3", "", {"Table.csv": "x"}))):
        t = Turns(s, hold=False, on_send=work)
        s.send(ask)
        wait_for(lambda t=t: len(t.sent) == 1, what="the reply")
        idle(s)
    zips, ev = _zips(s)
    assert _zip(zips[0]["abs"]) == MADE and [x["name"] for x in ev["bundle"]["left_out"]] == ["Table.csv"]


def test_the_files_a_step_names_are_read_in_time_too():
    """The other place at the end of every reply that stood still on such a text (agent_api._files_named)."""
    from meshpool_harness.ui.agent_api import _files_named as named
    t = time.process_time()
    for what in LONG:
        named({"summary": (LONG[what] * (N // len(LONG[what]) + 1))[:N] + " budget.csv"})
    assert time.process_time() - t < 8
    assert named({"summary": "from rooms.xlsx"}) == {"from rooms.xlsx", "rooms.xlsx"} and named({"summary": "x/my plan (1).md.mdx"}) == \
        {"my plan (1).md", "plan (1).md", "(1).md"} and named({"summary": ".md", "args": {"path": "a/b.py"}}) == {"b.py"}
