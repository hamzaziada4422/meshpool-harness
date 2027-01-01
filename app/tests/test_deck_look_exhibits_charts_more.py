"""More kinds of charts, the inputs beside those of test_deck_look_exhibits_charts.py: what breaks in the same way, and right
charts that must raise nothing."""
import re

import pytest
from pptx.oxml.ns import qn

from deck_look import (IDS, SIDES, Colours, charts, crossing, drawn_right, explained, faint, items, named, off_the_page, opened, pinned, plain, point_fill,
                       real_series, save, series_name, series_xml, shapes, val, words_over_words, workbook)
import deck as D
from deck import Deck, _slide_items
from test_deck_look_exhibits_charts import MIX, YEARS, _exhibit, _full, _many, _prs


# ------------------------------------------------------------------------------------------------------------- small figures
@pytest.mark.parametrize("values,told", [([0.1, 50, 9e9], "0.1"), ([-0.04, 1200, 3400], "-0.04"), ([0.004, 0.31, 0.62], "0.004"), ([1250, 3e6, 0.3], "0.3")])
@pytest.mark.parametrize("more", [{}, {"across": True}])
def test_no_figure_is_written_as_nothing(tmp_path, values, told, more):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Leeds", "Hull", "York"], {"Value": values}, title="Value, EUR", **more)
    got = [f for _, f in items(_prs(slide))]
    assert faults == [] and told in got and not {"0", "-0", "0.0", "0.00"} & set(got), got


def test_a_small_figure_beside_a_limit_and_in_a_stack_and_at_the_end_of_a_line_keeps_its_places(tmp_path):
    for part, series, more in [("bars", {"Value": [0.2, 1500, 1500, 1200], "Least": [1600] * 4}, {}), ("bars", {"A": [2000, 900, 0, 1100], "B": [3000, 1, 2, 0.3]}, {"across": True, "stacked": True}),
                               ("line", {"Value": [4000, 1500, 700, 0.3]}, {})]:
        slide, _, _ = _exhibit(tmp_path, part, YEARS, series, title="Value, EUR", **more)
        got = [f for _, f in items(_prs(slide))]
        assert ("0.2" in got or "0.3" in got) and got.count("0") == [v for vs in series.values() for v in vs].count(0), (part, got)


def test_a_sign_that_is_only_written_does_not_make_a_figure_a_hundred_times_larger():
    assert D._say('0"%"', 25) == "25%" and D._say("0%", 0.25) == "25%"
    assert D._finer('0"%"', 0.4) == '0.0"%"' == D._finer('0"%"', 0.41) and D._finer("0%", 0.004) == "0.0%" and D._finer("#,##0", 12) == "#,##0"


def test_a_true_nothing_stays_a_nothing(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Value": [0, 21, 24, 27]})
    assert faults == [] and [f for _, f in items(_prs(slide))] == ["0", "21", "24", "27"]


# -------------------------------------------------------------------------------------------------------- shares of a whole
def test_shares_that_were_given_as_shares_stay_as_they_are_with_their_rounding(tmp_path):
    given = {"Rent": [30.1, 33.3, 25], "Staff": [50, 33.3, 25], "Energy": [20, 33.3, 50]}                                  # 100.1, 99.9 and 100
    slide, faults, remarks = _exhibit(tmp_path, "bars", YEARS[:3], given, title="Mix of cost", stacked="100%")
    assert (faults, remarks) == ([], []) and dict(real_series(charts(slide)[0])) == given
    assert sorted(f for _, f in items(_prs(slide))) == sorted(f"{v:.1f}%" for vs in given.values() for v in vs)          # and no total of 100.1%
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS[:2], {"Rent": [0.29, 0.4], "Staff": [0.71, 0.6]}, title="Share of cost, %", stacked="100%", fmt="0%")
    assert faults == [] and dict(real_series(charts(slide)[0])) == {"Rent": [0.29, 0.4], "Staff": [0.71, 0.6]} and [f for _, f in items(_prs(slide))] == ["29%", "40%", "71%", "60%"]


def test_a_part_that_never_changes_is_a_part_of_the_whole_and_no_limit(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [30, 30, 30, 30], "Staff": [50, 48, 45, 41], "Energy": [20, 22, 25, 29]}, title="Share of cost, %", stacked="100%")
    chart = charts(slide)[0]
    assert faults == [] and len(chart._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 3 and chart._chartSpace.find(".//" + qn("c:lineChart")) is None


@pytest.mark.parametrize("fmt", ["", "0", "0.0", "0%", '0"%"', "EUR 0.0m", "#,##0"])
def test_shares_are_never_written_as_money(tmp_path, fmt):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["2022", "2023"], {"Rent": ["EUR 3m", "EUR 4m"], "Staff": ["EUR 9m", "EUR 4m"]}, title="Share of cost, %", stacked="100%", fmt=fmt)
    got = [plain(i.shown) for i in _slide_items(_prs(slide))]
    assert faults == [] and [re.sub(r"\.0|%", "", g) for g in got] == ["25", "50", "75", "50"], got
    assert {i.unit for i in _slide_items(_prs(slide))} == {"%"}


