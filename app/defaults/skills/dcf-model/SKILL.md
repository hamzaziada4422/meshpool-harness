---
name: dcf-model
description: Build a DCF valuation model in Excel yourself, with live formulas, full line-item historicals from the audited financial statements, a forecast, WACC, terminal value, sensitivities and checks. Use for any DCF, discounted cash flow or valuation model request.
---

# DCF model

You build the workbook yourself. Do not hand the job to another engine.

## 1. Facts

- Call `fetch_financials` for the company first (name, ticker, country). It saves the audited statements as a spread workbook: every printed line, years across, totals as formulas, with its source page. Build the historicals on those lines.
- Then call `research_pack`: guidance, market data and broker targets, each with a source and date.
- Read any file the user attached with `read_document` (or `read_financials` for a scanned or Arabic PDF).
- Search the web only for what is still missing. Every figure you use goes on the Sources tab with its source and date.

## 2. Historicals: every line item

- Five years of audited figures.
- Income statement line by line as reported: each revenue line or segment, each cost of sales component, selling, general and administrative, other income and expense, finance income and cost, share of associates, tax, minorities.
- Balance sheet line by line as reported: each cash, receivable, provision, inventory, prepayment, fixed asset, payable, accrual, borrowing, lease liability, reserve and equity line.
- Start from the `fetch_financials` workbook so every printed line is there. Subtotals and totals are formulas over the lines; never type a total. A check row per statement compares each total with the printed total, and one shows assets minus liabilities and equity. All zero in every year.
- If a source only gives totals for a year, write that on the tab. Never invent a breakdown.

## 3. Forecast and valuation

- Inputs typed once on an Inputs tab (blue font); everything else is a formula. No typed forecast numbers.
- Revenue build from drivers, costs as shares of revenue or drivers, fixed asset roll-forward, working capital days, unlevered free cash flow for five forecast years.
- Debt schedule per year: opening, drawdowns and repayments from the maturity note, closing, interest on average debt feeding the interest line. Never a flat line.
- WACC from CAPM (risk-free rate, equity risk premium, country risk, beta, cost of debt, target weights); a cost of equity the user gives goes into the WACC. Unlevered free cash flow is discounted at the WACC, never at the cost of equity alone.
- Valuation date is today: discount from today, mid-year, counting only the rest of the current year; net debt, minorities and shares from the latest balance sheet. Gordon growth terminal value and an exit multiple, cross-checked; show the terminal value share of enterprise value.
- Enterprise value to equity value bridge (net debt, minorities, associates), value per share against the current price.
- Sensitivity grids as formulas: WACC by terminal growth, WACC by exit multiple.
- Checks tab: balance sheet balances, cash ties, no error cells. All zero.
- Currency and units on every tab.

## 4. Check, then deliver

- Run `recalc_and_read` on the file. Fix every error cell and broken formula it lists; recalculate until clean.
- Read the key outputs back. Terminal growth must sit below WACC; say if the terminal value share is above 75%.
- If the user asked for a PDF or summary, write it with `make_pdf` from the recalculated numbers.
- Reply with the file name, value per share, upside or downside against the price, WACC, terminal growth and the main sources.
