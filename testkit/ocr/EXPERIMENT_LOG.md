# Experiment log (scanned statement reading)

One line per change, written BEFORE its results were seen: what is changing and what is expected. Newest at the bottom.
Dev set = `testkit/ocr/degraded/` (18 pages, tuned on). Held-out set = `testkit/ocr/heldout/` (generated with another seed and other
layout and degradation draws, never opened or scored while tuning; its numbers are reported only in the final report).

Entries up to the line "PROTOCOL STARTS HERE" were written before the owner asked for this log; they are reconstructed from the
work and are labelled as such. Everything after it is pre-registered.

- (reconstructed) Added local OCR (RapidOCR English plus Arabic model) as a further vote and a table builder. Expected: more agreeing reads on Western digits, no help on Eastern digits (the Arabic model scrambles them), so it abstains there.
- (reconstructed) Orientation test without the upside-down check. Expected: rotated pages found reliably; an Arabic page no longer turned upside down by mistake.
- (reconstructed) Fine-grained look (bands of about three lines) as a fourth model read, plus equal strips when line detection fails on blurry pages. Expected: fewer digit slips shared by the first three reads.
- (reconstructed) Arithmetic candidates: when a total still fails after all looks, find the one or two cells that one digit slip would fix and show that value as a flagged candidate. Expected: confidently wrong cells under a failing total become flagged cells with the right value shown.
- (reconstructed) Footing tolerance tightened from 0.03 percent to 0.003 percent (minimum 3). Expected: small slips like 9,100 read as 9,110 are caught; risk: real rounding differences flagged.
- (reconstructed) Arabic and English label dictionary widened (IFRS and Saudi SOCPA wording), unmapped lines listed instead of forced. Expected: no change to numbers, better spread lines.

PROTOCOL STARTS HERE
- Change A (dev only so far): the picture used for the second, third and fourth looks (bands, whole page rescaled, fine bands) is a flattened copy of the page (uneven light divided out, contrast stretched, light sharpening, upscaled 1.5x when the long side is under 1500 px; Pillow and numpy only, so it also runs on the Mac), while the first read stays on the plain page, so the reads differ in their pixels and not just their size. Expect: fewer digit slips that all four reads share on faint, shaded or blurred pages (dev ar_merged_*, ar_photo_*, ar_notes_cf); dev confidently-wrong cells fall from 8 to about 3 or fewer; clean pages unchanged; risk: noise amplified on very noisy pages.
- Spread workbook with live formulas (no change to reading, so no effect on the scores is expected): line items stay blue inputs with page and confidence notes, totals that add up become SUM formulas with the printed total kept beside them and a check, standard lines in Historicals link to the Spread, margins and growth are formulas. Expected: dev and held-out per-field scores unchanged; the workbook now has formulas that recalculate in LibreOffice with every check OK.
- Decision on change A, from the dev run of the full pipeline (written after seeing the first pages: notes_pl 2 wrong against 0 before A, merged_cf 9 wrong against 5, stamp_pl 1 against 1; no page better in wrong cells; one page, notes_cf, went from 1 wrong to 0 and 8 unsure to 5): change A is worse on confidently wrong cells, so the flattened copy is now opt-in (MH_SCAN_FLAT=1) and the extra looks use the plain page again; scanread.VERSION 9.
- Change B (replayed offline on the cached model reads of the dev set, which only re-runs the checks, no new model calls). Prediction before running: a total that does not add up marks every line in it that no other total confirms as unsure (was: only the cells a one or two digit slip could fix), plus gross profit, income from operations and similar subtotals now count as totals so the income-statement chain is checked. Expect: confidently wrong on dev falls from 8 to 2 or fewer, unsure rises from 17 to about 30, correct falls by under 15. Result: 0 wrong, 35 unsure, 511 correct (dev Arabic 267 of 302 correct). The two slips that remain after the first half of the change were a pair of errors that cancel in a total (interest 38,765 chosen to make the total add up while the associates line shared a wrong digit) and a single read revenue whose gross profit line was not a total; the second half closes the latter and the "flag every line of a failing total" rule closes the former. This was tuned on dev, so the held-out run is the real test.

## Change C and D (found on the real Beltone Arabic scan; VERSION 11)

