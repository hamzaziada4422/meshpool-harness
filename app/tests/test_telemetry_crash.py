"""Opt-in crash and daily health reports (telemetry.py): off by default, only allow-listed keys, no free text."""
import json

import pytest

from meshpool_harness import policy as POL
from meshpool_harness import telemetry as T


@pytest.fixture(autouse=True)
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MESHPOOL_CONFIG", raising=False)
    for k in ("MH_CRASH_REPORTS", "MH_CRASH_ENDPOINT", "MH_OTEL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("MESHPOOL_POLICY", str(tmp_path / "policy.json"))
    monkeypatch.setenv("MESHPOOL_POLICY_TEST", "1")              # the override is honoured only in tests
    POL.reload()
    sent = []
    monkeypatch.setattr(T, "_send_crash", lambda doc: sent.append(T.sanitize(doc)))
    T._HEALTH.update(features=set(), errors={}, lat=[])
    yield sent
    POL.reload()


def test_off_by_default(env):
    assert not T.crash_enabled()
    assert T.capture_crash(RuntimeError("x")) is False and env == []
    assert T.listener(type("S", (), {"id": "1"})()) is None          # nothing listens while everything is off


def test_needs_opt_in_and_an_https_address(env, monkeypatch, tmp_path):
    monkeypatch.setenv("MH_CRASH_REPORTS", "1")
    assert not T.crash_enabled()
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "http://plain.example/c")
    assert not T.crash_enabled()
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "https://crash.example/c")
    assert T.crash_enabled()
    (tmp_path / "policy.json").write_text(json.dumps({"crash_reports": False}))
    POL.reload()
    assert not T.crash_enabled()                                       # the organization said no
    monkeypatch.setenv("MH_CRASH_REPORTS", "0")
    (tmp_path / "policy.json").write_text(json.dumps({"crash_reports": True}))
    POL.reload()
    assert T.crash_enabled()


def test_crash_payload_has_only_allowed_keys_and_no_text(env, monkeypatch):
    monkeypatch.setenv("MH_CRASH_REPORTS", "1")
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "https://crash.example/c")
    prompt = "Summarize Q3 salaries.xlsx for Sam"
    assert T.capture_crash(ValueError(prompt), "server")
    doc = env[0]
    assert set(doc) <= T.CRASH_KEYS and doc["event"] == "crash" and doc["error_code"] == "ValueError"
    assert prompt not in json.dumps(doc) and "salaries" not in json.dumps(doc)


def test_sanitize_drops_unknown_keys_and_free_text():
    doc = T.sanitize({"event": "crash", "prompt": "hello", "reply": "x", "file": "a.docx",
                      "feature": "Q3 report.xlsx", "error_code": "Error: could not open /Users/sam/secret.docx",
                      "features": ["read_file", "My Notes.docx", "write_file"], "version": "0.0.28 + text here",
                      "error_codes": {"OSError": 2, "bad code with spaces": 1}, "os": "my laptop"})
    assert set(doc) <= T.CRASH_KEYS
    assert doc == {"event": "crash", "features": ["read_file", "write_file"], "error_codes": {"OSError": 2}}


def test_health_summary_once_a_day(env, monkeypatch):
    monkeypatch.setenv("MH_CRASH_REPORTS", "1")
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "https://crash.example/c")
    fn = T.listener(type("S", (), {"id": "1"})())
    assert fn is not None
    for ev in ({"type": "model_start"}, {"type": "model_end"}, {"type": "tool_start", "name": "read_file"},
               {"type": "tool_start", "name": "mcp__acme__x", "mcp": True}, {"type": "error", "code": "E_TIMEOUT"},
               {"type": "error", "code": "the model said something long"}, {"type": "turn_end"}):
        fn(ev)
    assert len(env) == 1
    h = env[0]
    assert set(h) <= T.CRASH_KEYS and h["event"] == "health" and h["features"] == ["read_file"]
    assert h["error_codes"] == {"E_TIMEOUT": 1} and set(h["latency_ms"]) == {"p50", "p90", "max"}
    fn({"type": "turn_end"})
    assert len(env) == 1                                               # not again the same day


def test_server_errors_are_the_crash_hook(env, monkeypatch):
    monkeypatch.setenv("MH_CRASH_REPORTS", "1")
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "https://crash.example/c")
    from meshpool_harness import errors as E
    body = E.unexpected_body(KeyError("secret-name"))
    assert body["error"] and env and env[0]["error_code"] == "KeyError" and env[0]["feature"] == "server"


def test_health_drops_connector_tool_names(env, monkeypatch):
    monkeypatch.setenv("MH_CRASH_REPORTS", "1")
    monkeypatch.setenv("MH_CRASH_ENDPOINT", "https://crash.example/c")
    for name in ("mcp__x__y", "mcp__acme__send_invoice", "acme_crm_lookup", "read_file"):
        T.note_feature(name)                                          # even without the listener's mcp flag
    fn = T._health_listener()
    fn({"type": "tool_start", "name": "mcp__x__y"})
    assert T._HEALTH["features"] == {"read_file"}
    assert T.sanitize({"event": "health", "features": ["mcp__x__y", "read_file"]})["features"] == ["read_file"]
