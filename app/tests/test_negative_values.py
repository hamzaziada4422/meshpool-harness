"""Live deck, 27 Dec 2026: a shop's loss of 640, brought out in colour, was drawn as a profit of 640, and a bridge below zero
showed neither bars nor figures. A bar with a colour of its own takes nothing over from its row: it has to say itself that a
negative value keeps its fill and its side. And no axis may end before a figure it shows."""
import importlib.util
import itertools
import sys
import tempfile

import pytest
from pptx.enum.chart import XL_TICK_LABEL_POSITION
from pptx.oxml.ns import qn

from meshpool_harness import config as C

SHOPS = ["Dublin", "Galway", "Cork", "Online"]
LOSS = [1310, 720, -640, -265]
ALL_LOSS = [-1310, -720, -640, -265]
BRIDGES = {
    "below zero up to nothing": [("2026", -0.64), ("Needed", 0.64), ("Breakeven", 0)],
    "below zero all along": [("2025", -5.0), ("Price", -1.5), ("Cost", 2.0), ("2026", -4.5)],
    "from profit to loss": [("2025", 3.0), ("Price", -5.0), ("Cost", 1.0), ("2026", -1.0)],
    "from loss to profit": [("2025", -3.0), ("Price", 5.0), ("Cost", -1.0), ("2026", 1.0)],
    "with a subtotal": [("Sales", 4.0), ("Cost", -6.0), ("Gross", -2.0, "total"), ("Other", -1.0), ("Net", -3.0)],
    "a step of nothing": [("2025", 0), ("Price", 0), ("Cost", 2.0), ("2026", 2.0)],
    "nothing at all": [("2025", 0), ("Price", 0), ("2026", 0)],
    "above zero": [("Budget", 10.5), ("Price", -1.6), ("Cost", 0.8), ("Actual", 9.7)],
}


@pytest.fixture(scope="module")
def D():
    spec = importlib.util.spec_from_file_location("deck_negative", C.APP / "defaults" / "skills" / "slides" / "deck.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["deck_negative"] = mod
    spec.loader.exec_module(mod)
    return mod


def _page(D):
    d = D.Deck()
    p = d.page("Two shops lose money", source="Case")
    return p, p.body


def _bars(ch):
    return ch._chartSpace.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))


def _keeps_its_side(ch, page=None):
    """Each row of bars, and each bar with a fill of its own, says that a negative value is not turned round."""
    if page is not None:                                    # it is said when the deck is saved, whoever drew the chart
        with tempfile.TemporaryDirectory() as d:
            page.deck.save(d + "/x.pptx")
    assert _bars(ch)
    for ser in _bars(ch):
        for owner in [ser, *ser.findall(qn("c:dPt"))]:
            own = owner.find(qn("c:invertIfNegative"))
            assert own is not None and own.get("val") == "0", owner.tag
        for pt in ser.findall(qn("c:dPt")):                 # the order the schema asks for
            order = [c.tag for c in pt]
            assert order.index(qn("c:idx")) < order.index(qn("c:invertIfNegative")) < order.index(qn("c:spPr"))


def _inside(ch, values):
    axis = ch.value_axis
    low, high = axis.minimum_scale, axis.maximum_scale
    assert low is None or low <= min(values), (low, min(values))
    assert high is None or high >= max(values), (high, max(values))
    assert low is None or high is None or low < high


def _values(ch):
    return {s.name: list(s.values) for s in itertools.chain.from_iterable(p.series for p in ch.plots)}


@pytest.mark.parametrize("across", (False, True))
@pytest.mark.parametrize("stacked", (False, True))
@pytest.mark.parametrize("highlight", (None, "Cork", 2, ["Cork", "Online"], SHOPS))
@pytest.mark.parametrize("values", (LOSS, ALL_LOSS))
def test_one_row_of_bars(D, values, highlight, stacked, across):
    p, box = _page(D)
    ch = p.bars(box, SHOPS, {"Result": values}, title="Result, EUR thousand", highlight=highlight, stacked=stacked, across=across)
    _keeps_its_side(ch, p)
    _inside(ch, values)
    assert _values(ch) == {"Result": values}
    assert "−" in ch.plots[0].series[0].data_labels.number_format


