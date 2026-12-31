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
    if say:                                                      # free words beside a figure may say why it differs: without them it can be wrong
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


@pytest.mark.parametrize("shown,label,traced", [
    ("8 points", "gap to close", False), ("8 points", "difference", False), ("9 points", "gap to close", False), ("8 points", "gap in staff cover", False), ("8%", "gap to close", False)])
def test_a_gap_between_two_figures_is_not_worked_out(shown, label, traced):
    """With the script's own sums "8 points, gap to close" is traced. Without them (a deck made by hand, a restart) it is not, and it is not wrong."""
    import deck
    prs = _slide(f"{shown} {label}", page="Private label is 18% of our sales, 8 points below the US average")
    from pptx.util import Inches
    prs.slides[0].shapes.add_textbox(Inches(0.5), Inches(4), Inches(8), Inches(1)).text_frame.text = "26% US grocery average"
    got = deck._trace(prs, [deck._Source("facts.md", text=FACTS)])
    mine = [t for t in got.found if t.item.shown == shown and "title" not in t.item.where]
    assert got.wrong == [] and len(mine) == 1 and (mine[0].state == "traced") is traced, [(t.item.label, t.state) for t in got.found]


# ------------------------------------------------------------------------------- a stated rule
RULE = "Share of sales was 12% in 2025. The plan adds 2 points a year.\n"
RIGHT_LINE = [12, 14, 16, 18, 20, 22]


@pytest.mark.parametrize("at,typed,right", [(1, 15, "14"), (3, 13, "18")])
def test_a_point_that_leaves_the_stated_rule_is_wrong(here, at, typed, right):
    write_files(here, {"plan.md": RULE})
    vals = [*RIGHT_LINE[:at], typed, *RIGHT_LINE[at + 1:]]
    faults, _ = saved(_deck(say=(), files=("plan.md",), line=("Share of sales", vals, "Share of sales, %")), "rule.pptx")
    assert len(faults) == 1 and points_at(faults, str(typed), right, YEARS[at], slide=1), faults


@pytest.mark.parametrize("vals,say", [([*RIGHT_LINE[:5], 24], ()), ([*RIGHT_LINE[:4], 20.5, 20.5], ())], ids=["the last point", "the end stays level"])
def test_a_point_that_may_have_another_reason_is_asked_about(here, vals, say):
    """The end of a line may be a level that is reached."""
    write_files(here, {"plan.md": RULE})
    d = _deck(say=say, files=("plan.md",), line=("Share of sales", vals, "Share of sales, %"))
    faults, said = saved(d, "rule.pptx")
    assert not any("the slide says" in w for _, w in faults) and not d._trace.wrong, (faults, said)
    assert d._trace.untraced and all("2 points a year gives" in x.why for x in d._trace.untraced if "chart" in x.item.where), said


def test_words_beside_a_line_hide_no_point_that_leaves_the_rule(here):
    write_files(here, {"plan.md": RULE})
    faults, _ = saved(_deck(say=WORDS, files=("plan.md",), line=("Share of sales", [12, 14, 16, 13, 20, 22], "Share of sales, %")), "rule.pptx")
    assert points_at(faults, "13", "18", YEARS[3], slide=1), faults


def test_growth_by_a_stated_rate_is_followed_point_by_point(here):
    write_files(here, {"plan.md": "Revenue was EUR 10.0m in 2025. The plan grows it by 8% a year.\n"})
    right = [10.0, 10.8, 11.7, 12.6, 13.6, 14.7]
    faults, said = saved(_deck(files=("plan.md",), line=("Revenue", right, "Revenue, EUR m")), "rate.pptx")
    assert faults == [] and all_traced(said), said
    faults, _ = saved(_deck(say=(), files=("plan.md",), line=("Revenue", [*right[:4], 15.6, 14.7], "Revenue, EUR m")), "rate2.pptx")
    assert len(faults) == 1 and points_at(faults, "15.6", "13.6", "2029"), faults


def test_the_rule_may_stand_in_the_source_line(here):
    write_files(here, {"plan.md": "Share of sales was 12% in 2025.\n"})
    vals = [12, 14, 16, 18, 23, 22]
    faults, _ = saved(_deck(say=(), files=("plan.md",), line=("Share of sales", vals, "Share of sales, %"), source="Plan; team projection at 2 points a year"), "line.pptx")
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


def test_an_amount_at_a_stated_rate_is_no_fault(here):
    write_files(here, {"rate.md": "Export sales were USD 5.0m in 2026. Rate used: 1 USD = 0.92 EUR.\n"})
    d = _deck(_say("export sales came to EUR 4.6m at 0.92 EUR for a dollar"), {"exports": ("EUR 4.6m", "5.0 * 0.92")}, files=("accounts.csv", "rate.md"))
    faults, said = saved(d, "rate.pptx")
    assert faults == [], said


# ------------------------------------------------------------------------------- worked out on the page
@pytest.mark.parametrize("right,wrong", [
    ("revenue grew 17% from 2025 to 2026", "revenue grew 27% from 2025 to 2026"),
    ("EBITDA was 18% of revenue in 2026", "EBITDA was 28% of revenue in 2026"),
    ("revenue rose by EUR 1.3m from 2025 to 2026", "revenue rose by EUR 2.3m from 2025 to 2026"),
])
def test_growth_shares_and_differences_are_worked_out_again(here, right, wrong):
    faults, said = saved(_deck(_say(right)), "right.pptx")
    assert faults == [] and all_traced(said), said
    faults, said = saved(_deck(_say(wrong)), "wrong.pptx")
    assert not faults and "Not traced" in said and "figures traced. Look at slide 1" in said, (faults, said)


def test_a_yearly_rate_over_the_wrong_number_of_years(here):
    """7.1 to 8.94 over 2022 to 2026 is 4 years and 5.9% a year. Over 3 years it would be 8.0%, which is what was written."""
    write_files(here, {"long.csv": "EUR m,2022,2026\nRevenue,7.10,8.94\nEBITDA,1.02,1.63\nNet debt,3.35,2.79\nCapital spending,0.52,0.68\n"})
    rows = [["Revenue", "7.1", "8.9"], ["EBITDA", "1.0", "1.6"], ["Net debt", "3.4", "2.8"], ["Capital spending", "0.5", "0.7"]]
    page = dict(files=("long.csv",), rows=rows, head=["EUR m", "2022", "2026"])
    faults, said = saved(_deck(_say("revenue grew 5.9% a year from 2022 to 2026"), **page), "cagr.pptx")
    assert faults == [] and all_traced(said), said
    faults, said = saved(_deck(_say("revenue grew 8.0% a year from 2022 to 2026"), **page), "cagr3.pptx")
    assert faults == [] and "8.0%" in said.partition("Not traced")[2], said


