"""0.0.37 Edita deck: a writer page whose only body is a chart with no data (slide 5, a heading over an empty page)
and a writer sensitivity table of [GAP] cells beside the model's own grid (slide 10) are dropped before render."""
from engines.forge.build import _hollow_pages

FIXED = [{"fixed": True, "archetype": "grid", "parts": [{"type": "table", "table": {
    "columns": ["WACC", "4.0%"], "rows": [["27.9%", "40.78"]]}}]}]


def test_chart_with_no_data_is_hollow():
    s = [{"archetype": "grid", "parts": [{"type": "chart", "heading": "Enterprise value split, EGP m"}]}]
    assert _hollow_pages(s, []) == {0}


def test_chart_with_data_or_words_is_kept():
    s = [{"archetype": "grid", "parts": [{"type": "chart", "chart": {"categories": ["A", "B"],
                                                                     "series": [{"values": [1, 2]}]}}]},
         {"archetype": "grid", "parts": [{"type": "chart", "heading": "x"}, {"type": "bullets", "items": ["a"]}]},
         {"archetype": "bar_takeaway", "chart": {"kind": "bar", "series": [{"name": "s", "values": [3]}]}},
         {"archetype": "grid", "parts": [{"type": "chart", "chart": {"_gap": "revenue by segment"}}]}]
    assert _hollow_pages(s, []) == set()


def test_gap_table_dropped_only_beside_a_model_table():
    gap = "[GAP: value per share]"
    s = [{"archetype": "table_focus", "table": {"columns": ["WACC", "g=4%", "g=5%"],
                                                "rows": [["25.9", gap, gap], ["27.9", gap, "40.78"]]}}]
    assert _hollow_pages(s, FIXED) == {0}
    assert _hollow_pages(s, []) == set()
    full = [{"archetype": "table_focus", "table": {"columns": ["WACC", "g=4%"], "rows": [["25.9", "44.4"]]}}]
    assert _hollow_pages(full, FIXED) == set()
