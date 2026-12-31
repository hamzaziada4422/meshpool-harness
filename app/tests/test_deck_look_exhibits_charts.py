"""More kinds of charts: shares of a whole, names beside the lines and stacks they belong to, one small chart for each series, and
ranges with an offer between their ends. What the page shows, what stands in the sheet behind it and what the trace reads agree."""
import re

import pytest
from pptx.enum.chart import XL_AXIS_CROSSES
from pptx.oxml.ns import qn

from deck_look import (IDS, SIDES, Colours, charts, contrast, crossing, drawn_right, faint, items, named, off_the_page, opened, pinned, plain,
                       point_fill, real_series, right, save, series_name, series_xml, shapes, val, words_over_words, workbook)
import deck as D
from deck import Deck

YEARS = ["2022", "2023", "2024", "2025"]
MIX = {"Rent": [3, 4, 5, 6], "Staff": [5, 5, 6, 6], "Energy": [4, 2, 2, 2]}
WHY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _exhibit(tmp_path, part, names, series, title="Cost, EUR m", figures=None, wide=False, headline="Rent has taken more of the cost in each year", **more):
    """(slide as saved, faults, remarks) of a page with one exhibit, points beside it unless it takes the whole width."""
    look = {k: more.pop(k) for k in ("rtl", "paper", "colors") if k in more}
    d = Deck(**look)
    if figures:
        d.figures(figures)
    p = d.page(headline, source="Accounts 2026")
    a, b = (p.body, None) if wide else p.body.cols(2, 1)
    getattr(p, part)(a, names, series, title=title, **more)
    if b:
        p.bullets(b, *WHY, head="Why")
    faults, remarks = save(d, tmp_path / "x.pptx")
    slide = opened(tmp_path / "x.pptx").slides[0]
    slide.made = p.made
    return slide, faults, remarks


def _prs(slide):
    return slide.part.package.presentation_part.presentation


# -------------------------------------------------------------------------------------------------------- shares of a whole
@pytest.mark.parametrize("across", [False, True])
def test_shares_add_up_to_a_hundred_and_the_amounts_are_kept(tmp_path, across):
    slide, faults, remarks = _exhibit(tmp_path, "bars", YEARS, MIX, title="Share of cost, %", stacked="100%", across=across)
    chart, = charts(slide)
    assert (faults, remarks) == ([], [])
    assert val(chart._chartSpace.find(".//" + qn("c:barChart")), "c:grouping") == "stacked"        # LibreOffice draws the kind for 100% wrongly under a line
    got = dict(real_series(chart))
    assert list(got) == ["Rent", "Staff", "Energy"]                                     # no total: it is 100 in every column
    for column in zip(*got.values()):
        assert sum(column) == pytest.approx(100, abs=1e-6) or sum(column) == pytest.approx(1, abs=1e-8)
    assert got["Rent"][0] / got["Staff"][0] == pytest.approx(3 / 5)
    given = next(g for k, _, g in slide.made if k == "bars")
    assert {n: list(v) for n, v in given["series"].items()} == MIX and given["stacked"] == "100%"


def test_shares_are_read_once_each(tmp_path):
    slide, _, _ = _exhibit(tmp_path, "bars", YEARS, MIX, title="Share of cost, %", stacked="100%")
    got = items(_prs(slide))
    assert len(got) == 12
    assert [(label, f.rstrip("%")) for label, f in got if "Rent" in label][0][1] in ("25", "25.0")


def test_a_column_without_anything_and_a_gap_are_no_error(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [3, None, 5, 0], "Staff": [5, 5, None, 0]}, title="Share of cost, %", stacked="100%")
    assert all("2025" in f for f in faults)                                              # a year of nothing may be asked about
    rows = workbook(charts(slide)[0])
    assert rows[2][1] is None and float(rows[2][2]) in (100, 1)


def test_parts_below_zero_make_no_whole(tmp_path):
    try:
        _, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [3, 4, 5, 6], "Refunds": [-1, 2, 2, 2]}, title="Share of cost, %", stacked="100%")
    except ValueError as e:
        faults = [str(e)]
    assert len(faults) == 1 and "\n" not in faults[0] and re.search(r"negative|below zero|under zero|minus", faults[0]) and "Refunds" in faults[0], faults


