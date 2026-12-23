"""Deck defects seen on a real IC run: sentences with holes, mixed-unit and mixed-period charts, invented chart
values, empty bars, titles that repeat themselves, a marker label that says its number twice."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from engines.forge.build import chart_checks, chart_fact_checks, prose_checks  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402
from engines.forge.render import drop_gap_sentences, normalize, tidy_prose  # noqa: E402


def test_a_sentence_with_a_gap_goes_whole():
    gaps = []
    t = drop_gap_sentences("Applied Digital is excluded: market value of **~$5.5B** (Oct 2026) but [GAP: EV]. "
                           "Nebius trades at 8.9x.", gaps)
    assert t == "Nebius trades at 8.9x." and gaps == ["EV"]
    assert tidy_prose("The exact ownership gap is unconfirmed:.") == "The exact ownership gap is unconfirmed."
    assert tidy_prose("can achieve the **** scenario") == "can achieve the scenario"


def test_normalize_drops_bullets_that_were_only_a_gap_and_names_gaps_in_footnotes():
    s = normalize({"archetype": "argument_only", "title": "T", "bullets": [{"text": "[GAP: EPS year 1]"},
                                                                          {"text": "Kept."}],
                   "footnotes": ["DCF value is a [GAP: DCF] pending the model."]})
    assert [b["text"] for b in s["bullets"]] == ["Kept."]
    assert "[GAP" not in s["footnotes"][0] and "not available in the sources" in s["footnotes"][0]


def _bar(cats, vals, unit="$", kind="bar"):
    return {"archetype": "bar_takeaway", "title": "t",
            "chart": {"kind": kind, "categories": cats, "series": [{"name": "v", "values": vals}], "unit": unit}}


def test_chart_checks_catch_percent_with_dollars_quarter_with_year_and_empty_bars():
    msgs = chart_checks([_bar(["Offer price", "Unaffected price", "Premium (%)"], [65.37, 48.42, 35])])[1]
    assert any("percentage" in m for m in msgs)
    msgs = chart_checks([_bar(["Q2 2026", "Q3 2026", "FY2026E"], [2.58, 3.66, 13.15], "$B", "column")])[1]
    assert any("quarterly and annual" in m for m in msgs)
    msgs = chart_checks([_bar(["Standalone", "Year 1", "Year 2"], [2.46, None, None], "$", "column")])[1]
    assert any("no value for Year 1" in m for m in msgs)
    assert chart_checks([_bar(["Q1 2026", "Q2 2026", "Q3 2026"], [1.9, 2.58, 3.66], "$B", "column")]) == {}


def test_chart_values_must_be_in_the_facts():
    facts = [{"id": "F1", "text": "Revenue Q2 2026 $2.58B, Q3 2026 $3.66B; FY2026 guidance $13.0-13.3B"},
             {"id": "F2", "text": "Unaffected price $48.42; offer $65.37"}]
    rules = load_rules()
    ok = _bar(["Q2 2026", "Q3 2026", "FY2026 (mid)"], [2.58, 3.66, 13.15], "$B", "column")
    assert chart_fact_checks([ok], facts, rules) == {}
    ff = {"archetype": "football_field", "title": "t", "chart": {"kind": "range", "categories": ["Comps", "DCF"],
          "series": [{"name": "Low", "values": [50, 52]}, {"name": "High", "values": [65.37, 75]}], "unit": "$"}}
    msgs = chart_fact_checks([ff], facts, rules)[1]
    assert "50" in msgs[0] and "52" in msgs[0] and "75" in msgs[0] and "65.37" not in msgs[0]


def test_prose_checks_flag_a_title_that_repeats_itself():
    s = {"archetype": "argument_only", "title": "A DCF frames the offer, but value hinges on conversion and the "
         "value hinges on GW conversion", "bullets": [{"text": "Fine sentence."}]}
    msgs = prose_checks([s])[1]
    assert any("repeats itself" in m for m in msgs)
    assert prose_checks([{"archetype": "argument_only", "title": "Clean title with a 35% premium",
                          "bullets": [{"text": "**Bold** and done."}]}]) == {}


def test_calcs_are_recomputed_from_the_cited_facts():
    from engines.forge.build import number_checks, verify_calcs
    facts = [{"id": "F33", "text": "Offer premium 35% to the unaffected $48.42"},
             {"id": "F11", "text": "Backlog ~$132.5B at 30 Sep 2026 (from ~$104.2B at 30 Jun)"}]
    rules = load_rules()
    s = {"archetype": "argument_only", "title": "Offer at $65.37 and backlog up $28.3B", "title_prov": ["C1", "C2"],
         "calcs": [{"id": "C1", "value": "$65.37", "formula": "48.42 * (1 + 0.35)", "from": ["F33"]},
                   {"id": "C2", "value": "$28.3B", "formula": "132.5 - 104.2", "from": ["F11"]},
                   {"id": "C3", "value": "$70", "formula": "48.42 * 1.45", "from": ["F33"]},
                   {"id": "C4", "value": "$60", "formula": "48.42 * (1 + 0.35)", "from": ["F33"]}],
         "bullets": [{"text": "Offer **$65.37**.", "prov": ["C1"]}]}
    ok, bad = verify_calcs([s], facts, rules)
    assert [f["id"] for f in ok[1]] == ["S1C1", "S1C2"]
    assert s["title_prov"] == ["S1C1", "S1C2"] and s["bullets"][0]["prov"] == ["S1C1"]
    assert any("1.45 not in the cited facts" in m for m in bad[1]) and any("not $60" in m for m in bad[1])
    assert number_checks([s], facts + ok[1], rules) == {}
    assert number_checks([s], facts, rules)                      # without the ledger the derived numbers fail


def test_football_field_needs_methods_and_per_share_units():
    facts = [{"id": "F1", "text": "Precedent deal values $4.9B (AMD/ZT) to ~$20B (NVIDIA/Groq)"}]
    ff = {"archetype": "football_field", "title": "t", "subtitle": "Implied equity value per share, $ per share",
          "chart": {"categories": ["Precedent transactions"], "series": [{"name": "Low", "values": [4.9]},
                                                                         {"name": "High", "values": [20.0]}], "unit": "$"}}
    assert any("football field with 1 method" in m for m in chart_checks([ff])[1])
    assert any("per share" in m for m in chart_fact_checks([ff], facts, load_rules())[1])


def test_density_never_cuts_a_bullet_to_a_lead_in_phrase():
    from engines.forge.density import headline
    h = headline("On EV per live GW, CoreWeave and IREN both sit at ~$90B per GW, so financing, not asset quality, "
                 "explains the lower revenue multiple", 14)
    assert h != "On EV per live GW"
    assert headline("Backlog rose 27% to $132.5B in one quarter, driven by two hyperscaler contracts and a sovereign "
                    "deal in Europe", 12) == "Backlog rose 27% to $132.5B in one quarter"


def test_fallback_keeps_the_title_whole_and_moves_the_right_title_into_the_text():
    from engines.forge.render import fallback
    s = fallback({"archetype": "exhibit_argument", "title": "Year 1 dilutes EPS", "title_right":
                  "synergy timing drives EPS", "chart": {"kind": "column", "categories": ["A"],
                                                         "series": [{"name": "x", "values": [2.46]}]},
                  "blocks": [{"text": "Body."}]})
    assert s["title"] == "Year 1 dilutes EPS" and s["intro"].startswith("**Synergy timing drives EPS**")


def test_variety_sends_back_look_alike_pages_and_text_led_neighbours_alternate(tmp_path):
    """'All the slides look the exact same': neighbours with one layout, or a deck mostly of words, go back to the
    writer; two text-led slides in a row are drawn in different forms (columns, then rows)."""
    from pptx import Presentation
    from engines.forge.build import variety_checks
    from engines.forge.render import render
    arg = lambda t: {"archetype": "argument_only", "title": t, "blocks": [  # noqa: E731
        {"text": "**Debt** is rising", "bullets": [{"text": "Debt nears $47B"}]},
        {"text": "**Revenue** is growing", "bullets": [{"text": "Revenue grew 168%"}]},
        {"text": "**Risk** is regulatory", "bullets": [{"text": "Antitrust review is likely"}]}]}
    deck = [{"archetype": "cover", "title": "Deck"}, arg("Debt rises as revenue grows"), arg("Risks are regulatory"),
            arg("The board should act now"), {"archetype": "closing", "title": "Next steps", "steps": []}]
    v = variety_checks(deck)
    assert 3 in v and 4 in v and any("same layout" in m for m in v[3])
    assert not any("same layout" in m for m in v.get(2, []))         # the first of a run is not a repeat
    assert any("show a chart" in m for m in v[2])                    # no content slide plots a fact: half must
    out = tmp_path / "v.pptx"
    render(deck[1:3], str(out), carry=False, density="balanced")
    tops = []
    for sl in Presentation(str(out)).slides:
        ys = sorted({round(sh.top / 914400, 1) for sh in sl.shapes if sh.name.startswith("ov_Icon_")})
        tops.append(len(ys))
    assert tops[0] == 1 and tops[1] > 1           # columns (icons on one line), then rows (icons stacked)


def test_libreoffice_draws_segoe_ui_with_the_bundled_selawik(tmp_path):
    """Without Segoe UI installed, LibreOffice fell back to a wider face and the render check flagged overflows
    PowerPoint never shows; the throwaway profile now carries Selawik and a substitution for Segoe UI."""
    import re as _re
    import pytest as _pt
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from engines.forge.common import find_soffice, soffice_convert
    if not find_soffice():
        _pt.skip("LibreOffice not installed")
    p = Presentation()
    tb = p.slides.add_slide(p.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    r = tb.text_frame.paragraphs[0].add_run()
    r.text, r.font.name, r.font.size = "Segoe UI text", "Segoe UI", Pt(28)
    p.save(tmp_path / "t.pptx")
    pdf = soffice_convert(str(tmp_path / "t.pptx"), "pdf", str(tmp_path))
    fonts = set(_re.findall(rb"/BaseFont\s*/([A-Za-z+\-]+)", pdf.read_bytes()))
    from engines.forge.common import windows_font_file
    if windows_font_file("Segoe UI"):                  # Windows carries Segoe UI: it is drawn as PowerPoint draws it
        assert any(b"SegoeUI" in f for f in fonts), fonts
    else:
        assert any(b"Selawik" in f for f in fonts), fonts


def test_options_let_a_recommendation_be_sized_without_inventing_facts():
    """Reviewers kept failing decks that 'never size anything': a buyback size is a choice, not a fact. Options are
    declared, labelled, and usable in calcs with the facts."""
    from engines.forge.build import number_checks, verify_calcs
    facts = [{"id": "F5", "text": "Cash and cash equivalents $20.21B at 2026-08-30"}]
    rules = load_rules()
    s = {"archetype": "argument_only", "title": "A $5B buyback leaves $15.21B of cash", "title_prov": ["O1", "C1"],
         "options": [{"id": "O1", "value": "$5B", "label": "buyback size proposed"}],
         "calcs": [{"id": "C1", "value": "$15.21B", "formula": "20.21 - 5", "from": ["F5", "O1"]}],
         "bullets": [{"text": "Option: a **$5B** buyback leaves **$15.21B** of cash.", "prov": ["O1", "C1"]}]}
    ok, bad = verify_calcs([s], facts, rules)
    assert not bad and [f["id"] for f in ok[1]] == ["S1O1", "S1C1"] and ok[1][0]["option"]
    assert number_checks([s], facts + ok[1], rules) == {}
    s2 = {"archetype": "argument_only", "title": "t", "calcs": [{"id": "C1", "value": "$15.21B",
          "formula": "20.21 - 5", "from": ["F5"]}]}
    assert verify_calcs([s2], facts, rules)[1]          # without the declared option, 5 is an invented number


def test_prose_checks_flag_internal_ids_in_visible_text():
    from engines.forge.build import prose_checks
    s = {"archetype": "executive_summary", "title": "Return $8B to owners",
         "items": [{"lead": "The size is a board choice (options S201, S2O1)", "text": "Cash covers it (F5)"}]}
    got = " ".join(prose_checks([s]).get(1, []))
    assert "S2O1" in got and "F5" in got and "internal reference" in got
    ok = {"archetype": "executive_summary", "title": "Return $8B to owners", "items": [{"lead": "FY2026 cash of $20B"}]}
    assert not prose_checks([ok])


def test_tie_checks_flag_one_rate_with_two_values_across_slides():
    from engines.forge.build import tie_checks
    s2 = {"archetype": "executive_summary", "title": "Growth wins: 22.2% return on capital beats a 1.9% buyback yield",
          "items": [{"lead": "Reinvestment earns 22.2% after-tax return on capital"}]}
    s3 = {"archetype": "grid", "title": "Reinvestment returns 21.8% return on capital against 1.9% buyback yield"}
    got = tie_checks([{"archetype": "cover", "title": "x"}, s2, s3])
    assert list(got) == [3] and "21.8%" in got[3][0] and "slide 2" in got[3][0]
    same = {"archetype": "grid", "title": "Reinvestment earns 22% return on capital"}       # coarser, same value
    assert tie_checks([s2, same]) == {}
    other = {"archetype": "grid", "title": "Cash yield of 5.15% beats the 1.9% buyback yield"}
    assert tie_checks([s2, other]) == {}


def test_p21_language_lint_flags_machine_written_words(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    from engines.forge.common import load_rules
    from engines.forge.validate_pptx import validate
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "We leverage synergies to unlock growth — a game-changer!"
    tb = s.shapes.add_textbox(Inches(1), Inches(2), Inches(6), Inches(1))
    tb.text_frame.text = "REVENUE GROWTH ACCELERATES SHARPLY in 2025; EBITDA margin holds at 21%."
    prs.save(tmp_path / "x.pptx")
    got = {(f["rule"], f["check"]) for f in validate(str(tmp_path / "x.pptx"), load_rules(), render=False)["failures"]}
    assert {("P21", "banned_phrase"), ("P21", "em_dash"), ("P21", "exclamation"), ("P21", "all_caps")} <= got


def test_arabic_slides_read_right_to_left_and_mirror(tmp_path, monkeypatch):
    from pptx import Presentation
    from engines.forge.common import is_rtl, text_width_in
    from engines.forge.render import render
    monkeypatch.setenv("MH_LIBRARY_PARTS", "0")            # the native parts are what mirror (library parts skip RTL)
    assert is_rtl("ارتفعت الإيرادات بنسبة 31% في 2025") and not is_rtl("Revenue grew 31% in 2025")
    assert 1.5 < text_width_in("ارتفعت الإيرادات بنسبة 31% في 2025", 14, None) < 4.5       # shaped, measured
    sl = [{"id": "S1", "node": "1.1", "archetype": "grid", "title": "ثلاث أولويات للإدارة في 2026 لدعم النمو",
           "title_prov": ["F1"], "parts": [{"type": "process", "heading": "الخطوات", "steps": [
               {"title": "توسيع الطاقة", "text": "إضافة 200 سرير"}, {"title": "خفض النفقات", "text": "400 مليون جنيه"},
               {"title": "رفع الهامش", "text": "تحسين الهامش"}]}], "source": {"text": "عرض المستثمرين 2025", "prov": ["F1"]}},
          {"id": "S2", "node": "1.2", "archetype": "grid", "title": "Three priorities for 2026 support growth",
           "title_prov": ["F1"], "parts": [{"type": "process", "heading": "Steps", "steps": [
               {"title": "Add capacity", "text": "200 beds"}, {"title": "Cut capex", "text": "EGP 400m"},
               {"title": "Lift margin", "text": "EBITDA margin"}]}], "source": {"text": "Investor deck 2025", "prov": ["F1"]}}]
    # three short steps stand as rows; two stand side by side, where the order of the columns shows
    two = dict(sl[0], id="S3", node="1.3", title="أولويتان للإدارة في 2026 لدعم النمو",
               parts=[dict(sl[0]["parts"][0], steps=sl[0]["parts"][0]["steps"][:2])])
    render(sl + [two], str(tmp_path / "ar.pptx"), carry=False, density="balanced")
    prs = Presentation(str(tmp_path / "ar.pptx"))
    ar, en, ar_two = prs.slides[0], prs.slides[1], prs.slides[2]
    assert 'rtl="1"' in ar._element.xml and 'lang="ar-SA"' in ar._element.xml and "المصدر: " in ar._element.xml
    assert 'rtl="1"' not in en._element.xml

    def step_x(slide, word):
        return next(sh.left for sh in slide.shapes if sh.has_text_frame and word in sh.text_frame.text)
    assert step_x(ar_two, "توسيع الطاقة") > step_x(ar_two, "خفض النفقات")          # step 1 on the right
    assert step_x(ar, "توسيع الطاقة") > step_x(ar, "إضافة 200 سرير")      # in a row, the name right of its words
    assert step_x(en, "Add capacity") < step_x(en, "Lift margin")
    assert 'prst="chevron"' not in ar._element.xml          # no chevron band by default (owner review)
    monkeypatch.setenv("MH_TILES", "1")                     # with chevrons on, they point right to left
    render(sl + [two], str(tmp_path / "ar2.pptx"), carry=False, density="balanced")
    assert 'flipH="1"' in Presentation(str(tmp_path / "ar2.pptx")).slides[2]._element.xml


def test_tie_checks_flag_one_per_share_amount_with_two_values():
    from engines.forge.build import tie_checks
    cover = {"archetype": "cover", "title": "Ratify the $30 per share special dividend and the $4B buyback"}
    body = {"archetype": "grid", "title": "Cash covers growth after the payout",
            "items": [{"lead": "The company pays $2.26 per share on 443.1M shares, about $1.0B"}]}
    price = {"archetype": "grid", "title": "At $1,106.21 a share the buyback retires 3.6M shares"}
    got = tie_checks([cover, body, price])
    assert list(got) == [2] and "$2.26" in got[2][0] and "$30" in got[2][0]


def test_a_bridge_with_a_subtotal_is_drawn_as_a_waterfall(tmp_path):
    from pptx import Presentation
    from engines.forge.render import _wf_totals, render
    vals = [15.82, -6.43, 9.38, -7.5, -0.85, 1.03]               # OCF, capex, FCF (subtotal), uses, remaining
    tot, run = _wf_totals(vals)
    assert tot == {0, 2, 5} and abs(run - 1.03) < 0.02
    s = {"archetype": "waterfall_bridge", "title": "Free cash flow of $9.38B covers the $7.50B expansion",
         "chart": {"kind": "waterfall", "categories": ["Operating cash flow", "Capex", "Free cash flow",
                                                       "Expansion", "Buybacks", "Remaining"],
                   "series": [{"name": "Cash flow", "values": vals}], "unit": "$B", "decimals": 2},
         "takeaway": {"text": "Free cash flow covers the expansion 1.25x"}, "source": {"text": "Company 10-K"}}
    r = render([s], str(tmp_path / "w.pptx"), carry=False, density="balanced")
    assert r["errors"] == []
    sl = Presentation(str(tmp_path / "w.pptx")).slides[0]
    assert any(sh.has_chart for sh in sl.shapes)                   # a chart, not a list of figures
    bad = [15.82, -6.43, 9.0, -7.5, -0.85, 1.03]                   # 9.0 is neither a step nor the subtotal: no tie
    from engines.forge.render import chart_problems
    assert any("does not add up" in m for m in chart_problems(dict(s["chart"], series=[{"name": "x", "values": bad}])))


def test_stat_values_put_the_currency_first_for_dollar_billions():
    from engines.forge.render import stat_stack
    c = {"kind": "bar", "categories": ["Operating cash flow", "Capex", "Free cash flow"],
         "series": [{"name": "Cash flow", "values": [15.82, -6.43, 9.38]}], "unit": "$B", "decimals": 2}
    assert [i["value"] for i in stat_stack(c)["items"]] == ["$15.82B", "-$6.43B", "$9.38B"]


def test_percent_calc_accepts_formula_with_or_without_x100():
    """'8*1000/1106.21/443.1*100' = 1.632 shown as 1.63% is right; so is the same formula without the *100."""
    from engines.forge.build import verify_calcs
    from engines.forge.common import load_rules
    facts = [{"id": "F1", "text": "Shares outstanding 443.1 million"}, {"id": "F2", "text": "Share price $1,106.21"},
             {"id": "F3", "text": "Proposed buyback $8B, i.e. 8 billion or 1000 million per billion"}]
    for formula in ("8 * 1000 / 1106.21 / 443.1 * 100", "8 * 1000 / 1106.21 / 443.1"):
        slides = [{"calcs": [{"id": "C1", "formula": formula, "value": "1.63%", "from": ["F1", "F2", "F3"]}]}]
        ok, bad = verify_calcs(slides, facts, load_rules())
        assert not bad and ok, (formula, bad)


def test_consistency_check_sends_a_conflict_to_the_later_slide():
    """The cheap model's conflict list becomes a [tie] failure on every slide after the first one it names."""
    import json as _j
    from engines.forge import build as B
    B._CONSISTENCY_CACHE.clear()

    class Stub:
        def chat(self, **kw):
            assert "figures that disagree" in kw["messages"][0]["content"]
            assert "chart Yield" in kw["messages"][1]["content"]
            return {"choices": [{"message": {"content": _j.dumps({"conflicts": [
                {"slides": [2, 4], "quantity": "buyback earnings yield", "values": ["1.9%", "2.2%"],
                 "fix": "1.88% ($20.76 EPS / $1,106.21 price), shown as 1.9%"}]})}}]}
    slides = [{"archetype": "cover", "title": "Board briefing"},
              {"archetype": "argument_only", "title": "A buyback earns 1.9% at today's price"},
              {"archetype": "bar_takeaway", "title": "Growth earns more",
               "chart": {"kind": "bar", "categories": ["Buyback"], "series": [{"name": "Yield", "values": [2.2]}]}},
              {"archetype": "argument_only", "title": "The buyback yields 2.2%"}]
    out = B.consistency_checks(slides, Stub(), ["m"])
    assert list(out) == [4] and "use one value" in out[4][0]
    assert B.consistency_checks(slides, None, ["m"]) == {}


