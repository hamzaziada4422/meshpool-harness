"""D5, second review: a wrong verdict is worse than none. "Not on track" was green, a high impact red, a saved cost red,
because one word was read and the words around it were not, or because the page's title was asked what a chart measures."""
import json
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import meaning as MG
from engines.forge import quantifiers as Q
from engines.forge import render as R
from test_status_colours_d5 import _body, _chart, _draw, _hue, _paint, _series, _table

MASTERS = Path(__file__).resolve().parents[2] / "testkit" / "masters"


def _kinds(names, *about):
    got = MG.statuses(names, *about)
    return got and [k for k, _ in got]


def _marks(cols, rows, *head):
    """The level of each cell of the last column, or None."""
    got = MG.mark_cells(cols, rows, *head)[1]
    return [got.get((i, len(cols) - 1)) for i in range(len(rows))]


# ------------------------------------------------------------------ a "not" turns a status round
@pytest.mark.parametrize("said, want", [
    ("Not on track", "bad"), ("Not yet on schedule", "bad"), ("Isn't on track", "bad"), ("Will not be on time", "bad"), ("Not achieved", "bad"),
    ("Not at risk", "good"), ("No longer at risk", "good"), ("Not delayed", "good"), ("No longer overdue", "good"),
    ("Was delayed, now on track", "good"), ("Nearly on track", "warn"), ("Not fully compliant", "warn"),
    ("Not complete", "quiet"), ("Not yet started", "quiet"),                         # still open: no failure
    ("On track", "good"), ("Projects on track", "good"), ("On track but at risk from strikes", "warn"),
    ("ليس على المسار", "bad"), ("ليست في خطر", "good"), ("لم يعد في خطر", "good"), ("على المسار", "good"), ("غير مكتمل", "quiet"),
    ("لا يزال خارج المسار", "bad")])                                                  # "is still off track": no "not" in it
def test_the_words_before_a_status_count(said, want):
    assert (MG.level(said) or [None])[0] == want


def test_series_and_cells_that_say_not():
    assert _kinds(["Not on track", "At risk", "On track"]) == ["bad", "warn", "good"]
    assert _kinds(["Not overdue", "Overdue"], "Loans") == ["good", "bad"]
    assert _marks(["Stream", "Status"], [["A", "Not on track"], ["B", "On track"], ["C", "At risk"]]) == ["bad", "good", "warn"]


def test_dots_typed_by_hand_and_letters_under_rag_are_read_and_marked_once(tmp_path):
    names = ["\U0001f7e2 Green", "\U0001f7e1 Amber", "\U0001f534 Red"]
    _, sl, th = _draw([_chart("stacked_bar", ["North", "South"], [(n, [4, 3]) for n in names])], tmp_path)
    assert {n: _hue(_paint(x, th)) for n, x in _series(sl).items()} == {"● Green": "green", "▲ Amber": "amber", "■ Red": "red"}
    rows, _ = MG.mark_cells(["Site", "Status"], [["A", names[0]], ["B", "\U0001f534"]])
    assert [r[1] for r in rows] == ["● Green", "■"]
    rows, _ = MG.mark_cells(["Site", "RAG"], [["Leeds", "G"], ["Lille", "A"], ["Porto", "R"]])
    assert [r[1] for r in rows] == ["● G", "▲ A", "■ R"]
    assert not MG.mark_cells(["Class", "Grade"], [["1", "A"], ["2", "R"]])[1]


# ------------------------------------------------------------------ high is good or bad only of what it rates
@pytest.mark.parametrize("cols, rows, title", [
    (["Initiative", "Impact", "Ease", "Risk"], [["Reprice", "High", "High", "Low"], ["Merge depots", "Medium", "Low", "High"], ["Drop SKUs", "Low", "High", "Low"]], ""),
    (["Initiative", "Impact", "Effort"], [["Reprice", "High", "Low"], ["Merge depots", "Medium", "High"]], "Three low-risk moves pay back in a year"),
    (["Option", "Main risk", "Impact"], [["Lease", "Rent goes up", "High"], ["Buy", "Rates go up", "Low"]], ""),
    (["Channel", "Media exposure"], [["Radio", "High"], ["Press", "Low"]], ""),
    (["Supplier", "Quality issues"], [["Acme", "High"], ["Beta", "Low"]], "")])
