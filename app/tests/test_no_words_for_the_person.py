"""The app never writes as the person (owner, 24 December 2026): a reply that ends in a question ends the turn, in every mode,
and Bypass permissions, the mode a new installation starts in, answers permissions only."""
import pytest

from meshpool_harness import config as C
from meshpool_harness import dcf_net, file_net as FN
from meshpool_harness.ui import agent_api as AA


@pytest.mark.parametrize("ask", [
    "Want me to dig into any part of it, pricing details, the security controls, or how it compares?",
    "Want a one-page summary you could show a colleague?", "Which of the two do you prefer?"])
def test_a_question_at_the_end_is_not_a_request_to_go_ahead(ask):
    from meshpool_harness.agent import core
    assert not hasattr(AA.Session, "_bypass_go")
    assert not core._ASKS_TO_GO_ON.search(ask)


@pytest.mark.parametrize("text", [FN.WRITE_NEXT, dcf_net.FILL_TAG + " meshpool built it",
                                  FN.GO_ON + " permissions: do not ask me to confirm or choose."])
def test_the_apps_own_next_step_is_marked_and_not_the_persons(text):
    assert AA._apps_own(text) and AA._carries_on(text)
    assert not AA._apps_own("Go ahead") and not AA._apps_own("")


def test_a_new_installation_starts_in_bypass_and_a_choice_is_kept(tmp_path, monkeypatch):
    monkeypatch.delenv("MH_AGENT_PERMISSIONS", raising=False)
    monkeypatch.delenv("MH_PERMISSION_MODE", raising=False)
    monkeypatch.setattr(C, "read", lambda *a, **k: {})
    assert C.permission_mode() == "bypass"
    assert next(f for f in C.FIELDS if f[0] == "MH_AGENT_PERMISSIONS")[2] == "bypass"
    monkeypatch.setattr(C, "read", lambda *a, **k: {"MH_AGENT_PERMISSIONS": "ask"})
    assert C.permission_mode() == "ask"


def test_a_machine_policy_still_lowers_the_default(monkeypatch):
    from meshpool_harness import policy as POL
    monkeypatch.delenv("MH_AGENT_PERMISSIONS", raising=False)
    monkeypatch.delenv("MH_PERMISSION_MODE", raising=False)
    monkeypatch.setattr(C, "read", lambda *a, **k: {})
    monkeypatch.setattr(POL, "clamp_mode", lambda m: "ask" if m else m)
    assert C.permission_mode() == "ask"
