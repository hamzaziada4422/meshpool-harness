import io
import json
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit

import pytest

from meshpool_harness.core import endpoint as EP
from meshpool_harness.ui import account_api as SV

KEY = "zq7-Kd93mmAx81_tt04"
NEXT_KEY = "jh8-Vg44qmEz62_ww17"
BASE = "https://llm.meshpool.ai/v1"
EMPTY = {"available": False, "spent": None, "budget": None}
QUOTA = {"object": "meshpool.quota", "billing_mode": "PREPAID", "wallet_balance_usd": "12.50",
         "month_to_date_usd": 3, "monthly_budget_usd": "100", "seat_month_to_date_usd": "1.25", "seat_monthly_budget_usd": 20}


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    monkeypatch.setenv("MESHPOOL_BASE_URL", BASE)
    monkeypatch.setattr(SV, "_SPEND", {"t": 0.0, "v": None})
    replies, seen = {}, []

    def open_reply(req, timeout, *, refuse_redirects=True):
        path = urlsplit(req.full_url).path
        seen.append((path, req.get_method(), req.get_header("Authorization"), timeout, refuse_redirects))
        body, headers = replies.get(path, (404, {}))
        if isinstance(body, Exception):
            raise body
        if isinstance(body, int):
            raise HTTPError(req.full_url, body, "Unavailable", {}, io.BytesIO(json.dumps(headers).encode()))
        response = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
        response.headers = headers
        return response

    monkeypatch.setattr(EP, "urlopen", open_reply)
    return replies, seen


@pytest.mark.parametrize("base", [BASE, "https://meshpool.ai/v1", "http://127.0.0.2:8821/v1", "http://[::1]:8821/v1"])
def test_quota_is_the_only_request_when_it_has_figures(gateway, monkeypatch, base):
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    replies, seen = gateway
    replies["/v1/usage/quota"] = (dict(QUOTA, state="EXHAUSTED_TENANT", message=f"Service message ({KEY})", model_quota=[
        {"label": f"Balanced x{KEY}", "spend_usd": "1", "budget_usd": 5},
        {"alias": f"Fast ({KEY})", "spend_usd": 0, "budget_usd": "2"},
        {"label": "No budget", "spend_usd": 1, "budget_usd": None},
        {"label": "No spend", "budget_usd": 5}, None,
    ]), {})
    assert SV.key_spend() == {"available": True, "spent": 1.25, "budget": 20, "source": "quota", "own": True, "left": 12.5,
                              "models": [{"label": "Balanced x***", "spent": 1, "budget": 5},
                                         {"label": "Fast (***)", "spent": 0, "budget": 2}]}
    assert seen == [("/v1/usage/quota", "GET", f"Bearer {KEY}", 2, True)]


@pytest.mark.parametrize("host", ["api.example.com", "127.example.com", "notmeshpool.ai", "meshpool.ai.example.com", "meshpool.ai@elsewhere.test"])
def test_other_hosts_keep_the_key_page(gateway, monkeypatch, host):
    monkeypatch.setenv("MESHPOOL_BASE_URL", f"https://{host}/v1")
    replies, seen = gateway
    replies["/key/info"] = ({"info": {"spend": "1.23456", "max_budget": 5}}, {})
    assert SV.key_spend() == {"available": True, "spent": 1.2346, "budget": 5}
    assert [call[0] for call in seen] == ["/key/info"]


