# DCF assumptions and the research behind them: design

Status: phase 1 (research, design, skeleton). Branch `claude/dcf-research-engine`. Written 2026-12-05.

## 1. What this is for

When a user asks meshpool for a DCF, the agent should build the whole model with assumptions a reviewer would accept,
and hand over the research so every number can be traced to where it came from. Today the model is built well but its
forecast inputs are placeholders (section 3). This work makes the assumptions researched, sourced and checked.

It is not a new tool, panel or entry point. The desktop agent keeps calling the tools it already has:

| User asks for | Agent calls (unchanged) | Which calls | New behaviour |
|---|---|---|---|
| A DCF from a scanned or digital report | `dcf_from_scanned` (`meshpool_harness/agent/office_mcp_server.py`) | `engines/sheets/scanned.build_dcf` | `build_dcf` calls `engines.valuation.research_assumptions()` and uses what it finds, under the user's own inputs |
| A full model with a DCF (three statements) | `make_spreadsheet` / the sheets builders | `builder.dcf_block`, `dcf_from_statements` | phase 2: same call, same merge |
| Research the assumptions of a model the user already has | `edit_office_file` on their workbook | `engines.valuation.workbook.write_research_tab` | phase 2: a sourced "Assumption research" tab added to their file, their formulas untouched |

What the user gets back, in every case:

1. The model, with each input cell carrying its source and date in its comment (the workbook already does this for the
   historicals; the researched inputs follow the same pattern).
2. An **Assumption research** tab: one row per assumption (value, method, why, confidence, flags) and one row per piece
   of evidence under it (source, publisher, URL as a link, as-of date, retrieval date, page or series). Missing values
   are shaded grey, values that need a look orange. Built by `write_research_tab`, tested.
3. The tool's reply: a few plain sentences on what was researched, what is missing and what was flagged.

The research lives in its own package, `app/engines/valuation/`, so it can be edited on its own. It depends on nothing
in `engines/forge` or `engines/sheets`; the sheets engine imports it, never the reverse (a test enforces this).

## 2. Package layout (phase 1, in the repo now)

| File | What it holds |
|---|---|
| `sources.yaml` | The source registry, plain data a non-engineer can edit (section 5) |
| `registry.py` | Loads and validates the registry; classifies URLs (trusted, cross-check only, blocked, unlisted); grades every fetched figure for tier, freshness and corroboration |
| `records.py` | Typed records: `SourceRef`, `Figure`, `Flag`, `Assumption`, `AssumptionSet`, `CompanyProfile`. An assumption cannot exist without a reason, and an engine assumption cannot exist without evidence. JSON round trip |
| `inputs.py` | `HistoricalStatements.from_financials(fin)` (duck-typed adapter over `scanned.Financials`) and `history_evidence()`: growth, EBITDA margin, D&A, capex, capex/D&A, trade working capital as a level % of revenue, effective tax, one sourced figure per year |
| `rules.py` | Sanity rules that flag, never change, a value (section 6). Thresholds equal `market_check`'s (tested) |
| `engine.py` | `research_assumptions()` (the one call), `ResearchEngine` (fetch loop over the registry, user values, derivers, rules), `Fetcher` protocol, `DERIVERS` registry, `to_dcf_inputs()` adapter |
| `workbook.py` | The research tab writer |
| `tests/test_valuation_registry.py`, `tests/test_valuation_records.py` | 50+ tests, no network |

Phase 1 ships no fetchers and no derivers, so every assumption comes back MISSING with a reason and `build_dcf` keeps
its current inputs (a test proves the workbook is unchanged). Nothing is ever filled with a placeholder by this layer.

## 3. What is wrong today (from `scanned.build_dcf`)

| Input | Today | Problem |
|---|---|---|
| Revenue growth | 5% every year (`rev_growth`) | Not tied to history, guidance, consensus or the economy; never fades |
| EBITDA margin, D&A, capex, tax | Last historical year only | One year is noise; a bad year becomes the forecast forever |
| Working capital | (NWC1 − NWC0) / (Rev1 − Rev0) | Explodes when revenue barely moves (the denominator goes to zero) and flips sign when revenue falls; the level is the stable quantity |
| Beta | 0.9 placeholder | No peers, no relevering |
| Cost of capital | Dollar placeholders unless `market_check.country_defaults` applies | Country defaults are good yardsticks but not company-specific; cost of debt ignores the company's own borrowing |
| Terminal value | Gordon on the last forecast year | The last year is not a steady state (growth not faded, capex vs D&A not checked) |

## 4. How to set each assumption (best practice, with sources)

