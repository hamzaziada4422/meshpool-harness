"""A deck built on a client's master, and every chart the deck kit draws, opens in PowerPoint without "repair".

The checks of test_master_strict.py pass on most computers only because the Office schemas are not there: they are
git-ignored and fetched by hand (engines/forge/ooxml_check.py). On a computer that has them the same decks fail, for
two reasons: python-pptx numbers a chart's axes with negative ids where the format wants unsigned ones, and not every
place that drew a chart put that right; and the Harbor Ridge test master carries an attribute (show) that a slide layout
cannot have, a fault of the template that was held against every deck made on it. The same schemas ship with the Word skill, so these tests check on every computer."""
import os
import subprocess
import sys
import zipfile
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


def test_the_plain_chart_a_failed_annotation_falls_back_to_has_axis_ids_office_accepts(tmp_path, monkeypatch):
    from engines.forge import chartforms as CF

    def broken(*a, **k):
        raise RuntimeError("no annotations today")
    monkeypatch.setattr(CF, "draw", broken)
    out = tmp_path / "deck.pptx"
    render_strict([_chart("column", TWO)], str(out), str(MASTERS / "hrc_master.potx"), RULES)
    ids = _axis_ids(out)
    assert ids and not [i for i in ids if i[1].startswith("-")]


def test_a_deck_script_gets_axis_ids_office_accepts_also_for_a_chart_it_draws_itself(tmp_path):
    """As codedeck runs one: an isolated Python, the kit's folder on the path, the kit imported as plain `kit`."""
    from engines.forge import kit as K
    script = tmp_path / "deck.py"
    script.write_text("""
import os, sys
sys.path.append(os.environ["KITDIR"])
import kit as K
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE
prs = K.new_prs()
sl = prs.slides.add_slide(prs.slide_layouts[6])
K.chart(sl, 1, 1, 4, 4, ["A", "B"], [("Sales", [1, 2])])
cd = CategoryChartData(); cd.categories = ["A", "B"]; cd.add_series("Own", [1, 2])
sl.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, 0, 0, 3000000, 3000000, cd)
K.finalize(prs)
prs.save(os.environ["DECK_OUT"])
""", encoding="utf-8")
    out = tmp_path / "out.pptx"
    r = subprocess.run([sys.executable, "-I", str(script)], cwd=tmp_path, capture_output=True, text=True, timeout=60,
                       env={**os.environ, "KITDIR": str(Path(K.__file__).parent), "DECK_OUT": str(out)})
    assert r.returncode == 0, r.stderr
    ids = _axis_ids(out)
    assert len({name for name, _ in ids}) == 2 and not [i for i in ids if i[1].startswith("-")]


def _same_id_twice(src, dst, part: str):
    """A copy of a file in which two shapes of `part` share one id, as many real company templates have it."""
    import re
    with zipfile.ZipFile(src) as zin, zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED) as zout:
        for n in zin.namelist():
            data = zin.read(n)
            if n == part:
                ids = re.findall(rb'<p:cNvPr id="(\d+)"', data)
                data = data.replace(b'<p:cNvPr id="%s"' % ids[-1], b'<p:cNvPr id="%s"' % ids[-2], 1)
            zout.writestr(n, data)


def test_a_fault_of_the_clients_template_is_not_held_against_the_deck_but_a_fault_of_the_deck_is(tmp_path, monkeypatch):
    """No schemas needed: shape ids are checked on every computer, so this reached people with such a template."""
    monkeypatch.setenv("FORGE_OOXML_SCHEMAS", str(tmp_path / "none"))
    tpl, out, bad = tmp_path / "client.potx", tmp_path / "deck.pptx", tmp_path / "bad.pptx"
    _same_id_twice(MASTERS / "hrc_master.potx", tpl, "ppt/slideLayouts/slideLayout4.xml")
    render_strict([_chart("column", TWO)], str(out), str(tpl), RULES)
    faults = [p for p in check(str(out))["problems"] if p["check"] == "duplicate_shape_id"]
    assert [p["part"] for p in faults] == ["ppt/slideLayouts/slideLayout4.xml"]          # the deck carries the template's fault
    assert MK.check(str(out), str(tpl), RULES)["by_check"][13] == []
    assert MK.check(str(out), None, RULES)["by_check"][13]                                # no template given: said
    _same_id_twice(out, bad, "ppt/slides/slide1.xml")
    said = MK.check(str(bad), str(tpl), RULES)["by_check"][13]
    assert len(said) == 1 and "ppt/slides/slide1.xml" in said[0]["message"]
