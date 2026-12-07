"""Follow-my-template: a deck built on the Harbor Ridge Capital test master (testkit/masters) obeys it exactly.

No model is called: a fixed plan goes straight into the strict builder (engines/forge/strict.py), and the checker
(engines/forge/master_check.py) must pass every check. A deck made the naive way must fail it, with the right findings.
"""
from __future__ import annotations

import re
import sys
import zipfile
from pathlib import Path

import pytest
from lxml import etree
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
sys.path.insert(0, str(APP.parent / "testkit" / "masters"))

from engines.forge import brand as B  # noqa: E402
from engines.forge import master_catalog as MC  # noqa: E402
from engines.forge import master_check as MK  # noqa: E402
from engines.forge.render import render  # noqa: E402
from engines.forge.strict import render_strict  # noqa: E402

MASTERS = APP.parent / "testkit" / "masters"
TEMPLATE = MASTERS / "hrc_master.pptx"
RULES = (MASTERS / "HRC_rules.md").read_text(encoding="utf-8")
A = "http://schemas.openxmlformats.org/drawingml/2006/main"
P = "http://schemas.openxmlformats.org/presentationml/2006/main"
EMU = 914400.0


def plan(photo: str) -> list[dict]:
    return [
        {"archetype": "cover", "title": "Harbor Ridge Capital: 2026 credit committee review", "subtitle": "Portfolio performance and outlook", "date": "4 December 2026"},
        {"archetype": "agenda", "title": "What we will cover", "items": ["Portfolio performance", "Credit quality", "Outlook and risks"]},
        {"archetype": "section_divider", "title": "Portfolio performance"},
        {"archetype": "argument_only", "title": "Net interest income rose 12% as loan growth outpaced funding costs",
         "blocks": [{"text": "**Loan growth** drove the gain", "bullets": ["Loans up 9% to $48bn", "Deposit costs flat at 2.1%"]}],
         "source": {"text": "Harbor Ridge Capital finance, Q3 2026"}},
        {"archetype": "two_column", "title": "Retail and corporate lending grew at different speeds",
         "columns": [{"blocks": [{"text": "Retail", "bullets": ["Mortgages up 6%", "Cards up 11%"]}]},
                     {"blocks": [{"text": "Corporate", "bullets": ["Term loans up 14%", "Revolvers flat"]}]}]},
        {"archetype": "column_trend", "title": "Segment profit turned negative in the legacy book while core grew",
         "chart": {"kind": "column", "unit": "$m", "categories": ["Retail", "Corporate", "Markets", "Legacy"],
                   "series": [{"name": "2026", "values": [120.5, 85.2, 40.1, -22.4]}]},
         "takeaway": {"text": "Legacy lost $22.4m while the three core units earned $245.8m"}, "source": {"text": "Harbor Ridge Capital finance"}},
        {"archetype": "stacked_composition", "title": "Funding shifted from wholesale to deposits over three years",
         "chart": {"kind": "stacked_column", "unit": "$bn", "categories": ["2024", "2025", "2026"],
                   "series": [{"name": "Deposits", "values": [30, 34, 39]}, {"name": "Wholesale", "values": [14, 12, 9]},
                              {"name": "Equity", "values": [5, 5, 6]}]},
         "takeaway": {"text": "Deposits are 72% of funding"}, "source": {"text": "Harbor Ridge Capital treasury"}},
        {"archetype": "table_focus", "title": "Credit quality improved in every region except the Gulf",
         "table": {"columns": ["Region", "NPL ratio (%)", "Coverage (%)", "Loans ($bn)"],
                   "rows": [["Europe", "1.8", "95", "20"], ["Gulf", "3.2", "80", "9.5"], ["Asia", "2.1", "110", "12"], ["Americas", "1.2", "130", "6.5"]]},
         "footnotes": ["NPL: non-performing loans"], "source": {"text": "Harbor Ridge Capital risk"}},
        {"archetype": "kpi_strip", "title": "Capital and margin held up through the year",
         "metrics": [{"value": "12%", "label": "Net interest income growth"}, {"value": "3.4%", "label": "Net interest margin"},
                     {"value": "$48bn", "label": "Loans"}, {"value": "14.2%", "label": "CET1 ratio"}],
         "bullets": [{"text": "Capital is above the 13% target"}], "source": {"text": "Harbor Ridge Capital finance"}},
        {"archetype": "picture", "title": "The new Gulf hub opened in October", "picture": photo,
         "bullets": [{"text": "120 staff, two floors"}], "source": {"text": "Harbor Ridge Capital press office"}},
        {"archetype": "quote", "title": "Quote", "quote": {"text": "Credit discipline is what lets us grow in any cycle.", "by": "Chief Risk Officer"}},
        {"archetype": "argument_only", "title": "صافي دخل الفوائد ارتفع بنسبة 12% مع نمو القروض",
         "blocks": [{"text": "نمو القروض", "bullets": ["القروض ارتفعت 9%", "تكلفة الودائع ثابتة"]}], "source": {"text": "هاربر ريدج كابيتال"}},
        {"archetype": "disclaimer", "title": "Important information",
         "legal": ["This document is for discussion only and is not an offer.", "Past performance is not a guide to future performance."]},
    ]


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    from PIL import Image
    d = tmp_path_factory.mktemp("strict")
    photo = d / "photo.png"
    Image.new("RGB", (800, 1000), (14, 124, 134)).save(photo)
    out = d / "hrc.pptx"
    res = render_strict(plan(str(photo)), str(out), str(TEMPLATE), RULES, date="4 December 2026")
    return out, res


