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


@pytest.mark.parametrize("mode, box, auto, has, hasnt", [
    ("ask", False, "1", "Files in this folder are written without asking. Commands are asked the first time", "Edits and commands are asked"),
    ("ask", True, "1", "Commands run in the sandbox without asking", "the first time"),
    ("ask", False, "0", "Edits and commands are asked first.", "without asking"),
    ("edits", False, "1", "commands are still asked the first time", "sandbox"),
    ("edits", True, "1", "commands run in the sandbox without asking", "still asked"),
    ("edits", False, "0", "File edits are allowed; commands are still asked.", "first time")])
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