def test_unify_figures_replaces_the_losing_value_in_text_only():
    """$6.92B on slide 3 becomes the $6.93B the rest of the deck uses; chart data and notes are left alone."""
    import json as _j
    from engines.forge import build as B
    B._CONSISTENCY_CACHE.clear()

    class Stub:
        def chat(self, **kw):
            return {"choices": [{"message": {"content": _j.dumps({"conflicts": [
                {"slides": [2, 3], "quantity": "free cash flow after dividends", "values": ["$6.93B", "$6.92B"],
                 "use": "$6.93B", "fix": "$9.38B - $2.45B"}]})}}]}
    slides = [{"archetype": "cover", "title": "Board briefing"},
              {"archetype": "argument_only", "title": "Free cash flow after dividends is $6.93B"},
              {"archetype": "argument_only", "title": "Cash left is $6.92B, not $16.92B", "notes": "was $6.92B",
               "chart": {"kind": "bar", "categories": ["a"], "series": [{"name": "s", "values": [6.92]}]}}]
    done = B.unify_figures(slides, Stub(), ["m"])
    assert done == ["slide 3: $6.92B -> $6.93B"]
    assert slides[2]["title"] == "Cash left is $6.93B, not $16.92B" and slides[2]["notes"] == "was $6.92B"
    assert slides[2]["chart"]["series"][0]["values"] == [6.92]


