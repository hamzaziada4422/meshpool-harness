"""0.0.52: a deck asked for "about X" explains X, and a slide planned as a cycle is drawn as a cycle. The storyline below
is the one a real run planned for a water cycle deck: its cycle slide was drawn as a driver tree, condensation was never
named, and the last slide asked the reader which intervention to fund."""
import copy
import json
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge import build as B  # noqa: E402
from engines.forge import frame as FR  # noqa: E402
from engines.forge import intent as IN  # noqa: E402
from engines.forge import synthesis as SY  # noqa: E402
from engines.forge import vizgraph as VG  # noqa: E402
from test_slides_resume import _Client, deck_env  # noqa: E402,F401

BRIEF = ("A McKinsey-style PowerPoint about the water cycle: how water moves through evaporation, condensation, precipitation, "
         "collection and runoff, why it matters (freshwater availability, climate, ecosystems, water security), and what the key "
         "facts and figures are. Consulting look: clear action titles, clean layout, charts with real sourced numbers, a "
         "process/diagram slide of the cycle, and a closing takeaway.\n\nBrief: audience: General business and policy audience; "
         "density: balanced; 10 slides; navy theme.\n\n[[the user's own words]]\nMake a PowerPoint about the water cycle please.\n"
         "[[end of the user's own words]]")
STAGES = ["Evaporation", "Condensation", "Precipitation", "Collection", "Runoff"]
DECISION = "Board paper: should Northwind open a second plant in Poland? Recommend an option and the next steps. 6 slides."
EXPLAINER = {"kind": "explainer", "decision": ""}
FACTS = [{"id": "F1", "text": "Evaporation and transpiration move 1,170 km3 of water a day", "value": 1170, "unit": "km3"},
         {"id": "F2", "text": "The atmosphere holds 12,900 km3 of water", "value": 12900, "unit": "km3"}]


def _story():
    def s(node, title, arch, visual, intent, needs="", ev=("F1",)):
        return {"node": node, "section": "The cycle", "section_no": "1", "title": title, "archetype": arch, "visual": visual,
                "intent": intent, "needs": needs, "evidence": list(ev), "dashes": []}
    return {"slides": [
        s("0", "Water moves fast: delivery decides security", "cover", "answer-first cover", ""),
        s("1", "The atmosphere turns over every 11 days", "executive_summary", "executive summary", "argument"),
        s("2", "The atmosphere turns over every 11 days, so supply depends on delivery", "grid",
          "cycle diagram with atmospheric stock and daily flux", "structure", "Four-stage cycle with the stock at the centre"),
        s("3", "Freshwater is mostly ice and groundwater", "grid", "funnel of freshwater availability", "structure"),
        s("4", "The cycle is intensifying as oceans warm", "grid", "three evidence cards", "argument"),
        s("5", "Water security rests on aquifers that are falling", "bar_takeaway", "bar chart", "ranking")]}


def _asked():
    from engines.forge import asked
    return asked


# ------------------------------------------------------------------------------------------- 1. a named picture is drawn
def _assign(slides, brief=""):
    VG.assign(slides, FACTS, VG.constraints_for(None, False, brief), brief, stats={})
    return slides


def test_a_picture_the_storyline_names_beats_the_guess_from_its_intent():
    slides = _assign(_story()["slides"])
    assert slides[2]["archetype"] == "cycle"                 # was issue_tree: "structure" fits a driver tree
    assert slides[3]["archetype"] == "funnel"
    assert '"steps"' in VG.spec_text(slides[2])              # and the writer is asked for that form


@pytest.mark.parametrize("visual,form", [
    ("cycle diagram", "cycle"), ("process flow with owners", "process"), ("timeline of milestones", "roadmap"),
    ("sales funnel", "funnel"), ("driver tree", "issue_tree"), ("options vs criteria (harvey grid)", "harvey"),
    ("cycle diagram beside a bar chart", "cycle"), ("cycle time chart", ""), ("process bar chart", ""), ("column chart", ""),
    ("three evidence cards", ""), ("", ""), (None, "")])
def test_which_picture_a_visual_names(visual, form):
    assert VG.named_form(visual) == form


def test_a_picture_the_request_rules_out_is_not_drawn():
    slides = _assign(_story()["slides"], "About the water cycle. No cycle diagram.")
    assert slides[2]["archetype"] != "cycle"


