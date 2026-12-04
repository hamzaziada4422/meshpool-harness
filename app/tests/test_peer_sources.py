"""Comps peers from SEC filings, offline: trimmed company facts for the 25 large US names the research measured, plus
five foreign filers (tests/fixtures/peer_facts.json.gz, made by testkit/make_peer_fixtures.py). No network."""
from __future__ import annotations

import gzip
import json
from pathlib import Path

import pytest

from engines.forge.common import find_soffice
from engines.sheets import peers as P
from engines.sheets import recipe_deal as R

FIX = json.loads(gzip.open(Path(__file__).parent / "fixtures" / "peer_facts.json.gz", "rt").read())
TICKERS = {str(i): r for i, r in enumerate(FIX["tickers"])}
BY_CIK: dict[int, list[str]] = {}
for _r in FIX["tickers"]:
    BY_CIK.setdefault(int(_r["cik_str"]), []).append(_r["ticker"])
TODAY = "2026-12-04"
US25 = ["AAPL", "AME", "CAT", "CVX", "DE", "DOV", "EMR", "ETN", "GE", "HON", "ITW", "JNJ", "KO", "LMT", "MMM", "MSFT",
        "NEE", "PG", "PH", "ROK", "RTX", "T", "UNP", "VZ", "XOM"]


def fetch_facts(cik):
    c = int(cik)
    if c == 34088:                                    # Exxon Mobil Corp, the predecessor registrant
        return FIX["facts"]["CIK34088"]
    for t in BY_CIK.get(c, []):
        if t in FIX["facts"]:
            return FIX["facts"][t]
    raise RuntimeError("SEC request failed: HTTP Error 404: Not Found")


def fetch_filings(cik):
    return FIX["submissions"].get(next((t for t in BY_CIK.get(int(cik), []) if t in FIX["submissions"]), ""))


def run(names, price=lambda t: (100.0, "2026-12-03", "USD"), **kw):
    return R.peer_data(names, fetch_facts=fetch_facts, fetch_price=price, tickers=TICKERS, as_of=TODAY,
                       fetch_filings=fetch_filings, **kw)


def test_all_25_names_are_built_and_labelled():
    rows, failed = run(US25)
    assert not failed and [r["ticker"] for r in rows] == US25                       # was 16 of 25
    code = {r["ticker"]: r["ebit_code"] for r in rows}
    assert {t for t, c in code.items() if c == "rev_costs"} == {"CVX", "GE", "XOM"}
    assert {t for t, c in code.items() if c == "pretax_interest"} == {"EMR", "ROK", "ETN", "DE", "JNJ"}
    assert sum(1 for c in code.values() if c == "reported") == 17
    for r in rows:
        assert r["revenue"] > 0 and r["ebitda"] > 0 and r["shares"] > 0 and r["ccy"] == "USD" and r["price"] == 100.0
        assert r["basis"] in ("FY", "LTM") and "EBIT" in r["source"] and r["comments"]["ebitda"].startswith("EBIT: ")
    approx = {r["ticker"] for r in rows if any(n["code"] == "no_operating_income" for n in r["notes"])}
    assert approx == {"EMR", "ROK", "ETN", "DE", "JNJ"}                             # every estimate says so


def test_emerson_ebit_is_pretax_plus_net_interest_on_the_same_fiscal_year():
    f = P.figures(FIX["facts"]["EMR"], TODAY)
    assert f["fy_end"] == "2026-09-30" and f["ebit"]["code"] == "pretax_interest"
    assert f["ebit"]["val"] / 1e6 == pytest.approx(3823)                            # 3,489 + 334
    assert "approximate" in f["ebit"]["label"]
    r = run(["Emerson Electric"])[0][0]
    assert r["ticker"] == "EMR" and r["basis"] == "FY"                              # FY just ended: no LTM needed
    assert "approximate" in r["comments"]["ebitda"] and "approximate" in r["source"]


def test_a_line_the_company_stopped_filing_is_never_read_from_an_earlier_year():
    f = P.figures(FIX["facts"]["ROK"], TODAY)
    last_tagged = max(u["end"] for u in FIX["facts"]["ROK"]["facts"]["us-gaap"].get("OperatingIncomeLoss", {}).get(
        "units", {}).get("USD", []) if u["form"] == "10-K")
    assert last_tagged < f["fy_end"] and f["ebit"]["code"] != "reported"            # not FY-1's operating income