def test_executive_summary_shows_its_sizing_figures(tmp_path, monkeypatch):
    from engines.forge import render as _R
    monkeypatch.setitem(_R.SUMMARY_PANEL, "on", False)   # the classic summary layout (the fallback)
    """metrics on the executive summary render as a figures panel beside the points, sourced like any number."""
    from engines.forge.render import render
    from pptx import Presentation
    s = {"archetype": "executive_summary", "title": "Approve the $13.3B special dividend",
         "points": [{"lead": "The dividend is funded", "bullets": ["Cash falls to $6.9B"], "prov": ["F1"]},
                    {"lead": "The buyback waits", "bullets": ["It earns 1.88%"], "prov": ["F1"]}],
         "metrics": [{"value": "$13.3B", "label": "special dividend", "prov": ["F1"]},
                     {"value": "$4B", "label": "buyback authorisation", "prov": ["F1"]}]}
    out = tmp_path / "es.pptx"
    r = render([s], str(out), carry=False, density="balanced")
    names = [sh.name for sh in Presentation(str(out)).slides[0].shapes]
    assert "ov_MetricsPanel" in names and "role_numeral_Metric2" in names
    import json as _j
    prov = _j.loads(open(r["provenance"]).read())["slides"]["1"]
    assert any(p["text"] == "$13.3B" for p in prov)