@pytest.mark.parametrize("seat, month, wallet, mode, limit, left", [
    ((1, 2), (2, 10), 3, "PREPAID", None, 1),
    ((1, 10), (8, 10), 3, "PREPAID", None, 2),
    ((1, 10), (1, 10), 3, "PREPAID", None, 3),
    ((2, 2), (2, 10), 3, "PREPAID", "person", 0),
    ((2, 2), (10, 10), 0, "PREPAID", "company", 0),
    ((1, 2), (11, 10), 5, "POSTPAID", "company", 0),
    ((2, 2), (2, 10), 0, "PREPAID", "credit", 0),
    ((1, 2), (2, 10), -1, "PREPAID", "credit", 0),
    ((1, 2), (2, 10), 0, "POSTPAID", None, 1),
    ((1, 2), (2, 10), None, "POSTPAID", None, 1),
    ((0.99996, 1), (2, 10), None, "POSTPAID", None, 0.00004),
    ((1, 20), (4, 10), "0", None, None, 6),                      # a service that does not say how the account pays
])
def test_left_and_limit_use_the_figures(gateway, seat, month, wallet, mode, limit, left):
    replies, _ = gateway
    replies["/v1/usage/quota"] = (dict(QUOTA, seat_month_to_date_usd=seat[0], seat_monthly_budget_usd=seat[1],
                                      month_to_date_usd=month[0], monthly_budget_usd=month[1], wallet_balance_usd=wallet,
                                      billing_mode=mode), {})
    result = SV.key_spend()
    assert (result["spent"], result["budget"]) == seat
    assert result["left"] == pytest.approx(left)
    assert result.get("limit") == limit
    assert result.get("no_credit", False) is (limit is not None)


@pytest.mark.parametrize("figures, expected", [
    ({"seat_month_to_date_usd": 0, "monthly_budget_usd": 20}, {"spent": 0, "budget": None, "own": True}),
    ({"seat_month_to_date_usd": 1, "month_to_date_usd": 4, "monthly_budget_usd": 9}, {"spent": 1, "budget": None, "own": True, "left": 5}),
    ({"month_to_date_usd": 4}, {"spent": 4, "budget": None, "own": False}),
    ({"seat_monthly_budget_usd": 1, "month_to_date_usd": 4, "monthly_budget_usd": 9}, {"spent": 4, "budget": 9, "own": False}),       # what is left of the lower limit is not known
    ({"seat_monthly_budget_usd": 8, "month_to_date_usd": 4, "monthly_budget_usd": 9}, {"spent": 4, "budget": 9, "own": False}),       # nor of a higher one
    ({"month_to_date_usd": 3, "monthly_budget_usd": "-1"}, {"spent": 3, "budget": None, "own": False}),
    ({"month_to_date_usd": 4, "monthly_budget_usd": 9, "billing_mode": "PREPAID", "wallet_balance_usd": None}, {"spent": 4, "budget": 9, "own": False}),
    ({"month_to_date_usd": 3, "model_quota": [{"label": "Fast", "spend_usd": 1, "budget_usd": "-1"}]}, {"spent": 3, "budget": None, "own": False}),
    ({"wallet_balance_usd": "0", "billing_mode": "PREPAID"}, {"spent": None, "budget": None, "left": 0, "limit": "credit", "no_credit": True}),
    ({"month_to_date_usd": "-1e308", "monthly_budget_usd": "1e308"}, {"spent": -1e308, "budget": 1e308, "own": False}),
])
def test_partial_figures_keep_spend_and_budget_together(gateway, figures, expected):
    replies, seen = gateway
    replies["/v1/usage/quota"] = ({"object": "meshpool.quota", **figures}, {})
    assert SV.key_spend() == {"available": True, "source": "quota", **expected}
    no_limit = not {"seat_monthly_budget_usd", "billing_mode"} & set(figures) and figures.get("monthly_budget_usd") in (None, "-1")
    assert [call[0] for call in seen] == ["/v1/usage/quota"] + ["/key/info"] * no_limit      # that page may know a limit


