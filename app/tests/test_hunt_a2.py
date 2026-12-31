"""Faults found by using the app as a customer would, round 2 (fixer A). Each test failed before its fix."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_side_call_limit import _agent, env, serve  # noqa: E402,F401 - fixtures


# ---------- a model on the person's own computer, without a key ----------------------------------------------------------
@pytest.fixture
def local(serve, tmp_path, monkeypatch):  # noqa: F811
    """A chat on a model server of this computer that needs no key: (agent, server)."""
    from meshpool_harness import providers as PV
    srv = serve()
    monkeypatch.setenv("MESHPOOL_API_KEY", "")
    monkeypatch.delenv("MH_WIRE", raising=False)
    assert PV.endpoint("key") == (srv.base, "") and PV.keyless_ok()
    return _agent(tmp_path), srv


def test_a_local_model_without_a_key_answers_side_questions(local):
    a, srv = local
    assert a.side_question("which slide is next?") == "ok"
    assert a._aux_complete("s", "u", {}, source="look") == "ok" and srv.chats == 2      # the slides against each other


def test_the_judge_of_commands_still_needs_a_key_and_so_does_a_remote_server(local, monkeypatch):
    from meshpool_harness import providers as PV
    from meshpool_harness.agent import cmd_judge as CJ
    a, srv = local
    ok, why = CJ.judge(["mkdir build"], str(a.root), lambda s, u: a._aux_complete(s, u, {}, source="command-judge"))
    assert not ok and why == "check failed: RuntimeError" and srv.chats == 0
    monkeypatch.setattr(PV, "endpoint", lambda prov: ("https://api.example.com/v1", ""))
    with pytest.raises(RuntimeError, match="no plain chat endpoint"):
        a._aux_complete("s", "u", {})
