"""Build app/tests/fixtures/peer_facts.json.gz: SEC company facts trimmed to the tags the comps code reads.

The comps tests run offline on these. To refresh them (a developer, with the network): save each company's
https://data.sec.gov/api/xbrl/companyfacts/CIK##########.json as <TICKER>.json in one folder, the SEC ticker list as
tickers.json (https://www.sec.gov/files/company_tickers.json), the Exxon predecessor's facts (CIK 34088) as
xom_old.json and ABB's submissions record as ABBNY_submissions.json, then:

    python3 testkit/make_peer_fixtures.py FOLDER

Send the SEC a User-Agent that names meshpool and stay under 10 requests a second when downloading.
"""
from __future__ import annotations

import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from engines.sheets import peers as P  # noqa: E402

KEEP_DAYS = 460                   # the latest fiscal year, this year's quarters and last year's for the LTM
NAMES_ROWS = {"EMR", "MSN", "ROK", "RMTI", "XOM", "SMERY", "SIEGY", "ABBNY", "SAP", "SHEL", "NVS", "TM", "TTE"}


def wanted() -> dict[str, set]:
    out: dict[str, set] = {"dei": set(P.SHARES_DEI)}
    for ns in (P.US, P.IFRS):
        tags = set()
        for tbl in (P.REVENUE, P.OPERATING, P.PRETAX, P.INTEREST_NET, P.INTEREST_EXPENSE, P.DA_TOTAL,
                    P.DA_DEPRECIATION, P.DA_AMORTISATION, P.SBC, P.STI, P.CASH):
            tags |= set(tbl[ns])
        out[ns] = tags
    out[P.US] |= {P.PRETAX_DOMESTIC, P.PRETAX_FOREIGN, "GrossProfit", "OperatingExpenses", "CostsAndExpenses"}
    out[P.US] |= {t for _, t in P.DEBT_TOTAL + P.DEBT_NONCURRENT + P.DEBT_CURRENT + P.SHARES_FALLBACK[P.US]}
    out[P.IFRS] |= {"ProfitLoss", "IncomeTaxExpenseContinuingOperations"}
    out[P.IFRS] |= {t for _, t in P.IFRS_DEBT_TOTAL + P.IFRS_DEBT_PARTS + P.SHARES_FALLBACK[P.IFRS]}
    return out


def _latest_year_end(facts: dict) -> str:
    best = ""
    for ns in (P.US, P.IFRS):
        for ccy in {u for t in P.REVENUE[ns] for u in ((facts["facts"].get(ns) or {}).get(t) or {}).get("units", {})}:
            for u in P._points(facts, [(ns, t) for t in P.REVENUE[ns]], ccy, True):
                best = max(best, u["end"])
    return best


def trim(facts: dict, keep: dict[str, set]) -> dict:
    from datetime import date, timedelta
    end = _latest_year_end(facts)
    cut = (date.fromisoformat(end) - timedelta(days=KEEP_DAYS)).isoformat() if end else "2025-01-01"
    out = {"entityName": facts.get("entityName"), "facts": {}}
    for ns, tags in (facts.get("facts") or {}).items():
        for tag, body in tags.items():
            if tag not in keep.get(ns, ()):
                continue
            units = {}
            for unit, pts in (body.get("units") or {}).items():
                kept = [{k: u[k] for k in ("val", "end", "start", "form", "filed") if k in u}
                        for u in pts if u.get("end", "") >= cut]
                if kept:
                    units[unit] = kept
            if units:
                out["facts"].setdefault(ns, {})[tag] = {"units": units}
    return out


def main(folder: str) -> None:
    src = Path(folder)
    keep = wanted()
    tick = json.loads((src / "tickers.json").read_text())
    rows = list(tick.values())
    names = {p.stem for p in src.glob("*.json")} - {"tickers", "xom_old", "ABBNY_submissions"}
    chosen = [r for r in rows if r["ticker"] in names | NAMES_ROWS]
    facts = {p: trim(json.loads((src / f"{p}.json").read_text()), keep) for p in sorted(names)}
    facts["CIK34088"] = trim(json.loads((src / "xom_old.json").read_text()), keep)
    sub = json.loads((src / "ABBNY_submissions.json").read_text())
    rec = sub["filings"]["recent"]
    keepi = [i for i, f in enumerate(rec["form"]) if f in ("20-F", "6-K") or f.startswith("15")][:40]
    subs = {"ABBNY": {"filings": {"recent": {"form": [rec["form"][i] for i in keepi],
                                              "filingDate": [rec["filingDate"][i] for i in keepi]}}}}
    out = ROOT / "app" / "tests" / "fixtures" / "peer_facts.json.gz"
    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as f:
        json.dump({"tickers": chosen, "facts": facts, "submissions": subs}, f, separators=(",", ":"))
    print(out, out.stat().st_size // 1024, "KB,", len(facts), "companies")


if __name__ == "__main__":
    main(sys.argv[1])
