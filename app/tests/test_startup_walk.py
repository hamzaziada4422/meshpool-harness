"""Hamza, 8 Dec 2026: "This is not a GitHub and GitLab specific problem. This is a general problem." Starting a chat on
ANY agent, with ANY tool server or connector configured, must not connect, probe or print before the user's first
message unless that chat needs it, and a tool or agent that fails goes to the incident log, never into the chat.
One walk over every agent meshpool ships and every kind of tool server: the class stays fixed, not each case."""
from __future__ import annotations

import json
import socket
import subprocess
import threading

import pytest

from meshpool_harness import config as C
from meshpool_harness import harnesses as HR
from meshpool_harness import incidents as INC
from meshpool_harness.agent import mcp as M
from tests.test_startup_no_connector_calls import SPEC, TOOL, Wire

CONNECTORS = ("github", "gitlab", "jira", "linear")          # signed-in web connectors: tool lists saved at sign-in
AGENTS = [HR.BUILTIN[0], HR.BUILTIN[1], HR.PI, HR.AUTO, HR.CODEX, HR.OPENCODE, HR.OPENHANDS]


@pytest.fixture
def world(tmp_path, monkeypatch):
    from meshpool_harness.ui import agent_api as A
    home = tmp_path / "mh"
    home.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(home / "meshpool.config"))
    monkeypatch.setenv("MH_INCIDENTS", "1")
    monkeypatch.setenv("MH_STRICT_MCP", "1")                      # this run's servers only
    sessions = home / "runs" / "sessions"
    monkeypatch.setitem(A.Agent.__init__.__globals__, "SESSIONS", sessions)
    monkeypatch.setattr(A, "SESSIONS", sessions)
    C.write({"MESHPOOL_API_KEY": "mk-123456789"})
    monkeypatch.setattr(M, "_Http", Wire)
    monkeypatch.setattr(M, "recently_failed", lambda *a, **k: None)
    Wire.made, Wire.log = [], []
    # every connector has been signed in before: its tool list is saved
    for name in CONNECTORS:
        s = M.Server(name, dict(SPEC), M.C.runs_dir() / "mcp-logs", [])
        s.start(timeout=5)
        assert s.status == "connected", s.error
    Wire.made, Wire.log = [], []
    servers = {n: dict(SPEC) for n in CONNECTORS}
    servers["a-broken-user-server"] = {"command": "/nonexistent/meshpool-test-server", "args": []}
    from meshpool_harness.harnesses import acp
    monkeypatch.setattr(acp, "office_extra", lambda workdir: dict(servers))
    spawned, connected = [], []
    real_popen = subprocess.Popen.__init__

    def popen(self, args, *a, **k):
        spawned.append(str(args)[:100])
        return real_popen(self, args, *a, **k)
    monkeypatch.setattr(subprocess.Popen, "__init__", popen)
    real_cc = socket.create_connection
    monkeypatch.setattr(socket, "create_connection", lambda addr, *a, **k: connected.append(addr) or real_cc(addr, *a, **k))
    proj = tmp_path / "proj"
    proj.mkdir()
    return A, proj, spawned, connected


def _lines():
    p = INC.path()
    return [json.loads(x) for x in p.read_text().splitlines()] if p and p.exists() else []


@pytest.mark.parametrize("agent", AGENTS, ids=[a["id"] for a in AGENTS])
def test_starting_a_chat_is_silent_and_idle_on_every_agent(world, agent, monkeypatch):
    A, proj, spawned, connected = world
    monkeypatch.setattr(HR, "get", lambda hid, model=None, _g=HR.get: dict(agent, available=True, ready=True) if hid == agent["id"] else _g(hid, model))
    s = A.Session(workdir=str(proj), harness=agent["id"], kind=agent.get("mode") if agent.get("mode") != "any" else "code")
    done = threading.Event()
    outside = agent["type"] in ("acp", "pi")           # an outside agent runs its own tools: nothing of ours starts
    threading.Thread(target=lambda: (s._mcp_ready.wait(2 if outside else 30), done.set()), daemon=True).start()
    assert done.wait(40)
    assert s.state in ("idle", "starting")
    shown = [e for e in s.events if e.get("type") in ("status", "error")]
    assert shown == [], f"{agent['id']}: the chat said something before the user wrote: {shown}"
    assert Wire.made == [] and Wire.log == [], f"{agent['id']}: a connector was contacted: {Wire.log}"
    assert not [x for x in connected if x[1] != 0 and x[0] not in ("127.0.0.1", "localhost", "::1")], connected
    assert not [p for p in spawned if "nonexistent" not in p and ("npx" in p or "uvx" in p or "node" in p)], spawned