# ----------------------------------------------------------------------------- 2 and 3. what the request asks for is planned
def test_what_the_request_asks_for_is_read_from_it():
    w = _asked().wants(BRIEF, EXPLAINER)
    assert (w["subject"], w["stages"], w["form"], w["takeaway"]) == ("The water cycle", STAGES, "cycle", True)
    assert w["topics"] == ["freshwater availability", "climate", "ecosystems", "water security"]
    assert _asked().wants("make a ppt about the water cycle", EXPLAINER)["form"] == "cycle"
    assert _asked().stages("Explain batteries through charts, tables and examples") == []
    assert _asked().wants("a deck about climate change and why it matters", EXPLAINER)["form"] == ""


def test_a_deck_with_a_decision_asks_for_nothing_here():
    assert _asked().wants(DECISION, {"kind": "decision", "decision": "Open a second plant?"}) == {}
    assert _asked().wants(BRIEF, {"kind": "explainer", "decision": "Which intervention to fund"}) == {}
    assert _asked().prompt({}) == ""


def test_missing_asks_are_put_into_the_storyline():
    A, st = _asked(), _story()
    st["slides"][2].update(visual="three cards", archetype="grid")          # no slide draws the cycle at all
    w = A.wants(BRIEF, EXPLAINER)
    assert len(A.missing(st["slides"], w)) == 3
    rec = A.cover_plan(st, w)
    s = st["slides"]
    pic = [x for x in s if x["archetype"] == "cycle"]
    assert len(pic) == 1 and s.index(pic[0]) == 2            # the first body slide shows how the subject works
    assert all(x in pic[0]["needs"] for x in STAGES)
    assert s[0]["title"] == "The water cycle"
    assert "ecosystems" in json.dumps(s)
    assert s[-1]["asked"] == "closing takeaway"
    assert rec["asked"] == {"picture": True, "stages": True, "topics": True, "takeaway": True}
    assert A.missing(s, w) == []


def test_the_count_never_cuts_what_the_request_asked_for():
    st = _story()
    _asked().cover_plan(st, _asked().wants(BRIEF, EXPLAINER))
    plan, cut = B.fit_count(st["slides"], 5)
    assert len(plan) == 5 and cut
    assert [x.get("asked") for x in plan if x.get("asked")] == ["cycle diagram", "closing takeaway"]


TREE = {"archetype": "issue_tree", "node": "2", "title": "Water runs one loop", "root": "The cycle",
        "branches": [{"label": "Runoff", "children": [{"label": "Rivers carry water to the sea"}]},
                     {"label": "Evaporation", "children": [{"label": "1,170 km3 a day rises", "prov": ["F1"]}]},
                     {"label": "Condensation", "children": [{"label": "Vapour cools into cloud"}]},
                     {"label": "Precipitation", "children": [{"label": "Rain and snow fall"}]}],
        "source": {"text": "USGS"}}


def test_a_tree_of_the_stages_is_drawn_as_the_cycle_in_the_order_asked():
    slides = [{"archetype": "cover", "title": "The water cycle"}, copy.deepcopy(TREE)]
    assert B.cyclify(slides, BRIEF)
    assert slides[1]["archetype"] == "cycle"
    assert [x["title"] for x in slides[1]["steps"]] == ["Evaporation", "Condensation", "Precipitation", "Collection", "Runoff"]
    assert "1,170" in slides[1]["steps"][0]["text"] and slides[1]["steps"][0]["prov"] == ["F1"]


# --------------------------------------------------------------------------------------------- 4. an explainer explains
@pytest.fixture()
def explaining():
    SY.begin(True)
    yield
    SY.begin(False)


def test_the_analysis_of_an_explainer_recommends_nothing(explaining):
    seen = []

    def call(system, user, task, limit):
        seen.append(system)
        return {"governing_thought": "Water runs one loop", "takeaway": "The same water keeps moving",
                "recommendation": {"action": "Fund monitoring", "next_steps": ["Approve", "Hire"]}}
    syn, _ = SY.synthesize(call, BRIEF, FACTS)
    assert "recommendation" not in syn
    assert '"takeaway": str' in seen[0] and '"recommendation":' not in seen[0]
    assert not [i for i in SY.check(syn, FACTS) if "recommendation" in i or "next step" in i]
    assert "closes on the takeaway" in SY.story_rules() and "The deck closes on the recommendation" not in SY.story_rules()
    assert "audience's decision" not in SY.writer_rules()
    slides = [{"archetype": "cover", "title": "The water cycle"}, {"archetype": "cycle", "title": "How water moves", "steps": []},
              {"archetype": "argument_only", "title": "The same water keeps moving"}]
    assert "without a recommendation" not in json.dumps(SY.deck_checks(slides))


