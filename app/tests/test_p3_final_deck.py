"""What the phase 3 battery left open, on the deck side (items 2 to 7 of the final pass). The reply texts and the
users' requests are the battery's own; every deck here is synthetic (the battery decks used a third-party library)."""
import os
import sys
import time
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.util import Inches, Pt

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from engines.forge import grounded as GR  # noqa: E402
from engines.forge import parts as PT  # noqa: E402
from engines.forge import quantifiers as QT  # noqa: E402
from engines.forge import render as R  # noqa: E402
from engines.forge import units as UN  # noqa: E402
from meshpool_harness.agent import claims as CL  # noqa: E402


# ---------- 2. replies that claim what the deck does not show -------------------------------------------------------------
def _deck(path, title="Revenue grows by 30, a 25% increase", shift=0.0, label="TAM 135", twice=False, grid=None,
          tiers=True):
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = title
    sl.shapes.title.left, sl.shapes.title.width = Inches(0.6), Inches(12.1)
    sl.shapes.title.top, sl.shapes.title.height = Inches(0.2), Inches(0.9)
    for par in sl.shapes.title.text_frame.paragraphs:
        for run in par.runs:
            run.font.size = Pt(26)
    if tiers:
        for i, name in enumerate(("TAM", "SAM", "SOM")):
            b = sl.shapes.add_shape(1, Inches(1 + shift + i * 0.4), Inches(2 + i), Inches(6 - i * 0.8), Inches(0.8))
            b.name = f"Tier{name}"
            b.text_frame.text = f"{name} {label}"
            if twice and name == "SAM":
                b.text_frame.add_paragraph().text = "46% of TAM"
                b.text_frame.add_paragraph().text = "46% of TAM"
    if grid is not None:
        cd = CategoryChartData()
        cd.categories = ["2021", "2022", "2023"]
        cd.add_series("Revenue", (50, 60, 72))
        gf = sl.shapes.add_chart(51, Inches(7), Inches(2), Inches(5), Inches(4), cd)
        gf.chart.value_axis.has_major_gridlines = grid
    prs.save(str(path))
    return path


def _turn(tmp_path, before_kw, after_kw, reply, tool=""):
    p = _deck(tmp_path / "deck.pptx", **before_kw)
    snap = CL.deck_snapshots(tmp_path)
    t0 = time.time()
    if after_kw is not None:
        _deck(p, **after_kw)
        os.utime(p, (t0 + 1, t0 + 1))
    return CL.deck_contradicted(reply, snap, tmp_path, t0, tool)


R2_ITEM1_T2 = ("Slide 1 of deck.pptx is rebuilt and saved in place.\n\n- **Funnel:** the three bands now sit nested "
               "inside one another and shrink cleanly from TAM to SOM, with even spacing, and enough air around them "
               "to read at a glance.")


def test_a_change_claimed_on_a_slide_that_did_not_change_is_caught(tmp_path):
    """r2 item 1, turn 2: the engine said it rebuilt slide 1; only text changed, no shape moved."""
    got = _turn(tmp_path, {}, {"label": "USD 135 bn"}, R2_ITEM1_T2, "Rebuilt slide 1 of deck.pptx")
    assert got and "no shape on slide 1" in got[0][1] and "rebuilt it" in got[0][1], got
    assert "now sit nested" in got[0][0]
    nudge = CL.deck_nudge(got)
    assert nudge.startswith("[meshpool]") and "—" not in nudge
    assert "has not seen this draft" in nudge      # re-run: replies opened "Correcting what I said before."


def test_a_change_that_happened_is_not_flagged(tmp_path):
    assert _turn(tmp_path, {}, {"shift": 0.6}, R2_ITEM1_T2, "Rebuilt slide 1 of deck.pptx") == []
    assert _turn(tmp_path, {}, None, "The deck is in your folder. Nothing on it changed.") == []


R3_ITEM3_T2 = ("The rebuild did not take effect: the heading in the file is still the long two-line one that runs into "
               "the line below it, and the labels still lack their unit.")


def test_a_title_said_to_wrap_that_sets_on_one_line_is_caught(tmp_path):
    """r3 item 3, turn 2: the title was one line in the file (the engine's layout measure)."""
    got = _turn(tmp_path, {}, {"title": "Revenue grows from 2024 to 2025 by 30, a 25% increase", "shift": 0.5},
                R3_ITEM3_T2)
    assert any("sets on one line" in f for _, f in got), got
    long = ("Price and volume add 40 while mix and FX subtract 10, taking revenue from 120 in 2024 to 150 in 2025, "
            "a rise of 25% that the bridge below explains step by step")
    assert not any("one line" in f for _, f in _turn(tmp_path, {}, {"title": long, "shift": 0.5}, R3_ITEM3_T2))


