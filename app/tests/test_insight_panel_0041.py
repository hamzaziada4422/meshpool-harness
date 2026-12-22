"""0.0.41 second polish round (owner review of the example deck): charts condensed on the left with a panel on the
right that carries the key figures and the numbered insights; a bridge whose steps are small against its totals
starts its axis above zero, with break marks on the totals; stacked series labelled whole; a stacked chart in a row of
peers takes its legend on top so the baselines meet; figures on pillar cards and step cards."""
import json
import sys
import warnings
from pathlib import Path

from pptx import Presentation

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import parts as P  # noqa: E402
from engines.forge import render as R  # noqa: E402

EMU = 914400
SRC = {"text": "Company management accounts", "prov": ["F1"]}
COVER = {"archetype": "cover", "title": "Q3 results", "subtitle": "Board update"}
INSIGHTS = [{"lead": "Growth sped up", "text": "Revenue rose $5.0m in Q3, more than the two quarters before"},
            {"lead": "Margin came from cost", "text": "Hosting fell from 21% to 18% of revenue after the repricing"},
            {"lead": "The gain should hold", "text": "The hosting rate is fixed to 2028"}]
METRICS = [{"value": "+12%", "label": "Revenue, Q3 on Q2"}, {"value": "+3.0 pts", "label": "Gross margin"},
           {"value": "$5.0m", "label": "Revenue added"}]
Q = ["Q4 25", "Q1 26", "Q2 26", "Q3 26"]


def _chart(title, vals, unit="$m", kind="column"):
    return {"type": "chart", "heading": title,
            "chart": {"kind": kind, "categories": Q, "series": [{"name": title, "values": vals}], "unit": unit}}


TWO = {"archetype": "grid", "layout": "halves", "source": SRC,
       "title": "Revenue grew 12% while gross margin rose 3 points, so growth did not cost margin",
       "parts": [_chart("Revenue, $m", [39, 41, 43, 48]), _chart("Gross margin, %", [56, 57, 58, 61], "%", "line")],
       "takeaway": {"text": "**Scale and margin improved together** for the first time in four quarters"},
       "metrics": METRICS, "insights": INSIGHTS}
STACK = {"type": "chart", "heading": "Revenue by segment, $m",
         "chart": {"kind": "stacked_column", "categories": ["Q1", "Q2", "Q3"], "unit": "$m",
                   "series": [{"name": "Enterprise", "values": [12, 14, 17.1]},
                              {"name": "Mid-market", "values": [19, 19.5, 21.1]},
                              {"name": "SMB", "values": [10, 9.5, 9.8]}]}}
FOUR = {"archetype": "grid", "layout": "quarters", "source": SRC,
        "title": "All four operating measures moved the right way in Q3, led by a fall in churn",
        "parts": [STACK, _chart("Gross margin, %", [57, 58, 61], "%"), _chart("Monthly churn, %", [3.3, 3.1, 2.4], "%"),
                  _chart("Net revenue retention, %", [104, 106, 109], "%")],
        "takeaway": {"text": "**Enterprise is now the growth engine**: 36% of revenue"},
        "insights": INSIGHTS}
for p_ in FOUR["parts"][1:]:
    p_["chart"]["categories"] = ["Q1", "Q2", "Q3"]
BRIDGE = {"archetype": "waterfall_bridge", "source": SRC,
          "title": "Enterprise added $3.1m of the $5m revenue increase; price added little",
          "chart": {"categories": ["Q2 revenue", "Enterprise", "Mid-market", "Price", "Churn", "Q3 revenue"],
                    "series": [{"name": "Revenue", "values": [43, 3.1, 1.6, 0.4, -0.1, 48]}], "unit": "$m"},
          "takeaway": {"text": "**Growth came from new enterprise logos**, not from price"}}


def _deck(tmp_path, slides, **kw):
    out = tmp_path / "d.pptx"
    r = R.render(json.loads(json.dumps(slides)), str(out), **kw)
    assert not r["errors"], r["errors"]
    return Presentation(str(out))


def _named(sl, part):
    return [sh for sh in sl.shapes if part in (sh.name or "")]


