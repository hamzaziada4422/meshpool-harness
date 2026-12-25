"""Two faults of a real-model run (Dec 2026, "a 6-slide deck on the Egypt fintech outlook"), fixed at their cause.
Stub models only.

1. P14: slide 5 drew a chart of company counts (UAE 15, Saudi Arabia 13, Egypt 10) and its bullets quoted funding
   ($282.3M, $6.8M, $71.4M, $16M). The writer's pre-check did not know the text-against-chart rule, so nothing asked
   before the draw; the figure sheet told every writer to quote the storyline's figures; six rewrites kept the bullets.
   Now the pre-check reads P14 on the slide JSON with the checker's own rule (one targeted retry), and a bullet the
   writer keeps goes to the footnotes in code, before every draw.
   25 Dec 2026: the rule itself was wrong. It took every other figure off a chart slide, and the amount a board had to
   approve went to a footnote. The title is held to the chart; beside it a sourced figure of something else may stand,
   and only one that reads as the chart's own ($765M beside a bar of 886.4) is a fault. The tests below say that.
2. P24: the closing page drew an "Owner and timing" column when ANY step had an owner, so rows 3 to 5 shipped blank
   (grounding takes out the owners and dates the sources do not give). Now the column is drawn only when every step
   fills it; an action table's owner or timing column with a hole goes the same way, its values footnoted.
"""
import copy
import json
import re
import sys
from pathlib import Path

import pytest
from pptx import Presentation

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from engines.forge import writer_rules as WR  # noqa: E402
from engines.forge.common import load_rules  # noqa: E402

R = load_rules()
IGNORE = re.compile(R["pptx"]["provenance"]["ignore_numbers"])

# slide 5 and slide 6 of the run, as the writer returned them (slides.json of the delivered draft)
FUNDING = {
    "node": "5", "archetype": "benchmark",
    "title": "Egypt's ten funded fintechs make a $10-25M ticket into a named winner a late, expensive position",
    "title_prov": ["F7", "F16"],
    "benchmark": {"companies": ["UAE", "Saudi Arabia", "Egypt"],
                  "panels": [{"title": "Companies on the Forbes Middle East Fintech 50, 2026", "unit": "companies",
                              "values": [15, 13, 10], "highlight": [2]}], "highlight": [2]},
    "takeaway": {"text": "**Ten Egyptian fintechs already sit on the Forbes Middle East Fintech 50**, behind the UAE's "
                         "15 and Saudi Arabia's 13", "prov": ["F7", "F16"]},
    "bullets": [
        {"text": "Egyptian fintechs raised **$282.3M in 2025 across 25 rounds**, a median disclosed round of **$6.8M**",
         "prov": ["F7", "F16"]},
        {"text": "**MNT-Halan's $71.4M led by CIB** was the largest round; **Khazna raised $16M** in February 2025",
         "prov": ["F7", "F16"]},
        {"text": "**Fawry ranks second, MNT-Halan third, Thndr sixth and Valu eighth** on the same list",
         "prov": ["F7", "F16"]}],
    "source": {"text": "African Startups, Egyptian fintech rounds 2025; Westpost, Forbes Middle East Fintech 50 2026",
               "prov": ["F7", "F16"]},
    "footnotes": ["Forbes Middle East Fintech 50 2026 counts companies per country."]}

CLOSING = {
    "node": "6", "archetype": "closing",
    "title": "Approve one acceptance target by 31 March 2027 and one lending target by 30 June 2027",
    "steps": [
        {"action": "Approve the two positions", "detail": "One merchant acceptance target, one lending target.",
         "owner": "Investment committee", "timing": "31 March 2027 and 30 June 2027"},
        {"action": "Diligence three shortlisted names", "detail": "Test merchant-book and credit-book quality.",
         "owner": "Diligence lead", "timing": "31 January 2027"},
        {"action": "Apply two gates to the lending ticket", "detail": "Invest only after the licences are issued."},
        {"action": "Do not issue consumer wallets", "detail": "Wallet-only models earn no fees."},
        {"action": "Back companies that already export", "detail": "Export revenue spreads one ticket."}],
    "source": {"text": "Egyptian fintech market outlook, recommendation"}}


