"""0.0.52: a tool server whose client has sent its last request still writes the reply it is working on, and a long job
does not hold up its end."""
import json
import subprocess
import sys
import time
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
CODE = """
import sys, time
from meshpool_harness.agent.mcp_stdio import Tool, serve
def slow(seconds):
    time.sleep(seconds)
    return "done"
serve("t", {"slow": Tool(slow, "x", {"seconds": {"type": "number"}})})
print("ended", file=sys.stderr)
"""


def _ask(seconds):
    req = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "slow", "arguments": {"seconds": seconds}}}
    t = time.monotonic()
    r = subprocess.run([sys.executable, "-c", CODE], input=json.dumps(req) + "\n", capture_output=True, text=True,
                       cwd=APP, timeout=60)
    return r, time.monotonic() - t


def test_the_last_reply_is_written_before_the_server_ends():
    r, _ = _ask(0.2)
    assert '"done"' in r.stdout and r.returncode == 0, r.stderr


def test_a_long_job_does_not_hold_up_the_end():
    r, took = _ask(45)
    assert "ended" in r.stderr and not r.stdout and took < 20      # it was running: no reply, and no wait for one
