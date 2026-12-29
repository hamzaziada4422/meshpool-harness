"""Checking a key at sign-in with the free list of models: which answers keep the key, and which refuse it."""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from meshpool_harness import config as C
from meshpool_harness import providers as PV
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)

KEY = "sk-mp-try-free-0123456789abcdef"
OK_CHAT = {"choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]}


class ScriptedGateway:
    """Loopback gateway that plays scripted GET /models and POST /chat/completions replies."""

    def __init__(self, *, models_replies=None, chat_replies=None, key=KEY, require_v1=False):
        outer = self
        self.key = key
        self.require_v1 = require_v1
        self.models_replies = list(models_replies or [])
        self.chat_replies = list(chat_replies or [])
        self.seen: list = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None):
                if isinstance(obj, (bytes, str)):
                    b = obj.encode("utf-8") if isinstance(obj, str) else obj
                else:
                    b = json.dumps(obj).encode("utf-8")
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def _pop(self, queue, default):
                if not queue:
                    return default
                return queue.pop(0) if len(queue) > 1 else queue[0]

            def do_GET(self):
                path = self.path.split("?")[0]
                outer.seen.append(("GET", path))
                if not path.endswith("/models") or (outer.require_v1 and not path.startswith("/v1/")):
                    return self._send(404, {"detail": "Not Found"})
                auth = self.headers.get("Authorization") or ""
                if auth != "Bearer " + outer.key:
                    return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                reply = self._pop(outer.models_replies, (200, {"object": "list", "data": []}, {}))
                code, body = reply[0], reply[1]
                hdrs = reply[2] if len(reply) > 2 else {}
                self._send(code, body, hdrs)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                body = json.loads(raw or b"{}")
                path = self.path.split("?")[0]
                outer.seen.append(("POST", path, body.get("model")))
                reply = self._pop(outer.chat_replies, (200, OK_CHAT, {}))
                code, payload = reply[0], reply[1]
                hdrs = reply[2] if len(reply) > 2 else {}
                if code == "check_auth":
                    auth = self.headers.get("Authorization") or ""
                    if auth != "Bearer " + outer.key:
                        return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                    return self._send(200, OK_CHAT)
                self._send(code, payload, hdrs)

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def sgw():
    made = []

    def mk(**kw):
        g = ScriptedGateway(**kw)
        made.append(g)
        return g

    yield mk
    for g in made:
        g.close()


def _use(g, monkeypatch, suffix="/v1"):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + suffix)


def test_chat_403_not_about_model_must_not_save_blocked_key(home, sgw, monkeypatch):  # noqa: F811
    """A generic 403 (suspended account, revoked key, proxy/WAF block) must NOT be misread as model_not_enabled."""
    C.write({"MESHPOOL_API_KEY": "sk-old-saved-key-12345"})
    blocked_key = "sk-blocked-key-99999"
    g = sgw(
        models_replies=[(403, {"error": {"message": "Account suspended"}})],
        chat_replies=[(403, {"error": {"message": "Account suspended"}})],
        key=blocked_key,
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": blocked_key})
    assert r["ok"] is False, r
    assert C.read()["MESHPOOL_API_KEY"] == "sk-old-saved-key-12345"


def test_chat_403_with_model_not_enabled_code_must_save_key(home, sgw, monkeypatch):  # noqa: F811
    """A 403 whose error code is model_not_enabled (e.g. with Arabic or short message) must still accept the key."""
    g = sgw(
        models_replies=[(503, {"error": {"message": "list down"}})],
        chat_replies=[(403, {"error": {"message": "\u0647\u0630\u0627 \u0627\u0644\u0646\u0645\u0648\u0630\u062c \u063a\u064a\u0631 \u0645\u0641\u0639\u0644", "code": "model_not_enabled"}})],
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY


def test_chat_403_long_message_model_not_enabled_must_save_key(home, sgw, monkeypatch):  # noqa: F811
    """A 403 model_not_enabled whose message is long (>200 chars before the phrase) must still accept the key."""
    prefix = "Policy note: " + ("x" * 220) + ". "
    g = sgw(
        models_replies=[(503, {"error": {"message": "list down"}})],
        chat_replies=[(403, {"error": {"message": prefix + "This model is not enabled for you.",
                                       "code": "model_not_enabled"}})],
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY


def test_masked_or_arabic_key_reports_key_problem_not_offline(home, sgw, monkeypatch):  # noqa: F811
    """A pasted masked key or non-ASCII (Arabic) key must still report PV.key_problem, not 'could not be reached'."""
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]})])
    _use(g, monkeypatch)
    r_masked = S.onboard({"provider": "meshpool", "key": "sk-abc \u2026 def"})
    assert not r_masked["ok"]
    assert "looks masked" in r_masked["detail"], r_masked
    assert "could not be reached" not in r_masked["detail"], r_masked

    r_ar = S.onboard({"provider": "meshpool", "key": "sk-\u0645\u0641\u062a\u0627\u062d-123456"})
    assert not r_ar["ok"]
    assert "never has" in r_ar["detail"], r_ar
    assert "could not be reached" not in r_ar["detail"], r_ar


