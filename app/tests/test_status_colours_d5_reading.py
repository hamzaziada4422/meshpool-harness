"""D5, third review: a status is read as a whole (its second half, its count, its feminine form), the columns of one table
together, and one more series does not send a status chart back to the palette."""
import pytest
from pptx.oxml.ns import qn

from engines.forge import meaning as MG
from engines.forge import measure as ME
from test_status_colours_d5 import _by_name, _cell_hue, _chart, _draw, _hue, _paint, _series, _table

REGIONS = ["North", "South", "East", "West"]


def _kinds(names, *about):
    got = MG.statuses(names, *about)
    return got and [k for k, _ in got]


def _level(t):
    return (MG.level(t) or [None])[0]


def _grid(cols, rows, *head):
    """The level of every cell after the first column."""
    got = MG.mark_cells(cols, rows, *head)[1]
    return [[got.get((i, j)) for j in range(1, len(cols))] for i in range(len(rows))]


# ------------------------------------------------------------------ the columns of a table are read together
QUARTERS = [["Leeds", "Green", "Green", "Amber", "Red"], ["Lille", "Amber", "Amber", "Green", "Green"],
            ["Porto", "Red", "Red", "Amber", "Green"], ["Ghent", "Green", "Green", "Green", "Green"]]
LV = {"Green": "good", "Amber": "warn", "Red": "bad"}


@pytest.mark.parametrize("subtitle", ["RAG status by quarter", "Four sites, 2026"])
def test_every_quarter_of_a_red_amber_green_table_is_marked(subtitle, tmp_path):
    cols = ["Site", "Q1", "Q2", "Q3", "Q4"]
    assert _grid(cols, QUARTERS, subtitle) == [[LV[v] for v in r[1:]] for r in QUARTERS]
    _, sl, th = _draw([_table(cols, QUARTERS, title="Leeds slipped from green to red in a year", subtitle=subtitle)], tmp_path)
    assert [_cell_hue(sl, th, r, 4) for r in range(1, 5)] == ["red", "green", "green", "green"]


def test_scope_budget_and_schedule_are_marked_alike():
    rows = [["Tickets", "Green", "Red", "Amber"], ["Depot", "Green", "Green", "Red"], ["Training", "Green", "Green", "Green"]]
    assert _grid(["Workstream", "Scope", "Budget", "Schedule"], rows) == [[LV[v] for v in r[1:]] for r in rows]


def test_other_status_words_and_letters_are_read_across_the_columns_too():
    assert _grid(["Work", "Jan", "Feb"], [["A", "On track", "On track"], ["B", "Delayed", "On track"]]) == [["good", "good"], ["bad", "good"]]
    assert _grid(["Site", "Q1", "Q2"], [["A", "G", "R"], ["B", "G", "A"]], "RAG by quarter") == [["good", "bad"], ["good", "warn"]]
    assert _grid(["Site", "Q1", "Q2"], [["A", "Green", "Red"], ["B", "Red", "Green"]]) == [["good", "bad"], ["bad", "good"]]
    assert _grid(["الموقع", "الربع الأول", "الربع الثاني"], [["جدة", "خضراء", "حمراء"], ["مكة", "صفراء", "خضراء"]]) == [["good", "bad"], ["warn", "good"]]


def test_a_colour_that_is_a_colour_stays_plain_beside_a_status_column():
    rows = [["Hall", "Green", "Amber"], ["Study", "Red", "Green"]]
    assert _grid(["Room", "Wall colour", "Status"], rows) == [[None, "warn"], [None, "good"]]
    assert _grid(["Player", "Team"], [["Ana", "Red"], ["Ben", "Green"]], "Status in March") == [[None], [None]]
    assert _grid(["Site", "March"], [["Leeds", "Red"], ["Lille", "Green"]], "Status in March") == [["bad"], ["good"]]
    assert _grid(["Room", "Paint"], [["Hall", "Green"], ["Study", "Red"]]) == [[None], [None]]


