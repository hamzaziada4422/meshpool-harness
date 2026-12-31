"""What matters in an exhibit is brought out and the rest is grey. Two marks and more that a panel explains by name have a number: on a bar, a part
of a stack, a point of a line and a row of a table. The numbers of columns and lines live in the chart, so they move when somebody edits it;
those of a part of a stack and of a lying bar are circles laid over it."""
import inspect

import pytest
from pptx.oxml.ns import qn

from deck_look import (IDS, NUMBER, SIDES, Colours, cells, charts, circles, contrast, crossing, drawn_right, explained, faint, items, mark_points, marked_columns, named,
                       off_the_page, opened, outlined, pinned, plain, point_fill, real_series, right, save, series_name, series_xml, shapes, tables,
                       val, workbook)
import deck as D
from deck import Deck, Page

YEARS = ["2022", "2023", "2024", "2025"]
LOSS = {"Loss": [2.1, 3.4, 5.2, 9.1]}
MIX = {"Rent": [3, 4, 5, 6], "Staff": [5, 5, 6, 6], "Energy": [4, 2, 2, 2]}
SITES = [["Site", "2024", "2025"], ["Leeds", "1.5", "2.5"], ["Hull", "3.5", "4.5"], ["York", "5.5", "6.5"]]
WHY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _fills(prs, chart, which=0):
    colours, ser = Colours(prs), [s for s in series_xml(chart) if not NUMBER.fullmatch(series_name(s))][which]
    n = int(val(ser, "c:val/c:numRef/c:numCache/c:ptCount"))
    return [point_fill(colours, ser, j) for j in range(n)]


def _prs(slide):
    return slide.part.package.presentation_part.presentation


def _bars(tmp_path, series=LOSS, names=YEARS, numbered=False, look=None, **more):
    d = Deck(**(look or {}))
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(3, 2)
    p.bars(a, names, series, title="Loss of Leeds, EUR m", **more)
    p.bullets(b, *WHY, head="Why")
    explained(p, numbered)
    faults, remarks = save(d, tmp_path / "b.pptx")
    return opened(tmp_path / "b.pptx").slides[0], faults, remarks


def _line(tmp_path, series, numbered=False, names=YEARS, **more):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(3, 2)
    p.line(a, names, series, title="Loss of the sites, EUR m", **more)
    p.bullets(b, *WHY, head="Why")
    explained(p, numbered)
    faults, remarks = save(d, tmp_path / "l.pptx")
    return opened(tmp_path / "l.pptx").slides[0], faults, remarks


def _table(tmp_path, rows=SITES, numbered=False, look=None, **more):
    d = Deck(**(look or {}))
    p = d.page("Leeds costs less than half of York", source="Accounts 2026")
    a, b = p.body.cols(3, 2)
    p.table(a, rows, title="Cost, EUR m", **more)
    p.bullets(b, *WHY, head="Why")
    explained(p, numbered)
    faults, remarks = save(d, tmp_path / "t.pptx")
    return opened(tmp_path / "t.pptx").slides[0], faults, remarks


# ------------------------------------------------------------------------------------------------------- brought out
def test_marked_bars_have_the_accent_and_the_rest_is_grey(tmp_path):
    slide, faults, remarks = _bars(tmp_path, mark=["2023", "2025"])
    assert (faults, remarks) == ([], [])
    main, muted = D.COLORS["main"], D.COLORS["muted"]
    assert _fills(_prs(slide), charts(slide)[0]) == [muted, main, muted, main]


def test_the_old_name_and_its_place_still_bring_a_bar_out(tmp_path):
    want = _fills(*(lambda s: (_prs(s), charts(s)[0]))(_bars(tmp_path, mark=["2025"])[0]))
    for more in ({"highlight": ["2025"]}, {"highlight": "2025"}, {"highlight": 3}, {"mark": "2025"}):
        slide, faults, _ = _bars(tmp_path, **more)
        assert faults == [] and _fills(_prs(slide), charts(slide)[0]) == want, more
    assert list(inspect.signature(Page.bars).parameters)[1:7] == ["box", "names", "series", "title", "fmt", "mark"]       # mark stands where highlight stood
    assert list(inspect.signature(Page.line).parameters)[-2:] == ["mark", "split"]


