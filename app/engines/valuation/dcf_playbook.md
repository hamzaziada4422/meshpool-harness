# DCF and valuation playbook

Dec 8, 2026 · @Hamza

## How to use this playbook

You build a valuation on two tracks at the same time: the Excel model (Phases 0 to 18) gives the number, and the research deck (Phases 19 and 20) explains why the number holds. Inside the model, work the phases in order, because each schedule feeds the next. Tick the master checklist at the end as you go.

The golden rule: every forecast number must trace back to a researched driver (a volume, a price, a capacity, a rate) and a source. If you can't say where a growth rate came from, it is not finished.

&#91;embedded content: valuation workflow · model and deck tracks\]

The operating drivers and schedules feed the three statements; WACC and multiples join at the end, and the deck research runs alongside the model from day one.

Keep one workbook with the sheets below. Every sheet uses the same columns for the same years, so column H is always the same year on every tab.

| Sheet | What it holds | Feeds |
| --- | --- | --- |
| Cover | Company, valuation date, currency, units, version log | Nothing |
| Inputs | Every hardcoded forecast driver and the scenario switch | All calculation sheets |
| Hist\_IS, Hist\_BS, Hist\_CF | Historicals spread as reported, with page references | Normalization, ratios |
| Notes | Segment data, PP&E roll-forward, debt, leases, tax, FTEs | Schedules |
| Market | Market size, volumes, prices, macro (GDP, CPI, FX, rates) | Revenue, Costs, FX |
| Revenue | Driver build per segment | IS |
| Costs | COGS and opex builds, FTE build | IS |
| WC | Working capital days | BS, CF |
| PPE | Capex, depreciation waterfall, capacity | BS, CF, IS, Revenue |
| Debt | Tranches, rates, interest, revolver | IS, BS, CF |
| Tax\_Equity | Tax, dividends, minorities, share count | IS, BS, CF |
| IS, BS, CF | Integrated three statements | FCF |
| WACC | CAPM, beta relevering, cost of debt, WACC schedule | DCF |
| DCF | Unlevered FCF, discounting, terminal value | Bridge |
| Bridge | EV to equity value to value per share | Output |
| Comps, Precedents | Trading and transaction multiples | Output |
| Sens | Data tables and scenarios | Output |
| Checks | Balance, cash, debt and roll-forward checks | Every sheet header |
| Output | Summary, football field, figures linked into the deck | Deck |

## Phase 0: Model architecture

Set the structure before you type a single number. Fixing structure later costs ten times more.

1. Timeline. Use 5 historical years (3 at minimum) and 5 forecast years. Use 10 forecast years when the company is not yet at steady state: a capacity ramp, high growth, a high-inflation currency, or a deleveraging plan.
2. Header rows on every sheet: fiscal year label, period end date, historical or forecast flag (1/0), year counter, period fraction (for a stub year), and mid-year discount period.
3. Units. Pick one unit for the whole model (for example EGP mn) and print it under each sheet title. Show per-unit data (prices, costs per ton) in their own units and label them.
4. Color code. Blue font for hardcoded inputs, black for formulas, green for links to other sheets, red for flags and external links. Shade input cells light yellow.
5. Sign convention. Pick one and write it on the Cover. A common choice: costs negative on the IS, cash outflows negative on the CF.
6. Formula rules. One formula per row, copied across all forecast columns. No hardcodes inside formulas. No merged cells. Prefer INDEX/MATCH over OFFSET and INDIRECT; XLOOKUP does as well when this computer calculates it and the person's Excel is new enough.
7. Scenario switch. One cell on Inputs selects Base, Upside, or Downside. Each scenario driver row uses CHOOSE or INDEX on that cell.
8. Circularity switch. Interest on average debt balances creates a circular reference. Add a toggle: interest = IF(switch = 1, average balance x rate, opening balance x rate). Turn on iterative calculation (100 iterations, 0.001 max change) and set the switch to 0 if the model breaks.
9. Checks sheet. Balance sheet balances, CF cash equals BS cash, debt ties, retained earnings roll. Sum all checks into one cell and show it at the top of every sheet.
10. Version control. Save as Company\_DCF\_YYYYMMDD\_v01 and log every change on the Cover.

## Phase 1: Company and industry research

Understand how the company makes money before you open Excel. The output of this phase is a 2 to 3 page research memo and a list of the drivers you will model.

1. Collect the documents:
   - The last 5 annual reports with audited financial statements and all notes.
   - The latest quarterly or half-year interims.
   - The IPO prospectus or bond offering circular. This is the richest source for history, capacity, customers, and risk factors.
   - Investor presentations, earnings call transcripts, and board of directors reports.
   - Exchange disclosures (EGX, Tadawul, ADX, DFM, Boursa Kuwait, QSE) for material events.
   - Credit rating reports from Moody's, S&P, or Fitch, if rated.
   - Sustainability reports. They often list factories, FTEs, energy use, and production volumes.
2. Draw a one-page business map: segments, products, customers, geographies, channels, and the revenue model (volume x price, subscription, project, commission).
3. Map the cost structure: what is variable, what is fixed, which inputs matter most, and which are imported.
4. Map the asset base: number of factories or sites, installed capacity, utilization, age of assets, and expansion projects.
5. Map the funding: debt facilities, currencies, maturities, shareholders, and dividend policy.
6. Study the industry: market size and growth, concentration, pricing mechanism (free, regulated, cost-plus), key commodity inputs, regulation, and where we are in the cycle.
7. List 5 to 10 competitors with market share, capacity, pricing, and margins. These become your comps.
8. Pull the macro picture: GDP, inflation, FX, policy rate, plus the sector series that drives demand (for example cement consumption, housing starts, car sales, electricity demand).
9. Record management guidance and broker consensus for revenue, EBITDA, capex, and dividends.
10. Write 5 to 7 investment questions the model must answer. For example: Can they pass cost inflation to customers? Will the new line ramp on time? Will they refinance or repay the 2028 bond? Each question becomes a driver or a scenario.

