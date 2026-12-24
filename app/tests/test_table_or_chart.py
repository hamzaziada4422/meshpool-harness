"""A table stays a table unless every value column measures the same thing (brief item D2).

The engine draws a small all-number table as one bar chart on one axis. That is right for one measure (a ranking, two
years, plan and actual) and wrong for layers, spans and managers. Each case is drawn and the slide itself is read, so
the tests do not depend on how the choice is made."""
import json
import re
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

from pptx import Presentation  # noqa: E402

from engines.forge import render as R  # noqa: E402

FIX = ROOT / "tests" / "fixtures"


def _slide(title, columns, rows, sub="By unit, 2025", bullets=("The first row leads", "The last row trails"), **table):
    return {"archetype": "table_focus", "title": title, "subtitle": sub,
            "table": dict({"columns": columns, "rows": rows}, **table), "takeaway": {"text": "The gap is wide"},
            "bullets": [{"text": b} for b in bullets], "source": {"text": "Company records"}}


def _drawn(slide, tmp_path):
    """The slide as drawn: (its tables as rows of text, its charts, all other text on it)."""
    out = tmp_path / "d.pptx"
    r = R.render([json.loads(json.dumps(slide))], str(out), carry=False)
    assert not r.get("errors"), r["errors"]
    shapes = list(Presentation(str(out)).slides[0].shapes)
    tables = [[[c.text_frame.text for c in row.cells] for row in s.table.rows]
              for s in shapes if getattr(s, "has_table", False)]
    return tables, [s.chart for s in shapes if s.has_chart], " ".join(s.text_frame.text for s in shapes if s.has_text_frame)


def _fixture(deck, k):
    return json.loads((FIX / deck / "slides.json").read_text())[k]


