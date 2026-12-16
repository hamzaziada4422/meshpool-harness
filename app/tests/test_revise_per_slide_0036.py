"""0.0.36 gate, deck-coffee: Hermes asked revise_slides to fix slides 1, 2, 4 and 5 in one request written slide by
slide. Every slide got the whole request, so slide 2 (a timeline) read the cover's instructions first and came back as a
second cover; "Rebuild slide 2 as a clean timeline" counted as naming another form, so the cover was kept. Each slide
now gets its own part of the request, and a slide never turns into a cover, divider or closing page it was not."""
import copy
import json
import shutil
from pathlib import Path

from pptx import Presentation

from tests.test_phase2_routes import ASK, FACTS, Writer, _arch, offline  # noqa: F401 - offline is a fixture

GATE = """[revise deck: /x/history-of-coffee.pptx] [slides: 1,2,4,5] Fix these specific issues, keeping the deck at 5 slides.

Slide 1 (cover): the subtitle is too long. Spread the cover title block over the page.

Slide 2: the layout overlaps. Rebuild slide 2 as a clean timeline with dates and short milestones.

Slide 4: the title is a topic label. Rewrite it as a full sentence.

Slide 5: text sits on top of the chart."""


def test_each_slide_gets_its_own_part_of_the_request():
    from engines.forge.engine import slide_asks
    got = slide_asks(GATE, [1, 2, 4, 5])
    assert "cover" in got[1] and "timeline" not in got[1]
    assert "timeline" in got[2] and "cover" not in got[2].split("Fix these")[1]
    assert "keeping the deck at 5 slides" in got[2], "the lines that name no slide go to every slide"
    assert "topic label" in got[4] and "chart" not in got[4]
    assert "chart" in got[5] and "topic label" not in got[5]


def test_ranges_lists_and_plain_requests():
    from engines.forge.engine import slide_asks
    got = slide_asks("Slides 2-3: no gray text.\nSlide 4 and 5: shorter titles.", [2, 3, 4, 5])
    assert "gray" in got[2] and "gray" in got[3] and "gray" not in got[4]
    assert "shorter" in got[4] and "shorter" in got[5]
    plain = "no gray text anywhere"
    assert slide_asks(plain, [1, 2]) == {1: plain, 2: plain}
    whole = "Slide 1: fix the title."
    assert slide_asks(whole, [1, 2])[2] == whole, "a slide the request does not name gets the whole request"


class CoverWriter(Writer):
    """A writer that turns the slide into a cover unless told not to change the archetype."""

    def chat(self, *, model, messages, **kw):
        sys_, user = messages[0]["content"], messages[-1]["content"]
        if "Revise this one consulting slide" in sys_:
            strict = "Do NOT change the archetype" in sys_
            self.revisions.append({"strict": strict, "ask": user.split("\n\n")[0]})
            s = json.loads(user.split("Slide:\n", 1)[1].split("\n\nFacts", 1)[0])
            body = copy.deepcopy(s) if strict else {"node": "1", "title": s["title"], "archetype": "cover",
                                                    "subtitle": "A second cover"}
            return {"choices": [{"message": {"content": json.dumps(body)}, "finish_reason": "stop"}]}
        return super().chat(model=model, messages=messages, **kw)


def test_a_slide_never_becomes_a_cover(tmp_path, offline, monkeypatch):  # noqa: F811
    from engines.forge.engine import solve
    proj, jobs = tmp_path / "proj", tmp_path / "chat" / "office-jobs"
    proj.mkdir()
    first = jobs / "20261130-100000-slides-aaaa1111"
    first.mkdir(parents=True)
    w = CoverWriter()
    built = Path(solve(ASK + FACTS, workdir=str(first), task_id="t1", client=w, files=[])["artifacts"][0])
    deck = proj / "egypt_sme_lending.pptx"
    shutil.copy2(built, deck)
    (first / "delivered.json").write_text(json.dumps({"files": [str(deck)]}))
    second = jobs / "20261130-100500-slides-bbbb2222"
    second.mkdir()
    monkeypatch.setenv("MH_CHECKPOINT_ROOT", str(proj))
    got = solve(f"[revise deck: {deck}] [slides: 1] Rebuild slide 1 as a clean timeline.", workdir=str(second),
                task_id="t2", client=w, files=[str(deck)])
    assert got["ok"], got
    assert [r["strict"] for r in w.revisions] == [False, True], "the cover is refused and the writer asked again"
    assert "arch:market_sizing" in _arch(deck) and len(Presentation(str(deck)).slides) == 1
