"""An input that no formula takes up is named, with its value, wherever the person looks: in the result, on the Cover and in what is printed (30 Dec
2026: a litigation provision, minority interests and an earn-out were accepted and never mentioned again). A near name is suggested and never
applied. Inputs that are all taken up get no word."""
import copy
import json
import re
from pathlib import Path

import pytest
from openpyxl import load_workbook

from engines.forge.common import find_soffice
from engines.sheets import recipe_deal as R
from meshpool_harness import dcf_net as NET
from test_deal_structure import BASE

DATA = Path(__file__).parent / "data" / "dcf_kit" / "filled.json"
needs_office = pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")


def _filled() -> dict:
    return json.loads(DATA.read_text(encoding="utf-8"))


def _cover(path) -> str:
    return "\n".join(str(c.value) for row in load_workbook(path)["Cover"].iter_rows() for c in row if c.value is not None)


def _put(o, path, value):
    *way, last = path
    for k in way:
        o = o[k]
    o[last] = value
    return value


def _shows(text, value) -> bool:
    """The value as given, as a percent or with its thousands marked."""
    forms = {f"{value:g}", f"{value:,}", str(value), f"{value * 100:g}%"}
    return any(re.search(rf"(?<![\d.]){re.escape(x)}(?![\d])", text) for x in forms)


# ------------------------------------------------------------------------------------------------ the DCF kit
# name: (where it is put, what is put there, the figure to look for)
DCF = {
    "litigation_provision": (("history", "litigation_provision"), [0, 0, 0, 40, 61], 61), "minority_interest_value": (("minority_interest_value",), {"value": 517, "source": "Annual report, page 12"}, 517),
    "pension_deficit": (("market", "pension_deficit"), {"value": 83, "source": "Note 20"}, 83), "loyalty_discount": (("drivers", "loyalty_discount"), {"value": 0.013, "source": "Plan"}, 0.013),
    "churn": (("segments", 0, "churn"), {"value": 0.071, "source": "Plan"}, 0.071), "liquidity_premium": (("wacc", "liquidity_premium"), {"value": 0.017, "source": "Board paper"}, 0.017),
    "fade_years": (("terminal", "fade_years"), {"value": 7, "source": "Plan"}, 7), "sales_adj_storm": (("scenarios", "sales_adj_storm"), {"value": -0.19, "source": "Plan"}, -0.19),
    "ev_sales": (("peers", 0, "ev_sales"), 1.37, 1.37), "stake_bought": (("precedents", 0, "stake_bought"), 0.63, 0.63), "asset_value": (("weights", "asset_value"), 0.21, 0.21)}


@pytest.mark.parametrize("name", DCF)
def test_the_dcf_kit_names_an_input_it_does_not_use(name, tmp_path, capsys):
    way, given, figure = DCF[name]
    cfg = _filled()
    _put(cfg, way, given)
    res = NET.kit().build(copy.deepcopy(cfg), str(tmp_path / "a.xlsx"))
    said = [p for p in res["open_points"] if name in p]
    assert said and _shows(said[0], figure), res["open_points"]
    assert name in _cover(tmp_path / "a.xlsx")
    (tmp_path / "in.json").write_text(json.dumps(cfg), encoding="utf-8")
    capsys.readouterr()
    assert NET.kit().main(["build", str(tmp_path / "in.json"), str(tmp_path / "b.xlsx")]) == 0
    out = capsys.readouterr().out
    assert name in out and "No open points" not in out, out


@pytest.mark.parametrize("given, means", [("tax", "income_tax"), ("debt", "total_debt"), ("capital_expenditure", "capex")])
def test_a_near_name_in_the_history_is_suggested_and_not_applied(given, means, tmp_path):
    cfg = _filled()
    values = cfg["history"].pop(means)
    cfg["history"][given] = values
    res = NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    said = [p for p in res["open_points"] if re.search(rf"\b{given}\b", p)]
    assert said and means in said[0], res["open_points"]


def test_many_unused_inputs_are_all_named(tmp_path):
    cfg = _filled()
    names = [f"extra_line_{k}" for k in range(12)]
    cfg["history"].update({n: [1, 2, 3, 4, 5 + k] for k, n in enumerate(names)})
    res = NET.kit().build(cfg, str(tmp_path / "a.xlsx"))
    cover = _cover(tmp_path / "a.xlsx")
    assert [n for n in names if n not in "\n".join(res["open_points"]) or n not in cover] == []