## Phase 2: Spreading the historicals

Spreading means copying every line of the financial statements into your template so the totals match the audited report to the last unit. Accuracy here decides whether everything after it is right.

1. Spread as reported first. Copy each statement line by line and add a source column with the annual report page number.
2. Use restated figures. Each annual report restates the prior year. Take the most recent version of every year and note any restatement.
3. Map each line to the standard template:
   - Income statement: revenue by segment; COGS split into materials, energy, labor, overhead, and D&A in COGS; gross profit; selling and distribution; G\&A; other operating items; EBITDA; D\&A; EBIT; finance income; finance cost; FX gains and losses; share of associates; PBT; tax; net income; minorities; net income to parent.
   - Balance sheet: cash; short-term investments; receivables; inventory (raw materials, WIP, finished goods); prepayments; PP\&E; CWIP; right-of-use assets; intangibles; goodwill; associates; deferred tax; payables; accruals; customer advances; short-term debt; current portion of long-term debt; lease liabilities; tax payable; dividends payable; long-term debt; provisions; end-of-service benefits; share capital; reserves; retained earnings; non-controlling interest.
   - Cash flow statement: CFO (indirect), CFI, CFF, as reported.
4. Mine the notes. Pull segment revenue and profit, volumes and prices, the PP&E roll-forward (opening, additions, CWIP transfers, disposals, depreciation, closing), each debt facility (lender, currency, rate, margin, maturity, covenants, security), leases, the provisions roll, the tax reconciliation, related parties, the IFRS 7 FX and interest rate sensitivity, headcount and staff cost, capex commitments, contingent liabilities, and subsequent events.
5. Normalize. Strip out one-offs: impairments, disposal gains, restructuring, litigation, FX revaluation gains and losses, and IAS 29 monetary gains. Build reported EBITDA, then a bridge to adjusted EBITDA.
6. Pick an IFRS 16 treatment and keep it everywhere. If EBITDA is post-IFRS 16, lease liabilities count as debt in the bridge and in the comps EV. If pre-IFRS 16, deduct rent from EBITDA and leave leases out of net debt.
7. Rebuild the cash flow from balance sheet changes if the reported CF is poor. Every BS movement must show up once in the CF.
8. Build LTM figures from interims if the valuation date falls mid-year: LTM = FY + YTD current - YTD prior.
9. Calculate historical ratios: growth, margins, DSO, DIO, DPO, capex to sales, D&A to gross PP&E, effective tax rate, ROIC, net debt to EBITDA, and interest cover. These ratios are your forecast anchors.
10. Check: BS balances, CF cash equals BS cash, subtotals equal the reported subtotals.

## Phase 3: Revenue build

Revenue is built per segment from its physical drivers, never as one growth rate on the total. Pick the method that matches how the business actually earns money.

| Business type | Build | Example drivers |
| --- | --- | --- |
| Manufacturing, commodities | Capacity x utilization x price | Tons, utilization %, price per ton |
| Hospitals, hotels, airlines | Units x occupancy x yield | Beds, occupancy, revenue per patient day |
| Telecom, SaaS, banks (fees) | Customers x ARPU | Subscribers, churn, ARPU |
| Retail, restaurants | Stores x sales per store, or like-for-like growth plus new stores | Store count, sqm, sales per sqm |
| Contractors | Backlog x burn rate plus new awards | Backlog, book-to-bill |
| Thin company data | Market size x market share | TAM, share |

Steps for each segment:

1. Rebuild the history with your chosen drivers and make sure volume x price reproduces reported revenue. If it doesn't tie, the driver is wrong.
2. Size the market: total market volume and value, historical growth, and its drivers (population, GDP per capita, urbanization, penetration, regulation, government spending).
3. Forecast market growth. Use industry association data, government statistics, and specialist reports. Cross-check against GDP and population growth.
4. Forecast share. Look at competitor capacity additions, new entrants, pricing behavior, and the company's own expansion. Check that implied share stays plausible every year.
5. Forecast volume and cap it at capacity: volume can't exceed capacity x maximum utilization (usually 85 to 95%). Add new capacity from the capex plan with a ramp-up (for example 50%, 80%, then 90% of nameplate).
6. Forecast price. Link it to CPI with a pass-through factor, to the commodity price with a lag, to the regulated tariff path, or to the USD price at forecast FX for export goods.
7. Model mix if margins differ by product or by export versus domestic.
8. Sanity-check the result: revenue CAGR against market CAGR, implied share, revenue per FTE, asset turnover, management guidance, and consensus. Explain every gap.
9. Flex volume and price separately in scenarios. They have different risks.

A typical row layout for one segment: installed capacity, utilization %, production, sales volume, average realized price, revenue, growth %, implied market share.

## Phase 4: COGS and gross margin

Build COGS bottom-up from unit costs and volumes, the same way you built revenue. A COGS % of revenue assumption hides the margin story the valuation depends on.