def test_footnotes_given_as_objects_still_render(tmp_path):
    """A writer that returns footnotes as {"text", "prov"} must not blank the page (it crashed the grid and its
    fallback, leaving a title over an empty body)."""
    from engines.forge.render import render
    s = {"archetype": "grid", "title": "Cash earns more than a buyback at today's price", "layout": "main_side",
         "parts": [{"type": "chart", "heading": "Yield, %", "chart": {"kind": "bar", "categories": ["Cash", "Buyback"],
                    "series": [{"name": "Yield", "values": [3.1, 1.88]}], "unit": "%", "decimals": 2}},
                   {"type": "stats", "items": [{"value": "22.2%", "label": "return on capital"}]}],
         "footnotes": [{"text": "Treasury yield after tax at 24.7%.", "prov": ["F1"]}]}
    r = render([s], str(tmp_path / "g.pptx"), carry=False, density="balanced")
    assert not [e for e in r["errors"] if "malformed" in e or "failed" in e], r["errors"]


def test_capital_allocation_brief_gets_its_playbook():
    """A brief about returning cash gets the capital-allocation playbook in every writer prompt; others do not."""
    from engines.forge.playbooks import playbook_for
    pb = playbook_for("Should Costco's board return more cash (buybacks or a special dividend)?")
    assert "authorization is a ceiling" in pb and "sources-and-uses" in pb
    assert playbook_for("Market entry strategy for a coffee chain in Egypt") == ""


def test_playbook_check_rejects_earnings_yield_against_cash():
    from engines.forge.playbooks import playbook_checks
    brief = "Should the board return more cash through buybacks?"
    slides = [{"archetype": "cover", "title": "Board briefing"},
              {"archetype": "argument_only", "title": "A buyback earns 1.88%, below the 4.12% T-bill"},
              {"archetype": "argument_only", "title": "At $1,106 the shares trade above our $900-1,000 DCF range"}]
    out = playbook_checks(slides, brief)
    assert list(out) == [2] and "intrinsic value" in out[2][0]
    assert playbook_checks(slides, "Market entry in Egypt") == {}


def test_arithmetic_in_prose_must_add_up():
    from engines.forge.build import arith_checks
    sl = [{"archetype": "argument_only", "title": "Operating cash flow of $15.82B funds $7.5B capex and leaves $6B"},
          {"archetype": "argument_only", "title": "$20.21B cash less the $13.3B dividend leaves $6.91B"},
          {"archetype": "argument_only", "title": "$20.21B less the $8.00B return leaves $12.2B"}]
    out = arith_checks(sl)
    assert list(out) == [1] and "$8.32B" in out[1][0]


def test_option_table_rows_imply_one_share_price():
    from engines.forge.build import table_checks
    good = {"archetype": "table_focus", "table": {"columns": ["Option", "Amount", "Shares retired"],
            "rows": [["Buyback A", "$3.0B", "2.7M"], ["Buyback B", {"lead": "$4.0B"}, {"lead": "3.6M"}]]}}
    bad = {"archetype": "table_focus", "table": {"columns": ["Option", "Amount", "Shares retired"],
           "rows": [["Buyback A", "$3.0B", "2.7M"], ["Buyback B", "$4.0B", "3.6M"], ["Buyback C", "$5.0B", "3.0M"]]}}
    assert table_checks([good]) == {}
    out = table_checks([bad])
    assert list(out) == [1] and "4.50M shares" in out[1][0]


def test_cover_shows_its_headline_figures(tmp_path):
    from engines.forge.render import render
    from pptx import Presentation
    s = {"archetype": "cover", "title": "Fund the growth, then return cash", "subtitle": "Board decision",
         "metrics": [{"value": "$13.3B", "label": "special dividend", "prov": ["F1"]},
                     {"value": "$4.0B", "label": "buyback authorisation", "prov": ["F1"]}]}
    render([s], str(tmp_path / "c.pptx"), carry=False)
    names = [sh.name for sh in Presentation(str(tmp_path / "c.pptx")).slides[0].shapes]
    assert "role_numeral_CoverMetric2" in names


def test_windows_uses_its_own_segoe_ui_only_when_selawik_cannot_be_installed(tmp_path, monkeypatch):
    """On Windows LibreOffice did not load the profile's Selawik and drew Segoe UI as DejaVu Sans, so every deck
    "overflowed" in the render check. The app installs Selawik for the session; if Windows refuses, Segoe UI is both
    drawn and measured, so the two still agree."""
    from engines import forge
    from engines.forge import common as C
    fonts = tmp_path / "Windows" / "Fonts"
    fonts.mkdir(parents=True)
    for n in ("segoeui.ttf", "segoeuib.ttf"):
        (fonts / n).write_bytes(b"x")
    monkeypatch.setenv("WINDIR", str(tmp_path / "Windows"))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(C, "_on_windows", lambda: True)
    monkeypatch.setattr(C, "_install_selawik_for_session", lambda: False)
    assert C.windows_font_file("Segoe UI") == str(fonts / "segoeui.ttf")
    assert C.windows_font_file("Segoe UI", bold=True) == str(fonts / "segoeuib.ttf")
    assert C.windows_font_file("Segoe UI Semibold") is None and C.windows_font_file("Arial") is None
    assert C.font_substitutes() == {"Segoe UI Semibold": "Selawik"}   # only what the computer lacks is replaced
    C.font_file.cache_clear()
    assert C.font_file("Segoe UI")[0] == str(fonts / "segoeui.ttf") and C.font_file("Segoe UI")[1]
    prof = tmp_path / "prof"
    monkeypatch.setattr(C.shutil, "copy2", lambda a, b: None)
    C._profile_fonts(prof)
    xcu = (prof / "user" / "registrymodifications.xcu").read_text(encoding="utf-8")
    assert "Segoe UI Semibold" in xcu and "<value>Segoe UI</value>" not in xcu
    monkeypatch.setattr(C, "_on_windows", lambda: False)
    C.font_file.cache_clear()
    assert C.windows_font_file("Segoe UI") is None and set(C.font_substitutes()) == set(C.FONT_SUBSTITUTES)
    assert "selawik" in C.font_file("Segoe UI")[0].lower()
    C.font_file.cache_clear()


