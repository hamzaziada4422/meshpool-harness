# DCF assumptions and the research behind them: design

Status: built (research, assumptions, model, filing locator, tests). Branch `claude/dcf-research-engine`. Updated 2026-12-05.

## 1. What this is for

When a user asks meshpool for a DCF, the agent builds the whole model with assumptions a reviewer would accept, and the
research behind every number is in the workbook so it can be traced. All of it runs on the backend inside the tool the
agent already calls; the user sees the finished model and a short reply.

| User asks for | Agent calls (unchanged tool) | What happens |
|---|---|---|
| A DCF of a company, no file | `dcf_from_scanned` with `company` (and `ticker`, `country`, `industry`, `year`) | `engines/valuation/filings.py` finds the statements: the company's investor relations site first, then the exchange's filed copy (EGX downloads), then reliable alternates; the best annual statements PDF is downloaded into the project and read |
| A DCF from a report the user gave | `dcf_from_scanned` with `path` | the statements are read (OCR or digital) |
| either | `scanned.build_dcf` | `research_assumptions()` sets every input from sourced evidence; banks and insurers are valued by excess returns (`financial.py`); the workbook is built with fading growth, margin and capex paths and an **Assumption research** tab |

What the user gets: the model (Inputs with source and reasoning in each comment), the Assumption research tab (one row
per assumption with value, method, reason, confidence and flags, then one row per piece of evidence with publisher,
URL, as-of date, retrieval date and page; sources that could not be read; the FCFF against excess return cross-check),
the market check and reverse DCF as before, and a reply of a few sentences.

The research lives in `app/engines/valuation/`. It imports nothing from `engines/forge` or `engines/sheets` (a test
enforces it); the sheets engine imports it.

## 2. Package layout

| File | What it holds |
|---|---|
| `sources.yaml` | The source registry, plain data a non-engineer can edit (section 5) |
| `registry.py` | Loads and validates the registry; classifies URLs; grades every figure for tier, freshness, corroboration |
| `records.py` | `SourceRef`, `Figure`, `Flag`, `Assumption`, `AssumptionSet` (with route, unavailable sources, checks) |
| `inputs.py` | Statements adapter over `scanned.Financials` and the per-year history evidence |
| `fetchers.py` | Live: US Treasury curve, CBE fixed-coupon auctions, Damodaran's monthly implied ERP (all through the offline guard, with back-off). Snapshots: Damodaran January 2026, IMF WEO October 2026, the last Treasury yield |
| `data/` | `damodaran.json` (178 countries, the synthetic rating table, 96 Emerging Markets industries; rebuilt by `refresh_damodaran.py`), `imf_weo.json`, `rates.json` |
| `derive.py` | One rule per assumption (section 4), the edge-case router, the yardsticks for the rules |
| `rules.py` | Sanity rules that flag and never change a value |
| `engine.py` | `research_assumptions()`, `ResearchEngine` (fetch loop: a failed source is recorded and the next one tried), `to_dcf_inputs()`, `reference_us_rate()` |
| `filings.py` | The filing locator and downloader |
| `workbook.py` | The Assumption research tab |
| tests | `test_valuation_registry.py`, `test_valuation_records.py`, `test_valuation_engine.py` (the five Build Brief tests, Egypt, the locator, the tool) |

Changes outside the package: `scanned.build_dcf` (researched inputs, growth driver row, ramps, research tab, bank
refusal), `builder.dcf_block` (optional capex ramp), `market_check` (`Params` and the reverse DCF shadow follow the
fading growth and the ramps in closed form; `ev_excess_return` for the reconciliation), and `office_mcp_server`
(`dcf_from_scanned` finds the filing when given only a company).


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

## 6a. Judgement against reference examples (the core; the rules are guard rails)

`review.py` holds every assumption set, and a Python preview of what the model makes of it (WACC, enterprise value,
terminal value share, implied exit multiple, value per share against the price), to reference valuations: the user's
own, added with `refs.add_reference()` and kept on the device under `<meshpool home>/valuation_refs/`, or the
built-in synthetic exemplar (`data/reference_default.md`) when the user has none. The reviewer (the configured model,
deepseek v4.1 flash by default) returns issues per assumption; `rework()` applies a revised value only when it cites
evidence already gathered and stays inside that evidence's range, and turns everything else into a visible flag. The
rules are re-run after each change, for up to two rounds, before the workbook is built. Rounds, scores and revisions
are listed on the Assumption research tab. Switch: `MH_VALUATION_REVIEW=0`.

