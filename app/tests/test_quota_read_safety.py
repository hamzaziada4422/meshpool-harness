"""The free quota read: the key stays inside, only our own service is asked, and each account sees its own figures."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from meshpool_harness import config as C
from meshpool_harness.ui import account_api as SV

KEY = "sk-test-quota-key-1234"
QUOTA = {
    "object": "meshpool.quota",
    "state": "ok",
    "message": "",
    "billing_mode": "wallet",
    "wallet_balance_usd": "12.50",
    "month_to_date_usd": "3.1",
    "monthly_budget_usd": "100",
    "seat_month_to_date_usd": "1.25",
    "seat_monthly_budget_usd": "20",
    "used_bps": 625,
    "model_quota": [
        {"alias": "x", "label": "Balanced", "spend_usd": "1", "budget_usd": "5"},
        {"alias": "y", "label": "Fast", "spend_usd": "0.2", "budget_usd": None},
    ],
}


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    C.ensure_home()
    return tmp_path


class Gateway:
    """Loopback server with configurable quota handler, status reason, key-info and chat headers."""

    def __init__(self, quota=None, quota_code=200, quota_reason=None, quota_raw=None,
                 quota_fn=None, keyinfo=None, chat_headers=None):
        outer = self
        self.quota = quota
        self.quota_code = quota_code
        self.quota_reason = quota_reason
        self.quota_raw = quota_raw
        self.quota_fn = quota_fn
        self.keyinfo = keyinfo
        self.chat_headers = chat_headers or {}
        self.seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None, reason=None):
                b = obj if isinstance(obj, (bytes, bytearray)) else json.dumps(obj).encode("utf-8")
                self.send_response(code, reason)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                auth = self.headers.get("Authorization") or ""
                outer.seen.append(("GET", self.path, auth))
                path = self.path.split("?")[0]
                if path.endswith("/usage/quota"):
                    if outer.quota_fn is not None:
                        code, payload, reason = outer.quota_fn(auth)
                        return self._send(code, payload, reason=reason)
                    if outer.quota_raw is not None:
                        return self._send(outer.quota_code, outer.quota_raw, reason=outer.quota_reason)
                    if outer.quota is None:
                        return self._send(outer.quota_code, {"detail": "Not Found"}, reason=outer.quota_reason)
                    return self._send(outer.quota_code, outer.quota, reason=outer.quota_reason)
                if path.startswith("/key/info") and outer.keyinfo is not None:
                    return self._send(200, {"info": outer.keyinfo})
                self._send(404, {"detail": "Not Found"})

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen.append(("POST", self.path, self.headers.get("Authorization") or ""))
                self._send(200, {"choices": [{"message": {"content": "1"}}]}, outer.chat_headers)

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.srv.server_port}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def close(self):
        self.srv.shutdown()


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


def _use(g, monkeypatch, key=KEY):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", key)
    SV._SPEND.update(t=0.0, v=None)


def test_quota_key_leaked_in_message_is_never_returned(home, gw, monkeypatch):
    q = dict(QUOTA, message=f"Monthly allowance reached for key {KEY}")
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["source"] == "quota"
    assert KEY not in json.dumps(r)


def test_quota_error_never_logs_key(home, gw, monkeypatch, capsys):
    secret = "mp-secret-token-987654"
    monkeypatch.setenv("MH_DEBUG", "1")
    g = gw(quota=None, quota_code=401, quota_reason=f"Unauthorized for {secret}",
           keyinfo={"spend": 4.5, "max_budget": 20})
    _use(g, monkeypatch, key=secret)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["source"] == "key"
    err = capsys.readouterr().err
    assert secret not in err


def test_custom_provider_host_starting_with_127_is_not_asked_for_quota(home, monkeypatch):
    seen = []

    class R:
        headers = {"x-litellm-key-spend": "3.5", "x-litellm-key-max-budget": "20"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"{}"

    def fake(req, *a, **k):
        seen.append(getattr(req, "full_url", None) or req.get_full_url())
        return R()

    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://127.example.com/v1")
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", fake)
    SV._SPEND.update(t=0.0, v=None)
    r = SV.key_spend(force=True)
    assert r["available"] is True
    assert not any("/usage/quota" in u for u in seen), seen


def test_quota_non_list_model_quota_does_not_drop_valid_spend(home, gw, monkeypatch):
    q = dict(QUOTA, model_quota=True)
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["spent"] == 1.25 and r["budget"] == 20.0
    assert r["source"] == "quota" and r["models"] == []


def test_quota_cache_does_not_leak_previous_account_after_key_change(home, gw, monkeypatch):
    key_a = "sk-account-a-11111111"
    key_b = "sk-account-b-22222222"

    def by_auth(auth):
        if key_a in auth:
            return 200, dict(QUOTA, seat_month_to_date_usd="20", seat_monthly_budget_usd="20", wallet_balance_usd="0"), None
        return 200, dict(QUOTA, seat_month_to_date_usd="1.25", seat_monthly_budget_usd="20", wallet_balance_usd="12.50"), None

    g = gw(quota_fn=by_auth)
    _use(g, monkeypatch, key=key_a)
    first = SV.key_spend()
    assert first["spent"] == 20.0 and first.get("no_credit") is True

    monkeypatch.setenv("MESHPOOL_API_KEY", key_b)
    second = SV.key_spend()
    assert second["spent"] == 1.25 and not second.get("no_credit")


def test_quota_key_in_the_state_is_never_returned(home, gw, monkeypatch):
    _use(gw(quota=dict(QUOTA, state=f"LIMITED {KEY}")), monkeypatch)
    assert KEY not in json.dumps(SV.key_spend(force=True))


def test_quota_a_hair_under_the_limit_is_not_used_up(home, gw, monkeypatch):
    _use(gw(quota=dict(QUOTA, seat_month_to_date_usd="9.99996", seat_monthly_budget_usd="10")), monkeypatch)
    r = SV.key_spend(force=True)
    assert not r.get("no_credit") and r["spent"] < r["budget"]


def test_quota_a_model_whose_spend_is_not_said_is_left_out(home, gw, monkeypatch):
    _use(gw(quota=dict(QUOTA, model_quota=[{"label": "Balanced", "budget_usd": 5}])), monkeypatch)
    assert SV.key_spend(force=True)["models"] == []
