"""Icons beside library layout headings, open panels, and icon names that are also meanings (0.0.35)."""
import pytest
from lxml import etree
from pptx import Presentation
from pptx.util import Inches

from engines.forge import component as CP
from engines.forge import render as R

A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"


def _slide(boxes):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    placed = []
    for x, w, text in boxes:
        tb = sl.shapes.add_textbox(Inches(x), Inches(2), Inches(w), Inches(1.5))
        tb.text_frame.text = text
        tb.text_frame.add_paragraph().text = "Some body text under the heading"
        placed.append((None, tb._element))
    return sl, placed


def _items(*pairs):
    return [(noun, head, "") for noun, head in pairs]


def test_each_heading_gets_an_icon_and_its_words_move_past_it():
    sl, placed = _slide([(0.5, 3, "Cost leadership"), (4, 3, "Fast delivery"), (7.5, 2.4, "Trusted partner")])
    s = {"icon_items": _items(("coins", "Cost leadership"), ("truck", "Fast delivery"), ("handshake", "Trusted partner"))}
    assert CP._unit_icons(sl, placed, s) == 3
    alts = [c.get("descr") for c in sl.shapes._spTree.iter() if str(c.get("descr") or "").startswith("icon:")]
    assert len(alts) == 3
    for _, el in placed:
        assert int(el.find(f".//{A}bodyPr").get("lIns")) > 91440


def test_no_icons_past_the_limit_on_narrow_boxes_or_on_a_slide_that_has_icons():
    seven = [(i * 1.3 + 0.3, 1.25, f"Point {i}") for i in range(7)]
    sl, placed = _slide(seven)
    nouns = ["coins", "truck", "gear", "globe", "leaf", "shield", "rocket"]
    s = {"icon_items": _items(*[(n, f"Point {i}") for i, n in enumerate(nouns)])}
    assert CP._unit_icons(sl, placed, s) == 0                       # seven parts: over the slide's icon limit (6)
    sl, placed = _slide([(0.5, 3, "Cost leadership"), (4, 1.0, "Fast delivery")])
    s = {"icon_items": _items(("coins", "Cost leadership"), ("truck", "Fast delivery"))}
    assert CP._unit_icons(sl, placed, s) == 0                       # a narrow box: none, never some
    sl, placed = _slide([(0.5, 3, "Cost leadership"), (4, 3, "Fast delivery")])
    assert CP._unit_icons(sl, placed, s) == 2
    assert CP._unit_icons(sl, placed, s) == 0                       # already has icons: no second set


def test_unit_icons_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_UNIT_ICONS", "0")
    sl, placed = _slide([(0.5, 3, "Cost leadership"), (4, 3, "Fast delivery")])
    s = {"icon_items": _items(("coins", "Cost leadership"), ("truck", "Fast delivery"))}
    assert CP._unit_icons(sl, placed, s) == 0


def _fill(el, val):
    sp = el.spPr
    for f in sp.findall(f"{A}solidFill") + sp.findall(f"{A}noFill"):
        sp.remove(f)
    sf = etree.SubElement(sp, f"{A}solidFill")
    etree.SubElement(sf, f"{A}schemeClr", val=val)
    return sp


def test_open_panels_drop_the_sheet_behind_several_parts_and_keep_each_parts_own_fill(monkeypatch):
    """Every pale fill used to go, the segments of a wheel and the bands of a funnel too (0.0.53): a cycle was drawn with
    one of its six wedges. Only a sheet laid under several parts is open now, as on the engine's own pages."""
    monkeypatch.delenv("MH_PANEL_BOXES", raising=False)
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    sheet = sl.shapes.add_shape(1, Inches(0.5), Inches(0.5), Inches(9), Inches(4))
    words = [sl.shapes.add_textbox(Inches(1 + 2.5 * i), Inches(1), Inches(2), Inches(1)) for i in range(3)]
    for w in words:
        w.text_frame.text = "A part with words"
    segment = sl.shapes.add_shape(1, Inches(1), Inches(5), Inches(3), Inches(2))
    dot = sl.shapes.add_shape(9, Inches(6), Inches(5), Inches(0.3), Inches(0.3))
    for shp in (sheet, segment, dot, words[0]):
        _fill(shp._element, "bg2")
    CP._open_panels([(None, x._element) for x in (sheet, segment, dot, *words)])
    assert sheet._element.spPr.find(f"{A}noFill") is not None
    for kept in (segment, dot, words[0]):
        assert kept._element.spPr.find(f"{A}solidFill") is not None


def test_panel_boxes_setting_keeps_the_fill(monkeypatch):
    monkeypatch.setenv("MH_PANEL_BOXES", "1")
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    panel = sl.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(3))
    panel.text_frame.text = "A panel with words"
    _fill(panel._element, "bg2")
    CP._open_panels([(None, panel._element)])
    assert panel._element.spPr.find(f"{A}solidFill") is not None


def test_an_icon_found_for_a_noun_is_drawn_as_that_icon_not_read_as_a_meaning_again():
    key = R.icons_for_items([("balance", "Balance the portfolio", "")])[0]
    assert R.icon_ref(key, None) == ("lucide", "scale")             # a balance, never the "scale up" arrow


@pytest.mark.parametrize("noun,want", [("phone", "call"), ("clipboard", "content-paste"), ("bank", "account-balance")])
def test_other_sets_draw_the_same_object_not_a_variant(noun, want):
    from engines import icons as IC
    if not IC.index("material-rounded"):
        pytest.skip("material set not bundled")
    key = R.icons_for_items([(noun, noun, "")])[0]
    assert R.icon_ref(key, "material-rounded") == ("material-rounded", want)


def test_a_layouts_own_numbers_go_when_every_part_gets_an_icon():
    sl, placed = _slide([(1.2, 3, "Where we stand"), (5, 3, "Where we can win"), (9, 3, "Growth pillars")])
    for k, x in enumerate((0.4, 4.2, 8.2), 1):
        nb = sl.shapes.add_textbox(Inches(x), Inches(2), Inches(0.6), Inches(0.5))
        nb.text_frame.text = f"0{k}."
        placed.append((None, nb._element))
    s = {"icon_items": _items(("map", "Where we stand"), ("target", "Where we can win"), ("rocket", "Growth pillars"))}
    assert CP._unit_icons(sl, placed, s) == 3
    texts = [sh.text_frame.text for sh in sl.shapes if sh.has_text_frame]
    assert not any(t.startswith("0") for t in texts)
