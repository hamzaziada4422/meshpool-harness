# Financial model playbook: Excel models, DCFs and LBOs at the house standard

Version 2, 9 December 2026. Written for any agent that builds or audits Excel financial models: DCF, LBO, three-statement, operating and FP&A models. Read with `STANDARDS.md` (the formatting and structure rules) and use the tools in `tools/`.

## How to use this file

- **If you are an agent:** run `bash tools/selftest.sh` first, then read this file and `STANDARDS.md`, then follow Part 4. `AGENT_BRIEF.md` is the short version.

---

## Part 1. What makes a model "house quality"

Five properties, in order of importance. A model missing any of them is not done.

1. **It is right.** Every output matches an independent recomputation. A clean recalculation only proves the formulas evaluate; an off-by-one range or a wrong row gives a clean file with wrong numbers. A past listed-company DCF was checked against a separate Python recomputation, and the scenario outputs were checked by flipping the selector in temporary copies. `tools/verify.py` does both for models built with `modelkit`.
2. **It is live.** Every computed number is a formula. Inputs are typed once, in labeled cells, and referenced. Changing an input changes every output, including the sensitivity grids and the summary.
3. **It is consistent.** One formula shape per row across all projection columns. One color convention, one number format per type, one sign convention, one unit per sheet. `tools/modelaudit.py` enforces this.
4. **It checks itself.** A Checks sheet with live tests (balance sheet balances, cash ties, sources equal uses, sensitivity center equals base case) and one overall flag linked on the summary.
5. **It is traceable.** Every hardcoded input has a source or is flagged as a judgment (beta, ERP, long-run risk-free rate, terminal growth). A reviewer can trace any output to inputs and sources in under a minute.

---

## Part 2. What past models taught

| Past model | What happened | Rule it produced |
| --- | --- | --- |
| A listed food company DCF | Five sheets: Summary, Inputs, Model, Sensitivity, Sources. FCFF, mid-period discounting, a fading risk-free-rate path, Gordon TV with an exit-multiple cross-check, Bear/Base/Bull selector. Recalculated with zero errors, checked against an independent Python recomputation; scenarios checked by changing the selector cell in temporary copies. The market price implied a WACC about 4.8 points below the model's, shown on the Sensitivity sheet. Judgment inputs (beta 0.85, ERP 5.5%, long-run risk-free 18%, terminal growth 9%) were flagged as such | Verify against Python and per scenario; solve what the market implies; flag judgment inputs |
| An LBO case study | Entry at 7.9x EBITDA, 3.0x leverage, exit at 8.5x justified by a comparable deal, 3.4x MOIC and 27.9% IRR base case; bear case 1.1x and 2.6%. The bear case was the most important number | Always show bear, base and bull; justify the exit multiple with comparables; sources and uses must tie |
| A digital health FP&A model | 13 tabs, integrated three statements, balance sheet balances every period and scenario, deferred revenue modeled as billing versus recognition, scenario switch flowing to the board summary | Balance in every period under every scenario; one switch drives everything |
| A DCF app specification | Acceptance criteria: revenue = prior x (1 + growth) exact to the cent; FCFF identity; WACC to 1e-9; growth at or above WACC blocked; sensitivity center equals base; zero hardcodes in calculation ranges; opens with no repair prompt | These became the checks in `modelkit` and `modelaudit` |
| A spreading and valuation playbook (Egypt) | Map every reported line to one standard line; tie out before trusting (assets = liabilities + equity, cash ties, retained earnings roll forward); normalize on a separate tab; reconcile management files to audited numbers; Egypt specifics (22.5% tax, employee profit share, rate-path inputs) | Spreading discipline for client files (Part 5) |
| An investment memo model | Checks table with pass/fail: assets equal liabilities plus equity in FY2026 and FY2030, peak facility draw within collateral, no coverage ratio where interest is zero | Checks are named in plain words and shown in the deliverable |

---

## Part 3. How Excel calculates, and what that means for building

