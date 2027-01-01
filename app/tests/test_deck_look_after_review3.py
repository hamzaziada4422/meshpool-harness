"""What the third review of the new look found: names at the wrong line, years with a comma, a plus behind its figure."""
import pytest
from pptx.oxml.ns import qn

from deck_look import charts, named, opened, save
import deck as D
from deck import MAIN, Deck

YEARS = ["2023", "2024", "2025", "2026"]


def _made(tmp_path, draw, title="Debt stays above the limit for two years more", **look):
    d = Deck(**look)
    p = d.page(title, source="Accounts 2026")
    draw(p, p.body)
    faults, _ = save(d, tmp_path / "m.pptx")
    return opened(tmp_path / "m.pptx").slides[0], faults


@pytest.mark.parametrize("limits", [("Bank limit", 5.0, "Own limit", 4.9), ("Own limit", 4.9, "Bank limit", 5.0), ("Bank limit", 5.8, "Own limit", 2.0)])
def test_each_name_of_two_limits_stands_at_its_own_line(tmp_path, limits):
    """Given from the highest down, the names were put at each other's lines."""
    a, x, b, y = limits
    slide, faults = _made(tmp_path, lambda p, box: p.bars(box, YEARS, {"Debt": [6, 5.5, 5.2, 4.8], a: [x] * 4, b: [y] * 4}, title="Debt, times EBITDA"))
    at = {s.text: s.y for s in named(slide, "Series name")}
    assert not faults and at[f"Bank limit {max(x, y)}"] < at[f"Own limit {min(x, y)}"], at


@pytest.mark.parametrize("words", ["Year it opened", "Year we bought it", "Years they started"])
def test_an_axis_of_years_in_plain_words_has_no_comma(words):
    assert D._years_on([D._heading(words)], [1950, 1991, 2020])


@pytest.mark.parametrize("title,name,value,want", [
    ("Die Umsätze in Köln sind gesunken und die Grenze ist nah", "Grenze 1.000", 1000, "Grenze 1.000"),
    ("Les ventes de Lyon ont baissé et le seuil est proche", "Seuil 1 000", 1000, "Seuil 1 000"),
    ("Die Umsätze in Köln sind gesunken und die Grenze ist nah", "Grenze 2025", 1000, "Grenze 2025: 1.000"),
    ("Sales in Leeds fell and the limit is close", "Limit 1,000", 1000, "Limit 1,000")])
def test_a_limit_whose_name_says_its_figure_says_it_once(tmp_path, title, name, value, want):
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, YEARS, {"A": [1234, 1180, 1100, 1050], name: [value] * 4}, title="k€"), title=title)
    assert [" ".join(s.text.split()) for s in named(slide, "Series name")] == [want]


def test_the_legend_over_losses_stands_clear_of_the_line_of_zero(tmp_path):
    draw = lambda sign: lambda p, box: p.bars(box, ["Leeds", "Hull", "York"], {"2025": [4 * sign, 5 * sign, 2 * sign], "2026": [6 * sign, 5 * sign, 3 * sign], "Worst allowed": [5.5 * sign] * 3}, title="Result, EUR m")
    tops = []
    for sign in (1, -1):
        chart = charts(_made(tmp_path, draw(sign))[0])[0]
        tops.append(float(chart._chartSpace.find(".//" + qn("c:plotArea") + "/" + qn("c:layout") + "/" + qn("c:manualLayout") + "/" + qn("c:y")).get("val")))
    assert tops[1] > tops[0] + 0.01


def test_the_last_bar_of_a_marked_group_has_the_accent(tmp_path):
    """Of three years the oldest had it, and on a dark ground the newest was nearly white."""
    slide, _ = _made(tmp_path, lambda p, box: p.bars(box, ["Leeds", "Hull", "York"], {"2024": [4, 5, 2], "2025": [4.1, 5, 2.2], "2026": [3.2, 5.6, 2.4]}, title="Sales, EUR m", mark=["Leeds"]))
    chart = charts(slide)[0]
    hues = [s.points[0].format.fill.fore_color for s in chart.plots[0].series]
    assert hues[-1].theme_color == MAIN and len({(h.theme_color, round(h.brightness, 2)) for h in hues}) == 3


def test_a_bridge_with_arabic_names_in_an_english_deck_has_no_plus_behind_its_figure(tmp_path):
    """LibreOffice drew "+4.5" as "4.5+". The green bar says it, as in an Arabic deck, and with English names the plus stays."""
    for names, want in ((("Sales\nالمبيعات", "Costs\nالتكلفة"), ["1.4", "4.5", "\u22124.7", "1.2"]), (("Sales", "Costs"), ["1.4", "+4.5", "\u22124.7", "1.2"])):
        slide, _ = _made(tmp_path, lambda p, box: p.bridge(box, [("2024", 1.4), (names[0], 4.5), (names[1], -4.7), ("2025", 1.2)], title="Profit, EGP m"))
        assert [t.text for label in charts(slide)[0]._chartSpace.iter(qn("c:dLbl")) for t in label.iter(qn("a:t")) if t.text] == want


def test_the_last_figure_of_a_line_that_ends_on_the_axis_is_not_written_over_the_names(tmp_path):
    """Two lines of cash both ended at 0: the second "0.0" lay on the "30" under the axis. A line that ends high keeps its figure under its end."""
    months, falls = [str(m) for m in range(0, 31, 3)], [round(9.9 - 0.33 * m, 2) for m in range(0, 31, 3)]
    for series, want in (({"Without the round": [1.9, 1.3, 0.6] + [0] * 8, "With the round": falls}, ["RIGHT", "RIGHT"]),
                         ({"Cash": falls}, ["RIGHT"]), ({"Cash": [v + 5 for v in falls]}, ["BELOW"])):
        slide, _ = _made(tmp_path, lambda p, box: p.line(p.body.rows(3, 1)[0], months, series, title="Cash left, USD million, by month", fmt="0.0"))
        assert [s.points[10].data_label.position.name for s in charts(slide)[0].plots[0].series] == want
