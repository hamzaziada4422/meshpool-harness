"""Points on two measures, with four named corners when it is a two-by-two; options scored by weight; and tables so wide that
their figures no longer fit."""
import re

import pytest
from pptx.oxml.ns import qn

from deck_look import (IDS, NUMBER, SIDES, Colours, cells, charts, circles, crossing, drawn_right, explained, faint, items, named, off_the_page, opened, pinned,
                       plain, right, save, series_name, series_xml, shapes, tables, val, words_over_words)
import deck as D
from deck import Deck

SITES = {"Leeds": (3, 0.6), "Hull": (7, 4.1), "York": (8, 3.2), "Genk": (2, 3.0), "Bari": (6, 1.4), "Lyon": (4, 1.9)}
X, Y = "Ease, 0 to 10", "Saving, EUR m"
CORNERS = ["Later", "Now", "Leave", "Refit"]
WHY = ("**Hull** has room for the stock of two sites", "**York** can start in spring", "**Genk** waits for its permit")


def _full(said):
    return [f for f in said if "empty" not in f and "fills only" not in f]


def _scatter(tmp_path, points=SITES, numbered=False, look=None, figures=None, wide=False, **more):
    d = Deck(**(look or {}))
    if figures:
        d.figures(figures)
    p = d.page("Hull and York save most and are easy to move", source="Site visits, May 2026")
    a, b = (p.body, None) if wide else p.body.rows(2, 1) if (look or {}).get("paper") else p.body.cols(2, 1)
    p.scatter(a, points, title="Saving by ease", x=X, y=Y, **more)
    if b:
        p.bullets(b, *WHY, head="What it means")
    explained(p, numbered)
    faults, remarks = save(d, tmp_path / "s.pptx")
    slide = opened(tmp_path / "s.pptx").slides[0]
    slide.made = p.made
    return slide, _full(faults), _full(remarks)


def _prs(slide):
    return slide.part.package.presentation_part.presentation


def _points(slide):
    """[(name, x, y, colour of the dot, place of its name or "", the box of the name)] in inches, by the pinned plot area."""
    chart, frame, colours, out = charts(slide)[0], named(slide, "Chart")[0], Colours(_prs(slide)), []
    px, py, pw, ph = pinned(chart)
    axes = {val(a, "c:axPos"): (float(val(a, "c:scaling/c:min")), float(val(a, "c:scaling/c:max"))) for a in chart._chartSpace.iter(qn("c:valAx"))}
    (x0, x1), (y0, y1) = next(v for k, v in axes.items() if k in "bt"), next(v for k, v in axes.items() if k in "lr")
    for ser in series_xml(chart):
        if NUMBER.fullmatch(series_name(ser)):
            continue
        x, y = (float(next(ser.iterfind(qn(k) + "//" + qn("c:v"))).text) for k in ("c:xVal", "c:yVal"))
        at = frame.x + frame.w * (px + pw * (x - x0) / (x1 - x0)), frame.y + frame.h * (py + ph * (1 - (y - y0) / (y1 - y0)))
        solid = ser.find(qn("c:marker") + "/" + qn("c:spPr") + "/" + qn("a:solidFill"))
        solid = solid if solid is not None else ser.find(qn("c:spPr") + "/" + qn("a:solidFill"))
        shown = [e for e in [*ser.iter(qn("c:dLbl")), *ser.iterfind(qn("c:dLbls"))] if val(e, "c:showSerName") == "1" and val(e, "c:delete") != "1"]
        pos, box = val(shown[0], "c:dLblPos", "r") if shown else "", None
        if shown:
            size = next((int(r.get("sz")) / 100 for r in shown[0].iter(qn("a:defRPr"), qn("a:rPr")) if r.get("sz")), 12)
            w, h = D._wide(plain(series_name(ser)), size), size * 1.2 / 72
            left = {"r": at[0] + 0.1, "l": at[0] - 0.1 - w}.get(pos, at[0] - w / 2)
            top = {"t": at[1] - 0.1 - h, "b": at[1] + 0.1}.get(pos, at[1] - h / 2)
            box = type(frame)(x=left, y=top, r=left + w, b=top + h, text=plain(series_name(ser)))
        out.append((plain(series_name(ser)), *at, colours.hex(solid) if solid is not None else None, pos, box))
    return out


