"""Found in use, 1 January 2027, ninth round: what goes with the first message of a code chat names only tools the chat has. The model is a
stand-in, no network."""
import re

import pytest

from meshpool_harness import assistant as AS
from test_chat_instructions import _hidden, talk  # noqa: F401
from test_rescore2_behaviour import chat, home  # noqa: F401

TOOLS = {"view_output", "ui_audit", "delegate_task", "run_subtasks", "schedule_task", "web_search", "web_research", "fetch_url",
         "memory_save", "project_note", "use_skill"}


def _said(text: str) -> set:
    """The tools the notes speak of. Before, the web tools were named in words."""
    return {n for n in TOOLS if re.search(rf"\b{n}\b", text)} | ({"web_search"} if "web search, research and fetch tools" in text else set())


@pytest.mark.parametrize("text", ["fix the discount test", "look up the latest release of flask on the web and bump it", "what does app.py do?"])
def test_the_notes_of_a_code_chat_name_only_listed_tools(talk, text):  # noqa: F811
    s = talk.start("code")
    body = talk.say(s, text)
    have = {t["function"]["name"].rpartition("__")[2] for t in body["tools"]}
    hidden = _hidden(body)
    assert "Today is" in hidden and _said(hidden) <= have, _said(hidden) - have


def test_the_terminal_says_the_same_and_asking_changes_nothing(tmp_path, monkeypatch):
    from meshpool_harness.agent import core, tui
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    a = core.Agent(str(tmp_path), profile="code")
    before = dict(a.__dict__)
    said = _said(tui._context(a, "fix the discount test"))
    assert a.__dict__ == before                                      # the list is made on a copy: it settles things for the chat
    assert said <= {t["function"]["name"] for t in a._tool_schemas()}
    assert "web_research" in _said(tui._context(a, "look up the latest flask release on the web"))      # they join with this message


def test_each_part_comes_with_its_tool():
    def note(*names, mem=True, hidden=False):
        return AS._notes("all", False, mem, hidden, set(names))
    assert note() == note("exec_command") == ""
    assert _said(note(*TOOLS)) == TOOLS - {"use_skill"} and "build-ui" in note(*TOOLS) and "browser" not in note(*TOOLS)
    for one in TOOLS - {"use_skill", "project_note"}:
        assert _said(note(one, "exec_command")) == {one}
    assert "not the browser" in note("fetch_url", "browser_open") and "build-ui" not in note("view_output")
    assert "memory_save" not in note("memory_save", mem=False)
    assert note("exec_command", hidden=True).strip() == "Notes from meshpool: This chat is incognito."
    assert "do not call memory_save." in note("memory_save", mem=False, hidden=True)


def test_an_outside_agent_with_meshpools_servers_keeps_its_text():
    t = AS._notes("all", False, True, False)
    assert "view_output or ui_audit" in t and "delegate_task (or run_subtasks)" in t


@pytest.mark.parametrize("codex", [False, True])
def test_the_browser_tools_are_named_when_they_are_listed_or_join(tmp_path, monkeypatch, codex):
    """The app's own servers under their real names: view_output is mcp__browser__view_output, and the advice to look at a page was lost."""
    from pathlib import Path

    from meshpool_harness.agent import core, tui
    from meshpool_harness.agent import mcp as M
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    mgr = M.Manager([str(tmp_path)], path=Path(M.__file__).resolve().parents[2] / "defaults" / "mcp.json").start(timeout=60)
    monkeypatch.setattr(core.Agent, "_style", lambda self: codex)
    try:
        def said(text, a=None):
            a = a or core.Agent(str(tmp_path), profile="code", mcp=mgr)
            notes = tui._context(a, text)
            a.browser_on = a.browser_on or bool(re.search(core._WEB_ASK, text))         # what send does with the same message
            a.web_on = a.web_on or a._needs_web(text)
            listed = {t["function"]["name"] for t in a._tool_schemas()}
            assert _said(notes) <= {n.rpartition("__")[2] for n in listed}
            assert ("mcp__browser__view_output" in listed) == ("view_output or ui_audit" in notes)
            return _said(notes)
        for text in ("Build a web page for the shop in index.html and check how it looks in the browser", "take a screenshot and fix the layout"):
            assert {"view_output", "ui_audit", "memory_save"} <= said(text)
        assert ("view_output" in said("fix the discount test")) is not codex            # a coding chat gets them with a page
    finally:
        mgr.close()