@pytest.mark.parametrize("across", (False, True))
@pytest.mark.parametrize("stacked", (False, True))
def test_two_rows_and_a_limit(D, stacked, across):
    p, box = _page(D)
    series = {"Budget": [900, 700, -100, -90], "Actual": LOSS, "Floor": [-300] * 4}
    ch = p.bars(box, SHOPS, series, title="Result, EUR thousand", stacked=stacked, across=across)
    _keeps_its_side(ch, p)
    sums = [sum(v for v in col if v < 0) for col in zip(*(series.values() if stacked else [LOSS]))]
    _inside(ch, sums + [1310, -300])
    assert LOSS in _values(ch).values()
    if stacked:                                                                # all that is given for a stack is a part of it
        assert _values(ch)["Floor"] == [-300] * 4
    elif across:                                                               # no line chart lies down: the limit is a drawn line with its name and figure
        assert [s.text_frame.text.replace("\u00a0", " ") for g in p.slide.shapes if g.shape_type == 6 for s in g.shapes if s.name == "Limit" and s.has_text_frame] == ["Floor −300"]
    else:
        assert [-300] * 4 in _values(ch).values()


@pytest.mark.parametrize("name", BRIDGES)
def test_a_bridge(D, name):
    p, box = _page(D)
    steps = BRIDGES[name]
    ch = p.bridge(box, steps, title="Result, EUR m")
    _keeps_its_side(ch, p)
    rows = {s.name: ([v or 0 for v in s.values], s) for s in ch.plots[0].series}
    ups = [sum(v[i] for v, _ in rows.values() if v[i] > 0) for i in range(len(steps))]
    downs = [sum(v[i] for v, _ in rows.values() if v[i] < 0) for i in range(len(steps))]
    _inside(ch, [v for v in ups + downs if v])                                 # the figures too: they stand on a row of their own
    for n in {"Change", "Change under zero"} & set(rows):    # a bar of no height leaves a coloured line on the axis
        assert 0 not in list(rows[n][1].values)
    label = rows["Label"][1]
    said = [label.points[i].data_label.text_frame.text for i in range(len(steps))]
    assert all(("−" in t) == (st[1] < 0) for t, st in zip(said, steps)), said


@pytest.mark.parametrize("steps", (BRIDGES["below zero up to nothing"], BRIDGES["below zero all along"]))
def test_the_figure_of_a_bar_that_hangs_down_stands_under_it(D, steps):
    p, box = _page(D)
    ch = p.bridge(box, steps, title="Result, EUR m")
    label = next(s for s in ch.plots[0].series if s.name == "Label")
    assert all(v < 0 for v in label.values), list(label.values)


@pytest.mark.parametrize("values", ([-10.0, -10.0, -10.0], [-10.0, -7.0, -5.0], [4.0, -2.0, -6.0], [-6.0, -2.0, 4.0], [-0.5, 0.0, -0.2],
                                    [0.0, 0.0, 0.0], [10.0, 10.0, 10.0]))
def test_a_line(D, values):
    p, box = _page(D)
    ch = p.line(box, ["2024", "2025", "2026"], {"Result": values}, title="Result, EUR m")
    _inside(ch, values)
    assert _values(ch) == {"Result": values}


def test_the_figure_of_a_line_says_minus_as_the_bars_do(D):
    p, box = _page(D)
    ch = p.line(box, ["2024", "2025", "2026"], {"Result": [4.0, -2.0, -6.0]}, title="Result, EUR m")
    fmts = {e.get("formatCode") for e in ch._chartSpace.iter(qn("c:numFmt")) if e.get("sourceLinked") == "0"}
    assert fmts and all("−" in f for f in fmts), fmts


@pytest.mark.parametrize("fmt, said", (("0.0%", '0.0%;"−"0.0%'), ("[Blue]0.0%", '[Blue]0.0%;[Blue]"−"0.0%'), ("[Color 10]#,##0", '[Color 10]#,##0;[Color 10]"−"#,##0'),
                                       ("[$€-407]0.0", '[$€-407]0.0;"−"[$€-407]0.0'), ("0.0;(0.0)", "0.0;(0.0)"), ("[>=1000]#,##0", "[>=1000]#,##0"), ("[>=0]0.0%", '[>=0]0.0%;"−"0.0%'), (" [Blue]0.0%", ' [Blue]0.0%; [Blue]"−"0.0%')))