def test_every_explainer_wording_still_finds_its_place():
    for text, pairs in ((SY.SYSTEM, SY._EXPLAIN_SYSTEM), (SY.STORY_RULES, SY._EXPLAIN_STORY), (SY.WRITER_RULES, SY._EXPLAIN_WRITER),
                        (SY.CONSULT, SY._EXPLAIN_CONSULT)):
        for old, _ in pairs:
            assert text.count(old) == 1, old
    assert B.CONSULTING.count(B.LAST_SLIDE) == 1


def test_a_deck_with_a_decision_keeps_its_rules():
    SY.begin(False)
    assert SY.story_rules() == SY.STORY_RULES and SY.writer_rules() == SY.WRITER_RULES
    assert "there is no recommendation" in SY.check({"governing_thought": "x"}, FACTS)
    assert "no recommendation" in SY.fail_without()


def test_the_subject_of_an_explainer_is_never_already_known():
    got = IN.read(lambda *a, **k: {"kind": "explainer", "question": "How does the water cycle work?", "reader": "Policy readers",
                                   "already_knows": "They know the cycle, so it need not be introduced", "must_answer": ["How does it work?", "Why does it matter?"],
                                   "decision": ""}, BRIEF)
    got = got[0] if isinstance(got, tuple) else got
    assert not got.get("already_knows")
    assert "never asks for one" in IN.block(got)


def test_an_explainer_says_how_it_works_before_the_context():
    k = FR.KINDS["explainer"]
    assert k.index("How it works") < k.index("The context the reader needs")


# ------------------------------------------------------------------------------------------------- the whole build
class _Water(_Client):
    """Plans the real run's storyline and writes the cycle slide as a driver tree, as the real run did."""

    def __init__(self):
        super().__init__()
        self.prompts = []

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[1]["content"]
        self.prompts.append((sys_, user))
        if "engagement manager" in sys_ and model == "main":
            self.calls.append(("story", model, ""))
            return {"choices": [{"message": {"content": json.dumps(_story())}}]}
        if "ONE consulting slide" in sys_ and model == "main":
            x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
            if x["archetype"] == "cycle":
                return {"choices": [{"message": {"content": json.dumps(dict(TREE, node=x["node"]))}}]}
            if x["archetype"] == "executive_summary":
                return {"choices": [{"message": {"content": json.dumps(dict(
                    x, decision="Choose which intervention to fund", points=[
                        {"lead": "Water runs one loop", "bullets": [{"text": "It rises, cools, falls and returns", "prov": ["F1"]}]},
                        {"lead": "The loop is fast", "bullets": [{"text": "1,170 km3 a day rises", "prov": ["F1"]}]}]))}}]}
        return super().chat(model=model, messages=messages, **kw)


def test_a_deck_about_a_cycle_draws_it_and_asks_for_no_decision(tmp_path, deck_env):  # noqa: F811
    client = _Water()
    res = deck_env.build(BRIEF, str(tmp_path / "out"), 6, client=client, task_id="t", extra_facts=copy.deepcopy(FACTS))
    out = Path(res["pptx"]).parent
    slides = json.loads((out / "slides.json").read_text())
    slides = slides.get("slides") if isinstance(slides, dict) else slides
    cyc = [s for s in slides if s.get("archetype") == "cycle"]
    assert len(cyc) == 1 and [x["title"] for x in cyc[0]["steps"]] == STAGES
    assert len(slides) == 6
    assert "water cycle" in slides[0]["title"].lower()
    assert "intervention to fund" not in json.dumps(slides)
    cov = json.loads((out / "page_coverage.json").read_text())
    assert cov["asked"]["picture"] and cov["asked"]["takeaway"]
    story = next(s for s, _ in client.prompts if "engagement manager" in s)
    assert re.search(r"evaporation, condensation, precipitation, collection and runoff", story)
    assert "nobody asked for a choice" in story and B.LAST_SLIDE_EXPLAINS in story
    assert B.LAST_SLIDE in B.CONSULTING and SY.story_rules() == SY.STORY_RULES     # nothing is left on for the next deck


def test_a_deck_with_a_decision_is_planned_as_before(tmp_path, deck_env):  # noqa: F811
    client = _Water()
    deck_env.build(DECISION, str(tmp_path / "out"), 6, client=client, task_id="t", extra_facts=copy.deepcopy(FACTS))
    text = "\n".join(s + u for s, u in client.prompts)
    assert "The last slide is the decision and the next steps" in text
    for only_explainers in ("nobody asked for a choice", "The last slide is the takeaway", "end with the takeaway"):
        assert only_explainers not in text
    assert "asked" not in json.loads((tmp_path / "out" / "page_coverage.json").read_text())