| Behavior | What it means |
| --- | --- |
| **Dependency-driven recalculation.** Excel rebuilds a calculation chain from cell references and recalculates only what changed | Write formulas that reference cells, never typed copies of their values. A typed copy breaks the chain silently |
| **Files written by code have no cached values.** openpyxl writes formula text only; Excel computes on open | Anything that reads values (pandas, `data_only=True`, previews) sees nothing until a recalculation. Run the xlsx skill's `recalc.py` (LibreOffice) before reading or checking values |
| **Circular references are off by default.** Interest on average debt, with cash sweep, is circular | Default: interest on opening balances (no circularity, small, documented difference). If average balances are required, enable iterative calculation (100 iterations, 0.001) and add a circuit-breaker input cell that sets interest to zero, so the model can always be reset |
| **15-digit precision.** Floating-point differences appear at about 1e-12 | Checks compare with tolerances (1e-6 for identities, 0.001 for currency), never with `=` |
| **Volatile functions recalculate every time** (`OFFSET`, `INDIRECT`, `NOW`, `TODAY`, `RAND`) | Avoid them: slow, and hard to audit. Use `INDEX` and `CHOOSE` |
| **What-if data tables (`TABLE()`) need Excel's engine.** They don't compute in LibreOffice and openpyxl can't create them | Build sensitivity grids with explicit formulas (`SUMPRODUCT` over the cash-flow row with each grid cell's WACC). They are live, auditable, and verifiable outside Excel |
| **Newer functions** came with later versions: `TEXTJOIN`, `CONCAT`, `IFS`, `SWITCH`, `MAXIFS`, `MINIFS` in Excel 2019; `XLOOKUP`, `XMATCH`, `LET`, `FILTER`, `SORT`, `UNIQUE`, `SEQUENCE` in 2021; `LAMBDA`, `TAKE`, `VSTACK` in 2024 (Microsoft 365 has them all). Which of them the checks can work out depends on the LibreOffice in use | Use a newer function when this computer calculates it and the person's Excel is new enough: put it in one cell and recalculate (`recalc.py` lists it under `not_computed` when it isn't calculated here; `modelaudit` names it under UNSUPPORTED). For a file meant for older Excel, or when that isn't known, use `INDEX`/`MATCH`, `SUMIFS`, `SUMPRODUCT` |
| **A file stores newer functions with a prefix**, which Excel's own window hides, and a result that spills as an array over its cells | From code write `_xlfn.XLOOKUP(`, `_xlfn._xlws.FILTER(`, `_xlfn._xlws.SORT(`, and `_xlpm.` before each name inside `LET` and `LAMBDA`. Bare names give `#NAME?`. Give a result that spills an array reference over all its cells: `ArrayFormula("E2:E9", "=_xlfn._xlws.SORT(A2:A9)")` in openpyxl. The block keeps its size when the data grows |
| **`NPV` assumes end-of-period cash flows, one period apart; `XNPV` uses actual dates** | Use explicit discount factors per column (`=1/(1+WACC)^t`), so mid-year and stub periods are visible and checkable |
| **`IRR` needs a sign change and can find several roots** | For a single entry and single exit, also compute `(exit/entry)^(1/N)-1` and check the two agree |
| **Percent cells store fractions** | Store 0.15, format `0.0%`. Typing 15 shows 1500% |
| **Years typed as numbers get thousand separators** | Store year labels as text ("2026E") |
| **Merged cells, text boxes, slicers, EMF pictures** are fragile when code saves a client's file | Before saving an upload, check for drawings and slicers (xlsx skill gotchas); edit around merged cells by writing the top-left anchor only |

---

## Part 4. The process

```
Scope → Gather and source → Design the sheet map → Build (inputs, calculations, outputs) → Recalculate → Verify → Audit → Visual check → Deliver
```

### Step 1. Scope

Settle, from the request first, one question at most:

| Item | Default |
| --- | --- |
| Model type | DCF (FCFF) for a valuation; LBO for a buyout; integrated three statements for planning and lending |
| Currency, unit, fiscal year end | The company's reporting currency, millions, its fiscal year |
| Projection length | 5 to 10 years for DCF (longer when growth is far from steady state); hold period (typically 5) for LBO |
| Scenarios | Base, Bear, Bull, switchable from one cell |
| Discounting | Mid-year on; stub fraction when the valuation date is inside the first year |

### Step 2. Gather and source

- Pull reported financials from filings or investor relations releases; prices and share counts from the exchange with the date; rates from the central bank or a market source.
- Record every input in the Sources sheet (in a small job beside the input): value, source, link, date. A number with no source is either removed or marked as a judgment input with a yellow fill.
- For client files, spread them first (Part 5).

### Step 3. Design the sheet map

Fixed order, the same in every model (`STANDARDS.md` has the detail):

