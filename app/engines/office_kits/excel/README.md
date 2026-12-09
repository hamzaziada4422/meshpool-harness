# Model kit: Excel financial models at the house standard

## What this is

The process, standards and tested tools for building, understanding, editing, restyling and auditing Excel financial models (DCF, LBO, three-statement, operating) to a banker's standard: live formulas, one formula per row, a checks sheet, sourced inputs, conditional formatting that signals something, the company's look when there is a template, and outputs verified against an independent recomputation.

## Start here

| If you are | Read |
| --- | --- |
| An agent | `AGENT_BRIEF.md`, then run `bash tools/selftest.sh` |
| A reviewer | `MODEL_ANATOMY.md`, `PLAYBOOK.md` Parts 1 to 3, then `STANDARDS.md` |

## Contents

| Path | What it is |
| --- | --- |
| `AGENT_BRIEF.md` | Paste-ready instructions for a fresh agent session |
| `PLAYBOOK.md` | What house quality means, lessons from past models, how Excel calculates, the build process, DCF, LBO and three-statement methods, spreading client files, failure modes |
| `STANDARDS.md` | Colors, number formats, signs, sheet structure, required checks, sources, naming |
| `MODEL_ANATOMY.md` | What each part of a model means, how DCF, three statements and LBO connect, what moves when an input changes, why things sit where they do |
| `EDITING_MODELS.md` | The edit loop (map, trace, plan, edit a copy, recalculate, what changed, audit, log), each kind of edit and where it goes, structural edits, other people's models |
| `FORMATTING_AND_TEMPLATES.md` | House format, working to a company template, when to use conditional formatting and how, number formats by kind, print |
| `tools/modelmap.py` | `map` (the whole workbook on one page), `trace` (precedents and dependents), `whatif` (change inputs, see every value that moved), `diff` (two versions, including formulas pasted over with numbers), `style` and `restyle` (read a company template's look and apply it by cell role) |
| `tools/modelkit.py` | Builds a DCF or an LBO workbook from an inputs JSON. Every computed cell is a formula |
| `tools/verify.py` | Recomputes a modelkit DCF (each scenario) or LBO in plain Python and compares with the workbook |
| `tools/modelaudit.py` | Audits any workbook: formula errors, broken rows, hardcodes, color convention, formats, external links, volatile and unsupported functions, failing checks |
| `tools/selftest.sh` | Builds, recalculates, verifies and audits both examples, confirms the auditor catches planted faults, and tests map, trace, whatif, diff, style and restyle |
| `tests/` | A stand-in company template for the style test |
| `examples/` | Example inputs and the workbooks built from them (`Example_DCF.xlsx`, `Example_LBO.xlsx`). The numbers are illustrative |

## Inputs JSON

### DCF (`modelkit.py dcf`)

| Field | Meaning |
| --- | --- |
| `company`, `currency`, `unit`, `valuation_date`, `base_year` | Labels; `base_year` is the last actual year |
| `price`, `shares` | Current share price and diluted shares |
| `base_revenue`, `base_nwc` | Last actual revenue and net working capital |
| `tax_rate` | Fraction |
| `stub` | Fraction of the first projection year after the valuation date (1 = full year) |
| `mid_year` | true or false |
| `scenarios` | Exactly three named scenarios (first is the default), each with yearly lists of equal length: `growth`, `ebitda_margin`, `da_pct`, `capex_pct`, `nwc_pct` |
| `wacc` | `rf`, `beta`, `erp`, `crp`, `size`, `kd` (pre-tax), `debt_weight` (D/V); optional `*_note` strings become cell comments |
| `terminal` | `g`, `exit_multiple`, `method` ("growth" or "exit") |
| `bridge` | `debt`, `leases`, `cash`, `nci`, `other` |
| `sens` | Optional steps: `wacc_step`, `g_step`, `mult_step` |
| `tv_share_limit` | Optional; default 0.85 |
| `sources` | List of `{input, source, url}` rows for the Sources sheet |
| `notes` | Optional comments on general inputs (`price`, `shares`, `tax_rate` ...) |

### LBO (`modelkit.py lbo`)

| Field | Meaning |
| --- | --- |
| `company`, `currency`, `unit`, `base_year`, `hold_years` | Labels and hold period |
| `base_revenue`, `base_ebitda`, `base_nwc` | Entry-year actuals (EBITDA is the entry and debt-sizing basis) |
| `entry_multiple`, `exit_multiple`, `fees_pct`, `min_cash`, `tax_rate`, `cash_rate` | Transaction and operating assumptions |
| `tranches` | One to four, senior first: `name`, `x_ebitda`, `rate`, `amort` (% of original per year), `sweep` (true or false) |
| `operating` | Yearly lists for the hold: `growth`, `ebitda_margin`, `da_pct`, `capex_pct`, `nwc_pct` |
| `sens_step` | Step for the entry and exit multiple grid |

## What the tools cover, and what they don't

- `modelkit` generates single-entity FCFF DCFs and LBOs with interest on opening balances. Segment builds, average-balance interest, revolvers, PIK, dividends during the hold and full three-statement integration are built by hand on top, following `STANDARDS.md`. The playbook gives the method for each.
- `verify.py` covers models built by `modelkit`. For hand-built models, write the same kind of recomputation (the playbook says how).
- `modelaudit.py` and `modelmap.py` work on any .xlsx, including clients' files and company templates.

## Requirements

Python 3 with `openpyxl`; LibreOffice; the xlsx skill's `recalc.py`, found through `XLSX_RECALC`, the kit's `third_party/xlsx/`, or `/mnt/skills/public/xlsx/scripts/`. All are present in a Claude cloud session.