def _grey(color):
    return max(int(color[i:i + 2], 16) for i in (0, 2, 4)) - min(int(color[i:i + 2], 16) for i in (0, 2, 4)) < 40


def _no_outline(chart):
    return not any(outlined(s) or any(outlined(s, j) for j in range(4)) for s in series_xml(chart))


def test_a_marked_part_of_a_stack_has_the_accent_and_the_others_step_back_to_grey(tmp_path):
    """It had an outline of ink in a stack of full colours: two more things to look at instead of one."""
    slide, faults, _ = _bars(tmp_path, MIX, stacked=True, mark=[("2022", "Energy"), ("2025", "Rent")])
    chart, main = charts(slide)[0], D.COLORS["main"]
    fills = {n: _fills(_prs(slide), chart, i) for i, n in enumerate(MIX)}
    assert faults == [] and [(n, j) for n, row in fills.items() for j, c in enumerate(row) if c == main] == [("Rent", 3), ("Energy", 0)]
    assert all(_grey(c) for row in fills.values() for c in row if c != main) and len({row[1] for row in fills.values()}) == 3
    assert _no_outline(chart)


def test_one_bar_of_a_group_is_brought_out_alone(tmp_path):
    pair = {"Budget": [2, 3, 4, 5], "Actual": [2, 4, 5, 9]}
    slide, faults, _ = _bars(tmp_path, pair, mark=[("2025", "Actual")])
    chart, main = charts(slide)[0], D.COLORS["main"]
    budget, actual = (_fills(_prs(slide), chart, i) for i in (0, 1))
    assert faults == [] and actual[3] == main and all(_grey(c) for c in budget + actual[:3]) and budget[0] != actual[0] and _no_outline(chart)
    slide, faults, _ = _bars(tmp_path, pair, mark=["2025"])                                        # the whole group: both of its bars, still told apart
    budget, actual = (_fills(_prs(slide), charts(slide)[0], i) for i in (0, 1))
    assert faults == [] and actual[3] == main != budget[3] and not _grey(budget[3]) and all(_grey(c) for c in budget[:3] + actual[:3]) and _no_outline(charts(slide)[0])


def test_a_marked_point_of_a_line_is_a_filled_dot(tmp_path):
    series = {"Hull": [3.0, 3.1, 3.3, 3.2], "Leeds": [2.1, 3.4, 5.2, 9.1]}
    slide, faults, _ = _line(tmp_path, series, mark=[("2023", "Leeds")])
    ser = next(s for s in series_xml(charts(slide)[0]) if series_name(s) == "Leeds")
    dots = [p for p in ser.findall(qn("c:dPt")) if val(p, "c:marker/c:symbol") == "circle"]
    assert faults == [] and [val(p, "c:idx") for p in dots] == ["1"]
    assert dots[0].find(qn("c:marker") + "/" + qn("c:spPr") + "/" + qn("a:solidFill")) is not None and int(val(dots[0], "c:marker/c:size")) >= 7
    slide, faults, _ = _line(tmp_path, {"Leeds": series["Leeds"]}, mark=["2024"])                    # one line: the year says it all
    ser = next(s for s in series_xml(charts(slide)[0]) if series_name(s) == "Leeds")
    assert faults == [] and [val(p, "c:idx") for p in ser.findall(qn("c:dPt")) if val(p, "c:marker/c:symbol") == "circle"] == ["2"]


def test_a_marked_row_has_the_tint_and_bold_words(tmp_path):
    slide, faults, _ = _table(tmp_path, mark=["Hull"])
    table, = tables(slide)
    tinted = [i for i, row in enumerate(table.rows) if all(c._tc.find(qn("a:tcPr") + "/" + qn("a:solidFill")) is not None for c in row.cells)]
    assert faults == [] and tinted == [2]
    assert all(r.font.bold for c in table.rows[2].cells for q in c.text_frame.paragraphs for r in q.runs)
    assert not any(r.font.bold for c in table.rows[1].cells for q in c.text_frame.paragraphs for r in q.runs)


