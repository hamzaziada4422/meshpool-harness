"""The MCP servers that download their code at run time are pinned, and a failed download is a plain "not available
offline" state, never a loop of restarts (audit 0.0.21, P4).

Older meshpool versions wrote memory and sequential-thinking (`npx -y pkg`), filesystem (npx) and fetch (`uvx pkg`)
into mcp.json, switched on: each start fetched whatever was newest, and offline or behind a strict proxy every new
chat started them again and waited for them."""
import json
import os
import time
from pathlib import Path

import pytest

from meshpool_harness import config as C
from meshpool_harness import mcp_library as L
from meshpool_harness.agent import mcp as M

posix = pytest.mark.skipif(os.name == "nt", reason="a fake npx written as a shell script")

NPM_OFFLINE = """npm error code ENOTFOUND
npm error syscall getaddrinfo
npm error errno ENOTFOUND
npm error network request to https://registry.npmjs.org/@modelcontextprotocol%2fserver-memory failed, reason: getaddrinfo ENOTFOUND registry.npmjs.org
npm error network This is a problem related to network connectivity.
"""
UV_OFFLINE = """error: Failed to fetch: `https://pypi.org/simple/mcp-server-fetch/`
  Caused by: Request failed after 3 retries
  Caused by: error sending request for url (https://pypi.org/simple/mcp-server-fetch/)
"""


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("HOME", str(tmp_path / "user"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "user"))        # Windows reads the home folder from here
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("npm_config_cache", raising=False)
    (tmp_path / "data").mkdir()
    (tmp_path / "user").mkdir()
    monkeypatch.setattr(M, "login_shell_env", lambda: {})
    return tmp_path


def _write_mcp(home, servers):
    p = home / "data" / "mcp.json"
    p.write_text(json.dumps({"mcpServers": servers}), encoding="utf-8")
    return p


# ---------- pinned: nothing floats ----------------------------------------------------------------------------------

def test_the_old_default_servers_are_pinned_to_one_version(home):
    p = _write_mcp(home, {
        "memory": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"]},
        "sequential-thinking": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-sequential-thinking"]},
        "filesystem": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-filesystem@latest", "/Users/a"]},
        "fetch": {"command": "uvx", "args": ["mcp-server-fetch"]},
        "mine": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@0.5.0"]},
    })
    C._upgrade_mcp(p)
    s = json.loads(p.read_text())["mcpServers"]
    assert s["memory"]["args"] == ["-y", "@modelcontextprotocol/server-memory@2.2.2"]
    assert s["sequential-thinking"]["args"] == ["-y", "@modelcontextprotocol/server-sequential-thinking@2.2.0"]
    assert s["filesystem"]["args"] == ["-y", "@modelcontextprotocol/server-filesystem@2.3.0", "/Users/a"]
    assert s["fetch"]["args"] == ["--exclude-newer", L.EXCLUDE_NEWER, "mcp-server-fetch==2026.11.11"]
    assert s["mine"]["args"] == ["-y", "@modelcontextprotocol/server-memory@0.5.0"]       # not one of the defaults
    assert s["memory"]["env"]["npm_config_prefer_offline"] == "true"
    assert s["memory"]["env"]["MEMORY_FILE_PATH"] == str(home / "data" / "mcp-memory" / "memory.json")
    before = p.read_text()
    C._upgrade_mcp(p)
    assert p.read_text() == before                                                          # once is enough


