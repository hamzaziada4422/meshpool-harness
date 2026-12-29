"""One limit detector (errtext.limit_reached) and limit_words everywhere a spent limit shows up:
outside engines, picture generation, goal error classification, sign-in key check, and ACP failures."""
from __future__ import annotations

import http.server
import json
import threading
from types import SimpleNamespace

import pytest

from meshpool_harness.agent import goal as G
from meshpool_harness.agent import make_image as MI
from meshpool_harness.core import errtext as ET
from meshpool_harness.core import usage as U
from meshpool_harness.core.tools import ToolError
from meshpool_harness.harnesses import acp as ACP
from meshpool_harness.ui import server as S

SEAT_MSG = "Budget has been exceeded! Key=seat. You have used your monthly budget. Ask your workspace admin to raise it."
COMPANY_MSG = ("Budget has been exceeded! Team=workspace. Your company has used its available credit or budget. "
               "Ask your workspace admin to add more.")
MODEL_MONTH_MSG = "You have used this month's allowance for Balanced."
MONTHLY_ADMIN_MSG = "You have used your monthly allowance. Your admin can raise it."
WALLET_MSG = "Budget has been exceeded! Team=3f0c2b7a-9d1e-4c55-8a10-1b2c3d4e5f60 Current cost: 601.73, Max budget: 0.0"


class _StubServer:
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
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}"

    def close(self):
        self.srv.shutdown()


@pytest.fixture
def stub_http():
    made = []

    def mk(handler):
        s = _StubServer(handler)
        made.append(s)
        return s

    yield mk
    for s in made:
        s.close()


def _json_reply(code: int, payload: dict):
    def h(req):
        if req.command == "GET" and req.path.endswith("/models"):
            b = json.dumps({"detail": "Not Found"}).encode()
            req.send_response(404)
        else:
            b = json.dumps(payload).encode()
            req.send_response(code)
        req.send_header("Content-Type", "application/json")
        req.send_header("Content-Length", str(len(b)))
        req.end_headers()
        req.wfile.write(b)
    return h


# ---------------------------------------------------------------------------------------- errtext.limit_reached
@pytest.mark.parametrize("text", [
    SEAT_MSG,
    COMPANY_MSG,
    MODEL_MONTH_MSG,
    MONTHLY_ADMIN_MSG,
    json.dumps({"error": {"message": MODEL_MONTH_MSG, "code": "monthly_allowance_exceeded", "type": "insufficient_quota"}}),
    json.dumps({"error": {"message": "", "code": "monthly_allowance_exceeded", "type": "insufficient_quota"}}),
    "HTTP 402",
    "HTTP 402: Payment Required",
    "unexpected status 402 Payment Required",
    "insufficient_quota",
    "budget_exceeded",
    "out of credit",
    "insufficient credit",
    "insufficient balance",
    "insufficient funds",
])
def test_limit_reached_recognises_service_sentences_and_codes(text):
    assert ET.limit_reached(text) is True, text


@pytest.mark.parametrize("raw,host", [
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": SEAT_MSG}}), ""),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": SEAT_MSG}}), "api.example.com"),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": COMPANY_MSG}}), ""),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": COMPANY_MSG}}), "api.example.com"),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": MODEL_MONTH_MSG, "code": "monthly_allowance_exceeded"}}), ""),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": MODEL_MONTH_MSG}}), "api.example.com"),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": "", "code": "monthly_allowance_exceeded"}}), ""),
    ("QUOTA: HTTP 429: " + json.dumps({"error": {"message": MONTHLY_ADMIN_MSG}}), ""),
    ("QUOTA: HTTP 402: " + json.dumps({"error": {"message": WALLET_MSG}}), ""),
    ("QUOTA: HTTP 402: " + json.dumps({"error": {"message": WALLET_MSG}}), "api.example.com"),
])
def test_limit_reached_matches_every_limit_words_and_out_of_credit_output(raw, host):
    assert ET.limit_reached(ET.limit_words(raw, host)) is True
    assert ET.limit_reached(ET.out_of_credit(host)) is True


