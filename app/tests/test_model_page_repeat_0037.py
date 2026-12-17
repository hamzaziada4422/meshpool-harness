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


def test_a_grid_bridge_part_and_a_renamed_football_field_repeat_the_model_pages():
    """0.0.37 Edita deck v9: the writer drew the EV-to-equity bridge as a chart part on a grid page, and its own
    football field named the methods '52-week trading range' and 'DCF base case (...)'."""
    from engines.forge.build import _repeats_model_page
    fixed = [{"fixed": True, "archetype": "football_field", "chart": {"kind": "range", "categories": [
                 "DCF (WACC and growth range)", "52-week range", "Broker target range"]}},
             {"fixed": True, "archetype": "waterfall_bridge", "chart": {"kind": "waterfall", "categories": [
                 "Enterprise value", "Debt", "Cash", "Equity value"]}}]
    writer = [{"archetype": "football_field", "chart": {"kind": "range", "categories": [
                  "DCF base case (WACC 27.9%)", "52-week trading range", "Broker target range"]}},
              {"archetype": "grid", "parts": [{"type": "chart", "chart": {"kind": "waterfall", "categories": [
                  "Enterprise value", "Debt", "Cash", "Equity value"]}}, {"type": "bullets", "items": ["x"]}]},
              {"archetype": "grid", "parts": [{"type": "chart", "chart": {"kind": "column", "categories": [
                  "Enterprise value", "Debt", "Cash"]}}]},
              {"archetype": "football_field", "chart": {"kind": "range", "categories": [
                  "Peer EV/EBITDA", "Precedent transactions"]}}]
    assert _repeats_model_page(writer, fixed) == {0, 1}
