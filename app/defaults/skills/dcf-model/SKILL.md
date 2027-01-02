---
name: dcf-model
description: Build a DCF valuation model in Excel with meshpool's DCF kit (kit/dcf_kit.py), with live formulas, historicals from the audited statements, a driver-based forecast, WACC, terminal value, sensitivities and checks. Use for any DCF, discounted cash flow or valuation model request.
---

# DCF model

You build the workbook with the kit below, never by hand: no build script of your own, no tab-by-tab Python. Change the model through inputs.json and build again. This skill is what a DCF must contain; the kit already does it.

## 0. Build with the kit

`kit/dcf_kit.py` in this skill's folder writes the whole model in seconds: Cover, Summary (football field and weighted triangulation), Inputs (value, source and rationale on every row), Historicals, Revenue build (volume x price per segment), Operating model, WACC, DCF (stub and mid-year discounting, Gordon and exit terminal values cross-checked, bridge on diluted shares), Sensitivity, Reverse DCF, Comps, Precedents, Checks and Sources, every forecast cell a live formula. It passes `check_workbook` and the MD rubric when its inputs are researched.

1. `python dcf_kit.py init "<Company> financials.xlsx" .meshpool/build/inputs.json` reads the history from the `fetch_financials` workbook and sets the drivers from it. Every market input it cannot know is marked with a source starting "TO RESEARCH".
2. `python dcf_kit.py build .meshpool/build/inputs.json "<Company> DCF.xlsx"` at once, so a file exists from the first minutes.
3. Research and fill inputs.json (value, source with date, rationale), then build again. A value you cannot find stays an open point: it is listed in red on the Cover and fails the master check, and the file is still delivered.
4. No statements workbook: `init .meshpool/build/history.json ...` (scratch files go under `.meshpool/build/`, never beside the model) with `{"company", "currency", "unit", "years", "history": {"revenue": [...], ...}}`, or `init - ...` and type the history on Historicals. Never spend hours reading reports by hand.
5. The kit takes up only the lines it knows. History: revenue, cogs, gross_profit, sga, ebitda, da, operating_income, pretax_income, income_tax, net_income, capex, receivables, inventory, payables, cash, total_debt, lease_liab, nci, ppe, one value for each year (EBIT is operating_income, tax is income_tax, debt is total_debt). The other names are the ones `init` writes in inputs.json. Any other line is printed under "NOT USED" with its value and stands on the Cover as an open point: rename it, model it on an extra tab (a pension deficit or a provision belongs in the bridge), or say in the reply that it is left out and what it would change. Never delete it only to clear the list.

The sections below are what the model must hold; the kit already does the mechanics. Add depth (a debt schedule per facility, every printed line) as extra tabs only where it changes the answer.

A turn that asked for a DCF and ends without a model file gets one anyway: meshpool builds it with this kit and lists what is open.

## 1. Facts

- `fetch_financials` first (company, ticker, country). It saves the audited statements as a spread workbook: one Spread tab per report, every printed line, years across, each with its source page. That workbook is the history.
- Then `research_pack`: price, shares, beta, risk-free rate, guidance, broker targets, events, each with a source and date.
- The `fetch_financials` workbook already holds the annual reports, the latest interim (its own Spread tab), the revenue breakdown and a Notes tab (borrowings and maturities, leases, fixed assets): do not read or download those reports again. For a note it does not carry, `read_document` the saved report in the chat folder with only those pages.
- Read any other file the user attached (`read_document`, or `read_financials` for scanned or Arabic PDFs). The debt maturity note, the lease note and the share count come from the latest report.
- Search the web only for what is still missing. Every figure goes on the Sources tab with its source and date.

## 2. Tabs

The kit's tabs (section 0); add Fixed assets or Debt tabs beside them only when the company needs them. Five historical years then five forecast years, in the same columns on every tab. The house look from `excel-model`: white background, black titles, thin lines, sentence case. No em dashes.

## 3. Historicals: every printed line

