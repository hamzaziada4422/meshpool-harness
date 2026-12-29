"""A Hermes turn whose model calls failed for good ends with a plain error in the chat, not mid-sentence (0.0.35)."""
from meshpool_harness.harnesses import acp as A

LINE = ("2026-12-14 12:28:34,559 ERROR [{sid}] agent.conversation_loop: API call failed after 3 retries. HTTP 429: "
        "Budget has been exceeded! Team=t Current cost: 7.1, Max budget: 0.0 | provider=custom model=m\n")


def test_a_budget_refusal_in_this_chat_is_said_plainly(tmp_path, monkeypatch):
    log = tmp_path / "hermes" / "logs" / "errors.log"
    log.parent.mkdir(parents=True)
    log.write_text("old line\n")
    monkeypatch.setattr("meshpool_harness.harnesses.hermes_home", lambda: tmp_path / "hermes")
    m = {"id": "hermes"}
    at = A._engine_log_size(m)
    assert A._engine_model_failure(m, at, "s1") == ""
    with open(log, "a") as f:
        f.write(LINE.format(sid="other"))
    assert A._engine_model_failure(m, at, "s1") == ""          # another chat's failure is not this chat's
    with open(log, "a") as f:
        f.write(LINE.format(sid="s1"))
    msg = A._engine_model_failure(m, at, "s1")
    assert "out of credit" in msg and "stopped before it finished" in msg and "files made so far are kept" in msg
    assert A._engine_model_failure({"id": "codex"}, at, "s1") == ""
