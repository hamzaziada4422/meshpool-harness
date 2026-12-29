"""Service messages from answers that are not model replies."""

import json

import pytest

from meshpool_harness import provider_setup as PS
from meshpool_harness.core import gateway as GW
from meshpool_harness.core import wire as W
from tests.test_provider_setup import home  # noqa: F401

BASE = "https://api.example.com/v1"
KEY = "zq7-Kd93mmAx81_tt04"
WORDS = "Service message: " + "x" * 173 + " "
NOT_A_REPLY = "meshpool HTTP 200 but not a model reply: "


def test_detection_hides_key_before_cut(home, monkeypatch):
    def get(url, headers, timeout=15.0, body=None):
        assert headers["Authorization"] == f"Bearer {KEY}"
        return (404, {}, "") if body is None else (200, {"error": f"{WORDS}{KEY} refused"}, "")

    monkeypatch.setattr(PS, "_get", get)
    result = PS.test(BASE, KEY, wire="openai")
    assert not result["ok"]
    assert result["error"] == (
        f"{WORDS}*** refused"[:200] + " The address answered, but not like a model API (404). "
        "Check the address: it should end in /v1 for most services."
    )


def test_message_without_key_keeps_original_text():
    words = "User=service  refused request. " * 8
    assert PS._not_reply_msg({"error": {"message": words}}) == words[:200]


@pytest.fixture
def chat_error(home, monkeypatch):
    monkeypatch.setenv("MH_STREAM", "0")
    ledger = W.SimpleLedger()
    ledger.base_url = BASE

    def error(status, body, key=KEY):
        ledger.api_key = key
        raw = body if isinstance(body, bytes) else json.dumps(body).encode()
        monkeypatch.setattr(GW, "call", lambda *args, **kwargs: (status, raw, ""))
        with pytest.raises(RuntimeError) as caught:
            ledger.chat(model="m", messages=[], retries=0)
        return str(caught.value)

    return error


@pytest.mark.parametrize("field", ["error", "raw"])
def test_wire_hides_key_before_message_cut(chat_error, field):
    assert chat_error(200, {field: f"{WORDS}{KEY} refused"}) == NOT_A_REPLY + f"{WORDS}*** refused"[:200]


def test_wire_hides_key_with_json_escapes_before_cut(chat_error):
    key = r'zq7-Kd"93mm\Ax81_tt04'
    words = "x" * 168 + " "
    body = {"info": [{"value": f"{words}{key} refused"}]}
    expected = json.dumps({"info": [{"value": f"{words}*** refused"}]})
    assert chat_error(200, body, key) == NOT_A_REPLY + expected[:200]


def test_http_zero_hides_key_in_raw_field(chat_error):
    assert chat_error(0, {"raw": f"Connection lost for {KEY}."}) == "meshpool HTTP 0: Connection lost for ***."


@pytest.mark.parametrize(("status", "prefix"), [(0, "meshpool HTTP 0: "), (200, NOT_A_REPLY)])
def test_wire_hides_key_before_plain_body_cut(chat_error, status, prefix):
    words = "é" * 145 + " "
    expected = f"{words}*** refused"
    assert chat_error(status, f"{words}{KEY} refused".encode()) == prefix + expected


def test_wire_keeps_original_text_when_answer_has_no_key(chat_error):
    raw = b"\xff" + "é".encode() * 150
    assert chat_error(200, raw) == NOT_A_REPLY + raw.decode("utf-8", "replace")


def test_no_answer_at_all_is_plain_before_the_long_text_is_cut(chat_error):
    words = "é" * 290 + " "
    assert chat_error(0, f"{words}{KEY} refused".encode()) == "meshpool HTTP 0: " + f"{words}*** refused"[:300]