def test_twelve_parts_and_a_wrong_length_and_one_part(tmp_path):
    many = {f"Part {c}": [i + 1.0, 14.0 - i, 6.0] for i, c in enumerate("ABCDEFGHIJKL")}
    slide, _, _ = _exhibit(tmp_path, "bars", YEARS[:3], many, title="Share of cost, %", stacked="100%")
    assert all(sum(c) == pytest.approx(100, abs=1e-6) for c in zip(*dict(real_series(charts(slide)[0])).values()))
    with pytest.raises(ValueError, match="Rent.*4 values for 3 names"):
        _exhibit(tmp_path, "bars", YEARS[:3], {"Rent": [1, 2, 3, 4], "Staff": [1, 2, 3]}, title="Share of cost, %", stacked="100%")
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Rent", "Staff", "Energy"], {"Share": [25, 45, 30]}, title="Share of cost, %", stacked="100%")
    assert faults == [] and real_series(charts(slide)[0]) == [("Share", [25, 45, 30])]                                   # the bars are the parts


def test_shares_worked_out_from_a_table_are_not_traced_and_never_called_wrong(tmp_path):
    """The check works out no shares of its own any more (closing phase of the figure check), so it can't say where they come from."""
    from openpyxl import Workbook
    book = Workbook()
    for row in (["Cost by kind, EUR m", 2022, 2023, 2024], ["Rent", 3, 4, 5], ["Power", 9, 7, 6], ["Total", 12, 11, 11]):
        book.active.append(row)
    book.save(tmp_path / "cost.xlsx")
    for wrong in (False, True):
        d = Deck()
        d.given(str(tmp_path / "cost.xlsx"))
        p = d.page("Rent takes a larger share of the cost in each year", source="Accounts 2024")
        p.bars(p.body, [2022, 2023, 2024], {"Rent": [3, 4, 5], "Power": [9, 7, 6 + 2 * wrong]}, title="Share of cost, %", stacked="100%")
        save(d, tmp_path / "x.pptx")
        assert d._trace.wrong == [] and len(d._trace.untraced) == 6, d._trace.found


@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("across", [False, True])
@pytest.mark.parametrize("given,title,fmt,off", [
    ({"Leeds": [45, 40], "Hull": [30, 32], "York": [15, 18]}, "Share of sales, %", "", "2022: 90, 2023: 90"),
    ({"Leeds": [50, 45], "Hull": [30, 30], "York": [20, 20]}, "Share of sales, %", "", "2023: 95"),
    ({"Leeds": [60, 50], "Hull": [30, 35], "York": [20, 15]}, "حصة كل موقع من المبيعات", "", "2022: 110"),
    ({"Leeds": [0.45, 0.4], "Hull": [0.3, 0.32], "York": [0.15, 0.18]}, "Share of sales", "0%", "2022: 0.9, 2023: 0.9")], ids=["90", "one of two", "110 in Arabic", "fractions"])
def test_shares_that_leave_a_rest_out_are_drawn_as_given_and_it_is_said(tmp_path, given, title, fmt, off, across, rtl):
    """45 of 90 was written as 50, and nothing was said."""
    slide, faults, remarks = _exhibit(tmp_path, "bars", ["2022", "2023"], given, title=title, stacked="100%", fmt=fmt, across=across, rtl=rtl)
    assert faults == [] and {s.name: list(s.values) for s in charts(slide)[0].plots[0].series} == given
    assert any("do not add up to" in r and f"({off})" in r for r in remarks), remarks


def test_amounts_still_become_shares_and_small_ones_under_per_cent_are_compared(tmp_path, capsys):
    for title, told in (("Share of cost, %", True), ("Mix of cost, EUR m", False)):
        slide, faults, remarks = _exhibit(tmp_path, "bars", ["2022", "2023"], {"Leeds": [12, 10], "Hull": [8, 10], "York": [5, 5]}, title=title, stacked="100%")
        assert faults == [] and not any("add up" in r for r in remarks)
        assert charts(slide)[0].plots[0].series[0].values[0] == 48
    slide, _, remarks = _exhibit(tmp_path, "bars", ["2022", "2023"], {"Leeds": [45, 40], "Hull": [45, 60]}, title="Mix of cost, EUR m", stacked="100%")
    assert list(charts(slide)[0].plots[0].series[0].values) == [50, 40] and not any("add up" in r for r in remarks)
    d = D.Deck()
    p = d.page("Leeds takes the largest part of the cost", source="Accounts 2026")
    p.bars(p.body, ["2022", "2023"], {"Leeds": [12, 10], "Hull": [8, 10]}, title="Share of cost, %", stacked="100%")
    d.save(tmp_path / "n.pptx")
    said = capsys.readouterr().out
    assert said.index("Figures to compare, no faults") < said.index('"Leeds", 12 of 20, is drawn as 60% of its column')


