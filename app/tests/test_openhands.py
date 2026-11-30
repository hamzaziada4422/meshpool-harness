"""OpenHands as a meshpool agent (harnesses.OPENHANDS): listed, started with its pinned uvx command, given the chat's
model and key, its batch permission requests answered by meshpool's approvals, meshpool's MCP helpers offered, its
usage counted, parked and shut down without leftovers, and a plain message when it cannot be downloaded. All offline:
a fake agent speaks OpenHands' side of ACP the way `openhands acp` 1.16.0 does (checked against the real one)."""
import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

from meshpool_harness import bundled
from meshpool_harness import config as C
from meshpool_harness import harnesses as H
from meshpool_harness import providers as PV
from meshpool_harness.harnesses import acp as A
from meshpool_harness.harnesses import openhands_launch as L

posix = pytest.mark.skipif(os.name == "nt", reason="process trees counted with POSIX tools")

# What `openhands acp` sends, in its own shapes: modes always-ask / always-approve / llm-approve, its system prompt as
# the first thought, running totals under _meta.field_meta, one tool_call per action, then one permission request
# for the batch ("Confirm Agent Actions", kind other, no input) with its four options.
FAKE_OH = textwrap.dedent('''
    import json, os, sys
    log = sys.argv[1]
    def send(o):
        sys.stdout.write(json.dumps(o) + "\\n"); sys.stdout.flush()
    def note(o):
        with open(log, "a") as f: f.write(json.dumps(o) + "\\n")
    tot = {"input_tokens": 0, "output_tokens": 0, "cache_read_tokens": 0, "cost": 0.0}
    def upd(sid, u):
        send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": sid, "update": u,
              "_meta": {"field_meta": {"openhands.dev/metrics": dict(tot, status_line="x")}}}})
    def ask(sid, mid):
        send({"jsonrpc": "2.0", "id": 500 + mid, "method": "session/request_permission", "params": {
            "sessionId": sid, "toolCall": {"toolCallId": "confirmation-" + sid, "title": "Confirm Agent Actions",
                                           "kind": "other", "status": "pending"},
            "options": [{"optionId": "accept", "name": "Yes, proceed", "kind": "allow_once"},
                        {"optionId": "reject", "name": "Reject", "kind": "reject_once"},
                        {"optionId": "always_proceed", "name": "Always proceed", "kind": "allow_always"},
                        {"optionId": "risk_based", "name": "Risk based", "kind": "allow_once"}]}})
        while True:
            r = json.loads(sys.stdin.readline())
            if r.get("id") == 500 + mid:
                return r["result"]["outcome"]
    TOOLS = {"EDIT": [("e1", "edit", "Add shout: Editing /p/greet.py", {"command": "str_replace", "path": "/p/greet.py",
                       "kind": "FileEditorAction"})],
             "RUN": [("x1", "execute", "Run tests: $ python -m pytest -q", {"command": "python -m pytest -q",
                      "is_input": False, "kind": "TerminalAction"})],
             "READ": [("r1", "read", "Reading /p/greet.py", {"command": "view", "path": "/p/greet.py",
                       "kind": "FileEditorAction"}),
                      ("t1", "other", "Plan the work", {"command": "plan", "task_list": [], "kind": "TaskTrackerAction"})],
             "BOTH": [("e2", "edit", "Editing /p/a.py", {"command": "create", "path": "/p/a.py", "kind": "FileEditorAction"}),
                      ("x2", "execute", "$ rm -rf build", {"command": "rm -rf build", "kind": "TerminalAction"})]}
    started = False
    for line in sys.stdin:
        m = json.loads(line)
        if "method" not in m:
            continue
        meth, mid, p = m["method"], m.get("id"), m.get("params", {})
        note({"method": meth, "params": p, "env": {k: os.environ.get(k) for k in (
              "OPENHANDS_PERSISTENCE_DIR", "OPENHANDS_CONVERSATIONS_DIR", "OPENAI_API_KEY", "ANTHROPIC_API_KEY",
              "MESHPOOL_AGENT_PATH", "MESHPOOL_PARENT_PID", "OPENHANDS_SUPPRESS_BANNER", "LLM_MODEL",
              "OPENAI_BASE_URL")}})
        modes = {"currentModeId": "always-ask", "availableModes": [{"id": i, "name": i} for i in (
                 "always-ask", "always-approve", "llm-approve")]}
        if meth == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentCapabilities": {
                  "loadSession": True, "promptCapabilities": {"image": True}},
                  "agentInfo": {"name": "OpenHands CLI ACP Agent", "version": "1.16.0"},
                  "authMethods": [{"id": "oauth", "name": "OAuth with OpenHands Cloud"}]}})
        elif meth == "session/new":
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": "8391ab6d-711e-421b-bbf0-5cb216915d39",
                  "modes": modes}})
        elif meth == "session/load":
            sid = p["sessionId"]
            tot = {"input_tokens": 5000, "output_tokens": 50, "cache_read_tokens": 1000, "cost": 0.5}
            upd(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "old reply"}})
            send({"jsonrpc": "2.0", "id": mid, "result": {"modes": modes}})
        elif meth in ("session/set_mode", "session/set_model"):
            send({"jsonrpc": "2.0", "id": mid, "result": {}})
        elif meth == "session/prompt":
            sid, text = p["sessionId"], p["prompt"][0]["text"]
            if not started:
                started = True
                upd(sid, {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text",
                          "text": "System Prompt:\\nYou are OpenHands agent ..."}})
            tot["input_tokens"] += 1000; tot["cache_read_tokens"] += 400; tot["output_tokens"] += 30
            outcome = None
            for key, calls in TOOLS.items():
                if key in text:
                    for tid, kind, title, raw in calls:
                        upd(sid, {"sessionUpdate": "tool_call", "toolCallId": tid, "title": title, "kind": kind,
                                  "status": "in_progress", "rawInput": raw,
                                  "content": [{"type": "content", "content": {"type": "text", "text": title}}]})
                    outcome = ask(sid, mid)
                    note({"outcome": outcome})
                    for tid, kind, title, raw in calls:
                        ok = outcome.get("optionId") in ("accept", "always_proceed")
                        upd(sid, {"sessionUpdate": "tool_call_update", "toolCallId": tid,
                                  "status": "completed" if ok else "failed",
                                  "rawOutput": {"observation": {"exit_code": 1 if "FAIL" in text else 0}},
                                  "content": [{"type": "content", "content": {"type": "text",
                                              "text": "Tool: terminal\\nResult:\\n\\u001b[32m3 passed\\u001b[0m"}}]})
            upd(sid, {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "done: " + text[-20:]}})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
''')