def test_a_high_impact_is_not_bad_news_outside_a_list_of_risks(cols, rows, title):
    got = MG.mark_cells(cols, rows, "Assessment", title)[1]
    assert not [k for k in got if cols[k[1]] != "Risk"]


@pytest.mark.parametrize("cols, row", [
    (["Risk", "Likelihood", "Impact", "Rating", "Action"], ["Boiler failure", "High", "Low", "Medium", "Replace two boilers"]),
    (["No.", "Risk", "Probability", "Impact"], ["1", "Gas supply is cut", "Low", "High"]),
    (["Project", "Risk", "Likelihood", "Impact"], ["Tunnel", "Permits come late", "Medium", "High"])])
def test_in_a_list_of_risks_impact_and_likelihood_are_bad(cols, row):
    want = {"High": "bad", "Medium": "warn", "Low": "good"}
    turn = {"High": "Low", "Medium": "High", "Low": "High"}
    rows = [row, [turn.get(v, v) for v in row]]
    got = MG.mark_cells(cols, rows)[1]
    assert {j: got.get((0, j)) for j, v in enumerate(row) if v in want} == {j: want[v] for j, v in enumerate(row) if v in want}


@pytest.mark.parametrize("head, want", [
    ("Win probability", ["good", "warn", "bad"]), ("Probability of success", ["good", "warn", "bad"]), ("Probability", [None] * 3),
    ("Probability of default", ["bad", "warn", "good"]), ("Compliance risk", ["bad", "warn", "good"]), ("Risk maturity", ["good", "warn", "bad"]),
    ("Risk appetite", [None] * 3), ("Level of confidence", ["good", "warn", "bad"])])
def test_the_heading_says_which_way_is_good(head, want):
    assert _marks(["Deal", head], [["A", "High"], ["B", "Medium"], ["C", "Low"]]) == want


@pytest.mark.parametrize("measured, title, want", [
    ("Loans by income group", "Low-income borrowers carry most of the default risk", None),
    ("Loans by income group. Low-income borrowers carry most of the default risk", "", None),
    ("Customers by value tier", "Low-value customers carry the churn risk", None),
    ("Default risk, % of loans", "", None), ("Number of pupils at risk", "", None), ("Satisfaction, score out of ten", "", None),
    ("Suppliers by risk rating, number", "", ["bad", "warn", "good"]), ("Defects by site and severity", "", ["bad", "warn", "good"]),
    ("Open risks by quarter", "", ["bad", "warn", "good"]), ("الموردون حسب مستوى المخاطر", "", ["bad", "warn", "good"])])
def test_high_medium_low_take_their_meaning_from_the_line_that_names_the_scale(measured, title, want):
    assert _kinds(["High", "Medium", "Low"], measured, title) == want
    assert _kinds(["High-risk loans", "Medium-risk loans", "Low-risk loans"], measured, title) == ["bad", "warn", "good"]


# ------------------------------------------------------------------ which way a measure should go
@pytest.mark.parametrize("name, want", [
    ("Cost savings", 1), ("Waste recycled", 1), ("Complaints resolved in five days", 1), ("Debt repaid", 1), ("Emissions avoided", 1),
    ("Avoided emissions", 1), ("Reduction in energy costs", 1), ("Cost reduction", 1), ("Accident-free days", 1), ("خفض التكاليف", 1),
    ("Sales lost", -1), ("Lost revenue", -1), ("Lost-time injuries", -1), ("Fall in profit", -1), ("Energy costs", -1), ("Fuel and energy costs", -1), ("Cost of sales", -1),
    ("Cost to income ratio", -1), ("Number of complaints", -1), ("Staff costs as % of revenue", -1), ("تكلفة الطاقة", -1),
    ("Sales and marketing costs", -1), ("Revenue growth", 1), ("Return on equity", 1), ("Calls answered in time", 1), ("Profit before tax", 1),
    ("Operating profit, USD million", 1), ("Sales index, 2021 = 100", 1), ("صافي الربح", 1),
    ("Sales returns", 0), ("Order backlog", 0), ("Tax collected", 0), ("Days without an accident", 0), ("Costs fell as sales rose", 0),
    ("Three mills cut water use while sales grew", 0), ("Revenue at risk", 0), ("Costs and revenue", 0), ("Water use", 0)])
def test_a_measure_is_judged_by_its_whole_name(name, want):
    assert MG.good_up(name) == want