Sources, verified 2026-12-05 (URLs in section 8): Damodaran's NYU Stern datasets and papers (ERP 2026 edition, Country
Risk 2026 edition, "Closure in Valuation: Estimating Terminal Value"); Koller, Goedhart and Wessels, *Valuation:
Measuring and Managing the Value of Companies*, 8th edition (McKinsey, Wiley); McKinsey, "Balancing ROIC and growth to
build value" (2006); CFA Institute 2026 curriculum readings "Free Cash Flow Valuation" and "Cost of Capital: Advanced
Topics"; IMF World Economic Outlook, October 2026; central banks, statistics agencies, exchanges and tax authorities
listed in the registry. The books and the CFA readings were not read in full here (paywalled or login); what is
attributed to them is the standard, widely published content of those chapters. The rules below are what phase 2
implements as derivers.

### 4.1 Revenue growth
- Start from history: 3 to 5 year CAGR and each year's growth, in the reporting currency. Where inflation is high
  (Egypt), split nominal growth into price and volume when the report allows, because a devaluation year is not repeatable.
- Near term (years 1 to 2): company guidance from the latest earnings release or investor presentation, then
  consensus if the user gives it. Guidance and consensus are evidence, not truth: record both and the gap.
- Fade: move linearly from the near-term rate to terminal growth by the last explicit year. McKinsey's evidence is that
  revenue growth reverts to the mean fast, much faster than returns on capital, so a high rate held for 5 years needs a
  specific reason. Use a 5 year explicit period by default and 10 years for a company still growing far above the
  economy, so the last year is a steady state.
- Never let the forecast rate in the last year sit more than 2 points above terminal growth (rule `growth_not_faded`).
- Workbook: `dcf_block` already allows a driver's growth to reference another row (`{g}`), so a fading growth row is
  possible without changing the block; `market_check.Params` must take the same per-year path or the reverse DCF and
  its tests break. This is the main phase 2 change to existing code.

### 4.2 Margins
- Anchor: the median EBITDA margin over 3 to 5 years (through a cycle where possible), not the last year.
- Target: move part way toward the peer median or Damodaran's industry margin (Emerging Markets table for MENA names)
  over the explicit period. Margins and returns are more persistent than growth (McKinsey), so convergence is partial
  unless the business has visibly changed (the research dossier's "what changed" list is the evidence).
- Margin expansion needs a driver (operating leverage, mix, pricing, an announced programme). Margins and growth rarely
  rise together; when the forecast has both, flag it.
- Rule: a forecast margin outside the company's own range by more than 2 points is REVIEW, or INFO when it sits inside
  the peer range.

### 4.3 D&A and capex
- D&A as a % of revenue from the multi-year median (or from opening PP&E and useful lives when the notes give them).
- Capex = maintenance + growth. Maintenance is about D&A, and above it under high inflation, because D&A is at
  historical cost. Growth capex follows revenue growth through a sales-to-capital ratio (Damodaran: reinvestment = change
  in revenue / sales-to-capital), from the company's history and Damodaran's industry table.
- Guidance on the capex plan (new capacity, store or bed openings) overrides the ratio for the years it covers.
- Steady state: capex never below D&A in the terminal year for a growing company (rule `capex_below_da`).
- Terminal reinvestment consistent with growth: reinvestment rate = g / RONIC (McKinsey's value driver formula,
  CV = NOPAT × (1 − g / RONIC) / (WACC − g)); RONIC at least WACC, at most the company's sustainable ROIC.

### 4.4 Working capital
- Model the level: trade working capital (receivables + inventory − payables) as a % of revenue, or days (DSO, DIO,
  DPO), from the multi-year median. The cash flow is the change in the level: ΔNWC = nwc% × ΔRevenue (at a constant
  ratio). `history_evidence` already computes the level per year.
- Flag a forecast ratio outside the historical range (rule `nwc_pct_revenue_vs_history`).

### 4.5 Tax
- Near term: the effective cash rate (incentives, losses carried forward), from the statements.
- Terminal value: the statutory (marginal) rate, because incentives expire (Damodaran; McKinsey). The interest tax
  shield in the WACC uses the marginal rate.
- Egypt: 22.5% standard rate (PwC Worldwide Tax Summaries, reviewed 17 Aug 2026). Saudi Arabia: 20% income tax on the
  non-Saudi share and zakat at 2.5% of the zakat base (net worth, not profit) on the Saudi and GCC share (PwC, reviewed
  29 Jul 2026). Zakat is not a tax on profit, so phase 2 models it as its own line or converts it to an equivalent rate
  with the working shown.
- Rule: more than 3 points from statutory is REVIEW (`tax_vs_statutory`, same tolerance as the market check).

### 4.6 Cost of capital (WACC)
- **Currency first.** The discount rate is in the currency of the cash flows. Inflation in the cash flows and in the
  discount rate must match.
- **Risk-free, local currency.** The long local government bond yield, minus the sovereign default spread when the
  sovereign is not Aaa (Damodaran), so country default risk is not counted twice. Egypt: CBE treasury bond auction
  results. Saudi Arabia: NDMC sukuk; SAR is pegged to the dollar, so the US rate plus a small spread is a cross-check.
  When no local yield is reliable: the US Treasury yield carried over with the IMF inflation differential,
  (1 + rf_usd) × (1 + π_local) / (1 + π_us) − 1, which is what `market_check.country_defaults` does today.
- **Equity risk premium.** Damodaran's implied ERP for a mature market (4.23% in January 2026: 4.46% US total less the
  0.23% US country premium after the Aa1 rating). Cross-checks: Kroll's recommended US ERP, the Fernandez survey.