@pytest.fixture()
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "mk-test-123456789")
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://llm.meshpool.ai/v1")
    monkeypatch.setenv("MH_ACP_IDLE_S", "60")
    for k in ("MH_MODEL", "MH_PROVIDER", "MH_API_WIRE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(bundled, "packaged", lambda: False)
    C.ensure_home()
    return tmp_path


@pytest.fixture()
def fake_oh(home, monkeypatch):
    script = home / "fake_oh.py"
    script.write_text(FAKE_OH)
    proj = home / "proj"
    proj.mkdir()
    log = home / "oh.jsonl"
    servers = [{"name": "meshpool-web", "command": sys.executable, "args": ["-m", "meshpool_harness.agent.web_mcp_server"],
                "env": []}]
    monkeypatch.setattr(A, "mcp_servers_for_acp", lambda roots, chat="": [dict(s) for s in servers])
    agents = []

    def make(mode="ask", approve=None, events=None):
        man = dict(H.get("openhands", "deepseek-v4.1-flash"), command=sys.executable, args=[str(script), str(log)],
                   builtin=False)
        a = A.ACPAgent(man, str(proj), emit=(events.append if events is not None else None), approve=approve,
                       mode=mode)
        a.model = "deepseek-v4.1-flash"
        agents.append(a)
        return a

    def calls(method=None):
        rows = [json.loads(x) for x in log.read_text().splitlines()] if log.exists() else []
        return [r for r in rows if method is None or r.get("method") == method]
    yield make, calls
    for a in agents:
        a.close()


# ---------- listed, pinned ------------------------------------------------------------------------------------------

def test_openhands_is_an_engine_not_an_agent_in_the_pickers(home, monkeypatch):
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "/usr/local/bin/" + n if n else None)
    row = next(h for h in H.load_all() if h["id"] == "openhands")
    assert row["name"] == "OpenHands" and row["mode"] == "code" and row["type"] == "acp" and row["builtin"]
    assert row["engine"] is True and row["hidden"] is True                    # the pickers leave hidden rows out
    assert H.get("openhands")["id"] == "openhands"                           # Auto and --agent still reach it
    ui = Path(A.__file__).parents[1] / "ui"
    assert "!h.hidden" in (ui / "composer.js").read_text(encoding="utf-8").split("const harnessChoices", 1)[1][:200]
    assert row["tagline"] == "Long software-engineering and research tasks"
    assert row["available"] is True and row["ready"] is True and row["providers"] == ["key", "chatgpt"]
    assert "openhands" in H.RESERVED and "openhands" in H.FIRST_USE and "openhands" not in H.NOT_SHIPPED
    assert "—" not in row["description"] + row["tagline"] and "Meshpool" not in row["description"]
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: None)               # no uvx on this computer
    row = next(h for h in H.load_all() if h["id"] == "openhands")
    assert row["available"] is False and "installs on first use" in row["install"]