def test_a_part_of_a_stack_that_never_changes_is_no_limit(tmp_path):
    """It was drawn as a dashed line across the columns and left out of the total over them. Whatever it is called: a line in place of a part changes what the stack adds up to."""
    for flat in ("Post", "Rent", "Minimum rent", "Budget", "Loan", "الحد الأدنى للإيجار"):
        slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {flat: [2, 2, 2, 2], "Staff": [5, 5, 6, 6]}, title="Cost, EUR m", stacked=True)
        chart = charts(slide)[0]
        assert faults == [] and len(chart._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 2 and dict(real_series(chart))["Total"] == [7, 7, 8, 8]
    for limit in ("Most we may spend", "Capacity", "الحد الأقصى"):                                                   # it is asked, never decided
        slide, faults, said = _exhibit(tmp_path, "bars", YEARS, {"Rent": [3, 3, 4, 4], "Staff": [5, 5, 6, 6], limit: [9] * 4}, title="Cost, EUR m", stacked=True)
        assert faults == [] and len(charts(slide)[0]._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))) == 3
        assert f'"{limit}" is drawn as a part of the stack' in str(said)


# ------------------------------------------------------------------------------------------------------- names beside stacks
def _beside(slide):
    group = next((sh for sh in slide.shapes if sh.shape_type == 6 and sh.name == "Names"), None)
    return {} if group is None else {x.text: x for x in shapes(slide) if x.shape.name == "Name"}


@pytest.mark.parametrize("series", [
    {"Post": [1, 1, 1], "Fees": [1, 1, 1], "Fuel": [1, 1, 2], "Staff": [80, 81, 82]},                                         # thin ones at the foot
    {"Staff": [80, 81, 82], "Fuel": [1, 1, 2], "Fees": [1, 1, 1], "Post": [1, 1, 1]},                                         # and at the top
    {"Sales": [50, 70, 30], "Fees": [2, 2, 1], "Refunds": [-1, -2, -1], "Fines": [-1, -1, -1]}], ids=["foot", "top", "under zero"])
def test_the_names_of_thin_parts_stay_in_their_order_and_apart(tmp_path, series):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["North", "South", "West"], series, title="Cost, EUR m", stacked=True)
    got = _beside(slide)
    assert faults == [] and set(got) == set(series) and words_over_words(slide) == [] and off_the_page(_prs(slide)) == []
    up, down = ([n for n, v in series.items() if v[-1] * s > 0] for s in (1, -1))
    want = down[::-1] + up                                                                                                # from the foot to the top
    assert sorted(got, key=lambda n: -got[n].y) == want
    frame = named(slide, "Chart")[0]
    assert all(frame.y - 0.05 <= s.y and s.y + s.h <= frame.y + frame.h + 0.05 for s in got.values())


@pytest.mark.parametrize("series,more", [({"Rent": [3, 4, None], "Staff": [5, 5, 6]}, {}), ({"Rent": [3, 4, 0], "Staff": [5, 5, 6]}, {}), ({"Rent": [3, 4, 5], "Staff": [5, 5, 6]}, {"across": True}),
                                         ({"Rent": [3, 4, 5], "Hauptverwaltungskostenumlagevereinbarungen": [5, 5, 6]}, {})], ids=["gap at the end", "nothing at the end", "lying", "one long word"])
def test_a_stack_whose_names_have_no_place_keeps_its_legend(tmp_path, series, more):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS[:3], series, title="Cost, EUR m", stacked=True, **more)
    chart = charts(slide)[0]
    assert faults == [] and chart.has_legend and _beside(slide) == {}


def test_names_beside_a_stack_and_numbers_over_it_do_not_meet(tmp_path):
    d = Deck()
    p = d.page("Rent has taken more of the cost in each year", source="Accounts 2025")
    a, b = p.body.cols(2, 1)
    p.bars(a, YEARS, MIX, title="Cost, EUR m", stacked=True, mark=["Rent", ("2023", "Energy")])
    p.bullets(b, "Two leases were renewed at a higher price", "The contract for power was signed in spring", head="Why")
    explained(p)
    assert save(d, tmp_path / "x.pptx") == ([], [])
    slide = opened(tmp_path / "x.pptx").slides[0]
    got = _beside(slide)
    assert words_over_words(slide) == [] and {n for n, s in got.items() if any(r.font.bold for p in s.shape.text_frame.paragraphs for r in p.runs)} == {"Rent", "Energy"}


def test_the_order_of_the_names_is_moved_as_little_as_it_takes():
    assert D._side_by_side([(1, 0.2), (2, 0.2)], 0, 3) == [1, 2]
    assert D._side_by_side([(1, 0.2), (1, 0.2)], 0, 3) == pytest.approx([0.9, 1.1])
    assert D._side_by_side([(0, 0.2), (0, 0.2), (3, 0.2)], 0, 3) == pytest.approx([0.1, 0.3, 2.9])
    got = D._side_by_side([(1, 0.2), (1.05, 0.4), (1.1, 0.2), (2.95, 0.3)], 0, 3)
    assert all(b - a >= g - 1e-9 for a, b, g in zip(got, got[1:], (0.3, 0.3, 0.25))) and got[-1] == pytest.approx(2.85)


