"""A slide drawn from the library that fails a layout check is drawn natively on the next pass (library_pick.regressed)."""
from engines.forge import library_pick as LP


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