def test_the_command_line_is_pinned():
    oh = H.OPENHANDS
    assert oh["command"] == "uvx"
    assert oh["args"][:6] == ["--exclude-newer", "2026-11-14", "--from", "openhands==1.16.0", "python", "-I"]
    assert oh["args"][-1] == "acp" and Path(oh["args"][6]) == Path(L.__file__) and Path(oh["args"][6]).is_file()
    assert H.OPENHANDS_PKG == "openhands==1.16.0"                          # an exact version, never a range or latest
    assert "@latest" not in json.dumps(oh) and ">=" not in json.dumps(oh)


def test_auto_holds_the_engine_back_as_measured(home, monkeypatch):
    from meshpool_harness import harness_router as HRT
    t = HRT.table()
    assert all("openhands" not in (c.get("scores") or {}) for c in t["categories"].values())
    e = t["engines"]["openhands"]
    assert e["route"] is False and "1.5x" in e["rule"]                       # the measured verdict, in the table
    m = e["measured"]
    assert m["openhands"]["solved"] == 13 and m["meshpool-code (profile c171)"]["solved"] == 10
    assert m["openhands"]["cost_usd_per_solved"] / m["meshpool-code (profile c171)"]["cost_usd_per_solved"] > 1.5
    monkeypatch.setattr("shutil.which", lambda n, *a, **k: "/usr/local/bin/" + n if n else None)
    for text in ("fix the failing test", "research the market and write a report", "refactor this repo"):
        r = HRT.route(text, "code")
        assert r["harness"] != "openhands" and all(x["harness"] != "openhands" for x in r["ranking"])


# ---------- model, key and environment --------------------------------------------------------------------------------

def _settings(env):
    return json.loads((Path(env["OPENHANDS_PERSISTENCE_DIR"]) / "agent_settings.json").read_text())


