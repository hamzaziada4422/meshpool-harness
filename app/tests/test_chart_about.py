"""A mark the engine adds is about the measure the chart shows, and the bars bear it out (engines/forge/chart_about.py).

"The survey response rate beat the target of 75%" drew "Target 75%" across a satisfaction chart; "Senegal grew twice as
fast as Kenya" drew "3.6x" with its head on Kenya; "Revenue has been flat" got "CAGR +1.2%". Each list below holds
sentences that must leave the chart alone, and next to it the ones that must keep their mark.
"""
from __future__ import annotations

import pytest

from engines.forge import chart_math as CM
from engines.forge.chart_auto import auto_annotate
from engines.forge.chartforms import wanted_growth

EN = ["Kenya", "Ghana", "Nigeria", "Senegal", "Uganda"]
AR = ["كينيا", "غانا", "نيجيريا", "السنغال", "أوغندا"]


def marks(title, *bullets, name="Customer satisfaction", unit="%", vals=(84, 79, 76, 71, 70), cats=EN, take=None, sub=None, kind="bar"):
    c = {"kind": kind, "unit": unit, "categories": list(cats), "series": [{"name": name, "values": list(vals)}]}
    s = {"title": title, "bullets": [b if isinstance(b, dict) else {"text": b} for b in bullets]}
    if take:
        s["takeaway"] = {"text": take}
    if sub:
        s["subtitle"] = sub
    return {k: v for k, v in auto_annotate(c, s).items() if k not in c and k != "highlight_categories"}


# ---------------------------------------------------------------------------------------------------- the reference line
@pytest.mark.parametrize("said", [
    "The survey response rate beat the target of 75%", "Fill rate stands at 71% against a target of 82%",
    "Fill rate in Senegal stands at 71% against a target of 82%", "Repeat purchase is above the average of 72%",
    "Turnover is driven by satisfaction and is below the average of 82%", "Response rate, unlike satisfaction, beat the target of 75%",
    "Satisfaction is high and turnover is below the average of 82%", "Response rates rose. The target of 75% was beaten.",
    {"lead": "Response rate", "text": "Beat the target of 75%"}, "It beat the target of 75%", "The pilot average was 72%"])
def test_a_level_of_another_measure_draws_no_line(said):
    assert not marks("Kenya has the happiest customers", said)


def test_a_level_of_another_measure_in_the_takeaway_or_the_bullet_above_draws_no_line():
    assert not marks("Kenya has the happiest customers", take="Staff turnover in Kenya is below the industry average of 82%")
    assert not marks("Kenya leads", "Fill rate stands at 71%", "The target is 82%")
    assert not marks("Kenya leads on sales", "The company set a cost target of $40M for 2026", name="Sales", unit="$m",
                     vals=(90, 70, 30, 25, 20))


@pytest.mark.parametrize("said", ["The average was 68% in 2022", "Last year's average was 68%", "The target rises to 80% by 2030"])
def test_a_level_of_another_year_draws_no_line(said):
    assert not marks("Kenya leads", said, sub="Customer satisfaction by country, %, 2025")


@pytest.mark.parametrize("said", [
    "Kenya beats its own target of 80%", "Kenya's target of 80% is met", "The average of 72% in Kenya hides a split",
    "Every market is above the average of 75%", "Kenya at 60% is below the target of 75%", "Kenya is below the average of 80%"])
def test_a_level_of_one_bar_or_one_the_bars_deny_draws_no_line(said):
    assert not marks("Kenya leads", said)


@pytest.mark.parametrize("said,label", [
    ("The average is 75%", "Average 75%"), ("The industry average is 74%", "Industry average 74%"),
    ("Kenya and Ghana beat the target of 78%", "Target 78%"), ("Ghana scores 79% against a target of 78%", "Target 78%"),
    ("Satisfaction beat the target of 65% in every market, thanks to faster repairs", "Target 65%"),
    ("Senegal is 4 points short of the target of 75%", "Target 75%"), ("The average was 74% in 2025", "Average 74%"),
    ("All five trail the 2030 target of 90%", "2030 target 90%")])