def test_exxon_uses_its_predecessors_filings_and_says_so():
    rows, failed = run(["Exxon Mobil", "XOM"])
    assert not failed and len(rows) == 1                         # the name and the ticker are one company
    r = rows[0]
    assert r["ticker"] == "XOM" and r["revenue"] > 100000
    assert any(n["code"] == "ticker_successor" and "Exxon Mobil Corp" in n["text"] for n in r["notes"])


def test_siemens_is_not_matched_to_siemens_energy_and_says_it_files_nowhere():
    assert any(r["ticker"] == "SMERY" for r in FIX["tickers"])                     # the tempting wrong match exists
    rows, failed = run(["Siemens"])
    assert rows == [] and failed == ["Siemens"]
    why = failed.reasons["Siemens"]
    assert why["code"] == "not_sec_filer" and "does not file with the SEC" in why["text"]
    assert "Siemens Energy" not in why["text"]


def test_a_name_that_is_not_registered_asks_for_the_ticker():
    _, failed = run(["Zzyzx Industrial Holdings"])
    assert failed.reasons["Zzyzx Industrial Holdings"]["code"] == "not_in_sec_index"
    assert "give the US ticker" in failed.reasons["Zzyzx Industrial Holdings"]["text"]


def test_abb_stopped_filing_in_2024():
    rows, failed = run(["ABB"])
    assert rows == [] and failed.reasons["ABB"]["code"] == "deregistered"
    assert "stopped filing with the SEC in 2024" in failed.reasons["ABB"]["text"]
    assert "FY2023" in failed.reasons["ABB"]["text"]
    _, plain = R.peer_data(["ABB"], fetch_facts=fetch_facts, fetch_price=lambda t: (1.0, "x"), tickers=TICKERS,
                           as_of=TODAY, fetch_filings=lambda c: {})
    assert plain.reasons["ABB"]["code"] == "stale_filing" and "over 18 months old" in plain.reasons["ABB"]["text"]


def test_sap_reports_in_euro_and_no_multiple_comes_from_a_dollar_price():
    rows, failed = run(["SAP"], price=lambda t: (250.0, "2026-12-03", "USD"))
    assert not failed
    r = rows[0]
    assert r["ccy"] == "EUR" and r["price"] is None and r["revenue"] > 10000       # EUR millions, no dollar price
    assert [n["code"] for n in r["notes"]] == ["foreign_currency"]
    assert r["notes"][0]["text"] == "SAP reports in EUR; enter its price in EUR."
    assert "Enter price in EUR" in r["price_src"]


def test_a_price_without_a_currency_is_not_trusted_for_a_foreign_filer():
    r = run(["SAP"], price=lambda t: (250.0, "2026-12-03"))[0][0]
    assert r["price"] is None and r["notes"][0]["code"] == "foreign_currency"


def test_an_adr_price_is_left_for_the_user_even_when_the_currency_matches():
    r = run(["NVS"])[0][0]                                                           # Novartis: USD, a 20-F filer
    assert r["ccy"] == "USD" and r["price"] is None and r["notes"][-1]["code"] == "adr_price"
    assert "ordinary share" in r["notes"][-1]["text"]


def test_ifrs_filers_carry_their_own_currency_and_figures():
    r = run(["SHEL"])[0][0]
    assert r["ccy"] == "USD" and r["ebit_code"] == "pretax_interest" and r["revenue"] > 100000
    rows, failed = run(["TTE"])                                                      # no usable operating line at all
    assert rows == [] and failed.reasons["TTE"]["code"] == "no_operating_income"
    assert "Add EBIT by hand" in failed.reasons["TTE"]["text"]
    rows, _ = R.peer_data(["TM"], fetch_facts=fetch_facts, fetch_price=lambda t: (200.0, "x", "USD"), tickers=TICKERS,
                          as_of="2025-10-01")
    assert rows[0]["ccy"] == "JPY" and rows[0]["price"] is None                      # yen figures, dollar price: blank