def test_gridlines_the_chart_does_not_have_are_caught(tmp_path):
    """r2 item 7, turn 2: "light horizontal gridlines only" over a chart with none."""
    reply = "It now reads as a think-cell style chart: white background, light horizontal gridlines only."
    got = _turn(tmp_path, {"grid": False, "tiers": False}, {"grid": False, "tiers": False, "shift": 0.3}, reply)
    assert any("gridlines" in f for _, f in got), got
    assert _turn(tmp_path, {"grid": False, "tiers": False}, {"grid": True, "tiers": False}, reply) == []


def test_repeats_said_gone_while_a_run_shows_twice_are_caught(tmp_path):
    """r3 item 1, turn 2: "the duplicate share captions are gone" with "46% of TAM" twice on the slide."""
    reply = "The ring labels are now single words, and the duplicate share captions are gone."
    got = _turn(tmp_path, {"twice": True}, {"twice": True, "label": "USD 15.2 bn"}, reply)
    assert any("46% of TAM" in f and "twice" in f for _, f in got), got
    assert not any("twice" in f for _, f in _turn(tmp_path, {"twice": True}, {"twice": False}, reply))


def test_the_look_gate_sends_the_contradiction_back_once(tmp_path, monkeypatch):
    """The reply goes back to the agent with the concrete contradiction, once per turn (look.gate)."""
    from meshpool_harness.agent import look as LK
    p = _deck(tmp_path / "deck.pptx")
    g = {"decks0": CL.deck_snapshots(tmp_path), "t0": time.time(), "msg0": 0}
    _deck(p, label="USD 135 bn")
    os.utime(p, (g["t0"] + 1, g["t0"] + 1))
    monkeypatch.setattr(LK, "_gate", lambda agent, g, final, **kw: (False, final))
    monkeypatch.setenv("MH_LOOK_REVIEW", "1")

    class A:
        plan = False
        root = str(tmp_path)
        messages = [{"role": "tool", "content": "Rebuilt slide 1 of deck.pptx with the slides engine"}]
        events = []

        def emit(self, ev):
            self.events.append(ev)
    a = A()
    again, _ = LK.gate(a, g, R2_ITEM1_T2)
    assert again and "does not show" in a.messages[-1]["content"] and "no shape on slide 1" in a.messages[-1]["content"]
    again, _ = LK.gate(a, g, R2_ITEM1_T2)
    assert not again


# ---------- 3. a title's share words against its chart ---------------------------------------------------------------------
R2_ITEM7_CHART = {"kind": "stacked_column", "categories": ["2021", "2022", "2023", "2024", "2025"],
                  "series": [{"name": "Retail", "values": [40, 46, 52, 60, 70]},
                             {"name": "SME", "values": [10, 14, 20, 28, 40]}], "unit": "m"}


def test_most_of_the_growth_at_half_is_caught_before_drawing():
    """r2 item 7: "Retail drove most of that growth" while Retail added 30 of the 60."""
    s = {"title": "Revenue grew every year to 110 in 2025, and Retail drove most of that growth",
         "chart": R2_ITEM7_CHART}
    got = QT.slide_checks([s])
    assert 1 in got and "30 of the 60" in got[1][0] and "50%" in got[1][0], got
    assert QT.slide_checks([dict(s, title="Retail drove half of the growth to 110 in 2025")]) == {}
    assert QT.slide_checks([dict(s, title="Retail is the larger segment and SME grew the most")]) == {}
    assert QT.slide_checks([dict(s, title="Retail holds most of 2025 revenue")]) == {}       # 70 of 110
    grid = {"archetype": "grid", "title": s["title"], "parts": [{"type": "chart", "chart": R2_ITEM7_CHART}]}
    assert 1 in QT.slide_checks([grid])


@pytest.mark.parametrize("title,bad", [
    ("Retail drove nearly all of the growth", True),
    ("SME drove the majority of the growth", True),
    ("Retail and SME each added half of the growth", False),        # two subjects: a comparison, not checked
    ("SME delivered half the growth", False),
    ("SME delivered a third of the growth", True),
    ("SME contributed most of the growth after 2023", False),       # 20 of the 38 since 2023
    ("Retail contributed most of the growth after 2023", True),     # 18 of the 38
])
def test_share_words(title, bad):
    assert bool(QT.title_issues(title, R2_ITEM7_CHART)) == bad


