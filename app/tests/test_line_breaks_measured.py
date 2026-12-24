"""A line break in a slide's text. The font library cannot measure one ("raqm_layout() failed"), so a closing slide with
a break in one step fell back to plain columns of text; so did summaries, charts with a takeaway and grid parts."""
import pytest
from pptx import Presentation

from engines.forge.common import text_width_in
from engines.forge.render import _font, render


@pytest.mark.parametrize("bold", [False, True])
@pytest.mark.parametrize("a,b", [("Rare", "once in five years"), ("نادر", "مرة كل خمس سنوات")], ids=["english", "arabic"])
def test_text_with_a_line_break_is_as_wide_as_its_widest_line(a, b, bold):
    f = _font("body", bold)
    for br in ("\n", "\r", "\r\n", "\v", "\x1c", "\x85", "\u2028", "\u2029"):
        assert text_width_in(f"{a}{br}{b}", 12, f) == text_width_in(b, 12, f) > text_width_in(a, 12, f)
        assert text_width_in(f"{b}{br}", 12, f) == text_width_in(b, 12, f)
    assert text_width_in("\n", 12, f) == text_width_in("", 12, f) == 0


def test_a_closing_slide_with_line_breaks_keeps_its_steps(tmp_path):
    def deck(br):
        return [{"id": "s1", "node": "n1", "archetype": "closing", "title": "Start the pilot in May", "steps": [
            {"action": f"Sign the{br}supplier", "detail": f"Two offers{br}are in", "owner": f"Head of{br}supply",
             "timing": f"By{br}May", "milestones": [f"Contract{br}signed"]} for _ in range(3)]}]
    shapes = []
    for br in (" ", "\n"):
        out = tmp_path / "deck.pptx"
        assert render(deck(br), str(out), carry=False, density="balanced")["errors"] == []
        shapes.append([s.name for s in Presentation(str(out)).slides[0].shapes])
    assert shapes[0] == shapes[1]