def test_a_stage_name_stays_whole_in_a_ring_beside_a_side_panel(tmp_path):
    """ "Condensation" broke before its last letter: the round ends of the node took room nobody had counted."""
    from pptx import Presentation
    from engines.forge import render as R
    from test_water_deck_0052 import THEME
    s = {"id": "s1", "node": "1", "archetype": "cycle", "title": "The same water runs one loop, and 1,170 km3 of it rises each day",
         "topic": "The cycle", "subtitle": "Flows, km3 a day", "center": "Water cycle", "steps": [{"title": t, "text": b, "icon": i} for t, b, i in zip(STAGES, (
             "The sun lifts water from sea and land", "Vapour cools into cloud droplets; the air holds 12,900 km3",
             "Rain and snow return about 1,170 km3 a day", "Oceans, lakes, ice and aquifers store 1,386 million km3",
             "Rivers and groundwater carry water back to the sea"), ("sun", "cloud", "rain", "droplet", "waves"))],
         "takeaway": {"text": "The loop never stops"}, "bullets": [{"text": "**Sun:** drives the upward half of the loop"},
                                                                    {"text": "**Gravity:** drives the way back"}],
         "source": {"text": "USGS"}}
    p = str(tmp_path / "d.pptx")
    R.render([s], p, carry=False, density="balanced", theme=dict(THEME))
    nodes = [h for h in Presentation(p).slides[0].shapes if h.name.startswith("ov_CycleNode")]
    assert sorted(h.text_frame.text for h in nodes) == sorted(STAGES)
    for h in nodes:
        t, inch = h.text_frame, 914400
        round_ = 0.29 * h.adjustments[0] * min(h.width, h.height) / inch
        room = (h.width - t.margin_left - t.margin_right) / inch - 2 * round_
        size = t.paragraphs[0].runs[0].font.size.pt
        assert R._need_w(t.text, size, True) * 1.05 <= room, t.text


@pytest.mark.parametrize("k", [3, 4, 5, 6])
def test_a_loop_is_cards_and_no_arrow_crosses_one(tmp_path, k):
    """Three stages: a line ran from the side of one card across the words of another. Five and six were a small ring."""
    from pptx import Presentation
    from engines.forge import render as R
    names = (STAGES + ["Infiltration"])[:k]
    s = {"archetype": "cycle", "title": "The same water runs one loop", "subtitle": "Flows", "takeaway": {"text": "The loop never stops"},
         "steps": [{"title": t, "text": "Water moves on to the next stage; about 1,170 km3 a day"} for t in names]}
    p = str(tmp_path / "d.pptx")
    R.render([s], p, carry=False, density="read")
    sh = list(Presentation(p).slides[0].shapes)
    cards = {h.name: h for h in sh if h.name.startswith("ov_CycleNode")}
    assert len(cards) == k and all("Water moves on" in h.text_frame.text for h in cards.values())
    arrows = [h for h in sh if h.name.startswith("ov_CycleArrow")]
    assert len(arrows) == k
    for a in arrows:
        assert a.begin_x == a.end_x or a.begin_y == a.end_y, a.name                       # square to its gap
        mx, my = (a.begin_x + a.end_x) / 2, (a.begin_y + a.end_y) / 2
        assert not any(h.left < mx < h.left + h.width and h.top < my < h.top + h.height for h in cards.values()), a.name
        ends = a._element.nvCxnSpPr.cNvCxnSpPr
        for tag in ("stCxn", "endCxn"):                                                   # glued where it is drawn, so that
            c = ends.find("{http://schemas.openxmlformats.org/drawingml/2006/main}" + tag)     # moving a card keeps it there
            if c is not None:
                assert int(c.get("idx")) in ((0, 2) if a.begin_x == a.end_x else (1, 3)), (a.name, tag)


def test_a_long_cycle_has_its_page_to_itself():
    steps = [{"title": t, "text": "x"} for t in STAGES]
    s = {"archetype": "cycle", "steps": steps, "takeaway": {"text": "t"}, "bullets": [{"text": "Oceans give 86% of the vapour"}]}
    four = dict(copy.deepcopy(s), steps=steps[:4])
    assert B.loop_alone([s, four]) and "bullets" not in s and "86%" in s["notes"] and four["bullets"]