def test_a_level_of_the_chart_keeps_its_line(said, label):
    got = marks("Kenya leads", said, sub="Customer satisfaction by country, %, 2025")
    assert got["value_line"]["label"] == label


@pytest.mark.parametrize("said,label", [
    ("متوسط الأسواق هو 75%", "متوسط الأسواق 75%"), ("كل الأسواق فوق المستهدف البالغ 65%", "المستهدف 65%"),
    ("رضا العملاء في كينيا أعلى من المتوسط البالغ 75%", "المتوسط 75%"), ("معدل الاستجابة تجاوز المستهدف البالغ 75%", None),
    ("معدل الدوران أقل من متوسط القطاع البالغ 75%", None), ("كان المتوسط 68% في 2022", None)])
def test_the_same_in_arabic(said, label):
    got = marks("كينيا في المقدمة", said, name="رضا العملاء", cats=AR)
    assert (got.get("value_line") or {}).get("label") == label


@pytest.mark.parametrize("said", [
    "Our competitors sit at an average of 72%", "The other markets have an average of 74%", "The largest cities score an average of 82%",
    "Small companies are at an average of 72%", "The rest of the group has an average of 72%", "The remaining markets sit at an average of 74%",
    "Our rivals trail. Their average is 72%", {"lead": "Competitors", "text": "The average is 72%"}, "The average is 68%",
    "Kenya has an average of 72%", "Customers of our rivals give an average of 72%",
    "The five-year average is 72%", "The five year average is 72%"])
def test_an_average_of_someone_else_is_not_drawn_as_that_of_the_bars(said):
    assert not marks("Kenya has the happiest customers", said)    # was a plain "Average 72%" over bars whose mean is 76


@pytest.mark.parametrize("said,label", [
    ("The rival average is 72%", "Rival average 72%"), ("The competitor average is 72%", "Competitor average 72%"),
    ("The lowest city average is 72%", "Lowest city average 72%"), ("Kenya beats our rivals' average of 72%", "Rivals' average 72%"),
    ("The business unit target is 80%", "Business unit target 80%"), ("The overall average is 76%", "Overall average 76%"),
    ("The five markets score an average of 76%", "Average 76%")])
def test_the_label_says_whose_level_it_is(said, label):
    assert marks("Kenya has the happiest customers", said)["value_line"]["label"] == label


def test_arabic_words_for_someone_else_draw_no_plain_average():
    for said in ("لدى المنافسين متوسط يبلغ 72%", "بقية الأسواق عند متوسط يبلغ 74%", "المدن الكبيرة تسجل متوسط 82% أعلى من غيرها"):
        assert not marks("كينيا في المقدمة", said, name="رضا العملاء", cats=AR)


REGIONS = {"name": "Sales", "unit": "$m", "vals": (20, 14, 9, 6), "cats": ("North", "South", "East", "West")}


@pytest.mark.parametrize("said", [
    "Overall, sales beat the target of $25M", "The overall target of $25M was beaten", "Total sales missed the target of $15M",
    "Together the regions beat the target of $25M", "All regions together beat the target of $25M", "The group beat its sales target of $25M",
    "The company target is $25M", "Sales beat the target of $25M", "The target is $15M", "The monthly target is $15M",
    "Each month the region has a target of $15M", "North beat the quarterly target of $15M"])
def test_a_target_for_the_sum_or_for_a_month_is_no_level_for_one_bar(said):
    assert not marks("North sells the most", said, **REGIONS)    # "Target $25m" above every bar said they all missed


@pytest.mark.parametrize("said,label", [
    ("Only North beats the target of $15M", "Target $15M"), ("Every region beats the target of $5M", "Target $5M"),
    ("Two of the four regions beat the target of $10M", "Target $10M"), ("No region reached the target of $25M", "Target $25M"),
    ("West is $4M short of the target of $10M", "Target $10M"), ("The average is $12M", "Average $12M"),
    ("Two regions fall below the average of $12M", "Average $12M"),
    ("Each region has a target of $10M", "Target $10M")])
def test_a_target_that_single_bars_are_held_against_keeps_its_line(said, label):
    assert marks("North sells the most", said, **REGIONS)["value_line"]["label"] == label


