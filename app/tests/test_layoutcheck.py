from pathlib import Path

import pytest

from engines.forge import layoutcheck as LC

RUNS = Path(__file__).resolve().parents[2] / "testkit" / "deck_runs" / "2026-12-09-"


def _need(p):
    if not p.exists():
        pytest.skip("bench fixture not in this checkout")
    return p


def test_water21_blank_page_footnote_on_table_and_repeated_icon_are_found():
    got = LC.findings(_need(Path(str(RUNS) + "water21/h/deck.pptx")))
    pages = {n: m for n, m in got}
    assert 2 in pages and "no body" in pages[2]
    assert any(n == 7 and "sits on top of a table" in m for n, m in got)
    assert any(n == 4 and "icon repeats" in m for n, m in got)


def test_thin3_repeated_loop_graphic_is_found():
    got = LC.findings(_need(Path(str(RUNS) + "thin3/deck.pptx")))
    assert any(n == 8 and "same graphic as page 4" in m for n, m in got)


def test_a_clean_deck_has_no_findings(tmp_path):
    from engines.forge import kit as K
    prs = K.new_prs()
    K.cover(prs, "A title", "Sub")
    sl = K.frame(prs, "One clear point is proven by the figures on this page", "Source: x, 2026", 2, 2)
    K.bullets(sl, 0.6, 1.8, 8, 3, ["First point with 12 units", "Second point with 30 units", "Third point with 7 units"])
    p = tmp_path / "d.pptx"
    prs.save(p)
    assert LC.findings(p) == []
