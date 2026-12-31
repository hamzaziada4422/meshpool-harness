---
name: excel-model-edit
description: Change, review, compare or restyle an existing Excel workbook or financial model without breaking it. Map it, trace the cells, change it in place, then report which results moved. Use when a workbook is attached and the request is to modify, update, audit, explain or restyle it.
---

# Editing an existing model

**Asked only what is wrong with it?** Run `excel_audit`, change nothing and report: the faults by their effect, each with cell, reason, effect and fix; the questions apart from them; what was checked and what wasn't. No faults: say "nothing wrong found" and leave matters of taste out. Skill `finance-model-check` has the rest.

**Asked to change it?** Read the file as it is now; what you read earlier in the chat may be out of date.

1. **Map.** `excel_map`: sheets, flows, key results, the inputs that drive them, the switches.
2. **Trace.** `excel_trace` on each cell you will touch (`down` for what it feeds). If it is a formula, change the input it comes from.
3. **Change it in one call of `edit_office_file`**, in place. Everything not named stays, and references follow. Not with openpyxl.
4. **Read the end of its reply**: what stood in each cell, main results before and after, results that rest on the change and did not move, checks that fail now, new errors. Look into the last three.
5. **Audit** with `excel_audit` after a change of structure. A fault that you brought in: repair it. One that was there before: leave the cell and tell them.
6. **Tell the user** the cells, the results that moved and by how much, what was wrong before you came, and your questions.

| They want | Step |
| --- | --- |
| another figure or formula | `set_cell`, `set_range`; keep the row's sign, unit and format |
| the next month, quarter or year; "roll it to Q3" | `roll_forward` with `to="Q3 2026"` or `periods` |
| actuals for a forecast period | `roll_forward` with `actual`, `actuals`; `periods=0` adds none |
| one more scenario, segment, facility, product | `add_like` with `like`, `name`, `inputs` |
| a line in a list with a total | `add_row` |
| an empty row or column, or one taken out | `insert_rows`, `insert_columns`, `delete_rows`, `delete_columns` |
| to see what a change would do | `excel_whatif` |
| two versions compared | `excel_diff` |
| "make it look like ours" | `excel_style` on their template, then `excel_restyle`: looks only |

Never build a period or scenario cell by cell: these steps reach every sheet, total, chart and drop-down, or change nothing and say why.

- **Vague** ("make it work", "fix it"): `excel_audit`, repair proven faults, ask about the rest. Restructure nothing. Two readings with different figures: ask one question.
- **It would break the model or rests on a wrong reading** (typing over a total, a period that is there already, "growth is in B7" when B7 is the margin): say what you see, with its cell, and offer the step that does what they mean.
- **Several changes in one message**: one call, in their order. After a row or column goes in or out, name later cells where they are then. Report each, and any not done.
- **"Undo the third one"**: write back what the reply says stood there, formula and all; leave the others.

The reply says when a copy had to be made, a pivot table waits for a refresh, or results wait for Excel. Tell the user.
