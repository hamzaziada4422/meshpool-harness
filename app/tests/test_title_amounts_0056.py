"""Live deck, 27 Dec 2026: two titles broke inside an amount ("... the EGP" / "95m net debt"). The line break was worked out
with the amount held together, and the title was written without that."""
import importlib.util

from meshpool_harness import config as C


def test_an_amount_in_a_title_stays_on_one_line(tmp_path):
    spec = importlib.util.spec_from_file_location("deck_0056", C.APP / "defaults" / "skills" / "slides" / "deck.py")
    D = importlib.util.module_from_spec(spec)
    import sys
    sys.modules["deck_0056"] = D
    spec.loader.exec_module(D)
    d = D.Deck()
    d.cover("Vela Pumps", "What EGP 213m in cash is worth")
    p = d.page("The founder's cash is EGP 213m, not EGP 280m: the EGP 95m net debt comes off before the 70% is taken.", source="Case")
    title = p.slide.shapes.title.text_frame.text
    assert "EGP\u00a095m" in title and "EGP 95m" not in title and title.replace("\u00a0", " ").startswith("The founder's cash is EGP 213m")
    assert any("EGP\u00a0213m" in s.text_frame.text for s in d.prs.slides[0].placeholders)
