"""Removal claims: "the trend bracket and arrow are gone" while the CAGR arrow is still drawn."""
import os
import sys
import time
from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.util import Inches

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from meshpool_harness.agent import claims as CL  # noqa: E402


def _deck(path, names=(), legend=False, subtitle=False):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Revenue grows 12% a year"
    cd = CategoryChartData()
    cd.categories = ["2022", "2023", "2024"]
    cd.add_series("Revenue", (50, 60, 72))
    gf = sl.shapes.add_chart(51, Inches(1), Inches(2), Inches(6), Inches(4), cd)
    gf.chart.has_legend = legend
    for i, n in enumerate(names):
        sh = sl.shapes.add_shape(1, Inches(1 + i), Inches(1.5), Inches(0.3), Inches(0.2))
        sh.name = n
    if subtitle:
        tb = sl.shapes.add_textbox(Inches(1), Inches(1.1), Inches(5), Inches(0.3))
        tb.name = "role_subtitle_Subtitle"
        tb.text_frame.text = "Revenue, $m"
    prs.save(str(path))


def _turn(tmp_path, reply, **after):
    p = tmp_path / "deck.pptx"
    _deck(p, names=("ov_CagrArrow1", "ov_CagrLabel", "ov_Bracket1"))
    snap = CL.deck_snapshots(tmp_path)
    t0 = time.time()
    _deck(p, **after)
    os.utime(p, (t0 + 1, t0 + 1))
    return CL.deck_contradicted(reply, snap, tmp_path, t0, "")


def test_a_bracket_and_arrow_said_gone_while_the_cagr_arrow_is_drawn(tmp_path):
    got = _turn(tmp_path, "I rebuilt the chart, and the trend bracket and arrow are gone.",
                names=("ov_CagrArrow1", "ov_CagrLabel"))
    assert got and "ov_CagrArrow1" in got[0][1] and "arrow" in got[0][1], got
    assert "ov_Bracket" not in got[0][1]                      # the bracket really is gone
    assert "—" not in CL.deck_nudge(got)


def test_a_legend_said_removed_while_the_chart_has_one(tmp_path):
    got = _turn(tmp_path, "The legend is removed and the chart is cleaner.", legend=True)
    assert got and "legend" in got[0][1], got


def test_a_subtitle_said_dropped_while_it_is_there(tmp_path):
    got = _turn(tmp_path, "I dropped the subtitle on slide 1.", subtitle=True)
    assert got and "role_subtitle_Subtitle" in got[0][1], got


def test_marks_that_are_gone_are_not_flagged(tmp_path):
    assert _turn(tmp_path, "The trend bracket and arrow are gone.", names=()) == []
    assert _turn(tmp_path, "The legend was removed.", legend=False) == []


def test_other_wording_is_not_flagged(tmp_path):
    keep = ("ov_CagrArrow1", "ov_Bracket1")
    for reply in ("The CAGR arrow is still there.",
                  "I did not remove the arrow.",
                  "Should I remove the arrow?",
                  "I can remove the bracket if you want.",
                  "There is no overlap between the arrow and the label.",
                  "I added a bracket and an arrow."):
        assert _turn(tmp_path, reply, names=keep) == [], reply


def test_the_look_gate_sends_the_removal_contradiction_back_once(tmp_path, monkeypatch):
    from meshpool_harness.agent import look as LK
    p = tmp_path / "deck.pptx"
    _deck(p, names=("ov_CagrArrow1", "ov_Bracket1"))
    g = {"decks0": CL.deck_snapshots(tmp_path), "t0": time.time(), "msg0": 0}
    _deck(p, names=("ov_CagrArrow1",))
    os.utime(p, (g["t0"] + 1, g["t0"] + 1))
    monkeypatch.setattr(LK, "_gate", lambda agent, g, final, **kw: (False, final))
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")

    class A:
        plan = False
        root = str(tmp_path)
        messages = [{"role": "tool", "content": "Rebuilt slide 1 of deck.pptx"}]
        events = []

        def emit(self, ev):
            self.events.append(ev)
    a = A()
    reply = "The trend bracket and arrow are gone."
    again, _ = LK.gate(a, g, reply)
    assert again and "ov_CagrArrow1" in a.messages[-1]["content"]
    again, _ = LK.gate(a, g, reply)
    assert not again
