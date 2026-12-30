"""Figures that are worked out or have to fit each other: sums, stated rules, totals, shares, growth, stacks, pies and bridges
(defaults/skills/slides/deck.py). Each wrong case stands beside right ones that must stay silent."""
import subprocess
import sys

import pytest
from trace_fixture import BUILD, CSV, FACTS, HEAD, ROWS, SLIDES, WORDS, Deck, all_traced, points_at, saved, write_files

YEARS = ["2025", "2026", "2027", "2028", "2029", "2030"]


@pytest.fixture()
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_files(tmp_path, {"accounts.csv": CSV})
    return tmp_path


def _say(first):
    return [f"**Demand:** {first}, first in the north and then along the coast, as the new contracts started", *WORDS[1:]]


def _deck(say=WORDS, figures=None, files=("accounts.csv",), rows=ROWS, line=None, source="Management accounts", head=HEAD, title="Key figures, EUR m"):
    d = Deck()
    d.given(*files)
    if figures:
        d.figures(figures)
    p = d.page("The year held up against the plan", source=source)
    a, b = p.body.cols(1, 1)
    if line:
        p.line(a, YEARS[:len(line[1])], {line[0]: line[1]}, title=line[2])
    else:
        p.table(a, [head, *rows], title=title)
    p.bullets(b, *say, head="What moved")
    return d


# ------------------------------------------------------------------------------- the owner's third number
def test_the_owners_point_off_its_line_is_named(tmp_path):
    """The projection adds 1.5 points a year from 18, so 2030 is 25.5. The wrong deck shows 28.5 and nothing said so."""
    (tmp_path / "deck.py").write_bytes((SLIDES / "deck.py").read_bytes())
    (tmp_path / "facts.md").write_text(FACTS, encoding="utf-8")
    (tmp_path / "build.py").write_text(BUILD, encoding="utf-8")
    r = subprocess.run([sys.executable, "build.py", "bad"], cwd=tmp_path, capture_output=True, text=True, encoding="utf-8")
    assert r.returncode == 0, r.stderr
    named = [x for x in r.stdout.splitlines() if x.startswith("slide 4:") and "28.5" in x]
    assert len(named) == 1 and "25.5" in named[0] and "2030" in named[0] and "1.5" in named[0], r.stdout
    assert not [x for x in r.stdout.splitlines() if x.startswith("slide 4:") and "27" in x and "28.5" not in x], r.stdout     # the point after it is right


# ------------------------------------------------------------------------------- a stated rule
RULE = "Share of sales was 12% in 2025. The plan adds 2 points a year.\n"
RIGHT_LINE = [12, 14, 16, 18, 20, 22]


@pytest.mark.parametrize("at,typed,right", [(1, 15, "14"), (3, 13, "18"), (5, 24, "22")])
def test_a_point_that_leaves_the_stated_rule_is_wrong(here, at, typed, right):
    write_files(here, {"plan.md": RULE})
    vals = [*RIGHT_LINE[:at], typed, *RIGHT_LINE[at + 1:]]
    faults, _ = saved(_deck(files=("plan.md",), line=("Share of sales", vals, "Share of sales, %")), "rule.pptx")
    assert len(faults) == 1 and points_at(faults, str(typed), right, YEARS[at], slide=1), faults


def test_growth_by_a_stated_rate_is_followed_point_by_point(here):
    write_files(here, {"plan.md": "Revenue was EUR 10.0m in 2025. The plan grows it by 8% a year.\n"})
    right = [10.0, 10.8, 11.7, 12.6, 13.6, 14.7]
    faults, said = saved(_deck(files=("plan.md",), line=("Revenue", right, "Revenue, EUR m")), "rate.pptx")
    assert faults == [] and all_traced(said), said
    faults, _ = saved(_deck(files=("plan.md",), line=("Revenue", [*right[:4], 15.6, 14.7], "Revenue, EUR m")), "rate2.pptx")
    assert len(faults) == 1 and points_at(faults, "15.6", "13.6", "2029"), faults