def test_windows_measures_and_draws_with_the_installed_selawik(monkeypatch):
    """With Selawik installed for the session, Windows measures Segoe UI as Selawik like every other computer and
    LibreOffice's substitution table keeps Segoe UI -> Selawik, so a deck fits the same way on every system."""
    from engines.forge import common as C
    monkeypatch.setattr(C, "_on_windows", lambda: True)
    monkeypatch.setattr(C, "_install_selawik_for_session", lambda: True)
    C.font_file.cache_clear()
    try:
        assert C.windows_font_file("Segoe UI") is None
        assert set(C.font_substitutes()) == set(C.FONT_SUBSTITUTES)
        assert Path(C.font_file("Segoe UI")[0]).name == "Selawik-Regular.ttf"
        assert Path(C.font_file("Segoe UI", True)[0]).name == "Selawik-Bold.ttf"
    finally:
        C.font_file.cache_clear()


def test_selawik_install_is_a_quiet_no_op_without_the_windows_api(monkeypatch):
    from engines.forge import common as C
    monkeypatch.setattr(C, "_SELAWIK_TRIED", [])
    monkeypatch.setattr(C, "_SELAWIK_SESSION", [])
    import ctypes
    monkeypatch.delattr(ctypes, "windll", raising=False)            # on Windows too: as if the API were missing
    assert C._install_selawik_for_session() is False


def test_a_doubled_currency_sign_and_mm_are_cleaned_on_the_page():
    s = normalize({"archetype": "argument_only", "title": "Guide of $$88MM to $$97MM",
                   "bullets": [{"text": "EBITDA of $$1,200MM; MMR stays", "prov": ["$$F1"]}]})
    assert s["title"] == "Guide of $88M to $97M"
    assert s["bullets"][0]["text"] == "EBITDA of $1,200M; MMR stays"
    assert s["bullets"][0]["prov"] == ["$$F1"]                # provenance is never rewritten


def test_a_figure_held_by_exactly_one_fact_is_cited_to_it():
    from engines.forge.build import auto_prov, number_checks
    rules = load_rules()
    facts = [{"id": "F1", "text": "Revenue was $4.2B in 2025."},
             {"id": "F2", "text": "Gross margin was 31% in 2025."},
             {"id": "F3", "text": "Net margin was 12%."}, {"id": "F4", "text": "The net margin target is 12%."}]
    s = {"archetype": "argument_only", "title": "Margin of 31% leads peers",
         "bullets": [{"text": "Revenue reached $4.2B", "prov": ["F2"]},
                     {"text": "Net margin was 12% and 3 plants run"}]}
    log = auto_prov([s], facts, rules)
    assert s["title_prov"] == ["F2"]
    assert s["bullets"][0]["prov"] == ["F2", "F1"]
    assert "prov" not in s["bullets"][1]                     # 12% is in two net-margin facts: the writer chooses
    assert len(log) == 2
    left = number_checks([s], facts, rules)
    assert left and all("12%" in m or "3" in m for m in left[1])


def test_the_ask_above_the_facts_heading_is_a_fact_the_slides_can_cite():
    from engines.forge.build import facts_from_brief, number_checks
    brief = ("# Banking pitch\n\nAudience: the board.\nDecision: set the price guide at $1.1B to $1.3B.\n"
             "Format: 12 slides, density balanced.\n\n## Facts\n\nF1: Revenue was $228M in 2025.\n")
    facts = facts_from_brief(brief, user_words=None)
    assert [f["id"] for f in facts] == ["F1", "F2"]          # the listed facts keep their numbers
    assert facts[1]["text"].startswith("Decision:") and facts[1]["kind"] == "request"
    s = {"archetype": "argument_only", "title": "Set the guide at $1.1B to $1.3B", "title_prov": ["F2"]}
    assert number_checks([s], facts, load_rules()) == {}
    assert facts_from_brief(brief, user_words="make a deck")[1].get("agent_asserted")   # not the user's words


def test_an_executive_summary_lead_keeps_its_points_sources(tmp_path):
    import json as _j
    from engines.forge.render import render
    s = {"archetype": "executive_summary", "title": "MAM is worth selling now",
         "points": [{"lead": "MAM is a $64B manager with $82M of EBITDA", "prov": ["F1", "F9"],
                     "bullets": [{"text": "AUM grew every year", "prov": ["F1"]}]},
                    {"lead": "Four bidders are interested", "bullets": ["Two are global managers"]}]}
    r = render([s], str(tmp_path / "x.pptx"))
    tracked = {e["text"] for e in _j.loads(open(r["provenance"]).read())["slides"]["1"]}
    assert {"$64B", "$82M"} <= tracked


def test_a_figure_is_cited_only_to_a_fact_about_the_same_thing():
    from engines.forge.build import auto_prov
    facts = [{"id": "F1", "text": "Net flows 2025: wealth platform +$1.1B."},
             {"id": "F2", "text": "AUM reached $64B in 2025."}]
    s = {"archetype": "argument_only", "title": "T",
         "metrics": [{"value": "$1.1B", "label": "Price guide, low end"}, {"value": "$64B", "label": "AUM 2025"}],
         "table": {"columns": ["Case", "AUM ($B)"], "rows": [["Plan", "$64B"]]}}
    auto_prov([s], facts, load_rules())
    assert "prov" not in s["metrics"][0]                      # the same number about something else is no source
    assert s["metrics"][1]["prov"] == ["F2"]
    assert s["table"]["prov"] == ["F2"]                        # a table's cells are tracked under the table's prov


def test_descriptors_that_only_restate_their_bars_are_not_drawn():
    from engines.forge.render import _echoes
    assert _echoes("2021: $41B", "2021", 41) and _echoes("$64B", "2025", 64)
    assert not _echoes("10.2x listed-peer median", "Trading comparables", 1050)
    assert not _echoes("+12%", "2025", 64) and not _echoes("2025: $70B", "2025", 64)


def test_internal_keys_never_cost_a_slide_its_bullets():
    from engines.forge import density as D
    bl = [{"text": f"Point {i} is a complete short sentence of evidence"} for i in range(3)]
    s = normalize({"archetype": "table_focus", "title": "T", "table": {"columns": ["A", "B"], "rows": [["x", "1"]]},
                   "bullets": bl, "_qa": ["[P13] " + "word " * 120]})
    assert len(D.condense(s, "balanced")["bullets"]) == 3


def test_a_stray_stats_block_is_drawn_or_noted_never_lost():
    st = {"items": [{"value": "$0.14", "label": "Dividend per share"}]}
    s = normalize({"archetype": "table_focus", "title": "T", "table": {"columns": ["A"], "rows": [["x"]]}, "stats": st})
    assert "stats" not in s and "$0.14" in s.get("notes", "")
    g = normalize({"archetype": "grid", "title": "T", "parts": [{"type": "text", "bullets": ["a"]}], "stats": st})
    assert g["parts"][-1]["type"] == "stats"
    e = normalize({"archetype": "executive_summary", "title": "T", "points": [{"lead": "x"}], "stats": st})
    assert e["metrics"][0]["value"] == "$0.14"


def test_a_grid_draws_the_bullets_and_takeaway_written_beside_its_parts():
    g = normalize({"archetype": "grid", "title": "T", "parts": [{"type": "chart", "chart": {"kind": "bar"}}],
                   "bullets": [{"text": "New mandates add $14M", "prov": ["F9"]}],
                   "takeaway": {"text": "The plan lifts EBITDA by $15M", "prov": ["F9"]}})
    kinds = [p["type"] for p in g["parts"]]
    assert kinds == ["chart", "text", "callout"] and "bullets" not in g and "takeaway" not in g
    assert g["parts"][1]["prov"] == ["F9"] and g["parts"][2]["text"].startswith("The plan")