def _render(slides, path):
    from engines.forge.render import render
    r = render(copy.deepcopy(slides), str(path), fix_labels=False)
    return json.loads(Path(r["provenance"]).read_text())


def _p14(path, prov) -> list[str]:
    from engines.forge.validate_pptx import validate
    res = validate(str(path), provenance=prov, render=False)
    return [f["message"] for f in res["failures"] if f["rule"] == "P14" and f["status"] == "fail"]


def _p24(path) -> list[str]:
    from engines.forge.visual_check import check
    return [f["message"] for f in check(str(path), {"stamps": []}) if f["rule"] == "P24" and f["status"] == "fail"]


def _texts(sl) -> dict:
    return {sh.name: sh.text_frame.text for sh in sl.shapes if sh.has_text_frame and sh.text_frame.text.strip()}


# ---------------------------------------------------------------------------------------- 1. text against the chart
def test_the_precheck_reads_p14_on_the_slide_json_as_the_checker_does_after_the_draw(tmp_path):
    found = dict(WR.unplotted(FUNDING))
    assert found == {("title",): ["25M"]}                  # money beside a chart of counts is no misread bar
    msgs = WR.precheck(FUNDING, "read")
    p14 = [m for m in msgs if m.startswith("[P14]")]
    assert p14 and WR.hard(p14) == p14                     # the checker's own rule: it triggers the one retry
    assert "25M" in p14[0] and "$71.4M" not in p14[0]
    out = tmp_path / "s5.pptx"                             # the same figures as the check after rendering
    msg = " ".join(_p14(out, _render([FUNDING], out)))
    assert "25M" in msg and not any(raw in msg for raw in ("$282.3M", "$6.8M", "$71.4M", "$16M")), msg
    assert WR.unplotted(dict(FUNDING, fixed=True)) == []   # a model page is traced cell by cell instead


def test_a_bullet_the_writer_keeps_goes_to_the_footnotes_and_the_slide_passes_p14_first_time(tmp_path):
    asked = []

    def stubborn(findings, slide):                         # fixes the title, keeps the bullet a reader takes for the bar
        asked.append(findings)
        return dict(slide, title=MARKET["title"])
    got, rep = WR.check_slide(dict(copy.deepcopy(MARKET), title="The market grows to $4,500M by 2034"), "read", R, "", retry=stubborn)
    assert len(asked) == 1 and any(f.startswith("[P14]") for f in asked[0])
    assert rep["retried"] and len(rep["moved"]) == 1 and "[P14]" in " ".join(rep["after_code"])
    assert [b["text"] for b in got["bullets"]] == [MARKET["bullets"][0]["text"], MARKET["bullets"][2]["text"]]
    assert got["footnotes"] == ["Alternative 2025 estimates sit lower at $765M (Research and Markets) and $750-800M (Africa Fin Forum)"]
    assert not any(f.startswith("[P14]") for f in rep["left"])
    out = tmp_path / "s3.pptx"
    assert _p14(out, _render([got], out)) == []
    assert "$765M" in _texts(Presentation(str(out)).slides[0]).get("Footnotes", "")   # sourced, still on the page


def test_the_funding_bullets_stay_beside_the_chart_of_companies(tmp_path):
    s = dict(copy.deepcopy(FUNDING), title="Egypt's ten listed fintechs make a ticket into a named winner a late position")
    assert WR.move_unplotted(s) == [] and s["bullets"] == FUNDING["bullets"]
    out = tmp_path / "s5.pptx"
    assert _p14(out, _render([s], out)) == []


def test_bullets_past_the_footnotes_the_page_prints_go_to_the_speaker_notes():
    s = copy.deepcopy(MARKET)
    s["bullets"].append({"text": "A third estimate for 2025 is $810M", "prov": ["F2"]})
    s["footnotes"] = ["One.", "Two."]
    moved = WR.move_unplotted(s)
    assert moved[0].startswith("to a footnote") and moved[1].startswith("to the notes")
    assert len(s["footnotes"]) == WR.NOTE_MAX and "$810M" in s["notes"]
    plotted = {"archetype": "bar_takeaway", "title": "North leads with $420m of revenue",
               "chart": {"kind": "bar", "categories": ["North", "South", "East"], "unit": "$m",
                         "series": [{"name": "Revenue", "values": [420, 310, 220]}]},
               "bullets": [{"text": "North is $110m ahead of the South"}, {"text": "The three regions sum to $950m"}]}
    assert WR.unplotted(plotted) == [] and WR.move_unplotted(plotted) == []   # differences and totals are on it


