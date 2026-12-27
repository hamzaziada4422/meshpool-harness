"""Fixes from the phase 3 battery: real Work-mode turns on deepseek-v4.1-flash with the slide library on, each slide
rendered and looked at."""
from meshpool_harness.agent import core as A


def test_a_research_promise_with_no_call_is_a_promise():
    """Item 1, first turn: "I'll research credible figures for Egypt's SME lending market first, then build the
    slide." was the whole reply, no tool ran and no deck was made, and the turn ended as if done."""
    assert A._announces_action("I'll research credible figures for Egypt's SME lending market first, then build "
                               "the slide.")
    assert A._announces_action("I will gather the market data and size the segments.")
    assert A._announces_action("Let me put together the numbers.")
    assert not A._announces_action("If you want, I'll research more sources.")
    assert not A._announces_action("Would you like me to gather more data?")


import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import pytest  # noqa: E402
from pptx import Presentation  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import build as B  # noqa: E402
from engines.forge import chartforms as CF  # noqa: E402
from engines.forge import compose as CO  # noqa: E402
from engines.forge import grounded as GR  # noqa: E402
from engines.forge import parts as PT  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge.common import numbers  # noqa: E402
from meshpool_harness import capabilities as CAP  # noqa: E402
from meshpool_harness.office_intent import deck_followup  # noqa: E402


def test_adding_a_mark_to_the_built_slide_is_a_revision():
    """Item 3, second turn: "add a percentage bracket for the total change" went to make_deck, which left
    "revenue-waterfall-2024-2025 (2).pptx" beside the deck. New slides are still add_slides."""
    assert deck_followup("add a percentage bracket for the total change", "deck.pptx")
    assert deck_followup("show the CAGR on the chart", "deck.pptx")
    assert not deck_followup("add a slide on pricing", "deck.pptx")
    assert not deck_followup("add two slides about hiring", "deck.pptx")


def test_no_agenda_means_no_agenda():
    """Item 7: "One chart slide only, no agenda or closing slides" matched "agenda" and built an agenda page."""
    assert not B.wants_agenda("One chart slide only, no agenda or closing slides", 1)
    assert not B.wants_agenda("Add an agenda", 1)                 # one slide has nothing to list
    assert B.wants_agenda("Start with an agenda", 6)
    assert not B.wants_agenda("no cover or agenda please", 12)


def test_a_one_slide_ask_says_slides_1_to_the_agent(monkeypatch):
    """Items 4 and 5: "Make a timeline slide ..." and "Make a Mekko slide ..." came back as three slides: the agent
    passed slides 2 ("title + the slide")."""
    ask = "Make a timeline slide of a 12-month product launch with 5 milestones"
    n = CAP.note(["presentation"], asked=ask)
    assert "one slide is the whole file" in n and "no cover" in n and "slides 1" not in n        # it writes the deck itself
    monkeypatch.setattr("meshpool_harness.chat_text.company_look", lambda: True)     # a look set in Settings: the engine draws
    n = CAP.note(["presentation"], asked=ask)
    assert "slides 1" in n and "no cover" in n
    assert "one slide is" not in CAP.note(["presentation"], asked="Make a 5-slide deck on why a bank should lend")


def test_two_slides_asked_is_two_slides(tmp_path, monkeypatch):
    """The engine raised slides 2 to 3 (a cover, the slide and a closing page nobody asked for)."""
    from engines.forge import engine as EN
    seen = {}

    def fake_build(brief, out, n, **kw):
        seen["n"] = n
        raise RuntimeError("stop")
    monkeypatch.setattr(B, "build", fake_build)
    with pytest.raises(RuntimeError):
        EN.solve("A title slide and a timeline slide of a launch", workdir=str(tmp_path), task_id="t",
                 options={"slides": 2})
    assert seen["n"] == 2


def test_a_comma_list_is_several_figures():
    """Item 7: "Retail 40,46,52,60,70" read as one number, 4,046,526,070, so the user's own chart was 'illustrative'."""
    assert [v for _, v, _ in numbers("Retail 40,46,52,60,70; SME 10,14")] == [40, 46, 52, 60, 70, 10, 14]
    assert [v for _, v, _ in numbers("1,200,000 and $3,400.5m")] == [1200000, 3400.5]