# ------------------------------------------------------------------ one more series keeps the colours of the others
@pytest.mark.parametrize("names, want", [
    (["Green", "Amber", "Red", "Not reported"], ["good", "warn", "bad", "quiet"]),
    (["Green", "Amber", "Red", "No data"], ["good", "warn", "bad", "quiet"]),
    (["On time", "Delayed", "Cancelled"], ["good", "warn", "bad"]),
    (["Completed", "In progress", "Delayed", "Cancelled"], ["good", "quiet", "warn", "bad"]),
    (["On time", "Delayed", "Diverted"], ["good", "bad", "quiet"]),                    # a word on no list: quiet
    (["Pass", "Fail", "Absent"], ["good", "bad", "quiet"]), (["Win", "Loss", "Draw"], ["good", "bad", "quiet"]),
    (["Fully met", "Partly met", "Not met"], ["good", "warn", "bad"]),
    (["Complete", "In progress", "Not started", "On hold", "Delayed"], ["good", "quiet", "quiet", "quiet", "bad"]),
    (["Red line", "Green line", "Purple line"], None), (["Green", "Red", "Oolong"], None), (["Green", "Yellow", "Red", "White"], None),
    (["Critical", "No data"], None), (["Acme", "Beta", "Closed"], None), (["Apples", "Pears", "Late"], None)])
def test_a_name_beside_a_status_scale_is_quiet_and_the_scale_stays(names, want):
    assert _kinds(names) == want


def test_a_risk_nobody_rated_does_not_cost_the_others_their_colours():
    assert _kinds(["High", "Medium", "Low", "Not rated"], "Risks by rating") == ["bad", "warn", "good", "quiet"]
    rows = [["Fire", "High"], ["Flood", "Low"], ["Strike", "Not rated"]]
    assert _grid(["Risk", "Risk rating"], rows) == [["bad"], ["good"], ["quiet"]]


@pytest.mark.parametrize("last", ["Not reported", "No data"])
def test_a_status_chart_with_a_grey_part_keeps_green_amber_and_red(last, tmp_path):
    series = [("Green", [9, 14, 12, 11]), ("Amber", [5, 3, 2, 4]), ("Red", [4, 1, 1, 2]), (last, [3, 2, 4, 3])]
    _, sl, th = _draw([_chart("stacked_bar", REGIONS, series, title="Four northern projects are red")], tmp_path)
    assert [_hue(_paint(_by_name(sl, n), th)) for n, _ in series] == ["green", "amber", "red", "other"]


def test_five_statuses_have_five_colours(tmp_path):
    names = ["Complete", "In progress", "Not started", "On hold", "Delayed"]
    _, sl, th = _draw([_chart("stacked_bar", REGIONS, [(n, [6, 5, 4, 3]) for n in names])], tmp_path)
    paint = [_paint(_by_name(sl, n), th) for n in names]
    assert len(set(paint)) == 5 and [_hue(p) for p in paint] == ["green", "other", "other", "other", "red"]


def test_the_later_the_darker_and_no_name_falls_out_of_the_legend(tmp_path):
    names = ["Not due", "1 to 30 days overdue", "31 to 60 days overdue", "Over 60 days overdue"]
    _, sl, th = _draw([_chart("stacked_column", ["2023", "2024", "2025"], [(n, [40, 30, 20]) for n in names])], tmp_path)
    red = [_paint(x, th) for n, x in _series(sl).items() if "overdue" in n]
    assert red == [MG.COLOURS["bad"][q] for q in (1, 2, 0)]
    legend = next(sh for sh in sl.shapes if sh.has_chart).chart._chartSpace.find(".//" + qn("c:legend"))
    assert float(legend.find(".//" + qn("c:h")).get("val")) * next(sh for sh in sl.shapes if sh.has_chart).height / 914400 > 0.5   # two rows


