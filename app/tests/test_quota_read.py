"""Settings spend comes from the free quota read when the service has it. A 401 or 404 on that path means the
read is not there yet, never that the key is bad. The key never comes back in the result."""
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
    """A loopback stand-in for meshpool: records every path, answers quota / key-info / chat as the test asks."""

    def __init__(self, quota=None, quota_code=200, keyinfo=None, chat_headers=None, chat_code=200):
        outer = self
        self.quota, self.quota_code = quota, quota_code
        self.keyinfo, self.chat_headers, self.chat_code = keyinfo, chat_headers or {}, chat_code
        self.seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj, headers=None):
                b = json.dumps(obj).encode() if not isinstance(obj, (bytes, bytearray)) else obj
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                for k, v in (headers or {}).items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                outer.seen.append(("GET", self.path, self.headers.get("Authorization") or ""))
                path = self.path.split("?")[0]
                if path.endswith("/usage/quota"):
                    if outer.quota is None:
                        return self._send(outer.quota_code, {"detail": "Not Found"})
                    return self._send(outer.quota_code, outer.quota)
                if path.startswith("/key/info") and outer.keyinfo is not None:
                    return self._send(200, {"info": outer.keyinfo})
                self._send(404, {"detail": "Not Found"})

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                outer.seen.append(("POST", self.path, self.headers.get("Authorization") or ""))
                if outer.chat_code != 200:
                    return self._send(outer.chat_code, {"error": {"message": "no"}})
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


def test_key_spend_reads_quota_first(home, gw, monkeypatch):
    g = gw(quota=QUOTA, keyinfo={"spend": 99, "max_budget": 1})
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True
    assert r["spent"] == 1.25 and r["budget"] == 20.0
    assert r["source"] == "quota" and r["state"] == "ok" and r["message"] == ""
    assert r["wallet"] == 12.5
    assert r["models"] == [{"label": "Balanced", "spent": 1.0, "budget": 5.0}]
    assert KEY not in json.dumps(r)
    assert [p for m, p, a in g.seen] == ["/v1/usage/quota"]
    assert all(KEY in a for m, p, a in g.seen)


def test_quota_uses_month_when_the_seat_says_nothing(home, gw, monkeypatch):
    q = dict(QUOTA, seat_month_to_date_usd=None, seat_monthly_budget_usd=None)
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["spent"] == 3.1 and r["budget"] == 100.0
    assert r["source"] == "quota"


def test_quota_spent_zero_is_a_real_figure(home, gw, monkeypatch):
    q = dict(QUOTA, seat_month_to_date_usd=0, month_to_date_usd="9")
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["spent"] == 0.0


def test_quota_amounts_may_be_strings_numbers_or_null(home, gw, monkeypatch):
    q = dict(QUOTA, seat_month_to_date_usd=1.25, seat_monthly_budget_usd=20,
             wallet_balance_usd=12.5, month_to_date_usd=None)
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["spent"] == 1.25 and r["budget"] == 20.0 and r["wallet"] == 12.5


def test_quota_no_budget_anywhere_leaves_budget_empty(home, gw, monkeypatch):
    q = dict(QUOTA, seat_monthly_budget_usd=None, monthly_budget_usd=None)
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["budget"] is None


def test_quota_no_credit_when_the_shown_limit_is_reached(home, gw, monkeypatch):
    q = dict(QUOTA, seat_month_to_date_usd="20", seat_monthly_budget_usd="20")
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["no_credit"] is True


def test_quota_no_credit_when_wallet_is_empty_and_there_is_no_limit(home, gw, monkeypatch):
    q = dict(QUOTA, seat_monthly_budget_usd=None, monthly_budget_usd=None, wallet_balance_usd="0")
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["budget"] is None and r["no_credit"] is True


def test_quota_unknown_state_alone_is_not_no_credit(home, gw, monkeypatch):
    q = dict(QUOTA, state="mystery", seat_month_to_date_usd="1", seat_monthly_budget_usd="20",
             wallet_balance_usd="12.50")
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["state"] == "mystery" and not r.get("no_credit")


