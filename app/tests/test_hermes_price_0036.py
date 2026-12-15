"""0.0.36: Hermes reports its model as "custom:<model>" (an OpenAI-compatible endpoint). That name had no price, so the
spending limit counted it at the dearest table price: a CI Capital deck whose model calls cost about $0.30 was stopped at
the $5 limit as $11.15."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.core import usage as U  # noqa: E402

GATEWAY = "https://llm.meshpool.ai/v1"
TURN = {"in": 1094090, "cached": 357376, "cache_write": 0, "out": 4267}     # the gate turn's own usage


def test_a_custom_prefixed_model_has_the_same_price_as_the_bare_one():
    for base in (GATEWAY, ""):
        bare = U.price_for("deepseek-v4.1-flash", base)
        assert bare["source"] != "unknown"
        custom = U.price_for("custom:deepseek-v4.1-flash", base)
        assert {k: custom[k] for k in ("in", "cached", "out", "source")} == \
            {k: bare[k] for k in ("in", "cached", "out", "source")}


def test_the_gate_turn_counts_cents_against_the_limit_not_dollars(monkeypatch):
    monkeypatch.delenv("MH_BUDGET_PRICES", raising=False)
    spent = U.budget_cost("custom:deepseek-v4.1-flash", TURN)
    assert spent == U.budget_cost("deepseek-v4.1-flash", TURN)
    assert spent < 1.0                                # cents, not the $681 the dearest table price gave


def test_an_unknown_model_still_counts_at_the_dearest_price(monkeypatch):
    monkeypatch.delenv("MH_BUDGET_PRICES", raising=False)
    assert U.price_for("custom:no-such-model-xyz")["source"] == "unknown"
    assert U.budget_cost("custom:no-such-model-xyz", TURN) > 5.0          # the cap still fails safe