- The `fetch_financials` workbook is the line-by-line record, every printed line with its source page; the kit's Historicals is built from it. Do not retype it or rebuild it by hand. What follows is what that record holds. Every line of the income statement and the balance sheet as printed, in the printed order and with the printed names: each revenue line, each cost of sales item, selling and distribution, general and administrative, other income and expense, finance income, finance cost, share of associates, tax, minorities; each cash, receivable, inventory, prepayment, fixed asset, right-of-use asset, investment, payable, accrual, provision, borrowing, overdraft, lease liability, deferred and current tax, reserve and equity line.
- Lines are numbers. Every subtotal and total is a formula over its lines. Never type a total.
- Under each statement: a row with the printed total for each year (typed, with the source page) and a check row, your total minus the printed total, zero in every year. A balance check: total assets minus total liabilities and equity, zero in every year.
- A year where the report changed a line (restated or reclassified): use the latest report's figure and note it. A year with only totals: say so on the tab; never invent a breakdown.
- Historical ratios under the statements: growth, gross and EBITDA margin, cost lines as % of revenue, days of receivables, inventory and payables, capex and depreciation as % of revenue or assets, effective tax rate. The forecast inputs start from these.

## 4. Forecast

- Revenue build from drivers (segment or product volume and price, or segment growth) tied to guidance where there is any. When the spread has a Revenue breakdown tab, link the base year segments or products to it and check they add up to reported revenue.
- Margins start where the last full year (or the interim year to date) left them and move to a stated target; no step change in the first forecast year unless an input says why.
- Five full forecast years after the current year's remainder when the user asks for five.
- Each cost line forecast as a share of revenue or from its own driver; depreciation from the fixed asset schedule; tax at the effective or statutory rate on profit before tax.
- Fixed assets: opening net book value, plus capex, less depreciation, less disposals, equals closing; opening equals last year's closing; the first opening links to the last historical year.
- Working capital from days (receivables and inventory on revenue or cost of sales, payables on cost of sales); the change in working capital flows to free cash flow.
- Debt, per year and per facility where the note gives them: opening, plus drawdowns, less repayments from the maturity note, equals closing; interest at a rate input on the average of opening and closing (on the opening balance if a cash sweep would make it circular). Interest feeds the forecast finance cost. Leases the same way or held flat with the reason. Never one flat debt line.
- Unlevered free cash flow: EBIT less tax on EBIT, plus depreciation and amortisation, less capex, less the increase in working capital.

## 5. WACC

- Cost of equity by CAPM: risk-free rate (local currency government bond, or US rate plus inflation differential), beta (from research, or relevered from peers), equity risk premium, country risk premium. A cost of equity the user gives replaces the CAPM result, as an input, and still goes into the WACC.
- After-tax cost of debt from the debt schedule's rate and the tax rate. Target weights from market capitalisation and net debt, or stated targets.
- Free cash flow to the firm is discounted at the WACC. Never at the cost of equity alone.

## 6. Valuation

