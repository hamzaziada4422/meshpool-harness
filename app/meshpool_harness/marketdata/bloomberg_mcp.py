"""Bloomberg as an MCP server, so every agent (Meshpool, Hermes, Pi) can use the user's own Terminal.

Run by the connector as  python -m meshpool_harness.marketdata.bloomberg_mcp . Nothing leaves this computer: it talks to
the Terminal on localhost:8194 and answers the agent over stdio. Results are text with the source label on every line.
"""
from __future__ import annotations

import json

from meshpool_harness.agent.mcp_stdio import Tool, ToolFailed, serve
from meshpool_harness.marketdata import bloomberg as B
from meshpool_harness.marketdata.base import VendorError

LABEL = "Bloomberg Terminal (Desktop API, this computer)"


def _client() -> B.Bloomberg:
    d = B.diagnose()
    if not d["ok"]:
        raise ToolFailed(d["message"])
    return B.Bloomberg()


def _render(kind: str, tk: str, rows, note: str) -> str:
    lines = [f"Source: {LABEL}; {kind} for {B.ticker(tk)}"]
    for r in rows:
        lines.append(f"- {r.name}{(' ' + r.period) if r.period else ''}: {r.value} {r.unit}".rstrip()
                     + (f" (as of {r.as_of})" if r.as_of else "") + f" [{LABEL}]")
    if note:
        lines.append(f"Note: {note}")
    if not rows:
        lines.append("No figures returned.")
    return "\n".join(lines)


def _kind(kind):
    def run(ticker: str):
        try:
            rows, note = _client().answer(kind, ticker)
        except VendorError as e:
            raise ToolFailed(str(e))
        return _render(kind, ticker, rows, note)
    return run


def bloomberg_reference(tickers: list, fields: list, overrides: dict | None = None) -> str:
    try:
        r = _client().reference(list(tickers), [str(f).upper() for f in fields], overrides or None)
    except VendorError as e:
        raise ToolFailed(str(e))
    return json.dumps({"source": LABEL, "data": r}, default=str)


def bloomberg_history(ticker: str, fields: list, start: str, end: str = "", period: str = "DAILY") -> str:
    try:
        r = _client().history(ticker, [str(f).upper() for f in fields], start, end, period)
    except VendorError as e:
        raise ToolFailed(str(e))
    return json.dumps({"source": LABEL, **r}, default=str)


_T = {"ticker": {"type": "string", "description": "Ticker, e.g. AAPL (US assumed) or 'AAPL US Equity' or '7203 JT Equity'"}}
TOOLS = {
    "bloomberg_fundamentals": Tool(_kind("fundamentals"), "Annual revenue, EBITDA, income, cash flow, capex, assets, "
                                   "cash and debt for five fiscal years from the user's Bloomberg Terminal.", _T, ["ticker"]),
    "bloomberg_estimates": Tool(_kind("estimates"), "Consensus (BEST) revenue, EBITDA, EPS and net income for the next "
                                "three fiscal years from the Terminal.", _T, ["ticker"]),
    "bloomberg_prices": Tool(_kind("prices"), "A year of daily closes plus market cap, enterprise value, shares and "
                             "beta from the Terminal.", _T, ["ticker"]),
    "bloomberg_comps": Tool(_kind("comps"), "Bloomberg's peer set for a company with market cap, EV/EBITDA, P/E and "
                            "EV/Sales (LTM).", _T, ["ticker"]),
    "bloomberg_reference": Tool(bloomberg_reference, "Any Bloomberg field (ReferenceDataRequest): BDP for one or more "
                                "securities. Field mnemonics as in FLDS<GO>.",
                                {"tickers": {"type": "array", "items": {"type": "string"}},
                                 "fields": {"type": "array", "items": {"type": "string"}},
                                 "overrides": {"type": "object", "description": "Field overrides, e.g. {\"BEST_FPERIOD_OVERRIDE\": \"1FY\"}"}},
                                ["tickers", "fields"]),
    "bloomberg_history": Tool(bloomberg_history, "Historical series (BDH) for one security.",
                              {**_T, "fields": {"type": "array", "items": {"type": "string"}},
                               "start": {"type": "string", "description": "YYYY-MM-DD"},
                               "end": {"type": "string", "description": "YYYY-MM-DD, default today"},
                               "period": {"type": "string", "enum": ["DAILY", "WEEKLY", "MONTHLY", "QUARTERLY", "YEARLY"]}},
                              ["ticker", "fields", "start"]),
}


def main():
    serve("bloomberg", TOOLS, instructions="Figures from the user's own Bloomberg Terminal. Cite them as "
          "'Bloomberg Terminal' with the date. Do not copy them into material that leaves the user's firm without asking.")


if __name__ == "__main__":
    main()