MIXED = {
    "layers, span, managers": _slide(
        "Claims carries the most layers and the most managers", ["Unit", "Layers", "Average span", "Managers"],
        [["Claims", "7", "3.8", "214"], ["Distribution", "7", "4.1", "176"], ["Corporate", "6", "4.5", "94"]]),
    "units in the headings": _slide(
        "Senior debt funds almost half of the purchase", ["Source", "Amount ($M)", "Share (%)"],
        [["Senior debt", "324", "48.5"], ["Second lien", "81", "12.1"], ["Sponsor equity", "263", "39.4"]]),
    "count, days, staff": _slide(
        "The north clinic sees the most patients with the longest wait",
        ["Clinic", "Visits a month", "Wait (days)", "Nurses"],
        [["North", "4,200", "11", "18"], ["Harbour", "2,950", "6", "17"], ["Airport", "1,400", "3", "9"]]),
    "price and volume": _slide(
        "The filter blend sells most at the lowest price", ["Product", "Price per kg", "Tonnes sold"],
        [["Espresso blend", "18.5", "420"], ["Filter blend", "15.2", "610"], ["Decaf", "19.8", "95"]]),
    "a year is not an amount": _slide(
        "The oldest office is also the largest", ["Office", "Opened", "Staff"],
        [["London", "1998", "340"], ["Dubai", "2011", "120"], ["Nairobi", "2019", "45"]]),
    "a rank is not an amount": _slide(
        "Kenya ranks first of four origins", ["Origin", "Rank", "Cup score"],
        [["Kenya", "1", "88"], ["Ethiopia", "2", "87"], ["Colombia", "3", "84"], ["Brazil", "4", "81"]]),
    "one unit, three measures": _slide(
        "Germany grows fastest but earns the least", ["Country", "Market share", "Growth", "EBITDA margin"],
        [["Germany", "12%", "18%", "6%"], ["France", "22%", "4%", "14%"], ["Spain", "31%", "2%", "19%"]]),
    "leverage and cover, both x": _slide(
        "Halden carries the most debt and covers its interest least", ["Company", "Net debt / EBITDA", "Interest cover"],
        [["Halden", "5.2x", "1.9x"], ["Norvik", "3.1x", "4.4x"], ["Tessel", "2.4x", "6.8x"]]),
    "budget, actual and their difference": _slide(
        "Raw materials and packaging run over budget", ["Cost line", "Budget", "Actual", "Variance"],
        [["Raw materials", "466", "474", "+8"], ["Packaging", "92", "96", "+4"], ["Labour", "174", "171", "-3"]]),
    "headings over the columns name two measures": _slide(
        "Online sells more but earns less than stores", ["Channel", "2024", "2025"],
        [["Stores", "41", "43"], ["Online", "38", "29"], ["Partners", "21", "35"]],
        groups=[{"label": "Share of sales", "span": 1}, {"label": "Gross margin", "span": 1}]),
    "rows that are measures": _slide(
        "Scores rose as more pupils were tutored", ["Metric", "2024", "2025"],
        [["Pupils tutored", "120", "310"], ["Sessions a week", "1", "2"], ["Parents who signed up", "85", "240"]]),
    "units in the row labels": _slide(
        "Sales rose with fewer staff", ["", "2024", "2025"],
        [["Revenue ($m)", "120", "140"], ["Staff", "420", "400"], ["Stores", "31", "33"]]),
    "an average row": _slide(
        "Cairo sells a third more per metre than the chain", ["City", "Sales per sq m"],
        [["Cairo", "6,100"], ["Alexandria", "4,900"], ["Giza", "4,300"], ["Average", "4,600"]], italic_rows=[3]),
    "measures in the rows, no first heading": _slide(
        "The new structure takes out two layers and a third of the managers", ["", "Before", "After"],
        [["Management layers", "7", "5"], ["Managers", "214", "142"], ["Days to approve a hire", "31", "9"],
         ["Staff per manager", "4", "7"]]),
    "measures in the rows, a vague first heading": _slide(
        "One year of coaching cut waiting times and lifted output", ["Area", "Before", "After"],
        [["Setup minutes per change", "45", "12"], ["Defects per 1,000 parts", "30", "8"],
         ["Parts made per shift", "410", "520"]]),
    "measures in the rows under the name of the place": _slide(
        "The clinic sees more patients with fewer complaints", ["Harbour clinic", "2023", "2025"],
        [["Patients", "2,950", "3,400"], ["Complaints", "61", "24"], ["Nurses", "17", "18"]]),
    "measures in the rows, told by their figures": _slide(
        "The school grew and its classes shrank", ["School", "2024", "2025"],
        [["Pupils", "1,210", "1,248"], ["Clubs", "24", "31"], ["Hours of sport", "6.5", "8.0"]]),
    "measures in the rows, Arabic": _slide(
        "الهيكل الجديد يلغي مستويين إداريين", ["", "قبل", "بعد"],
        [["المستويات الإدارية", "7", "5"], ["عدد المديرين", "214", "142"], ["أيام اعتماد التعيين", "31", "9"]],
        sub="الشركة كلها", bullets=("إلغاء مستويين", "اعتماد أسرع")),
    "years under plan and actual": _slide(
        "Every permit slipped by at least a year", ["Milestone", "Plan", "Actual"],
        [["Environmental permit", "2021", "2022"], ["Tunnel complete", "2023", "2025"], ["First train", "2024", "2027"]]),
    "places in two years": _slide(
        "Ashdown took first place from Brook", ["School", "2024", "2025"],
        [["Ashdown", "2", "1"], ["Brook", "1", "2"], ["Calder", "3", "3"]]),
    "two quarters and their half year": _slide(
        "The west leads the first half", ["Region", "Q1", "Q2", "H1"],
        [["West", "21", "26", "47"], ["East", "18", "20", "38"], ["North", "9", "11", "20"]]),
    "Arabic headings": _slide(
        "فروع الرياض الأكبر حجما والأقل رضا بين العملاء", ["المدينة", "عدد الفروع", "عدد الموظفين", "درجة الرضا"],
        [["الرياض", "14", "410", "3.6"], ["جدة", "9", "260", "4.2"], ["الدمام", "5", "120", "4.5"]],
        sub="الفروع حسب المدينة، 2025", bullets=("الرياض هي الأكبر", "الدمام هي الأعلى رضا")),
}


@pytest.mark.parametrize("name", list(MIXED))
def test_columns_that_measure_different_things_stay_a_table(name, tmp_path):
    s = MIXED[name]
    tables, charts, _ = _drawn(s, tmp_path)
    assert not charts, f"{name}: one axis for {[se.name for c in charts for se in c.plots[0].series]}"
    assert len(tables) == 1 and all(any(str(v) in " ".join(r) for r in tables[0]) for v in s["table"]["columns"])


@pytest.mark.parametrize("deck,k", [("forge_kb_briefs/08_org_redesign", 3), ("deck_library_briefs/09_lbo_returns", 2),
                                    ("deck_library_briefs/11_budget_vs_actual", 4)])