def test_a_missing_price_keeps_the_peer_and_says_to_paste_one():
    def boom(t):
        raise RuntimeError("feed down")
    r = run(["AAPL"], price=boom)[0][0]
    assert r["price"] is None and r["notes"][0]["code"] == "no_price"
    assert r["notes"][0]["text"] == "No price for AAPL: paste it from your terminal."


def test_sec_down_is_not_reported_as_a_missing_company():
    def down(cik):
        raise RuntimeError("SEC request failed: timed out")
    _, failed = R.peer_data(["AAPL"], fetch_facts=down, fetch_price=lambda t: (1, "x"), tickers=TICKERS, as_of=TODAY)
    assert failed.reasons["AAPL"] == {"code": "sec_unreachable", "text": "SEC data did not load. Try again."}
    assert failed.sentences() == ["SEC data did not load. Try again."]


def test_a_name_that_starts_the_name_of_two_companies_takes_the_bigger_and_says_so():
    r = run(["Emerson"])[0][0]
    assert r["ticker"] == "EMR"
    assert r["notes"][0]["code"] == "name_match" and "Emerson Radio" in r["notes"][0]["text"]


def test_user_sentences_collect_every_reason_in_plain_words():
    rows, failed = run(["Siemens", "ABB", "SAP", "Emerson Electric", "TTE"], price=lambda t: (9.0, "x", "USD"))
    text = " ".join(P.user_sentences(rows, failed))
    for part in ("Siemens does not file with the SEC", "ABB stopped filing with the SEC in 2024",
                 "SAP reports in EUR; enter its price in EUR.", "reports no operating income line",
                 "Add EBIT by hand"):
        assert part in text, part
    assert "us-gaap" not in text and "XBRL" not in text and "no_operating_income" not in text


# ---- the quarterly rules, on small made-up facts
def _u(val, end, start=None, form="10-K", filed=None):
    d = {"val": val, "end": end, "form": form, "filed": filed or end}
    if start:
        d["start"] = start
    return d


def _facts(extra=None):
    g = {"Revenues": {"units": {"USD": [_u(1000e6, "2025-12-31", "2025-01-01"),
                                        _u(600e6, "2026-06-30", "2026-01-01", "10-Q"),
                                        _u(450e6, "2025-06-30", "2025-01-01", "10-Q"),
                                        _u(900e6, "2026-09-30", "2026-01-01", "10-Q"),
                                        _u(700e6, "2025-09-30", "2025-01-01", "10-Q")]}},
         "OperatingIncomeLoss": {"units": {"USD": [_u(150e6, "2025-12-31", "2025-01-01"),
                                                   _u(100e6, "2026-06-30", "2026-01-01", "10-Q"),
                                                   _u(70e6, "2025-06-30", "2025-01-01", "10-Q")]}}}
    g.update(extra or {})
    return {"facts": {"dei": {"EntityCommonStockSharesOutstanding": {"units": {"shares": [_u(100e6, "2026-10-20")]}}},
                      "us-gaap": g}}


def test_ltm_needs_the_same_quarter_on_every_line():
    f = P.figures(_facts(), TODAY)
    assert f["basis"] == "FY"          # revenue has a Sep quarter, operating income stops at June: no mixed LTM
    ok = _facts({"OperatingIncomeLoss": {"units": {"USD": [
        _u(150e6, "2025-12-31", "2025-01-01"), _u(130e6, "2026-09-30", "2026-01-01", "10-Q"),
        _u(90e6, "2025-09-30", "2025-01-01", "10-Q")]}}})
    g = P.figures(ok, TODAY)
    assert g["basis"] == "LTM" and g["ltm_end"] == "2026-09-30"
    assert g["vals"]["revenue"] == 1000e6 + 900e6 - 700e6 and g["vals"]["ebit"] == 150e6 + 130e6 - 90e6


