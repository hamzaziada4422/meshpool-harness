"""One budget for the end-of-turn nudges (MH_NUDGE_BUDGET, default 3 per turn, 0 is unlimited). A reply with no tool
call runs a chain of finish checks; each one that fires costs a model round. The soft ones share the budget; the hard
ones (a reply cut off at the output limit, a steer, a malformed call, an office file that is wrong) never count."""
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


# each reply below trips a different soft check once a tool step has run
SOFT = [
    "Step one is done. Shall I proceed with step two?",                      # auto_go
    "Now I'll run the checks on it.",                                         # promise
    "The tool I need isn't available in this session.",                       # tools
    "Now I'll adjust the layout.",                                            # promise (an offer to the user now
                                                                              # ends the turn: test_review_loop.py)
    "Next I'll go through the remaining files one by one.",                   # promise again
    "Shall I proceed with the rest?",                                         # auto_go again
]


def _nudges(a):
    return [m["content"] for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")
            and "Full access is on" not in m["content"][:60] and "cut off at the output limit" not in m["content"]]


def _run(repo, soft_replies):
    def script(n, body):
        if n == 0:
            return _bash(0, "echo one > one.txt"), "stop"
        i = n - 1
        return {"content": soft_replies[i] if i < len(soft_replies) else "All done."}, "stop"
    a = _scripted(repo, script)
    a.send("do the steps one by one")
    return a


def test_a_turn_gets_at_most_three_soft_nudges_then_ends_on_the_reply(repo):
    a = _run(repo, SOFT)
    got = [m for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]
    assert a._nudge_limit() == 3
    assert len(got) == 3, [m["content"][:60] for m in got]
    assert len(a.bodies) == 5                    # the step, three nudged rounds, and the reply that ended the turn
    assert a.messages[-1]["role"] == "assistant" and a.messages[-1]["content"] == SOFT[3]


def test_budget_zero_is_unlimited(repo, monkeypatch):
    monkeypatch.setenv("MH_NUDGE_BUDGET", "0")
    a = _run(repo, SOFT)
    got = [m for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]
    assert len(got) > 3, [m["content"][:60] for m in got]


def test_the_budget_can_be_set(repo, monkeypatch):
    monkeypatch.setenv("MH_NUDGE_BUDGET", "1")
    a = _run(repo, SOFT)
    got = [m for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]
    assert len(got) == 1


def test_a_reply_cut_off_at_the_limit_still_continues_when_the_budget_is_used_up(repo):
    def script(n, body):
        if n == 0:
            return _bash(0, "echo one > one.txt"), "stop"
        if n <= 3:
            return {"content": SOFT[n - 1]}, "stop"       # three soft nudges use the budget
        if n == 4:
            return {"content": "A long report that goes on and on and"}, "length"
        return {"content": " ends here."}, "stop"
    a = _scripted(repo, script)
    out = a.send("do the steps one by one")
    assert any("cut off at the output limit" in str(m["content"]) for m in a.messages if m["role"] == "user")
    assert out.endswith("ends here.")


def test_a_skipped_nudge_is_only_logged_at_debug_level(repo, caplog):
    import logging
    with caplog.at_level(logging.DEBUG, logger="meshpool.nudge"):
        a = _run(repo, SOFT)
    assert any("skipped" in r.getMessage() and r.levelno == logging.DEBUG for r in caplog.records)
    assert not [e for e in a.events if "budget" in str(e.get("text", "")).lower() and e.get("type") != "assistant"]


def test_checks_of_the_work_are_never_skipped_by_the_budget(repo):
    """Three "go ahead" nudges spend the budget; a check that still fails after the edit is still sent back."""
    (repo / "tests").mkdir(exist_ok=True)
    def script(n, body):
        if n == 0:
            return _bash(0, "echo x = 2 > mod.py && python3 -m pytest -q nope_dir; exit 1"), "stop"
        if n <= 3:
            return {"content": SOFT[n - 1]}, "stop"
        return {"content": "All done, it works."}, "stop"
    a = _scripted(repo, script)
    a.send("fix mod.py")
    sent = [str(m["content"]) for m in a.messages if m["role"] == "user" and str(m["content"]).startswith("[meshpool]")]
    work = [i for i, m in enumerate(sent) if "The last check after your change failed" in m or "did not work" in m]
    assert work and work[0] >= 3, sent                                  # sent after three soft nudges spent the budget