def _charts(sl):
    return [sh for sh in sl.shapes if sh.has_chart]


def test_two_charts_with_insights_stack_left_and_the_panel_explains_them(tmp_path):
    sl = _deck(tmp_path, [COVER, TWO]).slides[1]
    panel = _named(sl, "InsightPanel")
    assert len(panel) == 1
    px = panel[0].left / EMU
    charts = _charts(sl)
    assert len(charts) == 2
    assert all((c.left + c.width) / EMU <= px + 0.001 for c in charts)      # the charts left of the panel
    assert abs(charts[0].left - charts[1].left) < EMU * 0.01                 # stacked, one column
    assert px > R.LEFT + (R.RIGHT - R.LEFT) * 0.35
    text = panel[0].text_frame.text + " ".join(t.text_frame.text for t in _named(sl, "InsightItem"))
    assert "Scale and margin improved together" in text                       # the takeaway is the headline
    assert "Margin came from cost" in text and "fixed to 2028" in text
    figs = sorted(_named(sl, "InsightFigure"), key=lambda s: s.left)
    assert [f.name.startswith("ov_role_numeral_") for f in figs] == [True] * 3    # typescale keeps them big
    assert figs[0].text_frame.paragraphs[0].text == "+12%"
    assert all(f.top / EMU < panel[0].top / EMU + 0.6 for f in figs)          # the figures head the panel


def test_a_figure_never_wraps_in_its_cell(tmp_path):
    s = dict(TWO, metrics=[{"value": "+$5.0m", "label": "Revenue"}, {"value": "62%", "label": "From enterprise"},
                           {"value": "8%", "label": "From price"}])
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    fig = next(f for f in _named(sl, "InsightFigure") if f.text_frame.paragraphs[0].text == "+$5.0m")
    z = fig.text_frame.paragraphs[0].runs[0].font.size.pt
    assert R._need_w("+$5.0m", z, bold=True) <= fig.width / EMU


def test_four_charts_with_insights_are_a_2x2_in_the_left_half(tmp_path):
    sl = _deck(tmp_path, [COVER, FOUR]).slides[1]
    charts = _charts(sl)
    assert len(charts) == 4
    assert max((c.left + c.width) / EMU for c in charts) <= R.colx24(12) + 0.01
    assert len({round(c.left / EMU, 2) for c in charts}) == 2 and len({round(c.top / EMU, 2) for c in charts}) == 2
    assert _named(sl, "InsightPanel")[0].left / EMU >= R.colx24(12) - 0.01


def test_peers_in_a_row_share_a_baseline_when_one_is_stacked(tmp_path):
    """The stacked chart's legend goes on top in a row of peers: under the plot it lifted the axis above theirs."""
    sl = _deck(tmp_path, [COVER, FOUR]).slides[1]
    top_row = sorted([c for c in _charts(sl)], key=lambda c: (c.top, c.left))[:2]
    stacked = top_row[0]
    xml = stacked.chart._chartSpace.xml
    names = [sh for sh in sl.shapes if sh.name.startswith("ov_SeriesName")]      # a low chart: named beside the last stack
    assert not stacked.chart.has_legend and len(names) == len(stacked.chart.plots[0].series)
    assert all(stacked.top <= sh.top and sh.top + sh.height <= stacked.top + stacked.height for sh in names)
    pa = xml.split("<c:plotArea>")[1]
    fy = float(pa.split('<c:y val="')[1].split('"')[0])
    fh = float(pa.split('<c:h val="')[1].split('"')[0])
    assert (1 - fy - fh) * stacked.height / EMU < 0.36                         # under the plot: the names only


def test_a_stacked_series_is_labelled_whole_at_a_smaller_size(tmp_path):
    """Enterprise 12 / 14 / 17.1 in a condensed 2x2: every segment keeps its number (one blank read as missing data)."""
    sl = _deck(tmp_path, [COVER, FOUR]).slides[1]
    st = next(c for c in _charts(sl) if len(c.chart.plots[0].series) == 3)
    xml = st.chart.plots[0].series[0]._element.xml
    assert "<c:delete val=\"1\"/>" not in xml.split("<c:dLbls>")[0] if "<c:dLbls>" in xml else True
    assert xml.count("<c:dLbl>") == 3
    assert "<c:delete val=\"1\"/>" not in "".join(xml.split("<c:dLbl>")[1:4]).split("</c:dLbls>")[0]


