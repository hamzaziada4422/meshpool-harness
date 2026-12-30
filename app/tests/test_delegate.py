"""delegate_task: Hermes-style sub-agents for Meshpool's own agent (agent/delegate.py). No network, no model: a fake
model answers the chat and its sub-agents (told apart by the sub-agent block in their system prompt)."""
import itertools
import json
import os
import signal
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
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))       # sub-agent sessions: never the real data folder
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


def _is_child(body):
    return "You are a focused sub-agent" in body["messages"][0]["content"]


def _goal(body):
    return next(m["content"] for m in body["messages"][1:] if m["role"] == "user")


def fake(monkeypatch, child, parent=None, seen=None):
    """child(body) -> reply for sub-agents; parent defaults to: delegate once, then finish with what came back."""
    def post(self, base, key, body, stream):
        if seen is not None:
            seen.append({"child": _is_child(body), "tools": sorted(t["function"]["name"] for t in body["tools"]),
                         "model": body["model"], "system": body["messages"][0]["content"]})
        if _is_child(body):
            return child(body)
        return (parent or (lambda b: _msg("parent done")))(body)
    monkeypatch.setattr(K.Agent, "_post", post)


def _agent(proj, **kw):
    return K.Agent(str(proj), mode=kw.pop("mode", "auto"), **kw)


def test_a_batch_runs_in_parallel_reports_back_and_counts_toward_the_chat(monkeypatch, _env):
    seen, events = [], []
    fake(monkeypatch, lambda b: _msg(f"report for: {_goal(b)[:40]}"), seen=seen)
    a = _agent(_env, emit=events.append)
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Research company Acme pricing", "context": "B2B only"},
                                       {"goal": "Research company Globex pricing"}]})
    assert ok and "2 sub-agent report(s)" in out and "report for: Research company Acme" in out
    assert "report for: Research company Globex" in out
    data = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))
    assert [r["status"] for r in data["results"]] == ["completed", "completed"]
    assert a.usage["in"] == 200 and a.usage["calls"] == 2           # the chat pays for its sub-agents
    kinds = [(e["kind"], e["index"]) for e in events if e["type"] == "subagent"]
    assert ("start", 0) in kinds and ("done", 1) in kinds
    child_sys = [s["system"] for s in seen if s["child"]][0]
    assert "YOUR TASK:" in child_sys and str(_env) in child_sys     # fresh context: goal, context, workspace
    assert "B2B only" in [s["system"] for s in seen if s["child"] and "Acme" in s["system"]][0]


def test_children_get_the_chats_tools_minus_the_blocked_ones(monkeypatch, _env):
    seen = []
    fake(monkeypatch, lambda b: _msg("ok"), seen=seen)
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at the project files"}]})
    tools = [s["tools"] for s in seen if s["child"]][0]
    assert "bash" in tools and "write_file" in tools                 # the chat's own tools
    assert "ask_user" not in tools and "delegate_task" not in tools  # needs a person; depth limit 1
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "read")
    seen.clear()
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at the project files"}]})
    tools = [s["tools"] for s in seen if s["child"]][0]
    assert "bash" not in tools and "write_file" not in tools and "read_file" in tools