def test_quota_401_is_not_there_yet_and_falls_back(home, gw, monkeypatch):
    g = gw(quota=QUOTA, quota_code=401, keyinfo={"spend": 4.5, "max_budget": 20})
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["spent"] == 4.5 and r["budget"] == 20.0
    assert r.get("source") == "key"
    assert any(p.endswith("/usage/quota") for m, p, a in g.seen)
    assert any(p.startswith("/key/info") for m, p, a in g.seen)


def test_quota_404_falls_back_to_headers(home, gw, monkeypatch):
    g = gw(quota=None, quota_code=404,
           chat_headers={"x-litellm-key-spend": "3.5", "x-litellm-key-max-budget": "20"})
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is True and r["spent"] == 3.5 and r["budget"] == 20.0
    assert r.get("source") == "headers"


def test_quota_wrong_object_falls_back(home, gw, monkeypatch):
    g = gw(quota={"object": "something.else", "month_to_date_usd": "9"},
           keyinfo={"spend": 4.5, "max_budget": 20})
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["spent"] == 4.5 and r.get("source") == "key"


def test_quota_success_makes_no_paid_call(home, gw, monkeypatch):
    g = gw(quota=QUOTA, keyinfo={"spend": 99, "max_budget": 1},
           chat_headers={"x-litellm-key-spend": "8", "x-litellm-key-max-budget": "9"})
    _use(g, monkeypatch)
    SV.key_spend(force=True)
    assert not any(m == "POST" for m, p, a in g.seen)
    assert not any(p.startswith("/key/info") for m, p, a in g.seen)


def test_custom_provider_is_not_asked_for_quota(home, monkeypatch):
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
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.example.com/v1")
    monkeypatch.setattr("meshpool_harness.core.endpoint.urlopen", fake)
    SV._SPEND.update(t=0.0, v=None)
    r = SV.key_spend(force=True)
    assert not any("/usage/quota" in u for u in seen)
    assert r["available"] is True and KEY not in json.dumps(r)


def test_quota_cache_holds_for_a_minute(home, gw, monkeypatch):
    g = gw(quota=QUOTA)
    _use(g, monkeypatch)
    first = SV.key_spend(force=True)
    n = len(g.seen)
    second = SV.key_spend()
    assert second == first and len(g.seen) == n


def test_quota_message_is_text(home, gw, monkeypatch):
    q = dict(QUOTA, message=None)
    g = gw(quota=q)
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["message"] == ""


def test_a_persons_spend_is_never_shown_against_the_companys_limit(home, gw, monkeypatch):
    g = gw(quota=dict(QUOTA, seat_monthly_budget_usd=None, month_to_date_usd="99", monthly_budget_usd="100"))
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["spent"] == 1.25 and r["budget"] is None and not r.get("no_credit")


@pytest.mark.parametrize("change", [
    {"month_to_date_usd": "100"},                                       # the company's own limit is reached
    {"state": "EXHAUSTED_TENANT", "wallet_balance_usd": "0"},           # the company's prepaid credit is used up
    {"state": "EXHAUSTED_SEAT"},
])
def test_a_person_with_allowance_left_is_told_when_the_company_has_none(home, gw, monkeypatch, change):
    g = gw(quota=dict(QUOTA, billing_mode="PREPAID", **change))
    _use(g, monkeypatch)
    assert SV.key_spend(force=True)["no_credit"] is True


def test_a_company_billed_afterwards_with_no_balance_is_not_out_of_credit(home, gw, monkeypatch):
    g = gw(quota=dict(QUOTA, billing_mode="POSTPAID", wallet_balance_usd="0", seat_monthly_budget_usd=None))
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["wallet"] is None and not r.get("no_credit")


def test_one_spent_model_is_not_an_empty_account(home, gw, monkeypatch):
    g = gw(quota=dict(QUOTA, state="EXHAUSTED_MODEL", message="You have used this month's allowance for Balanced."))
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert not r.get("no_credit") and r["message"].startswith("You have used")
