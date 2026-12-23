"""A deck made on a client's own template is that client's deck: its master, layouts, theme, footer and page number stay whole, the
content stays inside the template's own areas, and the cover, section and closing pages are the template's (client_frame.py)."""
import sys
import zipfile
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import brand as B
from engines.forge import client_frame as CF
from engines.forge import engine as EN
from engines.forge import render as R
from engines.forge import template_ends as TE

KIT = Path(__file__).resolve().parents[2] / "testkit"
sys.path[:0] = [str(KIT), str(KIT / "masters")]
import make_client_templates as MT  # noqa: E402
import template_audit as TA  # noqa: E402

NAMES = ["northwind", "obsidian", "corvo", "halden", "bergmann", "petrel"]
SLIDES = [
    {"archetype": "cover", "title": "Results are ahead of plan", "subtitle": "Board update", "date": "December 2026"},
    {"archetype": "table_focus", "topic": "Regions", "title": "The South is the only region below plan, and the gap comes from one depot in Lyon",
     "subtitle": "Q3 2026 against plan, $M", "table": {"columns": ["Region", "Revenue", "Plan"], "highlight_rows": [2], "size": 12,
     "rows": [["North", "82.4", "79.0"], ["West", "38.2", "37.8"], ["South", "32.4", "35.1"]]}, "takeaway": {"text": "**Lyon accounts for $2.3M of the shortfall**"},
     "bullets": [{"text": "Lyon ran with 14% of driver posts empty"}], "source": {"text": "Management accounts, Q3 2026"}},
    {"archetype": "waterfall_bridge", "title": "Lower linehaul cost did more for profit than volume did", "chart": {"kind": "waterfall",
     "categories": ["Q3 2025", "Volume", "Wages", "Q3 2026"], "series": [{"name": "EBITDA", "values": [25.3, 7.9, -1.8, 31.4]}],
     "unit": "$M", "decimals": 1}, "takeaway": {"text": "Volume added $7.9M"}, "bullets": [{"text": "Volume: 11% more parcels"}],
     "source": {"text": "Management accounts, Q3 2026"}},
    {"archetype": "section_divider", "title": "What comes next"},
    {"archetype": "closing", "title": "Back the offer before the March decision", "steps": [
        {"action": "Approve the terms", "detail": "A three-year price hold.", "owner": "CEO", "timing": "January 2027"},
        {"action": "Set the fuel cover policy", "detail": "Hedge 60% of volume.", "owner": "CFO", "timing": "February 2027"},
        {"action": "Report on Lyon", "detail": "Margin until it is back at 13%.", "owner": "COO", "timing": "June 2027"}]},
]


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    d = tmp_path_factory.mktemp("client")
    out = {}

    def get(name):
        if name not in out:
            t = MT.make(name, d)
            prof = B.learn([str(t)], folder=str(d / f"{name}-look"))
            deck = d / f"{name}.pptx"
            res = R.render([dict(s) for s in SLIDES], str(deck), fix_labels=False, **B.render_kwargs(prof))
            src = prof.get("source_deck") or prof["template"]
            TE.apply(str(deck), src, "Results are ahead of plan")
            EN.ensure_closing(str(deck), src)
            out[name] = (t, prof, deck, res)
        return out[name]
    return get


@pytest.mark.parametrize("name", NAMES)
def test_a_deck_on_a_client_template_passes_the_template_audit(made, name):
    t, prof, deck, res = made(name)
    assert prof["client_frame"] and prof["template_mode"] == "master", prof["notes"]
    assert not res["errors"], res["errors"]
    assert TA.audit(str(deck), str(t)) == []


@pytest.mark.parametrize("name", NAMES)
def test_the_clients_theme_is_in_the_file_untouched(made, name):
    t, _prof, deck, _res = made(name)
    def scheme(p):
        prs = Presentation(str(p)) if str(p).endswith(".pptx") else CF_open(p)
        return CF._theme(prs.slide_masters[0])
    assert scheme(deck) == scheme(t)


def CF_open(p):
    from engines.forge.common import open_pptx
    return open_pptx(str(p))


def test_colours_on_the_pages_follow_the_clients_theme(made):
    _t, _p, deck, _r = made("obsidian")
    with zipfile.ZipFile(deck) as z:
        for n in z.namelist():
            if n.startswith("ppt/slides/slide") and n.endswith(".xml"):
                assert b"srgbClr" not in z.read(n), n


def test_the_label_in_a_bar_is_the_readable_colour(made):
    """White figures on Petrel's pale peach bars could not be read."""
    _t, prof, _d, _r = made("petrel")
    from engines.forge import chartforms as CH
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    with CF.on(prof["template"], {"client_frame": True}, None, []):
        tok = CH.THEME.set(CF.palette())
        try:
            assert CH.ink(TC.ACCENT_4) == TC.TEXT_1 and CH.ink(TC.TEXT_2) == TC.BACKGROUND_1
        finally:
            CH.THEME.reset(tok)