- Valuation date is today, typed once on Inputs as a date (not TODAY(), which moves the answer every day) and named valuation_date. Every other valuation date (the Cover, the Valuation tab, the PDF) is `=valuation_date` or read from it, never typed again: `check_workbook` fails a workbook whose dates differ.
- First period is the rest of the current financial year: fraction f = (year end minus valuation date) / 365 as a formula. Its cash flow is the full-year figure times f, on its own row ("Free cash flow in the period"), discounted at f/2. Never discount the full year: its earlier months are already in the cash and debt of the balance sheet in the bridge, so they would count twice. Following years at f + 0.5, f + 1.5, and so on (mid-year). A year already reported is not forecast.
- Terminal growth is your judgement, argued and shown with its sensitivity: long-run inflation plus real growth in the model's currency, below the WACC, and consistent with the inflation inside the WACC. `research_pack` gives meshpool's reference for the currency (2.5% for a developed-market currency; for an emerging market in local currency at most 5%, at most long-run nominal GDP growth and at least one point below the discount rate): a benchmark, not a number to copy. Type your rate once on Inputs as `dcf_g` with the reason beside it; the Cover states the rate and why, and if it is more than 1.5 points from the reference, why it differs. The WACC x terminal growth grid is centred on `dcf_g`.
- Terminal value both ways: Gordon growth on the final year's cash flow at `dcf_g`, and an exit EV/EBITDA multiple from peers; show both, the implied multiple of the Gordon value and the implied growth of the exit value. Discount at the end of the final year.
- The terminal year is a steady state: capex close to depreciation grown at the terminal growth, working capital growing with revenue at the terminal growth. Never carry a capex well above depreciation into the terminal value.
- Show the terminal value share of enterprise value; say so on the Cover if it is above 75%.
- Bridge to equity at the latest balance sheet: enterprise value, less borrowings and lease liabilities, plus cash and cash-like investments, less minorities, plus associates at book, equals equity value; divided by shares outstanding net of treasury shares, equals value per share; against the current price, upside or downside.
- Scenarios: base, bull and bear rows on the Valuation tab (labelled "Bull case" and "Bear case"), each a formula over the same cash flows with its own WACC and growth.
- Workbook names on the single answer cells, which `check_workbook` reads: dcf_wacc, dcf_g, dcf_currency (the model currency's code, e.g. EGP), dcf_rf, exit_multiple, dcf_tv_share, dcf_per_share, dcf_per_share_exit, mc_price, revenue_base (the last historical revenue), valuation_date. In openpyxl: `from openpyxl.workbook.defined_name import DefinedName; wb.defined_names["dcf_wacc"] = DefinedName("dcf_wacc", attr_text="WACC!$B$18")`.
- Sensitivity: WACC against terminal growth, and WACC against exit multiple, five by five, each cell a formula over the free cash flow row; the base case in the centre matches the Valuation tab.

## 7. Checks and delivery

- Checks tab: each statement total against the printed total, balance sheet balance, fixed asset roll-forward, debt roll-forward, the first period's cash flow equals the full-year figure times f, the sensitivity centre equals the Valuation result, no error cells. All zero; master check on the Cover.
- `recalc_and_read` until clean; `excel_audit` with no hard-coded numbers in forecast rows.
- `check_workbook` once the model is clean, and fix what it finds (typed numbers in formulas or on calculation tabs, a check that points at empty cells). A finding that a value "could not be read" means a workbook name above is missing: add it. Do not rebuild finished tabs or invent a split (segments, regions) to satisfy it; at most two rounds, then say in the reply what is left and why.
- A value per share more than 50% from the price is not delivered as is: check the share count (bonus issues, par), the units, the signs of capex and working capital, and the implied EV/EBITDA against the market's; then say on the Cover in one line what drives the gap (the discount rate, the growth or the margins).
- Every label on the Cover has its value beside it (company, ticker and exchange, currency and units, the valuation date as `=valuation_date`, base year, forecast years); no label is left blank.
- The Cover's "What drives the answer" is two or three lines written out with their numbers (the rate, the growth, the margins); never a "see" reference or a bare number.
- A Cover answer that comes from another tab is a formula (`=Valuation!B58`), never the text of a reference: a cell that reads `Valuation!$B$58` shows no number, and `check_workbook` fails it.
- Change the model through inputs.json and the kit, and build again; an extra tab goes in its own short script that opens the kit's workbook. One huge hand-written build script breaks the write and hides the error.
- Never change a figure typed from the audited statements to make a check pass. A rounding difference of up to one unit on a printed line is rounding: leave it, and say so on the Checks tab. Never add a plug line (an "adjustment" or "residual") to close a gap.
- Run `check_workbook` and `excel_audit` at most twice each. Then deliver and list in the reply what is still open.
- Read the outputs back and judge them: WACC 8% to 25% for an emerging market, terminal growth below WACC, margins in line with history unless an input says why.
- If the user asked for a PDF or summary, `make_pdf` from the recalculated numbers: value per share, upside, WACC, terminal growth, terminal value share, the football field if there is one, and the key assumptions. A one-page summary is one page: cut words until `make_pdf` reports one page, never deliver a second page. Every table has a real header row ("Measure", "Value"), never an empty one. The title goes in once (the `title` argument or a `#` heading, not both), and the PDF's valuation date is the workbook's.
- Reply with the file name, value per share, upside or downside against the price, WACC, terminal growth, terminal value share and the main sources.
