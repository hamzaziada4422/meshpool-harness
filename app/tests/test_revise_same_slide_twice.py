"""A deck revised twice keeps both changes, also one built by a version that signed less, and one edited by hand between."""
import json
import shutil

import pytest
from pptx import Presentation
from test_phase2_routes import ASK, FACTS, Writer, offline  # noqa: F401 - offline is a fixture

from engines.forge import engine as E, integrity as INT


class _Reviser(Writer):
    def chat(self, *, model, messages, **kw):
        if "Revise this one consulting slide" in messages[0]["content"]:
            b = json.loads(messages[-1]["content"].split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
            b["tiers"][self.which]["basis"] = self.word
            return {"choices": [{"message": {"content": json.dumps(b)}, "finish_reason": "stop"}]}
        return super().chat(model=model, messages=messages, **kw)


def _words(p):
    return " ".join(s.text_frame.text for sl in Presentation(str(p)).slides for s in sl.shapes if s.has_text_frame)


@pytest.mark.parametrize("between", ["nothing", "older version", "edited by hand"])
def test_the_second_revision_keeps_the_first(tmp_path, offline, monkeypatch, between):  # noqa: F811
    proj, jobs = tmp_path / "proj", tmp_path / "jobs"
    proj.mkdir()
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    w, first = _Reviser(), jobs / "20261130-100000-slides-a"
    first.mkdir(parents=True)
    deck = proj / "egypt.pptx"
    shutil.copy2(E.solve(ASK + FACTS, workdir=str(first), task_id="t", client=w, files=[])["artifacts"][0], deck)
    (first / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    for k, (which, word) in enumerate([(2, "FIRST revision by 2028"), (1, "SECOND revision")], 1):
        w.which, w.word = which, word
        d = jobs / f"20261130-10{k}000-slides-r"
        d.mkdir()
        assert E.solve(f"[revise deck: {deck}] [slides: 1] change the wording", workdir=str(d), task_id=f"r{k}", client=w, files=[str(deck)])["ok"]
        (d / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
        assert E.source_run(deck, jobs) == d
        if between == "older version" and k == 1:                   # it signed the figures of a revision, not its plan
            (d / "slides.json.sig").unlink()
        if between == "edited by hand" and k == 1:
            p = Presentation(str(deck))
            p.core_properties.title = "Mine"
            p.save(str(deck))
    t = _words(deck)
    assert "FIRST" in t and "SECOND" in t
    (d / "slides.json").write_text((d / "slides.json").read_text().replace("SECOND", "MADE UP"))
    assert E.source_run(deck, jobs) != d                            # a plan changed after the build is not the deck's plan


def test_a_deck_edited_in_its_own_folder_still_has_its_record(tmp_path):
    import test_check_integrity as TC
    deck = tmp_path / "Deck.pptx"
    TC._deck(deck)
    (tmp_path / "storyline.json").write_text("{}"), (tmp_path / "provenance.json").write_text("{}")
    INT.seal(deck)
    p = Presentation(str(deck))
    p.core_properties.title = "Mine"
    p.save(str(deck))
    assert not INT._record_gone(deck)
    (tmp_path / "provenance.json").write_text('{"slides": {}}')
    assert INT._record_gone(deck)
