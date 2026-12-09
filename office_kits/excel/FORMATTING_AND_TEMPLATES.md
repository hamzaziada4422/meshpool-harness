# Formatting, company templates and conditional formatting

A model looks properly made when its format carries meaning: a reader can tell inputs from formulas, units from labels, actuals from forecasts, and a failed check from a passing one, without being told.

## 1. The house format (when there's no company template)

`STANDARDS.md` has the full table. In short: Arial 10, titles 14 bold with a grey italic subtitle naming the unit, blue inputs, black formulas, green links, yellow fill on judgment inputs, dark blue section bars with white bold text, light green fill on headline outputs, accounting number formats with negatives in parentheses, percentages `0.0%`, multiples `0.0"x"`, gridlines off, freeze panes below the timeline and right of the labels, landscape fit-to-page.

## 2. Working to a company template

When the user gives a company workbook or says "use our template":

1. **Read its look.** `python3 tools/modelmap.py style TEMPLATE.xlsx -o style.json`. This reads font, title and header styles, input and link colors, number formats by kind, gridlines, label column width, tab colors and the kinds of conditional formatting used. It's inferred from content, so open `style.json` and check it against the template by eye.
2. **Build or edit in the house structure**, then **apply the look**: `modelmap restyle MODEL.xlsx --style style.json -o OUT.xlsx`. Restyle changes fonts, fills, colors and number formats by role (title, header, input, formula, link) and never touches a formula or value.
3. **Audit in the template's colors**: `modelaudit.py OUT.xlsx --input-color <input_color> --link-color <link_color>`.
4. If the template has its own sheet layout (a cover, a fixed assumptions page, named ranges other workbooks read), build inside a copy of the template instead: write your sheets into it and keep its existing sheets and names.

What a company template usually fixes: font and size, header bar color, input color, the cover sheet, logo placement, sign convention, number of decimals, and sometimes a required sheet order. Record what it fixes in your reply so the next model follows it.

## 3. Conditional formatting: when to use it

Use conditional formatting only where it carries a signal the number format can't:

| Use | Rule | Example |
| --- | --- | --- |
| Check statuses and the overall flag | Cell equals 1: green fill and dark green text; equals 0: red fill and dark red text | Checks!C5:C15, Summary flag |
| Sensitivity grids | Three-color scale: low red, middle white, high green | Value per share by WACC and growth |
| Variance columns (actual versus budget) | Negative red text, positive green text, or icon arrows | FP&A packs |
| Thresholds (covenants, limits) | Value beyond the limit cell: red fill | Leverage above the covenant input |
| Input completeness | Blank required input: yellow fill | Data-entry sheets |

Don't use it for:
- Negative numbers: the number format does this (`#,##0.0;(#,##0.0);"-"`).
- Decoration (banded rows, rainbow scales on calculation rows).
- Logic: conditional formatting never changes a value; the check row does that.

Rules:
- Reference cells relatively inside the formatted range and absolutely for thresholds held in input cells, so the rule stays right when copied.
- Keep the threshold in an input cell (blue), never typed inside the rule.
- After structural edits, run `modelmap map` and read the conditional formatting section: a rule whose range shifted or shows `#REF!` is listed as broken.

`modelkit.py` adds the check and sensitivity rules automatically, and in the DCF dropdowns (data validation lists) on the scenario selector and method switch, so a typed 4 can't silently break every CHOOSE.

## 4. Number formats by kind

| Kind | Format | Note |
| --- | --- | --- |
| Currency, millions | `#,##0.0;(#,##0.0);"-"` | Unit in the title or header, never in each cell |
| Per share | `#,##0.00` | |
| Percent | `0.0%` | Stored as fractions |
| Multiple | `0.0"x"` | |
| Days | `0" days"` or `0` with the unit in the label | |
| Year labels | Text | "2027E" |
| Check differences | `0.000000` | Shows a near-zero difference honestly |
| Status flags | `0` | 1 or 0 |

No formula cell is left in General: `modelaudit` FORMAT lists them.

## 5. Print and PDF

Landscape, fit to one page wide, repeat the label column and timeline row on each page, footer with file name and page number. Render to PDF and look at every page before delivery: cut-off columns and `####` cells show up only there.