def test_a_key_the_second_list_read_refuses_is_not_saved(home, sgw, monkeypatch):  # noqa: F811
    """The first list and the chat had a fault; the second read of the list says that the key is refused."""
    C.write({"MESHPOOL_API_KEY": "sk-old-saved-key-12345"})
    bad_key = "sk-wrong-key-99999"
    g = sgw(
        models_replies=[
            (503, {"error": {"message": "temporary outage"}}),
            (401, {"error": {"message": "Invalid proxy server token"}}),
        ],
        chat_replies=[(503, {"error": {"message": "upstream unavailable"}})],
        key=bad_key,
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": bad_key})
    assert r["ok"] is False, r
    assert r.get("status") == 401, r
    assert C.read()["MESHPOOL_API_KEY"] == "sk-old-saved-key-12345"


def test_model_list_in_models_key_or_name_shape_saves_served_model(home, sgw, monkeypatch):  # noqa: F811
    """When GET /models returns a valid PS._items list ({models:[{name:'models/...'}]}), MH_MODEL must still be saved."""
    g = sgw(
        models_replies=[
            (200, {"models": [{"name": "models/example-a"}, {"name": "models/meshpool-fast"}]}),
        ],
        chat_replies=[(403, {"error": {"message": "This model is not enabled for you.", "code": "model_not_enabled"}})],
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read().get("MH_MODEL") == "meshpool-fast", C.read()


def test_served_model_saved_without_second_models_request(home, sgw, monkeypatch):  # noqa: F811
    """onboard already fetched the model list; a transient error on a second GET /models must not lose MH_MODEL."""
    g = sgw(
        models_replies=[
            (200, {"object": "list", "data": [{"id": "example-a"}, {"id": "meshpool-fast"}]}),
            (503, {"error": {"message": "rate limited"}}),
        ],
        chat_replies=[(403, {"error": {"message": "This model is not enabled for you.", "code": "model_not_enabled"}})],
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read().get("MH_MODEL") == "meshpool-fast", C.read()


_NO_DEFAULT = (404, {"error": {"message": f"The model `{PV.DEFAULT_MODEL}` does not exist"}})
_NO_CHAT = (400, {"error": {"message": "This is not a chat model"}})


@pytest.mark.parametrize("first", [[], [(503, {"error": {"message": "list down"}})]], ids=["listed", "listed on the second read"])
def test_a_listed_model_that_cannot_chat_is_not_saved(home, sgw, monkeypatch, first):  # noqa: F811
    """No default and no model of meshpool's own in the list: the first one listed may be for sound or pictures."""
    g = sgw(models_replies=[*first, (200, {"object": "list", "data": [{"id": "whisper-1"}, {"id": "gpt-4o-mini"}]})],
            chat_replies=[_NO_DEFAULT, _NO_CHAT])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is False and PV.DEFAULT_MODEL in r["detail"], r
    assert "MESHPOOL_API_KEY" not in C.read() and not C.read().get("MH_MODEL"), C.read()


def test_a_listed_model_that_chats_is_saved_after_a_check(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": "house-model"}]})], chat_replies=[_NO_DEFAULT, (200, OK_CHAT)])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True and C.read().get("MH_MODEL") == "house-model", (r, C.read())
    assert [x[2] for x in g.seen if x[0] == "POST"] == [PV.DEFAULT_MODEL, "house-model"]


def test_fallback_404_missing_model_then_5xx_on_alt_saves_key(home, sgw, monkeypatch):  # noqa: F811
    """When chat returns 404 missing_model and the retry on a served model gets 503, the key must still be saved."""
    g = sgw(
        models_replies=[
            (503, {"error": {"message": "list down"}}),
            (200, {"object": "list", "data": [{"id": "meshpool-fast"}]}),
        ],
        chat_replies=[
            (404, {"error": {"message": f"The model `{PV.DEFAULT_MODEL}` does not exist"}}),
            (503, {"error": {"message": "service unavailable"}}),
        ],
    )
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY


def test_refused_key_hits_loopback_list_and_makes_no_chat_call(home, sgw, monkeypatch):  # noqa: F811
    """Guards the 401 path against loopback (pre-seeding config before _use so MESHPOOL_BASE_URL is not cleared)."""
    C.write({"MESHPOOL_API_KEY": "sk-old-saved-key-12345"})
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": "sk-wrong-key-99999"})
    assert not r["ok"] and r["status"] == 401, r
    assert r["detail"] == "That key was not recognised. Check you copied all of it."
    assert C.read()["MESHPOOL_API_KEY"] == "sk-old-saved-key-12345"
    assert ("GET", "/v1/models") in g.seen, g.seen
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_empty_model_list_saves_key_and_keeps_model(home, sgw, monkeypatch):  # noqa: F811
    """200 with an empty model list saves the key without changing MH_MODEL or making a paid chat call."""
    C.write({"MH_MODEL": "kept-model"})
    g = sgw(models_replies=[(200, {"object": "list", "data": []})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert C.read()["MESHPOOL_API_KEY"] == KEY
    assert C.read().get("MH_MODEL") == "kept-model"
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_list_spend_headers_returned_and_not_leaked_to_next_call(home, sgw, monkeypatch):  # noqa: F811
    """Spend headers from GET /models are returned on the first sign-in and never leak to a second call without them."""
    g = sgw(
        models_replies=[
            (200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]},
             {"X-Litellm-Key-Spend": "2.5", "X-Litellm-Key-Max-Budget": "25.0"}),
            (200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]}, {}),
        ],
    )
    _use(g, monkeypatch)
    r1 = S.onboard({"provider": "meshpool", "key": KEY})
    assert r1["ok"] is True and r1.get("spend") == {"spent": 2.5, "budget": 25.0}, r1
    r2 = S.onboard({"provider": "meshpool", "key": KEY})
    assert r2["ok"] is True and "spend" not in r2, r2


def test_switching_from_custom_provider_clears_old_model_and_metadata(home, sgw, monkeypatch):  # noqa: F811
    """Switching from a custom provider to meshpool via GET /models clears old model, wire kind, auth and subagent."""
    C.write({
        "MH_PROVIDER": "custom",
        "MESHPOOL_BASE_URL": "https://api.example.com/v1",
        "MESHPOOL_API_KEY": "sk-old-custom-12345",
        "MH_MODEL": "custom-model",
        "MH_API_KIND": "azure-classic",
        "MH_API_VERSION": "2024-10-21",
        "MH_AUTH_HEADER": "api-key",
        "MH_AUTH_SCHEME": "raw",
        "MH_SUBAGENT_MODEL": "old-sub-model",
    })
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    saved = C.read()
    assert saved["MESHPOOL_API_KEY"] == KEY
    assert saved["MH_PROVIDER"] == "meshpool"
    assert saved.get("MH_API_WIRE") == "openai"
    assert not saved.get("MH_MODEL")
    assert not saved.get("MH_API_KIND")
    assert not saved.get("MH_API_VERSION")
    assert not saved.get("MH_AUTH_HEADER")
    assert not saved.get("MH_AUTH_SCHEME")
    assert not saved.get("MH_SUBAGENT_MODEL")
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_bare_base_url_retries_v1_models_before_chat_fallback(home, sgw, monkeypatch):  # noqa: F811
    """When MESHPOOL_BASE_URL has no /v1 path and /models answers 404, /v1/models is tried before any chat call."""
    g = sgw(
        models_replies=[(200, {"object": "list", "data": [{"id": PV.DEFAULT_MODEL}]})],
        require_v1=True,
    )
    _use(g, monkeypatch, suffix="")
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True, r
    assert r["base_url"] == g.url + "/v1"
    assert ("GET", "/models") in g.seen and ("GET", "/v1/models") in g.seen, g.seen
    assert not any(p[0] == "POST" for p in g.seen), g.seen


def test_the_second_list_read_follows_no_redirect(home, sgw, monkeypatch):  # noqa: F811
    """The first read refuses a redirect; the one after a fault of the chat check must too, or the key goes along."""
    other = sgw()
    g = sgw(models_replies=[(302, {}, {"Location": other.url + "/v1/models"})], chat_replies=[(503, {"error": "busy"})])
    _use(g, monkeypatch)
    S.onboard({"provider": "meshpool", "key": KEY})
    assert other.seen == []


def test_a_workspace_that_takes_no_keys_does_not_replace_the_saved_key(home, sgw, monkeypatch):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": "sk-the-key-that-works-0123456789"})
    said = {"error": {"message": "API keys are not enabled for your account."}}
    g = sgw(models_replies=[(403, said)], chat_replies=[(403, said)])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == "sk-the-key-that-works-0123456789"


def test_a_key_refused_on_the_last_request_is_not_saved(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(503, {}), (401, {"error": {"message": "Invalid proxy server token"}})], chat_replies=[(503, {})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is False and r["status"] == 401
    assert "not recognised" in r["detail"]
    assert C.read().get("MESHPOOL_API_KEY") != KEY


def test_an_error_inside_a_list_is_not_a_list_of_models(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(200, [{"error": {"code": "invalid_api_key"}}])],
            chat_replies=[(401, {"error": {"message": "Invalid proxy server token"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False


def test_one_models_used_up_month_is_not_an_account_without_credit(home, sgw, monkeypatch):  # noqa: F811
    said = {"error": {"code": "monthly_allowance_exceeded", "message": f"You have used this month's allowance for Balanced ({KEY})."}}
    g = sgw(models_replies=[(503, {})], chat_replies=[(429, said)])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True and "no_credit" not in r
    t = S.test_connection({"MESHPOOL_API_KEY": KEY, "MESHPOOL_BASE_URL": g.url + "/v1"}, fresh=True)
    assert "allowance for Balanced" in t["detail"] and KEY not in t["detail"]
