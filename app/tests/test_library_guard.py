"""A slide drawn from the library that fails a layout check is drawn natively on the next pass (library_pick.regressed)."""
import pytest

from engines.forge import library_pick as LP


@pytest.fixture(autouse=True)
def _a_new_deck():
    """What prefer() clears before each deck: a client's page drawn by an earlier test would keep its white space."""
    for kept in (LP.CHOSEN, LP.OWN, LP.GUARD_SEEN):
        kept.clear()
    yield
    for kept in (LP.CHOSEN, LP.OWN, LP.GUARD_SEEN):
        kept.clear()


def _res(*fails):
    return {"failures": [{"rule": r, "check": c, "slide": n} for r, c, n in fails]}


def test_only_library_slides_with_layout_findings_are_returned(monkeypatch):
    monkeypatch.delenv("MH_LIBRARY_GUARD", raising=False)
    LP.CHOSEN.clear()
    LP.CHOSEN.update({2: "item_a", 5: "item_b", 7: "item_c"})
    res = _res(("P20", "dead_space", 2), ("P1", "render_collision", 5), ("P20", "thin", 3),
               ("P13", "no_source_line", 7), ("P37", "overlay_clash", 7), ("P10", "body_words", 5))
    assert LP.regressed(res) == [2, 5, 7]


def test_content_findings_do_not_send_a_slide_back():
    LP.CHOSEN.clear()
    LP.CHOSEN.update({4: "item_a"})
    assert LP.regressed(_res(("P13", "no_source_line", 4), ("P14", "text_chart_mismatch", 4),
                             ("P10", "body_words", 4))) == []


def test_the_guard_can_be_turned_off(monkeypatch):
    LP.CHOSEN.clear()
    LP.CHOSEN.update({1: "item_a"})
    monkeypatch.setenv("MH_LIBRARY_GUARD", "0")
    assert LP.regressed(_res(("P20", "dead_space", 1))) == []


def test_nothing_chosen_nothing_returned():
    LP.CHOSEN.clear()
    assert LP.regressed(_res(("P20", "dead_space", 1))) == []


def test_the_slide_itself_is_drawn_once_for_all_the_layouts_tried(monkeypatch):
    """Every layout tried drew and measured the native slide again: minutes per slide with a large library."""
    from engines.forge import libcheck
    drawn = []
    monkeypatch.setattr(libcheck, "trial", lambda s, template=None: drawn.append(s["archetype"]) or f"/nowhere/{len(drawn)}/x.pptx")
    monkeypatch.setattr(libcheck, "measure", lambda p, order=None: {
        "findings": [], "arrows_against": 0, "gray": 0, "ghost": 0, "gray_text": 0, "hidden": 0, "empty": 0.2, "sizes": [18],
        "order": [], "missing": 0})
    monkeypatch.setattr(libcheck, "density", lambda p: 0.5)
    monkeypatch.setattr(libcheck, "hollow", lambda p: 0)
    monkeypatch.setattr(libcheck, "_spacing", lambda *a, **k: (0, 0))
    lib, own, kept = {"archetype": "library", "slots": {}}, {"archetype": "bullets"}, {}
    first = libcheck.compare(lib, own, [], None, kept)
    assert libcheck.compare(lib, own, [], None, kept) == first == libcheck.compare(lib, own, [])
    assert drawn == ["bullets", "library", "library", "bullets", "library"]      # the last call kept nothing
