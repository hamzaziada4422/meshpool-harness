# Real statements, cell by cell

Before the change (the tree at the C6b merge, same files, same model): Beltone pages 4, 5 and 8: 143 correct, 102 yellow, 0 wrong, 11 missing
(the spread tool itself crashed on the cash flow page before the fix); ORWE FY2011: balance sheet 61 correct and 14 yellow, income statement page not
found (45 printed numbers missing); ORWE FY2025: 189 correct, 8 yellow, 0 wrong.

## The DCF path on ORWE FY2025 (`testkit/ocr/real_dcf.py`, the tool `dcf_from_scanned`, recalculated with LibreOffice)

- The 12 income statement inputs the DCF reads (net sales, cost of sales, gross profit, profit before tax, income tax, profit after tax, both years)
  all equal the printed numbers. All 52 numbers on the Historicals tab equal a printed number of the right statement and year.
- The Inputs tab links to Historicals: revenue FY2025 26,622.797999 million, tax rate 14.2 percent (375,071,030 over 2,638,470,903), depreciation and
  capex shares of revenue, all formulas. Net margin 8.5 percent (FY2025) and 10.5 percent (FY2024).
- The Checks tab: 28 of 28 structural checks pass (every printed total against its lines, balance sheet balances, DCF terminal growth below the cost of
  capital, grid centre equals base value). One more row says "10 numbers were hard to read (yellow cells); confirm them": a review prompt, not a failure,
  and all 10 of those numbers are right.
- Two DCF bugs were found by this run and fixed: profit before income tax was read as the tax line (tax rate 100 percent), and a total on the comprehensive
  income page was read as profit (net margin 22.7 percent).
- Not in scope and still placeholders (the tool says so): the cost of capital and growth. Debt, cash and share count show "not read".

## One live run on the real model (deepseek-v4.1-flash through llm.meshpool.ai), a fresh chat: "spread these statements into Excel"