# --------------------------------------------------------------------------------------------------------------- scatter
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_each_point_has_its_name_and_the_axes_say_what_they_measure(tmp_path, look):
    slide, faults, remarks = _scatter(tmp_path, look=look)
    chart, = charts(slide)
    assert (faults, remarks) == ([], [])
    assert [plain(series_name(s)) for s in series_xml(chart)] == list(SITES) and not chart.has_legend
    titles = {"".join(t.text or "" for t in a.find(qn("c:title")).iter(qn("a:t"))) for a in chart._chartSpace.iter(qn("c:valAx"))}
    assert titles == {X, Y}
    px, py, pw, ph = pinned(chart)
    frame = named(slide, "Chart")[0]
    assert px * frame.w >= 0.5 or (1 - px - pw) * frame.w >= 0.5                         # room for the figures of the upright axis and its title beside them
    assert all(box is not None for *_, box in _points(slide))
    horizontal = next(a for a in chart._chartSpace.iter(qn("c:valAx")) if val(a, "c:axPos") in "bt")
    assert (float(val(horizontal, "c:scaling/c:min")), float(val(horizontal, "c:scaling/c:max"))) == (0, 10)                 # as its name says
    got = items(_prs(slide))
    assert got.count(("Leeds, Saving, EUR m", "0.6")) == 1 and got.count(("Hull, Saving, EUR m", "4.1")) == 1
    assert sorted(float(f) for k, f in got if "Saving, EUR m" in k) == sorted(y for _, y in SITES.values())
    assert len(got) == 2 * len(SITES)


def test_marked_points_have_the_accent_and_the_rest_is_grey(tmp_path):
    slide, faults, _ = _scatter(tmp_path, mark=["Hull", "York"])
    assert faults == [] and {n: c for n, _, _, c, _, _ in _points(slide)} == {n: D.COLORS["main" if n in ("Hull", "York") else "muted"] for n in SITES}
    assert circles(slide) == {} and not any(NUMBER.fullmatch(series_name(s)) for s in series_xml(charts(slide)[0]))


def test_marks_of_a_scatter_that_a_panel_names_get_its_numbers(tmp_path):
    without = items(_prs(_scatter(tmp_path)[0]))
    slide, faults, _ = _scatter(tmp_path, numbered=True, mark=["York", "Hull"])
    numbers = {**{int(series_name(s)): 1 for s in series_xml(charts(slide)[0]) if NUMBER.fullmatch(series_name(s))}, **{n: len(v) for n, v in circles(slide).items()}}
    assert faults == [] and numbers == {1: 1, 2: 1} and items(_prs(slide)) == without


@pytest.mark.parametrize("rtl", [False, True])
def test_the_corners_stand_in_their_quarters_and_the_one_with_the_marks_is_tinted(tmp_path, rtl):
    slide, faults, _ = _scatter(tmp_path, look={"rtl": rtl}, mark=["Hull", "York"], corners=CORNERS)
    chart, frame = charts(slide)[0], named(slide, "Chart")[0]
    px, py, pw, ph = pinned(chart)
    mx, my = frame.x + frame.w * (px + pw / 2), frame.y + frame.h * (py + ph / 2)
    at = {n: next(s for s in shapes(slide) if s.text == n) for n in CORNERS}
    assert faults == [] and all(at[n].my < my for n in CORNERS[:2]) and all(at[n].my > my for n in CORNERS[2:])
    assert (at["Later"].mx < mx) != (at["Now"].mx < mx) and (at["Leave"].mx < mx) != (at["Refit"].mx < mx) and (at["Later"].mx < mx) == (at["Leave"].mx < mx)
    colours, order = Colours(_prs(slide)), shapes(slide)
    tinted = [s for s in order if colours.fill(s.shape) == colours.slot["lt2"] and s.w > 0.3 * pw * frame.w and s.h > 0.3 * ph * frame.h]
    assert len(tinted) == 1
    hull = next(p for p in _points(slide) if p[0] == "Hull")
    assert tinted[0].x < hull[1] < tinted[0].r and tinted[0].y < hull[2] < tinted[0].b
    names = [s.name for s in order]
    assert [s.shape._element for s in order].index(tinted[0].shape._element) < names.index("Chart")               # behind the points
    assert words_over_words(slide) == [] and len(items(_prs(slide))) == 2 * len(SITES)