def test_p35_on_the_built_deck(tmp_path):
    prs = Presentation()
    sl = prs.slides.add_slide(prs.slide_layouts[5])
    sl.shapes.title.text = "Revenue reached 110, and Retail drove most of the growth"
    cd = CategoryChartData()
    cd.categories = R2_ITEM7_CHART["categories"]
    for se in R2_ITEM7_CHART["series"]:
        cd.add_series(se["name"], se["values"])
    sl.shapes.add_chart(52, Inches(1), Inches(1.5), Inches(8), Inches(5), cd)
    prs.save(str(tmp_path / "d.pptx"))
    from engines.forge import visual_check as VC
    got = [f for f in VC.check(str(tmp_path / "d.pptx")) if f["rule"] == "P35"]
    assert got and got[0]["status"] == "fail" and "most" in got[0]["message"], got
    assert "P35" in VC.RULES


# ---------- 4. invented units and filler counts ----------------------------------------------------------------------------
R3_ITEM3_ASK = ("Make a waterfall slide that bridges 2024 revenue of 120 to 2025 revenue of 150: price +18, volume +22, "
                "mix -6, FX -4")


def _bridge():
    return [{"archetype": "waterfall_bridge", "title": "Price and volume add 40m, mix and FX give back 10m",
             "subtitle": "Revenue bridge from 2024 to 2025, £m",
             "chart": {"kind": "waterfall", "categories": ["2024", "Price", "Volume", "Mix", "FX", "2025"],
                       "series": [{"name": "Revenue", "values": [120, 18, 22, -6, -4, 150]}], "unit": "£m"},
             "takeaway": {"text": "**Revenue reaches 150m**"}, "footnotes": ["Revenue bridge 2024 to 2025, £m."]}]


def test_a_unit_the_user_never_gave_comes_off_the_users_figures():
    """r3 item 3: the agent's request said "Values are in millions" and "GBP m"; the user gave no unit."""
    agent_request = "One waterfall slide: 2024 revenue 120 ... Values are in millions. Footnote: Revenue bridge, £m"
    slides = _bridge()
    log = UN.drop_invented_units(slides, agent_request, agent_request, R3_ITEM3_ASK, [])
    s = slides[0]
    assert log and "GBP" in log[0] and "millions" in log[0], log
    assert "£" not in str(s) and "40m" not in s["title"] and s["title"].startswith("Price and volume add 40,")
    assert "unit" not in s["chart"] and s["subtitle"] == "Revenue bridge from 2024 to 2025"
    slides = _bridge()                                        # the user gave the unit: it stays
    assert UN.drop_invented_units(slides, agent_request, agent_request, R3_ITEM3_ASK + " (GBP m)", []) == []
    assert slides[0]["chart"]["unit"] == "£m"


def test_without_the_users_words_the_request_and_sources_decide():
    slides = _bridge()
    assert UN.drop_invented_units(slides, "bridge 120 to 150 in £m", "") == []
    slides = _bridge()
    assert "GBP" in UN.drop_invented_units(slides, "bridge 120 to 150 in millions", "")[0]
    assert "40m" in slides[0]["title"]                       # millions were asked for: they stay
    conv = [{"title": "Demand is US$190bn (EGP 10.3tn at EGP 54.2 per US$)", "bullets": ["EGP 10.3tn"]}]
    assert UN.drop_invented_units(conv, "US$190bn of demand, FX EGP 54.2 per USD", "") == []   # a conversion
    assert "10.3tn" in conv[0]["title"]


def test_the_users_words_ride_with_a_slides_call():
    req = UN.with_user_words("[revise deck: d.pptx] [slides: 1] add a bracket", "add a percentage bracket")
    task, words = UN.split_user_words(req)
    assert task == "[revise deck: d.pptx] [slides: 1] add a bracket" and words == "add a percentage bracket"
    assert UN.split_user_words("plain") == ("plain", "")
    tail = req + "\nNo gray text anywhere."                  # the chat's style rules come after the block
    assert UN.split_user_words(tail) == ("[revise deck: d.pptx] [slides: 1] add a bracket\nNo gray text anywhere.",
                                         "add a percentage bracket")
    UN.set_user_words("x")
    assert UN.user_words() == "x"
    UN.set_user_words("")


R3_ITEM5_ASK = "Make a timeline slide of a 12-month product launch with 5 milestones"


