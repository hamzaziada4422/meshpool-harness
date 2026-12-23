"""Judgement pages, the second round: the row a title marks is the one it prefers and never the loser, both axes of a risk
map share one scale, a weighted score counts every criterion on one scale, and points stand where their values put them,
whole and in front. Renderer only: no model, no LibreOffice."""
import re

import pytest

from engines.forge import judgement as J
from engines.forge import render as R
from engines.forge.diagrams import riskmap as K
from tests.test_judgement_pages import _alt, _ball, _draw, _grid, _harvey, _named, _surface, _text

ERP = ["Upgrade current system", "Cloud ERP suite", "Best-of-breed stack", "Build in house"]
V = ["Vendor A", "Vendor B", "Vendor C"]
HEAT = ["Air-source heat pump", "Ground-source heat pump", "Gas boiler"]
ENTRY = ["فتح فروع مملوكة", "شراكة محلية", "امتياز تجاري", "الاستحواذ على منافس"]


# ------------------------------------------------------------------ the marked row

@pytest.mark.parametrize("title,labels", [
    ("Building in house is the slowest and most expensive route", ERP), ("Stop building in house: the cloud wins", ERP),
    ("Cloud ERP is not ready for the plants", ERP), ("Best-of-breed stack takes three years to connect", ERP),
    ("Cloud ERP suite ranks last on speed and first on cost", ERP),
    ("Vendor C should be excluded from the shortlist", V), ("Vendor A is the most expensive of the three", V),
    ("Vendor A costs twice as much as the others", V), ("Vendor C meets only one of four criteria", V),
    ("Vendor A has the highest five-year cost", V), ("Vendor C leads to higher costs", V), ("Vendor A is outscored by Vendor B", V),
    ("The board should not choose Vendor B", V), ("The board should choose between Vendor A and Vendor B", V), ("Is Vendor B the best choice?", V),
    ("Vendor A wins on price but fails on security", V), ("The board must choose this month: Vendor C raises its prices in May", V),
    ("Gas boilers cost households the most", HEAT), ("الاستحواذ على منافس هو الأبطأ والأكثر تكلفة", ENTRY)])
def test_a_title_that_only_names_an_option_marks_no_row(title, labels):
    assert J.named_row(title, labels) is None


@pytest.mark.parametrize("title,labels,row", [
    ("Option A is cheapest, yet Option B wins on scale", ["A. Export only", "B. Co-manufacturer", "C. Own plant"], 1),
    ("The board should choose Vendor B", V, 1), ("Vendor B: the best fit for all four plants", V, 1),
    ("Choose the cloud ERP suite over building in house", ERP, 1), ("The best-of-breed stack is the best fit for four plants", ERP, 2),
    ("Vendor A has the highest weighted score", V, 0), ("Air-source heat pumps are the best choice for most homes", HEAT, 0),
    ("نوصي باختيار شراكة محلية", ENTRY, 1), ("المورد ب هو الأفضل", ["المورد أ", "المورد ب"], 1)])
def test_a_title_that_prefers_an_option_marks_it(title, labels, row):
    assert J.named_row(title, labels) == row


def test_the_scores_overrule_a_claim_to_lead_but_not_a_recommendation():
    marks = [20.0, 80.0, 60.0]
    assert J.named_row("Vendor A wins on price", V, marks, True) is None
    assert J.named_row("Vendor B scores highest", V, marks, True) == 1
    assert J.named_row("We recommend Vendor A", V, marks, True) == 0


def test_the_losing_option_looks_like_the_others(tmp_path):
    rows = [{"label": n, "scores": v} for n, v in zip(ERP, ([3, 4, 1, 2], [3, 3, 3, 4], [1, 1, 4, 2], [0, 0, 4, 1]))]
    _, sl = _draw(tmp_path, _grid("Building in house is the slowest and most expensive route", _harvey(rows)))
    assert len({_surface(sh) for sh in _named(sl, "ov_HvCell")}) == 1


# ------------------------------------------------------------------ scores