# ------------------------------------------------------------------------------------------------------------- the numbers
@pytest.mark.parametrize("stacked", [True, False], ids=["stack", "group"])
def test_the_numbers_of_parts_are_circles_at_those_parts(tmp_path, stacked):
    """A point of the chart can only stand over the middle of a whole column, where it says something about the total."""
    slide, faults, _ = _bars(tmp_path, MIX, numbered=True, mark=[("2025", "Rent"), ("2023", "Staff")], stacked=stacked)
    assert faults == [] and mark_points(charts(slide)[0]) == {} and marked_columns(slide) == {1: [1], 2: [3]}
    assert not any(i.where.startswith("the headline") for i in D._slide_items(_prs(slide)))          # and none of them is a figure


@pytest.mark.parametrize("kind", ["bars", "line"])
def test_the_numbers_of_a_chart_live_in_the_chart(tmp_path, kind):
    if kind == "line":
        slide, faults, _ = _line(tmp_path, {"Hull": [3.0, 3.1, 3.3, 3.2], "Leeds": [2.1, 3.4, 5.2, 9.1]}, numbered=True, mark=[("2025", "Leeds"), ("2023", "Leeds")])
    else:
        slide, faults, _ = _bars(tmp_path, numbered=True, mark=["2025", "2023"])
    chart = charts(slide)[0]
    assert faults == [] and mark_points(chart) == {1: [1], 2: [3]}                                    # from left to right, in whatever order they are asked for
    assert circles(slide) == {}
    sheet = workbook(chart)
    assert {"1", "2"} <= {str(c) for c in sheet[0]}, "Edit data would lose the numbers"
    low, high = (float(chart._chartSpace.find(".//" + qn("c:valAx") + "/" + qn("c:scaling") + "/" + qn("c:" + k)).get("val")) for k in ("min", "max"))
    legend_gone = {val(e, "c:idx") for e in chart._chartSpace.iter(qn("c:legendEntry")) if val(e, "c:delete") == "1"}
    for ser in series_xml(chart):
        if not NUMBER.fullmatch(series_name(ser)):
            continue
        assert ser.getparent().tag == qn("c:lineChart")
        assert ser.find(qn("c:spPr") + "/" + qn("a:ln") + "/" + qn("a:noFill")) is not None and val(ser, "c:marker/c:symbol") == "none"       # nothing but the circle
        point, = ser.findall(qn("c:dPt"))
        assert val(point, "c:marker/c:symbol") == "circle" and int(val(point, "c:marker/c:size")) >= 15
        assert point.find(qn("c:spPr")) is None                                         # with one the reader of the trace takes it for a figure
        assert len(ser.findall(qn("c:dLbls"))) == 1                                     # two of them, and LibreOffice shows the value
        labels = [x for x in ser.iter(qn("c:dLbl")) if val(x, "c:delete") != "1"]
        assert [(val(x, "c:showSerName"), val(x, "c:showVal")) for x in labels] == [("1", "0")]
        assert val(ser, "c:dLbls/c:showVal", "0") == "0" and val(ser, "c:dLbls/c:showSerName", "0") == "0"
        assert not chart.has_legend or val(ser, "c:idx") in legend_gone
        at = [float(v.text) for v in ser.iterfind(qn("c:val") + "//" + qn("c:v"))]
        assert len(at) == 1 and low <= at[0] <= 0.99 * high                              # the axis is raised to hold it