@pytest.mark.parametrize("text", [
    "",
    None,
    "Rate limit reached",
    "HTTP 429: Rate limit reached",
    "HTTP 429: too many requests",
    "Too many requests, try again in 20 s",
    "Rate limit reached for gpt-5 on tokens per min (TPM): Limit 30000",
    "The model is busy right now (rate limited).",
    "The model service is limiting requests right now. Wait a minute, then send your message again.",
    "HTTP 400: thinking budget exceeded for this request",
    str(U.BudgetExceeded("t1", 2.0, 2.0)),
    str(U.BudgetExceeded("t1", 2.0, 1.5, 0.8)),
    "Spending limit reached for this task",
    "HTTP 401: Invalid API key",
    "HTTP 500: Internal Server Error",
    "HTTP 429: Quota exceeded for quota metric 'requests' and limit 'requests per minute'",
    "OSError: [Errno 122] Disk quota exceeded: '/home/x/report.xlsx'",
    "There is no credit card on file.",
    "This account has no seat in a workspace. Ask your workspace admin to add you.",
    "Your workspace does not allow keys for the app. Ask your workspace admin to turn them on.",
    ET.MODEL_DENIED, ET.SIGNIN_ENDED, ET.KEY_REJECTED,
])
def test_limit_reached_rejects_rate_limits_and_task_spending_limits(text):
    assert ET.limit_reached(text) is False, text


# ---------------------------------------------------------------------------------------- errtext.outside
@pytest.mark.parametrize("raw,want,forbid", [
    ('unexpected status 429 Too Many Requests: ' + json.dumps({"error": {"message": MODEL_MONTH_MSG,
     "code": "monthly_allowance_exceeded", "type": "insufficient_quota"}}) + ', url: https://llm.meshpool.ai/v1/responses',
     "You have used this month's allowance for Balanced. Switch to another model",
     ("limiting requests", "Add credit", "https://", "unexpected status")),
    ('unexpected status 429 Too Many Requests: ' + json.dumps({"error": {"message": SEAT_MSG + " Current cost: 50.0, Max budget: 50.0"}})
     + ', url: https://llm.meshpool.ai/v1/responses',
     "The spending limit set for you is reached. Ask your workspace admin to raise it.",
     ("Add credit", "limiting requests", "50.0")),
    ('unexpected status 429 Too Many Requests: ' + json.dumps({"error": {"message": COMPANY_MSG}})
     + ', url: https://llm.meshpool.ai/v1/responses',
     "Your company has used its credit or budget. Ask your workspace admin to add more",
     ("limiting requests", "https://")),
    ("HTTP 402: Payment Required",
     ET.out_of_credit(),
     ("limiting requests",)),
])
def test_outside_uses_limit_words_and_scrubs_details(raw, want, forbid):
    plain, detail = ET.outside(raw)
    assert want in plain, plain
    for bad in forbid:
        assert bad not in plain, plain
    assert "50.0" not in detail


def test_outside_keeps_rate_limit_as_rate_limit():
    raw = "unexpected status 429 Too Many Requests: Rate limit reached, try again in 20 s, url: https://llm.meshpool.ai/v1/responses"
    plain, _ = ET.outside(raw)
    assert "limiting requests" in plain and not ET.limit_reached(plain)


# ---------------------------------------------------------------------------------------- make_image
def _fake_agent(tmp_path):
    return SimpleNamespace(
        ws=SimpleNamespace(root=str(tmp_path)),
        _turn_no=1,
        _wait=lambda fn, *a, **k: fn(*a, **k),
        _src=lambda: "chat",
        _status=lambda s: None,
    )


