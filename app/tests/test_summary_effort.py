"""The summary that shortens a long chat asks for the model's lowest reasoning effort: the person waits for it."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from meshpool_harness.agent import compaction as K  # noqa: E402
from meshpool_harness.core import modelcaps as MC  # noqa: E402


class _StubClient:
    def __init__(self, reply: str = "Done: kept going.", base_url: str | None = None):
        self.reply = reply
        self.base_url = base_url
        self.calls: list[dict] = []

    def chat(self, **kw):
        self.calls.append(kw)
        return {"choices": [{"message": {"content": self.reply}}]}


def _steps():
    return [
        {"role": "assistant", "content": "Checked the parser."},
        {"role": "user", "content": "Continue with tests."},
    ]


@pytest.fixture(autouse=True)
def _remote_base(monkeypatch):
    monkeypatch.setenv("MESHPOOL_BASE_URL", "https://llm.meshpool.ai/v1")
    MC.reset()


def test_summary_sends_lowest_effort_for_model_with_levels(monkeypatch):
    monkeypatch.setenv("MH_REASONING_EFFORT", "high")
    stub = _StubClient("Done: migrated.")
    out = K.summarize(_steps(), "Migrate billing", client=stub, model="deepseek-v4.1-flash")
    assert out == "Done: migrated."
    assert len(stub.calls) == 1
    assert stub.calls[0].get("extra") == {"reasoning_effort": "low"}


def test_summary_omits_effort_for_model_without_levels(monkeypatch):
    stub = _StubClient("Done: plain.")
    out = K.summarize(_steps(), "Migrate billing", client=stub, model="plain-model")
    assert out == "Done: plain."
    assert len(stub.calls) == 1
    assert "reasoning_effort" not in (stub.calls[0].get("extra") or {})
    assert "extra" not in stub.calls[0]

    monkeypatch.setenv("MESHPOOL_BASE_URL", "http://127.0.0.1:11434/v1")
    MC.reset()
    local_stub = _StubClient("Done: local.")
    assert K.summarize(_steps(), "Migrate billing", client=local_stub, model="deepseek-v4.1-flash") == "Done: local."
    assert "reasoning_effort" not in (local_stub.calls[0].get("extra") or {})


def test_summary_succeeds_when_capability_lookup_fails(monkeypatch):
    def boom(*_a, **_kw):
        raise RuntimeError("caps unavailable")

    monkeypatch.setattr(MC, "resolve", boom)
    stub = _StubClient("Done: fallback.")
    out = K.summarize(_steps(), "Migrate billing", client=stub, model="deepseek-v4.1-flash")
    assert out == "Done: fallback."
    assert len(stub.calls) == 1
    assert "reasoning_effort" not in (stub.calls[0].get("extra") or {})


def test_summary_preserves_request_fields_and_compact_settings(monkeypatch):
    monkeypatch.setenv("MH_COMPACT_PROMPT", "Keep error codes.")
    monkeypatch.setenv("MH_MODEL_FAST", "deepseek-v4.1-flash")
    stub = _StubClient("Done: parser fixed.")
    out = K.summarize(_steps(), "Fix parser", client=stub)
    assert out == "Done: parser fixed."
    call = stub.calls[0]
    assert call["model"] == "deepseek-v4.1-flash"
    assert call["max_tokens"] == K.budgets(None)["reply"]
    assert call["temperature"] == 0.1
    assert call["task_id"] == "compact"
    assert call["role"] == "worker"
    assert call["messages"][0]["role"] == "system"
    assert call["messages"][0]["content"].startswith("Keep error codes.")
    assert call["messages"][1]["role"] == "user"
    assert "Fix parser" in call["messages"][1]["content"]
    assert call["extra"] == {"reasoning_effort": "low"}

    monkeypatch.setenv("MH_COMPACT_MODEL", "0")
    off_stub = _StubClient("unused")
    assert K.summarize(_steps(), "Fix parser", client=off_stub) == ""
    assert off_stub.calls == []


@pytest.mark.parametrize("off", ["", "off"])
@pytest.mark.parametrize("model", ["gpt-5.4", "gpt-5-pro", "openai/o3-pro", "o3"])
def test_a_model_that_does_not_think_at_high_by_itself_is_asked_as_before(monkeypatch, model, off):
    """Some of them do not think at all when nothing is said, others refuse "low": nothing to win, thinking to lose."""
    monkeypatch.setenv("MH_REASONING_EFFORT", off)
    stub = _StubClient()
    assert K.summarize(_steps(), "t", client=stub, model=model) and "extra" not in stub.calls[0]


@pytest.mark.parametrize("base", ["https://mine.services.ai.azure.com/models", "https://api.deepseek.com/v1", "https://notmeshpool.ai/v1"])
def test_another_service_is_asked_as_before(monkeypatch, base):
    """The same model takes other levels elsewhere, and one refusal is remembered for the chat's own level too."""
    monkeypatch.setenv("MESHPOOL_BASE_URL", base)
    MC.reset()
    stub = _StubClient()
    assert K.summarize(_steps(), "t", client=stub, model="deepseek-v4.1-flash") and "extra" not in stub.calls[0]


def test_a_profile_that_says_no_thinking_levels_counts_for_the_summary_too(monkeypatch):
    from meshpool_harness import profiles as P
    monkeypatch.setattr(P, "for_model", lambda model, override=None: {"name": "mine", "caps": {"reasoning": "none"}})
    stub = _StubClient()
    assert K.summarize(_steps(), "t", client=stub, model="deepseek-v4.1-flash") and "extra" not in stub.calls[0]


@pytest.mark.parametrize("caps", ["", '{"reasoning":"effort","efforts":["low","medium","high"]}'])
def test_a_chatgpt_sign_in_writes_its_summary_as_it_did(monkeypatch, caps):
    """No level is sent, and nothing is started to look one up: the relay is there for outside agents."""
    from meshpool_harness.core import chatgpt_relay
    started = []
    monkeypatch.setattr(chatgpt_relay, "ensure", lambda: started.append(1) or ("https://relay.example/v1", "t"))
    monkeypatch.setenv("MH_CAPS", caps)
    stub = _StubClient()
    assert K.summarize(_steps(), "t", client=stub, model="chatgpt:gpt-5.4")
    assert "extra" not in stub.calls[0] and not started
