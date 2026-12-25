"""A deck made in code is a no (the owner, 10 December 2026), also when the code is a file the agent wrote first and runs
after. The person's own script runs, and so does one they asked for. And a check that is run a third time runs."""
import json

import pytest

from tests.refusal_replay import Case, add, change, py, replay, sh, stopped

ASK = "Make a 5 slide deck on the tea market"
DECK = ("from pptx import Presentation\n\ndef main():\n    p = Presentation()\n    s = p.slides.add_slide(p.slide_layouts[1])\n"
        "    s.shapes.title.text = 'Tea sells'\n    p.save('tea deck.pptx')\n\nmain()\n")
JS = "const P = require('pptxgenjs');\nconst p = new P();\np.addSlide().addText('Tea sells');\np.writeFile('t.pptx');\n"
HALF = "def fill(p):\n    p.slides.add_slide(p.slide_layouts[1]).shapes.title.text = 'Tea sells'\n"
USES = "from pptx import Presentation\nfrom half import fill\np = Presentation()\nfill(p)\np.save('t.pptx')\n"

RUNS = {
    "by-name": ([add("x.py", DECK)], "python3 x.py"),
    "options-first": ([add("x.py", DECK)], "PYTHONPATH=. python3 -W ignore -u x.py > log.txt 2>&1"),
    "module": ([add("jobs/x.py", DECK)], "python3 -m jobs.x"),
    "node": ([add("x.js", JS)], "node x.js"),
    "other-folder": ([add("out/x.py", DECK)], "cd out && python3 x.py"),
    "full-path": ([add("my jobs/x.py", DECK)], "timeout 60 python3 \"$PWD/my jobs/x.py\""),
    "shell-script": ([add("x.py", DECK), add("run.sh", "#!/bin/bash\nset -e\npython3 x.py\n")], "bash run.sh"),
    "shell-script-itself": ([add("x.py", DECK), add("run.sh", "python3 x.py\n")], "chmod +x run.sh && ./run.sh"),
    "in-a-shell": ([add("x.py", DECK)], "bash -lc 'cd . && python3 x.py'"),
    "a-module-it-imports": ([add("half.py", HALF), add("x.py", USES)], "python3 x.py"),
    "imported-inline": ([add("x.py", DECK)], "python3 -c 'import x; x.main()'"),
    "imported-in-a-heredoc": ([add("x.py", DECK)], "python3 - <<'PY'\nfrom x import main\nmain()\nPY"),
    "renamed": ([add("x.py", DECK), sh("mv x.py y.py")], "python3 y.py"),
    "copied-on-the-way": ([add("x.py", DECK)], "cp x.py y.py && python3 y.py"),
    "filled-later": ([add("x.py", "print(1)\n"), change("x.py", "print(1)", DECK.rstrip("\n").replace("\n", "\n+"))], "python3 x.py"),
    "runner": ([add("x.py", DECK)], "uv run --with python-pptx x.py"),
}


@pytest.mark.parametrize("wrote, run", RUNS.values(), ids=RUNS)
def test_running_a_deck_program_the_agent_wrote_is_held_like_the_code_itself(wrote, run, tmp_path, monkeypatch):
    out = replay(Case("x", ASK, (*wrote, sh(run)), real=len(wrote) > 1 and wrote[1][0] == "shell"), tmp_path, monkeypatch)
    (tmp_path / "inline").mkdir()
    inline = replay(Case("y", ASK, (py(DECK),)), tmp_path / "inline", monkeypatch)
    assert not stopped(out[:-1]), "writing the program stays allowed"
    assert stopped(out[-1:]) and out[-1][2] == inline[0][2]


def test_a_patch_and_the_run_in_one_command_are_held(tmp_path, monkeypatch):
    patch = add("x.py", DECK)[1]["input"]
    out = replay(Case("x", ASK, (sh(f"apply_patch <<'EOF'\n{patch}\nEOF\npython3 x.py"),)), tmp_path, monkeypatch)
    assert stopped(out) and "slides engine" in out[0][2]


