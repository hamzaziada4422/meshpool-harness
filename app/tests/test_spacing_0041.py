"""0.0.41 spacing v2 (docs/deck-engine/spacing.md): one title position on every content slide, point cards that hug
their text, one type size for parallel parts, a side callout no larger than the argument sizes, summary chevrons as
tall as their claims, and the audit rules that measure these (S5 type, S6 align, S7 title)."""
import json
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

SRC = {"text": "Q3 results update, company management accounts", "prov": ["F1"]}


def _render(tmp_path, slides, **kw):
    out = tmp_path / "d.pptx"
    r = R.render(slides, str(out), **kw)
    assert not r["errors"], r["errors"]
    return Presentation(str(out)), out


def _shape(sl, prefix):
    return [sh for sh in sl.shapes if (sh.name or "").startswith(prefix)]


def _title(sl):
    return next(sh for sh in sl.shapes if sh.is_placeholder and sh.placeholder_format.type in (1, 3))


def _bars(sid, sub=None):
    s = {"archetype": "bar_takeaway", "id": sid, "node": sid, "title": "North leads every region on margin",
         "title_prov": ["F1"], "source": SRC,
         "chart": {"kind": "bar", "categories": ["North", "South", "East", "West"], "unit": "%", "prov": ["F1"],
                   "series": [{"name": "Margin", "values": [37, 33, 34, 31]}]},
         "takeaway": {"text": "North's margin is four points above the rest", "prov": ["F1"]}}
    if sub:
        s["subtitle"] = sub
    return s


def test_the_title_sits_in_one_box_with_or_without_a_subtitle(tmp_path):
    prs, _ = _render(tmp_path, [_bars("1"), _bars("2", "Gross margin, % of revenue, 2025")])
    a, b = (_title(sl) for sl in prs.slides)
    assert (a.top, a.height) == (b.top, b.height)
    assert abs((a.top + a.height) / 914400 - SP.TITLE_FOOT) < 0.01


def test_a_subtitle_stays_and_the_heading_that_repeats_its_head_goes():
    s = R.normalize({"archetype": "grid", "title": "Churn fell in Q3", "layout": "main_side",
                     "subtitle": "Monthly churn, % of customers, Q2 to Q3 2026",
                     "parts": [{"type": "chart", "heading": "Monthly churn, % of customers"},
                               {"type": "text", "heading": "What it means", "lead": "x"}]})
    assert s["subtitle"].startswith("Monthly churn")
    assert "heading" not in s["parts"][0]
    assert s["parts"][1]["heading"] == "What it means"        # a heading of its own stays


def test_point_cards_hug_their_text_and_keep_one_rhythm(tmp_path):
    s = {"archetype": "waterfall_bridge", "id": "w", "node": "1", "title": "Gross margin rose 3 points to 61%",
         "title_prov": ["F1"], "subtitle": "Gross margin, % of revenue, Q2 to Q3", "source": SRC,
         "chart": {"kind": "waterfall", "categories": ["Q2", "Gain", "Q3"], "unit": "%", "prov": ["F1"],
                   "series": [{"name": "Gross margin", "values": [58, 3, 61]}]},
         "takeaway": {"text": "Gross margin rose 3 points to 61%, but no cost bridge explains it", "prov": ["F1"]},
         "bullets": [{"text": "The reported figures give no mix or cost breakdown behind the gain", "prov": ["F1"]},
                     {"text": "The board should ask for the margin bridge before planning on 61%", "prov": ["F1"]}]}
    prs, _ = _render(tmp_path, [s])
    cards = sorted(_shape(prs.slides[0], "ov_PointCard"), key=lambda c: c.top)
    assert len(cards) == 2
    hs = [c.height / 914400 for c in cards]
    assert max(hs) < 1.5, hs                                   # 1.9in boxes around one line each before
    gap = (cards[1].top - cards[0].top - cards[0].height) / 914400
    assert gap <= SP.GAP_POINTS + 0.01
    sizes = {r.font.size.pt for c in cards for p in c.text_frame.paragraphs for r in p.runs if r.font.size}
    intro = _shape(prs.slides[0], "ov_PointIntro")
    if intro:                                                  # never larger than the line that introduces them
        isz = max(r.font.size.pt for p in intro[0].text_frame.paragraphs for r in p.runs if r.font.size)
        assert max(sizes) <= isz + 2


