"""A US filer's statements for the DCF engine, read from SEC company facts (the 10-K XBRL), with no scanned report and no
model call. Audit M44: "DCF for Microsoft" returned a 7,000-character manual for the model instead of a workbook, although the
SEC spreader (spreading.py) was already in the tree.

    spec, question = statements_spec("Microsoft Corporation", "MSFT", cache_dir)

`spec` is the `financials` object dcf_from_scanned takes (every line carries its filing source), or None; `question` is one
short sentence a person can answer, or "".
"""
from __future__ import annotations

import os
import re

NEEDS = {"revenue": "revenue", "operating_income": "operating income", "pretax_income": "profit before tax",
         "income_tax": "income tax", "da": "depreciation and amortisation", "capex": "capital expenditure",
         "cash": "cash and cash equivalents"}
# spec line <- spreading line(s); costs are given as positive magnitudes
MAP = {"revenue": ("revenue",), "cogs": ("cogs",), "operating_income": ("operating_income",),
       "pretax_income": ("pretax_income",), "income_tax": ("income_tax",), "net_income": ("net_income",),
       "interest_expense": ("interest_expense",), "da": ("da",), "capex": ("capex",), "cash": ("cash",),
       "receivables": ("receivables",), "inventory": ("inventory",), "payables": ("payables",),
       "short_debt": ("short_debt", "current_debt"), "long_debt": ("long_debt",), "shares": ("diluted_shares",),
       # the balance sheet the Three statements tab and the bridge stand on (0.0.34: without them a US DCF had no
       # three statements, and minorities were asked for though the 10-K tags them)
       "ppe": ("ppe",), "total_assets": ("total_assets",), "total_equity": ("total_equity",), "nci": ("nci",),
       "total_liab_equity": ("total_liab_equity",)}
POSITIVE = {"cogs", "income_tax", "interest_expense", "capex"}


def _norm(name: str) -> str:
    return re.sub(r"\b(inc|corp|corporation|co|company|ltd|plc|holdings|the|group)\b|[^a-z0-9 ]", " ", name.lower()).split() and \
        " ".join(re.sub(r"\b(inc|corp|corporation|co|company|ltd|plc|holdings|the|group)\b|[^a-z0-9 ]", " ", name.lower()).split())


def ticker_for_name(company: str, user_agent: str | None = None, cache_dir=None) -> str:
    """The SEC ticker of a company named in words ("Autodesk" -> ADSK); "" when no SEC filer matches exactly."""
    from . import spreading as S
    rows = S.company_tickers(user_agent, cache_dir).values()
    want = _norm(company)
    hits = [r for r in rows if _norm(str(r.get("title", ""))) == want]
    return str(hits[0]["ticker"]) if hits else ""


def sec_spread(company: str, ticker: str = "", cache_dir=None, years: int = 3):
    """(Spread, "") for a US filer read from SEC company facts, or (None, one short question). cache_dir: a folder or
    several (read from any, a download saved in the first), so a revision round or a resumed build does not download
    the same filings again."""
    from . import spreading as S
    name = company or ticker
    if os.environ.get("MH_NO_INTERNET") == "1":
        return None, (f"I cannot reach the SEC filings from here, so I cannot read {name}'s statements. Attach its latest "
                      "annual report (10-K) or the statements as a PDF or Excel file, or ask me again when the internet is on.")
    try:
        tk = ticker or ticker_for_name(company, cache_dir=cache_dir)
        if not tk:
            return None, f"I could not find {name} among SEC filers. What is its ticker, or which country and exchange is it listed on?"
        facts = S.fetch_companyfacts(S.cik_for_ticker(tk, cache_dir=cache_dir), cache_dir=cache_dir)
        return S.spread(facts, years=years), ""
    except KeyError:
        return None, f"{tk} is not a US-listed ticker I can find at the SEC. Which exchange and country is {name} listed on?"
    except Exception as e:  # noqa: BLE001 - one plain sentence, never a traceback
        return None, (f"I could not read {name}'s SEC filings just now ({type(e).__name__}). Attach its latest annual report "
                      "(10-K) and I will build from that.")


def statements_spec(company: str, ticker: str = "", cache_dir=None, years: int = 3):
    """(financials spec, "") or (None, one short question for the user)."""
    sp, question = sec_spread(company, ticker, cache_dir, years)
    if sp is None:
        return None, question
    return spec_from_spread(sp, company or ticker)


def spec_from_spread(sp, name: str = ""):
    ys = list(sp.years)
    yrs = {lab: re.sub(r"\D", "", sp.ends[lab])[:4] for lab in ys}
    out: dict = {}
    lsrc: dict = {}
    for lab in ys:
        row: dict = {}
        for key, parts in MAP.items():
            vals = [sp.cells[p][lab] for p in parts if p in sp.cells and sp.cells[p][lab].value is not None]
            if not vals:
                continue
            v = sum(c.value for c in vals)
            row[key] = abs(v) if key in POSITIVE else v
            lsrc.setdefault(key, vals[0].source())
        if "interest_expense" not in row and (row.get("short_debt") or row.get("long_debt")):
            row["interest_expense"] = 0.0                 # the 10-K tags no separate interest line (it sits in other income)
            lsrc.setdefault("interest_expense", "Not reported as a separate line in the 10-K (included in other income and "
                            "expense); entered as 0, so the cost of debt is not derived from it")
        out[yrs[lab]] = row
    last = out[yrs[ys[-1]]]
    miss = [lab for k, lab in NEEDS.items() if k not in last]
    if miss:
        return None, (f"The latest {name or 'company'} 10-K does not give {miss[0]} in a form I can read. "
                      f"What was it for FY{yrs[ys[-1]]}, in USD millions?")
    entity = getattr(sp, "entity", "") or name
    spec = {"currency": "USD", "unit": "m", "years": out, "line_sources": lsrc,
            "source": f"SEC EDGAR company facts for {entity} (CIK {getattr(sp, 'cik', '')}), annual 10-K filings, "
                      f"fiscal years {', '.join(yrs[y] for y in ys)}",
            # the balance-sheet date of the last year: a January or June year end is not 31 December (0.0.34 Autodesk
            # run: FY2026 ends 31 January 2026, the model took 31 December 2026 and rolled nothing to the valuation date)
            "fiscal_year_end": str(sp.ends[ys[-1]])[:10]}
    return spec, ""
