"""A spent monthly allowance stops the chat at once, in whatever shape the service says it (local HTTP only)."""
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
from meshpool_harness.core import gateway as GW  # noqa: E402
from meshpool_harness.core.client import LiveClient, OutOfCredit, classify_error  # noqa: E402

SENTENCE = "You have used this month's allowance for Balanced."


class _Srv:
    """Tiny local HTTP server that records POST paths and replies with `handler`."""

    def __init__(self, handler):
        self.hits: list[str] = []
        hits = self.hits

        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if self.path.endswith(("/chat/completions", "/responses")):
                    hits.append(self.path)
                    handler(self)
                else:
                    _reply(404, {"error": "not found"})(self)

            def do_GET(self):
                _reply(404, {"error": "not found"})(self)

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown()


def _raw_reply(status: int, raw: bytes, ctype: str = "application/json", headers: dict | None = None):
    def h(req):
        req.send_response(status)
        req.send_header("Content-Type", ctype)
        for k, v in (headers or {}).items():
            req.send_header(k, v)
        req.send_header("Content-Length", str(len(raw)))
        req.end_headers()
        req.wfile.write(raw)

    return h


def _reply(status: int, payload, ctype: str = "application/json", headers: dict | None = None):
    raw = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8")
    return _raw_reply(status, raw, ctype=ctype, headers=headers)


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
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy",
              "OPENAI_API_KEY", "OPENAI_BASE_URL", "MH_WIRE"):
        monkeypatch.delenv(k, raising=False)
    core._REFUSED.clear()
    GW.reset()
    return tmp_path


def _run_chat(env, base, monkeypatch, *, stream: bool = True, wire: str = ""):
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    monkeypatch.setenv("MH_STREAM", "1" if stream else "0")
    if wire:
        monkeypatch.setenv("MH_WIRE", wire)
    waits: list[float] = []
    ev: list[dict] = []
    a = Agent(str(env), mode="auto", emit=ev.append)
    a._sleep = waits.append
    a.send("hi")
    return ev, waits


def test_responses_wire_drops_429_allowance_body_and_retries(env, srv, monkeypatch):
    """On the Responses API wire, Agent ignores e.body from SimpleLedger and retries a spent allowance as rate_limit."""
    payload = {
        "error": {
            "code": "monthly_allowance_exceeded",
            "type": "insufficient_quota",
            "message": SENTENCE,
        }
    }
    s = srv(_reply(429, payload))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=False, wire="responses")
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert errs[0].get("quota") is True, errs[0]
    assert waits == [], waits
    assert len(s.hits) == 1, s.hits


def test_live_client_list_json_wrapper_retries_instead_of_out_of_credit(env, srv, monkeypatch):
    """LiveClient only inspects e.body when it is a dict, so a JSON array error wrapper sleeps and retries."""
    payload = [{
        "error": {
            "code": "monthly_allowance_exceeded",
            "type": "insufficient_quota",
            "message": SENTENCE,
        }
    }]
    s = srv(_reply(429, payload))
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MH_RATE_LIMIT_WAIT_S", "4")
    waits: list[float] = []
    import time as _time
    monkeypatch.setattr(_time, "sleep", waits.append)
    client = LiveClient()
    with pytest.raises(OutOfCredit):
        client.chat(model="meshpool-balanced", messages=[{"role": "user", "content": "hi"}])
    assert waits == [], waits
    assert len(s.hits) == 1, s.hits


def test_long_arabic_message_pushes_allowance_code_past_400_byte_cut(env, srv, monkeypatch):
    """A single-sentence Arabic message (ASCII-escaped JSON) pushes code/type past Agent._post's 400-byte slice."""
    arabic = (
        "\u0644\u0642\u062f \u0627\u0633\u062a\u0646\u0641\u062f\u062a "
        "\u0627\u0644\u062d\u0635\u0629 \u0627\u0644\u0634\u0647\u0631\u064a\u0629 "
        "\u0644\u0647\u0630\u0627 \u0627\u0644\u0646\u0645\u0648\u0630\u062c "
        "\u0639\u0644\u0649 \u062d\u0633\u0627\u0628\u0643. \u064a\u0631\u062c\u0649 "
        "\u0627\u062e\u062a\u064a\u0627\u0631 \u0646\u0645\u0648\u0630\u062c "
        "\u0622\u062e\u0631 \u0623\u0648 \u0627\u0644\u0627\u0646\u062a\u0638\u0627\u0631 "
        "\u062d\u062a\u0649 \u0628\u062f\u0627\u064a\u0629 \u0627\u0644\u0634\u0647\u0631 "
        "\u0627\u0644\u0642\u0627\u062f\u0645."
    )
    payload = {
        "error": {
            "message": arabic,
            "code": "monthly_allowance_exceeded",
            "type": "insufficient_quota",
        }
    }
    s = srv(_reply(429, payload))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert errs[0].get("quota") is True, errs[0]
    assert waits == [], waits
    assert len(s.hits) == 1, s.hits