def _bridge(extra=""):
    return {"archetype": "waterfall_bridge", "title": "Price and volume added $40m to lift revenue 25% to $150m",
            "chart": {"kind": "waterfall", "categories": ["2024 revenue", "Price", "Volume", "Mix", "FX",
                                                         "2025 revenue"],
                      "series": [{"name": "Revenue", "values": [120, 18, 22, -6, -4, 150]}], "unit": "$m"},
            "takeaway": {"text": "Mix and FX gave back $10m" + extra}, "bullets": ["Price added $18m"],
            "source": {"text": "Revenue bridge"}}


def test_the_users_own_figures_and_their_arithmetic_are_not_illustrative():
    """Item 3: the user's bridge had its "$40m" (price + volume), "$10m" and "25%" flagged, and the slide said
    "Illustrative figures, not from a file you gave or a cited source" about the user's numbers."""
    req = "Make a waterfall slide that bridges 2024 revenue of 120 to 2025 revenue of 150: price +18, volume +22, " \
          "mix -6, FX -4"
    assert GR.label_unsourced([_bridge()], req, req) == []
    assert GR.label_unsourced([_bridge(", and **$97m** came from pricing")], req, req) == [1]


def test_a_waterfall_draws_its_difference_and_short_steps_label_outside(tmp_path):
    """Item 3: the total change asked for ("delta") was not drawn, yet the reply said a bracket spans the bars; and
    "-6" inside a 0.1 in bar crossed both its edges."""
    s = _bridge()
    s["chart"]["delta"] = {"from": "2024 revenue", "to": "2025 revenue"}
    out = tmp_path / "w.pptx"
    R.render([s], str(out))
    sl = Presentation(str(out)).slides[0]
    names = {sh.name: sh for sh in sl.shapes}
    assert names["ov_DeltaLabel"].text_frame.text == "+25%"
    assert {"ov_BridgeLabel4", "ov_BridgeLabel5"} <= set(names)
    assert names["ov_BridgeLabel4"].text_frame.text == "(6)"                # a money bridge: a fall in parentheses
    ch = next(sh.chart for sh in sl.shapes if sh.has_chart)
    xml = ch._chartSpace.xml
    assert xml.count('<c:delete val="1"/>') >= 4                   # the short steps' own labels are gone
    order = [sh.name for sh in sl.shapes]                          # the pill is drawn over its run, not under it
    assert order.index("ov_DeltaLabel") > order.index("ov_DeltaArrow2")


def test_sum_brackets_that_say_nothing_or_the_wrong_sum_are_left_out(tmp_path):
    """Item 7: a "380" bracket summed five years of revenue and ran into the CAGR arrow. Item 4: "$32.8bn" (two
    countries) bracketed three bars that add up to 50.3."""
    yrs = {"archetype": "column_trend", "title": "Revenue grew every year",
           "chart": {"kind": "stacked_column", "categories": ["2021", "2022", "2023", "2024", "2025"],
                     "series": [{"name": "Retail", "values": [40, 46, 52, 60, 70]},
                                {"name": "SME", "values": [10, 14, 20, 28, 40]}], "unit": "$m",
                     "brackets": [{"from": "2021", "to": "2025"}]},
           "takeaway": {"text": "Growth held"}, "bullets": ["SME grew fastest"]}
    bars = {"archetype": "bar_takeaway", "title": "Two Gulf markets hold 57% of spend",
            "chart": {"kind": "bar", "categories": ["Saudi Arabia", "Rest of MENA", "UAE", "Egypt"],
                      "series": [{"name": "Spend", "values": [21.3, 17.5, 11.5, 7.5]}], "unit": "$bn",
                      "brackets": [{"from": "Saudi Arabia", "to": "UAE", "label": "$32.8bn, 57% of MENA"}]},
            "takeaway": {"text": "Two markets"}, "bullets": ["Saudi leads"]}
    out = tmp_path / "b.pptx"
    R.render([yrs, bars], str(out))
    for sl in Presentation(str(out)).slides:
        assert not [sh.name for sh in sl.shapes if sh.name.startswith("ov_BracketLabel")]


def test_a_words_only_grid_keeps_each_heading_and_a_team_gets_people():
    """Item 6: parts headed CEO, CTO, CFO, COO with the names as leads came out as navy dots numbered 1 to 4 and no
    role anywhere, while the reply said each role sat above its name."""
    s = {"archetype": "grid", "title": "Four founders", "parts": [
        {"type": "text", "heading": r, "lead": f"**{nm}**", "bullets": [f"Owns {r}"]}
        for r, nm in (("CEO", "Sara"), ("CTO", "Omar"), ("CFO", "Lina"), ("COO", "Karim"))]}
    arg = PT.words_only_to_argument(s)
    assert [CO.plain(b["text"]) for b in arg["blocks"]] == ["CEO: Sara", "CTO: Omar", "CFO: Lina", "COO: Karim"]
    assert CO.person("CEO: Sara") == ("Sara", "CEO") and CO.person("Sara (CTO)") == ("Sara", "CTO")
    assert CO.person("Pricing: Prices rose") is None