SEVEN = ["Land", "Power", "Water", "Roads", "Permits", "Port access", "Labour cost"]
SITES = [{"label": "Tanta", "scores": [2, 2, 2, 2, 2, 2, 4]}, {"label": "Suez", "scores": [4, 4, 4, 4, 4, 4, 0]}]


def _totals(sl):
    return [sh.text_frame.text for sh in _named(sl, "ov_HvTotal")]


def test_the_weighted_score_counts_a_seventh_criterion_and_the_slide_shows_it(tmp_path):
    _, sl = _draw(tmp_path, _grid("Site scoring compares two towns", _harvey(SITES, SEVEN, weights=[5] * 6 + [70])))
    assert _totals(sl) == ["3.4", "1.2"]
    assert "Labour cost" in _text(sl) and "70%" in _text(sl) and _ball(sl, 1, 7) == "100%"


def test_criteria_that_do_not_fit_are_named_and_still_counted(tmp_path):
    crit = [f"Criterion {k}" for k in range(1, 12)] + ["Labour"]
    rows = [{"label": "Tanta", "scores": [0] * 11 + [4]}, {"label": "Suez", "scores": [4] * 11 + [0]}]
    part = _harvey(rows, crit, weights=[1] * 11 + [89])
    _, sl = _draw(tmp_path, _grid("Site scoring compares two towns", part))
    text = _text(sl)
    assert _totals(sl) == ["3.6", "0.4"] and "89%" in text
    assert all(c in text for c in crit), "a criterion that counts in the score is not on the slide"


def test_a_percentage_beside_scores_out_of_four_counts_on_their_scale(tmp_path):
    rows = [{"label": "Partner", "scores": ["80%", 3]}, {"label": "Own team", "scores": ["60%", 4]}]
    _, sl = _draw(tmp_path, _grid("Two routes compare on two tests", _harvey(rows, ["Coverage", "Ease"], weights=[50, 50])))
    assert _totals(sl) == ["3.1", "3.2"]


def test_scores_given_as_words_and_below_zero_are_drawn(tmp_path):
    rows = [{"label": "Rail", "scores": ["High", "Low"]}, {"label": "Road", "scores": ["Medium", None]}]
    _, sl = _draw(tmp_path, _grid("Two routes compare on two tests", _harvey(rows, ["Carbon", "Speed"])))
    assert [_ball(sl, 1, 1), _ball(sl, 1, 2), _ball(sl, 2, 1), _ball(sl, 2, 2)] == ["100%", "0%", "50%", ""]
    assert {"Low", "Medium", "High"} <= set(_text(sl).split("\n"))
    assert J.score_scale({}, [-2, 0, 1]) == (-2.0, 2.0, False)


def test_the_key_says_which_end_is_the_best(tmp_path):
    rows = [{"label": "Alpha", "scores": [4, 5]}, {"label": "Beta", "scores": [1, 1]}, {"label": "Gamma", "scores": [3, 5]}]
    _, sl = _draw(tmp_path, _grid("Beta is the best of three partners", _harvey(rows, ["Credit", "Legal"], heading="Rating, 1 = best to 5 = worst")))
    text = _text(sl)
    assert "1 Best" in text and "5 Worst" in text
    looks = [_surface(sh) for sh in _named(sl, "ov_HvCell")]
    assert looks[1] != looks[0] == looks[2], "the lowest score is the best one here"


@pytest.mark.parametrize("heading,scale", [("Risk rating, 1 = low risk to 5 = high risk", (1.0, 5.0)), ("Scored 1-10", (1.0, 10.0)),
                                           ("Against today, -2 = much worse to +2 = much better", (-2.0, 2.0)), ("Options (4 = best)", (0.0, 4.0)),
                                           ("Options 1-3 over years 1-3", (0.0, 4.0))])
def test_a_grid_keeps_the_scale_its_heading_states(heading, scale):
    assert J.score_scale({"heading": heading}, [1, 2, 2])[:2] == scale


def test_ranks_run_from_the_best_place_to_the_last():
    part = {"heading": "Rank on each test (1 = best)"}
    scale = J.score_scale(part, [1, 1, 2, 3, 3, 1, 2, 2, 3])
    assert scale[:2] == (1.0, 3.0)
    assert J.scale_ends(part, scale) == ("Best", "", True)              # the key then calls 3 weak, not strong