def test_sse_error_event_with_allowance_code_drops_code_and_retries(env, srv, monkeypatch):
    """Default streaming path drops non-numeric code/type on an SSE error event and retries as HTTP 502."""
    body = (
        'data: {"error": {"code": "monthly_allowance_exceeded", '
        '"type": "insufficient_quota", "message": "Limit reached"}}\n\n'
    ).encode("utf-8")
    s = srv(_raw_reply(200, body, ctype="text/event-stream"))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert errs[0].get("quota") is True, errs[0]
    assert len(s.hits) == 1, s.hits


def test_json_u0027_escaped_apostrophe_misclassified_as_rate_limit(env, srv, monkeypatch):
    """JSON serializers that escape apostrophe as \\u0027 (common in Go/HTML-safe JSON) fail the regex."""
    raw = b'{"error": {"message": "You have used this month\\u0027s allowance for Balanced."}}'
    s = srv(_raw_reply(429, raw))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert waits == [], waits
    assert classify_error("HTTP 429: " + raw.decode("ascii")) == "quota"


def test_double_encoded_json_curly_apostrophe_misclassified_as_rate_limit(env, srv, monkeypatch):
    """Proxies that wrap an upstream JSON error string double-escape \\u2019 as \\\\u2019."""
    inner = json.dumps({"error": {"message": "You have used this month\u2019s allowance for Balanced."}})
    outer = json.dumps({"error": {"message": inner}})
    s = srv(_raw_reply(429, outer.encode("utf-8")))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert waits == [], waits
    assert classify_error("HTTP 429: " + outer) == "quota"


def test_windows_crlf_wrapped_sentence_misclassified_as_rate_limit(env, srv, monkeypatch):
    """A plain-text 429 wrapped with Windows CRLF inside the sentence fails the literal-space regex."""
    wrapped = "You have used this month's\r\nallowance for Balanced."
    s = srv(_reply(429, wrapped, ctype="text/plain"))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert waits == [], waits
    assert classify_error("HTTP 429: " + wrapped) == "quota"


def test_request_exceeds_wording_on_402_or_bare_body_stolen_by_context(env, srv, monkeypatch):
    """is_context_error runs before quota and matches 'request exceeds' whenever HTTP 429 is absent."""
    payload = {
        "error": {
            "code": "monthly_allowance_exceeded",
            "type": "insufficient_quota",
            "message": "Your request exceeds this month's allowance for Balanced.",
        }
    }
    s = srv(_reply(402, payload))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert len(s.hits) == 1, s.hits
    bare = '{"error": {"code": "monthly_allowance_exceeded", "message": "Request exceeds monthly allowance"}}'
    assert classify_error(bare) == "quota"


@pytest.mark.parametrize("msg", [
    "thinking tokens budget exceeded for this request",
    "tokens budget exceeded",
    "max budget for thinking tokens is 16000",
])
def test_400_thinking_or_token_budget_false_alarm_as_quota(env, srv, monkeypatch, msg):
    """400 errors about thinking or token budgets must stay bad_request, not trigger quota."""
    s = srv(_reply(400, {"error": {"message": msg}}))
    ev, _ = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert not errs[0].get("quota"), errs[0]
    assert classify_error("HTTP 400: " + msg) == "bad_request"


def test_400_echoing_allowance_phrase_false_alarm_as_quota(env, srv, monkeypatch):
    """A 400 validation error echoing user text about 'this month's allowance' must stay bad_request."""
    payload = {
        "error": {
            "message": "Invalid input in messages[1]: could not parse \"this month's allowance for Balanced\""
        }
    }
    s = srv(_reply(400, payload))
    ev, _ = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    assert not errs[0].get("quota"), errs[0]
    assert classify_error("HTTP 400: " + json.dumps(payload)) == "bad_request"


def test_streaming_with_retry_after_still_stops_at_once(env, srv, monkeypatch):
    """Under default MH_STREAM=1, HTTP 429 + Retry-After + allowance sentence still stops with zero waits."""
    s = srv(_reply(429, {"error": {"message": SENTENCE}}, headers={"Retry-After": "45"}))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert waits == [] and len(s.hits) == 1


def test_two_chats_allowance_error_does_not_throttle_other_model(env, srv, monkeypatch):
    """One chat hitting a monthly allowance on model-a must not throttle the shared gate for model-b."""
    def handler(req):
        raw = json.dumps({
            "id": "chatcmpl-1",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": "ok"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2},
        }).encode("utf-8")
        if len(s.hits) == 1:
            _reply(429, {"error": {"message": SENTENCE}})(req)
        else:
            _raw_reply(200, raw)(req)

    s = srv(handler)
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
    monkeypatch.setenv("MH_STREAM", "0")
    h_before = GW.health(s.base, "sk-test-example-0000", "meshpool-balanced")
    limit_before = h_before.gate.limit
    ev1, waits1 = _run_chat(env, s.base, monkeypatch, stream=False)
    assert any(e.get("type") == "error" and e.get("quota") is True for e in ev1)
    assert waits1 == []
    assert h_before.gate.limit == limit_before
    monkeypatch.setenv("MH_MODEL", "meshpool-deep")
    a2 = Agent(str(env), mode="auto", emit=lambda e: None)
    assert a2.send("hello") == "ok"


