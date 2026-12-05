# Financial services spreading and valuation playbook for Egypt

The owner's research material, saved here as the reference behind the valuation engine (December 5, 2026). The engine
draws on it in three places: `engines/valuation/data/model_library.yaml` (the model types, their benchmark workbooks and
the patterns mined from them, which the analyst and the reviewer study as a standard of reasoning, never as a template
to copy), `engines/valuation/data/egypt.json` (employee profit share, oil and gas tax, the CBE policy rate), and the
enterprise value bridge (non-controlling interests subtracted, associates and financial investments added). The
spreading workflow, quality of earnings and credit sections describe work outside the DCF engine today.

As of December 5, 2026. Built for financial services teams in Egypt that receive inconsistent company Excels and have to
turn them into one clean, comparable set of statements before analyzing or valuing anything: private equity, investment
banking, asset management, equity research, and credit.

## Who uses which part

| Team | Main question | Sections to use most |
| --- | --- | --- |
| Private equity | What will this business earn under our ownership, and what can we pay? | Spreading workflow, quality of earnings, minority interests, LBO and DCF models |
| Investment banking (M&A and ECM) | What is the company worth to buyers or public investors? | Spreading, comps and precedents rules, minority interests, DCF and sector models |
| Asset management and equity research | Is the listed share price above or below intrinsic value? | Spreading listed companies, comps rules, sector models, model update discipline |
| Credit, debt capital markets, and lenders | Can the company service and repay its debt? | Spreading, debt schedule, cash flow rebuild, project finance models, covenant ratios |
| Corporate finance and advisory | What is a business, division, or stake worth for a transaction or report? | Full playbook, private company discounts, minority interests |

## Spreading workflow

1. **Collect every source and rank it.** Audited statements under Egyptian Accounting Standards (EAS) with notes, reviewed interim statements, signed management accounts, tax returns, then ad hoc management Excels. Log each file with its date, author, and period.
2. **Fix the frame before keying anything.** Currency, units (EGP, thousands, or millions), fiscal year end (December or June), and whether each period is audited, restated, or management-only.
3. **Key the audited statements first, exactly as reported** on an "as reported" tab. Never adjust on this tab.
4. **Map each reported line to the standard template** with a mapping table: reported label, standard line, note reference. Every reported line maps to exactly one standard line.
5. **Tie out before you trust.** Assets equal liabilities plus equity; cash on the cash flow statement matches the balance sheet; retained earnings roll forward (opening, plus net income, minus dividends and employee profit share, plus or minus other movements, equals closing).
6. **Pull the notes into schedules:** debt (by facility, currency, rate, maturity), leases, provisions, related parties, noncontrolling interests, associates, fixed assets.
7. **Normalize on a separate tab** with one row per quality of earnings adjustment, its amount by year, source and approver. Reported and adjusted figures side by side.
8. **Reconcile management Excels to the audited numbers**; unreconciled gaps go on an open-questions list.
9. **Produce the output:** standard income statement, balance sheet, cash flow statement, key ratios, and a one-page summary of adjustments and open questions.

## Standard spread template

Income statement: revenue by segment; cost of sales (depreciation separated if inside); gross profit; SG&A (owner and related-party costs on memo lines); other operating income and expense (where one-offs hide); EBITDA (reported, excluding share of associates); D&A; EBIT; net finance cost (interest expense, interest income, FX on separate lines); share of profit of associates and JVs (below EBIT, never in EBITDA); profit before tax; income tax (current and deferred); net income; attributable to NCI; attributable to owners of the parent; memo: employee profit share.

Balance sheet: cash (restricted cash and deposits over 3 months separate); trade receivables net (gross and provision on memo lines); inventory; related-party receivables (never inside trade receivables); other current assets; PP&E; right-of-use assets; intangibles and goodwill; investments in associates and JVs; other financial investments; trade payables; related-party payables; short-term debt and current portion; long-term debt (by currency in the debt schedule); lease liabilities; provisions and other liabilities; equity attributable to owners; noncontrolling interests.

