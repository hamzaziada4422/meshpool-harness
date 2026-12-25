"""0.0.37: the Edita deck was held as a draft by two P14 claims that were false: a DCF base value quoted inside the
range bar that brackets it, and reported revenue growth quoted in a card beside a chart of volume growth."""
from engines.forge import validate_pptx as V

FF = [{"series": [{"name": "Low", "values": [18.1, 15.6, 37.85]}, {"name": "Range", "values": [14.6, 7.69, 6.27]}],
       "categories": ["Broker target range", "52-week trading range", "DCF range"], "formats": []}]
VG = [{"series": [{"name": "Volume growth, first forecast year", "values": [13, 12, 14, 15, 12]}],
       "categories": ["Cake", "Croissants", "Rusks", "Wafer", "Candy"], "formats": ["0%"]}]


def test_a_value_inside_a_range_bar_is_on_the_chart():
    assert V.unplotted(FF, ["The DCF range EGP 37.85-44.12 brackets the base value of EGP 40.78"]) == []


def test_a_value_outside_every_range_bar_is_still_flagged():
    assert V.unplotted(FF, ["The DCF puts Edita at EGP 55.0 a share"]) == ["55.0"]


def test_a_figure_of_another_named_measure_is_context():
    assert V.unplotted(VG, ["Reported 9M2026 revenue grew 32.6% year on year"]) == []


def test_a_wrong_figure_of_the_charted_measure_is_still_flagged():
    assert V.unplotted(VG, ["Volume grows 32% in cake"]) == ["32%"]


def test_an_unlabelled_chart_is_still_held_to_its_text():
    """The page's subtitle says what the chart shows when its series is called "Series 1"."""
    from engines.forge.chart_text import misquotes
    plain = [{"series": [{"name": "Series 1", "values": [13, 12]}], "categories": ["A", "B"], "formats": ["0%"]}]
    said = misquotes(plain, ["Revenue in A grew 32.6%"], about="Revenue growth by region")
    assert [raw for raw, _v, _u in said] == ["32.6%"]
    assert misquotes(plain, ["Revenue in A grew 13%"], about="Revenue growth by region") == []


def test_a_share_of_value_beside_a_chart_in_egp_per_share_is_another_measure():
    tor = {"series": [{"name": "Low case", "values": [35.25, 37.85]}, {"name": "High case", "values": [47.96, 44.12]}],
           "categories": ["WACC", "Terminal growth"], "formats": []}
    s = {"charts": [tor], "shapes": [{"name": "role_subtitle_Subtitle", "text": "Value per share, EGP, low and high case"}]}
    assert V.unplotted(V._with_unit(s), ["The terminal value carries 48.3% of enterprise value"]) == []
    assert V.unplotted(V._with_unit(s), ["The WACC case reaches EGP 52.10"]) == ["52.10"]


def test_a_panel_beside_the_chart_is_not_held_to_it():
    chart = {"role": "chart", "name": "Chart1", "x": 0.6, "y": 2.0, "w": 8.0, "h": 2.3, "text": ""}
    side = {"role": "body", "name": "RowText", "x": 10.1, "y": 2.0, "w": 2.6, "h": 0.8, "text": "EGP 15.60 to EGP 23.29"}
    under = {"role": "body", "name": "Card", "x": 0.6, "y": 4.7, "w": 8.0, "h": 2.0, "text": "EGP 66.10 a share"}
    head = {"role": "body", "name": "Tab2", "x": 8.8, "y": 1.55, "w": 3.9, "h": 0.33, "text": "What the market prices"}
    assert V._in_chart_column({"shapes": [chart, side, under]}, side)        # commentary beside the chart
    assert not V._in_chart_column({"shapes": [chart, head, side, under]}, side)   # a panel with its own heading
    assert V._in_chart_column({"shapes": [chart, head, side, under]}, under)


def test_the_renderers_own_bar_end_labels_are_not_quotes():
    assert V._CHART_OWN_LABEL.match("ov_RangeHigh4") and V._CHART_OWN_LABEL.match("ov_MarkerLabel1")
    assert not V._CHART_OWN_LABEL.match("ov_PanelLead")
