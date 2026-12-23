"""brief_check.py asks whether a number is in the facts, not whether it stands beside the right name: two bars of a chart
with their figures swapped pass it. These tests read the labels too, and look for the named axis ends in the drawn deck."""
import csv
import json
from pathlib import Path

import pytest

SWARM = Path(__file__).parent / "fixtures" / "swarm_briefs"
DIRS = sorted(d for d in SWARM.iterdir() if (d / "data.csv").exists())


def _num(c):
    try:
        return abs(float(str(c).strip().lstrip("+$").rstrip("%x").replace(",", "")))
    except ValueError:
        return None


def _rows(f: Path) -> dict:
    """Each name in the first two columns of data.csv, with the numbers of its rows."""
    out: dict = {}
    for r in csv.reader(f.read_text(encoding="utf-8").splitlines()):
        for i, name in enumerate(r[:2]):
            if i == 0 or _num(name) is None:
                out.setdefault(name.strip(), set()).update(v for c in r[i + 1:] if (v := _num(c)) is not None)
    return out


def _all(o, key):
    if isinstance(o, dict):
        if isinstance(o.get(key), dict):
            yield o[key]
        for v in o.values():
            yield from _all(v, key)
    elif isinstance(o, list):
        for v in o:
            yield from _all(v, key)


def _wrong(slides, rows) -> tuple[int, list]:
    """How many named figures come from data.csv, and those that stand beside another name than there."""
    known, n, bad = set().union(*rows.values()), 0, []
    groups = [list(zip(c["categories"], map(_num, s["values"]))) for sl in slides for c in _all(sl, "chart") for s in c["series"]]
    groups += [[(r[0], _num(c)) for c in r[1:] if _num(c) is not None] for sl in slides for t in _all(sl, "table") for r in t["rows"]]
    for g in groups:
        g = [(name, v) for name, v in g if name in rows]
        if all(v in known for _, v in g):                    # another measure (shares, sums) under the same names is not from here
            n += len(g)
            bad += [(name, v) for name, v in g if v not in rows[name]]
    return n, bad


@pytest.mark.parametrize("d", DIRS, ids=lambda d: d.name)
def test_each_figure_from_the_data_stands_beside_its_own_name(d):
    slides = json.loads((d / "slides.json").read_text(encoding="utf-8"))
    assert _wrong(slides, _rows(d / "data.csv"))[1] == []


def test_the_labels_are_really_read():
    rows = {d.name: _rows(d / "data.csv") for d in DIRS}
    slides = {d.name: json.loads((d / "slides.json").read_text(encoding="utf-8")) for d in DIRS}
    assert sum(_wrong(slides[k], rows[k])[0] for k in rows) > 150
    k = "18_one_slide_profit_bridge"
    v = slides[k][0]["chart"]["series"][0]["values"]
    v[1], v[4] = v[4], v[1]                                  # prices and less waste: the bridge still adds up
    assert len(_wrong(slides[k], rows[k])[1]) == 2


@pytest.mark.parametrize("archetype", ["matrix_3x3", "risk_matrix"])
def test_the_named_ends_of_an_axis_are_drawn(archetype, tmp_path):
    from pptx import Presentation

    from engines.forge.render import render
    s = {"id": "s1", "node": "n1", "archetype": archetype, "title": "Start with the quick wins",
         "x_axis": {"label": "الاحتمال", "low": "منخفض", "high": "مرتفع"}, "y_axis": {"label": "Impact", "low": "Small", "high": "Large"},
         "items": [{"label": "Late supply", "x": 2, "y": 3}, {"label": "Few engineers", "x": 1, "y": 1}],
         "takeaway": {"text": "Late supply leads"}, "bullets": [{"text": "It delays every site"}]}
    r = render([s], str(tmp_path / "deck.pptx"), carry=False, density="balanced")
    assert r["errors"] == []
    drawn = {sh.text_frame.text for sl in Presentation(str(tmp_path / "deck.pptx")).slides for sh in sl.shapes if sh.has_text_frame}
    assert {"منخفض", "مرتفع", "Small", "Large"} <= drawn and not {"Low", "High"} & drawn