# ------------------------------------------------------------------ risk maps

@pytest.mark.parametrize("items,at", [
    ([(3, 5), (2, 4), (1, 5), (3, 3)], [(3, 5), (2, 4), (1, 5), (3, 3)]),
    ([(5, 3), (4, 2)], [(5, 3), (4, 2)]), ([("likely", 3), ("rare", 2)], [(4, 3), (1, 2)])])
def test_both_axes_of_a_risk_map_are_on_the_larger_scale(items, at):
    size, got = K.levels({"type": "risk_matrix", "items": [{"label": "a", "x": x, "y": y} for x, y in items]})
    assert (size, got) == (5, at)


def test_a_percentage_likelihood_keeps_its_own_scale():
    assert K.levels({"type": "risk_matrix", "items": [{"label": "a", "x": "60%", "y": 5}, {"label": "b", "x": 30, "y": 3}]}) == (5, [(3, 5), (2, 3)])


# ------------------------------------------------------------------ 2x2

QUADS = [{"title": t} for t in ("Niche", "Stars", "Drop", "Fix")]


def _points(tmp_path, pts, heading="Products by revenue and margin", **k):
    part = dict({"type": "matrix2x2", "heading": heading, "x_axis": "Across", "y_axis": "Up", "quadrants": QUADS,
                 "points": [{"label": n, "x": x, "y": y} for n, x, y in pts]}, **k)
    r, sl = _draw(tmp_path, _grid("Products compare on two measures", part))
    q = _named(sl, "ov_Quadrant1_")
    x0, x1 = min(s.left for s in q), max(s.left + s.width for s in q)
    y0, y1 = min(s.top for s in q), max(s.top + s.height for s in q)
    at = {_alt(s).split(":")[0]: ((s.left + s.width / 2 - x0) / (x1 - x0), (y1 - s.top - s.height / 2) / (y1 - y0)) for s in _named(sl, "ov_MxPoint")}
    return r, sl, at


@pytest.mark.parametrize("vals", [("$90K", "$300K", "$1.2M", "$2.4M"), ("€900k", "€4.1m", "€0.9bn", "€1.2bn"),
                                  ("3 weeks", "2 months", "1 year", "2 years"), ("300 ألف", "1.2 مليون", "2 مليون", "1 مليار")])
def test_points_are_in_the_order_of_their_amounts_not_of_their_digits(tmp_path, vals):
    _, _, at = _points(tmp_path, [(f"P{k}", v, 10 * k) for k, v in enumerate(vals, 1)])
    assert sorted(at, key=lambda n: at[n][0]) == ["P1", "P2", "P3", "P4"]


@pytest.mark.parametrize("high,x", [("$3M", 1.2), ("$3M", "$1,200,000"), (3, "$1.2M")])
def test_an_axis_end_and_a_point_may_carry_the_unit_differently(tmp_path, high, x):
    _, _, at = _points(tmp_path, [("A", x, 1), ("B", x, 2)], x_axis={"label": "Revenue", "low": 0, "high": high})
    assert at["A"][0] == pytest.approx(0.4, abs=0.02)


FORMS = [("New forms", 2, 3), ("Phone menu", 3, 5), ("Case search", 4, 4), ("Kiosks", 5, 2)]


@pytest.mark.parametrize("k", [{"heading": "Projects by value and effort, scored 1-10"}, {"scale": "1-10"},
                               {"x_axis": "Effort (1-10)", "y_axis": "Value (1-10)"}], ids=["heading", "scale", "axes"])
def test_points_stand_on_the_scale_the_slide_states(tmp_path, k):
    _, _, at = _points(tmp_path, FORMS, **k)
    assert all(x <= 0.5 and y <= 0.5 for x, y in at.values()), at


def test_both_axes_of_a_2x2_of_scores_share_one_scale(tmp_path):
    _, _, at = _points(tmp_path, [("A", 2, 8), ("B", 5, 9)])
    assert at["B"][0] == pytest.approx(0.5, abs=0.02)


