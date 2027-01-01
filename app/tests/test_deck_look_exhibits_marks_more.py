"""More marks, bars and tables of the kinds that broke, and right ones that must raise nothing."""
import re

import pytest

from deck_look import IDS, SIDES, cells, charts, circles, crossing, drawn_right, explained, items, mark_points, marked_columns, named, off_the_page, opened, plain, save, shapes, tables, workbook
import deck as D
from deck import Deck

YEARS = ["2022", "2023", "2024", "2025"]
AR = ["القاهرة", "الجيزة", "أسوان"]
WHY = ("**The rent** doubled when the lease was renewed", "**Two customers** moved to the port", "**Night shifts** stay until June")


def _page(tmp_path, draw, numbered=True, look=None):
    d = Deck(**(look or {}))
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    a, b = p.body.cols(3, 2)
    draw(p, a)
    p.bullets(b, *WHY, head="Why")
    explained(p, numbered)
    faults, remarks = save(d, tmp_path / "m.pptx")
    return opened(tmp_path / "m.pptx"), [f for f in faults if "is empty" not in f], remarks


def _axis(chart):
    return chart.value_axis.minimum_scale, chart.value_axis.maximum_scale


# ------------------------------------------------------------------------------------------------ names that are not there
@pytest.mark.parametrize("draw,wrong,known", [
    (lambda p, a: p.bars(a, AR, {"الخسارة": [1, 2, 3]}, title="الخسارة", mark=["الجيزه القديمة"]), "الجيزه القديمة", "الجيزة"),
    (lambda p, a: p.bars(a, YEARS, {"Rent": [1, 2, 3, 4], "Staff": [2, 2, 3, 3]}, title="Cost", stacked=True, mark=[("Rents", "2024")]), "Rents, 2024", "Staff"),
    (lambda p, a: p.line(a, YEARS, {"Hull": [1, 2, 3, 4], "York": [2, 2, 3, 3]}, title="Loss", mark=[2031]), "2031", "2025"),
    (lambda p, a: p.table(a, [["Site", "Cost"], ["Leeds", "4"], ["Hull", "5"]], mark=[7]), "7", "Hull"),
    (lambda p, a: p.table(a, [["Site", "Cost"], ["Leeds", "4"], ["Hull", "5"]], mark=[-1]), "-1", "Hull")],
    ids=["arabic", "a pair", "a year", "a row too far", "a row before the first"])
def test_a_mark_that_means_nothing_is_one_fault_and_the_page_is_still_made(tmp_path, draw, wrong, known):
    _, faults, _ = _page(tmp_path, draw)
    assert len(faults) == 1 and wrong in faults[0] and known in faults[0], faults


@pytest.mark.parametrize("mark,at", [(["leeds "], 0), (["**Leeds**"], 0), ("Hull", 1), (1, 1), (["Triage"], 2)], ids=["typed in a hurry", "bold", "no list", "its place", "its first line"])
def test_a_mark_that_is_clear_is_taken(tmp_path, mark, at):
    d = Deck()
    p = d.page("Leeds lost more in each of the last four years", source="Accounts 2026")
    p.bars(p.body, ["Leeds", "Hull", "Triage\n12% last year"], {"Loss": [3, 4, 5]}, title="Loss, EUR m", mark=mark)
    assert [m[3] for m in p.marks] == [(at, None)] and save(d, tmp_path / "m.pptx") == ([], [])


@pytest.mark.parametrize("mark,at", [("Price free", 3), ("paid", 5), ("EBITDA", None), ("Pri", None), ("EBITDA 20", None)])
def test_a_mark_by_the_first_words_of_one_row_is_taken(tmp_path, mark, at):
    """Scripts written before marks had numbers say "Price free" for "Price free of debt". Words that begin two rows, or half a word, name none."""
    d = Deck()
    p = d.page("The price for the owners falls by EUR 10m", source="Accounts 2026")
    p.table(p.body, [["EUR m", "2025", "2026"], ["EBITDA 2024", "6.7", "5.5"], ["EBITDA 2025", "6.1", "5.0"], ["Price free of debt", "58.0", "47.6"], ["Net debt", "10.2", "10.2"],
                     ["Paid to the owners", "47.8", "37.4"]], mark=[mark])
    faults, _ = save(d, tmp_path / "m.pptx")
    rows = tables(opened(tmp_path / "m.pptx").slides[0])[0].rows
    assert [i for i, r in enumerate(rows) if i and r.cells[1].text_frame.paragraphs[0].runs[0].font.bold] == ([at] if at else [])
    assert not faults if at else len(faults) == 1 and "no such row" in faults[0], faults