1. Split historical COGS into its parts from the notes: raw materials, packaging, energy (electricity, gas, fuel), direct labor, manufacturing overhead, freight, royalties, and D&A in COGS.
2. Tag each part as variable or fixed. Variable cost = unit cost x volume. Fixed cost grows with inflation and steps up when new capacity comes online.
3. Raw materials. Model consumption per unit of output (for example tons of input per ton of product) x input price. Get input price paths from the World Bank commodity outlook, the IMF commodity price forecasts, futures curves, or supplier contracts. Convert imported inputs at forecast FX.
4. Energy. Use the regulator's published tariffs and any announced subsidy reform. Energy is often the biggest swing factor in MENA industrials, so give it its own scenario.
5. Direct labor. Take it from the FTE build in Phase 5 (production FTEs x cost per FTE).
6. Overhead. Hold it fixed in real terms and grow it with CPI.
7. D&A in COGS. Pull it from the PP&E schedule, not from a % of revenue. Keep EBITDA clean of D&A.
8. Pass-through. Decide how fast the company passes cost increases into price (immediately, with a lag of one or two quarters, or not at all). This is usually the key margin assumption.
9. Check gross margin against history, peers, and the cycle. Show the margin bridge: price effect, volume effect, input cost effect, FX effect, and operating leverage.
10. COGS drives inventory days, so confirm the link into the WC sheet.

## Phase 5: Operating costs and the FTE build

Split operating costs into what moves with sales and what moves with headcount and inflation. Staff cost is usually the largest fixed cost, so build it from FTEs.

1. Selling and distribution. Variable part (commissions, outbound freight, export fees) as % of revenue or per unit shipped. Fixed part (marketing budget, sales offices) grows with CPI.
2. G&A. Mostly fixed: staff, rent, IT, professional fees, insurance. Grow with CPI and step up with major expansions.
3. FTE build, by function (production, sales, admin):
   - Get headcount from the annual report, sustainability report, prospectus, or LinkedIn company page.
   - Drive production FTEs from capacity (FTEs per line or per site) and other FTEs from revenue or store count.
   - Cost per FTE = historical staff cost / average FTEs. Grow it at CPI plus a real wage increase, and reflect announced minimum wage changes.
   - Add social insurance and end-of-service benefits (IAS 19 in the GCC).
4. Employee profit share. Egyptian companies often book it as a profit appropriation in equity, not an expense. Treat it as a cost in the valuation because it is a real cash outflow to employees.
5. Board remuneration and management fees to related parties. Treat as costs.
6. Share-based compensation. Treat as a real cost; don't add it back to FCF.
7. Other operating income. Forecast only recurring items (scrap sales, rental income). Drop one-off gains.
8. Check opex as % of revenue against history and peers, revenue per FTE, and staff cost per FTE against market salary data.

## Phase 6: FX for exporters and importers

FX must be consistent across cash flows, inflation, and the discount rate. Mixing a USD discount rate with local-currency cash flows, or the reverse, is the most common error in emerging-market DCFs.

1. Identify the functional and presentation currency from the accounting policies note.
2. Build an exposure matrix: % of revenue, COGS, opex, capex, debt, and cash in each currency (local, USD, EUR). Use the IFRS 7 sensitivity note and segment data by geography.
3. Forecast FX:
   - Pegged currencies (SAR, AED, QAR, BHD, OMR): hold the peg. Treat a de-peg as a stress scenario only.
   - Floating currencies (EGP, for example): use interest rate parity, inflation differentials, or bank consensus, and add a devaluation scenario.

```latex
F_t = S_0 \times \left( \frac{1 + i_{local}}{1 + i_{USD}} \right)^t
```

```latex
F_t = F_{t-1} \times \frac{1 + \pi_{local,t}}{1 + \pi_{USD,t}}
```

4. Exporters. Model export volume and USD price, then translate at forecast FX. Include export incentive programs only if they are funded and paid on time. Note the hedging policy and any natural hedge from USD costs.
5. Importers. Convert USD input prices at forecast FX, and add any lag between devaluation and price pass-through.
6. Foreign currency debt. Revalue the closing balance at forecast FX every year. The FX loss hits the IS but is non-cash, so add it back in the CF.
7. Pick the valuation currency and stay in it:
   - Local currency DCF: local nominal cash flows, local risk-free rate, local inflation in terminal growth.
   - USD DCF: convert cash flows at forecast FX and discount at a USD WACC.
   - With consistent inputs, both give the same answer. Run both as a check when FX risk is high.