def test_the_minus_sign_leaves_the_number_format_whole(D, fmt, said):
    """A colour stands first in its part of the format: with the sign before it LibreOffice drops the whole format, 24.0% became 0.24."""
    assert D._minus(fmt) == said


@pytest.mark.parametrize("group", (False, True))
def test_a_chart_the_script_draws_itself(D, group):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import XL_CHART_TYPE
    p, box = _page(D)
    data = CategoryChartData()
    data.categories = SHOPS
    data.add_series("Result", LOSS)
    frame = p.slide.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, 0, 0, 4000000, 3000000, data)
    frame.chart.plots[0].series[0].points[2].format.fill.solid()
    if group:
        p.slide.shapes.add_group_shape()._element.append(frame._element)
    drawn = p.bars(box, SHOPS, {"Result": LOSS}, title="Result, EUR thousand")
    drawn.plots[0].series[0].points[3].format.fill.solid()
    _keeps_its_side(frame.chart, p)
    _keeps_its_side(drawn)


def test_a_level_line_above_zero_keeps_its_axis(D):
    assert D._axis(0.05, 0.05, "0.00%") == (0.04, 0.052, 0.002)


# ---------------------------------------------------------------------------------------------- the app's own engine
def _drawn(chart, tmp_path, arch="column_trend"):
    from pptx import Presentation

    from engines.forge import render as R
    slide = {"archetype": arch, "id": "s", "node": "1", "title": "Two shops lose money", "title_prov": ["F1"],
             "chart": dict(chart, prov=["F1"]), "takeaway": {"text": "Two shops lose money", "prov": ["F1"]},
             "bullets": [{"text": "Cork lost a customer", "prov": ["F1"]}, {"text": "Online is young", "prov": ["F1"]}],
             "source": "Source: company accounts"}
    out = tmp_path / "d.pptx"
    R.render([slide], str(out))
    return [s.chart for sl in Presentation(str(out)).slides for s in sl.shapes if getattr(s, "has_chart", False)]


ENGINE = {kind + (" highlighted" if hl else ""): {
    "kind": kind, "categories": SHOPS, "highlight_categories": hl,
    "series": [{"name": "Result", "values": LOSS}]}
    for kind in ("column", "bar", "diverging_bar") for hl in ([], ["Cork"])}       # it lists stacks with losses in words
ENGINE["waterfall"] = {"kind": "waterfall", "categories": ["Sales", "Cost", "Gross", "Other", "Net"], "totals": [0, 2, 4],
                       "series": [{"name": "Result", "values": [4, -6, -2, -1, -3]}]}


@pytest.mark.parametrize("name", ENGINE)
def test_the_engine(name, tmp_path):
    charts = [c for c in _drawn(ENGINE[name], tmp_path) if _bars(c)]
    assert charts
    for ch in charts:
        _keeps_its_side(ch)


@pytest.mark.parametrize("stacked", (False, True))
@pytest.mark.parametrize("values", (LOSS, ALL_LOSS))
@pytest.mark.parametrize("other", ([-50, 40, -30, 20], [-1310, -700, 900, 265]))
def test_columns_beside_a_line(tmp_path, values, stacked, other):
    rows = [{"name": "Result", "values": values}] + [{"name": "Other", "values": other}] * stacked
    ch, = _drawn({"kind": "combo", "categories": SHOPS, "stacked": stacked, "series": rows + [{"name": "Margin", "kind": "line", "unit": "%", "values": [5, 4, -3, -2]}]}, tmp_path)
    _keeps_its_side(ch)
    axis = next(a for a in ch._chartSpace.iter(qn("c:valAx")) if a.find(qn("c:axId")).get("val") != "70002").find(qn("c:scaling"))
    low, high = (float(axis.find(qn("c:" + t)).get("val")) for t in ("min", "max"))
    sums = [sum(v for v in col if v < 0) for col in zip(*[r["values"] for r in rows])]
    tops = [sum(v for v in col if v > 0) for col in zip(*[r["values"] for r in rows])]
    assert low < min(sums) and high >= max(tops)             # a stack is as high as what is over zero in it