- **Country risk premium.** Damodaran's: the rating-based default spread scaled by the ratio of equity to bond
  volatility (Egypt, Caa1: 6.37% default spread, 9.71% CRP, January 5, 2026 update). Added to the cost of equity, not
  scaled by beta. The exposure-weighted (lambda) variant only with evidence of revenue outside the country.
- **Beta.** Bottom-up: unlever the regression betas of 5 to 10 listed peers (Hamada), take the median, relever at the
  target debt to equity. For MENA companies use Damodaran's Emerging Markets industry table; a company's own regression
  against a thin, concentrated local index is a cross-check only. Rule: an unlevered beta outside 0.3 to 2.5 is REVIEW.
- **Cost of debt.** The company's marginal borrowing rate: loan rates disclosed in the notes, or its bond yield; else the
  local risk-free rate plus the default spread for its actual or synthetic rating (Damodaran's interest coverage
  table), plus the country default spread where local rates do not already carry it. After tax at the marginal rate.
- **Capital structure.** Target weights at market values: the company's stated target, else the peer median
  (Damodaran's industry D/(D+E)). Book weights only when there is no market value, said so.
- A size premium only with a cited source (STANDARD.md V3).

### 4.7 Terminal value
- Gordon growth on a normalised terminal year: growth faded, margin at its sustainable level, capex at least D&A,
  working capital growing with revenue, statutory tax.
- Terminal growth at most long-run nominal GDP growth (IMF WEO real growth and inflation for the fifth year ahead) and
  at most the risk-free rate in the same currency (Damodaran). Rules `tg_above_gdp`, `tg_above_rf`.
- High-inflation currencies: today's local yield (EGP above 20%) carries today's inflation, while IMF long-run inflation
  is much lower. Using today's rate against long-run growth undervalues; using long-run growth with today's cash-flow
  inflation overvalues. Phase 2 uses a discount-rate path that converges to the long-run local rate, or values in
  dollars and converts at expected exchange rates, and says which.
- WACC at least 3 points above terminal growth (rule `wacc_tg_spread`); WACC at or below growth is BLOCK.
- Cross-checks: the implied exit EV/EBITDA against Damodaran's sector multiple (Emerging Markets table for MENA), and the
  terminal value share of EV (above 75% flagged, as the market check does).

### 4.8 Conventions, scenarios and sanity checks
- Mid-year discounting (already on), with a stub period when the valuation date is not a year end.
- Scenarios: base, bull and bear as stacked rows behind one switch (STANDARD.md M12). Each assumption's `low` and `high`
  come from its evidence (history range, peer quartiles, guidance range), not a fixed ± step.
- Against the market: the existing market check (reverse DCF, gap to price and consensus, attribution to inputs) stays
  the final test. The research layer feeds it better inputs; it never moves an input to match the market.

## 5. Source registry (`sources.yaml`)

- 55 sources, each with id, publisher, URL, domains, tier (1 primary, 2 reliable alternate), cadence, access and notes.
- 19 inputs, each with unit, freshness rule (`max_age_days`), primary sources in order, alternates in order, and country
  overrides (EG, SA, AE, US) so Egypt tries CBE and EGX first and Saudi Arabia tries NDMC, Tadawul and ZATCA first.
- `cross_check_only`: aggregators (Trading Economics, Investing.com, MarketScreener, Macrotrends, Statista ...) that
  may corroborate but never set a number; confidence capped at low.
- `blocklist`: Wikipedia and its mirrors, Investopedia and other explainers, forums, Medium and Substack, Seeking Alpha
  contributor pages, document dumps (Scribd, Course Hero) and social media. A figure from these is dropped before use.
- Paid sources (Bloomberg, LSEG, Capital IQ, Kroll Navigator) are listed with `enabled: false`; they need the owner's
  approval before use.
- Confidence: tier 1 starts high, tier 2 medium, unlisted low; stale or undated drops a level; corroboration by an
  independent source within 10% raises one; a source's `max_confidence` caps it (the unofficial Yahoo feed is at most
  medium).
