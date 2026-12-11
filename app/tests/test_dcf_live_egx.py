"""Live runs of 11 Dec 2026 on Egyptian companies, both ending with a memo and no DCF or the wrong one:

- Oriental Weavers (EGX: ORWE): the downloaded annual report gave no revenue, so the build raised "revenue was not read
  for the last year" twice (an error the model could not act on); the statements were downloaded again each call
  ("(2)" copies); and the financials the model then researched were refused four times for their shape.
- CI Capital, an investment bank and non-bank lender, was valued by EBITDA and free cash flow to the firm.

Stubs only: no model, no network."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from engines.sheets import scanned as SN

OFFLINE = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0",
           "MH_VALUATION_AUTOPILOT": "0", "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0",
           "MH_VALUATION_TARGETS": "0"}
SPEC = Path(__file__).parent / "fixtures" / "dcf_spec_example.json"
CI = "Diversified financial services (investment banking + non-bank lending)"


@pytest.fixture
def offline(monkeypatch):
    for k, v in OFFLINE.items():
        monkeypatch.setenv(k, v)


# ------------------------------------------------------------------------- the model's statements, in its shapes
LINE_MAJOR = {"revenue": {"2023": 17659, "2024": 24289, "2025": 26623}, "ebitda": {"2023": 2943, "2024": 3973, "2025": 3871},
              "ebit": {"2023": 2157, "2024": 2813, "2025": 2753}, "net_income": {"2023": 1892, "2024": 2542, "2025": 2263},
              "da": {"2023": 786, "2024": 1160, "2025": 1118}, "capex": {"2023": 622, "2024": 801, "2025": 929},
              "cash": 11200, "debt": 10600, "minority_interest": 1966, "tax_rate": 0.225, "wacc": 0.1572,
              "terminal_growth": 0.05, "market_price": 23.49, "shares": 665,
              "source": "Oriental Weavers audited accounts FY2023-FY2025; stockanalysis.com/quote/egx/ORWE/financials"}
BLOCKS = {"source": {"name": "Oriental Weavers consolidated statements FY2023-FY2025", "form": "annual",
                     "filing_date": "2026-03-15", "link": "https://stockanalysis.com/quote/egx/ORWE/financials/"},
          "income_statement": {"2023": {"revenue": 17659, "ebitda": 2943, "ebit": 2157, "net_income": 1892, "d_and_a": 786, "tax": 548},
                               "2024": {"revenue": 24289, "ebitda": 3973, "ebit": 2813, "net_income": 2542, "d_and_a": 1160, "tax": 790},
                               "2025": {"revenue": 26623, "ebitda": 3871, "ebit": 2753, "net_income": 2263, "d_and_a": 1118, "tax": 780}},
          "balance_sheet": {"2023": {"cash": 4800, "debt": 5200, "equity": 16400, "minority_interest": 1700},
                            "2024": {"cash": 8100, "debt": 7400, "equity": 19300, "minority_interest": 1850},
                            "2025": {"cash": 8400, "debt": 8500, "equity": 20800, "minority_interest": 1966}},
          "cash_flow": {"2023": {"capex": 622, "change_in_nwc": 900}, "2024": {"capex": 801, "change_in_nwc": 1400},
                        "2025": {"capex": 929, "change_in_nwc": 1200}}}


def test_statements_given_line_by_line_are_read_with_the_lone_balances_in_the_last_year(tmp_path):
    fin, probs = SN.financials_from_spec(json.loads(json.dumps(LINE_MAJOR)), tmp_path / "s.json")
    assert not probs and fin.years == [2023, 2024, 2025]
    assert fin.value("revenue", 2025) == 26623 and fin.value("operating_income", 2024) == 2813
    assert fin.value("cash", 2025) == 11200 and fin.value("long_debt", 2025) == 10600 and fin.value("nci", 2025) == 1966
    assert fin.value("income_tax", 2025) == pytest.approx(2263 / 0.775 - 2263)       # at the tax rate given, said so
    assert any("22.5% tax rate given" in n for n in fin.notes)


def test_statements_given_per_statement_are_read(tmp_path):
    fin, probs = SN.financials_from_spec(json.loads(json.dumps(BLOCKS)), tmp_path / "s.json")
    assert not probs and fin.years == [2023, 2024, 2025]
    assert fin.value("revenue", 2023) == 17659 and fin.value("da", 2025) == 1118 and fin.value("capex", 2024) == 801
    assert fin.value("pretax_income", 2025) == 2263 + 780 and fin.value("total_equity", 2025) == 20800
    assert "stockanalysis.com" in fin.cell("revenue", 2025).source


def test_a_shape_with_no_source_still_asks_for_it_and_only_for_it(tmp_path):
    spec = {k: v for k, v in LINE_MAJOR.items() if k != "source"}
    fin, probs = SN.financials_from_spec(spec, tmp_path / "s.json")
    assert fin is None and len(probs) == 1 and "source" in probs[0]


# ----------------------------------------------------------------------------- no revenue: never a bare crash
def _fin(tmp_path, drop_revenue_years=()):
    spec = json.loads(SPEC.read_text())
    fin, _ = SN.financials_from_spec(spec, tmp_path / "s.json")
    for y in drop_revenue_years:
        fin.cells["revenue"].pop(y, None)
    return fin


def test_a_last_year_without_revenue_is_left_out_and_said_not_a_crash(tmp_path, offline):
    fin = _fin(tmp_path, drop_revenue_years=(2025,))
    res = SN.build_dcf(fin, tmp_path / "dcf.xlsx", company="Example Industrial Co",
                       market={"country": "United States", "industry": "Machinery"})
    assert Path(res["path"]).exists()
    q = next(q for q in res["questions"] if q["key"] == "statements")
    assert "FY2025" in q["ask"] and "FY2024" in q["ask"] and "financials" in q["ask"]


def test_no_revenue_in_any_year_is_one_instruction_to_pass_the_statements(tmp_path, offline):
    from meshpool_harness.agent import office_mcp_server as O
    fin = _fin(tmp_path, drop_revenue_years=(2024, 2025))
    with pytest.raises(SN.NoRevenue) as e:
        SN.build_dcf(fin, tmp_path / "dcf.xlsx", company="Example Industrial Co", market={"country": "United States"})
    text = O._no_years_or("Oriental Weavers statements 2023.pdf", e.value, "")
    assert text.startswith("Not built: no revenue could be read for any year from Oriental Weavers statements 2023.pdf")
    assert "Do this one thing next" in text and "financials" in text and '"years"' in text
    assert "ValueError" not in text


def test_the_dcf_tool_answers_a_report_with_no_revenue_with_the_instruction(tmp_path, monkeypatch, offline):
    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setenv("MESHPOOL_PROJECT", str(tmp_path))
    monkeypatch.setattr(O._CALL, "project", str(tmp_path), raising=False)
    pdf = tmp_path / "Oriental Weavers statements 2023.pdf"
    pdf.write_bytes(b"%PDF-1.4\n%stub\n")
    empty = SN.Financials(path=str(pdf), years=[2022, 2023], cells={"cash": {2023: SN.FCell("cash", 2023, 1.0, "single", "p67")}})
    monkeypatch.setattr(SN, "read_financials", lambda p, pages=None: empty)
    monkeypatch.setattr(O, "_not_a_report", lambda p: "")
    text, failed = O._dcf_from_scanned_core(path=str(pdf))
    assert failed and "Do this one thing next" in text and "Could not build" not in text


# ------------------------------------------------------------------------------------- one download per filing
def test_the_same_filing_is_saved_once(tmp_path, monkeypatch):
    from engines.valuation import filings as FL
    from meshpool_harness import offline as OFF
    from meshpool_harness import web as W
    body = b"%PDF-1.7\n" + b"x" * 200
    calls = []
    monkeypatch.setattr(OFF, "require", lambda: None)
    monkeypatch.setattr(W, "check_domain", lambda url: None)
    monkeypatch.setattr(W, "_get", lambda url, **k: calls.append(url) or (200, {}, body, url))
    a = FL.download("https://ir.example.com/ar2023.pdf", tmp_path, name="Oriental Weavers statements 2023.pdf")
    b = FL.download("https://ir.example.com/ar2023.pdf", tmp_path, name="Oriental Weavers statements 2023.pdf")
    assert a == b and sorted(p.name for p in tmp_path.iterdir()) == ["Oriental Weavers statements 2023.pdf"]
    monkeypatch.setattr(W, "_get", lambda url, **k: (200, {}, body + b"y", url))
    other = FL.download("https://ir.example.com/ar2024.pdf", tmp_path, name="Oriental Weavers statements 2023.pdf")
    assert other.name == "Oriental Weavers statements 2023 (2).pdf"          # a different file is never replaced

    from meshpool_harness.agent import office_mcp_server as O
    monkeypatch.setattr(O, "_project", lambda: tmp_path)
    fetched = []

    def fake_download(url, d, name=None):
        fetched.append(url)
        (Path(d) / name).write_bytes(body)
        return Path(d) / name
    monkeypatch.setattr(FL, "download", fake_download)
    p1 = O._download("https://ir.example.com/pres.pdf", "Oriental Weavers presentation 2026.pdf")
    p2 = O._download("https://ir.example.com/pres.pdf", "Oriental Weavers presentation 2026.pdf")
    assert p1 == p2 and fetched == ["https://ir.example.com/pres.pdf"]        # the second call does not fetch at all


# --------------------------------------------------------------------------------------- a lender is not an FCFF
def test_financial_firms_are_recognised_from_the_industry_given():
    assert SN.financial_industry(CI) == "Financial Svcs. (Non-bank & Insurance)"
    assert SN.financial_industry("Investment banking") == "Brokerage & Investment Banking"
    assert SN.financial_industry("Commercial bank") == "Banks (Regional)"
    assert SN.financial_industry("Insurance") == "Insurance (General)"
    for x in ("Textiles and carpets", "Software", "Furn/Home Furnishings", "Real estate investment", ""):
        assert SN.financial_industry(x) is None


def test_a_lender_with_book_equity_is_valued_on_its_equity(tmp_path, offline):
    res = SN.build_dcf(_fin(tmp_path), tmp_path / "ci.xlsx", company="CI Capital",
                       market={"country": "Egypt", "industry": CI})
    assert res.get("model") == "excess_return"


def test_a_lender_without_book_equity_gets_an_fcff_said_to_be_indicative(tmp_path, offline):
    from openpyxl import load_workbook
    fin = _fin(tmp_path)
    for k in ("total_equity", "total_assets", "total_liabilities"):     # no equity line and none to derive it from
        fin.cells.pop(k, None)
    res = SN.build_dcf(fin, tmp_path / "ci.xlsx", company="CI Capital", market={"country": "Egypt", "industry": CI})
    assert res.get("model") != "excess_return" and res["gate"]["status"] != "ready"
    note = res["gate"]["review"][0]
    assert note["code"] == "financial_method" and "indicative only" in note["message"]
    assert "excess return" in note["message"] and "total_equity" in note["message"]
    cover = load_workbook(res["path"])["Cover"]
    assert "indicative only" in str(cover["C8"].value)                  # the first point on the Cover
