# DCF: the MD review rubric

What a managing director checks before a DCF goes to a client, in the order they read it. Items marked (auto) are
checked by `engines/valuation/dcf_md.py` on every DCF workbook (and the deck made from it); the finish gate sends a
failed blocking item back to the model, and the MD reviewer (`engines/review/personas.py`, target "workbook") gets
the result in its digest. Items marked (judgement) are for the reviewer.

Pass bar: no blocking item failed, rubric score at least 8.5 / 10, and the independent MD reviewer at its sign-off
bar (overall 8.0, no dimension below 7, no blocking issue).

## Forecast

| # | Item | Severity |
|---|---|---|
| M1 (auto) | Revenue is built from operating drivers (volume x price, customers x ARPU, capacity x utilisation x price, segments), not one growth rate | blocking |
| M2 (auto) | Every input has a source (document, page, date), a rationale and a low / high range; an illustrative value says so and who would confirm it | blocking |
| M3 (auto) | Margin schedule by year (gross, EBITDA or EBIT margin), anchored on history and mature peers | blocking |
| M4 (auto) | D&A schedule by year, from the asset base and useful lives, or a sourced % of revenue | blocking |
| M5 (auto) | Capex schedule by year (maintenance vs growth where it matters); capex at least D&A in the terminal year | blocking |
| M6 (auto) | Working-capital schedule: the change in NWC by year (days or % of revenue, anchored on history) | blocking |
| M7 (auto) | Unlevered FCF = EBITDA - tax on EBIT - capex - change in NWC, every year a live formula | blocking |
| J1 (judgement) | The forecast reaches a steady state: growth fades to the terminal rate, margins to a sustainable level | major |
| J2 (judgement) | Drivers are the ones the business reports and the decision turns on; the history and the forecast are visibly linked | major |

## Discount rate

| # | Item | Severity |
|---|---|---|
| M8 (auto) | WACC build: risk-free rate, unlevered and relevered beta, equity risk premium, cost of equity (CAPM, plus size or country premium if used), pre-tax and after-tax cost of debt, debt / capital weights | blocking |
| M9 (auto) | Beta and capital structure are sourced: a named peer set or published industry data (Damodaran, Bloomberg), with date | major |
| J3 (judgement) | Risk-free and ERP dated and in the cash-flow currency; cost of debt from the company's yields or rating; target (not today's) capital structure | major |

## Terminal value

| # | Item | Severity |
|---|---|---|
| M10 (auto) | Terminal value by Gordon growth | blocking |
| M11 (auto) | Terminal value by exit multiple (EV / EBITDA from the comps) | blocking |
| M12 (auto) | Cross-check: implied exit multiple of the Gordon value and implied growth of the exit value; a gap over 25% explained | blocking |
| M13 (auto) | Mid-year convention (discount periods 0.5, 1.5, ...); the Gordon value discounted with the final year's factor | blocking |
| M19 (auto) | Sanity: g below WACC and the risk-free rate; terminal value share of EV at most ~85% (or argued); implied multiple within 50% of the exit multiple; WACC 5-16% | major |

## Value

| # | Item | Severity |
|---|---|---|
| M14 (auto) | EV to equity bridge: debt, cash and every other claim (leases, minorities, preferred, pensions, investments) on its own line | blocking |
| M15 (auto) | Value per share on diluted shares (treasury stock method) | blocking |
| M16 (auto) | Sensitivity: value per share by WACC x terminal growth, live | blocking |
| M17 (auto) | Sensitivity: value per share by WACC x exit multiple, live | major |
| M20 (auto) | Base / bull / bear cases behind one switch, on the drivers the answer depends on | major |
| J4 (judgement) | The answer is compared with the market (price, consensus target, trading multiples) and the gap is explained | major |

## Integrity and the deck

| # | Item | Severity |
|---|---|---|
| M18 (auto) | Live formulas: no typed number in a forecast row, no hard-coded constant inside a formula | blocking |
| M21 (auto) | No error cells after recalculation; the Checks tab all OK | blocking |
| M22 (auto) | Every DCF figure in the deck (value per share, WACC, terminal growth, exit multiple, TV share) is the workbook's | blocking |
| J5 (judgement) | The deck shows the DCF the way a banker would: key assumptions with sources, the UFCF build, the WACC build, terminal value by both methods with the cross-check, the bridge to value per share, the sensitivities, and the football field | major |

## How it is used

- In the app: the sheets engine's finish gate (`engines/sheets/engine.py: finish_check`) runs the rubric on every
  workbook with a DCF and returns failed blocking items to the model, which fixes them before it can finish. The MD
  and partner reviewers get the full rubric result in the workbook digest.
- From the command line: `python -m engines.valuation.dcf_md model.xlsx [deck.pptx]` prints the rubric with each
  item's cell.
- Proof runs: `testkit/dcf_md_bench.py` runs the app on several companies, grades each workbook and deck with the
  rubric and an independent MD reviewer, and writes the scores.

## Substance checks (M24-M32)

The mechanical items above ask whether a bridge, a WACC build or a grid exists. An MD asks whether the numbers in them are
right. These items read the workbook's values and reject what an MD rejected on real-app DCFs. Each blocking miss caps the
score at 7.5 less 0.2 for each one, so a model with several cannot average its way to a pass.

- M24 Bridge debt and cash tie to the balance sheet, or the difference carries a written source.
- M25 The diluted share count is sourced (filing, date) or ties to the statements.
- M26 Gordon and exit-multiple terminal values agree within half, or one is chosen and the other rejected in writing.
- M27 The exit multiple is a named peer set with each peer's multiple and a date.
- M28 One dated risk-free rate, the same on Inputs and the research tab.
- M29 The research tab shows a source for every headline assumption.
- M30 The model's own release gate has no BLOCK.
- M31 D&A and capex tie to the historical base; a terminal year set by a solve is a plug and fails.
- M32 A large gap to the market price is decomposed, not left as a review flag.

Any workbook, not only a DCF: every typed input needs a source and no cell may show an error (sheets finish gate).

- M33 spread_filled (blocking): the historical spread carries revenue, operating profit, D&A, capex and working capital for every year.
- M34 market_driven (blocking): revenue growth starts from a sourced market view (market size and growth, consensus, guidance, blended CAGR with weights) or a sourced driver build; history only sanity-checks it. Answers: market_cagr, market_cagr_source, revenue_method, market_triangulation.
- M41 one_date (blocking): every valuation date in the workbook is the one valuation_date cell; a date typed again fails.
- M42 terminal_growth (blocking): terminal growth (dcf_g) is a reasoned judgement below the WACC: the rate and why on the Cover, the WACC x terminal growth grid brackets it, and a rate more than 1.5 points from meshpool's reference for the model currency (engines/valuation/terminal_rule.py: 2.5% in a developed-market currency; in an emerging-market local currency at most 5%, at most long-run nominal GDP growth, at least one point below the discount rate) is flagged for review so the Cover says why.
- M43 text_reference (blocking): no cell holds the text of a cell reference (a Cover cell reading `Valuation!$B$58`) where a formula belongs; tabs that list cell locations (Sources, Checks) are left out.
