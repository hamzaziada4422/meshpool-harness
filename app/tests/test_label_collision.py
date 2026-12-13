"""Short labels whose drawn text runs together (water21 page 3: log-axis ticks 0.8 in wide at 0.6 in apart, so
'1,000,000' and '10,000,000' printed as one number) are found in the file and reach the deck gate."""
import pytest
from pptx import Presentation
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from engines.forge import layoutcheck as LC

pytestmark = pytest.mark.fast


def _deck(tmp_path, pitch: float, width: float = 0.8):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[6])            # page 1 is the cover: the geometry checks skip it
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    t = sl.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12), Inches(1))
    t.text_frame.text = "A water molecule spends about 10 days in the air"
    x0 = 2.7
    for k in range(8):
        tb = sl.shapes.add_textbox(Inches(x0 + pitch * k - width / 2), Inches(5.32), Inches(width), Inches(0.25))
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.08)
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = f"{10 ** k:,}"
        r.font.size = Pt(10)
    f = tmp_path / "d.pptx"
    prs.save(f)
    return f


def test_ticks_too_close_are_found(tmp_path):
    found = [m for n, m in LC.findings(_deck(tmp_path, 0.6)) if "labels" in m]
    assert found and "1,000,000" in found[0] and "10,000,000" in found[0] and "overlap" in found[0]


def test_ticks_spaced_apart_pass(tmp_path):
    assert not [m for n, m in LC.findings(_deck(tmp_path, 0.95, 0.9)) if "labels" in m]


def test_finding_reaches_the_gate():
    from engines.forge import build as B
    assert B._GATE_RE.search("the labels '1' and '10' overlap where they are drawn")
