"""Long tasks, after OpenHands: the stuck patterns of its stuck detector and its rolling summarizing condenser, in
meshpool's own loop (agent/core.py _stuck_cycle, agent/compaction.py). Scripted, no model."""
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import compaction as K  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402

N = 10


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.delenv("MH_STUCK_PATTERNS", raising=False)


def _step(i, name, args):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function",
                                           "function": {"name": name, "arguments": json.dumps(args)}}]}


def _ran(tmp_path, steps, result):
    """How many of the scripted calls really ran (the rest were refused by a guard)."""
    (tmp_path / "m.py").write_text("x = 1\n")
    a = Agent(str(tmp_path), mode="auto")
    seq, ran = list(steps) + [{"content": "done"}] * 5, []
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "stop"}],
                                                "usage": {}}, False)

    def run_tool(c, cut=False):
        f = c["function"]
        ran.append(f["name"])
        return result(f["name"], json.loads(f["arguments"]), len(ran))
    a._run_tool = run_tool
    a.send("do it")
    return len(ran), a


# ---------- the stuck detector's patterns ------------------------------------------------------------------------------
# Replayed against meshpool 0.0.24 before this change, the looping call ran 10 times out of 10 in each of these.

def test_the_same_call_with_the_same_result_runs_three_times_not_ten(tmp_path):
    n, a = _ran(tmp_path, [_step(i, "web_fetch", {"url": "https://x.test/a"}) for i in range(N)],
                lambda *x: "page text A")
    assert n == 3
    refused = [m["content"] for m in a.messages if m.get("role") == "tool"][3]
    assert refused.startswith("[meshpool] Not run: this exact call has run three times")


def test_the_same_call_failing_three_times_is_stopped_whatever_the_error_says(tmp_path):
    for name in ("web_fetch", "mcp__jira__create_issue"):
        n, _ = _ran(tmp_path, [_step(i, name, {"q": "a"}) for i in range(N)],
                    lambda nm, a, k: f"ERROR: request {k} timed out after {k * 3.1:.1f}s")
        assert n == 3, name


def test_two_calls_taking_turns_with_the_same_results_are_stopped(tmp_path):
    steps = [_step(i, ["web_search", "web_fetch"][i % 2], {"query": "q"} if i % 2 == 0 else {"url": "https://x"})
             for i in range(N)]
    n, a = _ran(tmp_path, steps, lambda nm, a, k: "same " + nm)
    assert n == 6
    assert "going round in a circle" in [m["content"] for m in a.messages if m.get("role") == "tool"][6]


def test_work_that_changes_is_never_refused(tmp_path):
    # different results each time (a search that pages on), a poll, and a call after a file changed
    n, _ = _ran(tmp_path, [_step(i, "web_fetch", {"url": "https://x"}) for i in range(N)], lambda nm, a, k: f"page {k}")
    assert n == N
    a = Agent(str(tmp_path), mode="auto")                  # a poll may repeat (meshpool's read guard has its own rule)
    runs = [("mcp__ci__wait_for_job:{}", "h", 0, False, "running", None, False)] * 3
    assert a._stuck_cycle("mcp__ci__wait_for_job", "mcp__ci__wait_for_job:{}", runs, 0) == ""
    assert a._stuck_cycle("mcp__x__make", "mcp__x__make:{}", [("mcp__x__make:{}",) + r[1:] for r in runs], 0)
    steps = []
    for i in range(4):
        steps.append(_step(10 + i, "web_fetch", {"url": "https://x"}))
        steps.append(_step(20 + i, "write_file", {"path": "m.py", "content": f"x = {i}\n"}))

    def res(nm, a, k):
        if nm == "write_file":
            Path(tmp_path / "m.py").write_text(a["content"])
            return "Wrote m.py"
        return "same page"
    (tmp_path / "m.py").write_text("x = 1\n")
    a = Agent(str(tmp_path), mode="auto")
    seq, ran = steps + [{"content": "done"}] * 3, []
    a._post = lambda base, key, body, stream: ({"choices": [{"message": seq.pop(0), "finish_reason": "stop"}],
                                                "usage": {}}, False)

    def run_tool(c, cut=False):
        f = c["function"]
        ran.append(f["name"])
        if f["name"] == "write_file":
            a.ws.edits += 1                       # what the real edit tool counts
        return res(f["name"], json.loads(f["arguments"]), len(ran))
    a._run_tool = run_tool
    a.send("do it")
    assert ran.count("web_fetch") == 4             # an edit in between: rerunning is progress


