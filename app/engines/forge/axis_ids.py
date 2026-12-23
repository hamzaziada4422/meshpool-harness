"""Chart axis ids that Office accepts. python-pptx's chart templates number the axes with negative ids; the format wants
unsigned ones, and Office may offer to repair the file. Called after each chart is added.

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


def positive_axis_ids(chart) -> None:
    """The same for a python-pptx chart."""
    positive_ids(chart._chartSpace)