The OCR path is one reader among others: `HistoricalStatements.from_rows()` takes statements from any reader (XBRL,
a spreadsheet, typed numbers), and `from_financials()` adapts the scanned reader.

Not yet: valuation pages or deck slides built from the model (when they are, each exhibit is paired with its argument
and a figure is stated at most twice on a page, as the deck side requires).

## 6b. Judgement, not templates: the analyst

The user only writes what they need ("value Oriental Weavers for an IC memo"). The agent routes any valuation ask to
`dcf_from_scanned` by itself (`office_intent.valuation_job`, the agent's instructions) and passes the user's words as
the brief (the call's own record of the user's words when the agent passes none). Inside the tool everything runs on
its own: find the filings, read them, research the evidence, decide, review, build.

`analyst.py` is where the forecast is decided: the configured model reads the ask, what the company does (its history
in figures, its model type, the market evidence) and the evidence with the rule-based baseline, and chooses first-year
growth, the margin path, the capex path, working capital and the number of forecast years (5 to 10), each with its
reason. It runs at a moderate temperature: the same evidence can be read differently for a lender's downside and a
buyer's plan. The references (the user's, then the model library's patterns and the benchmark workbook of the type)
are a standard of reasoning, never a template. Guard rails: the discount rate is not the analyst's; capex never ends
below D&A; a margin or working capital far outside history and peers, or growth above twice nominal GDP, needs cited
evidence; a refused choice is kept in the reason as the alternate weighed. Switch: `MH_VALUATION_ANALYST=0`.

## 6c. The model library and the playbook

`data/model_library.yaml` encodes the owner's playbook (`docs/dcf/PLAYBOOK_EGYPT.md`): eleven model types (corporate,
high growth, bank, insurance, REIT, upstream oil and gas, midstream, mining, biotech, project finance, utility) with
their cash flow, rate, terminal value, drivers, sensitivities and best free worked workbooks, and the thirteen patterns
mined from those workbooks. The router names the type for each company; resource, REIT, biotech, project and utility
businesses are flagged with the benchmark model's structure; banks and insurers get the excess return model. The type's benchmark
workbook is downloaded once (through the offline guard), read cell by cell with its formulas, and kept on the device
under `valuation_refs/benchmarks` for the analyst and the reviewer to study. Switch: `MH_VALUATION_BENCHMARKS=0`.

From the playbook, also built: the bridge subtracts non-controlling interests and adds associates and financial
investments (new statement lines, English and Arabic); Egyptian companies carry the employee profit share (at least
10% of distributable profit, booked through equity under EAS) as a combined rate on operating profit, tax + 10% x
(1 - tax); oil and gas exploration and production uses 40.55%; the CBE policy rate is a dated input.

## 7. Built, and what is still open

Decisions taken (owner can change them):
- Risk-free rate, every country (owner's decision, 2026-12-05): today's rate. The latest yield on the longest
  fixed-coupon local government bond less the sovereign default spread (Damodaran), so the country premium added to the
  cost of equity does not count default risk twice. Egypt: CBE fixed-coupon auctions (14-day freshness, weekly
  auctions). UAE: the Ministry of Finance T-Bond and T-Sukuk auction releases on mof.gov.ae or WAM, yield to maturity of
  the longest tranche (45-day freshness, monthly auctions); a press report of the same release that names the ministry
  is rated and corroborates. Saudi Arabia: NDMC's monthly releases give no yields and the exchange refuses automated
  reads, so the riyal rate is today's US 10-year yield through the 3.75 peg (the same for AED, QAR, BHD, OMR and JOD
  when no local yield can be read); the peg's own risk sits in the country premium. Only a floating currency with no
  readable yield falls back to the inflation-differential rate, flagged REVIEW.