@pytest.mark.parametrize("y", [2.9, 3, 3.1, 2.8, 3.2])
def test_a_point_on_the_line_between_two_boxes_lies_over_both(tmp_path, y):
    _, sl, _at = _points(tmp_path, [("A", 1, y), ("B", 5, 1), ("C", 4, 5), ("D", 3, 3)], scale="1-5")
    order = list(sl.shapes)
    boxes = [(k, sh) for k, sh in enumerate(order) if sh.name.startswith("ov_Quadrant")]
    seen = 0
    for k, dot in enumerate(order):
        if not dot.name.startswith("ov_MxPoint"):
            continue
        for q, box in boxes:
            w = min(dot.left + dot.width, box.left + box.width) - max(dot.left, box.left)
            h = min(dot.top + dot.height, box.top + box.height) - max(dot.top, box.top)
            if w > 18288 and h > 18288:                    # they share more than a hair
                seen += 1
                assert q < k, f"{box.name} hides a part of {_alt(dot)}"
    assert seen >= 4


def test_a_point_without_one_value_is_reported(tmp_path):
    s = _grid("Products compare on two measures", {"type": "matrix2x2", "heading": "Fixes", "x_axis": "Time", "y_axis": "Saving", "quadrants": QUADS,
                                                   "points": [{"label": "Alarms", "x": 1, "y": 2}, {"label": "Shift plan", "x": "10-20 days", "y": 3}]})
    r, _ = _draw(tmp_path, s)
    assert "Shift plan" in str(r) + str(s)


# ------------------------------------------------------------------ words stay whole

@pytest.mark.parametrize("names", [["Extraction", "Filtration", "Bottling", "Packaging", "Storage", "Distribution", "Retail listing"],
                                   ["Exploration", "Development", "Extraction", "Transportation", "Refining", "Distribution", "Marketing", "Closure"]])
def test_no_word_in_a_chevron_is_broken(tmp_path, names):
    _, sl = _draw(tmp_path, {"id": "s1", "node": "n1", "archetype": "value_chain", "title": "One step costs more than any other",
                             "steps": [{"title": t, "value": f"${k}"} for k, t in enumerate(names, 4)], "source": {"text": "Model"}})
    steps = _named(sl, "ov_ChainStep")
    assert len(steps) == len(names) and len({sh.width for sh in steps}) == 1
    for k, sh in enumerate(steps):
        tf, point = sh.text_frame, sh.adjustments[0] * min(sh.width, sh.height)
        room = sh.width - tf.margin_left - tf.margin_right - (2 * point if k else point / 2)        # the shapes' own text areas
        size = tf.paragraphs[0].runs[0].font.size.pt
        assert max(R._need_w(w, size, True) for w in tf.text.split()) <= room / 914400, tf.text
    bars = _named(sl, "ov_ChainBar")
    assert len(bars) == len(steps)
    left = lambda sh: sh.left                              # noqa: E731
    for bar, sh in zip(sorted(bars, key=left), sorted(steps, key=left)):    # a bar stands over the middle of its chevron
        assert abs(bar.left + bar.width / 2 - sh.left - sh.width / 2) < 0.1 * 914400


def test_the_side_labels_of_an_arabic_swot_have_room_for_a_wider_font(tmp_path):
    _, sl = _draw(tmp_path, {"id": "s1", "node": "n1", "archetype": "swot", "title": "يمكن للمخبز أن ينمو إذا زاد طاقته", "strengths": ["اسم معروف"],
                             "weaknesses": ["فرن واحد"], "opportunities": ["نمو الطلب"], "threats": ["سعر الدقيق"], "source": {"text": "الملاك"}})
    rows = [sh for sh in _named(sl, "ov_SwotRow")]
    assert len(rows) == 2 and all(re.fullmatch(r"\S+", sh.text_frame.text) for sh in rows)
    for sh in rows:
        assert sh.width / 914400 >= 1.3 * R._need_w(sh.text_frame.text, 12, True), sh.text_frame.text
