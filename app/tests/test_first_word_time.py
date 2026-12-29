"""The run's trace says when the answer began, not only how long the call took: a long wait before the first word and a slow
answer look the same in duration_ms, and need a different remedy."""
import json
import time

from meshpool_harness.agent.core import Agent
from meshpool_harness.core import runtrace as RT
from test_agent_stream import Srv, _env, chunk  # noqa: F401


RUNNING = []


def _slow(*steps):
    """A stream that waits before each piece: (seconds, piece), or (what the agent has noted, piece): 0.2 s after that,
    so a slow machine makes the gaps longer, never shorter."""
    def h(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        for wait, piece in steps:
            end = time.time() + 20
            while isinstance(wait, str) and wait not in RUNNING[-1]._began and time.time() < end:
                time.sleep(0.01)
            time.sleep(0.2 if isinstance(wait, str) else wait)
            self.wfile.write(b"data: " + json.dumps(piece).encode() + b"\n\n")
            self.wfile.flush()
        self.wfile.write(b"data: [DONE]\n\n")
    return h


def _models(tmp_path, monkeypatch, *script):
    srv = Srv(*script)
    monkeypatch.setenv("MESHPOOL_BASE_URL", srv.base)
    try:
        a = Agent(str(tmp_path), mode="auto")
        RUNNING[:] = [a]
        a.send("hi")
    finally:
        srv.close()
    return [r for r in RT.rows(a.dir) if r.get("kind") == "model"]


def test_the_trace_says_when_thinking_and_when_the_first_word_came(tmp_path, monkeypatch):
    row = _models(tmp_path, monkeypatch, _slow((0.2, chunk(reasoning_content="let me see")), ("thought", chunk("Hello")), ("text", chunk(" there", finish="stop"))))[0]
    assert 199 <= row["first_ms"] and row["first_ms"] + 199 <= row["text_ms"] <= row["duration_ms"] - 199, row


def test_a_call_that_never_answered_has_no_first_word(tmp_path, monkeypatch):
    def refuse(self):
        self.send_response(400)
        self.end_headers()
        self.wfile.write(b'{"error": {"message": "no"}}')
    bad = _models(tmp_path, monkeypatch, refuse)
    assert bad and all(r["first_ms"] is None and r["text_ms"] is None for r in bad)


def test_a_masked_word_counts_when_it_is_shown(tmp_path, monkeypatch):
    """The start of a name's stand-in is held back until the rest of it came: nothing was on the screen yet."""
    row = _models(tmp_path, monkeypatch, _slow((0, chunk("[email-")), (0.4, chunk("1] ok", finish="stop"))))[0]
    assert row["text_ms"] >= 390, row
