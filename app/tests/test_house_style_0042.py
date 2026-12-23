"""0.0.42 consulting house style (engines/forge/house.py): "Topic | message" titles, accent headings with a mark,
the outlined takeaway banner, the tinted conclusion column, the impact strip, the consulting Harvey matrix, segment
CAGR and figure rows on stacked columns, and "classic" still drawing the 0.0.41 look."""
import pytest
from pptx import Presentation

from engines.forge import house as HS
from engines.forge import render as R
from engines.forge import validate_pptx as VP

SRC = "Company management accounts, 2022 to 2025"
IN = 914400


@pytest.fixture(autouse=True)
def _style():
    HS.set_style(None)
    yield
    HS.set_style(None)


def _render(slides, tmp_path, name="deck.pptx", **kw):
    out = tmp_path / name
    r = R.render(slides, str(out), carry=False, density="balanced", fix_labels=False, **kw)
    return r, Presentation(str(out)), str(out)


def _named(sl, prefix):
    return [sh for sh in sl.shapes if sh.name.startswith(prefix)]


CASE = {"archetype": "grid", "topic": "Case example", "layout": "thirds", "source": SRC,
        "title": "Mid-market onboarding fix halved first-90-day churn in one quarter",
        "parts": [{"type": "text", "heading": "Context",
                   "lead": "Mid-market accounts churned at 4.1% a month in their first 90 days",
                   "bullets": ["Twice the rate of accounts over a year old",
                               "Exit surveys pointed to slow set-up, not price"]},
                  {"type": "text", "heading": "Actions taken", "lead": "Onboarding rebuilt around the first report",
                   "bullets": ["Guided set-up cut time to first report from 19 to 6 days",
                               "A named success manager for the first 60 days"]},
                  {"type": "stats", "heading": "Impact",
                   "items": [{"value": "-50%", "label": "first-90-day churn, Q3 on Q2"},
                             {"value": "6 days", "label": "to first live report, from 19"}]}]}

MIX = {"archetype": "grid", "topic": "Segment mix", "layout": "halves", "source": SRC,
       "title": "Enterprise grew 21% a year since 2022 and now earns the highest margin of the three segments",
       "parts": [{"type": "chart", "heading": "Revenue by segment, $m",
                  "chart": {"kind": "stacked_column", "categories": ["2022", "2023", "2024", "2025"],
                            "series": [{"name": "Enterprise", "values": [38, 49, 60, 68]},
                                       {"name": "Mid-market", "values": [61, 66, 72, 78]},
                                       {"name": "SMB", "values": [40, 42, 44, 43]}],
                            "segment_cagr": True, "rows": [{"label": "Customers",
                                                            "values": ["410", "455", "480", "495"]}]}},
                 {"type": "table", "heading": "Segment economics, 2025",
                  "table": {"columns": ["Segment", "Revenue, $m", "Gross margin"],
                            "rows": [["Enterprise", "68.0", "66%"], ["Mid-market", "78.0", "60%"],
                                     ["SMB", "43.0", "54%"], ["Total", "189.0", "61%"]], "total_row": True}}],
       "impacts": [{"figure": "21%", "text": "Enterprise revenue growth a year since 2022"},
                   {"figure": "66%", "text": "Enterprise gross margin, 6 points above mid-market"},
                   {"figure": "0.9%", "text": "Enterprise monthly churn, the lowest of the three"}]}

HARVEY = {"archetype": "grid", "topic": "Pricing options", "layout": "main_side", "source": SRC,
          "title": "A 15% enterprise list-price rise scores best on revenue and risk of the three options",
          "parts": [{"type": "harvey", "heading": "Options scored against the board's criteria",
                     "criteria": ["Revenue in 2027", "Churn risk", "Speed"],
                     "rows": [{"label": "List price +15%", "scores": [4, 3, 4]},
                              {"label": "Usage-based tier", "scores": [3, 2, 1]},
                              {"label": "Discount cap only", "scores": [1, 4, 4]}]},
                    {"type": "callout", "conclusion": True,
                     "text": "**Price is the decision needed this quarter**: the list rise adds about $1.4m a year"}]}


def test_split_topic_takes_a_short_noun_phrase_only():
    assert HS.split_topic("Segment mix | Enterprise grew 21% a year") == ("Segment mix", "|",
                                                                         "Enterprise grew 21% a year")
    assert HS.split_topic("Retention: churn fell to its lowest level")[0] == "Retention"
    assert HS.split_topic("Q3 2026: growth and margin improved")[0] == ""        # a figure is not a topic
    assert HS.split_topic("Pricing | too short")[0] == ""                         # the message needs 3 words
    assert HS.with_topic({"topic": "Pricing", "title": "List price rise wins on revenue"}) == \
        "Pricing | List price rise wins on revenue"
    assert HS.with_topic({"topic": "Pricing", "title": "Pricing | already led"}) == "Pricing | already led"


