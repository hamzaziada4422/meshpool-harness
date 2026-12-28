"""Hard time limit for side model calls (_wait, _post_slotted, _aux_complete, and the slide-reading gate)."""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pytest  # noqa: E402

from meshpool_harness import providers as PV  # noqa: E402
from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent, Interrupted  # noqa: E402
from meshpool_harness.core import gateway as GW  # noqa: E402
from meshpool_harness.core import usage  # noqa: E402
from tests.test_one_value import make  # noqa: E402

KEY = "sk-test-limit-12345678"
MODEL = "deepseek-v4.1-flash"
TURN = {"in": 0, "cached": 0, "out": 0, "calls": 0}


class _Srv:
    """Local OpenAI-compatible server with configurable per-request delay and status."""

    def __init__(self, delay: float = 0.0, reply=None):
        self.delay = delay
        self.reply = reply or (lambda n, body: (200, {"choices": [{"index": 0, "finish_reason": "stop",
                                                                    "message": {"role": "assistant", "content": "ok"}}],
                                                      "usage": {"prompt_tokens": 50, "completion_tokens": 5}}))
        self.lock = threading.Lock()
        self.chats = 0
        self.closed = threading.Event()
        srv = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
                if not self.path.endswith("/chat/completions"):
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                with srv.lock:
                    srv.chats += 1
                    n = srv.chats
                    delay = srv.delay
                if delay > 0:
                    srv.closed.wait(delay)
                code, payload = srv.reply(n, body)
                data = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8")
                try:
                    self.send_response(code)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except OSError:
                    pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/v1"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def close(self):
        self.closed.set()
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.delenv("MH_API_WIRE", raising=False)
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_RECOVER_MIN", "0")
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "_slots"))
    monkeypatch.delenv("MH_BUDGET_USD", raising=False)
    GW._CFG["t"] = 0
    yield tmp_path
    GW._CFG["t"] = 0


@pytest.fixture
def serve(env, monkeypatch):
    made = []

    def start(**kw):
        s = _Srv(**kw)
        made.append(s)
        monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
        return s

    yield start
    for s in made:
        s.close()


def _agent(tmp_path, profile="code"):
    a = Agent(str(tmp_path), mode="auto", profile=profile, sessions_dir=str(tmp_path / "s"))
    a.model = MODEL
    return a


def _health(agent):
    prov, model = PV.split(agent.current_model())
    base, key = PV.endpoint(prov)
    return GW.health(base, key, model)


def _later(sec, fn):
    t = threading.Timer(sec, fn)
    t.daemon = True
    t.start()
    return t


def test_side_call_times_out_frees_slot_books_usage_and_next_call_works(serve, tmp_path):
    srv = serve(delay=3.0)
    a = _agent(tmp_path)
    h = _health(a)
    turn = dict(TURN)
    t0 = time.monotonic()
    with pytest.raises(TimeoutError, match=r"no answer within 0\.5 seconds"):
        a._aux_complete("sys", "user", turn, limit=0.5)
    elapsed = time.monotonic() - t0
    assert elapsed < 1.5
    assert a._stop is False
    assert h.inflight == 0
    assert a.usage["calls"] == 1
    assert a.usage["failed_calls"] == 1
    assert turn["calls"] == 1
    assert not usage._RES.get(a._task.id)

    srv.delay = 0.0
    assert a._aux_complete("sys", "user", turn) == "ok"
    assert h.inflight == 0


def test_side_call_without_limit_waits_for_slow_endpoint(serve, tmp_path):
    serve(delay=3.0)
    a = _agent(tmp_path)
    assert a._aux_complete("sys", "user", dict(TURN)) == "ok"


def test_stop_during_limited_call_raises_interrupted(serve, tmp_path):
    serve(delay=3.0)
    a = _agent(tmp_path)
    _later(0.25, a.stop)
    t0 = time.monotonic()
    with pytest.raises(Interrupted):
        a._aux_complete("sys", "user", dict(TURN), limit=5.0)
    assert time.monotonic() - t0 < 1.5


def test_stop_wins_when_both_stop_and_limit_trigger(tmp_path):
    a = _agent(tmp_path)
    release = threading.Event()
    a._stop = True
    try:
        with pytest.raises(Interrupted):
            a._wait(lambda: release.wait(5.0), limit=0.05)
    finally:
        release.set()


def test_aux_complete_retries_share_remaining_limit(serve, tmp_path):
    def reply(n, body):
        if n == 1:
            time.sleep(0.35)
            return 400, "Unknown parameter: 'temperature'"
        time.sleep(9.0)
        return 200, {"choices": [{"message": {"role": "assistant", "content": "late"}}], "usage": {}}

    srv = serve(delay=0.0, reply=reply)
    a = _agent(tmp_path)
    a.model = "test-retry-limit-model"
    t0 = time.monotonic()
    with pytest.raises(TimeoutError, match=r"no answer within 3 seconds"):
        a._aux_complete("sys", "user", dict(TURN), limit=3)
    elapsed = time.monotonic() - t0
    assert elapsed < 6 and srv.chats == 2           # a limit of 0.7 left a busy machine 0.35 to ask again (red run, 28 Dec 2026)


def test_office_finish_gate_limits_hanging_slide_read(serve, tmp_path, monkeypatch):
    assert core.READ_SECONDS == 30
    monkeypatch.setenv("MH_OFFICE_FINISH_GATE", "1")
    monkeypatch.setenv("MH_OFFICE_GATE_RENDER", "0")
    monkeypatch.setattr(core, "READ_SECONDS", 0.5)
    serve(delay=10.0)

    a = _agent(tmp_path, profile="work")
    a.messages.append({"role": "user", "content": "Make a board deck about the Cork store"})
    g = {"msg0": len(a.messages) - 1, "msg0_obj": a.messages[-1], "t0": time.time() - 5}
    deck = make(
        tmp_path / "Board.pptx",
        ("Close the Cork store in May", ["The store has lost its largest client"]),
        ("Keep the Cork store open", ["The lease runs for another year"]),
    )

    t0 = time.monotonic()
    again, _ = a._office_finish_gate(g, "The deck is ready.")
    elapsed = time.monotonic() - t0

    assert elapsed < 2.5
    assert again is False
    assert a._stop is False
    assert deck.exists()
    report = g["office_gate"].report
    unchecked = report["files"][0]["unchecked"]
    assert any(u.startswith("that the slides agree with each other") for u in unchecked), unchecked