def test_the_same_mark_twice_is_one_mark_and_a_pair_goes_both_ways(tmp_path):
    prs, faults, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Rent": [1, 2, 3, 4], "Staff": [2, 2, 3, 3]}, title="Cost, EUR m", stacked=True,
                                                         mark=[("2024", "Rent"), ("Rent", "2024"), ("Staff", "2023")]))
    assert faults == [] and marked_columns(prs.slides[0]) == {1: [1], 2: [2]}


# ------------------------------------------------------------------------------------------------------------------ gaps
@pytest.mark.parametrize("draw", [
    lambda p, a: p.bars(a, YEARS, {"Rent": [1, None, 3, 4], "Staff": [2, 2, 3, 3]}, title="Cost", stacked=True, mark=[("2023", "Rent")]),
    lambda p, a: p.bars(a, YEARS, {"Rent": [1, None, 3, 4], "Staff": [2, None, 3, 3]}, title="Cost", mark=["2023"]),
    lambda p, a: p.line(a, YEARS, {"Hull": [1, None, 3, 4], "York": [2, 2, 3, 3]}, title="Loss", mark=[("Hull", "2023")])], ids=["a part", "a whole group", "a point"])
def test_a_mark_on_a_gap_of_any_kind_is_a_fault(tmp_path, draw):
    prs, faults, _ = _page(tmp_path, draw)
    assert len(faults) == 1 and "2023" in faults[0] and "no figure" in faults[0], faults
    assert mark_points(charts(prs.slides[0])[0]) == {}


def test_a_mark_beside_a_gap_and_on_a_zero_is_right(tmp_path):
    prs, faults, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Loss": [1, None, 0, 4]}, title="Loss, EUR m", mark=["2024", "2025"]))
    assert faults == [] and mark_points(charts(prs.slides[0])[0]) == {1: [2], 2: [3]}


