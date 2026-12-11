"""Causes of the rebuilds in the Edita and Juhayna real-model runs (11 Dec 2026), each with the check that would
have stopped it."""
from engines.sheets import scanned as SN
from meshpool_harness.agent import office_mcp_server as OMS


def test_agent_side_ranges_never_refuse_what_the_engine_accepts():
    """Juhayna: the agent-side range capped the cost of debt at 25% while the engine accepts up to 50%; with a
    24% government yield every honest cost of debt was refused, three rebuilds in a row."""
    for key, (lo, hi, _) in OMS._SOURCED_INPUTS.items():
        eng = SN.ASSUMPTION_RANGES.get(key)
        if eng:
            assert eng[0] <= lo and hi <= eng[1], key             # never wider than the engine
    assert OMS._SOURCED_INPUTS["cost_of_debt"][1] == SN.ASSUMPTION_RANGES["cost_of_debt"][1]
    gaps = OMS._answer_gaps({"cost_of_debt": 0.295, "cost_of_debt_source":
                             "Egypt 10-year yield 24% plus the company's spread for 3.2x interest coverage (Damodaran)"})
    assert not [g for g in gaps if g[0] == "cost_of_debt"]


def test_signed_percentages_are_not_phone_numbers():
    """Edita: "packs +12.3%, price/pack +18.9%" went out as "packs [phone]%, price/pack [phone]%", and the DCF plan
    was refused for placeholder drivers."""
    from meshpool_harness.redact import scrub_personal
    for t in ("Cakes: packs +12.3%, price/pack +18.9%", "Biscuits +31.6% y-o-y", "revenue (+32.6%)",
              "growth +5.5 points", "+2,094,537,882 shares"):
        assert scrub_personal(t) == t
    assert "[phone]" in scrub_personal("ring +44 20 7946 0958 now")
    assert "[phone]" in scrub_personal("+1 (415) 555-0132")
    assert "4567" not in scrub_personal("call +20 100 123 4567")


def test_an_object_closed_one_brace_early_keeps_its_later_keys():
    """Edita: two DCF calls were refused for "Extra data" because the model closed the object one brace early and
    wrote the remaining keys after it."""
    from meshpool_harness.core.wire import arguments_problem, repair_arguments
    a = ('{"answers": {"growth": {"price_growth_bear": 0.07}}}, "market_file": ".meshpool/research/EFID/x.json", '
         '"company": "Edita"}')
    assert repair_arguments(a) == {"answers": {"growth": {"price_growth_bear": 0.07}},
                                   "market_file": ".meshpool/research/EFID/x.json", "company": "Edita"}
    b = '{"financials": {"years": {"2025": {"shares": 2450, "short_debt": 1838}}}}}, "company": "Edita Food"}'
    got = repair_arguments(b)
    assert got["company"] == "Edita Food" and got["financials"]["years"]["2025"]["shares"] == 2450
    assert repair_arguments('{"a": 1, "b": ') is None                  # cut off: never completed by guessing
    assert arguments_problem('{"a": 1, "b": ')[0] == "cut"
