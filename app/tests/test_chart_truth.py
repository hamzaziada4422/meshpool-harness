"""Every figure the engine prints on a chart is right and says what the slide says (brief D1, D3, DK1).

A slide of the reference decks said "CAGR -16.6%" for 842 in 2023 to 488 in "2030 target" (it is -7.5%), and one drew
"Average 4.4" beside a text that gives the company average as 4.2. The first half recalculates every figure over every
fixture deck; the second half holds one slide for each way a mark went wrong.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest
from pptx import Presentation
from pptx.oxml.ns import qn

import chart_truth as T
from engines.forge.render import render

FIX = Path(__file__).resolve().parent / "fixtures"
SETS = ("forge_kb_briefs", "deck_library_briefs")
DECKS = sorted(p.parent for s in SETS for p in (FIX / s).glob("*/slides.json"))
MARKABLE = ("chart", "table", "parts", "exhibit", "grid")


def draw(slides: list[dict], out: Path, density: str = "balanced"):
    r = render(json.loads(json.dumps(slides)), str(out), carry=False, density=density)
    assert not r["errors"], r["errors"]
    pages = list(Presentation(str(out)).slides)
    assert len(pages) == len(slides)
    return pages


# ------------------------------------------------------------------------------------------------ all fixture decks
_DRAWN: dict = {}


def fixture_deck(d: Path, tmp_path_factory):
    if d not in _DRAWN:
        slides = [s for s in json.loads((d / "slides.json").read_text()) if any(s.get(k) for k in MARKABLE)]
        meta = json.loads((d / "meta.json").read_text()) if (d / "meta.json").exists() else {}
        out = tmp_path_factory.mktemp(d.name[:12]) / "d.pptx"
        _DRAWN[d] = slides, draw(slides, out, meta.get("density", "balanced"))
    return _DRAWN[d]


def ids(d: Path) -> str:
    return ("kb-" if "kb" in d.parent.name else "library-") + d.name


@pytest.mark.parametrize("deck", DECKS, ids=ids)
def test_every_figure_on_a_chart_is_what_its_data_gives(deck, tmp_path_factory):
    slides, pages = fixture_deck(deck, tmp_path_factory)
    bad = [f"{s['title']!r}: {w}" for s, sl in zip(slides, pages) for w in T.wrong_figures(sl)]
    assert not bad, "\n".join(bad)


@pytest.mark.parametrize("deck", DECKS, ids=ids)
def test_every_mark_the_engine_adds_is_called_for_by_the_slide(deck, tmp_path_factory):
    slides, pages = fixture_deck(deck, tmp_path_factory)
    bad = [f"{s['title']!r}: {w}" for s, sl in zip(slides, pages) for w in T.unproved_marks(sl, s)]
    assert not bad, "\n".join(bad)


def test_the_check_looks_at_real_marks(tmp_path_factory):
    """Guards the two tests above against passing on nothing."""
    slides, pages = fixture_deck(FIX / "deck_library_briefs" / "19_procurement", tmp_path_factory)
    sums = [sh.text_frame.text for sl in pages for sh in sl.shapes if sh.name == "ov_BracketLabel"]
    assert sums == ["760", "36"]       # the takeaways: "The top two categories hold $760M", "... give $36M"


# ------------------------------------------------------------------------------------------------ one slide per fault
def page(title, kind, unit, cats, series, take=None, bullets=("The figures come from the yearly survey",), **chart):
    s = {"archetype": "column_trend", "id": "s", "node": "1", "title": title, "title_prov": ["F1"],
         "chart": {"kind": kind, "unit": unit, "categories": cats, "prov": ["F1"], **chart,
                   "series": [{"name": n, "values": v} for n, v in series.items()]},
         "bullets": [{"text": b, "prov": ["F1"]} for b in bullets], "source": "Source: yearly survey"}
    if take:
        s["takeaway"] = {"text": take, "prov": ["F1"]}
    return s


def marks(sl, stem="ov_") -> dict[str, str]:
    return {sh.name: sh.text_frame.text for sh in sl.shapes
            if (sh.name or "").startswith(stem) and sh.has_text_frame and sh.text_frame.text.strip()}


def drawn(s: dict, tmp_path):
    return draw([s], tmp_path / "d.pptx")[0]


def test_growth_uses_the_years_between_the_bars_not_their_number(tmp_path):
    sl = drawn(page("Coffee output more than doubled in four decades", "column", "m bags",
                    ["1980", "1995", "2010", "2024"], {"Output": [80, 93, 135, 178]}), tmp_path)
    assert marks(sl)["ov_CagrLabel"] == "CAGR +1.8%"           # 44 years, was +30.5%


def test_growth_reads_fiscal_years(tmp_path):
    sl = drawn(page("Revenue grew steadily", "column", "$m", ["FY21A", "FY22A", "FY24A", "FY26E"],
                    {"Revenue": [48, 52, 57, 72]}), tmp_path)
    assert marks(sl).get("ov_CagrLabel") == "CAGR +8.4%"       # five years; render._PERIOD is defined twice and the
    # second one, which knows no FY24, hides the first


@pytest.mark.parametrize("cats", [["2024 Q1", "2024 Q2", "2024 Q3", "2024 Q4"], ["2023 H1", "2023 H2", "2024 H1", "2024 H2"],
                                  ["Q1 2024", "Q2 2024", "Q3 2024", "Q4 2024"], ["Q1", "Q2", "Q3", "Q4"]])
def test_quarters_and_halves_are_never_a_yearly_rate(cats, tmp_path):
    sl = drawn(page("Users grew all the time", "column", "k", cats, {"Users": [40, 46, 53, 61]}), tmp_path)
    assert not T.RATE.search(" ".join(marks(sl).values()))     # "2024 Q1" to "2024 Q4" was "CAGR +15.1%"


def test_several_series_by_half_year_get_no_yearly_rate(tmp_path):
    sl = drawn(page("Subscriptions now lead licences", "column", "$m", ["H1 2023", "H2 2023", "H1 2024", "H2 2024"],
                    {"Subscriptions": [12, 16, 21, 28], "Licences": [18, 17, 15, 14]}), tmp_path)
    assert not T.RATE.search(" ".join(marks(sl).values()))     # was "+33% p.a.", a rate per half year


def test_a_rate_the_writer_asked_for_over_months_is_not_called_a_cagr(tmp_path):
    sl = drawn(page("Bookings rose month after month", "column", "k", ["Jan 2025", "Feb 2025", "Mar 2025", "Apr 2025"],
                    {"Bookings": [10, 12, 13, 15]}, cagr={"from": "Jan 2025", "to": "Apr 2025"}), tmp_path)
    assert not T.RATE.search(" ".join(marks(sl).values()))     # was "CAGR +14.5%", a rate per month


def test_no_growth_rate_to_a_target(tmp_path):
    s = page("Emissions must fall to 488 kt by 2030", "column", "kt", ["2023", "2024", "2025", "2030 target"],
             {"Emissions": [842, 801, 763, 488]})
    got = marks(drawn(s, tmp_path), "ov_Cagr").get("ov_CagrLabel", "")
    assert not got or ("needed" in got and "7.5%" in got), got   # was "CAGR -16.6%"


@pytest.mark.parametrize("kind", ["stacked_column", "column"])
def test_no_growth_rate_to_a_target_with_several_series(kind, tmp_path):
    s = page("Income is to grow more than threefold", kind, "$m", ["2022", "2023", "2024", "2028 target"],
             {"Services": [10, 14, 19, 52], "Products": [30, 33, 35, 90]})
    got = marks(drawn(s, tmp_path), "ov_Cagr").get("ov_CagrLabel", "")
    assert not got or "needed" in got, got                     # was "CAGR +52.5%": 40 to 142 in six years is 23.5%


def test_segment_growth_uses_the_years_too(tmp_path):
    s = page("Services outgrow products to 2030", "stacked_column", "$m", ["2024", "2025", "2030 plan"],
             {"Services": [10, 14, 40], "Products": [30, 33, 45]}, segment_cagr=True, cagr=False)
    sl = drawn(s, tmp_path)
    got = {n: t for n, t in marks(sl, "ov_SegCagr").items() if n != "ov_SegCagrHead"}
    assert set(got.values()) <= {"+26%", "+7%"}, got           # was "+100%" and "+22%"


@pytest.mark.parametrize("title,vals", [("Investment peaks in 2027 and falls back", [21, 27, 16]),
                                        ("Prices doubled and have eased since", [200, 290, 430, 340, 270]),
                                        ("Visitors collapsed in 2028 and have recovered", [410, 425, 96, 350, 432])])
def test_no_growth_rate_over_a_peak_or_a_trough(title, vals, tmp_path):
    sl = drawn(page(title, "column", "k", [str(2026 + j) for j in range(len(vals))], {"Level": vals}), tmp_path)
    assert "ov_CagrLabel" not in marks(sl)                     # "CAGR -12.7%" over 21, 27, 16


def test_a_growth_arrow_over_several_series_says_whose_growth_it_is(tmp_path):
    sl = drawn(page("Online orders now outgrow shop orders", "line", "k", ["2016", "2018", "2020", "2022", "2024"],
                    {"Online": [20, 34, 80, 96, 121], "Shop": [210, 205, 150, 170, 176]}), tmp_path)
    got = marks(sl).get("ov_CagrLabel")                        # "+25% p.a." stood on the shop line, 210 to 176
    assert got is None or "Online" in got, got


def test_the_growth_arrow_stands_on_the_bars_of_its_own_series(tmp_path):
    sl = drawn(page("Direct sales have overtaken partner sales", "column", "$m", ["2019", "2021", "2023", "2025"],
                    {"Direct": [20, 38, 61, 95], "Partner": [50, 55, 58, 60]}), tmp_path)
    gf = next(x for x in sl.shapes if getattr(x, "has_chart", False) and x.has_chart)
    x, w = (float(next(gf.chart._chartSpace.iter(qn(f"c:{t}"))).get("val")) for t in ("x", "w"))
    band = gf.width * w / 4
    bar = band / (2 + gf.chart.plots[0].gap_width / 100)       # the gap is a share of one bar, not of the pair
    legs = [sh.left for sh in sl.shapes if (sh.name or "").startswith("ov_CagrArrow") and sh.width == 0]
    for j, leg in zip((0, 3), sorted(legs)):
        assert abs(leg - (gf.left + gf.width * x + band * (j + 0.5) - bar / 2)) < 0.02 * 914400


def test_the_repeated_figure_check_knows_the_rate_the_arrow_shows():
    from engines.forge.build import restated_figures
    s = page("Coffee output grew 1.8% a year", "column", "m bags", ["1980", "1995", "2010", "2024"],
             {"Output": [80, 93, 135, 178]}, bullets=("Demand kept pace at 1.8% a year",))
    assert any("the CAGR arrow" in m for m in restated_figures([s]).get(1, []))


def test_the_checker_does_not_pass_the_wrong_rate():
    from engines.forge.validate_pptx import _chart_derived
    held = _chart_derived({"categories": ["2023", "2024", "2025", "2030 target"],
                           "series": [{"values": [842, 801, 763, 488]}]})
    assert -16.6 not in {round(v, 1) for v in held}
    assert -7.5 in {round(v, 1) for v in held}


# the reference line
@pytest.mark.parametrize("title,take,stated", [
    ("Spans run below target", "Claims sits below the company average of 4.2", 4.2),
    ("Claims has narrower spans than the average", "Claims is the narrowest unit", None)])
def test_a_reference_line_is_a_figure_the_slide_states(title, take, stated, tmp_path):
    sl = drawn(page(title, "bar", "reports", ["Underwriting", "Corporate", "Distribution", "Claims"],
                    {"Average span": [4.6, 4.5, 4.1, 3.8]}, take=take), tmp_path)
    got = marks(sl).get("ov_ValueLabel")
    if stated is None:
        assert got is None, got                                # was "Average 4.4", the plain mean of three bars
    else:
        assert got is not None and T.number(got)[0] == stated, got


# arrows, brackets, highlights
def test_two_bars_named_in_different_sentences_are_not_compared(tmp_path):
    s = page("Insurance risk uses 54% of the risk capital", "bar", "$M",
             ["Insurance risk", "Market risk", "Operational risk", "Credit risk"], {"Risk capital": [1450, 620, 340, 280]},
             take="Insurance risk needs more capital than the other three combined",
             bullets=("Operational risk, which includes cyber, uses $340M",))
    got = marks(drawn(s, tmp_path))
    assert "ov_DeltaLabel" not in got and "ov_BracketLabel" not in got, got   # was "4.3x lower"


def test_bars_added_up_in_the_words_are_not_also_compared(tmp_path):
    s = page("North and South together sell more than all other regions", "column", "$m",
             ["North", "South", "East", "West", "Islands"], {"Sales": [64, 52, 30, 22, 9]})
    got = marks(drawn(s, tmp_path))
    assert got.get("ov_BracketLabel") == "116" and "ov_DeltaLabel" not in got, got   # a "-19%" sat inside the bracket


def test_the_gap_the_slide_states_keeps_its_arrow(tmp_path):
    s = page("Brightline charges $17 a month more than Volt", "bar", "$", ["Brightline", "Tellus", "Arc", "Volt"],
             {"Monthly price": [42, 39, 35, 25]})
    assert "17" in marks(drawn(s, tmp_path)).get("ov_DeltaLabel", "")


def test_a_category_is_not_named_by_a_common_word():
    from engines.forge.chart_auto import auto_annotate
    c = page("Labour costs keep rising because it takes longer to hire", "bar", "$m",
             ["Labour", "Rent", "Energy", "IT", "Travel"], {"Cost": [90, 44, 31, 22, 9]})
    out = auto_annotate(c["chart"], c)
    assert out["highlight_categories"] == ["Labour"] and "delta" not in out   # "it" was read as the IT bar


def test_a_subtotal_is_not_the_largest_step_of_a_bridge():
    from engines.forge.chart_auto import auto_annotate
    c = {"kind": "waterfall", "unit": "$m", "categories": ["Start", "New shops", "Half year", "Closures", "End"],
         "series": [{"name": "Sales", "values": [100, 20, 120, -5, 115]}]}
    assert auto_annotate(c, {"title": "New shops add 20"})["highlight_categories"] == ["New shops"]   # was the subtotal


def test_a_fall_is_a_percentage_not_times_lower(tmp_path):
    s = page("Complaints fell to under half of last year's level", "column", "", ["2024", "2025"],
             {"Complaints": [1250, 480]}, delta={"from": "2024", "to": "2025"})
    got = marks(drawn(s, tmp_path))["ov_DeltaLabel"]
    assert got == "\u221262%", got                             # was "2.6x lower"


# a slide that reads right to left
def test_marks_stay_on_their_bars_on_an_arabic_slide(tmp_path):
    s = page("تضاعف الدخل مع نمو الاشتراكات", "stacked_column", "مليون", ["2019", "2022", "2025"],
             {"منتجات": [30, 34, 40], "اشتراكات": [10, 26, 60]}, bullets=("الاشتراكات تقود النمو",))
    sl = drawn(s, tmp_path)
    assert len([n for n in marks(sl) if re.match(r"ov_StackTotal\d", n)]) == 3
    assert not T.wrong_figures(sl), "\n".join(T.wrong_figures(sl))   # the 2025 total, 100, stood over the 2019 stack


def test_an_arabic_difference_arrow_points_at_its_bar(tmp_path):
    s = page("تراجعت الشكاوى أكثر من النصف", "column", "", ["2024", "2025"], {"الشكاوى": [1250, 480]},
             bullets=("أقل من خمسمئة شكوى",), delta={"from": "2024", "to": "2025"})
    sl = drawn(s, tmp_path)
    ch = next(T.Chart(x) for x in sl.shapes if getattr(x, "has_chart", False) and x.has_chart)
    assert T.mark_ends(sl, ch, "Delta", "") == (0, 1)


def test_a_target_above_every_bar_stays_inside_the_chart(tmp_path):
    """The line at 8 over bars of up to 6.8 was drawn through the subtitle."""
    sl = drawn(page("Spans in every function are below the target of 8", "column", "direct reports",
                    ["Operations", "Sales", "IT", "Finance", "HR"], {"Span": [6.8, 4.9, 4.4, 4.1, 3.6]},
                    take="HR has less than half the target span"), tmp_path)
    gf = next(x for x in sl.shapes if getattr(x, "has_chart", False) and x.has_chart)
    line = [sh for sh in sl.shapes if (sh.name or "").startswith("ov_ValueLine")]
    assert line and all(gf.top <= sh.top <= gf.top + gf.height for sh in line)


def test_two_bars_across_get_the_arrow_the_title_calls_for(tmp_path):
    sl = drawn(page("Labour is 22 points above transport", "bar", "%",
                    ["Labour", "Transport", "Rent", "Energy", "Marketing", "IT", "Travel"],
                    {"Share": [34, 12, 30, 22, 20, 10, 8]}, take="Labour takes the largest share"), tmp_path)
    assert "+22 pp" in marks(sl).values()