def test_the_rule_may_stand_in_the_source_line(here):
    write_files(here, {"plan.md": "Share of sales was 12% in 2025.\n"})
    vals = [12, 14, 16, 18, 23, 22]
    faults, _ = saved(_deck(files=("plan.md",), line=("Share of sales", vals, "Share of sales, %"), source="Plan; team projection at 2 points a year"), "line.pptx")
    assert len(faults) == 1 and points_at(faults, "23", "20", "2029"), faults


def test_a_series_that_only_looks_regular_is_never_accused(here):
    """No rule is stated anywhere: the jump in 2028 may be a new plant."""
    write_files(here, {"plan.md": "Share of sales was 12% in 2025.\n"})
    faults, said = saved(_deck(files=("plan.md",), line=("Share of sales", [12, 14, 16, 21, 23, 25], "Share of sales, %")), "jump.pptx")
    assert faults == [] and "figures traced. Look at slide 1" in said, said


# ------------------------------------------------------------------------------- a sum that comes with the figure
@pytest.mark.parametrize("text,how,gives", [
    ("25%", "(10.5 - 8.9) / 10.5", "15.2"),
    ("EUR 4.2m", "8.9 - 1.6 - 2.8", "4.5"),
    ("8.2%", "(8.9 / 7.6) ** (1 / 4) - 1", "4."),
])
def test_a_sum_that_gives_another_figure_is_a_fault(here, text, how, gives):
    faults, _ = saved(_deck(_say(f"the change came to {text}"), {"change": (text, how)}), "sum.pptx")
    assert len(faults) == 1 and points_at(faults, text, gives), faults


@pytest.mark.parametrize("text,how", [("15%", "(10.5 - 8.9) / 10.5"), ("EUR 4.5m", "8.9 - 1.6 - 2.8"), ("4%", "(8.9 / 7.6) ** (1 / 4) - 1"), ("EUR 40k", "assumed")])
def test_a_sum_that_fits_and_an_assumption_are_traced(here, text, how):
    faults, said = saved(_deck(_say(f"the change came to {text}"), {"change": (text, how)}), "fits.pptx")
    assert faults == [] and all_traced(said), said


def test_an_amount_at_a_stated_rate_is_traced(here):
    write_files(here, {"rate.md": "Export sales were USD 5.0m in 2026. Rate used: 1 USD = 0.92 EUR.\n"})
    d = _deck(_say("export sales came to EUR 4.6m at 0.92 EUR for a dollar"), {"exports": ("EUR 4.6m", "5.0 * 0.92")}, files=("accounts.csv", "rate.md"))
    faults, said = saved(d, "rate.pptx")
    assert faults == [] and all_traced(said), said


# ------------------------------------------------------------------------------- worked out on the page
@pytest.mark.parametrize("right,wrong,gives", [
    ("revenue grew 17% from 2025 to 2026", "revenue grew 27% from 2025 to 2026", "17"),
    ("EBITDA was 18% of revenue in 2026", "EBITDA was 28% of revenue in 2026", "18"),
    ("revenue rose by EUR 1.3m from 2025 to 2026", "revenue rose by EUR 2.3m from 2025 to 2026", "1.3"),
])
def test_growth_shares_and_differences_are_worked_out_again(here, right, wrong, gives):
    faults, said = saved(_deck(_say(right)), "right.pptx")
    assert faults == [] and all_traced(said), said
    faults, _ = saved(_deck(_say(wrong)), "wrong.pptx")
    assert len(faults) == 1 and points_at(faults, gives, slide=1), faults