def test_a_team_slide_draws_initials_names_and_roles(tmp_path):
    s = {"archetype": "grid", "title": "Four founders each own one decision", "parts": [
        {"type": "text", "heading": r, "lead": f"**{nm}**", "bullets": [f"Owns the {w}"]}
        for r, nm, w in (("CEO", "Sara", "product"), ("CTO", "Omar", "technology"), ("CFO", "Lina", "money"),
                         ("COO", "Karim", "operations"))]}
    out = tmp_path / "t.pptx"
    R.render([s], str(out))
    sl = Presentation(str(out)).slides[0]
    avatars = sorted((sh.name, sh.text_frame.text) for sh in sl.shapes if sh.name.startswith("ov_Avatar"))
    assert [t for _, t in avatars] == ["S", "O", "L", "K"]
    text = " ".join(sh.text_frame.text for sh in sl.shapes if sh.has_text_frame)
    assert all(r in text for r in ("CEO", "CTO", "CFO", "COO")) and "Karim" in text
    assert not [sh for sh in sl.shapes if sh.name.startswith("ov_Badge")]


def test_a_share_mekko_has_no_100_average_and_its_legend_stays_on_the_page(tmp_path):
    """Item 4: "Ø 100%" over a Mekko of shares, three of six legend keys past the slide edge, and a seventh series
    in the first one's colour."""
    names = ["Amazon", "noon (incl. Namshi)", "Jarir & Extra (omnichannel)", "Jumia",
             "Trendyol & other local champions", "Shein & other cross-border", "Local & social sellers"]
    vals = [[26, 28, 14, 16], [20, 25, 12, 10], [13, 0, 0, 0], [0, 0, 9, 0], [0, 0, 0, 21], [22, 20, 35, 32],
            [19, 27, 30, 21]]
    s = {"archetype": "chart_takeaway", "title": "Amazon and noon take half of Gulf online spend",
         "chart": {"kind": "marimekko", "axis": "unit", "categories": ["Saudi Arabia", "UAE", "Egypt", "Rest"],
                   "series": [{"name": nm, "values": v} for nm, v in zip(names, vals)], "unit": "%",
                   "x": [21.3, 11.5, 7.5, 17.5]},
         "takeaway": {"text": "Half the market"}, "bullets": ["Cross-border leads Egypt"]}
    out = tmp_path / "m.pptx"
    R.render([s], str(out))
    prs = Presentation(str(out))
    sl = prs.slides[0]
    assert not [sh for sh in sl.shapes if sh.name.startswith("ov_MekkoAverage")]
    keys = [sh for sh in sl.shapes if sh.name.startswith("ov_MekkoKey")]
    assert len([k for k in keys if not k.name.startswith("ov_MekkoKeyName")]) == 7
    assert all(k.left + k.width <= prs.slide_width for k in keys)
    fills = [k.fill.fore_color.theme_color for k in keys if not k.name.startswith("ov_MekkoKeyName")]
    assert len(set(fills)) == len(fills)


def test_a_request_that_names_every_slide_is_planned_slide_by_slide():
    """Item 2: "a 5-slide deck ...: market size, competitors, customer pain points, business model, and a 3-phase
    rollout" came back as a cover, an executive summary and three of the five; the reply listed all five."""
    ask = ("Make a 5-slide deck on why a mid-size bank should launch an SME digital lending product in Egypt: market "
           "size, competitors, customer pain points, business model, and a 3-phase rollout")
    assert B.asked_outline(ask, 5) == ["market size", "competitors", "customer pain points", "business model",
                                       "a 3-phase rollout"]
    lines = ("5-slide strategy deck.\n\nSlide 1 - Title/why now (the opportunity): gap.\n\nSlide 2 - Market size: "
             "x\n\nSlide 3 - Competitors: y\nSlide 4 - Customer pain points: z\nSlide 5 - Business model and 3-phase "
             "rollout. Business model: fund it")
    assert B.asked_outline(lines, 5)[4] == "Business model and 3-phase rollout"
    assert B.asked_outline(lines, 6) == [] and B.asked_outline("Make a 5-slide deck on pricing", 5) == []


