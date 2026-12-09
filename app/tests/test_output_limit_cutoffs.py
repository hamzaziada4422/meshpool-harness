"""Replies must not be cut at a hidden 8,192-token limit, and a cut reply is never passed on as if it were whole."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest  # noqa: E402

from meshpool_harness import profiles  # noqa: E402
from meshpool_harness.core import wire  # noqa: E402


@pytest.mark.parametrize("model,least", [("claude-sonnet-5-5", 32000), ("deepseek-v4.1-flash", 16384),
                                         ("gpt-5", 16384), ("some-unknown-model", 16384)])
def test_profiles_do_not_cap_replies_at_8192(model, least):
    lim = (profiles.for_model(model).get("limits") or {}).get("max_output_tokens")
    assert lim >= least


def test_responses_api_incomplete_reply_is_a_length_cut():
    done = {"status": "completed", "output": [{"type": "message", "content": [{"type": "output_text", "text": "ok"}]}]}
    cut = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
           "output": [{"type": "message", "content": [{"type": "output_text", "text": "half"}]}]}
    assert wire.from_responses(done)["choices"][0]["finish_reason"] == "stop"
    assert wire.from_responses(cut)["choices"][0]["finish_reason"] == "length"


def test_responses_api_content_filter_is_not_called_a_length_cut():
    p = {"status": "incomplete", "incomplete_details": {"reason": "content_filter"}, "output": []}
    assert wire.from_responses(p)["choices"][0]["finish_reason"] != "length"


def test_orphaned_libreoffice_is_looked_for_while_the_app_runs(monkeypatch):
    import threading
    from meshpool_harness import lo_shared
    calls, stop = [], threading.Event()
    monkeypatch.setattr(lo_shared, "reap", lambda: (calls.append(1), len(calls) >= 3 and stop.set()))
    lo_shared.reap_forever(interval=0.01, stop=stop)
    assert len(calls) >= 3
