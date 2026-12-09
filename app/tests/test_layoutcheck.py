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


def test_icons_are_native_vectors_by_default_and_pictures_are_allowed(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC
    prs = K.new_prs()
    K.cover(prs, "T", "S")
    sl = K.frame(prs, "A page about water that says something definite about the cycle today", "Source: x", 2, 2)
    ok = [K.icon(sl, m, 1 + i, 2, 0.5) for i, m in enumerate(["water", "sun", "growth"])]
    assert any(ok)
    p = tmp_path / "a.pptx"
    prs.save(str(p))
    assert not [f for f in LC.findings(p) if "picture" in f[1]]
    import zipfile
    assert not [n for n in zipfile.ZipFile(p).namelist() if n.startswith("ppt/media/")]
    from pptx.util import Inches
    from PIL import Image
    Image.new("RGB", (4, 4)).save(tmp_path / "x.png")
    sl.shapes.add_picture(str(tmp_path / "x.png"), Inches(1), Inches(4), Inches(1), Inches(1))
    q = tmp_path / "b.pptx"
    prs.save(str(q))
    assert not [f for f in LC.findings(q) if "picture" in f[1]]      # pictures are allowed (Hamza, 9 Dec): nothing flags them


def test_every_bar_is_named_a_repeated_chart_and_an_orphan_note_figure_are_found(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC
    prs = K.new_prs()
    K.cover(prs, "T", "S")
    cats = [f"Event {i}" for i in range(12)]
    for n in (2, 3):
        sl = K.frame(prs, "A page about event attendance that says something definite about the year", "Source: x", n, n)
        K.chart(sl, 0.6, 1.5, 7, 4, cats, [("Attendees", list(range(10, 22)))])
    prs.slides[2].notes_slide.notes_text_frame.text = "Mention the 183 who came."
    p = tmp_path / "c.pptx"
    prs.save(str(p))
    import zipfile
    xml = zipfile.ZipFile(p).read("ppt/charts/chart1.xml").decode() if "ppt/charts/chart1.xml" in zipfile.ZipFile(p).namelist() else \
        "".join(zipfile.ZipFile(p).read(n).decode() for n in zipfile.ZipFile(p).namelist() if n.startswith("ppt/charts/chart"))
    assert 'tickLblSkip val="1"' in xml
    got = [t for _, t in LC.findings(p)]
    assert any("same data" in t for t in got) and any("the 183" in t for t in got)


def test_an_icon_carries_the_decks_hex_colour(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    prs = K.new_prs()
    sl = K.frame(prs, "A page with one icon that must be drawn in the deck's own colour today", "Source: x", 2, 2)
    assert K.icon(sl, "water", 1, 2, 0.6, color=K.ACC)
    shp = [s for s in sl.shapes if s.name.startswith("ov_Icon")][-1]
    hexes = {str(c.rgb) for c in (shp.fill.fore_color if shp.fill.type else None, shp.line.color if shp.line.fill.type else None) if c is not None}
    assert hexes == {str(K.ACC)}


def test_a_stated_average_is_recomputed_from_the_pages_own_series(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC
    vals = [60, 70, 80, 62]            # mean 68
    def deck(avg):
        prs = K.new_prs()
        K.cover(prs, "T", "S")
        sl = K.frame(prs, "Partner attendance by event shows where the programme is strongest this year", "Source: x", 2, 2)
        K.chart(sl, 0.6, 1.5, 7, 4, ["A", "B", "C", "D"], [("Partners", vals)])
        K.bullets(sl, 8, 1.5, 4.5, 3, [f"The average is {avg} across the four events shown on the chart"])
        p = tmp_path / f"d{avg}.pptx"
        prs.save(str(p))
        return p
    assert not [t for _, t in LC.findings(deck(68)) if "recompute" in t]
    assert [t for _, t in LC.findings(deck(74)) if "recompute" in t]


def test_the_same_labelled_figure_with_two_values_is_found(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC

    def deck(a, b):
        prs = K.new_prs()
        K.cover(prs, "T", "S")
        for n, v in ((2, a), (3, b)):
            sl = K.frame(prs, f"Page {n} says something definite about how the programme is performing", "Source: x", n, n)
            K.bullets(sl, 0.6, 1.5, 8, 3, [f"The academic average is {v} attendees across the events held this year in total"])
        p = tmp_path / f"f{a}{b}.pptx"
        prs.save(str(p))
        return p
    assert not [t for _, t in LC.findings(deck(75, 75)) if "one figure" in t]
    assert [t for _, t in LC.findings(deck(75, 60)) if "one figure" in t]


def test_a_reordered_chart_and_a_repeated_table_are_found(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC
    prs = K.new_prs()
    K.cover(prs, "T", "S")
    a = K.frame(prs, "Attendance by event shows where the programme is strongest this year", "Source: x", 2, 2)
    K.chart(a, 0.6, 1.5, 7, 4, ["A", "B", "C"], [("n", [30, 20, 10])])
    b = K.frame(prs, "The ranking of the same events makes the pattern easier to see again", "Source: x", 3, 3)
    K.chart(b, 0.6, 1.5, 7, 4, ["Third", "Second", "First"], [("n", [10, 20, 30])], horizontal=True)
    rows = [["Finding", "Evidence", "Move"]] + [[f"Partners draw crowds {i}", "Partner events averaged higher attendance", "Deepen partnerships with societies"] for i in range(3)]
    for n in (4, 5):
        sl = K.frame(prs, f"A table page number {n} that says something definite about next year", "Source: x", n, n)
        K.table(sl, 0.6, 1.5, 12, [2, 5, 5], rows)
    p = tmp_path / "t.pptx"
    prs.save(str(p))
    got = [t for _, t in LC.findings(p)]
    assert any("same data" in t for t in got)
    assert any("repeats the table" in t for t in got)


def test_a_stacked_chart_shows_no_zero_labels(tmp_path):
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    prs = K.new_prs()
    sl = K.frame(prs, "Stacked bars carry no label for an empty segment on this page today", "Source: x", 1, 1)
    ch = K.chart(sl, 0.6, 1.5, 7, 4, ["A", "B"], [("x", [0, 3]), ("y", [2, 0])], stacked=True, legend=True)
    assert all(";;" in s.data_labels.number_format for s in ch.plots[0].series)


def test_unreadable_text_on_its_own_fill_is_a_finding(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches
    from engines.forge import layoutcheck as LC
    p = Presentation()
    sl = p.slides.add_slide(p.slide_layouts[6])
    sh = sl.shapes.add_shape(1, Inches(1), Inches(1), Inches(3), Inches(1))
    sh.fill.solid(); sh.fill.fore_color.rgb = RGBColor(0xC8, 0xE6, 0xC9)
    sh.text_frame.text = "white on light green"
    sh.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor(255, 255, 255)
    f = tmp_path / "c.pptx"
    p.save(str(f))
    assert any("unreadable" in t for _, t in LC.findings(f))


def test_the_so_what_label_is_readable_on_a_template_palette(tmp_path):
    import sys
    from pathlib import Path
    from pptx.dml.color import RGBColor
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engines" / "forge"))
    import kit as K
    from engines.forge import layoutcheck as LC
    old = (K.ACC, K.LG)
    try:
        K.ACC, K.LG = RGBColor.from_string("C8963E"), RGBColor.from_string("F1F3F6")
        prs = K.new_prs()
        sl = K.frame(prs, "t", "s", 2, 3)
        K.sowhat(sl, "x")
        f = tmp_path / "s.pptx"
        prs.save(str(f))
        assert not [x for x in LC.findings(f) if "unreadable" in x[1]]
    finally:
        K.ACC, K.LG = old


def test_overlapping_texts_and_an_empty_filled_box_are_findings(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches
    from engines.forge import layoutcheck as LC
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.slides.add_slide(p.slide_layouts[6])
    sl = p.slides.add_slide(p.slide_layouts[6])
    for y in (2.0, 2.3):
        sl.shapes.add_textbox(Inches(1), Inches(y), Inches(5), Inches(0.8)).text_frame.text = "a long enough line of text here"
    box = sl.shapes.add_shape(1, Inches(7), Inches(3), Inches(4), Inches(2))
    box.fill.solid(); box.fill.fore_color.rgb = RGBColor(0xDD, 0xDD, 0xDD)
    f = tmp_path / "o.pptx"
    p.save(str(f))
    got = " | ".join(t for _, t in LC.findings(f))
    assert "overlap" in got and "empty filled box" in got


def test_text_on_a_filled_shape_behind_it_is_checked_for_contrast(tmp_path):
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.util import Inches
    from engines.forge import layoutcheck as LC
    p = Presentation()
    sl = p.slides.add_slide(p.slide_layouts[6])
    bg = sl.shapes.add_shape(1, Inches(1), Inches(1), Inches(4), Inches(2))
    bg.fill.solid(); bg.fill.fore_color.rgb = RGBColor(0x1B, 0x2A, 0x4A)
    t = sl.shapes.add_textbox(Inches(1.2), Inches(1.2), Inches(3), Inches(1))
    t.text_frame.text = "dark default text on navy"
    f = tmp_path / "c.pptx"
    p.save(str(f))
    assert any("unreadable" in x for _, x in LC.findings(f))


def test_half_an_empty_page_body_is_a_finding(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import layoutcheck as LC
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.slides.add_slide(p.slide_layouts[6])
    sl = p.slides.add_slide(p.slide_layouts[6])
    sl.shapes.add_textbox(Inches(7.2), Inches(1.5), Inches(5.5), Inches(4.4)).text_frame.text = "Evidence on the right only, nothing on the left half of the page"
    f = tmp_path / "e.pptx"
    p.save(str(f))
    assert any("empty" in t for _, t in LC.findings(f))
    full = Presentation()
    full.slide_width, full.slide_height = Inches(13.333), Inches(7.5)
    full.slides.add_slide(full.slide_layouts[6])
    s2 = full.slides.add_slide(full.slide_layouts[6])
    s2.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(12.2), Inches(4.4)).text_frame.text = "full width"
    g = tmp_path / "f.pptx"
    full.save(str(g))
    assert not any("page body is empty" in t for _, t in LC.findings(g))


def test_a_percentage_must_be_a_percentage_in_the_facts_and_outside_sources_are_blocked(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import codedeck as C
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    p.slides.add_slide(p.slide_layouts[6])
    sl = p.slides.add_slide(p.slide_layouts[6])
    sl.shapes.add_textbox(Inches(1), Inches(1.5), Inches(11), Inches(3)).text_frame.text = "Move 60% of the budget. Source: whos-in.app, 2026. Industry talk drew 60 people."
    f = tmp_path / "n.pptx"
    p.save(str(f))
    got = " | ".join(t for _, t in C.numbers_unsupported(f, [{"id": "F1", "text": "Industry talk attendance 60"}]))
    assert "60%" in got and "whos-in.app" in got


def test_the_render_check_sees_text_on_text_and_words_broken_in_the_middle(tmp_path, monkeypatch):
    import shutil
    import pytest
    if not shutil.which("soffice"):
        pytest.skip("LibreOffice is not installed here")
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import render_text_check as RT
    p = Presentation()
    p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
    s = p.slides.add_slide(p.slide_layouts[6])
    s.shapes.add_textbox(Inches(1), Inches(2.0), Inches(6), Inches(0.5)).text_frame.text = "First block of words printed here today"
    s.shapes.add_textbox(Inches(1), Inches(2.1), Inches(6), Inches(0.5)).text_frame.text = "Second row of different text laid over it"
    tb = s.shapes.add_textbox(Inches(9), Inches(1), Inches(0.8), Inches(0.5))
    tb.text_frame.text = "Participated"
    tb.text_frame.word_wrap = True
    f = tmp_path / "r.pptx"
    p.save(str(f))
    got = " | ".join(t for _, t in RT.findings(f))
    assert "overlaps itself" in got
    assert "broken across two lines" in got or "Participated" in got