def _apart(slide):
    boxes, frame = [p[5] for p in _points(slide) if p[5]], named(slide, "Chart")[0]
    return [(a.text, b.text) for i, a in enumerate(boxes) for b in boxes[i + 1:] if crossing(a, b, 0.03)] + [b.text for b in boxes if b.x < frame.x - 0.05 or b.r > frame.r + 0.05]


def _cloud(n):
    return {f"S{i:02d}": (round(0.7 + (i * 37 % 89) / 10, 1), round(0.4 + (i * 53 % 83) / 20, 2)) for i in range(n)}


@pytest.mark.parametrize("points", [dict(list(SITES.items())[:4]), SITES, _cloud(15), {**SITES, "Metz": (7.1, 4.0), "Gent": (7, 3.9)}], ids=["four", "six", "fifteen", "close together"])
def test_no_name_lies_on_another(tmp_path, points):
    slide, faults, _ = _scatter(tmp_path, points, wide=True)
    assert faults == [] and _apart(slide) == []


def test_two_points_at_one_place_have_two_names(tmp_path):
    slide, faults, _ = _scatter(tmp_path, {**SITES, "Metz": (7, 4.1)}, wide=True)
    assert faults == [] and {"Hull", "Metz"} <= {p[0] for p in _points(slide) if p[5]} and _apart(slide) == []


def test_of_thirty_points_the_marked_and_the_outermost_are_named(tmp_path):
    points = _cloud(30)
    slide, faults, _ = _scatter(tmp_path, points, wide=True, mark=["S07", "S11"])
    said = {p[0] for p in _points(slide) if p[5]}
    ends = [f(points, key=lambda n: points[n][k]) for f in (min, max) for k in (0, 1)]
    assert faults == [] and len(_points(slide)) == 30 and {"S07", "S11"} <= said and said - {"S07", "S11"} <= set(points) and len(said) <= 6
    assert all(any(points[n][k] == points[e][k] for n in said) for e, k in zip(ends, (0, 1, 0, 1)))
    assert len({p[0] for p in _points(_scatter(tmp_path, _cloud(25), wide=True)[0]) if p[5]}) == 25


@pytest.mark.parametrize("n,told", [(3, True), (4, False)])
def test_three_points_are_better_told_in_a_table(tmp_path, n, told):
    _, faults, remarks = _scatter(tmp_path, dict(list(SITES.items())[:n]))
    assert faults == [] and any("table" in r for r in remarks) == told, remarks


def test_a_point_on_the_middle_line_is_remarked_on(tmp_path):
    _, faults, remarks = _scatter(tmp_path, {**SITES, "Tienen": (5.05, 1.0)}, corners=CORNERS)
    assert faults == [] and len([r for r in remarks if "Tienen" in r and "line" in r]) == 1, remarks
    assert _scatter(tmp_path, SITES, corners=CORNERS)[2] == []
    assert _scatter(tmp_path, {**SITES, "Tienen": (5.05, 1.0)})[2] == []                  # without corners there is no line


@pytest.mark.parametrize("points,more", [(SITES, {"corners": ["Later", "Now"]}), (SITES, {"corners": [*CORNERS, "Fifth"]}), ({"Leeds": (3,), "Hull": (7, 4)}, {}), ({"Leeds": 3, "Hull": (7, 4)}, {}),
                                         ({"Leeds": (3, 1, 2, 5), "Hull": (7, 4)}, {}), ({}, {})], ids=["two corners", "five corners", "one number", "no pair", "four numbers", "nothing"])
def test_what_cannot_be_drawn_is_one_error_with_an_example(tmp_path, points, more):
    with pytest.raises(ValueError) as said:
        _scatter(tmp_path, points, **more)
    assert "\n" not in str(said.value) and re.search(r"p\.scatter\(|corners=\[|\(\d", str(said.value)), said.value
    if points and not more:
        assert "Leeds" in str(said.value)


@pytest.mark.parametrize("mark,want", [(["Hul"], "Hull"), (["Leeds", "Hull", "York", "Genk", "Bari", "Lyon"], "five")])
def test_marks_that_make_no_sense_are_a_fault(tmp_path, mark, want):
    _, faults, _ = _scatter(tmp_path, mark=mark)
    assert len(faults) == 1 and (want in faults[0] or want == "five" and "5" in faults[0]), faults


