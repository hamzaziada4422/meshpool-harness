"""What the researched events do to the model: a loan in another currency goes into net debt at the rate of its own
date (with that rate's source), and a buyback or a share issue after the balance sheet changes the share count the
value per share divides by. Regression (Edita, Dec 2026): the USD 25 m IFC loan stayed an open point for want of a
rate, and a share buyback had no way into the model. Offline: the rate lookup is replaced, no network."""
import copy
import json
import sys
from pathlib import Path

from openpyxl import load_workbook

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))

from engines.sheets import market_check as MC  # noqa: E402
from engines.sheets import scanned as SN  # noqa: E402
from engines.valuation import corporate_events as CE  # noqa: E402

FX = Path(__file__).parent / "fixtures"
SPEC = json.loads((FX / "edita_spec.json").read_text())
ENV = {"MH_NO_INTERNET": "1", "MH_VALUATION_LIVE": "0", "MH_VALUATION_ANALYST": "0", "MH_VALUATION_AUTOPILOT": "0",
       "MH_VALUATION_REVIEW": "0", "MH_VALUATION_GUIDANCE": "0", "MH_VALUATION_TARGETS": "0", "MH_DOC_CACHE": "0",
       "MESHPOOL_API_KEY": "x"}
SRC = "https://www.edita.com.eg/news/release, 2026"
EVENTS = [
    {"type": "financing", "entity": "IFC", "amount_m": 25, "currency": "USD", "date": "2026-11-26", "source": SRC},
    {"type": "buyback", "entity": "share buyback", "shares_m": 50, "amount_m": 1000, "currency": "EGP",
     "date": "2026-06-01", "source": SRC},
    {"type": "buyback", "entity": "treasury shares cancelled", "shares_m": 11, "date": "2026-07-01", "source": SRC},
]


def test_buybacks_and_issues_are_read_from_a_release():
    ev = CE.read_text("The board approved the buyback of up to 50 million shares. The company will issue 20 million "
                      "new shares to fund the plant. Edita cancelled 11 million treasury shares.", SRC, "2026-06-01")
    got = [(e["type"], e["entity"], e["shares_m"]) for e in ev]
    assert ("buyback", "share buyback", 50.0) in got
    assert ("share_issue", "new shares", 20.0) in got
    assert ("buyback", "treasury shares cancelled", 11.0) in got


def test_a_foreign_loan_takes_the_rate_of_its_date():
    seen = []

    def look(b, q, d):
        seen.append((b, q, d))
        return {"rate": 50.0, "source": f"rate {b}/{q} on {d}"}
    ev = [dict(EVENTS[0])]
    CE.fill_fx(ev, "EGP", look)
    assert seen == [("USD", "EGP", "2026-11-26")]
    assert ev[0]["fx_rate"] == 50.0 and "2026-11-26" in ev[0]["fx_source"]
    stated = [dict(EVENTS[0], fx_rate=48.0)]                 # the rate a release states wins
    CE.fill_fx(stated, "EGP", look)
    assert stated[0]["fx_rate"] == 48.0 and len(seen) == 1


def test_the_build_puts_the_loan_in_net_debt_and_the_buyback_in_the_share_count(tmp_path, monkeypatch):
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setenv("MESHPOOL_HOME", str(tmp_path / "home"))
    monkeypatch.setattr(MC, "lookup_fx_on", lambda b, q, d, fetch=None: {"rate": 50.0, "source": f"{b}/{q} on {d}"})
    fin, probs = SN.financials_from_spec(copy.deepcopy(SPEC), tmp_path / "e.json")
    assert fin, probs
    m = {"country": "Egypt", "industry": "Food Processing", "market_price": 21.30,
         "answers": {"shares_outstanding_m": 2094.5, "corporate_events": copy.deepcopy(EVENTS)}}
    res = SN.build_dcf(fin, tmp_path / "Edita.xlsx", company="Edita", market=m)
    lines = res["corporate_events"]["lines"]
    loan = next(x for x in lines if x["type"] == "financing")
    assert loan["d_debt"] == 1250.0 and loan["quantified"]
    buy = next(x for x in lines if x["entity"] == "share buyback")
    assert buy["d_shares"] == -50.0 and buy["d_debt"] == 1000.0
    tre = next(x for x in lines if x["entity"] == "treasury shares cancelled")
    assert tre["d_shares"] == 0.0 and "already outside" in tre["label"]
    assert buy["per_share"] != 0
    wb = load_workbook(res["path"])
    dest = next(iter(wb.defined_names["diluted_shares"].destinations))
    assert dest[0] == "Corporate events"
    cell = wb[dest[0]][dest[1].replace("$", "")].value
    assert str(cell).startswith("=diluted_shares_fs+SUM(")
