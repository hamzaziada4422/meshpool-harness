"""A used-up limit is recognised, and said in plain words, however an engine or a retry wraps the service's answer."""
from __future__ import annotations

import http.server
import json
import stat
import threading
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import goal as G
from meshpool_harness.agent import make_image as MI
from meshpool_harness.core import errtext as ET
from meshpool_harness.core.tools import ToolError
from meshpool_harness.harnesses import acp as ACP
from meshpool_harness.ui import server as S

SEAT_MSG = "Budget has been exceeded! Key=seat. You have used your monthly budget. Ask your workspace admin to raise it."
COMPANY_MSG = ("Budget has been exceeded! Team=workspace. Your company has used its available credit or budget. "
               "Ask your workspace admin to add more.")
MODEL_MONTH_MSG = "You have used this month's allowance for Balanced."


class _StubServer:
    def __init__(self, handler):
        class H(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                handler(self)

            do_GET = do_POST

            def log_message(self, *a):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def stub_http():
    made = []

    def mk(handler):
        s = _StubServer(handler)
        made.append(s)
        return s

    yield mk
    for s in made:
        s.close()


def _reply(code: int, body, ctype: str = "application/json"):
    def h(req):
        if req.command == "GET" and req.path.endswith("/models"):
            b = json.dumps({"detail": "Not Found"}).encode()
            req.send_response(404)
            req.send_header("Content-Type", "application/json")
        else:
            b = body.encode("utf-8") if isinstance(body, str) else json.dumps(body).encode("utf-8")
            req.send_response(code)
            req.send_header("Content-Type", ctype)
        req.send_header("Content-Length", str(len(b)))
        req.end_headers()
        req.wfile.write(b)
    return h


def _fake_agent(tmp_path):
    return SimpleNamespace(
        ws=SimpleNamespace(root=str(tmp_path)),
        _turn_no=1,
        _wait=lambda fn, *a, **k: fn(*a, **k),
        _src=lambda: "chat",
        _status=lambda s: None,
    )


def _job(base_url: str) -> dict:
    return {
        "prompt": "a red kite over hills",
        "src": None,
        "models": ["image-model-1"],
        "base": base_url + "/v1",
        "key": "sk-test-example-key",
        "want": 1,
        "n": 1,
        "size": "",
        "background": "",
        "same": ("a red kite over hills", "", "", ""),
        "name": "",
    }


@pytest.mark.parametrize("text", [
    "HTTP 429: Requests per minute quota exceeded. Try again in 20 s.",
    "HTTP 429: Quota exceeded for tokens per min (TPM). Try again in 20 s.",
    "HTTP 429: Quota exceeded\r\nLimit: 60 requests per minute.",
    "HTTP 429: Rate limit quota exceeded. Try again in 20 s.",
])
def test_rate_limit_quota_pauses_goal_and_fools_outside_as_out_of_credit(text):
    """A per-minute rate limit that uses the words 'quota exceeded' (order reversed, 'per min', or CRLF) is misread as
    an exhausted account: goals pause permanently instead of waiting, and outside() tells the person to add credit."""
    assert G.error_kind(text) == "net", f"goal paused as {G.error_kind(text)!r} on rate limit: {text}"
    plain, _ = ET.outside(text)
    assert "limiting requests" in plain and "out of credit" not in plain, plain


def test_rate_limit_quota_marks_signin_as_no_credit(tmp_path, monkeypatch, stub_http):
    """A 429 rate limit worded 'Requests per minute quota exceeded' makes sign-in flag no_credit."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    srv = stub_http(_reply(429, {"error": {"message": "Requests per minute quota exceeded. Try again in 20 s."}}))
    monkeypatch.setenv("MESHPOOL_BASE_URL", srv.url + "/v1")

    r = S.onboard({"provider": "meshpool", "key": "sk-test-example-key"})
    assert r["ok"] is True and not r.get("no_credit"), r


def test_rate_limit_quota_makes_image_say_out_of_credit(tmp_path, stub_http):
    """A 429 rate limit worded 'Requests per minute quota exceeded' makes picture generation say out of credit instead
    of trying again in a minute."""
    srv = stub_http(_reply(429, {"error": {"message": "Requests per minute quota exceeded. Try again in 20 s."}}))
    agent = _fake_agent(tmp_path)
    with pytest.raises(ToolError) as exc:
        MI.run(agent, _job(srv.url))
    assert "Try again in a minute." in str(exc.value) and agent._pictures["why"][0] == "pic.no_busy", (
        str(exc.value), agent._pictures)


def test_outside_misclassifies_429_or_402_limit_mentioning_api_key_as_rejected_key():
    """When a 429/402 limit error mentions 'API key', outside() hits the auth regex before limit_reached(), blaming the
    saved sign-in or API key instead of showing limit_words and failing to scrub cost figures from Details."""
    raw = ('unexpected status 429 Too Many Requests: '
           + json.dumps({"error": {"message": "Budget has been exceeded! API key=seat. You have used your monthly "
                                              "budget. Ask your workspace admin to raise it. Current cost: 42.5, "
                                              "Max budget: 42.5"}})
           + ', url: https://llm.meshpool.ai/v1/responses')
    plain, detail = ET.outside(raw)
    assert "workspace admin" in plain, plain
    assert "42.5" not in detail, detail


@pytest.mark.parametrize("raw", [
    "Error code: 429 - {'error': {'message': \"You have used this month's allowance for Balanced.\", "
    "'type': 'insufficient_quota', 'code': 'monthly_allowance_exceeded'}}",
    "429 Too Many Requests: You have used this month's allowance for Balanced.",
    "HTTP 429: You have used this month's allowance for Balanced. (https://llm.meshpool.ai/v1/responses)",
    'JSON-RPC error: {"jsonrpc":"2.0","id":1,"error":{"code":-32000,'
    '"message":"HTTP 429: You have used this month\'s allowance for Balanced."}}',
])
def test_outside_leaks_status_url_or_raw_dict_into_plain_allowance_sentence(raw):
    """Outside engines format errors as Python client dicts, bare '429 Too Many Requests:', JSON-RPC envelopes, or bare
    parenthesized URLs; _outside_body fails to strip them so raw status codes, dicts, or URLs reach the chat."""
    plain, _ = ET.outside(raw)
    assert "You have used this month's allowance for Balanced." in plain, plain
    for leak in ("429", "{'error'", "https://", "HTTP "):
        assert leak not in plain, plain


def test_outside_earlier_json_object_discards_seat_limit_and_says_add_credit():
    """If an outside engine logs a small JSON object before the error text, _outside_body returns that first object and
    discards the seat limit, telling a user who cannot add credit to add credit at meshpool.ai."""
    raw = '{"session":"s1"} unexpected status 429 Too Many Requests: ' + SEAT_MSG
    plain, _ = ET.outside(raw)
    assert "workspace admin" in plain and "Add credit" not in plain, plain


def test_acp_python_dict_allowance_error_leaks_raw_dict_into_chat(tmp_path, monkeypatch):
    """When an outside engine logs a Python client dict error for a monthly allowance, ACP dumps the raw
    'Error code: 429 - {...}' dict straight into the chat sentence."""
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at = ACP._engine_log_size(m)
    with open(log, "a", encoding="utf-8") as f:
        f.write("2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. "
                "Error code: 429 - {'error': {'message': \"You have used this month's allowance for Balanced.\", "
                "'type': 'insufficient_quota', 'code': 'monthly_allowance_exceeded'}} | provider=custom model=m\n")
    msg = ACP._engine_model_failure(m, at, "s1")
    assert "stopped before it finished" in msg and "files made so far are kept" in msg, msg
    assert "Error code: 429" not in msg and "{'error'" not in msg, msg


def test_401_no_credit_charged_in_image_reports_out_of_credit(tmp_path, stub_http):
    """An HTTP 401 auth failure that reassures 'No credit was charged' triggers limit_reached() before the 401 check in
    picture generation, telling the person they are out of credit instead of fixing their key."""
    srv = stub_http(_reply(401, {"error": {"message": "Invalid API key. No credit was charged."}}))
    agent = _fake_agent(tmp_path)
    with pytest.raises(ToolError) as exc:
        MI.run(agent, _job(srv.url))
    assert "out of credit" not in str(exc.value) and "Add credit" not in str(exc.value), str(exc.value)


def test_401_no_credit_charged_in_acp_reports_out_of_credit(tmp_path, monkeypatch):
    """An HTTP 401 auth failure that reassures 'No credit was charged' triggers limit_reached() before the 401 check in
    ACP, telling the person they are out of credit instead of fixing their key."""
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at = ACP._engine_log_size(m)
    with open(log, "a", encoding="utf-8") as f:
        f.write("2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. "
                "HTTP 401: Invalid API key. No credit was charged. | provider=custom model=m\n")
    msg = ACP._engine_model_failure(m, at, "s1")
    assert "out of credit" not in msg and "Add credit" not in msg, msg


def test_long_company_limit_body_is_misclassified_as_personal_seat_limit(tmp_path, stub_http):
    """When a long gateway prefix pushes the company sentence past said()'s 220-char line cap, limit_words checks
    _COMPANY only on the truncated words and falls into _ASK_ADMIN on the full blob, blaming the user's seat limit."""
    long_msg = ("Budget has been exceeded! " + "detail=" + "x" * 210 + " "
                "Your company has used its available credit or budget. Ask your workspace admin to add more.")
    srv = stub_http(_reply(429, {"error": {"message": long_msg}}))
    agent = _fake_agent(tmp_path)
    with pytest.raises(ToolError) as exc:
        MI.run(agent, _job(srv.url))
    assert "company has used its credit or budget" in str(exc.value), str(exc.value)


def test_make_image_crashes_when_error_body_is_none():
    """make_image._why and _why_key guard isinstance(d, dict) for raw, then immediately call _message(d) and d.get()."""
    msg = MI._why(402, None, "https://llm.meshpool.ai/v1")
    assert "out of credit" in msg and ", then ask again." in msg, msg
    assert MI._why_key(402, None) == "pic.no_account"


def test_retry_wrapped_http_402_is_missed_by_limit_reached_and_goal():
    """When an earlier status code appears before HTTP 402, _code_of only sees the first code, so limit_reached returns
    False and goal.error_kind classifies a 402 Payment Required as 'net' instead of 'quota'."""
    text = "Attempt 1 failed (HTTP 503), attempt 2 failed: HTTP 402: Payment Required"
    assert ET.limit_reached(text) is True, text
    assert G.error_kind(text) == "quota", G.error_kind(text)


def test_arabic_model_name_in_monthly_allowance_works_everywhere(tmp_path, stub_http):
    """Arabic model name in a monthly allowance refusal passes cleanly through limit_reached, outside, goal, and image."""
    ar_msg = "You have used this month's allowance for متوازن."
    assert ET.limit_reached(ar_msg) is True
    plain, _ = ET.outside("unexpected status 429 Too Many Requests: "
                          + json.dumps({"error": {"message": ar_msg}}, ensure_ascii=False)
                          + ", url: https://llm.meshpool.ai/v1/responses")
    assert "متوازن" in plain and "Switch to another model" in plain and "Add credit" not in plain, plain
    assert G.error_kind(plain) == "quota"

    srv = stub_http(_reply(429, {"error": {"message": ar_msg, "code": "monthly_allowance_exceeded"}}))
    agent = _fake_agent(tmp_path)
    with pytest.raises(ToolError) as exc:
        MI.run(agent, _job(srv.url))
    assert "متوازن" in str(exc.value) and "Switch to another model" in str(exc.value), str(exc.value)


def test_acp_two_chats_and_windows_crlf_and_second_turn_isolation(tmp_path, monkeypatch):
    """Two chats sharing one CRLF errors.log do not bleed limits across chats, and a second turn reads only new lines."""
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_bytes(b"")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at1 = ACP._engine_log_size(m)
    with open(log, "ab") as f:
        f.write(f"2026-12-14 12:28:34,559 ERROR [chat-a] agent.conversation_loop: API call failed after 3 retries. "
                f"HTTP 429: {SEAT_MSG} | provider=custom model=m\r\n".encode("utf-8"))
        f.write(b"2026-12-14 12:28:35,000 ERROR [chat-b] agent.conversation_loop: API call failed after 3 retries. "
                b"HTTP 429: Rate limit reached, try again in 20 s | provider=custom model=m\r\n")
    msg_a = ACP._engine_model_failure(m, at1, "chat-a")
    msg_b = ACP._engine_model_failure(m, at1, "chat-b")
    assert "workspace admin" in msg_a and "Add credit" not in msg_a, msg_a
    assert "The model service failed (429)" in msg_b and "workspace admin" not in msg_b, msg_b
    at2 = ACP._engine_log_size(m)
    assert ACP._engine_model_failure(m, at2, "chat-a") == ""


def test_make_image_old_server_shapes_string_error_and_fastapi_detail(tmp_path, stub_http):
    """Old servers sending {'error': '...'} as a plain string or FastAPI {'detail': '...'} still get limit_words."""
    for payload, want in (
        ({"error": SEAT_MSG}, "workspace admin"),
        ({"detail": COMPANY_MSG}, "company has used its credit or budget"),
    ):
        srv = stub_http(_reply(429, payload))
        agent = _fake_agent(tmp_path)
        with pytest.raises(ToolError) as exc:
            MI.run(agent, _job(srv.url))
        assert want in str(exc.value) and agent._pictures["why"][0] == "pic.no_account", str(exc.value)


def test_onboard_second_call_does_not_leak_no_credit_from_first(tmp_path, monkeypatch, stub_http):
    """Signing in once with the company's credit gone and a second time with a plain rate limit keeps no_credit accurate."""
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    replies = [
        (429, {"error": {"message": COMPANY_MSG}}),
        (429, {"error": {"message": "Rate limit reached. Try again in 20 s."}}),
    ]
    idx = {"n": 0}

    def h(req):
        if req.command == "GET" and req.path.endswith("/models"):
            b = json.dumps({"detail": "Not Found"}).encode()
            req.send_response(404)
        else:
            code, body = replies[min(idx["n"], len(replies) - 1)]
            idx["n"] += 1
            b = json.dumps(body).encode()
            req.send_response(code)
        req.send_header("Content-Type", "application/json")
        req.send_header("Content-Length", str(len(b)))
        req.end_headers()
        req.wfile.write(b)

    srv = stub_http(h)
    monkeypatch.setenv("MESHPOOL_BASE_URL", srv.url + "/v1")
    r1 = S.onboard({"provider": "meshpool", "key": "sk-test-example-key"})
    r2 = S.onboard({"provider": "meshpool", "key": "sk-test-example-key"})
    assert r1["ok"] is True and r1.get("no_credit") is True, r1
    assert r2["ok"] is True and not r2.get("no_credit"), r2


def test_acp_reads_readonly_log_file_with_limit_message(tmp_path, monkeypatch):
    """A read-only errors.log file still yields the plain limit_words sentence for the chat."""
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text(f"2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. "
                   f"HTTP 429: {MODEL_MONTH_MSG} | provider=custom model=m\n", encoding="utf-8")
    log.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    try:
        monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
        msg = ACP._engine_model_failure({"id": "hermes"}, 0, "s1")
        assert "You have used this month's allowance for Balanced." in msg and "files made so far are kept" in msg, msg
    finally:
        log.chmod(stat.S_IRUSR | stat.S_IWUSR)
