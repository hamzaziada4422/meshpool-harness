"""Sub-agents (run_subtasks): the settings, the parent chat's model and permission mode, read or edit access, how
many run at once, and the time limit and Stop that end them. No network, no model."""
import json
import threading
import time

import pytest

from meshpool_harness import assistant as A
from meshpool_harness.agent import core as K


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setattr(K, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "k")
    monkeypatch.delenv("MESHPOOL_PROJECT", raising=False)          # other tests leave it set (agent/mcp.py)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "projects.json").write_text(json.dumps([{"path": str(tmp_path / "proj")}]))
    for k in ("MH_SUBAGENTS", "MH_SUBAGENT_MODEL", "MH_SUBAGENT_ACCESS", "MH_SUBAGENT_PARALLEL", "MH_SUBAGENT_STEPS",
              "MH_SUBAGENT_MINUTES"):
        monkeypatch.delenv(k, raising=False)
    proj = tmp_path / "proj"
    proj.mkdir()
    return proj


def P(**kw):
    return dict(kw)


def _reply(text="report"):
    return {"choices": [{"message": {"role": "assistant", "content": text}, "finish_reason": "stop"}], "usage": {}}, False


def _record(monkeypatch, seen, delay=0.0):
    lock = threading.Lock()
    state = {"now": 0, "most": 0}

    def post(self, base, key, body, stream):
        with lock:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        seen.append({"model": body["model"], "tools": sorted(t["function"]["name"] for t in body.get("tools") or [])})
        try:
            time.sleep(delay)
        finally:
            with lock:
                state["now"] -= 1
        return _reply()
    monkeypatch.setattr(K.Agent, "_post", post)
    return state


def test_settings_have_safe_defaults_and_bounds(monkeypatch):
    # no step limit by default and the longest time the tool allows (0.0.36: "no limits at all")
    assert A.subagent_settings() == {"on": True, "model": "", "access": "read", "parallel": 4, "steps": 0,
                                     "minutes": 25}
    monkeypatch.setenv("MH_SUBAGENT_PARALLEL", "50")
    monkeypatch.setenv("MH_SUBAGENT_MINUTES", "90")
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "x")
    s = A.subagent_settings()
    assert s["parallel"] == 6 and s["minutes"] == 25 and s["steps"] == 0    # under the tool's 30 min timeout
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "999")
    assert A.subagent_settings()["steps"] == 200
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "2")
    assert A.subagent_settings()["steps"] == 5