def test_values_below_zero_have_their_place(tmp_path):
    points = {"Leeds": (3, -2.5), "Hull": (7, 4.1), "York": (8, -0.4), "Genk": (2, 3.0)}
    slide, faults, _ = _scatter(tmp_path, points, corners=CORNERS)
    frame = named(slide, "Chart")[0]
    at = {p[0]: p for p in _points(slide)}
    assert faults == [] and at["Hull"][2] < at["Genk"][2] < at["York"][2] < at["Leeds"][2] <= frame.b
    assert ("Leeds, Saving, EUR m", "-2.5") in items(_prs(slide))


def test_a_third_number_is_the_size(tmp_path):
    slide, faults, _ = _scatter(tmp_path, {"Leeds": (3, 0.6, 12), "Hull": (7, 4.1, 40), "York": (8, 3.2, 25), "Genk": (2, 3.0, 8)}, mark=["Hull"])
    space = charts(slide)[0]._chartSpace
    assert faults == [] and space.find(".//" + qn("c:bubbleChart")) is not None
    assert [float(next(s.iterfind(qn("c:bubbleSize") + "//" + qn("c:v"))).text) for s in series_xml(charts(slide)[0]) if not NUMBER.fullmatch(series_name(s))] == [12, 40, 25, 8]
    assert ("Hull, Saving, EUR m", "4.1") in items(_prs(slide))


def test_names_of_sixty_letters_do_not_run_over_each_other(tmp_path):
    long = {f"The distribution centre and its yard on the northern ring road {x}": v for x, v in zip("ABCDEF", SITES.values())}
    slide, faults, remarks = _scatter(tmp_path, long, wide=True)
    assert _apart(slide) == [] or faults or remarks
    assert off_the_page(_prs(slide)) == []


def test_a_scatter_takes_figures_by_name_and_remembers_what_it_was_given(tmp_path):
    slide, faults, _ = _scatter(tmp_path, {**SITES, "Leeds": (3, "leeds saving")}, figures={"leeds saving": "EUR 0.6m"}, mark=["Hull"])
    given = next(g for k, _, g in slide.made if k == "scatter")
    assert faults == [] and list(given["names"]) == list(SITES) and [tuple(p) for p in given["points"]] == list(SITES.values())
    assert given["title"] == "Saving by ease" and list(given["mark"]) == ["Hull"]


# --------------------------------------------------------------------------------------------------------- scoring table
RATES = [("Saving", 9, 6, 3), ("Ease", 5, 8, 9), ("Risk", 6, 7, 4)]                       # 7.2, 6.8 and 5.0 at 50, 30, 20


def _scores(tmp_path, options=("Leeds", "Hull", "York"), rows=RATES, look=None, **more):
    d = Deck(**(look or {}))
    p = d.page("Leeds scores highest of the three sites", source="Site visits, May 2026")
    p.compare(p.body, list(options), list(rows), title="Score, 1 to 10", **more)
    faults, remarks = save(d, tmp_path / "c.pptx")
    slide = opened(tmp_path / "c.pptx").slides[0]
    slide.made = p.made
    return slide, _full(faults), _full(remarks)


@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_the_score_is_worked_out_and_the_best_stands_on_top(tmp_path, look):
    slide, faults, remarks = _scores(tmp_path, weights=(50, 30, 20), pick="Leeds", look=look)
    rows = cells(tables(slide)[0])
    assert (faults, remarks) == ([], [])
    order = [next(o for o in ("Leeds", "Hull", "York") if o in r) for r in rows if {"Leeds", "Hull", "York"} & set(r)]
    assert order == ["Leeds", "Hull", "York"] and all(n in rows[0] or any(n in c for c in rows[0]) for n in ("Saving", "Ease", "Risk"))
    score = {next(o for o in r if o in order): r for r in rows if set(r) & set(order)}
    assert "7.2" in score["Leeds"] and "6.8" in score["Hull"] and "5.0" in score["York"]                       # 4.5 + 1.5 + 1.2; 3.0 + 2.4 + 1.4; 1.5 + 2.7 + 0.8
    said = " ".join(c for r in rows for c in r)
    assert all(re.search(rf"\b{w}\s?%?", said) for w in (50, 30, 20))
    prs = _prs(slide)
    assert faint(prs) == [] and off_the_page(prs) == []
    given = next(g for k, _, g in slide.made if k == "compare")
    assert given["options"] == ["Leeds", "Hull", "York"] and [r[0] for r in given["rows"]] == ["Saving", "Ease", "Risk"]