def test_a_number_stands_over_the_figure_of_its_bar(tmp_path):
    slide, _, _ = _bars(tmp_path, numbered=True, mark=["2025", "2022"])
    chart = charts(slide)[0]
    at = {int(series_name(s)): float(next(s.iterfind(qn("c:val") + "//" + qn("c:v"))).text) for s in series_xml(chart) if NUMBER.fullmatch(series_name(s))}
    assert 9.1 * 1.05 < at[2] < 9.1 * 1.35 and 2.1 + 9.1 * 0.05 < at[1] < 2.1 + 9.1 * 0.3


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_the_numbers_beside_bars_that_lie_down(tmp_path, look):
    names, values = ["Leeds", "Hull", "York", "Genk"], [9.1, 2.0, 5.5, 3.3]
    slide, faults, _ = _bars(tmp_path, {"Loss": values}, names, numbered=True, look=look, mark=["York", "Leeds"], across=True)
    if look.get("paper"):                                                                # one exhibit is little for a whole sheet
        faults = [f for f in faults if "is empty" not in f]
    got, frame, chart = circles(slide), named(slide, "Chart")[0], charts(slide)[0]
    assert faults == [] and sorted(got) == [1, 2] and all(len(v) == 1 for v in got.values())
    x, y, w, h = pinned(chart)
    assert 0 <= x < x + w <= 1.001 and 0 <= y < y + h <= 1.001
    for n, j in ((1, 0), (2, 2)):                                                       # the first name stands on top
        assert got[n][0].my == pytest.approx(frame.y + frame.h * (y + h * (j + 0.5) / 4), abs=0.12)
        assert frame.x - 0.02 <= got[n][0].x and got[n][0].r <= frame.r + 0.02
    if not look.get("rtl"):
        top = float(chart.value_axis.maximum_scale)
        for n, v in ((1, 9.1), (2, 5.5)):
            assert got[n][0].x > frame.x + frame.w * (x + w * v / top) + 0.2             # past the bar and its figure
    assert any(sh.shape_type == 6 and sh.name == "Marks" for sh in slide.shapes)        # so that they can be moved as one


@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("mark", [["York", "Leeds"], [3, 1]], ids=["names", "numbers of the rows"])
def test_the_numbers_of_a_table_stand_in_a_narrow_first_column(tmp_path, mark, rtl):
    slide, faults, _ = _table(tmp_path, numbered=True, look={"rtl": rtl}, mark=mark)
    table, = tables(slide)
    assert faults == [] and [r[0] for r in cells(table)] == ["", "1", "", "2"] and [r[1:] for r in cells(table)] == SITES
    assert table.columns[0].width / 914400 < 0.6
    assert circles(slide) == {}


@pytest.mark.parametrize("kind", ["bars", "stack", "across", "line", "table"])
def test_the_figures_are_read_as_without_marks(tmp_path, kind):
    def read(**more):
        if kind == "table":
            slide = _table(tmp_path, **({"mark": ["Hull", "York"], **more} if more else {}))[0]
        elif kind == "line":
            slide = _line(tmp_path, LOSS, **({"mark": ["2024", "2025"], **more} if more else {}))[0]
        else:
            mark = [("2024", "Rent"), ("2022", "Energy")] if kind == "stack" else ["2024", "2022"]
            slide = _bars(tmp_path, MIX if kind == "stack" else LOSS, stacked=kind == "stack", across=kind == "across", **({"mark": mark, **more} if more else {}))[0]
        return items(_prs(slide))
    without = read()
    assert without and read(numbered=True) == without and read(numbered=False) == without


def test_one_mark_alone_has_no_number(tmp_path):
    """A single "1" has to be decoded and tells nothing that the colour does not."""
    for slide in (_bars(tmp_path, numbered=True, mark=["2025"])[0], _line(tmp_path, LOSS, numbered=True, mark=["2024"])[0], _table(tmp_path, numbered=True, mark=["Hull"])[0]):
        assert circles(slide) == {} and all(mark_points(c) == {} for c in charts(slide)) and all(cells(t) == SITES for t in tables(slide))


def test_marks_that_no_panel_names_have_no_number(tmp_path):
    for slide in (_bars(tmp_path, mark=["2025"])[0], _bars(tmp_path, mark=["2025"], across=True)[0], _line(tmp_path, LOSS, mark=["2024"])[0], _table(tmp_path, mark=["Hull"])[0]):
        assert circles(slide) == {} and all(mark_points(c) == {} for c in charts(slide))
        assert all(cells(t) == SITES for t in tables(slide)) and all("1" not in map(str, workbook(c)[0]) for c in charts(slide))