def test_settings_file_wins_over_a_stale_environment(monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setenv("MH_SUBAGENT_PARALLEL", "2")                  # the server process's copy from start-up
    C.write({"MH_SUBAGENT_PARALLEL": "5"})                           # what the user saved since
    assert A.subagent_settings()["parallel"] == 5


def test_off_in_settings(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENTS", "0")
    with pytest.raises(ValueError, match="off in Settings"):
        A.run_subtasks([{"prompt": "x"}], str(_env))


def test_parent_model_by_default_and_the_setting_overrides(monkeypatch, _env):
    seen = []
    _record(monkeypatch, seen)
    out = A.run_subtasks([{"title": "a", "prompt": "x"}], str(_env), trusted=True, parent=P(model="parent-model"))
    assert "1 parts finished" in out and "report" in out and seen[0]["model"] == "parent-model"
    monkeypatch.setenv("MH_SUBAGENT_MODEL", "cheap-model")
    seen.clear()
    A.run_subtasks([{"prompt": "x"}], str(_env), trusted=True, parent=P(model="parent-model"))
    assert seen[0]["model"] == "cheap-model"


def test_read_only_unless_settings_and_the_parent_chat_allow_edits(monkeypatch, _env):
    seen = []
    _record(monkeypatch, seen)
    A.run_subtasks([{"prompt": "x"}], str(_env), trusted=True, parent=P(mode="auto"))
    assert "write_file" not in seen[-1]["tools"] and "read_file" in seen[-1]["tools"]
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")
    A.run_subtasks([{"prompt": "x"}], str(_env), trusted=True, parent=P(mode="ask"))            # Supervised: they cannot ask
    assert "write_file" not in seen[-1]["tools"]
    A.run_subtasks([{"prompt": "x"}], "", trusted=True, parent=P(mode="auto"))                 # no project: nothing to edit
    assert "write_file" not in seen[-1]["tools"]
    A.run_subtasks([{"prompt": "x"}], str(_env), trusted=True, parent=P(mode="edits"))
    assert {"write_file", "edit"} <= set(seen[-1]["tools"]) and "bash" not in seen[-1]["tools"]


def test_no_more_at_once_than_the_setting(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_PARALLEL", "2")
    seen = []
    state = _record(monkeypatch, seen, delay=0.3)
    out = A.run_subtasks([{"prompt": f"p{i}"} for i in range(5)], str(_env), max_parallel=6)
    assert "5 parts finished" in out and state["most"] == 2


def test_the_time_limit_stops_them_and_keeps_the_rest(monkeypatch, _env):
    real = A.subagent_settings
    monkeypatch.setattr(A, "subagent_settings", lambda: {**real(), "minutes": 0.02})   # about a second
    _record(monkeypatch, [], delay=30)
    t0 = time.time()
    out = A.run_subtasks([{"title": "slow", "prompt": "x"}], str(_env))
    assert time.time() - t0 < 5 and "stopped by the time limit" in out and "## slow" in out


def test_stop_in_the_parent_chat_stops_them(monkeypatch, _env):
    _record(monkeypatch, [], delay=30)
    t0 = time.time()
    out = A.run_subtasks([{"prompt": "a"}, {"prompt": "b"}], str(_env), trusted=True, parent=P(),
                         cancelled=lambda: time.time() - t0 > 0.5)
    assert time.time() - t0 < 5 and "stopped by Stop" in out


def test_parent_details_from_a_model_are_ignored(monkeypatch, _env):
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")
    seen = []
    _record(monkeypatch, seen)
    A.run_subtasks([{"prompt": "x"}], str(_env), parent={"mode": "auto", "model": "spoof"})   # not trusted
    assert "write_file" not in seen[-1]["tools"] and seen[-1]["model"] != "spoof"


def test_the_chats_sub_agents_run_in_the_app_with_its_model_mode_and_project(tmp_path, monkeypatch):
    """Review rounds 6 to 8: any secret handed to another process of the same user can be read by a harness model,
    so Meshpool's own chats run sub-agents in the app's process, where their mode and project are known."""
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")
    a = K.Agent(str(tmp_path / "proj"), mode="edits")
    a.model = "chat-model"
    seen = []

    def post(self, base, key, body, stream):
        seen.append({"model": body["model"], "root": str(self.root),
                     "edit": "write_file" in [t["function"]["name"] for t in body.get("tools") or []]})
        return _reply()
    monkeypatch.setattr(K.Agent, "_post", post)
    a.mcp = type("NoMcp", (), {"call": lambda *x: pytest.fail("must not go through the assistant server")})()
    out, err = a._run_subtasks("mcp__meshpool-assistant__run_subtasks",
                               {"tasks": [{"prompt": "x"}], "parent": {"mode": "ask", "root": "/", "model": "spoof"}})
    assert not err and "1 parts finished" in out
    assert seen == [{"model": "chat-model", "root": str((tmp_path / "proj").resolve()), "edit": True}]


def test_stop_in_the_chat_stops_its_in_app_sub_agents(tmp_path, monkeypatch):
    import threading
    monkeypatch.setenv("MH_SUBAGENT_STEPS", "200")                 # unstopped, they would run for 40 s or more
    a = K.Agent(str(tmp_path / "proj"), mode="auto")
    calls = []
    ended = threading.Event()                                      # every sub-agent has returned
    real = A.run_subtasks

    def run_subtasks(*x, **k):
        try:
            return real(*x, **k)
        finally:
            ended.set()
    monkeypatch.setattr(A, "run_subtasks", run_subtasks)

    def post(self, base, key, body, stream):
        calls.append(time.time())
        time.sleep(0.2)
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{len(calls)}",
                "type": "function", "function": {"name": "glob",          # a new pattern each step, so the
                                                 "arguments": json.dumps({"pattern": f"*{len(calls)}"})}}]},  # loop
                "finish_reason": "tool_calls"}], "usage": {}}, False                                       # guard waits
    monkeypatch.setattr(K.Agent, "_post", post)
    stopped_at = []

    def stop():
        stopped_at.append(time.time())
        a.stop()
    threading.Timer(0.8, stop).start()
    t0 = time.time()
    with pytest.raises(K.Interrupted):
        a._run_subtasks("run_subtasks", {"tasks": [{"prompt": "a"}, {"prompt": "b"}]})
    assert time.time() - t0 < 8
    assert ended.wait(10), "the sub-agents kept running after Stop"
    assert not [c for c in calls if c > stopped_at[0] + 3]         # no sub-agent call well after Stop


