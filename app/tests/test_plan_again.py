"""Another limit or another decision means other pages, planned from the record; pages come out only when the person names them."""
import copy
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches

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
    sh = {"files": [{"id": "f1", "kind": "deck", "what": "slides", "limit": 2, "unit": "slide", "hard": True}], "decisions": B.LENDING["decisions"]}
    plain = [{"archetype": "grid"}] * 12
    assert DE.due(tmp_path, plain, sh)["slides"] == 2
    assert DE.due(tmp_path, plain, None) is None and DE.due(tmp_path, plain[:2], sh) is None
    (tmp_path / "decided.json").write_text(json.dumps({**DE.settings(sh, 2), "pages": [1, 2]}))
    pages = [{"archetype": "decision"}] * 2
    again = DE.due(tmp_path, pages, sh)                      # nothing in the record changed: the person's words decide (touch.read)
    assert (again["slides"], again["why"], again["before"], again["sure"]) == (2, "", [1, 2], False)
    three = [*pages, {"archetype": "decision"}]              # a slide of their own over the limit is no request for a new plan
    assert not DE.due(tmp_path, three, sh)["why"]
    shorter = {**sh, "files": [dict(sh["files"][0], limit=1)]}
    assert DE.due(tmp_path, pages, shorter)["sure"] and not DE.due(tmp_path / "none", plain, sh)["sure"]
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


# a deck that is there is changed where the request says so, and nowhere else
def slide_xml(deck):
    with zipfile.ZipFile(deck) as z:
        part = Presentation(deck).part                       # before .slides, which renames the parts in memory
        names = [str(part.related_part(i.rId).partname)[1:] for i in part._element.sldIdLst]
        return [hashlib.sha1(z.read(n)).hexdigest() for n in names]


def by_hand(deck, box=True, own=False):
    """What a person does in PowerPoint: a condition reworded, a note added, a box moved, a slide of their own."""
    p = Presentation(deck)
    s = p.slides[0]
    par = next(q for sh in s.shapes if sh.has_text_frame for q in sh.text_frame.paragraphs if "reserve" in q.text)
    par.runs[0].text = "HAND EDIT: Talmere signs a €5.5 million reserve"
    for r in par.runs[1:]:
        r.text = ""
    if box:
        tb = s.shapes.add_textbox(Inches(9.5), Inches(6.0), Inches(3), Inches(.5))
        tb.name, tb.text_frame.text = "My note", "HAND ADDED: agreed with legal on Monday"
        s.shapes.title.left += Inches(0.4)
    if own:
        p.slides.add_slide(s.slide_layout).shapes.title.text = "MY OWN SLIDE: questions from legal"
    p.save(deck)


def words_of(deck):
    return "\n".join(sh.text_frame.text for s in Presentation(deck).slides for sh in s.shapes if sh.has_text_frame)


@pytest.mark.parametrize("own", [False, True])
def test_a_typo_is_one_word_and_everything_done_by_hand_stays(own, tmp_path):
    deck, _run, new = built(tmp_path, B.LENDING)
    by_hand(deck, own=own)
    was, where = slide_xml(deck), Presentation(deck).slides[0].shapes.title.left
    line = B.LENDING["pages"][1]["side"][1]["head"]
    w = TP.Writer(touch={"edits": [{"op": "replace_text", "slides": [2], "find": line, "replace": line + "s"}, {"op": "replace_text", "slides": [1], "find": "HAND", "replace": "x"}]})
    res = E.revise_deck("just fix the typo on slide 2", str(deck), workdir=str(new), task_id="t", client=w, root=str(tmp_path))
    assert w.tasks == ["t-touch"] and "HAND EDIT" in w.touched and res["ok"], res["answer"]
    now = slide_xml(deck)
    assert now[0] == was[0] and now[2:] == was[2:] and now[1] != was[1] and line + "s" in words_of(deck)
    assert "HAND EDIT" in words_of(deck) and "HAND ADDED" in words_of(deck) and Presentation(deck).slides[0].shapes.title.left == where
    assert "HAND EDIT" in res["answer"] and "slide 1, which you did not name" in res["answer"] and res["artifacts"] == [str(deck)]