def test_the_reference_decks_keep_their_tables_of_mixed_measures(deck, k, tmp_path):
    s = _fixture(deck, k)
    tables, charts, _ = _drawn(s, tmp_path)
    assert not charts and len(tables) == 1
    assert len(tables[0]) >= len(s["table"]["rows"]) + 1   # the headings and every row, the total too


def test_a_table_drawn_as_a_table_is_not_planned_as_a_chart():
    """plan_chart_forms alternates chart pages; a table counted as one gives its neighbours the wrong form."""
    assert R._chart_kind(MIXED["layers, span, managers"]) is None


def test_a_presented_deck_plans_what_it_draws(tmp_path, monkeypatch):
    """A presented slide keeps a table of two years (one measure per chart), so the plan must not call it a chart."""
    planned = []
    kind = R._chart_kind
    monkeypatch.setattr(R, "_chart_kind", lambda s: planned.append(kind(s)) or planned[-1])
    out = tmp_path / "p.pptx"
    R.render([json.loads(json.dumps(SAME["two years"]))], str(out), carry=False, density="present")
    shapes = list(Presentation(str(out)).slides[0].shapes)
    assert planned, "the plan was not made"
    assert any(planned) == any(s.has_chart for s in shapes)


@pytest.mark.parametrize("flagged", [True, False])
def test_a_total_row_is_never_dropped_and_never_a_bar_beside_its_parts(flagged, tmp_path):
    rows = [["Members", "1.8", "2.1"], ["Events", "0.9", "1.0"], ["Grants", "1.2", "1.5"], ["All sources", "3.9", "4.6"]]
    s = _slide("Donations reached $4.6m in 2025, up $0.7m in a year", ["Source", "2024", "2025"], rows,
               sub="Donations by source, USD million", **({"total_row": True} if flagged else {}))
    tables, charts, text = _drawn(s, tmp_path)
    for c in charts:
        assert "All sources" not in list(c.plots[0].categories)
    seen = " ".join([text] + [" ".join(r) for t in tables for r in t])
    assert re.search(r"(?<![\d.])3\.9(?!\d)", seen), "the total of 2024 is nowhere on the slide"


# --- one measure: a chart is still the better picture ---------------------------------------------------------------
SAME = {
    "a ranking": _slide("Brazil ships more coffee than the next two together", ["Origin", "Exports"],
                        [["Brazil", "39"], ["Vietnam", "27"], ["Colombia", "11"], ["Ethiopia", "6"]]),
    "two years": _slide("Every region grew, led by the west", ["Region", "2024", "2025"],
                        [["West", "210", "262"], ["East", "180", "197"], ["North", "95", "104"]]),
    "plan and actual": _slide("Two of three plants missed the plan", ["Plant", "Plan", "Actual"],
                              [["Lyon", "120", "104"], ["Porto", "90", "93"], ["Gdansk", "75", "61"]]),
    "one measure named in every heading": _slide(
        "Margins recovered in all three units", ["Unit", "Margin 2023", "Margin 2025"],
        [["Retail", "-4%", "6%"], ["Wholesale", "3%", "8%"], ["Online", "-9%", "4%"]]),
    "the first of a ranking is half of it": _slide(    # 240 = 150 + 62 + 28: a large share, not a total row
        "The harbour bridge takes half of the plan", ["Project", "Budget ($m)"],
        [["Harbour bridge", "240"], ["Ring road", "150"], ["Tram depot", "62"], ["School roofs", "28"]]),
    "actual year and forecast year": _slide("Every region is set to grow", ["Region", "FY24", "FY25E"],
                                            [["West", "210", "262"], ["East", "180", "197"], ["North", "95", "104"]]),
    "amounts near two thousand": _slide("Every branch issued more loans", ["Branch", "2024", "2025"],
                                        [["Leeds", "1,950", "2,080"], ["York", "1,910", "2,040"], ["Hull", "1,930", "1,990"]]),
    "classes of days": _slide("Fewer invoices are paid late", ["Paid after", "2024", "2025"],
                              [["Under 8 days", "410", "520"], ["8 to 30 days", "290", "240"], ["Over 30 days", "120", "45"]]),
    "a department called sales": _slide("Marketing grew most", ["Department", "2024", "2025"],
                                        [["Sales", "120", "124"], ["Marketing", "40", "66"], ["Finance", "31", "30"]]),
    "products and stores by name": _slide("The sales suite leads", ["Product", "2024", "2025"],
                                          [["Sales suite", "210", "262"], ["Service desk", "180", "197"], ["Store locator", "95", "104"]]),
    "one currency under an empty first heading": _slide(
        "Every region grew, led by the west", ["", "2024 ($m)", "2025 ($m)"],
        [["West", "210", "262"], ["East", "180", "197"], ["North", "95", "104"]]),
    "Arabic plan and actual": _slide(
        "ثلاثة فروع تجاوزت الخطة هذا العام", ["الفرع", "الخطة", "الفعلي"],
        [["العليا", "90", "104"], ["النخيل", "70", "76"], ["الورود", "55", "58"]],
        sub="المبيعات، مليون ريال", bullets=("العليا في المقدمة", "الورود في النهاية")),
}


