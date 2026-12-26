"""0.0.37: the Edita deck was held as a draft by two P14 claims that were false: a DCF base value quoted inside the
range bar that brackets it, and reported revenue growth quoted in a card beside a chart of volume growth."""
from engines.forge import validate_pptx as V


def known(*facts):
    """What the check knows of the files. Without it, a figure that is not on the chart is for the reader of the finished files."""
    return V.know({}, [{"id": f"F{i}", "text": t} for i, t in enumerate(facts, 1)])["pptx"]["agreement"]


EDITA = known("Broker targets EGP 18.10 to EGP 32.70, traded EGP 15.60 to EGP 23.29", "DCF range EGP 37.85 to EGP 44.12, base value EGP 40.78")
VOLUMES = known("Volume growth in the first forecast year: cake 13%, croissants 12%, rusks 14%, wafer 15%, candy 12%", "Reported 9M2026 revenue grew 32.6% year on year")

FF = [{"series": [{"name": "Low", "values": [18.1, 15.6, 37.85]}, {"name": "Range", "values": [14.6, 7.69, 6.27]}],
       "categories": ["Broker target range", "52-week trading range", "DCF range"], "formats": []}]
VG = [{"series": [{"name": "Volume growth, first forecast year", "values": [13, 12, 14, 15, 12]}],
       "categories": ["Cake", "Croissants", "Rusks", "Wafer", "Candy"], "formats": ["0%"]}]


def test_a_value_inside_a_range_bar_is_on_the_chart():
    assert V.unplotted(FF, ["The DCF range EGP 37.85-44.12 brackets the base value of EGP 40.78"]) == []
    assert V.unplotted(FF, ["The DCF range EGP 37.85-44.12 brackets the base value of EGP 40.78"], EDITA) == []


def test_a_value_outside_every_range_bar_is_still_flagged():
    assert V.unplotted(FF, ["The DCF puts Edita at EGP 55.0 a share"], EDITA) == ["EGP 55.0"]


def test_a_figure_of_another_named_measure_is_context():
    assert V.unplotted(VG, ["Reported 9M2026 revenue grew 32.6% year on year"], VOLUMES) == []


def test_a_wrong_figure_of_the_charted_measure_is_still_flagged():
    assert V.unplotted(VG, ["Volume grows 32% in cake"], VOLUMES) == ["32%"]


def test_an_unlabelled_chart_is_still_held_to_its_text():
    """The line of 0.0.37 itself. With the figures of the files the code stops it; without them the reader gets it with the chart."""
    from engines.forge.chart_text import tables
    plain = [{"series": [{"name": "Series 1", "values": [13, 12]}], "categories": ["A", "B"], "formats": ["0%"]}]
    assert V.unplotted(plain, ["Revenue grew 32.6%"], known("Revenue grew 13% in A and 12% in B")) == ["32.6%"]
    assert V.unplotted(plain, ["Revenue grew 13%"], known("Revenue grew 13% in A and 12% in B")) == []
    assert tables(plain, ["Revenue grew 32.6%"]) == [[["in %", "A", "B"], ["Series 1", "13", "12"], ["look at", "32.6%: not on the chart", "Revenue grew 32.6%"]]]


def test_a_share_of_value_beside_a_chart_in_egp_per_share_is_another_measure():
    tor = [{"series": [{"name": "Low case", "values": [35.25, 37.85]}, {"name": "High case", "values": [47.96, 44.12]}],
            "categories": ["WACC", "Terminal growth"], "formats": []}]
    about = "Value per share, EGP, low and high case"
    files = known("WACC case EGP 35.25 to EGP 47.96, terminal growth case EGP 37.85 to EGP 44.12", "The terminal value carries 48.3% of enterprise value")
    assert V.unplotted(tor, ["The terminal value carries 48.3% of enterprise value"], files, about) == []
    assert V.unplotted(tor, ["The WACC case reaches EGP 52.10"], files, about) == ["EGP 52.10"]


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
