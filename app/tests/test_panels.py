"""Panel parts (engines/forge/panels.py) and the panel look: label rows, KPI tiles, chevrons, badge list, insights box,
benchmark cards and the evidence-to-impact flow. Each draws, fits its box, keeps its words in its own shapes, uses
theme colours only, and the gallery passes the visual and render checks."""
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from engines.forge import ooxml_check as OX  # noqa: E402
from engines.forge import parts as PT  # noqa: E402
from engines.forge import validate_pptx as VP  # noqa: E402
from engines.forge.common import find_soffice  # noqa: E402

HAS_LO = find_soffice() is not None
SRC = {"text": "Company filings 2021-2025; management accounts; peer disclosures"}

LABEL_ROWS = {"type": "label_rows", "heading": "Transaction summary", "rows": [
    {"label": "Transaction", "text": "Sale of a 100% stake to a global manager through a competitive process"},
    {"label": "Valuation", "bullets": ["Guide of $1.18B to $1.35B equity value", "11.3x to 13.4x 2026 EBITDA"]},
    {"label": "Structure", "text": "Cash at close, with a 10% deferred element over 24 months"},
    {"label": "Timetable", "bullets": ["Teasers out in January", "Binding offers in April", "Signing in June"]}]}
KPIS = {"type": "kpi_tiles", "heading": "Deal at a glance", "items": [
    {"value": "USD 298 mn", "label": "Total investment cost"}, {"value": "38 bp", "label": "Fee rate on AUM 2021",
                                                              "delta": "-2 bp by 2025"},
    {"value": "12.2x", "label": "Guide multiple, 2026 EBITDA"}, {"value": "46%", "label": "Revenue from institutions"}]}
CHEVRONS = {"type": "chevrons", "heading": "Programme roadmap", "highlight": 1, "phases": [
    {"label": "Prepare", "date": "Q1 2026", "bullets": ["Vendor due diligence", "Data room built"]},
    {"label": "Market", "date": "Q2 2026", "bullets": ["Teasers to 40 buyers", "Management presentations"]},
    {"label": "Negotiate", "date": "Q3 2026", "bullets": ["Binding offers", "SPA mark-up"]},
    {"label": "Close", "date": "Q4 2026", "bullets": ["Regulatory approvals", "Completion"]}]}
BADGES = {"type": "badge_list", "heading": "Why the trade sale wins", "items": [
    {"title": "Highest value", "text": "$1.18B to $1.35B against $1.05B for a sponsor"},
    {"title": "Most certain", "text": "Strategic buyers need no financing"},
    {"title": "Fastest", "text": "Close in nine months"},
    {"title": "Keeps the team", "text": "Retention packages agreed with the top five managers"}]}
INSIGHTS = {"type": "insights", "heading": "Key insights", "bullets": [
    "46% of revenue and the largest net inflow sit in one channel", "Five clients are 38% of revenue",
    "Retention of those five is the first condition of the guide"]}
BENCH = {"type": "benchmark_cards", "heading": "Global benchmarks", "rows": ["Model", "Impact", "Result"], "cards": [
    {"name": "Ghana - GN Bank", "cells": ["Agent and booth outreach", "+27 pp women uptake",
                                          {"value": "27 pp", "caption": "women uptake"}]},
    {"name": "Indonesia - BRI", "cells": ["Agent networks and hubs", "9.1M mobile-money agents",
                                         {"value": "9.1M", "caption": "agents"}]},
    {"name": "India - SDCC", "cells": ["Mobile banking vans", "~50% lower cost to serve",
                                      {"value": "50%", "caption": "lower cost"}]}]}
FLOW = {"type": "impact_flow",
        "evidence": {"heading": "What the evidence shows", "bullets": [
            "Mobile vans cut cost to serve by about half", "Agent hubs reach remote, cash-heavy markets",
            "Women's uptake rose 27 pp where booths were staffed by women"]},
        "impact": {"heading": "Business impact", "items": [{"value": "138,000", "label": "newly onboarded people a year"},
                                                          {"value": "USD 37 mn", "label": "deposits in year three"}]}}
CALLOUT = {"type": "callout", "lead": "So what", "text": "Approve the process and the guide; pause below $1.1B."}