Cash flow statement: rebuild from the income statement and balance sheet changes when missing or not tying; operating cash flow before and after working capital; capex split into maintenance and growth; dividends to parent shareholders and to NCI on separate lines; employee profit share paid.

## Mapping rules for messy files

- Hard-coded totals: recompute every subtotal; flag differences, never overwrite.
- Merged cells and multi-row headers: unmerge and flatten to one header row.
- Arabic and English labels: keep a bilingual mapping dictionary (إيرادات النشاط to Revenue, تكلفة المبيعات to Cost of sales, حقوق الأقلية or الحقوق غير المسيطرة to Noncontrolling interests).
- Units that change between tabs: check revenue's order of magnitude against the audited figure.
- Fiscal year mismatches: build last-twelve-months figures instead of mixing fiscal years.
- Restated prior years: use the restated comparative, record the original and the reason.
- Cash-basis or tax-basis management accounts: cross-check only.
- "Other" lines larger than 5% of their section need a breakdown before the spread is final.

## Minority interests schedule

| Item | Where it shows | Treatment in the EV-to-equity bridge |
| --- | --- | --- |
| Noncontrolling interests | Equity section; profit attributable to NCI | Subtract: consolidated EBITDA includes 100% of the subsidiary |
| Associates and joint ventures | Investments line; share of profit below EBIT | Add: their profit is not in consolidated EBITDA |
| Other financial investments | Financial assets | Add at fair value as non-operating assets |

Value NCI at market, not book, when the subsidiary is material. Keep numerator and denominator consistent (EV/EBITDA on consolidated EBITDA needs NCI in the bridge; P/E on parent profit does not). Dividends paid to NCI are leakage in a cash flow or LBO model. Put options held by minority partners are debt-like.

## Quality of earnings adjustments

Employee profit share under EAS (reduce: booked through equity); owner and family compensation; related-party sales and purchases at non-arm's-length prices; one-off income (reduce) and one-off costs (add back only with evidence); FX gains and losses (out of EBITDA, into finance cost); revaluation gains (remove); capitalized costs (review); provisions (review); leases (all companies before or after lease accounting, never a mix); run-rate claims (only with proof).

## Use-case additions

