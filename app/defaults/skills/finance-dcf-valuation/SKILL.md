---
name: finance-dcf-valuation
description: Decide whether a DCF fits and build one whose every input is tied to a driver and a source (WACC build-up, driver-based forecast, terminal value, sensitivities). Use for intrinsic valuation, DCF, discounted cash flow, fair value or "what is it worth on fundamentals".
---

# DCF valuation

## Does a DCF fit?

Yes when future cash flows can be tied to observable drivers (contracted backlog, capacity, pricing, unit
economics), even if they are negative today. Say so if near-term free cash flow is negative and value sits in the
terminal period: show the share of value from the terminal value. If cash flows cannot be tied to drivers, rely on
comps and precedents and say why.

## Starting from a workbook, or a standard DCF

If the user attaches a model, map it before anything else (excel_map), follow skill `excel-model-edit`, and carry the company template's look into the output (excel_style, excel_restyle). For a plain DCF or LBO from inputs, excel_build writes a formula-driven workbook (scenario dropdown, CAPM WACC, mid-year and stub, Gordon and exit terminal value, equity bridge, two live sensitivity grids, checks sheet); excel_verify compares it with an independent calculation in every scenario and excel_audit must come back clean. Report which outputs moved when an input changes (excel_whatif).

## Forecast: driver-based, not growth-rate-based

Build the forecast as integrated statements (skill `finance-three-statement-model`): spread the filed history,
forecast the income statement, balance sheet and cash flow from drivers and schedules, and read free cash flow from
them, with base / bull / bear cases behind one switch.

Build revenue from the drivers the business reports or that industry data supports (e.g. for compute
infrastructure: active power (MW) x utilisation x revenue per MW, cross-checked against backlog conversion; for
software: customers x ARPU; for manufacturing: units x price). For each driver give the starting value (sourced), the
path (with the reason: guidance, contracts, industry forecast) and a range.

Then margins (gross, EBITDA) from the company's trend and mature peers; capex as a function of capacity added
(cost per MW from filings or industry data); working capital from history; tax at the statutory rate with any NOLs;
depreciation from the asset base and useful lives in the filings.

Use 5-10 explicit years: long enough to reach a steady state (growth near the terminal rate, margins near mature
peers).

## WACC: build it, cite each piece

- Risk-free: current 10-year government yield (date and source).
- Equity risk premium: a published estimate (e.g. Damodaran's implied ERP, or a bank's published estimate), cited.
- Beta: median of peers' unlevered betas, relevered at the target's target capital structure.
- Cost of debt: yield on the company's traded debt or recent issuance; else interest expense / average debt; after tax.
- Weights: target or peer-median capital structure, not just today's.

## Terminal value

Gordon growth with g at or below long-run nominal growth (state it), cross-checked against an exit multiple from the
comps; show both. Use the mid-year convention.

## Output

EV, equity value (EV - net debt - minorities - preferred) and value per share; the share of EV from the terminal
value; sensitivity tables (WACC x g; WACC x exit multiple; the scenario summary for drivers). Every input lives on
the Inputs tab with its source and rationale (skill `finance-assumption-book`). When the DCF is one of several
methods, choose and weight them with skill `finance-valuation-method-selection`.

## Before you deliver any workbook

Whoever built it (excel_build or your own script), run `excel_audit` on the final file. It recalculates and names every error cell. If it reports FORMULA ERRORS (#NAME?, #REF!, #VALUE!), fix those first: a #NAME? usually means a name the formulas use was never defined. Do not hand over a workbook with errors, and do not spend your last steps polishing before this passes. Then state the base, bull and bear value per share and the current price from the recalculated file.

## Fast path for a new DCF: dcf_build

1. Collect the company's own figures with `research_pack` and `web_research`: current share price and date, diluted shares, latest annual revenue, net working capital, and debt, leases, cash and minorities, each with its source. Put them in `notes` (or a file passed as `facts`).
2. Call `dcf_build` with `company`, `output` and `facts` or `notes`. It writes the inputs, builds the workbook with live formulas and base/bull/bear, recalculates, verifies against an independent calculation and audits. If it says a figure is missing, find that figure first and call it again; it will not invent the company's own numbers.
3. Report the base, bull and bear value per share against the current price from its output.