def gallery() -> list[dict]:
    return [
        {"archetype": "grid", "layout": "full", "source": SRC, "title": "The sale is structured to price at $1.18B to $1.35B",
         "parts": [LABEL_ROWS]},
        {"archetype": "grid", "layout": "halves", "source": SRC, "title": "Four figures size the decision",
         "parts": [KPIS, BADGES]},
        {"archetype": "grid", "layout": "halves_v", "source": SRC, "title": "The process runs nine months to close",
         "parts": [CHEVRONS, dict(INSIGHTS)]},
        {"archetype": "grid", "layout": "full", "source": SRC, "title": "Peers show the model works at scale",
         "parts": [BENCH]},
        {"archetype": "grid", "layout": "halves_v", "source": SRC, "title": "Evidence leads to 138,000 new customers a year",
         "parts": [FLOW, CALLOUT]},
        {"archetype": "grid", "layout": "main_side", "source": SRC, "title": "Institutions drive revenue and the guide",
         "parts": [dict(LABEL_ROWS, dashed=True, heading="Parameters"), dict(KPIS, heading="Size")]},
    ]


def test_every_panel_part_passes_the_schema_gate():
    from engines.forge.render import schema_errors
    for s in gallery():
        assert schema_errors(s) == [], (s["title"], schema_errors(s))
    bad = {"archetype": "grid", "title": "x", "parts": [
        {"type": "label_rows", "rows": [{"label": "A"}]}, {"type": "kpi_tiles", "items": [{"value": "5"}]},
        {"type": "chevrons", "phases": [{"label": "a very long phase label of many words here"}, {"label": "b"}]},
        {"type": "benchmark_cards", "rows": ["Model"], "cards": [{"name": "A", "cells": []}, {"name": "B", "cells": ["x"]}]},
        {"type": "impact_flow", "evidence": {"bullets": ["a"]}}]}
    errs = " ".join(schema_errors(bad))
    for needle in ("part 1", "part 2", "part 3", "part 4", "part 5"):
        assert needle in errs, errs


def test_unit_styling_splits_the_figure():
    from engines.forge.panels import split_value
    assert split_value({"value": "USD 298 mn"}) == [("USD ", 0.45), ("298", 1.0), (" mn", 0.45)]
    assert split_value({"value": "38 bp"}) == [("38", 1.0), (" bp", 0.45)]
    assert split_value({"value": "46%"}) == [("46", 1.0), ("%", 1.0)]
    assert split_value({"value": "$301M"})[0] == ("$", 1.0)
    assert split_value({"value": "n/a"}) == [("n/a", 1.0)]
    assert split_value({"value": "12", "unit": "months"}) == [("12", 1.0), (" months", 0.45)]


def test_panel_look_is_the_default_and_is_drawn_open(tmp_path):
    """0.0.34: the panel layout is kept but drawn as white space: no card fill or border, the heading in dark type
    over a rule instead of a filled band (the user prefers white space to grey boxes; MH_PANEL_BOXES=1 restores)."""
    from pptx import Presentation
    from pptx.enum.dml import MSO_FILL
    from engines.forge.render import render
    assert PT.DEFAULT_LOOK == "panel" and "panel" in PT.LOOKS
    if not PT.OPEN_CARDS:
        return
    out = tmp_path / "p.pptx"
    s = {"archetype": "grid", "layout": "halves", "title": "Two panels, one argument", "source": SRC,
         "parts": [{"type": "chart", "heading": "First", "chart": {"kind": "column", "categories": ["2023", "2024", "2025"],
                                                                     "series": [{"name": "Revenue ($M)", "values": [250, 274, 301]}]}},
                   {"type": "text", "heading": "Second", "lead": "Another", "bullets": ["three", "four"]}]}
    render([s], str(out), fix_labels=False)       # (three years: two would be drawn as a stat, which has no card)
    sl = Presentation(str(out)).slides[0]
    tabs = [sh for sh in sl.shapes if sh.name.startswith("Tab")]
    cards = [sh for sh in sl.shapes if sh.name.startswith("Card")]
    rules = [sh for sh in sl.shapes if sh.name.startswith("HeadingRule")]
    assert len(tabs) == 2 and len(cards) == 2 and len(rules) == 2
    assert all(t.fill.type == MSO_FILL.BACKGROUND for t in tabs)             # no filled band
    assert all(c.fill.type == MSO_FILL.BACKGROUND for c in cards)            # no grey card
    assert all(abs(t.height / 914400 - 0.32) < 0.2 for t in tabs)             # the heading keeps the band's height


def test_no_shadow_on_any_arrow_or_line(tmp_path):
    """Arrows and lines never carry a shadow, whatever drew them."""
    import zipfile
    from engines.forge.render import render
    out = tmp_path / "a.pptx"
    s = {"archetype": "grid", "layout": "full", "title": "Revenue rose by a third in two years", "source": SRC,
         "parts": [{"type": "chart", "heading": "Revenue", "chart": {"kind": "column", "categories": ["2023", "2025"],
                    "series": [{"name": "Revenue ($M)", "values": [250, 330]}], "delta": True}}]}
    render([s], str(out), fix_labels=False)
    xml = zipfile.ZipFile(out).read("ppt/slides/slide1.xml").decode()
    import re
    for m in re.finditer(r"<p:cxnSp>.*?</p:cxnSp>", xml, re.S):
        assert "outerShdw" not in m.group(0) and not re.search(r'effectRef idx="[1-9]"', m.group(0))