def test_a_name_that_speaks_of_no_measure_leaves_it_to_the_line_that_does():
    assert MG.good_up("USD million", "Operating profit by division") == 1
    assert MG.good_up("Change", "Water use and sales") == 0
    assert MG.good_up("Sales returns", "Sales, USD million") == 0                      # named, and not known: nobody else is asked


def test_improvements_in_a_trend_column_are_green():
    rows = [["Cost savings", "▲ 12%"], ["Waste recycled", "▲ 9%"], ["Debt repaid", "▲ 3%"], ["Sales returns", "▲ 4%"], ["Costs", "▲ 2%"]]
    assert _marks(["Measure", "Change"], rows) == ["good", "good", "good", "quiet", "bad"]


@pytest.mark.parametrize("name, subtitle, title", [
    ("Change in water use", "Change in water use, 2022 to 2025, %", "Three mills cut water use while sales grew"),
    ("Headcount change", "Headcount, change on 2024", "Headcount fell in two units as productivity rose"),
    ("Change", "Change since 2022, %", "Every plant cut water use while sales grew")])
def test_a_cut_that_is_good_news_is_not_red_whatever_the_title_adds(name, subtitle, title, tmp_path):
    s = _chart("column", ["Mill A", "Mill B", "Mill C", "Mill D"], [(name, [-31, -24, -12, 6])], "%", title=title, subtitle=subtitle)
    _, sl, th = _draw([s], tmp_path)
    ser = next(iter(_series(sl).values()))
    assert "red" not in [_hue(_paint(ser, th, j)) for j in range(4)]
    chart = {"kind": "column", "categories": ["A"], "series": [{"name": name, "values": [-3]}]}
    assert not MG.read(chart, title).point                                              # the title given as the measure: no red either


def test_savings_in_an_energy_bridge_are_not_red(tmp_path):
    s = _chart("waterfall", ["2022", "Heat recovery", "LED lighting", "New line", "2025"], [("Energy use", [90, -20, -8, 5, 67])], "GWh",
               title="Heat recovery cut energy use while sales grew", subtitle="Energy use, GWh", arche="waterfall_bridge")
    _, sl, th = _draw([s], tmp_path)
    ser = next(x for n, x in _series(sl).items() if n == "Energy use")
    assert "red" not in [_hue(_paint(ser, th, j)) for j in range(5)]


def test_the_subtitle_still_says_what_is_lost(tmp_path):
    s = _chart("column", ["Foods", "Drinks", "Travel"], [("USD million", [84, 52, -22])], "$M", title="Travel is the one to fix",
               subtitle="Operating profit by division, 2025")
    _, sl, th = _draw([s], tmp_path)
    ser = next(iter(_series(sl).values()))
    assert [_hue(_paint(ser, th, j)) for j in range(3)] == ["other", "other", "red"]


# ------------------------------------------------------------------ test results, and names that only look like a word of ours
@pytest.mark.parametrize("names, about, want", [
    (["Tested positive", "Tested negative"], "Malaria tests, thousand", None), (["Positive", "Negative"], "HIV tests", None),
    (["Rh positive", "Rh negative"], "Blood stock", None), (["Positive", "Negative"], "Animals, thousand", None),
    (["Positive", "Neutral", "Negative"], "Reviews", ["good", "quiet", "bad"]), (["Positive", "Negative"], "Customer feedback", ["good", "bad"]),
    (["Pass", "Fail"], "Test results", ["good", "bad"]), (["Critical", "Other"], "Minerals", None), (["Poor", "Other"], "Households", None)])
def test_positive_is_good_only_of_an_opinion(names, about, want):
    assert _kinds(names, about) == want


def test_a_column_of_blood_tests_is_not_marked():
    assert _marks(["Patient", "Test result"], [["A", "Positive"], ["B", "Negative"]]) == [None, None]
    assert _marks(["Shop", "Feedback"], [["A", "Positive"], ["B", "Negative"]]) == ["good", "bad"]


@pytest.mark.parametrize("names", [["Walmart", "Target", "Costco"], ["Monthly plan", "Annual plan"]])
def test_a_shop_named_target_is_not_a_plan(names):
    look = MG.read({"kind": "line", "categories": ["a", "b"], "series": [{"name": n, "values": [1, 2]} for n in names]})
    assert not look.dash and not look.fill


# ------------------------------------------------------------------ a table that goes on overleaf is marked once
RISKS = [[f"{what} {k}", ("High", "Medium", "Low")[k % 3], "Agree the plan with the owner"] for k, what in
         enumerate(["Cost overrun", "Profit warning", "Boiler failure", "Staff strike", "Data loss", "Late permits"] * 4)]
