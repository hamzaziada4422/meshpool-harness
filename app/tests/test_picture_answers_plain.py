"""What picture calls return from a stand-in service."""
from __future__ import annotations

import base64
import io
import json
from urllib.error import HTTPError

import pytest

from meshpool_harness.agent import make_image as MI
from meshpool_harness.core import endpoint as EP, own_limits as OL, usage

KEY = "zq7-Kd93mmAx81_tt04"
BASE = "https://pictures.example/v1"
REFUSAL = "The image service did not accept this request. It said: "


@pytest.fixture
def send(monkeypatch):
    def call(status, answer):
        def urlopen(req, timeout):
            assert req.get_header("Authorization") == f"Bearer {KEY}"
            if isinstance(answer, Exception):
                raise answer
            body = io.BytesIO(json.dumps(answer).encode())
            if status != 200:
                raise HTTPError(req.full_url, status, "refused", {}, body)
            body.status = status
            return body

        monkeypatch.setattr(EP, "urlopen", urlopen)
        return MI._send({"base": BASE, "key": KEY, "src": None, "prompt": "a fox"}, {"model": "gpt-image-2", "n": 1}, "test")
    return call


def test_a_refusal_hides_the_key_before_shortening_the_message(send):
    prefix = "x" * 235 + " "
    st, answer, _ = send(422, {"error": {"message": prefix + KEY + "."}})
    assert MI._why(st, answer, BASE) == REFUSAL + prefix + "***."


def test_a_refusal_without_the_key_keeps_its_words(send):
    st, answer, _ = send(422, {"message": "  Try a smaller picture.  Request ID: abc-123. "})
    assert MI._why(st, answer, BASE) == REFUSAL + "Try a smaller picture. Request ID: abc-123."


def test_an_error_in_a_successful_response_hides_the_key(send, monkeypatch):
    recorded = []
    monkeypatch.setattr(usage, "record", lambda model, raw_usage, **kw: recorded.append(raw_usage))
    st, answer, pics = send(200, {"error": {"message": f"Refused {KEY}", "details": [KEY]},
                                  "usage": {"total_tokens": 3, "note": KEY}})
    assert (st, pics) == (200, [])
    assert answer["error"] == {"message": "Refused ***", "details": ["***"]}
    assert recorded == [answer["usage"]] == [{"total_tokens": 3, "note": "***"}]


def test_an_exception_hides_the_key_before_shortening_the_message(send):
    prefix = "x" * 280 + " "
    st, answer, pics = send(0, OSError(prefix + KEY))
    assert (st, pics) == (0, [])
    assert MI._message(answer) == "OSError: " + prefix + "***"


def test_a_missing_model_is_recognized_after_hiding_the_key(send):
    st, answer, _ = send(400, {"error": f"The model gpt-image-2 ({KEY}) does not exist."})
    assert MI._missing(st, answer)
    assert MI._message(answer) == "The model gpt-image-2 (***) does not exist."


@pytest.mark.parametrize("kind,message", [
    ("model", f"You have used this month's allowance for gpt-image-2 ({KEY})."),
    ("person", f"Budget has been exceeded! Key={KEY} Current cost: 4, Max budget: 3"),
    ("company", f"Budget has been exceeded! Team={KEY} Current cost: 4, Max budget: 3"),
])
def test_a_limit_is_recognized_after_hiding_the_key(send, monkeypatch, kind, message):
    monkeypatch.setattr(OL, "_ours", lambda: True)
    st, answer, _ = send(429, {"detail": message})
    assert MI._why_key(st, answer) == f"pic.limit_{kind}"
    assert MI._message(answer) == message.replace(KEY, "***")


def test_picture_data_and_addresses_are_kept(send, monkeypatch):
    from engines.forge import design
    from test_make_image import _png

    png = _png(4, 4)
    url = f"{BASE}/picture?ticket={KEY}"
    rows = [{"b64_json": f"data:image/png;name={KEY};base64,{base64.b64encode(png).decode()}"}, {"url": url}]
    fetched = []

    def get_bytes(address, timeout):
        fetched.append(address)
        return png

    monkeypatch.setattr(design, "_get_bytes", get_bytes)
    st, answer, pics = send(200, {"data": rows})
    assert (st, answer["data"], pics, fetched) == (200, rows, [png, png], [url])
