"""A part whose figures were all gaps leaves nothing on the slide: never its settings ("icon") or bare labels.
Live run 10 Dec 2026: a TAM/SAM/SOM slide showed "icon" as a column of text and three tile labels with no figures."""
from pptx import Presentation


def _slide():
    return {"id": "1", "archetype": "grid", "title": "Market sizes still need validation before approval",
            "layout": "main_stack", "look": "panel",
            "parts": [
                {"type": "kpi_tiles", "heading": "Market sizing",
                 "items": [{"value": "[GAP: TAM]", "label": "European EV charging market estimate"},
                           {"value": "[GAP: SAM]", "label": "Public and destination scope"},
                           {"value": "$4.1bn", "label": "Obtainable revenue scenario"}]},
                {"type": "badge_list", "heading": "Infrastructure anchors", "style": "icon",
                 "items": [{"title": "Existing network", "text": "[GAP: charge-point count]", "icon": "plug"},
                           {"title": "Policy target", "text": "[GAP: EU target]", "icon": "flag"}]},
                {"type": "callout", "text": "Validate market scope before approving investment"}]}


def test_gap_only_parts_leave_no_settings_or_bare_labels(tmp_path):
    from engines.forge import render as R
    out = tmp_path / "d.pptx"
    R.render([_slide()], str(out))
    texts = [sh.text_frame.text for sh in Presentation(str(out)).slides[0].shapes if sh.has_text_frame]
    joined = "\n".join(texts)
    assert "icon" not in [t.strip() for t in joined.splitlines()]
    assert "plug" not in joined and "flag" not in joined.split()
    assert "European EV charging market estimate" not in joined          # its figure was the gap
    assert "$4.1bn" in joined and "Obtainable revenue scenario" in joined  # the tile with a figure stays
    assert "Validate market scope" in joined


def test_strings_skip_settings():
    from engines.forge.parts import _strings
    assert _strings({"type": "badge_list", "style": "icon", "items": [{"icon": "plug", "title": "A"}]}, []) == ["A"]
