"""Answers of the service that sign-in, the chat, the credit line and the usage page must read the right way."""
from __future__ import annotations

import io
import json
import time
import urllib.error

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
    g = sgw(models_replies=[(200, {"object": "list", "data": [{"id": KEY}, {"id": "meshpool-fast"}]})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert C.read()["MH_MODEL"] == "meshpool-fast"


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


def test_a_refusal_that_repeats_the_key_is_shown_without_it(home, sgw, monkeypatch):  # noqa: F811
    for listed, chat in ((503, 403), (403, 503)):
        said = {"error": {"message": f"The key {KEY} is blocked by your workspace."}}
        g = sgw(models_replies=[(listed, said)], chat_replies=[(chat, said)])
        _use(g, monkeypatch)
        r = S.onboard({"provider": "meshpool", "key": KEY})
        assert r["ok"] is False and KEY not in json.dumps(r) and KEY[:12] not in json.dumps(r), (listed, chat)


def test_keys_switched_off_wins_over_a_model_that_is_off(home, sgw, monkeypatch):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[(503, {"error": {"message": "down"}}), OFF],
            chat_replies=[(403, {"error": {"message": "This model is not enabled for you.", "code": "model_not_enabled"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == OLD


MODEL_OFF = (403, {"error": {"message": "This model is not enabled for you.", "code": "model_not_enabled"}})
DOWN = (503, {"error": {"message": "down"}})


@pytest.mark.parametrize("err", [{"message": "Refused", "code": "invalid_api_key"}, {"message": "This key has expired."},
                                 {"message": "Your account is suspended"}, {"message": "Token revoked", "code": "x"},
                                 {"message": f'API key "{KEY}" has been revoked.'},
                                 {"message": "Invalid API key, cannot list models"}])
def test_a_second_list_that_refuses_the_key_wins_over_a_model_that_is_off(home, sgw, monkeypatch, err):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[DOWN, (403, {"error": err})], chat_replies=[MODEL_OFF])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == OLD


@pytest.mark.parametrize("second", [DOWN, (403, {"error": {"message": "This list is not open to you."}})])
@pytest.mark.parametrize("chat", [DOWN, MODEL_OFF])
def test_a_first_list_that_refuses_the_key_counts_when_nothing_else_answers(home, sgw, monkeypatch, second, chat):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[(403, {"error": {"message": "Refused", "code": "invalid_api_key"}}), second], chat_replies=[chat])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is False and r["status"] == 403 and r["detail"], r
    assert C.read()["MESHPOOL_API_KEY"] == OLD


BUSY = (429, {"error": {"message": "Too many requests"}})


@pytest.mark.parametrize("chat", [DOWN, BUSY])
@pytest.mark.parametrize("err", [{"message": "Refused", "code": "invalid_api_key"}, {"message": "Forbidden", "code": "invalid_key"},
                                 {"message": "Forbidden"}])
def test_a_key_that_nothing_proves_after_a_refused_list_is_not_saved(home, sgw, monkeypatch, chat, err):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[(403, {"error": err}), DOWN], chat_replies=[chat])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert r["ok"] is False and r["detail"], r
    assert C.read()["MESHPOOL_API_KEY"] == OLD


def test_a_busy_chat_and_a_list_on_the_second_try_keep_the_key_and_the_default_model(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(403, {"error": {"message": "Forbidden"}}), (200, {"data": [{"id": "a"}, {"id": PV.DEFAULT_MODEL}]})],
            chat_replies=[BUSY])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert C.read()["MESHPOOL_API_KEY"] == KEY and not C.read().get("MH_MODEL")


@pytest.mark.parametrize("status", [431, 451])
def test_a_chat_refused_for_another_reason_does_not_let_a_key_in(home, sgw, monkeypatch, status):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[DOWN], chat_replies=[(status, {"error": {"message": "Not here"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == OLD


def test_a_busy_chat_alone_still_lets_a_key_in(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[DOWN], chat_replies=[BUSY])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True


@pytest.mark.parametrize("second,chat", [((200, {"data": [{"id": "meshpool-fast"}]}), DOWN),
                                         (DOWN, (200, {"choices": [{"message": {"role": "assistant", "content": "ok"}}]}))])
def test_a_first_refusal_gives_way_to_an_answer_that_proves_the_key(home, sgw, monkeypatch, second, chat):  # noqa: F811
    g = sgw(models_replies=[(403, {"error": {"message": "Refused", "code": "invalid_api_key"}}), second], chat_replies=[chat])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert C.read()["MESHPOOL_API_KEY"] == KEY


@pytest.mark.parametrize("err", [{"message": "This key is not allowed to call this route."}, {"message": "Listing is off."},
                                 {"message": "The list is disabled", "code": "route_disabled"},
                                 {"message": "Model listing is disabled for this API key."},
                                 {"message": "This model is disabled for your account."}])
def test_a_closed_list_says_nothing_about_the_key(home, sgw, monkeypatch, err):  # noqa: F811
    g = sgw(models_replies=[DOWN, (403, {"error": err})], chat_replies=[MODEL_OFF])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True


@pytest.mark.parametrize("first", [(200, {"data": [{"id": KEY}]}), DOWN])
def test_a_list_of_nothing_but_the_key_is_not_a_list(home, sgw, monkeypatch, first):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[first, (200, {"data": [{"id": KEY}]})],
            chat_replies=[(401, {"error": {"message": "Invalid key"}}) if first is not DOWN else (404, {"error": {
                "message": "The model does not exist", "code": "model_not_found"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == OLD


def test_a_key_too_short_to_cut_out_is_not_a_model():
    assert S._model_ids({"data": [{"id": "abc123"}]}, "abc123") is None


def test_a_key_with_a_sign_that_json_escapes_is_cut_out_too():
    key = "sk-mp-back\\slash-0123456789"
    got = S._without_key({"error": {"message": f"The key {key} is blocked"}}, key)
    assert key not in got["error"]["message"] and "is blocked" in got["error"]["message"], got
    said = {"error": {"message": 'a \\\nsuffix123 "b"', "n": [1, None, "\u0627"]}}
    assert S._without_key(said, "\\nsuffix123") == said


def test_an_error_beside_an_empty_list_is_not_a_list(home, sgw, monkeypatch):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": OLD})
    g = sgw(models_replies=[(200, {"data": [], "error": {"code": "invalid_api_key", "message": "Invalid key"}})],
            chat_replies=[(401, {"error": {"message": "Invalid key", "code": "invalid_api_key"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is False
    assert C.read()["MESHPOOL_API_KEY"] == OLD


def test_a_list_that_comes_on_the_second_try_is_enough(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(503, {"error": {"message": "down"}}), (200, {"data": [{"id": "meshpool-fast"}]})],
            chat_replies=[(503, {"error": {"message": "down"}})])
    _use(g, monkeypatch)
    assert S.onboard({"provider": "meshpool", "key": KEY})["ok"] is True
    assert [p[2] for p in g.seen if p[0] == "POST"] == [PV.DEFAULT_MODEL], g.seen
    assert C.read()["MH_MODEL"] == "meshpool-fast"


def test_a_persons_limit_behind_a_402_does_not_ask_for_credit(home, sgw, monkeypatch):  # noqa: F811
    g = sgw(models_replies=[(503, {"error": {"message": "down"}})], chat_replies=[(402, {"error": {"message": SEAT}})])
    _use(g, monkeypatch)
    r = S.onboard({"provider": "meshpool", "key": KEY})
    assert not r.get("no_credit") and "workspace admin" in r["detail"] and "Add credit" not in r["detail"], r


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


@pytest.mark.parametrize("kind", ["", "azure-v1"])
def test_a_plain_rate_limit_is_waited_for_whatever_words_the_app_puts_on_it(kind):
    from meshpool_harness.core import endpoint as EP
    body = {"error": {"message": "Too many requests"}}
    raw = "meshpool HTTP 429: " + EP.explain(429, body, kind=kind or "generic", host="llm.meshpool.ai", model="m", key=KEY)
    assert classify_error(raw) == "rate_limit" and classify_error(raw + " " + json.dumps(body)) == "rate_limit"
    assert not ET.limit_reached(raw), raw
    spent = {"error": {"message": "You exceeded your current quota", "code": "insufficient_quota"}}
    assert classify_error(raw + " " + json.dumps(spent)) == "quota"


def test_an_engine_call_waits_out_a_plain_rate_limit(home, sgw, monkeypatch):  # noqa: F811
    from meshpool_harness.core import client as CL
    ok = (200, {"choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop"}]})
    g = sgw(chat_replies=[(429, {"error": {"message": "Too many requests"}})] * 3 + [ok])
    _use(g, monkeypatch)
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    got = CL.LiveClient("phase_2_build").chat(model="m", messages=[{"role": "user", "content": "hi"}])
    assert got["choices"][0]["message"]["content"] == "done"


def test_a_key_that_looks_like_an_error_code_is_not_spelled_out_in_words():
    key = "team_alpha_desk_seven_key"
    for body in ({"error": key}, json.dumps({"error": key}), '{"error": "' + key + '", "cut": "'):
        got = ET.said(body, key)
        assert "alpha" not in got, got
    assert "alpha" not in ET.explain("HTTP 400: " + json.dumps({"error": key}), key=key)
    assert ET.said({"error": "gateway_path_not_exposed"}, key) == "gateway path not exposed"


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


@pytest.mark.parametrize("key", [KEY, "abcdefghijklmnopqrstuvwx"])
@pytest.mark.parametrize("err", [{"message": "Refused", "type": "{}"}, {"code": "{}"}, {"message": "The key {} is blocked"}])
def test_a_key_that_the_service_repeats_is_never_in_the_usage_log(home, key, err):  # noqa: F811
    C.write({"MESHPOOL_API_KEY": key})
    text = _stream({k: v.replace("{}", key) for k, v in err.items()})
    why = U.record_failed("m", why="x" * 60 + " " + text)["why"]
    assert "HTTP 502" in why and key[:12] not in why, why


def test_a_streamed_limit_told_in_words_with_spaces_is_spent():
    assert classify_error(_stream({"code": 429, "type": "monthly allowance exceeded", "message": "Limit reached"})) == "quota"


def test_a_streamed_budget_word_with_a_number_as_code_is_spent():
    assert classify_error(_stream({"code": 429, "type": "budget_exceeded", "message": "Limit reached"})) == "quota"


def test_a_quota_for_each_minute_is_waited_for():
    raw = "meshpool HTTP 429: You exceeded your current quota of 10 requests per minute."
    assert classify_error(raw) == "rate_limit" and not ET.limit_reached(raw)
    raw = "meshpool HTTP 429: You exceeded your current quota, please check your plan and billing details."
    assert classify_error(raw) == "quota" and ET.limit_reached(raw)


def test_a_rate_limit_that_sells_a_higher_rate_is_waited_for():
    raw = "meshpool HTTP 429: Rate limit reached. Add credit to increase your rate limit."
    assert classify_error(raw) == "rate_limit" and not ET.limit_reached(raw)
    raw = "meshpool HTTP 429: Your balance is empty. Add credit to go on."
    assert classify_error(raw) == "quota" and ET.limit_reached(raw)


def test_the_chat_and_the_key_check_know_the_same_empty_wallet():
    raw = "meshpool HTTP 429: " + json.dumps({"error": {"message": "Wallet is empty.", "code": "wallet_empty"}})
    assert classify_error(raw) == "quota" and ET.limit_reached(raw)
    assert classify_error("meshpool HTTP 400: add credit to the invoice table") == "bad_request"


def test_a_picture_service_that_is_down_is_not_an_empty_account():
    from meshpool_harness.agent import make_image as MI
    d = {"error": {"message": "Could not verify budget or credit: service temporarily unavailable"}}
    assert "credit" not in MI._why(503, d, "https://api.example.com/v1") and MI._why_key(503, d) == "pic.no_service"
    assert MI._why_key(429, {"error": {"message": "Budget has been exceeded!"}}) == "pic.no_account"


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


def test_a_company_limit_and_a_small_rest_are_told_as_they_are(monkeypatch):
    company = _quota(monkeypatch, month_to_date_usd=50, monthly_budget_usd=50)
    person = _quota(monkeypatch, seat_month_to_date_usd=50, seat_monthly_budget_usd=50)
    small = _quota(monkeypatch, state="OK", seat_month_to_date_usd=10.001, seat_monthly_budget_usd=10.004)
    got = [x["left"] for x in _show([{"key": company}, {"key": person}, {"key": small}])]
    assert got[0]["line"] == "Your account has no credit left." and got[1]["line"] == "You have used your limit for this month."
    assert got[2]["empty"] is False, got[2]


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


@pytest.mark.parametrize("post", ["_post_chat", "_post_stt"])
def test_a_recording_is_not_sent_again_once_the_limit_is_reached(task, monkeypatch, post):
    from meshpool_harness.core import endpoint as EP
    sent = []

    def down(*a, **k):
        sent.append(1)
        raise urllib.error.HTTPError("http://x", 503, "down", {}, io.BytesIO(b""))
    monkeypatch.setattr(EP, "urlopen", down)
    monkeypatch.setattr(TR, "_endpoint", lambda: ("http://127.0.0.1:9/v1", KEY))
    monkeypatch.setattr(TR.time, "sleep", lambda s: U.record("meshpool-balanced", {"prompt_tokens": 10**8, "completion_tokens": 10**6}, task=task))   # another call spends the rest
    with pytest.raises(RuntimeError, match="spending limit is reached"):
        getattr(TR, post)("speech", b"x", task=task)
    assert len(sent) == 1


def _gemini(quota: str) -> dict:
    return {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                      "message": "You exceeded your current quota, please check your plan and billing details.",
                      "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota}]},
                                  {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "31s"}]}}


@pytest.mark.parametrize("wrap", [lambda e: e, lambda e: [e]], ids=["object", "list"])
def test_a_limit_for_each_minute_named_in_one_word_is_waited_for(home, sgw, monkeypatch, wrap):  # noqa: F811
    from meshpool_harness.core import client as CL
    ok = (200, {"choices": [{"message": {"role": "assistant", "content": "done"}, "finish_reason": "stop"}]})
    body = wrap(_gemini("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"))
    g = sgw(chat_replies=[(429, body)] * 3 + [ok])
    _use(g, monkeypatch)
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MH_STREAM", "0")
    monkeypatch.setattr(time, "sleep", lambda s: None)
    got = CL.LiveClient("phase_2_build").chat(model="m", messages=[{"role": "user", "content": "hi"}])
    assert got["choices"][0]["message"]["content"] == "done"
    assert not ET.limit_reached("HTTP 429: " + json.dumps(body))
    assert ET.limit_reached("HTTP 429: " + json.dumps(wrap(_gemini("GenerateRequestsPerDayPerProjectPerModel-FreeTier"))))


@pytest.mark.parametrize("after", range(6))
def test_key_and_address_come_from_one_look_at_the_settings(home, monkeypatch, after):  # noqa: F811
    old = {"MESHPOOL_API_KEY": OLD, "MESHPOOL_BASE_URL": "https://api.example.com/v1"}
    new = {"MESHPOOL_API_KEY": KEY, "MESHPOOL_BASE_URL": "https://llm.meshpool.ai/v1"}
    reads, sent = [], []

    def read():                                     # the account is switched after so many looks at the settings
        reads.append(1)
        return old if len(reads) <= after else new
    for k in old:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(C, "_INJECTED", set())
    monkeypatch.setattr(PV, "_read", read)
    monkeypatch.setattr(AA, "_asks_quota", lambda base: True)
    monkeypatch.setattr(AA, "_read_daily", lambda base, key: sent.append((base, key)) or {})
    monkeypatch.setattr(AA, "_read_quota", lambda base, key: sent.append((base, key)) or {"available": False, "spent": None, "budget": None})
    for ask in (AA.usage_by_day, lambda: AA.key_spend(force=True)):
        reads.clear()
        monkeypatch.setitem(AA._DAILY, "t", 0.0)
        ask()
    pairs = [(d["MESHPOOL_BASE_URL"], d["MESHPOOL_API_KEY"]) for d in (old, new)]
    assert len(sent) == 2 and all(p in pairs for p in sent), [p for p in sent if p not in pairs]


def test_a_saved_key_without_an_address_never_goes_to_the_address_saved_a_moment_later(home, monkeypatch):  # noqa: F811
    monkeypatch.setattr(PV, "_read", lambda: {"MESHPOOL_API_KEY": OLD})           # the look at the file: a key, the standard address
    monkeypatch.setattr(C, "_INJECTED", {"MESHPOOL_API_KEY", "MESHPOOL_BASE_URL"})
    monkeypatch.setattr(C, "SHELL", {})
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)                                   # another service is saved in the same moment
    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:9/v1")
    assert PV.endpoint_pair() == (PV.DEFAULT, OLD, "settings")


@pytest.mark.parametrize("why", ["HTTP 429: Requests per minute quota exceeded for key %s.", "HTTP 500: upstream refused %s",
                                 "HTTP 500: " + "x" * 150 + " %s"])
def test_an_engine_failure_never_shows_the_saved_key(home, tmp_path, monkeypatch, why):  # noqa: F811
    from meshpool_harness.harnesses import acp as A
    odd = "corp.gateway.7f3a9c1e5b2d"                                             # a key no pattern knows
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. "
                   + why % odd + " | provider=custom model=m\n")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    monkeypatch.setenv("MESHPOOL_API_KEY", odd)
    msg = A._engine_model_failure({"id": "hermes"}, 0, "s1")
    assert "stopped before it finished" in msg and odd[:8] not in msg, msg


@pytest.mark.parametrize("why", ["Requests per minute quota exceeded for key %s.", "The credit check for %s did not answer."])
def test_an_engine_failure_about_a_quota_or_credit_repeats_no_service_words(home, tmp_path, monkeypatch, why):  # noqa: F811
    from meshpool_harness.harnesses import acp as A
    before = "corp.gateway.7f3a9c1e5b2d"                                          # the key the engine was started with
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("2026-12-14 12:28:34,559 ERROR [s1] agent.conversation_loop: API call failed after 3 retries. HTTP 429: "
                   + why % before + " | provider=custom model=m\n")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    monkeypatch.setenv("MESHPOOL_API_KEY", "corp.gateway.000111222333")           # and the one saved since
    msg = A._engine_model_failure({"id": "hermes"}, 0, "s1")
    assert "stopped before it finished" in msg and "(429)" in msg and before not in msg and "used" not in msg, msg
