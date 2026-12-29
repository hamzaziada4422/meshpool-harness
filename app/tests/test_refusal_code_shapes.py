"""A refusal that carries a bare code: the sentence beside it is shown, never the code, and never a key."""
from __future__ import annotations

import concurrent.futures
import http.server
import json
import os
import threading

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import errtext as ET

HOST = "api.example.com"
MODEL = "plain-model"


def _explain(payload, status: int = 404, *, key: str = "") -> str:
    raw = f"meshpool HTTP {status}: " + json.dumps(payload)
    return ET.explain(raw, host=HOST, model=MODEL, key=key)


class _OneShotServer:
    def __init__(self, status: int, payload: dict):
        body = json.dumps(payload).encode("utf-8")

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.0"

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = do_POST

            def log_message(self, *args):
                pass

        self.srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def close(self):
        self.srv.shutdown()


def _chat_turn(tmp_path, monkeypatch, status: int, payload: dict, *, api_key: str = "sk-testkey-12345678abcd") -> str:
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir(exist_ok=True)
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("MESHPOOL_API_KEY", api_key)
    monkeypatch.setenv("MH_AGENT_FIRST_BYTE_S", "5" if os.name == "nt" else "2")
    monkeypatch.setenv("MH_AGENT_IDLE_S", "2")
    monkeypatch.setenv("MH_MODEL", MODEL)
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", "128000")
    monkeypatch.setenv("MH_RECOVER_MIN", "0")
    monkeypatch.setenv("MH_STREAM", "1")
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Agent, "_sleep", lambda self, s: None)
    core._REFUSED.clear()

    srv = _OneShotServer(status, payload)
    try:
        monkeypatch.setenv("MESHPOOL_BASE_URL", srv.base)
        agent = Agent(str(tmp_path), mode="auto")
        events: list = []
        agent.emit = events.append
        agent.send("hi")
        errs = [e["text"] for e in events if e.get("type") == "error"]
        assert len(errs) == 1, events
        return errs[0]
    finally:
        srv.close()


def test_lowercase_underscore_key_in_error_is_still_redacted(tmp_path, monkeypatch):
    # A lowercase key with underscores (such as a gsk_ key or a github_pat_ token) matches _is_bare_code;
    # _readable_code turns its underscores into spaces before _redact runs, defeating key redaction.
    caller_key = "gsk_testkey12345678abcd"
    chat_text = _chat_turn(tmp_path, monkeypatch, 400, {"error": caller_key}, api_key=caller_key)
    assert "testkey12345678abcd" not in chat_text, chat_text

    pat = "github_pat_" + "a1b2c3d4e5" * 4
    explained = _explain({"error": pat}, status=401)
    assert "a1b2c3d4e5" not in explained, explained


def test_permanent_200_still_recognizes_bare_error_code_beside_message():
    # agent/core.py calls errtext.permanent_200(msg) to decide whether to stop or retry a 200 error body.
    # permanent_200 calls said() -> _from_json(), which now drops the bare code in favor of the message.
    raw_model = 'meshpool HTTP 200 but not a model reply: ' + json.dumps(
        {"error": "model_not_found", "message": "Try picking another option."}
    )
    assert ET.permanent_200(raw_model) is True

    raw_req = 'meshpool HTTP 200 but not a model reply: ' + json.dumps(
        {"error": "invalid_request", "message": "Please check your input."}
    )
    assert ET.permanent_200(raw_req) is True


def test_403_model_not_enabled_with_sentence_does_not_blame_api_key():
    # On 403 model_not_enabled, explain() checks _denied(rest) for the head, then passes said(rest)
    # to _next_for(). Dropping the code from said() causes explain() to say the account cannot use
    # the model and in the next sentence tell the person to sign in again or check their API key.
    text = _explain(
        {"error": "model_not_enabled", "message": "Ask your team administrator to turn it on."},
        status=403,
    )
    assert "does not let this account use the model" in text, text
    assert "Pick another model" in text, text
    assert "Sign in again" not in text, text
    assert "still valid" not in text, text


