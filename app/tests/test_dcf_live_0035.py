"""0.0.35: what the live 0.0.34 DCF runs showed (Edita on the EGX, Autodesk at the SEC). Offline: no network, no model."""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from engines.sheets import scanned as SN
from meshpool_harness.agent import office_mcp_server as S

FX = Path(__file__).parent / "fixtures"
SPEC = json.loads((FX / "edita_spec.json").read_text())
OFF = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}


@pytest.fixture
def egx(tmp_path, monkeypatch):
    """An Egyptian company whose results page has its audited statements; the build itself is stubbed."""
    for k, v in OFF.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("MH_DCF_AUDITED", raising=False)
    monkeypatch.setattr(S, "_project", lambda: tmp_path)
    monkeypatch.setattr(S.OJ, "scratch_root", lambda *a: tmp_path / "jobs")
    for name in ("_DCF_BUILDS", "_DCF_ASKED", "_DCF_COMPANY", "_ENGINE_OUT", "_AUDITED"):
        monkeypatch.setattr(S, name, {})
    monkeypatch.setattr(S._CALL, "project", str(tmp_path), raising=False)
    monkeypatch.setattr(S._CALL, "asked", "make me a DCF for Edita", raising=False)
    aud, probs = SN.financials_from_spec(copy.deepcopy(SPEC), tmp_path / "audited.json")
    assert aud is not None and len(aud.years) >= 3, probs
    monkeypatch.setattr(S, "_audited_statements", lambda *a: (aud, ["https://example.com/annual-report.pdf"]))
    built = {}

    def build(fin, dest, **kw):
        built["fin"] = fin
        return {"path": str(dest)}
    monkeypatch.setattr(SN, "build_dcf", build)
    monkeypatch.setattr(S, "_dcf_summary", lambda res, *a: ("Saved the DCF workbook: " + res["path"], False))
    return aud, built


# A results-release figure the agent typed: no source, no D&A or capex, and no revenue drivers
TYPED = {"currency": "EGP", "unit": "m", "years": {"2025": {"revenue": 20915.1}, "9M2026": {"revenue": 19549.9}}}


def test_typed_financials_do_not_hold_up_an_audited_build(egx):
    # 0.0.34 live run, "make me a DCF for Edita": the agent passed figures typed from the results releases, the tool
    # refused them (no revenue drivers, then incomplete financials) and the turn ended with no workbook, although the
    # build would have set those figures aside for the audited statements
    aud, built = egx
    out, failed = S._dcf_from_scanned_core(company="Edita Food Industries", ticker="EFID.CA", country="Egypt",
                                           financials=copy.deepcopy(TYPED), answers={"terminal_growth": 0.08})
    assert not failed and out.startswith("Saved the DCF workbook"), out[:300]
    assert built["fin"] is aud
    assert any("audited statements" in n for n in S._CALL.dc_notes)


def test_typed_financials_still_need_fixing_where_they_are_the_history(egx, monkeypatch):
    monkeypatch.setattr(S, "_audited_statements", lambda *a: (None, []))      # no results page: they are the history
    out, failed = S._dcf_from_scanned_core(company="Edita Food Industries", ticker="EFID.CA", country="Egypt",
                                           financials=copy.deepcopy(TYPED), answers={"terminal_growth": 0.08})
    assert failed and out.startswith("Not built")


def _year_end(tmp_path, capital_m=280.0, eps=2.16, ni_m=2442.3):
    spec = copy.deepcopy(SPEC)
    last = spec["years"]["2025"]
    last.pop("shares", None)
    last.update(share_capital=capital_m, eps=eps, net_income=ni_m)
    fin, probs = SN.financials_from_spec(spec, tmp_path / "s.json")
    assert fin is not None, probs
    return fin