def test_fixture_is_the_hard_master():
    prs = Presentation(str(TEMPLATE))
    assert len(prs.slide_masters) == 2
    names = [[lay.name for lay in m.slide_layouts] for m in prs.slide_masters]
    assert len(names[0]) == 12 and len(names[1]) == 11
    assert "HRC_Hidden_Draft" in names[0] and all(n.startswith("HRC_AR_") for n in names[1])
    assert abs(prs.slide_width / EMU - 13.333) < 0.01
    with zipfile.ZipFile(TEMPLATE) as z:
        assert b'rtl="1"' in z.read("ppt/slideMasters/slideMaster2.xml")
        assert b"sldGuideLst" in z.read("ppt/slideMasters/slideMaster1.xml")
        assert b'noSelect="1"' in z.read("ppt/slideMasters/slideMaster1.xml")
    assert TEMPLATE.with_suffix(".potx").exists() and (MASTERS / "HRC_rules.md").exists()


def test_catalogue_reads_every_master():
    cat = MC.catalogue(Presentation(str(TEMPLATE)))
    roles = {(lay.role, lay.rtl) for lay in cat.layouts if not lay.hidden}
    for role in MC.ROLES:
        assert (role, False) in roles and (role, True) in roles, role
    hidden = [lay for lay in cat.layouts if lay.hidden]
    assert [h.name for h in hidden] == ["HRC_Hidden_Draft"]
    assert cat.guides_x == [0.5, 12.833] and abs(cat.guides_y[1] - 6.6) < 0.01
    assert cat.fonts == {"major": "Georgia", "minor": "Calibri"}
    quote = next(lay for lay in cat.layouts if lay.role == "quote" and not lay.rtl)
    assert quote.one("title") is None and quote.one("quote") and quote.one("attrib")
    chart = next(lay for lay in cat.layouts if lay.role == "chart" and not lay.rtl)
    assert chart.one("chart").idx == 18 and chart.one("takeaway").idx == 19 and chart.one("source").idx == 17
    kpi = next(lay for lay in cat.layouts if lay.role == "kpi" and not lay.rtl)
    assert [s.idx for s in kpi.get("kpi")] == [22, 23, 24, 25]


def test_strict_is_chosen_for_designed_masters_only():
    assert MC.wants_strict(Presentation(str(TEMPLATE)))
    assert not MC.wants_strict(Presentation())                       # the stock Office layouts keep the usual path


def test_built_deck_passes_every_check(deck):
    out, res = deck
    assert res["errors"] == []
    r = MK.check(str(out), str(TEMPLATE), RULES)
    assert r["ok"], MK.plain(r, 30)
    assert r["checked"] == [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 13]