def test_callouts_that_restate_the_request_are_dropped():
    """r3 item 5: "5 milestones" and "12 months" as big-number callouts."""
    s = {"archetype": "grid", "layout": "halves_v", "parts": [
        {"type": "timeline", "milestones": [{"date": f"Month {m}", "label": "x"} for m in (1, 3, 6, 9, 12)]},
        {"type": "stats", "items": [{"value": "5", "label": "milestones from kickoff to first release"},
                                    {"value": "50", "label": "pilot customers at the month 6 beta"},
                                    {"value": "12", "label": "months from kickoff to release"}]}]}
    log = UN.drop_filler_stats([s], R3_ITEM5_ASK)
    assert log and [it["value"] for it in s["parts"][1]["items"]] == ["50"], s
    only = {"archetype": "grid", "layout": "halves", "parts": [
        {"type": "timeline", "milestones": []},
        {"type": "stats", "items": [{"value": "5", "label": "milestones"}]}]}
    UN.drop_filler_stats([only], R3_ITEM5_ASK)
    assert [p["type"] for p in only["parts"]] == ["timeline"] and "layout" not in only
    assert UN.request_counts("a 4-person founding team") == {(4, "person")}
    kept = {"parts": [{"type": "stats", "items": [{"value": "50", "label": "pilot customers"}]}]}
    assert UN.drop_filler_stats([kept], R3_ITEM5_ASK) == []


# ---------- 5. provenance that says which figures are illustrative ---------------------------------------------------------
def test_a_slide_with_some_sourced_figures_says_which_are_not():
    """r3 item 4: "Illustrative figures, not from a file you gave or a cited source" under a source line that cited
    three research firms, for a slide whose figures came from them but one."""
    corpus = "GCC: 64% of the region, about $33B (Source: research firm report, https://example.org/r)."
    s = {"title": "GCC holds 64% of the region's online retail", "source": {"text": "Research firm report"},
         "parts": [{"type": "stats", "items": [{"value": "$33B", "label": "GCC"}, {"value": "64%", "label": "share"},
                                               {"value": "41%", "label": "growth"}]}]}
    mixed = []
    assert GR.label_unsourced([s], corpus, "", mixed=mixed) == [1] and mixed == [1]
    note = s["footnotes"][-1]
    assert note.startswith("41% is not from a file you gave or a cited source.") and "Illustrative figures" not in note
    assert s["source"]["text"] == "Research firm report"
    assert GR.labelled([note])                                # P29 still reads the slide as labelled
    none = {"title": "A market of $90B growing 41%", "source": {"text": "Market Research Report 2034"},
            "bullets": ["$90B by 2034", "41% a year"]}
    mixed = []
    assert GR.label_unsourced([none], corpus, "", mixed=mixed) == [1] and mixed == []
    assert none["footnotes"][-1] == GR.ILLUSTRATIVE and none["source"]["text"] == "Illustrative figures"


def test_the_engine_answer_says_some_figures():
    from engines.forge import engine as EN
    got = EN.figures_sentence({"illustrative": [1], "illustrative_some": [1]})
    assert "Some figures on slide 1" in got and "illustrative:" not in got
    from meshpool_harness.agent import office_jobs as OJ
    assert OJ.UNSOURCED.search(got)


# ---------- 6. wide exhibits take the width ---------------------------------------------------------------------------------
MEKKO = {"type": "chart", "heading": "Region size and player share",
         "chart": {"kind": "marimekko", "categories": ["North", "South", "East", "West"], "x": [33, 12, 4.7, 2.0],
                   "series": [{"name": f"Player {i}", "values": [20, 25, 30, 15]} for i in range(1, 5)],
                   "unit": "%"}}


def test_a_mekko_with_a_short_takeaway_takes_the_full_width():
    parts = [MEKKO, {"type": "callout", "text": "The North is the market to win."}]
    for lay in ("main_side", "side_main", "halves"):
        pl = PT.compose(parts, lay, "editorial", R.BODY_Y + 0.05, R.BODY_B, {})
        w = next(b[2] for j, b, p in pl if j == 0)
        assert w >= R.RIGHT - R.LEFT - 0.01, (lay, pl)


def test_a_mekko_is_never_put_in_a_third_column_when_a_wider_one_nearly_fits():
    parts = [MEKKO, {"type": "text", "bullets": ["One", "Two", "Three"]},
             {"type": "stats", "items": [{"value": "64%", "label": "of spend in the North"},
                                         {"value": "32%", "label": "to the two leaders"}]},
             {"type": "callout", "text": "The North is the market to win."}]
    pl = PT.compose(parts, "side_main", "editorial", R.BODY_Y + 0.05, R.BODY_B, {})
    w = next(b[2] for j, b, p in pl if j == 0)
    assert w >= 0.45 * (R.RIGHT - R.LEFT), pl
    assert PT.wide_part({"type": "gantt", "rows": []}) and not PT.wide_part({"type": "chart", "chart": {
        "kind": "waterfall", "categories": ["a", "b", "c"]}})


