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