def test_theme_and_master_are_untouched(deck):
    out, _ = deck
    with zipfile.ZipFile(TEMPLATE) as zt, zipfile.ZipFile(out) as zd:
        for i in (1, 2):
            assert zt.read(f"ppt/theme/theme{i}.xml") == zd.read(f"ppt/theme/theme{i}.xml")
    prs, tpl = Presentation(str(out)), Presentation(str(TEMPLATE))
    assert len(prs.slide_masters) == 2
    for dm, tm in zip(prs.slide_masters, tpl.slide_masters):
        assert [lay.name for lay in dm.slide_layouts] == [lay.name for lay in tm.slide_layouts]
        for dl, tl in zip(dm.slide_layouts, tm.slide_layouts):
            geo = lambda lay: [(p.placeholder_format.idx, p.left, p.top, p.width, p.height) for p in lay.placeholders]   # noqa: E731
            assert geo(dl) == geo(tl)


def test_slides_use_the_right_layouts(deck):
    out, _ = deck
    prs = Presentation(str(out))
    used = [s.slide_layout.name for s in prs.slides]
    assert used == ["HRC_Cover", "HRC_Agenda", "HRC_Section_Divider", "HRC_Title_Text", "HRC_Title_2Col", "HRC_Title_Chart_Takeaway",
                    "HRC_Title_Chart_Takeaway", "HRC_Title_Table", "HRC_KPI_Strip", "HRC_Picture_Left", "HRC_Quote_NoTitle",
                    "HRC_AR_Title_Text", "HRC_Disclaimer"]
    assert "HRC_Hidden_Draft" not in used


def test_no_empty_prompts_no_overlay_boxes(deck):
    out, _ = deck
    for s in Presentation(str(out)).slides:
        for sh in s.shapes:
            if sh.is_placeholder and sh.has_text_frame:
                assert sh.text_frame.text.strip(), sh.name
            assert sh.is_placeholder or sh.name.startswith("ov_"), f"free shape {sh.name}"   # only meshpool's own chart annotations are drawn on the layout


def test_footer_date_and_page_number(deck):
    out, _ = deck
    prs = Presentation(str(out))
    for n, s in enumerate(prs.slides, 1):
        types = {sh.placeholder_format.type for sh in s.placeholders}
        xml = etree.tostring(s._element).decode()
        if n == 1:
            assert "slidenum" not in xml                         # the cover's layout has no footer
            continue
        page = [sh for sh in s.placeholders if "SLIDE_NUMBER" in str(sh.placeholder_format.type)]
        assert page, n
        assert 'type="slidenum"' in xml
        want = ("صفحة" if s.slide_layout.name.startswith("HRC_AR_") else "Page") + f" {n}"
        assert page[0].text_frame.text == want
        assert any("FOOTER" in str(t) for t in types)
        assert "xfrm" not in etree.tostring(page[0]._element.find(f"{{{P}}}spPr")).decode()     # position inherited


def test_chart_colours_follow_the_accents(deck):
    out, _ = deck
    prs = Presentation(str(out))
    charts = [sh.chart for s in prs.slides for sh in s.shapes if sh.has_chart]
    assert len(charts) == 2
    col, stacked = charts
    fills = lambda ch: [etree.tostring(s._element.find("{http://schemas.openxmlformats.org/drawingml/2006/chart}spPr")).decode() for s in ch.plots[0].series]   # noqa: E731
    assert re.findall(r'schemeClr val="(accent\d)"', "".join(fills(stacked))) == ["accent1", "accent2", "accent3"]
    xml = etree.tostring(col._chartSpace).decode()
    assert xml.count('schemeClr val="accent5"') == 1                 # brick, only the one negative bar
    assert "majorGridlines" not in xml and 'showVal val="1"' in xml and "srgbClr" not in xml
    gf = [sh for s in prs.slides for sh in s.shapes if sh.has_chart][0]
    assert gf.is_placeholder and gf.placeholder_format.idx == 18     # the chart IS the layout's chart box


