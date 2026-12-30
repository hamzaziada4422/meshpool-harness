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
        f"{WORDS}***" + " The address answered, but not like a model API (404). "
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
    assert chat_error(200, {field: f"{WORDS}{KEY} refused"}) == NOT_A_REPLY + f"{WORDS}***"


def test_wire_hides_key_with_json_escapes_before_cut(chat_error):
    key = r'zq7-Kd"93mm\Ax81_tt04'
    words = "x" * 168 + " "
    body = {"info": [{"value": f"{words}{key} refused"}]}
    assert chat_error(200, body, key) == NOT_A_REPLY + '{"info": [{"value": "' + f"{words}***"


def test_wire_hides_a_number_and_reads_a_deep_answer(chat_error):
    assert chat_error(200, {"info": 48151623}, "48151623") == NOT_A_REPLY + '{"info": ***}'
    deep = b'{"info": ' + b"[" * 600 + b"]" * 600 + b"}"
    assert chat_error(200, deep) == NOT_A_REPLY + deep.decode()[:200]


def test_no_word_from_behind_the_cut_comes_in(chat_error):
    """The agent decides from this text whether to ask again: it reads the same part of the answer as before."""
    assert "unknown model" not in chat_error(200, {"error": "x" * 100 + f" {KEY * 5} " + KEY + " " + "y" * 40 + " unknown model"})
    assert "upstream" not in chat_error(200, ("é" * 150 + " upstream").encode())


def test_http_zero_hides_key_in_raw_field(chat_error):
    assert chat_error(0, {"raw": f"Connection lost for {KEY}."}) == "meshpool HTTP 0: Connection lost for ***."


@pytest.mark.parametrize(("status", "prefix"), [(0, "meshpool HTTP 0: "), (200, NOT_A_REPLY)])
def test_wire_hides_key_before_plain_body_cut(chat_error, status, prefix):
    words = "é" * 145 + " "
    expected = f"{words}***"
    assert chat_error(status, f"{words}{KEY} refused".encode()) == prefix + expected


def test_wire_keeps_original_text_when_answer_has_no_key(chat_error):
    raw = b"\xff" + "é".encode() * 150
    assert chat_error(200, raw) == NOT_A_REPLY + raw[:300].decode("utf-8", "replace")


def test_no_answer_at_all_is_plain_before_the_long_text_is_cut(chat_error):
    words = "x" * 290 + " "
    assert chat_error(0, f"{words}{KEY} refused".encode()) == "meshpool HTTP 0: " + f"{words}***"


def test_a_shorter_text_after_the_clean_up_brings_no_word_in(chat_error):
    long_key = "zq7-Kd93mmAx81_tt04-Lm82ttWy19-Rs27ssKx54-Pw66hh"
    said = chat_error(200, f"Refused {long_key} {'x' * 135} upstream".encode(), long_key)
    assert said == NOT_A_REPLY + f"Refused *** {'x' * 135} upstream"[:200 - len(long_key) + 3]
    assert "upstream" not in said


def test_part_of_a_longer_word_is_not_a_key(chat_error):
    words = "x" * 191 + " authentication refused"
    assert chat_error(200, {"error": words}, "authenti") == NOT_A_REPLY + words[:200]


@pytest.mark.parametrize("body", [json.dumps({"error": f"{WORDS}{KEY} refused"}), f"{WORDS}{KEY} refused"])
def test_a_streamed_answer_that_is_no_reply_is_cleaned_too(body):
    with pytest.raises(RuntimeError) as caught:
        W.sse_to_chat([line.encode() for line in body.splitlines(keepends=True)], key=KEY)
    assert str(caught.value) == NOT_A_REPLY + f"{WORDS}***"


@pytest.mark.parametrize("err, said", [
    ({"message": f"Refused {KEY}."}, "Refused ***."),
    ({"detail": "x" * 280 + f" {KEY}"}, '{"detail": "' + "x" * 280 + " ***"),
])
def test_an_error_inside_a_stream_is_cleaned_too(err, said):
    call = {"choices": [{"delta": {"tool_calls": [{"index": 0, "id": "a", "function": {"name": "f", "arguments": "{}"}}]}}]}
    with pytest.raises(RuntimeError) as caught:
        W.sse_to_chat([f"{line}\n".encode() for x in (call, {"error": err}) for line in (f"data: {json.dumps(x)}", "")], key=KEY)
    assert str(caught.value) == f"meshpool HTTP 502: {said} (an error event in the reply stream)"


def test_a_long_key_in_an_answer_without_a_message_is_cleaned():
    key = "zq7-" + "Kd93" * 80
    with pytest.raises(RuntimeError) as caught:
        W.sse_to_chat([json.dumps({"error": {"detail": f"Refused {key}"}}).encode()], key=key)
    assert str(caught.value) == NOT_A_REPLY + '{"detail": "Refused ***'


def test_the_end_of_a_word_with_other_letters_is_not_a_key():
    from meshpool_harness.core.endpoint import shown
    assert shown("\u00dcberweisung abgelehnt", 100, "berweisung") == "\u00dcberweisung abgelehnt"


def test_a_json_page_without_an_error_field_hides_a_key_with_a_quote():
    key = 'qq"' + KEY
    with pytest.raises(RuntimeError) as e:
        W.sse_to_chat([json.dumps({"note": f"Refused {key}"}).encode()], key=key)
    assert KEY not in str(e.value) and "Refused ***" in str(e.value)
