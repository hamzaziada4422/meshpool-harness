"""Library shapes drawn as parts of native slides (library_pick.pick_part, parts._library_part), and the even look of a
series in a library layout (component._even_twins)."""
import copy

from lxml import etree

from engines.forge import component as CP
from engines.forge import library_pick as LP

NS = 'xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" ' \
     'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"'


def _shape(i, x, role, w=2.0, h=0.8):
    e = 914400
    return etree.fromstring(
        f'<p:sp {NS}><p:nvSpPr><p:cNvPr id="{i}" name="s{i}"/><p:cNvSpPr/><p:nvPr/></p:nvSpPr><p:spPr>'
        f'<a:xfrm><a:off x="{int(x * e)}" y="0"/><a:ext cx="{int(w * e)}" cy="{int(h * e)}"/></a:xfrm>'
        f'<a:prstGeom prst="chevron"><a:avLst/></a:prstGeom><a:solidFill><a:schemeClr val="{role}"/></a:solidFill>'
        f'</p:spPr></p:sp>')


def test_process_timeline_and_figure_parts_give_units():
    kind, units = LP.part_units({"type": "process", "steps": [{"title": "Plan", "text": "Agree the scope"},
                                                              {"title": "Build", "text": "Ship the pilot"},
                                                              {"title": "Run", "text": "Scale it"}]})
    assert kind == "process" and [u["head"] for u in units] == ["Plan", "Build", "Run"]
    kind, units = LP.part_units({"type": "timeline", "milestones": [{"date": "Q1 2027", "label": "Pilot"},
                                                                    {"date": "Q3 2027", "label": "Roll out"},
                                                                    {"date": "Q1 2028", "label": "Review"}]})
    assert kind == "timeline" and units[0]["head"] == "Q1 2027"
    kind, units = LP.part_units({"type": "stats", "items": [{"value": "$12M", "label": "saved"},
                                                            {"value": "18%", "label": "faster"}]})
    assert kind == "figures" and units[1]["value"] == "18%"


def test_parts_a_library_shape_cannot_draw_well_stay_native():
    assert LP.part_units({"type": "process", "steps": [{"title": "Only one"}]}) is None
    assert LP.part_units({"type": "stats", "items": [{"value": "high", "label": "risk"},
                                                     {"value": "low", "label": "cost"}]}) is None
    assert LP.part_units({"type": "stats", "style": "big", "items": [{"value": "1", "label": "a"},
                                                                     {"value": "2", "label": "b"}]}) is None
    assert LP.part_units({"type": "timeline", "milestones": [{"date": "soon", "label": "a"},
                                                             {"date": "later", "label": "b"}]}) is None
    assert LP.part_units({"type": "chart"}) is None


def test_library_parts_can_be_turned_off_and_respect_a_native_slide(monkeypatch):
    part = {"type": "process", "steps": [{"title": t, "text": "x"} for t in ("A", "B", "C", "D")]}
    monkeypatch.setenv("MH_LIBRARY_PARTS", "0")
    assert LP.pick_part(part, (0.6, 2.0, 12.0, 4.4), {}) is None
    monkeypatch.setenv("MH_LIBRARY_PARTS", "1")
    assert LP.pick_part(part, (0.6, 2.0, 12.0, 4.4), {"library": False}) is None
    assert LP.pick_part(part, (0.6, 2.0, 12.0, 4.4), {"fixed": True}) is None
    assert LP.pick_part(part, (0.6, 2.0, 2.0, 0.8), {}) is None      # a sliver of a region


def test_a_template_highlight_in_a_series_of_equal_shapes_is_evened():
    placed = [(1, _shape(1, 0, "tx2")), (2, _shape(2, 2.2, "accent1")), (3, _shape(3, 4.4, "accent1")),
              (4, _shape(4, 6.6, "accent1"))]
    CP._even_twins(placed)
    assert [CP._scheme_fill_role(el) for _, el in placed] == ["accent1"] * 4


def test_two_way_splits_and_mixed_sizes_are_left_as_drawn():
    two = [(1, _shape(1, 0, "tx2")), (2, _shape(2, 2.2, "tx2")), (3, _shape(3, 4.4, "accent1")),
           (4, _shape(4, 6.6, "accent1"))]
    before = [CP._scheme_fill_role(el) for _, el in copy.deepcopy(two)]
    CP._even_twins(two)
    assert [CP._scheme_fill_role(el) for _, el in two] == before
    mixed = [(1, _shape(1, 0, "tx2", w=1.0)), (2, _shape(2, 2.2, "accent1")), (3, _shape(3, 4.4, "accent1"))]
    CP._even_twins(mixed)
    assert CP._scheme_fill_role(mixed[0][1]) == "tx2"


def test_icons_on_every_step_are_detected():
    icons = [(i, _shape(i, i, "accent1", w=0.4, h=0.4)) for i in range(4)]
    for _, el in icons:                                    # an icon is a drawn glyph, not a preset shape
        sp = el.find("{http://schemas.openxmlformats.org/presentationml/2006/main}spPr")
        pg = sp.find("{http://schemas.openxmlformats.org/drawingml/2006/main}prstGeom")
        sp.replace(pg, etree.fromstring(f'<a:custGeom {NS}/>'))
    assert CP._iconed(icons, 4)
    assert not CP._iconed(icons[:2], 4)


def test_a_part_never_starts_the_registry_build(monkeypatch):
    from engines.forge.assets import registry as RG
    started = []
    monkeypatch.setattr(RG, "ready", lambda: False)
    monkeypatch.setattr(RG, "ensure", lambda wait=False: started.append(1) or False)
    monkeypatch.setattr(RG, "lookup", lambda *a, **k: started.append(1) or [])
    units = [{"head": t, "value": "", "body": "x", "prov": None, "icon": None} for t in "ABCD"]
    assert LP._part_registry("process", units, (0.6, 2.0, 12.0, 4.4), set()) is None
    assert started == []