def test_two_exhibits_are_numbered_through_and_only_once(tmp_path):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(1, 1)
    p.bars(a, YEARS, LOSS, title="Loss of Leeds, EUR m", mark=["2025"])
    p.table(b, SITES, title="Cost, EUR m", mark=["Hull", "York"])
    explained(p)
    for name in ("a.pptx", "b.pptx"):                                                   # saved twice
        assert save(d, tmp_path / name)[0] == []
        slide = opened(tmp_path / name).slides[0]
        assert mark_points(charts(slide)[0]) == {1: [3]} and [r[0] for r in cells(tables(slide)[0])] == ["", "", "2", "3"]


# ------------------------------------------------------------------------------------------------------- what cannot be marked
@pytest.mark.parametrize("make", [
    lambda t: _bars(t, {"Loss": [2, 3, 4]}, ["Leeds", "Hull", "York"], mark=["Leds"]), lambda t: _line(t, {"Leeds": [1, 2, 3, 4], "Hull": [2, 3, 4, 5]}, mark=["Leds"]),
    lambda t: _table(t, mark=["Leds"]), lambda t: _bars(t, {"Leeds": [1, 2, 3, 4], "Hull": [2, 3, 4, 5]}, stacked=True, mark=[("2024", "Leds")])], ids=["bars", "line", "table", "stack"])
def test_a_name_that_is_not_there_is_a_fault_with_the_names_there_are(tmp_path, make):
    _, faults, _ = make(tmp_path)
    assert len(faults) == 1 and "Leds" in faults[0] and "Leeds" in faults[0] and "Hull" in faults[0], faults


@pytest.mark.parametrize("n,fine", [(5, True), (6, False)])
def test_six_marks_are_too_many(tmp_path, n, fine):
    names = ["Leeds", "Hull", "York", "Genk", "Bari", "Lyon", "Cork"]
    _, faults, _ = _bars(tmp_path, {"Loss": [2, 3, 4, 5, 6, 7, 8]}, names, mark=names[:n])
    assert (faults == []) == fine, faults
    assert fine or "five" in faults[0] or "5" in faults[0]


@pytest.mark.parametrize("part", [_bars, _line])
def test_a_mark_on_a_gap_is_a_fault(tmp_path, part):
    _, faults, _ = part(tmp_path, {"Loss": [2.1, None, 5.2, 9.1]}, mark=["2023"])
    assert len(faults) == 1 and "2023" in faults[0], faults
    slide, faults, _ = part(tmp_path, {"Loss": [2.1, None, 5.2, 9.1]}, numbered=True, mark=["2024", "2025"])          # beside a gap is fine
    assert faults == [] and mark_points(charts(slide)[0]) == {1: [2], 2: [3]} and workbook(charts(slide)[0])[2][1] is None


def test_marks_on_bars_below_zero(tmp_path):
    slide, faults, _ = _bars(tmp_path, {"Result": [-2.1, 3.4, -5.2, 9.1]}, numbered=True, mark=["2024", "2025"])
    chart = charts(slide)[0]
    assert faults == [] and mark_points(chart) == {1: [2], 2: [3]}
    assert [f for _, f in items(_prs(slide))] == ["-2.1", "3.4", "-5.2", "9.1"]
    assert chart.value_axis.minimum_scale is None or chart.value_axis.minimum_scale <= -5.2


# ---------------------------------------------------------------------------------------------- colours, limits, right to left
def _label_colours(prs, chart):
    """[(colour of the figures, of the bar they lie on)] of the series whose figures stand inside the bars."""
    colours, out = Colours(prs), []
    for ser in series_xml(chart):
        dl = ser.find(qn("c:dLbls"))
        if dl is not None and val(dl, "c:dLblPos") in ("ctr", "inEnd", "inBase") and val(dl, "c:showVal") == "1":
            solid, fill = dl.find(qn("c:txPr") + "//" + qn("a:solidFill")), ser.find(qn("c:spPr") + "/" + qn("a:solidFill"))
            out.append((colours.hex(solid), colours.hex(fill)))
    return out