def test_a_yearly_rate_over_the_wrong_number_of_years(here):
    """7.1 to 8.94 over 2022 to 2026 is 4 years and 5.9% a year. Over 3 years it would be 8.0%, which is what was written."""
    write_files(here, {"long.csv": "EUR m,2022,2026\nRevenue,7.10,8.94\nEBITDA,1.02,1.63\nNet debt,3.35,2.79\nCapital spending,0.52,0.68\n"})
    rows = [["Revenue", "7.1", "8.9"], ["EBITDA", "1.0", "1.6"], ["Net debt", "3.4", "2.8"], ["Capital spending", "0.5", "0.7"]]
    page = dict(files=("long.csv",), rows=rows, head=["EUR m", "2022", "2026"])
    faults, said = saved(_deck(_say("revenue grew 5.9% a year from 2022 to 2026"), **page), "cagr.pptx")
    assert faults == [] and all_traced(said), said
    faults, _ = saved(_deck(_say("revenue grew 8.0% a year from 2022 to 2026"), **page), "cagr3.pptx")
    assert len(faults) == 1 and points_at(faults, "8.0%", "5.9%", "4 years"), faults


def test_a_total_of_a_table_is_added_up(here):
    head, rows = ["Region", "Sales"], [["North", "4.0"], ["South", "4.9"], ["West", "1.1"], ["Total", "10.0"]]
    write_files(here, {"regions.csv": "Region,Sales (EUR m)\nNorth,4.0\nSouth,4.9\nWest,1.1\n"})
    faults, said = saved(_deck(files=("regions.csv",), rows=rows, head=head, title="Sales by region, EUR m"), "total.pptx")
    assert faults == [] and all_traced(said), said
    faults, _ = saved(_deck(files=("regions.csv",), rows=[*rows[:3], ["Total", "11.0"]], head=head, title="Sales by region, EUR m"), "total2.pptx")
    assert points_at(faults, "11.0", "10"), faults


# ------------------------------------------------------------------------------- a finished file, whoever made it
def _chart(kind, names, series, title):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Where the sales come from"
    data = CategoryChartData()
    data.categories = names
    for n, v in series.items():
        data.add_series(n, v)
    ch = s.shapes.add_chart(kind, Inches(1), Inches(2), Inches(8), Inches(4.5), data).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = title
    return prs


def _wrong(prs):
    import deck
    return [deck._wrong_said(x) for x in deck._trace(prs, []).wrong]


def test_a_pie_that_does_not_reach_100(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    names = ["Dairy", "Snacks", "Frozen"]
    said = _wrong(_chart(T.PIE, names, {"Share": [50, 25, 15]}, "Share of sales, %"))
    assert len(said) == 1 and "90" in said[0], said
    for right in ([33.3, 33.3, 33.3], [33.4, 33.4, 33.3], [50, 25, 25], [0.5, 0.25, 0.25]):
        assert _wrong(_chart(T.PIE, names, {"Share": right}, "Share of sales, %")) == [], right
    assert _wrong(_chart(T.PIE, names, {"Sales": [12, 7, 4]}, "Sales, EUR m")) == []          # amounts need no 100


def test_a_stack_that_does_not_reach_its_total(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    parts = {"North": [3.0, 4.0], "South": [4.0, 5.0]}
    said = _wrong(_chart(T.COLUMN_STACKED, ["2025", "2026"], {**parts, "Total": [7.0, 10.0]}, "Sales, EUR m"))
    assert len(said) == 1 and "2026" in said[0] and "10" in said[0] and "9" in said[0], said
    for total in ([7.0, 9.0], [7.0, 9.1]):                     # parts that were rounded before they were added
        assert _wrong(_chart(T.COLUMN_STACKED, ["2025", "2026"], {**parts, "Total": total}, "Sales, EUR m")) == [], total


@pytest.mark.parametrize("last,off", [(9.7, True), (8.9, False)])
def test_a_bridge_that_does_not_close_in_a_finished_file(here, last, off):
    """save() names it for its own script. Nothing did for the file at the end of the turn."""
    from pptx import Presentation
    d = Deck()
    p = d.page("Lower prices took the result down", source="Management accounts")
    p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Actual", last)], title="EBITDA, EUR m")
    saved(d, "bridge.pptx")
    said = _wrong(Presentation("bridge.pptx"))
    assert bool(said) == off and (not off or "9.7" in said[0] and "8.9" in said[0]), said