def test_a_total_that_only_the_slide_has_is_not_traced(here):
    head, rows = ["Region", "Sales"], [["North", "4.0"], ["South", "4.9"], ["West", "1.1"], ["Total", "10.0"]]
    write_files(here, {"regions.csv": "Region,Sales (EUR m)\nNorth,4.0\nSouth,4.9\nWest,1.1\n"})
    faults, said = saved(_deck(files=("regions.csv",), rows=rows, head=head, title="Sales by region, EUR m"), "total.pptx")
    assert faults == [] and "10.0" in said.partition("Not traced")[2], said
    faults, said = saved(_deck(files=("regions.csv",), rows=[*rows[:3], ["Total", "11.0"]], head=head, title="Sales by region, EUR m"), "total2.pptx")
    assert faults == [] and "11.0" in said.partition("Not traced")[2], (faults, said)


# ------------------------------------------------------------------------------- a finished file, whoever made it
def _chart(kind, names, series, title, fmt="General", change=None):
    from pptx import Presentation
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Where the sales come from"
    data = CategoryChartData(number_format=fmt)
    data.categories = names
    for n, v in series.items():
        data.add_series(n, v)
    ch = s.shapes.add_chart(kind, Inches(1), Inches(2), Inches(8), Inches(4.5), data).chart
    ch.has_title = True
    ch.chart_title.text_frame.text = title
    if change:
        change(ch)
    return prs


def _told(prs):
    """What the writer is told of figures that do not fit with those beside them. It calls none of them wrong: a net debt, a basket
    or a merger are written like sums that fail, and only a source says which figure is off."""
    import deck
    got = deck._trace(prs, [])
    assert not got.wrong, [deck._wrong_said(x) for x in got.wrong]
    return [f"{x.item.where}, {x.item.label}, {x.item.period}: {x.item.shown}, but {x.why}" for x in got.found if x.remark]