KIT = {"below zero": [("2025", -5, "start"), ("Price", -2, "delta"), ("2026", -7, "end")],
       "through zero": [("2025", 3, "start"), ("Price", -5, "delta"), ("Cost", 1, "delta"), ("2026", -1, "end")],
       "back above": [("2025", -3, "start"), ("Price", 5, "delta"), ("2026", 2, "end")],
       "above zero": [("2025", 3, "start"), ("Price", -1, "delta"), ("2026", 2, "end")]}


@pytest.mark.parametrize("name", KIT)
def test_the_waterfall_of_the_deck_kit(name):
    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    ch = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, KIT[name])
    rows = {s.name: [v or 0 for v in s.values] for s in ch.plots[0].series}
    at = 0
    for i, (_, v, kind) in enumerate(KIT[name]):
        lo, hi = sorted((0, v) if kind != "delta" else (at, at + v))
        at = v if kind != "delta" else at + v
        seen = [r[i] for n, r in rows.items() if n != "base"]
        assert sum(map(abs, seen)) == abs(hi - lo)           # the bar is as long as its figure
        up, down = (sum(x for x in [rows["base"][i], *seen] if (x > 0) == above) for above in (True, False))
        assert (up, down) == (max(0, hi), min(0, lo)), (name, i)
    assert not any(0 in list(s.values) for s in ch.plots[0].series if s.name != "base")          # a bar of no height leaves a line
    if min(map(min, rows.values())) < 0:
        assert ch.category_axis.tick_label_position == XL_TICK_LABEL_POSITION.LOW
        _inside(ch, [min(map(min, rows.values()))])
    said = [t for t in ("".join(x.text for x in lab.iter(qn("a:t"))) for lab in ch._chartSpace.iter(qn("c:dLbl"))) if t]
    assert sorted(said) == sorted(f"{v:,.1f}".replace("-", "−") for _, v, _ in KIT[name])
    _keeps_its_side(ch)


def test_the_waterfall_of_the_deck_kit_keeps_the_figure_it_was_given():
    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    ch = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, [("2025", 0.3, "start"), ("Price", -0.1, "delta"), ("Cost", 0.7, "delta"), ("2026", 0.9, "end")])
    rows = {s.name: list(s.values) for s in ch.plots[0].series}
    assert rows["Decrease"][1] == 0.1 and rows["Increase"][2] == 0.7


BREAKEVEN = [("2025", 0.3), ("Price", -0.1), ("Cost", -0.2), ("2026", 0)]
LEDGER = [("Opening", 10000000.04), ("Wages", -3333333.01), ("Suppliers", -6666667.03), ("Closing", 0)]
SWEEP = [("Opening", 0.1), ("Receipts", 0.2), ("Sweep", -(0.1 + 0.2)), ("Closing", 0)]          # the sweep worked out by the script: 0.30000000000000004


@pytest.mark.parametrize("bridge", (BREAKEVEN, LEDGER, SWEEP))
def test_a_waterfall_to_nothing_ends_at_nothing(D, bridge):
    """0.3 - 0.1 - 0.2 leaves -0.00000000000000003 in a computer: a tiny loss, and "-0.0" under it."""
    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    steps = [(n, v, "delta" if 0 < i < 3 else "start" if not i else "end") for i, (n, v) in enumerate(bridge)]
    p, box = _page(D)
    for ch in (kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, steps), p.bridge(box, bridge, title="Result, EUR m")):
        assert not [s.name for s in ch.plots[0].series if "zero" in s.name]
        assert all(abs(v - round(v, 2)) < 1e-6 and abs(v) > 1e-6 for s in ch.plots[0].series if s.name != "Label" for v in s.values if v), [list(s.values) for s in ch.plots[0].series]
        assert not [v for s in ch.plots[0].series if s.name != "Label" for v in list(s.values)[-1:] if v]
        assert "−0.0" not in "".join(t.text for t in ch._chartSpace.iter(qn("a:t")))