@pytest.mark.parametrize("said", [
    "Only Kenya meets the target of 75%", "No market meets the target of 75%", "Two of the five markets are above the average of 75%",
    "Ghana misses the target of 75%", "Satisfaction beat the target of 82%", "Kenya must reach the target of 80%", "Two of six markets beat the target of 78%"])
def test_a_line_that_shows_the_opposite_of_its_sentence_is_left_out(said):
    assert not marks("Kenya has the happiest customers", said)


def test_a_target_for_defects_is_met_from_below():
    rate = {"name": "Defect rate", "unit": "%", "vals": (9, 7, 6, 4, 3)}
    assert marks("Uganda has the fewest defects", "Only Uganda and Senegal meet the target of 5%", **rate)
    assert not marks("Uganda has the fewest defects", "Kenya meets the target of 5%", **rate)


# -------------------------------------------------------------------------------------------------- the difference arrow
SALES = {"name": "Revenue", "unit": "$m", "vals": (90, 70, 42, 25, 20)}


@pytest.mark.parametrize("title", [
    "Senegal grew twice as fast as Kenya", "Nigeria outgrows Kenya from a smaller base", "Nigeria grows faster than Kenya",
    "Kenya grew faster than Nigeria", "Nigeria is more profitable than Kenya", "Senegal has a better margin than Kenya",
    "Nigeria opens stores three times faster than Kenya", "Kenya has more stores than Ghana", "Kenya trains more nurses than Ghana",
    "Kenya earns more per employee than Nigeria", "Kenya sold more than Ghana last year", "Kenya does not sell more than Ghana"])
def test_a_comparison_of_another_measure_gets_no_arrow(title):
    assert not marks(title, **SALES)


@pytest.mark.parametrize("title", ["Senegal is ahead of Kenya", "Senegal beats Kenya", "Kenya sells half as much as Ghana", "Kenya trails Ghana",
                                   "Kenya sells twice as much as Senegal", "Nigeria and Senegal together sell more than all others"])
def test_a_title_the_bars_deny_gets_no_mark(title):
    assert not marks(title, **SALES)                       # "twice" for 90 against 25, "ahead" for 25 against 90


@pytest.mark.parametrize("title,ends", [
    ("Kenya sells twice as much as Nigeria", ("Nigeria", "Kenya")), ("Kenya outsells Ghana by $20M", ("Ghana", "Kenya")),
    ("Nigeria sells less than half of what Kenya sells", ("Kenya", "Nigeria")), ("Ghana trails Kenya", ("Kenya", "Ghana")),
    ("Kenya's revenue is higher than Ghana's", ("Ghana", "Kenya")), ("Kenya leads while Uganda trails", ("Uganda", "Kenya"))])
def test_a_comparison_the_bars_show_keeps_its_arrow(title, ends):
    d = marks(title, **SALES)["delta"]
    assert (d["from"], d["to"]) == ends


@pytest.mark.parametrize("name,unit,title", [
    ("Delivery time", "days", "Senegal is faster than Kenya"), ("Price", "$", "Uganda is cheaper than Kenya"),
    ("Headcount", "", "Kenya employs more people than Ghana"), ("Revenue growth", "%", "Kenya grows faster than Ghana"),
    ("CO2 emissions", "kt", "Kenya emits more than Ghana"), ("Average span", "reports", "Kenya has wider spans than Ghana")])
def test_the_words_that_go_with_a_measure_count_as_the_measure(name, unit, title):
    assert "delta" in marks(title, name=name, unit=unit)


@pytest.mark.parametrize("title", [
    "Kenya is above plan, Nigeria below", "Kenya is ahead of plan while Ghana is behind", "Kenya's gap to target is wider than Nigeria's",
    "Kenya beats target, Uganda misses", "Kenya is above average, Uganda below", "Kenya is over quota, Uganda under", "Kenya is above water, Uganda below",
    "Kenya's lead is wider than Nigeria's", "Kenya leads in revenue, Nigeria in margin", "Kenya is $20M above plan, Ghana is on plan",
    "Kenya and Ghana together are ahead of budget"])