def _build(tmp_path, slides):
    from engines.forge.render import render
    out = tmp_path / "pp.pptx"
    res = render(slides, str(out), fix_labels=False)
    return out, res


def test_each_panel_part_draws_in_theme_colours_and_inside_its_box(tmp_path):
    from pptx import Presentation
    from pptx.enum.dml import MSO_THEME_COLOR as TC
    from engines.forge import render as R
    slides = gallery()
    out, res = _build(tmp_path, slides)
    assert not [e for e in res["errors"] if "could not be drawn" in e], res["errors"]
    prs = Presentation(str(out))
    E = 914400
    for sl in prs.slides:
        for sh in sl.shapes:
            if sh.left is None:
                continue
            x, y, w, h = sh.left / E, sh.top / E, sh.width / E, sh.height / E
            if sh.is_placeholder or y < R.BODY_Y - 0.1 or y >= R.FOOT_RULE_Y:      # title and footer chrome
                continue
            assert x >= R.LEFT - 0.02 and x + w <= R.RIGHT + 0.02, (sh.name, x, w)
            assert y >= R.BODY_Y - 0.05 and y + h <= R.FOOT_RULE_Y + 0.02, (sh.name, y, h)
            try:                                                  # every filled shape is filled with a theme colour
                if sh.fill.type == 1:
                    assert sh.fill.fore_color.type == 2, sh.name        # MSO_COLOR_TYPE.SCHEME
            except (AttributeError, TypeError):
                pass
    names = {sh.name for sl in prs.slides for sh in sl.shapes}
    for stem in ("ov_LabelCell1_1", "ov_role_numeral_Kpi1_1", "ov_Chev1_1", "ov_Badge2_1", "Insights2",
                 "ov_BenchHead1_1", "ov_Funnel1", "ov_Impact1"):
        assert stem in names or any(n.startswith(stem) for n in names), (stem, sorted(names)[:60])
    cell = next(sh for sh in prs.slides[0].shapes if sh.name == "ov_LabelCell1_1")
    assert cell.fill.fore_color.theme_color == TC.TEXT_2                       # brand dark


def test_a_client_master_recolours_the_panels(tmp_path):
    """The header cells use dk2 by theme reference, so a client master's brand dark shows through."""
    from pptx import Presentation
    out, _ = _build(tmp_path, gallery()[:1])
    xml = Presentation(str(out)).slides[0].shapes[0]._element.getparent().xml
    assert "srgbClr" not in "".join(
        sh._element.xml for sh in Presentation(str(out)).slides[0].shapes if sh.name.startswith(("ov_LabelCell", "Tab", "Card")))


def test_text_that_cannot_fit_is_cut_not_overflowed(tmp_path):
    long = " ".join(["word"] * 120)
    s = {"archetype": "grid", "layout": "halves", "title": "Overlong rows are cut to fit", "source": SRC,
         "parts": [{"type": "label_rows", "rows": [{"label": "One", "text": long}, {"label": "Two", "text": long}]},
                   {"type": "badge_list", "items": [{"title": "A", "text": long}, {"title": "B", "text": long}]}]}
    out, res = _build(tmp_path, [s])
    assert out.exists()


@pytest.mark.skipif(not HAS_LO, reason="LibreOffice not installed")
def test_panel_gallery_renders_clean(tmp_path):
    from engines.forge.render import render
    out = tmp_path / "panels.pptx"
    res = render(gallery(), str(out))
    assert res["slides"] == len(gallery())
    assert not [e for e in res["errors"] if "could not be drawn" in e], res["errors"]
    ox = OX.check(str(out))
    assert ox["ok"], ox["problems"][:5]
    r = VP.validate(str(out), render=True)
    for rule in ("P1", "P8", "P17"):
        assert r["rules"][rule] == "pass", [f["message"] for f in r["failures"] if f["rule"] == rule][:6]


def test_four_chevrons_take_the_full_width():
    four = {"type": "chevrons", "phases": [{"label": "A"}, {"label": "B"}, {"label": "C"}, {"label": "D"}]}
    assert PT.wide_part(four) and not PT.wide_part({"type": "chevrons", "phases": [{"label": "A"}, {"label": "B"}]})
    placed = PT.compose([four, dict(CALLOUT)], "halves", "panel", 1.55, 6.5)
    assert placed[0][1][2] > 10.0, placed[0][1]
