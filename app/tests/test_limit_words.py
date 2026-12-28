"""A spent limit is not always an empty wallet. The chat must say which limit was hit, in the service's words
when those words are safe to show, and what the person can do next."""
from __future__ import annotations

import http.server
import json
import os
import threading
from pathlib import Path

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import errtext as ET

KEY = "sk-testkey-12345678abcd"
ADMIN_BODY = {"error": {"message": "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 "
                                   "Current cost: 601.73, Max budget: 50.0. Ask your workspace admin to raise it.",
                        "type": "budget_exceeded", "code": "429"}}
WALLET_BODY = {"error": {"message": "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 "
                                    "Current cost: 601.73, Max budget: 0.0",
                         "type": "budget_exceeded", "code": "429"}}
MONTH_BODY = {"error": {"message": "You have used this month's allowance for Balanced.",
                        "type": "monthly_allowance_exceeded", "code": "monthly_allowance_exceeded"}}
FREE = "A free model may still work: pick one in the model list."
MESH_WALLET = "Your meshpool account is out of credit. Add credit at meshpool.ai, then press Try again."


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(core, "SESSIONS", tmp_path / "_sessions")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    monkeypatch.setenv("MH_SLOTS_DIR", str(tmp_path / "slots"))
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MH_AGENT_FIRST_BYTE_S", "5" if os.name == "nt" else "2")
    monkeypatch.setenv("MH_AGENT_IDLE_S", "2")
    monkeypatch.setenv("MH_MODEL", "plain-model")
    monkeypatch.setenv("MESHPOOL_CONTEXT_WINDOW", "128000")
    monkeypatch.setenv("MH_RECOVER_MIN", "0")
    for k in ("HTTP_PROXY", "http_proxy", "HTTPS_PROXY", "https_proxy", "OPENAI_API_KEY", "OPENAI_BASE_URL"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(Agent, "_sleep", lambda self, s: None)
    core._REFUSED.clear()
    return tmp_path


class Srv:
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
        self.host = f"127.0.0.1:{self.srv.server_address[1]}"
        self.base = f"http://{self.host}/v1"

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def srv():
    made = []

    def mk(handler):
        s = Srv(handler)
        made.append(s)
        return s
    yield mk
    for s in made:
        s.close()


def body(code, payload, ctype="application/json"):
    def h(self):
        b = payload.encode() if isinstance(payload, str) else json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    return h


def turn(env, base, monkeypatch) -> str:
    """One user message: the error text the chat shows."""
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    monkeypatch.setenv("MH_STREAM", "0")
    a = Agent(str(env), mode="auto")
    ev: list = []
    a.emit = ev.append
    a.send("hi")
    errs = [e["text"] for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    return errs[0]


def test_a_seat_limit_asks_the_workspace_admin_and_hides_figures(env, srv, monkeypatch):
    s = srv(body(429, ADMIN_BODY))
    text = turn(env, s.base, monkeypatch)
    assert "spending limit" in text.lower()
    assert "workspace admin" in text.lower()
    assert FREE in text
    for bad in ("601.73", "3f0c2b7a", "Max budget", "Add credit", "QUOTA", KEY):
        assert bad not in text, text


def test_a_monthly_allowance_keeps_the_service_sentence(env, srv, monkeypatch):
    s = srv(body(402, MONTH_BODY))
    text = turn(env, s.base, monkeypatch)
    assert "You have used this month's allowance for Balanced." in text
    assert "Switch to another model to go on, or wait until next month." in text
    assert FREE in text
    assert "Add credit" not in text
    assert "QUOTA" not in text


def test_an_empty_wallet_keeps_todays_sentence(env, srv, monkeypatch):
    s = srv(body(429, WALLET_BODY))
    text = turn(env, s.base, monkeypatch)
    assert text == MESH_WALLET, text


def test_http_402_with_an_unreadable_body_keeps_todays_sentence(env, srv, monkeypatch):
    s = srv(body(402, "<<<not json>>>", "text/plain"))
    text = turn(env, s.base, monkeypatch)
    assert text == MESH_WALLET, text


def test_another_provider_keeps_todays_sentence_unless_the_body_is_clearer(env, srv, monkeypatch):
    monkeypatch.setenv("MH_PROVIDER", "openai")
    s = srv(body(429, WALLET_BODY))
    text = turn(env, s.base, monkeypatch)
    assert text == ET.out_of_credit(s.host), text
    s2 = srv(body(429, ADMIN_BODY))
    text2 = turn(env, s2.base, monkeypatch)
    assert "workspace admin" in text2.lower()
    assert FREE not in text2
    assert "601.73" not in text2


def _q(message, **more):
    return "QUOTA: HTTP 429: " + json.dumps({"error": {"message": message, **more}})


@pytest.mark.parametrize("message, starts", [
    ("Budget has been exceeded! Key=seat. You have used your monthly budget. Ask your workspace admin to raise it.",
     "The spending limit set for you is reached. Ask your workspace admin to raise it."),
    ("You have used your monthly allowance. Your admin can raise it.",
     "The spending limit set for you is reached. Ask your workspace admin to raise it."),
    ("Budget has been exceeded! Team=workspace. Your company has used its available credit or budget. "
     "Ask your workspace admin to add more.",
     "Your company has used its credit or budget. Ask your workspace admin to add more, or add it at meshpool.ai"),
    ("You have used this month's allowance for Balanced.",
     "You have used this month's allowance for Balanced. Switch to another model to go on, or wait until next month."),
])
def test_each_of_the_services_own_sentences_gets_the_right_next_step(message, starts):
    got = ET.limit_words(_q(message), "")
    assert got.startswith(starts) and got.endswith(FREE), got


def test_the_free_model_is_not_named_twice():
    got = ET.limit_words(_q("You have used this month's allowance for Balanced. You can still use Small; it is free."), "")
    assert FREE not in got and got.count("free") == 1, got


def test_the_code_alone_is_enough():
    got = ET.limit_words(_q("", code="monthly_allowance_exceeded"), "")
    assert "Switch to another model" in got and "monthly_allowance" not in got


@pytest.mark.parametrize("raw", [None, "", "QUOTA:", "QUOTA: HTTP 429: {", "QUOTA: HTTP 402: []", b"x", 7])
def test_a_body_that_cannot_be_read_keeps_todays_sentence(raw):
    assert ET.limit_words(raw, "") == MESH_WALLET
