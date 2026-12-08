# Market-data connectors (Capital IQ, FactSet, Bloomberg and others)

Bankers connect the data licences they already hold. Settings, Connectors, "Market data and research" has one card per
vendor. Research, valuation, comps and deck builds then use that data first, cite it by vendor name and date, and fall
back to free sources when nothing is connected or a vendor fails.

## How each vendor connects (checked 2026-12-08; none exercised with a real account)

| Card | Route | Address | Sign-in | What the user needs |
|---|---|---|---|---|
| S&P Capital IQ | S&P Global / Kensho kFinance MCP | `https://kfinance.kensho.com/integrations/mcp` | browser OAuth | S&P Global login with Capital IQ Financials entitlement |
| FactSet | FactSet AI-ready data MCP | `https://mcp.factset.com/content/v1` | browser OAuth | FactSet login with the MCP service |
| Daloopa | Daloopa MCP | `https://mcp.daloopa.com/server/mcp` | browser OAuth | Daloopa login |
| PitchBook | PitchBook Premium MCP | `https://premium.mcp.pitchbook.com/mcp` | browser OAuth | PitchBook Premium login |
| Morningstar | existing card | `https://mcp.morningstar.com/mcp` | browser OAuth | Morningstar login |
| LSEG Workspace | LSEG MCP | given by the firm's LSEG account team | firm's LSEG credentials | add it under "Your own" with a name containing "LSEG"; Meshpool then recognises it |
| Bloomberg Terminal | Desktop API (`blpapi`, localhost:8194) | this computer | none: the logged-in Terminal | a running, logged-in Terminal on the same machine; Meshpool installs Bloomberg's `blpapi` library on Connect |

Bloomberg offers no hosted MCP server. Meshpool runs its own small local server (`marketdata/bloomberg_mcp.py`) that
talks to the Terminal, so every agent gets `bloomberg_fundamentals`, `_estimates`, `_prices`, `_comps`, `_reference`
(BDP) and `_history` (BDH). It works only while the Terminal is open and logged in; there is no Bloomberg Anywhere or
Data License route here.

## Code

- `meshpool_harness/mcp_apps.py`: the cards (catalog entries, `bloomberg` local connector, `terminal_connect`).
- `meshpool_harness/marketdata/`: `router.fetch(kind, ticker)` for `fundamentals | estimates | prices | comps |
  transactions` returns a `Result` with a `source` label ("S&P Capital IQ (Meshpool connector), retrieved 2026-12-08")
  or `None`. `last_errors()` says why a vendor was skipped. `status()` feeds diagnostics.
- Order asked: Bloomberg, Capital IQ, FactSet, LSEG, Daloopa, Morningstar, PitchBook, each only for the kinds it answers.
- Agents: connected vendors' tools are in every chat's tool list (they are ordinary connectors); `guidance()` adds the
  rule "query these first, cite by vendor and date, never call a vendor figure 'user provided', fall back honestly" to
  the chat system prompt and the research engine task.
- Valuation: `Registry.licensed()` switches the vendor's paid source on for that user's run only and puts it first for
  historical financials, consensus, market price and shares outstanding. `sources.yaml` keeps them `enabled: false`.

## What is not verified (needs a real account)

1. Vendor tool names and argument schemas. Meshpool reads each server's tool list at run time and picks a tool by
   name (kind words, then per-vendor hints) or a single `search` tool with a natural-language question. Kensho
   documents one `search(query)` tool; the others publish none. MCP vendors therefore return **text evidence**, not
   parsed numbers, until someone with a licence records real responses and adds a parser.
2. Whether each vendor's OAuth accepts Meshpool's dynamic client registration. If not, the card shows the "your own
   client ID" form that already exists for Slack and others. Kensho's docs say access may need S&P approval
   (commercial@kensho.com).
3. Bloomberg field mnemonics (`SALES_REV_TURN`, `BEST_SALES`, `BLOOMBERG_PEERS`, `EV_TO_T12M_EBITDA` ...) and the
   `blpapi` install on Windows/Mac (Bloomberg's index; may need their C++ SDK). A rejected field is returned as a note.
4. The vendors' licence terms for AI use. Many restrict redistribution; Meshpool keeps vendor results in memory for
   15 minutes and never writes them to disk or to its logs, but figures written into a deck or model are the user's
   to clear with their firm.

## What Hamza or a client must supply

- A test seat for each vendor (or a client willing to run `testkit` recordings) to confirm items 1 to 3.
- For Capital IQ: confirmation from S&P / Kensho that the client's firm is enabled for the kFinance MCP.
- For LSEG: the server address from the client's account team.
- A decision on whether bundled decks may show vendor logos (not done).
