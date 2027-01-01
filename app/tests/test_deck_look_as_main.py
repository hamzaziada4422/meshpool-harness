"""Which series becomes a limit line, and what happens to given shares: as the kit of main did it (3ed64b6cb), with few differences that are meant.
Both kits made these charts on 1 Jan 2027 and what they drew was compared. What stands here is the result,
with the reason wherever this kit does it otherwise than main."""
import pytest
from deck_look import charts, named, opened, plain, real_series, save, shapes
from deck import Deck

EN = ["Leeds", "York", "Hull", "Bath", "Derby", "Genk"]
AR = ["الرياض", "جدة", "الدمام", "أبها"]
DE = ["Nord", "Süd", "Ost", "West"]
MOVES = [9, 14, 17, 21, 8, 11]
NAMED = "its name says that it is a limit, and two bars of 50 beside two others are no limit"
LYING = "main has no line over lying bars; the judged decks had one"

# kind, names, the flat series, more arguments, is it a line, and why main draws it otherwise ("": it draws the same)
FLAT = [("bars", EN[:n], who, {}, line, same) for n, who, line, same in (
            (1, "Budget", 0, ""), (1, "Your limit", 0, ""), (2, "Budget", 0, ""), (2, "Minimum rent", 0, ""), (2, "Your limit", 1, NAMED), (3, "Budget", 1, ""), (3, "Your limit", 1, ""), (4, "Budget", 1, ""), (5, "Your limit", 1, ""),
            (6, "Budget", 1, ""), (4, "Industry average", 1, ""), (4, "Limit in the loan", 1, ""), (4, "Covenant, max 4.0x", 1, ""), (4, "Minimum cash", 1, ""), (4, "Most we can spend", 1, ""))]
FLAT += [("bars", DE[:n], who, {}, line, same) for n, who, line, same in ((4, "Ziel", 1, ""), (4, "Zielumsatz", 1, ""), (4, "Durchschnitt", 1, ""), (2, "Obergrenze", 1, NAMED), (2, "Miete", 0, ""))]
FLAT += [("bars", AR[:n], who, {}, line, same) for n, who, line, same in ((4, "المستهدف", 1, ""), (4, "متوسط القطاع", 1, ""), (4, "الحد الذي يقبله المجلس", 1, ""), (2, "الحد", 1, NAMED), (2, "الإيجار", 0, ""))]
FLAT += [("line", ["2021", "2022", "2023", "2024"][:n], who, {}, line, same) for n, who, line, same in ((1, "Budget", 0, ""), (2, "Budget", 0, ""), (2, "Your limit", 1, NAMED), (4, "Industry average", 1, ""))]
FLAT += [("bars", EN[:n], who, {"across": True}, line, same) for n, who, line, same in ((2, "Budget", 0, ""), (2, "Your limit", 1, LYING), (4, "Budget", 1, LYING), (4, "Your limit", 1, LYING))]


def _page(rtl=False):
    d = Deck(rtl=rtl, font="Arial")
    return d, d.page("الرياض فوق المعدل هذا العام" if rtl else "Leeds is over the line in this year", source="Accounts 2026")


@pytest.mark.parametrize("kind,names,who,more,line,why", FLAT, ids=[f"{k} {len(n)} {w}{' lying' if m else ''}" for k, n, w, m, _, _ in FLAT])
def test_a_flat_series_is_a_line_where_main_drew_one(tmp_path, kind, names, who, more, line, why):
    d, p = _page(names[0] in AR)
    moves = MOVES[:len(names)]
    getattr(p, kind)(p.body, names, {who: [12] * len(names), "Actual": moves}, title="Value, EUR m", **more)
    assert save(d, tmp_path / "x.pptx")[0] == []
    slide = opened(tmp_path / "x.pptx").slides[0]
    chart, = charts(slide)
    got = {plain(n): v for n, v in real_series(chart)}
    upright = [plain(s.text) for s in named(slide, "Limit") if s.text]
    with_figure = f"{who} 12"
    if not line:
        assert got == {who: [12] * len(names), "Actual": moves} and not upright
    elif more:
        assert got == {"Actual": moves} and upright == [with_figure]
    else:
        assert got == {with_figure: [12] * len(names), "Actual": moves} and not upright
        dashed = [s.name for plot in chart.plots for s in plot.series if s.format.line.dash_style is not None]
        assert [plain(n) for n in dashed] == [with_figure]