def test_table_numbers_right_aligned_one_decimal(deck):
    out, _ = deck
    prs = Presentation(str(out))
    tbl = next(sh.table for s in prs.slides for sh in s.shapes if sh.has_table)
    assert tbl.cell(1, 1).text == "1.8" and tbl.cell(1, 2).text == "95.0" and tbl.cell(4, 3).text == "6.5"
    from pptx.enum.text import PP_ALIGN
    assert all(tbl.cell(r, 1).text_frame.paragraphs[0].alignment == PP_ALIGN.RIGHT for r in range(5))
    assert tbl.cell(1, 0).text_frame.paragraphs[0].alignment is None   # labels keep the template's alignment
    assert "Medium Style" not in etree.tostring(tbl._tbl).decode()
    assert "7A1D3C52" in etree.tostring(tbl._tbl).decode()            # the template's own table style


def test_arabic_slide_is_right_to_left_on_the_arabic_master(deck):
    out, _ = deck
    s = list(Presentation(str(out)).slides)[11]
    assert s.slide_layout.name == "HRC_AR_Title_Text"
    assert s.slide_layout.slide_master.name == "HRC Arabic (RTL)"
    body = [sh for sh in s.placeholders if sh.placeholder_format.idx == 1][0]
    assert body.left / EMU < 1.0 and body.width / EMU > 12                # the mirrored master's own box
    assert re.match(r"^(المصدر|Source)", [sh for sh in s.placeholders if sh.placeholder_format.idx == 17][0].text_frame.text)


def test_source_and_tracker_in_their_placeholders(deck):
    out, _ = deck
    s = list(Presentation(str(out)).slides)[5]
    by = {sh.placeholder_format.idx: sh for sh in s.placeholders}
    assert by[17].text_frame.text.startswith("Source:")
    assert by[30].text_frame.text.startswith("Portfolio performance")


def test_naive_deck_fails_with_the_right_findings(tmp_path):
    prs = Presentation(str(TEMPLATE))
    lay = prs.slide_masters[0].slide_layouts[1]                       # "layout index 1", as a naive builder does
    s = None
    for t in ("Revenue overview.", "Segment profit by region"):
        s = prs.slides.add_slide(lay)
        s.shapes.title.text = t
        tb = s.shapes.add_textbox(Inches(0.7), Inches(2), Inches(6), Inches(1))
        tb.text_frame.text = "Revenue grew 12% year on year"
        r = tb.text_frame.paragraphs[0].runs[0]
        r.font.size, r.font.name = Pt(10), "Arial"
    cd = CategoryChartData()
    cd.categories = ["A", "B"]
    cd.add_series("S", [3, -2])
    s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(6), Inches(4), cd)
    out = tmp_path / "naive.pptx"
    prs.save(str(out))
    r = MK.check(str(out), str(TEMPLATE), RULES)
    assert not r["ok"]
    got = {f["check"] for f in r["findings"]}
    assert {2, 3, 4, 5, 8, 9, 10} <= got
    text = "\n".join(f["message"] for f in r["findings"])
    assert "Slide 2: the chart is not in the chart area of the layout" in text
    assert "has no chart area" in text and "the page number of the layout is missing" in text
    assert "a fixed typeface is used (Arial)" in text and "the title ends with a full stop" in text
    assert "no source line" in text and "gridlines" in text


def test_checker_catches_a_changed_theme_and_a_moved_footer(deck, tmp_path):
    out, _ = deck
    bad = tmp_path / "bad.pptx"
    with zipfile.ZipFile(out) as zi, zipfile.ZipFile(bad, "w", zipfile.ZIP_DEFLATED) as zo:
        for item in zi.infolist():
            data = zi.read(item.filename)
            if item.filename == "ppt/theme/theme1.xml":
                data = data.replace(b"0E7C86", b"FF0000")
            zo.writestr(item, data)
    r = MK.check(str(bad), str(TEMPLATE), RULES)
    assert any("theme of master 1" in f["message"] for f in r["findings"])


def test_long_table_continues_on_a_second_slide(tmp_path):
    rows = [[f"Row {i}", str(i)] for i in range(20)]
    s = {"archetype": "table_focus", "title": "Twenty rows do not fit one slide", "table": {"columns": ["Name", "Value"], "rows": rows},
         "source": {"text": "Test"}}
    out = tmp_path / "t.pptx"
    res = render_strict([s], str(out), str(TEMPLATE), RULES)
    assert res["slides"] == 2 and any("continuation" in e for e in res["errors"])
    titles = [sl.shapes.title.text_frame.text for sl in Presentation(str(out)).slides]
    assert titles[1].endswith("(continued)")