def test_a_fact_with_a_declared_unit_matches_the_figure_in_another_scale():
    from engines.forge.build import fact_numbers, number_checks
    f = "F8: Valuation by method (equity value, $M): trading comparables 1,050 to 1,240"
    assert [r for r, _, _ in fact_numbers(f)] == ["$1,050M", "$1,240M"]
    assert [r for r, _, _ in fact_numbers("F9: bridge 2025 to 2026 ($M): EBITDA 82, fees -6")] == \
        ["2025", "2026", "$82M", "-$6M"]
    s = {"archetype": "argument_only", "title": "Equity value of $1.05B to $1.24B", "title_prov": ["F8"]}
    assert number_checks([s], [{"id": "F8", "text": f}], load_rules()) == {}


def test_two_periods_of_one_measure_and_a_flat_series_are_sent_back():
    grid = {"archetype": "grid", "title": "t", "parts": [
        {"type": "chart", "chart": {"kind": "column", "categories": ["2021", "2025"],
                                    "series": [{"name": "Fee rate", "values": [38, 36]}], "unit": "bp"}},
        {"type": "chart", "chart": {"kind": "combo", "categories": ["2023", "2024", "2025"],
                                    "series": [{"name": "EBITDA", "values": [56, 66, 82]},
                                               {"name": "Median multiple", "values": [11.4, 11.4, 11.4]}]}}]}
    msgs = chart_checks([grid])[1]
    assert any("only two periods" in m for m in msgs)
    assert any("Median multiple" in m and "flat line" in m for m in msgs)
    peers = {"archetype": "grid", "title": "t", "parts": [{"type": "chart", "chart": {
        "kind": "bar", "categories": ["MAM", "Peer median"], "series": [{"name": "C/I", "values": [64, 59]}]}}]}
    assert chart_checks([peers]) == {}


def test_render_draws_a_two_period_chart_as_a_stat_and_drops_a_flat_series():
    from engines.forge.render import normalize
    s = {"archetype": "grid", "title": "t", "parts": [
        {"type": "chart", "heading": "Fee rate on AUM", "chart": {
            "kind": "column", "categories": ["2021", "2025"], "series": [{"name": "Fee rate", "values": [38, 36]}],
            "unit": "bp", "decimals": 0, "target": 33, "target_label": "Peer median 33bp", "prov": ["F5"]}},
        {"type": "chart", "chart": {"kind": "combo", "categories": ["2023", "2024", "2025"], "series": [
            {"name": "EBITDA", "values": [56, 66, 82]}, {"name": "x", "values": [11.4, 11.4, 11.4], "kind": "line"}]}}]}
    o = normalize(s)
    st = o["parts"][0]
    assert st["type"] == "stats" and st["heading"] == "Fee rate on AUM"
    assert [i["value"] for i in st["items"]] == ["36bp", "33bp"]
    assert st["items"][0]["delta"] == "−2bp from 38bp in 2021" and st["items"][1]["label"] == "Peer median"
    assert [x["name"] for x in o["parts"][1]["chart"]["series"]] == ["EBITDA"]
    assert o["parts"][1]["chart"]["kind"] == "column"
    assert s["parts"][0]["type"] == "chart"                       # the writer's slide is not changed


def test_a_range_in_two_units_is_written_in_one():
    from engines.forge.render import uncurrency
    assert uncurrency("Sell MAM for $1,106M to $1.3B") == "Sell MAM for $1.1B to $1.3B"
    assert uncurrency("$950M to $1.2B") == "$0.95B to $1.2B"
    assert uncurrency("$40M to $60M") == "$40M to $60M"


def test_a_year_as_a_big_number_is_sent_back():
    s = {"archetype": "grid", "title": "t", "parts": [{"type": "stats", "items": [
        {"value": "$41M", "label": "EBITDA cut"}, {"value": "2027", "label": "Two renewals fall due"},
        {"value": "Month 6", "label": "Signing"}]}]}
    msgs = chart_checks([s])[1]
    assert any("'2027' is a date" in m for m in msgs) and not any("$41M" in m for m in msgs)
    assert any("'Month 6' is a date" in m for m in msgs)


def test_working_fact_ids_never_reach_a_footnote_or_source():
    from engines.forge.render import normalize
    s = normalize({"archetype": "grid", "title": "t", "parts": [],
                   "footnotes": ["Five largest institutional clients are 38% of MAM revenue (F16)."],
                   "source": {"text": "Board pack [F3, F7]"}})
    assert s["footnotes"] == ["Five largest institutional clients are 38% of MAM revenue."]
    assert s["source"]["text"] == "Board pack"


def test_a_short_label_loses_its_full_stop_and_a_heat_grid_stays_a_table():
    from engines.forge.render import normalize, _table_as_chart
    s = {"archetype": "grid", "title": "t", "parts": [{"type": "harvey", "criteria": ["a"], "rows": [
        {"label": "Take-private at $14.20 a share.", "scores": [4]}, {"label": "Acme Inc.", "scores": [1]}]}]}
    assert [r["label"] for r in normalize(s)["parts"][0]["rows"]] == ["Take-private at $14.20 a share", "Acme Inc."]
    t = {"columns": ["Exit", "IRR at 5.0x", "IRR at 6.0x"], "rows": [["7.5x", "15%", "11%"], ["9.5x", "25%", "21%"]]}
    assert _table_as_chart(t) is not None
    assert _table_as_chart(dict(t, heat_grid={"center": "19%"})) is None


def test_the_same_chart_twice_in_a_deck_is_sent_back():
    rev = {"kind": "column", "categories": ["2021", "2022", "2023"], "series": [{"name": "Revenue", "values": [1, 2, 3]}]}
    a = {"archetype": "chart_takeaway", "title": "t", "chart": rev}
    b = {"archetype": "grid", "title": "u", "parts": [{"type": "chart", "chart": dict(rev)}]}
    out = chart_checks([a, b])
    assert 1 not in out and any("repeats the chart on slide 1" in m for m in out[2])


def test_a_share_price_beside_an_ebitda_multiple_is_not_a_multiple_check():
    from engines.forge import sizing as S
    assert S.share_issues("Shares trade at $14.20, or 9.5x EBITDA of $329M.", {}) == []
    assert S.share_issues("The price of $14.20 per share is 0.0x the $329M EBITDA.", {}) == []
    assert S.share_issues("The SAM of $2.0B is 10x the SOM of $100M.", {})


def test_football_field_and_descriptor_figures_carry_their_sources(tmp_path):
    import json
    from engines.forge.render import render
    ff = {"id": "s1", "node": "1", "archetype": "football_field", "title": "Precedents pay 11.4x EBITDA",
          "title_prov": ["F7"],
          "chart": {"kind": "range", "categories": ["Trading comparables", "Precedent transactions", "DCF"],
                    "series": [{"name": "Low", "values": [1050, 1180, 1120]},
                               {"name": "High", "values": [1240, 1420, 1350]}], "unit": "$M", "decimals": 0,
                    "marker": {"label": "Price guide", "value": 1200, "prov": ["F17"]}},
          "takeaway": {"text": "The guide sits inside all three methods", "prov": ["F7"]},
          "source": {"text": "Valuation materials", "prov": ["F6", "F8"]}}
    col = {"id": "s2", "node": "2", "archetype": "grid", "layout": "full", "title": "Institutional is 46% of revenue",
           "title_prov": ["F3"], "parts": [{"type": "chart", "heading": "Revenue mix 2025", "chart": {
               "kind": "column", "categories": ["Institutional", "Retail", "Wealth"],
               "series": [{"name": "Share", "values": [46, 31, 23]}], "unit": "%",
               "descriptors": ["+$3.4B net flows", "+$1.6B net flows", "+$1.1B net flows"], "prov": ["F3", "F4"]}}],
           "source": {"text": "Company data", "prov": ["F3", "F4"]}}
    r = render([ff, col], str(tmp_path / "d.pptx"))
    p = json.loads(open(r["provenance"]).read())["slides"]
    got1 = {(e["text"], e["prov"]) for e in p["1"]}
    assert ("$1,180M", "F8") in got1 and ("$1,420M", "F8") in got1
    got2 = {(e["text"], e["prov"]) for e in p["2"]}
    assert ("+$1.6B", "F4") in got2


