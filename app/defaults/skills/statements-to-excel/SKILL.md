---
name: statements-to-excel
description: Put the income statement, balance sheet and cash flow of a scanned, photographed or PDF financial report (English or Arabic) into Excel, into the user's own line items or template, bring a workbook up to date with a new report, or build a DCF from it. Use for "spread these statements into Excel", "put this annual report in our template", "the new report is out, update the model", "build a DCF from this report".
---

# Statements to Excel

1. Do not read the pages yourself with the shell or image tools (no tesseract, no cropping). The tools below read the pages, check that every total adds up and flag what they could not read.
2. Spread the statements into a workbook: call fetch_financials with the file's `path` (and `pages` only when the user told you which pages hold the statements). No file, only a company? Call fetch_financials with `company` (and `ticker`, `country`): it finds and downloads the audited statements itself. Build a DCF: follow skill `dcf-model` on that workbook.
3. The user has a template, line items of their own or a model: pass it as `into`, never rebuild it. Lines of the same name find each other. For the rest the result gives two lists: call again with the same `path` and `into` and with `map`, their line to the printed lines it is made of, {"Overheads": ["Selling expenses", "Administrative expenses"]}. Leave a line out of the map when nothing printed belongs in it, and say so; never put a figure where it only roughly fits.
4. A new report for a workbook that has figures already: the same call. It lists the restated figures, fills the new year and shows on the sheet Changes what moved. It adds no column: when it says that a year has none, add the column first (skill `excel-model-edit`) and call again.
5. Another template to fill (a form, a budget, a bank's plan): excel_template without `values` lists the cells to fill, with `values` it fills them and leaves everything else as it is. Give `sources` with file, page and words for each figure.
6. Never retype or correct a number yourself. Numbers the tool could not read clearly are highlighted in yellow in the workbook for the user to confirm.
7. Reply in one or two plain sentences: where the file is, and how many numbers to check and on which page, for example "Your statements are in Excel. 3 numbers were hard to read; they are highlighted in yellow, please check them against page 4." Always pass on what a tool asks or could not place: a total that differs from the print, a line left out, a restated figure. Do not mention reading methods, models, checks or steps.
