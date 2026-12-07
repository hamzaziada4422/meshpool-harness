"""Audit 0.0.23, B4 (the rest): each Pi or Hermes chat started its own set of MCP helpers (+4 and +5 processes) and kept
them while the chat stayed open: 16 children after 8 chats.

An outside agent idle for MH_HARNESS_PARK_S is now ended with its helpers; the next message starts it again on the same
session (Pi --continue, ACP session/load). Here N chats, each with a fake agent process and its helpers, go idle: none
of their helpers is left. A chat in a turn, one used a moment ago, and one whose agent still runs a command of the
user's are left alone."""
import os
import subprocess
import sys
import textwrap
import threading
import time

import pytest

from meshpool_harness.harnesses import acp as A
from meshpool_harness.harnesses import pi_rpc as P

posix = pytest.mark.skipif(os.name == "nt", reason="process trees counted with POSIX tools")

# A fake agent (Pi's node, or Hermes' Python): it starts its MCP servers the way they are configured, plus, when asked,
# one command of the user's, and waits.
AGENT = textwrap.dedent("""
    import subprocess, sys, time
    helpers = ["meshpool_harness.agent.office_mcp_server", "meshpool_harness.agent.assistant_mcp_server",
               "meshpool_harness.agent.web_mcp_server", "@modelcontextprotocol/server-memory@2.2.2"]
    for h in helpers:
        subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)", h])
    if sys.argv[1] == "command":
        subprocess.Popen(["sleep", "300"])
    print("up", flush=True)
    time.sleep(300)
""")


def _agent_proc(extra: str = "") -> subprocess.Popen:
    p = subprocess.Popen([sys.executable, "-c", AGENT, extra or "-"], stdout=subprocess.PIPE, text=True,
                         start_new_session=True)
    assert p.stdout.readline().strip() == "up"
    return p


def _tree(p) -> list:
    import psutil
    try:
        return [k for k in psutil.Process(p.pid).children(recursive=True)]
    except psutil.Error:
        return []


def _alive(procs) -> list:
    import psutil
    out = []
    for k in procs:
        try:
            if k.is_running() and k.status() != psutil.STATUS_ZOMBIE:
                out.append(k)
        except psutil.Error:
            pass
    return out


def _acp(p, idle_for: float) -> A.ACPAgent:
    a = A.ACPAgent.__new__(A.ACPAgent)
    a._p, a._in_turn, a.acp_session = p, False, "sess-1"
    a._idle_since = time.time() - idle_for
    return a


def _pi(p, idle_for: float) -> P.PiAgent:
    a = P.PiAgent.__new__(P.PiAgent)
    a._p, a._turn_live, a._held, a._pi_steering, a.resume = p, False, [], [], False
    a._idle_since = time.time() - idle_for
    return a


@pytest.fixture(autouse=True)
def _park_after(monkeypatch):
    monkeypatch.setenv("MH_HARNESS_PARK_S", "120")
    A._IDLE.clear()
    # The park loop an earlier test on this worker started (watch_idle) wakes every 30 s and parks whatever is idle
    # long enough: it once ended 12 of these 32 helpers right after they started, before the test counted them. Here
    # only the test's own calls park.
    real, me = A.park_idle, threading.current_thread()
    monkeypatch.setattr(A, "park_idle", lambda *a, **k: real(*a, **k) if threading.current_thread() is me else 0)
    yield
    A._IDLE.clear()


@posix
def test_n_idle_pi_and_hermes_chats_leave_no_helpers():
    pytest.importorskip("psutil")
    procs, agents = [], []
    try:
        for i in range(8):                                          # 8 chats, as in the audit: Pi and Hermes in turn
            p = _agent_proc()
            procs.append(p)
            a = (_pi if i % 2 else _acp)(p, idle_for=121)
            agents.append(a)
            A.watch_idle(a)
        helpers = [k for p in procs for k in _tree(p)]
        assert len(helpers) == 8 * 4                                # every chat started its own set
        assert A.park_idle() == 8
        end = time.time() + 10
        while _alive(helpers) and time.time() < end:
            time.sleep(0.1)
        assert _alive(helpers) == []                                # none of the 32 helpers is left
        assert all(p.poll() is not None for p in procs)
        acp = [a for a in agents if isinstance(a, A.ACPAgent)]
        pi = [a for a in agents if isinstance(a, P.PiAgent)]
        assert all(a.acp_session == "sess-1" for a in acp)          # the next message reopens the same session
        assert all(a._p is None and a.resume for a in pi)           # Pi starts again with --continue
        assert A.park_idle() == 0                                   # parked once
    finally:
        for p in procs:
            A._kill_tree(p)


@posix
def test_a_chat_in_a_turn_used_a_moment_ago_or_running_a_command_keeps_its_agent():
    pytest.importorskip("psutil")
    busy, recent, command = _agent_proc(), _agent_proc(), _agent_proc("command")
    try:
        a_busy = _acp(busy, idle_for=500)
        a_busy._in_turn = True
        a_recent = _pi(recent, idle_for=10)
        a_cmd = _acp(command, idle_for=500)
        for a in (a_busy, a_recent, a_cmd):
            A.watch_idle(a)
        assert A.park_idle() == 0
        assert busy.poll() is None and recent.poll() is None and command.poll() is None
        a_busy._in_turn = False
        assert A.park_idle(time.time() + 1000) == 2                 # busy (now idle) and recent; the command still runs
        assert command.poll() is None
    finally:
        for p in (busy, recent, command):
            A._kill_tree(p)


def test_parking_is_off_at_zero(monkeypatch):
    monkeypatch.setenv("MH_HARNESS_PARK_S", "0")
    a = A.ACPAgent.__new__(A.ACPAgent)
    A.watch_idle(a)
    assert len(A._IDLE) == 0 and A.park_idle() == 0


def test_a_turn_that_starts_is_never_parked(monkeypatch):
    """send() clears the idle mark under the same lock park_if_idle takes: a message that arrives as the agent is
    parked either finds it parked (and starts it again) or keeps it."""
    a = A.ACPAgent.__new__(A.ACPAgent)
    a._p = type("Proc", (), {"poll": lambda self: None, "pid": os.getpid()})()
    a._in_turn, a._idle_since = False, None                       # a turn started: no idle mark
    closed = []
    a.close = lambda: closed.append(1)
    assert a.park_if_idle(time.time() + 10 ** 6, 120) is False and closed == []