def test_target_as_a_verb_without_a_figure_is_not_an_invented_goal():
    from engines.forge.grounded import _goal_with_figure as g
    assert g("Contract logistics at 52% is the platform the margin programme targets") is None
    assert g("Management targets a 15% margin") and g("a 15% margin target") and g("The goal is $2B by 2027")


def test_tiles_or_a_bridge_that_repeat_another_slides_chart_are_flagged():
    from engines.forge.build import chart_checks
    ff = {"chart": {"kind": "range", "categories": ["A", "B", "C"], "unit": "$M",
                    "series": [{"name": "Low", "values": [1050, 1180, 1120]},
                               {"name": "High", "values": [1240, 1420, 1350]}]}}
    tiles = {"parts": [{"type": "stats", "items": [{"value": "$1,050M", "label": "a"}, {"value": "$1,180M", "label": "b"},
                                                    {"value": "$1.42B", "label": "c"}]}]}
    own = {"parts": [{"type": "stats", "items": [{"value": "$97M", "label": "a"}, {"value": "$6M", "label": "b"},
                                                  {"value": "$38M", "label": "c"}]}]}
    wf = {"chart": {"kind": "waterfall", "categories": ["2025 EBITDA", "New", "Fee", "Op", "2026 plan"],
                    "series": [{"name": "x", "values": [82, 14, -6, 7, 97]}]}}
    wf2 = {"chart": {"kind": "waterfall", "categories": ["2025", "New mandates", "Fee-rate", "Operating", "2026"],
                     "series": [{"name": "x", "values": [82, 14, -6, 7, 97]}]}}
    got = chart_checks([ff, tiles, own, wf, wf2])
    assert 2 in got and 3 not in got and any("slide 4" in m for m in got.get(5, []))


def test_a_long_callout_is_cut_at_a_clause_not_with_an_ellipsis():
    from engines.forge.density import headline
    t = ("Fee-rate repair is the smallest swing but the only one the plan controls; the $9M market fall and the loss "
         "of managers holding 35% of AUM are outside its reach entirely this year")
    got = headline(t, 20)
    assert not got.endswith("…") and got.startswith("Fee-rate repair is the smallest swing")


def test_a_figure_said_four_times_on_one_slide_is_flagged_and_the_callout_dropped():
    from engines.forge.build import restated_figures
    from engines.forge.chartforms import _restates_rate
    s = {"archetype": "grid", "title": "Aster grew revenue 8% a year to $1,960M",
         "parts": [{"type": "chart", "chart": {"kind": "column", "categories": ["2021", "2022", "2023", "2024", "2025"],
                                               "series": [{"name": "Revenue", "values": [1420, 1530, 1690, 1810, 1960]}],
                                               "callout": {"text": "Revenue up 8% a year, every year"}}},
                   {"type": "text", "takeaway": "Revenue compounded at 8% a year"}]}
    got = restated_figures([s])
    assert got and "8% is stated 4 times" in got[1][0] and "the CAGR arrow" in got[1][0]
    s2 = dict(s, parts=[{"type": "text", "takeaway": "Revenue compounded at 8% a year"}])
    assert restated_figures([s2]) == {}
    assert _restates_rate("Revenue up 8% a year, every year", [8.4])
    assert not _restates_rate("Scale is real; pricing power is not", [11.8])
    from engines.forge.build import _slide_score              # it keeps the slide from being ready until it is fixed
    assert _slide_score([f"[restated] {got[1][0]}"]) == (1, 1)


def test_the_reviewers_see_the_users_reference_pages_as_the_standard(tmp_path, monkeypatch):
    from PIL import Image
    from engines.forge import critics, refbar as RB
    slide = tmp_path / "s.png"
    Image.new("RGB", (480, 270), "white").save(slide)
    ref = tmp_path / "r.png"
    Image.new("RGB", (480, 270), "navy").save(ref)
    monkeypatch.setattr(RB, "references", lambda: [{"id": "x", "name": "house"}])
    monkeypatch.setattr(RB, "active_bar", lambda: {"source": "user", "pages": [
        {"png": str(ref), "profile": {"fill": 0.8, "containers": 0.5, "elements": 6, "text": 0.2}}]})
    mats = critics.deck_material([(1, slide)], [{"archetype": "grid", "title": "t"}], 6)
    texts = [p.get("text", "") for p in mats[0] if p.get("type") == "text"]
    assert any(t.strip().startswith("THE STANDARD") for t in texts)
    assert sum(1 for p in mats[0] if p.get("type") != "text") == 2
    monkeypatch.setenv("MH_REVIEW_STANDARD", "0")
    mats = critics.deck_material([(1, slide)], [{"archetype": "grid", "title": "t"}], 6)
    assert sum(1 for p in mats[0] if p.get("type") != "text") == 1


def test_clarity_leaves_labels_alone_and_rejects_dangling_endings():
    from engines.forge import clarity
    assert clarity.acceptable("2026 plan EBITDA", "2026 plan EBITDA is") == "the rewrite ends on a dangling word"
    assert clarity.acceptable("Institutional is the core", "Institutional is the core channel") is None
    items = clarity.lines([{"title": "Sell MAM now", "parts": [{"type": "stats", "items": [
        {"value": "$97M", "label": "2026 plan EBITDA"}]}]}])
    assert all("2026 plan EBITDA" != t for _, _p, t in items)


def test_a_table_column_that_says_the_same_in_every_row_is_flagged():
    from engines.forge.build import restated_figures
    t = {"columns": ["Bidder", "Brings", "Cost absorbed"],
         "rows": [["A", "Distribution", "$38M carve-out plus $21M a year"], ["B", "Scale", "$38M carve-out plus $21M a year"],
                  ["C", "Capital", "$38M carve-out plus $21M a year"]]}
    got = restated_figures([{"archetype": "grid", "title": "Four bidders", "parts": [{"type": "table", "table": t}]}])
    assert any("Cost absorbed" in m for m in got.get(1, []))


def test_a_margin_range_over_time_is_not_a_second_value_for_the_margin():
    from engines.forge.build import tie_checks
    a = {"archetype": "grid", "title": "Where we stand",
         "bullets": ["Revenue up 8% a year; EBITDA margin 14.1% to 16.8%, $329M in 2025"]}
    b = {"archetype": "grid", "title": "Aster lifted EBITDA margin to 16.8%"}
    assert tie_checks([a, b]) == {}
    c = {"archetype": "grid", "title": "Aster lifted EBITDA margin to 17.2%"}
    assert 2 in tie_checks([b, c])


def test_a_time_series_shown_as_big_number_tiles_is_sent_back_as_a_chart():
    from engines.forge.build import chart_checks
    s = {"archetype": "grid", "title": "The fee rate fell from 38bp to 36bp",
         "parts": [{"type": "stats", "items": [{"value": f"{v} bp", "label": str(y)}
                                               for v, y in zip([38, 37, 37, 36, 36], range(2021, 2026))]}]}
    got = chart_checks([s])
    assert got and "time series shown as tiles" in got[1][0]
    s2 = {"archetype": "grid", "title": "x", "parts": [{"type": "stats", "items": [
        {"value": "64%", "label": "MAM cost-to-income, 2025"}, {"value": "70%", "label": "Fixed staff costs"},
        {"value": "$3.4B", "label": "Institutional flows"}, {"value": "$1.6B", "label": "Retail flows"}]}]}
    assert chart_checks([s2]) == {}


