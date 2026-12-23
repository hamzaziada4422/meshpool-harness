"""Chats share one copy of the helpers' tool descriptions (0.0.52, the one-hour soak: 155 KB a chat, kept 15 minutes)."""
from __future__ import annotations

import copy
import json

from meshpool_harness.agent import mcp as M

SPEC = {"command": "python", "args": ["-m", "one"]}
TOOLS = [{"name": f"t{i}", "description": "does a thing", "inputSchema": {"$schema": "x", "type": "object", "properties": {
    "path": {"type": "string"}}}} for i in range(3)]


def test_chats_share_one_copy_of_a_tool_list(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    M.save_tools("one", SPEC, TOOLS, {"v": 1})
    a, b = M.cached_tools("one", SPEC), M.cached_tools("one", SPEC)
    assert a[0] == TOOLS and a[0][0] is b[0][0]
    M.save_tools("two", {"command": "python", "args": ["-m", "two"]}, TOOLS[:1], {})      # another server's list
    assert M.cached_tools("one", SPEC)[0][0] is a[0][0]


def test_a_new_list_is_seen_at_once(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    M.save_tools("one", SPEC, TOOLS, {})
    assert len(M.cached_tools("one", SPEC)[0]) == 3
    M.save_tools("one", SPEC, TOOLS[:2], {})
    assert len(M.cached_tools("one", SPEC)[0]) == 2
    M._cache_file().write_text("{", encoding="utf-8")                     # damaged: no list, as before
    assert M.cached_tools("one", SPEC) is None
    M._cache_file().unlink()
    assert M.cached_tools("one", SPEC) is None


def test_offering_the_tools_does_not_change_the_shared_list(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    M.save_tools("one", SPEC, TOOLS, {})
    shared = M.cached_tools("one", SPEC)[0]
    was = copy.deepcopy(shared)
    m = M.Manager.__new__(M.Manager)
    s = M.Server("one", dict(SPEC), tmp_path, [])
    s.tools, s.status = s._offered(shared), "connected"
    import threading
    m._lock, m.servers, m._sig, m._names, m.map = threading.RLock(), {"one": s}, None, {}, {}
    monkeypatch.setattr(m, "internet_off", lambda: False, raising=False)
    monkeypatch.setattr(m, "_resource_schemas", lambda: [], raising=False)
    out = m.schemas()
    assert len(out) == 3 and "$schema" not in json.dumps(out)
    assert shared == was