def test_ltm_older_than_120_days_behind_the_newest_quarter_falls_back_to_the_year():
    f = _facts({"OperatingIncomeLoss": {"units": {"USD": [
        _u(150e6, "2025-12-31", "2025-01-01"), _u(100e6, "2026-06-30", "2026-01-01", "10-Q"),
        _u(70e6, "2025-06-30", "2025-01-01", "10-Q")]}},
        "Revenues": {"units": {"USD": [_u(1000e6, "2025-12-31", "2025-01-01"),
                                       _u(600e6, "2026-06-30", "2026-01-01", "10-Q"),
                                       _u(450e6, "2025-06-30", "2025-01-01", "10-Q")]}},
        "NetIncomeLoss": {"units": {"USD": [_u(5e6, "2026-09-30", "2026-07-01", "10-Q")]}}})
    f["facts"]["us-gaap"]["NetIncomeLoss"] = {"units": {"USD": [_u(5e6, "2026-09-30", "2026-07-01", "10-Q")]}}
    g = P.figures(f, TODAY)
    assert g["basis"] == "LTM" and g["ltm_end"] == "2026-06-30"        # 92 days behind the September quarter: inside
    f["facts"]["us-gaap"]["NetIncomeLoss"] = {"units": {"USD": [_u(5e6, "2026-12-31", "2026-10-01", "10-Q")]}}
    assert P.figures(f, "2027-01-15")["basis"] == "FY"                 # 184 days behind: the year, labelled