def test_an_office_tool_that_saved_the_deck_is_progress():
    """Item 4: research, make_deck and a revise_slides that saved the deck were "the last 7 steps changed nothing.
    Tools are off now", and the reply said the file tools were switched off."""
    from types import SimpleNamespace
    me = SimpleNamespace(ws=SimpleNamespace(commands=[], edits=0))
    g = {"edits0": 0, "np": 5}
    call = lambda name: {"function": {"name": f"mcp__meshpool-office__{name}", "arguments": "{}"}}  # noqa: E731
    A.Agent._track_progress(me, [call("revise_slides")], ["Rebuilt slide 2 of deck.pptx ..."], g)
    assert g["np"] == 0
    A.Agent._track_progress(me, [call("revise_slides")], ["Refused, nothing was built: ..."], g)
    assert g["np"] == 1
    A.Agent._track_progress(me, [call("read_document")], ["# deck.pptx"], g)
    assert g["np"] == 2


def test_a_bracket_on_a_waterfall_is_drawn(tmp_path):
    """Item 3, run 2: the revision wrote the total change as "brackets" (not "delta"); the waterfall drew nothing and
    the reply said the bracket sat on the chart."""
    s = _bridge()
    s["chart"]["brackets"] = [{"from": "2024 revenue", "to": "2025 revenue", "label": "+30 | +25%"}]
    out = tmp_path / "b.pptx"
    R.render([s], str(out))
    names = {sh.name: sh for sh in Presentation(str(out)).slides[0].shapes}
    assert names["ov_BracketLabel"].text_frame.text == "+30 | +25%"
    assert {"ov_Bracket1", "ov_Bracket2", "ov_Bracket3"} <= set(names)


def test_a_narrow_column_never_breaks_a_word():
    """Item 5, run 2: a five-milestone roadmap in half the slide broke "validation" into "validati / on" and
    "Resourcing" into "Resourcin / g" at 16 pt."""
    bl = [{"text": "Kickoff and market validation", "size": 16, "bold": True},
          {"text": "Resourcing committed by Month 8", "size": 14}]
    got = PT._words_fit(bl, 0.82)
    assert all(R._need_w(w_, b["size"], bool(b.get("bold"))) <= 0.95 * 0.82
               for b in got for w_ in b["text"].split())
    assert got[0]["size"] < 16 and PT._words_fit(bl, 4.0) == bl


def test_a_mekko_of_one_measure_shows_shares_and_its_narrow_columns_stay_legible(tmp_path):
    """Item 4, run 2: values in $bn with widths equal to their own totals drew the Gulf over the plot and four slivers,
    "Nort / h Africa" broke mid-word and the totals ran together as "4.23.62.6"."""
    s = {"archetype": "chart_takeaway", "title": "The Gulf takes two thirds of MENA e-commerce",
         "chart": {"kind": "marimekko", "axis": "unit", "unit": "$bn",
                   "categories": ["Gulf", "Egypt", "Levant", "North Africa", "Rest of MENA"],
                   "x": [35.2, 9.4, 4.2, 3.6, 2.6],
                   "series": [{"name": "Amazon", "values": [8.0, 1.4, 0.4, 0.2, 0.1]},
                              {"name": "noon", "values": [7.2, 1.1, 0.3, 0.1, 0.1]},
                              {"name": "Local", "values": [6.0, 2.1, 0.9, 1.2, 0.6]},
                              {"name": "Long tail", "values": [14.0, 4.8, 2.6, 2.1, 1.8]}]},
         "takeaway": {"text": "The Gulf is the prize"}, "bullets": ["No platform holds a quarter"]}
    out = tmp_path / "m.pptx"
    R.render([s], str(out))
    sl = Presentation(str(out)).slides[0]
    ticks = [sh.text_frame.text for sh in sl.shapes if sh.name.startswith("ov_MekkoTickLabel")]
    assert "100%" in ticks and not [sh for sh in sl.shapes if sh.name.startswith("ov_MekkoAverage")]

    def spans(prefix):
        out_ = []
        for sh in sl.shapes:
            if sh.name.startswith(prefix):
                t = sh.text_frame.text.split("\n")[0]
                z = max((r.font.size.pt for p in sh.text_frame.paragraphs for r in p.runs if r.font.size), default=11)
                cx = (sh.left + sh.width / 2) / 914400
                half = min(R._need_w(t, z, prefix == "ov_MekkoTotal"), sh.width / 914400) / 2   # a name wraps
                out_.append((round(sh.top / 914400, 2), cx - half, cx + half))
        return out_
    for prefix in ("ov_MekkoTotal", "ov_MekkoName"):
        got = sorted(spans(prefix))
        for (y0, a0, b0), (y1, a1, b1) in zip(got, got[1:]):
            assert y0 != y1 or a1 >= b0 - 0.01, (prefix, got)


