---
name: excel-model-edit
description: Change, review, compare or restyle an existing Excel workbook or financial model without breaking it. Map it, trace the cells, edit a copy, then report which outputs moved. Use when a workbook is attached and the request is to modify, update, audit, explain or restyle it.
---

# Editing an existing model

The risk is never the change; it is what else the change touches. Use `office_find` if unsure which tool fits. The loop:

1. **Map.** `excel_map` on the workbook before anything else: sheets and roles, flows between sheets, key outputs and the inputs that drive them, conventions, dropdowns, conditional formats, circular references, errors. Never edit a workbook you have not mapped.
2. **Trace.** `excel_trace` on each cell you will touch (what it is built from; `down` for what it feeds).
3. **Plan.** Write the change, where it goes (input, formula, structure), which outputs should move and which must not.
4. **Edit a copy.** Never the original. The tools write new files. Keep the workbook's own conventions: colours, signs, number formats, formula shape for the row. If the model is not yours, its conventions win and you do not restructure what you were not asked to.
5. **Recalculate and compare.** Input change: `excel_whatif` with `sets` like `Inputs!C8=0.12` and the cells to watch. Any other edit: `excel_diff` old against new with values. The diff flags a formula replaced by a typed number, the commonest silent damage.
6. **Audit.** `excel_audit`; after a restyle pass the `style` file so it checks the template's own colours. Zero errors, no broken rows, no new hardcodes, checks flag 1.
7. **Report.** What changed, which outputs moved and by how much, what you noticed and did not change.

Where an edit goes: an assumption only in its input cell (trace a cell that shows the number to its input; never type over a formula); a wrong formula across the whole row; a new line inside the block above the total with the total's range extended; a new forecast year on every calculation sheet at once with every SUM, NPV and chart range extended; a new scenario by extending every CHOOSE and the dropdown.

Structure: inserting rows with openpyxl does not update references. Write into blank rows, append below and extend totals, or do the insertion in LibreOffice, then `excel_map` again.

Company template: `excel_style` on their workbook (check the JSON by eye), `excel_restyle` on your model (changes look only, never a formula or value), then `excel_audit` with the style. If the template has its own sheets or named ranges other files read, build inside a copy of it.

Conditional formatting only where it carries a signal the number format cannot: check statuses (1 green, 0 red), sensitivity grids (three-colour scale), variance columns, thresholds held in an input cell. Not for negatives, banding or logic.

Say when a pivot table will not refresh until Excel opens the file, or when a client workbook holds objects openpyxl drops (slicers, some shapes, EMF pictures): then edit values in a copy and tell the user.