def test_style_defaults_to_consulting_and_falls_back_on_unknown(monkeypatch):
    monkeypatch.delenv("MH_HOUSE_STYLE", raising=False)
    assert HS.consulting()
    monkeypatch.setenv("MH_HOUSE_STYLE", "classic")
    assert HS.name() == "classic"
    monkeypatch.setenv("MH_HOUSE_STYLE", "nonsense")
    assert HS.name() == "consulting"
    HS.set_style("classic")
    monkeypatch.setenv("MH_HOUSE_STYLE", "consulting")
    assert HS.name() == "classic"


def test_topic_is_drawn_in_the_accent_before_the_message(tmp_path):
    _, prs, _ = _render([MIX], tmp_path)
    title = next(sh for sh in prs.slides[0].shapes if sh.has_text_frame and "Segment mix" in sh.text_frame.text)
    runs = [r for p in title.text_frame.paragraphs for r in p.runs]
    assert runs[0].text.startswith("Segment mix")
    assert runs[0].font.bold
    assert "Enterprise grew" in "".join(r.text for r in runs[1:])


def test_case_example_keeps_thirds_and_tints_the_impact_column(tmp_path):
    _, prs, path = _render([CASE], tmp_path)
    sl = prs.slides[0]
    tint = _named(sl, "ov_Tint")
    assert len(tint) == 1
    stats = _named(sl, "ov_role_numeral_Stat")
    assert stats and all(tint[0].left <= s.left and s.left + s.width <= tint[0].left + tint[0].width for s in stats)
    assert _named(sl, "ov_HeadingMark")                     # the accent mark under each heading
    v = VP.validate(path, VP.load_rules(), render=False, density="balanced")
    assert not [f for f in v["failures"] if f["rule"] in ("P7", "P8", "P9")], v["failures"]


def test_impact_strip_sits_under_the_exhibits_with_one_figure_per_impact(tmp_path):
    _, prs, path = _render([MIX], tmp_path)
    sl = prs.slides[0]
    strip = _named(sl, "ov_ImpactStrip")
    assert len(strip) == 1
    figs = [sh.text_frame.text for sh in _named(sl, "ov_role_numeral_ImpactFigure")]
    assert figs == ["21%", "66%", "0.9%"]
    above = [sh for sh in sl.shapes if sh.name.startswith(("Chart", "Table", "Card"))]
    assert all(sh.top + sh.height <= strip[0].top for sh in above)
    v = VP.validate(path, VP.load_rules(), render=False, density="balanced")
    assert not [f for f in v["failures"] if f["rule"] in ("P7", "P8", "P9")], v["failures"]


def test_segment_cagr_and_figure_rows_are_computed_from_the_data(tmp_path):
    _, prs, _ = _render([MIX], tmp_path)
    sl = prs.slides[0]
    cagr = sorted(sh.text_frame.text for sh in _named(sl, "ov_SegCagr") if sh.name != "ov_SegCagrHead")
    assert sorted(cagr) == sorted(["+21%", "+9%", "+2%"])                   # (68/38)^(1/3), (78/61)^(1/3), (43/40)^(1/3)
    head = _named(sl, "ov_SegCagrHead")[0].text_frame.text
    assert "CAGR" in head and "2022" in head and "2025" in head
    assert [sh.text_frame.text for sh in _named(sl, "ov_FigRow1_")] == ["410", "455", "480", "495"]
    assert _named(sl, "ov_FigRowLabel1")[0].text_frame.text == "Customers"


def test_shares_label_reads_value_and_share_where_it_fits(tmp_path):
    big = dict(MIX, layout="full", parts=[dict(MIX["parts"][0], chart=dict(MIX["parts"][0]["chart"], shares=True,
                                                                         segment_cagr=False, rows=None))])
    big.pop("impacts")
    _, prs, _ = _render([big], tmp_path)
    ch = next(sh for sh in prs.slides[0].shapes if sh.has_chart).chart
    texts = [pt.data_label.text_frame.text for s in ch.plots[0].series for pt in s.points
             if pt.data_label.has_text_frame]
    assert any(t.endswith("%)") and "(" in t for t in texts), texts
    assert "60 (34%)" in texts                                  # 60 of 176 in 2024