def _sizing_slide(**kw):
    from tests.test_phase3_sizing import REAL
    import copy
    s = {"archetype": "market_sizing", "id": "s", "node": "1", "unit": "US$bn", "form": "circles",
         "title": "Egypt's SME lending prize is US$1.1bn, inside a US$13.7bn reachable market",
         "tiers": copy.deepcopy(REAL["tiers"]), "exhibit_title": "Egypt MSME credit, US$bn, end 2025",
         "takeaway": {"text": "Win share of the US$13.7bn reachable market, not the US$43.4bn gap"},
         "source": "Source: CBE"}
    s.update(kw)
    return s


def test_a_lone_takeaway_is_the_band_under_a_full_width_diagram(tmp_path):
    """Coordinator, p3fix render: a market_sizing slide with no bullets put its takeaway at the top of the right
    third, with an empty block under it."""
    from engines.forge.diagrams import as_grid
    g = as_grid(_sizing_slide())
    assert g["layout"] == "halves_v" and [p["type"] for p in g["parts"]] == ["market_sizing", "callout"]
    assert as_grid(_sizing_slide(bullets=["Banks lend 7-8% of their books to MSMEs"]))["layout"] == "main_side"
    out = tmp_path / "s.pptx"
    R.render([_sizing_slide()], str(out))
    sl = Presentation(str(out)).slides[0]
    band = next(sh for sh in sl.shapes if sh.has_text_frame and "Win share" in sh.text_frame.text)
    circles = [sh for sh in sl.shapes if sh.name.startswith("ov_SizingCircle")]
    assert band.top > max(c.top + c.height for c in circles) and band.width / 914400 > 10


def _has_lo():
    import shutil as _sh
    return bool(_sh.which("soffice") or _sh.which("libreoffice"))


@pytest.mark.skipif(not _has_lo(), reason="LibreOffice needed")
def test_p20_flags_a_lone_takeaway_over_an_empty_third(tmp_path, monkeypatch):
    # the check needs the slides drawn: without this the app refuses the system LibreOffice the skip found, P1 is
    # "not run", and P20 never looks (failed on 0.0.31 too, on any machine without the bundled LibreOffice)
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.forge.diagrams import as_grid
    from engines.forge.validate_pptx import validate
    from engines.forge.validate_xlsx import load_rules
    old = as_grid(_sizing_slide())
    old["layout"], old["_keep_layout"] = "main_side", True       # the layout before the fix
    old["parts"][1] = {"type": "text", "heading": "", "lead": old["parts"][1]["text"], "bullets": []}
    old["archetype"] = "grid"
    for s, bad in ((old, True), (_sizing_slide(), False)):
        out = tmp_path / f"{bad}.pptx"
        R.render([s], str(out))
        res = validate(str(out), load_rules(), render=True)
        got = [f for f in res["failures"] if f["rule"] == "P20" and f.get("check") == "lopsided"]
        assert bool(got) == bad, res["failures"]


def test_a_chart_that_cannot_be_drawn_never_becomes_a_list_of_its_keys():
    """Item 2, run 2: a chart part came out as bullets "2025 / 2032 / Provider revenue / 2032 / arrow / 2025"."""
    s = {"archetype": "grid", "title": "A gap", "parts": [
        {"type": "chart", "heading": "Provider revenue, USD m",
         "chart": {"kind": "column", "series": [{"name": "Provider revenue", "values": [410, 1260]}],
                   "cagr": {"from": "2025", "to": "2032", "style": "arrow"}}},
        {"type": "callout", "text": "The gap is structural"}]}
    out = PT.grid_fallback(s)
    assert [p["type"] for p in out["parts"]] == ["callout"]


def test_a_tier_basis_that_only_restates_its_share_is_said_once(tmp_path):
    """Item 1, run 3: the SAM said "46% of TAM" twice and the SOM "13% of SAM" over "12-13% of SAM"."""
    s = _sizing_slide()
    s["tiers"][1]["basis"] = "46% of TAM"
    s["tiers"][2]["basis"] = "12-13% of SAM"
    out = tmp_path / "s.pptx"
    R.render([s], str(out))
    text = " ".join(sh.text_frame.text for sh in Presentation(str(out)).slides[0].shapes if sh.has_text_frame)
    assert text.count("of TAM") == 1 and "12-13% of SAM" not in text and text.count("of SAM") == 1