- Comps and precedents: calendarize to one year end; LTM = last fiscal year + YTD - prior YTD; diluted shares (treasury stock method); the same EV definition for every peer; strip one-offs; precedents at announcement with the stake acquired; for Egyptian peers subtract employee profit share before comparing P/E, check EGX liquidity, one currency at one date.
- Credit: full debt schedule; net debt to EBITDA, EBITDA to interest, DSCR, FCF to debt, liquidity; currency mismatch and a devaluation case; rebuild the cash flow statement; a downside case with covenant tests; project finance debt sizing from CFADS ([LLCR debt sculpting](https://youtube-breakingintowallstreet-com.s3.us-east-1.amazonaws.com/PF/PF-02/PF-02-LLCR-Debt-Sizing.xlsx)).
- Listed equity: update after every release against forecast and consensus; reported and adjusted side by side; shareholder returns net of 5% withholding tax on EGX-listed dividends; track catalysts.
- Financial institutions: banks by DDM, residual income and P/TBV against ROTCE ([Shawbrook valuation](https://samples-breakingintowallstreet-com.s3.amazonaws.com/Banks-03-SHAW-Valuation.xlsx)); insurers under EAS 50 (IFRS 17) by DDM or excess return; asset managers by AUM, flows, fee rates, with performance fees valued separately.

## Egypt-specific adjustments

- Egyptian Accounting Standards follow IFRS closely but are not identical; where EAS is silent, IFRS guides.
- **Employee profit share** is booked as a distribution of equity, not an expense, so EAS net income is higher than IFRS net income for the same business. Companies Law No. 159 of 1981: at least 10% of distributable profits to employees, capped at total annual payroll; not deductible for corporate income tax.
- Decree 636 of 2024 replaced EAS 13 (FX), EAS 17 (separate statements) and EAS 34 (investment property); EAS 50 (IFRS 17) applies to insurance contracts. Updated auditing standards (Cabinet Decree 3725 of 2025) take effect on January 1, 2027.
- Tax: standard corporate income tax 22.5%; oil and gas exploration and production 40.55%; dividend withholding 10% unlisted, 5% EGX-listed; dividends between Egyptian resident companies excluded under Law 151 of 2026; tax losses carried forward 5 years. Laws 148 to 155 of 2026 changed dividend, capital gains, VAT and procedure rules in July 2026; confirm details on each deal.
- Currency and rates: spread in EGP, analyse trends in USD as well; split growth into volume, price and currency; FX on foreign currency debt belongs in finance cost; discount EGP cash flows at an EGP rate and USD cash flows at a USD rate plus country risk, never mixed. The CBE raised its overnight deposit rate by 100 bp to 20% on October 29, 2026; refresh on every valuation.

## When the numbers don't make sense

| Symptom | Likely cause | What to request |
| --- | --- | --- |
| Profit grows but operating cash flow doesn't | Rising receivables, inventory build, aggressive revenue recognition | Receivables and inventory aging, top-10 customer balances |
| Receivable days rise year after year | Collection problems or related-party sales | Related-party breakdown, credit notes after year end |
| Management file does not balance | Missing retained earnings roll-forward or hard-coded totals | Trial balance |
| Large "other income" or "other expenses" | One-offs or reclassified costs | Line-by-line breakdown |
| Debt rises but capex is flat | Funding losses, dividends, related-party loans | Debt schedule and use of proceeds |
| Margins far above peers | Costs carried by a related company, capitalized costs | Shared-cost agreements, capitalization policy |
| Tax far from 22.5% of profit before tax | Exemptions, non-deductible items, unrecorded exposure | Tax reconciliation, inspection status |
| High cash but low interest income | Cash held elsewhere, restricted or overstated | Bank confirmations |
| Audited and management figures differ | Year-end adjustments not posted | Audit adjustment schedule |

## Best free example per model type

| # | Model type | Best example | Source |
| --- | --- | --- | --- |
| 1 | Corporate unlevered DCF (FCFF) | [Walmart DCF model](https://youtube-breakingintowallstreet-com.s3.amazonaws.com/107-25-Walmart-DCF-Model.xlsx) | M&I / BIWS |
| 2 | Corporate DCF, intrinsic (Damodaran) | [fcffsimpleginzu](https://pages.stern.nyu.edu/~adamodar/pc/fcffsimpleginzu.xlsx) | Damodaran |
| 3 | Corporate DCF, everything in one file | [fcffginzu](https://pages.stern.nyu.edu/~adamodar/pc/fcffginzu.xlsx) | Damodaran |
| 4 | Large-cap real company, banker style | [Amazon valuation model](https://media.wallstreetprep.com/uploads/2022/06/02005100/WSP-Amazon-Valuation-Model_v1.xlsx) | Wall Street Prep |
| 5 | Young, loss-making, high growth | [higrowth.xls](https://pages.stern.nyu.edu/~adamodar/pc/higrowth.xls) | Damodaran |
| 6 | Levered DCF (FCFE) | [fcfeginzu.xls](https://pages.stern.nyu.edu/~adamodar/pc/fcfeginzu.xls) | Damodaran |
| 7 | Dividend discount, corporate (midstream) | [DT Midstream DDM](https://youtube-breakingintowallstreet-com.s3.us-east-1.amazonaws.com/107-30-Dividend-Discount-Model-DT-Midstream.xlsx) | M&I |
| 8 | Bank (DDM and residual income) | [Shawbrook valuation](https://samples-breakingintowallstreet-com.s3.amazonaws.com/Banks-03-SHAW-Valuation.xlsx) | BIWS |
| 9 | Insurance and financial services | [eqexret.xls](https://pages.stern.nyu.edu/~adamodar/pc/eqexret.xls), [divginzu.xls](https://pages.stern.nyu.edu/~adamodar/pc/divginzu.xls) | Damodaran |
| 10 | REIT (hotel REIT) | [Park Hotels REIT valuation](https://youtube-breakingintowallstreet-com.s3.amazonaws.com/REIT-Valuation-Example.xlsx) | BIWS |
| 11 | Upstream oil and gas (NAV) | [Range Resources simplified NAV](https://youtube-breakingintowallstreet-com.s3.dualstack.us-east-1.amazonaws.com/Oil-Gas/Oil-Gas-Modeling-101/Simplified-NAV-Model.xlsx), [type curve](https://youtube-breakingintowallstreet-com.s3.dualstack.us-east-1.amazonaws.com/Oil-Gas/Type-Curve/Type-Curve-Oil-and-Gas.xlsx) | M&I |
| 12 | Mining (NAV) | [Copper-gold mine NAV (preview)](https://www.l3vlup.com/models/mining-model), [natres.xls](https://pages.stern.nyu.edu/~adamodar/pc/natres.xls) | L3VLUP; Damodaran |
| 13 | Biotech (risk-adjusted NPV) | [Antios Therapeutics valuation](https://youtube-breakingintowallstreet-com.s3.dualstack.us-east-1.amazonaws.com/Biotech/BIO-01-Biotech-Valuation/BIO-01-Antios-Therapeutics-Valuation.xlsx) | BIWS |
| 14 | Project finance and renewables | [F1F9 renewables example](https://www.f1f9.com/wp-content/uploads/2026/02/F1F9-Example-Renewables-Model-01a.xlsm), [Bodmer FAST solar template](https://edbodmer.com/wp-content/uploads/2022/01/Solar-Template-FAST.xlsm) | F1F9; Edward Bodmer |
| 15 | Project finance debt sizing | [LLCR debt sculpting](https://youtube-breakingintowallstreet-com.s3.us-east-1.amazonaws.com/PF/PF-02/PF-02-LLCR-Debt-Sizing.xlsx) | BIWS |
| 16 | Corporate planning model (FAST style) | [F1F9 corporate example](https://www.f1f9.com/wp-content/uploads/2026/02/F1F9-Example-Corporate-Model-01a.xlsx) | F1F9 |
| 17 | Regulated utility | [Regulated utility model (preview)](https://www.l3vlup.com/models/regulated-utility-model) | L3VLUP |
| 18 | Sum of the parts | [Sum-of-the-parts model (preview)](https://www.l3vlup.com/models/sum-of-the-parts-model) | L3VLUP |
| 19 | Income property | [reval.xls](https://pages.stern.nyu.edu/~adamodar/pc/reval.xls) | Damodaran |
| 20 | Private company adjustments | [pvtdiscrate.xls](https://pages.stern.nyu.edu/~adamodar/pc/pvtdiscrate.xls), [liqdisc.xls](https://pages.stern.nyu.edu/~adamodar/pc/liqdisc.xls) | Damodaran |
| 21 | Reconciling methods | [fcffvsfcfe.xls](https://pages.stern.nyu.edu/~adamodar/pc/fcffvsfcfe.xls), [fcfevsddm.xls](https://pages.stern.nyu.edu/~adamodar/pc/fcfevsddm.xls), [fcffeva.xls](https://pages.stern.nyu.edu/~adamodar/pc/fcffeva.xls) | Damodaran |

## How the model types differ

The engine is the same in every type: forecast a cash flow, discount it, bridge to value per share. What changes is
which cash flow, which rate, and whether a terminal value exists. The per-type table is encoded in
`engines/valuation/data/model_library.yaml` (cash flow, discount rate, terminal value, driver schedule, sensitivities).

## Patterns mined from the workbooks

1. One assumptions block at the top, with a units column.
2. Drive revenue from operating units, not a growth rate (Walmart: square feet x sales per square foot; Park Hotels: rooms x occupancy x ADR; Range: proved developed decline plus new wells; Antios: patients x diagnosed x share x price; Shawbrook: each loan segment x its yield).
3. Show the full EV-to-equity bridge (cash, equity investments, NOLs, debt and finance leases, preferred, NCI, unfunded pensions; ARO and derivatives).
4. Run both terminal methods and cross-check them; show the terminal value's share of EV (67.4% for Walmart).
5. Build WACC from comps; unlever and relever peer betas; average the methods.
6. Value the same company two ways inside one file (Shawbrook DDM £2.38 against residual income £2.43).
7. Let constraints set payouts, not a fixed ratio (CET1 plus buffers; stub period and mid-year discounting).
8. Drop the terminal value when the asset has a finite life.
9. Sensitize the inputs that drive the type, with value per share as the output.
10. A scenario switch and a circularity toggle.
11. Separate inputs, timing, calculations, outputs and checks (FAST).
12. Encode consistency rules so bad inputs cannot pass (reinvestment tied to growth through sales to capital; terminal ROIC toward WACC; tax toward the marginal rate).
13. Put checks everywhere.

## Use with care

Inputs age even when structure does not (Walmart's 1.70% risk-free rate and 4.37% WACC are from its fiscal 2021 base); the free Macabacus file runs 2007 to 2012; L3VLUP is preview-only for free; template marketplaces vary; Damodaran's site can fail in Chrome; course samples are simplified on purpose; hold generated files to the [FAST Standard](https://fast-standard.org/the-fast-standard/) and the [ICAEW Financial Modelling Code](https://www.icaew.com/-/media/corporate/files/technical/technology/excel/financial-modelling-code.ashx).

## Further material

The owner's full list of companion files, Damodaran's spreadsheets by group ([library](https://pages.stern.nyu.edu/~adamodar/New_Home_Page/spreadsh.htm); [model.xls](https://pages.stern.nyu.edu/~adamodar/pc/model.xls) to choose a model), the [L3VLUP library](https://www.l3vlup.com/models), tutorials (M&I, BIWS, WSP, Financial Edge, F1F9, Bodmer) and books (Fridson and Alvarez; Schilit, Perler and Engelhart; Damodaran's *Investment Valuation* 4th edition and *The Dark Side of Valuation*; McKinsey *Valuation* 8th edition; Rosenbaum and Pearl; CFA Institute *International Financial Statement Analysis*; O'glove) were given in the brief of December 5, 2026.

## Sources

[IFRS Foundation: Egypt profile](https://www.ifrs.org/use-around-the-world/use-of-ifrs-standards-by-jurisdiction/view-jurisdiction/egypt);
[FRA Decree 636 of 2024](https://fra.gov.eg/wp-content/uploads/2024/07/Decree-no-636_.pdf);
[FRA: auditing standards, Decree 3725 of 2025](https://fra.gov.eg/en/?p=19023910);
[PwC: Egypt corporate income determination](https://taxsummaries.pwc.com/egypt/corporate/income-determination);
[Deloitte: Egypt tax highlights 2026](https://www.deloitte.com/content/dam/assets-shared/docs/services/tax/2026/dttl-tax-egypthighlights-2026.pdf);
[Fair Labor Association: profit sharing in Egypt](https://www.fairlabor.org/wp-content/uploads/2025/07/Issue-Brief_Profit-Sharing-in-Egypt_Final.pdf);
[Daily News Egypt: CBE rate hike, October 2026](https://www.dailynewsegypt.com/2026/10/31/cbe-rate-hike-aims-to-sustain-disinflation-ensure-2027-inflation-target-is-met/);
[EY: Egypt second tax facilitation package](https://taxnews.ey.com/news/2026-1750-egypt-announces-second-tax-facilitation-package);
[Amwal Al Ghad: auditing standards effective January 2027](https://en.amwalalghad.com/?p=221666).