def test_gross_profit_less_opex_must_agree_with_pretax_income():
    f = _facts({"OperatingIncomeLoss": {"units": {"USD": []}},
                "GrossProfit": {"units": {"USD": [_u(400e6, "2025-12-31", "2025-01-01")]}},
                "OperatingExpenses": {"units": {"USD": [_u(250e6, "2025-12-31", "2025-01-01")]}},
                "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest": {
                    "units": {"USD": [_u(130e6, "2025-12-31", "2025-01-01")]}},
                "InterestExpense": {"units": {"USD": [_u(20e6, "2025-12-31", "2025-01-01")]}}})
    f["facts"]["us-gaap"]["Revenues"]["units"]["USD"] = [u for u in f["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
                                                          if u["form"] == "10-K"]
    e = P.figures(f, TODAY)["ebit"]
    assert e["code"] == "gp_opex" and e["val"] == 150e6 and "gross profit less operating expenses" in e["label"]
    f["facts"]["us-gaap"]["GrossProfit"]["units"]["USD"] = [_u(900e6, "2025-12-31", "2025-01-01")]   # 650 vs 150: no
    assert P.figures(f, TODAY)["ebit"]["code"] == "pretax_interest"


def test_depreciation_alone_is_labelled_as_such():
    f = _facts({"Depreciation": {"units": {"USD": [_u(30e6, "2025-12-31", "2025-01-01")]}}})
    f["facts"]["us-gaap"]["Revenues"]["units"]["USD"] = [u for u in f["facts"]["us-gaap"]["Revenues"]["units"]["USD"]
                                                          if u["form"] == "10-K"]
    d = P.figures(f, TODAY)["da"]
    assert d["val"] == 30e6 and "depreciation only" in d["label"]
    r = P.build_row(P.figures(f, TODAY), "ACME", "ACME CORP", "ACME", lambda t: (10.0, "2026-12-01", "USD"))
    assert "depreciation only" in r["source"]


# ---- the workbook
def _comps_book(tmp_path, tickers, price):
    spec = {"title": "Peers", "peers": [{"ticker": t, "name": t} for t in tickers]}
    return R.build_comps(spec, tmp_path, fetch_facts=fetch_facts, fetch_price=price, tickers=TICKERS, as_of=TODAY,
                         fetch_filings=fetch_filings)


def test_comps_workbook_has_a_blue_price_column_with_source_date_and_comments(tmp_path):
    from openpyxl import load_workbook
    res = _comps_book(tmp_path, ["AAPL", "MSFT", "EMR", "SAP"], lambda t: (100.0, "2026-12-03", "USD"))
    ws = load_workbook(res["path"])["Comps"]
    hdr = next(r for r in range(1, 8) if ws.cell(row=r, column=1).value == "Company")
    heads = {ws.cell(row=hdr, column=c).value: c for c in range(1, 16)}
    assert {"Reports in", "Price date", "Price source"} <= set(heads)
    pc = next(c for h, c in heads.items() if str(h).startswith("Share price"))
    first = ws.cell(row=hdr + 1, column=pc)
    assert first.value == 100.0 and first.font.color.rgb.endswith("0000FF")            # a blue input cell
    assert ws.cell(row=hdr + 1, column=heads["Price date"]).value == "2026-12-03"
    assert "Yahoo Finance" in ws.cell(row=hdr + 1, column=heads["Price source"]).value
    assert "Share prices are not in SEC filings" in str(ws["A2"].value)
    emr = next(r for r in range(hdr + 1, hdr + 6) if ws.cell(row=r, column=1).value.startswith("EMR"))
    cm = ws.cell(row=emr, column=next(c for h, c in heads.items() if str(h).startswith("Adj. EBITDA"))).comment
    assert cm and "approximate: pre-tax income plus net interest" in cm.text
    sap = next(r for r in range(hdr + 1, hdr + 6) if ws.cell(row=r, column=1).value.startswith("SAP"))
    assert ws.cell(row=sap, column=pc).value is None                                    # no dollar price against euros
    assert ws.cell(row=sap, column=heads["Reports in"]).value == "EUR"
    assert any("SAP reports in EUR; enter its price in EUR." == str(c.value) for row in ws.iter_rows() for c in row)
    assert any("SAP reports in EUR" in n for n in res["notes"])                         # and the chat reply says so


@pytest.mark.skipif(not find_soffice(), reason="LibreOffice not installed")
def test_a_pasted_price_updates_the_multiple_and_no_price_gives_none(tmp_path, monkeypatch):
    monkeypatch.setenv("MH_ALLOW_SYSTEM_SOFFICE", "1")
    from openpyxl import load_workbook
    from engines.sheets.qa import recalc_values
    res = _comps_book(tmp_path, ["AAPL", "MSFT", "KO", "SAP"], lambda t: (100.0, "2026-12-03", "USD"))
    v = recalc_values(res["path"])["Comps"]
    hdr = next(r for r in range(1, 8) if v.cell(row=r, column=1).value == "Company")
    heads = {v.cell(row=hdr, column=c).value: c for c in range(1, 20)}
    evc = next(c for h, c in heads.items() if str(h).startswith("EV / EBITDA"))
    eqc = next(c for h, c in heads.items() if str(h).startswith("Equity value"))
    sap = next(r for r in range(hdr + 1, hdr + 6) if v.cell(row=r, column=1).value.startswith("SAP"))
    assert v.cell(row=sap, column=eqc).value == "Enter price" and v.cell(row=sap, column=evc).value == "NM"
    wb = load_workbook(res["path"])
    ws = wb["Comps"]
    pc = next(c for h, c in heads.items() if str(h).startswith("Share price"))
    ws.cell(row=sap, column=pc).value = 200.0                                           # the banker pastes a EUR price
    wb.save(tmp_path / "pasted.xlsx")
    v2 = recalc_values(tmp_path / "pasted.xlsx")["Comps"]
    assert isinstance(v2.cell(row=sap, column=evc).value, (int, float)) and v2.cell(row=sap, column=evc).value > 0


def test_a_deal_model_without_three_priced_peers_leaves_the_comps_out_and_says_why(monkeypatch):
    rows, failed = run(["AAPL", "MSFT", "SAP", "Siemens"], price=lambda t: (100.0, "2026-12-03", "USD"))
    four = run(["AAPL", "MSFT", "KO", "SAP"])[0]
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: (rows, failed))
    s = R.source_peers({"peer_names": ["AAPL", "MSFT", "SAP", "Siemens"]})
    assert s["peers"] == [] and "Siemens does not file with the SEC" in " ".join(s["peers_reasons"])
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: (four, failed))
    s = R.source_peers({"peer_names": ["AAPL", "MSFT", "KO", "SAP"]})
    assert len(s["peers"]) == 4 and s["peers"][-1]["price"] is None                     # kept, price still to enter


# ---- the user sees the peers before the model is built
PEERS = [{"name": "Veeva Systems", "ticker": "VEEV", "named": False}, {"name": "Bentley Systems", "ticker": "BSY",
                                                                          "named": False}]


