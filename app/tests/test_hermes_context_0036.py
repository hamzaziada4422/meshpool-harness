"""Hermes compacted only at half the model's window (500k tokens on deepseek-v4.1-flash): a DCF never compacted, its
context grew to 470k and every one of 250-330 calls re-sent it (58-94M input tokens). The owner on 0.0.35: a DCF in the
desktop app "took 3 hours". prepare_hermes now caps it: old tool output pruned past 64k, the history compacted past 160k."""
import pytest

from tests.test_anthropic_harnesses import _key


def _cfg(tmp_path, monkeypatch):
    yaml = pytest.importorskip("yaml")
    from meshpool_harness import harnesses as HR
    _key(tmp_path, monkeypatch, "https://llm.meshpool.ai/v1", "openai")
    HR.prepare_hermes("key:deepseek-v4.1-flash")
    return yaml.safe_load((HR.hermes_home() / "config.yaml").read_text(encoding="utf-8"))


def test_hermes_context_is_capped(tmp_path, monkeypatch):
    for k in ("MH_HERMES_CONTEXT_TOKENS", "MH_HERMES_PRUNE_TOKENS"):
        monkeypatch.delenv(k, raising=False)
    cp = _cfg(tmp_path, monkeypatch)["compression"]
    assert cp["threshold_tokens"] == 160000 and cp["proactive_prune_tokens"] == 64000


def test_the_caps_can_be_changed_or_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_HERMES_CONTEXT_TOKENS", "200000")
    monkeypatch.setenv("MH_HERMES_PRUNE_TOKENS", "0")
    cp = _cfg(tmp_path, monkeypatch)["compression"]
    assert cp["threshold_tokens"] == 200000 and "proactive_prune_tokens" not in cp


def test_hermes_reads_the_caps(tmp_path):
    """The keys are the ones the vendored Hermes parses (agent_init._parse_compression_config)."""
    from pathlib import Path
    src = Path(__file__).resolve().parents[1] / "vendor" / "hermes" / "agent" / "agent_init.py"
    if not src.exists():
        pytest.skip("Hermes is not vendored here")
    text = src.read_text(encoding="utf-8")
    assert 'cfg.get("threshold_tokens")' in text and 'cfg.get("proactive_prune_tokens"' in text
