# Editing an existing model without breaking it

Most model work is editing: a client's file, a colleague's model, last quarter's version. The risk is never the change itself; it's what else the change touches. This is the procedure.

## The loop

```
Map → Trace → Plan → Edit a copy → Recalculate → What changed → Audit → Log
```

1. **Map.** `python3 tools/modelmap.py map MODEL.xlsx -o map.md`. Read "In short" first: what the workbook is, where the answer is, what moves it most and what to look at. Then the problems, the key outputs, the inputs ranked by how far a tenth more moves the answer, the switches, the sheets and their flows, and the conventions. Never edit a workbook you haven't mapped.
2. **Trace.** For each cell you'll touch: `modelmap trace MODEL.xlsx "Sheet!C10"` for what it's built from, and `--down` for what it feeds. If a typed number you want to change has dependents on five sheets, you now know where to look after.
3. **Plan.** Write down the change, where it goes (input, formula or structure), which outputs should move and in which direction, and which shouldn't move at all.
4. **Edit a copy.** Never the original. Keep the workbook's conventions: its input color, its number formats, its sign convention, its formula shape for the row.
5. **Recalculate.** openpyxl writes formulas without values; run the recalc script before reading anything.
6. **What changed.** For input changes: `modelmap whatif MODEL.xlsx --set "Inputs!C8=0.12" --watch "Summary!B6"`. For any edit: `modelmap diff OLD.xlsx NEW.xlsx --values`. The diff flags formulas replaced by typed values, the commonest silent damage.
7. **Audit.** `python3 tools/modelaudit.py NEW.xlsx` with the workbook's own colors (`--input-color`, `--link-color`). A fault that you brought in: repair it as the audit says. One that was there before: leave it and tell the user.
8. **Log.** Tell the user what changed, which outputs moved and by how much, and anything you noticed but didn't change.

## Kinds of edit, and where each goes

| Edit | Where | How | Watch for |
| --- | --- | --- | --- |
| Change an assumption | The input cell only | Type the new value in the blue cell | Never overwrite a formula that happens to show the number; trace it to its input |
| Fix a wrong formula | The whole row | Rewrite the first projection cell, then copy the same shape across | `modelaudit` finds the odd cell out |
| Add a line item | A new row inside the block, above the total | Add it in the same formula shape as its neighbors; extend the total's range | A total whose range stops one row short; check the total moved by exactly the new line |
| Add a forecast year | A new column after the last year, on every calculation sheet at once | Copy the last column's formulas; extend every SUM, NPV, SUMPRODUCT, sensitivity and chart range | Discount periods, terminal value reading the last column, checks that hardcode the last column |
| Add a scenario | A new row under each driver on Inputs | Extend every CHOOSE and the selector's dropdown | A CHOOSE left with three options returns #VALUE! for the fourth |
| Add a debt tranche | A new block in the debt schedule | Copy an existing tranche block; add it to sources, interest, repayments, net debt and the sweep order | Sources still equal uses; cash never below minimum |
| Change discounting (end to mid-year) | The discount period row | Subtract 0.5 from each period; stub years carry their fraction | Terminal value discounted with the last explicit period, not a mid-year one |
| Re-point a link | The formula | Replace the reference, keep the shape | `diff` shows exactly one formula changed per cell |
| Rebuild a broken block | A copy of the sheet | Rebuild in the copy, compare outputs with `diff --values`, then swap | Charts and names that point at the old sheet |

## Structural edits: inserting rows and columns

openpyxl's `insert_rows` and `insert_cols` move cells but do not update formulas that refer to them, so every reference below the insertion point goes wrong silently. Do one of these instead:

- Write into rows already left blank inside the block (good models leave room), or append below the block and extend the totals.
- For a true insertion, do it in LibreOffice headless (it updates references the way Excel does), then reopen with openpyxl.

After any structural edit, `modelmap map` again: flows, outputs and problems must match what you planned.

## Merged cells, charts, pictures and pivot tables

- Write to the top-left cell of a merged range only.
- openpyxl keeps charts it can read but drops some objects (slicers, some shapes, EMF pictures). Before saving a client's workbook with openpyxl, list what it contains; if it has objects openpyxl drops, make value edits through a copy and tell the user, or edit in LibreOffice.
- Pivot tables keep their cache; they don't refresh until Excel opens the file. Say so.

## When the model is not yours

- Its conventions win: colors, signs, formats, sheet order.
- Don't restructure what you weren't asked to restructure. Note problems in your reply instead.
- If inputs are mixed into calculation sheets, edit them where they are; don't move them unless asked.
- If something is wrong (a broken row, a hardcode, a check that fails), say so and fix it only if it's in scope or the user agrees.