def test_an_unsourced_figure_is_not_hidden_in_a_footnote_and_a_moved_one_is_not_footnoted_twice():
    s = copy.deepcopy(MARKET)
    s["bullets"].append({"text": "A rival puts 2025 at $799M"})                 # no prov: a rework's invention
    WR.move_unplotted(s)
    assert any("$799M" in b["text"] for b in s["bullets"])                     # left for the grounding checks
    assert not any("$799M" in f for f in s["footnotes"])
    again = copy.deepcopy(MARKET)
    again["footnotes"] = ["Another estimate for 2025 is $765M"]
    again["bullets"].append({"text": "**Another estimate** for 2025 is $765M", "prov": ["F2"]})
    WR.move_unplotted(again)
    assert again["footnotes"].count("Another estimate for 2025 is $765M") == 1


def test_p14_no_longer_reads_a_rescaled_amount_as_a_small_ratio_of_two_bars():
    from engines.forge.validate_pptx import unplotted
    counts = [{"series": [{"values": [15.0, 13.0, 10.0]}], "categories": ["1", "2", "3", "4"], "formats": ["0"]}]
    A = R["pptx"]["agreement"]
    # $282.3M read as 0.2823bn sat within the small-number leeway of 13 / 50-ish ratios: it passed beside a count chart
    assert unplotted(counts, ["$282.3M", "$171.4M"], IGNORE, A) == ["$282.3M", "$171.4M"]
    money = [{"series": [{"values": [3400.0, 2950.0]}], "categories": ["2024", "2025"], "formats": ['"$"#,##0']}]
    assert unplotted(money, ["$3.4B", "$3.40bn", "$2,950m"], IGNORE, A) == []                  # scaled quotes still match
    pct = [{"series": [{"values": [0.084, 0.12, 0.2]}], "categories": ["A", "B", "C"], "formats": ["0%"]}]
    assert unplotted(pct, ["8%", "12.0%"], IGNORE, A) == []                                    # rounded shares still match
    small = [{"series": [{"values": [3.45, 2.1, 1.0]}], "categories": ["A", "B", "C"], "formats": ['0.0"x"']}]
    assert unplotted(small, ["3.4x"], IGNORE, A) == []                                         # as written, the leeway holds


def test_every_writer_is_told_where_a_figure_the_chart_does_not_plot_goes():
    blk = WR.block("read", "benchmark")
    assert "the title's figure is one the chart plots" in blk and "say what that figure is of" in blk
    sheet = WR.figure_sheet([{"node": "5", "archetype": "benchmark", "title": "Ten Egyptian fintechs are on the list",
                              "dashes": ["Egypt fintechs raised $282.3M in 2025 (F7)"]}])
    assert "fixes values, not where they go" in sheet and "title states what its chart plots" in sheet
    assert "except a figure a problem says to move or drop" in WR.RETRY


