"""Meshpool sign-in checks the key with the free model list, so a company that does not offer the default model
can still sign in. Custom providers and a typed model still use the paid chat check."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from meshpool_harness import config as C
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

KEY = "sk-mp-free-check-0123456789abcdef"
DEFAULT = "deepseek-v4.1-flash"
DENIED = {"error": {"message": "This model (Balanced) is not enabled for you. Switch to another model.",
                    "code": "model_not_enabled"}}
OK_CHAT = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}
BUDGET = {"error": {"message": "Budget has been exceeded! Current cost: 5, Max budget: 0.0",
                    "type": "budget_exceeded"}}


class Gateway:
    """A loopback stand-in for a meshpool gateway: a model list and a chat endpoint, each with its own answer."""

    def __init__(self, *, models=None, models_status=200, models_body=None, chat_status=200, chat_body=None,
                 key=KEY):
        outer = self
        self.key = key
        self.models = models
        self.models_status = models_status
        self.models_body = models_body
        self.chat_status = chat_status
        self.chat_body = chat_body if chat_body is not None else OK_CHAT
        self.seen: list = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                if isinstance(obj, (bytes, str)):
                    b = obj.encode() if isinstance(obj, str) else obj
                else:
                    b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                outer.seen.append(("GET", self.path.split("?")[0]))
                path = self.path.split("?")[0]
                if not path.endswith("/models"):
                    return self._send(404, {"detail": "Not Found"})
                auth = self.headers.get("Authorization") or ""
                if auth != "Bearer " + outer.key:
                    return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                if outer.models_status != 200:
                    body = outer.models_body if outer.models_body is not None else {"error": {"message": "no list"}}
                    return self._send(outer.models_status, body)
                if outer.models_body is not None:
                    return self._send(200, outer.models_body)
                rows = [{"id": m} for m in (outer.models or [])]
                self._send(200, {"object": "list", "data": rows})

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(raw or b"{}")
                outer.seen.append(("POST", self.path.split("?")[0], body.get("model")))
                auth = self.headers.get("Authorization") or ""
                if auth != "Bearer " + outer.key:
                    return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                if outer.chat_status != 200:
                    return self._send(outer.chat_status, outer.chat_body)
                self._send(200, outer.chat_body)

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def gw():
    made = []

    def mk(**kw):
        g = Gateway(**kw)
        made.append(g)
        return g
    yield mk
    for g in made:
        g.close()


def _use(g, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")


def test_meshpool_signin_saves_the_key_from_the_free_model_list(home, gw, monkeypatch):  # noqa: F811
    """The default model is listed: the key is saved from GET /models, with no paid chat call."""
    g = gw(models=[DEFAULT, "meshpool-fast"], chat_status=403, chat_body=DENIED)
    _use(g, monkeypatch)
    C.write({"MH_MODEL": "kept-from-before"})
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert set(r) <= {"ok", "base_url", "spend", "no_credit"}
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert C.read().get("MH_MODEL") == "kept-from-before"          # default is served: today's result
    assert C.read().get("MH_API_WIRE") == "openai"
    assert not C.read().get("MH_API_KIND")
    assert not any(p[0] == "POST" for p in g.seen), g.seen
    assert any(p[0] == "GET" and p[1].endswith("/models") for p in g.seen), g.seen


def test_a_list_without_the_default_saves_a_served_model(home, gw, monkeypatch):  # noqa: F811
    g = gw(models=["other-model", "meshpool-fast"], chat_status=403, chat_body=DENIED)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert C.read()["MH_MODEL"] == "meshpool-fast"                 # _served_default prefers meshpool's aliases
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_a_refused_key_on_the_model_list_is_not_saved(home, gw, monkeypatch):  # noqa: F811
    g = gw(models=[DEFAULT])
    _use(g, monkeypatch)
    C.write({"MESHPOOL_API_KEY": "old-key-1234567"})
    r = S.onboard({"provider": "meshpool", "key": "sk-wrong-key-99999"})
    assert not r["ok"] and r["status"] == 401
    assert r["detail"] == "That key was not recognised. Check you copied all of it."
    assert C.read()["MESHPOOL_API_KEY"] == "old-key-1234567"
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_no_connection_keeps_todays_sentence(home, gw, monkeypatch):  # noqa: F811
    g = gw(models=[DEFAULT])
    url = g.url
    g.close()
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert not r["ok"]
    assert r["detail"] == "meshpool could not be reached. Check your internet connection, then try again."


def test_an_unreadable_list_falls_back_to_the_chat_check(home, gw, monkeypatch):  # noqa: F811
    g = gw(models_status=404, chat_status=200)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert any(p[0] == "POST" for p in g.seen), g.seen


def test_an_odd_list_body_falls_back_to_the_chat_check(home, gw, monkeypatch):  # noqa: F811
    g = gw(models_body={"error": "not a list"}, chat_status=200)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert any(p[0] == "POST" for p in g.seen), g.seen


def test_chat_403_model_not_enabled_still_saves_the_key(home, gw, monkeypatch):  # noqa: F811
    """The list cannot be read, and the default model is not enabled: the recognised key is still saved."""
    g = gw(models_status=503, chat_status=403, chat_body=DENIED)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert C.read().get("MH_API_WIRE") == "openai"


def test_chat_5xx_still_saves_the_key(home, gw, monkeypatch):  # noqa: F811
    g = gw(models_status=404, chat_status=503, chat_body={"error": {"message": "unavailable"}})
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY


def test_no_credit_is_still_found_when_the_chat_check_runs(home, gw, monkeypatch):  # noqa: F811
    g = gw(models_status=404, chat_status=429, chat_body=BUDGET)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True and r.get("no_credit") is True, r


def test_custom_provider_still_uses_the_chat_check(home, gw, monkeypatch):  # noqa: F811
    g = gw(models=[DEFAULT], chat_status=200)
    r = S.onboard({"provider": "custom", "key": KEY, "base_url": g.url + "/v1", "model": "m"})
    assert r["ok"] is True, r
    assert any(p[0] == "POST" for p in g.seen), g.seen


def test_a_typed_model_still_uses_the_chat_check(home, gw, monkeypatch):  # noqa: F811
    g = gw(models=[DEFAULT, "typed-one"], chat_status=200)
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY, "model": "typed-one"})
    assert r["ok"] is True, r
    assert any(p[0] == "POST" and p[2] == "typed-one" for p in g.seen), g.seen
    assert C.read()["MH_MODEL"] == "typed-one"


def test_a_masked_key_is_told_as_masked_and_never_sent(home, gw, monkeypatch):  # noqa: F811
    from meshpool_harness import provider_setup as PS
    sent = []
    monkeypatch.setattr(PS, "_get", lambda *a, **k: sent.append(a) or (0, None, "cannot encode"))
    r = S.onboard({"provider": "meshpool", "key": "sk-abc \u2026 def"})
    assert not r["ok"] and "looks masked" in r["detail"] and not sent