def test_the_proposed_peers_are_shown_in_plain_words_with_one_question():
    txt = R.peers_needed("Build a comps table for a vertical SaaS company", "make_spreadsheet", propose=lambda t: PEERS)
    assert txt.startswith("PEERS NEEDED") and "Veeva Systems (VEEV), Bentley Systems (BSY)" in txt
    assert "Peers: VEEV, BSY" in txt
    qs = json.loads(txt.split("questions_json: ")[1])
    assert len(qs) == 1 and qs[0]["header"] == "Peers"
    assert [o["label"] for o in qs[0]["options"]] == ["Build with these", "Change the list"]
    assert qs[0]["options"][0]["recommended"] and "Veeva Systems (VEEV)" in qs[0]["question"]
    from meshpool_harness.agent import ask as ASK
    ASK.normalize({"questions": qs})                                    # the shape ask_user takes


def test_the_peers_are_not_asked_when_given_named_or_headless(monkeypatch):
    task = "Build a comps table for a vertical SaaS company"
    assert R.peers_needed(task + "\nPeers: VEEV, BSY, PTC", propose=lambda t: PEERS) is None
    assert R.peers_needed(task, propose=lambda t: [dict(p, named=True) for p in PEERS]) is None   # the user named them
    assert R.peers_needed(task + ", use defaults", propose=lambda t: PEERS) is None
    assert R.peers_needed("Summarise our Q3 sales", propose=lambda t: PEERS) is None              # not a comps request
    monkeypatch.setenv("MH_ASK_AUTO", "1")                                                         # headless / Full access
    assert R.peers_needed(task, propose=lambda t: PEERS) is None

    def broken(t):
        raise RuntimeError("model down")
    monkeypatch.delenv("MH_ASK_AUTO")
    assert R.peers_needed(task, propose=broken) is None                 # a failed proposal never blocks the build


def test_the_confirmed_peers_replace_the_models(monkeypatch):
    task = "LBO with comps\nPeers: VEEV, BSY, PTC"
    assert R.peers_given(task) == ["VEEV", "BSY", "PTC"]
    seen = {}
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: (seen.setdefault("names", names) and [], []))
    R.source_peers({"peer_names": ["XXXX", "YYYY"], "peer_labels": {"XXXX": "x"}}, task=task)
    assert seen["names"] == ["VEEV", "BSY", "PTC"]
    out = R.ask_peers(task, client=None, model="m", task_id="t")        # no model call when the list is given
    assert [p["name"] for p in out["peers"]] == ["VEEV", "BSY", "PTC"]


def test_the_reply_names_the_peers_it_chose_and_the_ones_you_gave_are_not_relabelled(monkeypatch):
    rows = run(["AAPL", "MSFT", "KO"])[0]
    monkeypatch.setattr(R, "peer_data", lambda names, **kw: (rows, []))
    s = R.source_peers({"peer_names": ["AAPL", "MSFT", "KO"]}, task="comps")
    assert not s.get("peers_given") and len(s["peers"]) == 3
    s2 = R.source_peers({"peer_names": ["AAPL"]}, task="comps\nPeers: AAPL, MSFT, KO")
    assert s2["peers_given"] is True


def test_make_spreadsheet_asks_for_the_peers_first_and_builds_once_confirmed(monkeypatch):
    from meshpool_harness.agent import office_mcp_server as O
    built = []
    monkeypatch.setattr(O, "_engine", lambda engine, request, files, save_as=None: (built.append(request) or ("built", False)))
    monkeypatch.setattr(R, "propose_peers", lambda task, **kw: PEERS)
    text, err = O.make_spreadsheet("Trading comps for a vertical SaaS company")
    assert text.startswith("PEERS NEEDED") and not built and not err
    text, _ = O.make_spreadsheet("Trading comps for a vertical SaaS company\nPeers: VEEV, BSY")
    assert text == "built" and built[-1].endswith("Peers: VEEV, BSY")
    text, _ = O.make_spreadsheet("Region summary of the sales")           # nothing about peers: straight through
    assert text == "built"
    from meshpool_harness.agent.core import WORK_SYSTEM
    assert "PEERS NEEDED" in WORK_SYSTEM
