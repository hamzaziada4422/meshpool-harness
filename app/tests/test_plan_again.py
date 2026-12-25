"""Another limit or another decision means other pages, planned from the record; pages come out only when the person names them."""
import copy
import json
import shutil
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path[:0] = [str(Path(__file__).parent), str(Path(__file__).resolve().parents[1])]

import decision_briefs as B                                 # noqa: E402
import test_decision_pages as TP                            # noqa: E402
from engines.forge import decide as DE, engine as E         # noqa: E402
from meshpool_harness.agent import office_mcp_server as OM  # noqa: E402


def built(tmp_path, brief):
    """A chat's folder with a deck built from the record, as the app leaves it."""
    jobs = tmp_path / ".meshpool" / "office-jobs"
    TP.sheet(brief, tmp_path)
    run = jobs / "job1"
    run.mkdir(parents=True)
    from engines.forge import build as BU
    res = BU.build(TP.told(brief), str(run), brief["limit"], client=TP.Writer({"pages": brief["pages"]}), project=str(tmp_path), research=False)
    deck = tmp_path / "pages.pptx"
    shutil.copy2(res["pptx"], deck)
    (run / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    new = jobs / "job2"
    new.mkdir()
    return deck, run, new


def test_a_changed_decision_plans_the_pages_again_and_keeps_the_rest(tmp_path):
    deck, _run, new = built(tmp_path, B.TREASURY)
    brief = copy.deepcopy(B.TREASURY)
    brief["decisions"][0]["answer"] = "Draw $12.0 million of the credit line in week 6"
    page = copy.deepcopy(brief["pages"][0])
    page["title"] = page["title"].replace("$10 million", "$12 million")
    TP.sheet(brief, tmp_path)
    w = TP.Writer({"pages": [page]})
    res = E.revise_deck("Make the draw $12 million", str(deck), workdir=str(new), task_id="t", client=w, root=str(tmp_path))
    assert "because a decision it carries has changed" in res["answer"] and res["artifacts"] == [str(deck)]
    assert " ".join(Presentation(deck).slides[0].shapes.title.text_frame.text.split()) == page["title"] and len(Presentation(deck).slides) == 1
    system_user = w.said[0][1]
    assert "THE PAGES AS THEY ARE" in system_user and "Make the draw $12 million" in system_user and "stays word for word" in system_user
    assert not list(tmp_path.glob("*updated*"))              # one file under one name


def test_a_shorter_limit_is_a_new_plan_never_the_old_pages_cut(tmp_path):
    deck, run, new = built(tmp_path, B.LENDING)
    one = dict(B.LENDING, limit=1)
    page = copy.deepcopy(B.LENDING["pages"][0])
    page["decisions"] = ["d1", "d2"]
    page["side"][1]["lines"].append("Price: 4.25% over Euribor and a 1.50% fee; worst case a 4.1% return")
    TP.sheet(one, tmp_path)
    w = TP.Writer({"pages": [page]})
    res = E.revise_deck("one slide only please", str(deck), workdir=str(new), task_id="t", client=w, root=str(tmp_path))
    assert "the length asked for is 1 slide and the deck has 2" in res["answer"]
    assert len(Presentation(deck).slides) == 1
    assert "THE PAGES AS THEY ARE" not in w.said[0][1] and "What was asked at first" in w.said[0][1]
    assert DE.planned(new)["limit"] == 1


def test_when_a_new_plan_is_due(tmp_path):
    sh = {"files": [{"kind": "deck", "limit": 2, "unit": "slide", "hard": True}], "decisions": B.LENDING["decisions"]}
    plain = [{"archetype": "grid"}] * 12
    assert DE.due(tmp_path, plain, sh)["slides"] == 2
    assert DE.due(tmp_path, plain, None) is None and DE.due(tmp_path, plain[:2], sh) is None
    (tmp_path / "decided.json").write_text(json.dumps({**DE.settings(sh, 2), "pages": [1, 2]}))
    pages = [{"archetype": "decision"}] * 2
    assert DE.due(tmp_path, pages, sh) == {"slides": 2, "why": "", "before": [1, 2]}
    assert DE.due(tmp_path, [{"archetype": "cover"}, *pages[:1]], sh) is None
    other = copy.deepcopy(sh)
    other["decisions"][0]["answer"] = "Decline"
    assert "decision" in DE.due(tmp_path, pages, other)["why"]


@pytest.mark.parametrize("asked, limit, cut", [("it says max 2 slides", 2, False), ("take out slides 3 and 4", 2, True), ("take out the last one", None, True)])
def test_pages_come_out_only_when_the_person_names_them(asked, limit, cut, tmp_path, monkeypatch):
    prs = Presentation()
    for _ in range(4):
        prs.slides.add_slide(prs.slide_layouts[5])
    f = tmp_path / "board.pptx"
    prs.save(f)
    if limit:
        TP.sheet(dict(B.LENDING, limit=limit), tmp_path)
    monkeypatch.setattr(OM, "_project", lambda: tmp_path)
    monkeypatch.setattr(OM._CALL, "asked", asked, raising=False)
    ops = [{"op": "delete_slide", "slide": 4}, {"op": "delete_slide", "slide": 3}]
    text, err = OM.edit_office_file(str(f), ops)
    assert len(Presentation(f).slides) == (2 if cut else 4), text
    if not cut:
        assert err and "revise_slides" in text and "The length asked for is 2 slides and board.pptx has 4" in text