def test_a_waterfall_that_touches_nothing_goes_on_as_before():
    """0.9 - 0.3 - 0.6 is drawn as nothing, but what comes after it is added to the total as it was: 0.75, written 0.8."""
    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    steps = [("Opening", 0.9), ("Costs", -0.3), ("Sweep", -0.6), ("Refund", 0.1), ("Receipts", 0.7), ("Tax", -0.05), ("Closing", None)]
    ch = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, [(n, v, "start" if not i else "end" if v is None else "delta") for i, (n, v) in enumerate(steps)])
    said = [t.text for t in ch._chartSpace.iter(qn("a:t"))]
    assert "0.8" in said and "−0.0" not in said and not [s.name for s in ch.plots[0].series if "zero" in s.name]


def test_a_small_balance_of_large_amounts_is_kept(D):
    """100 billion in, nearly all of it out: the 0.25 that stays is a balance, not a rest of the computer's own rounding."""
    from pptx import Presentation

    from engines.forge import kit
    steps = [("Opening", 100_000_000_000.00), ("Settled", -99_999_999_999.85), ("Adjusted", 0.10), ("Funded", 40_000_000_000.00), ("Closing", 40_000_000_000.25)]
    prs = Presentation()
    p, box = _page(D)
    k = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, [(n, v, "start" if not i else "end" if i == 4 else "delta") for i, (n, v) in enumerate(steps)])
    assert abs(list(k.plots[0].series)[1].values[4] - 40_000_000_000.25) < 1e-3
    b = p.bridge(box, steps, title="Cash, EUR")
    assert any(abs(s.values[2] or 0) > 0.09 for s in b.plots[0].series if s.name not in ("Label", "Below"))


def test_the_kits_waterfall_takes_decimals_that_may_not_meet_a_float():
    import decimal

    from pptx import Presentation

    from engines.forge import kit
    D_ = decimal.Decimal
    with decimal.localcontext() as c:
        c.traps[decimal.FloatOperation] = True
        slide = Presentation()
        kit.waterfall(slide.slides.add_slide(slide.slide_layouts[6]), 1, 1, 6, 4, [("Opening", D_("1.00"), "start"), ("Receipts", D_("0.15"), "delta"), ("Closing", None, "end")])


def test_the_kits_waterfall_rounds_exact_amounts_as_before():
    """1.00 and 0.15 as decimals make 1.15, written 1.2. As a computer's own fraction 1.15 is a little less, and would be 1.1."""
    from decimal import Decimal

    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    ch = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4,
                       [("Opening", Decimal("1.00"), "start"), ("Receipts", Decimal("0.15"), "delta"), ("Closing", None, "end")])
    assert "1.2" in [t.text for t in ch._chartSpace.iter(qn("a:t"))]


def test_a_bridge_keeps_every_digit_of_its_figures(D):
    from pptx import Presentation

    from engines.forge import kit
    p, box = _page(D)
    ch = p.bridge(box, [("Opening", 10.1234567894), ("No change", 0), ("Closing", 10.1234567894)], title="Cash, USD bn")
    assert not any(v for s in ch.plots[0].series if s.name.startswith("Change") for v in [list(s.values)[1]])
    prs = Presentation()
    ch = kit.waterfall(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, [("Opening", 10.3, "start"), ("In", 0.1500000001, "delta"), ("Closing", 0, "end")])
    assert "10.5" in [t.text for t in ch._chartSpace.iter(qn("a:t"))]


def test_the_bars_of_the_deck_kit_take_values_that_can_be_read_once():
    from pptx import Presentation

    from engines.forge import kit
    prs = Presentation()
    ch = kit.chart(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, iter(["Jan", "Feb"]), iter([("Profit", iter([12, -7]))]))
    _inside(getattr(ch, "chart", ch), [12, -7])


@pytest.mark.parametrize("stacked", (False, True))
@pytest.mark.parametrize("across", (False, True))
@pytest.mark.parametrize("values", (LOSS, ALL_LOSS, [1310, 720, 640, 265]))
def test_the_bars_of_the_deck_kit(values, across, stacked):
    from pptx import Presentation
    from pptx.dml.color import RGBColor

    from engines.forge import kit
    prs = Presentation()
    ch = kit.chart(prs.slides.add_slide(prs.slide_layouts[6]), 1, 1, 6, 4, SHOPS, [("Result", values)], horizontal=across, stacked=stacked,
                   point_colors=[RGBColor(1, 2, 3)] * 4)
    ch = getattr(ch, "chart", ch)
    kit.every_chart(prs)
    _keeps_its_side(ch)
    _inside(ch, values)
    assert (ch.value_axis.minimum_scale == 0) == (min(values) >= 0)
    if min(values) < 0:
        assert ch.category_axis.tick_label_position == XL_TICK_LABEL_POSITION.LOW


