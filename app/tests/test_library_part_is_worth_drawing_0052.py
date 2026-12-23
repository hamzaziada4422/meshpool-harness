"""0.0.52: a library shape is drawn inside a slide only when it is worth it. A four-step process came out as four blank
arrows over small captions, with the lower half of its box empty."""
import sys
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge import component as CP  # noqa: E402
from engines.forge import library_pick as LP  # noqa: E402
from engines.forge import parts as P  # noqa: E402

BOX = (0.6, 1.6, 8.0, 5.0)
STEPS = ["Ocean evaporation", "Ocean precipitation", "Transfer to land", "Return by rivers"]


def _draw(monkeypatch, size=14, arrow_y=2.6, text_y=None, depth=0.7, words_on=False, own=False):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.33), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])

    def place(slide, item, box, slots, extra, ctx, n):
        for i, name in enumerate(STEPS):
            x = 0.6 + i * 2.02
            a = slide.shapes.add_shape(MSO_SHAPE.CHEVRON, Inches(x), Inches(arrow_y), Inches(1.95), Inches(depth))
            a.fill.solid()
            a.fill.fore_color.rgb = RGBColor(0, 0, 60)
            t = a if words_on else slide.shapes.add_textbox(Inches(x), Inches(text_y or arrow_y + 1), Inches(1.8), Inches(1.6))
            t.text_frame.word_wrap = True
            t.text_frame.text = name + ": 40,000 km3 a year moves this way and comes back again later"
            t.text_frame.paragraphs[0].runs[0].font.size = Pt(size)
        return True

    monkeypatch.setattr(CP, "place", place)
    monkeypatch.setattr(LP, "pick_part", lambda part, box, s: ("page", [], {"own": own}))
    used = P._library_part(None, sl, 1, {"type": "process"}, BOX, {})
    LP.PART_USED.discard("page")
    LP.CHOSEN.pop(1, None)
    assert used == bool(len(sl.shapes))                    # refused: nothing of it is left on the slide
    return used


def test_blank_arrows_over_captions_are_drawn_natively(monkeypatch):
    assert not _draw(monkeypatch, text_y=5.0)
    assert _draw(monkeypatch, text_y=5.0, own=True)        # the client's own page: their design


def test_small_words_and_a_hole_below_are_drawn_natively(monkeypatch):
    assert not _draw(monkeypatch, size=9, words_on=True, arrow_y=1.7, depth=4.7)
    assert not _draw(monkeypatch, arrow_y=1.7, text_y=2.6, own=True)


def test_a_good_library_shape_is_still_used(monkeypatch):
    assert _draw(monkeypatch, words_on=True, arrow_y=1.7, depth=4.7)