def test_two_bars_held_against_a_plan_are_not_compared_with_each_other(title):
    assert not marks(title, **SALES)                       # "2.1x" from Nigeria to Kenya


def test_two_bars_held_against_a_plan_in_arabic():
    for title in ("كينيا أعلى من الخطة وغانا دونها", "كينيا فوق المتوسط وأوغندا تحته"):
        assert not marks(title, name="الإيرادات", unit="مليون", vals=SALES["vals"], cats=AR)


@pytest.mark.parametrize("title", ["Kenya is $20M ahead of Ghana and beats the plan", "On average Kenya sells more than Ghana",
                                   "Kenya's sales are more than twice those of Nigeria", "Kenya is ahead, Ghana is behind"])
def test_a_plan_in_the_sentence_does_not_cost_a_true_comparison_its_arrow(title):
    assert "delta" in marks(title, **SALES)


def test_a_bar_called_budget_is_a_bar():
    two = {"name": "EBITDA", "unit": "$m", "kind": "column", "cats": ("Budget", "Outlook"), "vals": (150, 132)}
    assert marks("The outlook is below budget", **two)["delta"]["to"] == "Outlook"
    assert not marks("The outlook is below last year's plan", **two)


def test_ahead_on_waiting_time_does_not_point_at_the_longer_bar():
    assert not marks("Kenya leads Uganda", name="Delivery time", unit="days", vals=(9, 7, 6, 4, 3))
    assert "delta" in marks("Kenya is slower than Uganda", name="Delivery time", unit="days", vals=(9, 7, 6, 4, 3))


@pytest.mark.parametrize("share", ["two thirds", "three quarters", "almost all", "most"])
def test_a_share_of_the_total_gets_no_bracket(share):
    assert not marks(f"Kenya and Ghana together account for {share} of revenue", **SALES)


def test_a_sum_of_something_else_gets_no_bracket():
    assert not marks("Kenya and Ghana together employ half of the staff", **SALES)
    assert not marks("Kenya and Ghana together have more stores than the rest", **SALES)
    assert "brackets" in marks("Kenya and Ghana together sell more than the other three combined", **SALES)


@pytest.mark.parametrize("title,arrow", [
    ("Sales doubled", True), ("Sales rose by $101M", True), ("Margin doubled", False), ("Headcount rose", False), ("Sales fell", False),
    ("Sales are flat", False)])
def test_two_years_side_by_side(title, arrow):
    got = marks(title, name="Sales", unit="$m", cats=("2024", "2025"), vals=(100, 201), kind="column")
    assert ("delta" in got) == arrow


# ------------------------------------------------------------------------------------------------------ the growth arrow
YEARS = ["2021", "2022", "2023", "2024"]


def growth(title, *bullets, vals=(100, 110, 121, 133), name="Revenue", unit="$m", take=None):
    c = {"kind": "column", "unit": unit, "categories": YEARS, "series": [{"name": name, "values": list(vals)}]}
    s = {"title": title, "bullets": [{"text": b} for b in bullets], **({"takeaway": {"text": take}} if take else {})}
    out = auto_annotate(c, s)
    return None if out.get("cagr") is False else wanted_growth(dict(out), YEARS, [float(v) for v in vals], unit)


@pytest.mark.parametrize("title", [
    "Revenue has been flat for three years", "Growth has stalled since 2023", "Revenue barely grew", "Revenue has not grown since 2021",
    "Growth is slowing", "Revenue is no longer growing", "Revenue grew to 2023 and has stalled since", "Revenue fell every year", "Costs fell every year",
    "Revenue grew 4% a year", "تباطأ النمو منذ 2023", "لم تنمو الإيرادات منذ 2022"])
def test_no_growth_arrow_beside_a_slide_that_says_otherwise(title):
    assert growth(title) is None
    assert growth("The business in four years", take=title) is None


def test_a_bullet_can_deny_the_growth_too():
    assert growth("A healthy business", "Revenue has stalled since 2023") is None
    assert growth("A healthy business", "Headcount was unchanged")