def test_a_build_keeps_a_sourced_figure_beside_a_chart_of_something_else_and_ships_no_p14(tmp_path, monkeypatch):
    from test_slides_resume import _Client, deck_env  # noqa: F401
    import engines.forge.build as B
    from engines.forge import common, validate_pptx
    from engines.forge import timeline as TLN

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0", "MH_TODAY": "2026-12-11"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    brief = ("Northwind revenue was $420m in the North, $310m in the South and $220m in the East in 2025; North grew "
             "18%. Group net debt was $640m at year end.")

    class Stubborn(_Client):                               # every write and every fix keeps the net-debt bullet
        def chat(self, *, model, messages, **kw):
            got = super().chat(model=model, messages=messages, **kw)
            out = json.loads(got["choices"][0]["message"]["content"])
            if isinstance(out, dict) and out.get("chart") and out.get("archetype") != "cover":
                out["bullets"] = [{"text": "North grew 18% on new stores"},
                                  {"text": "Group net debt was $640m at year end"}]
            return {"choices": [{"message": {"content": json.dumps(out)}}]}
    B.build(brief, str(tmp_path), 3, client=Stubborn(), task_id="t")
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert qa["rules"]["P14"] == "pass", [f["message"] for f in qa["failures"] if f["rule"] == "P14"]
    prs = Presentation(str(tmp_path / "deck.pptx"))
    body = [t for sl in list(prs.slides)[1:] for n, t in _texts(sl).items() if n != "Footnotes"]
    notes = [_texts(sl).get("Footnotes", "") for sl in list(prs.slides)[1:]]
    assert any("$640m" in t for t in body), body           # what the request gave stays where the reader sees it
    assert not any("$640m" in t for t in notes), notes


# ---------------------------------------------------------------------------------------- 2. the plan's columns
def test_the_next_steps_page_draws_no_owner_column_with_blank_rows(tmp_path):
    out = tmp_path / "s6.pptx"
    _render([CLOSING], out)
    assert _p24(out) == []
    sl = Presentation(str(out)).slides[0]
    heads = [sh.text_frame.text for sh in sl.shapes if sh.name.startswith("role_subtitle_Head")]
    assert "Owner and timing" not in heads and "What it involves" in heads
    t = _texts(sl)
    assert "Investment committee · 31 March 2027 and 30 June 2027" in t["Action1"]   # under its own action
    assert "Diligence lead · 31 January 2027" in t["Action2"]
    assert not [n for n in t if n.startswith("When")]
    assert t["Action3"] == "Apply two gates to the lending ticket"                   # nothing made up


def test_the_next_steps_page_keeps_the_column_when_every_step_fills_it(tmp_path):
    s = copy.deepcopy(CLOSING)
    s["steps"] = s["steps"][:2]
    out = tmp_path / "s6.pptx"
    _render([s], out)
    assert _p24(out) == []
    t = _texts(Presentation(str(out)).slides[0])
    assert "Owner and timing" in t.values() and t["When2"] == "Diligence lead\n31 January 2027"


@pytest.mark.parametrize("filled", [1, 2])
def test_an_action_table_drops_an_owner_or_timing_column_it_cannot_fill(tmp_path, filled):
    rows = [["Approve the positions", "Two tickets", "Investment committee", "31 March 2027"],
            ["Diligence three names", "One shortlist", "Diligence lead", "31 January 2027"],
            ["Gate the lending ticket", "Licences first", "", ""],
            ["Do not issue wallets", "No wallet-only models", "", ""]]
    for r in rows[filled:2]:
        r[2] = r[3] = ""
    s = {"archetype": "table_focus", "title": "Approve the two positions and start diligence on three names",
         "table": {"columns": ["Next step", "What it involves", "Owner", "Timing"], "rows": rows},
         "takeaway": {"text": "Two positions, one shortlist"}, "source": {"text": "Request"}}
    out = tmp_path / "t.pptx"
    _render([s], out)
    assert _p24(out) == []
    sl = Presentation(str(out)).slides[0]
    tb = next(sh for sh in sl.shapes if getattr(sh, "has_table", False) and sh.has_table).table
    assert [c.text for c in tb.rows[0].cells] == ["Next step", "What it involves"]
    assert all(c.text.strip() for r in tb.rows for c in r.cells)
    assert "Owner: Investment committee for Approve the positions" in _texts(sl)["Footnotes"]   # nothing sourced lost


def test_an_action_table_keeps_owner_and_timing_filled_in_every_row(tmp_path):
    s = {"archetype": "table_focus", "title": "Approve the two positions and start diligence on three names",
         "table": {"columns": ["Next step", "What it involves", "Owner", "Timing"],
                   "rows": [["Approve the positions", "Two tickets", "Investment committee", "31 March 2027"],
                            ["Diligence three names", "One shortlist", "Diligence lead", "31 January 2027"],
                            ["Gate the lending ticket", "Licences first", "Investment committee", "30 June 2027"]]},
         "takeaway": {"text": "Two positions, one shortlist"}, "source": {"text": "Request"}}
    out = tmp_path / "t.pptx"
    _render([s], out)
    tb = next(sh for sh in Presentation(str(out)).slides[0].shapes if getattr(sh, "has_table", False)
              and sh.has_table).table
    assert [c.text for c in tb.rows[0].cells] == ["Next step", "What it involves", "Owner", "Timing"]


