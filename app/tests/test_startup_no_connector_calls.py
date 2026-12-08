"""What happens before the first model call (Hamza, 8 Dec 2026: "it calls on random things before the model call starts,
like GitLab and GitHub"). A signed-in connector is a web server: starting a chat must not connect to it. Its tools come
from the saved list and the connection opens on the first call that uses it."""
from __future__ import annotations


from meshpool_harness.agent import connector_bridge as CB
from meshpool_harness.agent import mcp as M

SPEC = {"url": "https://mcp.example.test/mcp", "headers": {"Authorization": "Bearer t"}, "connector": True}
TOOL = {"name": "list_issues", "description": "List issues", "inputSchema": {"type": "object", "properties": {}}}


class Wire(M._Http):
    """A web server that records every message instead of using the network."""
    made: list = []
    log: list = []

    def __init__(self, name, spec):
        Wire.made.append(name)
        self.url, self.headers, self.session, self.version = spec["url"], {}, None, None

    def request(self, rid, method, params, timeout):
        Wire.log.append(method)
        if method == "initialize":
            return {"result": {"serverInfo": {"name": "fake"}, "capabilities": {}, "protocolVersion": M.PROTOCOL}}
        if method == "tools/list":
            return {"result": {"tools": [TOOL]}}
        return {"result": {"content": [{"type": "text", "text": "3 issues"}]}}

    def notify(self, method, params=None):
        Wire.log.append(method)

    def close(self):
        pass


def _fresh(monkeypatch):
    Wire.made, Wire.log = [], []
    monkeypatch.setattr(M, "_Http", Wire)
    monkeypatch.setattr(M, "recently_failed", lambda *a, **k: None)


def _first_start(monkeypatch):
    """The first start of a connector connects once and saves its tool list."""
    s = M.Server("github", dict(SPEC), M.C.runs_dir() / "mcp-logs", [])
    s.start(timeout=5)
    assert s.status == "connected", s.error
    assert Wire.log[:1] == ["initialize"] and "tools/list" in Wire.log
    Wire.made, Wire.log = [], []


def test_connector_starts_from_saved_tools_without_a_connection(monkeypatch):
    _fresh(monkeypatch)
    _first_start(monkeypatch)
    s = M.Server("github", dict(SPEC), M.C.runs_dir() / "mcp-logs", [])
    assert s.start_lazy() is True
    assert s.status == "connected" and [t["name"] for t in s.tools] == ["list_issues"]
    assert Wire.made == [] and Wire.log == []          # nothing reached the connector


def test_connector_connects_on_its_first_tool_call(monkeypatch):
    _fresh(monkeypatch)
    _first_start(monkeypatch)
    s = M.Server("github", dict(SPEC), M.C.runs_dir() / "mcp-logs", [])
    assert s.start_lazy()
    (out, failed), _ = s.call_with_images("list_issues", {})
    assert (out, failed) == ("3 issues", False)
    assert Wire.log[0] == "initialize" and Wire.log.count("initialize") == 1 and "tools/call" in Wire.log
    s.call_with_images("list_issues", {})              # connected once, not on every call
    assert Wire.log.count("initialize") == 1


def test_chat_start_makes_no_connector_call_before_the_first_model_call(monkeypatch, tmp_path):
    _fresh(monkeypatch)
    _first_start(monkeypatch)
    monkeypatch.setattr(M, "active_config", lambda *a, **k: {"github": dict(SPEC), "gitlab": {**SPEC, "url": "https://gitlab.example.test/mcp"}})
    monkeypatch.setattr(M, "project_servers", lambda *a, **k: {})
    # gitlab was connected before too: its list is saved
    s = M.Server("gitlab", {**SPEC, "url": "https://gitlab.example.test/mcp"}, M.C.runs_dir() / "mcp-logs", [])
    s.start(timeout=5)
    Wire.made, Wire.log = [], []
    mgr = M.Manager([str(tmp_path)], path=tmp_path / "mcp.json")
    mgr.start(timeout=5)
    try:
        assert sorted(mgr.servers) == ["github", "gitlab"]
        assert all(v.status == "connected" for v in mgr.servers.values())
        assert Wire.made == [] and Wire.log == []      # no connection, no message, before any model call
    finally:
        mgr.close()


def test_connector_bridge_for_a_harness_waits_for_a_tool_call(monkeypatch):
    _fresh(monkeypatch)
    _first_start(monkeypatch)
    from meshpool_harness import mcp_apps as CN
    monkeypatch.setattr(CN, "servers", lambda: {"github": dict(SPEC)})
    server = CB.connect("github")
    assert server.status == "connected" and Wire.log == []
    assert set(CB.tools_for(server)) == {"list_issues"}


def test_opencode_missing_node_says_what_to_do_in_plain_words(monkeypatch):
    from meshpool_harness import harnesses as H
    note = H.OPENCODE["install"]
    assert "Node.js" in note and "nodejs.org" in note
    assert "installs on first use" not in note and "connected apps" not in H.OPENCODE["description"]


def test_failed_connector_is_not_a_line_in_an_unrelated_chat():
    """GitLab timing out on a water-cycle deck request: Settings and the trace know, the chat does not say."""
    from meshpool_harness.agent import mcp as MM
    s = MM.Server("gitlab", {**SPEC, "url": "https://gitlab.example.test/mcp"}, MM.C.runs_dir() / "mcp-logs", [])
    s.status, s.error = "error", "could not reach it: handshake timed out"
    mgr = MM.Manager(["."])
    mgr.servers["gitlab"] = s
    row = mgr.status()[0]
    assert row["connector"] is True and row["status"] == "error"


def test_opencode_model_ids_are_matched_with_their_provider_prefix():
    from meshpool_harness.harnesses import acp
    a = acp.ACPAgent.__new__(acp.ACPAgent)
    a.model, a.acp_session, a.manifest = "deepseek-v4.1-flash", "s1", {"id": "opencode", "name": "OpenCode"}
    a.available_models = [{"id": "meshpool/deepseek-v4.1-flash"}, {"id": "meshpool/other"}]
    a.model_now, a.effort, a.events = "", "", []
    sent = []
    a._request = lambda m, p, timeout=0: sent.append((m, p))
    a._emit = lambda ev: sent.append(("emit", ev))
    a._apply_model()
    assert sent == [("session/set_model", {"sessionId": "s1", "modelId": "meshpool/deepseek-v4.1-flash"})]


def test_a_refused_model_change_stays_out_of_the_chat():
    from meshpool_harness.harnesses import acp
    a = acp.ACPAgent.__new__(acp.ACPAgent)
    a.model, a.acp_session, a.manifest = "deepseek-v4.1-flash", "s1", {"id": "opencode", "name": "OpenCode"}
    a.available_models, a.model_now, a.effort = [], "", ""
    said = []

    def refuse(m, p, timeout=0):
        raise acp.ACPError("Invalid params: model not found")
    a._request, a._emit = refuse, said.append
    a._apply_model()
    assert said == []
