"""The one sentence the chat shows for a spent limit: whose limit it is, what to do next, and nothing the person should not see."""
from __future__ import annotations

import http.server
import json
import os
import threading

import pytest

from meshpool_harness.agent import core
from meshpool_harness.agent.core import Agent
from meshpool_harness.core import errtext as ET

KEY = "sk-testkey-12345678abcd"
CUSTOM_KEY = "mp-live-token-9876543210"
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
        b = payload.encode("utf-8") if isinstance(payload, str) else json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)
    return h


def turn(env, base, monkeypatch) -> str:
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    monkeypatch.setenv("MH_STREAM", "0")
    a = Agent(str(env), mode="auto")
    ev: list = []
    a.emit = ev.append
    a.send("hi")
    errs = [e["text"] for e in ev if e.get("type") == "error"]
    assert len(errs) == 1, ev
    return errs[0]


def test_a_key_the_service_repeats_is_not_shown(env, srv, monkeypatch):
    monkeypatch.setenv("MESHPOOL_API_KEY", CUSTOM_KEY)
    payload = {"error": {"message": f"You have used this month's allowance for Balanced ({CUSTOM_KEY}).",
                         "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert CUSTOM_KEY not in text, text


def test_dollar_figures_and_key_ids_are_not_shown(env, srv, monkeypatch):
    payload = {"error": {"message": "You have used this month's allowance for Balanced. "
                                    "Current cost: $601.73, Max budget: $50.00, Key=seat1.",
                         "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    for bad in ("$601.73", "601.73", "$50.00", "Key=seat1"):
        assert bad not in text, text


@pytest.mark.parametrize("msg", [
    "Budget has been exceeded! Ask your workspace admin to raise it. You can still use Small; it is free.",
    "Budget has been exceeded! Feel free to ask your workspace admin to raise it.",
])
def test_a_seat_limit_keeps_the_free_model_hint(env, srv, monkeypatch, msg):
    s = srv(body(429, {"error": {"message": msg, "type": "budget_exceeded"}}))
    text = turn(env, s.base, monkeypatch)
    assert text.endswith(FREE), text


def test_your_allowance_for_one_model_says_switch_model(env, srv, monkeypatch):
    payload = {"error": {"message": "You have used your monthly allowance for Balanced.",
                         "type": "monthly_allowance_exceeded", "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert "Switch to another model to go on, or wait until next month." in text, text
    assert "workspace admin" not in text.lower(), text


def test_a_personal_budget_does_not_name_an_admin(env, srv, monkeypatch):
    monkeypatch.setenv("MH_PROVIDER", "openai")
    payload = {"error": {"message": "Budget has been exceeded! You have used your monthly budget. Add credit to continue.",
                         "type": "budget_exceeded"}}
    s = srv(body(429, payload))
    text = turn(env, s.base, monkeypatch)
    assert text == ET.out_of_credit(s.host), text


def test_a_help_link_does_not_decide_the_sentence(env, srv, monkeypatch):
    payload = {"error": {"message": "Insufficient credits.", "code": "insufficient_credits",
                         "docs_url": "https://docs.example.com/errors/monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert text == MESH_WALLET, text


def test_a_hidden_comment_does_not_decide_the_sentence(env, srv, monkeypatch):
    page = "<html><head><title>402 Payment Required</title></head><body><!-- ask the admin -->Payment required</body></html>"
    s = srv(body(402, page, "text/html"))
    text = turn(env, s.base, monkeypatch)
    assert text == MESH_WALLET, text


def test_a_limit_inside_a_200_reply_reads_the_same(env, srv, monkeypatch):
    payload = {"error": {"message": "Budget has been exceeded! You have used this month's allowance for Balanced.",
                         "code": "monthly_allowance_exceeded"}}
    s = srv(body(200, payload))
    text = turn(env, s.base, monkeypatch)
    assert "without a model reply" not in text and "no usable reply" not in text, text


def test_a_message_of_figures_only_still_gives_a_sentence(env, srv, monkeypatch):
    payload = {"error": {"message": "Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 10.0, Max budget: 10.0",
                         "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert not text.startswith((" ", ".")), text
    assert "This month's allowance" in text, text


def test_an_organization_admin_is_an_admin(env, srv, monkeypatch):
    s = srv(body(429, {"error": {
        "message": "Budget has been exceeded! Ask your organization admin to raise it.",
        "type": "budget_exceeded",
    }}))
    text = turn(env, s.base, monkeypatch)
    assert "workspace admin" in text.lower() and "Add credit" not in text, text


def test_which_hosts_are_meshpool():
    admin_raw = "QUOTA: HTTP 429: " + json.dumps({
        "error": {"message": "Budget has been exceeded! Ask your workspace admin to raise it."}})
    wallet_raw = "QUOTA: HTTP 402: {}"

    spoofed = ET.limit_words(admin_raw, "notmeshpool.ai")
    assert FREE not in spoofed, spoofed

    with_port = ET.limit_words(admin_raw, "llm.meshpool.ai:443")
    assert with_port.endswith(FREE), with_port

    upper = ET.limit_words(wallet_raw, "LLM.MESHPOOL.AI")
    assert upper == MESH_WALLET, upper


def test_a_host_that_is_no_text_still_gives_a_sentence():
    got = ET.limit_words("QUOTA: HTTP 402: unreadable", 123)
    assert isinstance(got, str) and "out of credit" in got, got


def test_arabic_monthly_allowance_preserved(env, srv, monkeypatch):
    payload = {"error": {"message": "تم استهلاك حصة هذا الشهر لنموذج متوازن.", "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert "تم استهلاك حصة هذا الشهر لنموذج متوازن." in text
    assert "Switch to another model to go on, or wait until next month." in text
    assert text.endswith(FREE)


def test_windows_crlf_and_user_path_redacted(env, srv, monkeypatch):
    payload = {"error": {
        "message": "You have used this month's\r\nallowance for Balanced while reading C:\\Users\\worker\\report.xlsx",
        "code": "monthly_allowance_exceeded",
    }}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert "\r" not in text and "\n" not in text
    assert "worker" not in text
    assert "Switch to another model to go on, or wait until next month." in text


def test_null_nested_json_and_old_openai_shape_hold():
    for raw in (
        'QUOTA: HTTP 429: {"error": null}',
        'QUOTA: HTTP 429: {"error": {"message": null, "metadata": null}}',
        'QUOTA: HTTP 429: {"detail": [null, {"msg": null}]}',
        'QUOTA: HTTP 429: {"error": {"message": "You exceeded your current quota, please check your plan and billing details.", "type": "insufficient_quota"}}',
    ):
        assert ET.limit_words(raw, "api.example.com") == ET.out_of_credit("api.example.com"), raw


def test_two_chats_and_repeat_call_keep_independent_sentences(env, srv, monkeypatch):
    s_admin = srv(body(429, {"error": {"message": "Budget has been exceeded! Ask your workspace admin to raise it."}}))
    s_month = srv(body(402, {"error": {"message": "You have used this month's allowance for Balanced.",
                                       "code": "monthly_allowance_exceeded"}}))
    s_wallet = srv(body(429, {"error": {"message": "Budget has been exceeded! Current cost: 10.0, Max budget: 0.0"}}))

    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setenv("MESHPOOL_BASE_URL", s_admin.base)
    chat1 = Agent(str(env), mode="auto")
    ev1: list = []
    chat1.emit = ev1.append
    chat1.send("first")

    monkeypatch.setenv("MESHPOOL_BASE_URL", s_month.base)
    chat2 = Agent(str(env), mode="auto")
    ev2: list = []
    chat2.emit = ev2.append
    chat2.send("second")

    monkeypatch.setenv("MESHPOOL_BASE_URL", s_wallet.base)
    chat1.send("again")

    errs1 = [e["text"] for e in ev1 if e.get("type") == "error"]
    errs2 = [e["text"] for e in ev2 if e.get("type") == "error"]
    assert len(errs1) == 2 and len(errs2) == 1
    assert "workspace admin" in errs1[0].lower()
    assert "Switch to another model" in errs2[0]
    assert errs1[1] == MESH_WALLET


def test_monthly_allowance_scrubs_uuid_and_bare_cost_figures(env, srv, monkeypatch):
    payload = {"error": {"message": "You have used this month's allowance for Balanced. "
                                    "Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 12.5, Max budget: 10.0",
                         "code": "monthly_allowance_exceeded"}}
    s = srv(body(402, payload))
    text = turn(env, s.base, monkeypatch)
    assert "You have used this month's allowance for Balanced." in text
    for bad in ("3f0c2b7a", "12.5", "Max budget"):
        assert bad not in text, text


def test_a_currency_after_the_figure_goes_too():
    raw = "QUOTA: HTTP 402: " + json.dumps({"error": {"message": "You have used this month's allowance for Balanced. "
                                                      "Current cost: USD 12.50, Max budget: 10 USD."}})
    assert ET.limit_words(raw, "api.example.com") == ("You have used this month's allowance for Balanced. Switch to another model "
                                                      "to go on, or wait until next month.")


def test_a_page_cut_inside_a_link_shows_no_tag():
    page = "<html><body>Your monthly allowance for Balanced is used. <a href='https://a.example/free'>help</a></body></html>"
    got = ET.limit_words("QUOTA: HTTP 402: " + page, "api.example.com")
    assert got.startswith("Your monthly allowance for Balanced is used.") and "<" not in got and "href" not in got, got
