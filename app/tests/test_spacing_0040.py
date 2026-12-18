"""0.0.40 spacing system: the rules in spacing.py, the audit that measures a drawn page against them, and the renderer
habits they drove (a callout stays near what it closes, a closing never ends halfway down, no one-series tornado, no
box inset left on an unboxed panel, no repeated footnote or subtitle)."""
import sys
import warnings
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import render as R  # noqa: E402
from engines.forge import spacing as SP  # noqa: E402
from engines.forge import whitespace as WS  # noqa: E402

LONG = ("Volume held in every region while price rose three points, so the margin gain came from mix and price "
        "discipline rather than from the cost programme the board approved last year.")


def _slide_with(boxes):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    for i, (x, y, w, h, text) in enumerate(boxes):
        tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tb.name = f"Body{i + 1}"
        tb.text_frame.word_wrap = True
        tb.text_frame.text = text
        for p in tb.text_frame.paragraphs:
            for r in p.runs:
                r.font.size = Pt(14)
    return sl


def _codes(sl):
    return {f["code"] for f in SP.audit_slide(sl, "grid")}


def test_the_rules_are_numbers_the_renderer_can_use():
    assert SP.GAP_TIGHT < SP.GAP_BLOCK < SP.GAP_MAX
    assert 0 < SP.FILL_GAP < 0.25 and 0 < SP.BALANCE_GAP < 0.5
    # 26 characters of 14pt body text need about 2.9 in (0.0.41: measured on the drawn page, not 2.6): a side
    # column narrower than that is a list of fragments
    assert 2.6 < SP.text_w(14) < 3.1
    assert SP.audit_slide(_slide_with([(1, 3, 2, 1, "x")]), "cover") == []


def test_the_audit_flags_a_page_that_ends_high():
    cfg = WS.gate_settings()
    top = cfg["body_top_in"]
    sl = _slide_with([(0.6, top + 0.1, 12, 0.6, LONG)])
    assert "S1_fill" in _codes(sl)


def test_the_audit_flags_a_loose_block_and_a_narrow_measure():
    cfg = WS.gate_settings()
    top, foot = cfg["body_top_in"], cfg["foot_in"]
    loose = _slide_with([(0.6, top + 0.1, 12, 0.8, LONG), (0.6, foot - 0.9, 12, 0.8, LONG)])
    assert "S2_rhythm" in _codes(loose)
    narrow = _slide_with([(0.6, top + 0.1, 1.3, foot - top - 0.3, LONG)])
    assert "S3_measure" in _codes(narrow)


def test_a_full_evenly_spaced_page_passes():
    cfg = WS.gate_settings()
    top, foot = cfg["body_top_in"], cfg["foot_in"]
    step = (foot - top - 0.2) / 5                         # five blocks of four lines each, run to the foot
    sl = _slide_with([(0.6, top + 0.1 + i * step, 6, step - 0.1, LONG) for i in range(5)])
    assert not _codes(sl) & {"S1_fill", "S2_rhythm", "S3_measure"}


def test_a_one_series_tornado_is_drawn_as_bars():
    s = R.normalize({"archetype": "bar_takeaway", "title": "Revenue grew faster than cost",
                     "chart": {"kind": "tornado", "categories": ["Revenue", "Opex"],
                               "series": [{"name": "Growth", "values": [12, 9]}]}})
    assert s["chart"]["kind"] == "column"
    two = {"kind": "tornado", "categories": ["WACC"], "series": [{"name": "Low", "values": [-3]},
                                                                  {"name": "High", "values": [4]}]}
    assert R.normalize({"archetype": "bar_takeaway", "title": "t", "chart": dict(two)})["chart"]["kind"] == "tornado"


def test_repeated_footnotes_and_a_subtitle_that_repeats_a_heading_go():
    s = R.normalize({"archetype": "grid", "title": "Churn fell in Q3",
                     "subtitle": "Monthly churn, % of installed base, Q2 to Q3",
                     "parts": [{"type": "chart", "heading": "Monthly churn: % of installed base, Q2 to Q3"}],
                     "footnotes": ["Each dollar of revenue costs less to deliver",
                                   "Each dollar of revenue costs the company less to deliver",
                                   "Q3 excludes the Nordic acquisition"]})
    assert s["subtitle"] == "Monthly churn, % of installed base, Q2 to Q3"     # 0.0.41: the title zone keeps it
    assert "heading" not in s["parts"][0]                                     # and the repeat under the rule goes
    assert s["footnotes"] == ["Each dollar of revenue costs less to deliver", "Q3 excludes the Nordic acquisition"]