WANT = {"High": "■ High", "Medium": "▲ Medium", "Low": "● Low"}


def test_a_marked_cell_read_again_keeps_its_mark():
    rows, got = MG.mark_cells(["Risk", "Risk rating"], [["Cost overrun", "Medium"], ["Profit warning", "Medium"]])
    assert MG.mark_cells(["Risk", "Risk rating"], rows) == (rows, got) and set(got.values()) == {"warn"}


def _hues(prs):
    """{rating: the colours of its marks} over every table of the deck, and how many rows it has."""
    from test_status_colours_d5 import _cell_hue, target_theme
    seen, n = {}, 0
    for sl in prs.slides:
        if any(sh.has_table for sh in sl.shapes):
            for r, row in enumerate(_body(sl)[1:], 1):
                n += 1
                seen.setdefault(row[1], set()).add(_cell_hue(sl, target_theme(sl), r, 1))
    return seen, n


def test_the_second_page_of_a_table_is_marked_like_the_first(tmp_path):
    from engines.forge.strict import render_strict
    want = {"■ High": {"red"}, "▲ Medium": {"amber"}, "● Low": {"green"}}
    slide = _table(["Risk", "Risk rating", "Action"], RISKS, title="Eight risks need action", subtitle="Risk register")
    render_strict([json.loads(json.dumps(slide))], str(tmp_path / "s.pptx"), str(MASTERS / "hrc_master.pptx"),
                  (MASTERS / "HRC_rules.md").read_text(encoding="utf-8"), date="4 December 2026")
    prs = Presentation(str(tmp_path / "s.pptx"))
    assert _hues(prs) == (want, len(RISKS)) and sum(any(sh.has_table for sh in sl.shapes) for sl in prs.slides) > 1
    R.render([json.loads(json.dumps(slide))], str(tmp_path / "r.pptx"), carry=True, fix_labels=False)
    prs = Presentation(str(tmp_path / "r.pptx"))
    assert _hues(prs) == (want, len(RISKS)) and sum(any(sh.has_table for sh in sl.shapes) for sl in prs.slides) > 1


def test_the_last_row_alone_overleaf_keeps_its_reading():
    """One "Complete" under "Gate" is no status column by itself; as the rest of one it is."""
    cols, rows = ["Work", "Gate"], [["A", "Complete"], ["B", "Delayed"], ["C", "Complete"]]
    _, got = MG.mark_cells(cols, rows)
    rest, known = MG.carried(rows, got, 2)
    assert rest == [["C", "Complete"]] and MG.mark_cells(cols, rest, known=known) == ([["C", "● Complete"]], {(0, 1): "good"})


# ------------------------------------------------------------------ the checks on a built deck know the marks
def test_a_false_share_claim_is_caught_on_a_status_chart(tmp_path):
    names = [("Green", [9]), ("Amber", [6]), ("Red", [5])]
    for mark in (("", "", ""), ("● ", "▲ ", "■ ")):
        chart = {"kind": "stacked_bar", "categories": ["Sites"], "series": [{"name": m + n, "values": v} for m, (n, v) in zip(mark, names)]}
        assert len(Q.title_issues("Most projects are red", chart)) == 1
        assert not Q.title_issues("A quarter of projects are red", chart)
    s = _chart("stacked_bar", ["North", "South"], [("Green", [5, 4]), ("Amber", [3, 3]), ("Red", [2, 3])], title="Most projects are red")
    _draw([s], tmp_path)
    assert [f["check"] for f in Q.deck_failures(str(tmp_path / "d.pptx"))] == ["title_share"]
    from engines.forge.codedeck import slide_dicts
    part = next(p for p in slide_dicts(tmp_path / "d.pptx")[0]["parts"] if p["type"] == "chart")
    assert [x["name"] for x in part["chart"]["series"]] == ["Green", "Amber", "Red"]


def test_a_share_claim_on_a_status_doughnut_is_checked_too(tmp_path):
    s = _chart("doughnut", ["On track", "At risk", "Delayed"], [("Share", [61, 27, 12])], "%", title="Most projects are delayed")
    _draw([s], tmp_path)
    assert [f["check"] for f in Q.deck_failures(str(tmp_path / "d.pptx"))] == ["title_share"]