# ------------------------------------------------------------------------------------------------------- names at a line's end
def _named(chart):
    """{name: the place of the label that says it}"""
    return {plain(series_name(s)): int(val(e, "c:idx")) for s in series_xml(chart) for e in s.iter(qn("c:dLbl")) if val(e, "c:showSerName") == "1" and not re.fullmatch(r"\d", series_name(s))}


@pytest.mark.parametrize("series", [{"Hull": [3, 3, 3.1, 3.2], "York": [2, 3, 3.1, 3.2], "Leeds": [2.1, 3.4, 5.2, 3.2]},                 # they end in one point
                                    {"Hull": [-3, -2, -4, -9], "Leeds": [2, 3, 1, -8.8]}, {"Hull": [3, 3, 3.1, 3.2], "Leeds": [2.1, 3.4, None, None], "York": [1, None, None, None]}],
                         ids=["one point", "under zero", "ended early"])
def test_lines_that_end_together_have_names_that_do_not_touch(tmp_path, series):
    slide, faults, _ = _exhibit(tmp_path, "line", YEARS, series, title="Result, EUR m")
    chart = charts(slide)[0]
    ends = {n: max(j for j, v in enumerate(vs) if v is not None) for n, vs in series.items()}
    assert faults == [] and _named(chart) == ends and not chart.has_legend
    drawn_right(tmp_path, "x.pptx")


def test_a_limit_is_named_at_its_end_and_one_line_alone_is_not(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "line", YEARS, {"Leverage": [4.1, 3.7, 3.2, 2.8], "Covenant": [3.5] * 4}, title="Net debt to EBITDA, x")
    got = _named(charts(slide)[0])
    assert faults == [] and len(got) == 2 and any("Covenant" in n for n in got)
    slide, _, _ = _exhibit(tmp_path, "line", YEARS, {"Revenue": [21, 24, 27, 31]}, title="Revenue, EUR m")
    assert _named(charts(slide)[0]) == {}


def test_twelve_lines_with_two_marked_name_those_two(tmp_path):
    slide, faults, remarks = _exhibit(tmp_path, "line", YEARS, _many(12), wide=True, mark=["Leeds", "Ulm"])
    assert (faults, remarks) == ([], []) and {"Leeds", "Ulm"} <= set(_named(charts(slide)[0])) and not charts(slide)[0].has_legend


def test_all_names_at_the_ends_and_the_axis_grow_together(tmp_path):
    """The number of a mark may need more room over the lines: the names move with the axis."""
    d = Deck()
    p = d.page("Leeds earns three times what Hull does", source="Accounts 2025")
    a, b = p.body.cols(2, 1)
    p.line(a, YEARS, {"Hull": [3.0, 3.1, 3.3, 3.2], "York": [3, 3.6, 3.5, 3.4], "Leeds": [2.1, 3.4, 5.2, 9.9]}, title="Result, EUR m", mark=["Leeds", ("2023", "York")])
    p.bullets(b, "Leeds took over the work of two sites", "York moved in 2023", "Hull stays as it is until 2027", "The three of them share one office", "Two more sites open next year", head="Why")
    explained(p)
    assert save(d, tmp_path / "x.pptx") == ([], [])
    assert set(_named(charts(opened(tmp_path / "x.pptx").slides[0])[0])) == {"Hull", "York", "Leeds"}
    drawn_right(tmp_path, "x.pptx")


