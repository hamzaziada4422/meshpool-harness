"""Audit 0.0.23, N1: the pinned memory and sequential-thinking servers failed on every start with npm ETARGET.

They run with npm_config_prefer_offline=true, so npm trusted a package list cached in ~/.npm before the pinned
versions were published and never asked the registry. A start that fails that way is tried once more asking the
registry (prefer online), and a server that still does not start is named in the chat and in Settings, not only in
runs/mcp-logs. Offline stays as before (tests/test_mcp_pinned_offline.py)."""
import json
import os
import sys
import textwrap
from pathlib import Path

import pytest

from meshpool_harness.agent import mcp as M

APP = Path(__file__).resolve().parents[1]
posix = pytest.mark.skipif(os.name == "nt", reason="a fake npx written as a shell script")

ETARGET = """npm error code ETARGET
npm error notarget No matching version found for @modelcontextprotocol/server-memory@2.2.2.
npm error notarget In most cases you or one of your dependencies are requesting
npm error notarget a package version that doesn't exist.
npm error A complete log of this run can be found in: /Users/a/.npm/_logs/2026-11-30T07_31_02_000Z-debug-0.log
"""

SERVER = textwrap.dedent("""
    from meshpool_harness.agent.mcp_stdio import Tool, serve
    serve("fake-memory", {"read_graph": Tool(lambda: "empty graph", "Read the graph.")})
""")


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    (tmp_path / "data").mkdir()
    (tmp_path / "user").mkdir()
    monkeypatch.setattr(M, "login_shell_env", lambda: {})
    return tmp_path


def _fake_npx(home, monkeypatch, online_works: bool = True):
    """An npx whose cached package list is stale: without npm_config_prefer_online it fails with ETARGET; with it,
    the server starts (or, online_works=False, it fails the same way: the version really is not there)."""
    (home / "srv.py").write_text(SERVER, encoding="utf-8")
    bin_ = home / "bin"
    bin_.mkdir(exist_ok=True)
    npx = bin_ / "npx"
    ok = f'PYTHONPATH="{APP}" exec "{sys.executable}" "{home / "srv.py"}"' if online_works else "false"
    npx.write_text("#!/bin/sh\n"
                   f'echo "offline=$npm_config_prefer_offline online=$npm_config_prefer_online" >> "{home / "starts.txt"}"\n'
                   'if [ "$npm_config_prefer_online" = "true" ]; then ' + ok + "; fi\n"
                   "cat >&2 <<'EOF'\n" + ETARGET + "EOF\nexit 1\n")
    npx.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_) + os.pathsep + os.environ.get("PATH", ""))
    return home / "starts.txt"


def _write_mcp(home, servers):
    p = home / "data" / "mcp.json"
    p.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return p


MEMORY = {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@2.2.2"],
          "env": {"npm_config_prefer_offline": "true"}}


def test_etarget_and_e404_are_a_stale_cache_and_offline_is_not():
    assert M.stale_npm_cache({"command": "npx"}, ETARGET)
    assert M.stale_npm_cache({"command": "npx.cmd"}, "npm ERR! code E404\nnpm ERR! 404 Not Found - GET https://x\n")
    assert not M.stale_npm_cache({"command": "uvx"}, ETARGET)                    # only npm has this cache
    assert not M.stale_npm_cache({"command": "npx"}, "npm error code ENOTFOUND\nnpm error network x\n")
    assert not M.stale_npm_cache({"command": "npx"}, "Error: ETARGETED is not a word\n")


@posix
@pytest.mark.parametrize("lazy_pool", [False, True])
def test_a_stale_npm_cache_is_tried_once_more_online_and_the_server_starts(home, monkeypatch, lazy_pool):
    if not lazy_pool:
        monkeypatch.setenv("MH_MCP_POOL", "0")              # the private (not shared) start path too
    starts = _fake_npx(home, monkeypatch)
    p = _write_mcp(home, {"memory": MEMORY})
    m = M.Manager(roots=[str(home)], path=p).start(timeout=30, lazy=False)
    try:
        row = next(r for r in m.status() if r["name"] == "memory")
        assert row["status"] == "connected", row
        assert row["tools"] == ["read_graph"]
    finally:
        m.close()
        M.stop_all()
    lines = starts.read_text().splitlines()
    assert lines == ["offline=true online=", "offline= online=true"]               # once offline, once online


@posix
def test_a_version_that_really_is_missing_is_tried_once_and_named_in_the_chat(home, monkeypatch):
    starts = _fake_npx(home, monkeypatch, online_works=False)
    p = _write_mcp(home, {"memory": MEMORY})
    m = M.Manager(roots=[str(home)], path=p).start(timeout=30, lazy=False)
    try:
        rows = m.status()
    finally:
        m.close()
        M.stop_all()
    assert len(starts.read_text().splitlines()) == 2                                 # no loop
    row = next(r for r in rows if r["name"] == "memory")
    assert row["status"] == "error" and not row["offline"]
    lines = M.failure_lines(rows)
    assert len(lines) == 1 and lines[0].startswith("memory server could not start: ")
    assert "No matching version found" in lines[0] and "runs/mcp-logs" not in lines[0]
    assert "—" not in lines[0] and "Meshpool" not in lines[0]
    # the next chat skips it for a while, and still says why
    m2 = M.Manager(roots=[str(home)], path=p).start(timeout=30, lazy=False)
    try:
        row2 = next(r for r in m2.status() if r["name"] == "memory")
    finally:
        m2.close()
    assert "No matching version found" in M.failure_lines([row2])[0]
    assert "skipped" not in M.failure_lines([row2])[0]


def test_failure_lines_skip_servers_that_are_off_or_still_starting():
    rows = [{"name": "a", "status": "connected"}, {"name": "b", "status": "starting", "error": "still starting"},
            {"name": "computer", "status": "off", "error": "not ready"}, {"name": "c", "status": "disabled"},
            {"name": "d", "status": "error", "error": M.OFFLINE + " (log: d.log in runs/mcp-logs)"}]
    lines = M.failure_lines(rows)
    assert len(lines) == 1 and lines[0].startswith("d server could not start: it downloads its code")
    many = [{"name": f"s{i}", "status": "error", "error": "boom"} for i in range(5)]
    assert len(M.failure_lines(many)) == 4 and M.failure_lines(many)[-1].startswith("2 more servers")


def test_settings_lists_why_a_server_did_not_start(home):
    from meshpool_harness.ui import agent_api as A
    _write_mcp(home, {"memory": MEMORY, "fine": {"command": "x"}})
    cfg = M.active_config()
    M.record_health({"memory": (cfg["memory"], False, "the server process exited: npm error notarget No matching "
                                                     "version found for x@2.2.2. (log: memory.log in runs/mcp-logs)"),
                     "fine": (cfg["fine"], True, "")})
    rows = {r["name"]: r for r in A.mcp_info()["servers"]}
    assert rows["memory"]["problem"] == "No matching version found for x@2.2.2"
    assert rows["fine"]["problem"] == ""