def test_a_pie_that_does_not_reach_100(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    names = ["Dairy", "Snacks", "Frozen"]
    said = _told(_chart(T.PIE, names, {"Share": [50, 25, 15]}, "Share of sales, %"))
    assert said == []                                            # a finished file is not added up: save() does it for its own charts
    for right in ([33.3, 33.3, 33.3], [33.4, 33.4, 33.3], [50, 25, 25], [0.5, 0.25, 0.25]):
        assert _told(_chart(T.PIE, names, {"Share": right}, "Share of sales, %")) == [], right
    assert _told(_chart(T.PIE, names, {"Sales": [12, 7, 4]}, "Sales, EUR m")) == []          # amounts need no 100


def test_a_stack_that_does_not_reach_its_total(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    parts = {"North": [3.0, 4.0], "South": [4.0, 5.0]}
    # shown with one decimal: whole numbers 4 and 5 may be 4.4 and 5.3 and then make 10
    said = _told(_chart(T.COLUMN_STACKED, ["2025", "2026"], {**parts, "Total": [7.0, 10.0]}, "Sales, EUR m", "0.0"))
    assert said == []                                            # not added up
    for total in ([7.0, 9.0], [7.0, 9.1]):                     # parts that were rounded before they were added
        assert _told(_chart(T.COLUMN_STACKED, ["2025", "2026"], {**parts, "Total": total}, "Sales, EUR m", "0.0")) == [], total
    assert _told(_chart(T.COLUMN_STACKED, ["2025", "2026"], {**parts, "Total": [7.0, 10.0]}, "Sales, EUR m")) == []


@pytest.mark.parametrize("last", [9.7, 8.9])
def test_a_bridge_in_a_finished_file_is_not_closed_again(here, last):
    """save() names it for its own script. The file at the end of the turn is not added up."""
    from pptx import Presentation
    d = Deck()
    p = d.page("Lower prices took the result down", source="Management accounts")
    p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Actual", last)], title="EBITDA, EUR m")
    saved(d, "bridge.pptx")
    assert _told(Presentation("bridge.pptx")) == []


# ------------------------------------------------------------------------------- the same kinds of fault in other clothes, each beside right ones
# Hand-made files, traced as the end of a turn traces them. want: how many figures are wrong; None: nothing wrong and every figure traced.
ACC = {"accounts.csv": CSV}
LONG = {"long.csv": "EUR m,2022,2023,2024,2025,2026\nRevenue,7.10,7.31,7.45,7.62,8.94\nEBITDA,1.02,1.05,1.11,1.21,1.63\nNet debt,3.35,3.30,3.21,3.08,2.79\n"}
MARGINS = {"m.md": "Gross margin was 38.1% in 2025 and 39.2% in 2026.\nNet margin was 7.1% in 2025 and 6.4% in 2026.\n"}
RATE = {"rate.md": "Export sales were USD 5.0m in 2026. Rate used: 1 USD = 0.92 EUR.\n"}


def _traced(prs, files):
    import deck
    write_files(".", files)
    got = deck._trace(prs, [deck._Source(f, f) for f in files])
    return [deck._wrong_said(t) for t in got.wrong], [(t.item.shown, t.why) for t in got.untraced]


def _slide(say="", rows=None, head=None, title="Key figures, EUR m", page="The year held up"):
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = page
    if say:
        s.shapes.add_textbox(Inches(0.5), Inches(1.5), Inches(8), Inches(1)).text_frame.text = say
    if rows:
        s.shapes.add_textbox(Inches(0.5), Inches(2.6), Inches(6), Inches(0.4)).text_frame.text = title
        t = s.shapes.add_table(len(rows) + 1, len(head), Inches(0.5), Inches(3), Inches(8), Inches(3)).table
        for r, row in enumerate([head, *rows]):
            for c, v in enumerate(row):
                t.cell(r, c).text = v
    return prs


def _judge(got, want, *words):
    """want: None when all is traced, else how many are wrong. 0 is a figure that no source has: not wrong, and never passed.
    "told": the figures beside it give another one. The writer is told which, and it is not called wrong."""
    wrong, open_ones = got
    if want is None:
        assert (wrong, open_ones) == ([], [])
    elif want == "told":
        assert not wrong and any(w in why for w in words for _, why in open_ones), got
    else:
        assert len(wrong) == want, got
        assert not want or all(any(w in x for x in wrong) for w in words), wrong


@pytest.mark.parametrize("say,files,want,right", [
    ("Revenue grew 17% from 2025 to 2026.", ACC, None, ""), ("Revenue grew 27% from 2025 to 2026.", ACC, 0, "17%"),
    ("Revenue rose 17% in 2026.", ACC, None, ""), ("Revenue rose 7% in 2026.", ACC, 0, "17%"),
    ("Revenue was up 17% on 2025.", ACC, None, ""), ("Revenue was up 12% on 2025.", ACC, 0, "17%"),
    ("Net debt fell 9% in 2026.", ACC, None, ""), ("Net debt fell 19% in 2026.", ACC, 0, "9%"),
    ("Net debt fell by EUR 0.3m in 2026.", ACC, None, ""), ("Net debt fell by EUR 0.8m in 2026.", ACC, 0, "0.3"),          # A2 held the 0.3 against the debt itself
    ("Gross margin rose 1.1 points in 2026.", MARGINS, None, ""), ("Gross margin rose 2.1 points in 2026.", MARGINS, 0, "1.1"),
    ("EBITDA was 18% of revenue in 2026.", ACC, None, ""), ("EBITDA was 18% of revenue in 2025.", ACC, 0, "16%"),
    ("EBITDA margin was 18.2% in 2026.", ACC, None, ""), ("EBITDA margin was 21.2% in 2026.", ACC, 0, "18.2%"),
    ("Revenue averaged EUR 8.3m over 2025 and 2026.", ACC, 0, ""), ("Revenue averaged EUR 9.3m over 2025 and 2026.", ACC, 0, "8.3"),
    ("Average revenue 2022-2026 was EUR 7.7m.", LONG, 0, ""), ("Average revenue 2022-2026 was EUR 7.1m.", LONG, 0, "7.7"),
    ("Export sales came to EUR 4.6m in 2026.", RATE, 0, ""), ("Export sales came to EUR 5.4m in 2026.", RATE, 0, "4.6"),
])
def test_what_the_words_work_out_is_worked_out_again(here, say, files, want, right):
    _judge(_traced(_slide(say), files), want, right)


@pytest.mark.parametrize("say", [
    "Organic revenue grew 12% in 2026.", "Revenue excluding returns grew 14% in 2026.", "Revenue per shop grew 4% in 2026.", "Revenue in Germany grew 27% in 2026.",
    "Revenue grew 27% in March 2026.", "Revenue grew 4% last quarter.", "Revenue could grow 27% in 2027.", "Revenue should grow 10% in 2026, says the budget.",
    "The market grew 4% in 2026.", "EBITDA was 9% of assets in 2026.", "EBITDA was about 20% of revenue in 2026.", "Net debt grew 9% in 2026."])
def test_a_figure_about_something_else_is_not_worked_out(here, say):
    _judge(_traced(_slide(say), ACC), 0)


@pytest.mark.parametrize("say,want,words", [
    ("Revenue grew 5.9% a year from 2022 to 2026.", None, []), ("EBITDA CAGR 2022-26: 12.4%", None, []), ("Revenue grew 26% from 2022 to 2026.", None, []),
    ("Revenue grew 8.0% a year from 2022 to 2026.", 0, ["5.9% a year over 4 years", "8.0% would take 3 years"]),
    ("Revenue grew 4.7% a year from 2022 to 2026.", 0, ["5.9% a year over 4 years", "4.7% would take 5 years"]),
    ("EBITDA CAGR 2022-26: 16.9%", 0, ["12.4% a year over 4 years", "16.9% would take 3 years"]),
    ("Revenue grew 26% a year from 2022 to 2026.", 0, ["6% a year over 4 years"]),
])
def test_a_rate_a_year_names_the_years_it_was_worked_out_over(here, say, want, words):
    _judge(_traced(_slide(say), LONG), want, *words)


YEAR2, KPI = ["EUR m", "2025", "2026"], "Key figures, EUR m"


@pytest.mark.parametrize("rows,head,files,want,right", [
    ([["Revenue", "7.6", "8.9", "17%"], ["EBITDA", "1.2", "1.6", "35%"]], [*YEAR2, "Change"], ACC, None, ""),
    ([["Revenue", "7.6", "8.9", "27%"], ["EBITDA", "1.2", "1.6", "35%"]], [*YEAR2, "Change"], ACC, "told", "17%"),
    ([["Revenue", "7.6", "8.9", "+1.3"], ["Net debt", "3.1", "2.8", "-0.3"]], [*YEAR2, "Change"], ACC, None, ""),
    ([["Revenue", "7.6", "8.9", "+1.3"], ["Net debt", "3.1", "2.8", "-1.3"]], [*YEAR2, "Change"], ACC, "told", "0.3"),
    ([["Revenue", "7.1", "8.9", "5.9%"], ["EBITDA", "1.0", "1.6", "12.4%"]], ["EUR m", "2022", "2026", "CAGR 2022-26"], LONG, None, ""),
    ([["Revenue", "7.1", "8.9", "8.0%"], ["EBITDA", "1.0", "1.6", "12.4%"]], ["EUR m", "2022", "2026", "CAGR"], LONG, "told", "4 years"),
    ([["Revenue", "7.6", "8.9"], ["Growth, %", "", "17%"], ["EBITDA", "1.2", "1.6"], ["EBITDA margin", "16%", "18%"]], YEAR2, ACC, 0, ""),
    ([["Revenue", "7.6", "8.9"], ["Growth, %", "", "27%"], ["EBITDA", "1.2", "1.6"], ["EBITDA margin", "16%", "18%"]], YEAR2, ACC, 0, ""),
    ([["Revenue", "7.6", "8.9"], ["Growth, %", "", "17%"], ["EBITDA", "1.2", "1.6"], ["EBITDA margin", "16%", "28%"]], YEAR2, ACC, "told", "18%"),
    ([["Online", "1,200", "1,350", "1,500", "11.8%"], ["Shops", "2,300", "2,250", "2,100", "-4.4%"]], ["EUR k", "2024", "2025", "2026", "CAGR 2024-26"], {}, 0, ""),
    ([["Online", "1,200", "1,350", "1,500", "7.7%"], ["Shops", "2,300", "2,250", "2,100", "-4.4%"]], ["EUR k", "2024", "2025", "2026", "CAGR 2024-26"], {}, 0, ""),
    ([["Revenue", "8", "9", "17%"], ["EBITDA", "1.2", "1.6", "35%"]], [*YEAR2, "Change"], {}, 0, ""),          # 7.6 and 8.9, shown without a decimal
    ([["Revenue", "10.0", "8.9", "-21%"]], ["EUR m", "Plan", "Actual", "Variance"], {}, 0, ""),
    ([["Revenue", "10.0", "8.9", "-11%"]], ["EUR m", "Plan", "Actual", "Variance"], {}, 0, ""),
    ([["Revenue", "10.0", "8.9", "12%"]], ["EUR m", "Plan", "Actual", "Variance"], {}, 0, ""),                 # against the other base
    ([["Revenue", "7.6", "8.9", "4%"], ["EBITDA", "1.2", "1.6", "6%"]], [*YEAR2, "Growth to 2030"], ACC, 0, ""),
    ([["Revenue", "7.6", "8.9", "4%"], ["EBITDA", "1.2", "1.6", "6%"]], [*YEAR2, "Organic growth"], ACC, 0, ""),
])
def test_a_column_or_a_row_worked_out_from_those_beside_it(here, rows, head, files, want, right):
    _judge(_traced(_slide("", rows, head), files), want, right)


REGIONS = {"regions.csv": "Region,Sales (EUR m)\nNorth,4.0\nSouth,4.9\nWest,1.1\n"}
N3, HS, BY = [["North", "4.0"], ["South", "4.9"], ["West", "1.1"]], ["Region", "Sales"], "Sales by region, EUR m"


@pytest.mark.parametrize("rows,head,title,files,want,right", [
    ([*N3, ["Total", "10.0"]], HS, BY, REGIONS, 0, ""),
    ([*N3, ["Total", "11.0"]], HS, BY, REGIONS, 0, ""),
    ([*N3, ["Total sales", "9.0"]], HS, BY, {}, 0, ""),
    ([["North", "1,204"], ["South", "2,310"], ["Total", "3,541"]], ["Region", "Tonnes"], "Volumes, t", {}, 0, ""),
    ([["Germany", "4.0", "2.0", "6.0"], ["Spain", "1.0", "2.0", "5.0"]], ["Country", "Online", "Resale", "Total"], "Sales, EUR m", {}, 0, ""),
    ([["Fixed assets", "5.0"], ["Current assets", "3.0"], ["Total assets", "9.0"], ["Equity", "4.5"], ["Debt", "4.5"], ["Total liabilities", "9.0"]], ["EUR m", "2026"], "Balance sheet, EUR m", {}, 0, ""),
    ([["Dairy", "33%"], ["Snacks", "33%"], ["Frozen", "23%"], ["Total", "100%"]], ["Category", "Share"], "Share of sales", {}, 0, ""),
    ([["Online", "2.8", "42%"], ["Shops", "3.9", "68%"], ["Total", "6.7", "100%"]], ["Channel", "Sales, EUR m", "Share"], "Sales by channel", {}, 0, ""),
    ([["Online", "2.8", "42%"], ["Shops", "3.9", "58%"], ["Total", "6.7", "100%"]], ["Channel", "Sales, EUR m", "Share"], "Sales by channel", {}, 0, ""),
    ([["North", "4.0", "40%"], ["South", "4.9", "59%"], ["West", "1.1", "11%"]], ["Region", "Sales, EUR m", "Share of total"], "Sales by region", {}, 0, ""),
    ([["A", "4.0%"], ["B", "6.0%"], ["Average", "6.8%"]], ["Plant", "Scrap"], "Scrap, %", {}, 0, ""),
    # right: rounding, subtotals nobody marked, parts of rows, a chosen few, a product, people counted twice, a weighted average, other shares
    ([*N3, ["Total", "10.1"]], HS, BY, {}, 0, ""),
    ([*N3, ["Total", "12.0"]], HS, BY, {"regions.csv": REGIONS["regions.csv"] + "East,2.0\n"}, 0, ""),
    ([*N3, ["Total", "12.0"]], HS, "Largest regions, EUR m", {}, 0, ""),
    ([["Europe", "10.0"], ["Germany", "6.0"], ["France", "4.0"], ["Asia", "5.0"], ["Total", "15.0"]], HS, BY, {}, 0, ""),
    ([["Germany", "6.0"], ["France", "4.0"], ["Europe", "10.0"], ["Asia", "5.0"], ["Total", "15.0"]], HS, BY, {}, 0, ""),
    ([["North", "10.0"], ["of which online", "6.0"], ["South", "5.0"], ["Total", "15.0"]], HS, BY, {}, 0, ""),
    ([["North", "4.0"], ["South", "5.0"], ["Of it new", "0.8"], ["Of it export", "1.1"], ["Total", "9.0"]], HS, BY, {}, 0, ""),
    ([["North", "4.0"], ["  Oslo", "1.8"], ["South", "5.0"], ["  Rome", "3.1"], ["Total", "9.0"]], HS, BY, {}, 0, ""),
    ([["North", "4.0"], ["  Oslo", "1.8"], ["South", "5.0"], ["  Rome", "3.1"], ["Total", "9.6"]], HS, BY, {}, 0, ""),
    ([["Revenue", "8.9"], ["EBITDA", "1.6"], ["Total debt", "2.8"]], ["EUR m", "2026"], KPI, {}, 0, ""),
    ([["Gross sales", "10.0"], ["Less returns", "1.0"], ["Total", "9.0"]], ["", "EUR m"], "Sales, EUR m", {}, 0, ""),
    ([["Shop A", "4,100"], ["Shop B", "3,050"], ["Total", "5,900"]], ["Shop", "Customers"], "Customers by shop", {}, 0, ""),
    ([["North", "5.0"], ["South", "4.5"], ["Eliminations", "0.6"], ["Total", "8.9"]], HS, BY, {}, 0, ""),
    ([["North", "5.0"], ["South", "4.5"], ["Eliminations", "0.6"], ["Total", "9.6"]], HS, BY, {}, 0, ""),
    ([["Site visit", "2"], ["Design", "6"], ["Build", "12"], ["Total", "16"]], ["Phase", "Weeks"], "Time plan", {}, 0, ""),          # design and build overlap
    ([["Site visit", "2"], ["Design", "6"], ["Build", "12"], ["Total", "23"]], ["Phase", "Weeks"], "Time plan", {}, 0, ""),          # 26 would leave room for a phase that is not on the slide
    ([["Chairs", "3", "40", "120"], ["Desks", "2", "100", "200"]], ["Item", "Pieces", "Price, EUR", "Total, EUR"], "The order", {}, 0, ""),
    ([["North", "33.3", "4%"], ["South", "33.3", "5%"], ["West", "33.3", "9%"], ["Total", "100.0", "6%"]], ["Region", "Sales, EUR m", "Growth"], "Sales by region", {}, 0, ""),
    ([["Dairy", "33%"], ["Snacks", "33%"], ["Frozen", "33%"], ["Total", "100%"]], ["Category", "Share"], "Share of sales", {}, 0, ""),
    ([["A", "4.0%"], ["B", "6.0%"], ["Average", "5.6%"]], ["Plant", "Scrap"], "Scrap, %", {}, 0, ""),
    ([["North", "4.0", "12%"], ["South", "4.9", "9%"], ["West", "1.1", "31%"]], ["Region", "Sales, EUR m", "Market share"], "Sales by region", {}, 0, ""),
])
def test_totals_averages_and_shares_of_a_table_call_nothing_wrong(here, rows, head, title, files, want, right):
    """They are not added up: a total that no source has is not traced, right or wrong."""
    _judge(_traced(_slide("", rows, head, title), files), want, right)


def _no_fill(at, labels=False):
    def change(ch):
        s = ch.plots[0].series[at]
        s.format.fill.background()
        if labels:
            s.data_labels.show_value = True
    return change


STEPS = ["Budget", "Price", "Volume", "Actual"]


def _steps(last):
    return {"Base": [0, 8.9, 8.9, 0], "Total": [10.5, None, None, last], "Up": [None, None, 0.8, None], "Down": [None, 1.6, None, None]}


@pytest.mark.parametrize("kind,names,series,title,fmt,change,want,right", [
    ("DOUGHNUT", ["A", "B", "C"], {"Share": [0.5, 0.25, 0.15]}, "Share of sales, %", "General", None, 0, ""),
    ("PIE", ["A", "B", "C"], {"Share": [50, 35, 25]}, "Share of sales, %", "General", None, 0, ""),
    ("PIE", ["A", "B", "C"], {"Share": [0.5, 0.25, 0.15]}, "Share of sales", "0%", None, 0, ""),
    ("PIE", ["A", "B", "C"], {"Share": [33, 33, 33]}, "Share of sales, %", "General", None, 0, ""),
    ("PIE", ["A", "B", "C"], {"Share": [33.3, 33.3, 33.3]}, "Share of sales, %", "General", None, 0, ""),
    ("PIE", ["A", "B", "C"], {"Share": [60, 45, 20]}, "Share of buyers, several answers, %", "General", None, 0, ""),
    ("COLUMN_STACKED", ["2025", "2026"], {"North": [3.0, 4.0], "South": [4.0, 5.0], "Total": [7.0, 10.0]}, "Sales, EUR m", "0.0", _no_fill(2, True), 0, ""),          # the total only carries its label
    ("COLUMN_STACKED", ["2025", "2026"], {"North": [3.0, 4.0], "South": [4.0, 5.0], "Total": [7.0, 9.0]}, "Sales, EUR m", "0.0", _no_fill(2, True), 0, ""),
    ("COLUMN_CLUSTERED", ["North", "South", "West", "Total"], {"Sales": [4, 4.9, 1.1, 11]}, "Sales, EUR m", "0.0", None, 0, ""),
    ("COLUMN_CLUSTERED", ["North", "South", "West", "Total"], {"Sales": [4, 4.9, 1.1, 10]}, "Sales, EUR m", "0.0", None, 0, ""),
    ("COLUMN_CLUSTERED", ["North", "South", "Total"], {"Margin": [4, 4.9, 4.5]}, "Margin, %", "0.0", None, 0, ""),
    ("COLUMN_STACKED", ["2024", "2025", "2026"], {"North": [60, 55, 50], "South": [40, 45, 40]}, "Share of sales, %", "General", None, 0, ""),
    ("COLUMN_STACKED", ["2024", "2025", "2026"], {"North": [2, 3, 5], "South": [4, 4, 1]}, "Points of growth, %", "General", None, 0, ""),
    ("COLUMN_STACKED", STEPS, _steps(9.2), "EBITDA, EUR m", "0.0", _no_fill(0), 0, ""),
    ("COLUMN_STACKED", STEPS, _steps(9.7), "EBITDA, EUR m", "0.0", _no_fill(0), 0, ""),
    ("COLUMN_STACKED", ["A", "B", "C"], {"Base": [0, 3, 7], "Part": [3, 4, 2]}, "Savings, EUR m", "0.0", _no_fill(0), 0, ""),          # built up, and no bar for the sum
])
def test_pies_stacks_and_bridges_of_any_maker(here, kind, names, series, title, fmt, change, want, right):
    from pptx.enum.chart import XL_CHART_TYPE as T
    told = _told(_chart(getattr(T, kind), names, series, title, fmt, change))
    assert len(told) == want and (not right or right in told[0]), told


@pytest.mark.parametrize("title,want", [("Answers, %", 0), ("Answers, % (rest: no answer)", 0), ("Answers, %, without \"don't know\"", 0)])
def test_one_bar_below_100_among_bars_that_reach_it(here, title, want):
    from pptx.enum.chart import XL_CHART_TYPE as T
    told = _told(_chart(T.COLUMN_STACKED, ["2024", "2025", "2026"], {"Yes": [60, 55, 50], "No": [40, 45, 40]}, title))
    assert len(told) == want, told


@pytest.mark.parametrize("steps,want,right", [
    ([("Budget", 10.5), ("Price", -1.6), ("Gross", 9.9, "total"), ("Volume", 0.8), ("Actual", 10.7)], 1, "8.9"),
    ([("Plan", 2.0), ("Price", -3.0), ("Volume", 0.4), ("Actual", -1.6)], 1, "0.6"),
    ([("Budget", 10.5), ("Price", -1.6), ("Gross", 8.9, "total"), ("Volume", 0.8), ("Actual", 9.7)], 0, ""),
    ([("Plan", 2.0), ("Price", -3.0), ("Volume", 0.4), ("Actual", -0.6)], 0, ""),
    ([("Plan", 5), ("Price", -5), ("Volume", 3), ("Actual", 3)], 0, ""),
    ([("Plan", 10.44), ("Price", -1.44), ("Volume", 0.34), ("Actual", 9.34)], 0, ""),
])
def test_bridges_with_a_subtotal_or_under_zero(here, steps, want, right):
    from pptx import Presentation
    d = Deck()
    p = d.page("Lower prices took the result down", source="Management accounts")
    p.bridge(p.body, steps, title="EBITDA, EUR m")
    faults, _ = saved(d, "bridge.pptx")
    assert sum("add up" in w or "steps before" in w for _, w in faults) == want, faults          # save() says it once
    assert (not right or any(right in w for _, w in faults)) and _told(Presentation("bridge.pptx")) == []          # the finished file is not added up again


# ------------------------------------------------------------------------------- stated rules, in the ways people state them
SHARE = ("Share of sales", "Share of sales, %")
REV = ("Revenue", "Revenue, EUR m")
FROM12, FROM10 = "Share of sales was 12% in 2025.", "Revenue was EUR 10.0m in 2025."


def _over_time(vals, plan, names=SHARE, source="", words="", years=None):
    from pptx.enum.chart import XL_CHART_TYPE as T
    from pptx.util import Inches
    prs = _chart(T.LINE, (years or [str(y) for y in range(2025, 2035)])[:len(vals)], {names[0]: vals}, names[1])
    s = prs.slides[0]
    s.shapes.title.text = "Where the plan leads"
    for t, y in ((source and f"Source: {source}", 6.6), (words, 1.4)):
        if t:
            s.shapes.add_textbox(Inches(0.5), Inches(y), Inches(8), Inches(0.4)).text_frame.text = t
    return _traced(prs, {"plan.md": plan + "\n"} if plan else {})


@pytest.mark.parametrize("vals,plan,more,right", [
    ([12, 14, 16, 18, 23, 22], FROM12, dict(words="The plan adds 2 points a year"), "20"),
    ([10.0, 10.8, 12.7, 12.6, 13.6, 14.7], FROM10, dict(words="Revenue grows 8% a year", names=REV), "11.7"),
    ([10.0, 12.0, 14.0, 17.0, 18.0], FROM10 + " The plan adds EUR 2m a year.", dict(names=REV), "16"),
    ([40, 45, 50, 59, 60], "We run 40 shops in 2025 and open 5 shops a year.", dict(names=("Shops", "Shops")), "55"),
    ([30, 27, 24, 19, 18], "Scrap was 30% in 2025. The plan cuts 3 points a year.", dict(names=("Scrap", "Scrap, %")), "21"),
    ([100, 97, 94.1, 95.3, 88.5], "Emissions were 100 kt in 2025. The plan cuts them by 3% a year.", dict(names=("Emissions", "Emissions, kt")), "91.3"),
    ([10, 10.2, 10.4, 10.9, 10.8], "Share was 10% in Q1 2026. The plan adds 0.2 points a quarter.", dict(names=("Share", "Share, %"), years=["Q1 2026", "Q2 2026", "Q3 2026", "Q4 2026", "Q1 2027"]), "10.6"),
    ([12, 14, 16, 18, 23, 22], "La part des ventes était de 12% en 2025. Le plan ajoute 2 points par an.", dict(names=("Part des ventes", "Part des ventes, %")), "20"),
    ([12, 14, 16, 18, 23, 22], "بلغت حصة المبيعات 12% في 2025. تضيف الخطة 2 نقطة سنويا.", dict(names=("حصة المبيعات", "حصة المبيعات، %")), "20"),
    ([18, 19.5, 21, 22.5, 24, 28.5, 27], "", dict(names=("Private label", "Private label share of sales, %"), source="team projection at 1.5 points a year"), "25.5"),
])
def test_a_rule_is_followed_however_it_is_stated(here, vals, plan, more, right):
    _judge(_over_time(vals, plan, **more), 1, f"gives {right}")


def test_two_rules_in_one_line_belong_to_their_own_lines(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    from pptx.util import Inches

    def deck(online):
        prs = _chart(T.LINE, ["2026", "2027", "2028", "2029", "2030"], {"Online": online, "Shops": [3.9, 3.8, 3.7, 3.6, 3.5]}, "Sales by channel, EUR m")
        prs.slides[0].shapes.add_textbox(Inches(0.5), Inches(6.6), Inches(8), Inches(0.4)).text_frame.text = "Source: plan of the board; online grows 20% a year, shops lose 3% a year"
        return _traced(prs, {})
    _judge(deck([2.8, 3.4, 4.0, 4.8, 5.8]), 0)
    _judge(deck([2.8, 3.4, 4.0, 5.4, 5.8]), 1, "Online", "gives 4.8")


def test_every_point_at_another_rate_than_the_one_stated_is_not_wrong(here):
    """A line that leaves the rule as a whole follows another one. Only one odd point between two right ones is an error for sure."""
    wrong, _ = _over_time([10.0, 11.0, 12.1, 13.3, 14.6], FROM10 + " Revenue grows 8% a year.", REV)
    assert not wrong, wrong


@pytest.mark.parametrize("vals,plan,more", [
    ([10.0, 10.8, 11.7, 12.6, 13.6, 14.7], FROM10 + " The plan grows it by 8% a year.", dict(names=REV)),
    ([10, 10.8, 11.66, 12.6, 13.6, 14.69], FROM10 + " The plan grows it by 8% a year.", dict(names=REV)),
    ([10.0, 10.8, 11.7, 12.7, 13.8, 14.9], FROM10 + " The plan grows it by 8% a year.", dict(names=REV)),          # 8.3%, stated as 8%
    ([12, 18, 22], FROM12 + " The plan adds 2 points a year.", dict(years=["2025", "2028", "2030"])),
])
def test_a_series_on_its_rule_is_traced(here, vals, plan, more):
    _judge(_over_time(vals, plan, **more), None)


@pytest.mark.parametrize("vals,plan,more", [
    ([12, 14, 16, 21, 23, 25], FROM12 + " The plan adds 2 points a year.", {}),                                    # a level that moved for good: said as not traced
    ([12, 14, 16, 21, 20, 22], FROM12 + " The plan adds 2 points a year. The new plant adds 3 points in 2028.", {}),
    ([10.0, 10.8, 11.7, 12.2, 13.6, 14.7], FROM10, dict(names=REV, words="Revenue grew 8% a year")),               # an average over uneven years
    ([10.0, 10.8, 11.7, 12.2, 13.6, 14.7], "", dict(names=REV, words="Revenue growth of 8% a year")),
    ([10.0, 10.5, 11.4, 13.0, 13.6], FROM10, dict(names=REV, words="Revenue grows 8% a year")),
    ([10.0, 10.5, 11.0, 11.6, 13.5], FROM10, dict(names=REV, words="The market grows 5% a year")),
    ([10.0, 10.5, 11.0, 11.6, 13.5], FROM10, dict(names=REV, words="Costs rise 5% a year")),
    ([10.0, 11.0, 12.1, 13.3, 14.6], FROM10, dict(names=REV, words="Revenue grows at least 8% a year")),
    ([10.0, 10.8, 11.7, 12.2, 12.9, 13.5], FROM10, dict(names=REV, words="Revenue grows 8% a year to 2027, then 5% a year")),
    ([10.0, 11.0, 12.1, 13.3, 14.6], FROM10 + " Revenue grows 8% a year.", dict(names=("Revenue", "Revenue, high case, EUR m"))),
])
def test_a_series_that_is_not_bound_by_the_rule_is_never_accused(here, vals, plan, more):
    _judge(_over_time(vals, plan, **more), 0)


# ------------------------------------------------------------------------------- the sum of a figure, and assumptions
@pytest.mark.parametrize("text,how,gives", [("EUR 12.5m", "8.9 + 1.6 + 1.0", "11.5"), ("9.4x", "8.9 / 1.6", "5.56"), ("1,250", "50 * 20", "1,000")])
def test_other_sums_that_do_not_give_their_figure(here, text, how, gives):
    faults, said = saved(_deck(_say(f"the change came to {text}"), {"change": (text, how)}), "sum.pptx")
    assert len(faults) == 1 and points_at(faults, text, gives, how) and said.count("its sum gives") == 1, said          # not a second time as a note


def test_a_wrong_sum_of_a_figure_no_slide_shows_stays_a_note(here):
    d = _deck(figures={"change": ("25%", "(10.5 - 8.9) / 10.5")})
    faults, said = saved(d, "unused.pptx")
    assert faults == [] and "its sum gives 15.24%" in said


def test_a_stated_assumption_is_traced_and_marked(here):
    d = _deck(_say("the move costs EUR 40k"), {"move": ("EUR 40k", "assumed")}, source="Management accounts; rent assumed at EUR 90k")
    saved(d, "assumed.pptx")
    assert [t.by for t in d._trace.found if t.item.shown == "EUR 40k"] == ["assumed"]


def test_the_sum_of_the_writer_does_not_excuse_the_wrong_years(here):
    """The formula gives what is written, and is itself wrong: three years where there are four."""
    write_files(here, LONG)
    d = _deck(_say("revenue grew 8.0% a year from 2022 to 2026"), {"growth": ("8.0%", "(8.94 / 7.10) ** (1 / 3) - 1")}, files=("long.csv",),
              rows=[["Revenue", "7.1", "8.9"], ["EBITDA", "1.0", "1.6"], ["Net debt", "3.4", "2.8"]], head=["EUR m", "2022", "2026"])
    faults, said = saved(d, "years.pptx")
    assert not faults and "8.0%" in said.partition("Not traced")[2], (faults, said)


TWO = "North held a share of 20% in 2025 and South a share of 10%."


@pytest.mark.parametrize("series,plan,want", [
    ({"North": [20, 22, 24, 27, 28], "South": [10, 11, 14, 15, 18]}, TWO + " The plan adds 2 points a year in the north.", 1),
    ({"North": [20, 22, 24, 26, 28], "South": [10, 12, 14, 17, 18]}, TWO + " The plan adds 2 points a year in the north.", 0),
    ({"South": [10, 12, 14, 17, 18]}, TWO + " The plan adds 2 points a year in the north.", 0),
    ({"Shop 12": [10, 12, 14, 17, 18]}, "Shop 7 held a share of 20% in 2025. The plan adds 2 points a year for shop 7.", 0),
    ({"Demand": [90, 100, 110, 125, 130]}, "Capacity was 100% in 2025. We add 10 points of capacity a year.\nDemand was 90% in 2025.", 0),
])
def test_the_rule_of_one_line_is_not_held_against_another(here, series, plan, want):
    from pptx.enum.chart import XL_CHART_TYPE as T
    title = "Capacity and demand, %" if "Demand" in series else "Share, %"
    wrong, _ = _traced(_chart(T.LINE, [str(y) for y in range(2025, 2030)], series, title), {"plan.md": plan + "\n"})
    assert len(wrong) == want and all("North" in w and "gives 26" in w for w in wrong), wrong


def test_counts_that_overlap_are_not_added_up(here):
    """25 orders are worked on by both teams."""
    rows = [["Field sales", "120"], ["Inside sales", "50"], ["Total", "145"]]
    _judge(_traced(_slide("", rows, ["Sales team", "Open orders"], "Orders by team"), {}), 0)
    _judge(_traced(_slide("", rows, ["Sales team", "Sales"], "Sales by team, EUR m"), {}), 0)


def test_hundreds_of_rules_and_long_lines_are_held_in_little_time(here):
    import time

    from pptx.enum.chart import XL_CHART_TYPE as T
    plan = "\n".join(f"The share of shop {i} was {i % 40}% in 2025. The plan adds {1 + i % 3} points a year for shop {i}." for i in range(200))
    prs = _chart(T.LINE, [str(y) for y in range(2025, 2055)], {f"Shop {i}": [10 + i + k * 1.7 + k % 3 for k in range(30)] for i in range(12)}, "Share, %")
    t = time.process_time()
    _traced(prs, {"plan.md": plan})
    assert time.process_time() - t < 6


# ------------------------------------------------------------------------------- right figures of real decks that were called wrong at first
@pytest.mark.parametrize("rows,head,title", [
    ([["Services", "Grow", "17.3%", "18.4%"], ["Parts", "Hold", "9.0%", "9.1%"]], ["Unit", "What we do", "EBITDA margin 2024", "EBITDA margin 2025"], "Our units"),
    ([["Ferries", "7.1", "6.4%"], ["Group", "6.0", "2.3%"]], ["EUR m", "H1 2024", "Margin H1 2024"], "Operating result by division, EUR m"),
])
def test_a_margin_beside_names_and_other_sales_is_not_worked_out(here, rows, head, title):
    from pptx.enum.chart import XL_CHART_TYPE as T
    prs = _slide("", rows, head, title)
    s = prs.slides.add_slide(prs.slide_layouts[5])
    s.shapes.title.text = "Offshore is small"
    other = _chart(T.COLUMN_CLUSTERED, ["H1 2024", "H1 2025"], {"Revenue": [14.2, 23.5]}, "Offshore revenue, EUR m")
    _judge(_traced(other, {}), 0)
    from pptx.chart.data import CategoryChartData
    from pptx.util import Inches
    data = CategoryChartData(number_format="0.0")
    data.categories = ["H1 2024", "H1 2025"]
    data.add_series("Revenue", [14.2, 23.5])
    ch = s.shapes.add_chart(T.COLUMN_CLUSTERED, Inches(1), Inches(2), Inches(8), Inches(4), data).chart
    ch.has_title, ch.plots[0].has_data_labels = True, True
    ch.chart_title.text_frame.text = "Offshore revenue, EUR m"
    _judge(_traced(prs, {}), 0)


@pytest.mark.parametrize("say", [
    "Revenue grows to EUR 8.9m in 2026.", "9M2026 EBITDA was EUR 1.4m at a 20.1% margin.", "In the first nine months revenue grew 21%.",
    "EBITDA margin rose to 18.2% in 2026.", "Revenue LTM grew 12%."])
def test_a_level_reached_and_a_part_of_a_year_are_no_growth(here, say):
    _judge(_traced(_slide(say), ACC), 0)


def test_a_cost_ratio_with_one_amount_said_without_its_unit(here):
    rows = [["Revenue, EUR m", "61.0", "66.5"], ["Cost of goods", "36.6", "39.9"]]
    _judge(_traced(_slide("The cost of goods stays at about 60% of revenue.", rows, ["", "2025", "2026"], "Plan"), {}), 0)


@pytest.mark.parametrize("names,vals,want", [
    (["Risk-free", "Beta x ERP", "Cost of equity", "Debt blend", "WACC"], [5.08, 4.75, 9.83, 0.25, 9.57], 0),          # only its colour says that the 0.25 is taken off
    (["Operating cash flow", "Capital expenditure", "Free cash flow", "Repurchases", "Retained"], [1.99, 0.044, 1.95, -1.25, 0.70], 0),
    (["ألف", "باء", "جيم", "دال", "هاء"], [10.5, -1.6, 8.9, -0.8, 8.1], 0),                                          # the letter alif is also the word for a thousand
    (["Risk-free", "Beta x ERP", "Cost of equity", "Debt blend", "WACC"], [5.08, 4.75, 9.83, 0.25, 8.57], 0),
])
def test_steps_whose_direction_is_only_drawn(here, names, vals, want):
    from pptx.enum.chart import XL_CHART_TYPE as T
    level, base, total, step = 0.0, [], [], []
    for i, v in enumerate(vals):
        if i % 2 == 0:
            base, total, step, level = [*base, 0], [*total, v], [*step, None], v
        else:
            after = vals[i + 1]
            base, total, step, level = [*base, min(level, after)], [*total, None], [*step, v], after
    told = _told(_chart(T.COLUMN_STACKED, names, {"Base": base, "Total": total, "Steps": step}, "How it adds up", "General", _no_fill(0)))
    assert len(told) == want, told


@pytest.mark.parametrize("fmt,vals,want", [('#,##0"%"', [59, 23, 18], None), ('0.0"%";-0.0"%"', [59.4, 22.4, 18.2], None), ("0\\%", [59, 23, 8], None), ("0%", [0.59, 0.23, 0.18], None)])
def test_a_percent_sign_in_quotes_does_not_multiply(here, fmt, vals, want):
    """think-cell and many people write 59 with a sign behind it: read as 5,900% the pie was "10000%"."""
    from pptx.enum.chart import XL_CHART_TYPE as T
    told = _told(_chart(T.PIE, ["A", "B", "C"], {"Share": vals}, "Share of sales", fmt))
    assert len(told) == bool(want) and (not want or want in told[0]), told


def test_a_chart_without_any_name_does_not_stop_the_check(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    prs = _chart(T.COLUMN_CLUSTERED, ["", ""], {"": [0.4, 0.6]}, "", "0%")
    prs.slides[0].shapes[-1].chart.has_title = False
    assert _told(prs) == []


def test_rows_set_in_under_their_group_are_not_added_twice(here):
    prs = _slide("", [["North", "4.0"], ["Oslo", "1.8"], ["South", "5.0"], ["Rome", "3.1"], ["Total", "9.0"]], HS, BY)
    table = prs.slides[0].shapes[-1].table
    for r in (2, 4):
        table.cell(r, 0).text_frame.paragraphs[0]._p.get_or_add_pPr().set("marL", "180000")
    _judge(_traced(prs, {}), 0)


PLAN = {"accounts.csv": "EUR m,2023,2024,2025,2026\nRevenue,6.90,7.20,7.62,8.94\nRevenue Germany,3.10,3.30,3.40,4.40\nRevenue export,3.80,3.90,4.22,4.54\nCost of goods,4.20,4.35,4.60,5.30\n"
                        "Gross profit,2.70,2.85,3.02,3.64\nEBITDA,1.02,1.05,1.21,1.63\nHeadcount,40,41,44,52\n",
        "plan.md": "The plan adds EUR 0.5m of revenue a year from 2026. Prices rise 3% a year. Target margin: 20% by 2028.\nUSD 1 = EUR 0.92\n"}


def test_changes_of_rows_of_a_source_in_a_chart(here):
    from pptx.enum.chart import XL_CHART_TYPE as T
    files = {"sales.csv": "Region,Channel,2024 EUR k,2025 EUR k,2026 EUR k\nNorth,Online,1200,1350,1500\nNorth,Shops,2300,2250,2100\nSouth,Online,800,950,1300\nSouth,Shops,1900,1850,1800\nTotal,,6200,6400,6700\n"}

    def chart(first):
        return _chart(T.BAR_CLUSTERED, ["North online", "North shops", "South online", "South shops"], {"Change 2025 to 2026, %": [first, -6.7, 36.8, -2.7]}, "Change of sales 2025 to 2026, %")
    _judge(_traced(chart(11.1), files), None)
    _judge(_traced(chart(21.1), files), "told", "from 1350 in 2025 to 1500 in 2026 is 11.1")


@pytest.mark.parametrize("right,wrong", [
    ("Revenue is up 30% since 2023.", "Revenue is up 48% since 2023."), ("Revenue is 24% above 2024.", "Revenue is 39% above 2024."),
    ("Revenue grew 9.0% a year since 2023.", "Revenue grew 5.7% a year since 2023."), ("Revenue in Germany grew 29% in 2026.", "Revenue in Germany grew 36% in 2026."),
    ("Germany makes 49% of revenue in 2026.", "Germany makes 59% of revenue in 2026."),
])
def test_more_ways_to_say_it_right_and_wrong(here, right, wrong):
    _judge(_traced(_slide(right), PLAN), None)
    got = _traced(_slide(wrong), PLAN)                           # what a sentence works out is not traced: whether it means these two figures is a guess
    _judge(got, 0)
    assert got[1], got


@pytest.mark.parametrize("say", """Revenue grew 17% in 2026, after 6% in 2025.
Revenue rose 17% to EUR 8.9m, and EBITDA 35% to EUR 1.6m.
Revenue grew by EUR 1.3m, of which EUR 1.0m came from Germany.
Growth: 17% in total, 29% in Germany.
Gross margin reached 40.7% in 2026, up from 39.6% in 2025.
EBITDA margin rose 2.4 points to 18.2%.
Revenue per head rose to EUR 172k from EUR 173k.
Half of revenue, 49%, comes from Germany in 2026.
Revenue grew 17% in 2026, twice the 8% of export.
Revenue grew almost 20% in 2026.
Revenue grew more than 15% in 2026.
We hired 8 people in 2026, 18% more than in 2025.
Costs grew 15% in 2026, slower than revenue at 17%.
With 17% more revenue in 2026, EBITDA rose by a third.
Revenue could reach EUR 9.4m in 2027, 6% more than in 2026.
Without Germany revenue grew 8% in 2026.
In local currency revenue grew 15% in 2026.
Like-for-like revenue grew 11% in 2026.
Revenue grew 12% in the first half of 2026.
Revenue growth slowed to 6% in 2025 and picked up to 17% in 2026.
Revenue growth of 17% beat the budget of 10%.
Every 1% more price adds EUR 0.09m of revenue.
EBITDA grew 35% on revenue growth of 17%.
A 10% fall in revenue would cost EUR 0.4m of EBITDA.
Germany contributed EUR 1.0m of the EUR 1.3m growth, or 76%.
Three quarters of the growth, 76%, came from Germany.
Revenue fell short of plan by 3% in 2026.
Revenue was 3% below budget in 2026.
Revenue grew 17% despite a 2% drop in volume.
Revenue rose 4% in the last month of 2026.""".splitlines())
def test_right_sentences_are_never_called_wrong(here, say):
    _judge(_traced(_slide(say), PLAN), 0)


@pytest.mark.parametrize("vals,totals,want", [([10.5, -1.6, 0.8, 9.7], (0, 3), 0), ([10.5, -1.6, 0.8, 9.2], (0, 3), 0), ([10.5, -1.6, 8.9, 0.8, 9.2], (0, 2, 4), 0), ([10.5, -1.6, 0.8, 9.2], (0,), 0)])
def test_the_waterfall_of_powerpoint_itself(here, vals, totals, want):
    """Its totals are marked in the file. Without a mark the last bar is one more step, as PowerPoint draws it."""
    from lxml import etree
    from pptx import Presentation
    from pptx.opc.package import Part
    from pptx.opc.packuri import PackURI
    cx = "http://schemas.microsoft.com/office/drawing/2014/chartex"
    pts = lambda row: "".join(f'<cx:pt idx="{i}">{v}</cx:pt>' for i, v in enumerate(row))
    names = ["Budget", *(f"Step {i}" for i in range(1, len(vals) - 1)), "Actual"]
    marks = "".join(f'<cx:idx val="{i}"/>' for i in totals)
    xml = (f'<cx:chartSpace xmlns:cx="{cx}" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><cx:chartData><cx:data id="0"><cx:strDim type="cat"><cx:lvl ptCount="{len(vals)}">{pts(names)}</cx:lvl></cx:strDim>'
           f'<cx:numDim type="val"><cx:lvl ptCount="{len(vals)}" formatCode="0.0">{pts(vals)}</cx:lvl></cx:numDim></cx:data></cx:chartData><cx:chart><cx:title><cx:tx><cx:rich><a:p><a:r><a:t>EBITDA, EUR m</a:t></a:r></a:p></cx:rich></cx:tx></cx:title>'
           f'<cx:plotArea><cx:plotAreaRegion><cx:series layoutId="waterfall"><cx:dataId val="0"/><cx:layoutPr><cx:subtotals>{marks}</cx:subtotals></cx:layoutPr></cx:series></cx:plotAreaRegion></cx:plotArea></cx:chart></cx:chartSpace>')
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[5])
    part = Part(PackURI("/ppt/charts/chartEx1.xml"), "application/vnd.ms-office.chartex+xml", s.part.package, xml.encode())
    rid = s.part.relate_to(part, "http://schemas.microsoft.com/office/2014/relationships/chartEx")
    s.shapes._spTree.append(etree.fromstring(
        f'<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006"><mc:Choice Requires="cx1" xmlns:cx1="http://schemas.microsoft.com/office/drawing/2015/9/8/chartex"><cx:chart xmlns:cx="{cx}" '
        f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" r:id="{rid}"/></mc:Choice></mc:AlternateContent>'))
    told = _told(prs)
    assert len(told) == want and (not want or "9.7" in told[0]), told