def test_one_new_figure_goes_into_the_chart_and_the_words(tmp_path):
    deck, _run, new = built(tmp_path, B.TREASURY)
    p = Presentation(deck)
    ch = next(sh for sh in p.slides[0].shapes if sh.has_chart)
    cats, vals = list(ch.chart.plots[0].categories), list(ch.chart.plots[0].series[0].values)
    vals[8] = 5.7
    names = {s.name: list(s.values) for q in ch.chart.plots for s in q.series}
    names[ch.chart.plots[0].series[0].name] = vals
    w = TP.Writer(touch={"edits": [{"op": "set_chart_data", "slide": 1, "shape": ch.name, "categories": cats, "series": names}], "left": ["The lowest week follows from it"]})
    res = E.revise_deck("Week 9 is 5.7, not 6.1", str(deck), workdir=str(new), task_id="t", client=w, root=str(tmp_path))
    after = next(sh for sh in Presentation(deck).slides[0].shapes if sh.has_chart).chart
    assert list(after.plots[0].series[0].values)[8] == 5.7 and "The lowest week follows from it" in res["answer"], res["answer"]
    from pptx.oxml.ns import qn
    assert "6.1" not in " ".join(t.text or "" for t in after._chartSpace.iter(qn("a:t"))), "a label still says the old figure"


def test_nothing_asked_that_can_be_read_leaves_the_file_alone(tmp_path):
    deck, _run, new = built(tmp_path, B.LENDING)
    by_hand(deck)
    was = deck.read_bytes()
    res = E.revise_deck("hmm, the second one", str(deck), workdir=str(new), task_id="t", client=TP.Writer(touch={"edits": [], "why": "It is not clear which part you mean"}), root=str(tmp_path))
    assert deck.read_bytes() == was and not res["ok"] and "not clear which part you mean" in res["answer"]


def test_a_changed_decision_changes_its_slide_and_no_other(tmp_path):
    deck, run, new = built(tmp_path, B.LENDING)
    p = Presentation(deck)
    p.slides[0].shapes.add_textbox(Inches(9.5), Inches(6.0), Inches(3), Inches(.5)).text_frame.text = "HAND ADDED: agreed with legal"
    p.save(deck)
    was = slide_xml(deck)
    brief = copy.deepcopy(B.LENDING)
    brief["decisions"][1]["answer"] = "4.25% over Euribor and a 1.75% fee"
    pages = copy.deepcopy(brief["pages"])
    pages[1]["title"] = pages[1]["title"].replace("1.50%", "1.75%")
    pages[0]["title"] = "Another title nobody asked for on the first page of Talmere Cold Storage"
    TP.sheet(brief, tmp_path)
    res = E.revise_deck("The fee is 1.75%", str(deck), workdir=str(new), task_id="t", client=TP.Writer({"pages": pages}), root=str(tmp_path))
    assert "Planned slide 2 of pages.pptx again, because a decision it carries has changed" in res["answer"], res["answer"]
    assert slide_xml(deck)[0] == was[0] and "HAND ADDED" in words_of(deck) and "Another title" not in words_of(deck) and "1.75%" in words_of(deck)
    assert DE.planned(new)["pages"][0]["title"] == B.LENDING["pages"][0]["title"]


def test_a_new_version_never_goes_over_what_was_done_by_hand(tmp_path):
    deck, _run, new = built(tmp_path, B.LENDING)
    by_hand(deck)
    was = deck.read_bytes()
    w = TP.Writer({"pages": B.LENDING["pages"]}, touch={"edits": [], "again": True})
    res = E.revise_deck("Write the whole thing again", str(deck), workdir=str(new), task_id="t", client=w, root=str(tmp_path))
    assert deck.read_bytes() == was and res["artifacts"] != [str(deck)], res["answer"]
    assert "HAND EDIT" in w.said[0][1] and "Changed by hand in pages.pptx and not in the new version" in res["answer"] and "HAND ADDED" in res["answer"]