def test_amounts_are_not_turned_into_shares_in_silence(tmp_path):
    assert any("share" in r.lower() for r in _exhibit(tmp_path, "bars", YEARS, MIX, title="Cost, EUR m", stacked="100%")[2])
    assert _exhibit(tmp_path, "bars", YEARS, MIX, title="Share of cost by kind", stacked="100%")[2] == []


# ------------------------------------------------------------------------------------------------- names in place of a legend
@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("stacked", [True, "100%"])
def test_the_parts_of_a_stack_have_their_names_beside_it(tmp_path, stacked, rtl):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["North", "South", "West"], {n: v[:3] for n, v in MIX.items()}, title="Share of cost, %", stacked=stacked, rtl=rtl)
    chart, frame = charts(slide)[0], named(slide, "Chart")[0]
    x, y, w, h = pinned(chart)
    assert faults == [] and not chart.has_legend
    said = {n: [s for s in shapes(slide) if s.text == n] for n in MIX}
    assert all(len(v) == 1 for v in said.values()), said
    names = [v[0] for v in said.values()]
    for s in names:                                                                     # clear of the columns, on the side where one reads last
        assert s.r <= frame.x + frame.w * x + 0.05 if rtl else s.x >= frame.x + frame.w * (x + w) - 0.05
        assert frame.y <= s.my <= frame.b
    assert [s.text for s in sorted(names, key=lambda s: -s.my)] == ["Rent", "Staff", "Energy"]              # in the order in which they lie
    assert not any(crossing(a, b) for i, a in enumerate(names) for b in names[i + 1:])
    assert words_over_words(slide) == [] and faint(_prs(slide)) == []


def test_thin_parts_have_names_that_do_not_touch(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Rent": [30, 30, 31, 32], "Post": [1, 1, 1, 1.2], "Fees": [1, 1.1, 1, 1], "Fuel": [1, 1, 1.3, 1], "Staff": [40, 41, 42, 43]}, stacked=True)
    names = [s for s in shapes(slide) if s.text in ("Rent", "Post", "Fees", "Fuel", "Staff")]
    assert faults == [] and len(names) == 5 and not any(crossing(a, b) for i, a in enumerate(names) for b in names[i + 1:])


def test_names_that_do_not_fit_beside_a_stack_stay_in_a_legend(tmp_path):
    long = {"Rent and other costs of the halls in the northern region of the country": [3, 4, 5, 6], "Staff, drivers and all people who are paid by the hour or by the day": [5, 5, 6, 6]}
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, long, stacked=True)
    assert faults == [] and charts(slide)[0].has_legend and not any(s.text in long for s in shapes(slide))