# ------------------------------------------------------------------ Arabic in the feminine
@pytest.mark.parametrize("word, want", [
    ("مكتملة", "good"), ("منجزة", "good"), ("ملتزمة", "good"), ("إيجابية", "good"), ("خضراء", "good"), ("المكتملة", "good"), ("على المسار", "good"),
    ("معرضة للخطر", "warn"), ("مُعرَّضة للخطر", "warn"), ("صفراء", "warn"), ("متأخرة", "bad"), ("متعثرة", "bad"), ("سلبية", "bad"), ("حمراء", "bad"),
    ("ملغاة", "bad"), ("لم تبدأ", "quiet"), ("لم تبدأ بعد", "quiet"), ("معلقة", "quiet"), ("مستقرة", "quiet"), ("قيد التنفيذ", "quiet"),
    ("غير مكتملة", "quiet"), ("غير متأخرة", "good"), ("ليست متأخرة", "good"), ("مكتملة، متأخرة خمسة أشهر", "bad"), ("مكتملة لكنها متأخرة", "bad"),
    ("0 متأخرة", "good"), ("لا توجد مهام متأخرة", "good"), ("سارة", None), ("إغلاق العقد", None)])
def test_arabic_status_words_are_read_in_every_form(word, want):
    assert _level(word) == want


@pytest.mark.parametrize("names, want", [
    (["على المسار", "معرضة للخطر", "متأخرة"], ["good", "warn", "bad"]), (["مكتملة", "قيد التنفيذ", "متأخرة"], ["good", "quiet", "bad"]),
    (["مبادرات مكتملة", "مبادرات متأخرة"], ["good", "bad"]), (["إيجابية", "محايدة", "سلبية"], ["good", "quiet", "bad"]),
    (["موافق", "محايد", "غير موافق"], ["good", "quiet", "bad"])])
def test_an_arabic_status_chart_in_the_feminine_is_coloured(names, want):
    assert _kinds(names, "آراء الزوار حسب الحالة") == want


def test_an_arabic_status_table_in_the_feminine_is_marked():
    rows = [["ا", "مكتملة"], ["ب", "معرضة للخطر"], ["ج", "متأخرة"], ["د", "على المسار"]]
    assert _grid(["المبادرة", "الحالة"], rows) == [["good"], ["warn"], ["bad"], ["good"]]


@pytest.mark.parametrize("actual, plan", [("الإيرادات الفعلية", "الإيرادات المخططة"), ("المبيعات الفعلية", "المبيعات المستهدفة"), ("الفعلي", "الميزانية")])
def test_arabic_actual_and_plan_keep_their_colours_in_any_order(actual, plan):
    seen = []
    for names in ([actual, plan], [plan, actual]):
        look = MG.read({"kind": "column", "categories": ["ا"], "series": [{"name": n, "values": [1]} for n in names]})
        assert look.dash == {names.index(plan)}
        seen.append({n: look.fill[i] for i, n in enumerate(names)})
    assert seen[0] == seen[1] and seen[0][actual] != seen[0][plan]


# ------------------------------------------------------------------ both halves of a status
@pytest.mark.parametrize("said, want", [
    ("Delivered, five months late", "bad"), ("Complete, 20% over budget", "bad"), ("On budget, but late", "bad"), ("Closed - lost", "bad"),
    ("Closed (lost)", "bad"), ("Good, but late", "bad"), ("Complete (late)", "bad"), ("Delivered five months late", "bad"), ("Completed late", "bad"),
    ("On track to miss the deadline", "bad"), ("In progress, two weeks behind", "bad"), ("Two weeks late", "bad"), ("On track, now delayed", "bad"),
    ("5 on track, 2 delayed", "bad"), ("Cancelled by the client", "bad"),
    ("On track, but the permit is open", "warn"), ("Complete with minor issues", "warn"), ("Complete, not signed off", "warn"), ("Slightly behind", "warn"),
    ("At risk: the supplier is late", "warn"),                                        # its own verdict stands, the rest is the reason
    ("Closed - won", "good"), ("Delivered, two weeks early", "good"), ("Complete, 10% under budget", "good"), ("Complete, no delays", "good"),
    ("Complete, all delays resolved", "good"), ("Delivered, late March", "good"), ("Delivered, was overdue in May", "good"), ("Good: lost time is down", "good"),
    ("Delayed, now on track", "good"), ("On track despite delays", "good"), ("Met, 5% above target", "good"), ("Completed in May", "good"),
    ("Closed - no decision", "quiet"), ("Scheduled for May", "quiet"), ("Nearly done", "quiet"), ("Incomplete", "quiet"),
    ("Unlikely to be on time", "bad"), ("Far from on track", "bad"), ("Amber to green", "good"), ("Turned red", "bad"),
    ("Back to green", "good"), ("Failed audit", "bad"), ("Met, 3% below target", "good"), ("No major risks", "good"), ("High risk", "bad"), ("Pass with conditions", "warn"), ("Not approved", "quiet"),
    ("Late March", None), ("Won by a rival", None), ("Closed for repairs", None), ("1,200", None), ("Good value for money", None)])
