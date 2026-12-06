"""A built-in stdio server keeps its request and reply pipes to itself (mcp_stdio._protocol_streams).

0.0.20 release build, Windows: the office server's data job ran git, which inherited the pipe the server was blocked
reading; git status never returned, the job never finished and edit_office_file got no reply in 330 s. The same
inheritance on Linux and Mac lets a child read requests meant for the server. Here a real server process runs a tool
that starts a child reading stdin, and a tool that prints to stdout."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]

SERVER = textwrap.dedent("""
    import subprocess, sys
    from meshpool_harness.agent.mcp_stdio import Tool, serve

    def child_stdin():
        r = subprocess.run([sys.executable, "-c", "import sys; print(repr(sys.stdin.read()))"],
                           capture_output=True, text=True, timeout=8)
        return "child read " + r.stdout.strip()

    def noisy():
        print("stray print from a tool")
        subprocess.run([sys.executable, "-c", "print('stray print from a child')"], timeout=8)
        return "noisy done"

    serve("pipes-test", {"child_stdin": Tool(child_stdin, "x"), "noisy": Tool(noisy, "x")})
""")


def _server(tmp_path):
    src = tmp_path / "srv.py"
    src.write_text(SERVER, encoding="utf-8")
    log = open(tmp_path / "srv.log", "w+", encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(src)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=log,
                         text=True, encoding="utf-8", env={**__import__("os").environ, "PYTHONPATH": str(APP)})
    return p, log


def _call(p, rid, name):
    p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": rid, "method": "tools/call",
                              "params": {"name": name, "arguments": {}}}) + "\n")
    p.stdin.flush()


def _reply(p, rid, timeout=20):
    import threading
    got = []

    def read():
        for line in p.stdout:
            got.append(line)
            try:
                if json.loads(line).get("id") == rid:
                    return
            except ValueError:
                pass
    t = threading.Thread(target=read, daemon=True)
    t.start()
    t.join(timeout)
    return got


def test_a_child_of_a_tool_never_reads_the_request_pipe(tmp_path):
    p, log = _server(tmp_path)
    try:
        _call(p, 1, "child_stdin")
        time.sleep(1.0)                    # the child is started and reading before the next request is sent
        _call(p, 2, "child_stdin")
        lines = _reply(p, 1) + _reply(p, 2)
        replies = {json.loads(ln)["id"]: json.loads(ln) for ln in lines}
        assert set(replies) >= {1, 2}, lines
        for rid in (1, 2):
            assert replies[rid]["result"]["content"][0]["text"] == "child read ''", replies[rid]
    finally:
        p.kill()
        log.close()


def test_prints_from_a_tool_and_its_children_go_to_the_log_not_the_replies(tmp_path):
    p, log = _server(tmp_path)
    try:
        _call(p, 7, "noisy")
        lines = _reply(p, 7)
        assert lines and all(json.loads(ln) for ln in lines), lines         # every line on stdout is a reply
        assert json.loads(lines[-1])["result"]["content"][0]["text"] == "noisy done"
    finally:
        p.kill()
        log.flush()
        log.seek(0)
        text = log.read()
        log.close()
    assert "stray print from a tool" in text, text
    if os.name != "nt":
        # A child started with no redirection inherits the log as its stdout. On Windows, Python gives such a child
        # no inherited handles at all (it falls back to the server's hidden console), so its print goes nowhere:
        # harmless (it reached neither the replies, asserted above, nor the request pipe).
        assert "stray print from a child" in text, text


def test_a_test_harness_with_its_own_stdin_object_is_left_alone(monkeypatch):
    import io
    from meshpool_harness.agent import mcp_stdio
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert mcp_stdio._protocol_streams() is None
