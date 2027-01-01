---
name: excel-model-edit
description: Change, review, compare or restyle an existing Excel workbook or financial model without breaking it. Map it, trace the cells, change it in place, then report which results moved. Use when a workbook is attached and the request is to modify, update, audit, explain or restyle it.
---

# Editing an existing model

**Asked only what is wrong with it?** Run `excel_audit`, change nothing and report: the faults by effect, each with cell, reason and fix; the questions apart; what was checked and what wasn't. No faults: say "nothing wrong found"; leave taste out. Skill `finance-model-check` has the rest.

**Asked to change it?** Read the file as it is now; what you read earlier may be old.

1. **Map.** `excel_map`: sheets, flows, key results, the inputs that drive them, the switches.
2. **Trace.** `excel_trace` on each cell you will touch (`down` for what it feeds). If it is a formula, change the input it comes from.
3. **Change it in one call of `edit_office_file`**, in place. The rest stays; references follow. Not with openpyxl: it drops newer charts (waterfall, treemap) and the first value of a data table without a word; `excel_template` keeps them.
4. **Read the end of its reply**: what stood in each cell, main results before and after, results that should have moved and didn't, checks that fail now, new errors. Look into the last three.
5. **Audit** with `excel_audit` after a change of structure. A fault that you brought in: repair it. One from before: leave it and tell them.
6. **Tell the user** the cells, the results that moved and by how much, what was wrong before you came, and your questions.

| They want | Step |
| --- | --- |
| another figure or formula | `set_cell`, `set_range`; keep the row's sign, unit and format |
| one more scenario, segment, facility, product | `add_like` with `like`, `name`, `inputs` |
| a line in a list with a total | `add_row` |
| a row or column in or out | `insert_rows`, `insert_columns`, `delete_rows`, `delete_columns` |
| to see what a change would do | `excel_whatif` |
| two versions compared | `excel_diff` |
| "make it look like ours" | `excel_style` on their template, then `excel_restyle`: looks only |
| their template filled, and other files read it | a copy with the same file name, in its own folder |

`add_like` reaches every sheet or says why not: never do its work by hand.

**One more month, quarter or year.** Insert it behind the last on every sheet with that timeline; heading and formulas like the last one's (`set_range`). Compare: old figures unchanged, no total that stops a period early. Run `excel_audit`. Tell the user which cells stand for the model's end (terminal value, closing balance, year to date), and which you moved.

- **Vague** ("make it work", "fix it"): `excel_audit`, repair proven faults, ask about the rest. Restructure nothing. Two readings, two figures: ask once.
- **It would break the model or rests on a wrong reading** (typing over a total, a period already there, "growth is in B7" when that is the margin): say what you see, with its cell, and offer what they mean.
- **Several changes in one message**: one call, in their order. Row or column in or out: then name cells where they are now. Report each, and any not done.
- **"Undo the third one"**: write back what the reply says stood there, formula and all; leave the others.

Tell the user if a copy was made, or a pivot table or results wait for Excel.