def test_one_chart_with_insights_takes_a_little_over_half_the_page(tmp_path):
    s = dict(BRIDGE, insights=INSIGHTS, metrics=METRICS)
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    panel = _named(sl, "InsightPanel")
    assert len(panel) == 1
    c = _charts(sl)[0]
    right = (c.left + c.width) / EMU
    assert R.colx24(12) < right <= panel[0].left / EMU


def test_a_chart_and_stats_column_with_insights_folds_the_stats_into_the_panel(tmp_path):
    s = {"archetype": "grid", "layout": "main_side", "source": SRC,
         "title": "Churn fell to 2.4%, the lowest in six quarters, but the lifetime effect is not yet proven",
         "parts": [_chart("Monthly churn, %", [3.6, 3.4, 3.1, 2.4], "%", "line"),
                   {"type": "stats", "items": [{"value": "2.4%", "label": "Monthly churn in Q3"},
                                               {"value": "23%", "label": "Relative fall from Q2"}]}],
         "takeaway": {"text": "**One change drove the fall**: the new onboarding"}, "insights": INSIGHTS}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    assert len(_named(sl, "InsightPanel")) == 1
    assert [f.text_frame.paragraphs[0].text for f in sorted(_named(sl, "InsightFigure"), key=lambda f: f.left)] == \
        ["2.4%", "23%"]
    assert "One change drove the fall" in _named(sl, "InsightPanel")[0].text_frame.text
    assert not _named(sl, "Callout")


def test_without_insights_the_charts_keep_the_page(tmp_path):
    s = {k: v for k, v in TWO.items() if k != "insights"}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    assert not _named(sl, "InsightPanel")


def test_the_panel_can_be_switched_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_INSIGHT_PANEL", "0")
    sl = _deck(tmp_path, [COVER, TWO]).slides[1]
    assert not _named(sl, "InsightPanel")


def test_insight_items_take_two_to_four():
    assert P.insight_items({"insights": INSIGHTS[:1]}) is None
    assert len(P.insight_items({"insights": INSIGHTS})) == 3
    assert P.insight_items({"insights": ["One", "Two"]})[0] == {"lead": "One", "text": "", "prov": None}
    assert P.insight_items({"insights": INSIGHTS + INSIGHTS}) is None


def _spans(vals):
    tot, _ = R._wf_totals(vals)
    out, run = [], 0.0
    for i, v in enumerate(vals):
        if i in tot:
            out.append((min(0, v), max(0, v)))
            run = v
        else:
            out.append((min(run, run + v), max(run, run + v)))
            run += v
    return out


def test_a_bridge_with_small_steps_starts_its_axis_above_zero():
    vals = [43, 3.1, 1.6, 0.4, -0.1, 48]
    assert R._bridge_floor(vals, _spans(vals)) == 30.0
    big = [10, 6, -3, 13]                                           # steps half the total: zero stays
    assert R._bridge_floor(big, _spans(big)) == 0.0
    neg = [10, -12, -2]
    assert R._bridge_floor(neg, _spans(neg)) == 0.0


def test_a_zoomed_bridge_marks_the_break_on_its_totals(tmp_path, monkeypatch):
    sl = _deck(tmp_path, [COVER, BRIDGE]).slides[1]
    va = _charts(sl)[0].chart.value_axis
    assert va.minimum_scale == 30.0
    assert len(_named(sl, "BridgeBreak")) == 4                       # two strokes on each of the two totals
    monkeypatch.setenv("MH_BRIDGE_ZOOM", "0")
    sl = _deck(tmp_path, [COVER, BRIDGE]).slides[1]
    assert _charts(sl)[0].chart.value_axis.minimum_scale == 0
    assert not _named(sl, "BridgeBreak")


