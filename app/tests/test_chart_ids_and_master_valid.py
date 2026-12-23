"""A deck built on a client's master, and every chart the deck kit draws, opens in PowerPoint without "repair".

The checks of test_master_strict.py pass on most computers only because the Office schemas are not there: they are
git-ignored and fetched by hand (engines/forge/ooxml_check.py). On a computer that has them the same decks fail, for
two reasons: python-pptx numbers a chart's axes with negative ids where the format wants unsigned ones, and not every
place that draws a chart puts that right; and the Harbor Ridge test master carries an attribute (show) that a slide
layout cannot have. The same schemas ship with the Word skill, so these tests check on every computer."""
from pathlib import Path

import pytest
from pptx import Presentation

from engines.forge import master_check as MK
from engines.forge.ooxml_check import check
from engines.forge.strict import render_strict

APP = Path(__file__).resolve().parents[1]
MASTERS = APP.parent / "testkit" / "masters"
SCHEMAS = APP / "defaults" / "skills" / "anthropic-docx" / "scripts" / "office" / "schemas" / "ISO-IEC29500-4_2016"
RULES = (MASTERS / "HRC_rules.md").read_text(encoding="utf-8")
C = "{http://schemas.openxmlformats.org/drawingml/2006/chart}"
P1 = ["F1"]


def _chart(kind: str, series: list) -> dict:
    return {"id": kind, "node": "1", "archetype": "column_trend", "title": "Net profit rose from the opening to the closing year",
            "title_prov": P1, "chart": {"kind": kind, "categories": ["2022", "Price", "Volume", "2025"], "unit": "$m",
                                        "decimals": 1, "prov": P1, "series": series},
            "takeaway": {"text": "Volume is the biggest step", "prov": P1},
            "source": {"text": "Company accounts", "prov": P1}}


ONE = [{"name": "Net profit", "values": [50.0, 8.0, 12.0, 70.0]}]
TWO = [*ONE, {"name": "EBITDA", "values": [60.0, 10.0, 15.0, 85.0]}]


def _axis_ids(path) -> list[tuple[str, str]]:
    """(chart name, axis id) of every chart in a deck."""
    return [(sh.name, el.get("val")) for sl in Presentation(str(path)).slides for sh in sl.shapes
            if getattr(sh, "has_chart", False) for el in sh.chart._chartSpace.iter(f"{C}axId", f"{C}crossAx")]


@pytest.mark.parametrize("kind,series", [("waterfall", ONE), ("column", TWO), ("stacked_column", TWO), ("bar", ONE), ("line", TWO)])
def test_a_chart_on_a_clients_master_has_axis_ids_office_accepts(tmp_path, kind, series):
    out = tmp_path / "deck.pptx"
    render_strict([_chart(kind, series)], str(out), str(MASTERS / "hrc_master.potx"), RULES)
    ids = _axis_ids(out)
    assert ids, "no chart was drawn"
    assert not [i for i in ids if i[1].startswith("-")]
    charts = [p for p in check(str(out), schemas=str(SCHEMAS))["problems"] if p["part"].startswith("ppt/charts/")]
    assert charts == []


@pytest.mark.parametrize("draw", [
    lambda K, sl: K.chart(sl, 1, 1, 6, 4, ["A", "B"], [("Sales", [1, 2])]),
    lambda K, sl: K.line_chart(sl, 1, 1, 6, 4, ["A", "B"], [("Sales", [1, 2])]),
    lambda K, sl: K.waterfall(sl, 1, 1, 6, 4, [("Start", 10, "start"), ("Price", 3, "delta"), ("End", 13, "end")]),
    lambda K, sl: K.football_field(sl, 1, 1, 6, 4, [("Peers", 8, 12), ("Cash flow", 9, 14)]),
], ids=["chart", "line_chart", "waterfall", "football_field"])
def test_a_chart_of_the_deck_kit_has_axis_ids_office_accepts(tmp_path, draw):
    from engines.forge import kit as K
    prs = K.new_prs()
    draw(K, prs.slides.add_slide(prs.slide_layouts[6]))
    out = tmp_path / "kit.pptx"
    prs.save(str(out))
    ids = _axis_ids(out)
    assert ids, "no chart was drawn"
    assert not [i for i in ids if i[1].startswith("-")]


def test_a_deck_on_the_test_master_is_valid_where_the_office_schemas_are_installed(tmp_path, monkeypatch):
    """What test_master_strict.py checks, with the schemas present. The deck keeps the client's own layouts."""
    monkeypatch.setenv("FORGE_OOXML_SCHEMAS", str(SCHEMAS))
    out = tmp_path / "deck.pptx"
    render_strict([_chart("column", TWO)], str(out), str(MASTERS / "hrc_master.potx"), RULES)
    said = MK.plain(MK.check(str(out), str(MASTERS / "hrc_master.potx"), RULES), 40)
    assert "technical problem" not in said and "could not be checked for validity" not in said, said