def test_meshpool_key_endpoint(home):
    env = H.prepare_openhands("deepseek-v4.1-flash", "chat-a")
    s = _settings(env)
    assert s["llm"]["model"] == "openai/deepseek-v4.1-flash" and s["llm"]["base_url"] == "https://llm.meshpool.ai/v1"
    assert s["llm"]["api_key"] is None and s["condenser"]["llm"]["api_key"] is None
    assert s["condenser"]["kind"] == "LLMSummarizingCondenser" and s["condenser"]["llm"]["usage_id"] == "condenser"
    assert [t["name"] for t in s["tools"]] == ["terminal", "file_editor", "task_tracker", "task_tool_set"]
    assert env["OPENAI_API_KEY"] == "mk-test-123456789"
    assert "mk-test" not in json.dumps(s)                                   # the key never goes into the file
    assert env["OPENHANDS_SUPPRESS_BANNER"] == "1" and env["LITELLM_LOCAL_MODEL_COST_MAP"] == "True"
    assert env["MESHPOOL_PARENT_PID"] == str(os.getpid()) and env["MESHPOOL_AGENT_PATH"] == os.environ["PATH"]
    other = H.prepare_openhands("deepseek-v4-pro", "chat-b")                # each chat its own settings file
    assert other["OPENHANDS_PERSISTENCE_DIR"] != env["OPENHANDS_PERSISTENCE_DIR"]
    assert _settings(other)["llm"]["model"] == "openai/deepseek-v4-pro"
    assert _settings(env)["llm"]["model"] == "openai/deepseek-v4.1-flash"
    assert other["OPENHANDS_CONVERSATIONS_DIR"] == env["OPENHANDS_CONVERSATIONS_DIR"]   # sessions reopen anywhere


def test_a_chatgpt_model_never_goes_to_the_key_endpoint(home, monkeypatch):
    monkeypatch.setattr(PV, "for_harness", lambda hid, model=None: "key")      # ChatGPT not signed in
    assert _settings(H.prepare_openhands("chatgpt:gpt-6.1-sol", "c"))["llm"]["model"] == "openai/deepseek-v4.1-flash"


def test_effort_maps_to_reasoning_effort(home):
    assert _settings(H.prepare_openhands("m", "c", "low"))["llm"]["reasoning_effort"] == "low"
    assert _settings(H.prepare_openhands("m", "c", "off"))["llm"]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in _settings(H.prepare_openhands("m", "c", ""))["llm"]   # OpenHands' own default


def test_chatgpt_goes_through_the_relay(home, monkeypatch):
    from meshpool_harness.core import chatgpt_relay
    monkeypatch.setattr(PV, "for_harness", lambda hid, model=None: "chatgpt")
    monkeypatch.setattr(chatgpt_relay, "env", lambda: {"MESHPOOL_CHATGPT_RELAY_URL": "http://127.0.0.1:5000/v1",
                                                       "MESHPOOL_CHATGPT_RELAY_KEY": "relay-token"})
    env = H.prepare_openhands("chatgpt:gpt-6.1-sol", "c")
    s = _settings(env)
    assert s["llm"]["model"] == "openai/gpt-6.1-sol" and s["llm"]["base_url"] == "http://127.0.0.1:5000/v1"
    assert env["OPENAI_API_KEY"] == "relay-token"


def test_azure_goes_through_the_key_relay(home, monkeypatch):
    monkeypatch.setattr(PV, "agent_endpoint", lambda prov="key": ("http://127.0.0.1:6000/v1", "relay-tok"))
    env = H.prepare_openhands("gpt-5-deploy", "c")
    assert _settings(env)["llm"]["base_url"] == "http://127.0.0.1:6000/v1" and env["OPENAI_API_KEY"] == "relay-tok"