@pytest.mark.parametrize("quota", [
    401, 404, TimeoutError("Read timed out"), b"{", [], {"object": "other", "wallet_balance_usd": 5},
    {"object": "meshpool.quota", "model_quota": [{"label": "Fast", "spend_usd": 1, "budget_usd": 2}]},
    {"object": "meshpool.quota", "state": "EXHAUSTED_SEAT", "message": "No allowance"},
    {"object": "meshpool.quota", "billing_mode": "POSTPAID", "wallet_balance_usd": 0},
    {"object": "meshpool.quota", "seat_monthly_budget_usd": 20},
    {"object": "meshpool.quota", "wallet_balance_usd": "NaN", "seat_monthly_budget_usd": "inf", "month_to_date_usd": True,
     "model_quota": [{"label": "Fast", "spend_usd": 1}]},
])
@pytest.mark.parametrize("key_page, probe, main_result", [
    (({"info": {"spend": "3.25", "max_budget": "3.25"}}, {}), (404, {}),
     {"available": True, "spent": 3.25, "budget": 3.25, "no_credit": True}),
    ((404, {}), ({}, {"x-litellm-key-spend": "3.25", "x-litellm-key-max-budget": "8"}), {"available": True, "spent": 3.25, "budget": 8}),
    ((404, {}), (429, {"error": {"message": "Budget has been exceeded."}}), {**EMPTY, "no_credit": True}),
    ((404, {}), (401, {}), EMPTY),
])
def test_without_quota_figures_the_result_matches_main(gateway, quota, key_page, probe, main_result):
    replies, seen = gateway
    replies.update({"/v1/usage/quota": (quota, {}), "/key/info": key_page, "/v1/chat/completions": probe})
    assert SV.key_spend() == main_result
    paths = ["/v1/usage/quota", "/key/info"]
    if key_page[0] == 404:
        paths.append("/v1/chat/completions")
    assert [call[0] for call in seen] == paths


def test_cache_is_for_one_key_and_address(gateway, monkeypatch):
    replies, seen = gateway
    replies["/v1/usage/quota"] = (QUOTA, {})
    assert SV.key_spend()["spent"] == 1.25
    assert SV.key_spend()["spent"] == 1.25
    assert len(seen) == 1
    monkeypatch.setenv("MESHPOOL_API_KEY", NEXT_KEY)
    replies["/v1/usage/quota"] = (dict(QUOTA, seat_month_to_date_usd=2), {})
    assert SV.key_spend()["spent"] == 2
    assert seen[-1][2] == f"Bearer {NEXT_KEY}"
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://meshpool.ai/v1")
    replies["/v1/usage/quota"] = (dict(QUOTA, seat_month_to_date_usd=3), {})
    assert SV.key_spend()["spent"] == 3
    assert len(seen) == 3
    assert KEY not in repr(SV._SPEND) and NEXT_KEY not in repr(SV._SPEND)


def test_the_paid_call_is_sent_once_a_minute_also_after_a_switch_and_back(gateway, monkeypatch):
    replies, seen = gateway
    replies["/v1/chat/completions"] = ({}, {"x-litellm-key-spend": "3.25"})
    paid = lambda: [call[2] for call in seen if call[0] == "/v1/chat/completions"]  # noqa: E731
    first = SV.key_spend()
    monkeypatch.setenv("MESHPOOL_API_KEY", NEXT_KEY)
    replies["/key/info"] = ({"info": {"spend": "1"}}, {})
    assert SV.key_spend()["spent"] == 1
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    del replies["/key/info"]
    assert SV.key_spend() == first and first["spent"] == 3.25
    assert paid() == [f"Bearer {KEY}"]
    SV.key_spend(force=True)
    assert len(paid()) == 2
    assert KEY not in repr(SV._SPEND)


def test_two_pages_at_once_send_one_paid_call(gateway, monkeypatch):
    import threading

    replies, seen = gateway
    replies["/v1/chat/completions"] = ({}, {"x-litellm-key-spend": "3.25"})
    reply, first, both = EP.urlopen, threading.Event(), threading.Event()

    def slow(req, timeout, **kw):
        if req.full_url.endswith("/usage/quota"):
            first.set()
            both.wait(0.5)
        return reply(req, timeout, **kw)

    monkeypatch.setattr(EP, "urlopen", slow)
    got = []
    pages = [threading.Thread(target=lambda: got.append(SV.key_spend()["spent"])) for _ in range(2)]
    pages[0].start()
    assert first.wait(5)
    pages[1].start()
    for page in pages:
        page.join(10)
    assert got == [3.25, 3.25] and [call[0] for call in seen].count("/v1/chat/completions") == 1