def test_a_table_that_falls_back_to_text_never_prints_a_label_with_nothing_after_it():
    from engines.forge.render import fallback
    s = {"archetype": "table_focus", "title": "Three steps",
         "table": {"columns": ["Next step", "Budget", "Note"],
                   "rows": [["Approve", "$10m", ""], ["Diligence", "", ""], ["Gate", "", "Licences first"]]}}
    got = fallback(copy.deepcopy(s))
    lines = [b["text"] for b in got["blocks"][0]["bullets"]]
    assert lines == ["**Approve**: Budget $10m", "**Diligence**", "**Gate**: Note Licences first"], lines


def test_the_add_table_tool_says_which_cells_it_left_blank(tmp_path, monkeypatch):
    from test_office_edit_helpers import _deck
    from engines.forge import edits as E
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    rows = [["Next step", "Owner", "Timing"], ["Approve", "Investment committee", "31 March 2027"],
            ["Diligence", "Diligence lead"], ["Gate the lending ticket", "", ""]]
    r = E.add_table(str(_deck(tmp_path / "a.pptx")), 1, rows, 0.5, 1.5, 9, 3)
    assert r["blank"] == {"Owner": [3], "Timing": [2, 3]}
    full = E.add_table(str(_deck(tmp_path / "b.pptx")), 1, rows[:2], 0.5, 1.5, 9, 3)
    assert full["blank"] == {}
    _deck(tmp_path / "d.pptx")
    out, failed = O.add_table("d.pptx", 1, rows)
    assert not failed and "Blank cells: row 3 of 'Owner'; rows 2, 3 of 'Timing'" in out and "drop that column" in out
    out, failed = O.add_table("d.pptx", 1, rows[:2])
    assert not failed and "Blank cells" not in out


# ---------------------------------------------------------------------------------------- 3. what the check says
# slide 3 of the run's first deck: a market-size chart in $M, and bullets quoting wallets and other estimates
MARKET = {
    "node": "2", "archetype": "column_trend",
    "title": "The market grows to $3,125.2M by 2034, but the 2026-2028 pool is acceptance and lending",
    "title_prov": ["F2"], "subtitle": "Egypt fintech market size, USD millions, 2025 and 2034 (IMARC estimate)",
    "chart": {"kind": "column", "categories": ["2025", "2034"],
              "series": [{"name": "Market size", "values": [886.4, 3125.2]}], "unit": "$M", "decimals": 1,
              "cagr": {"from": "2025", "to": "2034", "style": "arrow"}},
    "takeaway": {"text": "The 14.58% CAGR is a market-size rate, not an investor return", "prov": ["F2"]},
    "bullets": [
        {"text": "**46.3M active mobile wallets** are already issued, so the base is built", "prov": ["F2"]},
        {"text": "Alternative 2025 estimates sit lower at **$765M** (Research and Markets) and **$750-800M** (Africa "
                 "Fin Forum)", "prov": ["F2"]},
        {"text": "The 2034 figure is a forecast, so the decision rests on the **2% purchase share**", "prov": ["F2"]}],
    "source": {"text": "IMARC, Egypt Fintech Market (2025-08-22)", "prov": ["F2"]}}


def test_p14_names_the_slide_each_figure_and_the_chart_value_beside_it(tmp_path):
    out = tmp_path / "s3.pptx"
    msgs = _p14(out, _render([MARKET], out))
    assert len(msgs) == 1 and msgs[0].startswith("Slide 1: "), msgs
    assert "46.3M" not in msgs[0]                          # wallets, not the size of the market
    for said in ("$765M (nearest chart value 886.4)", "800M (nearest chart value 886.4)", "The chart plots 886.4, 3,125.2"):
        assert said in msgs[0], (said, msgs[0])
    out5 = tmp_path / "s5.pptx"                            # the funding page: counts on the chart, money in the text
    m5 = " ".join(_p14(out5, _render([FUNDING], out5)))
    assert "25M (nearest chart value 15)" in m5 and "$71.4M" not in m5 and "$16M" not in m5, m5
    assert "The chart plots 15, 13, 10" in m5
    assert "the chart plots 15, 13, 10" in " ".join(WR.precheck(FUNDING, "read"))   # the writer is told the same


