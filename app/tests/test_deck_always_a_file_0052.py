"""0.0.52: a deck job ends with a file. The owner's deck about the water cycle ran for 19 minutes and ended with nothing:
the model spent every reply limit of the storyline step thinking and wrote no storyline, and the build gave up. The
request had named all ten slides."""
import json
import re
import sys
import threading
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import engines.forge.build as B  # noqa: E402
from engines.forge import plan_b as PB, timeline as TLN  # noqa: E402
from test_slides_resume import _Client, deck_env  # noqa: E402, F401

WATER = """Make a PowerPoint in a McKinsey style about the water cycle please. 10 slides. Storyline:
1. Cover: The water cycle: Earth's water in constant motion
2. Executive summary: five points
3. The five stages of the cycle: evaporation, condensation, precipitation, runoff, infiltration
4. Global water inventory: the oceans hold 97% of all water, ice caps 2%
5. Global water budget: how much moves each year
6. Residence times: 9 days in the air, 3,000 years in the ocean
7. Freshwater withdrawals by sector: agriculture 70%, industry 20%, homes 10%
8. A warmer climate makes the cycle stronger
9. What it means for business, for policy and for cities
10. Sources and notes"""


def _empty():
    return {"choices": [{"message": {"content": None, "reasoning_content": "Let me think"}, "finish_reason": "length"}]}


class ThinksOnly(_Client):
    """Answers nothing to the storyline, and to the slides named in `mute`: its whole reply limit went into thinking."""

    def __init__(self, short_ok=False, mute=()):
        super().__init__()
        self.short_ok, self.mute, self.story = short_ok, mute, []

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[1]["content"]
        if "engagement manager" in sys_ or "Plan a slide deck. Answer at once" in sys_:
            self.story.append("short" if "Answer at once" in sys_ else "full")
            if self.story[-1] == "full" or not self.short_ok:
                return _empty()
            n = int(re.search(r"Exactly (\d+) slides", user).group(1))
            return {"choices": [{"message": {"content": json.dumps({"slides": [
                {"node": f"1.{i}", "title": f"Short plan {i}", "archetype": "cover" if i == 0 else "bar_takeaway"}
                for i in range(n)]})}}]}
        if "ONE consulting slide" in sys_:
            x = json.loads(user.split("This slide: ", 1)[1].split("\n\nFacts", 1)[0])
            if x.get("node") in self.mute:
                return _empty()
            if x["archetype"] not in ("cover", "bar_takeaway"):
                body = {**x, "archetype": "bar_takeaway", "title": f"What {x['title'].lower()} shows"}
                return super().chat(model=model, messages=[messages[0], {"role": "user", "content": "This slide: "
                                    + json.dumps(body) + "\n\nFacts"}], **kw)
        return super().chat(model=model, messages=messages, **kw)


def _titles(pptx):
    from pptx import Presentation
    return [" ".join(s.text_frame.text for s in p.shapes if s.has_text_frame) for p in Presentation(pptx).slides]


def test_a_storyline_that_never_comes_is_made_from_the_request(tmp_path, deck_env):  # noqa: F811
    c = ThinksOnly()
    res = B.build(WATER, str(tmp_path), 10, client=c, task_id="t")
    assert c.story == ["full", "short"], "the request that made it think itself out of room is not sent again"
    pages = _titles(res["pptx"])
    assert len(pages) == 10
    for i, word in ((0, "constant motion"), (3, "inventory"), (5, "residence times"), (6, "withdrawals"), (9, "sources")):
        assert word in pages[i].lower(), (i, word, pages[i][:200])
    assert "outline in your request" in TLN.reply_line(res["timeline"])


def test_a_short_request_is_tried_before_the_plan_is_made_here(tmp_path, deck_env):  # noqa: F811
    c = ThinksOnly(short_ok=True)
    res = B.build(WATER, str(tmp_path), 10, client=c, task_id="t")
    assert c.story == ["full", "short"] and "Short plan" in " ".join(_titles(res["pptx"]))
    assert len(_titles(res["pptx"])) == 10


def test_a_page_the_model_never_wrote_shows_its_facts(tmp_path, deck_env):  # noqa: F811
    c = ThinksOnly(mute=("1.2",))
    brief = ("Northwind revenue was $420m in the North, $310m in the South and $220m in the East in 2025; North grew 18%. "
             "Three slides:\n1. Cover\n2. Summary of the year\n3. Revenue in the North, South and East")
    res = B.build(brief, str(tmp_path), 3, client=c, task_id="t")
    pages = _titles(res["pptx"])
    assert len(pages) == 3 and "420" in pages[2], pages
    assert "plain lines" in " ".join(res["content_failed"])