def test_a_paid_call_that_fails_half_way_is_not_sent_again_after_a_switch(gateway, monkeypatch):
    replies, seen = gateway
    replies["/v1/chat/completions"] = (OSError("The connection was closed."), {})
    assert SV.key_spend() == EMPTY
    monkeypatch.setenv("MESHPOOL_API_KEY", NEXT_KEY)
    replies["/key/info"] = ({"info": {"spend": "1"}}, {})
    SV.key_spend()
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    del replies["/key/info"]
    assert SV.key_spend() == EMPTY
    assert [call[0] for call in seen].count("/v1/chat/completions") == 1


def test_errors_hide_the_key_before_the_log_line_is_cut(gateway, monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    replies, _ = gateway
    replies["/v1/usage/quota"] = (TimeoutError("x" * 273 + f" ({KEY})"), {})
    replies["/key/info"] = (ValueError(f"Key page refused ({KEY})"), {})
    replies["/v1/chat/completions"] = (OSError(f"Probe refused ({KEY})"), {})
    assert SV.key_spend() == EMPTY
    log = capsys.readouterr().err
    assert KEY[:8] not in log and "(***)" in log
    assert "TimeoutError: " + "x" * 273 + " (***)" in log
    assert "Key page refused (***)" in log and "Probe refused (***)" in log


def test_error_without_the_key_keeps_its_words(gateway, monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://api.example.com/v1")
    replies, _ = gateway
    replies["/key/info"] = (OSError("The gateway is unavailable."), {})
    assert SV.key_spend() == EMPTY
    assert capsys.readouterr().err == "[swallowed] ui.account_api.key_spend: OSError: The gateway is unavailable.\n"


def test_a_free_answer_is_kept_after_a_switch_and_back(gateway, monkeypatch):
    replies, seen = gateway
    replies["/key/info"] = ({"info": {"spend": "3.25"}}, {})
    first = SV.key_spend()
    monkeypatch.setenv("MESHPOOL_API_KEY", NEXT_KEY)
    SV.key_spend()
    monkeypatch.setenv("MESHPOOL_API_KEY", KEY)
    replies["/key/info"] = (503, {})
    assert SV.key_spend() == first
    assert "/v1/chat/completions" not in [call[0] for call in seen]


def test_a_slow_account_does_not_hold_up_another_one(gateway, monkeypatch):
    import threading

    replies, _ = gateway
    replies["/key/info"] = ({"info": {"spend": "1"}}, {})
    reply, waiting, go_on = EP.urlopen, threading.Event(), threading.Event()

    def slow(req, timeout, **kw):
        if req.get_header("Authorization") == f"Bearer {KEY}":
            waiting.set()
            assert go_on.wait(5)
        return reply(req, timeout, **kw)

    monkeypatch.setattr(EP, "urlopen", slow)
    page = threading.Thread(target=SV.key_spend)
    page.start()
    try:
        assert waiting.wait(5)
        monkeypatch.setenv("MESHPOOL_API_KEY", NEXT_KEY)
        got = []
        other = threading.Thread(target=lambda: got.append(SV.key_spend()["spent"]))
        other.start()
        other.join(3)
        assert got == [1]
    finally:
        go_on.set()
        page.join(5)
        other.join(5)


def test_the_log_hides_a_key_inside_a_longer_word(gateway, monkeypatch, capsys):
    monkeypatch.setenv("MH_DEBUG", "1")
    replies, _ = gateway
    replies["/v1/usage/quota"] = (OSError(f"Refused x{KEY}y"), {})
    SV.key_spend()
    log = capsys.readouterr().err
    assert "Refused x***y" in log and KEY not in log


@pytest.mark.parametrize("page, expected", [
    ({"spend": 2, "max_budget": 5}, {"left": 3}), ({"spend": 5, "max_budget": 5}, {"left": 0, "limit": "credit", "no_credit": True}),
    ({"spend": 2}, {}), ({"max_budget": 5}, {}), ({"spend": 2, "max_budget": -1}, {}), (503, {}), (TimeoutError(), {}),
])
def test_a_quota_without_any_limit_takes_the_one_of_the_key_page(gateway, page, expected):
    replies, seen = gateway
    replies["/v1/usage/quota"] = ({"object": "meshpool.quota", "seat_month_to_date_usd": 2}, {})
    replies["/key/info"] = ({"info": page} if isinstance(page, dict) else page, {})
    assert SV.key_spend() == {"available": True, "source": "quota", "spent": 2, "budget": None, "own": True, **expected}
    assert [call[0] for call in seen] == ["/v1/usage/quota", "/key/info"]


@pytest.mark.parametrize("silence", [TimeoutError(), URLError("timed out"), ConnectionResetError()])
def test_a_free_page_that_does_not_answer_is_not_replaced_by_a_paid_call(gateway, silence):
    replies, seen = gateway
    replies.update({"/v1/usage/quota": (TimeoutError(), {}), "/key/info": (silence, {}),
                    "/v1/chat/completions": ({}, {"x-litellm-key-spend": "3.25"})})
    assert SV.key_spend() == EMPTY and [call[0] for call in seen] == ["/v1/usage/quota", "/key/info"]
    replies["/key/info"] = ({"info": {"spend": 2, "max_budget": 5}}, {})
    assert SV.key_spend() == {"available": True, "spent": 2, "budget": 5}, "and it is asked again at the next look"


@pytest.mark.parametrize("base, same", [
    (BASE, "https://llm.meshpool.ai:443/v1"), (BASE, "https://LLM.meshpool.ai/v1/"),
    ("http://[::1]:8079/v1", "http://[0:0:0:0:0:0:0:1]:8079/v1")])
def test_another_spelling_of_the_address_is_not_paid_for_again(gateway, monkeypatch, base, same):
    replies, seen = gateway
    replies["/v1/chat/completions"] = ({}, {"x-litellm-key-spend": "3.25"})
    monkeypatch.setattr(SV, "_pair", lambda: (base, KEY))
    first = SV.key_spend()
    monkeypatch.setattr(SV, "_pair", lambda: (same, KEY))
    assert SV.key_spend() == first and first["spent"] == 3.25
    assert [call[0] for call in seen].count("/v1/chat/completions") == 1
    assert SV._address("https://llm.meshpool.ai:8443/v1") != SV._address(BASE)


def test_a_read_cut_short_by_a_switch_is_made_again_after_the_way_back(gateway, monkeypatch):
    replies, seen = gateway
    replies["/v1/chat/completions"] = ({}, {"x-litellm-key-spend": "3.25"})
    now = [(BASE, NEXT_KEY)]                             # changed while the page of the first account was loading
    monkeypatch.setattr(SV, "_pair", lambda: now[0])
    assert SV.key_spend(pair=(BASE, KEY)) == EMPTY and "/v1/chat/completions" not in [call[0] for call in seen]
    now[0] = (BASE, KEY)
    assert SV.key_spend()["spent"] == 3.25


def test_the_days_are_asked_for_after_the_credit(gateway):
    """A service that answers one request at a time would otherwise keep the free reads waiting, and then be paid."""
    from meshpool_harness import usage_view
    replies, seen = gateway
    replies["/key/info"] = ({"info": {"spend": "1"}}, {})
    SV._DAILY.clear()
    usage_view.summary(parts=("key",))
    assert [call[0] for call in seen] == ["/v1/usage/quota", "/key/info", "/v1/usage/daily"]