def test_the_options_are_sorted_by_their_score(tmp_path):
    slide, _, _ = _scores(tmp_path, ("York", "Hull", "Leeds"), [(r[0], *r[:0:-1]) for r in RATES], weights=(50, 30, 20))
    column = [c for r in cells(tables(slide)[0]) for c in r if c in ("York", "Hull", "Leeds")]
    assert column == ["Leeds", "Hull", "York"]


def test_the_cells_of_a_scoring_table_are_shaded_by_their_figure(tmp_path):
    slide, _, _ = _scores(tmp_path, weights=(50, 30, 20))
    colours, table = Colours(_prs(slide)), tables(slide)[0]
    from deck_look import lum
    shade = {}
    for row in table.rows:
        for cell in row.cells:
            solid = cell._tc.find(qn("a:tcPr") + "/" + qn("a:solidFill"))
            if solid is not None and plain(cell.text) in ("3", "5", "9"):
                shade[plain(cell.text)] = lum(colours.hex(solid))
    assert shade["9"] < shade["5"] < shade["3"]


def test_weights_that_add_up_to_ninety_are_scaled_and_shown_so(tmp_path):
    slide, faults, _ = _scores(tmp_path, weights=(45, 27, 18))
    said = " ".join(c for r in cells(tables(slide)[0]) for c in r)
    assert faults == [] and all(re.search(rf"\b{w}\b", said) for w in (50, 30, 20)) and not re.search(r"\b(45|27|18)\b", said)
    assert "7.2" in said


@pytest.mark.parametrize("pick,told", [("Leeds", False), (0, False), ("Hull", True), (None, False)])
def test_a_pick_that_scores_lower_is_remarked_on(tmp_path, pick, told):
    _, faults, remarks = _scores(tmp_path, weights=(50, 30, 20), pick=pick)
    assert faults == [] and any("Leeds" in r and "Hull" in r for r in remarks) == told, remarks


def test_eight_options_can_be_scored_and_nine_cannot(tmp_path):
    names = [f"Site {x}" for x in "ABCDEFGHI"]
    rates = [("Saving", *range(1, 10)), ("Ease", 5, 5, 6, 6, 7, 7, 8, 8, 9)]
    slide, faults, _ = _scores(tmp_path, names[:8], [r[:9] for r in rates], weights=(60, 40))
    assert faults == [] and [c for r in cells(tables(slide)[0]) for c in r if c.startswith("Site")] == [f"Site {x}" for x in "HGFEDCBA"]
    for options, rows, more in ((names, rates, {"weights": (60, 40)}), (names[:5], [r[:6] for r in rates], {})):              # without weights four at most, as before
        with pytest.raises(ValueError):
            _scores(tmp_path, options, rows, **more)


@pytest.mark.parametrize("rows,weights", [(RATES, (60, 40)), ([("Saving", "high", "low", "low")], (100,)), (RATES, (0, 0, 0))], ids=["too few weights", "words for figures", "no weight"])
def test_scores_that_cannot_be_worked_out_are_told(tmp_path, rows, weights):
    try:
        faults = _scores(tmp_path, rows=rows, weights=weights)[1]
    except ValueError as e:
        faults = [str(e)]
    assert len(faults) == 1 and "weight" in faults[0], faults


@pytest.mark.parametrize("pick", [None, 0, "Keep Leeds"])
def test_a_plain_comparison_stays_as_it_was(tmp_path, pick):
    slide, faults, remarks = _scores(tmp_path, ("Close Leeds", "Keep Leeds"), [("Cost", "EUR 0.4m once", "EUR 0.6m a year"), ("People", "Every driver has a place in Hull", "Nothing changes")], pick=pick)
    assert faults == [] and cells(tables(slide)[0])[0] == ["", "Close Leeds", "Keep Leeds"]


# ------------------------------------------------------------------------------------------------------------ wide tables
def _broken(table):
    """The words and figures of a table that do not fit on one line of their column: they break in the middle."""
    out = []
    for row in table.rows:
        for c, cell in enumerate(row.cells):
            room = (table.columns[c].width - cell.margin_left - cell.margin_right) / 914400
            for par in cell.text_frame.paragraphs:
                for run in par.runs:
                    out += [w for w in run.text.split(" ") if w and D._wide(w, run.font.size.pt, bool(run.font.bold)) > room + 0.03]
    return out


