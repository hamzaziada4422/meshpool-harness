"""OpenHands' long-task layer inside meshpool's own loop: the rolling condenser from the second compaction, the
rule-based finish critic, the requirement re-check for long tasks, notes on plan steps. Scripted, no model."""
import json
import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import compaction as K  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent import critic as CR  # noqa: E402
from meshpool_harness.agent import planning as PL  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    for v in ("MH_ROLLING_SUMMARY", "MH_FINISH_CRITIC", "MH_FINISH_CHECK", "MH_PLAN"):
        monkeypatch.delenv(v, raising=False)


# ---------- the condenser: the rolling prompt from the second compaction ----------------------------------------------

class Seen:
    def __init__(self):
        self.systems, self.users = [], []

    def chat(self, model, messages, **kw):
        self.systems.append(messages[0]["content"])
        self.users.append(messages[-1]["content"])
        return {"choices": [{"message": {"content": "Done: step %d." % len(self.systems)}}]}


def _round(msgs, r, n=8):
    for i in range(n):
        k = r * 100 + i
        msgs.append({"role": "assistant", "content": f"step {k}", "tool_calls": [{
            "id": f"c{k}", "type": "function", "function": {
                "name": "edit", "arguments": json.dumps({"path": f"src/r{r}_{i}.py", "old": "a", "new": "b"})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{k}", "content": "ok"})


def _compactions(client, rounds):
    msgs = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Port the parser."}]
    for r in range(rounds):
        _round(msgs, r)
        assert K.compact_history(msgs, client=client, model="m") is not None
    return msgs


def test_the_first_note_is_short_and_later_notes_roll_forward_by_default():
    c = Seen()
    _compactions(c, 3)
    assert c.systems[0] == K.SYSTEM_SHORT
    assert c.systems[1] == K.SYSTEM and c.systems[2] == K.SYSTEM
    assert "The note written at the last compaction" not in c.users[0]
    assert "Done: step 1." in c.users[1]                       # the previous note, in full, in the second call


def test_rolling_summary_off_switch(monkeypatch):
    monkeypatch.setenv("MH_ROLLING_SUMMARY", "0")
    c = Seen()
    _compactions(c, 3)
    assert set(c.systems) == {K.SYSTEM_SHORT} and "last compaction" not in c.users[2]


def test_rolling_summary_always_on_switch(monkeypatch):
    monkeypatch.setenv("MH_ROLLING_SUMMARY", "1")
    c = Seen()
    _compactions(c, 2)
    assert c.systems[0] == K.SYSTEM


# ---------- the finish critic ------------------------------------------------------------------------------------------

def _is_test(c):
    return "pytest" in c


def test_critic_rules():
    assert "no file has changed" in CR.verdict("Fix the login bug", [], [], 0, _is_test)
    assert CR.verdict("How does the login work?", [], [], 0, _is_test) == ""     # a question needs no change
    cmds = [{"cmd": "pytest -q", "after_edit": 1}]
    assert "after the last test run" in CR.verdict("Fix it", ["a.py"], cmds, 2, _is_test)
    assert CR.verdict("Fix it", ["a.py"], cmds, 1, _is_test) == ""               # the tests ran after the last edit
    assert CR.verdict("Fix it", ["README.md"], cmds, 2, _is_test) == ""          # only a document changed
    assert CR.verdict("Fix it", ["a.py"], [{"cmd": "ls", "after_edit": 0}], 2, _is_test) == ""   # no tests ran


def test_critic_is_on_for_long_tasks_only_and_has_off_and_on_switches(monkeypatch):
    assert CR.enabled(True) and not CR.enabled(False)
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    assert not CR.enabled(True)
    monkeypatch.delenv("MH_FINISH_CHECK")
    monkeypatch.setenv("MH_FINISH_CRITIC", "0")
    assert not CR.enabled(True)
    monkeypatch.setenv("MH_FINISH_CRITIC", "1")
    assert CR.enabled(False)


ASK = "Fix the bug in m.py so f returns 2."


def _agent(tmp_path, steps, ask=ASK):
    proj = tmp_path / "proj"                                  # the sessions folder is outside the project
    proj.mkdir()
    (proj / "m.py").write_text("def f():\n    return 1\n")
    old = time.time() - 300                                    # not touched in this turn
    os.utime(proj / "m.py", (old, old))
    a = Agent(str(proj), mode="auto")
    seq, sent = list(steps) + [{"content": "ok"}] * 6, []

    def post(base, key, body, stream):
        sent.append(body)
        return {"choices": [{"message": seq.pop(0), "finish_reason": "stop"}], "usage": {}}, False
    a._post = post
    from meshpool_harness import hrouter
    a.set_route(hrouter.route(ask, workdir=str(proj), kind="code"), ask)       # tests turn auto routing off
    return a, sent


def _nudges(a):
    return [m["content"] for m in a.messages if m.get("role") == "user"
            and ("no file has changed" in str(m.get("content")) or "nothing was read or changed" in str(m.get("content")) or "after the last test run" in str(m.get("content")))]


def test_an_answer_with_no_change_to_a_request_for_one_is_sent_back_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FINISH_CRITIC", "1")
    a, sent = _agent(tmp_path, [{"content": "Fixed it, everything works."}, {"content": "Really fixed."}])
    a.send(ASK)
    assert len(_nudges(a)) == 1 and len(sent) == 2             # once per turn, then the answer stands


def test_the_critic_is_silent_for_a_short_task_by_default(tmp_path):
    a, sent = _agent(tmp_path, [{"content": "Fixed it."}])
    a.send(ASK)
    # the critic itself says nothing; "Fixed it." without a single step goes back once, by the rule for every chat (work_rule.py)
    assert ["nothing was read or changed" in n for n in _nudges(a)] == [True] and len(sent) == 2
    assert PL.RECHECK not in json.dumps(sent[0]["messages"])   # and no extra words on the request


def test_critic_off_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FINISH_CRITIC", "0")
    a, sent = _agent(tmp_path, [{"content": "Fixed it."}])
    a.send(ASK)
    assert not [n for n in _nudges(a) if "no file has changed" in n]       # the rule for every chat has its own switch


def test_a_long_task_gets_the_critic_and_the_recheck_by_default(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_PLAN", "1")                          # planning decides this task is long
    a, sent = _agent(tmp_path, [{"content": "Fixed it."}, {"content": "Done."}])
    a.send(ASK)
    assert PL.RECHECK in json.dumps(sent[0]["messages"]) and len(_nudges(a)) == 1 and len(sent) == 2


def test_a_long_task_can_turn_both_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_PLAN", "1")
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    a, sent = _agent(tmp_path, [{"content": "Fixed it."}])
    a.send(ASK)
    assert PL.RECHECK not in json.dumps(sent[0]["messages"]) and not _nudges(a)


def _call(i, name, args):
    return {"content": "", "tool_calls": [{"id": f"c{i}", "type": "function", "function": {
        "name": name, "arguments": json.dumps(args)}}]}


def test_source_edited_after_the_last_test_run_is_sent_back(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_FINISH_CRITIC", "1")
    a, sent = _agent(tmp_path, [_call(1, "bash", {"command": "python -m pytest -q"}),
                                _call(2, "edit", {"path": "m.py", "old": "return 1", "new": "return 2"}),
                                {"content": "Fixed."}, {"content": "Fixed and checked."}])
    a.send(ASK)
    assert len([n for n in _nudges(a) if "after the last test run" in n]) == 1


# ---------- the requirement re-check for long tasks --------------------------------------------------------------------

def test_requirement_recheck_rides_with_the_plan_instruction_only(monkeypatch):
    assert PL.RECHECK in PL.instruction()
    monkeypatch.setenv("MH_FINISH_CHECK", "0")
    assert PL.RECHECK not in PL.instruction()
    monkeypatch.setenv("MH_FINISH_CHECK", "1")                  # =1: it is in the system prompt, not said twice
    assert PL.RECHECK not in PL.instruction()


# ---------- notes on plan steps ----------------------------------------------------------------------------------------

def test_plan_step_notes_are_kept_and_shown():
    todos = [{"content": "port parser", "status": "in_progress", "notes": "uses the v1 cache"},
             {"content": "run tests", "status": "pending"}]
    assert "Note: uses the v1 cache" in PL.reminder(todos)
    assert PL.state(todos)["items"][0]["notes"] == "uses the v1 cache" and "notes" not in PL.state(todos)["items"][1]
    schema = core.T.SCHEMAS["todo_write"]["function"]["parameters"]["properties"]["items"]["items"]["properties"]
    assert "notes" in schema
