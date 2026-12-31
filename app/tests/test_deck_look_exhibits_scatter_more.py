"""More of the points on two measures: other inputs that would break the same way, and right ones that must raise nothing."""
import pytest
from pptx.oxml.ns import qn

from deck_look import (NUMBER, charts, circles, drawn_right, faint, items, named, off_the_page, opened, pinned, right, save, series_name,
                       series_xml, shapes, val, words_over_words, workbook)
from test_deck_look_exhibits_scatter import CORNERS, SITES, _apart, _cloud, _full, _points, _prs, _scatter
from deck import Deck

LOOKS = [{}, {"rtl": True}, {"paper": "A4"}, {"colors": {"main": "F2C100"}}, {"colors": {"main": "0B1F3A"}}]
LOOK_IDS = ["left to right", "right to left", "A4", "yellow", "near black"]


def _hard_to_read(prs, look):
    """Without the headings of the parts, which have the first colour of the house in every exhibit."""
    return [x for x in faint(prs) if "colors" not in look or x[1] not in ("Saving by ease", "Score, 1 to 10", "What it means")]


# --------------------------------------------------------------------------------------------------------------- scatter
@pytest.mark.parametrize("look", LOOKS, ids=LOOK_IDS)
@pytest.mark.parametrize("size", [False, True], ids=["dots", "sizes"])
def test_a_two_by_two_with_marks_in_every_look(tmp_path, look, size):
    points = {n: (*v, 5 + 3 * i) if size else v for i, (n, v) in enumerate(SITES.items())}
    slide, faults, _ = _scatter(tmp_path, points, numbered=True, look=look, mark=["Hull", "York"], corners=CORNERS)
    prs = _prs(slide)
    assert faults == [] and _hard_to_read(prs, look) == [] and off_the_page(prs) == [] and words_over_words(slide) == []
    got = items(prs)
    assert len(got) == 2 * len(SITES) and got.count(("Leeds, Saving, EUR m", "0.6")) == 1
    numbers = {int(series_name(s)) for s in series_xml(charts(slide)[0]) if NUMBER.fullmatch(series_name(s))} | set(circles(slide))
    assert numbers == {1, 2}


@pytest.mark.parametrize("words,ends", [("Risk, 1 to 5", (1, 5)), ("Balance, \u221210 to 10", (-10, 10)), ("Share, 0\u2013100 %", (0, 100)), ("Nutzen, 0 bis 10", (0, 10)), ("سهولة، ٠ إلى ١٠", (0, 10))])
def test_the_name_of_an_axis_sets_its_ends(tmp_path, words, ends):
    d = Deck()
    p = d.page("Hull and York are easy to move", source="Site visits, May 2026")
    p.scatter(p.body, {"Leeds": (2, 3), "Hull": (3, 1), "York": (4, 2), "Genk": (4.5, 4)}, title="Saving by ease", x=words, y="Saving, EUR m")
    faults, remarks = save(d, tmp_path / "e.pptx")
    axis = next(a for a in charts(opened(tmp_path / "e.pptx").slides[0])[0]._chartSpace.iter(qn("c:valAx")) if val(a, "c:axPos") == "b")
    assert _full(faults) == [] and (float(val(axis, "c:scaling/c:min")), float(val(axis, "c:scaling/c:max"))) == ends


def test_a_point_outside_the_ends_its_axis_names_is_shown_and_remarked_on(tmp_path):
    slide, faults, remarks = _scatter(tmp_path, {**SITES, "Metz": (11, 2)}, wide=True)
    frame = named(slide, "Chart")[0]
    assert faults == [] and len([r for r in remarks if "Metz" in r and "11" in r]) == 1 and all(frame.x <= p[1] <= frame.r for p in _points(slide))


@pytest.mark.parametrize("x", ["Growth 2024 to 2026, %", "Average of 2 to 3 years, EUR m", "Ease (1-5) and speed (0-9)"])
def test_other_figures_in_the_name_of_an_axis_do_no_harm(tmp_path, x):
    d = Deck()
    p = d.page("Hull and York are easy to move", source="Site visits, May 2026")
    p.scatter(p.body, {"Leeds": (3, 3), "Hull": (7, 1), "York": (12, 2), "Genk": (9, 4)}, title="Saving", x=x, y="Saving, EUR m")
    faults, _ = save(d, tmp_path / "o.pptx")
    slide = opened(tmp_path / "o.pptx").slides[0]
    frame = named(slide, "Chart")[0]
    assert _full(faults) == [] and all(frame.x <= p[1] <= frame.r for p in _points(slide)) and _points(slide)[2][1] - _points(slide)[0][1] > 0.2 * frame.w


