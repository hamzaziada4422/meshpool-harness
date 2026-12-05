---
name: statements-to-excel
description: Put the income statement, balance sheet and cash flow of a scanned, photographed or PDF financial report (English or Arabic) into Excel, or build a DCF from it or from a company name. Use for "spread these statements into Excel", "put this annual report in a spreadsheet", "build a DCF from this report", "build a DCF of Oriental Weavers".
---

# Statements to Excel

1. Do not read the pages yourself with the shell or image tools (no tesseract, no cropping). The tools below read the pages, check that every total adds up and flag what they could not read.
2. Spread the statements into a workbook: call spread_from_scanned with the file's path. Build a DCF: call dcf_from_scanned with the file's path. No file, only a company? Call dcf_from_scanned with `company` (and `ticker`, `country`, `industry`, `year` when known): it finds and downloads the statements itself and researches every assumption. Pass `pages` only when the user told you which pages hold the statements.
3. Never retype or correct a number yourself. Numbers the tool could not read clearly are highlighted in yellow in the workbook for the user to confirm.
4. Reply in one or two plain sentences: where the file is, and how many numbers to check and on which page, for example "Your statements are in Excel. 3 numbers were hard to read; they are highlighted in yellow, please check them against page 4." Do not mention reading methods, models, checks or steps.
