"""The escalation notes speak to the kind of task: an office deliverable is told to build the file from what it has and
list the open points, a code task to patch and run its check (EGX run, Dec 2026: a DCF memo turn was told to "fix what
it shows with a small patch" and "not write new probe scripts")."""
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core  # noqa: E402

_CODE_WORDS = ("patch", "probe script", "python -c", "apply_patch")


@pytest.fixture(autouse=True)
def _home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))


def _agent(tmp_path, profile):
    return core.Agent(str(tmp_path), mode="auto", profile=profile, sessions_dir=str(tmp_path / "s"))


def _office_call(a):
    a.messages.append({"role": "assistant", "content": "", "tool_calls": [
        {"id": "c1", "type": "function", "function": {"name": "mcp__meshpool-office__dcf_from_scanned",
                                                      "arguments": "{}"}}]})
    a.messages.append({"role": "tool", "tool_call_id": "c1", "content": "ok"})


def _notes(a):
    now = time.time()
    g = {"t0": now - 200, "np": 12, "np_x": 12, "msg0": 0}
    soft = a._budget_escalation(g, {"out": 1000})
    g["t0"] = now - 400
    hard = a._budget_escalation(g, {"out": 1000})
    r = {"rseq": 2, "msg0": 0}
    refuse = a._refusal_escalation(r)
    f = {"fseq": 4, "msg0": 0}
    fail = a._failure_escalation(f)
    return soft, hard, refuse, fail


def test_a_work_chat_is_told_to_build_the_deliverable_and_list_open_points(tmp_path):
    a = _agent(tmp_path, "work")
    assert a._deliverable_task({})
    soft, hard, refuse, fail = _notes(a)
    assert "build the deliverable now from what you already have" in soft and "open points" in soft
    assert "Tools are off now" in hard and "open points" in hard
    assert "refused 2 times" in refuse and "build or change the file" in refuse
    assert "4 calls all failed" in fail and "open point" in fail
    for note in (soft, hard, refuse, fail):
        assert note and not any(w in note.lower() for w in _CODE_WORDS), note


def test_a_code_chat_that_called_the_office_tools_is_a_deliverable_turn(tmp_path):
    a = _agent(tmp_path, "code")
    assert not a._deliverable_task({"msg0": 0})
    _office_call(a)
    assert a._deliverable_task({"msg0": 0})
    assert not a._deliverable_task({"msg0": len(a.messages)})      # only this turn's calls count
    soft = _notes(a)[0]
    assert "build the deliverable" in soft and "patch" not in soft


def test_a_code_task_keeps_the_patch_and_check_wording(tmp_path):
    a = _agent(tmp_path, "code")
    soft, hard, refuse, fail = _notes(a)
    assert "Converge now" in soft and "small patch" in soft and "probe scripts" in soft
    assert "what you changed, what works" in hard
    assert "apply_patch" in refuse
    assert "python -c" in fail