`Summary` → `Inputs` → calculation sheets (`Model` for a DCF; `Sources & Uses`, `Operating`, `Debt`, `Returns` for an LBO; `IS`, `BS`, `CF` plus schedules for three statements) → `Sensitivity` → `Checks` → `Sources`.

Inputs never sit on a calculation sheet. Outputs on the Summary are links only.

### Step 4. Build

**With openpyxl:** follow `STANDARDS.md` exactly and read the xlsx skill first. Build two or three formulas, recalculate, check they pull the expected values, and only then fill the grid. Write formulas column by column from a single template per row, so every row has one shape.

DCF method (what a DCF must do):

| Block | Formula |
| --- | --- |
| Revenue | prior year x (1 + growth); growth picked by `CHOOSE(selector, base, bear, bull)` |
| EBITDA, D&A, capex, NWC | revenue x driver from the selected scenario |
| Taxes | `-MAX(EBIT, 0) x tax rate` (no tax credit on losses unless modeled explicitly) |
| FCFF | NOPAT + D&A - capex - increase in NWC |
| Discount period | end of period t = stub + (n - 1); mid-year subtracts stub/2 in year 1, 0.5 after |
| WACC | E/V x (rf + beta x ERP + country + size) + D/V x kd x (1 - tax) |
| Terminal value | Gordon: FCFF_N x (1 + g) / (WACC - g); exit: EBITDA_N x multiple; both discounted from the end of year N |
| Cross-checks | implied exit multiple of the Gordon value; implied growth of the exit value; TV share of EV |
| Equity bridge | EV - debt - leases - NCI - other claims + cash; / diluted shares |
| Market-implied | solve the WACC (or growth) that gives the current price, and show it next to the model's |

LBO method:

| Block | Formula |
| --- | --- |
| Uses | EV (entry EBITDA x multiple) + fees + minimum cash |
| Sources | tranches sized in x EBITDA; sponsor equity is the plug |
| Free cash flow | net income + D&A - capex - increase in NWC; interest from the debt schedule on opening balances |
| Debt | mandatory amortization first (% of original), then cash sweep by seniority down to minimum cash |
| Returns | exit EV (exit EBITDA x multiple) - closing debt + closing cash; MOIC; IRR both by formula and by `IRR()` of the cash-flow row |
| Sensitivity | IRR across entry and exit multiples |

Three-statement method:

| Link | Rule |
| --- | --- |
| Net income | income statement to retained earnings and to the top of the cash flow |
| Non-cash items | D&A and other non-cash charges added back on the cash flow |
| Working capital | balance sheet change in receivables, inventory, payables (days-based drivers) flows to the cash flow with the right sign |
| Capex | cash flow to PP&E roll-forward: opening + capex - D&A - disposals = closing |
| Debt | debt schedule: drawdowns and repayments to the cash flow; interest to the income statement |
| Equity | issuance and dividends to the cash flow and to equity |
| Cash | closing cash on the cash flow = cash on the balance sheet (the cash flow is the only source of balance sheet cash) |
| Checks | assets - liabilities - equity = 0 in every period and every scenario; cash ties; retained earnings roll forward |

### Step 5. Recalculate

```bash
python3 /mnt/skills/public/xlsx/scripts/recalc.py "Company DCF.xlsx" 90
```

`status` must be `success` with `total_errors` 0. JSON with an `error` key means nothing was recalculated.

### Step 6. Verify

Write a short Python recomputation of the headline outputs from the inputs, and a per-scenario run that flips the selector in a copy, recalculates and compares. Anything that disagrees beyond 1e-6 (relative) is a bug in one of the two; find which.

### Step 7. Audit

```bash
python3 tools/modelaudit.py "Company DCF.xlsx" --strict
```

It must end `AUDIT CLEAN`, which means no fault was found. It gives each fault with its cell, reason, effect on the main results and fix, the costliest first; then questions, which may be right as they are; then what was checked and what was not. How the file looks comes last and is never a fault. Use it on client models too: it is the fastest way to find where a messy model is broken.

### Step 8. Visual check

Convert to PDF and look at every sheet: column widths, nothing showing `####`, headers aligned, outputs highlighted, the Summary readable on one page.

```bash
python3 /mnt/skills/public/xlsx/scripts/office/soffice.py --headless --convert-to pdf "Company DCF.xlsx"
pdftoppm -jpeg -r 70 "Company DCF.pdf" sheet
```

