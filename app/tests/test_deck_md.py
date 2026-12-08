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


def test_cover_and_agenda_carry_the_governing_thought():
    from engines.forge.build import carry_answer
    deck = [{"archetype": "cover", "title": "Should we launch?"}, {"archetype": "agenda", "title": "Agenda"},
            {"archetype": "grid", "title": "x"}]
    carry_answer(deck, "Launch a gated pilot: it costs $2M and tests the one number that decides rollout.")
    assert deck[0]["subtitle"].startswith("Launch a gated pilot") and deck[1]["title"].startswith("Launch a gated")
    keep = [{"archetype": "cover", "title": "Own answer", "subtitle": "mine"}]
    carry_answer(keep, "other")
    assert keep[0]["subtitle"] == "mine"


def test_a_placeholder_figure_is_a_content_failure():
    from engines.forge.build import prose_checks
    bad = {"archetype": "grid", "title": "Approve a $X starter, capped at $Y", "parts": []}
    ok = {"archetype": "grid", "title": "Approve a $50M starter, capped at $100M", "parts": []}
    assert 1 in prose_checks([bad]) and not prose_checks([ok])
    assert 1 in prose_checks([{"archetype": "grid", "title": "Gate: cost per order at most EUR X, labour <= Z% of sales"}])
