# Sheet-by-sheet content spec: greenfield project or new asset (not a listed company)

Use when the ask is a new project, field, plant or asset with construction before cash flow. Valued on project and equity cash
flows over the asset life, not on a perpetuity. A guide to contents and checks; build freely to it.

## Cover
Sponsor, advisor, date, version, currency and units, the active scenario.

## Drivers (all inputs, with an active-scenario switch)
Macro and jurisdiction (inflation, income tax, operating days); dates (model start and end, exploration or development,
construction, operations start, abandonment); fiscal terms of the jurisdiction (profit splits, royalties, cost-recovery limit,
operator fees, state share); minimum cash balance; DSRA initial balance and reservation period; financing by tranche (allocation,
lending rate and margin, all-in rate, drawdown, grace periods for principal and interest, tenor); scenario tables for production,
price and abandonment cost. Checks: every input sourced and dated; scenario switch drives every sheet.

## Timing and flags
Period flags by quarter or year: model, construction, operations, abandonment, drawdown, repayment, grace. Checks: flags are
mutually consistent; construction ends before operations start.

## Production and revenue
Production curves by scenario and product (volume per day times operating days), price and quality adjustments, marketing fees,
total revenue. Checks: production curve ties to the reserves or capacity stated; price source dated.

## Capex and fixed assets
Costs by phase and type (exploration, appraisal, drilling tangible and intangible, facilities, pipelines, other), phased over
construction; transfers from projects under construction to fixed assets at operations start; depreciation (units of production
or straight line); capitalised interest and fees; abandonment cost provision. Checks: capex total ties to the budget; assets roll
forward; depreciation never exceeds cost.

## Sources and Uses
Uses: project costs by phase, DSRA initial funding, pre-opex, interest during construction, fees and premium. Sources: equity and
debt by tranche, split by the target capital structure. Checks: sources equal uses every period; funding gap shown and zero.

## Debt
Per tranche: opening balance, drawdowns, capitalised interest, repayment (sculpted to cash flow available or annuity), closing
balance, interest, total debt service. Overall debt and a drawdown allocation checker. Checks: balance never negative; allocation
checker zero; repayment finishes by tenor.

## Cash waterfall and DSRA
Operating cash flow, capex, working capital, equity injections, debt drawdowns, cash flow available for debt service, debt
service, DSRA target balance (months of debt service), funding, release for shortfall, release of excess cash, cash after debt
service. Cover ratios by period: DSCR, plus LLCR and PLCR; minimum and average. Checks: DSRA at target when cash allows;
no negative cash; DSCR above the lender covenant, flagged otherwise.

## Financial statements
Income statement (sales, cost of sales, opex, EBITDA, depreciation and amortisation, EBIT, abandonment, interest, EBT, tax, net
income), changes in equity, balance sheet (fixed assets, projects under construction, capitalised expenses, receivables, DSRA,
cash, debt, equity), cash flow. Checks: balance sheet balances every period.

## Returns and valuation
Free cash flow to firm and to equity by period, cumulative, project IRR and equity IRR, NPV at the stated hurdle (and at WACC),
payback; carried-party or partner interests and fees settled before equity; equity value and per-share or per-stake value.
Checks: IRR and NPV reproduce from the cash flow row; discount rate sourced.

## Exit and investor returns (when a stake is sold)
Partial or staged exit: NPV at exit date, stake sold, premium, price, investor NPV at purchase, investor IRR, sponsor's retained
cash flow. Checks: price equals stake times NPV plus premium.

## Scenarios and sensitivities
Production, price, capex, delay and cost overrun cases; sensitivity of equity IRR and NPV to each; break-even price. Checks:
active-scenario result equals the scenario table row.

## Checks
Balance, sources and uses, debt allocation, DSRA, cash, macro and flag checks; one summary cell that is TRUE only when all pass.
