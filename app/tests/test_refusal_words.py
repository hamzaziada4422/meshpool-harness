"""A refusal whose body is a code plus a sentence: the chat shows the sentence, not the code."""
from __future__ import annotations

import json

from meshpool_harness.core import errtext as ET
from meshpool_harness.core.client import classify_error

HOST = "api.example.com"
MODEL = "plain-model"


def _explain(payload, status=404):
    raw = f"meshpool HTTP {status}: " + json.dumps(payload)
    return ET.explain(raw, host=HOST, model=MODEL), raw


def test_a_code_with_a_message_shows_the_sentence():
    text, _ = _explain({"error": "gateway_path_not_exposed", "message": "This address is not available."})
    assert "This address is not available." in text, text
    assert "gateway_path_not_exposed" not in text, text


def test_a_code_with_detail_or_error_description_shows_the_sentence():
    for key, sentence in (("detail", "This path is closed."),
                          ("error_description", "Ask the host to open this address.")):
        text, _ = _explain({"error": "gateway_path_not_exposed", key: sentence})
        assert sentence in text, (key, text)
        assert "gateway_path_not_exposed" not in text, (key, text)


def test_the_nested_error_object_still_shows_its_message():
    text, _ = _explain({"error": {"message": "Invalid model name passed in model=plain-model",
                                  "type": "invalid_request_error", "code": "model_not_found"}})
    assert "Invalid model name passed in model=plain-model" in text, text
    assert "model_not_found" not in text, text


def test_a_bare_code_with_no_sentence_becomes_readable_words():
    text, _ = _explain({"error": "gateway_path_not_exposed"})
    assert "gateway path not exposed" in text, text
    assert "gateway_path_not_exposed" not in text, text
    assert text.strip(), text


def test_retries_still_read_the_raw_code_not_the_plain_words():
    _, raw = _explain({"error": "gateway_path_not_exposed", "message": "This address is not available."},
                      status=404)
    assert classify_error(raw) == "bad_request"
    missing = 'meshpool HTTP 404: {"error": "model_not_found", "message": "The model is gone."}'
    assert classify_error(missing) == "model_missing"