@pytest.mark.parametrize("series,lines", [({"Limit": [12, 12, 12, 12.1], "Actual": MOVES[:4]}, 0), ({"Limit": [12, None, 12, 12], "Actual": MOVES[:4]}, 0), ({"Limit": [12] * 4, "Actual": [9] * 4}, 0),
                                          ({"Floor": [5] * 4, "Budget": [12] * 4, "Actual": MOVES[:4]}, 2)], ids=["nearly flat", "a gap", "all flat", "two flat"])
def test_nearly_flat_and_several_flat_series_are_drawn_as_by_main(tmp_path, series, lines):
    d, p = _page()
    p.bars(p.body, EN[:4], series, title="Value, EUR m")
    save(d, tmp_path / "x.pptx")
    plots = list(charts(opened(tmp_path / "x.pptx").slides[0])[0].plots)
    assert len(plots[0].series) == len(series) - lines and len(plots) == 1 + bool(lines)


STACK = {"Staff": [10, 12, 13, 15], "Rent": [6, 7, 8.5, 10]}


def _stack(tmp_path, names, series, **more):
    d, p = _page(names[0] in AR)
    p.bars(p.body, names, series, title="Cost, EUR k", **{"stacked": True, **more})
    faults, remarks = save(d, tmp_path / "x.pptx")
    assert faults == []
    plots = list(charts(opened(tmp_path / "x.pptx").slides[0])[0].plots)
    return [{plain(x.name): list(x.values) for x in plot.series} for plot in plots], [r for r in remarks if "drawn as a" in r]


@pytest.mark.parametrize("who", ["Budget", "Capacity today", "Industry average", "Limit in the loan", "Target", "Your limit", "Minimum rent", "الميزانية", "المستهدف"])
@pytest.mark.parametrize("parts", [1, 2])
def test_a_flat_series_of_a_stack_is_a_line_and_not_in_the_total_as_by_main(tmp_path, who, parts):
    """Budget 22 was stacked on top of a cost of 16, and 38 stood over it. What it is, nobody knows, so the writer is told."""
    moving = dict(list(STACK.items())[:parts])
    (bars, lines), said = _stack(tmp_path, (AR if who[0] > "z" else EN)[:4], {**moving, who: [22] * 4})
    assert bars == moving and lines == {f"{who} {'22.0' if parts == 2 else '22'}": [22] * 4, **({"Total": [16, 19, 21.5, 25]} if parts == 2 else {})}
    sums = ", ".join(f"{sum(c) + 22:g}" for c in zip(*moving.values()))
    assert len(said) == 1 and f'"{who}" never changes' in said[0] and "not counted in the total" in said[0] and f'"Total": [{sums}]' in said[0]


@pytest.mark.parametrize("names,own", [(EN[:4], {}), (EN[:4], {"Total": [16, 19, 21.5, 25]}), (AR[:4], {})])
def test_only_the_limit_is_drawn_on_to_the_edges_of_a_stack_and_not_the_total(tmp_path, names, own):
    """The total over the columns is a line that nobody sees. Beside a limit its name stood at the right, with dashes at the height of the first column."""
    _stack(tmp_path, names, {**STACK, "Budget": [22] * 4, **own})
    said = [plain(x.text) for x in shapes(opened(tmp_path / "x.pptx").slides[0]) if x.text]
    assert "Budget 22.0" in said and "Total" not in said


def test_the_totals_in_the_remark_are_written_out(tmp_path):
    _, said = _stack(tmp_path, EN[:3], {"Rent": [1234567, 2345678, 3456789.5], "Staff": [10, 20, 30], "Budget": [1000000] * 3})
    assert len(said) == 1 and '"Total": [2234577, 3345698, 4456819.5]' in said[0]


