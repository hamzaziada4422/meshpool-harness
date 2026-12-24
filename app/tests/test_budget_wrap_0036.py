"""Near the spending limit the turn finishes and answers instead of stopping mid-file (0.0.36 gate: three DCFs of four
stopped at the $5 limit, on 0.0.35 too). No network, no model."""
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
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_AGENT_V3", "1")


class _Task:
    """A turn's usage task whose spend rises by `step` dollars per model call."""
    def __init__(self, budget, step):
        self.budget, self.step, self.calls = budget, step, 0

    def chain(self):
        return [self]

    def spent(self):
        return self.calls * self.step


def _run(tmp_path, monkeypatch, env="1"):
    monkeypatch.setenv("MH_BUDGET_WRAP", env)
    a = Agent(str(tmp_path), mode="auto")
    t = _Task(5.0, 0.4)
    seen, bodies = [], []
    a.emit = lambda e: seen.append(e)

    def post(base, key, body, stream):
        t.calls += 1
        bodies.append(body)
        if not body.get("tools") or body.get("tool_choice") == "none":
            return {"choices": [{"message": {"role": "assistant", "content": "Saved model.xlsx; the scenarios are open."},
                                 "finish_reason": "stop"}], "usage": {}}, False
        n = t.calls
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [
            {"id": f"c{n}", "type": "function", "function": {"name": "write_file", "arguments": json.dumps(
                {"path": f"step{n}.txt", "content": "x"})}}]}, "finish_reason": "tool_calls"}], "usage": {}}, False
    a._post = post
    a._budget_frac = lambda: t.spent() / t.budget                    # the real ledger records nothing for a fake post
    return a, t, seen, bodies


def test_the_turn_wraps_up_before_the_limit_and_answers(tmp_path, monkeypatch):
    a, t, seen, _ = _run(tmp_path, monkeypatch)
    out = a.send("Build the DCF")
    assert "Saved model.xlsx" in out
    assert t.spent() < t.budget                                       # never reached the hard limit
    notes = [m["content"] for m in a.messages if m["role"] == "user" and "spending limit" in str(m["content"])]
    assert any("Finish with what you have" in n for n in notes) and any("Do not call more tools" in n for n in notes)
    assert all(n.startswith("[meshpool]") for n in notes)              # the gateway refuses a tag past the start
    assert any("wrapping up" in str(e.get("text")) for e in seen if e.get("type") == "status")


def test_off_switch_and_one_note_per_stage(tmp_path, monkeypatch):
    a, t, _, _ = _run(tmp_path, monkeypatch, env="0")
    a._budget_frac = lambda: 0.95
    g, n0 = {}, len(a.messages)
    a._budget_wrap(g)
    assert g == {} and len(a.messages) == n0
    monkeypatch.setenv("MH_BUDGET_WRAP", "1")
    a._budget_frac = lambda: 0.85
    a._budget_wrap(g)
    a._budget_wrap(g)
    assert g["budget_wrap"] == 1 and len(a.messages) == n0 + 1


@pytest.mark.parametrize("budget", [0.6, 1.0, 5.0])
def test_the_closing_reply_is_let_through_by_the_real_limit(tmp_path, monkeypatch, budget):
    """The real ledger and the real usage.reserve(): the turn ends with the reply, not with "Spending limit reached"."""
    monkeypatch.setenv("MH_PRICES", '{"*": {"in": 5, "out": 25, "cached": 0.5}}')
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_BUDGET_USD", str(budget))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    seen, n = [], [0]
    (tmp_path / "w").mkdir()
    a = Agent(str(tmp_path / "w"), mode="bypass", emit=seen.append)

    def post(base, key, body, stream):
        n[0] += 1
        u = {"prompt_tokens": sum(len(str(m.get("content") or "")) for m in body["messages"]) // 4 + 6000, "completion_tokens": 300}
        if not body.get("tools") or body.get("tool_choice") == "none":
            return {"choices": [{"message": {"role": "assistant", "content": "plan.md is saved; two parts are open."}, "finish_reason": "stop"}], "usage": u}, False
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{n[0]}", "type": "function", "function": {
            "name": "bash", "arguments": json.dumps({"command": f"seq {n[0]}000 {n[0]}999 | head -c 9000"})}}]}, "finish_reason": "tool_calls"}], "usage": u}, False
    a._post = post
    assert "two parts are open" in a.send("Build it") and n[0] > 2
    assert not [e for e in seen if e["type"] == "error"]
    assert a._task is None or a._budget_frac() <= 1.0
