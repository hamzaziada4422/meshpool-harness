"""The MD's standing supervision of a deck: one-on-one on the storyline, with the engagement in view."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from engines.review import deck_md as DM  # noqa: E402
from engines.review import engagement as EG  # noqa: E402

STORY = {"slides": [{"node": "n1", "title": "Revenue is $6.1B", "archetype": "chart", "evidence": ["F1"]}]}


def test_consult_sees_the_engagement_and_notes_its_verdict(tmp_path, monkeypatch):
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "mh"))
    (tmp_path / "mh").mkdir()
    proj = tmp_path / "proj"
    proj.mkdir()
    EG.note(proj, "plan", "DCF assumes 9% WACC", "dcf")
    seen = {}

    def call(system, user, tid, budget):
        seen["user"] = user
        return {"accept": False, "objections": [{"slide": "n1", "issue": "title is a label", "fix": "state the answer"}]}
    res = DM.story_consult(call, STORY, "Value Autodesk", proj)
    assert "DCF assumes 9% WACC" in seen["user"] and res["accept"] is False
    assert "title is a label" in EG.view(proj)
    panel = DM.as_panel(res)
    assert panel["issues"][0]["fix"] == "state the answer" and panel["reviews"] == []


def test_consult_failure_and_switch_off_are_harmless(monkeypatch):
    def boom(*a):
        raise RuntimeError("no model")
    assert DM.story_consult(boom, STORY, "x") == {}
    monkeypatch.setenv("MH_CONSULT", "0")
    assert DM.story_consult(lambda *a: {"accept": True}, STORY, "x") == {}
