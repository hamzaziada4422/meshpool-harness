"""Faults the standing hunt found, round 7, in `meshpool -p`: each test runs the command as a script does, with a scripted model."""
from __future__ import annotations

import io
import json
import sys

import pytest
from test_ws23_cli_session import home, proj, script  # noqa: F401

from meshpool_harness import cli
from meshpool_harness.agent import core


@pytest.fixture(autouse=True)
def quiet(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "own-mcp.json"))
    monkeypatch.setenv("MH_MCP_START_S", "8")
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    for k in ("MH_MCP_CONFIG", "MH_STRICT_MCP"):
        monkeypatch.setenv(k, "x")
        monkeypatch.delenv(k)
    from meshpool_harness.ui import agent_api as A
    monkeypatch.setattr(A, "_RUN_MCP_SPEC", [])


# ---------- the servers of --mcp-config ----------
@pytest.mark.parametrize("text, why", [
    (None, "no file at"), ('{"mcpServers": {"a": {"command": "x"},}}', "could not read it"), ('{"x": 1}', "mcpServers"), ("[]", "mcpServers"),
    ('{"ledger": {"command": "x"}}', "mcpServers"), ('{"mcpServers": ["a"]}', "mcpServers"), ('{"mcpServers": {"a": "npx a"}}', "a in it")])
@pytest.mark.parametrize("how", ["file", "text"])
def test_a_config_that_cant_be_read_ends_the_run_before_the_model_is_asked(monkeypatch, proj, capfd, tmp_path, text, why, how):  # noqa: F811
    monkeypatch.setattr(core.Agent, "_chat", lambda *a, **k: pytest.fail("asked the model"))
    f = tmp_path / "my servers.json"
    if text is not None:
        f.write_text(text)
    if how == "text" and not (text or "").startswith("{"):
        pytest.skip("only an object is JSON text")
    rc = cli.main(["--dir", str(proj), "-p", "what does the ledger say", "--json", "--mcp-config", text if how == "text" else str(f)])
    cap = capfd.readouterr()
    assert rc == 2 and "--mcp-config: " in cap.err and why in cap.err and not cap.out


def test_right_configs_are_taken(monkeypatch, tmp_path):
    from meshpool_harness.agent.tui import _mcp_for_run
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "my servers.json").write_text('\ufeff{"servers": {"a": {"url": "https://x.invalid"}}, "inputs": []}', encoding="utf-8")
    assert _mcp_for_run("~/my servers.json") == {"a": {"url": "https://x.invalid"}}
    assert _mcp_for_run(' {"mcpServers": {}}') == {}
    assert _mcp_for_run('{"mcpServers": {"a": {"command": "b"}}, "servers": {"a": {"command": "c"}, "d": {"command": "e"}}}') == {
        "a": {"command": "b"}, "d": {"command": "e"}}


@pytest.mark.parametrize("strict", [[], ["--strict-mcp-config"]])
def test_a_server_that_does_not_start_is_named_and_the_run_goes_on(monkeypatch, proj, capfd, tmp_path, strict):  # noqa: F811
    script(monkeypatch, "No ledger tool here.")
    (tmp_path / "own-mcp.json").write_text('{"mcpServers": {"saved": {"command": "no-such-program-b"}}}')
    spec = '{"mcpServers": {"ledger": {"command": "no-such-program-a"}, "off": {"command": "x", "disabled": true}}}'
    rc = cli.main(["--dir", str(proj), "-p", "what does the ledger say", "--json", "--mcp-config", spec, *strict])
    cap = capfd.readouterr()
    got = json.loads(cap.out)
    assert rc == 0 and got["ok"] and got["result"] == "No ledger tool here."
    assert [x["name"] for x in got["mcp_missing"]] == (["ledger"] if strict else ["saved", "ledger"])
    assert "in this run: ledger: " in cap.err and ("saved: " in cap.err) == (not strict)


def test_servers_that_start_or_were_not_asked_for_are_not_named(monkeypatch, proj, capfd):  # noqa: F811
    script(monkeypatch, "Fine.")
    assert cli.main(["--dir", str(proj), "-p", "hello", "--json", "--mcp-config", '{"mcpServers": {}}']) == 0
    cap = capfd.readouterr()
    assert "mcp_missing" not in json.loads(cap.out) and "MCP" not in cap.err


def test_no_mcp_with_a_config_says_that_its_servers_are_not_there(monkeypatch, proj, capfd):  # noqa: F811
    script(monkeypatch, "Fine.")
    assert cli.main(["--dir", str(proj), "-p", "hello", "--no-mcp", "--mcp-config", '{"mcpServers": {"ledger": {"command": "x"}}}']) == 0
    assert "ledger: it was not started" in capfd.readouterr().err


def test_the_terminal_shows_a_failed_server_first(monkeypatch):
    from types import SimpleNamespace as N

    from meshpool_harness.agent import tui as T
    mcp = N(status=lambda: [{"name": "ledger", "status": "error"}])
    assert T._notices(N(messages=[]), mcp)[0].startswith("MCP server ledger failed to start")