@pytest.mark.parametrize("name", list(SAME))
def test_one_measure_is_still_drawn_as_a_chart(name, tmp_path):
    s = SAME[name]
    tables, charts, _ = _drawn(s, tmp_path)
    assert len(charts) == 1 and not tables
    assert [c for c in charts[0].plots[0].categories] == [r[0] for r in s["table"]["rows"]]


@pytest.mark.parametrize("columns,rows,said", [
    (["City", "Sales per sq m"], [["Cairo", "6,100"], ["Alexandria", "4,900"], ["Giza", "4,300"]], "Sales per sq m"),
    (["Project", "Budget ($m)"], [["Bridge", "240"], ["Ring road", "150"], ["Depot", "62"]], "$m"),
    (["Region", "2024", "2025"], [["West", "$12m", "$14m"], ["East", "$9m", "$9m"], ["North", "$4m", "$5m"]], "$m"),
])
def test_a_heading_or_unit_the_chart_has_no_place_for_is_said_over_it(columns, rows, said, tmp_path):
    _, charts, text = _drawn(_slide("The first row leads by far", columns, rows, sub="Latest year"), tmp_path)
    assert charts and said in text and "latest year" in text.lower()


@pytest.mark.parametrize("sub,heading,line", [
    ("Halden and peers, 2025", "Halden peer sales ($m)", "Halden peer sales: Halden and peers, 2025, $m"),
    ("US imports, 2025", "US coffee arrivals (thousand tonnes)", "US coffee arrivals: US imports, 2025, thousand tonnes"),
    ("By city, 2025", "Sales per sq m", "Sales per sq m, by city, 2025"),
])
def test_the_writers_subtitle_keeps_its_names_and_acronyms(sub, heading, line, tmp_path):
    _, charts, text = _drawn(_slide("The first row leads", ["Name", heading], [["A", "39"], ["B", "27"], ["C", "11"]],
                                    sub=sub), tmp_path)
    assert charts and line in text


def test_a_heading_the_subtitle_already_says_is_not_said_twice(tmp_path):
    s = _slide("The west leads", ["Region", "Revenue ($m)"], [["West", "12"], ["East", "9"], ["North", "4"]],
               sub="Revenue by region, USD million")
    _, charts, text = _drawn(s, tmp_path)
    assert charts and text.count("Revenue") == 1 and "$m" not in text


def test_a_percent_heading_puts_the_sign_on_the_bars(tmp_path):
    s = _slide("Two thirds book by phone", ["Channel", "2023 (%)", "2025 (%)"],
               [["Phone", "41", "66"], ["Laptop", "38", "24"], ["Agent", "21", "10"]], sub="Share of bookings")
    _, charts, _ = _drawn(s, tmp_path)
    assert "%" in charts[0].plots[0].series[0].data_labels.number_format


LONG = [("Households with two or more children, survey of 1,200 homes, May 2025", "Average weekly spend on groceries (EGP hundred)"),
        ("الأسر التي لديها طفلان أو أكثر في المدن الأربع، مسح شمل 1,200 منزل، مايو 2025، بالأسعار الثابتة",
         "متوسط الإنفاق الأسبوعي على البقالة والمواد الغذائية المنزلية (مئة جنيه)")]


@pytest.mark.parametrize("sub,heading", LONG, ids=["English", "Arabic"])
def test_nothing_is_cut_off_to_say_the_heading_over_a_chart(sub, heading, tmp_path):
    """The writer's subtitle, the heading and its unit are all on the slide. When one line cannot hold them the table
    is kept, and the plan of the deck says the same."""
    s = _slide("The first city spends the most", ["City", heading], [["Cairo", "61"], ["Alexandria", "49"], ["Giza", "41"]], sub=sub)
    tables, charts, text = _drawn(s, tmp_path)
    seen = " ".join([text] + [" ".join(r) for t in tables for r in t])
    assert sub in seen and heading in seen and tables and not charts
    assert R._chart_kind(s) is None