def test_anthropic_style_endpoint(home, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.anthropic.com/v1")
    monkeypatch.setenv("MH_API_WIRE", "anthropic")
    env = H.prepare_openhands("claude-x", "c")
    s = _settings(env)
    assert s["llm"]["model"] == "anthropic/claude-x" and s["llm"]["base_url"] == "https://api.anthropic.com"
    assert env["ANTHROPIC_API_KEY"] == "mk-test-123456789" and "OPENAI_API_KEY" not in env


def test_the_process_starts_with_the_chats_settings(fake_oh):
    make, calls = fake_oh
    evs = []
    a = make(mode="auto", events=evs)
    a.send("hello")
    lines = [e["text"] for e in evs if e["type"] == "status"]
    assert lines[:2] == ["Working on this with the OpenHands engine.",
                         "Starting the OpenHands engine. The first time, it downloads itself once (about a minute)."]
    env = calls("initialize")[0]["env"]
    assert env["OPENHANDS_PERSISTENCE_DIR"].endswith(os.path.join("chats", a.id))
    assert env["OPENAI_API_KEY"] == "mk-test-123456789" and env["OPENHANDS_SUPPRESS_BANNER"] == "1"
    assert env["MESHPOOL_PARENT_PID"] == str(os.getpid()) and env["MESHPOOL_AGENT_PATH"]
    cred = H.credentials("openhands")
    assert {"LLM_API_KEY", "LLM_BASE_URL", "LLM_MODEL", "OPENAI_BASE_URL"} <= set(cred["env_unset"])


def test_a_new_model_restarts_openhands_on_the_same_session(fake_oh):
    make, calls = fake_oh
    a = make(mode="auto")
    a.send("one")
    first = a._p
    a.set_model("deepseek-v4-pro")
    assert not calls("session/set_model")                     # OpenHands ignores it: its settings file decides
    a.send("two")
    assert a._p is not first and first.poll() is not None
    assert calls("session/load")[-1]["params"]["sessionId"] == "8391ab6d-711e-421b-bbf0-5cb216915d39"
    s = json.loads((Path(calls("initialize")[-1]["env"]["OPENHANDS_PERSISTENCE_DIR"]) / "agent_settings.json")
                   .read_text())
    assert s["llm"]["model"] == "openai/deepseek-v4-pro" and a.model_now == "deepseek-v4-pro"


# ---------- approvals ---------------------------------------------------------------------------------------------------

def _cards():
    seen = []

    def approve(kind, title, detail, options):
        seen.append({"kind": kind, "title": title, "detail": detail, "options": [o["id"] for o in options]})
        return seen[-1].get("answer", "yes"), ""
    return seen, approve


def test_openhands_always_asks_and_meshpool_decides(fake_oh):
    make, calls = fake_oh
    for mode in ("ask", "edits", "auto"):
        assert H.OPENHANDS["modes"][mode] == "always-ask"
    a = make(mode="auto")
    a.send("RUN the tests")
    assert not calls("session/set_mode")                       # already in always-ask
    assert [r for r in calls() if "outcome" in r][-1]["outcome"] == {"outcome": "selected", "optionId": "accept"}


def test_ask_mode_shows_a_command_card_for_the_batch(fake_oh):
    make, calls = fake_oh
    seen, approve = _cards()
    evs = []
    a = make(mode="ask", approve=approve, events=evs)
    a.send("RUN the tests")
    assert len(seen) == 1 and seen[0]["kind"] == "bash" and seen[0]["detail"] == "python -m pytest -q"
    assert seen[0]["options"] == ["accept", "reject", "always_proceed"]           # no risk-based option
    assert [r for r in calls() if "outcome" in r][-1]["outcome"]["optionId"] == "accept"
    end = next(e for e in evs if e["type"] == "tool_end")
    assert end["output"] == "3 passed" and end["ok"] is True                # no "Tool: ...", no colour codes


def test_always_is_kept_by_meshpool_and_sent_as_a_plain_yes(fake_oh):
    make, calls = fake_oh

    def approve(kind, title, detail, options):
        return "always_proceed", ""
    a = make(mode="ask", approve=approve)
    a.send("RUN the tests")
    assert [r for r in calls() if "outcome" in r][-1]["outcome"] == {"outcome": "selected", "optionId": "accept"}


def test_reads_and_todo_lists_never_ask(fake_oh):
    make, calls = fake_oh
    seen, approve = _cards()
    a = make(mode="ask", approve=approve)
    a.plan = True                                              # not even in Plan
    a.send("READ the file")
    assert seen == [] and [r for r in calls() if "outcome" in r][-1]["outcome"]["optionId"] == "accept"


def test_accept_edits_lets_edits_through_and_asks_for_commands(fake_oh):
    make, calls = fake_oh
    seen, approve = _cards()
    a = make(mode="edits", approve=approve)
    a.send("EDIT greet.py")
    assert seen == [] and [r for r in calls() if "outcome" in r][-1]["outcome"]["optionId"] == "accept"
    a.send("BOTH: edit and remove the build folder")           # a batch with a command is a command card
    assert len(seen) == 1 and seen[0]["kind"] == "bash" and seen[0]["detail"] == "rm -rf build"
    assert "Editing /p/a.py" in seen[0]["title"]


def test_plan_refuses_changes(fake_oh):
    make, calls = fake_oh
    seen, approve = _cards()
    evs = []
    a = make(mode="auto", approve=approve, events=evs)
    a.plan = True
    a.send("EDIT greet.py")
    assert seen == [] and [r for r in calls() if "outcome" in r][-1]["outcome"]["optionId"] == "reject"
    assert next(e for e in evs if e["type"] == "tool_end")["ok"] is False


def test_a_failed_command_is_not_shown_as_done(fake_oh):
    make, _ = fake_oh
    evs = []
    make(mode="auto", events=evs).send("RUN FAIL")
    assert next(e for e in evs if e["type"] == "tool_end")["ok"] is False


# ---------- helpers, usage --------------------------------------------------------------------------------------------

def test_meshpool_helpers_are_offered(fake_oh):
    make, calls = fake_oh
    make(mode="auto").send("hello")
    names = [s["name"] for s in calls("session/new")[0]["params"]["mcpServers"]]
    assert "meshpool-web" in names and "meshpool-office" in names           # shared, not trimmed like Codex


def test_mcp_tool_names_read_as_the_tool(fake_oh):
    make, _ = fake_oh
    a = make(mode="auto")
    a.send("hello")
    assert a._mcp_label("meshpool-web_web_fetch", '{"url": "x"}') == ("web_fetch", 'meshpool web: {"url": "x"}')
    assert a._mcp_label("terminal", "") == ("terminal", "")


def test_usage_comes_from_the_running_totals_and_the_system_prompt_is_not_shown(fake_oh):
    make, _ = fake_oh
    evs = []
    a = make(mode="auto", events=evs)
    a.send("hello")
    a.send("again")
    assert a.usage["in"] == 2000 and a.usage["cached"] == 800 and a.usage["out"] == 60
    assert not any(e["type"] == "thought" and "System Prompt" in e["text"] for e in evs)


def test_reopened_session_totals_are_not_counted_again(fake_oh):
    make, _ = fake_oh
    a = make(mode="auto")
    a.loaded_from = "8391ab6d-711e-421b-bbf0-5cb216915d39"      # a chat from before a restart
    a.send("hello")
    assert a.usage["in"] == 1000 and a.usage["out"] == 30        # not the 5,000 of the replayed session


# ---------- parking and shutdown --------------------------------------------------------------------------------------

def _psutil():
    return pytest.importorskip("psutil")


def _alive(procs) -> list:
    """The processes still running and not zombies. One that exits between the two questions is gone, not an error
    (CI run 46479809535: psutil raised NoSuchProcess for a helper parking had just stopped)."""
    import psutil
    out = []
    for k in procs:
        try:
            if k.is_running() and k.status() != psutil.STATUS_ZOMBIE:
                out.append(k)
        except psutil.Error:
            pass
    return out


@posix
def test_an_idle_openhands_with_its_shell_and_helpers_is_parked(tmp_path):
    psutil = _psutil()
    launcher = tmp_path / "openhands_launch.py"                  # the name parking looks for
    launcher.write_text(textwrap.dedent("""
        import subprocess, sys, time
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", "meshpool_harness.agent.web_mcp_server"])
        sh = ["bash", "-i"] if sys.argv[1] == "idle" else ["bash", "-c", "sleep 300; true"]
        subprocess.Popen(sh, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        print("up", flush=True)
        time.sleep(300)
    """))
    procs = {}
    try:
        for how in ("idle", "busy"):
            uvx = subprocess.Popen([sys.executable, "-c", "import subprocess, sys; p = subprocess.Popen(sys.argv[1:]); "
                                    "p.wait()", sys.executable, str(launcher), how], stdout=subprocess.PIPE,
                                   text=True, start_new_session=True)
            assert uvx.stdout.readline().strip() == "up"
            time.sleep(0.5)
            procs[how] = uvx
        assert A.only_helpers(procs["idle"]) is True            # an idle shell and the helpers: nothing of the user's
        assert A.only_helpers(procs["busy"]) is False           # a command still runs in its shell
        a = A.ACPAgent.__new__(A.ACPAgent)
        a._p, a._in_turn, a.acp_session, a._idle_since = procs["idle"], False, "s1", time.time() - 500
        tree = psutil.Process(procs["idle"].pid).children(recursive=True)
        assert a.park_if_idle(time.time(), 120) is True
        end = time.time() + 10
        while _alive(tree) and time.time() < end:
            time.sleep(0.1)
        assert not _alive(tree)
        assert a.acp_session == "s1"                             # the next message reopens the same session
    finally:
        for p in procs.values():
            A._kill_tree(p)
            p.kill()


@posix
def test_the_launcher_ends_itself_and_its_commands_when_meshpool_is_gone(tmp_path):
    psutil = _psutil()
    fake = tmp_path / "fakepkg" / "openhands_cli"
    fake.mkdir(parents=True)
    (fake / "__init__.py").write_text("")
    (fake / "entrypoint.py").write_text(textwrap.dedent("""
        import os, subprocess, sys, time
        def main():
            subprocess.Popen(["sleep", "300"])
            print(os.getpid(), sys.argv[1:], os.environ.get("PATH"), flush=True)
            time.sleep(300)
    """))
    # meshpool's stand-in: starts the launcher, says its pid, and exits without closing it (a crash)
    parent = subprocess.Popen([sys.executable, "-c", textwrap.dedent(f"""
        import os, subprocess, sys
        env = dict(os.environ, MESHPOOL_PARENT_PID=str(os.getpid()), MESHPOOL_AGENT_PATH="/keep/this:/usr/bin:/bin",
                   PYTHONPATH={str(tmp_path / 'fakepkg')!r})
        p = subprocess.Popen([sys.executable, {L.__file__!r}, "acp"], env=env, stdout=subprocess.PIPE, text=True)
        print(p.stdout.readline().strip(), flush=True)
    """)], stdout=subprocess.PIPE, text=True)
    line = parent.stdout.readline().split(" ", 1)
    pid = int(line[0])
    assert "['acp']" in line[1] and line[1].rstrip().endswith("/keep/this:/usr/bin:/bin")   # meshpool's PATH back
    kids = psutil.Process(pid).children(recursive=True)
    assert kids
    parent.wait(10)
    end = time.time() + 15
    while (psutil.pid_exists(pid) or any(k.is_running() for k in kids)) and time.time() < end:
        try:
            if psutil.Process(pid).status() == psutil.STATUS_ZOMBIE:
                break
        except psutil.Error:
            pass
        time.sleep(0.2)
    alive = _alive(kids)
    assert alive == [] and (not psutil.pid_exists(pid) or psutil.Process(pid).status() == psutil.STATUS_ZOMBIE)


def test_the_launcher_puts_meshpools_path_back(monkeypatch):
    env_dir = os.path.join(os.sep, "cache", "uv", "env", "bin")
    exe = os.path.join(env_dir, "python")
    p = os.pathsep.join([env_dir, "/usr/bin", "/bin"])
    assert L.restore_path({"PATH": p}, exe) == os.pathsep.join(["/usr/bin", "/bin"])
    assert L.restore_path({"PATH": p, "MESHPOOL_AGENT_PATH": "/mine"}, exe) == "/mine"


def test_the_launcher_starts_openhands_acp_without_tmux(monkeypatch):
    import types
    got = {}
    factory = types.SimpleNamespace(_is_tmux_available=lambda: True)
    impl = types.SimpleNamespace(_is_tmux_available=lambda: True)
    mods = {"openhands.tools.terminal.terminal.factory": factory, "openhands.tools.terminal.impl": impl,
            "openhands_cli": types.ModuleType("openhands_cli"),
            "openhands_cli.entrypoint": types.SimpleNamespace(main=lambda: got.update(argv=list(sys.argv),
                                                                                       path=os.environ["PATH"]))}
    real_import = __import__

    def fake_import(name, *a, **k):
        if name in mods:
            return mods[name]
        if name.startswith("openhands"):
            raise ImportError(name)
        return real_import(name, *a, **k)
    monkeypatch.setattr("builtins.__import__", fake_import)
    monkeypatch.setattr(sys, "argv", ["openhands_launch.py", "acp"])
    monkeypatch.setenv("MESHPOOL_AGENT_PATH", "/meshpool/path")
    monkeypatch.delenv("MESHPOOL_PARENT_PID", raising=False)
    L.main()
    assert got == {"argv": ["openhands", "acp"], "path": "/meshpool/path"}
    assert factory._is_tmux_available() is False and impl._is_tmux_available() is False
    assert "MESHPOOL_AGENT_PATH" not in os.environ


def test_the_launcher_ends_all_when_the_parent_is_gone(monkeypatch):
    assert L.alive(os.getpid()) is True and L.alive(0) is False
    ended = []
    monkeypatch.setattr(L, "alive", lambda pid: False)
    monkeypatch.setattr(L, "end_all", lambda: ended.append(True))
    L.watch_parent(12345, every=0)
    assert ended == [True]


def test_an_mcp_argument_named_kind_is_passed_under_a_stand_in():
    schema = {"type": "object", "properties": {"kind": {"type": "string"}, "n": {"type": "integer"}},
              "required": ["kind"]}
    fixed = L.rename_schema(schema)
    assert set(fixed["properties"]) == {"kind_", "n"} and fixed["required"] == ["kind_"]
    assert L.rename_schema({"type": "object", "properties": {"n": {}}}) == {"type": "object", "properties": {"n": {}}}
    assert L.to_stand_in({"kind": "deck", "n": 1}, schema) == {"kind_": "deck", "n": 1}
    assert L.to_stand_in({"kind": "x"}, {"properties": {}}) == {"kind": "x"}           # a tool without one
    assert L.to_tool({"kind_": "deck", "n": 1}) == {"kind": "deck", "n": 1}


# ---------- cannot download ---------------------------------------------------------------------------------------------

def _runner(tmp_path, text: str) -> str:
    uvx = tmp_path / "bin" / "uvx"
    uvx.parent.mkdir(parents=True, exist_ok=True)
    uvx.write_text(f"#!{sys.executable}\nimport sys\nsys.stderr.write({text!r})\nsys.exit(2)\n")
    uvx.chmod(0o755)
    return str(uvx)


@posix
def test_offline_first_use_says_so(home):
    proj = home / "p"
    proj.mkdir()
    cmd = _runner(home, "error: Request failed after 3 retries\n  Caused by: Failed to fetch: "
                        "`https://pypi.org/simple/openhands/`\n  Caused by: client error (Connect)\n")
    evs = []
    a = A.ACPAgent(dict(H.OPENHANDS, command=cmd, builtin=False), str(proj), emit=evs.append, mode="auto")
    a.send("hello")
    err = next(e for e in evs if e["type"] == "error")["text"]
    assert err == ("OpenHands could not be downloaded. It installs on first use and needs the internet that one "
                   "time. Check your connection or proxy, then send your message again.")
    a2 = A.ACPAgent(dict(H.OPENHANDS, command=_runner(home / "x", "Traceback: boom\n"), builtin=False), str(proj),
                    emit=evs.append, mode="auto")
    with pytest.raises(A.ACPError) as e:
        a2._start()
    assert "could not be downloaded" not in str(e.value)                    # a crash is not called offline


def test_headless_run_counts_steps_of_an_outside_agent():
    from meshpool_harness.agent.tui_session import TermFrontend
    a = A.ACPAgent.__new__(A.ACPAgent)
    a.messages = [None]                                         # an outside agent keeps its own history
    assert TermFrontend._tool_steps(a) == 0
