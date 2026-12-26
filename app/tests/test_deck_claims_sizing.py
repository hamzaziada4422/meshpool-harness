"""Regression tests: market_sizing highlight by tier name (M56) and growth percents tied to the series (M57)."""
from __future__ import annotations

import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore")

EMU = 914400
TIERS = [
    {"label": "TAM", "name": "All manufacturers", "value": 14.2, "basis": "IDC, 2025"},
    {"label": "SAM", "name": "Mid-market", "value": 3.1, "basis": "200 to 2,000 staff"},
    {"label": "SOM", "name": "Reachable in three years", "value": 0.42, "basis": "Named accounts"},
]


def _sizing(hl):
    return {"archetype": "market_sizing", "title": "The reachable market is $420m of $14.2bn",
            "tiers": [dict(t) for t in TIERS], "unit": "$bn", "highlight": hl,
            "source": {"text": "IDC Tracker, 2025"}}


def _text(path):
    from pptx import Presentation
    return " ".join(sh.text_frame.text for sl in Presentation(str(path)).slides for sh in sl.shapes
                    if sh.has_text_frame)


@pytest.mark.parametrize("hl,idx", [("SOM", 2), ("som", 2), (" TAM ", 0), ("Mid-market", 1), (1, 1), ("2", 2)])
def test_hl_index_accepts_label_name_and_index(hl, idx):
    from engines.forge.diagrams.sizing import _hl_index
    assert _hl_index(hl, TIERS) == idx


@pytest.mark.parametrize("hl", ["XYZ", 7, -1, True, "", None])
def test_hl_index_rejects_unknown(hl):
    from engines.forge.diagrams.sizing import _hl_index
    assert _hl_index(hl, TIERS) is None


def test_sizing_schema_has_no_highlight_error_for_label():
    from engines.forge.diagrams.sizing import _sizing_check
    assert not [e for e in _sizing_check(_sizing("SAM"), 0) if "highlight" in e]
    assert [e for e in _sizing_check(_sizing("NOPE"), 0) if "highlight" in e]


def test_sizing_render_has_no_schema_error_and_stays_on_page(tmp_path):
    from engines.forge.render import render
    from pptx import Presentation
    out = tmp_path / "s.pptx"
    render([_sizing("SAM")], str(out), carry=False, fix_labels=False)
    prs = Presentation(str(out))
    assert len(prs.slides) == 1
    assert not [sh.name for sh in prs.slides[0].shapes if sh.top + sh.height > prs.slide_height + 20000]
    assert "14.2" in _text(out) and "0.42" in _text(out) or "420" in _text(out)


GROWING = {"archetype": "column_trend", "subtitle": "Revenue, $m", "source": {"text": "Company accounts", "prov": ["F1"]},
           "chart": {"kind": "column", "categories": ["2024", "2025"], "unit": "$m", "series": [{"name": "Revenue", "values": [10, 12.98]}], "prov": ["F1"]}}


@pytest.mark.parametrize("line", [
    "Revenue growth is funded at 8.0% a year", "Operating margin rose to 21.5% on the same sites", "Discounted at 9.5%, the growth is worth $4m",
    "The rise leaves the group with 14% of the market", "Interest rises to 6.25% if the covenant is missed",
    "La croissance est financée à 8,0 % par an", "La marge augmente à 21,5 %", "Au taux de 9,5 %, un CAGR plus faible suffit", "Le groupe gagne 14 % du marché",
    "تمويل النمو بفائدة 8.0% سنويا", "ارتفع هامش التشغيل إلى 21.5%", "بمعدل خصم 9.5% يبقى المشروع مجديا", "تبلغ الحصة السوقية 14%"])
def test_the_app_never_writes_another_figure_into_a_sentence(line, tmp_path):
    """"Funded at 8.0%" became "at 29.8%", because a word for growth stood in the clause and the two bars grow by 29.8%."""
    from engines.forge.render import render
    from engines.forge.validate_pptx import know, load_rules
    from engines.forge.writer_rules import unplotted
    slide = dict(GROWING, title=line, takeaway={"text": line, "prov": ["F2"]}, bullets=[{"text": line, "prov": ["F2"]}])
    render([slide], str(tmp_path / "g.pptx"), carry=False, fix_labels=False)
    assert _text(tmp_path / "g.pptx").count(line) == 3
    assert unplotted(slide, know(load_rules(), [{"id": "F1", "text": "Revenue $10m in 2024 and $12.98m in 2025"}, {"id": "F2", "text": line}])) == []


def test_a_growth_rate_the_bars_do_not_give_is_asked_about_with_both_values(tmp_path):
    from engines.forge.chart_text import slide_tables
    from engines.forge.render import render
    from engines.forge.validate_pptx import know, load_rules
    from engines.forge.writer_rules import precheck
    slide = dict(GROWING, title="Revenue grew 41% in 2025", bullets=[{"text": "Two sites opened", "prov": ["F1"]}])
    asked = [m for m in precheck(slide, "read", know(load_rules(), [{"id": "F1", "text": "Revenue $10m in 2024 and $12.98m in 2025"}])) if m.startswith("[P14]")]
    assert asked and "41%" in asked[0] and "the chart plots 10, 12.98" in asked[0]                   # the writer is asked, once
    render([slide], str(tmp_path / "g.pptx"), carry=False, fix_labels=False)
    assert "Revenue grew 41% in 2025" in _text(tmp_path / "g.pptx")
    (_where, _about, rows), = slide_tables(tmp_path / "g.pptx")                                       # and the reader is told
    assert ["look at", "41%: not on the chart; from 2024 to 2025 it changes by +29.8%", "Revenue grew 41% in 2025"] in rows