def test_a_remark_in_the_file_changes_nothing(D, tmp_path):
    from lxml import etree

    from engines.forge.axis_ids import own_side
    p, box = _page(D)
    ch = p.bars(box, SHOPS, {"Result": LOSS}, title="Result, EUR thousand")
    for save in (lambda: p.deck.save(str(tmp_path / "remark.pptx")), lambda: own_side(ch._chartSpace)):
        ser = _bars(ch)[0]
        for old in ser.findall(qn("c:invertIfNegative")):
            ser.remove(old)
        ser.find(qn("c:idx")).addnext(etree.Comment("checked"))
        save()
        order = [c.tag for c in ser]
        assert order.index(qn("c:spPr")) + 1 == order.index(qn("c:invertIfNegative"))


def test_a_row_without_anything_in_it_does_not_end_the_save():
    from lxml import etree

    from engines.forge.axis_ids import own_side
    root = etree.fromstring('<c:barChart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart"><c:ser/><c:ser><c:dPt/></c:ser></c:barChart>')
    own_side(root)
    assert len(root.findall(".//" + qn("c:invertIfNegative"))) == 3


# -------------------------------------------------------------------------------------------------------- workbooks
def _book_sides(path):
    import zipfile

    from lxml import etree
    with zipfile.ZipFile(path) as z:
        roots = [etree.fromstring(z.read(n)) for n in z.namelist() if n.startswith("xl/charts/chart")]
    return [own.get("val") if own is not None else None for r in roots for ser in r.findall(".//" + qn("c:barChart") + "/" + qn("c:ser"))
            for own in [ser.find(qn("c:invertIfNegative"))]]


def test_a_workbook_the_app_builds(tmp_path):
    from engines.sheets import builder as B
    wb = B._Book()
    ws = wb.active
    for row in (["Shop", "Result"], ["Dublin", 1310], ["Cork", -640]):
        ws.append(row)
    B.chart(ws, "bar", (2, 1, 2, 3), (1, 2, 1, 3), "D2", "Result")
    wb.save(tmp_path / "b.xlsx")
    assert _book_sides(tmp_path / "b.xlsx") == ["0"]


def test_a_chart_on_a_sheet_of_its_own_and_one_from_the_helper_alone(tmp_path):
    import openpyxl
    from openpyxl.chart import BarChart, Reference

    from engines.sheets import builder as B
    for book in (B._Book(), openpyxl.Workbook()):
        ws = book.active
        for row in (["Shop", "Result"], ["Dublin", 1310], ["Cork", -640]):
            ws.append(row)
        if isinstance(book, B._Book):
            ch = BarChart()
            ch.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
            book.create_chartsheet("Results").add_chart(ch)
        else:
            B.chart(ws, "bar", (2, 1, 2, 3), (1, 2, 1, 3), "D2", "Result")
        book.save(tmp_path / "c.xlsx")
        assert _book_sides(tmp_path / "c.xlsx") == ["0"]


@pytest.mark.parametrize("asked", (None, True, False))
def test_the_picture_of_a_chart_in_any_workbook(asked, tmp_path):
    import openpyxl
    from openpyxl.chart import BarChart, LineChart, Reference

    from meshpool_harness.ui import sheet_charts
    wb = openpyxl.Workbook()
    ws = wb.active
    for row in (["Shop", "Result"], ["Dublin", 1310], ["Cork", -640]):
        ws.append(row)
    ch, line = BarChart(), LineChart()
    for c in (ch, line):
        c.add_data(Reference(ws, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    ch.series[0].invertIfNegative = asked
    ch += line
    ws.add_chart(ch, "D2")
    wb.save(tmp_path / "u.xlsx")
    assert sheet_charts._alone(tmp_path / "u.xlsx", tmp_path / "out.xlsx") == 1
    assert _book_sides(tmp_path / "out.xlsx") == ["0"]