# ------------------------------------------------------------------------------------------------------- names under columns
MONTHS = [f"{m} {y}" for y in (2024, 2025) for m in "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()]


@pytest.mark.parametrize("names,skip,level", [(["Customers in the north who paid", "Customers in the south", "Customers in the middle region"], None, "0"), (MONTHS, 1, None), (YEARS, None, "0"),
                                              ([f"Donaudampfschifffahrtsgesellschaft {x}" for x in "ABCDEFGH"], None, None)], ids=["two lines", "months", "years", "long words"])
@pytest.mark.parametrize("part", ["bars", "line"])
def test_names_under_a_chart_stand_level_where_all_fit(tmp_path, part, names, skip, level):
    slide, faults, _ = _exhibit(tmp_path, part, names, {"Paid": [31 + i % 7 for i in range(len(names))]}, title="Share, %")
    ax = charts(slide)[0]._chartSpace.find(".//" + qn("c:catAx"))
    step = val(ax, "c:tickLblSkip")
    assert faults == [] and (int(step) > 1 if skip else step is None) and ax.find(qn("c:txPr") + "/" + qn("a:bodyPr")).get("rot") == level


# ------------------------------------------------------------------------------------------------------------ small multiples
def _scales(slide):
    return {(c.value_axis.minimum_scale, c.value_axis.maximum_scale) for c in charts(slide)}


@pytest.mark.parametrize("part,names,series,more", [
    ("bars", YEARS, {"Leeds": [-3, -2, 1, 4], "Hull": [2, 2, 2, 2], "York": [None, 5, 6, None]}, {}),
    ("line", YEARS, {"Leeds": [-3, -2, 1, 4], "Hull": [2, 2, 2, 2], "York": [None, 5, 6, None]}, {}),
    ("bars", ["Rent and power", "Repairs"], {"Leeds": [9, 20], "Hull": [10, -4], "York": [11, 14]}, {"across": True}),
    ("line", MONTHS, {s: [i + j / 9 for j in range(24)] for i, s in enumerate(["Leeds", "Hull", "York", "Genk"])}, {}),
    ("bars", MONTHS, {s: [1000 * i + j for j in range(24)] for i, s in enumerate(["Leeds", "Hull", "York", "Genk"])}, {}),
    ("bars", YEARS, {"Leeds and the four sites that joined it in the spring": [1, 2, 3, 4], "Hull": [2, 3, 4, 5]}, {}),
    ("bars", YEARS, {"Leeds": [0.1, 5, 9e9, 1], "Hull": [2, 3, 4, 5]}, {"fmt": "#,##0"})],
    ids=["bars below zero", "lines below zero", "lying", "months", "many columns", "a long name", "billions"])
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_small_charts_of_every_kind_hold_their_figures(tmp_path, part, names, series, more, look):
    slide, faults, _ = _exhibit(tmp_path, part, names, series, title="Result, EUR m", wide=True, split=True, **more, **look)
    given = [v for vs in series.values() for v in vs if v is not None]
    (low, high), = _scales(slide)
    assert _full(faults) == [] and len(charts(slide)) == len(series) and low <= min(given) and high >= max(given)
    assert off_the_page(_prs(slide)) == [] and words_over_words(slide) == []
    shown = [i for i in _slide_items(_prs(slide)) if i.where.startswith('chart "')]
    assert sorted(round(i.value / 1e6, 6) for i in shown) == sorted(round(float(v), 6) for v in given) and {i.cur for i in shown} == {"EUR"}


def test_the_measure_of_a_small_chart_is_there_and_not_seen(tmp_path):
    slide, _, _ = _exhibit(tmp_path, "bars", YEARS, _many(6), title="Result, EUR m", wide=True, split=True)
    colours = Colours(_prs(slide))
    for chart in charts(slide):
        title = chart.value_axis.axis_title._element
        run = title.find(".//" + qn("a:rPr"))
        assert not chart.value_axis.visible and "".join(t.text for t in title.iter(qn("a:t"))) == "Result, EUR m"
        assert run.get("sz") == "100" and colours.hex(run.find(qn("a:solidFill"))) == colours.page(slide) and val(title, "c:overlay") == "1"
    drawn_right(tmp_path, "x.pptx")


@pytest.mark.parametrize("rtl", [False, True])
def test_what_is_marked_in_small_charts_speaks_and_has_a_number_beside_the_name(tmp_path, rtl):
    from deck_look import circles
    for part in ("bars", "line"):
        d = Deck(rtl=rtl)
        p = d.page("Costs rise at most of the sites, and Leeds is the exception", source="Accounts 2025")
        a, b = p.body.cols(3, 1)
        getattr(p, part)(a, YEARS, _many(4), title="Cost, EUR m", split=True, mark=["Leeds", ("2025", "Hull")])
        p.bullets(b, "Leeds gave up two of its halls", "Hull took over their work in 2025", "York and Genk pay more for power", "The new contract runs until 2029", head="Why")
        explained(p)
        faults, _ = save(d, tmp_path / "x.pptx")
        slide = opened(tmp_path / "x.pptx").slides[0]
        heads = {s.text: s for s in named(slide, "Heading") if s.text in _many(4)}
        dots = {n: [c for c in at if c.name == "Mark"] for n, at in circles(slide).items()}
        assert faults == [] and all(len(dots[n]) == 1 for n in (1, 2))
        for n, name in ((1, "Leeds"), (2, "Hull")):
            dot, head = dots[n][0], heads[name]
            wide = D._wide(name, 14, True)
            edge = head.r - wide if rtl else head.x + wide
            assert abs(dot.my - head.my) < 0.1 and (0 <= edge - dot.r < 0.2 if rtl else 0 <= dot.x - edge < 0.2), (n, dot.x, edge)
        if part == "bars":
            colours, at = Colours(slide.part.package.presentation_part.presentation), charts(slide)
            loud = point_fill(colours, series_xml(at[0])[0], 0)
            assert point_fill(colours, series_xml(at[1])[0], 3) == loud != point_fill(colours, series_xml(at[1])[0], 0) == point_fill(colours, series_xml(at[2])[0], 3)


def test_thirteen_small_charts_and_a_stack_of_them_are_told(tmp_path):
    _, faults, _ = _exhibit(tmp_path, "bars", YEARS, {f"Site {c}": [1, 2, 3, 4] for c in "ABCDEFGHIJKLM"}, wide=True, split=True)
    assert any("13 small charts" in f for f in faults)
    with pytest.raises(ValueError, match="split=True.*stack"):
        _exhibit(tmp_path, "bars", YEARS, MIX, stacked=True, split=True)
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Cost": [1, 2, 3, 4]}, split=True)                                  # one series is one chart
    assert faults == [] and len(charts(slide)) == 1


# ------------------------------------------------------------------------------------------------------------------ ranges
PAIRS = {"Value": [(167, 211), (178, 222), (172, 214)], "Offer": [176] * 3}
ROWS = ["Listed peers", "Past deals", "Cash flow"]



def _lines(slide):
    """{name of the group: (its connectors, its words)}"""
    return {sh.name: ([x for x in sh.shapes if x._element.tag == qn("p:cxnSp")], " ".join(x.text_frame.text for x in sh.shapes if x.has_text_frame))
            for sh in slide.shapes if sh.shape_type == 6 and sh.name.endswith(" line")}


def _dark(**look):
    """A deck on a dark ground, as a template of the person's gives it: ink is light, paper is dark."""
    from lxml import etree
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    d = Deck(colors={"ink": "F1F4F5", "dark": "CFE3E0", "tint": "26323A", "main": "59B8AE", "muted": "7D8A90", "soft": "9FB0B6"}, **look)
    d._paper = "141B22"
    part = d.prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(part.blob)
    light = root.find(".//" + qn("a:lt1"))
    light.clear()
    etree.SubElement(light, qn("a:srgbClr")).set("val", d._paper)
    part._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
    return d


@pytest.mark.parametrize("pairs,limits", [
    ([(0.4, 0.9), (0.2, 1.3), (0.7, 0.8)], {"Offer": [0.75] * 3}), ([(1.2e9, 9e9), (0.1, 4e9), (3e9, 3.1e9)], {}), ([(0, 5), (0, 9), (0, 3)], {"Offer": [4] * 3}),
    ([(167, 211), (167, 222), (167, 214)], {"Offer": [167] * 3}), ([(-9, -2), (-5, -4), (-8, -1)], {"Plan": [-3] * 3}), ([(167, 211), None, None], {"Offer": [176]}),
    ([(174, 178), (175, 177), (160, 230)], {"First offer": [176] * 3, "Second offer": [179] * 3})],
    ids=["shares", "billions", "from nothing", "one foot", "all below zero", "gaps", "narrow and two lines"])
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_ranges_of_every_kind_say_both_ends(tmp_path, pairs, limits, look):
    slide, faults, remarks = _exhibit(tmp_path, "bars", ROWS, {"Value": pairs, **limits}, title="Value of the company, EUR m", **look)
    chart = charts(slide)[0]
    assert (_full(faults), _full(remarks)) == ([], [])
    assert [r[1:] for r in workbook(chart)[1:]] == [[p and max(p), p and min(p)] for p in pairs]
    got = [round(i.value / 1e6, 6) for i in _slide_items(_prs(slide)) if i.where.startswith('chart "')]
    ends = [round(float(x), 6) for p in pairs if p for x in p] + [round(float(vs[0]), 6) for vs in limits.values()]          # the line over the ranges is a figure too, once
    assert set(got) == set(ends) and (len(got) == len(ends) or len({p[0] for p in pairs}) == 1)          # one low end for all is read once
    assert {n[:-5] for n in _lines(slide)} == set(limits) and off_the_page(_prs(slide)) == [] and words_over_words(slide) == []
    x, _, w, _ = pinned(chart)
    frame, axis = named(slide, "Chart")[0], chart.value_axis
    for name, vs in limits.items():
        lines, words = _lines(slide)[f"{name} line"]
        want = frame.x + frame.w * (x + w * (vs[0] - axis.minimum_scale) / (axis.maximum_scale - axis.minimum_scale))
        assert lines and all(one.begin_x / 914400 == pytest.approx(want, abs=0.02) == one.end_x / 914400 for one in lines) and name in words


def test_a_line_through_a_figure_that_has_no_room_in_its_bar_leaves_a_gap(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Peers", "Book", "Cash"], {"Value": [(100, 230), (173, 175), (150, 210)], "Offer": [176] * 3}, title="Value, EUR m")
    lines, _ = _lines(slide)["Offer line"]
    frame, chart = named(slide, "Chart")[0], charts(slide)[0]
    _, y, _, h = pinned(chart)
    middle = frame.y + frame.h * (y + h / 2)
    assert faults == [] and len(lines) == 2 and not any(one.begin_y / 914400 < middle + 0.09 and one.end_y / 914400 > middle - 0.09 for one in lines)


@pytest.mark.parametrize("series,said", [
    ({"Value": [(1, 2), (2, 3)], "Price": [(1, 2), (2, 3)]}, "Value.*Price"), ({"Value": [(1, 2), 3]}, "Hull"), ({"Value": [(1, None), (2, 3)]}, "Leeds"),
    ({"Value": [(1, 2), (2, 3)], "Offer": [1, 2]}, "Offer"), ({"Value": [(1, 2), (2, 3)], "Offer": []}, "Offer"), ({"Value": [(1, 2)]}, "1 values for 2 names")],
    ids=["two ranges", "a figure among them", "half of one", "a line that moves", "a line of nothing", "too few"])
def test_what_is_no_range_is_an_error_in_one_sentence(tmp_path, series, said):
    with pytest.raises(ValueError, match=said) as e:
        _exhibit(tmp_path, "bars", ["Leeds", "Hull"], series, title="Value, EUR m")
    assert "\n" not in str(e.value)


def test_a_range_without_a_width_is_told(tmp_path):
    _, faults, _ = _exhibit(tmp_path, "bars", ["Leeds", "Hull"], {"Value": [(5, 5), (2, 3)]}, title="Value, EUR m")
    assert any("Leeds" in f and "both" in f for f in faults)


@pytest.mark.parametrize("make", [Deck, _dark, lambda: Deck(rtl=True), lambda: Deck(colors={"main": "F2C300"})], ids=["light", "dark", "right to left", "yellow"])
def test_a_marked_range_and_a_marked_line_have_their_numbers(tmp_path, make):
    from deck_look import circles
    d = make()
    p = d.page("The offer lies within two of the three ranges", source="Valuation, June 2026")
    a, b = p.body.cols(2, 1)
    p.bars(a, ROWS, PAIRS, title="Value of the company, EUR m", mark=["Past deals", "Offer"])
    p.bullets(b, "Past deals start above the offer", "It leaves room up to what listed peers cost", "Cash flow alone would allow more", "The board meets in July", head="Why")
    explained(p)
    faults, _ = save(d, tmp_path / "x.pptx")
    prs = opened(tmp_path / "x.pptx")
    slide, colours = prs.slides[0], Colours(prs)
    chart, dots = charts(slide)[0], {n: [c for c in at if c.name == "Mark"] for n, at in circles(slide).items()}
    high, low = (next(s for s in series_xml(chart) if series_name(s).endswith(e)) for e in ("high", "low"))
    page = colours.page(slide)
    assert faults == [] and {n: len(dots[n]) for n in (1, 2)} == {1: 1, 2: 1}
    assert point_fill(colours, low, 0) == page and point_fill(colours, high, 1) not in (page, point_fill(colours, high, 0)) and point_fill(colours, high, 0) == point_fill(colours, high, 2) != page
    frame = named(slide, "Chart")[0]
    _, y, _, h = pinned(chart)
    label = next(s for s in shapes(slide) if s.text.startswith("Offer"))
    assert dots[1][0].my == pytest.approx(frame.y + frame.h * (y + h / 2), abs=0.03) and dots[2][0].my == pytest.approx(label.my, abs=0.05) and dots[2][0].x >= label.x + 0.5
    if page == "FFFFFF" and "F2C300" not in d.colors.values():
        drawn_right(tmp_path, "x.pptx")


def test_an_arabic_range_has_arabic_names_and_a_title_of_one_loser_bears_ranges(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["نظراء", "صفقات"], {"القيمة": [(167, 211), (178, 222)], "العرض": [176, 176]}, title="قيمة الشركة، مليون يورو", rtl=True)
    assert faults == [] and [n for n, _ in real_series(charts(slide)[0])] == ["القيمة، الأعلى", "القيمة، الأدنى"]
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Leeds", "Hull"], {"Result": [(-4, -1), (-3, 2)]}, title="Result, EUR m", headline="Leeds is the only site that loses money")
    assert faults == []


def test_bars_in_the_place_of_bars_in_a_table_may_hold_marks_and_a_longer_second_line(tmp_path):
    names = ["Triage\n12% last year, by hand in part", "Billing\n9% last year", "Letters\n31% last year"]
    for look in SIDES:
        slide, faults, remarks = _exhibit(tmp_path, "bars", names, {"Share now": [38, 21, 35]}, title="Share done without a person, %", across=True, mark=["Triage", "Letters"],
                                          headline="Triage gained most, from 12% to 38% in one year", **look)
        assert (_full(faults), _full(remarks)) == ([], []) and [r[0] for r in workbook(charts(slide)[0])[1:]] == names


# --------------------------------------------------------------------------------------------- figures wider than their columns
@pytest.mark.parametrize("values,names,told", [([9_000_000_000 + i for i in range(12)], [f"Site {c}" for c in "ABCDEFGHIJKL"], True), ([1_250_000 + i for i in range(24)], MONTHS, True),
                                               ([9.0] * 11 + [9.1], [f"Site {c}" for c in "ABCDEFGHIJKL"], False), ([31 + i % 7 for i in range(24)], MONTHS, False),
                                               ([9_000_000_000, 100, 9_000_000_000, 200], YEARS, False)], ids=["billions", "months", "short", "short months", "far apart"])
def test_figures_that_would_run_into_each_other_are_told(tmp_path, values, names, told):
    slide, faults, _ = _exhibit(tmp_path, "bars", names, {"Value": values}, title="Value, EUR")
    assert any("run into each other" in f for f in faults) == told, faults
    slide, faults, _ = _exhibit(tmp_path, "bars", names, {"Value": values}, title="Value, EUR", across=True, wide=True)
    assert not any("run into each other" in f for f in faults)


# ------------------------------------------------------------------------------------------------------ names read from the right
def test_an_arabic_name_that_starts_with_a_figure_says_where_to_start(tmp_path):
    names = ["شركات مدرجة\n7.6 إلى 9.6 أضعاف", "3 مواقع", "Leeds 2 مواقع", "صفقات"]
    for more in ({"across": True}, {}, {"split": True}):
        slide, faults, _ = _exhibit(tmp_path, "bars", names, {"القيمة": [3, 4, 5, 6], "العرض": [3, 4, 5, 7]}, title="القيمة، مليون يورو", rtl=True, **more)
        assert faults == [] and [r[0] for r in workbook(charts(slide)[0])[1:]] == ["شركات مدرجة\n \u200f7.6 إلى 9.6 أضعاف", "\u200f3 مواقع", "Leeds 2 مواقع", "صفقات"]
        assert {round(i.value / 1e6) for i in _slide_items(_prs(slide)) if i.where.startswith("chart")} == {3, 4, 5, 6, 7}
    slide, _, _ = _exhibit(tmp_path, "bars", ["2024", "3 sites"], {"Value": [3, 4]}, title="Value, EUR m")
    assert [r[0] for r in workbook(charts(slide)[0])[1:]] == ["2024", "3 sites"]


# ---------------------------------------------------------------------------------------------------- what PowerPoint opens
ORDER = {
    "dLbl": "idx delete layout tx numFmt spPr txPr dLblPos showLegendKey showVal showCatName showSerName showPercent showBubbleSize separator extLst",
    "dLbls": "dLbl delete numFmt spPr txPr dLblPos showLegendKey showVal showCatName showSerName showPercent showBubbleSize separator showLeaderLines leaderLines extLst",
    "catAx": "axId scaling delete axPos majorGridlines minorGridlines title numFmt majorTickMark minorTickMark tickLblPos spPr txPr crossAx crosses crossesAt auto lblAlgn lblOffset tickLblSkip "
             "tickMarkSkip noMultiLvlLbl extLst",
    "valAx": "axId scaling delete axPos majorGridlines minorGridlines title numFmt majorTickMark minorTickMark tickLblPos spPr txPr crossAx crosses crossesAt crossBetween majorUnit minorUnit dispUnits extLst",
    "title": "tx layout overlay spPr txPr extLst", "plotArea": "layout barChart lineChart catAx valAx dTable spPr extLst",
    "ser": "idx order tx spPr invertIfNegative marker dPt dLbls cat val smooth extLst"}


@pytest.mark.parametrize("part,names,series,more", [
    ("bars", ROWS, PAIRS, {"mark": ["Past deals", "Offer"]}), ("bars", YEARS, MIX, {"stacked": "100%", "mark": ["Rent"]}), ("bars", YEARS, {**MIX, "Budget": [20] * 4}, {"stacked": True}),
    ("bars", YEARS, {"Revenue": [21, 24, 27, 31], "Budget": [24.5] * 4}, {}), ("line", YEARS, _many(3), {"mark": ["Leeds"]}), ("line", MONTHS, {"Leeds": [i % 5 for i in range(24)], "Hull": [3] * 24}, {}),
    ("line", YEARS, _many(6), {"split": True, "mark": [("2024", "Leeds")]}), ("bars", MONTHS, {s: list(range(24)) for s in ("Leeds", "Hull")}, {"split": True})],
    ids=["ranges", "100%", "stack and limit", "limit", "lines", "months", "split lines", "split months"])
def test_the_parts_of_a_chart_stand_once_and_in_the_order_powerpoint_wants(tmp_path, part, names, series, more):
    d = Deck()
    p = d.page("The offer lies within two of the three ranges", source="Valuation, June 2026")
    a, b = p.body.rows(3, 1)                                                                                       # laid out more than once
    getattr(p, part)(a, names, series, title="Value, EUR m", **more)
    p.bullets(b, "Past deals start above the offer", "It leaves room up to what listed peers cost", "Cash flow alone would allow more", head="Why")
    explained(p)
    save(d, tmp_path / "x.pptx")
    for chart in charts(opened(tmp_path / "x.pptx").slides[0]):
        for el in chart._chartSpace.iter():
            name = str(el.tag).rpartition("}")[2]
            if name in ORDER and "/chart}" in str(el.tag):
                got = [str(x.tag).rpartition("}")[2] for x in el]
                assert [ORDER[name].split().index(x) for x in got] == sorted(ORDER[name].split().index(x) for x in got), (name, got)
                many = {"dLbl", "dPt", "ser", "barChart", "lineChart", "catAx", "valAx"}
                assert all(got.count(x) == 1 for x in set(got) - many), (name, got)
        places = [[val(x, "c:idx") for x in s.iter(qn("c:dLbl"))] for s in series_xml(chart)]
        assert all(len(set(x)) == len(x) and x == sorted(x, key=int) for x in places)