The Beltone Arabic scan (67 pages) was in the folder. Tools called: `exec_command` (ls), `read_financials` three times (the first two answered "Still reading the
pages" with a progress line, the third returned the statements), `spread_from_scanned` once. The reply: "Your statements are in Excel at
`BTFH_consolidated_FY2025_statements.xlsx`. 305 numbers were hard to read; they're highlighted in yellow, so please check them against pages 4, 5, 7 and 8."
Workbook against the truth for the three statements (256 printed numbers): 142 correct, 92 yellow and right, 11 yellow and different, 0 wrong, 11 missing.
It took about 21 minutes (some pages were already cached from the aborted earlier attempt in the same folder) and 7 model turns for the chat (about 2 cents of chat model cost; the page reads are extra).
An earlier live run, before the tool could answer "still reading", failed twice with "no reply within 330 s" on `read_financials` and the agent read the pages with
tesseract in the shell instead (a worse result and a slow one); that is why the tools now keep working in the server and answer "still reading" (change X in the log).

## The synthetic sets (mean of 2 runs; label / value / sign_scale / ties; cells confidently wrong)

| Set | Before | After |
|---|---|---|
| dev (546 cells per run) | 96.5 / 90.1 / 99.6 / 96.5; 1.4 percent (3 and 12 cells) | 96.5 / 87.7 / 99.6 / 96.0; 1.2 percent (2 and 11) |
| old held-out (736) | 95.5 / 80.5 / 95.9 / 92.8; 6.5 percent (57 and 38) | 95.5 / 83.3 / 98.8 / 91.9; 2.7 percent (20 and 20) |
| new held-out, 30 pages, seed 7703 (920) | 95.4 / 88.4 / 99.7 / 96.0; 2.3 percent (16 and 26) | 95.4 / 87.1 / 99.7 / 96.1; 2.2 percent (18 and 23) |

The standard Arabic balance sheet of the old held-out set (the thousands-mark page): 0 correct and 19 confidently wrong before, 30 correct and 0 wrong after.
The new held-out set had no such page, so the fix is neutral there. Worse after the change: value on dev and on the new set, ties on the old held-out set,
and one new-set page (the Arabic cash flow `k14`) went from 10 or 12 correct cells to 1 or 2 because its columns print the marks inconsistently and such a column is
yellow by design. Still wrong, unfixed: shared digit slips (every look reads the same wrong digit), and the perspective page `h21` whose year headings run in the
other order from its numbers.

Made by `testkit/ocr/real_workbook.py` (the office tool `spread_from_scanned` run on each file, then every blue input of the Spread
sheet read back from the saved workbook and compared with the typed-in truth in `truth_*.json`) and `testkit/ocr/real_results_md.py`.

- **correct**: confident and equal to the printed number.
- **yellow, right**: marked unsure and the number is right (the reader was not sure, the number was fine).
- **yellow, differs**: marked unsure and the number differs from the printed one (the flag did its job).
- **WRONG**: confident and different. The worst outcome.
- **missing**: a printed number with no input in the workbook.

A cost printed without brackets is kept as printed and subtracted by the workbook's formula; it counts as correct when it equals
the printed number. The English line names are the truth file's labels; the workbook carries the label as printed.

| File | Printed numbers | Correct | Yellow, right | Yellow, differs | Wrong | Missing |
|---|---:|---:|---:|---:|---:|---:|
| Beltone FY2025, Arabic scan (pages 4, 5 and 8) | 256 | 149 | 82 | 12 | 0 | 13 |
| ORWE FY2025, English scan | 197 | 187 | 10 | 0 | 0 | 0 |
| ORWE FY2011, Arabic scan with a poor text layer | 120 | 104 | 15 | 1 | 0 | 0 |

## Beltone FY2025, Arabic scan (pages 4, 5 and 8)

Amounts in thousand EGP. Years across: 2025, 2024. One row per printed number.

### Balance sheet: 80 correct, 7 yellow and right, 0 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Intangible assets & goodwill | 2025 | 411,516 | 411,516 | correct |
| Intangible assets & goodwill | 2024 | 416,214 | 416,214 | correct |
| Fixed assets and right of use | 2025 | 2,800,512 | 2,800,512 | correct |
| Fixed assets and right of use | 2024 | 2,243,862 | 2,243,862 | correct |
| Investments in associates & JV | 2025 | 36,105 | 36,105 | yellow, right |
| Investments in associates & JV | 2024 | 1,717 | 1,717 | correct |
| Financial assets at FVOCI | 2025 | 140,174 | 140,174 | correct |
| Financial assets at FVOCI | 2024 | 77,716 | 77,716 | correct |
| Investment property | 2025 | 943,930 | 943,930 | correct |
| Investment property | 2024 | 395,492 | 395,492 | correct |
| Other assets (non-current) | 2025 | 124,208 | 124,208 | correct |
| Other assets (non-current) | 2024 | 34,732 | 34,732 | correct |
| Deferred tax assets | 2025 | 94,307 | 94,307 | correct |
| Deferred tax assets | 2024 | 7,810 | 7,810 | correct |
| Receivables (non-current) | 2025 | 19,993,598 | 19,993,598 | correct |
| Receivables (non-current) | 2024 | 14,636,485 | 14,636,485 | yellow, right |
| Payments under investment | 2025 | 120,617 | 120,617 | correct |
| Payments under investment | 2024 | 37,626 | 37,626 | correct |
| Total non-current assets | 2025 | 24,664,967 | 24,664,967 | correct |
| Total non-current assets | 2024 | 17,851,654 | 17,851,654 | correct |
| Receivables (current) | 2025 | 17,987,623 | 17,987,623 | correct |
| Receivables (current) | 2024 | 11,451,122 | 11,451,122 | yellow, right |
| Inventory | 2025 | 198,099 | 198,099 | correct |
| Inventory | 2024 | 118,062 | 118,062 | correct |
| Other assets (current) | 2025 | 987,350 | 987,350 | correct |
| Other assets (current) | 2024 | 272,510 | 272,510 | correct |
| Investments at amortized cost - Treasury bills | 2025 | 154,884 | 154,884 | correct |
| Investments at amortized cost - Treasury bills | 2024 | 120,162 | 120,162 | correct |
| Due from related parties | 2025 | 23,738 | 23,738 | correct |
| Due from related parties | 2024 | 11 | 11 | correct |
| Financial assets at FVTPL | 2025 | 745,941 | 745,941 | correct |
| Financial assets at FVTPL | 2024 | 384,477 | 384,477 | yellow, right |
| Cash and cash equivalents | 2025 | 8,099,432 | 8,099,432 | yellow, right |
| Cash and cash equivalents | 2024 | 3,457,280 | 3,457,280 | yellow, right |
| Due from MCDR | 2025 | 101,385 | 101,385 | correct |
| Due from MCDR | 2024 | 91,968 | 91,968 | yellow, right |
| Assets held for sale | 2025 | 60,338 | 60,338 | correct |
| Total current assets | 2025 | 28,358,790 | 28,358,790 | correct |
| Total current assets | 2024 | 15,895,592 | 15,895,592 | correct |
| Total assets | 2025 | 53,023,757 | 53,023,757 | correct |
| Total assets | 2024 | 33,747,246 | 33,747,246 | correct |
| Capital | 2025 | 21,436,214 | 21,436,214 | correct |
| Capital | 2024 | 10,926,957 | 10,926,957 | correct |
| ESOP shares | 2025 | -1,071,805 | -1,071,805 | correct |
| ESOP shares | 2024 | -171,217 | -171,217 | correct |
| Reserves | 2025 | 735,379 | 735,379 | correct |
| Reserves | 2024 | 503,430 | 503,430 | correct |
| Retained earnings | 2025 | 2,153,659 | 2,153,659 | correct |
| Retained earnings | 2024 | 1,031,147 | 1,031,147 | correct |
| Equity attributable to shareholders of the parent | 2025 | 23,253,447 | 23,253,447 | correct |
| Equity attributable to shareholders of the parent | 2024 | 12,290,317 | 12,290,317 | correct |
| Non-controlling interest | 2025 | 245,894 | 245,894 | correct |
| Non-controlling interest | 2024 | 182,923 | 182,923 | correct |
| Total shareholders equity | 2025 | 23,499,341 | 23,499,341 | correct |
| Total shareholders equity | 2024 | 12,473,240 | 12,473,240 | correct |
| Lease liability (non-current) | 2025 | 264,553 | 264,553 | correct |
| Lease liability (non-current) | 2024 | 156,842 | 156,842 | correct |
| Contractual obligations - fixed assets (non-current) | 2025 | 87,052 | 87,052 | correct |
| Contractual obligations - fixed assets (non-current) | 2024 | 349,816 | 349,816 | correct |
| Credit facilities (non-current) | 2025 | 11,381,375 | 11,381,375 | correct |
| Credit facilities (non-current) | 2024 | 9,313,790 | 9,313,790 | correct |
| Shareholder loans | 2025 | 4,221,725 | 4,221,725 | correct |
| Shareholder loans | 2024 | 2,741,294 | 2,741,294 | correct |
| Total non-current liabilities | 2025 | 15,954,705 | 15,954,705 | correct |
| Total non-current liabilities | 2024 | 12,561,742 | 12,561,742 | correct |
| Credit facilities (current) | 2025 | 9,638,535 | 9,638,535 | correct |
| Credit facilities (current) | 2024 | 6,003,389 | 6,003,389 | correct |
| Trade payables | 2025 | 1,391,437 | 1,391,437 | correct |
| Trade payables | 2024 | 1,051,527 | 1,051,527 | correct |
| Provisions | 2025 | 33,265 | 33,265 | correct |
| Provisions | 2024 | 44,951 | 44,951 | correct |
| Due to related party | 2025 | 17,283 | 17,283 | correct |
| Due to related party | 2024 | 1,370 | 1,370 | correct |
| Current income tax liability | 2025 | 508,069 | 508,069 | correct |
| Current income tax liability | 2024 | 465,059 | 465,059 | correct |
| Lease liability (current) | 2025 | 72,549 | 72,549 | correct |
| Lease liability (current) | 2024 | 50,960 | 50,960 | correct |
| Contractual obligations - fixed assets (current) | 2025 | 13,563 | 13,563 | correct |
| Contractual obligations - fixed assets (current) | 2024 | 111,537 | 111,537 | correct |
| Other liabilities | 2025 | 1,895,010 | 1,895,010 | correct |
| Other liabilities | 2024 | 983,471 | 983,471 | correct |
| Total current liabilities | 2025 | 13,569,711 | 13,569,711 | correct |
| Total current liabilities | 2024 | 8,712,264 | 8,712,264 | correct |
| Total liabilities | 2025 | 29,524,416 | 29,524,416 | correct |
| Total liabilities | 2024 | 21,274,006 | 21,274,006 | correct |
| Total shareholders equity and liabilities | 2025 | 53,023,757 | 53,023,757 | correct |
| Total shareholders equity and liabilities | 2024 | 33,747,246 | 33,747,246 | correct |

### Income statement: 49 correct, 4 yellow and right, 2 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Fees and commission | 2025 | 1,839,884 | 1,839,884 | correct |
| Fees and commission | 2024 | 1,065,078 | 1,065,078 | correct |
| Interest income | 2025 | 9,847,924 | 9,847,924 | correct |
| Interest income | 2024 | 5,741,278 | 5,741,278 | correct |
| Net sales | 2025 | 237,689 | 237,689 | yellow, right |
| Net sales | 2024 | 218,335 | 218,335 | yellow, right |
| Change in assets measured at fair value through P&L | 2025 | 153,592 | 153,592 | correct |
| Change in assets measured at fair value through P&L | 2024 | 145,951 | 145,951 | correct |
| Total Operating Revenues | 2025 | 12,079,089 | 12,079,089 | correct |
| Total Operating Revenues | 2024 | 7,170,642 | 7,170,642 | correct |
| Change in Investment Property measured at fair value | 2025 | 315,163 | 315,163 | correct |
| Other revenues | 2025 | 56,241 | 56,241 | correct |
| Other revenues | 2024 | 20,970 | 20,970 | correct |
| Net dividends received | 2025 | 26,456 | 26,456 | correct |
| Net dividends received | 2024 | 15,854 | 15,854 | correct |
| Securitization gains | 2025 | 709,457 | 709,457 | correct |
| Securitization gains | 2024 | 214,361 | 214,361 | correct |
| Provisions no longer required | 2025 | 27,844 | 27,844 | correct |
| Provisions no longer required | 2024 | 1,238 | 1,228 | yellow, differs |
| Gain of sale of equity investment measured at FVPL | 2025 | 7,258 | 7,258 | correct |
| Gain on acquisition of subsidiaries | 2024 | 1,362 | 1,362 | correct |
| Total Revenues | 2025 | 13,221,508 | 13,221,508 | correct |
| Total Revenues | 2024 | 7,424,427 | 7,424,427 | correct |
| Expected credit losses - Receivables | 2025 | -346,912 | -346,912 | correct |
| Expected credit losses - Receivables | 2024 | -79,995 | -79,995 | correct |
| Expected credit losses - Foreign currency | 2025 | -2,314 | -2,314 | correct |
| Share in (losses)/profit of associates & JV | 2025 | -3,027 | -3,027 | correct |
| Share in (losses)/profit of associates & JV | 2024 | 28 | 28 | correct |
| Loss of sale of investment in subsidiaries | 2025 | -11,745 | -11,745 | correct |
| Wages, salaries and equivalents | 2025 | -2,400,353 | -2,400,353 | correct |
| Wages, salaries and equivalents | 2024 | -1,480,350 | -1,480,350 | correct |
| Other operating expenses | 2025 | -1,797,289 | -1,797,289 | correct |
| Other operating expenses | 2024 | -917,084 | -917,084 | correct |
| Intangible assets amortization | 2025 | -25,152 | -25,152 | correct |
| Intangible assets amortization | 2024 | -19,038 | -19,038 | correct |
| Fixed assets depreciation and right of use assets amortization | 2025 | -150,267 | -150,267 | correct |
| Fixed assets depreciation and right of use assets amortization | 2024 | -55,853 | -55,853 | correct |
| Impairment in financial assets - Receivables | 2025 | -145,116 | -145,116 | correct |
| Impairment in financial assets held for sale | 2025 | -11,853 | -11,853 | correct |
| Provisions formed | 2025 | -21,428 | -21,428 | correct |
| Provisions formed | 2024 | -33,256 | -33,256 | correct |
| Foreign currency exchange | 2025 | -526,517 | -526,517 | correct |
| Foreign currency exchange | 2024 | 341,160 | 341,160 | correct |
| Interest expenses | 2025 | -5,909,956 | -5,909,956 | correct |
| Interest expenses | 2024 | -2,943,679 | -2,943,676 | yellow, differs |
| Net profit for the year before tax | 2025 | 1,869,579 | 1,869,579 | correct |
| Net profit for the year before tax | 2024 | 2,236,360 | 2,236,360 | correct |
| Income tax expense | 2025 | -426,878 | -426,878 | correct |
| Income tax expense | 2024 | -451,276 | -451,276 | correct |
| Net profit for the year after tax | 2025 | 1,442,701 | 1,442,701 | yellow, right |
| Net profit for the year after tax | 2024 | 1,785,084 | 1,785,084 | yellow, right |
| Shareholders of the parent company | 2025 | 1,347,050 | 1,347,050 | correct |
| Shareholders of the parent company | 2024 | 1,702,239 | 1,702,239 | correct |
| Non-controlling interest | 2025 | 95,651 | 95,651 | correct |
| Non-controlling interest | 2024 | 82,845 | 82,845 | correct |

### Cash flow statement: 20 correct, 71 yellow and right, 10 yellow and different, 0 wrong, 13 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Net profit for the year before tax | 2025 | 1,869,579 | 1,869,579 | yellow, right |
| Net profit for the year before tax | 2024 | 2,236,360 | 2,236,360 | yellow, right |
| Intangible assets amortization | 2025 | 25,152 | 25,152 | yellow, right |
| Intangible assets amortization | 2024 | 19,038 | 19,038 | yellow, right |
| Fixed assets depreciation and ROU amortization | 2025 | 150,267 | 150,267 | yellow, right |
| Fixed assets depreciation and ROU amortization | 2024 | 55,853 | 55,853 | yellow, right |
| Expected credit losses - Receivables | 2025 | 346,912 |  | missing |
| Expected credit losses - Receivables | 2024 | 79,995 |  | missing |
| Expected credit loss - foreign currencies | 2025 | 2,314 | 2,314 | yellow, right |
| Interest on banks | 2025 | -589,806 | -589,806 | yellow, right |
| Interest on banks | 2024 | -349,990 | -349,990 | yellow, right |
| Return on treasury bills | 2025 | -52,356 | -52,356 | yellow, right |
| Return on treasury bills | 2024 | -21,180 | -21,180 | yellow, right |
| Return on money market fund | 2025 | -320,437 | -320,437 | yellow, right |
| Return on money market fund | 2024 | -135,931 | -135,931 | yellow, right |
| Financing costs - credit facilities | 2025 | 5,112,999 |  | missing |
| Financing costs - credit facilities | 2024 | 2,681,995 |  | missing |
| Financing costs - long term loans | 2025 | 472,639 | 472,639 | yellow, right |
| Financing costs - long term loans | 2024 | 177,519 | 177,519 | yellow, right |
| Interest from lease liability | 2025 | 73,709 | 73,709 | yellow, right |
| Interest from lease liability | 2024 | 21,696 | 21,696 | yellow, right |
| Interest on credit facilities from sale and lease back | 2025 | 153,940 | 153,940 | yellow, right |
| Interest on credit facilities from sale and lease back | 2024 | 55,327 | 55,327 | yellow, right |
| Interest on contractual obligations | 2025 | 74,190 |  | missing |
| Fees on obtaining facilities | 2025 | 22,479 | 22,479 | yellow, right |
| Fees on obtaining facilities | 2024 | 7,143 | 7,143 | yellow, right |
| Dividends distribution | 2024 | -15,584 | -15,584 | yellow, right |
| Share in (losses)/profit of associates | 2025 | 3,027 | 3,027 | yellow, right |
| Share in (losses)/profit of associates | 2024 | -28 | -28 | yellow, right |
| Losses on sale of fixed asset | 2024 | -1,707 | -1,707 | yellow, right |
| Revaluation in investment measured at FV through P&L | 2025 | -153,592 | -153,562 | yellow, differs |
| Revaluation in investment measured at FV through P&L | 2024 | -145,951 | -145,951 | yellow, right |
| Change in investment property measured at FV | 2025 | -315,163 | -315,163 | yellow, right |
| Provision formed | 2025 | 21,428 | 21,428 | yellow, right |
| Provision formed | 2024 | 33,256 | 33,256 | yellow, right |
| Reversal of provisions | 2025 | -27,844 | -27,844 | yellow, right |
| Reversal of provisions | 2024 | -1,238 | -1,238 | yellow, right |
| Operating profit before working capital changes | 2025 | 6,869,437 | 6,869,437 | yellow, right |
| Operating profit before working capital changes | 2024 | 4,696,573 | 4,666,563 | yellow, differs |
| Change in receivables | 2025 | -12,240,526 | -12,240,526 | yellow, right |
| Change in receivables | 2024 | -13,525,972 | -13,525,972 | yellow, right |
| Change in inventory | 2025 | -80,037 | -80,037 | yellow, right |
| Change in inventory | 2024 | -25,008 | -25,008 | correct |
| Change in investments at FV through P&L | 2025 | -361,464 | -361,464 | yellow, right |
| Change in investments at FV through P&L | 2024 | -134,649 | -134,649 | yellow, right |
| MCDR settlement | 2025 | -9,417 |  | missing |
| MCDR settlement | 2024 | -22,848 |  | missing |
| Change in other assets | 2025 | -1,236,920 | -1,236,920 | yellow, right |
| Change in other assets | 2024 | -71,750 | -71,750 | correct |
| Change in other liabilities | 2025 | 984,519 | 984,519 | yellow, right |
| Change in other liabilities | 2024 | 337,061 | 337,601 | yellow, differs |
| Assets held for sale | 2025 | -60,338 |  | missing |
| Trade payables | 2025 | 339,910 | 339,910 | yellow, right |
| Trade payables | 2024 | 512,019 | 512,019 | correct |
| Due to related parties | 2025 | 15,913 | 15,913 | yellow, right |
| Due to related parties | 2024 | -106 | -106 | correct |
| Due from related parties | 2025 | -23,727 | -23,727 | yellow, right |
| Provisions | 2025 | -5,270 | -5,270 | yellow, right |
| Provisions | 2024 | -5,214 | -5,214 | correct |
| Cash used in operating activities | 2025 | -5,807,920 | -5,807,920 | yellow, right |
| Cash used in operating activities | 2024 | -8,239,894 | -8,239,894 | yellow, right |
| Proceeds from credit interest | 2025 | 589,806 | 589,806 | yellow, right |
| Proceeds from credit interest | 2024 | 343,819 | 343,819 | yellow, right |
| Return on money market fund (received) | 2025 | 320,437 | 320,437 | yellow, right |
| Return on money market fund (received) | 2024 | 135,931 | 135,931 | yellow, right |
| Return on treasury bills (received) | 2025 | 52,356 | 52,356 | yellow, right |
| Return on treasury bills (received) | 2024 | 21,180 | 21,180 | correct |
| Interest expenses paid | 2025 | -5,301,179 | -5,301,179 | yellow, right |
| Interest expenses paid | 2024 | -2,540,187 | -125,264 | yellow, differs |
| Payments for income tax | 2025 | -460,860 |  | missing |
| Payments for income tax | 2024 | -135,324 |  | missing |
| Net cash used in operating activities | 2025 | -10,607,360 | -10,607,360 | yellow, right |
| Net cash used in operating activities | 2024 | -10,414,475 | -10,414,475 | yellow, right |
| Payments for purchase of fixed assets | 2025 | -658,033 | -658,023 | yellow, differs |
| Payments for purchase of fixed assets | 2024 | -985,734 | -985,734 | correct |
| Proceeds from sale of fixed assets | 2025 | 4,655 | 4,655 | yellow, right |
| Proceeds from sale of fixed assets | 2024 | 5,720 | 5,720 | yellow, right |
| Payments from treasury bills | 2024 | 15,584 |  | missing |
| Payment for purchase of intangible assets | 2025 | -4,600 |  | missing |
| Payment for purchase of intangible assets | 2024 | -65,692 |  | missing |
| Proceeds from dividends distribution | 2025 | 556 | 556 | yellow, right |
| Payments for contractual obligations | 2025 | -528,203 | -568,203 | yellow, differs |
| Payments for contractual obligations | 2024 | -91,299 | -91,299 | yellow, right |
| Payment for investment in joint venture | 2025 | -37,500 | -37,500 | yellow, right |
| Payments under investments | 2025 | -120,617 | -120,617 | yellow, right |
| Payments under investments | 2024 | -37,376 | -37,376 | yellow, right |
| Payments for FA at FVOCI | 2025 | -23,045 | -23,045 | yellow, right |
| Proceeds from sale of FA at FVOCI | 2025 | 4,732 | 4,723 | yellow, differs |
| Proceeds from sale of FA at FVOCI | 2024 | 56,236 | 56,236 | correct |
| Net cash used in investing activities | 2025 | -1,362,055 | -1,362,055 | yellow, right |
| Net cash used in investing activities | 2024 | -1,102,561 | -1,102,561 | correct |
| Proceeds from capital increase | 2025 | 9,608,669 | 9,608,669 | correct |
| Payment for dividends distribution | 2025 | -74,074 | -74,074 | correct |
| Payments for lease liability | 2025 | -91,040 | -91,040 | correct |
| Payments for lease liability | 2024 | -69,106 | -69,106 | yellow, right |
| Proceeds for shareholder loan | 2025 | 1,480,431 | 1,480,431 | correct |
| Proceeds for shareholder loan | 2024 | 2,563,775 | 2,563,775 | yellow, right |
| Drawdowns from credit facilities | 2025 | 29,896,613 | 29,896,613 | correct |
| Drawdowns from credit facilities | 2024 | 10,123,919 | 10,123,919 | yellow, right |
| Repayments of credit facilities | 2025 | -24,193,882 | -24,193,882 | correct |
| Repayments of credit facilities | 2024 | -839,278 | -839,278 | yellow, right |
| Payments for sale and lease back contract | 2025 | -74,525 | -74,525 | correct |
| Payments for sale and lease back contract | 2024 | -55,327 | -55,327 | yellow, right |
| Net cash generated from financing activities | 2025 | 16,552,192 | 16,552,192 | correct |
| Net cash generated from financing activities | 2024 | 11,723,983 | 11,723,983 | correct |
| Net change in cash and cash equivalents during the year | 2025 | 4,582,777 | 4,582,777 | yellow, right |
| Net change in cash and cash equivalents during the year | 2024 | 206,947 | 206,947 | correct |
| Cash acquired through business acquisition | 2025 | 132,441 | 132,441 | correct |
| Foreign currency translation differences | 2025 | -35,496 | -35,461 | yellow, differs |
| Foreign currency translation differences | 2024 | -35,841 | -35,841 | yellow, right |
| Cash and cash equivalents at the beginning of the year | 2025 | 3,577,442 | 3,575,424 | yellow, differs |
| Cash and cash equivalents at the beginning of the year | 2024 | 3,406,336 | 3,406,336 | yellow, right |
| Cash and cash equivalents at the end of the year | 2025 | 8,257,164 | 8,255,164 | yellow, differs |
| Cash and cash equivalents at the end of the year | 2024 | 3,577,442 | 3,577,442 | yellow, right |

## ORWE FY2025, English scan

Amounts in whole EGP. Years across: 2025, 2024. One row per printed number.

### Balance sheet: 71 correct, 4 yellow and right, 0 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Fixed assets | 2025 | 8,145,992,227 | 8,145,992,227 | correct |
| Fixed assets | 2024 | 8,898,631,092 | 8,898,631,092 | correct |
| Projects in progress | 2025 | 432,892,831 | 432,892,831 | correct |
| Projects in progress | 2024 | 364,395,705 | 364,395,705 | correct |
| Right of use assets | 2025 | 518,695,424 | 518,695,424 | correct |
| Right of use assets | 2024 | 540,749,442 | 540,749,442 | correct |
| Deferred tax assets | 2025 | 8,110,231 | 8,110,231 | correct |
| Deferred tax assets | 2024 | 57,080,859 | 57,080,859 | correct |
| Investments at fair value through other comprehensive income | 2025 | 1,010,593,966 | 1,010,593,966 | correct |
| Investments at fair value through other comprehensive income | 2024 | 1,061,481,664 | 1,061,481,664 | correct |
| Total non current assets | 2025 | 10,116,284,679 | 10,116,284,679 | correct |
| Total non current assets | 2024 | 10,922,338,762 | 10,922,338,762 | correct |
| Inventory | 2025 | 10,152,672,252 | 10,152,672,252 | correct |
| Inventory | 2024 | 11,460,683,769 | 11,460,683,769 | correct |
| Trades and notes receivable | 2025 | 4,534,598,797 | 4,534,598,797 | correct |
| Trades and notes receivable | 2024 | 4,993,106,186 | 4,993,106,186 | correct |
| Debtors and other debit accounts | 2025 | 1,371,760,380 | 1,371,760,380 | correct |
| Debtors and other debit accounts | 2024 | 1,246,108,062 | 1,246,108,062 | correct |
| Assets held for sale | 2025 | 69,259,868 | 69,259,868 | correct |
| Assets held for sale | 2024 | 6,753,971 | 6,753,971 | correct |
| Treasury bills | 2025 | 805,438,717 | 805,438,717 | correct |
| Treasury bills | 2024 | 1,784,491,840 | 1,784,491,840 | correct |
| Financial assets at amortized cost | 2025 | 492,146,156 | 492,146,156 | correct |
| Financial assets at amortized cost | 2024 | 397,440,655 | 397,440,655 | correct |
| Financial assets at fair value through profit or loss | 2025 | 903,865,786 | 903,865,786 | correct |
| Cash at banks and on hand | 2025 | 4,632,540,191 | 4,632,540,191 | correct |
| Cash at banks and on hand | 2024 | 4,093,643,341 | 4,093,643,341 | correct |
| Total current assets | 2025 | 22,962,282,147 | 22,962,282,147 | correct |
| Total current assets | 2024 | 23,982,227,824 | 23,982,227,824 | correct |
| Total assets | 2025 | 33,078,566,826 | 33,078,566,826 | correct |
| Total assets | 2024 | 34,904,566,586 | 34,904,566,586 | correct |
| Issued and paid up capital | 2025 | 665,107,268 | 665,107,268 | correct |
| Issued and paid up capital | 2024 | 665,107,268 | 665,107,268 | correct |
| Reserves | 2025 | 1,534,111,447 | 1,534,111,447 | correct |
| Reserves | 2024 | 1,522,976,435 | 1,522,976,435 | correct |
| Retained earnings | 2025 | 2,482,016,283 | 2,482,016,283 | correct |
| Retained earnings | 2024 | 1,716,117,620 | 1,716,117,620 | correct |
| Net profit for the period / year | 2025 | 2,189,343,558 | 2,189,343,558 | yellow, right |
| Net profit for the period / year | 2024 | 2,192,283,305 | 2,192,283,305 | yellow, right |
| Exchange differences arising on translation of financial statements | 2025 | 11,995,255,064 | 11,995,255,064 | correct |
| Exchange differences arising on translation of financial statements | 2024 | 12,810,841,902 | 12,810,841,902 | correct |
| Total equity attributable to the parent company | 2025 | 18,865,833,620 | 18,865,833,620 | correct |
| Total equity attributable to the parent company | 2024 | 18,907,326,530 | 18,907,326,530 | correct |
| Non controlling interest | 2025 | 1,966,368,620 | 1,966,368,620 | correct |
| Non controlling interest | 2024 | 2,134,004,061 | 2,134,004,061 | correct |
| Total equity | 2025 | 20,832,202,240 | 20,832,202,240 | correct |
| Total equity | 2024 | 21,041,330,591 | 21,041,330,591 | correct |
| Long term loans | 2025 | 109,644,343 | 109,644,343 | correct |
| Long term loans | 2024 | 129,447,949 | 129,447,949 | correct |
| Lease contracts liabilities | 2025 | 443,662,340 | 443,662,340 | correct |
| Lease contracts liabilities | 2024 | 464,844,105 | 464,844,105 | correct |
| Total non current liabilities | 2025 | 553,306,683 | 553,306,683 | correct |
| Total non current liabilities | 2024 | 594,292,054 | 594,292,054 | correct |
| Provisions | 2025 | 241,136,369 | 241,136,369 | correct |
| Provisions | 2024 | 325,910,581 | 325,910,581 | correct |
| Banks-Credit accounts | 2025 | 6,613,356,814 | 6,613,356,814 | correct |
| Banks-Credit accounts | 2024 | 6,949,328,786 | 6,949,328,786 | correct |
| Lease contracts liabilities - current portion | 2025 | 182,414,674 | 182,414,674 | correct |
| Lease contracts liabilities - current portion | 2024 | 159,721,246 | 159,721,246 | correct |
| Long term liabilities - current portion | 2025 | 120,075,884 | 120,075,884 | correct |
| Long term liabilities - current portion | 2024 | 348,674,461 | 348,674,461 | correct |
| Trades and notes payable | 2025 | 2,792,638,925 | 2,792,638,925 | correct |
| Trades and notes payable | 2024 | 3,430,377,678 | 3,430,377,678 | correct |
| Dividends payable | 2025 | 171,431,033 | 171,431,033 | correct |
| Dividends payable | 2024 | 170,680,629 | 170,680,629 | correct |
| Creditors and other credit accounts | 2025 | 1,336,918,898 | 1,336,918,898 | correct |
| Creditors and other credit accounts | 2024 | 1,573,371,698 | 1,573,371,698 | correct |
| Tax payable | 2025 | 235,085,306 | 235,085,306 | correct |
| Tax payable | 2024 | 310,878,862 | 310,878,862 | correct |
| Total current liabilities | 2025 | 11,693,057,903 | 11,693,057,903 | correct |
| Total current liabilities | 2024 | 13,268,943,941 | 13,268,943,941 | correct |
| Total liabilities | 2025 | 12,246,364,586 | 12,246,364,586 | correct |
| Total liabilities | 2024 | 13,863,235,995 | 13,863,235,995 | correct |
| Total equity and liabilities | 2025 | 33,078,566,826 | 33,078,566,826 | yellow, right |
| Total equity and liabilities | 2024 | 34,904,566,586 | 34,904,566,586 | yellow, right |

### Income statement: 46 correct, 2 yellow and right, 0 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Net sales | 2025 | 26,622,797,999 | 26,622,797,999 | correct |
| Net sales | 2024 | 24,288,877,875 | 24,288,877,875 | correct |
| Cost of sales | 2025 | -23,272,535,382 | 23,272,535,382 | correct |
| Cost of sales | 2024 | -21,185,701,953 | 21,185,701,953 | correct |
| Gross profit | 2025 | 3,350,262,617 | 3,350,262,617 | correct |
| Gross profit | 2024 | 3,103,175,922 | 3,103,175,922 | correct |
| Financial investments income | 2025 | 18,508,874 | 18,508,874 | correct |
| Financial investments income | 2024 | 177,096,014 | 177,096,014 | correct |
| Capital gain | 2025 | 14,593,979 | 14,593,979 | correct |
| Capital gain | 2024 | 42,177,712 | 42,177,712 | correct |
| Other revenues | 2025 | 454,183,569 | 454,183,569 | correct |
| Other revenues | 2024 | 594,252,959 | 594,252,959 | correct |
| Treasury bills returns | 2025 | 430,930,850 | 430,930,850 | correct |
| Treasury bills returns | 2024 | 579,166,115 | 579,166,115 | correct |
| Financial assets at amortized cost - returns | 2025 | 131,952,040 | 131,952,040 | correct |
| Financial assets at amortized cost - returns | 2024 | 50,722,790 | 50,722,790 | correct |
| Gain on financial assets at fair value | 2025 | 918,596 | 918,596 | correct |
| Interest income | 2025 | 253,316,404 | 253,316,404 | correct |
| Interest income | 2024 | 216,179,494 | 216,179,494 | correct |
| Distribution expenses | 2025 | -299,019,544 | -299,019,544 | correct |
| Distribution expenses | 2024 | -254,754,592 | -254,754,592 | correct |
| General and administrative expenses | 2025 | -752,483,532 | -752,483,532 | correct |
| General and administrative expenses | 2024 | -630,066,477 | -630,066,477 | correct |
| Expected credit loss | 2025 | -253,260,437 | -253,260,437 | correct |
| Expected credit loss | 2024 | -24,331,700 | -24,331,700 | correct |
| Formed provisions and impairment | 2025 | -150,112,954 | -150,112,954 | correct |
| Formed provisions and impairment | 2024 | -145,206,693 | -145,206,693 | correct |
| Provision no longer | 2025 | 25,647,760 | 25,647,760 | correct |
| Finance expenses | 2025 | -535,526,807 | -535,526,807 | correct |
| Finance expenses | 2024 | -552,552,323 | -552,552,323 | correct |
| Foreign exchange differences | 2025 | -51,440,512 | -51,440,512 | correct |
| Foreign exchange differences | 2024 | -351,533,473 | -351,533,473 | correct |
| Net profit for the period before income tax | 2025 | 2,638,470,903 | 2,638,470,903 | correct |
| Net profit for the period before income tax | 2024 | 2,804,325,748 | 2,804,325,748 | correct |
| Current income tax | 2025 | -343,889,121 | -343,889,121 | correct |
| Current income tax | 2024 | -426,367,543 | -426,367,543 | correct |
| Deferred tax | 2025 | -31,181,909 | -31,181,909 | correct |
| Deferred tax | 2024 | 163,723,612 | 163,723,612 | correct |
| Income tax for the period | 2025 | -375,071,030 | -375,071,030 | correct |
| Income tax for the period | 2024 | -262,643,931 | -262,643,931 | correct |
| Net profit for the period after income tax | 2025 | 2,263,399,873 | 2,263,399,873 | yellow, right |
| Net profit for the period after income tax | 2024 | 2,541,681,817 | 2,541,681,817 | yellow, right |
| The parent company | 2025 | 2,189,343,558 | 2,189,343,558 | correct |
| The parent company | 2024 | 2,192,283,305 | 2,192,283,305 | correct |
| Non controlling interest | 2025 | 74,056,315 | 74,056,315 | correct |
| Non controlling interest | 2024 | 349,398,512 | 349,398,512 | correct |
| Basic earnings per share | 2025 | 3.02 | 3.02 | correct |
| Basic earnings per share | 2024 | 2.72 | 2.72 | correct |

### Cash flow statement: 70 correct, 4 yellow and right, 0 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Net profit for the period before income tax | 2025 | 2,638,470,903 | 2,638,470,903 | correct |
| Net profit for the period before income tax | 2024 | 2,804,325,748 | 2,804,325,748 | correct |
| Fixed assets depreciation | 2025 | 1,117,728,751 | 1,117,728,751 | correct |
| Fixed assets depreciation | 2024 | 1,159,905,573 | 1,159,905,573 | correct |
| Depreciation of right of use assets | 2025 | 159,152,334 | 159,152,334 | correct |
| Depreciation of right of use assets | 2024 | 135,886,499 | 135,886,499 | correct |
| Formed provisions and impairment | 2025 | 150,112,954 | 150,112,954 | correct |
| Formed provisions and impairment | 2024 | 145,206,693 | 145,206,693 | correct |
| Provision no longer | 2025 | -25,647,760 | -25,647,760 | correct |
| Expected credit loss | 2025 | 253,260,437 | 253,260,437 | yellow, right |
| Expected credit loss | 2024 | 24,331,700 | 24,331,700 | yellow, right |
| Interest income | 2025 | -253,316,404 | -253,316,404 | correct |
| Interest income | 2024 | -216,179,494 | -216,179,494 | correct |
| Finance expenses | 2025 | 535,526,807 | 535,526,807 | correct |
| Finance expenses | 2024 | 552,552,323 | 552,552,323 | correct |
| Treasury bills returns | 2025 | -430,930,850 | -430,930,850 | correct |
| Treasury bills returns | 2024 | -579,166,115 | -579,166,115 | correct |
| Financial investments revenues | 2025 | -18,508,874 | -18,508,874 | correct |
| Financial investments revenues | 2024 | -177,096,014 | -177,096,014 | correct |
| Capital (gain) | 2025 | -14,593,979 | -14,593,979 | correct |
| Capital (gain) | 2024 | -42,177,712 | -42,177,712 | correct |
| Operating profits before changes in working capital | 2025 | 4,111,254,319 | 4,111,254,319 | correct |
| Operating profits before changes in working capital | 2024 | 3,807,589,201 | 3,807,589,201 | correct |
| Inventory | 2025 | 837,490,316 | 837,490,316 | correct |
| Inventory | 2024 | -1,587,995,320 | -1,587,995,320 | correct |
| Trades and notes receivable and debit accounts | 2025 | -322,210,382 | -322,210,382 | correct |
| Trades and notes receivable and debit accounts | 2024 | 531,137,283 | 531,137,283 | correct |
| Trades and notes payable and credit accounts | 2025 | -733,475,436 | -733,475,436 | correct |
| Trades and notes payable and credit accounts | 2024 | -210,104,009 | -210,104,009 | correct |
| Cash flows provided by operating activities | 2025 | 3,893,058,817 | 3,893,058,817 | correct |
| Cash flows provided by operating activities | 2024 | 2,540,627,155 | 2,540,627,155 | correct |
| Proceeds from interest income | 2025 | 253,316,404 | 253,316,404 | correct |
| Proceeds from interest income | 2024 | 216,179,494 | 216,179,494 | correct |
| Finance expenses paid | 2025 | -535,526,807 | -535,526,807 | correct |
| Finance expenses paid | 2024 | -552,552,323 | -552,552,323 | correct |
| Income tax paid | 2025 | -419,682,681 | -419,682,681 | correct |
| Income tax paid | 2024 | -294,144,968 | -294,144,968 | correct |
| Net cash flows provided by operating activities | 2025 | 3,191,165,733 | 3,191,165,733 | correct |
| Net cash flows provided by operating activities | 2024 | 1,910,109,358 | 1,910,109,358 | correct |
| Payments for purchase of fixed assets and projects in progress | 2025 | -974,456,834 | -974,456,834 | correct |
| Payments for purchase of fixed assets and projects in progress | 2024 | -786,456,390 | -786,456,390 | correct |
| Proceeds from financial investments | 2025 | 18,508,874 | 18,508,874 | correct |
| Proceeds from financial investments | 2024 | 177,096,014 | 177,096,014 | correct |
| Payments for purchasing investments at fair value through profit | 2025 | 23,666,676 | 23,666,676 | correct |
| Payments for purchasing investments at fair value through profit | 2024 | 203,228,221 | 203,228,221 | correct |
| Proceeds from sale of fixed assets | 2025 | -903,865,786 | -903,865,786 | correct |
| Payments for purchase of treasury bills | 2025 | -1,569,427,386 | -1,569,427,386 | correct |
| Payments for purchase of treasury bills | 2024 | -3,400,940,400 | -3,400,940,400 | correct |
| Proceeds from treasury bills | 2025 | 3,051,710,806 | 3,051,710,806 | correct |
| Proceeds from treasury bills | 2024 | 3,986,944,473 | 3,986,944,473 | correct |
| Proceeds from financial assets at amortized cost | 2025 | -115,083,895 | -115,083,895 | correct |
| Proceeds from financial assets at amortized cost | 2024 | 585,917,957 | 585,917,957 | correct |
| Net cash flows provided by investing activities | 2025 | -468,947,545 | -468,947,545 | correct |
| Net cash flows provided by investing activities | 2024 | 765,789,875 | 765,789,875 | correct |
| Proceeds from banks-credit accounts | 2025 | -26,802,525 | -26,802,525 | correct |
| Proceeds from banks-credit accounts | 2024 | 1,010,700,401 | 1,010,700,401 | correct |
| Dividends paid and payments for non controlling interest | 2025 | -1,551,147,666 | -1,551,147,666 | correct |
| Dividends paid and payments for non controlling interest | 2024 | -1,073,370,212 | -1,073,370,212 | correct |
| Payment for lease contracts liabilities | 2025 | -135,342,858 | -135,342,858 | correct |
| Payment for lease contracts liabilities | 2024 | -112,105,018 | -112,105,018 | correct |
| Exchange differences arising from translation of financial statements | 2025 | 30,624,681 | 30,624,681 | correct |
| Exchange differences arising from translation of financial statements | 2024 | -903,662,644 | -903,662,644 | correct |
| Payment for long term loans | 2025 | -228,909,261 | -228,909,261 | correct |
| Payment for long term loans | 2024 | -197,547,166 | -197,547,166 | correct |
| Net cash flows used in financing activities | 2025 | -1,909,617,744 | -1,909,617,744 | correct |
| Net cash flows used in financing activities | 2024 | -1,275,984,639 | -1,275,984,639 | correct |
| Net change in cash and cash equivalents during the period | 2025 | 812,600,444 | 812,600,444 | correct |
| Net change in cash and cash equivalents during the period | 2024 | 1,399,914,594 | 1,399,914,594 | correct |
| Cash and cash equivalents at the beginning of the period | 2025 | 4,232,775,594 | 4,232,775,594 | yellow, right |
| Cash and cash equivalents at the beginning of the period | 2024 | 2,273,365,237 | 2,273,365,237 | yellow, right |
| Translation exchange differences related to cash and cash equivalents | 2025 | -201,101,511 | -201,101,511 | correct |
| Translation exchange differences related to cash and cash equivalents | 2024 | 559,495,763 | 559,495,763 | correct |
| Cash and cash equivalents at end of the period | 2025 | 4,844,274,527 | 4,844,274,527 | correct |
| Cash and cash equivalents at end of the period | 2024 | 4,232,775,594 | 4,232,775,594 | correct |

## ORWE FY2011, Arabic scan with a poor text layer

Amounts in whole EGP. Years across: 2011, 2010. One row per printed number.

### Balance sheet: 59 correct, 15 yellow and right, 1 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Fixed assets (net) | 2011 | 1,624,174,417 | 1,624,174,417 | correct |
| Fixed assets (net) | 2010 | 1,618,219,287 | 1,618,219,287 | correct |
| Projects in progress | 2011 | 625,807,357 | 625,807,357 | correct |
| Projects in progress | 2010 | 543,081,133 | 543,081,133 | correct |
| Investments in subsidiaries | 2011 | 39,997,000 | 39,997,000 | correct |
| Investments in subsidiaries | 2010 | 39,997,000 | 39,997,000 | correct |
| Available-for-sale financial investments | 2011 | 102,706,751 | 102,706,751 | correct |
| Available-for-sale financial investments | 2010 | 82,805,501 | 82,805,501 | correct |
| Paid on account of available-for-sale investments | 2010 | 19,901,250 | 19,901,250 | correct |
| Goodwill | 2011 | 696,835,970 | 696,835,970 | correct |
| Goodwill | 2010 | 696,835,970 | 696,835,970 | correct |
| Deferred tax assets | 2010 | 3,722,830 | 3,722,830 | correct |
| Total long-term assets | 2011 | 3,089,521,495 | 3,089,521,495 | correct |
| Total long-term assets | 2010 | 3,004,562,971 | 3,004,562,971 | correct |
| Inventory | 2011 | 1,813,592,469 | 1,813,592,469 | correct |
| Inventory | 2010 | 1,588,525,910 | 1,588,525,910 | correct |
| Customers and notes receivable | 2011 | 896,616,764 | 896,616,764 | correct |
| Customers and notes receivable | 2010 | 805,653,189 | 805,653,189 | correct |
| Debtors and other debit balances | 2011 | 198,492,775 | 198,492,775 | correct |
| Debtors and other debit balances | 2010 | 127,927,478 | 127,927,478 | correct |
| Cash and cash equivalents | 2011 | 265,378,437 | 265,378,437 | yellow, right |
| Cash and cash equivalents | 2010 | 531,048,585 | 531,048,585 | yellow, right |
| Total current assets | 2011 | 3,174,080,445 | 3,174,080,445 | correct |
| Total current assets | 2010 | 3,053,155,162 | 3,053,155,162 | correct |
| Provisions | 2011 | 75,518,138 | 75,518,138 | correct |
| Provisions | 2010 | 77,462,650 | 77,462,650 | correct |
| Banks - credit balances | 2011 | 1,618,183,358 | 1,618,183,358 | correct |
| Banks - credit balances | 2010 | 1,274,412,220 | 1,274,412,220 | correct |
| Current portion of long-term liabilities | 2011 | 234,928,473 | 234,928,473 | correct |
| Current portion of long-term liabilities | 2010 | 264,184,502 | 264,184,502 | correct |
| Suppliers and notes payable | 2011 | 693,881,937 | 693,881,937 | correct |
| Suppliers and notes payable | 2010 | 702,227,775 | 702,227,775 | correct |
| Dividends payable | 2011 | 2,759,439 | 2,759,439 | correct |
| Dividends payable | 2010 | 2,027,716 | 2,027,716 | correct |
| Creditors and other credit balances | 2011 | 145,217,224 | 145,217,224 | correct |
| Creditors and other credit balances | 2010 | 157,600,152 | 157,600,152 | correct |
| Total current liabilities | 2011 | 2,770,488,569 | 2,770,488,569 | correct |
| Total current liabilities | 2010 | 2,477,915,015 | 2,477,915,015 | correct |
| Working capital | 2011 | 403,591,876 | 403,591,876 | yellow, right |
| Working capital | 2010 | 575,240,147 | 575,240,147 | yellow, right |
| Total investment | 2011 | 3,493,113,371 | 3,493,113,371 | yellow, right |
| Total investment | 2010 | 3,579,803,118 | 3,579,803,118 | yellow, right |
| Issued and paid-up capital | 2011 | 450,000,000 | 450,000,000 | yellow, right |
| Issued and paid-up capital | 2010 | 450,000,000 | 450,000,000 | yellow, right |
| Reserves | 2011 | 1,437,552,208 | 1,437,552,208 | yellow, right |
| Reserves | 2010 | 1,420,240,900 | 1,420,240,900 | yellow, right |
| Unrealised gains on available-for-sale investments | 2011 | 451,625 | 451,625 | yellow, right |
| Unrealised gains on available-for-sale investments | 2010 | 451,625 | 451,625 | yellow, right |
| Retained earnings | 2011 | 556,679,253 | 556,679,253 | yellow, right |
| Retained earnings | 2010 | 450,672,212 | 450,672,212 | yellow, right |
| Net profit for the year | 2011 | 243,025,559 | 243,055,559 | yellow, differs |
| Net profit for the year | 2010 | 342,167,861 | 342,167,861 | yellow, right |
| Foreign currency translation differences | 2011 | 199,732,870 | 199,732,870 | correct |
| Foreign currency translation differences | 2010 | 144,348,965 | 144,348,965 | correct |
| Treasury shares | 2011 | -14,596,505 | -14,596,505 | correct |
| Treasury shares | 2010 | -14,596,505 | -14,596,505 | correct |
| Equity of the parent company shareholders | 2011 | 2,872,845,010 | 2,872,845,010 | correct |
| Equity of the parent company shareholders | 2010 | 2,793,285,058 | 2,793,285,058 | correct |
| Minority interest | 2011 | 227,503,668 | 227,503,668 | correct |
| Minority interest | 2010 | 199,955,531 | 199,955,531 | correct |
| Total shareholders equity | 2011 | 3,100,348,678 | 3,100,348,678 | correct |
| Total shareholders equity | 2010 | 2,993,240,589 | 2,993,240,589 | correct |
| Long-term loans | 2011 | 389,597,585 | 389,597,585 | correct |
| Long-term loans | 2010 | 582,341,572 | 582,341,572 | correct |
| Deferred sales tax instalments | 2011 | 88,160 | 88,160 | correct |
| Deferred sales tax instalments | 2010 | 478,393 | 478,393 | correct |
| Housing and construction bank loan | 2011 | 557,845 | 557,845 | correct |
| Housing and construction bank loan | 2010 | 726,533 | 726,533 | correct |
| Fixed-asset creditors | 2011 | 388,638 | 388,638 | correct |
| Fixed-asset creditors | 2010 | 3,016,031 | 3,016,031 | correct |
| Deferred tax liabilities | 2011 | 2,132,465 | 2,132,465 | correct |
| Total long-term liabilities | 2011 | 392,764,693 | 392,764,693 | correct |
| Total long-term liabilities | 2010 | 586,562,529 | 586,562,529 | correct |
| Total equity and long-term liabilities | 2011 | 3,493,113,371 | 3,493,113,371 | correct |
| Total equity and long-term liabilities | 2010 | 3,579,803,118 | 3,579,803,118 | correct |

### Income statement: 45 correct, 0 yellow and right, 0 yellow and different, 0 wrong, 0 missing

| Line (truth label) | Year | Printed | Workbook | Result |
|---|---|---:|---:|---|
| Net sales | 2011 | 4,608,942,531 | 4,608,942,531 | correct |
| Net sales | 2010 | 4,059,729,386 | 4,059,729,386 | correct |
| Cost of sales | 2011 | -4,252,986,620 | 4,252,986,620 | correct |
| Cost of sales | 2010 | -3,571,557,944 | 3,571,557,944 | correct |
| Gross profit | 2011 | 355,955,911 | 355,955,911 | correct |
| Gross profit | 2010 | 488,171,442 | 488,171,442 | correct |
| Distribution expenses | 2011 | -36,262,376 | 36,262,376 | correct |
| Distribution expenses | 2010 | -33,576,702 | 33,576,702 | correct |
| Administrative and general expenses | 2011 | -86,108,866 | 86,108,866 | correct |
| Administrative and general expenses | 2010 | -74,188,059 | 74,188,059 | correct |
| Provisions and impairment | 2010 | -11,236,693 | 11,236,693 | correct |
| Total operating expenses | 2011 | -122,371,242 | 122,371,242 | correct |
| Total operating expenses | 2010 | -119,001,454 | 119,001,454 | correct |
| Operating profit | 2011 | 233,584,669 | 233,584,669 | correct |
| Operating profit | 2010 | 369,169,988 | 369,169,988 | correct |
| Investment income | 2010 | 3,502,500 | 3,502,500 | correct |
| Gain on sale of investments | 2010 | 2,037,395 | 2,037,395 | correct |
| Interest income | 2011 | 12,857,357 | 12,857,357 | correct |
| Interest income | 2010 | 12,860,217 | 12,860,217 | correct |
| Other income | 2011 | 156,739,064 | 156,739,064 | correct |
| Other income | 2010 | 110,888,437 | 110,888,437 | correct |
| Capital gains | 2011 | 218,386 | 218,386 | correct |
| Capital gains | 2010 | 10,029,662 | 10,029,662 | correct |
| Finance costs | 2011 | -87,597,070 | -87,597,070 | correct |
| Finance costs | 2010 | -84,306,746 | -84,306,746 | correct |
| Foreign currency valuation differences | 2011 | -18,919,134 | -18,919,134 | correct |
| Foreign currency valuation differences | 2010 | -21,212,225 | -21,212,225 | correct |
| Other items subtotal | 2011 | 63,298,603 | 63,298,603 | correct |
| Other items subtotal | 2010 | 33,799,240 | 33,799,240 | correct |
| Profit before tax | 2011 | 296,883,272 | 296,883,272 | correct |
| Profit before tax | 2010 | 402,969,228 | 402,969,228 | correct |
| Current income tax | 2011 | -37,714,887 | -37,714,887 | correct |
| Current income tax | 2010 | -41,284,514 | -41,284,514 | correct |
| Deferred tax | 2011 | 1,549,993 | 1,549,993 | correct |
| Deferred tax | 2010 | 257,168 | 257,168 | correct |
| Income tax for the year | 2011 | -36,164,894 | -36,164,894 | correct |
| Income tax for the year | 2010 | -41,027,346 | -41,027,346 | correct |
| Net profit after tax | 2011 | 260,718,378 | 260,718,378 | correct |
| Net profit after tax | 2010 | 361,941,882 | 361,941,882 | correct |
| Parent company shareholders | 2011 | 243,025,559 | 243,025,559 | correct |
| Parent company shareholders | 2010 | 342,167,861 | 342,167,861 | correct |
| Minority interest | 2011 | 17,692,819 | 17,692,819 | correct |
| Minority interest | 2010 | 19,774,021 | 19,774,021 | correct |
| Basic earnings per share | 2011 | 2.21 | 2.21 | correct |
| Basic earnings per share | 2010 | 3.45 | 3.45 | correct |

