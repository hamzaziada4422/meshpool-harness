# Sheet-by-sheet content spec: valuation of a listed company

The sheet list of the DCF playbook (dcf_playbook.md) wins over this page: Cover, Inputs, Hist_IS/BS/CF, Notes, Market, Revenue,
Costs, WC, PPE, Debt, Tax_Equity, IS, BS, CF, WACC, DCF, Bridge, Comps, Precedents, Sens, Checks, Output. Adapt to the company.

A guide to what each sheet holds and the checks that prove it is complete. Build freely to it; the reviewer checks against it.
Names and order may differ; the contents may not.

## Summary (first tab)
Purpose: the answer and why, on one page. Holds: company, ticker, valuation date (today), currency and units; per scenario (base,
bull, bear) EV, equity value, value per share, market price, upside; each method (DCF, trading multiples, precedent transactions)
with its value per share and the weight assigned to it; the weighted value against market price; WACC and terminal growth per
scenario; a four-line projection strip (revenue, EBITDA, net profit, unlevered FCF); the football field; the three drivers that
matter most. Checks: every figure is a link, none typed; weights sum to 100%; the gap to market is explained if above 25%.

## Inputs and assumptions
Purpose: every number the model uses, once. Holds: company overview and share count; macro inputs from a named source (GDP,
inflation, FX); WACC components by scenario; terminal assumptions by scenario; forecast drivers with source, date, low and high;
colour legend (input, formula, cross-sheet). Checks: each input has a source of 30+ characters; no input is held twice with
different values; units stated.

## Historicals and Spread
Purpose: the filed record, normalised. Holds: 3 to 5 years of income statement, balance sheet and cash flow as filed, plus the
latest interim and LTM; one-offs stripped with each adjustment listed; ratios (margins, returns, turnover, leverage, coverage),
growth, CAGR and volatility. Checks: balance sheet balances; totals tie to filed subtotals; no empty core line; the latest actual
year is within about 15 months of today.

## Revenue build
Purpose: where growth comes from. Holds: market size and growth from named sources; industry CAGR; history by segment or
product; drivers by business type (customers x ARPU, population x penetration x ARPU, volume x price, loans x yield, stores x
sales per store); a blended growth rate with weights; revenue by segment by year; top-down vs bottom-up vs consensus triangulation.
Checks: revenue equals its drivers; history only sanity-checks growth; segments sum to total.

## Statements and schedules
Purpose: a forecast that balances. Holds: income statement, balance sheet, cash flow; fixed-asset, debt and working-capital
schedules; method per line (growth, % of revenue, fixed, custom) with rationale. Checks: balance sheet balances every year; cash
ties; interest follows the debt schedule; D&A follows the asset base.

## WACC
Holds: risk-free and equity risk premium with source and date; peer table (levered beta, debt, market cap, D/E), unlevered median,
relevered at target; cost of debt; weights at market value; country premium once, not twice; WACC by scenario. Checks: currency of
rate matches currency of cash flows; terminal growth below WACC and below long-run nominal GDP.

## DCF
Holds: UFCF by year (EBITDA, D&A, EBIT, tax on EBIT, NOPAT, + D&A, - capex, - change in NWC); mid-year discounting from today with
a stub; terminal value by Gordon (or value-driver) and by exit multiple with implied multiple and implied growth; EV; bridge (debt,
leases, minorities, cash, associates) to equity; diluted shares; value per share; SBC treatment. Checks: UFCF lines add up; both
terminal values shown and reconciled; bridge ties to the latest balance sheet; terminal share of EV stated.

## Sensitivities and Reverse DCF
Holds: live 5 x 5 grids (WACC x growth, WACC x exit multiple, revenue growth x margin) with the centre equal to the model value;
reverse DCF: the growth or margin the market price implies. Checks: centre cell equals the base value.

## Multiples and Comps
Holds: peer set with price, market cap, EV, revenue, EBITDA, EV/EBITDA, EV/revenue, P/E; median applied to latest actual EBITDA;
precedent transactions with date, target, multiple; a verdict (over- or undervalued). Checks: peers named and dated; units match.

## Charts, Checks
Charts: football field, revenue and margin trends, scenario values. Checks: every check TRUE, zero error cells, tie-outs.

## Defects to avoid
A valuation date a year old; the same input held twice with different values (debt/equity, terminal growth); the terminal-year
cash flow identical across scenarios; a stated country premium not used in the cost of equity; units that change between tabs.