def test_a_service_that_is_down_says_so_and_makes_no_deck_of_titles(tmp_path, deck_env, monkeypatch):  # noqa: F811
    monkeypatch.setenv("MH_DECK_OUTAGE_S", "1")

    class Down(_Client):
        def chat(self, *, model, messages, **kw):
            raise ConnectionError("502 Bad Gateway: the gateway is down")
    with pytest.raises(RuntimeError, match="502"):
        B.build(WATER, str(tmp_path), 10, client=Down(), task_id="t")


def test_the_request_names_its_slides():
    assert len(PB.topics(WATER)) == 10
    assert PB.topics("A 10-slide deck. Storyline: cover; executive summary (five points); five-stage cycle diagram; residence "
                     "times; sources. Audience: leaders") == ["Cover", "Executive summary (five points)", "Five-stage cycle diagram",
                                                              "Residence times", "Sources"]
    assert PB.topics("Make a deck about our Q3 numbers") == []
    p = PB.plan("Make a deck about the water cycle please", 5, {"skeleton": ["The point", "How it works", "What it means"]}, [])
    assert len(p["slides"]) == 5 and p["slides"][0]["title"] == "Water cycle"
    assert len(PB.plan(WATER, 6, {}, [])["slides"]) == 6


def test_a_slow_check_never_holds_the_drawing_up(monkeypatch):
    """The read of the deck's figures goes on beside the drawing, and the next draw takes up what it found."""
    done = threading.Event()

    class Slow:
        calls = 0

        def chat(self, **kw):
            Slow.calls += 1
            done.wait(20)
            return {"choices": [{"message": {"content": json.dumps({"conflicts": [
                {"slides": [1, 2], "quantity": "profit", "values": ["$4.1m", "$5.2m"], "use": "$4.1m", "fix": "Use $4.1m."}]})}}]}
    deck = [{"node": str(n), "archetype": "argument_only", "title": f"Profit was {v}",
             "bullets": [{"text": f"Line {i} of page {n} costs {i}%"} for i in range(6)]} for n, v in ((1, "$4.1m"), (2, "$5.2m"))]
    B._CONSISTENCY_CACHE.clear()
    B._LAST_READ.clear()
    B._READ.clear()
    monkeypatch.setenv("MH_DECK_READ_WAIT_S", "0.2")
    t0 = time.monotonic()
    assert B.consistency_checks(deck, Slow(), ["m"]) == {}
    assert B.consistency_checks(deck, Slow(), ["m"]) == {}
    assert time.monotonic() - t0 < 5 and Slow.calls == 1, "waited for it, or asked twice"
    done.set()
    B._READ["thread"].join(5)
    deck[0]["bullets"][0]["text"] = "A line that was made shorter"
    assert "profit" in str(B.consistency_checks(deck, Slow(), ["m"], same_draw=True)) and Slow.calls == 1


def test_a_step_waits_by_what_it_is_for():
    assert TLN.purpose_cap("t-synthesis") == 150 and TLN.purpose_cap("t-story-short") == 120
    assert TLN.purpose_cap("t-fix4-r0") == 120 and TLN.purpose_cap("t-c1.3") == 0

    class Late:
        def chat(self, **kw):
            time.sleep(3)
            return {"choices": []}
    TLN.begin(0)
    with pytest.raises(TLN.TimedOut):
        import os
        os.environ["MH_DECK_CAPS"] = "0.005"
        try:
            TLN.GuardedClient(Late()).chat(model="m", messages=[], task_id="t-icons")
        finally:
            del os.environ["MH_DECK_CAPS"]


def test_a_model_that_writes_nothing_at_all_makes_no_deck_of_titles(tmp_path, deck_env):  # noqa: F811
    """No plan, no slide and no facts in the request: four title pages were delivered and called ready."""
    class Silent(_Client):
        def chat(self, *, model, messages, **kw):
            return _empty()
    with pytest.raises(RuntimeError, match="wrote nothing for this deck"):
        B.build("A deck about our plans", str(tmp_path), 4, client=Silent(), task_id="t")
    assert not (tmp_path / "deck.pptx").exists()


def test_a_client_template_with_a_narrow_title_box_builds(tmp_path, deck_env, monkeypatch):  # noqa: F811
    """The build stopped before its first step on such a template: a name was used above the line that set it."""
    from engines.forge import client_frame as CLF
    monkeypatch.setattr(CLF, "title_words", lambda *a, **k: 14)
    seen = []

    class Reads(ThinksOnly):
        def chat(self, *, model, messages, **kw):
            seen.append(messages[0]["content"])
            return super().chat(model=model, messages=messages, **kw)
    res = B.build(WATER, str(tmp_path), 10, client=Reads(short_ok=True), task_id="t")
    assert len(_titles(res["pptx"])) == 10
    assert any("14 words" in x for x in seen if "ONE consulting slide" in x)