def test_harvey_rows_are_cells_with_their_label_inside_and_a_key(tmp_path):
    _, prs, path = _render([HARVEY], tmp_path)
    sl = prs.slides[0]
    cells = _named(sl, "ov_HvCell")
    assert [c.text_frame.text for c in cells] == ["List price +15%", "Usage-based tier", "Discount cap only"]
    assert not _named(sl, "ov_HvLabel")
    key = [sh.text_frame.text for sh in _named(sl, "ov_HvKey") if not sh.name.startswith("ov_HvKeyBall")]
    assert key == ["0 Weak", "1", "2", "3", "4 Strong"]     # every level a ball can show, with the score it stands for
    alts = [sh._element.xpath("./*[1]/p:cNvPr/@descr") for sh in _named(sl, "ov_HvKeyBall") if not sh.name.endswith("_fill")]
    assert all(a and a[0].startswith("Key: ") for a in alts)
    v = VP.validate(path, VP.load_rules(), render=False, density="balanced")
    assert not [f for f in v["failures"] if f["rule"] in ("P7", "P8", "P9")], v["failures"]


def test_conclusion_callout_is_an_outlined_banner(tmp_path):
    _, prs, _ = _render([HARVEY], tmp_path)
    sl = prs.slides[0]
    cal = _named(sl, "Callout")
    assert cal
    assert cal[0].line.fill.type is not None and cal[0].fill.type is not None
    assert "decision needed" in cal[0].text_frame.text if cal[0].has_text_frame else True


def test_classic_keeps_the_0041_look(tmp_path):
    _, prs, _ = _render([HARVEY, CASE], tmp_path, house_style="classic")
    for sl in prs.slides:
        assert not _named(sl, "ov_HeadingMark")
        assert not _named(sl, "ov_HvCell")
        assert not _named(sl, "ov_Tint")


def test_case_columns_carry_one_badge_each_by_meaning(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_AUTO_ICONS", "1")
    _, prs, path = _render([CASE], tmp_path)
    sl = prs.slides[0]
    alts = [sh._element.xpath("./*[1]/p:cNvPr/@descr")[0] for sh in _named(sl, "ov_HeadIcon")]
    assert len(alts) == 3
    assert [a.split(":")[2] for a in alts] == ["book-open", "list-checks", "trending-up"]
    v = VP.validate(path, VP.load_rules(), render=False, density="balanced")
    assert not [f for f in v["failures"] if f["rule"] in ("P7", "P8", "P9", "P17")], v["failures"]


def test_heading_icons_are_all_or_none():
    from engines.forge import parts as PT
    assert PT.heading_icon("Context") == "book-open"
    assert PT.heading_icon("Revenue by segment over the last four years") is None   # a sentence, not a label
    row = [(0, (0, 0, 1, 1), {"type": "text", "heading": "Context", "_row": True}),
           (1, (1, 0, 1, 1), {"type": "text", "heading": "Quarterly revenue by segment, $m", "_row": True})]
    assert all("_icon" not in p for _j, _b, p in PT.head_icons(row))


def test_banner_badge_says_decision_or_insight(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_AUTO_ICONS", "1")
    _, prs, _ = _render([HARVEY], tmp_path)
    icons = [sh._element.xpath("./*[1]/p:cNvPr/@descr")[0] for sh in _named(prs.slides[0], "ov_BannerIcon")]
    assert icons and ":flag:" in icons[0]


@pytest.mark.parametrize("style", ["consulting", "classic"])
def test_two_points_beside_a_chart_sit_mid_column_not_over_a_hole(tmp_path, style):
    """The Linux release self-check deck (packaging/linux/selfcheck.py): two short points beside a full-height chart
    left a 2.5in empty block under them, and P20 failed the 0.0.42 build."""
    from engines.forge.common import find_soffice
    if not find_soffice():
        pytest.skip("needs LibreOffice: P20 measures the render")
    slide = {"archetype": "column_trend", "title": "Berlin and Munich rents sit 13-20% below London",
             "chart": {"kind": "column", "categories": ["London", "Munich", "Berlin"],
                       "series": [{"name": "Rent", "values": [120, 104, 96]}], "unit": "£k", "decimals": 0},
             "takeaway": {"text": "Rent offsets part of the staff-cost gap"},
             "bullets": [{"text": "Berlin rent is £24k a year below London per café"},
                         {"text": "Munich rent is £16k below London per café"}],
             "source": {"text": "Source: company data"}}
    out = tmp_path / "deck.pptx"
    res = R.render([slide], str(out), carry=False, house_style=style)
    assert not res.get("errors")
    v = VP.validate(str(out), render=True)
    assert not [f for f in v["failures"] if f["status"] == "fail" and f["rule"] not in ("P12", "P13")], \
        [f["message"][:120] for f in v["failures"] if f["status"] == "fail"]