def test_long_title_is_cut_to_two_lines(tmp_path):
    s = {"archetype": "argument_only", "title": "Net interest income rose twelve percent over the year as loan growth outpaced funding costs, "
         "deposit margins widened and the legacy book kept shrinking faster than the plan had assumed at the start",
         "blocks": [{"text": "x", "bullets": []}]}
    out = tmp_path / "t.pptx"
    res = render_strict([s], str(out), str(TEMPLATE), RULES)
    assert any("title was shortened" in m for m in res["remarks"])
    assert MK.check(str(out), str(TEMPLATE), RULES)["by_check"][10] == []


def test_rules_text_is_read():
    r = MC.parse_rules(RULES)
    assert r["title_max_lines"] == 2 and r["title_no_period"] and r["negative_accent"] == "accent5"
    assert r["table_decimals"] == 1 and r["units_in_header"] and r["min_font"] == 12.0 and r["source_prefix"] == "Source:"


def test_learning_the_template_turns_strict_on(tmp_path):
    prof = B.learn([str(TEMPLATE)], folder=str(tmp_path / "brand"))
    assert prof["strict_master"] and prof["follow_exactly"] and prof["template_mode"] == "master"
    assert prof["notes"][0] == "meshpool will build decks on your template exactly: your layouts, fonts, colours, footer and page numbers."
    assert prof["colors"]["accent1"] == "0E7C86" and prof["fonts"] == {"major": "Georgia", "minor": "Calibri"}
    assert "Click to" not in str(prof["notes"]) and prof["problems"] == []
    assert "title" in prof["rules_text"].lower() and prof["rules_file"] == "HRC_rules.md"      # the rules next to it
    kw = B.render_kwargs(B.clean(prof))
    assert kw["strict"] is True and kw["template"] == prof["template"] and "house_rules" in kw and kw["brand"]["logo"] is None
    # the user can switch back to meshpool's own layout
    kw = B.render_kwargs(B.clean(dict(prof, template_mode="forge")))
    assert not kw.get("strict")


def test_sample_deck_on_a_strict_profile(tmp_path, monkeypatch):
    """The placeholder-only builder (MH_FIRM_TEMPLATE_MODE=strict) obeys the master's every rule."""
    monkeypatch.setenv("MH_FIRM_TEMPLATE_MODE", "strict")
    prof = B.learn([str(TEMPLATE)], folder=str(tmp_path / "brand"))
    out = tmp_path / "sample.pptx"
    res = B.sample_deck(prof, str(out))
    assert res["slides"] == 3
    r = MK.check(str(out), prof["template"], prof["rules_text"])
    assert r["ok"], MK.plain(r, 20)


def test_sample_deck_on_a_firm_master_by_default(tmp_path, monkeypatch):
    """By default meshpool's own layouts are drawn on the firm's master: its masters, theme fonts and artwork, with
    every exhibit kept (engines/forge/render.py firm_mode)."""
    monkeypatch.delenv("MH_FIRM_TEMPLATE_MODE", raising=False)
    prof = B.learn([str(TEMPLATE)], folder=str(tmp_path / "brand"))
    out = tmp_path / "sample.pptx"
    res = B.sample_deck(prof, str(out))
    assert res["slides"] == 3 and res["errors"] == []
    assert not MK.is_strict_deck(str(out))
    prs, tpl = Presentation(str(out)), Presentation(str(TEMPLATE))
    assert [lay.name for m in prs.slide_masters for lay in m.slide_layouts] == \
        [lay.name for m in tpl.slide_masters for lay in m.slide_layouts]


def test_render_without_strict_keeps_the_usual_path(tmp_path):
    out = tmp_path / "usual.pptx"
    res = render([{"id": "s1", "node": "0", "archetype": "cover", "title": "A usual deck", "subtitle": "x", "date": "today"}], str(out), fix_labels=False)
    assert res["slides"] == 1 and not MK.is_strict_deck(str(out))