def test_the_market_page_passes_p14_once_its_unplotted_bullets_are_footnotes(tmp_path):
    s = copy.deepcopy(MARKET)
    assert [p for p, _ in WR.unplotted(s)] == [("bullets", 1, "text")]
    assert len(WR.move_unplotted(s)) == 1
    assert [b["text"] for b in s["bullets"]] == [MARKET["bullets"][0]["text"], MARKET["bullets"][2]["text"]]
    out = tmp_path / "s3.pptx"
    assert _p14(out, _render([s], out)) == []
    assert "$765M" in _texts(Presentation(str(out)).slides[0]).get("Footnotes", "")


# ---------------------------------------------------------------------------------------- 4. blank cells the plan fills
ACTIONS = {
    "archetype": "table_focus", "title": "Approve the two positions and start diligence on three names",
    "table": {"columns": ["Next step", "Owner", "Timing", "Budget ($m)"], "keep_table": True,
              "rows": [{"Next step": "Approve the positions", "Owner": "Investment committee",
                        "Timing": "31 March 2027", "Budget ($m)": "10"},
                       ["Diligence three names", {"text": "Diligence lead"}, {"value": "31 January 2027"}, {"value": 0}],
                       ["Gate the lending ticket", "Investment committee", "30 June 2027", 0]]},
    "takeaway": {"text": "Two positions, one shortlist"}, "source": {"text": "Request"}}


def _table_cells(path) -> list[list[str]]:
    tb = next(sh for sh in Presentation(str(path)).slides[0].shapes if getattr(sh, "has_table", False)
              and sh.has_table).table
    return [[c.text for c in r.cells] for r in tb.rows]


def test_a_row_written_as_a_dict_and_a_zero_draw_every_cell_the_plan_fills(tmp_path):
    from engines.forge.validate_pptx import plan_cell_gaps
    out = tmp_path / "t.pptx"
    prov = _render([ACTIONS], out)
    assert _table_cells(out) == [["Next step", "Owner", "Timing", "Budget ($m)"],
                                 ["Approve the positions", "Investment committee", "31 March 2027", "10"],
                                 ["Diligence three names", "Diligence lead", "31 January 2027", "0"],
                                 ["Gate the lending ticket", "Investment committee", "30 June 2027", "0"]]
    assert prov["plan"]["1"][0]["rows"][0] == ["Approve the positions", "Investment committee", "31 March 2027", "10"]
    assert plan_cell_gaps(str(out), prov["plan"]) == []


def test_the_build_check_fails_a_table_cell_left_blank_where_the_plan_has_data(tmp_path):
    from engines.forge.validate_pptx import validate
    out = tmp_path / "t.pptx"
    prov = _render([ACTIONS], out)
    prs = Presentation(str(out))                           # a drawing that lost a value the plan gives
    tb = next(sh for sh in prs.slides[0].shapes if getattr(sh, "has_table", False) and sh.has_table).table
    tb.cell(2, 1).text_frame.paragraphs[0].runs[0].text = ""
    prs.save(str(out))
    res = validate(str(out), provenance=prov, render=False)
    bad = [f for f in res["failures"] if f.get("check") == "plan_cell_blank" and f["status"] == "fail"]
    assert res["rules"]["P24"] == "fail" and len(bad) == 1, res["failures"]
    msg = bad[0]["message"]
    assert msg.startswith("Slide 1: ") and "'Owner'" in msg and "'Diligence three names'" in msg, msg
    assert "the plan gives 'Diligence lead'" in msg