# --------------------------------------------------------------------------------------------- where the numbers stand
@pytest.mark.parametrize("draw", [
    lambda p, a: p.bars(a, YEARS, {"Result": [-2.0, -3.5, -1.0, -6.0]}, title="Result, EUR m", mark=["2025", "2022"]),
    lambda p, a: p.bars(a, YEARS, {"Rent": [3, 4, 5, 6], "Staff": [5, 5, 6, 6]}, title="Cost, EUR m", stacked=True, mark=[("2025", "Rent"), ("2025", "Staff"), "2022"]),
    lambda p, a: p.bars(a, YEARS, {"Loss": [2, 3, 4, 5], "Limit": [9] * 4}, title="Loss, EUR m", mark=["2024", "2025"]),
    lambda p, a: p.line(a, YEARS, {"Hull": [1, 9, 1, 9], "York": [9, 1, 9, 1]}, title="Loss, EUR m", mark=[("Hull", "2023"), ("York", "2023")]),
    lambda p, a: p.line(a, YEARS, {"Hull": [-4, -9, -3, -1]}, title="Result, EUR m", mark=["2023", "2024"])],
    ids=["all below zero", "two in one column", "a limit above the bars", "steep lines", "a line below zero"])
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_numbers_have_room_on_the_axis_and_none_lies_on_another(tmp_path, draw, look):
    prs, faults, _ = _page(tmp_path, draw, look=look)
    chart = charts(prs.slides[0])[0]
    low, high = _axis(chart)
    at = {}
    for s in chart._chartSpace.iter(D.qn("c:ser")):
        name = s.find(D.qn("c:tx")).find(".//" + D.qn("c:v")).text
        if re.fullmatch("[1-9]", name):
            pt = s.find(D.qn("c:val")).find(".//" + D.qn("c:pt"))
            at[int(name)] = int(pt.get("idx")), float(pt.find(D.qn("c:v")).text)
    assert faults == [] and at and off_the_page(prs) == []
    assert all(low < v < high for _, v in at.values()), (low, high, at)
    same = [(a, b) for a in at.values() for b in at.values() if a is not b and a[0] == b[0] and abs(a[1] - b[1]) < 0.05 * (high - low)]
    assert same == []
    book = workbook(chart)
    assert set(map(str, at)) <= {str(c) for row in book for c in row}, book


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_circles_beside_bars_with_long_names_and_many_rows_stay_apart(tmp_path, look):
    names = ["Hull and the port of Goole", "Leeds", "York and its three depots", "Genk", "Bari", "Lyon", "Turin", "Ghent", "Porto"]
    prs, faults, _ = _page(tmp_path, lambda p, a: p.bars(a, names, {"Loss": [9, 8, 7, 6, 5, 4, -3, 2, 1]}, title="Loss, EUR m", across=True,
                                                         mark=names[:3] + ["Turin", "Porto"]), look=look)
    got, frame = circles(prs.slides[0]), named(prs.slides[0], "Chart")[0]
    assert faults == [] and sorted(got) == [1, 2, 3, 4, 5]
    dots = [got[n][0] for n in sorted(got)]
    assert not any(crossing(a, b) for i, a in enumerate(dots) for b in dots[i + 1:])
    assert all(frame.x <= s.x and s.r <= frame.r + 0.02 and frame.y <= s.y and s.b <= frame.b + 0.02 for s in dots)


# ---------------------------------------------------------------------------------------------------------------- tables
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_a_marked_row_that_breaks_over_two_lines_still_fits(tmp_path, look):
    rows = [["Site", "What went wrong there last year", "Cost"], ["Leeds", "The lease was renewed at twice the rent and two customers left for the port", "4.5"],
            ["Hull", "Night shifts", "3.5"], ["York", "Nothing of note, and still the energy bill grew by a third", "5.5"]]
    prs, faults, _ = _page(tmp_path, lambda p, a: p.table(a, rows, title="Cost, EUR m", mark=["Leeds", "York"]), look=look)
    table = tables(prs.slides[0])[0]
    assert faults == [] and [r[0] for r in cells(table)] == ["", "1", "", "2"]
    assert abs(sum(c.width for c in table.columns) / 914400 - next(s for s in shapes(prs.slides[0]) if s.name.startswith("Table")).w) < 0.02
    assert [r[1:] for r in cells(table)] == [[plain(c) for c in r] for r in rows]


@pytest.mark.parametrize("more", [{"widths": [3, 1]}, {"total": True}], ids=["shares given", "a total"])
def test_a_table_with_marks_keeps_its_widths_and_its_total(tmp_path, more):
    rows = [["Site", "Cost"], ["Leeds", "4"], ["Hull", "5"], ["Total", "9"]]
    prs, faults, _ = _page(tmp_path, lambda p, a: p.table(a, rows, title="Cost, EUR m", mark=["Leeds", "Hull"], **more))
    table = tables(prs.slides[0])[0]
    assert faults == [] and [r[0] for r in cells(table)] == ["", "1", "2", ""]
    if "widths" in more:
        assert 2.9 < table.columns[1].width / table.columns[2].width < 3.1


# ----------------------------------------------------------------------------------------------------------- right decks
@pytest.mark.parametrize("draw", [
    lambda p, a: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m"),
    lambda p, a: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m", stacked=True, mark=["2025"]),
    lambda p, a: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m", mark=[]),
    lambda p, a: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1], "Limit": [5] * 4}, title="Loss, EUR m", mark=["Loss"]),
    lambda p, a: p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1]}, title="Loss, EUR m", mark=["2022", "2023", "2024", "2025"]),
    lambda p, a: p.line(a, YEARS, {"Hull": [1, 2, 3, 4], "York": [2, 2, 3, 3], "Leeds": [5, 5, 6, 7]}, title="Loss, EUR m", mark=["Hull"])],
    ids=["no marks", "a stack of one", "an empty list", "a whole series", "every bar", "a whole line"])
