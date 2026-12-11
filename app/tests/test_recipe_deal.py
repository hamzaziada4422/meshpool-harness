"""The LBO recipe (engines/sheets/recipe_deal.py): one model call for the inputs, the workbook written in code.
Owner, Dec 2026: the agentic engine took 50 calls on an LBO and saved a workbook failing 10 checks."""
import json
from pathlib import Path

import pytest

from engines.forge.common import find_soffice
from engines.sheets import pipeline as PL
from engines.sheets import recipe_deal as R

SPEC = {"company": "VerticalCo", "first_year": 2027, "years": 5,
        "inputs": {"revenue_ltm": {"value": 400, "source": "user request"},
                   "growth_first": {"value": 25, "source": "user request"},          # 25 meant 25%
                   "growth_last": {"value": 0.12, "source": "user request"},
                   "margin_ltm": {"value": 0.20, "source": "user request"},
                   "margin_last": {"value": 0.30, "source": "user request"},
                   "da_pct": {"value": 0.03}, "capex_pct": {"value": 0.03}, "nwc_pct": {"value": -0.05},
                   "tax_rate": {"value": 0.25}, "lbo_entry_multiple": {"value": 30}, "lbo_fees_pct": {"value": 0.025},
                   "lbo_exit_multiple": {"value": 30}, "lbo_irr_low": {"value": 0.20},
                   "lbo_irr_high": {"value": 0.25}, "sens_step": {"value": 2}},
        "tranches": [{"label": "Term Loan B", "multiple": 4.0, "rate": 0.085, "amort": 0.01, "sweep": True},
                     {"label": "Senior Notes", "multiple": 1.5, "rate": 9.5, "amort": 0, "sweep": False}],
        "peers": [{"name": f"Peer {i}", "price": 50 + 10 * i, "shares": 100, "debt": 100, "cash": 50,
                   "revenue": 1000 + 100 * i, "ebitda": 200 + 20 * i, "source": "F3 10-K FY2026"} for i in range(4)]
        + [{"name": "Guess Co", "price": 10, "shares": 10, "revenue": 50, "ebitda": 5, "illustrative": True}]}


def reference_irr():
    """The same LBO, computed directly in Python (no spreadsheet)."""
    rev, m0, g1, gN, mN, n = 400, .2, .25, .12, .30, 5
    ltm = rev * m0
    tlb, notes = 4 * ltm, 1.5 * ltm
    eq = 30 * ltm * 1.025 - tlb - notes
    cash, prev = 0.0, rev
    for t in range(1, n + 1):
        r = prev * (1 + g1 + (gN - g1) * (t - 1) / (n - 1))
        e = r * (m0 + (mN - m0) * t / n)
        intr = tlb * .085 + notes * .095
        fcf = e - intr - max(0, e - r * .03 - intr) * .25 - r * .03 + (r - prev) * .05
        mand = min(tlb, 4 * ltm * .01)
        sw = min(tlb - mand, max(0, fcf - mand))
        tlb -= mand + sw
        cash += fcf - mand - sw
        prev = r
    xe = 30 * e - (tlb + notes) + cash
    return (xe / eq) ** (1 / n) - 1, xe / eq


def test_routes_lbo_and_take_private_requests_to_the_recipe():
    assert PL.applies("Build an Excel LBO model for a take-private of a SaaS company") == "lbo"
    assert PL.applies("model the sponsor returns on a leveraged buyout") == "lbo"
    assert PL.applies("Build an Excel capital allocation model for Costco") == "capital_allocation"
    assert PL.applies("Build a DCF for NVIDIA") is None


def test_clean_normalises_rates_and_marks_unsourced_peers():
    s = R.clean(SPEC)
    assert s["inputs"]["growth_first"]["value"] == pytest.approx(0.25)
    assert s["tranches"][1]["rate"] == pytest.approx(0.095)
    assert s["inputs"]["diluted_shares"]["value"] == 0            # private target: no shares
    ill = {p["name"]: p["illustrative"] for p in s["peers"]}
    assert ill["Guess Co"] and not ill["Peer 0"]


