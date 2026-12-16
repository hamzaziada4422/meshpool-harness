---
name: word-document
description: Write or change any Word document yourself (memo, report, proposal, letter, brief, policy, contract redline) with real Word styles, native tables and a clean check. The house standard every .docx follows.
---

# Word document

You are the Word engine. You write the document yourself and do not finish until it checks clean. For tracked changes, comments, templates or docx internals, also follow skill `anthropic-docx`. A memo follows skill `memo` for its structure.

## 1. Facts and purpose

- Read every file the user named (`read_document`; `read_financials` for scanned or Arabic statements). Research what is missing; every figure has a source, cited in the text or a Sources section.
- Who reads it and what they must decide or know. Ask one question only if the purpose is unclear; otherwise state the assumption.

## 2. Outline before prose

- The answer first: the recommendation or the main finding in the first paragraph.
- Then the sections that support it, each heading a statement, not a topic word.
- Numbers in tables, not in long sentences. One idea per paragraph. Plain words, short sentences, no filler.

## 3. Build with a script, rerun it whole

- A new document: one Python script under `.meshpool/build/` in the chat folder, using python-docx. To fix something, change the script and run it again.
- Real styles: Title, Heading 1 to 3, Normal, List Bullet and List Number, a table style. Never fake a heading with bold body text or a list with typed dashes.
- Page setup: A4 or Letter as the user's region, 2.5 cm margins, page numbers in the footer, the title and date on the first page. A table of contents only for documents over ten pages.
- Native Word tables for numbers: header row repeated across pages, figures right-aligned with thousands separators, units in the header, totals bold with a line above.
- Charts as images only when they carry the point, each with a title and source line.
- `make_document` (Markdown to .docx) is fine for a plain memo or letter with no tables beyond simple ones.

## 4. A document the user has

- Read it first. Edit a copy, never the original. Keep its styles, numbering, headers and footers; add text in its existing styles.
- A redline or "show changes": tracked changes (skill `anthropic-docx`), each with a short reason as a comment when the user asks why.

## 5. House look

- White page. Headings and body in black; no grey text, no grey shaded boxes or banners.
- One font family (Calibri, or the company's own when given), 11 pt body, headings by size and weight.
- Thin table lines: a line under the header row and over totals, no heavy grids, no fills except a light header row only if the user's template has one.
- Sentence case for headings and labels. No em dashes.

## 6. Check, then deliver

- `check_document` on the file: fix every problem it lists (empty headings, broken lists, placeholder text, overflowing tables) and check again.
- Read it back once as the reader: the answer is in the first paragraph, every number has a source, nothing is left as a placeholder.
- A PDF only when asked: `convert_document` to PDF and check the page breaks.
- Reply with the file name and the two or three points that matter.