@pytest.mark.parametrize("title", [
    "Revenue grows every year", "Steady growth in revenue", "Revenue grew 10% a year", "Revenue grew while headcount stayed flat",
    "Revenue rose as costs fell", "Revenue keeps growing, with no sign of slowing", "Lower prices lifted revenue", "New markets drive the business", "نمت الإيرادات كل عام"])
def test_the_growth_arrow_stays_where_the_slide_agrees(title):
    assert growth(title) == "CAGR +10.0%"


@pytest.mark.parametrize("title", [
    "Growth ended in 2023", "Growth paused in 2024", "Revenue has gone sideways since 2023", "Revenue growth has collapsed from 30% to 1%",
    "Growth has dried up since 2023", "Growth has all but stopped", "All the growth came before 2023", "Revenue hit a ceiling in 2023",
    "Revenue is treading water", "Growth tailed off", "Growth is over", "Growth is a thing of the past", "انتهى النمو في عام 2023", "Revenue grew at an average of 12% a year"])
def test_growth_that_has_ended_by_its_title_gets_no_arrow(title):
    assert growth(title) is None


@pytest.mark.parametrize("vals", [(100, 130, 165, 166, 167), (100, 101, 100, 102, 103), (100, 101, 102, 140), (100, 120, 140, 138),
                                  (200, 150, 120, 118, 117)])
def test_bars_that_stopped_moving_get_no_single_rate_whatever_the_title(vals):
    years = [str(2026 - len(vals) + j) for j in range(len(vals))]
    assert CM.auto_growth(years, list(vals), "$m") is None
    assert wanted_growth({"cagr": True}, years, [float(v) for v in vals], "$m")    # the writer may still ask for one


@pytest.mark.parametrize("vals", [(100, 110, 121, 133), (50, 60, 70, 80, 90), (842, 801, 763, 700), (118, 131, 142)])
def test_bars_that_keep_moving_keep_their_rate(vals):
    assert CM.auto_growth([str(2026 - len(vals) + j) for j in range(len(vals))], list(vals), "$m")


@pytest.mark.parametrize("bullet,arrow", [
    ("Growth stalled in 2024", False), ("Flat since 2023", False), ("Revenue grew 4% a year", False), ("CAGR of 7%", False),
    ("The market grew 12% a year", True), ("Prices were flat", True), ("The merger ended in 2023", True), ("Online revenue grew 20% a year", True)])
def test_a_bullet_that_names_no_other_measure_counts(bullet, arrow):
    assert bool(growth("A healthy business", bullet)) == arrow


@pytest.mark.parametrize("title", ["Growth continues", "Growth comes from three regions", "Growth is driven by exports", "Growth has not slowed",
                                   "Growth has more than doubled the business", "Revenue ended 2024 at $133M"])
def test_growth_that_goes_on_keeps_its_arrow(title):
    assert growth(title) == "CAGR +10.0%"


@pytest.mark.parametrize("title,arrow", [("Online margin fell every year", False), ("Online margin rose every year", False),
                                         ("Online has stalled", False), ("Online sales grew every year", True), ("Online leads", True)])
def test_the_arrow_of_one_series_is_about_its_own_measure(title, arrow):
    c = {"kind": "column", "unit": "$m", "categories": YEARS, "series": [
        {"name": "Online", "values": [50, 60, 70, 85]}, {"name": "Shop", "values": [20, 21, 22, 20]}]}
    assert bool(auto_annotate(c, {"title": title, "subtitle": "Sales by channel, $m"}).get("cagr")) == arrow


@pytest.mark.parametrize("unit", ["%", "% of sales", "% share", "percent of revenue", "per cent", "percentage points", "ppt", "basis points",
                                  "bps", "x EBITDA", "٪ من الإيرادات", "نسبة مئوية", "out of 5", "NPS points"])
def test_no_growth_rate_of_a_rate_in_any_spelling(unit):
    assert growth("It goes up", vals=(4, 5, 6, 8), name="Marketing", unit=unit) is None
    assert wanted_growth({"kind": "column"}, YEARS, [4.0, 5.0, 6.0, 8.0], unit) is None