# ---------- 7. a chart that fails to draw is never the words of its spec ---------------------------------------------------
def test_a_chart_part_that_fails_to_draw_shows_its_figures(tmp_path, monkeypatch):
    """r2 item 2: every build of the deck drew slide 1's chart as "2025 / 2032 / Provider revenue / 2032 / 2025 /
    2032 / arrow / 2025": render_part's fallback wrote the spec's strings. The saved slides.json draws a chart today,
    so the drawing itself raised at the time; the fallback is what made it words."""
    s = {"archetype": "grid", "title": "Provider revenue triples by 2032", "layout": "main_side", "parts": [
        {"type": "chart", "heading": "Provider revenue, USD m",
         "chart": {"kind": "column", "categories": ["2025", "2032"],
                   "series": [{"name": "Provider revenue", "values": [410, 1260]}], "unit": "USD m",
                   "cagr": {"from": "2025", "to": "2032", "style": "arrow"}}},
        {"type": "callout", "text": "The gap is structural."}]}

    def boom(*a, **k):
        raise ValueError("drawing failed")
    monkeypatch.setitem(PT.DRAW, "chart", boom)
    out = tmp_path / "d.pptx"
    r = R.render([s], str(out), carry=False)
    texts = [sh.text_frame.text for sh in Presentation(str(out)).slides[0].shapes if sh.has_text_frame]
    assert not any("arrow" in t for t in texts), texts
    assert any("1,260" in t or "1260" in t for t in texts), texts
    assert any("could not be drawn" in e for e in r["errors"])


def test_a_cagr_between_two_years_runs_over_the_years():
    """r2 item 2: 410 to 1,260 from 2025 to 2032 was labelled "+207% p.a." (one step between two columns)."""
    from engines.forge import chart_math as CM
    assert CM.years_between(["2025", "2032"], 0, 1) == 7.0
    assert CM.years_between(["FY2021", "FY2025E"], 0, 1) == 4.0
    assert CM.years_between(["Q1", "Q2", "Q3"], 0, 2) is None   # no yearly rate over quarters, one per quarter
    assert CM.growth(["Q1", "Q2", "Q3"], 100, 121, 0, 2)[:2] == (pytest.approx(10), "quarter")
    assert CM.growth_label(CM.growth(["2025", "2032"], 410, 1260, 0, 1), "arrow") == "+17% p.a."


def test_the_office_server_appends_the_users_words_to_a_slides_request(monkeypatch, tmp_path):
    from meshpool_harness.agent import office_jobs as OJ
    from meshpool_harness.agent import office_mcp_server as OS
    got = {}

    def start(engine, request, paths, root, scope="", model=None, **k):
        got["request"] = request
        return "j1", "refused"
    monkeypatch.setattr(OJ, "start", start)
    monkeypatch.setattr(OJ, "refusal_text", lambda jid: "refused")
    monkeypatch.setattr(OS, "_project", lambda: tmp_path)
    OS._CALL.asked = "Make a waterfall slide: 120 to 150, price +18"
    try:
        OS._engine("slides", "One waterfall slide, values in millions", [])
    finally:
        OS._CALL.asked = None
    task, words = UN.split_user_words(got["request"])
    assert task == "One waterfall slide, values in millions" and words.startswith("Make a waterfall slide")


def test_a_mekko_beside_its_argument_takes_two_thirds(tmp_path):
    """r4 re-run, item 4: the Mekko came as an exhibit beside its argument, in the left half."""
    s = {"archetype": "exhibit_argument", "title": "The North holds most of the region's online spend",
         "title_right": "Win the North first",
         "chart": dict(MEKKO["chart"]),
         "blocks": [{"text": "The North is the largest market", "bullets": ["Local players lead it"]}],
         "callout": {"bullets": ["Win the North first"]}}
    out = tmp_path / "m.pptx"
    R.render([s], str(out), carry=False)
    sl = Presentation(str(out)).slides[0]
    panel = next(sh for sh in sl.shapes if sh.name == "ov_ArgumentPanel")
    assert panel.left / 914400 > 0.6 * 13.333, panel.left / 914400
    s2 = dict(s, chart={"kind": "column", "categories": ["A", "B", "C"], "series": [{"name": "x", "values": [1, 2, 3]}]})
    R.render([s2], str(out), carry=False)
    panel = next(sh for sh in Presentation(str(out)).slides[0].shapes if sh.name == "ov_ArgumentPanel")
    assert panel.left / 914400 < 0.55 * 13.333