def test_sub_agents_work_in_the_parent_chats_project_not_the_servers(monkeypatch, _env, tmp_path):
    other = tmp_path / "other-chat"
    other.mkdir()
    monkeypatch.setenv("MESHPOOL_PROJECT", str(other))             # another chat's servers started at the same time
    roots = []

    def post(self, base, key, body, stream):
        roots.append(str(self.root))
        return _reply()
    monkeypatch.setattr(K.Agent, "_post", post)
    A.run_subtasks([{"prompt": "x"}], str(other), trusted=True, parent=P(root=str(_env)))
    assert roots == [str(_env.resolve())]


def test_a_cleared_setting_takes_effect(monkeypatch):
    from meshpool_harness import config as C
    monkeypatch.setenv("MH_SUBAGENT_MODEL", "old-model")            # the server's copy from start-up
    C.write({"MH_SUBAGENT_MODEL": ""})                               # the user cleared it since
    assert A.subagent_settings()["model"] == ""


def test_a_sub_agent_still_starting_when_stopped_stops_too(monkeypatch, _env):
    real = A.subagent_settings
    monkeypatch.setattr(A, "subagent_settings", lambda: {**real(), "minutes": 0.01})   # under a second
    real_send = K.Agent.send

    def slow_send(self, *a, **k):
        time.sleep(1.0)                                            # the limit passes while it starts
        return real_send(self, *a, **k)                            # send() resets the stop flag
    monkeypatch.setattr(K.Agent, "send", slow_send)
    calls = []

    def post(self, base, key, body, stream):
        calls.append(1)
        time.sleep(0.2)
        return {"choices": [{"message": {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{len(calls)}",
                "type": "function", "function": {"name": "glob", "arguments": '{"pattern": "*"}'}}]},
                "finish_reason": "tool_calls"}], "usage": {}}, False
    monkeypatch.setattr(K.Agent, "_post", post)
    t0 = time.time()
    out = A.run_subtasks([{"prompt": "x"}], str(_env))
    assert time.time() - t0 < 4 and len(calls) <= 3 and "time limit" in out


def test_a_cancelled_call_stops_the_sub_agents(monkeypatch, _env):
    _record(monkeypatch, [], delay=30)
    t0 = time.time()
    out = A.run_subtasks([{"prompt": "a"}], str(_env), cancelled=lambda: time.time() - t0 > 0.5)
    assert time.time() - t0 < 4 and "stopped by Stop" in out


def test_the_mcp_server_hands_a_clients_cancel_to_the_tool(tmp_path):
    import json
    import subprocess
    import sys
    tool = tmp_path / "slow_server.py"
    tool.write_text(
        "import sys, time\n"
        f"sys.path.insert(0, {str(K.C.APP)!r})\n"
        "from meshpool_harness.agent.mcp_stdio import Tool, serve, cancel_check\n"
        "def slow():\n"
        "    stop = cancel_check()\n"
        "    t0 = time.time()\n"
        "    while time.time() - t0 < 20:\n"
        "        if stop():\n"
        "            return 'cancelled after %.1f s' % (time.time() - t0)\n"
        "        time.sleep(0.05)\n"
        "    return 'ran to the end'\n"
        "serve('t', {'slow': Tool(slow, 'x')})\n")
    p = subprocess.Popen([sys.executable, str(tool)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    try:
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 7, "method": "tools/call",
                                  "params": {"name": "slow", "arguments": {}}}) + "\n")
        p.stdin.flush()
        time.sleep(0.5)
        p.stdin.write(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled",
                                  "params": {"requestId": 7, "reason": "Stop"}}) + "\n")
        p.stdin.flush()
        reply = json.loads(p.stdout.readline())
        assert reply["id"] == 7 and "cancelled after" in reply["result"]["content"][0]["text"]
    finally:
        p.kill()


def test_the_assistant_server_never_trusts_a_parent(monkeypatch, _env):
    """Hermes, Codex and Pi call run_subtasks through the assistant server: whatever parent a model or a process
    sends, their sub-agents read only, on the configured model, in the server's project."""
    import inspect
    from meshpool_harness.agent import assistant_mcp_server as S
    monkeypatch.setenv("MH_SUBAGENT_ACCESS", "edit")
    monkeypatch.setenv("MESHPOOL_PROJECT", str(_env))
    assert "parent" not in inspect.signature(S.run_subtasks).parameters
    assert "parent" not in S.TOOLS["run_subtasks"].schema["properties"]
    seen = []
    _record(monkeypatch, seen)
    S.run_subtasks([{"prompt": "x"}])
    assert "write_file" not in seen[-1]["tools"]
    A.run_subtasks([{"prompt": "x"}], str(_env), parent={"mode": "auto", "root": "/"})   # untrusted caller
    assert "write_file" not in seen[-1]["tools"]
