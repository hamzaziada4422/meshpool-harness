"""The unit of a chart is written once (D4, seen in 0.0.52: "Run-rate savings, USD million, $M" on one slide in seven)."""
from __future__ import annotations

import pytest

from engines.forge.unit_style import name_units


def _chart(unit, name="Plan"):
    return {"kind": "column", "unit": unit, "categories": ["2023", "2024"], "series": [{"name": name, "values": [1, 2]}]}


@pytest.mark.parametrize("head, unit", [
    ("Run-rate savings, USD million", "$M"), ("Retail price, USD", "$"), ("Net sales in millions of dollars", "$m"),
    ("Revenue, $bn", "USD billion"), ("Revenue, EGP million", "EGP m"), ("Umsatz, EUR mn", "€M"), ("Cost, US$ thousand", "$k"),
    ("الإيرادات، مليون دولار", "$M"), ("الإيرادات بالمليون، مليار ريال", "SAR bn"), ("Customers, million", "millions")])
def test_a_unit_the_heading_names_in_another_spelling_is_not_added(head, unit):
    assert name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"] == head
    assert name_units({"parts": [{"heading": head, "chart": _chart(unit)}]})["parts"][0]["heading"] == head


@pytest.mark.parametrize("head, unit", [
    ("Revenue", "$M"), ("Revenue, USD billion", "$M"), ("Revenue, EUR million", "$M"), ("Retail price, USD", "$ per tonne"),
    ("Maple syrup and lemonade", "$M"), ("Sales of pounded yam", "£"), ("Le chiffre du mois", "EGP"), ("Summary by market", "€M")])
def test_a_unit_the_heading_does_not_name_is_added(head, unit):
    assert name_units({"subtitle": head, "chart": _chart(unit)})["subtitle"] == f"{head}, {unit}"


def test_a_series_that_names_the_unit_is_enough():
    s = {"subtitle": "Savings", "chart": _chart("$M", "Savings (USD million)")}
    assert name_units(s)["subtitle"] == "Savings"