def test_the_share_count_takes_the_par_the_interim_eps_agrees_with(tmp_path):
    # Edita, 0.0.34 live run: FY2025 profit / EPS (2,442 m / 2.16 = 1,131 m, a weighted average after a buyback) picked
    # a par of 0.25 and 1,120 m shares at the year end, 1,676 m after the bonus issue since; the shares are 0.2 par
    # (2,094 m today), so the value per share was a quarter too high
    fin = _year_end(tmp_path)
    assert SN._shares_from_capital(fin)[0] == pytest.approx(1120.0)          # the year alone: as before
    fin.interim_eps = (418.9e6, 2528.0e6 / 1.21, "interim statements (2026-09-30)")
    n, how = SN._shares_from_capital(fin)
    assert n == pytest.approx(1400.0) and "0.2" in how and "interim" in how


def test_an_interim_that_agrees_with_no_par_leaves_the_year_end_reading(tmp_path):
    fin = _year_end(tmp_path)
    fin.interim_eps = (418.9e6, 3000.0e6, "interim statements (2026-09-30)")     # 0.14 a share: no par within 10%
    assert SN._shares_from_capital(fin)[0] == pytest.approx(1120.0)


def _facts_jan_year_end():
    """Company facts in the SEC's shape for a fictional software company with a 31 January year end, no inventory and
    its debt tagged as notes payable (as Autodesk's 10-K tags it)."""
    from engines.sheets import spreading as SP
    vals = {"revenue": 6000.0, "operating_income": 1300.0, "pretax_income": 1250.0, "income_tax": 250.0,
            "net_income": 1000.0, "da": 400.0, "capex": 60.0, "cash": 2200.0, "receivables": 900.0, "payables": 150.0,
            "ppe": 120.0, "total_assets": 10000.0, "total_equity": 2600.0, "total_liab_equity": 10000.0,
            "diluted_shares": 215.0}
    tags = {k: SP.LINE[k]["tags"][0] for k in vals}
    tags["long_debt"], tags["current_debt"] = "LongTermNotesPayable", "NotesPayableCurrent"
    vals["long_debt"], vals["current_debt"] = 2480.0, 500.0
    gaap: dict = {}
    for k, tag in tags.items():
        line = SP.LINE[k]
        rows = []
        for i, y in enumerate((2024, 2025, 2026)):
            f = {"end": f"{y}-01-31", "val": vals[k] * (0.8 + 0.1 * i) * (1 if line["unit"] == "shares" else 1e6),
                 "form": "10-K", "filed": f"{y}-03-15", "accn": f"0000000000-{y % 100}-000001", "fy": y, "fp": "FY"}
            if line["kind"] == "duration":
                f["start"] = f"{y - 1}-02-01"
            rows.append(f)
        gaap.setdefault(tag, {"units": {}})["units"].setdefault(line["unit"], []).extend(rows)
    return {"cik": 1, "entityName": "Example Software Inc", "facts": {"us-gaap": gaap}}


def test_a_january_year_end_reaches_the_valuation_dates():
    """0.0.34 Autodesk run: the year ending 31 January 2026 went into the model as 31 December 2026, after the
    valuation date, so nothing was rolled forward and the bridge questions asked for balances at a date not reached."""
    from engines.sheets import sec_financials as SF
    from engines.sheets import spreading as SP
    sp = SP.spread(_facts_jan_year_end(), 3)
    spec, why = SF.spec_from_spread(sp, "Example Software")
    assert spec, why
    assert spec["fiscal_year_end"] == "2026-01-31"
    fin, probs = SN.financials_from_spec(spec, "/nonexistent/x.json")
    assert fin, probs
    vd, fye = SN._valuation_dates(fin, {"valuation_date": "2026-12-14"})
    assert fye.isoformat() == "2026-01-31" and (vd - fye).days == 317


def test_notes_payable_and_the_balance_sheet_reach_the_us_build():
    """0.0.34 Autodesk run: debt tagged only as notes payable was not read (the bridge used an estimate), and total
    equity and PP&E were not passed on, so there was no Three statements tab."""
    from engines.sheets import sec_financials as SF
    from engines.sheets import spreading as SP
    spec, why = SF.spec_from_spread(SP.spread(_facts_jan_year_end(), 3), "Example Software")
    last = spec["years"]["2026"]
    assert last["long_debt"] == pytest.approx(2480.0) and last["short_debt"] == pytest.approx(500.0)
    assert last["total_equity"] == pytest.approx(2600.0) and last["ppe"] == pytest.approx(120.0)
    assert "inventory" not in last