def test_a_flat_part_stays_a_part_when_the_total_of_the_writer_counts_it(tmp_path):
    (bars, lines), said = _stack(tmp_path, EN[:3], {"Minimum rent": [100] * 3, "Turnover rent": [20, 40, 60], "Total": [120, 140, 160]})
    assert bars == {"Minimum rent": [100] * 3, "Turnover rent": [20, 40, 60]} and lines == {"Total": [120, 140, 160]} and said == []
    (bars,), said = _stack(tmp_path, EN[:3], {"Rent": [30] * 3, "Pay": [50, 48, 45], "Power": [20, 22, 25], "Total": [100] * 3}, stacked="100%")
    assert list(bars) == ["Rent", "Pay", "Power"] and said == []
    (bars, lines), said = _stack(tmp_path, EN[:4], {**STACK, "Budget": [22] * 4, "Total": [16, 19, 21.5, 25]})
    assert bars == STACK and lines == {"Budget 22.0": [22] * 4, "Total": [16, 19, 21.5, 25]} and len(said) == 1


@pytest.mark.parametrize("who", ["Minimum rent", "Budget", "Your limit", "الحد الأدنى للإيجار"])
def test_over_two_names_and_lying_down_every_series_of_a_stack_is_a_part_as_by_main(tmp_path, who):
    (bars, lines), _ = _stack(tmp_path, EN[:2], {who: [100] * 2, "Turnover rent": [20, 60]})
    assert bars == {who: [100] * 2, "Turnover rent": [20, 60]} and lines == {"Total": [120, 160]}
    (bars,), _ = _stack(tmp_path, EN[:4], {**STACK, who: [22] * 4}, across=True)
    assert bars == {**STACK, who: [22] * 4}


SHARES = {t: {"Leeds": [t * 0.5, t * 0.45], "Hull": [t * 0.3, t * 0.35], "York": [t * 0.2, t * 0.2]} for t in (60, 90, 99, 100, 101, 130, 155, 300)}


@pytest.mark.parametrize("across", [False, True])
@pytest.mark.parametrize("rtl", [False, True])
@pytest.mark.parametrize("total", SHARES)
def test_given_shares_are_never_changed_whatever_they_add_up_to(tmp_path, total, rtl, across):
    d, p = _page(rtl)
    p.bars(p.body, ["2025", "2026"], SHARES[total], title="الحصة من المبيعات، ٪" if rtl else "Share of sales, %", stacked="100%", across=across)
    faults, remarks = save(d, tmp_path / "x.pptx")
    got = charts(opened(tmp_path / "x.pptx").slides[0])[0].plots[0].series
    assert faults == [] and {s.name: list(s.values) for s in got} == {n: pytest.approx(v) for n, v in SHARES[total].items()}
    assert [f"2025: {total}, 2026: {total}" in r for r in remarks if "add up" in r] == ([] if 99 <= total <= 101 else [True])


@pytest.mark.parametrize("series,title,fmt", [({"Price": [70, 65], "Place": [50, 55], "Staff": [35, 35]}, "Reasons given, % of customers", ""), ({"Leeds": [50, 80], "Hull": [30, 50], "York": [20, 30]}, "Anteil, %", ""),
                                              ({"Leeds": [50, 40], "Hull": [50, 35]}, "Share of sales, %", ""), ({"Leeds": [0.45, 0.4], "Hull": [0.3, 0.35]}, "Share of sales", "0%"), ({"Leeds": [12, 10], "Hull": [8, 10]}, "Cost, EUR m", "")],
                         ids=["several answers", "100 and 160", "100 and 75", "fractions", "amounts"])
def test_other_figures_under_a_hundred_per_cent_stay_too(tmp_path, series, title, fmt):
    d, p = _page()
    p.bars(p.body, ["2025", "2026"], series, title=title, stacked="100%", fmt=fmt)
    faults, remarks = save(d, tmp_path / "x.pptx")
    got = charts(opened(tmp_path / "x.pptx").slides[0])[0].plots[0].series
    assert faults == [] and {s.name: list(s.values) for s in got} == series and len([r for r in remarks if "add up" in r]) == 1


def test_a_part_below_zero_is_drawn_and_said(tmp_path):
    d, p = _page()
    p.bars(p.body, ["2025", "2026"], {"Leeds": [-10, 41], "Hull": [40, 30]}, title="Profit, EUR m", stacked="100%")
    faults, _ = save(d, tmp_path / "x.pptx")
    assert len(faults) == 1 and '"Leeds" is below zero' in faults[0]
    assert dict(real_series(charts(opened(tmp_path / "x.pptx").slides[0])[0])) == {"Leeds": [-10, 41], "Hull": [40, 30]}