### Step 9. Deliver

Send the workbook. In the reply: the headline value and what drives it, the scenario range, the judgment inputs and how sensitive the answer is to each, what the market price implies, and anything assumed or left open. Keep the reply short; the workbook carries the detail.

---

## Part 4b. Editing, understanding and restyling existing models

Building is half the work. The other half is changing a model someone else made, or last quarter's version, without breaking it, and making a model look like the company's own. `EDITING_MODELS.md` has the full procedure and `MODEL_ANATOMY.md` the relations behind it. The short version:

```bash
python3 tools/modelmap.py map MODEL.xlsx -o map.md                       # read the whole workbook first
python3 tools/modelmap.py trace MODEL.xlsx "Model!F26" --down            # what this cell feeds
python3 tools/modelmap.py whatif MODEL.xlsx --set "Inputs!B19=0.22" --watch "Summary!B6"   # every value that moves
python3 tools/modelmap.py diff OLD.xlsx NEW.xlsx --values                # what an edit changed, formulas pasted over included
python3 tools/modelmap.py style COMPANY_TEMPLATE.xlsx -o style.json      # the company's look
python3 tools/modelmap.py restyle MODEL.xlsx --style style.json -o OUT.xlsx
python3 tools/modelaudit.py OUT.xlsx --input-color 1F4E79 --link-color 7030A0
```

Conditional formatting goes where it signals something: check flags, sensitivity grids, variances, limits held in input cells (`FORMATTING_AND_TEMPLATES.md`).

---

## Part 5. Spreading a client's messy file

1. Keep the client's file untouched; work on a copy.
2. Run `modelaudit.py` on it to see where it is broken, and what each fault does to the results.
3. Put reported figures on a Reported tab exactly as given. Never adjust there.
4. Map each reported line to one standard line (mapping table: reported label, standard line, note reference).
5. Tie out before trusting: assets = liabilities + equity; cash on the cash flow = balance sheet cash; retained earnings roll forward.
6. Build schedules from the notes: debt by facility (currency, rate, maturity), leases, provisions, related parties, NCI, associates, fixed assets.
7. Normalize on an Adjustments tab: one row per adjustment, amount by year, source, who approved it. Reported and adjusted side by side.
8. Reconcile management files to audited numbers; unexplained gaps go on an open-questions list.

Egypt specifics used before: corporate tax 22.5%; employee profit share treated as a distribution under EAS (adjust when comparing to IFRS peers); rate-path inputs for EGP risk-free rates rather than one flat rate; FX translation of USD debt.

---

## Part 6. Failure modes and their prevention

| Failure | Effect | Prevention |
| --- | --- | --- |
| A typed number replaces a formula mid-row | Silent wrong output after any input change | `modelaudit` names the cell, the formula to put back and what it changes |
| A number typed inside a formula (`=B5*1.05`) | Hidden assumption nobody can find | Every assumption in its own input cell; `modelaudit` HARDCODE |
| Off-by-one range in a SUM or SUMPRODUCT | Clean file, wrong number | A hand recomputation |
| Growth at or above WACC | Negative or infinite terminal value | Check on the Checks sheet; the builder blocks it |
| Terminal value is most of the value | Answer driven by one assumption | TV share check with a limit; show the implied exit multiple |
| Scenario switch doesn't reach the outputs | Bear and Bull show the Base answer | Verify each scenario in a copy |
| Interest circularity added without a breaker | Model stuck in errors | Opening-balance interest by default; breaker cell if iterative |
| A data table, or a function this computer doesn't calculate | Values blank in checks | Explicit grids; try a newer function in one cell first, else an Excel-2007-era one |
| Percent typed as whole numbers | 1500% growth | Fractions with `0.0%` format |
| Saving a client file with openpyxl | Lost shapes, slicers, macros, EMF pictures | Check the parts first (xlsx skill); `keep_vba=True` for .xlsm |
| Judgment inputs presented as facts | Reviewer trusts a guess | Yellow fill, a note, and a Sources row marked "judgment" |

---

## Sources

- xlsx skill, `/mnt/skills/public/xlsx/SKILL.md` (financial model conventions, recalculation, formula support)
- FAST Standard for model design (one formula per row, separate inputs, checks): fast-standard.org
- Damodaran, valuation spreadsheets and the FCFF approach: pages.stern.nyu.edu/~adamodar
