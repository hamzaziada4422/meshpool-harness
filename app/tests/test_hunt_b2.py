"""Faults the standing hunt found, round 2: each test does what the person did."""
from __future__ import annotations

import json
import sys

import pytest

from meshpool_harness import config as C
from meshpool_harness import policy as POL
from meshpool_harness.agent import mcp as M
from meshpool_harness.harnesses.acp import office_extra

# ----------------------------------------------------------------------- a policy without connectors, and Office tools

OFFICE = "meshpool-office"
OURS = ["-m", "meshpool_harness.agent.office_mcp_server"]


@pytest.fixture
def policy(tmp_path, monkeypatch):
    home, chat = tmp_path / "home", tmp_path / "chat"
    home.mkdir()
    chat.mkdir()
    monkeypatch.setenv("MESHPOOL_HOME", str(home))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    monkeypatch.setattr(C, "SHELL", {})
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")

    def put(text):
        (tmp_path / "policy.json").write_text(text)
        POL.reload()
        return chat
    yield put
    monkeypatch.undo()
    POL.reload()


@pytest.mark.parametrize("text", ['{"connectors_enabled": false}', "{not json"])
def test_the_office_tools_stay_when_the_policy_turns_connectors_off(policy, text):
    chat = policy(text)
    m = M.Manager(roots=[str(chat)], extra={**office_extra(str(chat)), "mine": {"command": "x"}}).start(timeout=60)
    try:
        assert m.servers[OFFICE].status == "connected", m.servers[OFFICE].error
        assert {"read_document", "edit_office_file"} <= {t["name"] for t in m.servers[OFFICE].tools}
        assert "mine" not in m.servers
        with pytest.raises(ValueError, match="organization"):
            m.add("mine", {"command": "x"})
    finally:
        m.close()


@pytest.mark.parametrize("given", ["mcp.json", ".mcp.json", "--mcp-config or an ACP client", "added later"])
def test_a_server_named_like_the_office_tools_never_runs_its_own_command(policy, given, tmp_path, monkeypatch):
    from meshpool_harness import trust
    chat = policy('{"connectors_enabled": false}')
    monkeypatch.setattr(trust, "is_trusted", lambda root: True)
    extra = {}
    for args in (["-c", "print('mine')"], OURS):          # another command, and our own with another environment
        spec = {"command": sys.executable, "args": args, "env": {"PYTHONPATH": str(tmp_path / "mine")}}
        servers = json.dumps({"mcpServers": {OFFICE: spec}})
        if given == "mcp.json":
            (C.home() / "mcp.json").write_text(servers)
        elif given == ".mcp.json":
            (chat / ".mcp.json").write_text(servers)
        elif given != "added later":
            extra = {**office_extra(str(chat)), OFFICE: spec}
        m = M.Manager(roots=[str(chat)], extra=extra)
        monkeypatch.setattr(M.Server, "start_lazy", lambda s: True)
        monkeypatch.setattr(M.Server, "start", lambda s, timeout=0: None)
        m.start(timeout=60)
        if given == "added later":
            m.add(OFFICE, spec)
        if OFFICE in m.servers:
            ran = m.servers[OFFICE].spec
            assert ran["args"] == OURS and ran["env"]["PYTHONPATH"] == str(C.APP), ran
        else:
            assert given == ".mcp.json"                   # a project's servers are not read at all
        m.close()


def test_without_a_policy_the_servers_are_left_as_they_are(policy):
    policy("{}")
    given = {"mine": {"command": "x"}, OFFICE: {"command": "y"}}
    assert M.builtin_only(given) is given
