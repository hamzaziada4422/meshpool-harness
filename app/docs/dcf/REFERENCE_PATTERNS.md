# Reference patterns for DCF sheets (our own wording)

What a strong model has, sheet by sheet, taken from the structure of worked training models and the Autodesk and listed-company
benchmarks. Patterns only: no figures, names or text of any licensed file are kept here. The DCF engine and the rubric
(MD_RUBRIC.md) are held to these.

**Drivers (inputs).** One switch picks best, base or worst. Each case has a year-by-year row for each driver: sales volume
growth, price increases, inflation, capex, and working capital as days (receivables, inventory, payables). The model reads the
row of the chosen case; no driver is typed inside a formula.

**Operations build.** Volume comes from capacity times utilisation (a check flags volume above capacity). Price is last year's
price grown by a price-increase row linked to inflation. Revenue is volume times price. Costs split into variable per unit
(materials, packaging, freight; grown by inflation, times volume) and fixed (labour, utilities, insurance; grown by inflation).

**Statements and schedules.** Income statement from the build to net income; working capital by days; fixed assets as an opening
balance plus capex less depreciation; debt with interest on the average balance; tax with a current and a deferred part.

**WACC.** A peer table (levered beta, debt, market value of equity, tax rate) gives each peer's unlevered beta; the average is
relevered at the target's own debt-to-equity. Equity risk premium, cost of equity, after-tax cost of debt and weights follow in
a block of their own. Notes say what period the betas cover.

**DCF and outputs.** Dates block: valuation date, first cash flow, first forecast year, days in the first period, and a check that
each date is sane. A terminal growth at or above WACC raises a visible flag. Equity value and EV on two data-table grids: WACC by
terminal growth and WACC by terminal multiple, each for best, base and worst.

**Comps.** Trading table: price, enterprise value, EBITDA (last twelve months), EV/EBITDA (LTM, next year, year after), EBITDA
growth, EPS; average, median, high and low applied to the target's EBITDA. Precedent table: date, acquirer, target, offer
price, premium, payment type, EV, EBITDA, multiple, with the same four statistics. A historical-multiples sheet shows the target's
own range over time.

**Summary and football field.** Low, delta, high and mid for each method (trading comps, precedents, DCF) on one table that
feeds the chart, with the market price as a line.

Where the engine stands against these (8 Dec 2026): scenarios, volume x price, WACC build, both grids, dates, comps and
precedents tabs (when the research supplies peers), football field and weighted triangulation exist. Missing: year-by-year
driver rows per case, capacity x utilisation, cost split into variable and fixed, days-based working capital, a peer beta table,
a historical-multiples sheet.
