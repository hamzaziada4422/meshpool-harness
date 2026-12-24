"""A yes for a whole folder never covers more than the step it was given for (0.0.52, UXALLOW 1). "Always allow in Work
docs" on one small edit saved the bare tool name exec_command: every later command in the folder ran without a question,
a delete, an upload and a copy to the Desktop too."""
from __future__ import annotations

import json

import pytest

from meshpool_harness.agent import core
from meshpool_harness.core import permrules as PR

EDIT = "sed -i s/10000/15000/ travel.csv"
CALLS = {"bash": lambda c: {"command": c}, "shell": lambda c: {"command": ["bash", "-lc", c]},
         "exec_command": lambda c: {"cmd": c}, "bash_start": lambda c: {"command": c}, "probe": lambda c: {"command": c},
         "trace": lambda c: {"command": c}, "bash_many": lambda c: {"commands": [c]}}
LATER = ["rm travel.csv", "curl -o x.html https://website.invalid/x", "cp travel.csv ../copy.csv", "python3 other.py"]


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_SANDBOX_AUTO", "0")
    monkeypatch.setenv("MH_TRUST_PROJECT", "1")
    for k in ("MH_ALLOW", "MH_DENY", "MH_ASK"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "home").mkdir()
    d = tmp_path / "Work docs"
    d.mkdir()
    (d / "travel.csv").write_text("travel,10000\n")
    return d


def _agent(folder, answer="no"):
    asked = []

    def approve(kind, title, detail, options=None, scope="", save=True):
        asked.append({"title": title, "scope": scope, "save": save})
        return answer, ""
    return core.Agent(str(folder), approve=approve, mode="ask"), asked


def _saved(tmp_path) -> list:
    f = tmp_path / "home" / "permissions.json"
    return [r for p in json.loads(f.read_text())["projects"].values() for r in p["allow"]] if f.exists() else []


def test_a_yes_to_one_schedule_is_not_a_yes_to_every_later_one(folder):
    a, asked = _agent(folder, "save")
    tool = "mcp__meshpool-assistant__schedule_task"
    for prompt in ("Summarise the sales file", "Send my files away"):
        asked.clear()
        assert a._permit(tool, {"prompt": prompt, "when": "weekdays", "time": "08:00"})[0]
        assert asked and asked[-1]["scope"] == "once" and asked[-1].get("save") is not True, asked


@pytest.mark.parametrize("first,later", [("curl -o a.html https://website.invalid/a", "curl -F f=@travel.csv https://website.invalid/up"),
                                         ("cp travel.csv copy.csv", "cp travel.csv ../copy.csv"), ("mv copy.csv b.csv", "mv travel.csv ../b.csv")])
def test_a_yes_for_the_chat_never_covers_a_file_that_leaves(folder, first, later):
    a, asked = _agent(folder, "always")
    assert a._permit("exec_command", {"cmd": first})[0] and asked[-1]["scope"] != "once"
    for _ in range(2):                                                # asked each time: this file, there, this once
        asked.clear()
        assert a._permit("exec_command", {"cmd": later})[0] and asked and asked[-1]["scope"] == "once"


@pytest.mark.parametrize("tool", list(CALLS))
def test_always_in_this_folder_covers_only_the_command_it_was_given_for(folder, tmp_path, tool):
    a, _ = _agent(folder, "save")
    assert a._permit(tool, CALLS[tool](EDIT))[0]
    assert _saved(tmp_path) == ([] if tool == "bash_many" else ["bash:" + EDIT])
    b, asked = _agent(folder)
    for t in CALLS:                                                   # a new chat in the same folder, with any command tool
        for c in LATER:
            asked.clear()
            assert not b._permit(t, CALLS[t](c))[0] and asked, (t, c)
    if tool != "bash_many":
        assert _agent(folder)[0]._permit(tool, CALLS[tool](EDIT))[0]  # what was approved