def test_right_charts_raise_nothing(tmp_path, draw):
    prs, faults, remarks = _page(tmp_path, draw)
    assert (faults, remarks) == ([], [])
    want = {"2.1", "9.1"} if "Loss" in {x[0] for x in items(prs)} or any("2.1" in f for _, f in items(prs)) else {"7"}
    assert want <= {f.removesuffix(".0") for _, f in items(prs)}, items(prs)


@pytest.mark.parametrize("colors", [{"main": "FFD400"}, {"main": "F4F6D8", "dark": "0A2540"}, {"main": "000000"}, {"main": "7A1FA2", "muted": "EEEEEE"}],
                         ids=["yellow", "near white", "black", "pale grey"])
def test_the_house_colours_go_through_every_exhibit(tmp_path, colors):
    d = Deck(colors=colors)
    names = ["Leeds", "Hull", "York", "Genk"]
    said = ["Leeds lost more in each year", "Rent grew fastest of the three", "Leeds is the dearest of the four", "Hull caught up with York"]
    for i, t in enumerate(said):
        p = d.page(t, source="Accounts 2026")
        a, b = p.body.cols(2, 1) if i % 2 else p.body.cols(2, 1)[:]
        if i == 0:
            p.bars(a, YEARS, {"Loss": [2.1, 3.4, 5.2, 9.1], "Limit": [6] * 4}, title="Loss, EUR m", mark=["2025"])
        elif i == 1:
            p.bars(a, YEARS, {"Rent": [3, 4, 5, 6], "Staff": [5, 5, 6, 6], "Energy": [4, 2, 2, 2]}, title="Cost, EUR m", stacked=True, mark=[("2025", "Rent")])
        elif i == 2:
            p.table(a, [["Site", "Cost"], *([n, str(c)] for n, c in zip(names, (9, 5, 4, 3)))], title="Cost, EUR m", mark=["Leeds"])
        else:
            p.line(a, YEARS, {"York": [5, 5, 5, 5.5], "Hull": [2, 3, 4, 5]}, title="Volume, k t", mark=[("Hull", "2025")])
        p.bullets(b, *WHY, head="Why")
        explained(p)
    faults, _ = save(d, tmp_path / "h.pptx")
    assert faults == [] and off_the_page(opened(tmp_path / "h.pptx")) == []
    drawn_right(tmp_path, "h.pptx")


def test_highlight_of_an_old_script_is_brought_out_and_has_no_number(tmp_path):
    def draw(p, a):
        left, low = a.rows(1, 1)
        p.bars(left, YEARS, {"Loss": [2, 3, 5, 9]}, title="Loss, EUR m", highlight=["2024"])
        p.bars(low, YEARS, {"Cost": [4, 5, 6, 7]}, title="Cost, EUR m", mark=["2024", "2025"])
    prs, faults, _ = _page(tmp_path, draw)
    assert faults == [] and [mark_points(c) for c in charts(prs.slides[0])] == [{}, {1: [2], 2: [3]}]


def test_a_limit_near_the_tops_does_not_run_through_a_figure(tmp_path):
    prs, faults, _ = _page(tmp_path, lambda p, a: p.bars(a, YEARS, {"Loss": [2, 5.8, 5.9, 9], "Limit": [6] * 4}, title="Loss, EUR m"), numbered=False)
    ser = next(charts(prs.slides[0])[0]._chartSpace.iter(D.qn("c:ser")))
    inside = {int(x.find(D.qn("c:idx")).get("val")) for x in ser.iter(D.qn("c:dLbl")) if x.find(D.qn("c:dLblPos")) is not None and x.find(D.qn("c:dLblPos")).get("val") == "inEnd"}
    assert faults == [] and inside == {1, 2}
