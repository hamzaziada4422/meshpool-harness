"""A deck longer than three pages starts from its decisions, at the length asked for from the first step (engines/forge/build.py,
decide.lead): their pages open it, the other slides are planned around them, and nothing is planned longer and cut."""
import copy
import json

import decision_briefs as B
import test_forge_panel as FP
from pptx import Presentation
from test_decision_pages import sheet, told
from test_forge_panel import live  # noqa: F401

from engines.forge import build as BU, decide as DE

COVER = {"node": "0", "title": "Talmere: a €40 million loan", "archetype": "cover"}


def body(node, title, ev):
    return {"node": node, "section": "The loan", "title": title, "archetype": "bar_takeaway", "visual": "bar chart", "evidence": ev,
            "dashes": ["rents of €11.9m a year", "six stores let"]}


STORY = {"governing_thought": "Lend, with the reserve in place", "slides": [
    COVER, body("1.1", "Six stores pay €11.9m of rent a year", ["F1"]), body("1.2", "The largest lease ends in 2030", ["F2"]),
    body("1.3", "Three steps come before the money moves", ["F3"])]}


class Client(FP.Stub):
    """The stub of the deck tests, with an answer for the pages of the decisions."""

    def __init__(self, pages, story=STORY):
        super().__init__(FP._signoff, story=copy.deepcopy(story))
        self.pages, self.asked = pages, {}

    def chat(self, *, model, messages, **kw):
        tid = str(kw.get("task_id") or "")
        self.asked.setdefault(tid, []).append((messages[0]["content"], messages[-1]["content"]))
        if tid.endswith("-lead"):
            if self.pages is None:
                raise RuntimeError("no answer")
            return {"choices": [{"message": {"content": json.dumps({"pages": self.pages})}, "finish_reason": "stop"}]}
        return super().chat(model=model, messages=messages, **kw)


def deck(tmp_path, client, rules, limit=6, slides=10):
    brief = dict(B.LENDING, limit=limit, ask=B.LENDING["ask"].replace("two slides", f"{limit} slides"))
    sheet(brief, tmp_path)
    return BU.build(told(brief), str(tmp_path / "out"), slides, client=client, project=str(tmp_path), rules=rules, research=False, task_id="t")


def test_the_deck_opens_on_its_decisions_at_the_length_asked_for(live, tmp_path):
    c = Client(B.LENDING["pages"])
    res = deck(tmp_path, c, live)
    prs = Presentation(res["pptx"])
    kinds = [s["archetype"] for s in json.loads((tmp_path / "out" / "slides.json").read_text())]
    assert len(prs.slides) == res["slides"] == 6 == len(kinds)                    # the record's length, not the 10 it was called with
    assert kinds[:3] == ["cover", "decision", "decision"] and "executive_summary" not in kinds
    for sl, p in zip(list(prs.slides)[1:3], B.LENDING["pages"]):
        assert " ".join(sl.shapes.title.text_frame.text.split()) == p["title"]
        assert len([1 for sh in sl.shapes if sh.name.startswith("Exhibit") and sh.name.endswith("head")]) == len(p["exhibits"])
    story = json.loads((tmp_path / "out" / "storyline.json").read_text())
    assert "cut_to_fit_count" not in story                                         # planned at its length, never cut to it


def test_the_planner_knows_the_decisions_and_the_pages_that_stand(live, tmp_path):
    c = Client(B.LENDING["pages"])
    deck(tmp_path, c, live)
    sys_ = c.asked["t-story"][0][0]
    assert "Exactly 4 slides" in sys_ and "THE DECISIONS THIS DECK IS FOR" in sys_
    for d in B.LENDING["decisions"]:
        assert d["question"] in sys_ and d["worst"] in sys_
    assert B.LENDING["pages"][0]["title"] in sys_ and "Never plan an executive summary" in sys_
    assert "slide 2 (after the cover) is the executive_summary" not in sys_
    assert "They open a deck of 6 slides" in c.asked["t-lead"][0][0]


def test_what_is_wrong_with_an_opening_page_is_said_at_its_place(live, tmp_path):
    pages = copy.deepcopy(B.LENDING["pages"])
    pages[1]["side"][1]["lines"] = ["The sponsor adds €6.3 million"]
    res = deck(tmp_path, Client(pages), live)
    assert any("6.3" in m for m in res["unresolved"].get(3) or res["unresolved"].get("3") or [])


def test_a_deck_whose_opening_pages_fail_still_carries_the_decisions(live, tmp_path):
    story = copy.deepcopy(STORY)
    story["slides"] += [body("1.4", "The loss in the worst case is €7.5m", ["F4"]), body("1.5", "The margin covers the risk", ["F5"])]
    c = Client(None, story)
    res = deck(tmp_path, c, live)
    assert "THE DECISIONS THIS DECK IS FOR" in c.asked["t-story"][0][0] and "Exactly 6 slides" in c.asked["t-story"][0][0]
    assert len(Presentation(res["pptx"]).slides) == 6


def test_how_many_pages_open_it():
    sh = {"decisions": [{"id": f"d{i}", "question": "Whether to lend"} for i in range(6)]}
    assert [DE.leading(n, sh) for n in (2, 3, 4, 5, 7, 12, 30)] == [0, 0, 1, 2, 3, 4, 4]
    assert DE.leading(10, None) == 0 and DE.leading(10, {"decisions": sh["decisions"][:1]}) == 1


def test_a_later_slide_can_prove_its_point_with_the_same_exhibits(live, tmp_path):
    """The planner may give any slide the numbered exhibits: it is written and reviewed like the opening pages, and numbered after them."""
    story = copy.deepcopy(STORY)
    story["slides"][2].update(archetype="decision", needs="cash against the covenant by year")

    class C(Client):
        def chat(self, *, model, messages, **kw):
            if str(kw.get("task_id")).endswith("-p1.2"):
                self.asked.setdefault("p", []).append((messages[0]["content"], messages[-1]["content"]))
                return {"choices": [{"message": {"content": json.dumps({"pages": [dict(B.LENDING["pages"][0], decisions=[])]})}, "finish_reason": "stop"}]}
            return super().chat(model=model, messages=messages, **kw)
    c = C(B.LENDING["pages"], story)
    res = deck(tmp_path, c, live)
    sl = json.loads((tmp_path / "out" / "slides.json").read_text())
    pages = [s for s in sl if s["archetype"] == "decision"]
    assert len(sl) == res["slides"] == 6 and [s["first"] for s in pages] == [1, 4, 7] and pages[2]["node"] == "1.2"
    assert "It stands after the pages of the decisions" in c.asked["p"][0][1]
    assert 'takes the archetype "decision"' in c.asked["t-story"][0][0]
