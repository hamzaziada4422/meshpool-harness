"""0.0.37: layout findings that held the Edita deck back although the drawn page was right."""
from pptx import Presentation
from pptx.util import Inches, Pt

from engines.forge import cutoff, layoutcheck


def _deck(tmp_path, boxes):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.33), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[6])
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for name, x, y, w, h, text, size in boxes:
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tb.name = name
        tb.text_frame.text = text
        tb.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
    p = tmp_path / "d.pptx"
    prs.save(p)
    return str(p)


def test_a_short_label_in_a_wide_box_does_not_overlap_the_label_beside_it(tmp_path):
    p = _deck(tmp_path, [("Stat1", 0.6, 1.96, 8.05, 0.72, "7,909 EGP m", 28),
                         ("StatLabel1", 4.35, 2.0, 4.24, 0.64, "Enterprise value: Explicit forecast period", 12)])
    assert not [f for f in layoutcheck.findings(p) if "overlap" in f[1]]


def test_text_that_runs_into_the_box_beside_it_still_overlaps(tmp_path):
    p = _deck(tmp_path, [("A", 0.6, 2.0, 8.0, 0.7, "A long sentence that runs right across the page here", 24),
                         ("B", 4.3, 2.0, 4.2, 0.6, "Enterprise value: Explicit forecast period", 12)])
    assert [f for f in layoutcheck.findings(p) if "overlap" in f[1]]


def test_parallel_grid_labels_are_not_one_point_said_twice(tmp_path):
    p = _deck(tmp_path, [("L1", 0.6, 3.6, 2.3, 1.0, "Trading multiples (weight 0%)", 12),
                         ("L2", 0.6, 4.9, 2.3, 1.0, "Precedent transactions (weight 0%)", 12)])
    assert not layoutcheck.repeated_points(Presentation(p))


def test_the_same_point_twice_is_still_found(tmp_path):
    p = _deck(tmp_path, [("A", 0.6, 2.0, 4.0, 0.6, "Math and Music night drew 93 guests", 14),
                         ("B", 0.6, 4.0, 4.0, 0.6, "Our best internal night drew 93", 14)])
    assert layoutcheck.repeated_points(Presentation(p))


def test_a_sentence_ending_on_rests_on_is_whole():
    assert cutoff.phrase_end("the range the recommendation rests on".split())


def test_a_badge_in_a_cards_margin_is_not_an_overlap(tmp_path):
    p = _deck(tmp_path, [("Card1", 8.77, 3.0, 3.96, 0.97, "The workbook flags the WACC as outside 8% to 25%", 14),
                         ("Badge1", 8.88, 3.26, 0.58, 0.46, "01", 18)])
    from pptx import Presentation as P
    prs = P(p)
    card = [s for s in prs.slides[1].shapes if s.name == "Card1"][0]
    card.text_frame.margin_left = int(0.69 * 914400)
    prs.save(p)
    assert not [f for f in layoutcheck.findings(p) if "overlap" in f[1]]


def test_the_source_line_is_not_a_point(tmp_path):
    p = _deck(tmp_path, [("Head", 0.6, 1.5, 8.0, 0.3, "Value per share by valuation method, 2026", 12),
                         ("Source", 0.6, 7.06, 10.0, 0.3, "Source: Edita valuation workbook, 2026", 9)])
    assert not layoutcheck.repeated_points(Presentation(p))