def _wide_table(tmp_path, cell):
    d = Deck()
    p = d.page("Leeds costs less than the other two in every month", source="Accounts, 2026")
    p.table(p.body, [["Site", *[f"M{i}" for i in range(1, 15)]], *[[n, *[cell(i) for i in range(14)]] for n in ("Leeds", "Hull", "York")]], title="Cost by month, EUR")
    faults, _ = save(d, tmp_path / "w.pptx")
    prs = opened(tmp_path / "w.pptx")
    table, = tables(prs.slides[0])
    least = min(r.font.size.pt for c in table.iter_cells() for q in c.text_frame.paragraphs for r in q.runs)
    return table, _full(faults), prs, least


def test_fifteen_columns_can_be_read(tmp_path):
    table, faults, prs, least = _wide_table(tmp_path, lambda i: f"{14005 + 13 * i:,}")
    assert faults == [] and _broken(table) == [] and least >= 12 and off_the_page(prs) == []


def test_figures_that_would_break_in_their_column_are_a_fault(tmp_path):
    """Seen in the picture: "EUR 1," above "234,56" above "7"."""
    table, faults, prs, least = _wide_table(tmp_path, lambda i: f"EUR {1234567 + 1000 * i:,}")
    assert off_the_page(prs) == [] and least >= 12
    assert _broken(table) == [] or any("column" in f for f in faults), (faults, _broken(table)[:3])


# ------------------------------------------------------------------------------------------------------------- whole pages
@pytest.mark.parametrize("look", SIDES, ids=IDS)
def test_the_pages_of_a_market_entry_raise_nothing(tmp_path, look):
    ar, sheet = look.get("rtl"), look.get("paper")

    def w(en, arabic):
        return arabic if ar else en
    names = [w(*n) for n in (("Belgium", "بلجيكا"), ("Austria", "النمسا"), ("Portugal", "البرتغال"), ("Poland", "بولندا"), ("Denmark", "الدنمارك"), ("Finland", "فنلندا"))]
    d = Deck(**look)
    p = d.page(w("Belgium and Austria are large enough and easy to enter", "بلجيكا والنمسا كبيرتان بما يكفي والدخول إليهما سهل"), source=w("Market study, May 2026", "دراسة السوق، مايو 2026"))
    a, b = p.body.rows(2, 1) if sheet else p.body.cols(2, 1)
    p.scatter(a, dict(zip(names, [(7.5, 4.2), (8.2, 3.6), (6.4, 1.2), (3.1, 4.4), (2.2, 1.6), (3.8, 0.9)])), title=w("Six markets by size and ease", "ستة أسواق حسب الحجم والسهولة"), x=w("Ease of entry, 0 to 10", "سهولة الدخول، 0 إلى 10"),
              y=w("Market, EUR bn", "حجم السوق، مليار يورو"), mark=names[:2], corners=[w("Prepare", "التحضير"), w("Enter now", "الدخول الآن"), w("Leave", "الترك"), w("Try with a partner", "التجربة مع شريك")])
    p.bullets(b, w("Both markets take our papers as they are", "يقبل السوقان وثائقنا كما هي"), w("A partner in Poland would open the third", "شريك في بولندا سيفتح السوق الثالث"), w("The others can wait two years", "يمكن للأسواق الأخرى الانتظار سنتين"),
              head=w("What it means", "ماذا يعني ذلك"))
    p = d.page(w("Belgium scores highest, ahead of Austria", "بلجيكا تسجل أعلى نتيجة قبل النمسا"), source=w("Market study, May 2026", "دراسة السوق، مايو 2026"))
    p.compare(p.body, names, [(w("Size", "الحجم"), 8, 7, 3, 8, 4, 2), (w("Ease", "السهولة"), 8, 8, 6, 3, 2, 4), (w("Margin", "الهامش"), 7, 6, 5, 4, 8, 7)], title=w("Score, 1 to 10", "النتيجة، 1 إلى 10"), pick=0, weights=(50, 30, 20))
    if sheet:
        faults, remarks = save(d, tmp_path / "m.pptx")
        assert (_full(faults), _full(remarks)) == ([], [])
    else:
        right(d, tmp_path / "m.pptx")
    prs = opened(tmp_path / "m.pptx")
    assert off_the_page(prs) == [] and faint(prs) == [] and all(words_over_words(s) == [] for s in prs.slides)
    if not sheet:
        drawn_right(tmp_path, "m.pptx")