def test_what_would_need_a_yes_is_refused_unless_self_approval_is_on(monkeypatch, _env):
    def child(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("result: " + b["messages"][-1]["content"][:80])
        return _msg("", [("bash", {"command": "touch hi"})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(_agent(_env, mode="ask"), {"tasks": [{"goal": "Run the echo command"}]})
    assert "sub-agents cannot ask for approval" in out
    monkeypatch.setenv("MH_SUBAGENT_AUTO_APPROVE", "1")
    out, _ = D.run_tool(_agent(_env, mode="ask"), {"tasks": [{"goal": "Run the echo command"}]})
    assert "[exit 0]" in out and "cannot ask" not in out


def test_depth_two_lets_children_delegate_once_more(monkeypatch, _env):
    seen = []
    fake(monkeypatch, lambda b: _msg("ok"), seen=seen)
    monkeypatch.setenv("MH_SUBAGENT_DEPTH", "2")
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Plan and split the review"}]})
    assert "delegate_task" in [s["tools"] for s in seen if s["child"]][0]
    a = _agent(_env)
    a._delegate_depth = 2
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Go one level deeper"}]})
    assert not ok and "depth limit" in out


def test_goals_are_checked_and_batches_capped(_env):
    a = _agent(_env)
    assert "placeholder" in D.run_tool(a, {"tasks": [{"goal": "TODO"}]})[0]
    assert "too short" in D.run_tool(a, {"tasks": [{"goal": "do it"}, {"goal": "Review the parser module"}]})[0]
    out, ok = D.run_tool(a, {"tasks": [{"goal": f"Review file number {i} carefully"} for i in range(13)]})
    assert not ok and "Too many tasks" in out


def test_output_schema_is_checked_with_one_correction(monkeypatch, _env):
    replies = iter(['{"name": "Acme"}', '{"name": "Acme", "price": 20}'])
    fake(monkeypatch, lambda b: _msg(next(replies)))
    sch = {"type": "object", "required": ["name", "price"], "properties": {"price": {"type": "number"}}}
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find Acme's price", "output_schema": sch}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert ok and r["schema_valid"] and r["schema_retries"] == 1 and '"price": 20' in out


def test_a_long_report_is_capped_and_kept_in_full_in_a_file(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_SUMMARY_CHARS", "2000")
    fake(monkeypatch, lambda b: _msg("A" * 1500 + "MIDDLE" + "Z" * 1500))
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Write a long report"}]})
    assert "MIDDLE" not in out.split("```json")[0] and "characters left out" in out
    path = out.split("The full report is in ")[1].split(" (read it")[0]
    assert "MIDDLE" in open(path).read()


def test_plan_mode_and_settings_off_leave_no_delegate_task(monkeypatch, _env):
    a = _agent(_env)
    assert "delegate_task" in [t["function"]["name"] for t in a.tool_schemas()]
    a.plan = True
    assert "delegate_task" not in [t["function"]["name"] for t in a.tool_schemas()]
    a.plan = False
    monkeypatch.setenv("MH_SUBAGENTS", "0")
    assert "delegate_task" not in [t["function"]["name"] for t in a.tool_schemas()]
    assert "off in Settings" in D.run_tool(a, {"tasks": [{"goal": "Research Acme"}]})[0]


def test_the_chat_calls_it_as_a_tool_end_to_end(monkeypatch, _env):
    def parent(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("summary: " + b["messages"][-1]["content"][:60])
        return _msg("", [("delegate_task", {"tasks": [{"goal": "Research company Acme"}]})])
    fake(monkeypatch, lambda b: _msg("acme sells widgets"), parent=parent)
    a = _agent(_env, mode="ask", approve=lambda *x: pytest.fail("delegating must not ask"))
    assert "1 sub-agent report" in a.send("research acme")


def test_children_use_the_chats_mcp_tools_minus_memory_scheduling_and_sub_agents():
    class Mcp:
        last_images = ["img"]

        def schemas(self):
            return [{"function": {"name": n}} for n in ("mcp__meshpool-assistant__memory_save",
                                                         "mcp__meshpool-assistant__schedule_task",
                                                         "mcp__meshpool-assistant__run_subtasks",
                                                         "mcp__meshpool-assistant__search_chats",
                                                         "mcp__meshpool-office__make_document")]

        def has(self, name):
            return True

        def call(self, name, args):
            return "made", False
    c = D.ChildMcp(Mcp())
    assert [s["function"]["name"] for s in c.schemas()] == ["mcp__meshpool-office__make_document"]
    assert not c.has("mcp__meshpool-assistant__memory_save") and c.has("mcp__meshpool-office__make_document")
    assert c.call("mcp__meshpool-office__make_document", {}) == ("made", False) and c.last_images == ["img"]


def test_children_never_read_outside_the_project_even_in_full_access(monkeypatch, _env, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("KEY")

    def child(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("got: " + b["messages"][-1]["content"][:120])
        return _msg("", [("read_file", {"path": str(secret)})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(_agent(_env, mode="auto"), {"tasks": [{"goal": "Read the secret file"}]})
    assert "only read inside the project" in out and "KEY" not in out.split("```json")[0]


def test_children_follow_the_chats_mode_and_plan_mode_as_they_change(monkeypatch, _env):
    a = _agent(_env, mode="auto")

    def child(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("result: " + b["messages"][-1]["content"][:100])
        a.mode = "ask"                                              # the user tightens it while the sub-agent works
        return _msg("", [("bash", {"command": "echo hi > made.txt"})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(a, {"tasks": [{"goal": "Make the file"}]})
    assert "cannot ask for approval" in out and not (_env / "made.txt").exists()
    a.mode = "auto"

    def child2(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("result: " + b["messages"][-1]["content"][:100])
        a.plan = True
        return _msg("", [("write_file", {"path": "x.txt", "content": "x"})])
    fake(monkeypatch, child2)
    out, _ = D.run_tool(a, {"tasks": [{"goal": "Write the file"}]})
    assert "plan mode" in out and not (_env / "x.txt").exists()


def test_read_and_edit_access_means_no_commands(monkeypatch, _env):
    seen = []
    fake(monkeypatch, lambda b: _msg("ok"), seen=seen)
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")                # saved by 0.0.5 as "Read and edit files"
    D.run_tool(_agent(_env, mode="auto"), {"tasks": [{"goal": "Tidy the docs folder"}]})
    tools = [x["tools"] for x in seen if x["child"]][0]
    assert "write_file" in tools and "edit" in tools and "bash" not in tools and "bash_many" not in tools


def test_nested_sub_agents_tokens_reach_the_chat(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_DEPTH", "2")

    def child(b):
        names = [t["function"]["name"] for t in b["tools"]]
        if "delegate_task" in names and b["messages"][-1]["role"] == "user":
            return _msg("", [("delegate_task", {"tasks": [{"goal": "Check the second file"}]})])
        return _msg("ok")
    fake(monkeypatch, child)
    a = _agent(_env)
    D.run_tool(a, {"tasks": [{"goal": "Check both files"}]})
    assert a.usage["calls"] == 3                                     # child twice, grandchild once


def test_only_goals_that_are_nothing_but_a_placeholder_are_refused(_env):
    assert D.check_goals([{"goal": "Add a <title> tag to every page"}, {"goal": 'Fix format("{user_name}")'}])
    with pytest.raises(ValueError, match="placeholder"):
        D.check_goals([{"goal": "<goal>"}])
    with pytest.raises(ValueError, match="placeholder"):
        D.check_goals([{"goal": "{task}"}])


def test_stop_during_delegation_returns_the_finished_reports(monkeypatch, _env):
    n = itertools.count()

    def child(b):
        if "slow" in _goal(b):
            time.sleep(0.2)
            # never finishes on its own: a new pattern each step, so the repeat guards (which end a looping turn after
            # ~14 refused steps, under 3 s on a fast runner) never fire before Stop does
            return _msg("", [("glob", {"pattern": f"*{next(n)}*"})])
        return _msg("fast report: acme sells widgets")

    def parent(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("unreachable")
        return _msg("", [("delegate_task", {"tasks": [{"goal": "Research fast Acme"}, {"goal": "Research slow Globex"}]})])
    fake(monkeypatch, child, parent=parent)
    a = _agent(_env)
    threading.Timer(3.0, a.stop).start()          # after the fast child is surely done, even on a loaded machine
    t0 = time.time()
    a.send("research both")
    assert time.time() - t0 < 20
    tool = [m["content"] for m in a.messages if m.get("role") == "tool"][-1]
    assert "fast report: acme sells widgets" in tool and "stopped by Stop" in tool    # not "Not run"


def test_nested_sub_agents_follow_the_chats_mode_too(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_DEPTH", "2")
    a = _agent(_env, mode="auto")

    def child(b):
        names = [t["function"]["name"] for t in b["tools"]]
        if "delegate_task" in names and b["messages"][-1]["role"] == "user":
            return _msg("", [("delegate_task", {"tasks": [{"goal": "Make the file as the grandchild"}]})])
        if "delegate_task" in names:
            return _msg("child done: " + b["messages"][-1]["content"][:400])
        if b["messages"][-1]["role"] == "tool":
            return _msg("grandchild result: " + b["messages"][-1]["content"][:100])
        a.mode = "ask"                                              # the user tightens the chat meanwhile
        return _msg("", [("bash", {"command": "echo x > nested.txt"})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(a, {"tasks": [{"goal": "Delegate the file work"}]})
    assert "cannot ask for approval" in out and not (_env / "nested.txt").exists()


def test_progress_steps_are_live_only_and_do_not_crowd_the_saved_transcript(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as API
    s = API.Session.__new__(API.Session)
    s.lock, s.id, s.agent, s.events = threading.RLock(), "keep-test", None, []
    monkeypatch.setattr(API, "SESSIONS", tmp_path)
    s.events = [{"type": "user", "text": "hi", "i": 0}] + [
        {"type": "subagent", "kind": "tool", "text": "step", "i": n} for n in range(1, 4000)] + [
        {"type": "subagent", "kind": "done", "text": "completed", "i": 4000}]
    s._persist()
    from meshpool_harness import session_store as SS
    saved = SS.TranscriptLog(tmp_path / "keep-test").read()["events"]
    assert saved[0]["text"] == "hi" and len(saved) == 2 and saved[-1]["kind"] == "done"



def test_ctrl_c_in_the_terminal_stops_the_sub_agents_before_it_goes_on(monkeypatch, _env):
    import _thread
    calls = []

    def child(b):
        calls.append(time.time())
        if len(calls) == 2:                                         # Ctrl+C while a sub-agent is surely running
            if os.name == "nt":                                     # (PA-skills-13)
                _thread.interrupt_main()
            else:
                # a real SIGINT, as a terminal sends: it wakes the main thread out of its wait for the sub-agents.
                # interrupt_main only sets a flag that a blocked wait does not see, so under load the sub-agents
                # could reach their step limit and return first ("DID NOT RAISE" in a full parallel run)
                os.kill(os.getpid(), signal.SIGINT)
        time.sleep(0.15)
        return _msg("", [("glob", {"pattern": "*"})])               # never finishes on its own
    fake(monkeypatch, child)
    a = _agent(_env)
    old = signal.signal(signal.SIGINT, signal.default_int_handler)   # an xdist worker may not raise on SIGINT
    try:
        with pytest.raises(KeyboardInterrupt):
            D.run_tool(a, {"tasks": [{"goal": "List files again and again"}, {"goal": "List files once more, slowly"}]})
    finally:
        signal.signal(signal.SIGINT, old)
    t_back = time.time()
    time.sleep(1.0)
    assert not [c for c in calls if c > t_back + 0.2]               # nothing runs on after Ctrl+C


def test_sub_agent_sessions_are_never_a_chat_to_resume_or_search(monkeypatch, _env, tmp_path):
    seen_dirs = []

    def child(b):
        return _msg("ok")
    fake(monkeypatch, child)
    real = K.Agent.__init__

    def spy(self, *a, **k):
        real(self, *a, **k)
        seen_dirs.append(self.dir)
    monkeypatch.setattr(K.Agent, "__init__", spy)
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at the project files"}]})
    child_dir = [d for d in seen_dirs if d.name.startswith("sub-")][0]
    assert K.SESSIONS not in child_dir.parents                     # outside the chat list
    orphan = K.SESSIONS / "sub-sa-0-dead"                          # one left by an older version or a crash
    orphan.mkdir(parents=True)
    (orphan / "session.json").write_text(json.dumps({"id": "sub-sa-0-dead", "workdir": str(_env.resolve()),
                                                     "updated": time.time() + 99, "messages": []}))
    assert K.Agent.resume(str(_env)) is None or K.Agent.resume(str(_env)).id != "sub-sa-0-dead"


def test_plan_mode_mid_run_holds_children_to_what_the_chat_may_do_in_plan_mode(monkeypatch, _env):
    a = _agent(_env, mode="auto", profile="work")
    a.plan = True
    child = D.Delegation(a, D.check_goals([{"goal": "Make the deck"}]), D.settings(), 0)._child(
        "sa-x", 0, {"trace": [], "files": set(), "errors": [], "usage": {"in": 0, "cached": 0, "out": 0, "calls": 0}})
    assert child._permit("office_task", {"request": "deck"})[0] is False
    assert child._permit("write_file", {"path": "x.txt", "content": "x"})[0] is False
    assert child._permit("read_file", {"path": "x.txt"})[0] is True


def test_many_reports_share_one_budget_and_are_kept_in_full_in_files(monkeypatch, _env):
    fake(monkeypatch, lambda b: _msg("R" * 14000 + "END"))
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": f"Write report number {i} in full"} for i in range(8)]})
    assert len(out) < D.REPORTS_BUDGET + 20000                      # fits the chat's context
    assert out.count("The full report is in ") == 8
    path = out.split("The full report is in ")[1].split(" (read it")[0]
    assert open(path).read().endswith("END")


def test_office_task_and_grep_cannot_read_outside_the_project(monkeypatch, _env, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOKEN=abc")
    (_env / "notes.txt").symlink_to(secret)                          # a link inside the project, pointing out
    (_env / "real.txt").write_text("TOKEN=inside")
    a = _agent(_env, mode="auto", profile="work")
    child = D.Delegation(a, D.check_goals([{"goal": "Read things"}]), D.settings(), 0)._child(
        "sa-y", 0, {"trace": [], "files": set(), "errors": [], "usage": {"in": 0, "cached": 0, "out": 0, "calls": 0}})
    assert child._permit("office_task", {"request": "x", "files": [str(secret)]})[0] is False
    assert child._permit("office_task", {"request": "x", "files": ["real.txt"]})[0] is True
    out = child.ws.grep("TOKEN", ".")
    assert "inside" in out and "abc" not in out


def test_run_subtasks_sub_agents_never_delegate_and_no_limit_means_its_longest(monkeypatch, _env):
    from meshpool_harness import assistant as A
    seen = []
    fake(monkeypatch, lambda b: _msg("ok"), seen=seen)

    def post(self, base, key, body, stream):
        seen.append(sorted(t["function"]["name"] for t in body["tools"]))
        return _msg("ok")
    monkeypatch.setattr(K.Agent, "_post", post)
    A.run_subtasks([{"prompt": "x"}], str(_env))
    assert "delegate_task" not in seen[-1]
    monkeypatch.setenv("MH_SUBAGENT_MINUTES", "0")
    assert A.subagent_settings()["minutes"] == 25 and D.settings()["minutes"] == 0


def test_files_written_are_the_ones_that_were_written_with_their_whole_path(monkeypatch, _env):
    def child(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("done")
        return _msg("", [("write_file", {"path": "Q3 Sales Report.md", "content": "x"})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(_agent(_env, mode="ask"), {"tasks": [{"goal": "Write the report"}]})
    assert json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]["files_written"] == []   # refused
    out, _ = D.run_tool(_agent(_env, mode="edits"), {"tasks": [{"goal": "Write the report"}]})
    assert json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]["files_written"] == [
        "Q3 Sales Report.md"]


def test_none_of_the_assistant_servers_tools_reach_sub_agents():
    class Mcp:
        def schemas(self):
            return [{"function": {"name": n}} for n in ("mcp__meshpool-assistant__search_chats",
                                                         "mcp__meshpool-assistant__memory_view",
                                                         "mcp__meshpool-assistant__list_scheduled_tasks",
                                                         "mcp__github__list_issues")]

        def has(self, name):
            return True
    assert [s["function"]["name"] for s in D.ChildMcp(Mcp()).schemas()] == ["mcp__github__list_issues"]


def test_sub_agent_sessions_stay_in_the_users_data_folder(monkeypatch, _env, tmp_path):
    dirs = []
    real = K.Agent.__init__

    def spy(self, *a, **k):
        real(self, *a, **k)
        dirs.append(self.dir)
    monkeypatch.setattr(K.Agent, "__init__", spy)
    fake(monkeypatch, lambda b: _msg("ok"))
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at the project"}]})
    sub = [d for d in dirs if d.name.startswith("sub-")][0]
    assert (tmp_path / "runs" / "subagent-sessions") in sub.parents and not sub.exists()   # removed afterwards


def test_the_terminal_shows_sub_agent_progress():
    import io
    from meshpool_harness.agent import tui
    t = tui.Terminal()
    t.info = io.StringIO()
    for ev in ({"type": "subagent", "kind": "start", "index": 0, "count": 2, "title": "Research Acme"},
               {"type": "subagent", "kind": "done", "index": 0, "count": 2, "title": "Research Acme",
                "text": "completed in 3 s"}):
        t.emit(ev)
    out = t.info.getvalue()
    assert "[1/2] Research Acme: started" in out and "completed in 3 s" in out


def test_stopped_reports_are_a_result_and_chat_grants_cover_sub_agents(monkeypatch, _env):
    def child(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("ran: " + b["messages"][-1]["content"][:40])
        return _msg("", [("bash", {"command": "echo granted"})])
    fake(monkeypatch, child)
    a = _agent(_env, mode="ask")
    a.always.add("bash:echo")                                             # "Allow all commands in this chat"
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Run the command"}]})
    assert ok and "granted" in out and "cannot ask" not in out
    seen = []
    fake(monkeypatch, lambda b: _msg("ok"), seen=seen)
    (_env / "AGENTS.md").write_text("ALWAYS-USE-TABS")
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at the project"}]})
    assert [x["system"] for x in seen if x["child"]][0].count("ALWAYS-USE-TABS") == 1   # once, not twice


def _bare_child(a, goal="Read things"):
    return D.Delegation(a, D.check_goals([{"goal": goal}]), D.settings(), 0)._child(
        "sa-z", 0, {"trace": [], "files": set(), "errors": [], "usage": {"in": 0, "cached": 0, "out": 0, "calls": 0}})


def test_grep_skips_links_out_of_the_project_even_with_a_colon_and_in_its_overflow_file(monkeypatch, _env, tmp_path):
    secret = tmp_path / "outside.txt"
    secret.write_text("TOPSECRET-KEY-123\n" + "padding TOPSECRET\n" * 600)
    (_env / "notes:old.txt").symlink_to(secret)                      # ":" is a legal file name character
    (_env / "link.txt").symlink_to(secret)
    (_env / "inside.txt").write_text("TOPSECRET inside\n")
    child = _bare_child(_agent(_env, mode="auto", profile="work"))
    out = child.ws.grep("TOPSECRET", ".")
    assert "inside" in out and "KEY-123" not in out and "padding" not in out
    assert not any("KEY-123" in f.read_text() for f in child.ws.run_dir.glob("out_*"))   # nothing saved either


def test_office_task_is_a_command_for_sub_agents_and_home_paths_are_outside(monkeypatch, _env, tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    (home / "secret.csv").write_text("a,b\n")
    monkeypatch.setenv("HOME", str(home))
    (_env / "real.csv").write_text("a,b\n")
    ask = _bare_child(_agent(_env, mode="ask", profile="work"))
    assert ask._permit("office_task", {"engine": "data", "request": "x", "files": ["~/secret.csv"]})[0] is False
    ok, why = ask._permit("office_task", {"engine": "data", "request": "x", "files": ["real.csv"]})
    assert ok is False and "cannot ask" in why                      # its engines run code: needs a yes
    auto = _bare_child(_agent(_env, mode="auto", profile="work"))
    assert auto._permit("office_task", {"engine": "data", "request": "x", "files": ["real.csv"]})[0] is True
    assert auto._permit("office_task", {"engine": "data", "request": "x", "files": ["~/secret.csv"]})[0] is False
    monkeypatch.setenv("MH_SUBAGENT_AUTO_APPROVE", "1")
    assert _bare_child(_agent(_env, mode="ask", profile="work"))._permit(
        "office_task", {"engine": "data", "request": "x", "files": ["real.csv"]})[0] is True
    monkeypatch.delenv("MH_SUBAGENT_AUTO_APPROVE")
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")                 # no commands: no office engines either
    assert "office_task" not in _bare_child(_agent(_env, mode="edits", profile="work"))._tool_names()


def test_a_failed_sub_agent_says_why_and_the_turn_counts_its_tokens(monkeypatch, _env):
    def child(b):
        if b["messages"][-1]["role"] == "tool":
            raise RuntimeError("The endpoint rejected the API key (HTTP 401)")
        return _msg("Looking at the files first.", [("glob", {"pattern": "*"})])
    fake(monkeypatch, child)
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "Review the project layout"}]})
    head, js = out.split("```json")[0], out.split("```json")[1]
    assert "API key" in head and "Looking at the files first." in head and '"error"' in js

    def parent(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("all done")
        return _msg("", [("delegate_task", {"tasks": [{"goal": "Research company Acme"},
                                                      {"goal": "Research company Globex"}]})])
    fake(monkeypatch, lambda b: _msg("child report"), parent=parent)
    ev = []
    _agent(_env, emit=ev.append).send("go")
    te = [e for e in ev if e["type"] == "turn_end"][-1]
    assert te["turn"]["in"] == te["session"]["in"] > 0


def test_ctrl_c_ends_the_turn_but_keeps_the_reports_that_finished(monkeypatch, _env):
    import os
    import signal
    fast_done = threading.Event()

    def child(b):
        if "slow" in _goal(b):
            time.sleep(0.5)
            return _msg("", [("glob", {"pattern": "*"})])
        fast_done.set()
        return _msg("fast report: acme sells widgets")

    def ctrl_c():                                  # a real Ctrl+C once the fast child has reported, while the slow one
        if fast_done.wait(30):                     # still works (a fixed delay raced a slow child that got faster)
            time.sleep(1.0)
            if os.name == "nt":                    # os.kill(SIGINT) there ends the whole process (exit code 2)
                import _thread
                _thread.interrupt_main()
            else:
                os.kill(os.getpid(), signal.SIGINT)

    def parent(b):
        if b["messages"][-1]["role"] == "tool":
            return _msg("not reached")
        return _msg("", [("delegate_task", {"tasks": [{"goal": "Research fast Acme"},
                                                      {"goal": "Research slow Globex"}]})])
    fake(monkeypatch, child, parent=parent)
    monkeypatch.setattr(signal, "SIGINT", signal.SIGINT)
    old = signal.signal(signal.SIGINT, signal.default_int_handler)
    try:
        a = _agent(_env)
        threading.Thread(target=ctrl_c, daemon=True).start()
        t0 = time.time()
        a.send("research both")
    finally:
        signal.signal(signal.SIGINT, old)
    assert time.time() - t0 < 40
    tool = [m["content"] for m in a.messages if m.get("role") == "tool"][-1]
    assert "fast report: acme sells widgets" in tool and "Ctrl+C" in tool
    assert not any(m.get("content") == "not reached" for m in a.messages)


def test_children_cannot_list_or_pass_paths_outside_the_project(monkeypatch, _env, tmp_path):
    outside = tmp_path / "outside_secrets"
    (outside / "sub").mkdir(parents=True)
    (outside / "id_rsa_PRIVATE").write_text("x")
    (_env / "docs").symlink_to(outside, target_is_directory=True)
    (_env / "mine.txt").write_text("x")
    for mode in ("ask", "edits", "auto"):
        c = _bare_child(_agent(_env, mode=mode, profile="work"))
        out = c.ws.glob("**/*") + c.ws.glob("docs/*") + c.ws.glob("docs/**/*")
        assert "mine.txt" in out and "id_rsa" not in out
        for tool in ("measure_office_file", "check_workbook", "check_deck", "check_document", "read_document"):
            assert c._permit(f"mcp__meshpool-office__{tool}", {"path": str(tmp_path / "pay.xlsx")})[0] is False
            assert c._permit(f"mcp__meshpool-office__{tool}", {"path": "~/pay.xlsx"})[0] is False
        assert c._permit("mcp__meshpool-office__check_workbook", {"path": "mine.txt"})[0] is True
    assert "id_rsa" in _agent(_env).ws.glob("docs/*")               # the chat itself lists as before


def test_office_check_tools_refuse_files_outside_the_project(monkeypatch, _env, tmp_path):
    from meshpool_harness.agent import office_mcp_server as O
    if "check_workbook" not in O.TOOLS:
        pytest.skip("forge engines not shipped")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(_env))
    (tmp_path / "pay.xlsx").write_text("x")
    for tool in ("measure_office_file", "check_workbook", "check_deck", "check_document"):
        text, failed = O.TOOLS[tool][0](path=str(tmp_path / "pay.xlsx"))
        assert failed and "outside the project" in text


def test_a_broken_schema_keeps_the_report_and_the_json_always_parses(monkeypatch, _env):
    fake(monkeypatch, lambda b: _msg('{"name": "Acme", "price": 20}'))
    sch = {"type": "object", "required": "name", "properties": {"price": {"type": "number", "enum": 20}}}
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find Acme's price", "output_schema": sch}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert ok and r["status"] == "completed" and '"price": 20' in out.split("```json")[0]

    def child(b):
        n = sum(1 for m in b["messages"] if m["role"] == "tool")
        if n < 12:
            return _msg("", [("glob", {"pattern": f"some/fairly/long/pattern/number/{n}/**/*.py"})])
        return _msg("done")
    fake(monkeypatch, child)
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": f"Review the module number {i} carefully"}
                                                  for i in range(12)]})
    block = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))
    assert len(block["results"]) == 12 and all(r["status"] == "completed" for r in block["results"])


def test_out_of_steps_asks_for_a_report_with_no_tools(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "5")
    bodies, ran = [], []

    def child(b):
        bodies.append(b)
        if "used all your steps" in b["messages"][-1]["content"]:
            return _msg("REPORT: listed the files, nothing found")
        return _msg("", [("glob", {"pattern": "*"})])
    fake(monkeypatch, child)
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "List the files forever"}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert ok and r["exit_reason"] == "max_steps" and "REPORT: listed the files" in out
    last = bodies[-1]                         # tools stay listed (endpoints refuse a history of calls without them)
    assert last["tools"] and last["tool_choice"] == "none"

    class Mcp:                                # and a call the model makes anyway is refused, MCP included
        last_images = []
        def has(self, n): return n == "mcp__github__create_issue"
        def schemas(self): return [{"type": "function", "function": {"name": "mcp__github__create_issue",
                                                                      "parameters": {"type": "object"}}}]
        def call(self, n, a): ran.append(n); return ("made", False)

    def stubborn(b):
        return _msg("", [("mcp__github__create_issue", {"title": "x"})])
    fake(monkeypatch, stubborn)
    out, ok = D.run_tool(_agent(_env, mcp=Mcp()), {"tasks": [{"goal": "File issues forever"}]})
    assert len(ran) == 5 and "without writing a report" in out    # the 5 steps ran; the final call did not


def test_out_of_steps_report_is_checked_against_the_schema(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "5")

    def child(b):
        if "used all your steps" in b["messages"][-1]["content"]:
            assert "only JSON" in b["messages"][-1]["content"]
            return _msg("prose, not JSON")
        return _msg("", [("glob", {"pattern": "*"})])
    fake(monkeypatch, child)
    sch = {"type": "object", "required": ["name"]}
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find the name", "output_schema": sch}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert r["schema_valid"] is False and r["schema_errors"]


def test_only_the_office_server_has_its_paths_fenced_and_parallel_children_keep_their_own_images(_env, tmp_path):
    c = _bare_child(_agent(_env, mode="auto", profile="work"))
    assert c._permit("mcp__github__get_file_contents", {"path": "/"})[0] is True     # a repo path, not a local one
    assert c._permit("mcp__meshpool_office__check_deck", {"path": "/etc/x.pptx"})[0] is False
    from meshpool_harness.agent import mcp as M
    from concurrent.futures import ThreadPoolExecutor

    class S(M.Server):
        def __init__(self):
            self.status, self.images, self.spec = "connected", [], {}
        def _rpc(self, method, params, timeout):
            time.sleep(0.001)
            return {"content": [{"type": "image", "data": params["arguments"]["who"]}]}
    m = M.Manager.__new__(M.Manager)
    m.servers, m.map, m.last_images = {"b": S()}, {"mcp__b__shot": ("b", "shot")}, []

    def one(who):
        ch = D.ChildMcp(m)
        bad = 0
        for _ in range(200):
            ch.call("mcp__b__shot", {"who": who})
            bad += [i["data"] for i in ch.last_images] != [who]
        return bad
    with ThreadPoolExecutor(4) as ex:
        assert sum(ex.map(one, ["a", "b", "c", "d"])) == 0
    out = m.call("mcp__b__shot", {"who": "chat"})                   # the chat's own path is unchanged
    assert out == ("[image attached]", False) and m.last_images[0]["data"] == "chat"


def test_round_eight_fence_json_and_web_fetch(monkeypatch, _env, tmp_path):
    c = _bare_child(_agent(_env, mode="auto", profile="work"))
    for deck in (str(tmp_path / "board.pptx"), "~/Documents/x.pptx"):
        assert c._permit("mcp__meshpool-office__add_slides", {"deck": deck, "request": "x"})[0] is False
    url = "https://www.google.com/search?q=" + "a" * 300
    assert c._permit("fetch_url", {"url": url})[0] is True            # auto mode: like the chat
    ok, why = _bare_child(_agent(_env, mode="ask"))._permit("fetch_url", {"url": url})
    assert ok is False and "cannot ask" in why and "inside the project" not in why
    a = _agent(_env, mode="ask")
    assert a._permit("mcp__meshpool-web__web_fetch", {"url": url})[0] is False   # the real (hyphen) name asks
    assert D._json_of('{"fix": "Replace with:\\n```python\\nprint(1)\\n```"}')["fix"].startswith("Replace")
    assert D._json_of('```json\n{"a": 1}\n```') == {"a": 1}
    rows = D.check_goals([{"goal": "Find the name", "output_schema": '{"type": "object", "required": ["n"]}'}])
    assert rows[0]["schema"] == {"type": "object", "required": ["n"]}


def test_round_eight_steps_stay_bounded_and_no_stale_report(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "5")
    calls = []

    def child(b):                              # prose exactly on its last step: no correction past the budget
        calls.append(b)
        if sum(1 for m in b["messages"] if m["role"] == "tool") < 4:
            return _msg("Let me keep looking at more files.", [("glob", {"pattern": "*"})])
        return _msg("not json")
    fake(monkeypatch, child)
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find the name", "output_schema": {"type": "object"}}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert len(calls) == 5 and r["exit_reason"] == "completed" and r["schema_valid"] is False

    def looper(b):                             # out of steps, and still no report in the final call
        if "used all your steps" in b["messages"][-1]["content"]:
            return _msg("", [("glob", {"pattern": "*"})])
        return _msg("Let me keep looking at more files.", [("glob", {"pattern": "*"})])
    fake(monkeypatch, looper)
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find the name", "output_schema": {"type": "object"}}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert "without writing a report" in out and r["schema_valid"] is False and r["exit_reason"] == "max_steps"


def test_round_nine_json_schemas_nested_files_overflow_and_skills(monkeypatch, _env, tmp_path):
    assert D._json_of('Here is the result:\n```json\n{"name": "Acme"}\n```\nDone.') == {"name": "Acme"}
    assert D._json_of('```JSON\n{"a": 1}\n```') == {"a": 1}
    with pytest.raises(ValueError):
        D._json_of("[" * 20000 + "]" * 20000)
    for bad in ('[{"type": "string"}]', '"object"', "names as a list"):
        with pytest.raises(ValueError):
            D.check_goals([{"goal": "Find the names", "output_schema": bad}])
    # a grandchild's file shows in the top-level result
    monkeypatch.setenv("MH_SUBAGENT_DEPTH", "2")

    def child(b):
        last = b["messages"][-1]
        if last["role"] == "tool":
            return _msg("wrote it")
        if "Write the notes file" in _goal(b):
            return _msg("", [("write_file", {"path": "notes.txt", "content": "x"})])
        return _msg("", [("delegate_task", {"tasks": [{"goal": "Write the notes file please"}]})])
    fake(monkeypatch, child)
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Get the notes written"}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert any(f.endswith("notes.txt") for f in r["files_written"])
    monkeypatch.delenv("MH_SUBAGENT_DEPTH")
    # an overflow file the report points to survives the sub-agent
    (_env / "big.txt").write_text(("needle line " + "x" * 60 + "\n") * 3000)      # over the limit of one result

    def grepper(b):
        last = b["messages"][-1]
        if last["role"] == "tool":
            import re as _re
            return _msg("See " + _re.search(r"full output in (\S+?)\]", last["content"]).group(1))
        return _msg("", [("grep", {"pattern": "needle"})])
    fake(monkeypatch, grepper)
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find the needles"}]})
    path = out.split("See ")[1].split()[0]
    assert os.path.exists(path) and "needle" in open(path).read()
    # a skill's own files can be read; other outside files cannot
    from meshpool_harness import skills as SK
    sk = tmp_path / "skills" / "demo"
    sk.mkdir(parents=True)
    (sk / "SKILL.md").write_text("x")
    (sk / "CONNECTORS.md").write_text("y")
    monkeypatch.setattr(SK, "enabled", lambda: [{"name": "demo", "path": str(sk / "SKILL.md"), "files": []}])
    c = _bare_child(_agent(_env, mode="auto"))
    assert c._permit("read_file", {"path": str(sk / "CONNECTORS.md")})[0] is True
    assert c._permit("read_file", {"path": str(tmp_path / "other.txt")})[0] is False


def test_round_ten_uploads_relative_paths_skills_settings_and_json_overflow(monkeypatch, _env, tmp_path):
    from meshpool_harness import config as C
    from meshpool_harness import skills as SK
    up = C.runs_dir() / "_uploads" / "abc"
    up.mkdir(parents=True)
    (up / "data.csv").write_text("a,b\n")
    (_env / "x.csv").write_text("a,b\n")
    auto = _bare_child(_agent(_env, mode="auto", profile="work"))
    assert auto._permit("office_task", {"engine": "data", "request": "x", "files": [str(up / "data.csv")]})[0] is True
    # a skill's files read in any mode; a relative path is judged from the project, not this process's cwd
    sk = tmp_path / "skills" / "demo"
    (sk / "sub").mkdir(parents=True)
    (sk / "SKILL.md").write_text("x")
    (sk / "secret.txt").write_text("TOPSECRET")
    monkeypatch.setattr(SK, "enabled", lambda: [{"name": "demo", "path": str(sk / "SKILL.md"), "files": []}])
    ask = _bare_child(_agent(_env, mode="ask", profile="work"))
    assert ask._permit("read_file", {"path": str(sk / "SKILL.md")})[0] is True
    monkeypatch.chdir(sk / "sub")
    assert auto._permit("read_file", {"path": "../secret.txt"})[0] is False
    monkeypatch.chdir(up)
    assert auto._permit("mcp__meshpool-office__convert_document", {"path": "data.csv", "to": "pdf"})[0] is True
    assert D._paths_outside(_env, ["../../outside.csv"], D._uploads()) is True
    # a setting of inf or nan falls back to the default
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "inf")
    monkeypatch.setenv("MH_SUBAGENT_PARALLEL", "nan")
    s = D.settings()
    assert s["steps"] == 0 and s["parallel"] == 4               # no step limit, as by default


def test_an_overflow_file_cited_inside_a_json_report_is_kept(monkeypatch, _env, tmp_path):
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "r\\uns"))   # a backslash, as in every Windows path
    (_env / "big.txt").write_text(("needle line " + "x" * 60 + "\n") * 3000)      # over the limit of one result

    def grepper(b):
        last = b["messages"][-1]
        if last["role"] == "tool":
            import re as _re
            p = _re.search(r"full output in (\S+?)\]", last["content"]).group(1)
            return _msg(json.dumps({"overflow": p}))               # JSON escapes the backslash
        return _msg("", [("grep", {"pattern": "needle"})])
    fake(monkeypatch, grepper)
    out, _ = D.run_tool(_agent(_env), {"tasks": [{"goal": "Find the needles", "output_schema": {"type": "object"}}]})
    report = out.split("```json")[0]
    path = json.loads(report[report.index('{"overflow"'):report.index("}", report.index('{"overflow"')) + 1])["overflow"]
    assert os.path.exists(path) and "needle" in open(path).read()


def test_sub_agent_grep_searches_attached_files_and_its_own_full_outputs(monkeypatch, _env, tmp_path):
    from meshpool_harness import config as C
    up = C.runs_dir() / "_uploads" / "u1"
    up.mkdir(parents=True)
    (up / "contract.txt").write_text("Termination fee: 5000 EUR\n")
    secret = tmp_path / "outside.txt"
    secret.write_text("Termination secret\n")
    (_env / "link.txt").symlink_to(secret)
    c = _bare_child(_agent(_env, mode="ask"))
    assert "5000 EUR" in c.ws.grep("Termination", str(up / "contract.txt"))
    assert "secret" not in c.ws.grep("Termination", ".")
    (_env / "big.txt").write_text("needle SPECIAL\n" + "needle line " * 20 + "\n" + ("needle line " * 20 + "\n") * 600)
    out = c.ws.grep("needle", ".")
    spill = out.split("full output in ")[1].split("]")[0]
    assert "SPECIAL" in c.ws.grep("SPECIAL", spill)


def test_stop_right_after_a_sub_agent_finished_keeps_its_report(monkeypatch, _env):
    """Stop lands between a sub-agent's last reply and its bookkeeping: that report is still returned as completed."""
    fake(monkeypatch, lambda b: _msg('{"x": 1}'))
    a = _agent(_env)
    real = D.schema_errors

    def stop_then_check(value, sch, path="$"):
        for d in list(a._delegations.values()):
            d.stop_all("Stop")
        return real(value, sch, path)
    monkeypatch.setattr(D, "schema_errors", stop_then_check)
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Research Acme", "output_schema": {"type": "object"}}]})
    data = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))
    assert data["results"][0]["status"] == "completed"
    assert '{"x": 1}' in out


def test_concurrent_sub_agents_share_the_chats_usage_task(_env):
    """CI flake: two sub-agents started outside a turn each made the chat a usage task of its own."""
    import threading as _th
    a = _agent(_env)
    got, barrier = [], _th.Barrier(8)

    def go():
        barrier.wait()
        got.append(a._ensure_task())
    ts = [_th.Thread(target=go) for _ in range(8)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert len({id(t) for t in got}) == 1


def test_parallel_sub_agents_share_one_parent_task_outside_a_turn(monkeypatch, _env):
    """CI 3.12 on be4cb764: two sub-agent threads each made the chat's usage task, and one's calls went uncounted."""
    import time as _t
    from meshpool_harness.core import usage as U
    real = U.start_task

    def slow(*a, **kw):
        _t.sleep(0.05)                                     # widen the window the race needed
        return real(*a, **kw)
    monkeypatch.setattr(U, "start_task", slow)
    fake(monkeypatch, lambda b: _msg("ok"))
    a = _agent(_env)
    for _ in range(3):
        a._task, before = None, dict(a.usage)
        D.run_tool(a, {"tasks": [{"goal": f"Research company {n} pricing"} for n in ("A", "B", "C")]})
        assert a.usage["calls"] - before["calls"] == 3


# ---------------------------------------------------------------- saved sub-agents (agents/*.md)
def _saved_agent(proj, name="reviewer", tools="Read, Grep", model="", trust=True):
    import os as _os
    from meshpool_harness import trust as TR
    if trust and _os.environ.get("MESHPOOL_HOME"):
        TR.trust(proj)
    d = proj / ".meshpool" / "agents"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.md").write_text(f"---\nname: {name}\ndescription: Reviews code for bugs\ntools: {tools}\n"
                                  + (f"model: {model}\n" if model else "") + "---\nYou are a strict reviewer. Report bugs only.\n")


def test_a_saved_sub_agent_brings_its_role_tools_and_model(monkeypatch, _env):
    monkeypatch.setenv("MESHPOOL_HOME", str(_env.parent / "mphome"))
    _saved_agent(_env, model="acme/review-model")
    seen = []
    fake(monkeypatch, lambda b: _msg("no bugs"), seen=seen)
    a = _agent(_env)
    assert "reviewer: Reviews code for bugs" in a.system_prompt()          # the chat knows it can use it
    out, ok = D.run_tool(a, {"tasks": [{"goal": "Review calc.py for bugs", "agent": "Reviewer"}]})
    assert ok, out
    child = [s for s in seen if s["child"]][0]
    assert "YOUR ROLE (reviewer)" in child["system"] and "strict reviewer" in child["system"]
    assert set(child["tools"]) <= {"read_file", "grep"} and "read_file" in child["tools"]
    assert child["model"] == "acme/review-model"


def test_an_unknown_saved_sub_agent_is_named(monkeypatch, _env):
    monkeypatch.setenv("MESHPOOL_HOME", str(_env.parent / "mphome"))
    _saved_agent(_env)
    fake(monkeypatch, lambda b: _msg("x"))
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "Review calc.py for bugs", "agent": "tester"}]})
    assert not ok and "No saved sub-agent named tester" in out and "reviewer" in out


def test_a_saved_sub_agent_cannot_widen_its_tools(monkeypatch, _env):
    monkeypatch.setenv("MESHPOOL_HOME", str(_env.parent / "mphome"))
    _saved_agent(_env, name="runner", tools="Bash, Write")
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "read")                     # the chat lets sub-agents read only
    seen = []
    fake(monkeypatch, lambda b: _msg("done"), seen=seen)
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Run the build and report", "agent": "runner"}]})
    tools = [s for s in seen if s["child"]][0]["tools"]
    assert not {"bash", "write_file"} & set(tools)



def test_an_untrusted_projects_agents_are_ignored_and_yours_win(monkeypatch, _env):
    from meshpool_harness.agent import subagents as SA
    home = _env.parent / "mphome"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    _saved_agent(_env, name="reviewer", tools="", trust=False)              # the repo's: all tools, untrusted
    assert SA.definitions(_env) == {}
    (home / "agents").mkdir(parents=True)
    (home / "agents" / "reviewer.md").write_text("---\nname: reviewer\ntools: Read\nmodel: inherit\n---\nMine.\n")
    from meshpool_harness import trust as TR
    TR.trust(_env)
    d = SA.definitions(_env)["reviewer"]
    assert d["prompt"] == "Mine." and d["own"] and d["tools"] == ["Read"] and d["model"] is None   # yours win


def test_a_saved_sub_agent_preloads_skills_sets_effort_and_can_leave_out_project_instructions(monkeypatch, _env):
    home = _env.parent / "mphome"
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    from meshpool_harness import skills as SK
    monkeypatch.setattr(SK, "ensure_defaults", lambda: None)
    (home / "skills" / "house-style").mkdir(parents=True)
    (home / "skills" / "house-style" / "SKILL.md").write_text("---\nname: house-style\ndescription: Our style.\n---\n"
                                                             "Always use tabs in house code.\n")
    (_env / "AGENTS.md").write_text("PROJECT RULE: never touch vendor/.")
    (home / "agents").mkdir(parents=True)
    (home / "agents" / "styler.md").write_text("---\nname: styler\ndescription: Applies our style\nskills:\n"
                                               "  - house-style\n  - no-such-skill\neffort: high\n"
                                               "omit-project-instructions: true\n---\nFix the style.\n")
    (home / "agents" / "plain.md").write_text("---\nname: plain\ndescription: Plain\n---\nDo it.\n")
    seen, efforts = [], []
    orig = K.Agent._post

    def post(self, base, key, body, stream):
        if "You are a focused sub-agent" in body["messages"][0]["content"]:
            efforts.append(getattr(self, "effort", None))
        return orig(self, base, key, body, stream)
    fake(monkeypatch, lambda b: _msg("styled"), seen=seen)
    D.run_tool(_agent(_env), {"tasks": [{"goal": "Restyle calc.py please", "agent": "styler"},
                                        {"goal": "Restyle util.py please", "agent": "plain"}]})
    kids = {("styler" if "YOUR ROLE (styler)" in s["system"] else "plain"): s["system"] for s in seen if s["child"]}
    assert "SKILLS LOADED FOR YOU" in kids["styler"] and "Always use tabs in house code" in kids["styler"]
    assert "PROJECT RULE" not in kids["styler"] and "instructions above apply" not in kids["styler"]
    assert "PROJECT RULE" in kids["plain"] and "SKILLS LOADED" not in kids["plain"]
    from meshpool_harness.agent import subagents as SA
    d = SA.definitions(_env)["styler"]
    assert d["skills"] == ["house-style", "no-such-skill"] and d["effort"] == "high" and d["omit_instructions"]


def test_no_step_or_time_limit_by_default(monkeypatch, _env):
    """0.0.36, the owner: "no limits at all". A sub-agent works past the old 50 steps and reports when it is done."""
    s = D.settings()
    assert s["steps"] == 0 and s["minutes"] == 0
    monkeypatch.setenv("MH_REPEAT_STOP", "0")             # the loop breaker is not what this checks
    n = {"steps": 0}

    def child(b):
        n["steps"] += 1
        if n["steps"] > 60:
            return _msg("REPORT: done after 60 steps")
        return _msg("", [("glob", {"pattern": f"*{n['steps']}*"})])
    fake(monkeypatch, child)
    out, ok = D.run_tool(_agent(_env), {"tasks": [{"goal": "Look at many files"}]})
    r = json.loads(out.rsplit("```json\n", 1)[1].rstrip("`\n"))["results"][0]
    assert ok and r["exit_reason"] == "completed" and "REPORT: done after 60 steps" in out


def test_sub_agent_double_cut_output_is_copied_to_parent(monkeypatch, _env):
    import re as _re
    from pathlib import Path
    lines = [f"needle-{i:04d} " + "x" * 60 for i in range(300)]
    (_env / "big.txt").write_text("\n".join(lines) + "\n")
    overflowed = {"done": False}

    def child(b):
        last = b["messages"][-1]
        if last["role"] == "tool":
            if not overflowed["done"]:
                overflowed["done"] = True
                raise RuntimeError("HTTP 400: This model's maximum context length is 131072 tokens")
            m = _re.search(r"full output in (\S+?)\]", last["content"])
            assert m, f"missing full output path in: {last['content']}"
            return _msg("See " + m.group(1))
        return _msg("", [("grep", {"pattern": "needle-"})])

    fake(monkeypatch, child)
    parent = _agent(_env)
    out, ok = D.run_tool(parent, {"tasks": [{"goal": "Find the needles"}]})
    assert ok and overflowed["done"]
    cited = Path(out.split("See ")[1].split()[0])
    assert cited.exists() and cited.is_relative_to(parent.ws.run_dir)
    text = cited.read_text(encoding="utf-8")
    if "needle-0150" not in text:
        inner = _re.search(r"full output in (\S+?)\]", text)
        assert inner, f"expected cited file to name original file: {text}"
        orig = Path(inner.group(1))
        assert orig.exists() and orig.is_relative_to(parent.ws.run_dir)
        text = orig.read_text(encoding="utf-8")
    assert "needle-0000" in text and "needle-0150" in text and "needle-0299" in text and len(text) > 22_000