def test_agent_is_told_the_company_template_is_set_up(tmp_path, monkeypatch):
    """A request for "our template" goes to make_deck, not to a search of the disk (live run, deepseek)."""
    from engines.forge import brand as BRAND
    from meshpool_harness.agent.core import Agent
    monkeypatch.setattr(BRAND, "active", lambda: {"name": "Harbor Ridge Capital", "template_mode": "master",
                                                  "template": "x.potx", "rules_text": "rules"})
    note = Agent._company_look_note()
    assert "Harbor Ridge Capital" in note and "house rules" in note and "make_deck" in note
    assert "Do not look for template files" in note
    monkeypatch.setattr(BRAND, "active", lambda: None)
    assert Agent._company_look_note() == ""


def test_template_deck_keeps_number_sources(tmp_path):
    """The template path wrote an empty provenance map, so the checker called every sourced figure unsourced (P13)."""
    import json as _json
    from engines.forge import strict as ST
    from engines.forge.validate_pptx import load_rules, validate
    root = Path(__file__).resolve().parents[2] / "testkit" / "masters"
    slides = [{"title": "Revenue grew to $334m in 2025E", "title_prov": ["F1"],
               "bullets": [{"text": "EBITDA reached $70.1m", "prov": ["F2"]}, {"text": "Margin of 21.0%"}],
               "source": {"text": "Source: company accounts", "prov": ["F1"]}}]
    r = ST.render_strict(slides, str(tmp_path / "d.pptx"), str(root / "hrc_master.potx"),
                         (root / "HRC_rules.md").read_text())
    prov = _json.loads(Path(r["provenance"]).read_text())
    mapped = {e["text"]: e["prov"] for e in prov["slides"]["1"]}
    assert mapped.get("$334m") == "F1" and mapped.get("$70.1m") == "F2"
    assert "21.0%" not in mapped                     # a figure with no source stays unsourced
    res = validate(str(tmp_path / "d.pptx"), load_rules(None), provenance=prov, render=False)
    flagged = " ".join(f["message"] for f in res.get("failures", []) if f.get("check") == "unsourced_number")
    assert "$334m" not in flagged and "$70.1m" not in flagged and "21.0%" in flagged


def test_arabic_source_line_counts():
    import re as _re
    from engines.forge.validate_pptx import load_rules
    R = load_rules(None)
    rx = _re.compile((R.get("pptx") or R)["provenance"]["source_regex"])
    assert rx.match("المصدر: حسابات الإدارة") and rx.match("‏المصدر: x") and rx.match("Source: x")
    assert not rx.match("Sourced from the company")


# ---- charts that explain, on the company template ------------------------------------------------------------------
def _falcon_plan() -> list[dict]:
    P1 = ["F1"]
    return [
        {"id": "a", "node": "1", "archetype": "column_trend", "title": "Revenue and EBITDA have grown every year, reaching $334.0m in 2025E",
         "title_prov": P1, "subtitle": "Revenue and EBITDA, $m, 2022 to 2025E",
         "chart": {"kind": "column", "categories": ["2022", "2023", "2024", "2025E"], "unit": "$m", "decimals": 1, "prov": P1,
                   "series": [{"name": "Revenue ($m)", "values": [210.4, 248.9, 291.3, 334.0]},
                              {"name": "EBITDA ($m)", "values": [37.9, 47.3, 58.3, 70.1]}]},
         "takeaway": {"text": "Revenue and EBITDA rise together", "prov": P1},
         "bullets": [{"text": "Revenue CAGR 16.6% from 2022 to 2025E", "prov": P1}], "source": {"text": "Company accounts", "prov": P1}},
        {"id": "b", "node": "2", "archetype": "benchmark", "title": "Peers trade at 8.9x to 13.1x, so the ask needs no premium", "title_prov": P1,
         "benchmark": {"companies": ["Alpha", "Beta", "Gamma", "Delta"], "highlight": [],
                       "panels": [{"title": "2025E EV / EBITDA (x)", "unit": "x", "values": [8.9, 9.8, 11.2, 13.1], "median": 10.5}]},
         "takeaway": {"text": "The ask stays inside the peer band", "prov": P1}, "source": {"text": "Peer filings", "prov": P1}},
        {"id": "c", "node": "3", "archetype": "grid", "layout": "main_side", "title": "Falcon is worth $701m to $841m on 10x to 12x EBITDA", "title_prov": P1,
         "parts": [{"type": "chart", "heading": "Enterprise value at each multiple",
                    "chart": {"kind": "column", "categories": ["10x", "11x", "12x"], "unit": "$m", "decimals": 0, "prov": P1,
                              "series": [{"name": "Enterprise value", "values": [701, 771, 841]}], "highlight_categories": ["11x"]}},
                   {"type": "stats", "items": [{"value": "$771m", "label": "Value at the 11x anchor", "prov": P1},
                                               {"value": "$631m", "label": "Equity value after net debt", "prov": P1}]}],
         "source": {"text": "Company accounts", "prov": P1}},
        {"id": "d", "node": "4", "archetype": "column_trend", "title": "Net profit moved from the opening level to the closing level", "title_prov": P1,
         "chart": {"kind": "waterfall", "categories": ["2024", "Price", "Volume", "Cost", "2025"], "unit": "$m", "decimals": 1, "prov": P1,
                   "series": [{"name": "Net profit", "values": [50.0, 8.0, 12.0, -6.0, 64.0]}]},
         "takeaway": {"text": "Volume is the biggest step", "prov": P1}, "source": {"text": "Company accounts", "prov": P1}},
    ]


