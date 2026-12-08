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


def test_two_point_growth_percent_is_rewritten_from_the_series():
    from engines.forge.claims import reconcile_growth_claims
    s = {"title": "Revenue grew 40%", "chart": {"kind": "line", "categories": ["2024", "2025"], "unit": "$m",
         "series": [{"name": "Revenue", "values": [10, 12]}]}, "bullets": ["Sales rose 40% in 2025", "Margin 40% x"]}
    r = reconcile_growth_claims(s)
    assert "20%" in r["title"] and "40%" not in r["title"]
    assert r["bullets"][0] == "Sales rose 20% in 2025"
    assert r["bullets"][1] == "Margin 40% x"          # no growth word: not a growth claim


def test_matching_percent_is_untouched():
    from engines.forge.claims import reconcile_growth_claims
    s = {"title": "Revenue grew 20%", "chart": {"kind": "column", "categories": ["2024", "2025"],
         "series": [{"name": "Revenue", "values": [10, 12]}]}}
    assert reconcile_growth_claims(s) is s


def test_long_series_is_left_alone_a_bullet_may_quote_any_period():
    from engines.forge.claims import reconcile_growth_claims
    s = {"title": "Sales", "chart": {"kind": "column", "categories": list("abcd"),
         "series": [{"name": "Sales", "values": [100, 110, 121, 133.1]}]},
         "bullets": ["Sales grew 10% a year", "Sales grew 90% in a year"]}
    r = reconcile_growth_claims(s)
    assert r["bullets"] == ["Sales grew 10% a year", "Sales grew 90% in a year"]    # not dropped: it may quote a segment


def test_percent_unit_series_is_not_rechecked():
    from engines.forge.claims import reconcile_growth_claims
    s = {"title": "Growth rose 40%", "chart": {"kind": "column", "categories": ["a", "b"], "unit": "%",
         "series": [{"name": "Growth", "values": [10, 12]}]}}
    assert reconcile_growth_claims(s) is s