def _summary_slide():
    pts = [{"lead": "Revenue grew faster than opex", "bullets": [{"text": "Revenue rose 12% to $48m while opex rose "
                                                                  "9%, so the cost base grew more slowly", "prov": ["F1"]}]},
           {"lead": "Margin improved, but the level is untested",
            "bullets": [{"text": "Gross margin rose 3 points to 61% from 58%, but the reported figures give no mix or "
                                 "cost bridge to explain this level", "prov": ["F1"]},
                        {"text": "The board should treat 61% as a result to be tested, not a proven floor, until "
                                 "management shows the mix", "prov": ["F1"]}]},
           {"lead": "Retention improved on the monthly rate",
            "bullets": [{"text": "Monthly churn fell to 2.4% from 3.1%, a 23% relative reduction", "prov": ["F1"]}]},
           {"lead": "Sales hiring is producing enterprise traction",
            "bullets": [{"text": "Two enterprise customers were signed in the quarter", "prov": ["F1"]}]}]
    s = {"archetype": "executive_summary", "id": "e", "node": "1", "title": "Q3 growth came with better margin",
         "title_prov": ["F1"], "source": SRC, "points": pts,
         "metrics": [{"value": "$48m", "label": "Q3 revenue, up 12%", "prov": ["F1"]},
                     {"value": "61%", "label": "Gross margin, up 3 points", "prov": ["F1"]}]}
    return s


def test_summary_chevrons_fit_their_claims_and_the_columns_share_one_size(tmp_path):
    # the chevron flow is the classic look (0.0.41); the consulting style (0.0.42) draws numbered cells instead
    prs, _ = _render(tmp_path, [_summary_slide()], house_style="classic")
    sl = prs.slides[0]
    chev = _shape(sl, "ov_Flow_Chevron")
    assert len(chev) == 4
    assert max(c.height for c in chev) / 914400 < 1.6          # 2in arrows around two-line claims before
    sup = _shape(sl, "ov_Flow_Support")
    sizes = {tuple(sorted({r.font.size.pt for p in c.text_frame.paragraphs for r in p.runs if r.font.size}))
             for c in sup}
    assert len(sizes) == 1, sizes                              # one column shrunk alone set 13 pt beside 15
    assert not [f for f in SP.audit_slide(sl, "executive_summary") if f["code"] == "S5_type"]


def test_consulting_summary_is_numbered_cells_with_one_evidence_size(tmp_path):
    prs, _ = _render(tmp_path, [_summary_slide()], house_style="consulting")
    sl = prs.slides[0]
    assert not _shape(sl, "ov_Flow_Chevron")
    assert len(_shape(sl, "ov_ClaimCell")) == 4
    ev = _shape(sl, "Evidence")
    assert len(ev) == 4
    sizes = {tuple(sorted({r.font.size.pt for p in c.text_frame.paragraphs for r in p.runs if r.font.size}))
             for c in ev}
    assert len(sizes) == 1, sizes
    assert not [f for f in SP.audit_slide(sl, "executive_summary") if f["code"] == "S5_type"]


def _metrics_page(rows, bullets):
    return {"archetype": "grid", "id": "g", "node": "1", "layout": "main_side", "title": "Two signings are unquantified",
            "title_prov": ["F1"], "subtitle": "Q3 signings and the metrics behind them", "source": SRC,
            "parts": [{"type": "table", "heading": "What the quarter shows",
                       "table": {"columns": ["Metric", "Q3"], "rows": rows, "prov": ["F1"]}},
                      {"type": "callout", "lead": "Traction is real but unquantified",
                       "bullets": [{"text": b, "prov": ["F1"]} for b in bullets]}]}


