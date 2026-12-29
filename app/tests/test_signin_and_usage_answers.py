"""Answers of the service that sign-in, the chat, the credit line and the usage page must read the right way."""
from __future__ import annotations

import io
import json
import time

import pytest

from meshpool_harness import config as C
from meshpool_harness import providers as PV
from meshpool_harness import transcribe as TR
from meshpool_harness.core import errtext as ET
from meshpool_harness.core import usage as U
from meshpool_harness.core import wire as W
from meshpool_harness.core.client import classify_error
from meshpool_harness.ui import account_api as AA
from meshpool_harness.ui import server as S
from tests.test_provider_setup import home  # noqa: F401  (fixture)
from tests.test_quota_screen import _show
from tests.test_signin_check_answers import KEY, _use, sgw  # noqa: F401  (fixture)

OLD = "sk-old-saved-key-12345"
SEAT = "You have used your monthly allowance. Your admin can raise it."
OFF = (403, {"error": {"message": "API keys are disabled for this workspace.", "code": "api_keys_disabled"}})


@pytest.mark.parametrize("listed", [OFF, (403, {"error": {"message": "Account suspended"}})])
def test_a_key_the_list_refuses_never_replaces_a_working_one(home, sgw, monkeypatch, listed):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[listed], chat_replies=[(503, {"error": {"message": "down"}})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is False and r["status"] == 403 and r["detail"], r
    assert C.read()["MESHPOOL_API_KEY"] == OLD


def test_a_model_that_is_off_still_keeps_the_key_when_the_list_is_closed(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(403, {"error": {"message": "This list is not open to you."}})],
            chat_replies=[(403, {"error": {"message": "This model is not enabled for you.", "code": "model_not_enabled"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert C.read()["MESHPOOL_API_KEY"] == KEY


def test_a_list_row_that_repeats_the_key_is_not_a_model(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": KEY}, {"id": "other-model"}]})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert C.read()["MH_MODEL"] == "other-model"


def test_the_second_free_list_is_read_before_a_chat_is_paid_for(home, monkeypatch):  # noqa: F811
    from meshpool_harness import provider_setup as PS
    asked = []

    def get(url, headers, timeout=15.0, body=None):
        asked.append((url, body is not None))
        if url.endswith("/v1/models"):
            return 200, {"data": [{"id": PV.DEFAULT_MODEL}]}, ""
        return 200, None, ""                       # a web page
    monkeypatch.setattr(PS, "_get", get)
    r, used = S._meshpool_key_list("http://127.0.0.1:9", KEY)
    assert r["ok"] and used.endswith("/v1") and not any(paid for _u, paid in asked), asked


@pytest.mark.parametrize("words, empty", [
    (SEAT, False), ("Budget has been exceeded! Ask your workspace admin to raise it.", False),
    ("Your company has used its available credit.", True), ("Insufficient credits.", True)])
def test_a_persons_own_limit_is_not_an_empty_account_at_sign_in(home, sgw, monkeypatch, words, empty):  # noqa: F811
    g = sgw(models_replies=[(503, {"error": {"message": "down"}})],
            chat_replies=[(429, {"error": {"message": words, "type": "budget_exceeded"}})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is True and bool(r.get("no_credit")) is empty, r


@pytest.mark.parametrize("words", [SEAT, "You have used your monthly budget."])
def test_a_persons_used_up_month_is_not_waited_for(words):
    assert classify_error("meshpool HTTP 429: " + words) == "quota"
    assert classify_error("meshpool HTTP 503: " + words) != "quota"


def test_a_help_link_does_not_make_a_rate_limit_a_spent_allowance():
    raw = "meshpool HTTP 429: " + json.dumps({"error": {
        "message": "Too many requests", "code": "rate_limit_exceeded",
        "help_url": "https://docs.example.com/errors/monthly_allowance_exceeded"}})
    assert classify_error(raw) == "rate_limit" and not ET.limit_reached(raw)


def _stream(err: dict) -> str:
    with pytest.raises(RuntimeError) as e:
        W.sse_to_chat([b"data: " + json.dumps({"error": err}).encode() + b"\n", b"\n"])
    return str(e.value)


def test_a_streamed_limit_with_a_number_as_code_is_still_a_spent_allowance():
    text = _stream({"code": 429, "type": "monthly_allowance_exceeded", "message": "Limit reached"})
    assert classify_error(text) == "quota", text
    shown = ET.limit_words("QUOTA: " + text)
    assert shown.startswith("Limit reached. Switch to another model") and "monthly_allowance" not in shown, shown
    text = _stream({"code": 429, "type": "rate_limit_error", "message": "Slow down"})
    assert classify_error(text) == "rate_limit" and "rate_limit_error" not in text, text


def test_a_detail_with_a_number_as_place_is_still_read():
    assert ET.said({"error": "request_failed", "detail": [{"msg": "Not available", "loc": 42}]}) == "42: Not available"


def _quota(monkeypatch, **data) -> dict:
    class R(io.BytesIO):
        headers: dict = {}
    from meshpool_harness.core import endpoint as EP
    monkeypatch.setattr(EP, "urlopen", lambda *a, **k: R(json.dumps({"object": "meshpool.quota", **data}).encode()))
    return AA._read_quota("https://llm.meshpool.ai/v1", KEY)


def test_credit_left_is_never_more_than_the_company_has_left(monkeypatch):
    q = _quota(monkeypatch, state="OK", seat_month_to_date_usd=10, seat_monthly_budget_usd=100, month_to_date_usd=99,
               monthly_budget_usd=100, wallet_balance_usd=100)
    only = _quota(monkeypatch, state="OK", seat_month_to_date_usd=10, month_to_date_usd=99, monthly_budget_usd=100)
    seat = _quota(monkeypatch, state="OK", seat_month_to_date_usd=10, seat_monthly_budget_usd=100)
    got = [x["left"]["line"] for x in _show([{"key": q}, {"key": only}, {"key": seat}])]
    assert got == ["Credit left: $1.00", "Credit left: $1.00", "Credit left: $90.00"], got


def test_one_reading_of_the_total_does_not_say_what_a_day_cost():
    day = time.mktime((2026, 11, 29, 12, 0, 0, 0, 0, -1))
    one = {"ts": day, "key_id": "a", "key_spend": 10.0}
    assert U.key_cost_by_day([one]) == {}
    assert U.key_cost_by_day([one, {**one, "ts": day + 60}]) == {"2026-11-29": 0.0}
    assert U.key_cost_by_day([one, {**one, "ts": day + 86400, "key_spend": 12.0}]) == {"2026-11-30": 2.0}


def test_a_billed_day_says_that_it_is_a_utc_day(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    now = time.time()
    monkeypatch.setattr(U, "read_records", lambda *a, **k: [{"ts": now, "model": "m", "in": 1, "out": 1}])
    monkeypatch.setattr(PV, "key", lambda: KEY)
    monkeypatch.setattr(PV, "key_base", lambda: "https://llm.meshpool.ai/v1")
    day = time.strftime("%Y-%m-%d", time.localtime(now))
    AA._DAILY.update(t=0.0, v=None, k=None)
    monkeypatch.setattr(AA, "_read_daily", lambda b, k: {day: 0.5})
    row = next(r for r in AA.usage_by_day() if r["day"] == day)
    assert row["key_cost"] == 0.5 and row["key_cost_utc"] is True
    AA._DAILY.update(t=0.0, v=None, k=None)
    monkeypatch.setattr(AA, "_read_daily", lambda b, k: {})
    row = next(r for r in AA.usage_by_day() if r["day"] == day)
    assert not row.get("key_cost_utc")
    AA._DAILY.update(t=0.0, v=None, k=None)


# ---- a recording ----------------------------------------------------------------------------------------------------

@pytest.fixture
def task(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    return U.start_task("c1", budget_usd=0.15)


def test_money_held_for_a_running_call_refuses_no_recording(task):
    held = U.reserve("m", usd=0.15, task=task)
    try:
        U.reserve("speech", usd=0.0, task=task).close()
        with pytest.raises(U.BudgetExceeded):
            U.reserve("m", usd=0.01, task=task)
    finally:
        held.close()


def test_a_recording_the_service_answered_twice_counts_twice(monkeypatch):
    from meshpool_harness.core import endpoint as EP
    replies = [b"", json.dumps({"choices": [{"message": {"content": "hello"}}], "usage": {"prompt_tokens": 5, "completion_tokens": 1}}).encode()]
    counted = []
    monkeypatch.setattr(EP, "urlopen", lambda *a, **k: io.BytesIO(replies.pop(0)))
    monkeypatch.setattr(TR.time, "sleep", lambda s: None)
    monkeypatch.setattr(TR, "_endpoint", lambda: ("http://127.0.0.1:9/v1", KEY))
    monkeypatch.setattr(U, "record", lambda model, usage, **k: counted.append(usage))
    assert TR._post_chat("speech", b"x") == "hello"
    assert len(counted) == 2 and counted[0] is None and counted[1], counted
