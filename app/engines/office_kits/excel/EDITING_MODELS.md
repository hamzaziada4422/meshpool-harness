# Editing an existing model without breaking it

Most model work is editing: a client's file, a colleague's model, last quarter's version. The risk is never the change itself; it's what else the change touches.

## The loop

```
Map → Trace → Plan → Change in place → Read what moved → Audit → Tell the user
```

1. **Map.** `python3 tools/modelmap.py map MODEL.xlsx -o map.md`. Read "In short" first: what the workbook is, where the answer is, what moves it most and what to look at. Then the key outputs, the inputs ranked by how far a tenth more moves the answer, the switches, the sheets and their flows, the conventions.
2. **Trace.** For each cell you'll touch: `modelmap trace MODEL.xlsx "Sheet!C10"` for what it's built from, and `--down` for what it feeds.
3. **Plan.** The change, where it goes (input, formula or structure), which outputs should move and in which direction, and which shouldn't move at all.
4. **Change in place** with `edit_office_file`. It changes the cells inside the file: every other part stays byte for byte, references follow, and results are worked out again. Undo in meshpool takes it back. To try a change without touching the file: `modelmap whatif MODEL.xlsx --set "Inputs!C8=0.12" --watch "Summary!B6"`.
5. **Read what moved** at the end of the reply: what stood in each changed cell, the main results before and after, results that rest on the change and stand still with the reason, checks that held and fail now, new errors. Compare it with your plan. Two versions of a file: `modelmap diff OLD.xlsx NEW.xlsx --values`.
6. **Audit** after a change of structure: `python3 tools/modelaudit.py MODEL.xlsx` with the workbook's own colors (`--input-color`, `--link-color`). A fault that you brought in: repair it. One that was there before: leave it and tell the user.
7. **Tell the user** what changed, which outputs moved and by how much, and what you noticed but didn't change.

## Kinds of edit, and the step for each

| Edit | Step | Watch for |
| --- | --- | --- |
| Change an assumption | `set_cell` on the input cell | Never overwrite a formula that happens to show the number; trace it to its input |
| Fix a wrong formula | `set_cell`, or `set_range` for the row | `modelaudit` finds the odd cell out and gives the formula |
| Add a line item | `add_row` in a list; `insert_rows` and `set_range` inside a block | The total moved by exactly the new line |
| Add a month, quarter or year | `insert_columns` behind the last period on every sheet with that timeline, then `set_range` | See "One more period" |
| Put actuals over a forecast | `set_range` on the cells which that period types | Balance sheet and cash still tie |
| Add a scenario, segment, debt tranche or product | `add_like` with `like`, `name`, `inputs` | Inputs left empty; for debt, sources still equal uses |
| Add or take out a column | `insert_columns`, `delete_columns` | #REF! in what read the column that went |
| Change discounting (end to mid-year) | `set_range` on the discount period row | Terminal value discounted with the last explicit period, not a mid-year one |
| Re-point a link | `set_cell` | Replace the reference, keep the shape |

A step that moves cells happens whole, or the call changes nothing and says why. Steps after it name cells where they are then.

## One more period

No single step does this. Note the figures of the periods that are there, make room, and write the heading and formulas built like the last period's. A range that ended on the last period doesn't grow by itself, and a cell that reads the last period still reads it. Afterwards each figure of the old periods must be what it was; then run the audit. Tell the user which cells stand for the end of the model (terminal value, closing balance, year to date, last twelve months, typed counts of periods), which of them you moved on, and which inputs you only carried over.

## Taking one change back

The reply gives what stood in each cell. Write that back (the formula, not its figure) and leave the other changes. Delete an inserted row or column again.

## Merged cells, tables and pivot tables

- Write to the top-left cell of a merged range only.
- Array formulas, data tables and pivot tables can't be cut through: the step is refused with the range it would cut.
- Pivot tables keep their last refresh until Excel refreshes them. Say so.
- The few changes that can't be made inside the file (a deleted sheet with a slicer, a shared workbook with its history) go to a copy, and the reply says what the copy lacks.
- A script of your own that saves with openpyxl loses slicers, shapes and form controls. Use it for new workbooks.

## When the model is not yours

- Its conventions win: colors, signs, formats, sheet order.
- Don't restructure what you weren't asked to restructure. If inputs sit in calculation sheets, edit them where they are.
- If something is wrong (a broken row, a hardcode, a check that fails), say so and fix it only if it's in scope or the user agrees.
