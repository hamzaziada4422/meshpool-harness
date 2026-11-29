"""0.0.21 step 2: delegate_task as a task graph. Steps with depends_on run in order (independent ones at once), each
gets the reports of the steps it builds on and sees their changes, a done_when command checks a step when it reports
(one more try when it fails), and the steps that depend on a failed one are skipped so the chat can replan. No
network, no model: a fake model answers the chat's sub-agents (as in test_delegate.py)."""
import json
import threading
import time

import pytest

from meshpool_harness.agent import core as K
from meshpool_harness.agent import delegate as D


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("MH_SANDBOX", "0")
    for k in ("MH_SUBAGENTS", "MH_SUBAGENT_MODEL", "MH_SUBAGENT_ACCESS", "MH_SUBAGENT_PARALLEL", "MH_SUBAGENT_STEPS",
              "MH_SUBAGENT_MINUTES", "MH_SUBAGENT_AUTO_APPROVE", "MH_SUBAGENT_BACKGROUND", "MH_SUBAGENT_DEPTH",
              "MH_SUBAGENT_SUMMARY_CHARS"):
        monkeypatch.delenv(k, raising=False)
    (tmp_path / "proj").mkdir()
    return tmp_path / "proj"


def _msg(content="", calls=None):
    m = {"role": "assistant", "content": content}
    if calls:
        m["tool_calls"] = [{"id": f"c{i}-{time.time_ns()}", "type": "function",
                            "function": {"name": n, "arguments": json.dumps(a)}} for i, (n, a) in enumerate(calls)]
    return {"choices": [{"message": m, "finish_reason": "tool_calls" if calls else "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 10}}, False


def _goal(body):
    return next(m["content"] for m in body["messages"][1:] if m["role"] == "user")


def _fake(monkeypatch, child):
    def post(self, base, key, body, stream):
        return child(body) if "You are a focused sub-agent" in body["messages"][0]["content"] else _msg("parent done")
    monkeypatch.setattr(K.Agent, "_post", post)


def _data(out):
    return json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))


# ---------- the order ------------------------------------------------------------------------------------------------
def test_waves_run_independent_steps_together_and_the_rest_in_order():
    rows = [{"goal": "g", "id": "a"}, {"goal": "g", "id": "b"}, {"goal": "g", "id": "c", "depends_on": ["a", "b"]},
            {"goal": "g", "id": "d", "depends_on": ["c"]}, {"goal": "g"}]
    assert D.waves(rows) == [[0, 1, 4], [2], [3]]
    assert D.waves([{"goal": "x"}, {"goal": "y"}]) == [[0, 1]]          # no depends_on: all at once, as before


@pytest.mark.parametrize("tasks,msg", [
    ([{"goal": "Write the parser module", "id": "a"}, {"goal": "Write the lexer module", "id": "a"}], "Two tasks"),
    ([{"goal": "Write the parser module", "depends_on": ["lexer"]}], "no task has that id"),
    ([{"goal": "Write the parser module", "id": "p", "depends_on": ["p"]}], "depends on itself"),
    ([{"goal": "Write the parser module", "id": "p", "depends_on": ["l"]},
      {"goal": "Write the lexer module", "id": "l", "depends_on": ["p"]}], "circle"),
])
def test_a_broken_graph_is_refused_before_anything_starts(tasks, msg):
    with pytest.raises(ValueError, match=msg):
        D.check_goals(tasks)


# ---------- running --------------------------------------------------------------------------------------------------
def test_a_step_starts_after_the_ones_it_builds_on_and_sees_their_reports_and_changes(monkeypatch, _env):
    order, systems, lock = [], {}, threading.Lock()

    def child(body):
        goal, sysmsg = _goal(body), body["messages"][0]["content"]
        with lock:
            systems.setdefault(goal[:20], sysmsg)
        if any(m["role"] == "tool" for m in body["messages"]):
            with lock:
                order.append(goal[:20])
            return _msg(f"report: {goal[:30]} done, wrote its file")
        name = "api.py" if "API" in goal else "schema.sql" if "schema" in goal else "docs.md"
        return _msg(calls=[("write_file", {"path": name, "content": "made by " + goal[:20]})])
    _fake(monkeypatch, child)
    a = K.Agent(str(_env), mode="auto")
    out, ok = D.run_tool(a, {"tasks": [
        {"goal": "Write the database schema file", "id": "schema"},
        {"goal": "Write the API module over the schema", "id": "api", "depends_on": ["schema"]},
        {"goal": "Write the user docs for the project", "id": "docs"}]})
    assert ok
    data = _data(out)
    assert [r["status"] for r in data["results"]] == ["completed", "completed", "completed"]
    assert order.index("Write the API module") > order.index("Write the database s")
    api_sys = systems["Write the API module"]
    assert "THE STEPS THIS TASK BUILDS ON" in api_sys and "report: Write the database schema" in api_sys
    assert (_env / "schema.sql").exists() and (_env / "api.py").exists() and (_env / "docs.md").exists()


def test_a_done_check_that_passes_is_reported(monkeypatch, _env):
    def child(body):
        if any(m["role"] == "tool" for m in body["messages"]):
            return _msg("wrote out.txt")
        return _msg(calls=[("write_file", {"path": "out.txt", "content": "ok"})])
    _fake(monkeypatch, child)
    a = K.Agent(str(_env), mode="auto")
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Write out.txt with ok in it", "done_when": "test -f out.txt"}]})
    r = _data(out)["results"][0]
    assert ok and r["status"] == "completed" and r["done_check"]["passed"] is True and r["done_check"]["tries"] == 1
    assert "done check passed" in out


def test_a_failed_done_check_gets_one_more_try_with_its_output(monkeypatch, _env):
    seen_fix = []

    def child(body):
        users = [m["content"] for m in body["messages"] if m["role"] == "user"]
        if any("The done check for this task failed" in u for u in users):
            seen_fix.append(users[-1])
            if body["messages"][-1]["role"] == "tool":
                return _msg("fixed: wrote out.txt")
            return _msg(calls=[("write_file", {"path": "out.txt", "content": "ok"})])
        return _msg("done (but nothing written yet)")
    _fake(monkeypatch, child)
    a = K.Agent(str(_env), mode="auto")
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Write out.txt with ok in it", "done_when": "test -f out.txt"}]})
    r = _data(out)["results"][0]
    assert r["status"] == "completed" and r["done_check"] == {**r["done_check"], "passed": True, "tries": 2}
    assert seen_fix and "test -f out.txt" in seen_fix[0] and "[exit 1]" in seen_fix[0]


def test_a_step_that_fails_its_check_twice_skips_its_dependents_and_asks_for_a_replan(monkeypatch, _env):
    started = []

    def child(body):
        started.append(_goal(body)[:20])
        return _msg("I could not make the tests pass.")
    _fake(monkeypatch, child)
    a = K.Agent(str(_env), mode="auto")
    out, ok = D.run_tool(a, {"tasks": [
        {"goal": "Fix the failing parser tests", "id": "fix", "done_when": "false"},
        {"goal": "Release notes for the parser fix", "id": "notes", "depends_on": ["fix"]},
        {"goal": "Update the README badges", "id": "badges"}]})
    data = _data(out)
    fix, notes, badges = data["results"]
    assert fix["status"] == "failed" and fix["exit_reason"] == "done_check_failed"
    assert fix["done_check"]["passed"] is False and fix["done_check"]["tries"] == 2
    assert notes["status"] == "skipped" and notes["exit_reason"] == "dependency_failed"
    assert "Not started: it depends on task 1 (fix) failed its done check" in out
    assert badges["status"] == "completed"                    # an independent step is not held back
    assert "Release notes" not in " ".join(started)          # the skipped step never ran
    assert "Replan" in data["note"]


def test_a_done_check_that_cannot_run_is_noted_not_failed(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "read")
    _fake(monkeypatch, lambda b: _msg("read the files"))
    a = K.Agent(str(_env), mode="auto")
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Read the code and list modules", "done_when": "true"}]})
    r = _data(out)["results"][0]
    assert r["status"] == "completed" and r["done_check"]["passed"] is None and "cannot run commands" in r["done_check"]["output"]


# ---------- second review of step 2 ----------------------------------------------------------------------------------
def test_stop_while_a_done_check_runs_is_not_a_failed_check(monkeypatch, _env):
    _fake(monkeypatch, lambda b: _msg("report written"))
    a = K.Agent(str(_env), mode="auto")
    box = {}
    orig = D.Delegation._run_check

    def stop_during(self, ag, cmd, rec):
        self.stop_all("Stop")                        # Stop lands while the check runs
        return orig(self, ag, cmd, rec)
    monkeypatch.setattr(D.Delegation, "_run_check", stop_during)
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Run the long build and report", "id": "b", "done_when": "sleep 5"},
                                       {"goal": "Write the release notes after it", "depends_on": ["b"]}]})
    r = _data(out)["results"]
    assert r[0]["status"] == "completed" and r[0]["done_check"]["passed"] is None
    assert "stopped" in r[0]["done_check"]["output"] and "FAILED" not in out
    assert r[1]["status"] == "interrupted"            # a stop, not a failure to replan
    assert "Replan" not in out