def test_the_right_dcf_inputs_get_no_word(tmp_path, capsys):
    (tmp_path / "in.json").write_text(json.dumps(_filled()), encoding="utf-8")
    assert NET.kit().main(["build", str(tmp_path / "in.json"), str(tmp_path / "a.xlsx")]) == 0
    assert "No open points." in capsys.readouterr().out


def test_notes_beside_an_input_are_not_inputs(tmp_path):
    """A source, a reason or a page number beside a figure explains it."""
    cfg = _filled()
    cfg["wacc"]["risk_free"].update(rationale="Ten year yield", date="14 Dec 2026", page=3)
    cfg["_comment"] = "Filled by hand"
    assert NET.kit().build(cfg, str(tmp_path / "a.xlsx"))["open_points"] == []


# ------------------------------------------------------------------------------------------------ the buyout recipe
def _words(res) -> str:
    """What the result says, without the inputs it repeats."""
    return json.dumps({k: v for k, v in res.items() if k not in ("inputs", "path")}, default=str, ensure_ascii=False)


DEAL = {"earn_out": (("earn_out",), 250, 250), "senior_note_rate": (("senior_note_rate",), 0.21, 0.21), "management_fee": (("inputs", "management_fee"), {"value": 3.7, "source": "user request"}, 3.7),
        "floor": (("tranches", 0, "floor"), 0.013, 0.013), "vendor_loan": (("structure", "vendor_loan"), 41, 41)}


@needs_office
@pytest.mark.parametrize("name", DEAL)
def test_the_buyout_recipe_names_an_input_it_does_not_use(name, tmp_path):
    way, given, figure = DEAL[name]
    spec = copy.deepcopy(BASE)
    if way[0] == "structure":
        spec["structure"] = {}
    _put(spec, way, given)
    res = R.build_from(spec, tmp_path, name="deal.xlsx")
    assert name in _words(res) and _shows(_words(res), figure), _words(res)[:600]
    assert name in _cover(res["path"])


@needs_office
def test_a_near_name_in_the_buyout_inputs_is_suggested(tmp_path):
    spec = copy.deepcopy(BASE)
    spec["inputs"]["exit_multiple"] = {"value": 13, "source": "user request"}
    said = _words(R.build_from(spec, tmp_path, name="deal.xlsx"))
    assert re.search(r"(?<!lbo_)exit_multiple", said) and "lbo_exit_multiple" in said, said[:600]


@needs_office
def test_the_right_buyout_inputs_get_no_word(tmp_path):
    spec = copy.deepcopy(BASE)
    plain = R.build_from(copy.deepcopy(spec), tmp_path, name="a.xlsx")
    assert not re.search(r"(?i)not used|unused|did you mean", _words(plain) + _cover(plain["path"]))
    spec["structure"] = {"min_cash": 5}
    spec["title"] = "BaseCo buyout"
    full = R.build_from(spec, tmp_path, name="b.xlsx")
    assert not re.search(r"(?i)not used|unused|did you mean", _words(full) + _cover(full["path"]))


# ------------------------------------------------------------------------------------------------ the comps recipe
@needs_office
@pytest.mark.parametrize("name, spec, figure", [
    ("control_premium", {"control_premium": 0.27}, 0.27), ("size_discount", {"size_discount": {"value": 0.15}}, 0.15), ("beta_override", {"peer": {"beta_override": 1.43}}, 1.43)])
def test_the_comps_recipe_names_an_input_it_does_not_use(name, spec, figure, tmp_path):
    from test_peer_sources import TICKERS, TODAY, fetch_facts, fetch_filings
    peers = [{"ticker": t, "name": t} for t in ("AAPL", "MSFT", "EMR")]
    spec = dict(spec)
    peers[0].update(spec.pop("peer", {}))
    kw = dict(fetch_facts=fetch_facts, fetch_price=lambda t: (100.0, "2026-12-03", "USD"), tickers=TICKERS, as_of=TODAY, fetch_filings=fetch_filings)
    res = R.build_comps({"title": "Peers", "peers": peers, **spec}, tmp_path, name="c.xlsx", **kw)
    assert name in _words(res) and _shows(_words(res), figure), _words(res)[:600]
    plain = R.build_comps({"title": "Peers", "peers": [{"ticker": t, "name": t} for t in ("AAPL", "MSFT", "EMR")]}, tmp_path, name="d.xlsx", **kw)
    assert not re.search(r"(?i)not used|unused|did you mean", _words(plain))