def test_pillar_figures_are_their_own_numeral_boxes(tmp_path):
    s = {"archetype": "grid", "layout": "thirds", "source": SRC,
         "title": "Three moves would lock in the Q3 gains before the 2027 plan is set",
         "parts": [{"type": "text", "heading": h, "icon": "tag", "figure": {"value": v, "label": "a year at list price"},
                    "bullets": ["Set list price 15% above mid-market", "Cap discounts at 15%"]}
                   for h, v in (("Price the enterprise tier", "$1.4m"), ("Prove the churn gain", "$3.2m"),
                                ("Keep hiring at 9%", "14"))]}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    figs = sorted([f for f in _named(sl, "Figure") if f.name.startswith("ov_role_numeral_")], key=lambda f: f.left)
    assert [f.text_frame.paragraphs[0].text for f in figs] == ["$1.4m", "$3.2m", "14"]
    assert len({round(f.top / EMU, 2) for f in figs}) == 1                    # one band across the cards
    assert figs[0].text_frame.paragraphs[0].runs[0].font.size.pt >= 20


def test_step_cards_carry_when_figure_and_bullets(tmp_path):
    steps = [{"title": t, "when": w, "figure": {"value": v, "label": lab}, "bullets": ["First action", "Second"]}
             for t, w, v, lab in (("Qualify", "Q1 2027", "40", "accounts scored"), ("Pilot", "Q2 2027", "6", "pilots"),
                                  ("Convert", "Q3 2027", "4", "signed"), ("Scale", "Q4 2027", "3", "hires"))]
    s = {"archetype": "grid", "layout": "full", "source": SRC,
         "title": "A four-step plan takes the enterprise motion from two signings to a channel by Q4 2027",
         "parts": [{"type": "process", "steps": steps}],
         "takeaway": {"text": "**Gate before scaling**: hire only once four pilots have converted"}}
    sl = _deck(tmp_path, [COVER, s]).slides[1]
    text = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert "01  |  Q1 2027" in text and "accounts scored" in text and "Second" in text
    figs = [f for f in _named(sl, "Figure") if f.name.startswith("ov_role_numeral_")]
    assert len(figs) == 4
    assert "Gate before scaling" in text                                       # the so-what bar under the cards


def test_step_units_read_when_figure_and_bullets():
    u = P.step_units([{"title": "Pilot", "when": "Q2", "figure": "6", "bullets": ["a", "b", "c", "d", "e"]}])[0]
    assert u["when"] == "Q2" and u["figure"]["value"] == "6" and len(u["bullets"]) <= 4


ICONS = [dict(it, icon=ic) for it, ic in zip(INSIGHTS, ("rocket", "scissors", "lock"))]


def test_each_insight_sits_beside_its_own_icon_badge(tmp_path):
    sl = _deck(tmp_path, [COVER, dict(TWO, insights=ICONS)]).slides[1]
    items = sorted(_named(sl, "InsightItem"), key=lambda t: t.top)
    assert [t.text_frame.paragraphs[0].text for t in items] == [it["lead"] for it in INSIGHTS]
    icons = sorted([sh for sh in sl.shapes if "ov_Icon_" in (sh.name or "")
                    and sh.left >= _named(sl, "InsightPanel")[0].left], key=lambda t: t.top)
    assert len(icons) == 3
    assert len({ic.left for ic in icons}) == 1                                  # one column of badges
    assert all(abs(ic.top - t.top) < EMU * 0.05 for ic, t in zip(icons, items))  # each beside its insight
    assert all(t.left > icons[0].left + icons[0].width for t in items)
    panel = _named(sl, "InsightPanel")[0]
    assert (items[-1].top + items[-1].height) <= panel.top + panel.height


def test_insights_are_numbered_when_icons_are_off(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_AUTO_ICONS", "0")
    sl = _deck(tmp_path, [COVER, dict(TWO, insights=ICONS)]).slides[1]
    assert not _named(sl, "InsightItem")
    assert "01" in _named(sl, "InsightPanel")[0].text_frame.text
