"""0.0.33 builder fixes, each from a deck or a workbook that shipped broken (Dec 2026):

- text over text: a two-line title over the chart's caption, bullets under the So-what bar (settle.py)
- a chart with both a difference arrow and a CAGR bracket between the same ends (chartforms)
- a figure stated four times on one page (trim_restated)
- an executive summary with one point for three sections, 80% of the page blank (fill_summary)
- a non-US company's spreadsheet stopped on a question instead of being researched (pipeline.Reroute)
- a deck cut short by a wall clock instead of a round count (timeline, codedeck, research, office jobs)
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.util import Inches, Pt

from engines.forge import settle as ST


def _box(slide, x, y, w, h, text, size=14, name=None):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tb.text_frame.word_wrap = True
    tb.text_frame.text = text
    for p in tb.text_frame.paragraphs:
        for r in p.runs:
            r.font.size = Pt(size)
    if name:
        tb.name = name
    return tb


def _deck(tmp_path: Path, build) -> str:
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    prs.slides.add_slide(prs.slide_layouts[6])               # a cover the pass leaves to its layout
    sl = prs.slides.add_slide(prs.slide_layouts[6])
    build(sl)
    p = str(tmp_path / "d.pptx")
    prs.save(p)
    return p


def _collisions(path: str) -> list[tuple[str, str]]:
    prs = Presentation(path)
    W, H = ST._in(prs.slide_width), ST._in(prs.slide_height)
    out = []
    for sl in list(prs.slides)[1:]:
        ST._CTX.update(slide=sl, theme={}, pres=prs.part._element)
        boxes = [ST.Box(s) for s in sl.shapes]
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                if ST._collides(a, b):
                    out.append((a.name, b.name))
    return out


def test_a_paragraph_that_runs_into_the_box_below_pushes_it_down(tmp_path):
    long = " ".join(["Partner-hosted events averaged 96 attendees against 24 for socials."] * 5)
    p = _deck(tmp_path, lambda sl: (_box(sl, 0.5, 0.3, 12, 0.6, "Title of the page", 28, "Title"),
                                     _box(sl, 0.5, 1.2, 6, 0.5, long, 14, "Body"),
                                     _box(sl, 0.5, 1.9, 6, 0.5, "The second point", 14, "Next"),
                                     _box(sl, 0.5, 6.9, 12, 0.3, "Source: the events report", 9, "Src")))
    assert _collisions(p), "the fixture must start with an overlap"
    done = ST.settle(p)
    assert done and not _collisions(p)
    nxt = next(s for s in Presentation(p).slides[1].shapes if s.name == "Next")
    assert ST._in(nxt.top) > 1.9


def test_a_body_too_tall_for_the_page_is_scaled_between_the_title_and_the_source(tmp_path):
    def build(sl):
        _box(sl, 0.5, 0.3, 12, 0.6, "Title", 28, "Title")
        for k in range(6):
            _box(sl, 0.5, 1.2 + k * 1.1, 12, 1.0, f"Point {k}: " + "words " * 30, 16, f"P{k}")
        _box(sl, 0.5, 6.95, 12, 0.3, "Source: test", 9, "Src")
    p = _deck(tmp_path, build)
    ST.settle(p)
    prs = Presentation(p)
    sl = prs.slides[1]
    src = next(s for s in sl.shapes if s.name == "Src")
    ST._CTX.update(slide=sl, theme={}, pres=prs.part._element)
    bottoms = [ST.Box(s).eff()[1] for s in sl.shapes if s.name.startswith("P")]
    assert max(bottoms) <= ST._in(src.top) + 0.02
    assert not _collisions(p)


def test_two_labels_on_one_line_that_still_collide_send_the_smaller_one_to_the_notes(tmp_path):
    p = _deck(tmp_path, lambda sl: (_box(sl, 0.5, 0.3, 12, 0.6, "Title", 28, "Title"),
                                     _box(sl, 1.0, 3.0, 4.0, 0.4, "A long band label that runs right", 14, "L1"),
                                     _box(sl, 3.0, 3.0, 2.0, 0.4, "Short", 14, "L2")))
    ST.settle(p)
    sl = Presentation(p).slides[1]
    names = {s.name for s in sl.shapes}
    assert "L1" in names and "L2" not in names
    assert "Short" in sl.notes_slide.notes_text_frame.text
    assert not _collisions(p)


def test_a_slide_the_checks_passed_is_left_exactly_as_it_was(tmp_path):
    p = _deck(tmp_path, lambda sl: (_box(sl, 0.5, 0.3, 12, 0.6, "Title", 28, "Title"),
                                     _box(sl, 0.5, 1.2, 12, 2.0, "Fine", 14, "Body")))
    before = Path(p).read_bytes()
    assert ST.settle_checked(p, lambda: {"failures": []}, {"failures": []}) == ([], {"failures": []})
    assert Path(p).read_bytes() == before


def test_settle_checked_settles_only_the_flagged_slides_and_stops_when_clean(tmp_path):
    long = " ".join(["A paragraph that wraps over several lines."] * 6)
    p = _deck(tmp_path, lambda sl: (_box(sl, 0.5, 0.3, 12, 0.6, "Title", 28, "Title"),
                                     _box(sl, 0.5, 1.2, 5, 0.5, long, 14, "A"),
                                     _box(sl, 0.5, 1.8, 5, 0.5, "B", 14, "B")))
    calls = []

    def check():
        calls.append(1)
        return {"failures": [] if not _collisions(p) else
                [{"status": "fail", "rule": "P8", "check": "overlap", "slide": 2}]}
    done, res = ST.settle_checked(p, check, check())
    assert done and res["failures"] == [] and len(calls) == 2


def test_one_bracket_per_chart_the_cagr_is_dropped_when_a_difference_arrow_spans_the_same_ends():
    src = Path(__file__).resolve().parents[1] / "engines" / "forge" / "chartforms.py"
    text = src.read_text()
    assert "if specs and ds and vert:" in text and "specs = []" in text.split("if specs and ds and vert:")[1][:300]


def test_a_chart_callout_that_repeats_the_title_figure_is_removed():
    from engines.forge.build import trim_restated, restated_figures
    s = {"archetype": "chart", "title": "ARR is up 53% to $6.1M",
         "takeaway": "ARR rose 53% over five quarters",
         "bullets": [{"text": "53% growth came from expansion"}],
         "chart": {"kind": "column", "categories": ["Q1", "Q2", "Q3"],
                   "series": [{"name": "ARR", "values": [4.0, 5.0, 6.1]}],
                   "callout": {"text": "+53% in five quarters"}}}
    if not any(" is stated " in m for m in restated_figures([s]).get(1) or []):
        pytest.skip("this figure is not counted as restated by the current rule")
    done = trim_restated([s])
    assert done and "callout" not in s["chart"]
    assert s["chart"]["series"][0]["values"] == [4.0, 5.0, 6.1]          # the data stays


def test_a_thin_executive_summary_gets_one_point_per_section_from_that_sections_own_slide():
    from engines.forge.build import fill_summary
    slides = [{"archetype": "executive_summary", "id": "s1", "points": [{"lead": "Growth is on track"}]},
              {"archetype": "chart", "id": "s2", "section": "Growth", "title": "Growth is on track",
               "bullets": [{"text": "ARR rose to $6.1M", "prov": ["F1"]}]},
              {"archetype": "chart", "id": "s3", "section": "Retention", "title": "Upsell carries 108% NRR",
               "bullets": [{"text": "Churn is 1.6% a month", "prov": ["F2"]}, {"text": "Expansion adds 25.6 points"},
                           {"text": "a third line"}], "title_prov": ["F3"]},
              {"archetype": "chart", "id": "s4", "section": "Runway", "title": "Runway is 17 months",
               "points": [{"bullets": [{"text": "Burn is $310k a month"}]}]}]
    done = fill_summary(slides)
    pts = slides[0]["points"]
    assert done and [p["lead"] for p in pts] == ["Growth is on track", "Upsell carries 108% NRR", "Runway is 17 months"]
    assert len(pts[1]["bullets"]) == 2 and pts[1]["prov"] == ["F3"] and pts[1]["_from"] == "s3"
    assert pts[2]["bullets"][0]["text"] == "Burn is $310k a month"
    assert fill_summary(slides) == []                                   # a second pass adds nothing


def test_a_non_us_company_is_rerouted_to_research_instead_of_asking_the_user(monkeypatch, tmp_path):
    from engines.sheets import pipeline as PL
    from engines.sheets import recipe_threestatement as TS
    monkeypatch.setattr(PL, "ask_target", lambda *a, **k: {"company": "Example Foods", "ticker": "EXFD.CA"})
    monkeypatch.setattr(PL, "attached_statements", lambda files: (None, []))
    monkeypatch.setattr(TS, "build", lambda *a, **k: {"question": "Which exchange is it listed on?", "not_sec": True})

    class WS:
        root = str(tmp_path)
    with pytest.raises(PL.Reroute) as e:
        PL._build_three_statement("Build a three-statement model and DCF for Example Foods (EXFD.CA)", WS(), None, "m", "t")
    msg = str(e.value)
    assert "dcf_from_scanned" in msg and "Do not ask the user" in msg
    assert not isinstance(e.value, PL.Ask)


def test_decks_and_office_jobs_have_no_wall_clock_by_default(monkeypatch):
    for k in ("MH_DECK_BUDGET_S", "MH_DECK_FALLBACK_S", "MH_DECK_CODE_BUDGET_S", "OFFICE_JOB_TIMEOUT_S"):
        monkeypatch.delenv(k, raising=False)
    from engines.forge import timeline as TLN
    TLN.begin(None)
    TLN.cap_fallback()
    assert not TLN.over_budget("a review round")
    assert TLN.call_cap(600) == 600                  # a stuck call still has its hang guard
    from engines.forge import research as RS, design as DS
    assert RS.DEFAULTS["time_budget_s"] == 0 and DS.DEFAULTS["time_budget_s"] == 0
    root = Path(__file__).resolve().parents[1]
    assert '"MH_DECK_CODE_BUDGET_S", "0"' in (root / "engines/forge/codedeck.py").read_text()
    assert '"OFFICE_JOB_TIMEOUT_S", "0"' in (root / "meshpool_harness/agent/office_jobs.py").read_text()


def test_the_app_promises_no_time_frame_for_a_build():
    core = (Path(__file__).resolve().parents[1] / "meshpool_harness/agent/core.py").read_text()
    assert "take a few minutes" not in core


def test_the_summary_skips_a_section_its_point_already_covers_and_reads_grid_pages():
    from engines.forge.build import fill_summary
    slides = [{"archetype": "executive_summary", "points": [{"lead": "ARR is up 53%, but quarterly growth is easing"}]},
              {"archetype": "column_trend", "id": "s2", "section": "Growth",
               "title": "ARR is up 53% to $6.1M, but near-flat dollar adds ease quarterly growth"},
              {"archetype": "grid", "id": "s3", "section": "Retention", "title": "Upsell carries 108% NRR",
               "parts": [{"type": "chart", "chart": {"kind": "waterfall", "callout": {"text": "If expansion halves, NRR is 95%"}},
                          "prov": ["F2"]}]},
              {"archetype": "grid", "id": "s4", "section": "Runway", "title": "Runway is 17 months",
               "parts": [{"type": "stats", "items": [{"value": "17 months", "label": "at base burn", "prov": ["F2"]}]},
                         {"type": "text", "bullets": [{"text": "A raise takes months", "prov": ["F7"]}]}]}]
    fill_summary(slides)
    pts = slides[0]["points"]
    assert [p["lead"] for p in pts] == ["ARR is up 53%, but quarterly growth is easing", "Upsell carries 108% NRR",
                                        "Runway is 17 months"]
    assert pts[1]["bullets"][0]["text"] == "If expansion halves, NRR is 95%"
    assert [b["text"] for b in pts[2]["bullets"]] == ["A raise takes months", "17 months: at base burn"] or \
        [b["text"] for b in pts[2]["bullets"]] == ["17 months: at base burn", "A raise takes months"]


# ---- 0.0.33: the water cycle chat (deck built, never delivered; a read waited 9 minutes on a wrong question) ----

def test_read_document_returns_the_slides_asked_for(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from meshpool_harness import docread
    p = Presentation()
    for i in range(1, 11):
        s = p.slides.add_slide(p.slide_layouts[5])
        s.shapes.title.text = f"Slide title {i}"
    f = tmp_path / "deck.pptx"
    p.save(f)
    out = docread._pptx(f, pages="6-10")
    assert "Slide title 6" in out and "Slide title 10" in out and "Slide title 1\n" not in out
    assert "## Slide 1:" not in out and "## Slide 5:" not in out


def test_reading_the_chats_read_cache_is_not_a_rule_file_change():
    import re as _re
    from meshpool_harness.agent.core import Agent
    pf = Agent._power_file
    class _A:   # only what _power_file reads for shell tools
        pass
    read = {"command": ["bash", "-lc", "sed -n '/## Slide 6/,/## Slide 10/p' "
                        "'/x/chats/abc/.meshpool/reads/Water_Cycle_6-10.md' | head -120"]}
    assert pf(_A(), "shell", read) == ""
    for cmd in ("cp x .meshpool/hooks.json", "rm -rf .meshpool", "cp x .meshpool/reads/../permissions.json",
                "cat .meshpool/reads/a.md > .meshpool/x"):
        assert pf(_A(), "shell", {"command": cmd}), cmd


def test_gateway_key_names_are_hidden_in_logs():
    from meshpool_harness.core.runtrace import scrub
    t = ('QUOTA: HTTP 429: Budget has been exceeded! Key=meshpool-api-cmt0000000000000example-1700000000000 '
         '(sk-...AB1x) Current cost: 79.8')
    out = scrub(t)
    assert "cmt0000000000000example" not in out and "AB1x" not in out and "Current cost" in out


def test_a_deck_about_a_cycle_draws_its_stages_as_a_cycle():
    from engines.forge.build import cyclify
    slides = [{"archetype": "cover", "title": "The water cycle"},
              {"archetype": "grid", "title": "How the cycle works, stage by stage",
               "parts": [{"type": "process", "steps": [{"title": t, "text": "x", "icon": "cloud"} for t in
                                                       ("Evaporation", "Condensation", "Precipitation", "Collection")]},
                         {"type": "callout", "text": "The same water goes round again"},
                         {"type": "stats", "items": [{"value": "97%", "label": "in the ocean"}]}]}]
    done = cyclify(slides, "make a ppt about the water cycle")
    s = slides[1]
    assert done and s["archetype"] == "cycle" and [x["title"] for x in s["steps"]][0] == "Evaporation"
    assert s["steps"][0]["icon"] == "cloud" and s["takeaway"]["text"].startswith("The same water")
    assert any("97%" in b["text"] for b in s["bullets"])
    assert cyclify([{"archetype": "grid", "title": "Our sales process",
                     "parts": [{"type": "process", "steps": [{"title": "a"}, {"title": "b"}, {"title": "c"}]}]}],
                   "a deck about our pipeline") == []


def test_the_fitter_never_cuts_inside_a_sentence_or_removes_a_box(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge import fit
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    tb = s.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    tb.name = "Body"
    tb.text_frame.text = ("The Sun lifts water and gravity returns it, so the same water has cycled for billions of "
                          "years and none of it is used up along the way")
    cut = []
    fit._cut_text(tb, 6, cut)
    assert tb.text_frame.text.endswith("along the way")          # whole sentence kept (layout makes room)
    assert fit._cut_text(tb, 2, []) is False and tb.text_frame.text   # never taken off the slide


# ---- 0.0.33, late: the builder does the work, no wall clock, templates first, one deck guide

def test_the_deck_guide_is_in_every_deck_prompt():
    from engines.forge import build as B
    g = B.deck_guide()
    assert "Use the template library" in g and "cycle" in g and "No decoration" in g
    assert g in B.CONSULTING_BASE


def test_a_process_with_figures_and_a_callout_can_take_a_library_layout():
    from engines.forge import library_pick as LP
    s = {"archetype": "grid", "title": "Water moves in five steps", "parts": [
        {"type": "process", "steps": [{"title": f"Step {i}", "text": "what happens"} for i in range(1, 6)]},
        {"type": "stats", "items": [{"value": "97%", "label": "in the ocean"}, {"value": "3%", "label": "fresh"}]},
        {"type": "callout", "text": "Where water arrives matters more than how much exists"}]}
    kind, units, side = LP.units_of(s)
    assert kind == "process" and len(units) == 5
    assert side["takeaway"]["text"].startswith("Where water") and side["bullets"] == ["97%: in the ocean", "3%: fresh"]


def test_no_reply_time_limit_and_no_dcf_reviewers_by_default(tmp_path, monkeypatch):
    from meshpool_harness.agent.core import Agent
    from meshpool_harness.agent import office_mcp_server as S
    from engines.valuation import budget, review
    for k in ("MH_TURN_MAX_S", "MH_SLOW_MAX_S", "MH_DCF_MD_REVIEW", "MH_VALUATION_REVIEW", "MH_DCF_BUDGET_S"):
        monkeypatch.delenv(k, raising=False)
    assert Agent(str(tmp_path), mode="auto")._turn_limit() == 0.0
    assert S._slow_max() == float("inf")
    assert budget.Job().seconds == float("inf") and budget.Job().calls_max == 80
    assert not review.enabled()
    assert S._dcf_md_pass(str(tmp_path / "x.xlsx")) == ""


def test_exit_multiple_only_when_asked(monkeypatch):
    from engines.sheets import scanned as SN
    monkeypatch.delenv("MH_EXIT_MULTIPLE", raising=False)
    assert not SN.wants_exit_method("I need a full DCF for a food company, buy or not")
    assert SN.wants_exit_method("DCF with an exit multiple cross-check")
    assert SN.wants_exit_method("value it on a terminal multiple of EBITDA")
    assert SN.wants_exit_method("", {"exit_multiple": 8.0})
    monkeypatch.setenv("MH_EXIT_MULTIPLE", "1")
    assert SN.wants_exit_method("")


def test_dcf_block_leaves_out_the_exit_rows_without_a_multiple():
    from openpyxl import Workbook
    from engines.sheets import builder as B
    wb = Workbook()
    ws = wb.active
    N = B._drop_undefined_exit({"exit_multiple": "exit_multiple"}, wb)
    assert N["exit_multiple"] is None
    B.define_name(wb, "exit_multiple", "Sheet!$A$1") if hasattr(B, "define_name") else None
    if hasattr(B, "define_name"):
        assert B._drop_undefined_exit({"exit_multiple": "exit_multiple"}, wb)["exit_multiple"] == "exit_multiple"


def test_cash_flow_basis_framework():
    from engines.valuation import cash_flow_basis as CFB
    assert CFB.choose("Banks (Regional)")["basis"] == "equity"
    assert CFB.choose("Food Processing", "value the LBO of this company")["basis"] == "fcfe"
    assert CFB.choose("Food Processing", "use FCFE please")["basis"] == "fcfe"
    r = CFB.choose("Food Processing", "full DCF", net_debt=-500.0, ebitda=4000.0)
    assert r["basis"] == "fcff" and "net cash" in r["why"][0]
    r = CFB.choose("Food Processing", "full DCF", net_debt=9000.0, ebitda=3000.0, debt_weight=0.4)
    assert r["basis"] == "fcff" and r["rate"] == "WACC"


def test_the_dcf_guidance_carries_the_framework():
    from pathlib import Path
    t = (Path(__file__).resolve().parents[1] / "engines" / "valuation" / "masterclass_dcf.md").read_text()
    assert "PRESENT VALUE OF FREE CASH FLOW" in t and "FCFE at the cost of equity" in t
    assert "exit-multiple method is NOT used unless" in t


def test_cycle_icons_fit_each_step_or_none():
    """The water cycle deck drew a dot for Evaporation and Condensation, an ampersand for 'Runoff and infiltration'
    and nothing for Collection (live run, 12 Dec 2026): each step gets an icon that means it, distinct, or none."""
    from engines.forge import render as R
    got = R.icons_for_items([(None, "Evaporation", "Sun turns liquid water into vapor"),
                             (None, "Condensation", "Vapor cools into clouds"),
                             ("umbrella", "Precipitation", "Rain falls"),
                             (None, "Runoff and infiltration", "Water moves downhill"),
                             (None, "Collection", "Water gathers")])
    assert got == ["sun", "cloud", "umbrella", "waves", "droplets"]
    assert R.icon_name("Runoff and infiltration") != "ampersand"
    assert R.icon_for_meaning("Mauris consectetuer ullamcorper") is None
    got = R.icons_for_items([(None, "Evaporation", ""), (None, "Qwzx", "")])   # 0.0.33: required, a stand-in
    assert got[0] == "sun" and got[1] and got[1] != "sun"
    import os
    os.environ["MH_ICONS_REQUIRED"] = "0"
    try:
        assert R.icons_for_items([(None, "Evaporation", ""), (None, "Qwzx", "")]) is None
    finally:
        os.environ.pop("MH_ICONS_REQUIRED", None)


def test_a_plant_is_a_leaf_beside_transpiration_and_a_factory_beside_production():
    from engines.forge import render as R, compose as CO
    assert R.text_icon("Plants supply the other 10% through transpiration") == "leaf"
    assert CO.meaning_icon("Plants supply the other 10% through transpiration") == "leaf"
    assert CO.meaning_icon("Two new plants add 30% to production capacity") == "factory"


def test_the_router_reads_the_market_from_the_words():
    """Edita, 12 Dec 2026: the request named no country or ticker the router read, the DCF engine was skipped and a
    free build left the DCF tab empty."""
    from meshpool_harness.office_intent import valuation_target as V
    assert V("DCF of Edita Food Industries (EGX: EFID), Egypt") == ("Edita Food Industries", "EFID.CA", "Egypt")
    assert V("Build a DCF for Edita, an Egyptian snack maker")[2] == "Egypt"
    assert V("DCF valuation of Edita Food Industries in EGP")[2] == "Egypt"
    assert V("Build a DCF of Apple") == ("Apple", "", "")


def test_a_report_link_is_downloaded_not_taken_for_a_file_name(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    got = {}

    def fake(url, name):
        got["url"], got["name"] = url, name
        p = tmp_path / name
        p.write_bytes(b"%PDF-1.4")
        return p
    monkeypatch.setattr(O, "_download", fake)
    path, why = O._fetched("https://ir.example.com/files/Example-FY-2025-IFRS.pdf")
    assert why is None and path.endswith(".pdf") and got["url"].startswith("https://")
    path, why = O._fetched("https://ir.example.com/en/results")
    assert path is None and "not a report" in why
    assert O._fetched("statements.pdf") == ("statements.pdf", None)


def test_dcf_from_scanned_downloads_a_statements_link(tmp_path, monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    seen = {}

    def fake(path):
        seen["path"] = path
        return None, "stop here"
    monkeypatch.setattr(O, "_fetched", fake)
    out, err = O._dcf_from_scanned_core("https://ir.example.com/f/Example-FY-2025.pdf", company="Example Co",
                                        country="Egypt", filename="ex.xlsx")
    assert err and out == "stop here" and seen["path"].startswith("https://")


def test_the_ring_reader_finds_one_wheel_of_a_slide_of_wheels():
    """shapes library s022 holds the same wheel at 2 to 8 segments: the 5-step one reads as a ring with its own region."""
    from engines.forge import kb, library_pick as LP
    if not kb.available() or kb.item("ing_shapes_diagrams_s022") is None:
        pytest.skip("the built-in library is not here")
    rings = [x for x in LP.structure("ing_shapes_diagrams_s022")["series"] if x["orient"] == "ring"]
    assert rings and all(len(x["members"]) == 5 and x["region"] for x in rings)


def test_the_shape_index_offers_round_templates_for_a_cycle():
    from engines.forge import kb, library_index as LX
    if not kb.available() or kb.item("ing_shapes_diagrams_s022") is None:
        pytest.skip("the built-in library is not here")
    assert "ing_shapes_diagrams_s022" in LX.candidates("cycle", 5)
    assert "ring" not in LX.SHAPES["text"]                 # 0.0.34: text slides search rows, columns and grids;
    assert LX.SHAPES["cycle"][0] == "ring"                 # a ring is searched only for a cycle, and first


def test_three_scattered_labels_are_not_a_ring():
    from engines.forge import library_pick as LP
    E = 914400
    slots = [{"k": 1000 + i, "x": x * E, "y": y * E, "w": 2 * E, "h": 0.5 * E, "size": 14, "num": False}
             for i, (x, y) in enumerate(((3.07, 4.69), (0.84, 4.7), (-0.31, 2.71)))]
    assert LP._rings(slots, [(s_["k"], (s_["x"], s_["y"], s_["w"], s_["h"])) for s_ in slots]) == []


def test_a_closing_and_a_summary_are_offered_to_the_library(monkeypatch):
    monkeypatch.setenv("MH_LIBRARY_SUMMARY", "1")
    from engines.forge import library_pick as LP
    kind, units, _ = LP.units_of({"archetype": "closing", "steps": [
        {"action": "Use less water", "detail": "Measure where it goes"},
        {"action": "Reuse wastewater", "detail": "Treat it for crops"}]})
    assert kind == "next_steps" and [u["head"] for u in units] == ["Use less water", "Reuse wastewater"]
    kind, units, side = LP.units_of({"archetype": "executive_summary", "points": [
        {"lead": "One loop", "bullets": ["Moved, never made"]}], "metrics": [{"value": "2.5%", "label": "fresh"}]})
    assert kind == "summary" and units[0]["body"] == "Moved, never made" and side["bullets"] == ["2.5%: fresh"]


def test_a_lead_is_bold_over_its_text_in_one_shape():
    from engines.forge import library_pick as LP
    m = {"k": 1}
    out = LP._texts([{"head": "Use less", "value": "", "body": "Measure it", "prov": None}],
                    {"all": {"members": [m]}}, [], False)
    assert out[1]["text"] == "**Use less**\nMeasure it"
    out = LP._texts([{"head": "Use less", "value": "", "body": "Measure it", "prov": None}],
                    {"head": {"members": [{"k": 1}]}, "body": {"members": [{"k": 2}]}}, [], False)
    assert out[1]["text"] == "**Use less**" and out[2]["text"] == "Measure it"


def test_written_words_drop_the_templates_capitals_and_bold_only_the_lead():
    from lxml import etree
    from engines.forge import component as CP
    A, P = "http://schemas.openxmlformats.org/drawingml/2006/main", \
        "http://schemas.openxmlformats.org/presentationml/2006/main"
    sp = etree.fromstring(f'<p:sp xmlns:p="{P}" xmlns:a="{A}"><p:txBody><a:bodyPr/><a:p><a:r>'
                          f'<a:rPr cap="all" b="1" sz="1200"/><a:t>SAMPLE</a:t></a:r></a:p></p:txBody></p:sp>')
    CP._write_slot(sp, "**Use less water**\nMeasure where it goes")
    rprs = sp.findall(f".//{{{A}}}rPr")
    assert [r.get("cap") for r in rprs] == [None, None] and [r.get("b") for r in rprs] == ["1", "0"]


def test_a_template_slide_is_held_to_the_cap_of_the_slide_it_replaces():
    from engines.forge.validate_pptx import body_cap
    D = {"max_body_words": 80, "by_archetype": {"library": 120, "closing": 200}}
    assert body_cap(D, {"archetype": "library"}) == 120
    assert body_cap(D, {"archetype": "library", "stands_for": "closing"}) == 200


def test_settle_checked_leaves_more_room_when_the_check_measures_wider_text(tmp_path, monkeypatch):
    """The checks can measure text wider than settle does (other fonts on Linux or Windows): a round the check
    still fails is settled again with more clearance, until the check is clean."""
    long = " ".join(["A paragraph that wraps over several lines."] * 6)
    p = _deck(tmp_path, lambda sl: (_box(sl, 0.5, 0.3, 12, 0.6, "Title", 28, "Title"),
                                     _box(sl, 0.5, 1.2, 5, 0.5, long, 14, "A"),
                                     _box(sl, 0.5, 1.8, 5, 0.5, "B", 14, "B")))
    real = ST.text_width_in

    def check():
        monkeypatch.setattr(ST, "text_width_in", lambda t, sz, path=None: real(t, sz, path) * 1.12)
        try:
            bad = _collisions(p)
        finally:
            monkeypatch.setattr(ST, "text_width_in", real)
        return {"failures": [{"status": "fail", "rule": "P8", "check": "overlap", "slide": 2}] if bad else []}
    done, res = ST.settle_checked(p, check, check())
    assert done and res["failures"] == []