Real run before C and D (Beltone consolidated FY2025, Arabic scan, 150 dpi): balance sheet 80 correct, 6 unsure, 1 confidently wrong;
income statement 14 correct, 36 unsure, 3 confidently wrong, 2 missing. Causes found by reading the per-look readings:
- C. Pieces of a page (bands, rescaled, fine looks) came back with the two year columns swapped. The order repair compared the
  columns in reverse, which cannot work when a note-number column is among the columns (three columns: reversing moves the note
  column too), so it never fired. The swapped readings outvoted or tied the right ones, and the same value ended up in both year
  columns. Fix: try every ordering of the columns and keep the one that matches the page's own lines best.
- D. A total that did not add up, with eight lines carrying several readings each, was searched only up to 700 combinations, so the
  right combination (one line's minority reading plus the total's majority reading) was never reached. Fix: an exact search by sums
  (not a guess) over one reading per cell; taken only when one choice adds up with the most readings behind it and moves at most two cells.
Prediction written before re-running: C takes the Beltone income statement from 36 unsure to 12 or fewer and the three wrong cells
(copies of the other year's figure) to 0; D turns the one wrong balance-sheet cell (current income tax liability, 465,559 read twice
for the true 465,059) into a correct one. Synthetic sets: two-column pages are unaffected by C (same rule as before); D can only
move cells to a combination that adds up exactly, so no new wrong cells are expected on dev, held-out or clean.

Result of C and D on the real Beltone scan (re-run, cached model readings): income statement 51 correct, 4 unsure, 0 wrong (was 14/36/3): C works as
predicted. The balance sheet wrong cell stayed (D could not take it): two different single-digit stories both add up (465,559 with 44,451, or
465,059 with 44,951) and the readings tie 3 to 3, so the arithmetic truly cannot choose. Two more findings, fixed in the same VERSION series:
- E. "Verified" cells (members of a total that adds up) used the loose rounding allowance of the check (0.003 percent, 638 on a 21 million
  total), so a 500 slip in the current liabilities hid inside the total of all liabilities and the cell was never doubted. Verification now
  allows only a rounding difference (2 millionths, at least 3 units). Prediction: that cell becomes unsure (0 wrong); dev unchanged within 1 cell.
- F. In Arabic digits 5 (a loop) and 0 (a dot) look alike, but the one-slip candidates only knew the Latin look-alikes. For a total read in Arabic
  digits the pair 0/5 is now offered too. Prediction: the arithmetic candidate for that cell appears (465,059).
- G. Readings from the whole-page looks (vision, vision3) share one picture size and one blur, so two of them agreeing is one opinion, not two.
  A value now counts as agreed only when readings from two kinds of look (whole page, bands, fine pieces, local) give it. Prediction: no change
  on dev (the offline replay of the pre-A dev readings is identical: 510 correct, 36 unsure, 0 wrong); on the Beltone cash flow it turns the
  shared slips (12,245,526 for 12,240,526 read twice at page size) into unsure.
Offline replay of the dev readings after C to G: 510 correct, 36 unsure, 0 wrong (was 511, 35, 0 after change B): one cell moved from correct to unsure.

Beltone after C to G (VERSION 12, cached model readings): balance sheet 76 correct / 11 unsure / 0 wrong, income statement 51 / 4 / 0, cash flow 30 / 63 / 0
(0 confidently wrong on the real scan, was 4 + 1 + 2).

## Change H and I (VERSION 13)
Found on the ORWE 2011 Arabic statements rasterised at 110 dpi and on the Beltone cash flow:
- H. The year headings were read a year off in every column (2010 and 2009 for 2011 and 2010 on the ORWE pages; 2024 and 2023 for 2025 and 2024 on the
  Beltone cash flow). The values were right but the period columns would have been labelled one year early (a confidently wrong period). A statement's
  headings are now set to the year in the page's own title, or, with three or more statements, to the years the other statements agree on; the page
  says it was done. A page whose title carries the year its headings give is left alone. Prediction: the ORWE 110 dpi balance sheet and income
  statement go from 27 and 1 confidently wrong (all the period shift) to 0, and the Beltone cash flow gets years 2025 and 2024.
- I. Two more looks at pages that still have doubtful cells: pieces of about five lines cut at other places than the second look, and the whole page
  enlarged to 3200 pixels. Together with the independence rule (G) a value needs two kinds of look to agree. Prediction: Beltone cash flow unsure
  cells go from 63 to 45 or fewer, 0 confidently wrong stays, dev unsure not higher than 36 of 546.

