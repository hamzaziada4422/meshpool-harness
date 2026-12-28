"""A spent monthly per-model allowance is quota, not a rate limit: waiting cannot help. No network."""
from __future__ import annotations

import http.server
import json
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import core  # noqa: E402
from meshpool_harness.agent.core import Agent  # noqa: E402
from meshpool_harness.core.client import classify_error  # noqa: E402

SENTENCE = "You have used this month's allowance for Balanced."


class _Srv:
    """Tiny local HTTP endpoint that counts POSTs and answers each with `handler`."""

    def __init__(self, handler):
        self.hits: list[str] = []
        hits = self.hits

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path.endswith("/chat/completions"):
                    hits.append(self.path)
                handler(self)

            do_GET = do_POST

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown()


def _reply(status: int, payload, ctype: str = "application/json", headers: dict | None = None):
    def h(req):
        raw = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
        req.send_response(status)
        req.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            req.send_header(k, v)
        req.send_header("Content-Length", str(len(raw)))
        req.end_headers()
        req.wfile.write(raw)

    return h


@pytest.fixture
def srv():
    made: list[_Srv] = []

    def mk(handler):
        s = _Srv(handler)
        made.append(s)
        return s

    yield mk
    for s in made:
        s.close()


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-test-example-0000")
    monkeypatch.setenv("MH_MODEL", "meshpool-balanced")
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", "128000")
    monkeypatch.setenv("MH_RECOVER_MIN", "0")
    monkeypatch.setenv("MH_RATE_LIMIT_WAIT_S", "10")
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    core._REFUSED.clear()
    return tmp_path


@pytest.mark.parametrize("msg", [
    f"HTTP 429: {SENTENCE}",
    f"meshpool HTTP 429: {SENTENCE}",
    f'HTTP 429: {{"error": {{"message": "{SENTENCE}"}}}}',
    f'HTTP 429: {{"detail": "{SENTENCE}"}}',
    "HTTP 429: You have used this month\u2019s allowance for Deep.",
    r"HTTP 429: {'error': {'message': 'You have used this month\'s allowance for Balanced.'}}",
    'HTTP 429: {"error": {"code": "monthly_allowance_exceeded", "message": "Limit reached"}}',
    'HTTP 429: {"error": {"code": "monthly_allowance_exceeded"}}',
    'HTTP 429: {"error": {"type": "insufficient_quota", "message": "Limit reached"}}',
    'HTTP 429: {"error": {"code": "monthly_allowance_exceeded", "type": "insufficient_quota"}}',
])
def test_monthly_allowance_shapes_classify_as_quota(msg):
    assert classify_error(msg) == "quota"


@pytest.mark.parametrize("msg", [
    "HTTP 429: rate limit reached, please slow down",
    "HTTP 429: tokens per minute allowance exceeded, retry in 20s",
    "HTTP 429: too many requests for per-minute window [retry-after: 30]",
    'HTTP 429: {"error": {"message": "Rate limit reached for requests per minute"}} [retry-after: 15]',
])
def test_per_minute_limits_stay_rate_limit(msg):
    assert classify_error(msg) == "rate_limit"


@pytest.mark.parametrize("msg", [
    "HTTP 400: thinking budget exceeded for this request",
    "HTTP 400: token budget exceeded",
    "HTTP 400: max_tokens must be greater than thinking.budget_tokens",
])
def test_request_budget_errors_stay_bad_request(msg):
    assert classify_error(msg) == "bad_request"


@pytest.mark.parametrize("payload,ctype", [
    ({"error": {"message": SENTENCE}}, "application/json"),
    (SENTENCE, "text/plain"),
    ({"error": {"code": "monthly_allowance_exceeded", "message": "Limit reached"}}, "application/json"),
    ({"error": {"type": "insufficient_quota", "message": "Limit reached"}}, "application/json"),
])
def test_chat_stops_at_once_for_spent_monthly_allowance(env, srv, monkeypatch, payload, ctype):
    s = srv(_reply(429, payload, ctype))
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
    monkeypatch.setenv("MH_STREAM", "0")
    waits: list[float] = []
    ev: list[dict] = []
    a = Agent(str(env), mode="auto", emit=ev.append)
    a._sleep = waits.append
    a.send("hi")
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert errs[0].get("quota") is True, errs[0]
    assert "busy" not in errs[0]["text"].lower() and "rate limit" not in errs[0]["text"].lower(), errs[0]
    assert waits == [], waits                  # waiting cannot restore a monthly allowance
    assert len(s.hits) == 1, s.hits            # no retries


def test_chat_still_waits_for_per_minute_rate_limit(env, srv, monkeypatch):
    s = srv(_reply(429, {"error": {"message": "tokens per minute allowance exceeded, retry in 20s"}},
                   headers={"Retry-After": "4"}))
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
    monkeypatch.setenv("MH_STREAM", "0")
    waits: list[float] = []
    ev: list[dict] = []
    a = Agent(str(env), mode="auto", emit=ev.append)
    a._sleep = waits.append
    a.send("hi")
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert not errs[0].get("quota"), errs[0]
    assert waits, "expected rate-limit waits before giving up"
    assert len(s.hits) > 1, s.hits
