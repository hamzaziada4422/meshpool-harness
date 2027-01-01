"""Found in use, 1 January 2027, ninth round: a turn that ended because meshpool was closed is told to the model as that, not as a Stop.
The model is a script: no network."""
import json
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_verify_finish import _env, _repo, _scripted  # noqa: E402,F401

from meshpool_harness.agent import core, outside, sendback  # noqa: E402

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="the command is a shell line")


def _cut(tmp_path, monkeypatch, how, cmd="echo one; touch began; sleep 30"):
    """The chat after a turn whose command was running when `how` happened: "close", "stop", or a stop and then closing."""
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(OJ, "mark_quit", lambda ids: None)
    r = _repo(tmp_path)
    call = {"content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "exec_command", "arguments": json.dumps({"cmd": cmd})}}]}

    def say(n, body):
        if n:
            (r / "began").touch()
            while not a._stop:
                time.sleep(0.02)
            return {"content": "Half an answer"}
        return call
    a = _scripted(r, say)
    monkeypatch.setattr(a, "_tool_names", lambda: ["exec_command"])
    monkeypatch.setattr(a, "_permit", lambda *x, **k: (True, ""))
    t = threading.Thread(target=a.send, args=("run the build",), daemon=True)
    t.start()
    end = time.time() + 30
    while not (r / "began").exists() and time.time() < end:
        time.sleep(0.02)
    time.sleep(0.3)
    if "stop" in how:
        a.stop()
    if "close" in how:
        A.Session.quitting(SimpleNamespace(agent=a, id=a.id, _persist=lambda: None, _turn_open=True))
        a.stop()
    t.join(30)
    assert not t.is_alive()
    return a, next(m["content"] for m in a.messages if m["role"] == "tool"), a.messages[-1]["content"]


def test_a_closed_app_is_not_a_stop(tmp_path, monkeypatch):
    a, result, last = _cut(tmp_path, monkeypatch, "close")
    assert last.endswith(core.CLOSED_MARK) and "Stopped by the user" not in last and sendback.CUT_OFF.search(last)
    assert "app closed while this command was running" in result and "stopped by the user" not in result
    sent = [{"role": "user", "content": "send it"}, {"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "function": {"name": "exec_command", "arguments": json.dumps({"cmd": "git push"})}}]}, {"role": "tool", "tool_call_id": "c1", "content": result}]
    assert outside.unsure(sent, a.root)                                    # still one that nobody knows the end of


@pytest.mark.parametrize("how", ["stop", "stop, close"])
def test_a_real_stop_keeps_its_words(tmp_path, monkeypatch, how):
    _, result, last = _cut(tmp_path, monkeypatch, how)
    assert last.endswith(core.STOPPED_MARK) and "app closed" not in result
    assert sendback.CUT_OFF.search(last)


def test_a_command_that_had_ended_is_left_as_it_was(tmp_path, monkeypatch):
    _, result, last = _cut(tmp_path, monkeypatch, "close", "echo one; exit 3")
    assert "code 3" in result and "app closed" not in result and last.endswith(core.CLOSED_MARK)
