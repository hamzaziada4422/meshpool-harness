"""0.0.37: a deck built from meshpool's own DCF workbook (dcf_agent: Summary, DCF, Sensitivity tabs) draws its
valuation pages from the model: the football field against the market price, the EV to equity bridge, the
sensitivity grids. Before, no page was read from it and the writer drew valuation by method as number tiles."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
DATA = Path(__file__).parent / "data" / "dcf_kit"


@pytest.fixture(scope="module")
def pages(tmp_path_factory):
    from meshpool_harness import dcf_net as NET
    from engines.forge import finance_pages as FP
    out = tmp_path_factory.mktemp("dcf") / "Harbor Biscuit Co DCF.xlsx"
    NET.kit().build(json.loads((DATA / "filled.json").read_text(encoding="utf-8")), str(out))
    bk = FP.Book(str(out))
    if FP._num(bk.name("dcf_per_share")) is None:
        pytest.skip("the model's values need a recalculation (no LibreOffice here)")
    return FP.pages_from_workbook(str(out))


def test_the_model_pages_are_read(pages):
    p, facts = pages
    kinds = [x["archetype"] for x in p]
    assert "football_field" in kinds and "waterfall_bridge" in kinds
    assert all(x.get("fixed") for x in p) and facts


def test_the_bridge_adds_up_and_ends_on_equity(pages):
    p, _ = pages
    wf = next(x for x in p if x["archetype"] == "waterfall_bridge")
    vals = wf["chart"]["series"][0]["values"]
    assert wf["chart"]["categories"][0] == "Enterprise value" and wf["chart"]["categories"][-1] == "Equity value"
    assert abs(sum(vals[:-1]) - vals[-1]) <= max(1.0, 0.01 * abs(vals[-1]))


def test_the_football_field_marks_the_market_price(pages):
    p, _ = pages
    ff = next(x for x in p if x["archetype"] == "football_field")
    assert ff["chart"]["kind"] == "range" and ff["chart"]["marker"]["label"] == "Market price"
    lows, highs = (s["values"] for s in ff["chart"]["series"])
    assert all(lo > 0 and hi >= lo for lo, hi in zip(lows, highs))


def test_the_valuation_bridge_rule_keeps_other_bridges():
    from engines.forge.build import _VALUE_BRIDGE
    assert _VALUE_BRIDGE.search("Net claims take enterprise value to equity value")
    assert not _VALUE_BRIDGE.search("Net debt rose from EGP 945m to EGP 3,755m as the company borrowed for capacity")