def test_bare_code_with_list_detail_shows_validation_message():
    # _sentence_beside_code checks str and dict, ignoring FastAPI/Pydantic list details.
    text = _explain(
        {
            "error": "validation_error",
            "detail": [{"loc": ["body", "messages"], "msg": "field required", "type": "value_error.missing"}],
        },
        status=422,
    )
    assert "messages: field required" in text, text
    assert "validation error" not in text, text

    text2 = _explain({"error": "gateway_path_not_exposed", "detail": ["This address is not available."]}, status=404)
    assert "This address is not available." in text2, text2


def test_bare_code_with_nested_dict_code_does_not_leak_raw_token_or_hide_sentence():
    # _sentence_beside_code accepts any non-empty string returned from _from_json(v) for a dict,
    # even when that string is itself a raw bare code with underscores.
    text = _explain(
        {
            "error": "gateway_path_not_exposed",
            "message": {"detail": "path_not_exposed"},
            "error_description": "This address is not available.",
        },
        status=404,
    )
    assert "This address is not available." in text, text
    assert "path_not_exposed" not in text, text


def test_long_refusal_body_cut_by_transport_still_shows_sentence_not_raw_code(tmp_path, monkeypatch):
    # agent/core.py truncates HTTP error bodies at 400 bytes; said()'s fallback regex matches
    # "error": "gateway_path_not_exposed" before "message" and shows the raw code to the user.
    chat_text = _chat_turn(
        tmp_path,
        monkeypatch,
        404,
        {
            "error": "gateway_path_not_exposed",
            "message": "This address is not available on this gateway.",
            "trace": "x" * 500,
        },
    )
    assert "This address is not available on this gateway." in chat_text, chat_text
    assert "gateway_path_not_exposed" not in chat_text, chat_text


def test_non_code_error_string_is_not_overridden_by_message():
    for err_text in (
        "This path is not open.",
        "Gateway_Path_Not_Exposed",
        r"C:\Work\reports\q1.xlsx is missing",
        "هذا المسار غير متاح.",
    ):
        text = _explain({"error": err_text, "message": "Secondary note."})
        assert err_text in text, (err_text, text)
        assert "Secondary note." not in text, (err_text, text)


def test_empty_none_and_non_string_values_do_not_crash_and_fall_back():
    assert ET.said(None) == ""
    assert ET.said({}) == ""
    assert ET.said({"error": None, "message": "This address is not available."}) == "This address is not available."
    assert ET.said({"error": "gateway_path_not_exposed", "message": "   ", "detail": None, "error_description": 404}) == (
        "gateway path not exposed"
    )
    assert ET.said({"error": "___"}).strip() != ""


def test_arabic_and_windows_line_endings_in_sentence_beside_code():
    ar = _explain({"error": "gateway_path_not_exposed", "message": "هذا العنوان غير متاح."})
    assert "هذا العنوان غير متاح." in ar and "gateway_path_not_exposed" not in ar, ar

    win = _explain({"error": "gateway_path_not_exposed\r\n", "message": "Cannot read C:\\Work\\q1.xlsx\r\nright now."})
    assert "Cannot read C:\\Work\\q1.xlsx right now." in win, win
    assert "gateway_path_not_exposed" not in win, win


def test_legacy_shapes_and_openrouter_raw_wrapper_still_work():
    fastapi = _explain({"detail": [{"loc": ["body", "messages"], "msg": "field required"}]}, status=400)
    assert "messages: field required" in fastapi, fastapi

    gemini = _explain([{"error": {"message": "API key not valid."}}], status=400)
    assert "API key not valid." in gemini, gemini

    openrouter = _explain(
        {
            "error": {
                "message": "Provider returned error",
                "metadata": {"raw": json.dumps({"error": "gateway_path_not_exposed", "message": "Path is closed."})},
            }
        },
        status=404,
    )
    assert "Provider returned error (Path is closed.)" in openrouter, openrouter
    assert "gateway_path_not_exposed" not in openrouter, openrouter


def test_concurrent_and_repeated_calls_stay_isolated():
    cases = [
        ({"error": "gateway_path_not_exposed", "message": "First chat message."}, "First chat message."),
        ({"error": "route_disabled"}, "route disabled"),
        ({"error": {"message": "Nested third chat message.", "code": "bad_route"}}, "Nested third chat message."),
    ]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        futs = [pool.submit(_explain, payload) for payload, _ in cases * 4]
        results = [f.result() for f in futs]
    for res, (_, expected) in zip(results, cases * 4):
        assert expected in res, (expected, res)