@pytest.mark.parametrize("main", ["FFD400", "F4F6D8", "000000", "1F6F68", "7F9C97"])
def test_figures_inside_a_stack_can_be_read_in_any_brand_colour(tmp_path, main):
    slide, _, _ = _bars(tmp_path, MIX, look={"colors": {"main": main}}, stacked=True)
    pairs = _label_colours(_prs(slide), charts(slide)[0])
    assert len(pairs) == 3
    best = [max(contrast(fill, "FFFFFF"), contrast(fill, D.COLORS["ink"])) for _, fill in pairs]
    assert all(contrast(a, b) >= min(4.5, m) - 0.05 for (a, b), m in zip(pairs, best)), pairs


@pytest.mark.parametrize("main,thin", [("F4F6D8", True), ("FFFFFF", True), ("1F6F68", False), ("7F9C97", False)])
def test_a_bar_that_the_page_swallows_gets_a_thin_edge_of_its_own_colour(tmp_path, main, thin):
    """Never one of ink: a black line round a pale bar is the first thing the eye goes to."""
    slide, _, _ = _bars(tmp_path, look={"colors": {"main": main}})
    ser, = series_xml(charts(slide)[0])
    edges = [Colours(_prs(slide)).hex(x) for x in ser.findall(".//" + qn("c:spPr") + "/" + qn("a:ln") + "/" + qn("a:solidFill"))]
    assert bool(edges) == thin and all(contrast(e, "FFFFFF") < 4.5 for e in edges), edges


@pytest.mark.parametrize("part", ["bars", "line"])
def test_a_limit_is_a_dashed_line_in_ink(tmp_path, part):
    make = _bars if part == "bars" else _line
    slide, faults, _ = make(tmp_path, {"Loss": [2.1, 3.4, 5.2, 9.1], "Limit": [6, 6, 6, 6]})
    prs = _prs(slide)
    ser = next(s for s in series_xml(charts(slide)[0]) if "Limit" in series_name(s))
    line = ser.find(qn("c:spPr") + "/" + qn("a:ln"))
    assert faults == [] and val(line, "a:prstDash") in ("dash", "sysDash", "lgDash")
    assert Colours(prs).hex(line.find(qn("a:solidFill"))) == D.COLORS["ink"]


@pytest.mark.parametrize("rtl", [False, True])
def test_a_bridge_starts_at_the_side_where_one_reads_first(tmp_path, rtl):
    d = Deck(rtl=rtl)
    p = d.page("ضغط السعر على الأرباح أكثر من كل شيء آخر" if rtl else "Price took more from EBITDA than anything else", source="Accounts 2026")
    chart = p.bridge(p.body, [("Budget", 10.5), ("Price", -1.6), ("Cost", 0.8), ("Actual", 9.7)], title="EBITDA, EUR m")
    right(d, tmp_path / "br.pptx")
    assert chart.category_axis.reverse_order is rtl
    assert len(items(opened(tmp_path / "br.pptx"))) == 4


def test_that_a_picture_may_show_a_table_mirrored_is_said_once(tmp_path):
    def said(rtl, table):
        d = Deck(rtl=rtl)
        for i in range(2):
            p = d.page(f"يكلف موقع ليدز أقل من النصف في السنة {i + 1}", source="الحسابات 2026")
            a, b = p.body.cols(3, 2)
            if table:
                p.table(a, SITES, title="الكلفة، مليون يورو")
            else:
                p.bars(a, YEARS, LOSS, title="الخسارة، مليون يورو")
            p.bullets(b, "ارتفع الإيجار", "رحل عميلان", "بقيت الورديات")
        return [r for r in save(d, tmp_path / "m.pptx", every=True)[1] if "mirror" in r]
    assert len(said(True, True)) == 1
    assert " may " in said(True, True)[0]                                                # not known of the program that ships with the app
    assert said(False, True) == [] and said(True, False) == []


@pytest.mark.parametrize("panel", [True, False])
def test_a_chart_of_two_bars_with_a_panel_is_not_called_empty(tmp_path, panel):
    d = Deck()
    p = d.page("Leeds lost four times as much as Hull", source="Accounts 2026")
    a, b = p.body.cols(2, 1)
    p.bars(a, ["Leeds", "Hull"], {"Loss": [9.1, 2.2]}, title="Loss, EUR m")
    p.bullets(b, *WHY)
    if panel:                                                                            # as panel() leaves it, which the other half of the parts brings
        p.made.append(("panel", b, {"head": "", "words": list(WHY)}))
    remarks = save(d, tmp_path / "two.pptx")[1]
    assert any("leave the chart out" in r for r in remarks) != panel, remarks


