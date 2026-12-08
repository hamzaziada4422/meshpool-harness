"""The vendors Meshpool can connect, how each connects, and what to tell the user about its terms.

Facts below were checked on 2026-12-08 against each vendor's public pages; endpoints marked unverified could not be
exercised without a licence. "connector" is the id in mcp_apps (Settings, Connectors); "source" is the id in
engines/valuation/sources.yaml that a figure from this vendor is attributed to.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Vendor:
    id: str
    name: str
    connector: str                   # mcp_apps connector id
    source: str                      # valuation registry source id
    kind: str                        # "mcp" (remote server, OAuth) or "terminal" (local Bloomberg Desktop API)
    does: tuple                      # data kinds it can answer (base.KINDS)
    needs: str                       # what the user must have
    terms: str                       # licence note shown to the user
    hints: tuple = ()                # tool-name words that find the right tool when the schema is not known


_NO_STORE = ("Data stays in this session's memory and in the files you ask for. Check your licence before sharing "
             "decks or models that contain it outside your firm.")

VENDORS: dict[str, Vendor] = {v.id: v for v in (
    Vendor("capiq", "S&P Capital IQ", "sp-global", "capiq", "mcp",
           ("fundamentals", "estimates", "prices", "comps"),
           "A Capital IQ / S&P Global login with the Kensho kFinance (Capital IQ Financials) entitlement.",
           "S&P Global's licence governs use. " + _NO_STORE, ("search",)),
    Vendor("factset", "FactSet", "factset", "factset", "mcp",
           ("fundamentals", "estimates", "prices", "comps"),
           "A FactSet login whose subscription includes the AI-ready data (MCP) service.",
           "FactSet's licence governs use. " + _NO_STORE, ("fundamental", "estimate", "price", "search")),
    Vendor("bloomberg", "Bloomberg Terminal", "bloomberg", "bloomberg", "terminal",
           ("fundamentals", "estimates", "prices", "comps"),
           "A Bloomberg Terminal running and logged in on this computer (Desktop API on localhost:8194).",
           "Terminal data is for the licensed user's own use; do not pass it to others. " + _NO_STORE),
    Vendor("lseg", "LSEG Workspace", "lseg", "lseg", "mcp",
           ("fundamentals", "estimates", "prices"),
           "An LSEG licence with the MCP service enabled; LSEG's account team gives the server address.",
           "LSEG enforces your entitlements. " + _NO_STORE, ("search", "fundamental", "estimate")),
    Vendor("pitchbook", "PitchBook", "pitchbook", "pitchbook", "mcp",
           ("comps", "transactions"),
           "A PitchBook Premium login.",
           "PitchBook's licence restricts redistribution and bulk export. " + _NO_STORE, ("deal", "search")),
    Vendor("daloopa", "Daloopa", "daloopa", "daloopa", "mcp",
           ("fundamentals", "estimates"),
           "A Daloopa login.",
           "Daloopa figures are licensed per seat. " + _NO_STORE, ("fundamental", "search")),
    Vendor("morningstar", "Morningstar", "morningstar", "morningstar", "mcp",
           ("fundamentals", "prices", "comps"),
           "A Morningstar login with the MCP service.",
           "Morningstar's licence governs use. " + _NO_STORE, ("search", "fund", "equity")),
)}

# Order the router asks in: terminal data first (the user's own desk), then fundamentals specialists, then the rest.
PREFERENCE = ("bloomberg", "capiq", "factset", "lseg", "daloopa", "morningstar", "pitchbook")