@pytest.mark.parametrize("status,payload,want,forbid,why_key", [
    (429, {"error": {"message": MODEL_MONTH_MSG, "code": "monthly_allowance_exceeded", "type": "insufficient_quota"}},
     "You have used this month's allowance for Balanced. Switch to another model", ("busy", "Add credit"), "pic.no_account"),
    (429, {"error": {"message": SEAT_MSG}},
     "The spending limit set for you is reached. Ask your workspace admin to raise it.", ("busy", "Add credit"), "pic.no_account"),
    (429, {"error": {"message": COMPANY_MSG}},
     "Your company has used its credit or budget. Ask your workspace admin to add more", ("busy",), "pic.no_account"),
    (429, {"error": {"message": MONTHLY_ADMIN_MSG}},
     "The spending limit set for you is reached. Ask your workspace admin to raise it.", ("busy", "Add credit"), "pic.no_account"),
    (402, {"error": {"message": "Out of credit"}},
     ", then ask again.", ("Try again", "busy"), "pic.no_account"),
    (429, {"error": {"message": "Rate limit reached. Try again in 20 s."}},
     "Try again in a minute.", ("workspace admin", "Switch to another model"), "pic.no_busy"),
])
def test_make_image_run_reports_each_limit_and_keeps_rate_limit(tmp_path, stub_http, status, payload, want, forbid, why_key):
    srv = stub_http(_json_reply(status, payload))
    agent = _fake_agent(tmp_path)
    job = {"prompt": "a fox", "src": None, "models": ["gpt-image-1"], "base": srv.url + "/v1",
           "key": "sk-test-example", "want": 1, "n": 1, "size": "", "background": "", "same": ("a fox", "", "", ""), "name": ""}
    with pytest.raises(ToolError) as exc:
        MI.run(agent, job)
    msg = str(exc.value)
    assert want in msg, msg
    for bad in forbid:
        assert bad not in msg, msg
    assert agent._pictures["why"][0] == why_key


def test_make_image_why_for_meshpool_host_keeps_then_ask_again():
    msg = MI._why(402, {"error": {"message": "Out of credit"}}, "https://llm.meshpool.ai/v1")
    assert msg == "Your meshpool account is out of credit. Add credit at meshpool.ai, then ask again."


# ---------------------------------------------------------------------------------------- goal.error_kind
@pytest.mark.parametrize("text", [
    MODEL_MONTH_MSG + " Switch to another model to go on, or wait until next month.",
    ET.limit_words("QUOTA: HTTP 429: " + json.dumps({"error": {"message": MODEL_MONTH_MSG}}), ""),
    ET.limit_words("QUOTA: HTTP 429: " + json.dumps({"error": {"message": SEAT_MSG}}), ""),
    ET.limit_words("QUOTA: HTTP 429: " + json.dumps({"error": {"message": COMPANY_MSG}}), ""),
    ET.limit_words("QUOTA: HTTP 429: " + json.dumps({"error": {"message": MONTHLY_ADMIN_MSG}}), ""),
    ET.out_of_credit(""),
    ET.out_of_credit("api.example.com"),
    SEAT_MSG,
    COMPANY_MSG,
    "HTTP 402: Payment Required",
])
def test_goal_error_kind_returns_quota_for_all_limits(text):
    assert G.error_kind(text) == "quota", text


@pytest.mark.parametrize("text", [
    str(U.BudgetExceeded("task-1", 2.0, 2.0)),
    str(U.BudgetExceeded("task-1", 2.0, 1.5, 0.7)),
    str(U.BudgetExceeded("task-1", 2.0, 2.0)) + " Raise the limit in Settings or send a message to continue.",
    "Spending limit reached for this task",
])
def test_goal_error_kind_keeps_task_spending_limit_as_budget(text):
    assert G.error_kind(text) == "budget", text


@pytest.mark.parametrize("text", [
    "HTTP 429: Rate limit reached",
    "Too many requests, try again in 20 s",
])
def test_goal_error_kind_keeps_plain_rate_limit_as_net(text):
    assert G.error_kind(text) == "net", text