# ----------------------------------------------------------------------------------------------------------- whole pages
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_results_presentation_raises_nothing(tmp_path, look):
    ar, sheet = look.get("rtl"), look.get("paper")

    def w(en, arabic):
        return arabic if ar else en
    d = Deck(**look)
    p = d.page(w("Revenue grew in every quarter, and the third brought the most", "نمت الإيرادات في كل ربع وكان الثالث الأقوى"), source=w("Accounts, December 2026", "الحسابات، ديسمبر 2026"))
    a, b = p.body.cols(3, 2)
    p.bars(a, ["Q1", "Q2", "Q3", "Q4"], {w("Budget", "الموازنة"): [20, 21, 22, 23], w("Actual", "الفعلي"): [21, 22.5, 26, 26.4]}, title=w("Revenue, EUR m", "الإيراد، مليون يورو"), mark=[("Q1", w("Actual", "الفعلي")), ("Q3", w("Actual", "الفعلي"))])
    p.bullets(b, w("A new customer started in July", "بدأ عميل جديد في يوليو"), w("Prices rose in the same month", "ارتفعت الأسعار في الشهر نفسه"), w("One hall was let to a neighbour", "أُجّرت قاعة لأحد الجيران"), head=w("What drove it", "ما الذي دفعها"))
    explained(p)
    p = d.page(w("Price took more from EBITDA than cost gave back", "أخذ السعر من الأرباح أكثر مما أعادته الكلفة"), source=w("Accounts, December 2026", "الحسابات، ديسمبر 2026"))
    p.bridge(p.body, [(w("Budget", "الموازنة"), 10.5), (w("Price", "السعر"), -1.6), (w("Cost", "الكلفة"), 0.8), (w("Actual", "الفعلي"), 9.7)], title=w("EBITDA, EUR m", "الأرباح، مليون يورو"))
    p = d.page(w("Leeds is the only site that costs more than it did", "ليدز هو الموقع الوحيد الذي ارتفعت كلفته"), source=w("Accounts, December 2026", "الحسابات، ديسمبر 2026"))
    a, b = p.body.rows(1, 1) if sheet else p.body.cols(1, 1)
    p.table(a, [[w("Site", "الموقع"), "2025", "2026"], [w("Leeds", "ليدز"), "3.1", "3.9"], [w("Hull", "هال"), "4.5", "4.2"], [w("York", "يورك"), "5.9", "5.3"], [w("Genk", "جنك"), "2.8", "2.6"]],
            title=w("Cost by site, EUR m", "الكلفة حسب الموقع، مليون يورو"), mark=[w("Leeds", "ليدز")])
    p.line(b, YEARS, {w("Others", "الأخرى"): [14.1, 13.8, 13.2, 12.1], w("Leeds", "ليدز"): [2.6, 2.8, 3.1, 3.9]}, title=w("Cost over the years, EUR m", "الكلفة عبر السنوات، مليون يورو"), mark=[("2025", w("Leeds", "ليدز"))])
    faults, remarks = save(d, tmp_path / "r.pptx")
    if sheet:                                                                            # one exhibit is little for a whole sheet
        faults, remarks = ([x for x in said if "empty" not in x and "fills only" not in x] for said in (faults, remarks))
    assert (faults, remarks) == ([], []), (faults, remarks)
    prs = opened(tmp_path / "r.pptx")
    assert off_the_page(prs) == [] and faint(prs) == [] and marked_columns(prs.slides[0]) == {1: [0], 2: [2]}
    assert not any(crossing(x, y) for sl in prs.slides for i, x in enumerate(shapes(sl)) for y in shapes(sl)[i + 1:] if x.text and y.name == "Chart")
    assert sum(len(real_series(c)) for sl in prs.slides for c in charts(sl)) >= 5
    drawn_right(tmp_path, "r.pptx")
