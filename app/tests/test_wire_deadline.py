"""A model call made under wire.deadline(s) ends at s seconds even when the server keeps trickling a reply, so a
reviewer that gave up on a call no longer leaves it running (and paid for) in an abandoned thread."""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from meshpool_harness.core import wire as W

KEY = "sk-test-key-0000"


@pytest.fixture
def trickle(tmp_path, monkeypatch):
    """A server that streams a reply one small piece every 0.1 s, forever, until the client hangs up."""
    from meshpool_harness.core import gateway as GW
    GW.reset()
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    monkeypatch.setenv("MESHPOOL_MCP", str(tmp_path / "none.json"))
    (tmp_path / "mh").mkdir()
    for k in ("OPENAI_API_KEY", "OPENAI_BASE_URL", "ANTHROPIC_API_KEY", "MH_WIRE", "MH_MODEL", "MH_API_KIND",
              "MH_API_VERSION", "MH_PROVIDER", "MH_API_WIRE", "MH_PROFILE"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MH_STREAM", "1")
    ended = threading.Event()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.end_headers()
            piece = {"choices": [{"index": 0, "delta": {"content": "."}}]}
            try:
                while True:
                    self.wfile.write(f"data: {json.dumps(piece)}\n\n".encode())
                    self.wfile.flush()
                    time.sleep(0.1)
            except OSError:
                ended.set()                                 # the client closed the connection

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_address[1]}/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    from meshpool_harness.agent import core as AC
    monkeypatch.setattr(AC, "_probe_once", lambda *a, **k: "ok")
    yield ended
    srv.shutdown()
    srv.server_close()


def test_a_trickling_reply_ends_at_the_deadline_and_is_not_retried(trickle):
    t0 = time.monotonic()
    with pytest.raises(RuntimeError) as ei, W.deadline(1.5):
        W.SimpleLedger("t").chat(model="m", messages=[{"role": "user", "content": "hi"}], max_tokens=5, retries=2)
    took = time.monotonic() - t0
    assert took < 6, took                                   # retries=2 would have run three trickles otherwise
    assert "time limit" in str(ei.value)
    assert trickle.wait(5)                                  # and the server saw the connection close


def test_no_deadline_outside_the_block():
    assert W.time_left() is None
    with W.deadline(10):
        assert 9 < W.time_left() <= 10
        with W.deadline(100):                               # an inner, longer limit never extends the outer one
            assert W.time_left() <= 10
    assert W.time_left() is None


def test_a_spent_deadline_sends_nothing(trickle, monkeypatch):
    from meshpool_harness.core import endpoint as EP
    sent = []
    monkeypatch.setattr(EP, "urlopen", lambda *a, **k: sent.append(1))
    with pytest.raises(RuntimeError), W.deadline(0):
        W.SimpleLedger("t").chat(model="m", messages=[{"role": "user", "content": "hi"}], max_tokens=5, retries=0)
    assert sent == []


def test_reviewers_pass_their_limit_to_the_call(monkeypatch):
    from engines.forge import review as R
    seen = []
    assert R._with_timeout(lambda: seen.append(W.time_left()) or "ok", 30) == "ok"
    assert seen and 29 < seen[0] <= 30


def test_a_parser_error_from_the_cut_stream_still_says_time_limit(trickle, monkeypatch):
    """Under load the stream parser, not the socket read, can be the one that notices the closed connection and
    raise its own error ("the stream ended before the reply was complete"). The call still reports the time limit."""
    def parse(lines, data_idle=None, **_):
        try:
            for _ in lines:                                 # read until the deadline closes the connection
                pass
        except (OSError, ValueError, AttributeError):       # the closed socket, as the real parser turns it into
            pass                                            # its own error below
        raise RuntimeError("the stream ended before the reply was complete")
    monkeypatch.setattr(W, "sse_to_chat", parse)
    with pytest.raises(RuntimeError) as ei, W.deadline(1.0):
        W.SimpleLedger("t").chat(model="m", messages=[{"role": "user", "content": "hi"}], max_tokens=5, retries=0)
    assert "time limit" in str(ei.value)
