"""0.0.34 deck visuals: shares drawn as the idea they carry, figures with icons, bare template numbers."""
import os

from engines.forge import libcheck, library_pick as LP, parts as P, render as R


def test_shares_of_one_whole_become_a_doughnut_not_mixed_measures():
    c = {"kind": "bar", "categories": ["Ice", "Groundwater", "Surface"], "unit": "% of fresh water",
         "series": [{"name": "Share", "values": [68, 30, 1.2]}]}
    assert R.chart_problems(c)                              # the ratio rule on its own turns it down
    pw = R.part_whole(c)
    assert pw["kind"] == "doughnut" and pw["unit"] == "%" and not R.chart_problems(pw)
    assert pw["categories"] == ["Ice", "Groundwater", "Surface"]   # 99.2: rounding, no "Rest" slice


def test_a_lone_share_gets_the_rest_of_the_whole_and_zero_slices_go():
    pw = R.part_whole({"kind": "column", "categories": ["Land plants", "Oceans"], "unit": "%",
                       "series": [{"name": "Share", "values": [99, 0]}]})
    assert pw["categories"] == ["Land plants", "Rest"] and pw["series"][0]["values"] == [99, 1]
    pw = R.part_whole({"kind": "column", "categories": ["Ocean", "Fresh"], "unit": "%",
                       "series": [{"name": "Share", "values": [90, 0]}]})
    assert pw["categories"] == ["Ocean", "Rest"] and pw["series"][0]["values"] == [90, 10]


def test_growth_rates_and_separate_wholes_are_not_part_of_a_whole():
    assert R.part_whole({"kind": "bar", "categories": ["A", "B"], "unit": "%",
                         "series": [{"name": "Revenue growth", "values": [60, 30]}]}) is None
    assert R.part_whole({"kind": "bar", "categories": list("ABCD"), "unit": "% of land",
                         "series": [{"name": "Share", "values": [48, 40, 37, 20]}]}) is None


def test_shares_of_different_wholes_are_progress_bars_on_a_full_track():
    sb = R.share_bars({"kind": "bar", "categories": list("ABCD"), "unit": "% of global land",
                       "series": [{"name": "Share", "values": [48, 40, 37, 20]}]})
    assert [it["value"] for it in sb] == ["48%", "40%", "37%", "20%"] and sb[0]["share"] == 0.48
    os.environ["MH_SHARE_BARS"] = "0"
    try:
        assert R.share_bars({"kind": "bar", "categories": list("AB"), "unit": "%",
                             "series": [{"name": "S", "values": [80, 70]}]}) is None
    finally:
        del os.environ["MH_SHARE_BARS"]


def test_concept_forms_follow_the_data():
    form, items = P.concept_form({"kind": "column", "categories": ["Land plants", "Oceans"], "unit": "%",
                                  "series": [{"name": "Water released", "values": [99, 0]}]})
    assert form == "waffle" and [it["value"] for it in items] == ["99%", "1%"]
    form, items = P.concept_form({"kind": "bar", "categories": ["Ocean (salt water)", "Fresh water"],
                                  "unit": "% of all water", "series": [{"name": "Share", "values": [97, 2.5]}]})
    assert form == "area" and items[0]["value"] == "97%" and items[0]["label"] == "Ocean"
    assert P.concept_form({"kind": "bar", "categories": ["A", "B"], "unit": "%",
                           "series": [{"name": "Share", "values": [55, 45]}]}) is None   # not a sliver: a chart


def test_a_percent_of_unit_reads_as_a_plain_percent():
    st = R.stat_stack({"kind": "bar", "categories": ["Ocean"], "unit": "% of all water",
                       "series": [{"name": "Share", "values": [97]}]})
    assert st["items"][0]["value"].replace(" ", "") == "97%"


def test_template_numbers_keep_no_template_words():
    assert [LP._numbered(t, 3) for t in ("Step 1", "01.", "(1)", "Phase 01")] == ["3", "03.", "(3)", "03"]


def test_an_empty_block_loses_only_when_the_native_is_fuller():
    base = {"findings": [], "gray": 0, "ghost": 0, "sizes": [], "hidden": 0, "gray_text": 0, "missing": 0,
            "scale": {"words": 18, "figures": 28, "floor": 10}}
    assert any("empty" in w for w in libcheck.verdict({**base, "empty": 0.2}, {**base, "empty": 0.1}))
    assert any("empty block" in w for w in libcheck.verdict({**base, "empty": 0.16}, {**base, "empty": 0.13}))
    assert not libcheck.verdict({**base, "empty": 0.2}, {**base, "empty": 0.2})


def test_unrelated_figures_are_never_slices_of_a_whole():
    from engines.forge import ringviz
    stats = {"type": "stats", "items": [{"value": "30%", "label": "of aquifers"},
                                        {"value": "170,000", "label": "wells"}, {"value": "1,693", "label": "systems"}]}
    note = {"type": "callout", "lead": "Why it matters"}
    out = ringviz.as_ring([stats, note])
    assert out[0]["type"] == "focus" and out[0]["share"]["value"] == "30%" and len(out[0]["base"]) == 2
    assert out[0]["note"] is note
    counts = {"type": "stats", "items": [{"value": "170,000", "label": "a"}, {"value": "1,693", "label": "b"}]}
    assert ringviz.as_ring([counts]) == [counts]          # no share to picture: the figures row stays


def test_summary_is_drawn_natively_with_its_claims_on_the_chevrons():
    s = {"archetype": "executive_summary", "points": [{"lead": "A"}, {"lead": "B"}, {"lead": "C"}]}
    assert LP.native_best(s)                               # read as a summary, for a client's own page of one (0.0.53)
    os.environ["MH_SUMMARY_FLOW"] = "0"
    try:
        assert LP.units_of(dict(s)) is None or LP.units_of(dict(s))[0] == "summary"
    finally:
        del os.environ["MH_SUMMARY_FLOW"]