@pytest.fixture(scope="module")
def falcon(tmp_path_factory):
    d = tmp_path_factory.mktemp("falcon")
    out = d / "f.pptx"
    res = render_strict(_falcon_plan(), str(out), str(MASTERS / "hrc_master.potx"), RULES)
    return out, res


def test_strict_deck_with_grid_parts_benchmark_and_waterfall_passes_the_checker(falcon):
    out, res = falcon
    r = MK.check(str(out), str(MASTERS / "hrc_master.potx"), RULES)
    assert r["ok"] or all("cover layout" in m for m in MK.plain(r, 30).splitlines() if m.strip()), MK.plain(r, 30)


def test_strict_slides_are_filled(falcon):
    out, _ = falcon
    prs = Presentation(str(out))
    assert len(prs.slides) >= 4
    for sl in prs.slides:
        assert any(getattr(sh, "has_chart", False) or getattr(sh, "has_table", False) for sh in sl.shapes) or \
            any(sh.has_text_frame and len(sh.text_frame.text) > 40 for sh in sl.shapes)


def test_strict_benchmark_becomes_a_bar_chart_with_the_peer_median(falcon):
    out, _ = falcon
    sl = Presentation(str(out)).slides[1]
    assert any(getattr(sh, "has_chart", False) for sh in sl.shapes)
    assert any(sh.name.startswith("ov_ValueLine") for sh in sl.shapes)
    assert "Median 10.5x" in " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)


def test_strict_annotations_are_drawn_on_the_template(falcon):
    out, _ = falcon
    names = [sh.name for sh in Presentation(str(out)).slides[0].shapes]
    assert any(n.startswith("ov_") for n in names), names


def test_strict_waterfall_is_a_stacked_column_with_an_invisible_base(falcon):
    out, _ = falcon
    prs = Presentation(str(out))
    gfs = [sh for sl in prs.slides for sh in sl.shapes if getattr(sh, "has_chart", False)]
    wf = [g for g in gfs if g.chart.plots[0].series[0].name == "Base"]
    assert wf, "no waterfall chart found"
    assert "<a:noFill/>" in wf[0].chart._chartSpace.xml
    assert [s.name for s in wf[0].chart.plots[0].series][:2] == ["Base", "Value"]


def test_strict_grid_stats_text_is_kept(falcon):
    out, _ = falcon
    text = " ".join(sh.text_frame.text for sh in Presentation(str(out)).slides[2].shapes if sh.has_text_frame)
    assert "$631m" in text and "Equity value after net debt" in text      # a figure the chart already shows is not repeated
    assert "$771m" not in text.replace("Enterprise", "")


