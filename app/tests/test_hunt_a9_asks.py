"""Found in use, 1 January 2027, ninth round: what the chat and the terminal say about asking is what the app does. No model call."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_sandbox_bundled import _agent  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402

PATCH = "*** Begin Patch\n*** Add File: a.txt\n+1\n*** Add File: b.txt\n+2\n*** End Patch\n"


@pytest.mark.parametrize("mode", ["ask", "edits"])
def test_the_notice_says_what_is_asked_without_a_sandbox(tmp_path, monkeypatch, mode):
    core._NOTICED.clear()
    a, asked, said = _agent(tmp_path / "proj", monkeypatch, "linux")
    a.mode = mode
    assert a._permit("apply_patch", {"input": PATCH})[0] and asked == []                # two files in the folder: no question
    assert a._permit("bash", {"command": "npm run build"})[0] and len(asked) == 1        # the first command: one
    notice = next(e["text"] for e in said if e.get("type") == "status")
    assert "writes files in this folder on its own" in notice and "before it changes" not in notice
    assert a._permit("bash", {"command": "npm run lint"})[0] and len(asked) == 1
    a._permit("bash", {"command": "rm -rf src"})
    a._permit("bash", {"command": "pip install pandas"})
    assert len(asked) == 3


@pytest.mark.parametrize("mode", ["ask", "edits"])
def test_a_yes_for_one_command_is_no_yes_for_the_next_and_the_notice_says_so(tmp_path, monkeypatch, mode):
    """"Asks the first time it wants to run commands here" was untrue for a person who answers "Allow just this": five cards for five."""
    core._NOTICED.clear()
    a, asked, said = _agent(tmp_path / "proj", monkeypatch, "linux", ("yes", ""))
    a.mode = mode
    for c in ("npm run build", "npm run lint", "mkdir x"):
        assert a._permit("bash", {"command": c})[0]
    assert len(asked) == 3
    notice = next(e for e in said if e.get("type") == "status")
    assert "until you allow ordinary steps for this chat" in notice["text"] and "until you allow them for the chat" in notice["detail"]
    assert "first time" not in notice["text"] and "asks once" not in notice["detail"]


@pytest.mark.parametrize("mode, box, auto, has, hasnt", [
    ("ask", False, "1", "Files in this folder are written without asking. Commands are asked until you allow them for this session", "Edits and commands are asked"),
    ("ask", True, "1", "Commands run in the sandbox without asking", "until you allow"),
    ("ask", False, "0", "Edits and commands are asked first.", "without asking"),
    ("edits", False, "1", "commands are still asked until you allow them", "sandbox"),
    ("edits", True, "1", "commands run in the sandbox without asking", "still asked"),
    ("edits", False, "0", "File edits are allowed; commands are still asked.", "until you")])
def test_auto_in_the_terminal_says_it_as_it_is(tmp_path, monkeypatch, mode, box, auto, has, hasnt):
    from meshpool_harness.agent import tui
    a, _, _ = _agent(tmp_path / "proj", monkeypatch, "darwin" if box else "linux")
    monkeypatch.setenv("MH_SANDBOX_AUTO", auto)
    lines = []
    term = SimpleNamespace(mode="auto", modes=["ask", "edits", "auto"], st=SimpleNamespace(dim=str, amber=str, red=str), p=lines.append)
    fake = SimpleNamespace(s=None, agent=a, term=term)
    fake.set_mode = lambda m: tui.Session.set_mode(fake, m)
    tui.Session.cmd_auto(fake, mode)
    assert has in lines[-1] and hasnt not in lines[-1]
