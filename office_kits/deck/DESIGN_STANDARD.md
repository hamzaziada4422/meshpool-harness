# Design standard: what "good" looks like

This standard comes from five consulting and equity research decks that set the quality bar (a market assessment, an equity research note, a strategy deck, a strategy paper and a sector brochure). The house template in `house/` was cut from the first of them, so its slides show most of the traits below; references name house slides (`house/house_neutral_sheet.png`).

**The test for every slide:** put the render next to the closest house slide of the same type. If it would stand out in that deck as plainer, emptier or messier, it is not done.

---

## 1. The ten traits the exemplars share

| # | Trait | Where to see it |
| --- | --- | --- |
| 1 | **The title is the finding.** A full sentence, one or two lines, often with the number in it ("growing steadily at ~8% CAGR"). The house template sets the first clause in bold and the rest in regular weight, so the eye gets the point first. | House 4, 5 |
| 2 | **Section anchor beside every title.** A section number badge ("02") with a small accent mark, plus a section tracker top right (current section filled) or nav tabs along the bottom. | House 5, 7, 8 (badge and tracker) |
| 3 | **Panels, not floating text.** Every content block sits in a framed panel: a rounded outline in a brand tint, or a header bar in the primary color with white text. Two or three panels per slide, on a fixed grid. | House 5, 10, 12 |
| 4 | **Panel headers are icon + label + short accent bar.** A line icon in brand color, a bold label, a short colored underline. | House 10, 15 |
| 5 | **Charts carry the message on the bars.** Data labels on every bar, no gridlines, actuals dark, forecasts grey, the end-point bar in the bright accent, a CAGR arrow with a pill label, a unit line under the chart title ("Value, Bn USD, 2025-2034F"). | House 4, 5 |
| 6 | **An insights box under the evidence.** Dashed border, a lightbulb icon and "Insights" header, three or four bullets, each with a bold key phrase and the number bolded. | House 4, 5 |
| 7 | **Big numbers as objects.** KPI circles or pills with the number large and the unit small beneath (population, GDP); score chips (87%, 40%) beside panel headers; stat callouts like "c12% CAGR". | House 10 |
| 8 | **A takeaway banner and a sourced footer.** A full-width banner with one sentence and a bold key phrase sits above the footer. The footer holds the logo, "Sources:", a disclaimer where needed, and the page number. | House 3, 9 |
| 9 | **Real logos and flags, not words.** Competitor and peer slides use the companies' logos ; country slides use flag chips. | House 5, 9 (Logo and Flag slots) |
| 10 | **Navigation slides.** An agenda repeated before each section with the current section highlighted and the rest ghosted at about 30 percent; step-reveal slides that fade every step but the current one; dividers with a big icon, or a photo under a brand tint. | House 2, 17 |

## 2. Slide archetypes to reuse

When the storyboard needs one of these, open the reference page first and match its structure.

| Archetype | Structure | Reference |
| --- | --- | --- |
| Market chart + players + drivers | Left 60%: bar chart with CAGR arrow and an insights box under it. Right 40%: a players panel (logo grid) and a drivers panel (icon + bold line + small note, 2x2) | House 4, 5 |
| Country dashboard | Header row: flag, country name, 5 KPI circles. Three columns, each scored with a chip: demand (chart + initiatives), feasibility (policy cards, ease-of-entry bars, trade table), dynamics (concentration slider, competitor logos). Takeaway banner. | House 10 |
| Framework matrix | Row labels in stepped green boxes (light to dark), three columns of grey cells, dashed row dividers, icons over the columns, chevrons down into an impact row with big numbers | House 6 |
| Scoring + 2x2 | Left: criteria lists under two header bars with weights, a thresholds box. Right: scatter on a 0 to 10 grid with the priority zone boxed in the accent | House 11 |
| Solution + benchmarks | Left: dark solution panel with an icon and bold bullets. Right: three benchmark cards (header, model, impact, photo), key insights bar underneath | - |
| Three pillars + objectives | Three dark cards, icon in a ringed circle overlapping the top edge, title, body. A fourth panel lists meeting objectives with numbered diamonds on a line | House 13 |
| The ask + quarterly plan | Dark "The Ask" banner with a ringed icon. Four quarter cards (Q1 to Q4) with icon, title, check bullets and an accent bar, chevrons between them, a footer note | House 16 |
| Equity story | Big stat callouts, reverse DCF, football field, multi-stage DCF summary, scenario cards with bull and bear icons, WACC build as stacked pills | - |
| Step reveal | The same diagram repeated, current step full color, others faded | - |
| Table of contents tracker | Numbered rows with icons; current row in the primary color, others ghosted | House 2 |