- Sources the registry has never seen (`rating.py`): rated by who publishes them (government, central bank, exchange or
  regulator, multilateral, the issuer, university, rating agency or tax adviser, official news agency, press,
  aggregator, user content), whether they name the primary source, whether they are dated and served over https.
  Unlisted sources are capped at medium (the press at low, and only when it names the primary source) until another
  independent source agrees; user content is rejected. Every rating carries its reasons into the research tab.
- Explicit forecast: 5 years; growth fades log-linearly to terminal growth by year 5 (log-linear keeps revenue in
  closed form, so the reverse DCF stays an exact formula).
- Margin: from the 3-year median, one third of the way to the industry margin (all the way when the company is
  loss-making; the median replaces a trough year).
- Banks and insurers (`engines/sheets/financial.py`): equity is book value plus the present value of returns above
  the cost of equity (Damodaran's excess return model). ROE starts at the recent median and keeps half of today's gap
  to the cost of equity in the stable state (within 3 points); the payout moves to the sustainable 1 - g / ROE; the
  industry's levered beta is used as is. The dividend discount value is computed beside it and must agree by clean
  surplus (a Checks row). Each valuation path researches only its own keys.
- Distress: with a synthetic rating of BB or worse (interest coverage), the value per share is also shown weighted by
  Altman's ten-year default rate for that rating (Damodaran, Applied Corporate Finance, table 8.19) against a distress
  sale of assets other than cash at 60% of book, never above the going concern.
- Country risk by where revenue is earned: the premium is the revenue-weighted average of the markets' premiums. The
  split is given (`revenue_mix`) or read from the segment note (`segments.py`): the passages around geographic and
  segment words in the document's text layer and in the pages the statement reader already read (scanned notes
  included) go to the model, and an amount is kept only when its row or sentence is in the document word for word
  with the amount in it; a stated total must also be found, parts above it are rejected (two years mixed) and a
  shortfall is unallocated. Regions ("Europe", "GCC", "North America") take Damodaran's GDP-weighted regional averages
  (ctryprem.xlsx); exports with no destination take the GDP-weighted global average, flagged; a market the data cannot
  place keeps the home premium, flagged.
- Guidance (`guidance.py`): forward-looking sentences with numbers from the statements document and the investor
  presentation the locator finds are read by the model; a figure is kept only when its quote is in the document word
  for word and the number is in the quote. It becomes evidence on the assumption it concerns, never a value by itself.
- Broker targets: searched in the press when no target was given, verified the same way, rated, at most 180 days old;
  reported beside the value as a cross-check and never used in the model (the registry's rule on consensus).
- Flags are shown, never blocking, except BLOCK (WACC at or below growth).

The Build Brief's five tests, in `test_valuation_engine.py` and `test_valuation_sources.py`:
1. Reconciliation: FCFF equals the excess return (EVA) value for flat and ramped paths and any opening capital; for
   banks, the excess return value equals the dividend discount value.
2. Terminal value share: computed and judged (above 75% REVIEW, as the market check does).
3. Spread discipline: WACC (cost of equity for banks) at least 3 points above terminal growth; terminal growth never
   above nominal GDP or the risk-free rate in the cash-flow currency (Egypt, Saudi Arabia, United States).
4. No invented inputs: every assumption has a reason and dated evidence from a registry source, the statements, or a
   derived figure whose inputs are themselves sourced; no blocked URL; no placeholder left where research found a value.
5. Routing: a bank or insurer goes to the excess return model; a loss-making company moves to the industry margin; a
   distressed company is flagged and its value weighted for distress.

Still open:
- Consensus from a licensed source (paid: the owner's decision).
- Saudi riyal government yields, if a readable source appears (the peg route stands in).
- A segment note on a scanned page the statement reader skipped (it reads up to twenty notes pages) is not found.
- The second upload ("DCF Engine Source Spec") arrived as an error file; send it again if it adds sources.

## 8. Open questions for the owner

1. Licensing paid data (consensus above all).
2. Decided: today's rate in every country (UAE from the Ministry of Finance auctions; Saudi Arabia through the peg).
3. Whether a REVIEW flag should stop delivery.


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
