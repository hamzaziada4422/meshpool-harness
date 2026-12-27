"""T2, 0.0.52: the rules in agent/core.py that answer a tool call with "Not run" were each written after one bad chat,
and stop ordinary requests too. Each test here replays one such request (tests/refusal_bank.py) through a real turn with
scripted calls. The last tests hold what the rules are for: loops, a check that is faked, a slide drawn as a picture."""
from __future__ import annotations

import pytest

from tests.refusal_bank import BANK, STILL
from tests.refusal_replay import replay, stopped


@pytest.mark.parametrize("case", BANK, ids=[c.id for c in BANK])
def test_an_ordinary_request_is_not_stopped(case, tmp_path, monkeypatch):
    assert not stopped(replay(case, tmp_path, monkeypatch))


@pytest.mark.parametrize("case", STILL, ids=[c.id for c in STILL])
def test_what_a_rule_is_for_is_still_stopped(case, tmp_path, monkeypatch):
    results = replay(case, tmp_path, monkeypatch)
    assert stopped(results[-1:]), results[-1]