## 3. Measurable rules

These hold on a 13.33 x 7.5 in canvas. Scale proportionally on other sizes (the house template is 16.46 x 9.25 in; multiply by 1.23).

**Grid**
- Margins 0.4 to 0.5 in left and right. The title sits at a fixed top position; a thin rule under the title band at about 1.25 in; the footer rule at about 6.95 in.
- Two or three panels with 0.2 to 0.3 in gutters. Panel tops align. Panel bottoms align, or the shorter panel is centered on purpose.
- Nothing past the footer rule except the footer.

**Type** (the template's font; the house template uses Segoe UI at 32 / 20 to 24 / 14 to 16 / 11 to 12 / 8 to 10)
- Title 20 to 24 pt, bold lead clause. One or two lines, never three.
- Panel header 12 to 14 pt bold.
- Body 10 to 12 pt on dense analytical slides, 14 to 16 pt on sparse ones. Never below 8 pt, and 8 pt only for sources and disclaimers.
- KPI numbers 20 to 32 pt, the unit 8 to 9 pt in italic beneath.
- Bold two to four key phrases per paragraph, and every number that matters. Nothing else bold.
- No text typed in capitals. If the template's title style uses small caps, keep the style, and still type in sentence case.

**Color** (from the template theme; house neutral: 082A41 navy, 0E6198 blue, F2F2F2 light grey)
- Primary dark for header bars, actual-value bars and the strongest element; bright accent for the one thing to notice (one per chart, one or two per slide); grey for forecasts, secondary items and ghosted states; tints of the primary for panel fills.
- Text on dark fills is white; on light fills it is the dark text color. No grey text on grey fills.

**Charts** (native, editable)
- Data labels on, value axis and gridlines off when labels are on, category labels bold.
- Unit line under the chart title: "Value, USD Mn, 2024-2030F".
- Highlight by color, not by a legend. Legend only for multi-series, placed above or below, never beside.
- CAGR or change shown as an arrow with a pill label above the bars.
- Number format set on every series (`0.0`, `#,##0`); never raw floats.

**Icons**
- One family and one style (line or filled) per deck, in the primary color, 0.3 to 0.45 in in panel headers, 0.5 to 0.7 in inside ringed circles on cards.
- Flatten icon PNGs onto their exact background color (`deckkit iconpng`).

**Density**
- Consulting density is high and structured: a dense slide has every block in a panel and a clear reading order (left to right, top to bottom). It is never a wall of loose bullets.
- Every content slide has a visual: chart, diagram, logo grid, KPI row, table or icon cards.

## 4. Defects found even in the exemplars (the checks catch these)

| Defect | Check that catches it |
| --- | --- |
| Raw float data labels ("0.3867537237699") | `deckkit numbers` RAW FLOAT and chart number-format flags |
| Overlapping text in a drivers panel | `deckkit overlaps`, render review |
| A word broken mid-word | `deckkit fitcheck`, render review |
| A typo carried into a client deck | Content pass with `slide_text.py` |
| A placeholder left in the footer ("X") | `deckkit leftovers` |

## 5. Things the exemplars never do

- Plain bullets on a white slide with no panel or visual.
- Default chart styling (gridlines, legend on the right, Office blue).
- More than one bright highlight competing on a chart.
- Decorative stripes or underlines that carry no meaning.
- Mixed icon styles or clip art.
- Centered body text.