8. Hyperinflation. Check whether IAS 29 applies before you spread. As of June 2026, PwC lists Egypt as not hyperinflationary but under review for 2026 and 2027 ([PwC](https://www.pwc.ch/en/insights/accounting/hyper-inflationary-economies-june-2026.html)). If the history is restated under IAS 29, normalize it before you use it as a base.

## Phase 7: Working capital schedule

Forecast each working capital line with a days or % driver tied to the income statement line that creates it.

| Line | Driver | Formula |
| --- | --- | --- |
| Trade receivables | DSO | Revenue x DSO / 365 |
| Inventory | DIO | COGS x DIO / 365 (split RM, WIP, FG if material) |
| Trade payables | DPO | COGS or purchases x DPO / 365 |
| Prepayments, other receivables | % of revenue | Revenue x % |
| Accruals, other payables | % of opex | Opex x % |
| Customer advances | % of revenue | Revenue x % (large for contractors and developers) |

1. Calculate historical days on year-end balances (or average balances, but stay consistent).
2. Forecast days at the historical average, or trend them toward a target you can justify (a new ERP system, a change in credit terms, peer median).
3. Keep these out of operating working capital: cash, debt, dividends payable, tax payable, and non-trade related party balances. They belong to other schedules.
4. Change in NWC = NWC this year - NWC last year. An increase is a cash outflow.
5. Check the cash conversion cycle (DSO + DIO - DPO) and NWC as % of revenue against history and peers.
6. For a seasonal business, use a quarterly model or an average-balance adjustment. Year-end balances can understate the real funding need.

## Phase 8: Fixed asset schedule

Build a full PP&E roll-forward by asset class, with depreciation split between existing assets and each year's new capex. This schedule sets capex, D&A, and capacity at once.

1. Spread the historical roll-forward from the PP&E note for each class (land, buildings, machinery, vehicles, IT, CWIP): opening gross cost, additions, CWIP transfers, disposals, closing gross cost; opening accumulated depreciation, charge, disposals, closing; net book value.
2. Take useful lives from the accounting policies note (for example buildings 20 to 50 years, machinery 10 to 25, vehicles 5, IT 3 to 5). Land is not depreciated.
3. Split forecast capex into two parts:
   - Maintenance capex: what keeps existing capacity running. Anchor it at historical depreciation grown with inflation, or a % of gross PP&E, or a cost per unit of capacity.
   - Expansion capex: each named project from guidance (a new line, new stores, a new plant), with its budget, spend timing, completion date, and added capacity.
4. Hold expansion spend in CWIP until completion, then transfer it into the right asset class. Link the completion date to the capacity row on the Revenue sheet.
5. Depreciate existing assets: net book value of each class / remaining useful life, until fully depreciated.
6. Depreciate new capex with a waterfall: one row per capex year, each depreciated over its useful life from the year it enters service. Use a half-year convention in the first year if additions are spread through the year.
7. Total D&A = existing asset run-off + sum of the waterfall rows + intangible amortization + right-of-use depreciation (if post-IFRS 16).
8. Check: capex / D&A (should move toward roughly 1.0x to 1.3x by the terminal year, higher with growth and inflation); net PP&E / revenue (asset turnover); D&A / opening gross PP&E against the implied average life.

Waterfall layout: rows = capex vintage (2026, 2027, 2028...), columns = forecast years, each cell = IF(year >= vintage, capex of vintage / useful life, 0), capped so total depreciation never exceeds the vintage cost.

## Phase 9: Debt schedule

Model each debt facility separately, with its own rate, currency, and repayment profile. Then decide, from evidence, whether the company repays, refinances, or keeps borrowing.

1. Spread each tranche from the borrowings note: lender, currency, principal, fixed or floating, base rate, margin, maturity, amortization schedule, covenants (net debt / EBITDA, DSCR, interest cover), and security.
2. Forecast the base rate for floating debt:
   - USD (SOFR): use the forward curve from Chatham Financial (free Excel download), CME FedWatch, or Bloomberg FWCV. Treat the forward curve as the market's priced path, not a prediction, and shock it up and down in scenarios ([Chatham](https://www.chathamfinancial.com/insights/what-is-a-forward-curve)).
   - EUR (EURIBOR) and GBP (SONIA): same sources.
   - GCC pegs (SAIBOR, EIBOR, QIBOR): these track US rates plus a local spread. Take the SOFR forward path and add the historical average spread.
   - EGP: use the central bank policy rate path from economist consensus and the T-bill and bond yield curve. Expect large moves and run scenarios.
3. Interest rate = base rate + contractual margin. Fixed-rate debt keeps its coupon. New borrowing uses today's market rate for the company's credit quality, not the old coupon.
4. Decide the debt path. Use this evidence, in this order:

| Evidence | Points to |
| --- | --- |
| Contractual amortization | Mandatory repayment, always modeled |
| Stated target leverage or rating target | Hold net debt / EBITDA at the target |
| History of rolling facilities at maturity | Refinance at maturity |
| Large capex plan above CFO | New drawdowns |
| Covenant headroom is tight | Repay or equity raise |
| High dividend payout policy | Less repayment |
| Management guidance on deleveraging | Cash sweep |

5. Add a revolver to keep a minimum cash balance. Draw = MAX(0, minimum cash - cash before revolver). Repay = MIN(revolver balance, MAX(0, cash before revolver - minimum cash)).
6. Add an optional cash sweep: excess cash above the minimum repays the most expensive debt first.
7. Interest expense on average balances, with the circularity switch from Phase 0. Interest income on average cash at the deposit rate.
8. Capitalize interest on CWIP during construction if the company does so (IAS 23), then depreciate it with the asset.
9. Amortize arrangement fees over the life of the facility.
10. Check: implied rate (interest / average debt) against the forecast rate, covenant tests every year, and DSCR. Flag any year that breaks a covenant.

## Phase 10: Tax, leases, provisions, and equity

These smaller schedules close the gaps between the operating forecast and the three statements.

1. Tax:
   - Start from the statutory rate and the tax reconciliation note. Typical regional regimes: Egypt corporate tax 22.5%; UAE corporate tax 9% plus the 15% domestic minimum top-up for large multinationals; Saudi Arabia 20% income tax on the foreign-owned share and 2.5% zakat on the zakat base for the Saudi and GCC-owned share. Confirm current rates on [PwC Worldwide Tax Summaries](https://taxsummaries.pwc.com/) before you use them.
   - Model tax losses carried forward with their expiry, tax holidays, and free zone regimes.
   - Separate book tax from cash tax when deferred taxes are large.
2. Leases (IFRS 16). Keep the treatment you chose in Phase 2. Post-IFRS 16: forecast ROU assets, lease liabilities, depreciation, and interest; lease principal goes in CFF. Pre-IFRS 16: put rent in opex and leave leases out.
3. Provisions and end-of-service benefits. Roll them forward (opening + charge - payments). The charge is in opex; the payments are cash.
4. Dividends. Use the stated payout policy or the historical payout ratio on net income to parent. Respect legal reserve rules under the local companies law and restrictions in loan covenants.
5. Share capital. Model buybacks, rights issues, and bonus shares if announced.
6. Non-controlling interest. NCI share of net income, less dividends paid to minorities.
7. Associates and JVs. Share of profit on the IS, dividends received in CFI, carrying value on the BS.
8. Share count. Basic shares, plus dilution from options and convertibles with the treasury stock method.

## Phase 11: Integrating the three statements

The income statement and balance sheet are filled from the schedules. The cash flow statement is built from them, and cash is the only line that comes back from the CF into the BS.

1. Income statement: revenue (Revenue sheet) - COGS and opex (Costs) = EBITDA; - D&A (PPE) = EBIT; - net interest (Debt) +/- FX and associates = PBT; - tax = net income; - NCI = net income to parent.
2. Balance sheet: every line links to its schedule. Working capital from WC, PP&E from PPE, debt from Debt, equity from Tax\_Equity. Cash links to the ending cash on the CF. Never balance the BS with a plug.
3. Cash flow from operations (indirect): net income + D&A + non-cash items (impairment, unrealized FX losses, provisions charge, SBC if added back consistently) - increase in NWC - provision payments.
4. Cash flow from investing: - capex - acquisitions - investments + disposal proceeds + dividends from associates.
5. Cash flow from financing: + drawdowns - repayments + revolver draws - revolver repayments - lease principal - dividends - NCI dividends - buybacks + equity raised.
6. Ending cash = opening cash + CFO + CFI + CFF. Link it to the BS.
7. Retained earnings = opening + net income to parent - dividends - transfers to reserves.
8. When the BS doesn't balance:
   - Check the first forecast year first.
   - A constant difference across years points to an opening balance problem.
   - A growing difference points to a flow that is missing from the CF or entered with the wrong sign.
   - Walk every BS line: its change must appear exactly once in the CF, with the opposite sign for assets.

## Phase 12: Free cash flow and terminal value

Unlevered free cash flow is the cash the operations generate for all capital providers, before any financing flows. Tax it on EBIT, not on PBT, because the interest tax shield already sits inside WACC.

```latex
UFCF = EBIT \times (1 - t) + D\&A - Capex - \Delta NWC
```

1. Use operating tax: EBIT x the marginal tax rate (adjusted for zakat, holidays, and losses where relevant).
2. Leases: post-IFRS 16, UFCF excludes lease payments and lease liabilities go in the bridge. Pre-IFRS 16, rent stays in EBITDA and nothing goes in the bridge.
3. Valuation date and stub. If the valuation date is mid-year, value only the cash flow after that date for the first year (multiply by the remaining year fraction).
4. Mid-year convention. Cash arrives through the year, so discount each year from its midpoint:

```latex
DF_t = \frac{1}{(1 + WACC)^{t - 0.5}}
```

5. Run the explicit forecast until the business reaches steady state: stable growth, stable margins, and ROIC close to its long-run level.
6. Normalize the terminal year: mid-cycle margins, capex consistent with growth (above D&A when growth and inflation are positive), and NWC growing with revenue.
7. Gordon growth terminal value. Growth must not exceed long-run nominal GDP growth in the valuation currency. A local currency with higher inflation supports a higher nominal growth rate, but only if WACC uses the same inflation.

```latex
TV_N = \frac{UFCF_{N+1}}{WACC - g}
```

8. Use the value driver formula to keep reinvestment consistent with growth. RONIC is the return on new invested capital; setting RONIC = WACC means growth creates no value.

```latex
TV_N = \frac{NOPAT_{N+1} \times \left(1 - \frac{g}{RONIC}\right)}{WACC - g}
```

9. Exit multiple terminal value (only when the user asks for it; by default the value is the present value of the free cash flow, Gordon growth terminal value): TV = EBITDA in year N x a peer EV / EBITDA multiple. Discount it at full year N, since it represents a sale at a point in time. With the mid-year convention, discount the Gordon value at N - 0.5.
10. Sanity-check the Gordon value: its implied EV / EBITDA against the sector. When an exit multiple was asked for, also show the implied growth rate of the exit-multiple value.
11. Check the terminal value share of EV. 60 to 80% is common. Above 85%, the forecast period is probably too short or the near-term years too thin.

## Phase 13: WACC build

WACC is built input by input, each in the same currency as the cash flows, and weighted at a target capital structure. Keep a historical WACC series next to the forward one so you can compare it with ROIC.

```latex
WACC = \frac{E}{D+E} \times K_e + \frac{D}{D+E} \times K_d \times (1 - t)
```

```latex
K_e = R_f + \beta_L \times ERP + \lambda \times CRP
```

1. Risk-free rate:
   - USD: the spot 10-year or 20-year US Treasury yield. Kroll pairs its 5.0% US ERP with the higher of the spot 20-year Treasury yield or a 3.5% normalized rate, reaffirmed September 2026 ([Kroll](https://www.kroll.com/en/publications/valuation/kroll-assesses-effect-us-monetary-fiscal-policies)).
   - Local currency: the local 10-year government bond yield minus the sovereign default spread, or the USD rate grossed up for the inflation differential: (1 + Rf USD) x (1 + local inflation) / (1 + US inflation) - 1.
2. Equity risk premium. Use one consistent source: Damodaran's implied ERP (updated monthly) or Kroll's recommended ERP.
3. Country risk premium. Damodaran's country table (rating-based default spread scaled by relative equity volatility, or CDS-based) is updated in January and July ([Damodaran](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ctryprem.html)). Apply it fully (lambda = 1) or by exposure (lambda = share of revenue from that country relative to the average company there). For exporters, weight CRP by where revenue and assets sit.
4. Beta. Prefer a bottom-up beta over the company's own regression, especially for thinly traded MENA stocks:
   - Collect 5 to 15 peers' levered betas (2 years weekly or 5 years monthly against a broad index).
   - Unlever each one, take the median, and relever at the target D/E.
   - Cross-check with Damodaran's industry betas for emerging markets.

```latex
\beta_U = \frac{\beta_L}{1 + (1 - t)\frac{D}{E}} \qquad \beta_L = \beta_U \times \left(1 + (1 - t)\frac{D}{E}\right)
```

5. Size and specific risk premia. Add a size premium only for small companies, from Kroll data. Use a company-specific premium rarely, and write down why.
6. Cost of debt (pre-tax). Use today's marginal borrowing cost, not historical interest / average debt. Sources, in order: yield on the company's traded bonds; Rf + spread for its actual rating; Rf + spread for a synthetic rating from interest cover (Damodaran's ratings table); its latest facility rate (base rate + margin). Tax-effect it at the marginal rate.
7. Weights. Use the target structure at market values: management's stated target, the peer median D / (D + E), or the current structure if stable. Equity at market cap; debt at book as a proxy for market.
8. Historical WACC schedule. Compute WACC for each historical year with that year's Rf, ERP, CRP, and actual D/E. Compare it with each year's ROIC: ROIC above WACC means the company created value.
9. Forward WACC schedule. If leverage, local rates, or inflation change a lot over the forecast (deleveraging, disinflation in Egypt), compute a WACC per year by relevering beta at each year's D/E and using each year's Rf. Discount with a cumulative factor, and set the terminal WACC at long-run levels:

```latex
DF_t = \frac{DF_{t-1}}{(1 + WACC_t)}
```

10. How debt drives WACC. More debt lowers WACC through the cheaper, tax-deductible Kd, but raises levered beta and, past a point, Kd itself as distress risk grows. Plot WACC against D / (D + E) at 0% to 60% to show the curve and where the target sits. Never count the tax shield twice: it lives in WACC, so FCF uses tax on EBIT.
11. Check: Ke above after-tax Kd, WACC against peers' and brokers' WACC, and implied Ke against the market's dividend yield plus growth.

## Phase 14: Enterprise value to equity value

Enterprise value is the present value of the operations. Equity value is what is left for shareholders after every other claim, plus non-operating assets the FCF didn't capture. Take every bridge item from the balance sheet closest to the valuation date.

| Item | Sign | Note |
| --- | --- | --- |
| PV of explicit FCF + PV of terminal value | = EV | From the DCF sheet |
| Total borrowings (short and long term, current portion) | Minus | Include bonds, sukuk, and revolver drawn |
| Lease liabilities | Minus | Only if FCF is post-IFRS 16 |
| Preferred equity, hybrid instruments | Minus | At redemption or market value |
| Non-controlling interest | Minus | Market value, or book x a sector P/B |
| Pension and end-of-service deficit | Minus | After tax |
| Debt-like provisions | Minus | Litigation, decommissioning, deferred consideration |
| Dividends declared but unpaid | Minus | If the share price is ex-dividend |
| Cash and equivalents | Plus | Less trapped cash and minimum operating cash |
| Investments in associates and JVs | Plus | Market value if listed, else book or P/B |
| Non-operating assets | Plus | Land bank, investment property, financial investments |
| Tax losses not in FCF | Plus | NPV of the tax savings |
| = Equity value |  |  |
| / Diluted shares |  | Treasury stock method for options and convertibles |
| = Value per share |  | Compare with the current price for upside or downside |

Finish with the implied multiples of your DCF value (EV / EBITDA, P/E) and set them beside the peer range. A DCF value far outside the peer range needs a clear reason.

## Phase 15: Sensitivities and scenarios

Sensitivities show which inputs move the value most. Scenarios show coherent alternative stories. You need both.

1. Two-way data tables (Excel Data, What-If Analysis, Data Table). The row and column inputs must sit on the same sheet as the table:
   - WACC (plus or minus 1.0% in 0.5% steps) against terminal growth (plus or minus 1.0%).
   - WACC against exit multiple (only when the exit-multiple method was asked for).
   - Revenue growth against EBITDA margin.
   - Selling price against key input cost.
   - FX rate against export share, for exporters.
2. Scenarios. Write each as a story first (for example: Downside = devaluation of 20%, energy subsidy cut, new line delayed one year), then set every driver to match it. Switch them with the scenario cell from Phase 0.
3. Tornado chart. Move each key driver by plus or minus 10% one at a time and rank the change in value per share.
4. Reverse DCF. Solve for the growth or margin the current share price implies (Goal Seek on value per share = price). It tells you what the market already believes.
5. Set Excel calculation to "Automatic except data tables" while you build, and recalculate (F9) before you print anything.

## Phase 16: Trading and transaction multiples

Multiples value the company the way the market and buyers price similar businesses today. Build them with the same discipline as the DCF: same definitions, same year, same IFRS 16 treatment.

Trading comparables:

1. Select peers by business model, sector, geography, size, and growth. Tier them: local listed peers, regional peers (EGX, Tadawul, UAE, Kuwait, Qatar), emerging-market peers, then global leaders. Aim for 6 to 15.
2. For each peer, collect: share price, diluted shares, market cap, and the latest balance sheet for debt, cash, leases, NCI, and associates. EV = market cap + debt + leases + NCI + preferred - cash - associates.
3. Collect LTM and forward metrics (FY+1, FY+2) from consensus on Capital IQ, Bloomberg, LSEG, or FactSet. Calendarize to the target's fiscal year end.
4. Normalize: remove one-offs and align EBITDA and EV on the same lease treatment.
5. Pick multiples that fit the sector:

| Sector | Main multiples |
| --- | --- |
| Industrials, consumer | EV / EBITDA, P/E |
| Capacity businesses (cement, steel, power, hospitals) | EV / EBITDA, EV / ton, EV / MW, EV / bed |
| High-growth, loss-making | EV / Revenue, EV / gross profit |
| Banks, insurers | P/B, P/E, against ROE |
| Real estate developers | P/NAV, P/B |
| Telecom | EV / EBITDA, EV / EBITDA - capex |

6. Show median, mean, and the 25th to 75th percentile. Remove outliers only with a written reason.
7. Adjust for fundamentals: regress EV / EBITDA against growth or ROIC across peers, and apply a discount for liquidity or country risk where justified.
8. Apply the range to the target's metrics, then run the Phase 14 bridge to equity and per share.

Precedent transactions:

1. Find deals from the last 5 to 10 years in the same sector and region on Mergermarket, Capital IQ, Zawya, MAGNiTT (for startups), and press releases.
2. For each deal: date, acquirer, target, stake, price paid, implied 100% equity value, net debt, implied EV, and LTM revenue and EBITDA at announcement.
3. Precedents include a control premium. Use them for control or majority stake valuations, and adjust for market conditions at the deal date and the stake size.

## Phase 17: Football field and conclusion

The football field puts every method's value range on one chart so the reader sees where they agree.

1. One horizontal bar per method, showing value per share (or EV) from low to high:
   - DCF: the range from the WACC and growth table (for example plus or minus 0.5% on each).
   - Trading comps: 25th to 75th percentile multiple applied to the target.
   - Precedent transactions: same, on LTM metrics.
   - 52-week share price low and high.
   - Broker target price range.
2. Draw the current share price as a vertical line across all bars.
3. Pick a primary method and say why (for example: DCF primary because the company is mid-expansion and multiples don't capture the new capacity). Don't average methods without a reason.
4. State the conclusion: EV, equity value, value per share range, point estimate, upside or downside to the current price, and implied multiples.

## Phase 18: Model QA

Run this review before anyone sees a number. Ideally, a second person runs it too.

- [ ] Checks sheet shows zero in every year.
- [ ] No hardcodes on calculation sheets (Home, Find and Select, Go To Special, Constants).
- [ ] Each row uses one formula across all forecast columns (select the row, Ctrl + \\ finds inconsistent cells).
- [ ] Units and signs are consistent with the Cover.
- [ ] The circularity switch works in both positions.
- [ ] Revenue drivers reproduce history.
- [ ] Growth, margins, and returns are plausible against history, peers, guidance, and consensus.
- [ ] Volume never exceeds capacity.
- [ ] Terminal year: capex vs D&A, NWC growth, and ROIC vs WACC are consistent with the growth rate.
- [ ] Terminal value share of EV is under about 85%, or explained.
- [ ] Implied interest rate matches the forecast rate; covenants pass or are flagged.
- [ ] FX, inflation, risk-free rate, and terminal growth are all in the same currency.
- [ ] Bridge items come from the right balance sheet date and are not double counted with FCF.
- [ ] Implied multiples of the DCF value sit near the peer range, or the gap is explained.
- [ ] Extreme inputs (zero growth, a 30% devaluation) give sensible outputs, with no errors.
- [ ] Data tables are recalculated.

## Phase 19: Deck research workstreams in parallel

Split the deck research into independent workstreams and run them at the same time, by people or by separate AI research agents. Each one gets the same brief format and returns facts into one shared fact base.

| Workstream | Questions to answer | Main sources | Output |
| --- | --- | --- | --- |
| Company overview | History, milestones, shareholders, board, management, segments, geographies | Annual reports, prospectus, exchange filings, company site | At a glance, timeline, ownership |
| Operations and technicalities | Number and location of factories, capacity and utilization by site, production process, technology, FTEs by function, certifications | Prospectus, sustainability report, site visits, trade press, LinkedIn | Footprint map, capacity table, process flow |
| Edge and moat | Cost position, licenses, distribution reach, brand, vertical integration, captive inputs, switching costs | Industry reports, cost curves, management calls, competitor filings | Competitive advantage slide |
| Market | Size, growth, drivers, regulation, value chain, cycle | Industry associations, government statistics, specialist reports | Market size and drivers |
| Competition | Market shares, capacity, pricing, margins, new entrants | Competitor filings, trade press, regulators | Landscape and benchmarking |
| Financial ratios | Growth, margins, ROIC, ROE, leverage, liquidity, efficiency, cash conversion, payout: historical vs forecast | The model's Output sheet | Ratio dashboard |
| News and catalysts | Last 24 months of contracts, M&A, capacity news, management changes, regulation, litigation, rating actions, share price reactions | Zawya, Argaam, Enterprise, Reuters, Bloomberg, exchange disclosures | News timeline, catalyst calendar |
| Macro and FX | GDP, inflation, rates, FX, sector demand series | IMF WEO, World Bank, central banks, statistics agencies | Macro backdrop |
| Risks and ESG | Key risks, mitigants, ESG issues | Risk factors in prospectus, rating reports, ESG reports | Risk matrix |

How to run them:

1. Write one brief per workstream: the questions, the sources to check first, the exact output (table, chart, or map), and the deadline.
2. Require a source and a date for every fact. Log each one in a fact base sheet: fact, value, unit, date, source link, workstream.
3. Resolve conflicts with a fixed rule: audited company data beats management presentations, which beat third-party estimates; newer beats older.
4. Feed facts that change the model (capacity, FTEs, pricing) back into Inputs, and note the change in the log.
5. Link every deck number to the model's Output sheet so the deck and the model never disagree.

## Phase 20: Deck storyline and slide list

Lead with the answer (the value range and what it means), then give the evidence. Each slide title states its takeaway with a number, and each slide carries a source line.

| # | Slide | Takeaway it should state |
| --- | --- | --- |
| 1 | Executive summary | Value range, point estimate, upside, the 3 reasons |
| 2 | Valuation summary | Football field: where the methods agree |
| 3 | Company at a glance | Revenue, EBITDA, FTEs, factories, capacity, market share |
| 4 | History and milestones | How the company got to its current position |
| 5 | Ownership and governance | Who controls decisions |
| 6 | Business model and segments | Where revenue and profit come from |
| 7 | Operations and footprint | Sites, capacity, utilization, process |
| 8 | Competitive edge | Why it earns above or below peers |
| 9 | Market overview | Size, growth, and what drives it |
| 10 | Competitive landscape | Shares and positioning |
| 11 | Peer benchmarking | Margins, growth, returns against peers |
| 12 | News and catalysts | What changed recently and what is coming |
| 13 | Historical performance | Revenue, EBITDA, margin trend |
| 14 | Ratios: historical vs forecast | Where the forecast departs from history and why |
| 15 | Key assumptions | The drivers and their sources |
| 16 | Revenue build | Volume, price, capacity |
| 17 | Margin bridge | Price, cost, FX, and leverage effects |
| 18 | Capex and FCF | Investment cycle and cash generation |
| 19 | Debt and leverage | Repayment path and covenant headroom |
| 20 | WACC | Inputs and sources |
| 21 | DCF output | EV, bridge, value per share |
| 22 | Sensitivities and scenarios | What moves value most |
| 23 | Trading comps | Peer multiples and implied value |
| 24 | Precedent transactions | Deal multiples and implied value |
| 25 | Risks and mitigants | What could break the thesis |
| 26 | Appendix | Full financial statements and schedules |

## Source library

| Need | Global sources | MENA sources |
| --- | --- | --- |
| Filings and disclosures | Company IR sites, SEC EDGAR | EGX, Tadawul (Saudi Exchange), ADX, DFM, Boursa Kuwait, QSE disclosure portals |
| Financial data and consensus | Capital IQ, Bloomberg, LSEG, FactSet | Argaam, Mubasher, Zawya |
| News | Reuters, Bloomberg, FT | Zawya, Argaam, Enterprise, Asharq Business |
| Macro | [IMF WEO](https://www.imf.org/en/Publications/WEO), World Bank, Oxford Economics | Central bank sites (CBE, SAMA, CBUAE), CAPMAS, GASTAT |
| Commodities | World Bank commodity outlook, IMF primary commodity prices, CME and ICE futures | Local regulator tariff announcements |
| Interest rate forward curves | [Chatham Financial forward curves](https://www.chathamfinancial.com/technology/us-forward-curves), CME FedWatch, Bloomberg FWCV | Local T-bill and bond yield curves, interbank rates (SAIBOR, EIBOR) |
| ERP, CRP, betas, default spreads | [Damodaran data](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datacurrent.html), [Kroll ERP guidance](https://www.kroll.com/en/reports/cost-of-capital/recommended-us-equity-risk-premium-and-corresponding-risk-free-rates) | Damodaran emerging markets and country tables |
| Tax | [PwC Worldwide Tax Summaries](https://taxsummaries.pwc.com/) | Local tax authority sites (ETA, ZATCA, FTA) |
| Hyperinflation status | [PwC hyperinflationary economies, June 2026](https://www.pwc.ch/en/insights/accounting/hyper-inflationary-economies-june-2026.html) | Same |
| M&A deals | Mergermarket, Capital IQ, PitchBook | Zawya deals, MAGNiTT |
| Company operations and FTEs | LinkedIn, trade press, sustainability reports | Prospectuses, local trade press |

Methodology references worth keeping on hand: McKinsey's Valuation (Koller, Goedhart, Wessels), Damodaran's Investment Valuation, and Rosenbaum and Pearl's Investment Banking.

## Master checklist

- [ ] Phase 0: Workbook structure, color code, switches, and checks sheet set up
- [ ] Phase 1: Documents collected, research memo and driver list written
- [ ] Phase 2: Historicals spread, notes mined, normalized, and ratios calculated
- [ ] Phase 3: Revenue rebuilt from drivers and ties to history
- [ ] Phase 4: COGS built from unit costs, pass-through decided
- [ ] Phase 5: Opex and FTE build done
- [ ] Phase 6: FX exposure mapped, FX path set, valuation currency fixed
- [ ] Phase 7: Working capital days set
- [ ] Phase 8: PP&E roll-forward and depreciation waterfall built
- [ ] Phase 9: Debt tranches, rate paths, repayment decision, and revolver built
- [ ] Phase 10: Tax, leases, provisions, dividends, NCI, and share count done
- [ ] Phase 11: Three statements balance in every year
- [ ] Phase 12: UFCF, discounting, and terminal value done and cross-checked
- [ ] Phase 13: WACC built with sourced inputs, historical and forward schedule
- [ ] Phase 14: Bridge to equity and value per share done
- [ ] Phase 15: Data tables, scenarios, tornado, and reverse DCF done
- [ ] Phase 16: Trading comps and precedents done
- [ ] Phase 17: Football field and conclusion written
- [ ] Phase 18: QA checklist passed and reviewed by a second person
- [ ] Phase 19: All research workstreams delivered into the fact base
- [ ] Phase 20: Deck built, every number linked to the model
