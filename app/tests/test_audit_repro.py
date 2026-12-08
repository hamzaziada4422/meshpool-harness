"""Repro tests for the 2026-12-08 finance and privacy audit.

These tests encode the contract a buyer can trust. They fail on the current tree on purpose.
Do not weaken them to match today's behavior. The write-up is AUDIT_RESULTS.md at the repo root.

Run from app/:
  python -m pytest -q -p no:cacheprovider tests/test_audit_repro.py
"""
from __future__ import annotations

from pathlib import Path

import pytest

from meshpool_harness.core import usage as U

GW = "https://llm.meshpool.ai/v1"
APP = Path(__file__).resolve().parents[1]
SAMPLE = (
    "My name is Jane Doe, email jane.doe@company.com, phone +1 415 555 1212, "
    "ssn 123-45-6789, card 4242424242424242, key sk-abcdefghijklmnopqrstuvwxyz, "
    "path /home/jane/secret"
)


def _norm(i, o, cached=0, cw=0):
    return {"in": i, "cached": cached, "cache_write": cw, "out": o}


def _fresh_task(monkeypatch, tmp_path, raw, budget=None):
    monkeypatch.delenv("MH_BUDGET_USD", raising=False)
    if raw is not None:
        monkeypatch.setenv("MH_BUDGET_USD", raw)
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_USAGE_LEDGER", "0")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MESHPOOL_CONFIG", str(tmp_path / "missing.config"))
    U._HOME_CACHE[:] = [None, None]
    U._CFG["at"] = 0.0
    if budget is None:
        return U.start_task("audit")
    return U.start_task("audit", budget_usd=budget)


def test_gateway_does_not_invent_a_cache_discount():
    """The meshpool rate card publishes no cache price. A cached token must not be billed at input/10."""
    p = U.price_for("deepseek-v4.1-flash", GW)
    assert p["in"] == pytest.approx(0.27)
    assert p["out"] == pytest.approx(1.08)
    assert p["cached"] in (None, p["in"]), p
    cost, _src = U.cost_of("deepseek-v4.1-flash", _norm(1_000_000, 0, cached=1_000_000), GW)
    # Full published input rate, or unknown. Never the invented $0.027.
    assert cost is None or cost == pytest.approx(0.27), cost


def test_fable_5_list_price_is_the_published_lab_price():
    """Claude Fable 5 list is $10 / $50 per 1M (platform.claude.com, 2026-12-08). The table has no row, so savings are blank."""
    lp = U.list_price("claude-fable-5")
    assert lp is not None, "claude-fable-5 has no list price, so Saved vs provider list is omitted"
    assert lp["in"] == pytest.approx(10)
    assert lp["out"] == pytest.approx(50)


def test_one_hour_cache_writes_are_not_priced_as_five_minute_writes():
    """Claude Fable 5.2: 5-minute cache write is $10/MTok, 1-hour cache write is $16/MTok."""
    p = U.price_for("claude-fable-5.2")
    assert p["in"] == pytest.approx(8)
    assert p["out"] == pytest.approx(40)
    assert p["cache_write"] == pytest.approx(10)  # 5-minute write, already in the table
    one_hour = p.get("cache_write_1h")
    assert one_hour == pytest.approx(16), p


def test_default_spend_cap_is_one_dollar_when_unset(monkeypatch, tmp_path):
    """A new install must stop a task at a small cap. Unset must not mean unlimited."""
    t = _fresh_task(monkeypatch, tmp_path, None)
    assert t.budget == pytest.approx(1.0), t.budget


@pytest.mark.parametrize("raw", ["not-a-number", "-5", ""])
def test_bad_spend_cap_does_not_turn_the_cap_off(monkeypatch, tmp_path, raw):
    t = _fresh_task(monkeypatch, tmp_path, raw)
    assert t.budget == pytest.approx(1.0), (raw, t.budget)


def test_reserve_refuses_before_a_call_whose_estimate_exceeds_the_cap(monkeypatch, tmp_path):
    t = _fresh_task(monkeypatch, tmp_path, None, budget=0.01)
    with pytest.raises(U.BudgetExceeded):
        U.reserve("claude-opus-5.5", request_chars=300_000, max_tokens=4096, task=t)


def test_personal_data_is_removed_from_text_that_can_leave_the_machine():
    from meshpool_harness.redact import redact
    out = redact(SAMPLE)
    for secret in ("jane.doe@company.com", "415 555 1212", "123-45-6789", "4242424242424242", "/home/jane/secret"):
        assert secret not in out, out
    assert "sk-abcdefghijklmnopqrstuvwxyz" not in out


def test_usage_page_shows_when_the_gateway_costs_more_than_list():
    app_js = (APP / "meshpool_harness" / "ui" / "app.js").read_text(encoding="utf-8")
    settings_js = (APP / "meshpool_harness" / "ui" / "settings.js").read_text(encoding="utf-8")
    assert "t.saved > 0" not in app_js
    assert "saved > 0" not in settings_js