Beltone after H and I (VERSION 13, real scan): balance sheet 87 correct, 0 unsure, 0 wrong; income statement 51 / 4 / 0; cash flow 51 / 48 / 1 wrong
(was 30 / 63 / 0 before the two extra looks; the one wrong cell is a 3 read as 2 by two of the zoomed looks, shared digit slip in a line no total checks).
ORWE English 2025: 179 correct, 16 unsure, 0 wrong. ORWE 2011 Arabic at 150 dpi: balance sheet 61 / 14 / 0, income statement 10 / 25 / 1 wrong
(the printed costs are positive and the unlabeled subtotals cannot be re-added, so correct numbers are yellow: a known limit, see the report).

## Change J and K (VERSION 15)
- J. A reading is agreed only when it has two kinds of look behind it AND more than half of the close readings (same number of digits, give or take one).
  When the leading reading has only a plurality, the cell is marked unsure and the sums are not asked to choose (asking them turned shared slips in
  three lines plus the total into a consistent wrong answer on ar_merged_cf: 4 wrong, so the sums do not decide these). Prediction: the Beltone cash
  flow cell above becomes unsure; dev offline replay 0 wrong with a few more unsure cells (replay: 507 correct, 39 unsure, 0 wrong).
- K. The rounding allowance of every total check was 0.003 percent of the total, which on a 2.47 billion total is 74,000: a 20,000 digit slip in a
  whole-pound statement (702,247,775 for 702,227,775, read the same in four looks) passed every check. It is now 3 millionths (at least 3 units):
  7,400 on that total. Prediction: that ORWE cell becomes unsure; dev replay not worse (replay: 508 correct, 38 unsure, 0 wrong).

## Change L, M and N (VERSION 16), found in the live end to end run
- L. The agent never called the spread tools: a request such as "spread these statements into Excel" ran on the one-command route, where the office
  tools are hidden, so it read the scan with the shell and wrote its own workbook. A message that asks for statements in Excel, or a DCF from a report,
  now keeps the office tools (office_intent.statements_job), and read_financials tells the agent to call spread_from_scanned or dcf_from_scanned.
  Prediction: the agent calls spread_from_scanned and replies in two plain sentences. Result: it did (read_financials, spread_from_scanned, check),
  reply two sentences after the tool text was tightened.
- M. In the first live Arabic run a cash-flow line was blue and wrong (receivables 4,100 for 9,100). Profit for the year was also 5,000 low (flagged
  unsure by the income statement tie), and the two errors cancelled in the total, so the total "verified" the arithmetic pick. A line picked by the
  arithmetic (status check) that sits in a total with an unsure line is now unsure too (scanread._tie_unsure). Prediction: that cell turns yellow,
  correct cells in dev drop by a few at most, 0 wrong. Result: the cell is yellow in the next run.
- N. A cell printed with thousands marks of two kinds, "41,027 346", was read as 41.027. It is now 41,027,346 (numnorm.parse), which was the one
  confidently wrong cell of the ORWE 2011 scan at 150 dpi. Prediction: that cell becomes correct; no other change.
- O (VERSION 18). On the Beltone cash flow a 74,525 line was read 74,265 and 74,567 and the second was kept: the choice the sums made missed the
  total by 42 on 16.5 million, inside the loose allowance. I first cut the allowance for every total to at most 8: the Beltone balance sheet fell from
  85 to 58 correct (29 unsure), because real printed totals do differ from their lines by tens on hundreds of millions. Reverted. Only the choice of
  readings by the sums now needs the tight allowance (2 millionths). Prediction: that cell is unsure or 74,525; the balance sheet stays at 85 correct.
- P (VERSION 19). ORWE English 2025 at 110 dpi: "Deferred tax assets" 57,080,859 read as 57,086,859 by four looks of seven (the same 0 read as 6);
  the total it belongs to is 2.5 billion, which allowed 7,500, so a 6,000 difference passed. The allowance for a printed total against its lines is
  now 3 millionths with a ceiling of 50 (tight: 2 millionths, ceiling 33). Prediction: that cell becomes unsure; the Beltone balance sheet (printed
  totals that really differ by tens) stays at 85 correct or more; clean and dev unchanged.
- Q (VERSION 20). The Beltone cash flow line 74,525 (reads 74,265 and 74,567, the second kept) was still wrong: the total it belongs to missed by 42 on
  16.5 million, which the ceiling of 50 allows. A line the sums chose (status check) in a total that adds up only within the rounding allowance
  (a gap over 3), is now unsure. Prediction: that cell becomes unsure; the Beltone balance sheet is unchanged (its cells are agreed, not chosen by sums);
  clean and dev: no change except cells already chosen in loose totals.