- `registry.validate()` and the tests catch unknown ids, blocked domains listed as trusted, paid sources enabled, and
  bad region codes, so a non-engineer can edit the file safely.

## 6. Flags

Every rule adds a flag to the assumption and never changes the value: INFO (worth knowing), REVIEW (a person looks
before the number goes in a deliverable), BLOCK (cannot be used; `values()` and `to_dcf_inputs()` leave it out).
Registry flags: `blocked_source`, `disabled_source`, `cross_check_only`, `stale`, `undated`, `future_date`,
`url_mismatch`, `source_not_listed_for_input`. Rule flags: `tg_above_gdp`, `tg_above_rf`, `wacc_tg_spread`,
`wacc_below_tg`, `growth_not_faded`, `capex_below_da`, `tax_vs_statutory`, `beta_range`, `*_vs_history`. Flags show on
the research tab and in the tool's reply.

## 7. Phase 2 plan (after the owner's resources)

1. Fetchers, each through `offline.require()`: Treasury and Damodaran (reuse `engines/sheets/market.py`), the
   `market_ref.py` snapshots as the offline fallback, IMF DataMapper, CBE auctions, Tadawul and EGX disclosures, SEC
   XBRL (reuse `spreading.py`), and web pages through `engines/research/library.py` (its tiers and passages), with the
   registry deciding what counts.
2. Derivers for each key in section 4, registered with `@register`.
3. Guidance, capex plans and "what changed" from `engines/research/dossier.py`; unstructured text read with the
   approved model (deepseek v4.1 flash via llm.meshpool.ai), every number required to appear in its passage
   (`engines/research/verify.py` rule R2).
4. Workbook: fading growth and margin rows in `build_dcf` and `dcf_block`, working capital as a level, capex split, and
   `market_check.Params` updated to match; the research tab added to every DCF; input comments carry source and date.
5. The `edit_office_file` path for a user's own model: research the inputs it names and add the research tab.

## 8. Open questions for the owner

1. Which paid data, if any, may be licensed (consensus especially: there is no reliable free consensus for EGX and
   Tadawul names, so today it is only ever given by the user).
2. High-inflation currencies: value in local currency with a converging rate path, or in dollars? (section 4.7)
3. Default explicit period: 5 years, with 10 for high growers?
4. Should a REVIEW flag stop the DCF from being delivered, or only be shown?
5. Any sources to add to or remove from the trusted lists and the blocklist.

## 9. References (verified 2026-12-05)

- Damodaran datasets: https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html (ctryprem, Betas, ratings,
  wacc, margin, capex, wcdata, vebitda, taxrate, histimpl; Emerging Markets betas at pc/datasets/betaemerg.xls).
  Country risk page last updated January 5, 2026.
- Damodaran, "Equity Risk Premiums (ERP): Determinants, Estimates and Implications, The 2026 Edition", SSRN 6361419.
- Damodaran, "Country Risk: Determinants, Measures and Implications, The 2026 Edition", SSRN 7107638.
- Damodaran, "Closure in Valuation: Estimating Terminal Value", https://pages.stern.nyu.edu/~adamodar/pdfiles/papers/termvalue.pdf
- Koller, Goedhart, Wessels, *Valuation*, 8th edition, Wiley, ISBN 9781394279418.
- McKinsey, "Balancing ROIC and growth to build value", https://www.mckinsey.com/capabilities/strategy-and-corporate-finance/our-insights/balancing-roic-and-growth-to-build-value
- CFA Institute 2026 refresher readings: .../refresher-readings/2026/free-cash-flow-valuation and
  .../2026/cost-capital-advanced-topics (cfainstitute.org/insights/professional-learning).
- IMF WEO October 2026, DataMapper API https://www.imf.org/external/datamapper/api/v1/{indicator}/{ISO3}
- CBE auctions https://www.cbe.org.eg/en/auctions/egp-t-bonds; SAMA statistics; US Treasury par yield curve; FRED DGS10.
- SEC EDGAR and XBRL company facts; EGX; Saudi Exchange issuer announcements; CMA; FRA; DFM; ADX.
- PwC Worldwide Tax Summaries, Egypt and Saudi Arabia corporate income tax pages.
