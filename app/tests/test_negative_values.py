"""Live deck, 27 Dec 2026: a shop's loss of 640, brought out in colour, was drawn as a profit of 640, and a bridge below zero
showed neither bars nor figures. A bar with a colour of its own takes nothing over from its row: it has to say itself that a
negative value keeps its fill and its side. And no axis may end before a figure it shows."""
import importlib.util
import itertools
import sys

import pytest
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


def _keeps_its_side(ch):
    """Each row of bars, and each bar with a fill of its own, says that a negative value is not turned round."""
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
    _keeps_its_side(ch)
    _inside(ch, values)
    assert _values(ch) == {"Result": values}
    assert "−" in ch.plots[0].series[0].data_labels.number_format


@pytest.mark.parametrize("across", (False, True))
@pytest.mark.parametrize("stacked", (False, True))
def test_two_rows_and_a_limit(D, stacked, across):
    p, box = _page(D)
    series = {"Budget": [900, 700, -100, -90], "Actual": LOSS, "Floor": [-300] * 4}
    ch = p.bars(box, SHOPS, series, title="Result, EUR thousand", stacked=stacked, across=across)
    _keeps_its_side(ch)
    sums = [sum(v for v in col if v < 0) for col in zip(series["Budget"], LOSS)] if stacked else LOSS
    _inside(ch, sums + [1310, -300])
    assert LOSS in _values(ch).values() and [-300] * 4 in _values(ch).values()


@pytest.mark.parametrize("name", BRIDGES)
def test_a_bridge(D, name):
    p, box = _page(D)
    steps = BRIDGES[name]
    ch = p.bridge(box, steps, title="Result, EUR m")
    _keeps_its_side(ch)
    rows = {s.name: ([v or 0 for v in s.values], s) for s in ch.plots[0].series}
    ups = [sum(v[i] for v, _ in rows.values() if v[i] > 0) for i in range(len(steps))]
    downs = [sum(v[i] for v, _ in rows.values() if v[i] < 0) for i in range(len(steps))]
    _inside(ch, [v for v in ups + downs if v])                                 # the figures too: they stand on a row of their own
    if "Change under zero" in rows:                          # a bar of no height leaves a coloured line on the axis
        assert not any(v == 0 for n in ("Change", "Change under zero") for v in rows[n][1].values if v is not None)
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
