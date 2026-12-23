"""0.0.47 stress test: "hi", a reply, then a deck request, and the chat said "The earlier session for this chat could not
be reopened, so the conversation so far went along with your message." Nothing had failed to reopen: meshpool's own
agent answered "hi", the deck request moved the chat to the office agent (Session.handoff), and that agent's first
session looked the same to the code as a lost one.

The notice is for one case only: a session this chat had on that agent was asked for again and did not come back. The
reason is then in the incident log. Real Sessions, the mock model (testkit/mock_llm.py) and a small ACP agent."""
import json
import os
import socket
import subprocess
import sys
import textwrap
import time
import types
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness.harnesses import acp as ACP
from meshpool_harness.harnesses import pi_rpc as PR

REPO = Path(__file__).resolve().parents[2]
NOTICE = "could not be reopened"

# An ACP agent that keeps its sessions on disk, as Hermes and Codex do: a new process can load them. LOAD=0: one that
# cannot. Delete store.json: its sessions are lost.
AGENT = textwrap.dedent('''
    import json, os, sys
    store, log, load = sys.argv[1], sys.argv[2], sys.argv[3] == "1"
    def send(o): sys.stdout.write(json.dumps(o) + "\\n"); sys.stdout.flush()
    def known(): return json.load(open(store)) if os.path.exists(store) else []
    mine = set()
    for line in sys.stdin:
        m = json.loads(line)
        meth, mid, p = m.get("method"), m.get("id"), m.get("params", {})
        with open(log, "a") as f: f.write(json.dumps({"method": meth, "text": str(p.get("prompt") or "")}) + "\\n")
        if meth == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": 1, "agentCapabilities": {"loadSession": load}}})
        elif meth == "session/new":
            sid = "s%d" % (len(known()) + 1)
            json.dump(known() + [sid], open(store, "w")); mine.add(sid)
            send({"jsonrpc": "2.0", "id": mid, "result": {"sessionId": sid}})
        elif meth == "session/load":
            if p["sessionId"] in known():
                mine.add(p["sessionId"]); send({"jsonrpc": "2.0", "id": mid, "result": {}})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32000, "message": "Session not found"}})
        elif meth == "session/prompt" and p["sessionId"] in mine:
            send({"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": p["sessionId"], "update": {
                "sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "Done."}}}})
            send({"jsonrpc": "2.0", "id": mid, "result": {"stopReason": "end_turn"}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "no such method or session"}})
''')


@pytest.fixture()
def env(tmp_path, monkeypatch):
    (tmp_path / "mh").mkdir()
    (tmp_path / "proj").mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    monkeypatch.setenv("MH_INCIDENTS", str(tmp_path / "incidents.jsonl"))
    monkeypatch.setenv("MH_AUTO_RESUME", "0")
    monkeypatch.setattr(C, "_INJECTED", set())
    monkeypatch.setattr(C, "SHELL", {})
    C.ensure_home()
    (tmp_path / "agent.py").write_text(AGENT)

    def manifest(load=True):
        return {"id": "fake-office", "name": "Office agent", "mode": "any", "type": "acp", "command": sys.executable,
                "args": [str(tmp_path / "agent.py"), str(tmp_path / "store.json"), str(tmp_path / "calls.jsonl"),
                         "1" if load else "0"], "office": False, "share_mcp": False, "available": True, "ready": True}
    return types.SimpleNamespace(tmp=tmp_path, proj=tmp_path / "proj", manifest=manifest, calls=lambda: [
        json.loads(x) for x in (tmp_path / "calls.jsonl").read_text().splitlines()])


def _said(events) -> list:
    return [e for e in events if NOTICE in str(e.get("text") or "")]


def _reasons(env) -> list:
    f = env.tmp / "incidents.jsonl"
    rows = [json.loads(x) for x in f.read_text().splitlines()] if f.exists() else []
    return [r["msg"] for r in rows if r["component"] == "harness" and r["code"] == "reopen"]


def _agent(env, events, cls=ACP.ACPAgent, **kw):
    return cls(env.manifest(**kw), str(env.proj), emit=events.append, approve=lambda *a, **k: ("allow_once", ""),
               mode="auto")