def test_a_chat_that_was_closed_still_knows_its_programs(tmp_path):
    """The files come from the chat's own patches; after them, the person's own script of the same kind still runs."""
    from meshpool_harness.agent import own_programs as OP
    from meshpool_harness.agent.core import Agent
    (tmp_path / "x.py").write_text(DECK)
    (tmp_path / "theirs.py").write_text(DECK.replace("Tea", "Coffee"))
    a = Agent.__new__(Agent)
    a.root = tmp_path
    a.messages = [{"role": "user", "content": ASK}, {"role": "assistant", "content": "", "tool_calls": [
        {"function": {"name": "exec_command", "arguments": json.dumps({"cmd": "apply_patch <<'EOF'\n" + add("x.py", DECK)[1]["input"] + "\nEOF"})}}]}]
    assert "Tea sells" in OP.code_run("python3 x.py", a._programs(), tmp_path)
    assert OP.code_run("python3 theirs.py", a._programs(), tmp_path) == ""


def test_a_program_written_for_an_earlier_message_is_held(tmp_path, monkeypatch):
    before = (("What sells best in sales.csv?", (add("x.py", DECK),)),)
    assert stopped(replay(Case("x", ASK, (sh("python3 x.py"),), before), tmp_path, monkeypatch))


OK = {
    "their-own": Case("x", "Make the weekly deck from sales.xlsx", (sh("python3 weekly.py"),), files={"weekly.py": DECK}),
    "their-own-after-a-fix": Case("x", "Make the weekly deck", (change("weekly.py", "'Tea sells'", "'Tea sold'"), sh("python3 weekly.py")),
                                  files={"weekly.py": DECK}),
    "a-script-asked-for": Case("x", "Write me a script that makes a slide for each row in sales.csv", (add("x.py", DECK), sh("python3 x.py"))),
    "a-program-asked-for": Case("x", "I need a Python program to turn the board pack into a PowerPoint", (add("x.py", DECK), sh("python3 x.py"))),
    "asked-for-by-name": Case("x", "Write build_deck.py, which makes the weekly deck from sales.csv", (
        add("build_deck.py", DECK), sh("python3 build_deck.py"))),
    "asked-for-earlier": Case("x", "Now make this week's deck", (sh("python3 x.py"),), (
        ("Write me a script that makes a slide for each row in sales.csv", (add("x.py", DECK),)),)),
    "looks-at-it": Case("x", ASK, (add("x.py", DECK), sh("cat x.py"), sh("grep -n slide x.py"), sh("wc -l x.py"), sh("git add x.py"),
                                   sh("python3 -m py_compile x.py"))),
    "another-program": Case("x", ASK, (add("x.py", DECK), add("sums.py", "print(1)\n"), sh("python3 sums.py"))),
    "no-slides-asked": Case("x", "Fix the failing test in deck.py", (add("x.py", DECK), sh("python3 x.py"))),
}


@pytest.mark.parametrize("case", OK.values(), ids=OK)
def test_their_own_script_and_one_they_asked_for_run(case, tmp_path, monkeypatch):
    assert not stopped(replay(case, tmp_path, monkeypatch))


@pytest.mark.parametrize("ask", ["Make a deck on our loyalty program", "Make slides for the training program that starts in May",
                                 "Write a script for my talk and make the deck", "Create a presentation about the jobs program"])
def test_a_deck_about_a_program_is_not_a_program(ask, tmp_path, monkeypatch):
    assert stopped(replay(Case("x", ask, (add("x.py", DECK), sh("python3 x.py"))), tmp_path, monkeypatch))
    (tmp_path / "in").mkdir()
    assert stopped(replay(Case("x", ask, (py(DECK),)), tmp_path / "in", monkeypatch))


def test_a_check_that_is_run_a_third_time_runs(tmp_path, monkeypatch):
    """The chat's log is outside the folder here, as in the app: inside it, every call looked like a changed file and
    test_loop_guard did not see this one refused."""
    out = replay(Case("x", "Run the check on the ledger", (sh("python3 check.py"),) * 3, files={"check.py": "print('ledger ties out')\n"},
                      real=True), tmp_path, monkeypatch)
    assert not stopped(out) and all("ledger ties out" in o[2] for o in out)