def test_a_long_line_over_a_chart_is_shown_whole(tmp_path):
    s = _slide("The first city sells the most", ["City", "Net sales per square metre (EGP thousand)"],
               [["Cairo", "61"], ["Alexandria", "49"], ["Giza", "41"]], sub="Stores open at least twelve months in 2025")
    _, charts, text = _drawn(s, tmp_path)
    assert charts and all(x in text for x in ("Net sales per square metre", "Stores open at least twelve months in 2025", "EGP thousand"))


@pytest.mark.parametrize("head", [
    "Metric", "Metrics", "KPIs", "KPIs (2025)", "Measures", "Indicators", "Items", "Line items", "Key metric", "Key metrics",
    "Key indicators", "Performance indicator", "Main performance indicators", "Headline figures", "Key facts", "Statistic",
    "Key assumptions", "مؤشر الأداء", "المؤشر الرئيسي", "أهم المؤشرات", "البيان", "البنود الرئيسية"])
def test_a_first_heading_that_names_measures_in_any_form_keeps_the_table(head):
    rows = [["Pupils", "120", "310"], ["Tutors", "22", "41"], ["Schools", "14", "19"]]
    assert R._table_as_chart({"columns": [head, "2024", "2025"], "rows": rows}) is None


@pytest.mark.parametrize("head", ["Menu item", "Cost line", "Department", "Category", "بند التكلفة"])
def test_a_first_heading_that_names_items_of_one_kind_is_no_measure(head):
    rows = [["First", "120", "310"], ["Second", "60", "91"], ["Third", "34", "49"]]
    assert R._table_as_chart({"columns": [head, "2024", "2025"], "rows": rows})


@pytest.mark.parametrize("head,years", [
    ("Founded", ["1788", "1846", "1978", "2009"]), ("Founded", ["859", "970", "1088"]), ("Built", ["1870", "1902", "1931"]),
    ("Year", ["1846", "1978", "2009"]), ("Year built", ["1788", "1846", "1899"]), ("Opening year", ["1899", "1978", "2009"]),
    ("Opens", ["2027", "2030", "2112"]), ("Established (year)", ["1575", "1614", "1632"]), ("سنة التأسيس", ["1850", "1908", "1957"])])
def test_years_outside_this_century_are_not_amounts(head, years):
    t = {"columns": ["Name", head], "rows": [[n, y] for n, y in zip(("Aldgate", "Marsh Lane", "Copper Yard", "Quayside"), years)]}
    assert R._table_as_chart(t) is None


@pytest.mark.parametrize("head", ["Homes built", "Accounts opened", "Visitors a year", "Orders to date", "Built area (sq m)", "Exports"])
def test_an_amount_written_without_a_comma_is_no_year(head):
    assert R._table_as_chart({"columns": ["Name", head], "rows": [["A", "1250"], ["B", "1480"], ["C", "1820"]]})


def test_a_table_of_key_metrics_may_mix_units_down_its_column():
    """The deck check reads the first heading with the same words, so it asks for one unit along a row, not down."""
    from engines.forge import table_check as TC
    g = {"archetype": "table_focus", "title": "t", "table": {"columns": ["Key metrics", "Halden", "Norvik"], "rows": [
        ["Revenue", "$120m", "$140m"], ["Margin", "12%", "14%"], ["Debt / EBITDA", "2.1x", "3.4x"]]}}
    assert not [m for _w, grid, _p in TC.slide_grids(g) for m in TC.formats(grid)]


def test_a_heading_that_may_name_measures_leaves_the_direction_to_the_figures():
    """"Key figures by unit" heads a table of units: a head count beside a cost with one decimal is no fault. "Key metrics"
    over two regions is one measure per row: there one decimal beside none is."""
    from engines.forge import table_check as TC
    units = TC.Grid(["Key figures by unit", "People", "Cost ($m)"], [["North", "120", "8.5"], ["South", "90", "6.2"], ["East", "45", "3.1"]])
    assert TC.formats(units) == []
    regions = TC.Grid(["Key metrics", "North", "South"], [["Revenue", "$12.5m", "$9m"], ["Margin", "21%", "18%"], ["Staff", "120", "90"]])
    assert len(TC.formats(regions)) == 1