def test_a_status_is_read_to_its_end(said, want):
    assert _level(said) == want


@pytest.mark.parametrize("said, want", [
    ("0 overdue", "good"), ("Zero overdue", "good"), ("None overdue", "good"), ("0 actions overdue", "good"), ("0% overdue", "good"), ("0 late", "good"),
    ("0 of 12 late", "good"), ("6 overdue", "bad"), ("10 overdue", "bad"), ("0.5% overdue", "bad"), ("3 of 12 late", "bad"), ("0-30 days overdue", "bad"),
    ("12 of 12 on track", "good"), ("9 of 12 on track", "warn"), ("0 complete", "quiet"), ("50% complete", "quiet"), ("9 of 12 complete", "quiet"), ("45% on track", None), ("Only 2 of 9 on track", None)])
def test_the_count_before_a_status_counts(said, want):
    assert _level(said) == want


def test_nobody_without_an_overdue_action_is_marked_red():
    rows = [["Finance", "0 overdue"], ["Legal", "Zero overdue"], ["IT", "6 overdue"], ["People", "None overdue"]]
    assert _grid(["Function", "Status"], rows) == [["good"], ["good"], ["bad"], ["good"]]


# ------------------------------------------------------------------ whose spend, whose sales
@pytest.mark.parametrize("name, want", [
    ("Average spend per visit, $", 1), ("Customer spend", 1), ("Tourist spending", 1), ("Spend per guest", 1), ("IT spend", -1), ("Procurement spend", -1),
    ("Operating expenditure", -1), ("Spend", 0), ("R&D spend", 0), ("Capital expenditure", 0), ("Marketing spend per customer", 0),
    ("Backlog", 0), ("Backlog, $M", 0), ("Contract backlog", 0), ("Backlog (orders)", 0), ("Maintenance backlog", -1), ("Backlog of repairs", 0),
    ("Churned revenue", -1), ("Missed sales", -1), ("Cancelled sales", -1), ("Refunded sales", -1), ("Sales (cancelled)", 0), ("Churn revenue", 0),
    ("Competitor sales", 0), ("Sales of rivals", 0), ("Competitor costs", 0), ("Deferred revenue", 0),
    ("Retail sales", 1), ("Recurring revenue", 1), ("Adjusted EBITDA", 1), ("Pre-tax profit", 1), ("United Kingdom sales", 1), ("Feed sales", 1),
    ("Resolved complaints", 1), ("المبيعات المفقودة", -1), ("مبيعات المنافسين", 0), ("ايرادات", 1)])
def test_the_words_before_a_measure_count(name, want):
    assert ME.good_up(name) == want


def test_a_growing_backlog_is_not_red_and_churned_revenue_is():
    rows = [["Average spend per visit, $", "▲ 12%"], ["Order intake, $M", "▲ 15%"], ["Backlog, $M", "▲ 14%"], ["Churned revenue, $M", "▲ 50%"]]
    assert _grid(["Measure", "Change"], rows) == [["good"], ["quiet"], ["quiet"], ["bad"]]
