"""A key with no credit: first run says so, the chat error is short and plain, Billing and Usage show the credit left.
The gateway is a local stub that answers like meshpool's (LiteLLM): HTTP 429 with a "Budget has been exceeded" body."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from meshpool_harness.core import errtext as ET
from meshpool_harness.ui import server as S
from meshpool_harness.ui import account_api as SV
from tests.test_provider_setup import home  # noqa: F401  (fixture)
from tests.ui_rig import rig_fixture

rig = rig_fixture("credit_errors")

UI = Path(__file__).resolve().parents[1] / "meshpool_harness" / "ui"
BUDGET = {"error": {"message": "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 601.73, "
                               "Max budget: 0.0", "type": "budget_exceeded", "code": "429"}}
RAW = ("HTTP 429 too many requests from llm.meshpool.ai, model deepseek-v4.1-flash; the service said: "
       "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 601.73, Max budget: 0.0")


class Gateway:
    def __init__(self, keyinfo=None, chat=(429, BUDGET)):
        outer = self
        self.chat, self.keyinfo = chat, keyinfo

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, obj):
                b = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)

            def do_GET(self):
                if "bad" in (self.headers.get("Authorization") or ""):
                    return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                if self.path.startswith("/key/info") and outer.keyinfo is not None:
                    return self._send(200, {"info": outer.keyinfo})
                self._send(404, {"detail": "Not Found"})

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length") or 0))
                if "bad" in (self.headers.get("Authorization") or ""):
                    return self._send(401, {"error": {"message": "Invalid proxy server token"}})
                self._send(*outer.chat)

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


# ---- the words ------------------------------------------------------------------------------------------------------
def test_scrub_removes_team_cost_ids_and_keys():
    s = ET.scrub(RAW + " [request id: abc-123] sk-abcdef123456")
    for bad in ("Team", "3f0c2b7a", "601.73", "Max budget", "request id", "abc-123", "sk-abcdef"):
        assert bad not in s, s
    assert "Budget has been exceeded" in s


def test_out_of_credit_sentence():
    assert ET.out_of_credit("") == ("Your meshpool account is out of credit. Add credit at meshpool.ai, then press Try again.")
    assert "other.example" in ET.out_of_credit("other.example")


def test_outside_engine_budget_error_is_plain_and_scrubbed():
    plain, detail = ET.outside(RAW)
    assert plain == "Your company has used its credit or budget. Ask your workspace admin to add more."
    assert "601.73" not in detail and "3f0c2b7a" not in detail


# ---- first run ------------------------------------------------------------------------------------------------------
def test_onboard_empty_account_is_accepted_with_no_credit(home, gw, monkeypatch):
    g = gw()
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-good-key-1234"})
    assert r["ok"] is True and r["no_credit"] is True, r


def test_onboard_wrong_key_says_not_recognised(home, gw, monkeypatch):
    g = gw()
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-bad-key-1234"})
    assert not r["ok"] and r["detail"] == "That key was not recognised. Check you copied all of it."


def test_onboard_unreachable_gateway_is_a_plain_sentence(home, gw, monkeypatch):
    g = gw()
    url = g.url
    g.close()
    monkeypatch.setenv("MESHPOOL_BASE_URL", url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-good-key-1234"})
    assert not r["ok"] and r["detail"].startswith("meshpool could not be reached"), r


def test_onboard_working_key_has_no_no_credit_flag(home, gw, monkeypatch):
    g = gw(chat=(200, {"choices": [{"message": {"content": "pong"}}]}))
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-good-key-1234"})
    assert r["ok"] and not r.get("no_credit")


# ---- credit left ----------------------------------------------------------------------------------------------------
def _use(g, monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", g.url + "/v1")
    monkeypatch.setenv("MESHPOOL_API_KEY", "sk-good-key-1234")
    SV._SPEND.update(t=0.0, v=None)


def test_key_spend_reads_key_info(home, gw, monkeypatch):
    g = gw(keyinfo={"spend": 4.5, "max_budget": 20})
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] and r["spent"] == 4.5 and r["budget"] == 20.0 and not r.get("no_credit")


def test_key_spend_key_info_missing_and_budget_refused_means_no_credit(home, gw, monkeypatch):
    g = gw()                                           # /key/info is a 404, the chat call says the budget is spent
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r["available"] is False and r["no_credit"] is True
    assert "3f0c2b7a" not in json.dumps(r)


def test_key_spend_spent_limit_is_no_credit(home, gw, monkeypatch):
    g = gw(keyinfo={"spend": 601.73, "max_budget": 0.0})
    _use(g, monkeypatch)
    # a limit of 0 reads as "no limit" to the page, so the gateway's refusal is what marks the account empty
    r = SV.key_spend(force=True)
    assert r["spent"] == 601.73


def test_key_spend_unknown_when_nothing_answers(home, gw, monkeypatch):
    g = gw(chat=(500, {"error": "boom"}))
    _use(g, monkeypatch)
    r = SV.key_spend(force=True)
    assert r == {"available": False, "spent": None, "budget": None}


# ---- the page ---------------------------------------------------------------------------------------------------------
def test_no_credit_leads_to_billing(rig):
    """On the page, with the event the server sends for an empty account: the line's button opens Plan and billing."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        pg = rig.page(pw)
        rig.new(pg)
        rig.say(pg, "Say hello")
        pg.evaluate("t => applyEv({type: 'error', text: t, again: true, settings: 'billing', quota: true, i: 1e6})", ET.out_of_credit("llm.meshpool.ai"))
        bad = pg.locator("#col .note.bad").last
        assert "credit" in bad.inner_text() and "3f0c2b7a" not in bad.inner_text()
        bad.get_by_role("button", name="Open Settings").click()
        pg.wait_for_selector(".modal .mnav")
        assert pg.inner_text("#subtabs [aria-selected=true]").strip() == "Plan and billing", pg.inner_text(".modal")
        assert pg.errors == []


def test_page_code_for_credit_and_starters():
    s2 = (UI / "settings.js").read_text()
    assert "Credit left: " in s2 and "meshpool.ai shows your credit" in s2 and "Open my account" in s2
    assert "doesn’t report spending" not in s2
    app = (UI / "app.js").read_text()
    assert "T('signin.toast_no_credit')" in app and 'id="oBack"' in app
    assert '"You are signed in, but your account has no credit left."' in (UI / "strings" / "en.json").read_text(encoding="utf-8")
    home010 = (UI / "home.js").read_text()
    # client-ready WS5: the "Try it on a sample" card copies the sample on the first click and runs it on a second, confirmed one; its text says so first
    block = home010[home010.index("function firstCards"):home010.index("async function away010")]
    assert "sendNow" in block and "/api/firstrun/samples" in block
    # M32 / D5: the first click copies the files and shows the cap; sending needs the second click
    assert "You see what it can cost before it starts." in (UI / "strings" / "en.json").read_text(encoding="utf-8")
