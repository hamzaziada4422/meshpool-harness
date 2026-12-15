"""Repros for AUDIT_RESULTS_GROK.md. These assert the behavior a release needs, so they fail on
the current tree. They do not change the app.

    cd app && python -m pytest -q tests/test_audit_finance_grok_repro.py -p no:cacheprovider
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "app"))

import pytest

GW = "https://llm.meshpool.ai/v1"
UI = Path(__file__).resolve().parents[2] / "app" / "meshpool_harness" / "ui" / "settings.js"


def _usage(monkeypatch, tmp_path):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path))
    monkeypatch.setenv("MH_ENDPOINT_PRICES", "0")
    monkeypatch.setenv("MH_USAGE_LEDGER", "0")
    monkeypatch.delenv("MH_BUDGET_USD", raising=False)
    monkeypatch.delenv("MH_BUDGET_PRICES", raising=False)
    monkeypatch.delenv("MH_PRICES", raising=False)
    from meshpool_harness.core import usage as U
    return U


def test_default_task_budget_is_about_five_dollars(monkeypatch, tmp_path):
    """Owner, Dec 2026 (0.0.36): "remove any USD limit or any token limit for any run". A new install has no cap; an
    amount typed in Settings is one."""
    U = _usage(monkeypatch, tmp_path)
    assert U.start_task(chat="fresh-user").budget == 0
    monkeypatch.setenv("MH_BUDGET_USD", "5")
    assert U.start_task(chat="fresh-user").budget == pytest.approx(5.0)


def test_reserve_refuses_a_call_whose_estimate_already_exceeds_the_cap(monkeypatch, tmp_path):
    """The cap must stop a call before it is sent when the estimate alone is over the limit.

    claude-fable-5-2 output is $40 per 1M tokens. 3,000 output tokens are $0.12, which is
    already over a $0.10 cap. Today reserve() allows that call.
    """
    U = _usage(monkeypatch, tmp_path)
    task = U.start_task(chat="cap", budget_usd=0.10)
    with pytest.raises(U.BudgetExceeded):
        U.reserve("claude-fable-5-2", request_chars=10, max_tokens=3000, task=task)


def test_grade_cannot_spend_a_second_cap(monkeypatch, tmp_path):
    """agent_guards.grade_now starts a new root task. That task must not get a fresh cap."""
    U = _usage(monkeypatch, tmp_path)
    monkeypatch.setenv("MH_BUDGET_USD", "5")
    parent = U.start_task(chat="same-chat")
    # 130,000 output tokens * $40 / 1M = $5.20, over a $5 cap.
    U.record("claude-fable-5-2", {"input_tokens": 0, "output_tokens": 130_000}, task=parent)
    assert parent.spent() > parent.budget
    grade = U.start_task(chat="same-chat", label="grade")
    with pytest.raises(U.BudgetExceeded):
        U.reserve("deepseek-v4.1-flash", request_chars=10, max_tokens=16, base=GW, task=grade)


def test_host_card_does_not_invent_a_cache_price(monkeypatch, tmp_path):
    """llm.meshpool.ai's published card has no cache price for deepseek-v4.1-flash.

    Official DeepSeek off-peak cache hit is $0.003 per 1M (api-docs.deepseek.com, 2026-12-08).
    A missing card price must stay unknown, or use that official hit rate. It must not become
    input/10 ($0.027) and input*1.25 ($0.3375).
    """
    U = _usage(monkeypatch, tmp_path)
    p = U.price_for("deepseek-v4.1-flash", GW)
    assert p["cached"] in (None, 0.003)
    assert p["cache_write"] in (None, 0.15)


def test_savings_line_shows_a_loss(monkeypatch, tmp_path):
    """The usage page must say when calls cost more than list. settings.js drops saved <= 0."""
    text = UI.read_text(encoding="utf-8")
    assert "saved > 0" not in text


def test_personal_data_is_scrubbed(monkeypatch):
    """Emails, phones, SSNs and card numbers must not survive the scrub used on shown text."""
    monkeypatch.delenv("MH_REDACT", raising=False)
    from meshpool_harness.redact import redact
    samples = {
        "sam.rivera@acme.com": "Email sam.rivera@acme.com about the invoice",
        "555-0199": "Call +1 (415) 555-0199 tomorrow",
        "123-45-6789": "SSN 123-45-6789",
        "4111 1111 1111 1111": "Visa 4111 1111 1111 1111 exp 12/28",
    }
    for needle, text in samples.items():
        assert needle not in redact(text)


def test_receipt_shows_a_sub_cent_amount():
    """A FinOps check of a real turn costing $0.0020526 must not collapse to '<$0.01'."""
    from meshpool_harness.receipts import fmt_cost
    label = fmt_cost(0.0020526)
    assert "0.002" in label