def test_template_fonts_everywhere_and_the_checker_catches_a_loose_font(falcon, tmp_path):
    out, _ = falcon
    r = MK.check(str(out), str(MASTERS / "hrc_master.potx"), RULES)
    assert not [f for f in r.get("findings", []) if "theme's font" in str(f)], MK.plain(r, 30)
    prs = Presentation(str(out))
    sl = prs.slides[0]
    tb = sl.shapes.add_textbox(Inches(0.2), Inches(0.2), Inches(2), Inches(0.4))
    tb.text_frame.text = "A loose text box"
    bad = tmp_path / "loose.pptx"
    prs.save(str(bad))
    r2 = MK.check(str(bad), str(MASTERS / "hrc_master.potx"), RULES)
    assert "does not name the theme's font" in MK.plain(r2, 40)


def test_strict_table_takeaway_sits_in_a_panel_with_the_theme_font(tmp_path):
    P1 = ["F1"]
    slides = [{"id": "t", "node": "1", "archetype": "table", "title": "Three risks could weigh on the valuation", "title_prov": P1,
               "table": {"columns": ["Risk", "What we know"], "rows": [["Concentration", "Top five are 38%"], ["Fuel", "Direct cost"],
                                                                      ["Licences", "New licences needed"]]},
               "takeaway": {"text": "Clear these three first", "prov": P1}, "source": {"text": "Company accounts", "prov": P1}}]
    out = tmp_path / "t.pptx"
    render_strict(slides, str(out), str(MASTERS / "hrc_master.potx"), RULES)
    sl = Presentation(str(out)).slides[0]
    box = next(sh for sh in sl.shapes if sh.name == "ov_TableTakeaway")
    assert all(r._r.find(f"{{{A}}}rPr/{{{A}}}latin") is not None for p in box.text_frame.paragraphs for r in p.runs)
    tbl = next(sh for sh in sl.shapes if getattr(sh, "has_table", False))
    assert box.top >= tbl.top + tbl.height                      # under the table, never over it
    assert tbl.height > Inches(2.0)                             # the rows are scaled to the room, not squeezed into a strip


def test_strict_football_field_is_drawn_in_the_template_theme(tmp_path):
    s = {"archetype": "football_field", "title": "Peer multiples imply $238-$396 per share against a $242 price",
         "chart": {"kind": "range", "unit": "$", "categories": ["52-week trading range", "EV / EBITDA (22.0x-28.9x)"],
                   "series": [{"name": "Low", "values": [186, 238]}, {"name": "High", "values": [309, 317]}],
                   "markers": [{"label": "Current: $242", "value": 242}]},
         "source": {"text": "Market data"}}
    out = tmp_path / "ff.pptx"
    res = render_strict([s], str(out), str(TEMPLATE), RULES)
    sl = Presentation(str(out)).slides[0]
    charts = [x for x in sl.shapes if getattr(x, "has_chart", False)]
    assert charts and charts[0].chart.plots[0].series[0].values == (309.0, 186.0) or \
        sorted(charts[0].chart.plots[0].series[0].values) == [186.0, 238.0]
    xml = etree.tostring(charts[0].chart._chartSpace).decode()
    assert "accent5" not in xml                     # the template's accent5 is its negative colour, never a grid
    assert any("Current: $242" in (x.text_frame.text if x.has_text_frame else "") for x in sl.shapes)
    assert not any("drawn as columns" in m for m in res["remarks"])


def test_strict_text_steps_down_before_a_one_line_continuation(tmp_path):
    bullets = [f"Point {i}: revenue rose in the region as volume and price both moved up over the year" for i in range(15)]
    s = {"archetype": "argument_only", "title": "Fifteen short points fit one page a step smaller",
         "blocks": [{"text": b, "bullets": []} for b in bullets], "source": {"text": "Test"}}
    out = tmp_path / "t.pptx"
    res = render_strict([s], str(out), str(TEMPLATE), RULES)
    assert res["slides"] == 1 and not any("continuation" in e for e in res["errors"])


def test_strict_table_rounds_half_up():
    from engines.forge.strict import _fmt_cell
    assert (_fmt_cell("$241.85", 1), _fmt_cell("(2.25)", 1), _fmt_cell("4,386", 1)) == ("$241.9", "(2.3)", "4,386.0")
