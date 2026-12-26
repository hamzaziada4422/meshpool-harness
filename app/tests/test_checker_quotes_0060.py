"""D6: what the checker reads as a quote of the chart, and the engine faults it can see: small cases beside the decks of
test_checker_precision.py."""
import re

import pytest

from engines.forge import writer_rules as WR
from engines.forge.chart_text import tables, wrong_rates
from engines.forge.common import load_rules, numbers
from engines.forge.sourced import Sources
from engines.forge.validate_pptx import know

CHART = {"archetype": "bar_takeaway", "chart": {"kind": "bar", "categories": ["Leeds", "York", "Hull"], "unit": "visits, thousand",
                                                "series": [{"name": "Clinic visits", "values": [150, 130, 100]}]}}
TREND = {"archetype": "column_trend", "chart": {"kind": "column", "categories": ["2023", "2024", "2025"], "unit": "$M",
                                                "series": [{"name": "Rental income", "values": [140, 330, 480]}]}}


@pytest.mark.parametrize("slide,said", [
    (CHART, "Hull has 100 thousand clinic visits"),
    (CHART, "Leeds has 150 clinic visits and Hull 100"),
    (CHART, "Leeds and Hull have 250 clinic visits together"),
    (CHART, "Hull employs 240 nurses"),                    # another fact about a town of the chart
    (CHART, "Leeds spent $310M on its clinics"),
    (TREND, "The step of $190M in 2024 depends on two leases"),
    (TREND, "Rental income rose from $140M to $480M"),
    (TREND, "Repairs cost $520M over the three years"),    # another measure
])
def test_a_true_line_or_another_fact_passes(slide, said):
    assert WR.unplotted(dict(slide, title=said)) == []
    assert WR.unplotted(dict(slide, title=said), know(_files(slide), [{"id": "F2", "text": said}])) == []


def _files(slide):
    """The rules of a run whose files hold what the chart plots."""
    c = slide["chart"]
    return know(load_rules(), [{"id": "F1", "text": f"{c['series'][0]['name']} {n}: {v} {c['unit']}"} for n, v in zip(c["categories"], c["series"][0]["values"])])


@pytest.mark.parametrize("slide,said,figure", [
    (CHART, "Hull has 130 clinic visits", "130"),          # the value of another bar
    (TREND, "Rental income rose from $140M to $520M", "$520M"),
    (TREND, "Rental income reached $450M in 2025", "$450M"),
])
def test_a_misquote_is_named(slide, said, figure):
    assert WR.unplotted(dict(slide, title=said), _files(slide)) == [(("title",), [figure])]


@pytest.mark.parametrize("said", ["Leeds has 150 clinic visits and Hull 130", "Leeds and Hull have 270 clinic visits together"])
def test_a_line_of_two_bars_is_judged_by_the_reader(said):
    """Which figure belongs to which name, and what is added up, stands in the words: the reader has them and the chart's values.
    Code used to guess it from the order of the words and stopped true lines."""
    assert WR.unplotted(dict(CHART, title=said), _files(CHART)) == []
    assert tables([CHART["chart"]], [said])[0][:2] == [["in visits, thousand", "Leeds", "York", "Hull"], ["Clinic visits", "150", "130", "100"]]


def test_a_charts_table_says_what_is_actual_and_what_is_not():
    c = {"categories": ["2024A", "2025A", "FY26E"], "unit": "$m", "series": [{"name": "Revenue", "values": [210, None, 247]}]}
    assert tables([c], ["Revenue rose to $247m"]) == [[["in $m", "2024A", "2025A", "FY26E"], ["", "actual", "actual", "forecast"], ["Revenue", "210", "", "247"]]]


def test_a_growth_label_must_come_from_two_of_the_columns():
    c = [{"kind": "column", "categories": ["2023", "2030 target"], "series": [{"name": "Emissions", "values": [842, 488]}]}]
    assert wrong_rates(c, ["CAGR -7.5%"]) == []
    assert wrong_rates(c, ["CAGR -16.6%"])


def test_a_figure_with_a_comma_is_not_a_year():
    ignore = re.compile(r"^(19|20)\d{2}$|^[0-9]{1,2}$")     # rules.yaml, provenance.ignore_numbers
    assert [q[1] for q in numbers("1,950 beds and 2026", ignore)] == [1950]


def test_a_figure_the_trace_did_not_find_has_no_source_whatever_its_line_cites():
    prov = {"slides": {"2": []}, "cites": {"2": {"source": ["F1"], "chart": [], "said": [["$77M", ["F1"]]]}},
            "trace": {"untraced": [{"slide": 2, "figure": "$77M"}]}}
    assert not Sources(prov).has(2, "$77M", 77.0, "$M")
    assert Sources(dict(prov, trace={})).has(2, "$77M", 77.0, "$M")


def test_a_line_that_cites_nothing_among_lines_that_do_has_no_source():
    from engines.forge.sourced import cites_of
    slide = {"title": "Revenue grew to $334m", "title_prov": ["F1"], "source": {"text": "Company accounts", "prov": ["F1"]},
             "bullets": [{"text": "EBITDA reached $70.1m", "prov": ["F2"]}, {"text": "Margin of 21.5%"}]}
    s = Sources({"cites": {"1": cites_of(slide)}})
    assert s.has(1, "$334m", 334.0, "$m") and s.has(1, "$70.1m", 70.1, "$m") and not s.has(1, "21.5%", 21.5, "%")
    bare = {k: v for k, v in slide.items() if k != "title_prov"}               # a title is no exhibit: the source line does not speak for it
    assert not Sources({"cites": {"1": cites_of(bare)}}).has(1, "$334m", 334.0, "$m")
    plain = dict(slide, bullets=[{"text": "EBITDA reached $70.1m"}, {"text": "Margin of 21.5%"}])   # the source line covers all
    assert Sources({"cites": {"1": cites_of(plain)}}).has(1, "21.5%", 21.5, "%")