def test_the_check_reads_the_next_steps_grid_and_a_blank_grid_box_against_the_plan(tmp_path):
    from engines.forge.validate_pptx import plan_cell_gaps
    s = copy.deepcopy(CLOSING)
    s["steps"] = s["steps"][:2]                            # every step has an owner: the column is drawn
    out = tmp_path / "s6.pptx"
    prov = _render([s], out)
    assert plan_cell_gaps(str(out), prov["plan"]) == []
    prs = Presentation(str(out))
    when2 = next(sh for sh in prs.slides[0].shapes if sh.name == "When2")
    when2._element.getparent().remove(when2._element)     # the column drawn with step 2's cell left out
    prs.save(str(out))
    got = plan_cell_gaps(str(out), prov["plan"])
    assert len(got) == 1 and "step 2 ('Diligence three shortlisted names')" in got[0]["message"]
    assert "the plan gives 'Diligence lead · 31 January 2027'" in got[0]["message"]
    out5 = tmp_path / "s6b.pptx"                           # the run's page: steps 3 to 5 have no owner in the plan
    prov5 = _render([CLOSING], out5)
    assert plan_cell_gaps(str(out5), prov5["plan"]) == []
    blank = {"1": [{"kind": "table", "columns": ["Next step", "Owner"], "rows": [["Approve", "Investment committee"]]}]}
    prs = Presentation(str(out5))
    prs.slides[0].shapes.add_textbox(0, 0, 100, 100).name = "Column1"   # a grid box drawn empty
    prs.save(str(out5))
    got = plan_cell_gaps(str(out5), blank)
    assert got and "the box Column1 is blank and the plan's row 1 gives 'Approve'" in got[0]["message"]


def test_a_build_whose_writer_gives_table_rows_as_dicts_ships_them_in_full(tmp_path, monkeypatch):
    from test_slides_resume import _Client  # noqa: F401
    import engines.forge.build as B
    from engines.forge import common, validate_pptx
    from engines.forge import timeline as TLN

    def no_soffice(*a, **k):
        raise FileNotFoundError("soffice is not started in these tests")
    monkeypatch.setattr(common, "soffice_convert", no_soffice)
    monkeypatch.setattr(validate_pptx, "soffice_convert", no_soffice)
    for k, v in {"MH_LIBRARY_THUMBS": "0", "MH_FETCH_LOGOS": "0", "MH_DOSSIER": "0", "MH_TODAY": "2026-12-11"}.items():
        monkeypatch.setenv(k, v)
    monkeypatch.delenv("MH_RESUME", raising=False)
    monkeypatch.setattr(TLN, "_wait", lambda s: None)
    monkeypatch.setattr(B, "MODEL", "main")
    monkeypatch.setattr(B, "STORY_MODEL", "main")
    brief = "Northwind revenue was $420m in the North, $310m in the South and $220m in the East in 2025; North grew 18%."

    class Dicts(_Client):                                  # every table row written as a dict of its headings
        def chat(self, *, model, messages, **kw):
            got = super().chat(model=model, messages=messages, **kw)
            out = json.loads(got["choices"][0]["message"]["content"])
            if isinstance(out, dict) and out.get("chart") and out.get("archetype") != "cover":
                out = {k: v for k, v in out.items() if k not in ("chart", "bullets")}
                out.update(archetype="table_focus", bullets=[{"text": "North leads the three regions"}],
                           table={"columns": ["Region", "Revenue 2025 ($m)"], "keep_table": True,
                                  "rows": [{"Region": r, "Revenue 2025 ($m)": v}
                                           for r, v in (("North", 420), ("South", 310), ("East", 220))]})
            return {"choices": [{"message": {"content": json.dumps(out)}}]}
    B.build(brief, str(tmp_path), 3, client=Dicts(), task_id="t")
    qa = json.loads((tmp_path / "qa.json").read_text())
    assert not [f for f in qa["failures"] if f.get("check") == "plan_cell_blank"], qa["failures"]
    tables = [[c.text for r in sh.table.rows for c in r.cells] for sl in Presentation(str(tmp_path / "deck.pptx")).slides
              for sh in sl.shapes if getattr(sh, "has_table", False) and sh.has_table]
    assert tables and all(all(t) for t in tables), tables
    assert any("North" in t and "420" in t for t in tables), tables
