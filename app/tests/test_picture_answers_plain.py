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
    assert MI._why(st, answer, BASE, KEY) == REFUSAL + prefix + "***"
    st, answer, _ = send(422, {"error": {"message": 48151623}})
    assert MI._why(st, answer, BASE, "48151623") == REFUSAL + "***"


def test_a_refusal_without_the_key_keeps_its_words(send):
    st, answer, _ = send(422, {"message": "  Try a smaller picture.  Request ID: abc-123. "})
    assert MI._why(st, answer, BASE, KEY) == REFUSAL + "Try a smaller picture. Request ID: abc-123."


def test_what_is_told_about_a_failed_picture_is_without_the_key(send, monkeypatch):
    """Through _batch, the way a turn goes: the reason the agent and the person get."""
    from types import SimpleNamespace

    send(422, {"error": {"message": f"Refused for {KEY}."}})
    asked = []
    agent = SimpleNamespace(_wait=lambda fn, *a: asked.append(1) or fn(*a), _src=lambda: "test")
    job = {"base": BASE, "key": KEY, "src": None, "prompt": "a fox", "models": ["gpt-image-2", "gpt-image-1"], "size": "", "background": ""}
    monkeypatch.setattr(EP, "urlopen", _refuse(422, {"error": {"message": f"Refused for {KEY}."}}))
    assert MI._batch(agent, job, 1) == ([], REFUSAL + "Refused for ***.")
    # what decides about the next model is the answer as it came
    monkeypatch.setattr(EP, "urlopen", _refuse(400, {"error": {"message": f"Model ({'k' * 100}) not found."}}))
    asked.clear()
    MI._batch(agent, dict(job, key="k" * 100), 1)
    assert len(asked) == 1


def _refuse(status, answer):
    def urlopen(req, timeout):
        raise HTTPError(req.full_url, status, "refused", {}, io.BytesIO(json.dumps(answer).encode()))
    return urlopen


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
