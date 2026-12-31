# Model standards

Every model follows these rules unless the user says otherwise or the client's file already does something else. When editing a client's model, its conventions win: find its input cells (a distinct font color or fill marks them), write only there, and leave its formulas alone.

## Colors

| Element | Font | Fill |
| --- | --- | --- |
| Typed input or scenario lever | Blue (0, 0, 255) | None |
| Key judgment input the reviewer must look at (beta, ERP, risk-free, terminal growth, multiples) | Blue | Yellow (255, 255, 0) |
| Calculation | Black | None |
| Pure link to another sheet (`=Inputs!B5`) | Green (0, 128, 0) | None |
| Link to another workbook (avoid) | Red (255, 0, 0) | None |
| Headline outputs | Black or green, bold | Light green (E2EFDA) |
| Section headers | White, bold | Dark blue (1F3864) |

Font: Arial 10 throughout; sheet titles Arial 14 bold; a grey italic subtitle under each title naming the unit and how to read the sheet.

## Numbers

| Type | Format | Example |
| --- | --- | --- |
| Currency amounts | `#,##0.0;(#,##0.0);"-"` with the unit in the header or subtitle ("EGP mn") | 1,234.5 / (1,234.5) / - |
| Per share | `#,##0.00` | 12.55 |
| Percentages | `0.0%`, stored as fractions | 0.15 shows 15.0% |
| Multiples | `0.0"x"` | 7.5x |
| Years | Text | "2026E", "2025A" |
| Check values | `0.000000` for differences | 0.000000 |

Negatives in parentheses, zeros as a dash. Every formula cell gets an explicit format: nothing is left in General.

## Signs

Income and assets positive; costs, cash outflows (capex, increase in working capital, repayments) negative. Totals are plain sums of the lines above them, so the signs do the work and no formula subtracts a line that is already negative.

## Structure

- **Sheet order** of a large model (a small job has the answer and its working on one or two sheets, sources beside the inputs, checks under the working): Summary, Inputs, calculation sheets, Sensitivity, Checks, Sources.
- **Inputs** only on the Inputs sheet, one per labeled cell, each with a unit and, where it came from somewhere, a note and a Sources row.
- **Timeline:** one header row of years per calculation sheet, in the same columns on every sheet. Historical columns before projection columns, labeled A and E.
- **One formula per row.** The same formula shape in every projection column of a row. Exceptions (the first projection year) are written as a condition inside the one formula (`IF(year=1, ...)`), not as a different formula.
- **No numbers inside formulas** except 0, 1 and unit conversions (12, 100, 365, 1000). Everything else is an input cell.
- **Scenarios:** each driver has one row per scenario on Inputs; the calculation sheet picks with `CHOOSE(selector, ...)`. One selector cell drives everything.
- **No circular references** unless asked; then an iteration setting plus a breaker cell.
- **Functions:** Excel-2007-era ones (`SUMIFS`, `INDEX`, `MATCH`, `IFERROR`, `SUMPRODUCT`, `CHOOSE`) calculate everywhere; use a newer function (`XLOOKUP`, `LET`, `FILTER`, `SORT`, `UNIQUE`, `TEXTJOIN`...) when this computer calculates it and the person's Excel is new enough. For a file meant for older Excel, or when that isn't known, stay with the older ones. How to see it and how to write one: PLAYBOOK, "Newer functions". No volatile functions, no data tables.
- **Freeze panes** below the timeline and right of the labels.
- **Page setup:** landscape, fit to page, so the PDF check is readable.

## Checks sheet

Each check is one row: a plain-words description, a live value, a status (1 = pass), and, where a threshold applies, the threshold as a blue input cell. The overall flag is `=MIN(status range)` and is linked on the Summary.

Required checks:

| Model | Checks |
| --- | --- |
| Every model | Scenario selector valid; revenue row equals prior x (1 + growth); no negative revenue |
| DCF | WACC above terminal growth; capital weights sum to 100%; FCFF identity; sensitivity centers equal the model; TV share of EV within a limit |
| LBO | Sources equal uses; sponsor equity positive; cash never below minimum; no negative tranche balance; cash roll-forward ties; IRR formula equals `IRR()` of the cash flows; sensitivity center equals base |
| Three statements | Assets = liabilities + equity in every period; cash flow closing cash = balance sheet cash; retained earnings roll forward; PP&E roll-forward; debt roll-forward |

## Sources sheet

One row per hardcoded input: the input, its source (document, page, date) or "judgment" with the reasoning, and a link. A reviewer must be able to trace any input in under a minute.

## Naming

Files: `<Company> <Model type> <vN>.xlsx` (for example `Acme DCF Model v2.xlsx`). Sheets: short words, no special characters except spaces and `&`. Quote sheet names with spaces in references (`='Sources & Uses'!B5`).