@pytest.mark.parametrize("points", [{f"S{i}": (5, i + 1) for i in range(5)}, {f"S{i}": (i * 1e6, 3e6 + i) for i in range(5)}, {f"S{i}": (i * 1e-4, 0) for i in range(5)}, {f"S{i}": (-i - 1, -40 * i) for i in range(5)}],
                         ids=["one line", "millions", "tiny", "all below zero"])
@pytest.mark.parametrize("corners", [(), CORNERS], ids=["", "corners"])
def test_points_of_any_size_stand_on_the_chart(tmp_path, points, corners):
    d = Deck()
    p = d.page("Two sites stand apart from the others", source="Site visits, May 2026")
    p.scatter(p.body, points, title="Cost and distance", x="Distance, km", y="Cost, EUR", corners=corners)
    faults, _ = save(d, tmp_path / "z.pptx")
    slide = opened(tmp_path / "z.pptx").slides[0]
    frame = named(slide, "Chart")[0]
    assert _full(faults) == [] and all(frame.x <= x <= frame.r and frame.y <= y <= frame.b for _, x, y, *_ in _points(slide)) and _apart(slide) == []


@pytest.mark.parametrize("look", LOOKS[:3], ids=LOOK_IDS[:3])
@pytest.mark.parametrize("x", ["Ease, 0 to 10", "How easily each site can be moved to the new building in the first half of next year, as seen by the people who work there, 0 to 10"], ids=["one line", "two lines"])
def test_the_drawn_chart_keeps_the_height_of_its_plot(tmp_path, look, x):
    """The name of the lower axis hung over the edge of the chart by 0.09 in. LibreOffice then drew the whole chart lower than it is, and the points stood off the lines behind it."""
    import subprocess

    from PIL import Image
    d = Deck(**look)
    p = d.page("Hull and York save most and are easy to move", source="Site visits, May 2026")
    p.scatter(p.body.cols(1, 1)[0] if len(x) > 20 and not look.get("paper") else p.body, SITES, title="Saving by ease", x=x, y="Saving, EUR m", corners=CORNERS)
    save(d, tmp_path / "h.pptx")
    slide = opened(tmp_path / "h.pptx").slides[0]
    subprocess.run(["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "pdf", "--outdir", str(tmp_path), str(tmp_path / "h.pptx")], check=True, capture_output=True, timeout=80)
    subprocess.run(["pdftoppm", "-r", "200", "-png", "-singlefile", str(tmp_path / "h.pdf"), str(tmp_path / "h")], check=True, timeout=40)
    im, frame = Image.open(tmp_path / "h.png").convert("L"), named(slide, "Chart")[0]
    px, py, pw, ph = pinned(charts(slide)[0])
    across = [int(200 * (frame.x + frame.w * (px + pw * at))) for at in (0.03, 0.47, 0.53, 0.97)]
    drawn = [y / 200 for y in range(int(200 * frame.y), int(200 * frame.b)) if all(im.getpixel((c, y)) < 215 for c in across)]
    want = frame.y + frame.h * (py + ph)
    assert drawn and abs(max(drawn) - want) < 0.03, (max(drawn, default=0), want)


def test_marked_points_at_one_place_show_both_numbers(tmp_path):
    slide, faults, _ = _scatter(tmp_path, {**SITES, "Metz": (7, 4.1), "Gent": (7.05, 4.1)}, numbered=True, wide=True, mark=["Hull", "Metz", "Gent"])
    chart = charts(slide)[0]
    at = [tuple(float(next(s.iterfind(qn(k) + "//" + qn("c:v"))).text) for k in ("c:xVal", "c:yVal")) for s in series_xml(chart) if NUMBER.fullmatch(series_name(s))]
    assert faults == [] and len(at) == 3
    frame = named(slide, "Chart")[0]
    assert all(((a[0] - b[0]) / 10 * frame.w) ** 2 + ((a[1] - b[1]) / 5 * frame.h) ** 2 > 0.15 ** 2 for i, a in enumerate(at) for b in at[i + 1:])
    assert len(items(_prs(slide))) == 2 * 8


def test_a_scatter_saved_twice_has_everything_once(tmp_path):
    d = Deck()
    p = d.page("Hull and York save most and are easy to move", source="Site visits, May 2026")
    p.scatter(p.body, SITES, title="Saving by ease", x="Ease, 0 to 10", y="Saving, EUR m", mark=["Hull"], corners=CORNERS)
    first = save(d, tmp_path / "1.pptx")
    assert save(d, tmp_path / "2.pptx") == first
    slide = opened(tmp_path / "2.pptx").slides[0]
    assert [s.text for s in shapes(slide) if s.text in CORNERS] == CORNERS and len(items(_prs(slide))) == 2 * len(SITES)
    assert all(len(list(s.iter(qn("c:dLbl")))) <= 1 for s in series_xml(charts(slide)[0]))


def test_the_sheet_of_the_chart_holds_every_point(tmp_path):
    slide, _, _ = _scatter(tmp_path, numbered=True, mark=["Hull", "York"])
    held = {c for row in workbook(charts(slide)[0]) for c in row}
    assert {*SITES, *(v for p in SITES.values() for v in p)} <= held


@pytest.mark.parametrize("corners", [["A place for everything we have not decided on yet", "Now", "Leave", "Refit"], ["Unternehmensnachfolge", "Betriebsuebernahme", "Standortschliessung", "Umbau"], ["", "Now", "", ""]],
                         ids=["a sentence", "long words", "one name"])
def test_long_and_missing_names_of_corners_stay_in_their_quarter(tmp_path, corners):
    slide, faults, _ = _scatter(tmp_path, corners=corners, mark=["Hull"])
    assert faults == [] and words_over_words(slide) == [] and off_the_page(_prs(slide)) == []
    assert {s.text for s in shapes(slide)} >= {c for c in corners if c}


def test_names_that_find_no_room_are_named_in_a_remark(tmp_path):
    long = {f"The distribution centre and its yard on the northern ring road {x}": (5 + i / 50, 2) for i, x in enumerate("ABCDEF")}
    slide, _, remarks = _scatter(tmp_path, long)
    assert _apart(slide) == [] and len([r for r in remarks if "no room for the name" in r]) == 1


def test_an_axis_without_a_name_and_a_size_without_a_word_are_told(tmp_path):
    d = Deck()
    p = d.page("Hull and York save most and are easy to move", source="Site visits, May 2026")
    p.scatter(p.body, {n: (*v, 4) for n, v in SITES.items()}, title="Saving by ease", y="Saving, EUR m")
    faults, remarks = save(d, tmp_path / "n.pptx")
    assert len([f for f in _full(faults) if 'give x="' in f]) == 1 and len([r for r in remarks if "size of the dots" in r]) == 1


# ------------------------------------------------------------------------------------------------------------- whole pages
@pytest.mark.parametrize("look", [{}, {"rtl": True}], ids=["ltr", "rtl"])
def test_bubbles_and_a_cloud_are_drawn_without_a_finding(tmp_path, look):
    d = Deck(**look)
    p = d.page("Hull and York save most and have the most orders", source="Site visits, May 2026")
    p.scatter(p.body, {n: (*v, 5 + 3 * i) for i, (n, v) in enumerate(SITES.items())}, title="Saving by ease; size: orders a year", x="Ease, 0 to 10", y="Saving, EUR m", mark=["Hull", "York"], corners=CORNERS)
    p = d.page("Two of thirty sites carry the saving", source="Site visits, May 2026")
    p.scatter(p.body, _cloud(30), title="Saving by ease", x="Ease, 0 to 10", y="Saving, EUR m", mark=["S07", "S11"])
    p = d.page("Leeds and Hull hold their cost through the year", source="Accounts, 2026")
    p.table(p.body, [["Site", *[f"M{i}" for i in range(1, 15)]], *[[f"Site {n}", *[f"{14005 + 13 * i * n:,}" for i in range(14)]] for n in range(1, 9)]], title="Cost by month, EUR")
    right(d, tmp_path / "b.pptx")
    prs = opened(tmp_path / "b.pptx")
    assert off_the_page(prs) == [] and faint(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    drawn_right(tmp_path, "b.pptx")