def test_the_engines_own_grid_comes_back_after_a_client_deck(made):
    before = {k: getattr(R, k) for k in CF._GRID}
    made("halden")
    assert {k: getattr(R, k) for k in CF._GRID} == before and CF.frame() is None
    assert before["LEFT"] == 0.6 and before["RIGHT"] == 12.733


def test_a_potx_without_slides_still_ends_on_its_closing_layout(made):
    _t, _p, deck, _r = made("petrel")
    s = Presentation(str(deck)).slides
    assert CF.CLOSING_RX.search(s[len(s) - 1].slide_layout.name)
    assert [x._element.cSld.get("name") for x in s].count("ov_cover") == 1


def test_a_cover_with_its_own_photo_is_the_clients_own_slide(tmp_path):
    from pptx.util import Inches
    t = MT.make("northwind", tmp_path)
    p = Presentation(str(t))
    p.slides[0].shapes.add_shape(1, Inches(8), Inches(1), Inches(4), Inches(4)).name = "Photo field"
    p.save(str(t))
    prof = B.learn([str(t)], folder=str(tmp_path / "look"))
    deck = tmp_path / "d.pptx"
    R.render([dict(s) for s in SLIDES], str(deck), fix_labels=False, **B.render_kwargs(prof))
    for _ in range(2):                                             # a second pass changes nothing
        TE.apply(str(deck), prof["source_deck"], "Results are ahead of plan")
    s = Presentation(str(deck)).slides
    assert "Photo field" in [x.name for x in s[0].shapes] and s[0].shapes.title.text == "Results are ahead of plan"
    assert len(s) == len(SLIDES) + 1


def test_the_clients_closing_page_is_not_held_to_the_content_pages_title(made, tmp_path):
    from engines.forge import spacing as S
    deck = str(made("petrel")[2])
    prs = Presentation(deck)
    for name in ("arch:end", "ov_closing"):                            # as drawn, and as set on the client's own page
        prs.slides[len(prs.slides) - 1]._element.cSld.set("name", name)
        prs.save(tmp_path / "d.pptx")
        got = S.audit(str(tmp_path / "d.pptx"))
        assert got[-1]["archetype"] == "end" and not got[-1]["findings"]   # its title sits where their closing layout has it


def test_the_company_name_and_footer_are_whole_and_never_a_page_number():
    from collections import Counter
    from engines.forge import brand as B

    def read(*texts):
        return B._name_and_footer([{"footer": Counter({t: n for n, t in zip(range(20, 0, -1), texts)}), "slides": 6}])
    assert read("\u2039#\u203a", "Corvo & Hale LLP. Privileged and confidential") == (
        "Corvo & Hale LLP", "Corvo & Hale LLP. Privileged and confidential")
    assert read("\u2039#\u203a") == (None, None)
    assert read("Northwind Meridian  |  Confidential")[0] == "Northwind Meridian"
    assert read("\u0634\u0631\u0643\u0629 \u0627\u0644\u0646\u064a\u0644 | 2026")[0] == "\u0634\u0631\u0643\u0629 \u0627\u0644\u0646\u064a\u0644"


def test_titles_are_the_message_alone_as_in_the_clients_own_decks(made):
    for key in ("northwind", "corvo"):                       # a template with no line over the title, and one with it
        titles = [sl.shapes.title.text_frame.text for sl in Presentation(str(made(key)[2])).slides if sl.shapes.title is not None]
        assert any(t.startswith("The South is the only region") for t in titles) and not any("|" in t for t in titles), titles


def test_points_side_by_side_under_a_table_keep_a_gap():
    """The first point ran up to the bullet of the second: "posts empty through* Posts were filled"."""
    from pptx import Presentation

    from engines.forge import render as R

    class Ctx:
        def __getattr__(self, name):
            return lambda *a, **k: None
    prs = Presentation()
    prs.slide_width = 12192000
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    points = [{"text": t} for t in ("Lyon ran with 14% of driver posts empty through August", "Posts were filled by 20 September", "Without Lyon it is on plan")]
    assert R._panel(Ctx(), {}, sl, 1, 0.6, 5, 12.1, 1.4, [{"text": "Lyon is the gap"}], points)
    R._open_boxes(prs)
    cols = [s for s in sl.shapes if s.name.startswith("ov_PanelCol")]
    assert len(cols) == 3 and all(s.text_frame.margin_left == 0 and s.text_frame.margin_right >= 0.2 * 914400 for s in cols)
