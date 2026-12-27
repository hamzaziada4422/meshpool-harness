"""Undo keeps a copy of what it replaced, and the chat offers the folder with those copies (UXFILES 8); the warning over a
reply whose steps all failed says why the last one failed (UXFAIL 2)."""
from pathlib import Path

from meshpool_harness.ui import agent_api, files_api


def _session(events):
    s = object.__new__(agent_api.Session)
    import threading
    s.lock, s.events = threading.RLock(), events
    return s


def test_the_reason_is_the_first_line_of_the_last_step():
    s = _session([{"type": "tool_end", "ok": False, "output": "ERROR: first"},
                  {"type": "tool_end", "ok": False, "output": "[exit code 1]\nERROR: No module named 'pptx'\nmore"}])
    assert s._last_step_error() == "No module named 'pptx'"
    assert _session([])._last_step_error() == ""


def test_the_folder_of_copies_can_be_shown_and_no_other_folder(tmp_path, monkeypatch):
    from meshpool_harness.core import deliver as DL
    copies, other = tmp_path / "copies", tmp_path / "other"
    copies.mkdir(), other.mkdir()
    DL.register([{"abs": str(copies.resolve())}])
    shown = []
    monkeypatch.setattr("meshpool_harness.ui.desktop.show_in_folder", lambda p: shown.append(Path(p)))
    assert files_api.reveal({"abs": str(copies)}) == {"ok": True} and shown == [copies.resolve()]
    try:
        files_api.reveal({"abs": str(other)})
    except ValueError:
        return
    raise AssertionError("a folder nobody offered was shown")


def test_a_first_message_that_is_too_long_says_so_once(tmp_path):
    """UXFAIL 6: four grey lines about older tool outputs, a server's address and "Start a new chat" on a first message."""
    from meshpool_harness.agent.core import Agent
    seen = []
    a = Agent(str(tmp_path), mode="auto", emit=seen.append)

    def post(base, key, body, stream):
        raise RuntimeError("HTTP 400: This model's maximum context length is 131072 tokens")
    a._post = post
    try:
        a.send("word " * 2000)
        said = ""
    except RuntimeError as e:
        said = str(e)
    said += " ".join(str(e.get("text") or "") for e in seen if e.get("type") == "error")
    lines = [e["text"] for e in seen if e.get("type") == "status" and "shortened" in str(e.get("text"))]
    assert "This is too long for the model. Send a shorter part, or attach it as a file." in said, (said, seen)
    assert "new chat" not in said and len(lines) <= 1, (said, lines)