def test_second_call_after_success_and_repeat_action_both_stop_at_once(env, srv, monkeypatch):
    """A chat that succeeded on turn 1 stops immediately on turn 2 and on a repeat send after that."""
    ok_body = {
        "id": "chatcmpl-2",
        "choices": [{"index": 0, "message": {"role": "assistant", "content": "first ok"}, "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2},
    }

    def handler(req):
        if len(s.hits) == 1:
            _reply(200, ok_body)(req)
        else:
            _reply(429, {"error": {"code": "monthly_allowance_exceeded"}})(req)

    s = srv(handler)
    monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
    monkeypatch.setenv("MH_STREAM", "0")
    waits: list[float] = []
    ev: list[dict] = []
    a = Agent(str(env), mode="auto", emit=ev.append)
    a._sleep = waits.append
    assert a.send("turn one") == "first ok"
    a.send("turn two")
    a.send("turn two again")
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 2 and all(e.get("quota") is True for e in errs), errs
    assert waits == [] and len(s.hits) == 3


def test_none_empty_and_short_arabic_inputs_handled_cleanly(env, srv, monkeypatch):
    """None/empty inputs do not crash, None message with code stops at once, and short Arabic text works."""
    assert classify_error("") == "fatal"
    assert classify_error(None) == "fatal"
    assert classify_error("HTTP 429: You have used this month's allowance for \u0645\u062a\u0648\u0627\u0632\u0646.") == "quota"
    s = srv(_reply(429, {"error": {"code": "monthly_allowance_exceeded", "message": None}}))
    ev, waits = _run_chat(env, s.base, monkeypatch, stream=True)
    errs = [e for e in ev if e.get("type") == "error"]
    assert len(errs) == 1 and errs[0].get("quota") is True, errs
    assert waits == [] and len(s.hits) == 1


def test_live_client_dict_and_plain_wrappers_raise_out_of_credit(env, srv, monkeypatch):
    """LiveClient raises OutOfCredit on the first hit for dict JSON and plain-text 429 allowance replies."""
    import time as _time
    waits: list[float] = []
    monkeypatch.setattr(_time, "sleep", waits.append)
    monkeypatch.setenv("MH_STREAM", "0")
    for payload, ctype in (
        ({"error": {"code": "monthly_allowance_exceeded", "message": "Limit reached"}}, "application/json"),
        (SENTENCE, "text/plain"),
    ):
        s = srv(_reply(429, payload, ctype=ctype))
        monkeypatch.setenv("MESHPOOL_BASE_URL", s.base)
        with pytest.raises(OutOfCredit):
            LiveClient().chat(model="meshpool-balanced", messages=[{"role": "user", "content": "hi"}])
        assert len(s.hits) == 1, s.hits
    assert waits == [], waits


def test_a_quota_for_each_minute_is_a_rate_limit():
    from meshpool_harness.core import errtext as ET
    assert ET.limit_reached("HTTP 429: Per-minute quota exceeded") is False
    assert ET.limit_reached("HTTP 429: quota exceeded") is True


def test_an_allowance_that_could_not_be_checked_is_an_outage():
    from meshpool_harness.core import client as CL
    from meshpool_harness.core import errtext as ET
    said = "HTTP 503: Could not check this month's allowance: billing service unavailable"
    assert CL.classify_error(said) == "transient"
    assert ET.limit_reached(said) is False


def test_a_code_the_person_wrote_is_not_a_used_up_allowance():
    from meshpool_harness.core import client as CL
    said = 'HTTP 400: {"error":{"message":"Invalid input: messages[0] contains monthly_allowance_exceeded."}}'
    assert CL.classify_error(said) == "bad_request"


def test_the_saved_key_is_cut_out_of_the_sentence(monkeypatch):
    from meshpool_harness.core import errtext as ET
    monkeypatch.setenv("MESHPOOL_API_KEY", "mp-plain-words-987654")
    said = ET.limit_words("QUOTA: HTTP 429: You have used this month's allowance for Balanced, mp-plain-words-987654")
    assert "allowance for Balanced" in said and "987654" not in said


def test_an_error_nested_too_deep_is_still_explained():
    from meshpool_harness.core import errtext as ET
    plain, _ = ET.outside('HTTP 402: {"error": ' + "[" * 100_000 + "]" * 100_000 + "}")
    assert "credit" in plain
