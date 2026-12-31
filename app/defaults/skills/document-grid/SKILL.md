---
name: document-grid
description: Read many documents at once and put the answers in one table, a row for each file and a column for each question, each answer with its page and the words behind it. Use for "read the 40 leases in this folder and make a table", "compare these contracts", "what do these reports say about X", or for pulling the tables out of a set of files.
---

# Many documents, one table

1. Call document_grid with the files or their folder and the questions. Do not read the files one by one first, and do not write a script for it.
2. One question a column, short, about one thing. For a figure name the unit you want ("Monthly rent in EGP"): a column in one unit becomes numbers that can be summed.
3. A column can build on another by its name in square brackets: "Is [Notice period] longer than 60 days?". Arithmetic starts with an equals sign and stays a live formula: "Yearly rent: =[Monthly rent]*12". The words before a colon are the column's name. Figures in one unit go together: "5 million" and "900 thousand" are brought to one scale, "EGP" and "USD" are not worked out and say so.
4. Give `save_as` when the person wants Excel. A click on an answer leads to its line on Sources, and from there to the file.
5. If the result says that it is still reading, call again with the same arguments. If it hands you passages, answer the open cells yourself and send them as `answers`, each with the page and the words you quote. Every figure of the answer has to stand in those words, as the file writes it; words from two places (a line, and the heading that gives its scale) are joined with " ... ".
6. Every table that is printed in the files, on sheets of its own: document_tables.
7. Then look at the answers. "Not found in the documents" means the whole file was read. "Not answered" and "not read" are open: say which files and questions, and never fill them in from memory.
8. The figures of company reports, year by year: fetch_financials with each report's `path`, not this.

Tell the person in a few sentences what stands out, what is open, and where the file is. In the Excel panel, write the table into the open workbook and keep the page beside each answer.
