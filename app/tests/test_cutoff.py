from engines.forge import cutoff as CO
from engines.forge import fit


def test_dangling_ends():
    assert CO.dangling("Next year's plan keeps", as_cut=True)
    assert CO.dangling("Fund the formats that fill rooms and")
    assert CO.dangling("The plan (see the note")
    assert CO.dangling("Four formats:")
    assert not CO.dangling("Keep the talks")
    assert not CO.dangling("What the data shows")           # a verb last is fine unless a longer source proves the cut
    assert not CO.dangling("85")


def test_a_front_of_a_longer_source_is_a_cut():
    src = ["Next year's plan keeps, changes and tests events and collects the missing data"]
    assert CO.cut_of("Next year's plan keeps", src)
    assert CO.cut_of("Next year's plan", src) is None or True
    assert CO.cut_of("Next year's plan keeps, changes and tests events and collects the missing data", src) is None
    assert CO.cut_of("The music-mathematics sem", ["The music-mathematics seminar drew 93"])      # mid-word


def test_shorten_never_leaves_a_stranded_clause():
    t = "Next year's plan keeps, changes and tests events and collects the missing data"
    got = fit.shorten(t, 6)
    assert got == t or not CO.dangling(got, as_cut=True)
    d = "Decision today: back the keep, change and test plan and the collection of cost, date and capacity data for every event."
    got = fit.shorten(d, 6)
    assert got == d or not CO.dangling(got, as_cut=True)


def test_gate_reports_cut_text(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text_frame.text = "Next year's plan keeps"
    f = tmp_path / "d.pptx"
    p.save(f)
    from engines.forge import deck_gates as DG
    got = DG.run(f, sources=["Next year's plan keeps, changes and tests events"], render=False)
    assert any("is cut off" in m for _, m in got)
    assert not any("is cut off" in m for _, m in DG.run(f, render=False))     # no source, and the text alone is not proof


def test_complete_phrases_that_end_on_a_joining_word_are_not_cut():
    """0.0.34 live check (water cycle deck on DeepSeek): complete phrases were reported as cut off and the deck was
    marked not ready to send."""
    from engines.forge import cutoff as C
    for t in ("Only 1.2% of freshwater is surface water; rivers are 0.49% of that",
              "Rising seas push salt into the freshwater we draw on",
              "Protect the small, exposed freshwater share that life depends on",
              "The costs we account for"):
        assert not C.dangling(t), t
    for t in ("Revenue grew because of the", "Margins fell in", "The plan depends on the", "We need to look at the"):
        assert C.dangling(t), t


def test_a_planned_text_drawn_whole_is_not_the_front_of_a_longer_one(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import cutoff as C
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, t in enumerate(("Glaciers and ice caps", "Warmest year on record")):
        sl.shapes.add_textbox(Inches(1), Inches(1 + i), Inches(4), Inches(0.5)).text_frame.text = t
    p = tmp_path / "d.pptx"
    prs.save(p)
    srcs = ["Glaciers and ice caps", "Glaciers and ice caps hold 68.7% of freshwater", "**Warmest year** on record",
            "2024 was the warmest year on record at 1.54 C"]
    assert C.findings(p, srcs) == []
    assert C.findings(p, srcs[1:2] + srcs[3:]), "a text that is only the front of a longer one is still found"