def test_a_tool_server_that_cannot_start_is_an_incident_not_a_chat_line(world):
    A, proj, spawned, connected = world
    s = A.Session(workdir=str(proj), harness="meshpool-code", kind="code")
    assert s._mcp_ready.wait(40)
    assert [e for e in s.events if e.get("type") in ("status", "error")] == []
    bad = [r for r in _lines() if r["component"] == "mcp" and "a-broken-user-server" in r["msg"]]
    assert bad, _lines()


# ---- one place turns a model id into the name an agent sends (providers.agent_model) --------------------------------
VARIANTS = ["", "deepseek-v4.1-flash", "key:deepseek-v4.1-flash", "claude:claude-x", "chatgpt:gpt-6", "  deepseek-v4-flash "]


@pytest.mark.parametrize("model", VARIANTS)
def test_every_agent_sends_the_same_model_name(world, model, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.harnesses import pi_rpc
    monkeypatch.delenv("MH_MODEL", raising=False)
    want = PV.agent_model(model)
    assert want and ":" not in want and want == want.strip()
    assert pi_rpc._pi_model(model)[1] in (want, PV.split(model)[1])      # chatgpt models stay chatgpt's
    env = HR.prepare_codex(model, "c1")
    cfg = (HR.Path(env["CODEX_HOME"]) / "config.toml").read_text()
    assert f'model = "{want}"' in cfg
    HR.prepare_opencode(model, "c1")
    oc = json.loads((HR._chat_dir(HR.opencode_home(), "c1") / "opencode.json").read_text())
    assert oc["model"] in (f"meshpool/{want}", f"meshpool/{PV.split(model)[1]}")
    # the same id twice is the same answer: routing and model choice are deterministic
    assert PV.agent_model(model) == want


def test_no_agent_hardcodes_the_default_model():
    """The default model is named once (providers.DEFAULT_MODEL): a price decision (D1) changes one line. What may
    still carry the id: the settings text, price and capability tables, sample rows and comments."""
    import pathlib
    import re
    root = pathlib.Path(HR.__file__).resolve().parent
    keep = {"providers.py", "config.py", "shadow.py", "receipts.py", "modelcaps.py", "usage.py", "prices.py", "acp.py"}
    bad = []
    for p in root.rglob("*.py"):
        if p.name in keep or "vendor" in p.parts or "data" in p.parts:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            if "deepseek-v4.1-flash" in line and not re.match(r"\s*#", line):
                bad.append(f"{p.relative_to(root)}:{n}")
    assert bad == [], f"the default model is spelled out in code: {bad}"


# ---- routing is deterministic: rules only, no model call before the user's reply -----------------------------------
PROMPTS = ["make a powerpoint about the water cycle", "Build a DCF for Edita Food Industries", "fix the failing test in calc.py",
           "make an excel budget for a small cafe", "summarise this pdf in 5 slides", "hi", "what is in this folder",
           "write a memo to the board", "refactor the parser", "", "turn this DCF into a deck", "edit slide 3"]


@pytest.mark.parametrize("kind", ["cowork", "code"])
def test_routing_is_deterministic_and_never_calls_a_model(kind, tmp_path):
    from meshpool_harness.hrouter.route import route
    for text in PROMPTS:
        a, b = route(text, [], str(tmp_path), kind), route(text, [], str(tmp_path), kind)
        assert (a.spec, a.base, a.family, a.sub) == (b.spec, b.base, b.family, b.sub), text
        assert not a.used_model_call and not b.used_model_call, text
