"""Round 2 of the spend audit (M05 to M18): a call is never priced low on the cap, long-context and cache-write tiers,
and the report says what its dollars are made of. Prices below are from defaults/prices.json (Anthropic and OpenAI list)."""
from __future__ import annotations

import pytest

from meshpool_harness.core import usage as U


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "none.config"))
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_USAGE_LEDGER", "0")
    for k in ("MH_PRICE_IN", "MH_PRICE_OUT", "MH_PRICE_CACHED", "MH_PRICES", "MH_BUDGET_USD", "MH_BUDGET_PRICES",
              "MH_USAGE_TASK", "MH_USAGE_SOURCE", "MH_CHAT_ID"):
        monkeypatch.delenv(k, raising=False)
    U._HOME_CACHE[:] = [None, None]
    U._CFG.update(key=None, val={}, at=0.0)
    yield tmp_path


def _n(i, o, cached=0, cw=0, **kw):
    return {"in": i, "cached": cached, "cache_write": cw, "out": o, **kw}


SONNET = _n(1_720_000, 240_000)          # the deck run: every slot on Anthropic Sonnet


def test_a_price_typed_once_for_every_model_does_not_lower_the_cap_for_sonnet(monkeypatch):
    monkeypatch.setenv("MH_PRICE_IN", "0.30")
    monkeypatch.setenv("MH_PRICE_OUT", "1.20")                  # the gateway default model's price
    shown = U.cost_of("claude-sonnet-5-5", SONNET)[0]
    assert shown == pytest.approx((1_720_000 * 0.30 + 240_000 * 1.20) / 1e6)       # documented: one price for all
    listed = (1_720_000 * 2 + 240_000 * 10) / 1e6                                  # Sonnet 5.5 list: 2 / 10
    assert U.budget_cost("claude-sonnet-5-5", SONNET) == pytest.approx(listed) and listed > 5


def test_the_cap_stops_a_sonnet_run_priced_by_a_global_price(monkeypatch):
    monkeypatch.setenv("MH_PRICE_IN", "0.30")
    monkeypatch.setenv("MH_PRICE_OUT", "1.20")
    monkeypatch.setenv("MH_BUDGET_USD", "5")
    t = U.start_task("chat1")                         # a $5 cap someone typed
    rec = U.record("claude-sonnet-5-5", {"prompt_tokens": 1_720_000, "completion_tokens": 240_000}, task=t)
    assert rec["budget_cost"] > 5
    with pytest.raises(U.BudgetExceeded):
        U.reserve("claude-sonnet-5-5", request_chars=3000, max_tokens=1000, task=t)


def test_a_reply_from_another_model_than_asked_counts_at_the_dearer_one():
    cheap = U.budget_cost("deepseek-v4-flash", SONNET)
    assert cheap < 1
    assert U.budget_cost("deepseek-v4-flash", SONNET, served="claude-sonnet-5-5") == pytest.approx(
        U.budget_cost("claude-sonnet-5-5", SONNET))
    rec = U.record("deepseek-v4-flash", {"prompt_tokens": 1_720_000, "completion_tokens": 240_000},
                   served="claude-sonnet-5-5")
    assert rec["budget_cost"] > 5


def test_an_unknown_model_counts_at_the_dearest_known_price_and_has_no_shown_cost():
    rec = U.record("someones-own-model-x", {"prompt_tokens": 1_000_000, "completion_tokens": 100_000})
    assert rec["cost"] is None and rec["price_src"] == "unknown"
    top = U._top_prices()
    assert rec["budget_cost"] == pytest.approx((1_000_000 * top["in"] + 100_000 * top["out"]) / 1e6) and rec["budget_cost"] > 5


def test_the_budget_prices_setting_stays_the_one_deliberate_override(monkeypatch):
    monkeypatch.setenv("MH_BUDGET_PRICES", "100,10,100")
    monkeypatch.setenv("MH_PRICE_IN", "0.3")
    monkeypatch.setenv("MH_PRICE_OUT", "1.2")
    assert U.budget_cost("claude-sonnet-5-5", SONNET, served="deepseek-v4-flash") == pytest.approx(
        (1_720_000 * 100 + 240_000 * 100) / 1e6)


# ------------------------------------------------------------------------------------------ M14

def test_openai_long_context_is_priced_above_272k_prompt_tokens():
    short, long_ = _n(200_000, 10_000), _n(300_000, 10_000)
    assert U.cost_of("gpt-6-astra", short)[0] == pytest.approx((200_000 * 10 + 10_000 * 50) / 1e6)
    assert U.cost_of("gpt-6-astra", long_)[0] == pytest.approx((300_000 * 16 + 10_000 * 75) / 1e6)
    assert U.cost_of("gpt-6-luna", long_)[0] == pytest.approx((300_000 * 0.2 + 10_000 * 0.75) / 1e6)