def test_rendered_pages_keep_text_on_the_column_edge(tmp_path):
    """An unboxed panel keeps no box inset: its text starts on the same edge as the chart or table beside it."""
    s = {"archetype": "bar_takeaway", "id": "s", "node": "1", "title": "North leads every region on margin",
         "title_prov": ["F1"], "source": "Source: company accounts",
         "chart": {"kind": "bar", "categories": ["North", "South", "East", "West"], "unit": "%", "prov": ["F1"],
                   "series": [{"name": "Margin", "values": [37, 33, 34, 31]}]},
         "takeaway": {"text": "North's margin is four points above the rest", "prov": ["F1"]},
         "bullets": [{"text": LONG, "prov": ["F1"]}]}
    out = tmp_path / "d.pptx"
    r = R.render([s], str(out))
    assert not r["errors"], r["errors"]
    from pptx.oxml.ns import qn
    sl = Presentation(str(out)).slides[0]
    for sh in sl.shapes:
        if not sh.has_text_frame or sh.name.startswith("ov_PointCard") or sh.is_placeholder:
            continue
        el = sh._element
        nofill = el.find(".//" + qn("p:spPr") + "/" + qn("a:noFill"))
        bp = el.find(".//" + qn("a:bodyPr"))
        if nofill is not None and bp is not None and bp.get("lIns") is not None:
            assert int(bp.get("lIns")) == 0 or int(bp.get("lIns")) > int(0.3 * 914400), sh.name


def test_numbering_marks_and_point_gaps_are_not_unsourced_figures(tmp_path):
    """0.0.40: "01" section marks and "0.7 percentage points" between 3.1% and 2.4% were reported as figures in no
    fact, and a clean results deck was called not ready. An invented figure is still caught."""
    from engines.forge import codedeck as C
    from engines.forge import deck_gates as G
    facts = [{"text": "Monthly churn fell to 2.4% in Q3 from 3.1% in Q2; revenue $48m"}]

    def deck(body, name):
        prs = Presentation()
        prs.slides.add_slide(prs.slide_layouts[6])
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        for i, (nm, txt) in enumerate([("ov_SectionNo", "01"), ("Body", body), ("Firm", "2")]):
            tb = sl.shapes.add_textbox(Inches(1), Inches(1 + i), Inches(8), Inches(0.6))
            tb.name, tb.text_frame.text = nm, txt
        p = tmp_path / name
        prs.save(str(p))
        return p
    ok = deck("Churn fell 0.7 percentage points to 2.4%, the 0.7-point drop on $48m of revenue " + "word " * 40, "ok.pptx")
    assert G.numbers_unsupported(ok, facts) == [] and C.numbers_unsupported(ok, facts) == []
    bad = deck("Churn fell 0.9 percentage points and 17 customers left " + "word " * 40, "bad.pptx")
    found = G.numbers_unsupported(bad, facts)
    assert found and "0.9" in found[0][1] and "17" in found[0][1]


def test_working_words_never_reach_the_page():
    s = R.normalize({"archetype": "bar_takeaway", "title": "Margin rose, but the facts give no mix",
                     "takeaway": {"text": "The facts do not break out cost", "prov": ["F1"]},
                     "footnotes": ["The fact that churn fell matters; the fact base has no cohorts"],
                     "notes": "the facts say", "bullets": [{"text": "the facts given are thin"}]})
    assert s["title"] == "Margin rose, but the reported figures give no mix"
    assert s["takeaway"]["text"] == "The reported figures do not break out cost"
    assert s["footnotes"] == ["The fact that churn fell matters; the source material has no cohorts"]
    assert s["bullets"][0]["text"] == "the reported figures are thin" and s["notes"] == "the facts say"


def test_a_bridge_of_a_rate_steps_in_points(tmp_path):
    s = {"archetype": "waterfall_bridge", "id": "s", "node": "1", "title": "Gross margin rose 3 points to 61%",
         "title_prov": ["F1"], "source": "Source: company accounts",
         "chart": {"kind": "waterfall", "categories": ["Q2", "Gross margin gain", "Q3"], "unit": "%", "prov": ["F1"],
                   "series": [{"name": "Gross margin", "values": [58, 3, 61]}]},
         "takeaway": {"text": "Margin rose while revenue grew", "prov": ["F1"]}}
    out = tmp_path / "w.pptx"
    r = R.render([s], str(out))
    assert not r["errors"], r["errors"]
    texts = []
    for sh in Presentation(str(out)).slides[0].shapes:
        if sh.has_text_frame:
            texts.append(sh.text_frame.text)
        if sh.has_chart:
            for se in sh.chart.plots[0].series:
                for j in range(3):
                    dl = se.points[j].data_label
                    if dl.has_text_frame:
                        texts.append(dl.text_frame.text)
    assert "+3 pp" in texts and "+3%" not in texts
    assert "58%" in texts and "61%" in texts


def test_a_bare_quarter_in_the_request_is_this_years_quarter():
    import datetime
    from engines.forge import grounded as G
    k = G.Known("revenue grew 12% in Q3", "Make a Q3 results update", datetime.date(2026, 12, 17))
    assert k.date_ok((2026, "q3")) and not k.date_ok((2023, "q3"))
    assert not G.Known("Q3 2024 revenue", "", datetime.date(2026, 12, 17)).date_ok((2026, "q2"))
