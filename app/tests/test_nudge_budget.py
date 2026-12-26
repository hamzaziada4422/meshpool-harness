"""Until 0.0.54 a list of soft pushes ("go on", "do it now", "that tool exists") shared a budget of three a turn
(MH_NUDGE_BUDGET). They were found by the words of the reply, so they are gone and so is their budget. What is left: one push
a turn for a reply that announces a step and stops, a reply cut off at the output limit, and a check that failed; and in Full access leave to go on, given once."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MH_LEAN_WORK", "0")
    monkeypatch.setenv("MH_PRE_CI_REVIEW", "0")
    for v in ("MH_MAX_STEPS", "MH_MODEL", "MH_PROFILE", "MH_CI_WAIT", "MH_NUDGE_BUDGET"):
        monkeypatch.delenv(v, raising=False)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "proj"
    r.mkdir()
    return r


def _scripted(root, script, finish="stop"):
    events, bodies = [], []
    a = Agent(str(root), mode="auto", profile="code", emit=events.append)

    def fake(base, key, body, stream):
        bodies.append(body)
        msg, fin = script(len(bodies) - 1, body)
        return {"choices": [{"message": msg, "finish_reason": fin}], "usage": {}}, False
    a._post = fake
    a.events, a.bodies = events, bodies
    return a


def _bash(i, cmd):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": "bash", "arguments": json.dumps({"command": cmd})}}]}


SOFT = [
    "Step one is done. Shall I proceed with step two?",                      # leave to go on: given beforehand in Full access
    "Now I'll run the checks on it.",                                         # a step announced and not taken
    "The tool I need isn't available in this session.",
    "Next I'll go through the remaining files one by one.",                   # announced again
]


def _run(repo, soft_replies):
    def script(n, body):
        if n == 0:
            return _bash(0, "echo one > one.txt"), "stop"
        i = n - 1
        return {"content": soft_replies[i] if i < len(soft_replies) else "All done."}, "stop"
    a = _scripted(repo, script)
    a.send("do the steps one by one")
    return a


def _sent(a):
    return [str(m["content"]) for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]


@pytest.mark.parametrize("ends", [SOFT[2], "Step one is done. Shall I apply it to the budget or to the memo?",
                                  "Step one is done. Which file is next? Shall I continue?"])
def test_a_real_choice_or_a_missing_tool_ends_the_turn(repo, ends):
    a = _run(repo, [ends])
    assert not _sent(a) and len(a.bodies) == 2 and a.messages[-1]["content"] == ends


def test_leave_to_go_on_is_answered_once_in_full_access(repo):
    a = _run(repo, [SOFT[0], SOFT[0]])
    assert _sent(a) == [core.AUTO_GO] and len(a.bodies) == 3 and a.messages[-1]["content"] == SOFT[0]


def test_a_step_announced_and_not_taken_is_pushed_once(repo):
    a = _run(repo, [SOFT[1], SOFT[3], SOFT[3]])
    assert _sent(a) == [core.ACT_NUDGE] and len(a.bodies) == 3


def test_a_reply_cut_off_at_the_limit_still_continues_after_the_push(repo):
    def script(n, body):
        if n == 0:
            return _bash(0, "echo one > one.txt"), "stop"
        if n == 1:
            return {"content": SOFT[1]}, "stop"
        if n == 2:
            return {"content": "A long report that goes on and on and"}, "length"
        return {"content": " ends here."}, "stop"
    a = _scripted(repo, script)
    out = a.send("do the steps one by one")
    assert any("cut off at the output limit" in str(m["content"]) for m in a.messages if m["role"] == "user")
    assert out.endswith("ends here.")


def test_a_check_that_failed_is_sent_back_after_the_push(repo):
    (repo / "tests").mkdir(exist_ok=True)
    def script(n, body):
        if n == 0:
            return _bash(0, "echo x = 2 > mod.py && python3 -m pytest -q nope_dir; exit 1"), "stop"
        if n == 1:
            return {"content": SOFT[1]}, "stop"
        return {"content": "All done, it works."}, "stop"
    a = _scripted(repo, script)
    a.send("fix mod.py")
    sent = [str(m["content"]) for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]
    work = [i for i, m in enumerate(sent) if "The last check after your change failed" in m or "did not work" in m]
    assert work, sent