def test_a_schema_task_keeps_its_json_reply_with_a_done_check(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "read")          # the check cannot run: nothing is added to the JSON
    _fake(monkeypatch, lambda b: _msg('{"count": 3}'))
    a = K.Agent(str(_env), mode="auto")
    out, _ = D.run_tool(a, {"tasks": [{"goal": "Count the modules in src and answer in JSON",
                                       "output_schema": {"type": "object", "required": ["count"],
                                                         "properties": {"count": {"type": "integer"}}},
                                       "done_when": "true"}]})
    r = _data(out)["results"][0]
    assert r["schema_valid"] is True and r["done_check"]["passed"] is None
    assert "Done check" not in out.split("```json")[0]                        # the reply stays the JSON alone


def test_a_check_that_needs_approval_holds_the_next_step_and_says_why(monkeypatch, _env):
    started = []

    def child(body):
        started.append(_goal(body)[:20])
        return _msg("done")
    _fake(monkeypatch, child)
    a = K.Agent(str(_env), mode="ask", approve=lambda *x: ("no", ""))
    out, _ = D.run_tool(a, {"tasks": [{"goal": "Fix the failing unit tests", "id": "fix", "done_when": "rm -rf build"},
                                      {"goal": "Write the changelog entry for it", "depends_on": ["fix"]}]})
    r = _data(out)["results"]
    assert r[0]["done_check"]["passed"] is None and "cannot ask for approval" in r[0]["done_check"]["output"]
    assert r[1]["status"] == "skipped" and "could not be checked" in out
    assert "Write the changelog" not in " ".join(started)
    assert "user denied" not in out.lower()


def test_two_identical_tasks_with_one_id_are_refused_and_long_ids_match():
    with pytest.raises(ValueError, match="Two tasks"):
        D.check_goals([{"goal": "Write the parser module", "id": "p"}, {"goal": "Write the parser module", "id": "p"}])
    long = "x" * 80
    rows = D.check_goals([{"goal": "Write the parser module", "id": long},
                          {"goal": "Write the lexer module", "depends_on": [long]}])
    assert D.waves(rows) == [[0], [1]]