# ---------------------------------------------------------------------------------------- ui.server sign-in / key check
@pytest.mark.parametrize("payload,want,forbid", [
    ({"error": {"message": SEAT_MSG}}, "workspace admin", ("Add credit",)),
    ({"error": {"message": MONTHLY_ADMIN_MSG}}, "workspace admin", ("Add credit",)),
    ({"error": {"message": COMPANY_MSG}}, "company has used its credit or budget", ()),
    ({"error": {"message": MODEL_MONTH_MSG, "code": "monthly_allowance_exceeded", "type": "insufficient_quota"}},
     "You have used this month's allowance for Balanced.", ("Add credit", "rate limited")),
])
def test_onboard_and_test_connection_accept_reached_limits_with_limit_words(tmp_path, monkeypatch, stub_http, payload, want, forbid):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    srv = stub_http(_json_reply(429, payload))
    monkeypatch.setenv("MESHPOOL_BASE_URL", srv.url + "/v1")

    tc = S.test_connection({"MESHPOOL_API_KEY": "sk-test-example", "MESHPOOL_BASE_URL": srv.url + "/v1", "MH_MODEL": "m"}, fresh=True)
    credit_gone = True if want.startswith("company") else None       # credit helps with neither one model's month nor a person's own limit
    assert tc["ok"] is True and tc.get("no_credit") is credit_gone, tc
    assert want in tc["detail"], tc["detail"]
    for bad in forbid:
        assert bad not in tc["detail"], tc["detail"]

    r = S.onboard({"provider": "meshpool", "key": "sk-test-example"})
    assert r["ok"] is True and r.get("no_credit") is credit_gone, r


def test_onboard_plain_rate_limit_is_not_no_credit(tmp_path, monkeypatch, stub_http):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "mh" / "meshpool.config"))
    (tmp_path / "mh").mkdir()
    srv = stub_http(_json_reply(429, {"error": {"message": "Rate limit reached. Try again in 20 s."}}))
    monkeypatch.setenv("MESHPOOL_BASE_URL", srv.url + "/v1")
    r = S.onboard({"provider": "meshpool", "key": "sk-test-example"})
    assert r["ok"] is True and not r.get("no_credit"), r


# ---------------------------------------------------------------------------------------- harnesses.acp
@pytest.mark.parametrize("code,body,want,forbid", [
    ("429", SEAT_MSG, "The spending limit set for you is reached. Ask your workspace admin to raise it.", ("Add credit",)),
    ("429", COMPANY_MSG, "Your company has used its credit or budget. Ask your workspace admin to add more", ()),
    ("429", MODEL_MONTH_MSG, "You have used this month's allowance for Balanced. Switch to another model", ("Add credit",)),
    ("429", MONTHLY_ADMIN_MSG, "The spending limit set for you is reached. Ask your workspace admin to raise it.", ("Add credit",)),
    ("402", "Payment Required", ET.out_of_credit(), ()),
])
def test_acp_engine_failure_uses_limit_words_and_keeps_stopped_and_files_kept(tmp_path, monkeypatch, code, body, want, forbid):
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at = ACP._engine_log_size(m)
    with open(log, "a", encoding="utf-8") as f:
        f.write(f"2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. HTTP {code}: {body} | provider=custom model=m\n")
    msg = ACP._engine_model_failure(m, at, "s1")
    assert "stopped before it finished" in msg and "files made so far are kept" in msg, msg
    assert want in msg, msg
    for bad in forbid:
        assert bad not in msg, msg


def test_acp_engine_failure_plain_rate_limit_is_not_treated_as_spent_limit(tmp_path, monkeypatch):
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at = ACP._engine_log_size(m)
    with open(log, "a", encoding="utf-8") as f:
        f.write("2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. HTTP 429: Rate limit reached, try again in 20 s | provider=custom model=m\n")
    msg = ACP._engine_model_failure(m, at, "s1")
    assert "The model service failed (429)" in msg and "files made so far are kept" in msg, msg


def test_a_person_with_no_seat_is_not_taken_for_one_without_credit():
    assert S._no_credit({"status": 403, "detail": "This account has no seat in a workspace. Ask your workspace admin to add you."}) is False
