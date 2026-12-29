"""A chat keeps its chosen reasoning effort when it moves to another agent (Session.handoff)."""
import pytest

from meshpool_harness.ui import agent_api as A
from ws23_kit import home, new_chat, proj  # noqa: F401

STUB_OUTSIDE = {"id": "stub-outside", "name": "Stub Outside", "type": "acp", "available": True, "ready": True}


@pytest.fixture(autouse=True)
def no_bg_mcp(monkeypatch):
    monkeypatch.setattr(A.Session, "_start_mcp", lambda self: self._mcp_ready.set())


def _stub_outside(monkeypatch, *, fail=False):
    created = []

    class StubOutside:
        effort = ""

        def __init__(self, manifest, workdir, session_id="", **kw):
            self.manifest, self.workdir, self.id = manifest, workdir, session_id
            self.always = set()
            self.calls = []
            self.saved = False
            created.append(self)

        def set_effort(self, level):
            self.calls.append(("set_effort", level))
            if fail:
                raise RuntimeError("effort failed")
            self.effort = level

        def save(self):
            self.calls.append(("save", self.effort))
            self.saved = True

        def close(self):
            pass

    real_get = A.HR.get
    monkeypatch.setattr(A.HR, "get", lambda hid, model=None: dict(STUB_OUTSIDE) if hid == "stub-outside"
                        else real_get(hid, model))
    monkeypatch.setattr(A, "ACPAgent", StubOutside)
    return created


def test_high_effort_survives_move_to_other_own_agent(proj):
    s = new_chat(proj, harness="meshpool-work", effort="high")
    old = s.agent
    assert s.effort == "high" and old.effort == "high"

    s.handoff("meshpool-code", "switch to code")

    assert s.agent is not old and s.harness["id"] == "meshpool-code"
    assert s.effort == "high" and s.agent.effort == "high"


def test_high_effort_survives_move_to_outside_agent(monkeypatch, proj):
    created = _stub_outside(monkeypatch)
    s = new_chat(proj, harness="meshpool-work", effort="high")

    s.handoff("stub-outside", "move to outside")

    assert len(created) == 1 and s.agent is created[0] and s.harness["id"] == "stub-outside"
    assert s.effort == "high" and s.agent.effort == "high"
    # _apply_effort must run before a.save()
    assert s.agent.calls == [("set_effort", "high"), ("save", "high")]


def test_empty_effort_stays_empty(monkeypatch, proj):
    created = _stub_outside(monkeypatch)
    s = new_chat(proj, harness="meshpool-work")
    assert s.effort == "" and s.agent.effort == ""

    s.handoff("meshpool-code", "switch to code")
    assert s.effort == "" and s.agent.effort == ""

    s.handoff("stub-outside", "move to outside")
    assert len(created) == 1 and s.agent is created[0]
    assert s.effort == "" and s.agent.effort == ""
    assert s.agent.calls == [("save", "")]


def test_raising_set_effort_does_not_stop_move(monkeypatch, proj):
    created = _stub_outside(monkeypatch, fail=True)
    logged = []
    real_swallowed = A.swallowed
    monkeypatch.setattr(A, "swallowed", lambda e, where: (logged.append((type(e).__name__, where)), real_swallowed(e, where)))
    s = new_chat(proj, harness="meshpool-work", effort="high")

    s.handoff("stub-outside", "move to outside")

    assert len(created) == 1 and s.agent is created[0] and s.harness["id"] == "stub-outside"
    assert s.agent.saved is True
    assert s.agent.calls == [("set_effort", "high"), ("save", "high")]
    assert any(e.get("handoff", {}).get("harness") == "stub-outside" for e in s.events)
    assert ("RuntimeError", "ui.agent_api.Session.handoff") in logged


def test_off_is_not_sent_to_an_outside_agent_by_a_move(monkeypatch, proj):
    """It has no "say nothing" of its own: the agent would send a level that not every model takes."""
    created = _stub_outside(monkeypatch)
    s = new_chat(proj, harness="meshpool-work", effort="off")
    s.handoff("stub-outside", "move to outside")
    assert created[0].calls == [("save", "")] and s.effort == "off"

    s.handoff("meshpool-code", "back")
    assert s.agent.effort == "off"