def test_a_long_prompt_cache_rate_that_is_not_published_counts_at_the_long_input_rate_and_is_flagged():
    n = _n(300_000, 0, cached=100_000)
    p = U.price_for("gpt-6-luna")
    cost = U.cost_of("gpt-6-luna", n)[0]
    assert cost == pytest.approx(300_000 * 0.2 / 1e6)                 # not 100k at the short-prompt 0.01
    assert U.cache_basis(U._tier(p, n), n) == "unpublished"


def test_openai_cache_writes_have_a_30_minute_and_a_12_hour_price():
    n = _n(100_000, 0, cw=100_000, cache_write_1h=40_000)
    assert U.cost_of("gpt-6-astra", n)[0] == pytest.approx((60_000 * 12.5 + 40_000 * 25) / 1e6)
    assert U.price_for("gpt-6-astra")["cached"] == 1.0


def test_astra_and_sol_cache_rates_are_the_published_ones():
    assert (U.price_for("gpt-6.1-sol")["cached"], U.price_for("gpt-6.1-sol")["cache_write"]) == (0.1, 2.5)
    assert U.price_for("gpt-6.2-astra")["in"] == 8 and U.price_for("gpt-6.2-astra")["cache_write_1h"] == 20


def test_writes_of_unknown_duration_count_at_the_longer_price_on_the_cap_and_say_so():
    raw = {"prompt_tokens": 100_000, "completion_tokens": 0, "cache_creation_input_tokens": 100_000}
    rec = U.record("claude-sonnet-5-5", raw)
    assert rec["cache_write_duration"] == "unspecified"
    assert rec["cost"] == pytest.approx(100_000 * 2.5 / 1e6)          # shown at the 5-minute price
    assert rec["budget_cost"] == pytest.approx(100_000 * 4 / 1e6)      # the cap counts the 1-hour price
    split = U.record("claude-sonnet-5-5", dict(raw, cache_creation={"ephemeral_1h_input_tokens": 0,
                                                                     "ephemeral_5m_input_tokens": 100_000}))
    assert "cache_write_duration" not in split and split["budget_cost"] == pytest.approx(split["cost"])


# ------------------------------------------------------------------------------------------ M15

def test_the_report_says_what_its_dollars_are_made_of():
    recs = [U.record("deepseek-v4-flash", {"prompt_tokens": 1000, "completion_tokens": 100}),
            U.record("claude-sonnet-5-5", None, request_chars=3000, reply_chars=300),
            U.record("claude-sonnet-5-5", {"prompt_tokens": 1000, "completion_tokens": 10, "cache_creation_input_tokens": 500}),
            U.record("gpt-6-luna", {"prompt_tokens": 1000, "completion_tokens": 10, "prompt_tokens_details": {"cached_tokens": 500}}),
            U.record("mystery-model", {"prompt_tokens": 10, "completion_tokens": 1})]
    t = U.summarize(recs)
    assert t["est_calls"] == 1 and t["unpriced_calls"] == 1
    text = " ".join(U.basis_lines(t))
    assert "US dollars (USD)" in text and "4 of 5 calls are measured" in text
    assert "1 are estimated" in text and "no known price" in text


def test_the_report_names_unpublished_cache_rates_and_peak_hours(monkeypatch):
    t = U.summarize([{"model": "gateway-x", "in": 10, "cached": 5, "cache_write": 0, "out": 1, "reported": True,
                      "cost": 0.001, "cache_rate": "unpublished", "ts": 1.0},
                     {"model": "deepseek-v4-flash", "in": 10, "cached": 0, "cache_write": 0, "out": 1, "reported": True,
                      "cost": 0.001, "peak_hour": True, "ts": 1.0}])
    text = " ".join(U.basis_lines(t))
    assert "not published" in text and "input rate" in text and "peak" in text


def test_the_usage_command_prints_the_basis_and_the_key_header_label(monkeypatch, capsys):
    from meshpool_harness import cli_app, usage_view
    summ = {"usage": {"total": dict(U._empty_bucket(), calls=2, est_calls=1, cost=0.5), "by_model": {}},
            "key": {"spend": 1.25}}
    monkeypatch.setattr(usage_view, "summary", lambda days=30: summ)
    cli_app._usage([])
    out = capsys.readouterr().out
    assert "US dollars (USD)" in out and "1 of 2 calls are measured" in out
    assert "running total for the key, not the price of one call" in out
