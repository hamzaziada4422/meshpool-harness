# DCF masterclass: what a banker-grade valuation is, for an analyst with a year or two in the seat

You are the analyst. An MD will read this before a client does. The test is whether every number can be traced, every
assumption defended, and nothing contradicts anything else. Work in this order and check each step before the next.

## 1. Understand the business before the model
- Name the 2-4 things that drive revenue the way the company reports them: subscriptions and net revenue retention for
  software; volume x price for industrials and consumer; capacity x utilisation x price for plants; loans x yield for
  banks (a bank is valued on excess returns, not free cash flow). One growth rate is a plug, not a build.
- Pull 3 fiscal years from the filing (10-K, annual report), each figure with form, period and page. Use the statements
  as reported, state non-GAAP adjustments, and say the units (m or bn) and the fiscal year end.

## 2. Forecast (5-10 years, fading to steady state)
- Revenue by driver; growth fades to the terminal rate in the last year. Margins move from history toward a
  sustainable level you can name (mature peers). D&A from the asset base; capex at least D&A in the terminal year;
  working capital by days or % of revenue anchored on history. Stock-based pay is a real cost: do not add it back.
- Three cases (bull, base, bear) differ in the drivers, not only in the discount rate. Bull > base > bear in value.
- Every forecast cell is a formula off a labelled input. No typed numbers inside formulas.

## 3. Unlevered free cash flow
UFCF = EBIT x (1 - tax) + D&A - capex - change in NWC. Show each line by year, then the check that it adds up.

## 4. Discount rate (WACC)
- Risk-free: the current 10-year government yield, dated. Equity risk premium: a published figure, dated (Damodaran).
- Beta: unlevered from a named peer set or industry table, relevered at the target debt/capital. A developed-market
  company uses developed-market betas. Add a country or size premium only with a reason.
- Cost of debt: the company's own yield or rating spread, after tax. Weights at market values of target structure.
- Show the build in cells: rf + beta x ERP, kd x (1 - t), weights, WACC. State the result against the sector.

## 5. Terminal value
- Gordon growth: g at or below the risk-free rate and nominal GDP; never above the WACC.
- Exit multiple: EV/EBITDA from named peers, dated; the implied growth of that multiple is shown.
- Show both values, the implied multiple of the Gordon value and the implied growth of the exit value, and explain any
  gap. Do not average them into one answer; pick, or show both. Mid-year convention: discount periods 0.5, 1.5, ...,
  and the terminal value discounted consistently with it. Say how much of EV is terminal value (above 75%: say so).

## 6. Bridge to a share price
EV - debt - leases - minorities - preferred + cash and investments = equity value; divide by diluted shares (treasury
method), each line sourced and dated. Compare with the market price and the street target and explain the gap.

## 7. Sensitivities and cross-checks
- Value per share across WACC x terminal growth and WACC x exit multiple; the centre cell equals the base case.
- Cross-check against trading multiples and a reverse DCF (what growth the price implies).

## 8. Presentation
- Every input has a source, a date and a low and high range. Illustrative figures say so.
- Workbook and deck show the same numbers: the deck pulls from the workbook, in the model's currency and units.
- Checks tab: every check TRUE, zero error cells, balance and tie-outs, one place for each number.

## Mistakes MDs send back
Typed-in discount periods; growth that never fades; terminal growth above the risk-free rate; one beta for every
company; Gordon and exit values averaged; scenarios that only change WACC; unlabelled units; a sensitivity table whose
centre differs from the model; text where a formula should be; a deck figure that is not in the workbook.

## How to work
Research first, then build with `dcf_from_scanned` (financials, revenue_build, answers such as beta_unlevered with
beta_source). Ask the MD (`ask_md`) before committing an assumption you cannot source. Fix what a review sends back by
calling the engine again with better inputs. The user's own instructions override this page where they are specific.
