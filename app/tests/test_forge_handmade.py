"""A deck drawn by hand with python-pptx (grey cards with drop shadows, a red bar down every agenda row) fails the final
check and goes back to be rebuilt by the slides engine; an engine deck is not flagged. Decks made in the desktop app
came out with that look when the request named its file and the engine tools were not offered."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from pptx import Presentation  # noqa: E402
from pptx.dml.color import RGBColor  # noqa: E402
from pptx.enum.shapes import MSO_SHAPE  # noqa: E402
from pptx.util import Inches  # noqa: E402

from engines.forge.handmade import findings  # noqa: E402


def _by_hand(path):
    """The agenda in the screenshot: five grey rows, each with a red bar down its left, drawn with python-pptx's
    defaults (its shapes take the theme's effect style, a shadow)."""
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[5])
    s.shapes.title.text = "Agenda"
    for i, name in enumerate(["Executive summary", "Situation and context", "Financial due diligence"]):
        y = Inches(1.6 + i * 1.2)
        row = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), y, Inches(12), Inches(1.0))
        row.fill.solid()
        row.fill.fore_color.rgb = RGBColor(0xF2, 0xF3, 0xF5)
        row.text_frame.text = name
        bar = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(0.6), y, Inches(0.08), Inches(1.0))
        bar.fill.solid()
        bar.fill.fore_color.rgb = RGBColor(0xC0, 0x1F, 0x2F)
    p.save(path)
    return path


def test_a_hand_drawn_deck_shows_its_shadows_and_bars_and_is_not_held_to_the_engines_style(tmp_path):
    deck = _by_hand(tmp_path / "agenda.pptx")
    got = {f["check"] for f in findings(str(deck))}
    assert got == {"shadow", "accent_bar"}, got
    # It failed the final check and was sent to make_deck until 26 Dec 2026: a deck the model writes is now the normal way,
    # and only what is wrong whoever made it stops one.
    from engines.forge.integrity import final_gate
    assert final_gate(deck)["status"] == "pass"


def test_flat_boxes_without_bars_pass(tmp_path):
    from lxml import etree  # noqa: F401
    from pptx.oxml.ns import qn
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    box = s.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(1), Inches(1), Inches(5), Inches(2))
    box.fill.solid()
    box.fill.fore_color.rgb = RGBColor(0xF2, 0xF3, 0xF5)
    box._element.spPr.append(box._element.spPr.makeelement(qn("a:effectLst"), {}))   # effects off, as the engine
    p.save(tmp_path / "flat.pptx")
    assert findings(str(tmp_path / "flat.pptx")) == []


def test_an_engine_deck_is_not_flagged(tmp_path):
    import test_forge_panel as FP
    from engines.forge import build as B
    from engines.forge.common import load_rules
    res = B.build(FP.BRIEF, str(tmp_path), slides_wanted=4, client=FP.Stub(FP._signoff), rules=load_rules(),
                  task_id="t")
    deck = Path(res["pptx"]) if isinstance(res, dict) and res.get("pptx") else next(tmp_path.rglob("*.pptx"))
    assert findings(str(deck)) == []
