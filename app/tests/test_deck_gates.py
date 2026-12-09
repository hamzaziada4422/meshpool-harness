import io

from PIL import Image
from pptx import Presentation
from pptx.util import Inches

from engines.forge import deck_gates as G


def _png(color):
    b = io.BytesIO()
    Image.new("RGB", (40, 40), color).save(b, "PNG")
    b.seek(0)
    return b


def _deck(path, n_content=2, cover_pic="red", close_pic="blue", closing_text="Thank you", body="Revenue grew 12% in 2025 on 340 orders"):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    lay = prs.slide_layouts[6]
    s = prs.slides.add_slide(lay)
    if cover_pic:
        s.shapes.add_picture(_png(cover_pic), Inches(1), Inches(1), Inches(2), Inches(2))
    s.shapes.add_textbox(Inches(1), Inches(4), Inches(8), Inches(1)).text_frame.text = "Title"
    for i in range(n_content):
        c = prs.slides.add_slide(lay)
        c.shapes.add_textbox(Inches(1), Inches(1), Inches(10), Inches(1)).text_frame.text = f"Page {i} " + body
    e = prs.slides.add_slide(lay)
    if close_pic:
        e.shapes.add_picture(_png(close_pic), Inches(1), Inches(1), Inches(2), Inches(2))
    e.shapes.add_textbox(Inches(1), Inches(4), Inches(8), Inches(1)).text_frame.text = closing_text
    prs.save(str(path))
    return path


def test_content_slides_subtracts_cover_and_closing():
    assert G.content_slides("6-8") == 6
    assert G.content_slides(8) == 6
    assert G.content_slides(None) is None
    assert G.content_slides("1") == 1


def test_slide_count_range(tmp_path):
    d = _deck(tmp_path / "d.pptx", 6)          # 8 slides
    assert G.slide_count(d, "6-8") == []
    assert G.slide_count(d, "3-5") and "8 slides" in G.slide_count(d, "3-5")[0][1]
    assert G.slide_count(d, None) == []


def test_template_ends_detects_missing_pictures_and_long_closing(tmp_path):
    t = _deck(tmp_path / "t.pptx", 1)
    assert G.template_ends(_deck(tmp_path / "ok.pptx", 2), t) == []
    bad = G.template_ends(_deck(tmp_path / "bad.pptx", 2, cover_pic=None, closing_text="Thank you " + "word " * 40), t)
    msgs = " ".join(m for _, m in bad)
    assert "cover is not the template's own" in msgs and "closing carries more text" in msgs


def test_numbers_unsupported_flags_invented_figure_and_outside_source(tmp_path):
    d = _deck(tmp_path / "n.pptx", 1, body="Budget 60% of 900 per acme-data.com")
    facts = [{"text": "Revenue grew 12% in 2025 on 340 orders"}]
    msgs = " ".join(m for _, m in G.numbers_unsupported(d, facts))
    assert "in no fact" in msgs and "acme-data.com" in msgs
    ok = _deck(tmp_path / "o.pptx", 1)
    assert G.numbers_unsupported(ok, facts) == []


def test_run_and_report_worst_first(tmp_path):
    t = _deck(tmp_path / "t.pptx", 1)
    d = _deck(tmp_path / "d.pptx", 4, cover_pic=None)
    f = G.run(d, template=t, facts=[{"text": "Revenue grew 12% in 2025 on 340 orders"}], requested="3-4", render=False)
    assert any("cover" in m for _, m in f) and any("slides" in m for _, m in f)
    assert G.report(d, template=t, requested="3-4", render=False).startswith("deck gates: ")


def test_layout_and_render_checks_run_on_a_plain_deck(tmp_path):
    d = _deck(tmp_path / "p.pptx", 1)
    assert isinstance(G.run(d, render=False), list)
    from engines.forge import render_text_check as RTC
    assert isinstance(RTC.findings(d), list)


def test_dedupe_findings_and_reply_lines():
    f = [(2, "'Scale' is unreadable on its fill (FFFFFF on F58550)"), (2, "'Redesign' is unreadable on its fill (FFFFFF on F58550)"), (4, "about half of the page body is empty")]
    d = G.dedupe(f)
    assert len(d) == 2 and "and 1 more" in d[0][1]
    txt = G.reply_lines(f)
    assert txt.startswith("Open in the file (2)") and txt.count("unreadable") == 1
    assert G.reply_lines([]) == ""


def test_dedupe_facts_counts_one_event_once():
    facts = [{"text": "SOA symposium ushered event drew 200 attendees"}, {"text": "Largest owned event symposium ushered drew 200 attendees"},
             {"text": "Alumni dinner had 50 attendees"}]
    assert len(G.dedupe_facts(facts)) == 2
