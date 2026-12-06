"""The gateway's pricing note: shown when the gateway gives one, a line without a number otherwise."""
import importlib.util
import json
import re
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from meshpool_harness.core import meshpool_info as MI

KIT = Path(__file__).resolve().parents[2] / "testkit"


@pytest.fixture
def mock(monkeypatch):
    spec = importlib.util.spec_from_file_location("mock_llm_info", KIT / "mock_llm.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), mod.H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"http://127.0.0.1:{srv.server_port}/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", "test-key-1234")
    monkeypatch.setattr(MI, "_cache", {})
    yield monkeypatch
    srv.shutdown()


def test_note_shown_when_gateway_gives_one(mock):
    mock.setenv("MH_GATEWAY_PRICING_INFO", "1")
    mock.setenv("MOCK_LLM_INFO", json.dumps({"discount_pct": 12, "pricing_note": "Pay what the provider charges, less."}))
    assert MI.pricing_note() == "Pay what the provider charges, less."


def test_fallback_has_no_number(mock):
    mock.setenv("MH_GATEWAY_PRICING_INFO", "1")
    mock.delenv("MOCK_LLM_INFO", raising=False)
    assert MI.pricing_note() == MI.FALLBACK and not re.search(r"\d", MI.FALLBACK)


def test_off_by_default_makes_no_call(mock):
    mock.delenv("MH_GATEWAY_PRICING_INFO", raising=False)
    mock.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:1/v1")      # nothing listens: a call would fail slowly
    mock.setenv("MESHPOOL_HOME", "/nonexistent-meshpool-home")
    assert MI.pricing_note() == MI.FALLBACK


def test_failed_call_falls_back_and_caches(mock):
    mock.setenv("MH_GATEWAY_PRICING_INFO", "1")
    mock.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:1/v1")
    assert MI.pricing_note() == MI.FALLBACK
    mock.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:2/v1")
    assert MI.pricing_note() == MI.FALLBACK and MI._cache["at"]