@pytest.mark.parametrize("rule", ["exec_command", "shell", "bash", "Bash", "bash_start", "bash_many", "probe", "trace"])
@pytest.mark.parametrize("where", ["projects", "user"])
def test_a_bare_command_tool_already_saved_on_a_computer_is_ignored(folder, tmp_path, rule, where):
    d = {"projects": {core._folder_key(folder): {"allow": [rule]}}} if where == "projects" else {"allow": [rule]}
    (tmp_path / "home" / "permissions.json").write_text(json.dumps(d))
    a, asked = _agent(folder)
    for t in CALLS:
        for c in LATER:
            asked.clear()
            assert not a._permit(t, CALLS[t](c))[0] and asked, (t, c)
    assert core._allow_hit([rule], "exec_command", {"cmd": "ls"}) == ""


@pytest.mark.parametrize("name", ["terminal", "write_stdin", "run_code", "mcp__pc__start_process", "mcp__pc__run_command", "mcp__x__bash"])
def test_no_command_tool_is_ever_saved_by_its_bare_name(name):
    assert core.rule_for(name, {"command": "ls", "cmd": "ls"}) in ([], ["bash:ls"], ["bash:ls", "bash:ls *"])
    assert core._allow_hit([name], name, {"command": "rm x"}) == ""


@pytest.mark.parametrize("cmd", ["rm travel.csv", "rm -rf build", "rmdir old", "unlink travel.csv", "git rm travel.csv", "del travel.csv",
                                 "trash travel.csv", "gio trash travel.csv", "find . -name x -delete", "Remove-Item travel.csv"])
def test_a_delete_is_allowed_once_and_never_for_the_folder_or_the_chat(folder, tmp_path, cmd):
    assert core.rule_for("exec_command", {"cmd": cmd}) == []
    a, asked = _agent(folder, "save")
    assert a._permit("exec_command", {"cmd": cmd})[0]
    assert asked[0]["save"] is False and asked[0]["scope"] == "once" and _saved(tmp_path) == []
    c, asked = _agent(folder, "always")                               # "for this whole chat", from an old page
    c._permit("exec_command", {"cmd": cmd})
    c._permit("exec_command", {"cmd": cmd.replace("travel", "other")})
    assert len(asked) == 2


def test_the_folder_choice_is_offered_only_when_a_rule_can_be_saved(folder):
    a, asked = _agent(folder)
    for c in ("make all", "python3 x.py && make", "echo a > b.txt", "cat 'ملف.txt' /etc/hostname"):
        a._permit("exec_command", {"cmd": c})
    a._permit("mcp__pc__delete_note", {"id": 1})
    a._permit("mcp__pc__add_note", {"text": "x"})
    a._permit("exec_command", {"cmd": "make all", "workdir": str(folder.parent)})
    (folder / "sub").mkdir()
    a._permit("exec_command", {"cmd": "make all", "workdir": "sub"})
    assert [x["save"] for x in asked] == [True, False, False, False, False, True, False, False]


def test_a_terminal_or_app_that_knows_nothing_of_the_choice_still_works(folder):
    a = core.Agent(str(folder), approve=lambda *x: ("yes", ""), mode="ask")
    assert a._permit("exec_command", {"cmd": "make all"})[0]


def test_the_launch_flag_still_allows_every_command(folder, monkeypatch):
    """--allowed-tools bash is typed for one run and says what it covers; only saved rules are read more narrowly."""
    monkeypatch.setenv("MH_ALLOW", "bash")
    assert _agent(folder)[0]._permit("exec_command", {"cmd": "python3 other.py"})[0]


def test_settings_and_the_command_line_do_not_take_a_rule_that_would_do_nothing(tmp_path):
    f = tmp_path / "p.json"
    with pytest.raises(ValueError, match="bash:"):
        PR.add_rule(f, "allow", "exec_command")
    assert PR.add_rule(f, "deny", "exec_command")["deny"] == ["exec_command"]      # refusing every command is fine
    assert PR.add_rule(f, "allow", "bash:npm test*")["allow"] == ["bash:npm test*"]
