"""Deck structure and chrome (engines/forge/chrome.py): cover variants, section dividers, the agenda's page ranges,
running chrome (confidentiality mark, DRAFT tag, header logos, tracker tabs) and their mirroring in Arabic decks."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("MH_FETCH_LOGOS", "0")

from pptx import Presentation  # noqa: E402
from pptx.util import Emu  # noqa: E402

from engines.forge import chrome as CH  # noqa: E402
from engines.forge.render import render  # noqa: E402

CHART = {"kind": "bar", "categories": ["North", "South", "East"],
         "series": [{"name": "Revenue", "values": [420, 310, 220]}], "unit": "$m"}
W = Emu(Presentation().slide_width).inches if False else 13.333


def _content(title, sec, ar=False):
    return {"archetype": "bar_takeaway", "title": title, "subtitle": "الإيرادات" if ar else "Revenue, $m",
            "chart": CHART, "takeaway": {"text": "الشمال يقود" if ar else "North carries growth"},
            "bullets": ["نما الشمال 18%", "الغرب ثابت"] if ar else ["North grew 18%", "West flat"],
            "source": {"text": "حسابات الشركة" if ar else "Company accounts"}, "section": sec}


def _deck(ar=False, pages=(2, 3, 1)):
    secs = ["أين نقف", "آفاق السوق", "ما نوصي به"] if ar else ["Where we stand", "Market outlook", "What we recommend"]
    rows = [{"no": str(i + 1), "title": x, "detail": f"Claim {x}", "page": 3, "icon": x} for i, x in enumerate(secs)]
    slides = [{"archetype": "cover", "title": "خطة نمو نورثويند" if ar else "Northwind growth plan",
               "subtitle": "Board discussion", "date": "December 2026"},
              {"archetype": "agenda", "title": "جدول المحتويات" if ar else "Agenda", "sections": rows}]
    k = 0
    for i, (sec, n) in enumerate(zip(secs, pages)):
        slides.append({"archetype": "section_divider", "section_style": "bar", "title": sec, "section": sec, "current": str(i + 1),
                       "sections": rows})
        for _ in range(n):
            k += 1
            slides.append(_content(f"نما الشمال في الجزء {k}" if ar else f"North revenue grew in part {k}", sec, ar))
    return slides


def _logo(tmp_path, name, colour):
    p = tmp_path / f"{name}.svg"
    p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 120 40"><rect width="120" height="40" '
                 f'fill="#{colour}"/></svg>')
    return str(p)


def _build(tmp_path, slides, **brand):
    out = tmp_path / "d.pptx"
    res = render(slides, str(out), fix_labels=False, brand=brand)
    return Presentation(str(out)), res


def _names(sl):
    return {sh.name: sh for sh in sl.shapes}


def _x(sh):
    return sh.left / 914400, (sh.left + sh.width) / 914400


# ------------------------------------------------------------------ agenda page ranges
def test_agenda_page_ranges_come_from_the_deck_as_built(tmp_path):
    prs, res = _build(tmp_path, _deck(pages=(2, 3, 1)))
    ag = _names(prs.slides[1])
    # pages: 1 cover, 2 agenda, 3 divider 1, 4-5 section 1, 6 divider 2, 7-9 section 2, 10 divider 3, 11 section 3
    assert ag["AgendaPage1"].text_frame.text == "03 - 05"
    assert ag["AgendaPage2"].text_frame.text == "06 - 09"
    assert ag["AgendaPage3"].text_frame.text == "10 - 11"
    assert not res["errors"]


def test_page_ranges_count_continuation_pages_and_single_pages():
    assert CH.page_ranges([(3, "A"), (4, "a"), (7, "B")]) == {"a": (3, 4), "b": (7, 7)}
    assert CH.range_text(3, 7) == "03 - 07" and CH.range_text(9, 9) == "09" and CH.range_text(12, 15) == "12 - 15"


def test_page_ranges_follow_slides_that_continue_on_a_second_page(tmp_path):
    rows = [{"label": f"Row {i}", "cells": [str(i), "x"]} for i in range(40)]
    long_ = {"archetype": "table_focus", "title": "A long table", "section": "Market outlook",
             "table": {"columns": ["Item", "Value"], "rows": [[f"Item {i}", str(i)] for i in range(60)]},
             "source": {"text": "Company accounts"}}
    slides = _deck(pages=(1, 1, 1))
    slides.insert(5, long_)
    prs, res = _build(tmp_path, slides)
    ag = _names(prs.slides[1])
    last = ag["AgendaPage3"].text_frame.text
    total = len(prs.slides)
    assert last.endswith(f"{total:02d}")                          # the last section ends on the last page built
    if any("continuation" in e for e in res["errors"]):
        assert int(ag["AgendaPage2"].text_frame.text.split(" - ")[1]) > 7


# ------------------------------------------------------------------ section dividers
def test_divider_has_numeral_section_name_rule_and_watermark(tmp_path):
    prs, _ = _build(tmp_path, _deck())
    d = _names(prs.slides[2])
    assert prs.slides[2].shapes.title.text_frame.text == "Where we stand"       # the number stands once, as the large numeral
    assert {"ov_DividerBar", "ov_DividerRule", "ov_DividerWatermark", "ov_DividerClaim"} <= set(d)
    assert d["ov_DividerWatermark"].text_frame.text == "01"
    assert d["ov_DividerClaim"].text_frame.text == "Claim Where we stand"
    assert "SourceRule" not in d                                   # a divider is not a content page


def test_divider_watermark_is_the_firm_name_when_the_brand_has_one(tmp_path):
    prs, _ = _build(tmp_path, _deck(), firm="Meridian")
    assert _names(prs.slides[2])["ov_DividerWatermark"].text_frame.text == "Meridian"


def test_dividers_between_sections_only_with_three_sections_and_a_long_enough_deck():
    plan = [{"archetype": "cover", "title": "T"}] + [
        {"node": f"{i}", "archetype": "bar_takeaway", "title": f"s{i}", "section": f"Sec {i // 2}"} for i in range(6)]
    assert CH.divider_count(plan) == 3
    out = CH.add_dividers(plan, 3)
    arch = [x["archetype"] for x in out]
    assert arch.count("section_divider") == 3 and out[1]["archetype"] == "section_divider"
    assert out[1]["title"] == "Sec 0" and out[4]["archetype"] == "section_divider"
    two = [x for x in plan if x.get("section") in (None, "Sec 0", "Sec 1")]
    assert CH.divider_count(two) == 0 and CH.add_dividers(two, 2) == two     # two sections: no dividers
    assert CH.want_dividers("A deck", 20) and not CH.want_dividers("A deck", 12)
    assert CH.want_dividers("A deck with section dividers", 12) and not CH.want_dividers("no dividers please", 20)
    assert not CH.want_dividers("A deck", 20, {"dividers": False})


# ------------------------------------------------------------------ running chrome
def test_confidential_mark_is_off_by_default_and_on_when_asked(tmp_path):
    prs, _ = _build(tmp_path, _deck())
    assert all("ov_ChromeConfidential" not in _names(sl) for sl in prs.slides)   # only when the request asks (Hamza, 9 Dec)
    prs, _ = _build(tmp_path, _deck(), confidential=True)
    for i in (0, 1, 2, 3):
        sh = _names(prs.slides[i])["ov_ChromeConfidential"]
        assert sh.text_frame.text == "Strictly Private & Confidential"
        if i:
            assert _x(sh)[1] == pytest.approx(12.733, abs=0.02)     # top right, on the right margin
        else:                                                       # a cover's right side is its art: over the title there
            assert min(abs(_x(sh)[1] - 12.733), abs(_x(sh)[0] - 0.6)) < 0.02
        assert sh.top / 914400 < 0.25
    prs, _ = _build(tmp_path, _deck(), confidential=False)
    assert all("ov_ChromeConfidential" not in _names(sl) for sl in prs.slides)
    prs, _ = _build(tmp_path, _deck(), confidential="Internal use only")
    assert _names(prs.slides[3])["ov_ChromeConfidential"].text_frame.text == "Internal use only"


def test_draft_tag_is_optional_and_sits_left_of_the_mark(tmp_path):
    prs, _ = _build(tmp_path, _deck())
    assert all("ov_ChromeDraftBox" not in _names(sl) for sl in prs.slides)
    prs, _ = _build(tmp_path, _deck(), draft=True, confidential=True)
    d = _names(prs.slides[3])
    assert d["ov_ChromeDraftBox"].text_frame.text == "DRAFT"
    assert _x(d["ov_ChromeDraftBox"])[1] <= _x(d["ov_ChromeConfidential"])[0] + 1e-6
    assert "ov_ChromeDraftBox" in _names(prs.slides[0])             # the cover carries it too


def test_header_logos_client_and_advisor_sit_top_right_and_the_title_clears_them(tmp_path):
    cl, ad = _logo(tmp_path, "client", "0B6E4F"), _logo(tmp_path, "advisor", "E0B100")
    prs, _ = _build(tmp_path, _deck(), client_logo=cl, advisor_logo=ad)
    d = _names(prs.slides[3])
    c, a = d["ov_ChromeLogo_client"], d["ov_ChromeLogo_advisor"]
    assert _x(a)[1] == pytest.approx(12.733, abs=0.02) and _x(c)[1] < _x(a)[0]     # advisor outermost
    assert c.top / 914400 < 0.6 and a.top / 914400 < 0.6
    title = prs.slides[3].shapes.title
    assert _x(title)[1] <= _x(c)[0] + 1e-6                          # the title ends before the first logo
    assert d["TitleRule"].width / 914400 > 12.0                     # the rule stays full width
    prs, _ = _build(tmp_path, _deck())
    assert not any(k.startswith("ov_ChromeLogo") for k in _names(prs.slides[3]))


def test_tracker_tabs_show_the_current_section(tmp_path):
    prs, _ = _build(tmp_path, _deck(), tracker=True)
    d = _names(prs.slides[7])                                       # a slide of section 2
    tabs = [d[f"ov_TrackerTab{i}"] for i in (1, 2, 3)]
    assert [t.top / 914400 for t in tabs] == [pytest.approx(7.24, abs=0.01)] * 3
    assert tabs[0].left < tabs[1].left < tabs[2].left
    fills = [t.fill.fore_color.theme_color for t in tabs]
    assert fills[1] != fills[0] == fills[2]                         # only the current tab is dark
    assert tabs[1].text_frame.text.startswith("02")
    assert "ov_TrackerTab1" not in _names(prs.slides[2])            # no tabs on a divider
    prs, _ = _build(tmp_path, _deck())
    assert "ov_TrackerTab1" not in _names(prs.slides[7])            # off by default


def test_page_number_and_source_line_stay(tmp_path):
    prs, _ = _build(tmp_path, _deck(), tracker=True, draft=True)
    d = _names(prs.slides[3])
    assert d["Source"].text_frame.text.startswith("Source:") and d["Firm"].text_frame.text.strip().endswith("4")


# ------------------------------------------------------------------ cover variants
def _bottom(sl):
    return max((sh.top + sh.height) / 914400 for sh in sl.shapes)


@pytest.mark.parametrize("style", ["diagonal", "band"])
def test_graphic_covers_carry_the_title_and_a_colour_block(tmp_path, style):
    cl, ad = _logo(tmp_path, "client", "0B6E4F"), _logo(tmp_path, "advisor", "E0B100")
    prs, _ = _build(tmp_path, _deck(), cover_style=style, client_logo=cl, advisor_logo=ad, client="Northwind")
    c = _names(prs.slides[0])
    assert "ov_CoverBlock" in c and "ov_CoverStripe" in c and "CoverBar" in c
    assert prs.slides[0].shapes.title.text_frame.text == "Northwind growth plan"
    assert {"ov_ChromeLogo_client", "ov_ChromeLogo_advisor"} <= set(c)
    assert c["Date"].text_frame.text == "December 2026  |  Northwind"
    assert c["ov_CoverBlock"].width / 914400 > 5                      # a large block, not a corner mark
    t = prs.slides[0].shapes.title
    assert (t.top + t.height) / 914400 < 5.0                          # the title sits above the block


def test_photo_cover_puts_a_colour_block_over_the_supplied_picture(tmp_path):
    from PIL import Image
    img = tmp_path / "photo.png"
    Image.new("RGB", (1600, 900), (40, 90, 140)).save(img)
    prs, _ = _build(tmp_path, _deck(), cover_style="photo", cover_image=str(img))
    c = _names(prs.slides[0])
    assert "ov_CoverPicture" in c and "ov_CoverBlock" in c
    assert c["ov_CoverPicture"].width / 914400 == pytest.approx(13.333, abs=0.01)
    names = [sh.name for sh in prs.slides[0].shapes]
    assert names.index("ov_CoverPicture") < names.index("ov_CoverBlock")
    assert prs.slides[0].shapes.title.text_frame.text == "Northwind growth plan"
    # no picture supplied: the style falls back to the diagonal graphic rather than an empty page
    prs, _ = _build(tmp_path, _deck(), cover_style="photo")
    assert "ov_CoverPicture" not in _names(prs.slides[0]) and "ov_CoverBlock" in _names(prs.slides[0])


def test_the_dark_cover_is_drawn_when_it_is_asked_for(tmp_path):
    prs, _ = _build(tmp_path, _deck(), cover_style="dark")           # with no style asked for, the deck's words choose (openings.py)
    assert "ov_CoverField" in _names(prs.slides[0])                  # the original navy cover
    assert CH.cover_style({}) == "dark"
    prs, _ = _build(tmp_path, _deck(), cover_style="dark", advisor_logo=_logo(tmp_path, "a", "E0B100"))
    assert "ov_CoverField" in _names(prs.slides[0]) and "ov_ChromeLogoPlate" in _names(prs.slides[0])


def test_chrome_look_reads_the_request():
    assert CH.chrome_look("A board deck, mark it draft, with tracker tabs and section dividers") == {
        "draft": True, "tracker": True, "dividers": True}
    assert CH.chrome_look("Deck with no confidentiality mark and a diagonal cover")["confidential"] is False
    assert CH.chrome_look("diagonal cover")["cover_style"] == "diagonal"
    assert CH.chrome_look("A first draft of the plan") == {}                  # "draft of" is prose, not a tag
    assert CH.chrome_look("x", {"draft": True, "cover_style": "band"}) == {"draft": True, "cover_style": "band"}


# ------------------------------------------------------------------ Arabic decks mirror
def test_arabic_divider_agenda_and_chrome_mirror(tmp_path):
    cl, ad = _logo(tmp_path, "client", "0B6E4F"), _logo(tmp_path, "advisor", "E0B100")
    kw = dict(client_logo=cl, advisor_logo=ad, draft=True, tracker=True, confidential=True)
    en, _ = _build(tmp_path, _deck(), **kw)
    ar, _ = _build(tmp_path, _deck(ar=True), **kw)
    mid = 13.333 / 2
    # divider: the title block starts on the right in Arabic, on the left in English
    e_t, a_t = en.slides[2].shapes.title, ar.slides[2].shapes.title
    assert _x(e_t)[0] < mid < _x(e_t)[1] and _x(a_t)[1] > mid
    assert _x(_names(en.slides[2])["ov_DividerBar"])[0] < 1 and _x(_names(ar.slides[2])["ov_DividerBar"])[1] > 12.3
    e_w, a_w = _x(_names(en.slides[2])["ov_DividerWatermark"]), _x(_names(ar.slides[2])["ov_DividerWatermark"])
    assert e_w[0] > mid and a_w == pytest.approx((13.333 - e_w[1], 13.333 - e_w[0]), abs=0.02)      # the numeral, on the far side
    assert _names(ar.slides[2])["ov_DividerWatermark"].text_frame.text == "01"
    # agenda: page ranges move from the right edge to the left edge and are left aligned there
    e_p, a_p = _names(en.slides[1])["AgendaPage1"], _names(ar.slides[1])["AgendaPage1"]
    assert _x(e_p)[1] == pytest.approx(12.733, abs=0.02) and _x(a_p)[0] == pytest.approx(0.6, abs=0.02)
    assert a_p.text_frame.text == "03 - 05"
    from pptx.enum.text import PP_ALIGN
    assert e_p.text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT
    assert a_p.text_frame.paragraphs[0].alignment == PP_ALIGN.LEFT
    # content slide chrome: confidentiality mark, draft tag and logos on the left, in Arabic
    e_c, a_c = _names(en.slides[3]), _names(ar.slides[3])
    assert _x(e_c["ov_ChromeConfidential"])[1] == pytest.approx(12.733, abs=0.02)
    assert _x(a_c["ov_ChromeConfidential"])[0] == pytest.approx(0.6, abs=0.02)
    assert a_c["ov_ChromeConfidential"].text_frame.text == "سري للغاية" and a_c["ov_ChromeDraftBox"].text_frame.text == "مسودة"
    assert _x(a_c["ov_ChromeLogo_advisor"])[0] == pytest.approx(0.6, abs=0.03)
    assert _x(a_c["ov_ChromeLogo_client"])[0] > _x(a_c["ov_ChromeLogo_advisor"])[0]   # the order flips too
    # tracker tabs: the first section's tab is on the right
    a_t1, a_t3 = _names(ar.slides[3])["ov_TrackerTab1"], _names(ar.slides[3])["ov_TrackerTab3"]
    assert a_t1.left > a_t3.left
    e_t1, e_t3 = _names(en.slides[3])["ov_TrackerTab1"], _names(en.slides[3])["ov_TrackerTab3"]
    assert e_t1.left < e_t3.left