METRICS = [["Revenue", "$48m"], ["Gross margin", "61%"], ["Monthly churn", "2.4%"]]


def test_a_callout_beside_an_exhibit_keeps_to_the_argument_sizes(tmp_path):
    """Truly beside it: a table of ten rows. Under a short table the takeaway runs across the page (the next test)."""
    more = [["Customers", "212"], ["New customers", "18"], ["Net retention", "109%"], ["Staff", "140"], ["Cash", "$31m"],
            ["Burn a month", "$1.2m"], ["Runway", "26 months"]]
    prs, _ = _render(tmp_path, [_metrics_page(METRICS + more, ["No contract value, ARR or TCV is given", "Neither signing has a start date"])])
    sl = prs.slides[0]
    co = _shape(sl, "Callout") + _shape(sl, "ov_Tint")
    table = next(sh for sh in sl.shapes if sh.has_table)
    assert co and co[0].left >= table.left + table.width - 1
    top = max(r.font.size.pt for c in co for p in c.text_frame.paragraphs for r in p.runs if r.font.size)
    assert top <= R.bump(13) + 1                               # 16-17 pt beside a 12 pt table before


def test_a_takeaway_of_one_point_under_a_short_table_keeps_its_first_line(tmp_path):
    """The bar across the page took the point alone: "Traction is real but unquantified" was gone from the slide."""
    prs, _ = _render(tmp_path, [_metrics_page(METRICS, ["No contract value, ARR or TCV is given"])])
    sl = prs.slides[0]
    (co,), table = _shape(sl, "Callout"), next(sh for sh in sl.shapes if sh.has_table)
    assert co.text_frame.text.split("\n") == ["Traction is real but unquantified", "No contract value, ARR or TCV is given"]
    assert co.top > table.top + sum(r.height for r in table.table.rows)
    assert max(r.font.size.pt for p in co.text_frame.paragraphs for r in p.runs) <= 16


def _deck(boxes_per_slide, title_tops):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    for boxes, tt in zip(boxes_per_slide, title_tops):
        sl = prs.slides.add_slide(prs.slide_layouts[5])          # title only
        t = sl.shapes.title
        t.top, t.height, t.left, t.width = Inches(tt), Inches(SP.TITLE_FOOT - tt), Inches(0.6), Inches(12)
        t.text = "A title"
        for i, (x, y, w, h, text, pt) in enumerate(boxes):
            tb = sl.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
            tb.name = f"Body{i + 1}"
            tb.text_frame.word_wrap = True
            tb.text_frame.text = text
            for p in tb.text_frame.paragraphs:
                for r in p.runs:
                    r.font.size = Pt(pt)
    return prs


LINE = "Volume held in every region while price rose three points across the year"


def test_audit_finds_mixed_peer_sizes_and_a_title_that_moves(tmp_path):
    prs = _deck([[(0.6, 1.6, 3.8, 2, LINE, 14), (4.6, 1.6, 3.8, 2, LINE, 14), (8.6, 1.6, 3.8, 2, LINE, 12)],
                 [(0.6, 1.6, 6, 2, LINE, 14)], [(0.6, 1.6, 6, 2, LINE, 14)]], [0.2, 0.2, 0.42])
    p = tmp_path / "a.pptx"
    prs.save(str(p))
    res = SP.audit(str(p), ["grid", "grid", "grid"])
    codes = {r["n"]: {f["code"] for f in r["findings"]} for r in res}
    assert "S5_type" in codes[1]
    assert "S7_title" in codes[3] and "S7_title" not in codes[1]
    json.dumps(res)                                             # findings are plain data (QA output)


def test_ragged_text_columns_are_not_a_balance_failure():
    prs = _deck([[(0.6, 1.6, 5.8, 4.8, LINE * 6, 14), (6.7, 1.6, 5.8, 1.0, LINE, 14)]], [0.2])
    assert "S4_balance" not in {f["code"] for f in SP.audit_slide(prs.slides[0], "grid")}