def test_a_version_the_user_chose_stays(home):
    spec = {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@2025.9.25"]}
    assert L.pin("memory", spec) is False and spec["args"][-1].endswith("@2025.9.25")


def test_pinning_memory_keeps_what_it_remembered(home):
    old = (home / "user" / ".npm" / "_npx" / "abc123" / "node_modules" / "@modelcontextprotocol" / "server-memory" /
           "dist" / "memory.json")
    old.parent.mkdir(parents=True)
    old.write_text('{"type":"entity","name":"Ana","entityType":"person","observations":[]}\n')
    spec = {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory"]}
    assert L.pin("memory", spec)
    assert Path(spec["env"]["MEMORY_FILE_PATH"]).read_text() == old.read_text()


def test_pinning_memory_finds_the_windows_npm_cache_too(home, monkeypatch):
    local = home / "AppData" / "Local"
    old = (local / "npm-cache" / "_npx" / "abc123" / "node_modules" / "@modelcontextprotocol" / "server-memory" /
           "dist" / "memory.json")
    old.parent.mkdir(parents=True)
    old.write_text('{"type":"entity","name":"Bo","entityType":"person","observations":[]}\n')
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    spec = {"command": "npx.cmd", "args": ["-y", "@modelcontextprotocol/server-memory"]}
    assert L.pin("memory", spec)
    assert Path(spec["env"]["MEMORY_FILE_PATH"]).read_text() == old.read_text()


def test_the_library_fetch_server_is_pinned():
    e = L.get("web-fetch")
    assert e["command"] == "uvx" and "mcp-server-fetch==2026.11.11" in e["args"] and "--exclude-newer" in e["args"]


# ---------- a failed download says so, once ----------------------------------------------------------------------

def test_runner_download_errors_are_recognised_and_others_are_not():
    assert M.download_failed({"command": "npx"}, NPM_OFFLINE)
    assert M.download_failed({"command": "uvx"}, UV_OFFLINE)
    assert M.download_failed({"command": "npx.cmd"}, "npm error code ECONNREFUSED\n")
    assert M.download_failed({"command": "npx"}, "npm error code E407 proxy authentication required\n")
    # a server that started and cannot reach its own database is not offline
    assert not M.download_failed({"command": "npx"}, "Error: connect ECONNREFUSED 127.0.0.1:5432\n")
    assert not M.download_failed({"command": "python"}, NPM_OFFLINE)                        # not a package runner
    assert not M.download_failed({"command": "npx"}, "npm error code E404\nnpm error 404 Not Found - GET x\n")
    assert len(M.OFFLINE) < 280 and "Meshpool" not in M.OFFLINE and "—" not in M.OFFLINE


def _fake_npx(home, monkeypatch, body: str):
    bin_ = home / "bin"
    bin_.mkdir(exist_ok=True)
    npx = bin_ / "npx"
    npx.write_text("#!/bin/sh\necho start >> " + str(home / "starts.txt") + "\n" + body)
    npx.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_) + os.pathsep + os.environ.get("PATH", ""))
    return home / "starts.txt"


def _starts(f: Path) -> int:
    return len(f.read_text().splitlines()) if f.exists() else 0


@posix
def test_offline_a_server_is_marked_unavailable_and_not_started_again(home, monkeypatch):
    starts = _fake_npx(home, monkeypatch, "cat >&2 <<'EOF'\n" + NPM_OFFLINE + "EOF\nexit 1\n")
    p = _write_mcp(home, {"memory": {"command": "npx", "args": ["-y", "@modelcontextprotocol/server-memory@2.2.2"]}})
    m = M.Manager(roots=[str(home)], path=p).start(timeout=20, lazy=False)
    try:
        row = next(r for r in m.status() if r["name"] == "memory")
        assert row["status"] == "error" and row["offline"] is True
        assert row["error"].startswith("This server is not available offline.")
        assert "npm error" not in row["error"] and "Traceback" not in row["error"]
    finally:
        m.close()
    assert _starts(starts) == 1
    for _ in range(3):                                  # the next chats: no restart loop, the same plain state
        m2 = M.Manager(roots=[str(home)], path=p).start(timeout=20, lazy=False)
        try:
            row = next(r for r in m2.status() if r["name"] == "memory")
            assert row["offline"] is True and row["error"].startswith("This server is not available offline.")
        finally:
            m2.close()
    assert _starts(starts) == 1


@posix
def test_a_runner_that_keeps_retrying_offline_is_not_waited_for(home, monkeypatch):
    """npm retries a refused download for minutes. Once its own log says the download failed, the chat stops waiting
    and the server is marked unavailable offline (before: "still starting", and every new chat started it again)."""
    monkeypatch.setenv("MH_MCP_INIT_S", "2")
    starts = _fake_npx(home, monkeypatch, "echo 'npm http fetch GET https://registry.npmjs.org/x attempt 1 failed with "
                                          "ETIMEDOUT' >&2\nnpm_warn() { :; }\necho 'npm warn network ETIMEDOUT' >&2\n"
                                          "sleep 30\n")
    p = _write_mcp(home, {"sequential-thinking": {"command": "npx",
                                                  "args": ["-y", "@modelcontextprotocol/server-sequential-thinking@2.2.0"]}})
    t0 = time.time()
    m = M.Manager(roots=[str(home)], path=p).start(timeout=20, lazy=False)
    try:
        assert time.time() - t0 < 15
        row = next(r for r in m.status() if r["name"] == "sequential-thinking")
        assert row["offline"] is True and row["status"] == "error"
    finally:
        m.close()
    m2 = M.Manager(roots=[str(home)], path=p).start(timeout=20, lazy=False)
    m2.close()
    assert _starts(starts) == 1