def test_an_empty_slide_never_scores_as_the_best_version_of_itself():
    from engines.forge.build import _slide_score
    empty = ["[schema] 'parts' is missing or empty (required for grid)",
             "[P20] Slide 7: 100% of the body is one empty block (12.3 x 5.2 in, centre). Fill it"]
    full = ["[P13] Slide 7: numbers without a source: $41B", "[restated] $1.1B is stated 3 times", "[P5] cut 2 words"]
    assert _slide_score(empty) > _slide_score(full)


def test_a_slide_that_is_only_a_chart_is_sent_back_for_its_argument():
    from engines.forge.build import lone_exhibits
    ch = {"kind": "column", "categories": ["2021", "2022", "2023"], "series": [{"name": "Revenue", "values": [1, 2, 3]}]}
    assert 1 in lone_exhibits([{"archetype": "chart", "title": "Revenue grew 8% a year", "chart": ch}])
    assert lone_exhibits([{"archetype": "grid", "title": "Revenue grew 8% a year",
                           "parts": [{"type": "chart", "chart": ch},
                                     {"type": "text", "takeaway": "Growth came from contract wins"}]}]) == {}
    assert lone_exhibits([{"archetype": "cover", "title": "x", "chart": ch}]) == {}


def test_unifying_a_figure_never_wraps_it_again_on_each_render(monkeypatch):
    import engines.forge.build as B
    sl = [{"archetype": "grid", "title": "drove $3.4B of 2025 net flows; 3.4 in flows",
           "bullets": ["52 of staff, 52% fixed"]}]
    monkeypatch.setattr(B, "consistency_checks", lambda *a, **k: None)
    for _ in range(3):                                     # once per render: the live brand deck showed "$$$3.4BBB"
        B._CONSISTENCY_CACHE[B._consistency_key(sl)] = {"conflicts": [
            {"use": "$3.4B", "values": ["3.4"], "slides": [1]}, {"use": "52%", "values": ["52"], "slides": [1]}]}
        B.unify_figures(sl, None, [])
    assert sl[0]["title"] == "drove $3.4B of 2025 net flows; $3.4B in flows"
    assert sl[0]["bullets"] == ["52% of staff, 52% fixed"]


def test_a_heat_grid_shades_one_colour_so_it_reads_as_more_and_less(tmp_path):
    from pptx import Presentation
    from engines.forge.render import render
    t = {"columns": ["Option", "Value", "Certainty", "Speed"],
         "rows": [["Trade sale", "4", "4", "4"], ["IPO", "3", "2", "2"], ["Sponsor", "3", "3", "3"], ["Retain", "2", "2", "1"]],
         "heat": {"1": [4, 3, 3, 2], "2": [4, 2, 3, 2], "3": [4, 2, 3, 1]}}
    out = tmp_path / "h.pptx"
    render([{"archetype": "table_focus", "title": "A trade sale leads on value, certainty and speed", "table": t,
             "source": {"text": "Strategic options review"}}], str(out))
    tbl = next(sh.table for sh in Presentation(str(out)).slides[0].shapes if sh.has_table)
    slots = set()
    for row in list(tbl.rows)[1:]:
        for c in list(row.cells)[1:]:
            a = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
            fill = c._tc.find(f"{a}tcPr/{a}solidFill/{a}schemeClr")
            if fill is not None:
                slots.add(fill.get("val"))
    assert slots and slots <= {"accent1"}, slots


def test_a_slide_with_only_a_title_keeps_the_deck_from_being_ready():
    from engines.forge.critics import gate_add_content
    q = {"ready": True, "slides": [{"n": 7, "ok": True, "title": "A trade sale leads", "problems": [], "codes": []}],
         "summary": "Every slide meets the quality bar."}
    got = gate_add_content(q, {7: ["[P20] Slide 7: 100% of the body is one empty block (12.3 x 5.2 in, centre). Fill it"]})
    assert not got["ready"] and "empty under its title" in got["summary"]


def test_the_reader_reads_the_finished_file_and_sends_back_what_a_client_would_not_follow(tmp_path, monkeypatch):
    from engines.forge import reader as RD
    from engines.forge.render import render
    out = tmp_path / "d.pptx"
    slides = [{"archetype": "grid", "node": "4", "title": "MAM's TSA bridges the separation",
               "parts": [{"type": "text", "takeaway": "The TSA runs 12 to 18 months",
                          "bullets": ["$21M a year of shared technology"]}],
               "source": {"text": "Board pack"}}]
    render(slides, str(out))
    seen = {}
    assert "TITLE: MAM's TSA bridges the separation" in RD.deck_text(out)[1]

    def call(client, model, system, user, task_id, max_tokens):
        seen["user"] = user
        return {"slides": [{"n": 1, "tells": "Something called a TSA lasts 12 to 18 months.", "proves_title": False,
                            "unclear": ["'TSA' is never explained"], "verdict": "unclear"}]}
    RD._CACHE.clear()
    got = RD.read(out, slides, object(), ["m"], intents={"4": "The separation is covered by a services agreement"},
                  call=call)
    assert "SLIDE 1" in seen["user"] and "$21M a year of shared technology" in seen["user"]
    assert 1 in got and "'TSA' is never explained" in got[1][0] and "planned to say" in got[1][0]
    RD._CACHE.clear()
    clear = lambda *a: {"slides": [{"n": 1, "tells": "x", "proves_title": True, "unclear": [], "verdict": "clear"}]}  # noqa: E731
    assert RD.read(out, slides, object(), ["m"], call=clear) == {}
    from engines.forge.build import _slide_score
    assert _slide_score([f"[read] {got[1][0]}"])[0] == 1           # it keeps the slide from being ready
    monkeypatch.setenv("MH_READER", "0")
    assert RD.read(out, slides, object(), ["m"], call=call) == {}


def test_a_target_label_never_prints_over_the_tallest_bar_value(tmp_path):
    """The hurdle label was pushed up against the top of the plot onto the 25% value label (live IC deck); with the
    line's start free (the first bar sits below the line) the label goes there."""
    from pptx import Presentation
    from engines.forge.render import render
    s = {"archetype": "grid", "layout": "main_side", "title": "The base case clears the 15% hurdle at 19% IRR",
         "parts": [{"type": "chart", "heading": "IRR by case", "chart": {
             "kind": "bar", "categories": ["Downside", "Base, 7.5x exit", "Base, 8.5x exit", "Base, 9.5x exit"],
             "series": [{"name": "IRR", "values": [6, 13, 19, 25]}], "unit": "%", "decimals": 0,
             "target": 15, "target_label": "Hurdle 15%", "prov": ["F7"]}},
             {"type": "stats", "items": [{"value": "$540M", "label": "2030 EBITDA"}, {"value": "28%", "label": "Headroom"},
                                         {"value": "2.3x", "label": "Interest cover"}, {"value": "5.4x", "label": "Leverage"}]}],
         "bullets": [{"text": "Downside gives 6% IRR"}], "source": {"text": "IC paper"}}
    render([s], str(tmp_path / "t.pptx"))
    shapes = {sh.name: sh for sh in Presentation(str(tmp_path / "t.pptx")).slides[0].shapes}
    lab, line = shapes["ov_TargetLabel"], shapes["ov_TargetLine"]
    assert abs(lab.left - line.left) < 0.1 * 914400              # at the line's start, not over the last bar
    assert lab.top + lab.height <= line.top + 0.02 * 914400       # over the line it names