def test_it_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_STUCK_PATTERNS", "0")
    n, _ = _ran(tmp_path, [_step(i, "web_fetch", {"url": "https://x.test/a"}) for i in range(N)], lambda *x: "same")
    assert n == N


# ---------- the rolling condenser --------------------------------------------------------------------------------------

class Faithful:
    """A summarizer that keeps every fact it is shown (lines like "FACT 3: the parser keeps its cache"), as a good model
    would: what it never sees, it cannot keep."""
    def __init__(self, fail_on=()):
        self.calls, self.fail_on = 0, set(fail_on)

    def chat(self, model, messages, **kw):
        self.calls += 1
        if self.calls in self.fail_on:
            raise RuntimeError("model down")
        facts = list(dict.fromkeys(re.findall(r"FACT \d+: [a-z0-9 ]+?\.", messages[-1]["content"])))
        return {"choices": [{"message": {"content": "Done:\n" + "\n".join(facts)}}]}


def _round(msgs, r, n=8):
    for i in range(n):
        k = r * 100 + i
        msgs.append({"role": "assistant", "content": f"FACT {k}: decided to keep the parser cache for round {r} item {i}.",
                     "tool_calls": [{"id": f"c{k}", "type": "function", "function": {
                         "name": "edit", "arguments": json.dumps({"path": f"src/r{r}_{i}.py", "old": "a", "new": "b"})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{k}", "content": "ok"})


def _long_task(client, rounds=6, monkeypatch=None):
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Port the parser to v2."}]
    for r in range(rounds):
        _round(msgs, r)
        assert K.compact_history(msgs, client=client, model="m") is not None
    return msgs, "\n".join(K._text(m.get("content")) for m in msgs)


def test_files_survive_many_compactions_by_default():
    """The rule-based facts roll forward without the rolling model summary (its default is off until measured)."""
    msgs, text = _long_task(Faithful(), rounds=6)
    assert "src/r0_0.py" in text and "src/r4_0.py" in text      # files changed since the start, not just lately
    assert msgs[1]["content"] == "Port the parser to v2."


def test_facts_and_files_survive_many_compactions(monkeypatch):
    monkeypatch.setenv("MH_ROLLING_SUMMARY", "1")               # the rolling summary, measured before it is the default
    msgs, text = _long_task(Faithful(), rounds=6)
    kept = set(re.findall(r"FACT (\d+):", text))
    first_round = {str(i) for i in range(8)}
    assert first_round <= kept                                  # facts from the first steps, after 6 compactions
    assert "src/r0_0.py" in text and "src/r4_0.py" in text      # files changed since the start, not just lately
    assert msgs[1]["content"] == "Port the parser to v2."       # the task word for word
    assert sum(1 for m in msgs if K._text(m.get("content")).startswith(K.MARK)) == 1   # one note, rolled forward


def test_a_failed_summary_keeps_the_previous_one():
    msgs, text = _long_task(Faithful(fail_on={2, 3, 4}), rounds=2)   # the 2nd compaction: every try fails
    assert "FACT 0:" in text and "FACT 2:" in text                   # the 1st note's facts are still there


def test_a_summary_call_too_long_is_tried_on_a_smaller_log():
    class Small(Faithful):
        def chat(self, model, messages, **kw):
            if len(messages[-1]["content"]) > 10000:
                self.calls += 1
                raise RuntimeError("context length exceeded")
            return super().chat(model, messages, **kw)
    c = Small()
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "task"}]
    for r in range(2):
        _round(msgs, r, n=40)
    out = K.summarize(msgs[2:-10], "task", c, "m", win=None)
    assert c.calls >= 1 and out.startswith("Done:")              # a smaller log got through


def test_the_note_asks_for_the_state_openhands_tracks():
    for head in ("Plan (each item with its id and status", "Code state", "Tests", "Pending", "Requirements added later"):
        assert head in K.SYSTEM
    assert "do not repeat it" in K.SYSTEM                       # the task is kept word for word: never restated