# ---------------------------------------------------------------------------------- the chat of the report, end to end
@pytest.fixture()
def api(env, monkeypatch):
    from meshpool_harness import harness_router as HRT
    from meshpool_harness.ui import agent_api as A
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    p = subprocess.Popen([sys.executable, str(REPO / "testkit" / "mock_llm.py"), str(port), str(env.tmp / "mock.jsonl")],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    for _ in range(200):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.05)
    for k, v in (("MESHPOOL_API_KEY", "test-key-1234"), ("MESHPOOL_BASE_URL", f"http://127.0.0.1:{port}/v1")):
        monkeypatch.setenv(k, v)
    C.write({"MESHPOOL_API_KEY": "test-key-1234", "MESHPOOL_BASE_URL": f"http://127.0.0.1:{port}/v1"})
    sessions = env.tmp / "mh" / "runs" / "sessions"
    monkeypatch.setitem(A.Agent.__init__.__globals__, "SESSIONS", sessions)
    monkeypatch.setattr(A, "SESSIONS", sessions)
    monkeypatch.setattr(A.Session, "_start_mcp", lambda self: self._mcp_ready.set())
    monkeypatch.setenv("MH_DCF_AGENT", "fake-office")            # the agent decks go to (Hermes in the app)
    get, ready = A.HR.get, HRT._ready
    monkeypatch.setattr(A.HR, "get", lambda hid, model=None: env.manifest() if hid == "fake-office" else get(hid, model))
    monkeypatch.setattr(HRT, "_ready", lambda kind: {**ready(kind), "fake-office": env.manifest()})
    yield A
    p.kill()


def _turn(s, text):
    s.send(text)
    end = time.time() + 90
    while time.time() < end and s.state != "idle":
        time.sleep(0.05)
    assert s.state == "idle", s.state


def test_a_second_message_that_moves_the_chat_to_another_agent_is_not_a_lost_session(env, api):
    s = api.Session(workdir=str(env.proj), harness="meshpool-work", kind="cowork")
    s.ctx_pending = False
    try:
        _turn(s, "hi")
        assert s.harness["id"] == "meshpool-work" and [e for e in s.events if e["type"] == "assistant"]
        _turn(s, "make a 5 slide deck on the water cycle")
        assert s.harness["id"] == "fake-office"                                    # decks moved to the office agent
        assert not _said(s.events), _said(s.events)
        first = next(c["text"] for c in env.calls() if c["method"] == "session/prompt")
        assert "This chat started earlier" in first and "User: hi" in first         # and it knows the chat so far
        _turn(s, "make the titles shorter in the deck")                             # its own session from here on
        # The chat used to go to meshpool's own agent and back on every office message, with a new session each time.
        methods = [c["method"] for c in env.calls()]
        assert methods.count("session/new") == 1 and not _said(s.events) and not _reasons(env)
        assert [e["text"] for e in s.events if e.get("using")] == ["Using Office agent"]
    finally:
        s.agent.close()


def test_an_office_agent_that_can_no_longer_run_still_hands_back_to_meshpools_own(env, api, monkeypatch):
    s = api.Session(workdir=str(env.proj), harness="meshpool-work", kind="cowork")
    s.ctx_pending = False
    try:
        _turn(s, "make a 5 slide deck on the water cycle")
        assert s.harness["id"] == "fake-office"
        ready = api.HR.load_all
        from meshpool_harness import harness_router as HRT
        monkeypatch.setattr(HRT, "_ready", lambda kind: {h["id"]: h for h in ready() if h["id"] == "meshpool-work"})
        s._office_to_own("make the titles shorter in the deck")
        assert s.harness["id"] == "meshpool-work"
    finally:
        getattr(s.agent, "close", lambda: None)()


# ------------------------------------------------------------------------------------------------------- one ACP agent
def test_a_chat_with_one_short_turn_reopens_after_a_restart(env):
    events = []
    a = _agent(env, events)
    a.send("hi")
    a.close()                                                    # parked, or the app was quit
    a.send("make a deck")
    data = json.loads(json.dumps({"id": a.id, "workdir": str(env.proj), "events": a.events, "title": "",
                                  "acp_session": a.acp_session}))
    a.close()
    b = ACP.ACPAgent.resume(data, env.manifest(), emit=events.append, mode="auto")
    try:
        b.send("and one more slide")
    finally:
        b.close()
    m = [c["method"] for c in env.calls()]
    assert m.count("session/new") == 1 and m.count("session/load") == 2
    assert not _said(events) and not _reasons(env)