def test_clean_names_what_is_missing():
    bad = json.loads(json.dumps(SPEC))
    del bad["inputs"]["revenue_ltm"]
    with pytest.raises(RuntimeError, match="revenue_ltm"):
        R.clean(bad)


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_workbook_matches_an_independent_lbo_and_passes_the_checks(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.forge.validate_xlsx import validate
    from engines.sheets.qa import recalc_values
    res = R.build_from(SPEC, tmp_path)
    v = recalc_values(res["path"])
    irr, moic = reference_irr()
    out = {v["Outputs"].cell(row=r, column=1).value: v["Outputs"].cell(row=r, column=2).value for r in range(7, 20)}
    assert out["Sponsor IRR (%)"] == pytest.approx(irr, abs=1e-6)
    assert out["Money multiple (x)"] == pytest.approx(moic, abs=1e-6)
    assert v["Returns"]["D7"].value == pytest.approx(irr, abs=1e-9)          # grid centre = the LBO
    assert all(v["Checks"].cell(row=r, column=3).value == "OK" for r in range(4, 8))
    rules = validate(res["path"])["rules"]
    assert not [k for k, st in rules.items() if st == "fail"], rules
    assert "Guess Co" in res["illustrative_peers"]


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_an_input_change_moves_the_answer(tmp_path, monkeypatch):
    """BlueFin's dynamic correctness: change an assumption, recalculate, the outputs move the right way."""
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets.qa import recalc_values
    base = R.build_from(SPEC, tmp_path, name="base.xlsx")
    hi = json.loads(json.dumps(SPEC))
    hi["inputs"]["lbo_exit_multiple"]["value"] = 34
    up = R.build_from(hi, tmp_path, name="up.xlsx")
    irr = lambda p: recalc_values(p)["Returns"]["D7"].value  # noqa: E731
    assert irr(up["path"]) > irr(base["path"])


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_deck_pages_from_the_deal_workbook(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.forge.finance_pages import pages_from_workbook
    res = R.build_from(SPEC, tmp_path)
    pages, facts = pages_from_workbook(res["path"])
    kinds = {p["archetype"]: p for p in pages}
    ff = kinds["football_field"]
    assert "enterprise value" in ff["title"] and "per share" not in ff["title"]
    lbo = next(p for p in pages if "sponsor earns" in p["title"].lower())
    assert "$0" not in lbo["title"] and "enterprise value" in lbo["title"]
    comps = kinds["benchmark"]
    assert any("illustrative" in f for f in comps.get("footnotes") or [])
    assert any(p["title"].startswith("IRR stays") for p in pages)
    assert facts


def _u(val, end, start=None, form="10-K", filed=None):
    d = {"val": val, "end": end, "form": form, "filed": filed or end}
    if start:
        d["start"] = start
    return d


FACTS = {"facts": {
    "dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [_u(100e6, "2026-08-31")]}}},
    "us-gaap": {
        # an old revenue tag the company stopped using, and the current one
        "Revenues": {"units": {"USD": [_u(500e6, "2019-12-31", "2019-01-01")]}},
        "RevenueFromContractWithCustomerExcludingAssessedTax": {"units": {"USD": [
            _u(1000e6, "2025-12-31", "2025-01-01"), _u(250e6, "2025-12-31", "2025-10-01", "10-Q")]}},
        "OperatingIncomeLoss": {"units": {"USD": [_u(150e6, "2025-12-31", "2025-01-01"),
                                                  _u(90e6, "2024-12-31", "2024-01-01")]}},
        "DepreciationDepletionAndAmortization": {"units": {"USD": [_u(50e6, "2025-12-31", "2025-01-01")]}},
        # a total tag and its current part on the same date: counted once
        "LongTermDebt": {"units": {"USD": [_u(600e6, "2025-12-31")]}},
        "DebtCurrent": {"units": {"USD": [_u(600e6, "2025-12-31")]}},
        "CashAndCashEquivalentsAtCarryingValue": {"units": {"USD": [_u(80e6, "2025-12-31")]}}}}}


def test_peer_data_comes_from_the_latest_filing_never_the_model():
    rows, failed = R.peer_data(["ACME", "NOPE"], fetch_facts=lambda cik: FACTS,
                               fetch_price=lambda t: (20.0, "2026-11-30"),
                               tickers={"0": {"cik_str": 1, "ticker": "ACME", "title": "ACME CORP"}})
    assert failed == ["NOPE"]
    r = rows[0]
    assert r["revenue"] == 1000 and r["ebitda"] == 200           # FY2025, not the 2019 tag; EBITDA = 150 + 50
    assert r["debt"] == 600 and r["cash"] == 80 and r["shares"] == 100 and r["price"] == 20
    assert "FY to 2025-12-31" in r["source"] and not r["illustrative"]


def test_too_few_sourced_peers_still_builds_the_comps_with_what_is_sourced(monkeypatch):
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: ([{"name": "A"}], ["B", "C"]))
    s = R.source_peers({"peer_names": ["A", "B", "C"], "peers": [{"name": "x"}]})
    assert s["peers"] == [{"name": "A"}] and s["peers_failed"] == ["B", "C"] and s["peers_short"]
    assert any("Only 1 of the peers have full data" in x for x in R.plain_notes(dict(s, peer_names=["A"], inputs={}), "x.xlsx", [], ["2027", "2031"]))


def test_comps_requests_get_the_comps_recipe():
    assert PL.applies("Build a trading comps table in Excel for VEEV, TYL and PTC") == "comps"
    assert PL.applies("comps and a DCF for Tyler") is None
    assert PL.applies("LBO with comps for a SaaS take-private") == "lbo"


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_comps_workbook_from_sourced_peers(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.forge.finance_pages import pages_from_workbook
    tick = {str(i): {"cik_str": i, "ticker": t, "title": f"{t} INC"} for i, t in enumerate(("AAA", "BBB", "CCC"))}
    res = R.build_comps({"peers": [{"ticker": t} for t in ("AAA", "BBB", "CCC")]}, tmp_path,
                        fetch_facts=lambda cik: FACTS, fetch_price=lambda t: (20.0, "2026-11-30"), tickers=tick)
    pages, _ = pages_from_workbook(res["path"])
    comp = next(p for p in pages if p["archetype"] == "benchmark")
    assert "12.6x" in comp["title"]          # EV (20 x 100 + 600 - 80 = 2,520) / EBITDA 200


def test_plain_words_reach_the_lbo_recipe():
    assert R.applies("make me a spreadsheet showing what returns we'd get buying a company at 10x ebitda with 5x debt")
    assert R.applies("what IRR do we get at 12x entry and 14x exit")
    assert not R.applies("acquiring Target with new debt: is it accretive or dilutive?")
    assert not R.applies("Build a DCF for NVIDIA")


def test_peer_count_and_nm_convention(tmp_path, monkeypatch):
    assert R.peers_wanted("trading comps vs 6 named public peers") == 6
    assert R.peers_wanted("an LBO with comps") is None
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: ([{"name": n} for n in names], []))
    assert len(R.source_peers({"peer_names": list("ABCDEFGH")}, want=6)["peers"]) == 6


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_a_near_zero_ebitda_peer_is_nm(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets.qa import recalc_values
    spec = json.loads(json.dumps(SPEC))
    spec["peers"][0]["ebitda"] = 0.5                     # EV / EBITDA in the thousands
    res = R.build_from(spec, tmp_path)
    v = recalc_values(res["path"])["Comps"]
    hdr = [c.value for c in v[4]]
    col = hdr.index("EV / EBITDA (x)") + 1
    assert v.cell(row=5, column=col).value == "NM"


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_the_users_ebitda_and_revenue_multiples_are_the_inputs(tmp_path, monkeypatch):
    """Review, Dec 2026: "$50m EBITDA" was derived from an invented revenue, and "6.0x revenue" was typed in as
    30x EBITDA with the exit and the grid on EBITDA."""
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from openpyxl import load_workbook
    from engines.sheets.qa import recalc_values
    spec = json.loads(json.dumps(SPEC))
    spec["anchors"] = {"ebitda_ltm": 80, "entry_basis": "revenue", "entry_rev_multiple": 6.0,
                       "exit_basis": "revenue", "exit_rev_multiple": 6.0}
    res = R.build_from(spec, tmp_path)
    f = load_workbook(res["path"])
    names = {k.lower() for k in f.defined_names.keys()}
    assert {"ebitda_ltm_in", "entry_ev_rev", "exit_ev_rev"} <= names
    v = recalc_values(res["path"])
    ins = {v["Inputs"].cell(row=r, column=1).value: v["Inputs"].cell(row=r, column=2).value for r in range(4, 60)}
    assert ins["EBITDA, last twelve months ($m)"] == 80 and ins["Entry multiple, EV / LTM revenue (x)"] == 6.0
    assert ins["Entry multiple, EV / LTM EBITDA (x)"] == pytest.approx(30.0)          # 6.0 / 20%
    assert "revenue (rows)" in v["Returns"]["A4"].value and v["Returns"]["D4"].value == 6.0
    assert v["Returns"]["D7"].value == pytest.approx(v["Outputs"]["B15"].value)          # grid centre = the IRR
    assert f.active.title == "Outputs"


def test_an_unstated_price_is_anchored_on_the_peers_and_a_stated_one_is_not():
    peers = [{"price": 10, "shares": 100, "debt": 0, "cash": 0, "ebitda": e} for e in (50, 40, 25)]   # 20x, 25x, 40x
    spec = {"inputs": {"lbo_entry_multiple": {"value": 15, "source": "assumption"},
                       "lbo_exit_multiple": {"value": 15, "source": "assumption"}, "sens_step": {"value": 1}},
            "peers": peers, "anchors": {}}
    out = R.anchor_entry(spec)
    assert out["inputs"]["lbo_entry_multiple"]["value"] == 25.0 and out["inputs"]["lbo_exit_multiple"]["value"] == 25.0
    spec["inputs"]["lbo_entry_multiple"]["source"] = "user request"
    assert R.anchor_entry(spec)["inputs"]["lbo_entry_multiple"]["value"] == 15


def test_comps_nobody_asked_for_are_left_out():
    s = R.source_peers({"peer_names": ["A", "B", "C"], "peers": []},
                       task="make me a spreadsheet showing returns buying at 10x with 5x debt")
    assert s["peers"] == [] and s["peer_names"] == []


def test_the_chat_summary_is_plain():
    s = R.clean(SPEC)
    notes = " ".join(R.plain_notes(s, "/nonexistent.xlsx", [{"label": "TLB"}], ["FY2027E", "FY2031E"]))
    assert "da_pct" not in notes and "recipe" not in notes.lower()
    assert "depreciation and amortisation / revenue 3.0%" in notes and "Inputs tab" in notes


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_a_higher_stated_ebitda_raises_the_irr(tmp_path, monkeypatch):
    """Review round 2: a typed final margin made $60m of EBITDA earn less than $50m."""
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets.qa import recalc_values
    irr = []
    for e in (50, 60):
        spec = json.loads(json.dumps(SPEC))
        spec["anchors"] = {"ebitda_ltm": e}
        spec["inputs"]["revenue_ltm"]["value"] = 500
        spec["inputs"]["margin_ltm"]["value"] = 0.10
        spec["inputs"]["margin_last"]["value"] = 0.10
        spec["inputs"]["lbo_entry_multiple"]["value"] = 10
        spec["inputs"]["lbo_exit_multiple"]["value"] = 10
        res = R.build_from(spec, tmp_path, name=f"e{e}.xlsx")
        irr.append(recalc_values(res["path"])["Returns"]["D7"].value)
    assert irr[1] > irr[0]


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_an_entry_set_at_the_peer_median_moves_with_the_comps(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from engines.sheets.qa import recalc_values
    spec = R.clean(SPEC)
    spec["peers"] = [p for p in spec["peers"] if not p["illustrative"]]
    spec["inputs"]["lbo_entry_multiple"]["source"] = "assumption"
    spec["inputs"]["lbo_exit_multiple"]["source"] = "assumption"
    spec = R.anchor_entry(spec)
    res = R.build_from(spec, tmp_path)
    v = recalc_values(res["path"])
    names = {v["Inputs"].cell(row=r, column=1).value: v["Inputs"].cell(row=r, column=2).value for r in range(4, 60)}
    hdr = next(r for r in range(1, 10) if v["Comps"].cell(row=r, column=1).value == "Company")
    col = next(c for c in range(1, 30) if str(v["Comps"].cell(row=hdr, column=c).value).startswith("EV / EBITDA"))
    med = next(v["Comps"].cell(row=r, column=col).value for r in range(1, 30)
               if v["Comps"].cell(row=r, column=1).value == "Median")
    assert names["Entry multiple, EV / LTM EBITDA (x)"] == pytest.approx(med)


def test_peers_far_larger_than_the_target_are_left_out(monkeypatch):
    rows = [{"name": n, "revenue": r} for n, r in (("A", 900), ("B", 1200), ("C", 2500), ("Huge", 7000))]
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: (rows, []))
    s = R.source_peers({"peer_names": ["A", "B", "C", "Huge"], "inputs": {"revenue_ltm": {"value": 400}}})
    assert [p["name"] for p in s["peers"]] == ["A", "B", "C"] and s["peers_too_big"] == ["Huge"]


def test_the_prompt_fades_a_stated_growth_rate_and_holds_unstated_growth_flat():
    assert "fades in a\n  straight line to a mature rate" in R.PROMPT
    assert "no growth at all, hold revenue growth at 0%" in R.PROMPT


def test_ltm_is_the_fiscal_year_plus_this_ytd_less_last_ytd():
    facts = json.loads(json.dumps(FACTS))
    g = facts["facts"]["us-gaap"]
    rev = g["RevenueFromContractWithCustomerExcludingAssessedTax"]["units"]["USD"]
    rev += [_u(600e6, "2026-06-30", "2026-01-01", "10-Q"), _u(450e6, "2025-06-30", "2025-01-01", "10-Q")]
    oi = g["OperatingIncomeLoss"]["units"]["USD"]
    oi += [_u(100e6, "2026-06-30", "2026-01-01", "10-Q"), _u(70e6, "2025-06-30", "2025-01-01", "10-Q")]
    g["DepreciationDepletionAndAmortization"]["units"]["USD"] += [
        _u(30e6, "2026-06-30", "2026-01-01", "10-Q"), _u(25e6, "2025-06-30", "2025-01-01", "10-Q")]
    rows, _ = R.peer_data(["ACME"], fetch_facts=lambda cik: facts, fetch_price=lambda t: (20.0, "2026-11-30"),
                          tickers={"0": {"cik_str": 1, "ticker": "ACME", "title": "ACME CORP"}})
    r = rows[0]
    assert r["revenue"] == 1150 and r["ebitda"] == 150 + 30 + 55       # 1000 + 600 - 450; (150+30) + (50+5)
    assert "LTM to 2026-06-30" in r["source"]


def test_da_filed_in_parts_is_added_up():
    facts = json.loads(json.dumps(FACTS))
    g = facts["facts"]["us-gaap"]
    del g["DepreciationDepletionAndAmortization"]
    g["DepreciationNonproduction"] = {"units": {"USD": [_u(15e6, "2025-12-31", "2025-01-01")]}}
    g["AmortizationOfIntangibleAssets"] = {"units": {"USD": [_u(33e6, "2025-12-31", "2025-01-01")]}}
    rows, _ = R.peer_data(["ACME"], fetch_facts=lambda cik: facts, fetch_price=lambda t: (20.0, "2026-11-30"),
                          tickers={"0": {"cik_str": 1, "ticker": "ACME", "title": "ACME CORP"}})
    assert rows[0]["ebitda"] == 150 + 48


def test_the_preview_opens_on_the_tab_the_workbook_opens_on(tmp_path):
    from meshpool_harness.ui.previews import _active_sheet
    res = R.build_from(SPEC, tmp_path)
    from openpyxl import load_workbook
    assert _active_sheet(Path(res["path"])) == load_workbook(res["path"]).sheetnames.index("Outputs")
