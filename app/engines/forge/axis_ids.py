"""What python-pptx leaves out of a chart. Its templates number the axes with negative ids; the format wants unsigned ones,
and Office may offer to repair the file. And they do not say that a negative bar keeps its fill and its side: LibreOffice
26.2 then draws a loss of 640 as a profit of 640. Called after each chart is added, and for the whole deck at save.

It needs nothing but the chart's XML: the deck kit (kit.py) also runs inside a script of the model's, where neither the
app's other modules nor their packages can be counted on."""
from __future__ import annotations

_C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"


def positive_ids(root) -> None:
    """Give every negative axis id under a chart's XML root a positive one; an axis and what refers to it stay together."""
    seen: dict[str, str] = {}
    for el in root.iter(f"{_C}axId", f"{_C}crossAx"):
        v = el.get("val")
        if v and v.startswith("-"):
            el.set("val", seen.setdefault(v, str(50000 + 1000 * len(seen) + abs(int(v)) % 1000)))


def own_side(root, always: bool = False) -> None:
    """Every row of bars under a chart's XML root, and every bar with a fill of its own, says that a negative value is not
    inverted, unless it says something already. always: also where it asks for the opposite, for a picture only."""
    for bars in root.iter(f"{_C}barChart", f"{_C}bar3DChart"):
        for ser in bars.findall(f"{_C}ser"):
            for el in [ser, *ser.findall(f"{_C}dPt")]:
                own = el.find(f"{_C}invertIfNegative")
                if own is not None:
                    own.set("val", "0" if always else own.get("val", "1"))
                else:
                    before = {f"{_C}{t}" for t in ("idx", "order", "tx") + (("spPr",) if el is ser else ())}       # the schema's order
                    el.insert(max((i + 1 for i, c in enumerate(el) if c.tag in before), default=0), el.makeelement(f"{_C}invertIfNegative", {"val": "0"}))


def positive_axis_ids(chart) -> None:
    """Both for a python-pptx chart."""
    positive_ids(chart._chartSpace)
    own_side(chart._chartSpace)


def sheet_side(chart, always: bool = False) -> None:
    """own_side for a chart openpyxl holds. always: also where the file asks for the opposite, for a picture only."""
    for part in getattr(chart, "_charts", None) or [chart]:         # a chart of bars and lines holds both
        if getattr(part, "tagname", "") in ("barChart", "bar3DChart"):
            for ser in part.series:
                for el in [ser, *(ser.dPt or [])]:
                    if always or el.invertIfNegative is None:
                        el.invertIfNegative = False


def every_chart(prs) -> None:
    """Both for every chart of a deck, at save: bars get their own fill after the chart was added."""
    def charts(shapes):
        for sh in shapes:
            if getattr(sh, "has_chart", False):
                yield sh.chart
            elif hasattr(sh, "shapes"):
                yield from charts(sh.shapes)
    for sl in prs.slides:
        for ch in charts(sl.shapes):
            positive_axis_ids(ch)