def test_a_session_that_really_is_gone_says_so_once_and_logs_why(env):
    events = []
    a = _agent(env, events)
    try:
        a.send("hi")
        a.close()
        (env.tmp / "store.json").unlink()
        a.send("make a deck")
        assert len(_said(events)) == 1 and _reasons(env) == ["Session not found"]
        a.send("shorter titles")
        assert len(_said(events)) == 1
    finally:
        a.close()


def test_a_first_message_that_failed_before_a_session_opened_leaves_nothing_to_reopen(env, monkeypatch):
    events = []
    a = _agent(env, events)
    try:
        start = a._start
        monkeypatch.setattr(a, "_start", lambda: (_ for _ in ()).throw(ACP.ACPError("could not start")))
        a.send("hi")
        monkeypatch.setattr(a, "_start", start)
        a.send("hi again")
        assert not _said(events) and not _reasons(env)
    finally:
        a.close()


def test_undo_opens_a_new_session_on_purpose_and_does_not_call_it_a_failure(env):
    events = []
    a = _agent(env, events)
    try:
        a.send("hi")
        a.forget_session()
        a.send("make a deck")
        assert not _said(events) and not _reasons(env)
        assert "User: hi" in [c["text"] for c in env.calls() if c["method"] == "session/prompt"][-1]
    finally:
        a.close()


def test_an_agent_that_cannot_reopen_a_session_is_not_ended_while_idle(env, monkeypatch):
    """Parking ends the agent's process to free memory and counts on session/load to bring the chat back. For an agent
    without it, parking itself lost the session."""
    monkeypatch.setattr(ACP, "only_helpers", lambda p: True)
    for load in (False, True):
        a = _agent(env, [], load=load)
        try:
            a.send("hi")
            assert a.park_if_idle(time.time() + 1000, 100) is load
        finally:
            a.close()


# ------------------------------------------------------------------------------------------------------------------ Pi
def _pi(env, monkeypatch, data=None):
    """A PiAgent whose process is never started: _start runs up to the spawn."""
    monkeypatch.setattr(PR, "node_exe", lambda: sys.executable)
    monkeypatch.setattr(PR, "pi_cli", lambda: env.tmp / "pi.js")
    monkeypatch.setattr(PR, "prepare", lambda *a, **k: env.tmp / "pihome")
    monkeypatch.setattr(PR, "_takes_no_approve", lambda node, cli: False)
    monkeypatch.setattr(PR, "skill_args", lambda h: [])

    class Stop(Exception):
        pass

    def popen(*a, **k):
        raise Stop
    monkeypatch.setattr(PR.subprocess, "Popen", popen)
    man = {"id": "pi", "name": "Pi", "mode": "code"}
    a = PR.PiAgent.resume(data, man, mode="auto") if data else PR.PiAgent(man, str(env.proj), mode="auto")

    def start():
        with pytest.raises(Stop):
            a._start()
        if getattr(a, "_err", None):
            a._err.release()
        return a._carry, a._lost
    return a, start


TALK = [{"type": "user", "text": "hi"}, {"type": "assistant", "text": "Hello."}]


def test_pi_taking_over_a_chat_has_no_earlier_session(env, monkeypatch):
    a, start = _pi(env, monkeypatch)
    a.events = list(TALK)                                        # what handoff() gives it
    assert start() == (True, "")
    a.save()                                                     # the app restarts before Pi answered anything
    from meshpool_harness import session_store as SS
    b, start = _pi(env, monkeypatch, SS.read(a.dir))
    b.events = list(TALK)
    assert start() == (True, "")


def test_pi_session_files_that_disappeared_are_a_real_loss(env, monkeypatch):
    a, start = _pi(env, monkeypatch)
    (a.dir / "pi").mkdir(parents=True)
    f = a.dir / "pi" / "2026-12-01_abc.jsonl"
    f.write_text('{"type":"session"}\n')
    a.events = list(TALK)
    a.save()                                                     # the end of the first turn
    f.unlink()
    carry, lost = start()
    assert carry and "session file" in lost
    a.forget_session()                                           # Undo: a new session on purpose
    a._carry, a._lost = False, ""
    assert start() == (True, "")


if os.name == "nt":
    pytestmark = pytest.mark.skip(reason="the agent stands in as a POSIX child process")
