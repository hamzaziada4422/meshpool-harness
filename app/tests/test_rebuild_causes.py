"""Causes of the rebuilds in the Edita and Juhayna real-model runs (11 Dec 2026), each with the check that would
have stopped it."""
from pathlib import Path

import pytest

from engines.sheets import scanned as SN
from meshpool_harness.agent import office_mcp_server as OMS
from meshpool_harness.agent import office_mcp_server as O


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


# ---- 4. the same substance failure, build after build (Edita: four builds, "value implies 3.3x EBITDA" each time) ----

def _sub_res(path, msg="Implied multiple test: the value implies 3.3x EBITDA against the market's 9.8x."):
    fail = {"code": "implied_multiple", "label": "Implied multiple", "status": "fail", "message": msg}
    first = "The valuation fails 1 substance test: " + msg
    return {"path": str(path), "gate": {"passed": False, "status": "blocked", "review": [],
                                        "block": [{"code": "substance", "message": msg}]},
            "assumptions": {}, "note": "", "market": {"text": ""},
            "substance": {"tests": [fail], "failures": [fail], "first_line": first, "passed": False}}


@pytest.fixture
def chat(tmp_path, monkeypatch):
    area = tmp_path / "jobs"
    area.mkdir()
    monkeypatch.setattr(O.OJ, "scratch_root", lambda *a: area)
    for name in ("_DCF_BUILDS", "_DCF_ASKED", "_DCF_COMPANY", "_DCF_SUBSTANCE"):
        monkeypatch.setattr(O, name, {})
    monkeypatch.setattr(O, "_dcf_md_pass", lambda p: "")
    monkeypatch.setattr(O._CALL, "asked", "make me an Edita DCF and investment memorandum", raising=False)
    monkeypatch.delenv("MH_SUBSTANCE_REPEAT", raising=False)
    return tmp_path


def test_the_second_build_failing_the_same_substance_test_says_stop_and_the_third_is_refused(chat):
    book = chat / "Edita_DCF.xlsx"
    book.write_bytes(b"x")
    first = O._dcf_summary(_sub_res(book), Path("x"), "", None)[0]
    assert "in a row that fails the same substance test" not in first      # one honest try to fix it
    assert O._dcf_refusal(book, "Edita Food Industries") == ""
    second = O._dcf_summary(_sub_res(book, "Implied multiple test: the value implies 3.4x EBITDA."), Path("x"), "",
                            None)[0]
    assert "build 2 in a row that fails the same substance test (implied_multiple)" in second
    assert "Do not call dcf_from_scanned again for it" in second
    out = O._dcf_refusal(book, "Edita Food Industries")
    assert out.startswith("Not rebuilt") and "same substance test (implied_multiple)" in out
    assert "Implied multiple test" in O._dcf_summary(_sub_res(book), Path("x"), "", None)[0]   # still quoted as it is


def test_new_facts_from_the_user_get_a_build_and_a_different_failure_starts_again(chat, monkeypatch):
    book = chat / "Edita_DCF.xlsx"
    book.write_bytes(b"x")
    for _ in range(2):
        O._dcf_summary(_sub_res(book), Path("x"), "", None)
    assert O._dcf_refusal(book).startswith("Not rebuilt")
    monkeypatch.setattr(O._CALL, "asked", "use a 9x exit multiple from Mondelez and PepsiCo", raising=False)
    assert O._dcf_refusal(book) == ""                                       # the user spoke: their facts get a build
    O._dcf_summary(_sub_res(book), Path("x"), "", None)
    assert O._dcf_substance(str(book))["run"] == 1
    other = _sub_res(book)
    other["substance"]["failures"][0]["code"] = "terminal_growth"
    O._dcf_summary(other, Path("x"), "", None)
    assert O._dcf_substance(str(book))["run"] == 1 and O._substance_stuck(str(book)) == {}


def test_a_build_that_passes_substance_clears_the_run_and_the_setting_turns_it_off(chat, monkeypatch):
    book = chat / "Edita_DCF.xlsx"
    book.write_bytes(b"x")
    O._dcf_summary(_sub_res(book), Path("x"), "", None)
    ok = _sub_res(book)
    ok["substance"] = {"tests": [], "failures": [], "first_line": "", "passed": True}
    O._dcf_summary(ok, Path("x"), "", None)
    O._dcf_summary(_sub_res(book), Path("x"), "", None)
    assert O._dcf_substance(str(book))["run"] == 1 and O._substance_stuck(str(book)) == {}
    monkeypatch.setenv("MH_SUBSTANCE_REPEAT", "0")
    O._dcf_summary(_sub_res(book), Path("x"), "", None)
    assert O._substance_stuck(str(book)) == {}
