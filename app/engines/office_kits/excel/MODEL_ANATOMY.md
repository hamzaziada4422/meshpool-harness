# Model anatomy: what each part means, how the parts connect, and why they sit where they do

Read this before building or editing any model. A model you understand as a whole is one you can change without breaking. `tools/modelmap.py map` produces the same picture for any workbook: run it first on every file you didn't build.

## 1. The shape every good model shares

```
Inputs and assumptions  →  Calculations  →  Outputs
(typed once, sourced)      (formulas only)    (summary, charts, sensitivities)
                    ↘        Checks        ↙
                     (live tests, one flag)
```

| Part | What it holds | Why it sits there |
| --- | --- | --- |
| Inputs sheet | Every typed number: historicals, drivers by scenario, rates, multiples, share count, switches | One place to change anything. A reviewer audits assumptions without reading formulas |
| Timeline | One row of period labels, the same columns on every calculation sheet | Column E is the same year everywhere, so a formula reads straight across sheets and one formula shape fills a row |
| Calculation sheets | Formulas only, built top to bottom in the order of the logic (revenue, costs, EBITDA, tax, cash flow) | Reading down a column tells the story of one year. Reading across a row tells the story of one line |
| Outputs | Summary, valuation, sensitivity, charts. Links and small formulas only | Outputs change when inputs change and never hold their own numbers |
| Checks | One row per test, live values, a status, one overall flag linked on the summary | Errors surface where people look, not where they hide |
| Sources | One row per typed input: source or "judgment" with reasoning | Every number traces in under a minute |

Flow runs one way. A calculation that reads from the summary, or an input that is a formula of a calculation, is a loop in the logic even when Excel doesn't flag a circular reference. `modelmap map` lists the sheet-to-sheet flows; two-way links outside the three statements are a smell.

## 2. Conventions and what they tell a reader

| Convention | Meaning | Why it matters |
| --- | --- | --- |
| Blue font | Typed input | The reader knows what can be changed |
| Black font | Formula on the same sheet | Never type over it |
| Green font | Pure link to another sheet | Shows where numbers come from |
| Yellow fill on an input | Judgment input (beta, ERP, terminal growth, exit multiple) | The reviewer must look here first |
| Negatives in parentheses, zeros as a dash | Accounting format | Signs read at a glance |
| Costs and outflows negative | Totals are plain sums | No formula subtracts a line that is already negative |
| Percentages stored as fractions | 0.15 shows 15.0% | Typing 15 gives 1500% |
| Years as text ("2027E") | A, E, B mark actual, estimate, budget | Years never get thousand separators |

A client or company workbook may use other colors (dark blue inputs, purple links). Its conventions win: `modelmap map` reports the colors it finds, and `modelmap style` reads them from a template.

## 3. DCF: the chain and what each number means

```
Revenue  ×  margin  →  EBITDA
EBITDA − D&A  →  EBIT  →  EBIT × (1 − tax)  =  NOPAT
NOPAT + D&A − capex − increase in working capital  =  free cash flow to the firm (FCFF)
FCFF × discount factor (WACC, mid-year)  →  PV of explicit cash flows
Final-year cash flow × (1 + g) / (WACC − g), or final EBITDA × exit multiple  →  terminal value  →  PV
PV explicit + PV terminal  =  enterprise value (EV)
EV − debt − leases − minorities − preferred + cash + non-operating assets  =  equity value
Equity value / diluted shares  =  value per share  →  upside versus the share price
```

| Number | What it means | Sanity range to question |
| --- | --- | --- |
| WACC | Return investors require for the whole firm's risk | Above the risk-free rate; in emerging markets in local currency it can exceed 20%; must exceed g |
| Cost of equity (CAPM) | rf + beta × ERP (+ country premium if rf is a hard-currency rate) | Beta 0.6 to 1.6 for most companies |
| Terminal growth g | Growth forever | At or below long-run nominal GDP of the currency; never above WACC |
| Terminal value share of EV | How much of the value sits beyond the forecast | 60% to 80% is common; above 85% means the forecast says little |
| Implied exit multiple of the growth method | Cross-check between the two terminal methods | Should sit near trading multiples of peers; a gap means g or WACC is off |
| Mid-year convention | Cash arrives through the year, not on 31 December | Raises value by about half a year of discounting |
| Equity bridge | Every claim senior to common equity | Missing leases or minorities inflates value per share |

## 4. Three statements: the links that make them one model

| Link | From | To | Breaks when |
| --- | --- | --- | --- |
| Net income | Income statement | Retained earnings (balance sheet), top of cash flow | Dividends or buybacks skip the roll-forward |
| D&A | PP&E schedule | Income statement and cash flow (added back) | Capex and D&A come from different schedules |
| Capex | PP&E schedule | Cash flow (investing) and PP&E balance | Capex sign is wrong |
| Working capital | Days (receivables, inventory, payables) × revenue or cost | Balance sheet lines; change flows to cash flow | The change is taken with the wrong sign |
| Debt | Debt schedule (draws, repayments) | Balance sheet; interest to the income statement | Interest uses closing balances with a sweep (circular) |
| Cash | Cash flow closing cash | Balance sheet cash | Anything above breaks; the balance check fails |

Balance sheet balances in every period and every scenario, without a plug. If it doesn't balance, find the line, never force it.

## 5. LBO: the chain

```
Entry EV = entry EBITDA × entry multiple; uses = EV + fees + refinanced debt
Sources = tranches (each a multiple of EBITDA) + sponsor equity (the balancing item)
Operating model → free cash flow before debt service
Debt schedule: interest on opening balances → mandatory amortization → cash sweep by seniority
Exit EV = exit EBITDA × exit multiple; exit equity = exit EV − net debt at exit
MOIC = exit equity / entry equity; IRR = MOIC^(1/years) − 1 (checked against IRR() of the cash flows)
```

The bear case matters most: a deal that only works at a higher exit multiple than entry is a bet on the multiple.

## 6. How a change moves through a model

| You change | It moves | Check after |
| --- | --- | --- |
| A revenue growth rate | Revenue from that year on, every margin line, cash flow, TV, EV, value per share, sensitivity grids | Revenue identity check; TV share; summary |
| WACC inputs (rf, beta, ERP, weights) | Discount factors, PVs, TV, EV, value per share, sensitivity centers | WACC above g; weights sum to 100%; grid center equals base |
| Terminal growth | TV only (growth method), EV, value per share, implied exit multiple | g below WACC; implied multiple plausible |
| Share count | Value per share only | Diluted, not basic |
| Net debt items | Equity value and value per share only | EV unchanged; sign of each item |
| Scenario selector | Every CHOOSE: the whole forecast | Every check, every scenario; flip all three |
| A historical figure | Base year, every growth-driven line | Ties to the source document |

`modelmap whatif` runs any of these on a copy and lists every value that moved, the largest moves with labels, watched cells and the checks flag. Use it to confirm a change did what you expected and nothing else.

## 7. Why things are placed where they are

- Labels in column A, units in B or in the title row, periods from C or D: every sheet reads the same way and formulas copy across.
- Historical columns before forecast columns, with a visible break (A versus E labels, a border): the reader sees where data ends and judgment starts.
- Totals below their lines, never above: sums run down and never skip.
- Scenario rows grouped under each driver on Inputs, with the live row picked by CHOOSE on the calculation sheet: one selector, no copies of the model.
- Sensitivities on their own sheet built from the model's own rows: they can't drift from the base case, and a check proves it.
- Checks last, linked first: the summary shows the flag at the top.
