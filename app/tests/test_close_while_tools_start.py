"""A chat closed while its MCP servers are still starting stops them at once. Before, close() only reached servers
that had finished starting (self.mcp is set when start() returns), so a chat closed early, a fork or a quickly closed
tab, kept up to a dozen helper processes running for as long as their start took (up to 45 s), and a run of chats
opened and closed together stacked them up."""
import threading
import time

from meshpool_harness.agent import core
from meshpool_harness.ui import agent_api as A
from meshpool_harness import chats


class SlowManager:
    """A Manager whose start waits until it is closed, like servers still starting when the chat closes."""
    made: list = []

    def __init__(self, *a, **k):
        self.closed = threading.Event()
        self.started = threading.Event()
        SlowManager.made.append(self)

    def start(self, timeout=45, **k):
        self.started.set()
        self.closed.wait(timeout)
        return self

    def close(self):
        self.closed.set()

    def status(self):
        return []


def test_closing_a_chat_stops_servers_that_are_still_starting(tmp_path, monkeypatch):
    sessions = tmp_path / "runs" / "sessions"
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-key-123456")
    monkeypatch.setenv("MH_RUNS_DIR", str(tmp_path / "runs"))
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    for mod in (core, A, chats):
        monkeypatch.setattr(mod, "SESSIONS", sessions)
    monkeypatch.setattr(A, "LIVE", {})
    SlowManager.made = []
    monkeypatch.setattr(A.M, "Manager", SlowManager)
    proj = tmp_path / "proj"
    proj.mkdir()
    s = A.Session(workdir=str(proj), harness="meshpool-code", kind="code")
    end = time.time() + 20
    while time.time() < end and not (SlowManager.made and SlowManager.made[0].started.is_set()):
        time.sleep(0.02)
    assert SlowManager.made and SlowManager.made[0].started.is_set()     # its servers are starting
    t0 = time.monotonic()
    s.close()
    assert SlowManager.made[0].closed.is_set()                         # close() reached the start in flight
    assert s._mcp_ready.wait(5) and time.monotonic() - t0 < 5           # and the start ended with it