def test_groups_of_bars_keep_their_legend(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", YEARS, {"Budget": [2, 3, 4, 5], "Actual": [2, 4, 5, 9]})
    assert faults == [] and charts(slide)[0].has_legend


def _end_names(chart):
    """{series: the figure stands beside it too} of the lines whose last point says its series."""
    out = {}
    for ser in series_xml(chart):
        for lab in ser.iter(qn("c:dLbl")):
            if val(lab, "c:showSerName") == "1" and val(lab, "c:delete") != "1":
                out[plain(series_name(ser))] = (int(val(lab, "c:idx")), val(lab, "c:showVal"))
    return out


def test_a_line_has_its_name_and_last_figure_at_its_end(tmp_path):
    series = {"Hull": [3.0, 3.1, 3.3, 3.2], "Leeds": [2.1, 3.4, 5.2, 9.1]}
    slide, faults, _ = _exhibit(tmp_path, "line", YEARS, series)
    chart = charts(slide)[0]
    assert faults == [] and not chart.has_legend and _end_names(chart) == {"Hull": (3, "1"), "Leeds": (3, "1")}
    assert [f for label, f in items(_prs(slide)) if label.startswith("Leeds")] and all("Hull" in x[0] or "Leeds" in x[0] for x in items(_prs(slide)))
    slide, faults, _ = _exhibit(tmp_path, "line", YEARS, {"Hull": [3.0, 3.1, 3.3, 3.2], "Leeds": [2.1, 3.4, 5.2, None]})                # its last point is a year earlier
    assert faults == [] and _end_names(charts(slide)[0])["Leeds"] == (2, "1")


def test_names_too_long_for_the_end_of_a_line_stay_in_a_legend(tmp_path):
    long = {"All sites of the northern region without the two that were closed": [3, 4, 5, 6], "The two sites that were closed in the spring of last year": [5, 5, 4, 3]}
    slide, faults, _ = _exhibit(tmp_path, "line", YEARS, long)
    assert faults == [] and charts(slide)[0].has_legend and _end_names(charts(slide)[0]) == {}


# ---------------------------------------------------------------------------------------------------- one chart for each
SITES = ["Leeds", "Hull", "York", "Genk", "Bari", "Lyon", "Cork", "Gent", "Metz", "Bern", "Graz", "Ulm"]


def _many(n, gaps=False):
    return {s: [1.0 + i, 1.5 + i, None if gaps and i == 1 else 2.0 + i / 2, 3.0 + i / 3] for i, s in enumerate(SITES[:n])}


@pytest.mark.parametrize("part", ["bars", "line"])
@pytest.mark.parametrize("n", [3, 4, 6, 8, 12])
def test_each_series_has_a_small_chart_on_one_scale(tmp_path, part, n):
    slide, faults, remarks = _exhibit(tmp_path, part, YEARS, _many(n), wide=True, split=True, headline="Costs rise at most of the sites, and Leeds is the exception")
    small = charts(slide)
    assert len(small) == n and faults == [], faults
    assert not any("lines" in r for r in remarks)
    assert len({(c.value_axis.minimum_scale, c.value_axis.maximum_scale) for c in small}) == 1 and small[0].value_axis.maximum_scale is not None
    assert all(not c.has_legend for c in small)
    frames = named(slide, "Chart")
    assert max(sum(1 for f in frames if abs(f.y - g.y) < 0.05) for g in frames) <= 4 and not any(crossing(a, b) for i, a in enumerate(frames) for b in frames[i + 1:])
    for name, frame in zip(SITES, frames):                                              # its name stands right above it
        over = [s for s in shapes(slide) if s.text == name and abs(s.x - frame.x) < 0.3 and s.y <= frame.y + 0.1]
        assert len(over) == 1, name
    assert off_the_page(_prs(slide)) == [] and words_over_words(slide) == []


@pytest.mark.parametrize("part", ["bars", "line"])
def test_each_figure_of_the_small_charts_is_read_once_with_name_and_measure(tmp_path, part):
    slide, _, _ = _exhibit(tmp_path, part, YEARS, _many(6), wide=True, split=True)
    from deck import _slide_items
    got = [(plain(i.label), plain(i.where), i.period, i.value, i.cur) for i in _slide_items(_prs(slide))]
    for name, values in _many(6).items():
        mine = [g for g in got if name in g[0] or name in g[1]]
        assert sorted(round(g[3] / 1e6, 2) for g in mine) == sorted(round(v, 2) for v in values), (name, mine)                     # millions, also in the second row
        assert sorted(g[2] for g in mine) == YEARS
        assert {g[4] for g in mine} == {"EUR"}
    assert len(got) == 24


def test_a_missing_year_in_a_small_chart_is_a_gap_and_no_zero(tmp_path):
    for part in ("bars", "line"):
        slide, faults, _ = _exhibit(tmp_path, part, YEARS, _many(4, gaps=True), wide=True, split=True)
        rows = workbook(charts(slide)[1])
        assert faults == [] and rows[3][1] is None and len(items(_prs(slide))) == 15


def test_made_holds_a_split_chart_as_it_was_given(tmp_path):
    slide, _, _ = _exhibit(tmp_path, "bars", YEARS, _many(4), wide=True, split=True)
    kinds = [(k, g) for k, _, g in slide.made]
    assert [k for k, _ in kinds] == ["bars"] and kinds[0][1]["split"] is True and {n: list(v) for n, v in kinds[0][1]["series"].items()} == _many(4)


@pytest.mark.parametrize("n,more,told", [(5, {}, False), (6, {}, True), (12, {}, True), (12, {"mark": ["Leeds", "Ulm"]}, False), (12, {"split": True}, False)])
def test_six_lines_in_one_chart_are_remarked_on(tmp_path, n, more, told):
    slide, faults, remarks = _exhibit(tmp_path, "line", YEARS, _many(n), wide=True, **more)
    assert faults == [] and any("split" in r and "mark" in r for r in remarks) == told, (faults, remarks)
    if "mark" in more:                                                                  # two speak, the others are one grey
        colours, chart = Colours(_prs(slide)), charts(slide)[0]
        lines = {plain(series_name(s)): colours.hex(s.find(qn("c:spPr") + "/" + qn("a:ln") + "/" + qn("a:solidFill"))) for s in series_xml(chart)}
        grey = {c for s, c in lines.items() if s not in more["mark"]}
        assert len(grey) == 1 and not grey & {lines[s] for s in more["mark"]}


# ------------------------------------------------------------------------------------------------------------------ ranges
VALUE = {"Value": [(167, 211), (178, 222), (172, 214)], "Offer": [176, 176, 176]}
WAYS = ["Listed peers", "Past deals\n8.0 to 10.0x EBITDA", "Cash flow"]


def _high_low(chart):
    got = real_series(chart)
    high = next(v for n, v in got if re.search(r"(?i)high", n))
    return high, next(v for n, v in got if re.search(r"(?i)low", n))


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_range_is_two_real_series_that_lie_over_each_other(tmp_path, look):
    slide, faults, remarks = _exhibit(tmp_path, "bars", WAYS, VALUE, title="Value of the company, EUR m", headline="The offer lies within all three ranges", **look)
    chart = charts(slide)[0]
    assert (_full(faults), _full(remarks)) == ([], [])
    space = chart._chartSpace
    bar = space.find(".//" + qn("c:barChart"))
    assert (val(bar, "c:barDir"), val(bar, "c:grouping"), val(bar, "c:overlap")) == ("bar", "clustered", "100")
    assert _high_low(chart) == ([211, 222, 214], [167, 178, 172])
    assert all("Value" in n for n, _ in real_series(chart))                              # the caller's word stays in the name
    colours = Colours(_prs(slide))
    high, low = (next(s for s in series_xml(chart) if re.search(k, series_name(s), re.I)) for k in ("high", "low"))
    assert point_fill(colours, low, 0) == colours.page(slide) != point_fill(colours, high, 0)
    assert int(val(low, "c:order")) > int(val(high, "c:order"))                          # drawn later, so it lies on top
    ends = {str(c) for row in workbook(chart)[1:] for c in row[1:] if c is not None}
    assert {float(x) for x in ends} >= {167, 178, 172, 211, 222, 214}
    assert chart.value_axis.minimum_scale > 0                                            # a range has no foot
    got = [f for _, f in items(_prs(slide))]
    assert sorted(got) == sorted(["167", "211", "178", "222", "172", "214"]) or sorted(got) == sorted(["167", "211", "178", "222", "172", "214", "176"])
    given = next(g for k, _, g in slide.made if k == "bars")
    assert [tuple(x) for x in given["series"]["Value"]] == VALUE["Value"]


def _full(said):
    return [f for f in said if "empty" not in f and "fills only" not in f]


def test_the_offer_is_a_dashed_line_at_its_place(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", WAYS, VALUE, title="Value of the company, EUR m")
    chart, frame = charts(slide)[0], named(slide, "Chart")[0]
    group = next(sh for sh in slide.shapes if sh.shape_type == 6 and sh.name == "Offer line")
    line = next(s for s in shapes(slide) if s.shape._element.tag == qn("p:cxnSp") and any(s.shape._element is x._element for x in group.shapes))
    x, y, w, h = pinned(chart)
    low, high = chart.value_axis.minimum_scale, chart.value_axis.maximum_scale
    assert faults == [] and line.mx == pytest.approx(frame.x + frame.w * (x + w * (176 - low) / (high - low)), abs=0.05)
    assert line.h == pytest.approx(frame.h * h, abs=0.4)
    dash = line.shape._element.find(".//" + qn("a:prstDash"))
    assert dash is not None and dash.get("val") != "solid"
    assert any("Offer" in s.text and "176" in s.text for s in shapes(slide))


@pytest.mark.parametrize("pair,offer", [((120, 172), 176), ((180, 230), 176)], ids=["high end", "low end"])
def test_a_figure_that_the_line_would_cut_goes_inside_the_bar(tmp_path, pair, offer):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Peers", "Deals", "Cash"], {"Value": [pair, (140, 215), (150, 210)], "Offer": [offer] * 3}, title="Value of the company, EUR m")
    chart, frame = charts(slide)[0], named(slide, "Chart")[0]
    x, _, w, _ = pinned(chart)
    lo, hi = chart.value_axis.minimum_scale, chart.value_axis.maximum_scale
    at = lambda v: frame.x + frame.w * (x + w * (v - lo) / (hi - lo))                    # noqa: E731
    which, end = ("high", 1) if pair[1] < offer else ("low", 0)
    ser = next(s for s in series_xml(chart) if re.search(which, series_name(s), re.I))
    pos = next((val(e, "c:dLblPos") for e in ser.iter(qn("c:dLbl")) if val(e, "c:idx") == "0" and val(e, "c:dLblPos")), None) or val(ser, "c:dLbls/c:dLblPos")
    wide = D._wide(str(pair[end]), 12, True) + 0.06
    e = at(pair[end])                                                                     # where the figure lies, by its place in the chart's own words
    lies = {"outEnd": (e, e + wide), "inEnd": (e - wide, e), "inBase": (e, e + wide), "ctr": (0, 0)}[pos]
    written = [s for s in shapes(slide) if s.text == str(pair[end])]                      # or it is a text of its own
    if written:
        lies = (written[0].x, written[0].r)
    assert faults == [] and not lies[0] - 0.02 < at(offer) < lies[1] + 0.02, (pos, lies, at(offer))


def _seen(slide, chart, j):
    """(from, to) of what one sees of a lying row: bars lie over each other from where the axis crosses, the last one on top."""
    colours, axis = Colours(_prs(slide)), chart.value_axis
    lo, hi = axis.minimum_scale, axis.maximum_scale
    foot = {XL_AXIS_CROSSES.MINIMUM: lo, XL_AXIS_CROSSES.MAXIMUM: hi}.get(axis.crosses, axis.crosses_at if axis.crosses_at is not None else min(max(0, lo), hi))
    row = [None] * 2001
    for ser, (_, values) in zip([s for s in series_xml(chart) if re.search("(?i)high|low", series_name(s))], real_series(chart)):
        a, b = sorted((foot, values[j]))
        for k in range(len(row)):
            if a <= lo + (hi - lo) * k / 2000 <= b:
                row[k] = point_fill(colours, ser, j)
    shown = [lo + (hi - lo) * k / 2000 for k, c in enumerate(row) if c not in (None, colours.page(slide))]
    return min(shown, default=None), max(shown, default=None)


def test_ranges_below_zero_and_across_it(tmp_path):
    pairs = [(-9, -2), (-5, 8), (3, 7)]
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Peers", "Deals", "Cash"], {"Change": pairs}, title="Change of value, EUR m")
    chart = charts(slide)[0]
    assert faults == [] and _high_low(chart) == ([-2, 8, 7], [-9, -5, 3])
    assert sorted(f for _, f in items(_prs(slide))) == sorted(["-2", "8", "7", "-9", "-5", "3"])
    assert chart.value_axis.minimum_scale <= -9 and chart.value_axis.maximum_scale >= 8
    for j, (low, high) in enumerate(pairs):
        assert _seen(slide, chart, j) == (pytest.approx(low, abs=0.1), pytest.approx(high, abs=0.1)), pairs[j]


def test_the_ends_of_a_range_may_come_in_any_order_and_by_name(tmp_path):
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Peers", "Deals"], {"Value": [("peers high", "peers low"), (178, 222)]}, title="Value of the company, EUR m",
                                figures={"peers low": "EUR 167m", "peers high": "EUR 211m"})
    assert faults == [] and _high_low(charts(slide)[0]) == ([211, 222], [167, 178])
    slide, faults, _ = _exhibit(tmp_path, "bars", ["Peers", "Deals", "Cash"], {"Value": [(167, 211), None, (172, 214)]}, title="Value of the company, EUR m")
    assert faults == [] and workbook(charts(slide)[0])[2][1:3] == [None, None]


@pytest.mark.parametrize("wrong", [(167,), (167, 180, 211)])
def test_a_range_of_one_or_three_is_an_error_that_names_it(tmp_path, wrong):
    with pytest.raises(ValueError, match="Peers|Value"):
        _exhibit(tmp_path, "bars", ["Peers", "Deals"], {"Value": [wrong, (178, 222)]}, title="Value of the company, EUR m")


# ------------------------------------------------------------------------------------------------------------- awkward content
def test_a_small_figure_beside_billions_is_never_written_as_nothing(tmp_path):
    slide, faults, remarks = _exhibit(tmp_path, "bars", ["Leeds", "Hull", "York"], {"Value": [0.1, 50, 9e9]}, title="Value, EUR")
    told = [f for _, f in items(_prs(slide))]
    assert "0" not in told or faults or remarks, told


def test_names_of_sixty_letters_do_not_push_the_columns_away(tmp_path):
    """Seen in the picture: they stood aslant and took more than half of the height."""
    names = [f"The share of customers in the northern region who paid in time {x}" for x in "ABC"]
    slide, faults, remarks = _exhibit(tmp_path, "bars", names, {"Share": [31, 42, 55]}, title="Share, %")
    assert val(charts(slide)[0]._chartSpace.find(".//" + qn("c:barChart")), "c:barDir") == "bar" or faults or remarks
    slide, faults, _ = _exhibit(tmp_path, "bars", names, {"Share": [31, 42, 55]}, title="Share, %", across=True)
    assert faults == [] and len(items(_prs(slide))) == 3


def test_bars_in_the_place_of_bars_in_a_table(tmp_path):
    """Asked for as bars inside the rows of a table, which would stay behind when a row grows: one real chart says it all."""
    names = ["Triage\n12% last year", "Billing\n9% last year", "Letters\n31% last year", "Calls\n22% last year"]
    slide, faults, remarks = _exhibit(tmp_path, "bars", names, {"Share now": [38, 21, 35, 19]}, title="Share done without a person, %", across=True, mark=["Triage\n12% last year"],
                                      headline="Triage gained most, from 12% to 38% in one year")
    assert (faults, remarks) == ([], [])
    rows = workbook(charts(slide)[0])
    assert [r[1] for r in rows[1:]] == [38, 21, 35, 19] and rows[1][0] == names[0]
    assert sorted(f for _, f in items(_prs(slide)) if f in ("38", "21", "35", "19")) == ["19", "21", "35", "38"]


@pytest.mark.parametrize("make", [
    lambda t: _exhibit(t, "bars", YEARS, {"Revenue": [21, 24, 27, 31]}), lambda t: _exhibit(t, "bars", YEARS, {"Budget": [20, 25, 27, 30], "Actual": [21, 24, 27, 31]}),
    lambda t: _exhibit(t, "bars", YEARS, {"Leverage": [4.1, 3.7, 3.2, 2.8], "Covenant": [3.5] * 4}, title="Net debt to EBITDA, x"), lambda t: _exhibit(t, "bars", YEARS, MIX, stacked=True),
    lambda t: _exhibit(t, "bars", ["Leeds", "Hull", "York"], {"Cost": [9, 4, 2]}, across=True), lambda t: _exhibit(t, "line", YEARS, {"Revenue": [21, 24, 27, 31]}),
    lambda t: _exhibit(t, "line", YEARS, {"Leverage": [4.1, 3.7, 3.2, 2.8], "Covenant": [3.5] * 4}, title="Net debt to EBITDA, x"),
    lambda t: _exhibit(t, "line", YEARS, {"Hull": [3.0, 3.1, None, 3.2], "Leeds": [2.1, 3.4, 5.2, 9.1]})], ids=["one", "group", "limit", "stack", "lying", "line", "line and limit", "gap"])
def test_the_usual_charts_raise_nothing(tmp_path, make):
    slide, faults, remarks = make(tmp_path)
    assert (faults, remarks) == ([], []) and off_the_page(_prs(slide)) == []


# ------------------------------------------------------------------------------------------------------------- whole pages
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_valuation_and_a_due_diligence_summary_raise_nothing(tmp_path, look):
    ar, sheet = look.get("rtl"), look.get("paper")

    def w(en, arabic):
        return arabic if ar else en
    d = Deck(**look)
    p = d.page(w("The offer lies within the range of all three methods", "يقع العرض ضمن نطاق الطرق الثلاث كلها"), source=w("Valuation, June 2026", "التقييم، يونيو 2026"))
    a, b = p.body.rows(2, 1) if sheet else p.body.cols(2, 1)
    p.bars(a, [w("Listed peers\n7.6 to 9.6x EBITDA", "شركات مدرجة\n7.6 إلى 9.6 أضعاف"), w("Past deals\n8.0 to 10.0x EBITDA", "صفقات سابقة\n8.0 إلى 10.0 أضعاف"), w("Cash flow\n9 to 11% a year", "التدفقات النقدية\n9 إلى 11% سنويًا")],
           {w("Value", "القيمة"): [(167, 211), (176, 220), (172, 214)], w("Offer", "العرض"): [189, 189, 189]}, title=w("Value of the company, EUR m", "قيمة الشركة، مليون يورو"))
    p.table(b, [[w("What moves it", "ما الذي يغيرها"), w("Value", "القيمة")], [w("Rent stays as it is", "بقاء الإيجار"), "+4"], [w("One customer leaves", "رحيل عميل"), "-7"], [w("Power costs a tenth more", "ارتفاع الكهرباء"), "-3"]],
            title=w("Change, EUR m", "التغير، مليون يورو"))
    p = d.page(w("Energy is back at its old share, and rent has taken its place", "عادت الطاقة إلى حصتها السابقة وحل الإيجار محلها"), source=w("Accounts, 2022 to 2025", "الحسابات، 2022 إلى 2025"))
    a, b = p.body.rows(2, 1) if sheet else p.body.cols(2, 1)
    p.bars(a, YEARS, {w("Rent", "الإيجار"): [20, 24, 28, 31], w("Staff", "الموظفون"): [45, 46, 47, 49], w("Energy", "الطاقة"): [35, 30, 25, 20]}, title=w("Share of cost, %", "الحصة من الكلفة، %"), stacked="100%")
    p.bullets(b, w("The new contract for power runs until 2029", "عقد الكهرباء الجديد يسري حتى 2029"), w("Two leases were renewed at a higher price", "جُدد عقدا إيجار بسعر أعلى"), w("The next one ends in 2028", "ينتهي العقد التالي في 2028"),
              head=w("What it means", "ماذا يعني ذلك"))
    p = d.page(w("Three of the four sites earn more than two years ago", "ثلاثة من المواقع الأربعة تربح أكثر مما كانت عليه قبل سنتين"), source=w("Accounts, 2022 to 2025", "الحسابات، 2022 إلى 2025"))
    p.line(p.body, YEARS, {w("Hull", "هال"): [2.0, 2.4, 2.9, 3.6], w("York", "يورك"): [1.8, 1.9, 2.3, 2.8], w("Genk", "جنك"): [1.1, 1.4, 1.5, 2.0], w("Leeds", "ليدز"): [2.6, 2.2, 1.4, 0.6]},
           title=w("Result by site, EUR m", "النتيجة حسب الموقع، مليون يورو"), split=True)
    faults, remarks = save(d, tmp_path / "v.pptx")
    assert (_full(faults), _full(remarks)) == ([], []) if sheet else (faults, remarks) == ([], []), (faults, remarks)
    prs = opened(tmp_path / "v.pptx")
    assert off_the_page(prs) == [] and faint(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    colours = Colours(prs)
    assert all(contrast(colours.hex(solid), "FFFFFF") >= 4.5 for s in prs.slides for c in charts(s) for solid in c._chartSpace.iterfind(".//" + qn("c:catAx") + "/" + qn("c:txPr") + "//" + qn("a:solidFill")))
    if not sheet:
        drawn_right(tmp_path, "v.pptx")
