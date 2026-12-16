"""0.0.37: the Edita deck drew its football field twice, once by the writer and once from the workbook."""
from engines.forge.build import _repeats_model_page

FF = {"archetype": "football_field", "fixed": True,
      "chart": {"categories": ["52-week range", "Broker target range", "DCF (WACC and growth range)"]}}


def test_a_writer_football_field_with_the_model_methods_goes():
    mine = {"archetype": "football_field", "chart": {"categories": ["Broker target range", "52-week range",
                                                                    "DCF (WACC and growth range)"]}}
    assert _repeats_model_page([{"archetype": "grid"}, mine], [FF]) == {1}


def test_a_different_exhibit_stays():
    other = {"archetype": "football_field", "chart": {"categories": ["Peer A", "Peer B"]}}
    bridge = {"archetype": "waterfall_bridge", "chart": {"categories": ["52-week range", "Broker target range"]}}
    assert _repeats_model_page([other, bridge], [FF]) == set()