@pytest.mark.parametrize("name", ["Gross margin, %", "Gross margin", "Churn rate", "Market share", "هامش الربح"])
def test_no_growth_rate_of_a_rate_named_by_its_series(name):
    assert growth("It goes up", vals=(14, 15, 17, 19), name=name, unit="") is None


@pytest.mark.parametrize("unit", ["$m", "k", "€ per share", "TWh", "m tonnes", "index", "units", "points of sale", "$m, % of sales in labels", "مليون"])
def test_amounts_are_not_rates(unit):
    assert not CM.is_rate(unit) and growth("It goes up", unit=unit)


def test_a_growth_arrow_the_writer_asks_for_on_a_percentage_is_in_points():
    assert wanted_growth({"cagr": True}, YEARS, [4.0, 5.0, 6.0, 8.0], "% of sales") == "+4 pp"


def test_the_chart_planner_and_the_repeat_check_follow_the_same_rule():
    from engines.forge.build import restated_figures
    from engines.forge.vizgraph import apply_to_slide

    def slide(title):
        return {"archetype": "column_trend", "id": "s", "title": title, "bullets": [{"text": "Prices rose 10.0% a year"}], "chart": {
            "kind": "column", "unit": "$m", "categories": YEARS, "series": [{"name": "Revenue", "values": [100, 110, 121, 133]}]}}
    for title, arrow in (("Growth of 10.0% a year has stalled", False), ("Revenue grew 10.0% a year", True)):
        s = slide(title)
        assert any("the CAGR arrow" in m for m in restated_figures([s]).get(1, [])) == arrow
        apply_to_slide(s, {"annotations": ["cagr"]})
        assert bool(s["chart"].get("cagr")) == arrow


def test_a_subtitle_that_is_only_the_unit_names_no_measure():
    c = {"kind": "column", "unit": "$m", "categories": YEARS, "series": [
        {"name": "Direct", "values": [20, 38, 61, 95]}, {"name": "Partner", "values": [50, 55, 58, 60]}]}
    c["series"][0]["values"] = [40, 50, 61, 75]
    assert auto_annotate(c, {"title": "Direct sales have overtaken partner sales", "subtitle": "$m"})["cagr"]["series"] == "Direct"


def test_a_measure_and_a_plain_word_never_share_a_form():
    """"sits" was read as "site", which made "Claims sits below the average" a sentence about sites."""
    from engines.forge import chart_about as A
    assert not A.MEASURES & A._NEUTRAL
    assert marks("Spans run below target", take="Kenya sits below the company average of 90", name="Average span", unit="reports")


@pytest.mark.parametrize("text,label", [
    ("Two of the six plants run below the 80% target", "Target 80%"),
    ("Four of our six plants beat the 80% target", "Target 80%"),
    ("Three of the six plants run below the 80% target", None),
    ("All six plants beat the 80% target", None),
    ("Attrition at two of the six plants is below the 80% target", None)])
def test_a_noun_counted_to_the_number_of_bars_is_what_the_bars_are(text, label):
    from engines.forge import chart_levels
    from engines.forge.chart_about import About
    cats, vals = ["Izmir", "Porto", "Lodz", "Tunis", "Cairo", "Lagos"], [94, 91, 88, 83, 77, 68]
    ab = About({"unit": "%", "series": [{"name": "Capacity use", "values": vals}]}, None, cats)
    got = chart_levels.reference(text, cats, vals, "%", ab)
    assert (got or {}).get("label") == label


@pytest.mark.parametrize("unit,name,vals,grows", [
    ("", "Inflation", [2, 3, 4, 5, 6], False), ("", "التضخم", [2, 3, 4, 5, 6], False),
    ("°C", "Average temperature", [24.1, 24.9, 25.8, 26.9, 28.0], False), ("$m", "Revenue", [24.1, 24.9, 25.8, 26.9, 28.0], True)])
def test_inflation_and_temperature_get_no_growth_rate(unit, name, vals, grows):
    from engines.forge import chart_math
    assert bool(chart_math.auto_growth(["2021", "2022", "2023", "2024", "2025"], vals, unit, [name])) is grows
